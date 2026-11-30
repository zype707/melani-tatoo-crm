from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from apps.nucleo import idioma as idiomas
from apps.nucleo.formularios import CampoImagenes, EntradaFecha, procesar_lista_imagenes

from .models import Cliente, DatosSalud, Etiqueta, FotoTatuaje, NotaCliente, OrigenConsentimiento, Tatuaje
from .servicios import normalizar_telefono

# El alta «por su enlace de datos» solo la registra la propia página pública, no se elige a mano.
ORIGENES_ALTA = [
    (k, v)
    for k, v in OrigenConsentimiento.choices
    if k not in (OrigenConsentimiento.PETICION_BAJA, OrigenConsentimiento.DATOS)
]


class ClienteForm(forms.ModelForm):
    nuevas_etiquetas = forms.CharField(
        label=_("Nuevas etiquetas"), required=False, help_text=_("Separadas por comas. Ej.: VIP, proyecto grande")
    )
    marketing = forms.BooleanField(label=_("Acepta recibir felicitaciones y promociones"), required=False)
    marketing_origen = forms.ChoiceField(
        label=_("¿Cómo lo aceptó?"), choices=[("", "—"), *ORIGENES_ALTA], required=False
    )

    class Meta:
        model = Cliente
        fields = [
            "nombre",
            "apellidos",
            "telefono",
            "email",
            "instagram",
            "fecha_nacimiento",
            "canal_preferido",
            "idioma",
            "origen",
            "etiquetas",
            "contacto_bloqueado",
            "notas",
        ]
        widgets = {
            "fecha_nacimiento": EntradaFecha(),
            "telefono": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "instagram": forms.TextInput(attrs={"placeholder": "usuario"}),
            "canal_preferido": forms.RadioSelect,
            "idioma": forms.RadioSelect,
            "etiquetas": forms.CheckboxSelectMultiple,
            "notas": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["etiquetas"].queryset = Etiqueta.objects.all()
        self.fields["etiquetas"].required = False
        # Si no llega (formulario antiguo), se conserva el que tenía o, en fichas nuevas, inglés.
        self.fields["idioma"].required = False
        self.fields["idioma"].siempre_elegido = True
        if self.instance.pk:
            self.fields["marketing"].initial = self.instance.marketing_consentimiento
            self.fields["marketing_origen"].initial = self.instance.marketing_origen

    def clean_idioma(self):
        elegido = idiomas.normalizar(self.cleaned_data.get("idioma"))
        if elegido:
            return elegido
        return idiomas.de_cliente(self.instance) if self.instance.pk else idiomas.IDIOMA_CLIENTES

    def clean_telefono(self):
        return normalizar_telefono(self.cleaned_data.get("telefono", ""))

    def clean_instagram(self):
        return (self.cleaned_data.get("instagram") or "").strip().lstrip("@")

    def clean(self):
        datos = super().clean()
        cambia_a_si = datos.get("marketing") and not (self.instance.pk and self.instance.marketing_consentimiento)
        if cambia_a_si and not datos.get("marketing_origen"):
            self.add_error("marketing_origen", _("Indica cómo dio su consentimiento (queda registrado)."))
        sin_contacto = not datos.get("telefono") and not datos.get("email") and not datos.get("instagram")
        sin_nombre = not (datos.get("nombre") or "").strip() and not (datos.get("apellidos") or "").strip()
        if sin_contacto and sin_nombre and not self.has_error("telefono"):
            # Las fichas antiguas pueden tener solo el nombre o solo el teléfono, pero no nada.
            self.add_error("nombre", _("Escribe al menos el nombre o un dato de contacto."))
        return datos

    def save(self, usuario=None):
        estaba = bool(self.instance.pk and self.instance.marketing_consentimiento)
        cambia_idioma = bool(self.instance.pk) and "idioma" in self.changed_data
        cliente = super().save()
        if cambia_idioma:
            from apps.mensajeria.servicios import reidiomar_pendientes

            reidiomar_pendientes(cliente)
        for nombre in [n.strip() for n in self.cleaned_data.get("nuevas_etiquetas", "").split(",") if n.strip()]:
            etiqueta = Etiqueta.objects.filter(nombre__iexact=nombre[:40]).first() or Etiqueta.objects.create(
                nombre=nombre[:40]
            )
            cliente.etiquetas.add(etiqueta)
        quiere = self.cleaned_data.get("marketing")
        if quiere and not estaba:
            cliente.dar_consentimiento(self.cleaned_data["marketing_origen"], usuario)
        elif estaba and not quiere:
            cliente.retirar_consentimiento(OrigenConsentimiento.PETICION_BAJA, usuario, _("Desde la ficha"))
        return cliente


class ClienteRapidoForm(forms.Form):
    """Alta mínima desde el formulario de cita."""

    nombre = forms.CharField(label=_("Nombre"), max_length=80)
    telefono = forms.CharField(label=_("Teléfono"), max_length=30, widget=forms.TextInput(attrs={"type": "tel"}))

    def clean_telefono(self):
        return normalizar_telefono(self.cleaned_data["telefono"])


class DatosSaludForm(forms.ModelForm):
    class Meta:
        model = DatosSalud
        fields = [
            "alergias",
            "medicacion",
            "anticoagulantes",
            "diabetes",
            "epilepsia",
            "problemas_cardiacos",
            "embarazo_lactancia",
            "condiciones_piel",
            "otras",
        ]
        widgets = {
            "alergias": forms.Textarea(attrs={"rows": 2}),
            "medicacion": forms.Textarea(attrs={"rows": 2}),
            "condiciones_piel": forms.Textarea(attrs={"rows": 2}),
            "otras": forms.Textarea(attrs={"rows": 3}),
        }


class MarketingForm(forms.Form):
    accion = forms.ChoiceField(choices=[("alta", "alta"), ("baja", "baja")])
    origen = forms.ChoiceField(choices=OrigenConsentimiento.choices)
    notas = forms.CharField(max_length=200, required=False)


class NotaForm(forms.ModelForm):
    class Meta:
        model = NotaCliente
        fields = ["texto", "origen"]
        widgets = {
            "texto": forms.Textarea(attrs={"rows": 3, "placeholder": _("Escribe o dicta una nota…")}),
            "origen": forms.HiddenInput,
        }


class TatuajeForm(forms.ModelForm):
    class Meta:
        model = Tatuaje
        fields = [
            "titulo",
            "zona",
            "estilo",
            "tamano",
            "medidas",
            "estado",
            "fecha_inicio",
            "fecha_fin",
            "sesiones_previstas",
            "precio_total",
            "retoque_hecho",
            "notas",
        ]
        widgets = {
            "fecha_inicio": EntradaFecha(),
            "fecha_fin": EntradaFecha(),
            "notas": forms.Textarea(attrs={"rows": 3}),
            "precio_total": forms.NumberInput(attrs={"step": "1", "min": "0", "inputmode": "decimal"}),
        }

    def clean(self):
        datos = super().clean()
        if datos.get("estado") == Tatuaje.Estado.TERMINADO and not datos.get("fecha_fin"):
            datos["fecha_fin"] = datos.get("fecha_inicio")
        if datos.get("fecha_inicio") and datos.get("fecha_fin") and datos["fecha_fin"] < datos["fecha_inicio"]:
            self.add_error("fecha_fin", _("No puede ser anterior a la primera sesión."))
        return datos


class FotosForm(forms.Form):
    imagenes = CampoImagenes(label=_("Fotos"), help_text=_("JPG, PNG o WebP. Se eliminan los datos de ubicación."))
    tipo = forms.ChoiceField(label=_("Tipo"), choices=FotoTatuaje.Tipo.choices, initial=FotoTatuaje.Tipo.RESULTADO)
    nota = forms.CharField(label=_("Nota"), max_length=160, required=False)

    def clean_imagenes(self):
        return procesar_lista_imagenes(self.cleaned_data["imagenes"], settings.SUBIDAS_MAX_IMAGENES * 2)


class EtiquetaForm(forms.ModelForm):
    class Meta:
        model = Etiqueta
        fields = ["nombre"]


class ConsentimientoForm(forms.Form):
    """Lo rellena el cliente en la tablet o el móvil del estudio."""

    nombre_firmante = forms.CharField(label=_("Nombre y apellidos"), max_length=200)
    fecha_nacimiento = forms.DateField(label=_("Fecha de nacimiento"), widget=EntradaFecha())
    alergias = forms.CharField(
        label=_("¿Alergias? (látex, pigmentos, medicamentos…)"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    medicacion = forms.CharField(
        label=_("¿Tomas alguna medicación?"), required=False, widget=forms.Textarea(attrs={"rows": 2})
    )
    anticoagulantes = forms.BooleanField(
        label=_("Tomo anticoagulantes o tengo problemas de coagulación"), required=False
    )
    diabetes = forms.BooleanField(label=_("Tengo diabetes"), required=False)
    epilepsia = forms.BooleanField(label=_("Tengo epilepsia"), required=False)
    problemas_cardiacos = forms.BooleanField(label=_("Tengo problemas cardíacos"), required=False)
    embarazo_lactancia = forms.BooleanField(label=_("Estoy embarazada o en lactancia"), required=False)
    condiciones_piel = forms.CharField(
        label=_("¿Alguna condición de la piel? (psoriasis, queloides…)"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    otras = forms.CharField(
        label=_("¿Algo más que deba saber?"), required=False, widget=forms.Textarea(attrs={"rows": 2})
    )
    acepto = forms.BooleanField(label=_("He leído el texto y doy mi consentimiento"))
    veraz = forms.BooleanField(label=_("Declaro que la información de salud es verdadera y completa"))
    autoriza_fotos = forms.BooleanField(
        label=_("Autorizo fotos de mi tatuaje para el portfolio del estudio"), required=False
    )
    acepta_marketing = forms.BooleanField(
        label=_("Quiero recibir felicitaciones y novedades por mensaje"), required=False
    )
    firma = forms.CharField(widget=forms.HiddenInput, error_messages={"required": _("Falta tu firma.")})

    CAMPOS_SALUD = [
        "alergias",
        "medicacion",
        "anticoagulantes",
        "diabetes",
        "epilepsia",
        "problemas_cardiacos",
        "embarazo_lactancia",
        "condiciones_piel",
        "otras",
    ]

    def __init__(self, *args, edad_minima: int = 18, **kwargs):
        super().__init__(*args, **kwargs)
        self.edad_minima = edad_minima

    def clean_fecha_nacimiento(self):
        from django.utils import timezone

        n = self.cleaned_data["fecha_nacimiento"]
        hoy = timezone.localdate()
        edad = hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))
        if edad < self.edad_minima:
            raise forms.ValidationError(
                _("Hace falta tener al menos %(edad_minima)s años.") % {"edad_minima": self.edad_minima}
            )
        return n

    def clean_firma(self):
        from .consentimiento import decodificar_firma

        decodificar_firma(self.cleaned_data["firma"])  # valida (vacía, tamaño, formato)
        return self.cleaned_data["firma"]

    def salud(self) -> dict:
        return {c: self.cleaned_data.get(c) for c in self.CAMPOS_SALUD}


# --- Importación por CSV ------------------------------------------------------------------------


class ImportarClientesForm(forms.Form):
    archivo = forms.FileField(
        label=_("Archivo CSV"),
        help_text=_("Máx. 2 MB y 5.000 clientes. En Excel: «Guardar como» → «CSV UTF-8»."),
        widget=forms.FileInput(attrs={"accept": ".csv,.txt,text/csv,text/plain"}),
    )
    formato_fecha = forms.ChoiceField(
        label=_("¿Cómo están escritas las fechas?"),
        choices=[("mdy", _("Mes/día/año · 12/31/1990")), ("dmy", _("Día/mes/año · 31/12/1990"))],
        widget=forms.RadioSelect,
        help_text=_("Las fechas tipo 1990-12-31 se entienden siempre."),
    )
    si_existe = forms.ChoiceField(
        label=_("Si alguien ya está en el CRM (mismo teléfono o email)"),
        choices=[
            ("omitir", _("Dejar su ficha como está")),
            ("completar", _("Completar solo los datos que le falten")),
        ],
        widget=forms.RadioSelect,
        initial="omitir",
    )
    etiqueta_lote = forms.CharField(
        label=_("Etiqueta para este lote"),
        max_length=40,
        required=False,
        help_text=_("Se añade a todas las fichas importadas para encontrarlas después. Ej.: importadas"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formato_fecha"].initial = "mdy" if settings.REGION_TELEFONO == "US" else "dmy"
        self.texto = ""

    def clean_archivo(self):
        from .importacion import LIMITE_BYTES, ArchivoInvalido, leer

        archivo = self.cleaned_data["archivo"]
        if archivo.size > LIMITE_BYTES:
            raise forms.ValidationError(
                _("El archivo pesa más de %(mb)s MB. Divídelo en varios archivos más pequeños.")
                % {"mb": LIMITE_BYTES // (1024 * 1024)}
            )
        try:
            self.texto = leer(archivo.read())
        except ArchivoInvalido as exc:
            raise forms.ValidationError(str(exc)) from exc
        return archivo


class ConfirmarImportacionForm(forms.Form):
    origen_consentimiento = forms.ChoiceField(
        label=_("¿Cómo aceptaron las promociones quienes tienen «sí»?"),
        choices=[("", _("No lo sé: importarlas sin consentimiento")), *ORIGENES_ALTA],
        required=False,
        help_text=_("Queda registrado en su historial. Sin consentimiento solo recibirán mensajes de servicio."),
    )


class DatosPublicosForm(forms.Form):
    """Lo que la clienta puede rellenar desde su enlace: solo los datos que su ficha tiene vacíos."""

    nombre = forms.CharField(label=_("Tu nombre"), max_length=80)
    apellidos = forms.CharField(label=_("Apellidos"), max_length=120, required=False)
    telefono = forms.CharField(
        label=_("Teléfono"), max_length=30, required=False, widget=forms.TextInput(attrs={"type": "tel"})
    )
    email = forms.EmailField(label=_("Email"), required=False)
    instagram = forms.CharField(label=_("Instagram"), max_length=60, required=False, help_text=_("Sin la @."))
    fecha_nacimiento = forms.DateField(
        label=_("Fecha de nacimiento"),
        required=False,
        widget=EntradaFecha(),
        help_text=_("Para felicitarte en tu cumpleaños."),
    )
    canal_preferido = forms.ChoiceField(
        label=_("¿Por dónde prefieres que te escribamos?"),
        choices=Cliente.Canal.choices,
        widget=forms.RadioSelect,
    )
    idioma = forms.ChoiceField(
        label=_("¿En qué idioma prefieres que te escribamos?"),
        choices=idiomas.OPCIONES,
        widget=forms.RadioSelect,
        required=False,  # sin respuesta, se queda el que tenía
    )
    acepta_promociones = forms.BooleanField(
        label=_("Quiero recibir felicitaciones, novedades y huecos libres"),
        required=False,
        help_text=_("Puedes darte de baja cuando quieras."),
    )
    baja_promociones = forms.BooleanField(label=_("Ya no quiero recibir novedades ni promociones"), required=False)

    CAMPOS_FICHA = ("nombre", "apellidos", "telefono", "email", "instagram", "fecha_nacimiento")

    def __init__(self, *args, cliente: Cliente, idioma: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.cliente = cliente
        # Por defecto, el idioma en el que está leyendo la página (el suyo, o el que eligió con ES/EN).
        self.fields["idioma"].initial = idiomas.normalizar(idioma) or idiomas.de_cliente(cliente)
        self.fields["idioma"].siempre_elegido = True  # siempre hay uno marcado: sin «(opcional)»
        for campo in self.CAMPOS_FICHA:  # lo que ya está guardado ni se enseña ni se puede cambiar
            if getattr(cliente, campo):
                del self.fields[campo]
        if "nombre" in self.fields and cliente.apellidos:
            self.fields["nombre"].label = _("Tu nombre de pila")
        self.fields["canal_preferido"].initial = cliente.canal_preferido
        if cliente.marketing_consentimiento:
            del self.fields["acepta_promociones"]
        else:
            del self.fields["baja_promociones"]
            if cliente.contacto_bloqueado:
                del self.fields["acepta_promociones"]

    @property
    def ya_guardados(self) -> list[str]:
        """Datos que ya tenemos (se muestran sin su valor, para que sepa que no hace falta repetirlos)."""
        from .datos import ETIQUETAS

        return [str(ETIQUETAS[c]) for c in self.CAMPOS_FICHA if c not in self.fields and c in ETIQUETAS]

    def clean_nombre(self):
        return " ".join(self.cleaned_data["nombre"].split())

    def clean_apellidos(self):
        return " ".join(self.cleaned_data.get("apellidos", "").split())

    def clean_telefono(self):
        return normalizar_telefono(self.cleaned_data.get("telefono", ""))

    def clean_instagram(self):
        from .importacion import _instagram

        return _instagram(self.cleaned_data.get("instagram", ""))

    def clean_fecha_nacimiento(self):
        from django.utils import timezone

        n = self.cleaned_data.get("fecha_nacimiento")
        if n:
            hoy = timezone.localdate()
            edad = hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))
            if n > hoy or edad > 110:
                raise forms.ValidationError(_("Revisa la fecha de nacimiento."))
        return n
