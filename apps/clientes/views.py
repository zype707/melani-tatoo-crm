from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Max, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext
from django.views.decorators.http import require_POST

from apps.agenda.models import Cita, EstadoCita
from apps.nucleo import enlaces
from apps.nucleo import idioma as idiomas
from apps.nucleo.archivos import borrar_archivo, servir
from apps.nucleo.auditoria import Accion, registrar
from apps.nucleo.decoradores import solo_propietaria
from apps.nucleo.red import es_htmx

from . import servicios
from .forms import (
    ClienteForm,
    DatosSaludForm,
    EtiquetaForm,
    FotosForm,
    MarketingForm,
    NotaForm,
    TatuajeForm,
)
from .models import Cliente, DatosSalud, Etiqueta, FotoTatuaje, NotaCliente, Tatuaje

FILTROS = {
    "todos": gettext_lazy("Todos"),
    "proximas": gettext_lazy("Con cita"),
    "vip": gettext_lazy("VIP"),
    "nuevos": gettext_lazy("Nuevos del mes"),
    "marketing": gettext_lazy("Aceptan promociones"),
    "incompletos": gettext_lazy("Datos incompletos"),
}


def _filtrar(qs, filtro: str):
    hoy = timezone.localdate()
    if filtro == "proximas":
        return qs.filter(proxima_cita__isnull=False)
    if filtro == "vip":
        return qs.filter(etiquetas__nombre__iexact="vip")
    if filtro == "nuevos":
        return qs.filter(creado_en__year=hoy.year, creado_en__month=hoy.month)
    if filtro == "marketing":
        return qs.filter(marketing_consentimiento=True, contacto_bloqueado=False)
    if filtro == "incompletos":
        return qs.datos_incompletos()
    return qs


def lista(request):
    q = request.GET.get("q", "").strip()
    filtro = request.GET.get("filtro", "todos")
    etiqueta = request.GET.get("etiqueta", "")
    orden = request.GET.get("orden", "nombre")
    idioma_filtro = idiomas.normalizar(request.GET.get("idioma"))
    qs = servicios.anotar_listado(Cliente.objects.activos().buscar(q)).prefetch_related("etiquetas")
    qs = _filtrar(qs, filtro)
    if etiqueta.isdigit():
        qs = qs.filter(etiquetas__pk=etiqueta)
    if idioma_filtro:
        qs = qs.filter(idioma=idioma_filtro)
    qs = {
        "reciente": qs.order_by("-creado_en"),
        "visita": qs.order_by("-ultima_visita"),
        "gasto": qs.order_by("-gasto", "nombre"),
    }.get(orden, qs.order_by("nombre", "apellidos"))
    pagina = Paginator(qs.distinct(), 30).get_page(request.GET.get("pagina"))
    contexto = {
        "pagina": pagina,
        "q": q,
        "filtro": filtro,
        "filtros": FILTROS,
        "etiquetas": Etiqueta.objects.annotate(n=Count("clientes")).filter(n__gt=0),
        "etiqueta": etiqueta,
        "orden": orden,
        "idioma_filtro": idioma_filtro,
        "idiomas": idiomas.OPCIONES,
        "total": Cliente.objects.activos().count(),
    }
    if es_htmx(request) and request.headers.get("HX-Target") == "resultados":
        return render(request, "clientes/lista.html#resultados", contexto)
    return render(request, "clientes/lista.html", contexto)


def buscar(request):
    """Autocompletado (formulario de cita, lista de espera)."""
    q = request.GET.get("q", "").strip()
    resultados = Cliente.objects.activos().buscar(q)[:8] if len(q) >= 2 else []
    return render(request, "clientes/_buscar.html", {"resultados": resultados, "q": q})


def nuevo(request):
    form = ClienteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cliente = form.save(usuario=request.user)
        _avisar_duplicados(request, cliente)
        messages.success(request, _("%(nombre)s añadido.") % {"nombre": cliente.nombre_corto})
        return redirect("clientes:ficha", cliente.pk)
    return render(request, "clientes/formulario.html", {"form": form})


def editar(request, pk):
    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    form = ClienteForm(request.POST or None, instance=cliente)
    if request.method == "POST" and form.is_valid():
        form.save(usuario=request.user)
        _avisar_duplicados(request, cliente)
        messages.success(request, _("Ficha actualizada."))
        return redirect("clientes:ficha", cliente.pk)
    return render(request, "clientes/formulario.html", {"form": form, "cliente": cliente})


def _avisar_duplicados(request, cliente):
    otros = list(servicios.duplicados(cliente)[:3])
    if otros:
        nombres = ", ".join(o.nombre_completo for o in otros)
        messages.warning(
            request, _("Ojo: hay otras fichas con el mismo teléfono o email (%(nombres)s).") % {"nombres": nombres}
        )


def ficha(request, pk):
    cliente = get_object_or_404(
        Cliente.objects.prefetch_related(
            "etiquetas",
            Prefetch("tatuajes", queryset=Tatuaje.objects.prefetch_related("fotos")),
        ),
        pk=pk,
    )
    if cliente.anonimizado:
        return render(request, "clientes/anonimizado.html", {"cliente": cliente})
    salud = DatosSalud.objects.filter(cliente=cliente).first()
    proximas = cliente.citas.futuras().select_related("tipo")
    contexto = {
        "cliente": cliente,
        "salud": salud,
        "alertas_salud": salud.alertas() if salud else [],
        "es_menor": cliente.es_menor(),
        "stats": servicios.estadisticas(cliente),
        "proximas": proximas,
        "linea": servicios.linea_de_tiempo(cliente),
        "nota_form": NotaForm(initial={"origen": NotaCliente.Origen.MANUAL}),
        "espera": cliente.lista_espera.filter(activa=True).select_related("tipo"),
        "otro_idioma": "es" if idiomas.de_cliente(cliente) == "en" else "en",
        "sus_enlaces": _enlaces_para(cliente),
    }
    if cliente.datos_incompletos:
        from .datos import etiquetas

        contexto["faltan"] = etiquetas(cliente.datos_que_faltan())
        contexto["puede_pedir_datos"] = not cliente.contacto_bloqueado and bool(
            cliente.telefono or cliente.email or cliente.instagram
        )
    return render(request, "clientes/ficha.html", contexto)


def _enlaces_para(cliente) -> list[dict]:
    """Enlaces públicos fijos en el idioma de la clienta, para copiar y mandárselos."""
    from apps.nucleo.models import AjustesEstudio

    ajustes = AjustesEstudio.obtener()
    codigo = idiomas.de_cliente(cliente)
    filas = [{"clave": "reserva", "nombre": _("Página de reservas"), "url": enlaces.url_reserva(codigo)}]
    if ajustes.flash_publico:
        filas.append({"clave": "catalogo", "nombre": _("Catálogo de flash"), "url": enlaces.url_catalogo(codigo)})
    return filas


@require_POST
def cambiar_idioma(request, pk):
    """Cambia en un clic el idioma de la clienta y rehace sus mensajes pendientes (los no editados)."""
    from apps.mensajeria.servicios import reidiomar_pendientes

    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    nuevo = idiomas.normalizar(request.POST.get("idioma"))
    if nuevo and nuevo != cliente.idioma:
        cliente.idioma = nuevo
        cliente.save(update_fields=["idioma", "actualizado_en"])
        rehechos = reidiomar_pendientes(cliente)
        aviso = _("A partir de ahora se le escribe en %(idioma)s.") % {"idioma": idiomas.NOMBRES[nuevo]}
        if rehechos:
            aviso += " " + ngettext(
                "Su mensaje pendiente se ha rehecho en ese idioma.",
                "Sus %(n)s mensajes pendientes se han rehecho en ese idioma.",
                rehechos,
            ) % {"n": rehechos}
        messages.success(request, aviso)
    return redirect("clientes:ficha", cliente.pk)


def salud(request, pk):
    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    instancia = DatosSalud.objects.filter(cliente=cliente).first() or DatosSalud(cliente=cliente)
    form = DatosSaludForm(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Datos de salud guardados."))
        return redirect("clientes:ficha", cliente.pk)
    return render(request, "clientes/salud.html", {"form": form, "cliente": cliente})


@require_POST
def marketing(request, pk):
    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    form = MarketingForm(request.POST)
    if form.is_valid():
        if form.cleaned_data["accion"] == "alta":
            cliente.dar_consentimiento(form.cleaned_data["origen"], request.user, form.cleaned_data["notas"])
            messages.success(request, _("Consentimiento registrado."))
        else:
            cliente.retirar_consentimiento(form.cleaned_data["origen"], request.user, form.cleaned_data["notas"])
            _descartar_promocionales(cliente)
            messages.success(request, _("Baja registrada: no recibirá mensajes promocionales."))
        registrar(request, Accion.CONSENTIMIENTO, form.cleaned_data["accion"], objeto=cliente)
    return redirect("clientes:ficha", cliente.pk)


def _descartar_promocionales(cliente):
    try:
        from apps.mensajeria.servicios import descartar_promocionales

        descartar_promocionales(cliente)
    except ImportError:
        pass


@require_POST
def nota(request, pk):
    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    form = NotaForm(request.POST)
    if form.is_valid():
        n = form.save(commit=False)
        n.cliente, n.autor = cliente, request.user
        n.save()
        messages.success(request, _("Nota guardada."))
    return redirect(reverse("clientes:ficha", args=[cliente.pk]) + "#linea")


@require_POST
def borrar_nota(request, pk):
    n = get_object_or_404(NotaCliente, pk=pk)
    cliente_id = n.cliente_id
    n.delete()
    messages.success(request, _("Nota borrada."))
    return redirect("clientes:ficha", cliente_id)


# --- Tatuajes ---------------------------------------------------------------------------


def tatuaje_nuevo(request, pk):
    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    form = TatuajeForm(request.POST or None, initial={"fecha_inicio": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        t = form.save(commit=False)
        t.cliente = cliente
        t.save()
        messages.success(request, _("Tatuaje añadido."))
        return redirect("clientes:tatuaje", t.pk)
    return render(request, "clientes/tatuaje_formulario.html", {"form": form, "cliente": cliente})


def tatuaje_editar(request, pk):
    t = get_object_or_404(Tatuaje.objects.select_related("cliente"), pk=pk)
    form = TatuajeForm(request.POST or None, instance=t)
    if request.method == "POST":
        if "borrar" in request.POST:
            return redirect("clientes:tatuaje_eliminar", t.pk)
        if form.is_valid():
            form.save()
            messages.success(request, _("Tatuaje actualizado."))
            return redirect("clientes:tatuaje", t.pk)
    return render(request, "clientes/tatuaje_formulario.html", {"form": form, "cliente": t.cliente, "tatuaje": t})


def tatuaje(request, pk):
    t = get_object_or_404(Tatuaje.objects.select_related("cliente"), pk=pk)
    contexto = {
        "tatuaje": t,
        "cliente": t.cliente,
        "fotos": t.fotos.all(),
        "citas": t.citas.select_related("tipo").order_by("-inicio"),
        "pagos": t.pagos.all(),
        "fotos_form": FotosForm(),
        "realizadas": t.citas.filter(estado=EstadoCita.REALIZADA).count(),
    }
    return render(request, "clientes/tatuaje.html", contexto)


def tatuaje_eliminar(request, pk):
    """Confirmación y borrado de un tatuaje con sus fotos, sesiones y mensajes."""
    from . import borrado

    t = get_object_or_404(Tatuaje.objects.select_related("cliente"), pk=pk)
    if request.method == "POST":
        cliente_id, titulo = t.cliente_id, t.titulo
        resultado = borrado.eliminar_tatuaje(t, borrar_cobros=request.POST.get("borrar_cobros") == "1")
        registrar(request, Accion.BORRADO, f"Tatuaje eliminado (id {pk})", **resultado)
        messages.success(request, _("Tatuaje «%(titulo)s» eliminado con todos sus datos.") % {"titulo": titulo})
        return redirect("clientes:ficha", cliente_id)
    return render(
        request,
        "clientes/tatuaje_eliminar.html",
        {"tatuaje": t, "cliente": t.cliente, "r": borrado.resumen_tatuaje(t)},
    )


@require_POST
def subir_fotos(request, pk):
    t = get_object_or_404(Tatuaje, pk=pk)
    form = FotosForm(request.POST, request.FILES)
    if form.is_valid():
        for principal, mini in form.cleaned_data["imagenes"]:
            FotoTatuaje.objects.create(
                tatuaje=t,
                tipo=form.cleaned_data["tipo"],
                nota=form.cleaned_data["nota"],
                imagen=principal,
                miniatura=mini,
            )
        messages.success(request, _("Fotos subidas."))
    else:
        for errores in form.errors.values():
            for e in errores:
                messages.error(request, e)
    return redirect("clientes:tatuaje", t.pk)


def foto(request, pk, variante="completa"):
    f = get_object_or_404(FotoTatuaje, pk=pk)
    return servir(f.miniatura if variante == "mini" else f.imagen)


@require_POST
def borrar_foto(request, pk):
    f = get_object_or_404(FotoTatuaje, pk=pk)
    tatuaje_id = f.tatuaje_id
    borrar_archivo(f.imagen)
    borrar_archivo(f.miniatura)
    f.delete()
    messages.success(request, _("Foto eliminada."))
    return redirect("clientes:tatuaje", tatuaje_id)


# --- Etiquetas ------------------------------------------------------------------------------


def etiquetas(request):
    form = EtiquetaForm(request.POST or None)
    if request.method == "POST":
        if "borrar" in request.POST:
            Etiqueta.objects.filter(pk=request.POST.get("borrar")).delete()
            messages.success(request, _("Etiqueta eliminada."))
            return redirect("clientes:etiquetas")
        if form.is_valid():
            form.save()
            messages.success(request, _("Etiqueta creada."))
            return redirect("clientes:etiquetas")
    return render(
        request,
        "clientes/etiquetas.html",
        {"form": form, "etiquetas": Etiqueta.objects.annotate(n=Count("clientes"))},
    )


def tatuajes_de_cliente(request):
    """Opciones del selector de tatuaje al elegir cliente en una cita (HTMX)."""
    cliente_id = request.GET.get("cliente", "")
    tatuajes = Tatuaje.objects.filter(cliente_id=cliente_id) if cliente_id.isdigit() else []
    return render(request, "clientes/_opciones_tatuaje.html", {"tatuajes": tatuajes})


def citas_de_cliente(cliente):
    return Cita.objects.filter(cliente=cliente)


# --- Consentimiento informado (modo tablet) ---------------------------------------------------


def consentimiento(request, pk):
    """Modo tablet: la clienta lee, rellena y firma. Sale en su idioma (con ES/EN puede cambiarlo)."""
    from django.utils import translation

    from apps.agenda.models import Cita
    from apps.nucleo.decoradores import idioma_de_cliente
    from apps.nucleo.models import AjustesEstudio
    from apps.nucleo.red import ip_cliente

    from . import consentimiento as servicio
    from .forms import ConsentimientoForm

    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    ajustes = AjustesEstudio.obtener()
    cita = None
    if request.GET.get("cita", "").isdigit():
        cita = Cita.objects.filter(pk=request.GET["cita"], cliente=cliente).first()
    salud = DatosSalud.objects.filter(cliente=cliente).first()
    inicial = {
        "nombre_firmante": cliente.nombre_real,
        "fecha_nacimiento": cliente.fecha_nacimiento,
        "acepta_marketing": cliente.marketing_consentimiento,
    }
    if salud:
        inicial.update({c: getattr(salud, c) for c in ConsentimientoForm.CAMPOS_SALUD})
    codigo = idioma_de_cliente(request, cliente)
    with translation.override(codigo):
        request.LANGUAGE_CODE = codigo
        form = ConsentimientoForm(request.POST or None, initial=inicial, edad_minima=ajustes.edad_minima)
        if request.method == "POST" and form.is_valid():
            c = servicio.registrar(
                cliente,
                cita=cita,
                nombre=form.cleaned_data["nombre_firmante"],
                fecha_nacimiento=form.cleaned_data["fecha_nacimiento"],
                salud=form.salud(),
                firma_data_url=form.cleaned_data["firma"],
                autoriza_fotos=form.cleaned_data["autoriza_fotos"],
                acepta_marketing=form.cleaned_data["acepta_marketing"],
                ip=ip_cliente(request),
                usuario=request.user,
                idioma=codigo,
            )
            registrar(request, Accion.CONSENTIMIENTO, "Consentimiento informado firmado", objeto=c)
            return render(request, "clientes/consentimiento_listo.html", {"cliente": cliente, "c": c})
        return render(
            request,
            "clientes/consentimiento.html",
            {
                "form": form,
                "cliente": cliente,
                "cita": cita,
                "texto_consentimiento": ajustes.texto("texto_consentimiento", codigo),
            },
        )


def consentimiento_pdf(request, pk):
    from .models import ConsentimientoInformado

    c = get_object_or_404(ConsentimientoInformado, pk=pk)
    registrar(request, Accion.ACCESO_DOCUMENTO, "Consulta de consentimiento firmado", objeto=c)
    return servir(c.pdf, nombre=f"consentimiento-{c.pk}.pdf")


# --- Privacidad: exportar, anonimizar, eliminar ------------------------------------------------


def exportar_datos(request, pk):
    from django.http import HttpResponse

    from . import rgpd

    cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
    contenido = rgpd.exportar_cliente(cliente)
    registrar(request, Accion.EXPORTACION, f"Exportación de datos de {cliente.nombre_completo}", objeto=cliente)
    respuesta = HttpResponse(contenido, content_type="application/zip")
    respuesta["Content-Disposition"] = f'attachment; filename="datos-cliente-{cliente.pk}.zip"'
    return respuesta


def _nombre_confirmado(request, cliente) -> bool:
    escrito = " ".join(request.POST.get("confirmar_nombre", "").split()).lower()
    return escrito == " ".join(cliente.nombre_completo.split()).lower()


@require_POST
def anonimizar(request, pk):
    from . import rgpd

    @solo_propietaria
    def _accion(request):
        cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
        if not _nombre_confirmado(request, cliente):
            messages.error(request, _("Escribe el nombre completo exactamente para confirmar."))
            return redirect("clientes:ficha", pk)
        nombre = cliente.nombre_completo
        rgpd.anonimizar(cliente)
        registrar(request, Accion.ANONIMIZACION, f"Ficha anonimizada (antes: {nombre[:1]}…)", objeto=cliente)
        messages.success(
            request, _("Datos personales eliminados. Se conservan importes y consentimientos en plazo legal.")
        )
        return redirect("clientes:lista")

    return _accion(request)


@solo_propietaria
def eliminar(request, pk):
    """Confirmación y borrado definitivo de una ficha con todos sus datos (ver borrado.py)."""
    from django.utils.formats import date_format

    from . import borrado

    cliente = get_object_or_404(Cliente, pk=pk)
    if request.method == "POST":
        resultado = borrado.eliminar_cliente(
            cliente,
            borrar_cobros=request.POST.get("borrar_cobros") == "1",
            borrar_retenidos=request.POST.get("borrar_retenidos") == "1",
        )
        registrar(request, Accion.BORRADO, f"Cliente eliminado (id {pk})", **resultado)
        conservados = resultado["consentimientos_conservados"]
        if conservados:
            hasta = cliente.consentimientos.aggregate(hasta=Max("conservar_hasta"))["hasta"]
            messages.success(
                request,
                ngettext(
                    "Cliente eliminado. Se guarda %(n)s consentimiento firmado hasta el %(fecha)s, como exige la ley; luego se borra solo.",
                    "Cliente eliminado. Se guardan %(n)s consentimientos firmados hasta el %(fecha)s, como exige la ley; luego se borran solos.",
                    conservados,
                )
                % {"n": conservados, "fecha": date_format(hasta, "SHORT_DATE_FORMAT") if hasta else "—"},
            )
        else:
            messages.success(request, _("Cliente eliminado definitivamente con todos sus datos."))
        return redirect("clientes:lista")
    return render(request, "clientes/eliminar.html", {"cliente": cliente, "r": borrado.resumen_cliente(cliente)})


# --- Importación por lotes (CSV) ---------------------------------------------------------------

SESION_IMPORTACION = "importacion_clientes"
SESION_RESULTADO = "importacion_clientes_resultado"


def _columnas_importacion():
    from .importacion import ALIAS, DESCRIPCION_COLUMNAS

    return [
        {"campo": campo, "obligatoria": obligatoria, "texto": texto, "alias": ALIAS[campo][:4]}
        for campo, obligatoria, texto in DESCRIPCION_COLUMNAS
    ]


def _respuesta_csv(contenido: str, nombre: str):
    from django.http import HttpResponse

    respuesta = HttpResponse(contenido, content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


@solo_propietaria
def importar(request):
    """Paso 1: subir el CSV. Se analiza sin guardar nada y se pasa a la revisión."""
    from . import importacion
    from .forms import ImportarClientesForm

    form = ImportarClientesForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            importacion.analizar(form.texto, formato_fecha=form.cleaned_data["formato_fecha"])
        except importacion.ArchivoInvalido as exc:
            form.add_error("archivo", str(exc))
        else:
            request.session[SESION_IMPORTACION] = {
                "texto": form.texto,
                "nombre": form.cleaned_data["archivo"].name[:120],
                "formato_fecha": form.cleaned_data["formato_fecha"],
                "si_existe": form.cleaned_data["si_existe"],
                "etiqueta_lote": form.cleaned_data["etiqueta_lote"],
            }
            request.session.pop(SESION_RESULTADO, None)
            return redirect("clientes:importar_revisar")
    return render(
        request,
        "clientes/importar.html",
        {"form": form, "columnas": _columnas_importacion(), "total": Cliente.objects.activos().count()},
    )


@solo_propietaria
def importar_revisar(request):
    """Paso 2: vista previa fila a fila. Nada se guarda hasta pulsar «Importar»."""
    from . import importacion
    from .forms import ConfirmarImportacionForm

    datos = request.session.get(SESION_IMPORTACION)
    if not datos:
        return redirect("clientes:importar")
    try:
        analisis = importacion.analizar(datos["texto"], formato_fecha=datos["formato_fecha"])
    except importacion.ArchivoInvalido as exc:
        request.session.pop(SESION_IMPORTACION, None)
        messages.error(request, str(exc))
        return redirect("clientes:importar")

    completar = datos["si_existe"] == "completar"
    form = ConfirmarImportacionForm(request.POST or None)
    if request.method == "POST":
        if "cancelar" in request.POST:
            request.session.pop(SESION_IMPORTACION, None)
            messages.info(request, _("Importación cancelada. No se ha guardado nada."))
            return redirect("clientes:importar")
        if form.is_valid():
            if not analisis.nuevas and not (completar and analisis.existentes):
                messages.error(request, _("No hay ninguna fila que importar. Corrige el archivo y vuelve a subirlo."))
                return redirect("clientes:importar_revisar")
            resumen = importacion.importar(
                analisis,
                si_existe=datos["si_existe"],
                origen_consentimiento=form.cleaned_data["origen_consentimiento"],
                etiqueta_lote=datos["etiqueta_lote"],
                usuario=request.user,
            )
            registrar(
                request,
                Accion.IMPORTACION,
                f"Importación CSV «{datos['nombre']}»: {resumen['creados']} clientes nuevos",
                **resumen,
            )
            request.session[SESION_RESULTADO] = {
                **resumen,
                "nombre": datos["nombre"],
                "etiqueta_lote": datos["etiqueta_lote"],
                "errores_csv": importacion.csv_errores(analisis) if analisis.con_error else "",
            }
            request.session.pop(SESION_IMPORTACION, None)
            return redirect("clientes:importar_listo")

    limite = 200
    return render(
        request,
        "clientes/importar_revisar.html",
        {
            "form": form,
            "a": analisis,
            "datos": datos,
            "completar": completar,
            "a_importar": len(analisis.nuevas) + (len(analisis.existentes) if completar else 0),
            "limite": limite,
            "errores": analisis.con_error[:limite],
            "nuevas": analisis.nuevas[:limite],
            "existentes": analisis.existentes[:limite],
            "mapa": [(col, analisis.mapa[col]) for col in analisis.columnas if col in analisis.mapa],
            "sin_antiguedad": "cliente_desde" not in analisis.campos,
        },
    )


@solo_propietaria
def importar_listo(request):
    """Paso 3: resumen de lo importado."""
    resultado = request.session.get(SESION_RESULTADO)
    if not resultado:
        return redirect("clientes:importar")
    etiqueta = None
    if resultado.get("etiqueta_lote"):
        etiqueta = Etiqueta.objects.filter(nombre__iexact=resultado["etiqueta_lote"]).first()
    incompletas = Cliente.objects.contactables().con_contacto().datos_incompletos().count()
    return render(
        request,
        "clientes/importar_listo.html",
        {"r": resultado, "etiqueta": etiqueta, "incompletas": incompletas},
    )


@solo_propietaria
def importar_plantilla(request):
    """Plantilla completa con ejemplos o, con ?vacia=1, solo los títulos de nombre y teléfono."""
    from django.utils.translation import get_language

    from .importacion import plantilla_csv, plantilla_vacia_csv

    if request.GET.get("vacia"):
        return _respuesta_csv(plantilla_vacia_csv(get_language()), "plantilla-clientes-vacia.csv")
    return _respuesta_csv(plantilla_csv(get_language()), "plantilla-clientes.csv")


@solo_propietaria
def importar_errores(request):
    """Las filas que no entran, con el motivo, para corregirlas y volver a subirlas."""
    from django.http import Http404

    from . import importacion

    datos = request.session.get(SESION_IMPORTACION)
    if datos:
        try:
            analisis = importacion.analizar(datos["texto"], formato_fecha=datos["formato_fecha"])
        except importacion.ArchivoInvalido as exc:
            raise Http404 from exc
        return _respuesta_csv(importacion.csv_errores(analisis), "clientes-con-errores.csv")
    resultado = request.session.get(SESION_RESULTADO) or {}
    if not resultado.get("errores_csv"):
        raise Http404
    return _respuesta_csv(resultado["errores_csv"], "clientes-con-errores.csv")
