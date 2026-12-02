# 25 · Channels y WebSockets

> **Objetivo:** añadir *real-time* con Django Channels: entender ASGI con varios protocolos, escribir *consumers*, usar *groups* y la *channel layer* con Redis, autenticar WebSockets (también con JWT para Angular), enviar mensajes desde *views*, *signals* y *tasks* de Celery, y testear.
>
> **Documentación oficial:** [Django Channels](https://channels.readthedocs.io/en/stable/) · [Consumers](https://channels.readthedocs.io/en/stable/topics/consumers.html) · [Channel layers](https://channels.readthedocs.io/en/stable/topics/channel_layers.html) · [Authentication](https://channels.readthedocs.io/en/stable/topics/authentication.html) · [Testing](https://channels.readthedocs.io/en/stable/topics/testing.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de Channels: el resto del módulo es el detalle de lo que verás aquí. Conviene haber leído la sección 0 del módulo 24 (ASGI, `async_to_sync`).

### El problema, con un ejemplo que ya conoces

Subes la foto de un ticket a Gastos. La IA tarda 20 s en leerlo, en un *worker* de Celery. Quieres que en la pantalla aparezca "Ticket procesado" **en cuanto termine**, sin que el usuario pulse F5. Tres obstáculos:

1. **HTTP solo responde, nunca empieza.** Es *request → response*: el servidor no puede hablarle al navegador si el navegador no pregunta. La salida fácil es el ***polling*** (preguntar cada 5 s "¿ya?"), que llena el servidor de *requests* inútiles y aun así llega tarde.
2. **Quien se entera no es quien tiene la conexión.** El ticket lo termina el *worker* de Celery, otro proceso (quizá otra máquina). La conexión del navegador la tiene un proceso de uvicorn. ¿Cómo le pasa uno el aviso al otro?
3. **Un usuario no es una conexión.** Ana tiene Gastos abierto en el portátil y en el móvil: el aviso tiene que llegar a las dos pestañas. Y un "algo ha cambiado en el hogar" tiene que llegar a todos sus miembros.

**Channels** resuelve los tres: el **WebSocket** es una conexión que queda abierta y por la que **el servidor puede hablar primero** (1); la ***channel layer*** es un buzón compartido (Redis) por el que cualquier proceso envía mensajes a cualquier conexión (2); y los ***groups*** dan un nombre (`usuario_1`, `hogar_3`) a un conjunto de conexiones para enviarles a todas a la vez (3).

### La idea en una imagen (1): quién habla primero

![Polling con cuatro requests frente a un WebSocket donde el servidor avisa](img/25-polling-websocket.svg)

- El WebSocket empieza como una *request* HTTP normal con la *header* `Upgrade: websocket`. El servidor responde `101 Switching Protocols` y, a partir de ahí, **la conexión queda abierta en los dos sentidos**.
- Por eso necesita ASGI (módulo 24): una conexión abierta horas **no puede ocupar un *worker***. En un *event loop*, mil conexiones en silencio no cuestan casi nada.

| | *Polling* | SSE (módulo 24) | WebSocket |
|---|---|---|---|
| Quién empieza | Siempre el cliente | El servidor, tras abrir | Cualquiera de los dos |
| Sentido | Cliente → servidor → cliente | **Solo** servidor → cliente | **Bidireccional** |
| Coste | Una *request* cada N s por usuario | Una conexión abierta | Una conexión abierta |
| Ideal para | Algo que cambia poco y sin prisa | Un *feed* de avisos | Avisos a *groups*, chat, colaboración |

### La idea en una imagen (2): *consumers*, *groups* y *channel layer*

![Un worker hace group_send a usuario_1 y Redis entrega el aviso a los dos consumers de Ana, en procesos distintos](img/25-channel-layer.svg)

- Un ***consumer*** es al WebSocket lo que una *view* es a HTTP. Pero una *view* vive lo que dura una *request*; **un *consumer* vive lo que dura la conexión**: hay uno por pestaña abierta, con su `channel_name` (su "dirección").
- Al conectar, el *consumer* se apunta a sus *groups* con `group_add()`; al cerrar, se borra con `group_discard()`.
- Cualquiera (un *worker*, una *view*, un *signal*) hace **`group_send("usuario_1", {"type": "ticket.procesado", …})`** sin saber cuántas conexiones hay ni en qué proceso viven.
- El `"type"` decide **qué método del *consumer* se ejecuta**: `"ticket.procesado"` → `ticket_procesado()`. Ese método hace `send_json()` por su WebSocket.

La analogía: la *channel layer* es el **tablón de anuncios de una comunidad de vecinos con buzones por grupo**. El *worker* deja una nota en el buzón "usuario_1"; el conserje (Redis) la copia en cada piso apuntado a ese buzón. El que deja la nota no necesita saber quién vive dónde.

### Pruébalo: un aviso desde código síncrono hasta el *consumer* correcto

Sin Redis ni servidor: la *channel layer* en memoria (`InMemoryChannelLayer`) y el `WebsocketCommunicator` de los *tests*, que hace de navegador.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/25-channels/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `avisos.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/25-channels && cd ~/cursos/labs/25-channels
# crea avisos.py con el código de abajo
uv run --with "django==6.1.*" --with "channels[daphne]" python avisos.py
```

```python
# avisos.py — un consumer, un grupo por usuario y un aviso desde código síncrono
import asyncio
import django
from django.conf import settings

settings.configure(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
django.setup()
from asgiref.sync import async_to_sync, sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

class AvisosConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        usuario = self.scope["query_string"].decode()          # en real: self.scope["user"]
        self.grupo = f"usuario_{usuario}"
        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.grupo, self.channel_name)

    async def ticket_procesado(self, evento):                  # type "ticket.procesado"
        await self.send_json({"aviso": f"ticket {evento['id']} listo"})

def notificar(usuario_id, ticket_id):                          # código síncrono: una view, una task
    async_to_sync(get_channel_layer().group_send)(
        f"usuario_{usuario_id}", {"type": "ticket.procesado", "id": ticket_id})

async def main():
    ana = WebsocketCommunicator(AvisosConsumer.as_asgi(), "/ws/?1")
    luis = WebsocketCommunicator(AvisosConsumer.as_asgi(), "/ws/?2")
    await ana.connect(); await luis.connect()
    await sync_to_async(notificar)(1, 7)                       # como haría el worker de Celery
    print("ana recibe:", await ana.receive_json_from())
    print("luis no recibe nada:", await luis.receive_nothing())
    await ana.disconnect(); await luis.disconnect()

asyncio.run(main())
```

```text
ana recibe: {'aviso': 'ticket 7 listo'}
luis no recibe nada: True
```

Lo que tienes que ver:

- **`notificar()` no sabe nada de conexiones**: solo nombra un *group*. Es el mismo código que pondrías en una *task* de Celery o en un *signal*, por eso es síncrono y usa `async_to_sync`.
- **El aviso llega a Ana y no a Luis** porque cada *consumer* se apuntó solo a su *group* en `connect()`.
- **Rómpelo a propósito:** cambia `"type": "ticket.procesado"` por `"type": "ticket.listo"`. Sale `ValueError: No handler for message type ticket.listo`: el `"type"` tiene que coincidir con un método (punto → guion bajo). En producción ese error **cierra la conexión** del usuario.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `ProtocolTypeRouter` en `asgi.py` | Manda HTTP a Django y WebSocket a los *consumers* | Los WebSockets dan 404 o ni conectan |
| *Consumer* (`AsyncJsonWebsocketConsumer`) | Gestiona una conexión: `connect`, `receive_json`, `disconnect` | — (es la pieza central) |
| `group_add` / `group_discard` | Apunta y borra la conexión de sus *groups* | No recibe nada / mensajes a conexiones muertas |
| *Channel layer* con Redis | Comunica procesos distintos (Celery ↔ uvicorn) | Con `InMemoryChannelLayer` en producción, el aviso del *worker* no llega a nadie |
| `"type"` → método | Elige qué *handler* del *consumer* atiende el mensaje | `ValueError: No handler for message type…` |
| *Auth middleware* (*session* o JWT) | Pone `scope["user"]` | `scope["user"]` no existe: no sabes quién se conecta |
| `AllowedHostsOriginValidator` | Rechaza conexiones desde otros dominios | *Cross-site WebSocket hijacking*: otra web abre el socket con la *cookie* del usuario |
| `transaction.on_commit` antes de `group_send` | Avisa solo cuando los datos ya están guardados | Angular pide los datos al recibir el aviso y aún no existen |
| Guardar el aviso en la BD, además de enviarlo | Que lo reciba también quien no estaba conectado | Quien tenía el portátil cerrado nunca se entera (§6) |

### Dónde lo verás en Gastos

- **`notificaciones/consumers.py`** (módulo 76): un `NotificacionesConsumer` por pestaña, apuntado al *group* del usuario y a uno por cada hogar suyo (`notificaciones/grupos.py`: `usuario_<id>`, `hogar_<id>`).
- **`notificaciones/services.py`** (módulo 76): `emitir_a_hogar()` y `notificar()` hacen `async_to_sync(group_send)` dentro de `transaction.on_commit`. Los llaman los *receivers* de `notificaciones/receivers.py` cuando, por ejemplo, la *task* de Celery termina un ticket.
- **`notificaciones/middleware.py`** (módulo 76): el mismo `TicketAuthMiddleware` de la biblioteca (§5), con un *ticket* de un solo uso y 30 s de vida. Gastos no lo envuelve en `AuthMiddlewareStack`: su WebSocket solo lo abre Angular.
- **`tiempo-real.ts`** (módulo 81): el lado Angular, que abre el socket y reconecta si se cae.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tienes 2 procesos de uvicorn y un <i>worker</i> de Celery, y usas <code>InMemoryChannelLayer</code>. El <i>worker</i> hace <code>group_send</code>. ¿Quién lo recibe?</summary>

Nadie. La *channel layer* en memoria vive **dentro de un proceso**: el *worker* deja la nota en su propia memoria, donde no hay ningún *consumer*. Para varios procesos necesitas Redis (`channels_redis`). La de memoria es para *tests*.
</details>

<details>
<summary>2. ¿Por qué enviar por el WebSocket "el ticket 7 ha cambiado" y no el ticket entero?</summary>

Porque la API REST (*Representational State Transfer*) ya aplica los *permissions* y los *serializers*: que Angular pida el ticket por la API mantiene **una sola fuente de verdad**. El WebSocket solo dice "algo ha cambiado, refresca".
</details>

<details>
<summary>3. Ana abre Gastos en tres pestañas. ¿Cuántos <i>consumers</i> hay y en cuántos <i>groups</i> está cada uno?</summary>

Tres *consumers* (uno por conexión). Cada uno se apunta a `usuario_<id de Ana>` y a los *groups* de sus hogares. Un `group_send` al *group* del usuario llega a las tres.
</details>

<details>
<summary>4. Tu SPA usa JWT. ¿Por qué no puedes mandarlo en la <i>header</i> <code>Authorization</code> al abrir el WebSocket?</summary>

Porque la API `WebSocket` del navegador **no deja añadir *headers***. Las opciones son el *token* en la *query string* (acaba en los *access logs*), el *token* en el primer mensaje, o un *ticket* de un solo uso, que es lo que hacen la biblioteca y Gastos (§5): el JWT no aparece en ninguna URL.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: por qué WebSockets (§1), cómo encaja Channels en ASGI (§2), la configuración con Redis (§3), un *consumer* completo con *groups* (§4), la *authentication* por sesión y por JWT (§5), enviar desde *views*, *signals* y *tasks* (§6), probarlo a mano (§7), los *tests* (§8) y producción (§9).

---

## 1. Por qué WebSockets

HTTP es ***request* → *response***: el servidor no puede hablar si el cliente no pregunta. Para avisar en *real-time* ("tu ticket ya está procesado", "el libro que esperabas está disponible") las opciones son:

| Técnica | Cómo | Cuándo |
|---|---|---|
| *Polling* | El cliente pregunta cada N segundos | Muy simple; desperdicia *requests*; retraso de N segundos |
| SSE (módulo 24) | Una conexión HTTP abierta, el servidor envía *events* | Solo servidor → cliente; sencillo |
| **WebSockets** | Conexión bidireccional permanente | Notificaciones a *groups*, chat, colaboración, *dashboards* en vivo |

## 2. Cómo encaja Channels

Django solo habla HTTP. **Channels** extiende ASGI para manejar también WebSockets (y otros protocolos):

```
                   ┌─ http ──────▶ Django (vistas normales)
cliente ─▶ ASGI ───┤
                   └─ websocket ─▶ consumer  ◀──┐
                                                │  channel layer (Redis)
   vista / signal / tarea Celery ── group_send ─┘
```

- Un ***consumer*** es al WebSocket lo que una *view* es a HTTP: gestiona conexión, mensajes y desconexión.
- La ***channel layer*** (Redis) permite que **cualquier proceso** (una *view*, un *worker* de Celery) envíe mensajes a los *consumers* conectados en **otros** procesos o servidores.
- Un ***group*** es un nombre al que se suscriben varios *consumers* ("socio_42", "bibliotecarios"): envías una vez al *group* y llega a todos.

## 3. Instalación y configuración

```bash
uv add channels channels-redis
uv add --dev daphne    # solo para los tests: channels.testing lo importa (§8)
docker compose up -d redis
```

```python
# base.py
INSTALLED_APPS = [*DJANGO_APPS, "channels", ...]

ASGI_APPLICATION = "config.asgi.application"

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        # socket_timeout > 5: con redis-py 8 un WebSocket sin mensajes se cae cada 5 s (ver nota)
        "CONFIG": {
            "hosts": [{"address": env("REDIS_CHANNELS_URL", default="redis://localhost:6379/2"), "socket_timeout": 10}]
        },
    },
}
```

**El servidor de desarrollo es uvicorn, el mismo que en producción** (allí, dentro de gunicorn: módulos 24 y 64). `runserver` es WSGI y no habla WebSocket, así que desde aquí la biblioteca se arranca como en el módulo 24:

```bash
DJANGO_SETTINGS_MODULE=config.settings.dev uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
```

- `--reload`: vigila los `.py` y reinicia el proceso al guardar, como `runserver`. Solo en desarrollo.
- `--host 0.0.0.0`: escucha en todas las interfaces, para que el navegador del Mac llegue al contenedor de desarrollo; por defecto, `127.0.0.1` (solo desde dentro). `--port 8000`: el de siempre.
- `DJANGO_SETTINGS_MODULE=config.settings.dev`: uvicorn no pasa por `manage.py`, y `asgi.py` usa `prod` por defecto (módulo 24).
- uvicorn no ejecuta los *system checks* al arrancar, como hace `runserver`: los ejecutan `manage.py check` y `migrate`.

¿Y daphne? Es el servidor ASGI del proyecto Channels: con `"daphne"` el primero en `INSTALLED_APPS`, `runserver` pasa a ser ASGI. Funciona, pero es el más antiguo de los servidores ASGI, arrastra Twisted (una dependencia grande, con sus propios avisos de seguridad) y deja un servidor en desarrollo y otro en producción. Con uvicorn, lo que pruebas en local es lo que se despliega. Hay alternativas igual de válidas que sirven el mismo `config.asgi:application`: granian (escrito en Rust) e hypercorn (con HTTP/2 y HTTP/3).

> `channels.testing` (el `WebsocketCommunicator` de los *tests*, §8) importa daphne al cargarse. Por eso daphne va en el grupo `dev`: solo para los *tests*, fuera de `INSTALLED_APPS` y de la imagen de producción. Y por eso el laboratorio del §0 usa `channels[daphne]`.

> ⚠️ **redis-py 8 y `channels_redis` (octubre de 2026).** redis-py 8.0 cambió el `socket_timeout` por defecto de "sin límite" a **5 segundos**, justo lo que espera `channels_redis` en su `BZPOPMIN` bloqueante. En un WebSocket que no recibe mensajes, la lectura del *socket* caduca a la vez que el comando: salta `redis.exceptions.TimeoutError: Timeout reading from…`, el *consumer* muere y el navegador ve la conexión cerrarse cada 5 s (con reconexión automática, como en el módulo 81, solo se nota en los *logs*). Por eso `hosts` va en forma de diccionario con un `socket_timeout` mayor que 5 (la alternativa es fijar `redis<8`). Ver el [*issue* #422 de `channels_redis`](https://github.com/django/channels_redis/issues/422). Afecta igual a la configuración de producción (módulo 83).

```python
# config/asgi.py
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")
django_asgi_app = get_asgi_application()  # ⚠️ ANTES de importar consumers (carga las apps)

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler  # noqa: E402

from notificaciones.routing import websocket_urlpatterns  # noqa: E402

if settings.DEBUG:
    # Desarrollo: uvicorn sirve los estáticos de las apps (admin, DRF) sin collectstatic, como runserver.
    # Antes que WhiteNoise, que bajo ASGI los envía con un iterador síncrono (y Django avisa en cada archivo)
    django_asgi_app = ASGIStaticFilesHandler(django_asgi_app)

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(  # rechaza orígenes no permitidos
            # el usuario de la sesión (admin, API navegable)
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
```

**Los estáticos en desarrollo.** `runserver` sirve los *static files* de las apps (el CSS del admin, el de la API navegable) sin `collectstatic`; uvicorn no sabe nada de Django. `ASGIStaticFilesHandler` hace lo mismo como capa ASGI: atiende `/static/…` buscando en las apps (con los *finders*) y pasa el resto a Django. Va solo con `DEBUG`: en producción, `collectstatic` y WhiteNoise (módulo 20). WhiteNoise también los encontraría en desarrollo, pero bajo ASGI los envía con un iterador síncrono y Django avisa en cada archivo (*"StreamingHttpResponse must consume synchronous iterators…"*); el *handler* los envía de forma asíncrona.

`AllowedHostsOriginValidator` compara el *host* de la *header* `Origin` (la página que abre el socket) con `ALLOWED_HOSTS`. Los navegadores no aplican CORS a los WebSockets y sí envían la *cookie*: sin esto, cualquier web podría abrir el socket con la sesión de tu usuario.

`notificaciones/routing.py` lo creas en el §4. En el §5 se añade una capa más, `TicketAuthMiddleware`, para Angular; de momento, la sesión basta.

## 4. Un *consumer*

```python
# notificaciones/consumers.py
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer


class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]  # lo pone el middleware de autenticación
        if not user.is_authenticated:
            await self.accept()  # aceptar y cerrar: ver la nota de abajo
            await self.close(code=4401)  # códigos 4000-4999: propios de la app
            return

        self.grupo_usuario = f"usuario_{user.pk}"
        await self.channel_layer.group_add(self.grupo_usuario, self.channel_name)
        if await self._es_bibliotecario(user):
            await self.channel_layer.group_add("bibliotecarios", self.channel_name)
            self.grupos = [self.grupo_usuario, "bibliotecarios"]
        else:
            self.grupos = [self.grupo_usuario]

        await self.accept()
        await self.send_json({"tipo": "conectado"})

    async def disconnect(self, code):
        for grupo in getattr(self, "grupos", []):
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def receive_json(self, contenido, **kwargs):
        # Mensajes del cliente al servidor (por ejemplo, marcar una notificación como leída)
        if contenido.get("accion") == "ping":
            await self.send_json({"tipo": "pong"})

    # ── Manejadores de mensajes que llegan desde la channel layer ──
    # El "type" del mensaje ("notificacion.nueva") se convierte en el método notificacion_nueva
    async def notificacion_nueva(self, evento):
        await self.send_json({"tipo": "notificacion", "datos": evento["datos"]})

    @staticmethod
    async def _es_bibliotecario(user):
        # el mismo criterio que PrestamosVisiblesMixin (módulo 14): bibliotecarios, responsables y superusuarios
        return await database_sync_to_async(user.has_perm)("prestamos.view_prestamo")
```

```python
# notificaciones/routing.py
from django.urls import path
from .consumers import NotificacionesConsumer

websocket_urlpatterns = [
    path("ws/notificaciones/", NotificacionesConsumer.as_asgi()),
]
```

> 🔎 **Comprobado** (Channels 4.3 con uvicorn): si el *consumer* llama a `close(code=4401)` **antes** de `accept()`, el servidor rechaza el *handshake* con un HTTP 403 y el navegador solo ve un cierre con código `1006` (anormal): no puede distinguir "no autenticado" de "servidor caído". Aceptando primero, el cliente recibe el `4401` y puede reaccionar (pedir un token nuevo en vez de reintentar a ciegas).

- `self.scope` es el equivalente a `request`: usuario, URL, *headers*, *query string*.
- `self.channel_name` identifica la conexión concreta en la *channel layer*.
- Existen versiones síncronas (`JsonWebsocketConsumer`), pero en *consumers* conviene la asíncrona: cada conexión abierta en un *consumer* síncrono ocupa un *thread*.

## 5. *Authentication*

### Con *session* (mismo dominio)

`channels.auth.AuthMiddlewareStack` lee la *cookie* de *session* de Django y pone `scope["user"]`. Funciona si Angular y Django comparten dominio y usas *sessions*.

### Con JWT (lo habitual con una SPA)

El navegador **no permite añadir *headers*** (`Authorization`) al abrir un WebSocket. Quedan tres opciones: el *token* en la *query string* (`?token=...`), el *token* en el primer mensaje, o un ***ticket* de un solo uso**. La primera es la más corta, pero la URL acaba en los *access logs* de nginx y de uvicorn y en cualquier *proxy*: el *access token* (el JWT de vida corta con el que Angular se identifica, módulo 35) quedaría escrito en sitios que no controlas. Por eso la biblioteca usa un *ticket*:

1. Angular pide un *ticket* con un `POST` normal a la API, con su *access* en el *header* (el *endpoint* llega en el módulo 35, con el JWT).
2. El servidor guarda en la *cache* (Redis) un valor aleatorio → id del usuario, con 30 s de vida.
3. Angular abre `ws://…/ws/notificaciones/?ticket=…`. El *middleware* busca el *ticket* y lo **borra**: vale una sola vez.

```python
# notificaciones/middleware.py
import secrets
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache

DURACION_TICKET = 30  # segundos


def crear_ticket(usuario) -> str:
    """Un ticket de un solo uso y 30 s de vida para abrir el WebSocket (en vez del JWT en la URL)."""
    ticket = secrets.token_urlsafe(32)
    cache.set(f"ws-ticket:{ticket}", usuario.pk, timeout=DURACION_TICKET)
    return ticket


async def _consumir_ticket(ticket: str) -> int | None:
    clave = f"ws-ticket:{ticket}"
    usuario_id = await cache.aget(clave)
    if usuario_id is not None and await cache.adelete(clave):  # False si otro lo consumió antes
        return usuario_id
    return None


@database_sync_to_async
def _usuario(usuario_id: int):
    return get_user_model().objects.filter(pk=usuario_id, is_active=True).first() or AnonymousUser()


class TicketAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        ticket = parse_qs(scope["query_string"].decode()).get("ticket", [""])[0]
        if ticket:  # el ticket manda: válido → su usuario; usado, caducado o inventado → anónimo
            usuario_id = await _consumir_ticket(ticket)
            scope["user"] = await _usuario(usuario_id) if usuario_id else AnonymousUser()
        else:  # sin ticket: lo que dejara AuthMiddlewareStack (sesión) o anónimo
            scope.setdefault("user", AnonymousUser())
        return await super().__call__(scope, receive, send)
```

Va **dentro** de `AuthMiddlewareStack`. Se ejecutan de fuera hacia dentro, y el de dentro tiene la última palabra:

```text
AllowedHostsOriginValidator   ¿el Origin es mío?
  └─ AuthMiddlewareStack      ¿hay cookie de sesión? pone scope["user"]
       └─ TicketAuthMiddleware   ¿hay ?ticket=? lo sustituye
            └─ URLRouter → consumer
```

En `config/asgi.py` (§3) cambian dos líneas, cuando exista el *endpoint* que da los *tickets* (módulo 35):

```python
from notificaciones.middleware import TicketAuthMiddleware  # noqa: E402
...
            # Sesión (admin, API navegable) y ?ticket= de un solo uso (Angular): el ticket manda
            AuthMiddlewareStack(TicketAuthMiddleware(URLRouter(websocket_urlpatterns)))
```

Si llega `?ticket=`, manda el *ticket*; si no, `setdefault` respeta el usuario que dejó la *session* (o pone un anónimo). Un *ticket* usado, caducado o inventado, o de un usuario desactivado, deja la conexión como anónima: el *consumer* la cierra con `4401` y Angular pide otro.

- **Un solo uso de verdad:** `adelete` devuelve `False` si la clave ya no estaba. Si dos conexiones presentan el mismo *ticket* a la vez, las dos lo leen, pero solo una lo borra, y solo esa entra.
- **Que el *ticket* acabe en un *log* da igual:** cuando llega allí ya está gastado, y en 30 s caduca aunque nadie lo use.

`database_sync_to_async` es el `sync_to_async` de Channels que además cierra las conexiones a la BD correctamente (el `has_perm` del §4 ya lo usaba: consulta los *permissions* en la BD con el ORM síncrono).

## 6. Enviar mensajes desde cualquier parte

```python
# notificaciones/services.py
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def notificar_usuario(usuario_id: int, datos: dict) -> None:
    async_to_sync(get_channel_layer().group_send)(
        f"usuario_{usuario_id}",
        {"type": "notificacion.nueva", "datos": datos},  # type → método del consumer
    )


def notificar_bibliotecarios(datos: dict) -> None:
    async_to_sync(get_channel_layer().group_send)(
        "bibliotecarios",
        {"type": "notificacion.nueva", "datos": datos},
    )
```

Desde un *signal* (con `on_commit`, módulo 15):

```python
@receiver(prestamo_devuelto, dispatch_uid="ws_libro_disponible")
def avisar_disponible(sender, prestamo, **kwargs):
    libro = prestamo.ejemplar.libro
    for socio_id in libro.lista_espera.values_list("socio_id", flat=True):
        transaction.on_commit(lambda sid=socio_id: notificar_usuario(   # sid=: el valor de ESTA vuelta
            sid, {"mensaje": f"«{libro.titulo}» ya está disponible", "libro_id": libro.pk}
        ))
```

`sid=socio_id` fija el valor de esta vuelta del bucle. Sin él (`lambda: notificar_usuario(socio_id, …)`), todas las `lambda` leerían la variable `socio_id` cuando se ejecutan, tras el `COMMIT`, y verían todas el último valor: el aviso llegaría N veces al último socio de la lista. `functools.partial(notificar_usuario, socio_id, datos)` hace lo mismo de forma más explícita.

Desde una *task* de Celery (el caso del proyecto final: "tu ticket se ha procesado"):

```python
@shared_task
def procesar_ticket(ticket_id):
    ...
    notificar_usuario(ticket.usuario_id, {"evento": "ticket_procesado", "ticket_id": ticket_id})
```

> 💡 **La *channel layer* no es una *queue*.** Si no hay nadie en el *group* (Ana tiene el portátil cerrado), el mensaje se descarta; y uno que nadie recoge, Redis lo borra a los 60 s. Lo que no puede perderse se guarda en la base de datos (un *model* `Notificacion`), y el WebSocket solo avisa a quien esté conectado; al abrir la app, Angular pide las pendientes por la API.

> 💡 **No uses el WebSocket para mandar los datos completos.** Envía un aviso pequeño ("el ticket 7 está listo") y que Angular pida los datos por la API REST. Así la API sigue siendo la única fuente de verdad (con sus *permissions*) y el WebSocket solo dice "algo ha cambiado".

## 7. Probar a mano

```bash
DJANGO_SETTINGS_MODULE=config.settings.dev uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
```

En la consola del navegador, con un *ticket* recién pedido a `POST /api/v1/notificaciones/ws-ticket/` (módulo 35; antes, con la *session* del admin, sin `?ticket=`, como en la solución del ejercicio):

```js
const ws = new WebSocket("ws://localhost:8000/ws/notificaciones/?ticket=<ticket>");
ws.onmessage = (e) => console.log(JSON.parse(e.data));
ws.onopen = () => ws.send(JSON.stringify({ accion: "ping" }));
```

Y en el `shell`: `notificar_usuario(1, {"mensaje": "hola"})`.

## 8. Tests

```python
import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from config.asgi import application
from notificaciones.middleware import crear_ticket


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_rechaza_anonimo():
    comunicador = WebsocketCommunicator(application, "/ws/notificaciones/", headers=[(b"origin", b"http://localhost")])
    await comunicador.connect()
    assert await comunicador.receive_output() == {"type": "websocket.close", "code": 4401}


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_recibe_notificacion(socio):
    ticket = await sync_to_async(crear_ticket)(socio)
    comunicador = WebsocketCommunicator(application, f"/ws/notificaciones/?ticket={ticket}",
                                        headers=[(b"origin", b"http://localhost")])
    conectado, _ = await comunicador.connect()
    assert conectado
    await comunicador.receive_json_from()          # {"tipo": "conectado"}

    await get_channel_layer().group_send(f"usuario_{socio.pk}",
                                         {"type": "notificacion.nueva", "datos": {"x": 1}})
    assert await comunicador.receive_json_from() == {"tipo": "notificacion", "datos": {"x": 1}}
    await comunicador.disconnect()
```

El segundo *test* entra con `?ticket=`, así que necesita el `asgi.py` con `TicketAuthMiddleware` (§5, módulo 35); con el de la sesión sola daría `4401`. Hasta entonces, la solución del ejercicio entra con la *cookie* de sesión. Lo que hace falta en los dos:

- `transaction=True`: el *consumer* lee la BD en otro *thread*, y otro *thread* no ve los datos de una *transaction* sin confirmar.
- La *header* `origin`: sin ella, `AllowedHostsOriginValidator` rechaza la conexión.

En *tests* usa la *channel layer* en memoria: `CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}`. Los *tests* `async` necesitan **pytest-asyncio** (`uv add --dev pytest-asyncio`).

## 9. Producción

- Servidor ASGI: uvicorn, dentro de gunicorn (módulo 64), detrás de nginx (*reverse proxy*) con soporte de WebSockets (módulo 65): `proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`, más un `proxy_read_timeout` largo (por defecto nginx corta a los 60 s una conexión sin tráfico).
- Redis para la *channel layer* (la de memoria solo funciona dentro de un proceso).
- Las conexiones son largas: dimensiona por **conexiones abiertas**, no por *requests* por segundo.
- El cliente debe **reconectar** si se cae la conexión (en Angular, `tiempo-real.ts` del módulo 81).

---

## ❌ Errores típicos

- Importar *consumers* en `asgi.py` antes de `get_asgi_application()` (`AppRegistryNotReady`).
- `InMemoryChannelLayer` en producción.
- *Queries* síncronas al ORM dentro de un *consumer* asíncrono sin `database_sync_to_async`.
- Enviar al *group* antes del `COMMIT` (el cliente pide los datos y aún no existen).
- Mandar datos sensibles por el WebSocket sin comprobar *permissions*.
- No validar el origen (`AllowedHostsOriginValidator`): ataques de *cross-site WebSocket hijacking*.

---

## 🏋️ Ejercicio

1. Instala Channels y crea `NotificacionesConsumer` con *groups* por usuario y para bibliotecarios.
2. Autentica con *session* (`AuthMiddlewareStack`) y, cuando llegues al módulo 35, añade el *ticket* dentro, como en el §5.
3. Cuando un préstamo se devuelve, avisa a los bibliotecarios en *real-time*.
4. Escribe los dos *tests* de la sección 8.

<details>
<summary>Solución</summary>

**1. Instalación.** `uv add channels channels-redis` y `uv add --dev daphne` (para `channels.testing`); en `base.py`, `"channels"` en `THIRD_PARTY_APPS`, `ASGI_APPLICATION` y `CHANNEL_LAYERS` como en el §3:

```python
# base.py
THIRD_PARTY_APPS = ["channels"]
INSTALLED_APPS = [*DJANGO_APPS, *THIRD_PARTY_APPS, *LOCAL_APPS]
```

El *consumer* (§4), `routing.py` y `services.py` (§6) van tal cual en la app `notificaciones` que creaste en el módulo 15. Fíjate en `_es_bibliotecario`: usa el ***permission***, no el nombre del *group*, para que los responsables y los superusuarios también entren.

**2. *Authentication* con *session*:**

```python
# config/asgi.py
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")
django_asgi_app = get_asgi_application()  # ⚠️ ANTES de importar consumers (carga las apps)

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler  # noqa: E402

from notificaciones.routing import websocket_urlpatterns  # noqa: E402

if settings.DEBUG:
    # Desarrollo: uvicorn sirve los estáticos de las apps (admin, DRF) sin collectstatic, como runserver.
    # Antes que WhiteNoise, que bajo ASGI los envía con un iterador síncrono (y Django avisa en cada archivo)
    django_asgi_app = ASGIStaticFilesHandler(django_asgi_app)

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(  # rechaza orígenes no permitidos
            # Sesión (admin, API navegable); el ticket de Angular llega en el módulo 35
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
```

En el módulo 35 añadirás `TicketAuthMiddleware` **dentro** de `AuthMiddlewareStack`, como en el §5: sin *ticket*, se respeta el usuario de la *session*.

**3. Aviso de devolución**, en el *receiver* que ya tenías:

```python
# notificaciones/receptores.py
import logging

from django.db import transaction
from django.dispatch import receiver

from prestamos.signals import prestamo_devuelto, prestamo_vencido

from .services import notificar_bibliotecarios

logger = logging.getLogger(__name__)


@receiver(prestamo_devuelto, dispatch_uid="notificaciones_devolucion")
def avisar_devolucion(sender, prestamo, **kwargs):
    # más adelante: avisar a la lista de espera del libro (con on_commit + una tarea, módulo 26)
    logger.info("Préstamo %s devuelto: %s", prestamo.pk, prestamo.ejemplar.libro)
    datos = {
        "evento": "prestamo_devuelto",
        "prestamo_id": prestamo.pk,
        "mensaje": f"Devuelto «{prestamo.ejemplar.libro.titulo}» ({prestamo.ejemplar.codigo})",
    }
    # módulo 25: aviso en tiempo real, solo si la devolución llega a confirmarse
    transaction.on_commit(lambda: notificar_bibliotecarios(datos))


@receiver(prestamo_vencido, dispatch_uid="notificaciones_vencido")
def avisar_vencido(sender, prestamo, dias_retraso, **kwargs):
    logger.info(
        "Préstamo %s vencido hace %s días (socio %s)", prestamo.pk, dias_retraso, prestamo.socio
    )
```

`on_commit`: si la devolución hace *rollback*, nadie recibe un aviso falso. Y `devolver()` es `atomic`, así que el aviso sale justo al confirmar.

**4. Tests.** *Settings* de *test*:

```python
# config/settings/test.py (añade)
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405
```

Sin `CONN_MAX_AGE = 0`, los *threads* que usa Channels para la BD dejan conexiones abiertas (tu `base.py` las mantiene 60 s) y pytest no puede borrar la BD de test al terminar: *"database test_biblioteca is being accessed by other users"*, más 5 s de espera.

Con *session* en vez de JWT, el *test* crea la *cookie* con el `Client` de Django:

```python
"""Ejercicio del módulo 25: consumer con grupos, autenticación por sesión y avisos."""

import pytest
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import Group
from django.test import Client
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from config.asgi import application
from prestamos.models import Prestamo
from prestamos.services import devolver
from usuarios.models import Usuario

# transaction=True: el consumer consulta la BD desde otro hilo, que no ve una transacción abierta.
# serialized_rollback=True: al acabar, la BD se vacía (TRUNCATE) y esto restaura lo que crearon las
# migraciones de datos (grupos, géneros); sin ello, los tests siguientes no los encontrarían.
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.django_db(transaction=True, serialized_rollback=True),
]
ORIGEN = (b"origin", b"http://localhost")


@database_sync_to_async  # como sync_to_async, pero cierra la conexión a la BD al acabar
def cookie_de_sesion(email: str, grupo: str | None = None) -> tuple[bytes, bytes]:
    usuario = Usuario.objects.create_user(email)
    if grupo:
        usuario.groups.add(Group.objects.get(name=grupo))
    client = Client()
    client.force_login(usuario)
    return (b"cookie", f"sessionid={client.cookies['sessionid'].value}".encode())


async def conectar(*cabeceras) -> WebsocketCommunicator:
    ws = WebsocketCommunicator(application, "/ws/notificaciones/", headers=[ORIGEN, *cabeceras])
    conectado, _ = await ws.connect()
    assert conectado
    return ws


async def test_rechaza_anonimo():
    ws = await conectar()
    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}


async def test_rechaza_origen_ajeno():
    ws = WebsocketCommunicator(
        application, "/ws/notificaciones/", headers=[(b"origin", b"https://malo.example")]
    )
    conectado, _ = await ws.connect()
    assert not conectado  # AllowedHostsOriginValidator: el handshake ni se acepta


async def test_recibe_notificacion_de_su_grupo():
    ana = await conectar(await cookie_de_sesion("ana@example.com"))
    assert await ana.receive_json_from() == {"tipo": "conectado"}
    ana_id = await Usuario.objects.values_list("pk", flat=True).aget(email="ana@example.com")

    await get_channel_layer().group_send(
        f"usuario_{ana_id}", {"type": "notificacion.nueva", "datos": {"x": 1}}
    )
    assert await ana.receive_json_from() == {"tipo": "notificacion", "datos": {"x": 1}}

    await ana.send_json_to({"accion": "ping"})
    assert await ana.receive_json_from() == {"tipo": "pong"}

    await get_channel_layer().group_send(
        "bibliotecarios", {"type": "notificacion.nueva", "datos": {"solo": "personal"}}
    )
    assert await ana.receive_nothing()  # un socio no está en el grupo de bibliotecarios
    await ana.disconnect()


@database_sync_to_async
def devolver_un_prestamo() -> Prestamo:
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    prestamo = Prestamo.objects.create(
        ejemplar=Ejemplar.objects.create(libro=libro, codigo="D1"),
        socio=Usuario.objects.create_user("luis@example.com"),
        fecha_limite=timezone.now() + Prestamo.DURACION,
    )
    return devolver(prestamo)  # atomic → al confirmar se ejecuta el on_commit


async def test_devolucion_avisa_a_bibliotecarios():
    bibliotecaria = await conectar(await cookie_de_sesion("bea@example.com", "bibliotecarios"))
    socia = await conectar(await cookie_de_sesion("ana@example.com"))
    await bibliotecaria.receive_json_from()
    await socia.receive_json_from()

    prestamo = await devolver_un_prestamo()

    assert await bibliotecaria.receive_json_from() == {
        "tipo": "notificacion",
        "datos": {
            "evento": "prestamo_devuelto",
            "prestamo_id": prestamo.pk,
            "mensaje": "Devuelto «Dune» (D1)",
        },
    }
    assert await socia.receive_nothing()
    await bibliotecaria.disconnect()
    await socia.disconnect()
```

Tres detalles que hacen falta para que funcionen:
- `transaction=True`: el *consumer* lee la BD en otro *thread*, y otro *thread* no ve los datos de una *transaction* sin confirmar.
- `serialized_rollback=True`: tras un *test* transaccional Django vacía las tablas, y con ellas los *groups* y géneros que crearon tus *data migrations*. Esto los restaura para los *tests* que vienen detrás.
- `database_sync_to_async` en vez de `sync_to_async`: cierra la conexión del *thread* al terminar.

**Probarlo a mano con Redis.** Con uvicorn arrancado (§3), abre `http://localhost:8000/admin/`, haz *login* y, en la consola del navegador de esa misma pestaña:

```js
const ws = new WebSocket("ws://localhost:8000/ws/notificaciones/");   // la cookie de sesión va sola
ws.onmessage = (e) => console.log(JSON.parse(e.data));
```

```bash
uv run python manage.py shell -c "from notificaciones.services import notificar_usuario; notificar_usuario(1, {'mensaje': 'hola'})"
```

En la consola aparece `{tipo: 'notificacion', datos: {mensaje: 'hola'}}`. Espera más de 5 s antes de enviarlo: con `socket_timeout: 10` la conexión sigue viva (sin él, con redis-py 8, se cerraría).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué añade Channels a Django y qué es la *channel layer*?
2. ¿Cómo envías un mensaje a un WebSocket desde una *task* de Celery?
3. ¿Cómo autenticas un WebSocket si tu SPA usa JWT?
4. ¿Por qué enviar avisos pequeños por el WebSocket y los datos por la API?
5. ¿Qué tienes que configurar en nginx para que funcionen los WebSockets?
