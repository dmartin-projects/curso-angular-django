# 119 · Microservicios (II): identidad de servicio con OAuth 2.0 (*client credentials*, JWT y `private_key_jwt`) y REST entre servicios

> **Parte 9 · Microservicios.** Se lee después del 118. El §0 del 118 es el mapa de la Parte; este módulo desarrolla dos de sus filas: **cómo se identifica un servicio ante otro** y **la llamada REST síncrona de Django a estadísticas**.
>
> **Objetivo:** que cada llamada entre servicios de Gastos diga **quién llama**, con una identidad que caduca, que solo vale para un destino y que nadie puede copiar del servidor. Django se registra en su propio *authorization server* (el del 90) como el cliente de servicio `gastos-backend` y pide sus *tokens* con ***client credentials***, autenticándose con **`private_key_jwt`** (RFC 7523: una aserción firmada con su clave privada, de un solo uso) en vez de con un secreto. Recibe un **JWT de *access token*** (RFC 9068: `typ: at+jwt`, un `aud` por servicio pedido con `resource`, su `scope`, cinco minutos de vida y un `jti`), lo guarda y lo renueva antes de que caduque (al 80 %, con *jitter* y *single flight*). El maquetador y estadísticas lo **validan en local** con el JWKS del servidor, sin preguntarle en cada llamada. Con esa identidad, el JWT sustituye al secreto compartido del maquetador y nace una llamada nueva: el **informe del día 1 pide a estadísticas**, por **REST síncrono**, una sección con la tendencia de seis meses, con *timeout*, reintentos solo de lo transitorio, *circuit breaker* y **degradación** (si estadísticas no contesta, el PDF sale igual, con una nota). El contrato de esa llamada lo fija **Pact** (*consumer-driven contract testing*).
>
> **El código de referencia** está en los *commits* `119` (`20c84b1`) y `119 ejercicios` (`eec2713`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* de Django se generan sobre ese repo, que también tiene las Partes 7 y 8 y los ejercicios de los módulos anteriores. Hay líneas de contexto o de listas largas de las Partes 7 y 8 (las del asistente y del módulo 104 en los ajustes, en `.env.example` y en la plantilla de secretos; `(infrastructure.mcp)` en `pyproject.toml`; las cabeceras de `scopes.py` y `validador_gastos.py`); las de un ejercicio que no hayas hecho no estarán en tu archivo (por ejemplo, el test del *device flow* del ejercicio 3 del 90 en los tests del dominio de `oauth`). Lo que añades son las líneas con `+` y, en esas listas, solo lo de este módulo (`(infrastructure.estadisticas)`, `pact-python`).
>
> **Módulos que se aplican:** 27 y 74 (reintentos y el *circuit breaker* en Redis), 31 (tests), 66 (CI), 85 y 89 (el servicio de estadísticas, hexagonal, con su JWKS de Django), 86 (Caddy, secretos en SSM), 86b (la Lambda y su petición firmada, en el ejercicio 3), 88c (`DatosDelInforme` y el *port* `IMaquetador`), 90 (el *authorization server* con django-oauth-toolkit, *client credentials*, ID tokens, JWKS y su rotación) y 118 (el maquetador, su contrato Protobuf, el *client interceptor* y el *server interceptor*).
>
> **Documentación oficial:** [RFC 6749 §4.4: *Client Credentials Grant*](https://www.rfc-editor.org/rfc/rfc6749#section-4.4) · [RFC 7523: JWT para autenticar clientes](https://www.rfc-editor.org/rfc/rfc7523) y el [RFC 10070](https://www.rfc-editor.org/rfc/rfc10070), que lo actualiza · [RFC 9068: JWT Profile for OAuth 2.0 Access Tokens](https://www.rfc-editor.org/rfc/rfc9068) · [RFC 8707: *Resource Indicators*](https://www.rfc-editor.org/rfc/rfc8707) · [RFC 7662: *Token Introspection*](https://www.rfc-editor.org/rfc/rfc7662) · [RFC 7517: JWK](https://www.rfc-editor.org/rfc/rfc7517) y [RFC 7638: *thumbprint*](https://www.rfc-editor.org/rfc/rfc7638) · [RFC 6750: *Bearer tokens*](https://www.rfc-editor.org/rfc/rfc6750) · [RFC 8725: JWT *Best Current Practices*](https://www.rfc-editor.org/rfc/rfc8725) · [django-oauth-toolkit](https://django-oauth-toolkit.readthedocs.io/) y su [*changelog*](https://github.com/jazzband/django-oauth-toolkit/blob/master/CHANGELOG.md) · [PyJWT](https://pyjwt.readthedocs.io/) · [HTTPX: *authentication*](https://www.python-httpx.org/advanced/authentication/) · [AWS Architecture Blog: *Exponential Backoff And Jitter*](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/) · [Azure Architecture Center: *Circuit Breaker*](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker) · [Pact](https://docs.pact.io/) y [pact-python](https://pact-foundation.github.io/pact-python/) · [Martin Fowler: *Consumer-Driven Contracts*](https://martinfowler.com/articles/consumerDrivenContracts.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos quince minutos: es la respuesta completa a "*How do your services authenticate to each other?*", la pregunta que el mapa del 118 dejó esbozada, y a todo lo que necesita una llamada REST entre dos servicios propios.

### El problema, con un ejemplo que ya conoces

En el 118 el maquetador pide, en cada llamada, `authorization: Bearer <MAQUETADOR_SECRETO>`. Es una primera capa correcta para desarrollo, con sus límites dichos: el secreto es **estático** (no caduca), **igual para todos** los que llaman (el maquetador no sabe quién es quién), **sin audiencia** (si otro servicio usara el mismo valor, valdría en los dos), rotarlo pide cambiarlo **a la vez en los dos lados** y quien guarda el secreto para comprobarlo también podría usarlo para llamar.

Ahora llega una necesidad nueva. El informe del día 1 quiere una sección con **la tendencia de los últimos seis meses** y **el día de la semana en que más se gasta**. Esas cifras ya existen: son de estadísticas (85), que las calcula con su *projection*. Django tiene que pedírselas, y aquí no hay ninguna persona delante: es un *worker* de Celery a las 7:00. No hay un JWT de la SPA (*single-page application*) que reenviar. ¿Otro secreto compartido, ahora entre Django y estadísticas? Tendría los mismos cinco problemas, multiplicados por cada pareja de servicios.

Lo que hace falta es una **identidad de servicio**: que Django pueda demostrar "soy `gastos-backend`" ante cualquier servicio, con algo que **caduque solo**, que **valga para un destino concreto** y que diga **qué puede hacer**; y que quien lo recibe pueda comprobarlo **sin guardar ningún secreto de Django**. Es exactamente lo que da OAuth 2.0 entre máquinas. Cada pieza de este módulo responde a una pregunta:

- **¿Cómo consigue Django su identidad?** Con ***client credentials*** ante el *authorization server* (AS) del 90 (§2.2).
- **¿Cómo demuestra Django ante el AS que es él?** Con **`private_key_jwt`**: firma una aserción con su clave privada; el AS solo guarda la pública (§2.8).
- **¿Qué recibe y qué dice?** Un **JWT de *access token*** (RFC 9068) con `aud`, `scope` y cinco minutos de vida (§2.7).
- **¿Cómo lo comprueba el destino?** **En local**, con el JWKS del AS: firma, `typ`, `iss`, `aud`, `exp` y `scope` (§4, §6).
- **¿Cada cuánto se pide?** Una vez cada pocos minutos por proceso: caché, renovación anticipada y *single flight* (§3).
- **¿Qué pasa si el otro no contesta?** *Timeout*, reintentos solo de lo transitorio, *circuit breaker* y un PDF que sale igual, con una nota (§7).
- **¿Cómo sabemos que los dos lados siguen hablando el mismo idioma?** `buf breaking` para el contrato Protobuf y **Pact** para el REST (§8, §9).

### La idea en una imagen: *client credentials* con `private_key_jwt`

![Secuencia: Django firma una aserción con su clave privada y la manda al token endpoint con grant_type=client_credentials, resource y scope; el authorization server la comprueba con la clave pública registrada, valida el resource y devuelve un JWT at+jwt de 300 s; Django lo guarda y renueva a los 210-240 s; lo manda al maquetador en la metadata; el maquetador descarga el JWKS la primera vez y valida en local firma, typ, iss, aud, exp y scope](img/119-flujo.svg)

- **Dos JWT distintos, con dos firmas distintas.** La **aserción** (pasos 1-3) la firma **Django** con **su** clave y solo sirve para pedir un *token*: vive 60 s y no se puede usar dos veces. El ***access token*** (paso 4) lo firma **el AS** con **la suya** y es lo que se manda al maquetador: vive 300 s.
- **El AS no guarda ningún secreto de Django**: solo su clave pública. Quien lea su base de datos no puede hacerse pasar por Django.
- **`resource` decide el `aud`**: Django pide un *token* para el maquetador y recibe un *token* que **solo** vale en el maquetador.
- **El maquetador no pregunta al AS en cada llamada**: descarga las claves públicas (el JWKS) una vez, las guarda cinco minutos y comprueba cada *token* en local.
- **Django no pide un *token* por llamada**: lo guarda y pide otro un poco antes de que caduque.

Una analogía: el AS es **la recepción de un edificio de oficinas**. Django enseña su **DNI** (la aserción firmada; nadie más tiene esa firma) y recibe una **tarjeta de visita** válida cinco minutos, **solo para la planta 3** (`aud`) y **solo para la sala de reuniones** (`scope`). El vigilante de la planta 3 mira el **holograma** de la tarjeta (la firma, con la clave pública de la recepción) y la hora de caducidad; no llama a recepción por cada visitante. Y una tarjeta de la planta 3 no abre la planta 5.

### *Client credentials*: un servicio en su propio nombre

***Client credentials*** (RFC 6749 §4.4) es el *grant* de OAuth 2.0 **sin usuario**: el cliente pide un *token* para sí mismo. Ya lo usaste en el 90 con el monitor de colas (con un `client_secret` y un *token* opaco para la API de Django). La petición de `gastos-backend` lleva cinco parámetros:

| Parámetro | Valor | Para qué |
|---|---|---|
| `grant_type` | `client_credentials` | El *grant*: un servicio, sin persona |
| `scope` | `maquetador:maquetar` | Qué quiere poder hacer (y el AS solo concede los que el cliente tiene registrados) |
| `resource` | `https://maquetador.gastos.internal` | **Para qué servicio** es el *token* (RFC 8707, *resource indicators*): acaba en el `aud` |
| `client_assertion_type` | `urn:ietf:params:oauth:client-assertion-type:jwt-bearer` | "Me autentico con un JWT" (RFC 7523) |
| `client_assertion` | La aserción firmada | La prueba de que es `gastos-backend` |

La respuesta es la de siempre: `{"access_token": "eyJ…", "token_type": "Bearer", "expires_in": 300, "scope": "maquetador:maquetar"}`.

**Una audiencia es un nombre, no una dirección.** RFC 8707 pide una URI (*Uniform Resource Identifier*) absoluta; podría ser un URN (*Uniform Resource Name*) como `urn:gastos:maquetador`, pero django-oauth-toolkit (DOT) 3.4.1 solo admite un `resource` con esquema **y host** (lo rechaza con `invalid_target`). Por eso las audiencias de Gastos tienen forma de URL: `https://maquetador.gastos.internal` y `https://estadisticas.gastos.internal`. Nadie las abre: Django llama al maquetador en `maquetador:50051` y a estadísticas en `http://estadisticas-api:8000`. La audiencia solo es la etiqueta que el destino reconoce como suya.

### Cómo se autentica el cliente: `client_secret` frente a `private_key_jwt`

Para pedir el *token*, el cliente tiene que demostrar ante el AS quién es. Con `client_secret_basic` (lo del monitor en el 90) manda su secreto en cada petición. Con **`private_key_jwt`** (RFC 7523 §2.2) manda una **aserción**: un JWT firmado con **su clave privada**, que el AS comprueba con la **pública** que tiene registrada.

| | `client_secret_basic` | **`private_key_jwt`** |
|---|---|---|
| Qué guarda el AS | El *hash* del secreto (y el secreto existe en dos sitios: el cliente y quien lo generó) | **Solo la clave pública** (un JWKS en `ClienteOAuth.jwks`) |
| Qué viaja en cada petición de *token* | El secreto, tal cual (en Base64) | Una aserción que caduca en 60 s, con un `jti` que no se puede repetir y un `aud` que solo vale para este AS |
| Si alguien ve pasar lo que viaja | Tiene el secreto hasta que se rote | Tiene una aserción que ya se usó (el `jti` está gastado) y que caduca en segundos |
| Si alguien lee la base de datos del AS | No tiene el secreto (solo su *hash*) | No tiene nada que firme |
| Rotación | Coordinada: cliente y AS a la vez, o un corte | Sin cortes: se publica la clave nueva, el cliente firma con ella y se retira la vieja (ejercicio 2) |

La aserción de `gastos-backend` (RFC 7523 §3, con lo que añade el **RFC 10070**, de 2026, que lo actualiza):

- **`iss` = `sub` = `client_id`**: "yo, `gastos-backend`, hablo de mí".
- **`aud` = el *issuer* del AS, como único valor** (`http://localhost:8000/api/oauth`). El RFC 7523 dejaba usar la URL del *token endpoint*; el RFC 10070 lo prohíbe y obliga al AS a rechazar todo lo que no sea su *issuer*. El motivo es un ataque (***audience injection***): un cliente que trata con dos AS lee de los metadatos de cada uno qué poner en `aud`; un AS malicioso anuncia como suyo el *token endpoint* del bueno, recibe una aserción con ese `aud` y la presenta en el bueno, donde vale. El *issuer* lo conoce el cliente de antemano y no depende de lo que anuncie nadie.
- **`exp` ≤ 60 s** (y `iat`): una aserción es para el momento, no para guardarla.
- **`jti` de un solo uso**: el AS lo guarda en la caché (Redis) hasta que la aserción caduca, con `cache.add`, que es **atómico**: de dos peticiones a la vez con la misma aserción, solo entra una. Después de `exp` ya no hace falta recordarlo: la aserción no vale por caducada.
- **Cabecera `typ: client-authentication+jwt`** (la recomienda el RFC 10070, que pide no rechazar por eso las aserciones sin `typ`) y **`kid`**, la huella (RFC 7638) de la clave con la que firma, para que el AS elija la pública correcta cuando el cliente tiene varias (rotación).
- **El algoritmo, de una lista blanca** (`RS256`, `ES256`): nunca el que diga la cabecera. Con `alg: none` no habría firma; con `HS256` y la clave **pública** como "secreto" HMAC (*hash-based message authentication code*), cualquiera podría firmar (es un ataque clásico contra validadores que se fían de la cabecera).

Si algo falla, el AS responde solo `401 {"error": "invalid_client"}`, sin decir qué. El motivo va a su *log* (`Aserción de cliente rechazada (sin client_id): jti repetido`): a quien está probando no se le dan pistas.

### El JWT de acceso (RFC 9068)

RFC 9068 define **cómo es un *access token* cuando es un JWT**, para que cualquier *resource server* sepa leerlo. El que emite el AS para `gastos-backend`:

| Dónde | Campo | Valor en Gastos | Para qué |
|---|---|---|---|
| Cabecera | `typ` | `at+jwt` | Dice "soy un *access token*". Es lo que lo distingue de un ID token firmado con la misma clave |
| Cabecera | `alg`, `kid` | `RS256`, la huella de la clave de OIDC | Con qué y con cuál de las claves del JWKS se firmó |
| *Claims* | `iss` | `http://localhost:8000/api/oauth` (el *issuer* público) | Quién lo emitió; el destino lo compara **exacto** |
| | `sub`, `client_id` | `gastos-backend` | Quién llama. Sin usuario, el sujeto es el propio cliente |
| | `aud` | `https://maquetador.gastos.internal` (**una**) | Para qué servicio vale. **Un *token* por audiencia** |
| | `scope` | `maquetador:maquetar` | Qué puede hacer allí |
| | `iat`, `exp` | `exp − iat` = 300 | Cinco minutos de vida |
| | `jti` | Un identificador aleatorio | Para cruzar los *logs* del AS y del destino |

Tres decisiones que conviene saber explicar:

- **Un `aud` por *token*, no varios.** El JWT de la SPA (85) lleva dos audiencias (`gastos-api` y `gastos-estadisticas`), así que vale en las dos APIs. Para servicios no se hace: si estadísticas se viera comprometido, el *token* que recibe no le serviría para llamar al maquetador en nombre de Django. Si Django necesita los dos, pide dos *tokens*.
- **Cinco minutos.** El destino comprueba el JWT en local y **no se entera de una revocación**: un JWT robado vale hasta su `exp`. Con 300 s, poco. Los opacos del monitor siguen con sus 10 minutos: la API de Django los busca en su base de datos en cada petición, así que sí se pueden revocar al momento.
- **JWT para los servicios, opaco para la API de Django.** El formato depende de **quién lo va a leer**: el maquetador y estadísticas no tienen la base de datos del AS, así que necesitan algo que se compruebe solo; la API de Django sí la tiene. Es lo que hacen Auth0 o Keycloak (el formato se configura por API). En Gastos, el AS emite un JWT **solo** a un cliente de servicio que pide un `resource` suyo; todo lo demás sigue igual que en el 90.

El JWT se firma con la clave de los ID tokens (`OIDC_RSA_PRIVATE_KEY`), así que sale en el mismo JWKS y aprovecha su rotación del 90. Lo que impide confundirlos es `typ`, y por eso el destino **tiene que** comprobarlo.

### Por qué un ID token no vale como *access token*

Un **ID token** (OIDC, 90) es para **el cliente** que inició sesión: le dice quién es la persona (`sub`, `email`, `auth_time`…). Su `aud` es el `client_id` de ese cliente, y no lleva `scope`. Un ***access token*** es para **la API** que lo recibe: dice qué puede hacer quien lo presenta. Los dos son JWT, y en Gastos los firma la misma clave. Si el destino solo comprobara firma, `iss`, `aud` y `exp`, un ID token cuyo `aud` coincidiera con el suyo (pasa en cuanto un servicio usa como identificador el `client_id` de algún cliente, algo frecuente) pasaría por un *access token*. Es la ***token confusion***, y RFC 9068 §4 la corta exigiendo `typ: at+jwt`.

### Pruébalo: un `at+jwt` y tres que no valen

Un JWT de servicio firmado y validado con PyJWT como lo hace el maquetador, y tres intentos de colarse: sin firma (`alg=none`), un ID token firmado con la misma clave y un *token* de otra audiencia.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/119-jwt/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto: `uv run --with` instala PyJWT solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --no-project --with 'pyjwt[crypto]==2.15.1' python pruebalo.py
```

```python
# Pruébalo del módulo 119: un JWT de servicio (RFC 9068) firmado y comprobado con PyJWT, y tres que no valen.
# uv run --no-project --with 'pyjwt[crypto]==2.15.1' python pruebalo.py
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # la del authorization server
EMISOR, MAQUETADOR = "https://gastos.example.com/api/oauth", "https://maquetador.gastos.internal"


def firmar(typ="at+jwt", aud=MAQUETADOR, alg="RS256"):
    ahora = int(time.time())
    claims = {"iss": EMISOR, "sub": "gastos-backend", "client_id": "gastos-backend", "aud": aud,
              "scope": "maquetador:maquetar", "iat": ahora, "exp": ahora + 300, "jti": "a1"}
    return jwt.encode(claims, None if alg == "none" else clave, algorithm=alg, headers={"typ": typ})


def validar(token):  # lo que hace el maquetador (RFC 9068 §4)
    if jwt.get_unverified_header(token).get("typ") != "at+jwt":
        raise ValueError("typ: no es un access token")
    return jwt.decode(token, clave.public_key(), algorithms=["RS256"],  # SIEMPRE la lista: nunca la del token
                      audience=MAQUETADOR, issuer=EMISOR, options={"require": ["exp", "aud", "iss", "jti"]})


casos = {
    "el bueno": firmar(),
    "alg=none": firmar(alg="none"),
    "un ID token": firmar(typ="JWT", aud="gastos-cli"),  # misma clave, otro uso
    "otra audiencia": firmar(aud="https://estadisticas.gastos.internal"),
}
for nombre, token in casos.items():
    try:
        c = validar(token)
        print(f"{nombre:15} OK: {c['client_id']} → {c['aud']} ({c['scope']}, {c['exp'] - c['iat']} s)")
    except (jwt.PyJWTError, ValueError) as e:
        print(f"{nombre:15} RECHAZADO: {type(e).__name__}: {e}")
```

```text
el bueno        OK: gastos-backend → https://maquetador.gastos.internal (maquetador:maquetar, 300 s)
alg=none        RECHAZADO: InvalidAlgorithmError: The specified alg value is not allowed
un ID token     RECHAZADO: ValueError: typ: no es un access token
otra audiencia  RECHAZADO: InvalidAudienceError: Audience doesn't match
```

Ahora el cambio pequeño: copia el archivo como `pruebalo_sin_typ.py`, **quita la comprobación de `typ`** y dale al ID token **el `aud` del maquetador** (las dos líneas del *diff*):

```diff
--- pruebalo.py
+++ pruebalo_sin_typ.py
@@ -17,7 +17,7 @@
 
 
 def validar(token):  # lo que hace el maquetador (RFC 9068 §4)
-    if jwt.get_unverified_header(token).get("typ") != "at+jwt":
+    if False:  # sin comprobar typ
         raise ValueError("typ: no es un access token")
     return jwt.decode(token, clave.public_key(), algorithms=["RS256"],  # SIEMPRE la lista: nunca la del token
                       audience=MAQUETADOR, issuer=EMISOR, options={"require": ["exp", "aud", "iss", "jti"]})
@@ -26,7 +26,7 @@
 casos = {
     "el bueno": firmar(),
     "alg=none": firmar(alg="none"),
-    "un ID token": firmar(typ="JWT", aud="gastos-cli"),  # misma clave, otro uso
+    "un ID token": firmar(typ="JWT", aud=MAQUETADOR),  # misma clave, otro uso
     "otra audiencia": firmar(aud="https://estadisticas.gastos.internal"),
 }
 for nombre, token in casos.items():
```

```text
el bueno        OK: gastos-backend → https://maquetador.gastos.internal (maquetador:maquetar, 300 s)
alg=none        RECHAZADO: InvalidAlgorithmError: The specified alg value is not allowed
un ID token     OK: gastos-backend → https://maquetador.gastos.internal (maquetador:maquetar, 300 s)
otra audiencia  RECHAZADO: InvalidAudienceError: Audience doesn't match
```

Lo que tienes que ver:

- **`algorithms=["RS256"]` corta `alg=none`** sin que tengas que escribir nada para ese caso: la lista la pones tú, no la cabecera del *token*.
- **Sin `typ`, el ID token pasa**: firma buena, `iss` bueno, `aud` bueno, sin caducar. Nada de eso dice **para qué** se emitió. Es la línea que lo distingue.
- **Otra audiencia no pasa**: el *token* de estadísticas no vale en el maquetador, aunque esté bien firmado y sea de `gastos-backend`.
- **El "ID token" del laboratorio es el mismo JWT con otro `typ`**, para que solo cambie una cosa. Uno de verdad tampoco llevaría `client_id` ni `scope`, y el validador de Gastos exige `client_id` (§4.3): es una segunda red, pero la comprobación que nombra el problema es `typ`.

### Lo que comprueba quien recibe el *token*

![Las comprobaciones en orden: Authorization Bearer presente, typ at+jwt, alg en la lista blanca, la clave del kid del JWKS, la firma, iss exacto, aud propio, exp y claims obligatorios, y el scope del endpoint; con 401 invalid_token o UNAUTHENTICATED si fallan, 503 o UNAVAILABLE si no hay JWKS, y 403 insufficient_scope o PERMISSION_DENIED si falta el scope](img/119-comprobaciones.svg)

- **El orden importa poco para la seguridad, pero sí para el coste**: lo barato primero (cabecera), lo que puede pedir red (el JWKS) después.
- **Tres respuestas distintas, y no se mezclan.** "No vale" es **401** (`WWW-Authenticate: Bearer error="invalid_token"`, RFC 6750 §3.1) o `UNAUTHENTICATED`: el cliente sabe que debe pedir otro *token*. "Vale, pero no puede hacer esto" es **403** (`insufficient_scope`) o `PERMISSION_DENIED`: otro *token* del mismo cliente tendría el mismo *scope*. "No puedo comprobarlo" (el JWKS no se descarga y no hay claves conocidas) es **503** o `UNAVAILABLE`: no es culpa de quien llama.
- **El motivo exacto va al *log*** (`InvalidAudienceError`, `typ 'JWT'…`), nunca a la respuesta.
- **Un `kid` desconocido provoca una recarga del JWKS** (el AS acaba de rotar su clave), pero como mucho una cada 30 s: quien mande *tokens* con `kid` inventados no convierte cada llamada en otra al AS. Y si el AS no contesta, se sigue con las últimas claves conocidas (***stale-if-error***).

### Validar en local (JWKS) o preguntar (introspección)

Hay dos maneras de que un *resource server* sepa si un *token* vale:

| | **JWT + JWKS (en local)** | ***Token introspection*** (RFC 7662) |
|---|---|---|
| Cómo | Comprueba la firma con la clave pública y lee los *claims* | Pregunta al AS en cada petición: `POST /introspect/ token=…` → `{"active": true, "scope": …}` |
| Coste por petición | Ninguna llamada (el JWKS va en caché) | Una llamada al AS |
| Revocación | Se entera al caducar el *token* (300 s) | Al momento |
| Si el AS se cae | Sigue funcionando con las claves en caché | No se puede comprobar nada (o se acepta sin comprobar, que es peor) |
| Formato del *token* | Tiene que ser un JWT | Cualquiera (también opaco) |
| En Gastos | El maquetador y estadísticas, para todo | El ejercicio 1: un `DELETE` irreversible en estadísticas |

**Cuándo cada una:** en local para casi todo (es lo que permite que el AS no sea un cuello de botella ni un punto único de fallo); introspección **además** para las operaciones donde cinco minutos de un *token* revocado son inaceptables: mover dinero, borrar datos, cambiar permisos. Y si el AS no contesta en esa operación, **no se hace** (*fail closed*). DOT trae el *endpoint* de introspección, pero deja preguntar a **cualquier** cliente confidencial autenticado, cuando RFC 7662 §4 pide limitar quién puede (la respuesta dice de quién es el *token* y para qué vale): el ejercicio 1 lo limita a los clientes con el *scope* `introspection`.

### El cliente: caché, renovación y *single flight*

Pedir un *token* por llamada sería correcto y absurdo: una petición más al AS por cada PDF, y el AS convertido en el servicio más cargado de Gastos. `TokensDeServicioOAuth` lo guarda y lo renueva:

- **Caché en memoria, por proceso**, con la clave `(audiencia, scopes)`. No en Redis: un *token* en una caché compartida es un secreto más que proteger, y pedir uno por proceso cada pocos minutos no cuesta nada.
- **Renovación al 80 % de la vida, menos un poco al azar.** Con 300 s, entre los 210 y los 240 (`0,8 · 300 − U(0, 30)`). Al 80 %, porque esperar al último segundo es arriesgarse a mandar un *token* que caduca por el camino. Con ***jitter***, porque los procesos que arrancaron a la vez (un despliegue) renovarían todos en el mismo segundo.
- ***Single flight***: si diez hilos se encuentran a la vez sin *token*, **uno** lo pide y los otros nueve esperan a ese (un cerrojo por clave). Sin él, diez peticiones al AS y diez *tokens* para lo mismo.
- **Si el AS no contesta y el *token* que se tiene aún no ha caducado, se sigue usando.** La renovación anticipada da ese margen: un AS caído un minuto no se nota.
- **Un 401 `invalid_token` del destino hace que se tire y se pida otro, una vez.** Puede pasar si el AS rotó su clave y el destino ya no la acepta. **Una** vez: si el segundo también falla, es configuración (otro emisor, otra audiencia), y repetir sería un bucle. Un 403 no se repite nunca: el *scope* sería el mismo.
- **Tras un `fork`** (Celery *prefork*, gunicorn) el hijo empieza sin *tokens* y con cerrojos nuevos. Es la misma lección que los canales de gRPC del 118: un cerrojo copiado mientras otro hilo del padre lo tenía cogido se quedaría cerrado para siempre en el hijo.

### Del secreto compartido al JWT de servicio

En el maquetador cambia **qué** se manda y **qué** se comprueba; no **dónde** (la función `cabecera()` del *client interceptor* y el *server interceptor* del 118 siguen en su sitio):

| | Secreto compartido (118) | JWT de servicio (119) |
|---|---|---|
| Quién llama | "Alguien que conoce el secreto" | `gastos-backend` (`client_id`, en el *log* con su `jti`) |
| Caduca | Nunca | A los 300 s |
| Vale en | Cualquier servicio que use el mismo valor | Solo en su `aud` |
| Qué puede hacer | Todo lo que proteja el secreto | Lo que diga su `scope`, comprobado por método |
| Qué guarda quien comprueba | El secreto (que también le serviría para llamar) | Nada secreto: las claves públicas del AS |
| Rotación | Los dos lados a la vez | La del AS, con su JWKS (90); la del cliente, con varias públicas (ejercicio 2) |
| Si alguien lo ve pasar por la red | Lo tiene para siempre | Lo tiene cinco minutos, para un servicio |

### REST síncrono entre servicios: Django → estadísticas

El mapa del 118 decía que Django nunca llama a estadísticas: le **avisa** por Kafka y estadísticas mantiene su *projection*. Sigue siendo así para lo que estadísticas **guarda**. Lo nuevo es que Django **pregunta** algo que solo estadísticas sabe calcular (la tendencia y las medias por día salen de su *projection*). Duplicar ese cálculo en Django sería tener dos verdades; preguntar es lo normal, y es **síncrono** porque el informe lo necesita para seguir.

![El informe del día 1: GenerarInformeUseCase, el circuit breaker por destino, EstadisticasPorHttp con hasta 3 intentos de 2 s, AuthDeServicio y la caché de tokens; en estadísticas, el endpoint interno, la dependencia que valida el JWT, la auditoría y el use case; y qué hace el adapter con cada respuesta: 200 la sección, lo transitorio se reintenta con full jitter, un 401 invalid_token pide otro token una vez, el resto ni se reintenta ni abre el circuito, y todo lo que no es 200 da un PDF con una nota](img/119-rest.svg)

Es una llamada por la red con todo lo que el 118 enseñó para gRPC, en su versión HTTP:

| Pieza | En esta llamada | Por qué |
|---|---|---|
| ***Timeout*** | 2 s por intento (`INFORMES_ESTADISTICAS_TIMEOUT`) | Es una sección del informe, no el informe |
| ***Retries*** | Hasta 3 intentos, **solo lo transitorio**: no se pudo conectar, se agotó el tiempo, 502/503/504, o no hay *token* (el AS no contesta) | Un 4xx o un 500 dan lo mismo la segunda vez; un 401/403 es configuración |
| ***Backoff* con *full jitter*** | Antes del intento *n*+1, un tiempo al azar entre 0 y `0,2 · 2ⁿ⁻¹` s (hasta 0,2 s y hasta 0,4 s) | El azar entero (*full jitter*) reparte mejor que un *backoff* fijo: si estadísticas vuelve, no le llegan todos los reintentos en el mismo milisegundo |
| ***Circuit breaker*** | El de `core` (74), en Redis, uno por destino: 5 fallos transitorios seguidos → 30 s sin llamar | El día 1 hay cientos de informes: con estadísticas caído, cada uno esperaría sus 3 intentos |
| **Degradación** | Todo lo que no es un 200 acaba en `EstadisticasNoDisponiblesException`, y el PDF sale sin la sección y con la nota "Las estadísticas no estaban disponibles al generar este informe" | **Una sección secundaria no tumba lo principal**. El informe del mes es lo que importa |

Y qué cuenta para el *breaker*: **solo lo que dice "no está"** (lo transitorio, tras agotar los intentos). Un 403, un 422 o una respuesta que no es la del contrato dicen "está, y algo nuestro va mal": abrir el circuito por eso dejaría sin sección a todos los hogares por el error de uno.

**En nombre de quién llama Django.** En el suyo: es un ***trusted subsystem***. Estadísticas no comprueba que haya una persona miembro del hogar (no la hay); se fía de que `gastos-backend` solo pide lo que debe. Por eso el *scope* `estadisticas:informes` solo lo tiene ese cliente, el *endpoint* está bajo `/interno/`, Caddy no lo publica y **cada llamada queda auditada** (hogar, mes, `client_id` y `jti`; nunca el *token*). El riesgo, dicho claro: un fallo en Django que pidiera el hogar equivocado tendría acceso a él (***confused deputy***). Para el informe del día 1, sin persona, es la forma correcta. Cuando hay una persona delante (la vista previa), la forma correcta es otra: el *token exchange* del 123. Por eso la vista previa **no** pide la sección en este módulo.

### *Contract testing* con Pact: lo decide quien consume

El contrato Protobuf del maquetador lo protege `buf breaking`: compara el esquema con su versión anterior. La llamada a estadísticas es REST con JSON, y su esquema (OpenAPI) lo genera FastAPI del código de estadísticas. ¿Cómo sabe estadísticas que un cambio suyo rompe a Django, antes de desplegarlo?

***Consumer-driven contract testing***: **el consumidor** (Django) escribe lo que **pide** y lo que **necesita** de la respuesta; **el proveedor** (estadísticas) comprueba que lo cumple. Con [Pact](https://docs.pact.io/):

1. **En Django**, un test levanta el ***mock server*** de Pact, le describe las interacciones (petición y forma de la respuesta, con ***matchers***: "un mes `AAAA-MM`", "un importe como texto decimal", "un entero"), y llama con **el *adapter* de verdad** (`EstadisticasPorHttp`). Si el *adapter* pide algo distinto de lo descrito, el test falla. Al terminar, escribe el contrato: `contratos/pacts/gastos-backend-estadisticas.json`.
2. **En estadísticas**, el ***verifier*** de Pact arranca la API de verdad, prepara la base de datos de cada interacción (los ***provider states***: "el hogar 7 tiene gastos en octubre") y le repite cada petición del contrato, comparando la respuesta con los *matchers*.

| | Comparar versiones del esquema (`buf breaking` en el maquetador) | Validar la respuesta contra el OpenAPI del proveedor | **Pact** (estadísticas) |
|---|---|---|---|
| Quién define el contrato | El esquema y su versión anterior | El proveedor (su código) | **El consumidor** (lo que de verdad usa) |
| Qué detecta | Cambios incompatibles con la versión anterior, los use alguien o no | Que la respuesta cumple **su propio** esquema | Que la respuesta sirve a **cada** consumidor |
| Un campo nuevo | Verde | Verde | Verde (el consumidor no lo pidió) |
| Renombrar un campo que nadie usa | Rojo | Verde | **Verde**: nadie lo lee |
| Renombrar `dia_de_mas_gasto` | Rojo | Verde (el esquema nuevo dice lo nuevo) | **Rojo**: Django lo lee |

Por eso el contrato de Django solo pide `tendencia` y `dia_de_mas_gasto`: lo demás de la respuesta (`hogar_id`, `mes`, `ultimo_evento`) puede cambiar sin romperle. En una empresa, el contrato se publica en un **Pact Broker** y cada despliegue pregunta `can-i-deploy` (lo nombró el 118); aquí los dos lados están en el mismo repositorio, el contrato se sube con el código y el CI comprueba que está al día, como `schema.yml`.

### Lo que falta: el canal

El JWT de servicio responde a **quién llama** y **qué puede hacer**. No responde a **por dónde viaja**: en la red interna de Docker, sin TLS (*Transport Layer Security*), el *token* va **en claro**. Cualquiera que pudiera leer el tráfico de esa red se llevaría un *token* válido cinco minutos para un servicio. Es mucho mejor que un secreto para siempre, pero no basta para producción.

Por eso, en este módulo, **producción sigue sin las dos llamadas nuevas**: `prod.py` exige el maquetador local (como en el 118) y una `INFORMES_ESTADISTICAS_URL` vacía, así que el informe de producción sale sin la sección (ni nota). Se construye por capas: **la red decide quién llega (118); el JWT, quién llama y qué puede hacer (119); el 120 añade el cifrado y la identidad del canal**, y con él las dos llamadas entran en producción.

### Por qué lo escribimos nosotros: lo que no trae django-oauth-toolkit 3.4.1

El AS es el del 90, con DOT. Para M2M (*machine to machine*) le faltan piezas, y el código de este módulo las añade en los puntos de extensión que DOT ofrece:

| Lo que hace falta | ¿En DOT 3.4.1? | Lo que hace Gastos |
|---|---|---|
| *Client credentials* | Sí | Se usa |
| `resource` (RFC 8707) | Sí, pero solo URIs con esquema y host | Audiencias con forma de URL (`https://maquetador.gastos.internal`) |
| JWT *access tokens* (RFC 9068) | No | Un generador propio (`ACCESS_TOKEN_GENERATOR`, que Gastos ya usa para `gst_at_`) que firma un `at+jwt` solo para clientes de servicio con audiencia, y un servidor propio (`OAUTH2_SERVER_CLASS`) para su vida de 300 s |
| `private_key_jwt` (RFC 7523) | No (está en la sección *Unreleased* de su *changelog*); oauthlib solo trae el lado del cliente | `ValidadorGastos.authenticate_client` verifica la aserción. Cuando salga la versión de DOT que lo traiga, se cambia por el suyo |
| El `resource` normalizado **antes** de generar el *token* | No: oauthlib llama al generador antes de que DOT normalice `resource` al guardarlo | La audiencia se valida y normaliza en `validate_scopes`, que oauthlib llama antes; un test fija el orden |
| Parámetros repetidos | DOT se queda con el **último** de cada uno (salvo `resource`), sin avisar | El *token endpoint* rechaza con `invalid_request` dos `client_assertion`, dos `grant_type`… (RFC 6749 §3.2) |
| Introspección limitada (RFC 7662 §4) | No: cualquier cliente confidencial puede preguntar | El ejercicio 1 la limita al *scope* `introspection` |

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| ***Client credentials*** con un cliente por servicio lógico (`gastos-backend`) | Una identidad de servicio, emitida por el AS | Secretos compartidos por pareja de servicios, sin caducidad ni audiencia |
| **`private_key_jwt`** | El AS solo guarda la clave pública; lo que viaja caduca en segundos | Un secreto que viaja en cada petición y que existe en dos sitios |
| **`aud` = *issuer*** en la aserción (RFC 10070) | La aserción solo vale en este AS | Un AS malicioso que anuncia como suyo el *token endpoint* del bueno recibe aserciones que valen en el bueno (*audience injection*) |
| **`jti` de un solo uso** (`cache.add`, atómico) | Una aserción no se puede repetir | Quien ve pasar una aserción la reutiliza durante su minuto |
| **Rechazar parámetros repetidos** | Lo que comprueba oauthlib es lo que mandó el cliente | DOT se queda con el último sin decir nada |
| **`resource` validado antes del generador** | El `aud` es la audiencia canónica y registrada | El `aud` sería el texto crudo del cuerpo |
| **`typ: at+jwt`** (y comprobarlo) | Un *access token* no se confunde con un ID token | Un ID token firmado con la misma clave pasa (el Pruébalo) |
| **`algorithms=["RS256"]`** | El algoritmo lo decide el destino | `alg=none`, o HS256 con la clave pública como secreto |
| **Un `aud` por servicio, uno por *token*** | Un *token* solo vale donde se pidió | El *token* del maquetador vale en estadísticas (y al revés) |
| **`scope` por *endpoint* o por método** | Qué puede hacer, además de quién es | Cualquier cliente del AS con un *token* para ese servicio puede hacerlo todo |
| **`exp` de 300 s** | Un *token* robado sirve poco tiempo | Un JWT robado vale lo que dure, y en local no se puede revocar |
| **JWKS con caché, recarga limitada y *stale-if-error*** | Validar sin depender del AS en cada llamada | Una llamada al AS por petición, o caer con él |
| **503 / `UNAVAILABLE` sin JWKS** | "No puedo comprobarlo" no es "no vale" | El cliente pediría otro *token* (inútil) o se rendiría por un problema del destino |
| **Caché de *tokens* + renovación al 80 % con *jitter*** | Un *token* cada pocos minutos por proceso | Un *token* por llamada (carga en el AS) o todos los procesos renovando a la vez |
| ***Single flight*** | Una sola petición cuando muchos hilos se quedan sin *token* | Diez peticiones a la vez, diez *tokens* |
| **401 → otro *token*, una vez** | Un *token* que el destino ya no acepta no tumba la llamada | Un error por cada rotación de claves; sin "una vez", un bucle |
| ***Retries* solo en lo transitorio, con *full jitter*** | Repetir lo que puede salir bien la segunda vez | Repetir un 4xx, o todos los clientes reintentando a la vez |
| ***Circuit breaker* por destino** | Dejar de llamar a un estadísticas caído | Cada informe del día 1 espera sus reintentos |
| **Degradación con nota** | El PDF sale aunque falte una sección | El informe del mes no sale porque una sección secundaria no está |
| **Campos nuevos con números nuevos** (4 y 5) | Un cliente viejo y un servidor nuevo (o al revés) se entienden | `buf breaking` en rojo, o un cliente ya desplegado roto |
| **Pact** | Estadísticas sabe qué usa Django antes de desplegar | Estadísticas renombra un campo y Django se entera en producción |
| **Caddy sin `/interno/`** | El *endpoint* de servicios no existe desde internet | Expuesto sin necesidad (aunque pida un JWT) |
| **Auditoría en estadísticas** | Quién pidió qué hogar, y cuándo | Un *trusted subsystem* sin rastro |
| **`prod.py` sin las llamadas nuevas** | El *token* no viaja en claro en producción | *Tokens* válidos legibles en la red interna |

### Dónde encaja en Gastos

- **Antes**: el *authorization server* del 90 (DOT, `ValidadorGastos`, `ClienteOAuth`, `crear_cliente_oauth`, el JWKS y la rotación de la clave de OIDC, el *client credentials* del monitor); `ClavesDeDjango` en estadísticas (85, 90), que valida el JWT de la SPA con un JWKS; el *circuit breaker* de `core` (74); el maquetador del 118, con su *client interceptor* (`cabecera()`) y su *server interceptor*; `DatosDelInforme` y `GenerarInformeUseCase` (88c).
- **En este módulo**: en el AS, las audiencias y las claves de cada cliente de servicio, el JWT de servicio, `private_key_jwt` y el cliente `gastos-backend`; en `core`, el *port* `ITokenDeServicio` y su *adapter*; en el maquetador, la validación del JWT (fuera el secreto); en estadísticas, el *endpoint* interno con su auditoría; en `informes`, el *adapter* REST a estadísticas, la degradación y la sección nueva del PDF (campos 4 y 5 del contrato); Pact, Caddy y el CI.
- **Después**: el 120 cifra el canal y le da identidad (y las dos llamadas entran en producción); el 121 da identidad a Kafka; el 122 a RabbitMQ; el 123 añade las llamadas en nombre de una persona (*token exchange*), que es lo que necesita la vista previa para llevar la sección; el 124, la observabilidad entre servicios.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Alguien consigue copiar el JWT que Django mandó al maquetador hace un minuto. ¿Qué puede hacer, y durante cuánto?</summary>

Pedir PDF al maquetador (su `aud` y su `scope`) durante los cuatro minutos que le quedan. No le sirve en estadísticas (otro `aud`), no puede pedir *tokens* nuevos (para eso necesita la clave privada de Django, que no viaja nunca) y no puede alargarlo (cambiar `exp` rompe la firma). Con el secreto compartido del 118 habría tenido acceso para siempre, y a todo lo que protegiera ese valor.
</details>

<details>
<summary>2. ¿Por qué la aserción lleva como <code>aud</code> el <i>issuer</i> del AS y no la URL de su <i>token endpoint</i>?</summary>

Porque la aserción tiene que valer **solo** en el servidor para el que se hizo. La URL del *token endpoint* el cliente la lee de los metadatos que publica cada servidor, y un servidor malicioso puede anunciar como suyo el *endpoint* de otro: el cliente le manda una aserción con ese `aud`, y el malicioso la presenta en el bueno, donde vale (*audience injection*). El *issuer* lo conoce el cliente de antemano. Es lo que exige el RFC 10070 (el RFC 7523 dejaba usar la URL), y el AS de Gastos rechaza la URL del *endpoint* con su propio motivo en el *log*.
</details>

<details>
<summary>3. Estadísticas está caído el día 1 a las 7:00 y hay 500 informes que generar. ¿Qué pasa sin <i>circuit breaker</i> y qué pasa con él?</summary>

Sin *breaker*: cada informe intenta tres veces (con su *timeout* de 2 s si estadísticas no contesta), así que cada uno tarda varios segundos más, todos acaban sin la sección y los *workers* están ocupados esperando. Con *breaker*: tras cinco informes con fallos transitorios, el circuito se abre y durante 30 s los demás ni llaman: salen al momento con la nota. Después, una llamada de prueba decide si se cierra. En los dos casos **todos los PDF salen**: eso lo da la degradación, no el *breaker*.
</details>

<details>
<summary>4. Pregunta de entrevista: "Why do you retry a 401 once but never a 403?"</summary>

Un 401 con `invalid_token` dice que **ese *token*** ya no vale (caducado por el camino, o firmado con una clave que el destino ya no acepta tras una rotación): con uno nuevo puede funcionar, así que se pide otro **una** vez (si falla también, es configuración, y repetir sería un bucle). Un 403 con `insufficient_scope` dice que **el cliente** no tiene permiso: otro *token* del mismo cliente tendría el mismo *scope*. Repetirlo solo añade carga.
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); el *authorization server*: audiencias y claves de cada cliente, el `resource` antes del generador, el JWT, `private_key_jwt` y los parámetros repetidos (§2); Django como cliente, con su caché de *tokens* (§3); el maquetador valida el JWT (§4) y Django se lo manda (§5); el *endpoint* interno de estadísticas (§6) y el *adapter* REST con la degradación (§7); la sección nueva del PDF y los campos 4 y 5 del contrato (§8); Pact (§9); los tests de ataque (§10); producción, Caddy y Compose (§11); el CI (§12); cómo arrancarlo todo, con las salidas reales (§13); lo que se comprobó (§14) y lo que cambiaría en una empresa (§15).

---
## 1. Qué se construye

En los tres servicios y en el *authorization server* (que vive dentro de Django, en la app `oauth`):

```text
backend/
  oauth/                                       el authorization server (módulo 90)
    domain/{enums/scope, services/scopes}.py       M  los scopes maquetador:maquetar y estadisticas:informes
    domain/services/{audiencias,jwks}.py           A  qué es una audiencia válida y un JWKS de claves públicas
    domain/bo/cliente_nuevo.py                     M  audiencias y claves, solo para los de servicio
    infrastructure/database/…, migrations/0004…    M/A ClienteOAuth.audiencias y ClienteOAuth.jwks
    infrastructure/server/validador_gastos.py      M  el resource antes del generador; private_key_jwt
    infrastructure/server/tokens_de_servicio.py    A  el JWT at+jwt (RFC 9068)
    infrastructure/server/asercion_de_cliente.py   A  la verificación de la aserción (RFC 7523 y 10070)
    infrastructure/server/servidor_gastos.py       A  OAUTH2_SERVER_CLASS: 300 s para los de servicio
    infrastructure/web/views/{token,descubrimiento}_view.py   M  parámetros repetidos; private_key_jwt anunciado
    management/commands/crear_cliente_oauth.py     M  --audiencia y --jwks
  core/                                        Django como CLIENTE de servicio
    application/ports/i_token_de_servicio.py       A  el port
    domain/exceptions/token_de_servicio_*.py       A  no disponible (transitorio) / rechazado (configuración)
    infrastructure/identidad/                      A  TokensDeServicioOAuth, AuthDeServicio (httpx.Auth), claves, fábrica
    management/commands/{generar_clave_de_servicio,token_de_servicio}.py   A
  informes/
    infrastructure/grpc/{maquetador_grpc,autorizacion,mensajes}.py   M  el JWT en vez del secreto; los campos 4 y 5
    infrastructure/estadisticas/estadisticas_por_http.py              A  REST a estadísticas
    application/ports/i_estadisticas_del_informe.py                   A
    application/generar_informe_use_case/…                            M  la degradación
    domain/read_models/datos_del_informe.py                           M  la sección de estadísticas
    infrastructure/pdf/maquetador_weasyprint.py, templates/informes/mensual.html   M  la sección en el PDF local
    tests/contratos/test_pact_estadisticas.py                         A  Pact, el consumidor
  config/settings/{base,dev,e2e,prod,test}.py  M     .env.example  M     pyproject.toml  M  (pact-python)
maquetador/
  maquetador/ajustes.py                          M  emisor, JWKS y audiencia (fuera el secreto)
  maquetador/infrastructure/security/            A  claves_del_emisor, validador_de_tokens, token_de_servicio (el interceptor)
                                                 D  secreto_compartido.py
  maquetador/domain/vo/datos_del_informe.py, infrastructure/{grpc/mensajes, pdf/…}   M  la sección nueva
estadisticas/
  estadisticas/application/obtener_resumen_informe_use_case/   A
  estadisticas/infrastructure/security/token_de_servicio.py    A  el validador del JWT de servicio
  estadisticas/infrastructure/api/{dependencies/servicio_actual, v1/routers/interno_router, v1/schemas/resumen_informe_schema}.py   A
  tests/infrastructure/api/v1/test_pact_proveedor.py           A  Pact, el proveedor
contratos/gastos/maquetador/v1/maquetador.proto   M  campos 4 y 5
contratos/pacts/gastos-backend-estadisticas.json  A  el contrato de Pact (lo escribe el consumidor)
infra/Caddyfile  compose.prod.yaml  compose.servicios.yaml  infra/entornos/*.env  infra/secretos/plantilla.env   M
.github/workflows/ci.yml                          M
```

Lo que **no** cambia: Angular, la API pública de Django, los *tokens* opacos del monitor y de `gastos-cli`, el JWT de la SPA y cómo lo valida estadísticas, y el *adapter* local del PDF como el de producción.

Carpetas nuevas, cada una con su `__init__.py` vacío (sin él, import-linter no ve el paquete): en `backend/`, `core/infrastructure/identidad/`, `core/tests/infrastructure/identidad/`, `informes/infrastructure/estadisticas/`, `informes/tests/contratos/` e `informes/tests/infrastructure/estadisticas/`; en `estadisticas/estadisticas/`, `application/obtener_resumen_informe_use_case/` y su `dtos/`.

## 2. El *authorization server* aprende a emitir *tokens* de servicio

Todo lo de esta sección va en la app `oauth` de Django, el AS del 90. Al terminarla, el AS puede registrar un cliente de servicio con sus audiencias y sus claves públicas, y emitirle un JWT por audiencia a cambio de una aserción.

### 2.1 Los *scopes* nuevos

Un *scope* por cosa que se puede hacer en otro servicio. Los dos son **de servicio** (`DE_SERVICIO`): ningún cliente de una persona puede pedirlos.

```diff
diff --git a/backend/oauth/domain/enums/scope.py b/backend/oauth/domain/enums/scope.py
index 0ea7624..f94a220 100644
--- a/backend/oauth/domain/enums/scope.py
+++ b/backend/oauth/domain/enums/scope.py
@@ -1,4 +1,4 @@
-# oauth/domain/enums/scope.py — lo que una aplicación puede pedir (módulo 90)
+# oauth/domain/enums/scope.py — lo que una aplicación puede pedir (módulos 90 y 119)
 #
 # Un scope limita lo que una aplicación puede hacer EN NOMBRE de un usuario. No da permisos: el rol del usuario en
 # el hogar sigue mandando. Lo que la aplicación puede hacer es la intersección de los dos (Actor.limitado_a).
@@ -15,3 +15,6 @@ class Scope(StrEnum):
     GASTOS_ESCRIBIR = "gastos:escribir"
     # Un servicio, en su propio nombre (client credentials): no hay usuario detrás
     OPERACIONES_LEER = "operaciones:leer"
+    # Módulo 119: Django (gastos-backend) llamando a los otros servicios de Gastos. Cada uno, para UNA audiencia
+    MAQUETADOR_MAQUETAR = "maquetador:maquetar"  # pedir un PDF al maquetador (gRPC)
+    ESTADISTICAS_INFORMES = "estadisticas:informes"  # leer el resumen del informe de un hogar en estadísticas
```

```diff
diff --git a/backend/oauth/domain/services/scopes.py b/backend/oauth/domain/services/scopes.py
index d8808c1..3d17fff 100644
--- a/backend/oauth/domain/services/scopes.py
+++ b/backend/oauth/domain/services/scopes.py
@@ -1,4 +1,4 @@
-# oauth/domain/services/scopes.py — qué scopes pide cada clase de cliente, y qué significan en un hogar (módulos 90 y 104)
+# oauth/domain/services/scopes.py — qué scopes pide cada clase de cliente, y qué significan en un hogar (módulos 90, 104 y 119)
 from collections.abc import Iterable
 
 from core.domain.enums.rol import Rol
@@ -7,7 +7,7 @@ from oauth.domain.enums.scope import Scope
 IDENTIDAD = frozenset({Scope.OPENID, Scope.PROFILE, Scope.EMAIL})
 DE_LA_API = frozenset({Scope.GASTOS_LEER, Scope.GASTOS_ESCRIBIR})
 DEL_USUARIO = IDENTIDAD | DE_LA_API
-DE_SERVICIO = frozenset({Scope.OPERACIONES_LEER})
+DE_SERVICIO = frozenset({Scope.OPERACIONES_LEER, Scope.MAQUETADOR_MAQUETAR, Scope.ESTADISTICAS_INFORMES})
 
 # Lo máximo que cada scope permite en un hogar. Ninguno llega a ADMIN: invitar, expulsar, cambiar roles o borrar el
 # hogar no se delega a una aplicación, por muchos scopes que pida.
```

### 2.2 Qué es una audiencia y qué es un JWKS válido

Dos reglas del dominio, sin Django ni DOT. **Una audiencia** es una URI absoluta `http(s)` con *host*, sin fragmento ni usuario, y se guarda **en su forma canónica** (esquema y *host* en minúsculas, sin el puerto por defecto ni la barra final): así `HTTPS://Maquetador.Gastos.Internal:443/` y `https://maquetador.gastos.internal` son la misma.

```python
# oauth/domain/exceptions/audiencia_no_valida_exception.py (módulo 119)
from core.domain.exceptions.validacion_exception import ValidacionException


class AudienciaNoValidaException(ValidacionException):
    campo = "audiencias"
    mensaje = "Audiencia no válida: una URL absoluta (https://servicio…), con sus scopes."
```

```python
# oauth/domain/services/audiencias.py — para qué servicios puede pedir tokens un cliente de servicio (módulo 119)
#
# Una audiencia es el identificador de un resource server (RFC 8707 §2: una URI absoluta) y acaba en el `aud` del JWT:
# el servicio que lo recibe comprueba que es el suyo. Una URL y no un `urn:`: django-oauth-toolkit 3.4.1 solo admite
# `resource` con esquema y host (_validate_resource_uris), así que un `urn:gastos:maquetador` sería invalid_target.
# No hace falta que la URL se pueda abrir: es un nombre (https://maquetador.gastos.internal), no a dónde se llama.
from urllib.parse import urlsplit

from oauth.domain.exceptions.audiencia_no_valida_exception import AudienciaNoValidaException

PUERTOS = {"http": 80, "https": 443}


def canonica(uri: str) -> str:
    """Esquema y host en minúsculas, sin el puerto por defecto ni la barra final (RFC 3986 §6.2.2-6.2.3). El resto,
    tal cual. Para comparar lo que pide un cliente con lo que tiene registrado."""
    partes = urlsplit(uri.strip())
    esquema, host = partes.scheme.lower(), (partes.hostname or "")
    try:
        puerto = partes.port
    except ValueError:
        return uri
    netloc = host if puerto in (None, PUERTOS.get(esquema)) else f"{host}:{puerto}"
    ruta = partes.path.rstrip("/")
    return f"{esquema}://{netloc}{ruta}" + (f"?{partes.query}" if partes.query else "")


def validar_audiencia(uri: str) -> str:
    """La audiencia en su forma canónica, o AudienciaNoValidaException."""
    try:
        partes = urlsplit(uri)
        partes.port  # noqa: B018 — un puerto que no es un número lanza ValueError
    except ValueError:
        raise AudienciaNoValidaException() from None
    if partes.scheme.lower() not in PUERTOS or not partes.hostname or partes.fragment or "#" in uri:
        raise AudienciaNoValidaException()
    if partes.username is not None or partes.password is not None:
        raise AudienciaNoValidaException()
    return canonica(uri)
```

**Un JWKS** es `{"keys": [...]}` con al menos una clave RSA o EC, cada una con su `kid` (sin repetir) y **sin partes privadas**: si llega una `d` o una `p`, alguien ha exportado la clave entera, y guardarla sería tener la privada del cliente en la base de datos del AS.

```python
# oauth/domain/exceptions/jwks_no_valido_exception.py (módulo 119)
from core.domain.exceptions.validacion_exception import ValidacionException


class JwksNoValidoException(ValidacionException):
    campo = "jwks"
    mensaje = "JWKS no válido: claves públicas RSA o EC, cada una con su kid distinto."
```

```python
# oauth/domain/services/jwks.py — las claves públicas con las que un cliente firma sus aserciones (módulo 119)
#
# private_key_jwt (RFC 7523): el servidor no guarda un secreto del cliente, solo su JWKS (RFC 7517). Aquí se mira la
# FORMA (qué campos tiene cada clave): que la clave sea de verdad una clave lo comprueba el adapter al verificar.
from oauth.domain.exceptions.jwks_no_valido_exception import JwksNoValidoException

# Las partes privadas de una JWK (RFC 7518 §6.2.2 y §6.3.2): si llegan, alguien ha exportado la clave entera
PRIVADAS = frozenset({"d", "p", "q", "dp", "dq", "qi", "oth", "k"})
TIPOS = frozenset({"RSA", "EC"})


def validar_jwks(jwks: dict) -> dict:
    """El JWKS tal cual si vale: {"keys": [...]}, al menos una, cada una pública, RSA o EC, con su kid y sin repetir."""
    claves = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(claves, list) or not claves:
        raise JwksNoValidoException()
    kids = set()
    for clave in claves:
        if not isinstance(clave, dict) or clave.get("kty") not in TIPOS or PRIVADAS & set(clave):
            raise JwksNoValidoException()
        kid = clave.get("kid")
        if not isinstance(kid, str) or not kid or kid in kids:  # el kid elige la clave: sin él, o repetido, no se sabe
            raise JwksNoValidoException()
        kids.add(kid)
    return {"keys": claves}
```

### 2.3 El cliente nuevo: audiencias y claves

`ClienteNuevo` (90) gana dos campos, solo para los clientes de **servicio**: para qué servicios puede pedir *tokens* (y, de cada uno, qué *scopes*) y sus claves públicas. Un cliente con claves es un cliente **sin secreto** (`con_claves`).

```diff
diff --git a/backend/oauth/domain/bo/cliente_nuevo.py b/backend/oauth/domain/bo/cliente_nuevo.py
index 68c4dfa..9184c21 100644
--- a/backend/oauth/domain/bo/cliente_nuevo.py
+++ b/backend/oauth/domain/bo/cliente_nuevo.py
@@ -1,12 +1,16 @@
-# oauth/domain/bo/cliente_nuevo.py — una aplicación cliente que se registra en el authorization server (módulo 90)
+# oauth/domain/bo/cliente_nuevo.py — una aplicación cliente que se registra en el authorization server (módulos 90 y 119)
 import re
-from dataclasses import dataclass
+from collections.abc import Mapping
+from dataclasses import dataclass, field
 
 from oauth.domain.enums.tipo_cliente import TipoCliente
+from oauth.domain.exceptions.audiencia_no_valida_exception import AudienciaNoValidaException
 from oauth.domain.exceptions.client_id_no_valido_exception import ClientIdNoValidoException
 from oauth.domain.exceptions.nombre_obligatorio_exception import NombreObligatorioException
 from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException
 from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
+from oauth.domain.services.audiencias import validar_audiencia
+from oauth.domain.services.jwks import validar_jwks
 from oauth.domain.services.redirect_uris import validar_redirect_uri
 
 CLIENT_ID = re.compile(r"[A-Za-z0-9._-]{3,100}")
@@ -21,6 +25,11 @@ class ClienteNuevo:
     scopes: frozenset[str]  # los de Scope (un StrEnum: "gastos:leer" == Scope.GASTOS_LEER)
     redirect_uris: tuple[str, ...] = ()
     client_id: str | None = None  # None: lo genera el servidor (uno aleatorio)
+    # Módulo 119, solo los de SERVICIO: para qué servicios pide tokens (el `resource` → el `aud` del JWT) y, de cada
+    # uno, qué scopes. Sin audiencias, sus tokens son para la API de Django (opacos), como el del monitor
+    audiencias: Mapping[str, frozenset[str]] = field(default_factory=dict)
+    # Módulo 119, solo los de SERVICIO: sus claves PÚBLICAS (private_key_jwt, RFC 7523). Con ellas, ni secreto
+    jwks: dict | None = None
 
     def __post_init__(self):
         if not self.nombre.strip():
@@ -38,3 +47,20 @@ class ClienteNuevo:
             raise RedirectUriNoValidaException("Hace falta al menos una redirect URI.")
         for uri in self.redirect_uris:
             validar_redirect_uri(uri)
+        if (self.audiencias or self.jwks is not None) and self.tipo is not TipoCliente.SERVICIO:
+            raise ScopesNoValidosException("Solo un cliente de servicio tiene audiencias y claves propias.")
+        canonicas = {}
+        for audiencia, scopes in self.audiencias.items():
+            if not scopes or not scopes <= self.scopes:  # los de cada audiencia, de entre los del cliente
+                raise AudienciaNoValidaException(f"{audiencia}: sus scopes tienen que ser del cliente.")
+            canonicas[validar_audiencia(audiencia)] = frozenset(scopes)
+        if len(canonicas) != len(self.audiencias):
+            raise AudienciaNoValidaException("Dos audiencias que son la misma URL.")
+        object.__setattr__(self, "audiencias", canonicas)  # frozen: se guardan ya en su forma canónica
+        if self.jwks is not None:
+            object.__setattr__(self, "jwks", validar_jwks(self.jwks))
+
+    @property
+    def con_claves(self) -> bool:
+        """Se autentica con private_key_jwt: sin secreto."""
+        return self.jwks is not None
```

- **Los *scopes* de cada audiencia, de entre los del cliente**: `gastos-backend` tiene `maquetador:maquetar` y `estadisticas:informes`, pero el primero solo para el maquetador y el segundo solo para estadísticas.
- **Dos audiencias que son la misma URL** (una con `:443`, otra sin él) se rechazan: el diccionario canónico tendría menos entradas que el original.

El *use case* de registro pasa los campos tal cual:

```diff
diff --git a/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py b/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
index 1b46844..d9e2bf8 100644
--- a/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
+++ b/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
@@ -1,4 +1,5 @@
-# oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py (módulo 90)
+# oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py (módulos 90 y 119)
+from collections.abc import Mapping
 from dataclasses import dataclass, field
 
 from oauth.domain.enums.tipo_cliente import TipoCliente
@@ -11,3 +12,5 @@ class RegistrarClienteInputDTO:
     scopes: frozenset[str]
     redirect_uris: tuple[str, ...] = field(default=())
     client_id: str | None = None
+    audiencias: Mapping[str, frozenset[str]] = field(default_factory=dict)  # módulo 119: resource → scopes
+    jwks: dict | None = None  # módulo 119: sus claves públicas (private_key_jwt)
```

```diff
diff --git a/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py b/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
index c2f2144..e5380a8 100644
--- a/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
+++ b/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
@@ -21,6 +21,8 @@ class RegistrarClienteUseCase(IRegistrarClienteUseCase):
             scopes=frozenset(entrada.scopes),
             redirect_uris=tuple(entrada.redirect_uris),
             client_id=entrada.client_id,
+            audiencias=dict(entrada.audiencias),
+            jwks=entrada.jwks,
         )
         with self.uow:
             if cliente.client_id is not None and self.clientes.existe(cliente.client_id):
```

Y en la base de datos, dos `JSONField` en `ClienteOAuth`, el modelo que Gastos pone junto a la `Application` de DOT:

```diff
diff --git a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
index 27281ad..58bed3f 100644
--- a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
+++ b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
@@ -1,4 +1,4 @@
-# oauth/infrastructure/database/models/cliente_oauth_model.py — lo que Gastos añade a cada Application de django-oauth-toolkit (módulo 90)
+# oauth/infrastructure/database/models/cliente_oauth_model.py — lo que Gastos añade a cada Application de django-oauth-toolkit (módulos 90 y 119)
 from django.contrib.postgres.fields import ArrayField
 from django.db import models
 from django.utils import timezone
@@ -19,6 +19,12 @@ class ClienteOAuth(models.Model):
     aplicacion = models.OneToOneField(APPLICATION_MODEL, on_delete=models.CASCADE, related_name="cliente_gastos")
     tipo = models.CharField(_("tipo"), max_length=12, choices=Tipo)
     scopes = ArrayField(models.CharField(max_length=40), verbose_name=_("scopes permitidos"))
+    # Módulo 119, los de servicio: {"https://maquetador.gastos.internal": ["maquetador:maquetar"], …}. El `resource` que
+    # pueden pedir (el `aud` del JWT de servicio) y, para cada uno, qué scopes. Vacío: sus tokens son para la API
+    audiencias = models.JSONField(_("audiencias"), default=dict, blank=True)
+    # Módulo 119: sus claves PÚBLICAS (un JWKS, RFC 7517) para private_key_jwt. Varias a la vez, cada una con su kid:
+    # así se rota sin cortes (se añade la nueva, el cliente pasa a firmar con ella y se retira la vieja)
+    jwks = models.JSONField(_("claves públicas (JWKS)"), null=True, blank=True)
     creado = models.DateTimeField(default=timezone.now)
 
     class Meta:
```

`uv run python manage.py makemigrations oauth --name audiencias_y_claves` genera la migración:

```python
# backend/oauth/migrations/0004_audiencias_y_claves.py
# Generated by Django 6.1.2 on 2026-11-25 21:39

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("oauth", "0003_autenticacion_de_concesion"),
    ]

    operations = [
        migrations.AddField(
            model_name="clienteoauth",
            name="audiencias",
            field=models.JSONField(blank=True, default=dict, verbose_name="audiencias"),
        ),
        migrations.AddField(
            model_name="clienteoauth",
            name="jwks",
            field=models.JSONField(
                blank=True, null=True, verbose_name="claves públicas (JWKS)"
            ),
        ),
    ]
```

```diff
diff --git a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
index 14f09cb..f20ff35 100644
--- a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
+++ b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
@@ -1,4 +1,4 @@
-# oauth/infrastructure/database/repositories/cliente_command_repository_orm.py — IClienteCommandRepository con las Application de django-oauth-toolkit (módulo 90)
+# oauth/infrastructure/database/repositories/cliente_command_repository_orm.py — IClienteCommandRepository con las Application de django-oauth-toolkit (módulos 90 y 119)
 from django.db import IntegrityError, transaction
 from oauth2_provider.generators import generate_client_secret
 from oauth2_provider.models import get_application_model
@@ -26,6 +26,9 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
 
     def crear(self, cliente: ClienteNuevo) -> Credenciales:
         secreto = generate_client_secret() if cliente.tipo.confidencial else ""
+        # Módulo 119: con claves (private_key_jwt), un secreto que no se enseña y que el servidor no acepta
+        # (ValidadorGastos.authenticate_client): DOT pide uno a un confidencial, pero este cliente no lo tiene
+        visible = "" if cliente.con_claves else secreto
         aplicacion = Application(
             name=cliente.nombre,
             client_type=Application.CLIENT_CONFIDENTIAL if cliente.tipo.confidencial else Application.CLIENT_PUBLIC,
@@ -49,6 +52,10 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
         except IntegrityError as e:
             raise ClienteYaExisteException() from e
         ClienteOAuthModel.objects.create(
-            aplicacion=aplicacion, tipo=TipoCliente(cliente.tipo).value, scopes=sorted(cliente.scopes)
+            aplicacion=aplicacion,
+            tipo=TipoCliente(cliente.tipo).value,
+            scopes=sorted(cliente.scopes),
+            audiencias={a: sorted(s) for a, s in cliente.audiencias.items()},
+            jwks=cliente.jwks,
         )
-        return Credenciales(client_id=aplicacion.client_id, client_secret=secreto or None)
+        return Credenciales(client_id=aplicacion.client_id, client_secret=visible or None)
```

**DOT pide un secreto a todo cliente confidencial**, así que el repositorio lo genera igual, pero **no lo enseña** (`visible`) y el validador lo rechaza (§2.6): un cliente con claves solo entra con una aserción.

Y la excepción para cuando una operación sobre un cliente nombra un `client_id` que no está registrado (un 404, como toda `NoEncontradoException` del 87). En esta sección nadie la lanza todavía: la lanzará el repositorio al cambiar las claves de un cliente (ejercicio 2) y al darle su política de *token exchange* (123):

```python
# oauth/domain/exceptions/cliente_no_encontrado_exception.py (módulo 119)
from core.domain.exceptions.no_encontrado_exception import NoEncontradoException


class ClienteNoEncontradoException(NoEncontradoException):
    mensaje = "No hay ningún cliente con ese client_id."
```

### 2.4 `crear_cliente_oauth --audiencia --jwks`

El comando del 90 admite las audiencias (una por servicio, con sus *scopes*) y el archivo con las claves públicas:

```diff
diff --git a/backend/oauth/management/commands/crear_cliente_oauth.py b/backend/oauth/management/commands/crear_cliente_oauth.py
index fdf1715..bd85a35 100644
--- a/backend/oauth/management/commands/crear_cliente_oauth.py
+++ b/backend/oauth/management/commands/crear_cliente_oauth.py
@@ -1,4 +1,14 @@
-# oauth/management/commands/crear_cliente_oauth.py — registrar una aplicación cliente (módulo 90)
+# oauth/management/commands/crear_cliente_oauth.py — registrar una aplicación cliente (módulos 90 y 119)
+#
+# Módulo 119, el cliente de Django para llamar a los otros servicios (sin secreto: private_key_jwt):
+#   manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json      (la privada, a GASTOS_BACKEND_CLAVE_OAUTH)
+#   manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio --client-id gastos-backend \
+#     --scopes "maquetador:maquetar estadisticas:informes" \
+#     --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
+#     --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks gastos-backend.jwks.json
+import json
+import sys
+
 from django.core.management import BaseCommand, CommandError
 
 from core.domain.exceptions.dominio_exception import DominioException
@@ -16,10 +26,29 @@ class Command(BaseCommand):
         parser.add_argument("--scopes", required=True, help='separados por espacios: "openid email gastos:leer"')
         parser.add_argument("--redirect-uri", action="append", default=[], dest="redirect_uris")
         parser.add_argument("--client-id", help="fijo (una app nativa conocida, como gastos-cli); si no, aleatorio")
+        parser.add_argument(
+            "--audiencia",
+            action="append",
+            default=[],
+            dest="audiencias",
+            metavar="URL=SCOPE[,SCOPE…]",
+            help="módulo 119, servicios: un resource que puede pedir y sus scopes (se repite por cada servicio)",
+        )
+        parser.add_argument(
+            "--jwks",
+            metavar="ARCHIVO",
+            help="módulo 119, servicios: sus claves públicas (private_key_jwt); - lee stdin",
+        )
 
-    def handle(self, nombre, tipo, scopes, redirect_uris, client_id, **opciones):
+    def handle(self, nombre, tipo, scopes, redirect_uris, client_id, audiencias, jwks, **opciones):
         entrada = RegistrarClienteInputDTO(
-            nombre, TipoCliente(tipo), frozenset(scopes.split()), tuple(redirect_uris), client_id
+            nombre,
+            TipoCliente(tipo),
+            frozenset(scopes.split()),
+            tuple(redirect_uris),
+            client_id,
+            audiencias=_audiencias(audiencias),
+            jwks=_jwks(jwks),
         )
         try:
             credenciales = container.registrar_cliente().ejecutar(entrada)
@@ -29,3 +58,23 @@ class Command(BaseCommand):
         if credenciales.client_secret:
             self.stdout.write(f"client_secret: {credenciales.client_secret}")
             self.stdout.write(self.style.WARNING("Guárdalo ahora: solo se guarda su hash y no se puede volver a ver."))
+
+
+def _audiencias(valores: list[str]) -> dict[str, frozenset[str]]:
+    audiencias = {}
+    for valor in valores:
+        url, signo, scopes = valor.partition("=")
+        if not signo or not scopes:
+            raise CommandError(f"--audiencia {valor!r}: URL=scope[,scope…]")
+        audiencias[url] = frozenset(scopes.split(","))
+    return audiencias
+
+
+def _jwks(archivo: str | None) -> dict | None:
+    if archivo is None:
+        return None
+    try:
+        texto = sys.stdin.read() if archivo == "-" else open(archivo, encoding="utf-8").read()
+        return json.loads(texto)
+    except (OSError, ValueError) as e:
+        raise CommandError(f"--jwks {archivo}: {e}") from e
```

Así se registrará `gastos-backend`. **No lo ejecutes todavía**: necesita el archivo de claves del §3.2, y los dos comandos se ejecutan juntos, una sola vez, en §13.1:

```bash
uv run python manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio --client-id gastos-backend \
  --scopes "maquetador:maquetar estadisticas:informes" \
  --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
  --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks gastos-backend.jwks.json
```

Sin `client_secret` en la salida: no lo tiene.

### 2.5 Los ajustes del AS (y los de Django como cliente)

Todo lo nuevo de `base.py` en un *diff*: `private_key_jwt` entre los métodos que anuncia el *discovery*, los dos *scopes*, el servidor propio (`OAUTH2_SERVER_CLASS`), los datos de Django como cliente (`CLIENTE_DE_SERVICIO`, del §3), la vida de los *tokens* de servicio y, al final, las audiencias del maquetador y de estadísticas y la URL de estadísticas (§5 y §7):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -340,7 +340,13 @@ OAUTH2_PROVIDER = {
         clave.replace("\\n", "\n") for clave in env.list("OIDC_RSA_PRIVATE_KEYS_INACTIVE", default=[])
     ],
     "OIDC_RESPONSE_TYPES_SUPPORTED": ["code"],  # solo authorization code: ni implicit ni hybrid
-    "OIDC_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": ["client_secret_basic", "client_secret_post", "none"],
+    # Módulo 119: private_key_jwt (RFC 7523), el de los servicios con claves (ValidadorGastos.authenticate_client)
+    "OIDC_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": [
+        "client_secret_basic",
+        "client_secret_post",
+        "private_key_jwt",
+        "none",
+    ],
     "OAUTH2_GRANT_TYPES_SUPPORTED": [
         "authorization_code",
         "refresh_token",
@@ -356,11 +362,16 @@ OAUTH2_PROVIDER = {
         "gastos:leer": _("Ver los movimientos, las cuentas y el resumen de tus hogares"),
         "gastos:escribir": _("Apuntar movimientos en tus hogares"),
         "operaciones:leer": _("Ver el estado de las colas y los procesos (solo servicios internos)"),
+        # Módulo 119: Django (gastos-backend) llamando a los otros servicios de Gastos
+        "maquetador:maquetar": _("Pedir el PDF de un informe al maquetador (solo servicios internos)"),
+        "estadisticas:informes": _("Leer el resumen del informe de un hogar en estadísticas (solo servicios internos)"),
     },
     "SCOPES_BACKEND_CLASS": "oauth.infrastructure.server.scopes_por_cliente.ScopesPorCliente",
     "OAUTH2_VALIDATOR_CLASS": "oauth.infrastructure.server.validador_gastos.ValidadorGastos",
     "ACCESS_TOKEN_GENERATOR": "oauth.infrastructure.server.generadores_de_tokens.generar_access_token",
     "REFRESH_TOKEN_GENERATOR": "oauth.infrastructure.server.generadores_de_tokens.generar_refresh_token",
+    # Módulo 119: el servidor de oauthlib (el de OIDC) con la vida de los tokens de servicio (OAUTH_TOKEN_DE_SERVICIO_…)
+    "OAUTH2_SERVER_CLASS": "oauth.infrastructure.server.servidor_gastos.ServidorGastos",
     "AUTHORIZATION_CODE_EXPIRE_SECONDS": 60,  # el code vive segundos: se canjea al momento
     "ACCESS_TOKEN_EXPIRE_SECONDS": 600,  # 10 min, como el de la SPA
     "ID_TOKEN_EXPIRE_SECONDS": 600,
@@ -386,6 +397,27 @@ OAUTH2_PROVIDER = {
     "COMPLIANT_BCP_RFC9700_PKCE_REQUIRED": True,
 }
 
+
+def cliente_de_servicio(emisor: str) -> dict:
+    """Módulo 119: Django como CLIENTE de servicio (gastos-backend) para llamar al maquetador y a estadísticas. Lo que
+    depende del emisor (e2e.py y prod.py lo cambian: lo vuelven a aplicar)."""
+    return {
+        "client_id": env("GASTOS_BACKEND_CLIENT_ID", default="gastos-backend"),
+        # La clave PRIVADA con la que firma sus aserciones (private_key_jwt). En el servidor solo está la pública. En
+        # AWS, de SSM como las demás (/gastos/<entorno>/GASTOS_BACKEND_CLAVE_OAUTH): manage.py generar_clave_de_servicio
+        "clave": env.str("GASTOS_BACKEND_CLAVE_OAUTH", multiline=True, default=""),
+        "emisor": emisor,  # el `aud` de sus aserciones: el issuer, no la URL del token endpoint (RFC 10070)
+        # Adónde pide el token: el token endpoint por la red interna (en producción, http://web:8000/api/oauth/token/)
+        "token_url": env("OAUTH_TOKEN_URL_INTERNA", default=f"{emisor}/token/"),
+    }
+
+
+CLIENTE_DE_SERVICIO = cliente_de_servicio(OAUTH_ISSUER)
+
+# Módulo 119: lo que vive un token de servicio (un JWT: el resource server no pregunta, así que no se entera de una
+# revocación; con 5 minutos, uno robado sirve poco). Los demás, ACCESS_TOKEN_EXPIRE_SECONDS
+OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS = 300
+
 # ── Social login: Gastos como cliente (Relying Party) de Google, GitHub y Apple (módulo 91) ──
 # Un proveedor aparece en el login solo si tiene client_id. Su redirect URI, la que se registra en su consola, es
 # {FRONTEND_URL}/api/v1/auth/social/<proveedor>/vuelta/ (el dominio de la app: Vercel reenvía /api/* a Django).
@@ -607,9 +639,16 @@ IMPORTACION_DIAS_CONCILIACION = 3  # un gasto manual o de ticket y la fila del b
 # sombra (ejercicio 1): los dos, y se comparan.
 INFORMES_MAQUETADOR = env("INFORMES_MAQUETADOR", default="local")
 MAQUETADOR_GRPC_DESTINO = env("MAQUETADOR_GRPC_DESTINO", default="localhost:50051")
-# El secreto que pide el maquetador (Bearer, en la metadata). Sin valor por defecto: el de desarrollo está en
-# .env.example; con grpc y sin secreto, el container no monta el adapter
-MAQUETADOR_SECRETO = env("MAQUETADOR_SECRETO", default="")
+# Módulo 119: la audiencia del maquetador, el `resource` para el que se pide su token (el `aud` que él comprueba)
+MAQUETADOR_AUDIENCIA = env("MAQUETADOR_AUDIENCIA", default="https://maquetador.gastos.internal")
+
+# ── Informes: la sección de estadísticas (módulo 119) ──
+# El servicio de estadísticas, por REST y con el token de gastos-backend (el endpoint interno, no el de la SPA). Sin URL,
+# el informe no lleva la sección; con ella y el servicio caído, la lleva como una nota («no estaban disponibles»).
+# En desarrollo, http://localhost:8100 (uvicorn en dev); en producción, por la red interna (http://estadisticas-api:8000)
+INFORMES_ESTADISTICAS_URL = env("INFORMES_ESTADISTICAS_URL", default="")
+ESTADISTICAS_AUDIENCIA = env("ESTADISTICAS_AUDIENCIA", default="https://estadisticas.gastos.internal")
+INFORMES_ESTADISTICAS_TIMEOUT = env.float("INFORMES_ESTADISTICAS_TIMEOUT", default=2.0)  # una sección, no el informe
 # Deadlines: la vista previa tiene una persona esperando (8 s en total; unos 2 para reunir los datos); el worker, no
 MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA = env.float("MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA", default=6.0)
 MAQUETADOR_GRPC_TIMEOUT = env.float("MAQUETADOR_GRPC_TIMEOUT", default=60.0)
```

- **`cliente_de_servicio(emisor)` es una función** porque depende del *issuer*, y `e2e.py` y `prod.py` cambian el *issuer*: lo vuelven a aplicar (§3.5).
- **`token_url`**: por defecto, `{issuer}/token/`; en producción, `OAUTH_TOKEN_URL_INTERNA` (`http://web:8000/api/oauth/token/`), por la red interna. El *issuer* (y por tanto el `aud` de la aserción y el `iss` del JWT) sigue siendo el público: es un nombre, no por dónde se llama.
- **`OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS = 300`**: los opacos siguen con `ACCESS_TOKEN_EXPIRE_SECONDS` (600).

Los dos *scopes* salen también en el esquema OpenAPI (en los *security schemes* de OAuth 2.0). Regenera `schema.yml`, o el paso del CI del 66 que compara el esquema con el del repositorio lo verá distinto y se pondrá en rojo:

```bash
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
```

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index 1983eae..ed659f3 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -7700,6 +7700,10 @@ components:
             gastos:escribir: Apuntar movimientos en tus hogares
             operaciones:leer: Ver el estado de las colas y los procesos (solo servicios
               internos)
+            maquetador:maquetar: Pedir el PDF de un informe al maquetador (solo servicios
+              internos)
+            estadisticas:informes: Leer el resumen del informe de un hogar en estadísticas
+              (solo servicios internos)
         clientCredentials:
           tokenUrl: /api/oauth/token/
           scopes:
@@ -7710,3 +7714,7 @@ components:
             gastos:escribir: Apuntar movimientos en tus hogares
             operaciones:leer: Ver el estado de las colas y los procesos (solo servicios
               internos)
+            maquetador:maquetar: Pedir el PDF de un informe al maquetador (solo servicios
+              internos)
+            estadisticas:informes: Leer el resumen del informe de un hogar en estadísticas
+              (solo servicios internos)
```

### 2.6 El `resource`, decidido antes de generar el *token*

`ValidadorGastos` (el `OAUTH2_VALIDATOR_CLASS` del 90) gana dos responsabilidades: decidir la audiencia de un *token* de servicio y autenticar con `private_key_jwt`.

```diff
diff --git a/backend/oauth/infrastructure/server/validador_gastos.py b/backend/oauth/infrastructure/server/validador_gastos.py
index f38aa67..3051a68 100644
--- a/backend/oauth/infrastructure/server/validador_gastos.py
+++ b/backend/oauth/infrastructure/server/validador_gastos.py
@@ -1,22 +1,95 @@
 # oauth/infrastructure/server/validador_gastos.py — las reglas de Gastos dentro de oauthlib (OAUTH2_VALIDATOR_CLASS,
 # módulos 90 y 92): sin scopes por defecto, cuentas desactivadas fuera, claims del usuario y, desde el 92, amr, acr y
-# auth_time de la autenticación real; desde el 104, ningún recurso (RFC 8707) que no se concediera
+# auth_time de la autenticación real; desde el 104, ningún recurso (RFC 8707) que no se concediera; desde el 119, la
+# audiencia de los tokens de servicio y private_key_jwt
 import hashlib
+import logging
 from datetime import UTC, datetime
 
-from oauth2_provider.models import get_grant_model
+from oauth2_provider.models import AbstractApplication, get_grant_model
 from oauth2_provider.oauth2_validators import OAuth2Validator
+from oauth2_provider.settings import oauth2_settings
 from oauthlib.oauth2.rfc6749 import errors
 
+from oauth.domain.services.audiencias import canonica
 from oauth.infrastructure.database.models.autenticacion_de_concesion_model import (
     AutenticacionDeConcesion as AutenticacionDeConcesionModel,
 )
+from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth as ClienteOAuthModel
+from oauth.infrastructure.server import asercion_de_cliente
+
+logger = logging.getLogger(__name__)
 
 
 class ValidadorGastos(OAuth2Validator):
     def validate_scopes(self, client_id, scopes, client, request, *args, **kwargs):
         # Sin `scope` no hay token (RFC 6749 §3.3 permite fallar con invalid_scope): un token "para nada" no sirve
-        return bool(scopes) and super().validate_scopes(client_id, scopes, client, request, *args, **kwargs)
+        if not scopes or not super().validate_scopes(client_id, scopes, client, request, *args, **kwargs):
+            return False
+        if request.grant_type == "client_credentials":
+            return self._audiencia_de_servicio(request, client, scopes)
+        return True
+
+    # ── Módulo 119: el token de un servicio para OTRO servicio (un JWT con `aud`) ──
+    def _audiencia_de_servicio(self, request, client, scopes) -> bool:
+        """El `resource` que pide un cliente de servicio, validado y normalizado AQUÍ, antes de generar el token.
+
+        🔎 oauthlib llama al generador del token (BearerToken.create_token) antes de que DOT guarde el token, y DOT
+        normaliza `request.resource` al guardarlo (_save_bearer_token → _check_and_set_request_resource). Dentro del
+        generador, `resource` sería todavía el texto crudo del cuerpo (y, si se repite, oauthlib se queda con el
+        último). Por eso la audiencia se decide en validate_scopes, que oauthlib llama antes (validate_token_request).
+
+        Un cliente sin audiencias (el monitor) no puede pedir `resource`: sus tokens son para la API de Django. Uno con
+        audiencias, una y solo una de las suyas, y para ella solo sus scopes."""
+        cliente = ClienteOAuthModel.objects.filter(aplicacion=client).first()
+        audiencias = (cliente.audiencias if cliente else None) or {}
+        self._check_and_set_request_resource(request)  # el de DOT: la lista, y cada una una URI absoluta con host
+        pedidos = request.resource
+        if not audiencias:
+            if pedidos:
+                raise _invalid_target(request, "Este cliente no pide tokens para otros servicios.")
+            return True
+        if len(pedidos) != 1:
+            raise _invalid_target(request, "Un token por audiencia: pide un solo resource.")
+        audiencia = canonica(pedidos[0])
+        if audiencia not in audiencias:
+            raise _invalid_target(request, "Este cliente no puede pedir tokens para ese resource.")
+        if not set(scopes) <= set(audiencias[audiencia]):
+            return False  # invalid_scope: un scope suyo, pero de otro servicio
+        request.resource = [audiencia]  # la que se guarda en el AccessToken (DOT la vuelve a validar, ya como lista)
+        request.audiencia_de_servicio = audiencia  # la que leen el generador (el `aud`) y ServidorGastos (la vida)
+        return True
+
+    def authenticate_client(self, request, *args, **kwargs):
+        """Módulo 119: private_key_jwt (RFC 7523) además de los secretos de DOT (Basic y en el cuerpo).
+
+        Un cliente con claves registradas solo entra con una aserción: si alguien consiguiera su secreto (que existe
+        en la base de datos porque DOT lo pide a un confidencial, pero no se ha enseñado nunca), tampoco valdría."""
+        tipo = getattr(request, "client_assertion_type", None)
+        asercion = getattr(request, "client_assertion", None)
+        if tipo is not None or asercion is not None:
+            return self._autenticar_con_asercion(request, tipo, asercion)
+        if not super().authenticate_client(request, *args, **kwargs):
+            return False
+        if _jwks(request.client.client_id) is not None:
+            logger.info("Cliente %s: tiene claves (private_key_jwt) y ha venido con secreto", request.client.client_id)
+            return False
+        return True
+
+    def _autenticar_con_asercion(self, request, tipo, asercion) -> bool:
+        if tipo != asercion_de_cliente.TIPO or not asercion:  # (repetidas, ni llegan aquí: TokenView)
+            return False
+        try:
+            client_id = asercion_de_cliente.verificar(
+                asercion, emisor=oauth2_settings.OIDC_ISS_ENDPOINT, client_id=request.client_id, claves_de=_jwks
+            )
+        except asercion_de_cliente.AsercionNoValida as e:
+            # Al log, no al cliente (oauthlib responde invalid_client sin más): a quien prueba, no se le dice qué falla
+            logger.info("Aserción de cliente rechazada (%s): %s", request.client_id or "sin client_id", e.motivo)
+            return False
+        if self._load_application(client_id, request) is None:
+            return False
+        return request.client.client_type == AbstractApplication.CLIENT_CONFIDENTIAL
 
     def validate_refresh_token(self, refresh_token, client, request, *args, **kwargs):
         valido = super().validate_refresh_token(refresh_token, client, request, *args, **kwargs)
@@ -100,5 +173,14 @@ class ValidadorGastos(OAuth2Validator):
         return claims, caduca
 
 
+def _jwks(client_id: str) -> dict | None:
+    """Las claves públicas registradas de un cliente (ClienteOAuth.jwks); None si no tiene."""
+    return ClienteOAuthModel.objects.filter(aplicacion__client_id=client_id).values_list("jwks", flat=True).first()
+
+
+def _invalid_target(request, descripcion: str) -> errors.CustomOAuth2Error:
+    return errors.CustomOAuth2Error(error="invalid_target", description=descripcion, request=request)
+
+
 def _hash(code: str) -> str:
     return hashlib.sha256(code.encode()).hexdigest()  # como los tokens: el code, ni siquiera mientras vive
```

**El orden, que condiciona todo.** Para un *client credentials*, oauthlib hace `validate_token_request` (que llama a `validate_scopes`), después `BearerToken.create_token` (que llama al **generador** del *token*) y, al final, DOT guarda el *token* (`_save_bearer_token`), que es donde DOT normaliza `request.resource`. Si el generador leyera `request.resource`, vería el texto crudo del cuerpo (y si viniera repetido, el último). Por eso la audiencia se decide en **`validate_scopes`**, antes:

- **`_check_and_set_request_resource`** es el de DOT: convierte `resource` en una lista y comprueba que cada valor es una URI absoluta con *host* (por eso un `urn:` no pasa).
- **Un cliente sin audiencias** (el monitor del 90) no puede pedir `resource`: sus *tokens* son para la API de Django y siguen siendo opacos.
- **Uno con audiencias**, una y solo una de las suyas (`invalid_target`, el error de RFC 8707, si no), en forma canónica, y con *scopes* de esa audiencia (`invalid_scope` si pide uno suyo pero de otro servicio).
- **Deja dos cosas en la *request***: `request.resource = [audiencia]` (lo que DOT guardará en el `AccessToken`) y `request.audiencia_de_servicio` (lo que leen el generador, para el `aud`, y el servidor, para la vida).

**`authenticate_client`**: si la petición trae `client_assertion` o `client_assertion_type`, solo vale la aserción (§2.8); si no, el de DOT (secreto en Basic o en el cuerpo), **salvo** que el cliente tenga claves registradas: entonces, aunque alguien tuviera su secreto, no entra. El motivo de un rechazo va al *log*; a quien llama, `invalid_client` sin más.

### 2.7 El JWT y su vida

El generador del 90 (`ACCESS_TOKEN_GENERATOR`) elige: un JWT si la *request* trae una audiencia de servicio, el opaco `gst_at_…` si no.

```diff
diff --git a/backend/oauth/infrastructure/server/generadores_de_tokens.py b/backend/oauth/infrastructure/server/generadores_de_tokens.py
index f24fb2f..f65f2fa 100644
--- a/backend/oauth/infrastructure/server/generadores_de_tokens.py
+++ b/backend/oauth/infrastructure/server/generadores_de_tokens.py
@@ -1,4 +1,5 @@
-# oauth/infrastructure/server/generadores_de_tokens.py — los tokens que emite el servidor: opacos y con prefijo (módulo 90)
+# oauth/infrastructure/server/generadores_de_tokens.py — los tokens que emite el servidor: opacos y con prefijo (módulo 90);
+# desde el 119, un JWT para los servicios que llaman a otro servicio (tokens_de_servicio.py)
 #
 # django-oauth-toolkit (DOT) implementa los endpoints (authorize, token, revoke, userinfo, discovery, JWKS) sobre
 # oauthlib. Lo que es de Gastos se enchufa en sus ajustes (OAUTH2_PROVIDER en config/settings/base.py), y vive en
@@ -6,8 +7,11 @@
 #   SCOPES_BACKEND_CLASS    ScopesPorCliente: cada cliente, solo los scopes con los que se registró.
 #   OAUTH2_VALIDATOR_CLASS  ValidadorGastos: sin scopes por defecto, cuentas desactivadas fuera, claims del usuario.
 #   ACCESS/REFRESH_TOKEN_GENERATOR  tokens opacos con prefijo (gst_at_, gst_rt_): este archivo.
+#   OAUTH2_SERVER_CLASS     ServidorGastos (119): 5 minutos de vida para los tokens de servicio.
 import secrets
 
+from oauth.infrastructure.server import tokens_de_servicio
+
 # Un prefijo dice qué es un token sin consultar nada: los escáneres de secretos (GitHub secret scanning, gitleaks) lo
 # reconocen si se filtra en un repositorio o un log, y la API sabe a qué autenticación pasárselo
 # (api/authentication/autenticacion_oauth.py).
@@ -15,6 +19,11 @@ PREFIJO_ACCESS, PREFIJO_REFRESH = "gst_at_", "gst_rt_"
 
 
 def generar_access_token(request) -> str:
+    # Módulo 119: un cliente de servicio que pide un `resource` suyo recibe un JWT para ese servicio. La audiencia ya
+    # viene validada y normalizada: oauthlib llama al generador ANTES de que DOT normalice `resource` al guardar el
+    # token (_save_bearer_token), así que ValidadorGastos.validate_scopes lo hace antes (y un test fija ese orden)
+    if getattr(request, "audiencia_de_servicio", None):
+        return tokens_de_servicio.firmar(request)
     return PREFIJO_ACCESS + secrets.token_urlsafe(32)  # 256 bits aleatorios: no se puede adivinar
 
 
```

```python
# oauth/infrastructure/server/tokens_de_servicio.py — el access token de un servicio: un JWT (RFC 9068) (módulo 119)
#
# Para los resource servers que NO son Django (el maquetador, estadísticas): lo comprueban en local, con la clave
# pública del JWKS del servidor, sin preguntar a nadie. Los demás tokens siguen siendo opacos (gst_at_…): la API de
# Django los busca en su propia base de datos. El formato depende de quién lo va a leer, como en Auth0 o Keycloak.
#
# Se firma con la clave de los ID tokens (OIDC_RSA_PRIVATE_KEY, con su rotación del módulo 90) y se publica en el mismo
# JWKS. Lo que impide confundir un ID token con un access token es la cabecera `typ: at+jwt` (RFC 9068 §2.1), que el
# resource server exige (§4).
import time
import uuid
from functools import lru_cache

import jwt
from oauth2_provider.settings import oauth2_settings
from oauth2_provider.utils import jwk_from_pem

TYP = "at+jwt"


@lru_cache(maxsize=4)
def _kid(pem: str) -> str:
    return jwk_from_pem(pem).thumbprint()  # el mismo kid que publica el JWKS de DOT (RFC 7638)


def firmar(request) -> str:
    """El JWT para `request.audiencia_de_servicio`, ya validada y normalizada (ValidadorGastos.validate_scopes)."""
    pem = oauth2_settings.OIDC_RSA_PRIVATE_KEY
    ahora = int(time.time())
    cliente = request.client.client_id
    claims = {  # RFC 9068 §2.2
        "iss": oauth2_settings.OIDC_ISS_ENDPOINT,  # el issuer público, aunque el token se pida por la red interna
        "sub": cliente,  # sin usuario: el sujeto es el propio cliente
        "client_id": cliente,
        "aud": request.audiencia_de_servicio,  # UNA: un token por audiencia, que no sirve en otro servicio
        "scope": " ".join(request.scopes),
        "iat": ahora,
        "exp": ahora + request.expires_in,  # la vida que ha decidido el servidor (ServidorGastos): 300 s
        "jti": uuid.uuid4().hex,  # para los logs y, si un servicio quiere, para no aceptarlo dos veces
    }
    return jwt.encode(claims, pem, algorithm="RS256", headers={"typ": TYP, "kid": _kid(pem)})
```

- **El `kid` es la huella RFC 7638 de la clave de OIDC**, calculada como la calcula DOT para su JWKS: el destino encuentra la clave por ese `kid` (hay un test que lo compara).
- **`exp = iat + request.expires_in`**: la vida la ha decidido el servidor antes de llamar al generador, así que el `exp` del JWT, el `expires_in` de la respuesta y la caducidad de la fila de `AccessToken` coinciden.
- **El JWT se guarda en `AccessToken` como cualquier *token*** (Gastos guarda solo su *hash*, desde el 90), con `resource = [aud]`. Por eso el AS puede revocarlo (aunque quien lo valida en local no se entera hasta que caduca) y, con introspección (ejercicio 1), se puede preguntar por él.

La vida, en una subclase del servidor de oauthlib (el de OpenID Connect, el que DOT usa con `OIDC_ENABLED`):

```python
# oauth/infrastructure/server/servidor_gastos.py — el servidor de oauthlib con lo que Gastos cambia (módulo 119)
#
# OAUTH2_SERVER_CLASS: el de OpenID Connect de oauthlib (el que DOT usa con OIDC_ENABLED), con una vida distinta para
# los tokens de servicio. oauthlib la pide ANTES de generar el token (BearerToken.create_token: `expires_in` →
# `token_generator`), así que el JWT y la fila de AccessToken caducan a la vez.
from django.conf import settings
from oauthlib.openid import Server


class ServidorGastos(Server):
    def __init__(self, request_validator, token_expires_in=None, *args, **kwargs):
        def vida(request) -> int:
            # Los de servicio (un JWT cuya revocación no ve nadie: el resource server no pregunta), 5 minutos; los opacos,
            # los de siempre (ACCESS_TOKEN_EXPIRE_SECONDS)
            if getattr(request, "audiencia_de_servicio", None):
                return settings.OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS
            return token_expires_in(request) if callable(token_expires_in) else token_expires_in

        super().__init__(request_validator, vida, *args, **kwargs)
```

### 2.8 `private_key_jwt`: la aserción

```python
# oauth/infrastructure/server/asercion_de_cliente.py — private_key_jwt: el cliente se autentica con un JWT que firma
# con SU clave privada (RFC 7523 §2.2 y §3, con lo que añade el RFC 10070, que lo actualiza) (módulo 119)
#
# django-oauth-toolkit 3.4.1 no lo trae (está en el «Unreleased» de su changelog) y oauthlib 4.0 solo tiene el lado
# del cliente: ValidadorGastos.authenticate_client llama a esto. Cuando una versión de DOT lo incluya, se cambia por el
# suyo. Cada regla tiene su test de ataque (oauth/tests/infrastructure/web/test_private_key_jwt.py).
#
# Lo que viaja ya no es un secreto que vale hasta que se rota: es una aserción que caduca en segundos, que no se puede
# usar dos veces (`jti`) y que solo vale para este servidor (`aud` = su issuer). El servidor guarda solo la clave
# PÚBLICA: quien lea su base de datos no puede hacerse pasar por el cliente.
import hashlib
import time
from collections.abc import Callable

import jwt
from django.core.cache import cache

TIPO = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"  # client_assertion_type (RFC 7523 §2.2)
TYP = "client-authentication+jwt"  # RFC 10070: el tipo explícito (SHOULD), para no confundirla con otro JWT
ALGORITMOS = ("RS256", "ES256")  # lista blanca: nunca el que diga la cabecera (ni "none", ni HS256 con la pública)
VIDA_MAXIMA = 60  # segundos: una aserción es para el momento, no para guardarla
MARGEN = 5  # segundos de diferencia de reloj que se toleran entre las dos máquinas


class AsercionNoValida(Exception):  # noqa: N818 — el nombre dice lo que es; el motivo va a los logs, no al cliente
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def verificar(
    asercion: str,
    *,
    emisor: str,
    client_id: str | None,
    claves_de: Callable[[str], dict | None],
    ahora: float | None = None,
) -> str:
    """El client_id de la aserción, si vale. `claves_de(client_id)`: su JWKS registrado (None si no tiene).

    AsercionNoValida con el motivo si no: la firma, el `aud`, la vida, el `jti` repetido…"""
    ahora = time.time() if ahora is None else ahora
    try:
        cabecera = jwt.get_unverified_header(asercion)
        sin_verificar = jwt.decode(asercion, options={"verify_signature": False})
    except jwt.PyJWTError:
        raise AsercionNoValida("no es un JWT") from None
    if cabecera.get("typ") not in (None, "JWT", TYP):  # un at+jwt (o cualquier otro tipo) no es una aserción
        raise AsercionNoValida(f"typ {cabecera.get('typ')!r}")
    if (alg := cabecera.get("alg")) not in ALGORITMOS:
        raise AsercionNoValida(f"alg {alg!r}")
    iss, sub = sin_verificar.get("iss"), sin_verificar.get("sub")
    if not isinstance(iss, str) or not iss or sub != iss:  # §3: iss y sub son el client_id
        raise AsercionNoValida("iss y sub tienen que ser el client_id")
    if client_id is not None and client_id != iss:  # si además manda client_id, el mismo
        raise AsercionNoValida("client_id distinto de iss")

    clave = _clave(claves_de(iss), cabecera.get("kid"), alg)
    try:
        claims = jwt.decode(
            asercion,
            clave,
            algorithms=[alg],
            options={"require": ["iss", "sub", "aud", "exp", "jti"], "verify_aud": False},
            leeway=MARGEN,
        )
    except jwt.ExpiredSignatureError:
        raise AsercionNoValida("caducada") from None
    except jwt.PyJWTError as e:
        raise AsercionNoValida(f"firma o claims: {e}") from None

    # RFC 10070 §4: `aud` es el issuer del servidor, como ÚNICO valor. No la URL del token endpoint (el RFC 7523 la
    # dejaba usar; el 10070 la prohíbe): el cliente la lee de los metadatos, y un servidor malicioso puede anunciar como
    # suyo el token endpoint de otro, recibir una aserción con ese `aud` y presentarla allí (audience injection)
    aud = claims["aud"]
    if isinstance(aud, list):
        aud = aud[0] if len(aud) == 1 else None
    if aud != emisor:
        token_endpoint = aud is not None and str(aud).rstrip("/") == f"{emisor}/token"
        raise AsercionNoValida("aud es el token endpoint, no el issuer" if token_endpoint else f"aud {claims['aud']!r}")
    if claims["exp"] - ahora > VIDA_MAXIMA + MARGEN or claims["exp"] - claims.get("iat", ahora) > VIDA_MAXIMA:
        raise AsercionNoValida("vive más de 60 s")
    jti = claims["jti"]
    if not isinstance(jti, str) or not jti:
        raise AsercionNoValida("sin jti")
    # Un solo uso: el jti se guarda hasta que la aserción caduca (después, ya no vale por `exp`). cache.add es atómico
    # en Redis: de dos peticiones a la vez con la misma aserción, solo una entra
    clave_jti = f"oauth:jti:{hashlib.sha256(f'{iss}:{jti}'.encode()).hexdigest()}"
    if not cache.add(clave_jti, 1, timeout=max(1, int(claims["exp"] - ahora) + MARGEN)):
        raise AsercionNoValida("jti repetido")
    return iss


def _clave(jwks: dict | None, kid: str | None, alg: str):
    """La clave pública del kid de la cabecera, de entre las registradas. Sin kid, solo si hay una."""
    claves = (jwks or {}).get("keys") or []
    if kid is not None:
        claves = [c for c in claves if c.get("kid") == kid]
    if len(claves) != 1:
        raise AsercionNoValida("clave no registrada")
    try:
        return jwt.PyJWK(claves[0], algorithm=alg).key  # una clave RSA no vale con ES256 (ni al revés)
    except jwt.PyJWTError:
        raise AsercionNoValida("la clave no es de ese algoritmo") from None
```

Las reglas, en el orden en que se comprueban (cada una con su test de ataque, §10.1):

- **Antes de la firma, solo lo que no cuesta**: que sea un JWT, el `typ` (ausente, `JWT` o `client-authentication+jwt`; un `at+jwt` es un *access token*, no una aserción), el `alg` de la lista blanca e `iss` = `sub` (y el `client_id` del cuerpo, si viene, el mismo). Leer los *claims* sin verificar está bien **solo** para saber qué clave buscar: no se decide nada con ellos.
- **La clave, por `kid`, de entre las registradas**; sin `kid`, solo si el cliente tiene una. `PyJWK(…, algorithm=alg)` impide usar una clave RSA con `ES256`.
- **La firma y los *claims* obligatorios** (`iss`, `sub`, `aud`, `exp`, `jti`), con 5 s de margen de reloj entre las dos máquinas.
- **El `aud`**: el *issuer*, como único valor. La URL del *token endpoint* (con o sin barra) se rechaza con su propio motivo en el *log*, para que se entienda al depurar.
- **La vida**: `exp` como mucho 60 s por delante (más el margen), y `exp − iat` ≤ 60.
- **El `jti`, de un solo uso**: `cache.add` guarda la clave solo si no existía, y en Redis es atómico. Se guarda el *hash* de `iss:jti`, hasta que la aserción caduca.

### 2.9 Parámetros repetidos y el *discovery*

DOT lee el cuerpo de la petición con un diccionario: de un parámetro repetido se queda con el último (salvo `resource`, que RFC 8707 deja repetir). oauthlib nunca vería que había dos aserciones. RFC 6749 §3.2 lo prohíbe, así que el *token endpoint* lo rechaza antes:

```diff
diff --git a/backend/oauth/infrastructure/web/views/token_view.py b/backend/oauth/infrastructure/web/views/token_view.py
--- a/backend/oauth/infrastructure/web/views/token_view.py
+++ b/backend/oauth/infrastructure/web/views/token_view.py
@@ -1,11 +1,19 @@
 # oauth/infrastructure/web/views/token_view.py — el token endpoint, con los errores de RFC 8707 en JSON (módulo 104)
+# y, desde el 119, sin parámetros de autenticación repetidos
+from django.http import JsonResponse
 from oauth2_provider import views as dot
 
+REPETIBLES_NO = ("client_assertion", "client_assertion_type", "client_id", "client_secret", "grant_type", "scope")
+
 
 class TokenView(dot.TokenView):
-    """El token endpoint de DOT; cambia solo el Content-Type de algunos errores."""
+    """El token endpoint de DOT; rechaza los parámetros repetidos y cambia el Content-Type de algunos errores."""
 
     def post(self, request, *args, **kwargs):
+        # Módulo 119: RFC 6749 §3.2, un parámetro no se repite. DOT se queda con el último (salvo `resource`, que
+        # RFC 8707 deja repetir): sin esto, oauthlib nunca vería que el cuerpo traía dos aserciones
+        if any(len(request.POST.getlist(p)) > 1 for p in REPETIBLES_NO):
+            return JsonResponse({"error": "invalid_request", "error_description": "Un parámetro repetido."}, status=400)
         respuesta = super().post(request, *args, **kwargs)
         # Un error que oauthlib lanza al guardar el token (invalid_target, RFC 8707: un recurso que no se concedió)
         # sale con el cuerpo en JSON pero sin su Content-Type, y RFC 6749 §5.2 lo pide
```

Y el *discovery* (`/.well-known/openid-configuration`) anuncia con qué algoritmos puede firmar un cliente su aserción (RFC 8414 §2):

```diff
diff --git a/backend/oauth/infrastructure/web/views/descubrimiento_view.py b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
--- a/backend/oauth/infrastructure/web/views/descubrimiento_view.py
+++ b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
@@ -1,8 +1,9 @@
-# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulos 90 y 92)
+# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulos 90, 92 y 119)
 import json
 
 from oauth2_provider.views import ConnectDiscoveryInfoView
 
+from oauth.infrastructure.server.asercion_de_cliente import ALGORITMOS
 from usuarios.domain.services.factores import ACR_MULTIFACTOR, ACR_UN_FACTOR
 
 
@@ -23,5 +24,7 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
         datos["acr_values_supported"] = [ACR_UN_FACTOR, ACR_MULTIFACTOR]
         datos["claims_supported"] = sorted({*datos.get("claims_supported", []), "amr", "acr", "auth_time"})
         datos["revocation_endpoint"] = self._get_endpoint_url(request, "revoke-token", required=True)
+        # Módulo 119: con qué algoritmos puede firmar un cliente su aserción (private_key_jwt, RFC 8414 §2)
+        datos["token_endpoint_auth_signing_alg_values_supported"] = list(ALGORITMOS)
         respuesta.content = json.dumps(datos)
         return respuesta
```

### 2.10 Los tests del AS

Una ayuda para los tests: registrar `gastos-backend` con una clave nueva, firmar aserciones (con lo que cada test quiera cambiar) y pedir el *token* al *endpoint* de verdad.

```python
# backend/oauth/tests/infrastructure/servicio.py
"""Un cliente de servicio con claves (private_key_jwt) y sus aserciones, para los tests (módulo 119)."""

import json
import time
import uuid

import jwt
from django.conf import settings
from django.test import Client
from jwcrypto import jwk

from core.infrastructure.identidad.claves_de_servicio import jwk_publica
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.tests.infrastructure.flujo import registrar

EMISOR = "http://localhost:8000/api/oauth"
TOKEN = "/api/oauth/token/"
MAQUETADOR = "https://maquetador.gastos.internal"
ESTADISTICAS = "https://estadisticas.gastos.internal"
TIPO = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"


def registrar_backend(*claves: str, client_id="gastos-backend"):
    """gastos-backend como en producción: dos audiencias, cada una con su scope, y sus claves públicas."""
    claves = claves or (settings.CLIENTE_DE_SERVICIO["clave"],)
    return registrar(
        client_id,
        tipo=TipoCliente.SERVICIO,
        scopes="maquetador:maquetar estadisticas:informes",
        redirect_uris=(),
        audiencias={MAQUETADOR: frozenset({"maquetador:maquetar"}), ESTADISTICAS: frozenset({"estadisticas:informes"})},
        jwks={"keys": [jwk_publica(c) for c in claves]},
    )


def asercion(clave: str | None = None, *, cabecera=None, alg="RS256", **claims) -> str:
    """Una aserción como la del cliente (tokens_de_servicio_oauth.py), con lo que cada test quiera cambiar."""
    clave = clave or settings.CLIENTE_DE_SERVICIO["clave"]
    ahora = int(time.time())
    base = {"iss": "gastos-backend", "sub": "gastos-backend", "aud": EMISOR, "iat": ahora, "exp": ahora + 60}
    base |= {"jti": uuid.uuid4().hex} | claims
    base = {k: v for k, v in base.items() if v is not None}
    kid = jwk.JWK.from_pem(clave.encode()).thumbprint()
    return jwt.encode(
        base, clave, algorithm=alg, headers={"typ": "client-authentication+jwt", "kid": kid} | (cabecera or {})
    )


def pedir(asercion_: str | None = None, *, resource=MAQUETADOR, scope="maquetador:maquetar", **extra):
    datos = {"grant_type": "client_credentials", "scope": scope, "client_assertion_type": TIPO}
    datos["client_assertion"] = asercion_ if asercion_ is not None else asercion()
    if resource is not None:
        datos["resource"] = resource
    datos = {k: v for k, v in (datos | extra).items() if v is not None}
    return Client().post(TOKEN, datos)


def jwks_del_servidor() -> dict:
    return json.loads(Client().get("/api/oauth/.well-known/jwks.json").content)
```

```diff
diff --git a/backend/oauth/tests/infrastructure/flujo.py b/backend/oauth/tests/infrastructure/flujo.py
index 2fd8f54..803f69e 100644
--- a/backend/oauth/tests/infrastructure/flujo.py
+++ b/backend/oauth/tests/infrastructure/flujo.py
@@ -22,10 +22,16 @@ SCOPES_CLI = "openid email profile gastos:leer gastos:escribir"
 
 
 def registrar(
-    client_id="gastos-cli", tipo=TipoCliente.NATIVA, scopes=SCOPES_CLI, redirect_uris=(REDIRECT,), nombre=None
+    client_id="gastos-cli",
+    tipo=TipoCliente.NATIVA,
+    scopes=SCOPES_CLI,
+    redirect_uris=(REDIRECT,),
+    nombre=None,
+    audiencias=None,  # módulo 119: los de servicio (servicio.py)
+    jwks=None,
 ):
     cmd = RegistrarClienteInputDTO(
-        nombre or client_id, tipo, frozenset(scopes.split()), tuple(redirect_uris), client_id
+        nombre or client_id, tipo, frozenset(scopes.split()), tuple(redirect_uris), client_id, audiencias or {}, jwks
     )
     return container.registrar_cliente().ejecutar(cmd)
 
```

Lo que emite el AS: el JWT con todos sus *claims*, la fila de `AccessToken`, cada audiencia con su *scope*, el **orden** (un espía en el generador ve ya la audiencia canónica cuando el cuerpo traía `HTTPS://Maquetador.Gastos.Internal:443/`), los `invalid_target` sin generar ni guardar nada, el `urn:`, el monitor que sigue con su opaco, el *discovery* y el `kid`:

```python
# backend/oauth/tests/infrastructure/web/test_tokens_de_servicio.py
"""Los tokens de servicio (módulo 119): un JWT (RFC 9068) para UNA audiencia, solo para los clientes de servicio que
piden un `resource` suyo, y el orden en que se valida ese `resource`."""

import base64
from datetime import timedelta

import jwt
import pytest
from django.test import Client
from django.utils import timezone
from oauth2_provider.models import AccessToken

from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.infrastructure.server import tokens_de_servicio
from oauth.tests.infrastructure.flujo import registrar
from oauth.tests.infrastructure.servicio import (
    EMISOR,
    ESTADISTICAS,
    MAQUETADOR,
    asercion,
    jwks_del_servidor,
    pedir,
    registrar_backend,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def backend():
    return registrar_backend()


def leer(token, audiencia=MAQUETADOR):
    """Lo que hace el resource server (RFC 9068 §4): typ, firma con el JWKS, iss, aud y exp."""
    cabecera = jwt.get_unverified_header(token)
    assert cabecera["typ"] == "at+jwt"
    clave = next(k for k in jwks_del_servidor()["keys"] if k["kid"] == cabecera["kid"])
    return jwt.decode(token, jwt.PyJWK(clave).key, algorithms=["RS256"], audience=audiencia, issuer=EMISOR)


def test_un_jwt_para_el_maquetador(time_machine):
    r = pedir()
    assert r.status_code == 200, r.content
    cuerpo = r.json()
    assert cuerpo["expires_in"] == 300 and cuerpo["token_type"] == "Bearer" and "refresh_token" not in cuerpo
    claims = leer(cuerpo["access_token"])
    assert claims | {"iat": 0, "exp": 0, "jti": ""} == {
        "iss": EMISOR,
        "sub": "gastos-backend",
        "client_id": "gastos-backend",
        "aud": MAQUETADOR,
        "scope": "maquetador:maquetar",
        "iat": 0,
        "exp": 0,
        "jti": "",
    }
    assert claims["exp"] - claims["iat"] == 300 and len(claims["jti"]) == 32


def test_el_jwt_se_guarda_como_cualquier_token_con_su_hash_su_audiencia_y_su_vida():
    antes = timezone.now()
    token = pedir().json()["access_token"]
    fila = AccessToken.objects.get()
    assert fila.token != token and fila.application.client_id == "gastos-backend" and fila.user is None
    assert fila.resource == [MAQUETADOR]
    assert antes + timedelta(seconds=295) < fila.expires < timezone.now() + timedelta(seconds=305)


def test_cada_audiencia_con_su_scope():
    assert leer(pedir(resource=ESTADISTICAS, scope="estadisticas:informes").json()["access_token"], ESTADISTICAS)
    r = pedir(resource=ESTADISTICAS, scope="maquetador:maquetar")  # un scope suyo, pero de otro servicio
    assert r.status_code == 400 and r.json()["error"] == "invalid_scope"


def test_el_resource_se_normaliza_antes_de_generar_el_token(monkeypatch):
    """🔎 oauthlib llama al generador ANTES de que DOT normalice `resource` (al guardar el token). Si la audiencia se
    decidiera dentro del generador, vería el texto crudo del cuerpo; este test fija que llega ya validada."""
    vistos = []
    firmar = tokens_de_servicio.firmar

    def espiar(request):
        vistos.append((request.resource, request.audiencia_de_servicio))
        return firmar(request)

    monkeypatch.setattr(tokens_de_servicio, "firmar", espiar)
    token = pedir(resource="HTTPS://Maquetador.Gastos.Internal:443/").json()["access_token"]

    assert vistos == [([MAQUETADOR], MAQUETADOR)]
    assert leer(token)["aud"] == MAQUETADOR


@pytest.mark.parametrize(
    "resource, motivo",
    [
        (None, "sin resource"),
        ([MAQUETADOR, ESTADISTICAS], "dos"),
        ("https://otro.gastos.internal", "no registrado"),
        ("urn:gastos:maquetador", "urn"),
        ("https://maquetador.gastos.internal#x", "con fragmento"),
    ],
    ids=["sin-resource", "dos-audiencias", "no-registrado", "urn", "fragmento"],
)
def test_un_resource_que_no_es_uno_de_los_suyos_es_invalid_target(monkeypatch, resource, motivo):
    llamado = []
    monkeypatch.setattr(tokens_de_servicio, "firmar", lambda r: llamado.append(r) or "x")
    r = pedir(resource=resource)
    assert r.status_code == 400 and r.json()["error"] == "invalid_target", motivo
    assert llamado == [] and not AccessToken.objects.exists()  # ni se genera ni se guarda


def test_urn_no_vale_como_resource_en_dot_3_4_1():
    """🔎 Comprobado: DOT exige un `resource` con esquema y host (_validate_resource_uris), así que las audiencias son
    URLs internas (https://maquetador.gastos.internal), no `urn:gastos:maquetador`."""
    r = pedir(resource="urn:gastos:maquetador")
    assert "absolute URI with a scheme and host" in r.json()["error_description"]


def test_un_cliente_sin_audiencias_sigue_recibiendo_un_token_opaco_y_no_puede_pedir_resource():
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    basic = {"HTTP_AUTHORIZATION": "Basic " + base64.b64encode(f"monitor:{monitor.client_secret}".encode()).decode()}
    datos = {"grant_type": "client_credentials", "scope": "operaciones:leer"}

    opaco = Client().post("/api/oauth/token/", datos, **basic).json()
    assert opaco["access_token"].startswith("gst_at_") and opaco["expires_in"] == 600

    r = Client().post("/api/oauth/token/", datos | {"resource": MAQUETADOR}, **basic)
    assert r.status_code == 400 and r.json()["error"] == "invalid_target"


def test_el_discovery_anuncia_private_key_jwt():
    meta = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert "private_key_jwt" in meta["token_endpoint_auth_methods_supported"]
    assert meta["token_endpoint_auth_signing_alg_values_supported"] == ["RS256", "ES256"]


def test_el_kid_del_jwt_es_el_de_la_clave_de_los_id_tokens():
    """La misma clave y el mismo JWKS que los ID tokens (decisión del 119): el `typ` es lo que los distingue."""
    cabecera = jwt.get_unverified_header(pedir().json()["access_token"])
    assert [k["kid"] for k in jwks_del_servidor()["keys"]] == [cabecera["kid"]]


def test_una_asercion_vale_aunque_no_mande_client_id():
    assert pedir(asercion()).status_code == 200
    assert pedir(asercion(), client_id="gastos-backend").status_code == 200
```

Las reglas del dominio y el comando:

```diff
diff --git a/backend/oauth/tests/domain/bo/test_cliente_nuevo.py b/backend/oauth/tests/domain/bo/test_cliente_nuevo.py
index 1c3c770..e0c5f39 100644
--- a/backend/oauth/tests/domain/bo/test_cliente_nuevo.py
+++ b/backend/oauth/tests/domain/bo/test_cliente_nuevo.py
@@ -5,7 +5,9 @@ import pytest
 from core.domain.enums.rol import Rol
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
 from oauth.domain.enums.tipo_cliente import TipoCliente
+from oauth.domain.exceptions.audiencia_no_valida_exception import AudienciaNoValidaException
 from oauth.domain.exceptions.client_id_no_valido_exception import ClientIdNoValidoException
+from oauth.domain.exceptions.jwks_no_valido_exception import JwksNoValidoException
 from oauth.domain.exceptions.nombre_obligatorio_exception import NombreObligatorioException
 from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException
 from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
@@ -94,3 +96,64 @@ def test_un_dispositivo_es_publico_sin_redirect_y_solo_pide_la_api():  # ejercic
         cliente(DISPOSITIVO, scopes=("openid", "gastos:leer"), redirect_uris=())  # el device flow no da ID tokens
     with pytest.raises(RedirectUriNoValidaException):
         cliente(DISPOSITIVO, scopes=("gastos:leer",))
+
+
+# ── Módulo 119: audiencias y claves de un cliente de servicio ──
+def servicio(**cambios):
+    datos = {
+        "nombre": "Gastos (backend)",
+        "tipo": TipoCliente.SERVICIO,
+        "scopes": frozenset({"maquetador:maquetar", "estadisticas:informes"}),
+        "audiencias": {"HTTPS://Maquetador.Gastos.Internal/": frozenset({"maquetador:maquetar"})},
+        "jwks": {"keys": [{"kty": "RSA", "kid": "a", "n": "xyz", "e": "AQAB"}]},
+    }
+    return ClienteNuevo(**(datos | cambios))
+
+
+def test_un_servicio_con_audiencias_en_forma_canonica_y_sus_claves():
+    cliente = servicio()
+    assert cliente.audiencias == {"https://maquetador.gastos.internal": frozenset({"maquetador:maquetar"})}
+    assert cliente.con_claves
+
+
+@pytest.mark.parametrize(
+    "audiencias",
+    [
+        {"urn:gastos:maquetador": frozenset({"maquetador:maquetar"})},  # sin host: DOT no lo admite como resource
+        {"https://m.internal#x": frozenset({"maquetador:maquetar"})},
+        {"https://m.internal": frozenset({"operaciones:leer"})},  # un scope que el cliente no tiene
+        {"https://m.internal": frozenset()},
+        {
+            "https://m.internal": frozenset({"maquetador:maquetar"}),
+            "https://M.internal/": frozenset({"maquetador:maquetar"}),
+        },
+    ],
+    ids=["urn", "fragmento", "scope-ajeno", "sin-scopes", "repetida"],
+)
+def test_audiencias_que_no_valen(audiencias):
+    with pytest.raises(AudienciaNoValidaException):
+        servicio(audiencias=audiencias)
+
+
+@pytest.mark.parametrize(
+    "jwks",
+    [
+        {},
+        {"keys": []},
+        {"keys": [{"kty": "RSA", "kid": "a", "n": "x", "e": "AQAB", "d": "privada"}]},  # la clave entera
+        {"keys": [{"kty": "oct", "kid": "a", "k": "secreto"}]},
+        {"keys": [{"kty": "RSA", "n": "x", "e": "AQAB"}]},  # sin kid
+        {"keys": [{"kty": "RSA", "kid": "a", "n": "x", "e": "AQAB"}, {"kty": "EC", "kid": "a"}]},  # kid repetido
+    ],
+    ids=["vacio", "sin-claves", "con-la-privada", "simetrica", "sin-kid", "kid-repetido"],
+)
+def test_jwks_que_no_valen(jwks):
+    with pytest.raises(JwksNoValidoException):
+        servicio(jwks=jwks)
+
+
+def test_solo_un_servicio_tiene_audiencias_y_claves():
+    with pytest.raises(ScopesNoValidosException, match="Solo un cliente de servicio"):
+        ClienteNuevo(
+            "CLI", TipoCliente.NATIVA, frozenset({"openid"}), ("http://127.0.0.1/callback",), jwks={"keys": []}
+        )
```

```diff
diff --git a/backend/oauth/tests/management/commands/test_comandos.py b/backend/oauth/tests/management/commands/test_comandos.py
index a0e9848..9967190 100644
--- a/backend/oauth/tests/management/commands/test_comandos.py
+++ b/backend/oauth/tests/management/commands/test_comandos.py
@@ -1,5 +1,6 @@
 """Los comandos del authorization server (módulo 90)."""
 
+import json
 from io import StringIO
 
 import pytest
@@ -58,3 +59,36 @@ def test_no_eres_tu():
     r = navegador.post("/api/oauth/salir/", {"next": f"/api/oauth/login/?next={siguiente}"})
     assert r.status_code == 302 and r.headers["Location"].startswith("/api/oauth/login/?next=/api/oauth/authorize/")
     assert navegador.get("/api/oauth/authorize/", peticion(challenge)).status_code == 302  # ya sin sesión
+
+
+# ── Módulo 119: gastos-backend, con su clave (private_key_jwt) y sus audiencias ──
+def test_generar_la_clave_y_registrar_gastos_backend(tmp_path):
+    publica = tmp_path / "gastos-backend.jwks.json"
+    salida, aviso = StringIO(), StringIO()
+    call_command("generar_clave_de_servicio", "--jwks", str(publica), stdout=salida, stderr=aviso)
+    linea = salida.getvalue().strip()
+    assert linea.startswith('GASTOS_BACKEND_CLAVE_OAUTH="-----BEGIN PRIVATE KEY-----\\n') and "\n" not in linea
+    (clave,) = json.loads(publica.read_text())["keys"]
+    assert clave["kty"] == "RSA" and clave["alg"] == "RS256" and "d" not in clave and clave["kid"] in aviso.getvalue()
+
+    salida = StringIO()
+    call_command(
+        "crear_cliente_oauth", "Gastos (backend)", "--tipo", "servicio", "--client-id", "gastos-backend",
+        "--scopes", "maquetador:maquetar estadisticas:informes",
+        "--audiencia", "https://maquetador.gastos.internal=maquetador:maquetar",
+        "--audiencia", "https://estadisticas.gastos.internal=estadisticas:informes",
+        "--jwks", str(publica), stdout=salida,
+    )  # fmt: skip
+    assert salida.getvalue() == "client_id: gastos-backend\n"  # con claves, ni secreto que enseñar
+    cliente = ClienteOAuth.objects.get()
+    assert cliente.audiencias == {
+        "https://maquetador.gastos.internal": ["maquetador:maquetar"],
+        "https://estadisticas.gastos.internal": ["estadisticas:informes"],
+    }
+    assert cliente.jwks == {"keys": [clave]}
+
+
+def test_una_audiencia_mal_escrita():
+    with pytest.raises(CommandError, match="URL=scope"):
+        call_command("crear_cliente_oauth", "X", "--tipo", "servicio", "--scopes", "maquetador:maquetar",
+                     "--audiencia", "https://maquetador.gastos.internal")  # fmt: skip
```

Los ataques contra `private_key_jwt`, en su sección (§10.1).

## 3. Django como cliente: `ITokenDeServicio`

Django es ahora **cliente de su propio AS**, como lo sería cualquier otro servicio: pide sus *tokens* por HTTP al *token endpoint*. Eso vive en `core` (lo usan los *adapters* de `informes`, y en el ejercicio 3 los de `tickets`).

### 3.1 El *port* y sus dos fallos

El resto de Django no ve nunca un *token*: lo piden los *adapters* de salida que llaman a otro servicio.

```python
# core/application/ports/i_token_de_servicio.py — el token con el que Django llama a OTRO servicio (módulo 119)
from abc import ABC, abstractmethod


class ITokenDeServicio(ABC):
    """La identidad de Django (el cliente gastos-backend) ante otro servicio: un access token para una audiencia.

    Lo usan los adapters de salida que llaman a otro servicio (el maquetador por gRPC, estadísticas por REST); el resto
    de Django no ve nunca un token. Lanza TokenDeServicioNoDisponibleException si ahora no se puede conseguir y
    TokenDeServicioRechazadoException si el servidor de autorización dice que no (un error de configuración)."""

    @abstractmethod
    def token(self, audiencia: str, scopes: frozenset[str]) -> str:
        """Un token vigente para `audiencia` con `scopes`: el que se tiene si aún vale, o uno nuevo."""

    @abstractmethod
    def descartar(self, audiencia: str, scopes: frozenset[str], token: str) -> None:
        """El servicio ha dicho que `token` ya no vale (401 invalid_token): el siguiente token() pide otro."""
```

Dos excepciones, porque quien llama hace cosas distintas con cada una: **no disponible** (el AS no contesta o da un 5xx) es transitorio, como "el otro servicio no está" (se reintenta, cuenta para el circuito, se degrada); **rechazado** (un 4xx del AS) es configuración: repetirlo da lo mismo.

```python
# core/domain/exceptions/token_de_servicio_no_disponible_exception.py (módulo 119)
from core.domain.exceptions.dominio_exception import DominioException


class TokenDeServicioNoDisponibleException(DominioException):
    """El servidor de autorización no contesta (o contesta un 5xx): ahora no hay token para llamar a otro servicio. Es
    transitorio: quien llama lo trata como «el otro servicio no está» (reintenta, abre su circuito o se degrada)."""

    codigo = "token_de_servicio_no_disponible"
    status = 503
    mensaje = "Ahora no se puede llamar a otro servicio: inténtalo dentro de un rato."
```

```python
# core/domain/exceptions/token_de_servicio_rechazado_exception.py (módulo 119)
from core.domain.exceptions.dominio_exception import DominioException


class TokenDeServicioRechazadoException(DominioException):
    """El servidor de autorización ha dicho que no (invalid_client, invalid_target, invalid_scope…): la clave, la
    audiencia o los scopes no son los registrados. No se arregla reintentando: es un error de configuración."""

    codigo = "token_de_servicio_rechazado"
    status = 500
    mensaje = "Error de configuración al llamar a otro servicio."
```

### 3.2 La pareja de claves de `gastos-backend`

La privada se queda en Django (`GASTOS_BACKEND_CLAVE_OAUTH`, en SSM en AWS como el resto de secretos del 86); la pública va al AS. El `kid` es la huella de la clave (RFC 7638), el mismo que Django pondrá en la cabecera de cada aserción.

```python
# core/infrastructure/identidad/claves_de_servicio.py — la pareja de claves de un cliente de servicio (módulo 119)
#
# La privada se queda en el cliente (GASTOS_BACKEND_CLAVE_OAUTH, en SSM); la pública, en el authorization server
# (crear_cliente_oauth --jwks). Una pública, en JWK (RFC 7517) con su kid = huella (RFC 7638): el mismo kid que el
# cliente pone en la cabecera de cada aserción (tokens_de_servicio_oauth.py).
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwcrypto import jwk


def nueva_clave_de_servicio() -> str:
    """Una clave RSA de 2048 bits en PEM (PKCS#8), como las del servidor (RS256)."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return clave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


def jwk_publica(pem: str) -> dict:
    """La parte pública, con kid, alg y use: lo que se registra en el servidor."""
    clave = jwk.JWK.from_pem(pem.encode())
    publica = json.loads(clave.export_public())
    alg = "ES256" if publica["kty"] == "EC" else "RS256"
    return publica | {"kid": clave.thumbprint(), "alg": alg, "use": "sig"}
```

```python
# core/management/commands/generar_clave_de_servicio.py — la clave de gastos-backend para private_key_jwt (módulo 119)
import json

from django.core.management import BaseCommand

from core.infrastructure.identidad.claves_de_servicio import jwk_publica, nueva_clave_de_servicio


class Command(BaseCommand):
    help = (
        "Escribe GASTOS_BACKEND_CLAVE_OAUTH=… (la privada, para el .env o los secretos) y guarda la pública en un JWKS "
        "para registrarla en el servidor (crear_cliente_oauth --jwks)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--jwks", required=True, metavar="ARCHIVO", help="dónde escribir la pública (un JWKS)")

    def handle(self, jwks, **opciones):
        privada = nueva_clave_de_servicio()
        publica = jwk_publica(privada)
        with open(jwks, "w", encoding="utf-8") as archivo:
            json.dump({"keys": [publica]}, archivo, indent=2)
        # En una sola línea, con \n: así cabe en un .env y en SOPS; los ajustes la leen con env.str(multiline=True)
        self.stdout.write('GASTOS_BACKEND_CLAVE_OAUTH="' + privada.strip().replace("\n", "\\n") + '"')
        self.stderr.write(f"# la pública (kid {publica['kid']}), en {jwks}")
```

Se ejecuta **una sola vez**, en §13.1, justo antes de registrar el cliente (§2.4). Lo que hace:

```bash
cd backend
uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json >> .env   # la privada, al .env
# y la pública, al AS: crear_cliente_oauth … --jwks gastos-backend.jwks.json (§2.4)
```

### 3.3 `TokensDeServicioOAuth`: la aserción, la caché y el *single flight*

```python
# core/infrastructure/identidad/tokens_de_servicio_oauth.py — ITokenDeServicio con client credentials y
# private_key_jwt contra el authorization server de Gastos (módulo 119)
#
# Django es aquí un CLIENTE de su propio authorization server (el del módulo 90), como lo sería cualquier otro servicio:
# pide el token por HTTP al token endpoint. Lo que añade a una petición de token sin más:
# - una caché en memoria por (audiencia, scopes), en cada proceso. No en Redis: un token en una caché compartida es
#   un secreto más que proteger, y pedir uno por proceso cada pocos minutos no cuesta nada;
# - la renovación ANTES de caducar (al 80 % de su vida, menos unos segundos al azar: así los procesos que arrancaron a
#   la vez no lo piden todos en el mismo segundo);
# - single flight: diez peticiones a la vez que se encuentran sin token piden UNO (las demás esperan a ese);
# - si el servidor de autorización no contesta y el token que se tiene aún no ha caducado, se sigue usando.
import os
import random
import threading
import time
import uuid
from dataclasses import dataclass

import httpx
import jwt

from core.application.ports.i_token_de_servicio import ITokenDeServicio
from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
from core.infrastructure.identidad.claves_de_servicio import jwk_publica

TIPO_ASERCION = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
VIDA_ASERCION = 60  # segundos: el máximo que acepta el servidor (oauth/infrastructure/server/asercion_de_cliente.py)
RENOVAR = 0.8  # al 80 % de la vida del token


@dataclass(frozen=True, slots=True)
class _Guardado:
    token: str
    renovar: float  # time.monotonic(): cuándo pedir otro
    caduca: float  # time.monotonic(): cuándo deja de valer


class TokensDeServicioOAuth(ITokenDeServicio):
    def __init__(
        self,
        *,
        client_id: str,
        clave_privada: str,
        emisor: str,
        token_url: str,
        timeout: float = 5.0,
        transporte: httpx.BaseTransport | None = None,  # los tests: el token endpoint de Django sin red
        reloj=time.monotonic,
        azar=random.uniform,
    ):
        self.client_id, self.emisor, self.token_url, self.timeout = client_id, emisor, token_url, timeout
        self._clave = clave_privada  # nunca en un log ni en una excepción
        publica = jwk_publica(clave_privada)
        self._kid, self._alg = publica["kid"], publica["alg"]  # el kid que tiene registrado (RFC 7638: su huella)
        self._transporte, self._reloj, self._azar = transporte, reloj, azar
        self._pid, self._guardados, self._cerrojos, self._cerrojo = None, {}, {}, threading.Lock()

    def token(self, audiencia: str, scopes: frozenset[str]) -> str:
        clave = (audiencia, frozenset(scopes))
        guardado = self._vigente(clave)
        if guardado is not None:
            return guardado.token
        with self._cerrojo_de(clave):  # single flight: uno pide; los demás esperan aquí y se llevan el suyo
            guardado = self._guardados.get(clave)
            if guardado is not None and self._reloj() < guardado.renovar:
                return guardado.token
            try:
                nuevo = self._pedir(audiencia, clave[1])
            except TokenDeServicioNoDisponibleException:
                if guardado is not None and self._reloj() < guardado.caduca:
                    return guardado.token  # el servidor no contesta, pero el que hay todavía vale
                raise
            self._guardados[clave] = nuevo
            return nuevo.token

    def descartar(self, audiencia: str, scopes: frozenset[str], token: str) -> None:
        clave = (audiencia, frozenset(scopes))
        with self._cerrojo_de(clave):
            guardado = self._guardados.get(clave)
            if guardado is not None and guardado.token == token:  # si otro ya lo ha renovado, el nuevo se queda
                del self._guardados[clave]

    # ── Lo de dentro ──
    def _vigente(self, clave) -> _Guardado | None:
        self._por_proceso()
        guardado = self._guardados.get(clave)
        return guardado if guardado is not None and self._reloj() < guardado.renovar else None

    def _por_proceso(self) -> None:
        """Tras un fork (Celery prefork, gunicorn), el hijo empieza de cero: un cerrojo copiado mientras otro hilo del
        padre lo tenía cogido se quedaría cerrado para siempre."""
        if self._pid != (pid := os.getpid()):
            self._pid, self._guardados, self._cerrojos, self._cerrojo = pid, {}, {}, threading.Lock()

    def _cerrojo_de(self, clave) -> threading.Lock:
        self._por_proceso()
        with self._cerrojo:
            return self._cerrojos.setdefault(clave, threading.Lock())

    def _asercion(self) -> str:
        ahora = int(time.time())
        claims = {  # RFC 7523 §3, con el aud del RFC 10070: el issuer del servidor, no la URL de su token endpoint
            "iss": self.client_id,
            "sub": self.client_id,
            "aud": self.emisor,
            "iat": ahora,
            "exp": ahora + VIDA_ASERCION,
            "jti": uuid.uuid4().hex,  # una por petición: el servidor no admite la misma dos veces
        }
        cabecera = {"typ": "client-authentication+jwt", "kid": self._kid}
        return jwt.encode(claims, self._clave, algorithm=self._alg, headers=cabecera)

    def _pedir(self, audiencia: str, scopes: frozenset[str]) -> _Guardado:
        datos = {
            "grant_type": "client_credentials",
            "scope": " ".join(sorted(scopes)),
            "resource": audiencia,  # RFC 8707: el servicio al que se va a llamar (el `aud` del token)
            "client_assertion_type": TIPO_ASERCION,
            "client_assertion": self._asercion(),
        }
        try:
            with httpx.Client(transport=self._transporte, timeout=self.timeout) as http:
                respuesta = http.post(self.token_url, data=datos)
        except httpx.HTTPError as e:
            raise TokenDeServicioNoDisponibleException(f"Token endpoint: {type(e).__name__}") from e
        if respuesta.status_code >= 500:
            raise TokenDeServicioNoDisponibleException(f"Token endpoint: {respuesta.status_code}")
        if respuesta.status_code != 200:
            error = _campo(respuesta, "error")
            raise TokenDeServicioRechazadoException(f"Token endpoint: {respuesta.status_code} {error}")
        cuerpo = respuesta.json()
        vida = float(cuerpo["expires_in"])
        ahora = self._reloj()
        # Al 80 %, menos hasta un 10 % al azar (jitter): con 300 s, entre los 210 y los 240
        return _Guardado(cuerpo["access_token"], ahora + vida * RENOVAR - self._azar(0, vida * 0.1), ahora + vida)


def _campo(respuesta: httpx.Response, nombre: str) -> str:
    try:
        return str(respuesta.json().get(nombre, ""))
    except ValueError:
        return ""
```

Lo que hay que ver en el código (el porqué de cada pieza está en el §0):

- **`token()` mira primero sin cerrojo** (`_vigente`): el caso normal, un *token* en caché que aún no toca renovar, no espera a nadie.
- **Sin *token* vigente, cerrojo por clave y se vuelve a mirar dentro**: el primero que entra lo pide; los demás, al entrar, ya lo encuentran. Eso es el ***single flight***.
- **`time.monotonic()` para la caché, `time.time()` para los *claims***: la caducidad local no debe saltar si alguien cambia la hora del sistema; los *claims* `iat` y `exp` sí son horas de reloj (las compara el AS).
- **Si `_pedir` falla con "no disponible" y el *token* guardado aún no ha caducado**, se devuelve ese.
- **`descartar` solo tira el *token* si es el que hay**: otro hilo puede haberlo renovado ya, y el nuevo se queda.
- **`_por_proceso`**: con otro `pid`, todo de cero.
- **La renovación**: `ahora + vida · 0,8 − U(0, vida · 0,1)`. `azar` y `reloj` son parámetros para que los tests fijen los dos.

### 3.4 `AuthDeServicio`: el *token* en cada petición de httpx

Un [`httpx.Auth`](https://www.python-httpx.org/advanced/authentication/#custom-authentication-schemes): httpx llama a `auth_flow` con cada petición, y el generador puede mirar la respuesta y repetir la petición. Así el *adapter* no ve el *token* ni sabe qué hacer con un 401.

```python
# core/infrastructure/identidad/auth_de_servicio.py — el token de servicio en cada petición de httpx (módulo 119)
#
# Un httpx.Auth: httpx llama a auth_flow con cada petición, también con las que repite. El adapter que lo usa no ve el
# token: lo pone esto, y si el servicio responde 401 con `invalid_token` (RFC 6750 §3.1: caducado, de una clave que ya
# no publica…), se tira y se repite UNA vez con uno nuevo. Un 403 (insufficient_scope) no se repite: con otro token
# del mismo cliente, el scope sería el mismo.
import httpx

from core.application.ports.i_token_de_servicio import ITokenDeServicio


class AuthDeServicio(httpx.Auth):
    def __init__(self, tokens: ITokenDeServicio, audiencia: str, scopes: frozenset[str]):
        self.tokens, self.audiencia, self.scopes = tokens, audiencia, frozenset(scopes)

    def auth_flow(self, request: httpx.Request):
        token = self.tokens.token(self.audiencia, self.scopes)
        request.headers["Authorization"] = f"Bearer {token}"
        respuesta = yield request
        if respuesta.status_code == 401 and "invalid_token" in respuesta.headers.get("WWW-Authenticate", ""):
            self.tokens.descartar(self.audiencia, self.scopes, token)
            request.headers["Authorization"] = f"Bearer {self.tokens.token(self.audiencia, self.scopes)}"
            yield request
```

### 3.5 Uno por proceso, y los ajustes de cada entorno

```python
# core/infrastructure/identidad/fabrica.py — el ITokenDeServicio de Django, uno por proceso (módulo 119)
#
# Uno por proceso y no uno por adapter: la caché de tokens vive en él, y el maquetador y estadísticas comparten cliente
# (gastos-backend) aunque cada uno tenga su audiencia. Lo piden los containers de las apps que llaman a otro servicio.
import httpx
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from core.application.ports.i_token_de_servicio import ITokenDeServicio
from core.infrastructure.identidad.tokens_de_servicio_oauth import TokensDeServicioOAuth

TRANSPORTE: httpx.BaseTransport | None = None  # los tests: el token endpoint de Django sin red (conftest.py)
_tokens: TokensDeServicioOAuth | None = None
_ajustes: tuple | None = None


def tokens_de_servicio() -> ITokenDeServicio:
    global _tokens, _ajustes
    c = settings.CLIENTE_DE_SERVICIO
    ajustes = (c["client_id"], c["clave"], c["emisor"], c["token_url"], TRANSPORTE)
    if not c["clave"]:
        raise ImproperlyConfigured(
            "GASTOS_BACKEND_CLAVE_OAUTH: la clave privada de gastos-backend (manage.py generar_clave_de_servicio)"
        )
    if _tokens is None or _ajustes != ajustes:  # (los tests cambian los ajustes: con otros, otro cliente)
        _tokens, _ajustes = (
            TokensDeServicioOAuth(
                client_id=c["client_id"],
                clave_privada=c["clave"],
                emisor=c["emisor"],
                token_url=c["token_url"],
                transporte=TRANSPORTE,
            ),
            ajustes,
        )
    return _tokens
```

- **Uno por proceso**: la caché de *tokens* vive en él, y el maquetador y estadísticas comparten cliente (cada uno con su audiencia).
- **Sin clave, `ImproperlyConfigured`**: no hay llamada a otro servicio sin identidad.
- **`TRANSPORTE`**: en los tests, el *token endpoint* de Django servido sin red (la *fixture* `gastos_backend`, §3.6).

`e2e.py` y `prod.py` cambian el *issuer*, así que vuelven a calcular `CLIENTE_DE_SERVICIO`; `dev.py` admite el *host* `dev` (el maquetador como contenedor pide el JWKS a `dev:8000`, §11.3); y `test.py` usa una clave nueva en cada ejecución:

```diff
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
index 48fd0f9..cbe54b0 100644
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -50,6 +50,7 @@ EXIGIR_CASOS_DE_USO = True  # módulo 88: los E2E también fallan si algo escrib
 OAUTH_ISSUER = "http://localhost:4200/api/oauth"
 OAUTH2_PROVIDER.update(urls_del_emisor(OAUTH_ISSUER))
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
+CLIENTE_DE_SERVICIO = cliente_de_servicio(OAUTH_ISSUER)  # módulo 119
 # Módulo 91: Google y Apple son el proveedor OIDC falso (ghcr.io/navikt/mock-oauth2-server, compose.yaml: oidc), un
 # emisor por proveedor. El "secreto" de Apple es un JWT ES256 firmado con una clave nueva en cada arranque
 OIDC_FALSO = env("OIDC_FALSO", default="http://localhost:8089")
```

```diff
diff --git a/backend/config/settings/dev.py b/backend/config/settings/dev.py
index b318f46..16eeb00 100644
--- a/backend/config/settings/dev.py
+++ b/backend/config/settings/dev.py
@@ -1,7 +1,8 @@
 from .base import *  # noqa: F403
 
 DEBUG = True
-ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
+# "dev": el maquetador como contenedor (compose.servicios.yaml) pide el JWKS a dev:8000 por la red interna (módulo 119)
+ALLOWED_HOSTS = ["localhost", "127.0.0.1", "dev"]
 REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] += ["rest_framework.renderers.BrowsableAPIRenderer"]
 MAILERS = {
     "default": {
```

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -41,8 +41,10 @@ ASISTENTE_SQL_PASSWORD = "gastos-asistente-sql-test"
 # dependen de tu .env. Los del maquetador lo cambian con el fixture settings
 INFORMES_MAQUETADOR = "local"
 
-# Módulo 118: el secreto que el adapter manda al maquetador (los tests con un servidor de verdad lo comprueban)
-MAQUETADOR_SECRETO = "secreto-de-los-tests-de-32-caracteres"
+# Módulo 119: la clave de gastos-backend, nueva en cada ejecución (la pública se registra en cada test que la usa:
+# oauth/tests/infrastructure/servicio.py), y su token endpoint en el host del cliente de pruebas
+CLIENTE_DE_SERVICIO["clave"] = nueva_clave_pem()
+CLIENTE_DE_SERVICIO["token_url"] = "http://testserver/api/oauth/token/"
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
 SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
```

El de desarrollo, en `.env.example` (sin el secreto del 118):

```diff
diff --git a/backend/.env.example b/backend/.env.example
index d335ff9..bb27160 100644
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -18,5 +18,7 @@ GROQ_API_KEY=
 # como contenedor, compose.servicios.yaml y MAQUETADOR_GRPC_DESTINO=maquetador:50051). Sin esto, local (WeasyPrint aquí)
 # INFORMES_MAQUETADOR=grpc
 # MAQUETADOR_GRPC_DESTINO=localhost:50051
-# El mismo que maquetador/.env.example (solo para desarrollo: prod.py no lo acepta)
-MAQUETADOR_SECRETO=desarrollo-no-es-un-secreto
+# Módulo 119: la clave de gastos-backend, el cliente con el que Django llama a los otros servicios (private_key_jwt).
+# uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json >> .env
+# y registra la pública (una vez): manage.py crear_cliente_oauth … --jwks gastos-backend.jwks.json (lo dice su cabecera)
+GASTOS_BACKEND_CLAVE_OAUTH=
```

Y un comando para probar a mano: pide un *token* como lo pide Django y lo escribe (por `stdout`, para `$(…)`; los *claims*, por `stderr`):

```python
# core/management/commands/token_de_servicio.py — un token de servicio de gastos-backend, para probar a mano (módulo 119)
#
#   TOKEN=$(uv run python manage.py token_de_servicio https://maquetador.gastos.internal maquetador:maquetar)
#   grpcurl -plaintext -H "authorization: Bearer $TOKEN" maquetador:50051 list
# Lo pide como lo pide Django (ITokenDeServicio: private_key_jwt al token endpoint de OAUTH_TOKEN_URL_INTERNA, con
# uvicorn arrancado). Por stdout solo el token (para $(…)); por stderr, sus claims, sin la firma.
import json

import jwt
from django.core.management import BaseCommand, CommandError

from core.domain.exceptions.dominio_exception import DominioException
from core.infrastructure.identidad.fabrica import tokens_de_servicio


class Command(BaseCommand):
    help = "Pide un token de servicio de gastos-backend para una audiencia (y unos scopes) y lo escribe."

    def add_arguments(self, parser):
        parser.add_argument("audiencia", help="el resource: https://maquetador.gastos.internal…")
        parser.add_argument("scopes", nargs="+", help="maquetador:maquetar, estadisticas:informes…")

    def handle(self, audiencia, scopes, **opciones):
        try:
            token = tokens_de_servicio().token(audiencia, frozenset(scopes))
        except DominioException as e:
            raise CommandError(e.mensaje + (f" ({e.args[0]})" if e.args and e.args[0] != e.mensaje else "")) from e
        self.stdout.write(token)
        claims = jwt.decode(token, options={"verify_signature": False})
        self.stderr.write(json.dumps({"cabecera": jwt.get_unverified_header(token), "claims": claims}, indent=2))
```

### 3.6 Los tests del cliente

Un *fake* para los tests de los *adapters* (`token-1`, `token-2`…, uno nuevo tras cada `descartar`, y `caido` para simular el AS caído):

```python
# core/tests/fakes/tokens_de_servicio_fake.py — ITokenDeServicio en memoria (módulo 119)
from core.application.ports.i_token_de_servicio import ITokenDeServicio
from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException


class TokensDeServicioFake(ITokenDeServicio):
    """token-1, token-2…: uno nuevo tras cada descartar. Con `caido`, como si el authorization server no contestara."""

    def __init__(self):
        self.n, self.pedidos, self.descartados, self.caido = 1, [], [], False

    def token(self, audiencia, scopes):
        if self.caido:
            raise TokenDeServicioNoDisponibleException("de prueba")
        self.pedidos.append((audiencia, frozenset(scopes)))
        return f"token-{self.n}"

    def descartar(self, audiencia, scopes, token):
        self.descartados.append(token)
        if token == f"token-{self.n}":
            self.n += 1
```

Y una *fixture* con el cliente **de verdad**: `gastos-backend` registrado en el AS de los tests y el *token endpoint* servido por el propio Django a través de un `httpx.MockTransport` que llama al `Client` de pruebas (en el mismo hilo y con la base de datos del test, sin red):

```diff
diff --git a/backend/conftest.py b/backend/conftest.py
index ba92a7a..31cb0c2 100644
--- a/backend/conftest.py
+++ b/backend/conftest.py
@@ -62,6 +62,28 @@ def cache_limpia():
     cache.clear()
 
 
+@pytest.fixture
+def gastos_backend(db, monkeypatch):
+    """Módulo 119: Django como cliente de servicio, de verdad. gastos-backend registrado en el authorization server
+    con la pública de la clave de los tests, y el token endpoint servido por el propio Django sin red (el Client de
+    pruebas detrás de un transporte de httpx: en este hilo y con la base de datos del test). Devuelve el
+    ITokenDeServicio del proceso."""
+    import httpx
+    from django.test import Client
+
+    from core.infrastructure.identidad import fabrica
+    from oauth.tests.infrastructure.servicio import registrar_backend
+
+    def a_django(peticion: httpx.Request) -> httpx.Response:
+        tipo = peticion.headers.get("content-type", "")
+        r = Client().generic(peticion.method, peticion.url.raw_path.decode(), peticion.content, content_type=tipo)
+        return httpx.Response(r.status_code, headers=dict(r.items()), content=r.content)
+
+    registrar_backend()
+    monkeypatch.setattr(fabrica, "TRANSPORTE", httpx.MockTransport(a_django))
+    return fabrica.tokens_de_servicio()
+
+
 @pytest.fixture
 def api():
     return APIClient()
```

Los tests de `TokensDeServicioOAuth` y `AuthDeServicio`: un JWT por audiencia y la caché, la aserción que manda, la renovación con *jitter* (con el reloj y el azar fijados), diez hilos y una petición, `descartar`, el AS caído con el *token* vivo y caducado, 5xx frente a 4xx, el `fork`, y el 401 una vez sin bucle:

```python
# backend/core/tests/infrastructure/identidad/test_tokens_de_servicio_oauth.py
"""El cliente de los tokens de servicio (módulo 119): contra el authorization server de verdad (el de Django, sin red)
y, para lo que depende del tiempo o de la concurrencia, contra uno de mentira."""

import threading
import time

import httpx
import jwt
import pytest
from django.conf import settings

from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
from core.infrastructure.identidad import tokens_de_servicio_oauth
from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
from core.infrastructure.identidad.tokens_de_servicio_oauth import TokensDeServicioOAuth

MAQUETADOR, ESTADISTICAS = "https://maquetador.gastos.internal", "https://estadisticas.gastos.internal"
MAQUETAR, INFORMES = frozenset({"maquetador:maquetar"}), frozenset({"estadisticas:informes"})


class Reloj:
    def __init__(self):
        self.ahora = 1000.0

    def __call__(self):
        return self.ahora


class ServidorFalso:
    """Un token endpoint que cuenta lo que le piden y contesta lo que diga el test."""

    def __init__(self, vida=300, estado=200, tarda=0.0):
        self.vida, self.estado, self.tarda, self.peticiones, self.caido = vida, estado, tarda, [], False
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.caido:
            raise httpx.ConnectError("caído", request=request)
        time.sleep(self.tarda)
        with self._lock:
            self.peticiones.append(dict(httpx.QueryParams(request.content.decode())))
            n = len(self.peticiones)
        if self.estado != 200:
            return httpx.Response(self.estado, json={"error": "invalid_client"})
        return httpx.Response(200, json={"access_token": f"token-{n}", "expires_in": self.vida, "token_type": "Bearer"})


def cliente(servidor, reloj=None, azar=lambda a, b: b) -> TokensDeServicioOAuth:
    return TokensDeServicioOAuth(
        client_id="gastos-backend",
        clave_privada=settings.CLIENTE_DE_SERVICIO["clave"],
        emisor="http://localhost:8000/api/oauth",
        token_url="http://as.test/token/",
        transporte=httpx.MockTransport(servidor),
        reloj=reloj or Reloj(),
        azar=azar,
    )


# ── Con el authorization server de verdad ──
def test_pide_un_jwt_para_cada_audiencia_y_lo_guarda(gastos_backend):
    del_maquetador = gastos_backend.token(MAQUETADOR, MAQUETAR)
    assert gastos_backend.token(MAQUETADOR, MAQUETAR) == del_maquetador  # de la caché
    de_estadisticas = gastos_backend.token(ESTADISTICAS, INFORMES)
    assert jwt.decode(del_maquetador, options={"verify_signature": False})["aud"] == MAQUETADOR
    assert jwt.decode(de_estadisticas, options={"verify_signature": False})["aud"] == ESTADISTICAS


def test_una_audiencia_que_no_es_suya_es_un_error_de_configuracion(gastos_backend):
    with pytest.raises(TokenDeServicioRechazadoException, match="400 invalid_target"):
        gastos_backend.token("https://otro.gastos.internal", MAQUETAR)
    with pytest.raises(TokenDeServicioRechazadoException, match="400 invalid_scope"):
        gastos_backend.token(MAQUETADOR, INFORMES)


def test_la_asercion_que_manda(gastos_backend, monkeypatch):
    enviadas = []
    original = TokensDeServicioOAuth._asercion
    monkeypatch.setattr(
        TokensDeServicioOAuth, "_asercion", lambda self: enviadas.append(original(self)) or enviadas[-1]
    )
    gastos_backend.token(MAQUETADOR, MAQUETAR)
    cabecera, claims = (
        jwt.get_unverified_header(enviadas[0]),
        jwt.decode(enviadas[0], options={"verify_signature": False}),
    )
    assert cabecera["typ"] == "client-authentication+jwt" and cabecera["alg"] == "RS256"
    assert claims["iss"] == claims["sub"] == "gastos-backend" and claims["aud"] == "http://localhost:8000/api/oauth"
    assert claims["exp"] - claims["iat"] == 60 and claims["jti"]


# ── Caché, renovación y single flight ──
def test_se_renueva_al_80_por_ciento_menos_el_jitter():
    servidor, reloj = ServidorFalso(vida=300), Reloj()
    tokens = cliente(servidor, reloj, azar=lambda a, b: 20.0)  # 20 s de jitter: se renueva a los 240 - 20 = 220 s
    assert tokens.token(MAQUETADOR, MAQUETAR) == "token-1"
    reloj.ahora += 219
    assert tokens.token(MAQUETADOR, MAQUETAR) == "token-1"
    reloj.ahora += 1
    assert tokens.token(MAQUETADOR, MAQUETAR) == "token-2" and len(servidor.peticiones) == 2


def test_el_jitter_es_de_hasta_un_10_por_ciento():
    pedidos = []
    cliente(ServidorFalso(vida=300), azar=lambda a, b: pedidos.append((a, b)) or 0).token(MAQUETADOR, MAQUETAR)
    assert pedidos == [(0, 30.0)]


def test_diez_a_la_vez_piden_un_solo_token():
    servidor = ServidorFalso(tarda=0.2)
    tokens = cliente(servidor)
    resultados = []
    hilos = [threading.Thread(target=lambda: resultados.append(tokens.token(MAQUETADOR, MAQUETAR))) for _ in range(10)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert resultados == ["token-1"] * 10 and len(servidor.peticiones) == 1


def test_descartar_tira_el_token_y_el_siguiente_es_nuevo():
    servidor = ServidorFalso()
    tokens = cliente(servidor)
    viejo = tokens.token(MAQUETADOR, MAQUETAR)
    tokens.descartar(MAQUETADOR, MAQUETAR, viejo)
    nuevo = tokens.token(MAQUETADOR, MAQUETAR)
    tokens.descartar(MAQUETADOR, MAQUETAR, viejo)  # otro hilo, con el viejo: el nuevo no se toca
    assert (viejo, nuevo, tokens.token(MAQUETADOR, MAQUETAR)) == ("token-1", "token-2", "token-2")


def test_el_servidor_caido_y_el_token_que_aun_vale():
    servidor, reloj = ServidorFalso(vida=300), Reloj()
    tokens = cliente(servidor, reloj, azar=lambda a, b: 0)
    tokens.token(MAQUETADOR, MAQUETAR)
    servidor.caido = True
    reloj.ahora += 250  # ya tocaba renovarlo (240), pero caduca a los 300: se sigue usando
    assert tokens.token(MAQUETADOR, MAQUETAR) == "token-1"
    reloj.ahora += 60  # caducado
    with pytest.raises(TokenDeServicioNoDisponibleException):
        tokens.token(MAQUETADOR, MAQUETAR)


def test_un_5xx_es_no_disponible_y_un_4xx_rechazado():
    with pytest.raises(TokenDeServicioNoDisponibleException):
        cliente(ServidorFalso(estado=503)).token(MAQUETADOR, MAQUETAR)
    with pytest.raises(TokenDeServicioRechazadoException):
        cliente(ServidorFalso(estado=401)).token(MAQUETADOR, MAQUETAR)


def test_tras_un_fork_el_hijo_empieza_sin_tokens(monkeypatch):
    servidor = ServidorFalso()
    tokens = cliente(servidor)
    tokens.token(MAQUETADOR, MAQUETAR)
    monkeypatch.setattr(tokens_de_servicio_oauth.os, "getpid", lambda: -1)
    assert tokens.token(MAQUETADOR, MAQUETAR) == "token-2"


# ── httpx.Auth: el token en cada petición, y un 401 invalid_token, una vez ──
def destino(respuestas):
    vistos = []

    def responder(request):
        vistos.append(request.headers["Authorization"])
        estado, cabecera = respuestas.pop(0) if respuestas else (200, None)
        return httpx.Response(estado, headers={"WWW-Authenticate": cabecera} if cabecera else {})

    return vistos, httpx.MockTransport(responder)


def test_auth_pone_el_token_y_reintenta_una_vez_si_ya_no_vale():
    tokens = cliente(ServidorFalso())
    vistos, transporte = destino([(401, 'Bearer error="invalid_token"')])
    with httpx.Client(transport=transporte, auth=AuthDeServicio(tokens, ESTADISTICAS, INFORMES)) as http:
        assert http.get("http://estadisticas.test/x").status_code == 200
    assert vistos == ["Bearer token-1", "Bearer token-2"]


def test_auth_no_entra_en_bucle_ni_reintenta_un_403():
    tokens = cliente(ServidorFalso())
    invalido = (401, 'Bearer error="invalid_token"')
    vistos, transporte = destino([invalido, invalido, invalido])
    with httpx.Client(transport=transporte, auth=AuthDeServicio(tokens, ESTADISTICAS, INFORMES)) as http:
        assert http.get("http://estadisticas.test/x").status_code == 401
    assert len(vistos) == 2
    vistos, transporte = destino([(403, 'Bearer error="insufficient_scope"')])
    with httpx.Client(transport=transporte, auth=AuthDeServicio(tokens, ESTADISTICAS, INFORMES)) as http:
        assert http.get("http://estadisticas.test/x").status_code == 403
    assert len(vistos) == 1
```

## 4. El maquetador valida el JWT

El secreto compartido del 118 sale entero (`secreto_compartido.py`, sus ajustes y su validador). En su lugar, tres piezas en `infrastructure/security/`: las claves del AS, el validador y el interceptor.

### 4.1 Los ajustes

El emisor y la URL del JWKS **sin valor por defecto**: sin ellos, el servicio no arranca (no existe un "sin autenticación"). La audiencia, con el valor que pide Django.

```diff
diff --git a/maquetador/maquetador/ajustes.py b/maquetador/maquetador/ajustes.py
index ff24aef..0386a40 100644
--- a/maquetador/maquetador/ajustes.py
+++ b/maquetador/maquetador/ajustes.py
@@ -1,24 +1,22 @@
 # maquetador/ajustes.py — configuración por variables de entorno MAQUETADOR_… (o un .env junto a pyproject.toml), con
-# pydantic-settings (módulo 118). Solo la leen el composition root y la infraestructura.
+# pydantic-settings (módulos 118 y 119). Solo la leen el composition root y la infraestructura.
 from functools import lru_cache
 
-from pydantic import SecretStr, model_validator
+from pydantic import AnyHttpUrl
 from pydantic_settings import BaseSettings, SettingsConfigDict
 
-# El secreto de .env.example y compose.servicios.yaml: está en el repositorio, así que solo vale en desarrollo
-SECRETO_DE_DESARROLLO = "desarrollo-no-es-un-secreto"
-
 
 class Ajustes(BaseSettings):
     model_config = SettingsConfigDict(env_file=".env", env_prefix="MAQUETADOR_", extra="ignore")
 
-    # "desarrollo" solo donde lo dice .env.example o compose.servicios.yaml; sin decir nada, el entorno es de verdad y
-    # se exige un secreto de verdad
-    entorno: str = "produccion"
-    # Quién puede pedir PDF: quien manda `authorization: Bearer <secreto>` (infrastructure/security). Sin valor por
-    # defecto: sin él, el servicio no arranca. Un secreto compartido, estático y (sin TLS) en claro: la identidad de
-    # servicio de verdad, un JWT por llamada, llega en el 119, y mTLS en el 120
-    secreto: SecretStr
+    # Quién puede pedir PDF (módulo 119): quien manda un JWT de servicio (RFC 9068) del authorization server de Gastos,
+    # con `aud` = `audiencia` y el scope maquetador:maquetar (infrastructure/security). El emisor y su JWKS no tienen
+    # valor por defecto: sin ellos, el servicio no arranca (no hay un «sin autenticación»)
+    emisor: (
+        str  # el `iss` exacto: el OAUTH_ISSUER de Django (el público, aunque las claves se pidan por la red interna)
+    )
+    jwks_url: AnyHttpUrl  # sus claves públicas, por la red interna: http://web:8000/api/oauth/.well-known/jwks.json
+    audiencia: str = "https://maquetador.gastos.internal"  # el `resource` que pide Django: el `aud` de sus tokens
     # Dónde escucha el servidor gRPC. Por defecto, solo en este equipo; en un contenedor, 0.0.0.0:50051, y Compose lo
     # deja en una red interna sin publicar el puerto (compose.servicios.yaml)
     direccion: str = "127.0.0.1:50051"
@@ -30,22 +28,10 @@ class Ajustes(BaseSettings):
     # empezar uno que nadie va a recibir quita CPU a los que sí
     tiempo_minimo: float = 2.0
     trozo: int = 64 * 1024  # bytes por mensaje del stream
-    # Reflection (grpcurl sin el .proto): enseña el contrato entero. Solo en desarrollo (.env.example), y con el secreto
+    # Reflection (grpcurl sin el .proto): enseña el contrato entero. Solo en desarrollo (.env.example), y con un token
     reflection: bool = False
     zona_horaria: str = "Europe/Madrid"  # la del «Generado el …», como TIME_ZONE de Django
 
-    @model_validator(mode="after")
-    def _secreto_de_verdad(self) -> "Ajustes":
-        """Fuera de desarrollo, ni el secreto del repositorio ni uno corto: el servicio no llega a arrancar."""
-        if self.entorno != "desarrollo":
-            secreto = self.secreto.get_secret_value()
-            if secreto == SECRETO_DE_DESARROLLO:
-                raise ValueError("MAQUETADOR_SECRETO: el de desarrollo (está en el repositorio) fuera de desarrollo")
-            if len(secreto) < 32:
-                # uno bueno: python -c "import secrets; print(secrets.token_urlsafe(32))"
-                raise ValueError("MAQUETADOR_SECRETO: al menos 32 caracteres")
-        return self
-
 
 @lru_cache
 def ajustes() -> Ajustes:
```

```diff
diff --git a/maquetador/.env.example b/maquetador/.env.example
index 95c8533..ddaf771 100644
--- a/maquetador/.env.example
+++ b/maquetador/.env.example
@@ -1,7 +1,8 @@
 # Copia este archivo a .env (cp .env.example .env). Valores SOLO para desarrollo.
-MAQUETADOR_ENTORNO=desarrollo
 MAQUETADOR_DIRECCION=127.0.0.1:50051
-# El que manda Django (backend/.env: el mismo valor). Fuera de desarrollo, el servicio no arranca con este
-MAQUETADOR_SECRETO=desarrollo-no-es-un-secreto
+# Módulo 119: quién puede llamar, un JWT de servicio del authorization server de Django (uvicorn en el 8000). El
+# emisor es el `iss` exacto (OAUTH_ISSUER de Django); sus claves públicas, de su JWKS
+MAQUETADOR_EMISOR=http://localhost:8000/api/oauth
+MAQUETADOR_JWKS_URL=http://localhost:8000/api/oauth/.well-known/jwks.json
 # grpcurl sin el .proto: en desarrollo sí; en un despliegue, nunca (por defecto, apagado)
 MAQUETADOR_REFLECTION=true
```

**El emisor y el JWKS, separados**: el `iss` es el público (`OAUTH_ISSUER` de Django, el mismo que ven los clientes), y las claves se piden por la red interna (en el contenedor, a `dev:8000`). Un *issuer* es un nombre que se compara exacto; la URL del JWKS es por dónde se llega.

PyJWT, solo en la infraestructura (import-linter lo prohíbe en el dominio y la aplicación):

```diff
diff --git a/maquetador/pyproject.toml b/maquetador/pyproject.toml
index a7288c6..5a2bbca 100644
--- a/maquetador/pyproject.toml
+++ b/maquetador/pyproject.toml
@@ -14,6 +14,7 @@ dependencies = [
     "opentelemetry-sdk>=1.45.1",
     "protobuf>=7.36.2,<8",
     "pydantic-settings>=2.16.1",
+    "pyjwt[crypto]>=2.15.1", # módulo 119: el JWT de servicio (RS256: la firma la comprueba cryptography)
     "weasyprint>=70.0",
 ]
 
@@ -62,6 +63,7 @@ forbidden_modules = [
     "weasyprint",
     "opentelemetry",
     "pydantic_settings",
+    "jwt",
     "maquetador.ajustes",
 ]
 
```

### 4.2 `ClavesDelEmisor`: el JWKS con caché

La misma idea que `ClavesDeDjango` de estadísticas (90), en otro servicio y por tanto en otra copia: los servicios no comparten código, cada uno se despliega solo.

```python
# maquetador/infrastructure/security/claves_del_emisor.py — las claves públicas del authorization server de Gastos, de
# su JWKS (módulo 119)
#
# La misma idea que ClavesDeDjango en estadísticas (módulo 90): caché, una recarga por kid desconocido como mucho cada
# 30 s, y stale-if-error. Otro servicio, otra copia: los servicios no comparten código (cada uno se despliega solo).
import logging
import time

from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKSet

ESPERA_ENTRE_RECARGAS = 30  # segundos

logger = logging.getLogger(__name__)


class ClavesDelEmisor(PyJWKClient):
    """El JWKS del emisor, con caché (5 minutos), y dos cambios sobre PyJWKClient.

    1. **Cuándo se vuelve a pedir.** Un `kid` que no está (el servidor ha rotado la clave) hace que se pida otra vez
       antes de rechazar el token, pero solo cuentan para la espera las recargas forzadas por un `kid` desconocido:
       quien manda tokens con kids inventados no convierte cada llamada en otra al servidor (como mucho, una cada 30 s).
    2. **Si el servidor no contesta**, se sigue con las últimas claves conocidas (stale-if-error). Sin claves
       conocidas, la excepción sube (el interceptor responde UNAVAILABLE: «no puedo comprobarlo», no «no vale»).
    """

    def __init__(self, url: str):
        super().__init__(url, cache_jwk_set=True, lifespan=300, timeout=5, cooldown_duration=0)
        self._ultima_recarga: float | None = None
        self._ultimas_claves: PyJWKSet | None = None

    def clave(self, token: str):
        """La clave pública del kid del token (con una recarga si no está)."""
        return self.get_signing_key_from_jwt(token).key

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
            logger.warning("No se puede descargar el JWKS del emisor: se usan las últimas claves conocidas")
            self.jwk_set_cache.put(self._ultimas_claves)  # el siguiente intento, al caducar (5 min)
            return self._ultimas_claves
        self._ultimas_claves = claves
        return claves
```

- **`PyJWKClient`** (de PyJWT) ya trae la caché (`lifespan=300`) y la recarga cuando no encuentra un `kid`. Lo que se cambia: **solo las recargas forzadas por un `kid` desconocido cuentan para la espera de 30 s** (`cooldown_duration=0` desactiva la de PyJWT, que empieza a contar con **cualquier** descarga, también la primera y las de caducidad de la caché: una clave recién rotada podría esperar hasta 30 s), y ***stale-if-error***: si el AS no contesta, las últimas claves conocidas.
- **Sin claves conocidas y el AS caído**, la excepción sube: el interceptor responde `UNAVAILABLE`.

### 4.3 `ValidadorDeTokens`: RFC 9068 §4, sin gRPC

Las comprobaciones, separadas del interceptor para que el *composition root* lo monte sin importar gRPC (y se pruebe sin servidor):

```python
# maquetador/infrastructure/security/validador_de_tokens.py — las comprobaciones de un JWT de servicio (RFC 9068 §4)
# (módulo 119)
#
# Sin gRPC: lo usa el interceptor (token_de_servicio.py), y el composition root lo monta sin conocer gRPC.
# - `typ` = at+jwt: un ID token va firmado con la misma clave, y sin esto pasaría por un access token (token confusion);
# - el algoritmo, de una lista blanca (RS256): nunca el que diga la cabecera (ni "none", ni HS256 con la pública);
# - `iss` exacto, `aud` = el del maquetador (un token para estadísticas no vale aquí), `exp` con un margen pequeño.
from dataclasses import dataclass

import jwt

TYPS = frozenset({"at+jwt", "application/at+jwt"})  # RFC 9068 §4: los dos
ALGORITMOS = ["RS256"]
MARGEN = 5  # segundos de diferencia de reloj que se toleran


class TokenNoValido(Exception):  # noqa: N818 — el motivo va a los logs, no a quien llama
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True, slots=True)
class Llamante:
    client_id: str
    scopes: frozenset[str]
    jti: str


class ValidadorDeTokens:
    """Las comprobaciones de RFC 9068 §4. `claves.clave(token)`: la pública del kid del token (ClavesDelEmisor)."""

    def __init__(self, claves, *, emisor: str, audiencia: str):
        self.claves, self.emisor, self.audiencia = claves, emisor, audiencia

    def validar(self, token: str) -> Llamante:
        try:
            cabecera = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise TokenNoValido("no es un JWT") from None
        if str(cabecera.get("typ", "")).lower() not in TYPS:
            raise TokenNoValido(f"typ {cabecera.get('typ')!r}: no es un access token")
        if cabecera.get("alg") not in ALGORITMOS:
            raise TokenNoValido(f"alg {cabecera.get('alg')!r}")
        try:
            clave = self.claves.clave(token)
        except jwt.PyJWKClientConnectionError:
            raise  # no se sabe: que decida quien llama (UNAVAILABLE)
        except jwt.PyJWTError:
            raise TokenNoValido("kid desconocido") from None
        try:
            claims = jwt.decode(
                token,
                clave,
                algorithms=ALGORITMOS,
                audience=self.audiencia,
                issuer=self.emisor,
                leeway=MARGEN,
                options={"require": ["iss", "sub", "aud", "exp", "iat", "client_id", "jti"]},
            )
        except jwt.PyJWTError as e:
            raise TokenNoValido(type(e).__name__) from None  # ExpiredSignature, InvalidAudience, InvalidIssuer…
        return Llamante(str(claims["client_id"]), frozenset(str(claims.get("scope", "")).split()), str(claims["jti"]))
```

- **`typ` en minúsculas, y los dos valores**: RFC 9068 §4 admite `at+jwt` y `application/at+jwt`.
- **`PyJWKClientConnectionError` sube tal cual**: "no lo sé" no es "no vale".
- **`require`**: un JWT sin `client_id` o sin `jti` no es un *token* de servicio de Gastos, aunque esté bien firmado.
- **`Llamante`**: lo que el resto del servicio necesita saber (quién, qué puede, y el `jti` para el *log*).

### 4.4 `TokenDeServicio`: el *server interceptor*

En el mismo sitio que el del 118, y con la misma forma; cambia lo que comprueba:

```python
# maquetador/infrastructure/security/token_de_servicio.py — quién puede llamar al maquetador: un JWT de servicio
# (RFC 9068) del authorization server de Gastos (módulo 119)
#
# Un server interceptor: antes de cada llamada, la metadata tiene que traer `authorization: Bearer <JWT>`, y el JWT se
# comprueba EN LOCAL, con la clave pública del JWKS del servidor (sin preguntarle nada en cada llamada):
# typ at+jwt, algoritmo de una lista blanca, iss, aud y exp (validador_de_tokens.py), y el scope del método
# (maquetador:maquetar): sin él, PERMISSION_DENIED.
# Un token que no vale es UNAUTHENTICATED (y el servicer ni se entera); no poder comprobarlo (el JWKS no se puede
# descargar y no hay claves conocidas), UNAVAILABLE. La salud (grpc.health.v1) queda libre: la consulta Docker.
#
# Sin TLS, el token viaja en claro por la red interna hasta el módulo 120 (mTLS). Pero, a diferencia de un secreto
# compartido, caduca en 5 minutos, solo vale para este servicio y dice quién llama (client_id, a los logs).
import asyncio
import logging

import grpc
import jwt

from maquetador.infrastructure.security.validador_de_tokens import TokenNoValido, ValidadorDeTokens

LIBRES = frozenset({"/grpc.health.v1.Health/Check", "/grpc.health.v1.Health/Watch"})
# El scope que pide cada método. Los que no están (reflection, solo en desarrollo) piden un token válido, sin scope
SCOPES = {"/gastos.maquetador.v1.MaquetadorService/MaquetarInforme": "maquetador:maquetar"}

logger = logging.getLogger(__name__)


class TokenDeServicio(grpc.aio.ServerInterceptor):
    def __init__(self, validador: ValidadorDeTokens, scopes: dict[str, str] = SCOPES):
        self.validador, self.scopes = validador, scopes

    async def intercept_service(self, continuation, details: grpc.HandlerCallDetails):
        if details.method in LIBRES:
            return await continuation(details)
        esquema, _, token = dict(details.invocation_metadata or ()).get("authorization", "").partition(" ")
        if esquema.lower() != "bearer" or not token:  # RFC 6750 §2.1: el esquema no distingue mayúsculas
            return _rechazar(await continuation(details), grpc.StatusCode.UNAUTHENTICATED, "Falta el token de servicio")
        try:
            # La primera vez (o con un kid nuevo) descarga el JWKS: es red, fuera del event loop
            llamante = await asyncio.to_thread(self.validador.validar, token)
        except TokenNoValido as e:
            logger.info("Token rechazado en %s: %s", details.method, e.motivo)
            return _rechazar(
                await continuation(details), grpc.StatusCode.UNAUTHENTICATED, "El token de servicio no vale"
            )
        except jwt.PyJWKClientConnectionError:
            logger.warning("Sin el JWKS del emisor: no se puede comprobar ningún token")
            mensaje = "No se pueden comprobar las credenciales ahora"
            return _rechazar(await continuation(details), grpc.StatusCode.UNAVAILABLE, mensaje)
        requerido = self.scopes.get(details.method)
        if requerido is not None and requerido not in llamante.scopes:
            logger.info("%s sin el scope %s en %s", llamante.client_id, requerido, details.method)
            return _rechazar(
                await continuation(details), grpc.StatusCode.PERMISSION_DENIED, f"Falta el scope {requerido}"
            )
        logger.debug("%s llama a %s (jti %s)", llamante.client_id, details.method, llamante.jti)
        return await continuation(details)


def _rechazar(handler: grpc.RpcMethodHandler | None, codigo: grpc.StatusCode, mensaje: str):
    """Un handler del mismo tipo (unary o stream) que el del método, que solo responde `codigo`."""
    if handler is None:  # un método que no existe: UNIMPLEMENTED, como sin interceptor
        return None

    async def abortar(_peticion, context: grpc.aio.ServicerContext):
        await context.abort(codigo, mensaje)

    serializacion = {
        "request_deserializer": handler.request_deserializer,
        "response_serializer": handler.response_serializer,
    }
    if handler.request_streaming and handler.response_streaming:
        return grpc.stream_stream_rpc_method_handler(abortar, **serializacion)
    if handler.request_streaming:
        return grpc.stream_unary_rpc_method_handler(abortar, **serializacion)
    if handler.response_streaming:
        return grpc.unary_stream_rpc_method_handler(abortar, **serializacion)
    return grpc.unary_unary_rpc_method_handler(abortar, **serializacion)
```

- **El *scope*, por método**: `MaquetarInforme` pide `maquetador:maquetar`. La *reflection* (solo en desarrollo) pide un *token* válido, sin *scope*. La salud, nada (la consulta Docker).
- **`asyncio.to_thread`**: la primera validación (o la de un `kid` nuevo) descarga el JWKS, y eso es red. Fuera del *event loop* del servidor `grpc.aio`, que sigue atendiendo.
- **`_rechazar` devuelve un *handler* del mismo tipo que el del método** (aquí, *unary-stream*) que solo aborta con el código: así el *servicer* ni se entera, igual que en el 118.
- **El motivo, al *log* (INFO)**; a quien llama, "El token de servicio no vale".

### 4.5 El *composition root* y el servidor

```diff
diff --git a/maquetador/maquetador/infrastructure/container.py b/maquetador/maquetador/infrastructure/container.py
index 784946e..6acf11c 100644
--- a/maquetador/maquetador/infrastructure/container.py
+++ b/maquetador/maquetador/infrastructure/container.py
@@ -1,4 +1,4 @@
-# maquetador/infrastructure/container.py — composition root del maquetador (módulo 118)
+# maquetador/infrastructure/container.py — composition root del maquetador (módulos 118 y 119)
 #
 # El ÚNICO sitio que sabe qué implementación va detrás de cada port. Funciones, como en estadísticas (89): el servidor
 # gRPC pide container.maquetar_informe() en cada llamada.
@@ -10,6 +10,8 @@ from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case
 from maquetador.application.ports.i_reloj import IReloj
 from maquetador.infrastructure.clock.reloj_sistema import RelojSistema
 from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos
+from maquetador.infrastructure.security.claves_del_emisor import ClavesDelEmisor
+from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
 
 
 def reloj() -> IReloj:
@@ -24,3 +26,14 @@ def generador() -> GeneradorEnProcesos:
 
 def maquetar_informe() -> IMaquetarInformeUseCase:
     return MaquetarInformeUseCase(generador=generador(), reloj=reloj())
+
+
+@lru_cache
+def claves() -> ClavesDelEmisor:
+    """Una por proceso: la caché del JWKS vive en ella (módulo 119)."""
+    return ClavesDelEmisor(str(ajustes().jwks_url))
+
+
+def validador_de_tokens() -> ValidadorDeTokens:
+    a = ajustes()
+    return ValidadorDeTokens(claves(), emisor=a.emisor, audiencia=a.audiencia)
```

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/servidor.py b/maquetador/maquetador/infrastructure/grpc/servidor.py
index 3ef1dab..4e00135 100644
--- a/maquetador/maquetador/infrastructure/grpc/servidor.py
+++ b/maquetador/maquetador/infrastructure/grpc/servidor.py
@@ -3,9 +3,9 @@
 # Tres servicios en el mismo puerto: el del maquetador, el de salud (grpc.health.v1: SERVING / NOT_SERVING, lo que
 # consultan el healthcheck de Docker, grpcurl o un balanceador) y, solo en desarrollo, reflection.
 #
-# Quién llama: un secreto compartido en la metadata (infrastructure/security/secreto_compartido.py). Sin TLS todavía: en
-# este módulo el servicio solo existe en desarrollo, en una red interna de Docker y sin puerto publicado. El JWT de
-# servicio (119) sustituye al secreto, y mTLS (120) cifra el canal y autentica la conexión.
+# Quién llama (módulo 119): un JWT de servicio en la metadata, comprobado con el JWKS del authorization server de Gastos
+# (infrastructure/security/token_de_servicio.py). Sin TLS todavía: el servicio va en una red interna de Docker y sin
+# puerto publicado, y mTLS (120) cifra el canal y autentica también la conexión.
 import asyncio
 import logging
 import signal
@@ -21,7 +21,8 @@ from maquetador.infrastructure import container
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from maquetador.infrastructure.grpc.maquetador_servicer import MaquetadorServicer
-from maquetador.infrastructure.security.secreto_compartido import SecretoCompartido
+from maquetador.infrastructure.security.token_de_servicio import TokenDeServicio
+from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
 from maquetador.infrastructure.telemetry import telemetria
 
 logger = logging.getLogger(__name__)
@@ -30,14 +31,16 @@ PARADA = 10.0  # s: lo que se deja terminar a las llamadas en curso al parar (Do
 
 
 def crear_servidor(
-    a: Ajustes, maquetar: Callable[[], IMaquetarInformeUseCase]
+    a: Ajustes, maquetar: Callable[[], IMaquetarInformeUseCase], validador: ValidadorDeTokens | None = None
 ) -> tuple[grpc.aio.Server, health.aio.HealthServicer, int]:
-    """El servidor montado y sin arrancar, con el puerto en el que escucha (con "…:0", uno libre: los tests)."""
+    """El servidor montado y sin arrancar, con el puerto en el que escucha (con "…:0", uno libre: los tests).
+    `validador`: el de los tokens (por defecto, contra el JWKS de `a.jwks_url`; los tests pasan uno con sus claves)."""
+    validador = validador or container.validador_de_tokens()
     servidor = grpc.aio.server(
         # Load shedding: con `concurrentes` llamadas en curso, la siguiente recibe RESOURCE_EXHAUSTED sin esperar
         maximum_concurrent_rpcs=a.concurrentes,
         # Primero la traza (también la de una llamada rechazada) y después quién llama
-        interceptors=[*telemetria.interceptores(), SecretoCompartido(a.secreto.get_secret_value())],
+        interceptors=[*telemetria.interceptores(), TokenDeServicio(validador)],
     )
     servicer = MaquetadorServicer(maquetar, tiempo_minimo=a.tiempo_minimo, trozo=a.trozo)
     pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
```

**`claves()` con `lru_cache`**: una por proceso, porque la caché del JWKS vive en ella. **El validador, un parámetro de `crear_servidor`**: los tests pasan uno con las claves de su AS de mentira.

Si hiciste el ejercicio 3 del 118, `scripts/medir_carga.py` monta su propio servidor con un secreto, y `Ajustes` ya no tiene `secreto` ni `entorno`: pásale un validador con una clave propia y un *token* firmado con ella (sin JWKS: `SuClave` devuelve la pública):

```diff
diff --git a/maquetador/scripts/medir_carga.py b/maquetador/scripts/medir_carga.py
--- a/maquetador/scripts/medir_carga.py
+++ b/maquetador/scripts/medir_carga.py
@@ -16,6 +16,8 @@ import time
 from collections import defaultdict
 
 import grpc
+import jwt
+from cryptography.hazmat.primitives.asymmetric import rsa
 from grpc_health.v1 import health_pb2
 
 from maquetador.ajustes import Ajustes
@@ -25,9 +27,23 @@ from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maqueta
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from maquetador.infrastructure.grpc.servidor import crear_servidor, marcar
 from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos
+from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
+
+# El servidor es de este script: un emisor de mentira con su clave, y un token suyo (módulo 119)
+EMISOR, AUDIENCIA = "http://medir-carga", "https://maquetador.gastos.internal"
+_CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
+_CLAIMS = {"iss": EMISOR, "sub": "medir", "client_id": "medir", "aud": AUDIENCIA, "scope": "maquetador:maquetar"}
+_CLAIMS |= {"iat": int(time.time()), "exp": int(time.time()) + 3600, "jti": "medir-carga"}
+AUTORIZADO = (("authorization", "Bearer " + jwt.encode(_CLAIMS, _CLAVE, "RS256", headers={"typ": "at+jwt"})),)
+
+
+class SuClave:
+    """Las «claves del emisor» del script: la pública de su clave, sin JWKS."""
+
+    def clave(self, _token):
+        return _CLAVE.public_key()
+
 
-SECRETO = "medir-carga"  # el servidor es de este script: un secreto cualquiera
-AUTORIZADO = (("authorization", f"Bearer {SECRETO}"),)
 PETICION = pb.MaquetarInformeRequest(
     datos=pb.DatosDelInforme(
         hogar="Casa",
@@ -79,16 +95,18 @@ async def una(stub, deadline) -> tuple[str, float]:
 async def medir(a: argparse.Namespace) -> None:
     generador = Contador(a.procesos)
     generador.calentar()
-    ajustes = Ajustes(  # _env_file=None: sin leer maquetador/.env
+    ajustes = Ajustes(
         _env_file=None,
         direccion="127.0.0.1:0",
         concurrentes=a.concurrentes,
         procesos=a.procesos,
-        secreto=SECRETO,
-        entorno="desarrollo",
+        emisor=EMISOR,
+        jwks_url="http://medir-carga/jwks",  # no se pide: SuClave
     )
     servidor, salud, puerto = crear_servidor(
-        ajustes, lambda: MaquetarInformeUseCase(generador=generador, reloj=RelojSistema(ajustes.zona_horaria))
+        ajustes,
+        lambda: MaquetarInformeUseCase(generador=generador, reloj=RelojSistema(ajustes.zona_horaria)),
+        ValidadorDeTokens(SuClave(), emisor=EMISOR, audiencia=AUDIENCIA),
     )
     await servidor.start()
     await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
```

### 4.6 Los tests del maquetador

Un AS de mentira para los tests: su clave, su JWKS **servido por HTTP de verdad** (un `ThreadingHTTPServer` en un puerto libre) y los *tokens* que firmaría, con lo que cada test quiera cambiar.

```diff
diff --git a/maquetador/tests/infrastructure/conftest.py b/maquetador/tests/infrastructure/conftest.py
index 2bd0456..f0c3779 100644
--- a/maquetador/tests/infrastructure/conftest.py
+++ b/maquetador/tests/infrastructure/conftest.py
@@ -1,12 +1,80 @@
+import json
+import threading
+import time
+import uuid
 from datetime import datetime
+from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
 from zoneinfo import ZoneInfo
 
+import jwt
 import pypdfium2 as pdfium
 import pytest
+from cryptography.hazmat.primitives import serialization
+from cryptography.hazmat.primitives.asymmetric import rsa
+
+from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
 
 GENERADO = datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid"))
-SECRETO = "secreto-de-los-tests-de-32-caracteres"
-AUTORIZADO = (("authorization", f"Bearer {SECRETO}"),)
+
+# ── Módulo 119: el authorization server de los tests (su clave, su JWKS y los tokens que firmaría) ──
+EMISOR = "http://localhost:8000/api/oauth"
+AUDIENCIA = "https://maquetador.gastos.internal"
+KID = "clave-de-los-tests"
+
+
+def nueva_clave() -> str:
+    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
+    return clave.private_bytes(
+        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
+    ).decode()
+
+
+CLAVE = nueva_clave()
+
+
+def jwks(*claves: tuple[str, str]) -> dict:
+    """El JWKS del servidor: (kid, pem privado) → la pública de cada una."""
+    claves = claves or ((KID, CLAVE),)
+    publicas = []
+    for kid, pem in claves:
+        publica = serialization.load_pem_private_key(pem.encode(), None).public_key()
+        publicas.append(json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(publica)) | {"kid": kid, "alg": "RS256"})
+    return {"keys": publicas}
+
+
+def token(*, scope="maquetador:maquetar", clave=CLAVE, kid=KID, typ="at+jwt", alg="RS256", vida=3600, **claims) -> str:
+    """Un JWT de servicio como los del 119 (oauth/infrastructure/server/tokens_de_servicio.py). `claims` cambia (o, con
+    None, quita) cualquiera."""
+    ahora = int(time.time())
+    base = {"iss": EMISOR, "sub": "gastos-backend", "client_id": "gastos-backend", "aud": AUDIENCIA, "scope": scope}
+    base |= {"iat": ahora, "exp": ahora + vida, "jti": uuid.uuid4().hex} | claims
+    base = {k: v for k, v in base.items() if v is not None}
+    return jwt.encode(base, clave if alg != "none" else None, algorithm=alg, headers={"typ": typ, "kid": kid})
+
+
+def autorizado(**cambios) -> tuple[tuple[str, str], ...]:
+    return (("authorization", f"Bearer {token(**cambios)}"),)
+
+
+AUTORIZADO = autorizado()
+
+
+class ClavesFijas:
+    """Lo que hace ClavesDelEmisor, con un JWKS fijo y sin red: la pública del kid del token."""
+
+    def __init__(self, conjunto: dict | None = None):
+        self.conjunto = jwt.PyJWKSet.from_dict(conjunto or jwks())
+
+    def clave(self, token_: str):
+        kid = jwt.get_unverified_header(token_).get("kid")
+        for clave in self.conjunto.keys:
+            if clave.key_id == kid:
+                return clave.key
+        raise jwt.PyJWKClientError(f"kid {kid!r} desconocido")
+
+
+def validador(claves=None) -> ValidadorDeTokens:
+    return ValidadorDeTokens(claves or ClavesFijas(), emisor=EMISOR, audiencia=AUDIENCIA)
 
 
 def texto_pdf(contenido: bytes) -> str:
@@ -21,3 +89,38 @@ def texto_pdf(contenido: bytes) -> str:
 @pytest.fixture
 def generado():
     return GENERADO
+
+
+class Emisor:
+    """El JWKS del authorization server por HTTP, en un puerto libre (módulo 119). `conjunto` y `caido`, a gusto."""
+
+    def __init__(self):
+        self.conjunto, self.peticiones, self.caido = jwks(), 0, False
+        emisor = self
+
+        class Manejador(BaseHTTPRequestHandler):
+            def do_GET(self):  # noqa: N802
+                emisor.peticiones += 1
+                if emisor.caido:
+                    self.send_response(503)
+                    self.end_headers()
+                    return
+                cuerpo = json.dumps(emisor.conjunto).encode()
+                self.send_response(200)
+                self.send_header("Content-Type", "application/json")
+                self.end_headers()
+                self.wfile.write(cuerpo)
+
+            def log_message(self, *args):
+                pass
+
+        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
+        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
+        self.url = f"http://127.0.0.1:{self.servidor.server_port}/jwks.json"
+
+
+@pytest.fixture
+def emisor():
+    e = Emisor()
+    yield e
+    e.servidor.shutdown()
```

`ClavesDelEmisor` contra ese servidor: la caché, la recarga por `kid` nuevo (como mucho una cada 30 s), *stale-if-error* y la excepción sin claves:

```python
# maquetador/tests/infrastructure/security/test_claves_del_emisor.py
"""ClavesDelEmisor (módulo 119): el JWKS con caché, una recarga por kid desconocido cada 30 s y stale-if-error. Contra
un servidor HTTP de verdad en un puerto libre."""

import jwt
import pytest

from maquetador.infrastructure.security import claves_del_emisor
from maquetador.infrastructure.security.claves_del_emisor import ClavesDelEmisor
from tests.infrastructure.conftest import CLAVE, KID, jwks, nueva_clave, token  # (la fixture emisor, de conftest)


def test_la_clave_del_kid_y_la_cache(emisor):
    claves = ClavesDelEmisor(emisor.url)
    claves.clave(token())
    claves.clave(token())
    assert emisor.peticiones == 1


def test_un_kid_nuevo_recarga_pero_como_mucho_una_vez_cada_30_s(emisor, monkeypatch):
    reloj = [1000.0]
    monkeypatch.setattr(claves_del_emisor.time, "monotonic", lambda: reloj[0])
    claves = ClavesDelEmisor(emisor.url)
    claves.clave(token())
    nueva = nueva_clave()
    emisor.conjunto = jwks((KID, CLAVE), ("rotada", nueva))  # el servidor rota: publica la nueva
    assert claves.clave(token(clave=nueva, kid="rotada"))  # se recoge en el acto
    assert emisor.peticiones == 2
    for _ in range(5):  # kids inventados justo después: ya se recargó hace menos de 30 s, no se vuelve a pedir
        with pytest.raises(jwt.PyJWKClientError):
            claves.clave(token(kid="inventado"))
    assert emisor.peticiones == 2
    reloj[0] += 31
    for _ in range(5):  # pasados los 30 s, una recarga (y solo una)
        with pytest.raises(jwt.PyJWKClientError):
            claves.clave(token(kid="inventado"))
    assert emisor.peticiones == 3


def test_si_el_emisor_cae_se_siguen_usando_las_ultimas(emisor):
    claves = ClavesDelEmisor(emisor.url)
    claves.clave(token())
    emisor.caido = True
    claves.jwk_set_cache.put(None)  # como si hubieran pasado los 5 minutos de la caché
    assert claves.clave(token())


def test_sin_claves_conocidas_y_el_emisor_caido_la_excepcion_sube(emisor):
    emisor.caido = True
    with pytest.raises(jwt.PyJWKClientConnectionError):
        ClavesDelEmisor(emisor.url).clave(token())
```

Los ajustes, sin el secreto, y el proceso entero con un emisor HTTP:

```diff
diff --git a/maquetador/tests/infrastructure/security/test_ajustes.py b/maquetador/tests/infrastructure/security/test_ajustes.py
index f67d150..0742fb7 100644
--- a/maquetador/tests/infrastructure/security/test_ajustes.py
+++ b/maquetador/tests/infrastructure/security/test_ajustes.py
@@ -1,28 +1,21 @@
-"""El secreto del maquetador (módulo 118): obligatorio y, fuera de desarrollo, ni el del repositorio ni uno corto."""
+"""Quién puede llamar al maquetador (módulo 119): sin el emisor y su JWKS, el servicio no arranca."""
 
 import pytest
 from pydantic import ValidationError
 
-from maquetador.ajustes import SECRETO_DE_DESARROLLO, Ajustes
+from maquetador.ajustes import Ajustes
 
 
-def test_sin_secreto_no_arranca(monkeypatch):
-    monkeypatch.delenv("MAQUETADOR_SECRETO", raising=False)
-    with pytest.raises(ValidationError, match="secreto"):
+def test_sin_emisor_ni_jwks_no_arranca(monkeypatch):
+    for variable in ("MAQUETADOR_EMISOR", "MAQUETADOR_JWKS_URL"):
+        monkeypatch.delenv(variable, raising=False)
+    with pytest.raises(ValidationError) as e:
         Ajustes(_env_file=None)
+    assert {error["loc"][0] for error in e.value.errors()} == {"emisor", "jwks_url"}
 
 
-def test_el_de_desarrollo_solo_en_desarrollo():
-    assert Ajustes(_env_file=None, entorno="desarrollo", secreto=SECRETO_DE_DESARROLLO)
-    with pytest.raises(ValidationError, match="el de desarrollo"):
-        Ajustes(_env_file=None, secreto=SECRETO_DE_DESARROLLO)  # sin decir el entorno: es de verdad
-
-
-def test_fuera_de_desarrollo_al_menos_32_caracteres():
-    with pytest.raises(ValidationError, match="32 caracteres"):
-        Ajustes(_env_file=None, secreto="corto")
-    assert Ajustes(_env_file=None, secreto="x" * 32).secreto.get_secret_value() == "x" * 32
-
-
-def test_el_secreto_no_sale_en_los_logs():
-    assert "x" * 32 not in repr(Ajustes(_env_file=None, secreto="x" * 32))  # SecretStr: '**********'
+def test_el_jwks_es_una_url_y_la_audiencia_la_del_maquetador():
+    with pytest.raises(ValidationError, match="jwks_url"):
+        Ajustes(_env_file=None, emisor="http://localhost:8000/api/oauth", jwks_url="jwks.json")
+    a = Ajustes(_env_file=None, emisor="http://e", jwks_url="http://web:8000/api/oauth/.well-known/jwks.json")
+    assert a.audiencia == "https://maquetador.gastos.internal"
```

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_proceso.py b/maquetador/tests/infrastructure/grpc/test_proceso.py
index 089461e..881db2f 100644
--- a/maquetador/tests/infrastructure/grpc/test_proceso.py
+++ b/maquetador/tests/infrastructure/grpc/test_proceso.py
@@ -1,5 +1,5 @@
 """El proceso entero, como en el contenedor (módulo 118): `python -m maquetador.grpc`, su healthcheck
-(`python -m maquetador.salud`) y la parada con SIGTERM."""
+(`python -m maquetador.salud`) y la parada con SIGTERM. Desde el 119, con el JWKS de un emisor de verdad (HTTP)."""
 
 import os
 import signal
@@ -9,10 +9,11 @@ import sys
 import time
 
 import grpc
+import pytest
 
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from tests.fakes.datos import datos_de_octubre
-from tests.infrastructure.conftest import AUTORIZADO, SECRETO, texto_pdf
+from tests.infrastructure.conftest import AUTORIZADO, EMISOR, autorizado, texto_pdf
 from tests.infrastructure.grpc.peticion import peticion
 
 
@@ -26,12 +27,13 @@ def salud(entorno) -> subprocess.CompletedProcess:
     return subprocess.run([sys.executable, "-m", "maquetador.salud"], env=entorno, capture_output=True, text=True)
 
 
-def test_arranca_responde_y_para_con_sigterm():
+def test_arranca_responde_y_para_con_sigterm(emisor):
     puerto = puerto_libre()
     entorno = os.environ | {
         "MAQUETADOR_DIRECCION": f"127.0.0.1:{puerto}",
         "MAQUETADOR_PROCESOS": "1",
-        "MAQUETADOR_SECRETO": SECRETO,
+        "MAQUETADOR_EMISOR": EMISOR,
+        "MAQUETADOR_JWKS_URL": emisor.url,
     }
     servidor = subprocess.Popen([sys.executable, "-m", "maquetador.grpc"], env=entorno, stderr=subprocess.PIPE)
     try:
@@ -46,6 +48,10 @@ def test_arranca_responde_y_para_con_sigterm():
                 peticion(datos_de_octubre()), timeout=20, metadata=AUTORIZADO
             )
             assert "Casa · Octubre 2026" in texto_pdf(b"".join(t.trozo for t in llamada))
+            with pytest.raises(grpc.RpcError) as e:  # un token para otro servicio
+                otra = autorizado(aud="https://estadisticas.gastos.internal")
+                list(pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(peticion(datos_de_octubre()), metadata=otra))
+            assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
     finally:
         servidor.send_signal(signal.SIGTERM)
         assert servidor.wait(timeout=15) == 0  # para ordenadamente: NOT_SERVING, termina lo que tenga y sale
```

Los rechazos del servidor gRPC, en los tests de ataque (§10.2).

## 5. Django manda el JWT al maquetador

### 5.1 El *client interceptor* y `MaquetadorGrpc`

`autorizacion.py` no cambia de forma: `cabecera()` ya era una función, y ahora devuelve `Bearer <JWT>`. Sigue siendo un *client interceptor* y no unas *call credentials* de gRPC, por lo que explicó el 118: gRPC no manda *call credentials* por un canal sin TLS.

```diff
diff --git a/backend/informes/infrastructure/grpc/autorizacion.py b/backend/informes/infrastructure/grpc/autorizacion.py
--- a/backend/informes/infrastructure/grpc/autorizacion.py
+++ b/backend/informes/infrastructure/grpc/autorizacion.py
@@ -1,12 +1,13 @@
-# informes/infrastructure/grpc/autorizacion.py — quién llama al maquetador: Django (módulo 118)
+# informes/infrastructure/grpc/autorizacion.py — quién llama al maquetador: Django (módulos 118 y 119)
 #
-# Un client interceptor que añade `authorization: <cabecera()>` a la metadata de cada llamada. `cabecera` es una función
-# y no un valor: hoy devuelve "Bearer <MAQUETADOR_SECRETO>"; en el módulo 119, un JWT de servicio que se renueva solo.
+# Un client interceptor que añade `authorization: <cabecera()>` a la metadata de cada llamada (también a los reintentos
+# de la retryPolicy). `cabecera` es una función: "Bearer <JWT de servicio>", con el token que se renueva solo.
 #
 # 🔎 No es grpc.metadata_call_credentials, que sería lo idiomático: gRPC solo manda call credentials por un canal
 # seguro, y por uno sin TLS la llamada falla con UNAUTHENTICATED «Established channel does not have a sufficient
 # security level to transfer call credential» (comprobado con grpcio 1.85.4; con local_channel_credentials funciona,
-# pero solo hacia 127.0.0.1, no de un contenedor a otro). Con el TLS del módulo 120, call credentials.
+# pero solo hacia 127.0.0.1, no de un contenedor a otro). Con el TLS del módulo 120, call credentials
+# por llamada (grpc.metadata_call_credentials, con credentials= en cada RPC).
 from collections import namedtuple
 from collections.abc import Callable
 
```

```diff
diff --git a/backend/informes/infrastructure/grpc/maquetador_grpc.py b/backend/informes/infrastructure/grpc/maquetador_grpc.py
--- a/backend/informes/infrastructure/grpc/maquetador_grpc.py
+++ b/backend/informes/infrastructure/grpc/maquetador_grpc.py
@@ -8,16 +8,20 @@
 #   maquetador caído en vez de esperar su deadline en cada petición;
 # - y los fallos traducidos a MaquetadorNoDisponibleException, que el resto de Django entiende.
 #
-# Quién llama: `authorization: Bearer <MAQUETADOR_SECRETO>` en cada llamada (autorizacion.py). Un secreto compartido y,
-# sin TLS, en claro por la red interna: en este módulo el maquetador solo existe en desarrollo (prod.py no deja usarlo).
-# En el 119 la cabecera lleva un JWT de servicio, y en el 120 el canal va con mTLS.
+# Quién llama (módulo 119): `authorization: Bearer <JWT de servicio>` en cada llamada (autorizacion.py). El token es de
+# gastos-backend para la audiencia del maquetador, con el scope maquetador:maquetar (ITokenDeServicio, de core: caché y
+# renovación). Si el maquetador lo rechaza (UNAUTHENTICATED: caducado, de una clave que ya no se publica…), se tira y
+# se repite UNA vez con uno nuevo. Sin TLS, el token va en claro por la red interna hasta el mTLS del 120.
 import json
 import logging
 import os
 import threading
+import time
 
 import grpc
 
+from core.application.ports.i_token_de_servicio import ITokenDeServicio
+from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
 from informes.application.ports.i_maquetador import IMaquetador
@@ -52,6 +56,7 @@ CONFIGURACION = {
     ]
 }
 TRANSITORIOS = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.RESOURCE_EXHAUSTED}
+SCOPES = frozenset({"maquetador:maquetar"})
 
 
 class Canales:
@@ -84,14 +89,20 @@ canales = Canales()  # el objeto sí al importar: vacío, no abre nada
 
 
 class MaquetadorGrpc(IMaquetador):
-    def __init__(self, destino: str, *, timeout: float, circuito: CircuitBreaker, secreto: str, zona_horaria: str = ""):
+    def __init__(
+        self,
+        destino: str,
+        *,
+        timeout: float,
+        circuito: CircuitBreaker,
+        tokens: ITokenDeServicio,
+        audiencia: str,
+        zona_horaria: str = "",
+    ):
         self.destino, self.timeout, self.circuito = destino, timeout, circuito
-        self._secreto = secreto  # nunca en un log ni en una excepción
+        self.tokens, self.audiencia = tokens, audiencia  # el token, nunca en un log ni en una excepción
         self.zona_horaria = zona_horaria  # ejercicio 2: la del «Generado el …» (TIME_ZONE, como el local)
 
-    def _cabecera(self) -> str:
-        return f"Bearer {self._secreto}"
-
     def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes:
         peticion = a_peticion(datos, idioma, self.zona_horaria)
         try:
@@ -100,14 +111,29 @@ class MaquetadorGrpc(IMaquetador):
             raise MaquetadorNoDisponibleException(f"{self.destino}: circuito abierto") from e
 
     def _maquetar(self, peticion: pb.MaquetarInformeRequest) -> bytes:
+        limite = time.monotonic() + self.timeout  # el deadline de todo: también el intento con el token nuevo
+        for intento in (1, 2):
+            token = self._token()
+            try:
+                # timeout: el deadline de la llamada entera, reintentos incluidos. Los trozos se juntan según llegan
+                stub = canales.stub(self.destino, lambda token=token: f"Bearer {token}")
+                trozos = stub.MaquetarInforme(peticion, timeout=max(0.0, limite - time.monotonic()))
+                return b"".join(t.trozo for t in trozos)
+            except grpc.RpcError as e:
+                if e.code() is grpc.StatusCode.UNAUTHENTICATED and intento == 1:
+                    self.tokens.descartar(self.audiencia, SCOPES, token)  # ya no vale: otro, una vez
+                    continue
+                if e.code() not in TRANSITORIOS:
+                    # INVALID_ARGUMENT, UNAUTHENTICATED dos veces (otro emisor u otra audiencia en los dos lados),
+                    # PERMISSION_DENIED (falta el scope), INTERNAL…: un error de configuración o de código, no de
+                    # disponibilidad. Ni se reintenta ni abre el circuito: un 500
+                    raise
+                logger.warning("Maquetador %s: %s (%s)", self.destino, e.code().name, e.details())
+                raise MaquetadorNoDisponibleException(f"{self.destino}: {e.code().name}") from e
+        raise AssertionError("inalcanzable")  # pragma: no cover
+
+    def _token(self) -> str:
         try:
-            # timeout: el deadline de la llamada entera, reintentos incluidos. Los trozos se juntan según llegan
-            trozos = canales.stub(self.destino, self._cabecera).MaquetarInforme(peticion, timeout=self.timeout)
-            return b"".join(t.trozo for t in trozos)
-        except grpc.RpcError as e:
-            if e.code() not in TRANSITORIOS:
-                # INVALID_ARGUMENT, UNAUTHENTICATED (el secreto de los dos lados no coincide), INTERNAL…: un error de
-                # configuración o de código, no de disponibilidad. Ni se reintenta ni abre el circuito: un 500
-                raise
-            logger.warning("Maquetador %s: %s (%s)", self.destino, e.code().name, e.details())
-            raise MaquetadorNoDisponibleException(f"{self.destino}: {e.code().name}") from e
+            return self.tokens.token(self.audiencia, SCOPES)
+        except TokenDeServicioNoDisponibleException as e:  # sin token no se puede llamar: como si no estuviera
+            raise MaquetadorNoDisponibleException(f"{self.destino}: sin token de servicio") from e
```

- **El *token* se pide en cada llamada a `_maquetar`** (casi siempre sale de la caché) y la `lambda token=token:` lo fija para esa llamada: la *retry policy* del canal repite la llamada con la misma *metadata*, también el *token* (hay un test).
- **`UNAUTHENTICATED` una vez → `descartar` y otro intento con un *token* nuevo, dentro del mismo *deadline***: `limite` se calcula al empezar y el segundo intento recibe solo lo que queda. Dos veces seguidas es configuración (otro emisor u otra audiencia en un lado): `grpc.RpcError`, un 500, ni reintento ni circuito.
- **Sin *token* (el AS no contesta), `MaquetadorNoDisponibleException`**: para Django es lo mismo que un maquetador caído (cuenta para el circuito y la tarea reintenta). `PERMISSION_DENIED` es configuración.

### 5.2 El *composition root*

El *adapter* recibe el `ITokenDeServicio` del proceso y la audiencia del maquetador (sin secreto que comprobar). Más abajo, en el mismo *diff*, el *adapter* de estadísticas del §7:

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,10 +1,10 @@
-# informes/infrastructure/container.py — composition root de los informes (módulos 88 y 118)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118 y 119)
 from django.conf import settings
-from django.core.exceptions import ImproperlyConfigured
 
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
+from core.infrastructure.identidad.fabrica import tokens_de_servicio
 from informes.application.generar_informe_use_case.generar_informe_use_case import GenerarInformeUseCase
 from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
 from informes.application.listar_hogares_sin_informe_use_case.i_listar_hogares_sin_informe_use_case import (
@@ -19,12 +19,14 @@ from informes.application.obtener_informe_use_case.i_obtener_informe_use_case im
 from informes.application.obtener_informe_use_case.obtener_informe_use_case import ObtenerInformeUseCase
 from informes.application.pedir_informe_use_case.i_pedir_informe_use_case import IPedirInformeUseCase
 from informes.application.pedir_informe_use_case.pedir_informe_use_case import PedirInformeUseCase
+from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.application.ports.i_maquetador import IMaquetador
 from informes.application.ver_vista_previa_use_case.i_ver_vista_previa_use_case import IVerVistaPreviaUseCase
 from informes.application.ver_vista_previa_use_case.ver_vista_previa_use_case import VerVistaPreviaUseCase
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
 from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
+from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
@@ -49,8 +51,6 @@ def maquetador(*, timeout: float | None = None, sombra: bool = True) -> IMaqueta
 
 def _grpc(timeout: float | None) -> MaquetadorGrpc:
     destino = settings.MAQUETADOR_GRPC_DESTINO
-    if not settings.MAQUETADOR_SECRETO:
-        raise ImproperlyConfigured("INFORMES_MAQUETADOR=grpc necesita MAQUETADOR_SECRETO (el del maquetador)")
     return MaquetadorGrpc(
         destino,
         timeout=timeout or settings.MAQUETADOR_GRPC_TIMEOUT,
@@ -58,11 +58,29 @@ def _grpc(timeout: float | None) -> MaquetadorGrpc:
         circuito=CircuitBreaker(
             f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
         ),
-        secreto=settings.MAQUETADOR_SECRETO,
+        # Módulo 119: quién llama. Sin la clave de gastos-backend, ImproperlyConfigured (no hay llamada sin identidad)
+        tokens=tokens_de_servicio(),
+        audiencia=settings.MAQUETADOR_AUDIENCIA,
         zona_horaria=settings.TIME_ZONE,  # ejercicio 2 del 118: la misma que usa el adapter local
     )
 
 
+# ── La sección de estadísticas (módulo 119): INFORMES_ESTADISTICAS_URL ──
+def estadisticas() -> IEstadisticasDelInforme | None:
+    """El servicio de estadísticas por REST, o None si no está configurado (el informe sale sin la sección)."""
+    url = settings.INFORMES_ESTADISTICAS_URL
+    if not url:
+        return None
+    return EstadisticasPorHttp(
+        url,
+        tokens=tokens_de_servicio(),
+        audiencia=settings.ESTADISTICAS_AUDIENCIA,
+        # Uno por destino: 5 fallos seguidos → 30 s sin llamarlo (los informes salen sin la sección, sin esperar)
+        circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
+        timeout=settings.INFORMES_ESTADISTICAS_TIMEOUT,
+    )
+
+
 def pedir_informe() -> IPedirInformeUseCase:
     return PedirInformeUseCase(eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(), reloj=RelojDjango())
 
@@ -75,6 +93,7 @@ def generar_informe() -> IGenerarInformeUseCase:
         eventos=PublicadorEventosDjango(),
         uow=UnidadDeTrabajoDjango(),
         reloj=RelojDjango(),
+        estadisticas=estadisticas(),  # módulo 119; la vista previa no la lleva (con una persona delante: el 123)
     )
 
 
```

### 5.3 Los tests

El servidor gRPC de prueba del 118 guarda la cabecera `authorization` de cada llamada y responde `UNAUTHENTICATED` a las cabeceras que el test le diga (`rechaza`). Los tests del *adapter* comprueban el *token* en las tres llamadas de un `UNAVAILABLE` × 2, el `descartar` y el segundo intento, el error de configuración tras dos rechazos y el "sin *token*" sin llamar. Y los campos 4 y 5 en el mensaje (§8):

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
index b0cbaca..c050e12 100644
--- a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
+++ b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
@@ -22,7 +22,7 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
         self.peticiones: list[pb.MaquetarInformeRequest] = []
         self.deadlines: list[float | None] = []  # lo que le quedaba a cada una al llegar
         self.autorizaciones: list[str | None] = []  # la cabecera authorization de cada una
-        self.exige: str | None = None  # si se pone, lo que tiene que traer authorization (si no, UNAUTHENTICATED)
+        self.rechaza: set[str] = set()  # las cabeceras authorization que responde con UNAUTHENTICATED
         self._lock = threading.Lock()
 
     def MaquetarInforme(self, request, context):  # noqa: N802 — el nombre del RPC
@@ -32,8 +32,8 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
             autorizacion = dict(context.invocation_metadata()).get("authorization")
             self.autorizaciones.append(autorizacion)
             fallo = self.fallos.pop(0) if self.fallos else None
-        if self.exige is not None and autorizacion != self.exige:
-            context.abort(grpc.StatusCode.UNAUTHENTICATED, "de prueba: no es el secreto")
+        if autorizacion in self.rechaza:
+            context.abort(grpc.StatusCode.UNAUTHENTICATED, "de prueba: el token de servicio no vale")
         if fallo is not None:
             context.abort(fallo, f"de prueba: {fallo.name}")
         time.sleep(self.tarda)
```

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
--- a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
+++ b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
@@ -13,6 +13,7 @@ import pytest
 from django.core.cache import cache
 
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.domain.read_models.datos_del_informe import (
     CategoriaDelInforme,
@@ -25,7 +26,7 @@ from informes.infrastructure.grpc import maquetador_grpc
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.tests.infrastructure.grpc.servidor_de_prueba import arrancar
 
-SECRETO = "secreto-de-los-tests-de-32-caracteres"
+MAQUETADOR = "https://maquetador.gastos.internal"
 U, D, X = grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.RESOURCE_EXHAUSTED
 
 
@@ -41,11 +42,12 @@ def servidor():
     s.stop(None)
 
 
-def adapter(destino, *, timeout=5.0, umbral=5, secreto=SECRETO) -> MaquetadorGrpc:
+def adapter(destino, *, timeout=5.0, umbral=5, tokens=None) -> MaquetadorGrpc:
     circuito = CircuitBreaker(
         f"maquetador:{destino}", umbral=umbral, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
     )
-    return MaquetadorGrpc(destino, timeout=timeout, circuito=circuito, secreto=secreto)
+    tokens = tokens or TokensDeServicioFake()
+    return MaquetadorGrpc(destino, timeout=timeout, circuito=circuito, tokens=tokens, audiencia=MAQUETADOR)
 
 
 def datos() -> DatosDelInforme:
@@ -81,6 +83,23 @@ def test_manda_los_datos_tipados_y_junta_los_trozos(servidor):
     assert not p.datos.movimientos[1].HasField("categoria")  # optional: None no es ""
 
 
+def test_modulo_119_las_estadisticas_viajan_en_los_campos_nuevos(servidor):
+    from dataclasses import replace
+
+    from informes.tests.fakes.estadisticas_fake import estadisticas_de_octubre
+
+    servicer, destino = servidor
+    adapter(destino).pdf(replace(datos(), estadisticas=estadisticas_de_octubre()))
+    adapter(destino).pdf(replace(datos(), estadisticas_no_disponibles=True))
+    adapter(destino).pdf(datos())
+
+    con, no_disponibles, sin = (p.datos for p in servicer.peticiones)
+    assert [(m.mes.mes, m.gastos.valor) for m in con.estadisticas.tendencia][-1] == (10, "1254.50")
+    assert (con.estadisticas.dia_de_mas_gasto.dia, con.estadisticas.dia_de_mas_gasto.gasto_medio.valor) == (5, "72.30")
+    assert not no_disponibles.HasField("estadisticas") and no_disponibles.estadisticas_no_disponibles
+    assert not sin.HasField("estadisticas") and not sin.estadisticas_no_disponibles  # como el Django del 118
+
+
 def test_el_deadline_viaja_con_la_llamada(servidor):
     servicer, destino = servidor
     adapter(destino, timeout=4.0).pdf(datos())
@@ -212,23 +231,43 @@ def test_un_proceso_nuevo_no_usa_los_canales_del_padre(servidor, monkeypatch):
     assert canales._canales[destino] is not canal
 
 
-# ── Quién llama ──
-def test_cada_llamada_lleva_el_secreto_tambien_los_reintentos(servidor):
+# ── Quién llama (módulo 119): el token de servicio ──
+def test_cada_llamada_lleva_el_token_de_servicio_tambien_los_reintentos(servidor):
     servicer, destino = servidor
     servicer.fallos = [U, U]
-    adapter(destino).pdf(datos())
-    assert servicer.autorizaciones == [f"Bearer {SECRETO}"] * 3
+    tokens = TokensDeServicioFake()
+    adapter(destino, tokens=tokens).pdf(datos())
+    assert servicer.autorizaciones == ["Bearer token-1"] * 3
+    assert tokens.pedidos == [(MAQUETADOR, frozenset({"maquetador:maquetar"}))]  # su audiencia y su scope
 
 
-def test_un_secreto_que_no_es_el_suyo_es_un_error_de_configuracion(servidor):
-    """UNAUTHENTICATED no es «no disponible»: ni se reintenta ni abre el circuito (un 500 que hay que mirar)."""
+def test_un_token_rechazado_se_tira_y_se_repite_una_vez_con_otro(servidor):
     servicer, destino = servidor
-    servicer.exige = f"Bearer {SECRETO}"
-    a = adapter(destino, umbral=1, secreto="otro")
+    servicer.rechaza = {"Bearer token-1"}
+    tokens = TokensDeServicioFake()
+    assert adapter(destino, tokens=tokens).pdf(datos()) == b"%PDF-1.7 de prueba"
+    assert servicer.autorizaciones == ["Bearer token-1", "Bearer token-2"] and tokens.descartados == ["token-1"]
+
+
+def test_rechazado_dos_veces_es_un_error_de_configuracion(servidor):
+    """Otro emisor, otra audiencia, otra clave en los dos lados: con un token nuevo tampoco. Ni se reintenta más ni
+    abre el circuito (un 500 que hay que mirar)."""
+    servicer, destino = servidor
+    servicer.rechaza = {"Bearer token-1", "Bearer token-2"}
+    a = adapter(destino, umbral=1)
 
     with pytest.raises(grpc.RpcError) as e:
         a.pdf(datos())
 
-    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and len(servicer.peticiones) == 1
+    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and len(servicer.peticiones) == 2
     assert not a.circuito.abierto
-    assert adapter(destino).pdf(datos()) == b"%PDF-1.7 de prueba"  # con el bueno, sí
+
+
+def test_sin_token_de_servicio_el_maquetador_no_esta_disponible(servidor):
+    servicer, destino = servidor
+    tokens = TokensDeServicioFake()
+    tokens.caido = True
+    with pytest.raises(MaquetadorNoDisponibleException) as e:
+        adapter(destino, tokens=tokens).pdf(datos())
+    assert e.value.motivo.endswith("sin token de servicio")
+    assert servicer.peticiones == []  # ni se llama
```

La vista previa manda un JWT de `gastos-backend` con el `aud` y el *scope* del maquetador:

```diff
diff --git a/backend/informes/tests/infrastructure/api/v1/test_vista_previa.py b/backend/informes/tests/infrastructure/api/v1/test_vista_previa.py
index e9fd4cd..f4404b8 100644
--- a/backend/informes/tests/infrastructure/api/v1/test_vista_previa.py
+++ b/backend/informes/tests/infrastructure/api/v1/test_vista_previa.py
@@ -2,6 +2,7 @@
 
 import socket
 
+import jwt
 import pytest
 from django.core.cache import cache
 
@@ -38,7 +39,7 @@ def test_ni_de_otro_hogar_ni_de_un_mes_futuro(hogar_con_datos, cliente):
     assert cliente(roles["lector"]).get(url(hogar, "2026-13")).status_code == 404
 
 
-def test_por_grpc(hogar_con_datos, cliente, settings):
+def test_por_grpc(hogar_con_datos, cliente, settings, gastos_backend):
     servidor, servicer, destino = arrancar()
     settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_GRPC_DESTINO = "grpc", destino
     hogar, roles = hogar_con_datos
@@ -49,11 +50,17 @@ def test_por_grpc(hogar_con_datos, cliente, settings):
 
     assert r.status_code == 200 and b"".join(r.streaming_content) == b"%PDF-1.7 de prueba"
     assert servicer.peticiones[0].datos.hogar == "Piso Ruzafa"
-    assert servicer.autorizaciones == ["Bearer secreto-de-los-tests-de-32-caracteres"]  # MAQUETADOR_SECRETO
+    (autorizacion,) = servicer.autorizaciones  # módulo 119: el JWT de gastos-backend para el maquetador
+    claims = jwt.decode(autorizacion.removeprefix("Bearer "), options={"verify_signature": False})
+    assert (claims["client_id"], claims["aud"], claims["scope"]) == (
+        "gastos-backend",
+        "https://maquetador.gastos.internal",
+        "maquetador:maquetar",
+    )
     assert 4.0 < servicer.deadlines[0] <= 6.0  # MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA: hay alguien esperando
 
 
-def test_sin_maquetador_503_con_retry_after(hogar_con_datos, cliente, settings):
+def test_sin_maquetador_503_con_retry_after(hogar_con_datos, cliente, settings, gastos_backend):
     with socket.socket() as s:
         s.bind(("127.0.0.1", 0))
         settings.MAQUETADOR_GRPC_DESTINO = f"127.0.0.1:{s.getsockname()[1]}"  # nadie escucha
```

Y el test de paridad del 118 (el PDF por gRPC dice lo mismo que el local) contra el **maquetador de verdad**, con un *token* del **AS de verdad** (la *fixture* `gastos_backend`) y su JWKS servido por HTTP; y un *token* de estadísticas que el maquetador real rechaza. Va en el §8.6, con la sección nueva.

## 6. Estadísticas: el *endpoint* interno

`GET /estadisticas/v1/interno/hogares/{id}/resumen-informe?mes=AAAA-MM`: lo que el informe mensual de un hogar lleva de estadísticas, para **otro servicio**, no para una persona.

### 6.1 Los ajustes

Otro emisor, otro JWKS y otra audiencia que los del JWT de la SPA: los *tokens* de servicio los emite el AS (`/api/oauth`), no simplejwt (`/api/v1/auth`).

```diff
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
index ccdb273..2dd01f0 100644
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -23,6 +23,11 @@ class Ajustes(BaseSettings):
     # Módulo 90: las claves públicas de Django, de su JWKS (con caché; un kid nuevo hace que se pidan otra vez)
     jwt_jwks_url: str = "http://localhost:8000/api/v1/auth/jwks/"
     jwt_issuer: str = "gastos"  # el ISSUER de SIMPLE_JWT
+    # Módulo 119: los endpoints internos (/v1/interno/), para otros servicios. Sus tokens son JWT de servicio (RFC
+    # 9068) del authorization server de Django: otro emisor y otras claves que los de la SPA
+    oauth_emisor: str = "http://localhost:8000/api/oauth"  # el `iss` exacto: OAUTH_ISSUER de Django
+    oauth_jwks_url: str = "http://localhost:8000/api/oauth/.well-known/jwks.json"
+    oauth_audiencia: str = "https://estadisticas.gastos.internal"  # el `resource` que pide Django: el `aud`
     # "Hoy" (el mes en curso, hasta qué día cuenta): en la zona del proyecto, como TIME_ZONE de Django. El contenedor
     # va en UTC: con date.today(), entre las 00:00 y las 02:00 de Madrid "hoy" sería ayer, y el día 1, el mes anterior
     zona_horaria: str = "Europe/Madrid"
```

### 6.2 El *use case*: un resumen por informe

Lo mismo que el servicio ya calcula para la SPA (la tendencia y el gasto medio por día de la semana), en **una** respuesta: una llamada por informe, no dos.

```python
# estadisticas/application/obtener_resumen_informe_use_case/dtos/obtener_resumen_informe_input_dto.py (módulo 119)
from pydantic import BaseModel, ConfigDict


class ObtenerResumenInformeInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    mes: str  # "2026-10": el mes del informe
```

```python
# estadisticas/application/obtener_resumen_informe_use_case/dtos/mes_del_resumen_output_dto.py (módulo 119)
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class MesDelResumenOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    mes: str  # "2026-10"
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal
```

```python
# estadisticas/application/obtener_resumen_informe_use_case/dtos/dia_de_mas_gasto_output_dto.py (módulo 119)
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class DiaDeMasGastoOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    dia: int  # 1 = lunes … 7 = domingo (ISO): el nombre lo pone quien lo enseña, en su idioma
    gasto_medio: Decimal
```

```python
# estadisticas/application/obtener_resumen_informe_use_case/dtos/resumen_informe_output_dto.py (módulo 119)
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from estadisticas.application.obtener_resumen_informe_use_case.dtos.dia_de_mas_gasto_output_dto import (
    DiaDeMasGastoOutputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.dtos.mes_del_resumen_output_dto import (
    MesDelResumenOutputDTO,
)


class ResumenInformeOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    mes: str
    ultimo_evento: datetime | None  # hasta dónde llega la proyección (consistencia eventual)
    tendencia: list[MesDelResumenOutputDTO]  # los 6 meses que terminan en `mes`, también los que no tienen nada
    dia_de_mas_gasto: DiaDeMasGastoOutputDTO | None  # None: el mes no tuvo gastos
```

```python
# estadisticas/application/obtener_resumen_informe_use_case/i_obtener_resumen_informe_use_case.py (módulo 119)
from abc import ABC, abstractmethod

from estadisticas.application.obtener_resumen_informe_use_case.dtos.obtener_resumen_informe_input_dto import (
    ObtenerResumenInformeInputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.dtos.resumen_informe_output_dto import (
    ResumenInformeOutputDTO,
)


class IObtenerResumenInformeUseCase(ABC):
    @abstractmethod
    async def ejecutar(self, entrada: ObtenerResumenInformeInputDTO) -> ResumenInformeOutputDTO: ...
```

```python
# estadisticas/application/obtener_resumen_informe_use_case/obtener_resumen_informe_use_case.py — lo que el informe
# mensual de Django lleva de estadísticas (módulo 119)
#
# Un use case de CONSULTA para otro SERVICIO, no para una persona: lo llama Django (gastos-backend) al generar el
# informe del día 1, sin nadie delante. Lo mismo que ya calcula el servicio (la tendencia y el gasto por día de la
# semana) en un solo resumen del mes: una llamada por informe, no dos.
from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.obtener_resumen_informe_use_case.dtos.dia_de_mas_gasto_output_dto import (
    DiaDeMasGastoOutputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.dtos.mes_del_resumen_output_dto import (
    MesDelResumenOutputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.dtos.obtener_resumen_informe_input_dto import (
    ObtenerResumenInformeInputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.dtos.resumen_informe_output_dto import (
    ResumenInformeOutputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.i_obtener_resumen_informe_use_case import (
    IObtenerResumenInformeUseCase,
)
from estadisticas.application.ports.i_reloj import IReloj
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery
from estadisticas.domain.services.medias_por_dia import gasto_medio_por_dia
from estadisticas.domain.vo.mes import Mes
from estadisticas.domain.vo.periodo import Periodo

MESES_DE_TENDENCIA = 6


class ObtenerResumenInformeUseCase(IObtenerResumenInformeUseCase):
    def __init__(
        self,
        *,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoQueryService,
        progreso: IProgresoQueryService,
        reloj: IReloj,
    ):
        self.uow = uow
        self.movimientos, self.progreso, self.reloj = movimientos, progreso, reloj

    @with_transaction
    async def ejecutar(self, entrada: ObtenerResumenInformeInputDTO) -> ResumenInformeOutputDTO:
        mes = Mes.desde_texto(entrada.mes)  # MesMalFormadoException: 422
        tendencia = await self.movimientos.tendencia(
            PeriodoDelHogarQuery(entrada.hogar_id, Periodo.de_meses(mes, MESES_DE_TENDENCIA))
        )
        del_mes = Periodo.de_meses_hasta_hoy(mes, 1, self.reloj.hoy())  # el mes en curso, solo hasta hoy
        medias = gasto_medio_por_dia(
            await self.movimientos.gasto_por_dia_de_la_semana(PeriodoDelHogarQuery(entrada.hogar_id, del_mes)), del_mes
        )
        dia, _, media = max(medias, key=lambda m: m[2])  # con empate, el primero de la semana
        return ResumenInformeOutputDTO(
            hogar_id=entrada.hogar_id,
            mes=str(mes),
            ultimo_evento=await self.progreso.ultimo_evento(),
            tendencia=[
                MesDelResumenOutputDTO(mes=m.mes, gastos=m.gastos, ingresos=m.ingresos, ahorro=m.ahorro)
                for m in tendencia
            ],
            dia_de_mas_gasto=DiaDeMasGastoOutputDTO(dia=dia, gasto_medio=media) if media > 0 else None,
        )
```

- **La tendencia, de los 6 meses que terminan en `mes`**; el día de más gasto, solo del mes, y **hasta hoy** si es el mes en curso (el reloj del servicio, en la zona del proyecto).
- **Un mes sin gastos no tiene día de más gasto** (`None`), en vez de un "lunes, 0,00 €".
- **El día va como número ISO** (1 = lunes … 7 = domingo): el nombre lo pone cada maquetador en el idioma del PDF.

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
index d814cba..b89bd51 100644
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -24,6 +24,7 @@ dependencies = [
 dev = [
     "httpx>=0.28.1",
     "import-linter>=2.15",
+    "pact-python>=4.2", # módulo 119: estadísticas verifica el pact de Django (provider)
     "pytest>=9.1.1",
     "ruff>=0.17.1",
 ]
@@ -95,4 +96,5 @@ modules = [
     "estadisticas.application.obtener_tendencia_use_case",
     "estadisticas.application.obtener_dias_semana_use_case",
     "estadisticas.application.obtener_sin_revisar_use_case",
+    "estadisticas.application.obtener_resumen_informe_use_case",
 ]
```

### 6.3 Quién llama: el validador y la dependencia de FastAPI

Las mismas comprobaciones que el maquetador (§4.3), en este servicio:

```python
# estadisticas/infrastructure/security/token_de_servicio.py — un JWT de servicio (RFC 9068) del authorization server de
# Gastos: quién llama cuando no es una persona (módulo 119)
#
# Las comprobaciones de RFC 9068 §4, en local, con la pública del JWKS del servidor (ClavesDeDjango, la misma clase que
# para los JWT de la SPA, con otra URL: son otras claves y otro emisor). `typ` = at+jwt es lo que impide que un ID token
# (firmado con la misma clave) pase por un access token; `aud`, que un token del maquetador valga aquí.
from dataclasses import dataclass

import jwt

TYPS = frozenset({"at+jwt", "application/at+jwt"})
ALGORITMOS = ["RS256"]
MARGEN = 5  # segundos


class TokenNoValido(Exception):  # noqa: N818 — el motivo va al log, no a quien llama
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True, slots=True)
class Servicio:
    client_id: str
    scopes: frozenset[str]
    jti: str


class ValidadorDeServicio:
    def __init__(self, claves: jwt.PyJWKClient, *, emisor: str, audiencia: str):
        self.claves, self.emisor, self.audiencia = claves, emisor, audiencia

    def validar(self, token: str) -> Servicio:
        """El servicio que llama, o TokenNoValido. PyJWKClientConnectionError sube: no se sabe (503)."""
        try:
            cabecera = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise TokenNoValido("no es un JWT") from None
        if str(cabecera.get("typ", "")).lower() not in TYPS:
            raise TokenNoValido(f"typ {cabecera.get('typ')!r}: no es un access token")
        if cabecera.get("alg") not in ALGORITMOS:
            raise TokenNoValido(f"alg {cabecera.get('alg')!r}")
        try:
            clave = self.claves.get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientConnectionError:
            raise
        except jwt.PyJWTError:
            raise TokenNoValido("kid desconocido") from None
        try:
            claims = jwt.decode(
                token,
                clave,
                algorithms=ALGORITMOS,
                audience=self.audiencia,
                issuer=self.emisor,
                leeway=MARGEN,
                options={"require": ["iss", "sub", "aud", "exp", "iat", "client_id", "jti"]},
            )
        except jwt.PyJWTError as e:
            raise TokenNoValido(type(e).__name__) from None
        return Servicio(str(claims["client_id"]), frozenset(str(claims.get("scope", "")).split()), str(claims["jti"]))
```

Y una dependencia de FastAPI por *scope* (`servicio_con("estadisticas:informes")`), que traduce cada fallo a su respuesta HTTP: 401 con `WWW-Authenticate: Bearer` si falta, 401 con `error="invalid_token"` si no vale, 503 si no se puede comprobar y 403 con `error="insufficient_scope"` si falta el *scope*:

```python
# estadisticas/infrastructure/api/dependencies/servicio_actual.py — quién llama a los endpoints internos: un SERVICIO,
# con su JWT de client credentials (módulo 119)
#
# Los endpoints de /v1/interno/ no son para personas: el JWT de la SPA no vale (otro emisor, otra audiencia y sin
# `typ: at+jwt`), ni el de un servicio para otra audiencia. Un fallo de autenticación es 401 con `invalid_token` (RFC
# 6750 §3.1: el cliente sabe que debe pedir otro), y la falta de scope, 403 con `insufficient_scope`.
import logging
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from estadisticas.infrastructure import container
from estadisticas.infrastructure.security.token_de_servicio import Servicio, TokenNoValido, ValidadorDeServicio

bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


def servicio_con(scope: str) -> Callable[..., Servicio]:
    """La dependencia de un endpoint interno: el servicio que llama, si su token vale y tiene `scope`."""

    def servicio_actual(
        credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        validador: Annotated[ValidadorDeServicio, Depends(container.validador_de_servicio)],
    ) -> Servicio:
        if credenciales is None:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Falta el token de servicio", {"WWW-Authenticate": "Bearer"}
            )
        try:
            servicio = validador.validar(credenciales.credentials)
        except TokenNoValido as e:
            logger.info("Token de servicio rechazado: %s", e.motivo)
            cabecera = {"WWW-Authenticate": 'Bearer error="invalid_token"'}
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "El token de servicio no vale", cabecera) from e
        except jwt.PyJWKClientConnectionError as e:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "No se pueden comprobar las credenciales ahora"
            ) from e
        if scope not in servicio.scopes:
            logger.info("%s sin el scope %s", servicio.client_id, scope)
            cabecera = {"WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{scope}"'}
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Falta el scope {scope}", cabecera)
        return servicio

    return servicio_actual
```

**`ClavesDeDjango`, la clase del 90, con otra URL**: es la misma lógica (caché, recarga por `kid`, *stale-if-error*), con las claves del AS en vez de las de simplejwt.

```diff
diff --git a/estadisticas/estadisticas/infrastructure/container.py b/estadisticas/estadisticas/infrastructure/container.py
index ac92675..961d45d 100644
--- a/estadisticas/estadisticas/infrastructure/container.py
+++ b/estadisticas/estadisticas/infrastructure/container.py
@@ -29,6 +29,12 @@ from estadisticas.application.obtener_dias_semana_use_case.i_obtener_dias_semana
 from estadisticas.application.obtener_dias_semana_use_case.obtener_dias_semana_use_case import (
     ObtenerDiasSemanaUseCase,
 )
+from estadisticas.application.obtener_resumen_informe_use_case.i_obtener_resumen_informe_use_case import (
+    IObtenerResumenInformeUseCase,
+)
+from estadisticas.application.obtener_resumen_informe_use_case.obtener_resumen_informe_use_case import (
+    ObtenerResumenInformeUseCase,
+)
 from estadisticas.application.obtener_sin_revisar_use_case.i_obtener_sin_revisar_use_case import (
     IObtenerSinRevisarUseCase,
 )
@@ -74,6 +80,7 @@ from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import Unida
 from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka
 from estadisticas.infrastructure.messaging.grupo_kafka import GrupoKafka
 from estadisticas.infrastructure.security.claves_de_django import ClavesDeDjango
+from estadisticas.infrastructure.security.token_de_servicio import ValidadorDeServicio
 from estadisticas.infrastructure.telemetry.trazas_otel import TrazasOTel
 
 
@@ -95,6 +102,18 @@ def emisor_jwt() -> str:
     return ajustes().jwt_issuer
 
 
+@lru_cache
+def claves_del_servidor_oauth() -> ClavesDeDjango:
+    """Módulo 119: las del authorization server (/api/oauth/.well-known/jwks.json), no las de la SPA. Una por
+    proceso."""
+    return ClavesDeDjango(ajustes().oauth_jwks_url)
+
+
+def validador_de_servicio() -> ValidadorDeServicio:
+    a = ajustes()
+    return ValidadorDeServicio(claves_del_servidor_oauth(), emisor=a.oauth_emisor, audiencia=a.oauth_audiencia)
+
+
 # ── Query services que usa la API fuera de un use case (permisos, salud y sesiones cerradas) ──
 @asynccontextmanager
 async def _con_su_transaccion[T: IDatabaseRepositorySQL](servicio: T) -> AsyncIterator[T]:
@@ -139,6 +158,14 @@ def obtener_sin_revisar(r: Reloj) -> IObtenerSinRevisarUseCase:
     )
 
 
+def obtener_resumen_informe(r: Reloj) -> IObtenerResumenInformeUseCase:
+    """Módulo 119: para Django (el informe del día 1), por /v1/interno/."""
+    movimientos, progreso = MovimientoQueryServiceSQL(), ProgresoQueryServiceSQL()
+    return ObtenerResumenInformeUseCase(
+        uow=UnidadDeTrabajoSQL(movimientos, progreso), movimientos=movimientos, progreso=progreso, reloj=r
+    )
+
+
 # ── Los use cases de comando (el consumidor y los comandos) ──
 def procesar_lote() -> IProcesarLoteUseCase:
     a = ajustes()
```

### 6.4 El *router* y el esquema de la respuesta

```python
# estadisticas/infrastructure/api/v1/routers/interno_router.py — GET /interno/hogares/{hogar_id}/resumen-informe
# (módulo 119)
#
# Para OTRO servicio (Django, al generar el informe del día 1), no para una persona: no hay usuario del que comprobar
# que es miembro del hogar. Es un *trusted subsystem*: estadísticas se fía de que gastos-backend solo pide los hogares
# que debe (por eso el scope es solo para él, y cada llamada queda en el log con quién la hizo). El riesgo, dicho: un
# fallo en Django daría acceso a cualquier hogar (confused deputy); con una persona delante, el 123 usa token exchange.
import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.application.obtener_resumen_informe_use_case.dtos.obtener_resumen_informe_input_dto import (
    ObtenerResumenInformeInputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.i_obtener_resumen_informe_use_case import (
    IObtenerResumenInformeUseCase,
)
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con
from estadisticas.infrastructure.api.v1.schemas.resumen_informe_schema import ResumenInforme
from estadisticas.infrastructure.security.token_de_servicio import Servicio

router = APIRouter(prefix="/interno", tags=["interno"])
logger = logging.getLogger("estadisticas.auditoria")


@router.get("/hogares/{hogar_id}/resumen-informe", response_model=ResumenInforme)
async def resumen_informe(
    hogar_id: int,
    mes: str,
    servicio: Annotated[Servicio, Depends(servicio_con("estadisticas:informes"))],
    caso: Annotated[IObtenerResumenInformeUseCase, Depends(container.obtener_resumen_informe)],
) -> ResumenInforme:
    """Lo que el informe mensual de un hogar lleva de estadísticas: la tendencia de 6 meses y el día de más gasto."""
    # La auditoría: quién (el client_id del token, nunca el token), qué hogar y qué mes, y el jti para cruzarlo con
    # los logs del authorization server
    logger.info(
        "resumen-informe hogar=%s mes=%s por %s (jti %s)",
        hogar_id,
        mes,
        servicio.client_id,
        servicio.jti,
        extra={"client_id": servicio.client_id, "hogar_id": hogar_id},
    )
    dto = await caso.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=hogar_id, mes=mes))
    return ResumenInforme.model_validate(dto, from_attributes=True)
```

```python
# estadisticas/infrastructure/api/v1/schemas/resumen_informe_schema.py (módulo 119)
#
# El contrato con Django (el informe mensual): lo comprueba Pact (backend/informes/tests/contratos/
# test_pact_estadisticas.py y tests/infrastructure/api/v1/test_pact_proveedor.py). Un campo nuevo no rompe a
# Django; quitar o cambiar uno, sí.
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from estadisticas.infrastructure.api.v1.schemas.mes_schema import Mes


class DiaDeMasGasto(BaseModel):
    dia: int  # 1 = lunes … 7 = domingo (ISO)
    gasto_medio: Decimal


class ResumenInforme(BaseModel):
    hogar_id: int
    mes: str  # "2026-10"
    ultimo_evento: datetime | None
    tendencia: list[Mes]  # los 6 meses que terminan en `mes`
    dia_de_mas_gasto: DiaDeMasGasto | None
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/v1/router.py b/estadisticas/estadisticas/infrastructure/api/v1/router.py
index 17e4ed4..c205bc7 100644
--- a/estadisticas/estadisticas/infrastructure/api/v1/router.py
+++ b/estadisticas/estadisticas/infrastructure/api/v1/router.py
@@ -6,6 +6,7 @@ from fastapi import APIRouter
 
 from estadisticas.infrastructure.api.v1.routers import (
     dias_semana_router,
+    interno_router,
     salud_router,
     sin_revisar_router,
     tendencia_router,
@@ -16,3 +17,4 @@ router.include_router(salud_router.router)
 router.include_router(tendencia_router.router)
 router.include_router(dias_semana_router.router)
 router.include_router(sin_revisar_router.router)
+router.include_router(interno_router.router)  # módulo 119: para otros servicios (el informe de Django)
```

- **Sin comprobación de miembro del hogar**: no hay persona. Es el *trusted subsystem* del §0, con su riesgo dicho en el comentario.
- **La auditoría**: quién (el `client_id`, nunca el *token*), qué hogar, qué mes y el `jti`, para cruzarlo con el *log* del AS. Es un INFO del *logger* `estadisticas.auditoria`, y sale con el `logging` que el `api.py` del servicio configura desde el 85. Con `extra`, los mismos datos como campos, para un *log* en JSON.
- **Los importes, `Decimal`**: FastAPI los serializa como texto (`"745.50"`), y así los espera Django (el contrato de Pact lo fija con una expresión regular).

### 6.5 Los tests

Un AS de mentira también aquí: otra clave, otro JWKS (el *fake* de `urllib` del 90 responde uno u otro según la URL), otro emisor y una *fixture* que firma *tokens* de servicio con lo que cada test quiera cambiar:

```diff
diff --git a/estadisticas/tests/infrastructure/conftest.py b/estadisticas/tests/infrastructure/conftest.py
index bbe9233..ebbef6d 100644
--- a/estadisticas/tests/infrastructure/conftest.py
+++ b/estadisticas/tests/infrastructure/conftest.py
@@ -40,6 +40,11 @@ def _par_de_claves() -> tuple[str, str]:
 PRIVADA, PUBLICA = _par_de_claves()
 OTRA_PRIVADA, _ = _par_de_claves()  # la de alguien que no es Django
 os.environ["JWT_JWKS_URL"] = "http://django.test/api/v1/auth/jwks/"
+# Módulo 119: el authorization server de Django (otra clave, otro JWKS, otro emisor) y sus tokens de servicio
+DEL_SERVIDOR, PUBLICA_DEL_SERVIDOR = _par_de_claves()
+EMISOR_OAUTH = "http://django.test/api/oauth"
+os.environ["OAUTH_JWKS_URL"] = f"{EMISOR_OAUTH}/.well-known/jwks.json"
+os.environ["OAUTH_EMISOR"] = EMISOR_OAUTH
 
 
 @pytest.fixture
@@ -64,6 +69,7 @@ def jwks(monkeypatch):
         return {**clave, "kid": kid, "alg": "RS256", "use": "sig"}
 
     estado = SimpleNamespace(keys=[jwk(PUBLICA, "clave-1")], pedidas=[], caido=False)
+    estado.del_servidor = [jwk(PUBLICA_DEL_SERVIDOR, "oidc-1")]  # módulo 119: /api/oauth/.well-known/jwks.json
     estado.publicar = lambda publica, kid: estado.keys.append(jwk(publica, kid))
 
     class Abridor:
@@ -74,12 +80,15 @@ def jwks(monkeypatch):
             estado.pedidas.append(1)
             if estado.caido:
                 raise URLError("Django no contesta")
-            return io.BytesIO(json.dumps({"keys": list(estado.keys)}).encode())
+            claves = estado.del_servidor if "/api/oauth/" in peticion.full_url else estado.keys
+            return io.BytesIO(json.dumps({"keys": list(claves)}).encode())
 
     monkeypatch.setattr("jwt.jwks_client.urllib.request.build_opener", lambda *handlers: Abridor())
     container.claves_jwt.cache_clear()  # una caché del JWKS nueva en cada test
+    container.claves_del_servidor_oauth.cache_clear()
     yield estado
     container.claves_jwt.cache_clear()
+    container.claves_del_servidor_oauth.cache_clear()
 
 
 @pytest.fixture(scope="session", autouse=True)
@@ -131,6 +140,28 @@ def token():
     return _token
 
 
+@pytest.fixture
+def token_de_servicio():
+    """token_de_servicio() → un JWT de client credentials como los del 119 (RFC 9068: typ at+jwt, aud, scope…)."""
+
+    def _token(
+        *, scope="estadisticas:informes", typ="at+jwt", alg="RS256", clave=None, kid="oidc-1", vida=300, **cambios
+    ):
+        ahora = int(time.time())
+        datos = {"iss": EMISOR_OAUTH, "sub": "gastos-backend", "client_id": "gastos-backend", "scope": scope}
+        datos |= {
+            "aud": "https://estadisticas.gastos.internal",
+            "iat": ahora,
+            "exp": ahora + vida,
+            "jti": "j-1",
+        } | cambios
+        datos = {k: v for k, v in datos.items() if v is not None}
+        firma = None if alg == "none" else (clave or DEL_SERVIDOR)
+        return jwt.encode(datos, firma, algorithm=alg, headers={"kid": kid, "typ": typ})
+
+    return _token
+
+
 @pytest.fixture
 async def motor_asincrono(anyio_backend):
     """El motor de los use cases, iniciado en el event loop del test, como lo inicia el lifespan de la API."""
```

El *use case*, con el reloj fijado el 1 de noviembre (el día del informe de octubre):

```python
# estadisticas/tests/application/test_obtener_resumen_informe_use_case.py
"""ObtenerResumenInformeUseCase con fakes (módulo 119): qué periodos pide y el día de más gasto. Sin base de datos."""

from datetime import date
from decimal import Decimal

import pytest

from estadisticas.application.obtener_resumen_informe_use_case.dtos.obtener_resumen_informe_input_dto import (
    ObtenerResumenInformeInputDTO,
)
from estadisticas.application.obtener_resumen_informe_use_case.obtener_resumen_informe_use_case import (
    ObtenerResumenInformeUseCase,
)
from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
from tests.fakes.memoria import Memoria
from tests.fakes.movimiento_query_service_fake import MovimientoQueryServiceFake
from tests.fakes.progreso_query_service_fake import ProgresoQueryServiceFake
from tests.fakes.reloj_fake import RelojFake
from tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake

pytestmark = pytest.mark.anyio  # los use cases son async: anyio ejecuta cada test en un event loop


def caso(hoy=date(2026, 11, 1), por_dia=None):
    movimientos = MovimientoQueryServiceFake(por_dia)
    uc = ObtenerResumenInformeUseCase(
        uow=UnidadDeTrabajoFake(Memoria()),
        movimientos=movimientos,
        progreso=ProgresoQueryServiceFake(),
        reloj=RelojFake(hoy),
    )
    return uc, movimientos


async def test_el_informe_de_octubre_el_dia_1_de_noviembre():
    uc, movimientos = caso(por_dia={5: Decimal("90"), 1: Decimal("20")})  # octubre de 2026: 5 viernes, 4 lunes

    r = await uc.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=7, mes="2026-10"))

    tendencia, del_mes = movimientos.consultas
    assert (tendencia.hogar_id, tendencia.periodo.desde, tendencia.periodo.antes_de) == (
        7,
        date(2026, 5, 1),
        date(2026, 11, 1),
    )  # los 6 meses que terminan en octubre
    assert (del_mes.periodo.desde, del_mes.periodo.antes_de) == (date(2026, 10, 1), date(2026, 11, 1))
    assert (r.mes, r.dia_de_mas_gasto.dia, r.dia_de_mas_gasto.gasto_medio) == ("2026-10", 5, Decimal("18.00"))


async def test_un_mes_sin_gastos_no_tiene_dia_de_mas_gasto():
    uc, _ = caso()
    assert (await uc.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=7, mes="2026-10"))).dia_de_mas_gasto is None


async def test_un_mes_mal_formado():
    uc, _ = caso()
    with pytest.raises(MesMalFormadoException):
        await uc.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=7, mes="2026-1"))
```

Los rechazos (los diez 401, el 403, el 503 y que un *token* de servicio no abre los *endpoints* de las personas), en los tests de ataque (§10.3).

## 7. Django → estadísticas por REST

### 7.1 El *port*, la excepción y el *read model*

En las palabras de los informes: el *use case* no sabe que hay red, *token* ni JSON.

```python
# informes/application/ports/i_estadisticas_del_informe.py — lo que el informe lleva del servicio de estadísticas
# (módulo 119)
from abc import ABC, abstractmethod

from core.domain.vo.mes import Mes
from informes.domain.read_models.datos_del_informe import EstadisticasDelInforme


class IEstadisticasDelInforme(ABC):
    """Otro servicio, en las palabras de los informes. El adapter (infrastructure/estadisticas/) lo pide por HTTP con
    el token de servicio de Django; el use case no sabe que hay red, token ni JSON."""

    @abstractmethod
    def del_mes(self, hogar_id: int, mes: Mes) -> EstadisticasDelInforme:
        """La tendencia de 6 meses y el día de más gasto. EstadisticasNoDisponiblesException si ahora no se puede."""
```

```python
# informes/domain/exceptions/estadisticas_no_disponibles_exception.py (módulo 119)
from core.domain.exceptions.dominio_exception import DominioException


class EstadisticasNoDisponiblesException(DominioException):
    """La sección de estadísticas no se puede tener ahora (el servicio no contesta, su circuito está abierto o responde
    algo que no se esperaba). No para el informe: sale sin la sección y con una nota.

    `motivo` es para los logs (el destino, el código HTTP)."""

    codigo = "estadisticas_no_disponibles"
    status = 503
    mensaje = "Las estadísticas no están disponibles ahora."

    def __init__(self, motivo: str = ""):
        super().__init__()
        self.motivo = motivo
```

```diff
diff --git a/backend/informes/domain/read_models/datos_del_informe.py b/backend/informes/domain/read_models/datos_del_informe.py
index 7e32535..894b426 100644
--- a/backend/informes/domain/read_models/datos_del_informe.py
+++ b/backend/informes/domain/read_models/datos_del_informe.py
@@ -1,4 +1,4 @@
-# informes/domain/read_models/datos_del_informe.py — lo que lleva el PDF del mes (módulo 88)
+# informes/domain/read_models/datos_del_informe.py — lo que lleva el PDF del mes (módulos 88 y 119)
 #
 # Datos planos, en las palabras de los informes: los reúne el use case con IDatosDelInforme y se los da al
 # maquetador, que no lee nada más. Las piezas solo existen dentro de DatosDelInforme: van en el mismo archivo.
@@ -43,8 +43,34 @@ class ResumenDelInforme:
     presupuestos: tuple[PresupuestoDelInforme, ...]
 
 
+@dataclass(frozen=True, slots=True)
+class MesDeTendenciaDelInforme:
+    mes: date  # día 1
+    gastos: Decimal
+    ingresos: Decimal
+    ahorro: Decimal
+
+
+@dataclass(frozen=True, slots=True)
+class DiaDeMasGastoDelInforme:
+    dia: int  # 1 = lunes … 7 = domingo (ISO): el nombre, en el idioma del PDF, lo pone el maquetador
+    gasto_medio: Decimal
+
+
+@dataclass(frozen=True, slots=True)
+class EstadisticasDelInforme:
+    """Módulo 119: lo que el informe lleva del servicio de estadísticas (REST, con el token de gastos-backend)."""
+
+    tendencia: tuple[MesDeTendenciaDelInforme, ...]  # los 6 meses que terminan en el del informe
+    dia_de_mas_gasto: DiaDeMasGastoDelInforme | None  # None: el mes no tuvo gastos
+
+
 @dataclass(frozen=True, slots=True)
 class DatosDelInforme:
     hogar: str  # su nombre
     resumen: ResumenDelInforme  # los mismos números que el dashboard
     movimientos: tuple[MovimientoDelInforme, ...]  # ordenados por la categoría: {% regroup %} agrupa consecutivos
+    # Módulo 119: la sección de estadísticas. None y False: no se pidió (la vista previa); None y True: se pidió y no
+    # llegó (estadísticas no contestó), y el PDF sale igual, sin ella y con una nota (degradación)
+    estadisticas: EstadisticasDelInforme | None = None
+    estadisticas_no_disponibles: bool = False
```

**Dos campos con valores por defecto** en `DatosDelInforme`: todo lo anterior sigue igual. Los dos juntos dicen tres cosas: sin pedir (`None`, `False`: la vista previa), pedidas y recibidas (las estadísticas), pedidas y no recibidas (`None`, `True`: la nota).

### 7.2 `EstadisticasPorHttp`

```python
# informes/infrastructure/estadisticas/estadisticas_por_http.py — IEstadisticasDelInforme por REST, con el token de
# servicio de Django (módulo 119)
#
# REST SÍNCRONO entre dos servicios propios: Django (gastos-backend) en su propio nombre (client credentials), sin
# persona detrás (el informe del día 1). El contrato es el endpoint interno de estadísticas
# GET /estadisticas/v1/interno/hogares/{id}/resumen-informe?mes=AAAA-MM, y lo fija Pact (tests/contratos/).
#
# Lo que añade una llamada por la red:
# - el token, en cada petición, con AuthDeServicio (httpx.Auth, de core): un 401 invalid_token lo tira y repite UNA vez;
# - un timeout corto (2 s): es una sección del informe, no el informe;
# - reintentos SOLO de lo transitorio (no se pudo conectar, se agotó el tiempo, 502/503/504), con backoff exponencial y
#   jitter (full jitter: un tiempo al azar entre 0 y el máximo de ese intento). Un 4xx no se reintenta: repetirlo da lo
#   mismo (y un 401/403 es configuración);
# - un circuit breaker por destino (el de core, en Redis): con estadísticas caído, los informes del día 1 no esperan
#   cada uno sus reintentos;
# - y los fallos traducidos a EstadisticasNoDisponiblesException, con la que el use case se degrada.
import logging
import random
import time
from datetime import date
from decimal import Decimal

import httpx

from core.application.ports.i_token_de_servicio import ITokenDeServicio
from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.domain.read_models.datos_del_informe import (
    DiaDeMasGastoDelInforme,
    EstadisticasDelInforme,
    MesDeTendenciaDelInforme,
)

logger = logging.getLogger(__name__)
SCOPES = frozenset({"estadisticas:informes"})
TRANSITORIOS = {502, 503, 504}
RUTA = "/estadisticas/v1/interno/hogares/{hogar_id}/resumen-informe"


class Transitorio(Exception):  # noqa: N818 — lo que cuenta para el circuito: «no está», no «ha dicho que no»
    pass


class EstadisticasPorHttp(IEstadisticasDelInforme):
    def __init__(
        self,
        url: str,
        *,
        tokens: ITokenDeServicio,
        audiencia: str,
        circuito: CircuitBreaker,
        timeout: float = 2.0,
        intentos: int = 3,
        espera: float = 0.2,  # el máximo del primer reintento; se dobla en cada uno
        transporte: httpx.BaseTransport | None = None,  # los tests (y Pact): otro destino sin cambiar nada más
        dormir=time.sleep,
        azar=random.uniform,
    ):
        self.url, self.circuito, self.timeout, self.intentos, self.espera = url, circuito, timeout, intentos, espera
        self.auth = AuthDeServicio(tokens, audiencia, SCOPES)
        self._transporte, self._dormir, self._azar = transporte, dormir, azar

    def del_mes(self, hogar_id: int, mes: Mes) -> EstadisticasDelInforme:
        try:
            cuerpo = self.circuito.llamar(self._pedir, hogar_id, mes)
        except CircuitoAbiertoException as e:
            raise EstadisticasNoDisponiblesException(f"{self.url}: circuito abierto") from e
        except Transitorio as e:
            raise EstadisticasNoDisponiblesException(f"{self.url}: {e}") from e
        try:
            return _a_read_model(cuerpo)
        except (KeyError, TypeError, ValueError, ArithmeticError) as e:  # contestó, pero no lo del contrato
            logger.error("Estadísticas %s: una respuesta que no es la del contrato (%s)", self.url, e)
            raise EstadisticasNoDisponiblesException(f"{self.url}: respuesta inesperada") from e

    def _pedir(self, hogar_id: int, mes: Mes) -> dict:
        for intento in range(1, self.intentos + 1):
            try:
                with httpx.Client(
                    base_url=self.url, auth=self.auth, timeout=self.timeout, transport=self._transporte
                ) as http:
                    r = http.get(RUTA.format(hogar_id=hogar_id), params={"mes": str(mes)})
                motivo = f"HTTP {r.status_code}"
                if r.status_code == 200:
                    return r.json()
                if r.status_code not in TRANSITORIOS:
                    # Un 401/403 (el token o el scope: configuración), un 404 o un 422: repetirlo da lo mismo. Para el
                    # circuito, «contestó»: no lo abre
                    logger.error("Estadísticas %s: %s %s", self.url, r.status_code, r.text[:200])
                    raise EstadisticasNoDisponiblesException(f"{self.url}: {motivo}")
            except httpx.TransportError as e:  # no se pudo conectar, se agotó el tiempo, se cortó…
                motivo = type(e).__name__
            except TokenDeServicioNoDisponibleException:  # sin token tampoco se puede llamar: transitorio
                motivo = "sin token de servicio"
            except TokenDeServicioRechazadoException as e:
                logger.error("Estadísticas %s: el authorization server no da el token (%s)", self.url, e)
                raise EstadisticasNoDisponiblesException(f"{self.url}: token rechazado") from e
            if intento < self.intentos:
                self._dormir(self._azar(0, self.espera * 2 ** (intento - 1)))  # full jitter
        logger.warning("Estadísticas %s: %s tras %s intentos", self.url, motivo, self.intentos)
        raise Transitorio(motivo)


def _decimal(texto) -> Decimal:
    valor = Decimal(str(texto))
    if not valor.is_finite():
        raise ValueError(f"{texto!r} no es un importe")
    return valor


def _a_read_model(cuerpo: dict) -> EstadisticasDelInforme:
    """Del JSON del contrato al read model de los informes (el anti-corruption layer: otro servicio, otras palabras)."""
    tendencia = tuple(
        MesDeTendenciaDelInforme(
            mes=date.fromisoformat(f"{m['mes']}-01"),
            gastos=_decimal(m["gastos"]),
            ingresos=_decimal(m["ingresos"]),
            ahorro=_decimal(m["ahorro"]),
        )
        for m in cuerpo["tendencia"]
    )
    dia = cuerpo["dia_de_mas_gasto"]
    if dia is not None and not 1 <= int(dia["dia"]) <= 7:
        raise ValueError(f"día {dia['dia']!r}")
    return EstadisticasDelInforme(
        tendencia=tendencia,
        dia_de_mas_gasto=None
        if dia is None
        else DiaDeMasGastoDelInforme(int(dia["dia"]), _decimal(dia["gasto_medio"])),
    )
```

- **El circuito envuelve `_pedir` entero** (los tres intentos): un informe con fallos transitorios cuenta **una** vez, y solo `Transitorio` cuenta (`cuentan=(Transitorio,)` en el *container*).
- **Dentro de `_pedir`**, cada intento abre su `httpx.Client` con `auth=self.auth`: el *token* lo pone `AuthDeServicio`, que también repite el 401 `invalid_token` una vez. Para `_pedir`, ese 401 repetido es una sola petición.
- **Un 4xx o un 500 lanzan `EstadisticasNoDisponiblesException` directamente**, sin pasar por `Transitorio`: para el circuito, "contestó".
- **Sin *token* (el AS no contesta) es transitorio**; *token* rechazado (un 4xx del AS), configuración.
- **`_a_read_model` es el *anti-corruption layer***: del JSON de otro servicio a los tipos de los informes, y lo que no cumple el contrato (un campo que falta, un día 8, un importe `NaN`) es "no disponible" con un ERROR en el *log*, no un PDF raro.
- **`dormir` y `azar`, parámetros**: los tests comprueban las esperas sin esperar.

### 7.3 La degradación, en el *use case*

```diff
diff --git a/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py b/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
index 29fc95c..06eb90d 100644
--- a/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
+++ b/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
@@ -1,16 +1,23 @@
-# informes/application/generar_informe_use_case/generar_informe_use_case.py (módulos 78 y 88)
+# informes/application/generar_informe_use_case/generar_informe_use_case.py (módulos 78, 88 y 119)
+import logging
+from dataclasses import replace
+
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_reloj import IReloj
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from informes.application.generar_informe_use_case.dtos.generar_informe_input_dto import GenerarInformeInputDTO
 from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
 from informes.application.ports.i_datos_del_informe import IDatosDelInforme
+from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.application.ports.i_maquetador import IMaquetador
 from informes.application.shared.dtos.informe_output_dto import InformeOutputDTO
 from informes.domain.bo.informe import Informe
 from informes.domain.events.informe_generado_event import InformeGeneradoEvent
+from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
 from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository
 
+logger = logging.getLogger(__name__)
+
 
 class GenerarInformeUseCase(IGenerarInformeUseCase):
     """Genera (o regenera) el PDF del mes. Idempotente: un informe por hogar y mes, y el automático se manda una vez.
@@ -25,13 +32,15 @@ class GenerarInformeUseCase(IGenerarInformeUseCase):
         eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
         reloj: IReloj,
+        estadisticas: IEstadisticasDelInforme | None = None,  # módulo 119; sin él, el informe no lleva la sección
     ):
         self.informes, self.datos, self.maquetador, self.eventos = informes, datos, maquetador, eventos
-        self.uow, self.reloj = uow, reloj
+        self.uow, self.reloj, self.estadisticas = uow, reloj, estadisticas
 
     def ejecutar(self, entrada: GenerarInformeInputDTO) -> InformeOutputDTO:
         hogar_id, mes = entrada.hogar_id, entrada.mes
         datos = self.datos.del_mes(hogar_id, mes)  # lo que lleva el PDF, de finanzas y hogares
+        datos = self._con_estadisticas(datos, hogar_id, mes)  # y, desde el 119, del servicio de estadísticas
         pdf = self.maquetador.pdf(datos)  # FUERA de la transacción: puede tardar segundos
         archivo = self.informes.subir(hogar_id, mes, pdf)  # también fuera: con S3 es red
         try:
@@ -45,3 +54,14 @@ class GenerarInformeUseCase(IGenerarInformeUseCase):
             self.informes.descartar(archivo)  # solo si ningún informe lo referencia: no quedan huérfanos
             raise
         return InformeOutputDTO.desde_bo(informe)
+
+    def _con_estadisticas(self, datos, hogar_id, mes):
+        """Degradación: si estadísticas no contesta, el informe sale igual, sin la sección y con una nota. Una
+        sección secundaria no tumba lo principal (el PDF del mes)."""
+        if self.estadisticas is None:
+            return datos
+        try:
+            return replace(datos, estadisticas=self.estadisticas.del_mes(hogar_id, mes))
+        except EstadisticasNoDisponiblesException as e:
+            logger.warning("Informe del hogar %s (%s) sin estadísticas: %s", hogar_id, mes, e.motivo)
+            return replace(datos, estadisticas_no_disponibles=True)
```

**La dependencia es opcional**: sin `INFORMES_ESTADISTICAS_URL`, el *container* no la monta (§5.2) y el informe sale como antes, sin sección ni nota. Con ella y estadísticas sin contestar, `estadisticas_no_disponibles=True` y un WARNING. **La vista previa no la pide**: con una persona delante, la forma correcta es el *token exchange* del 123.

### 7.4 La capa en import-linter, y pact-python

`(infrastructure.estadisticas)` entre los *adapters* de salida, y protegida (solo la usa el *composition root*); `pact-python` en las dependencias de desarrollo:

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
index b0d70be..294d9c4 100644
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -71,6 +71,7 @@ dev = [
     "grpcio-tools>=1.85.4",  # módulo 118: protoc para Python (contratos/generar.sh)
     "import-linter>=2.15",
     "moto[sqs,ssm]>=5.2",
+    "pact-python>=4.2",  # módulo 119: el contrato Django → estadísticas (consumer-driven: Django escribe el pact)
     "pytest>=9.1.1",
     "pytest-asyncio>=1.4.0",
     "pytest-cov>=7.1.0",
@@ -145,7 +146,7 @@ layers = [
     "(infrastructure.tasks) | (infrastructure.lambda_)", # adapters de entrada (Celery, django.tasks; la Lambda de SQS, módulo 86b)
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
-    "(infrastructure.messaging) | (infrastructure.grpc) | (infrastructure.remoto) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.notificaciones) | (infrastructure.externos) | (infrastructure.mcp) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el cliente gRPC del maquetador (118), el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
+    "(infrastructure.messaging) | (infrastructure.grpc) | (infrastructure.estadisticas) | (infrastructure.remoto) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.notificaciones) | (infrastructure.externos) | (infrastructure.mcp) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el cliente gRPC del maquetador (118), el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
     "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.estado) | (infrastructure.embeddings) | (infrastructure.ayuda) | (infrastructure.documentos) | (infrastructure.sql) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
@@ -386,6 +387,7 @@ protected_modules = [
     "informes.infrastructure.database.mappers",
     "informes.infrastructure.database.models",
     "informes.infrastructure.database.repositories.informe_command_repository_orm",
+    "informes.infrastructure.estadisticas",
     "informes.infrastructure.finanzas",
     "informes.infrastructure.grpc",
     "informes.infrastructure.messaging",
```

### 7.5 Los tests

Un *fake* del *port* (unas estadísticas fijas, o caído):

```python
# informes/tests/fakes/estadisticas_fake.py — IEstadisticasDelInforme: unas estadísticas fijas, o caído (módulo 119)
from datetime import date
from decimal import Decimal

from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.domain.read_models.datos_del_informe import (
    DiaDeMasGastoDelInforme,
    EstadisticasDelInforme,
    MesDeTendenciaDelInforme,
)


def estadisticas_de_octubre() -> EstadisticasDelInforme:
    """Las mismas que el test del PDF del maquetador (maquetador/tests/fakes/datos.py)."""
    tendencia = tuple(
        MesDeTendenciaDelInforme(date(2026, n, 1), Decimal(g), Decimal("2000"), Decimal("2000") - Decimal(g))
        for n, g in ((5, "900"), (6, "1100.5"), (7, "0"), (8, "1500"), (9, "980"), (10, "1254.50"))
    )
    return EstadisticasDelInforme(tendencia=tendencia, dia_de_mas_gasto=DiaDeMasGastoDelInforme(5, Decimal("72.30")))


class EstadisticasFake(IEstadisticasDelInforme):
    def __init__(self, caido: bool = False):
        self.caido, self.pedidas = caido, []

    def del_mes(self, hogar_id, mes):
        self.pedidas.append((hogar_id, mes))
        if self.caido:
            raise EstadisticasNoDisponiblesException("de prueba")
        return estadisticas_de_octubre()
```

La degradación en el *use case*:

```diff
diff --git a/backend/informes/tests/application/test_generar_informe_use_case.py b/backend/informes/tests/application/test_generar_informe_use_case.py
index d6984b7..a5c6621 100644
--- a/backend/informes/tests/application/test_generar_informe_use_case.py
+++ b/backend/informes/tests/application/test_generar_informe_use_case.py
@@ -1,4 +1,4 @@
-"""GenerarInformeUseCase con fakes (módulo 88)."""
+"""GenerarInformeUseCase con fakes (módulos 88 y 119)."""
 
 from datetime import date
 
@@ -7,6 +7,7 @@ import pytest
 from core.domain.vo.mes import Mes
 from informes.application.generar_informe_use_case.dtos.generar_informe_input_dto import GenerarInformeInputDTO
 from informes.domain.events.informe_generado_event import InformeGeneradoEvent
+from informes.tests.fakes.estadisticas_fake import EstadisticasFake, estadisticas_de_octubre
 
 OCT = Mes(2026, 10)
 
@@ -52,3 +53,35 @@ def test_el_pdf_se_maqueta_con_los_datos_que_da_el_query_port(mundo):
     (datos,) = generar.maquetador.maquetados
     assert datos.hogar == "Hogar 3" and datos.resumen.mes == date(2026, 10, 1)
     assert informe.tamano == len(b"%PDF-1.7 Hogar 3 2026-10")
+
+
+# ── Módulo 119: la sección de estadísticas (otro servicio) y su degradación ──
+def con_estadisticas(mundo, estadisticas):
+    _, generar, _, _ = mundo
+    generar.estadisticas = estadisticas
+    return generar
+
+
+def test_el_informe_lleva_las_estadisticas_del_mes(mundo):
+    estadisticas = EstadisticasFake()
+    generar = con_estadisticas(mundo, estadisticas)
+    generar.ejecutar(GenerarInformeInputDTO(3, OCT, enviar=False))
+    (datos,) = generar.maquetador.maquetados
+    assert estadisticas.pedidas == [(3, OCT)]
+    assert datos.estadisticas == estadisticas_de_octubre() and not datos.estadisticas_no_disponibles
+
+
+def test_si_estadisticas_no_contesta_el_informe_sale_igual_con_la_nota(mundo, caplog):
+    generar = con_estadisticas(mundo, EstadisticasFake(caido=True))
+    informe = generar.ejecutar(GenerarInformeInputDTO(3, OCT, enviar=False))
+    (datos,) = generar.maquetador.maquetados
+    assert informe.id is not None  # el informe, igual
+    assert datos.estadisticas is None and datos.estadisticas_no_disponibles
+    assert "sin estadísticas: de prueba" in caplog.text
+
+
+def test_sin_el_port_ni_seccion_ni_nota(mundo):
+    _, generar, _, _ = mundo
+    generar.ejecutar(GenerarInformeInputDTO(3, OCT, enviar=False))
+    (datos,) = generar.maquetador.maquetados
+    assert datos.estadisticas is None and not datos.estadisticas_no_disponibles
```

El *adapter* contra un `httpx.MockTransport`: el contrato y el *token*, el *backoff* de 0,2 y 0,4 (con el azar fijado al máximo), tres `ConnectError`, el *timeout*, un 4xx o un 500 sin reintento ni circuito, el 401 una vez, el circuito abierto sin llamar, sin *token* frente a rechazado, y tres respuestas fuera de contrato:

```python
# backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_http.py
"""EstadisticasPorHttp (módulo 119): el contrato del endpoint interno, el token, qué se reintenta (y con qué espera) y
qué no, el circuit breaker y la traducción a EstadisticasNoDisponiblesException. Contra un estadísticas de mentira
(httpx.MockTransport); el de verdad, en el contrato de Pact (informes/tests/contratos/)."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache

from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio

OCT = Mes(2026, 10)
URL = "http://estadisticas.test"
RESUMEN = {
    "hogar_id": 7,
    "mes": "2026-10",
    "ultimo_evento": "2026-11-01T06:59:58Z",
    "tendencia": [
        {"mes": "2026-09", "gastos": "980.00", "ingresos": "2000.00", "ahorro": "1020.00"},
        {"mes": "2026-10", "gastos": "1254.50", "ingresos": "2000.00", "ahorro": "745.50"},
    ],
    "dia_de_mas_gasto": {"dia": 5, "gasto_medio": "72.30"},
}


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el circuito vive en la caché


class Estadisticas:
    """Lo que contestan, una respuesta por llamada (la última se repite), y lo que les llega."""

    def __init__(self, *respuestas):
        self.respuestas, self.peticiones, self.autorizaciones = list(respuestas) or [(200, RESUMEN)], [], []

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.peticiones.append(peticion)
        self.autorizaciones.append(peticion.headers.get("Authorization"))  # httpx repite la MISMA petición
        respuesta = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(respuesta, Exception):
            raise respuesta
        estado, cuerpo = respuesta
        return httpx.Response(estado, json=cuerpo)


def adapter(servidor, *, tokens=None, umbral=5, esperas=None):
    circuito = CircuitBreaker(f"estadisticas:{URL}", umbral=umbral, enfriamiento=30, cuentan=(Transitorio,))
    return EstadisticasPorHttp(
        URL,
        tokens=tokens or TokensDeServicioFake(),
        audiencia="https://estadisticas.gastos.internal",
        circuito=circuito,
        transporte=httpx.MockTransport(servidor),
        dormir=(esperas.append if esperas is not None else lambda s: None),
        azar=lambda a, b: b,  # el máximo del jitter: así se ve el backoff
    )


def test_el_resumen_del_mes_con_el_token_de_servicio():
    servidor, tokens = Estadisticas(), TokensDeServicioFake()

    e = adapter(servidor, tokens=tokens).del_mes(7, OCT)

    (peticion,) = servidor.peticiones
    assert str(peticion.url) == f"{URL}/estadisticas/v1/interno/hogares/7/resumen-informe?mes=2026-10"
    assert servidor.autorizaciones == ["Bearer token-1"]
    assert tokens.pedidos == [("https://estadisticas.gastos.internal", frozenset({"estadisticas:informes"}))]
    assert [m.mes for m in e.tendencia] == [date(2026, 9, 1), date(2026, 10, 1)]
    assert e.tendencia[1].ahorro == Decimal("745.50") and (e.dia_de_mas_gasto.dia, e.dia_de_mas_gasto.gasto_medio) == (
        5,
        Decimal("72.30"),
    )


def test_un_mes_sin_gastos():
    e = adapter(Estadisticas((200, RESUMEN | {"dia_de_mas_gasto": None}))).del_mes(7, OCT)
    assert e.dia_de_mas_gasto is None


def test_lo_transitorio_se_reintenta_con_backoff_y_jitter():
    esperas = []
    servidor = Estadisticas((503, {}), (502, {}), (200, RESUMEN))
    assert adapter(servidor, esperas=esperas).del_mes(7, OCT).tendencia
    assert len(servidor.peticiones) == 3 and esperas == [0.2, 0.4]  # full jitter: hasta 0,2 s y hasta 0,4 s


def test_sin_conexion_tres_veces_no_disponible():
    servidor = Estadisticas(httpx.ConnectError("caído"))
    with pytest.raises(EstadisticasNoDisponiblesException) as e:
        adapter(servidor).del_mes(7, OCT)
    assert len(servidor.peticiones) == 3 and e.value.motivo.endswith("ConnectError")


def test_un_timeout_tambien_es_transitorio():
    servidor = Estadisticas(httpx.ReadTimeout("lento"), (200, RESUMEN))
    assert adapter(servidor).del_mes(7, OCT).tendencia and len(servidor.peticiones) == 2


@pytest.mark.parametrize("estado", [403, 404, 422, 500])
def test_un_4xx_o_un_500_no_se_reintenta_ni_abre_el_circuito(estado, caplog):
    servidor = Estadisticas((estado, {"detail": "no"}))
    a = adapter(servidor, umbral=1)
    with pytest.raises(EstadisticasNoDisponiblesException, match=None) as e:
        a.del_mes(7, OCT)
    assert len(servidor.peticiones) == 1 and e.value.motivo.endswith(f"HTTP {estado}")
    assert not a.circuito.abierto and str(estado) in caplog.text


def test_un_401_invalid_token_se_repite_una_vez_con_otro_token():
    servidor = Estadisticas((401, {}), (200, RESUMEN))
    servidor_401 = servidor.__call__

    def con_cabecera(peticion):
        respuesta = servidor_401(peticion)
        if respuesta.status_code == 401:
            return httpx.Response(401, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})
        return respuesta

    tokens = TokensDeServicioFake()
    assert adapter(con_cabecera, tokens=tokens).del_mes(7, OCT).tendencia
    assert servidor.autorizaciones == ["Bearer token-1", "Bearer token-2"]


def test_el_circuito_se_abre_y_despues_ni_se_llama():
    servidor = Estadisticas((503, {}))
    a = adapter(servidor, umbral=2)
    for _ in range(2):
        with pytest.raises(EstadisticasNoDisponiblesException):
            a.del_mes(7, OCT)
    llamadas = len(servidor.peticiones)
    with pytest.raises(EstadisticasNoDisponiblesException, match=None) as e:
        a.del_mes(7, OCT)
    assert len(servidor.peticiones) == llamadas and e.value.motivo.endswith("circuito abierto")


def test_sin_token_de_servicio_es_transitorio_y_rechazado_no():
    tokens = TokensDeServicioFake()
    tokens.caido = True
    servidor = Estadisticas()
    with pytest.raises(EstadisticasNoDisponiblesException, match=None) as e:
        adapter(servidor, tokens=tokens).del_mes(7, OCT)
    assert e.value.motivo.endswith("sin token de servicio") and servidor.peticiones == []

    class Rechaza(TokensDeServicioFake):
        def token(self, audiencia, scopes):
            raise TokenDeServicioRechazadoException("400 invalid_target")

    with pytest.raises(EstadisticasNoDisponiblesException, match=None) as e:
        adapter(servidor, tokens=Rechaza()).del_mes(7, OCT)
    assert e.value.motivo.endswith("token rechazado")


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"mes": "2026-10"},
        RESUMEN | {"dia_de_mas_gasto": {"dia": 8, "gasto_medio": "1"}},
        RESUMEN | {"tendencia": [{"mes": "2026-10", "gastos": "NaN", "ingresos": "0", "ahorro": "0"}]},
    ],
    ids=["sin-tendencia", "dia-8", "nan"],
)
def test_una_respuesta_que_no_es_la_del_contrato(cuerpo):
    with pytest.raises(EstadisticasNoDisponiblesException, match=None) as e:
        adapter(Estadisticas((200, cuerpo))).del_mes(7, OCT)
    assert e.value.motivo.endswith("respuesta inesperada")
```

Y el *container*: sin URL no hay sección; con ella, el *adapter* con su audiencia, su *timeout* y su circuito por destino:

```diff
diff --git a/backend/informes/tests/infrastructure/test_container.py b/backend/informes/tests/infrastructure/test_container.py
index 024147c..fee4ac0 100644
--- a/backend/informes/tests/infrastructure/test_container.py
+++ b/backend/informes/tests/infrastructure/test_container.py
@@ -33,14 +33,39 @@ def test_la_tarea_reintenta_un_maquetador_que_ahora_no_puede():
     assert MaquetadorNoDisponibleException in generar_informe.autoretry_for
 
 
-def test_grpc_sin_secreto_no_se_monta(settings):
+def test_grpc_sin_la_clave_de_gastos_backend_no_se_monta(settings):
+    """Módulo 119: sin identidad no hay llamada (y no hay un «sin autenticación» al que caer)."""
     from django.core.exceptions import ImproperlyConfigured
 
-    settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_SECRETO = "grpc", ""
-    with pytest.raises(ImproperlyConfigured, match="MAQUETADOR_SECRETO"):
+    settings.INFORMES_MAQUETADOR = "grpc"
+    settings.CLIENTE_DE_SERVICIO = settings.CLIENTE_DE_SERVICIO | {"clave": ""}
+    with pytest.raises(ImproperlyConfigured, match="GASTOS_BACKEND_CLAVE_OAUTH"):
         container.maquetador()
 
 
+def test_grpc_pide_el_token_para_la_audiencia_del_maquetador(settings):
+    settings.INFORMES_MAQUETADOR = "grpc"
+    assert container.maquetador().audiencia == "https://maquetador.gastos.internal"
+
+
 def test_ejercicio_2_el_maquetador_recibe_la_zona_horaria_del_proyecto(settings):
     settings.INFORMES_MAQUETADOR = "grpc"
     assert container.maquetador().zona_horaria == "Europe/Madrid"  # TIME_ZONE: la del «Generado el …» local
+
+
+def test_sin_url_de_estadisticas_el_informe_no_las_pide(settings):
+    settings.INFORMES_ESTADISTICAS_URL = ""
+    assert container.generar_informe().estadisticas is None
+
+
+def test_con_url_las_pide_por_http_con_su_audiencia_su_timeout_y_su_circuito(settings):
+    from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp
+
+    settings.INFORMES_ESTADISTICAS_URL = "http://estadisticas-api:8000"
+    e = container.generar_informe().estadisticas
+    assert isinstance(e, EstadisticasPorHttp) and e.timeout == 2.0
+    assert e.auth.audiencia == "https://estadisticas.gastos.internal"
+    assert e.circuito.clave_abierto == "cb:estadisticas:http://estadisticas-api:8000:abierto"
+    assert container.ver_vista_previa().maquetador is not None and not hasattr(
+        container.ver_vista_previa(), "estadisticas"
+    )
```

## 8. La sección nueva del PDF y los campos 4 y 5 del contrato

### 8.1 El contrato: dos campos nuevos con números nuevos

```diff
diff --git a/contratos/gastos/maquetador/v1/maquetador.proto b/contratos/gastos/maquetador/v1/maquetador.proto
index 526ef2e..31f80c6 100644
--- a/contratos/gastos/maquetador/v1/maquetador.proto
+++ b/contratos/gastos/maquetador/v1/maquetador.proto
@@ -1,4 +1,4 @@
-// contratos/gastos/maquetador/v1/maquetador.proto — el contrato del maquetador (módulo 118)
+// contratos/gastos/maquetador/v1/maquetador.proto — el contrato del maquetador (módulos 118 y 119)
 //
 // Django manda los DATOS del informe del mes (no el HTML) y el maquetador devuelve el PDF. La plantilla, sus
 // traducciones y el formato de números y fechas son del maquetador. Reglas para cambiarlo sin romper a nadie (las
@@ -37,6 +37,29 @@ message DatosDelInforme {
   string hogar = 1; // su nombre
   ResumenDelInforme resumen = 2; // los mismos números que el dashboard
   repeated MovimientoDelInforme movimientos = 3; // ordenados por la categoría: se agrupan los consecutivos
+  // Módulo 119: la sección del servicio de estadísticas. Dos campos nuevos con números nuevos: un maquetador que aún
+  // no los conoce los ignora (el PDF sale como antes), y uno nuevo con un cliente viejo no recibe ninguno (sin la
+  // sección ni la nota). buf breaking: verde.
+  EstadisticasDelInforme estadisticas = 4; // sin él, el informe no lleva la sección
+  // true: se pidieron y no llegaron (estadísticas no contestó). El PDF sale sin la sección y con una nota que lo dice
+  bool estadisticas_no_disponibles = 5;
+}
+
+message EstadisticasDelInforme {
+  repeated MesDeTendencia tendencia = 1; // los 6 meses que terminan en el del informe
+  DiaDeMasGasto dia_de_mas_gasto = 2; // sin él, el mes no tuvo gastos
+}
+
+message MesDeTendencia {
+  Fecha mes = 1; // el día 1 del mes
+  Decimal gastos = 2;
+  Decimal ingresos = 3;
+  Decimal ahorro = 4;
+}
+
+message DiaDeMasGasto {
+  int32 dia = 1; // 1 = lunes … 7 = domingo (ISO 8601): el nombre, en el idioma del PDF, lo pone el maquetador
+  Decimal gasto_medio = 2;
 }
 
 message ResumenDelInforme {
```

Las reglas del 118 para cambiar el contrato sin romper a nadie, aplicadas: **números nuevos** (4 y 5), **mensajes nuevos** y **nada que cambie de tipo o de número**. Un maquetador que aún no conoce los campos los ignora (el PDF sale como antes); un Django viejo contra un maquetador nuevo no manda ninguno (sin sección ni nota). `EstadisticasDelInforme` es un mensaje, así que tiene **presencia** (`HasField`): "no viene" se distingue de "viene vacío".

```bash
sh contratos/generar.sh       # en dev: los dos lados
```

Y las comprobaciones de buf, en la terminal del Mac y en la raíz del repositorio, con los comandos del 118 (§2.4): `breaking` compara tu contrato con el de la rama `main`, donde quedó el del 118:

```bash
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 lint contratos
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 format --diff --exit-code contratos
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 breaking contratos --against '.git#branch=main,subdir=contratos'
```

La salida en el repositorio de referencia, donde el 118 es un *commit* (`5f19b25`) y no una rama:

```text
$ buf lint contratos && buf format --diff --exit-code contratos
exit=0
$ buf breaking contratos --against ".git#ref=5f19b25,subdir=contratos"   # el 119 frente al 118
exit=0
```

### 8.2 Django: del *read model* al mensaje

```diff
diff --git a/backend/informes/infrastructure/grpc/mensajes.py b/backend/informes/infrastructure/grpc/mensajes.py
index d1c5446..ad9cc4c 100644
--- a/backend/informes/infrastructure/grpc/mensajes.py
+++ b/backend/informes/infrastructure/grpc/mensajes.py
@@ -1,10 +1,10 @@
-# informes/infrastructure/grpc/mensajes.py — de DatosDelInforme al mensaje del contrato (módulo 118)
+# informes/infrastructure/grpc/mensajes.py — de DatosDelInforme al mensaje del contrato (módulos 118 y 119)
 #
 # El mapper del adapter de salida: el resto de Django no ve nunca un mensaje de Protobuf.
 from datetime import date
 from decimal import Decimal
 
-from informes.domain.read_models.datos_del_informe import DatosDelInforme
+from informes.domain.read_models.datos_del_informe import DatosDelInforme, EstadisticasDelInforme
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 
 
@@ -40,12 +40,33 @@ def a_peticion(datos: DatosDelInforme, idioma: str | None, zona_horaria: str = "
         for m in datos.movimientos
     ]
     return pb.MaquetarInformeRequest(
-        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos),
+        datos=pb.DatosDelInforme(
+            hogar=datos.hogar,
+            resumen=resumen,
+            movimientos=movimientos,
+            estadisticas=_estadisticas(datos.estadisticas),  # módulo 119: con None, el campo no va
+            estadisticas_no_disponibles=datos.estadisticas_no_disponibles,
+        ),
         idioma=idioma or "",
         zona_horaria=zona_horaria,  # ejercicio 2: un maquetador que aún no conoce el campo lo ignora
     )
 
 
+def _estadisticas(e: EstadisticasDelInforme | None) -> pb.EstadisticasDelInforme | None:
+    if e is None:
+        return None
+    dia = e.dia_de_mas_gasto
+    return pb.EstadisticasDelInforme(
+        tendencia=[
+            pb.MesDeTendencia(
+                mes=_fecha(m.mes), gastos=_decimal(m.gastos), ingresos=_decimal(m.ingresos), ahorro=_decimal(m.ahorro)
+            )
+            for m in e.tendencia
+        ],
+        dia_de_mas_gasto=None if dia is None else pb.DiaDeMasGasto(dia=dia.dia, gasto_medio=_decimal(dia.gasto_medio)),
+    )
+
+
 def _decimal(valor: Decimal) -> pb.Decimal:
     return pb.Decimal(valor=format(valor, "f"))  # "f": siempre "1000.00", nunca "1E+3"
 
```

### 8.3 El maquetador: dominio y mensajes

El dominio valida lo que llega, como siempre (un mes que no es día 1, un día que no es de 1 a 7):

```diff
diff --git a/maquetador/maquetador/domain/vo/datos_del_informe.py b/maquetador/maquetador/domain/vo/datos_del_informe.py
index 00c8831..1faa6f8 100644
--- a/maquetador/maquetador/domain/vo/datos_del_informe.py
+++ b/maquetador/maquetador/domain/vo/datos_del_informe.py
@@ -1,4 +1,4 @@
-# maquetador/domain/vo/datos_del_informe.py — lo que lleva el PDF del mes (módulo 118)
+# maquetador/domain/vo/datos_del_informe.py — lo que lleva el PDF del mes (módulos 118 y 119)
 #
 # Los mismos datos que DatosDelInforme de Django (informes/domain/read_models, módulo 88), en el modelo de ESTE
 # servicio: llegan por un contrato (el .proto), no por un import. Son value objects que se validan al crearse: el
@@ -60,11 +60,44 @@ class ResumenDelInforme:
             raise DatosInvalidosException(f"El mes es su día 1, no {self.mes:%Y-%m-%d}")
 
 
+@dataclass(frozen=True, slots=True)
+class MesDeTendencia:
+    mes: date  # el día 1
+    gastos: Decimal
+    ingresos: Decimal
+    ahorro: Decimal
+
+    def __post_init__(self):
+        if self.mes.day != 1:
+            raise DatosInvalidosException(f"El mes es su día 1, no {self.mes:%Y-%m-%d}")
+
+
+@dataclass(frozen=True, slots=True)
+class DiaDeMasGasto:
+    dia: int  # 1 = lunes … 7 = domingo (ISO 8601)
+    gasto_medio: Decimal
+
+    def __post_init__(self):
+        if not 1 <= self.dia <= 7:
+            raise DatosInvalidosException(f"Día de la semana {self.dia}: tiene que ser de 1 (lunes) a 7 (domingo)")
+
+
+@dataclass(frozen=True, slots=True)
+class EstadisticasDelInforme:
+    """Módulo 119: la sección del servicio de estadísticas (Django la pide y la manda con los demás datos)."""
+
+    tendencia: tuple[MesDeTendencia, ...]
+    dia_de_mas_gasto: DiaDeMasGasto | None  # None: el mes no tuvo gastos
+
+
 @dataclass(frozen=True, slots=True)
 class DatosDelInforme:
     hogar: str  # su nombre
     resumen: ResumenDelInforme
     movimientos: tuple[MovimientoDelInforme, ...]  # ordenados por la categoría: se agrupan los consecutivos
+    # Módulo 119: con estadísticas, su sección; sin ellas y no_disponibles, una nota; sin nada, como antes
+    estadisticas: EstadisticasDelInforme | None = None
+    estadisticas_no_disponibles: bool = False
 
     def __post_init__(self):
         if not self.hogar.strip():
```

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/mensajes.py b/maquetador/maquetador/infrastructure/grpc/mensajes.py
index 676b125..3dc32fd 100644
--- a/maquetador/maquetador/infrastructure/grpc/mensajes.py
+++ b/maquetador/maquetador/infrastructure/grpc/mensajes.py
@@ -1,4 +1,4 @@
-# maquetador/infrastructure/grpc/mensajes.py — del mensaje de Protobuf al modelo del servicio (módulo 118)
+# maquetador/infrastructure/grpc/mensajes.py — del mensaje de Protobuf al modelo del servicio (módulos 118 y 119)
 #
 # El mapper del adapter de entrada: lo generado por protoc no sale de infrastructure/grpc. Lo que no se puede leer
 # (un decimal que no es un número, una fecha imposible) es DatosInvalidosException, como lo que el dominio rechaza.
@@ -10,6 +10,9 @@ from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalido
 from maquetador.domain.vo.datos_del_informe import (
     CategoriaDelInforme,
     DatosDelInforme,
+    DiaDeMasGasto,
+    EstadisticasDelInforme,
+    MesDeTendencia,
     MovimientoDelInforme,
     PresupuestoDelInforme,
     ResumenDelInforme,
@@ -44,12 +47,31 @@ def a_entrada(peticion: pb.MaquetarInformeRequest) -> MaquetarInformeInputDTO:
         for m in d.movimientos
     )
     return MaquetarInformeInputDTO(
-        datos=DatosDelInforme(hogar=d.hogar, resumen=resumen, movimientos=movimientos),
+        datos=DatosDelInforme(
+            hogar=d.hogar,
+            resumen=resumen,
+            movimientos=movimientos,
+            # Módulo 119: un cliente que aún no conoce los campos no los manda (sin la sección, como antes)
+            estadisticas=_estadisticas(d.estadisticas) if d.HasField("estadisticas") else None,
+            estadisticas_no_disponibles=d.estadisticas_no_disponibles,
+        ),
         idioma=peticion.idioma,
         zona_horaria=peticion.zona_horaria,  # ejercicio 2: un cliente que no conoce el campo manda "" (la del servicio)
     )
 
 
+def _estadisticas(e: pb.EstadisticasDelInforme) -> EstadisticasDelInforme:
+    tendencia = tuple(
+        MesDeTendencia(_fecha(m.mes), _decimal(m.gastos), _decimal(m.ingresos), _decimal(m.ahorro)) for m in e.tendencia
+    )
+    dia = (
+        DiaDeMasGasto(e.dia_de_mas_gasto.dia, _decimal(e.dia_de_mas_gasto.gasto_medio))
+        if e.HasField("dia_de_mas_gasto")
+        else None
+    )
+    return EstadisticasDelInforme(tendencia=tendencia, dia_de_mas_gasto=dia)
+
+
 def _decimal(d: pb.Decimal) -> Decimal:
     try:
         valor = Decimal(d.valor)
```

### 8.4 El maquetador: la plantilla y sus textos

El nombre del día, de Babel (que, como `WEEKDAYS` de Django, empieza en 0 = lunes):

```diff
diff --git a/maquetador/maquetador/infrastructure/pdf/formatos.py b/maquetador/maquetador/infrastructure/pdf/formatos.py
index fb42cc6..afb4bda 100644
--- a/maquetador/maquetador/infrastructure/pdf/formatos.py
+++ b/maquetador/maquetador/infrastructure/pdf/formatos.py
@@ -10,7 +10,7 @@ from dataclasses import dataclass
 from datetime import date, datetime
 from decimal import ROUND_HALF_UP, Decimal
 
-from babel.dates import format_date, format_datetime
+from babel.dates import format_date, format_datetime, get_day_names
 
 from maquetador.domain.enums.idioma import Idioma
 
@@ -53,3 +53,7 @@ class Formateador:
 
     def fecha_y_hora(self, momento: datetime) -> str:
         return format_datetime(momento, self.formato.fecha_y_hora, tzinfo=momento.tzinfo, locale=self.idioma)
+
+    def dia_de_la_semana(self, dia: int) -> str:
+        """Módulo 119: «viernes» (1 = lunes, ISO). Babel cuenta desde 0 = lunes, como WEEKDAYS de Django."""
+        return get_day_names("wide", locale=self.idioma)[dia - 1]
```

```diff
diff --git a/maquetador/maquetador/infrastructure/pdf/generador_weasyprint.py b/maquetador/maquetador/infrastructure/pdf/generador_weasyprint.py
index 1954c43..5a8eff6 100644
--- a/maquetador/maquetador/infrastructure/pdf/generador_weasyprint.py
+++ b/maquetador/maquetador/infrastructure/pdf/generador_weasyprint.py
@@ -1,4 +1,5 @@
-# maquetador/infrastructure/pdf/generador_weasyprint.py — IGeneradorDePdf: Jinja2 + Babel + WeasyPrint (módulo 118)
+# maquetador/infrastructure/pdf/generador_weasyprint.py — IGeneradorDePdf: Jinja2 + Babel + WeasyPrint (módulos 118
+# y 119)
 from datetime import datetime
 from functools import cache
 from itertools import groupby
@@ -48,6 +49,8 @@ class GeneradorWeasyPrint(IGeneradorDePdf):
                 hogar=datos.hogar,
                 resumen=datos.resumen,
                 grupos=grupos,
+                estadisticas=datos.estadisticas,  # módulo 119
+                estadisticas_no_disponibles=datos.estadisticas_no_disponibles,
                 generado=generado,
                 f=Formateador(idioma),
             )
```

```diff
diff --git a/maquetador/maquetador/infrastructure/pdf/plantillas/mensual.html b/maquetador/maquetador/infrastructure/pdf/plantillas/mensual.html
index a43c982..cb304a5 100644
--- a/maquetador/maquetador/infrastructure/pdf/plantillas/mensual.html
+++ b/maquetador/maquetador/infrastructure/pdf/plantillas/mensual.html
@@ -76,6 +76,21 @@
     </table>
   {% endif %}
 
+  {% if estadisticas %}
+    <h2>{{ _("Los últimos seis meses") }}</h2>
+    <table class="datos">
+      <thead><tr><th>{{ _("Mes") }}</th><th class="num">{{ _("Gastos") }}</th><th class="num">{{ _("Ingresos") }}</th><th class="num">{{ _("Ahorro") }}</th></tr></thead>
+      {% for m in estadisticas.tendencia %}
+        <tr><td>{{ f.mes(m.mes) }}</td><td class="num">{{ f.importe(m.gastos) }} €</td><td class="num">{{ f.importe(m.ingresos) }} €</td><td class="num">{{ f.importe(m.ahorro) }} €</td></tr>
+      {% endfor %}
+    </table>
+    {% if estadisticas.dia_de_mas_gasto %}
+      <p>{{ _("El día de la semana con más gasto: %(dia)s, %(media)s € de media.", dia=f.dia_de_la_semana(estadisticas.dia_de_mas_gasto.dia), media=f.importe(estadisticas.dia_de_mas_gasto.gasto_medio)) }}</p>
+    {% endif %}
+  {% elif estadisticas_no_disponibles %}
+    <p class="sub">{{ _("Las estadísticas no estaban disponibles al generar este informe.") }}</p>
+  {% endif %}
+
   <h2>{{ _("Movimientos") }}</h2>
   {#- grupos: los movimientos consecutivos de la misma categoría (como {% regroup %}; el groupby de Jinja ordena) #}
   {% for categoria, movimientos in grupos %}
```

Cinco cadenas nuevas en el catálogo inglés:

```diff
diff --git a/maquetador/maquetador/infrastructure/pdf/locale/en/LC_MESSAGES/maquetador.po b/maquetador/maquetador/infrastructure/pdf/locale/en/LC_MESSAGES/maquetador.po
index d30b2d3..e72486d 100644
--- a/maquetador/maquetador/infrastructure/pdf/locale/en/LC_MESSAGES/maquetador.po
+++ b/maquetador/maquetador/infrastructure/pdf/locale/en/LC_MESSAGES/maquetador.po
@@ -46,6 +46,22 @@ msgstr "Budget"
 msgid "Gastado"
 msgstr "Spent"
 
+msgid "Los últimos seis meses"
+msgstr "The last six months"
+
+msgid "Mes"
+msgstr "Month"
+
+msgid "Ahorro"
+msgstr "Savings"
+
+#, python-format
+msgid "El día de la semana con más gasto: %(dia)s, %(media)s € de media."
+msgstr "The day of the week with the most spending: %(dia)s, %(media)s € on average."
+
+msgid "Las estadísticas no estaban disponibles al generar este informe."
+msgstr "The statistics were not available when this report was generated."
+
 msgid "Movimientos"
 msgstr "Transactions"
 
```

### 8.5 El *adapter* local de Django: la misma sección

Mientras el *adapter* local sea el de producción, tiene que pintar lo mismo:

```diff
diff --git a/backend/informes/infrastructure/pdf/maquetador_weasyprint.py b/backend/informes/infrastructure/pdf/maquetador_weasyprint.py
index 2cd8c90..612c454 100644
--- a/backend/informes/infrastructure/pdf/maquetador_weasyprint.py
+++ b/backend/informes/infrastructure/pdf/maquetador_weasyprint.py
@@ -1,7 +1,9 @@
-# informes/infrastructure/pdf/maquetador_weasyprint.py — IMaquetador: plantilla de Django + WeasyPrint (módulos 78 y 88)
+# informes/infrastructure/pdf/maquetador_weasyprint.py — IMaquetador: plantilla de Django + WeasyPrint (módulos 78, 88
+# y 119)
 from django.conf import settings
 from django.template.loader import render_to_string
 from django.utils import timezone, translation
+from django.utils.dates import WEEKDAYS
 from weasyprint import HTML, URLFetcher
 
 from informes.application.ports.i_maquetador import IMaquetador
@@ -14,9 +16,19 @@ def contexto(datos: DatosDelInforme) -> dict:
         "resumen": datos.resumen,
         "movimientos": datos.movimientos,
         "generado": timezone.localtime(),
+        # Módulo 119: la sección de estadísticas (o la nota de que no llegaron)
+        "estadisticas": datos.estadisticas,
+        "estadisticas_no_disponibles": datos.estadisticas_no_disponibles,
+        "dia_de_mas_gasto": _dia(datos),
     }
 
 
+def _dia(datos: DatosDelInforme) -> str | None:
+    """El nombre del día (1 = lunes, ISO), en el idioma activo: WEEKDAYS de Django empieza en 0 = lunes."""
+    dia = datos.estadisticas.dia_de_mas_gasto if datos.estadisticas else None
+    return None if dia is None else str(WEEKDAYS[dia.dia - 1])
+
+
 class MaquetadorWeasyPrint(IMaquetador):
     """Solo maqueta: los datos llegan hechos, así que no lee la base de datos ni conoce otras apps."""
 
```

```diff
diff --git a/backend/informes/templates/informes/mensual.html b/backend/informes/templates/informes/mensual.html
index 12a78c2..a6c7dd0 100644
--- a/backend/informes/templates/informes/mensual.html
+++ b/backend/informes/templates/informes/mensual.html
@@ -72,6 +72,21 @@
     </table>
   {% endif %}
 
+  {% if estadisticas %}
+    <h2>{% translate "Los últimos seis meses" %}</h2>
+    <table class="datos">
+      <thead><tr><th>{% translate "Mes" %}</th><th class="num">{% translate "Gastos" %}</th><th class="num">{% translate "Ingresos" %}</th><th class="num">{% translate "Ahorro" %}</th></tr></thead>
+      {% for m in estadisticas.tendencia %}
+        <tr><td>{{ m.mes|date:"F Y"|capfirst }}</td><td class="num">{{ m.gastos|floatformat:"2g" }} €</td><td class="num">{{ m.ingresos|floatformat:"2g" }} €</td><td class="num">{{ m.ahorro|floatformat:"2g" }} €</td></tr>
+      {% endfor %}
+    </table>
+    {% if estadisticas.dia_de_mas_gasto %}
+      <p>{% blocktranslate with dia=dia_de_mas_gasto media=estadisticas.dia_de_mas_gasto.gasto_medio|floatformat:"2g" %}El día de la semana con más gasto: {{ dia }}, {{ media }} € de media.{% endblocktranslate %}</p>
+    {% endif %}
+  {% elif estadisticas_no_disponibles %}
+    <p class="sub">{% translate "Las estadísticas no estaban disponibles al generar este informe." %}</p>
+  {% endif %}
+
   <h2>{% translate "Movimientos" %}</h2>
   {% regroup movimientos by categoria as grupos %}
   {% for grupo in grupos %}
```

### 8.6 Los tests

Los datos de los tests del maquetador ganan unas estadísticas, y los del mapper, del generador y de la petición las usan:

```diff
diff --git a/maquetador/tests/fakes/datos.py b/maquetador/tests/fakes/datos.py
index 1a6b88e..2f41da0 100644
--- a/maquetador/tests/fakes/datos.py
+++ b/maquetador/tests/fakes/datos.py
@@ -6,6 +6,9 @@ from decimal import Decimal
 from maquetador.domain.vo.datos_del_informe import (
     CategoriaDelInforme,
     DatosDelInforme,
+    DiaDeMasGasto,
+    EstadisticasDelInforme,
+    MesDeTendencia,
     MovimientoDelInforme,
     PresupuestoDelInforme,
     ResumenDelInforme,
@@ -32,3 +35,12 @@ def datos_de_octubre(hogar: str = "Casa") -> DatosDelInforme:
         MovimientoDelInforme(date(2026, 10, 5), "Cine", "Común", Decimal("-20"), None),
     )
     return DatosDelInforme(hogar=hogar, resumen=resumen, movimientos=movimientos)
+
+
+def estadisticas_de_octubre() -> EstadisticasDelInforme:
+    """Módulo 119: la sección del servicio de estadísticas (los mismos que el test del PDF de Django)."""
+    tendencia = tuple(
+        MesDeTendencia(date(2026, n, 1), Decimal(gastos), Decimal("2000"), Decimal("2000") - Decimal(gastos))
+        for n, gastos in ((5, "900"), (6, "1100.5"), (7, "0"), (8, "1500"), (9, "980"), (10, "1254.50"))
+    )
+    return EstadisticasDelInforme(tendencia=tendencia, dia_de_mas_gasto=DiaDeMasGasto(5, Decimal("72.30")))
```

```diff
diff --git a/maquetador/tests/infrastructure/grpc/peticion.py b/maquetador/tests/infrastructure/grpc/peticion.py
index 7addd03..7606841 100644
--- a/maquetador/tests/infrastructure/grpc/peticion.py
+++ b/maquetador/tests/infrastructure/grpc/peticion.py
@@ -36,6 +36,29 @@ def peticion(datos: DatosDelInforme, idioma: str = "es") -> pb.MaquetarInformeRe
         )
         for m in datos.movimientos
     ]
+    e = datos.estadisticas  # módulo 119
+    estadisticas = (
+        None
+        if e is None
+        else pb.EstadisticasDelInforme(
+            tendencia=[
+                pb.MesDeTendencia(
+                    mes=fecha(m.mes), gastos=dec(m.gastos), ingresos=dec(m.ingresos), ahorro=dec(m.ahorro)
+                )
+                for m in e.tendencia
+            ],
+            dia_de_mas_gasto=None
+            if e.dia_de_mas_gasto is None
+            else pb.DiaDeMasGasto(dia=e.dia_de_mas_gasto.dia, gasto_medio=dec(e.dia_de_mas_gasto.gasto_medio)),
+        )
+    )
     return pb.MaquetarInformeRequest(
-        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos), idioma=idioma
+        datos=pb.DatosDelInforme(
+            hogar=datos.hogar,
+            resumen=resumen,
+            movimientos=movimientos,
+            estadisticas=estadisticas,
+            estadisticas_no_disponibles=datos.estadisticas_no_disponibles,
+        ),
+        idioma=idioma,
     )
```

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_mensajes.py b/maquetador/tests/infrastructure/grpc/test_mensajes.py
index 5956ff0..4b539ec 100644
--- a/maquetador/tests/infrastructure/grpc/test_mensajes.py
+++ b/maquetador/tests/infrastructure/grpc/test_mensajes.py
@@ -1,11 +1,13 @@
 """Del mensaje de Protobuf al modelo del servicio (módulo 118)."""
 
+from dataclasses import replace
+
 import pytest
 
 from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from maquetador.infrastructure.grpc.mensajes import a_entrada
-from tests.fakes.datos import datos_de_octubre
+from tests.fakes.datos import datos_de_octubre, estadisticas_de_octubre
 from tests.infrastructure.grpc.peticion import peticion
 
 
@@ -35,3 +37,25 @@ def test_un_decimal_que_no_es_un_numero(valor):
 def test_una_peticion_vacia_no_es_un_informe():
     with pytest.raises(DatosInvalidosException, match="no es una fecha"):
         a_entrada(pb.MaquetarInformeRequest())
+
+
+# ── Módulo 119: los campos nuevos (4 y 5) ──
+def test_las_estadisticas_ida_y_vuelta():
+    datos = replace(datos_de_octubre(), estadisticas=estadisticas_de_octubre())
+    assert a_entrada(peticion(datos)).datos == datos
+    sin_dia = replace(datos, estadisticas=replace(estadisticas_de_octubre(), dia_de_mas_gasto=None))
+    assert a_entrada(peticion(sin_dia)).datos.estadisticas.dia_de_mas_gasto is None
+
+
+def test_un_cliente_que_no_conoce_los_campos_nuevos():
+    """Lo que manda el Django del 118: sin el campo 4 ni el 5. El informe, como entonces (ni sección ni nota)."""
+    entrada = a_entrada(peticion(datos_de_octubre()))
+    assert entrada.datos.estadisticas is None and entrada.datos.estadisticas_no_disponibles is False
+
+
+@pytest.mark.parametrize("dia", [0, 8])
+def test_un_dia_de_la_semana_que_no_existe(dia):
+    p = peticion(replace(datos_de_octubre(), estadisticas=estadisticas_de_octubre()))
+    p.datos.estadisticas.dia_de_mas_gasto.dia = dia
+    with pytest.raises(DatosInvalidosException, match="Día de la semana"):
+        a_entrada(p)
```

```diff
diff --git a/maquetador/tests/infrastructure/pdf/test_generador_weasyprint.py b/maquetador/tests/infrastructure/pdf/test_generador_weasyprint.py
--- a/maquetador/tests/infrastructure/pdf/test_generador_weasyprint.py
+++ b/maquetador/tests/infrastructure/pdf/test_generador_weasyprint.py
@@ -8,7 +8,7 @@ from maquetador.domain.enums.idioma import Idioma
 from maquetador.infrastructure.pdf import generador_weasyprint
 from maquetador.infrastructure.pdf.generador_weasyprint import PLANTILLAS, GeneradorWeasyPrint
 from maquetador.infrastructure.pdf.traducciones import traducciones
-from tests.fakes.datos import datos_de_octubre
+from tests.fakes.datos import datos_de_octubre, estadisticas_de_octubre
 from tests.infrastructure.conftest import texto_pdf
 
 
@@ -50,7 +50,7 @@ def test_sin_movimientos_ni_gastos(generado):
 def test_todas_las_cadenas_de_la_plantilla_estan_traducidas():
     """Las que saca `pybabel extract` (babel.cfg) tienen su traducción en cada catálogo."""
     cadenas = {m[1] for m in extract_from_file("jinja2.ext:babel_extract", PLANTILLAS / "mensual.html", options={})}
-    assert len(cadenas) == 20
+    assert len(cadenas) == 25  # 20 del 118 y 5 de la sección de estadísticas (119)
     ingles = traducciones(Idioma.EN)
     assert [c for c in cadenas if ingles.gettext(c) == c and c != "Balance"] == []
 
@@ -77,3 +77,22 @@ def test_el_pdf_no_pide_nada_fuera_ni_al_disco(monkeypatch, generado):
 
     assert GeneradorWeasyPrint().pdf(datos_de_octubre(), Idioma.ES, generado).startswith(b"%PDF-")
     assert pedidas == []
+
+
+# ── Módulo 119: la sección de estadísticas ──
+def test_con_estadisticas_la_seccion_de_los_seis_meses(generado):
+    datos = replace(datos_de_octubre(), estadisticas=estadisticas_de_octubre())
+    texto = texto_pdf(GeneradorWeasyPrint().pdf(datos, Idioma.ES, generado))
+    assert "Los últimos seis meses" in texto and "Mayo 2026 900,00 € 2\xa0000,00 € 1\xa0100,00 €" in texto
+    assert "Octubre 2026 1\xa0254,50 €" in texto
+    assert "El día de la semana con más gasto: viernes, 72,30 € de media." in texto
+    en = texto_pdf(GeneradorWeasyPrint().pdf(datos, Idioma.EN, generado))
+    assert "The last six months" in en and "The day of the week with the most spending: Friday, 72.30 €" in en
+
+
+def test_sin_estadisticas_ni_seccion_ni_nota_y_si_no_llegaron_la_nota(generado):
+    sin = texto_pdf(GeneradorWeasyPrint().pdf(datos_de_octubre(), Idioma.ES, generado))
+    assert "seis meses" not in sin and "no estaban disponibles" not in sin  # la vista previa: no se pidieron
+    no_llegaron = replace(datos_de_octubre(), estadisticas_no_disponibles=True)
+    texto = texto_pdf(GeneradorWeasyPrint().pdf(no_llegaron, Idioma.ES, generado))
+    assert "Las estadísticas no estaban disponibles al generar este informe." in texto and "seis meses" not in texto
```

En Django, el PDF local con la sección y con la nota:

```diff
diff --git a/backend/informes/tests/infrastructure/pdf/test_maquetador_weasyprint.py b/backend/informes/tests/infrastructure/pdf/test_maquetador_weasyprint.py
index 8bdcb5a..ca7820d 100644
--- a/backend/informes/tests/infrastructure/pdf/test_maquetador_weasyprint.py
+++ b/backend/informes/tests/infrastructure/pdf/test_maquetador_weasyprint.py
@@ -87,3 +87,22 @@ def test_el_pdf_no_pide_nada_fuera_ni_al_disco(monkeypatch):
 
     assert MaquetadorWeasyPrint().pdf(DatosDelInforme("Casa", resumen, ())).startswith(b"%PDF-")
     assert pedidas == []
+
+
+# ── Módulo 119: la sección de estadísticas (y la nota cuando no llegan) ──
+def test_la_seccion_de_estadisticas_y_la_nota():
+    from dataclasses import replace
+
+    from informes.tests.fakes.estadisticas_fake import estadisticas_de_octubre
+
+    resumen = ResumenDelInforme(OCT, Decimal("0"), Decimal("0"), Decimal("0"), None, por_categoria=(), presupuestos=())
+    datos = DatosDelInforme(hogar="Casa", resumen=resumen, movimientos=())
+
+    texto = texto_pdf(MaquetadorWeasyPrint().pdf(replace(datos, estadisticas=estadisticas_de_octubre()), "es"))
+    assert "Los últimos seis meses" in texto and "Mayo 2026 900,00 € 2\xa0000,00 € 1\xa0100,00 €" in texto
+    assert "El día de la semana con más gasto: viernes, 72,30 € de media." in texto
+
+    nota = texto_pdf(MaquetadorWeasyPrint().pdf(replace(datos, estadisticas_no_disponibles=True), "es"))
+    assert "Las estadísticas no estaban disponibles al generar este informe." in nota and "seis meses" not in nota
+    sin = texto_pdf(MaquetadorWeasyPrint().pdf(datos, "es"))
+    assert "seis meses" not in sin and "no estaban disponibles" not in sin
```

Y **la paridad**: el maquetador de verdad, arrancado como proceso, recibe un *token* del AS de verdad (la *fixture* `gastos_backend`) y comprueba su firma con el JWKS servido por HTTP; el texto de su PDF tiene que ser el del *adapter* local, también con la sección y con la nota. La hora del pie se fija con el *port* `IReloj` del maquetador y no congelando el reloj del proceso: con la hora congelada en el pasado, un *token* emitido "ahora" sería del futuro (`iat`) y el maquetador lo rechazaría. Y un *token* de estadísticas no le vale:

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_paridad.py b/backend/informes/tests/infrastructure/grpc/test_paridad.py
index 1d1515a..919bdd2 100644
--- a/backend/informes/tests/infrastructure/grpc/test_paridad.py
+++ b/backend/informes/tests/infrastructure/grpc/test_paridad.py
@@ -2,13 +2,19 @@
 
 Es la red de seguridad del strangler fig: mientras los dos adapters existen, cambiar INFORMES_MAQUETADOR no puede
 cambiar el informe. Se compara el TEXTO (pypdfium2, como en el 78), no los bytes: cada PDF lleva su fecha de creación.
-La hora, congelada en los dos procesos (el pie dice «Generado el …»)."""
+La hora del pie («Generado el …»), fija en los dos procesos. Desde el 119, con la identidad de verdad: el token
+de gastos-backend lo emite el authorization server de Django y el maquetador lo comprueba con su JWKS (que este test
+sirve por HTTP: el mismo documento que /api/oauth/.well-known/jwks.json)."""
 
+import json
 import os
 import shutil
 import socket
 import subprocess
+import threading
+from dataclasses import replace
 from datetime import datetime
+from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
 from pathlib import Path
 from zoneinfo import ZoneInfo
 
@@ -17,30 +23,66 @@ import pytest
 import time_machine
 from django.conf import settings
 from django.core.cache import cache
+from oauth2_provider.utils import jwk_from_pem
 
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure import container
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
+from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
+from informes.infrastructure.grpc.mensajes import a_peticion
 from informes.infrastructure.pdf import maquetador_weasyprint
 from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
+from informes.tests.fakes.estadisticas_fake import estadisticas_de_octubre
 from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import OCT, texto_pdf
 
 MAQUETADOR = Path(__file__).parents[5] / "maquetador"  # la raíz del repo: backend/../maquetador
 AHORA = "2026-11-01 07:00+01:00"
-# El servidor, con la hora del test: time-machine en el proceso del maquetador antes de arrancarlo
+# El servidor, con la hora del test en SU reloj (el port IReloj del use case: la del pie). No con time-machine: el
+# maquetador compara el `iat` y el `exp` del token de servicio con la hora del sistema, y con la del 1 de noviembre un
+# token emitido hoy sería del futuro (ImmatureSignatureError → UNAUTHENTICATED)
 ARRANCAR = f"""
-import time_machine
-time_machine.travel("{AHORA}", tick=True).start()
+from datetime import datetime
+from maquetador.infrastructure import container
+from maquetador.infrastructure.clock.reloj_sistema import RelojSistema
+
+class Congelado(RelojSistema):
+    def ahora(self):
+        return datetime.fromisoformat("{AHORA}").astimezone(self.zona)
+
+container.reloj = lambda: Congelado(container.ajustes().zona_horaria)
 from maquetador.infrastructure.grpc.servidor import main
 main()
 """
 
 
 @pytest.fixture(scope="module")
-def maquetador_real():
+def jwks_de_django():
+    """El JWKS del authorization server (la clave de los ID tokens, que firma también los tokens de servicio), por
+    HTTP en un puerto libre: el maquetador lo pide como lo pediría a http://web:8000/api/oauth/.well-known/jwks.json."""
+    clave = jwk_from_pem(settings.OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"])
+    cuerpo = json.dumps({"keys": [json.loads(clave.export_public()) | {"kid": clave.thumbprint(), "alg": "RS256"}]})
+
+    class Manejador(BaseHTTPRequestHandler):
+        def do_GET(self):  # noqa: N802
+            self.send_response(200)
+            self.send_header("Content-Type", "application/json")
+            self.end_headers()
+            self.wfile.write(cuerpo.encode())
+
+        def log_message(self, *args):
+            pass
+
+    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
+    threading.Thread(target=servidor.serve_forever, daemon=True).start()
+    yield f"http://127.0.0.1:{servidor.server_port}/jwks.json"
+    servidor.shutdown()
+
+
+@pytest.fixture(scope="module")
+def maquetador_real(jwks_de_django):
     uv = shutil.which("uv")
     if uv is None or not (MAQUETADOR / "uv.lock").exists():
         pytest.skip("Hace falta uv y el proyecto maquetador/ (en el CI, su uv sync)")
@@ -50,7 +92,8 @@ def maquetador_real():
     entorno = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {
         "MAQUETADOR_DIRECCION": destino,
         "MAQUETADOR_PROCESOS": "1",
-        "MAQUETADOR_SECRETO": settings.MAQUETADOR_SECRETO,  # el de los tests: el maquetador exige el mismo
+        "MAQUETADOR_EMISOR": settings.OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"],  # el `iss` de los tokens de servicio
+        "MAQUETADOR_JWKS_URL": jwks_de_django,
     }
     proceso = subprocess.Popen(
         [uv, "run", "--frozen", "python", "-c", ARRANCAR],
@@ -67,7 +110,7 @@ def maquetador_real():
 
 
 @pytest.mark.django_db
-def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_real):
+def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_real, gastos_backend):
     cache.clear()
     hogar, _ = hogar_con_datos
     datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
@@ -75,17 +118,48 @@ def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_
 
     with time_machine.travel(AHORA, tick=False):
         local = MaquetadorWeasyPrint().pdf(datos, "es")
-    remoto = MaquetadorGrpc(maquetador_real, timeout=20, circuito=circuito, secreto=settings.MAQUETADOR_SECRETO)
-    remoto = remoto.pdf(datos, "es")
+    remoto = MaquetadorGrpc(
+        maquetador_real,
+        timeout=20,
+        circuito=circuito,
+        tokens=gastos_backend,  # el token, del authorization server de Django (private_key_jwt)
+        audiencia=settings.MAQUETADOR_AUDIENCIA,
+    ).pdf(datos, "es")
 
     assert texto_pdf(remoto) == texto_pdf(local)
     assert "Piso Ruzafa · Octubre 2026" in texto_pdf(remoto) and "1\xa0254,50 €" in texto_pdf(remoto)
     assert "Generado el 1 de noviembre de 2026 a las 07:00." in texto_pdf(remoto)
 
 
+@pytest.mark.django_db
+@pytest.mark.parametrize("como", ["con-estadisticas", "no-disponibles"])
+def test_la_seccion_de_estadisticas_dice_lo_mismo_por_los_dos_caminos(
+    hogar_con_datos, maquetador_real, gastos_backend, como
+):
+    """Módulo 119: los campos nuevos del contrato (4 y 5) llegan y el maquetador los pinta como la plantilla de Django."""
+    cache.clear()
+    hogar, _ = hogar_con_datos
+    datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
+    datos = (
+        replace(datos, estadisticas=estadisticas_de_octubre())
+        if como == "con-estadisticas"
+        else replace(datos, estadisticas_no_disponibles=True)
+    )
+    circuito = CircuitBreaker("maquetador:paridad-119", cuentan=(MaquetadorNoDisponibleException,))
+
+    with time_machine.travel(AHORA, tick=False):
+        local = texto_pdf(MaquetadorWeasyPrint().pdf(datos, "es"))
+    remoto = MaquetadorGrpc(
+        maquetador_real, timeout=20, circuito=circuito, tokens=gastos_backend, audiencia=settings.MAQUETADOR_AUDIENCIA
+    ).pdf(datos, "es")
+
+    assert texto_pdf(remoto) == local
+    assert ("El día de la semana con más gasto: viernes, 72,30 € de media." in local) is (como == "con-estadisticas")
+
+
 @pytest.mark.django_db
 def test_ejercicio_1_en_sombra_contra_el_maquetador_de_verdad(
-    hogar_con_datos, maquetador_real, settings, caplog, monkeypatch
+    hogar_con_datos, maquetador_real, settings, caplog, monkeypatch, gastos_backend
 ):
     """INFORMES_MAQUETADOR=sombra: el informe del worker sale del local, y el del maquetador se compara sin diferencias.
 
@@ -103,3 +177,19 @@ def test_ejercicio_1_en_sombra_contra_el_maquetador_de_verdad(
 
     assert "Piso Ruzafa · Octubre 2026" in texto_pdf(pdf)
     assert "Modo sombra" not in caplog.text  # ni distinto ni error
+
+
+@pytest.mark.django_db
+def test_el_maquetador_de_verdad_no_acepta_un_token_de_otra_audiencia(hogar_con_datos, maquetador_real, gastos_backend):
+    """Un token de verdad de gastos-backend, pero para estadísticas: el maquetador lo rechaza (su `aud` no es el suyo)."""
+    hogar, _ = hogar_con_datos
+    datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
+    de_estadisticas = gastos_backend.token("https://estadisticas.gastos.internal", frozenset({"estadisticas:informes"}))
+
+    with grpc.insecure_channel(maquetador_real) as canal, pytest.raises(grpc.RpcError) as e:
+        llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
+            a_peticion(datos, "es"), metadata=[("authorization", f"Bearer {de_estadisticas}")], timeout=20
+        )
+        list(llamada)
+
+    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
```

## 9. Pact: el contrato lo escribe Django

### 9.1 El consumidor (Django)

```python
# backend/informes/tests/contratos/test_pact_estadisticas.py
"""El contrato Django → estadísticas, con Pact (módulo 119): consumer-driven. Django (el consumidor) dice qué pide y
qué necesita de la respuesta; el test lo comprueba contra el mock server de Pact con el adapter DE VERDAD
(EstadisticasPorHttp) y escribe el contrato en contratos/pacts/. Estadísticas (el proveedor) lo verifica contra su API
de verdad (estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py). El CI comprueba que el archivo está al día
(git diff), como schema.yml.

Los matchers dicen lo que importa: la forma y los tipos (un mes AAAA-MM, un importe como texto decimal, de 1 a 7 el
día), no los números de ejemplo. Un campo nuevo en la respuesta no rompe el contrato; quitar uno que Django lee, sí."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.cache import cache
from pact import Pact, match

from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio

PACTS = Path(__file__).parents[4] / "contratos" / "pacts"  # la raíz del repo: backend/../contratos/pacts
MES = match.regex("2026-10", regex=r"^[0-9]{4}-[0-9]{2}$")
IMPORTE = r"^-?[0-9]+(\.[0-9]+)?$"  # un decimal en texto: "745.50", "0"


def importe(ejemplo: str):
    return match.regex(ejemplo, regex=IMPORTE)  # texto: el dinero nunca como float


def adapter(url: str) -> EstadisticasPorHttp:
    circuito = CircuitBreaker("estadisticas:pact", cuentan=(Transitorio,))
    return EstadisticasPorHttp(
        url, tokens=TokensDeServicioFake(), audiencia="https://estadisticas.gastos.internal", circuito=circuito
    )


def interaccion(pact, descripcion, estado, hogar_id, cuerpo):
    (
        pact.upon_receiving(descripcion)
        .given(estado)
        .with_request("GET", f"/estadisticas/v1/interno/hogares/{hogar_id}/resumen-informe")
        .with_query_parameter("mes", "2026-10")
        # El token de servicio: el proveedor pone uno de verdad al verificar (no se puede guardar uno en el contrato)
        .with_header("Authorization", match.regex("Bearer token-1", regex=r"^Bearer [A-Za-z0-9._~+/-]+=*$"))
        .will_respond_with(200)
        .with_body(cuerpo, content_type="application/json")
    )


def test_el_contrato_de_gastos_backend_con_estadisticas():
    """Un solo Pact (y un solo test: con xdist, dos tests escribiendo el mismo archivo se pisarían) con las dos
    interacciones, cada una con su provider state y su hogar (dos peticiones iguales no se podrían distinguir)."""
    cache.clear()
    pact = Pact("gastos-backend", "estadisticas").with_specification("V4")
    # Solo lo que Django lee (tendencia y dia_de_mas_gasto): lo demás de la respuesta (hogar_id, mes, ultimo_evento)
    # puede cambiar sin romper a este consumidor
    con_gastos = {
        "tendencia": match.each_like(
            {"mes": MES, "gastos": importe("1254.50"), "ingresos": importe("2000.00"), "ahorro": importe("745.50")},
            min=1,
        ),
        "dia_de_mas_gasto": {"dia": match.int(5), "gasto_medio": importe("72.30")},
    }
    sin_gastos = {
        "tendencia": match.each_like(
            {"mes": MES, "gastos": importe("0"), "ingresos": importe("0"), "ahorro": importe("0")}
        ),
        "dia_de_mas_gasto": None,
    }
    interaccion(pact, "el resumen del informe de octubre", "el hogar 7 tiene gastos en octubre de 2026", 7, con_gastos)
    interaccion(pact, "el resumen de un mes sin gastos", "el hogar 8 no tiene movimientos", 8, sin_gastos)

    with pact.serve() as servidor:  # al salir, comprueba que llegaron las dos y como se esperaban
        octubre = adapter(str(servidor.url)).del_mes(7, Mes(2026, 10))
        vacio = adapter(str(servidor.url)).del_mes(8, Mes(2026, 10))

    assert octubre.tendencia[0].mes == date(2026, 10, 1) and octubre.dia_de_mas_gasto.gasto_medio == Decimal("72.30")
    assert vacio.dia_de_mas_gasto is None
    pact.write_file(PACTS, overwrite=True)
```

- **El *adapter* de verdad** contra el *mock server* de Pact: si `EstadisticasPorHttp` pidiera otra ruta, otro parámetro o no mandara `Authorization`, el *mock server* no encontraría la interacción y el test fallaría al salir de `pact.serve()`.
- **Los *matchers* dicen la forma, no los números**: un mes `^[0-9]{4}-[0-9]{2}$`, un importe como texto decimal (el dinero nunca como `float`), un entero para el día, y `each_like` para una lista de meses con esa forma. Los valores de ejemplo (`"1254.50"`) solo sirven para que el test tenga algo que leer.
- **El *token*, con una expresión regular**: un contrato no puede llevar un *token* de verdad (caduca, y es de quien lo emite). El proveedor pone uno suyo al verificar.
- **Solo lo que Django lee** (`tendencia` y `dia_de_mas_gasto`).
- **Un solo test con las dos interacciones**, cada una con su hogar. Con el *mock server* en marcha, un `Pact` ya no admite interacciones nuevas; dos tests escribiendo el mismo archivo se pisarían con `pytest-xdist`; y dos peticiones iguales con respuestas distintas no se podrían distinguir (por eso hogar 7 y hogar 8).
- **`write_file`**: escribe el contrato en `contratos/pacts/`. Sale idéntico en cada ejecución, así que se sube al repositorio y el CI comprueba con `git diff` que está al día (§12), como `schema.yml`.

<details>
<summary>El contrato que escribe: <code>contratos/pacts/gastos-backend-estadisticas.json</code></summary>

```json
{
  "consumer": {
    "name": "gastos-backend"
  },
  "interactions": [
    {
      "description": "el resumen de un mes sin gastos",
      "pending": false,
      "providerStates": [
        {
          "name": "el hogar 8 no tiene movimientos"
        }
      ],
      "request": {
        "headers": {
          "Authorization": [
            "Bearer token-1"
          ]
        },
        "matchingRules": {
          "header": {
            "Authorization": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^Bearer [A-Za-z0-9._~+/-]+=*$"
                }
              ]
            }
          }
        },
        "method": "GET",
        "path": "/estadisticas/v1/interno/hogares/8/resumen-informe",
        "query": {
          "mes": [
            "2026-10"
          ]
        }
      },
      "response": {
        "body": {
          "content": {
            "dia_de_mas_gasto": null,
            "tendencia": [
              {
                "ahorro": "0",
                "gastos": "0",
                "ingresos": "0",
                "mes": "2026-10"
              }
            ]
          },
          "contentType": "application/json",
          "encoded": false
        },
        "headers": {
          "Content-Type": [
            "application/json"
          ]
        },
        "matchingRules": {
          "body": {
            "$.tendencia": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "type"
                }
              ]
            },
            "$.tendencia[*].ahorro": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].gastos": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].ingresos": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].mes": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^[0-9]{4}-[0-9]{2}$"
                }
              ]
            }
          }
        },
        "status": 200
      },
      "type": "Synchronous/HTTP"
    },
    {
      "description": "el resumen del informe de octubre",
      "pending": false,
      "providerStates": [
        {
          "name": "el hogar 7 tiene gastos en octubre de 2026"
        }
      ],
      "request": {
        "headers": {
          "Authorization": [
            "Bearer token-1"
          ]
        },
        "matchingRules": {
          "header": {
            "Authorization": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^Bearer [A-Za-z0-9._~+/-]+=*$"
                }
              ]
            }
          }
        },
        "method": "GET",
        "path": "/estadisticas/v1/interno/hogares/7/resumen-informe",
        "query": {
          "mes": [
            "2026-10"
          ]
        }
      },
      "response": {
        "body": {
          "content": {
            "dia_de_mas_gasto": {
              "dia": 5,
              "gasto_medio": "72.30"
            },
            "tendencia": [
              {
                "ahorro": "745.50",
                "gastos": "1254.50",
                "ingresos": "2000.00",
                "mes": "2026-10"
              }
            ]
          },
          "contentType": "application/json",
          "encoded": false
        },
        "headers": {
          "Content-Type": [
            "application/json"
          ]
        },
        "matchingRules": {
          "body": {
            "$.dia_de_mas_gasto.dia": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "integer"
                }
              ]
            },
            "$.dia_de_mas_gasto.gasto_medio": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "type",
                  "min": 1
                }
              ]
            },
            "$.tendencia[*].ahorro": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].gastos": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].ingresos": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^-?[0-9]+(\\.[0-9]+)?$"
                }
              ]
            },
            "$.tendencia[*].mes": {
              "combine": "AND",
              "matchers": [
                {
                  "match": "regex",
                  "regex": "^[0-9]{4}-[0-9]{2}$"
                }
              ]
            }
          }
        },
        "status": 200
      },
      "type": "Synchronous/HTTP"
    }
  ],
  "metadata": {
    "pactRust": {
      "ffi": "0.5.13",
      "models": "1.3.18"
    },
    "pactSpecification": {
      "version": "4.0"
    }
  },
  "provider": {
    "name": "estadisticas"
  }
}
```

</details>

### 9.2 El proveedor (estadísticas)

```python
# estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py
"""Estadísticas cumple el contrato que escribe Django (módulo 119): Pact, lado del proveedor.

El contrato es contratos/pacts/gastos-backend-estadisticas.json (lo genera el test del consumidor,
backend/informes/tests/contratos/). Aquí se arranca la API DE VERDAD (uvicorn, en un puerto libre, con su base de datos
de los tests) y el verifier de Pact le repite cada petición del contrato y compara la respuesta con los matchers. Antes
de cada una, el «provider state» (`given(...)`) deja la base de datos como esa interacción espera.

El token no va en el contrato (caduca, y es de quien lo emite): el verifier pone uno de verdad para estadísticas en la
cabecera Authorization de cada petición, firmado con la clave del authorization server de los tests."""

import socket
import threading
import time
from datetime import date
from pathlib import Path

import pytest
import uvicorn
from pact import Verifier
from sqlalchemy import text

from estadisticas.api import app
from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.api.v1.test_api import movimiento

PACT = Path(__file__).parents[5] / "contratos" / "pacts" / "gastos-backend-estadisticas.json"


@pytest.fixture
def api():
    """La API de verdad en un puerto libre, con «hoy» el 1 de noviembre de 2026 (el día del informe de octubre)."""
    app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 11, 1))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="warning"))
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    while not servidor.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{puerto}"
    servidor.should_exit = True
    hilo.join(5)
    app.dependency_overrides.pop(container.reloj, None)


def vaciar():
    with motor().begin() as c:
        c.execute(text("TRUNCATE movimientos, membresias, progreso, sesiones_cerradas, versiones_borradas"))


def con_gastos_en_octubre(*args, **kwargs):
    vaciar()
    movimiento(1, "2026-10-02", "-90.00", hogar_id=7)  # viernes
    movimiento(2, "2026-10-05", "-20.00", hogar_id=7)  # lunes
    movimiento(3, "2026-09-10", "2000.00", hogar_id=7)


def sin_movimientos(*args, **kwargs):
    vaciar()


@pytest.mark.skipif(not PACT.exists(), reason="sin el contrato: lo escribe el test del consumidor (backend)")
def test_estadisticas_cumple_el_contrato_de_gastos_backend(api, token_de_servicio):
    verifier = (
        Verifier("estadisticas", host="127.0.0.1")
        .add_transport(url=api)
        .add_source(PACT)
        .state_handler(
            {
                "el hogar 7 tiene gastos en octubre de 2026": con_gastos_en_octubre,
                "el hogar 8 no tiene movimientos": sin_movimientos,
            },
            teardown=False,
        )
        .add_custom_header("Authorization", f"Bearer {token_de_servicio()}")
    )
    verifier.verify()  # lanza si alguna interacción no cumple (y dice cuál y por qué)
```

- **La API de verdad, con uvicorn, en un puerto libre**, y su base de datos de los tests. El *verifier* le hace peticiones HTTP de verdad: lo que se comprueba es lo que vería Django.
- **Los *provider states***: antes de cada interacción, una función deja la base de datos como la interacción espera ("el hogar 7 tiene gastos en octubre de 2026"). El nombre del estado es el que escribió el consumidor con `given(...)`: es parte del contrato.
- **`add_custom_header("Authorization", …)`**: un *token* de servicio de verdad, firmado con la clave del AS de los tests. Sin él, el *endpoint* respondería 401 y no se verificaría nada.
- **`host="127.0.0.1"`**: el *verifier* compara el *host* de la URL con el suyo, y con el valor por defecto (`localhost`) contra una URL en `127.0.0.1` daría *Host mismatch*.

En verde:

```text
Verifying a pact between gastos-backend and estadisticas
  el resumen de un mes sin gastos (0s loading, 40ms verification)
     Given el hogar 8 no tiene movimientos
    returns a response which
      has status code 200 (OK)
      includes headers
        "Content-Type" with value "application/json" (OK)
      has a matching body (OK)
  el resumen del informe de octubre (0s loading, 28ms verification)
     Given el hogar 7 tiene gastos en octubre de 2026
    returns a response which
      has status code 200 (OK)
      includes headers
        "Content-Type" with value "application/json" (OK)
      has a matching body (OK)
.
=============================== warnings summary ===============================
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
1 passed, 1 warning in 1.67s
```

Y lo que pasa si estadísticas renombra `dia_de_mas_gasto` en su esquema (`dia_con_mas_gasto`), recortado:

```text
Verifying a pact between gastos-backend and estadisticas
  el resumen de un mes sin gastos (0s loading, 39ms verification)
     Given el hogar 8 no tiene movimientos
    returns a response which
      has status code 200 (OK)
      includes headers
        "Content-Type" with value "application/json" (OK)
      has a matching body (FAILED)
  el resumen del informe de octubre (0s loading, 32ms verification)
     Given el hogar 7 tiene gastos en octubre de 2026
    returns a response which
      has status code 200 (OK)
      includes headers
        "Content-Type" with value "application/json" (OK)
      has a matching body (FAILED)
Failures:
1) Verifying a pact between gastos-backend and estadisticas Given el hogar 8 no tiene movimientos - el resumen de un mes sin gastos
    1.1) has a matching body
           $ -> Actual map is missing the following keys: dia_de_mas_gasto
    {
    -  "dia_de_mas_gasto": null,
    +  "dia_con_mas_gasto": null,
  "hogar_id": 8,
  "mes": "2026-10",
      "tendencia": [
    {
      "ahorro": "0",
      "gastos": "0",
      "ingresos": "0",
    +      "mes": "2026-05"
    },
    {
      "ahorro": "0",
      "gastos": "0",
      "ingresos": "0",
      "mes": "2026-06"
    },
    {
      "ahorro": "0",
      "gastos": "0",
```

Un campo **nuevo** en la respuesta, en cambio, sigue en verde (`1 passed`): Django no lo pidió, así que no le afecta.

## 10. Los tests de ataque

Cada regla de seguridad del módulo tiene un test que intenta saltársela. Son los que hay que mirar primero si se toca este código.

### 10.1 Contra `private_key_jwt` (el AS)

```python
# backend/oauth/tests/infrastructure/web/test_private_key_jwt.py
"""private_key_jwt (RFC 7523 y el RFC 10070, que lo actualiza), módulo 119: el cliente se autentica con una aserción
firmada con su clave privada. Cada regla, con su ataque (como los del 90): la aserción que se repite, la que se hizo
para el token endpoint, la caducada, la de una clave que no está registrada…"""

import base64
import logging
import time

import jwt
import pytest
from django.test import Client
from oauth2_provider.models import Application

from core.infrastructure.identidad.claves_de_servicio import nueva_clave_de_servicio
from oauth.tests.infrastructure.servicio import EMISOR, TIPO, TOKEN, asercion, pedir, registrar_backend

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def backend():
    return registrar_backend()


def rechazada(r):
    return r.status_code == 401 and r.json()["error"] == "invalid_client" and "access_token" not in r.json()


def test_con_su_clave_entra():
    assert pedir().status_code == 200


def test_la_misma_asercion_dos_veces_no(caplog):
    una = asercion()
    assert pedir(una).status_code == 200
    with caplog.at_level(logging.INFO):
        assert rechazada(pedir(una))  # quien la ha visto pasar (un log, un proxy) no puede reutilizarla
    assert "jti repetido" in caplog.text


def test_el_aud_es_el_issuer_y_no_la_url_del_token_endpoint(caplog):
    """RFC 10070: con el `aud` que dejaba el RFC 7523 (el token endpoint, que el cliente lee de los metadatos), un
    servidor que anuncia como suyo el endpoint de otro recibe una aserción que vale en ese otro (audience injection).
    Solo el issuer, como único valor."""
    with caplog.at_level(logging.INFO):
        assert rechazada(pedir(asercion(aud=f"{EMISOR}/token/")))
        assert rechazada(pedir(asercion(aud=f"{EMISOR}/token")))
    assert "aud es el token endpoint" in caplog.text
    assert rechazada(pedir(asercion(aud=[EMISOR, "https://otro.example.com"])))  # varios: tampoco
    assert rechazada(pedir(asercion(aud="https://otro.example.com/oauth")))
    assert pedir(asercion(aud=[EMISOR])).status_code == 200  # una lista de uno es el mismo valor


def test_caducada_o_demasiado_larga(caplog):
    ahora = int(time.time())
    with caplog.at_level(logging.INFO):
        assert rechazada(pedir(asercion(iat=ahora - 120, exp=ahora - 60)))
        assert rechazada(pedir(asercion(exp=ahora + 3600)))  # una «aserción» de una hora es un secreto con otro nombre
        assert rechazada(pedir(asercion(iat=ahora - 50, exp=ahora + 50)))  # 100 s de vida
    assert "caducada" in caplog.text and "vive más de 60 s" in caplog.text


@pytest.mark.parametrize("falta", ["exp", "jti", "aud", "sub"])
def test_sin_un_claim_obligatorio(falta):
    assert rechazada(pedir(asercion(**{falta: None})))


def test_una_clave_que_no_esta_registrada(caplog):
    otra = nueva_clave_de_servicio()
    with caplog.at_level(logging.INFO):
        assert rechazada(pedir(asercion(otra)))  # su kid no está
        mismo_kid = jwt.get_unverified_header(asercion())["kid"]
        assert rechazada(pedir(asercion(otra, cabecera={"kid": mismo_kid})))  # con el kid bueno: la firma no cuadra
    assert "clave no registrada" in caplog.text


def test_alg_none_y_hs256_con_la_clave_publica():
    claims = {"iss": "gastos-backend", "sub": "gastos-backend", "aud": EMISOR, "exp": int(time.time()) + 60, "jti": "a"}
    sin_firma = jwt.encode(claims, None, algorithm="none")
    assert rechazada(pedir(sin_firma))
    # La confusión de algoritmos: HS256 con la clave PÚBLICA (que cualquiera puede leer) como secreto
    publica = Application.objects.get(client_id="gastos-backend").cliente_gastos.jwks["keys"][0]
    hs = jwt.encode(claims | {"jti": "b"}, publica["n"], algorithm="HS256", headers={"kid": publica["kid"]})
    assert rechazada(pedir(hs))


def test_un_access_token_no_es_una_asercion():
    """typ: un at+jwt (o un ID token, que va firmado por el servidor y no por el cliente) no sirve para autenticarse."""
    assert rechazada(pedir(asercion(cabecera={"typ": "at+jwt"})))
    assert pedir(asercion(cabecera={"typ": "JWT"})).status_code == 200  # el genérico se admite (RFC 7523)


def test_iss_sub_y_client_id_tienen_que_ser_el_mismo():
    registrar_backend(nueva_clave_de_servicio(), client_id="otro-servicio")
    assert rechazada(pedir(asercion(sub="otro-servicio")))
    assert rechazada(pedir(asercion(), client_id="otro-servicio"))


def test_otro_tipo_de_asercion_o_repetida():
    assert rechazada(pedir(client_assertion_type="urn:ietf:params:oauth:client-assertion-type:saml2-bearer"))
    datos = {
        "grant_type": "client_credentials",
        "scope": "maquetador:maquetar",
        "resource": "https://maquetador.gastos.internal",
    }
    datos |= {"client_assertion_type": TIPO, "client_assertion": [asercion(), asercion()]}
    r = Client().post(TOKEN, datos)  # DOT se quedaría con la última: el token endpoint lo rechaza antes (RFC 6749 §3.2)
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"


def test_un_cliente_con_claves_no_entra_con_el_secreto():
    """DOT guarda un secreto para todo cliente confidencial; este no se ha enseñado nunca, pero aunque alguien lo
    tuviera (o lo forzara en la base de datos), con claves registradas solo vale la aserción."""
    app = Application.objects.get(client_id="gastos-backend")
    app.client_secret, app.hash_client_secret = "conocido", True
    app.save()
    basic = base64.b64encode(b"gastos-backend:conocido").decode()
    datos = {
        "grant_type": "client_credentials",
        "scope": "maquetador:maquetar",
        "resource": "https://maquetador.gastos.internal",
    }
    assert rechazada(Client().post(TOKEN, datos, HTTP_AUTHORIZATION=f"Basic {basic}"))


def test_la_respuesta_no_dice_que_ha_fallado():
    r = pedir(asercion(aud=f"{EMISOR}/token/"))
    assert r.json() == {"error": "invalid_client"}  # el motivo, al log del servidor (lo prueba quien lo mira)
```

| Ataque | Lo que responde el AS | Lo que queda en el *log* |
|---|---|---|
| La misma aserción dos veces | `401 invalid_client` la segunda | `jti repetido` |
| `aud` = URL del *token endpoint* (con y sin barra) | `401 invalid_client` | `aud es el token endpoint, no el issuer` |
| Varios `aud`, u otro | `401 invalid_client` | `aud […]` |
| Caducada, de una hora, de 100 s | `401 invalid_client` | `caducada` / `vive más de 60 s` |
| Sin `exp`, `jti`, `aud` o `sub` | `401 invalid_client` | el motivo (el *claim* que falta, o `iss y sub…`) |
| Firmada con otra clave (otro `kid`, o el `kid` bueno con otra firma) | `401 invalid_client` | `clave no registrada` / `firma o claims` |
| `alg=none`, o HS256 con la clave pública como secreto | `401 invalid_client` | `alg …` |
| Un `at+jwt` como aserción | `401 invalid_client` | `typ 'at+jwt'` |
| `iss` ≠ `sub`, o un `client_id` ajeno en el cuerpo | `401 invalid_client` | el motivo |
| Otro `client_assertion_type`, o dos aserciones | `401 invalid_client` / `400 invalid_request` | — |
| El secreto (que existe en la base de datos) de un cliente con claves | `401 invalid_client` | `tiene claves (private_key_jwt) y ha venido con secreto` |

Y el último test: la respuesta nunca dice qué ha fallado.

### 10.2 Contra el maquetador (gRPC)

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_servidor.py b/maquetador/tests/infrastructure/grpc/test_servidor.py
--- a/maquetador/tests/infrastructure/grpc/test_servidor.py
+++ b/maquetador/tests/infrastructure/grpc/test_servidor.py
@@ -6,6 +6,7 @@ import threading
 import time
 
 import grpc
+import jwt
 import pytest
 from grpc_health.v1 import health_pb2, health_pb2_grpc
 from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc
@@ -18,7 +19,17 @@ from maquetador.infrastructure.pdf.generador_weasyprint import GeneradorWeasyPri
 from tests.fakes.datos import datos_de_octubre
 from tests.fakes.generador_fake import GeneradorFake
 from tests.fakes.reloj_fake import RelojFake
-from tests.infrastructure.conftest import AUTORIZADO, GENERADO, SECRETO, texto_pdf
+from tests.infrastructure.conftest import (
+    AUTORIZADO,
+    EMISOR,
+    GENERADO,
+    autorizado,
+    jwks,
+    nueva_clave,
+    texto_pdf,
+    token,
+    validador,
+)
 from tests.infrastructure.grpc.peticion import peticion
 
 
@@ -27,12 +38,11 @@ async def arrancar():
     """await arrancar(generador, **ajustes) → un canal a un servidor nuevo, ya SERVING. Al acabar, todo se cierra."""
     abiertos = []
 
-    async def _arrancar(generador, **cambios):
-        a = Ajustes(
-            _env_file=None, **({"direccion": "127.0.0.1:0", "tiempo_minimo": 0.0, "secreto": SECRETO} | cambios)
-        )
+    async def _arrancar(generador, *, claves=None, **cambios):
+        base = {"direccion": "127.0.0.1:0", "tiempo_minimo": 0.0, "emisor": EMISOR, "jwks_url": "http://as.test/jwks"}
+        a = Ajustes(_env_file=None, **(base | cambios))
         caso_de_uso = MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO))
-        servidor, salud, puerto = crear_servidor(a, lambda: caso_de_uso)
+        servidor, salud, puerto = crear_servidor(a, lambda: caso_de_uso, validador(claves))
         await servidor.start()
         await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
         canal = grpc.aio.insecure_channel(f"127.0.0.1:{puerto}")
@@ -163,18 +173,49 @@ async def test_con_reflection_en_desarrollo(arrancar):
     ]
 
 
-# ── Quién llama: authorization: Bearer <secreto> en la metadata ──
+# ── Quién llama (módulo 119): un JWT de servicio, con cada comprobación de RFC 9068 §4 ──
+def sin_firma() -> str:
+    return token(alg="none")
+
+
+def hs256_con_la_publica() -> str:
+    """La confusión de algoritmos: un HS256 «firmado» con algo que tiene cualquiera (la clave pública del JWKS). No
+    llega ni a comprobarse la firma: HS256 no está en la lista blanca."""
+    return token(alg="HS256", clave=jwks()["keys"][0]["n"])  # el módulo de la pública: lo publica el JWKS
+
+
 @pytest.mark.parametrize(
     "metadata",
     [
         None,
-        (("authorization", "Bearer otro"),),
-        (("authorization", SECRETO),),
-        (("authorization", f"bearer {SECRETO}"),),
+        (("authorization", "Bearer no-es-un-jwt"),),
+        (("authorization", token()),),  # sin «Bearer»
+        (("authorization", f"Bearer {sin_firma()}"),),
+        (("authorization", f"Bearer {hs256_con_la_publica()}"),),
+        autorizado(typ="JWT"),  # un ID token: firmado con la misma clave, pero no es un access token
+        autorizado(aud="https://estadisticas.gastos.internal"),  # un token para otro servicio
+        autorizado(iss="https://otro.example.com/oauth"),
+        autorizado(vida=-60),  # caducado (más allá del margen)
+        autorizado(clave=nueva_clave()),  # firmado con otra clave, con el kid de la buena
+        autorizado(kid="otra"),  # un kid que el JWKS no tiene
+        autorizado(client_id=None),  # sin un claim obligatorio de RFC 9068
+    ],
+    ids=[
+        "sin-metadata",
+        "no-es-un-jwt",
+        "sin-bearer",
+        "alg-none",
+        "hs256-con-la-publica",
+        "id-token-typ",
+        "otra-audiencia",
+        "otro-emisor",
+        "caducado",
+        "otra-clave",
+        "kid-desconocido",
+        "sin-client-id",
     ],
-    ids=["sin-metadata", "otro-secreto", "sin-bearer", "bearer-en-minusculas"],
 )
-async def test_sin_el_secreto_unauthenticated_y_ni_se_maqueta(arrancar, metadata):
+async def test_sin_un_token_de_servicio_valido_unauthenticated_y_ni_se_maqueta(arrancar, metadata):
     generador = GeneradorFake()
     canal = await arrancar(generador)
 
@@ -182,26 +223,54 @@ async def test_sin_el_secreto_unauthenticated_y_ni_se_maqueta(arrancar, metadata
         await maquetar(canal, peticion(datos_de_octubre()), metadata=metadata, timeout=5)
 
     assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and generador.llamadas == []
-    assert SECRETO not in e.value.details()  # el mensaje no dice cuál es
+    assert e.value.details() in ("Falta el token de servicio", "El token de servicio no vale")  # sin el motivo
+
+
+async def test_un_token_sin_el_scope_permission_denied(arrancar):
+    generador = GeneradorFake()
+    canal = await arrancar(generador)
+    with pytest.raises(grpc.aio.AioRpcError) as e:
+        await maquetar(
+            canal, peticion(datos_de_octubre()), metadata=autorizado(scope="estadisticas:informes"), timeout=5
+        )
+    assert e.value.code() is grpc.StatusCode.PERMISSION_DENIED and generador.llamadas == []
+    assert e.value.details() == "Falta el scope maquetador:maquetar"
 
 
-async def test_con_el_secreto_maqueta(arrancar):
+async def test_con_el_token_maqueta(arrancar):
     canal = await arrancar(GeneradorFake(b"%PDF-1.7 autorizado"))
     assert await maquetar(canal, peticion(datos_de_octubre()), timeout=5) == (b"%PDF-1.7 autorizado", 1)
+    metadata = (("authorization", "bearer " + token()),)  # RFC 6750: el esquema, en mayúsculas o minúsculas
+    assert await maquetar(canal, peticion(datos_de_octubre()), metadata=metadata, timeout=5)
+
+
+async def test_sin_el_jwks_y_sin_claves_conocidas_unavailable(arrancar):
+    """No poder comprobar no es «no vale»: UNAVAILABLE (quien llama reintenta o abre su circuito), no
+    UNAUTHENTICATED."""
+
+    class SinRed:
+        def clave(self, _token):
+            raise jwt.PyJWKClientConnectionError("sin red")
+
+    canal = await arrancar(GeneradorFake(), claves=SinRed())
+    with pytest.raises(grpc.aio.AioRpcError) as e:
+        await maquetar(canal, peticion(datos_de_octubre()), timeout=5)
+    assert e.value.code() is grpc.StatusCode.UNAVAILABLE
 
 
-async def test_la_salud_no_pide_secreto(arrancar):
-    """La consulta el healthcheck de Docker (maquetador/salud.py), que no tiene por qué conocerlo."""
+async def test_la_salud_no_pide_token(arrancar):
+    """La consulta el healthcheck de Docker (maquetador/salud.py), que no tiene credenciales."""
     canal = await arrancar(GeneradorFake())
     r = await health_pb2_grpc.HealthStub(canal).Check(health_pb2.HealthCheckRequest(service=""), timeout=2)
     assert r.status == health_pb2.HealthCheckResponse.SERVING
 
 
-async def test_reflection_tambien_pide_el_secreto(arrancar):
+async def test_reflection_pide_un_token_pero_no_el_scope(arrancar):
     canal = await arrancar(GeneradorFake(), reflection=True)
     with pytest.raises(grpc.aio.AioRpcError) as e:
         await listar_servicios(canal, metadata=None)
     assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
+    assert len(await listar_servicios(canal, metadata=autorizado(scope="estadisticas:informes"))) == 3
 
 
 async def test_ejercicio_2_el_campo_nuevo_y_un_cliente_que_no_lo_conoce(arrancar):
```

**Doce rechazos con `UNAUTHENTICATED`** (sin *metadata*, algo que no es un JWT, sin `Bearer`, `alg=none`, HS256, un ID token por su `typ`, otra audiencia, otro emisor, caducado, otra clave con el `kid` bueno, un `kid` desconocido, sin `client_id`), en todos **sin llamar al generador** de PDF y sin el motivo en la respuesta; `PERMISSION_DENIED` sin el *scope*; `bearer` en minúsculas vale; `UNAVAILABLE` sin JWKS ni claves conocidas; la salud sin *token*; la *reflection* con un *token* sin *scope*.

### 10.3 Contra estadísticas (REST)

```python
# estadisticas/tests/infrastructure/api/v1/test_interno.py
"""Los endpoints internos (módulo 119): solo para servicios, con un JWT de servicio (RFC 9068) del authorization
server de Django. Los ataques del 90, en este lado: alg=none, un ID token (typ), otra audiencia, el JWT de la SPA,
scope insuficiente… Y la auditoría: quién pidió qué."""

import logging
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from estadisticas.api import app
from estadisticas.infrastructure import container
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.api.v1.test_api import movimiento
from tests.infrastructure.conftest import _par_de_claves

cliente = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _ciclo_de_vida():
    """`with cliente`: arranca el lifespan (el motor asíncrono) y usa UN event loop para todas las peticiones."""
    with cliente:
        yield


URL = "/estadisticas/v1/interno/hogares/1/resumen-informe"


@pytest.fixture(autouse=True)
def hoy():
    app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 11, 1))
    yield
    app.dependency_overrides.pop(container.reloj, None)


def get(tk=None, mes="2026-10"):
    return cliente.get(URL, params={"mes": mes}, headers={"Authorization": f"Bearer {tk}"} if tk else {})


def test_el_resumen_del_mes_para_gastos_backend(token_de_servicio, caplog):
    movimiento(1, "2026-10-02", "-90.00")  # viernes
    movimiento(2, "2026-10-05", "-20.00")  # lunes
    movimiento(3, "2026-09-10", "1500.00")

    with caplog.at_level(logging.INFO, logger="estadisticas.auditoria"):
        r = get(token_de_servicio())

    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["mes"] == "2026-10" and [m["mes"] for m in cuerpo["tendencia"]] == [
        "2026-05",
        "2026-06",
        "2026-07",
        "2026-08",
        "2026-09",
        "2026-10",
    ]
    assert cuerpo["tendencia"][4]["ingresos"] == "1500.00" and cuerpo["tendencia"][5]["gastos"] == "110.00"
    assert cuerpo["dia_de_mas_gasto"] == {"dia": 5, "gasto_medio": "18.00"}  # 90 € entre los 5 viernes de octubre
    assert "resumen-informe hogar=1 mes=2026-10 por gastos-backend (jti j-1)" in caplog.text
    assert token_de_servicio()[:20] not in caplog.text  # el token, nunca en el log


def test_un_mes_sin_nada(token_de_servicio):
    cuerpo = get(token_de_servicio()).json()
    assert cuerpo["dia_de_mas_gasto"] is None and all(
        m["gastos"] == "0" or Decimal(m["gastos"]) == 0 for m in cuerpo["tendencia"]
    )


def test_un_mes_mal_formado_es_422(token_de_servicio):
    assert get(token_de_servicio(), mes="2026-1").status_code == 422


@pytest.mark.parametrize(
    "caso",
    [
        "sin_token",
        "alg_none",
        "id_token",
        "otra_audiencia",
        "otro_emisor",
        "caducado",
        "otra_clave",
        "kid_desconocido",
        "jwt_de_la_spa",
        "sin_client_id",
    ],
)
def test_401_invalid_token(token_de_servicio, token, caso):
    tk = {
        "sin_token": None,
        "alg_none": token_de_servicio(alg="none"),
        "id_token": token_de_servicio(typ="JWT"),  # firmado con la misma clave, pero no es un access token
        "otra_audiencia": token_de_servicio(aud="https://maquetador.gastos.internal"),
        "otro_emisor": token_de_servicio(iss="https://otro.example.com/oauth"),
        "caducado": token_de_servicio(vida=-60),
        "otra_clave": token_de_servicio(clave=_par_de_claves()[0]),  # el kid bueno, la firma de otra
        "kid_desconocido": token_de_servicio(kid="inventado"),
        "jwt_de_la_spa": token(5),  # el de una persona: otro emisor, otra audiencia y sin typ at+jwt
        "sin_client_id": token_de_servicio(client_id=None),
    }[caso]
    r = get(tk)
    assert r.status_code == 401
    if tk is not None:
        assert r.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'  # el cliente sabe que pida otro


def test_403_sin_el_scope(token_de_servicio):
    r = get(token_de_servicio(scope="maquetador:maquetar"))
    assert r.status_code == 403
    assert r.headers["WWW-Authenticate"] == 'Bearer error="insufficient_scope", scope="estadisticas:informes"'


def test_503_si_no_se_puede_comprobar(token_de_servicio, jwks):
    jwks.caido = True
    assert get(token_de_servicio()).status_code == 503


def test_el_token_de_servicio_no_abre_los_endpoints_de_las_personas(token_de_servicio):
    r = cliente.get("/estadisticas/v1/hogares/1/tendencia", headers={"Authorization": f"Bearer {token_de_servicio()}"})
    assert r.status_code == 401
```

- **Diez casos de 401 `invalid_token`**, entre ellos **el JWT de la SPA**: el de una persona no abre un *endpoint* de servicios (otro emisor, otra audiencia y sin `typ: at+jwt`).
- **Y al revés**: un *token* de servicio no abre los *endpoints* de las personas (`/tendencia` responde 401). Cada *endpoint* sabe qué clase de *token* espera.

## 11. Producción, Caddy y Compose

### 11.1 Producción, sin las dos llamadas nuevas (hasta el 120)

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -16,7 +16,14 @@ SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # lo pone Caddy (
 # USE_X_FORWARDED_HOST sigue en False (módulo 86): el Host que valida Django es el de la API, el que pone Vercel
 # al reenviar. Las URLs que el navegador ve (los enlaces de los correos) salen de FRONTEND_URL.
 SECURE_SSL_REDIRECT = True
-SECURE_REDIRECT_EXEMPT = [r"^health/", r"^api/v1/auth/jwks/$"]  # HTTP dentro de la red interna: sondas y JWKS
+# HTTP dentro de la red interna: sondas y JWKS; y, desde el 119, el token endpoint y el JWKS del AS, que los servicios
+# piden a http://web:8000 (sin pasar por Caddy no hay X-Forwarded-Proto, y la redirección iría a un HTTPS que no existe)
+SECURE_REDIRECT_EXEMPT = [
+    r"^health/",
+    r"^api/v1/auth/jwks/$",
+    r"^api/oauth/token/$",
+    r"^api/oauth/\.well-known/jwks\.json$",
+]
 SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
 SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)  # súbelo a 1 año cuando todo funcione
 SECURE_HSTS_INCLUDE_SUBDOMAINS = True
@@ -37,6 +44,7 @@ JWT_REFRESH_COOKIE["secure"] = True  # módulo 35
 # ── Authorization server (módulo 90): sin valores por defecto, que no se despliegue con los de desarrollo ──
 OAUTH_ISSUER = env("OAUTH_ISSUER")  # https://gastos.tudominio.com/api/oauth
 OAUTH2_PROVIDER.update(urls_del_emisor(OAUTH_ISSUER))
+CLIENTE_DE_SERVICIO = cliente_de_servicio(OAUTH_ISSUER)  # módulo 119 (OAUTH_TOKEN_URL_INTERNA: http://web:8000/…)
 ASISTENTE_MCP_URL = f"{FRONTEND_URL}/api/mcp"  # módulo 104: el mismo origen que el authorization server
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = env.str("OIDC_RSA_PRIVATE_KEY", multiline=True)
 # (OIDC_RSA_PRIVATE_KEYS_INACTIVE, el de base.py: vacío salvo mientras se rota la clave, ejercicio 2 y runbook)
@@ -118,12 +126,14 @@ MAILERS = {
 IA_API_KEY = env("IA_API_KEY")
 
 # ── Informes (módulo 118): en producción, el PDF lo hace Django ──
-# El maquetador por gRPC solo se autentica con un secreto compartido que, sin TLS, viaja en claro: en este módulo existe
-# solo en desarrollo. Entra en producción con el JWT de servicio (119) y mTLS (120)
+# Las llamadas al maquetador ya llevan un JWT de servicio (119), pero sin TLS ese token viaja en claro por la red
+# interna: el maquetador y la sección de estadísticas entran en producción con mTLS (120)
 if INFORMES_MAQUETADOR != "local":
-    raise ImproperlyConfigured("INFORMES_MAQUETADOR: en producción, local (el maquetador aún no tiene mTLS ni JWT)")
-if MAQUETADOR_SECRETO == "desarrollo-no-es-un-secreto":  # el de .env.example: está en el repositorio
-    raise ImproperlyConfigured("MAQUETADOR_SECRETO: el de desarrollo, en producción")
+    raise ImproperlyConfigured("INFORMES_MAQUETADOR: en producción, local (el maquetador aún no tiene mTLS)")
+if INFORMES_ESTADISTICAS_URL:
+    raise ImproperlyConfigured(
+        "INFORMES_ESTADISTICAS_URL: en producción, vacía (el token de servicio no viaja sin TLS hasta el 120)"
+    )
 
 # ── Logs en JSON (módulo 30) ──
 LOGGING["handlers"]["consola"]["formatter"] = "json"
```

- **Las dos llamadas nuevas, apagadas**: el maquetador, local, y la URL de estadísticas, vacía. Sin TLS, el *token* viajaría en claro por la red interna.
- **Las dos URLs internas del AS, exentas de la redirección a HTTPS.** Los servicios piden el *token endpoint* (`OAUTH_TOKEN_URL_INTERNA`) y el JWKS del AS a `http://web:8000`, por la red interna. Esa petición no pasa por Caddy, así que no trae `X-Forwarded-Proto: https`, y `SECURE_SSL_REDIRECT` le contestaría con un 301 a `https://web:8000`, donde no escucha nadie: httpx no sigue la redirección (el *token* se rechaza) y `PyJWKClient` sí la sigue (y falla el TLS). Es la misma excepción que el JWKS de la SPA en el 85. Solo esas dos rutas: el resto del AS (`authorize`, `revoke_token`) y de la API se sigue redirigiendo.

Las dos cosas, con sus tests (el mismo arranque de `prod.py` en un proceso aparte que usa el 86 para sus otras reglas; el de la redirección pasa cada ruta por el `SecurityMiddleware` de Django como una petición por HTTP a `web:8000`, sin `X-Forwarded-Proto`):

```diff
diff --git a/backend/core/tests/test_ajustes_de_produccion.py b/backend/core/tests/test_ajustes_de_produccion.py
--- a/backend/core/tests/test_ajustes_de_produccion.py
+++ b/backend/core/tests/test_ajustes_de_produccion.py
@@ -78,3 +78,56 @@ def test_s3_compatible_fuera_de_aws_con_sus_claves():
         S3_REGION="auto",
     )
     assert (a["s3"]["access_key"], a["s3"]["region_name"]) == ("ak", "auto")
+
+
+@pytest.mark.parametrize(
+    ("variable", "valor"),
+    [("INFORMES_MAQUETADOR", "grpc"), ("INFORMES_ESTADISTICAS_URL", "http://estadisticas-api:8000")],
+)
+def test_sin_tls_los_tokens_de_servicio_no_salen_en_produccion(variable, valor):
+    """Módulo 119: el JWT de servicio viajaría en claro por la red interna; las dos llamadas entran con mTLS (120)."""
+    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "S3_", "DB_", "DATABASE_"))}
+    entorno |= COMUNES | {"DATABASE_URL": "postgresql://gastos@db/gastos", variable: valor}
+    salida = subprocess.run([sys.executable, "-c", LEER], cwd=BACKEND, env=entorno, capture_output=True, text=True)
+    assert salida.returncode != 0 and variable in salida.stderr
+
+
+REDIRIGE = """
+import django, json, sys
+django.setup()
+from django.http import HttpResponse
+from django.middleware.security import SecurityMiddleware
+from django.test import RequestFactory
+from django.urls import resolve
+seguridad = SecurityMiddleware(lambda peticion: HttpResponse("ok"))
+directa = RequestFactory(HTTP_HOST="web:8000")  # por HTTP, sin X-Forwarded-Proto: no pasa por Caddy
+estados = {}
+for ruta in json.loads(sys.argv[1]):
+    resolve(ruta)  # que la ruta exista: un 200 de una ruta que no es la del AS no probaría nada
+    estados[ruta] = seguridad(directa.get(ruta)).status_code
+print(json.dumps(estados))
+"""
+
+
+def _estados_por_http_directo(rutas: list[str]) -> dict[str, int]:
+    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "S3_", "DB_", "DATABASE_"))}
+    entorno |= COMUNES | {"DATABASE_URL": "postgresql://gastos@db/gastos"}
+    salida = subprocess.run(
+        [sys.executable, "-c", REDIRIGE, json.dumps(rutas)], cwd=BACKEND, env=entorno, capture_output=True, text=True
+    )
+    assert salida.returncode == 0, salida.stderr[-2000:]
+    return json.loads(salida.stdout.strip().splitlines()[-1])
+
+
+def test_lo_que_se_pide_por_la_red_interna_no_se_redirige_a_https():
+    """Módulo 119: el token endpoint y el JWKS del AS se piden a http://web:8000 (OAUTH_TOKEN_URL_INTERNA, el
+    OAUTH_JWKS_URL de estadísticas y el MAQUETADOR_JWKS_URL). Con SECURE_SSL_REDIRECT, un 301 a https://web:8000,
+    donde no escucha nadie: httpx no lo sigue (token rechazado) y PyJWKClient sí (y falla el TLS)."""
+    internas = ["/api/oauth/token/", "/api/oauth/.well-known/jwks.json", "/api/v1/auth/jwks/", "/health/live/"]
+    assert _estados_por_http_directo(internas) == dict.fromkeys(internas, 200)
+
+
+def test_lo_demas_por_http_sigue_redirigiendose():
+    """Solo esas rutas: el resto de la API (y el resto del AS) por HTTP directo, a HTTPS."""
+    otras = ["/api/oauth/authorize/", "/api/oauth/revoke_token/", "/api/v1/auth/login/"]
+    assert _estados_por_http_directo(otras) == dict.fromkeys(otras, 301)
```

Lo que sí va a producción: el AS sabe emitir *tokens* de servicio, el cliente `gastos-backend` existe y Django sabe pedirlos. `OAUTH_TOKEN_URL_INTERNA` dice dónde, por la red interna; la URL de estadísticas se queda sin poner, con un comentario que lo explica:

```diff
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
index 174e09c..8113942 100644
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -17,6 +17,9 @@ DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.tudominio.com
 WS_URL=wss://api.gastos.tudominio.com/ws/notificaciones/
 # Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
 OAUTH_ISSUER=https://gastos.tudominio.com/api/oauth
+# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio). La sección de
+# estadísticas del informe (INFORMES_ESTADISTICAS_URL) se queda apagada aquí hasta el 120: sin TLS, el token viajaría en claro
+OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
 WS_ORIGENES=https://gastos.tudominio.com
 
 # Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
```

```diff
diff --git a/infra/entornos/staging.env b/infra/entornos/staging.env
index 208602c..e51b87d 100644
--- a/infra/entornos/staging.env
+++ b/infra/entornos/staging.env
@@ -17,6 +17,9 @@ DJANGO_CSRF_TRUSTED_ORIGINS=https://staging.gastos.tudominio.com
 WS_URL=wss://api.staging.gastos.tudominio.com/ws/notificaciones/
 # Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
 OAUTH_ISSUER=https://staging.gastos.tudominio.com/api/oauth
+# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio). La sección de
+# estadísticas del informe (INFORMES_ESTADISTICAS_URL) se queda apagada aquí hasta el 120: sin TLS, el token viajaría en claro
+OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
 WS_ORIGENES=https://staging.gastos.tudominio.com
 
 # Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
```

La clave de `gastos-backend`, un secreto más en la plantilla de SOPS del 86 (de ahí, a SSM):

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -17,6 +17,10 @@ JWT_PRIVATE_KEY=
 OIDC_RSA_PRIVATE_KEY=
 # Solo mientras se rota la clave de los ID tokens (runbook): las que se publican en el JWKS sin firmar, por comas
 OIDC_RSA_PRIVATE_KEYS_INACTIVE=
+# Módulo 119: la clave privada de gastos-backend, el cliente con el que Django llama a los otros servicios
+# (private_key_jwt). Una línea: uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json
+# (la pública se registra con crear_cliente_oauth --jwks; rotarla sin cortes: ejercicio 2)
+GASTOS_BACKEND_CLAVE_OAUTH=
 
 # Módulo 92: la clave que cifra los secretos TOTP. uv run python manage.py generar_clave_mfa (rotarla: runbook)
 MFA_CLAVES=
```

> ⚠️ **Dos pasos que no hace ningún despliegue**, una vez por entorno (como el registro de los clientes en el 90):
>
> 1. **La clave de `gastos-backend`**, en tu máquina, en `backend/`: `uv run python manage.py generar_clave_de_servicio --jwks gastos-backend-staging.jwks.json` (con el nombre de cada entorno). La línea `GASTOS_BACKEND_CLAVE_OAUTH="…"` que escribe va a `infra/secretos/staging.env` con `sops edit`, y de ahí a SSM con `infra/aws/subir-secretos.sh staging` (86); el siguiente despliegue la lleva al servidor.
> 2. **El registro del cliente**, en el servidor. El contenedor `web` no tiene tu archivo de claves, así que el JWKS va por la entrada estándar (`--jwks -`). Es la clave pública, no un secreto: pega el contenido de `gastos-backend-staging.jwks.json` entre las dos líneas `JWKS`:
>
>    ```bash
>    docker compose exec -T web python manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio \
>      --client-id gastos-backend --scopes "maquetador:maquetar estadisticas:informes" \
>      --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
>      --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks - <<'JWKS'
>    {"keys": [ … ]}
>    JWKS
>    ```

### 11.2 Caddy: `/interno/` no existe desde fuera

Los *endpoints* internos de estadísticas son para otros servicios, por la red interna (Django llama a `estadisticas-api:8000`). Desde internet, Caddy responde 404 antes de llegar al `reverse_proxy`:

```diff
diff --git a/infra/Caddyfile b/infra/Caddyfile
index af9b865..3dda07a 100644
--- a/infra/Caddyfile
+++ b/infra/Caddyfile
@@ -47,6 +47,11 @@
 	handle @vercel {
 		# Para Django, UNA sola IP: la del navegador (NUM_PROXIES = 1). Sin esto, Caddy pondría la de quien le
 		# conecta (Vercel) y el throttling contaría a todos los usuarios como uno.
+		# Módulo 119: los endpoints internos de estadísticas son para otros servicios, por la red interna (Django
+		# llama a estadisticas-api:8000). Desde fuera ni existen, además de pedir un JWT de servicio
+		handle /estadisticas/v1/interno/* {
+			respond 404
+		}
 		handle /estadisticas/* {
 			reverse_proxy {args[1]} {
 				header_up X-Forwarded-For {http.request.header.X-Real-IP}
```

Comprobado con `caddy:2.10-alpine` (`caddy validate` y dos peticiones):

```text
/estadisticas/v1/interno/hogares/1/resumen-informe -> 404 (sin el secreto de Vercel: 403)
/estadisticas/v1/hogares/1/tendencia -> 502 (sin el secreto de Vercel: 403)
```

(El 502 de la segunda ruta es porque en la prueba no había estadísticas detrás: Caddy sí la deja pasar.)

Y estadísticas, en producción, recibe el emisor y el JWKS del AS:

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
index f4c46d8..2e2699b 100644
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -37,6 +37,10 @@ x-estadisticas: &estadisticas
     AWS_REGION: ${AWS_REGION}
     KAFKA_BOOTSTRAP_SERVERS: kafka:9092
     JWT_JWKS_URL: http://web:8000/api/v1/auth/jwks/ # las públicas de Django, por la red interna
+    # Módulo 119: los endpoints internos (/v1/interno/), con el JWT de servicio de gastos-backend: el emisor exacto
+    # (el público) y las claves del authorization server, por la red interna
+    OAUTH_EMISOR: ${OAUTH_ISSUER:?Falta OAUTH_ISSUER en .env}
+    OAUTH_JWKS_URL: http://web:8000/api/oauth/.well-known/jwks.json
     PUBLICAR_DOCS: "false" # sin /estadisticas/docs ni openapi.json en producción (Django tampoco publica el suyo)
     OTEL_ENABLED: ${OTEL_ENABLED:-false}
     OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
```

### 11.3 El maquetador como contenedor, en desarrollo

Fuera el secreto; el maquetador pide el JWKS a `dev:8000` por la misma red interna del 118 (por eso `dev.py` admite el *host* `dev`):

```diff
diff --git a/compose.servicios.yaml b/compose.servicios.yaml
--- a/compose.servicios.yaml
+++ b/compose.servicios.yaml
@@ -9,19 +9,21 @@
 # en maquetador:50051 (INFORMES_MAQUETADOR=grpc MAQUETADOR_GRPC_DESTINO=maquetador:50051), y el resto de contenedores
 # (db, redis…) ni lo ven. SIN `ports`: el 50051 no se publica en tu Mac.
 #
-# Y además, quién llama: cada llamada lleva `authorization: Bearer <MAQUETADOR_SECRETO>` (el de desarrollo, el mismo que
-# backend/.env.example). Es un secreto compartido y, sin TLS, va en claro por la red interna: el JWT de servicio llega
-# en el 119 y mTLS en el 120. Hasta entonces el maquetador no está en compose.prod.yaml, y prod.py no deja usarlo.
-# grpcurl, desde otro contenedor de la misma red (reflection, solo aquí, y también pide el secreto):
+# Y además, quién llama (módulo 119): cada llamada lleva un JWT de servicio de gastos-backend (`aud` el del maquetador,
+# scope maquetador:maquetar), y el maquetador lo comprueba con el JWKS del authorization server de Django, que pide a
+# `dev` por esta misma red (uvicorn en 0.0.0.0:8000; dev.py admite el host `dev`). Sin TLS, el token va en claro por la
+# red interna hasta el mTLS del 120: hasta entonces el maquetador no está en compose.prod.yaml, y prod.py no deja usarlo.
+# grpcurl, desde otro contenedor de la misma red (reflection, solo aquí, y también pide un token):
+#   TOKEN=$(cd backend && uv run python manage.py token_de_servicio https://maquetador.gastos.internal maquetador:maquetar)
 #   docker run --rm --network gastos-dev_servicios fullstorydev/grpcurl -plaintext \
-#     -H 'authorization: Bearer desarrollo-no-es-un-secreto' maquetador:50051 list
+#     -H "authorization: Bearer $TOKEN" maquetador:50051 list
 services:
   maquetador:
     build: ./maquetador
     image: gastos-maquetador:dev
     environment:
-      MAQUETADOR_ENTORNO: desarrollo # con otro valor, el secreto de desarrollo no arranca
-      MAQUETADOR_SECRETO: desarrollo-no-es-un-secreto
+      MAQUETADOR_EMISOR: http://localhost:8000/api/oauth # el `iss` exacto: el OAUTH_ISSUER de Django en desarrollo
+      MAQUETADOR_JWKS_URL: http://dev:8000/api/oauth/.well-known/jwks.json # sus claves, por la red interna
       MAQUETADOR_REFLECTION: "true" # solo en desarrollo: enseña el contrato
     networks: [servicios] # solo la interna: ni internet ni los demás contenedores
     expose: ["50051"] # documenta el puerto; no lo publica
```

**uvicorn con `--host 0.0.0.0`** en `dev`: con `127.0.0.1`, el contenedor del maquetador no llegaría al JWKS.

## 12. El CI

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -77,6 +77,15 @@ jobs:
       - name: Tests
         run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85
 
+      - name: Contrato de Pact con estadísticas al día (módulo 119; lo escribe el test del consumidor)
+        run: git diff --exit-code -- ../contratos/pacts
+
+      - name: El contrato, como artefacto (lo verifica el job de estadísticas, y se puede descargar)
+        uses: actions/upload-artifact@v6
+        with:
+          name: pacts
+          path: contratos/pacts/
+
       - name: Esquema OpenAPI sin avisos y sin cambios sin commitear
         run: |
           uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
@@ -179,7 +188,7 @@ jobs:
             sleep 2
           done
           exit 1
-      - name: Tests de infraestructura (también los de Kafka)
+      - name: Tests de infraestructura (también los de Kafka y, módulo 119, la verificación del contrato de Pact)
         run: uv run pytest tests/infrastructure
 
   maquetador: # módulo 118: el servicio de PDF por gRPC (sin base de datos ni broker: los tests arrancan su servidor)
```

- **El contrato de Pact al día**: el *job* del *backend* ejecuta todos sus tests (también el del consumidor, que reescribe el archivo) y después `git diff --exit-code` sobre `contratos/pacts`. Si alguien cambia lo que Django pide sin subir el contrato, rojo.
- **Como artefacto**, para descargarlo o para que lo use otro *job*.
- **El *job* de estadísticas** ya ejecutaba `tests/infrastructure` (con su PostgreSQL); la verificación del proveedor está ahí, contra el contrato del repositorio.
- **`buf breaking`** (118) comprueba los campos 4 y 5 sin cambiar nada.

## 13. Arrancarlo todo

### 13.1 El AS y `gastos-backend`, una vez

En `dev`, en `backend/`:

```bash
uv run python manage.py migrate
uv run python manage.py generar_clave_oidc >> .env                       # si no la tienes (módulo 90)
uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json >> .env
uv run python manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio --client-id gastos-backend \
  --scopes "maquetador:maquetar estadisticas:informes" \
  --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
  --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks gastos-backend.jwks.json
uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000   # el AS (y Django)
```

`generar_clave_de_servicio` y `crear_cliente_oauth` se ejecutan **una vez**. Si repites el primero, añade otra `GASTOS_BACKEND_CLAVE_OAUTH` al `.env` (y gana la última) y reescribe el JWKS, pero el segundo falla porque el cliente ya existe: Django firmará con una clave que el AS no tiene, y todo será `invalid_client` (en el *log* del servidor, `clave no registrada`). Para empezar de cero: borra del `.env` las líneas `GASTOS_BACKEND_CLAVE_OAUTH` que sobran (deja la última, la del JWKS nuevo), borra el cliente y vuelve a registrarlo con el comando de arriba:

```bash
uv run python manage.py shell -c "from oauth2_provider.models import get_application_model as A; A().objects.filter(client_id='gastos-backend').delete()"
```

En otra terminal, un *token* para el maquetador, como lo pide Django:

```text
$ TOKEN=$(uv run python manage.py token_de_servicio https://maquetador.gastos.internal maquetador:maquetar)
{
  "cabecera": {"alg": "RS256", "kid": "nW7SSMhdED9LNaFCpiWH18yqIV55XKZFs44zn9OIREM", "typ": "at+jwt"},
  "claims": {"iss": "http://localhost:8000/api/oauth", "sub": "gastos-backend", "client_id": "gastos-backend",
             "aud": "https://maquetador.gastos.internal", "scope": "maquetador:maquetar", "iat": 1795645830, "exp": 1795646130, "jti": "8fec…"}
}
```

`typ: at+jwt`, el `kid` de la clave de OIDC, `aud` el maquetador, `exp − iat` = 300.

### 13.2 El *token endpoint*, con aserciones buenas y malas

Un *script* de laboratorio (no es del repositorio) que manda al *token endpoint* de verdad una aserción buena, la misma otra vez y varias que no valen:

> 📁 **Dónde:** `~/cursos/labs/119-jwt/aserciones.py`. Se ejecuta desde `backend/` con la clave de `gastos-backend` en el entorno (`set -a; . ./.env; set +a`) y uvicorn en marcha.

```python
# Lab del 119: el token endpoint de verdad (uvicorn) con aserciones buenas y malas (private_key_jwt).
# Desde backend/, con uvicorn en marcha: set -a; . ./.env; set +a; uv run python ~/cursos/labs/119-jwt/aserciones.py
import os
import time
import uuid

import httpx
import jwt
from jwcrypto import jwk

CLAVE = os.environ["GASTOS_BACKEND_CLAVE_OAUTH"].replace("\\n", "\n")
EMISOR = "http://localhost:8000/api/oauth"
KID = jwk.JWK.from_pem(CLAVE.encode()).thumbprint()


def asercion(**cambios):
    ahora = int(time.time())
    claims = {"iss": "gastos-backend", "sub": "gastos-backend", "aud": EMISOR, "iat": ahora, "exp": ahora + 60}
    claims |= {"jti": uuid.uuid4().hex} | cambios
    return jwt.encode(claims, CLAVE, algorithm="RS256", headers={"typ": "client-authentication+jwt", "kid": KID})


def pedir(a, resource="https://maquetador.gastos.internal", scope="maquetador:maquetar"):
    datos = {"grant_type": "client_credentials", "scope": scope, "resource": resource,
             "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer", "client_assertion": a}
    r = httpx.post(f"{EMISOR}/token/", data=datos)
    cuerpo = r.json()
    return r.status_code, {k: (v[:20] + "…" if k == "access_token" else v) for k, v in cuerpo.items()}


una = asercion()
print("buena                ", *pedir(una))
print("la misma otra vez    ", *pedir(una))
print("aud = token endpoint ", *pedir(asercion(aud=f"{EMISOR}/token/")))
print("caducada             ", *pedir(asercion(iat=int(time.time()) - 120, exp=int(time.time()) - 60)))
print("de una hora          ", *pedir(asercion(exp=int(time.time()) + 3600)))
print("resource urn:        ", *pedir(asercion(), resource="urn:gastos:maquetador"))
print("scope de otro aud    ", *pedir(asercion(), scope="estadisticas:informes"))
print("dos resource         ", *pedir(asercion(), resource=["https://maquetador.gastos.internal", "https://estadisticas.gastos.internal"]))
```

```text
buena                 200 {'access_token': 'eyJhbGciOiJSUzI1NiIs…', 'expires_in': 300, 'token_type': 'Bearer', 'scope': 'maquetador:maquetar'}
la misma otra vez     401 {'error': 'invalid_client'}
aud = token endpoint  401 {'error': 'invalid_client'}
caducada              401 {'error': 'invalid_client'}
de una hora           401 {'error': 'invalid_client'}
resource urn:         400 {'error': 'invalid_target', 'error_description': "The resource 'urn:gastos:maquetador' is not a valid resource indicator: it must be an absolute URI with a scheme and host."}
scope de otro aud     400 {'error': 'invalid_scope'}
dos resource          400 {'error': 'invalid_target', 'error_description': 'Un token por audiencia: pide un solo resource.'}
oauth.infrastructure.server.validador_gastos [36298aea7d6943b8918bc7c23b543d82] [-] Aserción de cliente rechazada (sin client_id): jti repetido
oauth.infrastructure.server.validador_gastos [b9f70b0f06454ce8884f3ea547d3eb5e] [-] Aserción de cliente rechazada (sin client_id): aud es el token endpoint, no el issuer
oauth.infrastructure.server.validador_gastos [6d94f57b198444f5b874fec2fccd58f2] [-] Aserción de cliente rechazada (sin client_id): caducada
oauth.infrastructure.server.validador_gastos [72d23e983e3e431dba8df15bee82915e] [-] Aserción de cliente rechazada (sin client_id): vive más de 60 s
```

- **La misma aserción otra vez: 401**. El `jti` ya está gastado.
- **Al cliente, solo `invalid_client`**; el motivo, en el *log* del servidor.
- **`urn:` es `invalid_target`** con el motivo de DOT; **dos `resource`**, el de Gastos ("un *token* por audiencia"); **un *scope* de otra audiencia**, `invalid_scope`.

### 13.3 El maquetador

En `maquetador/` (`cp .env.example .env`: emisor y JWKS de `localhost:8000`):

```bash
uv run python -m maquetador.grpc
```

Y Django contra él: `INFORMES_MAQUETADOR=grpc uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000`. La vista previa funciona como en el 118, ahora con un JWT en cada llamada.

Para `grpcurl` (y para `curl` en §13.4), dos *tokens* de `gastos-backend`, uno por audiencia, pedidos como los pide Django. Desde `maquetador/`, con uvicorn en marcha:

```bash
TOKEN_DEL_MAQUETADOR=$(cd ../backend && uv run python manage.py token_de_servicio https://maquetador.gastos.internal maquetador:maquetar 2>/dev/null)
TOKEN_DE_ESTADISTICAS=$(cd ../backend && uv run python manage.py token_de_servicio https://estadisticas.gastos.internal estadisticas:informes 2>/dev/null)
```

**Caducan a los 5 minutos.** Si un *token* bueno deja de valer a mitad de la sesión, vuelve a pedirlo: la respuesta es la misma que la de un *token* de otra audiencia ("El token de servicio no vale"), pero en el *log* del maquetador verás `ExpiredSignatureError`, no `InvalidAudienceError`.

La petición es un `MaquetarInformeRequest` en JSON: la `peticion.json` de los `grpcurl` del 118 (§14.3), en la raíz del repositorio (de ahí el `../`, porque estás en `maquetador/`). Si no la guardaste, es esta (un informe de octubre con un movimiento):

<details>
<summary><code>peticion.json</code></summary>

```json
{"idioma": "es", "datos": {"hogar": "Casa", "resumen": {"mes": {"anio": 2026, "mes": 10, "dia": 1}, "gastos": {"valor": "20.00"}, "ingresos": {"valor": "0"}, "balance": {"valor": "-20.00"}, "porCategoria": [{"nombre": "Ocio", "color": "#1e88e5", "total": {"valor": "20.00"}, "porcentaje": {"valor": "100"}}]}, "movimientos": [{"fecha": {"anio": 2026, "mes": 10, "dia": 5}, "concepto": "Cine", "cuenta": "Común", "importe": {"valor": "-20.00"}, "categoria": "Ocio"}]}}
```

</details>

Con un *token* del maquetador, uno de estadísticas y ninguno:

```text
$ grpcurl -plaintext localhost:50051 list
Failed to list services: rpc error: code = Unauthenticated desc = Falta el token de servicio
$ grpcurl -plaintext -H "authorization: Bearer $TOKEN_DEL_MAQUETADOR" localhost:50051 list
gastos.maquetador.v1.MaquetadorService
grpc.health.v1.Health
grpc.reflection.v1alpha.ServerReflection
$ grpcurl -plaintext -H "authorization: Bearer $TOKEN_DE_ESTADISTICAS" localhost:50051 list
Failed to list services: rpc error: code = Unauthenticated desc = El token de servicio no vale
$ grpcurl … -H "authorization: Bearer $TOKEN_DEL_MAQUETADOR" -d @ localhost:50051 gastos.maquetador.v1.MaquetadorService/MaquetarInforme < ../peticion.json
{
  "trozo": "JVBERi0xLjcKJfCflqQKNSAwIG9iago8PC9GaWx0ZXIgL0Zs
}
$ (lo mismo con $TOKEN_DE_ESTADISTICAS)
Error invoking method "gastos.maquetador.v1.MaquetadorService/MaquetarInforme": rpc error: code = Unauthenticated desc = failed to query for service descriptor "gastos.maquetador.v1.MaquetadorService": El token de servicio no vale
$ MAQUETADOR_EMISOR=… MAQUETADOR_JWKS_URL=… uv run python -m maquetador.salud   # la salud, sin token
maquetador: SERVING
--- log del maquetador (el motivo, solo en el log):
maquetador.infrastructure.security.token_de_servicio Token rechazado en /grpc.reflection.v1.ServerReflection/ServerReflectionInfo: InvalidAudienceError
maquetador.infrastructure.security.token_de_servicio Token rechazado en /grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo: InvalidAudienceError
```

- **Sin *token*, ni siquiera se listan los servicios**: la *reflection* también lo pide.
- **Con el de estadísticas, "no vale"**: está bien firmado y es de `gastos-backend`, pero su `aud` es otro. El motivo (`InvalidAudienceError`) solo en el *log*.
- **La salud, sin *token***.

Como contenedor, en la red interna, igual que en el 118 (`docker compose -f compose.yaml -f compose.servicios.yaml up -d --build maquetador`) y con `MAQUETADOR_GRPC_DESTINO=maquetador:50051` en Django; `grpcurl`, desde otro contenedor de esa red con `-H "authorization: Bearer $TOKEN"` (lo dice la cabecera de `compose.servicios.yaml`).

### 13.4 Estadísticas y su *endpoint* interno

En `estadisticas/` (el emisor y el JWKS por defecto son los de `localhost:8000`):

```bash
uv run uvicorn estadisticas.api:app --host 0.0.0.0 --port 8100
URL="http://localhost:8100/estadisticas/v1/interno/hogares/1/resumen-informe?mes=2026-10"
```

```text
$ curl -i "$URL"   # sin token
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Falta el token de servicio"}

$ curl -i -H "Authorization: Bearer $TOKEN_DEL_MAQUETADOR" "$URL"
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer error="invalid_token"
{"detail":"El token de servicio no vale"}

$ curl -H "Authorization: Bearer $TOKEN_DE_ESTADISTICAS" "$URL"
{
    "hogar_id": 1,
    "mes": "2026-10",
    "ultimo_evento": null,
    "tendencia": [
        {
            "mes": "2026-05",
            "gastos": "0",
            "ingresos": "0",
            "ahorro": "0"
        },
        {
            "mes": "2026-06",
            "gastos": "0",
            …
# en el log de estadísticas:
2026-11-25 23:32:43,097 INFO estadisticas.auditoria resumen-informe hogar=1 mes=2026-10 por gastos-backend (jti 5b1f8a57708d4871b5eacfb5b679c56f)
```

El *token* del maquetador no vale aquí (401 `invalid_token`), el de estadísticas sí, y la llamada queda en la auditoría con su `jti`. (Son los dos *tokens* del §13.3: si han pasado más de cinco minutos, pídelos otra vez.)

### 13.5 El informe con la sección, y sin ella

Con `INFORMES_ESTADISTICAS_URL=http://localhost:8100` en Django, el informe del día 1 (o el bajo demanda) lleva la sección. Para verla sin esperar al día 1, un *script* de laboratorio (no es del repositorio) pide la sección con el *adapter* de verdad (`container.estadisticas()`, que pide su *token* al AS, servido por uvicorn), la pinta con el *adapter* local del PDF e imprime el texto de la sección:

> 📁 **Dónde:** `~/cursos/labs/119-jwt/informe_con_estadisticas.py`, ejecutado desde `backend/` con `INFORMES_ESTADISTICAS_URL=http://localhost:8100 uv run python manage.py shell < ~/cursos/labs/119-jwt/informe_con_estadisticas.py`.

```python
# Lab del 119: la sección de estadísticas del informe, contra estadísticas y el authorization server de verdad.
# Desde backend/ (uvicorn en el 8000, estadísticas en el 8100):
#   INFORMES_ESTADISTICAS_URL=http://localhost:8100 uv run python manage.py shell < ~/cursos/labs/119-jwt/informe_con_estadisticas.py
from dataclasses import replace
from decimal import Decimal

import pypdfium2 as pdfium

from core.domain.vo.mes import Mes
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.domain.read_models.datos_del_informe import DatosDelInforme, ResumenDelInforme
from informes.infrastructure import container
from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint


def texto(pdf):
    d = pdfium.PdfDocument(pdf)
    return "\n".join(p.get_textpage().get_text_range() for p in d)


OCT = Mes(2026, 10)
cero = Decimal("0")
datos = DatosDelInforme("Casa", ResumenDelInforme(OCT.inicio, cero, cero, cero, None, (), ()), ())
estadisticas = container.estadisticas()
try:
    datos = replace(datos, estadisticas=estadisticas.del_mes(1, OCT))
except EstadisticasNoDisponiblesException as e:
    print("sin estadísticas:", e.motivo)
    datos = replace(datos, estadisticas_no_disponibles=True)
t = texto(MaquetadorWeasyPrint().pdf(datos, "es"))
print(t[t.find("Los últimos") if "Los últimos" in t else t.find("Las estadísticas") :].split("Movimientos")[0].strip())
```

Las cifras serán las de tu *projection*. Las de aquí son de dos gastos de octubre y un ingreso de septiembre apuntados en el hogar 1 con el consumidor del 85 en marcha; primero con estadísticas arrancado y después con estadísticas parado:

```text
# con estadísticas arrancado

Los últimos seis meses
Mes Gastos Ingresos Ahorro
Mayo 2026 0,00 € 0,00 € 0,00 €
Junio 2026 0,00 € 0,00 € 0,00 €
Julio 2026 0,00 € 0,00 € 0,00 €
Agosto 2026 0,00 € 0,00 € 0,00 €
Septiembre 2026 0,00 € 2 000,00 € 2 000,00 €
Octubre 2026 110,00 € 0,00 € -110,00 €
El día de la semana con más gasto: viernes, 18,00 € de media.

# con estadísticas parado

2026-11-25 23:33:45,080 WARNING informes.infrastructure.estadisticas.estadisticas_por_http [-] [-] Estadísticas http://localhost:8100: ConnectError tras 3 intentos
sin estadísticas: http://localhost:8100: ConnectError
Las estadísticas no estaban disponibles al generar este informe.
```

Con estadísticas parado, tres intentos, un WARNING y **el PDF sale igual**, con la nota.

## 14. Lo que se comprobó

| Suite | En el *commit* `119` | En `119 ejercicios` |
|---|---|---|
| Backend (`pytest`, PostgreSQL 16, aunque el curso usa el 17, y Redis) | **2312 passed**, 4 skipped | 2325 passed, 4 skipped |
| Backend `lint-imports` / `ruff` / `makemigrations --check` / `spectacular --validate` | 30 contratos, limpio, sin cambios, sin avisos | igual |
| Maquetador `pytest` / `lint-imports` | **78 passed** / 5 contratos | 78 |
| Estadísticas `pytest` / `lint-imports` | **125 passed**, 9 skipped (Kafka) / 4 contratos | 131 passed, 9 skipped |
| `buf lint`, `format` y `breaking` contra el 118 | exit 0 | exit 0 |
| Pact: consumidor + `git diff contratos/pacts` / proveedor | 1 passed, sin diferencias / 2 interacciones OK | igual |

Los 4 *skipped* del *backend* son los de siempre (*cassettes* y Kafka).

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **DOT 3.4.1 rechaza un `resource` sin *host*** (`urn:gastos:maquetador` → `invalid_target`, "*it must be an absolute URI with a scheme and host*"). Por eso las audiencias son URLs, y un test lo fija.
- **oauthlib llama al generador del *token* antes de que DOT normalice `resource`**. Por eso la audiencia se decide en `validate_scopes`; el test espía el generador y ve ya la forma canónica.
- **DOT se queda con el último valor de cada parámetro repetido** (salvo `resource`). Por eso el *token endpoint* rechaza los repetidos.
- **La introspección de DOT deja preguntar a cualquier cliente confidencial autenticado**. Por eso el ejercicio 1 la limita.
- **Congelar la hora del proceso del maquetador** (time-machine) en el test de paridad haría que un *token* emitido "ahora" fuera del futuro (`ImmatureSignatureError` → `UNAUTHENTICATED`). La hora del pie se fija con el *port* `IReloj`: la misma lección que el *deadline* del 118.
- **Con `SECURE_SSL_REDIRECT`, una petición por HTTP a `web:8000` recibe un 301** (no pasa por Caddy, así que no trae `X-Forwarded-Proto`): el *token endpoint* y el JWKS del AS darían `301 https://web:8000/…` a los servicios. Por eso están en `SECURE_REDIRECT_EXEMPT`, y el test pasa cada ruta por el `SecurityMiddleware` (200 las internas, 301 el resto).
- **pact-python 4.2**: con el *mock server* servido, un `Pact` no admite más interacciones; y el *verifier* compara el *host* de la URL con el suyo.

**Sin comprobar aquí**: el maquetador **como contenedor** pidiendo el JWKS a `dev:8000` (la imagen no se reconstruyó; sí el maquetador como proceso contra uvicorn), una traza de punta a punta en un *collector*, y el CI en GitHub (se ejecutaron sus pasos a mano: suites, `git diff` del contrato y del código generado, buf).

## 15. Qué cambiaría en una empresa

- **El canal, cifrado y con identidad** (120), y entonces las dos llamadas en producción.
- **Un AS gestionado o dedicado** (Keycloak, Auth0, Okta, Entra ID, Cognito) en vez del de la propia API, con `private_key_jwt` y JWT por audiencia de serie. Gastos lo construye para entender cada pieza.
- **La identidad de la plataforma en vez de una clave en SSM**: en Kubernetes, un *token* de la *service account* del *pod* intercambiado por uno del AS (*workload identity federation*); en AWS, el rol de la tarea. El servicio no guarda ninguna clave.
- **Pact Broker** con `can-i-deploy` en cada despliegue, y los contratos de **todos** los consumidores de estadísticas (no solo Django).
- **Una *service mesh*** que ponga *retries*, *timeouts* y *circuit breakers* por configuración, sin código en cada cliente (con cuidado: los reintentos de la *mesh* y los del código se multiplican).
- **Los *logs* de auditoría en un almacén aparte** (inmutable, con retención), no mezclados con los de la aplicación.

---

## ✅ Resultado del módulo

Cada llamada entre servicios de Gastos dice **quién llama**. El *authorization server* del 90 registra clientes de servicio con **sus audiencias** (una URL por servicio, con sus *scopes*) y **sus claves públicas**, y emite a `gastos-backend`, por ***client credentials***, un **JWT de *access token*** (RFC 9068: `typ: at+jwt`, un `aud` por `resource`, `scope`, 300 s, `jti`), firmado con la clave de OIDC y publicado en su JWKS; el `resource` se valida y normaliza antes de generar el *token*. Django se autentica con **`private_key_jwt`** (aserción de 60 s, `aud` = *issuer*, `jti` de un solo uso, algoritmos de una lista blanca): el AS no guarda ningún secreto suyo, y los parámetros repetidos se rechazan. En Django, `ITokenDeServicio` guarda los *tokens* por proceso y los renueva al 80 % con *jitter* y *single flight*, sigue con el vigente si el AS no contesta, y `AuthDeServicio` repite un 401 `invalid_token` una sola vez. El maquetador y estadísticas **validan en local** con el JWKS (caché, recarga por `kid` limitada, *stale-if-error*): `typ`, `alg`, firma, `iss`, `aud`, `exp` y `scope`, con 401/`UNAUTHENTICATED`, 403/`PERMISSION_DENIED` y 503/`UNAVAILABLE` bien separados. El JWT sustituye al secreto compartido del 118. El informe del día 1 pide a estadísticas, por **REST síncrono** y como *trusted subsystem* auditado, la tendencia de seis meses y el día de más gasto, con *timeout*, reintentos solo de lo transitorio con *full jitter*, *circuit breaker* por destino y **degradación** (el PDF sale con una nota si no llegan); la sección viaja al maquetador en los campos 4 y 5 del contrato (`buf breaking` en verde) y los dos maquetadores la pintan igual. **Pact** fija el contrato REST desde el consumidor, Caddy no publica `/interno/` y producción sigue sin las dos llamadas hasta que el 120 cifre el canal. **2312 tests** del *backend*, **78** del maquetador y **122** de estadísticas en verde.

## ❌ Errores típicos

- **Validar un JWT sin comprobar `typ`**: un ID token firmado con la misma clave pasa por un *access token* (el Pruébalo).
- **`jwt.decode(token, clave)` sin `algorithms=[…]`**, o con el `alg` de la cabecera: `alg=none`, o HS256 con la clave pública como secreto.
- **Un *token* con varias audiencias "para no pedir dos"**: el servicio que lo recibe puede usarlo contra los demás.
- **Aceptar cualquier `aud` que "contenga" el tuyo**, o no comprobarlo: el *token* de otro servicio vale en el tuyo.
- **JWT de servicio de una hora** "para no renovar tanto": en local no se puede revocar; un *token* robado vale una hora.
- **Pedir un *token* por llamada**: el AS se convierte en el servicio más cargado y en un punto único de fallo.
- **Renovar justo al caducar**, o todos los procesos a la vez: *tokens* que caducan por el camino, o una ráfaga en el AS tras cada despliegue. Al 80 %, con *jitter*.
- **Guardar los *tokens* en Redis "para compartirlos"**: un secreto más en un sitio compartido, para ahorrar una petición cada cuatro minutos.
- **Reintentar un 401 en bucle**, o reintentar un 403: con otro *token* del mismo cliente, el *scope* es el mismo. Un 401 `invalid_token`, una vez.
- **Responder 401 cuando no se puede descargar el JWKS**: el cliente pedirá otro *token*, inútilmente. Es un 503.
- **Poner en la aserción el `aud` del *token endpoint*** (lo que permitía el RFC 7523): el RFC 10070 lo prohíbe por la *audience injection* y exige el *issuer*, y el AS de Gastos lo rechaza.
- **No guardar los `jti` de las aserciones**, o guardarlos con un `get` seguido de un `set`: dos peticiones a la vez con la misma aserción entran las dos. `cache.add`, atómico.
- **Leer `request.resource` dentro del generador del *token*** en DOT: todavía es el texto crudo del cuerpo.
- **Fiarse de que un parámetro llega una vez**: DOT se queda con el último sin avisar.
- **Decirle al cliente por qué se rechazó su aserción o su *token***: se le dan pistas a quien prueba. Al *log*.
- **Reintentar un 4xx o un 500**, o reintentar sin *jitter*: lo primero da lo mismo; lo segundo concentra los reintentos de todos en el mismo instante.
- **Contar para el *circuit breaker* un 403 o una respuesta fuera de contrato**: un error de uno deja sin sección a todos.
- **Que una sección secundaria tumbe el informe**: sin degradación, el PDF del mes no sale porque estadísticas no está.
- **Un contrato de Pact con los valores exactos** en vez de *matchers*: cualquier dato distinto en el proveedor pone el contrato en rojo sin que nada se haya roto.
- **Pedir en el contrato de Pact campos que el consumidor no usa**: se pierde lo que lo hace útil (el proveedor puede cambiar lo que nadie lee).
- **Publicar los *endpoints* internos por el *gateway* "porque piden un JWT"**: cada capa cuenta (*defense in depth*).
- **Creer que el JWT protege el canal**: sin TLS, viaja en claro. Por eso producción espera al 120.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada cosa que se pregunta de un sistema de identidad entre servicios en cuanto funciona: **¿y si necesito revocar al momento?**, **¿cómo cambio una clave sin cortar nada?** y **¿qué gano frente a lo que ya tenía?**

1. **Introspección para una operación de alto riesgo.** Añade a estadísticas `DELETE /estadisticas/v1/interno/hogares/{id}/proyeccion` (borra todo lo de un hogar: irreversible y con datos personales), con el *scope* `estadisticas:purgar`. Además de comprobar el JWT en local, pregunta al AS si el *token* sigue vivo (RFC 7662): un *token* revocado hace un minuto vale en local, pero aquí debe dar 401; si el AS no contesta, 503 y no se borra nada (*fail closed*). En el AS, publica el *endpoint* de introspección de DOT, pero solo para los clientes con el *scope* `introspection` (RFC 7662 §4), y anúncialo en el *discovery*. ¿Por qué no se hace esto en todos los *endpoints*? ¿Qué depende del AS que antes no dependía?
2. **Rotar la clave de `gastos-backend` sin cortes.** Escribe `manage.py claves_de_cliente <client_id> [--anadir ARCHIVO] [--retirar KID]` (con su *use case*) y comprueba con un test, usando el cliente de verdad (`TokensDeServicioOAuth`) en cada paso, que se puede pasar de una clave a otra sin un solo `invalid_client`. Ni se puede retirar la última clave ni añadir un `kid` que ya está. Escribe los pasos en `docs/runbook.md`. ¿Por qué con un secreto compartido no se puede hacer así? ¿Qué pasa con los *tokens* ya emitidos?
3. **La Lambda del 86b con *client credentials*.** Hoy la Lambda de los tickets firma sus peticiones con HMAC. Haz que, con `TICKETS_LAMBDA_AUTENTICACION=oauth`, se identifique como el cliente `tickets-lambda` (con `private_key_jwt`) y llame con un *token* de la API de Django (opaco, sin audiencia) con el *scope* `tickets:leer`; las vistas de la API aceptan la firma **o** el *token*. Escribe un test que enseñe **qué protege cada uno**: ¿qué pasa si alguien cambia el cuerpo de una petición por el camino?

<details>
<summary>Solución</summary>

### 1. Introspección para una operación de alto riesgo

**En el AS.** El *scope* `introspection`, y los dos de los otros ejercicios (los *scopes* del ejercicio 3 aparecen ya aquí, porque los tres comparten estos archivos):

```diff
diff --git a/backend/oauth/domain/enums/scope.py b/backend/oauth/domain/enums/scope.py
index f94a220..d33848c 100644
--- a/backend/oauth/domain/enums/scope.py
+++ b/backend/oauth/domain/enums/scope.py
@@ -18,3 +18,7 @@ class Scope(StrEnum):
     # Módulo 119: Django (gastos-backend) llamando a los otros servicios de Gastos. Cada uno, para UNA audiencia
     MAQUETADOR_MAQUETAR = "maquetador:maquetar"  # pedir un PDF al maquetador (gRPC)
     ESTADISTICAS_INFORMES = "estadisticas:informes"  # leer el resumen del informe de un hogar en estadísticas
+    # Ejercicios del 119
+    ESTADISTICAS_PURGAR = "estadisticas:purgar"  # 1: borrar la proyección de un hogar (alto riesgo: introspección)
+    INTROSPECTION = "introspection"  # 1: un resource server que pregunta si un token sigue vivo (RFC 7662)
+    TICKETS_LEER = "tickets:leer"  # 3: la Lambda de los tickets, con client credentials en vez de HMAC
```

```diff
diff --git a/backend/oauth/domain/services/scopes.py b/backend/oauth/domain/services/scopes.py
index 3d17fff..9c3cb8f 100644
--- a/backend/oauth/domain/services/scopes.py
+++ b/backend/oauth/domain/services/scopes.py
@@ -7,7 +7,16 @@ from oauth.domain.enums.scope import Scope
 IDENTIDAD = frozenset({Scope.OPENID, Scope.PROFILE, Scope.EMAIL})
 DE_LA_API = frozenset({Scope.GASTOS_LEER, Scope.GASTOS_ESCRIBIR})
 DEL_USUARIO = IDENTIDAD | DE_LA_API
-DE_SERVICIO = frozenset({Scope.OPERACIONES_LEER, Scope.MAQUETADOR_MAQUETAR, Scope.ESTADISTICAS_INFORMES})
+DE_SERVICIO = frozenset(
+    {
+        Scope.OPERACIONES_LEER,
+        Scope.MAQUETADOR_MAQUETAR,
+        Scope.ESTADISTICAS_INFORMES,
+        Scope.ESTADISTICAS_PURGAR,  # ejercicio 1 del 119
+        Scope.INTROSPECTION,  # ejercicio 1 del 119
+        Scope.TICKETS_LEER,  # ejercicio 3 del 119
+    }
+)
 
 # Lo máximo que cada scope permite en un hogar. Ninguno llega a ADMIN: invitar, expulsar, cambiar roles o borrar el
 # hogar no se delega a una aplicación, por muchos scopes que pida.
```

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -365,6 +365,10 @@ OAUTH2_PROVIDER = {
         # Módulo 119: Django (gastos-backend) llamando a los otros servicios de Gastos
         "maquetador:maquetar": _("Pedir el PDF de un informe al maquetador (solo servicios internos)"),
         "estadisticas:informes": _("Leer el resumen del informe de un hogar en estadísticas (solo servicios internos)"),
+        # Ejercicios del 119
+        "estadisticas:purgar": _("Borrar las estadísticas de un hogar (solo servicios internos)"),
+        "introspection": _("Preguntar si un token sigue vivo (RFC 7662; solo resource servers internos)"),
+        "tickets:leer": _("Reclamar y entregar la lectura de un ticket (solo la Lambda de los tickets)"),
     },
     "SCOPES_BACKEND_CLASS": "oauth.infrastructure.server.scopes_por_cliente.ScopesPorCliente",
     "OAUTH2_VALIDATOR_CLASS": "oauth.infrastructure.server.validador_gastos.ValidadorGastos",
@@ -536,6 +540,9 @@ TICKETS_TAMANO_MAXIMO = 10 * 1024 * 1024  # 10 MB
 TICKETS_COLA = env("TICKETS_COLA", default="celery")
 TICKETS_SQS_URL = env("TICKETS_SQS_URL", default="")
 TICKETS_LAMBDA_SECRETO = env("TICKETS_LAMBDA_SECRETO", default="")  # sin él, la API de la Lambda no deja entrar a nadie
+# Ejercicio 3 del 119: cómo se identifica la Lambda ante la API. hmac (la firma de arriba) u oauth (client credentials
+# con private_key_jwt: el cliente tickets-lambda, scope tickets:leer, con su clave en TICKETS_LAMBDA_CLAVE_OAUTH)
+TICKETS_LAMBDA_AUTENTICACION = env("TICKETS_LAMBDA_AUTENTICACION", default="hmac")
 
 # ── Asistente: el agente de IA (Parte 7) ──
 # Cualquier API compatible con Chat Completions. Por defecto, Groq (capa gratuita; la clave: console.groq.com/keys).
```

La vista: la de DOT (`IntrospectTokenView`), con un cambio en quién puede preguntar.

```python
# oauth/infrastructure/web/views/introspeccion_view.py — POST /api/oauth/introspect/ (RFC 7662), ejercicio 1 del
# módulo 119
#
# Un resource server pregunta al servidor «¿este token sigue vivo?». Para las operaciones de alto riesgo: un JWT de
# servicio se comprueba en local y no se entera de una revocación hasta que caduca (5 min); preguntando, sí.
# El de django-oauth-toolkit (IntrospectTokenView) con un cambio: deja preguntar a CUALQUIER cliente confidencial que
# se autentique (y RFC 7662 §4 pide limitar quién puede, porque la respuesta dice de quién es el token y para qué
# vale). Aquí, solo a los clientes registrados con el scope `introspection`.
from oauth2_provider.oauth2_backends import get_oauthlib_core
from oauth2_provider.views import IntrospectTokenView
from oauthlib.common import Request as OauthlibRequest

from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth as ClienteOAuthModel

SCOPE = "introspection"


class IntrospeccionView(IntrospectTokenView):
    def authenticate_client(self, request) -> bool:
        """El cliente se autentica como en el token endpoint (secreto o private_key_jwt: ValidadorGastos) y, además,
        tiene que poder preguntar. Sin eso, DOT prueba con un Bearer que tenga el scope `introspection`."""
        core = get_oauthlib_core()
        uri, metodo, cuerpo, cabeceras = core._extract_params(request)  # (DOT 3.4, fijado en pyproject.toml)
        peticion = OauthlibRequest(uri, metodo, cuerpo, cabeceras)
        if not core.server.request_validator.authenticate_client(peticion):
            return False
        scopes = ClienteOAuthModel.objects.filter(aplicacion=peticion.client).values_list("scopes", flat=True).first()
        return SCOPE in (scopes or [])
```

```diff
diff --git a/backend/oauth/infrastructure/web/urls.py b/backend/oauth/infrastructure/web/urls.py
--- a/backend/oauth/infrastructure/web/urls.py
+++ b/backend/oauth/infrastructure/web/urls.py
@@ -11,6 +11,7 @@ from oauth.infrastructure.web.views.autorizar_view import AutorizarView
 from oauth.infrastructure.web.views.cerrar_sesion_view import CerrarSesionView
 from oauth.infrastructure.web.views.descubrimiento_view import DescubrimientoView
 from oauth.infrastructure.web.views.iniciar_sesion_view import IniciarSesionView
+from oauth.infrastructure.web.views.introspeccion_view import IntrospeccionView
 from oauth.infrastructure.web.views.segundo_factor_view import SegundoFactorView
 from oauth.infrastructure.web.views.token_view import TokenView
 
@@ -24,6 +25,7 @@ urlpatterns = [
     path("token/", TokenView.as_view(), name="token"),  # módulo 104: el de DOT, con los errores de RFC 8707 en JSON
     path("revoke_token/", dot.RevokeTokenView.as_view(), name="revoke-token"),
     path("userinfo/", dot.UserInfoView.as_view(), name="user-info"),
+    path("introspect/", IntrospeccionView.as_view(), name="introspect"),  # ejercicio 1 del 119 (RFC 7662)
     re_path(
         r"^\.well-known/openid-configuration$",
         DescubrimientoView.as_view(),
```

```diff
diff --git a/backend/oauth/infrastructure/web/views/descubrimiento_view.py b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
--- a/backend/oauth/infrastructure/web/views/descubrimiento_view.py
+++ b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
@@ -26,5 +26,7 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
         datos["revocation_endpoint"] = self._get_endpoint_url(request, "revoke-token", required=True)
         # Módulo 119: con qué algoritmos puede firmar un cliente su aserción (private_key_jwt, RFC 8414 §2)
         datos["token_endpoint_auth_signing_alg_values_supported"] = list(ALGORITMOS)
+        # Ejercicio 1 del 119: dónde pregunta un resource server si un token sigue vivo (RFC 7662, RFC 8414 §2)
+        datos["introspection_endpoint"] = self._get_endpoint_url(request, "introspect", required=True)
         respuesta.content = json.dumps(datos)
         return respuesta
```

- **El cliente se autentica como en el *token endpoint***: con su secreto o con `private_key_jwt`, porque pasa por el mismo `ValidadorGastos.authenticate_client`.
- **Funciona también con los JWT de servicio** porque el AS los guarda en `AccessToken` como cualquier otro (§2.7): revocar uno es borrar su fila, y la introspección responde `{"active": false}`.
- **`_extract_params` es un método interno de DOT**: por eso la versión de DOT va fijada en `pyproject.toml`. Al subirla, este archivo es de los que hay que revisar.

En producción, estadísticas preguntará a `http://web:8000/api/oauth/introspect/` (el comentario de `oauth_introspeccion_url`, más abajo), por la red interna y sin Caddy: la ruta, exenta de la redirección a HTTPS como el *token endpoint* y el JWKS del AS (§11.1), y su línea en el test:

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -23,6 +23,7 @@ SECURE_REDIRECT_EXEMPT = [
     r"^api/v1/auth/jwks/$",
     r"^api/oauth/token/$",
     r"^api/oauth/\.well-known/jwks\.json$",
+    r"^api/oauth/introspect/$",  # ejercicio 1 del 119: estadísticas pregunta por http://web:8000/api/oauth/introspect/
 ]
 SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
 SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)  # súbelo a 1 año cuando todo funcione
```

```diff
diff --git a/backend/core/tests/test_ajustes_de_produccion.py b/backend/core/tests/test_ajustes_de_produccion.py
--- a/backend/core/tests/test_ajustes_de_produccion.py
+++ b/backend/core/tests/test_ajustes_de_produccion.py
@@ -124,6 +124,7 @@ def test_lo_que_se_pide_por_la_red_interna_no_se_redirige_a_https():
     OAUTH_JWKS_URL de estadísticas y el MAQUETADOR_JWKS_URL). Con SECURE_SSL_REDIRECT, un 301 a https://web:8000,
     donde no escucha nadie: httpx no lo sigue (token rechazado) y PyJWKClient sí (y falla el TLS)."""
     internas = ["/api/oauth/token/", "/api/oauth/.well-known/jwks.json", "/api/v1/auth/jwks/", "/health/live/"]
+    internas.append("/api/oauth/introspect/")  # ejercicio 1 del 119: la introspección de estadísticas
     assert _estados_por_http_directo(internas) == dict.fromkeys(internas, 200)
 
 
```

El esquema OpenAPI recoge los *scopes* nuevos en los *security schemes*:

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index ed659f3..4865e3b 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -7704,6 +7704,12 @@ components:
               internos)
             estadisticas:informes: Leer el resumen del informe de un hogar en estadísticas
               (solo servicios internos)
+            estadisticas:purgar: Borrar las estadísticas de un hogar (solo servicios
+              internos)
+            introspection: Preguntar si un token sigue vivo (RFC 7662; solo resource
+              servers internos)
+            tickets:leer: Reclamar y entregar la lectura de un ticket (solo la Lambda
+              de los tickets)
         clientCredentials:
           tokenUrl: /api/oauth/token/
           scopes:
@@ -7718,3 +7724,9 @@ components:
               internos)
             estadisticas:informes: Leer el resumen del informe de un hogar en estadísticas
               (solo servicios internos)
+            estadisticas:purgar: Borrar las estadísticas de un hogar (solo servicios
+              internos)
+            introspection: Preguntar si un token sigue vivo (RFC 7662; solo resource
+              servers internos)
+            tickets:leer: Reclamar y entregar la lectura de un ticket (solo la Lambda
+              de los tickets)
```

Los tests: un *token* de servicio vivo, revocado (vale en local, no en el AS), y quién puede preguntar:

```python
# backend/oauth/tests/infrastructure/web/test_introspeccion.py
"""Ejercicio 1 del 119: introspección (RFC 7662). El JWT de servicio se comprueba en local y no se entera de que lo
han revocado; el servidor, sí. Para una operación de alto riesgo, el resource server pregunta."""

import base64

import jwt
import pytest
from django.test import Client

from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.tests.infrastructure.flujo import registrar
from oauth.tests.infrastructure.servicio import (
    EMISOR,
    ESTADISTICAS,
    TIPO,
    asercion,
    jwks_del_servidor,
    pedir,
    registrar_backend,
)

pytestmark = pytest.mark.django_db
INTROSPECT = "/api/oauth/introspect/"


def basic(client_id, secreto):
    return {"HTTP_AUTHORIZATION": "Basic " + base64.b64encode(f"{client_id}:{secreto}".encode()).decode()}


@pytest.fixture
def estadisticas():
    """El resource server que pregunta: un cliente de servicio con el scope `introspection` (y su secreto)."""
    return registrar("estadisticas", tipo=TipoCliente.SERVICIO, scopes="introspection", redirect_uris=())


@pytest.fixture
def token():
    registrar_backend()
    return pedir(resource=ESTADISTICAS, scope="estadisticas:informes").json()["access_token"]


def preguntar(token, cliente):
    return Client().post(INTROSPECT, {"token": token}, **basic("estadisticas", cliente.client_secret))


def valido_en_local(token) -> bool:
    clave = jwt.PyJWK(jwks_del_servidor()["keys"][0]).key
    return bool(jwt.decode(token, clave, algorithms=["RS256"], audience=ESTADISTICAS, issuer=EMISOR))


def test_un_token_vivo(token, estadisticas):
    r = preguntar(token, estadisticas)
    assert r.status_code == 200
    datos = r.json()
    assert datos["active"] is True and datos["client_id"] == "gastos-backend" and datos["aud"] == [ESTADISTICAS]
    assert datos["scope"] == "estadisticas:informes"


def test_revocado_sigue_valiendo_en_local_pero_no_para_el_servidor(token, estadisticas):
    revocar = {"token": token, "client_assertion_type": TIPO, "client_assertion": asercion()}
    assert Client().post("/api/oauth/revoke_token/", revocar).status_code == 200  # gastos-backend, con su aserción

    assert valido_en_local(token)  # la firma, el aud y el exp siguen bien: hasta que caduque, en local vale
    assert preguntar(token, estadisticas).json() == {"active": False}  # preguntando, no


def test_un_token_que_no_existe_o_no_es_nuestro(estadisticas):
    assert preguntar("gst_at_inventado", estadisticas).json() == {"active": False}


def test_solo_pregunta_quien_tiene_el_scope(token):
    """DOT deja a cualquier cliente confidencial; aquí, solo a los registrados con `introspection` (RFC 7662 §4)."""
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    r = Client().post(INTROSPECT, {"token": token}, **basic("monitor", monitor.client_secret))
    assert r.status_code in (401, 403) and "active" not in r.content.decode()


def test_el_discovery_dice_donde_preguntar():
    meta = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert meta["introspection_endpoint"] == f"{EMISOR}/introspect/"
```

**En estadísticas.** El cliente que pregunta (`estadisticas`, con su secreto: un servicio que solo pregunta no necesita más) y la URL, sin la que esas operaciones no se hacen:

```diff
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
index 2dd01f0..98defd9 100644
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -2,6 +2,7 @@
 # pydantic-settings (módulo 85). Solo la leen el composition root y la infraestructura (módulo 89).
 from functools import lru_cache
 
+from pydantic import SecretStr
 from pydantic_settings import BaseSettings, SettingsConfigDict
 
 
@@ -28,6 +29,11 @@ class Ajustes(BaseSettings):
     oauth_emisor: str = "http://localhost:8000/api/oauth"  # el `iss` exacto: OAUTH_ISSUER de Django
     oauth_jwks_url: str = "http://localhost:8000/api/oauth/.well-known/jwks.json"
     oauth_audiencia: str = "https://estadisticas.gastos.internal"  # el `resource` que pide Django: el `aud`
+    # Ejercicio 1 del 119: la introspección (RFC 7662) de las operaciones de alto riesgo. Sin URL, esas operaciones
+    # no se hacen (503). Estadísticas pregunta como cliente `estadisticas` (scope introspection) con su secreto
+    oauth_introspeccion_url: str = ""  # http://web:8000/api/oauth/introspect/
+    oauth_client_id: str = "estadisticas"
+    oauth_client_secret: SecretStr = SecretStr("")
     # "Hoy" (el mes en curso, hasta qué día cuenta): en la zona del proyecto, como TIME_ZONE de Django. El contenedor
     # va en UTC: con date.today(), entre las 00:00 y las 02:00 de Madrid "hoy" sería ayer, y el día 1, el mes anterior
     zona_horaria: str = "Europe/Madrid"
```

```python
# estadisticas/infrastructure/security/introspeccion.py — preguntar al authorization server si un token sigue vivo
# (RFC 7662), ejercicio 1 del módulo 119
#
# Para las operaciones de alto riesgo. Un JWT se comprueba en local y vale hasta su `exp` aunque lo revoquen; el
# servidor sabe si lo han revocado. Se paga con una llamada por petición (y con depender de que el servidor conteste:
# si no contesta, la operación NO se hace: fail closed). Estadísticas se autentica como cliente `estadisticas`, con el
# scope `introspection` (con su secreto, client_secret_basic: el servidor admite también private_key_jwt).
import base64
import json
import urllib.error
import urllib.parse
import urllib.request


class IntrospeccionNoDisponible(Exception):  # noqa: N818
    pass


class Introspeccion:
    def __init__(self, url: str, client_id: str, secreto: str, timeout: float = 2.0):
        self.url, self.timeout = url, timeout
        credenciales = base64.b64encode(f"{client_id}:{secreto}".encode()).decode()  # nunca en un log
        self._cabeceras = {"Authorization": f"Basic {credenciales}", "Accept": "application/json"}

    def activo(self, token: str) -> dict | None:
        """La respuesta del servidor si el token está activo (client_id, scope, aud, exp…); None si no."""
        if not self.url:
            raise IntrospeccionNoDisponible("sin OAUTH_INTROSPECCION_URL")
        cuerpo = urllib.parse.urlencode({"token": token}).encode()
        peticion = urllib.request.Request(self.url, data=cuerpo, headers=self._cabeceras, method="POST")
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:  # noqa: S310 — la URL es un ajuste
                datos = json.loads(r.read())
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise IntrospeccionNoDisponible(type(e).__name__) from e
        return datos if datos.get("active") is True else None
```

La dependencia de FastAPI: primero lo local (un *token* que no vale ni llega a preguntar) y, después, el AS:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py b/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
index 169c25e..0f640c1 100644
--- a/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
+++ b/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
@@ -13,6 +13,7 @@ from fastapi import Depends, HTTPException, status
 from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
 
 from estadisticas.infrastructure import container
+from estadisticas.infrastructure.security.introspeccion import Introspeccion, IntrospeccionNoDisponible
 from estadisticas.infrastructure.security.token_de_servicio import Servicio, TokenNoValido, ValidadorDeServicio
 
 bearer = HTTPBearer(auto_error=False)
@@ -47,3 +48,28 @@ def servicio_con(scope: str) -> Callable[..., Servicio]:
         return servicio
 
     return servicio_actual
+
+
+def servicio_con_introspeccion(scope: str) -> Callable[..., Servicio]:
+    """Ejercicio 1 del 119: para una operación de alto riesgo, además de comprobar el JWT en local, se pregunta al
+    authorization server si sigue vivo (RFC 7662). Un token revocado hace un minuto vale en local; aquí, no. Si el
+    servidor no contesta, 503: la operación no se hace sin saberlo (fail closed)."""
+    en_local = servicio_con(scope)
+
+    def servicio_vivo(
+        servicio: Annotated[Servicio, Depends(en_local)],
+        credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
+        introspeccion: Annotated[Introspeccion, Depends(container.introspeccion)],
+    ) -> Servicio:
+        try:
+            vivo = introspeccion.activo(credenciales.credentials)
+        except IntrospeccionNoDisponible as e:
+            logger.warning("Sin introspección (%s): no se hace la operación", e)
+            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No se puede comprobar el token ahora") from e
+        if vivo is None:
+            logger.info("Token de %s revocado (introspección)", servicio.client_id)
+            cabecera = {"WWW-Authenticate": 'Bearer error="invalid_token"'}
+            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "El token de servicio no vale", cabecera)
+        return servicio
+
+    return servicio_vivo
```

El *use case* de comando y su repositorio (paquetes nuevos, cada uno con su `__init__.py` vacío: `application/borrar_proyeccion_del_hogar_use_case/` y su `dtos/`):

```python
# estadisticas/domain/repositories/i_proyeccion_del_hogar_command_repository.py — todo lo de un hogar (ejercicio 1 del
# módulo 119)
from abc import ABC, abstractmethod


class IProyeccionDelHogarCommandRepository(ABC):
    @abstractmethod
    async def borrar(self, hogar_id: int) -> tuple[int, int]:
        """Borra sus movimientos y sus membresías de la proyección. Devuelve cuántos de cada uno."""
```

```python
# estadisticas/application/borrar_proyeccion_del_hogar_use_case/dtos/borrar_proyeccion_del_hogar_input_dto.py
# (ejercicio 1 del módulo 119)
from pydantic import BaseModel, ConfigDict


class BorrarProyeccionDelHogarInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    pedido_por: str  # el client_id del servicio que lo pide (va al log de auditoría)
```

```python
# estadisticas/application/borrar_proyeccion_del_hogar_use_case/dtos/proyeccion_borrada_output_dto.py
# (ejercicio 1 del módulo 119)
from pydantic import BaseModel, ConfigDict


class ProyeccionBorradaOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    movimientos: int
    membresias: int
```

```python
# estadisticas/application/borrar_proyeccion_del_hogar_use_case/i_borrar_proyeccion_del_hogar_use_case.py
# (ejercicio 1 del módulo 119)
from abc import ABC, abstractmethod

from estadisticas.application.borrar_proyeccion_del_hogar_use_case.dtos.borrar_proyeccion_del_hogar_input_dto import (
    BorrarProyeccionDelHogarInputDTO,
)
from estadisticas.application.borrar_proyeccion_del_hogar_use_case.dtos.proyeccion_borrada_output_dto import (
    ProyeccionBorradaOutputDTO,
)


class IBorrarProyeccionDelHogarUseCase(ABC):
    @abstractmethod
    async def ejecutar(self, entrada: BorrarProyeccionDelHogarInputDTO) -> ProyeccionBorradaOutputDTO: ...
```

```python
# estadisticas/application/borrar_proyeccion_del_hogar_use_case/borrar_proyeccion_del_hogar_use_case.py — borrar todo
# lo de un hogar (ejercicio 1 del módulo 119)
#
# Una operación de ALTO RIESGO (irreversible, y con datos personales: RGPD). Por eso su endpoint no se fía solo del
# JWT, que se comprueba en local: pregunta además al authorization server si el token sigue vivo (introspección).
import logging

from estadisticas.application.borrar_proyeccion_del_hogar_use_case.dtos.borrar_proyeccion_del_hogar_input_dto import (
    BorrarProyeccionDelHogarInputDTO,
)
from estadisticas.application.borrar_proyeccion_del_hogar_use_case.dtos.proyeccion_borrada_output_dto import (
    ProyeccionBorradaOutputDTO,
)
from estadisticas.application.borrar_proyeccion_del_hogar_use_case.i_borrar_proyeccion_del_hogar_use_case import (
    IBorrarProyeccionDelHogarUseCase,
)
from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.domain.repositories.i_proyeccion_del_hogar_command_repository import (
    IProyeccionDelHogarCommandRepository,
)

logger = logging.getLogger("estadisticas.auditoria")


class BorrarProyeccionDelHogarUseCase(IBorrarProyeccionDelHogarUseCase):
    def __init__(self, *, uow: IUnidadDeTrabajo, proyeccion: IProyeccionDelHogarCommandRepository):
        self.uow, self.proyeccion = uow, proyeccion

    async def ejecutar(self, entrada: BorrarProyeccionDelHogarInputDTO) -> ProyeccionBorradaOutputDTO:
        movimientos, membresias = await self._borrar(entrada.hogar_id)  # confirmado: el aviso, después
        logger.warning(
            "proyección del hogar %s borrada por %s: %s movimientos, %s membresías",
            entrada.hogar_id,
            entrada.pedido_por,
            movimientos,
            membresias,
        )
        return ProyeccionBorradaOutputDTO(hogar_id=entrada.hogar_id, movimientos=movimientos, membresias=membresias)

    @with_transaction
    async def _borrar(self, hogar_id: int) -> tuple[int, int]:
        return await self.proyeccion.borrar(hogar_id)
```

```python
# estadisticas/infrastructure/database/repositories/proyeccion_del_hogar_command_repository_sql.py — borrar la
# proyección de un hogar (ejercicio 1 del módulo 119)
#
# Sin anotar versiones borradas: es una purga (el hogar ya no existe en Gastos), no un evento más. Un evento antiguo
# que llegara después lo volvería a crear: en una empresa, una saga de borrado lo cierra con un evento de Django.
from sqlalchemy import delete

from estadisticas.domain.repositories.i_proyeccion_del_hogar_command_repository import (
    IProyeccionDelHogarCommandRepository,
)
from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class ProyeccionDelHogarCommandRepositorySQL(IDatabaseRepositorySQL, IProyeccionDelHogarCommandRepository):
    async def borrar(self, hogar_id: int) -> tuple[int, int]:
        movimientos = await self.sesion.execute(delete(MovimientoModel).where(MovimientoModel.hogar_id == hogar_id))
        membresias = await self.sesion.execute(delete(MembresiaModel).where(MembresiaModel.hogar_id == hogar_id))
        return movimientos.rowcount, membresias.rowcount
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/container.py b/estadisticas/estadisticas/infrastructure/container.py
index 961d45d..85039b2 100644
--- a/estadisticas/estadisticas/infrastructure/container.py
+++ b/estadisticas/estadisticas/infrastructure/container.py
@@ -23,6 +23,12 @@ from typing import Annotated
 from fastapi import Depends
 
 from estadisticas.ajustes import ajustes
+from estadisticas.application.borrar_proyeccion_del_hogar_use_case.borrar_proyeccion_del_hogar_use_case import (
+    BorrarProyeccionDelHogarUseCase,
+)
+from estadisticas.application.borrar_proyeccion_del_hogar_use_case.i_borrar_proyeccion_del_hogar_use_case import (
+    IBorrarProyeccionDelHogarUseCase,
+)
 from estadisticas.application.obtener_dias_semana_use_case.i_obtener_dias_semana_use_case import (
     IObtenerDiasSemanaUseCase,
 )
@@ -69,6 +75,9 @@ from estadisticas.infrastructure.database.repositories.progreso_command_reposito
     ProgresoCommandRepositorySQL,
 )
 from estadisticas.infrastructure.database.repositories.progreso_query_service_sql import ProgresoQueryServiceSQL
+from estadisticas.infrastructure.database.repositories.proyeccion_del_hogar_command_repository_sql import (
+    ProyeccionDelHogarCommandRepositorySQL,
+)
 from estadisticas.infrastructure.database.repositories.sesion_cerrada_command_repository_sql import (
     SesionCerradaCommandRepositorySQL,
 )
@@ -80,6 +89,7 @@ from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import Unida
 from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka
 from estadisticas.infrastructure.messaging.grupo_kafka import GrupoKafka
 from estadisticas.infrastructure.security.claves_de_django import ClavesDeDjango
+from estadisticas.infrastructure.security.introspeccion import Introspeccion
 from estadisticas.infrastructure.security.token_de_servicio import ValidadorDeServicio
 from estadisticas.infrastructure.telemetry.trazas_otel import TrazasOTel
 
@@ -166,6 +176,18 @@ def obtener_resumen_informe(r: Reloj) -> IObtenerResumenInformeUseCase:
     )
 
 
+def introspeccion() -> Introspeccion:
+    """Ejercicio 1 del 119: preguntar al authorization server por un token (operaciones de alto riesgo)."""
+    a = ajustes()
+    return Introspeccion(a.oauth_introspeccion_url, a.oauth_client_id, a.oauth_client_secret.get_secret_value())
+
+
+def borrar_proyeccion_del_hogar() -> IBorrarProyeccionDelHogarUseCase:
+    """Ejercicio 1 del 119: un use case de comando que pide la API, con su unidad de trabajo, como los demás."""
+    proyeccion = ProyeccionDelHogarCommandRepositorySQL()
+    return BorrarProyeccionDelHogarUseCase(uow=UnidadDeTrabajoSQL(proyeccion), proyeccion=proyeccion)
+
+
 # ── Los use cases de comando (el consumidor y los comandos) ──
 def procesar_lote() -> IProcesarLoteUseCase:
     a = ajustes()
```

```python
# estadisticas/infrastructure/api/v1/schemas/proyeccion_borrada_schema.py (ejercicio 1 del módulo 119)
from pydantic import BaseModel


class ProyeccionBorrada(BaseModel):
    hogar_id: int
    movimientos: int
    membresias: int
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py b/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
--- a/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
+++ b/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
@@ -10,6 +10,12 @@ from typing import Annotated
 
 from fastapi import APIRouter, Depends
 
+from estadisticas.application.borrar_proyeccion_del_hogar_use_case.dtos.borrar_proyeccion_del_hogar_input_dto import (
+    BorrarProyeccionDelHogarInputDTO,
+)
+from estadisticas.application.borrar_proyeccion_del_hogar_use_case.i_borrar_proyeccion_del_hogar_use_case import (
+    IBorrarProyeccionDelHogarUseCase,
+)
 from estadisticas.application.obtener_resumen_informe_use_case.dtos.obtener_resumen_informe_input_dto import (
     ObtenerResumenInformeInputDTO,
 )
@@ -17,7 +23,8 @@ from estadisticas.application.obtener_resumen_informe_use_case.i_obtener_resumen
     IObtenerResumenInformeUseCase,
 )
 from estadisticas.infrastructure import container
-from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con
+from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con, servicio_con_introspeccion
+from estadisticas.infrastructure.api.v1.schemas.proyeccion_borrada_schema import ProyeccionBorrada
 from estadisticas.infrastructure.api.v1.schemas.resumen_informe_schema import ResumenInforme
 from estadisticas.infrastructure.security.token_de_servicio import Servicio
 
@@ -45,3 +52,14 @@ async def resumen_informe(
     )
     dto = await caso.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=hogar_id, mes=mes))
     return ResumenInforme.model_validate(dto, from_attributes=True)
+
+
+@router.delete("/hogares/{hogar_id}/proyeccion", response_model=ProyeccionBorrada)
+async def borrar_proyeccion(
+    hogar_id: int,
+    servicio: Annotated[Servicio, Depends(servicio_con_introspeccion("estadisticas:purgar"))],
+    caso: Annotated[IBorrarProyeccionDelHogarUseCase, Depends(container.borrar_proyeccion_del_hogar)],
+) -> ProyeccionBorrada:
+    """Ejercicio 1 del 119: borra todo lo de un hogar. De alto riesgo: el token, además, por introspección."""
+    dto = await caso.ejecutar(BorrarProyeccionDelHogarInputDTO(hogar_id=hogar_id, pedido_por=servicio.client_id))
+    return ProyeccionBorrada.model_validate(dto, from_attributes=True)
```

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
index b89bd51..6c5aaba 100644
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -97,4 +97,5 @@ modules = [
     "estadisticas.application.obtener_dias_semana_use_case",
     "estadisticas.application.obtener_sin_revisar_use_case",
     "estadisticas.application.obtener_resumen_informe_use_case",
+    "estadisticas.application.borrar_proyeccion_del_hogar_use_case", # ejercicio 1 del 119
 ]
```

- **La auditoría, como WARNING**: un borrado así tiene que verse aunque el nivel del *log* suba.
- **La purga no deja marcas** (`versiones_borradas`): un evento antiguo del hogar que llegara después por Kafka volvería a crear filas. Para un ejercicio vale; en serio, Django tendría que avisar del borrado del hogar con un evento propio, y estadísticas ignorar lo que llegue después.

Los tests, con un AS de mentira para la introspección y otro de verdad (HTTP) para el *adapter*:

```python
# estadisticas/tests/infrastructure/api/v1/test_ejercicio_119_introspeccion.py
"""Ejercicio 1 del 119: una operación de alto riesgo (borrar la proyección de un hogar) que, además del JWT en local,
pregunta al authorization server si el token sigue vivo (RFC 7662)."""

import base64
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from estadisticas.api import app
from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
from estadisticas.infrastructure.security.introspeccion import Introspeccion, IntrospeccionNoDisponible
from tests.infrastructure.api.v1.test_api import miembro, movimiento

cliente = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _ciclo_de_vida():
    """`with cliente`: arranca el lifespan (el motor asíncrono) y usa UN event loop para todas las peticiones."""
    with cliente:
        yield


# El de urllib, antes de que la fixture `jwks` (conftest) lo cambie: lo cambia en el módulo urllib.request, que es el
# mismo para PyJWKClient y para la introspección
BUILD_OPENER = urllib.request.build_opener
URL = "/estadisticas/v1/interno/hogares/1/proyeccion"


class IntrospeccionFalsa:
    def __init__(self, respuesta=None, caida=False):
        self.respuesta, self.caida, self.preguntados = respuesta, caida, []

    def activo(self, token):
        self.preguntados.append(token)
        if self.caida:
            raise IntrospeccionNoDisponible("caída")
        return self.respuesta


@pytest.fixture
def introspeccion():
    def con(respuesta=None, caida=False):
        falsa = IntrospeccionFalsa(respuesta, caida)
        app.dependency_overrides[container.introspeccion] = lambda: falsa
        return falsa

    yield con
    app.dependency_overrides.pop(container.introspeccion, None)


def borrar(tk):
    return cliente.delete(URL, headers={"Authorization": f"Bearer {tk}"})


def cuantos(hogar_id=1) -> int:
    with sesion() as s:
        return s.scalar(select(func.count()).select_from(MovimientoModel).where(MovimientoModel.hogar_id == hogar_id))


def test_con_el_token_vivo_borra_el_hogar_y_solo_ese(token_de_servicio, introspeccion, caplog):
    movimiento(1, "2026-10-02", "-90.00")
    movimiento(2, "2026-10-02", "-10.00", hogar_id=2)
    miembro()
    preguntado = introspeccion({"active": True, "client_id": "gastos-backend"})

    r = borrar(tk := token_de_servicio(scope="estadisticas:purgar"))

    assert r.status_code == 200 and r.json() == {"hogar_id": 1, "movimientos": 1, "membresias": 1}
    assert (cuantos(1), cuantos(2)) == (0, 1) and preguntado.preguntados == [tk]
    assert "proyección del hogar 1 borrada por gastos-backend" in caplog.text


def test_revocado_vale_en_local_pero_no_se_borra_nada(token_de_servicio, introspeccion):
    movimiento(1, "2026-10-02", "-90.00")
    introspeccion(None)  # el servidor dice que ya no está activo
    r = borrar(token_de_servicio(scope="estadisticas:purgar"))
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"' and cuantos() == 1


def test_sin_poder_preguntar_no_se_hace(token_de_servicio, introspeccion):
    movimiento(1, "2026-10-02", "-90.00")
    introspeccion(caida=True)
    assert borrar(token_de_servicio(scope="estadisticas:purgar")).status_code == 503 and cuantos() == 1


def test_antes_lo_local_un_token_que_no_vale_o_sin_scope_ni_pregunta(token_de_servicio, introspeccion):
    preguntado = introspeccion({"active": True})
    assert borrar(token_de_servicio(scope="estadisticas:informes")).status_code == 403
    assert borrar(token_de_servicio(scope="estadisticas:purgar", aud="https://otro")).status_code == 401
    assert preguntado.preguntados == []  # cada llamada al servidor cuesta: lo que ya se sabe en local, no se pregunta


# ── El adapter, contra un servidor HTTP de verdad ──
@pytest.fixture
def servidor_oauth():
    vistos = []

    class Manejador(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            cuerpo = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            vistos.append((self.headers["Authorization"], cuerpo["token"][0]))
            respuesta = {"active": cuerpo["token"][0] == "vivo", "client_id": "gastos-backend"}
            datos = json.dumps(respuesta if respuesta["active"] else {"active": False}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(datos)

        def log_message(self, *args):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/api/oauth/introspect/", vistos
    s.shutdown()


@pytest.fixture
def urllib_de_verdad(monkeypatch):
    monkeypatch.setattr(urllib.request, "build_opener", BUILD_OPENER)


def test_el_adapter_pregunta_con_sus_credenciales(servidor_oauth, urllib_de_verdad):
    url, vistos = servidor_oauth
    i = Introspeccion(url, "estadisticas", "su-secreto")
    assert i.activo("vivo") == {"active": True, "client_id": "gastos-backend"} and i.activo("revocado") is None
    assert vistos[0] == ("Basic " + base64.b64encode(b"estadisticas:su-secreto").decode(), "vivo")


def test_sin_servidor_o_sin_url_no_disponible(urllib_de_verdad):
    with pytest.raises(IntrospeccionNoDisponible):
        Introspeccion("http://127.0.0.1:9/introspect/", "estadisticas", "x", timeout=0.5).activo("t")
    with pytest.raises(IntrospeccionNoDisponible, match="OAUTH_INTROSPECCION_URL"):
        Introspeccion("", "estadisticas", "x").activo("t")
```

**¿Por qué no en todos los *endpoints*?** Porque cada petición pasaría a costar una llamada al AS, y el AS se convertiría en una dependencia síncrona de todo: si se cae, se cae todo (o se acepta sin comprobar, que es peor). Se reserva para lo que de verdad no puede esperar a que el *token* caduque. **Lo que depende del AS que antes no dependía**: esta operación concreta, y por eso falla cerrada.

### 2. Rotar la clave de `gastos-backend` sin cortes

Dos funciones del dominio: añadir (un `kid` repetido es un error, no un reemplazo silencioso) y retirar (ni una que no está ni la última):

```diff
diff --git a/backend/oauth/domain/services/jwks.py b/backend/oauth/domain/services/jwks.py
index 244b1b9..eef53ca 100644
--- a/backend/oauth/domain/services/jwks.py
+++ b/backend/oauth/domain/services/jwks.py
@@ -23,3 +23,21 @@ def validar_jwks(jwks: dict) -> dict:
             raise JwksNoValidoException()
         kids.add(kid)
     return {"keys": claves}
+
+
+# ── Ejercicio 2 del 119: rotar sin cortes (añadir la nueva, que el cliente firme con ella, retirar la vieja) ──
+def con_clave(jwks: dict | None, nuevas: dict) -> dict:
+    """Las claves de ahora más las de `nuevas`. Un kid que ya está es un error, no un reemplazo silencioso."""
+    claves = [*(jwks or {}).get("keys", []), *validar_jwks(nuevas)["keys"]]
+    return validar_jwks({"keys": claves})
+
+
+def sin_clave(jwks: dict | None, kid: str) -> dict:
+    """Las claves de ahora sin la del `kid`. Ni una que no está, ni la última (el cliente se quedaría sin entrar)."""
+    claves = (jwks or {}).get("keys", [])
+    quedan = [c for c in claves if c.get("kid") != kid]
+    if len(quedan) == len(claves):
+        raise JwksNoValidoException(f"El cliente no tiene la clave {kid}.")
+    if not quedan:
+        raise JwksNoValidoException("Es su última clave: añade antes la nueva (con ninguna, el cliente no entra).")
+    return {"keys": quedan}
```

El repositorio lee el JWKS con `select_for_update` (dos rotaciones a la vez van una detrás de otra) y lo guarda; si el cliente no existe, `ClienteNoEncontradoException` (§2.3):

```diff
diff --git a/backend/oauth/domain/repositories/i_cliente_command_repository.py b/backend/oauth/domain/repositories/i_cliente_command_repository.py
index 42f0be7..efb5ef8 100644
--- a/backend/oauth/domain/repositories/i_cliente_command_repository.py
+++ b/backend/oauth/domain/repositories/i_cliente_command_repository.py
@@ -1,4 +1,4 @@
-# oauth/domain/repositories/i_cliente_command_repository.py — las aplicaciones registradas (módulo 90)
+# oauth/domain/repositories/i_cliente_command_repository.py — las aplicaciones registradas (módulos 90 y 119)
 from abc import ABC, abstractmethod
 
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
@@ -14,3 +14,11 @@ class IClienteCommandRepository(ABC):
     @abstractmethod
     def crear(self, cliente: ClienteNuevo) -> Credenciales:
         """El client_id (el pedido o uno aleatorio) y, si es confidencial, un secreto nuevo que no se vuelve a ver."""
+
+    # Ejercicio 2 del 119: las claves públicas de un cliente (private_key_jwt), para rotarlas
+    @abstractmethod
+    def jwks(self, client_id: str) -> dict | None:
+        """Su JWKS registrado; None si no tiene claves. ClienteNoEncontradoException si no existe."""
+
+    @abstractmethod
+    def guardar_jwks(self, client_id: str, jwks: dict) -> None: ...
```

```diff
diff --git a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
index f20ff35..7ac607f 100644
--- a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
+++ b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
@@ -5,6 +5,7 @@ from oauth2_provider.models import get_application_model
 
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
 from oauth.domain.enums.tipo_cliente import TipoCliente
+from oauth.domain.exceptions.cliente_no_encontrado_exception import ClienteNoEncontradoException
 from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
 from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
 from oauth.domain.vo.credenciales import Credenciales
@@ -59,3 +60,13 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
             jwks=cliente.jwks,
         )
         return Credenciales(client_id=aplicacion.client_id, client_secret=visible or None)
+
+    # ── Ejercicio 2 del 119 ──
+    def jwks(self, client_id):
+        cliente = ClienteOAuthModel.objects.select_for_update().filter(aplicacion__client_id=client_id).first()
+        if cliente is None:  # (select_for_update: dos rotaciones a la vez, una detrás de otra)
+            raise ClienteNoEncontradoException()
+        return cliente.jwks
+
+    def guardar_jwks(self, client_id, jwks):
+        ClienteOAuthModel.objects.filter(aplicacion__client_id=client_id).update(jwks=jwks)
```

```diff
diff --git a/backend/oauth/tests/fakes/cliente_command_repository_fake.py b/backend/oauth/tests/fakes/cliente_command_repository_fake.py
index d88a8bb..40c0862 100644
--- a/backend/oauth/tests/fakes/cliente_command_repository_fake.py
+++ b/backend/oauth/tests/fakes/cliente_command_repository_fake.py
@@ -1,6 +1,8 @@
-# oauth/tests/fakes/cliente_command_repository_fake.py — IClienteCommandRepository en memoria (módulo 90)
+# oauth/tests/fakes/cliente_command_repository_fake.py — IClienteCommandRepository en memoria (módulos 90 y 119)
 import secrets
+from dataclasses import replace
 
+from oauth.domain.exceptions.cliente_no_encontrado_exception import ClienteNoEncontradoException
 from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
 from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
 from oauth.domain.vo.credenciales import Credenciales
@@ -19,3 +21,11 @@ class ClienteCommandRepositoryFake(IClienteCommandRepository):
             raise ClienteYaExisteException()
         self.clientes[client_id] = cliente
         return Credenciales(client_id, secrets.token_urlsafe(48) if cliente.tipo.confidencial else None)
+
+    def jwks(self, client_id):
+        if client_id not in self.clientes:
+            raise ClienteNoEncontradoException()
+        return self.clientes[client_id].jwks
+
+    def guardar_jwks(self, client_id, jwks):
+        self.clientes[client_id] = replace(self.clientes[client_id], jwks=jwks)
```

El *use case*, en la unidad de trabajo (paquetes nuevos, con su `__init__.py` vacío: `oauth/application/cambiar_claves_de_cliente_use_case/` y su `dtos/`):

```python
# oauth/application/cambiar_claves_de_cliente_use_case/dtos/cambiar_claves_de_cliente_input_dto.py (ejercicio 2 del
# módulo 119)
from dataclasses import dataclass


@dataclass(frozen=True)
class CambiarClavesDeClienteInputDTO:
    client_id: str
    anadir: dict | None = None  # un JWKS con las claves nuevas (públicas)
    retirar: str | None = None  # el kid de la que ya no se usa
```

```python
# oauth/application/cambiar_claves_de_cliente_use_case/i_cambiar_claves_de_cliente_use_case.py (ejercicio 2 del 119)
from abc import ABC, abstractmethod

from oauth.application.cambiar_claves_de_cliente_use_case.dtos.cambiar_claves_de_cliente_input_dto import (
    CambiarClavesDeClienteInputDTO,
)


class ICambiarClavesDeClienteUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: CambiarClavesDeClienteInputDTO) -> list[str]:
        """Los kids que le quedan, en orden."""
```

```python
# oauth/application/cambiar_claves_de_cliente_use_case/cambiar_claves_de_cliente_use_case.py — rotar las claves de un
# cliente de servicio sin cortes (ejercicio 2 del módulo 119)
#
# Con un secreto compartido, rotar es coordinar los dos lados a la vez (o aceptar un corte). Con private_key_jwt, el
# servidor guarda VARIAS públicas: 1) se añade la nueva; 2) el cliente pasa a firmar con ella (un despliegue suyo);
# 3) se retira la vieja. En ningún momento hay una aserción buena que el servidor rechace.
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from oauth.application.cambiar_claves_de_cliente_use_case.dtos.cambiar_claves_de_cliente_input_dto import (
    CambiarClavesDeClienteInputDTO,
)
from oauth.application.cambiar_claves_de_cliente_use_case.i_cambiar_claves_de_cliente_use_case import (
    ICambiarClavesDeClienteUseCase,
)
from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
from oauth.domain.services.jwks import con_clave, sin_clave


class CambiarClavesDeClienteUseCase(ICambiarClavesDeClienteUseCase):
    def __init__(self, *, clientes: IClienteCommandRepository, uow: IUnidadDeTrabajo):
        self.clientes, self.uow = clientes, uow

    def ejecutar(self, entrada: CambiarClavesDeClienteInputDTO) -> list[str]:
        with self.uow:
            jwks = self.clientes.jwks(entrada.client_id)
            if entrada.anadir is not None:
                jwks = con_clave(jwks, entrada.anadir)
            if entrada.retirar is not None:
                jwks = sin_clave(jwks, entrada.retirar)
            if entrada.anadir is not None or entrada.retirar is not None:
                self.clientes.guardar_jwks(entrada.client_id, jwks)
            return [c["kid"] for c in (jwks or {}).get("keys", [])]
```

```diff
diff --git a/backend/oauth/infrastructure/container.py b/backend/oauth/infrastructure/container.py
index 3a213e1..500024a 100644
--- a/backend/oauth/infrastructure/container.py
+++ b/backend/oauth/infrastructure/container.py
@@ -1,5 +1,11 @@
 # oauth/infrastructure/container.py — composition root del authorization server (módulo 90)
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
+from oauth.application.cambiar_claves_de_cliente_use_case.cambiar_claves_de_cliente_use_case import (
+    CambiarClavesDeClienteUseCase,
+)
+from oauth.application.cambiar_claves_de_cliente_use_case.i_cambiar_claves_de_cliente_use_case import (
+    ICambiarClavesDeClienteUseCase,
+)
 from oauth.application.listar_aplicaciones_conectadas_use_case.i_listar_aplicaciones_conectadas_use_case import (
     IListarAplicacionesConectadasUseCase,
 )
@@ -27,3 +33,7 @@ def retirar_acceso() -> IRetirarAccesoUseCase:  # ejercicio 1
 
 def listar_aplicaciones_conectadas() -> IListarAplicacionesConectadasUseCase:  # ejercicio 1
     return ListarAplicacionesConectadasUseCase(aplicaciones=AplicacionConectadaQueryServiceORM())
+
+
+def cambiar_claves_de_cliente() -> ICambiarClavesDeClienteUseCase:  # ejercicio 2 del 119
+    return CambiarClavesDeClienteUseCase(clientes=ClienteCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
```

```python
# oauth/management/commands/claves_de_cliente.py — las claves públicas de un cliente de servicio, y su rotación sin
# cortes (ejercicio 2 del módulo 119; los pasos, en docs/runbook.md)
#
#   manage.py claves_de_cliente gastos-backend                        # los kids que tiene
#   manage.py claves_de_cliente gastos-backend --anadir nueva.jwks.json
#   manage.py claves_de_cliente gastos-backend --retirar=<kid viejo>   (con «=»: un kid puede empezar por «-»)
import json

from django.core.management import BaseCommand, CommandError

from core.domain.exceptions.dominio_exception import DominioException
from oauth.application.cambiar_claves_de_cliente_use_case.dtos.cambiar_claves_de_cliente_input_dto import (
    CambiarClavesDeClienteInputDTO,
)
from oauth.infrastructure import container


class Command(BaseCommand):
    help = "Lista, añade o retira las claves públicas (private_key_jwt) de un cliente de servicio."

    def add_arguments(self, parser):
        parser.add_argument("client_id")
        parser.add_argument(
            "--anadir", metavar="ARCHIVO", help="un JWKS con la clave nueva (generar_clave_de_servicio)"
        )
        parser.add_argument("--retirar", metavar="KID", help="la clave que ya no firma")

    def handle(self, client_id, anadir, retirar, **opciones):
        try:
            nuevas = json.loads(open(anadir, encoding="utf-8").read()) if anadir else None
        except (OSError, ValueError) as e:
            raise CommandError(f"--anadir {anadir}: {e}") from e
        try:
            kids = container.cambiar_claves_de_cliente().ejecutar(
                CambiarClavesDeClienteInputDTO(client_id, anadir=nuevas, retirar=retirar)
            )
        except DominioException as e:
            raise CommandError(e.mensaje) from e
        self.stdout.write("\n".join(kids))
```

El test, paso a paso, con el cliente de verdad (cada "despliegue" es un `TokensDeServicioOAuth` nuevo, sin caché):

```python
# backend/oauth/tests/infrastructure/web/test_rotar_clave_de_servicio.py
"""Ejercicio 2 del 119: rotar la clave de gastos-backend sin cortes. En cada paso, el cliente de verdad
(TokensDeServicioOAuth) consigue su token: ni un invalid_client mientras se cambia."""

import json
from io import StringIO

import httpx
import pytest
from django.core.management import CommandError, call_command
from django.test import Client

from core.infrastructure.identidad.claves_de_servicio import jwk_publica, nueva_clave_de_servicio
from core.infrastructure.identidad.tokens_de_servicio_oauth import TokensDeServicioOAuth
from oauth.tests.infrastructure.servicio import EMISOR, MAQUETADOR, registrar_backend

pytestmark = pytest.mark.django_db
MAQUETAR = frozenset({"maquetador:maquetar"})


def a_django(peticion: httpx.Request) -> httpx.Response:
    r = Client().generic(
        peticion.method, peticion.url.raw_path.decode(), peticion.content, content_type=peticion.headers["content-type"]
    )
    return httpx.Response(r.status_code, headers=dict(r.items()), content=r.content)


def cliente_con(clave: str) -> TokensDeServicioOAuth:
    """El Django que llama, con GASTOS_BACKEND_CLAVE_OAUTH = `clave` (un despliegue: un proceso nuevo, sin caché)."""
    return TokensDeServicioOAuth(
        client_id="gastos-backend",
        clave_privada=clave,
        emisor=EMISOR,
        token_url="http://testserver/api/oauth/token/",
        transporte=httpx.MockTransport(a_django),
    )


def claves(*argumentos) -> list[str]:
    salida = StringIO()
    call_command("claves_de_cliente", "gastos-backend", *argumentos, stdout=salida)
    return salida.getvalue().split()


def test_rotar_en_tres_pasos(tmp_path):
    vieja, nueva = nueva_clave_de_servicio(), nueva_clave_de_servicio()
    registrar_backend(vieja)
    kid_vieja, kid_nueva = jwk_publica(vieja)["kid"], jwk_publica(nueva)["kid"]
    archivo = tmp_path / "nueva.jwks.json"
    archivo.write_text(json.dumps({"keys": [jwk_publica(nueva)]}))

    # 1. Se publica la nueva: el servidor acepta las dos; el cliente sigue firmando con la vieja
    assert claves("--anadir", str(archivo)) == [kid_vieja, kid_nueva]
    assert cliente_con(vieja).token(MAQUETADOR, MAQUETAR)
    # 2. El cliente se despliega con la nueva (GASTOS_BACKEND_CLAVE_OAUTH en SSM): funciona, y la vieja también
    #    (otros procesos que aún no se han reiniciado)
    assert cliente_con(nueva).token(MAQUETADOR, MAQUETAR) and cliente_con(vieja).token(MAQUETADOR, MAQUETAR)
    # 3. Se retira la vieja: con ella, ya no se entra; con la nueva, sí
    assert claves(f"--retirar={kid_vieja}") == [kid_nueva]
    with pytest.raises(Exception, match="401 invalid_client"):
        cliente_con(vieja).token(MAQUETADOR, MAQUETAR)
    assert cliente_con(nueva).token(MAQUETADOR, MAQUETAR)


def test_ni_la_ultima_ni_una_que_no_esta_ni_el_mismo_kid_dos_veces(tmp_path):
    clave = nueva_clave_de_servicio()
    registrar_backend(clave)
    with pytest.raises(CommandError, match="última clave"):
        claves(f"--retirar={jwk_publica(clave)['kid']}")
    with pytest.raises(CommandError, match="no tiene la clave"):
        claves("--retirar=otra")
    archivo = tmp_path / "la-misma.jwks.json"
    archivo.write_text(json.dumps({"keys": [jwk_publica(clave)]}))
    with pytest.raises(CommandError, match="JWKS no válido"):
        claves("--anadir", str(archivo))
    with pytest.raises(CommandError, match="ningún cliente"):
        call_command("claves_de_cliente", "no-existe")
```

Y el *runbook*:

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -107,6 +107,16 @@ Los ID tokens del *authorization server* van firmados con `OIDC_RSA_PRIVATE_KEY`
 
 Los access y refresh tokens no cambian: son opacos (no van firmados). **Si la clave se filtró**, ve directo al paso 3 con una clave nueva. Eso no anula la vieja al instante en todas partes: un cliente que guarda el JWKS en caché deja de aceptarla cuando vuelve a pedirlo (al ver un token con el `kid` nuevo o al caducar su caché). Hasta entonces, como mucho una hora (`max-age=3600`), aceptaría un ID token firmado con la clave filtrada; si no puedes asumirlo, reinicia tus propios clientes y avisa a los de terceros. `gastos-cli` no guarda el JWKS: lo pide en cada `login`.
 
+## Rotar la clave de gastos-backend (módulo 119, ejercicio 2)
+
+Django llama al maquetador y a estadísticas como el cliente `gastos-backend`, con `private_key_jwt`: firma sus aserciones con `GASTOS_BACKEND_CLAVE_OAUTH` (la privada, en SSM) y el *authorization server* guarda solo las públicas, varias a la vez (cada una con su `kid`). Para cambiarla sin que ninguna petición de token falle, en tres pasos:
+
+1. **Publicar la nueva.** `uv run python manage.py generar_clave_de_servicio --jwks nueva.jwks.json` (en tu máquina: la línea `GASTOS_BACKEND_CLAVE_OAUTH=…` que escribe, aparte) y, en el entorno, `docker compose exec web python manage.py claves_de_cliente gastos-backend --anadir nueva.jwks.json`. El servidor acepta las dos; Django sigue firmando con la vieja.
+2. **Firmar con la nueva.** `sops edit infra/secretos/produccion.env` (la nueva en `GASTOS_BACKEND_CLAVE_OAUTH`), `infra/aws/subir-secretos.sh produccion` y desplegar. Mientras los procesos se reinician, unos firman con la vieja y otros con la nueva: las dos valen.
+3. **Retirar la vieja**, cuando ya no quede ningún proceso con ella: `manage.py claves_de_cliente gastos-backend --retirar=<kid viejo>` (sin argumentos, lista los `kid`; el de cada clave, en la cabecera de sus aserciones). Con `=`: un `kid` puede empezar por `-`, y argparse lo tomaría por otra opción. No deja retirar la última.
+
+Los tokens ya emitidos no cambian: los firma el servidor (con la clave de OIDC), no el cliente. **Si la privada se filtró**, añade la nueva y retira la vieja en el acto (paso 3 justo después del 1, y despliega): mientras, quien la tenga podría pedir tokens de servicio (de 5 minutos).
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
```

**Con un secreto compartido** el AS guarda uno y el cliente manda uno: cambiarlo es cambiar los dos a la vez, y entre medias alguna petición falla (o se acepta temporalmente "cualquiera de los dos", que es reinventar esto mismo). Con claves públicas, el AS acepta varias a la vez y cada aserción dice con cuál se firmó (`kid`). **Los *tokens* ya emitidos no cambian**: los firma el AS con su clave, no el cliente con la suya.

### 3. La Lambda del 86b con *client credentials*

**El cliente, sin audiencia.** La Lambda llama a la API de Django, que valida *tokens* opacos en su base de datos (90), así que no pide `resource` y recibe un `gst_at_…`. El *port* y el *adapter* del §3 admiten `audiencia=None`:

```diff
diff --git a/backend/core/application/ports/i_token_de_servicio.py b/backend/core/application/ports/i_token_de_servicio.py
index a205f94..7186f59 100644
--- a/backend/core/application/ports/i_token_de_servicio.py
+++ b/backend/core/application/ports/i_token_de_servicio.py
@@ -10,9 +10,10 @@ class ITokenDeServicio(ABC):
     TokenDeServicioRechazadoException si el servidor de autorización dice que no (un error de configuración)."""
 
     @abstractmethod
-    def token(self, audiencia: str, scopes: frozenset[str]) -> str:
-        """Un token vigente para `audiencia` con `scopes`: el que se tiene si aún vale, o uno nuevo."""
+    def token(self, audiencia: str | None, scopes: frozenset[str]) -> str:
+        """Un token vigente para `audiencia` con `scopes`: el que se tiene si aún vale, o uno nuevo. Sin audiencia
+        (ejercicio 3 del 119), uno para la API de Django: opaco, como el de cualquier cliente sin audiencias."""
 
     @abstractmethod
-    def descartar(self, audiencia: str, scopes: frozenset[str], token: str) -> None:
+    def descartar(self, audiencia: str | None, scopes: frozenset[str], token: str) -> None:
         """El servicio ha dicho que `token` ya no vale (401 invalid_token): el siguiente token() pide otro."""
```

```diff
diff --git a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
--- a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
+++ b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
@@ -56,7 +56,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         self._transporte, self._reloj, self._azar = transporte, reloj, azar
         self._pid, self._guardados, self._cerrojos, self._cerrojo = None, {}, {}, threading.Lock()
 
-    def token(self, audiencia: str, scopes: frozenset[str]) -> str:
+    def token(self, audiencia: str | None, scopes: frozenset[str]) -> str:
         clave = (audiencia, frozenset(scopes))
         guardado = self._vigente(clave)
         if guardado is not None:
@@ -74,7 +74,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
             self._guardados[clave] = nuevo
             return nuevo.token
 
-    def descartar(self, audiencia: str, scopes: frozenset[str], token: str) -> None:
+    def descartar(self, audiencia: str | None, scopes: frozenset[str], token: str) -> None:
         clave = (audiencia, frozenset(scopes))
         with self._cerrojo_de(clave):
             guardado = self._guardados.get(clave)
@@ -111,14 +111,15 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         cabecera = {"typ": "client-authentication+jwt", "kid": self._kid}
         return jwt.encode(claims, self._clave, algorithm=self._alg, headers=cabecera)
 
-    def _pedir(self, audiencia: str, scopes: frozenset[str]) -> _Guardado:
+    def _pedir(self, audiencia: str | None, scopes: frozenset[str]) -> _Guardado:
         datos = {
             "grant_type": "client_credentials",
             "scope": " ".join(sorted(scopes)),
-            "resource": audiencia,  # RFC 8707: el servicio al que se va a llamar (el `aud` del token)
             "client_assertion_type": TIPO_ASERCION,
             "client_assertion": self._asercion(),
         }
+        if audiencia:  # RFC 8707: el servicio al que se va a llamar (el `aud` del token)
+            datos["resource"] = audiencia
         try:
             with httpx.Client(transport=self._transporte, timeout=self.timeout) as http:
                 respuesta = http.post(self.token_url, data=datos)
```

```diff
diff --git a/backend/core/infrastructure/identidad/auth_de_servicio.py b/backend/core/infrastructure/identidad/auth_de_servicio.py
index 26a6139..409a005 100644
--- a/backend/core/infrastructure/identidad/auth_de_servicio.py
+++ b/backend/core/infrastructure/identidad/auth_de_servicio.py
@@ -10,7 +10,7 @@ from core.application.ports.i_token_de_servicio import ITokenDeServicio
 
 
 class AuthDeServicio(httpx.Auth):
-    def __init__(self, tokens: ITokenDeServicio, audiencia: str, scopes: frozenset[str]):
+    def __init__(self, tokens: ITokenDeServicio, audiencia: str | None, scopes: frozenset[str]):
         self.tokens, self.audiencia, self.scopes = tokens, audiencia, frozenset(scopes)
 
     def auth_flow(self, request: httpx.Request):
```

**Los ajustes de la Lambda**: con `oauth`, lee de SSM su clave en vez del secreto compartido, y pide el *token* por la URL pública del AS (pasa por Vercel, como cualquier cliente de fuera):

```diff
diff --git a/backend/config/settings/lambda_.py b/backend/config/settings/lambda_.py
index 03bfb6c..850a2d7 100644
--- a/backend/config/settings/lambda_.py
+++ b/backend/config/settings/lambda_.py
@@ -23,5 +23,18 @@ CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"
 
 TICKETS_API_URL = env("TICKETS_API_URL", default="")  # el origen de la API: https://api.gastos.example.com
 SSM_PREFIJO = env("SSM_PREFIJO", default="")  # /gastos/produccion
+SECRETOS = ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"]
+if TICKETS_LAMBDA_AUTENTICACION == "oauth":  # noqa: F405 — ejercicio 3 del 119: su clave, no el secreto compartido
+    SECRETOS = ["IA_API_KEY", "TICKETS_LAMBDA_CLAVE_OAUTH"]
 if SSM_PREFIJO:  # en AWS. En los tests, los ponen ellos
-    globals().update(parametros_de_ssm(SSM_PREFIJO, ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"], region=AWS_REGION))  # noqa: F405
+    globals().update(parametros_de_ssm(SSM_PREFIJO, SECRETOS, region=AWS_REGION))  # noqa: F405
+# Ejercicio 3 del 119: la Lambda como cliente de servicio (tickets-lambda). El token, del authorization server por su
+# URL pública (OAUTH_ISSUER: pasa por Vercel, como cualquier cliente de fuera); la API, directa (Caddy: /api/v1/interno)
+CLIENTE_DE_SERVICIO = {
+    "client_id": env("TICKETS_LAMBDA_CLIENT_ID", default="tickets-lambda"),
+    "clave": globals().get(
+        "TICKETS_LAMBDA_CLAVE_OAUTH", env.str("TICKETS_LAMBDA_CLAVE_OAUTH", multiline=True, default="")
+    ),
+    "emisor": OAUTH_ISSUER,  # noqa: F405
+    "token_url": f"{OAUTH_ISSUER}/token/",  # noqa: F405
+}
```

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -51,6 +51,9 @@ GROQ_API_KEY=
 ANTHROPIC_API_KEY=
 # Módulo 86b: lo comparten la API y la Lambda de los tickets (firma de sus peticiones). openssl rand -hex 32
 TICKETS_LAMBDA_SECRETO=
+# Ejercicio 3 del 119 (TICKETS_LAMBDA_AUTENTICACION=oauth en la Lambda): su clave privada (private_key_jwt) en vez del
+# secreto compartido. generar_clave_de_servicio; la pública, con crear_cliente_oauth tickets-lambda --jwks
+# TICKETS_LAMBDA_CLAVE_OAUTH=
 # Módulo 104: los servidores MCP de otros, con SU token: [{"nombre", "url", "token", "aprobadas": {tool: huella}}]
 ASISTENTE_MCP_SERVIDORES=[]
 
```

**El *adapter* de la Lambda y su *container***: con `auth`, el *token* en vez de la firma:

```diff
diff --git a/backend/tickets/infrastructure/remoto/api_de_tickets_http.py b/backend/tickets/infrastructure/remoto/api_de_tickets_http.py
index d1057f9..4d5e81a 100644
--- a/backend/tickets/infrastructure/remoto/api_de_tickets_http.py
+++ b/backend/tickets/infrastructure/remoto/api_de_tickets_http.py
@@ -1,4 +1,5 @@
-# tickets/infrastructure/remoto/api_de_tickets_http.py — IApiDeTickets por HTTP, firmado (módulo 86b)
+# tickets/infrastructure/remoto/api_de_tickets_http.py — IApiDeTickets por HTTP, firmado (módulo 86b); o, en el
+# ejercicio 3 del 119, con un token de client credentials (la Lambda, cliente tickets-lambda, con private_key_jwt)
 import json
 
 import httpx
@@ -15,14 +16,20 @@ class ApiDeTicketsHttp(IApiDeTickets):
     """La Lambda habla con la API como un webhook: cada petición, firmada (HMAC) con un secreto que comparten. Los
     4xx y 5xx se propagan (raise_for_status): el mensaje se marca como fallido y SQS lo vuelve a entregar."""
 
-    def __init__(self, *, origen: str, secreto: str, cliente: httpx.Client | None = None):
-        self.origen, self.secreto = origen.rstrip("/"), secreto
+    def __init__(
+        self, *, origen: str, secreto: str = "", auth: httpx.Auth | None = None, cliente: httpx.Client | None = None
+    ):
+        self.origen, self.secreto, self.auth = origen.rstrip("/"), secreto, auth
         self.http = cliente or httpx.Client(timeout=TIEMPO)
 
     def _post(self, ruta: str, cuerpo: dict) -> httpx.Response:
         datos = json.dumps(cuerpo, separators=(",", ":")).encode()
-        firma = cabeceras(self.secreto, "POST", ruta, datos)
-        r = self.http.post(self.origen + ruta, content=datos, headers={"Content-Type": "application/json", **firma})
+        # Ejercicio 3 del 119: con `auth` (AuthDeServicio), el token en vez de la firma
+        firma = {} if self.auth is not None else cabeceras(self.secreto, "POST", ruta, datos)
+        cabeceras_ = {"Content-Type": "application/json", **firma}
+        r = self.http.post(
+            self.origen + ruta, content=datos, headers=cabeceras_, auth=self.auth or httpx.USE_CLIENT_DEFAULT
+        )
         r.raise_for_status()
         return r
 
```

```diff
diff --git a/backend/tickets/infrastructure/container.py b/backend/tickets/infrastructure/container.py
index 413dfe9..710a3b5 100644
--- a/backend/tickets/infrastructure/container.py
+++ b/backend/tickets/infrastructure/container.py
@@ -162,6 +162,12 @@ def entregar_lectura() -> IEntregarLecturaUseCase:
 
 # …y lo que corre en la Lambda: sin base de datos, habla con la app por la API
 def api_de_tickets() -> IApiDeTickets:
+    if settings.TICKETS_LAMBDA_AUTENTICACION == "oauth":  # ejercicio 3 del 119: client credentials + private_key_jwt
+        from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
+        from core.infrastructure.identidad.fabrica import tokens_de_servicio
+
+        auth = AuthDeServicio(tokens_de_servicio(), None, frozenset({"tickets:leer"}))  # sin audiencia: la API
+        return ApiDeTicketsHttp(origen=settings.TICKETS_API_URL, auth=auth)
     return ApiDeTicketsHttp(origen=settings.TICKETS_API_URL, secreto=settings.TICKETS_LAMBDA_SECRETO)
 
 
```

**Las vistas de la API** aceptan la firma o el *token* (con el *scope* `tickets:leer` y de un cliente de servicio):

```diff
diff --git a/backend/tickets/infrastructure/api/v1/views/lectura_remota_views.py b/backend/tickets/infrastructure/api/v1/views/lectura_remota_views.py
index 4724f81..345cf44 100644
--- a/backend/tickets/infrastructure/api/v1/views/lectura_remota_views.py
+++ b/backend/tickets/infrastructure/api/v1/views/lectura_remota_views.py
@@ -3,10 +3,13 @@
 permisos sobre la base de datos ni sobre S3: todo lo que necesita se lo da esta API, y lo que lee se lo devuelve."""
 
 from rest_framework import status
+from rest_framework.permissions import BasePermission
 from rest_framework.response import Response
 from rest_framework.views import APIView
 
 from core.infrastructure.api.permissions.peticion_firmada import PeticionFirmada
+from oauth.infrastructure.api.authentication.autenticacion_oauth import AutenticacionOAuth
+from oauth.infrastructure.api.permissions.es_servicio import EsServicio
 from tickets.application.entregar_lectura_use_case.dtos.entregar_lectura_input_dto import EntregarLecturaInputDTO
 from tickets.application.reclamar_para_leer_use_case.dtos.reclamar_para_leer_input_dto import ReclamarParaLeerInputDTO
 from tickets.domain.exceptions.ticket_no_encontrado_exception import TicketNoEncontradoException
@@ -15,9 +18,24 @@ from tickets.infrastructure.api.v1.serializers.entregar_lectura_serializer impor
 from tickets.infrastructure.ia.extractor_ia import a_datos
 
 
+class TokenDeLaLambda(BasePermission):
+    """Ejercicio 3 del 119: en vez de la firma, un token de client credentials (opaco, de la API) con `tickets:leer`.
+    Lo pide la Lambda con private_key_jwt: el servidor guarda su clave pública, no un secreto compartido."""
+
+    def has_permission(self, request, view):
+        return EsServicio().has_permission(request, view) and request.auth.permite("tickets:leer")
+
+
 class _DeLaLambda(APIView):
-    authentication_classes: list = []  # ni sesión ni JWT (ni CSRF, que va con la sesión): la firma
-    permission_classes = [PeticionFirmada]
+    # Ni sesión ni el JWT de la SPA (ni CSRF, que va con la sesión): la firma o (ejercicio 3 del 119) un token de
+    # servicio de la API (AutenticacionOAuth: sin Authorization, no hace nada y decide la firma)
+    authentication_classes = [AutenticacionOAuth]
+    permission_classes = [PeticionFirmada | TokenDeLaLambda]
+
+    def get_authenticate_header(self, request):
+        # Sin Authorization (la Lambda con firma), un 403 como siempre; con un Bearer que no vale, el 401 del RFC 6750
+        return super().get_authenticate_header(request) if request.headers.get("Authorization") else None
+
     secreto_ajuste = "TICKETS_LAMBDA_SECRETO"
     throttle_classes: list = []  # la limita maximum_concurrency del event source mapping (tickets.tf), no un usuario
     schema = None  # fuera del OpenAPI público
```

- **`PeticionFirmada | TokenDeLaLambda`**: DRF combina *permissions* con `|`.
- **`get_authenticate_header`**: DRF responde 401 (y no 403) cuando el primer autenticador tiene cabecera `WWW-Authenticate`. Sin `Authorization` (la Lambda con firma), un 403 como en el 86b; con un `Bearer` que no vale, el 401 de RFC 6750.

Los tests: el camino entero con *token*, el *container*, un *token* de otro servicio, la firma que sigue valiendo, el 401 frente al 403 y **qué protege cada uno**:

```python
# backend/tickets/tests/infrastructure/api/v1/test_lectura_remota_con_token.py
"""Ejercicio 3 del 119: la Lambda de los tickets con client credentials y private_key_jwt en vez de la firma HMAC.
El mismo viaje de punta a punta que test_lectura_remota.py, con el token; y lo que cada uno protege."""

import base64
import json

import httpx
import pytest
from django.core.files.storage import default_storage
from django.test import Client

from core.infrastructure.identidad import fabrica
from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
from core.infrastructure.identidad.claves_de_servicio import jwk_publica, nueva_clave_de_servicio
from core.infrastructure.security.firma_de_peticiones import cabeceras
from finanzas.models import Movimiento
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.tests.infrastructure.flujo import registrar
from tickets.infrastructure import container
from tickets.infrastructure.lambda_ import handler
from tickets.infrastructure.remoto.api_de_tickets_http import ApiDeTicketsHttp
from tickets.models import Ticket
from tickets.tests.conftest import URL_IA, datos_ia, respuesta_ia
from tickets.tests.infrastructure.api.v1.test_api import escenario, subir  # noqa: F401 (fixtures)
from tickets.tests.infrastructure.api.v1.test_lectura_remota import SECRETO, _recibir, cola  # noqa: F401

pytestmark = pytest.mark.django_db
LEER = frozenset({"tickets:leer"})


def a_django(capturar):
    """Un transporte de httpx que entrega a las vistas de Django de verdad (sin red), con la cabecera Authorization."""
    django = Client()

    def responder(peticion: httpx.Request) -> httpx.Response:
        if peticion.url.path.startswith("/media/"):
            return httpx.Response(200, content=default_storage.open(peticion.url.path.removeprefix("/media/")).read())
        cabeceras_ = {
            k: v for k, v in peticion.headers.items() if k.lower() in ("authorization", "x-firma", "x-firma-momento")
        }
        with capturar(execute=True):
            r = django.generic(
                peticion.method, peticion.url.raw_path.decode(), peticion.content,
                content_type=peticion.headers.get("content-type", ""), headers=cabeceras_,
            )  # fmt: skip
        return httpx.Response(r.status_code, content=r.content, headers=dict(r.items()))

    return httpx.MockTransport(responder)


@pytest.fixture
def tickets_lambda(settings, monkeypatch, django_capture_on_commit_callbacks):
    """La Lambda como el cliente tickets-lambda: su clave (la pública, registrada), el token de la API y las vistas."""
    clave = nueva_clave_de_servicio()
    registrar(
        "tickets-lambda",
        tipo=TipoCliente.SERVICIO,
        scopes="tickets:leer",
        redirect_uris=(),
        jwks={"keys": [jwk_publica(clave)]},
    )  # fmt: skip — sin audiencias: su token es opaco, para la API de Django
    settings.TICKETS_LAMBDA_AUTENTICACION = "oauth"
    settings.CLIENTE_DE_SERVICIO = settings.CLIENTE_DE_SERVICIO | {"client_id": "tickets-lambda", "clave": clave}
    transporte = a_django(django_capture_on_commit_callbacks)
    monkeypatch.setattr(fabrica, "TRANSPORTE", transporte)  # el token endpoint
    http = httpx.Client(base_url="https://api.test", transport=transporte)  # las vistas
    api = ApiDeTicketsHttp(
        origen="https://api.test", auth=AuthDeServicio(fabrica.tokens_de_servicio(), None, LEER), cliente=http
    )
    monkeypatch.setattr(handler.container, "api_de_tickets", lambda: api)
    return api


def test_de_la_subida_a_la_lambda_y_vuelta_con_un_token(escenario, subir, cola, tickets_lambda, respx_mock, settings):  # noqa: F811
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    ticket_id = subir(hogar, roles["miembro"], cuenta).json()["id"]

    assert handler.manejar(_recibir(cola, settings.TICKETS_SQS_URL)) == {"batchItemFailures": []}

    assert Ticket.objects.get(pk=ticket_id).estado == Ticket.Estado.PROCESADO
    assert Movimiento.objects.filter(hogar=hogar).count() == 1
    token = fabrica.tokens_de_servicio().token(None, LEER)
    assert token.startswith("gst_at_")  # sin audiencia: el opaco de la API, que Django busca en su base de datos


def test_el_container_de_la_lambda_elige_el_token(settings, tickets_lambda):
    api = container.api_de_tickets()
    assert api.auth is not None and api.auth.audiencia is None and api.auth.scopes == LEER


def test_un_token_de_otro_servicio_no_entra(cola):  # noqa: F811
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    basic = base64.b64encode(f"monitor:{monitor.client_secret}".encode()).decode()
    datos = {"grant_type": "client_credentials", "scope": "operaciones:leer"}
    token = Client().post("/api/oauth/token/", datos, HTTP_AUTHORIZATION=f"Basic {basic}").json()["access_token"]
    r = Client().post(
        "/api/v1/interno/tickets/1/reclamar/", {}, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}"
    )
    assert r.status_code == 403  # un servicio, pero sin tickets:leer


def test_lo_que_protege_cada_uno_la_firma_cubre_el_cuerpo_y_el_token_no(cola, tickets_lambda):  # noqa: F811
    """La firma HMAC cubre el método, la ruta y el CUERPO: cambiar un byte la rompe. Un bearer token no firma nada:
    quien lo tenga (5-10 minutos) manda lo que quiera a lo que su scope permita. El token da a cambio identidad por
    cliente, scopes, caducidad corta, revocación y rotación sin coordinar los dos lados (y el servidor no guarda un
    secreto de la Lambda). Lo que protege el cuerpo en el camino es TLS; si hace falta integridad de extremo a
    extremo (un mensaje que se guarda o se reenvía), se firman los dos: token para quién, firma para qué."""
    ruta = "/api/v1/interno/tickets/999/entregar/"
    firmado = json.dumps({"texto": "original", "ilegible": "borroso", "fallo": ""}).encode()
    cambiado = json.dumps({"texto": "cambiado", "ilegible": "otra cosa", "fallo": ""}).encode()
    firma = cabeceras(SECRETO, "POST", ruta, firmado)
    assert Client().post(ruta, cambiado, content_type="application/json", headers=firma).status_code == 403

    token = fabrica.tokens_de_servicio().token(None, LEER)
    r = Client().post(ruta, cambiado, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert r.status_code == 200 and r.json() == {"estado": "omitido"}  # el cuerpo que sea: el token no lo cubre


def test_la_firma_sigue_valiendo(cola):  # noqa: F811
    ruta = "/api/v1/interno/tickets/1/reclamar/"
    assert Client().post(
        ruta, b"{}", content_type="application/json", headers=cabeceras(SECRETO, "POST", ruta, b"{}")
    ).status_code in (200, 204, 404)


def test_un_bearer_que_no_vale_es_401_y_sin_nada_403_como_en_el_86b(cola):  # noqa: F811
    ruta = "/api/v1/interno/tickets/1/reclamar/"
    r = Client().post(ruta, {}, content_type="application/json", HTTP_AUTHORIZATION="Bearer gst_at_inventado")
    assert r.status_code == 401 and "invalid_token" in r["WWW-Authenticate"]
    assert Client().post(ruta, {}, content_type="application/json").status_code == 403
```

| | Firma HMAC (86b) | *Client credentials* + `private_key_jwt` |
|---|---|---|
| Qué guarda la API | El secreto (el mismo que la Lambda: simétrico) | Nada de la Lambda: el AS guarda su clave pública |
| Qué viaja | Una firma de momento, método, ruta **y cuerpo** | Un *token* que dice quién es y qué puede hacer |
| Si alguien cambia el cuerpo por el camino | La firma no cuadra: rechazada | **Pasa**: el *token* no cubre el cuerpo (eso lo da TLS) |
| Caducidad | Ventana de 300 s por petición | *Token* de 10 min (opaco: revocable al momento) |
| Rotación | Los dos lados a la vez | Sin cortes (ejercicio 2) |
| Quién decide los permisos | Nadie: o firma o no | El AS, con *scopes* |

Son complementarios: el *token* da **identidad y permisos**; la firma, **integridad del mensaje**. Por eso los *webhooks* (Stripe, GitHub) firman: el cuerpo es lo que importa y no hay un AS de por medio.

> ⚠️ **Lo de AWS queda para el despliegue.** El código y sus tests están; faltan tres pasos que no se hacen desde el repositorio: el parámetro `TICKETS_LAMBDA_CLAVE_OAUTH` en SSM (con `generar_clave_de_servicio`, como la de `gastos-backend`), la variable `TICKETS_LAMBDA_AUTENTICACION=oauth` en el Terraform de la Lambda (86b) y el registro del cliente `tickets-lambda` en el AS de cada entorno (`crear_cliente_oauth "Lambda de tickets" --tipo servicio --client-id tickets-lambda --scopes tickets:leer --jwks …`). Hasta entonces, la Lambda sigue con HMAC (`hmac` es el valor por defecto).

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How do your services authenticate to each other?" (¿Cómo se autentican tus servicios entre sí?)</summary>

**In English:** With OAuth 2.0 client credentials. Each service is a client of the authorization server and authenticates with `private_key_jwt`: it signs a short-lived assertion with its own private key, with the authorization server's issuer as the audience and a single-use `jti`, so the server only stores the public key. It gets back a JWT access token, RFC 9068, with `typ: at+jwt`, one audience per target service requested with the `resource` parameter, the scopes it needs and a five-minute lifetime. The caller caches it per process and refreshes it at about 80 % of its lifetime with jitter and single flight. The target validates it locally against the JWKS: signature with an allow-listed algorithm, `typ`, issuer, audience, expiry and the scope for that endpoint, returning 401 `invalid_token`, 403 `insufficient_scope` or 503 if it can't fetch the keys. On top of that, the network still limits who can reach each service, and the next layer is encrypting the channel and giving it its own identity. For high-risk operations the service also introspects the token so revocation is immediate.

**En castellano:** lo que más suma es enumerar las comprobaciones del receptor (sobre todo `typ` y `aud`) y decir por qué `private_key_jwt` y no un secreto. Y saber decir qué no resuelve: el canal, que en Gastos llega en el 120.
</details>

<details>
<summary>"What's the difference between an ID token and an access token? Can an API accept an ID token?" (¿Diferencia entre ID token y access token? ¿Puede una API aceptar un ID token?)</summary>

**In English:** An ID token is for the client that started the login: it tells the client who the user is, its audience is the client's own ID, and it carries no scopes. An access token is for the API: it says what the bearer is allowed to do there. An API must not accept an ID token. When both are JWTs signed by the same key, an API that only checks signature, issuer, audience and expiry can be fooled by an ID token whose audience happens to match: that's token confusion. RFC 9068 prevents it by requiring `typ: at+jwt` in access tokens and requiring resource servers to check it.

**En castellano:** el Pruébalo del §0 es el ejemplo perfecto: quitar una línea (la de `typ`) y el ID token pasa.
</details>

<details>
<summary>"Why does a service token carry an <code>aud</code> claim? Why one audience per token?" (¿Para qué el <code>aud</code>? ¿Por qué una audiencia por <i>token</i>?)</summary>

**In English:** The audience says which service the token is for, and each service rejects tokens whose audience isn't its own. Without it, a token issued for one service would work against every service that trusts the same issuer, so a compromised or malicious service could replay the tokens it receives against others. One audience per token keeps that blast radius to a single service; if a caller needs two services, it asks for two tokens. The client requests the audience with the `resource` parameter from RFC 8707, and the authorization server only issues it if that client is registered for that resource and those scopes.

**En castellano:** el contraejemplo del propio proyecto: el JWT de la SPA lleva dos audiencias, y por eso vale en las dos APIs. Para personas es una decisión aceptable; para servicios, no.
</details>

<details>
<summary>"Local JWT validation with JWKS or token introspection: when would you use each?" (¿Validación local con JWKS o introspección?)</summary>

**In English:** Local validation is the default: no call to the authorization server per request, so it's fast and the authorization server isn't a single point of failure; the keys are cached and refreshed when an unknown key ID shows up. The trade-off is revocation: a JWT is valid until it expires, which is why service tokens live five minutes. Introspection, RFC 7662, asks the authorization server on every request whether the token is still active, so revocation is immediate, but it costs a round trip and makes the authorization server a synchronous dependency. I use it on top of local validation only for high-risk operations, like deleting data or moving money, and those fail closed if the authorization server doesn't answer. I'd also restrict who may call the introspection endpoint, because the response reveals who the token belongs to.

**En castellano:** "las dos, cada una donde toca" es mejor respuesta que elegir una. Y el detalle de *fail closed* demuestra que se ha pensado en el fallo.
</details>

<details>
<summary>"Why <code>private_key_jwt</code> instead of a client secret?" (¿Por qué <code>private_key_jwt</code> y no un secreto?)</summary>

**In English:** With a client secret, the same secret is sent on every token request and exists in two places, so whoever intercepts or leaks it can impersonate the client until it's rotated, and rotation has to be coordinated on both sides. With `private_key_jwt` the client signs a JWT assertion with its private key, and the authorization server only stores the public key, so a database leak on the server side gives nothing to sign with. The assertion lives under a minute, its audience is the server's issuer, so it can't be replayed at another server, and its `jti` is single-use. And rotation has no downtime: register the new public key, switch the client, retire the old one.

**En castellano:** el matiz del RFC 10070 (`aud` = *issuer*, no la URL del *endpoint*, por la *audience injection*) es de nivel alto: pocos lo saben.
</details>

<details>
<summary>"How do you rotate signing keys without downtime?" (¿Cómo rotas claves sin cortes?)</summary>

**In English:** The trick is that verifiers accept several keys at once, each with its key ID. For the authorization server's own key, I publish the new public key in the JWKS first, wait for caches to pick it up, then start signing with the new key, and only remove the old public key after every token signed with it has expired. Verifiers refresh their cached JWKS when they see an unknown key ID, rate-limited so fake key IDs can't flood the server. For a client's `private_key_jwt` key it's the same in the other direction: add the new public key to the client's registration, deploy the client signing with it, then retire the old one. If a key leaked, you compress the steps and accept that caches may take a few minutes.

**En castellano:** "publicar antes de firmar, retirar después de caducar" es la frase. En Gastos: la clave del AS (90) y la de `gastos-backend` (ejercicio 2).
</details>

<details>
<summary>"How should a client cache and refresh service tokens?" (¿Cómo debe un cliente guardar y renovar sus <i>tokens</i>?)</summary>

**In English:** Cache per process, keyed by audience and scopes, and refresh before expiry, around 80 % of the lifetime, minus some random jitter so processes that started together don't all refresh at the same second. Use single flight, one lock per key, so ten concurrent requests trigger one token request. If the authorization server is down but the cached token is still valid, keep using it. On a 401 `invalid_token` from the target, drop the token and retry once with a fresh one, never in a loop, and never retry a 403. And reset the cache after a fork, because locks copied into a child process can stay locked forever.

**En castellano:** cada detalle (80 %, *jitter*, *single flight*, *stale*, "una vez", *fork*) responde a un fallo concreto. Saber cuál es lo que convence.
</details>

<details>
<summary>"What does a circuit breaker do, and how is it different from retries?" (¿Qué hace un <i>circuit breaker</i> y en qué se diferencia de los reintentos?)</summary>

**In English:** Retries handle a single failed call that might succeed if repeated. A circuit breaker looks across calls: after a number of consecutive failures to a destination it opens and fails fast for a cooldown period, without calling at all, then lets a trial call through to decide whether to close. It protects both sides: the caller stops wasting time and threads waiting for timeouts, and the struggling service gets breathing room instead of a retry storm. Two details matter: only failures that mean "the service isn't there" should count, timeouts, connection errors, 503s, not a 4xx caused by our own request; and it should be per destination. In my project the monthly report calls the statistics service with three retries inside the breaker, so one report counts as one failure, and when it's open the report goes out without that section.

**En castellano:** la diferencia en una frase: el reintento mira **una** llamada; el *breaker*, **muchas**. Y siempre ligado a qué hace el que llama cuando está abierto (aquí, degradar).
</details>

<details>
<summary>"Which errors do you retry, and how?" (¿Qué errores reintentas, y cómo?)</summary>

**In English:** Only transient ones, where trying again can give a different answer: connection errors, timeouts, and 502, 503, 504, or in gRPC `UNAVAILABLE`. Not 4xx, because the same request gets the same answer, and not a generic 500, which usually means a bug on the other side. A 401 `invalid_token` is a special case: retry once with a new token. Retries need a cap, a total time budget, and exponential backoff with jitter; I use full jitter, a random wait between zero and the exponential maximum, so clients don't retry in lockstep. And the operation must be safe to repeat: GETs are, writes need idempotency keys.

**En castellano:** mencionar la idempotencia de lo que se reintenta y el presupuesto de tiempo es lo que separa una respuesta buena de una correcta.
</details>

<details>
<summary>"What is consumer-driven contract testing?" (¿Qué es el <i>consumer-driven contract testing</i>?)</summary>

**In English:** The consumer of an API writes down, as an executable contract, the requests it makes and the parts of the response it actually relies on, using matchers for shapes and types rather than exact values. With Pact, the consumer's test runs its real client against a mock server built from those interactions, and produces a contract file. The provider then verifies that file against its real API, with provider states to set up the data each interaction expects. The point is that the provider learns, before deploying, whether a change breaks any real consumer, and it stays free to change anything no consumer uses. It complements schema checks like OpenAPI or `buf breaking`, which only compare the provider's schema with its previous version. In a company you'd publish contracts to a Pact Broker and gate deployments with `can-i-deploy`.

**En castellano:** el ejemplo del módulo: renombrar `dia_de_mas_gasto` pasa la validación del esquema del proveedor y pone Pact en rojo; añadir un campo, no.
</details>

<details>
<summary>"What's a trusted subsystem, and what's the risk?" (¿Qué es un <i>trusted subsystem</i> y qué riesgo tiene?)</summary>

**In English:** It's when a service calls another with its own identity and the downstream service trusts it to only ask for what's legitimate, instead of re-checking an end user's permissions. It's the right model when there's no user, like a nightly job generating reports. The risk is the confused deputy: a bug or a compromise in the caller gives access to any data the trusted identity can reach. You mitigate it with a narrow scope only that client has, internal-only endpoints, and an audit log of every call with the client ID and token ID. When there is a user in the request, the better pattern is token exchange, so the downstream service sees both the user and the acting service.

**En castellano:** decir el riesgo por su nombre (*confused deputy*) y lo que lo mitiga. El *token exchange* se nombra como alternativa (en Gastos, el 123).
</details>

<details>
<summary>"A dependency is down. Should the whole request fail?" (Una dependencia está caída: ¿falla toda la petición?)</summary>

**In English:** Not if the dependency is secondary. Graceful degradation means deciding up front what's essential and what isn't: the monthly report is essential, the statistics section isn't. So the call has a short timeout, limited retries and a circuit breaker, and if it still fails the report is generated without that section and with a note telling the reader it wasn't available, plus a warning in the logs. What must not happen is a silent omission or a fake value like zeros, which the reader would take as real.

**En castellano:** la nota en el PDF es la parte que más se olvida: degradar no es esconder.
</details>
