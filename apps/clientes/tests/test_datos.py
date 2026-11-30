"""«Completar datos»: enlace personal, página pública, sugerencia diaria y campañas no promocionales."""

from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Cita, TipoCita
from apps.clientes import datos
from apps.clientes.models import Cliente, NotaCliente
from apps.mensajeria import generadores, segmentos, variables
from apps.mensajeria.forms import CampanaForm
from apps.mensajeria.models import Campana, Categoria, MensajePreparado, Plantilla
from apps.mensajeria.predeterminados import crear_plantillas_nuevas, crear_predeterminados
from apps.notificaciones.models import Notificacion
from apps.nucleo.models import AjustesEstudio

pytestmark = pytest.mark.django_db


@pytest.fixture
def estudio(db):
    crear_predeterminados()


def ruta(url: str) -> str:
    return url.replace("https://estudio.test", "")


def solo_telefono(tel="+14075550123", **extra):
    extra.setdefault("idioma", "es")  # los textos de estos tests están en español
    return Cliente.objects.create(telefono=tel, **extra)


class TestFichaSinNombre:
    def test_etiquetas(self):
        c = solo_telefono()
        assert c.sin_nombre and c.datos_incompletos
        assert c.nombre_completo == "Sin nombre · (407) 555-0123" == c.nombre_corto
        assert c.nombre_real == ""
        assert c.datos_que_faltan() == ["nombre", "fecha_nacimiento", "email_o_instagram"]
        assert Cliente.objects.create(nombre="", instagram="ana.ink").nombre_completo == "Sin nombre · @ana.ink"

    def test_saludo_sin_nombre_en_los_mensajes(self):
        c = solo_telefono()
        texto = variables.renderizar("¡Hola {nombre}! ¿Qué tal, {nombre_completo}?", variables.contexto(c))
        assert texto == "¡Hola! ¿Qué tal?"

    def test_la_variable_vacia_de_otro_tipo_se_sigue_viendo(self):
        assert variables.renderizar("Hola {nombre} {instagram}", {"nombre": "", "instagram": ""}) == "Hola {instagram}"


class TestEnlacePublico:
    def test_rellena_solo_lo_que_falta(self, client):
        c = solo_telefono(email="ya@tengo.com")
        url = ruta(datos.enlace_datos(c))
        html = client.get(url).content.decode()
        assert 'name="nombre"' in html and 'name="email"' not in html and 'name="telefono"' not in html
        assert "Ya tengo tu" in html

        r = client.post(
            url,
            {
                "nombre": "  Ana  ",
                "apellidos": "López",
                "telefono": "4075559999",  # no está en el formulario: se ignora
                "email": "otro@x.com",  # ya tenía uno: no se sobrescribe
                "instagram": "@ana.ink",
                "fecha_nacimiento": "1994-03-21",
                "canal_preferido": "sms",
                "acepta_promociones": "on",
            },
        )
        assert r.status_code == 200 and "Tus datos están al día" in r.content.decode()
        c.refresh_from_db()
        assert (c.nombre, c.apellidos, c.instagram) == ("Ana", "López", "ana.ink")
        assert c.telefono == "+14075550123" and c.email == "ya@tengo.com"
        assert str(c.fecha_nacimiento) == "1994-03-21" and c.canal_preferido == "sms"
        assert c.marketing_consentimiento and c.marketing_origen == "datos"
        assert NotaCliente.objects.filter(cliente=c, origen="datos").exists()
        aviso = Notificacion.objects.get(tipo="datos")
        assert aviso.datos["nombre"] == "Ana" and "fecha_nacimiento" in aviso.datos["campos"]

    def test_baja_de_promociones(self, client):
        c = solo_telefono(nombre="Bea")
        c.dar_consentimiento("presencial")
        client.post(ruta(datos.enlace_datos(c)), {"canal_preferido": "whatsapp", "baja_promociones": "on"})
        c.refresh_from_db()
        assert not c.marketing_consentimiento

    def test_nombre_obligatorio_si_falta(self, client):
        c = solo_telefono()
        r = client.post(ruta(datos.enlace_datos(c)), {"canal_preferido": "whatsapp"})
        assert r.status_code == 200 and "Revisa los campos marcados" in r.content.decode()

    def test_enlace_invalido_o_de_ficha_borrada(self, client):
        assert client.get(reverse("datos_publico", args=["a" * 43])).status_code == 404
        c = solo_telefono()
        url = ruta(datos.enlace_datos(c))
        c.delete()
        assert client.get(url).status_code == 404


class TestPedirDatos:
    def test_desde_la_ficha(self, cliente_verificado, estudio):
        c = solo_telefono()
        html = cliente_verificado.get(reverse("clientes:ficha", args=[c.pk])).content.decode()
        assert "Le falta: nombre, cumpleaños" in html and "Pedirle sus datos" in html
        r = cliente_verificado.post(reverse("clientes:pedir_datos", args=[c.pk]))
        m = MensajePreparado.objects.get(cliente=c)
        assert r.status_code == 302 and r["Location"] == reverse("mensajeria:enviar", args=[m.pk])
        assert m.tipo == Categoria.DATOS and not m.es_promocional
        assert "/d/" in m.texto and "{nombre}" not in m.texto and m.texto.startswith("¡Hola! Te escribo")

    def test_no_contactar(self, cliente_verificado, estudio):
        c = solo_telefono(contacto_bloqueado=True)
        cliente_verificado.post(reverse("clientes:pedir_datos", args=[c.pk]))
        assert not MensajePreparado.objects.exists()

    def test_sin_plantilla_usa_un_texto_sencillo(self, cliente_verificado):
        c = solo_telefono(nombre="Ana")
        cliente_verificado.post(reverse("clientes:pedir_datos", args=[c.pk]))
        assert "/d/" in MensajePreparado.objects.get().texto


class TestSugerenciaDiaria:
    def test_pide_datos_a_unas_pocas_cada_dia(self, estudio):
        hoy = timezone.localdate()
        ajustes = AjustesEstudio.obtener()
        ajustes.datos_por_dia = 2
        ajustes.save()
        con_nombre = solo_telefono("+14075550101", nombre="Con nombre")  # le falta el cumpleaños
        sin_nombre = solo_telefono("+14075550102")
        solo_telefono("+14075550103", contacto_bloqueado=True)  # pidió no contactar
        Cliente.objects.create(nombre="Sin contacto")  # no hay forma de escribirle
        completa = solo_telefono("+14075550104", nombre="Completa")
        completa.fecha_nacimiento = hoy.replace(year=1990)
        completa.save()
        con_cita = solo_telefono("+14075550105")  # se completa en el estudio
        tipo = TipoCita.objects.first()
        inicio = timezone.make_aware(datetime.combine(hoy + timedelta(days=3), time(12)))
        Cita.objects.create(cliente=con_cita, tipo=tipo, inicio=inicio, fin=inicio + timedelta(hours=1))
        tercera = solo_telefono("+14075550106")

        assert generadores.generar_datos(hoy) == 2
        elegidas = set(MensajePreparado.objects.values_list("cliente_id", flat=True))
        assert elegidas == {sin_nombre.pk, tercera.pk}  # primero las que no tienen nombre
        m = MensajePreparado.objects.first()
        assert m.tipo == Categoria.DATOS and not m.es_promocional and "Le falta" in m.motivo
        # Mismo día: ya está el cupo. Al día siguiente, la siguiente (y nunca repetir pronto).
        assert generadores.generar_datos(hoy) == 0
        assert generadores.generar_datos(hoy + timedelta(days=1)) == 1
        assert MensajePreparado.objects.filter(cliente=con_nombre).exists()
        assert generadores.generar_datos(hoy + timedelta(days=2)) == 0

    def test_desactivada_con_cero(self, estudio):
        ajustes = AjustesEstudio.obtener()
        ajustes.datos_por_dia = 0
        ajustes.save()
        solo_telefono()
        assert generadores.generar_datos(timezone.localdate()) == 0

    def test_esta_en_la_bandeja_diaria(self, estudio):
        solo_telefono()
        resultado = generadores.ejecutar_diario(timezone.localdate())
        assert resultado["datos"] == 1


class TestCampanaDatos:
    def test_llega_tambien_a_quien_no_acepto_promociones(self, estudio):
        sin_consentimiento = solo_telefono("+14075550111")
        con_consentimiento = solo_telefono("+14075550112", nombre="Eva")
        con_consentimiento.dar_consentimiento("presencial")
        solo_telefono("+14075550113", contacto_bloqueado=True)
        plantilla = Plantilla.para(Categoria.DATOS)
        campana = Campana.objects.create(
            nombre="Datos", plantilla=plantilla, segmento="datos_incompletos", fecha_inicio=timezone.localdate()
        )
        assert campana.pide_datos
        assert generadores.lanzar_campana(campana) == 2
        mensajes = MensajePreparado.objects.filter(campana=campana)
        assert set(mensajes.values_list("cliente_id", flat=True)) == {sin_consentimiento.pk, con_consentimiento.pk}
        assert all(m.tipo == Categoria.DATOS and not m.es_promocional for m in mensajes)

    def test_recuento(self, estudio):
        solo_telefono()
        r = segmentos.recuento("sin_nombre", pide_datos=True)
        assert r["destinatarios"] == r["contactables"] == 1 and r["con_consentimiento"] == 0

    def test_plantilla_de_datos_sin_enlace(self, estudio):
        p = Plantilla.objects.create(nombre="Mala", categoria=Categoria.DATOS, cuerpo="Hola {nombre}")
        form = CampanaForm(
            {
                "nombre": "x",
                "plantilla": p.pk,
                "segmento": "sin_nombre",
                "fecha_inicio": timezone.localdate().isoformat(),
                "por_dia": 10,
            }
        )
        assert not form.is_valid() and "enlace_datos" in str(form.errors)

    def test_pantalla_nueva_campana(self, cliente_verificado, estudio):
        solo_telefono()
        url = reverse("mensajeria:campana_nueva") + "?segmento=datos_incompletos&plantilla=datos"
        html = cliente_verificado.get(url).content.decode()
        assert "Campaña para completar datos" in html
        html = cliente_verificado.get(reverse("mensajeria:campanas")).content.decode()
        assert "Les faltan datos" in html

    def test_estudio_ya_desplegado_recibe_la_plantilla_nueva(self, db):
        crear_predeterminados()
        Plantilla.objects.filter(categoria=Categoria.DATOS).delete()
        assert crear_plantillas_nuevas() == 1
        assert crear_plantillas_nuevas() == 0  # una sola vez
        p = Plantilla.para(Categoria.DATOS)
        assert "{enlace_datos}" in p.cuerpo and not p.es_promocional


class TestPanelYLista:
    def test_tarjeta_en_hoy_y_filtro(self, cliente_verificado, estudio):
        solo_telefono()
        Cliente.objects.create(nombre="Completa", telefono="+14075550199", fecha_nacimiento="1990-01-01")
        assert "Fichas incompletas" in cliente_verificado.get(reverse("panel:inicio")).content.decode()
        html = cliente_verificado.get(reverse("clientes:lista") + "?filtro=incompletos").content.decode()
        assert "Sin nombre" in html and "Completa" not in html


class TestIdiomaDeLaClienta:
    def test_la_pagina_sale_en_su_idioma(self, client, estudio):
        c = solo_telefono(idioma="en")
        url = ruta(datos.enlace_datos(c))
        r = client.get(url, HTTP_ACCEPT_LANGUAGE="es")
        assert r["Content-Language"] == "en" and '<html lang="en">' in r.content.decode()
        r = client.get(url + "?lang=es")
        assert r["Content-Language"] == "es" and 'href="' in r.content.decode()

    def test_puede_elegir_su_idioma_y_se_guarda(self, client, estudio):
        c = solo_telefono(idioma="en")
        url = ruta(datos.enlace_datos(c))
        client.post(url, {"nombre": "Bea", "canal_preferido": "whatsapp", "idioma": "es"})
        c.refresh_from_db()
        assert c.idioma == "es"

    def test_mensaje_para_pedir_datos_en_su_idioma(self, cliente_verificado, estudio):
        c = solo_telefono(idioma="en")
        cliente_verificado.post(reverse("clientes:pedir_datos", args=[c.pk]))
        m = MensajePreparado.objects.get(cliente=c)
        assert m.idioma == "en" and m.texto.startswith("Hi!")
