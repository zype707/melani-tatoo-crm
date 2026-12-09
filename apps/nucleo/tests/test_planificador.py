from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.notificaciones.models import Notificacion
from apps.nucleo import planificador
from apps.nucleo.models import EjecucionProgramada
from apps.nucleo.planificador import Tarea, revisar

pytestmark = pytest.mark.django_db
ORLANDO = ZoneInfo("America/New_York")


def hora(h, m=0, dia=9):
    return datetime(2026, 12, dia, h, m, tzinfo=ORLANDO)


class Contador:
    def __init__(self, falla=False):
        self.veces, self.falla = 0, falla

    def __call__(self):
        self.veces += 1
        if self.falla:
            raise RuntimeError("se rompió")
        return "hecho"


class TestPeriodo:
    def test_diaria_toca_desde_su_hora(self):
        t = Tarea("x", lambda: None, hora=5, minuto=0)
        assert t.periodo(hora(4, 59)) is None
        assert t.periodo(hora(5, 0)) == "2026-12-09"
        assert t.periodo(hora(23, 0)) == "2026-12-09"

    def test_horaria_toca_desde_su_minuto(self):
        t = Tarea("x", lambda: None, minuto=5)
        assert t.periodo(hora(14, 4)) is None
        assert t.periodo(hora(14, 5)) == "2026-12-09T14"

    def test_hora_local_aunque_ahora_venga_en_utc(self):
        c = Contador()
        utc_10 = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("UTC"))  # 5:00 en Orlando (invierno)
        assert revisar(utc_10, tareas=(Tarea("bandeja", c, hora=5, minuto=0),)) == ["bandeja"]


class TestRevisar:
    def test_una_vez_por_periodo(self):
        c = Contador()
        tareas = (Tarea("bandeja", c, hora=5, minuto=0),)
        assert revisar(hora(5, 0), tareas) == ["bandeja"]
        assert revisar(hora(5, 1), tareas) == []  # el otro worker, o el minuto siguiente
        assert revisar(hora(9, 0), tareas) == []
        assert revisar(hora(5, 0, dia=10), tareas) == ["bandeja"]
        assert c.veces == 2
        e = EjecucionProgramada.objects.get(tarea="bandeja", clave="2026-12-09")
        assert e.ok is True and e.fin is not None and e.salida == "hecho"

    def test_se_recupera_si_el_servicio_estaba_parado(self):
        c = Contador()
        assert revisar(hora(11, 37), (Tarea("bandeja", c, hora=5, minuto=0),)) == ["bandeja"]

    def test_fallo_se_reintenta_con_pausa_y_limite(self):
        c = Contador(falla=True)
        tareas = (Tarea("mantenimiento", c, hora=3, minuto=30),)
        assert revisar(hora(3, 30), tareas) == ["mantenimiento"]
        e = EjecucionProgramada.objects.get()
        assert e.ok is False and "se rompió" in e.salida
        assert revisar(hora(3, 40), tareas) == []  # aún no han pasado 15 minutos
        assert revisar(hora(3, 50), tareas) == ["mantenimiento"]
        assert revisar(hora(4, 10), tareas) == ["mantenimiento"]
        assert revisar(hora(5, 0), tareas) == []  # 3 intentos: se deja para mañana
        assert c.veces == 3

    def test_otro_worker_la_esta_ejecutando(self):
        EjecucionProgramada.objects.create(tarea="avisos", clave="2026-12-09T14", inicio=hora(14, 5))
        c = Contador()
        assert revisar(hora(14, 30), (Tarea("avisos", c, minuto=5),)) == []
        assert c.veces == 0

    def test_ejecucion_colgada_se_repite(self):
        EjecucionProgramada.objects.create(tarea="bandeja", clave="2026-12-09", inicio=hora(5, 0))
        c = Contador()
        tareas = (Tarea("bandeja", c, hora=5, minuto=0),)
        assert revisar(hora(6, 0), tareas) == []
        assert revisar(hora(7, 1), tareas) == ["bandeja"]  # el worker murió hace más de 2 horas
        assert EjecucionProgramada.objects.get().intentos == 2

    def test_tareas_reales_a_su_hora(self):
        with (
            mock.patch.object(planificador, "_comando", return_value="ok") as comando,
            mock.patch("apps.nucleo.exportacion.comprobar_disco", return_value=12),
        ):
            assert revisar(hora(5, 5)) == ["mantenimiento", "bandeja", "avisos"]
            assert revisar(hora(5, 6)) == []
        nombres = [c.args[0] for c in comando.call_args_list]
        assert nombres == ["copia_seguridad", "limpiar_archivos", "tareas_diarias", "enviar_avisos"]
        assert EjecucionProgramada.objects.filter(ok=True).count() == 3

    def test_purga_el_historial_antiguo(self):
        viejo = EjecucionProgramada.objects.create(tarea="avisos", clave="2026-10-01T10")
        EjecucionProgramada.objects.filter(pk=viejo.pk).update(inicio=timezone.now() - timedelta(days=40))
        EjecucionProgramada.objects.create(tarea="avisos", clave="2026-12-09T10")
        assert planificador.purgar_historial() == 1
        assert EjecucionProgramada.objects.count() == 1


class TestMantenimiento:
    def test_si_falla_la_copia_avisa_y_limpia_igualmente(self, usuaria):
        llamadas = []

        def comando(nombre, *args):
            llamadas.append(nombre)
            if nombre == "copia_seguridad":
                raise OSError("disco lleno")
            return "ok"

        with mock.patch.object(planificador, "_comando", side_effect=comando), pytest.raises(RuntimeError):
            planificador.mantenimiento()
        assert llamadas == ["copia_seguridad", "limpiar_archivos"]
        aviso = Notificacion.objects.get(tipo="sistema")
        assert aviso.datos["evento"] == "copia" and aviso.solo_propietaria


class TestHilo:
    def test_iniciar_respeta_el_ajuste_y_no_duplica(self, settings):
        settings.PLANIFICADOR = False
        assert planificador.iniciar() is False
        settings.PLANIFICADOR = True
        with mock.patch.object(planificador.threading, "Thread") as hilo:
            hilo.return_value.is_alive.return_value = True
            assert planificador.iniciar() is True
            assert planificador.iniciar() is False
        planificador._hilo = None
