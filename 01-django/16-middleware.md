# 16 · Middleware y context processors

> **Objetivo:** entender el *middleware* de Django por dentro, conocer el orden de los incluidos, escribir *middleware* propio (*sync* y *async*) y saber qué son los *context processors*.
>
> **Documentación oficial:** [Middleware](https://docs.djangoproject.com/en/6.1/topics/http/middleware/) · [Middleware incluido](https://docs.djangoproject.com/en/6.1/ref/middleware/) · [Context processors](https://docs.djangoproject.com/en/6.1/ref/templates/api/#built-in-template-context-processors)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *middleware*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La biblioteca ya tiene cuarenta *views*. Ahora te piden tres cosas "para toda la app":

1. **Medir cuánto tarda cada *request*** y devolverlo en un *header*.
2. **Un modo mantenimiento**: mientras migras la base de datos, todo responde 503 salvo el admin.
3. **Un identificador por *request*** (`X-Request-ID`) para encontrar en los *logs* todas las líneas de una misma petición.

Hacerlo a mano es copiar el mismo `if` y el mismo cronómetro en cuarenta *views*… y acordarte en la cuarenta y uno. Peor: lo que pase **antes** de tu *view* (resolver la URL, cargar la *session*) quedaría fuera de la medición.

Django ya resuelve así sus propias cosas transversales (*cross-cutting concerns*): la *session*, el usuario, el CSRF, los *headers* de seguridad. Cada una es un ***middleware***: **una *layer* que envuelve a todas las *views*** y puede actuar antes (sobre la *request*) y después (sobre la *response*). Tus tres problemas son tres *middleware* de pocas líneas (§4). Y para lo que no es la *request* sino los *templates* ("el nombre del sitio en todas las páginas"), está su primo pequeño: el ***context processor*** (§7).

### La idea en una imagen: capas alrededor de la *view*

![La request atraviesa las capas de MIDDLEWARE hasta la view y la response vuelve en orden inverso; si una capa corta, la view no se ejecuta](img/16-cebolla.svg)

- La lista `MIDDLEWARE` de `settings` **es el orden de las capas**: la primera es la más exterior. La *request* las cruza de arriba abajo; la *response*, de abajo arriba.
- Cada *middleware* recibe al arrancar `get_response`: **"el resto de la cadena"** (las capas de dentro + la *view*). Lo que escribes antes de llamarlo actúa sobre la *request*; lo que escribes después, sobre la *response*.
- Algunas capas **añaden cosas a la *request*** para las de dentro: `SessionMiddleware` pone `request.session`; `AuthenticationMiddleware` la usa para poner `request.user`. Por eso **el orden importa** (§3).
- Si una capa **devuelve una *response* sin llamar a `get_response()`**, hace *short-circuit*: ni las capas de dentro ni la *view* se ejecutan. Así funcionan el modo mantenimiento, un bloqueo por IP o una página servida desde *cache*.

Piensa en unas **muñecas rusas**: para llegar a la del centro (la *view*) abres todas por orden, y para cerrarlas vuelves en orden inverso.

¿Y en qué se diferencia de lo que ya conoces?

| | *Middleware* | *Decorator* / *mixin* | *Context processor* |
|---|---|---|---|
| Se aplica a… | **Todas** las *requests* | Las *views* que decores | Todos los *templates* renderizados con `request` |
| Actúa sobre… | *Request* y *response* | *Request* y *response* de esa *view* | Solo el *context* del *template* |
| Puede cortar | Sí (devuelve una *response*) | Sí | No |
| Ejemplo | `X-Request-ID`, mantenimiento | `@login_required` | `NOMBRE_SITIO` en todas las páginas |

### Pruébalo: el orden de las capas, en un archivo

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/16-middleware/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `cebolla.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/16-middleware && cd ~/cursos/labs/16-middleware
# crea cebolla.py con el código de abajo
uv run --with "django==6.1.*" python cebolla.py
```

```python
# cebolla.py — el orden de los middleware, en un solo archivo
import django
from django.conf import settings
from django.http import HttpResponse
from django.urls import path

settings.configure(
    DEBUG=True, ROOT_URLCONF=__name__, ALLOWED_HOSTS=["*"],
    MIDDLEWARE=[f"{__name__}.Exterior", f"{__name__}.Mantenimiento"],
)
django.setup()

class Exterior:
    def __init__(self, get_response):
        self.get_response = get_response          # el siguiente de la cadena
    def __call__(self, request):
        print("  Exterior: antes")                # camino de ida (request)
        response = self.get_response(request)
        print("  Exterior: después")              # camino de vuelta (response)
        response["X-Capa"] = "exterior"
        return response

class Mantenimiento:
    activo = False
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        print("  Mantenimiento: antes")
        if self.activo:
            return HttpResponse("Volvemos en 5 min", status=503)  # corta la cadena
        response = self.get_response(request)
        print("  Mantenimiento: después")
        return response

def portada(request):
    print("  view portada")
    return HttpResponse("Hola")

urlpatterns = [path("", portada)]

from django.test import Client
for activo in (False, True):
    Mantenimiento.activo = activo
    print(f"GET /  (mantenimiento={activo})")
    r = Client().get("/")
    print(f"  → {r.status_code} {r.content.decode()!r}  X-Capa={r.get('X-Capa')}")
```

```text
GET /  (mantenimiento=False)
  Exterior: antes
  Mantenimiento: antes
  view portada
  Mantenimiento: después
  Exterior: después
  → 200 'Hola'  X-Capa=exterior
GET /  (mantenimiento=True)
  Exterior: antes
  Mantenimiento: antes
  Exterior: después
Service Unavailable: /                 ← log de Django (logger django.request)
  → 503 'Volvemos en 5 min'  X-Capa=exterior
```

Lo que tienes que ver:

- **Ida en el orden de `MIDDLEWARE`, vuelta al revés**: `Exterior` es lo primero que se ejecuta y lo último.
- Con el mantenimiento activo, **la *view* no se ejecuta** y tampoco el "después" de `Mantenimiento`. Pero `Exterior` **sí ve la *response* 503** y le pone su *header*.
- Cambia el orden (`Mantenimiento` primero) y vuelve a ejecutar: con el mantenimiento activo sale `X-Capa=None`. La capa de fuera cortó y `Exterior` nunca se enteró. Por eso `RequestIdMiddleware` va lo primero en la biblioteca: así hasta un 503 lleva su id.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `__init__(self, get_response)` | Se ejecuta **una vez** al arrancar; guarda el resto de la cadena | No tienes a quién pasarle la *request* |
| `__call__(self, request)` | Se ejecuta en **cada** *request* | — es el *middleware* |
| `return response` al final de `__call__` | Devuelve la *response* hacia las capas de fuera | Devuelves `None`: error 500 |
| El orden en `MIDDLEWARE` | Una capa usa lo que puso otra (`request.user` necesita `request.session`) | `AttributeError: 'WSGIRequest' object has no attribute 'user'` |
| `process_exception` | Convierte una *exception* de dominio en una *response* | La *exception* llega a Django: un 500 genérico |
| `async_capable` + `__acall__` | Funciona en ASGI sin cambiar de modo en cada *request* | Funciona, pero con un coste de *performance* en ASGI (§5) |
| *Context processor* | Variables comunes en todos los *templates* | Repites `"NOMBRE_SITIO": …` en cada `render()` |

### Dónde lo verás en Gastos

- **`X-Request-ID`** (`core/logging.py`, módulo 71): `request_id_middleware`, un *middleware* escrito como **función** (*factory*), guarda el id en un `ContextVar` para que cada línea de *log* lo lleve. El *frontend* lo reenvía (módulo 80).
- **El orden de las capas** (`config/settings/base.py`, módulo 71): `SecurityMiddleware`, `WhiteNoiseMiddleware` (estáticos), el del *request id*, `SessionMiddleware`, `LocaleMiddleware` (idioma)…
- **Un *middleware* de Channels** (`notificaciones/middleware.py`, módulo 76): `TicketAuthMiddleware` autentica el WebSocket con un *ticket* de un solo uso. Misma idea (envolver), pero para conexiones ASGI en vez de *requests* HTTP.
- En la biblioteca de prácticas: `core/middleware.py` con los cuatro del ejercicio de este módulo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tu <i>middleware</i> lee <code>request.user</code> y falla con <code>AttributeError</code>. ¿Qué ha pasado?</summary>

Está **antes** de `AuthenticationMiddleware` en `MIDDLEWARE`: cuando tu capa se ejecuta, nadie ha puesto aún `request.user`. Muévelo debajo (§3).
</details>

<details>
<summary>2. El modo mantenimiento devuelve 503. ¿Se ejecuta la <i>view</i>? ¿Y un <i>middleware</i> que esté más arriba en la lista?</summary>

La *view*, no: hubo *short-circuit*. El de más arriba, sí: su parte "después" recibe la *response* 503 como cualquier otra.
</details>

<details>
<summary>3. Solo dos <i>views</i> de la API necesitan comprobar una cabecera especial. ¿<i>Middleware</i>?</summary>

No. Un *middleware* se ejecuta en **cada** *request* (admin, estáticos, todo). Para dos *views*, un *decorator* o un *mixin*; en DRF, una *permission class* (§6).
</details>

<details>
<summary>4. ¿Por qué un <i>middleware</i> no debería hacer una <i>query</i> a la base de datos sin <i>cache</i>?</summary>

Porque se ejecuta en todas las *requests*: una *query* de 5 ms se convierte en 5 ms extra para **toda** la app, incluidas las que no la necesitan.
</details>

> **Ahora sí, el detalle.** La anatomía de un *middleware* y sus *hooks* opcionales (§2), el orden de los incluidos y por qué (§3), *middleware* útiles para copiar (§4), la versión *async* (§5), cuándo usar un *decorator* (§6) y los *context processors* y *messages* (§7-8).

---

## 1. Qué es un middleware

Una *layer* que envuelve a la *view* y puede actuar **antes** (sobre la *request*) y **después** (sobre la *response*). Es el sitio para lo que afecta a **todas** las *requests*: seguridad, *sessions*, *authentication*, idioma, *headers*, *metrics*…

```
petición ──▶ [Security] ──▶ [Session] ──▶ [Common] ──▶ [Csrf] ──▶ [Auth] ──▶ vista
respuesta ◀── [Security] ◀── [Session] ◀── [Common] ◀── [Csrf] ◀── [Auth] ◀──┘
```

Si un *middleware* **devuelve una *response* antes de llamar al siguiente**, la cadena se corta (*short-circuit*): ni los de abajo ni la *view* se ejecutan (así funcionan los bloqueos, los *redirects* y las *responses* desde *cache*).

---

## 2. Anatomía

```python
# core/middleware.py
import time


class TiempoRespuestaMiddleware:
    def __init__(self, get_response):
        # Una sola vez, al arrancar el servidor
        self.get_response = get_response

    def __call__(self, request):
        # ANTES de la vista (y de los middlewares de debajo)
        inicio = time.perf_counter()

        response = self.get_response(request)     # sigue la cadena

        # DESPUÉS de la vista
        duracion = (time.perf_counter() - inicio) * 1000
        response["Server-Timing"] = f"app;dur={duracion:.1f}"
        return response
```

*Hooks* opcionales:

| Método | Cuándo | Para qué |
|---|---|---|
| `process_view(request, view_func, view_args, view_kwargs)` | Justo antes de llamar a la *view* (ya se sabe cuál es) | Decidir según la *view* (CSRF lo usa para `@csrf_exempt`) |
| `process_exception(request, exception)` | Si la *view* lanza una *exception* | Convertir *exceptions* de dominio en *responses* |
| `process_template_response(request, response)` | Si la *response* es un `TemplateResponse` | Modificar el *context* antes de renderizar |

El mismo *middleware* se puede escribir como **función** (*factory*), que es la forma que verás en Gastos (`request_id_middleware`):

```python
def tiempo_respuesta(get_response):
    # una sola vez, al arrancar: hace de __init__
    def middleware(request):
        # en cada request: hace de __call__
        inicio = time.perf_counter()
        response = get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response

    return middleware
```

La función de fuera es el `__init__`; la de dentro, el `__call__`. Clase si necesitas *hooks* (`process_exception`) o guardar estado; función si no.

---

## 3. El orden de los middleware incluidos (y por qué)

```python
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",                  #    (CORS, módulo 29) antes de todo lo que pueda responder
    "django.middleware.security.SecurityMiddleware",          # 1. HTTPS, cabeceras de seguridad
    "whitenoise.middleware.WhiteNoiseMiddleware",             #    (estáticos, módulo 20) justo después
    "django.contrib.sessions.middleware.SessionMiddleware",   # 2. carga request.session
    "django.middleware.common.CommonMiddleware",              # 3. APPEND_SLASH, bloqueo de User-Agents
    "django.middleware.csrf.CsrfViewMiddleware",              # 4. CSRF (después de Session por si usas CSRF_USE_SESSIONS)
    "django.contrib.auth.middleware.AuthenticationMiddleware",# 5. request.user (necesita la sesión)
    "django.contrib.auth.middleware.LoginRequiredMiddleware", #    (módulo 14) sin sesión, fuera (necesita request.user)
    "django.contrib.messages.middleware.MessageMiddleware",   # 6. mensajes (necesita sesión)
    "django.middleware.clickjacking.XFrameOptionsMiddleware", # 7. X-Frame-Options
    "django.middleware.csp.ContentSecurityPolicyMiddleware",  #    CSP (Django 6.0, módulo 29)
]
```

Reglas: **un *middleware* que depende de otro va después**. Y uno que añade *headers* a todas las *responses* va **antes** de los que pueden responder por sí mismos: si `CorsMiddleware` fuera detrás de WhiteNoise, un archivo estático servido por WhiteNoise saldría sin las *headers* CORS (django-cors-headers pide ponerlo "lo más arriba posible"). `AuthenticationMiddleware` necesita `request.session`, así que va tras `SessionMiddleware`. Tus *middlewares* propios que usan `request.user` van después de `AuthenticationMiddleware`.

---

## 4. Middleware propios útiles

### *Request id* para seguir los *logs*

```python
import contextvars
import re
import uuid

request_id_var = contextvars.ContextVar("request_id", default="-")
ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{1,64}$")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        recibido = request.headers.get("X-Request-ID", "")
        # Viene del cliente: solo si tiene forma de id (si no, inyectaría texto en los logs)
        request_id = recibido if ID_VALIDO.match(recibido) else uuid.uuid4().hex
        request.id = request_id
        token = request_id_var.set(request_id)       # accesible desde los logs (módulo 30)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response
```

Es la primera vez que sale `contextvars`:

- Un `ContextVar` es una variable cuyo valor es distinto en cada hilo y en cada *task* `async`: dos *requests* simultáneas no se pisan el id, cosa que con una variable global sí pasaría.
- `set()` devuelve un `token`, y `reset(token)` en el `finally` restaura el valor anterior: así el id no se queda puesto para la siguiente *request* que atienda ese hilo.
- `request.id` sirve dentro de la *view*; el `ContextVar`, donde no hay `request` a mano: el *filter* de *logging* del módulo 30 lo lee para añadir el id a cada línea.

Si llega un `X-Request-ID` (de nginx o de Angular), se reutiliza para enlazar los *logs* de las dos partes; si no, se genera uno. Pero lo escribe **el cliente**: por eso solo se acepta si tiene forma de id (letras, números y guiones, hasta 64). Uno con un salto de línea, `x\nINFO admin ha entrado`, metería líneas falsas en los *logs* (*log injection*, módulo 30).

### Bloquear IPs

```python
from django.conf import settings
from django.http import HttpResponseForbidden


class BloqueoIPMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.bloqueadas = set(getattr(settings, "IPS_BLOQUEADAS", []))

    def __call__(self, request):
        ip = request.META.get("REMOTE_ADDR")   # detrás de un proxy, ver nota
        if ip in self.bloqueadas:
            return HttpResponseForbidden("Acceso denegado")    # corta la cadena
        return self.get_response(request)
```

> ⚠️ Detrás de nginx, `REMOTE_ADDR` es la IP de nginx. La IP real viene en `X-Forwarded-For`, que **solo puedes creer si la pone tu *proxy*** (el cliente puede falsificarla). Configura nginx para que la sobrescriba y léela con cuidado.

### Modo mantenimiento

```python
class MantenimientoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if cache.get("modo_mantenimiento") and not request.path.startswith("/admin/"):
            return JsonResponse({"detail": "En mantenimiento"}, status=503,
                                headers={"Retry-After": "300"})
        return self.get_response(request)
```

### Convertir *exceptions* de dominio en *responses*

```python
class ErroresDominioMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, EjemplarNoDisponible):
            return JsonResponse({"detail": str(exception), "code": "no_disponible"}, status=409)
        return None    # None = deja que Django la gestione
```

(En la API, DRF tiene su propio *exception handler*, módulo 38.)

---

## 5. Middleware *async*

En un servidor ASGI, Django ejecuta un *middleware* solo *sync* en un hilo aparte y vuelve al *event loop* al terminar (módulo 24); ese salto cuesta tiempo en cada *request*. Puedes declarar que soporta ambos:

```python
from asgiref.sync import iscoroutinefunction, markcoroutinefunction


class TiempoRespuestaMiddleware:
    async_capable = True
    sync_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    def __call__(self, request):
        if iscoroutinefunction(self):
            return self.__acall__(request)
        inicio = time.perf_counter()
        response = self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response

    async def __acall__(self, request):
        inicio = time.perf_counter()
        response = await self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response
```

- `async_capable` y `sync_capable` le dicen a Django que no adapte nada: la clase sabe ir por los dos caminos.
- En `__init__`, si lo que viene detrás (`get_response`) es `async`, `markcoroutinefunction(self)` marca la instancia como *coroutine*.
- `__call__` mira esa marca: si la tiene, devuelve `__acall__()`, que hace `await`; si no, sigue por el camino *sync*.

O con los *decorators* `@sync_and_async_middleware` para *middleware* escrito como función. Lo retomaremos en el módulo 24.

---

## 6. ¿Middleware, *decorator* o *mixin*?

| Afecta a… | Usa |
|---|---|
| Todas (o casi todas) las *requests* | *Middleware* |
| Unas *views* concretas | *Decorator* (FBV) o *mixin* (CBV) |
| Solo la API de DRF | Clases de DRF: *authentication*, *permissions*, *throttling* (Parte 2) |

> Un *middleware* se ejecuta en **cada** *request* (estáticos en desarrollo, admin, API…). Que sea barato: nada de *queries* a la base de datos sin *cache*.

---

## 7. *Context processors*

Un *context processor* es una función que recibe `request` y devuelve un diccionario que se añade al *context* de **todos los *templates*** renderizados con `request` (`render()`, CBV).

```python
# core/context_processors.py
from django.conf import settings

def ajustes_globales(request):
    return {
        "NOMBRE_SITIO": "Biblioteca",
        "DEBUG": settings.DEBUG,
    }
```

```python
TEMPLATES[0]["OPTIONS"]["context_processors"] += ["core.context_processors.ajustes_globales"]
```

Los incluidos más usados: `request`, `auth` (`user`, `perms`), `messages`, `csp` (*nonce* de CSP, Django 6.0). Como tu *frontend* es Angular, los usarás en los emails y en el admin (módulos 18 y 21).

---

## 8. El framework de *messages* (para el admin y los *templates*)

Mensajes de "una sola vez" que se muestran en la siguiente página (por ejemplo, tras un *redirect*):

```python
from django.contrib import messages

messages.success(request, "Préstamo renovado.")
messages.error(request, "El ejemplar no está disponible.")
```

El admin los usa en las *actions* (módulo 18). En una API no se usan: el mensaje va en la *response* JSON.

---

## ❌ Errores típicos

- Poner un *middleware* que usa `request.user` antes de `AuthenticationMiddleware`.
- *Queries* a la base de datos en cada *request* dentro de un *middleware*.
- Confiar en `X-Forwarded-For` sin que lo controle tu *proxy*.
- Usar un *middleware* para algo que solo afecta a dos *views*.
- Olvidar devolver la *response* en `__call__` (devuelve `None` → error 500).

---

## 🏋️ Ejercicio

1. Implementa `RequestIdMiddleware` y `TiempoRespuestaMiddleware` y comprueba los *headers* con `curl -i`.
2. Crea `MantenimientoMiddleware` que se active con una clave en *cache* (de momento, la *cache* local por defecto) y deje pasar `/admin/` y `/health/`.
3. Crea un *middleware* que registre en el *log* las *requests* que tardan más de 500 ms con su método, ruta, usuario y `request.id`.

<details>
<summary>Solución</summary>

Los cuatro, en un archivo:

```python
# core/middleware.py
import contextvars
import logging
import re
import time
import uuid

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.core.cache import cache
from django.http import JsonResponse

request_id_var = contextvars.ContextVar("request_id", default="-")
ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{1,64}$")
logger = logging.getLogger("rendimiento")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        recibido = request.headers.get("X-Request-ID", "")
        # Viene del cliente: solo si tiene forma de id (si no, inyectaría texto en los logs)
        request_id = recibido if ID_VALIDO.match(recibido) else uuid.uuid4().hex
        request.id = request_id
        token = request_id_var.set(request_id)  # accesible desde los logs (módulo 30)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response


class TiempoRespuestaMiddleware:
    async_capable = True
    sync_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    def __call__(self, request):
        if iscoroutinefunction(self):
            return self.__acall__(request)
        inicio = time.perf_counter()
        response = self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response

    async def __acall__(self, request):
        inicio = time.perf_counter()
        response = await self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response


class MantenimientoMiddleware:
    """Con cache.set("modo_mantenimiento", True), todo responde 503 salvo el admin y la sonda."""

    RUTAS_LIBRES = ("/admin/", "/health/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if cache.get("modo_mantenimiento") and not request.path.startswith(self.RUTAS_LIBRES):
            return JsonResponse(
                {"detail": "En mantenimiento"}, status=503, headers={"Retry-After": "300"}
            )
        return self.get_response(request)


class PeticionesLentasMiddleware:
    UMBRAL_MS = 500

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        inicio = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - inicio) * 1000
        if ms > self.UMBRAL_MS:
            usuario = getattr(request, "user", None)
            logger.warning(
                "Petición lenta %s %s %.0fms usuario=%s id=%s",
                request.method,
                request.path,
                ms,
                usuario.pk if usuario and usuario.is_authenticated else "-",
                getattr(request, "id", "-"),
            )
        return response
```

```python
# config/settings/base.py
MIDDLEWARE = [
    "core.middleware.RequestIdMiddleware",  # lo primero: el id existe para todo lo demás
    "core.middleware.TiempoRespuestaMiddleware",  # y mide la petición completa
    "core.middleware.MantenimientoMiddleware",  # el que corta, fuera: antes de todo lo que toca la base de datos
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.login_requerido.LoginRequeridoMiddleware",  # módulo 14: sin sesión, 401 (o al login si pide HTML)
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.PeticionesLentasMiddleware",  # al final: mide solo la view; lee request.user a la vuelta
]
```

**1.**

```text
$ curl -si localhost:8000/health/ | grep -iE "x-request|server-timing"
Server-Timing: app;dur=12.3
X-Request-ID: f2ad17c34d8e4d5aa35bf753c01b1cab
```

`Server-Timing` además aparece en la pestaña *Network → Timing* de las *DevTools* del navegador.

**2.** `cache.set("modo_mantenimiento", True)` desde el `shell` lo activa. Ojo: con la *cache* por defecto (`LocMemCache`), cada proceso tiene **su propia** memoria: si lo activas desde el `shell`, el `runserver` no se entera. Funciona de verdad con una *cache* compartida (Redis, módulo 23). Los *tests* sí lo ven porque todo ocurre en el mismo proceso.

**3.** `PeticionesLentasMiddleware`, arriba. Va **al final** a propósito: mide solo la *view* (lo que puedes optimizar tú). Lee `request.user` y `request.id` a la vuelta, cuando ya los han puesto `AuthenticationMiddleware` y `RequestIdMiddleware`, así que funcionaría en cualquier posición; los leería a la ida solo si estuviera después de ellos.

Comprobado con *tests* (`core/tests/`, borrando el `core/tests.py` de `startapp`):

```python
# core/tests/test_middleware.py
"""Ejercicio del módulo 16."""

import logging

import pytest
from django.core.cache import cache

from core.middleware import PeticionesLentasMiddleware
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def cache_limpia():
    cache.clear()
    yield
    cache.clear()


def test_cabeceras_de_id_y_tiempo(client):
    r = client.get("/health/")
    assert len(r["X-Request-ID"]) == 32  # uuid4().hex
    assert r["Server-Timing"].startswith("app;dur=")
    r = client.get("/health/", headers={"X-Request-ID": "abc-123"})
    assert r["X-Request-ID"] == "abc-123"  # se respeta el del proxy/cliente


def test_modo_mantenimiento(client):
    cache.set("modo_mantenimiento", True)
    r = client.get("/catalogo/libros/")
    assert r.status_code == 503 and r["Retry-After"] == "300"
    assert client.get("/health/").status_code == 200
    assert client.get("/admin/login/").status_code == 200
    cache.delete("modo_mantenimiento")
    assert client.get("/catalogo/libros/").status_code == 200


def test_registra_peticiones_lentas(client, caplog, monkeypatch):
    monkeypatch.setattr(PeticionesLentasMiddleware, "UMBRAL_MS", -1)  # todas "lentas"
    usuario = Usuario.objects.create_user("ana@example.com")
    client.force_login(usuario)
    with caplog.at_level(logging.WARNING, logger="rendimiento"):
        r = client.get("/catalogo/libros/")
    assert "Petición lenta GET /catalogo/libros/" in caplog.text
    assert f"usuario={usuario.pk} id={r['X-Request-ID']}" in caplog.text
```

```text
$ uv run pytest -q
58 passed
```

Para probar el registro de *requests* lentas sin hacer una *request* lenta, el *test* baja el umbral a `-1` con `monkeypatch` (solo durante ese *test*).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué es un *middleware* y en qué orden se ejecutan en la *request* y en la *response*?
2. ¿Por qué `AuthenticationMiddleware` va después de `SessionMiddleware`?
3. ¿Cómo corta un *middleware* la cadena (*short-circuit*)?
4. ¿Cuándo usarías `process_exception`?
5. ¿*Middleware* o *decorator*? ¿Cómo decides?
