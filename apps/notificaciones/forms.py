from django import forms
from django.utils.translation import gettext_lazy as _

from .models import PreferenciasNotificacion

G = PreferenciasNotificacion.Grupo


class PreferenciasForm(forms.ModelForm):
    activos = forms.MultipleChoiceField(
        label=_("Avísame al momento de…"),
        choices=G.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Se aplica a todos tus dispositivos. El centro de avisos los guarda todos igualmente."),
    )
    hora_resumen = forms.TypedChoiceField(
        label=_("Hora del resumen del día"),
        coerce=int,
        choices=[(h, f"{h:02d}:00") for h in range(7, 23)],
        help_text=_("Te llega con los mensajes de hoy, tus citas y las solicitudes nuevas (solo si hay algo)."),
    )

    class Meta:
        model = PreferenciasNotificacion
        fields = ["hora_resumen", "privadas"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        usuario = self.instance.usuario
        if not getattr(usuario, "es_propietaria", False):  # los avisos del sistema son para la propietaria
            self.fields["activos"].choices = [c for c in G.choices if c[0] != G.SISTEMA]
        self.fields["activos"].initial = [g for g, _x in self.fields["activos"].choices if self.instance.quiere(g)]
        self.order_fields(["activos", "hora_resumen", "privadas"])

    def save(self, commit=True):
        prefs = super().save(commit=False)
        visibles = {g for g, _x in self.fields["activos"].choices}
        activos = set(self.cleaned_data["activos"])
        otros = [g for g in (prefs.desactivados or []) if g not in visibles]
        prefs.desactivados = sorted(otros + [g for g in visibles if g not in activos])
        if commit:
            prefs.save()
        return prefs
