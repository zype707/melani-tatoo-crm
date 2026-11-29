import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import servicios
from .forms import PreferenciasForm
from .models import PreferenciasNotificacion, SuscripcionPush
from .textos import ICONOS, textos

# Solo se envía a servicios push conocidos (Chrome/Edge/Android, Firefox, Safari/iPhone, Windows):
# así nadie puede registrar una dirección cualquiera y hacer que el servidor la llame.
SERVICIOS_PUSH = (".googleapis.com", ".mozilla.com", ".mozaws.net", ".push.apple.com", ".notify.windows.com")
_BASE64URL = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


def lista(request):
    prefs = PreferenciasNotificacion.de(request.user)
    vistas_antes = prefs.vistas_en or timezone.now() - timedelta(days=7)  # como en servicios.sin_leer
    avisos = []
    for n in servicios.visibles(request.user)[:60]:
        titulo, cuerpo = textos(n)
        avisos.append(
            {
                "n": n,
                "titulo": titulo,
                "cuerpo": cuerpo,
                "icono": ICONOS.get(n.tipo, "campana"),
                "nueva": n.creado_en > vistas_antes,
            }
        )
    servicios.marcar_vistas(request.user)
    return render(
        request,
        "notificaciones/lista.html",
        {
            "avisos": avisos,
            "form": PreferenciasForm(instance=prefs),
            "dispositivos": request.user.suscripciones_push.all(),
            "push_disponible": bool(servicios.clave_publica()),
        },
    )


@require_POST
def preferencias(request):
    form = PreferenciasForm(request.POST, instance=PreferenciasNotificacion.de(request.user))
    if form.is_valid():
        form.save()
        messages.success(request, _("Preferencias de avisos guardadas."))
    else:
        messages.error(request, _("Revisa las preferencias de avisos."))
    return redirect("notificaciones:lista")


def _json(request) -> dict:
    try:
        datos = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def endpoint_valido(endpoint: str) -> bool:
    if not isinstance(endpoint, str) or len(endpoint) > 1000:
        return False
    partes = urlsplit(endpoint)
    host = (partes.hostname or "").lower()
    return partes.scheme == "https" and any(host.endswith(s) or f".{host}" == s for s in SERVICIOS_PUSH)


def _clave_valida(valor, minimo: int, maximo: int) -> bool:
    return isinstance(valor, str) and minimo <= len(valor) <= maximo and bool(_BASE64URL.match(valor))


@require_POST
def suscribir(request):
    """El navegador manda su PushSubscription (JSON) tras aceptar el permiso, o al comprobarla."""
    datos = _json(request)
    endpoint = datos.get("endpoint")
    claves = datos.get("keys") if isinstance(datos.get("keys"), dict) else {}
    if not endpoint_valido(endpoint):
        return JsonResponse({"ok": False, "error": _("Servicio de notificaciones no reconocido.")}, status=400)
    if not (_clave_valida(claves.get("p256dh"), 80, 100) and _clave_valida(claves.get("auth"), 16, 30)):
        return JsonResponse({"ok": False, "error": _("Suscripción incompleta.")}, status=400)
    servicios.suscribir(
        request.user,
        endpoint=endpoint,
        p256dh=claves["p256dh"],
        auth=claves["auth"],
        dispositivo=servicios.dispositivo_de(request.headers.get("User-Agent", "")),
        idioma=get_language() or "",
    )
    return JsonResponse({"ok": True})


@require_POST
def baja(request):
    endpoint = _json(request).get("endpoint")
    if isinstance(endpoint, str):
        SuscripcionPush.objects.filter(usuario=request.user, endpoint=endpoint).delete()
    return JsonResponse({"ok": True})


@require_POST
def probar(request):
    endpoint = _json(request).get("endpoint")
    enviadas = servicios.probar(request.user, endpoint if isinstance(endpoint, str) else "")
    if request.headers.get("Content-Type", "").startswith("application/json"):
        return JsonResponse({"ok": bool(enviadas), "enviadas": enviadas})
    if enviadas:
        messages.success(request, _("Notificación de prueba enviada. Debería llegarte en unos segundos."))
    else:
        messages.error(request, _("No se pudo enviar: activa los avisos en este dispositivo y vuelve a probar."))
    return redirect("notificaciones:lista")


@require_POST
def quitar(request, pk):
    get_object_or_404(SuscripcionPush, pk=pk, usuario=request.user).delete()
    messages.success(request, _("Ese dispositivo ya no recibirá avisos."))
    return redirect("notificaciones:lista")
