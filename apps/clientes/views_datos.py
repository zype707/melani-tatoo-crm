"""«Completar datos»: pedirle a una clienta que rellene su ficha y la página pública donde lo hace."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.nucleo.decoradores import vista_publica
from apps.nucleo.limites import limitar
from apps.nucleo.models import AjustesEstudio

from . import datos
from .forms import DatosPublicosForm
from .models import Cliente


@require_POST
def pedir(request, pk):
    """Prepara el mensaje con su enlace personal y abre la pantalla de envío (WhatsApp, SMS o copiar)."""
    from apps.mensajeria import servicios as mensajeria
    from apps.mensajeria import variables
    from apps.mensajeria.models import Categoria, Plantilla
    from apps.nucleo import idioma

    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    permitido, motivo = mensajeria.puede_recibir(cliente, promocional=False)
    if not permitido:
        messages.error(request, motivo)
        return redirect("clientes:ficha", cliente.pk)
    plantilla = Plantilla.para(Categoria.DATOS)
    texto = None
    if plantilla is None:  # sin plantilla (la borraron): un texto sencillo con el enlace
        with idioma.contenido():
            texto = variables.limpiar_huecos(
                _("¡Hola %(nombre)s! ¿Me ayudas a completar tus datos? Es solo un minuto: %(enlace)s")
                % {"nombre": cliente.nombre, "enlace": datos.enlace_datos(cliente)}
            )
    mensaje, _creado = mensajeria.preparar(
        cliente,
        tipo=Categoria.DATOS,
        clave=f"datos:{cliente.pk}:manual:{timezone.now():%Y%m%d%H%M%S}",
        plantilla=plantilla,
        texto=texto,
        promocional=False,
        motivo=_("Le falta: %(datos)s") % {"datos": datos.etiquetas(cliente.datos_que_faltan())},
    )
    if mensaje is None:
        messages.error(
            request, _("No se pudo preparar el mensaje. Revisa que la plantilla «Completar datos» esté activa.")
        )
        return redirect("clientes:ficha", cliente.pk)
    return redirect("mensajeria:enviar", mensaje.pk)


@vista_publica
@limitar("datos_publico", 20, 3600)
def publico(request, token):
    """La clienta completa lo que falta de su ficha. No ve ni puede cambiar lo que ya está guardado."""
    ajustes = AjustesEstudio.obtener()
    cliente = datos.cliente_del_enlace(token)
    if cliente is None:
        return render(request, "publico/enlace_invalido.html", {"ajustes": ajustes}, status=404)
    form = DatosPublicosForm(request.POST or None, cliente=cliente)
    if request.method == "POST" and form.is_valid():
        cambios = datos.completar(cliente, form.cleaned_data)
        return render(
            request,
            "publico/datos_gracias.html",
            {"ajustes": ajustes, "cliente": cliente, "cambios": cambios, "reservas": _reservas_abiertas(ajustes)},
        )
    return render(request, "publico/datos.html", {"ajustes": ajustes, "cliente": cliente, "form": form})


def _reservas_abiertas(ajustes) -> str:
    """Enlace a la página de reservas si está abierta (para quien ya está pensando en su próximo tatuaje)."""
    from apps.nucleo import tokens

    if not ajustes.reservas_activas:
        return ""
    enlace = tokens.enlace_estudio_vigente(tokens.EnlacePublico.Proposito.RESERVA)
    if not enlace:
        return ""
    from django.urls import reverse

    return reverse("reserva_publica", args=[enlace.token_visible])
