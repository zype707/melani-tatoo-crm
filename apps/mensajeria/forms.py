from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.clientes.models import Cliente
from apps.nucleo.formularios import EntradaFecha

from . import segmentos, variables
from .models import Campana, Categoria, FechaDestacada, PasoCuidado, Plantilla


class PlantillaForm(forms.ModelForm):
    class Meta:
        model = Plantilla
        fields = ["nombre", "categoria", "cuerpo", "cuerpo_en", "es_promocional", "predeterminada", "activa"]
        widgets = {
            "cuerpo": forms.Textarea(attrs={"rows": 7, "data-editor-plantilla": True}),
            "cuerpo_en": forms.Textarea(attrs={"rows": 7, "data-editor-plantilla": True}),
        }

    @staticmethod
    def _variables_validas(cuerpo: str) -> str:
        malas = variables.desconocidas(cuerpo)
        if malas:
            raise forms.ValidationError(
                _("Variables que no existen: %(lista)s. Usa las de la lista.")
                % {"lista": ", ".join("{" + v + "}" for v in malas)}
            )
        return cuerpo

    def clean_cuerpo(self):
        return self._variables_validas(self.cleaned_data["cuerpo"])

    def clean_cuerpo_en(self):
        return self._variables_validas(self.cleaned_data["cuerpo_en"])

    def clean(self):
        datos = super().clean()
        vacios = not (datos.get("cuerpo") or "").strip() and not (datos.get("cuerpo_en") or "").strip()
        if vacios and not self.has_error("cuerpo") and not self.has_error("cuerpo_en"):
            self.add_error("cuerpo", _("Escribe el texto al menos en un idioma."))
        if datos.get("categoria") in (Categoria.CUMPLEANOS, Categoria.FECHA_DESTACADA, Categoria.CAMPANA):
            datos["es_promocional"] = True  # siempre requieren consentimiento
        return datos

    def save(self, commit=True):
        plantilla = super().save(commit)
        if commit and plantilla.predeterminada:
            Plantilla.objects.filter(categoria=plantilla.categoria).exclude(pk=plantilla.pk).update(
                predeterminada=False
            )
        return plantilla


class PasoCuidadoForm(forms.ModelForm):
    class Meta:
        model = PasoCuidado
        fields = ["nombre", "dias_despues", "plantilla", "es_oferta_retoque", "activo"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plantilla"].queryset = Plantilla.objects.filter(
            categoria__in=[Categoria.CUIDADO, Categoria.RETOQUE], activa=True
        )


class FechaDestacadaForm(forms.ModelForm):
    segmento = forms.ChoiceField(label=_("Para"), choices=segmentos.OPCIONES)
    mes = forms.TypedChoiceField(
        label=_("Mes"),
        coerce=int,
        required=False,
        empty_value=None,
        choices=[("", "—")]
        + [
            (i, m)
            for i, m in enumerate(
                [
                    "enero",
                    "febrero",
                    "marzo",
                    "abril",
                    "mayo",
                    "junio",
                    "julio",
                    "agosto",
                    "septiembre",
                    "octubre",
                    "noviembre",
                    "diciembre",
                ],
                start=1,
            )
        ],
    )

    class Meta:
        model = FechaDestacada
        fields = [
            "nombre",
            "nombre_en",
            "regla",
            "mes",
            "dia",
            "semana",
            "dia_semana",
            "fecha",
            "plantilla",
            "dias_ventana",
            "segmento",
            "generar_campana",
            "activa",
        ]
        widgets = {"fecha": EntradaFecha()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plantilla"].queryset = Plantilla.objects.filter(es_promocional=True, activa=True)

    def clean(self):
        datos = super().clean()
        regla = datos.get("regla")
        faltan = {
            FechaDestacada.Regla.FIJA: ["mes", "dia"],
            FechaDestacada.Regla.NTH: ["mes", "semana", "dia_semana"],
            FechaDestacada.Regla.ULTIMO: ["mes", "dia_semana"],
            FechaDestacada.Regla.UNICA: ["fecha"],
        }.get(regla, [])
        for campo in faltan:
            if datos.get(campo) in (None, ""):
                self.add_error(campo, _("Necesario para esta regla."))
        if datos.get("generar_campana") and not datos.get("plantilla"):
            self.add_error("plantilla", _("Elige una plantilla o desmarca «Preparar mensajes»."))
        return datos


class CampanaForm(forms.ModelForm):
    segmento = forms.ChoiceField(label=_("Segmento"), choices=segmentos.OPCIONES)

    class Meta:
        model = Campana
        fields = ["nombre", "segmento", "plantilla", "fecha_inicio", "por_dia"]
        widgets = {"fecha_inicio": EntradaFecha()}
        help_texts = {"por_dia": _("Así no parece un envío masivo y puedes responder a cada persona.")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Promocionales (solo a quien las acepta) o «Completar datos» (no promocionales: a quien se pueda escribir)
        self.fields["plantilla"].queryset = Plantilla.objects.filter(activa=True).filter(
            Q(es_promocional=True) | Q(categoria=Categoria.DATOS)
        )
        self.fields["plantilla"].help_text = _(
            "Las plantillas de «Completar datos» no son promocionales: llegan también a quien no aceptó "
            "promociones (nunca a quien pidió «no contactar»)."
        )
        self.fields["por_dia"].widget.attrs.update(min=1, max=50)

    def clean(self):
        datos = super().clean()
        plantilla = datos.get("plantilla")
        if plantilla and plantilla.categoria == Categoria.DATOS and "{enlace_datos}" not in plantilla.cuerpo:
            self.add_error(
                "plantilla",
                _("Esta plantilla no lleva {enlace_datos}: sin el enlace, tus clientas no pueden completar su ficha."),
            )
        return datos

    def clean_por_dia(self):
        n = self.cleaned_data["por_dia"]
        if not 1 <= n <= 50:
            raise forms.ValidationError(_("Entre 1 y 50 al día."))
        return n


class MensajeLibreForm(forms.Form):
    cliente = forms.ModelChoiceField(queryset=Cliente.objects.activos(), widget=forms.HiddenInput)
    plantilla = forms.ModelChoiceField(
        label=_("Partir de una plantilla"),
        queryset=Plantilla.objects.filter(activa=True),
        required=False,
    )
    texto = forms.CharField(label=_("Mensaje"), widget=forms.Textarea(attrs={"rows": 6}), max_length=4000)
