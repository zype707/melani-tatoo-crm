"""Estadísticas de los enlaces públicos del estudio: reserva y catálogo de flash.

Cuenta dos cosas por enlace:
- **entradas**: cada vez que alguien abre la página (recargar también cuenta);
- **personas únicas**: navegadores distintos, aunque entren muchas veces.

Cómo se reconoce a un visitante sin guardar datos personales: la primera vez se le asigna un identificador
opaco (derivado de IP + navegador con la clave secreta, así que no se puede revertir) que se guarda en una
cookie propia de un año. Las visitas siguientes usan la cookie; si el navegador no guarda cookies, el mismo
cálculo vuelve a dar el mismo identificador mientras no cambie de red. En la base de datos solo queda una
segunda huella de ese identificador: ni la IP ni la cookie.

No cuentan las visitas de la propia artista con la sesión iniciada (el botón «Ver») ni los robots, como las
vistas previas que generan Instagram o WhatsApp al pegar el enlace. Las cifras son aproximadas: alguien que
abre el enlace en el móvil y en el ordenador cuenta como dos personas.
"""

import functools
import hashlib
import hmac
import logging
import re
from datetime import date, timedelta

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncMonth, TruncWeek
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import EnlacePublico, VisitaEnlace
from .red import ip_cliente, user_agent

logger = logging.getLogger(__name__)

Proposito = EnlacePublico.Proposito
PROPOSITOS = (Proposito.RESERVA, Proposito.CATALOGO)

COOKIE = "ink_visitante"
COOKIE_SEGUNDOS = 365 * 24 * 3600
_FORMATO_COOKIE = re.compile(r"^[a-f0-9]{32}$")
_ROBOTS = re.compile(
    r"bot|crawl|spider|slurp|facebookexternalhit|facebookcatalog|meta-externalagent|whatsapp|telegram|"
    r"skypeuripreview|discord|slack|embedly|preview|headless|lighthouse|pingdom|uptime|monitor|"
    r"python|curl|wget|httpclient|okhttp|go-http|java/|axios|node-fetch|scrapy",
    re.IGNORECASE,
)

PERIODOS = {
    "7": (7, _("7 días")),
    "30": (30, _("30 días")),
    "90": (90, _("90 días")),
    "todo": (None, _("Desde el principio")),
}
PERIODO_DEFECTO = "30"


def es_robot(agente: str) -> bool:
    return not agente or bool(_ROBOTS.search(agente))


def _firmar(texto: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), texto.encode(), hashlib.sha256).hexdigest()


def identificador(request) -> str:
    """El de la cookie si es válido; si no, uno nuevo derivado de IP + navegador (estable entre visitas)."""
    actual = request.COOKIES.get(COOKIE, "")
    if _FORMATO_COOKIE.match(actual):
        return actual
    return _firmar(f"visitante:{ip_cliente(request) or ''}|{user_agent(request)}")[:32]


def huella(ident: str) -> str:
    return _firmar(f"huella:{ident}")[:40]


def registrar(request, proposito: str) -> str | None:
    """Apunta una entrada. Devuelve el identificador para la cookie, o None si la visita no cuenta."""
    if getattr(getattr(request, "user", None), "is_authenticated", False):
        return None
    if es_robot(user_agent(request)):
        return None
    ident = identificador(request)
    filtro = {"proposito": proposito, "dia": timezone.localdate(), "visitante": huella(ident)}
    ahora = timezone.now()
    try:
        if not VisitaEnlace.objects.filter(**filtro).update(entradas=F("entradas") + 1, ultima_en=ahora):
            try:
                with transaction.atomic():
                    VisitaEnlace.objects.create(**filtro, ultima_en=ahora)
            except IntegrityError:
                # Dos peticiones a la vez del mismo visitante: la otra ya creó la fila.
                VisitaEnlace.objects.filter(**filtro).update(entradas=F("entradas") + 1, ultima_en=ahora)
    except DatabaseError:
        # Las estadísticas nunca deben tumbar la página pública.
        logger.exception("No se pudo apuntar la visita a %s", proposito)
        return None
    return ident


def contar_visita(proposito: str):
    """Decorador de vista pública: cuenta las páginas servidas con éxito (GET 200) y deja la cookie."""

    def decorador(vista):
        @functools.wraps(vista)
        def envoltura(request, *args, **kwargs):
            respuesta = vista(request, *args, **kwargs)
            if request.method == "GET" and respuesta.status_code == 200:
                ident = registrar(request, proposito)
                if ident and request.COOKIES.get(COOKIE) != ident:
                    respuesta.set_cookie(
                        COOKIE,
                        ident,
                        max_age=COOKIE_SEGUNDOS,
                        secure=settings.SESSION_COOKIE_SECURE,
                        httponly=True,
                        samesite="Lax",
                    )
            return respuesta

        return envoltura

    return decorador


# --- Lectura -------------------------------------------------------------------------------------


def _periodo(clave: str) -> str:
    return clave if clave in PERIODOS else PERIODO_DEFECTO


def _desde(dias: int | None) -> date | None:
    return timezone.localdate() - timedelta(days=dias - 1) if dias else None


def totales(proposito: str, dias: int | None = 30) -> dict:
    qs = VisitaEnlace.objects.filter(proposito=proposito)
    desde = _desde(dias)
    if desde:
        qs = qs.filter(dia__gte=desde)
    datos = qs.aggregate(entradas=Sum("entradas"), personas=Count("visitante", distinct=True))
    return {"entradas": datos["entradas"] or 0, "personas": datos["personas"] or 0}


def resumen_corto(dias: int = 30) -> dict:
    """Cifras para Hoy, Solicitudes y Flash: {proposito: {entradas, personas}}."""
    return {p: totales(p, dias) for p in PROPOSITOS}


def _serie(proposito: str, dias: int | None) -> tuple[list[str], list[int], list[int], int | None]:
    """Etiquetas y valores (entradas, personas) agrupados por día, semana o mes según el periodo."""
    from django.utils.formats import date_format

    hoy = timezone.localdate()
    qs = VisitaEnlace.objects.filter(proposito=proposito)
    if dias and dias <= 31:
        inicio = _desde(dias)
        filas = {
            f["dia"]: f
            for f in qs.filter(dia__gte=inicio)
            .values("dia")
            .annotate(entradas=Sum("entradas"), personas=Count("visitante", distinct=True))
        }
        claves = [inicio + timedelta(days=i) for i in range(dias)]
        etiquetas = [date_format(d, "j/n") for d in claves]
        cada = 1 if dias <= 7 else 5
    elif dias:
        # 90 días → semanas (lunes)
        inicio = _desde(dias)
        lunes = inicio - timedelta(days=inicio.weekday())
        filas = {
            f["semana"]: f
            for f in qs.filter(dia__gte=inicio)
            .annotate(semana=TruncWeek("dia"))
            .values("semana")
            .annotate(entradas=Sum("entradas"), personas=Count("visitante", distinct=True))
        }
        claves = []
        d = lunes
        while d <= hoy:
            claves.append(d)
            d += timedelta(days=7)
        etiquetas = [date_format(d, "j/n") for d in claves]
        cada = 2
    else:
        # Desde el principio → meses (máx. los últimos 24)
        primero = qs.order_by("dia").values_list("dia", flat=True).first() or hoy
        inicio = max(primero.replace(day=1), _restar_meses(hoy.replace(day=1), 23))
        filas = {
            f["mes"]: f
            for f in qs.filter(dia__gte=inicio)
            .annotate(mes=TruncMonth("dia"))
            .values("mes")
            .annotate(entradas=Sum("entradas"), personas=Count("visitante", distinct=True))
        }
        claves = []
        d = inicio
        while d <= hoy:
            claves.append(d)
            d = _restar_meses(d, -1)
        etiquetas = [date_format(d, "M y") for d in claves]
        cada = 1 if len(claves) <= 12 else 3
    entradas = [(filas.get(k) or {}).get("entradas") or 0 for k in claves]
    personas = [(filas.get(k) or {}).get("personas") or 0 for k in claves]
    return etiquetas, entradas, personas, cada


def _restar_meses(d: date, n: int) -> date:
    total = d.year * 12 + (d.month - 1) - n
    return date(total // 12, total % 12 + 1, 1)


def estadisticas(clave_periodo: str = PERIODO_DEFECTO) -> dict:
    """Todo lo que muestra la pantalla «Visitas a tus enlaces»."""
    from apps.agenda.models import SolicitudReserva

    from . import enlaces as direcciones
    from . import graficos

    clave = _periodo(clave_periodo)
    dias, _nombre = PERIODOS[clave]
    desde = _desde(dias)
    hoy = timezone.localdate()
    solicitudes = SolicitudReserva.objects.all()
    if desde:
        solicitudes = solicitudes.filter(creado_en__date__gte=desde)

    enlaces = []
    for proposito in PROPOSITOS:
        datos = totales(proposito, dias)
        etiquetas, entradas, personas, cada = _serie(proposito, dias)
        grafico = graficos.barras(
            etiquetas,
            [
                {"nombre": str(_("Entradas")), "valores": entradas, "clase": "serie-a"},
                {"nombre": str(_("Personas únicas")), "valores": personas, "clase": "serie-b"},
            ],
            ancho=640,
            alto=220,
            resaltar=len(etiquetas) - 1,
            formato="numero",
            cada=cada,
        )
        if proposito == Proposito.RESERVA:
            pedidas = solicitudes.count()
        else:
            pedidas = solicitudes.filter(diseno_flash__isnull=False).count()
        enlaces.append(
            {
                "proposito": proposito,
                "activo": direcciones.activo(proposito),
                "url": direcciones.url(proposito),
                **datos,
                "hoy": totales(proposito, 1),
                "por_persona": round(datos["entradas"] / datos["personas"], 1) if datos["personas"] else None,
                "solicitudes": pedidas,
                "conversion": (pedidas / datos["personas"]) if datos["personas"] else None,
                "grafico": grafico,
                "hay_datos": any(entradas),
            }
        )
    primera = VisitaEnlace.objects.order_by("dia").values_list("dia", flat=True).first()
    return {
        "periodo": clave,
        "periodos": [(k, nombre) for k, (_d, nombre) in PERIODOS.items()],
        "enlaces": enlaces,
        "desde": desde or primera,
        "primera_visita": primera,
        "hoy": hoy,
    }
