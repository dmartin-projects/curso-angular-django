from django.urls import include, path

from core.api.errores_cliente import ErroresDelCliente

urlpatterns = [
    path("auth/", include("usuarios.api.urls")),
    path("", include("hogares.api.urls")),
    path("", include("finanzas.api.urls")),
    path("", include("tickets.api.urls")),
    path("", include("importaciones.api.urls")),
    path("", include("notificaciones.api.urls")),
    path("", include("informes.api.urls")),
    path("backoffice/", include("backoffice.api.urls")),
    # lo que Angular no ha capturado (su ErrorHandler, módulo 51)
    path("errores-cliente/", ErroresDelCliente.as_view(), name="errores-cliente"),
]
