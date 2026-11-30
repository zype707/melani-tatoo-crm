"""Estadísticas de los enlaces públicos: entradas y personas únicas (apps/nucleo/visitas.py)."""

from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import SolicitudReserva
from apps.nucleo import tokens, visitas
from apps.nucleo.models import AjustesEstudio, VisitaEnlace

pytestmark = pytest.mark.django_db
Proposito = tokens.EnlacePublico.Proposito
MOVIL = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Instagram 350.0"
ORDENADOR = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


@pytest.fixture
def reserva(db):
    return reverse("reserva_publica", kwargs={"idioma": "es"})


@pytest.fixture
def catalogo(db):
    ajustes = AjustesEstudio.obtener()
    ajustes.flash_publico = True
    ajustes.save()
    return reverse("flash_publico", kwargs={"idioma": "es"})


def visitar(client, url, agente=MOVIL, ip="203.0.113.7"):
    return client.get(url, HTTP_USER_AGENT=agente, REMOTE_ADDR=ip)


class TestRecuento:
    def test_entradas_y_personas(self, client, reserva):
        for _i in range(3):
            assert visitar(client, reserva).status_code == 200  # misma persona (cookie): 3 entradas
        visitar(Client(), reserva, agente=ORDENADOR, ip="198.51.100.4")
        assert visitas.totales(Proposito.RESERVA) == {"entradas": 4, "personas": 2}
        assert visitas.totales(Proposito.CATALOGO) == {"entradas": 0, "personas": 0}

    def test_deja_cookie_opaca_y_no_guarda_ip(self, client, reserva):
        r = visitar(client, reserva)
        cookie = r.cookies[visitas.COOKIE]
        assert cookie["httponly"] and cookie["samesite"] == "Lax" and len(cookie.value) == 32
        fila = VisitaEnlace.objects.get()
        assert "203.0.113.7" not in fila.visitante and cookie.value not in fila.visitante

    def test_sin_cookies_se_reconoce_por_red_y_navegador(self, client, reserva):
        for _i in range(2):
            client.cookies.clear()
            visitar(client, reserva)
        assert visitas.totales(Proposito.RESERVA) == {"entradas": 2, "personas": 1}

    def test_la_cookie_manda_aunque_cambie_de_red(self, client, reserva):
        visitar(client, reserva, ip="203.0.113.7")
        visitar(client, reserva, ip="198.51.100.99")  # p. ej. pasa del wifi a datos
        assert visitas.totales(Proposito.RESERVA)["personas"] == 1

    def test_no_cuentan_robots_ni_vistas_previas(self, client, reserva):
        for agente in ("facebookexternalhit/1.1", "WhatsApp/2.24.1 A", "Googlebot/2.1", "curl/8.0", ""):
            visitar(client, reserva, agente=agente)
        assert not VisitaEnlace.objects.exists()

    def test_no_cuenta_la_artista_con_sesion(self, cliente_verificado, reserva):
        visitar(cliente_verificado, reserva)
        assert not VisitaEnlace.objects.exists()

    def test_redirecciones_no_cuentan(self, client):
        assert visitar(client, "/r/" + "x" * 43 + "/").status_code == 302
        assert visitar(client, "/reserva/").status_code == 302
        assert not VisitaEnlace.objects.exists()

    def test_los_dos_idiomas_suman_juntos(self, client):
        visitar(client, "/es/reserva/")
        visitar(client, "/en/reserva/")
        assert visitas.totales(Proposito.RESERVA) == {"entradas": 2, "personas": 1}

    def test_enviar_el_formulario_no_es_una_entrada(self, client, reserva):
        client.post(reserva, {}, HTTP_USER_AGENT=MOVIL)
        assert not VisitaEnlace.objects.exists()

    def test_reservas_cerradas_tambien_cuentan(self, client, reserva):
        ajustes = AjustesEstudio.obtener()
        ajustes.reservas_activas = False
        ajustes.save()
        visitar(client, reserva)
        assert visitas.totales(Proposito.RESERVA)["entradas"] == 1

    def test_catalogo_se_cuenta_aparte(self, client, catalogo):
        visitar(client, catalogo)
        visitar(client, catalogo)
        assert visitas.totales(Proposito.CATALOGO) == {"entradas": 2, "personas": 1}

    def test_catalogo_oculto_no_cuenta(self, client, catalogo):
        ajustes = AjustesEstudio.obtener()
        ajustes.flash_publico = False
        ajustes.save()
        assert visitar(client, catalogo).status_code == 404
        assert not VisitaEnlace.objects.exists()

    def test_periodos(self):
        hoy = timezone.localdate()
        VisitaEnlace.objects.create(proposito="reserva", dia=hoy, visitante="a", entradas=2)
        VisitaEnlace.objects.create(proposito="reserva", dia=hoy - timedelta(days=10), visitante="a", entradas=1)
        VisitaEnlace.objects.create(proposito="reserva", dia=hoy - timedelta(days=60), visitante="b", entradas=5)
        assert visitas.totales("reserva", 7) == {"entradas": 2, "personas": 1}
        assert visitas.totales("reserva", 30) == {"entradas": 3, "personas": 1}
        assert visitas.totales("reserva", None) == {"entradas": 8, "personas": 2}


class TestPantallas:
    """`client` y `cliente_verificado` son el mismo objeto: las visitas anónimas van con un Client() aparte."""

    def test_pagina_de_estadisticas(self, cliente_verificado, reserva):
        visitar(Client(), reserva)
        SolicitudReserva.objects.create(
            nombre="Ana", telefono="+14075550123", fecha_nacimiento="1990-01-01", descripcion="Rosa"
        )
        for periodo in ("7", "30", "90", "todo", "inventado"):
            r = cliente_verificado.get(reverse("panel:visitas"), {"periodo": periodo})
            assert r.status_code == 200
            html = r.content.decode()
            assert "Personas únicas" in html and "Entradas" in html
            assert 'id="g-visitas-reserva-titulo"' in html  # gráfico con datos
        assert "100 %" in html or "100%" in html  # 1 solicitud de 1 persona

    def test_tarjeta_en_hoy(self, cliente_verificado, reserva):
        visitar(Client(), reserva)
        html = cliente_verificado.get(reverse("panel:inicio")).content.decode()
        assert 'id="t-visitas"' in html and reverse("panel:visitas") in html

    def test_sin_paginas_activas_ni_visitas_no_hay_tarjeta_en_hoy(self, cliente_verificado):
        ajustes = AjustesEstudio.obtener()
        ajustes.reservas_activas = False
        ajustes.flash_publico = False
        ajustes.save()
        assert 'id="t-visitas"' not in cliente_verificado.get(reverse("panel:inicio")).content.decode()

    def test_cifras_en_solicitudes_y_flash(self, cliente_verificado, reserva, catalogo):
        visitar(Client(), reserva)
        html = cliente_verificado.get(reverse("solicitudes:lista")).content.decode()
        assert "1 entrada" in html and "1 persona única" in html and reverse("panel:visitas") in html
        html = cliente_verificado.get(reverse("catalogo:lista")).content.decode()
        assert "0 entradas" in html and reverse("panel:visitas") in html

    def test_en_ingles(self, cliente_verificado):
        html = cliente_verificado.get(reverse("panel:visitas"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
        assert "Personas únicas" not in html

    def test_requiere_sesion(self, client):
        assert client.get(reverse("panel:visitas")).status_code == 302
