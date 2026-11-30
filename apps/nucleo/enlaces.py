"""Enlaces públicos fijos del estudio: la página de reservas y el catálogo de flash.

Las direcciones no cambian nunca (se pueden poner en la bio, en la landing o en un funnel sin tener
que actualizarlas). Cada página tiene tres versiones:

- ``/reserva/``     → detecta el idioma del navegador (si no es español ni inglés, inglés);
- ``/es/reserva/``  → siempre en español;
- ``/en/reserva/``  → siempre en inglés.

Lo mismo con ``/catalogo/``. Abrir o cerrar la agenda y publicar u ocultar el catálogo se hace desde el
CRM (Solicitudes y Flash): la dirección sigue siendo la misma.

Los enlaces antiguos con token (``/r/<token>/`` y ``/f/<token>/``) redirigen a estas direcciones fijas,
así que nada de lo que ya estaba compartido deja de funcionar.
"""

from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.utils.translation import gettext_lazy as _

from . import tokens
from .idioma import IDIOMAS, NOMBRES, de_peticion, normalizar
from .models import AjustesEstudio, EnlacePublico

Proposito = EnlacePublico.Proposito

_RUTAS = {
    Proposito.RESERVA: ("reserva_auto", "reserva_publica"),
    Proposito.CATALOGO: ("catalogo_auto", "flash_publico"),
}
NOMBRES_PAGINA = {
    Proposito.RESERVA: _("Página de reservas"),
    Proposito.CATALOGO: _("Catálogo de flash"),
}


def ruta(proposito: str, idioma: str | None = None) -> str:
    """Ruta relativa (``/en/reserva/``). Sin idioma, la que lo detecta (``/reserva/``)."""
    auto, fija = _RUTAS[proposito]
    codigo = normalizar(idioma)
    return reverse(fija, kwargs={"idioma": codigo}) if codigo else reverse(auto)


def url(proposito: str, idioma: str | None = None) -> str:
    """URL absoluta, para copiar o para los mensajes."""
    return tokens.url_absoluta(ruta(proposito, idioma))


def url_reserva(idioma: str | None = None) -> str:
    return url(Proposito.RESERVA, idioma)


def url_catalogo(idioma: str | None = None) -> str:
    return url(Proposito.CATALOGO, idioma)


def activo(proposito: str, ajustes: AjustesEstudio | None = None) -> bool:
    """¿Se ve la página? Reservas: agenda abierta. Catálogo: publicado."""
    ajustes = ajustes or AjustesEstudio.obtener()
    if proposito == Proposito.RESERVA:
        return ajustes.reservas_activas
    return ajustes.flash_publico


def variantes(proposito: str) -> list[dict]:
    """Las tres direcciones de una página, para mostrarlas con su botón de copiar en el CRM."""
    filas = [{"clave": "auto", "etiqueta": _("Automático (idioma del navegador)"), "url": url(proposito)}]
    for codigo in IDIOMAS:
        filas.append({"clave": codigo, "etiqueta": NOMBRES[codigo], "url": url(proposito, codigo)})
    return filas


def redirigir_a_idioma(request, proposito: str):
    """Dirección sin idioma (``/reserva/``): redirige a la del idioma del visitante, conservando ``?flash=…``.

    La respuesta depende del navegador de cada uno: que nadie la guarde en caché.
    """
    destino = ruta(proposito, de_peticion(request))
    if request.META.get("QUERY_STRING"):
        destino += "?" + request.META["QUERY_STRING"]
    respuesta = redirect(destino)
    patch_vary_headers(respuesta, ("Accept-Language", "Cookie"))
    patch_cache_control(respuesta, private=True, max_age=0)
    return respuesta
