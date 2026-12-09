"""Guarda los archivos privados en la base de datos y los devuelve al disco (para cambiar de disco en Render).

Render no puede reducir un disco: para pasar a uno más pequeño hay que borrarlo y crear otro, y con él
se van los archivos. Este comando los guarda antes en una tabla temporal de la base de datos (que no
depende del disco) y después los escribe en el disco nuevo, comprobando cada uno con su SHA-256. Así
los datos de salud y los consentimientos no salen de Render en ningún momento.

  python manage.py trasladar_archivos guardar     # antes de borrar el disco
  python manage.py trasladar_archivos recuperar   # con el disco nuevo ya montado
  python manage.py trasladar_archivos borrar      # cuando todo esté bien: libera el espacio en la base de datos
"""

import hashlib
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

TABLA = "traslado_archivos"


def _existe_tabla() -> bool:
    return TABLA in connection.introspection.table_names()


class Command(BaseCommand):
    help = "Guarda MEDIA_ROOT en una tabla temporal de la base de datos y lo devuelve al disco (cambio de disco)."

    def add_arguments(self, parser):
        parser.add_argument("accion", choices=["guardar", "recuperar", "borrar"])

    def handle(self, *args, accion, **opts):
        getattr(self, accion)()

    def guardar(self):
        raiz = Path(settings.MEDIA_ROOT)
        if not raiz.is_dir():
            raise CommandError(f"No existe {raiz}: ¿está montado el disco?")
        with connection.cursor() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS traslado_archivos "
                "(ruta text PRIMARY KEY, datos bytea NOT NULL, sha256 char(64) NOT NULL, bytes bigint NOT NULL)"
            )
        n = total = 0
        for ruta in sorted(p for p in raiz.rglob("*") if p.is_file()):
            datos = ruta.read_bytes()
            with transaction.atomic(), connection.cursor() as c:  # archivo a archivo: poca memoria
                c.execute(
                    "INSERT INTO traslado_archivos (ruta, datos, sha256, bytes) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (ruta) DO UPDATE SET datos = EXCLUDED.datos, sha256 = EXCLUDED.sha256, "
                    "bytes = EXCLUDED.bytes",
                    [ruta.relative_to(raiz).as_posix(), datos, hashlib.sha256(datos).hexdigest(), len(datos)],
                )
            n, total = n + 1, total + len(datos)
        with connection.cursor() as c:
            c.execute("SELECT count(*), coalesce(sum(bytes), 0) FROM traslado_archivos")
            en_bd, bytes_bd = c.fetchone()
        self.stdout.write(
            self.style.SUCCESS(
                f"Guardados {n} archivos ({total / 1024 / 1024:.1f} MB). En la base de datos: {en_bd} archivos "
                f"({bytes_bd / 1024 / 1024:.1f} MB). Ya puedes cambiar el disco y después usar «recuperar»."
            )
        )

    def recuperar(self):
        if not _existe_tabla():
            raise CommandError("No hay archivos guardados: primero «trasladar_archivos guardar».")
        raiz = Path(settings.MEDIA_ROOT).resolve()
        raiz.mkdir(parents=True, exist_ok=True)
        with connection.cursor() as c:
            c.execute("SELECT ruta FROM traslado_archivos ORDER BY ruta")
            rutas = [fila[0] for fila in c.fetchall()]
        escritos = iguales = 0
        for relativa in rutas:
            partes = PurePosixPath(relativa).parts
            destino = (raiz / relativa).resolve()
            if ".." in partes or relativa.startswith("/") or not destino.is_relative_to(raiz):
                raise CommandError(f"Ruta sospechosa: {relativa}")
            with connection.cursor() as c:
                c.execute("SELECT datos, sha256 FROM traslado_archivos WHERE ruta = %s", [relativa])
                datos, sha = c.fetchone()
            datos = bytes(datos)
            if hashlib.sha256(datos).hexdigest() != sha:
                raise CommandError(f"El archivo {relativa} no coincide con su SHA-256: no se escribe.")
            if destino.is_file() and hashlib.sha256(destino.read_bytes()).hexdigest() == sha:
                iguales += 1
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(datos)
            escritos += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Recuperados {escritos} archivos ({iguales} ya estaban). Comprueba la app y, si todo está bien, "
                "«trasladar_archivos borrar»."
            )
        )

    def borrar(self):
        with connection.cursor() as c:
            c.execute("DROP TABLE IF EXISTS traslado_archivos")
        self.stdout.write(self.style.SUCCESS("Tabla temporal borrada."))
