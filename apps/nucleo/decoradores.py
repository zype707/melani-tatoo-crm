import functools

from django.core.exceptions import PermissionDenied
from django.utils import translation
from django.utils.translation import gettext as _


def vista_publica(vista):
    """Marca una vista como accesible sin sesión (el middleware la deja pasar)."""
    vista.vista_publica = True
    return vista


def solo_propietaria(vista):
    """Acciones sensibles reservadas a la propietaria (no a una ayudante)."""

    @functools.wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not getattr(request.user, "es_propietaria", False):
            raise PermissionDenied(_("Solo la propietaria del estudio puede hacer esto."))
        return vista(request, *args, **kwargs)

    return envoltura


def idioma_en_url(vista):
    """Páginas públicas con el idioma en la dirección (``/es/…`` o ``/en/…``): se sirven siempre en ese
    idioma, sea cual sea el del navegador o la cookie. La vista recibe ``idioma`` como argumento."""

    @functools.wraps(vista)
    def envoltura(request, *args, idioma: str, **kwargs):
        with translation.override(idioma):
            request.LANGUAGE_CODE = idioma
            respuesta = vista(request, *args, idioma=idioma, **kwargs)
        respuesta.headers["Content-Language"] = idioma
        return respuesta

    return envoltura


def idioma_de_cliente(request, cliente) -> str:
    """Idioma de una página con enlace personal (cita, datos, consentimiento): el que pida la dirección
    (``?lang=en``, el selector ES/EN) o, si no, el de la clienta."""
    from .idioma import de_cliente, normalizar

    return normalizar(request.GET.get("lang")) or de_cliente(cliente)
