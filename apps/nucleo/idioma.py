"""Idiomas: la interfaz sigue a cada persona; el contenido para clientes, a cada clienta.

- Interfaz del CRM: la elige cada usuaria (selector ES/EN, cookie) o el navegador.
- Contenido para clientes (mensajes, páginas de cita y de datos, consentimiento): el idioma de la
  clienta (``Cliente.idioma``, inglés por defecto). Los textos que escribe el estudio se guardan en
  los dos idiomas: el campo base (``cuerpo``, ``politica_senas``…) en español y su pareja ``*_en`` en
  inglés. Si falta una versión se usa la otra, para no dejar nunca un hueco.
- Páginas públicas fijas (reserva y catálogo): ``/es/…`` y ``/en/…`` fijan el idioma; sin prefijo se
  detecta del navegador (y si no se reconoce, inglés).
- ``settings.LANGUAGE_CODE`` (variable IDIOMA) queda como idioma por defecto de la interfaz y de las
  notas internas que se guardan en la ficha.
"""

from django.conf import settings
from django.utils import translation

IDIOMAS = ("es", "en")
# Idioma de una clienta nueva cuando no se sabe otro (fichas a mano, importadas, visitantes sin preferencia).
IDIOMA_CLIENTES = "en"
# Nombres propios de cada idioma: se leen igual en la interfaz en español y en inglés.
OPCIONES = [("es", "Español"), ("en", "English")]
NOMBRES = dict(OPCIONES)

NOMBRES_IA = {
    "es": "español neutro, tuteo",
    "en": "inglés de EE. UU., cercano y natural (usa «you», sin formalismos)",
}


def normalizar(codigo: str | None) -> str:
    """«en-US» → «en». Devuelve "" si no es uno de los idiomas del estudio."""
    base = (codigo or "").split("-")[0].split("_")[0].strip().lower()
    return base if base in IDIOMAS else ""


def de_cliente(cliente) -> str:
    """Idioma en el que se le escribe a una clienta (o a una solicitud de reserva)."""
    return normalizar(getattr(cliente, "idioma", "")) or IDIOMA_CLIENTES


def para(cliente_o_idioma):
    """Contexto para escribir texto que leerá esa clienta, en su idioma."""
    if isinstance(cliente_o_idioma, str):
        codigo = normalizar(cliente_o_idioma) or IDIOMA_CLIENTES
    else:
        codigo = de_cliente(cliente_o_idioma)
    return translation.override(codigo)


def contenido():
    """Contexto en el idioma del estudio (IDIOMA): notas internas que se guardan en la ficha."""
    return translation.override(settings.LANGUAGE_CODE)


def actual() -> str:
    return normalizar(translation.get_language()) or normalizar(settings.LANGUAGE_CODE) or IDIOMA_CLIENTES


def texto(obj, campo: str, idioma: str | None = None) -> str:
    """Versión en ese idioma de un texto que el estudio escribe en los dos (``campo`` y ``campo_en``).

    Si la versión pedida está vacía devuelve la otra: mejor un texto en el otro idioma que ninguno.
    """
    codigo = normalizar(idioma) or actual()
    es = getattr(obj, campo, "") or ""
    en = getattr(obj, f"{campo}_en", "") or ""
    principal, otro = (en, es) if codigo == "en" else (es, en)
    return principal if principal.strip() else otro


def tiene(obj, campo: str, idioma: str) -> bool:
    """¿Está escrita la versión en ese idioma?"""
    nombre = f"{campo}_en" if normalizar(idioma) == "en" else campo
    return bool((getattr(obj, nombre, "") or "").strip())


def idioma_usado(obj, campo: str, idioma: str | None = None) -> str:
    """En qué idioma sale de verdad ``texto(obj, campo, idioma)`` (puede ser el otro si falta la versión)."""
    codigo = normalizar(idioma) or actual()
    if tiene(obj, campo, codigo):
        return codigo
    otro = "es" if codigo == "en" else "en"
    return otro if tiene(obj, campo, otro) else codigo


def de_peticion(request) -> str:
    """Idioma para un visitante de una página pública sin idioma en la URL.

    Primero la cookie de idioma (si la tiene), luego las preferencias del navegador y, si ninguna es
    español o inglés, el idioma por defecto de las clientas.
    """
    cookie = normalizar(request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME))
    if cookie:
        return cookie
    preferencias = []
    for parte in request.META.get("HTTP_ACCEPT_LANGUAGE", "").split(","):
        trozos = parte.strip().split(";")
        if not trozos[0]:
            continue
        peso = 1.0
        for extra in trozos[1:]:
            extra = extra.strip()
            if extra.startswith("q="):
                try:
                    peso = float(extra[2:])
                except ValueError:
                    peso = 0.0
        preferencias.append((peso, trozos[0]))
    for peso, codigo in sorted(preferencias, key=lambda p: -p[0]):
        if peso > 0 and normalizar(codigo):
            return normalizar(codigo)
    return IDIOMA_CLIENTES


def idioma_ia(codigo: str | None) -> str:
    """Cómo pedirle a la IA que escriba en ese idioma."""
    base = normalizar(codigo) or normalizar(settings.LANGUAGE_CODE) or "es"
    return NOMBRES_IA.get(base, NOMBRES_IA["es"])
