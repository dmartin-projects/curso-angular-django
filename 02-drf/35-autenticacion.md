# 35 · *Authentication* en la API

> **Objetivo:** elegir y montar la *authentication* de una API consumida por Angular: *session*, *token* y **JWT con simplejwt**. Implementaremos el esquema recomendado para una SPA: ***access token* corto en memoria + *refresh token* en cookie `HttpOnly`**, con *rotation* y *blacklist* (lista negra); y los *endpoints* de registro (*sign-up*) sin contraseña con su enlace para completarlo, `me`, cambio y recuperación de contraseña y *logout*.
>
> **Documentación oficial:** [Authentication en DRF](https://www.django-rest-framework.org/api-guide/authentication/) · [Simple JWT](https://django-rest-framework-simplejwt.readthedocs.io/) · [Ajustes de Simple JWT](https://django-rest-framework-simplejwt.readthedocs.io/en/latest/settings.html) · [Lista negra](https://django-rest-framework-simplejwt.readthedocs.io/en/latest/blacklist_app.html) · [Recuperación de contraseña en Django](https://docs.djangoproject.com/en/6.1/topics/auth/default/#django.contrib.auth.views.PasswordResetView) · [OWASP: JWT](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_for_Java_Cheat_Sheet.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de JWT: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

HTTP no tiene memoria (*stateless*): cada *request* llega sola, y la API tiene que averiguar **otra vez** quién la envía. En el módulo 12 lo resolvía la *session* de Django: una *cookie* `sessionid` que el navegador manda sola. Con Angular y una API aparecen preguntas nuevas:

1. **¿Qué credencial envío?** Una *cookie* de *session*, un *token* aleatorio guardado en la BD, o un *token* firmado que el servidor puede comprobar sin guardarlo (**JWT**, *JSON Web Token*).
2. **¿Dónde la guardo en el navegador?** Si la guardas en `localStorage`, cualquier *XSS* (un *script* inyectado en tu página) la lee y se la lleva.
3. **¿Cuánto dura?** Si dura una semana y te la roban, el atacante tiene una semana. Si dura 10 minutos, el usuario tiene que hacer *login* cada 10 minutos.
4. **¿Cómo la anulo?** Un JWT es válido hasta que caduca: no hay una fila en la BD que borrar.

La solución de este módulo combina dos *tokens*: un ***access token*** de vida corta (10 min) que Angular guarda **en memoria** y envía en el *header* `Authorization`, y un ***refresh token*** de vida larga (7 días) en una ***cookie* `HttpOnly`** que JavaScript no puede leer. Cuando el *access* caduca, Angular pide otro con el *refresh*; y cada vez que se usa el *refresh*, se cambia por uno nuevo (***rotation***) y el viejo va a una lista negra (***blacklist***).

### La idea en una imagen: dos *tokens*, dos vidas

![Access corto en memoria, refresh largo en cookie](img/35-tokens.svg)

- **El *access token* es el que se usa en cada *request*.** Como dura poco, si se filtra caduca enseguida. DRF lo comprueba con `JWTAuthentication`: firma y fecha de caducidad (`exp`).
- **El *refresh token* solo viaja a `/api/v1/auth/`** (la `path` de la *cookie*) y nunca lo toca JavaScript. Al recargar la página, Angular pierde el *access* (estaba en memoria) y llama a `/auth/refresh/`: el navegador envía la *cookie* solo.
- **Rotation + blacklist:** cada *refresh* vale una vez. Si el usuario refresca antes que el ladrón, el *token* robado ya no sirve. Si el ladrón llega antes, el usuario recibe un 401 y tiene que volver a entrar: es la señal de que algo pasa, pero el *refresh* nuevo del ladrón sigue valiendo hasta que el usuario cambie la contraseña o cierre todas las sesiones (§7). Revocar sola toda la cadena al ver un *refresh* repetido (*reuse detection*) exige guardar sesiones en el servidor: módulo 92a.
- **El 401 es la señal.** DRF responde 401 cuando el *access* no vale, y el *interceptor* de Angular hace "refresh y repetir" sin que el usuario se entere (módulo 51).

Piénsalo como un **hotel**: la tarjeta de la habitación (*access*) abre la puerta y deja de funcionar al acabar el día; para que te den otra vas a recepción con tu reserva (*refresh*), que nunca dejas en la habitación. Y si alguien se presenta con una reserva que ya se usó, recepción la rechaza: sabe que hay una copia, aunque no sabe cuál de las dos personas es la buena.

¿Y qué hay dentro de un JWT?

![Anatomía de un JWT](img/35-jwt.svg)

| | *Session* de Django | *Token* de DRF (`authtoken`) | JWT (simplejwt) |
|---|---|---|---|
| Cómo viaja | *Cookie* `sessionid` | *Header* `Authorization: Token …` | *Header* `Authorization: Bearer …` |
| Dónde vive el *state* | En el servidor (tabla de *sessions*) | En el servidor (tabla de *tokens*) | En el propio *token* (*stateless*) |
| ¿*Query* a la BD para comprobarlo? | Sí | Sí | No para la firma (sí para cargar el usuario) |
| ¿Caduca? | Sí | No | Sí (`exp`) |
| ¿Se revoca al instante? | Sí: borras la *session* | Sí: borras el *token* | El *access*, no (por eso es corto); el *refresh*, con la *blacklist* |
| Pide protección CSRF | Sí | No | No (el *refresh* en *cookie*, sí: `SameSite`) |
| Úsalo para | SPA y API en el mismo dominio | *Scripts*, máquina a máquina | SPA en otro dominio, apps móviles |

### Pruébalo: el ciclo de vida de un JWT

Un solo archivo con Django + DRF + simplejwt. Login, una *request* con el *access*, un *access* caducado, una rotación y un *refresh* reutilizado.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/35-jwt/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `jwt_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/35-jwt && cd ~/cursos/labs/35-jwt
# crea jwt_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" \
       --with "djangorestframework-simplejwt==5.5.*" python jwt_lab.py
```

```python
# jwt_lab.py: access, refresh, rotación y lista negra con simplejwt
import base64, json, logging
from datetime import timedelta
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x" * 50,
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "rest_framework",
                    "rest_framework_simplejwt.token_blacklist"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    REST_FRAMEWORK={"DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
                    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"]},
    SIMPLE_JWT={"ROTATE_REFRESH_TOKENS": True, "BLACKLIST_AFTER_ROTATION": True},
)
django.setup()
logging.disable()
from django.contrib.auth.models import User
from django.core.management import call_command
from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

@api_view(["GET"])
def me(request):
    return Response({"username": request.user.username})

urlpatterns = [path("login/", TokenObtainPairView.as_view()), path("refresh/", TokenRefreshView.as_view()),
               path("me/", me)]
call_command("migrate", verbosity=0)
User.objects.create_user("ana", password="clave-segura-123")

api = APIClient()
tokens = api.post("/login/", {"username": "ana", "password": "clave-segura-123"}).json()
payload = tokens["access"].split(".")[1]
print("1. payload (sin clave):", json.loads(base64.urlsafe_b64decode(payload + "==")))

api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
print("2. /me/ con access:", api.get("/me/").status_code)

caducado = AccessToken.for_user(User.objects.get())
caducado.set_exp(lifetime=timedelta(seconds=-1))
api.credentials(HTTP_AUTHORIZATION=f"Bearer {caducado}")
print("3. /me/ con access caducado:", api.get("/me/").status_code)

api.credentials()
nuevo = api.post("/refresh/", {"refresh": tokens["refresh"]}).json()
print("4. refresh →", sorted(nuevo), "· ¿refresh nuevo?", nuevo["refresh"] != tokens["refresh"])
r = api.post("/refresh/", {"refresh": tokens["refresh"]})
print("5. refresh antiguo otra vez:", r.status_code, r.json().get("detail", ""))
```

```text
1. payload (sin clave): {'token_type': 'access', 'exp': 1792660467, 'iat': 1792660167, 'jti': 'c864fff7fbc54b01a22648ad3946d6b0', 'user_id': '1'}
2. /me/ con access: 200
3. /me/ con access caducado: 401
4. refresh → ['access', 'refresh'] · ¿refresh nuevo? True
5. refresh antiguo otra vez: 401 Token is blacklisted
```

Lo que tienes que ver:

- **En 1 has leído el *payload* sin ninguna clave**: es base64, no cifrado. Por eso nunca va nada sensible dentro. (Por defecto, el *access* de simplejwt dura 5 minutos: `exp - iat = 300`.)
- **En 3, el mismo usuario con un *token* caducado recibe 401**, aunque la firma sea buena. Es lo que dispara el refresco en Angular.
- **En 4 y 5 ves la *rotation***: el *refresh* devuelve un *refresh* nuevo, y el viejo ya no sirve. Aquí se envía en el *body* para simplificar; en el módulo va en la *cookie* `HttpOnly` (§4).
- Juega con ello: pon `"BLACKLIST_AFTER_ROTATION": False`. El paso 5 da **200**: un *refresh* robado seguiría sirviendo durante días.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `JWTAuthentication` **la primera** en `DEFAULT_AUTHENTICATION_CLASSES` | Lee el `Bearer` y, al definir `WWW-Authenticate`, los anónimos reciben 401 | Con la de *session* primero, los anónimos reciben 403 y el *interceptor* de Angular no refresca |
| `ACCESS_TOKEN_LIFETIME` corto (10 min) | Un *access* robado sirve poco tiempo | Un *access* de días es una *session* robada de días, y no se puede anular |
| *Access* en memoria, no en `localStorage` | Un *XSS* no lo encuentra guardado | Un *XSS* lo copia y lo usa desde fuera |
| *Refresh* en *cookie* `HttpOnly`, `Secure`, `SameSite=Strict`, `path=/api/v1/auth/` | JavaScript no lo lee; solo viaja a *auth*, por HTTPS y desde tu web | El *refresh* (7 días) se roba igual que el *access* |
| `ROTATE_REFRESH_TOKENS` + `BLACKLIST_AFTER_ROTATION` | Cada *refresh* se usa una vez: uno robado deja de valer en cuanto el legítimo se usa | Un *refresh* robado vale hasta que caduca |
| `SIGNING_KEY` propia (≠ `SECRET_KEY`) y fuera del repositorio | Solo tu servidor puede firmar *tokens* | Quien tenga la clave fabrica *tokens* de cualquier usuario |
| `authentication_classes = []` en *login*/*refresh* | Un *access* caducado en el *header* no estorba | El *login* falla con 401 justo cuando el usuario quiere volver a entrar |
| `throttle_scope = "login"` | Limita los intentos de contraseña (*brute force*) | Se pueden probar miles de contraseñas por minuto (módulo 36) |
| Registro solo con el email; la contraseña se elige desde el enlace (§6) | Quien elige la contraseña es quien controla el buzón | Alguien registra tu email con su contraseña y, cuando confirmas el correo, entra en tu cuenta (*account pre-hijacking*) |

### Dónde lo verás

- **En la biblioteca de prácticas**, `usuarios/api/auth.py` (*login*, *refresh* y *logout* con la *cookie*), `usuarios/api/views.py` (registro, completar el registro, `me` y contraseñas) `usuarios/services.py` (qué email recibe cada uno) y `usuarios/enlaces.py` (los enlaces de un solo uso, que genera la *task* del email); `notificaciones/api/views.py` y `notificaciones/middleware.py` (el *ticket* de un solo uso del WebSocket).
- **En Gastos**, el mismo `usuarios/api/auth.py` y el bloque `SIMPLE_JWT` + `JWT_REFRESH_COOKIE` de `config/settings/base.py` (módulo 71).
- **En Gastos**, el otro lado: `frontend/src/app/core/auth/auth-store.ts` guarda el *access* en un *signal* y `auth.interceptor.ts` añade el `Bearer` y hace "401 → refresh → repetir" (módulo 80).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un JWT lleva <code>"user_id": "7"</code>. ¿Puede un usuario cambiarlo a <code>"8"</code> y hacerse pasar por otro?</summary>

No. Puede **leerlo** y cambiarlo, pero la firma (`HMAC` con la `SIGNING_KEY`) ya no cuadra y DRF responde 401. El JWT está **firmado**, no cifrado: protege la integridad, no la confidencialidad.
</details>

<details>
<summary>2. Despides a un empleado y desactivas su cuenta. Tenía un <i>access</i> de 10 minutos y un <i>refresh</i> de 7 días. ¿Qué puede hacer todavía?</summary>

Con el *access*, poco: simplejwt carga el usuario en cada *request* y rechaza los inactivos. Pero aunque no lo hiciera, el *access* caduca en minutos. El *refresh* sí hay que anularlo: a la *blacklist* (como `cerrar_todas_las_sesiones()` del §7). Un *access* no se puede revocar uno a uno; por eso es corto, y por eso, para el caso "ha cambiado la contraseña", `CHECK_REVOKE_TOKEN` (§3) lo invalida comparando un *hash* de la contraseña que va dentro del *token*.
</details>

<details>
<summary>3. ¿Por qué no guardar el <i>refresh</i> en <code>localStorage</code> y ahorrarte la <i>cookie</i>?</summary>

Porque cualquier *XSS* lee `localStorage` y se lleva un *token* que vale días. Una *cookie* `HttpOnly` no la puede leer JavaScript: un *XSS* podría hacer *requests* mientras la página está abierta, pero no llevarse el *refresh* para usarlo después.
</details>

<details>
<summary>4. Angular y Django se sirven en el mismo dominio detrás de nginx. ¿Necesitas JWT?</summary>

No necesariamente. La *session* de Django + CSRF es igual de segura y más simple (se revoca al instante). JWT compensa con dominios distintos, apps móviles o varios servicios que validan el mismo *token* (§2).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: cómo elige DRF la *authentication class* (§1), las opciones y dónde guardar cada *token* (§2), la configuración de simplejwt (§3), *login*, *refresh* y *logout* con la *cookie* (§4-5), el registro sin contraseña y por qué (§6), `me` y contraseñas (§7), WebSockets y otros clientes (§8) y *social login* con 2FA (§9).

---

## 1. Cómo autentica DRF

En cada *request*, DRF prueba las clases de `DEFAULT_AUTHENTICATION_CLASSES` **en orden**; la primera que reconoce credenciales fija `request.user` y `request.auth`. Si ninguna lo hace, el usuario es anónimo, y serán las ***permissions*** (módulo 36) los que decidan si puede pasar.

- Credenciales **inválidas** (*token* caducado o con la *signature* mal) → 401 inmediato, **aunque la *view* sea `AllowAny`**: la *authentication* va antes que las *permissions*. Por eso *login* y *refresh* llevan `authentication_classes = []` (§4): el *interceptor* de Angular añade el `Bearer` a todas las *requests*, también a esas, y el *access* puede estar caducado.
- **Sin** credenciales → anónimo (`AnonymousUser`).
- Recuerda (módulo 32): si la primera clase no define `WWW-Authenticate` (la de *session*), los anónimos reciben 403 en vez de 401.

## 2. Las opciones

| Esquema | Cómo viaja | A favor | En contra |
|---|---|---|---|
| ***Session*** de Django | *Cookie* `sessionid` (HttpOnly) + *token* CSRF | Simple, revocable al instante, la cookie no la lee JavaScript | Angular y API en el mismo dominio (o subdominios); requiere CSRF; no sirve para apps móviles |
| ***Token*** de DRF (`authtoken`) | *Header* `Authorization: Token <hex>` | Muy simple | Un *token* por usuario, sin caducidad (*expiration*), una *query* a la BD por *request* |
| **JWT** (simplejwt) | *Header* `Authorization: Bearer <jwt>` | Sin *query* para validar la *signature*, caducidad, *claims*, sirve para web y móvil | No se revoca hasta que caduca (por eso, *access* corto); más piezas |

**Elección para el curso:** JWT, porque es lo que te encontrarás en la mayoría de proyectos Django + Angular y sirve también para apps móviles. Pero **con cuidado de dónde se guarda**:

| Dónde guardar en el navegador | Riesgo |
|---|---|
| `localStorage` | Cualquier XSS lee el *token* y lo envía fuera: el atacante se lleva una *session* de días |
| Memoria (una variable/*signal* de Angular) | Se pierde al recargar la página… |
| **Cookie `HttpOnly`** | JavaScript no la puede leer (XSS no la roba); requiere pensar en CSRF |

👉 **Esquema recomendado:** el ***access token*** (5–15 min) vive **en memoria** en Angular y viaja en el *header* `Authorization`; el ***refresh token*** (días) vive en una **cookie `HttpOnly`, `Secure`, `SameSite=Strict`** limitada a la ruta (*path*) de refresco. Al recargar la página, Angular llama a `/auth/refresh/` (el navegador envía la cookie sola) y obtiene un *access* nuevo. Un XSS podría usar la *session* mientras la página está abierta, pero no robar el *refresh* para usarlo después.

> 🏢 **La alternativa más estricta: *Backend for Frontend* (BFF).** Este esquema es válido y muy habitual en SPAs, pero tiene un límite: un XSS no puede leer la *cookie*, pero sí puede llamar a `/auth/refresh/` desde tu propia página y quedarse con un *access token* nuevo (de vida corta). Con un **BFF**, el navegador no tiene ningún *token*: solo una *cookie* de *session* `HttpOnly`, y es un servidor propio el que guarda el *access* y el *refresh* y llama a la API por el navegador. Un XSS ya no se lleva ningún *token*; solo puede hacer *requests* mientras la página está abierta. Es lo que recomienda el RFC 10017 (*OAuth 2.0 for Browser-Based Applications*) para aplicaciones con datos sensibles (banca, salud, seguros). Su coste: estado en el servidor, protección CSRF en toda la API y todo el tráfico pasando por el BFF. En los dos casos, la defensa principal es que no haya XSS (Angular escapa por defecto; una CSP estricta lo refuerza).

> 📝 Si Angular y Django se sirven bajo **el mismo dominio** (como haremos en producción con nginx), la ***session* de Django** con CSRF es igual de válida y más simple. El *pattern* de *cookie* para el *refresh* que montamos aquí se parece mucho a eso, con la ventaja de valer también para clientes que no son navegadores.

## 3. Instalación de simplejwt

Un JWT tiene tres partes en base64 (`cabecera.payload.firma`: *header*, *payload* y *signature*). **El *payload* no está cifrado** (*encrypted*), solo firmado (*signed*): cualquiera puede leerlo (pégalo en jwt.io). No metas datos sensibles en él.

```json
{"token_type": "access", "exp": 1794130800, "iat": 1794130200, "jti": "4f1c…", "user_id": "7"}
```

| *Claim* | Significa | Quién lo usa |
|---|---|---|
| `token_type` | `access` o `refresh` | Un *refresh* no vale como *access* |
| `exp` | Cuándo caduca (segundos Unix) | `JWTAuthentication`: pasado ese instante, 401 |
| `iat` | Cuándo se emitió | Informativo |
| `jti` | Identificador único de este *token* (*JWT ID*) | La *blacklist* guarda el `jti`, no el *token* entero |
| `user_id` | El `pk` del usuario | Para cargar `request.user` |

`"ALGORITHM": "HS256"` es una firma simétrica: la misma clave firma y verifica. Si otro servicio tuviera que verificar los *tokens* sin poder fabricarlos, haría falta `RS256` (clave privada para firmar, pública para verificar).

```bash
uv add djangorestframework-simplejwt
```

```python
# base.py
from datetime import timedelta

INSTALLED_APPS += ["rest_framework_simplejwt.token_blacklist"]   # lista negra de refresh tokens

REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = [
    "rest_framework_simplejwt.authentication.JWTAuthentication",  # primero: anónimo → 401
    "rest_framework.authentication.SessionAuthentication",        # para la API navegable en desarrollo
]

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,          # cada refresco entrega un refresh NUEVO…
    "BLACKLIST_AFTER_ROTATION": True,       # …y el anterior queda invalidado
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": env("JWT_SIGNING_KEY"),  # distinta de SECRET_KEY; ≥ 32 bytes (si no, PyJWT avisa: InsecureKeyLengthWarning)
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_CLAIM": "user_id",
    # el token lleva un hash de la contraseña: al cambiarla, los access ya emitidos dejan de valer
    "CHECK_REVOKE_TOKEN": True,
}

# Límites de peticiones para los endpoints sensibles (se explica en el módulo 36)
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = ["rest_framework.throttling.ScopedRateThrottle"]
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {"login": "5/min", "registro": "5/hour", "recuperar": "3/hour"}

# Cookie del refresh token (ajustes propios)
JWT_REFRESH_COOKIE = {
    "key": "refresh",
    "path": "/api/v1/auth/",                # solo se envía a los endpoints de auth (ver la nota de abajo)
    "httponly": True,
    "secure": not DEBUG,                    # en local (http) no puede ser Secure
    "samesite": "Strict",
}
```

> 💡 **La lista negra, para entender cómo se revoca un JWT.** Es lo que trae simplejwt de serie y es una forma válida en producción (programando `manage.py flushexpiredtokens` para que la tabla no crezca sin fin): cerrar sesión o cambiar la contraseña revocan los *refresh* aunque su firma siga valiendo. La forma más profesional es guardar **sesiones** en el servidor: una fila por sesión con el `jti` vigente, que permite ver dónde has entrado, cerrar una sesión concreta ("la del móvil"), detectar un *refresh* robado y reutilizado, y saber con qué factores se entró. Es lo que hace el [módulo 92a, §7](../06-ampliaciones/92a-mfa-conceptos-dominio-aplicacion.md#7-las-sesiones): lo que se aprende aquí (rotar, revocar, que dos pestañas no roten a la vez) sigue valiendo allí.

```bash
echo "JWT_SIGNING_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" >> .env
uv run python manage.py migrate        # tablas de la lista negra
```

La app `token_blacklist` crea dos tablas. **`OutstandingToken`** tiene una fila por cada *refresh* emitido (usuario, `jti`, caducidad); **`BlacklistedToken`** apunta a las filas anuladas. Un *refresh* vale si su firma y su `exp` son buenos y su `jti` no está en la segunda. Los *access* no se guardan en ninguna.

`env("JWT_SIGNING_KEY")` sin valor por defecto: si falta en `.env`, el proyecto (y los tests) no arrancan. Es lo que queremos en producción; en local, la línea de arriba.

> 📝 El `path` de la *cookie* lleva la versión de la API (`/api/v1/auth/`, por el *versioning* del módulo 32 §10). El día que exista `/api/v2/auth/refresh/`, el navegador no le enviará esta *cookie*. Si versionas, o el `path` cubre todas las versiones (`/api/`), o las rutas de *auth* se quedan fuera del *versioning*. La biblioteca hace lo segundo cuando llega v2 (módulo 38 §12): la autenticación solo existe en v1.

## 4. *Login*, *refresh* y *logout* con *cookie*

Tres *views*, antes del código:

| *View* | Recibe | Hace | Responde |
|---|---|---|---|
| `Login` | Email y contraseña en el *body* | Valida con `TokenObtainPairSerializer` | `200 {access}` + *cookie* `refresh` |
| `Refresh` | La *cookie* | Comprueba que viene de la web (`DesdeLaWeb`), rota: bloquea la fila, valida, emite | `200 {access}` + *cookie* nueva, o 401 (403 desde otra página) |
| `Logout` | La *cookie* | Comprueba que viene de la web (`DesdeLaWeb`), la manda a la *blacklist* y la borra | `204` (403 desde otra página) |

Tres detalles se explican debajo del código: el bloqueo de `_bloquear` (dos refrescos a la vez, "La rotación, atómica"), las dos líneas de django-axes en `Login` y `DesdeLaWeb` ("CSRF y la cookie").

```python
# usuarios/api/auth.py
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.http.request import validate_host
from django.utils.translation import gettext as _
from rest_framework import permissions, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from core.seguridad import respuesta_de_bloqueo


def _poner_cookie_refresh(response, refresh: str):
    cfg = settings.JWT_REFRESH_COOKIE
    response.set_cookie(
        cfg["key"], refresh,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=cfg["path"], httponly=cfg["httponly"], secure=cfg["secure"], samesite=cfg["samesite"],
    )


def _bloquear(refresh: str) -> None:
    """SELECT … FOR UPDATE del token en la tabla de emitidos; el serializer lo valida después."""
    # Verifica firma y caducidad y bloquea la fila del token: el porqué, en "La rotación, atómica"
    jti = RefreshToken(refresh).get(api_settings.JTI_CLAIM)
    if jti:
        # list(): un QuerySet es lazy; hay que ejecutarlo para que el SELECT … FOR UPDATE se lance
        list(OutstandingToken.objects.select_for_update().filter(jti=jti))


class VistaPublicaAuth(APIView):
    """Base para login/refresh/registro: no autentica la petición, pero responde 401 (no 403)."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []                       # un access caducado en la cabecera no debe estorbar

    def get_authenticate_header(self, request):
        return 'Bearer realm="api"'


class DesdeLaWeb(permissions.BasePermission):
    """Refresh y logout: solo desde una página de Gastos (Origin o, si falta, Referer de un host de ALLOWED_HOSTS).
    SameSite=Strict la frena desde otro *site*, pero otro subdominio del mismo dominio es el mismo *site*: su página
    podría cerrar la sesión o rotar el refresh. Sin Origin ni Referer, pasa: un navegador manda Origin en todo POST,
    así que no es una página ajena (es curl, un test…). "null" (un iframe con sandbox) no tiene host: 403."""

    message = "Origen no permitido."

    def has_permission(self, request, view):
        origen = request.headers.get("Origin") or request.headers.get("Referer")
        if origen is None:
            return True
        host = urlparse(origen).hostname
        return host is not None and validate_host(host, settings.ALLOWED_HOSTS)


class Login(VistaPublicaAuth):
    throttle_scope = "login"                          # 5/min (DEFAULT_THROTTLE_RATES)

    def post(self, request, **kwargs):
        # campos: email (USERNAME_FIELD) y password. Con la request en el context, authenticate()
        # la recibe: los backends y la signal user_login_failed saben de dónde viene el intento
        serializer = TokenObtainPairSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)               # credenciales malas → 401
        except AuthenticationFailed:
            # django-axes marca el bloqueo en ESTA request, la de DRF (envuelve la de Django): su
            # middleware no lo ve, así que el bloqueo lo responde la view (módulo 29)
            if getattr(request, "axes_locked_out", False):
                return respuesta_de_bloqueo(request)
            raise
        # simplejwt no llama a login(): se avisa con su signal (axes pone a cero los fallos)
        user_logged_in.send(sender=type(serializer.user), request=request, user=serializer.user)
        tokens = serializer.validated_data
        response = Response({"access": tokens["access"]})
        _poner_cookie_refresh(response, tokens["refresh"])
        return response


class Refresh(VistaPublicaAuth):
    permission_classes = [DesdeLaWeb]

    def post(self, request, **kwargs):
        refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE["key"])
        if not refresh:
            return Response({"detail": _("Sin sesión.")}, status=status.HTTP_401_UNAUTHORIZED)
        serializer = TokenRefreshSerializer(data={"refresh": refresh})
        try:
            # Rotación atómica: dos requests con la misma cookie (dos pestañas, un robo) se ponen en
            # fila con el bloqueo; la segunda ya la ve en la lista negra → 401. Sin él, las dos rotan
            with transaction.atomic():
                _bloquear(refresh)
                serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc
        response = Response({"access": serializer.validated_data["access"]})
        _poner_cookie_refresh(response, serializer.validated_data["refresh"])   # rotación
        return response


class Logout(VistaPublicaAuth):
    permission_classes = [DesdeLaWeb]

    def post(self, request, **kwargs):
        cfg = settings.JWT_REFRESH_COOKIE
        if refresh := request.COOKIES.get(cfg["key"]):
            try:
                RefreshToken(refresh).blacklist()
            except TokenError:
                pass                                        # ya caducado o inválido: da igual
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(cfg["key"], path=cfg["path"], samesite=cfg["samesite"])
        return response
```

`TokenError` es una excepción de Python normal (sería un 500); `InvalidToken` es una `APIException`: un 401 con `code` `"token_not_valid"`.

Con la `request` en el `context`, el *login* de la API también pasa por **django-axes** (módulo 29 §8): tras cinco contraseñas malas desde la misma IP para el mismo email, la cuenta queda bloqueada 15 minutos para esa IP, con un 429 y `Retry-After`. El *throttle* `"login"` y el bloqueo se complementan: el primero frena la prisa (5 por minuto, por IP), el segundo, la insistencia contra una cuenta (5 en 15 minutos).

Dos líneas de `Login` existen por cómo encajan DRF y django-axes:

- **El bloqueo lo responde la *view*.** En el *admin*, el `AxesMiddleware` del módulo 29 cambia la respuesta de un intento bloqueado por la de `respuesta_de_bloqueo`: lo sabe porque axes marca la *request* con `axes_locked_out = True`. Aquí la *request* que llega a `authenticate()` es la de DRF, un envoltorio de la de Django: el atributo se queda en el envoltorio y el *middleware*, que tiene la de Django, no lo ve. Sin el `except`, el bloqueado recibiría el 401 de siempre, y el atacante no notaría nada. `getattr(..., False)`: si axes no ha mirado esta *request*, no hay atributo.
- **`user_logged_in`, a mano.** `login()` de Django envía esa *signal*, y con ella axes pone el contador a cero (`AXES_RESET_ON_SUCCESS`). simplejwt no llama a `login()` (no hay *session* que abrir): sin la *signal*, cuatro fallos de ayer y uno hoy bloquearían a quien entró bien entre medias. Es la misma *signal* que actualiza `last_login`; simplejwt ya lo hace con `UPDATE_LAST_LOGIN`, así que se escribe dos veces, sin más efecto.

> 🔎 **Comprobado** (django-axes 9.0.0): sin el `except`, `test_el_login_de_la_api_tambien_se_bloquea` falla con `assert 401 == 429` en el quinto intento, y el sexto, con la contraseña buena, también es 401. Sin `user_logged_in.send`, `test_entrar_bien_por_la_api_pone_el_contador_a_cero` falla: el `AccessAttempt` sigue ahí.

```python
# usuarios/tests/test_bloqueo_api.py
"""Módulos 29 y 35: el login de la API (JWT) se bloquea igual que el del admin, y responde JSON."""

import pytest
from axes.models import AccessAttempt
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"


def test_el_login_de_la_api_tambien_se_bloquea(socio, mocker):
    # el throttle "login" (5/min, módulo 36) cortaría antes: aquí se prueba el bloqueo de la cuenta
    mocker.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=True)
    api = APIClient()
    for _ in range(4):
        assert api.post(LOGIN, {"email": socio.email, "password": "mal"}).status_code == 401
    assert api.post(LOGIN, {"email": socio.email, "password": "mal"}).status_code == 429
    r = api.post(LOGIN, {"email": socio.email, "password": "clave-segura-123"})
    assert r.status_code == 429 and r["Retry-After"] == "900"
    assert "Demasiados intentos" in r.json()["detail"]


def test_entrar_bien_por_la_api_pone_el_contador_a_cero(socio, mocker):
    mocker.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=True)
    api = APIClient()
    for _ in range(4):
        api.post(LOGIN, {"email": socio.email, "password": "mal"})
    assert api.post(LOGIN, {"email": socio.email, "password": "clave-segura-123"}).status_code == 200
    assert not AccessAttempt.objects.exists()  # la view avisa con user_logged_in
```

> 🔎 **Comprobado:** con `authentication_classes = []` y nada más, unas credenciales incorrectas devuelven **403** ("No active account found…") en vez de 401: sin *authentication classes* DRF no sabe qué *header* `WWW-Authenticate` poner y degrada el 401 a 403. Por eso la base `VistaPublicaAuth` define `get_authenticate_header`. Para Angular la diferencia importa: un 401 en el *login* es "credenciales malas", no "no tienes *permission*".

- **CSRF y la cookie**: `SameSite=Strict` impide que el navegador envíe la *cookie* en *requests* iniciadas desde otro sitio, y la *path* limitada reduce la superficie de ataque. Como además `/refresh/` solo devuelve un *access token* en el *body* (que una web ajena no puede leer por CORS), el riesgo de CSRF es mínimo. Mínimo, no cero: otro subdominio de tu dominio (una tienda en `www.`) es el **mismo *site*** y su página sí puede mandar la *cookie*. No lee la respuesta (CORS), pero puede cerrar la sesión o rotar el *refresh*. Por eso `/refresh/` y `/logout/` exigen que el `Origin` (o, si falta, el `Referer`) sea de un host de `ALLOWED_HOSTS` (`DesdeLaWeb`, con `validate_host`, la misma comprobación que hace Django con el `Host`; 403 si no). Sin ninguna de las dos cabeceras pasa: un navegador manda `Origin` en todo `POST`, así que esa petición no viene de una página. Si Angular y la API están en **dominios distintos** (no subdominios), `SameSite=Strict` impediría enviarla: en ese caso necesitas `SameSite=None; Secure`, `CORS_ALLOW_CREDENTIALS` y una protección CSRF explícita (por ejemplo, exigir un *header* propio en `/refresh/`).
- Angular debe llamar a `/auth/login/` y `/auth/refresh/` con `withCredentials: true` (módulo 51).
- ***Rotation* + *blacklist***: cada *refresh* vale una vez. Si el legítimo refresca antes, el robado ya no sirve; si el ladrón llega antes, el legítimo recibe un 401 y vuelve a entrar, pero la cadena del ladrón sigue viva hasta que el usuario cambie la contraseña o cierre todas las sesiones (§7). Matarla sola (*reuse detection*) exige guardar sesiones: módulo 92a.
- **La rotación, atómica.** `TokenRefreshSerializer` primero comprueba que el *refresh* no está en la *blacklist* y, después, lo añade. Entre una cosa y otra, una segunda *request* con la misma *cookie* también pasa la comprobación, y las dos rotan: de un *refresh* salen dos válidos, y con uno robado el ladrón y el usuario seguirían dentro sin que se notara. Por eso `Refresh` bloquea la fila del *token* en `OutstandingToken` (`select_for_update`) dentro de una *transaction*: la segunda *request* espera al `COMMIT` de la primera y entonces ya lo encuentra en la *blacklist* → 401. `_bloquear` **verifica antes** el *token* (`RefreshToken(refresh)`: firma y caducidad): con una *cookie* inventada no llega a consultar nada (un `jti` con un byte nulo sería un `DataError` de PostgreSQL, un 500), sale un `TokenError` y la respuesta es 401. La *blacklist* la vuelve a comprobar el *serializer*, ya con el bloqueo. Y el `jti` se lee con `.get()`, no con `[]`: un *token* sin `jti` no tiene fila que bloquear.
- **Varias pestañas.** La otra cara de la rotación: dos pestañas que refrescan a la vez envían la misma *cookie*, y la segunda recibe 401. Si Angular lo toma como "sesión caducada", el usuario legítimo sale. Hay dos salidas habituales: (a) en Angular, poner los *refresh* en fila entre pestañas con la Web Locks API, de modo que la segunda ya envía la *cookie* nueva (es lo que hace la biblioteca, [módulo 51](../03-angular/51-http.md), §7 "Varias pestañas"); (b) en el servidor, una ventana de gracia: guardar unos segundos en la *cache* `jti` viejo → *refresh* nuevo y devolver ese si el viejo vuelve a llegar. La (b) sirve también para clientes sin Web Locks, pero durante la ventana el *refresh* viejo sigue valiendo, que es justo lo que la rotación quería evitar.

> 🔎 **Comprobado** (simplejwt 5.5.1, PostgreSQL 16; el curso usa el 17): sin `_bloquear`, el test `test_dos_refresh_a_la_vez_con_la_misma_cookie_solo_uno_rota` (dos *threads* con la misma *cookie*, ejercicio 5) falla con `assert [200, 200] == [200, 401]`: las dos *requests* rotan. Con el bloqueo, una responde 200 y la otra 401. Y si `_bloquear` lee el `jti` con `[]`, `test_refresh_con_una_cookie_forjada_sin_jti_es_401` falla con `assert 500 == 401`.

### Añadir datos al token (*claims*)

```python
class TokenConClaims(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["nombre"] = user.nombre                 # visible en el payload: nada sensible
        token["es_bibliotecario"] = user.groups.filter(name="bibliotecarios").exists()
        return token
```

Para usarlo, cambia `TokenObtainPairSerializer` por `TokenConClaims` en `Login`; los *claims* se copian al *access* que emite cada refresco, con el valor que tenían al hacer *login*. La biblioteca no lo usa: el nombre llega con `GET /auth/me/`. Útil para que Angular pinte el nombre o muestre menús sin otra *request*. Pero **las *permissions* se comprueban siempre en el servidor**; los *claims* son una pista para la interfaz (UI, *User Interface*), y quedan obsoletos hasta que caduca el *access*.

## 5. URLs de *authentication*

```python
# usuarios/api/urls.py
from django.urls import path

from . import auth, views

urlpatterns = [
    path("login/", auth.Login.as_view(), name="auth-login"),
    path("refresh/", auth.Refresh.as_view(), name="auth-refresh"),
    path("logout/", auth.Logout.as_view(), name="auth-logout"),
    path("registro/", views.Registro.as_view(), name="auth-registro"),
    path("completar-registro/", views.CompletarRegistro.as_view(), name="auth-completar-registro"),
    path("me/", views.Yo.as_view(), name="auth-me"),
    path("cambiar-password/", views.CambiarPassword.as_view(), name="auth-cambiar-password"),
    path("recuperar-password/", views.SolicitarRecuperacion.as_view(), name="auth-recuperar"),
    path(
        "recuperar-password/confirmar/",
        views.ConfirmarRecuperacion.as_view(),
        name="auth-recuperar-confirmar",
    ),
]
```

## 6. Registro sin contraseña y completar el registro

El registro (*sign-up*) **pide solo el email** (y nombre y apellidos, que no son secretos). **La contraseña la elige quien abre el enlace que llega a ese email**:

| *Endpoint* | Recibe | Responde |
|---|---|---|
| `POST /auth/registro/` | `email`, `nombre`, `apellidos` | **`202` siempre, con el mismo cuerpo**, exista o no el email |
| `POST /auth/completar-registro/` | `uid` y `token` (del enlace) + `password` | `204`: contraseña fijada y cuenta activa. `400` si el enlace no vale o la contraseña no pasa los *validators* |

Qué hace el registro según el email que recibe:

| El email… | Qué pasa | Qué email se envía |
|---|---|---|
| No tiene cuenta | Se crea el usuario **inactivo y sin contraseña** (`set_unusable_password()`) | "Completa tu registro", con el enlace a `/completar-registro` de Angular |
| Es de un registro pendiente (sin completar) | Nada nuevo | El mismo "Completa tu registro", otra vez |
| Es de una cuenta activa | **Nada**: no se crea ni se cambia nada | "Ya tienes una cuenta", con un enlace para elegir otra contraseña (`/nueva-password`) |
| Es de una cuenta que desactivó el personal | Nada | Ninguno |

**Por qué así.** Si el registro pidiera la contraseña y el enlace del email solo activara la cuenta, alguien podría registrar **tu** email con **su** contraseña antes que tú. Te llega "confirma tu cuenta", lo pulsas (es tu email: parece tuyo) y la cuenta queda activa con una contraseña que conoce el atacante, que entra cuando quiere y ve todo lo que hagas en ella. Es el ***account pre-hijacking*** (o ***pre-account takeover***). Con este diseño, **quien elige la contraseña es quien controla el buzón**: un atacante que registre tu email solo consigue que te llegue un correo. Y como la respuesta es siempre la misma, el registro tampoco sirve para averiguar qué emails tienen cuenta (***user enumeration***): eso se le dice al dueño del email, por correo, no a quien rellena el formulario.

Los *serializers*:

```python
# usuarios/api/serializers.py
class RegistroSerializer(serializers.Serializer):
    """Solo datos que no son secretos: la contraseña se elige al completar el registro."""

    email = serializers.EmailField()
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_email(self, email):
        # Sin comprobar si ya existe: la respuesta es la misma para un email nuevo o registrado
        return Usuario.objects.normalize_email(email).lower()


class CompletarRegistroSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


# arriba del archivo: from django.contrib.auth import password_validation
#                     from django.core.exceptions import ValidationError as DjangoValidationError
def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django, convertidos en error de DRF (400, no 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError(list(error.messages)) from error
```

```python
# usuarios/api/views.py (el mensaje común de los enlaces que no valen)
ENLACE_NO_VALIDO = {"detail": gettext_lazy("Enlace no válido o caducado.")}
```

`RegistroSerializer` es un `Serializer`, no un `ModelSerializer`, a propósito: el `ModelSerializer` añadiría al `email` el `UniqueValidator` del *model*, y un email ya registrado daría un 400 "ya existe", justo lo que no queremos contar.

Los enlaces del email. El *token generator* de Django crea un *token* **de un solo uso** (*one-time*) ligado al *state* del usuario (su *hash* de contraseña, su `last_login` y su email) y con caducidad (`PASSWORD_RESET_TIMEOUT`, 3 días por defecto). No hace falta guardarlo en la BD:

```python
# usuarios/enlaces.py — los enlaces de un solo uso de los emails de cuenta (módulo 35)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode


def generar_enlace(usuario, ruta_front: str) -> str:
    """Lo llama la task que manda el email, no quien la encola: el token no sale del proceso que
    envía el correo (los argumentos de una task se guardan en la base de datos)."""
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)
    return f"{settings.FRONTEND_URL}/{ruta_front}?uid={uid}&token={token}"  # una página de Angular


def usuario_desde_enlace(uid: str, token: str):
    Usuario = get_user_model()
    try:
        usuario = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (Usuario.DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    return usuario if default_token_generator.check_token(usuario, token) else None
```

Las reglas del registro, en el *service*. Una regla más, de seguridad: **a la *task* se le pasa solo el id del usuario, y el enlace lo genera ella al enviar**. Los argumentos de una *task* se guardan en la tabla de la cola (`django_tasks_db`, módulo 26), y siguen ahí después de ejecutarse hasta que se purgan: con el enlace como argumento, quien leyera esa tabla (una copia de seguridad, un volcado para pruebas, una consulta de soporte) podría completar el registro o cambiar la contraseña de otro durante 3 días. Lo mismo vale para cualquier secreto: un *token*, una clave, un código. Por eso los enlaces van en su propio módulo, `usuarios/enlaces.py`, que usan las *tasks* y las *views* (en `services.py` habría un *import* circular: el *service* importa las *tasks*):

```python
# usuarios/services.py — el registro y qué email recibe cada uno (módulo 35)
from django.contrib.auth import get_user_model
from django.db import transaction

from .tasks import (
    enviar_email_completar_registro,
    enviar_email_cuenta_existente,
    enviar_email_recuperacion,
)

Usuario = get_user_model()


def registro_pendiente(usuario) -> bool:
    """Cuenta creada por el registro que aún no ha elegido su contraseña."""
    return not usuario.is_active and not usuario.has_usable_password()


def _enviar(tarea, usuario) -> None:
    # Solo el id: el enlace lo genera la task. Sus argumentos se quedan en la tabla de la cola
    # (django_tasks_db), también después de ejecutarse, y quien leyera esa tabla tendría enlaces
    # válidos durante 3 días
    transaction.on_commit(lambda: tarea.enqueue(usuario.pk))  # módulo 26


def solicitar_registro(email: str, **datos) -> None:
    """El registro solo pide el email: la contraseña la elige quien abre el enlace del correo."""
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        usuario = Usuario(email=email, is_active=False, **datos)
        usuario.set_unusable_password()  # nadie puede entrar hasta completar el registro
        usuario.save()
    if registro_pendiente(usuario):  # nuevo, o registrado antes sin completar: el mismo correo
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:  # ya tiene cuenta: se lo decimos a él, no a quien rellena el formulario
        _enviar(enviar_email_cuenta_existente, usuario)
    # Una cuenta desactivada por el personal no recibe nada.


def completar_registro(usuario, password: str) -> None:
    usuario.set_password(password)  # cambia el hash → el enlace deja de valer
    usuario.is_active = True
    usuario.save(update_fields=["password", "is_active"])  # un solo UPDATE: las dos cosas o ninguna


def solicitar_recuperacion(email: str) -> None:
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        return
    if registro_pendiente(usuario):  # aún no tiene contraseña que recuperar: le falta elegirla
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:
        _enviar(enviar_email_recuperacion, usuario)
```

Y las *views*:

```python
# usuarios/api/views.py
class Registro(generics.GenericAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registro"

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        solicitar_registro(**s.validated_data)
        # 🔐 misma respuesta para un email nuevo, pendiente o con cuenta: no revela cuáles existen
        return Response(
            {"detail": _("Revisa tu email: te hemos enviado un enlace para continuar.")},
            status=status.HTTP_202_ACCEPTED,
        )


class CompletarRegistro(VistaPublicaAuth):
    def post(self, request, **kwargs):
        s = CompletarRegistroSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usuario = usuario_desde_enlace(s.validated_data["uid"], s.validated_data["token"])
        if usuario is None or not registro_pendiente(usuario):
            return Response(ENLACE_NO_VALIDO, status=status.HTTP_400_BAD_REQUEST)
        try:
            validar_password(s.validated_data["password"], usuario)
        except serializers.ValidationError as error:  # validadores de Django → 400
            return Response({"password": error.detail}, status=status.HTTP_400_BAD_REQUEST)
        completar_registro(usuario, s.validated_data["password"])  # contraseña + activa, a la vez
        return Response(status=status.HTTP_204_NO_CONTENT)
```

- **El enlace es de un solo uso** sin guardar nada: completar cambia el *hash* de la contraseña, que forma parte del *token*, y el mismo enlace deja de valer. `last_login` también forma parte del *token*: con `UPDATE_LAST_LOGIN = True`, un enlace de "recuperar contraseña" deja de valer si el usuario inicia sesión antes de usarlo (porque, por ejemplo, recordó la contraseña). Es lo deseable, pero conviene saberlo cuando alguien diga "el enlace no me funciona".
- **Una contraseña débil no gasta el enlace.** `validar_password` usa los `AUTH_PASSWORD_VALIDATORS` con el usuario real (el "parecida al email" funciona) y responde 400 en `password` **antes** de guardar nada: el usuario corrige y reenvía con el mismo enlace.
- **Contraseña y activación van juntas**: `completar_registro()` hace un único `UPDATE` de `password` e `is_active`. No hay un momento en que la cuenta esté activa sin la contraseña elegida.
- **Solo completa registros pendientes** (`registro_pendiente()`): un enlace válido de "recuperar contraseña" de una cuenta activa no sirve aquí, y una cuenta que desactivó el personal (inactiva, pero con contraseña) no se reactiva por esta vía.
- **Completar no inicia sesión**, igual que confirmar la recuperación (§7): responde 204 y Angular lleva al *login*. Así los *tokens* solo se emiten en un sitio, `/auth/login/`, con su *throttle*.
- El *throttle* `"registro"` (5 por hora, §3) también limita el uso del registro para llenar de correos el buzón de alguien.

## 7. `me`, cambiar y recuperar contraseña

Los dos *serializers* de la recuperación:

```python
# usuarios/api/serializers.py (añade)
class EmailSerializer(serializers.Serializer):
    """El body de pedir la recuperación. Un email mal escrito es un 400, que no dice nada de qué cuentas existen."""

    email = serializers.EmailField()


class ConfirmarRecuperacionSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True)
```

```python
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken


class Yo(generics.RetrieveUpdateAPIView):
    serializer_class = UsuarioSerializer

    def get_object(self):
        return self.request.user


class CambiarPasswordSerializer(serializers.Serializer):
    actual = serializers.CharField(write_only=True)
    nueva = serializers.CharField(write_only=True)

    def validate_actual(self, valor):
        if not self.context["request"].user.check_password(valor):
            raise serializers.ValidationError(_("La contraseña actual no es correcta."))
        return valor

    def validate_nueva(self, valor):
        password_validation.validate_password(valor, user=self.context["request"].user)
        return valor


class CambiarPassword(generics.GenericAPIView):
    serializer_class = CambiarPasswordSerializer

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        request.user.set_password(s.validated_data["nueva"])
        request.user.save(update_fields=["password"])
        cerrar_todas_las_sesiones(request.user)          # también la actual (la nota 🔐 de abajo)
        return Response(status=status.HTTP_204_NO_CONTENT)


def cerrar_todas_las_sesiones(usuario) -> None:
    """Invalida todos los refresh tokens del usuario (los access mueren solos en minutos)."""
    for token in OutstandingToken.objects.filter(user=usuario):
        BlacklistedToken.objects.get_or_create(token=token)


class SolicitarRecuperacion(VistaPublicaAuth):        # base de la sección 4
    throttle_scope = "recuperar"

    def post(self, request, **kwargs):
        s = EmailSerializer(data=request.data)  # como cualquier body: validado (una lista aquí era un 500)
        s.is_valid(raise_exception=True)
        solicitar_recuperacion(s.validated_data["email"])   # usuarios/services.py, §6
        # 🔐 misma respuesta exista o no: no reveles qué emails están registrados
        return Response({"detail": _("Si el email existe, te hemos enviado un enlace.")})


class ConfirmarRecuperacion(VistaPublicaAuth):        # base de la sección 4

    def post(self, request, **kwargs):
        s = ConfirmarRecuperacionSerializer(data=request.data)   # uid, token y password
        s.is_valid(raise_exception=True)
        usuario = usuario_desde_enlace(s.validated_data["uid"], s.validated_data["token"])
        if usuario is None:
            return Response({"detail": _("Enlace no válido o caducado.")}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validar_password(s.validated_data["password"], usuario)
        except serializers.ValidationError as error:  # validadores de Django → 400
            return Response({"password": error.detail}, status=status.HTTP_400_BAD_REQUEST)
        usuario.set_password(s.validated_data["password"])
        usuario.save(update_fields=["password"])        # cambia el hash → el enlace deja de valer
        cerrar_todas_las_sesiones(usuario)              # quien recupera la cuenta echa a quien la tuviera
        return Response(status=status.HTTP_204_NO_CONTENT)
```

> 📝 `solicitar_recuperacion()` (en el *service* del §6) envía el enlace de "nueva contraseña" a una cuenta activa, y a un registro pendiente, que aún no tiene contraseña que recuperar, el de completar el registro. A cualquier otro email, nada; y la respuesta es la misma en todos los casos.

> 📝 `validate_password` lanza una `ValidationError` **de Django**, que no es una *exception* de DRF: sin convertirla, la *view* respondería 500 a una contraseña débil. Por eso `ConfirmarRecuperacion` usa `validar_password()` (§6, en `usuarios/api/serializers.py`), que la convierte en una de DRF, y responde 400 en `password`. Dentro de un *serializer*, como `validate_nueva` de `CambiarPassword`, no hace falta: DRF ya convierte las `ValidationError` de Django que salen de un `validate_<field>`.

> 🔐 **Cambiar la contraseña cierra todas las sesiones, también la actual.** Pasar los *refresh* a la *blacklist* no basta: un *access* robado seguiría valiendo hasta que caduque (10 minutos). Con `CHECK_REVOKE_TOKEN = True` (§3), simplejwt mete en cada *token* un *hash* de la contraseña del usuario y, en cada *request*, lo compara con el actual: al cambiarla, todos los *access* emitidos dan 401 al instante. Cuesta una comparación por *request* (el usuario ya se carga para comprobar `is_active`). La alternativa sin esa carga, `JWTStatelessUserAuthentication`, no consulta la BD: ni detecta usuarios desactivados ni contraseñas cambiadas, y por eso no la usamos.

## 8. *Authentication* de WebSockets y de otros clientes

- WebSockets (Channels): el navegador no deja poner el *header* `Authorization`. Angular pide con su *access* un *ticket* de un solo uso (`POST /api/v1/notificaciones/ws-ticket/`) y abre el WebSocket con `?ticket=…` (módulo 25 §5). El *access* no aparece en ninguna URL.
- Clientes de máquina a máquina (*machine-to-machine*: un *script*, otro *service*): un *service account* (usuario de servicio) con un *token* de larga duración, o `authtoken` de DRF; y si son muchos, `djangorestframework-api-key`.

## 9. *Social login* y 2FA

No reinventes OAuth: **django-allauth** tiene un modo *headless* (API JSON pensada para SPAs) con *login* de Google, GitHub, etc., verificación de email y MFA (*Multi-Factor Authentication*: TOTP, *Time-based One-Time Password*; códigos de recuperación, *passkeys*). Si tu proyecto lo necesita, es la opción más completa; los conceptos (*tokens* de un solo uso, *sessions*, *cookies* seguras) son los de este módulo.

---

## ❌ Errores típicos

- Guardar JWT en `localStorage`.
- *Access tokens* de horas o días.
- Meter datos sensibles en el *payload* del JWT (no está cifrado).
- Confiar en *claims* para autorizar (*authorization*) en el servidor sin comprobar *permissions*.
- *Refresh tokens* sin *rotation* ni *blacklist*.
- Revelar si un email existe en el login, el registro o la recuperación.
- Pedir la contraseña en el registro y que el enlace del email solo "verifique" la cuenta: quien registró el email primero conoce la contraseña (*account pre-hijacking*, §6).
- `SIGNING_KEY` = `SECRET_KEY` y en el repositorio.
- No limitar intentos de *login* (*rate limiting*, módulo 36).
- Olvidar `authentication_classes = []` en *login*/*refresh*: un *access* caducado en el *header* haría fallar el *login* con 401.

---

## 🏋️ Ejercicio

1. Instala simplejwt con *blacklist* y configura `SIMPLE_JWT` con *access* de 10 minutos y *rotation*.
2. Implementa `login`, `refresh` y `logout` con el *refresh* en *cookie* `HttpOnly`. Pruébalos con `curl -c cookies.txt -b cookies.txt`.
3. Comprueba que, tras la *rotation*, el *refresh* antiguo devuelve 401.
4. Implementa el registro sin contraseña con el enlace para completarlo (mira los emails en Mailpit, módulo 22), `me`, cambio y recuperación de contraseña.
5. Escribe tests para: *login* correcto e incorrecto, *refresh* sin *cookie* (401), *refresh* reutilizado tras la *rotation* (401), una *cookie* forjada sin `jti` (401, no 500), dos *refresh* a la vez con la misma *cookie* (solo uno rota), *logout* invalida el *refresh*, recuperación con email inexistente devuelve lo mismo que con uno existente, el registro responde lo mismo para un email nuevo, pendiente o con cuenta, y registrar un email ajeno no da acceso a esa cuenta.

<details>
<summary>Solución</summary>

**1. *Settings*.** `uv add djangorestframework-simplejwt`; `"rest_framework_simplejwt.token_blacklist"` en `THIRD_PARTY_APPS`; en `REST_FRAMEWORK`, JWT primero y los *throttles* del §3 (dentro del diccionario, no con `REST_FRAMEWORK[...] =` debajo, para tenerlo todo junto). `SIMPLE_JWT`, `JWT_REFRESH_COOKIE` y además:

```python
# base.py
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:4200")  # enlaces de los emails
```

```python
# prod.py: Secure siempre, aunque alguien deje DJANGO_DEBUG=True en el .env del servidor
JWT_REFRESH_COOKIE = {**JWT_REFRESH_COOKIE, "secure": True}  # noqa: F405
```

**2 y 3. Login, refresh y logout.** `usuarios/api/auth.py` del §4, tal cual. Con `curl` (comprobado):

```bash
curl -s -c cookies.txt -X POST localhost:8000/api/v1/auth/login/ \
     -H "Content-Type: application/json" -d '{"email":"tu@email","password":"…"}'
# {"access":"eyJhbGciOiJIUzI1NiIs…"}
grep refresh cookies.txt          # #HttpOnly_localhost … /api/v1/auth/ … refresh eyJ…
cp cookies.txt antiguo.txt
curl -s -b cookies.txt -c cookies.txt -X POST localhost:8000/api/v1/auth/refresh/   # rota
curl -s -b antiguo.txt -X POST localhost:8000/api/v1/auth/refresh/
# {"detail":"Token is blacklisted","code":"token_not_valid"}    → 401
curl -s -b cookies.txt -c cookies.txt -X POST localhost:8000/api/v1/auth/logout/      # 204
curl -s -b cookies.txt -X POST localhost:8000/api/v1/auth/refresh/
# {"detail":"Sin sesión."}                                      → 401
```

**4. Registro, `me` y contraseñas.** El *service* del §6 en `usuarios/services.py`. Las tres *tasks* de email (completar el registro, "ya tienes una cuenta" y recuperar la contraseña), con `django.tasks` (módulo 26), cada una en el idioma del usuario (`translation.override`, como el recordatorio del módulo 28):

```python
# usuarios/tasks.py — emails de cuenta con django.tasks (cola "emails", módulo 26)
from django.core.mail import send_mail
from django.tasks import task
from django.utils import translation
from django.utils.translation import gettext as _

from .enlaces import generar_enlace
from .models import Usuario


@task(queue_name="emails", priority=50)  # más prioridad que los recordatorios: el usuario espera
def enviar_email_completar_registro(usuario_id: int) -> None:
    usuario = Usuario.objects.get(pk=usuario_id)
    # El enlace, aquí y no al encolar: el token no se guarda en la cola
    enlace = generar_enlace(usuario, "completar-registro")
    with translation.override(usuario.idioma):  # en una tarea no hay idioma activo: el del usuario
        send_mail(
            _("Completa tu registro"),
            _(
                "Hola %(nombre)s:\n\nPara completar tu registro, elige tu contraseña en este "
                "enlace:\n%(enlace)s\n\nSi no te has registrado tú, ignora este mensaje: "
                "sin ese paso la cuenta no se activa."
            )
            % {"nombre": usuario.nombre or usuario.email, "enlace": enlace},
            None,
            [usuario.email],
        )


@task(queue_name="emails", priority=50)
def enviar_email_cuenta_existente(usuario_id: int) -> None:
    usuario = Usuario.objects.get(pk=usuario_id)
    # El enlace, aquí y no al encolar: el token no se guarda en la cola
    enlace = generar_enlace(usuario, "nueva-password")
    with translation.override(usuario.idioma):
        send_mail(
            _("Ya tienes una cuenta"),
            _(
                "Hola %(nombre)s:\n\nAlguien ha intentado registrarse con este email, pero ya "
                "tienes una cuenta. Si no recuerdas la contraseña, elige una nueva aquí:\n"
                "%(enlace)s\n\nSi no has sido tú, ignora este mensaje: tu cuenta no ha cambiado."
            )
            % {"nombre": usuario.nombre or usuario.email, "enlace": enlace},
            None,
            [usuario.email],
        )


@task(queue_name="emails", priority=50)
def enviar_email_recuperacion(usuario_id: int) -> None:
    usuario = Usuario.objects.get(pk=usuario_id)
    # El enlace, aquí y no al encolar: el token no se guarda en la cola
    enlace = generar_enlace(usuario, "nueva-password")
    with translation.override(usuario.idioma):
        send_mail(
            _("Recupera tu contraseña"),
            _(
                "Para elegir una contraseña nueva entra en:\n%(enlace)s\n\n"
                "Si no lo has pedido tú, ignora este mensaje."
            )
            % {"enlace": enlace},
            None,
            [usuario.email],
        )
```

Los *serializers*. Un `validar_password` común convierte la `ValidationError` **de Django** en una de DRF: así los tres sitios que validan contraseñas devuelven 400 con el *field*, nunca 500.

```python
# usuarios/api/serializers.py
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext as _
from rest_framework import serializers

Usuario = get_user_model()


def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django, convertidos en error de DRF (400, no 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError(list(error.messages)) from error


class EmailSerializer(serializers.Serializer):
    """El body de pedir la recuperación. Un email mal escrito es un 400, que no dice nada de qué cuentas existen."""

    email = serializers.EmailField()


class UsuarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Usuario
        fields = ["id", "email", "nombre", "apellidos", "idioma", "zona_horaria", "fecha_alta"]
        read_only_fields = ["id", "email", "fecha_alta"]  # el email no se cambia con un PATCH


class RegistroSerializer(serializers.Serializer):
    """Solo datos que no son secretos: la contraseña se elige al completar el registro."""

    email = serializers.EmailField()
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_email(self, email):
        # Sin comprobar si ya existe: la respuesta es la misma para un email nuevo o registrado
        return Usuario.objects.normalize_email(email).lower()


class CompletarRegistroSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class CambiarPasswordSerializer(serializers.Serializer):
    actual = serializers.CharField(write_only=True)
    nueva = serializers.CharField(write_only=True)

    def validate_actual(self, valor):
        if not self.context["request"].user.check_password(valor):
            raise serializers.ValidationError(_("La contraseña actual no es correcta."))
        return valor

    def validate_nueva(self, valor):
        validar_password(valor, self.context["request"].user)
        return valor


class ConfirmarRecuperacionSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True)
```

```python
# usuarios/api/views.py
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from usuarios.enlaces import usuario_desde_enlace
from usuarios.services import (
    completar_registro,
    registro_pendiente,
    solicitar_recuperacion,
    solicitar_registro,
)

from .auth import VistaPublicaAuth
from .serializers import (
    CambiarPasswordSerializer,
    CompletarRegistroSerializer,
    ConfirmarRecuperacionSerializer,
    RegistroSerializer,
    UsuarioSerializer,
    validar_password,
)

ENLACE_NO_VALIDO = {"detail": gettext_lazy("Enlace no válido o caducado.")}


def cerrar_todas_las_sesiones(usuario) -> None:
    """Invalida todos los refresh tokens del usuario (los access mueren solos en minutos)."""
    for token in OutstandingToken.objects.filter(user=usuario):
        BlacklistedToken.objects.get_or_create(token=token)


class Yo(generics.RetrieveUpdateAPIView):
    """GET/PATCH /api/v1/auth/me/: el usuario autenticado, sin id en la URL (no hay IDOR posible)."""

    serializer_class = UsuarioSerializer
    http_method_names = ["get", "patch", "head", "options"]  # sin PUT

    def get_object(self):
        return self.request.user


class Registro(generics.GenericAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registro"

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        solicitar_registro(**s.validated_data)
        # 🔐 misma respuesta para un email nuevo, pendiente o con cuenta: no revela cuáles existen
        return Response(
            {"detail": _("Revisa tu email: te hemos enviado un enlace para continuar.")},
            status=status.HTTP_202_ACCEPTED,
        )


class CompletarRegistro(VistaPublicaAuth):
    def post(self, request, **kwargs):
        s = CompletarRegistroSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usuario = usuario_desde_enlace(s.validated_data["uid"], s.validated_data["token"])
        if usuario is None or not registro_pendiente(usuario):
            return Response(ENLACE_NO_VALIDO, status=status.HTTP_400_BAD_REQUEST)
        try:
            validar_password(s.validated_data["password"], usuario)
        except serializers.ValidationError as error:  # validadores de Django → 400
            return Response({"password": error.detail}, status=status.HTTP_400_BAD_REQUEST)
        completar_registro(usuario, s.validated_data["password"])  # contraseña + activa, a la vez
        return Response(status=status.HTTP_204_NO_CONTENT)


class CambiarPassword(generics.GenericAPIView):
    serializer_class = CambiarPasswordSerializer

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        request.user.set_password(s.validated_data["nueva"])
        request.user.save(update_fields=["password"])
        cerrar_todas_las_sesiones(request.user)  # las otras sesiones (y esta) deben volver a entrar
        return Response(status=status.HTTP_204_NO_CONTENT)


class SolicitarRecuperacion(VistaPublicaAuth):
    throttle_scope = "recuperar"

    def post(self, request, **kwargs):
        s = EmailSerializer(data=request.data)  # como cualquier body: validado (una lista aquí era un 500)
        s.is_valid(raise_exception=True)
        solicitar_recuperacion(s.validated_data["email"])
        # 🔐 misma respuesta exista o no: no reveles qué emails están registrados
        return Response({"detail": _("Si el email existe, te hemos enviado un enlace.")})


class ConfirmarRecuperacion(VistaPublicaAuth):
    def post(self, request, **kwargs):
        s = ConfirmarRecuperacionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usuario = usuario_desde_enlace(s.validated_data["uid"], s.validated_data["token"])
        if usuario is None:
            return Response(ENLACE_NO_VALIDO, status=status.HTTP_400_BAD_REQUEST)
        try:
            validar_password(s.validated_data["password"], usuario)
        except serializers.ValidationError as error:  # validadores de Django → 400
            return Response({"password": error.detail}, status=status.HTTP_400_BAD_REQUEST)
        usuario.set_password(s.validated_data["password"])
        usuario.save(update_fields=["password"])  # cambia el hash → el enlace deja de valer
        cerrar_todas_las_sesiones(usuario)
        return Response(status=status.HTTP_204_NO_CONTENT)
```

`usuarios/api/urls.py`, el del §5.

> Desde aquí, los anónimos reciben **401** (JWT va primero y define `WWW-Authenticate: Bearer`). Actualiza los tests de los módulos 32 y 34 que esperaban 403.

**WebSockets con un *ticket*** (el ejercicio 2 del módulo 25). El *middleware* del módulo 25 §5 en `notificaciones/middleware.py`, dentro de `AuthMiddlewareStack`: si no llega *ticket*, **respeta** el usuario de la *session*. Así funcionan las dos cosas, la *session* del admin y el `?ticket=` de Angular:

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

```python
# config/asgi.py
        "websocket": AllowedHostsOriginValidator(  # rechaza orígenes no permitidos
            # Sesión (admin, API navegable) y ?ticket= de un solo uso (Angular): el ticket manda
            AuthMiddlewareStack(TicketAuthMiddleware(URLRouter(websocket_urlpatterns)))
        ),
```

El *ticket* lo da la API, a quien ya se ha autenticado con su *access*. Es una *view* de la app `notificaciones` (en `notificaciones/api/`, como las de las otras apps), con el `IsAuthenticated` de `DEFAULT_PERMISSION_CLASSES`:

```python
# notificaciones/api/views.py
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from notificaciones.middleware import DURACION_TICKET, crear_ticket


class TicketWebSocketView(APIView):
    """Ticket de un solo uso para abrir el WebSocket: el JWT nunca viaja en la URL."""

    def post(self, request, *args, **kwargs):
        return Response(
            {"ticket": crear_ticket(request.user), "caduca_en": DURACION_TICKET},
            status=status.HTTP_201_CREATED,
        )
```

```python
# notificaciones/api/urls.py
from django.urls import path

from .views import TicketWebSocketView

urlpatterns = [
    path("notificaciones/ws-ticket/", TicketWebSocketView.as_view(), name="ws-ticket"),
]
```

```python
# config/api_urls.py (añade)
    path("", include("notificaciones.api.urls")),  # ticket del WebSocket (módulo 35)
```

> 🔐 `_usuario` filtra por `is_active=True`: si desactivas una cuenta, sus *tickets* pendientes ya no abren nada.

```python
# notificaciones/tests/test_websockets.py (añade; arriba, from django.core.cache import cache)
# ── módulo 35: ticket de un solo uso (el JWT no viaja en la URL) ──
@database_sync_to_async
def pedir_ticket(email: str | None = None):
    from rest_framework.test import APIClient
    from rest_framework_simplejwt.tokens import AccessToken

    api = APIClient()
    if email:
        token = AccessToken.for_user(Usuario.objects.create_user(email))
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return api.post("/api/v1/notificaciones/ws-ticket/")


async def conectar_con(query: str) -> WebsocketCommunicator:
    ws = WebsocketCommunicator(application, f"/ws/notificaciones/?{query}", headers=[ORIGEN])
    conectado, _ = await ws.connect()
    assert conectado  # se acepta siempre; sin usuario, el consumer cierra con 4401
    return ws


async def test_el_ticket_exige_autenticacion():
    assert (await pedir_ticket()).status_code == 401


async def test_conecta_con_el_ticket_una_sola_vez():
    r = await pedir_ticket("ws@example.com")
    assert r.status_code == 201 and r.json()["caduca_en"] == 30
    ticket = r.json()["ticket"]
    assert len(ticket) >= 32

    ws = await conectar_con(f"ticket={ticket}")
    assert await ws.receive_json_from() == {"tipo": "conectado"}
    await ws.disconnect()

    otra = await conectar_con(f"ticket={ticket}")  # un solo uso
    assert await otra.receive_output() == {"type": "websocket.close", "code": 4401}


async def test_ticket_caducado_o_inventado_es_anonimo():
    ticket = (await pedir_ticket("ws@example.com")).json()["ticket"]
    await cache.adelete(f"ws-ticket:{ticket}")  # lo que hace la cache a los 30 s
    for query in (f"ticket={ticket}", "ticket=inventado"):
        ws = await conectar_con(query)
        assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}


async def test_el_jwt_en_la_url_no_autentica():
    from rest_framework_simplejwt.tokens import AccessToken

    usuario = await database_sync_to_async(Usuario.objects.create_user)("jwt@example.com")
    ws = await conectar_con(f"token={AccessToken.for_user(usuario)}")
    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}
```

**5. Tests.** `APIClient` guarda y reenvía las *cookies* igual que el navegador, así que el flujo de *refresh* se prueba tal cual. Los emails, con `mail.outbox`, y el enlace se saca del *body*:

```python
"""Ejercicio del módulo 35: JWT con refresh en cookie HttpOnly, registro y contraseñas."""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from django.core import mail
from django.db import connection
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from usuarios.models import Usuario
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
CLAVE = "clave-segura-123"


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def ana():
    return UsuarioFactory(email="ana@example.com")  # contraseña de la factory: CLAVE


def login(api, email="ana@example.com", password=CLAVE):
    return api.post("/api/v1/auth/login/", {"email": email, "password": password})


# ── Login ──
def test_login_correcto_da_access_y_cookie_httponly(api, ana):
    r = login(api)
    assert r.status_code == 200 and set(r.json()) == {"access"}  # el refresh NO va en el cuerpo
    cookie = r.cookies["refresh"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict"
    assert cookie["path"] == "/api/v1/auth/"

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
    assert api.get("/api/v1/auth/me/").json()["email"] == "ana@example.com"


@pytest.mark.parametrize(
    ("email", "password"), [("ana@example.com", "mala"), ("nadie@example.com", CLAVE)]
)
def test_login_incorrecto_es_401_y_mismo_mensaje(api, ana, email, password):
    r = login(api, email, password)
    assert r.status_code == 401  # no 403: ver la nota de VistaPublicaAuth
    assert "refresh" not in r.cookies


def test_login_ignora_un_access_caducado_en_la_cabecera(api, ana):
    api.credentials(HTTP_AUTHORIZATION="Bearer basura")
    assert login(api).status_code == 200  # authentication_classes = []


# ── Refresh, rotación y logout ──
def test_refresh_sin_cookie_es_401(api):
    assert api.post("/api/v1/auth/refresh/").status_code == 401


def test_refresh_rota_y_el_antiguo_deja_de_valer(api, ana):
    login(api)
    antiguo = api.cookies["refresh"].value
    r = api.post("/api/v1/auth/refresh/")  # APIClient reenvía las cookies, como el navegador
    assert r.status_code == 200 and "access" in r.json()
    nuevo = api.cookies["refresh"].value
    assert nuevo != antiguo

    ladron = APIClient()
    ladron.cookies["refresh"] = antiguo
    assert ladron.post("/api/v1/auth/refresh/").status_code == 401  # en la lista negra


def test_refresh_con_una_cookie_forjada_sin_jti_es_401(api):
    # sin jti y firmado con otra clave: no hay nada que bloquear, y el serializer lo rechaza
    clave_ajena = "una-clave-que-no-es-la-del-servidor"
    falso = jwt.encode({"token_type": "refresh", "exp": int(time.time()) + 60}, clave_ajena)
    api.cookies["refresh"] = falso
    assert api.post("/api/v1/auth/refresh/").status_code == 401


# transaction=True: cada hilo usa su propia conexión y solo ve lo confirmado (como dos requests reales)
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_dos_refresh_a_la_vez_con_la_misma_cookie_solo_uno_rota(ana, monkeypatch):
    api = APIClient()
    login(api)
    cookie = api.cookies["refresh"].value

    # Ensancha la carrera: cada request espera (hasta 1 s) a que la otra también haya comprobado
    # que la cookie no está en la lista negra. Sin el bloqueo, las dos pasan y las dos rotan.
    original, barrera = RefreshToken.check_blacklist, threading.Barrier(2, timeout=1)

    def comprobar_y_esperar(token):
        original(token)
        try:
            barrera.wait()
        except threading.BrokenBarrierError:
            pass  # la otra request está esperando el bloqueo: no llegará

    monkeypatch.setattr(RefreshToken, "check_blacklist", comprobar_y_esperar)

    def refrescar(_):
        cliente = APIClient()
        cliente.cookies["refresh"] = cookie
        try:
            return cliente.post("/api/v1/auth/refresh/").status_code
        finally:
            connection.close()  # la conexión de este hilo

    with ThreadPoolExecutor(max_workers=2) as hilos:
        assert sorted(hilos.map(refrescar, range(2))) == [200, 401]


def test_logout_invalida_el_refresh(api, ana):
    login(api)
    refresh = api.cookies["refresh"].value
    assert api.post("/api/v1/auth/logout/").status_code == 204
    assert api.cookies["refresh"].value == ""  # cookie borrada
    otro = APIClient()
    otro.cookies["refresh"] = refresh
    assert otro.post("/api/v1/auth/refresh/").status_code == 401


@pytest.mark.parametrize("cabeceras", [{"HTTP_ORIGIN": "http://testserver"}, {"HTTP_REFERER": "http://testserver/x"}])
def test_refresh_y_logout_desde_la_web_de_gastos(api, ana, cabeceras):
    login(api)
    assert api.post("/api/v1/auth/refresh/", **cabeceras).status_code == 200
    assert api.post("/api/v1/auth/logout/", **cabeceras).status_code == 204


@pytest.mark.parametrize(
    "cabeceras",
    [
        {"HTTP_ORIGIN": "https://www.tudominio.com"},  # otro subdominio: el mismo *site*, la cookie viaja
        {"HTTP_ORIGIN": "null"},  # un iframe con sandbox, un documento sin origen
        {"HTTP_REFERER": "https://www.tudominio.com/tienda"},  # sin Origin, el Referer
        {"HTTP_ORIGIN": "https://www.tudominio.com", "HTTP_REFERER": "http://testserver/x"},  # manda Origin
    ],
)
def test_refresh_y_logout_desde_otra_pagina_son_403_y_la_sesion_sigue(api, ana, cabeceras):
    login(api)
    assert api.post("/api/v1/auth/refresh/", **cabeceras).status_code == 403
    assert api.post("/api/v1/auth/logout/", **cabeceras).status_code == 403
    assert api.post("/api/v1/auth/refresh/").status_code == 200  # contraprueba: ni rotó ni cerró la sesión


def test_throttle_de_login(api, ana):
    for _ in range(5):
        login(api, password="mala")
    assert login(api).status_code == 429  # ni siquiera con la buena: espera un minuto


# ── Registro: solo el email; la contraseña se elige desde el enlace del correo ──
def enlace_del_email(indice=-1) -> tuple[str, str]:
    cuerpo = mail.outbox[indice].body
    uid, token = re.search(r"uid=([^&\s]+)&token=([^\s]+)", cuerpo).groups()
    return uid, token


@pytest.fixture
def registrar(api, django_capture_on_commit_callbacks):
    def registrar(email, **datos):
        with django_capture_on_commit_callbacks(execute=True):
            return api.post("/api/v1/auth/registro/", {"email": email, **datos})

    return registrar


def completar(api, uid, token, password):
    return api.post(
        "/api/v1/auth/completar-registro/", {"uid": uid, "token": token, "password": password}
    )


def test_registro_sin_contrasena_y_completar_con_el_enlace(api, registrar):
    r = registrar("Luis@Example.com", nombre="Luis", password="la-ignora-123")
    assert r.status_code == 202
    usuario = Usuario.objects.get(email="luis@example.com")  # normalizado
    assert not usuario.is_active and not usuario.has_usable_password()  # el password, ignorado
    assert login(api, "luis@example.com", "la-ignora-123").status_code == 401

    assert mail.outbox[-1].subject == "Completa tu registro"
    assert "http://localhost:4200/completar-registro?uid=" in mail.outbox[-1].body
    uid, token = enlace_del_email()
    assert completar(api, uid, "x", "otra-clave-larga-9").status_code == 400
    assert completar(api, uid, token, "otra-clave-larga-9").status_code == 204
    assert login(api, "luis@example.com", "otra-clave-larga-9").status_code == 200
    assert completar(api, uid, token, "y-otra-clave-8").status_code == 400  # de un solo uso


def test_registro_misma_respuesta_para_email_nuevo_pendiente_o_con_cuenta(api, ana, registrar):
    nuevo = registrar("nuevo@example.com")
    pendiente = registrar("nuevo@example.com")
    con_cuenta = registrar("ANA@example.com")
    assert nuevo.status_code == pendiente.status_code == con_cuenta.status_code == 202
    assert nuevo.json() == pendiente.json() == con_cuenta.json()

    asuntos = [(m.to, m.subject) for m in mail.outbox]
    assert asuntos == [
        (["nuevo@example.com"], "Completa tu registro"),
        (["nuevo@example.com"], "Completa tu registro"),  # el mismo enlace, otra vez
        (["ana@example.com"], "Ya tienes una cuenta"),
    ]
    assert "http://localhost:4200/nueva-password?uid=" in mail.outbox[-1].body
    assert Usuario.objects.filter(email__iexact="ana@example.com").count() == 1
    assert login(api).status_code == 200  # la cuenta de Ana no ha cambiado


@pytest.mark.parametrize(
    ("password", "fragmento"),
    [("1234", "demasiado corta"), ("password123", "demasiado común"), ("luisgarcia", "similar")],
)
def test_completar_valida_la_password_sin_gastar_el_enlace(api, registrar, password, fragmento):
    registrar("luisgarcia@example.com", nombre="Luis")
    uid, token = enlace_del_email()
    r = completar(api, uid, token, password)
    assert r.status_code == 400 and fragmento in " ".join(r.json()["password"])
    assert completar(api, uid, token, "otra-clave-larga-9").status_code == 204  # sigue valiendo


def test_el_enlace_de_otro_usuario_no_vale(api, registrar):
    registrar("luis@example.com")
    uid_luis, _ = enlace_del_email()
    registrar("eva@example.com")
    _, token_eva = enlace_del_email()
    assert completar(api, uid_luis, token_eva, "otra-clave-larga-9").status_code == 400


def test_registrar_un_email_ajeno_no_da_acceso(api, registrar):
    # Alguien registra el email de Eva antes que ella, con una contraseña que conoce.
    registrar("eva@example.com", password="clave-del-otro-123")
    assert login(api, "eva@example.com", "clave-del-otro-123").status_code == 401
    # Solo quien lee el buzón de Eva puede elegir la contraseña; y será la de Eva.
    uid, token = enlace_del_email()
    assert completar(api, uid, token, "clave-de-eva-456").status_code == 204
    assert login(api, "eva@example.com", "clave-de-eva-456").status_code == 200
    assert login(APIClient(), "eva@example.com", "clave-del-otro-123").status_code == 401


def test_recuperar_con_el_registro_pendiente_envia_el_de_completar(
    api, registrar, django_capture_on_commit_callbacks
):
    registrar("luis@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/v1/auth/recuperar-password/", {"email": "luis@example.com"})
    assert mail.outbox[-1].subject == "Completa tu registro"
    uid, token = enlace_del_email()
    assert completar(api, uid, token, "otra-clave-larga-9").status_code == 204


def test_completar_no_vale_para_una_cuenta_activa(api, ana, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/v1/auth/recuperar-password/", {"email": "ana@example.com"})
    uid, token = enlace_del_email()  # un enlace válido… de recuperar contraseña
    assert completar(api, uid, token, "otra-clave-larga-9").status_code == 400


def test_cuenta_desactivada_no_recibe_enlaces(
    api, ana, registrar, django_capture_on_commit_callbacks
):
    ana.is_active = False  # la desactivó el personal: ni registro ni recuperación la reactivan
    ana.save()
    assert registrar("ana@example.com").status_code == 202
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/v1/auth/recuperar-password/", {"email": "ana@example.com"})
    assert mail.outbox == []


# ── Cambiar y recuperar contraseña ──
def test_cambiar_password_cierra_las_sesiones(api, ana):
    access = login(api).json()["access"]
    refresh = api.cookies["refresh"].value
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    r = api.post("/api/v1/auth/cambiar-password/", {"actual": "mala", "nueva": "nueva-clave-456"})
    assert r.status_code == 400 and "actual" in r.json()
    r = api.post("/api/v1/auth/cambiar-password/", {"actual": CLAVE, "nueva": "nueva-clave-456"})
    assert r.status_code == 204
    assert api.get("/api/v1/auth/me/").status_code == 401  # el access de antes ya no vale
    otro = APIClient()
    otro.cookies["refresh"] = refresh
    assert otro.post("/api/v1/auth/refresh/").status_code == 401  # sesión cerrada
    assert login(APIClient(), password="nueva-clave-456").status_code == 200


def test_recuperar_misma_respuesta_exista_o_no(api, ana, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        existe = api.post("/api/v1/auth/recuperar-password/", {"email": "ana@example.com"})
        no_existe = api.post("/api/v1/auth/recuperar-password/", {"email": "x@example.com"})
    assert (existe.status_code, existe.json()) == (no_existe.status_code, no_existe.json())
    assert len(mail.outbox) == 1  # solo al que existe


def test_recuperar_con_un_body_que_no_es_un_email_es_400(api):
    # Con request.data.get, una lista llegaba al filtro del ORM: un 500 en un endpoint público
    r = api.post("/api/v1/auth/recuperar-password/", {"email": ["ana@example.com"]}, format="json")
    assert r.status_code == 400


def test_recuperar_y_el_enlace_es_de_un_solo_uso(api, ana, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/v1/auth/recuperar-password/", {"email": "ana@example.com"})
    uid, token = enlace_del_email()
    url = "/api/v1/auth/recuperar-password/confirmar/"
    r = api.post(url, {"uid": uid, "token": token, "password": "123"})
    assert r.status_code == 400 and "password" in r.json()  # validadores de Django → 400, no 500
    assert (
        api.post(url, {"uid": uid, "token": token, "password": "otra-mas-segura-7"}).status_code
        == 204
    )
    assert (
        api.post(url, {"uid": uid, "token": token, "password": "y-otra-mas-8"}).status_code == 400
    )
    assert login(api, password="otra-mas-segura-7").status_code == 200


def test_la_cola_no_guarda_el_enlace(api, ana, django_capture_on_commit_callbacks):
    # Los argumentos de una task se guardan en la tabla de la cola: solo el id, el token lo genera la task
    from django.tasks.signals import task_enqueued

    encoladas = []
    task_enqueued.connect(apuntar := lambda sender, task_result, **_: encoladas.append(task_result.args))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            api.post("/api/v1/auth/recuperar-password/", {"email": "ana@example.com"})
    finally:
        task_enqueued.disconnect(apuntar)
    assert encoladas == [[ana.pk]]  # lo que guardaría django_tasks_db: el id, sin enlace
    assert enlace_del_email()  # y el email lleva su enlace
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cuándo elegirías la *session* de Django y cuándo JWT?
2. ¿Por qué no guardar el JWT en `localStorage`? ¿Dónde lo guardarías?
3. ¿Qué problema resuelve la *rotation* de *refresh tokens* con *blacklist*?
4. ¿Está cifrado (*encrypted*) el contenido de un JWT?
5. ¿Cómo generas un enlace de recuperación de contraseña seguro sin guardarlo en la BD?
6. ¿Cómo cierras todas las *sessions* de un usuario que ha cambiado la contraseña?
7. ¿Qué es el *account pre-hijacking*? ¿Por qué el registro de la biblioteca no pide la contraseña y responde siempre lo mismo?
