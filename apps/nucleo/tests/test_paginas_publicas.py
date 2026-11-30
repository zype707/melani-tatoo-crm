"""Páginas públicas con la estética de la landing: direcciones fijas, idioma y errores."""

import pytest
from django.urls import reverse

from apps.nucleo import enlaces, idioma
from apps.nucleo.models import AjustesEstudio

pytestmark = pytest.mark.django_db


class TestEnlaces:
    def test_variantes_para_copiar(self):
        filas = enlaces.variantes(enlaces.Proposito.RESERVA)
        assert [f["url"] for f in filas] == [
            "https://estudio.test/reserva/",
            "https://estudio.test/es/reserva/",
            "https://estudio.test/en/reserva/",
        ]
        assert enlaces.url_catalogo("en") == "https://estudio.test/en/catalogo/"

    def test_idioma_del_visitante(self, rf):
        assert idioma.de_peticion(rf.get("/", HTTP_ACCEPT_LANGUAGE="es-MX,es;q=0.9")) == "es"
        assert idioma.de_peticion(rf.get("/", HTTP_ACCEPT_LANGUAGE="pt-BR,en;q=0.3")) == "en"
        assert idioma.de_peticion(rf.get("/")) == "en"
        assert idioma.de_peticion(rf.get("/", HTTP_ACCEPT_LANGUAGE="en;q=0,es;q=0.1")) == "es"


class TestEstetica:
    def test_usa_la_hoja_de_la_landing_y_no_la_del_crm(self, client):
        html = client.get("/es/reserva/").content.decode()
        assert "css/publico.css" in html and "css/app.css" not in html
        assert "js/publico.js" in html and "data-tinta" in html
        assert "tl-gotica" in html and "tl-marquesina" in html

    def test_sin_estilos_ni_scripts_en_linea(self, client):
        html = client.get("/en/reserva/").content.decode()
        assert "<style" not in html and 'style="' not in html
        assert "<script>" not in html

    def test_catalogo_js_en_el_idioma_de_la_pagina(self, client):
        html = client.get("/en/reserva/", HTTP_ACCEPT_LANGUAGE="es").content.decode()
        assert f"{reverse('catalogo_js')}?l=en" in html
        r = client.get(reverse("catalogo_js") + "?l=en", HTTP_ACCEPT_LANGUAGE="es")
        assert "Yes, continue" in r.content.decode()

    def test_navegacion_segun_lo_publicado(self, client):
        a = AjustesEstudio.obtener()
        a.flash_publico = False
        a.save()
        assert 'href="/es/catalogo/"' not in client.get("/es/reserva/").content.decode()
        a.flash_publico = True
        a.save()
        assert 'href="/es/catalogo/"' in client.get("/es/reserva/").content.decode()

    def test_acceso_al_crm_sigue_con_su_estilo(self, client):
        html = client.get(reverse("cuentas:login")).content.decode()
        assert "css/app.css" in html and "css/publico.css" not in html


class TestErrores:
    def test_404_en_pagina_publica_con_estilo_de_landing(self, client):
        r = client.get("/es/catalogo/no-existe/")
        assert r.status_code == 404 and "css/publico.css" in r.content.decode()

    def test_404_en_el_crm_con_estilo_del_crm(self, cliente_verificado):
        r = cliente_verificado.get("/clientes/no-existe/")
        assert r.status_code == 404 and "css/app.css" in r.content.decode()

    def test_enlace_personal_caducado(self, client):
        r = client.get("/c/" + "x" * 43 + "/")
        assert r.status_code == 404 and "css/publico.css" in r.content.decode()
