"""Planificador interno: las tareas programadas las ejecuta el propio web service.

Sustituye a los cron jobs de Render (cada cron job cuesta como mínimo 1 $/mes y no puede montar el disco).
`gunicorn.conf.py` arranca `iniciar()` en cada worker: un hilo que cada minuto mira qué tareas tocan.

- Una sola vez aunque haya varios workers: antes de ejecutar, la tarea se «reclama» creando su fila en
  `EjecucionProgramada` (tarea + periodo, únicos). Solo un worker lo consigue.
- Si el servicio estaba parado a la hora prevista (un despliegue, un reinicio), la tarea se ejecuta en
  cuanto vuelve, dentro del mismo periodo (el mismo día o la misma hora).
- Si falla, se reintenta a los 15 minutos (hasta 3 intentos). Si el worker muere a mitad, la ejecución
  se da por perdida a las 2 horas y se repite.
- Las horas son locales (TIME_ZONE), así que no se mueven con el cambio de horario.
"""

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.models import F, Q
from django.utils import timezone

log = logging.getLogger(__name__)

REINTENTO = timedelta(minutes=15)
COLGADA = timedelta(hours=2)
MAX_INTENTOS = 3
DIAS_HISTORIAL = 30


# --- Tareas -----------------------------------------------------------------------------------------


def _comando(nombre: str, *args: str) -> str:
    import io

    from django.core.management import call_command

    salida = io.StringIO()
    call_command(nombre, *args, stdout=salida)
    return salida.getvalue().strip()


def mantenimiento() -> str:
    """Copia de seguridad y, después, limpieza de archivos y comprobación del disco (en ese orden:
    la limpieza borra archivos que la copia podría estar leyendo)."""
    from apps.notificaciones import servicios as notificaciones

    from .exportacion import comprobar_disco

    partes, error = [], None
    try:
        partes.append(_comando("copia_seguridad"))
    except Exception as exc:
        error = exc
        log.exception("La copia de seguridad ha fallado")
        notificaciones.notificar(
            "sistema",
            {"evento": "copia", "detalle": f"copia_seguridad ({type(exc).__name__})"[:200]},
            url="/ajustes/?seccion=datos",
            clave=f"tarea:copia_seguridad:{timezone.localdate():%Y%m%d}",
            solo_propietaria=True,
        )
    for nombre, funcion in (("limpiar_archivos", lambda: _comando("limpiar_archivos")), ("disco", comprobar_disco)):
        try:
            partes.append(f"{nombre}: {funcion()}")
        except Exception:
            log.exception("Mantenimiento: «%s» ha fallado", nombre)
            partes.append(f"{nombre}: error")
    if error is not None:
        raise RuntimeError(f"copia_seguridad: {error}") from error
    return "\n".join(partes)


def purgar_historial(dias: int = DIAS_HISTORIAL) -> int:
    from .models import EjecucionProgramada

    return EjecucionProgramada.objects.filter(inicio__lt=timezone.now() - timedelta(days=dias)).delete()[0]


@dataclass(frozen=True)
class Tarea:
    nombre: str
    funcion: Callable[[], object]
    minuto: int
    hora: int | None = None  # None = cada hora

    def periodo(self, ahora: datetime) -> str | None:
        """Clave del periodo si la tarea ya toca en `ahora` (hora local); None si aún no."""
        if self.hora is None:
            return f"{ahora:%Y-%m-%dT%H}" if ahora.minute >= self.minuto else None
        return f"{ahora:%Y-%m-%d}" if (ahora.hour, ahora.minute) >= (self.hora, self.minuto) else None


TAREAS = (
    # Lo que hacían los cron jobs de render.yaml, en hora local de Orlando.
    Tarea("mantenimiento", mantenimiento, hora=3, minuto=30),
    Tarea("bandeja", lambda: _comando("tareas_diarias") + f"\nhistorial: {purgar_historial()}", hora=5, minuto=0),
    Tarea("avisos", lambda: _comando("enviar_avisos"), minuto=5),
)


# --- Motor ------------------------------------------------------------------------------------------


def _reclamar(tarea: str, clave: str, existente, ahora: datetime) -> bool:
    """True si este proceso se queda con la ejecución (y debe hacerla)."""
    from .models import EjecucionProgramada

    if existente is None:
        try:
            with transaction.atomic():
                EjecucionProgramada.objects.create(tarea=tarea, clave=clave, inicio=ahora)
            return True
        except IntegrityError:
            return False  # otro worker se adelantó
    if existente.ok or existente.intentos >= MAX_INTENTOS:
        return False
    # Reintento tras un fallo, o una ejecución que se quedó a medias (el worker murió). La condición va en
    # el UPDATE: si dos workers lo intentan a la vez, Postgres solo deja pasar a uno.
    return bool(
        EjecucionProgramada.objects.filter(tarea=tarea, clave=clave, intentos__lt=MAX_INTENTOS)
        .filter(Q(ok=False, fin__lt=ahora - REINTENTO) | Q(fin__isnull=True, inicio__lt=ahora - COLGADA))
        .update(inicio=ahora, fin=None, ok=None, intentos=F("intentos") + 1)
    )


def _ejecutar(tarea: Tarea, clave: str, ahora: datetime) -> bool:
    from .models import EjecucionProgramada

    log.info("Tarea %s (%s): empieza", tarea.nombre, clave)
    reloj = time.monotonic()
    try:
        salida, ok = str(tarea.funcion() or ""), True
    except Exception as exc:
        log.exception("Tarea %s (%s): ha fallado", tarea.nombre, clave)
        salida, ok = f"{type(exc).__name__}: {exc}", False
    if not connection.in_atomic_block:
        close_old_connections()  # la tarea pudo romper la conexión: que el registro use una sana
    EjecucionProgramada.objects.filter(tarea=tarea.nombre, clave=clave).update(
        fin=ahora + timedelta(seconds=time.monotonic() - reloj), ok=ok, salida=salida[-2000:]
    )
    log.info("Tarea %s (%s): %s\n%s", tarea.nombre, clave, "ok" if ok else "ERROR", salida[-1000:])
    return ok


def revisar(ahora: datetime | None = None, tareas=TAREAS) -> list[str]:
    """Ejecuta las tareas que tocan y que nadie ha hecho aún. Devuelve los nombres de las ejecutadas."""
    from .models import EjecucionProgramada

    ahora = timezone.localtime(ahora or timezone.now())
    pendientes = {t.nombre: (t, clave) for t in tareas if (clave := t.periodo(ahora))}
    if not pendientes:
        return []
    filas = {
        (e.tarea, e.clave): e
        for e in EjecucionProgramada.objects.filter(
            tarea__in=list(pendientes), clave__in={clave for _t, clave in pendientes.values()}
        )
    }
    hechas = []
    for tarea, clave in pendientes.values():
        if _reclamar(tarea.nombre, clave, filas.get((tarea.nombre, clave)), ahora):
            _ejecutar(tarea, clave, ahora)
            hechas.append(tarea.nombre)
    return hechas


# --- Hilo -------------------------------------------------------------------------------------------

_parar = threading.Event()
_hilo: threading.Thread | None = None


def _bucle() -> None:
    time.sleep(random.uniform(5, 20))  # que los workers no consulten a la vez
    while not _parar.is_set():
        try:
            close_old_connections()
            revisar()
        except Exception:
            log.exception("Planificador: error al revisar las tareas")
        finally:
            close_old_connections()
        # Hasta el siguiente minuto, con un margen aleatorio para repartir las consultas entre workers.
        _parar.wait(60 - time.time() % 60 + random.uniform(1, 10))


def iniciar() -> bool:
    """Arranca el hilo del planificador en este proceso (una vez). Lo llama gunicorn.conf.py."""
    global _hilo
    from django.conf import settings

    if not settings.PLANIFICADOR or (_hilo is not None and _hilo.is_alive()):
        return False
    _parar.clear()
    _hilo = threading.Thread(target=_bucle, name="planificador", daemon=True)
    _hilo.start()
    log.info("Planificador interno en marcha: %s", ", ".join(t.nombre for t in TAREAS))
    return True


def detener() -> None:
    _parar.set()
