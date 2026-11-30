"""Enlace para que una clienta complete su propia ficha (campañas «Completar datos»).

Cada mensaje lleva un enlace personal (`/d/<token>/`, 256 bits, caduca a los DIAS_ENLACE días). La
página solo pide lo que falta y **nunca sobrescribe** lo que ya está guardado: así un enlace reenviado
no sirve para cambiar el teléfono o el email de nadie. Lo único que se puede cambiar es la preferencia
de canal, el idioma en el que se le escribe y la suscripción a promociones (alta o baja, queda registrada
con su origen).
"""

from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from apps.nucleo import idioma, tokens

from .models import Cliente, NotaCliente, OrigenConsentimiento

DIAS_ENLACE = 60

# Etiquetas de lo que le falta a una ficha (claves de Cliente.datos_que_faltan) y de lo que se completa.
ETIQUETAS = {
    "nombre": _("nombre"),
    "apellidos": _("apellidos"),
    "telefono": _("teléfono"),
    "email": _("email"),
    "email_o_instagram": _("email o Instagram"),
    "instagram": _("Instagram"),
    "fecha_nacimiento": _("cumpleaños"),
    "canal_preferido": _("canal preferido"),
    "idioma": _("idioma"),
    "promociones_alta": _("acepta promociones"),
    "promociones_baja": _("baja de promociones"),
}


def etiquetas(claves) -> str:
    return ", ".join(str(ETIQUETAS.get(c, c)) for c in claves)


def enlace_datos(cliente: Cliente, dias: int = DIAS_ENLACE) -> str:
    """Crea un enlace nuevo (el token solo se guarda cifrado, así que no se puede reutilizar uno anterior)."""
    _x, token = tokens.crear_enlace(tokens.EnlacePublico.Proposito.DATOS, objeto_id=cliente.pk, dias=dias)
    return tokens.url_absoluta(reverse("datos_publico", args=[token]))


def cliente_del_enlace(token: str) -> Cliente | None:
    enlace = tokens.resolver(tokens.EnlacePublico.Proposito.DATOS, token, contar_uso=False)
    if enlace is None:
        return None
    return Cliente.objects.activos().filter(pk=enlace.objeto_id).first()


@transaction.atomic
def completar(cliente: Cliente, datos: dict) -> list[str]:
    """Guarda lo que la clienta ha rellenado. Devuelve las claves de lo que cambió."""
    cliente = Cliente.objects.select_for_update().get(pk=cliente.pk)
    cambios = []
    for campo in ("nombre", "apellidos", "telefono", "email", "instagram", "fecha_nacimiento"):
        valor = datos.get(campo)
        if valor and not getattr(cliente, campo):
            setattr(cliente, campo, valor)
            cambios.append(campo)
    canal = datos.get("canal_preferido")
    if canal in Cliente.Canal.values and canal != cliente.canal_preferido:
        cliente.canal_preferido = canal
        cambios.append("canal_preferido")
    idioma_nuevo = idioma.normalizar(datos.get("idioma"))
    if idioma_nuevo and idioma_nuevo != cliente.idioma:
        cliente.idioma = idioma_nuevo
        cambios.append("idioma")
    if cambios:
        cliente.save(update_fields=[*cambios, "actualizado_en"])
    if "idioma" in cambios:
        from apps.mensajeria.servicios import reidiomar_pendientes

        reidiomar_pendientes(cliente)

    with idioma.contenido():  # lo guardado queda en el idioma del estudio, no en el de la clienta
        nota = str(_("Desde su enlace de datos"))
    if datos.get("acepta_promociones") and not cliente.marketing_consentimiento and not cliente.contacto_bloqueado:
        cliente.dar_consentimiento(OrigenConsentimiento.DATOS, notas=nota)
        cambios.append("promociones_alta")
    elif datos.get("baja_promociones") and cliente.marketing_consentimiento:
        cliente.retirar_consentimiento(OrigenConsentimiento.PETICION_BAJA, notas=nota)
        from apps.mensajeria.servicios import descartar_promocionales

        descartar_promocionales(cliente)
        cambios.append("promociones_baja")

    if cambios:
        with idioma.contenido():
            texto = str(_("Completó su ficha desde el enlace: %(campos)s.")) % {"campos": etiquetas(cambios)}
        NotaCliente.objects.create(cliente=cliente, origen=NotaCliente.Origen.DATOS, texto=texto)
        _notificar(cliente, cambios)
    return cambios


def _notificar(cliente: Cliente, cambios: list[str]) -> None:
    from apps.notificaciones import servicios as notificaciones

    notificaciones.notificar(
        "datos",
        {"nombre": cliente.nombre_corto, "campos": cambios},
        url=reverse("clientes:ficha", args=[cliente.pk]),
    )
