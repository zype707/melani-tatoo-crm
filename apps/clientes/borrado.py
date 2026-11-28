"""Borrado definitivo de clientes y tatuajes, con todos sus datos y archivos.

Antes de borrar se muestra un resumen (`resumen_cliente`, `resumen_tatuaje`) con lo que va a desaparecer.
Dos cosas se deciden en el propio diálogo:

- **Cobros**: por defecto se conservan sin nombre (importe, fecha y método) para que Finanzas cuadre;
  si se marca la casilla, se borran también.
- **Consentimientos en plazo legal** (solo al borrar una ficha): la normativa de Florida obliga a guardarlos
  `retencion_consentimientos_anios`. Por defecto se conservan en una ficha vacía y oculta («Cliente eliminado»)
  que la tarea nocturna borra sola cuando vence el plazo. Si se marca la casilla, se borran ya (queda
  constancia en la auditoría).
"""

from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from apps.nucleo import tokens
from apps.nucleo.archivos import borrar_archivo
from apps.nucleo.models import RegistroAuditoria

from .models import Cliente, FotoTatuaje, Tatuaje


def _cobros(filtro: Q) -> dict:
    from apps.finanzas.models import Pago

    datos = Pago.objects.filter(filtro).aggregate(n=Count("pk"), total=Sum("importe"))
    return {"n": datos["n"] or 0, "total": datos["total"] or 0}


def _filtro_cobros_cliente(c: Cliente) -> Q:
    return Q(cliente=c) | Q(cita__cliente=c) | Q(tatuaje__cliente=c)


def _filtro_cobros_tatuaje(t: Tatuaje) -> Q:
    return Q(tatuaje=t) | Q(cita__tatuaje=t)


def retenidos(c: Cliente):
    """Consentimientos que aún hay que conservar por ley."""
    return c.consentimientos.filter(conservar_hasta__gte=timezone.localdate())


# --- Resúmenes para el diálogo ------------------------------------------------------------------


def resumen_cliente(c: Cliente) -> dict:
    hoy = timezone.localdate()
    ret = retenidos(c).aggregate(n=Count("pk"), hasta=Max("conservar_hasta"))
    return {
        "tatuajes": c.tatuajes.count(),
        "fotos": FotoTatuaje.objects.filter(tatuaje__cliente=c).count(),
        "citas": c.citas.count(),
        "citas_futuras": c.citas.filter(inicio__date__gte=hoy).count(),
        "mensajes": c.mensajes.count(),
        "notas": c.notas_cliente.count(),
        "solicitudes": c.solicitudes.count(),
        "consentimientos": c.consentimientos.count(),
        "retenidos": ret["n"] or 0,
        "retenidos_hasta": ret["hasta"],
        "cobros": _cobros(_filtro_cobros_cliente(c)),
    }


def resumen_tatuaje(t: Tatuaje) -> dict:
    hoy = timezone.localdate()
    return {
        "fotos": t.fotos.count(),
        "citas": t.citas.count(),
        "citas_futuras": t.citas.filter(inicio__date__gte=hoy).count(),
        "mensajes": _mensajes_tatuaje(t).count(),
        "cobros": _cobros(_filtro_cobros_tatuaje(t)),
    }


# --- Piezas comunes ------------------------------------------------------------------------------


def _mensajes_tatuaje(t: Tatuaje):
    from apps.mensajeria.models import MensajePreparado

    return MensajePreparado.objects.filter(Q(tatuaje=t) | Q(cita__tatuaje=t))


def _borrar_fotos(fotos) -> int:
    n = 0
    for f in fotos:
        borrar_archivo(f.imagen)
        borrar_archivo(f.miniatura)
        f.delete()
        n += 1
    return n


def _borrar_solicitudes(solicitudes) -> int:
    n = 0
    for s in solicitudes:
        for i in s.imagenes.all():
            borrar_archivo(i.imagen)
            borrar_archivo(i.miniatura)
        s.delete()
        n += 1
    return n


def _borrar_citas(citas) -> int:
    ids = list(citas.values_list("pk", flat=True))
    if ids:
        tokens.EnlacePublico.objects.filter(proposito=tokens.EnlacePublico.Proposito.CITA, objeto_id__in=ids).delete()
    return citas.delete()[1].get("agenda.Cita", 0) if ids else 0


def _borrar_consentimientos(consentimientos) -> int:
    n = 0
    for x in consentimientos:
        borrar_archivo(x.pdf)
        borrar_archivo(x.firma)
        x.delete()
        n += 1
    return n


def _tratar_cobros(filtro: Q, borrar: bool) -> int:
    from apps.finanzas.models import Pago

    cobros = Pago.objects.filter(filtro)
    if borrar:
        return cobros.delete()[0]
    # Se quedan como ingresos anónimos: sin cliente y sin notas (podrían llevar el nombre).
    cobros.update(cliente=None, notas="")
    return 0


# --- Borrado de un tatuaje -----------------------------------------------------------------------


@transaction.atomic
def eliminar_tatuaje(t: Tatuaje, *, borrar_cobros: bool = False) -> dict:
    """Borra el tatuaje, sus fotos, sus sesiones (citas), sus mensajes y la solicitud de la que salió.

    Los consentimientos firmados son de la ficha del cliente: se conservan aunque se borre la cita.
    """
    from apps.agenda.models import SolicitudReserva
    from apps.finanzas.models import Pago

    # Si no se borran, los cobros siguen en la ficha del cliente (pierden solo el enlace al tatuaje y a la cita).
    cobros = Pago.objects.filter(_filtro_cobros_tatuaje(t)).delete()[0] if borrar_cobros else 0
    resultado = {
        "fotos": _borrar_fotos(t.fotos.all()),
        "mensajes": _mensajes_tatuaje(t).delete()[0],
        "solicitudes": _borrar_solicitudes(SolicitudReserva.objects.filter(tatuaje=t).prefetch_related("imagenes")),
        "citas": _borrar_citas(t.citas.all()),
        "cobros": cobros,
    }
    t.delete()
    return resultado


# --- Borrado de una ficha ------------------------------------------------------------------------


@transaction.atomic
def eliminar_cliente(c: Cliente, *, borrar_cobros: bool = False, borrar_retenidos: bool = False) -> dict:
    """Borra la ficha con todo lo suyo. Devuelve qué se borró (para la auditoría)."""
    from apps.agenda.models import SolicitudReserva
    from apps.mensajeria.models import MensajePreparado

    hoy = timezone.localdate()
    pk, nombres = c.pk, [x for x in (c.nombre, c.apellidos) if x]
    resultado = {"cobros": _tratar_cobros(_filtro_cobros_cliente(c), borrar_cobros)}

    fotos = FotoTatuaje.objects.filter(tatuaje__cliente=c)
    resultado["fotos"] = _borrar_fotos(fotos)
    resultado["solicitudes"] = _borrar_solicitudes(
        SolicitudReserva.objects.filter(Q(cliente=c) | Q(tatuaje__cliente=c)).distinct().prefetch_related("imagenes")
    )
    resultado["mensajes"] = MensajePreparado.objects.filter(cliente=c).delete()[0]
    resultado["citas"] = _borrar_citas(c.citas.all())
    resultado["tatuajes"] = c.tatuajes.all().delete()[1].get("clientes.Tatuaje", 0)

    if borrar_retenidos:
        a_borrar = c.consentimientos.all()
    else:
        a_borrar = c.consentimientos.filter(Q(conservar_hasta__lt=hoy) | Q(conservar_hasta__isnull=True))
    resultado["consentimientos"] = _borrar_consentimientos(a_borrar)
    quedan = c.consentimientos.count()
    resultado["consentimientos_conservados"] = quedan

    _limpiar_auditoria(pk, nombres)
    if quedan:
        _vaciar_ficha(c)
    else:
        c.delete()
    return resultado


def _vaciar_ficha(c: Cliente) -> None:
    """Deja solo una ficha oculta sin datos personales que sostiene los consentimientos en plazo legal."""
    c.notas_cliente.all().delete()
    c.lista_espera.all().delete()
    c.eventos_consentimiento.all().delete()
    if hasattr(c, "salud"):
        c.salud.delete()
    c.etiquetas.clear()
    c.nombre, c.apellidos = "Cliente", f"eliminado #{c.pk}"
    c.telefono = c.email = c.instagram = c.notas = ""
    c.fecha_nacimiento = None
    c.origen = ""
    c.marketing_consentimiento = False
    c.marketing_fecha = None
    c.marketing_origen = ""
    c.contacto_bloqueado = True
    c.anonimizado_en = timezone.now()
    c.save()


def _limpiar_auditoria(pk: int, nombres: list[str]) -> None:
    """Quita el nombre del cliente de las entradas de auditoría que lo citan (p. ej. exportaciones)."""
    entradas = RegistroAuditoria.objects.filter(objeto_tipo="clientes.cliente", objeto_id=str(pk))
    filtro = Q()
    for n in nombres:
        filtro |= Q(descripcion__icontains=n)
    if nombres:
        entradas.filter(filtro).update(descripcion=f"[datos eliminados] cliente #{pk}")


def fichas_vacias():
    """Fichas eliminadas que solo sostenían consentimientos en plazo legal y ya no tienen nada."""
    return (
        Cliente.objects.filter(anonimizado_en__isnull=False, apellidos__startswith="eliminado #")
        .annotate(
            n_consentimientos=Count("consentimientos", distinct=True),
            n_citas=Count("citas", distinct=True),
            n_tatuajes=Count("tatuajes", distinct=True),
        )
        .filter(n_consentimientos=0, n_citas=0, n_tatuajes=0)
    )
