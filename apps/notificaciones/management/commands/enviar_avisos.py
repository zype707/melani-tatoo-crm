from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.notificaciones import servicios


class Command(BaseCommand):
    help = (
        "Cada hora (tarea «avisos» del planificador interno): envía el resumen del día a cada usuaria a la "
        "hora que eligió en «Avisos» y, de madrugada, borra los avisos de hace más de 120 días."
    )

    def handle(self, *args, **opciones):
        enviados = servicios.enviar_resumenes()
        borrados = servicios.limpiar_antiguas() if timezone.localtime().hour == 4 else 0
        self.stdout.write(f"Resúmenes enviados: {enviados} · avisos antiguos borrados: {borrados}")
