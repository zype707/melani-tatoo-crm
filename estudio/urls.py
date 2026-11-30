from django.urls import include, path, register_converter

from apps.agenda import views as agenda
from apps.agenda import views_solicitudes as reservas
from apps.catalogo import views as catalogo
from apps.clientes import views_datos as datos
from apps.nucleo import views as nucleo
from apps.nucleo.convertidores import IdiomaConverter

register_converter(IdiomaConverter, "idioma")

urlpatterns = [
    path("", include("apps.panel.urls")),
    path("", include("apps.cuentas.urls")),
    path("clientes/", include("apps.clientes.urls")),
    path("agenda/", include("apps.agenda.urls")),
    path("mensajes/", include("apps.mensajeria.urls")),
    path("solicitudes/", include("apps.agenda.urls_solicitudes")),
    path("finanzas/", include("apps.finanzas.urls")),
    path("flash/", include("apps.catalogo.urls")),
    path("asistente/", include("apps.ia.urls")),
    path("notificaciones/", include("apps.notificaciones.urls")),
    path("ajustes/", include("apps.nucleo.urls")),
    path("ayuda/", include("apps.nucleo.urls_ayuda")),
    # Páginas públicas del estudio con dirección fija (apps/nucleo/enlaces.py): sin idioma, lo detecta;
    # con /es/ o /en/, siempre en ese idioma.
    path("reserva/", reservas.reserva_auto, name="reserva_auto"),
    path("<idioma:idioma>/reserva/", reservas.reserva_publica, name="reserva_publica"),
    path("<idioma:idioma>/reserva/gracias/", reservas.reserva_gracias, name="reserva_gracias"),
    path("catalogo/", catalogo.catalogo_auto, name="catalogo_auto"),
    path("<idioma:idioma>/catalogo/", catalogo.publico, name="flash_publico"),
    path("catalogo/img/<int:pk>/", catalogo.imagen_publica, name="flash_publico_imagen"),
    path("catalogo/img/<int:pk>/grande/", catalogo.imagen_publica, {"variante": "grande"}, name="flash_publico_grande"),
    # Páginas personales (protegidas con token): se ven en el idioma de la clienta
    path("c/<str:token>/", agenda.publica, name="cita_publica"),
    path("d/<str:token>/", datos.publico, name="datos_publico"),
    # Enlaces con token de antes de las direcciones fijas: redirigen a ellas (nada compartido se rompe)
    path("r/<str:token>/", reservas.reserva_antigua),
    path("r/<str:token>/gracias/", reservas.reserva_antigua),
    path("f/<str:token>/", catalogo.catalogo_antiguo),
    path("f/<str:token>/img/<int:pk>/", catalogo.imagen_antigua),
    path("f/<str:token>/img/<int:pk>/grande/", catalogo.imagen_antigua, {"variante": "grande"}),
    # Infraestructura
    path("salud/", nucleo.salud, name="salud"),
    path("idioma/", nucleo.cambiar_idioma, name="cambiar_idioma"),
    path("jsi18n/", nucleo.catalogo_js, name="catalogo_js"),
    path("manifest.webmanifest", nucleo.manifest, name="manifest"),
    path("sw.js", nucleo.service_worker, name="service_worker"),
    path("offline/", nucleo.offline, name="offline"),
    path("interno/tareas/<str:nombre>/", nucleo.tarea_interna, name="tarea_interna"),
    path("marca/logo/", nucleo.logo, name="logo"),
]

handler403 = "apps.nucleo.views.error_403"
handler404 = "apps.nucleo.views.error_404"
handler500 = "apps.nucleo.views.error_500"
