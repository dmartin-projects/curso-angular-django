# 24 · Asíncrono y ASGI

> **Objetivo:** entender cuándo aporta algo el código asíncrono en Django, escribir *views* `async`, usar el ORM asíncrono, mezclar código síncrono y asíncrono correctamente y hacer el *deployment* con un servidor ASGI.
>
> **Documentación oficial:** [Soporte asíncrono](https://docs.djangoproject.com/en/6.1/topics/async/) · [Desplegar con ASGI](https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/) · [asgiref](https://github.com/django/asgiref)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de `asyncio`: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La ficha de un libro en la biblioteca. Para enseñarla, tu *view* pregunta a **tres APIs externas**: Open Library (datos), Google Books (reseñas) y el servidor de portadas. Cada una tarda un segundo. Pasan dos cosas:

1. **La página tarda 3 s.** Tu código espera a la primera, luego a la segunda, luego a la tercera. Las tres preguntas son independientes, pero las haces **en secuencia**: el tiempo total es **la suma**.
2. **El servidor se atasca.** Con WSGI (gunicorn clásico), cada *worker* atiende **una *request* a la vez**. Mientras espera a Open Library, ese *worker* no hace nada útil, pero tampoco atiende a nadie más. Con 3 *workers* y 4 usuarios a la vez, el cuarto **hace cola** aunque la CPU (*Central Processing Unit*) esté al 0 %.

Y hay un caso peor: un WebSocket o unas *Server-Sent Events* (SSE) mantienen la conexión **abierta minutos u horas**. Con un *worker* por conexión, mil usuarios conectados serían mil *workers*.

Arreglarlo a mano (hilos, un *pool* más grande) gasta memoria por cada espera. **El código asíncrono (`async`/`await`) deja que un solo hilo atienda muchas *requests* mientras todas esperan.** No hace tu código más rápido: hace que **esperar no bloquee**. En este módulo, `asyncio.gather` resuelve el problema 1, ASGI resuelve el 2, y `sync_to_async`/`async_to_sync` resuelven el precio a pagar: mezclar código síncrono y asíncrono sin romper nada.

### La idea en una imagen: quién trabaja mientras se espera

![WSGI con tres workers bloqueados frente a ASGI con un event loop atendiendo cuatro requests](img/24-wsgi-asgi.svg)

- **WSGI** (gunicorn): **un *worker*, una *request***. Si la *request* espera a la red, el *worker* espera con ella. La cuarta *request* hace cola.
- **ASGI** (uvicorn, daphne): un ***event loop*** en un solo hilo. Cada `await` es un "aviso cuando llegue la respuesta, mientras tanto atiendo a otra". Las cuatro esperan **a la vez**.
- Una ***coroutine*** (`async def`) es una función que **se puede pausar** en cada `await`. Llamarla no la ejecuta: devuelve una *coroutine* que alguien tiene que esperar (`await`) o lanzar.
- **`asyncio.gather(a, b, c)`** lanza varias *coroutines* a la vez y espera a todas: tardas lo que **la más lenta**, no la suma.

La analogía: un cocinero que mete el asado al horno y **se queda mirando el horno** 40 minutos (WSGI) frente a uno que lo mete, pone un temporizador y mientras tanto prepara tres platos más (ASGI). El horno tarda lo mismo; la cocina rinde el triple.

| | Síncrono (`def`) | Asíncrono (`async def`) | *Background task* (Celery, módulo 26) |
|---|---|---|---|
| Mientras espera a la red… | **Bloquea** el hilo | **Suelta** el hilo (`await`) | El usuario no espera: se hace después |
| Sirve para | El 90 % de las *views* (CRUD) | Muchas esperas de red a la vez, conexiones largas (WebSocket, SSE) | Trabajo largo o con CPU: PDFs, OCR, emails masivos |
| No sirve para | Miles de conexiones abiertas | **Cálculo intensivo**: un `for` de 5 s congela el *event loop* | Responder al usuario *en esta request* |
| Servidor | WSGI o ASGI | **ASGI** (en WSGI funciona, pero sin concurrencia entre *requests*) | Un *worker* aparte |

### Los dos mundos y sus puentes

Un proyecto Django real tiene las dos cosas: casi todo es síncrono (el ORM clásico, `transaction.atomic`, `requests`) y solo unas piezas son `async`. **Lo difícil no es escribir `async def`, es cruzar la frontera:**

![El mundo síncrono y el asíncrono, unidos por sync_to_async y async_to_sync](img/24-mundos.svg)

- **`sync_to_async(f)`**: desde código `async`, llama a una función síncrona **en otro hilo**, para no congelar el *event loop*.
- **`async_to_sync(f)`**: desde código síncrono, ejecuta una *coroutine* y **espera** a que acabe. Lo usarás sobre todo para avisar por WebSocket desde una *view* normal (módulo 25).
- Si usas el ORM síncrono dentro de `async def`, **Django te para** con `SynchronousOnlyOperation`. Si usas `time.sleep()` o `requests`, **nadie te avisa**: simplemente todo el servidor se congela mientras dura.

### Pruébalo: secuencia frente a paralelo, y los dos errores

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/24-async/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `async_vs_sync.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/24-async && cd ~/cursos/labs/24-async
# crea async_vs_sync.py con el código de abajo
uv run --with "django==6.1.*" python async_vs_sync.py
```

```python
# async_vs_sync.py — tres "APIs" de 1 s: en secuencia frente a en paralelo
import asyncio, time
import django
from django.conf import settings

settings.configure(ROOT_URLCONF=__name__, ALLOWED_HOSTS=["*"],
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "file:lab?mode=memory&cache=shared"}},
                   INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"])
django.setup()
from django.contrib.auth.models import User
from django.core.management import call_command
from django.http import JsonResponse
from django.test import AsyncClient
from django.urls import path

async def api_externa(nombre):            # simula Open Library, Google Books…
    await asyncio.sleep(1)                # 1 s esperando a la red
    return nombre

async def secuencial(request):
    datos = [await api_externa(n) for n in ("openlibrary", "google", "portada")]
    return JsonResponse({"datos": datos})

async def paralelo(request):
    datos = await asyncio.gather(*(api_externa(n) for n in ("openlibrary", "google", "portada")))
    return JsonResponse({"datos": datos})

async def orm_mal(request):
    return JsonResponse({"usuarios": User.objects.count()})          # ORM síncrono en async

async def orm_bien(request):
    return JsonResponse({"usuarios": await User.objects.acount()})   # ORM asíncrono

urlpatterns = [path("sec/", secuencial), path("par/", paralelo), path("mal/", orm_mal), path("bien/", orm_bien)]

async def main():
    client = AsyncClient()
    for url in ("/sec/", "/par/"):
        inicio = time.perf_counter()
        await client.get(url)
        print(f"{url:7} {time.perf_counter() - inicio:.1f} s")
    for url in ("/mal/", "/bien/"):
        try:
            print(url, (await client.get(url)).json())
        except Exception as e:
            print(url, type(e).__name__)

call_command("migrate", verbosity=0)   # crea las tablas (BD en memoria)
asyncio.run(main())
```

```text
/sec/   3.0 s
/par/   1.0 s
/mal/ SynchronousOnlyOperation
/bien/ {'usuarios': 0}
```

Lo que tienes que ver:

- **Las dos *views* hacen lo mismo; solo cambia cómo esperan.** `secuencial` espera a cada API antes de llamar a la siguiente (3 s); `paralelo` las lanza a la vez con `gather` (1 s).
- **`User.objects.count()` dentro de `async def` no llega a la base de datos**: Django lo detecta y lanza `SynchronousOnlyOperation`. La versión `async` del ORM lleva una `a` delante: `acount()`, `aget()`, `afirst()`.
- **Rómpelo a propósito:** cambia `await asyncio.sleep(1)` por `time.sleep(1)` y vuelve a ejecutar. `/par/` tarda **3.0 s**: `time.sleep` no suelta el hilo, así que el `gather` ya no sirve de nada. Eso es exactamente lo que hace `requests.get()` dentro de una *view* `async`, y ningún error te avisa.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `async def` + `await` | La *view* suelta el hilo mientras espera | El *event loop* no puede atender a nadie más durante esa espera |
| `asyncio.gather(...)` | Varias esperas independientes a la vez | `await` uno detrás de otro: tardas la suma |
| `return_exceptions=True` | Una API caída no tumba la *response* entera | La primera excepción salta y pierdes los resultados de las demás |
| `httpx.AsyncClient` | Cliente HTTP que sabe hacer `await` | Con `requests`, el *event loop* se congela (§Errores típicos) |
| ORM con `a` (`aget`, `acount`, `async for`) | Consultas desde código `async` | `SynchronousOnlyOperation` |
| `sync_to_async` | Usar código síncrono (`atomic`, un *service*) desde `async` | O `SynchronousOnlyOperation`, o un *event loop* bloqueado |
| `async_to_sync` | Llamar a la *channel layer* desde una *view* `def` | `RuntimeWarning: coroutine was never awaited`: no se envía nada |
| Servidor ASGI (uvicorn) | Un *event loop* sirviendo las *requests* | Con gunicorn WSGI, cada *view* `async` tiene su propio *event loop*: `gather` acorta **esa** *request*, pero el *worker* queda ocupado mientras espera y no atiende a nadie más |

### Dónde lo verás en Gastos

- **`config/asgi.py`** (módulo 71): Gastos se sirve con ASGI. Un `ProtocolTypeRouter` manda el HTTP a Django y los WebSockets a Channels.
- **El `Dockerfile`** (módulo 83): `gunicorn config.asgi:application --worker-class uvicorn_worker.UvicornWorker`. Gunicorn gestiona los procesos; dentro de cada uno, un *event loop* de uvicorn.
- **`notificaciones/services.py`** (módulo 76): `async_to_sync(get_channel_layer().group_send)(...)` avisa por WebSocket desde código síncrono, que es casi todo el resto de Gastos.
- En la biblioteca de prácticas: **`catalogo/asincrono.py`** (las tres APIs con `gather`, el ejercicio de este módulo) y **`prestamos/eventos.py`** (SSE).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Una <i>view</i> CRUD hace dos <i>queries</i> rápidas a PostgreSQL. ¿La pasas a <code>async def</code>?</summary>

No. Casi no espera, así que no hay nada que soltar, y el ORM asíncrono de Django aún usa hilos por debajo. Ganas complejidad y ningún rendimiento. `async` tiene sentido con **muchas esperas de red** o **conexiones largas**.
</details>

<details>
<summary>2. Dentro de una <i>view</i> <code>async</code> llamas a <code>requests.get(url)</code>, que tarda 2 s. ¿Qué les pasa a las demás <i>requests</i> del mismo proceso?</summary>

Se quedan congeladas esos 2 s. `requests` es síncrono: no hace `await`, así que no suelta el hilo del *event loop*. Usa `httpx.AsyncClient` o envuélvelo en `sync_to_async`.
</details>

<details>
<summary>3. Generar un PDF tarda 20 s de CPU. ¿Lo haces <code>async</code>?</summary>

No: `async` solo ayuda mientras **esperas**, no mientras **calculas**. 20 s de CPU dentro del *event loop* lo congelan entero. Eso es una *background task* (módulo 26).
</details>

<details>
<summary>4. ¿Por qué la <i>channel layer</i> se llama con <code>async_to_sync</code> desde un <i>service</i> normal?</summary>

Porque `group_send` es una *coroutine* y el *service* es síncrono (`def`). Sin el puente, llamarla solo crea la *coroutine* y no la ejecuta: el mensaje nunca sale.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: cuándo merece la pena `async` (§1), WSGI frente a ASGI y cómo arrancar uvicorn (§2), las *views* asíncronas con `gather` (§3), el ORM asíncrono y `SynchronousOnlyOperation` (§4), los dos puentes `sync_to_async`/`async_to_sync` (§5) y el resto de piezas asíncronas, con las SSE (§6).

---

## 1. Qué resuelve (y qué no) el código asíncrono

El código asíncrono permite que **un mismo proceso atienda otras *requests* mientras espera** (a la red, a una API, a una base de datos). No hace que el código sea más rápido: hace que **esperar** no bloquee.

| Situación | ¿Async ayuda? |
|---|---|
| *View* que llama a 3 APIs externas lentas | ✅ Mucho: las llamadas en paralelo y el proceso libre mientras espera |
| Conexiones largas: WebSockets, SSE, *long polling* | ✅ Imprescindible (miles de conexiones abiertas con pocos procesos) |
| *View* CRUD normal con 2-3 *queries* rápidas | ❌ Apenas; el ORM asíncrono de Django aún usa *threads* por debajo (§4: no van en paralelo) |
| Cálculo intensivo (CPU) | ❌ Nada. Eso va a Celery |
| *Tasks* largas (generar PDFs, procesar imágenes) | ❌ Celery (*background tasks*) |

> Regla práctica: en un proyecto Django típico, **la mayoría de *views* siguen siendo síncronas**. Usa `async` donde hay esperas de red o conexiones largas.

---

## 2. WSGI frente a ASGI

- **WSGI** (gunicorn): cada *worker* atiende **una *request* a la vez**. Si espera 3 s a una API, ese *worker* está bloqueado 3 s.
- **ASGI** (uvicorn, daphne, hypercorn): un *event loop* atiende **muchas** *requests* concurrentes mientras esperan. Necesario para WebSockets (módulo 25).

Django funciona con ambos. Puedes servir ***views* síncronas en ASGI** (Django las ejecuta en un *thread*) y ***views* asíncronas en WSGI** (Django crea un *event loop* por *request*: `gather` sigue acortando **esa** *request*, pero el *worker* queda ocupado mientras tanto; no ganas concurrencia entre *requests* ni puedes mantener conexiones largas).

```bash
uv add "uvicorn[standard]"
DJANGO_SETTINGS_MODULE=config.settings.dev uv run uvicorn config.asgi:application --reload --host 0.0.0.0   # desarrollo
# producción, en el módulo 64 (allí se instalan gunicorn y uvicorn-worker; aquí no los tienes):
# uv run gunicorn config.asgi:application -k uvicorn_worker.UvicornWorker -w 4
```

En producción, gunicorn arranca y vigila 4 procesos; dentro de cada uno, uvicorn lleva el *event loop*.

> ⚠️ `config/asgi.py` (como `wsgi.py`) usa `config.settings.prod` por defecto; `manage.py`, `dev`. Si arrancas uvicorn en local sin `DJANGO_SETTINGS_MODULE=config.settings.dev`, tendrás `DEBUG=False` y cookies `Secure` que no funcionan en `http://`.

---

## 3. *Views* asíncronas

```python
import asyncio

import httpx
from django.http import JsonResponse


async def info_libro(request, isbn: str):
    async with httpx.AsyncClient(timeout=5) as client:
        # Tres llamadas EN PARALELO: tarda lo que la más lenta, no la suma
        openlib, google, portada = await asyncio.gather(
            client.get(f"https://openlibrary.org/isbn/{isbn}.json"),
            client.get("https://www.googleapis.com/books/v1/volumes", params={"q": f"isbn:{isbn}"}),
            client.head(f"https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg"),
            return_exceptions=True,          # una que falle no tumba las demás
        )
    libro = await Libro.objects.filter(isbn=isbn).afirst()

    return JsonResponse({
        "en_catalogo": libro is not None,
        "openlibrary": openlib.json() if isinstance(openlib, httpx.Response) and openlib.is_success else None,
        "tiene_portada": isinstance(portada, httpx.Response) and portada.is_success,
    })
```

En una CBV, **todos** los métodos de verbo deben ser `async` (módulo 04).

---

## 4. El ORM asíncrono

Repaso del módulo 09 (*async ORM*):

```python
libro = await Libro.objects.aget(pk=1)
await Libro.objects.filter(...).acount()
await Libro.objects.filter(...).aexists()
await Libro.objects.filter(...).afirst()
await Libro.objects.acreate(...)
await libro.asave(); await libro.adelete(); await libro.arefresh_from_db()
async for libro in Libro.objects.filter(...).select_related("..."): ...
await Libro.objects.filter(...).aupdate(...)
await Libro.objects.abulk_create([...])
```

> 📝 `aget()`, `acount()` y compañía son hoy el método síncrono envuelto en `sync_to_async` (§5): cada `await` salta a un *thread*, hace la *query* y vuelve. No bloquean el *event loop*, pero tampoco se ejecutan en paralelo, porque comparten *thread* y conexión. `asyncio.gather(Libro.objects.acount(), Autor.objects.acount())` tarda lo mismo que las dos seguidas: `gather` acelera las esperas de red (APIs externas), no las *queries*.

> ⚠️ Cualquier acceso que dispare una *query* **síncrona** dentro de código `async` lanza `SynchronousOnlyOperation`: relaciones no precargadas (`libro.autores.all()` iterado sin `async for`, `prestamo.socio`), *properties* del *model* que hacen *queries*, `request.user` (usa `await request.auser()`).
>
> | Falla | Usa |
> |---|---|
> | `prestamo.socio` | `select_related("socio")` en la *query* |
> | `for a in libro.autores.all()` | `async for a in libro.autores.all()` |
> | Una *property* con *queries* | `await sync_to_async(lambda: obj.prop)()` |
> | `request.user` | `await request.auser()` |

---

## 5. Mezclar mundos: `sync_to_async` y `async_to_sync`

### Llamar a código síncrono desde `async`

```python
from asgiref.sync import sync_to_async

def prestar_con_socio(ejemplar_id, socio_id):   # síncrona: ORM normal
    socio = Usuario.objects.get(pk=socio_id)
    return prestar(ejemplar_id, socio)         # el servicio del módulo 09 (usa atomic + select_for_update)

async def vista_prestar(request, ejemplar_id):
    usuario = await request.auser()
    prestamo = await sync_to_async(prestar_con_socio)(ejemplar_id, usuario.pk)   # aquí se cruza el puente
    ...
```

- `sync_to_async` ejecuta la función en un *thread* aparte sin bloquear el *event loop*.
- En Django, cada *thread* tiene **su propia conexión** a la base de datos. Con `thread_sensitive=True` (por defecto), todo el código síncrono de una *request* corre en **el mismo *thread***: misma conexión, así que un `atomic()` abierto en una llamada sigue valiendo en la siguiente. La consecuencia: esas llamadas van una detrás de otra, no en paralelo. `thread_sensitive=False` usa un *pool* de *threads* (paralelo de verdad), solo para código que no toca el ORM.
- Las ***transactions*** (`atomic`) aún no tienen versión asíncrona: envuélvelas en una función síncrona como en el ejemplo.

### Llamar a código asíncrono desde síncrono

```python
from asgiref.sync import async_to_sync

def vista_sync(request):
    datos = async_to_sync(obtener_datos_externos)(isbn)   # crea/usa un event loop
```

Lo usarás sobre todo para enviar mensajes a Channels desde código síncrono (módulo 25).

---

## 6. Otras piezas asíncronas de Django

- ***Middleware* asíncrono** (módulo 16): en ASGI, un solo *middleware* solo-síncrono obliga a Django a saltar a un *thread* para ese *middleware* y volver al *event loop* en cada *request* (un pequeño coste fijo en cada una).
- ***Signals* asíncronas**: `await signal.asend(...)` y *receivers* `async def` (módulo 15).
- ***Authentication***: `await aauthenticate(...)`, `await alogin(...)`, `await request.auser()`.
- ***Cache***: `await cache.aget(...)`, `await cache.aset(...)`.
- ***Streaming responses* asíncronas**: `StreamingHttpResponse` acepta un *async generator*. Base de las *Server-Sent Events*:

```python
import asyncio
import json

from django.http import JsonResponse, StreamingHttpResponse


async def eventos_prestamos(request):
    usuario = await request.auser()
    if not usuario.is_authenticated:
        return JsonResponse({"error": "Inicia sesión"}, status=401)

    async def flujo():
        while True:
            n = await Prestamo.objects.filter(socio=usuario, estado="activo").acount()
            yield f"data: {json.dumps({'activos': n})}\n\n"
            await asyncio.sleep(10)

    return StreamingHttpResponse(
        flujo(),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # sin búfer en nginx
    )
```

- Cada *event* es una línea `data: <texto>` terminada en una **línea en blanco** (`\n\n`): ese es todo el protocolo SSE.
- Cuando el navegador cierra, el servidor ASGI cancela el *generator* (`asyncio.CancelledError` en el `await`): el `while True` termina solo.
- Cada conexión abierta hace una *query* cada 10 s. Para muchos usuarios es mejor que el servidor empuje solo cuando algo cambia (Channels, módulo 25).

Las SSE son una alternativa sencilla a WebSockets cuando la comunicación es **solo del servidor al cliente** (Angular las recibe con `EventSource`). Para comunicación bidireccional o *broadcasting* a grupos, Channels.

---

## ❌ Errores típicos

- Hacer *views* `async` "porque es más moderno" en un CRUD normal (más complejidad, sin beneficio).
- Llamar a código síncrono que hace I/O dentro de una *view* `async` sin `sync_to_async` (bloquea el *event loop* entero).
- Acceder a relaciones sin precargar en código `async`.
- `requests` (síncrono) dentro de `async def`: usa `httpx.AsyncClient`.
- Servir *views* `async` con gunicorn WSGI y esperar mejoras.

---

## 🏋️ Ejercicio

1. Crea la *view* asíncrona `info_libro` que consulte Open Library y Google Books en paralelo y diga si el libro está en el catálogo.
2. Mide con `time curl ...` la diferencia entre hacer las llamadas en paralelo y en secuencia.
3. Arranca el proyecto con uvicorn y comprueba que las *views* síncronas siguen funcionando.
4. Crea un *endpoint* SSE que envíe cada 10 segundos el número de préstamos activos del usuario, y pruébalo con `curl -N`.

<details>
<summary>Solución</summary>

```bash
uv add httpx "uvicorn[standard]"
uv add --dev respx          # simula httpx en los tests
```

**1 y 2. `info_libro` en paralelo y en secuencia.** Las *requests* se construyen una vez y se esperan de dos formas; `follow_redirects=True` porque Open Library redirige `/isbn/...` a `/books/...`:

```python
# catalogo/asincrono.py — vistas asíncronas (módulo 24)
import asyncio

import httpx
from django.http import JsonResponse

from .models import Libro

OPENLIBRARY = "https://openlibrary.org/isbn/{isbn}.json"
GOOGLE_BOOKS = "https://www.googleapis.com/books/v1/volumes"
PORTADA = "https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg"


def _peticiones(client: httpx.AsyncClient, isbn: str):
    return [
        client.get(OPENLIBRARY.format(isbn=isbn)),
        client.get(GOOGLE_BOOKS, params={"q": f"isbn:{isbn}"}),
        client.head(PORTADA.format(isbn=isbn)),
    ]


def _respuesta(isbn, libro, openlib, google, portada) -> JsonResponse:
    def ok(r):
        return isinstance(r, httpx.Response) and r.is_success

    return JsonResponse(
        {
            "isbn": isbn,
            "en_catalogo": libro is not None,
            "openlibrary": openlib.json() if ok(openlib) else None,
            "google_books": google.json().get("totalItems", 0) if ok(google) else None,
            "tiene_portada": ok(portada),
        }
    )


async def info_libro(request, isbn: str):
    async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
        # Tres llamadas EN PARALELO: tarda lo que la más lenta, no la suma
        openlib, google, portada = await asyncio.gather(
            *_peticiones(client, isbn),
            return_exceptions=True,  # una que falle no tumba las demás
        )
    libro = await Libro.objects.filter(isbn=isbn).afirst()
    return _respuesta(isbn, libro, openlib, google, portada)


async def info_libro_secuencial(request, isbn: str):
    """Solo para comparar (ejercicio 2): las mismas llamadas, una detrás de otra."""
    resultados = []
    async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
        for peticion in _peticiones(client, isbn):
            try:
                resultados.append(await peticion)
            except httpx.HTTPError as error:
                resultados.append(error)
    libro = await Libro.objects.filter(isbn=isbn).afirst()
    return _respuesta(isbn, libro, *resultados)
```

```python
# catalogo/urls.py (añade; from . import asincrono)
    path("libros/isbn/<isbn:isbn>/info/", asincrono.info_libro, name="info_libro"),
    path(
        "libros/isbn/<isbn:isbn>/info-secuencial/",
        asincrono.info_libro_secuencial,
        name="info_libro_secuencial",
    ),
```

```bash
time curl -s localhost:8000/catalogo/libros/isbn/9788497593793/info/ > /dev/null
time curl -s localhost:8000/catalogo/libros/isbn/9788497593793/info-secuencial/ > /dev/null
```

Con las APIs reales verás algo como 0,6 s frente a 1,5 s (depende de tu red): el paralelo tarda lo que la más lenta; el secuencial, la suma. Repite cada uno un par de veces: la **primera** *request* siempre es más lenta (carga de certificados TLS, *Transport Layer Security*; *imports*).

**3. uvicorn.**

```bash
DJANGO_SETTINGS_MODULE=config.settings.dev uv run uvicorn config.asgi:application --reload
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/catalogo/v2/libros/   # 200: vista síncrona en ASGI
```

**4. SSE**, en la app `prestamos`:

```python
# prestamos/eventos.py — Server-Sent Events (módulo 24)
import asyncio
import json

from django.http import JsonResponse, StreamingHttpResponse

from .models import Prestamo


async def eventos_prestamos(request, intervalo: float = 10):
    usuario = await request.auser()
    if not usuario.is_authenticated:
        return JsonResponse({"error": "Inicia sesión"}, status=401)

    async def flujo():
        while True:
            n = await Prestamo.objects.filter(socio=usuario, estado="activo").acount()
            yield f"data: {json.dumps({'activos': n})}\n\n"
            await asyncio.sleep(intervalo)

    return StreamingHttpResponse(
        flujo(),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # sin búfer en nginx
    )
```

```python
# prestamos/urls.py (añade; from . import eventos)
    path("eventos/", eventos.eventos_prestamos, name="eventos"),
```

Para probarlo con `curl -N` necesitas la *cookie* de *session*: entra en `/admin/` con el navegador y copia `sessionid` desde las herramientas de desarrollo (pestaña *Application → Cookies*).

```bash
curl -N -b "sessionid=<tu-cookie>" localhost:8000/prestamos/eventos/
data: {"activos": 1}

data: {"activos": 1}          # cada 10 s, hasta que pulses Ctrl+C
```

`-N` desactiva el *buffer* de curl; `X-Accel-Buffering: no` hace lo mismo con nginx (módulo 65), que si no acumularía los *events*.

**Tests.** `AsyncClient` envuelto en `async_to_sync` para usarlo desde *tests* normales de pytest-django; respx *mockea* httpx y hace que cada API "tarde" 300 ms:

```python
"""Ejercicio del módulo 24: vistas asíncronas, llamadas en paralelo y SSE."""

import asyncio
import time
from datetime import timedelta

import httpx
import pytest
import respx
from asgiref.sync import async_to_sync
from django.test import AsyncClient
from django.urls import reverse
from django.utils import timezone

from catalogo.asincrono import GOOGLE_BOOKS, OPENLIBRARY, PORTADA
from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
ISBN = "9788497593793"


def lenta(respuesta: httpx.Response, segundos: float = 0.3):
    async def efecto(request):
        await asyncio.sleep(segundos)  # una API que tarda 300 ms
        return respuesta

    return efecto


@pytest.fixture
def apis():
    """Nunca llames a APIs reales en los tests: respx intercepta httpx."""
    with respx.mock(assert_all_called=False) as mock:
        mock.get(OPENLIBRARY.format(isbn=ISBN)).mock(
            side_effect=lenta(httpx.Response(200, json={"title": "Dune"}))
        )
        mock.get(GOOGLE_BOOKS).mock(side_effect=lenta(httpx.Response(200, json={"totalItems": 3})))
        mock.head(PORTADA.format(isbn=ISBN)).mock(side_effect=lenta(httpx.Response(200)))
        yield mock


def pedir(url, **kwargs):
    return async_to_sync(AsyncClient(**kwargs).get)(url)


def test_info_libro_en_paralelo(apis):
    Libro.objects.create(titulo="Dune", isbn=ISBN)
    pedir(reverse("catalogo:info_libro", args=[ISBN]))  # calentamiento: la 1.ª petición carga cosas
    inicio = time.perf_counter()
    r = pedir(reverse("catalogo:info_libro", args=[ISBN]))
    paralelo = time.perf_counter() - inicio
    assert r.json() == {
        "isbn": ISBN,
        "en_catalogo": True,
        "openlibrary": {"title": "Dune"},
        "google_books": 3,
        "tiene_portada": True,
    }

    inicio = time.perf_counter()
    pedir(reverse("catalogo:info_libro_secuencial", args=[ISBN]))
    secuencial = time.perf_counter() - inicio
    print(f"\nparalelo: {paralelo:.2f} s · secuencial: {secuencial:.2f} s")
    assert secuencial > 0.85  # tres esperas de 0,3 s, una detrás de otra: no puede bajar de ahí
    assert paralelo < secuencial / 2  # ~0,3 s frente a ~0,9 s; la razón aguanta una CI cargada


def test_una_api_caida_no_tumba_las_demas(apis):
    apis.get(GOOGLE_BOOKS).mock(side_effect=httpx.ConnectTimeout("sin respuesta"))
    apis.head(PORTADA.format(isbn=ISBN)).mock(return_value=httpx.Response(404))
    datos = pedir(reverse("catalogo:info_libro", args=[ISBN])).json()
    assert datos["en_catalogo"] is False
    assert datos["openlibrary"] == {"title": "Dune"}
    assert datos["google_books"] is None and datos["tiene_portada"] is False


def test_las_vistas_sincronas_siguen_funcionando_en_asgi():
    r = pedir(reverse("catalogo:lista_libros_cbv"))  # vista síncrona servida por el handler ASGI
    assert r.status_code == 200 and r.json()["count"] == 0


# ── SSE ──
def test_sse_requiere_sesion():
    assert pedir(reverse("prestamos:eventos")).status_code == 401


def test_sse_envia_los_prestamos_activos():
    socio = Usuario.objects.create_user("ana@example.com")
    libro = Libro.objects.create(titulo="Dune", isbn=ISBN)
    for codigo in ("D1", "D2"):
        Prestamo.objects.create(
            ejemplar=Ejemplar.objects.create(libro=libro, codigo=codigo),
            socio=socio,
            fecha_limite=timezone.now() + timedelta(days=21),
        )

    async def primer_evento():
        client = AsyncClient()
        await client.aforce_login(socio)
        r = await client.get(reverse("prestamos:eventos"))
        assert r["Content-Type"] == "text/event-stream"
        flujo = aiter(r.streaming_content)
        evento = await anext(flujo)  # el flujo es infinito: lee uno y corta
        await flujo.aclose()
        return evento

    assert async_to_sync(primer_evento)() == b'data: {"activos": 2}\n\n'
```

```bash
uv run pytest catalogo/tests/test_asincrono.py -s
# paralelo: 0.35 s · secuencial: 0.95 s
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cuándo merece la pena una *view* asíncrona en Django?
2. ¿Diferencia entre WSGI y ASGI?
3. ¿Qué hace `sync_to_async` y qué significa `thread_sensitive`?
4. ¿Qué es `SynchronousOnlyOperation` y cómo lo evitas?
5. ¿SSE o WebSockets? ¿Cuándo cada uno?
