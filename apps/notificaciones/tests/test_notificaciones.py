"""Avisos: centro de notificaciones, Web Push (con el envío simulado) y los eventos que los disparan."""

import json
from datetime import datetime, time, timedelta

import pytest
from django.core import signing
from django.urls import reverse
from django.utils import timezone

from apps.agenda import servicios as agenda
from apps.agenda.forms import FIRMA_TIEMPO
from apps.agenda.models import Cita, EstadoCita, SolicitudReserva, TipoCita
from apps.clientes.models import Cliente
from apps.cuentas.models import Usuario
from apps.notificaciones import servicios
from apps.notificaciones.models import Notificacion, PreferenciasNotificacion, SuscripcionPush
from apps.notificaciones.views import endpoint_valido
from apps.nucleo import tokens

pytestmark = pytest.mark.django_db

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
P256DH = "B" + "A" * 86  # 87 caracteres, como una clave P-256 sin comprimir en base64url
AUTH = "A" * 22


class Envios(list):
    """Lo que se habría enviado; `respuestas` simula lo que contesta cada servicio push."""

    def __init__(self):
        super().__init__()
        self.respuestas = {}


@pytest.fixture
def enviados(monkeypatch):
    """Sustituye el envío real (sin red): guarda cada carga."""
    lista = Envios()

    def falso(envio):
        lista.append({**envio, "carga": json.loads(envio["carga"])})
        return lista.respuestas.get(envio["endpoint"], "ok")

    monkeypatch.setattr(servicios, "enviar_uno", falso)
    # Los tests corren dentro de una transacción que nunca se confirma: se envía en el acto.
    monkeypatch.setattr(servicios, "_al_confirmar", lambda funcion: funcion())
    return lista


def suscribir(usuario, endpoint=ENDPOINT):
    return servicios.suscribir(usuario, endpoint=endpoint, p256dh=P256DH, auth=AUTH, dispositivo="Chrome · Android")


def momento(dias, hora=12):
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(hora)))


class TestClaves:
    def test_clave_vapid_estable_y_valida(self, settings):
        from cryptography.hazmat.primitives.asymmetric import ec

        clave = servicios.clave_publica()
        assert len(clave) == 87 and servicios.clave_publica() == clave
        assert isinstance(servicios.clave_privada(), ec.EllipticCurvePrivateKey)
        settings.SECRET_KEY = "otra-clave-distinta-" * 3
        assert servicios.clave_publica() != clave

    def test_clave_explicita_mal_pegada_no_rompe(self, settings, cliente_verificado):
        settings.VAPID_PRIVATE_KEY = "esto-no-es-una-clave"
        assert servicios.clave_publica() == ""
        assert cliente_verificado.get(reverse("panel:inicio")).status_code == 200

    def test_envio_real_firmado(self, usuaria, monkeypatch):
        """Sin red: comprueba que pywebpush recibe la clave VAPID y los datos cifrables."""
        llamadas = []

        def webpush_falso(**kw):
            llamadas.append(kw)

        monkeypatch.setattr("pywebpush.webpush", webpush_falso)
        sus = suscribir(usuaria)
        assert servicios.probar(usuaria) == 1
        kw = llamadas[0]
        assert kw["subscription_info"]["endpoint"] == sus.endpoint
        assert kw["vapid_claims"]["sub"] == "https://estudio.test"
        assert json.loads(kw["data"])["titulo"] == "Notificaciones activadas"


class TestNotificar:
    def test_idempotente_con_clave(self, usuaria, enviados):
        suscribir(usuaria)
        assert servicios.notificar("solicitud", {"nombre": "Ana"}, clave="solicitud:1")
        assert servicios.notificar("solicitud", {"nombre": "Ana"}, clave="solicitud:1") is None
        assert Notificacion.objects.count() == 1 and len(enviados) == 1
        assert enviados[0]["carga"]["titulo"] == "Solicitud de reserva nueva"

    def test_preferencias_y_privacidad(self, usuaria, enviados):
        suscribir(usuaria)
        prefs = PreferenciasNotificacion.de(usuaria)
        prefs.desactivados = ["citas"]
        prefs.privadas = True
        prefs.save()
        servicios.notificar("cita_cancelada", {"nombre": "Ana", "inicio": momento(1).isoformat()})
        assert enviados == []  # silenciado, pero sigue en el centro de avisos
        assert Notificacion.objects.count() == 1
        servicios.notificar("solicitud", {"nombre": "Ana López", "resumen": "rosa"})
        assert "Ana" not in enviados[0]["carga"]["cuerpo"]

    def test_avisos_del_sistema_solo_a_la_propietaria(self, usuaria, enviados):
        ayudante = Usuario.objects.create_user(usuario="ayu", password="x" * 14, nombre="Ayu", rol="ayudante")
        suscribir(usuaria)
        suscribir(ayudante, "https://fcm.googleapis.com/fcm/send/otro")
        servicios.notificar("sistema", {"evento": "copia", "detalle": "x"}, solo_propietaria=True)
        assert [e["endpoint"] for e in enviados] == [ENDPOINT]
        assert servicios.sin_leer(ayudante) == 0 and servicios.sin_leer(usuaria) == 1

    def test_dispositivo_caducado_se_borra(self, usuaria, enviados):
        suscribir(usuaria)
        enviados.respuestas[ENDPOINT] = "caducada"
        servicios.notificar("solicitud", {"nombre": "Ana"})
        assert not SuscripcionPush.objects.exists()

    def test_fallo_suelto_no_borra(self, usuaria, enviados):
        suscribir(usuaria)
        enviados.respuestas[ENDPOINT] = "error"
        servicios.notificar("solicitud", {"nombre": "Ana"})
        assert SuscripcionPush.objects.get().fallos == 1

    def test_nunca_rompe_la_accion(self, usuaria, monkeypatch):
        suscribir(usuaria)

        def explota(*a, **kw):
            raise RuntimeError("servicio caído")

        monkeypatch.setattr(servicios, "_envios", explota)
        assert servicios.notificar("solicitud", {"nombre": "Ana"}) is not None


class TestEventos:
    def test_solicitud_de_reserva(self, client, usuaria, enviados):
        suscribir(usuaria)
        _x, token = tokens.crear_enlace("reserva", dias=30)
        tiempo = signing.TimestampSigner(salt=FIRMA_TIEMPO).sign(str(timezone.now().timestamp() - 30))
        r = client.post(
            reverse("reserva_publica", args=[token]),
            {
                "nombre": "Sofía",
                "apellidos": "Luna",
                "telefono": "(407) 555-0190",
                "fecha_nacimiento": "1995-04-02",
                "descripcion": "Una luna fine line en el antebrazo",
                "zona": "antebrazo",
                "tamano": "pequeno",
                "estilo": "fine_line",
                "acepta_privacidad": "on",
                "t": tiempo,
                "web": "",
            },
        )
        assert r.status_code == 302
        s = SolicitudReserva.objects.get()
        n = Notificacion.objects.get(tipo="solicitud")
        assert n.url == reverse("solicitudes:detalle", args=[s.pk])
        assert "Sofía Luna" in enviados[0]["carga"]["cuerpo"] and "luna fine line" in enviados[0]["carga"]["cuerpo"]

    def test_cambios_de_cita_desde_su_enlace(self, client, usuaria, enviados):
        suscribir(usuaria)
        tipo = TipoCita.objects.create(nombre="Sesión", categoria="sesion", duracion_minutos=120)
        cliente = Cliente.objects.create(nombre="Lucía", telefono="+14075550123")
        cita = Cita.objects.create(
            cliente=cliente, tipo=tipo, inicio=momento(2), fin=momento(2, 14), estado=EstadoCita.SOLICITADA
        )
        url = agenda.enlace_cita(cita).replace("https://estudio.test", "")
        client.post(url, {"accion": "confirmar"})
        client.post(url, {"accion": "reprogramar", "texto": "¿Puede ser el jueves?"})
        client.post(url, {"accion": "cancelar", "motivo": ""})
        tipos = list(Notificacion.objects.order_by("pk").values_list("tipo", flat=True))
        assert tipos == ["cita_confirmada", "cita_cambio", "cita_cancelada"]
        cuerpos = [e["carga"]["cuerpo"] for e in enviados]
        assert "Lucía confirmó su cita" in cuerpos[0] and "jueves" in cuerpos[1] and "hueco" in cuerpos[2]

    def test_fallo_de_un_generador(self, usuaria, enviados, monkeypatch):
        from apps.mensajeria import generadores

        suscribir(usuaria)

        def roto(hoy):
            raise RuntimeError("x")

        monkeypatch.setitem(generadores.GENERADORES, "cumpleanos", roto)
        generadores.ejecutar_diario(timezone.localdate())
        n = Notificacion.objects.get(tipo="sistema")
        assert n.solo_propietaria and n.datos["detalle"] == "cumpleanos"
        assert enviados[0]["carga"]["titulo"] == "Mensajes de hoy incompletos"

    def test_limite_de_ia(self, usuaria, enviados, settings):
        from apps.ia import servicios as ia
        from apps.ia.models import UsoIA
        from apps.nucleo.models import AjustesEstudio

        settings.OPENAI_API_KEY = "sk-test"
        a = AjustesEstudio.obtener()
        a.ia_limite_mensual = 1
        a.save()
        UsoIA.objects.create(funcion="x", exito=True)
        with pytest.raises(ia.ErrorIA):
            ia._comprobar()
        with pytest.raises(ia.ErrorIA):
            ia._comprobar()
        assert Notificacion.objects.filter(tipo="sistema", datos__evento="ia_cuota").count() == 1


class TestResumenDiario:
    def _preparar(self, usuaria, hora_resumen=9):
        suscribir(usuaria)
        prefs = PreferenciasNotificacion.de(usuaria)
        prefs.hora_resumen = hora_resumen
        prefs.save()
        Cliente.objects.create(telefono="+14075550123")  # sin nombre → mensaje de «completar datos»
        from apps.mensajeria.generadores import ejecutar_diario
        from apps.mensajeria.predeterminados import crear_predeterminados

        crear_predeterminados()
        ejecutar_diario(timezone.localdate())

    def test_a_su_hora_y_una_vez(self, usuaria, enviados):
        self._preparar(usuaria)
        hoy = timezone.localdate()
        a_las = lambda h: timezone.make_aware(datetime.combine(hoy, time(h, 5)))  # noqa: E731
        assert servicios.enviar_resumenes(a_las(8)) == 0  # aún no
        assert servicios.enviar_resumenes(a_las(9)) == 1
        assert servicios.enviar_resumenes(a_las(10)) == 0  # ya enviado hoy
        carga = enviados[0]["carga"]
        assert carga["etiqueta"] == "resumen" and "1 mensaje por enviar (1 para pedir datos)" in carga["cuerpo"]
        assert Notificacion.objects.filter(tipo="resumen").count() == 1

    def test_demasiado_tarde_no_se_envia(self, usuaria, enviados):
        self._preparar(usuaria, hora_resumen=7)
        tarde = timezone.make_aware(datetime.combine(timezone.localdate(), time(15, 5)))
        assert servicios.enviar_resumenes(tarde) == 0

    def test_sin_nada_pendiente_no_molesta(self, usuaria, enviados):
        suscribir(usuaria)
        PreferenciasNotificacion.de(usuaria)
        nueve = timezone.make_aware(datetime.combine(timezone.localdate(), time(9, 5)))
        assert servicios.enviar_resumenes(nueve) == 0 and not Notificacion.objects.exists()

    def test_comando(self, usuaria, enviados):
        from django.core.management import call_command

        call_command("enviar_avisos")


class TestVistas:
    def test_suscribir_y_baja(self, cliente_verificado, usuaria):
        url = reverse("notificaciones:suscribir")
        datos = {"endpoint": ENDPOINT, "keys": {"p256dh": P256DH, "auth": AUTH}}
        r = cliente_verificado.post(url, json.dumps(datos), content_type="application/json")
        assert r.status_code == 200 and r.json()["ok"]
        sus = SuscripcionPush.objects.get()
        assert sus.usuario == usuaria and sus.clave_vapid == servicios.clave_publica()
        r = cliente_verificado.post(
            reverse("notificaciones:baja"), json.dumps({"endpoint": ENDPOINT}), content_type="application/json"
        )
        assert not SuscripcionPush.objects.exists()

    def test_rechaza_servicios_desconocidos(self, cliente_verificado):
        for endpoint in ("http://fcm.googleapis.com/x", "https://intranet.local/x", "https://googleapis.com.evil.io/x"):
            datos = {"endpoint": endpoint, "keys": {"p256dh": P256DH, "auth": AUTH}}
            r = cliente_verificado.post(
                reverse("notificaciones:suscribir"), json.dumps(datos), content_type="application/json"
            )
            assert r.status_code == 400
        assert endpoint_valido("https://web.push.apple.com/QK1")
        assert endpoint_valido("https://updates.push.services.mozilla.com/wpush/v2/x")
        assert endpoint_valido("https://wns2-par02p.notify.windows.com/w/?token=x")

    def test_requiere_sesion(self, client):
        r = client.post(reverse("notificaciones:suscribir"), "{}", content_type="application/json")
        assert r.status_code == 302

    def test_centro_de_avisos_marca_vistos(self, cliente_verificado, usuaria):
        servicios.notificar("datos", {"nombre": "Ana", "campos": ["nombre"]}, url="/clientes/")
        assert servicios.sin_leer(usuaria) == 1
        html = cliente_verificado.get(reverse("panel:inicio")).content.decode()
        assert "Avisos: 1 sin ver" in html and "data-push-clave" in html
        html = cliente_verificado.get(reverse("notificaciones:lista")).content.decode()
        assert "Ficha completada" in html and "Ana completó: nombre." in html and "notificacion-nueva" in html
        assert servicios.sin_leer(usuaria) == 0

    def test_preferencias(self, cliente_verificado, usuaria):
        cliente_verificado.post(
            reverse("notificaciones:preferencias"),
            {"activos": ["solicitud", "resumen"], "hora_resumen": "8", "privadas": "on"},
        )
        prefs = PreferenciasNotificacion.objects.get(usuario=usuaria)
        assert prefs.hora_resumen == 8 and prefs.privadas
        assert set(prefs.desactivados) == {"citas", "datos", "sistema"}

    def test_probar_y_quitar(self, cliente_verificado, usuaria, enviados):
        sus = suscribir(usuaria)
        r = cliente_verificado.post(
            reverse("notificaciones:probar"), json.dumps({"endpoint": ENDPOINT}), content_type="application/json"
        )
        assert r.json()["enviadas"] == 1
        cliente_verificado.post(reverse("notificaciones:quitar", args=[sus.pk]))
        assert not SuscripcionPush.objects.exists()

    def test_service_worker_con_push(self, client):
        js = client.get(reverse("service_worker")).content.decode()
        assert 'addEventListener("push"' in js and 'addEventListener("notificationclick"' in js
