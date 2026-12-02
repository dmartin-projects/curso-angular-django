import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django_asgi_app = get_asgi_application()  # ⚠️ ANTES de importar consumers (carga las apps, módulo 25)

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler  # noqa: E402

from notificaciones.middleware import TicketAuthMiddleware  # noqa: E402
from notificaciones.routing import websocket_urlpatterns  # noqa: E402

if settings.DEBUG:
    # Desarrollo: uvicorn sirve los estáticos de las apps (los de la API navegable de DRF) sin collectstatic, como
    # runserver. Antes que WhiteNoise, que bajo ASGI los envía con un iterador síncrono (y Django avisa en cada archivo)
    django_asgi_app = ASGIStaticFilesHandler(django_asgi_app)

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(TicketAuthMiddleware(URLRouter(websocket_urlpatterns))),
    }
)
