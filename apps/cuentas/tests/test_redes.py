"""Enlace al panel de redes sociales, editable desde «Mi cuenta» y visible en el menú."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db
URL = "https://business.facebook.com/latest/home"


def guardar(cliente, **datos):
    return cliente.post(reverse("cuentas:cuenta"), {"accion": "redes", **datos})


class TestEnlaceRedes:
    def test_sin_enlace_no_aparece_en_el_menu(self, cliente_verificado):
        html = cliente_verificado.get(reverse("panel:inicio")).content.decode()
        assert "nav-externo" not in html
        assert 'id="t-redes"' in cliente_verificado.get(reverse("cuentas:cuenta")).content.decode()

    def test_guardar_y_abrir_en_pestana_nueva(self, cliente_verificado, usuaria):
        r = guardar(cliente_verificado, redes_url=URL, redes_nombre="Meta Suite")
        assert r.status_code == 302
        usuaria.refresh_from_db()
        assert usuaria.redes_url == URL and usuaria.redes_nombre == "Meta Suite"
        html = cliente_verificado.get(reverse("panel:inicio")).content.decode()
        assert f'href="{URL}" target="_blank" rel="noopener noreferrer"' in html
        assert "Meta Suite" in html

    def test_nombre_por_defecto(self, cliente_verificado):
        guardar(cliente_verificado, redes_url=URL, redes_nombre="")
        assert "Redes sociales" in cliente_verificado.get(reverse("clientes:lista")).content.decode()

    def test_sin_esquema_se_asume_https(self, cliente_verificado, usuaria):
        guardar(cliente_verificado, redes_url="later.com/app", redes_nombre="")
        usuaria.refresh_from_db()
        assert usuaria.redes_url == "https://later.com/app"

    @pytest.mark.parametrize("malo", ["javascript:alert(1)", "ftp://ejemplo.com/x", "no es una url"])
    def test_rechaza_enlaces_peligrosos_o_invalidos(self, cliente_verificado, usuaria, malo):
        r = guardar(cliente_verificado, redes_url=malo, redes_nombre="X")
        assert r.status_code == 200  # se vuelve a mostrar con el error
        usuaria.refresh_from_db()
        assert usuaria.redes_url == "" and usuaria.redes_nombre == ""
        assert "javascript:" not in r.content.decode().split('id="t-redes"')[0]  # el menú no se contamina

    def test_editar_y_quitar(self, cliente_verificado, usuaria):
        guardar(cliente_verificado, redes_url=URL, redes_nombre="A")
        guardar(cliente_verificado, redes_url="https://app.metricool.com/", redes_nombre="Metricool")
        usuaria.refresh_from_db()
        assert usuaria.redes_url == "https://app.metricool.com/"
        guardar(cliente_verificado, quitar="1")
        usuaria.refresh_from_db()
        assert usuaria.redes_url == "" and usuaria.redes_nombre == ""

    def test_es_de_cada_cuenta(self, cliente_verificado, client):
        from apps.cuentas.models import Usuario

        guardar(cliente_verificado, redes_url=URL)
        ayudante = Usuario.objects.create_user(usuario="ayu", password="x" * 14, nombre="Ayu", rol="ayudante")
        client.force_login(ayudante)
        assert URL not in client.get(reverse("panel:inicio")).content.decode()
