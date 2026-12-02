# 76 · Proyecto: *real-time*, notificaciones y alertas de presupuesto

> **Objetivo:** que la app avise sola. Un WebSocket por pestaña (Channels) recibe las **notificaciones** del usuario (ticket procesado, importación lista, presupuesto superado…) y los **eventos** de sus hogares ("han cambiado los movimientos": refresca). Las notificaciones se guardan, se traducen al idioma de cada persona y se leen también por la API REST. Las **alertas de presupuesto** se calculan en *background* cada vez que cambian los movimientos, avisan **una sola vez** y se rearman si se vuelve por debajo. Todo conectado con *signals*: tickets, importaciones y finanzas no saben que las notificaciones existen.
>
> **Módulos que se aplican:** 07 (`Subquery`), 15 (*signals*, `on_commit`), 23 (*cache*), 25 (Channels), 26 (Celery y `django.tasks`), 28 (i18n), 31 (tests *async*), 38 (*schema*), 73-75.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Subes la foto de un ticket. La API responde `202` y el *worker* tarda diez segundos en procesarlo (módulo 74). ¿Cómo se entera la pantalla de que ya está?

- **Sin *real-time***, el usuario recarga a mano. O el *frontend* hace *polling*: una *request* cada 3 segundos, por cada pestaña abierta, casi siempre para oír "aún no". Con cien usuarios, miles de *requests* inútiles por minuto.
- **Tu pareja añade un gasto** desde su móvil y tu *dashboard* sigue enseñando el total de antes.
- **Superáis el presupuesto del súper** y nadie se entera hasta fin de mes.

Y al arreglarlo aparecen problemas nuevos:

1. **Acoplamiento.** Si `tickets/services.py` llama directamente a "enviar notificación", tickets depende de notificaciones. Mañana importaciones, finanzas e informes también. Todo depende de todo.
2. **Autenticar el socket.** El navegador no deja poner *headers* al abrir un WebSocket. El JWT en la URL (`?token=…`) acaba en los *logs* y sirve para toda la API.
3. **Tormentas de avisos.** Deshacer una importación borra 500 movimientos: 500 `post_delete`, 500 comprobaciones de presupuesto, 500 mensajes "refresca".
4. **Avisos repetidos.** Dos *workers* comprueban el mismo presupuesto a la vez y llegan dos emails de "presupuesto superado".

Las piezas: **Channels con *groups* por usuario y por hogar** (*real-time* sin *polling*); ***signals*** del dominio que solo escucha `notificaciones/` (1); **un ticket de un solo uso** para abrir el socket (2); un ***throttle*** **de *tasks* entre procesos con `cache.add`** (como mucho una por ventana de tiempo; no es el *throttling* de *requests* de DRF) (3); y **un `UPDATE` condicional** como *lock* para avisar una sola vez (4).

### La idea en una imagen

![Del dominio al navegador: signals, receivers, channel layer y consumer](img/76-flujo.svg)

- Las apps del dominio **solo emiten *signals*** (`ticket_terminado`, `importacion_terminada`, `movimientos_cambiados`, `presupuesto_superado`). No saben que existen las notificaciones.
- `notificaciones/receivers.py` las escucha y decide **quién se entera y cómo**. `notificar()` guarda una `Notificacion` por persona, ya traducida a su idioma, y en `on_commit` hace `group_send`.
- La ***channel layer*** (Redis) reparte el mensaje a todos los *consumers* suscritos a ese *group*: `usuario_7` llega a todas las pestañas de Ana; `hogar_3`, a todas las pestañas de todos los miembros.
- El ***consumer*** es el equivalente asíncrono de una *view*, pero vive mientras la pestaña está abierta. Al conectar se apunta a sus *groups*; cada mensaje con `"type": "hogar.evento"` llama a su método `hogar_evento()`.

**Analogía: la megafonía de un aeropuerto.** Las puertas de embarque (el dominio) no saben quién está en la terminal; solo anuncian "el vuelo 74 embarca" (un *signal*). La megafonía (la *channel layer*) lo emite por los altavoces de la zona que toca (el *group*) y lo oye quien esté allí (los *consumers* conectados). Lo importante, como un cambio de puerta, además se manda por SMS (*Short Message Service*): queda guardado aunque no estuvieras escuchando (la `Notificacion` en la base de datos).

Qué viaja por el socket:

| Qué pasa | A quién | ¿Se guarda? | Mensaje en el socket |
|---|---|---|---|
| Ticket procesado / para revisar / con error | Quien lo subió | Sí | `{"tipo": "notificacion", "datos": {…}}` |
| Importación lista para revisar / completada / con error | Quien la subió | Sí | `notificacion` |
| Presupuesto superado | Todos los miembros del hogar (y por email) | Sí | `notificacion` |
| Progreso de una importación | Los conectados del hogar | No | `{"tipo": "evento", "evento": "importacion_progreso", …}` |
| Cambian movimientos, tickets o importaciones, o hay un informe nuevo | Los conectados del hogar | No | `evento` (`movimientos_cambiados`, `tickets_cambiados`, `importaciones_cambiadas`, `informes_cambiados` del módulo 78, `categorias_cambiadas`) |

Como en el módulo 25: el socket lleva **avisos pequeños**; los datos se piden por la API REST, que es la única fuente de verdad (con sus *permissions*).

| | Notificación | Evento |
|---|---|---|
| Para qué | Que **una persona** se entere de algo | Que **las pantallas abiertas** se refresquen |
| *Group* | `usuario_N` | `hogar_N` |
| ¿Se guarda? | Sí (`Notificacion`): la campana, aunque no estuvieras conectado | No: si no estabas mirando, no lo necesitas |
| Si Redis está caído | Se guarda igual; la verás al recargar | Se pierde (y no pasa nada) |

Y para abrir el socket, en lugar del JWT en la URL, un ticket de usar y tirar:

![El ticket de un solo uso para abrir el WebSocket](img/76-ws-ticket.svg)

### Pruébalo: *groups* con una channel layer en memoria

Un *consumer* mínimo, probado con `WebsocketCommunicator` y `InMemoryChannelLayer`: sin Redis ni servidor.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/76-socket/`, fuera de Gastos. Crea ahí `socket_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with 'django==6.1.*' --with 'channels[daphne]' python socket_lab.py
```

```python
# socket_lab.py
import asyncio

import django
from django.conf import settings

settings.configure(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
django.setup()
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

TICKETS = {"abc": (7, [3])}  # ticket de un solo uso → (usuario, hogares); en Gastos vive en Redis 30 s


class Notificaciones(AsyncJsonWebsocketConsumer):
    async def connect(self):
        ticket = self.scope["query_string"].decode().removeprefix("ticket=")
        if ticket not in TICKETS:
            await self.accept()
            await self.close(code=4401)  # el cliente sabe que debe pedir otro ticket
            return
        usuario, hogares = TICKETS.pop(ticket)  # pop: el ticket se consume
        self.grupos = [f"usuario_{usuario}", *(f"hogar_{h}" for h in hogares)]
        for g in self.grupos:
            await self.channel_layer.group_add(g, self.channel_name)
        await self.accept()

    async def hogar_evento(self, evento):  # "type": "hogar.evento" → este método
        await self.send_json({"tipo": "evento", "evento": evento["evento"]})

    async def notificacion_nueva(self, evento):
        await self.send_json({"tipo": "notificacion", "titulo": evento["titulo"]})


async def main():
    ws = WebsocketCommunicator(Notificaciones.as_asgi(), "/ws/?ticket=abc")
    print("conectado:", (await ws.connect())[0])
    capa = get_channel_layer()  # lo que hace notificar() / emitir_a_hogar() desde cualquier proceso
    await capa.group_send("hogar_9", {"type": "hogar.evento", "evento": "de otro hogar"})
    await capa.group_send("hogar_3", {"type": "hogar.evento", "evento": "movimientos_cambiados"})
    await capa.group_send("usuario_7", {"type": "notificacion.nueva", "titulo": "Ticket de Mercadona procesado"})
    print(await ws.receive_json_from())
    print(await ws.receive_json_from())
    print("eventos de otros hogares:", "ninguno" if await ws.receive_nothing() else "¡alguno!")
    await ws.disconnect()
    otra = WebsocketCommunicator(Notificaciones.as_asgi(), "/ws/?ticket=abc")  # el mismo ticket, otra vez
    await otra.connect()
    print(await otra.receive_output())


asyncio.run(main())
```

```text
conectado: True
{'tipo': 'evento', 'evento': 'movimientos_cambiados'}
{'tipo': 'notificacion', 'titulo': 'Ticket de Mercadona procesado'}
eventos de otros hogares: ninguno
{'type': 'websocket.close', 'code': 4401}
```

Lo que tienes que ver:

- **El `group_send` no sabe quién está conectado.** Envía a un nombre (`hogar_3`) y la *channel layer* lo reparte. Por eso `notificar()` puede ejecutarse en un *worker* de Celery, otro proceso, y el mensaje llega igual (en Gastos, a través de Redis).
- **El *group* es el control de acceso.** El evento de `hogar_9` nunca llega, porque este *consumer* no se apuntó a ese *group*. Rómpelo: cambia `[3]` por `[3, 9]` en `TICKETS` y el evento "de otro hogar" aparece el primero. Por eso los *groups* se calculan a partir de las `Membresia` reales, y el socket se cierra (`4000`) si cambian.
- **El ticket se consume.** Reutilizarlo da `accept` + `close(4401)`: el cliente distingue "pide otro ticket" de "servidor caído" (que sería un `1006`).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `NotificacionesConsumer` + *groups* `usuario_N` / `hogar_N` | Empujar avisos sin *polling* | *Requests* cada pocos segundos, o pantallas desactualizadas |
| `Notificacion` (*model*) | Lo importante se guarda y se lee por la API | Si no estabas conectado, el aviso se pierde |
| *Signals* + `receivers.py` | El dominio no depende de las notificaciones | `tickets`, `importaciones` y `finanzas` importan `notificaciones`: todo acoplado |
| `transaction.on_commit` antes de `group_send` | Avisar solo de lo que de verdad se guardó | "Ticket procesado"… de una *transaction* que hizo *rollback* |
| `translation.override(usuario.idioma)` | Cada miembro recibe el aviso en su idioma | Todos lo reciben en el idioma de quien lo provocó |
| Ticket de un solo uso (`TicketAuthMiddleware`) | Autenticar el socket sin JWT en la URL | Un *access token* válido en los *logs* del *proxy* |
| `accept()` y luego `close(4401)` | El cliente sabe por qué se cerró | Un `1006` indistinguible de "servidor caído" |
| `close(4000)` al cambiar la `Membresia` | Los *groups* se recalculan | A quien echan de un hogar le siguen llegando sus eventos |
| `agrupar()` (*throttle* con `cache.add` + `countdown`) | 500 cambios → 1 *task* al final de la ventana | 500 comprobaciones y 500 mensajes "refresca" |
| `UPDATE … WHERE alerta_enviada = false` | Solo un *worker* envía la alerta | Dos emails de "presupuesto superado" |
| `_enviar` que nunca lanza | Redis caído no rompe el procesado del ticket | Un fallo del socket tumba la operación que avisaba |
| *Signals* de aviso con `send_robust()` y `agrupar` que no lanza | Un *receiver* que falla no convierte en un 500 lo que ya se guardó | El usuario ve un error, reintenta y duplica el movimiento |
| `close(4401)` al cambiar o recuperar la contraseña | Un socket abierto no sobrevive a la sesión que lo abrió | Quien tenía la contraseña sigue recibiendo los avisos hasta cerrar la pestaña |

### Dónde encaja en Gastos

- **Antes.** El módulo 71 dejó configurados `channels` y la *channel layer* de Redis, y el servidor de desarrollo es uvicorn (ASGI); el 72 puso `Presupuesto.alerta_enviada`. El 74 emite `ticket_terminado`; el 75, `importacion_analizada`, `importacion_progreso`, `importacion_terminada` y `movimientos_cambiados`. Todo eso se emitía "al vacío": aquí se conecta.
- **Este módulo.** Crea la app `notificaciones/` (`models.py`, `services.py`, `middleware.py`, `consumers.py`, `routing.py`, `receivers.py`, `tasks.py`, `api/`), monta el WebSocket en `config/asgi.py`, añade `core/agrupar.py` y lleva las alertas a `finanzas/services/presupuestos.py` y `finanzas/signals.py`.
- **Después.** El 77 conecta otro *receiver* a `movimientos_cambiados` para invalidar la *cache* del *dashboard*. El 78 avisa del informe mensual con `INFORME_LISTO`. En el *frontend* (módulos 80-81), `core/tiempo-real/tiempo-real.ts` abre el socket (pide el ticket, reconecta con *backoff*) y `core/notificaciones/` pinta la campana. En producción (83), Caddy pasa `/ws/*` al mismo servicio `web` que `/api/*`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué no basta con mandar los avisos por el WebSocket, sin guardarlos en la base de datos?</summary>

Porque el WebSocket solo llega a quien **está conectado en ese momento**. Si el ticket termina mientras el móvil está bloqueado, el aviso se pierde. Guardar la `Notificacion` hace que la campana lo muestre al volver; el socket solo lo adelanta. Los eventos "refresca", en cambio, no se guardan: si no estabas mirando, no los necesitas.
</details>

<details>
<summary>2. Echan a Luis de un hogar mientras tiene la app abierta. ¿Qué tiene que pasar con su socket, y por qué?</summary>

Los *groups* se calculan al conectar. Si no se hace nada, Luis seguiría en `hogar_3` y recibiría sus eventos hasta recargar. Por eso un *receiver* de `post_delete` sobre `Membresia` envía `grupos.cambiados`, el *consumer* cierra con `4000` y el cliente reconecta con un ticket nuevo, ya sin ese hogar.
</details>

<details>
<summary>3. Deshacer una importación borra 500 movimientos. ¿Cuántas comprobaciones de presupuesto se hacen, y por qué no 500?</summary>

Una por hogar y mes. Cada `post_delete` llama a `agrupar()`, pero `cache.add` solo escribe si la clave no existe (y en Redis es atómico): el primero gana y encola la *task* con `countdown=10`; los otros 499 se descartan. Como la *task* se ejecuta al final de la ventana, ve los 500 borrados.
</details>

<details>
<summary>4. ¿Por qué el ticket del WebSocket se borra al usarlo, si ya caduca solo en 30 segundos?</summary>

Porque en 30 segundos alguien que lo lea en un *log* aún podría usarlo. Al consumirlo (`cache.adelete` devuelve si borró algo, y `DEL` es atómico en Redis), solo la primera conexión entra; cualquier otra recibe `4401`.
</details>

> **Ahora sí, el detalle.** El *model* `Notificacion` (§2), los *services* que guardan, traducen y empujan (§3), el ticket de un solo uso (§4), el *consumer* (§5), las alertas con `agrupar` y el `UPDATE` condicional (§6), los *receivers* (§7), la API REST (§8) y los tests, incluidos los del WebSocket (§9).

---

## 1. Preparación

```bash
uv run python manage.py startapp notificaciones
mkdir -p notificaciones/api notificaciones/tests && touch notificaciones/api/__init__.py notificaciones/tests/__init__.py
rm notificaciones/tests.py notificaciones/views.py
uv add --dev pytest-asyncio          # tests de consumers (módulo 25)
```

Registra `"notificaciones"` en `PROPIAS` y `path("", include("notificaciones.api.urls"))` en `config/api_urls.py`. `channels` y la *channel layer* de Redis ya estaban configurados desde el módulo 71.

## 2. El *model*

```python
# notificaciones/models.py
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from hogares.models import Hogar


class Notificacion(ModeloConFechas):
    class Tipo(models.TextChoices):
        TICKET_PROCESADO = "ticket_procesado", _("Ticket procesado")
        TICKET_REVISAR = "ticket_revisar", _("Ticket pendiente de revisión")
        TICKET_ERROR = "ticket_error", _("Error al procesar un ticket")
        IMPORTACION_LISTA = "importacion_lista", _("Importación lista para revisar")
        IMPORTACION_COMPLETADA = "importacion_completada", _("Importación completada")
        IMPORTACION_ERROR = "importacion_error", _("Error en una importación")
        PRESUPUESTO_SUPERADO = "presupuesto_superado", _("Presupuesto superado")
        INFORME_LISTO = "informe_listo", _("Informe mensual disponible")

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notificaciones")
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    tipo = models.CharField(max_length=30, choices=Tipo)
    titulo = models.CharField(max_length=150)
    mensaje = models.TextField(blank=True)
    enlace = models.CharField(max_length=200, blank=True)  # ruta del frontend: /hogares/3/tickets/7
    datos = models.JSONField(default=dict, blank=True)
    leida = models.BooleanField(default=False)
    leida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("notificación")
        verbose_name_plural = _("notificaciones")
        ordering = ["-creado", "-id"]
        indexes = [
            models.Index(fields=["usuario", "-creado", "-id"], name="notif_usuario_creado"),
            # el contador de no leídas se consulta en cada carga de página: índice parcial, pequeño y exacto
            models.Index(fields=["usuario"], condition=Q(leida=False), name="notif_no_leidas"),
        ]

    def __str__(self):
        return self.titulo
```

- Una fila **por usuario** (no una por hogar con una lista de lectores): "leída" es de cada persona, y la *query* habitual ("mis notificaciones, las más recientes") es un *index* simple.
- ***Partial index*** para las no leídas: el contador de la campana se pide en cada carga de página; el *index* solo contiene las pendientes y es diminuto.
- **`enlace`** es una ruta del *frontend*: al pulsar la notificación, Angular navega allí.

## 3. *Services*: guardar, traducir y empujar (*push*)

```python
# notificaciones/grupos.py
"""Nombres de los grupos de la channel layer (letras, números, guiones, puntos y _; menos de 100 caracteres)."""


def de_usuario(usuario_id: int) -> str:
    return f"usuario_{usuario_id}"


def de_hogar(hogar_id: int) -> str:
    return f"hogar_{hogar_id}"
```

```python
# notificaciones/services.py
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.utils import timezone, translation

from . import grupos
from .models import Notificacion

logger = logging.getLogger(__name__)


def _enviar(grupo: str, mensaje: dict) -> None:
    """Un fallo de la channel layer (Redis caído) nunca debe romper la operación que avisa."""
    try:
        async_to_sync(get_channel_layer().group_send)(grupo, mensaje)
    except Exception:
        logger.exception("No se pudo enviar al grupo %s", grupo)


def datos_ws(n: Notificacion) -> dict:
    return {
        "id": n.pk,
        "tipo": n.tipo,
        "titulo": n.titulo,
        "mensaje": n.mensaje,
        "enlace": n.enlace,
        "hogar": n.hogar_id,
        "creado": n.creado.isoformat(),
    }


def emitir_a_hogar(hogar_id: int, evento: str, datos: dict | None = None) -> None:
    """Aviso efímero a todos los conectados de un hogar ("algo ha cambiado": refresca)."""
    _enviar(
        grupos.de_hogar(hogar_id),
        {"type": "hogar.evento", "evento": evento, "hogar": hogar_id, "datos": datos or {}},
    )


def emitir_a_usuario(usuario_id: int, tipo: str, datos: dict) -> None:
    _enviar(grupos.de_usuario(usuario_id), {"type": tipo, "datos": datos})


def notificar(usuarios, *, tipo, titulo, mensaje="", contexto=None, hogar=None, enlace="", email=False):
    """Guarda una notificación por usuario, en SU idioma, y la empuja por WebSocket al confirmar la transacción.

    `titulo` y `mensaje` son textos perezosos (gettext_lazy) con marcadores %(nombre)s que se rellenan
    con `contexto`. Se traducen dentro de `translation.override(usuario.idioma)` (RNF7).
    """
    contexto = contexto or {}
    nuevas = []
    for usuario in usuarios:
        with translation.override(usuario.idioma):
            nuevas.append(
                Notificacion(
                    usuario=usuario,
                    hogar=hogar,
                    tipo=tipo,
                    titulo=(str(titulo) % contexto)[:150],
                    mensaje=str(mensaje) % contexto if mensaje else "",
                    enlace=enlace,
                    datos={k: str(v) for k, v in contexto.items()},
                )
            )
    nuevas = Notificacion.objects.bulk_create(nuevas)

    def _al_confirmar():
        for n in nuevas:
            emitir_a_usuario(n.usuario_id, "notificacion.nueva", datos_ws(n))
        if email:
            from .tasks import enviar_email_notificacion

            for n in nuevas:
                enviar_email_notificacion.enqueue(n.pk)

    transaction.on_commit(_al_confirmar)
    return nuevas


def marcar_leidas(usuario, ids=None) -> int:
    qs = Notificacion.objects.filter(usuario=usuario, leida=False)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    return qs.update(leida=True, leida_en=timezone.now())


def avisar_cambio_de_grupos(usuario_id: int) -> None:
    """La membresía cambió: el consumer se cierra para que el cliente reconecte con los grupos nuevos."""
    emitir_a_usuario(usuario_id, "grupos.cambiados", {})


def cerrar_sockets(usuario_id: int) -> None:
    """Sus sesiones ya no valen (contraseña cambiada o recuperada): sus sockets abiertos, tampoco (§5)."""
    emitir_a_usuario(usuario_id, "sesion.cerrada", {})
```

- **`notificar` traduce al idioma de cada destinatario** (`translation.override(usuario.idioma)`, módulo 28). Recibe textos *lazy* (`gettext_lazy`) con marcadores (*placeholders*): el texto se resuelve dentro del `override`, no al definirlo. Lo que se guarda ya está traducido: si mañana cambias el texto, las notificaciones antiguas no cambian (como un email enviado).
- **`bulk_create`**: una *query* para todos los miembros de un hogar.
- **Se empuja en `on_commit`**: si la *transaction* que creó el aviso se deshace, nadie recibe un aviso de algo que no ocurrió.
- **`_enviar` nunca lanza**: si Redis está caído, se registra el error, pero el ticket se procesa igual. El aviso está guardado y el usuario lo verá en la campana. No es el único camino hasta el socket: los *receivers* que usan `agrupar` (§6) tocan Redis y RabbitMQ, y para ellos la defensa es otra (`send_robust`, §6).

## 4. Autenticar el WebSocket con un ticket de un solo uso

En el módulo 25 el JWT viajaba en la URL (`?token=…`) porque el navegador no permite *headers* al abrir un WebSocket. Funciona, pero la URL acaba en los *logs* del *proxy*, del servidor y de cualquier herramienta de *monitoring*, y un *access token* sirve para **toda** la API durante 10 minutos. En el proyecto usamos algo mejor:

1. Angular pide un **ticket** por la API REST, autenticado con el JWT como cualquier otra *request*: `POST /api/v1/notificaciones/ws-ticket/`.
2. Abre el socket con `?ticket=…`. El ticket es aleatorio, **caduca en 30 segundos** y **se consume al usarlo**.
3. Si aparece en un *log*, ya no sirve para nada.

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
    if usuario_id is not None and await cache.adelete(clave):  # adelete devuelve False si otro lo consumió antes
        return usuario_id
    return None


@database_sync_to_async
def _usuario(usuario_id: int):
    return get_user_model().objects.filter(pk=usuario_id, is_active=True).first() or AnonymousUser()


class TicketAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        ticket = parse_qs(scope["query_string"].decode()).get("ticket", [""])[0]
        usuario_id = await _consumir_ticket(ticket) if ticket else None
        scope["user"] = await _usuario(usuario_id) if usuario_id else AnonymousUser()
        return await super().__call__(scope, receive, send)
```

- **`cache.adelete` devuelve si borró algo**: si dos conexiones usan el mismo ticket a la vez, solo una lo borra y entra (en Redis, `DEL` es atómico). Es la versión *async* de la API de *cache* (módulo 23).
- **`database_sync_to_async`** para el ORM dentro del *middleware* *async* (módulo 25).

## 5. El *consumer*

```python
# notificaciones/consumers.py
import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from hogares.models import Membresia

from . import grupos
from .models import Notificacion


class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
    """Un socket por pestaña. Recibe: notificaciones del usuario y eventos de sus hogares."""

    async def connect(self):
        usuario = self.scope["user"]
        if not usuario.is_authenticated:
            # Aceptar y cerrar: si se cierra antes de accept(), el navegador solo ve un handshake fallido
            # (código 1006) y no puede distinguir "ticket caducado" de "servidor caído".
            await self.accept()
            await self.close(code=4401)
            return
        hogares, no_leidas = await self._estado_inicial(usuario)
        self.grupos = [grupos.de_usuario(usuario.pk), *(grupos.de_hogar(h) for h in hogares)]
        for grupo in self.grupos:
            await self.channel_layer.group_add(grupo, self.channel_name)
        await self.accept()
        await self.send_json({"tipo": "conectado", "no_leidas": no_leidas})

    async def disconnect(self, code):
        for grupo in getattr(self, "grupos", []):
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        # Solo se aceptan objetos JSON en texto. Lo demás (binario, texto que no es JSON, una lista) cierra con 1003
        # ("datos que no se aceptan"): sin esto, la excepción tumbaba el consumer con un traceback en el log por cada
        # mensaje, y cualquier cliente autenticado podía llenarlo
        try:
            contenido = json.loads(text_data) if text_data else None
        except ValueError:
            contenido = None
        if not isinstance(contenido, dict):
            await self.close(code=1003)
            return
        await self.receive_json(contenido, **kwargs)

    async def receive_json(self, contenido, **kwargs):
        if contenido.get("accion") == "ping":  # latido del cliente: mantiene viva la conexión tras proxies
            await self.send_json({"tipo": "pong"})

    # ── Mensajes de la channel layer: "type" → método ──
    async def notificacion_nueva(self, evento):
        await self.send_json({"tipo": "notificacion", "datos": evento["datos"]})

    async def hogar_evento(self, evento):
        await self.send_json(
            {"tipo": "evento", "evento": evento["evento"], "hogar": evento["hogar"], "datos": evento["datos"]}
        )

    async def grupos_cambiados(self, evento):
        await self.close(code=4000)  # el cliente reconecta y recibe los grupos actualizados

    async def sesion_cerrada(self, evento):
        await self.close(code=4401)  # como un ticket que no vale: si la sesión sigue (otra pestaña), reconecta

    @database_sync_to_async
    def _estado_inicial(self, usuario):
        hogares = list(Membresia.objects.filter(usuario=usuario).values_list("hogar_id", flat=True))
        return hogares, Notificacion.objects.filter(usuario=usuario, leida=False).count()
```

```python
# notificaciones/routing.py
from django.urls import path

from .consumers import NotificacionesConsumer

websocket_urlpatterns = [path("ws/notificaciones/", NotificacionesConsumer.as_asgi())]
```

```python
# config/asgi.py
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
```

- ***Groups***: uno por usuario (sus notificaciones) y uno por cada hogar al que pertenece (eventos del hogar). Un `group_send` al *group* `hogar_3` llega a todas las pestañas abiertas de todos sus miembros.
- **`conectado` incluye `no_leidas`**: la campana se pinta sin otra *request*.
- **Si cambia la membresía, el socket se cierra con `4000`**: los *groups* se calculan al conectar, así que a quien echan de un hogar debe dejar de recibir sus eventos **ya**, no cuando recargue. El cliente reconecta (con un ticket nuevo) y recibe los *groups* actualizados.
- **Si la sesión deja de valer, el socket se cierra con `4401`.** El ticket autentica **la apertura**; después, el socket vive mientras la pestaña esté abierta y no vuelve a preguntar. Por eso, al cambiar o recuperar la contraseña:
  1. Todos los *refresh tokens* de la cuenta van a la lista negra (módulo 71). Un socket abierto con ellos seguiría recibiendo los avisos de sus hogares.
  2. `usuarios` emite `sesiones_revocadas` en `on_commit`, al confirmarse el cambio.
  3. `notificaciones` cierra los sockets de esa cuenta (`cerrar_sockets`, §3; el *receiver*, §7): cada *consumer* cierra con `4401`.
  4. La pestaña que cambió la contraseña tiene ya un par nuevo: reconecta.
  5. Las demás piden un ticket con un *access* que ya no vale, el *refresh* tampoco, y la SPA cierra la sesión.

  El *backoffice* (módulo 79) hará lo mismo al desactivar una cuenta.

```python
# usuarios/signals.py
from django.dispatch import Signal

# Argumentos: usuario_id. Todas sus sesiones dejan de valer: ha cambiado o recuperado la contraseña, o soporte ha
# desactivado la cuenta. El WebSocket se autentica una vez, al conectar (módulo 76): notificaciones lo cierra para
# que no siga recibiendo avisos con una sesión que ya no existe. Se envía al confirmarse el cambio.
sesiones_revocadas = Signal()
```

```diff
--- a/usuarios/services.py
+++ b/usuarios/services.py
+from .signals import sesiones_revocadas
 from .tasks import enviar_email_completar_registro, enviar_email_cuenta_existente, enviar_email_recuperacion
@@
+
+
+def avisar_sesiones_revocadas(usuario_id: int) -> None:
+    """Al confirmarse: quien tenga un WebSocket abierto de esta cuenta lo pierde (notificaciones/receivers.py)."""
+    transaction.on_commit(lambda: sesiones_revocadas.send_robust(sender=Usuario, usuario_id=usuario_id))
--- a/usuarios/api/views.py
+++ b/usuarios/api/views.py
@@ class CambiarPassword(generics.GenericAPIView):
         for t in OutstandingToken.objects.filter(user=request.user):
             BlacklistedToken.objects.get_or_create(token=t)
+        avisar_sesiones_revocadas(request.user.pk)  # los WebSocket abiertos, fuera (el de esta pestaña reconecta)
         refresh = RefreshToken.for_user(request.user)
@@ class ConfirmarRecuperacion(VistaPublicaAuth):
         for t in OutstandingToken.objects.filter(user=usuario):
             BlacklistedToken.objects.get_or_create(token=t)
+        avisar_sesiones_revocadas(usuario.pk)
         return Response(status=204)
```

El *logout* no lo necesita: la pestaña que sale cierra su propio socket (la SPA deja de estar autenticada), y los demás dispositivos siguen con su sesión. En el módulo 92, con una sesión por dispositivo, cerrar **una** sesión cierra solo los sockets de esa sesión.

> 🔎 **Comprobado** con uvicorn y Redis: si el *consumer* hace `close(code=4401)` **antes** de `accept()`, el servidor responde al *handshake* con HTTP 403 y el navegador solo ve un cierre `1006` (anormal), igual que si el servidor estuviera caído. Aceptando primero y cerrando después, el cliente recibe `4401` y sabe que debe pedir un ticket nuevo. Es lo mismo que hace el *consumer* del módulo 25.

## 6. De los movimientos a las alertas

### Un *signal* para todos los cambios

En el módulo 75 creamos `movimientos_cambiados` para los cambios en bloque. Ahora lo emitimos también para los cambios de uno en uno (API, *backoffice*, tickets), con `post_save`/`post_delete`, cuando se crea, cambia o borra un presupuesto (un presupuesto borrado también cambia el *dashboard*) y cuando se borra una categoría con movimientos. Así, quien necesite saber que "algo ha cambiado en los movimientos de este hogar, en estos meses" escucha **un solo** *signal*:

Este archivo usa tres piezas que se explican justo después: `meses_afectados()` (el mes nuevo y el anterior de un movimiento), `agrupar()` (muchas llamadas iguales → una *task*) y `comprobar_presupuestos_tarea`. Léelo ahora para ver quién emite qué; el detalle de cada pieza, debajo.

```python
# finanzas/signals.py
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import Signal, receiver

from core.agrupar import agrupar
from hogares.signals import hogar_creado

from .models import Categoria, Movimiento, Presupuesto
from .services.categorias import crear_categorias_por_defecto

# Cambios en bloque: bulk_create y update() de QuerySet no emiten post_save; delete() de QuerySet emite un
# post_delete por fila. Este aviso es uno por operación.
# Argumentos: hogar_id, meses (set de date, día 1). Lo escuchan el dashboard (77) y las alertas (76).
# Se envía con send_robust() y en on_commit: el movimiento ya está guardado, así que un receiver que falla (Redis o
# RabbitMQ caídos) no puede convertir la respuesta en un 500 (el usuario reintentaría y lo duplicaría) ni dejar sin
# ejecutar a los demás, como haría send(). Django registra el error de cada receiver que falla (send_robust lo loguea).
movimientos_cambiados = Signal()

# Una categoría creada, cambiada o borrada. Argumentos: hogar_id. El WebSocket avisa a los demás miembros para que su
# selector no siga con la lista de antes hasta el staleTime (5 min). Como movimientos_cambiados: send_robust,
# en on_commit
categorias_cambiadas = Signal()


@receiver(hogar_creado, dispatch_uid="finanzas_categorias_por_defecto")
def al_crear_hogar(sender, hogar, **kwargs):
    crear_categorias_por_defecto(hogar)


@receiver([post_save, post_delete], sender=Movimiento, dispatch_uid="finanzas_movimiento_cambiado")
def al_cambiar_movimiento(sender, instance, **kwargs):
    """Cambios de uno en uno (API, backoffice, tickets) → la misma señal que los cambios en bloque."""
    hogar_id, meses = instance.hogar_id, instance.meses_afectados()
    instance._fecha_cargada = instance.fecha  # el siguiente save() de esta misma instancia parte de aquí
    transaction.on_commit(lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=hogar_id, meses=meses))


@receiver([post_save, post_delete], sender=Presupuesto, dispatch_uid="finanzas_presupuesto_cambiado")
def al_cambiar_presupuesto(sender, instance, **kwargs):
    hogar_id, meses = instance.hogar_id, {instance.mes}
    transaction.on_commit(lambda: movimientos_cambiados.send_robust(sender=Presupuesto, hogar_id=hogar_id, meses=meses))


# Borrar una categoría deja sus movimientos sin categoría (on_delete=SET_NULL) con un UPDATE en bloque, sin
# post_save: pre_delete apunta sus meses (después del UPDATE ya no se sabe qué movimientos eran suyos) y
# post_delete avisa. Las subcategorías, borradas en cascada, pasan también por aquí.
@receiver(pre_delete, sender=Categoria, dispatch_uid="finanzas_categoria_va_a_borrarse")
def antes_de_borrar_categoria(sender, instance, **kwargs):
    instance._meses_afectados = set(instance.movimientos.dates("fecha", "month"))


@receiver([post_save, post_delete], sender=Categoria, dispatch_uid="finanzas_avisar_categorias_cambiadas")
def avisar_categorias_cambiadas(sender, instance, **kwargs):
    hogar_id = instance.hogar_id
    transaction.on_commit(lambda: categorias_cambiadas.send_robust(sender=Categoria, hogar_id=hogar_id))


@receiver(post_delete, sender=Categoria, dispatch_uid="finanzas_categoria_borrada")
def al_borrar_categoria(sender, instance, **kwargs):
    if meses := getattr(instance, "_meses_afectados", None):
        hogar_id = instance.hogar_id
        transaction.on_commit(
            lambda: movimientos_cambiados.send_robust(sender=Categoria, hogar_id=hogar_id, meses=meses)
        )


@receiver(movimientos_cambiados, dispatch_uid="finanzas_comprobar_presupuestos")
def revisar_presupuestos(sender, hogar_id, meses, **kwargs):
    from .tasks import comprobar_presupuestos_tarea

    for mes in meses:
        agrupar(f"presupuestos:{hogar_id}:{mes:%Y-%m}", 10, comprobar_presupuestos_tarea, hogar_id, [mes.isoformat()])
```

`categorias_cambiadas` existe por el *frontend*: guardará la lista de categorías 5 minutos (`staleTime` de TanStack Query, módulos 52 y 80). Sin este evento, la categoría que crea otro miembro no aparecería en tu selector hasta entonces.

Y la recategorización en bloque del módulo 73, que usa `QuerySet.update()` (sin `post_save`), lo emite a mano:

```python
# finanzas/api/views.py (MovimientoViewSet.recategorizar)
        with transaction.atomic():
            seleccion = self.get_queryset().filter(pk__in=datos.validated_data["ids"])
            meses = set(seleccion.dates("fecha", "month"))
            antes = {m.pk: model_to_dict(m) for m in seleccion}
            # update() no pasa por save(): la versión se sube aquí (un If-Match de antes ya no vale)
            n = seleccion.update(categoria=datos.validated_data["categoria"], revisado=True, version=F("version") + 1)
            for mov in Movimiento.objects.filter(pk__in=antes):  # auditado uno a uno, como en el backoffice
                registrar(mov, RegistroAuditoria.Accion.MODIFICAR, request.user, antes=antes[mov.pk])
            # update() no emite post_save: se avisa a mano (dashboard y presupuestos, módulos 76 y 77)
            transaction.on_commit(
                lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=self.hogar.pk, meses=meses)
            )
```

Y al editar un movimiento, `post_save` solo ve la fecha **nueva**. Si un gasto pasa de octubre a septiembre, octubre también cambia (puede dejar de estar superado). La fecha anterior la recuerda el propio *model*: `from_db` es el *class method* con el que Django crea cada instancia que lee de la base de datos, y sobrescribirlo permite guardar la fecha con la que se cargó. Así el *receiver* de arriba avisa de los dos meses venga el `save()` de donde venga (la API, el *backoffice*, una *task*, un comando):

```python
# finanzas/models.py — Movimiento
    @classmethod
    def from_db(cls, db, field_names, values, **kwargs):
        """Recuerda la fecha con la que se cargó: si se edita, el mes ANTERIOR también cambia (módulo 76)."""
        # **kwargs: Django 6.1 añadió fetch_mode=…; reenviar lo que llegue evita romperse con la próxima
        instancia = super().from_db(db, field_names, values, **kwargs)
        instancia._fecha_cargada = instancia.__dict__.get("fecha")  # None si se cargó con only()/defer() sin fecha
        return instancia

    def meses_afectados(self) -> set:
        meses = {self.fecha.replace(day=1)}
        if (antes := getattr(self, "_fecha_cargada", None)) is not None:
            meses.add(antes.replace(day=1))
        return meses
```

Tres detalles:

- **La firma de `from_db`.** Django 6.1 le añadió el argumento `fetch_mode`, y una sobrescritura con la firma antigua lanza `RemovedInDjango2028Warning` en cada `refresh_from_db()`. Con `**kwargs` se reenvía lo que venga.
- **`__dict__.get`, no `self.fecha`.** Con `only()`/`defer()` la fecha no está cargada, y leer el atributo dispararía una *query* por fila dentro de `from_db`.
- **Actualizar `_fecha_cargada` tras guardar** (en el *receiver*). Si no, un segundo `save()` de la misma instancia seguiría avisando de octubre.

El test que lo hace necesario: un presupuesto de octubre superado por un gasto que luego se mueve a septiembre. Sin el mes original, octubre se quedaría marcado como superado y no volvería a avisar nunca. Quitando la línea de `from_db` que guarda la fecha, fallan 3 de los 13 tests de `notificaciones`.

Borrar una categoría también cambia movimientos sin que `post_save` lo vea: `on_delete=SET_NULL` deja sus movimientos sin categoría con un `UPDATE` en bloque. Si era una subcategoría de "Súper", lo gastado en "Súper" baja y su presupuesto puede dejar de estar superado. Por eso `pre_delete` apunta los meses de sus movimientos (después del `UPDATE` ya no se sabe cuáles eran) y `post_delete` avisa. Las subcategorías que caen en cascada al borrar su madre pasan por los mismos *receivers*.

### Agrupar avisos (*throttle*)

Deshacer una importación borra 500 movimientos: 500 `post_delete`, 500 *signals*. Comprobar los presupuestos 500 veces sería absurdo. La solución es un *throttle* **entre procesos** con la *cache*, con ejecución al final de la ventana (*trailing*). No es un *debounce*: un *debounce* (el `debounceTime` del módulo 46) reinicia la espera con cada evento y dispara cuando hay silencio; aquí la ventana la fija el primer evento y la *task* sale a los N segundos aunque sigan llegando. Para esto es lo correcto: con una importación de 20 000 filas, un *debounce* de verdad podría no disparar hasta el final. La diferencia se pregunta en entrevistas:

```python
# core/agrupar.py
import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def agrupar(clave: str, segundos: int, tarea, *args) -> bool:
    """*Throttle* entre procesos, con ejecución al final de la ventana (*trailing*): encola `tarea` dentro de
    `segundos`, salvo que ya haya una pendiente.

    Borrar 500 movimientos emite 500 post_delete; sin agrupar serían 500 tareas idénticas.
    `cache.add` solo escribe si la clave no existe y es atómico en Redis: el primero gana y el resto
    se descarta. Como la tarea se ejecuta al final de la ventana, ve también los cambios de los demás.
    No es un *debounce* (`debounceTime`, módulo 46): ese reinicia la espera con cada evento, y una importación de
    20 000 filas podría no disparar hasta el final. Aquí la ventana la fija el primer evento.
    """
    if not settings.AGRUPAR_TAREAS:  # E2E (Celery "eager"): ver config/settings/e2e.py
        tarea.apply_async(args)
        return True
    try:
        if not cache.add(f"agrupar:{clave}", 1, timeout=segundos):
            return False
    except Exception:  # Redis caído: el aviso se pierde (es un refresco), la operación que avisa no
        logger.exception("No se pudo agrupar %s", clave)
        return False
    try:
        tarea.apply_async(args, countdown=segundos)
    except Exception:  # el broker no responde: sin borrar la clave, la ventana descartaría los demás avisos
        logger.exception("No se pudo encolar %s", clave)
        cache.delete(f"agrupar:{clave}")
        return False
    return True
```

En `config/settings/base.py`, `AGRUPAR_TAREAS = True`. Solo los E2E lo apagan (módulo 82): allí Celery es *eager*, sin `countdown`, y la *task* se ejecutaría al **principio** de la ventana, descartando lo que cambie después.

El primer *signal* de la ventana gana (`cache.add` solo escribe si la clave no existe, y en Redis es atómico) y encola la *task* **con retraso** (`countdown`); los demás se descartan. Como la *task* se ejecuta al final de la ventana, lee la base de datos con todos los cambios ya confirmados.

Con `agrupar("presupuestos:3:2026-10", 10, …)` y una importación que cambia 500 movimientos de octubre:

| Momento | Qué pasa |
|---|---|
| t = 0 s | primer cambio: `cache.add` escribe la clave → *task* encolada con `countdown=10` |
| t = 0-9 s | 499 cambios más: `cache.add` devuelve `False` → nada |
| t = 10 s | la clave caduca y la *task* se ejecuta: lee la base de datos con los 500 cambios |
| t = 11 s | otro cambio: ventana nueva |

Con un *debounce* de 10 s, si llegara un cambio cada 5 s, la *task* no saldría nunca.

**Y si Redis o RabbitMQ no responden.** `agrupar` habla con los dos, y lo llaman *receivers* de `movimientos_cambiados`, que se emite en `on_commit`, cuando el movimiento **ya está guardado**. Con `send()`, la excepción de un *receiver* sube por el `on_commit` hasta la *view*: la API respondería 500 con el movimiento guardado, el usuario reintentaría y lo duplicaría. Y `send()` corta en el primer *receiver* que falla: los siguientes (invalidar el *dashboard*, módulo 77) no se ejecutarían. Dos defensas:

- **Los *signals* de aviso se envían con `send_robust()`**, que llama a todos los *receivers* aunque alguno falle, registra cada error en el *log* y devuelve las excepciones en vez de lanzarlas. Los que forman parte de la operación siguen con `send()`:

  | *Signal* | Cuándo se envía | Método | Si un *receiver* falla… |
  |---|---|---|---|
  | `movimientos_cambiados`, `categorias_cambiadas`, `ticket_terminado`, las de importaciones, `informe_generado` (módulo 78) | en `on_commit`: lo que avisan ya está guardado | `send_robust()` | se registra el error y los demás *receivers* se ejecutan; la respuesta no cambia |
  | `hogar_creado` | dentro de la transacción que crea el hogar | `send()` | la excepción deshace la transacción: sin categorías por defecto no hay hogar (módulo 72) |
  | `presupuesto_superado` | dentro de la transacción que marca la alerta (más abajo) | `send()` | la excepción deshace la marca, y el reintento de la tarea vuelve a avisar |

  La regla: si el *signal* avisa de algo que ya ha pasado, `send_robust()`; si forma parte de lo que está pasando, `send()`. Si vienes del módulo 75, las llamadas de `importaciones/services.py` ya usan `send_robust()`.
- **`agrupar` no lanza**: si Redis no responde, el aviso se pierde (es un refresco: el siguiente cambio lo arregla) y lo dice el *log*. Si el *broker* no responde, además borra su clave: si no, durante la ventana se descartarían los demás avisos sin ninguna *task* encolada.

### Comprobar presupuestos

La *query* de "lo gastado" del módulo 73 pasa a un *QuerySet* reutilizable, porque ahora la necesitan la API y las alertas:

```python
# finanzas/querysets.py
class PresupuestoQuerySet(models.QuerySet):
    def con_gastado(self):
        """Anota `gastado`: lo gastado (negativo) en el mes del presupuesto, en su categoría y subcategorías.

        Una Subquery correlacionada (módulo 07): una sola consulta para todos los presupuestos.
        """
        from .models import Movimiento

        gastado = (
            Movimiento.objects.gastos()
            .filter(hogar=OuterRef("hogar"))
            .filter(Q(categoria=OuterRef("categoria")) | Q(categoria__padre=OuterRef("categoria")))
            # Rango, no TruncMonth("fecha") = mes: una función sobre la columna impide usar el índice y
            # PostgreSQL leería TODOS los movimientos del hogar por cada presupuesto (medido en el módulo 77)
            .filter(fecha__gte=OuterRef("mes"), fecha__lt=MesSiguiente(OuterRef("mes")))
            .values("hogar")
            .annotate(t=Sum("importe"))
            .values("t")
        )
        return self.annotate(gastado=Coalesce(Subquery(gastado), Value(0), output_field=DecimalField()))
```

```python
# finanzas/models.py (Presupuesto)
    objects = PresupuestoQuerySet.as_manager()

# finanzas/api/views.py (PresupuestoViewSet.get_queryset)
        return qs.con_gastado().order_by("categoria__orden")
```

```python
# finanzas/services/presupuestos.py
from django.db import transaction
from django.dispatch import Signal

from ..models import Presupuesto

# Argumentos: presupuesto (anotado con `gastado`). Lo escuchan las notificaciones (módulo 76).
presupuesto_superado = Signal()


def comprobar_presupuestos(hogar_id: int, meses) -> list[Presupuesto]:
    """Detecta los presupuestos que acaban de superarse (y rearma los que han vuelto a estar por debajo).

    Una consulta para todos los presupuestos de esos meses (`con_gastado`, Subquery) y un UPDATE
    condicional por cambio: si dos tareas comprueban a la vez, solo una ve la fila "sin avisar" y avisa.
    """
    superados = []
    for p in Presupuesto.objects.filter(hogar_id=hogar_id, mes__in=meses).con_gastado().select_related("categoria"):
        superado = abs(p.gastado) >= p.importe
        if superado == p.alerta_enviada:
            continue
        # El UPDATE y el aviso, en la misma transacción (la Notificacion es una fila): si el receiver falla, la marca
        # se deshace y el reintento de la tarea avisa. Sin ella, la alerta quedaría "enviada" sin haberse enviado
        with transaction.atomic():
            cambiado = Presupuesto.objects.filter(pk=p.pk, alerta_enviada=not superado).update(alerta_enviada=superado)
            if cambiado and superado:
                superados.append(p)
                presupuesto_superado.send(sender=Presupuesto, presupuesto=p)
    return superados
```

```python
# finanzas/tasks.py
from datetime import date

from celery import shared_task

from .services.presupuestos import comprobar_presupuestos


@shared_task(acks_late=True, ignore_result=True)
def comprobar_presupuestos_tarea(hogar_id: int, meses: list[str]) -> None:
    comprobar_presupuestos(hogar_id, [date.fromisoformat(m) for m in meses])
```

- **Una alerta por superación, no por gasto**: `alerta_enviada` (que ya estaba en el *model* del módulo 72) se pone a `True` al avisar y vuelve a `False` si lo gastado baja del límite (un gasto borrado o recategorizado), de modo que si se vuelve a superar se avisa otra vez.
- **El `UPDATE` condicional es el *lock***: `filter(pk=…, alerta_enviada=False).update(alerta_enviada=True)` devuelve 1 solo a la primera *task* que llega. Dos *workers* comprobando a la vez nunca envían dos avisos.

  Los cuatro casos de cada presupuesto:

  | ¿Superado ahora? | `alerta_enviada` | Qué se hace |
  |---|---|---|
  | No | `False` | nada (`continue`) |
  | Sí | `True` | nada: ya se avisó |
  | Sí | `False` | `UPDATE … WHERE alerta_enviada = false`; si cambia 1 fila, avisa |
  | No | `True` | `UPDATE … WHERE alerta_enviada = true`: se rearma, sin avisar |

  El `WHERE` lleva el valor contrario al que se va a escribir: solo "gana" la *task* que de verdad lo cambia.
- **Y va en la misma transacción que el aviso.** El *receiver* guarda la `Notificacion` (una fila) y deja el *push* y el email para `on_commit`. Si la marca se confirmara sola y el *receiver* fallara después (la base de datos, un *worker* que muere entre las dos líneas), el reintento de la *task* vería `alerta_enviada=True` y no avisaría nunca: *at-most-once*, una alerta perdida hasta que el gasto bajara y volviera a subir. Con el `transaction.atomic()`, si el aviso falla se deshace también la marca y el reintento avisa: ni dos avisos ni ninguno. El *push* y el email siguen siendo "como mucho una vez" (salen tras confirmar), y es lo que se quiere: un correo repetido molesta más que uno que no llega a tiempo.
- **`finanzas` no conoce las notificaciones**: emite `presupuesto_superado` y sigue. El *signal* se define en `services/presupuestos.py`, junto al único código que lo emite, y los *receivers* lo importan de ahí.

## 7. Los *receivers*: del dominio a las personas

```python
# notificaciones/receivers.py
"""Traduce lo que pasa en el dominio (signals de las demás apps) en avisos para las personas.

Las demás apps no saben que existen las notificaciones: solo emiten señales (módulo 15).
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from core.agrupar import agrupar
from finanzas.services.presupuestos import presupuesto_superado
from finanzas.signals import categorias_cambiadas, movimientos_cambiados
from hogares.models import Membresia
from importaciones.models import Importacion
from importaciones.signals import importacion_analizada, importacion_progreso, importacion_terminada
from tickets.models import Ticket
from tickets.signals import ticket_terminado
from usuarios.signals import sesiones_revocadas

from .models import Notificacion
from .services import avisar_cambio_de_grupos, cerrar_sockets, emitir_a_hogar, notificar

T = Notificacion.Tipo

# ── Tickets ──
TEXTOS_TICKET = {
    Ticket.Estado.PROCESADO: (
        T.TICKET_PROCESADO,
        _("Ticket de %(comercio)s procesado"),
        _("Se ha creado un gasto de %(total)s €."),
    ),
    Ticket.Estado.REVISAR: (
        T.TICKET_REVISAR,
        _("Revisa el ticket de %(comercio)s"),
        _("Hay datos que no se han podido confirmar."),
    ),
    Ticket.Estado.ERROR: (
        T.TICKET_ERROR,
        _("No se ha podido procesar un ticket"),
        _("Puedes reprocesarlo o introducir los datos a mano."),
    ),
}


@receiver(ticket_terminado, dispatch_uid="notif_ticket_terminado")
def al_terminar_ticket(sender, ticket, **kwargs):
    emitir_a_hogar(ticket.hogar_id, "tickets_cambiados", {"id": ticket.pk, "estado": ticket.estado})
    if ticket.subido_por is None or ticket.estado not in TEXTOS_TICKET:
        return
    tipo, titulo, mensaje = TEXTOS_TICKET[ticket.estado]
    notificar(
        [ticket.subido_por],
        tipo=tipo,
        titulo=titulo,
        mensaje=mensaje,
        contexto={
            "comercio": ticket.datos_ia.get("comercio") or ticket.nombre_original,
            "total": ticket.datos_ia.get("total") or "—",
        },
        hogar=ticket.hogar,
        enlace=f"/hogares/{ticket.hogar_id}/tickets/{ticket.pk}",
    )


# ── Importaciones ──
def _enlace(imp: Importacion) -> str:
    return f"/hogares/{imp.hogar_id}/importaciones/{imp.pk}"


@receiver(importacion_analizada, dispatch_uid="notif_importacion_analizada")
def al_analizar(sender, importacion, **kwargs):
    emitir_a_hogar(importacion.hogar_id, "importaciones_cambiadas", {"id": importacion.pk})
    if importacion.subido_por:
        notificar(
            [importacion.subido_por],
            tipo=T.IMPORTACION_LISTA,
            titulo=_("%(archivo)s está listo para revisar"),
            mensaje=_("%(filas)s movimientos leídos; %(duplicadas)s ya existían."),
            contexto={
                "archivo": importacion.nombre_original,
                "filas": importacion.total_filas,
                "duplicadas": importacion.duplicados,
            },
            hogar=importacion.hogar,
            enlace=_enlace(importacion),
        )


@receiver(importacion_progreso, dispatch_uid="notif_importacion_progreso")
def al_progresar(sender, importacion, **kwargs):
    # efímero: no se guarda, solo mueve la barra de progreso de quien esté mirando
    emitir_a_hogar(
        importacion.hogar_id, "importacion_progreso", {"id": importacion.pk, "progreso": importacion.progreso}
    )


@receiver(importacion_terminada, dispatch_uid="notif_importacion_terminada")
def al_terminar_importacion(sender, importacion, **kwargs):
    emitir_a_hogar(importacion.hogar_id, "importaciones_cambiadas", {"id": importacion.pk})
    if not importacion.subido_por:
        return
    if importacion.estado == Importacion.Estado.COMPLETADA:
        tipo, titulo = T.IMPORTACION_COMPLETADA, _("Importación de %(archivo)s completada")
        mensaje = _("%(creados)s movimientos nuevos y %(conciliados)s conciliados con gastos que ya tenías.")
    else:
        # un mensaje fijo y traducible: importacion.error llega en castellano (services.fallar) y va en datos["error"]
        tipo, titulo = T.IMPORTACION_ERROR, _("Error al importar %(archivo)s")
        mensaje = _("No se pudo completar la importación. Ábrela para ver el motivo; puedes deshacerla y repetirla.")
    notificar(
        [importacion.subido_por],
        tipo=tipo,
        titulo=titulo,
        mensaje=mensaje,
        contexto={
            "archivo": importacion.nombre_original,
            "creados": importacion.creados,
            "conciliados": importacion.conciliados,
            "error": importacion.error,
        },
        hogar=importacion.hogar,
        enlace=_enlace(importacion),
    )


# ── Presupuestos y movimientos ──
@receiver(presupuesto_superado, dispatch_uid="notif_presupuesto_superado")
def al_superar_presupuesto(sender, presupuesto, **kwargs):
    p = presupuesto
    miembros = get_user_model().objects.filter(membresias__hogar_id=p.hogar_id, is_active=True)
    notificar(
        miembros,
        tipo=T.PRESUPUESTO_SUPERADO,
        titulo=_("Presupuesto de %(categoria)s superado"),
        mensaje=_("Lleváis %(gastado)s € de %(importe)s € en %(mes)s."),
        contexto={
            "categoria": p.categoria.nombre,
            "gastado": abs(p.gastado),
            "importe": p.importe,
            "mes": f"{p.mes:%m/%Y}",
        },
        hogar=p.hogar,
        enlace=f"/hogares/{p.hogar_id}/presupuestos?mes={p.mes:%Y-%m}",
        email=True,
    )


@receiver(movimientos_cambiados, dispatch_uid="notif_movimientos_cambiados")
def al_cambiar_movimientos(sender, hogar_id, meses, **kwargs):
    from .tasks import emitir_evento_hogar

    agrupar(f"ws-movimientos:{hogar_id}", 2, emitir_evento_hogar, hogar_id, "movimientos_cambiados")


@receiver(categorias_cambiadas, dispatch_uid="notif_categorias_cambiadas")
def al_cambiar_categorias(sender, hogar_id, **kwargs):
    from .tasks import emitir_evento_hogar

    # Una categoría nueva de otro miembro: sin esto, el selector no la tendría hasta el staleTime
    agrupar(f"ws-categorias:{hogar_id}", 2, emitir_evento_hogar, hogar_id, "categorias_cambiadas")


# ── Membresías: los grupos del socket dependen de ellas ──
@receiver(post_save, sender=Membresia, dispatch_uid="notif_membresia_creada")
def al_crear_membresia(sender, instance, created, **kwargs):
    if created:
        transaction.on_commit(lambda: avisar_cambio_de_grupos(instance.usuario_id))


@receiver(post_delete, sender=Membresia, dispatch_uid="notif_membresia_borrada")
def al_borrar_membresia(sender, instance, **kwargs):
    transaction.on_commit(lambda: avisar_cambio_de_grupos(instance.usuario_id))


# ── La sesión ya no vale: el socket, tampoco (§5) ──
@receiver(sesiones_revocadas, dispatch_uid="notif_sesiones_revocadas")
def al_revocar_sesiones(sender, usuario_id, **kwargs):
    cerrar_sockets(usuario_id)  # usuarios la envía al confirmarse el cambio
```

```python
# notificaciones/apps.py
from django.apps import AppConfig


class NotificacionesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "notificaciones"

    def ready(self):
        from . import receivers  # noqa: F401  (registra los receptores, módulo 15)
```

```python
# notificaciones/tasks.py
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.tasks import task
from django.utils import translation
from django.utils.translation import gettext as _

from core.emails import enviar_con_reintentos

from .models import Notificacion
from .services import emitir_a_hogar


@task(queue_name="emails")  # django.tasks (módulo 26): un email sencillo no necesita Celery
def enviar_email_notificacion(notificacion_id: int) -> None:
    n = Notificacion.objects.select_related("usuario").get(pk=notificacion_id)
    with translation.override(n.usuario.idioma):
        cuerpo = f"{n.mensaje}\n\n{_('Ábrelo en la app')}: {settings.FRONTEND_URL}{n.enlace}"
        enviar_con_reintentos(lambda: send_mail(n.titulo, cuerpo, None, [n.usuario.email]))


@shared_task(ignore_result=True)
def emitir_evento_hogar(hogar_id: int, evento: str) -> None:
    """Se encola con `agrupar` (throttle): un aviso por ventana, aunque cambien 500 movimientos."""
    emitir_a_hogar(hogar_id, evento)
```

- **Todas las dependencias apuntan hacia `notificaciones`**: tickets, importaciones y finanzas emiten *signals*; aquí se decide quién se entera y cómo. Para quitar las notificaciones bastaría con sacar la app de `INSTALLED_APPS`.
- **El progreso de una importación no se guarda**: solo interesa a quien está mirando la barra en ese momento.
- **El email del presupuesto usa `django.tasks`** (*queue* `emails`, módulo 26): es una *task* sencilla que no necesita la maquinaria de Celery. En el módulo 78 lo convertiremos en un email con *template* HTML.
- **`django.tasks` no reintenta.** Ni el *framework* ni el *backend* de base de datos de django-tasks-db vuelven a lanzar una tarea que falla: si el SMTP no responde, queda como fallida y ahí se queda. Un fallo pasajero del servidor de correo es lo más normal, así que la propia tarea lo reintenta un par de veces (`core/emails.py`, que usarán también los informes del módulo 78). Si sigue fallando, la tarea queda como `FAILED` en su tabla, a la vista del *backoffice*. Para reintentos de verdad (con espera exponencial, a otro *worker*), Celery y su `autoretry_for`.

```python
# core/emails.py
"""Mandar un email desde una task de django.tasks, con reintentos (módulos 76 y 78).

django.tasks no reintenta una tarea que falla (ni el backend de base de datos de django-tasks-db): si el servidor de
correo no responde, la tarea queda como fallida y nadie la vuelve a lanzar. Un fallo pasajero del SMTP es lo más
normal, así que se reintenta aquí, dentro de la propia tarea, un par de veces y con una espera corta. Si sigue
fallando, la tarea queda como FAILED y se ve en su tabla (el backoffice): para algo más, Celery (autoretry_for).
"""

import logging
import smtplib
import time

logger = logging.getLogger(__name__)


def enviar_con_reintentos(enviar, *, intentos: int = 3, espera: float = 2.0):
    """Llama a `enviar` (el send() del mensaje) hasta `intentos` veces si el servidor de correo falla."""
    for intento in range(1, intentos + 1):
        try:
            return enviar()
        except (smtplib.SMTPException, OSError):
            if intento == intentos:
                raise
            logger.warning("El email ha fallado (intento %s de %s): se reintenta", intento, intentos)
            time.sleep(espera * intento)
```

## 8. API REST

```python
# notificaciones/api/serializers.py
from rest_framework import serializers

from notificaciones.models import Notificacion


class NotificacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notificacion
        fields = ["id", "tipo", "titulo", "mensaje", "enlace", "hogar", "datos", "leida", "creado"]
        read_only_fields = fields


class LeerSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=500)


class TicketWsSerializer(serializers.Serializer):
    ticket = serializers.CharField()
    caduca_en = serializers.IntegerField(help_text="Segundos")
```

```python
# notificaciones/api/views.py
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from core.api.paginacion import PaginacionCursor
from notificaciones import services
from notificaciones.middleware import DURACION_TICKET, crear_ticket
from notificaciones.models import Notificacion

from .serializers import LeerSerializer, NotificacionSerializer, TicketWsSerializer


class PaginacionNotificaciones(PaginacionCursor):
    page_size = 20
    ordering = ("-creado", "-id")


Contador = inline_serializer("Contador", {"no_leidas": serializers.IntegerField()})
Actualizadas = inline_serializer("Actualizadas", {"actualizadas": serializers.IntegerField()})


class NotificacionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Las notificaciones del usuario autenticado (de todos sus hogares). ?leida=false para las pendientes."""

    serializer_class = NotificacionSerializer
    pagination_class = PaginacionNotificaciones
    filterset_fields = ["leida", "tipo", "hogar"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # drf-spectacular genera el esquema sin usuario (módulo 38)
            return Notificacion.objects.none()
        return Notificacion.objects.filter(usuario=self.request.user)

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"])
    def leer(self, request, *args, **kwargs):
        services.marcar_leidas(request.user, [self.get_object().pk])  # get_object: 404 si no es suya
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=LeerSerializer, responses={200: Actualizadas})
    @action(detail=False, methods=["post"], url_path="leer-todas")
    def leer_todas(self, request, *args, **kwargs):
        """Sin `ids`, marca todas; con `ids`, solo esas."""
        datos = LeerSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        return Response({"actualizadas": services.marcar_leidas(request.user, datos.validated_data.get("ids"))})

    @extend_schema(responses={200: Contador})
    @action(detail=False, methods=["get"], url_path="no-leidas", filter_backends=[], pagination_class=None)
    def no_leidas(self, request, *args, **kwargs):
        return Response({"no_leidas": self.get_queryset().filter(leida=False).count()})


class TicketWebSocketView(APIView):
    """Ticket de un solo uso para abrir el WebSocket: el JWT nunca viaja en la URL."""

    @extend_schema(request=None, responses={201: TicketWsSerializer})
    def post(self, request, *args, **kwargs):
        return Response(
            {"ticket": crear_ticket(request.user), "caduca_en": DURACION_TICKET}, status=status.HTTP_201_CREATED
        )
```

```python
# notificaciones/api/urls.py
from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import NotificacionViewSet, TicketWebSocketView

router = DefaultRouter()
router.register("notificaciones", NotificacionViewSet, basename="notificacion")

urlpatterns = [
    path("notificaciones/ws-ticket/", TicketWebSocketView.as_view(), name="ws-ticket"),
    *router.urls,
]
```

```
GET  /api/v1/notificaciones/?leida=false          (cursor: las más recientes primero)
GET  /api/v1/notificaciones/no-leidas/            {"no_leidas": 3}
POST /api/v1/notificaciones/{id}/leer/            204 (404 si no es tuya)
POST /api/v1/notificaciones/leer-todas/           {"ids": [..]} opcional → {"actualizadas": n}
POST /api/v1/notificaciones/ws-ticket/            {"ticket": "…", "caduca_en": 30}
```

> 🔎 **Comprobado:** con `URLPathVersioning` (módulo 32) DRF pasa `version` como argumento de la *view*. Una *action* declarada como `def no_leidas(self, request):` falla con `TypeError: … got an unexpected keyword argument 'version'` (un 500). Declara siempre las *actions* con `*args, **kwargs`.

## 9. Tests

Una *fixture* nueva en el `conftest.py` raíz: con las comprobaciones agrupadas en la *cache*, un test no puede heredar la *cache* del anterior.

```python
# conftest.py
@pytest.fixture(autouse=True)
def cache_limpia():
    """La caché locmem vive mientras dura el proceso: sin esto, un test hereda la del anterior (módulo 31)."""
    cache.clear()
    yield
    cache.clear()
```

```python
# notificaciones/tests/test_websocket.py
import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from config.asgi import application
from conftest import HogarFactory, MembresiaFactory, UsuarioFactory
from notificaciones import grupos
from notificaciones.middleware import crear_ticket

pytestmark = [pytest.mark.asyncio, pytest.mark.django_db(transaction=True)]
ORIGEN = [(b"origin", b"http://testserver")]


async def conectar(usuario=None, ticket=None):
    if usuario is not None:
        ticket = await sync_to_async(crear_ticket)(usuario)
    ws = WebsocketCommunicator(application, f"/ws/notificaciones/?ticket={ticket or ''}", headers=ORIGEN)
    conectado, codigo = await ws.connect()
    return ws, conectado, codigo


async def test_sin_ticket_o_con_ticket_usado_se_rechaza():
    usuario = await sync_to_async(UsuarioFactory)()
    ticket = await sync_to_async(crear_ticket)(usuario)

    ws, _, _ = await conectar(ticket="inventado")
    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}

    ws, conectado, _ = await conectar(ticket=ticket)
    assert conectado
    assert await ws.receive_json_from() == {"tipo": "conectado", "no_leidas": 0}
    await ws.disconnect()

    ws, _, _ = await conectar(ticket=ticket)  # un solo uso
    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}


async def test_origen_no_permitido_se_rechaza():
    usuario = await sync_to_async(UsuarioFactory)()
    ticket = await sync_to_async(crear_ticket)(usuario)
    ws = WebsocketCommunicator(
        application, f"/ws/notificaciones/?ticket={ticket}", headers=[(b"origin", b"https://malo.example")]
    )
    conectado, _ = await ws.connect()
    assert not conectado


async def test_recibe_lo_suyo_y_lo_de_sus_hogares_pero_no_lo_ajeno():
    m = await sync_to_async(MembresiaFactory)()
    otro_hogar = await sync_to_async(HogarFactory)()
    ws, conectado, _ = await conectar(m.usuario)
    assert conectado
    await ws.receive_json_from()  # conectado
    capa = get_channel_layer()

    await capa.group_send(
        grupos.de_hogar(otro_hogar.pk), {"type": "hogar.evento", "evento": "x", "hogar": 0, "datos": {}}
    )
    await capa.group_send(
        grupos.de_hogar(m.hogar_id),
        {"type": "hogar.evento", "evento": "movimientos_cambiados", "hogar": m.hogar_id, "datos": {}},
    )
    await capa.group_send(grupos.de_usuario(m.usuario_id), {"type": "notificacion.nueva", "datos": {"id": 1}})

    assert await ws.receive_json_from() == {
        "tipo": "evento",
        "evento": "movimientos_cambiados",
        "hogar": m.hogar_id,
        "datos": {},
    }
    assert await ws.receive_json_from() == {"tipo": "notificacion", "datos": {"id": 1}}
    assert await ws.receive_nothing()  # el evento del otro hogar nunca llegó
    await ws.disconnect()


async def test_si_le_quitan_de_un_hogar_se_cierra_para_reconectar():
    m = await sync_to_async(MembresiaFactory)()
    ws, _, _ = await conectar(m.usuario)
    await ws.receive_json_from()

    await sync_to_async(m.delete)()  # post_delete → on_commit (autocommit: inmediato) → grupos.cambiados

    salida = await ws.receive_output()
    assert salida == {"type": "websocket.close", "code": 4000}


def _desactivar(usuario):
    from rest_framework.test import APIClient

    soporte = APIClient()
    soporte.force_authenticate(UsuarioFactory(is_staff=True, is_superuser=True))
    return soporte.patch(f"/api/v1/backoffice/usuarios/{usuario.pk}/", {"is_active": False}).status_code


def _cambiar_password(usuario):
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(usuario)
    datos = {"actual": "clave-segura-123", "nueva": "otra-clave-larga-99"}
    return c.post("/api/v1/auth/cambiar-password/", datos).status_code


@pytest.mark.parametrize("revocar", [_desactivar, _cambiar_password])
async def test_desactivar_la_cuenta_o_cambiar_la_contrasena_cierra_el_socket(revocar):
    """El ticket autentica la apertura; después el socket no vuelve a preguntar. Sin esto, un usuario desactivado
    seguiría recibiendo los avisos de sus hogares hasta cerrar la pestaña."""
    usuario = await sync_to_async(UsuarioFactory)()
    ws, conectado, _ = await conectar(usuario)
    assert conectado
    await ws.receive_json_from()

    assert await sync_to_async(revocar)(usuario) in (200, 204)

    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}


async def test_ping_y_lo_que_no_es_un_objeto_json_cierra_con_1003():
    """Lo que no es un objeto JSON en texto cierra con 1003. Sin el receive() propio, la excepción tumbaba el
    consumer y dejaba un traceback en el log por cada mensaje."""
    usuario = await sync_to_async(UsuarioFactory)()
    for basura in ({"text_data": "no es json"}, {"text_data": "[1, 2]"}, {"bytes_data": b"\x00"}):
        ws, conectado, _ = await conectar(usuario)
        assert conectado
        await ws.receive_json_from()  # conectado
        await ws.send_json_to({"accion": "ping"})
        assert await ws.receive_json_from() == {"tipo": "pong"}
        await ws.send_to(**basura)
        assert await ws.receive_output() == {"type": "websocket.close", "code": 1003}
```

Y `core/tests/test_agrupar_y_emails.py`: `agrupar` con el *broker* caído (no lanza y borra su clave) y con Redis caído, un *receiver* de `movimientos_cambiados` que falla sin convertir en un 500 la creación del movimiento (con el *receiver* del *dashboard*, cuando llega en el módulo 77), y los reintentos del email. El primero, que enseña la segunda defensa de `agrupar` (§6):

```python
# core/tests/test_agrupar_y_emails.py (extracto)
import pytest

from core.agrupar import agrupar


class Tarea:
    def __init__(self, falla=False):
        self.falla, self.llamadas = falla, 0

    def apply_async(self, args, countdown=None):
        self.llamadas += 1
        if self.falla:
            raise ConnectionRefusedError("el broker no responde")


@pytest.fixture
def agrupando(settings):
    settings.AGRUPAR_TAREAS = True


def test_con_el_broker_caido_no_lanza_y_no_se_queda_la_ventana(agrupando):
    assert agrupar("x", 5, Tarea(falla=True), 1) is False
    tarea = Tarea()
    assert agrupar("x", 5, tarea, 1) is True and tarea.llamadas == 1  # la clave se borró: el siguiente, encola
```

El archivo completo está en el repositorio; cópialo cuando termines el módulo 77, porque uno de sus tests usa el *receiver* del *dashboard*.

```python
# notificaciones/tests/test_avisos.py
from datetime import date
from decimal import Decimal

import pytest
from django.core import mail
from django.core.cache import cache

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory, UsuarioFactory
from finanzas.models import Movimiento, Presupuesto
from finanzas.services.presupuestos import comprobar_presupuestos
from finanzas.signals import movimientos_cambiados
from importaciones.models import Importacion
from importaciones.signals import importacion_terminada
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
T = Notificacion.Tipo
HOY = date(2026, 10, 15)


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    super_ = CategoriaFactory(hogar=hogar, nombre="Súper")
    return hogar, roles, cuenta, super_


def gastar(cliente, roles, hogar, cuenta, categoria, importe, capturar):
    with capturar(execute=True):
        r = cliente(roles["miembro"]).post(
            f"/api/v1/hogares/{hogar.pk}/movimientos/",
            {"fecha": HOY, "importe": importe, "concepto": "Compra", "cuenta": cuenta.pk, "categoria": categoria.pk},
        )
    assert r.status_code == 201, r.data
    cache.clear()  # las comprobaciones se agrupan 10 s (core/agrupar.py); en el test, cada paso es otra "ventana"
    return r.data["id"]


def test_superar_un_presupuesto_avisa_una_vez_a_todo_el_hogar(
    escenario, cliente, django_capture_on_commit_callbacks, time_machine
):
    time_machine.move_to(HOY)
    hogar, roles, cuenta, super_ = escenario
    hija = CategoriaFactory(hogar=hogar, nombre="Fruta", padre=super_)
    Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))

    gastar(cliente, roles, hogar, cuenta, super_, "-70.00", django_capture_on_commit_callbacks)
    assert not Notificacion.objects.exists()

    gastar(cliente, roles, hogar, cuenta, hija, "-40.00", django_capture_on_commit_callbacks)  # cuenta la subcategoría

    avisos = Notificacion.objects.filter(tipo=T.PRESUPUESTO_SUPERADO)
    assert {n.usuario for n in avisos} == {roles["admin"], roles["miembro"], roles["lector"]}
    assert avisos[0].titulo == "Presupuesto de Súper superado"
    assert avisos[0].mensaje == "Lleváis 110.00 € de 100.00 € en 10/2026."
    assert len(mail.outbox) == 3 and mail.outbox[0].subject == "Presupuesto de Súper superado"

    gastar(cliente, roles, hogar, cuenta, super_, "-5.00", django_capture_on_commit_callbacks)
    assert avisos.count() == 3  # ya avisado: no se repite


def test_al_volver_por_debajo_la_alerta_se_rearma(escenario):
    hogar, _, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
    gasto = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
    meses = [date(2026, 10, 1)]

    assert comprobar_presupuestos(hogar.pk, meses) == [p]
    assert comprobar_presupuestos(hogar.pk, meses) == []  # una segunda comprobación no vuelve a avisar
    gasto.delete()
    comprobar_presupuestos(hogar.pk, meses)
    p.refresh_from_db()
    assert p.alerta_enviada is False


def test_si_el_aviso_falla_la_alerta_no_queda_marcada_y_el_reintento_avisa(escenario, monkeypatch):
    # El UPDATE y el aviso van en la misma transacción: sin ella, la marca quedaba en True y la alerta se perdía
    from finanzas.services import presupuestos

    hogar, _, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
    MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
    meses = [date(2026, 10, 1)]

    def falla(**kwargs):
        raise RuntimeError("la base de datos, al guardar la notificación")

    monkeypatch.setattr(presupuestos.presupuesto_superado, "send", falla)
    with pytest.raises(RuntimeError):
        comprobar_presupuestos(hogar.pk, meses)
    p.refresh_from_db()
    assert p.alerta_enviada is False
    monkeypatch.undo()
    assert comprobar_presupuestos(hogar.pk, meses) == [p]  # el reintento de la tarea sí avisa


def test_recategorizar_en_bloque_tambien_avisa(escenario, cliente, django_capture_on_commit_callbacks):
    hogar, roles, cuenta, super_ = escenario
    movs = MovimientoFactory.create_batch(3, cuenta=cuenta, fecha=date(2026, 9, 10))
    recibidos = []
    movimientos_cambiados.connect(lambda **kw: recibidos.append(kw), weak=False, dispatch_uid="t")
    try:
        with django_capture_on_commit_callbacks(execute=True):
            cliente(roles["miembro"]).post(
                f"/api/v1/hogares/{hogar.pk}/movimientos/recategorizar/",
                {"ids": [m.pk for m in movs], "categoria": super_.pk},
            )
    finally:
        movimientos_cambiados.disconnect(dispatch_uid="t")
    assert recibidos[-1]["meses"] == {date(2026, 9, 1)}


def test_cambiar_la_fecha_a_otro_mes_rearma_la_alerta_del_mes_de_antes(
    escenario, cliente, django_capture_on_commit_callbacks
):
    hogar, roles, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
    gasto = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
    comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)])  # octubre: superado y avisado
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["miembro"]).patch(
            f"/api/v1/hogares/{hogar.pk}/movimientos/{gasto.pk}/",
            {"fecha": "2026-09-28"},
            headers={"If-Match": f'"{gasto.version}"'},
        )
    assert r.status_code == 200
    p.refresh_from_db()
    assert p.alerta_enviada is False  # octubre ya no está superado: si se vuelve a superar, se avisará otra vez


def test_cualquier_save_avisa_tambien_del_mes_de_antes(escenario, django_capture_on_commit_callbacks):
    hogar, _, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
    m = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
    comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)])
    m = Movimiento.objects.get(pk=m.pk)  # cargado desde la BD: from_db guarda la fecha
    m.fecha = date(2026, 9, 28)
    with django_capture_on_commit_callbacks(execute=True):
        m.save()  # sin pasar por la API (backoffice, un comando…): el receiver avisa de AMBOS meses
    p.refresh_from_db()
    assert p.alerta_enviada is False


@pytest.fixture
def senales():
    recibidas = []

    def receptor(sender, hogar_id, meses, **kwargs):
        recibidas.append(meses)

    movimientos_cambiados.connect(receptor, dispatch_uid="test-meses")
    yield recibidas
    movimientos_cambiados.disconnect(dispatch_uid="test-meses")


def test_dos_saves_seguidos_y_carga_sin_fecha(escenario, senales, django_capture_on_commit_callbacks):
    hogar, _, cuenta, _ = escenario
    octubre, septiembre = date(2026, 10, 1), date(2026, 9, 1)
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 3))
    m = Movimiento.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        m.fecha = date(2026, 9, 1)
        m.save()
        m.notas = "solo cambian las notas"
        m.save()  # ya no es octubre: solo septiembre
    assert senales[-2:] == [{octubre, septiembre}, {septiembre}]
    sin_fecha = Movimiento.objects.only("id", "hogar", "notas").get()
    assert sin_fecha.meses_afectados() == {septiembre}  # la fecha diferida se carga al pedirla; no rompe


def test_borrar_una_subcategoria_rearma_la_alerta_de_la_madre(escenario, cliente, django_capture_on_commit_callbacks):
    hogar, roles, cuenta, super_ = escenario
    fruta = CategoriaFactory(hogar=hogar, nombre="Fruta", padre=super_)
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
    MovimientoFactory(cuenta=cuenta, categoria=fruta, fecha=HOY, importe=Decimal("-150"))
    assert comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)]) == [p]  # Súper, superado por su subcategoría
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["admin"]).delete(f"/api/v1/hogares/{hogar.pk}/categorias/{fruta.pk}/")
    assert r.status_code == 204
    p.refresh_from_db()
    assert p.alerta_enviada is False  # el gasto se queda sin categoría (SET_NULL): Súper ya no está superado


def test_api_de_notificaciones(cliente):
    yo, otro = UsuarioFactory(), UsuarioFactory()
    mias = [Notificacion.objects.create(usuario=yo, tipo=T.TICKET_PROCESADO, titulo=f"n{i}") for i in range(3)]
    ajena = Notificacion.objects.create(usuario=otro, tipo=T.TICKET_PROCESADO, titulo="ajena")
    c = cliente(yo)

    assert [n["titulo"] for n in c.get("/api/v1/notificaciones/").data["results"]] == ["n2", "n1", "n0"]
    assert c.get("/api/v1/notificaciones/no-leidas/").data == {"no_leidas": 3}
    assert c.post(f"/api/v1/notificaciones/{mias[0].pk}/leer/").status_code == 204
    assert c.post(f"/api/v1/notificaciones/{ajena.pk}/leer/").status_code == 404
    assert c.get("/api/v1/notificaciones/", {"leida": "false"}).data["results"][-1]["titulo"] == "n1"
    assert c.post("/api/v1/notificaciones/leer-todas/", {}).data == {"actualizadas": 2}
    assert c.get("/api/v1/notificaciones/no-leidas/").data == {"no_leidas": 0}
    ajena.refresh_from_db()
    assert ajena.leida is False


def test_ticket_websocket_requiere_sesion(api, cliente):
    assert api.post("/api/v1/notificaciones/ws-ticket/").status_code == 401
    r = cliente(UsuarioFactory()).post("/api/v1/notificaciones/ws-ticket/")
    assert r.status_code == 201 and len(r.data["ticket"]) >= 40 and r.data["caduca_en"] == 30


def test_la_notificacion_de_una_importacion_fallida_es_un_texto_fijo_y_el_motivo_va_en_datos(hogar_con_roles):
    """El mensaje se traduce al idioma de quien la recibe; el motivo (en castellano, de fallar) no: va en datos."""
    hogar, roles = hogar_con_roles
    imp = Importacion.objects.create(
        hogar=hogar,
        cuenta=CuentaFactory(hogar=hogar),
        archivo="importaciones/x.csv",
        nombre_original="octubre.csv",
        formato="csv",
        huella_archivo="f" * 64,
        subido_por=roles["miembro"],
        estado=Importacion.Estado.ERROR,
        error="No se encuentran las columnas de fecha, concepto e importe.",
    )
    importacion_terminada.send(sender=Importacion, importacion=imp)
    n = Notificacion.objects.get(usuario=roles["miembro"], tipo=T.IMPORTACION_ERROR)
    assert n.titulo == "Error al importar octubre.csv"
    assert n.mensaje.startswith("No se pudo completar la importación") and "columnas" not in n.mensaje
    assert n.datos["error"] == imp.error
```

```bash
uv run pytest notificaciones -q
uv run pytest -q
# todos en verde, 0 failed
```

> 🔎 **Comprobado:** `AllowedHostsOriginValidator` lee `ALLOWED_HOSTS` **al importar `config/asgi.py`**, que en los tests ocurre al recoger los módulos, antes de que pytest-django añada `testserver`. Con `ALLOWED_HOSTS` vacío todas las conexiones se rechazan por origen. Por eso `config/settings/test.py` fija `ALLOWED_HOSTS = ["testserver", "localhost"]`. Y ojo: sin *header* `Origin` el *validator* también rechaza, así que un test de "rechaza al anónimo" sin `Origin` pasa… por el motivo equivocado.

## 10. Pruébalo a mano

Tres terminales, desde `backend/`:

```bash
uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000   # ASGI: HTTP y WebSockets
uv run celery -A config worker -l info -Q default,ocr   # agrupar, presupuestos, tickets…
uv run python manage.py db_worker --queue-name "*"     # django.tasks: los emails
```

En la consola del navegador (con un *access token* de `/auth/login/`):

```js
const { ticket } = await fetch('/api/v1/notificaciones/ws-ticket/', {
  method: 'POST', headers: { Authorization: `Bearer ${access}` },
}).then((r) => r.json());
const ws = new WebSocket(`ws://localhost:8000/ws/notificaciones/?ticket=${ticket}`);
ws.onmessage = (e) => console.log(JSON.parse(e.data));     // {tipo: "conectado", no_leidas: 0}
ws.onclose = (e) => console.log('cerrado', e.code);          // 4401: pide otro ticket · 4000: reconecta
```

Sube un ticket o crea gastos hasta superar un presupuesto y mira llegar los mensajes. La alerta tarda unos 10 s (la ventana de `agrupar`) y el "refresca" de movimientos, unos 2 s.

> 🔎 **Comprobado de punta a punta** con uvicorn y la *channel layer* de Redis: `conectado` → la notificación creada con `notificar()` desde otro proceso llega al instante → `ping`/`pong` → reutilizar el mismo ticket se cierra con `4401`.

---

## ✅ Resultado de la fase

Notificaciones persistentes, traducidas y en *real-time*; eventos de hogar para refrescar pantallas; alertas de presupuesto exactas (una por superación: sin duplicados entre *workers*, y sin perderse si el aviso falla, porque la marca y la notificación van en la misma transacción) y por email; WebSocket autenticado sin exponer el JWT; y una arquitectura en la que el dominio solo emite *signals*.

## 🏋️ Ejercicio

1. **Preferencias**: añade a `Usuario` qué tipos de notificación quiere recibir por email y respétalo en `notificar`.
2. **Aviso al 80 %**: además de "superado", avisa una vez al pasar del 80 % del presupuesto (otro campo como `alerta_enviada`, misma técnica de `UPDATE` condicional).
3. **Limpieza**: una *periodic task* que borre las notificaciones leídas de más de 90 días (con `bulk` y sin cargar objetos en memoria).
4. **Un aviso por ventana**: deshacer una importación borra cientos de movimientos de golpe, y cada `post_delete` emite `movimientos_cambiados`. Demuestra con tests que `agrupar` (§6) encola **una** comprobación de presupuestos por mes, no una por movimiento, y que, pasada la ventana de 10 s, un cambio nuevo vuelve a encolarla. Sin Redis ni esperas reales.

<details>
<summary>Solución</summary>

**1. Preferencias.** Una lista negra (*denylist*) en `Usuario`: lo que **no** quiere por email. Así, un tipo de aviso nuevo llega por defecto y nadie tiene que migrar las preferencias de todos.

```python
# usuarios/models.py (+ makemigrations)
    # Tipos de notificación que NO quiere recibir por email (lista negra: un tipo nuevo llega por defecto).
    # Los valores son Notificacion.Tipo; se validan en la API de notificaciones, no aquí, para que
    # `usuarios` no dependa de `notificaciones`.
    emails_desactivados = ArrayField(models.CharField(max_length=30), default=list, blank=True)
```

```python
# notificaciones/services.py — en _al_confirmar() de notificar()
        if email:
            from .tasks import enviar_email_notificacion

            for n in nuevas:
                if n.tipo not in n.usuario.emails_desactivados:  # la campana siempre; el email, si lo quiere
                    enviar_email_notificacion.enqueue(n.pk)
```

La API vive en `notificaciones`, que es quien conoce los tipos. Así la dependencia va en el sentido de siempre (`notificaciones` → `usuarios`):

```python
# notificaciones/api/serializers.py
class PreferenciasSerializer(serializers.Serializer):
    emails_desactivados = serializers.ListField(
        child=serializers.ChoiceField(choices=Notificacion.Tipo.choices), allow_empty=True, max_length=50
    )

    def validate_emails_desactivados(self, tipos):
        return sorted(set(tipos))

# notificaciones/api/views.py — NotificacionViewSet
    @extend_schema(methods=["GET"], responses={200: PreferenciasSerializer})
    @extend_schema(methods=["PUT"], request=PreferenciasSerializer, responses={200: PreferenciasSerializer})
    @action(detail=False, methods=["get", "put"], filter_backends=[], pagination_class=None)
    def preferencias(self, request, *args, **kwargs):
        """Qué tipos NO quiero recibir por email. La notificación en la app llega siempre."""
        if request.method == "PUT":
            datos = PreferenciasSerializer(data=request.data)
            datos.is_valid(raise_exception=True)
            request.user.emails_desactivados = datos.validated_data["emails_desactivados"]
            request.user.save(update_fields=["emails_desactivados"])
        return Response({"emails_desactivados": request.user.emails_desactivados})
```

> ⚠️ Al usar `Notificacion.Tipo` en un segundo *serializer*, drf-spectacular avisa de que el mismo conjunto de opciones tiene dos nombres, y `--fail-on-warn` rompe el CI. La solución es una entrada más en `ENUM_NAME_OVERRIDES`: `"TipoNotificacionEnum": "notificaciones.models.Notificacion.Tipo"`.

**2. Aviso al 80 %.** `aviso_enviado` en `Presupuesto` (otra *migration*) y la comprobación generalizada a dos campos con el mismo `UPDATE` condicional:

```python
# finanzas/services/presupuestos.py
# Mismos argumentos. Se emite al pasar del 80 % sin llegar al 100 % (si salta de golpe, solo "superado").
presupuesto_casi_agotado = Signal()

UMBRAL_AVISO = Decimal("0.8")


def comprobar_presupuestos(hogar_id: int, meses) -> list[Presupuesto]:
    """Detecta los presupuestos que acaban de superarse (y rearma los que han vuelto a estar por debajo).

    Una consulta para todos los presupuestos de esos meses (`con_gastado`, Subquery) y un UPDATE
    condicional por cambio: si dos tareas comprueban a la vez, solo una ve la fila "sin avisar" y avisa.
    """
    superados = []
    for p in Presupuesto.objects.filter(hogar_id=hogar_id, mes__in=meses).con_gastado().select_related("categoria"):
        superado = abs(p.gastado) >= p.importe
        casi = abs(p.gastado) >= p.importe * UMBRAL_AVISO
        # Cada UPDATE con su aviso, en la misma transacción (la Notificacion es una fila): si el receiver falla, la
        # marca se deshace y el reintento de la tarea avisa. Sin ella, la alerta quedaría "enviada" sin haberse enviado
        with transaction.atomic():
            if _cambiar(p, "alerta_enviada", superado) and superado:
                superados.append(p)
                presupuesto_superado.send(sender=Presupuesto, presupuesto=p)
        with transaction.atomic():
            if _cambiar(p, "aviso_enviado", casi) and casi and not superado:
                presupuesto_casi_agotado.send(sender=Presupuesto, presupuesto=p)
    return superados


def _cambiar(p: Presupuesto, campo: str, valor: bool) -> bool:
    """UPDATE condicional: True solo para la tarea que de verdad cambia el valor (las demás ven 0 filas)."""
    if getattr(p, campo) == valor:
        return False
    return bool(Presupuesto.objects.filter(pk=p.pk, **{campo: not valor}).update(**{campo: valor}))
```

El *receiver* es casi el de "superado", con su tipo propio (`PRESUPUESTO_80`) y el porcentaje en el título. Si un gasto salta del 50 % al 120 %, solo llega "superado", pero `aviso_enviado` queda en `True`: al volver por debajo del 100 % sin bajar del 80 % no se avisa de un 80 % que ya pasó.

**3. Limpieza.**

```python
# notificaciones/services.py
def limpiar_leidas(dias: int = 90, lote: int = 5000) -> int:
    """Borra las leídas antiguas por lotes: DELETE … WHERE id IN (SELECT id … LIMIT n), sin traer filas a Python.

    Por lotes para no bloquear la tabla ni generar una transacción enorme si hay millones.
    """
    limite = timezone.now() - timedelta(days=dias)
    total = 0
    while True:
        ids = Notificacion.objects.filter(leida=True, leida_en__lt=limite).values("pk")[:lote]
        # Sin señales ni FKs que apunten a Notificacion, Django hace un "fast delete": una sola consulta
        borradas, _ = Notificacion.objects.filter(pk__in=ids).delete()
        total += borradas
        if borradas < lote:
            return total

# tasks.py: @shared_task def limpiar_notificaciones_leidas(): return limpiar_leidas(dias=90)
# CELERY_BEAT_SCHEDULE: "notificaciones.tasks.limpiar_notificaciones_leidas", crontab(minute=45, hour=3, day_of_week=0)
```

"Sin cargar objetos en memoria" no es algo que `QuerySet.delete()` garantice. Django **carga los objetos** si hay *receivers* de `pre_delete`/`post_delete` para el *model* o FKs que lo apunten con `CASCADE`, porque tiene que emitir los *signals* y recorrer las relaciones. El test lo fija con `django_assert_num_queries`: 5 filas en lotes de 2 son exactamente 3 *queries*. Si mañana alguien conecta un `post_delete` a `Notificacion`, el test lo detecta.

**4. Un aviso por ventana.** Dos piezas hacen el test rápido y determinista:

- **La *task*, sustituida por una lista** (`monkeypatch` sobre `apply_async`): el test ve qué se encola y con qué `countdown`, sin ejecutar nada.
- **La *cache* de los tests es `LocMemCache`**, que calcula la caducidad con `time.time()`. Con el reloj de `time-machine` quieto (`tick=False`), "pasan" los segundos con `shift()` en lugar de esperarlos, y la clave de `agrupar` caduca al instante. Con Redis no valdría: Redis cuenta su propio tiempo.

El primer test fija el contrato del *throttle*: 300 avisos (un `on_commit` por movimiento borrado) y **dos** *tasks*, una por mes, con `countdown=10`. El segundo, la ventana: dentro, todo se descarta; pasada, se vuelve a encolar. Si `agrupar` encolase sin mirar la *cache*, fallan los dos.

Tests (`notificaciones/tests/test_ejercicios.py`):

```python
# notificaciones/tests/test_ejercicios.py
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory, UsuarioFactory
from finanzas.models import Movimiento, Presupuesto
from finanzas.services.presupuestos import comprobar_presupuestos
from finanzas.tasks import comprobar_presupuestos_tarea
from notificaciones.models import Notificacion
from notificaciones.services import limpiar_leidas, notificar
from notificaciones.tasks import limpiar_notificaciones_leidas

pytestmark = pytest.mark.django_db
T = Notificacion.Tipo
OCTUBRE, SEPTIEMBRE = date(2026, 10, 1), date(2026, 9, 1)


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    return hogar, roles, CuentaFactory(hogar=hogar), CategoriaFactory(hogar=hogar, nombre="Súper")


# ── 1. Preferencias de email ──
def test_preferencias_api_y_validacion(cliente):
    u = UsuarioFactory()
    c = cliente(u)
    assert c.get("/api/v1/notificaciones/preferencias/").data == {"emails_desactivados": []}
    r = c.put(
        "/api/v1/notificaciones/preferencias/",
        {"emails_desactivados": ["presupuesto_80", "presupuesto_80", "informe_listo"]},
        format="json",
    )
    assert r.data == {"emails_desactivados": ["informe_listo", "presupuesto_80"]}  # sin repetidos
    u.refresh_from_db()
    assert u.emails_desactivados == ["informe_listo", "presupuesto_80"]
    r = c.put("/api/v1/notificaciones/preferencias/", {"emails_desactivados": ["spam"]}, format="json")
    assert r.status_code == 400


def test_notificar_respeta_las_preferencias(django_capture_on_commit_callbacks):
    quiere, no_quiere = UsuarioFactory(), UsuarioFactory(emails_desactivados=[T.PRESUPUESTO_SUPERADO])
    with django_capture_on_commit_callbacks(execute=True):
        notificar([quiere, no_quiere], tipo=T.PRESUPUESTO_SUPERADO, titulo="Aviso", email=True)
    assert Notificacion.objects.count() == 2  # la campana, siempre
    assert [m.to for m in mail.outbox] == [[quiere.email]]  # el email, solo a quien lo quiere


# ── 2. Aviso al 80 % ──
def test_aviso_al_80_una_vez_y_despues_superado(escenario):
    hogar, _, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=OCTUBRE, importe=Decimal("100"))

    def gastar(importe):
        MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 5), importe=Decimal(importe))
        comprobar_presupuestos(hogar.pk, [OCTUBRE])

    gastar("-70")
    assert not Notificacion.objects.exists()
    gastar("-15")  # 85 %
    avisos = Notificacion.objects.filter(tipo=T.PRESUPUESTO_80)
    assert avisos.count() == 3 and avisos[0].titulo == "Presupuesto de Súper al 85 %"
    gastar("-5")  # 90 %: ya avisado
    assert avisos.count() == 3
    gastar("-20")  # 110 %: ahora "superado", y el del 80 % no se repite
    assert Notificacion.objects.filter(tipo=T.PRESUPUESTO_SUPERADO).count() == 3 and avisos.count() == 3
    p.refresh_from_db()
    assert p.aviso_enviado and p.alerta_enviada


def test_de_golpe_al_120_solo_avisa_de_superado(escenario):
    hogar, _, cuenta, super_ = escenario
    Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=OCTUBRE, importe=Decimal("100"))
    MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 5), importe=Decimal("-120"))
    comprobar_presupuestos(hogar.pk, [OCTUBRE])
    assert set(Notificacion.objects.values_list("tipo", flat=True)) == {T.PRESUPUESTO_SUPERADO}


def test_el_aviso_del_80_se_rearma(escenario):
    hogar, _, cuenta, super_ = escenario
    p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=OCTUBRE, importe=Decimal("100"))
    gasto = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 5), importe=Decimal("-85"))
    comprobar_presupuestos(hogar.pk, [OCTUBRE])
    gasto.delete()
    comprobar_presupuestos(hogar.pk, [OCTUBRE])
    p.refresh_from_db()
    assert p.aviso_enviado is False


# ── 3. Limpieza ──
def test_limpieza_borra_solo_leidas_antiguas_en_una_consulta_por_lote(django_assert_num_queries):
    u = UsuarioFactory()
    ahora = timezone.now()

    def n(leida, hace_dias):
        return Notificacion(
            usuario=u,
            tipo=T.INFORME_LISTO,
            titulo="x",
            leida=leida,
            leida_en=ahora - timedelta(days=hace_dias) if leida else None,
        )

    Notificacion.objects.bulk_create([n(True, 100)] * 5 + [n(True, 30), n(False, 0)])
    # lote de 2 → 3 DELETE (2 + 2 + 1); cada uno es UNA consulta: nada de SELECT previo ni de objetos en memoria
    with django_assert_num_queries(3):
        assert limpiar_leidas(dias=90, lote=2) == 5
    assert Notificacion.objects.count() == 2


def test_limpieza_esta_en_beat(settings):
    assert any(
        t["task"] == "notificaciones.tasks.limpiar_notificaciones_leidas"
        for t in settings.CELERY_BEAT_SCHEDULE.values()
    )
    assert limpiar_notificaciones_leidas() == 0


# ── 4. Un aviso por ventana (throttle) ──
@pytest.fixture
def encoladas(monkeypatch):
    """La tarea, sustituida por una lista: qué comprobaciones se encolan y con qué espera (countdown)."""
    cache.clear()  # LocMemCache: las ventanas abiertas por otros tests no cuentan
    llamadas = []
    monkeypatch.setattr(
        comprobar_presupuestos_tarea, "apply_async", lambda args, countdown: llamadas.append((args, countdown))
    )
    return llamadas


def test_300_borrados_encolan_una_comprobacion_por_mes(escenario, encoladas, django_capture_on_commit_callbacks):
    hogar, _, cuenta, super_ = escenario
    MovimientoFactory.create_batch(200, cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 3))
    MovimientoFactory.create_batch(100, cuenta=cuenta, categoria=super_, fecha=date(2026, 9, 3))
    with django_capture_on_commit_callbacks(execute=True) as avisos:
        Movimiento.objects.filter(hogar=hogar).delete()  # como deshacer una importación: 300 post_delete
    assert len(avisos) == 300  # un movimientos_cambiados por movimiento…
    assert sorted(encoladas) == [  # …pero una comprobación por mes, al final de la ventana de 10 s
        ((hogar.pk, ["2026-09-01"]), 10),
        ((hogar.pk, ["2026-10-01"]), 10),
    ]


def test_pasada_la_ventana_se_vuelve_a_encolar(escenario, encoladas, time_machine, django_capture_on_commit_callbacks):
    hogar, _, cuenta, super_ = escenario
    time_machine.move_to(timezone.now(), tick=False)  # el reloj quieto: LocMemCache caduca con time.time()
    with django_capture_on_commit_callbacks(execute=True):
        MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 3))
        MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 4))  # misma ventana: se descarta
    time_machine.shift(9)
    with django_capture_on_commit_callbacks(execute=True):
        MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 5))  # aún dentro
    assert len(encoladas) == 1
    time_machine.shift(2)  # 11 s: la clave de agrupar ha caducado
    with django_capture_on_commit_callbacks(execute=True):
        MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 6))
    assert len(encoladas) == 2
```

```console
$ uv run pytest notificaciones/tests/test_ejercicios.py
9 passed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Por qué no mandar el JWT en la URL del WebSocket? ¿Qué alternativa usas?
2. ¿Qué diferencia hay entre cerrar un WebSocket antes y después de `accept()`?
3. ¿Cómo evitas que 500 `post_delete` disparen 500 *tasks*?
4. ¿Cómo garantizas que una alerta se envía una sola vez con varios *workers*?
5. ¿Por qué las notificaciones se traducen al crearlas y no al mostrarlas? ¿Qué inconveniente tiene?
