from django import forms
from django.utils.translation import gettext_lazy as _

from .imagenes import procesar_logo
from .models import AjustesEstudio

SECCIONES = {
    "marca": (
        _("Marca y contacto"),
        ["nombre", "nombre_artista", "eslogan", "eslogan_en", "telefono", "email", "direccion", "instagram", "web"],
    ),
    "reservas": (
        _("Reservas y textos"),
        [
            "reservas_activas",
            "edad_minima",
            "reserva_bienvenida",
            "reserva_bienvenida_en",
            "politica_senas",
            "politica_senas_en",
            "texto_cuidados",
            "texto_cuidados_en",
            "texto_privacidad",
            "texto_privacidad_en",
        ],
    ),
    "legal": (
        _("Consentimiento"),
        ["texto_consentimiento", "texto_consentimiento_en", "retencion_consentimientos_anios"],
    ),
    "retencion": (
        _("Fidelización"),
        [
            "recordatorio_dias_antes",
            "meses_inactividad",
            "reactivaciones_por_dia",
            "datos_por_dia",
            "campana_por_dia",
            "umbral_vip",
        ],
    ),
    "ia": (_("Asistente IA"), ["ia_activa", "ia_tono", "ia_ejemplos", "ia_limite_mensual"]),
}


def formulario_ajustes(seccion: str):
    campos = SECCIONES[seccion][1]

    class AjustesForm(forms.ModelForm):
        class Meta:
            model = AjustesEstudio
            fields = campos
            widgets = {
                "reserva_bienvenida": forms.Textarea(attrs={"rows": 3}),
                "reserva_bienvenida_en": forms.Textarea(attrs={"rows": 3, "lang": "en"}),
                "politica_senas": forms.Textarea(attrs={"rows": 3}),
                "politica_senas_en": forms.Textarea(attrs={"rows": 3, "lang": "en"}),
                "texto_cuidados": forms.Textarea(attrs={"rows": 4}),
                "texto_cuidados_en": forms.Textarea(attrs={"rows": 4, "lang": "en"}),
                "texto_privacidad": forms.Textarea(attrs={"rows": 4}),
                "texto_privacidad_en": forms.Textarea(attrs={"rows": 4, "lang": "en"}),
                "texto_consentimiento": forms.Textarea(attrs={"rows": 16}),
                "texto_consentimiento_en": forms.Textarea(attrs={"rows": 16, "lang": "en"}),
                "eslogan_en": forms.TextInput(attrs={"lang": "en"}),
                "ia_tono": forms.Textarea(attrs={"rows": 3}),
                "ia_ejemplos": forms.Textarea(attrs={"rows": 8}),
            }

        def clean_datos_por_dia(self):
            n = self.cleaned_data["datos_por_dia"]
            if n > 30:
                raise forms.ValidationError(_("Como mucho 30 al día: así puedes atender cada respuesta."))
            return n

        def clean_edad_minima(self):
            edad = self.cleaned_data["edad_minima"]
            if edad < 16:
                raise forms.ValidationError(_("En Florida no se puede tatuar a menores de 16 años en ningún caso."))
            return edad

        def save(self, commit=True):
            ajustes = super().save(commit=False)
            if {"texto_consentimiento", "texto_consentimiento_en"} & set(self.changed_data):
                ajustes.version_consentimiento += 1
            if commit:
                ajustes.save()
            return ajustes

    return AjustesForm


class LogoForm(forms.Form):
    logo = forms.FileField(
        label=_("Logotipo"),
        required=False,
        help_text=_("PNG cuadrado, idealmente con fondo transparente."),
        widget=forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
    )
    quitar = forms.BooleanField(label=_("Quitar el logotipo"), required=False)

    def clean_logo(self):
        archivo = self.cleaned_data.get("logo")
        return procesar_logo(archivo) if archivo else None


class ConfirmarPasswordForm(forms.Form):
    """Las acciones que sacan todos los datos del servidor piden repetir la contraseña."""

    password = forms.CharField(
        label=_("Tu contraseña"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
