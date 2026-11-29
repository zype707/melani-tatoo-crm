from django.urls import path

from . import views

app_name = "notificaciones"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("preferencias/", views.preferencias, name="preferencias"),
    path("suscribir/", views.suscribir, name="suscribir"),
    path("baja/", views.baja, name="baja"),
    path("probar/", views.probar, name="probar"),
    path("dispositivos/<int:pk>/quitar/", views.quitar, name="quitar"),
]
