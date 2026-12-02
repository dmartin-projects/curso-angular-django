# 29 · Seguridad

> **Objetivo:** conocer las protecciones que Django trae de serie y configurarlas bien para una API consumida por Angular: CSRF, CORS, XSS, **CSP nativa (Django 6.0)**, *clickjacking*, *SQL injection*, HTTPS y *headers*, contraseñas, *rate limiting*, subida de archivos, secretos y `check --deploy`. Con el OWASP (*Open Worldwide Application Security Project*) Top 10 como guía.
>
> **Documentación oficial:** [Seguridad en Django](https://docs.djangoproject.com/en/6.1/topics/security/) · [CSRF](https://docs.djangoproject.com/en/6.1/ref/csrf/) · [Content Security Policy](https://docs.djangoproject.com/en/6.1/ref/csp/) · [Deployment checklist](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/) · [Middleware de seguridad](https://docs.djangoproject.com/en/6.1/ref/middleware/#module-django.middleware.security) · [django-cors-headers](https://github.com/adamchainz/django-cors-headers) · [OWASP Top 10](https://owasp.org/www-project-top-ten/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de seguridad web: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Gastos guarda las cuentas de varias familias. Cinco formas reales de que alguien vea o toque lo que no debe, sin "hackear" nada:

1. **Cambiar un número en la URL.** Ana abre `/api/hogares/3/movimientos/` y prueba con `/api/hogares/4/…`. Si la *view* hace `Movimiento.objects.get(pk=pk)` sin filtrar por hogar, ve los gastos de otra familia. Se llama ***IDOR*** (*Insecure Direct Object Reference*) y es el fallo número 1 del OWASP Top 10.
2. **Una web ajena que actúa en tu nombre.** Ana tiene la sesión abierta en Gastos y entra en `malo.example`, que envía un formulario oculto a Gastos. El navegador **añade la *cookie* de *session* solo**, y Gastos cree que es Ana. Es ***CSRF*** (*Cross-Site Request Forgery*).
3. **Un texto que en realidad es código.** Alguien pone de concepto de un gasto `<script>…</script>`. Si se pinta sin escapar, el *script* se ejecuta en el navegador de los demás miembros. Es ***XSS*** (*Cross-Site Scripting*).
4. **Un buscador que se convierte en SQL.** Con `f"… WHERE nombre = '{q}'"`, escribir `x' OR '1'='1` devuelve **toda la tabla**. Es ***SQL injection***.
5. **Un despliegue con `DEBUG = True`.** Cualquier error enseña tus *settings*, tus *queries* y tus variables a quien lo provoque.

La buena noticia: **Django ya protege de casi todo por defecto** (ORM con parámetros, *autoescape*, `CsrfViewMiddleware`, *hash* de contraseñas). La mala: **cada protección se puede desactivar con una línea** (`|safe`, `@csrf_exempt`, `raw(f"…")`, `ALLOWED_HOSTS = ["*"]`). Este módulo es saber qué hace cada pieza para no romperla, y configurar las que dependen de ti: *headers* HTTPS, CORS, CSP y *authorization*.

### La idea en una imagen (1): defensa por capas

![Navegador, proxy, middleware de Django, view y ORM: cada capa con sus protecciones](img/29-capas.svg)

La idea es ***defense in depth***: ninguna capa es perfecta, así que se apilan. Si un `|safe` deja pasar un `<script>` (falla la capa de *templates*), la CSP hace que el navegador no lo ejecute (capa del navegador). Fíjate en que **varias defensas viven en el navegador**: Django solo le envía *headers* (CSP, HSTS —*HTTP Strict Transport Security*—, `SameSite`) diciéndole qué debe bloquear.

### La idea en una imagen (2): CSRF y CORS, que no son lo mismo

Son los dos conceptos que más se confunden en entrevistas, porque los dos hablan de "otra web".

![CSRF: la cookie de sesión viaja sola, pero malo.example no puede leer ni copiar el token csrftoken](img/29-csrf.svg)

![CORS: el navegador pregunta con un preflight y solo deja leer la response si la API lo permite](img/29-cors.svg)

| | CSRF | CORS |
|---|---|---|
| Qué es | Un **ataque**: otra web **envía** *requests* con tu *cookie* | Un **permiso**: qué otras webs pueden **leer** tus *responses* desde JavaScript |
| Quién lo aplica | Django (`CsrfViewMiddleware`) | El **navegador**, según las *headers* `Access-Control-*` de tu API |
| Te afecta si… | Autenticas con *cookies* (*session*) | Angular y la API están en **orígenes distintos** |
| Con JWT en la *header* `Authorization` | No aplica: el navegador no añade esa *header* solo | Sigue aplicando |
| Si lo configuras mal | Otra web borra la cuenta de tu usuario | `CORS_ALLOW_ALL_ORIGINS` + credenciales: cualquier web lee los datos de tus usuarios |

La analogía de CSRF: la *cookie* es **la llave de casa que llevas siempre encima**; cualquiera que te haga entrar por la puerta la abre contigo. El *token* CSRF es **un código que solo se ve desde dentro**: quien te empuja desde fuera no lo conoce. Y CORS no es una cerradura: es la lista de vecinos a los que el portero (el navegador) deja **mirar** por la ventana.

### Pruébalo: CSRF con una *session* de verdad, y una *SQL injection*

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/29-seguridad/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `seguridad_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/29-seguridad && cd ~/cursos/labs/29-seguridad
# crea seguridad_lab.py con el código de abajo
uv run --with "django==6.1.*" python seguridad_lab.py
```

```python
# seguridad_lab.py — CSRF con una sesión de verdad, y SQL injection con y sin parámetros
import django
from django.conf import settings

settings.configure(ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"], SECRET_KEY="lab",
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "django.contrib.sessions"],
                   MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                               "django.middleware.csrf.CsrfViewMiddleware",
                               "django.contrib.auth.middleware.AuthenticationMiddleware"])
django.setup()
from django.contrib.auth.models import User
from django.core.management import call_command
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.test import Client
from django.urls import path

def pagina(request):                       # una página de Gastos: fija la cookie csrftoken
    get_token(request)
    return HttpResponse("ok")

def borrar_cuenta(request):                # una acción que cambia datos, protegida por sesión
    return HttpResponse(f"cuenta de {request.user} borrada")

urlpatterns = [path("", pagina), path("borrar/", borrar_cuenta)]
call_command("migrate", verbosity=0)
ana = User.objects.create_user("ana", password="x")
User.objects.create_user("luis", password="y")

navegador = Client(enforce_csrf_checks=True)     # el Client normal de los tests se salta el CSRF
navegador.force_login(ana)                       # Ana tiene su cookie de sesión
print("POST desde malo.example:", navegador.post("/borrar/").status_code)
navegador.get("/")                               # Angular carga Gastos y lee la cookie csrftoken
token = navegador.cookies["csrftoken"].value
print("POST desde Angular:     ", navegador.post("/borrar/", headers={"x-csrftoken": token}).content.decode())

q = "nadie' OR '1'='1"                            # lo que escribe un atacante en un buscador
mal = User.objects.raw(f"SELECT * FROM auth_user WHERE username = '{q}'")
bien = User.objects.raw("SELECT * FROM auth_user WHERE username = %s", [q])
print("f-string:  ", [u.username for u in mal])
print("parámetros:", [u.username for u in bien])
```

```text
POST desde malo.example: 403
POST desde Angular:      cuenta de ana borrada
f-string:   ['ana', 'luis']
parámetros: []
```

Lo que tienes que ver:

- **Las dos *requests* llevan la *cookie* de *session* de Ana.** Solo cambia la *header* `X-CSRFToken`, que únicamente puede poner quien lee la *cookie* `csrftoken`: código que corre en el dominio de Gastos (Angular).
- **Rómpelo a propósito:** pon `@csrf_exempt` encima de `borrar_cuenta` (`from django.views.decorators.csrf import csrf_exempt`). La primera línea pasa a `200`: la web ajena borra la cuenta. Es el "lo quité porque daba error" de los Errores típicos.
- **La *SQL injection*:** con la *f-string*, la comilla del atacante cierra el texto y `OR '1'='1'` hace verdadera la condición: salen **todos** los usuarios. Con `%s` y una lista, el *driver* trata `q` como un valor, nunca como SQL.
- En un navegador moderno, la *cookie* con `SameSite=Lax` ya frena muchos CSRF; el *token* es la defensa que no depende del navegador.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *QuerySet* filtrado por propietario | IDOR: el id de otro en la URL | Cualquier usuario autenticado ve los datos de cualquiera |
| ORM / `raw(sql, [params])` | *SQL injection* | Un buscador devuelve o borra toda la tabla |
| *Autoescape* (sin `\|safe` con datos del usuario) | XSS en el HTML | El *script* de un usuario se ejecuta en el navegador de otro |
| CSP (`SECURE_CSP`) | Segunda línea contra XSS | Un XSS que se cuele roba *tokens* o datos |
| `CsrfViewMiddleware` + `X-CSRFToken` | CSRF con *cookies* de *session* | Otra web actúa en nombre del usuario |
| CORS (`django-cors-headers`) | Que solo tu *frontend* lea la API desde otro origen | O Angular no puede leer nada, o (`ALLOW_ALL` + credenciales) cualquier web puede |
| `SECURE_SSL_REDIRECT`, HSTS, *cookies* `Secure` | Todo por HTTPS | Contraseñas y *cookies* viajando en claro por la wifi del bar |
| `ALLOWED_HOSTS` | *Host header injection* | Enlaces de "recuperar contraseña" que apuntan al dominio del atacante |
| Argon2 + *password validators* | Contraseñas robadas inservibles | Una filtración de la BD = todas las contraseñas |
| *Throttling* / django-axes | Fuerza bruta en el *login* | Millones de intentos de contraseña |
| `DEBUG = False` + `check --deploy` | No enseñar tripas y no olvidar ajustes | La página de error amarilla con tus secretos |

### Dónde lo verás en Gastos

- **`hogares/permissions.py`** (módulo 73): `RolEnHogar` comprueba el rol del usuario en el hogar de la URL, y `DelHogarViewSet.get_queryset()` (`finanzas/api/views.py`) filtra **siempre** por ese hogar. Es la defensa contra el IDOR del ejemplo 1.
- **`config/settings/prod.py`** (módulo 83): `SECURE_SSL_REDIRECT`, HSTS (empezando en 3600 s), *cookies* `Secure`, `CSRF_TRUSTED_ORIGINS`.
- **`infra/Caddyfile`** (módulo 83): la CSP de la SPA y las demás *headers* las pone Caddy, que sirve Angular y la API **bajo el mismo dominio**: por eso Gastos no necesita CORS.
- Gastos autentica con JWT en `Authorization` (módulo 35), así que el CSRF solo importa donde viaja una *cookie*: el *refresh token*. Por eso `JWT_REFRESH_COOKIE` (`config/settings/base.py`, módulo 71) es `HttpOnly`, `SameSite=Strict` y con `path` limitado a `/api/v1/auth/`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tu API usa JWT en la <i>header</i> <code>Authorization</code>. ¿Necesitas protección CSRF? ¿Y CORS?</summary>

CSRF no: el navegador no añade esa *header* solo, así que una web ajena no puede enviar *requests* autenticadas. CORS sí, si Angular está en otro origen: sin las *headers* `Access-Control-*`, el navegador no deja a Angular leer las *responses*.
</details>

<details>
<summary>2. Activas CORS solo para <code>app.example.com</code>. ¿Está protegida tu API frente a un script con <code>curl</code>?</summary>

No. CORS lo aplica **el navegador**; `curl` lo ignora. CORS no es *authentication* ni *authorization*: para eso están los *permissions* y el filtrado de los *QuerySets*.
</details>

<details>
<summary>3. Angular y Django ya escapan el HTML. ¿Para qué una CSP?</summary>

Para cuando algo falle: un `|safe` o un `bypassSecurityTrustHtml` mal puestos, una librería con un *bug*. La CSP le dice al navegador que no ejecute *scripts* que no vengan de tu dominio (o sin el *nonce* de esa *response*). Es *defense in depth*.
</details>

<details>
<summary>4. <code>/api/prestamos/42/</code> devuelve 404 a un socio que no es el dueño, en vez de 403. ¿Por qué es mejor?</summary>

Con un 403 confirmas que el préstamo 42 existe; con un 404, el *QuerySet* filtrado ni lo encuentra y no revelas nada. Sale solo si la *view* busca dentro de `Prestamo.objects.filter(socio=request.user)`.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: lo que Django ya hace (§1), la *SQL injection* (§2), CSRF con una SPA (§3), CORS (§4), XSS y la CSP nativa de Django 6 (§5), HTTPS y *headers* (§6), contraseñas (§7), *rate limiting* (§8), subida de archivos (§9), secretos (§10), la *authorization* y el IDOR (§11), `check --deploy` (§12) y otros detalles (§13).

---

## 1. Lo que Django ya hace por ti

| Ataque | Protección de Django | Cómo puedes romperla |
|---|---|---|
| *SQL injection* | El ORM parametriza todo | `raw()`/`extra()`/`cursor.execute()` con f-strings |
| XSS | *Autoescape* en *templates* | `\|safe`, `mark_safe`, `format_html(f"<b>{nombre}</b>")` (la *f-string* interpola antes de que `format_html` pueda escapar; lo correcto es `format_html("<b>{}</b>", nombre)`) |
| CSRF | `CsrfViewMiddleware` + token | `@csrf_exempt` sin otra protección |
| *Clickjacking* (tu página, invisible dentro de un `<iframe>` de otra web: el usuario cree pulsar un botón de ellos y pulsa uno tuyo) | `XFrameOptionsMiddleware` (`DENY`) | Quitarlo |
| Contraseñas | *Hash* PBKDF2/Argon2 + *validators* | Guardar contraseñas propias en claro |
| *Host header injection* | `ALLOWED_HOSTS` | `ALLOWED_HOSTS = ["*"]` |
| *Sessions* | *Cookie* con una clave aleatoria (los datos, en la BD), `HttpOnly` | `SESSION_COOKIE_HTTPONLY = False` |

## 2. *SQL injection*

```python
# ❌ NUNCA
Libro.objects.raw(f"SELECT * FROM catalogo_libro WHERE titulo = '{q}'")
cursor.execute("... WHERE titulo = '%s'" % q)

# ✅ parámetros: el driver escapa
Libro.objects.raw("SELECT * FROM catalogo_libro WHERE titulo = %s", [q])
cursor.execute("SELECT ... WHERE titulo = %s", [q])
```

Ojo también con nombres de columnas que vienen del usuario (`order_by(request.GET["orden"])`): valida contra una *allowlist* (lo hicimos en el módulo 04 y lo hará DRF con `ordering_fields`).

## 3. CSRF con una SPA

El CSRF engaña al navegador para que envíe una *request* **con las *cookies* del usuario** a tu sitio. Por eso solo afecta a la *authentication* **por *cookies*** (*session*). Antes, los tres atributos de una *cookie* de los que depende medio módulo:

| Atributo | Qué le dice al navegador | Frena |
|---|---|---|
| `HttpOnly` | JavaScript no puede leerla | Robo de la *session* por XSS. `csrftoken` no lo lleva: Angular tiene que leerla |
| `Secure` | Solo se envía por HTTPS | Que viaje en claro |
| `SameSite=Lax` (por defecto en Django) | No se envía en un `POST` ni en un `fetch` desde otro *site*; sí al seguir un enlace | La mayoría de los CSRF |
| `SameSite=Strict` | Tampoco al llegar desde un enlace de otro *site* | CSRF también en `GET`; la usa la *cookie* del *refresh token* de Gastos |
| `SameSite=None; Secure` | Se envía siempre | Nada: solo si de verdad necesitas *cookies* entre *sites* |

Y según cómo se autentique la API:

| *Authentication* de la API | ¿CSRF? |
|---|---|
| JWT en la *header* `Authorization` | No aplica (el navegador no añade la *header* solo). DRF no comprueba CSRF |
| *Session* de Django (*cookie*) | **Sí**: Angular debe enviar el *token* |

Si usas *session* con Angular (mismo dominio):

```python
CSRF_COOKIE_HTTPONLY = False            # Angular necesita leerla (es el valor por defecto)
CSRF_COOKIE_NAME = "csrftoken"
CSRF_HEADER_NAME = "HTTP_X_CSRFTOKEN"
CSRF_TRUSTED_ORIGINS = ["https://gastos.example.com"]
```

- **La *cookie* `csrftoken` no aparece sola.** Django la envía cuando una *view* pide el *token* (`get_token()`, que llama el `{% csrf_token %}` de una plantilla). Con la SPA servida por nginx, ninguna página de Django lo hace: Angular no tiene *cookie* que leer y el primer `POST` da 403. Se resuelve con un *endpoint* que Angular llama al arrancar:

  ```python
  from django.http import HttpResponse
  from django.views.decorators.csrf import ensure_csrf_cookie


  @ensure_csrf_cookie                # fuerza el Set-Cookie: csrftoken
  def csrf(request):                 # GET /api/csrf/
      return HttpResponse(status=204)
  ```

  La biblioteca y Gastos no lo necesitan: Angular se autentica con JWT (módulo 35).
- **`CSRF_TRUSTED_ORIGINS`.** Además del *token*, Django compara la *header* `Origin` de cada `POST` con el host de la *request*. Si no coinciden (Angular en `app.` y la API en `api.`, o un *proxy* que cambia el `Host`), responde 403 salvo que ese origen esté en la lista. Con todo bajo el mismo dominio y el *proxy* bien configurado, puede ir vacía.

Angular lo hace automáticamente con `withXsrfConfiguration({cookieName: 'csrftoken', headerName: 'X-CSRFToken'})` (módulo 51). Desarrollaremos *session* frente a JWT en el módulo 35.

> `@csrf_exempt` solo cuando la *request* **no** viene de un navegador con *session* y tiene otra protección (un *webhook* firmado, módulo 27).

## 4. CORS

Un ***origin*** es esquema + host + puerto; un ***site***, a grandes rasgos, el dominio registrado (`example.com`), sin mirar subdominios ni puertos. CORS mira el *origin*; `SameSite`, el *site*:

| Desde `https://app.example.com` a… | ¿Mismo *origin*? | ¿Mismo *site*? |
|---|---|---|
| `https://app.example.com/api/` | Sí | Sí |
| `https://api.example.com` | **No** (otro host) → CORS | Sí → la *cookie* `SameSite=Lax` viaja |
| `http://localhost:8000`, desde `http://localhost:4200` | **No** (otro puerto) → CORS | Sí |
| `https://malo.example` | No | **No** |

Antes de una *request* "no simple" (con JSON, con `Authorization`, un `PUT` o un `DELETE`), el navegador envía un ***preflight***: un `OPTIONS` que pregunta si ese origen, ese método y esas *headers* están permitidos. Lo contesta `CorsMiddleware`, y por eso va arriba del todo.

Si Angular está en `https://app.example.com` y la API en `https://api.example.com`, son **orígenes distintos** (*cross-origin*) y el navegador bloquea las *responses* salvo que la API lo permita con *headers* CORS.

```bash
uv add django-cors-headers
```

```python
INSTALLED_APPS += ["corsheaders"]
MIDDLEWARE = ["corsheaders.middleware.CorsMiddleware", *MIDDLEWARE]    # lo más arriba posible

# dev.py
CORS_ALLOWED_ORIGINS = ["http://localhost:4200"]
# prod.py
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True         # solo si envías cookies entre orígenes
CORS_URLS_REGEX = r"^/api/.*$"
```

- ❌ `CORS_ALLOW_ALL_ORIGINS = True` con credenciales: cualquier web podría usar la *session* de tus usuarios.
- **CORS no es *authentication* ni protege tu API**: solo indica al navegador qué webs pueden leer las *responses*. `curl` lo ignora.
- En desarrollo puedes evitar CORS con el *proxy* de Angular (`proxy.conf.json`, módulo 51); en producción, si sirves Angular y la API **bajo el mismo dominio** con nginx (`/` → Angular, `/api/` → Django), no hay CORS que configurar. Es lo que haremos.

## 5. XSS y Content Security Policy (Django 6.0)

Angular escapa por defecto lo que pintas (módulo 60), y Django escapa en *templates*. La **CSP** es la segunda línea de defensa: una *header* que dice al navegador **de dónde puede cargar scripts, estilos, imágenes…** Si un atacante consigue inyectar un `<script>`, el navegador no lo ejecuta.

Desde Django 6.0 hay soporte nativo:

```python
from django.utils.csp import CSP

MIDDLEWARE += ["django.middleware.csp.ContentSecurityPolicyMiddleware"]

SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],          # scripts propios o con el nonce de esta respuesta
    "style-src": [CSP.SELF, CSP.NONCE],           # CSS propio o un <style> con el nonce, como los scripts
    "img-src": [CSP.SELF, "data:", "https://covers.openlibrary.org"],
    "connect-src": [CSP.SELF],                    # con WebSockets en otro host, añade su wss://
    "frame-ancestors": [CSP.NONE],                # equivale a X-Frame-Options: DENY
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
}

# Para probar sin romper nada: solo informa (en la consola del navegador o a un endpoint)
SECURE_CSP_REPORT_ONLY = {**SECURE_CSP, "report-uri": "/csp-report/"}
```

| Directiva | Qué controla |
|---|---|
| `default-src` | Todo lo que no tenga directiva propia |
| `script-src` | JavaScript |
| `style-src` | CSS |
| `img-src` | Imágenes |
| `connect-src` | Adónde puede llamar `fetch`, XHR o un WebSocket: tu API y, si Channels va en otro host, su `wss://…` |
| `frame-ancestors` | Quién puede meterte en un `<iframe>` |
| `object-src` | *Plugins* (`<object>`, `<embed>`): siempre `none` |
| `base-uri` | Impide cambiar con `<base>` la base de las URLs relativas |

- `CSP.NONCE`: Django genera un valor aleatorio por *response*; en *templates* lo usas con el *context processor* `django.template.context_processors.csp` → `<script nonce="{{ csp_nonce }}">`.
- Por *view*: *decorators* `@csp_override({...})` y `@csp_report_only_override({...})` (`django.views.decorators.csp`).
- Estrategia: empieza en ***report-only***, revisa qué se bloquearía, ajusta y pasa a obligatoria (*enforce*).

> Con el *frontend* servido por nginx (no por Django), la CSP de la **SPA** la pone nginx (módulo 65). La de Django protege el admin, las páginas de error y las *responses* de la API.

## 6. HTTPS y *security headers*

```python
# prod.py
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")   # detrás de nginx/Caddy (que hace TLS)
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365      # empieza con 3600 hasta comprobar que todo va por HTTPS
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True            # por defecto
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_SAMESITE = "Lax"
```

| *Setting* | *Header* o efecto | Qué evita |
|---|---|---|
| `SECURE_PROXY_SSL_HEADER` | Django se fía de `X-Forwarded-Proto` para saber que el usuario vino por HTTPS: detrás del *proxy*, Django recibe HTTP | Sin él, `SECURE_SSL_REDIRECT` redirige en bucle |
| `SECURE_SSL_REDIRECT` | Redirige HTTP a HTTPS | Navegar en claro |
| `SECURE_HSTS_*` | `Strict-Transport-Security`: el navegador ni intenta HTTP durante N segundos. `PRELOAD` da permiso para entrar en la lista que los navegadores traen de fábrica (casi imposible de deshacer) | Que alguien intercepte la primera *request* por HTTP |
| `SECURE_CONTENT_TYPE_NOSNIFF` | `X-Content-Type-Options: nosniff`: el navegador no adivina el tipo de un archivo | Que un `.txt` subido se ejecute como *script* |
| `SECURE_REFERRER_POLICY` | `Referrer-Policy` | Enviar tus URLs (con sus parámetros) a otros sitios |
| `SECURE_CROSS_ORIGIN_OPENER_POLICY` | `Cross-Origin-Opener-Policy` | Que una ventana abierta desde otro sitio controle la tuya |
| `X_FRAME_OPTIONS` | `X-Frame-Options: DENY` | *Clickjacking* (tu página dentro de un `<iframe>` ajeno) |
| `*_COOKIE_SECURE`, `SESSION_COOKIE_SAMESITE` | Los atributos de la tabla del §3 | |

> ⚠️ `SECURE_PROXY_SSL_HEADER` **solo** si tu *proxy* siempre establece (y sobrescribe) esa *header*; si no, un cliente podría falsificarla.

> ⚠️ HSTS es difícil de deshacer: el navegador recordará "solo HTTPS" durante `SECURE_HSTS_SECONDS`. Sube el valor poco a poco.

## 7. Contraseñas y cuentas

Django no guarda la contraseña: guarda un *hash* con *salt* (un valor aleatorio por usuario, para que dos contraseñas iguales den *hashes* distintos) calculado con un algoritmo **lento a propósito**, para que quien robe la BD tenga que gastar ese tiempo en cada intento. Argon2 además exige mucha memoria, lo que encarece atacarlo con GPU; PBKDF2 solo exige CPU.

```python
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",    # uv add "django[argon2]"
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",    # para verificar los antiguos (se re-hashean al entrar)
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
```

- Mensajes de *login* **genéricos** ("credenciales incorrectas"), sin revelar si el email existe.
- Lo mismo en "recuperar contraseña": "si el email existe, te hemos enviado un enlace".
- Y en el registro: la misma respuesta para un email nuevo o ya registrado, y la contraseña se elige desde el enlace del email, nunca en el formulario de registro (*account pre-hijacking*, módulos 12 y 35).
- Limita intentos (sección 8). Para 2FA: django-otp o django-allauth (módulo 12).

## 8. *Rate limiting* (fuerza bruta y abuso)

Tres capas, cada una contra una cosa:

- En el *proxy*: `limit_req` de nginx (módulo 65), antes de que la *request* llegue a Python. Frena el volumen.
- En la API: los *throttles* de DRF (módulo 36) por usuario/IP y por *endpoint* (*login* más estricto: 5 por minuto). Frenan la prisa, pero se reinician cada minuto: a 5 por minuto, un atacante prueba 7.200 contraseñas al día contra la misma cuenta.
- **En la cuenta: bloquear tras N intentos fallidos.** Lo hace **django-axes**: cuenta los fallos de cada combinación de usuario e IP y, al llegar al límite, rechaza esa combinación durante un tiempo, **aunque la contraseña sea la buena**. Vale para todo lo que pase por `authenticate()`: el *admin*, un formulario de *login* y el *login* de la API (módulo 35).

```bash
uv add "django-axes>=9.0"
```

```python
# config/settings/base.py
THIRD_PARTY_APPS = [..., "axes"]                      # sus tablas: los intentos (AccessAttempt)
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",            # el primero: rechaza a los bloqueados antes que nadie
    "usuarios.backends.EmailONumeroSocioBackend",
    ...
]
MIDDLEWARE = [..., "axes.middleware.AxesMiddleware"]  # el último: convierte el rechazo en la respuesta de bloqueo

# ── Bloqueo por intentos fallidos de login (módulo 29, django-axes) ──
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)  # se desbloquea solo; antes, con axes_reset_username
# Por usuario E IP: con solo el usuario, cualquiera bloquearía desde fuera la cuenta de otro
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True  # entrar bien pone el contador a cero
AXES_USERNAME_CALLABLE = "core.seguridad.usuario_del_intento"
AXES_CLIENT_IP_CALLABLE = "core.seguridad.ip_del_cliente"
AXES_LOCKOUT_CALLABLE = "core.seguridad.respuesta_de_bloqueo"
IP_NUM_PROXIES = env.int("IP_NUM_PROXIES", default=0)  # 1 detrás de Caddy o nginx (prod.py)
```

Las decisiones:

| Ajuste | Por qué |
|---|---|
| **Usuario + IP** (`AXES_LOCKOUT_PARAMETERS`) | Con solo el usuario, cualquiera bloquearía la cuenta de otro desde su casa con cinco intentos: una denegación de servicio. Con solo la IP, un atacante con muchas IPs (una *botnet*) no se frena por cuenta. La combinación frena al que insiste contra una cuenta sin dejar fuera al dueño, que entra desde otra IP |
| **Bloqueo temporal** (15 minutos) | Uno permanente obliga a desbloquear a mano cada vez que alguien se equivoca; uno corto deja otra vez 5 intentos cada 15 minutos (480 al día en vez de 7.200) |
| **Entrar bien reinicia la cuenta** (`AXES_RESET_ON_SUCCESS`) | Equivocarse dos veces un lunes y dos el martes no debe bloquear a nadie |
| **El usuario, en minúsculas** | El *login* no distingue mayúsculas en el email: `Ana@x.com` y `ana@x.com` son la misma cuenta y deben contar juntos |
| **La IP real detrás del proxy** | Detrás de Caddy o nginx, `REMOTE_ADDR` es la del *proxy*: todos los intentos vendrían de la misma IP. La real es la que añade el último *proxy* en `X-Forwarded-For` (las anteriores las puede escribir el cliente). Es la misma regla que el `NUM_PROXIES` de DRF (módulo 36) |

```python
# core/seguridad.py
# core/seguridad.py — bloqueo por intentos fallidos de login, con django-axes (módulo 29)
from axes.helpers import get_cool_off
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.utils.translation import gettext as _


def usuario_del_intento(request, credentials) -> str | None:
    """El usuario de un intento de login, en minúsculas: "Ana@x.com" y "ana@x.com" entran a la
    misma cuenta (email__iexact) y cuentan como la misma. Llega como username (el admin, el
    formulario de login) o como email (el login de la API, módulo 35)."""
    # sin credentials (la signal user_logged_in), el cuerpo: el de DRF (data) o el del formulario
    datos = credentials or getattr(request, "data", None) or request.POST
    valor = datos.get("username") or datos.get("email")
    return valor.strip().lower() if valor else None


def ip_del_cliente(request) -> str:
    """La IP de quien intenta entrar. Detrás de N proxies (IP_NUM_PROXIES: 1 con Caddy o nginx en
    producción), la que añadió el último proxy en X-Forwarded-For: las anteriores las puede poner
    el propio cliente. Sin esto, todos los intentos vendrían de la IP del proxy."""
    n = settings.IP_NUM_PROXIES
    reenviadas = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
    reenviadas = [ip for ip in reenviadas if ip]
    if n and reenviadas:
        return reenviadas[-min(n, len(reenviadas))]
    return request.META.get("REMOTE_ADDR", "")


def respuesta_de_bloqueo(request, original_response=None, credentials=None):
    """Lo que recibe quien ha superado los intentos (429, con Retry-After). En la API, JSON."""
    segundos = int(get_cool_off(request).total_seconds())
    mensaje = _("Demasiados intentos fallidos. Vuelve a intentarlo dentro de %(minutos)d minutos.")
    mensaje %= {"minutos": max(1, segundos // 60)}
    cabeceras = {"Retry-After": str(segundos)}
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": mensaje}, status=429, headers=cabeceras)
    return HttpResponse(mensaje, status=429, headers=cabeceras, content_type="text/plain")
```

`respuesta_de_bloqueo` responde **429 con `Retry-After`** (los segundos que faltan), en texto para el *admin* y en JSON para la API; el módulo 38 lo pasa al formato de errores de la API. Desbloquear antes de tiempo: `uv run python manage.py axes_reset_username ana@example.com` (o desde el *admin*, en *Access attempts*).

> ⚠️ `authenticate()` necesita la `request` (`AxesStandaloneBackend` la usa para la IP y para contar): sin ella, `AxesBackendRequestParameterRequired`. Las *views* de Django y DRF ya la pasan. En los tests, `client.login(request=HttpRequest(), username=…, password=…)` y `authenticate(request, username=…, password=…)`; `client.force_login()` no autentica, así que no cuenta.

```python
# core/tests/test_bloqueo_login.py
"""Módulo 29: bloqueo por intentos fallidos de login (django-axes), por usuario e IP."""

from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.utils import timezone

pytestmark = pytest.mark.django_db
LOGIN = "/admin/login/"


@pytest.fixture
def ana(django_user_model):
    return django_user_model.objects.create_user(
        email="ana@example.com", password="clave-segura-123", is_staff=True
    )


def entrar(client, password, email="ana@example.com", ip="203.0.113.7"):
    datos = {"username": email, "password": password, "next": "/admin/"}
    return client.post(LOGIN, datos, REMOTE_ADDR=ip)


def test_cinco_fallos_bloquean_incluso_con_la_contrasena_buena(client, ana):
    for _ in range(4):
        assert entrar(client, "mal").status_code == 200  # el formulario, con su error
    assert entrar(client, "mal").status_code == 429  # el quinto ya responde el bloqueo
    r = entrar(client, "clave-segura-123")
    assert r.status_code == 429 and int(r["Retry-After"]) == 15 * 60
    assert "Demasiados intentos" in r.content.decode()


def test_el_bloqueo_es_por_usuario_e_ip(client, ana):
    for _ in range(5):
        entrar(client, "mal")
    # desde otra IP, Ana entra: nadie puede bloquear su cuenta desde fuera (denegación de servicio)
    assert entrar(client, "clave-segura-123", ip="198.51.100.4").status_code == 302


def test_mayusculas_y_minusculas_son_la_misma_cuenta(client, ana):
    for email in ("ana@example.com", "ANA@example.com", "Ana@Example.com", "ana@EXAMPLE.com"):
        entrar(client, "mal", email=email)
    entrar(client, "mal", email="AnA@example.com")
    assert entrar(client, "clave-segura-123").status_code == 429


def test_entrar_bien_pone_el_contador_a_cero(client, ana):
    for _ in range(4):
        entrar(client, "mal")
    assert entrar(client, "clave-segura-123").status_code == 302
    assert not AccessAttempt.objects.exists()


def test_pasado_el_bloqueo_se_puede_volver_a_entrar(client, ana):
    for _ in range(5):
        entrar(client, "mal")
    AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
    assert entrar(client, "clave-segura-123").status_code == 302


def test_detras_del_proxy_cuenta_la_ip_real(client, ana, settings):
    settings.IP_NUM_PROXIES = 1
    for i in range(5):  # cada uno con una X-Forwarded-For falsa a la izquierda: no le sirve
        client.post(
            LOGIN,
            {"username": "ana@example.com", "password": "mal"},
            REMOTE_ADDR="10.0.0.2",  # el proxy
            HTTP_X_FORWARDED_FOR=f"1.1.1.{i}, 203.0.113.7",
        )
    r = client.post(
        LOGIN,
        {"username": "ana@example.com", "password": "clave-segura-123"},
        REMOTE_ADDR="10.0.0.2",
        HTTP_X_FORWARDED_FOR="203.0.113.7",
    )
    assert r.status_code == 429
```

## 9. Subida de archivos

Repaso del módulo 20, que es una fuente clásica de vulnerabilidades:

- Valida **tipo real** (contenido, no la extensión ni el `Content-Type` que envía el cliente) y **tamaño** (`DATA_UPLOAD_MAX_MEMORY_SIZE`, `FILE_UPLOAD_MAX_MEMORY_SIZE` y `client_max_body_size` en nginx).
- Nombres de archivo generados por ti (UUID), nunca el del usuario tal cual (*path traversal*).
- Archivos privados fuera de `MEDIA` pública: *signed URLs* o `X-Accel-Redirect` con *permissions*.
- No sirvas archivos subidos desde tu dominio principal con `Content-Type` HTML/SVG (XSS); `Content-Disposition: attachment` para descargas.
- Imágenes: reabrirlas con Pillow (descarta contenido malicioso incrustado) y limitar dimensiones (bombas de descompresión).

## 10. Secretos y datos sensibles

- `SECRET_KEY`, credenciales y claves de APIs solo en variables de entorno. Si una se filtra en git, **rótala** (borrar el *commit* no basta).
- `SECRET_KEY_FALLBACKS` permite rotar la `SECRET_KEY` sin invalidar *sessions* al instante.
- `DEBUG = False` en producción: con `DEBUG = True` las páginas de error muestran *settings*, *queries* y variables.
- Filtra datos sensibles de los informes de error: `@sensitive_variables("password")`, `@sensitive_post_parameters("password")`; y en Sentry, no actives la recogida de datos personales (por defecto no se envían; módulo 30).
- Datos personales (RGPD, Reglamento General de Protección de Datos): guarda solo lo necesario, permite exportar y borrar, y cifra lo especialmente sensible.

## 11. *Authorization*: el fallo número 1

El primer puesto del OWASP Top 10 es ***Broken Access Control***: un usuario accede a datos de otro cambiando un id en la URL (IDOR).

```python
# ❌ cualquier usuario autenticado puede ver cualquier gasto
gasto = get_object_or_404(Gasto, pk=pk)

# ✅ filtra SIEMPRE por propietario en el queryset
gasto = get_object_or_404(Gasto.objects.filter(hogar__miembros=request.user), pk=pk)
```

Los módulos 14 y 36 lo tratan a fondo. Regla: **el *QuerySet* base de cada *view* ya está filtrado por lo que el usuario puede ver**.

La otra mitad es que **no exista la *view* abierta por descuido**. Con `LoginRequiredMiddleware` (módulo 14) toda *view* de Django nace cerrada, así que lo que hay que revisar en una auditoría es la lista contraria: cada `@login_not_required` es una puerta abierta a propósito, y tiene que poder explicarse en una línea (`grep -rn "login_not_required" --include=*.py .`). En la API, lo mismo con `AllowAny` en `permission_classes`.

## 12. `check --deploy` y *dependencies*

```bash
DJANGO_SETTINGS_MODULE=config.settings.prod uv run python manage.py check --deploy --fail-level WARNING
```

Revisa `DEBUG`, `SECRET_KEY` (longitud y aleatoriedad), `ALLOWED_HOSTS`, *cookies* seguras, HSTS, SSL (*Secure Sockets Layer*)… y desde 6.1 el *mailer* de producción. Ponlo en la CI (módulo 66) para que un *deployment* inseguro falle.

### Un *check* propio

`check --deploy` usa el ***checks framework*** de Django: funciones registradas que devuelven avisos (`Warning`) o errores (`Error`) y que se ejecutan en cada `manage.py check` y `migrate` (también al arrancar `runserver`; uvicorn no los ejecuta). Las tuyas se ejecutan igual, así que sirven para convertir una regla del equipo en algo que **falla solo** en vez de algo que alguien tiene que recordar.

En la biblioteca, la regla que más vale vigilar sale del módulo 14: toda *view* de Django nace cerrada, y lo peligroso es abrir una sin querer con `@login_not_required`. El *check* recorre el URLconf, encuentra las *views* nuestras que no exigen sesión y las compara con la lista `VISTAS_PUBLICAS` de *settings*, donde cada una lleva su motivo:

`@login_not_required` no hace más que poner `view.login_required = False`. `LoginRequiredMiddleware` lee ese atributo, y nuestro *check* también:

```python
# core/checks.py (resumido)
from django.core.checks import Tags, Warning, register


@register(Tags.security, Tags.urls)
def vistas_publicas_declaradas(app_configs, **kwargs):
    declaradas = set(settings.VISTAS_PUBLICAS)
    publicas = {_nombre(v): ruta for ruta, v in _vistas(get_resolver().url_patterns) if _es_publica(v)}
    # _es_publica(v): getattr(v, "login_required", True) is False, no es de DRF (no tiene .cls)
    # y su módulo vive en el proyecto (dentro de BASE_DIR y fuera de .venv)
    return [
        Warning(f"La view {nombre} (/{ruta}) no exige sesión y no está en VISTAS_PUBLICAS.",
                hint="Si debe ser pública, añádela con el motivo; si no, quita el @login_not_required.",
                id="seguridad.W001")
        for nombre, ruta in sorted(publicas.items()) if nombre not in declaradas
    ] + [
        Warning(f"{nombre} está en VISTAS_PUBLICAS pero ya no es una view pública.", id="seguridad.W002")
        for nombre in sorted(declaradas - publicas.keys())
    ]
```

```python
# config/settings/base.py
VISTAS_PUBLICAS = (
    "catalogo.views.lista_libros",  # el catálogo de una biblioteca es público
    "prestamos.views.renovar",  # el enlace firmado es la autorización (módulo 13)
    "core.views.csp_report",  # lo envía el navegador, sin sesión
    "config.views.health",  # los health checks los llama el orquestador
    ...
)
```

Tres decisiones que hacen que el *check* sirva:

- **Solo las *views* nuestras.** `_es_publica()` descarta las de DRF (las marca todas `login_required = False`; allí manda `DEFAULT_PERMISSION_CLASSES`) y las de dependencias. Al probarlo salieron siete *views* públicas de la *debug toolbar* (`/__debug__/sql_select/`…): son de terceros y solo existen con `DEBUG`, así que el *check* mira solo el código que vive en el proyecto (fuera de `.venv`).
- **Avisa en los dos sentidos.** W001, una pública sin declarar; W002, una declarada que ya no es pública. Una lista que no coincide con el código deja de vigilar en cuanto alguien la olvida.
- **Un `Warning` con `id`, no un `Error`.** Un `Error` impediría hacer `migrate` mientras decides; el `Warning` se ve en desarrollo (en cada `check` y `migrate`) y **hace fallar** la CI, que ya ejecuta `check --deploy --fail-level WARNING` (módulo 66). Con el `id`, quien de verdad quiera ignorarlo tiene que escribirlo en `SILENCED_SYSTEM_CHECKS`, y eso también queda a la vista.

Se registra al arrancar, importando el módulo en `CoreConfig.ready()`, como los *signals*. Y se prueba como cualquier función: `vistas_publicas_declaradas(None)` devuelve la lista de avisos (`core/tests/test_checks.py`).

Dependencias:

```bash
uv export --frozen --no-emit-project -o requisitos.txt   # las versiones exactas de uv.lock, con sus hashes
uvx pip-audit --disable-pip -r requisitos.txt              # vulnerabilidades conocidas en ESAS dependencias
npm audit                                                  # lo mismo en Angular
```

`uvx pip-audit` a secas no sirve: `uvx` lo ejecuta en un entorno aislado y lo que audita es ese entorno (el de la herramienta), no el de tu proyecto. Siempre con `-r`.

Y Dependabot/Renovate en GitHub para actualizaciones automáticas. Actualiza Django en cuanto salga una versión de seguridad.

## 13. Otros detalles

- **Admin**: en otra URL (`/gestion-interna/` en vez de `/admin/`), con 2FA, y si puedes restringido por IP o VPN.
- **Enumeración por ids** (*enumeration*): con ids secuenciales se puede estimar cuántos usuarios/gastos hay. Para ids públicos puedes usar UUID (Django 6.1 incluye funciones UUID4/UUID7 en BD; UUID7 se ordena por tiempo y es bueno para *indexes*).
- ***Open redirects***: valida `next=` con `url_has_allowed_host_and_scheme`.
- **SSRF** (*Server-Side Request Forgery*): si tu servidor descarga URLs que da el usuario (una imagen por URL), valida el destino (no IPs internas, no `localhost`, no el servicio de metadatos de la nube `169.254.169.254`).
- ***Logs***: nunca contraseñas, *tokens* ni números de tarjeta.

---

## ❌ Errores típicos

- `DEBUG = True` o `ALLOWED_HOSTS = ["*"]` en producción.
- `CORS_ALLOW_ALL_ORIGINS = True` con credenciales.
- `@csrf_exempt` "porque daba error".
- f-strings en SQL crudo.
- `|safe` / `bypassSecurityTrustHtml` con contenido del usuario.
- *QuerySets* no filtrados por propietario (IDOR).
- Secretos en el repositorio.
- No ejecutar `check --deploy` ni auditar las *dependencies*.

---

## 🏋️ Ejercicio

1. Configura `prod.py` con todas las *security headers* y pasa `check --deploy` sin avisos.
2. Añade CORS para `http://localhost:4200` en desarrollo.
3. Activa la CSP en modo *report-only*, provoca una violación (un `<script>` *inline* en un *template* del admin personalizado) y obsérvala en la consola del navegador.
4. Busca en tu proyecto todos los `raw(`, `extra(`, `execute(`, `mark_safe(` y `csrf_exempt` y justifica cada uno.
5. Escribe un *test* que demuestre que un socio no puede ver el préstamo de otro cambiando el id (debe recibir 404).

<details>
<summary>Solución</summary>

**1. `prod.py` y `check --deploy`.**

```python
from .base import *  # noqa: F403

DEBUG = False
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")  # noqa: F405  (sin valor por defecto: obligatorio)

# ── HTTPS y cookies (módulo 29) ──
# Solo porque nuestro proxy (Caddy/nginx) SIEMPRE fija esta cabecera, sobrescribiendo la del cliente
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]  # los healthchecks internos llegan por HTTP
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)  # noqa: F405  (súbelo poco a poco)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])  # noqa: F405

# ── CORS: solo los orígenes de la configuración ──
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])  # noqa: F405
CORS_ALLOW_CREDENTIALS = True

# ── CSP obligatoria (en desarrollo, solo informa) ──
SECURE_CSP = CSP_POLITICA  # noqa: F405
SECURE_CSP_REPORT_ONLY = {}

# ── Email real: check --deploy falla (mail.E001) si el mailer de producción es de desarrollo ──
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env("SMTP_HOST"),  # noqa: F405
            "port": env.int("SMTP_PORT", default=587),  # noqa: F405
            "username": env("SMTP_USER", default=""),  # noqa: F405
            "password": env("SMTP_PASSWORD", default=""),  # noqa: F405
            "use_tls": True,
            "timeout": 10,
        },
    },
}
```

En la biblioteca, CORS queda configurable por si Angular se sirve desde otro origen: con la lista vacía (el valor por defecto) está desactivado. Con todo bajo el mismo dominio, como en Gastos, `CORS_ALLOWED_ORIGINS` se queda vacía y `CORS_ALLOW_CREDENTIALS` no hace nada.

`CSP_POLITICA` se define en `base.py` (abajo) para que desarrollo y producción usen **la misma** política: en uno informa, en el otro bloquea.

```bash
DJANGO_SETTINGS_MODULE=config.settings.prod \
DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')" \
DJANGO_ALLOWED_HOSTS=biblioteca.example.com SMTP_HOST=smtp.example.com \
uv run python manage.py check --deploy --fail-level WARNING
# System check identified no issues (0 silenced).
```

Con la `SECRET_KEY` de desarrollo (`django-insecure-…`) falla con `security.W009`; sin `MAILERS` SMTP, con `mail.E001`. `SECURE_HSTS_SECONDS` empieza en una hora y se sube por variable de entorno cuando todo vaya por HTTPS.

**2 y 3. CORS y CSP en `base.py`** (`uv add django-cors-headers`; `"corsheaders"` en `THIRD_PARTY_APPS`; `from django.utils.csp import CSP` arriba):

```python
# ── Seguridad (módulo 29) ──
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:4200"])
CSP_POLITICA = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "img-src": [CSP.SELF, "data:", "https://covers.openlibrary.org"],
    "connect-src": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
}
# En desarrollo, solo informa: el navegador avisa en la consola y envía un informe a /csp-report/
SECURE_CSP_REPORT_ONLY = {**CSP_POLITICA, "report-uri": "/csp-report/"}
```

```python
MIDDLEWARE = [
    "core.middleware.RequestIdMiddleware",
    "core.middleware.TiempoRespuestaMiddleware",
    "corsheaders.middleware.CorsMiddleware",  # lo más arriba posible (responde a los OPTIONS)
    ...
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    ...
]
# y en TEMPLATES["OPTIONS"]["context_processors"]: "django.template.context_processors.csp"
```

```bash
curl -s -o /dev/null -D - -X OPTIONS -H "Origin: http://localhost:4200" \
     -H "Access-Control-Request-Method: POST" localhost:8000/catalogo/libros/nuevo/ | grep -i access-control
# Access-Control-Allow-Origin: http://localhost:4200
# Access-Control-Allow-Methods: DELETE, GET, OPTIONS, PATCH, POST, PUT
# …   (con Origin: https://malo.example, ninguna cabecera Access-Control-*)
```

El *endpoint* que recibe los informes:

```python
# core/views.py (añade; imports: logging, HttpResponse, login_not_required, csrf_exempt, require_POST)
# ── módulo 29: informes de violaciones de CSP ──
csp_logger = logging.getLogger("seguridad.csp")


@login_not_required  # módulo 14: el navegador lo envía sin sesión
@csrf_exempt  # ✅ justificado: lo envía el navegador sin token; no usa la sesión ni cambia nada
@require_POST
def csp_report(request):
    try:
        informe = json.loads(request.body or b"{}").get("csp-report", {})
    except json.JSONDecodeError:
        return HttpResponse(status=400)
    csp_logger.warning(
        "CSP: %s bloqueó %s en %s",
        informe.get("violated-directive") or informe.get("effective-directive"),
        informe.get("blocked-uri"),
        informe.get("document-uri"),
    )
    return HttpResponse(status=204)
```

```python
# config/urls.py
    path("csp-report/", core_views.csp_report, name="csp_report"),
```

Para provocar la violación, añade al *template* de estadísticas del admin (módulo 18) un *script* *inline* **sin** *nonce* y otro **con** él:

```django
{# templates/admin/prestamos/estadisticas.html, dentro de {% block content %} #}
  <script>console.log("script SIN nonce")</script>
  <script nonce="{{ csp_nonce }}">console.log("script CON nonce")</script>
```

Abre `/admin/prestamos/prestamo/estadisticas/` y mira la consola del navegador (comprobado con Chromium):

```text
[Report Only] Refused to execute inline script because it violates the following Content Security
Policy directive: "script-src 'self' 'nonce-CaX9cepsFUS_va-w-KtRQQ'"…
script SIN nonce
script CON nonce
```

Los dos se ejecutan (es *report-only*), pero el primero queda registrado, y en el *log* de uvicorn aparece `CSP: script-src-elem bloqueó inline en http://…/estadisticas/`. Con `SECURE_CSP` (producción) el primero **no** se ejecutaría. Quita el *script* sin *nonce*. El admin de Django 6.1 no produce ninguna otra violación con esta política.

**4. Auditoría.**

```bash
grep -rn "raw(\|extra(\|\.execute(\|mark_safe(\|csrf_exempt\|format_html(\||safe" \
     --include=*.py --include=*.html . | grep -v "\.venv\|/tests/"
```

| Dónde | Veredicto |
|---|---|
| `prestamos/consultas.py`: `cursor.execute(...)` (módulo 07) | ✅ SQL fijo, sin datos del usuario. Si algún día lleva filtros, con `%s` y lista de parámetros |
| `catalogo/views.py`: `crear_libro` (módulo 05) | ✅ Sin `@csrf_exempt`: usa la *session*, así que exige el *token* CSRF. Y `@permission_required("catalogo.add_libro")` decide quién puede crear libros (abajo) |
| `catalogo/views.py`: `detalle_libro` (módulo 03) | ✅ Sin `@csrf_exempt`. El `GET` es público, pero `PATCH` y `DELETE` comprueban `catalogo.change_libro` / `catalogo.delete_libro` dentro de la *view* (403 si no) |
| `core/views.py`: `notas` (módulo 17) | ✅ Sin `@csrf_exempt`: usa la *session*, y sin CSRF otra web podría crear notas en nombre del usuario |
| `core/views.py`: `@csrf_exempt` en `csp_report` | ✅ Lo envía el navegador sin *token*, no usa la *session* ni modifica datos |
| `mark_safe`, `format_html`, `\|safe` | Ninguno |

Las dos capas de `crear_libro`: el *token* CSRF lo comprueba el *middleware*; quién puede crear, el *decorator*:

```python
# catalogo/views.py
from django.contrib.auth.decorators import permission_required


@permission_required("catalogo.add_libro", raise_exception=True)
@require_POST
def crear_libro(request): ...
```

> Por eso el *test* del módulo 05 usa `admin_client`: la *view* exige `catalogo.add_libro`. Ojo: el `Client` de los *tests* **no comprueba CSRF**, así que un *test* normal pasa igual con o sin la protección. Para probarla, `Client(enforce_csrf_checks=True)`, como en el *test* de abajo.

**5 y tests.**

```python
"""Ejercicio del módulo 29: CSRF, autorización (IDOR), CORS, CSP y check --deploy."""

import json
import os
import secrets
import subprocess
import sys
from datetime import timedelta

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def ana_y_luis():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ana = Usuario.objects.create_user("ana@example.com")
    luis = Usuario.objects.create_user("luis@example.com")
    prestamo_luis = Prestamo.objects.create(
        ejemplar=Ejemplar.objects.create(libro=libro, codigo="D1"),
        socio=luis,
        fecha_limite=timezone.now() + timedelta(days=21),
    )
    return ana, prestamo_luis


# ── 5. IDOR: cambiar el id en la URL no da acceso ──
def test_un_socio_no_ve_el_prestamo_de_otro(client, ana_y_luis):
    ana, prestamo_luis = ana_y_luis
    client.force_login(ana)
    assert client.get(reverse("prestamos:detalle", args=[prestamo_luis.pk])).status_code == 404
    assert client.get(f"/notas/prestamos/prestamo/{prestamo_luis.pk}/").status_code == 404
    assert prestamo_luis.pk not in [p["id"] for p in client.get("/prestamos/").json()["results"]]

    client.force_login(prestamo_luis.socio)  # su dueño sí
    assert client.get(reverse("prestamos:detalle", args=[prestamo_luis.pk])).status_code == 200


# ── CSRF: las views que usan la sesión exigen el token ──
def test_notas_exigen_token_csrf(ana_y_luis):
    luis = ana_y_luis[1].socio
    navegador = Client(enforce_csrf_checks=True)  # el Client normal se salta el CSRF
    navegador.force_login(luis)
    url = f"/notas/prestamos/prestamo/{ana_y_luis[1].pk}/"
    datos = json.dumps({"texto": "Llega tarde"})

    assert navegador.post(url, datos, content_type="application/json").status_code == 403

    navegador.get("/admin/login/")  # cualquier página con formulario fija la cookie csrftoken
    token = navegador.cookies["csrftoken"].value
    r = navegador.post(url, datos, content_type="application/json", headers={"x-csrftoken": token})
    assert r.status_code == 201  # lo que hará Angular con withXsrfConfiguration (módulo 51)


def test_crear_libro_exige_permiso(client, ana_y_luis):
    datos = json.dumps({"titulo": "Hyperion", "isbn": "9788498003253"})
    url = reverse("catalogo:crear_libro")
    assert client.post(url, datos, content_type="application/json").status_code == 401  # sin sesión (módulo 14)
    client.force_login(ana_y_luis[0])  # con sesión pero sin catalogo.add_libro: 403
    assert client.post(url, datos, content_type="application/json").status_code == 403


# ── 2. CORS ──
def test_cors_solo_para_angular_en_desarrollo(client):
    preflight = {"origin": "http://localhost:4200", "access-control-request-method": "POST"}
    r = client.options("/catalogo/libros/nuevo/", headers=preflight)
    assert r["access-control-allow-origin"] == "http://localhost:4200"

    r = client.options(
        "/catalogo/libros/nuevo/", headers={**preflight, "origin": "https://malo.example"}
    )
    assert "access-control-allow-origin" not in r


# ── 3. CSP ──
def test_csp_report_only_con_nonce(admin_client):
    r = admin_client.get("/admin/prestamos/prestamo/estadisticas/")
    cabecera = r["content-security-policy-report-only"]
    assert "script-src 'self' 'nonce-" in cabecera and "report-uri /csp-report/" in cabecera
    nonce = cabecera.split("'nonce-")[1].split("'")[0]
    assert (
        f'<script nonce="{nonce}">' in r.text
    )  # el script de la plantilla lleva el de ESTA respuesta


def test_csp_report_se_registra(client, caplog):
    informe = {
        "csp-report": {
            "document-uri": "http://localhost:8000/admin/",
            "violated-directive": "script-src-elem",
            "blocked-uri": "inline",
        }
    }
    r = client.post("/csp-report/", json.dumps(informe), content_type="application/csp-report")
    assert r.status_code == 204
    assert "CSP: script-src-elem bloqueó inline en http://localhost:8000/admin/" in caplog.text


# ── 1. check --deploy con prod.py ──
def test_check_deploy_sin_avisos():
    entorno = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
        "DJANGO_ALLOWED_HOSTS": "biblioteca.example.com",
        "SMTP_HOST": "smtp.example.com",
    }
    r = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=settings.BASE_DIR,
        env=entorno,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "no issues" in r.stdout


def test_check_deploy_detecta_una_clave_debil():
    entorno = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_SECRET_KEY": "django-insecure-cambiame",
        "DJANGO_ALLOWED_HOSTS": "biblioteca.example.com",
        "SMTP_HOST": "smtp.example.com",
    }
    r = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=settings.BASE_DIR,
        env=entorno,
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0 and "security.W009" in r.stderr + r.stdout
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Por qué una API con JWT en la *header* no necesita protección CSRF y una con *session* sí?
2. ¿Qué es CORS y qué **no** es?
3. ¿Qué aporta una CSP si Angular y Django ya escapan el HTML?
4. ¿Qué es un IDOR y cómo lo evitas en Django?
5. ¿Qué comprueba `check --deploy`?
6. ¿Por qué hay que subir HSTS poco a poco?
7. ¿Cómo frenarías la fuerza bruta contra el *login* sin que cualquiera pueda bloquear la cuenta de otro? ¿Qué cambia detrás de un *proxy*?
