from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Usuario

# Atributos para que el gestor de contraseñas del navegador reconozca el formulario,
# ofrezca guardar las credenciales y las rellene solo la próxima vez.
ATRIBUTOS_USUARIO = {
    "autocomplete": "username",
    "autocapitalize": "none",
    "autocorrect": "off",
    "spellcheck": "false",
}


class FormularioAcceso(forms.Form):
    usuario = forms.CharField(
        label=_("Usuario"),
        max_length=150,
        widget=forms.TextInput(attrs={**ATRIBUTOS_USUARIO, "autofocus": True}),
    )
    password = forms.CharField(
        label=_("Contraseña"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class FormularioPerfil(forms.Form):
    nombre = forms.CharField(label=_("Tu nombre"), max_length=120)


class FormularioRedes(forms.ModelForm):
    """Enlace a su panel de redes sociales (lo abre desde el menú en una pestaña nueva)."""

    class Meta:
        model = Usuario
        fields = ["redes_url", "redes_nombre"]
        widgets = {
            "redes_url": forms.URLInput(
                attrs={"placeholder": "https://business.facebook.com/", "inputmode": "url", "autocomplete": "url"}
            ),
            "redes_nombre": forms.TextInput(attrs={"placeholder": _("Redes sociales")}),
        }
