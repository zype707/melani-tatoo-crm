from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from . import textos, textos_en

NOMBRE_MARCA = "ink_mels"


class AjustesEstudio(models.Model):
    """Configuración única del estudio (siempre pk=1)."""

    # Marca y contacto
    nombre = models.CharField(_("Nombre del estudio"), max_length=120, default=NOMBRE_MARCA)
    nombre_artista = models.CharField(_("Nombre de la artista"), max_length=120, blank=True)
    eslogan = models.CharField(_("Frase corta"), max_length=160, blank=True)
    eslogan_en = models.CharField(_("Frase corta (inglés)"), max_length=160, blank=True)
    logo = models.ImageField(_("Logotipo"), upload_to="marca/", blank=True)
    telefono = models.CharField(_("Teléfono"), max_length=32, blank=True)
    email = models.EmailField(_("Email"), blank=True)
    direccion = models.CharField(_("Dirección"), max_length=255, blank=True)
    instagram = models.CharField(_("Instagram"), max_length=60, blank=True, help_text=_("Sin @"))
    web = models.URLField(_("Web"), blank=True)

    # Regional (moneda y zona horaria se configuran por variable de entorno)
    edad_minima = models.PositiveSmallIntegerField(_("Edad mínima"), default=18)

    # Textos legales y de cuidados
    # Los textos que leen las clientas van en español (campo base) y en inglés (campo *_en): cada una ve
    # el de su idioma. Si el inglés se deja vacío, se muestra el español (ver apps/nucleo/idioma.py).
    texto_consentimiento = models.TextField(
        _("Texto del consentimiento informado"), default=textos.TEXTO_CONSENTIMIENTO
    )
    texto_consentimiento_en = models.TextField(
        _("Texto del consentimiento informado (inglés)"), blank=True, default=textos_en.TEXTO_CONSENTIMIENTO
    )
    version_consentimiento = models.PositiveIntegerField(default=1, editable=False)
    texto_privacidad = models.TextField(_("Aviso de privacidad"), default=textos.TEXTO_PRIVACIDAD)
    texto_privacidad_en = models.TextField(
        _("Aviso de privacidad (inglés)"), blank=True, default=textos_en.TEXTO_PRIVACIDAD
    )
    politica_senas = models.TextField(_("Política de señas y cancelación"), default=textos.POLITICA_SENAS)
    politica_senas_en = models.TextField(
        _("Política de señas y cancelación (inglés)"), blank=True, default=textos_en.POLITICA_SENAS
    )
    texto_cuidados = models.TextField(_("Cuidados generales"), default=textos.TEXTO_CUIDADOS)
    texto_cuidados_en = models.TextField(_("Cuidados generales (inglés)"), blank=True, default=textos_en.TEXTO_CUIDADOS)
    retencion_consentimientos_anios = models.PositiveSmallIntegerField(
        _("Años de conservación de consentimientos"),
        default=2,
        help_text=_("Florida exige conservar los registros de clientes 2 años (FAC 64E-28.007)."),
    )

    # Reservas y flash públicos
    reservas_activas = models.BooleanField(_("Aceptar solicitudes de reserva"), default=True)
    reserva_bienvenida = models.TextField(_("Texto de bienvenida"), default=textos.RESERVA_BIENVENIDA)
    reserva_bienvenida_en = models.TextField(
        _("Texto de bienvenida (inglés)"), blank=True, default=textos_en.RESERVA_BIENVENIDA
    )
    flash_publico = models.BooleanField(_("Publicar catálogo de flash"), default=False)

    # Retención
    meses_inactividad = models.PositiveSmallIntegerField(_("Meses sin volver para considerar inactivo"), default=6)
    reactivaciones_por_dia = models.PositiveSmallIntegerField(_("Reactivaciones por día"), default=3)
    datos_por_dia = models.PositiveSmallIntegerField(
        _("Peticiones de datos por día"),
        default=3,
        help_text=_(
            "Cada mañana, «Mensajes de hoy» te sugiere escribir a estas clientas con la ficha incompleta "
            "(sin nombre o sin cumpleaños) para que la completen con su enlace. 0 = ninguna."
        ),
    )
    campana_por_dia = models.PositiveSmallIntegerField(_("Mensajes de campaña por día"), default=10)
    umbral_vip = models.DecimalField(_("Gasto acumulado para VIP"), max_digits=10, decimal_places=2, default=1500)
    recordatorio_dias_antes = models.PositiveSmallIntegerField(_("Recordar cita con (días)"), default=1)

    # IA
    ia_activa = models.BooleanField(_("Usar asistente de IA"), default=True)
    ia_tono = models.TextField(_("Tono de voz"), default=textos.IA_TONO, blank=True)
    ia_ejemplos = models.TextField(
        _("Ejemplos de mensajes tuyos"),
        blank=True,
        help_text=_("Pega 3-5 mensajes reales tuyos (sin datos de clientes) para imitar tu estilo."),
    )
    ia_limite_mensual = models.PositiveIntegerField(
        _("Límite mensual de consultas"), null=True, blank=True, help_text=_("Vacío = valor del servidor.")
    )

    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("ajustes del estudio")
        verbose_name_plural = _("ajustes del estudio")

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def obtener(cls) -> "AjustesEstudio":
        obj, creado = cls.objects.get_or_create(pk=1)
        if creado and settings.LANGUAGE_CODE.startswith("en"):
            # Los textos para clientas ya traen las dos versiones; solo el tono de la IA (para ti) va en inglés.
            obj.ia_tono = textos_en.IA_TONO
            obj.save(update_fields=["ia_tono"])
        return obj

    def texto(self, campo: str, idioma: str | None = None) -> str:
        """Un texto para clientas en su idioma: ``ajustes.texto("politica_senas", "en")``."""
        from .idioma import texto

        return texto(self, campo, idioma)

    @property
    def limite_ia(self) -> int:
        return self.ia_limite_mensual or settings.IA_LIMITE_MENSUAL

    @property
    def firma(self) -> str:
        return self.nombre_artista or self.nombre


class RegistroAuditoria(models.Model):
    class Accion(models.TextChoices):
        LOGIN_OK = "login_ok", _("Inicio de sesión")
        LOGIN_FALLO = "login_fallo", _("Intento fallido")
        LOGIN_BLOQUEADO = "login_bloqueado", _("Acceso bloqueado")
        LOGOUT = "logout", _("Cierre de sesión")
        PASSWORD_CAMBIADA = "password_cambiada", _("Contraseña cambiada")
        EXPORTACION = "exportacion", _("Exportación de datos")
        IMPORTACION = "importacion", _("Importación de datos")
        BORRADO = "borrado", _("Borrado")
        ANONIMIZACION = "anonimizacion", _("Anonimización")
        ACCESO_DOCUMENTO = "acceso_documento", _("Acceso a documento sensible")
        AJUSTES = "ajustes", _("Cambio de ajustes")
        CONSENTIMIENTO = "consentimiento", _("Consentimiento")
        TAREA = "tarea", _("Tarea programada")
        IA = "ia", _("Consulta de IA")

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    accion = models.CharField(max_length=32, choices=Accion.choices)
    descripcion = models.CharField(max_length=255, blank=True)
    objeto_tipo = models.CharField(max_length=60, blank=True)
    objeto_id = models.CharField(max_length=40, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=200, blank=True)
    datos = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-creado_en"]
        indexes = [models.Index(fields=["accion", "-creado_en"])]
        verbose_name = _("registro de auditoría")

    def __str__(self):
        return f"{self.get_accion_display()} · {self.creado_en:%Y-%m-%d %H:%M}"


class EnlacePublico(models.Model):
    """Token de acceso a una página personal (cita, datos): solo se guarda su SHA-256.

    RESERVA y CATALOGO se conservan como propósitos porque las estadísticas de visitas los usan, pero
    esas páginas ya no tienen token: su dirección es fija (apps/nucleo/enlaces.py). `token_visible` solo
    lo tienen los enlaces antiguos de reserva y catálogo, que hoy redirigen a la dirección fija.
    """

    class Proposito(models.TextChoices):
        RESERVA = "reserva", _("Solicitud de reserva")
        CATALOGO = "catalogo", _("Catálogo de flash")
        CITA = "cita", _("Gestión de cita")
        DATOS = "datos", _("Completar datos")

    proposito = models.CharField(max_length=16, choices=Proposito.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    token_visible = models.CharField(max_length=64, blank=True)
    objeto_id = models.PositiveBigIntegerField(null=True, blank=True)
    caduca_en = models.DateTimeField()
    revocado_en = models.DateTimeField(null=True, blank=True)
    usos = models.PositiveIntegerField(default=0)
    ultimo_uso_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["proposito", "objeto_id"]),
            models.Index(fields=["caduca_en"]),
        ]

    def __str__(self):
        return f"{self.get_proposito_display()} (caduca {self.caduca_en:%Y-%m-%d})"

    @property
    def vigente(self) -> bool:
        return self.revocado_en is None and self.caduca_en > timezone.now()


class VisitaEnlace(models.Model):
    """Entradas de un visitante a un enlace público del estudio en un día (estadísticas).

    Una fila por enlace, día y visitante: `entradas` cuenta las veces que abrió el enlace ese día.
    `visitante` es una huella irreversible (ver apps/nucleo/visitas.py): no se guarda ni la IP ni la cookie.
    """

    proposito = models.CharField(max_length=16, choices=EnlacePublico.Proposito.choices)
    dia = models.DateField()
    visitante = models.CharField(max_length=64)
    entradas = models.PositiveIntegerField(default=1)
    ultima_en = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["proposito", "dia", "visitante"], name="visita_unica_por_dia"),
        ]
        indexes = [models.Index(fields=["proposito", "dia"])]
        verbose_name = _("visita a enlace público")
        verbose_name_plural = _("visitas a enlaces públicos")

    def __str__(self):
        return f"{self.proposito} · {self.dia} · {self.entradas}"


class EjecucionProgramada(models.Model):
    """Una ejecución de una tarea del planificador interno (apps/nucleo/planificador.py).

    `clave` es el periodo («2026-12-09» o «2026-12-09T14»). La restricción única hace de cerrojo:
    aunque haya varios workers de Gunicorn, solo uno consigue crear la fila y ejecuta la tarea.
    """

    tarea = models.CharField(max_length=40)
    clave = models.CharField(max_length=20)
    inicio = models.DateTimeField(default=timezone.now)
    fin = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(null=True)
    intentos = models.PositiveSmallIntegerField(default=1)
    salida = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tarea", "clave"], name="ejecucion_unica_por_periodo")]
        indexes = [models.Index(fields=["inicio"])]
        verbose_name = _("ejecución programada")
        verbose_name_plural = _("ejecuciones programadas")

    def __str__(self):
        return f"{self.tarea} · {self.clave} · {self.ok}"
