from django.contrib import messages
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from apps.nucleo import enlaces, tokens, visitas
from apps.nucleo.archivos import borrar_archivo, servir
from apps.nucleo.decoradores import idioma_en_url, vista_publica
from apps.nucleo.limites import limitar
from apps.nucleo.models import AjustesEstudio
from apps.nucleo.visitas import contar_visita

from .forms import DisenoForm
from .models import DisenoFlash

Proposito = tokens.EnlacePublico.Proposito


def lista(request):
    estado = request.GET.get("estado", "")
    qs = DisenoFlash.objects.annotate(n_solicitudes=Count("solicitudes"))
    if estado in DisenoFlash.Estado.values:
        qs = qs.filter(estado=estado)
    cuentas = {e: DisenoFlash.objects.filter(estado=e).count() for e in DisenoFlash.Estado.values}
    return render(
        request,
        "catalogo/lista.html",
        {
            "disenos": qs,
            "estado": estado,
            "estados": DisenoFlash.Estado.choices,
            "cuentas": cuentas,
            "enlaces": enlaces.variantes(Proposito.CATALOGO),
            "ajustes": AjustesEstudio.obtener(),
            "visitas": visitas.totales(Proposito.CATALOGO, 30),
        },
    )


def formulario(request, pk=None):
    diseno = get_object_or_404(DisenoFlash, pk=pk) if pk else None
    form = DisenoForm(request.POST or None, request.FILES or None, instance=diseno)
    if request.method == "POST":
        if diseno and "borrar" in request.POST:
            borrar_archivo(diseno.imagen)
            borrar_archivo(diseno.miniatura)
            diseno.delete()
            messages.success(request, _("Diseño eliminado."))
            return redirect("catalogo:lista")
        if form.is_valid():
            form.save()
            messages.success(request, _("Diseño guardado."))
            return redirect("catalogo:lista")
    return render(request, "catalogo/formulario.html", {"form": form, "diseno": diseno})


@require_POST
def cambiar_estado(request, pk):
    diseno = get_object_or_404(DisenoFlash, pk=pk)
    nuevo = request.POST.get("estado")
    if nuevo in DisenoFlash.Estado.values:
        diseno.estado = nuevo
        diseno.save(update_fields=["estado"])
    if request.headers.get("HX-Request"):
        return render(request, "catalogo/_tarjeta.html", {"d": diseno})
    return redirect("catalogo:lista")


@require_POST
def gestionar_enlace(request):
    """Publicar u ocultar el catálogo. Su dirección es fija: no se renueva."""
    ajustes = AjustesEstudio.obtener()
    accion = request.POST.get("accion")
    if accion == "publicar":
        ajustes.flash_publico = True
        ajustes.save(update_fields=["flash_publico", "actualizado_en"])
        messages.success(request, _("Catálogo publicado."))
    elif accion == "ocultar":
        ajustes.flash_publico = False
        ajustes.save(update_fields=["flash_publico", "actualizado_en"])
        messages.success(request, _("Catálogo oculto."))
    return redirect("catalogo:lista")


def imagen(request, pk, variante="mini"):
    d = get_object_or_404(DisenoFlash, pk=pk)
    return servir(d.miniatura if variante == "mini" else d.imagen)


# --- Público ------------------------------------------------------------------------------------
# Dirección fija: /catalogo/ (detecta el idioma), /es/catalogo/ y /en/catalogo/. Ver apps/nucleo/enlaces.py.


@vista_publica
def catalogo_auto(request):
    return enlaces.redirigir_a_idioma(request, Proposito.CATALOGO)


@vista_publica
def catalogo_antiguo(request, token):
    """Enlaces con token de antes de las direcciones fijas: llevan a la página fija."""
    return enlaces.redirigir_a_idioma(request, Proposito.CATALOGO)


@vista_publica
def imagen_antigua(request, token, pk, variante="mini"):
    nombre = "flash_publico_grande" if variante == "grande" else "flash_publico_imagen"
    return redirect(nombre, pk=pk)


@vista_publica
@idioma_en_url
@limitar("catalogo", limite=120, ventana_segundos=600, metodos=("GET",))
@contar_visita(Proposito.CATALOGO)
def publico(request, idioma):
    ajustes = AjustesEstudio.obtener()
    if not ajustes.flash_publico:
        return render(
            request,
            "publico/catalogo_oculto.html",
            {"reserva": ajustes.reservas_activas, "pagina": "catalogo"},
            status=404,
        )
    disenos = DisenoFlash.objects.filter(publico=True).exclude(estado=DisenoFlash.Estado.VENDIDO)
    return render(
        request,
        "publico/flash.html",
        {"disenos": disenos, "reserva": ajustes.reservas_activas, "catalogo": True, "pagina": "catalogo"},
    )


@vista_publica
@limitar("catalogo-img", limite=600, ventana_segundos=600, metodos=("GET",))
@cache_control(private=True, max_age=3600)
def imagen_publica(request, pk, variante="mini"):
    """Imagen de un diseño visible: la usan el catálogo y la página de reservas (flash elegido)."""
    ajustes = AjustesEstudio.obtener()
    if not (ajustes.flash_publico or ajustes.reservas_activas):
        raise Http404
    d = get_object_or_404(DisenoFlash, pk=pk)
    if not d.visible_al_publico:
        raise Http404
    respuesta = servir(d.miniatura if variante == "mini" else d.imagen)
    respuesta["Cache-Control"] = "private, max-age=3600"
    return respuesta
