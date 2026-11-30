"""Variables de plantilla: {nombre}, {fecha_cita}, {zona}…"""

import re
from datetime import date

from django.conf import settings
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from apps.nucleo import enlaces, idioma
from apps.nucleo.models import AjustesEstudio
from apps.nucleo.templatetags.ui import fecha_larga, hora

PATRON = re.compile(r"\{([a-z_]+)\}")

VARIABLES = {
    "nombre": gettext_lazy("Nombre del cliente"),
    "nombre_completo": gettext_lazy("Nombre y apellidos"),
    "estudio": gettext_lazy("Nombre del estudio"),
    "artista": gettext_lazy("Tu nombre"),
    "fecha_cita": gettext_lazy("Día de la cita (jueves 27 de noviembre)"),
    "hora_cita": gettext_lazy("Hora de la cita (3:30 pm)"),
    "tipo_cita": gettext_lazy("Tipo de cita"),
    "enlace_cita": gettext_lazy("Enlace para confirmar, cancelar o cambiar la cita"),
    "tatuaje": gettext_lazy("Título del tatuaje"),
    "zona": gettext_lazy("Zona del tatuaje"),
    "aniversario": gettext_lazy("Tiempo desde el tatuaje (1 año)"),
    "dias_sesion": gettext_lazy("Días desde la sesión"),
    "fecha_destacada": gettext_lazy("Nombre de la fecha destacada"),
    "enlace_reserva": gettext_lazy("Enlace a tu página de reservas (en su idioma)"),
    "enlace_catalogo": gettext_lazy("Enlace a tu catálogo de flash (en su idioma)"),
    "enlace_datos": gettext_lazy("Enlace para que la clienta complete sus datos"),
    "instagram": gettext_lazy("Tu Instagram (@usuario)"),
    "telefono_estudio": gettext_lazy("Teléfono del estudio"),
    "direccion": gettext_lazy("Dirección del estudio"),
    "cuidados": gettext_lazy("Texto de cuidados generales"),
}


def desconocidas(cuerpo: str) -> list[str]:
    return sorted({v for v in PATRON.findall(cuerpo or "") if v not in VARIABLES})


# Variables que pueden quedar vacías sin que sea un error: una ficha importada solo con el teléfono
# no tiene nombre, y «¡Hola {nombre}!» debe quedar «¡Hola!», no «¡Hola {nombre}!».
VACIABLES = {"nombre", "nombre_completo"}
_ESPACIO_ANTES = re.compile(r"[ \t]+([,.;:!?)…])")
_ESPACIO_DESPUES = re.compile(r"([¡¿(])[ \t]+")
_COMA_HUERFANA = re.compile(r"[,;:]+(?=[.!?…)])")
_COMA_INICIAL = re.compile(r"^[ \t]*[,;:][ \t]*", re.MULTILINE)
_ESPACIOS = re.compile(r"[ \t]{2,}")


def limpiar_huecos(texto: str) -> str:
    """Arregla la puntuación que queda al quitar una variable vacía.

    «¡Hola !» → «¡Hola!» · «cumpleaños, !» → «cumpleaños!» · «, ya van dos semanas» → «Ya van dos semanas».
    """
    texto = _ESPACIO_ANTES.sub(r"\1", texto)
    texto = _ESPACIO_DESPUES.sub(r"\1", texto)
    texto = _COMA_HUERFANA.sub("", texto)
    texto = _COMA_INICIAL.sub("", texto)
    texto = _ESPACIOS.sub(" ", texto)
    texto = "\n".join(linea.strip() for linea in texto.split("\n")).strip()
    for i, c in enumerate(texto):  # mayúscula inicial si el texto empezaba por la variable
        if c.isalpha():
            return texto[:i] + c.upper() + texto[i + 1 :]
        if c not in "¡¿\"«'":
            break
    return texto


def renderizar(cuerpo: str, contexto: dict) -> str:
    """Sustituye las variables conocidas; las que falten se quedan tal cual
    para que se vean en la vista previa y se puedan corregir (salvo el nombre, ver VACIABLES)."""
    vaciadas = False

    def sustituir(m):
        nonlocal vaciadas
        valor = contexto.get(m.group(1))
        if callable(valor):
            valor = valor()
        if valor in (None, "") and m.group(1) in VACIABLES and m.group(1) in contexto:
            vaciadas = True
            return ""
        return m.group(0) if valor in (None, "") else str(valor)

    texto = PATRON.sub(sustituir, cuerpo or "")
    return limpiar_huecos(texto) if vaciadas else texto.strip()


def _tiempo(desde: date, hasta: date) -> str:
    anios = hasta.year - desde.year - ((hasta.month, hasta.day) < (desde.month, desde.day))
    if anios >= 1:
        return ngettext("%(n)d año", "%(n)d años", anios) % {"n": anios}
    meses = max(1, (hasta.year - desde.year) * 12 + hasta.month - desde.month)
    return ngettext("%(n)d mes", "%(n)d meses", meses) % {"n": meses}


def _enlace_datos(cliente) -> str:
    if not getattr(cliente, "pk", None):
        return ""
    from apps.clientes.datos import enlace_datos

    return enlace_datos(cliente)


def contexto(
    cliente, *, cita=None, tatuaje=None, fecha_destacada=None, hoy: date | None = None, codigo: str | None = None
) -> dict:
    """Contexto de variables. Los valores costosos (enlaces) se calculan solo si se usan.

    Los valores van dentro de mensajes para clientes, así que se escriben en el idioma de la clienta
    (``Cliente.idioma``, o ``codigo`` si se pide otro), no en el de la interfaz de quien mira: fechas,
    zona del tatuaje, texto de cuidados y enlaces (``/en/reserva/`` o ``/es/reserva/``).
    """
    codigo = idioma.normalizar(codigo) or idioma.de_cliente(cliente)
    with translation.override(codigo):
        return _contexto(cliente, cita=cita, tatuaje=tatuaje, fecha_destacada=fecha_destacada, hoy=hoy, codigo=codigo)


def _contexto(cliente, *, cita, tatuaje, fecha_destacada, hoy, codigo) -> dict:
    hoy = hoy or timezone.localdate()
    ajustes = AjustesEstudio.obtener()
    tatuaje = tatuaje or (cita.tatuaje if cita else None)
    datos = {
        "nombre": cliente.nombre,
        "nombre_completo": cliente.nombre_real,
        "estudio": ajustes.nombre,
        "artista": ajustes.firma,
        "instagram": f"@{ajustes.instagram}" if ajustes.instagram else "",
        "telefono_estudio": ajustes.telefono,
        "direccion": ajustes.direccion,
        "cuidados": ajustes.texto("texto_cuidados", codigo),
        "enlace_reserva": lambda: enlaces.url_reserva(codigo),
        "enlace_catalogo": lambda: enlaces.url_catalogo(codigo),
        "enlace_datos": lambda: _enlace_datos(cliente),
        "fecha_destacada": idioma.texto(fecha_destacada, "nombre", codigo) if fecha_destacada else "",
    }
    if cita is not None:
        from apps.agenda.servicios import enlace_cita

        datos.update(
            fecha_cita=fecha_larga(cita.inicio),
            hora_cita=hora(cita.inicio),
            tipo_cita=cita.tipo.nombre_para(codigo),
            enlace_cita=lambda: enlace_cita(cita),
            dias_sesion=(hoy - timezone.localtime(cita.inicio).date()).days,
        )
    if tatuaje is not None:
        datos.update(tatuaje=tatuaje.titulo, zona=tatuaje.get_zona_display().lower() if tatuaje.zona else "")
        if tatuaje.fecha_aniversario:
            datos["aniversario"] = _tiempo(tatuaje.fecha_aniversario, hoy)
    return datos


def contexto_ejemplo(codigo: str | None = None) -> dict:
    """Para la vista previa de plantillas, con datos de ejemplo en ese idioma (por defecto, el del estudio)."""
    ajustes = AjustesEstudio.obtener()
    codigo = idioma.normalizar(codigo) or idioma.normalizar(settings.LANGUAGE_CODE) or "es"
    with translation.override(codigo):
        return {
            "nombre": "Lucía" if codigo == "es" else "Lucy",
            "nombre_completo": "Lucía Méndez" if codigo == "es" else "Lucy Mendez",
            "estudio": ajustes.nombre,
            "artista": ajustes.firma,
            "fecha_cita": _("jueves 27 de noviembre"),
            "hora_cita": "3:30 pm",
            "tipo_cita": _("Sesión"),
            "enlace_cita": f"{settings.SITE_URL}/c/…",
            "tatuaje": _("Manga botánica"),
            "zona": _("antebrazo"),
            "aniversario": ngettext("%(n)d año", "%(n)d años", 1) % {"n": 1},
            "dias_sesion": 3,
            "fecha_destacada": _("Navidad"),
            "enlace_reserva": enlaces.url_reserva(codigo),
            "enlace_catalogo": enlaces.url_catalogo(codigo),
            "enlace_datos": f"{settings.SITE_URL}/d/…",
            "instagram": f"@{ajustes.instagram}" if ajustes.instagram else "@tuestudio",
            "telefono_estudio": ajustes.telefono or "(407) 555-0100",
            "direccion": ajustes.direccion or _("Calle Ejemplo 123"),
            "cuidados": ajustes.texto("texto_cuidados", codigo),
        }
