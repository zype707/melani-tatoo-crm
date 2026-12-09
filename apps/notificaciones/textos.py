"""Títulos y textos de cada notificación, generados al mostrarla (en el idioma de quien la lee).

Con `privada=True` (preferencia «ocultar nombres») el texto no lleva nombres de clientas ni detalles:
es lo que se ve en la pantalla de bloqueo del móvil.
"""

from django.utils import translation
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.nucleo.templatetags.ui import fecha_corta, hora

from .models import Notificacion

T = Notificacion.Tipo

# Tipo de notificación → grupo de preferencias (lo que cada usuaria puede silenciar).
GRUPOS = {
    T.RESUMEN: "resumen",
    T.SOLICITUD: "solicitud",
    T.CITA_CONFIRMADA: "citas",
    T.CITA_CANCELADA: "citas",
    T.CITA_CAMBIO: "citas",
    T.DATOS: "datos",
    T.SISTEMA: "sistema",
    T.PRUEBA: "sistema",
}

ICONOS = {
    T.RESUMEN: "lista",
    T.SOLICITUD: "bandeja",
    T.CITA_CONFIRMADA: "check",
    T.CITA_CANCELADA: "x",
    T.CITA_CAMBIO: "reloj",
    T.DATOS: "usuario",
    T.SISTEMA: "alerta",
    T.PRUEBA: "campana",
}


def _cuando(datos: dict) -> dict:
    momento = parse_datetime(datos.get("inicio") or "")
    if not momento:
        return {"fecha": "", "hora": ""}
    return {"fecha": fecha_corta(momento), "hora": hora(momento)}


def textos(n: Notificacion, *, idioma: str | None = None, privada: bool = False) -> tuple[str, str]:
    if idioma:
        with translation.override(idioma):
            return _textos(n, privada)
    return _textos(n, privada)


def _textos(n: Notificacion, privada: bool) -> tuple[str, str]:
    d = n.datos or {}
    nombre = d.get("nombre") or _("Una clienta")
    if n.tipo == T.SOLICITUD:
        titulo = _("Solicitud de reserva nueva")
        if privada:
            return titulo, _("Tienes una solicitud nueva por revisar.")
        resumen = d.get("resumen") or ""
        return titulo, (_("%(nombre)s: «%(resumen)s»") % {"nombre": nombre, "resumen": resumen}) if resumen else nombre
    if n.tipo == T.CITA_CONFIRMADA:
        titulo = _("Cita confirmada")
        if privada:
            return titulo, _("Una clienta ha confirmado su cita.")
        return titulo, _("%(nombre)s confirmó su cita del %(fecha)s a las %(hora)s.") % {"nombre": nombre, **_cuando(d)}
    if n.tipo == T.CITA_CANCELADA:
        titulo = _("Cita cancelada")
        if privada:
            return titulo, _("Una clienta ha cancelado su cita: tienes un hueco libre.")
        return titulo, _("%(nombre)s canceló su cita del %(fecha)s a las %(hora)s. Tienes un hueco que ofrecer.") % {
            "nombre": nombre,
            **_cuando(d),
        }
    if n.tipo == T.CITA_CAMBIO:
        titulo = _("Piden cambiar una cita")
        if privada:
            return titulo, _("Una clienta pide otra fecha para su cita.")
        texto = (d.get("texto") or "").strip()
        base = _("%(nombre)s quiere cambiar su cita del %(fecha)s.") % {"nombre": nombre, **_cuando(d)}
        return titulo, f"{base} «{texto}»" if texto else base
    if n.tipo == T.DATOS:
        titulo = _("Ficha completada")
        if privada:
            return titulo, _("Una clienta ha completado sus datos.")
        from apps.clientes.datos import etiquetas

        return titulo, _("%(nombre)s completó: %(campos)s.") % {
            "nombre": nombre,
            "campos": etiquetas(d.get("campos") or []),
        }
    if n.tipo == T.RESUMEN:
        return _resumen(d)
    if n.tipo == T.PRUEBA:
        return _("Notificaciones activadas"), _(
            "Así te avisaré de solicitudes nuevas, cambios en las citas y de tu resumen del día."
        )
    return _sistema(d)


def _resumen(d: dict) -> tuple[str, str]:
    titulo = _("Tu día en %(estudio)s") % {"estudio": d["estudio"]} if d.get("estudio") else _("Tu día")
    partes = []
    citas = d.get("citas") or 0
    if citas:
        texto = ngettext("%(n)s cita", "%(n)s citas", citas) % {"n": citas}
        if d.get("primera"):
            texto += " " + _("(la primera a las %(hora)s)") % {"hora": _cuando({"inicio": d["primera"]})["hora"]}
        partes.append(texto)
    mensajes = d.get("mensajes") or 0
    if mensajes:
        texto = ngettext("%(n)s mensaje por enviar", "%(n)s mensajes por enviar", mensajes) % {"n": mensajes}
        extra = []
        if d.get("datos"):
            extra.append(ngettext("%(n)s para pedir datos", "%(n)s para pedir datos", d["datos"]) % {"n": d["datos"]})
        if d.get("reactivaciones"):
            extra.append(
                ngettext("%(n)s de reactivación", "%(n)s de reactivación", d["reactivaciones"])
                % {"n": d["reactivaciones"]}
            )
        if extra:
            texto += f" ({', '.join(extra)})"
        partes.append(texto)
    if d.get("solicitudes"):
        partes.append(
            ngettext("%(n)s solicitud nueva", "%(n)s solicitudes nuevas", d["solicitudes"]) % {"n": d["solicitudes"]}
        )
    if d.get("por_confirmar"):
        partes.append(
            ngettext("%(n)s cita sin confirmar", "%(n)s citas sin confirmar", d["por_confirmar"])
            % {"n": d["por_confirmar"]}
        )
    return titulo, " · ".join(partes) or _("Hoy no tienes nada pendiente.")


def _sistema(d: dict) -> tuple[str, str]:
    evento = d.get("evento")
    detalle = d.get("detalle") or ""
    if evento == "copia":
        return _("La copia de seguridad ha fallado"), _(
            "La tarea «%(detalle)s» no se completó. Revisa el registro del servicio en Render."
        ) % {"detalle": detalle}
    if evento == "disco":
        return _("El disco del servidor se está llenando"), _(
            "Ya está al %(detalle)s. Amplíalo en Render (servicio › Disks) antes de que se llene: sin espacio "
            "no se guardan fotos, firmas ni copias."
        ) % {"detalle": detalle}
    if evento == "generador":
        return _("Mensajes de hoy incompletos"), _(
            "No se pudieron preparar los mensajes de «%(detalle)s». El resto de la bandeja está bien."
        ) % {"detalle": detalle}
    if evento == "ia_cuota":
        return _("Límite de IA alcanzado"), _(
            "Has llegado a las %(detalle)s consultas de IA de este mes. Puedes subir el límite en Ajustes."
        ) % {"detalle": detalle}
    return _("Aviso del sistema"), detalle
