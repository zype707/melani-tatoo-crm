from django.conf import settings
from django.utils.functional import SimpleLazyObject

from .idioma import actual
from .models import AjustesEstudio
from .navegacion import contadores

PREFIJOS_PUBLICOS = ("/es/", "/en/", "/reserva/", "/catalogo/", "/c/", "/d/", "/r/", "/f/")


def estudio(request):
    datos = {
        "ajustes": SimpleLazyObject(AjustesEstudio.obtener),
        "SITE_URL": settings.SITE_URL,
        # «es» o «en»: idioma en que se está pintando la página (para enlazar las páginas públicas fijas)
        "idioma_pagina": actual(),
        # Páginas para clientas: los errores (404, 429…) se pintan con la estética de la landing, no del CRM
        "pagina_publica": request.path.startswith(PREFIJOS_PUBLICOS),
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        datos["nav"] = SimpleLazyObject(lambda: contadores(request))
        datos["ia_disponible"] = SimpleLazyObject(_ia_disponible)
        datos["ayuda_ctx"] = SimpleLazyObject(lambda: _ayuda(request))
        datos["push_clave"] = _push_clave()
    return datos


def _push_clave() -> str:
    """Clave pública VAPID para que el navegador se suscriba a las notificaciones (vacía si no hay)."""
    from apps.notificaciones.servicios import clave_publica

    return clave_publica()


def _ia_disponible():
    from apps.ia.servicios import disponible

    return disponible()


def _ayuda(request):
    from .ayuda import contexto

    return contexto(request)
