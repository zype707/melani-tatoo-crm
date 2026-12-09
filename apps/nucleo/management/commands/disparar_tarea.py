import json
import urllib.error
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

TAREAS = ["limpiar_archivos", "copia_seguridad"]


class Command(BaseCommand):
    help = (
        "Pide al web service que ejecute una tarea que necesita el disco persistente (para un cron externo, "
        "que no puede montar el disco). Con el planificador interno (apps/nucleo/planificador.py) no hace falta."
    )

    def add_arguments(self, parser):
        parser.add_argument("tarea", choices=TAREAS)

    def handle(self, *args, **opts):
        if len(settings.TAREAS_SECRETO or "") < 32:
            raise CommandError("TAREAS_SECRETO no está configurado (mín. 32 caracteres).")
        url = f"{settings.SITE_URL}/interno/tareas/{opts['tarea']}/"
        peticion = urllib.request.Request(  # noqa: S310 - URL propia, configurada por entorno
            url, data=b"", method="POST", headers={"Authorization": f"Bearer {settings.TAREAS_SECRETO}"}
        )
        try:
            with urllib.request.urlopen(peticion, timeout=600) as r:  # noqa: S310
                datos = json.loads(r.read().decode())
        except urllib.error.HTTPError as exc:
            self._avisar_fallo(opts["tarea"], f"HTTP {exc.code}")
            raise CommandError(f"El servidor respondió {exc.code}.") from exc
        except urllib.error.URLError as exc:
            self._avisar_fallo(opts["tarea"], str(exc.reason))
            raise CommandError(f"No se pudo contactar con {url}: {exc.reason}") from exc
        self.stdout.write(self.style.SUCCESS(f"{opts['tarea']}: {datos}"))

    def _avisar_fallo(self, tarea: str, motivo: str) -> None:
        """La copia de seguridad (o la limpieza) no se hizo: la propietaria debe saberlo cuanto antes."""
        if tarea != "copia_seguridad":
            return
        try:
            from django.utils import timezone

            from apps.notificaciones import servicios as notificaciones

            n = notificaciones.notificar(
                "sistema",
                {"evento": "copia", "detalle": f"{tarea} ({motivo})"[:200]},
                url="/ajustes/",
                clave=f"tarea:{tarea}:{timezone.localdate():%Y%m%d}",
                solo_propietaria=True,
                push=False,
            )
            if n is not None:  # el cron termina enseguida: se envía aquí mismo, sin hilos
                notificaciones.difundir(n, en_segundo_plano=False)
        except Exception as exc:  # avisar es un extra: el error real es el de la tarea
            self.stderr.write(f"No se pudo enviar el aviso: {exc}")
