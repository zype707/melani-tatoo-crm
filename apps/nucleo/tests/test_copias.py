import os
import time
import zipfile
from collections import namedtuple
from pathlib import Path
from unittest import mock

import pytest
from django.urls import reverse

from apps.notificaciones.models import Notificacion
from apps.nucleo import exportacion
from apps.nucleo.exportacion import SinEspacio, comprobar_disco, copia_de_seguridad, listar_copias
from conftest import CLAVE

pytestmark = pytest.mark.django_db
Uso = namedtuple("Uso", "total used free")


@pytest.fixture
def carpetas(settings, tmp_path):
    settings.COPIAS_ROOT = tmp_path / "copias"
    settings.MEDIA_ROOT = tmp_path / "media"
    foto = settings.MEDIA_ROOT / "fotos" / "uno.jpg"
    foto.parent.mkdir(parents=True)
    foto.write_bytes(b"\xff\xd8\xff" + b"x" * 1000)
    return settings.COPIAS_ROOT


def envejecer(ruta: Path, dias: float):
    t = time.time() - dias * 86400
    os.utime(ruta, (t, t))


def con_archivos(ruta: Path) -> bool:
    with zipfile.ZipFile(ruta) as z:
        return any(n.startswith("archivos/") for n in z.namelist())


class TestPolitica:
    def test_completa_semanal_y_de_datos_el_resto(self, carpetas, usuaria):
        primera = copia_de_seguridad()
        assert primera.name.startswith("copia-2") and con_archivos(primera)
        segunda = copia_de_seguridad()
        assert segunda.name.startswith("copia-datos-") and not con_archivos(segunda)
        envejecer(primera, 7)
        assert copia_de_seguridad().name.startswith("copia-2")

    def test_rota_cada_tipo_por_separado(self, carpetas, settings, usuaria):
        settings.COPIAS_A_CONSERVAR, settings.COPIAS_COMPLETAS_A_CONSERVAR = 3, 2
        for i in range(4):
            envejecer(copia_de_seguridad(completa=True), 10 - i)
            envejecer(copia_de_seguridad(completa=False), 10 - i)
        assert len(list(carpetas.glob(exportacion.PATRON_COMPLETAS))) == 2
        assert len(list(carpetas.glob(exportacion.PATRON_DATOS))) == 3

    def test_no_guarda_las_ejecuciones_del_planificador(self, carpetas, usuaria):
        from apps.nucleo.models import EjecucionProgramada

        EjecucionProgramada.objects.create(tarea="avisos", clave="2026-12-09T10")
        with zipfile.ZipFile(copia_de_seguridad(completa=False)) as z:
            assert b"ejecucionprogramada" not in z.read("datos.json")

    def test_lista_por_fecha_y_tipo(self, carpetas, usuaria):
        completa = copia_de_seguridad(completa=True)
        envejecer(completa, 2)
        datos = copia_de_seguridad(completa=False)
        lista = listar_copias()
        assert [c["nombre"] for c in lista] == [datos.name, completa.name]
        assert [c["completa"] for c in lista] == [False, True]


class TestSinEspacio:
    def test_la_nocturna_se_queda_en_datos(self, carpetas, usuaria):
        with mock.patch.object(exportacion.shutil, "disk_usage", return_value=Uso(10**9, 10**9 - 1000, 1000)):
            assert copia_de_seguridad().name.startswith("copia-datos-")

    def test_la_manual_avisa(self, carpetas, cliente_verificado):
        with mock.patch.object(exportacion.shutil, "disk_usage", return_value=Uso(10**9, 10**9 - 1000, 1000)):
            with pytest.raises(SinEspacio):
                copia_de_seguridad(completa=True)
            r = cliente_verificado.post(reverse("nucleo:copias"), {"accion": "crear", "password": CLAVE}, follow=True)
        assert "No cabe una copia completa" in r.content.decode()
        assert not list(carpetas.glob("copia-*.zip"))

    def test_una_copia_a_medias_no_se_queda(self, carpetas, usuaria):
        lleno = OSError("No space left on device")
        with mock.patch.object(exportacion, "_serializar", side_effect=lleno), pytest.raises(OSError):
            copia_de_seguridad(completa=False)
        assert not list(carpetas.glob("copia-*.zip"))

    def test_archivo_borrado_durante_la_copia(self, carpetas, settings, usuaria):
        fantasma = settings.MEDIA_ROOT / "fotos" / "fantasma.jpg"
        original = exportacion._archivos

        def con_fantasma():
            yield fantasma, "fotos/fantasma.jpg"  # aparece en el listado pero ya no existe
            yield from original()

        with mock.patch.object(exportacion, "_archivos", con_fantasma):
            copia = copia_de_seguridad(completa=True)
        with zipfile.ZipFile(copia) as z:
            assert "archivos/fotos/uno.jpg" in z.namelist()


class TestDisco:
    def test_avisa_una_vez_por_semana(self, carpetas, settings, usuaria):
        settings.DISCO_AVISO_PORCENTAJE = 80
        with mock.patch.object(exportacion.shutil, "disk_usage", return_value=Uso(1000, 850, 150)):
            assert comprobar_disco() == 85
            comprobar_disco()
        aviso = Notificacion.objects.get(tipo="sistema")
        assert aviso.datos == {"evento": "disco", "detalle": "85 %"} and aviso.solo_propietaria

    def test_no_avisa_por_debajo(self, carpetas, usuaria):
        with mock.patch.object(exportacion.shutil, "disk_usage", return_value=Uso(1000, 300, 700)):
            assert comprobar_disco() == 30
        assert not Notificacion.objects.exists()

    def test_ajustes_muestra_el_uso(self, carpetas, cliente_verificado):
        r = cliente_verificado.get("/ajustes/?seccion=datos")
        assert "Disco del servidor:" in r.content.decode()
