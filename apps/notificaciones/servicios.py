"""Crear avisos y enviarlos por Web Push.

- `notificar(tipo, datos, url=..., clave=...)` guarda el aviso (centro de avisos) y lo envía al
  momento a los dispositivos suscritos de cada usuaria que no haya silenciado ese grupo.
- Las claves VAPID salen de `SECRET_KEY` (derivación HMAC-SHA256 sobre P-256), así que no hay nada
  que configurar en Render: todo (web y tareas programadas) corre en el mismo servicio y firma con la
  misma clave. Con `VAPID_PRIVATE_KEY` se puede usar una clave propia. Si cambia la
  clave, los navegadores se vuelven a suscribir solos al abrir la app (ver app.js).
- El envío nunca rompe la acción que lo provoca: cualquier error se registra y se sigue.
- En la web se envía en un hilo aparte (la clienta que envía una solicitud no espera al servicio
  push); en los comandos y en los tests, en el mismo hilo.
"""

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
from datetime import date, timedelta
from functools import lru_cache

from django.conf import settings
from django.db import IntegrityError, connections, transaction
from django.utils import timezone

from .models import Notificacion, PreferenciasNotificacion, SuscripcionPush
from .textos import GRUPOS, textos

log = logging.getLogger("estudio.notificaciones")

_ORDEN_P256 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
MAX_SUSCRIPCIONES_USUARIA = 10
MAX_FALLOS = 15  # tras tantos fallos seguidos (no 404/410) se da el dispositivo por perdido
TTL = {Notificacion.Tipo.RESUMEN: 6 * 3600}  # el resumen caduca a las 6 h; el resto, a las 24 h
TTL_DEFECTO = 24 * 3600


# --- Claves VAPID ---------------------------------------------------------------------------------


def _b64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _desde_b64url(texto: str) -> bytes:
    texto = texto.strip()
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


@lru_cache(maxsize=4)
def _clave_privada(secreto: str, explicita: str):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    if explicita:
        texto = explicita.strip().replace("\\n", "\n")
        if texto.startswith("-----BEGIN"):
            return serialization.load_pem_private_key(texto.encode(), password=None)
        bruto = _desde_b64url(texto)
        if len(bruto) == 32:  # clave «raw» en base64url (la que dan los generadores de VAPID)
            return ec.derive_private_key(int.from_bytes(bruto, "big"), ec.SECP256R1())
        return serialization.load_der_private_key(bruto, password=None)
    semilla = hmac.new(secreto.encode(), b"ink-mels/web-push/vapid-p256/v1", hashlib.sha256).digest()
    return ec.derive_private_key(int.from_bytes(semilla, "big") % (_ORDEN_P256 - 1) + 1, ec.SECP256R1())


def clave_privada():
    return _clave_privada(settings.SECRET_KEY, settings.VAPID_PRIVATE_KEY)


@lru_cache(maxsize=4)
def _clave_publica(secreto: str, explicita: str) -> str:
    from cryptography.hazmat.primitives import serialization

    publica = _clave_privada(secreto, explicita).public_key()
    return _b64url(publica.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def clave_publica() -> str:
    """La clave que el navegador necesita para suscribirse (applicationServerKey)."""
    try:
        return _clave_publica(settings.SECRET_KEY, settings.VAPID_PRIVATE_KEY)
    except Exception:  # una VAPID_PRIVATE_KEY mal pegada no debe tumbar la web
        log.exception("VAPID_PRIVATE_KEY no es válida: las notificaciones push están desactivadas")
        return ""


def _contacto() -> str:
    """Claim «sub» de VAPID: a quién avisar si hay problemas (Apple exige mailto: o https:)."""
    if settings.VAPID_CONTACTO:
        return settings.VAPID_CONTACTO
    if settings.SITE_URL.startswith("https://"):
        return settings.SITE_URL
    from apps.nucleo.models import AjustesEstudio

    email = AjustesEstudio.obtener().email
    return f"mailto:{email}" if email else "mailto:avisos@example.com"


# --- Crear avisos -----------------------------------------------------------------------------------


def notificar(
    tipo: str,
    datos: dict | None = None,
    *,
    url: str = "",
    clave: str | None = None,
    solo_propietaria: bool = False,
    push: bool = True,
) -> Notificacion | None:
    """Guarda el aviso y lo envía. Con `clave`, un mismo evento solo se avisa una vez. Nunca lanza."""
    try:
        valores = {"tipo": tipo, "datos": datos or {}, "url": url[:300], "solo_propietaria": solo_propietaria}
        with transaction.atomic():
            if clave:
                n, creada = Notificacion.objects.get_or_create(clave=clave[:120], defaults=valores)
                if not creada:
                    return None
            else:
                n = Notificacion.objects.create(**valores)
    except IntegrityError:
        return None  # otro proceso guardó el mismo aviso a la vez
    except Exception:
        log.exception("No se pudo guardar el aviso %s", tipo)
        return None
    if push:
        _al_confirmar(lambda: _difundir_seguro(n))
    return n


def _al_confirmar(funcion) -> None:
    """Se envía cuando el evento ya está guardado de verdad (si se deshace, no se avisa)."""
    transaction.on_commit(funcion)


def _difundir_seguro(n: Notificacion) -> None:
    try:
        difundir(n)
    except Exception:
        log.exception("No se pudo enviar el aviso %s", n.pk)


# --- Envío push -------------------------------------------------------------------------------------


def _preferencias(usuario) -> PreferenciasNotificacion:
    try:
        return usuario.preferencias_notificacion
    except PreferenciasNotificacion.DoesNotExist:
        return PreferenciasNotificacion(usuario=usuario)


def _envios(n: Notificacion, suscripciones) -> list[dict]:
    grupo = GRUPOS.get(n.tipo, "sistema")
    contacto = _contacto()
    urgencia = "normal" if n.tipo == Notificacion.Tipo.RESUMEN else "high"
    envios = []
    for s in suscripciones:
        usuario = s.usuario
        if not usuario.is_active or (n.solo_propietaria and not usuario.es_propietaria):
            continue
        prefs = _preferencias(usuario)
        if n.tipo != Notificacion.Tipo.PRUEBA and not prefs.quiere(grupo):
            continue
        titulo, cuerpo = textos(n, idioma=prefs.idioma or settings.LANGUAGE_CODE, privada=prefs.privadas)
        carga = {
            "titulo": titulo,
            "cuerpo": cuerpo,
            "url": n.url or "/notificaciones/",
            "etiqueta": "resumen" if n.tipo == Notificacion.Tipo.RESUMEN else f"{n.tipo}-{n.pk}",
            "ts": int(n.creado_en.timestamp() * 1000),
        }
        envios.append(
            {
                "id": s.pk,
                "endpoint": s.endpoint,
                "keys": {"p256dh": s.p256dh, "auth": s.auth},
                "carga": json.dumps(carga, ensure_ascii=False),
                "urgencia": urgencia,
                "ttl": TTL.get(n.tipo, TTL_DEFECTO),
                "contacto": contacto,
            }
        )
    return envios


def difundir(n: Notificacion, *, usuarios=None, suscripciones=None, en_segundo_plano: bool | None = None) -> int:
    """Envía el aviso a los dispositivos que corresponda. Devuelve cuántos envíos se lanzaron."""
    if not clave_publica():
        return 0
    if suscripciones is None:
        suscripciones = SuscripcionPush.objects.select_related("usuario", "usuario__preferencias_notificacion")
        if usuarios is not None:
            suscripciones = suscripciones.filter(usuario__in=usuarios)
    envios = _envios(n, suscripciones)
    if not envios:
        return 0
    if settings.NOTIFICACIONES_SEGUNDO_PLANO if en_segundo_plano is None else en_segundo_plano:
        # No es daemon: si el proceso termina (p. ej. un cron), espera a que se envíe.
        threading.Thread(target=_enviar_en_hilo, args=(envios,), name="push", daemon=False).start()
        return len(envios)
    return enviar(envios)


def _enviar_en_hilo(envios: list[dict]) -> None:
    try:
        enviar(envios)
    except Exception:
        log.exception("Fallo enviando notificaciones push")
    finally:
        connections.close_all()


def enviar(envios: list[dict]) -> int:
    """Envía y actualiza el estado de cada suscripción. Devuelve cuántos llegaron al servicio push."""
    ok, caducadas, fallidas = [], [], []
    for e in envios:
        resultado = enviar_uno(e)
        {"ok": ok, "caducada": caducadas}.get(resultado, fallidas).append(e["id"])
    ahora = timezone.now()
    if ok:
        SuscripcionPush.objects.filter(pk__in=ok).update(usado_en=ahora, fallos=0)
    if caducadas:
        SuscripcionPush.objects.filter(pk__in=caducadas).delete()
    if fallidas:
        for s in SuscripcionPush.objects.filter(pk__in=fallidas):
            s.fallos += 1
            if s.fallos >= MAX_FALLOS:
                s.delete()
            else:
                s.save(update_fields=["fallos"])
    return len(ok)


def enviar_uno(envio: dict) -> str:
    """Un envío Web Push. Devuelve "ok", "caducada" (el navegador ya no existe) o "error"."""
    from py_vapid import Vapid02
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={"endpoint": envio["endpoint"], "keys": envio["keys"]},
            data=envio["carga"],
            vapid_private_key=Vapid02(private_key=clave_privada()),
            vapid_claims={"sub": envio["contacto"]},  # dict nuevo: pywebpush le añade «aud» de cada servicio
            ttl=envio["ttl"],
            headers={"Urgency": envio["urgencia"]},
            timeout=10,
        )
        return "ok"
    except WebPushException as exc:
        estado = getattr(getattr(exc, "response", None), "status_code", None)
        if estado in (404, 410):
            return "caducada"
        log.warning("Push rechazado (%s): %s", estado, str(exc)[:200])
        return "error"
    except Exception:
        log.exception("Error enviando push")
        return "error"


# --- Suscripciones ----------------------------------------------------------------------------------


def suscribir(
    usuario, *, endpoint: str, p256dh: str, auth: str, dispositivo: str = "", idioma: str = ""
) -> SuscripcionPush:
    """Alta (o actualización) de un dispositivo. Si el navegador era de otra usuaria, pasa a esta."""
    sus, _x = SuscripcionPush.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "usuario": usuario,
            "p256dh": p256dh,
            "auth": auth,
            "clave_vapid": clave_publica(),
            "dispositivo": dispositivo[:120],
            "fallos": 0,
        },
    )
    sobrantes = SuscripcionPush.objects.filter(usuario=usuario).order_by("-creado_en")[MAX_SUSCRIPCIONES_USUARIA:]
    SuscripcionPush.objects.filter(pk__in=[s.pk for s in sobrantes]).delete()
    prefs = PreferenciasNotificacion.de(usuario)
    if idioma and prefs.idioma != idioma:
        prefs.idioma = idioma
        prefs.save(update_fields=["idioma"])
    return sus


def dispositivo_de(user_agent: str) -> str:
    """«Chrome · Android», «Safari · iPhone»… para reconocer cada dispositivo en la lista."""
    ua = user_agent or ""
    sistema = next(
        (
            nombre
            for clave, nombre in (
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Android", "Android"),
                ("Windows", "Windows"),
                ("Mac OS X", "Mac"),
                ("CrOS", "ChromeOS"),
                ("Linux", "Linux"),
            )
            if clave in ua
        ),
        "",
    )
    navegador = next(
        (
            nombre
            for clave, nombre in (
                ("Edg/", "Edge"),
                ("OPR/", "Opera"),
                ("SamsungBrowser", "Samsung Internet"),
                ("Firefox/", "Firefox"),
                ("CriOS", "Chrome"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if clave in ua
        ),
        "",
    )
    return " · ".join(p for p in (navegador, sistema) if p)


# --- Centro de avisos -------------------------------------------------------------------------------


def visibles(usuario):
    qs = Notificacion.objects.exclude(tipo=Notificacion.Tipo.PRUEBA)
    if not getattr(usuario, "es_propietaria", False):
        qs = qs.filter(solo_propietaria=False)
    return qs


def sin_leer(usuario) -> int:
    prefs = PreferenciasNotificacion.objects.filter(usuario=usuario).only("vistas_en").first()
    qs = visibles(usuario)
    if prefs and prefs.vistas_en:
        qs = qs.filter(creado_en__gt=prefs.vistas_en)
    else:  # nunca ha abierto el centro: cuentan solo los de los últimos 7 días
        qs = qs.filter(creado_en__gt=timezone.now() - timedelta(days=7))
    return qs.count()


def marcar_vistas(usuario) -> None:
    prefs = PreferenciasNotificacion.de(usuario)
    prefs.vistas_en = timezone.now()
    prefs.save(update_fields=["vistas_en"])


# --- Resumen del día ----------------------------------------------------------------------------------


def datos_resumen(hoy: date) -> dict:
    from apps.agenda.models import Cita, EstadoCita, SolicitudReserva
    from apps.mensajeria.models import Categoria, MensajePreparado
    from apps.nucleo.models import AjustesEstudio

    citas = Cita.objects.del_dia(hoy).exclude(estado__in=[EstadoCita.CANCELADA, EstadoCita.NO_SHOW]).order_by("inicio")
    primera = citas.filter(inicio__gte=timezone.now()).first()
    pendientes = MensajePreparado.objects.para_hoy(hoy)
    return {
        "estudio": AjustesEstudio.obtener().nombre,
        "citas": citas.count(),
        "primera": primera.inicio.isoformat() if primera else "",
        "mensajes": pendientes.count(),
        "datos": pendientes.filter(tipo=Categoria.DATOS).count(),
        "reactivaciones": pendientes.filter(tipo=Categoria.REACTIVACION).count(),
        "solicitudes": SolicitudReserva.objects.filter(estado=SolicitudReserva.Estado.NUEVA).count(),
        "por_confirmar": Cita.objects.futuras().filter(estado=EstadoCita.SOLICITADA, inicio__date=hoy).count(),
    }


def hay_algo(datos: dict) -> bool:
    return any(datos.get(c) for c in ("citas", "mensajes", "solicitudes", "por_confirmar"))


def enviar_resumenes(ahora=None, *, margen_horas: int = 3) -> int:
    """Lo llama cada hora el planificador interno (tarea «avisos»). A cada usuaria le llega a su hora
    (una vez al día).

    Si la tarea falla un rato, se recupera dentro de `margen_horas`; más tarde ya no tiene sentido.
    """
    ahora = timezone.localtime(ahora or timezone.now())
    hoy, hora = ahora.date(), ahora.hour
    pendientes = [
        p
        for p in PreferenciasNotificacion.objects.select_related("usuario").filter(usuario__is_active=True)
        if p.quiere("resumen") and p.resumen_enviado_el != hoy and 0 <= hora - p.hora_resumen < margen_horas
    ]
    if not pendientes:
        return 0
    datos = datos_resumen(hoy)
    clave = f"resumen:{hoy:%Y%m%d}"
    n = None
    if hay_algo(datos):  # sin nada pendiente no se molesta a nadie
        n = Notificacion.objects.filter(clave=clave).first()
        if n is None:
            n = notificar(Notificacion.Tipo.RESUMEN, datos, url="/", clave=clave, push=False)
        elif n.datos != datos:  # cifras de este momento (otra usuaria tenía otra hora)
            n.datos = datos
            n.save(update_fields=["datos"])
    enviados = 0
    for p in pendientes:
        if n is not None:
            enviados += difundir(n, usuarios=[p.usuario], en_segundo_plano=False)
        p.resumen_enviado_el = hoy
        p.save(update_fields=["resumen_enviado_el"])
    return enviados


def limpiar_antiguas(dias: int = 120) -> int:
    borradas, _x = Notificacion.objects.filter(creado_en__lt=timezone.now() - timedelta(days=dias)).delete()
    return borradas


def probar(usuario, endpoint: str = "") -> int:
    """Envía una notificación de prueba al dispositivo indicado (o a todos los de la usuaria)."""
    n = Notificacion(tipo=Notificacion.Tipo.PRUEBA, url="/notificaciones/", creado_en=timezone.now())
    n.pk = int(time.time())  # solo para la etiqueta: la prueba no se guarda
    suscripciones = SuscripcionPush.objects.filter(usuario=usuario).select_related("usuario")
    if endpoint:
        suscripciones = suscripciones.filter(endpoint=endpoint)
    return enviar(_envios(n, suscripciones))
