from io import BytesIO

import pytest
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.agenda.forms import FIRMA_TIEMPO
from apps.agenda.models import SolicitudReserva
from apps.catalogo.models import DisenoFlash
from apps.nucleo.models import AjustesEstudio

pytestmark = pytest.mark.django_db


def png():
    buf = BytesIO()
    Image.new("RGB", (400, 400), (240, 240, 230)).save(buf, "PNG")
    return SimpleUploadedFile("flash.png", buf.getvalue(), content_type="image/png")


@pytest.fixture
def diseno(cliente_verificado):
    cliente_verificado.post(
        reverse("catalogo:nuevo"),
        {
            "titulo": "Luna",
            "precio": "180",
            "tamano": "8 cm",
            "estado": "disponible",
            "publico": "on",
            "orden": 0,
            "archivo": png(),
        },
    )
    return DisenoFlash.objects.get()


@pytest.fixture
def catalogo_publico(db):
    """Catálogo publicado (y agenda abierta): devuelve la dirección fija en español."""
    a = AjustesEstudio.obtener()
    a.flash_publico = True
    a.save()
    return reverse("flash_publico", kwargs={"idioma": "es"})


class TestCatalogo:
    def test_alta_procesa_imagen(self, diseno):
        assert diseno.imagen.name.startswith("privado/flash/")
        assert diseno.miniatura

    def test_alta_sin_imagen_falla(self, cliente_verificado):
        r = cliente_verificado.post(reverse("catalogo:nuevo"), {"titulo": "X", "estado": "disponible", "orden": 0})
        assert r.status_code == 200 and not DisenoFlash.objects.exists()

    def test_cambio_de_estado(self, cliente_verificado, diseno, htmx):
        cliente_verificado.post(reverse("catalogo:estado", args=[diseno.pk]), {"estado": "vendido"}, **htmx)
        diseno.refresh_from_db()
        assert diseno.estado == "vendido"

    def test_pagina_publica(self, client, diseno, catalogo_publico):
        assert catalogo_publico == "/es/catalogo/"
        r = client.get(catalogo_publico)
        assert r.status_code == 200 and "Luna" in r.content.decode()
        assert f'href="/es/reserva/?flash={diseno.pk}"' in r.content.decode()
        img = client.get(reverse("flash_publico_imagen", kwargs={"pk": diseno.pk}))
        assert img.status_code == 200

    def test_vendido_y_privado_no_se_ven(self, client, diseno, catalogo_publico):
        diseno.estado = "vendido"
        diseno.save()
        assert "Luna" not in client.get(catalogo_publico).content.decode()
        assert client.get(reverse("flash_publico_imagen", kwargs={"pk": diseno.pk})).status_code == 404

    def test_catalogo_oculto(self, client, diseno, catalogo_publico):
        a = AjustesEstudio.obtener()
        a.flash_publico = False
        a.reservas_activas = False
        a.save()
        r = client.get(catalogo_publico)
        assert r.status_code == 404 and "Luna" not in r.content.decode()
        assert "El flash vuelve" in r.content.decode()
        assert client.get(reverse("flash_publico_imagen", kwargs={"pk": diseno.pk})).status_code == 404

    def test_imagen_de_diseno_privado(self, client, diseno, catalogo_publico):
        diseno.publico = False
        diseno.save()
        assert client.get(reverse("flash_publico_imagen", kwargs={"pk": diseno.pk})).status_code == 404

    def test_en_ingles_con_textos_en_ingles(self, client, diseno, catalogo_publico):
        diseno.titulo_en = "Moon"
        diseno.descripcion = "Luna creciente"
        diseno.save()
        html = client.get(reverse("flash_publico", kwargs={"idioma": "en"})).content.decode()
        assert "Moon" in html and "Luna creciente" in html  # sin descripción en inglés: la española
        assert f'href="/en/reserva/?flash={diseno.pk}"' in html
        assert "Luna" in client.get(catalogo_publico).content.decode()

    def test_enlaces_antiguos_redirigen(self, client, diseno, catalogo_publico):
        r = client.get("/f/" + "z" * 43 + "/", HTTP_ACCEPT_LANGUAGE="es")
        assert r.status_code == 302 and r["Location"] == "/es/catalogo/"
        r = client.get(f"/f/{'z' * 43}/img/{diseno.pk}/grande/")
        assert r["Location"] == reverse("flash_publico_grande", kwargs={"pk": diseno.pk})
        assert client.get("/catalogo/", HTTP_ACCEPT_LANGUAGE="en-US")["Location"] == "/en/catalogo/"

    def test_publicar_no_cambia_la_direccion(self, cliente_verificado, diseno, client):
        cliente_verificado.post(reverse("catalogo:enlace"), {"accion": "publicar"})
        html = cliente_verificado.get(reverse("catalogo:lista")).content.decode()
        assert "https://estudio.test/es/catalogo/" in html and "https://estudio.test/en/catalogo/" in html
        assert client.get("/es/catalogo/").status_code == 200

    def test_lo_quiero_crea_solicitud_con_diseno(self, client, diseno, catalogo_publico):
        url = reverse("reserva_publica", kwargs={"idioma": "es"}) + f"?flash={diseno.pk}"
        r = client.get(url)
        assert "Flash elegido" in r.content.decode()
        t = signing.TimestampSigner(salt=FIRMA_TIEMPO).sign(str(timezone.now().timestamp() - 30))
        client.post(
            url,
            {
                "nombre": "Ana",
                "telefono": "4075550188",
                "fecha_nacimiento": "1990-01-01",
                "descripcion": "Lo quiero",
                "acepta_privacidad": "on",
                "t": t,
                "web": "",
            },
        )
        s = SolicitudReserva.objects.get()
        assert s.diseno_flash == diseno and s.descripcion.startswith("[Flash: Luna]")
