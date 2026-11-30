"""Cada clienta recibe los mensajes en su idioma (Cliente.idioma, inglés por defecto)."""

from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Cita, TipoCita
from apps.clientes.models import Cliente
from apps.mensajeria import servicios, variables
from apps.mensajeria.models import Categoria, Plantilla
from apps.mensajeria.predeterminados import crear_predeterminados

pytestmark = pytest.mark.django_db


@pytest.fixture
def estudio(db):
    crear_predeterminados()


def cita_para(cliente, dias=3):
    tipo = TipoCita.objects.get(nombre="Sesión")
    inicio = timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(15)))
    return Cita.objects.create(cliente=cliente, tipo=tipo, inicio=inicio, fin=inicio + timedelta(hours=3))


class TestPreferencia:
    def test_por_defecto_ingles(self):
        assert Cliente.objects.create(nombre="Ana", telefono="+14075550100").idioma == "en"

    def test_formulario_de_ficha(self, cliente_verificado):
        cliente_verificado.post(
            reverse("clientes:nuevo"),
            {"nombre": "Lu", "telefono": "4075550101", "canal_preferido": "whatsapp", "idioma": "es"},
        )
        assert Cliente.objects.get().idioma == "es"

    def test_ficha_muestra_sus_enlaces_en_su_idioma(self, cliente_verificado):
        c = Cliente.objects.create(nombre="Lu", telefono="+14075550101", idioma="es")
        html = cliente_verificado.get(reverse("clientes:ficha", args=[c.pk])).content.decode()
        assert "https://estudio.test/es/reserva/" in html and "Pasar a inglés" in html

    def test_filtro_por_idioma_en_la_lista(self, cliente_verificado):
        Cliente.objects.create(nombre="Lucía", telefono="+14075550101", idioma="es")
        Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        html = cliente_verificado.get(reverse("clientes:lista"), {"idioma": "es"}).content.decode()
        assert "Lucía" in html and "Lucy" not in html


class TestMensajes:
    def test_cada_una_en_su_idioma(self, estudio):
        es = Cliente.objects.create(nombre="Lucía", telefono="+14075550101", idioma="es")
        en = Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        p = Plantilla.para(Categoria.RECORDATORIO)
        m_es, _ = servicios.preparar(es, tipo=Categoria.RECORDATORIO, clave="a", plantilla=p, cita=cita_para(es))
        m_en, _ = servicios.preparar(en, tipo=Categoria.RECORDATORIO, clave="b", plantilla=p, cita=cita_para(en, 4))
        assert m_es.texto.startswith("¡Hola Lucía!") and m_es.idioma == "es"
        assert m_en.texto.startswith("Hi Lucy!") and m_en.idioma == "en"
        assert "Session" not in m_es.texto
        # Fechas en su idioma
        assert any(
            d in m_en.texto for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        )

    def test_sin_version_en_su_idioma_usa_la_otra_y_lo_marca(self, estudio):
        en = Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        p = Plantilla.objects.create(nombre="Solo español", categoria=Categoria.GENERAL, cuerpo="Hola {nombre}")
        m, _ = servicios.preparar(en, tipo=Categoria.GENERAL, clave="c", plantilla=p, promocional=False)
        assert m.texto == "Hola Lucy" and m.idioma == "es" and m.en_otro_idioma

    def test_enlace_de_reserva_y_catalogo_en_su_idioma(self, estudio):
        es = Cliente.objects.create(nombre="Lucía", telefono="+14075550101", idioma="es")
        en = Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        texto = "{enlace_reserva} {enlace_catalogo}"
        assert variables.renderizar(texto, variables.contexto(es)) == (
            "https://estudio.test/es/reserva/ https://estudio.test/es/catalogo/"
        )
        assert variables.renderizar(texto, variables.contexto(en)) == (
            "https://estudio.test/en/reserva/ https://estudio.test/en/catalogo/"
        )

    def test_cuidados_y_tipo_de_cita_en_su_idioma(self, estudio):
        en = Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        ctx = variables.contexto(en, cita=cita_para(en))
        assert ctx["tipo_cita"] == "Session"
        assert ctx["cuidados"].startswith("Wash")

    def test_cambiar_idioma_rehace_los_pendientes_no_editados(self, cliente_verificado, estudio):
        c = Cliente.objects.create(nombre="Lucy", telefono="+14075550102", idioma="en")
        p = Plantilla.para(Categoria.RECORDATORIO)
        intacto, _ = servicios.preparar(c, tipo=Categoria.RECORDATORIO, clave="r1", plantilla=p, cita=cita_para(c))
        editado, _ = servicios.preparar(c, tipo=Categoria.RECORDATORIO, clave="r2", plantilla=p, cita=cita_para(c, 5))
        editado.texto = "Hey Lucy, see you soon!"
        editado.save()
        r = cliente_verificado.post(reverse("clientes:idioma", args=[c.pk]), {"idioma": "es"})
        assert r.status_code == 302
        c.refresh_from_db()
        intacto.refresh_from_db()
        editado.refresh_from_db()
        assert c.idioma == "es"
        assert intacto.texto.startswith("¡Hola Lucy!") and intacto.idioma == "es"
        assert "/c/" in intacto.texto  # el enlace a su cita sigue ahí
        assert editado.texto == "Hey Lucy, see you soon!" and editado.idioma == "en"

    def test_mensaje_suelto_desde_plantilla_en_su_idioma(self, cliente_verificado, estudio):
        c = Cliente.objects.create(nombre="Lucía", telefono="+14075550101", idioma="es")
        p = Plantilla.para(Categoria.RECORDATORIO)
        r = cliente_verificado.get(reverse("mensajeria:texto_plantilla"), {"plantilla": p.pk, "cliente": c.pk})
        assert r.content.decode().startswith("¡Hola Lucía!")


class TestPlantillas:
    def test_editor_con_dos_textos(self, cliente_verificado, estudio):
        p = Plantilla.para(Categoria.RECORDATORIO)
        html = cliente_verificado.get(reverse("mensajeria:plantilla_editar", args=[p.pk])).content.decode()
        assert 'name="cuerpo"' in html and 'name="cuerpo_en"' in html
        assert 'id="vista-previa-es"' in html and 'id="vista-previa-en"' in html

    def test_basta_con_un_idioma(self, cliente_verificado, estudio):
        datos = {"nombre": "Promo", "categoria": Categoria.GENERAL, "activa": "on"}
        r = cliente_verificado.post(reverse("mensajeria:plantilla_nueva"), {**datos, "cuerpo": "", "cuerpo_en": ""})
        assert r.status_code == 200 and not Plantilla.objects.filter(nombre="Promo").exists()
        cliente_verificado.post(reverse("mensajeria:plantilla_nueva"), {**datos, "cuerpo_en": "Hi {nombre}"})
        assert Plantilla.objects.get(nombre="Promo").idiomas_que_faltan == ["es"]

    def test_variables_invalidas_en_ingles(self, cliente_verificado, estudio):
        datos = {"nombre": "Mala", "categoria": Categoria.GENERAL, "cuerpo": "Hola", "cuerpo_en": "Hi {nombr}"}
        r = cliente_verificado.post(reverse("mensajeria:plantilla_nueva"), datos)
        assert "{nombr}" in r.content.decode() and not Plantilla.objects.filter(nombre="Mala").exists()

    def test_vista_previa_por_idioma(self, cliente_verificado, estudio):
        r = cliente_verificado.post(reverse("mensajeria:vista_previa") + "?idioma=en", {"cuerpo_en": "Hi {nombre}"})
        assert 'id="vista-previa-en"' in r.content.decode() and "Hi Lucy" in r.content.decode()

    def test_lista_avisa_de_lo_que_falta(self, cliente_verificado, estudio):
        Plantilla.objects.create(nombre="Solo ES", categoria=Categoria.GENERAL, cuerpo="Hola")
        html = cliente_verificado.get(reverse("mensajeria:plantillas")).content.decode()
        assert "sin EN" in html
