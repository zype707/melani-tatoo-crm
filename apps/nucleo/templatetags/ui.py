"""Etiquetas y filtros de interfaz (cargados como builtins en todas las plantillas)."""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import phonenumbers
from django import template
from django.conf import settings
from django.templatetags.static import static
from django.utils import timezone
from django.utils.dateformat import format as dformat
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

register = template.Library()


@register.simple_tag
def icono(nombre: str, clase: str = "", etiqueta: str = ""):
    """Icono del sprite SVG propio. Con `etiqueta` se anuncia a lectores de pantalla."""
    if etiqueta:
        return format_html(
            '<svg class="icono {}" role="img" aria-label="{}"><use href="{}#i-{}"></use></svg>',
            clase,
            etiqueta,
            static("img/iconos.svg"),
            nombre,
        )
    return format_html(
        '<svg class="icono {}" aria-hidden="true" focusable="false"><use href="{}#i-{}"></use></svg>',
        clase,
        static("img/iconos.svg"),
        nombre,
    )


@register.simple_tag(takes_context=True)
def nav_activo(context, *espacios):
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    if match and match.namespace in espacios:
        return mark_safe('aria-current="page"')
    return ""


# --- Dinero y números ---------------------------------------------------------


def _decimal(valor):
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return None


@register.filter
def dinero(valor, decimales="auto"):
    d = _decimal(valor)
    if d is None:
        return "—"
    negativo = d < 0
    d = abs(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if decimales == "auto" and d == d.to_integral_value():
        texto = f"{int(d):,}"
    else:
        texto = f"{d:,.2f}"
    return f"{'−' if negativo else ''}{settings.SIMBOLO_MONEDA}{texto}"


@register.filter
def porcentaje(valor, decimales=0):
    if valor is None:
        return "—"
    try:
        return f"{float(valor) * 100:.{int(decimales)}f} %"
    except (TypeError, ValueError):
        return "—"


# --- Fechas -------------------------------------------------------------------


def _local(valor):
    if isinstance(valor, datetime):
        return timezone.localtime(valor) if timezone.is_aware(valor) else valor
    return valor


@register.filter
def hora(valor):
    valor = _local(valor)
    if not valor:
        return ""
    h = valor.hour % 12 or 12
    return f"{h}:{valor.minute:02d} {'am' if valor.hour < 12 else 'pm'}"


@register.filter
def fecha_corta(valor):
    """«jue 27 nov» (añade el año si no es el actual)."""
    valor = _local(valor)
    if not valor:
        return ""
    texto = dformat(valor, _("D j M"))
    if valor.year != timezone.localdate().year:
        texto += f" {valor.year}"
    return texto


@register.filter
def fecha_larga(valor):
    """«jueves 27 de noviembre» (con año si no es el actual)."""
    valor = _local(valor)
    if not valor:
        return ""
    texto = dformat(valor, _(r"l j \d\e F"))
    if valor.year != timezone.localdate().year:
        texto += _(" de %(anio)s") % {"anio": valor.year}
    return texto


@register.filter
def fecha_numerica(valor):
    valor = _local(valor)
    return dformat(valor, _("d/m/Y")) if valor else ""


@register.filter
def relativo(valor):
    """«hoy», «mañana», «hace 3 días», «en 2 meses»."""
    valor = _local(valor)
    if not valor:
        return ""
    dia = valor.date() if isinstance(valor, datetime) else valor
    dias = (dia - timezone.localdate()).days
    if dias == 0:
        return _("hoy")
    if dias == 1:
        return _("mañana")
    if dias == -1:
        return _("ayer")
    n = abs(dias)
    if n < 30:
        cantidad = ngettext("%(n)d día", "%(n)d días", n) % {"n": n}
    elif n < 365:
        meses = round(n / 30.4)
        cantidad = ngettext("%(n)d mes", "%(n)d meses", meses) % {"n": meses}
    else:
        anios = n // 365
        cantidad = ngettext("%(n)d año", "%(n)d años", anios) % {"n": anios}
    return (_("en %(cantidad)s") if dias > 0 else _("hace %(cantidad)s")) % {"cantidad": cantidad}


@register.filter
def edad(fecha_nacimiento):
    if not isinstance(fecha_nacimiento, date):
        return ""
    hoy = timezone.localdate()
    return hoy.year - fecha_nacimiento.year - ((hoy.month, hoy.day) < (fecha_nacimiento.month, fecha_nacimiento.day))


@register.filter
def duracion(minutos):
    try:
        minutos = int(minutos)
    except (TypeError, ValueError):
        return ""
    h, m = divmod(minutos, 60)
    if h and m:
        return f"{h} h {m} min"
    return f"{h} h" if h else f"{m} min"


# --- Personas -------------------------------------------------------------------


@register.filter
def telefono(valor):
    if not valor:
        return ""
    try:
        numero = phonenumbers.parse(valor, settings.REGION_TELEFONO)
        region = phonenumbers.region_code_for_number(numero)
        formato = (
            phonenumbers.PhoneNumberFormat.NATIONAL
            if region == settings.REGION_TELEFONO
            else phonenumbers.PhoneNumberFormat.INTERNATIONAL
        )
        return phonenumbers.format_number(numero, formato)
    except phonenumbers.NumberParseException:
        return valor


@register.filter
def iniciales(texto):
    # «ink_mels» → «IM»: guiones bajos, puntos y guiones también separan palabras.
    partes = [p for p in re.split(r"[\s_.\-]+", str(texto or "")) if p[:1].isalpha()]
    return ("".join(p[0] for p in partes[:2]) or "·").upper()


@register.filter
def obtener(diccionario, clave):
    try:
        return diccionario.get(clave)
    except AttributeError:
        return None


# --- Ayuda ------------------------------------------------------------------------------


@register.filter
def ayuda_marcado(texto):
    """Texto de ayuda con [[boton]] dibujado como el botón real y **negritas** (ver apps/nucleo/ayuda.py)."""
    from apps.nucleo.ayuda import marcado

    return marcado(texto)


# --- Idiomas de las páginas para clientas -------------------------------------------------------------


@register.filter
def en_idioma(obj, campo: str) -> str:
    """Texto que el estudio escribe en los dos idiomas, en el de la página: ``{{ ajustes|en_idioma:"politica_senas" }}``."""
    from apps.nucleo.idioma import texto

    return texto(obj, campo)


@register.simple_tag(takes_context=True)
def enlaces_idioma(context) -> list[dict]:
    """Selector ES/EN de las páginas públicas y personales: enlaces (no un formulario) a la misma página
    en el otro idioma. En las fijas (``/es/reserva/``) cambia el prefijo; en las de token, añade ``?lang=``."""
    from django.urls import NoReverseMatch, reverse

    from apps.nucleo.idioma import IDIOMAS, NOMBRES, actual

    request = context.get("request")
    if request is None:
        return []
    match = getattr(request, "resolver_match", None)
    codigo_actual = actual()
    enlaces = []
    for codigo in IDIOMAS:
        parametros = request.GET.copy()
        parametros.pop("hecho", None)
        ruta = request.path
        if match and "idioma" in match.kwargs:
            try:
                ruta = reverse(match.view_name, kwargs={**match.kwargs, "idioma": codigo})
            except NoReverseMatch:
                parametros["lang"] = codigo
        else:
            parametros["lang"] = codigo
        consulta = parametros.urlencode()
        enlaces.append(
            {
                "codigo": codigo,
                "nombre": NOMBRES[codigo],
                "url": f"{ruta}?{consulta}" if consulta else ruta,
                "activo": codigo == codigo_actual,
            }
        )
    return enlaces
