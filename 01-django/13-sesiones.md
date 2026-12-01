# 13 · Sessions y cookies

> **Objetivo:** entender cómo funcionan las *sessions* de Django, dónde se guardan, cómo controlar su caducidad (*expiry*), cómo usarlas para datos propios y cómo funcionan las *signed cookies*.
>
> **Documentación oficial:** [Sessions](https://docs.djangoproject.com/en/6.1/topics/http/sessions/) · [Cryptographic signing](https://docs.djangoproject.com/en/6.1/topics/signing/) · [Session settings](https://docs.djangoproject.com/en/6.1/ref/settings/#sessions)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 12: el resto de este módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

"Vistos recientemente" en el catálogo: los cinco últimos libros que ha abierto **este** visitante, aunque no haya iniciado sesión. Para hacerlo hay que recordar algo de una *request* a la siguiente, y HTTP no tiene memoria: cada *request* llega sola. Las opciones ingenuas fallan:

1. **Guardarlo en una variable de Python.** La comparten todos los visitantes, se pierde al reiniciar el servidor y, con varios procesos (*workers*), cada uno tiene la suya.
2. **Guardarlo en una *cookie* tal cual** (`vistos=7,3` o, peor, `socio_id=42`). El usuario la ve y **la cambia**: pone `socio_id=43` y es otra persona. Además, el JavaScript de la página puede leerla (si alguien te cuela un *script*, se la lleva) y no cabe más de 4 KB.
3. **Guardarlo en la base de datos por usuario.** Vale para socios, pero el visitante anónimo no tiene usuario.

La ***session*** de Django resuelve las tres: **los datos se quedan en el servidor, y el navegador solo guarda un id aleatorio** en una *cookie* protegida. Y cuando necesitas que el navegador lleve un dato sin guardarlo tú (un enlace de email), lo **firmas** (*signing*) para que no se pueda cambiar.

### La idea en una imagen: dos *requests* con memoria

![SessionMiddleware carga y guarda la session de cada navegador](img/13-session-flujo.svg)

- **`SessionMiddleware`** lee la *cookie* `sessionid`, carga los datos y te los da en **`request.session`**, que se usa como un `dict`.
- Si la *view* cambia algo, al final de la *request* el *middleware* lo guarda (en `django_session` o donde diga el ***session backend***) y, si la *session* es nueva, envía `Set-Cookie`.
- La *cookie* sale con **`HttpOnly`** (el JavaScript no la lee: protege contra XSS, *cross-site scripting*, cuando alguien consigue que tu página ejecute un *script* suyo que podría leer `document.cookie`) y **`SameSite=Lax`** (protege contra CSRF, *cross-site request forgery*: otra web hace que tu navegador envíe una *request* a la biblioteca con tu *cookie*; los dos ataques, en detalle, en el módulo 29) (no viaja en las *requests* que otro sitio lanza por detrás, como un `POST` de un formulario, un `fetch` o una imagen; sí viaja cuando el usuario hace clic en un enlace hacia tu sitio). En producción, también **`Secure`** (solo HTTPS).
- **El *login* es una *session* con el id del usuario dentro** (módulo 12). `logout()` hace `flush()`: borra los datos y cambia el id.

Piénsalo como el **guardarropa de un teatro**: dejas el abrigo (los datos) y te dan una ficha con un número (el `sessionid`). La ficha no dice nada de tu abrigo; si la pierdes o te la roban, el abrigo lo tiene quien tenga la ficha. Por eso la ficha se protege (`HttpOnly`, `Secure`) y se cambia al hacer *login* (`cycle_key()`).

![Cookie normal, cookie firmada y session: qué ve y qué puede tocar el usuario](img/13-cookie-firmada-session.svg)

| | *Cookie* normal | *Signed cookie* / `signing` | *Session* |
|---|---|---|---|
| Dónde están los datos | En el navegador | En el navegador, **con firma** (HMAC con la `SECRET_KEY`) | En el servidor; el navegador, solo el id |
| ¿El usuario los lee? | Sí | **Sí** (es base64, no cifrado) | No |
| ¿Los puede cambiar? | Sí | No: `BadSignature` | No |
| ¿Puedes invalidarlos desde el servidor? | No | No (solo caducan con `max_age`) | Sí: `flush()`, *logout*, borrar la fila |
| Para | Preferencias sin importancia (tema) | Enlaces de email ("renovar préstamo") | *Login*, carrito, "vistos recientemente" |

### Pruébalo: dos navegadores y una firma

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/13-sesiones/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `sesiones.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/13-sesiones && cd ~/cursos/labs/13-sesiones
# crea sesiones.py con el código de abajo
uv run --with "django==6.1.*" python sesiones.py
```

```python
# sesiones.py — Django en un solo archivo, SQLite en memoria
import django
from django.conf import settings
from django.http import JsonResponse
from django.urls import path

settings.configure(SECRET_KEY="solo-para-el-lab", ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"],
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.sessions"],
                   MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware"])
django.setup()
from django.contrib.sessions.models import Session
from django.core import signing
from django.core.management import call_command
from django.test import Client


def ver_libro(request, pk):                                # "vistos recientemente"
    vistos = [v for v in request.session.get("vistos", []) if v != pk]
    request.session["vistos"] = [pk, *vistos][:5]
    return JsonResponse({"vistos": request.session["vistos"]})


urlpatterns = [path("libros/<int:pk>/", ver_libro)]
call_command("migrate", verbosity=0)

ana = Client()                                             # un navegador
ana.get("/libros/7/")
r = ana.get("/libros/3/")
print("1) Ana ve:", r.json(), "| su cookie:", ana.cookies["sessionid"].value[:12] + "…")
print("2) Set-Cookie:", str(ana.cookies["sessionid"]).split(";", 1)[1].strip())
print("3) en la BD:", Session.objects.get().get_decoded())
print("4) Luis (otro navegador):", Client().get("/libros/9/").json())

firmado = signing.dumps({"prestamo": 7}, salt="renovar")   # sin servidor: firmado
print("5) firmado:", firmado, "→", signing.loads(firmado, salt="renovar"))
try:
    falso = "eyJwcmVzdGFtbyI6OH0" + firmado[firmado.index(":"):]  # {"prestamo":8} + la firma de antes
    signing.loads(falso, salt="renovar")
except signing.BadSignature as e:
    print("6) manipulado:", type(e).__name__, e)
```

```text
1) Ana ve: {'vistos': [3, 7]} | su cookie: 1ays8fcemkqe…
2) Set-Cookie: expires=Thu, 05 Nov 2026 09:19:45 GMT; HttpOnly; Max-Age=1209600; Path=/; SameSite=Lax
3) en la BD: {'vistos': [3, 7]}
4) Luis (otro navegador): {'vistos': [9]}
5) firmado: eyJwcmVzdGFtbyI6N30:1xJoxd:TIM1DMOOHyB5FssbM5NrsowihL_B8ldV3QKrDLMePeY → {'prestamo': 7}
6) manipulado: BadSignature Signature "TIM1DMOOHyB5FssbM5NrsowihL_B8ldV3QKrDLMePeY" does not match
```

(El id, la fecha y la firma cambian en cada ejecución.)

Lo que tienes que ver:

- **La *cookie* de Ana no contiene `[3, 7]`**: solo un id aleatorio. Los datos están en `django_session`. Luis, con otro navegador (otro `Client`), tiene su propia *session*.
- **La *cookie* dura dos semanas** (`Max-Age=1209600`, el `SESSION_COOKIE_AGE` por defecto) y lleva `HttpOnly` y `SameSite=Lax`.
- **Lo firmado se lee** (`eyJwcmVzdGFtbyI6N30` es `{"prestamo":7}` en base64) **pero no se cambia**: con un 8 la firma ya no cuadra.
- Juega con ello: sustituye las dos líneas de la *view* por `request.session.setdefault("vistos", []).insert(0, pk)`. Ana ve `[3, 7]`, pero en la BD queda `{'vistos': [7]}`: al modificar una lista **dentro** de la *session*, Django no se entera y no la guarda (§2).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `SessionMiddleware` | Carga y guarda `request.session` en cada *request* | `request.session` no existe; el *login* tampoco funciona |
| Reasignar (`session["x"] = …`) o `session.modified = True` | Que Django sepa que hay cambios que guardar | Cambios que se pierden sin ningún error |
| *Session backend* (`cached_db` en producción) | Dónde viven los datos: base de datos, Redis o los dos | Una *query* por *request* (`db`), o todos pierden la *session* si se vacía Redis (`cache`) |
| `SESSION_COOKIE_HTTPONLY` / `SECURE` / `SAMESITE` | Que la *cookie* no se robe (XSS, HTTP plano) ni viaje desde otros sitios (CSRF) | Un *script* inyectado se lleva la *session* |
| `set_expiry()` / `SESSION_COOKIE_AGE` | Caducidad: "recordarme", cerrar al salir del navegador | *Sessions* abiertas semanas en un ordenador compartido |
| `clearsessions` (programado) | Borrar las *sessions* caducadas | Millones de filas muertas en `django_session` |
| `signing` / *signed cookies* | Datos sin tabla que el usuario no puede cambiar | Enlaces manipulables (`?prestamo=8`) |

### Dónde lo verás en Gastos

- **`usuarios/api/auth.py`** (módulos 35 y 71): Gastos guarda el ***refresh token*** JWT en una *cookie* con `httponly=True`, `samesite="Strict"`, `secure` en producción y un `path` limitado a `/api/v1/auth/` (`JWT_REFRESH_COOKIE` en `config/settings/base.py`). Son las mismas protecciones que la *cookie* de *session*.
- **`config/settings/prod.py`** (módulo 83): `SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True`.
- **`config/settings/base.py`** (módulo 71): `SessionMiddleware` sigue en el `MIDDLEWARE` (`AuthenticationMiddleware` lo necesita), pero ninguna *view* de Gastos guarda nada en la *session*: la API se autentica con JWT, también el *backoffice* (módulo 79).
- En la biblioteca de prácticas: los "vistos recientemente" (`catalogo/views.py`) y el enlace firmado de renovación (`prestamos/views.py`, con `signing`) del ejercicio.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Entrevista: "¿Qué guarda el navegador y qué guarda el servidor en una <i>session</i> de Django?"</summary>

El navegador, solo la *cookie* `sessionid` con un id aleatorio. El servidor, los datos (en `django_session`, en Redis o en ambos según el *session backend*). La excepción es el *backend* `signed_cookies`, que mete los datos firmados en la propia *cookie*.
</details>

<details>
<summary>2. Pones <code>socio_id</code> en una <i>signed cookie</i>. ¿Puede el usuario ver su valor? ¿Cambiarlo? ¿Puedes "cerrarle la sesión" desde el servidor?</summary>

Verlo, sí: firmado no es cifrado. Cambiarlo, no: la firma deja de cuadrar (`BadSignature`). Invalidarlo, tampoco: no hay nada en el servidor que borrar; solo caduca con `max_age` (o cambiando la `SECRET_KEY`, lo que invalida todo). Para una identidad, mejor una *session*.
</details>

<details>
<summary>3. Tras desplegar, todos los usuarios pierden la <i>session</i> cada vez que se reinicia Redis. ¿Qué <code>SESSION_ENGINE</code> tienes y cuál pondrías?</summary>

Tienes `cache`: los datos solo están en Redis. Pon `cached_db`: lee de la *cache* (rápido) y escribe también en la base de datos, así que si Redis se vacía, la *session* sigue ahí.
</details>

<details>
<summary>4. ¿Por qué <code>login()</code> cambia el id de la <i>session</i> (<code>cycle_key()</code>)?</summary>

Contra la *session fixation*: si un atacante consigue que uses un `sessionid` que él conoce (antes de entrar) y el id no cambiara al hacer *login*, él tendría tu *session* autenticada. Con un id nuevo, el que conocía ya no sirve.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: cómo funciona una *session* (§1), usarla y la trampa de los objetos *mutable* (§2), caducidad (§3), *session backends* (§4), seguridad de la *cookie* (§5) y *cookies* firmadas y `signing` (§6). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Cómo funciona una *session*

HTTP no tiene memoria (*stateless*): cada *request* es independiente. La *session* le da memoria al servidor:

```
1. Primera petición que guarda algo en la sesión
   → Django crea un registro de sesión con un id aleatorio
   → responde con la cookie  Set-Cookie: sessionid=abc123; HttpOnly; SameSite=Lax

2. Siguientes peticiones
   → el navegador envía  Cookie: sessionid=abc123
   → SessionMiddleware carga los datos y los pone en request.session
```

- **El navegador solo tiene el id**; los datos están en el servidor (salvo con el *backend* de *signed cookies*).
- La *session* de *login* (módulo 12) es simplemente una *session* con el id del usuario dentro (`_auth_user_id`).

---

## 2. Usar la *session*

`request.session` se comporta como un diccionario:

```python
def ver_libro(request, pk):
    libro = get_object_or_404(Libro, pk=pk)

    # "Vistos recientemente": los 5 últimos libros visitados
    vistos = request.session.get("vistos", [])
    if pk in vistos:
        vistos.remove(pk)
    vistos.insert(0, pk)
    request.session["vistos"] = vistos[:5]      # reasignar marca la sesión como modificada
    ...
```

```python
request.session["clave"] = valor
request.session.get("clave", por_defecto)
del request.session["clave"]
request.session.pop("clave", None)
"clave" in request.session
request.session.flush()            # borra todo y crea una sesión nueva (lo usa logout)
request.session.cycle_key()        # nuevo id, mismos datos (lo usa login)
```

> ⚠️ **Si modificas un objeto *mutable* dentro de la *session*, Django no se entera**:
> ```python
> request.session["carrito"].append(7)        # no se guarda
> request.session.modified = True             # ahora sí
> ```
> Lo más limpio es leer, modificar y **reasignar** (como en el ejemplo de "vistos").

Los valores se serializan con JSON (`SESSION_SERIALIZER` por defecto): solo tipos JSON. Nada de instancias de *model*, `datetime` o `Decimal` directamente (guarda ids e ISO *strings*).

---

## 3. Caducidad

| Setting | Por defecto | Efecto |
|---|---|---|
| `SESSION_COOKIE_AGE` | 2 semanas | Duración de la *session*, contada desde la última vez que se guardó |
| `SESSION_EXPIRE_AT_BROWSER_CLOSE` | `False` | Con `True`, la *cookie* se envía sin fecha de caducidad: el navegador la borra al cerrarse |
| `SESSION_SAVE_EVERY_REQUEST` | `False` | Guarda (y renueva la caducidad) en cada *request*: caducidad por inactividad |

La caducidad cuenta desde la **última vez que se guardó** la *session*, y se guarda cuando la modificas. Con los valores por defecto, un usuario que entra cada día pero no cambia nada en su *session* la pierde a las dos semanas del *login*. Con `SESSION_SAVE_EVERY_REQUEST = True` se guarda en cada *request*, y el plazo pasa a ser "dos semanas sin actividad" (a cambio de una escritura en la base de datos por *request*).

Por *session* concreta:

```python
request.session.set_expiry(60 * 30)   # 30 minutos desde el último cambio (de inactividad, con SESSION_SAVE_EVERY_REQUEST)
request.session.set_expiry(0)         # al cerrar el navegador
request.session.get_expiry_date()
```

Ejemplo: "Recordarme" en el *login*:

```python
if not form.cleaned_data.get("recordarme"):
    request.session.set_expiry(0)
```

Limpieza: las *sessions* caducadas se quedan en la base de datos hasta que ejecutas `manage.py clearsessions` (prográmalo con Celery Beat, módulo 26).

---

## 4. *Session backends*

| `SESSION_ENGINE` | Dónde se guarda | Notas |
|---|---|---|
| `django.contrib.sessions.backends.db` (por defecto) | Tabla `django_session` | Simple; una *query* por *request* |
| `django.contrib.sessions.backends.cache` | *Cache* (Redis) | Muy rápido; si se vacía la *cache*, todos pierden la *session* |
| `django.contrib.sessions.backends.cached_db` | *Cache* + BD | Lee de la *cache*, escribe en ambas. **Buena opción en producción** |
| `django.contrib.sessions.backends.signed_cookies` | En la *cookie*, firmada | Sin almacenamiento en servidor; el usuario puede **leer** los datos (no modificarlos); límite de 4 KB; no se puede invalidar desde el servidor |
| `django.contrib.sessions.backends.file` | Archivos | Casi nunca |

```python
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
# Requiere CACHES configurado con Redis (módulo 23)
```

---

## 5. Seguridad de la *session cookie*

```python
SESSION_COOKIE_HTTPONLY = True        # JavaScript no puede leerla (protege contra XSS)
SESSION_COOKIE_SECURE = True          # solo por HTTPS (en prod.py)
SESSION_COOKIE_SAMESITE = "Lax"       # no viaja en los POST o fetch que lanza otro sitio (protege contra CSRF)
SESSION_COOKIE_NAME = "sessionid"
SESSION_COOKIE_DOMAIN = None          # ".midominio.com" para compartirla entre subdominios
```

| `SameSite` | Clic en un enlace desde otro sitio (navegación `GET`) | `POST`, `fetch` o imagen lanzados desde otro sitio |
|---|---|---|
| `Strict` | no viaja (llegas sin sesión) | no viaja |
| `Lax` | viaja | no viaja |
| `None` | viaja | viaja (exige `Secure`) |

Si Angular y Django están en **el mismo dominio** (nginx sirve los dos, como haremos en el proyecto), la *session cookie* funciona sin más. Si están en dominios distintos, necesitas `SameSite=None; Secure`, CORS (*Cross-Origin Resource Sharing*) con *credentials* y CSRF configurado (módulo 29), o pasar a JWT (módulo 35).

---

## 6. *Cookies* normales y *signed cookies*

```python
# Escribir
respuesta.set_cookie("tema", "oscuro", max_age=60 * 60 * 24 * 365, samesite="Lax")

# Leer
tema = request.COOKIES.get("tema", "claro")

# Borrar
respuesta.delete_cookie("tema")
```

Una *cookie* normal la puede modificar el usuario. Si necesitas confiar en su valor (sin guardarlo en el servidor), **fírmala**:

```python
respuesta.set_signed_cookie("socio_id", "42", salt="preferencias", max_age=3600)

try:
    socio_id = request.get_signed_cookie("socio_id", salt="preferencias", max_age=3600)
except signing.BadSignature:
    socio_id = None
```

El `salt` de aquí **no** es el valor aleatorio de las contraseñas (módulo 12): es una etiqueta fija, no secreta, que separa usos. Un valor firmado con `salt="preferencias"` no pasa la verificación con `salt="renovacion"`, aunque la `SECRET_KEY` sea la misma: así, lo que firmaste para una cosa no sirve para otra. Usa un `salt` distinto para cada uso.

### El módulo `signing` para tus propios *tokens*

```python
from django.core import signing

token = signing.dumps({"prestamo": 7, "accion": "renovar"}, salt="renovacion")
datos = signing.loads(token, salt="renovacion", max_age=60 * 60 * 24)   # SignatureExpired si caduca
```

El *token* tiene tres partes separadas por `:`: los datos en base64, la hora de la firma y la firma. `max_age` compara esa hora con la actual. Útil para enlaces en emails ("renovar préstamo con un clic") sin crear tablas de *tokens*. El contenido va codificado (*encoded*), **no cifrado** (*encrypted*): no pongas secretos.

> 📝 Desde Django 6.1 las *signed cookies* usan una derivación del *salt* sin ambigüedades. Si actualizas un proyecto con *signed cookies* antiguas, `SIGNED_COOKIE_LEGACY_SALT_FALLBACK = True` las sigue aceptando durante la transición.

---

## ❌ Errores típicos

- Modificar una lista dentro de la *session* sin reasignarla ni marcar `modified`.
- Guardar objetos no serializables en la *session*.
- Datos sensibles en el *backend* `signed_cookies` (se pueden leer).
- No programar `clearsessions` y acumular millones de filas en `django_session`.
- `SESSION_COOKIE_SECURE = False` en producción.

---

## 🏋️ Ejercicio

1. Implementa "libros vistos recientemente" con la *session* y un *endpoint* `GET /catalogo/recientes/` que los devuelva.
2. Cambia el *backend* a `cached_db` cuando configures la *cache* con Redis (módulo 23) y comprueba en `redis-cli KEYS '*'` que las *sessions* aparecen.
3. Crea un enlace firmado de "renovar préstamo" con `signing.dumps` válido 24 horas y **de un solo uso**, y una *view* que lo valide: con `GET` muestra qué se renovaría y solo con `POST` renueva. La regla de negocio (solo préstamos activos y que aún no han vencido) va en un *service* `renovar()` de `prestamos/services.py`, para que la reutilicen la CBV del módulo 14, el admin del 18 y la API del 34.

<details>
<summary>Solución</summary>

**1.** En `catalogo/views.py`, `detalle_libro` registra la visita (en la rama `GET`: `registrar_visto(request, libro.pk)`) y una *view* nueva los devuelve:

```python
# ── Módulo 13: "vistos recientemente" en la sesión ──
MAX_VISTOS = 5


def registrar_visto(request, pk: int) -> None:
    vistos = [v for v in request.session.get("vistos", []) if v != pk]
    request.session["vistos"] = [pk, *vistos][:MAX_VISTOS]  # reasignar: Django marca la sesión


@require_GET
def recientes(request):
    ids = request.session.get("vistos", [])
    por_id = Libro.objects.prefetch_related("autores").in_bulk(ids)
    # en el orden de la sesión (el más reciente primero); los borrados desaparecen solos
    return JsonResponse({"results": [libro_a_dict(por_id[pk]) for pk in ids if pk in por_id]})
```

```python
# catalogo/urls.py
path("recientes/", views.recientes, name="recientes"),
```

`in_bulk(ids)` trae todos los libros en **una** *query* como diccionario `{pk: libro}`; luego se recorren en el orden de la *session*. Si un libro se ha borrado, simplemente no está en el diccionario.

**2.** Cuando configures la *cache* con Redis (módulo 23):

```python
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
```

```text
$ redis-cli -n 1 KEYS '*'
1) ":1:django.contrib.sessions.cached_db…"
```

El test `test_sesiones_en_cached_db` (más abajo, en `catalogo/tests/test_sesiones.py`) lo comprueba ya, con un Redis local (en la base 9, para no mezclar sus claves con las de desarrollo, que van en la 1) y `settings` de pytest-django (que cambia los ajustes solo durante ese test). Si no hay Redis levantado, `skipif` lo salta con su motivo en vez de fallar: la *suite* tiene que pasar en cualquier máquina (módulo 31), y el informe de pytest (`-ra`) te dice qué se ha saltado y por qué.

**3.** Primero la regla, en el *service* (junto a `prestar()` del módulo 09):

```python
# prestamos/services.py (añadido)
class PrestamoNoRenovable(Exception):
    pass


@transaction.atomic
def renovar(prestamo: Prestamo) -> Prestamo:
    """Amplía el plazo DURACION días. Solo préstamos activos y que aún no han vencido."""
    prestamo = Prestamo.objects.select_for_update().get(pk=prestamo.pk)
    if prestamo.estado != Prestamo.Estado.ACTIVO:
        raise PrestamoNoRenovable("Solo se renuevan préstamos activos.")
    if prestamo.fecha_limite < timezone.now():
        raise PrestamoNoRenovable("Un préstamo vencido no se renueva: devuélvelo.")
    prestamo.fecha_limite += Prestamo.DURACION
    prestamo.save(update_fields=["fecha_limite"])
    return prestamo
```

`select_for_update()` bloquea la fila hasta el final de la *transaction*: dos renovaciones simultáneas del mismo préstamo se ejecutan una detrás de otra (módulo 09). Después, la *view* del enlace:

```python
# prestamos/views.py
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from . import services
from .models import Prestamo

SALT_RENOVACION = "prestamos.renovacion"
VALIDEZ_RENOVACION = 60 * 60 * 24  # 24 horas


def generar_enlace_renovacion(request, prestamo: Prestamo) -> str:
    # la fecha límite va firmada: al renovar cambia y el mismo enlace deja de valer (un solo uso)
    datos = {"p": prestamo.pk, "f": int(prestamo.fecha_limite.timestamp())}
    token = signing.dumps(datos, salt=SALT_RENOVACION)
    return request.build_absolute_uri(reverse("prestamos:renovar", kwargs={"token": token}))


@require_http_methods(["GET", "POST"])
def renovar(request, token):
    """GET muestra qué se renovaría; solo POST renueva.

    Los clientes de correo y los antivirus abren los enlaces para analizarlos: si el GET
    renovase, el préstamo se renovaría sin que el socio lo pidiera.
    """
    try:
        datos = signing.loads(token, salt=SALT_RENOVACION, max_age=VALIDEZ_RENOVACION)
    except signing.SignatureExpired:
        return JsonResponse({"error": "El enlace ha caducado"}, status=410)
    except signing.BadSignature:
        return JsonResponse({"error": "Enlace no válido"}, status=400)
    prestamo = get_object_or_404(Prestamo, pk=datos["p"])
    if int(prestamo.fecha_limite.timestamp()) != datos["f"]:
        return JsonResponse({"error": "Este enlace ya se ha usado"}, status=410)
    if request.method == "GET":  # la página de confirmación lo muestra con un botón
        return JsonResponse(
            {
                "libro": prestamo.ejemplar.libro.titulo,
                "fecha_limite": prestamo.fecha_limite.isoformat(),
                "nueva_fecha_limite": (prestamo.fecha_limite + Prestamo.DURACION).isoformat(),
            }
        )
    try:
        prestamo = services.renovar(prestamo)  # la regla (activo y en plazo) vive en el service
    except services.PrestamoNoRenovable as error:
        return JsonResponse({"error": str(error)}, status=409)
    return JsonResponse({"nueva_fecha_limite": prestamo.fecha_limite.isoformat()})
```

```python
# prestamos/urls.py  (y en config/urls.py: path("prestamos/", include("prestamos.urls")))
from django.urls import path

from . import views

app_name = "prestamos"

urlpatterns = [
    path("renovar/<str:token>/", views.renovar, name="renovar"),
]
```

`<str:token>`: el *token* lleva `:` y caracteres de base64 URL-safe, que `str` acepta (solo excluye `/`).

Comprobado con tests (`uv add --dev time-machine redis` para mover el reloj y leer Redis):

```python
# catalogo/tests/test_sesiones.py
"""Ejercicio del módulo 13 (1 y 2)."""

import pytest
import redis

from catalogo.models import Libro

pytestmark = pytest.mark.django_db


@pytest.fixture
def libros():
    return [Libro.objects.create(titulo=f"Libro {i}", isbn=f"97884000000{i:02d}") for i in range(7)]


def test_vistos_recientemente(client, libros):
    assert client.get("/catalogo/recientes/").json() == {"results": []}
    for libro in [*libros[:6], libros[2]]:  # 6 distintos y vuelve al 2
        client.get(f"/catalogo/libros/{libro.pk}/")
    titulos = [x["titulo"] for x in client.get("/catalogo/recientes/").json()["results"]]
    assert titulos == ["Libro 2", "Libro 5", "Libro 4", "Libro 3", "Libro 1"]  # 5, sin repetir
    libros[5].delete()
    assert len(client.get("/catalogo/recientes/").json()["results"]) == 4
    # otro navegador (otra sesión) no ve nada
    from django.test import Client

    assert Client().get("/catalogo/recientes/").json() == {"results": []}


def redis_disponible() -> bool:
    try:
        return redis.Redis(db=9).ping()
    except redis.ConnectionError:
        return False


@pytest.mark.skipif(not redis_disponible(), reason="docker compose up -d redis")
def test_sesiones_en_cached_db(client, libros, settings):
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://localhost:6379/9",
        }
    }
    settings.SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
    client.get(f"/catalogo/libros/{libros[0].pk}/")
    claves = redis.Redis(db=9).keys("*")
    sesion = client.cookies["sessionid"].value
    assert any(
        sesion.encode() in clave for clave in claves
    )  # ":1:django.contrib.sessions.cached_db…<id>"
```

```python
# prestamos/tests/test_renovacion.py
"""Ejercicio del módulo 13 (3): enlace firmado de renovación."""

import pytest
import time_machine
from django.test import RequestFactory
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo
from prestamos.views import generar_enlace_renovacion
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def prestamo():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1")
    socio = Usuario.objects.create_user("ana@example.com")
    return Prestamo.objects.create(
        ejemplar=ejemplar, socio=socio, fecha_limite=timezone.now() + Prestamo.DURACION
    )


def test_renovar_con_enlace_firmado(client, prestamo):
    enlace = generar_enlace_renovacion(RequestFactory().get("/"), prestamo)
    assert enlace.startswith("http://testserver/prestamos/renovar/")
    limite = prestamo.fecha_limite
    r = client.get(enlace)  # lo que hace un cliente de correo al analizar el enlace
    assert r.status_code == 200 and r.json()["libro"] == "Dune"
    prestamo.refresh_from_db()
    assert prestamo.fecha_limite == limite  # el GET no renueva
    assert client.post(enlace).status_code == 200  # el botón de la página de confirmación
    prestamo.refresh_from_db()
    assert prestamo.fecha_limite == limite + Prestamo.DURACION


def test_enlace_manipulado_o_caducado(client, prestamo):
    enlace = generar_enlace_renovacion(RequestFactory().get("/"), prestamo)
    assert client.get(enlace[:-3] + "xyz/").status_code == 400  # firma rota
    with time_machine.travel(timezone.now() + timezone.timedelta(hours=25)):
        assert client.get(enlace).json() == {"error": "El enlace ha caducado"}


def test_el_enlace_vale_una_sola_vez(client, prestamo):
    enlace = generar_enlace_renovacion(RequestFactory().get("/"), prestamo)
    assert client.post(enlace).status_code == 200
    r = client.post(enlace)  # el mismo enlace otra vez: la fecha límite firmada ya no coincide
    assert r.status_code == 410 and r.json() == {"error": "Este enlace ya se ha usado"}


def test_un_prestamo_vencido_no_se_renueva(client, prestamo):
    prestamo.fecha_limite = timezone.now() + timezone.timedelta(hours=1)  # vence dentro de 1 h
    prestamo.save(update_fields=["fecha_limite"])
    enlace = generar_enlace_renovacion(RequestFactory().get("/"), prestamo)
    with time_machine.travel(timezone.now() + timezone.timedelta(hours=2)):
        r = client.post(enlace)  # el enlace aún vale (24 h), pero el préstamo ya ha vencido
    assert r.status_code == 409
    assert r.json() == {"error": "Un préstamo vencido no se renueva: devuélvelo."}
```

```text
$ uv run pytest -q catalogo/tests/test_sesiones.py prestamos/tests/test_renovacion.py
6 passed
```

- El *test client* de Django guarda las *cookies* entre *requests* como un navegador; un `Client()` nuevo es "otro navegador" sin *session*.
- `time_machine.travel(...)` adelanta el reloj 25 horas para comprobar la caducidad sin esperar.
- **Un solo uso sin tabla de *tokens***: el *payload* firmado lleva la fecha límite. Renovar la cambia, así que el mismo enlace ya no coincide (410). Si el *token* solo llevara el id, valdría para renovar una y otra vez durante 24 horas (*replay*). La regla general: **firma también algo del *state* que la acción modifica**.
- La *view* no decide si se puede renovar: llama a `services.renovar()`. Un préstamo vencido o devuelto da 409 con el mensaje del *service*, y la misma regla la usarán la CBV (módulo 14), el admin (módulo 18) y la API (módulo 34).
- ⚠️ Por qué el `GET` no renueva: los clientes de correo y los antivirus abren los enlaces para analizarlos, así que un enlace que **modificara** algo por `GET` renovaría el préstamo sin que el socio lo pidiera. El enlace abre una página (en Angular) que muestra el libro y la nueva fecha (el `GET`) con un botón que confirma con `POST` (con el *token* CSRF, módulo 29). El *test* lo comprueba: tras el `GET` la fecha no ha cambiado.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué guarda el navegador y qué guarda el servidor en una *session* de Django?
2. ¿Qué *session backend* usarías en producción y por qué?
3. ¿Por qué `HttpOnly` y `SameSite` en la *session cookie*?
4. ¿Diferencia entre una *signed cookie* y una *encrypted cookie*?
5. ¿Por qué Django rota el id de *session* al hacer *login*?
