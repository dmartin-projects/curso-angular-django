# 90 · Ampliación: OAuth 2.0/2.1 y OpenID Connect a fondo: Gastos como *authorization server*

> **Objetivo:** entender **OAuth 2.0/2.1** y **OpenID Connect** (OIDC) al nivel que se pide en una entrevista de *backend* y montarlos en *Gastos* con la arquitectura hexagonal de los módulos 87-89. Gastos pasa a ser también un ***authorization server***: otras aplicaciones (un CLI, la futura app móvil, el agente de la Parte 7) piden acceso a la cuenta de un usuario **sin conocer su contraseña**, con ***authorization code* + PKCE** (*Proof Key for Code Exchange*), ***refresh tokens*** que rotan y detectan su reutilización, ***client credentials*** para servicios, **ID tokens** firmados con RS256 y publicados en un **JWKS**, y el **RFC 9700** (la *security BCP*, *Best Current Practice*, de OAuth) activado de serie. La API se convierte además en ***resource server***: un token de una aplicación solo hace lo que permite su ***scope* Y** el rol del usuario en el hogar. Y como cliente, `gastos-cli`, un ***native app*** escrito a mano para ver el flujo desde el otro lado: `state`, `nonce`, PKCE, *loopback redirect* y la validación completa del ID token.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 89 y no toca el proyecto base. El código de referencia está en los *commits* `90` (el cuerpo del módulo) y `90 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores (el servicio de estadísticas de §6 y el CLI de §16, por ejemplo); el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el primero de una serie de tres sobre autenticación: el **91** hace de Gastos un **cliente** OIDC (*social login* con Google, GitHub y Apple) y el **92** añade MFA, *passkeys* y sesiones.
>
> **Módulos que se aplican:** 12-13 (autenticación y *sessions* de Django), 29 (seguridad web: CSRF, *clickjacking*), 35 (JWT con simplejwt: *access* en memoria, *refresh* en *cookie* `HttpOnly`), 36 (permisos y roles por hogar), 38 (OpenAPI), 80 (el *login* de la SPA y su *interceptor*), 82 (Playwright), 83 y 86 (despliegue: Vercel delante de la API, secretos con SOPS) y 87-89 (arquitectura hexagonal, `Actor`, *composition root*, import-linter).
>
> **Documentación oficial:** [RFC 6749: OAuth 2.0](https://www.rfc-editor.org/rfc/rfc6749) · [RFC 6750: *Bearer tokens*](https://www.rfc-editor.org/rfc/rfc6750) · [RFC 7636: PKCE](https://www.rfc-editor.org/rfc/rfc7636) · [RFC 8252: OAuth para *native apps*](https://www.rfc-editor.org/rfc/rfc8252) · [RFC 9700: *OAuth 2.0 Security Best Current Practice*](https://www.rfc-editor.org/rfc/rfc9700) · [*draft* de OAuth 2.1](https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/) · [RFC 10017: OAuth para aplicaciones de navegador](https://www.rfc-editor.org/rfc/rfc10017) · [RFC 7009: revocación](https://www.rfc-editor.org/rfc/rfc7009) · [RFC 7662: *introspection*](https://www.rfc-editor.org/rfc/rfc7662) · [RFC 8414: *metadata*](https://www.rfc-editor.org/rfc/rfc8414) · [RFC 8628: *device authorization grant*](https://www.rfc-editor.org/rfc/rfc8628) · [RFC 9207: el parámetro `iss`](https://www.rfc-editor.org/rfc/rfc9207) · [RFC 9068: JWT como *access token*](https://www.rfc-editor.org/rfc/rfc9068) · [RFC 9449: DPoP](https://www.rfc-editor.org/rfc/rfc9449) · [RFC 9126: PAR](https://www.rfc-editor.org/rfc/rfc9126) · [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html) · [OpenID Connect Discovery 1.0](https://openid.net/specs/openid-connect-discovery-1_0.html) · [django-oauth-toolkit](https://django-oauth-toolkit.readthedocs.io/en/latest/) · [oauthlib](https://oauthlib.readthedocs.io/en/latest/) · [PyJWT](https://pyjwt.readthedocs.io/en/stable/)
>
> **Versiones (comprobadas en octubre de 2026):** django-oauth-toolkit 3.4.1 (oauthlib 4.0.1, jwcrypto 1.6.1), PyJWT 2.15, Django 6.1, DRF 3.18. OAuth 2.1 sigue siendo un *Internet-Draft* (`draft-ietf-oauth-v2-1-17`, 31 de octubre de 2026, comprobado en noviembre); el de aplicaciones de navegador se publicó como **RFC 10017** en agosto de 2026.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario: qué es OAuth (y qué no), quién es quién en un flujo y para qué sirve cada parámetro. El resto del módulo es la teoría completa (§1-§9) y el código (§10-§19).

### El problema, con un ejemplo que ya conoces

Quieres apuntar un gasto desde la terminal: `gastos gasto 1 --importe -3.20 --concepto Café`. Y mañana, lo mismo desde una app móvil, o que el agente de la Parte 7 lo haga por ti. ¿Cómo sabe la API de Gastos que **esa aplicación** puede actuar **en tu nombre**?

La forma ingenua: la aplicación te pide tu email y tu contraseña y hace el mismo `POST /api/v1/auth/login/` que la SPA. Funciona, y tiene cuatro problemas:

1. **La aplicación conoce tu contraseña.** Si es de otro (o tiene un fallo), la tiene para siempre y para todo: puede cambiarla, cerrar tu cuenta o entrar en el *backoffice* si eres personal de soporte.
2. **No hay límites.** Recibe los mismos *tokens* que la SPA: todo lo que tú puedes hacer, ella también. Tú querías que apuntara gastos, no que expulsara a alguien del hogar.
3. **No se puede retirar el permiso a una sola aplicación.** Para quitárselo, cambias la contraseña… y se cierran todas tus sesiones.
4. **No escala a lo moderno**: no hay forma de añadir MFA, *passkeys* o el login con Google (módulos 91 y 92) si cada aplicación tiene su propio formulario de contraseña.

**OAuth 2.0** resuelve exactamente esto: la contraseña solo se escribe en una página **de Gastos**; la aplicación recibe un ***access token*** con unos ***scopes*** (lo que tú le dejas hacer), de vida corta, que puedes **revocar** cuando quieras. Y **OpenID Connect** añade lo que OAuth no da: **quién eres** (un **ID token** firmado), que es lo que usa el *social login*.

En este módulo, cada pieza resuelve un problema: el ***authorization code*** (la contraseña no sale de Gastos), **PKCE** (un *code* robado no sirve), los ***scopes*** y la pantalla de **consentimiento** (límites que tú ves), la **revocación** y la **rotación del *refresh token*** (retirar el acceso, detectar un robo) y el **ID token** con su **JWKS** (identidad verificable sin preguntar a nadie).

### La idea en una imagen

![Los cuatro roles de OAuth y el flujo authorization code + PKCE: el cliente abre el navegador, Ana entra y consiente en Gastos, el code vuelve por el navegador, el cliente lo canjea con su code_verifier y llama a la API con el access token](img/90-roles.svg)

- **Cuatro roles** (RFC 6749 §1.1): el ***resource owner*** (Ana, la dueña de los datos), el ***client*** (la aplicación que quiere usarlos, aquí `gastos-cli`), el ***authorization server*** (quien autentica a Ana y emite los *tokens*: `/api/oauth/`) y el ***resource server*** (la API que acepta esos *tokens*: `/api/v1/`). En Gastos los dos últimos son el mismo Django; en una empresa grande, el primero suele ser Auth0, Okta, Keycloak o Microsoft Entra.
- **El *code* viaja por el navegador; los *tokens*, no.** El paso 3 es una redirección (la ve el navegador, puede acabar en un *log* o en el historial). Por eso lo que vuelve es un ***authorization code*** de un solo uso y 60 segundos de vida, y los *tokens* se piden en el paso 4, en una petición directa del cliente al servidor.
- **PKCE** (*Proof Key for Code Exchange*, "pixy"): el cliente genera un secreto (`code_verifier`), manda su hash (`code_challenge`) al empezar y el secreto al canjear. Quien intercepte el *code* no tiene el secreto.
- **El *access token* lleva *scopes*** (`gastos:leer`, `gastos:escribir`): la API comprueba el *scope* **y además** el rol de Ana en el hogar. Lo que la aplicación puede hacer es la **intersección**.

Es la **llave de aparcacoches** (*valet key*) de algunos coches: el aparcacoches puede arrancar y mover el coche, pero no abre el maletero ni la guantera. No le das tu llave; el coche le da una limitada, y si la pierde, anulas esa y no la tuya. En OAuth, la llave limitada es el *access token*, lo que abre son los *scopes*, y quien la entrega (con tu permiso) es el *authorization server*.

| | *Authentication* | *Authorization* |
|---|---|---|
| Pregunta | ¿Quién eres? | ¿Qué puedes hacer? |
| En Gastos | Login con contraseña (módulos 35 y 80); el ID token de OIDC | Rol en el hogar (RBAC, *Role-Based Access Control*: módulo 36); *scopes* de un *token* OAuth |
| Estándar | **OpenID Connect** (encima de OAuth) | **OAuth 2.0** (*delegated authorization*) |
| Resultado | **ID token**: para el cliente, dice quién ha entrado | ***Access token***: para la API, dice qué puede hacer quien lo lleva |

| *Token* | Para quién | Formato en Gastos | Vida | Si se roba |
|---|---|---|---|---|
| ***Access token*** | El *resource server* (la API) | Opaco (`gst_at_…`), se busca en la BD | 10 min | Sirve hasta que caduca o se revoca |
| ***Refresh token*** | El *authorization server* (solo para pedir otro *access*) | Opaco (`gst_rt_…`), rota en cada uso | 30 días sin usarse | La rotación detecta el robo y corta la sesión |
| **ID token** | El **cliente** (nunca se manda a la API) | JWT firmado RS256 | 10 min | No da acceso a nada: solo dice quién se autenticó |

### Pruébalo: PKCE y la validación de un ID token, sin servidor

Un archivo con PyJWT. Primero lo que hace el *authorization server* con PKCE (guardar el `challenge`, comparar el `verifier`); luego lo que hace el cliente con un ID token (firma, `aud`, `nonce`, `alg`).

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/90-oauth/` (la crea el primer comando), fuera de Gastos. Crea ahí `oauth_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala PyJWT solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/90-oauth && cd ~/cursos/labs/90-oauth
# crea oauth_lab.py con el código de abajo
uv run --with "pyjwt[crypto]==2.15.*" python oauth_lab.py
```

```python
# oauth_lab.py — PKCE y la validación de un ID token, sin servidor: lo que comprueba cada lado
import base64
import hashlib
import secrets
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


def b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


# ── PKCE: el cliente se queda el verifier y manda su hash (el challenge) ──
verifier = secrets.token_urlsafe(64)
challenge = b64(hashlib.sha256(verifier.encode()).digest())
codes = {"c-123": challenge}  # el servidor guarda el challenge junto al code que emite


def canjear(code: str, verificador: str) -> bool:
    esperado = codes.get(code)
    if esperado is None or b64(hashlib.sha256(verificador.encode()).digest()) != esperado:
        return False
    del codes[code]  # un code, una sola vez
    return True


print("ladrón con el code y sin verifier:", canjear("c-123", "me-lo-invento"))
print("la app con su verifier:           ", canjear("c-123", verifier))
print("el mismo code otra vez:           ", canjear("c-123", verifier))

# ── El ID token: firmado con la clave PRIVADA del servidor; el cliente lo valida con la PÚBLICA ──
clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ahora = int(time.time())
claims = {"iss": "https://gastos.example.com/api/oauth", "aud": "gastos-cli", "sub": "1",
          "iat": ahora, "exp": ahora + 600, "nonce": "n-1"}  # fmt: skip
id_token = jwt.encode(claims, clave, algorithm="RS256")


def validar(token, nonce="n-1", aud="gastos-cli"):
    try:
        c = jwt.decode(token, clave.public_key(), algorithms=["RS256"], audience=aud,
                       issuer="https://gastos.example.com/api/oauth")  # fmt: skip
        return "válido" if c["nonce"] == nonce else "nonce de otra petición"
    except jwt.PyJWTError as e:
        return f"rechazado: {e}"


print("ID token bueno:          ", validar(id_token))
print("para otra app (aud):     ", validar(id_token, aud="otra-app"))
print("de otra petición (nonce):", validar(id_token, nonce="n-2"))
sin_firma = jwt.encode(claims, None, algorithm="none")  # alg=none: sin firma
print("alg=none:                ", validar(sin_firma))
```

```text
ladrón con el code y sin verifier: False
la app con su verifier:            True
el mismo code otra vez:            False
ID token bueno:           válido
para otra app (aud):      rechazado: Audience doesn't match
de otra petición (nonce): nonce de otra petición
alg=none:                 rechazado: The specified alg value is not allowed
```

Lo que tienes que ver:

- **El *challenge* puede ser público; el *verifier*, no.** Del SHA-256 no se saca el *verifier*: quien vea la petición inicial o intercepte el *code* no puede canjearlo. Y el *code* se borra al usarse: el segundo canje falla.
- **Validar un ID token no es "decodificarlo".** `aud` (para quién es), `iss` (quién lo emite), `exp` y la firma los comprueba la librería **si se los pides**; el `nonce` lo comparas tú. Cambia `audience=aud` por `options={"verify_aud": False}` y el token de otra aplicación sale `válido`. (Si solo quitas `audience=aud`, PyJWT rechaza todos los tokens que traen `aud`, también el bueno, con `Invalid audience`: prefiere fallar a dejar pasar.)
- **`algorithms=["RS256"]` es una lista blanca.** Un token con `alg: none` (sin firma) se rechaza porque **tú** dices qué algoritmo aceptas, no el token. PyJWT tiene además una segunda barrera: aunque añadas `"none"` a la lista, sigue rechazándolo (`When alg = "none", key value must be None.`). Donde el ataque funciona es en el código que "solo decodifica": cambia `clave.public_key(), algorithms=["RS256"]` por `options={"verify_signature": False}` y el token sin firma sale `válido`, y el de otra aplicación también (sin verificar la firma, PyJWT tampoco comprueba `aud`, `iss` ni `exp`). La lista blanca es tu defensa en las librerías que no traen esa segunda barrera, y contra un HS256 firmado con la clave pública (§4).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| ***Authorization code*** | La contraseña solo se escribe en Gastos; lo que vuelve por el navegador no da acceso por sí solo | *Password grant*: la aplicación ve la contraseña (OAuth 2.1 lo elimina) |
| **PKCE** (`code_challenge` S256) | Un *code* interceptado (otra app en el mismo puerto, un *log*) no se puede canjear | *Authorization code interception*; con *public clients* (CLI, móvil), no hay nada más que lo impida |
| **`state`** | La respuesta que llega al cliente es la de **su** petición | *CSRF* en el *callback*: te cuelan el *code* del atacante y acabas en su cuenta |
| **`nonce`** | El ID token es de **esta** autenticación | *Replay* de un ID token robado o antiguo |
| **`iss`** en la respuesta (RFC 9207) | Saber qué servidor contesta cuando el cliente habla con varios | *Mix-up attack*: el *code* de un servidor acaba en otro |
| ***Redirect URI* exacta** | El *code* solo vuelve a donde se registró | *Redirect URI manipulation* (validación laxa de la *redirect URI*, RFC 9700 §4.1): el *code* (o el error) viaja a la web del atacante |
| ***Scopes*** + **consentimiento** | La aplicación pide lo que necesita y el usuario lo ve | Acceso total por defecto; nadie sabe qué ha permitido |
| ***Scope* ∩ rol** (`Actor.limitado_a`) | Una aplicación nunca hace más de lo que permite el rol del usuario… ni de lo que dice su *scope* | Un *scope* "escribir" que da poderes de administrador del hogar |
| ***Refresh token* con rotación** | Sesiones largas sin *access tokens* largos; un robo se detecta | Un *refresh* robado vale 30 días sin que nadie lo note |
| **Revocación** (RFC 7009) | Cerrar sesión de verdad, retirar el acceso a una app | El *token* sigue vivo hasta que caduca |
| **ID token RS256 + JWKS** | Cualquiera verifica la identidad con la clave **pública**, sin preguntar al servidor | Con HS256 compartirías un secreto con cada cliente |
| ***Discovery*** | El cliente aprende los *endpoints*, algoritmos y *scopes* de una URL | URLs copiadas a mano en cada cliente |

### Dónde lo verás en Gastos

- **`backend/oauth/`**, una app nueva con el árbol de todas (módulo 87): `domain/` (los *scopes* y su techo en el hogar, el *business object* `ClienteNuevo` con sus reglas), `application/` (`RegistrarClienteUseCase`), `infrastructure/` (django-oauth-toolkit enchufado en `server/`: validador, *scopes* por cliente, generadores de *tokens*; las páginas de *login* y consentimiento en `web/`; y la autenticación OAuth de la API en `api/authentication/`, `api/permissions/` y `api/views/acepta_oauth.py`). §10-§14.
- **`core/domain/vo/delegacion.py`** y **`Actor.limitado_a()`** (`core/domain/vo/actor.py`): la intersección *scope* ∩ rol; `hogares/infrastructure/api/base/actor_de.py` la aplica a todas las vistas de un hogar. §11 y §14.
- **`cli/gastos_cli.py`**: el cliente, escrito a mano con httpx y PyJWT. §16.
- **Tests de cada defensa** en `backend/oauth/tests/` y una contraprueba que las quita una a una (§17); el consentimiento, en `frontend/e2e/oauth.spec.ts` (§18).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "OAuth is for authentication, right?"</summary>

No. **OAuth 2.0 es un *framework* de *authorization* delegada**: un *access token* dice qué puede hacer quien lo lleva, no quién es el usuario (puede ni haber usuario: *client credentials*). Usar OAuth "para hacer *login*" sin más lleva a fallos clásicos: aceptar como prueba de identidad un *access token* emitido para **otra** aplicación. La *authentication* la añade **OpenID Connect**: un **ID token** (un JWT firmado, con `iss`, `sub`, `aud` = tu cliente, `nonce`) que el cliente valida. Por eso el *social login* moderno es OIDC.
</details>

<details>
<summary>2. Si el <i>code</i> viaja por el navegador, ¿por qué no viaja el <i>access token</i> directamente? (así era el <i>implicit grant</i>)</summary>

Porque todo lo que va en una URL de redirección puede filtrarse: historial, *logs* de un *proxy*, la cabecera `Referer`, una extensión del navegador, una app que registra el mismo esquema en el móvil. Un *code* filtrado no vale nada sin el `code_verifier` (PKCE) y caduca en un minuto; un *access token* filtrado da acceso directo. Además, con el *code*, el *token* lo pide el cliente en una petición directa y autenticada (o con PKCE), y el servidor puede emitir un *refresh token*. OAuth 2.1 elimina el *implicit grant* por esto.
</details>

<details>
<summary>3. Un token con el <i>scope</i> <code>gastos:escribir</code> llega a la API en nombre de Ana, que es LECTOR en ese hogar. ¿Puede apuntar un gasto?</summary>

No. El *scope* **limita** lo que la aplicación puede hacer en nombre de Ana; no le da a Ana permisos que no tiene. Lo que la aplicación puede hacer es la intersección: el menor de su techo (`gastos:escribir` → MIEMBRO) y el rol de Ana (LECTOR) = LECTOR. La API responde 403 (`sin_permiso`). Al revés también: si Ana es ADMIN y el *token* solo tiene `gastos:leer`, otro 403 `sin_permiso`, esta vez con la cabecera `WWW-Authenticate: Bearer realm="api", error="insufficient_scope", scope="gastos:escribir"`, que le dice al cliente qué *scope* pedir.
</details>

<details>
<summary>4. ¿Por qué la SPA de Gastos no usa OAuth para su propio login?</summary>

Porque es una aplicación ***first-party*** **en el mismo sitio** que la API (Vercel reenvía `/api` a Django): no hay ningún tercero al que delegar nada. Su *login* con contraseña emite un JWT de vida corta en memoria y un *refresh token* en una *cookie* `HttpOnly` (módulos 35 y 80). Para una aplicación así, con el *frontend* y la API en el mismo dominio, el RFC 10017 (§7.1) recuerda que no hace falta OAuth y describe la alternativa clásica: una sesión de servidor con *cookie*. El diseño de Gastos se parece al *Backend for Frontend* (BFF) en lo que más importa (JavaScript no puede leer el *refresh token*), pero no es un BFF: el *access token* sí está en el navegador (§5). OAuth aparece cuando entra **otra** aplicación: el CLI, la app móvil, el agente. Y OIDC, cuando Gastos usa la identidad **de otro** (Google, módulo 91).
</details>

> **Ahora sí, el detalle.** La teoría: *authentication*, *authorization* y los roles (§1), los flujos con sus parámetros reales (§2), las piezas de seguridad y el ID token (§3), ataques y defensas (§4), dónde guardar los *tokens* en un navegador (§5), el JWKS de la SPA para el servicio de estadísticas (§6), modelos de autorización (§7), *build vs buy*, SSO y lo que cuestan los proveedores sociales (§8), y lo que implementamos nosotros y por qué (§9). Luego el código: dependencias y ajustes (§10), el dominio (§11), la aplicación (§12), el *authorization server* (§13), la API como *resource server* (§14), import-linter y `docs/arquitectura.md` (§15), el CLI (§16), los tests y la contraprueba (§17), el E2E (§18) y el despliegue y la verificación (§19).

---

## 1. *Authentication*, *authorization* y delegación

**OAuth 2.0 es un *authorization framework* para acceso delegado** (RFC 6749): permite que una aplicación obtenga un acceso **limitado** a un servicio **en nombre de** un usuario (o en el suyo propio), sin conocer sus credenciales. No dice cómo se autentica el usuario (contraseña, *passkey*, Google…): eso lo decide el *authorization server*. Y no dice quién es el usuario: eso lo añade **OpenID Connect**, una capa de identidad encima (un ID token, el *endpoint* `/userinfo`, el *discovery*).

### 1.1 Los roles

| Rol (RFC 6749 §1.1) | Qué hace | En Gastos |
|---|---|---|
| ***Resource owner*** | Dueño de los datos; da (o no) su permiso | Ana |
| ***Client*** | La aplicación que quiere acceder | `gastos-cli`, la futura app móvil, el agente de la Parte 7, un servicio de monitorización |
| ***Authorization server*** (AS) | Autentica al *resource owner*, le pide consentimiento y emite *tokens* | `/api/oauth/` (django-oauth-toolkit) |
| ***Resource server*** (RS) | Acepta *access tokens* y sirve los datos | `/api/v1/` (DRF) |

En OIDC los nombres cambian: el AS es el ***OpenID Provider*** (OP) y el cliente, la ***Relying Party*** (RP). En el módulo 91, Gastos será RP de Google, GitHub y Apple.

### 1.2 *Confidential* y *public clients*

La diferencia que más decisiones condiciona (RFC 6749 §2.1):

- ***Confidential client***: puede guardar un secreto (`client_secret`) porque su código corre en un servidor que controlas. Un *backend* web, un servicio. Se autentica en el *token endpoint* (`client_secret_basic`, `client_secret_post`, o mejor, `private_key_jwt` o mTLS, *mutual TLS*).
- ***Public client***: no puede. Su código está en manos del usuario: una SPA (cualquiera lee el JavaScript), una app móvil (se descompila), un CLI (es un archivo de texto). Un "secreto" ahí no es secreto. Por eso PKCE es **obligatorio** para ellos y por eso los *refresh tokens* de un *public client* tienen que rotar o estar ligados al cliente (RFC 9700 §4.14.2).

En Gastos el tipo lo decide el **dominio** al registrar el cliente (§11): `NATIVA` (public), `WEB` y `SERVICIO` (confidential).

### 1.3 ¿Y la SPA de Gastos?

La SPA hace *login* con email y contraseña contra su propia API (módulos 35 y 80): *access token* JWT de 10 minutos en memoria y *refresh token* en una *cookie* `HttpOnly`, `SameSite=Strict`, que solo viaja a `/api/v1/auth/`. **Es correcto y se queda así**: la SPA es una aplicación *first-party* servida en el mismo sitio que la API (Vercel reenvía `/api`), así que no hay delegación posible: el "cliente" y el "servidor" son la misma aplicación. Pasarla a OAuth añadiría redirecciones sin ganar seguridad.

OAuth entra cuando aparece **otra** aplicación que actúa en nombre de un usuario (el CLI, la app móvil, el agente con su servidor MCP, *Model Context Protocol*) o un servicio que actúa en el suyo propio (*client credentials*). OIDC, cuando Gastos usa la identidad **de otro** proveedor (*social login*, módulo 91) o cuando otras aplicaciones quieren saber quién es el usuario de Gastos (*Sign in with Gastos*).

### 1.4 OAuth 2.0 y OAuth 2.1

OAuth 2.1 (`draft-ietf-oauth-v2-1`, todavía *Internet-Draft* en noviembre de 2026) no inventa nada: **consolida** el RFC 6749 con lo aprendido en diez años (RFC 6750, PKCE, *native apps*, la *security BCP*). Lo que cambia respecto al 2.0 original:

| OAuth 2.0 (2012) | OAuth 2.1 |
|---|---|
| PKCE opcional (pensado para móviles) | **Obligatorio** en todo *authorization code*, también para *confidential clients* |
| *Implicit grant* (`response_type=token`) | **Eliminado** |
| *Resource Owner Password Credentials* | **Eliminado** |
| *Redirect URI* comparada con flexibilidad (prefijos, comodines) | **Comparación exacta** (salvo el puerto de *loopback*, RFC 8252) |
| *Bearer token* en la *query string* permitido | **Prohibido** (`?access_token=` acaba en *logs*) |
| *Refresh tokens* de *public clients* sin más | **Rotados** o ligados al cliente (*sender-constrained*) |

Todo eso, en Gastos, está activado (§13), con los *gates* `COMPLIANT_BCP_RFC9700_*` de django-oauth-toolkit 3.4, que en su versión 4.0 serán el valor por defecto.

## 2. Los flujos (*grants*)

### 2.1 *Authorization code* + PKCE, paso a paso

El único flujo para que un usuario dé acceso a una aplicación. Así lo hace `gastos-cli` contra Gastos (§16); las URLs y respuestas son las de una ejecución real contra el servidor de desarrollo (uvicorn):

![El authorization code con PKCE y OIDC mensaje a mensaje: el cliente genera state, nonce y verifier; el navegador pide /authorize; login y consentimiento; vuelta con code, state e iss; el cliente comprueba state e iss, canjea el code con el verifier, valida el ID token y llama a la API](img/90-pkce.svg)

**1. El cliente prepara tres valores aleatorios**: `state` (contra CSRF), `nonce` (para el ID token) y el `code_verifier` de PKCE, del que calcula `code_challenge = BASE64URL(SHA256(code_verifier))`. Abre un servidor en `127.0.0.1` en un puerto libre (RFC 8252 §7.3) y abre el navegador del sistema en el ***authorization endpoint***:

```text
GET http://localhost:8000/api/oauth/authorize/?response_type=code&client_id=gastos-cli&redirect_uri=http%3A%2F%2F127.0.0.1%3A53682%2Fcallback&scope=openid+email+gastos%3Aleer&state=s-1&nonce=n-1&code_challenge=cakYhA2BanjNZ0QXuLBTLHi4AL_5AgRK8GLa_19x53o&code_challenge_method=S256
```

| Parámetro | Para qué |
|---|---|
| `response_type=code` | Quiero un *authorization code* (el único que existe en OAuth 2.1) |
| `client_id` | Quién pide; el AS busca su registro: tipo, *redirect URIs* y *scopes* permitidos |
| `redirect_uri` | Adónde volver; tiene que coincidir **exactamente** con una registrada |
| `scope` | Lo que se pide: `openid` (es OIDC: quiero un ID token), `email`, `gastos:leer` |
| `state` | Valor opaco que vuelve tal cual: el cliente comprueba que la respuesta es de su petición |
| `nonce` | Valor que el AS mete en el ID token: ese ID token es de esta autenticación |
| `code_challenge`, `code_challenge_method=S256` | PKCE: el hash del secreto que el cliente enseñará al canjear |

En esta traza, `state` y `nonce` se han fijado a `s-1` y `n-1` para poder seguirlos de un mensaje a otro. Su protección depende de que nadie los pueda adivinar: el CLI genera cada uno con `secrets.token_urlsafe(32)` (§16).

**2. Login y consentimiento, en páginas del AS.** Sin sesión, Django manda al *login* del AS (`302 /api/oauth/login/?next=/api/oauth/authorize/%3Fresponse_type…`); tras entrar, la pantalla "«Gastos CLI» quiere acceder a tu cuenta" con lo que pide, en palabras de Ana. La contraseña se escribe en Gastos, nunca en el cliente.

**3. La vuelta** (`302`, la sigue el navegador hasta el servidor de *loopback* del cliente):

```text
http://127.0.0.1:53682/callback?code=rY2XKYeUqvShVgJiI3btgvyupJ4ysE&state=s-1&iss=http%3A%2F%2Flocalhost%3A8000%2Fapi%2Foauth
```

El cliente comprueba `state` (es su petición) e `iss` (le contesta el servidor al que preguntó, RFC 9207). Si Ana pulsa "Cancelar", vuelve `error=access_denied` con el mismo `state` e `iss`.

**4. El canje**, en una petición directa al ***token endpoint*** (*back channel*), con el `code_verifier`:

```text
POST /api/oauth/token/   grant_type=authorization_code&code=rY2X…&redirect_uri=http://127.0.0.1:53682/callback&client_id=gastos-cli&code_verifier=…
```

```json
{
  "access_token": "gst_at_nj18hIWCipor8mKFO7so23a3ho-aTnTeKqPUEhn-zvc",
  "expires_in": 600,
  "token_type": "Bearer",
  "scope": "openid email gastos:leer",
  "refresh_token": "gst_rt_Dj9G5PZILnzweF7_KLDqupUJZf76VmdBz5cwfdWSZlY",
  "id_token": "eyJ0eXAiOiAiSldUIiwgImFsZyI6ICJSUzI1NiIsICJraWQiOiAid0RQSUdOTjUwZG1fT2N1RjRlYnRTTGhuc0dsM0Z3ZGVOc0lmZHoxUzBxVSJ9.eyJhdWQiOiAiZ2FzdG9zLWNsaSIs…"
}
```

(El ID token, recortado.) El AS comprueba que `SHA256(code_verifier)` es el `code_challenge` que guardó con el *code*, que el *code* es de **este** cliente, que no ha caducado (60 s) ni se ha usado, y que la `redirect_uri` es la misma de la petición. `scope` dice lo que se ha concedido de verdad (puede ser menos de lo pedido).

**5. El cliente valida el ID token** (§3.8) y guarda el *refresh token*. **6. Llama a la API** con `Authorization: Bearer gst_at_…`.

> 🔎 **Comprobado**: sin sesión en el AS, una petición a `/authorize` con una `redirect_uri` no registrada **también** lleva al *login* (`LoginRequiredMixin` va antes de validar). Tras entrar, el AS responde con una **página de error suya** (400), nunca con una redirección: si la URI no es de fiar, no se le manda nada, ni siquiera el error.

### 2.2 *Client credentials*: un servicio en su propio nombre

Sin usuario ni navegador: un *confidential client* se autentica con su secreto y recibe un *access token* para sí mismo. Es el flujo de máquina a máquina (un *job*, un servicio de monitorización). En Gastos, un monitor de colas con el *scope* `operaciones:leer` (ejecución real):

```bash
uv run python manage.py crear_cliente_oauth "Monitor de colas" --tipo servicio --scopes operaciones:leer
curl -u "$CLIENT_ID:$CLIENT_SECRET" -d grant_type=client_credentials -d scope=operaciones:leer \
     http://localhost:8000/api/oauth/token/
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/backoffice/estado/
```

```text
client_id: 2GtiVO04N2uJTq7uHwIBZrglbBBCs6Bfx1Gg345n
client_secret: 06owCtg6mOMY8gFfmRA76EJvL2wYfPHVWWJhbrpJMkxwsUGMgaH1MyoGBXJGzbeiwjfEFNlyQ03hJ9CYLBoGDjqC7ok5woMO8QPJmsBbpJqhkgEVBs5hH3NcOmdbAQa1
Guárdalo ahora: solo se guarda su hash y no se puede volver a ver.
{"access_token": "gst_at_TqjV6rFPGAFFvUmiLEfH8IOOgeuBUDuf2OEA0cfb3mA", "expires_in": 600, "token_type": "Bearer", "scope": "operaciones:leer"}
{"tickets_24h":[],"tickets_atascados":0,"importaciones_en_curso":0,"importaciones_con_error_7d":0,"hogares":1,"usuarios_activos":1}
```

Sin *refresh token* (no hace falta: el servicio pide otro cuando quiere) y sin ID token (no hay usuario). Ese *token* recibe un 403 en `/api/v1/hogares/`: no actúa en nombre de nadie.

### 2.3 *Refresh token*: rotación y detección de reutilización

El *access token* dura 10 minutos; para no pedir el *login* cada 10 minutos, el cliente guarda un ***refresh token*** y, cuando lo necesita, lo cambia por un *access token* nuevo (`grant_type=refresh_token`). Con ***rotation***, cada uso devuelve **también un *refresh token* nuevo** y el viejo deja de valer. Con ***reuse detection***, si un *refresh token* ya usado vuelve a aparecer, el servidor revoca **toda la familia** (todos los descendientes de aquel *login*):

![Rotación del refresh token: gastos-cli usa RT1 y recibe RT2, usa RT2 y recibe RT3; un ladrón que copió RT1 lo reutiliza, recibe invalid_grant y el servidor revoca toda la familia, también RT3](img/90-refresh.svg)

Ejecución real (`RT1` → `RT2`; `RT1` otra vez; y luego el bueno):

```text
refresh con RT1 → 200 RT2 = gst_rt_BP7mM…
RT1 otra vez → 400 {'error': 'invalid_grant'}
RT2 (el bueno) → 400 {'error': 'invalid_grant'}
```

El servidor no puede saber cuál de los dos es el ladrón; sabe que un *refresh token* se ha usado dos veces, y eso solo pasa si alguien lo ha copiado. Corta la sesión y el usuario vuelve a entrar. Es lo mismo que hace simplejwt con la SPA (módulo 35: `ROTATE_REFRESH_TOKENS` + *blacklist*), con una diferencia: aquí la familia entera cae.

> 🔎 **Comprobado** con django-oauth-toolkit 3.4.1: `REFRESH_TOKEN_EXPIRE_SECONDS` es por inactividad (30 días desde el último uso; cada uso lo renueva), y el *grace period* para reintentos tiene que ser 0 si los *tokens* se guardan con *hash* (`check --deploy` da `oauth2_provider.E001` si no).

### 2.4 *Device authorization grant* (RFC 8628)

Para lo que no tiene navegador o teclado cómodo: una tele, una consola, un CLI en un servidor por SSH. El dispositivo pide un `device_code` y un `user_code` corto; la persona abre una URL en su móvil, entra, escribe el código y da permiso; mientras tanto, el dispositivo pregunta al *token endpoint* cada `interval` segundos (`authorization_pending`, `slow_down` si pregunta demasiado deprisa, `access_denied`, `expired_token`). Es lo que hace `gh auth login` o la app de una plataforma de vídeo en la tele.

![Device authorization grant: el CLI pide un código, lo enseña, pregunta al token endpoint mientras la persona entra desde el móvil y escribe el código; luego recibe los tokens](img/90-dispositivo.svg)

Su punto débil es el *phishing*: un atacante inicia el flujo y convence a la víctima de que escriba **su** código ("para verificar tu cuenta, introduce ABCD-EFGH en …/device"); la víctima autoriza el dispositivo del atacante. Las defensas son de interfaz (decir qué aplicación se conecta y advertir que nunca se escriba un código que te haya dado otro) y de política (*scopes* mínimos, códigos que caducan pronto, límite de intentos). Lo implementa el ejercicio 3.

### 2.5 Los que desaparecen: *implicit* y *password*

- ***Implicit grant*** (`response_type=token`): el *access token* volvía directamente en el fragmento de la URL. Se diseñó hacia 2010, cuando CORS aún no estaba extendido en los navegadores (sin él, una SPA no podía llamar al *token endpoint* de otro dominio). Hoy todos lo admiten y el *token* en la URL se filtra (historial, `Referer`, extensiones), no se puede ligar al cliente y no admite *refresh tokens*. RFC 9700 §2.1.2: no se usa.
- ***Resource Owner Password Credentials*** (`grant_type=password`): la aplicación recoge usuario y contraseña y los manda al AS. Es exactamente el problema que OAuth vino a resolver: la aplicación ve la contraseña, se acostumbra al usuario a escribirla en cualquier sitio y no admite MFA, *passkeys* ni *social login*. RFC 9700 §2.4: no se usa.

En Gastos no hay clientes de esos tipos (el dominio no los deja registrar) y, aunque alguien los creara con el ORM, el servidor los rechaza (`COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT` y `_PASSWORD_GRANT`, con su test).

## 3. Las piezas de seguridad, una a una

### 3.1 `state`, PKCE y `nonce`: tres valores, tres ataques

| Valor | Quién lo genera y comprueba | Protege contra | Va en |
|---|---|---|---|
| `state` | El cliente; lo compara a la vuelta | CSRF en el *callback*: que te cuelen la respuesta de **otra** petición (la del atacante) | La URL de ida y la de vuelta |
| `code_verifier` / `code_challenge` | El cliente lo genera; el AS lo comprueba al canjear | *Authorization code interception* e *injection*: un *code* robado no se puede canjear sin el *verifier* | `challenge` en la ida; `verifier` en el canje |
| `nonce` | El cliente lo genera; el AS lo copia en el ID token; el cliente lo compara | *Replay* de un ID token: que te den uno válido pero de otra autenticación | La ida y dentro del ID token |

El RFC 9700 (§2.1) admite que un cliente que sabe que el AS aplica PKCE se apoye en él para la protección CSRF, y que en OIDC lo haga el `nonce`. `gastos-cli` usa los tres: cuestan una línea cada uno y cada uno cubre un caso que los otros no (el `state` también detecta una respuesta que no es de esta ejecución del CLI antes de gastar una petición al *token endpoint*).

### 3.2 La *redirect URI*, exacta

El AS solo devuelve el *code* a una URI registrada **comparada carácter a carácter** (RFC 9700 §2.1): sin prefijos, sin comodines, sin parámetros que no estuvieran en el registro. Con comodines (`https://*.vercel.app/*`), cualquiera que despliegue en Vercel recibe *codes* ajenos; con parámetros añadidos, un *open redirect* en el cliente acaba llevándose el *code*. django-oauth-toolkit 3.4.1 compara exacto (incluida la *query string*), con una sola excepción, la del RFC 8252 §7.3: en `http://127.0.0.1` y `http://[::1]` el **puerto** puede cambiar en cada petición, porque una *native app* abre el primero que el sistema le dé libre. `localhost` no (RFC 8252 §8.3: puede resolver a otra máquina o a un proxy), y el dominio de Gastos tampoco lo admite al registrar.

### 3.3 *Scopes* y consentimiento

Un *scope* es un **permiso de la aplicación**, no del usuario: limita lo que el cliente puede hacer en su nombre. En Gastos, `gastos:leer` y `gastos:escribir` para la API, `openid`, `profile` y `email` para la identidad, y `operaciones:leer` solo para servicios. Buenas prácticas:

- **Pocos y con sentido para el usuario**: la pantalla de consentimiento los traduce a frases ("Apuntar movimientos en tus hogares"). Un *scope* por *endpoint* es ilegible.
- **Por cliente**: cada aplicación registra los que puede pedir. django-oauth-toolkit, por defecto, deja pedir cualquier *scope* configurado a cualquier cliente; Gastos lo limita (`ScopesPorCliente`, §13).
- **Sin valor por defecto**: si un cliente no pide nada, `invalid_scope` (RFC 6749 §3.3 lo permite). Un *token* "para todo por defecto" es lo contrario del mínimo privilegio.
- **Un *scope* no da permisos**: el rol del usuario en el hogar sigue decidiendo. Lo que la aplicación hace es la **intersección** (§7 y §14).
- **El consentimiento lo decide el servidor**: si se pregunta otra vez o se recuerda lo ya concedido es una política del AS, no un parámetro que el cliente (o quien le mande el enlace a la víctima) pueda poner en la URL. En Gastos se pregunta siempre (§13.4).

### 3.4 *Access token*: opaco o JWT

| | Opaco (Gastos: `gst_at_…`) | JWT (RFC 9068) |
|---|---|---|
| Qué es | Un valor aleatorio; el AS guarda a qué corresponde | Un JSON firmado con sus *claims* (`sub`, `scope`, `aud`, `exp`…) |
| Cómo lo valida el RS | Mirando en la base de datos del AS o preguntándole (***introspection***, RFC 7662) | **Localmente**: firma con la clave pública del JWKS y *claims*; sin preguntar a nadie |
| Revocación | **Inmediata** | Hasta que caduca (por eso, corto), o con introspección / listas de revocación |
| Cuándo | El RS y el AS comparten base de datos (Gastos), o pocos RS | Muchos RS independientes, alto volumen, microservicios |

En Gastos el AS y el RS son el mismo Django, así que un *token* opaco es más sencillo y revoca al instante. El prefijo `gst_at_` no es decorativo: los escáneres de secretos (GitHub *secret scanning*, gitleaks) reconocen un *token* filtrado en un repositorio o un *log* por su forma, y la API sabe qué autenticación le toca sin intentar decodificarlo (§14). En la base de datos solo se guarda su SHA-256 (`COMPLIANT_BCP_RFC9700_TOKEN_STORAGE`): un volcado de la tabla no da *tokens* utilizables.

### 3.5 Revocación (RFC 7009)

`POST /api/oauth/revoke_token/` con `token` (y opcionalmente `token_type_hint`): el cliente **renuncia** a un *token* (al cerrar sesión, al desinstalarse). Revocar un *refresh token* revoca su *access token*; revocar un *access token*, también su *refresh* (django-oauth-toolkit 3.4.1, RFC 7009 §2.1). El *endpoint* responde **siempre 200**, exista o no el *token*, para no revelar nada; y un cliente solo puede revocar **sus** *tokens* (con su test). Desde la cuenta del usuario, "Aplicaciones conectadas" (ejercicio 1) revoca todos los de una aplicación.

### 3.6 *Discovery*

Un cliente OIDC solo necesita una URL, el ***issuer***; añadiéndole `/.well-known/openid-configuration` obtiene todo lo demás (OIDC Discovery 1.0; RFC 8414 para OAuth). El de Gastos, real:

```json
{
    "issuer": "http://localhost:8000/api/oauth",
    "authorization_endpoint": "http://localhost:8000/api/oauth/authorize/",
    "token_endpoint": "http://localhost:8000/api/oauth/token/",
    "userinfo_endpoint": "http://localhost:8000/api/oauth/userinfo/",
    "jwks_uri": "http://localhost:8000/api/oauth/.well-known/jwks.json",
    "scopes_supported": [
        "openid",
        "profile",
        "email",
        "gastos:leer",
        "gastos:escribir",
        "operaciones:leer"
    ],
    "response_types_supported": [
        "code"
    ],
    "subject_types_supported": [
        "public"
    ],
    "id_token_signing_alg_values_supported": [
        "RS256"
    ],
    "token_endpoint_auth_methods_supported": [
        "client_secret_basic",
        "client_secret_post",
        "none"
    ],
    "code_challenge_methods_supported": [
        "S256"
    ],
    "claims_supported": [
        "given_name",
        "email_verified",
        "family_name",
        "zoneinfo",
        "sub",
        "locale",
        "email",
        "name"
    ],
    "prompt_values_supported": [
        "none",
        "login"
    ],
    "client_id_metadata_document_supported": false,
    "authorization_response_iss_parameter_supported": true,
    "revocation_endpoint": "http://localhost:8000/api/oauth/revoke_token/",
    "device_authorization_endpoint": "http://localhost:8000/api/oauth/device-authorization/"
}
```

(La última línea la añade el ejercicio 3.) Lo que dice: solo `code` (ni *implicit* ni *hybrid*), solo PKCE `S256`, solo RS256, el `iss` en la respuesta (RFC 9207). El cliente **comprueba que `issuer` es exactamente el que pidió**: si no, alguien le está dando los *endpoints* de otro servidor.

### 3.7 JWKS y la rotación de claves

El ID token va firmado con la clave **privada** del AS; la **pública** se publica en el JWKS (*JSON Web Key Set*), con un `kid` (*key ID*) que el ID token lleva en su cabecera:

```json
{
    "keys": [
        {
            "alg": "RS256",
            "use": "sig",
            "kid": "wDPIGNN50dm_OcuF4ebtSLhnsGl3FwdeNsIfdz1S0qU",
            "e": "AQAB",
            "kty": "RSA",
            "n": "oDel1ACbSPIbqMb9JmaQZqtD_f5jsMZu0sxvSIGuJHRikd9TQqFUvo1qBCXN3VFitCVipLpHRSbDVt_M5VwnRSgo0BCV63V-1qg56e0kq8YS-56I7LoxgbcOiHQLScHAEiCgvm9YEK8Q8348Q1VFJPo2SFs6AF8tN76KIKRBtozLFaY811M08MjfUdP_ikcT0FCss1BZOtuaRz-x_bV9Chq0IEQKBYmGE8wkQtFJVyhOfsXbYBebKOWVFAlTE44gTusjLncxxd5NtDn3ObRZXDmK3Y1oXXIdrBNKN6hupV1vF9nF2WPbitbpAJw5SK0zVhEuhelxwqmPCjxQa9le4Q"
        }
    ]
}
```

Solo `n` y `e` (la parte pública); nunca `d`, `p`, `q` (un test lo comprueba). El `kid` es el *thumbprint* de la clave (RFC 7638). Los clientes guardan el JWKS en caché (`Cache-Control: public, max-age=3600`), y por eso **rotar la clave** tiene orden: primero se **publica** la nueva sin firmar con ella (los clientes la conocen antes de verla), luego se firma con la nueva dejando la vieja publicada (los ID tokens en vuelo se siguen verificando) y por último se retira la vieja. Un cliente que ve un `kid` desconocido vuelve a pedir el JWKS **una** vez. Es el ejercicio 2.

### 3.8 El ID token

Un JWT firmado por el AS **para el cliente** (nunca se envía a una API como si fuera un *access token*). El de la ejecución de §2.1, decodificado:

```json
{
  "typ": "JWT",
  "alg": "RS256",
  "kid": "wDPIGNN50dm_OcuF4ebtSLhnsGl3FwdeNsIfdz1S0qU"
}
{
  "aud": "gastos-cli",
  "iat": 1792710769,
  "nonce": "n-1",
  "at_hash": "ptUMETf_QujePUGcFGBMCQ",
  "sub": "1",
  "email": "demo@example.com",
  "email_verified": true,
  "iss": "http://localhost:8000/api/oauth",
  "exp": 1792711369,
  "auth_time": 1792710769,
  "jti": "33716ce3-3b4b-4574-a1be-7a45626d234c"
}
```

| *Claim* | Significado | Qué hace el cliente |
|---|---|---|
| `iss` | Quién lo emite | Igual al *issuer* del *discovery* |
| `sub` | El identificador del usuario **en ese emisor** (estable, nunca reasignado) | Es la clave del usuario: `(iss, sub)`, **nunca el email** (módulo 91) |
| `aud` | Para quién es (el `client_id`) | Tiene que contener su `client_id`; si hay varios, `azp` dice quién lo pidió |
| `exp`, `iat` | Caducidad y emisión (segundos Unix) | `exp` en el futuro (con un margen de reloj); `iat` razonable |
| `nonce` | El de la petición | Igual al que generó |
| `auth_time` | Cuándo se autenticó el usuario | Si pidió `max_age` (§3.10), que no sea más antiguo (el AS ya tiene que haber vuelto a pedir la contraseña: §13.4) |
| `amr`, `acr` | Cómo se autenticó (`pwd`, `otp`, `hwk`…) y con qué nivel | Para exigir MFA (módulo 92) |
| `at_hash` | Mitad izquierda del SHA-256 del *access token* | Liga el *access token* a este ID token. Con *code*, opcional (los dos llegan juntos del *token endpoint*, por TLS: OIDC Core §3.1.3.8); si viene, el CLI lo comprueba |
| `jti` | Identificador único del *token* | Detectar repeticiones, si guarda los vistos |
| `email`, `email_verified`, `name`… | Datos del usuario, según los *scopes* | Solo un email **verificado** sirve para vincular cuentas (módulo 91) |

**Cómo se valida** (OIDC Core §3.1.3.7), en este orden: 1) la cabecera: `alg` en tu lista blanca (RS256; nunca `none` ni HS256 con la clave pública, §4); 2) la clave del JWKS con ese `kid`; 3) la firma; 4) `iss`; 5) `aud` (y `azp`); 6) `exp` e `iat`; 7) `nonce`. Es lo que hace `validar_id_token()` del CLI (§16), con un test negativo de cada paso.

> El `sub` de Gastos es el `id` del usuario (`"1"`). Es lo habitual (*public subject identifiers*), pero revela el orden de alta y es el mismo para todos los clientes; los proveedores grandes usan identificadores *pairwise* (distintos por cliente) para que dos aplicaciones no puedan cruzar sus usuarios.

### 3.9 `/userinfo`

Los mismos *claims* de identidad, pedidos con el *access token* (`GET /api/oauth/userinfo/`), para cuando el cliente necesita refrescarlos. Exige el *scope* `openid`. El CLI lo usa en `gastos-cli quien`.

### 3.10 Volver a autenticar: `prompt` y `max_age`

Un cliente puede pedir en `/authorize` algo sobre **cómo** se autentica la persona, además de qué *scopes* quiere. Tres parámetros de OIDC:

| Parámetro | Lo que pide el cliente | Lo que hace el AS | Para qué |
|---|---|---|---|
| `prompt=login` | Que la persona vuelva a autenticarse aunque ya tenga sesión | Vuelve a pedir la contraseña (OIDC Core §3.1.2.3: DEBE) | Antes de una acción sensible: un ***step-up*** (subir el nivel de autenticación justo cuando hace falta) |
| `max_age=N` | Que la autenticación no tenga más de N segundos | Si es más antigua, vuelve a autenticar (OIDC Core §3.1.2.1: DEBE); el ID token lo refleja en `auth_time` | Lo mismo, con margen (`max_age=0` equivale a `prompt=login`) |
| `prompt=none` | Ninguna pantalla | El *code* si no hace falta ninguna; si no, un error en la *redirect URI*: `login_required` (no hay sesión) o `consent_required` (habría que preguntar; en Gastos, que pregunta siempre, es lo que recibe una sesión válida) | Comprobar en silencio si la persona sigue dentro |

`approval_prompt` no es de OIDC: es un parámetro propio de django-oauth-toolkit que decide si se enseña el consentimiento, y en Gastos la URL no puede decidirlo (§13.4).

## 4. Ataques y defensas

| Ataque | Cómo funciona | Defensa (y dónde está en Gastos) |
|---|---|---|
| **CSRF en el *callback*** | El atacante hace que tu navegador visite `…/callback?code=<code del atacante>`: tu cliente canjea un *code* del atacante y acabas usando **su** cuenta (y guardando ahí tus datos) | `state` (y PKCE / `nonce`): el CLI compara `state` (`comprobar_vuelta`, test `test_una_vuelta_con_otro_state_se_rechaza`) |
| ***Authorization code interception*** | Otra app escucha en el mismo puerto o registra el mismo esquema, o el *code* acaba en un *log* | PKCE obligatorio (S256); el *code* caduca en 60 s y se usa una vez |
| ***Code injection*** | Un *code* robado se mete en la sesión del atacante para que el cliente lo canjee | PKCE (el *verifier* es de la sesión que empezó); la `redirect_uri` del canje es la de la petición |
| ***Redirect URI manipulation*** (validación laxa de la *redirect URI*, RFC 9700 §4.1) | `redirect_uri` con comodines o prefijos lleva el *code* a otra web | Comparación exacta; en error de cliente o URI, página del AS, nunca redirección (`test_una_redirect_uri_no_registrada_no_recibe_nada`) |
| ***Open redirect*** (RFC 9700 §4.11) | Una URL del cliente (o del AS) redirige a donde diga un parámetro; encadenada con una *redirect URI* válida, se lleva el *code* | Sin redirecciones abiertas en el cliente; el AS no redirige a una URI no registrada, ni siquiera para dar un error (`error_oidc`, §13.4) |
| ***Mix-up*** | Un cliente que habla con varios AS manda el *code* de uno al *token endpoint* de otro (malicioso) | `iss` en la respuesta (RFC 9207), comprobado por el cliente; `issuer` del *discovery* exacto |
| ***Token leakage*** | *Tokens* en URLs (historial, `Referer`, *logs*), en `localStorage` (cualquier XSS los lee) | Ni *implicit* ni `?access_token=` (`COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT`, `test_el_token_en_la_url_no_vale`); *hash* en la BD; prefijo para *secret scanning*; nada en `localStorage` (§5) |
| ***Refresh token theft*** | Alguien copia un *refresh token* | Rotación + detección de reutilización (revoca la familia); revocación al cerrar sesión |
| **`alg=none` y confusión de algoritmos** | Un JWT con `alg: none`, o con `HS256` firmado usando la **clave pública** como secreto HMAC: un validador que elige el algoritmo por la cabecera lo acepta | Lista blanca de algoritmos en el cliente (`algorithms=["RS256"]`), clave del JWKS por `kid` (tests `test_alg_none_se_rechaza` y `test_hs256_firmado_con_la_clave_publica_se_rechaza`) |
| ***Clickjacking*** del consentimiento | La pantalla de "Permitir" dentro de un `iframe` invisible y un clic engañado | `X-Frame-Options: DENY` (test) |
| **CSRF en el consentimiento** | Una web envía "Permitir" con la sesión del usuario en el AS | Token CSRF de Django en el formulario (test con `enforce_csrf_checks`) |
| ***Consent phishing*** / *device code phishing* | Una aplicación maliciosa con un nombre convincente; un `user_code` del atacante | Clientes registrados solo por el operador (sin registro abierto), nombre visible, *scopes* mínimos, aviso en la pantalla del código (ejercicio 3) |
| **Fuerza bruta** del *login* del AS o del `user_code` | Probar contraseñas o códigos | El mismo límite que el *login* de la API (5/min por IP, con su test) |

Tres extensiones que conviene conocer aunque Gastos no las necesite hoy:

- **DPoP** (RFC 9449, *Demonstrating Proof of Possession*): el cliente firma cada petición con una clave suya y el *token* queda **ligado** a esa clave (*sender-constrained*). Un *access token* robado no sirve sin la clave privada. Es la alternativa a la rotación para *public clients*. Los perfiles de banca (FAPI 2.0) exigen *tokens sender-constrained*, con DPoP o con la otra forma, mTLS (RFC 8705).
- **PAR** (RFC 9126, *Pushed Authorization Requests*): el cliente manda los parámetros de `/authorize` por el *back channel* y recibe un `request_uri`; la URL del navegador solo lleva ese identificador. Los parámetros no se pueden manipular ni filtrar.
- **El RFC 9700** (*OAuth 2.0 Security Best Current Practice*, enero de 2025, BCP 240) es la referencia actual: todo lo de esta tabla, con su porqué. En una entrevista, "seguimos la *security BCP*, RFC 9700" es la respuesta corta.

## 5. Dónde guardar los *tokens* en una aplicación de navegador

El **RFC 10017** (*OAuth 2.0 for Browser-Based Applications*, agosto de 2026, *Best Current Practice*) ordena tres arquitecturas de más a menos segura:

![Tres arquitecturas para una SPA: Backend for Frontend (el backend guarda los tokens y el navegador solo tiene una cookie HttpOnly), token-mediating backend (el backend da el access token al navegador) y cliente en el navegador (public client con PKCE). El login de Gastos guarda el refresh token como la primera y el access token como la segunda](img/90-navegador.svg)

| | ***Backend for Frontend* (BFF)** | ***Token-mediating backend*** | **Cliente en el navegador** |
|---|---|---|---|
| Quién es el *client* OAuth | El *backend* (*confidential*) | El *backend* (*confidential*) | La SPA (*public*, PKCE) |
| Dónde están los *tokens* | En el servidor; el navegador solo tiene una *cookie* de sesión `HttpOnly` | El *refresh* en el servidor; el *access* en el navegador | En el navegador (en memoria; nunca `localStorage`) |
| Si hay un XSS | Puede hacer peticiones mientras la página está abierta, pero no se lleva ningún *token* | Se lleva el *access token* (vida corta) | Se lleva *tokens* o pide los suyos con un flujo nuevo en un `iframe` |
| Coste | Todas las llamadas pasan por el *backend*; CSRF que defender | Un *backend* para el flujo | Ninguno; el más expuesto |

La SPA de Gastos no hace OAuth consigo misma (§1.3), pero su diseño sigue la idea del BFF donde más importa: el ***refresh token*** (lo que da sesiones largas) vive en una *cookie* `HttpOnly`, `Secure`, `SameSite=Strict`, con `path=/api/v1/auth/`, que JavaScript no puede leer; el *access token* vive en memoria y dura 10 minutos. No es un BFF, sino un diseño intermedio: el *refresh token* está como en un BFF, y el *access token*, como en un *token-mediating backend* (la columna del medio de la tabla). En un BFF ningún *token* llega al navegador; aquí el *access token* sí está en memoria de JavaScript, así que un XSS no solo puede usar la sesión mientras la página está abierta, también puede **llevarse** ese *access token* y usarlo fuera durante sus 10 minutos (contra la API y contra el servicio de estadísticas). Lo que no se puede llevar es el *refresh token*. Cuando Gastos sea **cliente** de Google (módulo 91), seguirá el patrón BFF literalmente: Django hace el flujo y los *tokens* de Google no llegan nunca al navegador.

## 6. El JWKS de la SPA: el servicio de estadísticas descubre la clave

Desde el módulo 85, el servicio de estadísticas comprueba el JWT de la SPA con la clave **pública** de Django (RS256), que recibe en `JWT_PUBLIC_KEY`. Con un solo emisor y una rotación planificada basta; pero rotar la clave obliga a cambiar esa variable en cada servicio a la vez que en Django, y cuantos más servicios verifican, más fácil es que uno se quede con la vieja. Es lo mismo que resuelve el JWKS de este módulo para los ID tokens: el emisor **publica** sus claves públicas, cada una con su `kid`, y quien verifica las descarga y elige por el `kid` de la cabecera.

| | Clave pública en una variable (85) | JWKS (desde aquí) |
|---|---|---|
| Quién firma | Solo Django (privada) | Solo Django (privada) |
| Cómo llega la pública | Configuración de cada servicio | `GET /api/v1/auth/jwks/`, con caché |
| Rotar la clave | Cambiarla en Django y en cada servicio, en el mismo despliegue | Solo en Django: el `kid` cambia, y el servicio vuelve a pedir el JWKS |
| Cuándo basta | Un servicio tuyo, una clave que casi no cambia | Varios consumidores, rotaciones, un proveedor de identidad |

Ojo con lo que gana la fila de rotar: simplejwt firma y verifica con **una sola** clave, así que el JWKS de la SPA publica una (`{"keys": [jwk_de(SIMPLE_JWT["VERIFYING_KEY"])]}`). Rotar `JWT_PRIVATE_KEY` invalida todos los JWT en vuelo y obliga a todo el mundo a volver a entrar (el *runbook* lo dice). Lo que se gana es no tocar el servicio de estadísticas; publicar la nueva antes de usarla, como en el ejercicio 2 con los ID tokens, no se puede sin cambiar de librería. Para un *access token* de 10 minutos, se acepta.

Son dos JWKS distintos a propósito: el de los ID tokens (`/api/oauth/.well-known/jwks.json`, la clave `OIDC_RSA_PRIVATE_KEY`, para aplicaciones de otros) y el de la SPA (`/api/v1/auth/jwks/`, la clave `JWT_PRIVATE_KEY`, para los servicios de Gastos). Cada clave firma una sola cosa: si una se filtra, la otra no cae con ella.

```python
# usuarios/infrastructure/api/v1/views/jwks_view.py — las claves públicas de los JWT de la SPA (módulo 90)
from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from core.infrastructure.security.claves_jwt import jwk_de
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


@extend_schema(exclude=True)  # para otros servicios, no para la SPA: fuera del esquema OpenAPI (y de sus tipos)
class JwksView(VistaPublicaAuth):
    """GET /api/v1/auth/jwks/: la clave pública con la que se comprueban los JWT que firma Django, con su `kid`.

    Al rotar la clave (runbook), el `kid` cambia: quien verifica ve uno que no conoce y vuelve a pedir este JWKS."""

    def get(self, request, **kwargs):
        respuesta = Response({"keys": [jwk_de(settings.SIMPLE_JWT["VERIFYING_KEY"])]})
        respuesta["Cache-Control"] = "public, max-age=300"  # lo mismo que la guarda el servicio de estadísticas
        return respuesta
```

En el servicio, `PyJWKClient` de PyJWT ya trae la caché y la recarga cuando llega un `kid` que no conoce, con un límite (`cooldown_duration`, 30 s por defecto en PyJWT 2.15) para que cada token con un `kid` inventado no sea una petición a Django. Pero ese límite cuenta desde **cualquier** descarga, también la primera: una clave rotada menos de 30 s después de una descarga se rechazaría. `ClavesDeDjango` lo cambia por uno que solo cuenta las recargas forzadas, y añade lo que pasa si Django no contesta:

```python
# estadisticas/infrastructure/security/claves_de_django.py — las claves públicas de Django, de su JWKS (módulo 90)
import logging
import time

from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKSet

ESPERA_ENTRE_RECARGAS = 30  # segundos

logger = logging.getLogger(__name__)


class ClavesDeDjango(PyJWKClient):
    """El JWKS de Django, con caché (5 minutos), y dos cambios sobre PyJWKClient.

    1. **Cuándo se vuelve a pedir.** Un `kid` que no está (Django ha rotado la clave) hace que se pida otra vez antes
       de rechazar el token. PyJWKClient lo limita con `cooldown_duration`, pero cuenta desde CUALQUIER descarga,
       también la primera: una clave rotada menos de 30 s después de una descarga se rechazaría. Aquí solo cuentan
       las recargas forzadas por un `kid` desconocido: la primera rotación se recoge en el acto, y quien manda tokens
       con kids inventados no convierte cada petición en otra a Django (como mucho, una cada 30 s).
    2. **Si Django no contesta**, se sigue con las últimas claves conocidas (stale-if-error) y se avisa en el log: un
       token válido no se rechaza por un fallo de Django. Sin claves conocidas, la excepción sube (usuario_actual
       responde 503: "no puedo comprobarlo", no 401: "el token no vale").
    """

    def __init__(self, url: str):
        super().__init__(url, cache_jwk_set=True, lifespan=300, timeout=5, cooldown_duration=0)
        self._ultima_recarga: float | None = None
        self._ultimas_claves: PyJWKSet | None = None

    def get_signing_keys(self, refresh: bool = False):
        if refresh:
            ahora = time.monotonic()
            if self._ultima_recarga is not None and ahora - self._ultima_recarga < ESPERA_ENTRE_RECARGAS:
                refresh = False  # se acaba de pedir: el kid no está, y no se vuelve a preguntar todavía
            else:
                self._ultima_recarga = ahora
        return super().get_signing_keys(refresh)

    def get_jwk_set(self, refresh: bool = False) -> PyJWKSet:
        try:
            claves = super().get_jwk_set(refresh)
        except PyJWKClientConnectionError:
            if self._ultimas_claves is None:
                raise
            logger.warning("No se puede descargar el JWKS de Django: se usan las últimas claves conocidas")
            # Otra vez en la caché: el siguiente intento, al caducar (5 min), no en cada petición (cada uno espera
            # el timeout de 5 s, y en serie: PyJWKClient pide con un cerrojo)
            self.jwk_set_cache.put(self._ultimas_claves)
            return self._ultimas_claves
        self._ultimas_claves = claves
        return claves
```

```python
# estadisticas/infrastructure/api/dependencies/usuario_actual.py — quién llama: el JWT de Django (módulos 85 y 89)
#
# Autenticación con el MISMO JWT que emite Django: el servicio comprueba la firma con la pública de Django y saca el
# usuario del token, sin llamar a Django. Las claves (el JWKS de Django) se piden al composition root con Depends.
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from estadisticas.infrastructure import container

bearer = HTTPBearer(auto_error=False)


def usuario_actual(
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    claves: Annotated[jwt.PyJWKClient, Depends(container.claves_jwt)],
    emisor: Annotated[str, Depends(container.emisor_jwt)],
) -> int:
    no_autenticado = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Credenciales no válidas", {"WWW-Authenticate": "Bearer"}
    )
    if credenciales is None:
        raise no_autenticado
    try:
        # la clave del kid que trae el token, del JWKS de Django (módulo 90)
        clave = claves.get_signing_key_from_jwt(credenciales.credentials).key
        datos = jwt.decode(
            credenciales.credentials,
            clave,
            algorithms=["RS256"],  # SIEMPRE la lista explícita: nunca aceptar el algoritmo que diga el token
            audience="gastos-estadisticas",  # un token para otra API no sirve aquí
            issuer=emisor,
            options={"require": ["exp", "iss", "aud", "user_id", "token_type"]},
        )
    except jwt.PyJWKClientConnectionError as e:  # Django no contesta y no hay claves conocidas: no se sabe
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No se pueden comprobar las credenciales ahora") from e
    except jwt.PyJWTError as e:  # firma mala, caducado, mal formado, kid que el JWKS no tiene…
        raise no_autenticado from e
    if datos["token_type"] != "access":  # un refresh token no sirve para llamar a la API
        raise no_autenticado
    return int(datos["user_id"])
```

- **La caché vive en el proceso**: `container.claves_jwt()` va con `@lru_cache`, así que todas las peticiones comparten la misma `ClavesDeDjango` y su JWKS.
- **En producción, por la red interna**: `JWT_JWKS_URL=http://web:8000/api/v1/auth/jwks/` en `compose.prod.yaml`. Para eso Django acepta el `Host` `web` (`ALLOWED_HOSTS`) y esa ruta no redirige a HTTPS (`SECURE_REDIRECT_EXEMPT`, como `/health/`): dentro de la red de Docker no hay TLS, y la pública no es un secreto.
- **Sin pedirle nada más a Django**: el JWKS es lo único. La firma, la caducidad, `aud` e `iss` se comprueban en el servicio, como en el 85.
- **Pero ahora depende de Django para empezar.** Con la caché caducada y Django sin responder, cada petición esperaría el `timeout` (5 s, y en serie: `PyJWKClient` descarga bajo un cerrojo) y acabaría en 401, que es la señal con la que la SPA refresca y cierra la sesión. Por eso `ClavesDeDjango` sigue con las últimas claves conocidas (*stale-if-error*) y las vuelve a guardar en la caché, y sin ninguna, `usuario_actual` responde **503** («no puedo comprobarlo»), no 401 («el token no vale»).
- **`infrastructure/security/`, en su capa**: es un *adapter* de salida (habla con Django por HTTP), y el contrato `estadisticas-capas` del `pyproject.toml` lo pone con `database`, `messaging`… (si una carpeta nueva no está en una capa, import-linter no la vigila; 89 §13). `usuario_actual` la recibe del *container* y la tipa con `jwt.PyJWKClient`, sin importar el *adapter*.

> 🔎 **Comprobado:** `test_django_rota_la_clave_y_el_jwks_se_vuelve_a_pedir` publica una clave nueva (`clave-2`) y firma con ella: el servicio pide el JWKS **una** vez más y acepta el token. Con otro `kid` desconocido justo después, 401 sin otra petición (el límite de 30 s). El *fixture* sustituye solo la petición HTTP (`urllib`), no `fetch_data`, así que corre la lógica real de PyJWKClient: con el `cooldown_duration` por defecto, el mismo test falla (la `clave-2` llega antes de 30 s). Y con Django caído, `test_con_django_caido_valen_las_ultimas_claves_conocidas` (200, un solo intento) y `test_sin_claves_conocidas_y_django_caido_es_un_503_no_un_401`. Y en Django, `test_jwks_publica_la_clave_con_su_kid`: la clave del JWKS es la que verifica un *access* recién emitido, y no lleva la parte privada (`d`).

## 7. Modelos de autorización: RBAC, ABAC, ReBAC

OAuth decide qué puede hacer una **aplicación** en nombre de un usuario. Lo que puede hacer el **usuario** lo decide el modelo de autorización de la aplicación:

| Modelo | Qué decide | Ejemplo | Cuándo |
|---|---|---|---|
| **RBAC** (*Role-Based Access Control*) | El rol del usuario (en un ámbito) | Gastos: ADMIN, MIEMBRO o LECTOR **en cada hogar** | Pocos tipos de permiso, ámbitos claros. La mayoría de aplicaciones |
| **ABAC** (*Attribute-Based*) | Reglas sobre atributos del usuario, el recurso y el contexto | "Puede aprobar gastos de menos de 500 € de su departamento en horario laboral" | Políticas finas que cambian; suele ir con un motor de políticas (OPA, Cedar) |
| **ReBAC** (*Relationship-Based*) | Relaciones en un grafo: "Ana es editora de la carpeta que contiene el documento" | Google Drive, GitHub (organización → equipo → repositorio) | Permisos heredados por relaciones, compartir objetos sueltos. Google Zanzibar; OpenFGA y SpiceDB son implementaciones abiertas |

Los ***scopes*** de OAuth no son ninguno de los tres: son un **techo** para la aplicación. Por eso se combinan con el modelo de la aplicación por **intersección**: la aplicación puede lo que permite su *scope* **y** lo que permite el rol del usuario.

![Scope y rol: con gastos:leer, cualquier rol actúa como LECTOR; con gastos:escribir, el LECTOR sigue siendo LECTOR y el ADMIN actúa como MIEMBRO](img/90-interseccion.svg)

En Gastos esa intersección está en el **dominio** (`Actor.limitado_a`, §11), no solo en la vista: los *use cases* exigen el rol con `actor.exigir(rol_minimo)`, y si el `Actor` viene limitado por un *scope*, se lo exigen al rol limitado. Ningún *scope* llega a ADMIN: invitar, expulsar, cambiar roles o borrar el hogar no se delega a una aplicación.

## 8. *Build vs buy*, SSO empresarial y lo que cuestan los proveedores

### 8.1 ¿Montarlo o contratarlo?

| Opción | Ejemplos | A favor | En contra |
|---|---|---|---|
| **Librería en tu *backend*** | django-oauth-toolkit (*authorization server*), Authlib (cliente y servidor), django-allauth (cuentas, *social login*, MFA) | Sin coste por usuario; los datos en tu base de datos; lo entiendes todo | Tú respondes de la seguridad, las actualizaciones y el cumplimiento |
| ***Identity provider* autoalojado** | Keycloak, Ory, Zitadel, Authentik | Todo el estándar (OIDC, SAML —*Security Assertion Markup Language*—, MFA, federación) sin pagar por usuario | Un servicio más que operar, actualizar y proteger (y su base de datos) |
| **SaaS** | Auth0 (Okta), Okta, Microsoft Entra ID / External ID, AWS Cognito, Clerk | Funciona el primer día; SSO empresarial, MFA, detección de fraude, cumplimiento | Coste por usuario activo que crece; *lock-in*; los usuarios viven fuera |

Criterios: **¿necesitas SSO con empresas?** (SAML, SCIM —*System for Cross-domain Identity Management*—: un SaaS o Keycloak te ahorran meses); **¿cuántos usuarios y cuánto cuesta cada uno?**; **¿quién lo opera?** (un *identity provider* caído es tu aplicación caída); **¿dónde deben estar los datos?** (RGPD, residencia); **¿cuánto control necesitas sobre la experiencia?** Para *Gastos* (un producto pequeño, un equipo que entiende Django), una librería es la decisión razonable, y además el objetivo del curso es entender cada pieza. En una empresa con cien aplicaciones internas, lo normal es un *identity provider* central (Entra, Okta, Keycloak).

> 🔎 **Lo que cuesta de verdad la opción «librería»: las actualizaciones de seguridad son tuyas.** Un ejemplo de este mismo curso: oauthlib 4.0.1 corrige una vulnerabilidad del *device flow* (al canjear un `device_code` no se comprobaba a qué cliente pertenecía) y, para hacerlo, pide al validador un método nuevo, `validate_device_code`, y devuelve un campo más al pedir el código. django-oauth-toolkit 3.4.1 todavía no sabe ninguna de las dos cosas: con la versión segura de oauthlib, el *device flow* da un error 500. Hay tres salidas: quedarte en la versión vulnerable hasta que DOT se actualice (una ventana abierta durante semanas), cambiar de librería (reescribir el servidor de autorización), o **escribir tú el puente**: implementar el método en el validador (es el punto de extensión que DOT ofrece para eso) y adaptar la respuesta, con tests que fijen el comportamiento y una nota para retirarlo cuando DOT lo traiga. Es lo que hace la solución del ejercicio 3, y es lo habitual en una empresa que mantiene su propio servidor de autorización. Con un *identity provider* (Keycloak, Cognito, Auth0…), ese trabajo lo hace su equipo, y tú solo validas los *tokens* que emite. Por eso, en cuanto hay varias aplicaciones o datos sensibles, la balanza suele inclinarse por un *identity provider*; para aprender, y para un producto pequeño con un equipo que entiende cada pieza, la librería sigue siendo razonable.

### 8.2 SSO empresarial: SAML 2.0 y OIDC

**SAML 2.0** (2005) es el estándar histórico de *single sign-on* corporativo: aserciones XML firmadas, enviadas por el navegador (POST o *redirect binding*) del *Identity Provider* (IdP) al *Service Provider* (SP). Sigue siendo el que piden muchas empresas para conectar su Entra ID u Okta con un SaaS. **OIDC** hace lo mismo con JSON y JWT, encima de OAuth, y además sirve para apps móviles y APIs. Lo moderno es OIDC; un SaaS B2B acaba ofreciendo los dos (y **SCIM**, RFC 7644, para que la empresa dé de alta y de baja usuarios automáticamente).

### 8.3 Lo que cuestan Google, GitHub y Apple (módulo 91)

- **Google** y **GitHub**: registrar una aplicación OAuth es **gratis**. Google pide una pantalla de consentimiento verificada si pides *scopes* sensibles; con `openid email profile`, no.
- **Apple**: *Sign in with Apple* exige ser miembro del **Apple Developer Program**, que cuesta **99 USD al año** (el precio en otras monedas se ve al inscribirse; hay exenciones para organizaciones sin ánimo de lucro, centros educativos y administraciones).
- **La App Store y la *guideline* 4.8** (*Login Services*, comprobada en octubre de 2026): una app de iOS que use un *login* social de terceros (Google, Facebook…) **para la cuenta principal** tiene que ofrecer **también** otro servicio de *login* equivalente que limite los datos al nombre y el email, deje ocultar el email y no recoja la actividad para publicidad sin consentimiento. *Sign in with Apple* cumple esas condiciones (por eso es la opción habitual), pero la *guideline* ya no la nombra como obligatoria. No hace falta si la app solo usa **su propio** sistema de cuentas (el email y la contraseña de Gastos), si es una app de empresa o educación con cuentas existentes, o si usa una identificación ciudadana.

## 9. Lo que implementamos nosotros y por qué

| Decisión | Alternativas | Por qué esta |
|---|---|---|
| **django-oauth-toolkit 3.4.1** como *authorization server* | Escribirlo con Authlib; Keycloak al lado | Es la referencia en Django, implementa OIDC, PKCE, revocación, *device flow* y los *gates* del RFC 9700; lo enchufamos a la arquitectura hexagonal (validador, *scopes*, *adapters*) sin reescribir la criptografía. Keycloak sería un servicio más que operar |
| **App `oauth`** con dominio propio | Configurar DOT (*django-oauth-toolkit*) y ya | Las reglas son de Gastos (qué tipos de cliente, qué *redirect URIs*, qué *scopes*, el techo de cada *scope* en el hogar) y se prueban sin base de datos |
| **Tres tipos de cliente, un flujo cada uno** (nativa, web, servicio) | Dejar elegir el *grant* | Un cliente no puede usar un flujo que no le toca; *implicit* y *password* no existen ni como opción |
| **PKCE para todos**, solo S256 | Solo para *public clients* | OAuth 2.1; protege también contra *code injection* en *confidential clients* |
| ***Access token* opaco** con prefijo, 10 min; ***refresh*** 30 días por inactividad, rotado, con detección de reutilización | JWT como *access token* | El RS y el AS son el mismo Django: revocación inmediata y nada que filtrar en el *token*. Prefijo para *secret scanning* |
| ***Tokens* y secretos con *hash*** en la BD | En claro | Un volcado de la base de datos no da acceso |
| **ID token RS256**, clave en `OIDC_RSA_PRIVATE_KEY`, JWKS con `kid` | HS256 con el secreto del cliente | Lo verifica cualquiera con la clave pública; imposible con un *public client* |
| **Emisor en `/api/oauth/`, mismo dominio que la SPA** | Un subdominio `auth.` | Vercel ya reenvía `/api/*`; la *cookie* de sesión del AS es *host-only* del dominio de la app y solo viaja a `/api/oauth/` |
| **`prompt=login`, `max_age` y `prompt=none` cumplidos en el AS**, y el consentimiento siempre | Contarlo solo en `auth_time`; dejar que `approval_prompt` de la URL se salte la pantalla | OIDC Core §3.1.2.3 (`prompt=login`) y §3.1.2.1 (`max_age`): el AS DEBE volver a autenticar (§3.10). Un cliente que pide `max_age=0` antes de una acción sensible (un *step-up*) cuenta con ello; y quien escribe la URL no decide si se pregunta |
| **Login y consentimiento en páginas de Django** | Pantallas en la SPA | La contraseña se escribe en el AS (como Google o Auth0 *Universal Login*), con su CSRF, *clickjacking* y límite de intentos; la SPA no participa en un flujo que no es suyo |
| **La API acepta *tokens* OAuth solo donde se declara** (`AceptaOAuth` + `scopes_por_accion`) | Autenticación OAuth global | Cerrado por defecto: cuenta, contraseñas y *backoffice* ni siquiera los entienden (401) |
| ***Scope* ∩ rol en el dominio** (`Actor.limitado_a`) | Solo comprobar el *scope* en la vista | La autoridad es el *use case* (módulo 87); otros *adapters* (el agente de la Parte 7) heredan la regla |
| **`gastos-cli` a mano** (httpx + PyJWT) | Authlib en el cliente | Para ver cada comprobación del lado del cliente; el 91 usa Authlib en Django |
| **Refresh token del CLI en el llavero** del sistema; si no hay, archivo `600` | Siempre archivo; siempre llavero | El llavero (Keychain en macOS) cifra y protege por usuario; en un servidor sin llavero (por SSH), un archivo legible solo por ti, como `gh` o `gcloud` |
| **Clientes registrados por el operador** (`manage.py crear_cliente_oauth`) | Registro dinámico (RFC 7591) | Nadie puede registrar una aplicación con el nombre de otra para hacer *phishing* de consentimiento. El registro dinámico (o los *Client ID Metadata Documents*, que usa MCP) se abriría con una política de confianza |

---

## 10. La dependencia y los ajustes

```bash
cd backend
uv add "django-oauth-toolkit>=3.4.1"
```

```text
 + django-oauth-toolkit==3.4.1
 + jwcrypto==1.6.1
 + oauthlib==4.0.0
```

django-oauth-toolkit (DOT) implementa los *endpoints* sobre **oauthlib** (la lógica del protocolo, sin *framework*) y firma con **jwcrypto**. Se instala como app (`oauth2_provider`, con sus modelos: `Application`, `Grant`, `AccessToken`, `RefreshToken`, `IDToken`, `DeviceGrant`) y se configura con un diccionario, `OAUTH2_PROVIDER`. Los ajustes comunes, con el porqué de cada uno al lado:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -37,4 +37,5 @@ TERCEROS = [
     "django_celery_beat",
     "django_tasks_db",
+    "oauth2_provider",  # módulo 90: Gastos como authorization server (OAuth 2.1 + OpenID Connect)
 ]
 PROPIAS = [
@@ -49,4 +50,5 @@ PROPIAS = [
     "backoffice",
     "eventos",  # módulo 85: outbox → Kafka
+    "oauth",  # módulo 90: clientes, scopes, login y consentimiento del authorization server
 ]
 INSTALLED_APPS = DJANGO_APPS + TERCEROS + PROPIAS
@@ -72,5 +74,6 @@ TEMPLATES = [
     {
         "BACKEND": "django.template.backends.django.DjangoTemplates",
-        "DIRS": [BASE_DIR / "templates"],
+        # Módulo 90: los templates del authorization server viven con su adapter de entrada (oauth/infrastructure/web)
+        "DIRS": [BASE_DIR / "templates", BASE_DIR / "oauth" / "infrastructure" / "web" / "templates"],
         "APP_DIRS": True,
         "OPTIONS": {
@@ -228,4 +231,61 @@ JWT_REFRESH_COOKIE = {
     "samesite": "Strict",
 }
+# ── OAuth 2.1 y OpenID Connect: Gastos como authorization server (módulo 90) ──
+# La SPA NO usa esto para su propio login (sigue con el JWT de arriba): es para OTRAS aplicaciones (el CLI, la app
+# móvil, el agente de la Parte 7) que actúan en nombre de un usuario, y para servicios (client credentials).
+# El emisor es la URL pública: en producción, la del dominio de la app (Vercel reenvía /api/* a Django).
+OAUTH_ISSUER = env("OAUTH_ISSUER", default="http://localhost:8000/api/oauth")
+LOGIN_URL = "/api/oauth/login/"  # el login del authorization server (páginas de Django), no el de la SPA
+# Su sesión de Django (y su cookie CSRF) solo viajan a /api/oauth/: la API nunca las recibe
+SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/api/oauth/"
+# El modelo Application de django-oauth-toolkit es "swappable": la migración de oauth (ClienteOAuth) lo referencia
+# por este ajuste, que tiene que existir aunque usemos el de serie
+OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"
+OAUTH2_PROVIDER = {
+    "OIDC_ENABLED": True,
+    "OIDC_ISS_ENDPOINT": OAUTH_ISSUER,
+    # La clave privada que firma los ID tokens (RS256); la pública, en el JWKS. `manage.py generar_clave_oidc`
+    "OIDC_RSA_PRIVATE_KEY": env.str("OIDC_RSA_PRIVATE_KEY", multiline=True, default=""),
+    "OIDC_RESPONSE_TYPES_SUPPORTED": ["code"],  # solo authorization code: ni implicit ni hybrid
+    "OIDC_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": ["client_secret_basic", "client_secret_post", "none"],
+    "OAUTH2_GRANT_TYPES_SUPPORTED": ["authorization_code", "refresh_token", "client_credentials"],
+    "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
+    "SCOPES": {
+        "openid": _("Saber quién eres (tu identificador en Gastos)"),
+        "profile": _("Ver tu nombre, tu idioma y tu zona horaria"),
+        "email": _("Ver tu email"),
+        "gastos:leer": _("Ver los movimientos, las cuentas y el resumen de tus hogares"),
+        "gastos:escribir": _("Apuntar movimientos en tus hogares"),
+        "operaciones:leer": _("Ver el estado de las colas y los procesos (solo servicios internos)"),
+    },
+    "SCOPES_BACKEND_CLASS": "oauth.infrastructure.server.scopes_por_cliente.ScopesPorCliente",
+    "OAUTH2_VALIDATOR_CLASS": "oauth.infrastructure.server.validador_gastos.ValidadorGastos",
+    "ACCESS_TOKEN_GENERATOR": "oauth.infrastructure.server.generadores_de_tokens.generar_access_token",
+    "REFRESH_TOKEN_GENERATOR": "oauth.infrastructure.server.generadores_de_tokens.generar_refresh_token",
+    "AUTHORIZATION_CODE_EXPIRE_SECONDS": 60,  # el code vive segundos: se canjea al momento
+    "ACCESS_TOKEN_EXPIRE_SECONDS": 600,  # 10 min, como el de la SPA
+    "ID_TOKEN_EXPIRE_SECONDS": 600,
+    "REFRESH_TOKEN_EXPIRE_SECONDS": 30 * 24 * 3600,  # 30 días SIN USARSE (cada uso lo rota y empieza de nuevo)
+    "ROTATE_REFRESH_TOKEN": True,
+    "REFRESH_TOKEN_REUSE_PROTECTION": True,  # un refresh token reutilizado revoca toda su familia (RFC 9700 §4.14)
+    "REFRESH_TOKEN_GRACE_PERIOD_SECONDS": 0,
+    "PKCE_REQUIRED": True,  # todos los clientes, también los confidenciales (OAuth 2.1)
+    "REQUEST_APPROVAL_PROMPT": "force",  # el consentimiento, siempre
+    # http solo para las redirect URIs de loopback de las apps nativas (RFC 8252): lo exige el dominio
+    # (oauth/domain/services/redirect_uris.py), no esta lista. Sin comodines: comparación exacta.
+    "ALLOWED_REDIRECT_URI_SCHEMES": ["https", "http"],
+    "ALLOW_URI_WILDCARDS": False,
+    # RFC 9700 (OAuth 2.0 Security BCP): todo lo que django-oauth-toolkit 3.4 deja activar ya (en la 4.0, por defecto)
+    "COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT": True,  # implicit: rechazado
+    "COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": True,  # password: rechazado
+    "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,  # solo S256 (nada de "plain")
+    "COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT": True,  # el token, en la cabecera; nunca en la URL
+    "COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True,  # `iss` en la respuesta de /authorize (RFC 9207: mix-up)
+    "COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": True,  # en la BD, solo el hash de cada token
+    "COMPLIANT_BCP_RFC9700_REFRESH_TOKEN": True,
+    "COMPLIANT_BCP_RFC9700_REDIRECT_URI_MATCHING": True,
+    "COMPLIANT_BCP_RFC9700_PKCE_REQUIRED": True,
+}
+
 SPECTACULAR_SETTINGS = {
     "TITLE": "API Gastos",
```

Lo que hay que entender de este bloque:

- **El emisor (`OIDC_ISS_ENDPOINT`) es la URL pública**, no la que ve Django. En producción, el navegador habla con `https://gastos.tudominio.com/api/oauth` (Vercel) y Django recibe la petición con el `Host` de la API; si el emisor se dedujera de la petición, el *discovery* y el `iss` de los *tokens* dirían otro dominio y los clientes los rechazarían. Por eso `OAUTH_ISSUER` es un ajuste explícito, sin valor por defecto en producción.
- **Las plantillas de esas páginas viven con su *adapter*** (`oauth/infrastructure/web/templates/`), y `TEMPLATES["DIRS"]` las encuentra ahí: son parte de la capa web de la app, no del proyecto.
- **`LOGIN_URL`** es el *login* del *authorization server*: la vista `/authorize` de DOT usa `LoginRequiredMixin`. La SPA tiene el suyo y no lo usa.
- **`SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/api/oauth/"`**: la sesión de Django (la del AS, `SameSite=Lax`) solo viaja a sus páginas. La API usa `SessionAuthentication` entre sus clases por defecto (módulo 35, para la *browsable API*); con el `path`, esa *cookie* nunca llega a `/api/v1/` (test `test_la_sesion_del_authorization_server_no_llega_a_la_api`). `Lax` y no `Strict`: a `/authorize` se llega navegando desde la web de la aplicación cliente (otro sitio). Con `Strict`, el navegador no mandaría la *cookie* de sesión en esa navegación y el AS pediría la contraseña aunque la persona ya hubiera entrado.
- **`OAUTH2_PROVIDER_APPLICATION_MODEL`**: el `Application` de DOT es *swappable* (se puede sustituir por un modelo propio); la migración de `ClienteOAuth` lo referencia por este ajuste, que tiene que existir aunque usemos el de serie.
- **`ALLOWED_REDIRECT_URI_SCHEMES` incluye `http`** porque el CLI recibe la vuelta en `http://127.0.0.1:<puerto>`. Que `http` sea **solo** para *loopback* lo exige el dominio al registrar el cliente (§11), y en producción el aviso correspondiente de `check --deploy` (`oauth2_provider.W008`) se silencia con esa justificación. El resto de *gates* del RFC 9700 están en `True`.

Por entorno:

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -1,3 +1,4 @@
 from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
+from oauth.infrastructure.crypto.claves import nueva_clave_pem
 
 from .base import *  # noqa: F403
@@ -18,4 +19,6 @@ MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend
 EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() rompe el test
 EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus eventos) rompe el test
+# Módulo 90: una clave de firma nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
+OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
 
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
```

```diff
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -5,4 +5,5 @@ DJANGO_SETTINGS_MODULE=config.settings.e2e uv run uvicorn config.asgi:applicatio
 
 from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
+from oauth.infrastructure.crypto.claves import nueva_clave_pem
 
 from .base import *  # noqa: F403
@@ -33,4 +34,8 @@ IA_API_KEY = "e2e"
 REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {**REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "login": "1000/min"}
 EXIGIR_CASOS_DE_USO = True  # módulo 88: los E2E también fallan si algo escribe sin use case
+# Módulo 90: el authorization server, en el origen de la app (como en producción, donde Vercel reenvía /api/*),
+# y una clave de firma nueva en cada arranque
+OAUTH_ISSUER = OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"] = "http://localhost:4200/api/oauth"
+OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
 
 # Módulo 85: una clave RSA nueva en cada arranque (cada worker de xdist, la suya); nada que configurar
```

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -5,5 +5,6 @@ from .base import *  # noqa: F403
 DEBUG = False
 # + localhost: el healthcheck de Docker llama a http://localhost:8000/health/live/ desde dentro del contenedor
-ALLOWED_HOSTS = [*env.list("DJANGO_ALLOWED_HOSTS"), "localhost"]
+# + web: el servicio de estadísticas pide el JWKS por la red interna de Docker (módulo 90)
+ALLOWED_HOSTS = [*env.list("DJANGO_ALLOWED_HOSTS"), "localhost", "web"]
 CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS")
 FRONTEND_URL = env("FRONTEND_URL")  # enlaces de los correos: sin valor por defecto, que no salgan a localhost
@@ -14,5 +15,5 @@ SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # lo pone Caddy (
 # al reenviar. Las URLs que el navegador ve (los enlaces de los correos) salen de FRONTEND_URL.
 SECURE_SSL_REDIRECT = True
-SECURE_REDIRECT_EXEMPT = [r"^health/"]  # las sondas de Docker hablan HTTP dentro de la red interna
+SECURE_REDIRECT_EXEMPT = [r"^health/", r"^api/v1/auth/jwks/$"]  # HTTP dentro de la red interna: sondas y JWKS
 SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
 SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)  # súbelo a 1 año cuando todo funcione
@@ -20,10 +21,20 @@ SECURE_HSTS_INCLUDE_SUBDOMAINS = True
 # La lista "preload" de los navegadores es casi irreversible: solo cuando HTTPS lleve meses funcionando bien
 SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)
+SILENCED_SYSTEM_CHECKS = [
+    # Módulo 90: el CLI (una app nativa) recibe el code en http://127.0.0.1:<puerto> (RFC 8252 §7.3), así que "http"
+    # tiene que estar entre los esquemas permitidos. Que sea SOLO loopback lo exige el dominio al registrar el
+    # cliente (oauth/domain/services/redirect_uris.py). Decisión consciente, no un aviso olvidado.
+    "oauth2_provider.W008",
+]
 if not SECURE_HSTS_PRELOAD:
-    SILENCED_SYSTEM_CHECKS = ["security.W021"]  # decisión consciente, no un aviso olvidado
+    SILENCED_SYSTEM_CHECKS.append("security.W021")  # decisión consciente, no un aviso olvidado
 SECURE_REFERRER_POLICY = "same-origin"
 SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
 JWT_REFRESH_COOKIE["secure"] = True  # módulo 35
 
+# ── Authorization server (módulo 90): sin valores por defecto, que no se despliegue con los de desarrollo ──
+OAUTH_ISSUER = OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"] = env("OAUTH_ISSUER")  # https://gastos.tudominio.com/api/oauth
+OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = env.str("OIDC_RSA_PRIVATE_KEY", multiline=True)
+
 # ── Base de datos: pool en la web (ASGI) ──
 # Con gunicorn + UvicornWorker cada petición síncrona corre en un hilo, y con CONN_MAX_AGE cada hilo se
```

```diff
diff --git a/backend/config/settings/build.py b/backend/config/settings/build.py
--- a/backend/config/settings/build.py
+++ b/backend/config/settings/build.py
@@ -4,7 +4,7 @@ import os
 
 for variable in ("DJANGO_SECRET_KEY", "IA_API_KEY", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY",
-                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):  # fmt: skip
+                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "OIDC_RSA_PRIVATE_KEY"):  # fmt: skip
     os.environ.setdefault(variable, "solo-para-el-build")
-for variable in ("DJANGO_CSRF_TRUSTED_ORIGINS", "FRONTEND_URL", "S3_ENDPOINT_URL"):
+for variable in ("DJANGO_CSRF_TRUSTED_ORIGINS", "FRONTEND_URL", "S3_ENDPOINT_URL", "OAUTH_ISSUER"):
     os.environ.setdefault(variable, "https://build.invalid")
 os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "build.invalid")
```

En los tests y los E2E, una clave nueva en cada arranque (cada *worker* de pytest-xdist, la suya); en desarrollo, una que se genera una vez y se guarda en `.env`; en producción, en los secretos cifrados con SOPS (`infra/secretos/plantilla.env`). La clave sale de un módulo sin Django, que usan los ajustes y el comando:

```python
# oauth/infrastructure/crypto/claves.py — la clave con la que el servidor firma los ID tokens (módulo 90)
#
# Sin Django: la usan los ajustes de tests y E2E (una clave nueva en cada arranque) y el comando generar_clave_oidc.
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def nueva_clave_pem() -> str:
    """Una clave RSA de 2048 bits en PEM (PKCS#8), la que espera OIDC_RSA_PRIVATE_KEY. RS256 con 2048 bits es lo
    que exige como mínimo el RFC 7518 §3.3 y lo que usan Google o Microsoft."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return clave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
```

```python
# oauth/management/commands/generar_clave_oidc.py — la clave privada con la que se firman los ID tokens (módulo 90)
from django.core.management import BaseCommand

from oauth.infrastructure.crypto.claves import nueva_clave_pem


class Command(BaseCommand):
    help = "Escribe una línea OIDC_RSA_PRIVATE_KEY=… para el .env (desarrollo) o para los secretos (SOPS)."

    def handle(self, **opciones):
        # En una sola línea, con \n: así cabe en un .env y en SOPS; los ajustes la leen con env.str(multiline=True)
        self.stdout.write('OIDC_RSA_PRIVATE_KEY="' + nueva_clave_pem().strip().replace("\n", "\\n") + '"')
```

```bash
uv run python manage.py generar_clave_oidc >> .env
grep -c '^OIDC_RSA_PRIVATE_KEY=' .env  # cuántas hay: sin imprimir la clave
```

```text
1
```

Una sola línea con `\n` literales: cabe en un `.env` y en SOPS, y `env.str(..., multiline=True)` los convierte en saltos de línea. Y las URLs, `/api/oauth/` **antes** de `api/<str:version>/` (si no, `oauth` se tomaría por una versión de la API):

```diff
diff --git a/backend/config/urls.py b/backend/config/urls.py
--- a/backend/config/urls.py
+++ b/backend/config/urls.py
@@ -9,4 +9,5 @@ urlpatterns = [
     path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
     path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
+    path("api/oauth/", include("oauth.infrastructure.web.urls")),  # módulo 90: antes que api/<version>/
     path("api/<str:version>/", include("config.api_v1")),  # DRF lee la versión de la URL (ALLOWED_VERSIONS: v1)
 ]
```

## 11. El dominio

### 11.1 La intersección, en el *shared kernel*

```diff
diff --git a/backend/core/domain/vo/actor.py b/backend/core/domain/vo/actor.py
--- a/backend/core/domain/vo/actor.py
+++ b/backend/core/domain/vo/actor.py
@@ -1,4 +1,4 @@
-# core/domain/vo/actor.py — quién pide un use case y con qué rol (módulos 87 y 88)
-from dataclasses import dataclass
+# core/domain/vo/actor.py — quién pide un use case y con qué rol (módulos 87, 88 y 90)
+from dataclasses import dataclass, replace
 
 from core.domain.enums.rol import Rol
@@ -36,2 +36,10 @@ class Actor:
         if Rol(self.rol).nivel < minimo.nivel:
             raise SinPermisoException()
+
+    def limitado_a(self, techo: Rol | None) -> "Actor":
+        """Módulo 90: el usuario no actúa él mismo, sino una aplicación con su permiso (un token OAuth). Puede hacer
+        lo que permite SU rol en el hogar Y lo que permiten los scopes del token: la intersección, el menor de los
+        dos. Sin techo (ningún scope de la API), nada."""
+        if techo is None:
+            raise SinPermisoException()
+        return self if Rol(self.rol).nivel <= techo.nivel else replace(self, rol=techo)
diff --git a/backend/core/domain/vo/delegacion.py b/backend/core/domain/vo/delegacion.py
--- /dev/null
+++ b/backend/core/domain/vo/delegacion.py
@@ -0,0 +1,22 @@
+# core/domain/vo/delegacion.py — una aplicación que actúa en nombre de un usuario (módulo 90)
+from dataclasses import dataclass
+
+from core.domain.enums.rol import Rol
+
+
+@dataclass(frozen=True, slots=True)
+class Delegacion:
+    """Módulo 90: la credencial de una petición que hace una aplicación EN NOMBRE de un usuario (o en el suyo
+    propio, un servicio). La construye el adapter de autenticación OAuth y viaja en `request.auth`; las views
+    la usan para limitar el Actor (`Actor.limitado_a(delegacion.techo)`) y comprobar los scopes.
+
+    `techo`: lo máximo que sus scopes permiten en un hogar (gastos:leer → LECTOR, gastos:escribir → MIEMBRO).
+    Ningún scope delega el rol de administrador: gestionar el hogar no se delega a una aplicación.
+    """
+
+    cliente_id: str
+    scopes: frozenset[str]
+    techo: Rol | None = None
+
+    def permite(self, scope: str) -> bool:
+        return scope in self.scopes
```

`Delegacion` (un *value object*, `core/domain/vo/delegacion.py`) es la credencial de una petición hecha por una aplicación: el `client_id`, sus *scopes* y su **techo** (el rol más alto que permiten en un hogar). Va en el *shared kernel* porque la necesita cualquier app cuya API acepte acceso delegado (hoy hogares y finanzas; mañana las *tools* del agente), y no sabe nada de OAuth: no conoce los nombres de los *scopes*, solo un techo. `Actor.limitado_a()` es la intersección: si el rol del usuario supera el techo, el `Actor` baja al techo; sin techo (ningún *scope* de la API), `SinPermisoException`. Los *use cases* no cambian: siguen llamando a `actor.exigir(rol_minimo)`.

La app `oauth` tiene el árbol de todas (módulo 87). Su dominio:

```text
oauth/domain/
├── bo/
│   └── cliente_nuevo.py
├── enums/
│   ├── scope.py
│   └── tipo_cliente.py
├── exceptions/
│   ├── client_id_no_valido_exception.py
│   ├── cliente_ya_existe_exception.py
│   ├── nombre_obligatorio_exception.py
│   ├── redirect_uri_no_valida_exception.py
│   └── scopes_no_validos_exception.py
├── repositories/
│   └── i_cliente_command_repository.py
├── services/
│   ├── redirect_uris.py
│   └── scopes.py
└── vo/
    └── credenciales.py
```

### 11.2 Los *scopes* de Gastos

```python
# oauth/domain/enums/scope.py — lo que una aplicación puede pedir (módulo 90)
#
# Un scope limita lo que una aplicación puede hacer EN NOMBRE de un usuario. No da permisos: el rol del usuario en
# el hogar sigue mandando. Lo que la aplicación puede hacer es la intersección de los dos (Actor.limitado_a).
from enum import StrEnum


class Scope(StrEnum):
    # OpenID Connect: la identidad del usuario (el ID token y /userinfo)
    OPENID = "openid"
    PROFILE = "profile"  # nombre, idioma y zona horaria
    EMAIL = "email"
    # La API de Gastos, en nombre del usuario
    GASTOS_LEER = "gastos:leer"
    GASTOS_ESCRIBIR = "gastos:escribir"
    # Un servicio, en su propio nombre (client credentials): no hay usuario detrás
    OPERACIONES_LEER = "operaciones:leer"
```

```python
# oauth/domain/services/scopes.py — qué scopes pide cada clase de cliente, y qué significan en un hogar (módulo 90)
from collections.abc import Iterable

from core.domain.enums.rol import Rol
from oauth.domain.enums.scope import Scope

IDENTIDAD = frozenset({Scope.OPENID, Scope.PROFILE, Scope.EMAIL})
DEL_USUARIO = IDENTIDAD | {Scope.GASTOS_LEER, Scope.GASTOS_ESCRIBIR}
DE_SERVICIO = frozenset({Scope.OPERACIONES_LEER})

# Lo máximo que cada scope permite en un hogar. Ninguno llega a ADMIN: invitar, expulsar, cambiar roles o borrar el
# hogar no se delega a una aplicación, por muchos scopes que pida.
TECHO = {Scope.GASTOS_LEER: Rol.LECTOR, Scope.GASTOS_ESCRIBIR: Rol.MIEMBRO}


def techo(scopes: Iterable[str]) -> Rol | None:
    """El rol más alto que permiten estos scopes en un hogar; None si ninguno da acceso a los hogares."""
    roles = [TECHO[Scope(s)] for s in scopes if s in TECHO]
    return max(roles, key=lambda r: r.nivel, default=None)
```

`Scope` es un `StrEnum`: `Scope.GASTOS_LEER == "gastos:leer"`, así que se compara directamente con lo que llega en un *token*. Lo que **significa** cada uno es un *domain service* (`domain/services/scopes.py`): los grupos (identidad, API, servicio) y `TECHO`, la decisión de diseño más importante del módulo: **qué significa cada *scope* en un hogar**. `gastos:escribir` llega a MIEMBRO (apuntar, editar lo suyo); nada llega a ADMIN.

### 11.3 Los clientes y sus reglas

```python
# oauth/domain/enums/tipo_cliente.py — qué aplicaciones pueden pedir tokens a Gastos, y con qué flujo (módulo 90)
#
# Tres tipos, y cada uno con UN flujo: así un cliente no puede usar un grant que no le corresponde.
#   NATIVA    CLI, app de escritorio o móvil. Public client: su código está en manos del usuario y no puede guardar
#             un secreto. Authorization code + PKCE; redirect a loopback (RFC 8252 §7.3).
#   WEB       Un backend con secreto (confidential client). Authorization code + PKCE (también: OAuth 2.1).
#   SERVICIO  Máquina a máquina, sin usuario: client credentials. Ni redirect ni scopes del usuario.
# Implicit y password no existen aquí: OAuth 2.1 y el RFC 9700 los retiran (y el servidor los rechaza igualmente).
from enum import StrEnum


class TipoCliente(StrEnum):
    NATIVA = "nativa"
    WEB = "web"
    SERVICIO = "servicio"

    @property
    def confidencial(self) -> bool:
        return self is not TipoCliente.NATIVA

    @property
    def con_usuario(self) -> bool:
        return self is not TipoCliente.SERVICIO
```

```python
# oauth/domain/services/redirect_uris.py — qué redirect URIs se pueden registrar (módulo 90)
from ipaddress import ip_address
from urllib.parse import urlsplit

from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException


def es_loopback(host: str | None) -> bool:
    """127.0.0.1 o [::1]. "localhost" NO (RFC 8252 §8.3): puede resolverse a otra máquina o estar mal configurado."""
    try:
        return host is not None and ip_address(host).is_loopback
    except ValueError:
        return False


def validar_redirect_uri(uri: str) -> str:
    """Una redirect URI que se registra para compararla EXACTA (sin comodines) en cada petición."""
    partes = urlsplit(uri)
    if not partes.scheme or partes.fragment or "#" in uri or "*" in uri:
        raise RedirectUriNoValidaException(f"«{uri}»: absoluta, sin fragmento (#) y sin comodines.")
    if partes.scheme == "https" and partes.hostname:
        return uri
    if partes.scheme == "http" and es_loopback(partes.hostname):
        return uri  # RFC 8252 §7.3: el puerto puede cambiar en cada petición (el servidor lo permite)
    raise RedirectUriNoValidaException(f"«{uri}»: https, o http solo a 127.0.0.1 o [::1] (loopback).")
```

```python
# oauth/domain/bo/cliente_nuevo.py — una aplicación cliente que se registra en el authorization server (módulo 90)
import re
from dataclasses import dataclass

from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.client_id_no_valido_exception import ClientIdNoValidoException
from oauth.domain.exceptions.nombre_obligatorio_exception import NombreObligatorioException
from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException
from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
from oauth.domain.services.redirect_uris import validar_redirect_uri
from oauth.domain.services.scopes import DE_SERVICIO, DEL_USUARIO

CLIENT_ID = re.compile(r"[A-Za-z0-9._-]{3,100}")


@dataclass(frozen=True)
class ClienteNuevo:
    """Lo que se registra de un cliente. Se valida al construirse: no existe un cliente nuevo inválido."""

    nombre: str
    tipo: TipoCliente
    scopes: frozenset[str]  # los de Scope (un StrEnum: "gastos:leer" == Scope.GASTOS_LEER)
    redirect_uris: tuple[str, ...] = ()
    client_id: str | None = None  # None: lo genera el servidor (uno aleatorio)

    def __post_init__(self):
        if not self.nombre.strip():
            raise NombreObligatorioException()
        if self.client_id is not None and not CLIENT_ID.fullmatch(self.client_id):
            raise ClientIdNoValidoException()
        permitidos = DEL_USUARIO if self.tipo.con_usuario else DE_SERVICIO
        if not self.scopes or not self.scopes <= permitidos:
            raise ScopesNoValidosException(f"Un cliente {self.tipo} puede pedir: {', '.join(sorted(permitidos))}.")
        if not self.tipo.con_usuario and self.redirect_uris:
            raise RedirectUriNoValidaException("Un servicio no tiene redirect URIs: no hay navegador ni usuario.")
        if self.tipo.con_usuario and not self.redirect_uris:
            raise RedirectUriNoValidaException("Hace falta al menos una redirect URI.")
        for uri in self.redirect_uris:
            validar_redirect_uri(uri)
```

```python
# oauth/domain/vo/credenciales.py — lo que recibe una aplicación al registrarse (módulo 90)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Credenciales:
    client_id: str
    client_secret: str | None  # solo los confidenciales; se enseña UNA vez (se guarda con hash)
```

```python
# oauth/domain/exceptions/redirect_uri_no_valida_exception.py (módulo 90)
from core.domain.exceptions.validacion_exception import ValidacionException


class RedirectUriNoValidaException(ValidacionException):
    campo = "redirect_uris"
    mensaje = "Redirect URI no válida."
```

`ClienteNuevo` no existe si no cumple las reglas (como `Movimiento` en el módulo 87): un servicio no tiene *redirect URIs* ni *scopes* de usuario; uno con usuario necesita al menos una; cada *redirect URI* es `https` o `http` a `127.0.0.1`/`[::1]`, sin fragmento ni comodines (`validar_redirect_uri`, un *domain service*: la regla de una URI suelta, que los tests prueban con una tabla de casos). `localhost` no: el RFC 8252 §8.3 lo desaconseja (puede resolver a otra cosa) y DOT no le aplica la excepción del puerto. Cada regla tiene su excepción, una por archivo en `domain/exceptions/` (`NombreObligatorioException`, `ScopesNoValidosException`, `ClientIdNoValidoException`, `ClienteYaExisteException`), todas de validación y con su `campo`: la API las devuelve como el error de ese campo del formulario (400).

### 11.4 La interfaz del repositorio

```python
# oauth/domain/repositories/i_cliente_command_repository.py — las aplicaciones registradas (módulo 90)
from abc import ABC, abstractmethod

from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.vo.credenciales import Credenciales


class IClienteCommandRepository(ABC):
    """Las aplicaciones registradas en el authorization server (en Django: las Application de django-oauth-toolkit)."""

    @abstractmethod
    def existe(self, client_id: str) -> bool: ...

    @abstractmethod
    def crear(self, cliente: ClienteNuevo) -> Credenciales:
        """El client_id (el pedido o uno aleatorio) y, si es confidencial, un secreto nuevo que no se vuelve a ver."""
```

Una `ABC`, como todas las interfaces de Gastos, con dos implementaciones (la de django-oauth-toolkit y el *fake* de los tests) y los mismos *contract tests* para las dos (§17).

## 12. La aplicación y el *composition root*

```python
# oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py (módulo 90)
from dataclasses import dataclass, field

from oauth.domain.enums.tipo_cliente import TipoCliente


@dataclass(frozen=True)
class RegistrarClienteInputDTO:
    nombre: str
    tipo: TipoCliente
    scopes: frozenset[str]
    redirect_uris: tuple[str, ...] = field(default=())
    client_id: str | None = None
```

```python
# oauth/application/registrar_cliente_use_case/dtos/credenciales_output_dto.py (módulo 90)
from dataclasses import dataclass

from oauth.domain.vo.credenciales import Credenciales


@dataclass(frozen=True, slots=True)
class CredencialesOutputDTO:
    client_id: str
    client_secret: str | None  # solo los confidenciales: se enseña una vez

    @classmethod
    def desde_vo(cls, credenciales: Credenciales) -> "CredencialesOutputDTO":
        return cls(client_id=credenciales.client_id, client_secret=credenciales.client_secret)
```

```python
# oauth/application/registrar_cliente_use_case/i_registrar_cliente_use_case.py (módulo 90)
from abc import ABC, abstractmethod

from oauth.application.registrar_cliente_use_case.dtos.credenciales_output_dto import CredencialesOutputDTO
from oauth.application.registrar_cliente_use_case.dtos.registrar_cliente_input_dto import RegistrarClienteInputDTO


class IRegistrarClienteUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: RegistrarClienteInputDTO) -> CredencialesOutputDTO: ...
```

```python
# oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py — registrar una aplicación cliente (módulo 90)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from oauth.application.registrar_cliente_use_case.dtos.credenciales_output_dto import CredencialesOutputDTO
from oauth.application.registrar_cliente_use_case.dtos.registrar_cliente_input_dto import RegistrarClienteInputDTO
from oauth.application.registrar_cliente_use_case.i_registrar_cliente_use_case import IRegistrarClienteUseCase
from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository


class RegistrarClienteUseCase(IRegistrarClienteUseCase):
    """Solo desde el servidor (un comando): Gastos no tiene registro de clientes abierto (RFC 7591)."""

    def __init__(self, *, clientes: IClienteCommandRepository, uow: IUnidadDeTrabajo):
        self.clientes, self.uow = clientes, uow

    def ejecutar(self, entrada: RegistrarClienteInputDTO) -> CredencialesOutputDTO:
        cliente = ClienteNuevo(  # las reglas, antes de tocar nada
            nombre=entrada.nombre,
            tipo=entrada.tipo,
            scopes=frozenset(entrada.scopes),
            redirect_uris=tuple(entrada.redirect_uris),
            client_id=entrada.client_id,
        )
        with self.uow:
            if cliente.client_id is not None and self.clientes.existe(cliente.client_id):
                raise ClienteYaExisteException()
            return CredencialesOutputDTO.desde_vo(self.clientes.crear(cliente))
```

```python
# oauth/infrastructure/container.py — composition root del authorization server (módulo 90)
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from oauth.application.registrar_cliente_use_case.i_registrar_cliente_use_case import IRegistrarClienteUseCase
from oauth.application.registrar_cliente_use_case.registrar_cliente_use_case import RegistrarClienteUseCase
from oauth.infrastructure.database.repositories.cliente_command_repository_orm import ClienteCommandRepositoryORM


def registrar_cliente() -> IRegistrarClienteUseCase:
    return RegistrarClienteUseCase(clientes=ClienteCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
```

Registrar un cliente lo hace el operador desde el servidor, con un comando que es un *adapter* de entrada más:

```python
# oauth/management/commands/crear_cliente_oauth.py — registrar una aplicación cliente (módulo 90)
from django.core.management import BaseCommand, CommandError

from core.domain.exceptions.dominio_exception import DominioException
from oauth.application.registrar_cliente_use_case.dtos.registrar_cliente_input_dto import RegistrarClienteInputDTO
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.infrastructure import container


class Command(BaseCommand):
    help = "Registra una aplicación que podrá pedir tokens a Gastos (authorization code + PKCE, o client credentials)."

    def add_arguments(self, parser):
        parser.add_argument("nombre", help="el que verá el usuario en la pantalla de consentimiento")
        parser.add_argument("--tipo", choices=[t.value for t in TipoCliente], required=True)
        parser.add_argument("--scopes", required=True, help='separados por espacios: "openid email gastos:leer"')
        parser.add_argument("--redirect-uri", action="append", default=[], dest="redirect_uris")
        parser.add_argument("--client-id", help="fijo (una app nativa conocida, como gastos-cli); si no, aleatorio")

    def handle(self, nombre, tipo, scopes, redirect_uris, client_id, **opciones):
        entrada = RegistrarClienteInputDTO(
            nombre, TipoCliente(tipo), frozenset(scopes.split()), tuple(redirect_uris), client_id
        )
        try:
            credenciales = container.registrar_cliente().ejecutar(entrada)
        except DominioException as e:
            raise CommandError(e.mensaje) from e
        self.stdout.write(f"client_id: {credenciales.client_id}")
        if credenciales.client_secret:
            self.stdout.write(f"client_secret: {credenciales.client_secret}")
            self.stdout.write(self.style.WARNING("Guárdalo ahora: solo se guarda su hash y no se puede volver a ver."))
```

```bash
uv run python manage.py crear_cliente_oauth "Gastos CLI" --tipo nativa --client-id gastos-cli \
    --scopes "openid email gastos:leer gastos:escribir" --redirect-uri http://127.0.0.1/callback
uv run python manage.py crear_cliente_oauth Web --tipo web --scopes openid \
    --redirect-uri http://app.example.com/callback
```

```text
client_id: gastos-cli
CommandError: «http://app.example.com/callback»: https, o http solo a 127.0.0.1 o [::1] (loopback).
```

El CLI tiene un `client_id` fijo y conocido (`gastos-cli`): es un *public client*, su `client_id` identifica a la aplicación pero no la autentica, igual que el de cualquier app móvil. Un cliente confidencial recibe un `client_id` aleatorio y su secreto **una sola vez**: en la base de datos solo queda el *hash* (como una contraseña).

## 13. El *authorization server*

### 13.1 Lo que Gastos añade a cada aplicación

```python
# oauth/infrastructure/database/models/cliente_oauth_model.py — lo que Gastos añade a cada Application de django-oauth-toolkit (módulo 90)
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from oauth2_provider.settings import APPLICATION_MODEL


class ClienteOAuth(models.Model):
    """El tipo de cliente y los scopes que puede pedir. django-oauth-toolkit no guarda scopes por aplicación: sin
    esto, cualquier cliente podría pedir cualquier scope (el ScopesPorCliente del servidor los lee de aquí)."""

    class Tipo(models.TextChoices):
        NATIVA = "nativa", _("Aplicación nativa (CLI, escritorio, móvil)")
        WEB = "web", _("Aplicación web con backend")
        SERVICIO = "servicio", _("Servicio (máquina a máquina)")

    aplicacion = models.OneToOneField(APPLICATION_MODEL, on_delete=models.CASCADE, related_name="cliente_gastos")
    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo)
    scopes = ArrayField(models.CharField(max_length=40), verbose_name=_("scopes permitidos"))
    creado = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = _("cliente OAuth")
        verbose_name_plural = _("clientes OAuth")

    def __str__(self):
        return f"{self.aplicacion.name} ({self.tipo})"
```

```python
# oauth/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models). Viven en
# infrastructure/database/models/, uno por archivo; este módulo es la puerta de entrada (módulos 87 y 90).
from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth

__all__ = ["ClienteOAuth"]
```

DOT no guarda qué *scopes* puede pedir cada aplicación ni de qué tipo es en términos de Gastos. Un `OneToOneField` a su `Application` lo añade sin sustituir su modelo (*swap*), que obligaría a migrar las tablas de DOT y sus relaciones circulares (`AccessToken` ↔ `RefreshToken`) a nuestra app.

### 13.2 El *command repository*, con django-oauth-toolkit

```python
# oauth/infrastructure/database/repositories/cliente_command_repository_orm.py — IClienteCommandRepository con las Application de django-oauth-toolkit (módulo 90)
from django.db import IntegrityError, transaction
from oauth2_provider.generators import generate_client_secret
from oauth2_provider.models import get_application_model

from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
from oauth.domain.vo.credenciales import Credenciales
from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth as ClienteOAuthModel

Application = get_application_model()


class ClienteCommandRepositoryORM(IClienteCommandRepository):
    def existe(self, client_id):
        return Application.objects.filter(client_id=client_id).exists()

    def crear(self, cliente: ClienteNuevo) -> Credenciales:
        secreto = generate_client_secret() if cliente.tipo.confidencial else ""
        aplicacion = Application(
            name=cliente.nombre,
            client_type=Application.CLIENT_CONFIDENTIAL if cliente.tipo.confidencial else Application.CLIENT_PUBLIC,
            authorization_grant_type=(
                Application.GRANT_AUTHORIZATION_CODE
                if cliente.tipo.con_usuario
                else Application.GRANT_CLIENT_CREDENTIALS
            ),
            redirect_uris=" ".join(cliente.redirect_uris),
            # El ID token, firmado con la clave privada del servidor (RS256): cualquiera lo verifica con la pública
            # (JWKS). HS256 usaría el client secret como clave: imposible en un public client.
            algorithm=Application.RS256_ALGORITHM if cliente.tipo.con_usuario else Application.NO_ALGORITHM,
            client_secret=secreto,
            hash_client_secret=True,  # en la base de datos, solo su hash (como una contraseña)
            skip_authorization=False,  # siempre la pantalla de consentimiento
        )
        if cliente.client_id is not None:
            aplicacion.client_id = cliente.client_id
        # Las validaciones de django-oauth-toolkit, además de las del dominio. La unicidad, no: la decide la base de
        # datos al guardar (dos registros a la vez pasarían los dos un SELECT previo)
        aplicacion.full_clean(validate_unique=False)
        try:
            with transaction.atomic():  # savepoint: el mismo client_id registrado a la vez
                aplicacion.save()
        except IntegrityError as e:
            raise ClienteYaExisteException() from e
        ClienteOAuthModel.objects.create(
            aplicacion=aplicacion, tipo=TipoCliente(cliente.tipo).value, scopes=sorted(cliente.scopes)
        )
        return Credenciales(client_id=aplicacion.client_id, client_secret=secreto or None)
```

`full_clean(validate_unique=False)`: las validaciones de DOT (las *redirect URIs* según su tipo de *grant*, el algoritmo) **además** de las del dominio; la unicidad del `client_id` la decide la base de datos con un *savepoint*, como en todos los repositorios de Gastos (dos registros a la vez pasarían los dos un `SELECT` previo).

### 13.3 Lo que se enchufa en DOT

```python
# oauth/infrastructure/server/scopes_por_cliente.py — cada cliente, solo sus scopes (SCOPES_BACKEND_CLASS, módulo 90)
from oauth2_provider.scopes import SettingsScopes
from oauth2_provider.settings import oauth2_settings

from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth as ClienteOAuthModel


class ScopesPorCliente(SettingsScopes):
    """DOT, por defecto, deja a cualquier cliente pedir cualquier scope de SCOPES. Aquí, solo los suyos."""

    def get_available_scopes(self, application=None, request=None, *args, **kwargs):
        if application is None:  # el documento de discovery: todos los que existen
            return list(oauth2_settings._SCOPES)
        permitidos = ClienteOAuthModel.objects.filter(aplicacion=application).values_list("scopes", flat=True).first()
        return list(permitidos or [])  # una Application sin ClienteOAuth no puede pedir nada

    def get_default_scopes(self, application=None, request=None, *args, **kwargs):
        return []  # sin scopes por defecto: el cliente dice lo que quiere (y el usuario lo ve)
```

```python
# oauth/infrastructure/server/validador_gastos.py — las reglas de Gastos dentro de oauthlib (OAUTH2_VALIDATOR_CLASS, módulo 90)
from oauth2_provider.oauth2_validators import OAuth2Validator


class ValidadorGastos(OAuth2Validator):
    def validate_scopes(self, client_id, scopes, client, request, *args, **kwargs):
        # Sin `scope` no hay token (RFC 6749 §3.3 permite fallar con invalid_scope): un token "para nada" no sirve
        return bool(scopes) and super().validate_scopes(client_id, scopes, client, request, *args, **kwargs)

    def validate_refresh_token(self, refresh_token, client, request, *args, **kwargs):
        valido = super().validate_refresh_token(refresh_token, client, request, *args, **kwargs)
        return valido and request.user.is_active  # una cuenta desactivada ya no renueva tokens

    def get_additional_claims(self):
        """Los claims del usuario. Cada uno sale solo con su scope (`oidc_claim_scope` de DOT: email → "email",
        name… → "profile"), en el ID token y en /userinfo. Sin el argumento `request`, DOT los anuncia además en el
        discovery (claims_supported)."""
        return {
            "email": lambda r: r.user.email,
            # Gastos activa una cuenta al confirmar su email (módulo 35): si está activa, el email es suyo
            "email_verified": lambda r: r.user.is_active,
            "name": lambda r: r.user.get_full_name(),
            "given_name": lambda r: r.user.nombre,
            "family_name": lambda r: r.user.apellidos,
            "locale": lambda r: r.user.idioma,
            "zoneinfo": lambda r: r.user.zona_horaria,
        }
```

```python
# oauth/infrastructure/server/generadores_de_tokens.py — los tokens que emite el servidor: opacos y con prefijo (módulo 90)
#
# django-oauth-toolkit (DOT) implementa los endpoints (authorize, token, revoke, userinfo, discovery, JWKS) sobre
# oauthlib. Lo que es de Gastos se enchufa en sus ajustes (OAUTH2_PROVIDER en config/settings/base.py), y vive en
# esta carpeta:
#   SCOPES_BACKEND_CLASS    ScopesPorCliente: cada cliente, solo los scopes con los que se registró.
#   OAUTH2_VALIDATOR_CLASS  ValidadorGastos: sin scopes por defecto, cuentas desactivadas fuera, claims del usuario.
#   ACCESS/REFRESH_TOKEN_GENERATOR  tokens opacos con prefijo (gst_at_, gst_rt_): este archivo.
import secrets

# Un prefijo dice qué es un token sin consultar nada: los escáneres de secretos (GitHub secret scanning, gitleaks) lo
# reconocen si se filtra en un repositorio o un log, y la API sabe a qué autenticación pasárselo
# (api/authentication/autenticacion_oauth.py).
PREFIJO_ACCESS, PREFIJO_REFRESH = "gst_at_", "gst_rt_"


def generar_access_token(request) -> str:
    return PREFIJO_ACCESS + secrets.token_urlsafe(32)  # 256 bits aleatorios: no se puede adivinar


def generar_refresh_token(request) -> str:
    return PREFIJO_REFRESH + secrets.token_urlsafe(32)
```

Tres piezas en `infrastructure/server/` (lo que `OAUTH2_PROVIDER` nombra por su ruta), cada una por un motivo:

- **`ScopesPorCliente`**: el *backend* de *scopes* de serie (`SettingsScopes`) deja a **cualquier** cliente pedir **cualquier** *scope* de `SCOPES`. Este lee los de cada cliente; una `Application` sin `ClienteOAuth` no puede pedir nada. Sin *scopes* por defecto.
- **`ValidadorGastos`** (el `OAuth2Validator` de DOT, que es el *request validator* de oauthlib): sin *scope* no hay *token*; una cuenta desactivada no renueva; y los *claims* del usuario, cada uno con su *scope* (`email` con `email`, nombre e idioma con `profile`). `email_verified` es `is_active` porque en Gastos una cuenta solo se activa al confirmar el email (módulo 35).
- **Los generadores**: 256 bits aleatorios con prefijo.

### 13.4 Las páginas: *login*, consentimiento y *discovery*

```python
# oauth/infrastructure/web/views/iniciar_sesion_view.py — el login del authorization server (módulo 90)
#
# Las pantallas del authorization server son páginas de Django (server-side), no de la SPA: quien pide un token es
# OTRA aplicación, y la contraseña solo se escribe en una página del propio Gastos (como en Google o en Auth0
# Universal Login). Si la escribiera en la aplicación cliente, esta la vería: eso es justo lo que OAuth evita.
from django.contrib.auth import views as auth_views
from rest_framework.throttling import ScopedRateThrottle


class IniciarSesionView(auth_views.LoginView):
    template_name = "oauth/login.html"
    redirect_authenticated_user = True
    throttle_scope = "login"  # el mismo límite (y el mismo contador por IP) que el login de la API: 5/min

    def post(self, request, *args, **kwargs):
        if not ScopedRateThrottle().allow_request(request, self):
            contexto = self.get_context_data(form=self.get_form(), demasiados_intentos=True)
            return self.render_to_response(contexto, status=429)
        return super().post(request, *args, **kwargs)
```

```python
# oauth/infrastructure/web/views/autorizar_view.py — /authorize: la pantalla de consentimiento (módulo 90)
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from oauth2_provider.models import get_application_model
from oauth2_provider.settings import oauth2_settings
from oauth2_provider.views import AuthorizationView

# Lo que la URL de /authorize no puede decidir, o que ya se ha cumplido al volver del login
NO_VUELVEN_AL_AUTHORIZE = ("approval_prompt", "prompt", "max_age")


class AutorizarView(AuthorizationView):
    """El endpoint /authorize de django-oauth-toolkit, con la plantilla de Gastos y dos reglas más:

    - Volver a pedir la contraseña cuando el cliente lo pide (`prompt=login`) o cuando la autenticación del navegador
      es más antigua de lo que admite (`max_age`): OIDC Core dice que el servidor DEBE hacerlo (§3.1.2.3 para
      `prompt=login`, §3.1.2.1 para `max_age`), no solo contarlo en `auth_time`. Antes se cierra la sesión: el login
      de Gastos devuelve aquí, sin preguntar, a quien ya la tiene (redirect_authenticated_user).
    - El consentimiento lo decide el servidor, no la URL.
    """

    template_name = "oauth/autorizar.html"

    def get(self, request, *args, **kwargs):
        # DOT lee `approval_prompt` de la URL ("auto": sin pantalla si ya hay un token vivo con esos scopes). Quien
        # hace la URL no decide si se pregunta: se quita y manda REQUEST_APPROVAL_PROMPT ("force": siempre)
        if "approval_prompt" in request.GET:
            request.GET = request.GET.copy()
            del request.GET["approval_prompt"]
        if (respuesta := self.reautenticacion(request)) is not None:
            return respuesta
        return super().get(request, *args, **kwargs)

    def handle_no_permission(self):
        """Sin sesión: al login, y a la vuelta, sin `prompt` ni `max_age` (la autenticación será la de ahora). Con
        `prompt=none` (el cliente no quiere pantallas), el error `login_required` en su redirect URI."""
        prompt = set(self.request.GET.get("prompt", "").split())
        if "none" in prompt:
            return self.error_oidc(self.request, "login_required")
        if "create" in prompt:  # Gastos no lo anuncia (prompt_values_supported): lo que haga DOT
            return super().handle_no_permission()
        return self.volver_a_entrar(self.request)

    def autenticado_en(self, request) -> datetime | None:
        """Cuándo demostró quién es la sesión de este navegador: el `auth_time` de su ID token."""
        return request.user.last_login

    def reautenticacion(self, request):
        """None si la sesión vale para esta petición; si no, la respuesta: al login (sin la sesión de ahora) o, con
        `prompt=none`, un error en la redirect URI del cliente."""
        prompt = set(request.GET.get("prompt", "").split())
        max_age = request.GET.get("max_age")
        if max_age is not None and not max_age.isdigit():
            return self.error_oidc(request, "invalid_request")  # un número de segundos (≥ 0), nada más
        autenticado_en = self.autenticado_en(request)
        caducada = max_age is not None and (
            autenticado_en is None or (timezone.now() - autenticado_en).total_seconds() > int(max_age)
        )
        if "none" in prompt:
            # Sin pantallas no se puede volver a entrar (login_required) ni consentir: Gastos pregunta siempre
            # (REQUEST_APPROVAL_PROMPT), así que una sesión válida tampoco basta (consent_required)
            return self.error_oidc(request, "login_required" if caducada else "consent_required")
        if "login" in prompt or caducada:
            return self.volver_a_entrar(request)
        return None

    def volver_a_entrar(self, request):
        """Cierra la sesión de este navegador (si no, el login lo devolvería aquí sin pedir nada) y manda al login.
        Al volver, la misma petición sin `prompt` ni `max_age`: la autenticación que piden ya es la de ahora."""
        logout(request)
        consulta = [
            (k, v) for k, v in parse_qsl(request.META.get("QUERY_STRING", "")) if k not in NO_VUELVEN_AL_AUTHORIZE
        ]
        return redirect_to_login(f"{request.path}?{urlencode(consulta)}", self.get_login_url())

    def error_oidc(self, request, error: str):
        """El error, en la redirect URI del cliente (OIDC Core §3.1.2.6). Solo si el cliente existe y esa redirect URI
        es suya: si no, aquí, sin redirigir (un error mandado a una URI cualquiera sería un open redirect)."""
        aplicacion = get_application_model().objects.filter(client_id=request.GET.get("client_id", "")).first()
        redirect_uri = request.GET.get("redirect_uri", "")
        if aplicacion is None or not redirect_uri or not aplicacion.redirect_uri_allowed(redirect_uri):
            fallo = {
                "error": "invalid_request",
                "description": _("La aplicación o su dirección de vuelta no es válida."),
            }
            return self.render_to_response({"error": fallo}, status=400)
        parametros = {"error": error} | ({"state": request.GET["state"]} if request.GET.get("state") else {})
        separador = "&" if "?" in redirect_uri else "?"
        return self.redirect(redirect_uri + separador + urlencode(parametros), aplicacion)

    def redirect(self, redirect_to, application):
        """La vuelta al cliente lleva siempre `iss` (RFC 9207 §2): DOT 3.4 lo pone en las respuestas con code, pero
        no en las de error (access_denied, invalid_scope…), y un cliente que lo comprueba las rechazaría."""
        partes = urlsplit(redirect_to)
        parametros = parse_qsl(partes.query)
        if not any(clave == "iss" for clave, _ in parametros):
            parametros.append(("iss", oauth2_settings.oidc_issuer(self.request)))
            redirect_to = urlunsplit(partes._replace(query=urlencode(parametros)))
        return super().redirect(redirect_to, application)
```

```python
# oauth/infrastructure/web/views/cerrar_sesion_view.py — "¿No eres tú?" en el authorization server (módulo 90)
from django.contrib.auth import views as auth_views


class CerrarSesionView(auth_views.LogoutView):
    """ "¿No eres tú?" en la pantalla de consentimiento: cierra la sesión del authorization server (solo esa: la
    de la SPA es otra) y vuelve al login con la misma petición de autorización."""

    def get_success_url(self):
        return self.get_redirect_url() or "/"
```

```python
# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulo 90)
import json

from oauth2_provider.views import ConnectDiscoveryInfoView


class DescubrimientoView(ConnectDiscoveryInfoView):
    """/.well-known/openid-configuration de django-oauth-toolkit, con dos retoques:

    - Solo RS256: DOT anuncia también HS256, y Gastos firma todos sus ID tokens con RS256. Anunciar lo que no se usa
      invita a un cliente a aceptarlo.
    - El revocation_endpoint (RFC 7009, un metadato del RFC 8414 que OIDC Discovery admite): sin él, un cliente no
      sabe dónde revocar sus tokens al cerrar sesión.
    """

    def get(self, request, *args, **kwargs):
        respuesta = super().get(request, *args, **kwargs)
        datos = json.loads(respuesta.content)
        datos["id_token_signing_alg_values_supported"] = ["RS256"]
        datos["revocation_endpoint"] = self._get_endpoint_url(request, "revoke-token", required=True)
        respuesta.content = json.dumps(datos)
        return respuesta
```

```python
# oauth/infrastructure/web/urls.py — el authorization server, en /api/oauth/ (módulo 90)
#
# Bajo /api/ porque en producción la SPA (Vercel) reenvía /api/* a Django: así el emisor (issuer) es el dominio de la
# app (https://gastos.tudominio.com/api/oauth), como las cookies de sesión de estas páginas.
# Solo los endpoints que usamos (los de django-oauth-toolkit se montan uno a uno): ni el registro dinámico de
# clientes, ni sus pantallas de gestión de aplicaciones, ni el device flow, ni el logout iniciado por el cliente.
from django.urls import path, re_path
from oauth2_provider import views as dot

from oauth.infrastructure.web.views.autorizar_view import AutorizarView
from oauth.infrastructure.web.views.cerrar_sesion_view import CerrarSesionView
from oauth.infrastructure.web.views.descubrimiento_view import DescubrimientoView
from oauth.infrastructure.web.views.iniciar_sesion_view import IniciarSesionView

app_name = "oauth2_provider"  # django-oauth-toolkit resuelve sus URLs (discovery) con este namespace

urlpatterns = [
    path("login/", IniciarSesionView.as_view(), name="login"),
    path("salir/", CerrarSesionView.as_view(), name="salir"),
    path("authorize/", AutorizarView.as_view(), name="authorize"),
    path("token/", dot.TokenView.as_view(), name="token"),
    path("revoke_token/", dot.RevokeTokenView.as_view(), name="revoke-token"),
    path("userinfo/", dot.UserInfoView.as_view(), name="user-info"),
    re_path(
        r"^\.well-known/openid-configuration$",
        DescubrimientoView.as_view(),
        name="oidc-connect-discovery-info",
    ),
    path(".well-known/jwks.json", dot.JwksInfoView.as_view(), name="jwks-info"),
]
```

- **`IniciarSesionView`** es el `LoginView` de Django con el **mismo límite de intentos que el *login* de la API** (`ScopedRateThrottle` con el *scope* `login`: 5 por minuto y por IP, y el mismo contador): son dos puertas a la misma contraseña.
- **`AutorizarView`** es el `/authorize` de DOT con nuestra plantilla y lo que OIDC pide a un *authorization server* y DOT 3.4.1 no cubre del todo:
  - **Volver a autenticar cuando el cliente lo pide**: con `prompt=login`, siempre; con `max_age`, si la autenticación de este navegador es más antigua que eso. OIDC Core dice que el servidor DEBE hacerlo (§3.1.2.3 para `prompt=login`, §3.1.2.1 para `max_age`): un `auth_time` viejo en el ID token solo protege a un cliente que lo mire. DOT, con `prompt=login`, manda al login; pero nuestro login devuelve sin preguntar a quien ya tiene sesión (`redirect_authenticated_user`), así que primero se cierra la sesión del navegador. A la vuelta, la misma petición **sin** `prompt` ni `max_age`: lo que pedían ya es la autenticación de ahora (y con `max_age=0` no habría forma de salir del login). "La autenticación de este navegador" se mide con `last_login` (`autenticado_en()`), el mismo valor que django-oauth-toolkit pone en el `auth_time` del ID token: lo que el servidor exige y lo que el ID token dice son la misma hora.
  - **Límite conocido, que resuelve el módulo 92**: `last_login` no es solo de este navegador. Lo cambia cualquier *login* de la persona, también el de la SPA (simplejwt, `UPDATE_LAST_LOGIN`) y desde cualquier dispositivo. Así, una sesión del *authorization server* de hace diez días pasaría `max_age=300` si la persona acaba de entrar en la SPA, y el `auth_time` del ID token diría esa hora reciente. En el 92, la sesión del *authorization server* guarda su propia autenticación (cuándo y con qué factores, `amr` y `acr`), que viaja con el *code* hasta el ID token: `max_age` y `auth_time` miden entonces exactamente la de esta sesión.
  - **`prompt=none`**: el cliente no quiere pantallas. Sin sesión (o con una demasiado antigua para su `max_age`), `login_required`; con sesión, `consent_required`, porque Gastos pregunta siempre. El error va a la *redirect URI* solo si el cliente existe y esa URI es suya: si no, sería un *open redirect*.
  - **El consentimiento lo decide el servidor**: DOT lee `approval_prompt` **de la URL**, y con `auto` daría un *code* sin pantalla si el usuario ya tiene un *access token* vivo de ese cliente con esos *scopes*. La URL la escribe el cliente, o cualquiera que se la mande a la víctima: `approval_prompt` se quita y manda `REQUEST_APPROVAL_PROMPT = "force"`.
  - **`iss` en todas las vueltas**: DOT 3.4.1 lo añade a la vuelta con *code*, pero no a la de error (`access_denied`, `invalid_scope`…); el RFC 9207 lo pide en todas, y un cliente que lo comprueba (el nuestro) rechazaría el error por no traerlo.
- **`DescubrimientoView`**: solo RS256 y el `revocation_endpoint`.
- **`CerrarSesionView`**: el "¿No eres tú?" de la pantalla de consentimiento.
- Las rutas se montan **una a una**: ni las pantallas de gestión de aplicaciones de DOT, ni el registro dinámico, ni el *logout* iniciado por el cliente. Lo que no está montado no se puede atacar.

Las plantillas, junto a sus vistas en `infrastructure/web/templates/`, con el estilo mínimo de la app (el azul de su tema de Material, claro y oscuro) y todos los textos con `{% translate %}`:

```html
{# backend/oauth/infrastructure/web/templates/oauth/base.html #}
{% load i18n %}<!doctype html>
<html lang="{{ LANGUAGE_CODE|default:'es' }}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block titulo %}Gastos{% endblock %}</title>
  {# El estilo mínimo de la app (el azul de su tema de Material), sin depender de la SPA ni de una CDN #}
  <style>
    :root { color-scheme: light dark; --primario: #005cbb; --fondo: #f9f9ff; --tarjeta: #fff; --texto: #1a1b20;
            --suave: #44474e; --borde: #c4c6d0; --error: #ba1a1a; }
    @media (prefers-color-scheme: dark) {
      :root { --primario: #abc7ff; --fondo: #111318; --tarjeta: #1d2024; --texto: #e2e2e9; --suave: #c4c6d0;
              --borde: #44474e; --error: #ffb4ab; }
    }
    body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 16px; box-sizing: border-box;
           font-family: Roboto, system-ui, sans-serif; background: var(--fondo); color: var(--texto); }
    main { width: 100%; max-width: 400px; background: var(--tarjeta); border: 1px solid var(--borde);
           border-radius: 16px; padding: 24px; box-sizing: border-box; }
    h1 { font-size: 22px; font-weight: 500; margin: 0 0 16px; }
    p, li { font-size: 14px; line-height: 1.5; }
    .suave { color: var(--suave); }
    .error { color: var(--error); }
    label { display: block; font-size: 14px; margin: 12px 0 4px; }
    input[type=email], input[type=password] { width: 100%; box-sizing: border-box; padding: 12px;
           border: 1px solid var(--borde); border-radius: 4px; font-size: 16px; background: transparent; color: inherit; }
    .acciones { display: flex; gap: 8px; justify-content: flex-end; margin-top: 24px; }
    button { border: 0; border-radius: 20px; padding: 10px 24px; font-size: 14px; font-weight: 500; cursor: pointer; }
    .principal { background: var(--primario); color: var(--fondo); }
    .secundario { background: transparent; color: var(--primario); }
    .enlace { background: none; border: 0; padding: 0; color: var(--primario); font-size: 14px; text-decoration: underline; }
  </style>
</head>
<body>
  <main>{% block contenido %}{% endblock %}</main>
</body>
</html>
```

```html
{# backend/oauth/infrastructure/web/templates/oauth/login.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Entrar en Gastos" %}{% endblock %}
{% block contenido %}
  <h1>{% translate "Entrar en Gastos" %}</h1>
  <p class="suave">{% translate "Una aplicación te pide acceso a tu cuenta de Gastos. Entra para ver qué te pide." %}</p>
  <form method="post">
    {% csrf_token %}
    <input type="hidden" name="next" value="{{ next }}">
    <label for="id_username">{% translate "Email" %}</label>
    <input type="email" name="username" id="id_username" autocomplete="username" required autofocus value="{{ form.username.value|default:'' }}">
    <label for="id_password">{% translate "Contraseña" %}</label>
    <input type="password" name="password" id="id_password" autocomplete="current-password" required>
    {% if demasiados_intentos %}
      <p class="error" role="alert">{% translate "Demasiados intentos. Espera un minuto y vuelve a probar." %}</p>
    {% elif form.errors %}
      <p class="error" role="alert">{% translate "Email o contraseña incorrectos." %}</p>
    {% endif %}
    <div class="acciones"><button type="submit" class="principal">{% translate "Entrar" %}</button></div>
  </form>
{% endblock %}
```

```html
{# backend/oauth/infrastructure/web/templates/oauth/autorizar.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Dar acceso a una aplicación" %}{% endblock %}
{% block contenido %}
  {% if error %}
    {# Cliente o redirect URI no válidos: NO se redirige a ningún sitio (podría ser la web de un atacante) #}
    <h1>{% translate "Esta petición no es válida" %}</h1>
    <p>{{ error.description }}</p>
    <p class="suave">{% translate "Cierra esta ventana y vuelve a la aplicación." %} ({{ error.error }})</p>
  {% else %}
    <h1>{% blocktranslate with nombre=application.name %}«{{ nombre }}» quiere acceder a tu cuenta{% endblocktranslate %}</h1>
    <p class="suave">{% blocktranslate with email=user.email %}Has entrado como {{ email }}.{% endblocktranslate %}</p>
    <p>{% translate "Podrá, en tu nombre:" %}</p>
    <ul>{% for descripcion in scopes_descriptions %}<li>{{ descripcion }}</li>{% endfor %}</ul>
    <p class="suave">{% translate "En cada hogar, nunca más de lo que te permite tu rol. Puedes retirarle el acceso cuando quieras." %}</p>
    <form method="post" id="autorizar">
      {% csrf_token %}
      {% for campo in form %}{% if campo.is_hidden %}{{ campo }}{% endif %}{% endfor %}
      {{ form.non_field_errors }}
      <div class="acciones">
        <button type="submit" class="secundario">{% translate "Cancelar" %}</button>
        <button type="submit" class="principal" name="allow" value="on">{% translate "Permitir" %}</button>
      </div>
    </form>
    <form method="post" action="{% url 'oauth2_provider:salir' %}">
      {% csrf_token %}
      <input type="hidden" name="next" value="{% url 'oauth2_provider:login' %}?next={{ request.get_full_path|urlencode }}">
      <p class="suave">{% translate "¿No eres tú?" %} <button type="submit" class="enlace">{% translate "Entra con otra cuenta" %}</button></p>
    </form>
  {% endif %}
{% endblock %}
```

La pantalla de consentimiento dice **quién** pide (el nombre registrado), **qué** (cada *scope* en una frase), **como quién** ("Has entrado como…", con un enlace para cambiar de cuenta) y que se puede retirar. Si el cliente o la *redirect URI* no son válidos, enseña el error **en Gastos** y no redirige a ningún sitio. Los campos ocultos llevan la petición entre el GET y el POST; DOT vuelve a validar el POST entero (`test_cambiar_el_scope_en_el_formulario_no_sirve`).

> 🔎 **Comprobado** con DOT 3.4.1: con `prompt=none` y la sesión abierta, su validación llama a `validate_silent_login()` del validador, que DOT no implementa (`NotImplementedError`: un 500). Por eso `AutorizarView` responde a `prompt=none` antes de llegar ahí.

> 🔎 **Comprobado** con Chromium (E2E): estas páginas usan la `Referrer-Policy` de Django (`same-origin`). Con `<meta name="referrer" content="no-referrer">`, el navegador manda `Origin: null` en el POST del formulario y la protección CSRF de Django lo rechaza (403 "Origin checking failed - null does not match any trusted origins").

## 14. La API como *resource server*

### 14.1 La autenticación OAuth y los *scopes*

Lo que la app `oauth` ofrece a las demás APIs, cada pieza en su carpeta de `infrastructure/api/`:

```python
# oauth/infrastructure/api/authentication/autenticacion_oauth.py — la API de Gastos como resource server (módulo 90)
#
# Es lo que las APIs de las demás apps usan (contrato de import-linter), siempre a través de AceptaOAuth: una view
# acepta tokens de aplicaciones solo si lo dice (`AceptaOAuth` y sus `scopes_por_accion`). Las demás (cuenta,
# contraseñas, backoffice) ni los miran: un token OAuth allí es un Bearer que JWTAuthentication no entiende → 401.
from django.contrib.auth.models import AnonymousUser
from oauth2_provider.oauth2_backends import get_oauthlib_core
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from core.domain.vo.delegacion import Delegacion
from oauth.domain.services.scopes import techo
from oauth.infrastructure.api.authentication.token_no_valido_exception import TokenNoValidoException
from oauth.infrastructure.server.generadores_de_tokens import PREFIJO_ACCESS


class AutenticacionOAuth(BaseAuthentication):
    """Un access token de Gastos (`Authorization: Bearer gst_at_…`): opaco, se busca en la base de datos.

    Devuelve (usuario, Delegacion). Un token de un servicio (client credentials) no tiene usuario: AnonymousUser, y
    las views de los usuarios lo rechazan (IsAuthenticated) con un 403.
    """

    def authenticate(self, request):
        partes = get_authorization_header(request).split()
        if len(partes) != 2 or partes[0].lower() != b"bearer" or not partes[1].startswith(PREFIJO_ACCESS.encode()):
            return None  # no es nuestro: que lo intente la siguiente (el JWT de la SPA)
        valido, r = get_oauthlib_core().verify_request(request, scopes=[])  # existe, no caducado, no revocado
        if not valido:
            raise TokenNoValidoException()
        token = r.access_token
        if token.user is not None and not token.user.is_active:
            raise TokenNoValidoException()
        scopes = frozenset(token.scope.split())
        delegacion = Delegacion(cliente_id=token.application.client_id, scopes=scopes, techo=techo(scopes))
        return (token.user or AnonymousUser(), delegacion)

    def authenticate_header(self, request):
        # RFC 6750 §3: el 401 dice al cliente qué ha fallado (DRF usa el del primer authenticator de la view)
        return 'Bearer realm="api", error="invalid_token"' if _bearer_nuestro(request) else 'Bearer realm="api"'


def _bearer_nuestro(request) -> bool:
    return PREFIJO_ACCESS.encode() in get_authorization_header(request)
```

```python
# oauth/infrastructure/api/authentication/token_no_valido_exception.py — 401 de un token OAuth que no vale (módulo 90)
from rest_framework import exceptions


class TokenNoValidoException(exceptions.AuthenticationFailed):
    default_detail = "El token de acceso no es válido, ha caducado o se ha revocado."
```

```python
# oauth/infrastructure/api/permissions/scope_requerido.py — el scope que pide cada acción (módulo 90)
from rest_framework.permissions import BasePermission

from core.domain.vo.delegacion import Delegacion
from oauth.infrastructure.api.permissions.scope_insuficiente_exception import ScopeInsuficienteException


class ScopeRequerido(BasePermission):
    """Con un token OAuth, la acción tiene que estar en `scopes_por_accion` y el token, tener ese scope. Lo que no
    aparece no se delega (cerrado por defecto). Sin token OAuth (la SPA, con su JWT), no hay nada que mirar."""

    def has_permission(self, request, view):
        if not isinstance(request.auth, Delegacion):
            return True
        requerido = getattr(view, "scopes_por_accion", {}).get(getattr(view, "action", None))
        if requerido is None or not request.auth.permite(requerido):
            raise ScopeInsuficienteException(requerido)
        return True
```

```python
# oauth/infrastructure/api/permissions/scope_insuficiente_exception.py — 403 de un token sin el scope (módulo 90)
from rest_framework import exceptions


class ScopeInsuficienteException(exceptions.PermissionDenied):
    """403 con el WWW-Authenticate del RFC 6750 §3.1: el cliente sabe qué scope tiene que pedir."""

    def __init__(self, scope: str | None):
        if scope:
            super().__init__(f"Este token no tiene el scope «{scope}».")
            self.auth_header = f'Bearer realm="api", error="insufficient_scope", scope="{scope}"'
        else:
            super().__init__("Esta acción no se puede hacer con el token de una aplicación.")
            self.auth_header = 'Bearer realm="api", error="insufficient_scope"'
```

```python
# oauth/infrastructure/api/permissions/es_servicio.py — solo un servicio: client credentials (módulo 90)
from rest_framework.permissions import BasePermission

from core.domain.vo.delegacion import Delegacion


class EsServicio(BasePermission):
    """Solo un token de servicio (client credentials): una Delegacion sin usuario."""

    def has_permission(self, request, view):
        return isinstance(request.auth, Delegacion) and not request.user.is_authenticated
```

```python
# oauth/infrastructure/api/views/acepta_oauth.py — una view que acepta, ADEMÁS del JWT de la SPA, tokens OAuth (módulo 90)
from oauth.infrastructure.api.authentication.autenticacion_oauth import AutenticacionOAuth
from oauth.infrastructure.api.permissions.scope_requerido import ScopeRequerido


# Mixin para las views (ViewSet o APIView) que aceptan, ADEMÁS del JWT de la SPA, tokens de aplicaciones.
# `scopes_por_accion`: {acción: scope}; en un APIView, la acción es None. El rol en el hogar se sigue comprobando igual
# (RolEnHogar y el use case), con el Actor limitado por los scopes (actor_de, en hogares).
# (Un comentario y no un docstring: el docstring de una view, y el de sus mixins, acaba en OpenAPI.)
class AceptaOAuth:
    scopes_por_accion: dict = {}

    def get_authenticators(self):
        return [AutenticacionOAuth(), *super().get_authenticators()]  # primero: los Bearer gst_at_ son suyos

    def get_permissions(self):
        return [ScopeRequerido(), *super().get_permissions()]  # el scope, antes de mirar el hogar
```

```python
# oauth/infrastructure/api/schema/esquema_oauth.py — el security scheme oauth2 en OpenAPI (módulo 90)
#
# drf-spectacular registra la extensión al importar este módulo: lo importa OauthConfig.ready() (apps.py).
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from oauth2_provider.settings import oauth2_settings

from oauth.infrastructure.api.authentication.autenticacion_oauth import AutenticacionOAuth


class EsquemaOAuth(OpenApiAuthenticationExtension):
    """OpenAPI: el security scheme oauth2 (con sus flujos y scopes) y, en cada operación, el scope que pide."""

    target_class = AutenticacionOAuth
    name = "oauth2"

    def get_security_definition(self, auto_schema):
        scopes = {s: str(d) for s, d in oauth2_settings.SCOPES.items()}
        return {
            "type": "oauth2",
            "flows": {
                "authorizationCode": {
                    "authorizationUrl": "/api/oauth/authorize/",
                    "tokenUrl": "/api/oauth/token/",
                    "refreshUrl": "/api/oauth/token/",
                    "scopes": scopes,
                },
                "clientCredentials": {"tokenUrl": "/api/oauth/token/", "scopes": scopes},
            },
        }

    def get_security_requirement(self, auto_schema):
        scope = getattr(auto_schema.view, "scopes_por_accion", {}).get(getattr(auto_schema.view, "action", None))
        return {self.name: [scope]} if scope else None
```

```python
# backend/oauth/apps.py
from django.apps import AppConfig


class OauthConfig(AppConfig):
    name = "oauth"
    verbose_name = "OAuth 2.1 y OpenID Connect"

    def ready(self):
        # La extensión de drf-spectacular que documenta el security scheme oauth2 se registra al importarla
        from .infrastructure.api.schema import esquema_oauth  # noqa: F401
```

- **`AutenticacionOAuth`** solo mira los `Bearer gst_at_…`: si no es suyo, devuelve `None` y lo intenta `JWTAuthentication` (el JWT de la SPA). Si es suyo, lo valida DOT (existe, no ha caducado, no se ha revocado) y deja en `request.auth` una **`Delegacion`**, no el modelo de DOT: las vistas no conocen django-oauth-toolkit.
- **`ScopeRequerido`** es cerrado por defecto: con un *token* OAuth, una acción que no esté en `scopes_por_accion` es 403. Y responde como pide el RFC 6750 §3.1: `WWW-Authenticate: Bearer error="insufficient_scope", scope="gastos:escribir"`, para que el cliente sepa qué pedir.
- **`AceptaOAuth`** es lo único que una vista tiene que poner (un comentario y no un *docstring*: el de un *mixin* acaba en la descripción OpenAPI de la vista).
- **`EsquemaOAuth`** documenta en OpenAPI el *security scheme* y, en cada operación, el *scope* que pide. Una extensión de drf-spectacular se registra al importarla: lo hace `OauthConfig.ready()`.
- Las dos excepciones son de la API, no del dominio: viven junto a su *adapter* (`TokenNoValidoException`, `ScopeInsuficienteException`), y el *exception handler* de siempre las convierte en el error de la API. El atributo `auth_header` es una convención de DRF: su `exception_handler` copia `exc.auth_header` a la cabecera `WWW-Authenticate` de cualquier `APIException` (es lo que usa para los 401), y `manejador_errores` (módulo 38) conserva las cabeceras de esa respuesta.

### 14.2 El `Actor`, limitado por los *scopes*

```diff
diff --git a/backend/hogares/infrastructure/api/base/actor_de.py b/backend/hogares/infrastructure/api/base/actor_de.py
--- /dev/null
+++ b/backend/hogares/infrastructure/api/base/actor_de.py
@@ -0,0 +1,15 @@
+# hogares/infrastructure/api/base/actor_de.py — quién pide el use case, en el hogar de la URL (módulos 87, 88 y 90)
+#
+# El ÚNICO sitio de la API que construye el Actor de una petición: así nadie se salta el límite de los scopes.
+from core.domain.enums.rol import Rol
+from core.domain.vo.actor import Actor
+from core.domain.vo.delegacion import Delegacion
+
+
+def actor_de(request, rol: str) -> Actor:
+    """Quién pide el use case: el usuario con su rol en el hogar. Si la petición la hace una aplicación con un token
+    OAuth (módulo 90), lo que pueda hacer está además limitado por sus scopes: la intersección de los dos."""
+    actor = Actor(usuario_id=request.user.pk, rol=Rol(rol))
+    if isinstance(request.auth, Delegacion):
+        return actor.limitado_a(request.auth.techo)
+    return actor
diff --git a/backend/hogares/infrastructure/api/base/del_hogar_viewset.py b/backend/hogares/infrastructure/api/base/del_hogar_viewset.py
--- a/backend/hogares/infrastructure/api/base/del_hogar_viewset.py
+++ b/backend/hogares/infrastructure/api/base/del_hogar_viewset.py
@@ -1,3 +1,3 @@
-# hogares/infrastructure/api/base/del_hogar_viewset.py — la base de los recursos anidados en /hogares/{h}/… (módulos 33, 36, 87 y 88)
+# hogares/infrastructure/api/base/del_hogar_viewset.py — la base de los recursos anidados en /hogares/{h}/… (módulos 33, 36, 87, 88 y 90)
 #
 # Es una de las piezas de hogares que las APIs de las demás apps SÍ pueden importar (contrato de import-linter).
@@ -5,6 +5,4 @@ from rest_framework import viewsets
 from rest_framework.permissions import IsAuthenticated
 
-from core.domain.enums.rol import Rol
-from core.domain.vo.actor import Actor
 from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
 from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
@@ -31,6 +29,4 @@ class DelHogarViewSet(HogarDesdeUrlMixin, viewsets.ModelViewSet):
         serializer.save(hogar=self.hogar)
 
-    @property
-    def actor(self) -> Actor:
-        """Quién pide el use case (módulo 87): el usuario y su rol en ESTE hogar (la membresía ya resuelta)."""
-        return Actor(usuario_id=self.request.user.pk, rol=Rol(self.membresia.rol))
+    # El `actor` (quién pide el use case) lo da HogarDesdeUrlMixin: así lo tienen también las vistas que no son
+    # ViewSet, y RolEnHogar mira el mismo rol que exigirá el use case (módulo 90).
diff --git a/backend/hogares/infrastructure/api/base/hogar_desde_url_mixin.py b/backend/hogares/infrastructure/api/base/hogar_desde_url_mixin.py
--- a/backend/hogares/infrastructure/api/base/hogar_desde_url_mixin.py
+++ b/backend/hogares/infrastructure/api/base/hogar_desde_url_mixin.py
@@ -1,7 +1,9 @@
-# hogares/infrastructure/api/base/hogar_desde_url_mixin.py — el hogar de la URL y la membresía de quien pide (módulos 36 y 88)
+# hogares/infrastructure/api/base/hogar_desde_url_mixin.py — el hogar de la URL y la membresía de quien pide (módulos 36, 88 y 90)
 from functools import cached_property
 
 from rest_framework.exceptions import NotFound
 
+from core.domain.vo.actor import Actor
+from hogares.infrastructure.api.base.actor_de import actor_de
 from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel
 
@@ -31,4 +33,10 @@ class HogarDesdeUrlMixin:
         return self.membresia.hogar
 
+    @property
+    def actor(self) -> Actor:
+        """Quién pide el use case (módulos 87 y 90): el usuario y su rol en ESTE hogar (la membresía ya resuelta),
+        limitado por los scopes si llega con un token OAuth."""
+        return actor_de(self.request, self.membresia.rol)
+
     def es_esquema(self) -> bool:
         """True mientras drf-spectacular genera el esquema (no hay usuario real)."""
diff --git a/backend/hogares/infrastructure/api/base/rol_en_hogar.py b/backend/hogares/infrastructure/api/base/rol_en_hogar.py
--- a/backend/hogares/infrastructure/api/base/rol_en_hogar.py
+++ b/backend/hogares/infrastructure/api/base/rol_en_hogar.py
@@ -1,9 +1,8 @@
-# hogares/infrastructure/api/base/rol_en_hogar.py — el rol mínimo de cada acción, en el hogar de la URL (módulos 36 y 88)
+# hogares/infrastructure/api/base/rol_en_hogar.py — el rol mínimo de cada acción, en el hogar de la URL (módulos 36, 88 y 90)
 from rest_framework.permissions import BasePermission
 
+from core.domain.enums.rol import Rol
 from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel
 
-NIVEL = {MembresiaModel.Rol.LECTOR: 0, MembresiaModel.Rol.MIEMBRO: 1, MembresiaModel.Rol.ADMIN: 2}
-
 ROLES_POR_METODO = {
     "GET": MembresiaModel.Rol.LECTOR,
@@ -28,3 +27,3 @@ class RolEnHogar(BasePermission):
             view, "roles_por_metodo", ROLES_POR_METODO
         ).get(request.method, MembresiaModel.Rol.ADMIN)
-        return NIVEL[view.membresia.rol] >= NIVEL[requerido]
+        return view.actor.rol.nivel >= Rol(requerido).nivel  # el rol del Actor: con un token OAuth, ya limitado
```

`actor_de()` (`hogares/infrastructure/api/base/actor_de.py`) es el **único** sitio donde se construye el `Actor` de una petición de un hogar: con un *token* OAuth, limitado. `RolEnHogar` (el 403 rápido, antes de validar) mira el rol **del `Actor`**, así que el límite vale igual en la vista y en el *use case*. `HogarDesdeUrlMixin.actor` lo da a todas las vistas de un hogar, también a las que no son *ViewSet* (el *dashboard*).

### 14.3 Las vistas que se delegan

```diff
diff --git a/backend/finanzas/infrastructure/api/v1/views/categoria_viewset.py b/backend/finanzas/infrastructure/api/v1/views/categoria_viewset.py
--- a/backend/finanzas/infrastructure/api/v1/views/categoria_viewset.py
+++ b/backend/finanzas/infrastructure/api/v1/views/categoria_viewset.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/api/v1/views/categoria_viewset.py — adapter de entrada HTTP (módulos 33-38, 87 y 88)
+# finanzas/infrastructure/api/v1/views/categoria_viewset.py — adapter de entrada HTTP (módulos 33-38, 87, 88 y 90)
 #
 # Una view hace tres cosas: traduce la request (serializer o query params → InputDTO), llama al use case que le da
@@ -32,10 +32,13 @@ from finanzas.infrastructure.api.v1.serializers.reordenar_serializer import Reor
 from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
 from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
+from oauth.domain.enums.scope import Scope
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
-class CategoriaViewSet(DelHogarViewSet):
+class CategoriaViewSet(AceptaOAuth, DelHogarViewSet):
     modelo = CategoriaModel
     serializer_class = CategoriaSerializer
     pagination_class = None
+    scopes_por_accion = {"list": Scope.GASTOS_LEER}  # módulo 90
     roles_por_accion = roles_de(CrearCategoriaUseCase, ModificarCategoriaUseCase, EliminarCategoriaUseCase)
 
diff --git a/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py b/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
--- a/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
+++ b/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/api/v1/views/cuenta_viewset.py — adapter de entrada HTTP (módulos 33-38, 87 y 88)
+# finanzas/infrastructure/api/v1/views/cuenta_viewset.py — adapter de entrada HTTP (módulos 33-38, 87, 88 y 90)
 from rest_framework.response import Response
 
@@ -12,4 +12,6 @@ from finanzas.infrastructure.database.models.cuenta_model import Cuenta as Cuent
 from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
 from hogares.models import Membresia
+from oauth.domain.enums.scope import Scope
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
@@ -18,5 +20,5 @@ from hogares.models import Membresia
 # como cualquier otro recurso: use cases de consulta.
 # (Un comentario y no un docstring: el docstring de una view es la descripción del endpoint en OpenAPI.)
-class CuentaViewSet(DelHogarViewSet):
+class CuentaViewSet(AceptaOAuth, DelHogarViewSet):
     modelo = CuentaModel
     serializer_class = CuentaSerializer
@@ -29,4 +31,5 @@ class CuentaViewSet(DelHogarViewSet):
         "DELETE": Membresia.Rol.ADMIN,
     }
+    scopes_por_accion = {"list": Scope.GASTOS_LEER}  # módulo 90: una aplicación ve las cuentas (para apuntar en ellas)
 
     def _leer(self, cuenta_id: int):
diff --git a/backend/finanzas/infrastructure/api/v1/views/dashboard_view.py b/backend/finanzas/infrastructure/api/v1/views/dashboard_view.py
--- a/backend/finanzas/infrastructure/api/v1/views/dashboard_view.py
+++ b/backend/finanzas/infrastructure/api/v1/views/dashboard_view.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/api/v1/views/dashboard_view.py — adapter de entrada HTTP (módulos 23, 77, 87 y 88)
+# finanzas/infrastructure/api/v1/views/dashboard_view.py — adapter de entrada HTTP (módulos 23, 77, 87, 88 y 90)
 from zoneinfo import ZoneInfo
 
@@ -9,6 +9,4 @@ from rest_framework.response import Response
 from rest_framework.views import APIView
 
-from core.domain.enums.rol import Rol
-from core.domain.vo.actor import Actor
 from core.domain.vo.mes import Mes
 from finanzas.application.obtener_dashboard_use_case.dtos.obtener_dashboard_input_dto import ObtenerDashboardInputDTO
@@ -19,4 +17,6 @@ from finanzas.infrastructure.cache import dashboard_cache
 from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
 from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
+from oauth.domain.enums.scope import Scope
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
@@ -26,8 +26,9 @@ def mes_actual(hogar) -> Mes:
 
 
-class DashboardView(HogarDesdeUrlMixin, APIView):
+class DashboardView(AceptaOAuth, HogarDesdeUrlMixin, APIView):
     """Resumen del mes. Cacheado por hogar y versión; responde 304 si el cliente ya tiene la versión actual."""
 
     permission_classes = [IsAuthenticated, RolEnHogar]  # GET → lector
+    scopes_por_accion = {None: Scope.GASTOS_LEER}  # módulo 90 (un APIView no tiene acción)
 
     @extend_schema(parameters=[MesQuerySerializer], responses={200: DashboardSerializer, 304: None})
@@ -44,5 +45,4 @@ class DashboardView(HogarDesdeUrlMixin, APIView):
             return Response(status=status.HTTP_304_NOT_MODIFIED, headers=cabeceras)
 
-        actor = Actor(usuario_id=request.user.pk, rol=Rol(self.membresia.rol))
-        datos = container.obtener_dashboard().ejecutar(ObtenerDashboardInputDTO(self.hogar.pk, actor, mes))
+        datos = container.obtener_dashboard().ejecutar(ObtenerDashboardInputDTO(self.hogar.pk, self.actor, mes))
         return Response(DashboardSerializer(datos).data, headers=cabeceras)
diff --git a/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py b/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
--- a/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
+++ b/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/api/v1/views/movimiento_viewset.py — adapter de entrada HTTP (módulos 33-38, 76, 87 y 88)
+# finanzas/infrastructure/api/v1/views/movimiento_viewset.py — adapter de entrada HTTP (módulos 33-38, 76, 87, 88 y 90)
 #
 # Escribir: serializer → InputDTO → use case de comando. Leer (listado, detalle, CSV y la response de un POST o un
@@ -53,7 +53,9 @@ from finanzas.infrastructure.api.v1.serializers.recategorizar_serializer import
 from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
 from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
+from oauth.domain.enums.scope import Scope
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
-class MovimientoViewSet(DelHogarViewSet):
+class MovimientoViewSet(AceptaOAuth, DelHogarViewSet):
     # Estos atributos son los de siempre: de ellos salen el esquema OpenAPI (filtros, búsqueda, orden, paginación)
     # y la validación de los query params. El QuerySet de DelHogarViewSet solo lo usa get_object() al modificar.
@@ -68,4 +70,7 @@ class MovimientoViewSet(DelHogarViewSet):
         "recategorizar": RecategorizarMovimientosUseCase.rol_minimo
     }
+    # Módulo 90: lo que una aplicación puede hacer con un token OAuth. El resto (editar, borrar, recategorizar,
+    # exportar) solo desde la app.
+    scopes_por_accion = {"list": Scope.GASTOS_LEER, "retrieve": Scope.GASTOS_LEER, "create": Scope.GASTOS_ESCRIBIR}
 
     @property
```

```diff
diff --git a/backend/hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py b/backend/hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py
--- a/backend/hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py
+++ b/backend/hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py
@@ -1,9 +1,7 @@
-# hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py — adapter de entrada HTTP (módulos 71 y 88)
+# hogares/infrastructure/api/v1/views/aceptar_invitacion_view.py — adapter de entrada HTTP (módulos 71, 88 y 90)
 from drf_spectacular.utils import extend_schema
 from rest_framework.response import Response
 from rest_framework.views import APIView
 
-from core.domain.enums.rol import Rol
-from core.domain.vo.actor import Actor
 from hogares.application.aceptar_invitacion_use_case.dtos.aceptar_invitacion_input_dto import (
     AceptarInvitacionInputDTO,
@@ -11,4 +9,5 @@ from hogares.application.aceptar_invitacion_use_case.dtos.aceptar_invitacion_inp
 from hogares.application.obtener_miembro_use_case.dtos.obtener_miembro_input_dto import ObtenerMiembroInputDTO
 from hogares.infrastructure import container
+from hogares.infrastructure.api.base.actor_de import actor_de
 from hogares.infrastructure.api.v1.presenters.miembro_presenter import presentar
 from hogares.infrastructure.api.v1.serializers.miembro_serializer import MiembroSerializer
@@ -20,5 +19,5 @@ class AceptarInvitacionView(APIView):
         entrada = AceptarInvitacionInputDTO(token=token, usuario_id=request.user.pk, email=request.user.email)
         membresia = container.aceptar_invitacion().ejecutar(entrada)
-        actor = Actor(usuario_id=request.user.pk, rol=Rol(membresia.rol))  # ya es miembro, con ese rol
+        actor = actor_de(request, membresia.rol)  # ya es miembro, con ese rol
         leido = container.obtener_miembro().ejecutar(ObtenerMiembroInputDTO(membresia.hogar_id, actor, membresia.id))
         return Response(MiembroSerializer(presentar(leido)).data)
diff --git a/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py b/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
--- a/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
+++ b/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
@@ -1,3 +1,3 @@
-# hogares/infrastructure/api/v1/views/hogar_viewset.py — adapter de entrada HTTP (módulos 36, 71 y 88)
+# hogares/infrastructure/api/v1/views/hogar_viewset.py — adapter de entrada HTTP (módulos 36, 71, 88 y 90)
 #
 # Escribir: serializer → InputDTO → use case de comando. Leer (el listado, el detalle y la response de un POST o un
@@ -7,5 +7,4 @@ from rest_framework import viewsets
 from rest_framework.response import Response
 
-from core.domain.enums.rol import Rol
 from core.domain.vo.actor import Actor
 from core.infrastructure.api.views import consultas
@@ -16,14 +15,18 @@ from hogares.application.modificar_hogar_use_case.dtos.modificar_hogar_input_dto
 from hogares.application.obtener_hogar_use_case.dtos.obtener_hogar_input_dto import ObtenerHogarInputDTO
 from hogares.infrastructure import container
+from hogares.infrastructure.api.base.actor_de import actor_de
 from hogares.infrastructure.api.v1.presenters.hogar_presenter import presentar
 from hogares.infrastructure.api.v1.serializers.hogar_serializer import HogarSerializer
 from hogares.infrastructure.database.models.hogar_model import Hogar as HogarModel
 from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel
+from oauth.domain.enums.scope import Scope
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
-class HogarViewSet(viewsets.ModelViewSet):
+class HogarViewSet(AceptaOAuth, viewsets.ModelViewSet):
     """Mis hogares. Crear lo puede cualquiera; editar y borrar, solo administradores."""
 
     serializer_class = HogarSerializer
+    scopes_por_accion = {"list": Scope.GASTOS_LEER, "retrieve": Scope.GASTOS_LEER}  # módulo 90
 
     def get_queryset(self):
@@ -42,5 +45,5 @@ class HogarViewSet(viewsets.ModelViewSet):
 
     def _actor(self, hogar) -> Actor:
-        return Actor(usuario_id=self.request.user.pk, rol=Rol(hogar.mi_rol))  # su rol, leído con el hogar
+        return actor_de(self.request, hogar.mi_rol)  # su rol, leído con el hogar
 
     def list(self, request, *args, **kwargs):
diff --git a/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py b/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
--- a/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
+++ b/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
@@ -1,3 +1,3 @@
-# hogares/infrastructure/api/v1/views/miembros_viewset.py — adapter de entrada HTTP (módulos 36, 71 y 88)
+# hogares/infrastructure/api/v1/views/miembros_viewset.py — adapter de entrada HTTP (módulos 36, 71, 88 y 90)
 from drf_spectacular.utils import extend_schema
 from rest_framework import mixins, status, viewsets
@@ -6,6 +6,4 @@ from rest_framework.permissions import IsAuthenticated
 from rest_framework.response import Response
 
-from core.domain.enums.rol import Rol
-from core.domain.vo.actor import Actor
 from core.infrastructure.api.views import consultas
 from hogares.application.cambiar_rol_use_case.dtos.cambiar_rol_input_dto import CambiarRolInputDTO
@@ -54,8 +52,4 @@ class MiembrosViewSet(
         return MembresiaModel.objects.none()  # solo para el esquema OpenAPI y los filtros: se lee con use cases
 
-    @property
-    def actor(self) -> Actor:
-        return Actor(usuario_id=self.request.user.pk, rol=Rol(self.membresia.rol))
-
     def _leer(self, membresia_id: int):
         leido = container.obtener_miembro().ejecutar(ObtenerMiembroInputDTO(self.hogar.pk, self.actor, membresia_id))
```

Una aplicación puede **ver** hogares, cuentas, categorías, movimientos y el resumen (`gastos:leer`) y **apuntar** movimientos (`gastos:escribir`). Editar, borrar, recategorizar, exportar, presupuestos, categorías, miembros e invitaciones, la cuenta y el *backoffice*: solo desde la app. El servicio de monitorización tiene su propio *endpoint*, que **solo** acepta *tokens* de servicio:

```python
# backoffice/infrastructure/api/v1/views/estado_servicio_view.py — el resumen, para un servicio de monitorización (módulo 90)
#
# Sin persona detrás: un token de client credentials con el scope operaciones:leer. Ni el JWT de la SPA (tampoco el
# del personal) ni los tokens de un usuario sirven aquí.
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from backoffice.application.obtener_resumen_soporte_use_case.dtos.obtener_resumen_soporte_input_dto import (
    ObtenerResumenSoporteInputDTO,
)
from backoffice.infrastructure import container
from backoffice.infrastructure.api.v1.serializers.resumen_serializer import ResumenSerializer
from oauth.domain.enums.scope import Scope
from oauth.infrastructure.api.authentication.autenticacion_oauth import AutenticacionOAuth
from oauth.infrastructure.api.permissions.es_servicio import EsServicio
from oauth.infrastructure.api.permissions.scope_requerido import ScopeRequerido


class EstadoServicioView(APIView):
    """Estado de las colas y los procesos, para un servicio de monitorización (OAuth: client credentials)."""

    authentication_classes = [AutenticacionOAuth]
    permission_classes = [EsServicio, ScopeRequerido]
    scopes_por_accion = {None: Scope.OPERACIONES_LEER}

    @extend_schema(responses=ResumenSerializer)
    def get(self, request, *args, **kwargs):
        resumen = container.obtener_resumen_soporte().ejecutar(ObtenerResumenSoporteInputDTO())
        return Response(ResumenSerializer(resumen).data)
```

```diff
diff --git a/backend/backoffice/infrastructure/api/v1/urls.py b/backend/backoffice/infrastructure/api/v1/urls.py
--- a/backend/backoffice/infrastructure/api/v1/urls.py
+++ b/backend/backoffice/infrastructure/api/v1/urls.py
@@ -1,7 +1,8 @@
-# backoffice/infrastructure/api/v1/urls.py — las rutas del backoffice (módulos 79 y 88)
+# backoffice/infrastructure/api/v1/urls.py — las rutas del backoffice (módulos 79, 88 y 90)
 from django.urls import path
 from rest_framework.routers import DefaultRouter
 
 from backoffice.infrastructure.api.v1.views.auditoria_viewset import AuditoriaViewSet
+from backoffice.infrastructure.api.v1.views.estado_servicio_view import EstadoServicioView
 from backoffice.infrastructure.api.v1.views.hogar_soporte_viewset import HogarSoporteViewSet
 from backoffice.infrastructure.api.v1.views.importacion_soporte_viewset import ImportacionSoporteViewSet
@@ -21,3 +22,7 @@ router.register("auditoria", AuditoriaViewSet, basename="soporte-auditoria")
 router.register("tareas", TareaProgramadaViewSet, basename="soporte-tarea")
 
-urlpatterns = [path("resumen/", ResumenView.as_view(), name="soporte-resumen"), *router.urls]
+urlpatterns = [
+    path("resumen/", ResumenView.as_view(), name="soporte-resumen"),
+    path("estado/", EstadoServicioView.as_view(), name="soporte-estado"),  # módulo 90: para un servicio (OAuth)
+    *router.urls,
+]
```

Con el *token* de la ejecución de §2.1 (solo `openid email gastos:leer`):

```text
GET /api/v1/hogares/ → 200 Casa demo
POST /api/v1/hogares/1/movimientos/ → 403
WWW-Authenticate: Bearer realm="api", error="insufficient_scope", scope="gastos:escribir"
{
  "type": "sin_permiso",
  "title": "No tienes permiso para realizar esta acción.",
  "status": 403,
  "detail": "Este token no tiene el scope «gastos:escribir».",
  "errors": null,
  "request_id": "05846733c42a4e39bae1ed137fc90113"
}
GET /api/v1/auth/me/ → 401 | WWW-Authenticate: Bearer realm="api"
```

El 403 tiene el formato de error de siempre (módulo 38) **y** la cabecera del RFC 6750. `/auth/me/` no acepta *tokens* OAuth: para esa vista es un *Bearer* que `JWTAuthentication` no entiende, 401.

Con un *token* OAuth hay tres barreras, una detrás de otra: `ScopeRequerido` (¿la acción se delega y el *token* tiene su *scope*?), `RolEnHogar` (¿el rol del `Actor`, ya limitado por el techo, llega al mínimo de la acción?) y `actor.exigir()` en el *use case*. Quién para cada petición (comprobado contra el servidor de los tests):

| *Token* | Petición | Respuesta | Quién la para |
|---|---|---|---|
| `gastos:leer`, Ana ADMIN | `POST movimientos/` | 403, `WWW-Authenticate: … error="insufficient_scope", scope="gastos:escribir"` | `ScopeRequerido`: falta el *scope* |
| `gastos:escribir`, Ana ADMIN | `DELETE movimientos/7/` | 403, `error="insufficient_scope"` sin `scope` («Esta acción no se puede hacer con el token de una aplicación.») | `ScopeRequerido`: borrar no está en `scopes_por_accion`, no se delega |
| `gastos:escribir`, Ana LECTOR | `POST movimientos/` | 403 («Tu rol en este hogar no permite esta acción.») | `RolEnHogar`: el rol de Ana |
| `gastos:escribir`, Ana ADMIN | `POST movimientos/` | 201; el *use case* recibe un `Actor` con rol MIEMBRO | Nadie: el techo actúa, sin efecto visible |
| De servicio (`operaciones:leer`) | `GET hogares/` | 403, `scope="gastos:leer"` | `ScopeRequerido` |

La cuarta fila es la que más se malinterpreta: con las acciones que este módulo delega (`list`, `retrieve`, `create`), ninguna pide más de MIEMBRO, así que bajar de ADMIN a MIEMBRO no cambia ningún resultado. El techo es la **segunda barrera**: si mañana una vista (o el agente de la Parte 7) delega por error una acción de administrador, `RolEnHogar` y el *use case* la rechazan igualmente con un *token* de aplicación, porque los dos miran el `Actor` limitado.

### 14.4 OpenAPI

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -317,4 +317,21 @@ paths:
                 $ref: '#/components/schemas/Auditoria'
           description: ''
+  /api/v1/backoffice/estado/:
+    get:
+      operationId: backoffice_estado_retrieve
+      description: 'Estado de las colas y los procesos, para un servicio de monitorización
+        (OAuth: client credentials).'
+      tags:
+      - backoffice
+      security:
+      - oauth2:
+        - operaciones:leer
+      responses:
+        '200':
+          content:
+            application/json:
+              schema:
+                $ref: '#/components/schemas/Resumen'
+          description: ''
   /api/v1/backoffice/hogares/:
     get:
@@ -982,4 +999,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -1042,4 +1061,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -1271,4 +1292,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -1464,4 +1487,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -2128,4 +2153,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -2160,4 +2187,6 @@ paths:
         required: true
       security:
+      - oauth2:
+        - gastos:escribir
       - jwtAuth: []
       - cookieAuth: []
@@ -2190,4 +2219,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -2840,4 +2871,6 @@ paths:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
@@ -5235,2 +5268,27 @@ components:
       scheme: bearer
       bearerFormat: JWT
+    oauth2:
+      type: oauth2
+      flows:
+        authorizationCode:
+          authorizationUrl: /api/oauth/authorize/
+          tokenUrl: /api/oauth/token/
+          refreshUrl: /api/oauth/token/
+          scopes:
+            openid: Saber quién eres (tu identificador en Gastos)
+            profile: Ver tu nombre, tu idioma y tu zona horaria
+            email: Ver tu email
+            gastos:leer: Ver los movimientos, las cuentas y el resumen de tus hogares
+            gastos:escribir: Apuntar movimientos en tus hogares
+            operaciones:leer: Ver el estado de las colas y los procesos (solo servicios
+              internos)
+        clientCredentials:
+          tokenUrl: /api/oauth/token/
+          scopes:
+            openid: Saber quién eres (tu identificador en Gastos)
+            profile: Ver tu nombre, tu idioma y tu zona horaria
+            email: Ver tu email
+            gastos:leer: Ver los movimientos, las cuentas y el resumen de tus hogares
+            gastos:escribir: Apuntar movimientos en tus hogares
+            operaciones:leer: Ver el estado de las colas y los procesos (solo servicios
+              internos)
```

La operación `POST /movimientos/` dice ahora "`oauth2: [gastos:escribir]` o `jwtAuth`", y el `DELETE` no menciona `oauth2`: un cliente generado del esquema sabe qué *scope* pedir para cada cosa. Las URLs del *security scheme* son relativas, válidas en cualquier entorno. El esquema TypeScript del *frontend* (`esquema.ts`) se regenera con el *endpoint* nuevo.

## 15. import-linter y `docs/arquitectura.md`

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -14,4 +14,5 @@ dependencies = [
     "django-environ>=0.14.0",
     "django-filter>=26.2",
+    "django-oauth-toolkit>=3.4.1",
     "django-storages[s3]>=1.14.6",
     "django-tasks-db>=0.13.0",
@@ -86,7 +87,7 @@ show_missing = true
 skip_covered = true
 
-# ── Arquitectura (módulos 87 y 88): las capas se comprueban en el CI con `uv run lint-imports` ──
+# ── Arquitectura (módulos 87, 88 y 90): las capas se comprueban en el CI con `uv run lint-imports` ──
 [tool.importlinter]
-root_packages = ["config", "core", "finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+root_packages = ["config", "core", "finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 include_external_packages = true # para poder prohibir django, rest_framework, celery…
 
@@ -104,5 +105,5 @@ name = "El shared kernel no depende de ninguna app"
 type = "forbidden"
 source_modules = ["core.domain", "core.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 # ── 2. Las capas, iguales en todas las apps (las que una app no tiene, entre paréntesis: opcionales) ──
@@ -111,14 +112,14 @@ id = "capas"
 name = "Cada capa solo importa las de debajo (en todas las apps)"
 type = "layers"
-containers = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+containers = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 layers = [
-    "(infrastructure.api) | (infrastructure.signals.receivers) | (infrastructure.metrics)", # adapters de entrada (HTTP, signals, métricas)
+    "(infrastructure.api) | (infrastructure.signals.receivers) | (infrastructure.metrics) | (infrastructure.web)", # adapters de entrada (HTTP, signals, métricas, páginas)
     "(infrastructure.websocket)", # adapter de entrada (Channels); la API reparte sus tickets de conexión
     "(infrastructure.tasks)", # adapter de entrada (Celery, django.tasks); los receivers encolan tareas
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
-    "(infrastructure.messaging) | (infrastructure.finanzas)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas…
+    "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.server)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
-    "(infrastructure.database) | (infrastructure.auth) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
     "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
@@ -131,5 +132,5 @@ name = "El núcleo de finanzas no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["finanzas.domain", "finanzas.application"]
-forbidden_modules = ["hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -138,5 +139,5 @@ name = "El núcleo de hogares no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["hogares.domain", "hogares.application"]
-forbidden_modules = ["finanzas", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -145,5 +146,5 @@ name = "El núcleo de eventos no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["eventos.domain", "eventos.application"]
-forbidden_modules = ["finanzas", "hogares", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -152,5 +153,5 @@ name = "El núcleo de tickets no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["tickets.domain", "tickets.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "importaciones", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -159,5 +160,5 @@ name = "El núcleo de importaciones no importa otras apps (solo el shared kernel
 type = "forbidden"
 source_modules = ["importaciones.domain", "importaciones.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "informes", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "informes", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -166,5 +167,5 @@ name = "El núcleo de informes no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["informes.domain", "informes.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "notificaciones", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "notificaciones", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -173,5 +174,5 @@ name = "El núcleo de notificaciones no importa otras apps (solo el shared kerne
 type = "forbidden"
 source_modules = ["notificaciones.domain", "notificaciones.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "usuarios", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "usuarios", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -180,5 +181,5 @@ name = "El núcleo de usuarios no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["usuarios.domain", "usuarios.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "backoffice"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "backoffice", "oauth"]
 
 [[tool.importlinter.contracts]]
@@ -187,5 +188,12 @@ name = "El núcleo de backoffice no importa otras apps (solo el shared kernel)"
 type = "forbidden"
 source_modules = ["backoffice.domain", "backoffice.application"]
-forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "oauth"]
+
+[[tool.importlinter.contracts]]
+id = "oauth-nucleo"
+name = "El núcleo de oauth no importa otras apps (solo el shared kernel)"
+type = "forbidden"
+source_modules = ["oauth.domain", "oauth.application"]
+forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
 
 # ── Ejercicio 2 del módulo 88: los procesos no se conocen entre sí ──
@@ -201,6 +209,7 @@ modules = ["tickets", "importaciones", "informes"]
 # ── 4. Lo que una app ofrece a las demás ──
 # Su contenedor (use cases) con sus InputDTOs y su dominio; para leer, sus modelos (<app>/models.py) y sus query
-# services (database/repositories/*_query_service_orm.py); sus signals (el contrato de sus avisos) y, de hogares, la
-# base de las vistas anidadas (api/base). El resto de sus adapters solo los importa ella (y config, que monta las URLs
+# services (database/repositories/*_query_service_orm.py); sus signals (el contrato de sus avisos); de hogares, la
+# base de las vistas anidadas (api/base), y de oauth, la autenticación y los permisos de la API (api/authentication,
+# api/permissions, api/views/acepta_oauth.py). El resto de sus adapters solo los importa ella (y config, que monta las URLs
 # y el ASGI). El adapter que habla con OTRA app (infrastructure/finanzas/: el anti-corruption layer) también es suyo.
 
@@ -347,2 +356,14 @@ protected_modules = [
 ]
 allowed_importers = ["backoffice", "config"]
+
+[[tool.importlinter.contracts]]
+id = "oauth-adapters"
+name = "Los adapters de oauth son suyos (las demás APIs solo usan su autenticación, sus permisos y AceptaOAuth)"
+type = "protected"
+protected_modules = [
+    "oauth.infrastructure.crypto",
+    "oauth.infrastructure.database",
+    "oauth.infrastructure.server",
+    "oauth.infrastructure.web",
+]
+allowed_importers = ["oauth", "config"]
```

La app `oauth` entra en el contrato de capas con tres carpetas más (`infrastructure.web`, el *adapter* de entrada de las páginas, junto a la API; `infrastructure.server`, lo que se enchufa en DOT, con los *adapters* de salida; `infrastructure.crypto`, la clave de firma, junto a la base de datos), su contrato de núcleo (sin otras apps) y su contrato `protected`: las demás apps **solo** pueden importar su autenticación (`api/authentication/`), sus permisos (`api/permissions/`) y `api/views/acepta_oauth.py` (y su dominio, su contenedor y sus InputDTOs). Las vistas de finanzas, hogares y el *backoffice* lo hacen; nadie más toca DOT.

```bash
uv run lint-imports
```

```text
El núcleo de oauth no importa otras apps (solo el shared kernel) KEPT
…
Los adapters de oauth son suyos (las demás APIs solo usan su autenticación, sus permisos y AceptaOAuth) KEPT

Contracts: 24 kept, 0 broken.
```

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -73,4 +73,7 @@ Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que fi
 | `infrastructure/metrics/` | Métricas de negocio de OpenTelemetry (*gauges* que leen un use case de consulta) | tickets, eventos |
 | `infrastructure/messaging/` + `relay/` | El *outbox* (`OutboxDjango(IOutbox)`), Kafka (`BrokerKafka(IBroker)`) y el *relay* que publica los pendientes | eventos |
+| `infrastructure/web/` | Adapter de entrada con páginas de Django: el login y el consentimiento del *authorization server* (`views/`, `urls.py`, `templates/`) y los *endpoints* de django-oauth-toolkit (módulo 90) | oauth |
+| `infrastructure/server/`, `crypto/` | Lo que se enchufa en los ajustes de django-oauth-toolkit (`ValidadorGastos`, `ScopesPorCliente`, los generadores de tokens) y la clave que firma los ID tokens | oauth |
+| `infrastructure/api/{authentication,permissions,views}/` | La API como *resource server*: `AutenticacionOAuth`, `ScopeRequerido`, `EsServicio` y el *mixin* `AceptaOAuth`, que usan las views de las demás apps | oauth |
 
 `core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
@@ -134,8 +137,9 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
 2. Dentro de cada app, de arriba abajo (un solo contrato `layers` con todas las apps como `containers`; las capas
    que una app no tiene van entre paréntesis, opcionales): `infrastructure.api | infrastructure.signals.receivers |
-   infrastructure.metrics` → `infrastructure.websocket` → `infrastructure.tasks` → `infrastructure.relay` →
-   `infrastructure.container` → `infrastructure.messaging | infrastructure.finanzas` → `infrastructure.cache |
-   infrastructure.realtime` → `infrastructure.database | auth | ocr | ia | lectores | pdf | i18n |
-   signals.<app>_signals` → `application` → `domain`. Nunca hacia arriba.
+   infrastructure.metrics | infrastructure.web` → `infrastructure.websocket` → `infrastructure.tasks` →
+   `infrastructure.relay` → `infrastructure.container` → `infrastructure.messaging | infrastructure.finanzas |
+   infrastructure.server` → `infrastructure.cache | infrastructure.realtime` → `infrastructure.database | auth |
+   crypto | ocr | ia | lectores | pdf | i18n | signals.<app>_signals` → `application` → `domain`. Nunca hacia
+   arriba.
 3. `core.domain` y `core.application` no importan ninguna app.
 4. El núcleo de una app (`domain` + `application`) no importa ninguna otra app (un contrato `<app>-nucleo` por
@@ -144,6 +148,7 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
 5. Los *adapters* de una app son suyos (un contrato `protected` por app): desde fuera solo se importan su
    `container`, sus InputDTOs, su `domain`, sus modelos (`<app>.models`, para FK y lecturas), sus query services
-   (`database/repositories/*_query_service_orm.py`), sus signals (`signals/<app>_signals.py`) y, de hogares,
-   `api/base/` (la base de las vistas anidadas). El ACL (`infrastructure/finanzas/`) también es de su app. `config`
+   (`database/repositories/*_query_service_orm.py`), sus signals (`signals/<app>_signals.py`); de hogares,
+   `api/base/` (la base de las vistas anidadas), y de oauth, `api/authentication/`, `api/permissions/` y
+   `api/views/acepta_oauth.py` (la autenticación OAuth y los scopes de la API). El ACL (`infrastructure/finanzas/`) también es de su app. `config`
    monta las URLs y el ASGI.
 
@@ -253,5 +258,6 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | Transacción | Solo `with self.uow` en el use case. Nada de `transaction.atomic` en views ni serializers. |
 | Eventos | Dataclasses frozen en `domain/events/`, en pasado. Los publica el use case dentro de la transacción; `PublicadorEventosDjango` los traduce (outbox + `on_commit`). Un evento sin traducción lanza `TypeError`. |
-| Autorización | `Actor(usuario_id, rol)` lo construye el adapter de entrada (`DelHogarViewSet.actor`; `Actor.sistema()` en tareas). Todo id externo se busca "en este hogar". |
+| Autorización | `Actor(usuario_id, rol)` lo construye el adapter de entrada (`HogarDesdeUrlMixin.actor`, con `actor_de` de `hogares/infrastructure/api/base/actor_de.py`; `Actor.sistema()` en tareas). Todo id externo se busca "en este hogar". |
+| Acceso delegado (OAuth, módulo 90) | Una view acepta tokens de aplicaciones solo si lo declara: `AceptaOAuth` y `scopes_por_accion` (lo que no aparece no se delega). El adapter de autenticación deja una `Delegacion` (`core/domain/vo/delegacion.py`) en `request.auth`; `actor_de` limita el rol del Actor al techo de sus scopes (`Actor.limitado_a`): scope Y rol, la intersección. Ningún scope llega a ADMIN. Cuenta, autenticación y backoffice no aceptan tokens OAuth. |
 | Tarea de Celery | Un archivo por tarea en `infrastructure/tasks/`, con `name="<app>.tasks.<función>"`. `apps.ready()` importa los receivers y las tareas. |
 | Tarea de django.tasks | Un archivo en `infrastructure/tasks/` con `@ruta_estable("<app>.tasks")` debajo de `@task` (la ruta es su identidad en la cola) y un `<app>/tasks.py` que la reexporta. El publicador la encola con `import_string(RUTA).enqueue(...)`; las de Celery, por su nombre (`current_app.tasks[NOMBRE]`), sin importar `tasks/` (está por encima). |
@@ -292,4 +298,5 @@ apps) sin PostgreSQL.
 | eventos | el outbox | — | `IOutbox` (lo usan los publicadores de finanzas y hogares) |
 | backoffice | nada propio | los use cases de tickets, importaciones y finanzas, con `Actor.soporte` | — |
+| oauth | clientes registrados (el *authorization server* del módulo 90, sobre django-oauth-toolkit) | — | la autenticación OAuth de la API y `AceptaOAuth` (las views de finanzas y hogares la usan) |
 
 - Los procesos crean y borran movimientos con los use cases de finanzas, así que cada cambio tiene sus eventos
```

---

## 16. El cliente: `gastos-cli`, a mano

Un solo archivo con sus dependencias declaradas dentro (PEP 723: `uv run cli/gastos_cli.py` crea su entorno), fuera del *backend*: es **otra aplicación**, que solo conoce el *issuer* de Gastos y su `client_id`.

```python
# cli/gastos_cli.py
# /// script
# requires-python = ">=3.13"
# dependencies = ["httpx>=0.28", "pyjwt[crypto]>=2.10", "keyring>=25"]
# ///
"""gastos-cli: un cliente OAuth 2.1 + OpenID Connect escrito "a mano" para la API de Gastos (módulo 90).

Es una app NATIVA (RFC 8252): un public client, sin secreto (cualquiera puede leer este archivo). Por eso:
  - authorization code + PKCE (S256): el code solo lo puede canjear quien tiene el code_verifier;
  - el navegador del sistema para el login (la contraseña nunca pasa por aquí) y la vuelta a un servidor de
    loopback en 127.0.0.1 con un puerto efímero;
  - state (CSRF en la vuelta), iss (RFC 9207, mix-up) y nonce (el ID token es de ESTA petición);
  - el ID token se valida entero: firma con la clave del JWKS (por su kid), alg, iss, aud, exp, iat y nonce;
  - el refresh token, en el llavero del sistema (keyring) o, si no hay, en un archivo con permisos 600.

Uso:  uv run cli/gastos_cli.py login | hogares | movimientos 3 | gasto 3 --cuenta 5 --importe -12.50 --concepto Pan
      | quien | logout          (GASTOS_EMISOR=https://gastos.tudominio.com/api/oauth para producción)
"""

import argparse
import base64
import hashlib
import hmac
import http.server
import json
import os
import secrets
import sys
import webbrowser
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt

CLIENT_ID = "gastos-cli"  # público: identifica a la app, no la autentica
SCOPES = "openid email gastos:leer gastos:escribir"
EMISOR = os.environ.get("GASTOS_EMISOR", "http://localhost:8000/api/oauth")
ESPERA_LOGIN = 300  # segundos para completar el login en el navegador


class ErrorOAuth(Exception):
    pass


# ── Discovery ──
def descubrir(http: httpx.Client, emisor: str) -> dict:
    meta = http.get(f"{emisor}/.well-known/openid-configuration").raise_for_status().json()
    if meta["issuer"] != emisor:  # OIDC Discovery §4.3: idéntico, o alguien nos está dando los endpoints de otro
        raise ErrorOAuth(f"El discovery dice issuer={meta['issuer']!r}, no {emisor!r}.")
    return meta


# ── PKCE (RFC 7636) ──
def pkce() -> tuple[str, str]:
    """(code_verifier, code_challenge). El verifier se queda aquí; al servidor solo va su SHA-256."""
    verifier = secrets.token_urlsafe(64)  # 86 caracteres: entre 43 y 128
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


# ── La vuelta del navegador: un servidor de loopback para UNA petición ──
class _Vuelta(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (el nombre lo pone http.server)
        partes = urlsplit(self.path)
        if partes.path != "/callback":
            self.send_error(404)
            return
        self.server.parametros = {k: v[0] for k, v in parse_qs(partes.query).items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Referrer-Policy", "no-referrer")  # que el code no salga en un Referer
        self.end_headers()
        self.wfile.write("<p>Listo. Ya puedes cerrar esta pestaña y volver a la terminal.</p>".encode())

    def log_message(self, *args):  # sin ruido en la terminal (y sin el code en ningún log)
        pass


def abrir_vuelta() -> http.server.HTTPServer:
    servidor = http.server.HTTPServer(("127.0.0.1", 0), _Vuelta)  # puerto 0: el sistema elige uno libre
    servidor.parametros = None
    servidor.timeout = ESPERA_LOGIN
    return servidor


def comprobar_vuelta(parametros: dict | None, *, state: str, emisor: str) -> str:
    """El code, si la vuelta es la respuesta a NUESTRA petición y de NUESTRO servidor."""
    if parametros is None:
        raise ErrorOAuth("No ha llegado la respuesta del navegador a tiempo.")
    if not hmac.compare_digest(parametros.get("state", ""), state):
        raise ErrorOAuth("El state no coincide: esta respuesta no es de nuestra petición (¿CSRF?).")
    if parametros.get("iss") != emisor:  # RFC 9207: quién envía la respuesta (ataque mix-up)
        raise ErrorOAuth(f"La respuesta viene de {parametros.get('iss')!r}, no de {emisor!r}.")
    if "error" in parametros:
        raise ErrorOAuth(f"El servidor dice {parametros['error']}: {parametros.get('error_description', '')}")
    return parametros["code"]


# ── El ID token (OIDC Core §3.1.3.7) ──
def validar_id_token(
    id_token: str, *, jwks: dict, emisor: str, client_id: str, nonce: str, access_token: str | None = None
) -> dict:
    cabecera = jwt.get_unverified_header(id_token)
    if cabecera.get("alg") != "RS256":
        # Nunca "none" (sin firma) ni HS256 (alguien que firma con la clave PÚBLICA como si fuera un secreto)
        raise ErrorOAuth(f"Algoritmo no permitido: {cabecera.get('alg')!r}.")
    clave = next((k for k in jwks.get("keys", []) if k.get("kid") == cabecera.get("kid")), None)
    if clave is None:
        raise ErrorOAuth(f"Ninguna clave del JWKS tiene el kid {cabecera.get('kid')!r}.")
    try:
        claims = jwt.decode(
            id_token,
            key=jwt.PyJWK(clave).key,
            algorithms=["RS256"],  # la lista blanca, otra vez: la librería no decide por la cabecera
            audience=client_id,  # aud: el token es para ESTA app (uno para otra app no vale aquí)
            issuer=emisor,
            options={"require": ["iss", "sub", "aud", "exp", "iat"]},
            leeway=30,  # segundos de margen por relojes desajustados
        )
    except jwt.PyJWTError as e:
        raise ErrorOAuth(f"ID token no válido: {e}") from e
    if not hmac.compare_digest(claims.get("nonce", ""), nonce):
        raise ErrorOAuth("El nonce no coincide: este ID token no es de esta petición (¿replay?).")
    # at_hash (OIDC Core §3.1.3.8): en el flujo con code es opcional, porque los dos tokens llegan juntos del token
    # endpoint por TLS. Si viene, se comprueba: la mitad izquierda del SHA-256 del access token, en base64url
    if access_token is not None and "at_hash" in claims:
        mitad = hashlib.sha256(access_token.encode()).digest()[:16]
        if not hmac.compare_digest(claims["at_hash"], base64.urlsafe_b64encode(mitad).rstrip(b"=").decode()):
            raise ErrorOAuth("El at_hash no coincide: el access token no es el de este ID token.")
    return claims


def jwks_con_kid(http: httpx.Client, meta: dict, id_token: str) -> dict:
    """El JWKS; si no trae el kid del token, se vuelve a pedir UNA vez (el servidor puede haber rotado la clave)."""
    jwks = http.get(meta["jwks_uri"]).raise_for_status().json()
    kid = jwt.get_unverified_header(id_token).get("kid")
    if not any(k.get("kid") == kid for k in jwks.get("keys", [])):
        jwks = http.get(meta["jwks_uri"], headers={"Cache-Control": "no-cache"}).raise_for_status().json()
    return jwks


# ── Dónde se guarda el refresh token ──
class AlmacenArchivo:
    """Un JSON {emisor: refresh_token} legible solo por tu usuario (600), en un directorio 700."""

    def __init__(self, ruta: Path):
        self.ruta = ruta

    def _todo(self) -> dict:
        return json.loads(self.ruta.read_text()) if self.ruta.exists() else {}

    def leer(self, emisor: str) -> str | None:
        return self._todo().get(emisor)

    def guardar(self, emisor: str, token: str) -> None:
        self._escribir(self._todo() | {emisor: token})

    def borrar(self, emisor: str) -> None:
        datos = self._todo()
        if datos.pop(emisor, None) is not None:
            self._escribir(datos)

    def _escribir(self, datos: dict) -> None:
        self.ruta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # O_CREAT con 0o600: el archivo NACE con esos permisos (un chmod después dejaría un instante abierto)
        fd = os.open(self.ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(datos, f)
        os.chmod(self.ruta, 0o600)  # por si ya existía con otros permisos


class AlmacenLlavero:
    """El llavero del sistema (Keychain en macOS, Credential Manager en Windows, Secret Service en Linux)."""

    def __init__(self, keyring):
        self.keyring = keyring

    def leer(self, emisor):
        return self.keyring.get_password("gastos-cli", emisor)

    def guardar(self, emisor, token):
        self.keyring.set_password("gastos-cli", emisor, token)

    def borrar(self, emisor):
        try:
            self.keyring.delete_password("gastos-cli", emisor)
        except self.keyring.errors.PasswordDeleteError:
            pass


def almacen_por_defecto():
    try:
        import keyring
        from keyring.backends.fail import Keyring as SinLlavero
    except ImportError:
        keyring = None
    if keyring is not None and not isinstance(keyring.get_keyring(), SinLlavero):
        return AlmacenLlavero(keyring)
    ruta = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gastos-cli" / "tokens.json"
    print(f"(sin llavero del sistema: el refresh token se guarda en {ruta}, con permisos 600)", file=sys.stderr)
    return AlmacenArchivo(ruta)


# ── Los flujos ──
def login(http: httpx.Client, almacen, *, emisor: str = EMISOR, scopes: str = SCOPES, abrir=webbrowser.open) -> dict:
    meta = descubrir(http, emisor)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier, challenge = pkce()
    vuelta = abrir_vuelta()
    redirect_uri = f"http://127.0.0.1:{vuelta.server_port}/callback"
    url = (
        meta["authorization_endpoint"]
        + "?"
        + urlencode(
            {
                "response_type": "code",
                "client_id": CLIENT_ID,
                "redirect_uri": redirect_uri,
                "scope": scopes,
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )
    print(f"Abriendo el navegador para entrar en Gastos. Si no se abre, ve a:\n{url}", file=sys.stderr)
    abrir(url)
    vuelta.handle_request()  # espera a UNA petición (o al timeout)
    vuelta.server_close()
    code = comprobar_vuelta(vuelta.parametros, state=state, emisor=emisor)

    r = http.post(
        meta["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,  # la misma de la petición: el servidor lo comprueba
            "client_id": CLIENT_ID,
            "code_verifier": verifier,  # la prueba de que esta app es la que empezó el flujo
        },
    )
    if r.status_code != 200:
        raise ErrorOAuth(f"No se pudo canjear el code: {r.text}")
    tokens = r.json()
    claims = validar_id_token(
        tokens["id_token"], jwks=jwks_con_kid(http, meta, tokens["id_token"]), emisor=emisor, client_id=CLIENT_ID,
        nonce=nonce, access_token=tokens["access_token"],
    )  # fmt: skip
    almacen.guardar(emisor, tokens["refresh_token"])  # el access token NO se guarda: vive lo que dura el comando
    return claims


@contextmanager
def _de_uno_en_uno():
    """Leer, canjear y guardar el refresh token, de una orden en una aunque se lancen varias a la vez (un bucle con
    &, un cron y una a mano). El refresh token rota sin periodo de gracia: si dos canjean el mismo, el servidor ve
    el segundo como robado y revoca la familia entera, y las dos se quedan sin sesión. Un cerrojo de archivo (flock
    en Linux y macOS, msvcrt en Windows), que el sistema suelta solo si el proceso muere."""
    ruta = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gastos-cli" / "refresco.lock"
    ruta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(ruta, "a+") as f:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def access_token(http: httpx.Client, almacen, *, emisor: str = EMISOR) -> str:
    """Un access token nuevo con el refresh token guardado, que ROTA: se guarda el nuevo (el viejo ya no vale)."""
    with _de_uno_en_uno():
        return _canjear(http, almacen, emisor)


def _canjear(http: httpx.Client, almacen, emisor: str) -> str:
    refresh = almacen.leer(emisor)
    if refresh is None:
        raise ErrorOAuth("No has entrado: gastos-cli login")
    meta = descubrir(http, emisor)
    r = http.post(
        meta["token_endpoint"], data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": CLIENT_ID}
    )
    if r.status_code == 400 and r.json().get("error") == "invalid_grant":
        almacen.borrar(emisor)
        raise ErrorOAuth("La sesión ha caducado o se ha revocado: gastos-cli login")
    r.raise_for_status()
    tokens = r.json()
    almacen.guardar(emisor, tokens["refresh_token"])
    return tokens["access_token"]


def logout(http: httpx.Client, almacen, *, emisor: str = EMISOR) -> None:
    """Revoca el refresh token en el servidor (RFC 7009) y lo borra de aquí. Revocarlo revoca su familia."""
    refresh = almacen.leer(emisor)
    if refresh is not None:
        meta = descubrir(http, emisor)
        data = {"token": refresh, "token_type_hint": "refresh_token", "client_id": CLIENT_ID}
        http.post(meta["revocation_endpoint"], data=data).raise_for_status()
    almacen.borrar(emisor)


def api_base(emisor: str) -> str:
    return emisor.removesuffix("/oauth") + "/v1"  # https://…/api/oauth → https://…/api/v1


def llamar(http: httpx.Client, almacen, metodo: str, ruta: str, *, emisor: str = EMISOR, **kwargs) -> httpx.Response:
    token = access_token(http, almacen, emisor=emisor)
    r = http.request(metodo, api_base(emisor) + ruta, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    if r.status_code in (401, 403):
        raise ErrorOAuth(f"{r.status_code}: {r.json().get('detail')} ({r.headers.get('WWW-Authenticate', '')})")
    return r.raise_for_status()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gastos-cli", description="Gastos desde la terminal (OAuth 2.1 + OIDC)")
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("login")
    sub.add_parser("logout")
    sub.add_parser("quien")
    sub.add_parser("hogares")
    m = sub.add_parser("movimientos")
    m.add_argument("hogar", type=int)
    g = sub.add_parser("gasto")
    g.add_argument("hogar", type=int)
    g.add_argument("--cuenta", type=int, required=True)
    g.add_argument("--importe", required=True, help="negativo para un gasto: -12.50")
    g.add_argument("--concepto", required=True)
    g.add_argument("--fecha", default=None, help="AAAA-MM-DD (hoy, si no)")
    args = p.parse_args(argv)

    almacen = almacen_por_defecto()
    with httpx.Client(timeout=10) as http:
        try:
            match args.orden:
                case "login":
                    claims = login(http, almacen)
                    print(f"Has entrado como {claims.get('email', claims['sub'])}.")
                case "logout":
                    logout(http, almacen)
                    print("Sesión cerrada (y revocada en el servidor).")
                case "quien":
                    token = access_token(http, almacen)
                    meta = descubrir(http, EMISOR)
                    r = http.get(meta["userinfo_endpoint"], headers={"Authorization": f"Bearer {token}"})
                    print(json.dumps(r.raise_for_status().json(), indent=2, ensure_ascii=False))
                case "hogares":
                    for h in llamar(http, almacen, "GET", "/hogares/").json()["results"]:
                        print(f"{h['id']:>4}  {h['nombre']}  ({h['mi_rol']})")
                case "movimientos":
                    for mov in llamar(http, almacen, "GET", f"/hogares/{args.hogar}/movimientos/").json()["results"]:
                        print(f"{mov['fecha']}  {mov['importe']:>10}  {mov['concepto']}")
                case "gasto":
                    datos = {
                        "cuenta": args.cuenta,
                        "importe": args.importe,
                        "concepto": args.concepto,
                        "fecha": args.fecha or date.today().isoformat(),
                    }
                    mov = llamar(http, almacen, "POST", f"/hogares/{args.hogar}/movimientos/", json=datos).json()
                    print(f"Apuntado: {mov['fecha']} {mov['importe']} {mov['concepto']} (id {mov['id']})")
        except ErrorOAuth as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Recorrido, en el orden del flujo:

- **`descubrir()`**: el *discovery*, y lo primero, comprobar que `issuer` es el que se pidió.
- **`pkce()`**: 64 bytes aleatorios en base64url (86 caracteres, entre los 43 y 128 del RFC 7636) y su SHA-256.
- **`abrir_vuelta()`**: un `HTTPServer` en `127.0.0.1` con el puerto `0` (el sistema da uno libre) que atiende **una** petición. Responde con `Referrer-Policy: no-referrer` (la página de "ya puedes cerrar" no debe mandar la URL con el *code* a ningún sitio) y sin escribir nada en la terminal.
- **`comprobar_vuelta()`**: `state` con `hmac.compare_digest` (comparación en tiempo constante), `iss`, y el `error` si lo hay. Solo entonces el *code*.
- **El canje**: `code_verifier` y la **misma** `redirect_uri`.
- **`validar_id_token()`**: el algoritmo de la cabecera **antes** de nada (`RS256` o fuera), la clave del JWKS por `kid` (`jwks_con_kid()` lo vuelve a pedir una vez si no está), y `jwt.decode()` con `algorithms=["RS256"]` (la lista blanca otra vez: la librería no decide por la cabecera), `audience`, `issuer`, `require` y 30 s de margen de reloj. El `nonce`, aparte.
- **El almacén**: el llavero del sistema con `keyring` (Keychain en macOS, Credential Manager en Windows, Secret Service en Linux) y, si no hay ninguno (un servidor por SSH, un contenedor), un archivo JSON en `~/.config/gastos-cli/` que **nace** con permisos `600` (`os.open` con el modo: un `chmod` después dejaría un instante en que otro usuario podría leerlo) en un directorio `700`. Es lo que hacen `gh` o `gcloud`. Solo se guarda el *refresh token*: el *access token* vive lo que dura el comando.
- **`access_token()`**: cada orden pide uno nuevo con el *refresh token* y **guarda el nuevo** (rota). Si el servidor dice `invalid_grant` (caducado, revocado, o la familia cayó por reutilización), borra el local y pide `login`. Es el precio de la rotación sin periodo de gracia: dos órdenes a la vez (un bucle con `&`, un `cron` y otra a mano) leerían el mismo *refresh token*, y el segundo canje parecería un robo y revocaría la familia. Por eso leer-canjear-guardar va bajo un cerrojo de archivo (`_de_uno_en_uno`: `flock`, o `msvcrt` en Windows), que el sistema suelta solo si el proceso muere. Lo prueba `test_dos_ordenes_a_la_vez_no_revocan_la_sesion`, con tres hilos.
- **`logout()`**: revoca el *refresh token* en el servidor (RFC 7009) antes de borrarlo: borrarlo solo de aquí dejaría vivo uno que pudo copiarse.

Ejecución real contra el servidor de desarrollo (uvicorn) (en el contenedor del curso no hay llavero; los valores aleatorios de la URL y la ruta, recortados):

```bash
uv run cli/gastos_cli.py login        # se abre el navegador: entras con demo@example.com y pulsas «Permitir»
uv run cli/gastos_cli.py hogares
uv run cli/gastos_cli.py movimientos 1
uv run cli/gastos_cli.py quien
uv run cli/gastos_cli.py gasto 1 --cuenta 1 --importe -3.20 --concepto Café
uv run cli/gastos_cli.py logout
uv run cli/gastos_cli.py hogares
```

```text
(sin llavero del sistema: el refresh token se guarda en …/gastos-cli/tokens.json, con permisos 600)
Abriendo el navegador para entrar en Gastos. Si no se abre, ve a:
http://localhost:8000/api/oauth/authorize/?response_type=code&client_id=gastos-cli&redirect_uri=http%3A%2F%2F127.0.0.1%3A43393%2Fcallback&scope=openid+email+gastos%3Aleer+gastos%3Aescribir&state=…&nonce=…&code_challenge=…&code_challenge_method=S256
Has entrado como demo@example.com.
   1  Casa demo  (admin)
2026-10-28     2150.00  NOMINA
2026-10-23      -16.23  METRO DE MADRID
2026-10-23       -5.62  FARMACIA SOL
2026-10-23      -41.89  ZARA
2026-10-23      -16.65  MERCADONA
{
  "sub": "1",
  "email": "demo@example.com",
  "email_verified": true
}
Apuntado: 2026-10-23 -3.20 Café (id 2019)
Sesión cerrada (y revocada en el servidor).
Error: No has entrado: gastos-cli login
```

```text
$ ls -la …/gastos-cli/
total 12
drwx------ 2 root root 4096 Oct 23 00:47 .
drwxr-xr-x 3 root root 4096 Oct 23 00:47 ..
-rw------- 1 root root   89 Oct 23 00:47 tokens.json
```

Ana es ADMIN de "Casa demo", pero el CLI apuntó el gasto como **MIEMBRO** (el techo de `gastos:escribir`). Hoy no se nota: lo que una aplicación puede hacer lo corta antes `scopes_por_accion` (borrar un movimiento no está delegado: 403). El techo es la segunda barrera: si mañana una vista o el agente delegan por error una acción de administrador, `RolEnHogar` y el *use case* la rechazan igualmente (§14.3).

## 17. Los tests y la contraprueba

Son muchos tests. Los que defienden algo de §4 son estos; lee cada uno con su sección al lado. Los demás son el flujo feliz, los *contract tests* y los comandos. La contraprueba de §17.7 quita cada defensa de esta tabla y comprueba que su test falla.

| Defensa | Dónde (§) | Test que la prueba | Archivo |
|---|---|---|---|
| PKCE obligatorio, solo S256 | §10 | `test_sin_code_challenge_no_hay_code`, `test_pkce_plain_no_se_acepta`, `test_el_code_sin_su_verifier_no_vale` | `test_servidor.py` |
| *Redirect URI* exacta | §13.3 | `test_una_redirect_uri_no_registrada_no_recibe_nada` | `test_servidor.py` |
| Cada cliente, solo sus *scopes*; sin *scope*, sin *token* | §13.3 | `test_un_scope_que_el_cliente_no_tiene_no_se_concede`, `test_cambiar_el_scope_en_el_formulario_no_sirve`, `test_sin_scope_no_hay_token` | `test_servidor.py` |
| Rotación y detección de reutilización del *refresh token* | §10 | `test_el_refresh_token_rota`, `test_un_refresh_token_reutilizado_revoca_toda_su_familia` | `test_servidor.py` |
| Una cuenta desactivada no renueva ni entra | §13.3, §14.1 | `test_una_cuenta_desactivada_no_renueva`, `test_el_token_de_un_usuario_desactivado_no_vale` | `test_servidor.py`, `test_api.py` |
| Sin *password grant*; *tokens* con *hash* en la BD | §10 | `test_password_no_aunque_exista_una_aplicacion_de_ese_tipo`, `test_en_la_base_de_datos_solo_el_hash_de_cada_token` | `test_servidor.py` |
| `iss` en todas las vueltas (RFC 9207) | §10, §13.4 | `test_authorization_code_con_pkce_de_principio_a_fin`, `test_cancelar_devuelve_access_denied`, `test_discovery` | `test_servidor.py` |
| *Discovery* solo con RS256 | §13.4 | `test_discovery` | `test_servidor.py` |
| Límite de intentos del *login*; la sesión del AS no llega a la API | §13.4, §10 | `test_login_con_limite_de_intentos`, `test_la_sesion_del_authorization_server_no_llega_a_la_api` | `test_servidor.py` |
| `prompt=login`, `max_age`, `prompt=none` | §3.10, §13.4 | `test_prompt_login_vuelve_a_pedir_la_contrasena_aunque_haya_sesion`, `test_max_age_vencido_vuelve_a_pedir_la_contrasena`, `test_prompt_none_sin_pantallas` | `test_servidor.py` |
| El consentimiento no lo decide la URL | §13.4 | `test_approval_prompt_de_la_url_no_se_salta_el_consentimiento` | `test_servidor.py` |
| *Scope* en la API, cerrado por defecto | §14.1, §14.3 | `test_crear_un_movimiento_exige_scope_y_rol`, `test_sin_gastos_leer_no_se_lee`, `test_lo_que_no_se_delega_no_se_hace_con_ningun_scope` | `test_api.py` |
| *Scope* ∩ rol (`Actor` limitado) | §14.2 | `test_ningun_scope_da_poderes_de_administrador` | `finanzas/…/test_oauth.py` |
| CLI: `state`, `iss`, *issuer* del *discovery* | §16 | `test_una_vuelta_con_otro_state_se_rechaza`, `test_una_vuelta_de_otro_servidor_se_rechaza`, `test_un_discovery_de_otro_emisor_se_rechaza` | `test_cli.py` |
| CLI: el ID token (`aud`, `nonce`, `alg`, `kid`, `at_hash`) | §3.8, §16 | `test_claims_que_no_cuadran`, `test_alg_none_se_rechaza`, `test_hs256_firmado_con_la_clave_publica_se_rechaza`, `test_un_kid_desconocido_o_una_firma_de_otra_clave`, `test_at_hash_si_viene_se_comprueba` | `test_cli.py` |
| CLI: una orden cada vez; el archivo `600` | §16 | `test_dos_ordenes_a_la_vez_no_revocan_la_sesion`, `test_el_almacen_sin_llavero_es_un_archivo_600` | `test_cli.py` |

### 17.1 Dominio y aplicación, sin base de datos

```python
# backend/core/tests/domain/vo/test_delegacion.py
"""Actor.limitado_a y Delegacion (módulos 87 y 90), sin base de datos."""

import pytest

from core.domain.enums.rol import Rol
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from core.domain.vo.actor import Actor
from core.domain.vo.delegacion import Delegacion


@pytest.mark.parametrize(
    "rol, techo, efectivo",
    [
        (Rol.ADMIN, Rol.MIEMBRO, Rol.MIEMBRO),  # el scope limita
        (Rol.ADMIN, Rol.LECTOR, Rol.LECTOR),
        (Rol.LECTOR, Rol.MIEMBRO, Rol.LECTOR),  # el rol limita: un scope no da permisos
        (Rol.MIEMBRO, Rol.MIEMBRO, Rol.MIEMBRO),
    ],
)
def test_una_aplicacion_puede_la_interseccion_del_rol_y_sus_scopes(rol, techo, efectivo):
    assert Actor(7, rol).limitado_a(techo) == Actor(7, efectivo)


def test_sin_techo_no_puede_nada():
    with pytest.raises(SinPermisoException):
        Actor(7, Rol.ADMIN).limitado_a(None)


def test_el_actor_limitado_no_pasa_lo_que_su_rol_si():
    Actor(7, Rol.ADMIN).exigir(Rol.ADMIN)
    with pytest.raises(SinPermisoException):
        Actor(7, Rol.ADMIN).limitado_a(Rol.MIEMBRO).exigir(Rol.ADMIN)


def test_delegacion():
    d = Delegacion("gastos-cli", frozenset({"openid", "gastos:leer"}), Rol.LECTOR)
    assert d.permite("gastos:leer") and not d.permite("gastos:escribir")
```

```python
# backend/oauth/tests/domain/bo/test_cliente_nuevo.py
"""Las reglas de los clientes y los scopes (módulo 90), sin base de datos."""

import pytest

from core.domain.enums.rol import Rol
from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.client_id_no_valido_exception import ClientIdNoValidoException
from oauth.domain.exceptions.nombre_obligatorio_exception import NombreObligatorioException
from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException
from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
from oauth.domain.services.redirect_uris import validar_redirect_uri
from oauth.domain.services.scopes import techo

NATIVA, WEB, SERVICIO = TipoCliente.NATIVA, TipoCliente.WEB, TipoCliente.SERVICIO


def cliente(tipo=NATIVA, scopes=("openid", "gastos:leer"), redirect_uris=("http://127.0.0.1/callback",), **otros):
    return ClienteNuevo(nombre=otros.pop("nombre", "CLI"), tipo=tipo, scopes=frozenset(scopes),
                        redirect_uris=redirect_uris, **otros)  # fmt: skip


@pytest.mark.parametrize(
    "uri",
    ["https://app.example.com/callback", "http://127.0.0.1/callback", "http://[::1]:8080/cb", "https://x.com/cb?a=1"],
)
def test_redirect_uris_validas(uri):
    assert validar_redirect_uri(uri) == uri


@pytest.mark.parametrize(
    "uri",
    [
        "http://localhost/callback",  # RFC 8252 §8.3: localhost puede no ser esta máquina
        "http://app.example.com/callback",  # el code viajaría sin cifrar
        "https://app.example.com/callback#fragmento",  # RFC 6749 §3.1.2
        "https://*.example.com/callback",  # sin comodines: comparación exacta
        "/callback",  # relativa
        "com.gastos.app:/callback",  # esquemas propios: no los usa ningún cliente de Gastos
        "javascript:alert(1)",
    ],
)
def test_redirect_uris_no_validas(uri):
    with pytest.raises(RedirectUriNoValidaException):
        validar_redirect_uri(uri)


def test_tipos():
    assert not NATIVA.confidencial and WEB.confidencial and SERVICIO.confidencial
    assert NATIVA.con_usuario and WEB.con_usuario and not SERVICIO.con_usuario


def test_un_cliente_con_usuario_solo_pide_scopes_del_usuario():
    cliente(scopes=("openid", "email", "profile", "gastos:leer", "gastos:escribir"))
    for scopes in [("openid", "operaciones:leer"), ("openid", "admin"), ()]:
        with pytest.raises(ScopesNoValidosException):
            cliente(scopes=scopes)


def test_un_servicio_no_tiene_usuario_ni_redirect():
    cliente(SERVICIO, scopes=("operaciones:leer",), redirect_uris=())
    with pytest.raises(ScopesNoValidosException):
        cliente(SERVICIO, scopes=("openid",), redirect_uris=())  # sin usuario no hay identidad que dar
    with pytest.raises(ScopesNoValidosException):
        cliente(SERVICIO, scopes=("gastos:leer",), redirect_uris=())  # ni en nombre de quién actuar
    with pytest.raises(RedirectUriNoValidaException):
        cliente(SERVICIO, scopes=("operaciones:leer",))


def test_un_cliente_con_usuario_necesita_redirect():
    with pytest.raises(RedirectUriNoValidaException):
        cliente(WEB, redirect_uris=())


def test_nombre_y_client_id():
    with pytest.raises(NombreObligatorioException):
        cliente(nombre="  ")
    with pytest.raises(ClientIdNoValidoException):
        cliente(client_id="con espacios")
    assert cliente(client_id="gastos-cli").client_id == "gastos-cli"


def test_el_techo_de_los_scopes():
    assert techo({"openid", "gastos:leer"}) == Rol.LECTOR
    assert techo({"gastos:leer", "gastos:escribir"}) == Rol.MIEMBRO
    assert techo({"openid", "email"}) is None
    assert techo({"operaciones:leer"}) is None
```

```python
# oauth/tests/fakes/cliente_command_repository_fake.py — IClienteCommandRepository en memoria (módulo 90)
import secrets

from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
from oauth.domain.vo.credenciales import Credenciales


class ClienteCommandRepositoryFake(IClienteCommandRepository):
    def __init__(self):
        self.clientes: dict[str, object] = {}

    def existe(self, client_id):
        return client_id in self.clientes

    def crear(self, cliente):
        client_id = cliente.client_id or secrets.token_urlsafe(30)
        if client_id in self.clientes:
            raise ClienteYaExisteException()
        self.clientes[client_id] = cliente
        return Credenciales(client_id, secrets.token_urlsafe(48) if cliente.tipo.confidencial else None)
```

```python
# backend/oauth/tests/fakes/mundo.py
"""Los fakes del authorization server y los use cases montados con ellos (módulo 90). Contract tests:
tests/infrastructure/database/repositories/test_command_repositories.py."""

from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
from oauth.application.registrar_cliente_use_case.registrar_cliente_use_case import RegistrarClienteUseCase
from oauth.tests.fakes.cliente_command_repository_fake import ClienteCommandRepositoryFake


class Mundo:
    def __init__(self):
        self.clientes = ClienteCommandRepositoryFake()
        self.uow = UnidadDeTrabajoFake(self.clientes)
        self.registrar = RegistrarClienteUseCase(clientes=self.clientes, uow=self.uow)
```

```python
# backend/oauth/tests/application/test_registrar_cliente_use_case.py
"""Registrar un cliente (módulo 90), con fakes."""

import pytest

from oauth.application.registrar_cliente_use_case.dtos.registrar_cliente_input_dto import RegistrarClienteInputDTO
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
from oauth.tests.fakes.mundo import Mundo


def cmd(**cambios):
    datos = dict(nombre="CLI", tipo=TipoCliente.NATIVA, scopes=frozenset({"openid", "gastos:leer"}),
                 redirect_uris=("http://127.0.0.1/callback",), client_id="gastos-cli")  # fmt: skip
    return RegistrarClienteInputDTO(**(datos | cambios))


def test_un_cliente_nativo_no_tiene_secreto():
    m = Mundo()
    credenciales = m.registrar.ejecutar(cmd())
    assert credenciales.client_id == "gastos-cli" and credenciales.client_secret is None
    assert m.uow.confirmadas == 1


def test_un_cliente_confidencial_recibe_su_secreto_una_vez():
    m = Mundo()
    credenciales = m.registrar.ejecutar(
        cmd(tipo=TipoCliente.SERVICIO, scopes=frozenset({"operaciones:leer"}), redirect_uris=(), client_id=None)
    )
    assert len(credenciales.client_secret) > 40 and len(credenciales.client_id) > 20  # client_id aleatorio


def test_el_client_id_no_se_repite():
    m = Mundo()
    m.registrar.ejecutar(cmd())
    with pytest.raises(ClienteYaExisteException):
        m.registrar.ejecutar(cmd(nombre="Otra"))
    assert len(m.clientes.clientes) == 1


def test_las_reglas_antes_de_tocar_nada():
    m = Mundo()
    with pytest.raises(ScopesNoValidosException):
        m.registrar.ejecutar(cmd(scopes=frozenset({"openid", "operaciones:leer"})))
    assert m.clientes.clientes == {} and m.uow.confirmadas == 0
```

### 17.2 El flujo, paso a paso, para los tests

`flujo.py` es lo que hace un cliente, con el `Client` de Django en vez de un navegador: los demás tests lo usan para obtener *tokens* de verdad.

```python
# backend/oauth/tests/infrastructure/flujo.py
"""El flujo authorization code + PKCE paso a paso, para los tests (módulo 90). Con el Client de Django: sin navegador."""

import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlsplit

from django.test import Client

from oauth.application.registrar_cliente_use_case.dtos.registrar_cliente_input_dto import RegistrarClienteInputDTO
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.infrastructure import container

REDIRECT = "http://127.0.0.1/callback"  # la registrada; en cada petición, con un puerto (RFC 8252 §7.3)
REDIRECT_CON_PUERTO = "http://127.0.0.1:53682/callback"
SCOPES_CLI = "openid email profile gastos:leer gastos:escribir"


def registrar(
    client_id="gastos-cli", tipo=TipoCliente.NATIVA, scopes=SCOPES_CLI, redirect_uris=(REDIRECT,), nombre=None
):
    cmd = RegistrarClienteInputDTO(
        nombre or client_id, tipo, frozenset(scopes.split()), tuple(redirect_uris), client_id
    )
    return container.registrar_cliente().ejecutar(cmd)


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def peticion(challenge, **cambios) -> dict:
    """Los parámetros de GET /authorize. `cambios` con valor None quita ese parámetro."""
    params = {
        "response_type": "code",
        "client_id": "gastos-cli",
        "redirect_uri": REDIRECT_CON_PUERTO,
        "scope": "openid email gastos:leer",
        "state": "estado-123",
        "nonce": "nonce-456",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    params.update(cambios)
    return {k: v for k, v in params.items() if v is not None}


def consentir(navegador: Client, params: dict, permitir=True, **trampas):
    """GET /authorize (la pantalla) y POST con lo que lleva el formulario, como haría el navegador.
    `trampas`: campos ocultos del formulario cambiados a mano (lo que podría hacer un usuario malicioso)."""
    pantalla = navegador.get("/api/oauth/authorize/", params)
    assert pantalla.status_code == 200, pantalla.content[:300]
    datos = {k: v for k, v in pantalla.context["form"].initial.items() if v is not None} | trampas
    if permitir:
        datos["allow"] = "on"
    return navegador.post("/api/oauth/authorize/", datos)


def vuelta(respuesta) -> dict:
    """Los parámetros con los que el servidor devuelve al navegador a la redirect URI."""
    assert respuesta.status_code == 302, respuesta.content[:300]
    return {k: v[0] for k, v in parse_qs(urlsplit(respuesta.headers["Location"]).query).items()}


def canjear(code, verifier, redirect_uri=REDIRECT_CON_PUERTO, client_id="gastos-cli", **extra):
    datos = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "client_id": client_id}
    if verifier is not None:
        datos["code_verifier"] = verifier
    return Client().post("/api/oauth/token/", datos | extra)


def refrescar(refresh_token, client_id="gastos-cli"):
    datos = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id}
    return Client().post("/api/oauth/token/", datos)


def tokens(usuario, scope="openid email gastos:leer", client_id="gastos-cli") -> dict:
    """El flujo entero (el usuario ya ha entrado y consiente): la respuesta del token endpoint."""
    navegador = Client()
    navegador.force_login(usuario)
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge, scope=scope, client_id=client_id)))["code"]
    respuesta = canjear(code, verifier, client_id=client_id)
    assert respuesta.status_code == 200, respuesta.content
    return respuesta.json()
```

### 17.3 El *authorization server*: cada defensa, con su test negativo

```python
# backend/oauth/tests/infrastructure/web/test_servidor.py
"""El authorization server (módulo 90): el flujo, y cada defensa con su test negativo."""

import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from django.contrib.auth.hashers import check_password
from django.test import Client
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, RefreshToken

from conftest import UsuarioFactory
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.models import ClienteOAuth
from oauth.tests.infrastructure.flujo import canjear, consentir, peticion, pkce, refrescar, registrar, tokens, vuelta

pytestmark = pytest.mark.django_db
EMISOR = "http://localhost:8000/api/oauth"


@pytest.fixture
def cli():
    return registrar()


@pytest.fixture
def ana():
    return UsuarioFactory(email="ana@example.com", nombre="Ana", apellidos="García")


@pytest.fixture
def navegador(ana):
    c = Client()
    c.force_login(ana)
    return c


def jwks():
    return Client().get("/api/oauth/.well-known/jwks.json").json()


def verificar(id_token, audience="gastos-cli"):
    """Lo que hace un cliente: la firma con la clave del JWKS de su kid, y los claims (como cli/gastos_cli.py)."""
    kid = jwt.get_unverified_header(id_token)["kid"]
    clave = next(k for k in jwks()["keys"] if k["kid"] == kid)
    return jwt.decode(id_token, jwt.PyJWK(clave).key, algorithms=["RS256"], audience=audience, issuer=EMISOR)


# ── El flujo entero ──
def test_authorization_code_con_pkce_de_principio_a_fin(cli, ana):
    navegador = Client()
    verifier, challenge = pkce()
    params = peticion(challenge, scope="openid email profile gastos:leer")

    # 1. Sin sesión en el authorization server: al login, que vuelve aquí después
    r = navegador.get("/api/oauth/authorize/", params)
    assert r.status_code == 302 and r.headers["Location"].startswith("/api/oauth/login/?next=/api/oauth/authorize/")
    r = navegador.post(r.headers["Location"], {"username": "ana@example.com", "password": "clave-segura-123"})
    assert r.status_code == 302 and r.headers["Location"].startswith("/api/oauth/authorize/?")

    # 2. La pantalla de consentimiento y "Permitir": vuelta a la redirect URI con el code, el state y el iss
    params_vuelta = vuelta(consentir(navegador, params))
    assert params_vuelta["state"] == "estado-123"
    assert params_vuelta["iss"] == EMISOR  # RFC 9207

    # 3. El code + el verifier → los tokens
    r = canjear(params_vuelta["code"], verifier)
    assert r.status_code == 200
    t = r.json()
    assert t["token_type"] == "Bearer" and t["expires_in"] == 600
    assert t["access_token"].startswith("gst_at_") and t["refresh_token"].startswith("gst_rt_")
    assert set(t["scope"].split()) == {"openid", "email", "profile", "gastos:leer"}

    # 4. El ID token: firmado con la clave del JWKS y con los claims de esta petición
    claims = verificar(t["id_token"])
    assert claims["sub"] == str(ana.pk) and claims["aud"] == "gastos-cli" and claims["iss"] == EMISOR
    assert claims["nonce"] == "nonce-456"
    assert claims["exp"] - claims["iat"] == 600 and claims["auth_time"] <= claims["iat"]
    assert claims["email"] == "ana@example.com" and claims["email_verified"] is True
    assert claims["name"] == "Ana García" and claims["locale"] == "es"
    # at_hash (OIDC Core §3.1.3.6): la mitad izquierda del SHA-256 del access token, que queda atado al ID token
    mitad = hashlib.sha256(t["access_token"].encode()).digest()[:16]
    assert claims["at_hash"] == base64.urlsafe_b64encode(mitad).rstrip(b"=").decode()

    # 5. /userinfo con el access token: los mismos claims (los de sus scopes)
    info = Client().get("/api/oauth/userinfo/", HTTP_AUTHORIZATION=f"Bearer {t['access_token']}").json()
    assert info["sub"] == str(ana.pk) and info["email"] == "ana@example.com" and info["given_name"] == "Ana"


def test_los_claims_salen_solo_con_su_scope(cli, ana):
    claims = verificar(tokens(ana, scope="openid gastos:leer")["id_token"])
    assert "email" not in claims and "name" not in claims  # sin email ni profile, solo el sub


def test_en_la_base_de_datos_solo_el_hash_de_cada_token(cli, ana):
    t = tokens(ana)
    acceso = AccessToken.objects.get()
    assert acceso.token == "" and acceso.token_checksum != t["access_token"]  # RFC 9700 §4: robar la BD no basta
    assert RefreshToken.objects.get().token == ""


# ── Discovery y JWKS ──
def test_discovery(cli):
    meta = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert meta["issuer"] == EMISOR
    assert meta["authorization_endpoint"] == f"{EMISOR}/authorize/"
    assert meta["token_endpoint"] == f"{EMISOR}/token/"
    assert meta["jwks_uri"] == f"{EMISOR}/.well-known/jwks.json"
    assert meta["revocation_endpoint"] == f"{EMISOR}/revoke_token/"
    assert meta["response_types_supported"] == ["code"]  # ni implicit ni hybrid
    assert meta["code_challenge_methods_supported"] == ["S256"]  # ni "plain"
    assert meta["id_token_signing_alg_values_supported"] == ["RS256"]
    assert meta["authorization_response_iss_parameter_supported"] is True
    assert {"email", "email_verified", "name"} <= set(meta["claims_supported"])


def test_el_jwks_publica_la_clave_publica_y_nada_mas(cli, ana):
    (clave,) = jwks()["keys"]
    assert clave["kty"] == "RSA" and clave["alg"] == "RS256" and clave["use"] == "sig"
    assert not {"d", "p", "q", "dp", "dq", "qi"} & set(clave)  # ninguna parte de la clave privada
    cabecera = jwt.get_unverified_header(tokens(ana)["id_token"])
    assert cabecera["kid"] == clave["kid"] and cabecera["alg"] == "RS256"


# ── PKCE ──
def test_sin_code_challenge_no_hay_code(cli, navegador):
    r = navegador.get("/api/oauth/authorize/", peticion(None, code_challenge_method=None))
    assert vuelta(r)["error"] == "invalid_request"  # con la redirect URI ya validada, el error vuelve al cliente


def test_pkce_plain_no_se_acepta(cli, navegador):
    verifier, _ = pkce()
    r = consentir(navegador, peticion(verifier, code_challenge_method="plain"))
    assert vuelta(r)["error"] == "invalid_request"


@pytest.mark.parametrize("verifier", ["otro-verifier-" + "x" * 40, None], ids=["incorrecto", "ausente"])
def test_el_code_sin_su_verifier_no_vale(cli, navegador, verifier):
    """Quien intercepta el code (otra app que escucha en el mismo puerto, un log, un Referer) no tiene el verifier."""
    _, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge)))["code"]
    r = canjear(code, verifier)
    assert r.status_code == 400 and r.json()["error"] in ("invalid_grant", "invalid_request")
    assert not AccessToken.objects.exists()


# ── El code ──
def test_un_code_solo_se_canjea_una_vez(cli, navegador):
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge)))["code"]
    assert canjear(code, verifier).status_code == 200
    r = canjear(code, verifier)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_el_code_caduca_en_60_segundos(cli, navegador, time_machine):
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge)))["code"]
    time_machine.move_to(timezone.now() + timedelta(seconds=61))
    assert canjear(code, verifier).json()["error"] == "invalid_grant"


def test_el_code_de_un_cliente_no_lo_canjea_otro(cli, navegador):
    registrar("otra-app", redirect_uris=("https://otra.example.com/callback",))
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge)))["code"]
    r = canjear(code, verifier, redirect_uri="https://otra.example.com/callback", client_id="otra-app")
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_el_canje_lleva_la_misma_redirect_uri_que_la_peticion(cli, navegador):
    """Sin esto, un atacante podría inyectar en su sesión un code robado que se emitió para otra redirect URI."""
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge)))["code"]
    r = canjear(code, verifier, redirect_uri="http://127.0.0.1:9999/otra")
    assert r.status_code == 400 and r.json()["error"] in ("invalid_request", "invalid_grant")


# ── Redirect URI: exacta (salvo el puerto de loopback, RFC 8252) ──
@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://127.0.0.1:53682/otra-ruta",
        "http://127.0.0.1:53682/callback?extra=1",  # parámetros que no estaban registrados
        "http://localhost:53682/callback",  # localhost no es 127.0.0.1
        "https://127.0.0.1/callback",
        "https://atacante.example.com/callback",  # open redirect: el code iría a otro sitio
        "http://127.0.0.1.atacante.example.com/callback",
    ],
)
def test_una_redirect_uri_no_registrada_no_recibe_nada(cli, navegador, redirect_uri):
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge, redirect_uri=redirect_uri))
    # NO redirige (sería mandar el error, o el code, a quien no es): una página de error en el propio servidor
    assert r.status_code == 400 and "Location" not in r.headers
    assert b"Esta petici\xc3\xb3n no es v\xc3\xa1lida" in r.content


def test_el_puerto_de_loopback_puede_cambiar(cli, navegador):
    _, challenge = pkce()
    for puerto in (1024, 53682, 65000):
        r = consentir(navegador, peticion(challenge, redirect_uri=f"http://127.0.0.1:{puerto}/callback"))
        assert r.headers["Location"].startswith(f"http://127.0.0.1:{puerto}/callback?code=")


def test_un_cliente_desconocido_no_redirige(navegador):
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge, client_id="no-existe"))
    assert r.status_code == 400 and "Location" not in r.headers


# ── Scopes y consentimiento ──
def test_un_scope_que_el_cliente_no_tiene_no_se_concede(cli, navegador):
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge, scope="openid operaciones:leer"))
    assert vuelta(r)["error"] == "invalid_scope"


def test_sin_scope_no_hay_token(cli, navegador):
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge, scope=None))
    assert vuelta(r)["error"] == "invalid_scope"


def test_cambiar_el_scope_en_el_formulario_no_sirve(cli, navegador):
    """Los datos de la petición viajan en campos ocultos del formulario: el POST se vuelve a validar entero."""
    _, challenge = pkce()
    r = consentir(navegador, peticion(challenge), scope="openid operaciones:leer")
    assert vuelta(r)["error"] == "invalid_scope"
    assert not AccessToken.objects.exists()


def test_cancelar_devuelve_access_denied(cli, navegador):
    _, challenge = pkce()
    r = consentir(navegador, peticion(challenge), permitir=False)
    assert vuelta(r) == {"error": "access_denied", "state": "estado-123", "iss": EMISOR}


def test_la_pantalla_de_consentimiento(cli, navegador):
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge))
    html = r.content.decode()
    assert "«gastos-cli» quiere acceder a tu cuenta" in html and "ana@example.com" in html
    assert "Ver los movimientos, las cuentas y el resumen de tus hogares" in html
    assert r.headers["X-Frame-Options"] == "DENY"  # no se puede meter en un iframe (clickjacking)


def test_el_consentimiento_exige_el_token_csrf(cli, ana):
    """Sin CSRF, una página cualquiera podría enviar "Permitir" en nombre de un usuario con la sesión abierta."""
    navegador = Client(enforce_csrf_checks=True)
    navegador.force_login(ana)
    _, challenge = pkce()
    datos = navegador.get("/api/oauth/authorize/", peticion(challenge)).context["form"].initial
    r = navegador.post("/api/oauth/authorize/", {k: v for k, v in datos.items() if v is not None} | {"allow": "on"})
    assert r.status_code == 403


# ── Volver a autenticar: prompt=login (OIDC Core §3.1.2.3) y max_age (§3.1.2.1) ──
def al_login(respuesta) -> dict:
    """Adónde vuelve el login: los parámetros de la petición de autorización que lleva en `next`."""
    assert respuesta.status_code == 302 and respuesta["Location"].startswith("/api/oauth/login/?next="), respuesta
    siguiente = parse_qs(urlsplit(respuesta["Location"]).query)["next"][0]
    assert siguiente.startswith("/api/oauth/authorize/?")
    return {k: v[0] for k, v in parse_qs(urlsplit(siguiente).query).items()}


def test_max_age_vencido_vuelve_a_pedir_la_contrasena(cli, ana, time_machine):
    navegador = Client()
    navegador.post("/api/oauth/login/", {"username": "ana@example.com", "password": "clave-segura-123"})
    time_machine.move_to(timezone.now() + timedelta(hours=3))
    verifier, challenge = pkce()
    vuelve = al_login(navegador.get("/api/oauth/authorize/", peticion(challenge, max_age="3600")))
    assert "max_age" not in vuelve and vuelve["state"] == "estado-123"  # la misma petición; max_age, ya cumplido
    assert "_auth_user_id" not in navegador.session  # la sesión vieja, cerrada: el login no la reutiliza
    navegador.post("/api/oauth/login/", {"username": "ana@example.com", "password": "clave-segura-123"})
    code = vuelta(consentir(navegador, vuelve))["code"]
    claims = verificar(canjear(code, verifier).json()["id_token"])
    assert timezone.now().timestamp() - claims["auth_time"] < 60  # el auth_time es el del login de ahora


def test_max_age_dentro_de_plazo_no_pide_nada(cli, navegador):
    _, challenge = pkce()
    assert navegador.get("/api/oauth/authorize/", peticion(challenge, max_age="3600")).status_code == 200


def test_prompt_login_vuelve_a_pedir_la_contrasena_aunque_haya_sesion(cli, navegador):
    _, challenge = pkce()
    vuelve = al_login(navegador.get("/api/oauth/authorize/", peticion(challenge, prompt="login")))
    assert "prompt" not in vuelve
    assert navegador.get("/api/oauth/login/").status_code == 200  # la pantalla del login, no la vuelta directa


def test_prompt_none_sin_pantallas(cli, ana, navegador, time_machine):
    """prompt=none: el cliente no quiere pantallas. Sin sesión (o con una demasiado antigua), login_required; con
    sesión, consent_required: Gastos pregunta siempre."""
    _, challenge = pkce()
    sin_sesion = Client().get("/api/oauth/authorize/", peticion(challenge, prompt="none"))
    assert vuelta(sin_sesion) == {"error": "login_required", "state": "estado-123", "iss": EMISOR}
    con_sesion = navegador.get("/api/oauth/authorize/", peticion(challenge, prompt="none"))
    assert vuelta(con_sesion)["error"] == "consent_required"
    time_machine.move_to(timezone.now() + timedelta(hours=3))
    antigua = navegador.get("/api/oauth/authorize/", peticion(challenge, prompt="none", max_age="60"))
    assert vuelta(antigua)["error"] == "login_required"
    otra_uri = navegador.get(
        "/api/oauth/authorize/", peticion(challenge, prompt="none", redirect_uri="https://malo.example/")
    )
    assert otra_uri.status_code == 400  # a una redirect URI que no es del cliente, nada: ni el error


def test_un_max_age_que_no_es_un_numero_es_invalid_request(cli, navegador):
    _, challenge = pkce()
    assert (
        vuelta(navegador.get("/api/oauth/authorize/", peticion(challenge, max_age="-1")))["error"] == "invalid_request"
    )


def test_approval_prompt_de_la_url_no_se_salta_el_consentimiento(cli, ana, navegador):
    """DOT haría caso de ?approval_prompt=auto (sin pantalla si ya hay un token vivo con esos scopes): quien manda
    la URL no decide si se pregunta."""
    tokens(ana)  # ya le dio acceso una vez: hay un access token vivo
    _, challenge = pkce()
    r = navegador.get("/api/oauth/authorize/", peticion(challenge, approval_prompt="auto"))
    assert r.status_code == 200 and "quiere acceder a tu cuenta" in r.content.decode()


# ── El login del authorization server ──
def test_login_incorrecto(cli, ana):
    r = Client().post("/api/oauth/login/", {"username": "ana@example.com", "password": "mala"})
    assert r.status_code == 200 and "Email o contraseña incorrectos." in r.content.decode()


def test_login_con_limite_de_intentos(cli, ana):
    navegador = Client()
    for _ in range(5):
        navegador.post("/api/oauth/login/", {"username": "ana@example.com", "password": "mala"})
    r = navegador.post("/api/oauth/login/", {"username": "ana@example.com", "password": "clave-segura-123"})
    assert r.status_code == 429  # ni con la buena: 5 por minuto (el mismo límite que el login de la API)


def test_la_sesion_del_authorization_server_no_llega_a_la_api(cli, ana):
    navegador = Client()
    navegador.post("/api/oauth/login/", {"username": "ana@example.com", "password": "clave-segura-123"})
    galleta = navegador.cookies["sessionid"]
    assert galleta["path"] == "/api/oauth/" and galleta["httponly"]
    assert galleta["samesite"] == "Lax"  # la vuelta desde otra app es una navegación: Strict la perdería


# ── Grants que no existen aquí ──
def test_implicit_no(cli, navegador):
    _, challenge = pkce()
    for response_type in ("token", "id_token", "id_token token", "code id_token"):
        r = navegador.get("/api/oauth/authorize/", peticion(challenge, response_type=response_type))
        assert "access_token" not in r.headers.get("Location", "")
        assert r.status_code in (302, 400) and ("error=" in r.headers.get("Location", "") or r.status_code == 400)


def test_password_no_aunque_exista_una_aplicacion_de_ese_tipo(ana):
    """El dominio no deja registrar clientes "password"; aunque alguien cree uno con el ORM (con sus scopes), el
    servidor lo rechaza: el password grant da la contraseña del usuario a la aplicación (OAuth 2.1 lo elimina)."""
    vieja = Application.objects.create(
        client_id="vieja", client_type="confidential", authorization_grant_type="password",
        client_secret="secreto", name="Vieja",
    )  # fmt: skip
    ClienteOAuth.objects.create(aplicacion=vieja, tipo="web", scopes=["gastos:leer"])
    r = Client().post(
        "/api/oauth/token/",
        {
            "grant_type": "password",
            "username": "ana@example.com",
            "password": "clave-segura-123",
            "scope": "gastos:leer",
        },
        HTTP_AUTHORIZATION="Basic " + base64.b64encode(b"vieja:secreto").decode(),
    )
    assert r.status_code == 400 and "access_token" not in r.json()


# ── Refresh token: rotación y detección de reutilización ──
def test_el_refresh_token_rota(cli, ana):
    t1 = tokens(ana)
    r = refrescar(t1["refresh_token"])
    assert r.status_code == 200
    t2 = r.json()
    assert t2["refresh_token"] != t1["refresh_token"] and t2["access_token"] != t1["access_token"]
    assert refrescar(t2["refresh_token"]).status_code == 200


def test_un_refresh_token_reutilizado_revoca_toda_su_familia(cli, ana):
    """El viejo solo lo puede tener alguien que lo ha copiado: se corta la sesión entera (la del ladrón y la buena)."""
    t1 = tokens(ana)
    t2 = refrescar(t1["refresh_token"]).json()
    assert refrescar(t1["refresh_token"]).json()["error"] == "invalid_grant"  # el viejo, otra vez
    assert refrescar(t2["refresh_token"]).json()["error"] == "invalid_grant"  # y el nuevo ya tampoco vale
    r = Client().get("/api/oauth/userinfo/", HTTP_AUTHORIZATION=f"Bearer {t2['access_token']}")
    assert r.status_code == 401  # ni su access token


def test_una_cuenta_desactivada_no_renueva(cli, ana):
    t = tokens(ana)
    ana.is_active = False
    ana.save(update_fields=["is_active"])
    assert refrescar(t["refresh_token"]).json()["error"] == "invalid_grant"


def test_el_refresh_token_de_un_cliente_no_lo_usa_otro(cli, ana):
    registrar("otra-app", redirect_uris=("https://otra.example.com/callback",))
    t = tokens(ana)
    assert refrescar(t["refresh_token"], client_id="otra-app").json()["error"] == "invalid_grant"


# ── Revocación (RFC 7009) ──
def test_revocar_el_refresh_token_corta_la_sesion(cli, ana):
    t = tokens(ana)
    r = Client().post(
        "/api/oauth/revoke_token/",
        {"token": t["refresh_token"], "token_type_hint": "refresh_token", "client_id": "gastos-cli"},
    )
    assert r.status_code == 200
    assert refrescar(t["refresh_token"]).json()["error"] == "invalid_grant"
    assert Client().get("/api/oauth/userinfo/", HTTP_AUTHORIZATION=f"Bearer {t['access_token']}").status_code == 401


def test_un_cliente_no_revoca_los_tokens_de_otro(cli, ana):
    registrar("otra-app", redirect_uris=("https://otra.example.com/callback",))
    t = tokens(ana)
    r = Client().post("/api/oauth/revoke_token/", {"token": t["refresh_token"], "client_id": "otra-app"})
    assert r.status_code == 200  # DOT trata el token ajeno como inexistente (RFC 7009 §2.2): 200
    assert refrescar(t["refresh_token"]).status_code == 200  # …pero no lo ha revocado


# ── Client credentials: un servicio, sin usuario ──
def test_client_credentials(ana):
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    basic = base64.b64encode(f"monitor:{monitor.client_secret}".encode()).decode()
    r = Client().post(
        "/api/oauth/token/",
        {"grant_type": "client_credentials", "scope": "operaciones:leer"},
        HTTP_AUTHORIZATION=f"Basic {basic}",
    )
    assert r.status_code == 200
    t = r.json()
    assert "refresh_token" not in t and "id_token" not in t  # sin usuario: ni refresh ni identidad
    assert AccessToken.objects.get().user is None


def test_client_credentials_exige_el_secreto(ana):
    registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    basic = base64.b64encode(b"monitor:no-es-el-secreto").decode()
    r = Client().post("/api/oauth/token/", {"grant_type": "client_credentials"}, HTTP_AUTHORIZATION=f"Basic {basic}")
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"


def test_un_cliente_nativo_no_puede_usar_client_credentials(cli):
    r = Client().post("/api/oauth/token/", {"grant_type": "client_credentials", "client_id": "gastos-cli"})
    assert r.status_code in (400, 401) and "access_token" not in json.loads(r.content)


def test_el_secreto_se_guarda_con_hash(ana):
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    guardado = Application.objects.get(client_id="monitor").client_secret
    assert guardado != monitor.client_secret and check_password(monitor.client_secret, guardado)  # como una contraseña
```

Los de «Volver a autenticar» hacen lo que haría un cliente que pide `max_age` o `prompt=login`: con `time_machine`, una sesión de hace tres horas; luego, el login otra vez, el consentimiento y el canje, hasta comprobar en el ID token que el `auth_time` es el de ahora.

### 17.4 La API: *scope* Y rol, y lo que un *token* no abre

```python
# backend/oauth/tests/infrastructure/api/test_api.py
"""La API de Gastos como resource server (módulo 90): scopes Y rol en el hogar, y lo que un token OAuth no abre."""

import base64
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone
from rest_framework.test import APIClient

from conftest import CuentaFactory, MovimientoFactory
from finanzas.models import Movimiento
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.tests.infrastructure.flujo import registrar, tokens

pytestmark = pytest.mark.django_db
TODO = "openid gastos:leer gastos:escribir"


@pytest.fixture
def escenario(hogar_con_roles):
    registrar()
    hogar, roles = hogar_con_roles
    return hogar, roles, CuentaFactory(hogar=hogar, nombre="Común")


def con_token(access_token) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return c


def url(hogar, recurso="movimientos"):
    return f"/api/v1/hogares/{hogar.pk}/{recurso}/"


def gasto(cuenta):
    return {"fecha": "2026-10-01", "importe": "-12.50", "concepto": "Pan", "cuenta": cuenta.pk}


# ── La intersección: lo que permite el scope Y lo que permite el rol ──
@pytest.mark.parametrize(
    "rol, scope, esperado, motivo",
    [
        ("miembro", TODO, 201, None),
        ("admin", TODO, 201, None),
        ("admin", "openid gastos:leer", 403, "insufficient_scope"),  # el rol da, el scope no
        ("lector", TODO, 403, "sin_permiso"),  # el scope da, el rol no
        ("ajeno", TODO, 404, None),  # ni siquiera sabe que el hogar existe (como siempre)
    ],
)
def test_crear_un_movimiento_exige_scope_y_rol(escenario, rol, scope, esperado, motivo):
    hogar, roles, cuenta = escenario
    t = tokens(roles[rol], scope=scope)
    r = con_token(t["access_token"]).post(url(hogar), gasto(cuenta))
    assert r.status_code == esperado, r.json()
    if motivo == "insufficient_scope":
        assert (
            r.headers["WWW-Authenticate"] == 'Bearer realm="api", error="insufficient_scope", scope="gastos:escribir"'
        )
    elif motivo:
        assert r.json()["type"] == motivo


def test_lo_creado_con_un_token_queda_a_nombre_del_usuario(escenario):
    hogar, roles, cuenta = escenario
    t = tokens(roles["miembro"], scope=TODO)
    r = con_token(t["access_token"]).post(url(hogar), gasto(cuenta))
    assert Movimiento.objects.get(pk=r.json()["id"]).creado_por == roles["miembro"]


@pytest.mark.parametrize("ruta", ["", "movimientos", "cuentas", "categorias", "dashboard"], ids=lambda r: r or "hogar")
def test_con_gastos_leer_se_lee(escenario, ruta):
    hogar, roles, _ = escenario
    c = con_token(tokens(roles["lector"], scope="openid gastos:leer")["access_token"])
    r = c.get(f"/api/v1/hogares/{hogar.pk}/{ruta}/".replace("//", "/"))
    assert r.status_code == 200, r.json()


def test_sin_gastos_leer_no_se_lee(escenario):
    hogar, roles, _ = escenario
    c = con_token(tokens(roles["admin"], scope="openid email")["access_token"])
    for ruta in ("/api/v1/hogares/", url(hogar), url(hogar, "dashboard")):
        r = c.get(ruta)
        assert (
            r.status_code == 403 and 'error="insufficient_scope", scope="gastos:leer"' in r.headers["WWW-Authenticate"]
        )


def test_lo_que_no_se_delega_no_se_hace_con_ningun_scope(escenario):
    """Editar, borrar o recategorizar movimientos, crear categorías, gestionar el hogar: solo desde la app."""
    hogar, roles, cuenta = escenario
    m = MovimientoFactory(cuenta=cuenta)
    c = con_token(tokens(roles["admin"], scope=TODO)["access_token"])
    respuestas = [
        c.delete(f"{url(hogar)}{m.pk}/"),
        c.patch(f"{url(hogar)}{m.pk}/", {"concepto": "Otro"}, headers={"If-Match": f'"{m.version}"'}),
        c.post(url(hogar, "categorias"), {"nombre": "Nueva"}),
        c.patch(f"/api/v1/hogares/{hogar.pk}/", {"nombre": "Mío"}),
        c.delete(f"/api/v1/hogares/{hogar.pk}/"),
        c.post(f"/api/v1/hogares/{hogar.pk}/miembros/invitar/", {"email": "x@example.com", "rol": "admin"}),
    ]
    assert [r.status_code for r in respuestas] == [403, 403, 403, 403, 403, 401]
    assert Movimiento.objects.filter(pk=m.pk).exists()


# ── Lo que un token OAuth no abre: la cuenta, la autenticación, el backoffice ──
@pytest.mark.parametrize(
    "metodo, ruta",
    [
        ("get", "/api/v1/auth/me/"),
        ("post", "/api/v1/auth/cambiar-password/"),
        ("post", "/api/v1/auth/refresh/"),
        ("get", "/api/v1/notificaciones/"),
        ("get", "/api/v1/backoffice/resumen/"),
        ("get", "/api/v1/backoffice/usuarios/"),
    ],
)
def test_un_token_oauth_no_sirve_para_la_cuenta_ni_el_backoffice(escenario, metodo, ruta):
    _, roles, _ = escenario
    roles["admin"].is_staff = True
    roles["admin"].save(update_fields=["is_staff"])
    c = con_token(tokens(roles["admin"], scope=TODO)["access_token"])
    r = getattr(c, metodo)(ruta)
    assert r.status_code == 401  # para estas views es un Bearer que no entienden


# ── Tokens que no valen ──
def test_token_inventado_caducado_o_revocado(escenario, time_machine):
    hogar, roles, _ = escenario
    t = tokens(roles["lector"])
    r = con_token("gst_at_inventado").get(url(hogar))
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == 'Bearer realm="api", error="invalid_token"'

    Client().post("/api/oauth/revoke_token/", {"token": t["access_token"], "client_id": "gastos-cli"})
    assert con_token(t["access_token"]).get(url(hogar)).status_code == 401

    t = tokens(roles["lector"])
    time_machine.move_to(timezone.now() + timedelta(seconds=601))
    assert con_token(t["access_token"]).get(url(hogar)).status_code == 401


def test_el_token_de_un_usuario_desactivado_no_vale(escenario):
    hogar, roles, _ = escenario
    t = tokens(roles["lector"])
    roles["lector"].is_active = False
    roles["lector"].save(update_fields=["is_active"])
    assert con_token(t["access_token"]).get(url(hogar)).status_code == 401


def test_el_token_en_la_url_no_vale(escenario):
    """RFC 9700 §4.3.2 / RFC 6750 §2.3: en la URL acaba en logs, historiales y Referer. Solo en la cabecera."""
    hogar, roles, _ = escenario
    t = tokens(roles["lector"])
    r = APIClient().get(url(hogar), {"access_token": t["access_token"]})
    assert r.status_code == 401


def test_la_spa_sigue_igual(escenario):
    """El JWT de la SPA no tiene scopes: su usuario puede todo lo que le deja su rol, como siempre."""
    hogar, roles, cuenta = escenario
    login = APIClient().post("/api/v1/auth/login/", {"email": roles["admin"].email, "password": "clave-segura-123"})
    c = con_token(login.json()["access"])
    assert c.post(url(hogar), gasto(cuenta)).status_code == 201
    assert c.patch(f"/api/v1/hogares/{hogar.pk}/", {"nombre": "Mío"}).status_code == 200


# ── Un servicio (client credentials) ──
def token_de_servicio(scope="operaciones:leer"):
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    basic = base64.b64encode(f"monitor:{monitor.client_secret}".encode()).decode()
    r = Client().post(
        "/api/oauth/token/", {"grant_type": "client_credentials", "scope": scope}, HTTP_AUTHORIZATION=f"Basic {basic}"
    )
    return r.json()["access_token"]


def test_un_servicio_lee_el_estado(escenario):
    r = con_token(token_de_servicio()).get("/api/v1/backoffice/estado/")
    assert r.status_code == 200 and "tickets_atascados" in r.json()


def test_el_estado_solo_para_servicios(escenario):
    _, roles, _ = escenario
    roles["admin"].is_staff = True
    roles["admin"].save(update_fields=["is_staff"])
    jwt_spa = APIClient().post("/api/v1/auth/login/", {"email": roles["admin"].email, "password": "clave-segura-123"})
    assert con_token(jwt_spa.json()["access"]).get("/api/v1/backoffice/estado/").status_code == 401  # ni el personal
    assert APIClient().get("/api/v1/backoffice/estado/").status_code == 401
    usuario = con_token(tokens(roles["admin"], scope=TODO)["access_token"])
    assert usuario.get("/api/v1/backoffice/estado/").status_code == 403  # un token de usuario, no de servicio


def test_un_token_de_servicio_no_actua_como_usuario(escenario):
    hogar, *_ = escenario
    c = con_token(token_de_servicio())
    assert c.get("/api/v1/hogares/").status_code == 403
    assert c.get(url(hogar)).status_code == 403


def test_openapi_documenta_el_scope_de_cada_operacion(escenario):
    esquema = APIClient().get("/api/schema/?format=json").json()
    oauth2 = esquema["components"]["securitySchemes"]["oauth2"]
    assert oauth2["flows"]["authorizationCode"]["authorizationUrl"] == "/api/oauth/authorize/"
    movimientos = esquema["paths"]["/api/v1/hogares/{hogar_pk}/movimientos/"]
    assert {"oauth2": ["gastos:escribir"]} in movimientos["post"]["security"]
    assert {"oauth2": ["gastos:leer"]} in movimientos["get"]["security"]
    detalle = esquema["paths"]["/api/v1/hogares/{hogar_pk}/movimientos/{id}/"]
    assert not any("oauth2" in s for s in detalle["delete"]["security"])  # borrar no se delega
```

En `test_lo_que_no_se_delega_no_se_hace_con_ningun_scope`, las seis respuestas son cinco 403 y un 401: las cinco primeras vistas aceptan *tokens* OAuth, pero esa acción no está en su `scopes_por_accion` (`ScopeRequerido`); `miembros` no acepta *tokens* OAuth en absoluto (no lleva `AceptaOAuth`), así que para ella es un *Bearer* que `JWTAuthentication` no entiende: 401 (§14).

```python
# backend/finanzas/tests/infrastructure/api/v1/test_oauth.py
"""Módulo 90: un token OAuth en la API de finanzas. El resto de casos, en oauth/tests/infrastructure/api/test_api.py."""

import pytest
from rest_framework.test import APIClient

from conftest import CuentaFactory, MovimientoFactory
from finanzas.infrastructure.api.v1.views.movimiento_viewset import MovimientoViewSet
from finanzas.models import Movimiento
from oauth.tests.infrastructure.flujo import registrar, tokens

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(hogar_con_roles):
    registrar()
    hogar, roles = hogar_con_roles
    return hogar, roles, CuentaFactory(hogar=hogar, nombre="Común")


def url(hogar):
    return f"/api/v1/hogares/{hogar.pk}/movimientos/"


def con_token(access_token) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return c


def test_ningun_scope_da_poderes_de_administrador(escenario, monkeypatch):
    """Defensa en profundidad: si alguien añadiera el borrado a los scopes de la view, el Actor limitado por los
    scopes (gastos:escribir → MIEMBRO) seguiría sin poder borrar, que exige ADMIN (en RolEnHogar y en el use case)."""
    hogar, roles, cuenta = escenario
    m = MovimientoFactory(cuenta=cuenta)
    monkeypatch.setattr(MovimientoViewSet, "scopes_por_accion", {"destroy": "gastos:escribir"})
    r = con_token(tokens(roles["admin"], scope="openid gastos:leer gastos:escribir")["access_token"]).delete(
        f"{url(hogar)}{m.pk}/"
    )
    assert r.status_code == 403 and r.json()["type"] == "sin_permiso"
    assert Movimiento.objects.filter(pk=m.pk).exists()
```

El último va en los tests de finanzas porque cambia una pieza de **su** vista (`MovimientoViewSet.scopes_por_accion`): desde `oauth/tests` no se puede importar un *adapter* de finanzas (contrato `protected`).

### 17.5 El CLI contra el servidor de verdad

`live_server` (pytest-django) arranca Django en un hilo; un segundo hilo hace de persona delante del navegador (entra, consiente); el CLI espera en su servidor de *loopback*. El *fixture* `emisor` pide `transactional_db` porque el servidor vive en otro hilo, con otra conexión, y solo ve datos confirmados (no los de una transacción de test sin cerrar), y ajusta `OIDC_ISS_ENDPOINT` a la URL de `live_server` porque su puerto cambia en cada ejecución y el CLI exige que el `issuer` coincida. En `atacante()`, un valor que empieza por `=` copia ese parámetro de la petición real: `state="=state"` es el `state` bueno. Y la validación del ID token, caso a caso, sin servidor:

```python
# backend/oauth/tests/infrastructure/test_cli.py
"""gastos-cli (cli/gastos_cli.py) contra el servidor de verdad (live_server), y sus defensas una a una (módulo 90)."""

import base64
import hashlib
import hmac
import importlib.util
import json
import stat
import threading
import time
from html.parser import HTMLParser
from pathlib import Path

import httpx
import jwt
import pytest
from django.conf import settings as ajustes
from jwcrypto import jwk

from conftest import CuentaFactory, HogarFactory, MembresiaFactory, UsuarioFactory
from finanzas.models import Movimiento
from oauth.infrastructure.crypto.claves import nueva_clave_pem
from oauth.tests.infrastructure.flujo import registrar

_ruta = Path(ajustes.BASE_DIR).parent / "cli" / "gastos_cli.py"
_spec = importlib.util.spec_from_file_location("gastos_cli", _ruta)
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)


# ── El servidor de verdad y un "navegador" que hace lo que haría la persona ──
@pytest.fixture
def emisor(live_server, settings, transactional_db):
    emisor = f"{live_server.url}/api/oauth"
    settings.OAUTH2_PROVIDER = {**settings.OAUTH2_PROVIDER, "OIDC_ISS_ENDPOINT": emisor}
    registrar()  # gastos-cli, con http://127.0.0.1/callback
    return emisor


@pytest.fixture
def ana(transactional_db):
    ana = UsuarioFactory(email="ana@example.com")
    hogar = HogarFactory(nombre="Casa")
    MembresiaFactory(hogar=hogar, usuario=ana, rol="miembro")
    return ana, hogar, CuentaFactory(hogar=hogar, nombre="Común")


@pytest.fixture
def almacen(tmp_path):
    return cli.AlmacenArchivo(tmp_path / "gastos-cli" / "tokens.json")


class Formularios(HTMLParser):
    """Los <input> de cada <form> de una página: lo que el navegador enviaría."""

    def __init__(self):
        super().__init__()
        self.formularios, self._actual = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self._actual = {"action": a.get("action"), "campos": {}}
            self.formularios.append(self._actual)
        elif tag == "input" and self._actual is not None and a.get("name"):
            self._actual["campos"][a["name"]] = a.get("value") or ""


def campos(html: str, indice=0) -> dict:
    p = Formularios()
    p.feed(html)
    return p.formularios[indice]["campos"]


def navegador(password="clave-segura-123", permitir=True):
    """La persona: abre la URL, entra con su contraseña y pulsa Permitir (o Cancelar). En otro hilo, como el navegador
    de verdad, mientras el CLI espera en su servidor de loopback."""

    def recorrer(url):
        with httpx.Client(follow_redirects=True, timeout=10) as nav:
            login = nav.get(url)  # → el login del authorization server
            datos = campos(login.text) | {"username": "ana@example.com", "password": password}
            consentimiento = nav.post(str(login.url), data=datos)  # → la pantalla de consentimiento
            datos = campos(consentimiento.text)
            if permitir:
                datos["allow"] = "on"
            nav.post(str(consentimiento.url), data=datos)  # → 302 a http://127.0.0.1:<puerto>/callback (el CLI)

    return lambda url: threading.Thread(target=recorrer, args=(url,), daemon=True).start()


def atacante(**vuelta):
    """Alguien que llama al servidor de loopback del CLI con lo que le conviene (un code suyo, otro state…).

    Un valor "=nombre" copia ese parámetro de la petición real: state="=state" es el state bueno."""

    def llamar(url):
        params = dict(httpx.URL(url).params)
        destino = httpx.URL(params["redirect_uri"]).copy_merge_params(
            {k: (params[v[1:]] if isinstance(v, str) and v.startswith("=") else v) for k, v in vuelta.items()}
        )
        threading.Thread(target=lambda: (time.sleep(0.1), httpx.get(str(destino))), daemon=True).start()

    return llamar


# ── El recorrido completo ──
def test_login_y_la_api_desde_la_terminal(emisor, ana, almacen):
    usuario, hogar, cuenta = ana
    with httpx.Client(timeout=10) as http:
        claims = cli.login(http, almacen, emisor=emisor, abrir=navegador())
        assert claims["email"] == "ana@example.com" and claims["aud"] == "gastos-cli"

        # El refresh token, guardado y solo para ti
        ruta = almacen.ruta
        assert stat.S_IMODE(ruta.stat().st_mode) == 0o600 and stat.S_IMODE(ruta.parent.stat().st_mode) == 0o700
        primero = almacen.leer(emisor)
        assert primero.startswith("gst_rt_")

        # Cada orden pide un access token nuevo con el refresh token, que rota
        hogares = cli.llamar(http, almacen, "GET", "/hogares/", emisor=emisor).json()["results"]
        assert [h["nombre"] for h in hogares] == ["Casa"]
        assert almacen.leer(emisor) != primero

        datos = {"cuenta": cuenta.pk, "importe": "-3.20", "concepto": "Café", "fecha": "2026-10-20"}
        r = cli.llamar(http, almacen, "POST", f"/hogares/{hogar.pk}/movimientos/", emisor=emisor, json=datos)
        assert Movimiento.objects.get(pk=r.json()["id"]).creado_por == usuario

        # Cerrar sesión revoca en el servidor: el refresh token ya no sirve ni aunque alguien lo hubiera copiado
        copiado = almacen.leer(emisor)
        cli.logout(http, almacen, emisor=emisor)
        assert almacen.leer(emisor) is None
        r = http.post(
            f"{emisor}/token/",
            data={"grant_type": "refresh_token", "refresh_token": copiado, "client_id": "gastos-cli"},
        )
        assert r.json()["error"] == "invalid_grant"
        with pytest.raises(cli.ErrorOAuth, match="No has entrado"):
            cli.access_token(http, almacen, emisor=emisor)


def test_dos_ordenes_a_la_vez_no_revocan_la_sesion(emisor, ana, almacen, tmp_path, monkeypatch):
    """El refresh token rota sin periodo de gracia: dos canjes del mismo revocarían la familia. El cerrojo los pone
    en fila: cada una canjea el que dejó la anterior."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with httpx.Client(timeout=10) as http:
        cli.login(http, almacen, emisor=emisor, abrir=navegador())
        errores, tokens = [], []

        def orden():
            try:
                with httpx.Client(timeout=10) as propio:
                    tokens.append(cli.access_token(propio, almacen, emisor=emisor))
            except Exception as e:  # noqa: BLE001 — se comprueba abajo
                errores.append(e)

        hilos = [threading.Thread(target=orden) for _ in range(3)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(timeout=30)
        assert errores == [] and len(tokens) == 3
        assert cli.access_token(http, almacen, emisor=emisor)  # y la sesión sigue viva


def test_si_la_persona_cancela(emisor, ana, almacen):
    with httpx.Client(timeout=10) as http, pytest.raises(cli.ErrorOAuth, match="access_denied"):
        cli.login(http, almacen, emisor=emisor, abrir=navegador(permitir=False))
    assert almacen.leer(emisor) is None


def test_una_vuelta_con_otro_state_se_rechaza(emisor, ana, almacen):
    """CSRF en la vuelta: alguien intenta colarle al CLI un code SUYO (el usuario acabaría en la cuenta del atacante)."""
    with httpx.Client(timeout=10) as http, pytest.raises(cli.ErrorOAuth, match="state no coincide"):
        cli.login(http, almacen, emisor=emisor, abrir=atacante(code="code-del-atacante", state="otro", iss=emisor))


def test_una_vuelta_de_otro_servidor_se_rechaza(emisor, ana, almacen):
    """Mix-up (RFC 9207): la respuesta trae un iss que no es el del servidor al que se le pidió."""
    malo = "https://atacante.example.com"
    with httpx.Client(timeout=10) as http, pytest.raises(cli.ErrorOAuth, match="atacante"):
        cli.login(http, almacen, emisor=emisor, abrir=atacante(code="x", state="=state", iss=malo))


def test_la_sesion_revocada_en_el_servidor(emisor, ana, almacen):
    with httpx.Client(timeout=10) as http:
        cli.login(http, almacen, emisor=emisor, abrir=navegador())
        refresh = almacen.leer(emisor)
        http.post(f"{emisor}/revoke_token/", data={"token": refresh, "client_id": "gastos-cli"})
        with pytest.raises(cli.ErrorOAuth, match="caducado o se ha revocado"):
            cli.access_token(http, almacen, emisor=emisor)
        assert almacen.leer(emisor) is None


def test_un_discovery_de_otro_emisor_se_rechaza():
    """El documento de discovery dice quién es el emisor: si no es el que pedimos, sus endpoints no son de fiar."""
    otro = httpx.MockTransport(lambda r: httpx.Response(200, json={"issuer": "https://atacante.example.com"}))
    with httpx.Client(transport=otro) as http, pytest.raises(cli.ErrorOAuth, match="issuer"):
        cli.descubrir(http, "https://gastos.example.com/api/oauth")


# ── El ID token, uno a uno (sin servidor) ──
EMISOR, CLIENTE, NONCE = "https://gastos.example.com/api/oauth", "gastos-cli", "n-123"


@pytest.fixture(scope="module")
def clave():
    pem = nueva_clave_pem()
    publica = jwk.JWK.from_pem(pem.encode())
    return pem, {"keys": [json.loads(publica.export_public()) | {"kid": "k1", "alg": "RS256", "use": "sig"}]}


def firmar(pem, kid="k1", **cambios):
    ahora = int(time.time())
    claims = {"iss": EMISOR, "aud": CLIENTE, "sub": "1", "iat": ahora, "exp": ahora + 600, "nonce": NONCE} | cambios
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, pem, algorithm="RS256", headers={"kid": kid})


def validar(token, jwks):
    return cli.validar_id_token(token, jwks=jwks, emisor=EMISOR, client_id=CLIENTE, nonce=NONCE)


def test_un_id_token_valido(clave):
    pem, jwks = clave
    assert validar(firmar(pem), jwks)["sub"] == "1"


@pytest.mark.parametrize(
    "cambios, error",
    [
        ({"aud": "otra-app"}, "Audience"),  # un token emitido para otra app
        ({"iss": "https://otro.example.com"}, "issuer"),
        ({"exp": int(time.time()) - 120}, "expired"),
        ({"nonce": "otro"}, "nonce"),  # replay: un ID token de otra petición
        ({"nonce": None}, "nonce"),
        ({"iat": None}, "iat"),
    ],
)
def test_claims_que_no_cuadran(clave, cambios, error):
    pem, jwks = clave
    with pytest.raises(cli.ErrorOAuth, match=error):
        validar(firmar(pem, **cambios), jwks)


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _a_mano(cabecera: dict, claims: dict, firma: bytes = b"") -> str:
    inicio = f"{_b64(json.dumps(cabecera).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{inicio}.{_b64(firma)}"


def test_alg_none_se_rechaza(clave):
    _, jwks = clave
    claims = jwt.decode(firmar(clave[0]), options={"verify_signature": False})
    with pytest.raises(cli.ErrorOAuth, match="Algoritmo no permitido"):
        validar(_a_mano({"alg": "none", "kid": "k1"}, claims), jwks)


def test_hs256_firmado_con_la_clave_publica_se_rechaza(clave):
    """Confusión de algoritmos: el atacante firma con HMAC usando la clave PÚBLICA (que todo el mundo tiene). Un
    cliente que eligiera el algoritmo por la cabecera la daría por buena."""
    pem, jwks = clave
    publica = jwk.JWK.from_pem(pem.encode()).export_to_pem().decode()  # la pública en PEM
    claims = jwt.decode(firmar(pem), options={"verify_signature": False})
    cabecera = {"alg": "HS256", "kid": "k1"}
    sin_firma = _a_mano(cabecera, claims).rsplit(".", 1)[0]
    firma = hmac.new(publica.encode(), sin_firma.encode(), hashlib.sha256).digest()
    with pytest.raises(cli.ErrorOAuth, match="Algoritmo no permitido"):
        validar(f"{sin_firma}.{_b64(firma)}", jwks)


def test_un_kid_desconocido_o_una_firma_de_otra_clave(clave):
    pem, jwks = clave
    with pytest.raises(cli.ErrorOAuth, match="kid"):
        validar(firmar(pem, kid="k2"), jwks)
    with pytest.raises(cli.ErrorOAuth, match="Signature"):
        validar(firmar(nueva_clave_pem(), kid="k1"), jwks)  # el kid de la buena, firmado con otra


def test_at_hash_si_viene_se_comprueba(clave):
    """at_hash (OIDC Core §3.1.3.8): opcional con code, pero si el servidor lo pone, tiene que ser el del access token
    que llegó con el ID token: la mitad izquierda de su SHA-256, en base64url."""
    pem, jwks = clave
    at_hash = _b64(hashlib.sha256(b"gst_at_bueno").digest()[:16])
    token = firmar(pem, at_hash=at_hash)
    datos = {"jwks": jwks, "emisor": EMISOR, "client_id": CLIENTE, "nonce": NONCE}
    assert cli.validar_id_token(token, access_token="gst_at_bueno", **datos)["sub"] == "1"
    with pytest.raises(cli.ErrorOAuth, match="at_hash"):
        cli.validar_id_token(token, access_token="gst_at_de_otro", **datos)
    assert cli.validar_id_token(firmar(pem), access_token="gst_at_bueno", **datos)  # sin at_hash: opcional con code


def test_el_almacen_sin_llavero_es_un_archivo_600(tmp_path):
    almacen = cli.AlmacenArchivo(tmp_path / "dir" / "tokens.json")
    almacen.guardar("https://a", "gst_rt_1")
    almacen.guardar("https://b", "gst_rt_2")
    almacen.borrar("https://a")
    assert (almacen.leer("https://a"), almacen.leer("https://b")) == (None, "gst_rt_2")
    assert stat.S_IMODE(almacen.ruta.stat().st_mode) == 0o600
```

### 17.6 *Contract tests* y comandos

```python
# backend/oauth/tests/infrastructure/database/repositories/test_command_repositories.py
"""Contract tests del port Clientes (módulo 90): el fake y el adapter de django-oauth-toolkit, los mismos tests."""

import pytest
from oauth2_provider.models import Application

from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
from oauth.infrastructure.database.repositories.cliente_command_repository_orm import ClienteCommandRepositoryORM
from oauth.models import ClienteOAuth
from oauth.tests.fakes.cliente_command_repository_fake import ClienteCommandRepositoryFake

pytestmark = pytest.mark.django_db

NATIVA = ClienteNuevo("CLI", TipoCliente.NATIVA, frozenset({"openid"}), ("http://127.0.0.1/callback",), "gastos-cli")
SERVICIO = ClienteNuevo("Monitor", TipoCliente.SERVICIO, frozenset({"operaciones:leer"}))


@pytest.fixture(params=["fake", "dot"])
def clientes(request):
    return ClienteCommandRepositoryFake() if request.param == "fake" else ClienteCommandRepositoryORM()


def test_crear_y_existe(clientes):
    assert not clientes.existe("gastos-cli")
    credenciales = clientes.crear(NATIVA)
    assert credenciales.client_id == "gastos-cli" and credenciales.client_secret is None
    assert clientes.existe("gastos-cli")


def test_un_confidencial_recibe_secreto_y_client_id_aleatorio(clientes):
    credenciales = clientes.crear(SERVICIO)
    assert credenciales.client_secret and len(credenciales.client_id) >= 20


def test_el_client_id_repetido(clientes):
    clientes.crear(NATIVA)
    with pytest.raises(ClienteYaExisteException):
        clientes.crear(NATIVA)


def test_lo_que_guarda_django_oauth_toolkit():
    ClienteCommandRepositoryORM().crear(NATIVA)
    ClienteCommandRepositoryORM().crear(SERVICIO)
    cli = Application.objects.get(client_id="gastos-cli")
    assert (cli.client_type, cli.authorization_grant_type, cli.algorithm) == ("public", "authorization-code", "RS256")
    assert cli.redirect_uris == "http://127.0.0.1/callback" and not cli.skip_authorization
    monitor = Application.objects.exclude(client_id="gastos-cli").get()
    assert (monitor.client_type, monitor.authorization_grant_type) == ("confidential", "client-credentials")
    assert ClienteOAuth.objects.get(aplicacion=monitor).scopes == ["operaciones:leer"]
```

```python
# backend/oauth/tests/management/commands/test_comandos.py
"""Los comandos del authorization server (módulo 90)."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.test import Client
from jwcrypto import jwk

from conftest import UsuarioFactory
from oauth.models import ClienteOAuth
from oauth.tests.infrastructure.flujo import peticion, pkce, registrar

pytestmark = pytest.mark.django_db


def test_crear_cliente_nativo():
    salida = StringIO()
    call_command(
        "crear_cliente_oauth", "gastos-cli", "--tipo", "nativa", "--client-id", "gastos-cli",
        "--scopes", "openid email gastos:leer gastos:escribir", "--redirect-uri", "http://127.0.0.1/callback",
        stdout=salida,
    )  # fmt: skip
    assert salida.getvalue() == "client_id: gastos-cli\n"  # sin secreto: es un public client
    assert ClienteOAuth.objects.get().scopes == ["email", "gastos:escribir", "gastos:leer", "openid"]


def test_crear_un_servicio_enseña_el_secreto_una_vez():
    salida = StringIO()
    call_command("crear_cliente_oauth", "Monitor", "--tipo", "servicio", "--scopes", "operaciones:leer", stdout=salida)
    lineas = salida.getvalue().splitlines()
    assert lineas[0].startswith("client_id: ") and lineas[1].startswith("client_secret: ")
    assert "no se puede volver a ver" in lineas[2]


def test_crear_cliente_con_reglas_que_no_cumple():
    with pytest.raises(CommandError, match="http solo a 127.0.0.1"):
        call_command("crear_cliente_oauth", "Web", "--tipo", "web", "--scopes", "openid",
                     "--redirect-uri", "http://app.example.com/callback")  # fmt: skip


def test_generar_clave_oidc():
    salida = StringIO()
    call_command("generar_clave_oidc", stdout=salida)
    linea = salida.getvalue().strip()
    assert linea.startswith('OIDC_RSA_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\\n') and "\n" not in linea
    pem = linea.split("=", 1)[1].strip('"').replace("\\n", "\n")
    assert jwk.JWK.from_pem(pem.encode())["kty"] == "RSA"


def test_no_eres_tu():
    """En la pantalla de consentimiento, "Entra con otra cuenta" cierra la sesión del authorization server y vuelve
    al login con la misma petición."""
    registrar()
    navegador = Client()
    navegador.force_login(UsuarioFactory())
    _, challenge = pkce()
    pantalla = navegador.get("/api/oauth/authorize/", peticion(challenge))
    siguiente = pantalla.context["request"].get_full_path()
    r = navegador.post("/api/oauth/salir/", {"next": f"/api/oauth/login/?next={siguiente}"})
    assert r.status_code == 302 and r.headers["Location"].startswith("/api/oauth/login/?next=/api/oauth/authorize/")
    assert navegador.get("/api/oauth/authorize/", peticion(challenge)).status_code == 302  # ya sin sesión
```

### 17.7 La contraprueba: quitar cada defensa y ver que su test falla

Un test que no falla cuando quitas lo que protege no protege nada. Este *script* (no está en el repositorio: es una herramienta para comprobar los tests, no parte de la aplicación) quita **una** defensa cada vez (cambiando una línea del código o un ajuste), ejecuta los tests que deberían detectarlo y lo deja como estaba. Las defensas en dos capas se quitan juntas: quitando solo una, la otra sigue protegiendo y el test, con razón, no falla.

```python
# contraprueba.py
"""Contraprueba del módulo 90: quita cada defensa (una a una) y comprueba que su test FALLA. Luego lo deja como estaba.

Uso, desde la raíz del repositorio (con la base de datos de los tests disponible, como para pytest):
    python3 contraprueba.py [filtro]          p. ej. python3 contraprueba.py CLI
Los casos "ej…" necesitan el commit de los ejercicios; sin él, se saltan.
"""

import os
import subprocess
import sys

B = os.path.abspath(os.environ.get("GASTOS_BACKEND", "backend"))
T = "oauth/tests/infrastructure/"
S = T + "web/test_servidor.py"
A = T + "api/test_api.py"
C = T + "test_cli.py"

# (qué se quita, archivo, texto original, texto sin la defensa, tests que deben fallar)
CASOS = [
    (
        "PKCE obligatorio",
        "config/settings/base.py",
        '"PKCE_REQUIRED": True',
        '"PKCE_REQUIRED": False',
        [S + "::test_sin_code_challenge_no_hay_code"],
    ),
    (
        "PKCE: nada de plain",
        "config/settings/base.py",
        '"COMPLIANT_BCP_RFC9700_PKCE_METHOD": True',
        '"COMPLIANT_BCP_RFC9700_PKCE_METHOD": False',
        [S + "::test_pkce_plain_no_se_acepta"],
    ),
    (
        "redirect URI exacta",
        "oauth/infrastructure/server/validador_gastos.py",
        "class ValidadorGastos(OAuth2Validator):\n",
        "class ValidadorGastos(OAuth2Validator):\n    def validate_redirect_uri(self, *a, **k):\n        return True\n\n",
        [S + "::test_una_redirect_uri_no_registrada_no_recibe_nada"],
    ),
    (
        "scopes por cliente",
        "oauth/infrastructure/server/scopes_por_cliente.py",
        "return list(permitidos or [])",
        "return list(oauth2_settings._SCOPES)",
        [
            S + "::test_un_scope_que_el_cliente_no_tiene_no_se_concede",
            S + "::test_cambiar_el_scope_en_el_formulario_no_sirve",
        ],
    ),
    (
        "sin scope no hay token",
        "oauth/infrastructure/server/validador_gastos.py",
        "return bool(scopes) and super()",
        "return super()",
        [S + "::test_sin_scope_no_hay_token"],
    ),
    (
        "scope en la API",
        "oauth/infrastructure/api/permissions/scope_requerido.py",
        "raise ScopeInsuficienteException(requerido)",
        "pass",
        [
            A + "::test_crear_un_movimiento_exige_scope_y_rol",
            A + "::test_sin_gastos_leer_no_se_lee",
            A + "::test_lo_que_no_se_delega_no_se_hace_con_ningun_scope",
        ],
    ),
    (
        "Actor limitado por los scopes",
        "hogares/infrastructure/api/base/actor_de.py",
        "return actor.limitado_a(request.auth.techo)",
        "return actor",
        ["finanzas/tests/infrastructure/api/v1/test_oauth.py::test_ningun_scope_da_poderes_de_administrador"],
    ),
    (
        "rotación del refresh token",
        "config/settings/base.py",
        '"ROTATE_REFRESH_TOKEN": True',
        '"ROTATE_REFRESH_TOKEN": False',
        [S + "::test_el_refresh_token_rota"],
    ),
    (
        "detección de reutilización",
        "config/settings/base.py",
        '"REFRESH_TOKEN_REUSE_PROTECTION": True',
        '"REFRESH_TOKEN_REUSE_PROTECTION": False',
        [S + "::test_un_refresh_token_reutilizado_revoca_toda_su_familia"],
    ),
    (
        "cuenta desactivada no renueva",
        "oauth/infrastructure/server/validador_gastos.py",
        "return valido and request.user.is_active",
        "return valido",
        [S + "::test_una_cuenta_desactivada_no_renueva"],
    ),
    (
        "cuenta desactivada en la API",
        "oauth/infrastructure/api/authentication/autenticacion_oauth.py",
        "if token.user is not None and not token.user.is_active:",
        "if False:",
        [A + "::test_el_token_de_un_usuario_desactivado_no_vale"],
    ),
    (
        "sin password grant",
        "config/settings/base.py",
        '"COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": True',
        '"COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": False',
        [S + "::test_password_no_aunque_exista_una_aplicacion_de_ese_tipo"],
    ),
    (
        "tokens con hash en la BD",
        "config/settings/base.py",
        '"COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": True',
        '"COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": False',
        [S + "::test_en_la_base_de_datos_solo_el_hash_de_cada_token"],
    ),
    (
        "iss anunciado en el discovery",
        "config/settings/base.py",
        '"COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True',
        '"COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": False',
        [S + "::test_discovery"],
    ),
    (
        "iss también en los errores",
        "oauth/infrastructure/web/views/autorizar_view.py",
        'if not any(clave == "iss"',
        'if False and any(clave == "iss"',
        [S + "::test_cancelar_devuelve_access_denied", C + "::test_si_la_persona_cancela"],
    ),
    (
        "límite de intentos de login",
        "oauth/infrastructure/web/views/iniciar_sesion_view.py",
        "if not ScopedRateThrottle().allow_request(request, self):",
        "if False:",
        [S + "::test_login_con_limite_de_intentos"],
    ),
    (
        "cookie de sesión solo en /api/oauth/",
        "config/settings/base.py",
        'SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/api/oauth/"',
        "",
        [S + "::test_la_sesion_del_authorization_server_no_llega_a_la_api"],
    ),
    (
        "solo RS256 en el discovery",
        "oauth/infrastructure/web/views/descubrimiento_view.py",
        'datos["id_token_signing_alg_values_supported"] = ["RS256"]',
        "pass",
        [S + "::test_discovery"],
    ),
    (
        "max_age: una sesión más antigua, otra vez",
        "oauth/infrastructure/web/views/autorizar_view.py",
        "caducada = max_age is not None and (",
        "caducada = False and (",
        [
            S + "::test_max_age_vencido_vuelve_a_pedir_la_contrasena",
            S + "::test_prompt_none_sin_pantallas",
        ],
    ),
    (
        "prompt=login aunque haya sesión",
        "oauth/infrastructure/web/views/autorizar_view.py",
        'if "login" in prompt or caducada:',
        "if caducada:",
        [S + "::test_prompt_login_vuelve_a_pedir_la_contrasena_aunque_haya_sesion"],
    ),
    (
        "volver a entrar: sin la sesión de antes",
        "oauth/infrastructure/web/views/autorizar_view.py",
        "        logout(request)\n",
        "",
        [
            S + "::test_prompt_login_vuelve_a_pedir_la_contrasena_aunque_haya_sesion",
            S + "::test_max_age_vencido_vuelve_a_pedir_la_contrasena",
        ],
    ),
    (
        "el consentimiento no lo decide la URL",
        "oauth/infrastructure/web/views/autorizar_view.py",
        'del request.GET["approval_prompt"]',
        "pass",
        [S + "::test_approval_prompt_de_la_url_no_se_salta_el_consentimiento"],
    ),
    (
        "errores OIDC solo a su redirect URI",
        "oauth/infrastructure/web/views/autorizar_view.py",
        "if aplicacion is None or not redirect_uri or not aplicacion.redirect_uri_allowed(redirect_uri):",
        "if aplicacion is None:",
        [S + "::test_prompt_none_sin_pantallas"],
    ),
    (
        "CLI: state",
        "../cli/gastos_cli.py",
        'if not hmac.compare_digest(parametros.get("state", ""), state):',
        "if False:",
        [C + "::test_una_vuelta_con_otro_state_se_rechaza"],
    ),
    (
        "CLI: iss (mix-up)",
        "../cli/gastos_cli.py",
        'if parametros.get("iss") != emisor:',
        "if False:",
        [C + "::test_una_vuelta_de_otro_servidor_se_rechaza"],
    ),
    (
        "CLI: nonce",
        "../cli/gastos_cli.py",
        'if not hmac.compare_digest(claims.get("nonce", ""), nonce):',
        "if False:",
        [C + "::test_claims_que_no_cuadran"],
    ),
    (
        "CLI: aud",
        "../cli/gastos_cli.py",
        "audience=client_id,",
        'audience=jwt.decode(id_token, options={"verify_signature": False})["aud"],',  # fiarse del aud del token
        [C + "::test_claims_que_no_cuadran"],
    ),
    (
        "CLI: issuer del discovery",
        "../cli/gastos_cli.py",
        'if meta["issuer"] != emisor:',
        "if False:",
        [C + "::test_un_discovery_de_otro_emisor_se_rechaza"],
    ),
    (
        "CLI: at_hash",
        "../cli/gastos_cli.py",
        'if access_token is not None and "at_hash" in claims:',
        'if False and access_token is not None and "at_hash" in claims:',
        [C + "::test_at_hash_si_viene_se_comprueba"],
    ),
    (
        "CLI: una orden cada vez",
        "../cli/gastos_cli.py",
        "    with _de_uno_en_uno():\n        return _canjear(http, almacen, emisor)",
        "    return _canjear(http, almacen, emisor)",
        [C + "::test_dos_ordenes_a_la_vez_no_revocan_la_sesion"],
    ),
    # ── Ejercicios ──
    (
        "ej1: retirar el acceso revoca el refresh",
        "oauth/infrastructure/database/repositories/concesion_command_repository_orm.py",
        "refresh.revoke()  # lo marca revocado y borra su access token",
        "pass",
        [
            T + "api/v1/test_aplicaciones_api.py::test_retirar_el_acceso_corta_sus_tokens_al_momento",
            T + "database/repositories/test_command_repositories.py::test_revocar_con_dot_invalida_refresh_y_access",
        ],
    ),
    (
        "ej1: solo las aplicaciones del usuario",
        "oauth/infrastructure/database/repositories/aplicacion_conectada_query_service_orm.py",
        "RefreshToken.objects.filter(user_id=usuario_id, revoked__isnull=True)",
        "RefreshToken.objects.filter(revoked__isnull=True)",
        [T + "api/v1/test_aplicaciones_api.py::test_lista_lo_que_has_dado_y_a_quien"],
    ),
    (
        "ej1: también un access token sin refresh",
        "oauth/infrastructure/database/repositories/concesion_command_repository_orm.py",
        "return self._vivos(usuario_id, client_id).exists() or sueltos.exists()",
        "return self._vivos(usuario_id, client_id).exists()",
        [T + "api/v1/test_aplicaciones_api.py::test_un_access_token_sin_refresh_tambien_se_retira"],
    ),
    (
        "ej1: la lista, con los access sin refresh",
        "oauth/infrastructure/database/repositories/aplicacion_conectada_query_service_orm.py",
        "for consulta in (vivos, sueltos):",
        "for consulta in (vivos,):",
        [T + "api/v1/test_aplicaciones_api.py::test_un_access_token_sin_refresh_tambien_se_retira"],
    ),
    (
        "ej3: device flow solo para su tipo de cliente",
        "oauth/infrastructure/web/views/pedir_codigo_view.py",
        "if not aplicacion.allows_grant_type(Application.GRANT_DEVICE_CODE):",
        "if False:",
        [T + "web/test_dispositivos.py::test_un_cliente_de_otro_tipo_no_usa_el_device_flow"],
    ),
    (
        "ej3: scopes al pedir el código",
        "oauth/infrastructure/web/views/pedir_codigo_view.py",
        "if not pedidos or not pedidos <= set(ScopesPorCliente().get_available_scopes(application=aplicacion)):",
        "if False:",
        [T + "web/test_dispositivos.py::test_solo_los_scopes_del_cliente"],
    ),
    (
        "ej3: slow_down",
        "oauth/infrastructure/web/views/token_view.py",
        "if (timezone.now() - dispositivo.last_checked).total_seconds() < dispositivo.interval:",
        "if False:",
        [T + "web/test_dispositivos.py::test_preguntar_demasiado_deprisa_es_slow_down"],
    ),
    (
        "ej3: un device_code, un par de tokens",
        "oauth/infrastructure/web/views/token_view.py",
        "dispositivo.status = DeviceGrant.EXPIRED  # canjeado: no vuelve a dar tokens",
        "pass",
        [T + "web/test_dispositivos.py::test_el_flujo_entero"],
    ),
    (
        "ej3: límite de intentos del user_code",
        "oauth/infrastructure/web/views/introducir_codigo_view.py",
        "if not ScopedRateThrottle().allow_request(request, self):",
        "if False:",
        [T + "web/test_dispositivos.py::test_probar_codigos_tiene_limite"],
    ),
    (
        "ej3: CLI, slow_down son 5 s más",
        "../cli/gastos_cli.py",
        "intervalo += 5  #",
        "intervalo += 0  #",
        [C + "::test_login_desde_un_dispositivo_errores"],
    ),
    (
        "ej2: el CLI vuelve a pedir el JWKS",
        "../cli/gastos_cli.py",
        'if not any(k.get("kid") == kid for k in jwks.get("keys", [])):',
        "if False:",
        [C + "::test_si_el_kid_no_esta_en_el_jwks_se_vuelve_a_pedir_una_vez"],
    ),
    # Defensas en dos capas: quitar UNA no rompe nada (la otra sigue); quitando las dos, el test falla
    (
        "PKCE: el verifier (requerido + comprobado)",
        [
            ("config/settings/base.py", '"PKCE_REQUIRED": True', '"PKCE_REQUIRED": False'),
            (
                "oauth/infrastructure/server/validador_gastos.py",
                "class ValidadorGastos(OAuth2Validator):\n",
                "class ValidadorGastos(OAuth2Validator):\n    def get_code_challenge(self, code, request):\n        return None\n\n",
            ),
        ],
        [S + "::test_el_code_sin_su_verifier_no_vale"],
    ),
    (
        "rol en el hogar (view + use case)",
        [
            (
                "hogares/infrastructure/api/base/rol_en_hogar.py",
                "return view.actor.rol.nivel >= Rol(requerido).nivel",
                "return True",
            ),
            (
                "finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py",
                "MovimientoOutputDTO:\n        entrada.actor.exigir(self.rol_minimo)\n",
                "MovimientoOutputDTO:\n",
            ),
        ],
        [A + "::test_crear_un_movimiento_exige_scope_y_rol"],
    ),
    (
        "CLI: archivo 600 (al crearlo + chmod)",
        [
            ("../cli/gastos_cli.py", "os.O_TRUNC, 0o600)", "os.O_TRUNC, 0o644)"),
            ("../cli/gastos_cli.py", "os.chmod(self.ruta, 0o600)", "os.chmod(self.ruta, 0o644)"),
        ],
        [C + "::test_el_almacen_sin_llavero_es_un_archivo_600"],
    ),
    (
        "iss en la respuesta (gate + vista)",
        [
            (
                "config/settings/base.py",
                '"COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True',
                '"COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": False',
            ),
            (
                "oauth/infrastructure/web/views/autorizar_view.py",
                'if not any(clave == "iss"',
                'if False and any(clave == "iss"',
            ),
        ],
        [S + "::test_authorization_code_con_pkce_de_principio_a_fin"],
    ),
]


def main():
    filtro = sys.argv[1] if len(sys.argv) > 1 else ""
    malos = []
    for caso in CASOS:
        nombre, *cambios, tests = caso if len(caso) == 3 else (caso[0], [caso[1:4]], caso[4])
        cambios = cambios[0]
        if filtro not in nombre:
            continue
        copias = {}
        try:
            for archivo, original, cambiado in cambios:
                ruta = os.path.join(B, archivo)
                if not os.path.exists(ruta):
                    raise LookupError(f"{archivo}: no existe (¿falta el commit de los ejercicios?)")
                texto = open(ruta).read()
                copias.setdefault(ruta, texto)
                if texto.count(original) != 1:
                    raise LookupError(f"{archivo}: el texto original no está (o está más de una vez)")
                open(ruta, "w").write(texto.replace(original, cambiado))
            r = subprocess.run(["uv", "run", "pytest", "-q", "-p", "no:randomly", *tests], cwd=B, capture_output=True,
                               text=True)  # fmt: skip
        except LookupError as e:
            print(f"(se salta)    {nombre:42}  {e}")
            continue
        finally:
            for ruta, texto in copias.items():
                open(ruta, "w").write(texto)
        if r.returncode == 4:  # pytest no encuentra alguno de los tests: son de los ejercicios
            print(f"(se salta)    {nombre:42}  sus tests no están (¿falta el commit de los ejercicios?)")
            continue
        resumen = r.stdout.strip().splitlines()[-1]
        ok = r.returncode != 0 and "failed" in resumen
        print(f"{'FALLA (bien)' if ok else '¡NO FALLA!'}  {nombre:42}  {resumen}")
        if not ok:
            malos.append(nombre)
    print(
        f"\n{len(malos)} defensas sin test que las detecte: {malos}"
        if malos
        else "\nTodas las defensas tienen su test."
    )


main()
```

Ejecución real (`python3 contraprueba.py` desde la raíz del repositorio; aquí, los casos del cuerpo del módulo; los de los ejercicios, en su solución):

```text
FALLA (bien)  PKCE obligatorio                            1 failed, 1 warning in 3.70s
FALLA (bien)  PKCE: nada de plain                         1 failed, 2 warnings in 0.56s
FALLA (bien)  redirect URI exacta                         6 failed, 1 warning in 0.73s
FALLA (bien)  scopes por cliente                          2 failed, 1 warning in 0.58s
FALLA (bien)  sin scope no hay token                      1 failed, 1 warning in 0.52s
FALLA (bien)  scope en la API                             3 failed, 4 passed, 1 warning in 1.13s
FALLA (bien)  Actor limitado por los scopes               1 failed, 1 warning in 0.66s
FALLA (bien)  rotación del refresh token                  1 failed, 1 warning in 0.66s
FALLA (bien)  detección de reutilización                  1 failed, 1 warning in 0.66s
FALLA (bien)  cuenta desactivada no renueva               1 failed, 1 warning in 0.66s
FALLA (bien)  cuenta desactivada en la API                1 failed, 1 warning in 0.67s
FALLA (bien)  sin password grant                          1 failed, 2 warnings in 0.49s
FALLA (bien)  tokens con hash en la BD                    1 failed, 1 warning in 0.62s
FALLA (bien)  iss anunciado en el discovery               1 failed, 1 warning in 1.32s
FALLA (bien)  iss también en los errores                  2 failed, 1 warning in 1.17s
FALLA (bien)  límite de intentos de login                 1 failed, 1 warning in 0.61s
FALLA (bien)  cookie de sesión solo en /api/oauth/        1 failed, 1 warning in 0.52s
FALLA (bien)  solo RS256 en el discovery                  1 failed, 1 warning in 0.51s
FALLA (bien)  max_age: una sesión más antigua, otra vez   2 failed, 1 warning in 0.58s
FALLA (bien)  prompt=login aunque haya sesión             1 failed, 1 warning in 0.54s
FALLA (bien)  volver a entrar: sin la sesión de antes     2 failed, 1 warning in 0.57s
FALLA (bien)  el consentimiento no lo decide la URL       1 failed, 1 warning in 0.71s
FALLA (bien)  errores OIDC solo a su redirect URI         1 failed, 1 warning in 0.52s
FALLA (bien)  CLI: state                                  1 failed, 1 warning in 1.31s
FALLA (bien)  CLI: iss (mix-up)                           1 failed, 1 warning in 1.31s
FALLA (bien)  CLI: nonce                                  2 failed, 4 passed, 1 warning in 0.40s
FALLA (bien)  CLI: aud                                    1 failed, 5 passed, 1 warning in 0.46s
FALLA (bien)  CLI: issuer del discovery                   1 failed, 1 warning in 0.14s
FALLA (bien)  CLI: at_hash                                1 failed, 1 warning in 0.37s
FALLA (bien)  CLI: una orden cada vez                     1 failed, 1 warning in 3.43s
FALLA (bien)  PKCE: el verifier (requerido + comprobado)  2 failed, 1 warning in 0.71s
FALLA (bien)  rol en el hogar (view + use case)           1 failed, 4 passed, 1 warning in 0.98s
FALLA (bien)  CLI: archivo 600 (al crearlo + chmod)       1 failed, 1 warning in 0.15s
FALLA (bien)  iss en la respuesta (gate + vista)          1 failed, 1 warning in 1.01s
```

Las cuatro capas dobles enseñan algo:

- **PKCE: requerido + comprobado.** Si se desactiva `PKCE_REQUIRED` pero el cliente manda `code_challenge`, oauthlib sigue comprobando el *verifier*; y si el servidor "perdiera" el *challenge* con PKCE obligatorio, rechaza el canje. Solo sin las dos cosas pasa un *code* sin su *verifier*.
- **El rol: vista + *use case*.** Si `RolEnHogar` dejara pasar, el *use case* lo vuelve a exigir (módulo 87, por eso existe): el test sigue dando 403. Hay que quitar las dos para que un LECTOR con `gastos:escribir` apunte un gasto.
- **El archivo `600`: al crearlo + `chmod`.** El modo de `os.open` cubre el archivo nuevo; el `chmod`, uno que ya existía con otros permisos.
- **El `iss` de la respuesta: el *gate* de DOT + la vista.** Con `COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS` en `False`, DOT deja de poner `iss` en la vuelta con *code* (y de anunciarlo en el *discovery*: lo detecta `test_discovery`), pero `AutorizarView.redirect()` lo sigue añadiendo a toda vuelta. Solo sin las dos cosas llega al cliente una vuelta sin `iss`, y falla el flujo completo (`assert params_vuelta["iss"] == EMISOR`).

## 18. El consentimiento en un navegador de verdad (Playwright)

```typescript
// frontend/e2e/oauth.spec.ts
import { createHash, randomBytes } from 'node:crypto';

import { expect, Page, test } from '@playwright/test';

import { DEMO } from './ayuda';

/**
 * Módulo 90: Gastos como authorization server. Una aplicación (gastos-cli) pide acceso y el usuario entra y consiente
 * en las páginas del propio Gastos (Django, no la SPA). La vuelta a la app (http://127.0.0.1:<puerto>/callback, su
 * servidor de loopback) la lee Playwright de la petición que sale del navegador.
 */
const VUELTA = 'http://127.0.0.1:53682/callback';

function pkce() {
  const verifier = randomBytes(48).toString('base64url');
  return { verifier, challenge: createHash('sha256').update(verifier).digest('base64url') };
}

async function pedirAcceso(page: Page, challenge: string) {
  // La vuelta es la redirección (302) del POST del consentimiento, y page.route no intercepta las peticiones de una
  // redirección (solo la primera URL). El evento request sí sale; nadie escucha en ese puerto y la página acaba en un
  // error de conexión, que el test no mira
  let vuelta: URL | undefined;
  page.on('request', (r) => {
    if (r.url().startsWith(VUELTA)) vuelta = new URL(r.url());
  });
  const params = new URLSearchParams({
    response_type: 'code',
    client_id: 'gastos-cli',
    redirect_uri: VUELTA,
    scope: 'openid email gastos:leer',
    state: 'estado-e2e',
    nonce: 'nonce-e2e',
    code_challenge: challenge,
    code_challenge_method: 'S256',
  });
  await page.goto(`/api/oauth/authorize/?${params}`);
  await expect(page.getByRole('heading', { name: 'Entrar en Gastos' })).toBeVisible();
  await page.getByLabel('Correo electrónico').fill(DEMO.email); // "Email", con la traducción de Django
  await page.getByLabel('Contraseña').fill(DEMO.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(
    page.getByRole('heading', { name: '«Gastos CLI» quiere acceder a tu cuenta' }),
  ).toBeVisible();
  await expect(
    page.getByText('Ver los movimientos, las cuentas y el resumen de tus hogares'),
  ).toBeVisible();
  return () => vuelta;
}

test('una aplicación pide acceso: login, consentimiento, code y token', async ({
  page,
  request,
}) => {
  const { verifier, challenge } = pkce();
  const vuelta = await pedirAcceso(page, challenge);
  await page.getByRole('button', { name: 'Permitir' }).click();
  await expect.poll(() => vuelta()?.searchParams.get('state')).toBe('estado-e2e');
  expect(vuelta()!.searchParams.get('iss')).toBe('http://localhost:4200/api/oauth');

  const respuesta = await request.post('/api/oauth/token/', {
    form: {
      grant_type: 'authorization_code',
      code: vuelta()!.searchParams.get('code')!,
      redirect_uri: VUELTA,
      client_id: 'gastos-cli',
      code_verifier: verifier,
    },
  });
  const tokens = await respuesta.json();
  expect(tokens.access_token).toMatch(/^gst_at_/);
  const hogares = await request.get('/api/v1/hogares/', {
    headers: { Authorization: `Bearer ${tokens.access_token}` },
  });
  expect(hogares.ok()).toBeTruthy();
  // la cuenta no se gestiona con un token de aplicación
  const yo = await request.get('/api/v1/auth/me/', {
    headers: { Authorization: `Bearer ${tokens.access_token}` },
  });
  expect(yo.status()).toBe(401);
});

test('si el usuario cancela, la aplicación recibe access_denied', async ({ page }) => {
  const vuelta = await pedirAcceso(page, pkce().challenge);
  await page.getByRole('button', { name: 'Cancelar' }).click();
  await expect.poll(() => vuelta()?.searchParams.get('error')).toBe('access_denied');
  expect(vuelta()!.searchParams.has('code')).toBe(false);
});
```

`preparar_e2e` registra `gastos-cli` (con el nombre "Gastos CLI"):

```diff
diff --git a/backend/core/management/commands/preparar_e2e.py b/backend/core/management/commands/preparar_e2e.py
--- a/backend/core/management/commands/preparar_e2e.py
+++ b/backend/core/management/commands/preparar_e2e.py
@@ -16,3 +16,8 @@ class Command(BaseCommand):
         soporte = Usuario.objects.create_user("soporte@example.com", "soporte12345", nombre="Soporte", is_staff=True)
         soporte.groups.add(Group.objects.get(name="Soporte"))
+        # Módulo 90: el CLI, para la prueba de la pantalla de consentimiento (e2e/oauth.spec.ts)
+        call_command(
+            "crear_cliente_oauth", "Gastos CLI", tipo="nativa", client_id="gastos-cli",
+            scopes="openid email gastos:leer gastos:escribir", redirect_uris=["http://127.0.0.1/callback"], verbosity=0,
+        )  # fmt: skip
         self.stdout.write(self.style.SUCCESS("BD E2E preparada"))
```

En los E2E, el emisor es `http://localhost:4200/api/oauth`: el navegador pasa por el *proxy* de `ng serve`, igual que en producción pasa por Vercel. La vuelta a `127.0.0.1:53682` la lee Playwright del evento `request` del navegador, donde el CLI tendría su servidor de *loopback*. No con `page.route`: la vuelta llega como redirección del consentimiento, y `page.route` solo intercepta la primera URL de una cadena de redirecciones (en el Chromium *headless* del CI, la vuelta se le escapa).

```text
  ✓  6 [chromium] › e2e/oauth.spec.ts:49:5 › una aplicación pide acceso: login, consentimiento, code y token (2.8s)
  ✓  7 [chromium] › e2e/oauth.spec.ts:81:5 › si el usuario cancela, la aplicación recibe access_denied (2.6s)
```

## 19. Despliegue y verificación

Lo que cambia para desplegar: el emisor de cada entorno (configuración en claro), la clave (secreto cifrado con SOPS) y el CI.

```diff
diff --git a/backend/.env.example b/backend/.env.example
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -6,2 +6,3 @@ DATABASE_URL=postgres://gastos:gastos@localhost:5432/gastos
 IA_API_KEY=
 # IA_BASE_URL=http://localhost:11434/v1/   IA_MODELO=<modelo multimodal>   IA_API_KEY=ollama   (alternativa local)
+# Módulo 90 (authorization server): la clave que firma los ID tokens. uv run python manage.py generar_clave_oidc >> .env
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -16,4 +16,6 @@ DJANGO_ALLOWED_HOSTS=api.gastos.tudominio.com
 DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.tudominio.com
 WS_URL=wss://api.gastos.tudominio.com/ws/notificaciones/
+# Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
+OAUTH_ISSUER=https://gastos.tudominio.com/api/oauth
 WS_ORIGENES=https://gastos.tudominio.com
 
diff --git a/infra/entornos/staging.env b/infra/entornos/staging.env
--- a/infra/entornos/staging.env
+++ b/infra/entornos/staging.env
@@ -16,4 +16,6 @@ DJANGO_ALLOWED_HOSTS=api.staging.gastos.tudominio.com
 DJANGO_CSRF_TRUSTED_ORIGINS=https://staging.gastos.tudominio.com
 WS_URL=wss://api.staging.gastos.tudominio.com/ws/notificaciones/
+# Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
+OAUTH_ISSUER=https://staging.gastos.tudominio.com/api/oauth
 WS_ORIGENES=https://staging.gastos.tudominio.com
 
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -13,6 +13,6 @@ DJANGO_SECRET_KEY_FALLBACKS=
 # Módulo 85: la clave privada que firma los JWT de la SPA. Una línea: uv run python manage.py generar_clave_jwt
 JWT_PRIVATE_KEY=
-# La pública, para el servicio de estadísticas (la escribe el mismo comando)
-JWT_PUBLIC_KEY=
+# Módulo 90: la clave privada que firma los ID tokens. Una línea: uv run python manage.py generar_clave_oidc
+OIDC_RSA_PRIVATE_KEY=
 
 # ── PostgreSQL y RabbitMQ (la contraseña va dos veces: sola y dentro de la URL) ──
```

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -55,6 +55,6 @@ jobs:
       - name: Lint y formato
         run: |
-          uv run ruff check .
-          uv run ruff format --check .
+          uv run ruff check . ../cli
+          uv run ruff format --check . ../cli
 
       - name: Migraciones al día
@@ -86,4 +86,6 @@ jobs:
           SMTP_PASSWORD: ci
           SENTRY_DSN: ""
+          OAUTH_ISSUER: https://gastos.example.com/api/oauth # módulo 90
+          OIDC_RSA_PRIVATE_KEY: ci # el check no la lee: solo tiene que existir
         run: uv run python manage.py check --deploy --fail-level WARNING
 
```

```bash
DJANGO_SETTINGS_MODULE=config.settings.prod … OAUTH_ISSUER=https://gastos.example.com/api/oauth \
    OIDC_RSA_PRIVATE_KEY="$CLAVE" uv run python manage.py check --deploy --fail-level WARNING
```

```text
System check identified no issues (2 silenced).
```

Los dos silenciados son decisiones con su comentario en `prod.py`: `security.W021` (la lista *preload* de HSTS, módulo 83) y `oauth2_provider.W008` (`http` para el *loopback* del CLI, §10). Los demás avisos del RFC 9700 de DOT no aparecen porque sus *gates* están activados.

Para **pasar a producción** (pasos con tus cuentas, como en el módulo 86):

1. `uv run python manage.py generar_clave_oidc` en tu máquina y `sops edit infra/secretos/produccion.env`: pega la línea en `OIDC_RSA_PRIVATE_KEY` (y lo mismo en `staging.env`, con **otra** clave). *Commit* y *pull request*.
2. Desplegar: `migrate` crea las tablas de DOT y `oauth_clienteoauth`.
3. En la VM: `docker compose exec web python manage.py crear_cliente_oauth "Gastos CLI" --tipo nativa --client-id gastos-cli --scopes "openid email gastos:leer gastos:escribir" --redirect-uri http://127.0.0.1/callback`.
4. En tu Mac: `GASTOS_EMISOR=https://gastos.tudominio.com/api/oauth uv run cli/gastos_cli.py login`. El *discovery* tiene que decir ese mismo `issuer`.

La verificación completa al terminar el cuerpo del módulo:

```bash
cd backend
uv run ruff check . ../cli && uv run ruff format --check . ../cli
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
uv run lint-imports
uv run pytest -n 4
cd ../frontend && npx ng test --watch=false && npx playwright test
```

```text
All checks passed!
1722 files already formatted
No changes detected
Contracts: 24 kept, 0 broken.
604 passed, 1 skipped, 6 warnings in 70.02s
      Tests  35 passed (35)
  12 passed (49.0s)
```

De los 604 tests de *backend*, 136 son de este módulo (los otros 468 vienen de los módulos anteriores). El que se salta es el de Kafka de siempre (módulo 85), que pasa con Kafka arrancado.

---

## ✅ Resultado del módulo

*Gastos* es un ***authorization server*** OAuth 2.1 + OpenID Connect con django-oauth-toolkit 3.4.1, dentro de la arquitectura hexagonal: una app `oauth` con su dominio (tipos de cliente, *redirect URIs*, *scopes* y lo que cada uno permite en un hogar), su *use case* y sus *adapters*. Emite *authorization codes* con PKCE S256 obligatorio, *access tokens* opacos de 10 minutos (guardados con *hash*), *refresh tokens* que rotan y revocan su familia si se reutilizan, *tokens* de *client credentials* para servicios e ID tokens RS256 verificables con su JWKS; rechaza *implicit* y *password*, y activa todo el RFC 9700 que DOT permite. El *login* y el consentimiento son páginas de Django con CSRF, sin `iframe`s y con límite de intentos. La API acepta *tokens* de aplicaciones **solo** donde se declara, y lo que hacen es la intersección de su *scope* y del rol del usuario, en el dominio. La cuenta, la autenticación y el *backoffice* no los aceptan. Y `gastos-cli` enseña el otro lado: PKCE, `state`, `iss`, `nonce`, la validación completa del ID token y dónde guardar un *refresh token*. Cada defensa tiene un test que falla si se quita.

## ❌ Errores típicos

- **Usar OAuth para hacer *login* sin OIDC**: aceptar un *access token* como prueba de identidad. Un *token* emitido para otra aplicación también "funciona". La identidad es el ID token, con su `aud`.
- **Decodificar el ID token sin validarlo** (o validarlo a medias): sin `aud`, sin `nonce`, eligiendo el algoritmo por la cabecera (`alg=none`, confusión HS256/RS256).
- ***Redirect URIs* con comodines o prefijos** "para las *previews*": cualquiera con un dominio que encaje recibe *codes*. Exactas, y una por entorno (módulo 91).
- **PKCE solo para móviles**: OAuth 2.1 lo pide a todos; también protege a un cliente confidencial de la inyección de *codes*.
- **`state` fijo o sin comprobar**: lo mismo que no tenerlo.
- **El *access token* en `localStorage` o en la URL**: un XSS o un *log* se lo llevan.
- ***Refresh tokens* que no rotan** en un *public client*: un robo pasa desapercibido 30 días.
- **Revocar solo en el cliente** al cerrar sesión: el *token* sigue vivo en el servidor.
- **Cumplir `prompt=login` o `max_age` solo en el ID token** (un `auth_time` honesto) sin volver a pedir la contraseña: OIDC exige que la pida el AS, y un cliente que lo usa antes de una acción sensible se queda sin protección.
- **Dejar que un parámetro de la URL decida si hay consentimiento** (`approval_prompt=auto` en DOT): quien manda el enlace consigue un *code* sin pantalla.
- **Confundir *scope* con permiso**: dar a `gastos:escribir` poderes de administrador, o comprobar solo el *scope* y olvidar el rol (o al revés).
- **Aceptar *tokens* OAuth en todas las vistas** (una clase de autenticación global): el *backoffice* y "cambiar contraseña" acaban aceptándolos.
- **Deducir el emisor de la petición detrás de un *proxy***: `iss` y *discovery* dicen el dominio interno y los clientes los rechazan. El emisor es configuración.
- **Pedir el `client_secret` a un *public client*** o "esconderlo" en el código de una SPA o una app móvil.
- **Registro abierto de clientes** sin política: cualquiera crea "Gastos Oficial" y pide permisos a tus usuarios (*consent phishing*).
- **Un `<meta name="referrer" content="no-referrer">` en una página con formularios**: el navegador manda `Origin: null` y el CSRF de Django rechaza el POST.

## 🏋️ Ejercicio

Tres ejercicios que completan el *authorization server* con lo que un producto real necesita: que el usuario **vea y retire** los accesos que ha dado, **rotar la clave** de firma sin cortes y un flujo para **máquinas sin navegador**.

1. **Aplicaciones conectadas (API + Angular).** En el menú de la cuenta, una pantalla "Aplicaciones conectadas" con las aplicaciones a las que el usuario ha dado acceso, lo que puede hacer cada una (en las mismas palabras que la pantalla de consentimiento), desde cuándo y cuándo renovó su *token* por última vez (su último uso, con el margen de lo que vive un *access token*: 10 minutos), y un botón "Retirar acceso" que pide confirmación. Retirarlo tiene que cortar **en ese instante** todo lo de esa aplicación para ese usuario: también el *access token* que le queden 9 minutos de vida. Una aplicación no puede ver ni tocar esta lista (ni siquiera la suya). Hazlo con la arquitectura de siempre: ¿qué es un *use case* de comando y qué uno de consulta?, ¿qué interfaces necesita cada uno? Con su test de Vitest y un E2E.
2. **Rotar la clave de los ID tokens sin invalidar los que están en vuelo.** Hoy hay una clave en `OIDC_RSA_PRIVATE_KEY`. Diseña el procedimiento para cambiarla sin que ningún cliente rechace un ID token bueno, teniendo en cuenta que los clientes guardan el JWKS una hora en caché. Escríbelo en `docs/runbook.md` y demuéstralo con un test que recorra los pasos. ¿Qué tiene que hacer un cliente que ve un `kid` que no conoce? ¿Y qué pasa con los *access tokens*?
3. ***Device authorization grant* (RFC 8628).** `gastos-cli login --dispositivo`, para usar el CLI en un servidor por SSH: enseña un código y la persona lo aprueba desde su móvil. django-oauth-toolkit 3.4.1 lo trae (compruébalo: `DeviceAuthorizationView` y compañía), pero mira con lupa qué valida y qué no: ¿comprueba los *scopes* y el tipo de cliente al **pedir** el código?, ¿implementa `slow_down`?, ¿qué pasa si el dispositivo pregunta **otra vez** después de recibir sus *tokens*? Y piensa en el *phishing* del `user_code`.

<details>
<summary>Solución</summary>

### 1. Aplicaciones conectadas

**Leer** la lista no cambia nada: un *use case* de consulta (`ListarAplicacionesConectadasUseCase`) con su ***query service*** (`IAplicacionConectadaQueryService`), que devuelve *read models*. **Retirar** el acceso sí: tiene una regla (solo se retira lo que existe, y solo lo tuyo) y un efecto delicado (revocar en bloque, en una transacción): un *use case* de comando (`RetirarAccesoUseCase`) con su ***command repository*** (`IConcesionCommandRepository`), que tiene dos implementaciones (django-oauth-toolkit y el *fake*), con sus *contract tests*.

```diff
diff --git a/backend/oauth/domain/exceptions/aplicacion_no_conectada_exception.py b/backend/oauth/domain/exceptions/aplicacion_no_conectada_exception.py
--- /dev/null
+++ b/backend/oauth/domain/exceptions/aplicacion_no_conectada_exception.py
@@ -0,0 +1,8 @@
+# oauth/domain/exceptions/aplicacion_no_conectada_exception.py (ejercicio 1 del módulo 90)
+from core.domain.exceptions.no_encontrado_exception import NoEncontradoException
+
+
+class AplicacionNoConectadaException(NoEncontradoException):
+    """Ejercicio 1: el usuario no tiene ningún acceso activo dado a esa aplicación (o no existe)."""
+
+    mensaje = "Esa aplicación no tiene acceso a tu cuenta."
diff --git a/backend/oauth/domain/read_models/__init__.py b/backend/oauth/domain/read_models/__init__.py
diff --git a/backend/oauth/domain/read_models/aplicacion_conectada.py b/backend/oauth/domain/read_models/aplicacion_conectada.py
--- /dev/null
+++ b/backend/oauth/domain/read_models/aplicacion_conectada.py
@@ -0,0 +1,12 @@
+# oauth/domain/read_models/aplicacion_conectada.py — una aplicación con acceso a la cuenta (ejercicio 1 del módulo 90)
+from dataclasses import dataclass
+from datetime import datetime
+
+
+@dataclass(frozen=True, slots=True)
+class AplicacionConectada:
+    client_id: str
+    nombre: str
+    scopes: tuple[str, ...]
+    desde: datetime  # el primer acceso que sigue vivo
+    ultimo_uso: datetime  # la última vez que renovó su token
diff --git a/backend/oauth/domain/repositories/i_aplicacion_conectada_query_service.py b/backend/oauth/domain/repositories/i_aplicacion_conectada_query_service.py
--- /dev/null
+++ b/backend/oauth/domain/repositories/i_aplicacion_conectada_query_service.py
@@ -0,0 +1,10 @@
+# oauth/domain/repositories/i_aplicacion_conectada_query_service.py — lectura (ejercicio 1 del módulo 90)
+from abc import ABC, abstractmethod
+
+from oauth.domain.read_models.aplicacion_conectada import AplicacionConectada
+
+
+class IAplicacionConectadaQueryService(ABC):
+    @abstractmethod
+    def listar(self, usuario_id: int) -> list[AplicacionConectada]:
+        """Las aplicaciones con acceso a la cuenta de este usuario, la de uso más reciente primero."""
diff --git a/backend/oauth/domain/repositories/i_concesion_command_repository.py b/backend/oauth/domain/repositories/i_concesion_command_repository.py
--- /dev/null
+++ b/backend/oauth/domain/repositories/i_concesion_command_repository.py
@@ -0,0 +1,13 @@
+# oauth/domain/repositories/i_concesion_command_repository.py — el acceso dado a cada aplicación (ejercicio 1 del módulo 90)
+from abc import ABC, abstractmethod
+
+
+class IConcesionCommandRepository(ABC):
+    """El acceso que un usuario ha dado a cada aplicación (sus refresh y access tokens vivos)."""
+
+    @abstractmethod
+    def tiene(self, usuario_id: int, client_id: str) -> bool: ...
+
+    @abstractmethod
+    def revocar(self, usuario_id: int, client_id: str) -> int:
+        """Revoca todos sus tokens de esa aplicación (refresh, access, ID tokens). Cuántas sesiones había."""
```

```python
# oauth/application/retirar_acceso_use_case/dtos/retirar_acceso_input_dto.py (ejercicio 1 del módulo 90)
from dataclasses import dataclass


@dataclass(frozen=True)
class RetirarAccesoInputDTO:
    usuario_id: int
    client_id: str
```

```python
# oauth/application/retirar_acceso_use_case/retirar_acceso_use_case.py — retirar el acceso a una aplicación (ejercicio 1 del módulo 90)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from oauth.application.retirar_acceso_use_case.dtos.retirar_acceso_input_dto import RetirarAccesoInputDTO
from oauth.application.retirar_acceso_use_case.i_retirar_acceso_use_case import IRetirarAccesoUseCase
from oauth.domain.exceptions.aplicacion_no_conectada_exception import AplicacionNoConectadaException
from oauth.domain.repositories.i_concesion_command_repository import IConcesionCommandRepository


class RetirarAccesoUseCase(IRetirarAccesoUseCase):
    """El usuario retira a una aplicación el acceso a su cuenta: sus tokens dejan de valer en ese instante (el
    refresh token y el access token; de nada serviría revocar solo el refresh y dejar 10 minutos de access)."""

    def __init__(self, *, concesiones: IConcesionCommandRepository, uow: IUnidadDeTrabajo):
        self.concesiones, self.uow = concesiones, uow

    def ejecutar(self, entrada: RetirarAccesoInputDTO) -> int:
        with self.uow:
            if not self.concesiones.tiene(entrada.usuario_id, entrada.client_id):
                raise AplicacionNoConectadaException()
            return self.concesiones.revocar(entrada.usuario_id, entrada.client_id)
```

```python
# oauth/application/listar_aplicaciones_conectadas_use_case/dtos/aplicacion_conectada_output_dto.py (ejercicio 1 del módulo 90)
from dataclasses import asdict, dataclass
from datetime import datetime

from oauth.domain.read_models.aplicacion_conectada import AplicacionConectada


@dataclass(frozen=True, slots=True)
class AplicacionConectadaOutputDTO:
    client_id: str
    nombre: str
    scopes: tuple[str, ...]
    desde: datetime
    ultimo_uso: datetime

    @classmethod
    def desde_read_model(cls, rm: AplicacionConectada) -> "AplicacionConectadaOutputDTO":
        return cls(**asdict(rm))
```

```python
# oauth/application/listar_aplicaciones_conectadas_use_case/listar_aplicaciones_conectadas_use_case.py — "Aplicaciones conectadas" (ejercicio 1 del módulo 90)
from oauth.application.listar_aplicaciones_conectadas_use_case.dtos.aplicacion_conectada_output_dto import (
    AplicacionConectadaOutputDTO,
)
from oauth.application.listar_aplicaciones_conectadas_use_case.dtos.listar_aplicaciones_conectadas_input_dto import (
    ListarAplicacionesConectadasInputDTO,
)
from oauth.application.listar_aplicaciones_conectadas_use_case.i_listar_aplicaciones_conectadas_use_case import (
    IListarAplicacionesConectadasUseCase,
)
from oauth.domain.repositories.i_aplicacion_conectada_query_service import IAplicacionConectadaQueryService


class ListarAplicacionesConectadasUseCase(IListarAplicacionesConectadasUseCase):
    """Las aplicaciones a las que el usuario ha dado acceso y lo que pueden hacer. Solo las suyas: el usuario es
    quien pregunta (no hay hogar ni rol que mirar)."""

    def __init__(self, *, aplicaciones: IAplicacionConectadaQueryService):
        self.aplicaciones = aplicaciones

    def ejecutar(self, entrada: ListarAplicacionesConectadasInputDTO) -> list[AplicacionConectadaOutputDTO]:
        return [AplicacionConectadaOutputDTO.desde_read_model(a) for a in self.aplicaciones.listar(entrada.usuario_id)]
```

Los *adapters*: cada *refresh token* vivo se revoca con `RefreshToken.revoke()` (lo marca y borra su *access token*); luego, lo que quede (un *access token* sin *refresh*) y los ID tokens emitidos. Un *access token* vigente sin *refresh* (el cliente revocó su *refresh* con RFC 7009, por ejemplo) también es acceso dado: hasta que caduca, la aplicación puede usarlo. Por eso cuenta para la lista y para retirar: `access_sueltos` es la consulta que comparten el *command repository* y el *query service*.

```python
# oauth/infrastructure/database/repositories/access_sueltos.py — los access tokens vivos sin refresh (ejercicio 1 del módulo 90)
from django.utils import timezone
from oauth2_provider.models import get_access_token_model

AccessToken = get_access_token_model()


def access_sueltos(**filtro):
    """Access tokens vigentes sin refresh token (un refresh revocado se lleva el suyo): también son acceso dado."""
    return AccessToken.objects.filter(expires__gt=timezone.now(), refresh_token__isnull=True, **filtro)
```

```python
# oauth/infrastructure/database/repositories/concesion_command_repository_orm.py — IConcesionCommandRepository con los tokens de django-oauth-toolkit (ejercicio 1)
from oauth2_provider.models import get_access_token_model, get_id_token_model, get_refresh_token_model

from oauth.domain.repositories.i_concesion_command_repository import IConcesionCommandRepository
from oauth.infrastructure.database.repositories.access_sueltos import access_sueltos

AccessToken, IDToken, RefreshToken = get_access_token_model(), get_id_token_model(), get_refresh_token_model()


class ConcesionCommandRepositoryORM(IConcesionCommandRepository):
    def _vivos(self, usuario_id, client_id):
        return RefreshToken.objects.filter(user_id=usuario_id, application__client_id=client_id, revoked__isnull=True)

    def tiene(self, usuario_id, client_id):
        sueltos = access_sueltos(user_id=usuario_id, application__client_id=client_id)
        return self._vivos(usuario_id, client_id).exists() or sueltos.exists()

    def revocar(self, usuario_id, client_id):
        sesiones = access_sueltos(user_id=usuario_id, application__client_id=client_id).count()
        for refresh in self._vivos(usuario_id, client_id).select_for_update():
            refresh.revoke()  # lo marca revocado y borra su access token
            sesiones += 1
        # Lo que quede (un access token sin refresh) y los ID tokens emitidos: fuera también
        AccessToken.objects.filter(user_id=usuario_id, application__client_id=client_id).delete()
        IDToken.objects.filter(user_id=usuario_id, application__client_id=client_id).delete()
        return sesiones
```

```python
# oauth/infrastructure/database/repositories/aplicacion_conectada_query_service_orm.py — "Aplicaciones conectadas" (ejercicio 1 del módulo 90)
from django.db.models import Max, Min
from oauth2_provider.models import get_refresh_token_model

from oauth.domain.read_models.aplicacion_conectada import AplicacionConectada
from oauth.domain.repositories.i_aplicacion_conectada_query_service import IAplicacionConectadaQueryService
from oauth.infrastructure.database.repositories.access_sueltos import access_sueltos

RefreshToken = get_refresh_token_model()


class AplicacionConectadaQueryServiceORM(IAplicacionConectadaQueryService):
    def listar(self, usuario_id: int) -> list[AplicacionConectada]:
        """Las aplicaciones con algún refresh token vivo de este usuario (o un access token vigente sin él: también
        puede usarlo), y los scopes que le ha dado."""
        vivos = RefreshToken.objects.filter(user_id=usuario_id, revoked__isnull=True)
        sueltos = access_sueltos(user_id=usuario_id)
        apps: dict[str, dict] = {}
        for consulta in (vivos, sueltos):
            filas = consulta.values("application__client_id", "application__name").annotate(
                desde=Min("created"), ultimo_uso=Max("updated")
            )
            for f in filas:
                app = apps.setdefault(f["application__client_id"], f | {"scopes": set()})
                app["desde"] = min(app["desde"], f["desde"])
                app["ultimo_uso"] = max(app["ultimo_uso"], f["ultimo_uso"])
        for client_id, scope in [
            *vivos.filter(access_token__isnull=False).values_list("application__client_id", "access_token__scope"),
            *sueltos.values_list("application__client_id", "scope"),
        ]:
            apps[client_id]["scopes"].update(scope.split())
        return [
            AplicacionConectada(
                client_id=client_id,
                nombre=app["application__name"],
                scopes=tuple(sorted(app["scopes"])),
                desde=app["desde"],
                ultimo_uso=app["ultimo_uso"],
            )
            for client_id, app in sorted(apps.items(), key=lambda par: par[1]["ultimo_uso"], reverse=True)
        ]
```

La API, en la cuenta (`/api/v1/auth/aplicaciones/`) y **sin** `AceptaOAuth`: solo con el JWT de la SPA.

```python
# oauth/infrastructure/api/v1/serializers/aplicacion_conectada_serializer.py (ejercicio 1 del módulo 90)
from rest_framework import serializers


class AplicacionConectadaSerializer(serializers.Serializer):
    client_id = serializers.CharField()
    nombre = serializers.CharField()
    scopes = serializers.ListField(child=serializers.CharField())
    desde = serializers.DateTimeField()
    ultimo_uso = serializers.DateTimeField()
```

```python
# oauth/infrastructure/api/v1/views/aplicaciones_conectadas_view.py — "Aplicaciones conectadas" en la cuenta del usuario (ejercicio 1 del módulo 90)
#
# Solo con la sesión de la SPA (su JWT): no aceptan tokens OAuth (sin AceptaOAuth). Una aplicación no puede ver a
# qué otras ha dado acceso el usuario, ni quitarles (o quitarse) nada.
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from oauth.application.listar_aplicaciones_conectadas_use_case.dtos.listar_aplicaciones_conectadas_input_dto import (
    ListarAplicacionesConectadasInputDTO,
)
from oauth.infrastructure import container
from oauth.infrastructure.api.v1.serializers.aplicacion_conectada_serializer import AplicacionConectadaSerializer


class AplicacionesConectadasView(APIView):
    """Las aplicaciones a las que has dado acceso a tu cuenta, con lo que pueden hacer."""

    @extend_schema(responses=AplicacionConectadaSerializer(many=True))
    def get(self, request, *args, **kwargs):
        entrada = ListarAplicacionesConectadasInputDTO(request.user.pk)
        aplicaciones = container.listar_aplicaciones_conectadas().ejecutar(entrada)
        return Response(AplicacionConectadaSerializer(aplicaciones, many=True).data)
```

```python
# oauth/infrastructure/api/v1/views/retirar_acceso_view.py — retirar el acceso a una aplicación (ejercicio 1 del módulo 90)
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from oauth.application.retirar_acceso_use_case.dtos.retirar_acceso_input_dto import RetirarAccesoInputDTO
from oauth.infrastructure import container


class RetirarAccesoView(APIView):
    """Retira el acceso a una aplicación: sus tokens dejan de valer al momento."""

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, client_id, *args, **kwargs):
        container.retirar_acceso().ejecutar(RetirarAccesoInputDTO(request.user.pk, client_id))
        return Response(status=204)
```

```python
# oauth/infrastructure/api/v1/urls.py — /api/v1/auth/aplicaciones/ (ejercicio 1 del módulo 90)
from django.urls import path

from oauth.infrastructure.api.v1.views.aplicaciones_conectadas_view import AplicacionesConectadasView
from oauth.infrastructure.api.v1.views.retirar_acceso_view import RetirarAccesoView

urlpatterns = [
    path("", AplicacionesConectadasView.as_view(), name="aplicaciones-conectadas"),
    path("<str:client_id>/", RetirarAccesoView.as_view(), name="aplicacion-retirar"),
]
```

```diff
diff --git a/backend/config/api_v1.py b/backend/config/api_v1.py
--- a/backend/config/api_v1.py
+++ b/backend/config/api_v1.py
@@ -6,4 +6,5 @@ from django.urls import include, path
 
 urlpatterns = [
+    path("auth/aplicaciones/", include("oauth.infrastructure.api.v1.urls")),  # ejercicio 1 del módulo 90
     path("auth/", include("usuarios.infrastructure.api.v1.urls")),
     path("", include("hogares.infrastructure.api.v1.urls")),
diff --git a/backend/oauth/infrastructure/container.py b/backend/oauth/infrastructure/container.py
--- a/backend/oauth/infrastructure/container.py
+++ b/backend/oauth/infrastructure/container.py
@@ -1,9 +1,29 @@
 # oauth/infrastructure/container.py — composition root del authorization server (módulo 90)
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
+from oauth.application.listar_aplicaciones_conectadas_use_case.i_listar_aplicaciones_conectadas_use_case import (
+    IListarAplicacionesConectadasUseCase,
+)
+from oauth.application.listar_aplicaciones_conectadas_use_case.listar_aplicaciones_conectadas_use_case import (
+    ListarAplicacionesConectadasUseCase,
+)
 from oauth.application.registrar_cliente_use_case.i_registrar_cliente_use_case import IRegistrarClienteUseCase
 from oauth.application.registrar_cliente_use_case.registrar_cliente_use_case import RegistrarClienteUseCase
+from oauth.application.retirar_acceso_use_case.i_retirar_acceso_use_case import IRetirarAccesoUseCase
+from oauth.application.retirar_acceso_use_case.retirar_acceso_use_case import RetirarAccesoUseCase
+from oauth.infrastructure.database.repositories.aplicacion_conectada_query_service_orm import (
+    AplicacionConectadaQueryServiceORM,
+)
 from oauth.infrastructure.database.repositories.cliente_command_repository_orm import ClienteCommandRepositoryORM
+from oauth.infrastructure.database.repositories.concesion_command_repository_orm import ConcesionCommandRepositoryORM
 
 
 def registrar_cliente() -> IRegistrarClienteUseCase:
     return RegistrarClienteUseCase(clientes=ClienteCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
+def retirar_acceso() -> IRetirarAccesoUseCase:  # ejercicio 1
+    return RetirarAccesoUseCase(concesiones=ConcesionCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
+def listar_aplicaciones_conectadas() -> IListarAplicacionesConectadasUseCase:  # ejercicio 1
+    return ListarAplicacionesConectadasUseCase(aplicaciones=AplicacionConectadaQueryServiceORM())
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -362,4 +362,5 @@ name = "Los adapters de oauth son suyos (las demás APIs solo usan su autenticac
 type = "protected"
 protected_modules = [
+    "oauth.infrastructure.api.v1",
     "oauth.infrastructure.crypto",
     "oauth.infrastructure.database",
```

Los tests: el *use case* con *fakes*, el *command repository* con *contract tests* (el *fake* y DOT, los mismos tests; con DOT, los *tokens* salen del flujo de verdad) y la API:

```python
# oauth/tests/fakes/concesion_command_repository_fake.py — IConcesionCommandRepository en memoria (ejercicio 1 del módulo 90)
from oauth.domain.repositories.i_concesion_command_repository import IConcesionCommandRepository


class ConcesionCommandRepositoryFake(IConcesionCommandRepository):
    """{(usuario_id, client_id): sesiones vivas}."""

    def __init__(self):
        self.sesiones: dict[tuple[int, str], int] = {}

    def dar(self, usuario_id, client_id, sesiones=1):  # para preparar los tests
        self.sesiones[usuario_id, client_id] = self.sesiones.get((usuario_id, client_id), 0) + sesiones

    def tiene(self, usuario_id, client_id):
        return self.sesiones.get((usuario_id, client_id), 0) > 0

    def revocar(self, usuario_id, client_id):
        return self.sesiones.pop((usuario_id, client_id), 0)
```

```diff
diff --git a/backend/oauth/tests/fakes/mundo.py b/backend/oauth/tests/fakes/mundo.py
--- a/backend/oauth/tests/fakes/mundo.py
+++ b/backend/oauth/tests/fakes/mundo.py
@@ -4,10 +4,13 @@ tests/infrastructure/database/repositories/test_command_repositories.py."""
 from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
 from oauth.application.registrar_cliente_use_case.registrar_cliente_use_case import RegistrarClienteUseCase
+from oauth.application.retirar_acceso_use_case.retirar_acceso_use_case import RetirarAccesoUseCase
 from oauth.tests.fakes.cliente_command_repository_fake import ClienteCommandRepositoryFake
+from oauth.tests.fakes.concesion_command_repository_fake import ConcesionCommandRepositoryFake
 
 
 class Mundo:
     def __init__(self):
-        self.clientes = ClienteCommandRepositoryFake()
-        self.uow = UnidadDeTrabajoFake(self.clientes)
+        self.clientes, self.concesiones = ClienteCommandRepositoryFake(), ConcesionCommandRepositoryFake()
+        self.uow = UnidadDeTrabajoFake(self.clientes, self.concesiones)
         self.registrar = RegistrarClienteUseCase(clientes=self.clientes, uow=self.uow)
+        self.retirar = RetirarAccesoUseCase(concesiones=self.concesiones, uow=self.uow)
```

```python
# backend/oauth/tests/application/test_retirar_acceso_use_case.py
"""Retirar el acceso a una aplicación (ejercicio 1 del módulo 90), con fakes."""

import pytest

from oauth.application.retirar_acceso_use_case.dtos.retirar_acceso_input_dto import RetirarAccesoInputDTO
from oauth.domain.exceptions.aplicacion_no_conectada_exception import AplicacionNoConectadaException
from oauth.tests.fakes.mundo import Mundo


def test_retirar_el_acceso_revoca_todas_sus_sesiones():
    m = Mundo()
    m.concesiones.dar(7, "gastos-cli", sesiones=2)  # en el portátil y en el servidor
    m.concesiones.dar(7, "otra-app")
    assert m.retirar.ejecutar(RetirarAccesoInputDTO(7, "gastos-cli")) == 2
    assert not m.concesiones.tiene(7, "gastos-cli") and m.concesiones.tiene(7, "otra-app")


def test_solo_las_tuyas():
    m = Mundo()
    m.concesiones.dar(8, "gastos-cli")  # las de otro usuario
    with pytest.raises(AplicacionNoConectadaException):
        m.retirar.ejecutar(RetirarAccesoInputDTO(7, "gastos-cli"))
    assert m.concesiones.tiene(8, "gastos-cli")
```

```diff
diff --git a/backend/oauth/tests/infrastructure/database/repositories/test_command_repositories.py b/backend/oauth/tests/infrastructure/database/repositories/test_command_repositories.py
--- a/backend/oauth/tests/infrastructure/database/repositories/test_command_repositories.py
+++ b/backend/oauth/tests/infrastructure/database/repositories/test_command_repositories.py
@@ -2,12 +2,16 @@
 
 import pytest
-from oauth2_provider.models import Application
+from oauth2_provider.models import AccessToken, Application
 
+from conftest import UsuarioFactory
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
 from oauth.domain.enums.tipo_cliente import TipoCliente
 from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
 from oauth.infrastructure.database.repositories.cliente_command_repository_orm import ClienteCommandRepositoryORM
+from oauth.infrastructure.database.repositories.concesion_command_repository_orm import ConcesionCommandRepositoryORM
 from oauth.models import ClienteOAuth
 from oauth.tests.fakes.cliente_command_repository_fake import ClienteCommandRepositoryFake
+from oauth.tests.fakes.concesion_command_repository_fake import ConcesionCommandRepositoryFake
+from oauth.tests.infrastructure.flujo import refrescar, registrar, tokens
 
 pytestmark = pytest.mark.django_db
@@ -49,2 +53,36 @@ def test_lo_que_guarda_django_oauth_toolkit():
     assert (monitor.client_type, monitor.authorization_grant_type) == ("confidential", "client-credentials")
     assert ClienteOAuth.objects.get(aplicacion=monitor).scopes == ["operaciones:leer"]
+
+
+# ── Ejercicio 1: el port Concesiones ──
+@pytest.fixture(params=["fake", "dot"])
+def concesiones(request):
+    """(adapter, dar(usuario, client_id)): en el fake se apunta; con DOT, el flujo de verdad (tokens())."""
+    if request.param == "fake":
+        fake = ConcesionCommandRepositoryFake()
+        return fake, lambda usuario, client_id: fake.dar(usuario.pk, client_id)
+    return ConcesionCommandRepositoryORM(), lambda usuario, client_id: tokens(usuario, client_id=client_id)
+
+
+def test_concesiones_tiene_y_revocar(concesiones):
+    adapter, dar = concesiones
+    registrar()
+    registrar("otra-app")
+    ana, luis = UsuarioFactory(), UsuarioFactory()
+    dar(ana, "gastos-cli")
+    dar(ana, "gastos-cli")  # dos sesiones (dos equipos)
+    dar(ana, "otra-app")
+    dar(luis, "gastos-cli")
+    assert adapter.tiene(ana.pk, "gastos-cli") and not adapter.tiene(ana.pk, "no-existe")
+    assert adapter.revocar(ana.pk, "gastos-cli") == 2
+    assert not adapter.tiene(ana.pk, "gastos-cli")
+    assert adapter.tiene(ana.pk, "otra-app") and adapter.tiene(luis.pk, "gastos-cli")  # nada más
+
+
+def test_revocar_con_dot_invalida_refresh_y_access():
+    registrar()
+    ana = UsuarioFactory()
+    t = tokens(ana)
+    ConcesionCommandRepositoryORM().revocar(ana.pk, "gastos-cli")
+    assert refrescar(t["refresh_token"]).json()["error"] == "invalid_grant"
+    assert not AccessToken.objects.exists()
```

```python
# backend/oauth/tests/infrastructure/api/v1/test_aplicaciones_api.py
"""Aplicaciones conectadas en la API de la cuenta (ejercicio 1 del módulo 90)."""

import pytest
from oauth2_provider.models import RefreshToken
from rest_framework.test import APIClient

from conftest import UsuarioFactory
from oauth.tests.infrastructure.flujo import registrar, tokens

pytestmark = pytest.mark.django_db
URL = "/api/v1/auth/aplicaciones/"


@pytest.fixture
def ana(cliente):
    registrar(nombre="Gastos CLI")
    ana = UsuarioFactory()
    return ana, cliente(ana)


def test_lista_lo_que_has_dado_y_a_quien(ana):
    usuario, spa = ana
    tokens(usuario, scope="openid gastos:leer")
    tokens(usuario, scope="openid email gastos:leer gastos:escribir")  # otra sesión, con más scopes
    registrar("otra-app")
    tokens(UsuarioFactory(), client_id="otra-app")  # las de otro usuario no salen
    (app,) = spa.get(URL).json()
    assert (app["client_id"], app["nombre"]) == ("gastos-cli", "Gastos CLI")
    assert app["scopes"] == ["email", "gastos:escribir", "gastos:leer", "openid"]
    assert app["desde"] <= app["ultimo_uso"]


def test_retirar_el_acceso_corta_sus_tokens_al_momento(ana):
    usuario, spa = ana
    t = tokens(usuario)
    con_token = APIClient()
    con_token.credentials(HTTP_AUTHORIZATION=f"Bearer {t['access_token']}")
    assert con_token.get("/api/v1/hogares/").status_code == 200

    assert spa.delete(f"{URL}gastos-cli/").status_code == 204
    assert con_token.get("/api/v1/hogares/").status_code == 401  # el access token, también (no espera 10 min)
    assert spa.get(URL).json() == []
    assert spa.delete(f"{URL}gastos-cli/").status_code == 404


def test_un_access_token_sin_refresh_tambien_se_retira(ana):
    """Un access token vigente sin refresh (p. ej., su refresh revocado por el cliente) sigue dando acceso hasta que
    caduca: la aplicación sale en la lista y se le puede retirar."""
    usuario, spa = ana
    t = tokens(usuario)
    RefreshToken.objects.filter(user=usuario).delete()  # solo queda el access token
    con_token = APIClient()
    con_token.credentials(HTTP_AUTHORIZATION=f"Bearer {t['access_token']}")
    assert con_token.get("/api/v1/hogares/").status_code == 200
    assert [a["client_id"] for a in spa.get(URL).json()] == ["gastos-cli"]
    assert spa.delete(f"{URL}gastos-cli/").status_code == 204
    assert con_token.get("/api/v1/hogares/").status_code == 401


def test_una_aplicacion_no_ve_ni_toca_las_aplicaciones_conectadas(ana):
    usuario, _ = ana
    t = tokens(usuario, scope="openid gastos:leer gastos:escribir")
    con_token = APIClient()
    con_token.credentials(HTTP_AUTHORIZATION=f"Bearer {t['access_token']}")
    assert con_token.get(URL).status_code == 401
    assert con_token.delete(f"{URL}gastos-cli/").status_code == 401


def test_sin_sesion(ana):
    assert APIClient().get(URL).status_code == 401
```

En Angular, una *feature* nueva, `cuenta/` ("Mi cuenta"), con la estructura del módulo 80: el HTTP en su *service* y una *page* con TanStack Query (la lista) y una *mutation* (retirar), con el diálogo de confirmación de siempre (`Confirmaciones`):

```typescript
// frontend/src/app/features/cuenta/services/cuenta-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { AplicacionConectada } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

/** "Mi cuenta": lo que la persona ve y cambia de su propia cuenta. */
@Service()
export class CuentaApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  // ── Aplicaciones conectadas (módulo 90, ejercicio 1)
  aplicaciones() {
    return this.http.get<AplicacionConectada[]>(`${this.api}/auth/aplicaciones/`);
  }

  retirarAcceso(clientId: string) {
    return this.http.delete<void>(`${this.api}/auth/aplicaciones/${encodeURIComponent(clientId)}/`);
  }
}
```

```typescript
// frontend/src/app/features/cuenta/pages/aplicaciones/aplicaciones.ts
import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { AplicacionConectada } from '../../../../core/api/tipos';
import { Avisos } from '../../../../core/http/avisos';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { CuentaApi } from '../../services/cuenta-api';

/** Lo que significa cada scope, en palabras de la persona (las mismas que la pantalla de consentimiento). */
const SCOPES: Record<string, string> = {
  openid: 'Saber quién eres',
  profile: 'Ver tu nombre, tu idioma y tu zona horaria',
  email: 'Ver tu email',
  'gastos:leer': 'Ver los movimientos, las cuentas y el resumen de tus hogares',
  'gastos:escribir': 'Apuntar movimientos en tus hogares',
};

/**
 * Módulo 90 (ejercicio 1): las aplicaciones a las que has dado acceso a tu cuenta (el CLI, la app móvil…) y el
 * botón para retirárselo. Retirarlo revoca sus tokens en el servidor al momento: deja de funcionar ya.
 */
@Component({
  selector: 'app-aplicaciones',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  templateUrl: './aplicaciones.html',
})
export default class Aplicaciones {
  private readonly api = inject(CuentaApi);
  private readonly queryClient = inject(QueryClient);
  private readonly confirmaciones = inject(Confirmaciones);
  private readonly avisos = inject(Avisos);

  protected readonly aplicaciones = injectQuery(() => ({
    queryKey: ['aplicaciones'],
    queryFn: () => lastValueFrom(this.api.aplicaciones()),
  }));

  protected readonly retirada = injectMutation(() => ({
    mutationFn: (a: AplicacionConectada) => lastValueFrom(this.api.retirarAcceso(a.client_id)),
    onSuccess: (_: void, a: AplicacionConectada) => {
      this.avisos.exito(`«${a.nombre}» ya no tiene acceso a tu cuenta`);
      return this.queryClient.invalidateQueries({ queryKey: ['aplicaciones'] });
    },
  }));

  protected describir(scope: string) {
    return SCOPES[scope] ?? scope;
  }

  protected async retirar(a: AplicacionConectada) {
    const seguro = await this.confirmaciones.preguntar(
      `¿Retirar el acceso a «${a.nombre}»?`,
      'Dejará de funcionar ahora mismo en todos los equipos donde la uses. Para volver a usarla, tendrás que darle acceso otra vez.',
      'Retirar acceso',
    );
    if (seguro) this.retirada.mutate(a);
  }
}
```

```html
<!-- frontend/src/app/features/cuenta/pages/aplicaciones/aplicaciones.html -->
<h1 class="mb-1 text-2xl font-medium">Aplicaciones conectadas</h1>
<p class="mb-4 text-sm text-texto-suave">
  Pueden usar tu cuenta en tu nombre, y nunca más de lo que te permite tu rol en cada hogar.
</p>
<ul class="divide-y rounded-lg border">
  @for (a of aplicaciones.data() ?? []; track a.client_id) {
    <li class="flex items-start gap-3 p-3">
      <mat-icon class="mt-1">apps</mat-icon>
      <div class="flex-1">
        <span class="block font-medium">{{ a.nombre }}</span>
        <ul class="list-disc pl-5 text-sm">
          @for (s of a.scopes; track s) {
            <li>{{ describir(s) }}</li>
          }
        </ul>
        <span class="block text-xs text-texto-suave"
          >Desde {{ a.desde | date: 'mediumDate' }} · último uso
          {{ a.ultimo_uso | date: 'short' }}</span
        >
      </div>
      <button mat-stroked-button (click)="retirar(a)" [disabled]="retirada.isPending()">
        Retirar acceso
      </button>
    </li>
  } @empty {
    <li class="p-3 text-texto-suave">Ninguna aplicación tiene acceso a tu cuenta.</li>
  }
</ul>
```

```diff
diff --git a/frontend/src/app/app.routes.ts b/frontend/src/app/app.routes.ts
--- a/frontend/src/app/app.routes.ts
+++ b/frontend/src/app/app.routes.ts
@@ -84,4 +84,9 @@ export const routes: Routes = [
           import('./features/notificaciones/pages/notificaciones/notificaciones'),
       },
+      // Módulo 90 (ejercicio 1): a qué aplicaciones has dado acceso a tu cuenta
+      {
+        path: 'aplicaciones',
+        loadComponent: () => import('./features/cuenta/pages/aplicaciones/aplicaciones'),
+      },
       // Backoffice (módulos 79 y 81): solo el personal; el código ni se descarga para los demás
       {
diff --git a/frontend/src/app/core/api/tipos.ts b/frontend/src/app/core/api/tipos.ts
--- a/frontend/src/app/core/api/tipos.ts
+++ b/frontend/src/app/core/api/tipos.ts
@@ -28,4 +28,5 @@ export type Informe = S['Informe'];
 export type Notificacion = S['Notificacion'];
 export type TicketWs = S['TicketWs'];
+export type AplicacionConectada = S['AplicacionConectada']; // módulo 90, ejercicio 1
 
 export type Rol = 'admin' | 'miembro' | 'lector';
diff --git a/frontend/src/app/core/layout/shell/shell.html b/frontend/src/app/core/layout/shell/shell.html
--- a/frontend/src/app/core/layout/shell/shell.html
+++ b/frontend/src/app/core/layout/shell/shell.html
@@ -53,4 +53,7 @@
           ><mat-icon>notifications</mat-icon> Notificaciones</a
         >
+        <a mat-menu-item routerLink="/aplicaciones"
+          ><mat-icon>apps</mat-icon> Aplicaciones conectadas</a
+        >
         @if (auth.usuario()?.es_personal) {
           <a mat-menu-item routerLink="/soporte"><mat-icon>support_agent</mat-icon> Soporte</a>
```

```typescript
// frontend/src/app/features/cuenta/pages/aplicaciones/aplicaciones.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { AplicacionConectada } from '../../../../core/api/tipos';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import Aplicaciones from './aplicaciones';

const CLI: AplicacionConectada = {
  client_id: 'gastos-cli',
  nombre: 'Gastos CLI',
  scopes: ['gastos:leer', 'openid'],
  desde: '2026-10-20T10:00:00Z',
  ultimo_uso: '2026-10-22T18:30:00Z',
};

describe('Aplicaciones conectadas', () => {
  let ctrl: HttpTestingController;
  let confirmar: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    confirmar = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: Confirmaciones, useValue: { preguntar: confirmar } },
      ],
    });
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  /** Una vuelta del event loop: lo que el componente hace tras un await (el diálogo, la mutation de TanStack). */
  const vuelta = () => new Promise((r) => setTimeout(r));

  /** La petición `url`, en cuanto el componente la haga (tras sus await: el diálogo, la mutation, la recarga). */
  async function peticion(url: string) {
    for (let i = 0; i < 50; i++) {
      const [r] = ctrl.match(url);
      if (r) return r;
      await vuelta();
    }
    throw new Error(`El componente no ha pedido ${url}`);
  }

  /** TanStack Query avisa del resultado fuera de la change detection de Angular: se espera a verlo pintado. */
  async function hasta(fixture: ComponentFixture<Aplicaciones>, texto: string) {
    await vi.waitFor(async () => {
      await fixture.whenStable();
      expect(fixture.nativeElement.textContent).toContain(texto);
    });
  }

  async function pintar() {
    const fixture = TestBed.createComponent(Aplicaciones);
    (await peticion('/api/v1/auth/aplicaciones/')).flush([CLI]);
    await hasta(fixture, 'Gastos CLI');
    return fixture;
  }

  it('enseña cada aplicación con lo que puede hacer, en palabras de la persona', async () => {
    const texto = (await pintar()).nativeElement.textContent;
    expect(texto).toContain('Gastos CLI');
    expect(texto).toContain('Ver los movimientos, las cuentas y el resumen de tus hogares');
    expect(texto).toContain('Saber quién eres');
  });

  it('retirar el acceso pide confirmación, llama a la API y vuelve a cargar la lista', async () => {
    const fixture = await pintar();
    confirmar.mockResolvedValue(true);
    fixture.nativeElement.querySelector('button').click();
    const borrado = await peticion('/api/v1/auth/aplicaciones/gastos-cli/');
    expect(confirmar).toHaveBeenCalledOnce();
    expect(borrado.request.method).toBe('DELETE');
    borrado.flush(null, { status: 204, statusText: 'No Content' });
    (await peticion('/api/v1/auth/aplicaciones/')).flush([]); // la lista, otra vez (invalidateQueries)
    await hasta(fixture, 'Ninguna aplicación tiene acceso a tu cuenta.');
  });

  it('si no lo confirma, no se toca nada', async () => {
    const fixture = await pintar();
    confirmar.mockResolvedValue(false);
    fixture.nativeElement.querySelector('button').click();
    await vuelta();
    expect(confirmar).toHaveBeenCalledOnce();
    ctrl.expectNone('/api/v1/auth/aplicaciones/gastos-cli/');
  });
});
```

TanStack Query avisa de sus resultados fuera de la *change detection* de Angular y la recarga tras la *mutation* llega un poco después: el *spec* espera a cada petición (`peticion()`) y a ver el texto pintado (`hasta()`) en vez de suponer cuándo ocurre.

Y el recorrido completo en un navegador: una aplicación obtiene su *token*, el usuario la ve en la lista, le retira el acceso y el *token* deja de valer en el acto:

```diff
diff --git a/frontend/e2e/oauth.spec.ts b/frontend/e2e/oauth.spec.ts
--- a/frontend/e2e/oauth.spec.ts
+++ b/frontend/e2e/oauth.spec.ts
@@ -3,5 +3,5 @@ import { createHash, randomBytes } from 'node:crypto';
 import { expect, Page, test } from '@playwright/test';
 
-import { DEMO } from './ayuda';
+import { DEMO, entrar } from './ayuda';
 
 /**
@@ -85,2 +85,37 @@ test('si el usuario cancela, la aplicación recibe access_denied', async ({ page
   expect(vuelta()!.searchParams.has('code')).toBe(false);
 });
+
+// Ejercicio 1: el usuario ve a qué aplicaciones ha dado acceso y se lo retira desde la app
+test('aplicaciones conectadas: retirar el acceso corta el token al momento', async ({
+  page,
+  request,
+}) => {
+  const { verifier, challenge } = pkce();
+  const vuelta = await pedirAcceso(page, challenge);
+  await page.getByRole('button', { name: 'Permitir' }).click();
+  await expect.poll(() => vuelta()?.searchParams.get('code')).toBeTruthy();
+  const tokens = await (
+    await request.post('/api/oauth/token/', {
+      form: {
+        grant_type: 'authorization_code',
+        code: vuelta()!.searchParams.get('code')!,
+        redirect_uri: VUELTA,
+        client_id: 'gastos-cli',
+        code_verifier: verifier,
+      },
+    })
+  ).json();
+  const conToken = { headers: { Authorization: `Bearer ${tokens.access_token}` } };
+  expect((await request.get('/api/v1/hogares/', conToken)).status()).toBe(200);
+
+  await entrar(page);
+  await page.getByRole('button', { name: 'Mi cuenta' }).click();
+  await page.getByRole('menuitem', { name: 'Aplicaciones conectadas' }).click();
+  const fila = page.getByRole('listitem').filter({ hasText: 'Gastos CLI' });
+  await expect(fila).toContainText('Ver los movimientos, las cuentas y el resumen de tus hogares');
+  await fila.getByRole('button', { name: 'Retirar acceso' }).click();
+  await page.getByRole('alertdialog').getByRole('button', { name: 'Retirar acceso' }).click();
+  await expect(page.getByText('Ninguna aplicación tiene acceso a tu cuenta.')).toBeVisible();
+
+  expect((await request.get('/api/v1/hogares/', conToken)).status()).toBe(401);
+});
```

```text
  ✓   8 [chromium] › e2e/oauth.spec.ts:89:5 › aplicaciones conectadas: retirar el acceso corta el token al momento (5.4s)
```

### 2. Rotar la clave de los ID tokens

La clave es **publicar antes de usar**: los clientes guardan el JWKS en caché (una hora en Gastos), así que una clave nueva tiene que estar en el JWKS **antes** de que aparezca un ID token firmado con ella; y la vieja tiene que seguir publicada mientras haya ID tokens suyos vivos (10 minutos). django-oauth-toolkit publica en el JWKS la clave activa **y** las de `OIDC_RSA_PRIVATE_KEYS_INACTIVE`, y solo firma con la activa:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -242,12 +242,34 @@ SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/api/oauth/"
 # por este ajuste, que tiene que existir aunque usemos el de serie
 OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"
+
+
+def urls_del_emisor(emisor: str) -> dict:
+    """Lo que depende de la URL pública del authorization server (e2e.py y prod.py la cambian: lo vuelven a aplicar)."""
+    return {
+        "OIDC_ISS_ENDPOINT": emisor,
+        # Ejercicio 3 (device flow): adónde va la persona a escribir el código; con él ya puesto, para un QR
+        "OAUTH_DEVICE_VERIFICATION_URI": f"{emisor}/device/",
+        "OAUTH_DEVICE_VERIFICATION_URI_COMPLETE": f"{emisor}/device/?user_code={{user_code}}",
+    }
+
+
 OAUTH2_PROVIDER = {
     "OIDC_ENABLED": True,
-    "OIDC_ISS_ENDPOINT": OAUTH_ISSUER,
+    **urls_del_emisor(OAUTH_ISSUER),
     # La clave privada que firma los ID tokens (RS256); la pública, en el JWKS. `manage.py generar_clave_oidc`
     "OIDC_RSA_PRIVATE_KEY": env.str("OIDC_RSA_PRIVATE_KEY", multiline=True, default=""),
+    # Ejercicio 2: las claves que ya no firman (o todavía no), pero se publican en el JWKS: rotar sin cortes (runbook)
+    "OIDC_RSA_PRIVATE_KEYS_INACTIVE": [
+        clave.replace("\\n", "\n") for clave in env.list("OIDC_RSA_PRIVATE_KEYS_INACTIVE", default=[])
+    ],
     "OIDC_RESPONSE_TYPES_SUPPORTED": ["code"],  # solo authorization code: ni implicit ni hybrid
     "OIDC_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": ["client_secret_basic", "client_secret_post", "none"],
-    "OAUTH2_GRANT_TYPES_SUPPORTED": ["authorization_code", "refresh_token", "client_credentials"],
+    "OAUTH2_GRANT_TYPES_SUPPORTED": [
+        "authorization_code",
+        "refresh_token",
+        "client_credentials",
+        "urn:ietf:params:oauth:grant-type:device_code",  # ejercicio 3
+    ],
+    "DEVICE_FLOW_INTERVAL": 5,  # segundos entre consultas del dispositivo (más deprisa: slow_down)
     "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
     "SCOPES": {
```

(El *diff* de `base.py` incluye también los ajustes del ejercicio 3.) El procedimiento, en tres despliegues:

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -73,5 +73,15 @@ Si se ha filtrado o toca rotarla. Sin cortes para los usuarios:
 Con la vieja en *fallbacks*, lo firmado antes (enlaces de recuperación de contraseña, valores firmados) sigue valiendo; sin ella, deja de valer (comprobado). **Si la clave se filtró**, sáltate el periodo de gracia: vacía *fallbacks* desde el principio.
 
-Los JWT de la SPA se firman con `JWT_PRIVATE_KEY` (RS256, módulo 85), no con `SECRET_KEY`: rotar esta no cierra las sesiones de la app. Para cerrarlas todas (filtración de `JWT_PRIVATE_KEY`), genera otra (`manage.py generar_clave_jwt`) y despliega: todos los usuarios tendrán que volver a entrar. Y pon la pública nueva en `JWT_PUBLIC_KEY` del servicio de estadísticas, en el mismo despliegue.
+Los JWT de la SPA se firman con `JWT_PRIVATE_KEY` (RS256, módulo 85), no con `SECRET_KEY`: rotar esta no cierra las sesiones de la app. Para cerrarlas todas (filtración de `JWT_PRIVATE_KEY`), genera otra (`manage.py generar_clave_jwt`) y despliega: todos los usuarios tendrán que volver a entrar. El servicio de estadísticas no necesita nada: ve un `kid` nuevo y vuelve a pedir el JWKS (módulo 90).
+
+## Rotar la clave de los ID tokens (módulo 90, ejercicio 2)
+
+Los ID tokens del *authorization server* van firmados con `OIDC_RSA_PRIVATE_KEY`; las aplicaciones los verifican con la clave pública del JWKS (`/api/oauth/.well-known/jwks.json`), que eligen por el `kid` de la cabecera y guardan en caché hasta una hora (`Cache-Control: max-age=3600`). Para cambiarla sin que ningún cliente rechace un token bueno, en tres despliegues:
+
+1. **Publicar la nueva sin usarla.** `uv run python manage.py generar_clave_oidc` (en tu máquina) y `sops edit infra/secretos/produccion.env`: la nueva en `OIDC_RSA_PRIVATE_KEYS_INACTIVE`. Desplegar. El JWKS tiene dos claves; se sigue firmando con la vieja.
+2. **Firmar con la nueva**, pasada al menos una hora (que todas las cachés del JWKS la tengan): la nueva en `OIDC_RSA_PRIVATE_KEY` y la vieja en `OIDC_RSA_PRIVATE_KEYS_INACTIVE`. Desplegar. Los ID tokens ya emitidos (con el `kid` viejo) siguen verificándose.
+3. **Retirar la vieja**, pasado lo que dura un ID token (10 minutos): `OIDC_RSA_PRIVATE_KEYS_INACTIVE` vacío. Desplegar.
+
+Los access y refresh tokens no cambian: son opacos (no van firmados). **Si la clave se filtró**, ve directo al paso 3 con una clave nueva. Eso no anula la vieja al instante en todas partes: un cliente que guarda el JWKS en caché deja de aceptarla cuando vuelve a pedirlo (al ver un token con el `kid` nuevo o al caducar su caché). Hasta entonces, como mucho una hora (`max-age=3600`), aceptaría un ID token firmado con la clave filtrada; si no puedes asumirlo, reinicia tus propios clientes y avisa a los de terceros. `gastos-cli` no guarda el JWKS: lo pide en cada `login`.
 
 ## Rotar una clave de age (módulo 86, ejercicio 3)
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -15,4 +15,6 @@ JWT_PRIVATE_KEY=
 # Módulo 90: la clave privada que firma los ID tokens. Una línea: uv run python manage.py generar_clave_oidc
 OIDC_RSA_PRIVATE_KEY=
+# Solo mientras se rota la clave de los ID tokens (runbook): las que se publican en el JWKS sin firmar, por comas
+OIDC_RSA_PRIVATE_KEYS_INACTIVE=
 
 # ── PostgreSQL y RabbitMQ (la contraseña va dos veces: sola y dentro de la URL) ──
```

El test recorre las tres fases cambiando los ajustes como lo haría un despliegue:

```python
# backend/oauth/tests/infrastructure/web/test_rotacion.py
"""Rotar la clave que firma los ID tokens sin invalidar los que están en vuelo (ejercicio 2 del módulo 90)."""

import jwt
import pytest
from django.test import Client

from conftest import UsuarioFactory
from oauth.infrastructure.crypto.claves import nueva_clave_pem
from oauth.tests.infrastructure.flujo import registrar, tokens

pytestmark = pytest.mark.django_db


@pytest.fixture
def claves(settings):
    """fase(activa, inactivas): cambia las claves como lo haría un despliegue (OIDC_RSA_PRIVATE_KEY*)."""

    def fase(activa, *inactivas):
        settings.OAUTH2_PROVIDER = {
            **settings.OAUTH2_PROVIDER,
            "OIDC_RSA_PRIVATE_KEY": activa,
            "OIDC_RSA_PRIVATE_KEYS_INACTIVE": list(inactivas),
        }

    return fase


def jwks():
    return Client().get("/api/oauth/.well-known/jwks.json").json()


def verificar(id_token, conjunto):
    """Como cualquier cliente: la clave del JWKS con el kid del token, o ninguna."""
    kid = jwt.get_unverified_header(id_token)["kid"]
    clave = next((k for k in conjunto["keys"] if k["kid"] == kid), None)
    if clave is None:
        raise LookupError(f"kid desconocido: {kid}")
    return jwt.decode(id_token, jwt.PyJWK(clave).key, algorithms=["RS256"], audience="gastos-cli",
                      options={"verify_iss": False})  # fmt: skip


def test_rotar_en_tres_pasos(claves):
    registrar()
    ana = UsuarioFactory()
    vieja, nueva = nueva_clave_pem(), nueva_clave_pem()

    claves(vieja)
    en_vuelo = tokens(ana)["id_token"]  # emitido antes de rotar: tiene que seguir valiendo
    (kid_viejo,) = [k["kid"] for k in jwks()["keys"]]

    # 1. Publicar la nueva sin firmar con ella: los clientes la conocerán antes de ver un token firmado con ella
    claves(vieja, nueva)
    assert len(jwks()["keys"]) == 2
    assert jwt.get_unverified_header(tokens(ana)["id_token"])["kid"] == kid_viejo

    # 2. Firmar con la nueva; la vieja sigue en el JWKS
    claves(nueva, vieja)
    recien = tokens(ana)["id_token"]
    kid_nuevo = jwt.get_unverified_header(recien)["kid"]
    assert kid_nuevo != kid_viejo and {k["kid"] for k in jwks()["keys"]} == {kid_viejo, kid_nuevo}
    assert verificar(en_vuelo, jwks())["sub"] == verificar(recien, jwks())["sub"] == str(ana.pk)
    en_cache = jwks()  # el que un cliente se guarda ahora (max-age=3600), con las dos claves

    # 3. Retirar la vieja (pasados los 10 minutos que dura un ID token): lo firmado con ella ya no se verifica
    claves(nueva)
    assert [k["kid"] for k in jwks()["keys"]] == [kid_nuevo]
    verificar(recien, jwks())
    with pytest.raises(LookupError):
        verificar(en_vuelo, jwks())
    # …salvo para quien tiene el JWKS en caché: hasta que vuelva a pedirlo, la vieja le vale (si se filtró, también)
    assert verificar(en_vuelo, en_cache)["sub"] == str(ana.pk)


def test_los_access_tokens_no_dependen_de_la_clave(claves):
    """Son opacos: rotar la clave de los ID tokens no cierra ninguna sesión."""
    registrar()
    claves(nueva_clave_pem())
    t = tokens(UsuarioFactory())
    claves(nueva_clave_pem())
    assert Client().get("/api/oauth/userinfo/", HTTP_AUTHORIZATION=f"Bearer {t['access_token']}").status_code == 200
```

El cliente, por su parte, si ve un `kid` que no está en su JWKS, lo vuelve a pedir **una** vez (sin caché) antes de rechazar el *token* (`jwks_con_kid()`, del cuerpo del módulo). Una sola: un *token* con un `kid` inventado no debe convertir al cliente en un bucle de peticiones al servidor. Su test:

```python
# backend/oauth/tests/infrastructure/test_cli.py (extracto)
def test_si_el_kid_no_esta_en_el_jwks_se_vuelve_a_pedir_una_vez(clave):
    """Ejercicio 2: el servidor ha rotado su clave y el JWKS que teníamos (de una caché) aún no trae la nueva."""
    pem, jwks_nuevo = clave
    peticiones = []

    def servidor(request):
        peticiones.append(request.headers.get("Cache-Control"))
        return httpx.Response(200, json={"keys": []} if len(peticiones) == 1 else jwks_nuevo)

    with httpx.Client(transport=httpx.MockTransport(servidor)) as http:
        jwks = cli.jwks_con_kid(http, {"jwks_uri": "https://gastos.example.com/jwks"}, firmar(pem))
    assert jwks == jwks_nuevo and peticiones == [None, "no-cache"]
```

Los *access* y *refresh tokens* no cambian: son opacos, no van firmados (`test_los_access_tokens_no_dependen_de_la_clave`). Rotar la clave de los ID tokens no cierra ninguna sesión. **Si la clave se filtró**, no hay periodo de gracia: se retira la vieja en el mismo despliegue. Eso no la anula al instante en todas partes: un cliente que guarda el JWKS en caché deja de aceptarla cuando vuelve a pedirlo (al ver un token con el `kid` nuevo o al caducar su caché). Hasta entonces, como mucho una hora (`max-age=3600`), aceptaría un ID token firmado con la clave filtrada; si no puedes asumirlo, reinicia tus propios clientes y avisa a los de terceros. `gastos-cli` no guarda el JWKS: lo pide en cada `login`.

### 3. *Device authorization grant*

Lo primero, el dominio: un cuarto tipo de cliente con su flujo. Un *public client* sin *redirect URIs* que solo pide la API: el *device flow* de oauthlib no emite ID tokens (no hay inicio de sesión **en** el dispositivo; la persona se identifica en su móvil).

```diff
diff --git a/backend/oauth/domain/bo/cliente_nuevo.py b/backend/oauth/domain/bo/cliente_nuevo.py
--- a/backend/oauth/domain/bo/cliente_nuevo.py
+++ b/backend/oauth/domain/bo/cliente_nuevo.py
@@ -9,5 +9,4 @@ from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUri
 from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
 from oauth.domain.services.redirect_uris import validar_redirect_uri
-from oauth.domain.services.scopes import DE_SERVICIO, DEL_USUARIO
 
 CLIENT_ID = re.compile(r"[A-Za-z0-9._-]{3,100}")
@@ -29,10 +28,12 @@ class ClienteNuevo:
         if self.client_id is not None and not CLIENT_ID.fullmatch(self.client_id):
             raise ClientIdNoValidoException()
-        permitidos = DEL_USUARIO if self.tipo.con_usuario else DE_SERVICIO
+        permitidos = self.tipo.scopes_permitidos
         if not self.scopes or not self.scopes <= permitidos:
             raise ScopesNoValidosException(f"Un cliente {self.tipo} puede pedir: {', '.join(sorted(permitidos))}.")
-        if not self.tipo.con_usuario and self.redirect_uris:
-            raise RedirectUriNoValidaException("Un servicio no tiene redirect URIs: no hay navegador ni usuario.")
-        if self.tipo.con_usuario and not self.redirect_uris:
+        if not self.tipo.con_redirect and self.redirect_uris:
+            raise RedirectUriNoValidaException(
+                f"Un cliente {self.tipo} no tiene redirect URIs: no vuelve por el navegador."
+            )
+        if self.tipo.con_redirect and not self.redirect_uris:
             raise RedirectUriNoValidaException("Hace falta al menos una redirect URI.")
         for uri in self.redirect_uris:
diff --git a/backend/oauth/domain/enums/tipo_cliente.py b/backend/oauth/domain/enums/tipo_cliente.py
--- a/backend/oauth/domain/enums/tipo_cliente.py
+++ b/backend/oauth/domain/enums/tipo_cliente.py
@@ -6,7 +6,12 @@
 #   WEB       Un backend con secreto (confidential client). Authorization code + PKCE (también: OAuth 2.1).
 #   SERVICIO  Máquina a máquina, sin usuario: client credentials. Ni redirect ni scopes del usuario.
+#   DISPOSITIVO  (ejercicio 3) Sin navegador cómodo (el CLI por SSH, una tele): device authorization grant (RFC 8628).
+#             Public client, sin redirect. Solo la API: este flujo no emite ID tokens (no hay inicio de sesión EN
+#             el dispositivo; la persona se identifica en su móvil u ordenador).
 # Implicit y password no existen aquí: OAuth 2.1 y el RFC 9700 los retiran (y el servidor los rechaza igualmente).
 from enum import StrEnum
 
+from oauth.domain.services.scopes import DE_LA_API, DE_SERVICIO, DEL_USUARIO
+
 
 class TipoCliente(StrEnum):
@@ -14,10 +19,25 @@ class TipoCliente(StrEnum):
     WEB = "web"
     SERVICIO = "servicio"
+    DISPOSITIVO = "dispositivo"
 
     @property
     def confidencial(self) -> bool:
-        return self is not TipoCliente.NATIVA
+        return self in (TipoCliente.WEB, TipoCliente.SERVICIO)
 
     @property
     def con_usuario(self) -> bool:
         return self is not TipoCliente.SERVICIO
+
+    @property
+    def con_redirect(self) -> bool:
+        """Los que vuelven al cliente por el navegador (authorization code)."""
+        return self in (TipoCliente.NATIVA, TipoCliente.WEB)
+
+    @property
+    def scopes_permitidos(self) -> frozenset[str]:
+        return {
+            TipoCliente.NATIVA: DEL_USUARIO,
+            TipoCliente.WEB: DEL_USUARIO,
+            TipoCliente.SERVICIO: DE_SERVICIO,
+            TipoCliente.DISPOSITIVO: DE_LA_API,
+        }[self]
diff --git a/backend/oauth/domain/services/scopes.py b/backend/oauth/domain/services/scopes.py
--- a/backend/oauth/domain/services/scopes.py
+++ b/backend/oauth/domain/services/scopes.py
@@ -6,5 +6,6 @@ from oauth.domain.enums.scope import Scope
 
 IDENTIDAD = frozenset({Scope.OPENID, Scope.PROFILE, Scope.EMAIL})
-DEL_USUARIO = IDENTIDAD | {Scope.GASTOS_LEER, Scope.GASTOS_ESCRIBIR}
+DE_LA_API = frozenset({Scope.GASTOS_LEER, Scope.GASTOS_ESCRIBIR})
+DEL_USUARIO = IDENTIDAD | DE_LA_API
 DE_SERVICIO = frozenset({Scope.OPERACIONES_LEER})
 
diff --git a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
--- a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
+++ b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
@@ -15,7 +15,8 @@ class ClienteOAuth(models.Model):
         WEB = "web", _("Aplicación web con backend")
         SERVICIO = "servicio", _("Servicio (máquina a máquina)")
+        DISPOSITIVO = "dispositivo", _("Dispositivo sin navegador (device flow)")  # ejercicio 3
 
     aplicacion = models.OneToOneField(APPLICATION_MODEL, on_delete=models.CASCADE, related_name="cliente_gastos")
-    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo)
+    tipo = models.CharField(_("tipo"), max_length=12, choices=Tipo)
     scopes = ArrayField(models.CharField(max_length=40), verbose_name=_("scopes permitidos"))
     creado = models.DateTimeField(default=timezone.now)
diff --git a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
--- a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
+++ b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
@@ -13,4 +13,11 @@ from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAut
 Application = get_application_model()
 
+GRANT = {  # un flujo por tipo de cliente
+    TipoCliente.NATIVA: Application.GRANT_AUTHORIZATION_CODE,
+    TipoCliente.WEB: Application.GRANT_AUTHORIZATION_CODE,
+    TipoCliente.SERVICIO: Application.GRANT_CLIENT_CREDENTIALS,
+    TipoCliente.DISPOSITIVO: Application.GRANT_DEVICE_CODE,  # ejercicio 3
+}
+
 
 class ClienteCommandRepositoryORM(IClienteCommandRepository):
@@ -23,13 +30,9 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
             name=cliente.nombre,
             client_type=Application.CLIENT_CONFIDENTIAL if cliente.tipo.confidencial else Application.CLIENT_PUBLIC,
-            authorization_grant_type=(
-                Application.GRANT_AUTHORIZATION_CODE
-                if cliente.tipo.con_usuario
-                else Application.GRANT_CLIENT_CREDENTIALS
-            ),
+            authorization_grant_type=GRANT[cliente.tipo],
             redirect_uris=" ".join(cliente.redirect_uris),
             # El ID token, firmado con la clave privada del servidor (RS256): cualquiera lo verifica con la pública
             # (JWKS). HS256 usaría el client secret como clave: imposible en un public client.
-            algorithm=Application.RS256_ALGORITHM if cliente.tipo.con_usuario else Application.NO_ALGORITHM,
+            algorithm=Application.RS256_ALGORITHM if cliente.tipo.con_redirect else Application.NO_ALGORITHM,
             client_secret=secreto,
             hash_client_secret=True,  # en la base de datos, solo su hash (como una contraseña)
```

```python
# backend/oauth/migrations/0002_dispositivo.py
# Generated by Django 6.1.2 on 2026-10-22 22:59

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("oauth", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="clienteoauth",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("nativa", "Aplicación nativa (CLI, escritorio, móvil)"),
                    ("web", "Aplicación web con backend"),
                    ("servicio", "Servicio (máquina a máquina)"),
                    ("dispositivo", "Dispositivo sin navegador (device flow)"),
                ],
                max_length=12,
                verbose_name="tipo",
            ),
        ),
    ]
```

Leyendo `oauth2_provider/views/device.py` y `views/base.py` de la 3.4.1 se ven tres cosas que el RFC pide o recomienda y DOT no hace:

- **El cliente y los *scopes* se comprueban al canjear, no al pedir el código.** Un cliente de otro tipo (o con *scopes* que no tiene) recibe un `user_code`, y la persona vería y aprobaría en su móvil algo que luego no se concede. Peor: se podría usar el nombre de cualquier cliente registrado, también el de los que nunca usan este flujo (`gastos-cli`, el nombre que el usuario conoce). Con la comprobación solo sirven los clientes de tipo dispositivo y sus *scopes*. Pedir un código con el `client_id` de uno de ellos sigue siendo posible (es un *public client*): contra ese *phishing* están el aviso de la pantalla, la caducidad del código y los *scopes* mínimos de ese cliente.
- **No hay `slow_down`** (un `TODO` en el código): un dispositivo puede preguntar sin parar.
- **Un `device_code` autorizado da *tokens* en cada consulta**: nada lo marca como usado.

Y una de interfaz: el `user_code` se compara tal cual (`ABCDEFGH`), mientras que el CLI lo enseña como `ABCD-EFGH` para que se lea mejor. Las vistas de Gastos lo completan:

```python
# oauth/infrastructure/web/views/pedir_codigo_view.py — device authorization grant, RFC 8628 (ejercicio 3 del módulo 90)
#
# Para lo que no tiene navegador (o no uno cómodo): el CLI en un servidor por SSH, una tele. El dispositivo pide un
# device_code y un user_code (esta view); la persona abre /device/ en su móvil u ordenador, escribe el user_code y da
# permiso (introducir_codigo_view.py, confirmar_dispositivo_view.py); mientras, el dispositivo pregunta al token
# endpoint cada `interval` segundos hasta que hay respuesta (token_view.py).
#
# django-oauth-toolkit 3.4 lo trae; aquí se completa en tres cosas que el RFC pide o recomienda y él no hace:
#   - el cliente y los scopes, al PEDIR el código: DOT da un código a cualquier cliente con cualquier scope y no los
#     comprueba hasta canjearlo (la persona vería y aprobaría algo que no se concede, o el nombre de otra app);
#   - slow_down (§3.5) si el dispositivo pregunta más deprisa que `interval`, y expired_token al caducar;
#   - un device_code da UN par de tokens: después, como caducado (DOT lo canjearía otra vez en cada consulta).
from django.http import JsonResponse
from oauth2_provider.models import get_application_model
from oauth2_provider.views import device as dot

from oauth.infrastructure.server.scopes_por_cliente import ScopesPorCliente

Application = get_application_model()


class PedirCodigoView(dot.DeviceAuthorizationView):
    """POST /device-authorization/ (lo llama el dispositivo): device_code, user_code y adónde ir."""

    def post(self, request, *args, **kwargs):
        aplicacion = Application.objects.filter(client_id=request.POST.get("client_id", "")).first()
        if aplicacion is not None:
            if not aplicacion.allows_grant_type(Application.GRANT_DEVICE_CODE):
                return JsonResponse({"error": "unauthorized_client"}, status=400)  # RFC 6749 §5.2
            pedidos = set(request.POST.get("scope", "").split())
            if not pedidos or not pedidos <= set(ScopesPorCliente().get_available_scopes(application=aplicacion)):
                return JsonResponse({"error": "invalid_scope"}, status=400)
        return super().post(request, *args, **kwargs)

    def create_device_authorization_response(self, request):
        # oauthlib (desde la 4.0.1) añade "scope" a esta respuesta, y DOT 3.4 construye con ella su DeviceCodeResponse,
        # que solo tiene los campos del RFC 8628 (§3.2: device_code, user_code, verification_uri…, sin scope): con uno
        # de más, TypeError y un 500. Se quita aquí; el scope pedido ya se guarda aparte, en el DeviceGrant
        cabeceras, respuesta, estado = super().create_device_authorization_response(request)
        if estado == 200 and isinstance(respuesta, dict):
            respuesta.pop("scope", None)
        return cabeceras, respuesta, estado
```

Al canjear el código, oauthlib (desde la 4.0.1) le pide al validador en qué punto está el `device_code` y para quién es: `validate_device_code`. DOT 3.4 no lo trae, así que va en `ValidadorGastos`. Sin esa comprobación, otro dispositivo público que conociera un `device_code` ya aprobado se llevaría los *tokens* (el test `test_el_device_code_de_un_cliente_no_lo_canjea_otro` lo comprueba):

```python
# oauth/infrastructure/server/validador_gastos.py (dentro de ValidadorGastos; arriba:
# from oauth2_provider.models import get_device_grant_model
# from oauthlib.oauth2.rfc8628.grant_types.device_code import DeviceCodeGrant)
    def validate_device_code(self, client_id, code, request, *args, **kwargs):
        """Device flow (RFC 8628 §3.5): en qué punto está el device_code, y solo para el cliente al que se dio.

        oauthlib lo pide desde la 4.0.1 al canjear el código, y django-oauth-toolkit 3.4 aún no lo trae. Además de dar
        el estado, rellena el usuario y los scopes del token con los de la concesión que la persona aprobó.
        Retirar cuando una versión de django-oauth-toolkit lo implemente (y quitar con él el pop("scope") de
        PedirCodigoView): el test de que otro cliente no canjea el código debe seguir pasando sin él.
        """
        concesion = get_device_grant_model().objects.filter(device_code=code, client_id=client_id).first()
        if concesion is None:
            return None  # desconocido, o de OTRO cliente: invalid_grant
        if concesion.status == concesion.AUTHORIZATION_PENDING and concesion.is_expired():
            return DeviceCodeGrant.DEVICE_CODE_EXPIRED
        estado = {
            concesion.AUTHORIZED: DeviceCodeGrant.DEVICE_CODE_AUTHORIZED,
            concesion.AUTHORIZATION_PENDING: DeviceCodeGrant.DEVICE_CODE_PENDING,
            concesion.DENIED: DeviceCodeGrant.DEVICE_CODE_DENIED,
            concesion.EXPIRED: DeviceCodeGrant.DEVICE_CODE_EXPIRED,
        }.get(concesion.status)
        if estado == DeviceCodeGrant.DEVICE_CODE_AUTHORIZED:
            request.user = concesion.user
            request.scopes = concesion.scope.split()
        return estado
```

Y en `PedirCodigoView`, la respuesta de oauthlib trae `scope`, un campo que el RFC 8628 no define en esa respuesta y que la `DeviceCodeResponse` de DOT no acepta: `create_device_authorization_response` (arriba) lo quita.

```python
# oauth/infrastructure/web/views/token_view.py — el token endpoint, con la consulta del dispositivo del RFC 8628 (ejercicio 3 del módulo 90)
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from oauth2_provider import views as dot
from oauth2_provider.models import get_device_grant_model
from oauthlib.oauth2.rfc8628 import errors as rfc8628

DeviceGrant = get_device_grant_model()


def _error(error) -> JsonResponse:
    return JsonResponse({"error": error.error}, status=error.status_code)


class TokenView(dot.TokenView):
    """El token endpoint de DOT; cambia solo la consulta del dispositivo."""

    def device_flow_token_response(self, request, device_code, *args, **kwargs):
        with transaction.atomic():  # dos consultas a la vez con el mismo device_code: una espera a la otra
            dispositivo = DeviceGrant.objects.select_for_update().filter(device_code=device_code).first()
            if dispositivo is not None and dispositivo.status == DeviceGrant.AUTHORIZATION_PENDING:
                if not dispositivo.is_expired():  # (si ha caducado, lo marca: DOT responde expired_token)
                    if (timezone.now() - dispositivo.last_checked).total_seconds() < dispositivo.interval:
                        dispositivo.save(update_fields=["last_checked"])
                        return _error(rfc8628.SlowDownError())
                    dispositivo.save(update_fields=["last_checked"])  # auto_now: ahora
            respuesta = super().device_flow_token_response(request, device_code, *args, **kwargs)
            if respuesta.status_code == 200:
                dispositivo.status = DeviceGrant.EXPIRED  # canjeado: no vuelve a dar tokens
                dispositivo.save(update_fields=["status"])
            return respuesta
```

```python
# oauth/infrastructure/web/views/introducir_codigo_view.py — /device/: escribir el código del dispositivo (ejercicio 3 del módulo 90)
from oauth2_provider.views import device as dot
from rest_framework.throttling import ScopedRateThrottle


class IntroducirCodigoView(dot.DeviceUserCodeView):
    """/device/: la persona, ya con su sesión del authorization server, escribe el código que ve en el dispositivo."""

    template_name = "oauth/dispositivo_codigo.html"
    throttle_scope = "login"  # 40 bits de user_code, pero sin límite se podrían probar códigos sin parar

    def post(self, request, *args, **kwargs):
        if not ScopedRateThrottle().allow_request(request, self):
            return self.render_to_response(self.get_context_data(demasiados_intentos=True), status=429)
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if "data" in kwargs:  # "abcd-efgh" o "ABCD EFGH" es el mismo código que ABCDEFGH (como lo enseña el CLI)
            datos = kwargs["data"].copy()
            datos["user_code"] = datos.get("user_code", "").upper().replace("-", "").replace(" ", "")
            kwargs["data"] = datos
        return kwargs
```

```python
# oauth/infrastructure/web/views/confirmar_dispositivo_view.py — dar (o no) acceso al dispositivo (ejercicio 3 del módulo 90)
from oauth2_provider.views import device as dot


class ConfirmarDispositivoView(dot.DeviceConfirmView):
    template_name = "oauth/dispositivo_confirmar.html"
```

```python
# oauth/infrastructure/web/views/estado_dispositivo_view.py — "ya puedes volver al dispositivo" (ejercicio 3 del módulo 90)
from oauth2_provider.views import device as dot


class EstadoDispositivoView(dot.DeviceGrantStatusView):
    template_name = "oauth/dispositivo_estado.html"
```

```diff
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -36,5 +36,6 @@ EXIGIR_CASOS_DE_USO = True  # módulo 88: los E2E también fallan si algo escrib
 # Módulo 90: el authorization server, en el origen de la app (como en producción, donde Vercel reenvía /api/*),
 # y una clave de firma nueva en cada arranque
-OAUTH_ISSUER = OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"] = "http://localhost:4200/api/oauth"
+OAUTH_ISSUER = "http://localhost:4200/api/oauth"
+OAUTH2_PROVIDER.update(urls_del_emisor(OAUTH_ISSUER))
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
 
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -34,6 +34,8 @@ JWT_REFRESH_COOKIE["secure"] = True  # módulo 35
 
 # ── Authorization server (módulo 90): sin valores por defecto, que no se despliegue con los de desarrollo ──
-OAUTH_ISSUER = OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"] = env("OAUTH_ISSUER")  # https://gastos.tudominio.com/api/oauth
+OAUTH_ISSUER = env("OAUTH_ISSUER")  # https://gastos.tudominio.com/api/oauth
+OAUTH2_PROVIDER.update(urls_del_emisor(OAUTH_ISSUER))
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = env.str("OIDC_RSA_PRIVATE_KEY", multiline=True)
+# (OIDC_RSA_PRIVATE_KEYS_INACTIVE, el de base.py: vacío salvo mientras se rota la clave, ejercicio 2 y runbook)
 
 # ── Base de datos: pool en la web (ASGI) ──
diff --git a/backend/oauth/infrastructure/web/urls.py b/backend/oauth/infrastructure/web/urls.py
--- a/backend/oauth/infrastructure/web/urls.py
+++ b/backend/oauth/infrastructure/web/urls.py
@@ -4,5 +4,5 @@
 # app (https://gastos.tudominio.com/api/oauth), como las cookies de sesión de estas páginas.
 # Solo los endpoints que usamos (los de django-oauth-toolkit se montan uno a uno): ni el registro dinámico de
-# clientes, ni sus pantallas de gestión de aplicaciones, ni el device flow, ni el logout iniciado por el cliente.
+# clientes, ni sus pantallas de gestión de aplicaciones, ni el logout iniciado por el cliente.
 from django.urls import path, re_path
 from oauth2_provider import views as dot
@@ -10,6 +10,11 @@ from oauth2_provider import views as dot
 from oauth.infrastructure.web.views.autorizar_view import AutorizarView
 from oauth.infrastructure.web.views.cerrar_sesion_view import CerrarSesionView
+from oauth.infrastructure.web.views.confirmar_dispositivo_view import ConfirmarDispositivoView
 from oauth.infrastructure.web.views.descubrimiento_view import DescubrimientoView
+from oauth.infrastructure.web.views.estado_dispositivo_view import EstadoDispositivoView
 from oauth.infrastructure.web.views.iniciar_sesion_view import IniciarSesionView
+from oauth.infrastructure.web.views.introducir_codigo_view import IntroducirCodigoView
+from oauth.infrastructure.web.views.pedir_codigo_view import PedirCodigoView
+from oauth.infrastructure.web.views.token_view import TokenView
 
 app_name = "oauth2_provider"  # django-oauth-toolkit resuelve sus URLs (discovery) con este namespace
@@ -19,5 +24,5 @@ urlpatterns = [
     path("salir/", CerrarSesionView.as_view(), name="salir"),
     path("authorize/", AutorizarView.as_view(), name="authorize"),
-    path("token/", dot.TokenView.as_view(), name="token"),
+    path("token/", TokenView.as_view(), name="token"),
     path("revoke_token/", dot.RevokeTokenView.as_view(), name="revoke-token"),
     path("userinfo/", dot.UserInfoView.as_view(), name="user-info"),
@@ -28,3 +33,16 @@ urlpatterns = [
     ),
     path(".well-known/jwks.json", dot.JwksInfoView.as_view(), name="jwks-info"),
+    # Ejercicio 3: device authorization grant (RFC 8628). <str:client_id> y no <slug:>: el client_id admite «.»
+    path("device-authorization/", PedirCodigoView.as_view(), name="device-authorization"),
+    path("device/", IntroducirCodigoView.as_view(), name="device"),
+    path(
+        "device-confirm/<str:client_id>/<slug:user_code>",
+        ConfirmarDispositivoView.as_view(),
+        name="device-confirm",
+    ),
+    path(
+        "device-grant-status/<str:client_id>/<slug:user_code>",
+        EstadoDispositivoView.as_view(),
+        name="device-grant-status",
+    ),
 ]
diff --git a/backend/oauth/infrastructure/web/views/descubrimiento_view.py b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
--- a/backend/oauth/infrastructure/web/views/descubrimiento_view.py
+++ b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
@@ -11,5 +11,5 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
       invita a un cliente a aceptarlo.
     - El revocation_endpoint (RFC 7009, un metadato del RFC 8414 que OIDC Discovery admite): sin él, un cliente no
-      sabe dónde revocar sus tokens al cerrar sesión.
+      sabe dónde revocar sus tokens al cerrar sesión. (Ejercicio 3: y el device_authorization_endpoint, RFC 8628.)
     """
 
@@ -19,4 +19,6 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
         datos["id_token_signing_alg_values_supported"] = ["RS256"]
         datos["revocation_endpoint"] = self._get_endpoint_url(request, "revoke-token", required=True)
+        # Ejercicio 3: dónde pide su código un dispositivo (RFC 8628 §4)
+        datos["device_authorization_endpoint"] = self._get_endpoint_url(request, "device-authorization", required=True)
         respuesta.content = json.dumps(datos)
         return respuesta
```

Las plantillas, con el aviso contra el *phishing* en la pantalla del código:

```html
{# backend/oauth/infrastructure/web/templates/oauth/dispositivo_codigo.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Conectar un dispositivo" %}{% endblock %}
{% block contenido %}
  <h1>{% translate "Conectar un dispositivo" %}</h1>
  <p>{% translate "Escribe el código que te enseña el dispositivo (la terminal, la tele…)." %}</p>
  <p class="error">{% translate "Hazlo solo si has empezado tú el inicio de sesión en ese dispositivo. Nunca escribas un código que te haya dado otra persona: le darías acceso a tu cuenta." %}</p>
  <form method="post">
    {% csrf_token %}
    <label for="id_user_code">{% translate "Código" %}</label>
    <input type="text" name="user_code" id="id_user_code" value="{{ form.user_code.value|default:'' }}"
           autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required autofocus>
    {% if demasiados_intentos %}
      <p class="error" role="alert">{% translate "Demasiados intentos. Espera un minuto y vuelve a probar." %}</p>
    {% elif form.errors %}
      <p class="error" role="alert">{% translate "Ese código no existe, ha caducado o ya se ha usado." %}</p>
    {% endif %}
    <div class="acciones"><button type="submit" class="principal">{% translate "Continuar" %}</button></div>
  </form>
{% endblock %}
```

```html
{# backend/oauth/infrastructure/web/templates/oauth/dispositivo_confirmar.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Conectar un dispositivo" %}{% endblock %}
{% block contenido %}
  <h1>{% blocktranslate with nombre=application.name %}¿Conectar «{{ nombre }}» a tu cuenta?{% endblocktranslate %}</h1>
  <p class="suave">{% blocktranslate with email=user.email %}Has entrado como {{ email }}.{% endblocktranslate %}</p>
  <p>{% translate "Podrá, en tu nombre:" %}</p>
  <ul>{% for descripcion in scopes_descriptions %}<li>{{ descripcion }}</li>{% endfor %}</ul>
  <p class="suave">{% translate "En cada hogar, nunca más de lo que te permite tu rol. Puedes retirarle el acceso cuando quieras." %}</p>
  <form method="post">
    {% csrf_token %}
    <div class="acciones">
      <button type="submit" name="action" value="deny" class="secundario">{% translate "Cancelar" %}</button>
      <button type="submit" name="action" value="accept" class="principal">{% translate "Permitir" %}</button>
    </div>
  </form>
{% endblock %}
```

```html
{# backend/oauth/infrastructure/web/templates/oauth/dispositivo_estado.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Conectar un dispositivo" %}{% endblock %}
{% block contenido %}
  {% if object.status == "authorized" %}
    <h1>{% translate "Dispositivo conectado" %}</h1>
    <p>{% translate "Ya puedes volver al dispositivo: en unos segundos tendrá acceso." %}</p>
  {% else %}
    <h1>{% translate "No has dado acceso" %}</h1>
    <p>{% translate "El dispositivo no podrá usar tu cuenta." %}</p>
  {% endif %}
{% endblock %}
```

En el CLI, `login --dispositivo`. Como ahora hay dos clientes (y un *refresh token* solo vale para el cliente al que se emitió), la sesión guardada lleva también su `client_id`. Una sesión guardada antes (solo el *refresh token*) se lee como de `gastos-cli`:

```diff
diff --git a/cli/gastos_cli.py b/cli/gastos_cli.py
--- a/cli/gastos_cli.py
+++ b/cli/gastos_cli.py
@@ -15,4 +15,5 @@ Es una app NATIVA (RFC 8252): un public client, sin secreto (cualquiera puede le
 Uso:  uv run cli/gastos_cli.py login | hogares | movimientos 3 | gasto 3 --cuenta 5 --importe -12.50 --concepto Pan
       | quien | logout          (GASTOS_EMISOR=https://gastos.tudominio.com/api/oauth para producción)
+      login --dispositivo       sin navegador en esta máquina (por SSH): device authorization grant (ejercicio 3)
 """
 
@@ -26,4 +27,5 @@ import os
 import secrets
 import sys
+import time
 import webbrowser
 from contextlib import contextmanager
@@ -36,4 +38,6 @@ import jwt
 
 CLIENT_ID = "gastos-cli"  # público: identifica a la app, no la autentica
+CLIENT_ID_DISPOSITIVO = "gastos-cli-dispositivo"  # ejercicio 3: otro cliente (en el servidor, un flujo por cliente)
+DEVICE_CODE = "urn:ietf:params:oauth:grant-type:device_code"
 SCOPES = "openid email gastos:leer gastos:escribir"
 EMISOR = os.environ.get("GASTOS_EMISOR", "http://localhost:8000/api/oauth")
@@ -250,8 +254,60 @@ def login(http: httpx.Client, almacen, *, emisor: str = EMISOR, scopes: str = SC
         nonce=nonce, access_token=tokens["access_token"],
     )  # fmt: skip
-    almacen.guardar(emisor, tokens["refresh_token"])  # el access token NO se guarda: vive lo que dura el comando
+    guardar_sesion(almacen, emisor, CLIENT_ID, tokens["refresh_token"])  # el access token NO: vive lo que el comando
     return claims
 
 
+# Ejercicio 3: la sesión guarda también el client_id con el que se emitió el refresh token (solo vale para ese cliente)
+def guardar_sesion(almacen, emisor: str, client_id: str, refresh_token: str) -> None:
+    almacen.guardar(emisor, json.dumps({"client_id": client_id, "refresh_token": refresh_token}))
+
+
+def leer_sesion(almacen, emisor: str) -> tuple[str, str] | None:
+    guardado = almacen.leer(emisor)
+    if guardado is None:
+        return None
+    if not guardado.startswith("{"):  # la del login del cuerpo del módulo: solo el refresh token, de gastos-cli
+        return CLIENT_ID, guardado
+    sesion = json.loads(guardado)
+    return sesion["client_id"], sesion["refresh_token"]
+
+
+def login_dispositivo(
+    http: httpx.Client, almacen, *, emisor: str = EMISOR, scopes: str = "gastos:leer gastos:escribir",
+    dormir=time.sleep, avisar=print,
+) -> None:  # fmt: skip
+    """Ejercicio 3, device authorization grant (RFC 8628): sin navegador aquí. Se enseña un código, la persona lo
+    escribe en su móvil u ordenador, y mientras tanto se pregunta al servidor cada `interval` segundos."""
+    meta = descubrir(http, emisor)
+    r = http.post(meta["device_authorization_endpoint"], data={"client_id": CLIENT_ID_DISPOSITIVO, "scope": scopes})
+    if r.status_code != 200:
+        raise ErrorOAuth(f"El servidor no da un código: {r.text}")
+    d = r.json()
+    codigo = d["user_code"]
+    avisar(f"En tu móvil u ordenador, abre {d['verification_uri']} y escribe el código {codigo[:4]}-{codigo[4:]}")
+    intervalo, limite = d.get("interval", 5), time.monotonic() + d["expires_in"]
+    while time.monotonic() < limite:
+        dormir(intervalo)  # antes de la primera también: preguntar antes de tiempo es slow_down
+        r = http.post(
+            meta["token_endpoint"],
+            data={"grant_type": DEVICE_CODE, "device_code": d["device_code"], "client_id": CLIENT_ID_DISPOSITIVO},
+        )
+        if r.status_code == 200:
+            guardar_sesion(almacen, emisor, CLIENT_ID_DISPOSITIVO, r.json()["refresh_token"])
+            return
+        match r.json().get("error"):
+            case "authorization_pending":
+                continue
+            case "slow_down":
+                intervalo += 5  # RFC 8628 §3.5: cinco segundos más, desde ahora y para siempre
+            case "access_denied":
+                raise ErrorOAuth("Has cancelado el acceso desde el otro dispositivo.")
+            case "expired_token":
+                raise ErrorOAuth("El código ha caducado: vuelve a empezar.")
+            case otro:
+                raise ErrorOAuth(f"El servidor dice {otro}.")
+    raise ErrorOAuth("El código ha caducado: vuelve a empezar.")
+
+
 @contextmanager
 def _de_uno_en_uno():
@@ -287,10 +343,11 @@ def access_token(http: httpx.Client, almacen, *, emisor: str = EMISOR) -> str:
 
 def _canjear(http: httpx.Client, almacen, emisor: str) -> str:
-    refresh = almacen.leer(emisor)
-    if refresh is None:
+    sesion = leer_sesion(almacen, emisor)
+    if sesion is None:
         raise ErrorOAuth("No has entrado: gastos-cli login")
+    client_id, refresh = sesion
     meta = descubrir(http, emisor)
     r = http.post(
-        meta["token_endpoint"], data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": CLIENT_ID}
+        meta["token_endpoint"], data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id}
     )
     if r.status_code == 400 and r.json().get("error") == "invalid_grant":
@@ -299,5 +356,5 @@ def _canjear(http: httpx.Client, almacen, emisor: str) -> str:
     r.raise_for_status()
     tokens = r.json()
-    almacen.guardar(emisor, tokens["refresh_token"])
+    guardar_sesion(almacen, emisor, client_id, tokens["refresh_token"])
     return tokens["access_token"]
 
@@ -305,8 +362,9 @@ def _canjear(http: httpx.Client, almacen, emisor: str) -> str:
 def logout(http: httpx.Client, almacen, *, emisor: str = EMISOR) -> None:
     """Revoca el refresh token en el servidor (RFC 7009) y lo borra de aquí. Revocarlo revoca su familia."""
-    refresh = almacen.leer(emisor)
-    if refresh is not None:
+    sesion = leer_sesion(almacen, emisor)
+    if sesion is not None:
+        client_id, refresh = sesion
         meta = descubrir(http, emisor)
-        data = {"token": refresh, "token_type_hint": "refresh_token", "client_id": CLIENT_ID}
+        data = {"token": refresh, "token_type_hint": "refresh_token", "client_id": client_id}
         http.post(meta["revocation_endpoint"], data=data).raise_for_status()
     almacen.borrar(emisor)
@@ -328,5 +386,7 @@ def main(argv=None) -> int:
     p = argparse.ArgumentParser(prog="gastos-cli", description="Gastos desde la terminal (OAuth 2.1 + OIDC)")
     sub = p.add_subparsers(dest="orden", required=True)
-    sub.add_parser("login")
+    sub.add_parser("login").add_argument(
+        "--dispositivo", action="store_true", help="sin navegador aquí: con un código en otro dispositivo"
+    )
     sub.add_parser("logout")
     sub.add_parser("quien")
@@ -346,4 +406,7 @@ def main(argv=None) -> int:
         try:
             match args.orden:
+                case "login" if args.dispositivo:
+                    login_dispositivo(http, almacen)
+                    print("Dispositivo conectado.")
                 case "login":
                     claims = login(http, almacen)
@@ -356,4 +419,6 @@ def main(argv=None) -> int:
                     meta = descubrir(http, EMISOR)
                     r = http.get(meta["userinfo_endpoint"], headers={"Authorization": f"Bearer {token}"})
+                    if r.status_code in (401, 403):  # una sesión de dispositivo (ejercicio 3) no tiene el scope openid
+                        raise ErrorOAuth("Esta sesión no incluye tu identidad (scope openid).")
                     print(json.dumps(r.raise_for_status().json(), indent=2, ensure_ascii=False))
                 case "hogares":
```

Los tests del servidor (el reloj, con `time_machine`):

```python
# backend/oauth/tests/infrastructure/web/test_dispositivos.py
"""Device authorization grant, RFC 8628 (ejercicio 3 del módulo 90)."""

from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone
from oauth2_provider.models import DeviceGrant
from rest_framework.test import APIClient

from conftest import UsuarioFactory
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.tests.infrastructure.flujo import registrar

pytestmark = pytest.mark.django_db
DEVICE_CODE = "urn:ietf:params:oauth:grant-type:device_code"


@pytest.fixture
def tele():
    return registrar("gastos-tv", tipo=TipoCliente.DISPOSITIVO, scopes="gastos:leer", redirect_uris=())


def pedir_codigo(client_id="gastos-tv", scope="gastos:leer"):
    """Lo que hace el dispositivo: POST form-urlencoded (RFC 8628 §3.1)."""
    return Client().post(
        "/api/oauth/device-authorization/",
        f"client_id={client_id}&scope={scope.replace(' ', '+').replace(':', '%3A')}",
        content_type="application/x-www-form-urlencoded",
    )


def preguntar(device_code, client_id="gastos-tv"):
    datos = {"grant_type": DEVICE_CODE, "device_code": device_code, "client_id": client_id}
    return Client().post("/api/oauth/token/", datos)


def persona(usuario=None):
    navegador = Client()
    navegador.force_login(usuario or UsuarioFactory())
    return navegador


def escribir_y_decidir(navegador, user_code, accion="accept"):
    r = navegador.post("/api/oauth/device/", {"user_code": user_code})
    assert r.status_code == 302, r.content[:300]
    return navegador.post(r.headers["Location"], {"action": accion})


def test_el_flujo_entero(tele, time_machine):
    ana = UsuarioFactory()
    d = pedir_codigo().json()
    assert d["verification_uri"] == "http://localhost:8000/api/oauth/device/"
    assert d["verification_uri_complete"] == f"http://localhost:8000/api/oauth/device/?user_code={d['user_code']}"
    assert d["interval"] == 5 and len(d["user_code"]) == 8

    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    assert preguntar(d["device_code"]).json()["error"] == "authorization_pending"

    # La persona, en su móvil: escribe el código como lo ve en la terminal (ABCD-EFGH, en minúsculas…) y acepta
    pantalla = persona(ana).get("/api/oauth/device/")
    assert "Nunca escribas un código que te haya dado otra persona" in pantalla.content.decode()
    navegador = persona(ana)
    r = navegador.post("/api/oauth/device/", {"user_code": f"{d['user_code'][:4]}-{d['user_code'][4:]}".lower()})
    confirmar = navegador.get(r.headers["Location"])
    assert "¿Conectar «gastos-tv» a tu cuenta?" in confirmar.content.decode()
    assert navegador.post(r.headers["Location"], {"action": "accept"}).status_code == 302

    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    t = preguntar(d["device_code"]).json()
    assert t["access_token"].startswith("gst_at_") and t["scope"] == "gastos:leer" and "id_token" not in t
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {t['access_token']}")
    assert c.get("/api/v1/hogares/").status_code == 200  # en nombre de Ana

    # Un device_code da UN par de tokens (si alguien lo copia de la terminal después, no le sirve)
    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    assert preguntar(d["device_code"]).json()["error"] == "expired_token"


def test_preguntar_demasiado_deprisa_es_slow_down(tele, time_machine):
    d = pedir_codigo().json()
    assert preguntar(d["device_code"]).json()["error"] == "slow_down"  # antes del primer intervalo
    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    assert preguntar(d["device_code"]).json()["error"] == "authorization_pending"
    assert preguntar(d["device_code"]).json()["error"] == "slow_down"


def test_si_la_persona_cancela(tele, time_machine):
    d = pedir_codigo().json()
    escribir_y_decidir(persona(), d["user_code"], "deny")
    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    assert preguntar(d["device_code"]).json()["error"] == "access_denied"


def test_el_codigo_caduca(tele, time_machine):
    d = pedir_codigo().json()
    time_machine.move_to(timezone.now() + timedelta(seconds=d["expires_in"] + 1))
    assert preguntar(d["device_code"]).json()["error"] == "expired_token"
    r = persona().post("/api/oauth/device/", {"user_code": d["user_code"]})
    assert r.status_code == 200 and "ha caducado o ya se ha usado" in r.content.decode()


def test_un_codigo_solo_se_usa_una_vez_y_solo_lo_confirma_quien_lo_escribio(tele):
    d = pedir_codigo().json()
    ana = persona()
    r = ana.post("/api/oauth/device/", {"user_code": d["user_code"]})
    assert persona().get(r.headers["Location"]).status_code == 404  # otra persona no puede confirmarlo
    ana.post(r.headers["Location"], {"action": "accept"})
    r = persona().post("/api/oauth/device/", {"user_code": d["user_code"]})
    assert r.status_code == 200 and "ya se ha usado" in r.content.decode()


def test_un_codigo_inventado(tele):
    r = persona().post("/api/oauth/device/", {"user_code": "AAAAAAAA"})
    assert r.status_code == 200 and "Ese código no existe" in r.content.decode()


def test_probar_codigos_tiene_limite(tele):
    navegador = persona()
    for _ in range(5):
        navegador.post("/api/oauth/device/", {"user_code": "AAAAAAAA"})
    assert navegador.post("/api/oauth/device/", {"user_code": "BBBBBBBB"}).status_code == 429


@pytest.mark.parametrize("scope", ["gastos:escribir", "operaciones:leer", "openid", ""])
def test_solo_los_scopes_del_cliente(tele, scope):
    r = pedir_codigo(scope=scope)
    assert r.status_code == 400 and r.json()["error"] == "invalid_scope"
    assert not DeviceGrant.objects.exists()  # sin código: la persona no llega a ver lo que no se concedería


def test_un_cliente_de_otro_tipo_no_usa_el_device_flow(tele):
    registrar()  # gastos-cli: authorization code
    r = pedir_codigo(client_id="gastos-cli", scope="gastos:leer")
    assert r.status_code in (400, 401) and not DeviceGrant.objects.exists()


def test_discovery_anuncia_el_endpoint():
    meta = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert meta["device_authorization_endpoint"] == "http://localhost:8000/api/oauth/device-authorization/"


def test_un_client_id_con_punto_tambien_llega_a_confirmar(time_machine):
    """El client_id admite «.» (ClienteNuevo): las rutas de confirmar y de su estado, también (<str:>, no <slug:>)."""
    registrar("gastos.tv", tipo=TipoCliente.DISPOSITIVO, scopes="gastos:leer", redirect_uris=())
    d = pedir_codigo("gastos.tv").json()
    assert escribir_y_decidir(persona(), d["user_code"]).status_code == 302
    time_machine.move_to(timezone.now() + timedelta(seconds=5))
    assert preguntar(d["device_code"], "gastos.tv").json()["access_token"].startswith("gst_at_")
```

Y el CLI contra el servidor de verdad (la persona escribe el código desde otro hilo; el reloj del servidor avanza lo que el CLI duerme), más sus errores con un servidor simulado. Van al final de `test_cli.py`, que necesita dos *imports* más: `from datetime import UTC, datetime` y `from oauth.domain.enums.tipo_cliente import TipoCliente`:

```python
# backend/oauth/tests/infrastructure/test_cli.py (extracto)
# ── Ejercicio 3: login --dispositivo (device authorization grant) ──
def test_login_desde_un_dispositivo_sin_navegador(emisor, ana, almacen, time_machine):
    registrar(
        "gastos-cli-dispositivo", tipo=TipoCliente.DISPOSITIVO, scopes="gastos:leer gastos:escribir", redirect_uris=()
    )
    time_machine.move_to(datetime.now(UTC), tick=True)  # el reloj sigue corriendo; dormir() lo adelanta
    mensajes, personas = [], []

    def avisar(mensaje):  # la terminal enseña el código; la persona lo escribe en su móvil (otro hilo)
        mensajes.append(mensaje)
        codigo = mensaje.rsplit(" ", 1)[1]

        def en_el_movil():
            with httpx.Client(follow_redirects=True, timeout=10) as nav:
                login = nav.get(f"{emisor}/device/")
                datos = campos(login.text) | {"username": "ana@example.com", "password": "clave-segura-123"}
                pantalla = nav.post(str(login.url), data=datos)
                confirmar = nav.post(str(pantalla.url), data=campos(pantalla.text) | {"user_code": codigo})
                nav.post(str(confirmar.url), data=campos(confirmar.text) | {"action": "accept"})

        personas.append(threading.Thread(target=en_el_movil, daemon=True))
        personas[-1].start()

    def dormir(segundos):  # el reloj del servidor avanza lo que el CLI espera (sin esperar de verdad)
        personas[-1].join(timeout=10)  # (y la persona termina antes de la segunda pregunta)
        time_machine.shift(segundos)

    with httpx.Client(timeout=10) as http:
        cli.login_dispositivo(http, almacen, emisor=emisor, dormir=dormir, avisar=avisar)
        assert "/api/oauth/device/ y escribe el código " in mensajes[0]
        assert cli.leer_sesion(almacen, emisor)[0] == "gastos-cli-dispositivo"
        hogares = cli.llamar(http, almacen, "GET", "/hogares/", emisor=emisor).json()[
            "results"
        ]  # renueva con SU cliente
        assert [h["nombre"] for h in hogares] == ["Casa"]


@pytest.mark.parametrize(
    "errores, mensaje",
    [(["slow_down", "access_denied"], "Has cancelado"), (["authorization_pending", "expired_token"], "caducado")],
)
def test_login_desde_un_dispositivo_errores(errores, mensaje):
    """El servidor dice que espere más (slow_down: +5 s), que todavía no (authorization_pending) o que no."""
    pendientes, esperas = list(errores), []

    def servidor(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={"issuer": "https://g/api/oauth", "device_authorization_endpoint":
                                             "https://g/d", "token_endpoint": "https://g/t"})  # fmt: skip
        if request.url.path == "/d":
            return httpx.Response(200, json={"device_code": "x", "user_code": "ABCDEFGH", "verification_uri": "v",
                                             "interval": 5, "expires_in": 600})  # fmt: skip
        return httpx.Response(400, json={"error": pendientes.pop(0)})

    with httpx.Client(transport=httpx.MockTransport(servidor)) as http, pytest.raises(cli.ErrorOAuth, match=mensaje):
        cli.login_dispositivo(http, None, emisor="https://g/api/oauth", dormir=esperas.append, avisar=lambda m: None)
    assert esperas == ([5, 10] if errores[0] == "slow_down" else [5, 5])
```

Ejecución real contra el servidor de desarrollo (uvicorn) (la persona, desde otro equipo; ruta recortada):

```bash
uv run python manage.py crear_cliente_oauth "Gastos CLI (dispositivo)" --tipo dispositivo \
    --client-id gastos-cli-dispositivo --scopes "gastos:leer gastos:escribir"
uv run cli/gastos_cli.py login --dispositivo
uv run cli/gastos_cli.py hogares
uv run cli/gastos_cli.py quien
```

```text
client_id: gastos-cli-dispositivo
(sin llavero del sistema: el refresh token se guarda en …/gastos-cli/tokens.json, con permisos 600)
En tu móvil u ordenador, abre http://localhost:8000/api/oauth/device/ y escribe el código 4PIF-TH9N
Dispositivo conectado.
   1  Casa demo  (admin)
Error: Esta sesión no incluye tu identidad (scope openid).
```

### La contraprueba de los ejercicios

```text
FALLA (bien)  ej1: retirar el acceso revoca el refresh    1 failed, 1 passed, 1 warning in 0.72s
FALLA (bien)  ej1: solo las aplicaciones del usuario      1 failed, 1 warning in 0.70s
FALLA (bien)  ej1: también un access token sin refresh    1 failed, 1 warning in 0.64s
FALLA (bien)  ej1: la lista, con los access sin refresh   1 failed, 1 warning in 0.64s
FALLA (bien)  ej3: device flow solo para su tipo de cliente  1 failed, 1 warning in 0.53s
FALLA (bien)  ej3: scopes al pedir el código              4 failed, 1 warning in 0.60s
FALLA (bien)  ej3: slow_down                              1 failed, 1 warning in 0.55s
FALLA (bien)  ej3: un device_code, un par de tokens       1 failed, 1 warning in 0.59s
FALLA (bien)  ej3: límite de intentos del user_code       1 failed, 1 warning in 0.56s
FALLA (bien)  ej3: CLI, slow_down son 5 s más             1 failed, 1 passed, 1 warning in 0.16s
FALLA (bien)  ej2: el CLI vuelve a pedir el JWKS          1 failed, 1 warning in 0.24s

Todas las defensas tienen su test.
```

Con los tres ejercicios: 636 tests de *backend* (32 más), 38 de Vitest y 13 E2E, todo en verde; `lint-imports` con los mismos 24 contratos (las piezas nuevas entran en los de `oauth`).

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"What's the difference between OAuth 2.0 and OpenID Connect?" (¿Qué diferencia hay entre OAuth 2.0 y OpenID Connect?)</summary>

**In English:** OAuth 2.0 is a delegated authorization framework: it lets a client get an access token, with limited scopes, to call an API on behalf of a user, without ever seeing the user's password. It says nothing about who the user is. OpenID Connect is an identity layer on top of OAuth: when the client asks for the `openid` scope, it also gets an ID token, a signed JWT with the issuer, the subject, the audience (the client ID), the expiry and the nonce, plus a userinfo endpoint and discovery. So: OAuth answers "what can this app do", OIDC answers "who logged in". Social login is OIDC.

**En castellano:** el error clásico es usar un *access token* como prueba de identidad: uno emitido para otra aplicación también "funciona". La identidad es el ID token, validado con su `aud` y su `nonce`.
</details>

<details>
<summary>"Walk me through the authorization code flow with PKCE." (Explícame el flujo authorization code con PKCE.)</summary>

**In English:** The client generates a random `state`, a `nonce` and a code verifier, and sends the SHA-256 of the verifier as the code challenge. It redirects the browser to the authorization endpoint with the client ID, the exact redirect URI, the scopes, the state, the nonce and the challenge. The user authenticates and consents on the authorization server's own pages. The server redirects back with a short-lived, one-time authorization code, the same state and, per RFC 9207, its issuer. The client checks the state and the issuer, then calls the token endpoint directly with the code, the redirect URI and the code verifier. The server checks that the verifier hashes to the challenge, that the code belongs to that client and hasn't been used, and returns an access token, a refresh token and, with OIDC, an ID token, which the client validates before using anything. In my project, the code lives 60 seconds, the access token 10 minutes, and PKCE is mandatory for every client.

**En castellano:** la clave para entenderlo es la separación *front channel* / *back channel*: por el navegador solo viaja el *code*, que sin el *verifier* no vale nada; los *tokens* van por una petición directa.
</details>

<details>
<summary>"Why were the implicit and password grants removed in OAuth 2.1?" (¿Por qué OAuth 2.1 elimina implicit y password?)</summary>

**In English:** The implicit grant returned the access token in the redirect URL, so it leaked through browser history, Referer headers, logs and extensions, couldn't be bound to the client and didn't support refresh tokens. It was designed around 2010, when CORS wasn't widely supported, so a browser app couldn't call the token endpoint; today a SPA can use the code flow with PKCE. The password grant makes the client collect the user's password, which is exactly what OAuth was designed to avoid; it also trains users to type passwords anywhere and doesn't work with MFA, passkeys or federated login. RFC 9700 says not to use either, and OAuth 2.1 drops them. In my server, no client can be registered with those grants, and even if one were created by hand, the server rejects them.

**En castellano:** en Gastos lo deciden el dominio (no existen esos tipos de cliente) y los *gates* `COMPLIANT_BCP_RFC9700_*` de django-oauth-toolkit, con un test que falla si se desactiva el de *password*.
</details>

<details>
<summary>"What does PKCE protect against? Do you still need <code>state</code>?" (¿Contra qué protege PKCE? ¿Sigue haciendo falta <code>state</code>?)</summary>

**In English:** PKCE protects against authorization code interception and injection: a stolen code can't be redeemed without the code verifier, which never leaves the client. For public clients like mobile apps or CLIs, which can't keep a secret, it's the only thing tying the code to the client that started the flow. `state` protects the redirect endpoint against CSRF: it proves the response belongs to a request this client made. RFC 9700 lets a client rely on PKCE for CSRF protection if it knows the server enforces PKCE, and on the nonce in OIDC, but I still use all three: they're cheap and each one catches a case the others don't, and the client can reject a forged response before calling the token endpoint.

**En castellano:** PKCE con `S256`, nunca `plain` (el *challenge* sería el propio *verifier*). Gastos lo exige a todos los clientes, también a los confidenciales.
</details>

<details>
<summary>"How do you validate an ID token?" (¿Cómo validas un ID token?)</summary>

**In English:** First, the header: the algorithm must be in my allow-list, RS256 in my case, never `none` and never HS256 when I expect an asymmetric key, because of algorithm confusion attacks. Then I pick the key from the provider's JWKS by `kid`, refetching the JWKS once if the kid is unknown, and verify the signature. Then the claims: `iss` must equal the issuer from discovery, `aud` must contain my client ID (and `azp` if there are several audiences), `exp` must be in the future and `iat` reasonable, with a small clock skew, and the `nonce` must match the one I sent. If I requested `max_age`, I check `auth_time`. Only then I trust `sub`, and I key users by issuer plus subject, never by email.

**En castellano:** es `validar_id_token()` del CLI, con un test negativo de cada paso: `aud` de otra app, otro `iss`, caducado, sin `iat`, otro `nonce`, `alg=none`, HS256 firmado con la clave pública, `kid` desconocido y firma de otra clave.
</details>

<details>
<summary>"How can a client force the user to log in again?" (¿Cómo obliga un cliente a volver a autenticarse?)</summary>

**In English:** With `prompt=login`, or with `max_age`, the maximum age of the authentication it accepts: `max_age=0` means "right now". The authorization server must really re-authenticate, not just report an old `auth_time`, and the client still checks `auth_time` in the ID token, because a server could ignore the parameter. In my server the authorize endpoint logs the browser session out and sends the user to the login page with the same request minus `prompt` and `max_age`, so it doesn't loop. `prompt=none` is the opposite, no UI at all: it returns `login_required`, or `consent_required` because my server always asks for consent. Later I added `acr_values`, so a client can ask for a multi-factor session.

**En castellano:** es el *step-up* visto desde OAuth: el cliente lo pide (`prompt=login`, `max_age`, `acr_values` en el módulo 92), el servidor lo cumple y el ID token lo demuestra (`auth_time`, `acr`). Las dos partes importan: si el servidor no lo cumple, el cliente que mira `auth_time` lo rechaza; si el cliente no lo mira, depende de que el servidor sea honesto.
</details>

<details>
<summary>"Access token, refresh token, ID token: what's each one for?" (¿Para qué sirve cada token?)</summary>

**In English:** The access token is for the resource server: it says what the bearer can do, it's short-lived (ten minutes in my project) and it's sent on every API call. The refresh token is only for the authorization server, to get new access tokens without asking the user to log in again; it's long-lived, so it rotates on every use and reuse revokes the whole family. The ID token is for the client: it says who authenticated and how, and it must never be sent to an API as if it were an access token.

**En castellano:** en Gastos, *access* y *refresh* son opacos con prefijo (`gst_at_`, `gst_rt_`) y se guardan con *hash*; el ID token es un JWT RS256.
</details>

<details>
<summary>"Opaque or JWT access tokens? Introspection or local validation?" (¿Access tokens opacos o JWT?)</summary>

**In English:** A JWT access token (RFC 9068) can be validated locally by any resource server with the JWKS, with no call to the authorization server, which scales well across many services; the trade-off is that revocation only takes effect when it expires, so it must be short, or you add introspection or a denylist. An opaque token is just a random reference: the resource server has to look it up or call the introspection endpoint (RFC 7662), but revocation is immediate and nothing leaks if someone decodes it. In my project the authorization server and the API are the same Django app with the same database, so opaque tokens were simpler and safer. If we had many independent services, I'd issue JWT access tokens with an audience per API.

**En castellano:** el prefijo de los *tokens* opacos también es una decisión: GitHub *secret scanning* y gitleaks los detectan si se filtran, y la API sabe qué autenticación les toca sin intentar decodificarlos.
</details>

<details>
<summary>"How does refresh token rotation and reuse detection work?" (¿Cómo funciona la rotación del refresh token?)</summary>

**In English:** Every time the client uses a refresh token, the server returns a new one and invalidates the old one, and all of them belong to a family that started with the original login. If an already-used refresh token shows up again, the server can't tell whether it's the attacker or the legitimate client, but it knows the token was copied, so it revokes the whole family, including the current access token, and the user has to log in again. It turns a silent 30-day theft into a detected one. RFC 9700 requires either rotation or sender-constrained tokens like DPoP for public clients.

**En castellano:** con django-oauth-toolkit son `ROTATE_REFRESH_TOKEN` y `REFRESH_TOKEN_REUSE_PROTECTION`, y el *grace period* a 0 porque los *tokens* se guardan con *hash*.
</details>

<details>
<summary>"Where would you store tokens in a single-page app?" (¿Dónde guardarías los tokens en una SPA?)</summary>

**In English:** Never in localStorage, because any XSS can read it. The most secure option, per RFC 10017, is a Backend for Frontend: the backend is the confidential OAuth client, keeps the tokens server-side and gives the browser only an HttpOnly, Secure, SameSite session cookie. If the SPA has to hold tokens, keep the access token in memory and short-lived, and keep the refresh token in an HttpOnly cookie scoped to the refresh path. That's what my app does for its own first-party login: the refresh token is in an HttpOnly, SameSite=Strict cookie that only goes to the auth endpoints, and the access token lives in memory for ten minutes. It's a middle ground, not a full BFF: an XSS could still steal that access token and use it for those ten minutes, but never the refresh token.

**En castellano:** un XSS siempre puede usar la sesión mientras la página está abierta; lo que se evita es que se **lleve** *tokens* para usarlos después. Por eso CSP y *Trusted Types* siguen siendo necesarios.
</details>

<details>
<summary>"How does a CLI or a mobile app authenticate if it can't keep a secret?" (¿Cómo se autentica un CLI o una app móvil?)</summary>

**In English:** It's a public client, so it doesn't authenticate with a secret: anything in a binary or a script can be extracted. It uses the authorization code flow with PKCE, opens the system browser (not an embedded web view, so the app never sees the password), and receives the redirect on a loopback address with an ephemeral port, or a claimed HTTPS link or a private-use URI scheme on mobile, as RFC 8252 describes. The server must allow any port on 127.0.0.1 and compare the rest exactly. Its refresh tokens must rotate. For devices without a browser, there's the device authorization grant. In my CLI, the refresh token goes to the OS keychain, or to a file with 600 permissions on a headless server.

**En castellano:** `localhost` no: el RFC 8252 lo desaconseja porque puede resolver a otra cosa; `127.0.0.1` o `[::1]`.
</details>

<details>
<summary>"Scopes or roles? How did you combine them?" (¿Scopes o roles? ¿Cómo los combinaste?)</summary>

**In English:** They answer different questions. Roles say what the user can do; scopes say what the user lets an application do on their behalf. So the effective permission is the intersection. In my project each scope maps to a ceiling role in a household: read-only maps to viewer and write maps to member; nothing maps to admin, so an app can never manage members or delete a household. The authentication adapter puts a delegation object on the request, and the actor passed to the use cases is limited to the lower of the user's role and that ceiling. The view also checks the specific scope per action and returns 403 with `insufficient_scope` in the WWW-Authenticate header. Views that don't declare scopes don't accept OAuth tokens at all: account settings and the back office reject them with 401.

**En castellano:** la intersección está en el dominio (`Actor.limitado_a`), no solo en la vista: los *use cases* la heredan, también cuando el agente de la Parte 7 los llame desde otro *adapter*.
</details>

<details>
<summary>"How do you rotate a signing key without breaking clients?" (¿Cómo rotas una clave de firma sin romper nada?)</summary>

**In English:** Publish before you sign, and keep publishing after you stop. Clients cache the JWKS, so first I add the new public key to the JWKS without signing with it, and wait at least the cache lifetime. Then I start signing with the new key while the old one stays published, so tokens already issued still verify by their `kid`. After the longest token lifetime, I remove the old key. On the client side, an unknown `kid` triggers one JWKS refetch, not a loop. If the key was compromised, you skip the grace period. Opaque access tokens aren't affected.

**En castellano:** en Gastos son tres despliegues cambiando `OIDC_RSA_PRIVATE_KEY` y `OIDC_RSA_PRIVATE_KEYS_INACTIVE` (ejercicio 2 y `docs/runbook.md`).
</details>

<details>
<summary>"What is the device authorization grant, and what's its main risk?" (¿Qué es el device flow y cuál es su riesgo?)</summary>

**In English:** It's for devices without a usable browser, like a TV or a CLI over SSH. The device gets a device code and a short user code, shows a URL and the user code, and polls the token endpoint while the user signs in on their phone and approves. The main risk is phishing: an attacker starts the flow and tricks the victim into entering the attacker's user code, which authorizes the attacker's device. Mitigations are clear UI that names the app and warns never to enter a code someone else gave you, short expiry, rate limiting on code entry, minimal scopes, and `slow_down` for aggressive polling. In my implementation I also had to validate the client and scopes when the code is requested, and make each device code redeemable only once, because the library didn't.

**En castellano:** es el ejercicio 3; leer el código de la librería con lupa fue lo que destapó lo que el RFC pedía y ella no hacía.
</details>

<details>
<summary>"What's a mix-up attack? What does RFC 9207 add?" (¿Qué es un mix-up attack?)</summary>

**In English:** When a client works with several authorization servers, an attacker who controls one of them can make the client send an authorization code issued by the honest server to the attacker's token endpoint. RFC 9207 adds an `iss` parameter to the authorization response, so the client checks that the response comes from the server it sent the user to before redeeming the code. The client should also verify that the discovery document's issuer matches exactly. My server always sends `iss`, even on error responses, which the library didn't do by default.

**En castellano:** `authorization_response_iss_parameter_supported: true` en el *discovery*, y `comprobar_vuelta()` en el CLI.
</details>

<details>
<summary>"What are DPoP, PAR and RFC 9700?" (¿Qué son DPoP, PAR y el RFC 9700?)</summary>

**In English:** RFC 9700 is the OAuth 2.0 Security Best Current Practice, published in January 2025: the current reference for which flows to use and how to defend them. DPoP, RFC 9449, makes tokens sender-constrained: the client proves possession of a private key on each request, so a stolen token is useless without the key; it's an alternative to refresh token rotation for public clients and FAPI 2.0 requires sender-constrained tokens, with either DPoP or mTLS. PAR, RFC 9126, pushed authorization requests, sends the authorization parameters over the back channel and puts only a reference in the browser URL, so they can't be tampered with or leaked. My project doesn't need either yet, but the server follows RFC 9700.

**En castellano:** mTLS (RFC 8705) es la otra forma de ligar un *token* al cliente, habitual entre servicios.
</details>

<details>
<summary>"Would you build your own authorization server or buy one? SAML or OIDC?" (¿Montarlo o contratarlo? ¿SAML u OIDC?)</summary>

**In English:** It depends on who needs to log in and who will operate it. If you need enterprise SSO with SAML and SCIM, many applications, or compliance features, a provider like Okta, Entra ID or Auth0, or a self-hosted Keycloak, saves months, at the cost of per-user pricing or another critical service to run. For a single product with a team that knows the framework, a well-maintained library like django-oauth-toolkit is reasonable, as long as you follow the security BCP and test every defense. Between SAML and OIDC, OIDC is the modern choice and works for mobile and APIs; SAML is still common for corporate SSO, so B2B products usually end up supporting both.

**En castellano:** en Gastos, librería (y el curso la entiende pieza a pieza); en una empresa con cien aplicaciones internas, un *identity provider* central.
</details>
