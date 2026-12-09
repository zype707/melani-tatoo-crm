from django.core.management.base import BaseCommand

from apps.nucleo.exportacion import copia_de_seguridad


class Command(BaseCommand):
    help = (
        "Crea una copia de seguridad en COPIAS_ROOT. Sin opciones (lo que hace la tarea nocturna): completa "
        "(datos + archivos) si la última tiene una semana, y si no, solo de datos. Conserva las "
        "COPIAS_A_CONSERVAR de datos y las COPIAS_COMPLETAS_A_CONSERVAR completas más recientes. "
        "Restaurar: ver README («Copias de seguridad»)."
    )

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group()
        grupo.add_argument("--completa", action="store_true", help="Datos + archivos, toque o no.")
        grupo.add_argument("--solo-datos", action="store_true", help="Solo la base de datos.")

    def handle(self, *args, **opts):
        completa = True if opts["completa"] else False if opts["solo_datos"] else None
        destino = copia_de_seguridad(completa)
        self.stdout.write(self.style.SUCCESS(f"Copia creada: {destino} ({destino.stat().st_size // 1024} KB)"))
