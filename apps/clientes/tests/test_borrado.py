"""Borrado sencillo de clientes y tatuajes con todos sus datos (apps/clientes/borrado.py)."""

import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Cita, ImagenSolicitud, SolicitudReserva, TipoCita
from apps.clientes.models import (
    Cliente,
    ConsentimientoInformado,
    DatosSalud,
    FotoTatuaje,
    NotaCliente,
    Tatuaje,
)
from apps.cuentas.models import Usuario
from apps.finanzas.models import Pago
from apps.mensajeria.models import MensajePreparado
from apps.nucleo import tokens
from apps.nucleo.limpieza_archivos import borrar_fichas_vacias, caducar_consentimientos
from apps.nucleo.models import RegistroAuditoria

pytestmark = pytest.mark.django_db
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


def momento(dias: int, hora: int = 12):
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(hora)))


def archivo(nombre: str) -> ContentFile:
    return ContentFile(PNG, name=nombre)


@pytest.fixture
def tipo(db):
    return TipoCita.objects.create(nombre="Sesión", categoria="sesion", duracion_minutos=120)


@pytest.fixture
def eva(tipo):
    """Una clienta con de todo: tatuaje con foto, citas, cobros, mensajes, solicitud, notas y salud."""
    c = Cliente.objects.create(nombre="Eva", apellidos="Luna", telefono="+14075550111", email="eva@x.com")
    DatosSalud.objects.create(cliente=c, alergias="Látex")
    t = Tatuaje.objects.create(cliente=c, titulo="Rosa")
    FotoTatuaje.objects.create(tatuaje=t, tipo="resultado", imagen=archivo("f.png"), miniatura=archivo("m.png"))
    pasada = Cita.objects.create(cliente=c, tipo=tipo, tatuaje=t, inicio=momento(-10), fin=momento(-10, 14))
    Cita.objects.create(cliente=c, tipo=tipo, inicio=momento(5), fin=momento(5, 14))
    tokens.crear_enlace(tokens.EnlacePublico.Proposito.CITA, objeto_id=pasada.pk)
    Pago.objects.create(cliente=c, tatuaje=t, cita=pasada, importe=Decimal("300"), notas="Eva pagó en efectivo")
    MensajePreparado.objects.create(cliente=c, tipo="cuidados", clave="cuidados:x", texto="Hola Eva", tatuaje=t)
    NotaCliente.objects.create(cliente=c, texto="Le gusta el fineline")
    s = SolicitudReserva.objects.create(
        nombre="Eva",
        telefono="+14075550111",
        fecha_nacimiento=date(1990, 1, 1),
        descripcion="Rosa",
        cliente=c,
        tatuaje=t,
    )
    ImagenSolicitud.objects.create(solicitud=s, imagen=archivo("r.png"), miniatura=archivo("rm.png"))
    return c


def consentimiento(c, conservar_hasta):
    return ConsentimientoInformado.objects.create(
        cliente=c,
        version_texto=1,
        texto="Texto",
        nombre_firmante=c.nombre_completo,
        firma=archivo("firma.png"),
        pdf=ContentFile(b"%PDF-1.4", name="c.pdf"),
        hash_pdf="x" * 64,
        conservar_hasta=conservar_hasta,
    )


class TestEliminarCliente:
    def test_la_confirmacion_resume_y_no_borra(self, cliente_verificado, eva):
        r = cliente_verificado.get(reverse("clientes:eliminar", args=[eva.pk]))
        html = r.content.decode()
        assert r.status_code == 200
        assert "1 tatuaje" in html and "1 foto" in html and "2 citas" in html and "1 todavía pendiente" in html
        assert 'name="borrar_cobros"' in html and 'name="borrar_retenidos"' not in html
        assert "confirmar_nombre" not in html  # ya no hay que teclear el nombre
        assert Cliente.objects.filter(pk=eva.pk).exists()

    def test_borra_todo_y_sus_archivos(self, cliente_verificado, eva):
        rutas = [f.imagen.path for f in FotoTatuaje.objects.all()] + [
            i.imagen.path for i in ImagenSolicitud.objects.all()
        ]
        r = cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        assert r.status_code == 302 and r["Location"] == reverse("clientes:lista")
        assert not Cliente.objects.filter(pk=eva.pk).exists()
        for modelo in (Tatuaje, FotoTatuaje, Cita, MensajePreparado, NotaCliente, SolicitudReserva, DatosSalud):
            assert not modelo.objects.exists(), modelo
        assert not tokens.EnlacePublico.objects.filter(proposito="cita").exists()
        assert not any(os.path.exists(r) for r in rutas)
        registro = RegistroAuditoria.objects.get(accion="borrado")
        assert registro.datos["tatuajes"] == 1 and registro.datos["citas"] == 2

    def test_cobros_se_quedan_sin_nombre_por_defecto(self, cliente_verificado, eva):
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        pago = Pago.objects.get()
        assert pago.cliente is None and pago.tatuaje is None and pago.notas == "" and pago.importe == 300

    def test_cobros_se_borran_si_se_marca(self, cliente_verificado, eva):
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]), {"borrar_cobros": "1"})
        assert not Pago.objects.exists()

    def test_consentimientos_en_plazo_se_conservan_por_defecto(self, cliente_verificado, eva):
        hasta = timezone.localdate() + timedelta(days=400)
        consentimiento(eva, hasta)
        consentimiento(eva, timezone.localdate() - timedelta(days=1))  # ya caducado: se borra
        html = cliente_verificado.get(reverse("clientes:eliminar", args=[eva.pk])).content.decode()
        assert 'name="borrar_retenidos"' in html
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        ficha = Cliente.objects.get(pk=eva.pk)
        assert ficha.anonimizado and ficha.telefono == "" and ficha.email == "" and "Eva" not in ficha.nombre_completo
        assert ficha.consentimientos.count() == 1 and ficha.consentimientos.get().conservar_hasta == hasta
        assert not Cliente.objects.activos().filter(pk=eva.pk).exists()  # no sale en la lista
        assert not Tatuaje.objects.exists() and not Cita.objects.exists() and not DatosSalud.objects.exists()

    def test_consentimientos_en_plazo_se_borran_si_se_marca(self, cliente_verificado, eva):
        c = consentimiento(eva, timezone.localdate() + timedelta(days=400))
        ruta = c.pdf.path
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]), {"borrar_retenidos": "1"})
        assert not Cliente.objects.filter(pk=eva.pk).exists()
        assert not ConsentimientoInformado.objects.exists() and not os.path.exists(ruta)
        assert RegistroAuditoria.objects.get(accion="borrado").datos["consentimientos"] == 1

    def test_la_ficha_vacia_se_borra_sola_al_caducar(self, cliente_verificado, eva):
        consentimiento(eva, timezone.localdate() + timedelta(days=30))
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        assert borrar_fichas_vacias() == 0  # aún en plazo
        ConsentimientoInformado.objects.update(conservar_hasta=timezone.localdate() - timedelta(days=1))
        assert caducar_consentimientos() == 1
        assert borrar_fichas_vacias() == 1
        assert not Cliente.objects.filter(pk=eva.pk).exists()

    def test_limpieza_no_toca_fichas_anonimizadas_con_historial(self, cliente_verificado, eva):
        from apps.clientes import rgpd

        rgpd.anonimizar(eva)
        assert borrar_fichas_vacias() == 0
        assert Cliente.objects.filter(pk=eva.pk).exists()

    def test_quita_el_nombre_de_la_auditoria(self, cliente_verificado, eva):
        cliente_verificado.get(reverse("clientes:exportar", args=[eva.pk]))
        assert RegistroAuditoria.objects.filter(descripcion__icontains="Eva Luna").exists()
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        assert not RegistroAuditoria.objects.filter(descripcion__icontains="Eva").exists()

    def test_solo_la_propietaria(self, client, eva):
        ayudante = Usuario.objects.create_user(usuario="ayu", password="x" * 14, nombre="Ayu", rol="ayudante")
        client.force_login(ayudante)
        assert client.get(reverse("clientes:eliminar", args=[eva.pk])).status_code == 403
        assert client.post(reverse("clientes:eliminar", args=[eva.pk])).status_code == 403
        assert Cliente.objects.filter(pk=eva.pk).exists()
        assert (
            reverse("clientes:eliminar", args=[eva.pk])
            not in client.get(reverse("clientes:ficha", args=[eva.pk])).content.decode()
        )

    def test_boton_visible_en_la_ficha(self, cliente_verificado, eva):
        html = cliente_verificado.get(reverse("clientes:ficha", args=[eva.pk])).content.decode()
        assert reverse("clientes:eliminar", args=[eva.pk]) in html

    def test_ficha_anonimizada_se_puede_eliminar(self, cliente_verificado, eva):
        from apps.clientes import rgpd

        rgpd.anonimizar(eva)
        html = cliente_verificado.get(reverse("clientes:ficha", args=[eva.pk])).content.decode()
        assert reverse("clientes:eliminar", args=[eva.pk]) in html
        cliente_verificado.post(reverse("clientes:eliminar", args=[eva.pk]))
        assert not Cliente.objects.filter(pk=eva.pk).exists()


class TestEliminarTatuaje:
    def test_confirmacion_resume_y_no_borra(self, cliente_verificado, eva):
        t = eva.tatuajes.get()
        html = cliente_verificado.get(reverse("clientes:tatuaje_eliminar", args=[t.pk])).content.decode()
        assert "1 foto" in html and "1 sesión" in html and "1 mensaje" in html and 'name="borrar_cobros"' in html
        assert Tatuaje.objects.filter(pk=t.pk).exists()

    def test_borra_tatuaje_fotos_sesiones_y_mensajes(self, cliente_verificado, eva):
        t = eva.tatuajes.get()
        ruta = t.fotos.get().imagen.path
        r = cliente_verificado.post(reverse("clientes:tatuaje_eliminar", args=[t.pk]))
        assert r["Location"] == reverse("clientes:ficha", args=[eva.pk])
        assert not Tatuaje.objects.exists() and not FotoTatuaje.objects.exists() and not os.path.exists(ruta)
        assert Cita.objects.count() == 1  # la cita sin tatuaje sigue
        assert not MensajePreparado.objects.exists() and not SolicitudReserva.objects.exists()
        pago = Pago.objects.get()
        assert pago.cliente == eva and pago.tatuaje is None  # el cobro sigue en la ficha
        assert Cliente.objects.filter(pk=eva.pk, telefono="+14075550111").exists()

    def test_conserva_los_consentimientos_de_la_ficha(self, cliente_verificado, eva):
        c = consentimiento(eva, timezone.localdate() + timedelta(days=400))
        c.cita = eva.citas.filter(tatuaje__isnull=False).get()
        c.save()
        cliente_verificado.post(reverse("clientes:tatuaje_eliminar", args=[eva.tatuajes.get().pk]))
        c.refresh_from_db()
        assert c.cliente == eva and c.cita is None

    def test_cobros_se_borran_si_se_marca(self, cliente_verificado, eva):
        cliente_verificado.post(
            reverse("clientes:tatuaje_eliminar", args=[eva.tatuajes.get().pk]), {"borrar_cobros": "1"}
        )
        assert not Pago.objects.exists()

    def test_boton_en_la_pagina_del_tatuaje_y_en_el_formulario(self, cliente_verificado, eva):
        t = eva.tatuajes.get()
        url = reverse("clientes:tatuaje_eliminar", args=[t.pk])
        assert url in cliente_verificado.get(reverse("clientes:tatuaje", args=[t.pk])).content.decode()
        assert url in cliente_verificado.get(reverse("clientes:tatuaje_editar", args=[t.pk])).content.decode()
