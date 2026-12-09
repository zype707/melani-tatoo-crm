import io
import shutil

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from apps.nucleo.management.commands.trasladar_archivos import TABLA

pytestmark = pytest.mark.django_db


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    (settings.MEDIA_ROOT / "fotos").mkdir(parents=True)
    (settings.MEDIA_ROOT / "fotos" / "uno.jpg").write_bytes(b"\xff\xd8\xff" + bytes(range(256)) * 50)
    (settings.MEDIA_ROOT / "firmas").mkdir()
    (settings.MEDIA_ROOT / "firmas" / "f.png").write_bytes(b"\x89PNG firma")
    return settings.MEDIA_ROOT


def trasladar(accion):
    salida = io.StringIO()
    call_command("trasladar_archivos", accion, stdout=salida)
    return salida.getvalue()


def test_guardar_cambiar_disco_y_recuperar(media):
    originales = {p.relative_to(media): p.read_bytes() for p in media.rglob("*") if p.is_file()}
    assert "Guardados 2 archivos" in trasladar("guardar")
    shutil.rmtree(media)  # el disco nuevo llega vacío
    assert "Recuperados 2 archivos" in trasladar("recuperar")
    assert {p.relative_to(media): p.read_bytes() for p in media.rglob("*") if p.is_file()} == originales
    assert "Recuperados 0 archivos (2 ya estaban)" in trasladar("recuperar")
    trasladar("borrar")
    assert TABLA not in connection.introspection.table_names()


def test_no_escribe_fuera_de_media(media):
    trasladar("guardar")
    with connection.cursor() as c:
        c.execute("UPDATE traslado_archivos SET ruta = '../fuera.txt' WHERE ruta = 'firmas/f.png'")
    with pytest.raises(CommandError, match="sospechosa"):
        trasladar("recuperar")
    assert not (media.parent / "fuera.txt").exists()


def test_detecta_datos_corruptos(media):
    trasladar("guardar")
    with connection.cursor() as c:
        c.execute("UPDATE traslado_archivos SET datos = 'otra cosa'::bytea WHERE ruta = 'firmas/f.png'")
    (media / "firmas" / "f.png").unlink()
    with pytest.raises(CommandError, match="SHA-256"):
        trasladar("recuperar")


def test_recuperar_sin_guardar(media):
    with pytest.raises(CommandError, match="primero"):
        trasladar("recuperar")
