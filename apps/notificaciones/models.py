"""Avisos al momento: centro de notificaciones (campanita) y notificaciones push del navegador."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Notificacion(models.Model):
    """Un evento que merece un aviso. Los textos se generan al mostrarlo (ver textos.py), en el idioma
    de quien lo lee, a partir de `tipo` y `datos`."""

    class Tipo(models.TextChoices):
        RESUMEN = "resumen", _("Resumen del día")
        SOLICITUD = "solicitud", _("Solicitud nueva")
        CITA_CONFIRMADA = "cita_confirmada", _("Cita confirmada")
        CITA_CANCELADA = "cita_cancelada", _("Cita cancelada")
        CITA_CAMBIO = "cita_cambio", _("Piden cambiar una cita")
        DATOS = "datos", _("Datos completados")
        SISTEMA = "sistema", _("Aviso del sistema")
        PRUEBA = "prueba", _("Prueba")

    tipo = models.CharField(_("Tipo"), max_length=20, choices=Tipo.choices)
    datos = models.JSONField(default=dict, blank=True)
    url = models.CharField(_("Enlace"), max_length=300, blank=True)
    clave = models.CharField(max_length=120, unique=True, null=True, blank=True)  # evita duplicados
    solo_propietaria = models.BooleanField(default=False)
    creado_en = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]
        verbose_name = _("Notificación")
        verbose_name_plural = _("Notificaciones")

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.creado_en:%Y-%m-%d %H:%M}"


class SuscripcionPush(models.Model):
    """Un navegador o móvil que recibe notificaciones push (Web Push estándar, cifrado de extremo a extremo)."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="suscripciones_push")
    endpoint = models.CharField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    clave_vapid = models.CharField(max_length=120, blank=True)  # con qué clave del servidor se suscribió
    dispositivo = models.CharField(_("Dispositivo"), max_length=120, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    usado_en = models.DateTimeField(null=True, blank=True)
    fallos = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name = _("Dispositivo con avisos")
        verbose_name_plural = _("Dispositivos con avisos")

    def __str__(self):
        return self.dispositivo or self.endpoint[:60]


class PreferenciasNotificacion(models.Model):
    """Qué avisos push quiere cada usuaria y a qué hora el resumen del día. El centro de avisos los muestra todos."""

    class Grupo(models.TextChoices):
        RESUMEN = "resumen", _("Resumen del día (mensajes de hoy, citas y solicitudes)")
        SOLICITUD = "solicitud", _("Solicitudes de reserva nuevas")
        CITAS = "citas", _("Citas confirmadas, canceladas o que piden cambio")
        DATOS = "datos", _("Clientas que completan sus datos")
        SISTEMA = "sistema", _("Avisos del sistema (copias de seguridad, límites de IA…)")

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferencias_notificacion"
    )
    desactivados = models.JSONField(default=list, blank=True)  # grupos sin push
    hora_resumen = models.PositiveSmallIntegerField(_("Hora del resumen del día"), default=9)
    privadas = models.BooleanField(
        _("Ocultar nombres en la pantalla de bloqueo"),
        default=False,
        help_text=_("Las notificaciones dirán «Tienes una solicitud nueva» en vez del nombre de la clienta."),
    )
    idioma = models.CharField(max_length=10, blank=True)  # de los textos push (el de la interfaz al activarlos)
    vistas_en = models.DateTimeField(null=True, blank=True)  # hasta cuándo ha visto el centro de avisos
    resumen_enviado_el = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = _("Preferencias de avisos")
        verbose_name_plural = _("Preferencias de avisos")

    def __str__(self):
        return str(self.usuario)

    @classmethod
    def de(cls, usuario) -> "PreferenciasNotificacion":
        prefs, _x = cls.objects.get_or_create(usuario=usuario)
        return prefs

    def quiere(self, grupo: str) -> bool:
        return grupo not in (self.desactivados or [])
