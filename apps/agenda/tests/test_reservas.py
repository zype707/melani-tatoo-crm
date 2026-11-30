from datetime import date
from io import BytesIO

import pytest
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.agenda.forms import FIRMA_TIEMPO
from apps.agenda.models import SolicitudReserva
from apps.clientes.models import Cliente, FotoTatuaje
from apps.mensajeria.predeterminados import crear_predeterminados
from apps.nucleo.models import AjustesEstudio

pytestmark = pytest.mark.django_db


def png(nombre="ref.png"):
    buf = BytesIO()
    Image.new("RGB", (300, 300), (10, 120, 80)).save(buf, "PNG")
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type="image/png")


def tiempo_valido():
    return signing.TimestampSigner(salt=FIRMA_TIEMPO).sign(str(timezone.now().timestamp() - 30))


def datos(**extra):
    base = {
        "nombre": "Sofía",
        "apellidos": "Luna",
        "telefono": "(407) 555-0190",
        "email": "sofia@ejemplo.com",
        "fecha_nacimiento": "1995-04-02",
        "descripcion": "Una luna fine line en el antebrazo",
        "zona": "antebrazo",
        "tamano": "pequeno",
        "estilo": "fine_line",
        "acepta_privacidad": "on",
        "acepta_marketing": "on",
        "t": tiempo_valido(),
        "web": "",
    }
    base.update(extra)
    return base


@pytest.fixture
def url_reserva(db):
    return reverse("reserva_publica", kwargs={"idioma": "es"})


class TestPaginaPublica:
    def test_muestra_formulario(self, client, url_reserva):
        r = client.get(url_reserva)
        assert r.status_code == 200
        assert "Pide tu cita" in r.content.decode()

    def test_direcciones_fijas(self, client, db):
        assert reverse("reserva_publica", kwargs={"idioma": "es"}) == "/es/reserva/"
        assert reverse("reserva_publica", kwargs={"idioma": "en"}) == "/en/reserva/"
        assert reverse("reserva_auto") == "/reserva/"
        assert client.get("/fr/reserva/").status_code == 404

    def test_envio_con_imagenes(self, client, url_reserva):
        r = client.post(url_reserva, {**datos(), "imagenes": [png(), png("b.png")]})
        assert r.status_code == 302, r.content.decode()[:500]
        s = SolicitudReserva.objects.get()
        assert s.telefono == "+14075550190"
        assert s.imagenes.count() == 2
        assert s.huella_ip and "127.0.0.1" not in s.huella_ip
        assert s.imagenes.first().imagen.name.startswith("privado/solicitudes/")

    def test_menor_rechazado(self, client, url_reserva):
        hoy = timezone.localdate()
        r = client.post(url_reserva, datos(fecha_nacimiento=date(hoy.year - 16, 1, 1).isoformat()))
        assert r.status_code == 200
        assert "al menos 18" in r.content.decode()
        assert not SolicitudReserva.objects.exists()

    def test_campo_trampa(self, client, url_reserva):
        client.post(url_reserva, datos(web="http://spam.example"))
        assert not SolicitudReserva.objects.exists()

    def test_envio_demasiado_rapido(self, client, url_reserva):
        rapido = signing.TimestampSigner(salt=FIRMA_TIEMPO).sign(str(timezone.now().timestamp()))
        client.post(url_reserva, datos(t=rapido))
        assert not SolicitudReserva.objects.exists()

    def test_imagen_falsa_rechazada(self, client, url_reserva):
        falsa = SimpleUploadedFile("x.jpg", b"GIF89a<script>alert(1)</script>", content_type="image/jpeg")
        r = client.post(url_reserva, {**datos(), "imagenes": [falsa]})
        assert r.status_code == 200
        assert not SolicitudReserva.objects.exists()

    def test_demasiadas_imagenes(self, client, url_reserva, settings):
        settings.SUBIDAS_MAX_IMAGENES = 2
        r = client.post(url_reserva, {**datos(), "imagenes": [png(), png(), png()]})
        assert "Como máximo 2" in r.content.decode()

    def test_limite_de_envios(self, client, url_reserva):
        for _ in range(5):
            client.post(url_reserva, datos(t="malo"))
        assert client.post(url_reserva, datos()).status_code == 429

    def test_agenda_cerrada(self, client, url_reserva):
        a = AjustesEstudio.obtener()
        a.reservas_activas = False
        a.save()
        assert "Agenda cerrada" in client.get(url_reserva).content.decode()

    def test_imagenes_privadas(self, client, url_reserva):
        client.post(url_reserva, {**datos(), "imagenes": [png()]})
        img = SolicitudReserva.objects.get().imagenes.get()
        assert client.get(reverse("solicitudes:imagen", args=[img.pk])).status_code == 302


class TestBandejaSolicitudes:
    @pytest.fixture
    def solicitud(self, client, url_reserva):
        crear_predeterminados()
        client.post(url_reserva, {**datos(), "imagenes": [png()]})
        return SolicitudReserva.objects.get()

    def test_aceptar_crea_ficha_tatuaje_y_mensaje(self, cliente_verificado, solicitud):
        r = cliente_verificado.post(reverse("solicitudes:aprobar", args=[solicitud.pk]))
        solicitud.refresh_from_db()
        assert solicitud.estado == SolicitudReserva.Estado.APROBADA
        c = solicitud.cliente
        assert c.marketing_consentimiento and c.marketing_origen == "formulario"
        assert solicitud.tatuaje.zona == "antebrazo"
        assert FotoTatuaje.objects.filter(tatuaje=solicitud.tatuaje, tipo="referencia").count() == 1
        assert "/mensajes/" in r["Location"]

    def test_reutiliza_cliente_existente(self, cliente_verificado, solicitud):
        existente = Cliente.objects.create(nombre="Sofi", telefono="+14075550190")
        cliente_verificado.post(reverse("solicitudes:aprobar", args=[solicitud.pk]))
        solicitud.refresh_from_db()
        assert solicitud.cliente == existente
        assert Cliente.objects.count() == 1

    def test_dar_cita_marca_convertida(self, cliente_verificado, solicitud):
        from apps.agenda.models import TipoCita

        r = cliente_verificado.post(reverse("solicitudes:convertir", args=[solicitud.pk]))
        assert r["Location"].startswith(reverse("agenda:nueva"))
        solicitud.refresh_from_db()
        tipo = TipoCita.objects.get(nombre="Sesión")
        fecha = (timezone.localdate() + timezone.timedelta(days=9)).isoformat()
        cliente_verificado.post(
            r["Location"],
            {
                "cliente": solicitud.cliente.pk,
                "tipo": tipo.pk,
                "estado": "confirmada",
                "fecha": fecha,
                "hora": "12:00",
                "duracion": 120,
                "tatuaje": solicitud.tatuaje.pk,
                "fuera_de_horario": "on",
            },
        )
        solicitud.refresh_from_db()
        assert solicitud.estado == SolicitudReserva.Estado.CONVERTIDA
        assert solicitud.cita is not None

    def test_spam_borra_datos_e_imagenes(self, cliente_verificado, solicitud):
        ruta = solicitud.imagenes.get().imagen.path
        cliente_verificado.post(reverse("solicitudes:rechazar", args=[solicitud.pk]), {"spam": "1"})
        solicitud.refresh_from_db()
        import os

        assert solicitud.telefono == "" and not solicitud.imagenes.exists()
        assert not os.path.exists(ruta)

    def test_lista_y_detalle(self, cliente_verificado, solicitud):
        assert "Sofía" in cliente_verificado.get(reverse("solicitudes:lista")).content.decode()
        r = cliente_verificado.get(reverse("solicitudes:detalle", args=[solicitud.pk]))
        assert r.status_code == 200
        assert "wa.me/14075550190" in r.content.decode()

    def test_la_direccion_no_cambia_al_cerrar_y_abrir(self, cliente_verificado, url_reserva, client):
        r = cliente_verificado.get(reverse("solicitudes:lista"))
        html = r.content.decode()
        for ruta in ("/reserva/", "/es/reserva/", "/en/reserva/"):
            assert f"https://estudio.test{ruta}" in html
        assert "renovar" not in html.lower()
        cliente_verificado.post(reverse("solicitudes:enlace"), {"accion": "cerrar"})
        assert "Agenda cerrada" in client.get(url_reserva).content.decode()
        cliente_verificado.post(reverse("solicitudes:enlace"), {"accion": "abrir"})
        assert "Pide tu cita" in client.get(url_reserva).content.decode()

    def test_respuestas_en_el_idioma_que_eligio(self, cliente_verificado, client):
        crear_predeterminados()
        client.post(reverse("reserva_publica", kwargs={"idioma": "en"}), datos(idioma="en"))
        s = SolicitudReserva.objects.get()
        r = cliente_verificado.get(reverse("solicitudes:detalle", args=[s.pk]))
        assert "Hi Sofía" in r.content.decode() or "Hey Sofía" in r.content.decode()


class TestIdiomaYEnlacesFijos:
    def test_cada_direccion_en_su_idioma(self, client, db):
        es = client.get("/es/reserva/", HTTP_ACCEPT_LANGUAGE="en")
        en = client.get("/en/reserva/", HTTP_ACCEPT_LANGUAGE="es")
        assert es["Content-Language"] == "es" and '<html lang="es">' in es.content.decode()
        assert "Pide tu cita" in es.content.decode()
        assert en["Content-Language"] == "en" and '<html lang="en">' in en.content.decode()
        assert "Book your appointment" in en.content.decode()

    def test_sin_idioma_detecta_el_navegador(self, client, db):
        r = client.get("/reserva/?flash=3", HTTP_ACCEPT_LANGUAGE="es-419,es;q=0.9,en;q=0.5")
        assert r.status_code == 302 and r["Location"] == "/es/reserva/?flash=3"
        assert "Accept-Language" in r["Vary"]
        r = client.get("/reserva/", HTTP_ACCEPT_LANGUAGE="fr-FR,de;q=0.8")
        assert r["Location"] == "/en/reserva/"  # ni español ni inglés: inglés, como las clientas nuevas
        r = client.get("/reserva/", HTTP_ACCEPT_LANGUAGE="fr;q=0.9,es;q=0.4")
        assert r["Location"] == "/es/reserva/"

    def test_enlaces_antiguos_con_token_siguen_funcionando(self, client, db):
        r = client.get("/r/" + "a" * 43 + "/", HTTP_ACCEPT_LANGUAGE="en")
        assert r.status_code == 302 and r["Location"] == "/en/reserva/"
        assert client.get("/r/viejo/gracias/", HTTP_ACCEPT_LANGUAGE="es")["Location"] == "/es/reserva/"

    def test_selector_de_idioma_cambia_de_direccion(self, client, db):
        html = client.get("/es/reserva/?flash=7").content.decode()
        assert 'href="/en/reserva/?flash=7"' in html

    def test_el_formulario_propone_el_idioma_de_la_pagina(self, client, db):
        html = client.get("/en/reserva/").content.decode()
        assert '<input type="radio" name="idioma" value="en" id="id_idioma_1" checked>' in html
        html = client.get("/es/reserva/").content.decode()
        assert '<input type="radio" name="idioma" value="es" id="id_idioma_0" checked>' in html

    def test_la_solicitud_guarda_el_idioma_y_la_ficha_lo_hereda(self, client, cliente_verificado, db):
        crear_predeterminados()
        client.post("/en/reserva/", datos(idioma="es"))
        s = SolicitudReserva.objects.get()
        assert s.idioma == "es"
        cliente_verificado.post(reverse("solicitudes:aprobar", args=[s.pk]))
        s.refresh_from_db()
        assert s.cliente.idioma == "es"

    def test_sin_campo_de_idioma_usa_el_de_la_pagina(self, client, db):
        r = client.post("/en/reserva/", datos())
        assert r.status_code == 302 and r["Location"] == "/en/reserva/gracias/"
        assert SolicitudReserva.objects.get().idioma == "en"

    def test_ficha_existente_toma_el_idioma_elegido(self, client, cliente_verificado, db):
        crear_predeterminados()
        existente = Cliente.objects.create(nombre="Sofi", telefono="+14075550190", idioma="en")
        client.post("/es/reserva/", datos(idioma="es"))
        cliente_verificado.post(reverse("solicitudes:aprobar", args=[SolicitudReserva.objects.get().pk]))
        existente.refresh_from_db()
        assert existente.idioma == "es"

    def test_textos_del_estudio_en_su_idioma(self, client, db):
        a = AjustesEstudio.obtener()
        a.politica_senas = "Seña de 80 dólares."
        a.politica_senas_en = "80 dollar deposit."
        a.save()
        assert "80 dollar deposit." in client.get("/en/reserva/").content.decode()
        assert "Seña de 80 dólares." in client.get("/es/reserva/").content.decode()
        a.politica_senas_en = ""
        a.save()
        assert "Seña de 80 dólares." in client.get("/en/reserva/").content.decode()  # sin versión: la otra
