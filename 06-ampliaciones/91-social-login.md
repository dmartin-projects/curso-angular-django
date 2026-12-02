# 91 · Ampliación: *social login* con Google, GitHub y Apple: Gastos como cliente OpenID Connect

> **Objetivo:** el otro lado del módulo 90. Allí Gastos era el ***authorization server*** y `gastos-cli` el cliente; aquí Gastos es el **cliente** (la ***Relying Party***) de Google, GitHub y Apple: «Continuar con Google» en el *login*. Lo montamos **a mano con Authlib** dentro de la arquitectura hexagonal, con el **patrón BFF**: Django hace la ida y la vuelta (`state`, `nonce`, PKCE), canjea el *code* con su secreto y valida el ID token; los *tokens* del proveedor **nunca llegan al navegador**, y la SPA termina con **los mismos *tokens* que con la contraseña**. Tres proveedores, tres protocolos distintos: Google (OIDC completo), GitHub (OAuth 2.0 **sin** ID token: se pregunta a su API) y Apple (vuelta por **POST** y un *client secret* que es un JWT firmado). Y lo que separa un *social login* de juguete de uno de verdad: la **vinculación de cuentas** sin *account takeover*, no quedarse nunca sin forma de entrar, las *redirect URIs* por entorno (y las *previews* de Vercel) y un test que falla si se quita cada defensa.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 90 y no toca el proyecto base. El código de referencia está en los *commits* `91` y `91 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el segundo de la serie de autenticación: el **90** hizo de Gastos un *authorization server*; el **92** añade MFA, *passkeys* y sesiones, y engancha el segundo factor en el sitio que este módulo deja preparado (§11.2).
>
> **Módulos que se aplican:** 26 (django.tasks, en los ejercicios), 29 (CSRF y *cookies*), 35 (JWT con simplejwt: *access* en memoria, *refresh* en *cookie* `HttpOnly`), 38 (OpenAPI), 80 (el *login* de la SPA y su *interceptor*), 82 (Playwright), 86 (Vercel, *previews*, secretos con SOPS), 87-88 (arquitectura hexagonal) y, sobre todo, **90**: la teoría de OAuth y OIDC (90 §2 los flujos; 90 §3 `state`, PKCE, `nonce` y el ID token; 90 §4 ataques; 90 §5 BFF) se da por sabida y aquí se aplica desde el lado del cliente.
>
> **Documentación oficial:** [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html) · [RFC 9700: *Security BCP*](https://www.rfc-editor.org/rfc/rfc9700) · [RFC 9207: el parámetro `iss`](https://www.rfc-editor.org/rfc/rfc9207) · [RFC 10017: OAuth para aplicaciones de navegador](https://www.rfc-editor.org/rfc/rfc10017) · [Google: OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect) · [Google: la audiencia de la app (*Testing* y *In production*)](https://support.google.com/cloud/answer/15549945) · [GitHub: autorizar OAuth apps](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps) · [GitHub: GitHub Apps y OAuth apps](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps) · [GitHub: *discovery endpoints*](https://docs.github.com/en/apps/github-authentication-discovery-endpoints) · [GitHub: `/user/emails`](https://docs.github.com/en/rest/users/emails) · [GitHub: PKCE (julio de 2025)](https://github.blog/changelog/2025-07-14-pkce-support-for-oauth-and-github-app-authentication/) · [Apple: configurar Sign in with Apple](https://developer.apple.com/documentation/signinwithapple/configuring-your-environment-for-sign-in-with-apple) · [Apple: la petición de autorización](https://developer.apple.com/documentation/signinwithapple/incorporating-sign-in-with-apple-into-other-platforms) · [Apple: el ID token](https://developer.apple.com/documentation/SigninwithAppleJS/AuthorizationI/id_token) · [Apple: validar *tokens*](https://developer.apple.com/documentation/signinwithapplerestapi/generate-and-validate-tokens) · [Apple: el *client secret*](https://developer.apple.com/documentation/accountorganizationaldatasharing/creating-a-client-secret) · [Authlib](https://docs.authlib.org/en/latest/) · [joserfc](https://jose.authlib.org/en/) · [mock-oauth2-server](https://github.com/navikt/mock-oauth2-server) · [respx](https://lundberg.github.io/respx/) · [django-allauth](https://docs.allauth.org/en/latest/)
>
> **Versiones (comprobadas en octubre de 2026):** Authlib 1.9.1 (con joserfc 1.7.7), httpx 0.28.1 y respx 0.23.1 (los del proyecto), `ghcr.io/navikt/mock-oauth2-server:6.1.2`, Django 6.1, DRF 3.18 y simplejwt 5.5. Para comparar: django-allauth 65.20.1.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: qué cambia cuando Gastos es el cliente y no el servidor, por qué los *tokens* de Google no deben llegar al navegador y por qué "buscar la cuenta por el email" es la forma más corta de regalar cuentas.

### El problema, con un ejemplo que ya conoces

Ana quiere entrar en Gastos con su cuenta de Google, sin otra contraseña más. Parece poco: un botón, una redirección y "ya sé quién es". Lo ingenuo falla en cuatro sitios:

1. **La SPA hace el flujo ella sola** (un *public client* en el navegador) y luego le pasa a Django lo que le dé Google. Los *tokens* de Google quedan al alcance de cualquier XSS, la SPA no puede guardar un secreto, y Django tiene que fiarse de algo que le llega del navegador.
2. **"El ID token dice que es ana@gmail.com: busco esa cuenta y entra."** Si un proveedor deja poner un email sin verificarlo (GitHub deja añadir uno a tu cuenta; un administrador de Microsoft Entra pone el que quiera a sus usuarios), quien lo ponga entra en la cuenta de Ana. Es el *account takeover* más repetido del *social login*.
3. **Validar el ID token "a medias".** Un ID token de Google firmado de verdad, pero emitido para **otra** aplicación (la de recetas en la que Ana también entró con Google), pasa como bueno si no se comprueba su `aud`. Y uno de **otra** autenticación, si no se comprueba el `nonce`.
4. **Los detalles de cada proveedor.** GitHub no da ID token. Apple vuelve con un POST desde su dominio (y las *cookies* `SameSite=Lax` no viajan en un POST de otro sitio), su "secreto" es un JWT que firmas tú y el nombre solo llega la primera vez. Y las *previews* de Vercel tienen una URL nueva en cada *pull request*, que no se puede registrar en ningún proveedor.

Lo que resuelve cada cosa, en este módulo: el **patrón BFF** (*Backend for Frontend*: Django es el cliente y el navegador solo transporta un *code*), la **identidad por (proveedor, `sub`)** con una política de vinculación explícita, la **validación completa del ID token** (con lo que Authlib valida y lo que no si no se lo pides), un *adapter* por proveedor detrás de un *port*, y **un único sitio** donde se abre la sesión de la SPA, entre como se entre.

### La idea en una imagen

![El social login con el patrón BFF: la SPA navega a /entrar, Django guarda state, nonce y verifier y redirige a Google; Google devuelve un code a /vuelta; Django canjea el code con su secreto, valida el ID token, busca la cuenta por (google, sub), abre la sesión de siempre y redirige a la SPA, que pide su access token con el refresh](img/91-bff.svg)

- **Gastos es aquí la *Relying Party*** (el cliente OIDC); Google es el *OpenID Provider*. Los roles del módulo 90 §1.1, con Gastos en la otra silla.
- **Django es un *confidential client***: canjea el *code* con su `client_secret`, desde el servidor (el *back channel*). Por el navegador solo viajan la ida (`state`, `nonce`, `code_challenge`) y la vuelta (`code`, `state`).
- **Los *tokens* de Google no salen de Django**: sirven para saber quién es la persona y se descartan. Lo que recibe el navegador es lo de siempre: la *cookie* `refresh` (`HttpOnly`) y, al pedirlo, un *access token* de 10 minutos. La SPA no sabe que Ana ha entrado con Google.
- **La cuenta se busca por (proveedor, `sub`)**, nunca por el email. El email solo sirve para **crear** una cuenta nueva, y solo si el proveedor lo ha verificado.

Es la **recepción de un edificio de oficinas**. Enseñas el DNI (el ID token, emitido por otro: la Policía, Google); el recepcionista comprueba que es auténtico, que es tuyo y que no es una fotocopia de ayer (firma, `aud`, `exp`, `nonce`) y te da **la tarjeta del edificio** (los *tokens* de Gastos). Tu DNI no se queda en el edificio, y con la tarjeta no puedes ir a ninguna otra parte. Y el recepcionista te busca en su lista por el **número** del DNI, no por el nombre: dos personas pueden llamarse igual.

| | Módulo 90: Gastos como ***authorization server*** | Módulo 91: Gastos como **cliente** (*Relying Party*) |
|---|---|---|
| Quién autentica a la persona | Gastos (su contraseña, en sus páginas) | Google, GitHub o Apple (en las suyas) |
| Quién emite el ID token | Gastos (RS256, su JWKS) | El proveedor; Gastos lo **valida** con el JWKS del proveedor |
| El cliente | `gastos-cli` (*public client*, PKCE) | Django (*confidential client*: secreto + PKCE si el proveedor lo admite) |
| Qué recibe la aplicación | *Tokens* de Gastos con *scopes* | La identidad de la persona; luego, los *tokens* de **su propia** sesión |
| La librería | django-oauth-toolkit | Authlib (las piezas del protocolo) + joserfc |

### Pruébalo: qué valida un cliente OIDC y por qué la clave no es el email

Un archivo, sin servidor ni red. Un ID token "de Google" firmado de verdad, uno emitido para **otra** aplicación y uno de otra petición; y luego las dos formas de buscar la cuenta.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/91-social/` (la crea el primer comando), fuera de Gastos. Crea ahí `social_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala Authlib solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/91-social && cd ~/cursos/labs/91-social
# crea social_lab.py con el código de abajo
uv run --with "authlib==1.9.1" python social_lab.py
```

```python
# social_lab.py — lo que comprueba un cliente OIDC con un ID token, y por qué la cuenta se busca por (iss, sub)
import time

from authlib.oidc.core import CodeIDToken
from joserfc import jwt
from joserfc.jwk import RSAKey

google = RSAKey.generate_key(2048, parameters={"kid": "g1"})  # la clave de Google (su JWKS la publica)
GOOGLE, GASTOS = "https://accounts.google.com", "gastos.apps.googleusercontent.com"


def id_token(**claims):  # lo que firma Google: para Gastos, o para OTRA app (con el mismo usuario y su clave)
    ahora = int(time.time())
    base = {"iss": GOOGLE, "aud": GASTOS, "azp": GASTOS, "sub": "1081", "iat": ahora, "exp": ahora + 600,
            "nonce": "n-1", "email": "ana@gmail.com", "email_verified": True}  # fmt: skip
    return jwt.encode({"alg": "RS256", "kid": "g1"}, base | claims, google)


def validar(token, *, completo=True, nonce="n-1"):
    t = jwt.decode(token, google, algorithms=["RS256"])  # firma con la clave pública, lista blanca de algoritmos
    opciones = {"iss": {"essential": True, "value": GOOGLE}, "aud": {"essential": True, "value": GASTOS}}
    params = {"nonce": nonce, "client_id": GASTOS}
    try:
        CodeIDToken(t.claims, t.header, opciones if completo else None, params if completo else None).validate()
        return "válido"
    except Exception as e:
        return f"rechazado ({e})"


otra_app = id_token(aud="app-de-recetas", azp="app-de-recetas")  # Ana entró en OTRA app con su Google
print("para Gastos:                         ", validar(id_token()))
print("para otra app, validando a medias:   ", validar(otra_app, completo=False))
print("para otra app, con aud y client_id:  ", validar(otra_app))
print("de otra petición (nonce):            ", validar(id_token(), nonce="n-2"))

# ¿A qué cuenta lleva? Ana tiene cuenta con contraseña; alguien pone "ana@gmail.com" en una cuenta de GitHub sin verificar
cuentas = {"ana@gmail.com": "la cuenta de Ana"}
atacante = {"iss": "https://github.com", "sub": "999", "email": "ana@gmail.com", "email_verified": False}
print("buscando por email:                  ", cuentas.get(atacante["email"]))
identidades = {}  # (iss, sub) → cuenta: solo las que su dueño vinculó estando dentro
print("buscando por (iss, sub):             ", identidades.get((atacante["iss"], atacante["sub"])))
```

```text
para Gastos:                          válido
para otra app, validando a medias:    válido
para otra app, con aud y client_id:   rechazado (invalid_claim: Invalid claim: 'aud')
de otra petición (nonce):             rechazado (invalid_claim: Invalid claim: 'nonce')
buscando por email:                   la cuenta de Ana
buscando por (iss, sub):              None
```

Lo que tienes que ver:

- **La firma no basta.** El token "para otra app" está firmado por la clave de Google: es auténtico. Lo que lo delata es su `aud` (y su `azp`), y `CodeIDToken` de Authlib **solo los comprueba si le das tu `client_id`**. Quita `opciones` y `params` (`completo=False`) y pasa como bueno. Es el ataque de la "aplicación de recetas": una app cualquiera en la que Ana entró con Google reenvía su ID token a Gastos.
- **El `nonce` liga el ID token a TU petición.** El mismo token, presentado en otra vuelta, se rechaza. En Apple, que no anuncia PKCE, es la defensa contra la inyección de un *code* ajeno (§3.3).
- **El email no es una identidad.** El "atacante" tiene un GitHub con `ana@gmail.com` **sin verificar**: buscando por email entra en la cuenta de Ana; buscando por `(iss, sub)` no encuentra nada, porque esa identidad nunca la vinculó Ana.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **BFF** (Django es el cliente) | El secreto del cliente y los *tokens* del proveedor se quedan en el servidor | *Tokens* de Google al alcance de un XSS; un secreto "escondido" en el JavaScript |
| **`state`** + la transacción en el servidor, de un solo uso | La vuelta es de una petición que empezó **este** navegador, una vez | CSRF en la vuelta (*login CSRF*: acabas en la cuenta del atacante); reutilizar una URL de vuelta de un *log* |
| **`nonce`** (y PKCE donde lo hay) | El ID token y el *code* son de **esta** autenticación | Inyectar el *code* de la cuenta del atacante en tu vuelta |
| **ID token validado entero** (firma, `iss`, `aud`, `exp`, `nonce`) | Solo vale un *token* del proveedor, para Gastos, vigente y de esta petición | El *token* de otra aplicación, uno caducado o uno sin firma (`alg=none`) abre sesión |
| **Una vuelta por proveedor** + el proveedor guardado en la transacción | La respuesta de un proveedor no se canjea en otro | *Mix-up*: el *code* de Google acaba en el *token endpoint* equivocado |
| **Identidad = (proveedor, `sub`)** | La persona es la misma aunque cambie de email | Dos cuentas para la misma persona, o la de otra persona con su email antiguo |
| **No vincular por email** (solo desde dentro) | Nadie entra en una cuenta solo por poner su email en un proveedor | *Account takeover* (y *pre-account takeover*, §4.2) |
| **Email verificado para crear una cuenta** | Una cuenta nueva tiene un email que es de quien la crea | Cuentas con emails ajenos; avisos de Gastos a quien no los pidió |
| **No quitar el último método** | Siempre queda una forma de entrar | Una cuenta a la que ya no se puede volver |
| **`volver` solo a rutas de la SPA** (ni otra web ni `/api/…`) | Tras entrar, a la página de Gastos que se pidió | *Open redirect*: un enlace de Gastos que acaba en una web de *phishing*; con `/api/…`, un JSON o un bucle de *login* |
| ***Redirect URI* exacta, una por entorno** | El *code* solo vuelve al dominio de Gastos | Con comodines (`*.vercel.app`), cualquiera con una *preview* recibe *codes* |
| **`IniciarSesionUseCase`, el único sitio** | La contraseña y los proveedores abren la misma sesión, con las mismas reglas | Una regla (cuenta desactivada, MFA en el 92) que se cumple en una puerta y en la otra no |

### Dónde lo verás en Gastos

- **`backend/usuarios/`**: el social login vive en la app de las cuentas (la cuenta y sus formas de entrar son el mismo agregado), con el árbol de todas las apps: las reglas en `domain/` (`vo/perfil_externo.py`, `services/social_login.py`…), los *use cases* en `application/` (`empezar_login_social_use_case/`, `completar_login_social_use_case/`, `iniciar_sesion_use_case/`…), un *adapter* por proveedor en `infrastructure/providers/` (con Authlib) y la ida, la vuelta y los métodos de acceso en `infrastructure/api/v1/views/`. §9-§13.
- **`frontend/src/app/core/auth/social.ts`** y el *login*: los botones; **`features/cuenta/pages/acceso/acceso.ts`**: «Métodos de acceso» (vincular, desvincular, establecer contraseña). §15.
- **Los tests de cada defensa**, con proveedores simulados con respx, y una contraprueba que las quita una a una (§16); el **E2E**, contra un proveedor OIDC falso en Docker (§17).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Si Google ya dice quién es la persona, ¿por qué no se lo cuenta a la SPA y que ella llame a la API con el ID token?</summary>

Porque un ID token es **para el cliente**, no para una API (módulo 90 §3.8): dice quién se autenticó, no qué puede hacer quien lo lleva; dura lo que decida Google y Gastos no lo puede revocar. Y porque la SPA es un *public client*: no puede canjear el *code* con un secreto. Con el patrón BFF, Django es el cliente, valida el ID token una vez y emite **sus** *tokens*, los de siempre: la SPA no cambia y la sesión es de Gastos (se cierra, rota y revoca como cualquier otra).
</details>

<details>
<summary>2. Ana tiene cuenta con contraseña y entra un día con un Google que dice <code>ana@gmail.com</code>, <code>email_verified: true</code>. ¿Por qué no la metemos en su cuenta?</summary>

Porque eso confía **la cuenta entera** a la verificación de email de cada proveedor, y basta con que una falle (un proveedor que no verifica, un tenant de empresa cuyo administrador pone el email que quiere, un dominio caducado que alguien vuelve a registrar). Gastos responde "ya tienes una cuenta con ese email: entra con tu contraseña y vincula Google desde «Métodos de acceso»". Vincular estando dentro prueba que es la misma persona: tiene las dos cuentas. Cuesta un paso, una vez. Es también el valor por defecto de django-allauth (§4).
</details>

<details>
<summary>3. GitHub no da ID token. ¿Cómo sabe Gastos quién es la persona?</summary>

Con OAuth 2.0 a secas: canjea el *code* por un *access token* y **pregunta a la API** de GitHub: `GET /user` (el `id`, numérico y estable) y `GET /user/emails` (cuáles están verificados). Nada viene firmado: la confianza está en haber hablado directamente con `api.github.com` por TLS con un *token* recién emitido para Gastos. La identidad es el `id`, nunca el `login` (se puede cambiar y otro puede quedarse el antiguo), y el email solo cuenta si es el principal y está verificado.
</details>

<details>
<summary>4. ¿Por qué la <i>cookie</i> de la transacción de Apple es <code>SameSite=None</code> y las demás <code>Lax</code>?</summary>

Porque Apple vuelve con un **POST** desde `appleid.apple.com` (`response_mode=form_post`). Una *cookie* `Lax` viaja en las navegaciones GET de otro sitio, pero **no** en un POST de otro sitio: la vuelta llegaría sin ella y Django no encontraría la transacción. `None` (que exige `Secure`) sí viaja. No es un riesgo de CSRF: esa *cookie* no es una credencial, solo la clave de una transacción que sin su `state` no sirve de nada y se gasta en el primer uso.
</details>

> **Ahora sí, el detalle.** La teoría: Gastos como *Relying Party* (§1), dónde vive el flujo y cómo acaba en la sesión de la SPA (§2), los tres proveedores y lo que pide cada uno para registrar la aplicación (§3), la vinculación de cuentas y el *account takeover* (§4), *cookies*, `SameSite` y la transacción (§5), *redirect URIs*, entornos y las *previews* de Vercel (§6), django-allauth y los servicios de identidad (§7) y lo que implementamos nosotros y por qué (§8). Luego el código: la dependencia (§9), el dominio (§10), la aplicación (§11), los *adapters* de los proveedores (§12), la API y los ajustes (§13), import-linter (§14), Angular (§15), los tests y la contraprueba (§16), el E2E (§17) y el despliegue con tus cuentas (§18).

---

## 1. Gastos como *Relying Party*

En el módulo 90 los roles de OAuth (90 §1.1) se repartían así: Ana era el *resource owner*, `gastos-cli` el *client* y Gastos el *authorization server* y el *resource server*. En OIDC, el *authorization server* se llama ***OpenID Provider*** (OP) y el cliente ***Relying Party*** (RP): la aplicación que **confía** en la identidad que le da otro. Con el *social login*, Gastos pasa a ser RP y Google, GitHub o Apple, el OP:

| | Quién es en el *social login* |
|---|---|
| *End-user* (el *resource owner* de OIDC) | Ana |
| *Relying Party* (el *client*) | **Django**: inicia el flujo, canjea el *code*, valida el ID token |
| *OpenID Provider* (el *authorization server*) | Google, Apple (y GitHub, que es solo OAuth 2.0: §3.2) |
| *User agent* | El navegador de Ana: lleva la ida y la vuelta, nada más |

Lo que se pide al proveedor no es acceso a sus APIs (no queremos leer el Gmail de Ana), sino **quién es**: los *scopes* `openid email profile`. El *access token* que dé de paso se usa, como mucho, para preguntarle (`/userinfo`, o la API de GitHub) y se descarta.

Todo lo del módulo 90 vale tal cual, visto desde el otro lado: el flujo *authorization code* (90 §2.1), `state`, PKCE y `nonce` (90 §3.1), la *redirect URI* exacta (90 §3.2), el *discovery* y el JWKS (90 §3.6 y §3.7), la validación del ID token en orden (90 §3.8) y la tabla de ataques (90 §4). Lo nuevo de este módulo es lo que solo aparece del lado del cliente: **qué hacer con la identidad** una vez validada (§4), cómo **termina en una sesión de la SPA** (§2) y las **particularidades de cada proveedor** (§3).

> Un cliente **confidencial** sigue usando PKCE. El secreto autentica a Gastos en el *token endpoint*, pero no liga el *code* a la petición que lo pidió: alguien que consiga un *code* emitido para Gastos (de un *log*, de otra pestaña) podría meterlo en una vuelta y Gastos lo canjearía con su propio secreto (*authorization code injection*, módulo 90 §4). PKCE y el `nonce` lo impiden (RFC 9700 §2.1.1). Por eso OAuth 2.1 pide PKCE a todos.

## 2. Dónde vive el flujo y cómo acaba en la sesión de la SPA

### 2.1 Tres formas de hacerlo

| | **BFF: Django es el cliente** (Gastos) | **La SPA es el cliente** (*public client*) | **El botón del proveedor** (Google Identity Services, *Sign in with Apple JS*) |
|---|---|---|---|
| Quién canjea el *code* | Django, con su secreto (+ PKCE) | La SPA, solo con PKCE | Nadie: el proveedor da un ID token en el navegador (o un *code* de un solo uso) |
| Dónde están los *tokens* del proveedor | En Django, lo que dura la petición | En el navegador | El ID token, en el navegador, que se lo manda al *backend* |
| Qué valida Django | Todo: canjea él y valida el ID token | Lo que la SPA le mande (otro paso, otra cosa que validar) | El ID token que le llega del navegador: firma, `aud`, `exp`, `nonce` |
| Cambia la SPA | Solo un enlace | Toda la lógica OAuth en Angular | Un SDK de terceros y su UI (*One Tap*, FedCM) |
| Cuándo | Una app con *backend* propio en el mismo sitio (Gastos) | Una SPA sin *backend* propio | Cuando se quiere la UX del proveedor (*One Tap*, el botón nativo de Apple) |

Las tres son válidas. Para Gastos, el BFF es la natural: ya hay un *backend* en el mismo dominio (Vercel reenvía `/api`), la sesión de la SPA ya está diseñada como un BFF (módulo 90 §5: *refresh* en *cookie* `HttpOnly`, *access* en memoria) y el RFC 10017 la pone primera. La tercera es la que usan muchas webs para el *One Tap* de Google: el *backend* recibe un ID token del navegador y lo valida igual que aquí (la misma función, `validar_id_token`, serviría), pero mete un SDK de Google en la página y ata la UX a la suya.

### 2.2 El final: la misma sesión que con la contraseña

Tras validar la identidad, Django no le da nada de Google a la SPA: **abre una sesión de Gastos**, la de siempre. Responde a la vuelta con una redirección a la SPA y la *cookie* `refresh` (`HttpOnly`, `SameSite=Strict`, `path=/api/v1/auth/`, módulo 35). La SPA arranca, su `restaurarSesion()` (en `provideAppInitializer`, módulo 80) hace `POST /api/v1/auth/refresh/`, lo mismo que tras un F5, y ya tiene su *access token*. Ni una línea nueva en el *interceptor*.

Para que la contraseña y los proveedores abran **la misma** sesión con **las mismas** reglas, autenticar y abrir la sesión son dos pasos:

1. **¿Quién es?** Con la contraseña, `authenticate()` (`TokenObtainSerializer`). Con un proveedor, `CompletarLoginSocialUseCase` (el canje, la validación, la vinculación).
2. **¿Qué se le da?** `IniciarSesionUseCase`, un *use case* de una línea hoy (la cuenta tiene que estar activa) que emite el par de *tokens*. Es el único sitio donde se **abre una sesión**, venga de la contraseña o de un proveedor (renovarla es otra cosa: §11.2). Cuando el módulo 92 añada el segundo factor, lo pondrá aquí: "si tiene MFA, en vez del par, un *token* de MFA pendiente", y valdrá para las dos puertas a la vez.

## 3. Los tres proveedores

![Google: OIDC completo, vuelta GET, PKCE y nonce, client_secret_basic, la identidad en un ID token firmado. GitHub: OAuth 2.0 sin OIDC, vuelta GET, PKCE sin nonce, errores con un 200, la identidad preguntando a /user y /user/emails. Apple: OIDC, vuelta POST, nonce sin PKCE anunciado, el secreto es un JWT ES256, el nombre solo la primera vez. Los tres acaban en el mismo PerfilExterno](img/91-proveedores.svg)

### 3.1 Google: OpenID Connect completo

- **Emisor** `https://accounts.google.com`; su *discovery* en `/.well-known/openid-configuration`. El `iss` de sus ID tokens es `https://accounts.google.com` **o** `accounts.google.com` (sin esquema): Google documenta los dos y hay que aceptar los dos (`Google.emisores()`).
- **PKCE**: su *discovery* anuncia `plain` y `S256`; se usa `S256`. **`nonce`**: obligatorio en la petición y devuelto en el ID token.
- **La identidad** es `sub`: "único para una cuenta de Google aunque cambie su email". `email_verified` dice si el email está verificado. Si la aplicación fuera solo para una empresa (Workspace), habría que comprobar el *claim* `hd` del ID token (el parámetro `hd` de la petición solo filtra el selector de cuentas).
- **`prompt=select_account`**: con varias cuentas de Google en el navegador, que Ana elija (y no entre en Gastos con la del trabajo sin darse cuenta).
- **El *client secret*** se manda con `client_secret_basic` (cabecera `Authorization: Basic`), lo que hace Authlib por defecto.

**Registrar la aplicación** (comprobado en octubre de 2026; la consola de Google Cloud lo llama ahora *Google Auth Platform*): un proyecto de Google Cloud; en *Branding*, el nombre, el email de soporte y los dominios autorizados; en *Audience*, el tipo *External* y el estado de publicación; en *Clients*, un cliente de tipo *Web application* con sus ***Authorized redirect URIs*** exactas; en *Data Access*, los *scopes* `openid`, `email` y `profile`. Gratis. Mientras la app está en ***Testing***, la regla general es un máximo de **100 usuarios de prueba** apuntados a mano, con autorizaciones que caducan a los 7 días. Google exceptúa a las apps que solo piden nombre, email y perfil, que es el caso de Gastos (`openid email profile`): sus usuarios no tienen que estar en la lista y su autorización no caduca. Aun así, antes de abrirla a todo el mundo, ***Publish app*** (*In production*): es el estado de una app con usuarios reales. Con solo `openid email profile` (*scopes* no sensibles) no hace falta la verificación de Google; sí puede hacerla falta para enseñar el nombre y el logo de la aplicación en la pantalla de consentimiento.

### 3.2 GitHub: OAuth 2.0 sin OpenID Connect

GitHub **no emite ID tokens**. Su documentación lo dice tal cual: *"GitHub does not currently implement OpenID Connect in its OAuth flows and does not issue ID tokens for users or apps"*. Publica documentos de metadatos (RFC 8414 y un `openid-configuration`, en *public preview*, con el emisor `https://github.com/login/oauth`), pero son para que los clientes MCP descubran sus *endpoints*, no para iniciar sesión con OIDC. (El OIDC de GitHub que sale en las búsquedas es el de **GitHub Actions**, con otro emisor: identifica *workflows*, no personas.)

Así que Gastos hace OAuth 2.0 y **pregunta**:

1. `GET https://github.com/login/oauth/authorize?client_id&redirect_uri&scope=user:email&state&code_challenge…`. **PKCE** (`S256`, nunca `plain`) lo admite desde julio de 2025; no lo exige, pero lo recomienda.
2. `POST https://github.com/login/oauth/access_token` con `Accept: application/json` (sin esa cabecera responde en `application/x-www-form-urlencoded`). **Los errores llegan con un 200** y `{"error": "bad_verification_code"}` en el cuerpo: hay que mirar el cuerpo, no solo el *status*.
3. `GET https://api.github.com/user` → el `id` (numérico, estable). **No el `login`**: se puede cambiar, y otra persona puede registrar el antiguo.
4. `GET https://api.github.com/user/emails` → `[{"email", "primary", "verified", "visibility"}]`. Pide el *scope* `user:email` (en una OAuth App) o el permiso de cuenta «Email addresses» de lectura (en una GitHub App). Gastos solo toma el **principal y verificado**: GitHub deja añadir a tu cuenta un email que no es tuyo; sin verificar, no prueba nada.

Nada de esto viene firmado. La confianza está en haber hablado **directamente** con `github.com` por TLS, con un *token* recién emitido para Gastos.

**OAuth App o GitHub App.** GitHub recomienda las ***GitHub Apps***: permisos finos en vez de *scopes* amplios. Los *tokens* de usuario que caducan y se renuevan no las distinguen: desde agosto de 2026 las OAuth Apps también los emiten (las nuevas, por defecto). Para *login* sirven las dos (la *user access token* de una GitHub App también llama a `/user` y `/user/emails`); el código de Gastos es el mismo. **Registrar** (gratis): *Settings → Developer settings → OAuth Apps* (o *GitHub Apps*) → nombre, la página de la app y la ***Authorization callback URL***. Una OAuth App admite varias *callback URLs* y, por cada una, la "*wildcard matching*" (la *redirect URI* puede ser un subdirectorio del mismo *host*); las creadas antes del 3 de agosto de 2026 con una sola URL la tienen activada por defecto, y GitHub recomienda desactivarla si no la necesitas. Gastos no la necesita: déjala **desactivada** (comparación exacta). Con `127.0.0.1` el puerto puede cambiar (RFC 8252, como en el módulo 90 §3.2).

### 3.3 Apple: OIDC con sus particularidades

- **La vuelta es un POST** (`response_mode=form_post`): Apple lo **exige** si se piden `name` o `email`. El navegador recibe de Apple una página que envía un formulario a la *redirect URI* (por eso la vista de vuelta acepta POST con `application/x-www-form-urlencoded`, y por eso la *cookie* de la transacción es `SameSite=None`: §5).
- **El *client secret* es un JWT** que firma Gastos con **ES256** (P-256 y SHA-256) y la clave privada `.p8` que da Apple: cabecera `kid` (el *Key ID*, 10 caracteres), *claims* `iss` (el *Team ID*), `iat`, `exp` (como mucho **15.777.000 s, seis meses**), `aud` = `https://appleid.apple.com` y `sub` = el *Services ID* (el `client_id`). Gastos genera uno **en cada canje, con 5 minutos de vida**: no hay un secreto de seis meses que guardar ni que rotar; el secreto de verdad es la clave `.p8` (en SOPS).
- **PKCE**: el *discovery* de Apple **no** anuncia `code_challenge_methods_supported` (comprobado) y su documentación del *token endpoint* no menciona `code_verifier`. Gastos usa PKCE solo si el proveedor lo anuncia; con Apple, lo que liga el *code* a esta petición es el **`nonce`** (va dentro del ID token, firmado). Es lo que el RFC 9700 §2.1.1 admite para OIDC.
- **`scope=openid name email`**: la documentación de Apple habla de `name` y `email`; `openid` lo exige OIDC y su *discovery* lo anuncia.
- **El nombre solo llega la primera vez**, y **fuera** del ID token: en un campo `user` del POST, un JSON **sin firmar**. Solo sirve para el nombre; el email se toma siempre del ID token.
- **El email puede ser un relay** (`…@privaterelay.appleid.com`), y `email_verified` e `is_private_email` pueden llegar como booleano **o como texto** (`"true"`). Para escribir a un relay, Apple exige registrar los dominios o direcciones de envío (*Private Email Relay Service*), autenticados con SPF y DKIM.
- **La *redirect URI*** tiene que tener un dominio: ni `localhost` ni una IP. En local no se prueba con Apple de verdad (se prueba en staging); en los tests, con un proveedor falso.

**Registrar** (comprobado en octubre de 2026): hace falta el **Apple Developer Program** (99 USD al año, módulo 90 §8.3). En *Certificates, Identifiers & Profiles*: un **App ID** primario con la capacidad *Sign in with Apple*; un **Services ID** (el `client_id` de la web) asociado a él, con sus **dominios** y ***Return URLs*** (absolutas, `https`; hasta 10 si la cuenta es de un particular, 100 si es de una organización); una **clave** (*Keys*) con *Sign in with Apple* activado: se descarga **una sola vez** el `.p8` y se anota su *Key ID* (como mucho dos claves por App ID primario). Además, si se va a escribir a usuarios con relay, las fuentes de email; y es recomendable el *endpoint* de notificaciones servidor a servidor (Apple avisa si la persona deja de compartir el email o borra la cuenta).

## 4. La vinculación de cuentas, sin *account takeover*

### 4.1 La identidad es (proveedor, `sub`)

Un `sub` es el identificador de la persona **en ese proveedor**, estable y nunca reasignado; el par (emisor, `sub`) la identifica en el mundo (módulo 90 §3.8). El email no: cambia (Ana se casa, cambia de empresa), se repite entre proveedores, puede no estar verificado y, en algunos proveedores, lo pone quien administra la cuenta. Gastos guarda cada identidad en `IdentidadExterna(usuario, proveedor, sub, email)`, con dos *constraints*: `(proveedor, sub)` única (una identidad es de **una** cuenta) y `(usuario, proveedor)` única (una cuenta de cada proveedor por usuario). El email se guarda solo para enseñarlo ("Google · ana@gmail.com").

### 4.2 Las dos políticas, y la que elige Gastos

Cuando llega una identidad que no está vinculada y **ya hay una cuenta con su email**, hay dos respuestas habituales:

| | **A. Vincular por email** (si el proveedor dice que está verificado) | **B. Vinculación explícita** (Gastos) |
|---|---|---|
| Qué pasa | Entra en esa cuenta y se le une la identidad | "Ya hay una cuenta con ese email: entra como siempre y vincula el proveedor desde dentro" |
| Comodidad | Un paso menos, la primera vez | Un paso más, una vez |
| En qué confías | En que **todos** los proveedores verifican bien el email, siempre | En que la persona demuestra tener las dos cuentas (entra en las dos) |
| Cómo falla | Un proveedor que no verifica (o un *tenant* que pone el email que quiere: el ataque **nOAuth** de Microsoft Entra), un dominio caducado que alguien vuelve a registrar, un email reciclado: la cuenta entera es suya | Si la persona no recuerda la contraseña, recupera la cuenta por email (módulo 35) y vincula después |

Gastos elige **B**. Es también lo que hace django-allauth por defecto (`SOCIALACCOUNT_EMAIL_AUTHENTICATION = False`; su documentación avisa de que, activado, "un proveedor no fiable puede entrar en cualquier cuenta local fabricando los datos de la cuenta social", y propone activarlo solo por proveedor y solo para los de plena confianza). La regla, en `decidir_entrada` (§10.1):

![El árbol de decisión a la vuelta: si (proveedor, sub) ya es de una cuenta, entra en esa; si no, sin email verificado, rechazo; con email verificado y una cuenta con ese email, rechazo cuenta_existente; si no hay ninguna, cuenta nueva activa y sin contraseña. Vincular desde dentro une la identidad a esa cuenta tenga el email que tenga](img/91-vinculacion.svg)

- **La identidad ya es de una cuenta** → esa cuenta, **sin mirar el email** (puede haber cambiado en el proveedor).
- **Sin email verificado** → rechazo (`email_no_verificado`). Sin él no se crea nada: la cuenta nueva tendría un email que quizá no es suyo, y los avisos de Gastos irían a otra persona.
- **Hay una cuenta con ese email** → rechazo (`cuenta_existente`), sin tocarla. El mensaje es el mismo sea cual sea el estado de esa cuenta, para no revelar cuál es (la tabla de abajo).
- **No hay ninguna** → una cuenta **nueva**, activa (el proveedor ha verificado el email: no hace falta el enlace del correo del módulo 35) y **sin contraseña** (`set_unusable_password`).

«Una cuenta con ese email» puede estar en tres estados, y `cuenta_existente` vale para los tres:

| La cuenta con ese email es… | Qué ve quien llega con Google | Cómo sigue |
|---|---|---|
| Activa, con contraseña | `cuenta_existente` | Entra con la contraseña y vincula Google desde «Métodos de acceso» |
| Un registro sin completar (suyo, o de alguien que escribió su email) | `cuenta_existente`: el mismo mensaje, cuya última frase («si no terminaste el registro, ábrelo desde el correo que te enviamos») es para este caso | Abre el enlace del correo, elige contraseña, entra y vincula |
| Desactivada por soporte | `cuenta_existente` | No entra: ni el registro ni la recuperación la reactivan (§10.4) |

El coste asumido de la política B: cualquiera puede **bloquear** el alta con Google de otra persona registrando antes su email en el formulario (el registro no verifica nada hasta que se abre el enlace). No le da acceso a nada, y la víctima lo resuelve con el correo. La alternativa sería completar ese registro con el email verificado por el proveedor, descartando el nombre y todo lo que puso quien lo creó (un registro pendiente no tiene ninguna credencial de nadie); Gastos no lo hace para no tener un camino más que proteger.

**El *pre-account takeover*** (Sudhodanan y Paverd, USENIX Security 2022): el atacante crea **antes** una cuenta con el email de la víctima y algo que él controla (una contraseña, su propio proveedor) y espera a que la víctima entre con Google. Una aplicación que "reclama" esa cuenta para la víctima (o le une el Google) le deja dentro la forma de entrar del atacante. En Gastos, la variante con contraseña ya la cierra el registro (módulo 35: no pide contraseña; la elige quien abre el enlace del correo), y además una cuenta que ya existe, con el registro completado o no, no se toca: la víctima recibe `cuenta_existente` y nada se une a ella. Una identidad no se vincula nunca a una cuenta sin que su dueño esté dentro.

### 4.3 Vincular, desvincular y la contraseña

- **Vincular desde dentro**: con la sesión de la SPA, `POST /social/<proveedor>/vincular/` prepara la ida **para esta cuenta** (la transacción guarda el `usuario_id`) y la SPA navega al proveedor. A la vuelta, la identidad se une a esta cuenta, **tenga el email que tenga**: lo que prueba que es suya es haber entrado en las dos. Si esa identidad ya es de otra cuenta, `identidad_de_otra_cuenta`; si ya tiene otra cuenta de ese proveedor, `proveedor_ya_vinculado`.
- **El CSRF de la vinculación**: si un atacante consiguiera que el navegador de Ana completara una vuelta "vincular" con **su** Google, podría entrar después en la cuenta de Ana con él. Lo impiden tres cosas: la ida exige el JWT de la SPA (en una cabecera, no en una *cookie*: otra web no puede empezarla), la transacción está en una *cookie* de **ese** navegador y la vuelta tiene que traer **su** `state`.
- **Nunca sin forma de entrar**: `MetodosDeAcceso.sin()` no deja quitar el último método (una cuenta sin contraseña y con un solo proveedor no puede desvincularlo). Con la cuenta bloqueada (`select_for_update`) mientras se decide: dos peticiones a la vez quitando los dos últimos proveedores pasarían las dos la comprobación.
- **Establecer contraseña**: una cuenta creada con Google no tiene contraseña; ponerle una es añadir una forma de entrar (y poder quitar Google). Si ya tiene, se cambia con "cambiar contraseña", que pide la actual. La recuperación por email (módulo 35) también funciona para una cuenta sin contraseña: el enlace llega a su email y la establece.

> ⚠️ **Lo que este módulo todavía no protege: quién está pidiendo el cambio.** Vincular un proveedor, establecer una contraseña y desvincular cambian **cómo se entra** en la cuenta. Aquí basta con la sesión de la SPA: con un *access token* robado (una pestaña abierta en un ordenador compartido, un XSS), alguien podría vincular **su** Google y quedarse con una forma de entrar permanente. La defensa es pedir que la persona demuestre otra vez que es ella justo antes (*step-up* o reautenticación) y avisar por email de cada cambio. El *step-up* llega en el módulo 92 (`ConStepUp` en estas tres *views*); el aviso al vincular es el ejercicio 2 de este módulo, y los de establecer la contraseña y desvincular llegan también en el 92 ([§14.6](92b-mfa-adapters-api-authorization-server.md#146-los-avisos-por-email)), con los demás avisos de seguridad. Hasta tener los dos, no despliegues el 91 solo.

## 5. La transacción, las *cookies* y `SameSite`

Entre la ida y la vuelta hay que recordar `state`, `nonce` y `code_verifier`, el proveedor, el propósito y adónde volver. Tres sitios posibles:

| | En la sesión de Django | En una *cookie* firmada | **En la caché del servidor + una clave en una *cookie*** (Gastos) |
|---|---|---|---|
| Un solo uso | Hay que borrarla a mano | No: una *cookie* copiada vale otra vez | **Sí**: `cache.delete()` dice si existía; solo una vuelta la consume |
| Lo que ve el navegador | El id de sesión | El `verifier` y el `nonce` (firmados, no cifrados) | Una clave aleatoria; en Redis, su hash |
| En Gastos | La *cookie* de sesión solo viaja a `/api/oauth/` (módulo 90 §10) | Posible | Elegida |

La *cookie* se llama `social_<proveedor>` y su `path` es `/api/v1/auth/social/<proveedor>/`: solo viaja a la vuelta de **ese** proveedor. `HttpOnly`, 10 minutos (`SOCIAL_LOGIN_SEGUNDOS`), y se borra en la vuelta. Las *cookies* que intervienen en el *social login*, con su `SameSite`:

| *Cookie* | `SameSite` | Por qué |
|---|---|---|
| `social_google`, `social_github` | `Lax` | La vuelta es una navegación **GET** desde el proveedor: `Lax` viaja en las navegaciones de nivel superior de otro sitio con métodos seguros |
| `social_apple` | **`None`** (+ `Secure`) | La vuelta es un **POST** desde `appleid.apple.com`: `Lax` no viajaría y la vuelta llegaría sin transacción. No es una credencial: sin el `state` de su transacción no sirve, y se gasta en el primer uso |
| `refresh` (módulo 35) | `Strict`, `path=/api/v1/auth/` | La **pone** la respuesta a la vuelta: los navegadores guardan una *cookie* `Strict` o `Lax` que llega en la respuesta a una navegación de nivel superior, aunque esa navegación venga de otro sitio (Apple, con su POST, incluido). Después la **envía** la SPA en `POST /auth/refresh/`, una petición del mismo sitio |
| `sessionid` (módulo 90) | `Lax`, `path=/api/oauth/` | No interviene (salvo en el ejercicio 3: entrar con un proveedor en el *authorization server*) |

> 🔎 **Comprobado** en los E2E con Chromium: la *cookie* `Secure` de Apple se acepta en `http://localhost` (los navegadores tratan `localhost` como un origen seguro). El proveedor falso de los E2E está en `localhost:8089` y la app en `localhost:4200`: para el navegador son el **mismo sitio** (el puerto no cuenta), así que esos E2E no pueden detectar un `SameSite` equivocado; lo hace un test de Django que comprueba los atributos de la *cookie* (§16).

## 6. *Redirect URIs*, entornos y las *previews* de Vercel

La vuelta es **siempre** `{FRONTEND_URL}/api/v1/auth/social/<proveedor>/vuelta/`: el dominio de la app (Vercel reenvía `/api/*` a Django), nunca uno deducido del `Host` de la petición (detrás de Vercel, Django ve el de la API). Cada proveedor la compara **exacta** con las registradas. Y una por proveedor: la vuelta de Google no es la de GitHub, y la transacción recuerda a qué proveedor se fue (la defensa contra el *mix-up* cuando un cliente habla con varios proveedores, módulo 90 §4; si el proveedor manda `iss` en la vuelta, RFC 9207, también se comprueba).

![Producción y staging tienen su vuelta registrada en cada proveedor y enseñan los botones; una preview de Vercel tiene una URL nueva en cada pull request, no está registrada y no ofrece el login social](img/91-entornos.svg)

**Un cliente por entorno** en cada proveedor (producción y staging, cada uno con su secreto y su vuelta): si se filtra el de staging, producción no se entera. Las **previews** de Vercel (módulo 86) tienen una URL nueva en cada *pull request* (`gastos-git-rama-equipo.vercel.app`) y usan la API de staging. No se pueden registrar una a una, y los comodines (`https://*.vercel.app/…`) mandarían *codes* a cualquier *preview* de cualquier cuenta de Vercel (módulo 90 §3.2). Las opciones:

- **Sin *social login* en las *previews*** (Gastos). La API dice su origen (`GET /api/v1/auth/social/` → `{"origen": FRONTEND_URL, …}`) y la SPA solo enseña los botones si está en él; en una *preview* dice "El acceso con Google, Apple solo está disponible en https://staging…". En una *preview* se prueba con email y contraseña. Aunque alguien forzara la ida desde una *preview*, la vuelta llegaría al dominio de staging, sin la *cookie* de la transacción (es de otro dominio): `estado_no_valido`.
- **Un *proxy* de vuelta**: un dominio fijo que recibe todas las vueltas y reenvía a la *preview* de origen (lo que hace el `redirectProxyUrl` de Auth.js). Funciona, pero ese *proxy* es un *open redirect* con un *code* dentro si no valida muy bien adónde reenvía; para un equipo pequeño, más superficie que beneficio.

## 7. ¿Escribirlo, usar django-allauth o un servicio de identidad?

| Opción | Qué te da | Cuándo |
|---|---|---|
| **Authlib a mano** (Gastos) | Las piezas del protocolo (URLs, PKCE, autenticación del cliente, *claims* del ID token) y joserfc para los JWT; el resto lo escribes tú | Para entenderlo todo (el objetivo del curso), pocos proveedores, reglas propias (la arquitectura hexagonal, la política de vinculación) |
| **django-allauth** (con su modo *headless*, una API para SPAs y apps) | Cuentas, más de cien proveedores ya hechos, vinculación, MFA y *passkeys*, plantillas y emails | Un producto que necesita muchos proveedores pronto y acepta su modelo de datos y sus flujos. Es la elección habitual en Django, y sus valores por defecto son prudentes (§4.2) |
| **Un servicio de identidad** (Auth0, Clerk, Cognito, Entra External ID, Keycloak…) | Las "conexiones sociales" con un clic, y además SSO, MFA, detección de fraude | Si ya usas uno para el *login* (módulo 90 §8.1): entonces Google es una conexión **del servicio** y Gastos solo habla OIDC con él |

En una entrevista, "lo implementé con Authlib para controlar cada comprobación, y en producción con muchos proveedores valoraría django-allauth" es una respuesta sólida: sabes lo que hace la librería por dentro.

## 8. Lo que implementamos nosotros y por qué

| Decisión | Alternativas | Por qué esta |
|---|---|---|
| **Patrón BFF**: Django es el cliente confidencial | La SPA como *public client*; el botón del proveedor (ID token en el navegador) | Los *tokens* del proveedor y el secreto no salen del servidor; la SPA no cambia (§2) |
| **La misma sesión que con la contraseña** (`IniciarSesionUseCase`, el único sitio) | Una sesión distinta para el *social login* | Las mismas reglas para las dos puertas; el MFA del 92 se pone una vez |
| **En la app `usuarios`** | Una app `social` aparte | La cuenta y sus formas de entrar son el mismo agregado: "no quitar el último método" mira la contraseña **y** las identidades |
| **Authlib (protocolo) + joserfc, sobre el httpx del proyecto** | `OAuth2Client` de Authlib; django-allauth | Las integraciones HTTP de Authlib 1.9 son para requests o httpx2, y Gastos usa httpx y respx desde el módulo 74; las piezas del protocolo no dependen del cliente HTTP (§9) |
| **Un *port* `IProveedorIdentidad`, un *adapter* por proveedor** | Un `if proveedor == …` | Dos protocolos distintos (OIDC y OAuth + API) detrás del mismo contrato; un proveedor nuevo es un *adapter* (ejercicio 1) |
| **PKCE si el proveedor lo anuncia** (Google sí, Apple no; GitHub, siempre) | Mandarlo siempre | El RFC 6749 manda ignorar un parámetro desconocido, pero no todos los proveedores cumplen y Apple no documenta `code_verifier`: no dependemos de un comportamiento sin documentar. Con Apple, lo que liga el *code* es el `nonce` (RFC 9700 §2.1.1) |
| **ID token: lista blanca RS256, `iss` y `aud` dados a Authlib** | `parse_id_token` de las integraciones de Authlib | Esas integraciones toman los algoritmos del *discovery* y no piden a `CodeIDToken` el valor de `aud` (lo cubre a medias la comprobación de `azp`); aquí la lista y los valores los pone Gastos (§12.2) |
| **Identidad (proveedor, `sub`); vincular solo desde dentro** | Vincular por email verificado | §4.2: el *takeover* depende de un solo proveedor que falle |
| **Transacción en la caché, clave en una *cookie* por proveedor** | Sesión de Django; *cookie* firmada | Un solo uso de verdad; la sesión de Django no llega a `/api/v1/` (§5) |
| ***Client secret* de Apple de 5 minutos, nuevo en cada canje** | Uno de seis meses guardado | Nada que guardar ni rotar; el secreto es la clave `.p8` |
| **Sin *social login* en las *previews*** | Comodines; un *proxy* de vuelta | §6 |
| **Proveedor falso en Docker para local y E2E** (`mock-oauth2-server`) | Cuentas de prueba reales | Repetible, sin red y sin cuentas; Google y Apple de verdad, en staging (§18) |

---

## 9. La dependencia: Authlib, por capas

```bash
cd backend
uv add "authlib>=1.9.1"
```

```text
 + authlib==1.9.1
 + joserfc==1.7.7
```

Authlib tiene dos capas, y Gastos usa la de abajo:

- **Las piezas del protocolo**, sin cliente HTTP: `prepare_grant_uri` (la URL de autorización, RFC 6749), `create_s256_code_challenge` (PKCE, RFC 7636), `prepare_token_request` y `ClientAuth` (el canje y la autenticación del cliente: `client_secret_basic` o `client_secret_post`), `CodeIDToken` (los *claims* de un ID token, OIDC Core). Y **joserfc**, la librería de JOSE (JWS (*JSON Web Signature*), JWK (*JSON Web Key*), JWT) del mismo autor, que Authlib usa por dentro y recomienda en lugar de su antiguo `authlib.jose` (obsoleto: importarlo da un `AuthlibDeprecationWarning`).
- **Las integraciones**: `OAuth2Client` para requests o para **httpx2** (el *fork* de httpx que mantiene Pydantic; en la 1.9, la integración de httpx usa httpx2 y, si no está, cae a httpx con un aviso de obsolescencia), y los registros de Django, Flask o Starlette, que guardan el `state` en la sesión.

Gastos usa httpx desde el módulo 74 y respx para simularlo en los tests; la sesión de Django no llega a `/api/v1/` (módulo 90 §10). Así que las piezas del protocolo de Authlib, con el httpx del proyecto: cada petición al proveedor es visible en el código (y en los tests), y ninguna comprobación queda escondida en una integración.

## 10. El dominio

### 10.1 Las reglas del *social login*

Lo que el *social login* añade al dominio de `usuarios`, cada pieza en su carpeta:

```text
usuarios/domain/
├── enums/
│   ├── estado_cuenta.py
│   ├── proposito.py
│   └── proveedor.py
├── events/
│   ├── recuperacion_pedida_event.py
│   ├── registro_con_cuenta_activa_event.py
│   └── registro_por_completar_event.py
├── exceptions/
│   ├── acceso_cancelado_exception.py
│   ├── contrasena_actual_incorrecta_exception.py
│   ├── contrasena_no_valida_exception.py
│   ├── cuenta_desactivada_exception.py
│   ├── cuenta_ya_existe_exception.py
│   ├── email_no_valido_exception.py
│   ├── email_no_verificado_exception.py
│   ├── email_ya_registrado_exception.py
│   ├── enlace_no_valido_exception.py
│   ├── estado_no_valido_exception.py
│   ├── identidad_de_otra_cuenta_exception.py
│   ├── identidad_no_vinculada_exception.py
│   ├── login_social_no_valido_exception.py
│   ├── proveedor_no_disponible_exception.py
│   ├── proveedor_ya_vinculado_exception.py
│   ├── ultimo_metodo_de_acceso_exception.py
│   └── ya_tiene_contrasena_exception.py
├── read_models/
│   ├── acceso.py
│   └── identidad_vinculada.py
├── repositories/
│   ├── i_acceso_query_service.py
│   ├── i_cuenta_command_repository.py
│   └── i_identidad_command_repository.py
├── services/
│   ├── destino_seguro.py
│   ├── emails.py
│   └── social_login.py
└── vo/
    ├── crear_cuenta.py
    ├── entrar.py
    ├── metodos_de_acceso.py
    ├── par_de_tokens.py
    ├── perfil_externo.py
    └── transaccion_social.py
```

```python
# usuarios/domain/enums/proveedor.py — con quién se puede entrar además de la contraseña (módulo 91)
#
# Se puede entrar en Gastos con la contraseña o con una cuenta de otro proveedor (Google, GitHub, Apple). El protocolo
# (OIDC, OAuth 2.0) es de los adapters; lo que es de Gastos está en el dominio: a qué cuenta lleva cada identidad
# externa, cuándo se crea una cuenta nueva, por qué NO se vincula nada solo porque coincida el email
# (services/social_login.py), adónde se puede volver después (services/destino_seguro.py) y que nadie se quede sin
# forma de entrar (vo/metodos_de_acceso.py).
from enum import StrEnum

from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException


class Proveedor(StrEnum):
    GOOGLE = "google"
    GITHUB = "github"
    APPLE = "apple"

    @classmethod
    def de(cls, texto: str) -> "Proveedor":
        """El de una URL (/social/<proveedor>/…): uno que no existe es un 404, no un 500."""
        try:
            return cls(texto)
        except ValueError:
            raise ProveedorNoDisponibleException() from None

    @property
    def nombre(self) -> str:
        return {"google": "Google", "github": "GitHub", "apple": "Apple"}[self.value]
```

```python
# usuarios/domain/enums/proposito.py — para qué se va al proveedor (módulo 91)
from enum import StrEnum


class Proposito(StrEnum):
    ENTRAR = "entrar"  # en la pantalla de login: entrar (o crear la cuenta)
    VINCULAR = "vincular"  # desde «Métodos de acceso», ya dentro: añadir esta forma de entrar a MI cuenta
```

```python
# usuarios/domain/vo/perfil_externo.py — quién dice el proveedor que es la persona (módulo 91)
from dataclasses import dataclass

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.email_no_valido_exception import EmailNoValidoException
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.services.emails import normalizar_email

# Lo que cabe (los de las columnas). El proveedor no los respeta: el `name` de GitHub admite 255 y el `user` de
# Apple es un JSON SIN firmar que escribe el navegador. Más largo, un DataError en la vuelta: un 500
MAXIMO_NOMBRE, MAXIMO_EMAIL, MAXIMO_SUB = 150, 254, 255


@dataclass(frozen=True, slots=True)
class PerfilExterno:
    """Quién dice el proveedor que es la persona, ya comprobado por el adapter (firma, iss, aud, nonce…).

    La identidad es (proveedor, sub): el `sub` es estable y no se reasigna. El email puede cambiar, repetirse en otro
    proveedor o no estar verificado: es un dato, nunca la clave.
    """

    proveedor: Proveedor
    sub: str
    email: str | None = None
    email_verificado: bool = False
    nombre: str = ""
    apellidos: str = ""

    def __post_init__(self):
        if not self.sub or len(self.sub) > MAXIMO_SUB:
            raise LoginSocialNoValidoException("El proveedor no ha dicho quién eres.")
        object.__setattr__(self, "nombre", (self.nombre or "")[:MAXIMO_NOMBRE])  # un nombre recortado sigue valiendo
        object.__setattr__(self, "apellidos", (self.apellidos or "")[:MAXIMO_NOMBRE])
        if self.email is not None and len(self.email.strip()) > MAXIMO_EMAIL:  # no es un email: como si no lo hubiera
            object.__setattr__(self, "email", None)
            object.__setattr__(self, "email_verificado", False)
        if self.email is not None:
            try:
                object.__setattr__(self, "email", normalizar_email(self.email))
            except EmailNoValidoException:  # un email que no es un email no sirve para nada: como si no lo hubiera
                object.__setattr__(self, "email", None)
                object.__setattr__(self, "email_verificado", False)
```

```python
# usuarios/domain/vo/transaccion_social.py — lo que se recuerda entre la ida al proveedor y la vuelta (módulo 91)
from dataclasses import dataclass

from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor


@dataclass(frozen=True, slots=True)
class TransaccionSocial:
    """Lo que Gastos recuerda entre la ida al proveedor y la vuelta: unos minutos y un solo uso."""

    proveedor: Proveedor
    state: str  # vuelve tal cual: la respuesta es de ESTA petición (CSRF en la vuelta)
    nonce: str  # va dentro del ID token: ese ID token es de ESTA autenticación (replay, code injection)
    code_verifier: str  # PKCE, si el proveedor lo admite: un code robado no se canjea sin él
    proposito: Proposito
    volver: str = "/"  # la ruta de la SPA tras entrar (ya comprobada con destino_seguro)
    usuario_id: int | None = None  # quién vincula (Proposito.VINCULAR)
    # Si la ida llevó code_challenge: la vuelta manda el verifier según lo que se PIDIÓ, no según lo que diga el
    # discovery diez minutos después (la caché puede haber caducado y el documento, cambiado)
    pkce: bool | None = None
```

```python
# usuarios/domain/services/destino_seguro.py — adónde se puede volver tras entrar (módulo 91)
from urllib.parse import urlsplit

MAXIMO = 500  # una ruta de la SPA


def destino_seguro(volver: str | None) -> str:
    """La ruta de la SPA a la que volver tras entrar ("/hogares/3/movimientos"). Solo rutas de Gastos: "//otra.com",
    "/\\otra.com", "https://otra.com" o "javascript:…" llevarían fuera (open redirect), y vuelven a "/".

    Y solo de la SPA: "/api/…" dejaría a la persona en un JSON, o empezaría el login otra vez al terminar (un bucle).
    """
    if not volver or len(volver) > MAXIMO or not volver.startswith("/") or volver.startswith(("//", "/\\")):
        return "/"
    if volver == "/api" or volver.startswith(("/api/", "/api?")):
        return "/"
    if any(c == "\\" or ord(c) < 0x20 or ord(c) == 0x7F for c in volver):  # "\" y caracteres de control
        return "/"
    partes = urlsplit(volver)
    return "/" if partes.scheme or partes.netloc else volver
```

```python
# usuarios/domain/vo/entrar.py — lo que se decide a la vuelta del proveedor: entrar en una cuenta (módulo 91)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Entrar:
    usuario_id: int
```

```python
# usuarios/domain/vo/crear_cuenta.py — lo que se decide a la vuelta del proveedor: una cuenta nueva (módulo 91)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CrearCuenta:
    email: str
    nombre: str
    apellidos: str
```

```python
# usuarios/domain/services/social_login.py — qué pasa a la vuelta del proveedor (módulo 91)
from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
from usuarios.domain.exceptions.email_no_verificado_exception import EmailNoVerificadoException
from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
from usuarios.domain.vo.crear_cuenta import CrearCuenta
from usuarios.domain.vo.entrar import Entrar
from usuarios.domain.vo.perfil_externo import PerfilExterno


def decidir_entrada(
    perfil: PerfilExterno, *, dueno: int | None, existe_cuenta_con_su_email: bool
) -> Entrar | CrearCuenta:
    """Entrar con un proveedor desde la pantalla de login.

    1. La identidad ya es de una cuenta → esa cuenta (sin mirar el email: puede haber cambiado en el proveedor).
    2. Si no, hace falta un email VERIFICADO por el proveedor: sin él, cualquiera podría crear una cuenta de GitHub con
       tu email (sin verificarlo) y que Gastos le diera algo tuyo.
    3. Ya hay una cuenta de Gastos con ese email → NO se vincula sola (CuentaYaExisteException): que lo haga su dueño,
       desde dentro (entrando como siempre), en «Métodos de acceso». Vincular por email confía la cuenta entera a la
       verificación de email del proveedor (y a un dominio caducado que alguien vuelve a registrar).
    4. Si no hay ninguna → una cuenta nueva, ya activa (el proveedor ha verificado el email) y sin contraseña.
    """
    if dueno is not None:
        return Entrar(dueno)
    if not perfil.email or not perfil.email_verificado:
        raise EmailNoVerificadoException(proveedor=perfil.proveedor.nombre)
    if existe_cuenta_con_su_email:
        raise CuentaYaExisteException(proveedor=perfil.proveedor.nombre)
    return CrearCuenta(perfil.email, perfil.nombre, perfil.apellidos)


def decidir_vinculo(perfil: PerfilExterno, *, usuario_id: int, dueno: int | None, sub_actual: str | None) -> bool:
    """Vincular un proveedor a MI cuenta (ya he entrado). El email da igual: lo que prueba que la cuenta del proveedor
    es mía es que acabo de entrar en ella. Devuelve si hay que guardar algo (False: ya estaba vinculada)."""
    if dueno is not None and dueno != usuario_id:
        raise IdentidadDeOtraCuentaException(proveedor=perfil.proveedor.nombre)
    if dueno == usuario_id:
        return False
    if sub_actual is not None:  # ya tengo OTRA cuenta de este proveedor
        raise ProveedorYaVinculadoException(proveedor=perfil.proveedor.nombre)
    return True
```

```python
# usuarios/domain/vo/metodos_de_acceso.py — que nadie se quede sin forma de entrar (módulo 91)
from dataclasses import dataclass, replace

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.identidad_no_vinculada_exception import IdentidadNoVinculadaException
from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoMetodoDeAccesoException


@dataclass(frozen=True, slots=True)
class MetodosDeAcceso:
    """Las formas de entrar de una cuenta: su contraseña (si tiene) y sus identidades externas."""

    contrasena: bool
    proveedores: frozenset[Proveedor]

    def sin(self, proveedor: Proveedor) -> "MetodosDeAcceso":
        if proveedor not in self.proveedores:
            raise IdentidadNoVinculadaException()
        quedan = replace(self, proveedores=self.proveedores - {proveedor})
        if not quedan.contrasena and not quedan.proveedores:
            raise UltimoMetodoDeAccesoException()
        return quedan
```

- **`PerfilExterno`**: lo que el *adapter* devuelve cuando ya ha comprobado todo. El email se normaliza como el de una cuenta (módulo 88: todo en minúsculas) y, si no es un email, se descarta: no sirve para nada.
- **`TransaccionSocial`**: lo que se recuerda entre la ida y la vuelta. Es del dominio porque las interfaces la usan, pero no sabe nada de *cookies* ni de cachés.
- **`destino_seguro`**: el *open redirect* se corta al **empezar** (lo que se guarda ya es seguro). Rutas relativas que empiezan por una sola `/`; `//otra.com` es una URL de otro dominio para el navegador (*protocol-relative*), y algunos navegadores tratan `/\` como `//`.
- **`decidir_entrada` y `decidir_vinculo`** (`domain/services/social_login.py`): las dos políticas de §4, funciones puras con sus excepciones; la primera devuelve un `Entrar` o un `CrearCuenta`. `decidir_vinculo` no mira el email a propósito.
- **`MetodosDeAcceso`**: un *value object* con una regla (no quedarse sin forma de entrar), como `Movimiento` en el módulo 87.

### 10.2 Las excepciones, con su código

```diff
diff --git a/backend/usuarios/domain/exceptions/acceso_cancelado_exception.py b/backend/usuarios/domain/exceptions/acceso_cancelado_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/acceso_cancelado_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/acceso_cancelado_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class AccesoCanceladoException(DominioException):
+    codigo = "acceso_cancelado"
+    status = 400
+    mensaje = "Has cancelado el inicio de sesión."
diff --git a/backend/usuarios/domain/exceptions/cuenta_desactivada_exception.py b/backend/usuarios/domain/exceptions/cuenta_desactivada_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/cuenta_desactivada_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/cuenta_desactivada_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class CuentaDesactivadaException(DominioException):
+    codigo = "cuenta_desactivada"
+    status = 403
+    mensaje = "Esta cuenta está desactivada."
diff --git a/backend/usuarios/domain/exceptions/cuenta_ya_existe_exception.py b/backend/usuarios/domain/exceptions/cuenta_ya_existe_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/cuenta_ya_existe_exception.py
@@ -0,0 +1,12 @@
+# usuarios/domain/exceptions/cuenta_ya_existe_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class CuentaYaExisteException(DominioException):
+    codigo = "cuenta_existente"
+    status = 409
+    # El mismo para una cuenta con contraseña y para un registro sin completar: no se revela cuál es
+    mensaje = (
+        "Ya hay una cuenta con ese email: entra como siempre y vincula el proveedor desde «Métodos de acceso». "
+        "Si no terminaste el registro, ábrelo desde el correo que te enviamos."
+    )
diff --git a/backend/usuarios/domain/exceptions/email_no_verificado_exception.py b/backend/usuarios/domain/exceptions/email_no_verificado_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/email_no_verificado_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/email_no_verificado_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class EmailNoVerificadoException(DominioException):
+    codigo = "email_no_verificado"
+    status = 403
+    mensaje = "Tu cuenta del proveedor no tiene un email verificado."
diff --git a/backend/usuarios/domain/exceptions/estado_no_valido_exception.py b/backend/usuarios/domain/exceptions/estado_no_valido_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/estado_no_valido_exception.py
@@ -0,0 +1,11 @@
+# usuarios/domain/exceptions/estado_no_valido_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class EstadoNoValidoException(DominioException):
+    """Sin la cookie del inicio de sesión, con otro `state`, caducada o ya usada: esta vuelta no es de una petición
+    que hayamos empezado aquí (o ya se usó)."""
+
+    codigo = "estado_no_valido"
+    status = 400
+    mensaje = "El inicio de sesión ha caducado o no se empezó aquí. Vuelve a intentarlo."
diff --git a/backend/usuarios/domain/exceptions/identidad_de_otra_cuenta_exception.py b/backend/usuarios/domain/exceptions/identidad_de_otra_cuenta_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/identidad_de_otra_cuenta_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/identidad_de_otra_cuenta_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class IdentidadDeOtraCuentaException(DominioException):
+    codigo = "identidad_de_otra_cuenta"
+    status = 409
+    mensaje = "Esa cuenta del proveedor ya está vinculada a otro usuario de Gastos."
diff --git a/backend/usuarios/domain/exceptions/identidad_no_vinculada_exception.py b/backend/usuarios/domain/exceptions/identidad_no_vinculada_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/identidad_no_vinculada_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/identidad_no_vinculada_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class IdentidadNoVinculadaException(DominioException):
+    codigo = "identidad_no_vinculada"
+    status = 404
+    mensaje = "No tienes vinculado ese proveedor."
diff --git a/backend/usuarios/domain/exceptions/login_social_no_valido_exception.py b/backend/usuarios/domain/exceptions/login_social_no_valido_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/login_social_no_valido_exception.py
@@ -0,0 +1,10 @@
+# usuarios/domain/exceptions/login_social_no_valido_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class LoginSocialNoValidoException(DominioException):
+    """El proveedor no ha dado una respuesta en la que se pueda confiar (code rechazado, ID token no válido…)."""
+
+    codigo = "login_social_no_valido"
+    status = 400
+    mensaje = "No se ha podido completar el inicio de sesión con el proveedor. Vuelve a intentarlo."
diff --git a/backend/usuarios/domain/exceptions/proveedor_no_disponible_exception.py b/backend/usuarios/domain/exceptions/proveedor_no_disponible_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/proveedor_no_disponible_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/proveedor_no_disponible_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class ProveedorNoDisponibleException(DominioException):
+    codigo = "proveedor_no_disponible"
+    status = 404
+    mensaje = "Ese proveedor no está disponible."
diff --git a/backend/usuarios/domain/exceptions/proveedor_ya_vinculado_exception.py b/backend/usuarios/domain/exceptions/proveedor_ya_vinculado_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/proveedor_ya_vinculado_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/proveedor_ya_vinculado_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class ProveedorYaVinculadoException(DominioException):
+    codigo = "proveedor_ya_vinculado"
+    status = 409
+    mensaje = "Ya tienes vinculada otra cuenta de ese proveedor: desvincúlala antes."
diff --git a/backend/usuarios/domain/exceptions/ultimo_metodo_de_acceso_exception.py b/backend/usuarios/domain/exceptions/ultimo_metodo_de_acceso_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/ultimo_metodo_de_acceso_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/ultimo_metodo_de_acceso_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class UltimoMetodoDeAccesoException(DominioException):
+    codigo = "ultimo_metodo_de_acceso"
+    status = 409
+    mensaje = "Es tu única forma de entrar: establece una contraseña o vincula otro proveedor antes de quitarla."
diff --git a/backend/usuarios/domain/exceptions/ya_tiene_contrasena_exception.py b/backend/usuarios/domain/exceptions/ya_tiene_contrasena_exception.py
--- /dev/null
+++ b/backend/usuarios/domain/exceptions/ya_tiene_contrasena_exception.py
@@ -0,0 +1,8 @@
+# usuarios/domain/exceptions/ya_tiene_contrasena_exception.py (módulo 91)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class YaTieneContrasenaException(DominioException):
+    codigo = "ya_tiene_contrasena"
+    status = 409
+    mensaje = "Tu cuenta ya tiene contraseña."
```

Una por archivo, y cada una tiene un `codigo`: en la API (desvincular, establecer contraseña) sale con el formato de error de siempre (módulo 38); en la vuelta del proveedor, que es una navegación y no una llamada de la SPA, viaja a la SPA como `?error_social=<codigo>` (§13.2).

### 10.3 Las interfaces

```python
# usuarios/domain/vo/par_de_tokens.py — lo que recibe la SPA al entrar, con contraseña o con un proveedor (módulos 35 y 91)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ParDeTokens:
    access: str  # JWT de 10 minutos: la SPA lo guarda en memoria
    refresh: str  # rota en cada uso: va en la cookie HttpOnly que solo viaja a /api/v1/auth/
```

```python
# usuarios/application/ports/i_proveedor_identidad.py — un proveedor de identidad: Google, GitHub, Apple… (módulo 91)
from abc import ABC, abstractmethod

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial


class IProveedorIdentidad(ABC):
    """Un proveedor de identidad (Google, GitHub, Apple…). El adapter habla su protocolo (OIDC u OAuth 2.0) y devuelve
    un perfil ya comprobado: los tokens del proveedor no salen de él (ni a la SPA ni a la base de datos)."""

    proveedor: Proveedor
    modo_respuesta: str | None = None  # cómo vuelve el navegador: en la query (None) o con un POST ("form_post")

    def usa_pkce(self) -> bool:
        """Si la ida llevará PKCE. Se decide una vez, al empezar, y se guarda en la transacción."""
        return True

    @abstractmethod
    def url_de_autorizacion(self, transaccion: TransaccionSocial) -> str:
        """Adónde mandar el navegador: el authorization endpoint con state, nonce y, si lo admite, PKCE."""

    @abstractmethod
    def completar(self, transaccion: TransaccionSocial, parametros: dict[str, str]) -> PerfilExterno:
        """`parametros`: los de la vuelta (el code; en Apple, también `user`). Canjea el code y comprueba la respuesta.
        Si algo no cuadra: LoginSocialNoValidoException."""
```

```python
# usuarios/application/ports/i_proveedores.py — los proveedores configurados (módulo 91)
from abc import ABC, abstractmethod

from usuarios.application.ports.i_proveedor_identidad import IProveedorIdentidad
from usuarios.domain.enums.proveedor import Proveedor


class IProveedores(ABC):
    @abstractmethod
    def disponibles(self) -> list[Proveedor]:
        """Los configurados (con client_id), en el orden en que se ofrecen."""

    @abstractmethod
    def de(self, proveedor: Proveedor) -> IProveedorIdentidad:
        """ProveedorNoDisponibleException si no está configurado."""
```

```python
# usuarios/application/ports/i_transacciones.py — la transacción del social login, entre la ida y la vuelta (módulo 91)
from abc import ABC, abstractmethod

from usuarios.domain.vo.transaccion_social import TransaccionSocial


class ITransacciones(ABC):
    @abstractmethod
    def guardar(self, transaccion: TransaccionSocial) -> str:
        """La guarda unos minutos y devuelve una clave aleatoria (para la cookie del navegador)."""

    @abstractmethod
    def consumir(self, clave: str) -> TransaccionSocial | None:
        """La transacción de esa clave, UNA vez: la segunda, None. Caducada o inventada: None."""
```

```python
# usuarios/application/ports/i_tokens.py (módulo 91)
from abc import ABC, abstractmethod

from usuarios.domain.vo.par_de_tokens import ParDeTokens


class ITokens(ABC):
    @abstractmethod
    def emitir(self, usuario_id: int) -> ParDeTokens:
        """El par de tokens de la SPA (módulo 35). Anota el último login."""
```

```python
# usuarios/domain/repositories/i_identidad_command_repository.py — las identidades externas de cada cuenta (módulo 91)
from abc import ABC, abstractmethod

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.vo.perfil_externo import PerfilExterno


class IIdentidadCommandRepository(ABC):
    """Las identidades externas vinculadas a cada cuenta: (proveedor, sub) → usuario."""

    @abstractmethod
    def dueno(self, proveedor: Proveedor, sub: str) -> int | None: ...

    @abstractmethod
    def de_usuario(self, usuario_id: int) -> dict[Proveedor, str]:
        """Proveedor → sub, de las vinculadas a esa cuenta."""

    @abstractmethod
    def vincular(self, usuario_id: int, perfil: PerfilExterno) -> None:
        """Dos a la vez: IdentidadDeOtraCuentaException (ese sub ya es de otro) o ProveedorYaVinculadoException (ya
        tiene uno)."""

    @abstractmethod
    def anotar_uso(self, proveedor: Proveedor, sub: str) -> None: ...

    @abstractmethod
    def desvincular(self, usuario_id: int, proveedor: Proveedor) -> None: ...
```

```diff
diff --git a/backend/usuarios/domain/repositories/i_cuenta_command_repository.py b/backend/usuarios/domain/repositories/i_cuenta_command_repository.py
--- a/backend/usuarios/domain/repositories/i_cuenta_command_repository.py
+++ b/backend/usuarios/domain/repositories/i_cuenta_command_repository.py
@@ -1,3 +1,3 @@
-# usuarios/domain/repositories/i_cuenta_command_repository.py — lo que las cuentas necesitan de Django auth (módulo 88)
+# usuarios/domain/repositories/i_cuenta_command_repository.py — lo que las cuentas necesitan de Django auth (módulos 88 y 91)
 from abc import ABC, abstractmethod
 
@@ -30,2 +30,18 @@ class ICuentaCommandRepository(ABC):
     def cambiar_contrasena(self, usuario_id: int, password: str) -> None:
         """Con hash. Cambiarla invalida los enlaces de recuperación ya enviados (el token depende del hash)."""
+
+    # Módulo 91: las cuentas que llegan de un proveedor
+    @abstractmethod
+    def crear_verificada(self, *, email: str, nombre: str, apellidos: str) -> int:
+        """Una cuenta ACTIVA (el proveedor ha verificado el email) y sin contraseña. Email repetido a la vez:
+        EmailYaRegistradoException."""
+
+    @abstractmethod
+    def activa(self, usuario_id: int) -> bool: ...
+
+    @abstractmethod
+    def tiene_contrasena(self, usuario_id: int) -> bool: ...
+
+    @abstractmethod
+    def bloquear(self, usuario_id: int) -> None:
+        """Hasta el final de la transacción, nadie más cambia las formas de entrar de esta cuenta."""
```

```python
# usuarios/domain/repositories/i_acceso_query_service.py — lectura: las formas de entrar (módulo 91)
from abc import ABC, abstractmethod

from usuarios.domain.read_models.acceso import Acceso


class IAccesoQueryService(ABC):
    @abstractmethod
    def de_usuario(self, usuario_id: int) -> Acceso:
        """Las formas de entrar de una cuenta, para la pantalla «Métodos de acceso»."""
```

Cuatro *ports* nuevos en `application/ports/`, todos con dos implementaciones (la de Django o la del proveedor, y el *fake*): `IProveedorIdentidad` (un *adapter* por proveedor) e `IProveedores` (los configurados), `ITransacciones` e `ITokens` (simplejwt). En el dominio, el *command repository* de las identidades (`IIdentidadCommandRepository`) y un *query service* para leer las formas de entrar de una cuenta (`IAccesoQueryService`, con sus *read models* `Acceso` e `IdentidadVinculada`). Y `ICuentaCommandRepository` crece: crear una cuenta ya verificada y sin contraseña, saber si está activa o tiene contraseña y bloquearla.

Los dos *read models* son lo que lee la pantalla «Métodos de acceso», sin lógica. `desde` es cuándo se vinculó: en la tabla se llama `creada` (§12.4), y el *query service* lo pasa por posición:

```python
# usuarios/domain/read_models/identidad_vinculada.py — una forma de entrar de la cuenta (módulo 91)
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class IdentidadVinculada:
    proveedor: str
    nombre: str  # "Google"
    email: str  # el que dio el proveedor al vincularla (para reconocerla: "ana@gmail.com")
    desde: datetime
    ultimo_uso: datetime | None
```

```python
# usuarios/domain/read_models/acceso.py — las formas de entrar de una cuenta (módulo 91)
from dataclasses import dataclass

from usuarios.domain.read_models.identidad_vinculada import IdentidadVinculada


@dataclass(frozen=True, slots=True)
class Acceso:
    contrasena: bool
    identidades: tuple[IdentidadVinculada, ...] = ()
```

### 10.4 Una cuenta sin contraseña también se puede desactivar

Hasta este módulo, una cuenta inactiva y sin contraseña solo podía ser un registro a medias: alguien dio su email y aún no eligió contraseña (módulo 35). Por eso `EstadoCuenta.de()` la daba por `PENDIENTE`, y «Recuperar contraseña» o «Registro» le mandaban el enlace de completar el registro. Desde el 91 hay cuentas **activas** sin contraseña: las que nacen de un proveedor. Si soporte desactiva una, queda «inactiva y sin contraseña», y con la regla del módulo 35 cualquiera con acceso a ese buzón la reactivaría eligiendo una contraseña. La diferencia es si la cuenta tiene **otra forma de entrar**: un proveedor vinculado (el módulo 92 añadirá la *passkey*):

```diff
diff --git a/backend/usuarios/domain/enums/estado_cuenta.py b/backend/usuarios/domain/enums/estado_cuenta.py
--- a/backend/usuarios/domain/enums/estado_cuenta.py
+++ b/backend/usuarios/domain/enums/estado_cuenta.py
@@ -1,4 +1,4 @@
-# usuarios/domain/enums/estado_cuenta.py — el estado de una cuenta de usuario (módulos 35 y 88)
+# usuarios/domain/enums/estado_cuenta.py — el estado de una cuenta de usuario (módulos 35, 88 y 91)
 from enum import StrEnum
 
 
@@ -10,7 +10,10 @@ class EstadoCuenta(StrEnum):
     DESACTIVADA = "desactivada"  # por soporte: ni el registro ni la recuperación la reactivan
 
     @classmethod
-    def de(cls, *, activa: bool, con_contrasena: bool) -> "EstadoCuenta":
+    def de(cls, *, activa: bool, con_contrasena: bool, con_otro_acceso: bool) -> "EstadoCuenta":
+        """con_otro_acceso: un proveedor social vinculado. Desde el módulo 91 una cuenta activa
+        puede no tener contraseña: si soporte la desactiva, "inactiva y sin contraseña" ya no basta para
+        decir que es un registro sin completar, y el enlace de completarlo la reactivaría."""
         if activa:
             return cls.ACTIVA
-        return cls.DESACTIVADA if con_contrasena else cls.PENDIENTE
+        return cls.DESACTIVADA if con_contrasena or con_otro_acceso else cls.PENDIENTE
diff --git a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
--- a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
+++ b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
@@ -16,7 +16,11 @@ class CuentaCommandRepositoryORM(ICuentaCommandRepository):
 
     def estado(self, usuario_id):
         usuario = self.Usuario.objects.get(pk=usuario_id)
-        return EstadoCuenta.de(activa=usuario.is_active, con_contrasena=usuario.has_usable_password())
+        return EstadoCuenta.de(
+            activa=usuario.is_active,
+            con_contrasena=usuario.has_usable_password(),
+            con_otro_acceso=usuario.identidades.exists(),
+        )
 
     def crear_pendiente(self, *, email, nombre, apellidos):
         try:
```

Lo comprueba `test_una_cuenta_social_desactivada_no_se_reactiva_por_la_recuperacion`: entra con Google, la desactiva y pide recuperar la contraseña y registrarse: ningún correo, y la cuenta sigue inactiva y sin contraseña.

## 11. La aplicación

### 11.1 El *social login*

```python
# usuarios/application/empezar_login_social_use_case/dtos/empezar_login_social_input_dto.py (módulo 91)
from dataclasses import dataclass

from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor


@dataclass(frozen=True)
class EmpezarLoginSocialInputDTO:
    proveedor: Proveedor
    proposito: Proposito = Proposito.ENTRAR
    volver: str | None = None  # ENTRAR: la ruta de la SPA a la que volver
    usuario_id: int | None = None  # VINCULAR: quién (ya autenticado)
```

```python
# usuarios/application/empezar_login_social_use_case/dtos/ida_al_proveedor_output_dto.py (módulo 91)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IdaAlProveedorOutputDTO:
    url: str  # adónde mandar el navegador
    clave: str  # la de la transacción: va en una cookie HttpOnly de ese navegador
    form_post: bool = False  # el proveedor vuelve con un POST (Apple): la cookie necesita SameSite=None
```

```python
# usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py — la ida al proveedor (módulo 91)
#
# Gastos es aquí el CLIENTE (Relying Party): manda el navegador al proveedor y, a la vuelta, canjea el code desde el
# servidor (patrón BFF: los tokens del proveedor nunca llegan al navegador). Los use cases no saben de OIDC ni de HTTP:
# eso lo hacen los adapters (infrastructure/providers); aquí, el orden de las comprobaciones y las reglas del dominio.
import secrets

from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
    EmpezarLoginSocialInputDTO,
)
from usuarios.application.empezar_login_social_use_case.dtos.ida_al_proveedor_output_dto import (
    IdaAlProveedorOutputDTO,
)
from usuarios.application.empezar_login_social_use_case.i_empezar_login_social_use_case import (
    IEmpezarLoginSocialUseCase,
)
from usuarios.application.ports.i_proveedores import IProveedores
from usuarios.application.ports.i_transacciones import ITransacciones
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.services.destino_seguro import destino_seguro
from usuarios.domain.vo.transaccion_social import TransaccionSocial


class EmpezarLoginSocialUseCase(IEmpezarLoginSocialUseCase):
    def __init__(self, *, proveedores: IProveedores, transacciones: ITransacciones):
        self.proveedores, self.transacciones = proveedores, transacciones

    def ejecutar(self, entrada: EmpezarLoginSocialInputDTO) -> IdaAlProveedorOutputDTO:
        if (entrada.proposito is Proposito.VINCULAR) != (entrada.usuario_id is not None):
            raise ValueError("Vincular es para un usuario concreto, y solo vincular")
        proveedor = self.proveedores.de(entrada.proveedor)
        transaccion = TransaccionSocial(
            proveedor=entrada.proveedor,
            state=secrets.token_urlsafe(32),  # 256 bits: imposibles de adivinar
            nonce=secrets.token_urlsafe(32),
            code_verifier=secrets.token_urlsafe(64),  # 86 caracteres (RFC 7636: entre 43 y 128)
            proposito=entrada.proposito,
            volver=destino_seguro(entrada.volver),
            usuario_id=entrada.usuario_id,
            pkce=proveedor.usa_pkce(),  # la vuelta canjea según lo que pidió la ida
        )
        return IdaAlProveedorOutputDTO(
            proveedor.url_de_autorizacion(transaccion),
            self.transacciones.guardar(transaccion),
            form_post=proveedor.modo_respuesta == "form_post",
        )
```

```python
# usuarios/application/completar_login_social_use_case/dtos/completar_login_social_input_dto.py (módulo 91)
from dataclasses import dataclass

from usuarios.domain.enums.proveedor import Proveedor


@dataclass(frozen=True)
class CompletarLoginSocialInputDTO:
    proveedor: Proveedor
    clave: str | None  # la de la cookie (sin cookie: None)
    parametros: dict[str, str]  # los de la vuelta: state, code, error… (Apple: también `user`)
```

```python
# usuarios/application/completar_login_social_use_case/dtos/login_social_completado_output_dto.py (módulo 91)
from dataclasses import dataclass

from usuarios.domain.enums.proposito import Proposito


@dataclass(frozen=True, slots=True)
class LoginSocialCompletadoOutputDTO:
    usuario_id: int
    proposito: Proposito
    volver: str
    cuenta_nueva: bool = False
```

```python
# usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py — la vuelta del proveedor (módulo 91)
import hmac
import logging

from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.exceptions.dominio_exception import DominioException
from usuarios.application.completar_login_social_use_case.dtos.completar_login_social_input_dto import (
    CompletarLoginSocialInputDTO,
)
from usuarios.application.completar_login_social_use_case.dtos.login_social_completado_output_dto import (
    LoginSocialCompletadoOutputDTO,
)
from usuarios.application.completar_login_social_use_case.i_completar_login_social_use_case import (
    ICompletarLoginSocialUseCase,
)
from usuarios.application.ports.i_proveedores import IProveedores
from usuarios.application.ports.i_transacciones import ITransacciones
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.exceptions.acceso_cancelado_exception import AccesoCanceladoException
from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
from usuarios.domain.exceptions.estado_no_valido_exception import EstadoNoValidoException
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
from usuarios.domain.services.social_login import decidir_entrada, decidir_vinculo
from usuarios.domain.vo.crear_cuenta import CrearCuenta
from usuarios.domain.vo.entrar import Entrar
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial

logger = logging.getLogger(__name__)
# Lo que el proveedor dice cuando la PERSONA ha dicho que no (RFC 6749 §4.1.2.1; Apple, el suyo). El resto, un fallo
CANCELACIONES = frozenset({"access_denied", "user_cancelled_authorize"})


class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
    def __init__(
        self,
        *,
        proveedores: IProveedores,
        transacciones: ITransacciones,
        identidades: IIdentidadCommandRepository,
        cuentas: ICuentaCommandRepository,
        uow: IUnidadDeTrabajo,
    ):
        self.proveedores, self.transacciones, self.identidades = proveedores, transacciones, identidades
        self.cuentas, self.uow = cuentas, uow

    def ejecutar(self, entrada: CompletarLoginSocialInputDTO) -> LoginSocialCompletadoOutputDTO:
        transaccion = self._transaccion(entrada)
        try:
            if (error := entrada.parametros.get("error")) is not None:
                if error in CANCELACIONES:  # la persona ha dicho que no en el proveedor
                    raise AccesoCanceladoException()
                # server_error, invalid_scope, un redirect_uri_mismatch de configuración…: no es la persona. Al log
                # el error y su descripción (nunca el state ni el code), y a ella, "no se ha podido"
                logger.warning(
                    "%s devuelve error=%r: %s",
                    transaccion.proveedor,
                    error,
                    entrada.parametros.get("error_description", ""),
                )
                raise LoginSocialNoValidoException()
            perfil = self.proveedores.de(transaccion.proveedor).completar(transaccion, entrada.parametros)
            with self.uow:
                if transaccion.proposito is Proposito.VINCULAR:
                    return self._vincular(transaccion, perfil)
                return self._entrar(transaccion, perfil)
        except DominioException as error:
            error.contexto["proposito"] = transaccion.proposito  # el adapter de entrada decide adónde volver
            raise

    def _transaccion(self, entrada: CompletarLoginSocialInputDTO) -> TransaccionSocial:
        # Se consume ANTES de comprobar nada: una transacción, un intento (también si esta vuelta es falsa)
        transaccion = self.transacciones.consumir(entrada.clave) if entrada.clave else None
        state = entrada.parametros.get("state", "")
        if (
            transaccion is None
            or transaccion.proveedor is not entrada.proveedor
            or not hmac.compare_digest(transaccion.state.encode(), state.encode())  # en tiempo constante
        ):
            raise EstadoNoValidoException()
        return transaccion

    def _entrar(self, transaccion: TransaccionSocial, perfil: PerfilExterno) -> LoginSocialCompletadoOutputDTO:
        dueno = self.identidades.dueno(perfil.proveedor, perfil.sub)
        existe = dueno is None and perfil.email is not None and self.cuentas.por_email(perfil.email) is not None
        match decidir_entrada(perfil, dueno=dueno, existe_cuenta_con_su_email=existe):
            case Entrar(usuario_id):
                self.identidades.anotar_uso(perfil.proveedor, perfil.sub)
                return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.ENTRAR, transaccion.volver)
            case CrearCuenta(email, nombre, apellidos):
                try:
                    usuario_id = self.cuentas.crear_verificada(email=email, nombre=nombre, apellidos=apellidos)
                except EmailYaRegistradoException:  # otra petición la ha creado a la vez (contraseña u otro proveedor)
                    raise CuentaYaExisteException(proveedor=perfil.proveedor.nombre) from None
                self.identidades.vincular(usuario_id, perfil)
                return LoginSocialCompletadoOutputDTO(
                    usuario_id, Proposito.ENTRAR, transaccion.volver, cuenta_nueva=True
                )

    def _vincular(self, transaccion: TransaccionSocial, perfil: PerfilExterno) -> LoginSocialCompletadoOutputDTO:
        usuario_id = transaccion.usuario_id
        dueno = self.identidades.dueno(perfil.proveedor, perfil.sub)
        actual = self.identidades.de_usuario(usuario_id).get(perfil.proveedor)
        if decidir_vinculo(perfil, usuario_id=usuario_id, dueno=dueno, sub_actual=actual):
            self.identidades.vincular(usuario_id, perfil)
        return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.VINCULAR, transaccion.volver)
```

El orden de `CompletarLoginSocialUseCase` es el de la seguridad:

1. **La transacción, antes que nada, y se consume**: si no está (sin *cookie*, caducada, inventada, ya usada), si es de otro proveedor o si el `state` no coincide (`hmac.compare_digest`: en tiempo constante), `EstadoNoValidoException`, **sin llamar al proveedor**. Una transacción, un intento: también si esta vuelta era falsa.
2. **Si la vuelta trae `error`**: si es `access_denied` (o `user_cancelled_authorize`, el de Apple), la persona ha dicho que no: `AccesoCanceladoException`. Cualquier otro (`server_error`, `temporarily_unavailable`, `invalid_scope`, el `redirect_uri_mismatch` de una consola mal configurada) no es cosa suya: `LoginSocialNoValidoException` y un `logger.warning` con el `error` y su `error_description` (nunca el `state` ni el `code`). Si no, el primer despliegue con la consola de Google mal configurada diría "Has cancelado" sin dejar rastro.
3. **El *adapter*** canjea el *code* y comprueba la respuesta; devuelve un `PerfilExterno` o `LoginSocialNoValidoException`.
4. **La decisión del dominio**, dentro de la transacción de la base de datos.

Si algo falla después de leer la transacción, el error lleva el **propósito** en su contexto: el *adapter* de entrada vuelve a la pantalla de *login* o a «Métodos de acceso» según de dónde salió la persona. Y si dos vueltas crean a la vez una cuenta con el mismo email (una con la contraseña, otra con Google), la *constraint* lo resuelve y el perdedor recibe `CuentaYaExisteException`.

### 11.2 Abrir la sesión: el único sitio

```python
# usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py (módulo 91)
from dataclasses import dataclass


@dataclass(frozen=True)
class IniciarSesionInputDTO:
    usuario_id: int
```

```python
# usuarios/application/iniciar_sesion_use_case/dtos/par_de_tokens_output_dto.py (módulo 91)
from dataclasses import dataclass

from usuarios.domain.vo.par_de_tokens import ParDeTokens


@dataclass(frozen=True, slots=True)
class ParDeTokensOutputDTO:
    access: str
    refresh: str

    @classmethod
    def desde_vo(cls, tokens: ParDeTokens) -> "ParDeTokensOutputDTO":
        return cls(access=tokens.access, refresh=tokens.refresh)
```

```python
# usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py — abrir una sesión de la SPA (módulos 35 y 91)
#
# El ÚNICO sitio donde se emiten los tokens de la SPA, se entre como se entre: con la contraseña (LoginView) o con un
# proveedor (la vuelta del social login, tras CompletarLoginSocialUseCase). Autenticar (¿quién es?) y abrir la sesión
# (¿qué se le da?) son dos pasos: lo que haya que exigir antes de dar los tokens se pone aquí, una vez.
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.application.iniciar_sesion_use_case.dtos.par_de_tokens_output_dto import ParDeTokensOutputDTO
from usuarios.application.iniciar_sesion_use_case.i_iniciar_sesion_use_case import IIniciarSesionUseCase
from usuarios.application.ports.i_tokens import ITokens
from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class IniciarSesionUseCase(IIniciarSesionUseCase):
    def __init__(self, *, cuentas: ICuentaCommandRepository, tokens: ITokens):
        self.cuentas, self.tokens = cuentas, tokens

    def ejecutar(self, entrada: IniciarSesionInputDTO) -> ParDeTokensOutputDTO:
        if not self.cuentas.activa(entrada.usuario_id):  # desactivada por soporte: ni con la contraseña ni con Google
            raise CuentaDesactivadaException()
        return ParDeTokensOutputDTO.desde_vo(self.tokens.emitir(entrada.usuario_id))
```

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/login_view.py b/backend/usuarios/infrastructure/api/v1/views/login_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/login_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/login_view.py
@@ -1,10 +1,12 @@
-# usuarios/infrastructure/api/v1/views/login_view.py — adapter de entrada HTTP (simplejwt) (módulos 35 y 88)
+# usuarios/infrastructure/api/v1/views/login_view.py — adapter de entrada HTTP (simplejwt) (módulos 35, 88 y 91)
 from django.contrib.auth.signals import user_logged_in
 from rest_framework.exceptions import AuthenticationFailed
 from rest_framework.response import Response
-from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
+from rest_framework_simplejwt.serializers import TokenObtainSerializer
 
 from core.infrastructure.security.bloqueo_de_logins import respuesta_de_bloqueo
+from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.infrastructure import container
 from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
 
@@ -13,10 +15,10 @@ class LoginView(VistaPublicaAuth):
     throttle_scope = "login"  # 5/min (DEFAULT_THROTTLE_RATES)
 
     def post(self, request, **kwargs):
-        # campos: email (USERNAME_FIELD) y password. Con la request: django-axes cuenta los fallos (módulo 29)
-        serializer = TokenObtainPairSerializer(data=request.data, context={"request": request})
+        # 1. ¿Quién es? Campos: email (USERNAME_FIELD) y password. Malas, sin contraseña o inactiva → 401
+        credenciales = TokenObtainSerializer(data=request.data, context={"request": request})
         try:
-            serializer.is_valid(raise_exception=True)  # credenciales malas → 401
+            credenciales.is_valid(raise_exception=True)
         except AuthenticationFailed:
             # django-axes marca el bloqueo en ESTA request, la de DRF (envuelve la de Django): su middleware no lo
             # ve, así que el bloqueo lo responde la view
@@ -24,8 +26,9 @@ class LoginView(VistaPublicaAuth):
                 return respuesta_de_bloqueo(request)
             raise
         # simplejwt no llama a login(): se avisa con su signal (django-axes pone a cero los fallos de este email e IP)
-        user_logged_in.send(sender=type(serializer.user), request=request, user=serializer.user)
-        tokens = serializer.validated_data
-        response = Response({"access": tokens["access"]})
-        poner_cookie_refresh(response, tokens["refresh"])
+        user_logged_in.send(sender=type(credenciales.user), request=request, user=credenciales.user)
+        # 2. La sesión: el mismo sitio que tras un proveedor (vuelta_social_view.py), IniciarSesionUseCase
+        sesion = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(credenciales.user.pk))
+        response = Response({"access": sesion.access})
+        poner_cookie_refresh(response, sesion.refresh)
         return response
```

El *login* con contraseña se parte en los mismos dos pasos: `TokenObtainSerializer` (el de simplejwt **sin** emitir: solo `authenticate()` y la comprobación de cuenta activa, con el mismo 401 de siempre) e `IniciarSesionUseCase`. `TokenObtainPairSerializer` hace las dos cosas en un paso; con dos puertas, la segunda tiene que ser de Gastos, y la vuelta del *social login* la llama igual. Las dos ponen el *refresh* en su *cookie* con el mismo `poner_cookie_refresh` (`views/cookie_refresh.py`).

Una diferencia que es a propósito: solo el *login* con contraseña envía `user_logged_in`. Su único efecto aquí es que django-axes pone a cero los **fallos de contraseña** de ese email desde esa IP (`last_login` ya lo actualiza `TokensSimpleJWT.emitir`, para las dos puertas). Entrar con Google no prueba la contraseña, así que no debe borrar los intentos fallidos de alguien que la está adivinando. Si un día otra cosa escuchara esa *signal* para todo *login*, el sitio sería `IniciarSesionUseCase`, que es por donde pasan las dos.

Abrir una sesión no es renovarla. El *refresh* y `con_tokens_nuevos` (tras cambiar la contraseña, módulo 88, o establecerla, §13.2) dan un par nuevo a una sesión que ya existe y no pasan por aquí: no hay nadie nuevo que comprobar.

### 11.3 Desvincular, establecer contraseña, las consultas y el *composition root*

```python
# usuarios/application/desvincular_use_case/desvincular_use_case.py — quitar un proveedor de MI cuenta (módulo 91)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
from usuarios.application.desvincular_use_case.i_desvincular_use_case import IDesvincularUseCase
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso


class DesvincularUseCase(IDesvincularUseCase):
    def __init__(
        self, *, identidades: IIdentidadCommandRepository, cuentas: ICuentaCommandRepository, uow: IUnidadDeTrabajo
    ):
        self.identidades, self.cuentas, self.uow = identidades, cuentas, uow

    def ejecutar(self, entrada: DesvincularInputDTO) -> None:
        with self.uow:
            # Dos peticiones a la vez (quitar Google y quitar GitHub, las dos últimas) pasarían las dos la comprobación:
            # con la cuenta bloqueada, la segunda espera y ve lo que dejó la primera
            self.cuentas.bloquear(entrada.usuario_id)
            metodos = MetodosDeAcceso(
                contrasena=self.cuentas.tiene_contrasena(entrada.usuario_id),
                proveedores=frozenset(self.identidades.de_usuario(entrada.usuario_id)),
            )
            metodos.sin(entrada.proveedor)  # UltimoMetodoDeAccesoException, IdentidadNoVinculadaException
            self.identidades.desvincular(entrada.usuario_id, entrada.proveedor)
```

```python
# usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py (módulo 91)
from usuarios.application.establecer_contrasena_use_case.dtos.establecer_contrasena_input_dto import (
    EstablecerContrasenaInputDTO,
)
from usuarios.application.establecer_contrasena_use_case.i_establecer_contrasena_use_case import (
    IEstablecerContrasenaUseCase,
)
from usuarios.application.ports.i_politica_de_contrasenas import IPoliticaDeContrasenas
from usuarios.application.shared.contrasenas import exigir_politica
from usuarios.domain.exceptions.ya_tiene_contrasena_exception import YaTieneContrasenaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class EstablecerContrasenaUseCase(IEstablecerContrasenaUseCase):
    """Una cuenta creada con un proveedor no tiene contraseña. Ponerle una es añadir otra forma de entrar (y poder
    quitar después el proveedor). Si ya tiene, se cambia con CambiarContrasenaUseCase, que pide la actual."""

    def __init__(self, *, cuentas: ICuentaCommandRepository, politica: IPoliticaDeContrasenas):
        self.cuentas, self.politica = cuentas, politica

    def ejecutar(self, entrada: EstablecerContrasenaInputDTO) -> None:
        if self.cuentas.tiene_contrasena(entrada.usuario_id):
            raise YaTieneContrasenaException()
        exigir_politica(self.politica, entrada.nueva, "nueva", usuario_id=entrada.usuario_id)
        self.cuentas.cambiar_contrasena(entrada.usuario_id, entrada.nueva)
```

```python
# usuarios/application/obtener_acceso_use_case/dtos/acceso_output_dto.py (módulo 91)
from dataclasses import dataclass

from usuarios.application.obtener_acceso_use_case.dtos.identidad_vinculada_output_dto import (
    IdentidadVinculadaOutputDTO,
)
from usuarios.domain.read_models.acceso import Acceso


@dataclass(frozen=True, slots=True)
class AccesoOutputDTO:
    contrasena: bool
    identidades: tuple[IdentidadVinculadaOutputDTO, ...]

    @classmethod
    def desde_read_model(cls, rm: Acceso) -> "AccesoOutputDTO":
        return cls(rm.contrasena, tuple(IdentidadVinculadaOutputDTO.desde_read_model(i) for i in rm.identidades))
```

```python
# usuarios/application/obtener_acceso_use_case/obtener_acceso_use_case.py — «Métodos de acceso» (módulo 91)
from usuarios.application.obtener_acceso_use_case.dtos.acceso_output_dto import AccesoOutputDTO
from usuarios.application.obtener_acceso_use_case.dtos.obtener_acceso_input_dto import ObtenerAccesoInputDTO
from usuarios.application.obtener_acceso_use_case.i_obtener_acceso_use_case import IObtenerAccesoUseCase
from usuarios.domain.repositories.i_acceso_query_service import IAccesoQueryService


class ObtenerAccesoUseCase(IObtenerAccesoUseCase):
    """Las formas de entrar de MI cuenta: la contraseña (si tiene) y los proveedores vinculados."""

    def __init__(self, *, acceso: IAccesoQueryService):
        self.acceso = acceso

    def ejecutar(self, entrada: ObtenerAccesoInputDTO) -> AccesoOutputDTO:
        return AccesoOutputDTO.desde_read_model(self.acceso.de_usuario(entrada.usuario_id))
```

```python
# usuarios/application/listar_proveedores_use_case/listar_proveedores_use_case.py — con qué se puede entrar (módulo 91)
from usuarios.application.listar_proveedores_use_case.dtos.proveedor_output_dto import ProveedorOutputDTO
from usuarios.application.listar_proveedores_use_case.i_listar_proveedores_use_case import IListarProveedoresUseCase
from usuarios.application.ports.i_proveedores import IProveedores


class ListarProveedoresUseCase(IListarProveedoresUseCase):
    """Los proveedores configurados en este entorno, en el orden en que se ofrecen."""

    def __init__(self, *, proveedores: IProveedores):
        self.proveedores = proveedores

    def ejecutar(self) -> list[ProveedorOutputDTO]:
        return [ProveedorOutputDTO(p.value, p.nombre) for p in self.proveedores.disponibles()]
```

```diff
diff --git a/backend/usuarios/infrastructure/container.py b/backend/usuarios/infrastructure/container.py
--- a/backend/usuarios/infrastructure/container.py
+++ b/backend/usuarios/infrastructure/container.py
@@ -1,6 +1,12 @@
-# usuarios/infrastructure/container.py — composition root de las cuentas (módulo 88)
+# usuarios/infrastructure/container.py — composition root de las cuentas (módulos 88 y 91)
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
 from usuarios.application.cambiar_contrasena_use_case.cambiar_contrasena_use_case import CambiarContrasenaUseCase
 from usuarios.application.cambiar_contrasena_use_case.i_cambiar_contrasena_use_case import ICambiarContrasenaUseCase
+from usuarios.application.completar_login_social_use_case.completar_login_social_use_case import (
+    CompletarLoginSocialUseCase,
+)
+from usuarios.application.completar_login_social_use_case.i_completar_login_social_use_case import (
+    ICompletarLoginSocialUseCase,
+)
 from usuarios.application.completar_registro_use_case.completar_registro_use_case import CompletarRegistroUseCase
 from usuarios.application.completar_registro_use_case.i_completar_registro_use_case import ICompletarRegistroUseCase
@@ -11,4 +17,22 @@ from usuarios.application.confirmar_recuperacion_use_case.i_confirmar_recuperaci
     IConfirmarRecuperacionUseCase,
 )
+from usuarios.application.desvincular_use_case.desvincular_use_case import DesvincularUseCase
+from usuarios.application.desvincular_use_case.i_desvincular_use_case import IDesvincularUseCase
+from usuarios.application.empezar_login_social_use_case.empezar_login_social_use_case import EmpezarLoginSocialUseCase
+from usuarios.application.empezar_login_social_use_case.i_empezar_login_social_use_case import (
+    IEmpezarLoginSocialUseCase,
+)
+from usuarios.application.establecer_contrasena_use_case.establecer_contrasena_use_case import (
+    EstablecerContrasenaUseCase,
+)
+from usuarios.application.establecer_contrasena_use_case.i_establecer_contrasena_use_case import (
+    IEstablecerContrasenaUseCase,
+)
+from usuarios.application.iniciar_sesion_use_case.i_iniciar_sesion_use_case import IIniciarSesionUseCase
+from usuarios.application.iniciar_sesion_use_case.iniciar_sesion_use_case import IniciarSesionUseCase
+from usuarios.application.listar_proveedores_use_case.i_listar_proveedores_use_case import IListarProveedoresUseCase
+from usuarios.application.listar_proveedores_use_case.listar_proveedores_use_case import ListarProveedoresUseCase
+from usuarios.application.obtener_acceso_use_case.i_obtener_acceso_use_case import IObtenerAccesoUseCase
+from usuarios.application.obtener_acceso_use_case.obtener_acceso_use_case import ObtenerAccesoUseCase
 from usuarios.application.solicitar_recuperacion_use_case.i_solicitar_recuperacion_use_case import (
     ISolicitarRecuperacionUseCase,
@@ -22,6 +46,13 @@ from usuarios.infrastructure.auth.enlaces_django import EnlacesDjango
 from usuarios.infrastructure.auth.politica_de_contrasenas_django import PoliticaDeContrasenasDjango
 from usuarios.infrastructure.auth.sesiones_simple_jwt import SesionesSimpleJWT
+from usuarios.infrastructure.auth.tokens_simple_jwt import TokensSimpleJWT
+from usuarios.infrastructure.cache.transacciones_en_cache import TransaccionesEnCache
+from usuarios.infrastructure.database.repositories.acceso_query_service_orm import AccesoQueryServiceORM
 from usuarios.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM
+from usuarios.infrastructure.database.repositories.identidad_command_repository_orm import (
+    IdentidadCommandRepositoryORM,
+)
 from usuarios.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
+from usuarios.infrastructure.providers.proveedores_configurados import ProveedoresConfigurados
 
 
@@ -67,2 +98,41 @@ def cambiar_contrasena() -> ICambiarContrasenaUseCase:
         uow=UnidadDeTrabajoDjango(),
     )
+
+
+# ── Módulo 91: sesiones y social login ──
+
+
+def iniciar_sesion() -> IIniciarSesionUseCase:
+    return IniciarSesionUseCase(cuentas=CuentaCommandRepositoryORM(), tokens=TokensSimpleJWT())
+
+
+def listar_proveedores() -> IListarProveedoresUseCase:
+    return ListarProveedoresUseCase(proveedores=ProveedoresConfigurados())
+
+
+def empezar_login_social() -> IEmpezarLoginSocialUseCase:
+    return EmpezarLoginSocialUseCase(proveedores=ProveedoresConfigurados(), transacciones=TransaccionesEnCache())
+
+
+def completar_login_social() -> ICompletarLoginSocialUseCase:
+    return CompletarLoginSocialUseCase(
+        proveedores=ProveedoresConfigurados(),
+        transacciones=TransaccionesEnCache(),
+        identidades=IdentidadCommandRepositoryORM(),
+        cuentas=CuentaCommandRepositoryORM(),
+        uow=UnidadDeTrabajoDjango(),
+    )
+
+
+def desvincular() -> IDesvincularUseCase:
+    return DesvincularUseCase(
+        identidades=IdentidadCommandRepositoryORM(), cuentas=CuentaCommandRepositoryORM(), uow=UnidadDeTrabajoDjango()
+    )
+
+
+def establecer_contrasena() -> IEstablecerContrasenaUseCase:
+    return EstablecerContrasenaUseCase(cuentas=CuentaCommandRepositoryORM(), politica=PoliticaDeContrasenasDjango())
+
+
+def obtener_acceso() -> IObtenerAccesoUseCase:
+    return ObtenerAccesoUseCase(acceso=AccesoQueryServiceORM())
```

- **`DesvincularUseCase`** lee los métodos de la cuenta y luego borra uno: son dos pasos. Con `bloquear()` (`select_for_update`) dentro de la unidad de trabajo, dos peticiones a la vez no quitan los dos últimos (§4.3): la segunda espera y ve lo que dejó la primera.
- **`EstablecerContrasenaUseCase`** solo **añade** un método, así que no puede dejar la cuenta sin forma de entrar y no necesita el bloqueo. `exigir_politica` es la del módulo 88 (`application/shared/contrasenas.py`: los validadores de Django detrás de `IPoliticaDeContrasenas`), y `"nueva"` es el campo del formulario donde la SPA pinta los motivos.
- **Las dos consultas** (`ObtenerAccesoUseCase`, `ListarProveedoresUseCase`) no tienen reglas: leen y convierten a DTO.
- **El contenedor** crea los *adapters* en cada llamada porque no guardan estado: las transacciones y el *discovery* viven en la caché de Django (Redis) y los proveedores salen de `settings.SOCIAL_LOGIN`.

Lo que falta para que todo esto importe es de molde, como en el módulo 88, y no se repite aquí: los DTO de entrada (`DesvincularInputDTO(usuario_id, proveedor)`, `EstablecerContrasenaInputDTO(usuario_id, nueva)`, `ObtenerAccesoInputDTO(usuario_id)`), los de salida `ProveedorOutputDTO(id, nombre)` e `IdentidadVinculadaOutputDTO` (los mismos campos que su *read model* y un `desde_read_model` que los copia con `asdict`), y la interfaz de cada *use case* (`IDesvincularUseCase`, `IEstablecerContrasenaUseCase`, `IObtenerAccesoUseCase`, `IListarProveedoresUseCase`, `IEmpezarLoginSocialUseCase`, `ICompletarLoginSocialUseCase`): una `ABC` con su `ejecutar` abstracto, junto al *use case*.

## 12. Los *adapters* de los proveedores

### 12.1 Lo común: el canje del *code*

```python
# usuarios/infrastructure/providers/cliente_oauth.py — lo común a los proveedores: el canje del code (módulo 91)
#
# Gastos es un CONFIDENTIAL client (patrón BFF): el code se canjea desde el servidor, con el client secret, y los
# tokens del proveedor se quedan aquí: sirven para saber quién es la persona y se descartan al terminar la petición.
#
# Authlib, a nivel de protocolo (rfc6749, rfc7636, oidc.core), con el httpx del proyecto: sus integraciones de cliente
# HTTP (OAuth2Client) son para requests o para httpx2, y Gastos usa httpx (y respx en los tests) desde el módulo 74.
import logging

import httpx
from authlib.oauth2.auth import ClientAuth
from authlib.oauth2.rfc6749.parameters import prepare_grant_uri, prepare_token_request
from authlib.oauth2.rfc7636 import create_s256_code_challenge

from usuarios.application.ports.i_proveedor_identidad import IProveedorIdentidad
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.transaccion_social import TransaccionSocial

logger = logging.getLogger(__name__)
# Cada vuelta hace hasta cuatro llamadas (discovery, canje, JWKS…; con GitHub, canje, /user y /user/emails) DENTRO
# de la petición del navegador: con 10 s cada una, un proveedor lento tendría ocupado un worker 30-40 s. Como con la
# IA (módulo 74), tiempos cortos: 3 s para conectar y 5 s para el resto
TIMEOUT = httpx.Timeout(5.0, connect=3.0)


class ClienteOAuth(IProveedorIdentidad):
    """Un cliente OAuth 2.0 de un proveedor: arma la URL de autorización y canjea el code."""

    proveedor: Proveedor
    scope: str
    autenticacion = "client_secret_basic"  # cómo se autentica Gastos en el token endpoint (RFC 6749 §2.3.1)
    modo_respuesta: str | None = None  # cómo vuelve el navegador: en la query (None) o con un POST ("form_post")

    def __init__(self, *, client_id: str, client_secret: str = "", vuelta: str):
        self.client_id, self.client_secret, self.vuelta = client_id, client_secret, vuelta

    def _url(self, endpoint: str, transaccion: TransaccionSocial, *, pkce: bool, **extra) -> str:
        if pkce:  # S256: el challenge viaja por el navegador; el verifier, solo en el canje
            extra |= {"code_challenge": create_s256_code_challenge(transaccion.code_verifier)}
            extra |= {"code_challenge_method": "S256"}
        return prepare_grant_uri(endpoint, self.client_id, "code", self.vuelta, self.scope, transaccion.state, **extra)

    def _secreto(self) -> str:
        return self.client_secret

    def _canjear(self, token_endpoint: str, code: str | None, code_verifier: str | None) -> dict:
        """POST al token endpoint (back channel). Errores del proveedor (que GitHub da con un 200) → LoginSocialNoValidoException."""
        if not code:
            raise LoginSocialNoValidoException()
        # la MISMA redirect_uri que en la ida; el verifier, solo si se mandó su challenge
        cuerpo = prepare_token_request(
            "authorization_code", code=code, redirect_uri=self.vuelta, code_verifier=code_verifier
        )
        cabeceras = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        url, cabeceras, cuerpo = ClientAuth(self.client_id, self._secreto(), self.autenticacion).prepare(
            "POST", token_endpoint, cabeceras, cuerpo
        )
        datos = self._json("POST", url, headers=cabeceras, content=cuerpo, aceptar_error=True)
        if "error" in datos or "access_token" not in datos:
            logger.warning("%s rechaza el code: %s", self.proveedor, datos.get("error", "sin access_token"))
            raise LoginSocialNoValidoException()
        return datos

    def _json(self, metodo: str, url: str, *, aceptar_error: bool = False, **kwargs):
        """Una petición al proveedor. Si no contesta o contesta algo que no es JSON: LoginSocialNoValidoException (y al log)."""
        try:
            with httpx.Client(timeout=TIMEOUT) as http:
                respuesta = http.request(metodo, url, **kwargs)
            if not aceptar_error:
                respuesta.raise_for_status()
            return respuesta.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.warning("%s: %s %s falló: %s", self.proveedor, metodo, url, e)
            raise LoginSocialNoValidoException() from e
```

- **`_url`**: `prepare_grant_uri` de Authlib con la vuelta registrada, el `state` y, si se pide, el *challenge* de PKCE (S256). Los parámetros con valor `None` no se mandan.
- **`_canjear`**: `prepare_token_request` (con la **misma** `redirect_uri` de la ida y el `code_verifier` solo si se mandó su *challenge*) y `ClientAuth`, que pone el secreto donde diga el proveedor. Un error del proveedor, venga con un 400 o (GitHub) con un 200, es `LoginSocialNoValidoException`, y su motivo va al *log*, no a la persona.
- **`_json`**: un proveedor que no contesta (3 s para conectar y 5 s para cada lectura: `TIMEOUT`) o contesta algo que no es JSON es lo mismo para la persona: "vuelve a intentarlo". Son tiempos cortos a propósito: la vuelta hace hasta cuatro llamadas dentro de la petición del navegador.

### 12.2 Un *OpenID Provider* cualquiera

```python
# usuarios/infrastructure/providers/proveedor_oidc.py — un OpenID Provider cualquiera (Google, Apple…) (módulo 91)
#
# Del emisor (issuer) sale todo: el discovery da los endpoints, si admite PKCE y dónde está su JWKS. El ID token se
# valida entero (OIDC Core §3.1.3.7): algoritmo de una lista blanca, firma con la clave del JWKS por `kid`, iss, aud,
# exp/iat y nonce. Lo que no valida la librería si no se lo pides (aud), se le pide.
from authlib.oidc.core import CodeIDToken
from django.core.cache import cache
from joserfc import jwt
from joserfc.errors import InvalidKeyIdError, JoseError
from joserfc.jwk import KeySet

from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial
from usuarios.infrastructure.providers.cliente_oauth import ClienteOAuth, logger

UNA_HORA = 3600
MARGEN_DE_RELOJ = 30  # segundos de tolerancia con el reloj del proveedor (exp, iat)


def es_cierto(valor) -> bool:
    """`email_verified`: un booleano en Google; en Apple, el booleano o el texto "true"."""
    return valor is True or valor == "true"


class ProveedorOIDC(ClienteOAuth):
    scope = "openid email profile"
    algoritmos = ("RS256",)  # lista blanca: nunca "none", nunca HS256 con la clave pública (confusión de algoritmos)
    parametros_extra: dict[str, str] = {}  # los propios de cada proveedor en la URL de autorización

    def __init__(self, *, emisor: str, **kwargs):
        super().__init__(**kwargs)
        self.emisor = emisor

    def emisores(self) -> list[str]:
        """Los `iss` que se aceptan en un ID token: el emisor, exacto."""
        return [self.emisor]

    # ── El discovery y el JWKS, una hora en la caché (como un navegador con Cache-Control) ──

    def _metadatos(self) -> dict:
        clave = f"social:discovery:{self.emisor}"
        if (metadatos := cache.get(clave)) is None:
            metadatos = self._json("GET", f"{self.emisor}/.well-known/openid-configuration")
            if metadatos.get("issuer") != self.emisor:  # los endpoints de OTRO emisor: no se usa ninguno
                logger.warning("%s: el discovery dice issuer=%r", self.proveedor, metadatos.get("issuer"))
                raise LoginSocialNoValidoException()
            cache.set(clave, metadatos, UNA_HORA)
        return metadatos

    def _jwks(self, *, de_nuevo: bool = False) -> KeySet:
        clave = f"social:jwks:{self.emisor}"
        if de_nuevo or (jwks := cache.get(clave)) is None:
            jwks = self._json("GET", self._metadatos()["jwks_uri"])
            cache.set(clave, jwks, UNA_HORA)
        return KeySet.import_key_set(jwks)

    def usa_pkce(self) -> bool:
        """PKCE si el proveedor lo anuncia (Google sí; Apple no lo anuncia: ahí protegen el `nonce` y el secreto)."""
        return "S256" in self._metadatos().get("code_challenge_methods_supported", [])

    def _pkce(self, transaccion: TransaccionSocial) -> bool:
        return transaccion.pkce if transaccion.pkce is not None else self.usa_pkce()

    # ── El flujo ──

    def url_de_autorizacion(self, transaccion: TransaccionSocial) -> str:
        extra = {"nonce": transaccion.nonce, "response_mode": self.modo_respuesta, **self.parametros_extra}
        return self._url(
            self._metadatos()["authorization_endpoint"], transaccion, pkce=self._pkce(transaccion), **extra
        )

    def completar(self, transaccion: TransaccionSocial, parametros: dict[str, str]) -> PerfilExterno:
        # RFC 9207: si el proveedor dice quién responde, tiene que ser él (mix-up). Además, cada proveedor tiene su
        # propia redirect URI y la transacción recuerda a cuál se fue: la respuesta de uno no se canjea en otro
        if "iss" not in parametros and self._metadatos().get("authorization_response_iss_parameter_supported"):
            # Si anuncia que lo manda y no viene, alguien lo ha quitado (RFC 9207 §2.4): no basta con mirar si llega
            raise LoginSocialNoValidoException()
        if "iss" in parametros and parametros["iss"] not in self.emisores():
            raise LoginSocialNoValidoException()
        verifier = transaccion.code_verifier if self._pkce(transaccion) else None
        tokens = self._canjear(self._metadatos()["token_endpoint"], parametros.get("code"), verifier)
        claims = self.validar_id_token(tokens.get("id_token"), transaccion.nonce, tokens["access_token"])
        return self._perfil(claims, parametros)

    def validar_id_token(self, id_token: str | None, nonce: str, access_token: str | None = None) -> dict:
        if not id_token:
            raise LoginSocialNoValidoException()
        try:
            try:
                token = jwt.decode(id_token, self._jwks(), algorithms=list(self.algoritmos))
            except InvalidKeyIdError:  # un `kid` que no está: quizá ha rotado la clave. Se vuelve a pedir, UNA vez
                token = jwt.decode(id_token, self._jwks(de_nuevo=True), algorithms=list(self.algoritmos))
            claims = CodeIDToken(
                token.claims,
                token.header,
                # CodeIDToken exige que estén iss, sub, aud, exp e iat, y comprueba exp e iat; los VALORES de iss y aud
                # solo si se le dan: se le dan los dos
                options={
                    "iss": {"essential": True, "values": self.emisores()},
                    "aud": {"essential": True, "value": self.client_id},
                },
                # Y con estos, nonce (si se pasa, el del token tiene que ser ese), azp y at_hash
                params={"nonce": nonce, "client_id": self.client_id, "access_token": access_token},
            )
            claims.validate(leeway=MARGEN_DE_RELOJ)
        except (JoseError, ValueError) as e:
            logger.warning("%s: ID token no válido: %s", self.proveedor, e)
            raise LoginSocialNoValidoException() from e
        return dict(claims)

    def _perfil(self, claims: dict, parametros: dict[str, str]) -> PerfilExterno:
        return PerfilExterno(
            proveedor=self.proveedor,
            sub=claims["sub"],
            email=claims.get("email"),
            email_verificado=es_cierto(claims.get("email_verified")),
            nombre=claims.get("given_name", ""),
            apellidos=claims.get("family_name", ""),
        )
```

- **El *discovery***, una hora en la caché, y lo primero: que su `issuer` sea **exactamente** el configurado (módulo 90 §3.6). Si no, ninguno de sus *endpoints* se usa.
- **El JWKS**, también en la caché; un `kid` que no está lo vuelve a pedir **una** vez (el proveedor ha rotado la clave, módulo 90 §3.7), no en bucle.
- **PKCE si se anuncia** (`code_challenge_methods_supported` con `S256`). Se decide **una vez**, al empezar (`usa_pkce()`), y se guarda en la transacción: la vuelta manda el `code_verifier` según lo que pidió la ida, no según lo que diga el *discovery* diez minutos después (la caché puede haber caducado y el documento, cambiado). `EmpezarLoginSocialUseCase` siempre lo rellena; `pkce` solo es `None` en una `TransaccionSocial` construida sin él, como las de los tests de los *adapters* (§16.3), y entonces `_pkce()` pregunta al *discovery*.
- **`iss` en la vuelta** (RFC 9207): si el proveedor lo manda, tiene que ser él. Y si su *discovery* dice `authorization_response_iss_parameter_supported: true`, **tiene** que venir (RFC 9207 §2.4): si no, quitarlo bastaría para saltarse la comprobación.
- **`validar_id_token`**, en el orden del módulo 90 §3.8: `jwt.decode` de joserfc con la **lista blanca** (`algorithms=["RS256"]`; nunca la que diga el *token* o el *discovery*) y el JWKS, y luego `CodeIDToken` de Authlib. Lo que hay que saber de `CodeIDToken`: exige que estén `iss`, `sub`, `aud`, `exp` e `iat` y comprueba `exp` e `iat` (con 30 s de margen de reloj), pero **los valores de `iss` y de `aud` solo los comprueba si se le dan** (`options`); el `nonce`, el `azp` y el `at_hash`, con los `params`. Es lo que enseña el "Pruébalo" de la sección 0.

> 🔎 **Comprobado** con joserfc 1.7.7: un *token* con `alg: none` se rechaza con `algorithms=["RS256"]`… y **se acepta** si la lista incluye `"none"`. La lista blanca es la defensa (y la contraprueba lo demuestra, §16.6). Un HS256 firmado con la clave **pública** como secreto (confusión de algoritmos) lo rechaza además la propia joserfc: no deja usar una clave pública como clave simétrica.

### 12.3 Google, Apple y GitHub

```python
# usuarios/infrastructure/providers/google.py — Sign in with Google: OpenID Connect completo (módulo 91)
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.infrastructure.providers.proveedor_oidc import ProveedorOIDC


class Google(ProveedorOIDC):
    proveedor = Proveedor.GOOGLE
    scope = "openid email profile"
    # Con varias cuentas de Google en el navegador, que la persona elija (y no entre con la del trabajo sin darse cuenta)
    parametros_extra = {"prompt": "select_account"}

    def emisores(self):
        # Google documenta los dos: "https://accounts.google.com" y "accounts.google.com" (sin esquema)
        return [self.emisor, self.emisor.removeprefix("https://")]
```

```python
# usuarios/infrastructure/providers/apple.py — Sign in with Apple, en la web (módulo 91)
#
# OpenID Connect con tres particularidades:
# - La vuelta es un POST (response_mode=form_post): Apple lo exige si se piden name o email.
# - El client secret no es un texto fijo: es un JWT que firma Gastos (ES256) con la clave .p8 de su cuenta de Apple.
# - El nombre solo llega la PRIMERA vez, y fuera del ID token (el campo `user` del POST, sin firmar). El email puede
#   ser una dirección de relay (…@privaterelay.appleid.com) y `email_verified` puede ser el texto "true".
import json
import time

from joserfc import jwt
from joserfc.jwk import ECKey

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.infrastructure.providers.proveedor_oidc import ProveedorOIDC, es_cierto

VIDA_DEL_SECRETO = 300  # segundos. Apple admite hasta seis meses; uno nuevo en cada canje no hay que guardarlo


class Apple(ProveedorOIDC):
    proveedor = Proveedor.APPLE
    scope = (
        "openid name email"  # su documentación habla de name y email; openid lo exige OIDC y su discovery lo anuncia
    )
    modo_respuesta = "form_post"
    autenticacion = "client_secret_post"  # el único que anuncia su discovery

    def __init__(self, *, equipo: str, clave_id: str, clave_privada: str, **kwargs):
        super().__init__(**kwargs)  # client_id = el Services ID (com.tudominio.gastos.web)
        self.equipo, self.clave_id, self.clave_privada = equipo, clave_id, clave_privada

    def _secreto(self) -> str:
        ahora = int(time.time())
        return jwt.encode(
            {"alg": "ES256", "kid": self.clave_id},
            {
                "iss": self.equipo,
                "iat": ahora,
                "exp": ahora + VIDA_DEL_SECRETO,
                "aud": self.emisor,
                "sub": self.client_id,
            },
            ECKey.import_key(self.clave_privada),
        )

    def _perfil(self, claims: dict, parametros: dict[str, str]) -> PerfilExterno:
        nombre = _nombre(parametros.get("user"))  # solo la primera vez; sin firmar: solo para el nombre
        return PerfilExterno(
            proveedor=self.proveedor,
            sub=claims["sub"],
            email=claims.get("email"),  # el del ID token (firmado), nunca el de `user`
            email_verificado=es_cierto(claims.get("email_verified")),
            nombre=nombre.get("firstName", ""),
            apellidos=nombre.get("lastName", ""),
        )


def _nombre(user: str | None) -> dict:
    try:
        nombre = json.loads(user or "{}").get("name") or {}
    except (ValueError, AttributeError):
        return {}
    return {k: v for k, v in nombre.items() if isinstance(v, str)} if isinstance(nombre, dict) else {}
```

```python
# usuarios/infrastructure/providers/github.py — Sign in with GitHub: OAuth 2.0 sin OpenID Connect (módulo 91)
#
# GitHub no emite ID tokens: no hay nada firmado que diga quién es la persona. Gastos obtiene un access token y
# PREGUNTA a su API: /user (el id) y /user/emails (si el email está verificado). La identidad es el `id` numérico,
# nunca el `login`: un usuario puede cambiar de nombre y otro quedarse el antiguo.
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial
from usuarios.infrastructure.providers.cliente_oauth import ClienteOAuth

CABECERAS_API = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


class GitHub(ClienteOAuth):
    proveedor = Proveedor.GITHUB
    # Lo mínimo: /user (id, login, name) no necesita ningún scope; user:email, para /user/emails (si está verificado).
    # En una GitHub App, el permiso de cuenta «Email addresses» (lectura)
    scope = "user:email"
    autenticacion = "client_secret_post"

    def __init__(self, *, web: str, api: str, **kwargs):
        super().__init__(**kwargs)
        self.web, self.api = web, api  # https://github.com, https://api.github.com (en los tests, otros)

    def url_de_autorizacion(self, transaccion: TransaccionSocial) -> str:
        # PKCE (S256) desde julio de 2025. Sin nonce: no hay ID token en el que volver a encontrarlo
        return self._url(f"{self.web}/login/oauth/authorize", transaccion, pkce=True)

    def completar(self, transaccion: TransaccionSocial, parametros: dict[str, str]) -> PerfilExterno:
        tokens = self._canjear(
            f"{self.web}/login/oauth/access_token", parametros.get("code"), transaccion.code_verifier
        )
        cabeceras = CABECERAS_API | {"Authorization": f"Bearer {tokens['access_token']}"}
        usuario = self._json("GET", f"{self.api}/user", headers=cabeceras)
        correos = self._json("GET", f"{self.api}/user/emails", headers=cabeceras)
        if not isinstance(usuario, dict) or not isinstance(usuario.get("id"), int) or not isinstance(correos, list):
            raise LoginSocialNoValidoException()
        # El principal, si está verificado. Uno sin verificar puede ser de cualquiera (GitHub deja añadirlo)
        principal = next((c for c in correos if isinstance(c, dict) and c.get("primary")), {})
        return PerfilExterno(
            proveedor=self.proveedor,
            sub=str(usuario["id"]),
            email=principal.get("email"),
            email_verificado=principal.get("verified") is True,
            nombre=usuario.get("name") or usuario.get("login") or "",
        )
```

```python
# usuarios/infrastructure/providers/proveedores_configurados.py — IProveedores: los proveedores configurados (módulo 91)
#
# Un proveedor existe para Gastos si tiene client_id en settings.SOCIAL_LOGIN. La vuelta (redirect URI) es fija por
# entorno: el dominio de la app (FRONTEND_URL; en producción, Vercel reenvía /api/* a Django), nunca la del Host de la
# petición. Es la que se registra, exacta, en la consola de cada proveedor.
from django.conf import settings

from usuarios.application.ports.i_proveedores import IProveedores
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException
from usuarios.infrastructure.providers.apple import Apple
from usuarios.infrastructure.providers.github import GitHub
from usuarios.infrastructure.providers.google import Google

CLASES = {Proveedor.GOOGLE: Google, Proveedor.GITHUB: GitHub, Proveedor.APPLE: Apple}


def vuelta(proveedor: Proveedor) -> str:
    return f"{settings.FRONTEND_URL}/api/v1/auth/social/{proveedor}/vuelta/"


class ProveedoresConfigurados(IProveedores):
    def disponibles(self):
        return [p for p in CLASES if settings.SOCIAL_LOGIN.get(p, {}).get("client_id")]

    def de(self, proveedor):
        if proveedor not in self.disponibles():
            raise ProveedorNoDisponibleException()
        return CLASES[proveedor](**settings.SOCIAL_LOGIN[proveedor], vuelta=vuelta(proveedor))
```

Cada uno es lo que lo distingue y nada más: Google, sus dos `iss` y `prompt=select_account`; Apple, el `form_post`, su secreto ES256 y de dónde sale el nombre; GitHub, su API y la regla del email principal verificado. `ProveedoresConfigurados` decide cuáles existen (los que tienen `client_id`) y construye la vuelta con `FRONTEND_URL`, nunca con el `Host` de la petición.

### 12.4 La transacción, las identidades y las cuentas

```python
# usuarios/infrastructure/cache/transacciones_en_cache.py — ITransacciones en la caché de Django (Redis) (módulo 91)
#
# Lo que hay que recordar entre la ida al proveedor y la vuelta (state, nonce, code_verifier…) se queda en el
# SERVIDOR, con caducidad; el navegador solo lleva una clave aleatoria en una cookie HttpOnly. No va en la sesión de
# Django: su cookie solo viaja a /api/oauth/ (módulo 90), y la SPA no usa sesiones.
import dataclasses
import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache

from usuarios.application.ports.i_transacciones import ITransacciones
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.vo.transaccion_social import TransaccionSocial


def _clave_cache(clave: str) -> str:
    # El hash, no la clave: quien lea Redis (un volcado, un MONITOR) no puede ponerse esa cookie
    return "social:transaccion:" + hashlib.sha256(clave.encode()).hexdigest()


class TransaccionesEnCache(ITransacciones):
    def guardar(self, transaccion):
        clave = secrets.token_urlsafe(32)
        cache.set(_clave_cache(clave), dataclasses.asdict(transaccion), timeout=settings.SOCIAL_LOGIN_SEGUNDOS)
        return clave

    def consumir(self, clave):
        datos = cache.get(_clave_cache(clave))
        # delete() dice si la clave existía: de dos vueltas a la vez con la misma cookie, solo una la consume
        if datos is None or not cache.delete(_clave_cache(clave)):
            return None
        return TransaccionSocial(
            **datos | {"proveedor": Proveedor(datos["proveedor"]), "proposito": Proposito(datos["proposito"])}
        )
```

```python
# usuarios/infrastructure/database/models/identidad_externa_model.py — una cuenta de otro proveedor vinculada (módulo 91)
from django.conf import settings
from django.db import models
from django.utils import timezone


class IdentidadExterna(models.Model):
    """Módulo 91: una cuenta de Google, GitHub o Apple vinculada a un usuario de Gastos.

    La clave es (proveedor, sub), nunca el email: el `sub` es el identificador estable de la persona en ESE proveedor.
    Ni un token del proveedor: Gastos solo los usa durante la vuelta, para saber quién es.
    """

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="identidades")
    proveedor = models.CharField(max_length=20)  # Proveedor del dominio (sin choices: uno nuevo no es una migración)
    sub = models.CharField(max_length=255)
    email = models.EmailField(blank=True)  # el que dio el proveedor al vincularla: para que la persona la reconozca
    creada = models.DateTimeField(default=timezone.now)
    ultimo_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "identidad externa"
        verbose_name_plural = "identidades externas"
        constraints = [
            # Una identidad del proveedor es de UNA cuenta de Gastos
            models.UniqueConstraint(fields=["proveedor", "sub"], name="identidad_externa_unica"),
            # Y cada cuenta tiene como mucho una de cada proveedor (la pantalla «Métodos de acceso» lo da por hecho)
            models.UniqueConstraint(fields=["usuario", "proveedor"], name="un_proveedor_por_usuario"),
        ]

    def __str__(self):
        return f"{self.proveedor}:{self.sub} → {self.usuario_id}"
```

```diff
diff --git a/backend/usuarios/models.py b/backend/usuarios/models.py
--- a/backend/usuarios/models.py
+++ b/backend/usuarios/models.py
@@ -1,5 +1,6 @@
-# usuarios/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models). Vive en
-# infrastructure/database/models/; este módulo es la puerta de entrada (módulos 87 y 88).
+# usuarios/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models). Viven en
+# infrastructure/database/models/; este módulo es la puerta de entrada (módulos 87, 88 y 91).
+from usuarios.infrastructure.database.models.identidad_externa_model import IdentidadExterna
 from usuarios.infrastructure.database.models.usuario_model import Usuario
 
-__all__ = ["Usuario"]
+__all__ = ["IdentidadExterna", "Usuario"]
```

```python
# backend/usuarios/migrations/0002_identidades_externas.py
# Generated by Django 6.1.2 on 2026-10-22 23:52

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("usuarios", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="IdentidadExterna",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("proveedor", models.CharField(max_length=20)),
                ("sub", models.CharField(max_length=255)),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("creada", models.DateTimeField(default=django.utils.timezone.now)),
                ("ultimo_uso", models.DateTimeField(blank=True, null=True)),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="identidades",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "identidad externa",
                "verbose_name_plural": "identidades externas",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("proveedor", "sub"), name="identidad_externa_unica"
                    ),
                    models.UniqueConstraint(
                        fields=("usuario", "proveedor"), name="un_proveedor_por_usuario"
                    ),
                ],
            },
        ),
    ]
```

```python
# usuarios/infrastructure/database/repositories/identidad_command_repository_orm.py — IIdentidadCommandRepository con el ORM (módulo 91)
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.infrastructure.database.guardado import nombre_constraint
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.infrastructure.database.models.identidad_externa_model import (
    IdentidadExterna as IdentidadExternaModel,
)


class IdentidadCommandRepositoryORM(IIdentidadCommandRepository):
    # La constraint que salta → el error del dominio (dos vueltas a la vez con la misma identidad)
    errores = {
        "identidad_externa_unica": IdentidadDeOtraCuentaException,
        "un_proveedor_por_usuario": ProveedorYaVinculadoException,
    }

    def dueno(self, proveedor, sub):
        filas = IdentidadExternaModel.objects.filter(proveedor=proveedor, sub=sub)
        return filas.values_list("usuario_id", flat=True).first()

    def de_usuario(self, usuario_id):
        filas = IdentidadExternaModel.objects.filter(usuario_id=usuario_id).values_list("proveedor", "sub")
        return {Proveedor(p): sub for p, sub in filas}

    def vincular(self, usuario_id, perfil: PerfilExterno):
        try:
            with transaction.atomic():  # savepoint: el error del dominio no rompe la transacción del use case
                IdentidadExternaModel.objects.create(
                    usuario_id=usuario_id, proveedor=perfil.proveedor, sub=perfil.sub, email=perfil.email or "",
                    ultimo_uso=timezone.now(),
                )  # fmt: skip
        except IntegrityError as e:
            if error := self.errores.get(nombre_constraint(e)):
                raise error(proveedor=perfil.proveedor.nombre) from e
            raise

    def anotar_uso(self, proveedor, sub):
        IdentidadExternaModel.objects.filter(proveedor=proveedor, sub=sub).update(ultimo_uso=timezone.now())

    def desvincular(self, usuario_id, proveedor):
        IdentidadExternaModel.objects.filter(usuario_id=usuario_id, proveedor=proveedor).delete()
```

```python
# usuarios/infrastructure/database/repositories/acceso_query_service_orm.py — «Métodos de acceso» (módulo 91)
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.read_models.acceso import Acceso
from usuarios.domain.read_models.identidad_vinculada import IdentidadVinculada
from usuarios.domain.repositories.i_acceso_query_service import IAccesoQueryService
from usuarios.infrastructure.database.models.identidad_externa_model import (
    IdentidadExterna as IdentidadExternaModel,
)
from usuarios.infrastructure.database.models.usuario_model import Usuario as UsuarioModel


class AccesoQueryServiceORM(IAccesoQueryService):
    def de_usuario(self, usuario_id: int) -> Acceso:
        filas = IdentidadExternaModel.objects.filter(usuario_id=usuario_id).order_by("creada")
        return Acceso(
            contrasena=UsuarioModel.objects.get(pk=usuario_id).has_usable_password(),
            identidades=tuple(
                IdentidadVinculada(f.proveedor, Proveedor(f.proveedor).nombre, f.email, f.creada, f.ultimo_uso)
                for f in filas
            ),
        )
```

```diff
diff --git a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
--- a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
+++ b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py — ICuentaCommandRepository con el modelo de usuario de Django (módulo 88)
+# usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py — ICuentaCommandRepository con el modelo de usuario de Django (módulos 88 y 91)
 from django.contrib.auth import get_user_model
 from django.db import IntegrityError, transaction
@@ -42,2 +42,24 @@ class CuentaCommandRepositoryORM(ICuentaCommandRepository):
         usuario.set_password(password)  # ⚠️ nunca usuario.password = password
         usuario.save(update_fields=["password"])
+
+    # ── Módulo 91 ──
+    def crear_verificada(self, *, email, nombre, apellidos):
+        try:
+            with transaction.atomic():
+                # password=None → set_unusable_password(): con contraseña no se entra (hasta que establezca una)
+                return self.Usuario.objects.create_user(
+                    email=email, nombre=nombre, apellidos=apellidos, password=None, is_active=True
+                ).pk
+        except IntegrityError as e:
+            if self.por_email(email) is not None:  # como en crear_pendiente: solo el email repetido
+                raise EmailYaRegistradoException() from e
+            raise
+
+    def activa(self, usuario_id):
+        return self.Usuario.objects.filter(pk=usuario_id, is_active=True).exists()
+
+    def tiene_contrasena(self, usuario_id):
+        return self.Usuario.objects.get(pk=usuario_id).has_usable_password()
+
+    def bloquear(self, usuario_id):
+        self.Usuario.objects.select_for_update().filter(pk=usuario_id).values_list("pk").first()
```

```python
# usuarios/infrastructure/auth/tokens_simple_jwt.py — ITokens con simplejwt (módulo 91)
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from usuarios.application.ports.i_tokens import ITokens
from usuarios.domain.vo.par_de_tokens import ParDeTokens


class TokensSimpleJWT(ITokens):
    """El mismo par que daba el login con contraseña (TokenObtainPairSerializer), para cualquier forma de entrar."""

    def emitir(self, usuario_id):
        usuario = get_user_model().objects.get(pk=usuario_id)
        refresh = RefreshToken.for_user(usuario)  # y su OutstandingToken: entra en la blacklist como siempre
        if api_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, usuario)
        return ParDeTokens(access=str(refresh.access_token), refresh=str(refresh))
```

- **`TransaccionesEnCache`**: la clave para la *cookie* es aleatoria (256 bits) y en Redis se guarda su **hash**: quien lea Redis no puede ponerse esa *cookie*. `cache.delete()` devuelve si la clave existía: de dos vueltas simultáneas con la misma *cookie*, solo una la consume.
- **`IdentidadCommandRepositoryORM`**: el patrón de los repositorios de Gastos (módulo 87): un *savepoint* y, si salta una *constraint* conocida, su error del dominio. Dos vueltas a la vez con la misma identidad no la vinculan a dos cuentas.
- **`CuentaCommandRepositoryORM.crear_verificada`**: `create_user(password=None)` llama a `set_unusable_password()`: la contraseña guardada empieza por `!` y ningún texto la valida.
- **`TokensSimpleJWT`**: lo que hacía `TokenObtainPairSerializer` (el *refresh* con su `OutstandingToken`, que entra en la *blacklist* como siempre, y `last_login`), ahora detrás de un *port*.

## 13. La API, los ajustes y una ejecución real

### 13.1 Los ajustes

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -221,8 +221,9 @@ REST_FRAMEWORK = {
         "login": "5/min",
         "registro": "5/hour",
         "recuperar": "3/hour",
-        "errores_cliente": "30/min",
+        "errores_cliente": "30/min",  # los informes de Angular (módulo 51)
         "subidas": "60/hour",
+        "social": "20/min",  # módulo 91: empezar un inicio de sesión con un proveedor
     },
     "EXCEPTION_HANDLER": "core.infrastructure.api.exceptions.manejador_errores.manejador_errores",
     "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
@@ -334,4 +335,30 @@ OAUTH2_PROVIDER = {
 }
 
+# ── Social login: Gastos como cliente (Relying Party) de Google, GitHub y Apple (módulo 91) ──
+# Un proveedor aparece en el login solo si tiene client_id. Su redirect URI, la que se registra en su consola, es
+# {FRONTEND_URL}/api/v1/auth/social/<proveedor>/vuelta/ (el dominio de la app: Vercel reenvía /api/* a Django).
+# En local y en los E2E, un proveedor OIDC falso (compose.yaml: oidc) hace de Google y de Apple.
+SOCIAL_LOGIN = {
+    "google": {
+        "client_id": env("GOOGLE_CLIENT_ID", default=""),
+        "client_secret": env("GOOGLE_CLIENT_SECRET", default=""),
+        "emisor": env("GOOGLE_EMISOR", default="https://accounts.google.com"),
+    },
+    "github": {
+        "client_id": env("GITHUB_CLIENT_ID", default=""),
+        "client_secret": env("GITHUB_CLIENT_SECRET", default=""),
+        "web": env("GITHUB_WEB", default="https://github.com"),
+        "api": env("GITHUB_API", default="https://api.github.com"),
+    },
+    "apple": {
+        "client_id": env("APPLE_SERVICES_ID", default=""),  # el Services ID: com.tudominio.gastos.web
+        "equipo": env("APPLE_TEAM_ID", default=""),
+        "clave_id": env("APPLE_KEY_ID", default=""),
+        "clave_privada": env.str("APPLE_PRIVATE_KEY", multiline=True, default=""),  # el .p8, en una línea con \n
+        "emisor": env("APPLE_EMISOR", default="https://appleid.apple.com"),
+    },
+}
+SOCIAL_LOGIN_SEGUNDOS = 600  # lo que puede tardar la persona en el proveedor (la transacción y su cookie)
+
 SPECTACULAR_SETTINGS = {
     "TITLE": "API Gastos",
```

```diff
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -4,4 +4,7 @@ DJANGO_SETTINGS_MODULE=config.settings.e2e uv run python manage.py runserver 800
 """
 
+from cryptography.hazmat.primitives import serialization
+from cryptography.hazmat.primitives.asymmetric import ec
+
 from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
 from oauth.infrastructure.crypto.claves import nueva_clave_pem
@@ -39,4 +42,17 @@ OAUTH_ISSUER = "http://localhost:4200/api/oauth"
 OAUTH2_PROVIDER.update(urls_del_emisor(OAUTH_ISSUER))
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
+# Módulo 91: Google y Apple son el proveedor OIDC falso (ghcr.io/navikt/mock-oauth2-server, compose.yaml: oidc), un
+# emisor por proveedor. El "secreto" de Apple es un JWT ES256 firmado con una clave nueva en cada arranque
+OIDC_FALSO = env("OIDC_FALSO", default="http://localhost:8089")
+SOCIAL_LOGIN["google"] |= {"client_id": "gastos-e2e", "client_secret": "secreto-e2e", "emisor": f"{OIDC_FALSO}/google"}
+SOCIAL_LOGIN["apple"] |= {
+    "client_id": "com.example.gastos.web",
+    "equipo": "EQUIPO1234",
+    "clave_id": "CLAVE12345",
+    "clave_privada": ec.generate_private_key(ec.SECP256R1())
+    .private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
+    .decode(),
+    "emisor": f"{OIDC_FALSO}/apple",
+}
 
 # Módulo 85: una clave RSA nueva en cada arranque (cada worker de xdist, la suya); nada que configurar
```

Un proveedor existe si tiene `client_id`; en los tests no hay ninguno (cada test configura los suyos) y en los E2E, Google y Apple son el proveedor falso de Docker (§17). El límite `social` (20 por minuto y por IP) es para **empezar** un inicio de sesión: cada uno guarda una transacción en Redis.

### 13.2 Las vistas

```python
# usuarios/infrastructure/api/v1/views/a_la_spa.py — volver a una ruta de la SPA (módulo 91)
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponseRedirect


def a_la_spa(ruta: str, **parametros) -> HttpResponseRedirect:
    """A una ruta de la SPA, en el dominio de la app. `ruta` es relativa (destino_seguro): nunca sale de Gastos."""
    return HttpResponseRedirect(settings.FRONTEND_URL + ruta + (f"?{urlencode(parametros)}" if parametros else ""))
```

```python
# usuarios/infrastructure/api/v1/views/cookie_social.py — la cookie de la transacción del social login (módulo 91)
from django.conf import settings

from usuarios.application.empezar_login_social_use_case.dtos.ida_al_proveedor_output_dto import (
    IdaAlProveedorOutputDTO,
)
from usuarios.domain.enums.proveedor import Proveedor


def cookie_social(proveedor: str) -> dict:
    return {"key": f"social_{proveedor}", "path": f"/api/v1/auth/social/{proveedor}/"}


def recordar(respuesta, proveedor: Proveedor, ida: IdaAlProveedorOutputDTO) -> None:
    """La clave de la transacción, en una cookie que solo viaja a la vuelta de ESE proveedor (path), que JavaScript no
    lee (HttpOnly) y que dura lo que el inicio de sesión. SameSite=Lax la manda en la vuelta normal: una navegación
    GET desde el proveedor. La de Apple es un POST desde appleid.apple.com, que con Lax llegaría SIN la cookie:
    SameSite=None (que exige Secure). No es una credencial: sin el `state` de su transacción no sirve de nada."""
    respuesta.set_cookie(
        **cookie_social(proveedor),
        value=ida.clave,
        max_age=settings.SOCIAL_LOGIN_SEGUNDOS,
        httponly=True,
        secure=True if ida.form_post else settings.JWT_REFRESH_COOKIE["secure"],
        samesite="None" if ida.form_post else "Lax",
    )
```

```python
# usuarios/infrastructure/api/v1/views/proveedores_sociales_view.py — el social login: con qué se puede entrar (módulo 91)
#
# La ida y la vuelta del social login son NAVEGACIONES del navegador (no llamadas de la SPA con su JWT): responden con
# redirecciones (entrar_social_view.py, vuelta_social_view.py). Las demás vistas son API de siempre.
from django.conf import settings
from rest_framework.response import Response

from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class ProveedoresSocialesView(VistaPublicaAuth):
    """Los proveedores con los que se puede entrar, y el origen de la app: fuera de él, la SPA no los ofrece."""

    def get(self, request, **kwargs):
        disponibles = container.listar_proveedores().ejecutar()
        return Response(
            {"origen": settings.FRONTEND_URL, "proveedores": [{"id": p.id, "nombre": p.nombre} for p in disponibles]}
        )
```

```python
# usuarios/infrastructure/api/v1/views/entrar_social_view.py — la ida al proveedor desde el login (módulo 91)
from django.http import HttpResponseRedirect

from core.domain.exceptions.dominio_exception import DominioException
from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
    EmpezarLoginSocialInputDTO,
)
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.a_la_spa import a_la_spa
from usuarios.infrastructure.api.v1.views.cookie_social import recordar
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class EntrarSocialView(VistaPublicaAuth):
    """GET /social/<proveedor>/entrar/?volver=/hogares/3: un enlace del login de la SPA. Redirige al proveedor."""

    throttle_scope = "social"

    def get(self, request, proveedor, **kwargs):
        try:
            entrada = EmpezarLoginSocialInputDTO(Proveedor.de(proveedor), volver=request.query_params.get("volver"))
            ida = container.empezar_login_social().ejecutar(entrada)
        except DominioException as error:
            return a_la_spa("/login", error_social=error.codigo, proveedor=proveedor)
        respuesta = HttpResponseRedirect(ida.url)
        recordar(respuesta, entrada.proveedor, ida)
        return respuesta
```

```python
# usuarios/infrastructure/api/v1/views/vincular_social_view.py — la ida al proveedor para vincularlo (módulo 91)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
    EmpezarLoginSocialInputDTO,
)
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.cookie_social import recordar


class VincularSocialView(APIView):
    """POST con el JWT de la SPA: la URL del proveedor para vincularlo a MI cuenta. La SPA navega a ella."""

    throttle_scope = "social"

    def post(self, request, proveedor, **kwargs):
        entrada = EmpezarLoginSocialInputDTO(Proveedor.de(proveedor), Proposito.VINCULAR, usuario_id=request.user.pk)
        ida = container.empezar_login_social().ejecutar(entrada)
        respuesta = Response({"url": ida.url})
        recordar(respuesta, entrada.proveedor, ida)
        return respuesta
```

```python
# usuarios/infrastructure/api/v1/views/vuelta_social_view.py — la vuelta del proveedor (módulo 91)
#
# Una NAVEGACIÓN del navegador: traduce los errores del dominio a una redirección a la SPA (?error_social=<codigo>) en
# vez de dejárselos al exception handler, que responde JSON.
from django.utils.cache import add_never_cache_headers
from rest_framework.parsers import FormParser

from core.domain.exceptions.dominio_exception import DominioException
from usuarios.application.completar_login_social_use_case.dtos.completar_login_social_input_dto import (
    CompletarLoginSocialInputDTO,
)
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.a_la_spa import a_la_spa
from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
from usuarios.infrastructure.api.v1.views.cookie_social import cookie_social
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class VueltaSocialView(VistaPublicaAuth):
    """La redirect URI registrada en el proveedor. GET (code y state en la query) o, en Apple, POST (form_post)."""

    parser_classes = [FormParser]  # el form_post de Apple es application/x-www-form-urlencoded

    def get(self, request, proveedor, **kwargs):
        return self._vuelta(request, proveedor, request.query_params)

    def post(self, request, proveedor, **kwargs):
        return self._vuelta(request, proveedor, request.data)

    def _vuelta(self, request, proveedor, datos):
        cookie = cookie_social(proveedor)
        try:
            entrada = CompletarLoginSocialInputDTO(
                Proveedor.de(proveedor), request.COOKIES.get(cookie["key"]), {k: datos.get(k) for k in datos}
            )
            hecho = container.completar_login_social().ejecutar(entrada)
            if hecho.proposito is Proposito.VINCULAR:
                respuesta = a_la_spa("/acceso", vinculada=proveedor)
            else:
                # Los MISMOS tokens que con la contraseña: el refresh, en su cookie; el access lo pide la SPA al
                # arrancar (POST /auth/refresh/, como tras un F5). Los del proveedor ni se guardan ni llegan aquí
                sesion = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(hecho.usuario_id))
                respuesta = a_la_spa(hecho.volver)
                poner_cookie_refresh(respuesta, sesion.refresh)
        except DominioException as error:  # su `codigo` viaja a la SPA (?error_social=…)
            pagina = "/acceso" if error.contexto.get("proposito") is Proposito.VINCULAR else "/login"
            respuesta = a_la_spa(pagina, error_social=error.codigo, proveedor=proveedor)
        respuesta.delete_cookie(**cookie)  # gastada (la transacción ya no existe en el servidor)
        add_never_cache_headers(respuesta)
        return respuesta
```

```python
# usuarios/infrastructure/api/v1/views/acceso_view.py — «Métodos de acceso» (módulo 91)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.obtener_acceso_use_case.dtos.obtener_acceso_input_dto import ObtenerAccesoInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.serializers.acceso_serializer import AccesoSerializer


class AccesoView(APIView):
    """Las formas de entrar de mi cuenta: la contraseña (si tiene) y los proveedores vinculados."""

    def get(self, request, **kwargs):
        acceso = container.obtener_acceso().ejecutar(ObtenerAccesoInputDTO(request.user.pk))
        return Response(AccesoSerializer(acceso).data)
```

```python
# usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py — desvincular un proveedor (módulo 91)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.infrastructure import container


class QuitarProveedorView(APIView):
    def delete(self, request, proveedor, **kwargs):
        container.desvincular().ejecutar(DesvincularInputDTO(request.user.pk, Proveedor.de(proveedor)))
        return Response(status=204)
```

```python
# usuarios/infrastructure/api/v1/views/establecer_password_view.py — poner contraseña a una cuenta sin ella (módulo 91)
from rest_framework import generics

from usuarios.application.establecer_contrasena_use_case.dtos.establecer_contrasena_input_dto import (
    EstablecerContrasenaInputDTO,
)
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.serializers.establecer_password_serializer import EstablecerPasswordSerializer
from usuarios.infrastructure.api.v1.views.tokens_nuevos import con_tokens_nuevos


class EstablecerPasswordView(generics.GenericAPIView):
    serializer_class = EstablecerPasswordSerializer

    def post(self, request, **kwargs):
        datos = self.get_serializer(data=request.data)
        datos.is_valid(raise_exception=True)
        container.establecer_contrasena().ejecutar(
            EstablecerContrasenaInputDTO(request.user.pk, datos.validated_data["nueva"])
        )
        return con_tokens_nuevos(request.user)  # el access de antes ya no vale
```

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/esquema.py b/backend/usuarios/infrastructure/api/v1/esquema.py
--- a/backend/usuarios/infrastructure/api/v1/esquema.py
+++ b/backend/usuarios/infrastructure/api/v1/esquema.py
@@ -1,17 +1,33 @@
-# usuarios/infrastructure/api/v1/esquema.py (módulos 38 y 88)
+# usuarios/infrastructure/api/v1/esquema.py (módulos 38, 88 y 91)
 """Documentación OpenAPI de las vistas de autenticación (APIView sin serializer_class, módulo 38)."""
 
-from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
+from drf_spectacular.utils import (
+    OpenApiParameter,
+    OpenApiResponse,
+    extend_schema,
+    extend_schema_view,
+    inline_serializer,
+)
 from rest_framework import serializers
-from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
+from rest_framework_simplejwt.serializers import TokenObtainSerializer
 
+from usuarios.infrastructure.api.v1.serializers.acceso_serializer import AccesoSerializer
+from usuarios.infrastructure.api.v1.serializers.ida_al_proveedor_serializer import IdaAlProveedorSerializer
+from usuarios.infrastructure.api.v1.serializers.proveedores_sociales_serializer import ProveedoresSocialesSerializer
+from usuarios.infrastructure.api.v1.views.acceso_view import AccesoView
 from usuarios.infrastructure.api.v1.views.cambiar_password_view import CambiarPasswordView
 from usuarios.infrastructure.api.v1.views.completar_registro_view import CompletarRegistroView
 from usuarios.infrastructure.api.v1.views.confirmar_recuperacion_view import ConfirmarRecuperacionView
+from usuarios.infrastructure.api.v1.views.entrar_social_view import EntrarSocialView
+from usuarios.infrastructure.api.v1.views.establecer_password_view import EstablecerPasswordView
 from usuarios.infrastructure.api.v1.views.login_view import LoginView
 from usuarios.infrastructure.api.v1.views.logout_view import LogoutView
+from usuarios.infrastructure.api.v1.views.proveedores_sociales_view import ProveedoresSocialesView
+from usuarios.infrastructure.api.v1.views.quitar_proveedor_view import QuitarProveedorView
 from usuarios.infrastructure.api.v1.views.refresh_view import RefreshView
 from usuarios.infrastructure.api.v1.views.registro_view import RegistroView
 from usuarios.infrastructure.api.v1.views.solicitar_recuperacion_view import SolicitarRecuperacionView
+from usuarios.infrastructure.api.v1.views.vincular_social_view import VincularSocialView
+from usuarios.infrastructure.api.v1.views.vuelta_social_view import VueltaSocialView
 
 Access = inline_serializer("Access", {"access": serializers.CharField()})
@@ -23,5 +39,5 @@ Email = inline_serializer("Email", {"email": serializers.EmailField()})
 Detalle = inline_serializer("Detalle", {"detail": serializers.CharField()})
 
-extend_schema_view(post=extend_schema(request=TokenObtainPairSerializer, responses=Access))(LoginView)
+extend_schema_view(post=extend_schema(request=TokenObtainSerializer, responses=Access))(LoginView)
 extend_schema_view(post=extend_schema(request=None, responses=Access))(RefreshView)
 extend_schema_view(post=extend_schema(request=None, responses={204: None}))(LogoutView)
@@ -31,2 +47,17 @@ extend_schema_view(post=extend_schema(request=Email, responses=Detalle))(Solicit
 extend_schema_view(post=extend_schema(request=NuevaPassword, responses={204: None}))(ConfirmarRecuperacionView)
 extend_schema_view(post=extend_schema(responses=Access))(CambiarPasswordView)
+
+# Módulo 91. La ida y la vuelta son navegaciones del navegador: responden con una redirección (302)
+Redireccion = {302: OpenApiResponse(description="Redirección (al proveedor, o de vuelta a la SPA)")}
+Volver = OpenApiParameter(
+    "volver", str, description="Ruta de la SPA a la que volver tras entrar (solo rutas de Gastos)"
+)
+extend_schema_view(get=extend_schema(responses=ProveedoresSocialesSerializer))(ProveedoresSocialesView)
+extend_schema_view(get=extend_schema(parameters=[Volver], responses=Redireccion))(EntrarSocialView)
+extend_schema_view(post=extend_schema(request=None, responses=IdaAlProveedorSerializer))(VincularSocialView)
+extend_schema_view(get=extend_schema(responses=Redireccion), post=extend_schema(request=None, responses=Redireccion))(
+    VueltaSocialView
+)
+extend_schema_view(get=extend_schema(responses=AccesoSerializer))(AccesoView)
+extend_schema_view(delete=extend_schema(responses={204: None}))(QuitarProveedorView)
+extend_schema_view(post=extend_schema(responses=Access))(EstablecerPasswordView)
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/acceso_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/acceso_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/acceso_serializer.py
@@ -0,0 +1,9 @@
+# usuarios/infrastructure/api/v1/serializers/acceso_serializer.py (módulo 91)
+from rest_framework import serializers
+
+from usuarios.infrastructure.api.v1.serializers.identidad_vinculada_serializer import IdentidadVinculadaSerializer
+
+
+class AccesoSerializer(serializers.Serializer):
+    contrasena = serializers.BooleanField()
+    identidades = IdentidadVinculadaSerializer(many=True)
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/establecer_password_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/establecer_password_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/establecer_password_serializer.py
@@ -0,0 +1,6 @@
+# usuarios/infrastructure/api/v1/serializers/establecer_password_serializer.py (módulo 91)
+from rest_framework import serializers
+
+
+class EstablecerPasswordSerializer(serializers.Serializer):
+    nueva = serializers.CharField(write_only=True, style={"input_type": "password"})
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/ida_al_proveedor_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/ida_al_proveedor_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/ida_al_proveedor_serializer.py
@@ -0,0 +1,6 @@
+# usuarios/infrastructure/api/v1/serializers/ida_al_proveedor_serializer.py (módulo 91)
+from rest_framework import serializers
+
+
+class IdaAlProveedorSerializer(serializers.Serializer):
+    url = serializers.URLField()
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/identidad_vinculada_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/identidad_vinculada_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/identidad_vinculada_serializer.py
@@ -0,0 +1,10 @@
+# usuarios/infrastructure/api/v1/serializers/identidad_vinculada_serializer.py (módulo 91)
+from rest_framework import serializers
+
+
+class IdentidadVinculadaSerializer(serializers.Serializer):
+    proveedor = serializers.CharField()
+    nombre = serializers.CharField()
+    email = serializers.CharField()
+    desde = serializers.DateTimeField()
+    ultimo_uso = serializers.DateTimeField(allow_null=True)
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/proveedor_social_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/proveedor_social_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/proveedor_social_serializer.py
@@ -0,0 +1,7 @@
+# usuarios/infrastructure/api/v1/serializers/proveedor_social_serializer.py (módulo 91)
+from rest_framework import serializers
+
+
+class ProveedorSocialSerializer(serializers.Serializer):
+    id = serializers.CharField()
+    nombre = serializers.CharField()
diff --git a/backend/usuarios/infrastructure/api/v1/serializers/proveedores_sociales_serializer.py b/backend/usuarios/infrastructure/api/v1/serializers/proveedores_sociales_serializer.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/serializers/proveedores_sociales_serializer.py
@@ -0,0 +1,11 @@
+# usuarios/infrastructure/api/v1/serializers/proveedores_sociales_serializer.py (módulo 91)
+from rest_framework import serializers
+
+from usuarios.infrastructure.api.v1.serializers.proveedor_social_serializer import ProveedorSocialSerializer
+
+
+class ProveedoresSocialesSerializer(serializers.Serializer):
+    # El dominio de la app: la SPA solo ofrece los botones si está en él (una preview de Vercel tiene otro origen,
+    # y su vuelta no está registrada en ningún proveedor)
+    origen = serializers.URLField()
+    proveedores = ProveedorSocialSerializer(many=True)
diff --git a/backend/usuarios/infrastructure/api/v1/urls.py b/backend/usuarios/infrastructure/api/v1/urls.py
--- a/backend/usuarios/infrastructure/api/v1/urls.py
+++ b/backend/usuarios/infrastructure/api/v1/urls.py
@@ -1,14 +1,22 @@
-# usuarios/infrastructure/api/v1/urls.py — las rutas de las cuentas: la app es dueña de sus endpoints (módulos 35 y 88)
+# usuarios/infrastructure/api/v1/urls.py — las rutas de las cuentas: la app es dueña de sus endpoints (módulos 35, 88 y 91)
 from django.urls import path
 
 from usuarios.infrastructure.api.v1 import esquema  # noqa: F401  (registra la documentación OpenAPI)
+from usuarios.infrastructure.api.v1.views.acceso_view import AccesoView
 from usuarios.infrastructure.api.v1.views.cambiar_password_view import CambiarPasswordView
 from usuarios.infrastructure.api.v1.views.completar_registro_view import CompletarRegistroView
 from usuarios.infrastructure.api.v1.views.confirmar_recuperacion_view import ConfirmarRecuperacionView
+from usuarios.infrastructure.api.v1.views.entrar_social_view import EntrarSocialView
+from usuarios.infrastructure.api.v1.views.establecer_password_view import EstablecerPasswordView
+from usuarios.infrastructure.api.v1.views.jwks_view import JwksView
 from usuarios.infrastructure.api.v1.views.login_view import LoginView
 from usuarios.infrastructure.api.v1.views.logout_view import LogoutView
+from usuarios.infrastructure.api.v1.views.proveedores_sociales_view import ProveedoresSocialesView
+from usuarios.infrastructure.api.v1.views.quitar_proveedor_view import QuitarProveedorView
 from usuarios.infrastructure.api.v1.views.refresh_view import RefreshView
 from usuarios.infrastructure.api.v1.views.registro_view import RegistroView
 from usuarios.infrastructure.api.v1.views.solicitar_recuperacion_view import SolicitarRecuperacionView
+from usuarios.infrastructure.api.v1.views.vincular_social_view import VincularSocialView
+from usuarios.infrastructure.api.v1.views.vuelta_social_view import VueltaSocialView
 from usuarios.infrastructure.api.v1.views.yo_view import YoView
 
@@ -16,4 +24,5 @@ urlpatterns = [
     path("login/", LoginView.as_view(), name="auth-login"),
     path("refresh/", RefreshView.as_view(), name="auth-refresh"),
+    path("jwks/", JwksView.as_view(), name="auth-jwks"),  # módulo 90: las públicas, para otros servicios
     path("logout/", LogoutView.as_view(), name="auth-logout"),
     path("registro/", RegistroView.as_view(), name="auth-registro"),
@@ -23,3 +32,11 @@ urlpatterns = [
     path("recuperar-password/", SolicitarRecuperacionView.as_view(), name="auth-recuperar"),
     path("recuperar-password/confirmar/", ConfirmarRecuperacionView.as_view(), name="auth-recuperar-confirmar"),
+    # Módulo 91: social login (Gastos como cliente de Google, GitHub y Apple) y las formas de entrar de la cuenta
+    path("social/", ProveedoresSocialesView.as_view(), name="social-proveedores"),
+    path("social/<str:proveedor>/entrar/", EntrarSocialView.as_view(), name="social-entrar"),
+    path("social/<str:proveedor>/vincular/", VincularSocialView.as_view(), name="social-vincular"),
+    path("social/<str:proveedor>/vuelta/", VueltaSocialView.as_view(), name="social-vuelta"),
+    path("acceso/", AccesoView.as_view(), name="auth-acceso"),
+    path("acceso/<str:proveedor>/", QuitarProveedorView.as_view(), name="auth-acceso-proveedor"),
+    path("establecer-password/", EstablecerPasswordView.as_view(), name="auth-establecer-password"),
 ]
```

- **La ida y la vuelta son navegaciones** del navegador (un enlace de la SPA, la redirección del proveedor), no llamadas de la SPA con su JWT. Por eso responden con redirecciones y por eso la vuelta traduce los errores del dominio a `?error_social=<codigo>` en vez de dejárselos al *exception handler* (que responde JSON y en una navegación se vería como una página de texto). Es la excepción a "sin `try/except` en las *views*" de `docs/arquitectura.md`, y está en el *adapter* que la necesita.
- **`VueltaSocialView`** acepta GET y, para Apple, POST con `FormParser`: los *parsers* por defecto del proyecto son JSON y *multipart*, y el `form_post` es `application/x-www-form-urlencoded` (sin él, 415). Responde con `Cache-Control: no-store` y borra la *cookie* de la transacción.
- **`VincularSocialView`** es una API normal (con el JWT de la SPA): devuelve la URL del proveedor y deja la *cookie* de la transacción en ese navegador.
- **Las *views* de DRF ya están exentas del CSRF de Django** (`APIView.as_view()`), y estas no autentican por sesión: el POST de Apple no necesita *token* CSRF. La protección de la vuelta es la transacción y su `state`.

### 13.3 Una ejecución real

Con los ajustes de los E2E, el `runserver` en `localhost:8000` y el proveedor falso en `localhost:8089` (el navegador, con `curl`; los valores aleatorios, los de esta ejecución):

```bash
curl -i -c tarro "http://localhost:8000/api/v1/auth/social/google/entrar/?volver=/hogares"
```

```text
HTTP/1.1 302 Found
Location: http://localhost:8089/google/authorize?response_type=code&client_id=gastos-e2e&redirect_uri=http%3A%2F%2Flocalhost%3A4200%2Fapi%2Fv1%2Fauth%2Fsocial%2Fgoogle%2Fvuelta%2F&scope=openid+email+profile&state=8FCOEe…&nonce=5q88S3TQgKRfKtYLaMGaZ7oatei6FYvNbQ84ORWJo_0&prompt=select_account&code_challenge=qAAR0CvJFM_2rLfH24UaJcSwaNmjTowIsOfe8765Tjo&code_challenge_method=S256
Set-Cookie: social_google=AwUmgpZ…; expires=Fri, 23 Oct 2026 00:42:20 GMT; HttpOnly; Max-Age=600; Path=/api/v1/auth/social/google/; SameSite=Lax; Secure
```

En el proveedor, la persona entra (en el falso, un usuario cualquiera y sus *claims*) y vuelve con el *code*. Solo la ida se repite con un `curl`: lo demás es la transcripción de esa misma sesión seguida a mano en el navegador con el proveedor falso. La vuelta va a `localhost:4200` porque es el `FRONTEND_URL` por defecto (el de `ng serve`, cuyo *proxy* reenvía `/api` a Django). Django responde a la vuelta:

```text
Google devuelve: http://localhost:4200/api/v1/auth/social/google/vuelta/?code=uG_R8NW…&state=8FCOEe…
HTTP/1.1 302 Found
Location: http://localhost:4200/hogares
Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private
Set-Cookie: refresh=eyJhbGciOiJSUzI1NiIs…(recortado); expires=Fri, 30 Oct 2026 00:32:27 GMT; HttpOnly; Max-Age=604800; Path=/api/v1/auth/; SameSite=Strict; Secure
Set-Cookie: social_google=""; expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/api/v1/auth/social/google/

--- la misma vuelta otra vez:
HTTP/1.1 302 Found
Location: http://localhost:4200/login?error_social=estado_no_valido&proveedor=google
```

La ida lleva `state`, `nonce` y el *challenge*; la vuelta deja **la misma *cookie* `refresh` que el *login* con contraseña** (es un JWT de Gastos: `user_id: 3`) y ni rastro de Google. La misma vuelta, repetida, ya no encuentra su transacción. Y si alguien entra en el proveedor con el email de una cuenta que ya existe (`demo@example.com`, verificado):

```text
HTTP/1.1 302 Found
Location: http://localhost:4200/login?error_social=cuenta_existente&proveedor=google
```

```bash
curl http://localhost:8000/api/v1/auth/social/
```

```json
{"origen":"http://localhost:4200","proveedores":[{"id":"google","nombre":"Google"},{"id":"apple","nombre":"Apple"}]}
```

---

## 14. import-linter y `docs/arquitectura.md`

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -6,4 +6,5 @@ readme = "README.md"
 requires-python = ">=3.13"
 dependencies = [
+    "authlib>=1.9.1",
     "celery>=5.6.3",
     "channels-redis>=4.3.0",
@@ -98,5 +99,5 @@ name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de
 type = "forbidden"
 source_modules = ["*.domain", "*.application"]
-forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx"]
+forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc"]
 
 [[tool.importlinter.contracts]]
@@ -119,5 +120,5 @@ layers = [
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
-    "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.server)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
+    "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
     "(infrastructure.database) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
@@ -197,4 +198,15 @@ source_modules = ["oauth.domain", "oauth.application"]
 forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
 
+# ── Módulo 91: el social login. Con los proveedores (Authlib, joserfc, HTTP) solo hablan sus adapters ──
+# Los tokens de Google, GitHub o Apple no pueden aparecer en una view, un serializer o un repositorio si ninguno de ellos
+# importa siquiera las librerías con las que se piden (directamente: a través del contenedor, sí, como todo).
+[[tool.importlinter.contracts]]
+id = "usuarios-proveedores"
+name = "Solo infrastructure/providers habla con los proveedores de identidad"
+type = "forbidden"
+source_modules = ["usuarios.infrastructure.container", "usuarios.infrastructure.api", "usuarios.infrastructure.database", "usuarios.infrastructure.auth", "usuarios.infrastructure.cache"]
+forbidden_modules = ["authlib", "joserfc", "httpx"]
+allow_indirect_imports = true
+
 # ── Ejercicio 2 del módulo 88: los procesos no se conocen entre sí ──
 # Tickets, importaciones e informes trabajan sobre finanzas y hogares, y avisan por sus signals; ninguno importa a
@@ -340,7 +352,10 @@ protected_modules = [
     "usuarios.infrastructure.api.v1",
     "usuarios.infrastructure.auth",
+    "usuarios.infrastructure.cache",
     "usuarios.infrastructure.database.models",
     "usuarios.infrastructure.database.repositories.cuenta_command_repository_orm",
+    "usuarios.infrastructure.database.repositories.identidad_command_repository_orm",
     "usuarios.infrastructure.messaging",
+    "usuarios.infrastructure.providers",
     "usuarios.infrastructure.tasks",
 ]
```

Tres cambios: Authlib y joserfc, prohibidos en el núcleo de todas las apps (como httpx); `infrastructure.providers`, una carpeta más en la capa de los *adapters* de salida (y protegida, como `infrastructure.cache`, donde vive la transacción: solo los usa `usuarios`); y un contrato nuevo, `usuarios-proveedores`, que convierte en regla lo que dice el patrón BFF: **solo `infrastructure/providers` importa Authlib, joserfc o httpx**. Ninguna *view*, repositorio o *adapter* de cuentas puede hablar con Google (ni tocar sus *tokens*) aunque quiera. `allow_indirect_imports = true` porque la API usa el contenedor, que monta los proveedores: lo que se prohíbe es importarlos **directamente**.

```bash
uv run lint-imports
```

```text
El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos KEPT
…
Solo infrastructure/providers habla con los proveedores de identidad KEPT
…
Los adapters de usuarios son suyos KEPT

Contracts: 25 kept, 0 broken.
```

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -68,5 +68,6 @@ Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que fi
 | `infrastructure/finanzas/` | El *adapter* hacia OTRA app (*anti-corruption layer*): `gastos_en_finanzas.py` → `GastosEnFinanzas(IGastos)`, `movimientos_en_finanzas.py` → `MovimientosEnFinanzas(IMovimientos)`, `datos_del_informe_en_finanzas.py` → `DatosDelInformeEnFinanzas(IDatosDelInforme)` | tickets, importaciones, informes |
 | `infrastructure/ocr/`, `ia/`, `lectores/`, `pdf/` | *Adapters* de salida a servicios externos: `LectorTesseract`, `ExtractorIA` (con su cliente, sus *serializers* de validación y sus excepciones), `LectorDeArchivos` (CSV y PDF de cualquier banco), `MaquetadorWeasyPrint` | tickets, importaciones, informes |
-| `infrastructure/auth/` | Lo que ya resuelve Django detrás de un port: `PoliticaDeContrasenasDjango`, `SesionesSimpleJWT`, `EnlacesDjango` | usuarios |
+| `infrastructure/auth/` | Lo que ya resuelve Django detrás de un port: `PoliticaDeContrasenasDjango`, `SesionesSimpleJWT`, `EnlacesDjango`, `TokensSimpleJWT` | usuarios |
+| `infrastructure/providers/`, `cache/` | El social login (módulo 91): un *adapter* por proveedor de identidad (`Google`, `GitHub`, `Apple` sobre `ProveedorOIDC` y `ClienteOAuth`, con Authlib y joserfc) y `ProveedoresConfigurados(IProveedores)`; la transacción entre la ida y la vuelta, en la caché (`TransaccionesEnCache`) | usuarios |
 | `infrastructure/websocket/` | Adapter de entrada de Channels: `consumers.py`, `middleware.py` (el ticket de un solo uso), `origenes.py`, `routing.py` | notificaciones |
 | `infrastructure/realtime/`, `i18n/` | *Adapters* de salida: la *channel layer* (`tiempo_real.py`, `grupos.py`) y `TraductorDjango(ITraductor)` | notificaciones |
@@ -139,5 +140,5 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
    infrastructure.metrics | infrastructure.web` → `infrastructure.websocket` → `infrastructure.tasks` →
    `infrastructure.relay` → `infrastructure.container` → `infrastructure.messaging | infrastructure.finanzas |
-   infrastructure.server` → `infrastructure.cache | infrastructure.realtime` → `infrastructure.database | auth |
+   infrastructure.server | infrastructure.providers` → `infrastructure.cache | infrastructure.realtime` → `infrastructure.database | auth |
    crypto | ocr | ia | lectores | pdf | i18n | signals.<app>_signals` → `application` → `domain`. Nunca hacia
    arriba.
@@ -152,4 +153,7 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
    `api/views/acepta_oauth.py` (la autenticación OAuth y los scopes de la API). El ACL (`infrastructure/finanzas/`) también es de su app. `config`
    monta las URLs y el ASGI.
+6. (Módulo 91) En `usuarios`, solo `infrastructure/providers` importa Authlib, joserfc o httpx: ninguna view,
+   repositorio o *adapter* de cuentas habla directamente con Google, GitHub o Apple (ni toca sus tokens). Authlib y
+   joserfc, además, prohibidos en todos los núcleos (regla 1).
 
 Una app nueva se añade a `root_packages`, a `containers` del contrato de capas y con sus contratos 4 y 5.
@@ -264,4 +268,5 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | Excepción de un adapter | La que no es del dominio (`TransitorioIAException`, `CircuitoAbiertoException`, `SinTransaccionException`) vive en un archivo junto a su adapter, con el mismo sufijo. |
 | Entre apps | Una app pide a otra con el contenedor de la otra, desde su `infrastructure/finanzas/` (*anti-corruption layer*), que traduce a sus propios tipos (un ticket habla de su `total`; finanzas, de un `importe` negativo). Escribir en las tablas de otra app con el ORM está prohibido; leerlas, con sus modelos o sus query services, no. |
+| Social login (módulo 91) | Gastos es el cliente (Relying Party) y el patrón es BFF: Django hace la ida y la vuelta, canjea el code con su secreto y valida el ID token; los tokens del proveedor no salen del *adapter*. Port `IProveedorIdentidad` (un *adapter* por proveedor) que devuelve un `PerfilExterno` ya comprobado; la identidad es (proveedor, `sub`), nunca el email. `CompletarLoginSocialUseCase` decide (dominio: `decidir_entrada`, `decidir_vinculo`) e `IniciarSesionUseCase` emite los tokens de la SPA: es el único sitio donde se abre una sesión, también tras la contraseña (renovarlos en una sesión abierta, el refresh o cambiar la contraseña, va aparte). |
 | Actor de un proceso | `Actor.sistema(en_nombre_de=usuario_id)` en tareas que trabajan para alguien (lo creado queda a su nombre); `Actor.soporte(usuario_id)` en el backoffice (rol ADMIN en cualquier hogar, auditado con su usuario). |
 | Escrituras sin use case | Movimientos, presupuestos, categorías y membresías tienen eventos que solo publica el use case. Sus receivers de `post_save`/`post_delete` son una alarma (`vigilar`, en `core/infrastructure/signals/red_de_seguridad.py`): lanzan `EscrituraSinCasoDeUsoException` con `EXIGIR_CASOS_DE_USO=True` (dev, tests, E2E) y en producción dejan un error en el log. El repositorio marca lo que guarda (`publicados_por_caso_de_uso`) y lo que escribe en bloque va dentro de `en_un_caso_de_uso()`; los datos de partida de un test (factories), dentro de `escrituras_directas()`. |
@@ -291,5 +296,5 @@ apps) sin PostgreSQL.
 | finanzas | movimientos, categorías, presupuestos, cuentas (al borrar) | — | su contenedor (también `apuntar_movimientos`, `conciliar_…`, `eliminar_movimientos`, `descartar_propuestos`), query services, `finanzas_signals` |
 | hogares | hogares, membresías, invitaciones | — | su contenedor, query services, `hogares_signals`, `api/base/` |
-| usuarios | registro, recuperación, contraseña | — | `usuarios.models` |
+| usuarios | registro, recuperación, contraseña, social login y sesiones (módulo 91) | — | `usuarios.models`, su contenedor (`iniciar_sesion`) |
 | tickets | tickets | `IGastos` → finanzas | `tickets_signals`, `TicketQueryServiceORM` (los atascados) |
 | importaciones | importaciones y sus filas | `IMovimientos` → finanzas | `importaciones_signals` |
```

## 15. Angular: los botones y «Métodos de acceso»

### 15.1 Los proveedores, en un servicio

Antes de tocar Angular, regenera el esquema OpenAPI y los tipos, como en el módulo 80: los *serializers* de §13.2 son tipos nuevos (`ProveedoresSociales`, `Acceso`, `IdentidadVinculada`) y, hasta que `esquema.ts` los tenga, `ng build` no compila nada de lo que sigue.

```bash
cd backend && uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
cd ../frontend && npm run api:tipos
```

Sus nombres cortos se añaden a `tipos.ts` al final de §15.3.

```typescript
// frontend/src/app/core/auth/social.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { computed, inject, Service } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';

import { ProveedoresSociales } from '../api/tipos';
import { APP_CONFIG } from '../config';
import { SIN_AUTH, SIN_AVISO_ERROR } from '../http/contexto';

/** Lo que significa cada `error_social` con el que vuelve el backend (módulo 91), en palabras de la persona. */
export const ERRORES_SOCIALES: Record<string, string> = {
  estado_no_valido: 'El inicio de sesión ha caducado o no se empezó aquí. Vuelve a intentarlo.',
  login_social_no_valido: 'No se ha podido completar el inicio de sesión. Vuelve a intentarlo.',
  acceso_cancelado: 'Has cancelado el inicio de sesión.',
  proveedor_no_disponible: 'Ese proveedor no está disponible.',
  email_no_verificado:
    'Tu cuenta de {proveedor} no tiene un email verificado. Verifícalo allí y vuelve a intentarlo.',
  cuenta_existente:
    // Sin decir si la cuenta tiene contraseña o es un registro a medias: eso solo lo sabe quien la abrió
    'Ya tienes una cuenta en Gastos con ese email. Entra con tu contraseña y vincula {proveedor} desde «Métodos de acceso». Si no terminaste el registro, ábrelo desde el correo que te enviamos.',
  cuenta_desactivada: 'Esta cuenta está desactivada.',
  identidad_de_otra_cuenta: 'Esa cuenta de {proveedor} ya está vinculada a otro usuario de Gastos.',
  proveedor_ya_vinculado: 'Ya tienes otra cuenta de {proveedor} vinculada: desvincúlala antes.',
};

/** El mensaje de un `error_social`, con el nombre del proveedor ("Google"). */
export function mensajeSocial(codigo: string, proveedor: string): string {
  const plantilla = ERRORES_SOCIALES[codigo] ?? 'No se ha podido completar el inicio de sesión.';
  return plantilla.replace('{proveedor}', proveedor);
}

/** `location`, detrás de un servicio: en los tests no se navega de verdad. */
@Service()
export class Navegador {
  origen() {
    return location.origin;
  }

  ir(url: string) {
    location.assign(url);
  }
}

/**
 * Los proveedores con los que se puede entrar (Google, GitHub, Apple). La ida y la vuelta las hace Django (patrón BFF):
 * la SPA solo navega a /api/v1/auth/social/<id>/entrar/ y, a la vuelta, recupera la sesión con su refresh de siempre.
 *
 * Solo se ofrecen en el dominio de la app (`origen`): una preview de Vercel tiene otra URL, que no está registrada en
 * ningún proveedor como vuelta, y la cookie de la sesión quedaría en el dominio de staging, no en el de la preview.
 */
@Service()
export class Social {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly navegador = inject(Navegador);

  private readonly datos = toSignal(
    this.http
      .get<ProveedoresSociales>(`${this.api}/auth/social/`, {
        context: new HttpContext().set(SIN_AUTH, true).set(SIN_AVISO_ERROR, true),
      })
      .pipe(catchError(() => of(null))),
    { initialValue: null },
  );

  readonly proveedores = computed(() => this.datos()?.proveedores ?? []);
  readonly origen = computed(() => this.datos()?.origen ?? null);
  /** ¿Se puede entrar con un proveedor desde aquí? (en una preview, no) */
  readonly disponible = computed(() => this.origen() === this.navegador.origen());

  /** "google" → "Google": los nombres los da el backend (un proveedor nuevo no toca la SPA). */
  nombre(id?: string): string {
    return this.proveedores().find((p) => p.id === id)?.nombre ?? 'el proveedor';
  }

  urlEntrar(proveedor: string, volver?: string): string {
    const params = volver ? `?${new URLSearchParams({ volver })}` : '';
    return `${this.api}/auth/social/${encodeURIComponent(proveedor)}/entrar/${params}`;
  }
}
```

`Social` pide una vez `GET /api/v1/auth/social/` (sin JWT: es para la pantalla de *login*) y sabe tres cosas: qué proveedores hay, con su nombre (los da el *backend*: un proveedor nuevo no toca la SPA), cuál es el origen de la app y, comparándolo con el suyo, si se puede entrar con un proveedor desde aquí (§6). `Navegador` envuelve `location`: en los tests no se navega de verdad.

### 15.2 El *login*

```diff
diff --git a/frontend/src/app/features/auth/pages/login/login.html b/frontend/src/app/features/auth/pages/login/login.html
--- a/frontend/src/app/features/auth/pages/login/login.html
+++ b/frontend/src/app/features/auth/pages/login/login.html
@@ -29,4 +29,26 @@
         <a routerLink="/registro" class="underline">Crear cuenta</a>
       </p>
+      <!-- Módulo 91: Google, GitHub, Apple. Enlaces normales: la ida y la vuelta las hace Django -->
+      @if (social.proveedores().length) {
+        <div class="my-4 flex items-center gap-2 text-sm text-texto-suave">
+          <mat-divider class="flex-1" /> o <mat-divider class="flex-1" />
+        </div>
+        @if (social.disponible()) {
+          <div class="flex flex-col gap-2">
+            @for (p of social.proveedores(); track p.id) {
+              <a mat-stroked-button [href]="social.urlEntrar(p.id, volver())"
+                >Continuar con {{ p.nombre }}</a
+              >
+            }
+          </div>
+        } @else {
+          <p class="text-sm text-texto-suave">
+            El acceso con {{ nombres() }} solo está disponible en {{ social.origen() }}.
+          </p>
+        }
+      }
+      @if (errorSocial()) {
+        <p role="alert" class="mt-4 text-sm text-error">{{ errorSocial() }}</p>
+      }
     </mat-card-content>
   </mat-card>
diff --git a/frontend/src/app/features/auth/pages/login/login.ts b/frontend/src/app/features/auth/pages/login/login.ts
--- a/frontend/src/app/features/auth/pages/login/login.ts
+++ b/frontend/src/app/features/auth/pages/login/login.ts
@@ -1,7 +1,8 @@
-import { Component, inject, input, signal } from '@angular/core';
+import { Component, computed, inject, input, signal } from '@angular/core';
 import { email, form, FormField, FormRoot, required } from '@angular/forms/signals';
 import { MatButtonModule } from '@angular/material/button';
 import { MatCardModule } from '@angular/material/card';
 import { MatFormFieldModule } from '@angular/material/form-field';
+import { MatDividerModule } from '@angular/material/divider';
 import { MatInputModule } from '@angular/material/input';
 import { Router, RouterLink } from '@angular/router';
@@ -9,4 +10,5 @@ import { firstValueFrom } from 'rxjs';
 
 import { AuthStore } from '../../../../core/auth/auth-store';
+import { mensajeSocial, Social } from '../../../../core/auth/social';
 import { RUTA_HOGARES } from '../../../../core/config';
 import { ErrorApi } from '../../../../core/http/errores';
@@ -22,4 +24,5 @@ import { ErrorApi } from '../../../../core/http/errores';
     MatButtonModule,
     RouterLink,
+    MatDividerModule,
   ],
   templateUrl: './login.html',
@@ -29,4 +32,18 @@ export default class Login {
   private readonly router = inject(Router);
   readonly volver = input<string>(); // ?volver=/hogares/3/tickets (withComponentInputBinding)
+  // Módulo 91: con lo que vuelve el backend si el inicio de sesión con un proveedor no se completa
+  readonly codigoSocial = input<string>(undefined, { alias: 'error_social' });
+  readonly proveedor = input<string>();
+  protected readonly social = inject(Social);
+  protected readonly errorSocial = computed(() => {
+    const codigo = this.codigoSocial();
+    return codigo ? mensajeSocial(codigo, this.social.nombre(this.proveedor())) : null;
+  });
+  protected readonly nombres = computed(() =>
+    this.social
+      .proveedores()
+      .map((p) => p.nombre)
+      .join(', '),
+  );
   protected readonly error = signal<string | null>(null);
   protected readonly modelo = signal({ email: '', password: '' });
```

Los botones son **enlaces** (`<a href>`), no llamadas HTTP: la ida es una navegación del navegador entero a `/api/v1/auth/social/google/entrar/?volver=…`, que acaba en Google. A la vuelta, la SPA arranca de cero (es una navegación nueva) y su `restaurarSesion()` (en `provideAppInitializer`, módulo 80) recupera la sesión con la *cookie* `refresh`, como tras un F5: ningún código nuevo para "volver del proveedor". Si algo ha fallado, el *backend* redirige a `/login?error_social=…&proveedor=…`, y el *router* pasa esos parámetros a los `input()` del componente (`withComponentInputBinding`, módulo 50).

### 15.3 «Métodos de acceso»

Una *page* más en la *feature* `cuenta/` (módulo 90), y su *service* gana las llamadas de «Métodos de acceso»:

```diff
diff --git a/frontend/src/app/features/cuenta/services/cuenta-api.ts b/frontend/src/app/features/cuenta/services/cuenta-api.ts
--- a/frontend/src/app/features/cuenta/services/cuenta-api.ts
+++ b/frontend/src/app/features/cuenta/services/cuenta-api.ts
@@ -2,5 +2,5 @@ import { HttpClient } from '@angular/common/http';
 import { inject, Service } from '@angular/core';
 
-import { AplicacionConectada } from '../../../core/api/tipos';
+import { Acceso, AplicacionConectada } from '../../../core/api/tipos';
 import { APP_CONFIG } from '../../../core/config';
 
@@ -19,3 +19,25 @@ export class CuentaApi {
     return this.http.delete<void>(`${this.api}/auth/aplicaciones/${encodeURIComponent(clientId)}/`);
   }
+
+  // ── Métodos de acceso: la contraseña y los proveedores vinculados (módulo 91)
+  acceso() {
+    return this.http.get<Acceso>(`${this.api}/auth/acceso/`);
+  }
+
+  desvincular(proveedor: string) {
+    return this.http.delete<void>(`${this.api}/auth/acceso/${encodeURIComponent(proveedor)}/`);
+  }
+
+  establecerPassword(datos: { nueva: string }) {
+    // el access de antes ya no vale (CHECK_REVOKE_TOKEN): la respuesta trae otro, y la cookie de refresh, otra
+    return this.http.post<{ access: string }>(`${this.api}/auth/establecer-password/`, datos);
+  }
+
+  /** Vincular es entrar en el proveedor: el backend prepara la ida (con mi sesión) y dice a dónde ir. */
+  vincular(proveedor: string) {
+    return this.http.post<{ url: string }>(
+      `${this.api}/auth/social/${encodeURIComponent(proveedor)}/vincular/`,
+      null,
+    );
+  }
 }
```

Establecer la contraseña cambia su *hash*, y con `CHECK_REVOKE_TOKEN` (módulo 35) el *access* que tiene la pestaña deja de valer. La respuesta trae otro, y el `AuthStore` (módulo 80) gana un método para quedárselo:

```diff
diff --git a/frontend/src/app/core/auth/auth-store.ts b/frontend/src/app/core/auth/auth-store.ts
--- a/frontend/src/app/core/auth/auth-store.ts
+++ b/frontend/src/app/core/auth/auth-store.ts
@@ -148,6 +148,11 @@ export class AuthStore {
     void this.router.navigateByUrl(RUTA_LOGIN);
   }
 
+  /** Tras poner o cambiar la contraseña: el access de antes ya no vale, y el servidor ha dado otro. */
+  adoptarAccess(access: string): void {
+    this._access.set(access);
+  }
+
   private cargarUsuario() {
     return this.http.get<Usuario>(`${this.api}/auth/me/`).pipe(tap((u) => this.usuario.set(u)));
   }
```

Lo que trae la URL al volver de vincular (`?vinculada=google` o `?error_social=…&proveedor=google`) tiene su tipo en las *interfaces* de la *feature*:

```typescript
// frontend/src/app/features/cuenta/interfaces/cuenta.models.ts
/** Con lo que vuelve el backend tras vincular: ?vinculada=google o ?error_social=…&proveedor=google */
export interface VueltaVinculacion {
  vinculada?: string;
  codigo?: string;
  proveedor?: string;
}
```

La *page*:

```typescript
// frontend/src/app/features/cuenta/pages/acceso/acceso.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { Router } from '@angular/router';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { IdentidadVinculada } from '../../../../core/api/tipos';
import { AuthStore } from '../../../../core/auth/auth-store';
import { mensajeSocial, Navegador, Social } from '../../../../core/auth/social';
import { Avisos } from '../../../../core/http/avisos';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { VueltaVinculacion } from '../../interfaces/cuenta.models';
import { CuentaApi } from '../../services/cuenta-api';

/**
 * Módulo 91: las formas de entrar de la cuenta. La contraseña (o establecer una, si la cuenta nació con Google) y los
 * proveedores: vincular uno es entrar en él (el backend lo une a ESTA cuenta) y desvincularlo, quitarlo. Nunca el
 * último: sin contraseña ni proveedores no habría forma de volver a entrar (el backend lo impide; aquí, ni se ofrece).
 */
@Component({
  selector: 'app-acceso',
  imports: [
    DatePipe,
    FormField,
    FormRoot,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
  ],
  templateUrl: './acceso.html',
})
export default class Acceso implements OnInit {
  private readonly api = inject(CuentaApi);
  private readonly auth = inject(AuthStore);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  private readonly confirmaciones = inject(Confirmaciones);
  private readonly navegador = inject(Navegador);
  private readonly router = inject(Router);
  protected readonly social = inject(Social);

  readonly vinculada = input<string>();
  readonly codigoSocial = input<string>(undefined, { alias: 'error_social' });
  readonly proveedor = input<string>();

  protected readonly acceso = injectQuery(() => ({
    queryKey: ['acceso'],
    queryFn: () => lastValueFrom(this.api.acceso()),
  }));

  protected readonly sinVincular = computed(() => {
    const vinculados = new Set(this.acceso.data()?.identidades.map((i) => i.proveedor));
    return this.social.proveedores().filter((p) => !vinculados.has(p.id));
  });

  protected readonly esElUltimo = computed(() => {
    const a = this.acceso.data();
    return !!a && !a.contrasena && a.identidades.length === 1;
  });

  protected readonly desvinculando = injectMutation(() => ({
    mutationFn: (i: IdentidadVinculada) => lastValueFrom(this.api.desvincular(i.proveedor)),
    onSuccess: (_: void, i: IdentidadVinculada) => {
      this.avisos.exito(`${i.nombre} ya no está vinculada a tu cuenta`);
      return this.queryClient.invalidateQueries({ queryKey: ['acceso'] });
    },
  }));

  protected readonly modelo = signal({ nueva: '' });
  protected readonly f = form(
    this.modelo,
    (r) => required(r.nueva, { message: 'Escribe una contraseña' }),
    {
      submission: {
        action: async (f) => {
          try {
            const { access } = await lastValueFrom(this.api.establecerPassword(this.modelo()));
            this.auth.adoptarAccess(access); // y esta pestaña sigue dentro
          } catch (e) {
            return erroresDelServidor(e, f);
          }
          this.avisos.exito('Contraseña establecida');
          await this.queryClient.invalidateQueries({ queryKey: ['acceso'] });
          return null;
        },
      },
    },
  );

  /** Lo que trajo la vuelta (se guarda al llegar: la URL se limpia para que F5 no lo repita). */
  private readonly vuelta = signal<VueltaVinculacion | null>(null);
  protected readonly resultado = computed(() => {
    const v = this.vuelta();
    if (!v) return null;
    return v.vinculada
      ? { bien: true, texto: `Cuenta de ${this.social.nombre(v.vinculada)} vinculada.` }
      : { bien: false, texto: mensajeSocial(v.codigo!, this.social.nombre(v.proveedor)) };
  });

  ngOnInit() {
    const [vinculada, codigo] = [this.vinculada(), this.codigoSocial()];
    if (vinculada || codigo) {
      this.vuelta.set({ vinculada, codigo, proveedor: this.proveedor() });
      this.router.navigate([], { queryParams: {}, replaceUrl: true });
    }
  }

  protected nombres(identidades: IdentidadVinculada[]) {
    return identidades.map((i) => i.nombre).join(' y ');
  }

  /** Vincular es entrar en el proveedor: el backend prepara la ida (con mi sesión) y el navegador va allí. */
  protected async vincular(proveedor: string) {
    const { url } = await lastValueFrom(this.api.vincular(proveedor));
    this.navegador.ir(url);
  }

  protected async desvincular(i: IdentidadVinculada) {
    const seguro = await this.confirmaciones.preguntar(
      `¿Desvincular ${i.nombre}?`,
      `Ya no podrás entrar en Gastos con tu cuenta de ${i.nombre} (${i.email}).`,
      'Desvincular',
    );
    if (seguro) this.desvinculando.mutate(i);
  }
}
```

```html
<!-- frontend/src/app/features/cuenta/pages/acceso/acceso.html -->
<h1 class="mb-1 text-2xl font-medium">Métodos de acceso</h1>
<p class="mb-4 text-sm text-texto-suave">Las formas de entrar en tu cuenta de Gastos.</p>
@if (resultado(); as r) {
  <p [attr.role]="r.bien ? 'status' : 'alert'" class="mb-4" [class.text-error]="!r.bien">
    {{ r.texto }}
  </p>
}

<h2 class="mb-2 text-lg font-medium">Contraseña</h2>
@if (acceso.data(); as a) {
  @if (a.contrasena) {
    <p class="mb-6 flex items-center gap-2"><mat-icon>password</mat-icon> Tienes contraseña.</p>
  } @else {
    <p class="mb-2 text-sm">
      Tu cuenta no tiene contraseña: entras con {{ nombres(a.identidades) }}. Si estableces una,
      podrás entrar también con tu email.
    </p>
    <form [formRoot]="f" class="mb-6 flex max-w-sm flex-col gap-2">
      <mat-form-field>
        <mat-label>Contraseña nueva</mat-label>
        <input matInput type="password" autocomplete="new-password" [formField]="f.nueva" />
        @if (f.nueva().invalid()) {
          <mat-error>{{ f.nueva().errors()[0].message }}</mat-error>
        }
      </mat-form-field>
      <button mat-flat-button type="submit" [disabled]="f().submitting()">
        Establecer contraseña
      </button>
    </form>
  }

  <h2 class="mb-2 text-lg font-medium">Cuentas vinculadas</h2>
  <ul class="divide-y rounded-lg border">
    @for (i of a.identidades; track i.proveedor) {
      <li class="flex items-center gap-3 p-3">
        <mat-icon>link</mat-icon>
        <div class="flex-1">
          <span class="block font-medium">{{ i.nombre }}</span>
          <span class="block text-sm">{{ i.email }}</span>
          <span class="block text-xs text-texto-suave"
            >Vinculada el {{ i.desde | date: 'mediumDate' }}</span
          >
        </div>
        <button
          mat-stroked-button
          (click)="desvincular(i)"
          [disabled]="esElUltimo() || desvinculando.isPending()"
          [attr.aria-describedby]="esElUltimo() ? 'ultimo' : null"
        >
          Desvincular
        </button>
      </li>
    }
    @for (p of sinVincular(); track p.id) {
      <li class="flex items-center gap-3 p-3">
        <mat-icon>link_off</mat-icon>
        <span class="flex-1 font-medium">{{ p.nombre }}</span>
        <button mat-stroked-button (click)="vincular(p.id)" [disabled]="!social.disponible()">
          Vincular
        </button>
      </li>
    }
  </ul>
  @if (esElUltimo()) {
    <p id="ultimo" class="mt-2 text-sm text-texto-suave">
      Es tu única forma de entrar: establece una contraseña o vincula otra cuenta antes de quitarla.
    </p>
  }
}
```

```diff
diff --git a/frontend/src/app/app.routes.ts b/frontend/src/app/app.routes.ts
--- a/frontend/src/app/app.routes.ts
+++ b/frontend/src/app/app.routes.ts
@@ -89,4 +89,6 @@ export const routes: Routes = [
         loadComponent: () => import('./features/cuenta/pages/aplicaciones/aplicaciones'),
       },
+      // Módulo 91: la contraseña y las cuentas de Google, GitHub o Apple con las que se entra
+      { path: 'acceso', loadComponent: () => import('./features/cuenta/pages/acceso/acceso') },
       // Backoffice (módulos 79 y 81): solo el personal; el código ni se descarga para los demás
       {
diff --git a/frontend/src/app/core/api/tipos.ts b/frontend/src/app/core/api/tipos.ts
--- a/frontend/src/app/core/api/tipos.ts
+++ b/frontend/src/app/core/api/tipos.ts
@@ -29,4 +29,7 @@ export type Notificacion = S['Notificacion'];
 export type TicketWs = S['TicketWs'];
 export type AplicacionConectada = S['AplicacionConectada']; // módulo 90, ejercicio 1
+export type ProveedoresSociales = S['ProveedoresSociales']; // módulo 91
+export type Acceso = S['Acceso'];
+export type IdentidadVinculada = S['IdentidadVinculada'];
 
 export type Rol = 'admin' | 'miembro' | 'lector';
diff --git a/frontend/src/app/core/layout/shell/shell.html b/frontend/src/app/core/layout/shell/shell.html
--- a/frontend/src/app/core/layout/shell/shell.html
+++ b/frontend/src/app/core/layout/shell/shell.html
@@ -53,4 +53,5 @@
           ><mat-icon>notifications</mat-icon> Notificaciones</a
         >
+        <a mat-menu-item routerLink="/acceso"><mat-icon>key</mat-icon> Métodos de acceso</a>
         <a mat-menu-item routerLink="/aplicaciones"
           ><mat-icon>apps</mat-icon> Aplicaciones conectadas</a
```

- **Vincular** es entrar en el proveedor: `POST /social/<id>/vincular/` (con el JWT: el *backend* sabe para qué cuenta) devuelve la URL y el navegador va allí. A la vuelta, el *backend* redirige a `/acceso?vinculada=google`; el componente lo guarda en una *signal* al iniciarse y limpia la URL (un F5 no repite el aviso).
- **Desvincular** pide confirmación, y no se ofrece si es el último método: el botón está deshabilitado y la página dice por qué. El *backend* lo impide igualmente (la SPA es comodidad; la regla está en el dominio).
- **Establecer contraseña** usa Signal Forms y `erroresDelServidor` (módulo 53): los motivos de la política de contraseñas salen en el campo. Si sale bien, `adoptarAccess` guarda el *access* nuevo que trae la respuesta y la pestaña sigue dentro.

## 16. Los tests y la contraprueba

### 16.1 Dominio y aplicación, sin base de datos

```python
# backend/usuarios/tests/domain/services/test_social_login.py
"""Las reglas del social login (módulo 91), sin base de datos ni proveedores."""

import pytest

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
from usuarios.domain.exceptions.email_no_verificado_exception import EmailNoVerificadoException
from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
from usuarios.domain.exceptions.identidad_no_vinculada_exception import IdentidadNoVinculadaException
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException
from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoMetodoDeAccesoException
from usuarios.domain.services.destino_seguro import destino_seguro
from usuarios.domain.services.social_login import decidir_entrada, decidir_vinculo
from usuarios.domain.vo.crear_cuenta import CrearCuenta
from usuarios.domain.vo.entrar import Entrar
from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso
from usuarios.domain.vo.perfil_externo import PerfilExterno

ANA = PerfilExterno(Proveedor.GOOGLE, "1081", " Ana@Gmail.com", True, "Ana", "García")


def test_el_perfil_normaliza_el_email_y_exige_sub():
    assert ANA.email == "ana@gmail.com"
    assert PerfilExterno(Proveedor.GITHUB, "7", "esto no es un email", True).email_verificado is False
    with pytest.raises(LoginSocialNoValidoException):
        PerfilExterno(Proveedor.APPLE, "")
    with pytest.raises(ProveedorNoDisponibleException):
        Proveedor.de("facebook")


def test_el_perfil_recorta_lo_que_no_cabe():
    # El name de GitHub admite 255 y el `user` de Apple lo escribe el navegador: sin recortar, un 500 en la vuelta
    largo = PerfilExterno(Proveedor.APPLE, "9", "a" * 250 + "@x.com", True, "N" * 300, "A" * 300)
    assert (len(largo.nombre), len(largo.apellidos)) == (150, 150)
    assert (largo.email, largo.email_verificado) == (None, False)  # 256 caracteres: no es un email
    with pytest.raises(LoginSocialNoValidoException):
        PerfilExterno(Proveedor.GITHUB, "1" * 256)


@pytest.mark.parametrize(
    "volver, destino",
    [
        ("/hogares/3/movimientos?mes=2026-10", "/hogares/3/movimientos?mes=2026-10"),
        (None, "/"),
        ("", "/"),
        ("hogares", "/"),  # relativa sin barra: el navegador la resolvería contra la página actual
        ("//otra.example/robar", "/"),  # protocol-relative: el navegador la entiende como https://otra.example
        ("/\\otra.example", "/"),  # algunos navegadores tratan "\" como "/"
        ("https://otra.example/", "/"),
        ("javascript:alert(1)", "/"),
        ("/ruta\r\nSet-Cookie: x=1", "/"),  # caracteres de control
        ("/" + "a" * 600, "/"),
        ("/api/v1/auth/social/google/entrar/", "/"),  # volvería a empezar el login al terminar: un bucle
        ("/api/v1/auth/yo/", "/"),  # un JSON, no una pantalla
        ("/api", "/"),
        ("/apis-de-bancos", "/apis-de-bancos"),  # una ruta de la SPA que empieza igual sí
    ],
)
def test_solo_se_vuelve_a_rutas_de_gastos(volver, destino):
    assert destino_seguro(volver) == destino


def test_entrar_con_una_identidad_ya_vinculada_no_mira_el_email():
    sin_email = PerfilExterno(Proveedor.GOOGLE, "1081")
    assert decidir_entrada(sin_email, dueno=7, existe_cuenta_con_su_email=False) == Entrar(7)


def test_una_cuenta_nueva_solo_con_email_verificado():
    assert decidir_entrada(ANA, dueno=None, existe_cuenta_con_su_email=False) == CrearCuenta(
        "ana@gmail.com", "Ana", "García"
    )
    for perfil in (PerfilExterno(Proveedor.GITHUB, "9", "ana@gmail.com", False), PerfilExterno(Proveedor.APPLE, "9")):
        with pytest.raises(EmailNoVerificadoException):
            decidir_entrada(perfil, dueno=None, existe_cuenta_con_su_email=False)


def test_el_email_de_una_cuenta_que_ya_existe_no_la_vincula():
    # Aunque el proveedor lo haya verificado: el dueño de la cuenta la vincula desde dentro
    with pytest.raises(CuentaYaExisteException) as e:
        decidir_entrada(ANA, dueno=None, existe_cuenta_con_su_email=True)
    assert e.value.contexto == {"proveedor": "Google"}


def test_vincular_a_mi_cuenta():
    assert decidir_vinculo(ANA, usuario_id=7, dueno=None, sub_actual=None) is True
    assert decidir_vinculo(ANA, usuario_id=7, dueno=7, sub_actual="1081") is False  # ya estaba: nada que hacer
    with pytest.raises(IdentidadDeOtraCuentaException):
        decidir_vinculo(ANA, usuario_id=7, dueno=8, sub_actual=None)
    with pytest.raises(ProveedorYaVinculadoException):  # ya tengo OTRA cuenta de Google
        decidir_vinculo(ANA, usuario_id=7, dueno=None, sub_actual="2222")


def test_nadie_se_queda_sin_forma_de_entrar():
    solo_google = MetodosDeAcceso(contrasena=False, proveedores=frozenset({Proveedor.GOOGLE}))
    with pytest.raises(UltimoMetodoDeAccesoException):
        solo_google.sin(Proveedor.GOOGLE)
    with pytest.raises(IdentidadNoVinculadaException):
        solo_google.sin(Proveedor.APPLE)
    dos = MetodosDeAcceso(contrasena=False, proveedores=frozenset({Proveedor.GOOGLE, Proveedor.APPLE}))
    assert dos.sin(Proveedor.GOOGLE).proveedores == {Proveedor.APPLE}
    con_contrasena = MetodosDeAcceso(contrasena=True, proveedores=frozenset({Proveedor.GOOGLE}))
    assert con_contrasena.sin(Proveedor.GOOGLE) == MetodosDeAcceso(True, frozenset())
```

```python
# usuarios/tests/fakes/proveedor_identidad_fake.py — IProveedorIdentidad en memoria (módulo 91)
from usuarios.application.ports.i_proveedor_identidad import IProveedorIdentidad
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.perfil_externo import PerfilExterno


class ProveedorIdentidadFake(IProveedorIdentidad):
    """Un proveedor que, a la vuelta, dice que la persona es `perfil` (o falla, si `fallo`). Apunta lo que le piden."""

    def __init__(self, proveedor=Proveedor.GOOGLE):
        self.proveedor = proveedor
        self.perfil = PerfilExterno(proveedor, "sub-ana", "ana@gmail.com", True, "Ana", "García")
        self.fallo: Exception | None = None
        self.transacciones, self.completadas = [], []

    def url_de_autorizacion(self, transaccion):
        self.transacciones.append(transaccion)
        return f"https://{self.proveedor}.example/authorize?state={transaccion.state}"

    def completar(self, transaccion, parametros):
        if self.fallo:
            raise self.fallo
        if not parametros.get("code"):
            raise LoginSocialNoValidoException()
        self.completadas.append((transaccion, parametros))
        return self.perfil
```

```python
# usuarios/tests/fakes/transacciones_fake.py — ITransacciones en memoria (módulo 91)
from usuarios.application.ports.i_transacciones import ITransacciones


class TransaccionesFake(ITransacciones):
    def __init__(self):
        self.guardadas = {}

    def guardar(self, transaccion):
        clave = f"clave-{len(self.guardadas) + 1}"
        self.guardadas[clave] = transaccion
        return clave

    def consumir(self, clave):
        return self.guardadas.pop(clave, None)
```

```python
# usuarios/tests/fakes/identidad_command_repository_fake.py — IIdentidadCommandRepository en memoria (módulo 91)
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository


class IdentidadCommandRepositoryFake(IIdentidadCommandRepository):
    def __init__(self):
        self.filas: dict[tuple[Proveedor, str], int] = {}  # (proveedor, sub) → usuario
        self.usos: list[tuple[Proveedor, str]] = []

    def dueno(self, proveedor, sub):
        return self.filas.get((proveedor, sub))

    def de_usuario(self, usuario_id):
        return {p: sub for (p, sub), u in self.filas.items() if u == usuario_id}

    def vincular(self, usuario_id, perfil):
        if (perfil.proveedor, perfil.sub) in self.filas:
            raise IdentidadDeOtraCuentaException(proveedor=perfil.proveedor.nombre)
        if perfil.proveedor in self.de_usuario(usuario_id):
            raise ProveedorYaVinculadoException(proveedor=perfil.proveedor.nombre)
        self.filas[(perfil.proveedor, perfil.sub)] = usuario_id

    def anotar_uso(self, proveedor, sub):
        self.usos.append((proveedor, sub))

    def desvincular(self, usuario_id, proveedor):
        self.filas = {k: u for k, u in self.filas.items() if not (u == usuario_id and k[0] == proveedor)}
```

```python
# usuarios/tests/fakes/proveedores_fake.py — IProveedores en memoria (módulo 91)
from usuarios.application.ports.i_proveedores import IProveedores
from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException
from usuarios.tests.fakes.proveedor_identidad_fake import ProveedorIdentidadFake


class ProveedoresFake(IProveedores):
    def __init__(self, *proveedores: ProveedorIdentidadFake):
        self.todos = {p.proveedor: p for p in proveedores}

    def disponibles(self):
        return list(self.todos)

    def de(self, proveedor):
        if proveedor not in self.todos:
            raise ProveedorNoDisponibleException()
        return self.todos[proveedor]
```

```python
# usuarios/tests/fakes/tokens_fake.py — ITokens en memoria (módulo 91)
from usuarios.application.ports.i_tokens import ITokens
from usuarios.domain.vo.par_de_tokens import ParDeTokens


class TokensFake(ITokens):
    def emitir(self, usuario_id):
        return ParDeTokens(access=f"access-{usuario_id}", refresh=f"refresh-{usuario_id}")
```

El *fake* de las cuentas (módulo 88) gana lo que `ICuentaCommandRepository` añade en §10.3, y la cuenta que nace de un proveedor tiene «otra forma de entrar» (§10.4). El test de `EstadoCuenta` cubre ese caso:

```diff
diff --git a/backend/usuarios/tests/fakes/cuenta_command_repository_fake.py b/backend/usuarios/tests/fakes/cuenta_command_repository_fake.py
--- a/backend/usuarios/tests/fakes/cuenta_command_repository_fake.py
+++ b/backend/usuarios/tests/fakes/cuenta_command_repository_fake.py
@@ -1,4 +1,4 @@
-# usuarios/tests/fakes/cuenta_command_repository_fake.py — ICuentaCommandRepository en memoria (módulos 35 y 88)
+# usuarios/tests/fakes/cuenta_command_repository_fake.py — ICuentaCommandRepository en memoria (módulos 35, 88 y 91)
 from usuarios.domain.enums.estado_cuenta import EstadoCuenta
 from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
@@ -7,13 +7,16 @@ from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaComm
 class CuentaCommandRepositoryFake(ICuentaCommandRepository):
     def __init__(self):
         self.usuarios: dict[int, dict] = {}
+        self.bloqueadas: list[int] = []
 
     def por_email(self, email):
         return next((pk for pk, u in self.usuarios.items() if u["email"].lower() == email.lower()), None)
 
     def estado(self, usuario_id):
         u = self.usuarios[usuario_id]
-        return EstadoCuenta.de(activa=u["activo"], con_contrasena=u["password"] is not None)
+        return EstadoCuenta.de(
+            activa=u["activo"], con_contrasena=u["password"] is not None, con_otro_acceso=u.get("otro_acceso", False)
+        )
 
     def crear_pendiente(self, *, email, nombre, apellidos):
         if self.por_email(email) is not None:
@@ -30,3 +33,20 @@ class CuentaCommandRepositoryFake(ICuentaCommandRepository):
 
     def cambiar_contrasena(self, usuario_id, password):
         self.usuarios[usuario_id]["password"] = password
+
+    def crear_verificada(self, *, email, nombre, apellidos):
+        if self.por_email(email) is not None:
+            raise EmailYaRegistradoException()
+        pk = len(self.usuarios) + 1
+        # crear_verificada: la cuenta nace de un proveedor social (módulo 91), sin contraseña
+        self.usuarios[pk] = {"email": email, "nombre": nombre, "password": None, "activo": True, "otro_acceso": True}
+        return pk
+
+    def activa(self, usuario_id):
+        return self.usuarios[usuario_id]["activo"]
+
+    def tiene_contrasena(self, usuario_id):
+        return self.usuarios[usuario_id]["password"] is not None
+
+    def bloquear(self, usuario_id):
+        self.bloqueadas.append(usuario_id)
diff --git a/backend/usuarios/tests/domain/enums/test_estado_cuenta.py b/backend/usuarios/tests/domain/enums/test_estado_cuenta.py
--- a/backend/usuarios/tests/domain/enums/test_estado_cuenta.py
+++ b/backend/usuarios/tests/domain/enums/test_estado_cuenta.py
@@ -4,7 +4,14 @@ from usuarios.domain.enums.estado_cuenta import EstadoCuenta
 
 
 def test_el_estado_de_una_cuenta():
-    assert EstadoCuenta.de(activa=False, con_contrasena=False) is EstadoCuenta.PENDIENTE  # sin completar el registro
-    assert EstadoCuenta.de(activa=True, con_contrasena=True) is EstadoCuenta.ACTIVA
-    assert EstadoCuenta.de(activa=True, con_contrasena=False) is EstadoCuenta.ACTIVA
-    assert EstadoCuenta.de(activa=False, con_contrasena=True) is EstadoCuenta.DESACTIVADA  # por soporte
+    assert (
+        EstadoCuenta.de(activa=False, con_contrasena=False, con_otro_acceso=False) is EstadoCuenta.PENDIENTE
+    )  # sin completar el registro
+    assert EstadoCuenta.de(activa=True, con_contrasena=True, con_otro_acceso=False) is EstadoCuenta.ACTIVA
+    assert EstadoCuenta.de(activa=True, con_contrasena=False, con_otro_acceso=True) is EstadoCuenta.ACTIVA
+    assert (
+        EstadoCuenta.de(activa=False, con_contrasena=True, con_otro_acceso=False) is EstadoCuenta.DESACTIVADA
+    )  # por soporte
+    # Módulo 91: creada con un proveedor (sin contraseña) y desactivada por soporte. NO es un registro pendiente:
+    # si lo fuera, "completar el registro" le pondría contraseña y la reactivaría
+    assert EstadoCuenta.de(activa=False, con_contrasena=False, con_otro_acceso=True) is EstadoCuenta.DESACTIVADA
```

```diff
diff --git a/backend/usuarios/tests/fakes/mundo.py b/backend/usuarios/tests/fakes/mundo.py
--- a/backend/usuarios/tests/fakes/mundo.py
+++ b/backend/usuarios/tests/fakes/mundo.py
@@ -1,3 +1,3 @@
-"""Los fakes de las cuentas y los use cases montados con ellos (módulo 88). Contract tests:
+"""Los fakes de las cuentas y los use cases montados con ellos (módulos 88 y 91). Contract tests:
 tests/infrastructure/database/repositories/test_command_repositories.py."""
 
@@ -5,16 +5,31 @@ from core.tests.fakes.publicador_eventos_fake import PublicadorEventosFake
 from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
 from usuarios.application.cambiar_contrasena_use_case.cambiar_contrasena_use_case import CambiarContrasenaUseCase
+from usuarios.application.completar_login_social_use_case.completar_login_social_use_case import (
+    CompletarLoginSocialUseCase,
+)
 from usuarios.application.completar_registro_use_case.completar_registro_use_case import CompletarRegistroUseCase
 from usuarios.application.confirmar_recuperacion_use_case.confirmar_recuperacion_use_case import (
     ConfirmarRecuperacionUseCase,
 )
+from usuarios.application.desvincular_use_case.desvincular_use_case import DesvincularUseCase
+from usuarios.application.empezar_login_social_use_case.empezar_login_social_use_case import EmpezarLoginSocialUseCase
+from usuarios.application.establecer_contrasena_use_case.establecer_contrasena_use_case import (
+    EstablecerContrasenaUseCase,
+)
+from usuarios.application.iniciar_sesion_use_case.iniciar_sesion_use_case import IniciarSesionUseCase
 from usuarios.application.solicitar_recuperacion_use_case.solicitar_recuperacion_use_case import (
     SolicitarRecuperacionUseCase,
 )
 from usuarios.application.solicitar_registro_use_case.solicitar_registro_use_case import SolicitarRegistroUseCase
+from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.tests.fakes.cuenta_command_repository_fake import CuentaCommandRepositoryFake
 from usuarios.tests.fakes.enlaces_fake import EnlacesFake
+from usuarios.tests.fakes.identidad_command_repository_fake import IdentidadCommandRepositoryFake
 from usuarios.tests.fakes.politica_de_contrasenas_fake import PoliticaDeContrasenasFake
+from usuarios.tests.fakes.proveedor_identidad_fake import ProveedorIdentidadFake
+from usuarios.tests.fakes.proveedores_fake import ProveedoresFake
 from usuarios.tests.fakes.sesiones_fake import SesionesFake
+from usuarios.tests.fakes.tokens_fake import TokensFake
+from usuarios.tests.fakes.transacciones_fake import TransaccionesFake
 
 
@@ -37,2 +52,16 @@ class Mundo:
             cuentas=self.cuentas, politica=politica, sesiones=self.sesiones, uow=self.uow
         )
+        # Módulo 91
+        self.google = ProveedorIdentidadFake(Proveedor.GOOGLE)
+        self.github = ProveedorIdentidadFake(Proveedor.GITHUB)
+        self.proveedores = ProveedoresFake(self.google, self.github)
+        self.transacciones, self.identidades = TransaccionesFake(), IdentidadCommandRepositoryFake()
+        self.uow_social = UnidadDeTrabajoFake(self.cuentas, self.identidades)
+        self.empezar = EmpezarLoginSocialUseCase(proveedores=self.proveedores, transacciones=self.transacciones)
+        self.completar = CompletarLoginSocialUseCase(
+            proveedores=self.proveedores, transacciones=self.transacciones, identidades=self.identidades,
+            cuentas=self.cuentas, uow=self.uow_social,
+        )  # fmt: skip
+        self.desvincular = DesvincularUseCase(identidades=self.identidades, cuentas=self.cuentas, uow=self.uow_social)
+        self.establecer = EstablecerContrasenaUseCase(cuentas=self.cuentas, politica=politica)
+        self.iniciar_sesion = IniciarSesionUseCase(cuentas=self.cuentas, tokens=TokensFake())
```

```python
# backend/usuarios/tests/application/test_completar_login_social_use_case.py
"""Los use cases del social login y de la sesión (módulo 91), con fakes: sin proveedores, HTTP ni base de datos."""

import pytest

from usuarios.application.completar_login_social_use_case.dtos.completar_login_social_input_dto import (
    CompletarLoginSocialInputDTO,
)
from usuarios.application.completar_login_social_use_case.dtos.login_social_completado_output_dto import (
    LoginSocialCompletadoOutputDTO,
)
from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
    EmpezarLoginSocialInputDTO,
)
from usuarios.application.establecer_contrasena_use_case.dtos.establecer_contrasena_input_dto import (
    EstablecerContrasenaInputDTO,
)
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.acceso_cancelado_exception import AccesoCanceladoException
from usuarios.domain.exceptions.contrasena_no_valida_exception import ContrasenaNoValidaException
from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
from usuarios.domain.exceptions.estado_no_valido_exception import EstadoNoValidoException
from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException
from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoMetodoDeAccesoException
from usuarios.domain.exceptions.ya_tiene_contrasena_exception import YaTieneContrasenaException
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.tests.fakes.mundo import Mundo

G = Proveedor.GOOGLE


def ida(mundo, proveedor=G, **kwargs):
    """Empezar: lo que el navegador se lleva (la URL del proveedor) y lo que guarda (la clave, en su cookie)."""
    return mundo.empezar.ejecutar(EmpezarLoginSocialInputDTO(proveedor, **kwargs))


def vuelta(mundo, ida_, proveedor=G, **parametros):
    """Volver del proveedor con el state de la ida (o el que se diga) y un code."""
    state = mundo.proveedores.de(proveedor).transacciones[-1].state
    datos = {"state": state, "code": "code-1"} | parametros
    return mundo.completar.ejecutar(CompletarLoginSocialInputDTO(proveedor, ida_.clave, datos))


def test_la_ida_genera_valores_aleatorios_y_guarda_la_transaccion():
    mundo = Mundo()
    a, b = ida(mundo, volver="/hogares/3"), ida(mundo, volver="//otra.example")
    t1, t2 = mundo.google.transacciones
    assert len({t1.state, t2.state, t1.nonce, t2.nonce}) == 4 and len(t1.code_verifier) >= 43
    assert (t1.volver, t2.volver) == ("/hogares/3", "/")  # el open redirect se corta al empezar
    assert t1.pkce is True  # lo decide el proveedor al empezar y se guarda: la vuelta canjea según eso
    assert mundo.transacciones.guardadas == {a.clave: t1, b.clave: t2}
    with pytest.raises(ProveedorNoDisponibleException):
        ida(mundo, Proveedor.APPLE)


def test_entrar_por_primera_vez_crea_una_cuenta_activa_sin_contrasena():
    mundo = Mundo()
    hecho = vuelta(mundo, ida(mundo, volver="/hogares"))
    assert hecho == LoginSocialCompletadoOutputDTO(1, Proposito.ENTRAR, "/hogares", cuenta_nueva=True)
    assert (
        mundo.cuentas.usuarios[1] | {"email": "ana@gmail.com", "activo": True, "password": None}
        == (mundo.cuentas.usuarios[1])
    )
    assert mundo.identidades.filas == {(G, "sub-ana"): 1}
    # La segunda vez, a la misma cuenta (y se anota el uso)
    assert vuelta(mundo, ida(mundo)) == LoginSocialCompletadoOutputDTO(1, Proposito.ENTRAR, "/")
    assert mundo.identidades.usos == [(G, "sub-ana")]


def test_sin_cookie_con_otro_state_o_dos_veces_no_se_canjea_nada():
    mundo = Mundo()
    a = ida(mundo)
    state = mundo.google.transacciones[-1].state
    for clave, parametros in [
        (None, {"state": state, "code": "c"}),  # sin la cookie (la vuelta no viene del navegador que empezó)
        ("inventada", {"state": state, "code": "c"}),
    ]:
        with pytest.raises(EstadoNoValidoException):
            mundo.completar.ejecutar(CompletarLoginSocialInputDTO(G, clave, parametros))
    with pytest.raises(EstadoNoValidoException):  # otro state: y la transacción ya se ha gastado
        mundo.completar.ejecutar(CompletarLoginSocialInputDTO(G, a.clave, {"state": "otro", "code": "c"}))
    with pytest.raises(EstadoNoValidoException):
        mundo.completar.ejecutar(CompletarLoginSocialInputDTO(G, a.clave, {"state": state, "code": "c"}))
    b = ida(mundo)
    vuelta(mundo, b)
    with pytest.raises(EstadoNoValidoException):  # la misma vuelta otra vez (reutilizar el callback)
        vuelta(mundo, b)
    assert len(mundo.google.completadas) == 1  # el proveedor solo vio un canje


def test_la_vuelta_de_un_proveedor_no_vale_para_otro():
    mundo = Mundo()
    a = ida(mundo, G)
    state = mundo.google.transacciones[-1].state
    with pytest.raises(EstadoNoValidoException):  # (mix-up: la respuesta de Google llega a la vuelta de GitHub)
        mundo.completar.ejecutar(CompletarLoginSocialInputDTO(Proveedor.GITHUB, a.clave, {"state": state, "code": "c"}))


def test_si_cancela_o_el_proveedor_falla_no_hay_cuenta_y_se_sabe_para_que_era():
    mundo = Mundo()
    with pytest.raises(AccesoCanceladoException) as e:
        vuelta(mundo, ida(mundo), error="access_denied", code=None)
    assert e.value.contexto == {"proposito": Proposito.ENTRAR}
    mundo.google.fallo = LoginSocialNoValidoException()
    with pytest.raises(LoginSocialNoValidoException):
        vuelta(mundo, ida(mundo))
    assert mundo.cuentas.usuarios == {} and mundo.identidades.filas == {}


@pytest.mark.parametrize("error", ["server_error", "temporarily_unavailable", "invalid_scope"])
def test_un_error_del_proveedor_no_es_que_la_persona_haya_cancelado(error, caplog):
    # Solo access_denied (y el de Apple) es "Has cancelado"; lo demás es un fallo, y queda en el log con su descripción
    mundo = Mundo()
    with pytest.raises(LoginSocialNoValidoException):
        vuelta(mundo, ida(mundo), error=error, error_description="Algo de la consola", code=None)
    assert f"error='{error}': Algo de la consola" in caplog.text and "state" not in caplog.text
    with pytest.raises(AccesoCanceladoException):
        vuelta(mundo, ida(mundo, Proveedor.GITHUB), Proveedor.GITHUB, error="access_denied", code=None)


def con_contrasena(mundo: Mundo, email: str) -> int:
    """Una cuenta con contraseña: registrada y completada."""
    pk = mundo.cuentas.crear_pendiente(email=email, nombre="", apellidos="")
    mundo.cuentas.completar_registro(pk, "una-clave-muy-larga")
    return pk


def test_no_se_vincula_sola_una_cuenta_que_ya_existe():
    mundo = Mundo()
    con_contrasena(mundo, "ana@gmail.com")
    with pytest.raises(CuentaYaExisteException):
        vuelta(mundo, ida(mundo))
    assert mundo.identidades.filas == {}  # ni identidad nueva ni sesión
    assert mundo.uow_social.deshechas == 1


def test_vincular_desde_dentro_aunque_el_email_sea_otro():
    mundo = Mundo()
    pk = con_contrasena(mundo, "ana@trabajo.example")
    hecho = vuelta(mundo, ida(mundo, proposito=Proposito.VINCULAR, usuario_id=pk))
    assert (hecho.usuario_id, hecho.proposito) == (pk, Proposito.VINCULAR)
    assert mundo.identidades.filas == {(G, "sub-ana"): pk}
    # Y desde ahora entra con Google
    assert vuelta(mundo, ida(mundo)).usuario_id == pk


def test_no_se_puede_vincular_la_identidad_de_otro():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))  # la cuenta 1 entra con Google (sub-ana)
    otro = con_contrasena(mundo, "luis@example.com")
    with pytest.raises(IdentidadDeOtraCuentaException) as e:
        vuelta(mundo, ida(mundo, proposito=Proposito.VINCULAR, usuario_id=otro))
    assert e.value.contexto["proposito"] is Proposito.VINCULAR  # → la SPA vuelve a «Métodos de acceso»
    with pytest.raises(ValueError):
        ida(mundo, proposito=Proposito.VINCULAR)  # vincular sin saber para quién: un fallo de programación


def test_quitar_un_proveedor_solo_si_queda_otra_forma_de_entrar():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))  # cuenta 1: solo Google
    with pytest.raises(UltimoMetodoDeAccesoException):
        mundo.desvincular.ejecutar(DesvincularInputDTO(1, G))
    mundo.github.perfil = PerfilExterno(Proveedor.GITHUB, "583231", "ana@gmail.com", True)
    vuelta(mundo, ida(mundo, Proveedor.GITHUB, proposito=Proposito.VINCULAR, usuario_id=1), Proveedor.GITHUB)
    mundo.desvincular.ejecutar(DesvincularInputDTO(1, G))
    assert mundo.identidades.de_usuario(1) == {Proveedor.GITHUB: "583231"}
    assert mundo.cuentas.bloqueadas == [1]  # con la cuenta bloqueada mientras se decide


def test_establecer_una_contrasena_a_una_cuenta_sin_ella():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))
    with pytest.raises(ContrasenaNoValidaException) as e:
        mundo.establecer.ejecutar(EstablecerContrasenaInputDTO(1, "corta"))
    assert e.value.campo == "nueva"
    mundo.establecer.ejecutar(EstablecerContrasenaInputDTO(1, "una-clave-muy-larga"))
    assert mundo.cuentas.comprobar_contrasena(1, "una-clave-muy-larga")
    with pytest.raises(YaTieneContrasenaException):  # cambiarla pide la actual: CambiarContrasena
        mundo.establecer.ejecutar(EstablecerContrasenaInputDTO(1, "otra-clave-muy-larga"))
    mundo.desvincular.ejecutar(DesvincularInputDTO(1, G))  # ahora sí: le queda la contraseña


def test_iniciar_sesion_es_el_mismo_para_todos_y_no_abre_cuentas_desactivadas():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))
    assert mundo.iniciar_sesion.ejecutar(IniciarSesionInputDTO(1)).refresh == "refresh-1"
    mundo.cuentas.usuarios[1]["activo"] = False  # desactivada por soporte
    with pytest.raises(CuentaDesactivadaException):
        mundo.iniciar_sesion.ejecutar(IniciarSesionInputDTO(1))
```

`ProveedorIdentidadFake` dice que la persona es `perfil` (o falla); `TransaccionesFake` las borra al consumirlas, como la caché. `ProveedoresFake` solo ofrece los proveedores que recibe (por eso `ida(mundo, Proveedor.APPLE)` da `ProveedorNoDisponibleException`), y `TokensFake` devuelve `access-<id>` y `refresh-<id>`. La `UnidadDeTrabajoFake` deshace lo hecho si algo falla: en `test_no_se_vincula_sola_una_cuenta_que_ya_existe` se comprueba que la transacción se deshizo. Y un modismo de estos tests: `d | {…} == d` comprueba que el diccionario `d` ya contiene esas claves con esos valores (si alguna faltara o fuera otra, la unión sería distinta de `d`).

### 16.2 Los proveedores, simulados con respx

Los *adapters* hablan HTTP con httpx; respx intercepta cada petición y contesta como lo haría el proveedor. `OIDCFalso` es un *OpenID Provider* completo en 100 líneas: *discovery*, JWKS (con una clave RSA (*Rivest–Shamir–Adleman*) nueva en cada test) y un *token endpoint* que comprueba PKCE, gasta cada *code* una vez y emite un ID token con el `nonce` de **la petición de autorización de ese *code***, como Google. Los tests negativos cambian lo que firma (`trampas`, `cabecera`, `firmar_con`).

```python
# backend/usuarios/tests/infrastructure/proveedor_falso.py
"""Proveedores de identidad de mentira para los tests (módulo 91), con respx: nada sale a Internet.

`OIDCFalso` es un OpenID Provider (discovery, JWKS y token endpoint) que se comporta como Google o Apple: el ID token
que emite lleva el nonce de la petición de autorización a la que corresponde el code, y comprueba PKCE si se usó.
`GitHubFalso` es OAuth 2.0 sin OIDC: un access token y una API (/user, /user/emails).
"""

import base64
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

TOKEN_DEL_PROVEEDOR = "ya29.token-del-proveedor"  # nunca debe llegar al navegador


def _query(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


class OIDCFalso:
    def __init__(self, respx_mock, emisor: str, client_id: str, *, pkce=True, form_post=False):
        self.emisor, self.client_id, self.pkce = emisor, client_id, pkce
        self.clave = RSAKey.generate_key(2048, parameters={"kid": "clave-1", "use": "sig", "alg": "RS256"})
        self.claves = [self.clave]  # las publicadas en el JWKS
        self.claims = {"sub": "1081", "email": "ana@gmail.com", "email_verified": True,
                       "given_name": "Ana", "family_name": "García"}  # fmt: skip
        self.trampas: dict = {}  # claims cambiados en el ID token (iss, aud, exp…): para los tests negativos
        self.cabecera: dict = {}  # cambios en la cabecera del ID token (alg, kid)
        self.firmar_con = None  # otra clave con la que firmar (una que no está en el JWKS)
        self.pendientes: dict[str, dict] = {}  # code → la petición de autorización
        self.canjes: list[dict] = []  # lo que ha llegado al token endpoint
        metadatos = {
            "issuer": emisor,
            "authorization_endpoint": f"{emisor}/authorize",
            "token_endpoint": f"{emisor}/token",
            "jwks_uri": f"{emisor}/jwks",
            "response_types_supported": ["code"],
            "id_token_signing_alg_values_supported": ["RS256"],
        }
        if pkce:
            metadatos["code_challenge_methods_supported"] = ["S256"]
        if form_post:
            metadatos["response_modes_supported"] = ["query", "form_post"]
        self.metadatos = metadatos
        self.discovery = respx_mock.get(f"{emisor}/.well-known/openid-configuration").mock(
            side_effect=lambda r: httpx.Response(200, json=self.metadatos)
        )
        self.jwks = respx_mock.get(f"{emisor}/jwks").mock(
            side_effect=lambda r: httpx.Response(200, json=KeySet(self.claves).as_dict(private=False))
        )
        self.token = respx_mock.post(f"{emisor}/token").mock(side_effect=self._token)

    def autorizar(self, url: str, **claims) -> dict:
        """La persona entra en el proveedor y acepta: lo que vuelve al navegador (code y state). `claims`: quién es."""
        peticion = _query(url)
        assert peticion["client_id"] == self.client_id and peticion["response_type"] == "code"
        code = secrets.token_urlsafe(16)
        self.pendientes[code] = peticion | {"claims": self.claims | claims}
        return {"code": code, "state": peticion["state"]}

    def id_token(self, **claims) -> str:
        ahora = int(time.time())
        datos = {"iss": self.emisor, "aud": self.client_id, "iat": ahora, "exp": ahora + 600} | claims | self.trampas
        cabecera = {"alg": "RS256", "kid": "clave-1"} | self.cabecera
        return jwt.encode(cabecera, {k: v for k, v in datos.items() if v is not None}, self.firmar_con or self.clave)

    def _token(self, request: httpx.Request) -> httpx.Response:
        datos = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.canjes.append(datos | {"_autorizacion": request.headers.get("authorization")})
        peticion = self.pendientes.pop(datos.get("code"), None)  # un code, una vez
        if peticion is None or datos.get("redirect_uri") != peticion["redirect_uri"]:
            return httpx.Response(400, json={"error": "invalid_grant"})
        if "code_challenge" in peticion:  # PKCE, como el de verdad
            hash_ = hashlib.sha256(datos.get("code_verifier", "").encode()).digest()
            if base64.urlsafe_b64encode(hash_).rstrip(b"=").decode() != peticion["code_challenge"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
        id_token = self.id_token(**peticion["claims"], nonce=peticion.get("nonce"))
        return httpx.Response(
            200,
            json={
                "access_token": TOKEN_DEL_PROVEEDOR,
                "token_type": "Bearer",
                "expires_in": 3599,
                "id_token": id_token,
            },
        )


class GitHubFalso:
    def __init__(self, respx_mock, web="https://github.example", api="https://api.github.example"):
        self.usuario = {"id": 583231, "login": "ana-dev", "name": "Ana García"}
        self.correos = [
            {"email": "ana@gmail.com", "primary": True, "verified": True, "visibility": "private"},
            {"email": "ana@antiguo.example", "primary": False, "verified": False, "visibility": None},
        ]
        self.pendientes: dict[str, dict] = {}
        self.canjes: list[dict] = []
        self.token = respx_mock.post(f"{web}/login/oauth/access_token").mock(side_effect=self._token)
        self.api_usuario = respx_mock.get(f"{api}/user").mock(side_effect=lambda r: self._api(r, self.usuario))
        self.api_correos = respx_mock.get(f"{api}/user/emails").mock(side_effect=lambda r: self._api(r, self.correos))

    def autorizar(self, url: str) -> dict:
        peticion = _query(url)
        code = secrets.token_urlsafe(16)
        self.pendientes[code] = peticion
        return {"code": code, "state": peticion["state"]}

    def _token(self, request: httpx.Request) -> httpx.Response:
        datos = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.canjes.append(datos)
        peticion = self.pendientes.pop(datos.get("code"), None)
        verifier_ok = peticion and base64.urlsafe_b64encode(
            hashlib.sha256(datos.get("code_verifier", "").encode()).digest()
        ).rstrip(b"=").decode() == peticion.get("code_challenge")
        if not verifier_ok:  # GitHub contesta los errores con un 200 (y "error" en el cuerpo)
            return httpx.Response(200, json={"error": "bad_verification_code"})
        return httpx.Response(200, json={"access_token": "gho_token-del-proveedor", "token_type": "bearer"})

    def _api(self, request: httpx.Request, cuerpo) -> httpx.Response:
        if request.headers.get("authorization") != "Bearer gho_token-del-proveedor":
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, json=cuerpo)
```

```python
# backend/usuarios/tests/infrastructure/conftest.py
"""Los tres proveedores, de mentira (respx), para los tests del social login (módulo 91)."""

from types import SimpleNamespace

import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from usuarios.tests.infrastructure.proveedor_falso import GitHubFalso, OIDCFalso

GOOGLE, APPLE = "https://accounts.google.example", "https://appleid.apple.example"
GITHUB_WEB, GITHUB_API = "https://github.example", "https://api.github.example"


@pytest.fixture
def proveedores(settings):
    clave_apple = ec.generate_private_key(ec.SECP256R1())
    pem = clave_apple.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    settings.FRONTEND_URL = "https://gastos.example"
    settings.SOCIAL_LOGIN = {
        "google": {"client_id": "gastos.apps.googleusercontent.example", "client_secret": "secreto-google", "emisor": GOOGLE},
        "github": {"client_id": "Iv23liGastos", "client_secret": "secreto-github", "web": GITHUB_WEB, "api": GITHUB_API},
        "apple": {"client_id": "com.example.gastos.web", "equipo": "EQUIPO1234", "clave_id": "CLAVE12345",
                  "clave_privada": pem.decode(), "emisor": APPLE},
    }  # fmt: skip
    with respx.mock(assert_all_called=False) as mock:  # una petición a algo no simulado: error (nada sale fuera)
        yield SimpleNamespace(
            google=OIDCFalso(mock, GOOGLE, "gastos.apps.googleusercontent.example"),
            apple=OIDCFalso(mock, APPLE, "com.example.gastos.web", pkce=False, form_post=True),  # Apple no anuncia PKCE
            github=GitHubFalso(mock, GITHUB_WEB, GITHUB_API),
            clave_apple=clave_apple.public_key(),
            http=mock,
        )
```

`respx.mock(assert_all_called=False)`: los tres proveedores están montados en cada test, aunque cada uno use uno. Y cualquier petición a algo que no esté simulado falla (`assert_all_mocked`, el valor por defecto): ningún test sale a Internet.

### 16.3 Los *adapters*: cada comprobación, con su test

```python
# backend/usuarios/tests/infrastructure/providers/test_proveedores.py
"""Los adapters de los proveedores (módulo 91) contra proveedores simulados con respx: cada comprobación, con su test.

Sin base de datos: un adapter solo habla con el proveedor y devuelve un PerfilExterno (o LoginSocialNoValidoException).
"""

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from joserfc import jwt
from joserfc.jwk import ECKey, RSAKey

from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial
from usuarios.infrastructure.providers.proveedores_configurados import ProveedoresConfigurados
from usuarios.tests.infrastructure.proveedor_falso import TOKEN_DEL_PROVEEDOR


def transaccion(proveedor=Proveedor.GOOGLE, nonce="nonce-1"):
    return TransaccionSocial(proveedor, "state-1", nonce, "v" * 64, Proposito.ENTRAR)


def query(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def b64(datos: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()


def completar(proveedor: Proveedor, falso, t=None, **claims):
    """Todo el viaje: la URL de ida, el proveedor la "atiende" y el adapter completa con lo que vuelve."""
    adapter = ProveedoresConfigurados().de(proveedor)
    t = t or transaccion(proveedor)
    return adapter.completar(t, falso.autorizar(adapter.url_de_autorizacion(t), **claims))


# ── La ida ──


def test_google_pide_openid_con_pkce_nonce_y_la_vuelta_registrada(proveedores):
    url = ProveedoresConfigurados().de(Proveedor.GOOGLE).url_de_autorizacion(transaccion())
    assert url.startswith("https://accounts.google.example/authorize?")
    q = query(url)
    assert q == {
        "response_type": "code",
        "client_id": "gastos.apps.googleusercontent.example",
        "redirect_uri": "https://gastos.example/api/v1/auth/social/google/vuelta/",
        "scope": "openid email profile",
        "state": "state-1",
        "nonce": "nonce-1",
        "prompt": "select_account",
        "code_challenge": q["code_challenge"],
        "code_challenge_method": "S256",
    }
    assert len(q["code_challenge"]) == 43 and q["code_challenge"] != "v" * 64  # el hash, nunca el verifier


def test_apple_vuelve_por_post_y_sin_pkce_si_no_lo_anuncia(proveedores):
    q = query(ProveedoresConfigurados().de(Proveedor.APPLE).url_de_autorizacion(transaccion(Proveedor.APPLE)))
    assert q["response_mode"] == "form_post" and q["scope"] == "openid name email" and q["nonce"] == "nonce-1"
    assert "code_challenge" not in q


def test_github_es_oauth_sin_nonce_pero_con_pkce(proveedores):
    q = query(ProveedoresConfigurados().de(Proveedor.GITHUB).url_de_autorizacion(transaccion(Proveedor.GITHUB)))
    assert q["scope"] == "user:email" and q["code_challenge_method"] == "S256" and "nonce" not in q
    assert q["redirect_uri"] == "https://gastos.example/api/v1/auth/social/github/vuelta/"


# ── La vuelta de un OpenID Provider: el canje y el ID token ──


def test_google_canjea_con_su_secreto_y_el_verifier(proveedores):
    perfil = completar(Proveedor.GOOGLE, proveedores.google)
    assert perfil == PerfilExterno(Proveedor.GOOGLE, "1081", "ana@gmail.com", True, "Ana", "García")
    canje = proveedores.google.canjes[0]
    assert canje["code_verifier"] == "v" * 64 and canje["redirect_uri"].endswith("/social/google/vuelta/")
    usuario, clave = base64.b64decode(canje["_autorizacion"].removeprefix("Basic ")).decode().split(":")
    assert (usuario, clave) == ("gastos.apps.googleusercontent.example", "secreto-google")  # client_secret_basic


def test_google_acepta_su_iss_sin_esquema(proveedores):
    proveedores.google.trampas = {"iss": "accounts.google.example"}
    assert completar(Proveedor.GOOGLE, proveedores.google).sub == "1081"


@pytest.mark.parametrize(
    "trampa",
    [
        pytest.param({"iss": "https://otro-emisor.example"}, id="iss de otro emisor"),
        pytest.param({"aud": "otra-aplicacion"}, id="aud de otra aplicación"),
        pytest.param(
            {"aud": "otra-aplicacion", "azp": "gastos.apps.googleusercontent.example"}, id="aud de otra con azp"
        ),
        pytest.param({"aud": ["otra-aplicacion", "gastos.apps.googleusercontent.example"]}, id="varios aud sin azp"),
        pytest.param({"exp": int(time.time()) - 120, "iat": int(time.time()) - 720}, id="caducado"),
        pytest.param({"exp": None}, id="sin exp"),
        pytest.param({"nonce": "nonce-de-otra-peticion"}, id="nonce de otra autenticación"),
        pytest.param({"nonce": None}, id="sin nonce"),
        pytest.param({"at_hash": "no-es-el-del-access-token"}, id="at_hash de otro access token"),
    ],
)
def test_un_id_token_que_no_cuadra_se_rechaza(proveedores, trampa):
    proveedores.google.trampas = trampa
    with pytest.raises(LoginSocialNoValidoException):
        completar(Proveedor.GOOGLE, proveedores.google)


def test_un_id_token_firmado_con_otra_clave_se_rechaza(proveedores):
    proveedores.google.firmar_con = RSAKey.generate_key(2048, parameters={"kid": "clave-1"})  # mismo kid, otra clave
    with pytest.raises(LoginSocialNoValidoException):
        completar(Proveedor.GOOGLE, proveedores.google)


def test_alg_none_y_hs256_con_la_clave_publica_se_rechazan(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    falso = proveedores.google
    ahora = int(time.time())
    claims = {"iss": falso.emisor, "aud": falso.client_id, "sub": "1081", "iat": ahora, "exp": ahora + 600,
              "nonce": "nonce-1"}  # fmt: skip
    sin_firma = f"{b64({'alg': 'none', 'kid': 'clave-1'})}.{b64(claims)}."
    # HS256 con la clave PÚBLICA (la del JWKS, que tiene cualquiera) como secreto: la confusión de algoritmos.
    # A mano: joserfc ni siquiera deja construir esa clave
    firmado = f"{b64({'alg': 'HS256', 'kid': 'clave-1'})}.{b64(claims)}"
    mac = hmac.new(falso.clave.as_pem(private=False), firmado.encode(), hashlib.sha256).digest()
    hs256 = f"{firmado}.{base64.urlsafe_b64encode(mac).rstrip(b'=').decode()}"
    for token in (sin_firma, hs256):
        with pytest.raises(LoginSocialNoValidoException):
            adapter.validar_id_token(token, "nonce-1")
    assert adapter.validar_id_token(falso.id_token(sub="1081", nonce="nonce-1"), "nonce-1")["sub"] == "1081"


def test_si_el_proveedor_rota_la_clave_se_pide_el_jwks_otra_vez_una_sola_vez(proveedores):
    falso = proveedores.google
    assert completar(Proveedor.GOOGLE, falso).sub == "1081"  # el JWKS, en la caché
    falso.clave = RSAKey.generate_key(2048, parameters={"kid": "clave-2", "use": "sig"})
    falso.claves, falso.cabecera = [falso.claves[0], falso.clave], {"kid": "clave-2"}
    assert completar(Proveedor.GOOGLE, falso).sub == "1081"
    assert falso.jwks.call_count == 2
    falso.cabecera = {"kid": "inventado"}
    with pytest.raises(LoginSocialNoValidoException):  # un kid que no existe: UNA petición más, no un bucle
        completar(Proveedor.GOOGLE, falso)
    assert falso.jwks.call_count == 3


def test_sin_id_token_no_hay_login(proveedores):
    """Un access token solo no dice quién es la persona (OAuth no es autenticación): sin ID token, nada."""
    proveedores.google.token.mock(
        return_value=httpx.Response(200, json={"access_token": TOKEN_DEL_PROVEEDOR, "token_type": "Bearer"})
    )
    with pytest.raises(LoginSocialNoValidoException):
        completar(Proveedor.GOOGLE, proveedores.google)


def test_un_code_que_el_proveedor_rechaza(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    adapter.url_de_autorizacion(transaccion())
    with pytest.raises(LoginSocialNoValidoException):
        adapter.completar(transaccion(), {"code": "inventado", "state": "state-1"})
    with pytest.raises(LoginSocialNoValidoException):
        adapter.completar(transaccion(), {"state": "state-1"})  # sin code


def test_pkce_un_verifier_distinto_no_canjea(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    vuelta = proveedores.google.autorizar(adapter.url_de_autorizacion(transaccion()))
    otra = TransaccionSocial(Proveedor.GOOGLE, "state-1", "nonce-1", "w" * 64, Proposito.ENTRAR)
    with pytest.raises(LoginSocialNoValidoException):  # (lo que haría quien intercepta el code: no tiene el verifier)
        adapter.completar(otra, vuelta)


def test_el_verifier_se_manda_segun_lo_que_pidio_la_ida_no_segun_el_discovery_de_ahora(proveedores):
    # Entre la ida y la vuelta caduca la caché del discovery y el documento ya no anuncia S256: la vuelta tiene que
    # mandar el verifier igual, porque la ida mandó el challenge (lo guarda la transacción)
    from django.core.cache import cache

    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    t = TransaccionSocial(Proveedor.GOOGLE, "state-1", "nonce-1", "v" * 64, Proposito.ENTRAR, pkce=adapter.usa_pkce())
    vuelta = proveedores.google.autorizar(adapter.url_de_autorizacion(t))
    proveedores.google.metadatos = {
        k: v for k, v in proveedores.google.metadatos.items() if k != "code_challenge_methods_supported"
    }
    cache.clear()
    assert adapter.completar(t, vuelta).sub == "1081"
    assert proveedores.google.canjes[0]["code_verifier"] == "v" * 64


def test_el_discovery_de_otro_emisor_no_se_usa(proveedores):
    proveedores.google.metadatos = proveedores.google.metadatos | {"issuer": "https://otro.example"}
    with pytest.raises(LoginSocialNoValidoException):
        ProveedoresConfigurados().de(Proveedor.GOOGLE).url_de_autorizacion(transaccion())


def test_iss_en_la_vuelta_tiene_que_ser_el_suyo(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    vuelta = proveedores.google.autorizar(adapter.url_de_autorizacion(transaccion()))
    with pytest.raises(LoginSocialNoValidoException):  # RFC 9207 (mix-up): la respuesta dice venir de otro
        adapter.completar(transaccion(), vuelta | {"iss": "https://otro.example"})
    assert proveedores.google.canjes == []  # y no se llega a canjear


def test_si_anuncia_el_iss_en_la_vuelta_tiene_que_venir(proveedores):
    # RFC 9207 §2.4: con authorization_response_iss_parameter_supported, una vuelta sin iss se rechaza (si no,
    # quitar el parámetro bastaría para saltarse la comprobación)
    proveedores.google.metadatos = proveedores.google.metadatos | {
        "authorization_response_iss_parameter_supported": True
    }
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    vuelta = proveedores.google.autorizar(adapter.url_de_autorizacion(transaccion()))
    with pytest.raises(LoginSocialNoValidoException):
        adapter.completar(transaccion(), {k: v for k, v in vuelta.items() if k != "iss"})
    assert proveedores.google.canjes == []
    assert adapter.completar(transaccion(), vuelta | {"iss": proveedores.google.emisor}).sub  # con él, entra


def test_si_el_proveedor_no_responde(proveedores):
    proveedores.http.get("https://accounts.google.example/.well-known/openid-configuration").mock(
        side_effect=httpx.ConnectTimeout("sin respuesta")
    )
    with pytest.raises(LoginSocialNoValidoException):
        ProveedoresConfigurados().de(Proveedor.GOOGLE).url_de_autorizacion(transaccion())


# ── Apple ──


def test_apple_se_autentica_con_un_jwt_es256_de_vida_corta(proveedores):
    completar(Proveedor.APPLE, proveedores.apple, email="x7k2@privaterelay.appleid.com", email_verified="true")
    canje = proveedores.apple.canjes[0]
    assert canje["client_id"] == "com.example.gastos.web" and canje["_autorizacion"] is None  # client_secret_post
    assert "code_verifier" not in canje  # no hubo challenge
    publica = ECKey.import_key(proveedores.clave_apple.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))  # fmt: skip
    secreto = jwt.decode(canje["client_secret"], publica, algorithms=["ES256"])
    assert secreto.header == {"alg": "ES256", "kid": "CLAVE12345", "typ": "JWT"}
    c = secreto.claims
    assert (c["iss"], c["sub"], c["aud"]) == ("EQUIPO1234", "com.example.gastos.web", "https://appleid.apple.example")
    assert 0 < c["exp"] - c["iat"] <= 300


def test_apple_el_nombre_de_user_y_el_email_del_id_token(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.APPLE)
    t = transaccion(Proveedor.APPLE)
    vuelta = proveedores.apple.autorizar(adapter.url_de_autorizacion(t), email="x7k2@privaterelay.appleid.com",
                                         email_verified="true", given_name=None, family_name=None)  # fmt: skip
    # `user` llega en el POST (solo la primera vez) y no va firmado: de ahí solo se toma el nombre
    user = json.dumps({"name": {"firstName": "Ana", "lastName": "García"}, "email": "otra@example.com"})
    perfil = adapter.completar(t, vuelta | {"user": user})
    assert perfil == PerfilExterno(Proveedor.APPLE, "1081", "x7k2@privaterelay.appleid.com", True, "Ana", "García")


# ── GitHub: sin ID token ──


def test_github_pregunta_a_su_api_y_usa_el_id_no_el_login(proveedores):
    perfil = completar(Proveedor.GITHUB, proveedores.github)
    assert perfil == PerfilExterno(Proveedor.GITHUB, "583231", "ana@gmail.com", True, "Ana García")
    canje = proveedores.github.canjes[0]
    assert canje["client_secret"] == "secreto-github" and canje["code_verifier"] == "v" * 64


def test_github_un_email_principal_sin_verificar_no_cuenta(proveedores):
    proveedores.github.correos = [{"email": "ana@gmail.com", "primary": True, "verified": False}]
    assert completar(Proveedor.GITHUB, proveedores.github).email_verificado is False


def test_github_avisa_de_los_errores_con_un_200(proveedores):
    adapter = ProveedoresConfigurados().de(Proveedor.GITHUB)
    adapter.url_de_autorizacion(transaccion(Proveedor.GITHUB))
    with pytest.raises(LoginSocialNoValidoException):  # {"error": "bad_verification_code"} con status 200
        adapter.completar(transaccion(Proveedor.GITHUB), {"code": "inventado"})
    proveedores.github.usuario = {"login": "sin-id"}
    with pytest.raises(LoginSocialNoValidoException):
        completar(Proveedor.GITHUB, proveedores.github)


def test_los_tokens_del_proveedor_no_salen_del_adapter(proveedores):
    perfil = completar(Proveedor.GOOGLE, proveedores.google)
    assert TOKEN_DEL_PROVEEDOR not in repr(perfil)  # el perfil solo lleva quién es
```

Tres que enseñan algo:

- **`test_un_id_token_que_no_cuadra_se_rechaza`**: cada caso cambia un *claim* con `trampas`, y `None` lo **quita** del *token* (`OIDCFalso` firma solo los que no son `None`). Así se prueba tanto «un `exp` vencido» como «sin `exp`».
- **`test_si_el_proveedor_rota_la_clave…`**: la 1.ª petición al JWKS llena la caché; la 2.ª llega al ver un `kid` que no está (la clave nueva); con un `kid` inventado hay **una** más y se rechaza, sin bucle de peticiones.
- **`test_alg_none_y_hs256…`**: el HS256 con la clave pública como secreto (la confusión de algoritmos, módulo 90 §4) se firma a mano con `hmac`, porque joserfc se niega a construir esa clave (`Asymmetric public keys must not be used as oct keys`).

Y dos que protegen lo que se decide antes de canjear: **`test_el_verifier_se_manda_segun_lo_que_pidio_la_ida…`** (la ida pidió PKCE y el *discovery* ya no lo anuncia: la vuelta manda el `code_verifier` igual, porque lo dice la transacción) y **`test_si_anuncia_el_iss_en_la_vuelta_tiene_que_venir`** (con `authorization_response_iss_parameter_supported`, quitar el `iss` de la vuelta no salta la comprobación).

### 16.4 De punta a punta en el *backend*

El navegador es el `Client` de Django (guarda las *cookies* como uno de verdad); los proveedores, los de respx; todo lo demás, de verdad: las vistas, los *use cases*, la caché, PostgreSQL y simplejwt.

```python
# backend/usuarios/tests/infrastructure/api/v1/test_social_api.py
"""El social login de punta a punta en el backend (módulo 91): el navegador es el Client de Django, los proveedores
son de mentira (respx) y todo lo demás es de verdad (vistas, use cases, caché, base de datos, simplejwt)."""

import json
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from django.core import mail
from django.test import Client
from rest_framework.test import APIClient

from conftest import UsuarioFactory
from usuarios.models import IdentidadExterna, Usuario
from usuarios.tests.infrastructure.proveedor_falso import TOKEN_DEL_PROVEEDOR

pytestmark = pytest.mark.django_db
A, S = "/api/v1/auth/", "/api/v1/auth/social/"
SPA = "https://gastos.example"


def entrar(navegador: Client, proveedor="google", volver=None) -> str:
    r = navegador.get(f"{S}{proveedor}/entrar/", {"volver": volver} if volver else {})
    assert r.status_code == 302, r.content
    return r["Location"]


def vuelta(navegador: Client, proveedor: str, datos: dict):
    """El navegador vuelve del proveedor: GET con la query; Apple, POST de formulario (form_post)."""
    url = f"{S}{proveedor}/vuelta/"
    if proveedor == "apple":
        return navegador.post(url, urlencode(datos), content_type="application/x-www-form-urlencoded")
    return navegador.get(url, datos)


def destino(r) -> tuple[str, dict]:
    assert r.status_code == 302, r.content
    partes = urlsplit(r["Location"])
    return f"{partes.scheme}://{partes.netloc}{partes.path}", {k: v[0] for k, v in parse_qs(partes.query).items()}


def error(r) -> str | None:
    return destino(r)[1].get("error_social")


def login_google(navegador: Client, falso, volver=None, **claims):
    return vuelta(navegador, "google", falso.autorizar(entrar(navegador, volver=volver), **claims))


# ── Entrar ──


def test_entrar_con_google_por_primera_vez_crea_la_cuenta_y_abre_la_sesion_de_siempre(proveedores):
    navegador = Client()
    ida = entrar(navegador, volver="/hogares/3")
    cookie = navegador.cookies["social_google"]
    assert ida.startswith("https://accounts.google.example/authorize?")
    assert (cookie["path"], cookie["httponly"], cookie["samesite"]) == ("/api/v1/auth/social/google/", True, "Lax")

    r = vuelta(navegador, "google", proveedores.google.autorizar(ida))
    assert destino(r) == (f"{SPA}/hogares/3", {})  # de vuelta a la SPA, adonde iba
    assert r.cookies["refresh"]["httponly"] and r.cookies["refresh"]["path"] == "/api/v1/auth/"
    assert r.cookies["social_google"].value == "" and "no-store" in r["Cache-Control"]  # la cookie, gastada
    # Patrón BFF: lo del proveedor no llega al navegador (ni en la URL, ni en una cookie, ni en el cuerpo)
    assert TOKEN_DEL_PROVEEDOR not in r["Location"] + str(r.cookies) + r.content.decode()

    ana = Usuario.objects.get(email="ana@gmail.com")
    assert (ana.is_active, ana.has_usable_password(), ana.nombre, ana.apellidos) == (True, False, "Ana", "García")
    assert list(ana.identidades.values_list("proveedor", "sub")) == [("google", "1081")]
    # La SPA, al arrancar, pide su access token con el refresh de siempre
    access = navegador.post(A + "refresh/").json()["access"]
    assert APIClient(HTTP_AUTHORIZATION=f"Bearer {access}").get(A + "me/").json()["email"] == "ana@gmail.com"


def test_la_segunda_vez_entra_en_la_misma_cuenta_aunque_el_email_haya_cambiado(proveedores):
    login_google(Client(), proveedores.google)
    r = login_google(Client(), proveedores.google, email="ana.garcia@gmail.com")
    assert destino(r) == (f"{SPA}/", {}) and Usuario.objects.count() == 1  # la identidad es el sub
    assert IdentidadExterna.objects.get().ultimo_uso is not None


# ── Las defensas de la vuelta ──


@pytest.mark.parametrize("caso", ["sin state", "otro state", "sin la cookie", "de otro navegador"])
def test_una_vuelta_que_no_empezo_aqui_no_canjea_nada(proveedores, caso):
    navegador = Client()
    datos = proveedores.google.autorizar(entrar(navegador))
    match caso:
        case "sin state":
            del datos["state"]
        case "otro state":
            datos["state"] = "el-del-atacante"
        case "sin la cookie":
            del navegador.cookies["social_google"]
        case "de otro navegador":  # CSRF en la vuelta: la víctima llega con el code y el state del atacante
            navegador = Client()
            entrar(navegador)
    assert error(vuelta(navegador, "google", datos)) == "estado_no_valido"
    assert proveedores.google.token.call_count == 0 and not Usuario.objects.exists()


def test_la_vuelta_caduca(proveedores, time_machine):
    time_machine.move_to(datetime.now(UTC), tick=True)
    navegador = Client()
    datos = proveedores.google.autorizar(entrar(navegador))
    time_machine.shift(601)  # SOCIAL_LOGIN_SEGUNDOS: la transacción ya no está en la caché
    assert error(vuelta(navegador, "google", datos)) == "estado_no_valido"


def test_la_vuelta_no_se_puede_reutilizar(proveedores):
    navegador = Client()
    datos = proveedores.google.autorizar(entrar(navegador))
    cookie = navegador.cookies["social_google"].value
    assert destino(vuelta(navegador, "google", datos))[0] == f"{SPA}/"
    navegador.cookies["social_google"] = cookie  # la misma petición otra vez (un historial, un log, un atacante)
    assert error(vuelta(navegador, "google", datos)) == "estado_no_valido"
    assert proveedores.google.token.call_count == 1


@pytest.mark.parametrize("proveedor", ["google", "apple"])
def test_un_code_de_otra_sesion_no_sirve(proveedores, proveedor):
    """Code injection: el atacante consigue un code de SU cuenta y lo mete en la vuelta del navegador de la víctima
    (con el state de la víctima). Google tiene PKCE y nonce; Apple, que no anuncia PKCE, solo el nonce."""
    falso = getattr(proveedores, proveedor)
    del_atacante = falso.autorizar(entrar(Client(), proveedor), sub="atacante", email="malo@example.com")
    victima = Client()
    de_la_victima = falso.autorizar(entrar(victima, proveedor))
    r = vuelta(victima, proveedor, {"code": del_atacante["code"], "state": de_la_victima["state"]})
    assert error(r) == "login_social_no_valido" and not Usuario.objects.exists()


def test_un_id_token_que_no_es_para_gastos_no_abre_nada(proveedores):
    proveedores.google.trampas = {"aud": "otra-aplicacion"}
    assert error(login_google(Client(), proveedores.google)) == "login_social_no_valido"
    assert not Usuario.objects.exists()


@pytest.mark.parametrize("volver", ["//otra.example/robar", "https://otra.example", "/\\otra.example", "javascript:x"])
def test_volver_solo_lleva_a_la_spa(proveedores, volver):
    r = login_google(Client(), proveedores.google, volver=volver)
    assert destino(r) == (f"{SPA}/", {})


def test_si_cancela_vuelve_al_login_con_el_motivo(proveedores):
    navegador = Client()
    datos = proveedores.google.autorizar(entrar(navegador))
    r = vuelta(navegador, "google", {"error": "access_denied", "state": datos["state"]})
    assert destino(r) == (f"{SPA}/login", {"error_social": "acceso_cancelado", "proveedor": "google"})


def test_un_proveedor_que_no_esta_configurado(proveedores, settings):
    del settings.SOCIAL_LOGIN["github"]
    assert error(Client().get(S + "github/entrar/")) == "proveedor_no_disponible"
    assert error(Client().get(S + "facebook/entrar/")) == "proveedor_no_disponible"
    assert [p["id"] for p in Client().get(S).json()["proveedores"]] == ["google", "apple"]


# ── Quién puede entrar ──


@pytest.mark.parametrize("proveedor", ["google", "github"])
def test_sin_email_verificado_no_se_crea_ninguna_cuenta(proveedores, proveedor):
    navegador = Client()
    if proveedor == "google":
        datos = proveedores.google.autorizar(entrar(navegador), email_verified=False)
    else:
        proveedores.github.correos = [{"email": "ana@gmail.com", "primary": True, "verified": False}]
        datos = proveedores.github.autorizar(entrar(navegador, "github"))
    assert error(vuelta(navegador, proveedor, datos)) == "email_no_verificado"
    assert not Usuario.objects.exists()


@pytest.mark.parametrize("activa", [True, False], ids=["con la cuenta activa", "con el registro sin completar"])
def test_el_email_de_una_cuenta_existente_no_da_acceso_a_ella(proveedores, activa):
    """Account takeover: alguien con un Google (o lo que sea) que dice ser ana@gmail.com no entra en la cuenta de
    Ana. Ni tampoco "reclama" un registro sin completar con ese email: eso solo lo hace quien abre el enlace del
    correo (módulo 35)."""
    if activa:
        ana = UsuarioFactory(email="ana@gmail.com")
    else:
        ana = Usuario.objects.create_user("ana@gmail.com", None, is_active=False)  # registrada, sin contraseña
    navegador = Client()
    r = login_google(navegador, proveedores.google)
    assert destino(r) == (f"{SPA}/login", {"error_social": "cuenta_existente", "proveedor": "google"})
    assert "refresh" not in r.cookies and not IdentidadExterna.objects.exists()
    assert Usuario.objects.get() == ana and Usuario.objects.get().password == ana.password  # sin tocar


def test_una_cuenta_desactivada_no_entra_ni_con_su_proveedor(proveedores):
    login_google(Client(), proveedores.google)
    Usuario.objects.update(is_active=False)  # desactivada por soporte
    r = login_google(Client(), proveedores.google)
    assert error(r) == "cuenta_desactivada" and "refresh" not in r.cookies


# ── Apple: form_post ──


def test_apple_vuelve_con_un_post_y_su_cookie_es_samesite_none(proveedores):
    navegador = Client()
    ida = entrar(navegador, "apple")
    cookie = navegador.cookies["social_apple"]
    assert (cookie["samesite"], cookie["secure"]) == ("None", True)  # Lax no viajaría en un POST desde Apple
    datos = proveedores.apple.autorizar(ida, email="x7k2@privaterelay.appleid.com", email_verified="true")
    user = json.dumps({"name": {"firstName": "Ana", "lastName": "García"}})
    r = vuelta(navegador, "apple", datos | {"user": user})
    assert destino(r) == (f"{SPA}/", {}) and r.cookies["refresh"]
    ana = Usuario.objects.get(email="x7k2@privaterelay.appleid.com")
    assert (ana.nombre, ana.apellidos) == ("Ana", "García")


def test_apple_cancelado(proveedores):
    navegador = Client()
    datos = proveedores.apple.autorizar(entrar(navegador, "apple"))
    r = vuelta(navegador, "apple", {"error": "user_cancelled_authorize", "state": datos["state"]})
    assert error(r) == "acceso_cancelado"


# ── Vincular y desvincular, desde dentro ──


def con_sesion(usuario) -> APIClient:
    c = APIClient()
    c.force_authenticate(usuario)
    return c


def test_vincular_google_a_mi_cuenta_y_entrar_con_el(proveedores):
    luis = UsuarioFactory(email="luis@trabajo.example")
    api = con_sesion(luis)
    r = api.post(S + "google/vincular/")
    assert r.status_code == 200 and r.cookies["social_google"]["httponly"]
    navegador = Client()
    navegador.cookies["social_google"] = r.cookies["social_google"].value  # el mismo navegador que la SPA
    datos = proveedores.google.autorizar(r.json()["url"], sub="luis-google", email="luis.personal@gmail.com")
    assert destino(vuelta(navegador, "google", datos)) == (f"{SPA}/acceso", {"vinculada": "google"})
    assert luis.identidades.get().sub == "luis-google"
    # Desde ahora, Google lleva a su cuenta (con otro email)
    assert destino(login_google(Client(), proveedores.google, sub="luis-google"))[0] == f"{SPA}/"
    assert APIClient().post(S + "google/vincular/").status_code == 401  # solo con sesión


def test_no_se_puede_vincular_el_google_de_otro(proveedores):
    login_google(Client(), proveedores.google)  # ana@gmail.com: sub 1081
    luis = con_sesion(UsuarioFactory())
    r = luis.post(S + "google/vincular/")
    navegador = Client()
    navegador.cookies["social_google"] = r.cookies["social_google"].value
    datos = proveedores.google.autorizar(r.json()["url"])  # sub 1081: el de Ana
    assert destino(vuelta(navegador, "google", datos)) == (
        f"{SPA}/acceso", {"error_social": "identidad_de_otra_cuenta", "proveedor": "google"}
    )  # fmt: skip


def test_metodos_de_acceso_sin_quedarse_nunca_sin_ninguno(proveedores):
    login_google(Client(), proveedores.google)
    api = con_sesion(Usuario.objects.get())
    acceso = api.get(A + "acceso/").json()
    assert acceso["contrasena"] is False
    assert [(i["proveedor"], i["nombre"], i["email"]) for i in acceso["identidades"]] == [
        ("google", "Google", "ana@gmail.com")
    ]
    r = api.delete(A + "acceso/google/")
    assert (r.status_code, r.json()["type"]) == (409, "ultimo_metodo_de_acceso")
    r = api.post(A + "establecer-password/", {"nueva": "123"})
    assert r.status_code == 400 and set(r.json()["errors"]) == {"nueva"}
    r = api.post(A + "establecer-password/", {"nueva": "una-clave-muy-larga-77"})
    assert r.status_code == 200  # con un access nuevo: el de antes ya no vale (CHECK_REVOKE_TOKEN)
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
    assert api.post(A + "establecer-password/", {"nueva": "otra-clave-muy-larga"}).status_code == 409
    assert api.delete(A + "acceso/google/").status_code == 204
    assert api.get(A + "acceso/").json() == {"contrasena": True, "identidades": []}
    assert api.delete(A + "acceso/google/").status_code == 404
    r = APIClient().post(A + "login/", {"email": "ana@gmail.com", "password": "una-clave-muy-larga-77"})
    assert r.status_code == 200


def test_una_cuenta_sin_contrasena_no_entra_con_contrasena(proveedores):
    login_google(Client(), proveedores.google)
    for password in ("", "!"):  # set_unusable_password guarda "!…": ni eso ni nada vale
        assert APIClient().post(A + "login/", {"email": "ana@gmail.com", "password": password}).status_code in (
            400,
            401,
        )


def test_lista_de_proveedores_con_el_origen_de_la_app(proveedores):
    assert Client().get(S).json() == {
        "origen": SPA,
        "proveedores": [{"id": "google", "nombre": "Google"}, {"id": "github", "nombre": "GitHub"},
                        {"id": "apple", "nombre": "Apple"}],
    }  # fmt: skip


def test_una_cuenta_social_desactivada_no_se_reactiva_por_la_recuperacion(
    proveedores, django_capture_on_commit_callbacks
):
    """Sin contraseña e inactiva parecía un registro sin completar: "Recuperar contraseña" le mandaba el enlace de
    completarlo y completarlo ponía contraseña e is_active = True. Una cuenta desactivada por soporte no recibe nada."""
    login_google(Client(), proveedores.google)
    usuario = Usuario.objects.get()
    Usuario.objects.update(is_active=False)  # desactivada por soporte
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post("/api/v1/auth/recuperar-password/", {"email": usuario.email})
        APIClient().post("/api/v1/auth/registro/", {"email": usuario.email})
    assert mail.outbox == []
    usuario.refresh_from_db()
    assert not usuario.is_active and not usuario.has_usable_password()
```

Tres que enseñan algo:

- **`test_un_code_de_otra_sesion_no_sirve`**: un *code* obtenido en **otra** sesión (robado, o el de la cuenta del atacante) llega a la vuelta de esta con el `state` correcto: la *authorization code injection* del RFC 9700 §4.5, en su versión más fuerte (el `state` no la para). Con Google lo paran dos cosas a la vez, PKCE (el *verifier* de esta sesión no corresponde a ese *code*) y el `nonce`; con Apple, que no anuncia PKCE, **solo** el `nonce`. La contraprueba lo demuestra (§16.6).
- **`test_el_email_de_una_cuenta_existente_no_da_acceso_a_ella`**: con la cuenta activa y con el registro sin completar; en los dos casos, ni sesión ni identidad, y la cuenta no cambia.
- **`test_entrar_con_google_por_primera_vez…`**: comprueba que el *token* del proveedor no aparece en la respuesta (ni en la URL, ni en una *cookie*, ni en el cuerpo) y que la SPA obtiene su *access token* con el *refresh* de siempre.

### 16.5 *Contract tests*

```diff
diff --git a/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py b/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
--- a/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
+++ b/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
@@ -1,14 +1,26 @@
-"""Contract tests de las cuentas (módulo 88): Django auth y los fakes, los mismos tests."""
+"""Contract tests de las cuentas (módulos 88 y 91): Django auth y los fakes, los mismos tests."""
 
 import pytest
 
 from usuarios.domain.enums.estado_cuenta import EstadoCuenta
+from usuarios.domain.enums.proposito import Proposito
+from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
+from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
+from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
+from usuarios.domain.vo.perfil_externo import PerfilExterno
+from usuarios.domain.vo.transaccion_social import TransaccionSocial
 from usuarios.infrastructure.auth.enlaces_django import EnlacesDjango
 from usuarios.infrastructure.auth.politica_de_contrasenas_django import PoliticaDeContrasenasDjango
+from usuarios.infrastructure.cache.transacciones_en_cache import TransaccionesEnCache
 from usuarios.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM
+from usuarios.infrastructure.database.repositories.identidad_command_repository_orm import (
+    IdentidadCommandRepositoryORM,
+)
 from usuarios.tests.fakes.cuenta_command_repository_fake import CuentaCommandRepositoryFake
 from usuarios.tests.fakes.enlaces_fake import EnlacesFake
+from usuarios.tests.fakes.identidad_command_repository_fake import IdentidadCommandRepositoryFake
 from usuarios.tests.fakes.politica_de_contrasenas_fake import PoliticaDeContrasenasFake
+from usuarios.tests.fakes.transacciones_fake import TransaccionesFake
 
 
@@ -41,2 +53,51 @@ def test_registro_pendiente_completar_y_contrasenas(piezas):
     cuentas.cambiar_contrasena(pk, "w9-Gz!kq-27-Lmp")
     assert cuentas.comprobar_contrasena(pk, "w9-Gz!kq-27-Lmp")
+
+
+# ── Módulo 91 ──
+
+
+@pytest.fixture(params=["memoria", "orm"])
+def social(request):
+    if request.param == "memoria":
+        return CuentaCommandRepositoryFake(), IdentidadCommandRepositoryFake(), TransaccionesFake()
+    request.getfixturevalue("db")
+    return CuentaCommandRepositoryORM(), IdentidadCommandRepositoryORM(), TransaccionesEnCache()
+
+
+def test_cuentas_verificadas_sin_contrasena(social):
+    cuentas, _, _ = social
+    pk = cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="García")
+    assert cuentas.activa(pk) and not cuentas.tiene_contrasena(pk) and cuentas.por_email("ana@gmail.com") == pk
+    with pytest.raises(EmailYaRegistradoException):
+        cuentas.crear_verificada(email="ana@gmail.com", nombre="", apellidos="")
+    cuentas.bloquear(pk)
+    cuentas.cambiar_contrasena(pk, "una-clave-muy-larga")
+    assert cuentas.tiene_contrasena(pk)
+
+
+def test_identidades(social):
+    cuentas, identidades, _ = social
+    ana = cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")
+    luis = cuentas.crear_verificada(email="luis@gmail.com", nombre="Luis", apellidos="")
+    google = PerfilExterno(Proveedor.GOOGLE, "1081", "ana@gmail.com", True)
+    identidades.vincular(ana, google)
+    identidades.vincular(ana, PerfilExterno(Proveedor.GITHUB, "583231"))
+    assert identidades.dueno(Proveedor.GOOGLE, "1081") == ana and identidades.dueno(Proveedor.GOOGLE, "1") is None
+    assert identidades.de_usuario(ana) == {Proveedor.GOOGLE: "1081", Proveedor.GITHUB: "583231"}
+    with pytest.raises(IdentidadDeOtraCuentaException):  # la constraint (proveedor, sub), aunque dos lleguen a la vez
+        identidades.vincular(luis, google)
+    with pytest.raises(ProveedorYaVinculadoException):  # la constraint (usuario, proveedor)
+        identidades.vincular(ana, PerfilExterno(Proveedor.GOOGLE, "otra-cuenta-de-google"))
+    identidades.anotar_uso(Proveedor.GOOGLE, "1081")
+    identidades.desvincular(ana, Proveedor.GOOGLE)
+    assert identidades.de_usuario(ana) == {Proveedor.GITHUB: "583231"} and identidades.de_usuario(luis) == {}
+
+
+def test_transacciones_de_un_solo_uso(social):
+    _, _, transacciones = social
+    t = TransaccionSocial(Proveedor.APPLE, "s", "n", "v" * 43, Proposito.VINCULAR, "/", usuario_id=7)
+    clave = transacciones.guardar(t)
+    assert transacciones.consumir("otra") is None
+    assert transacciones.consumir(clave) == t
+    assert transacciones.consumir(clave) is None
```

### 16.6 La contraprueba

Como en el módulo 90 (§17.7): un *script* que quita **una** defensa cada vez, ejecuta los tests que deberían detectarlo y lo deja como estaba. Las defensas en dos capas se quitan juntas. No forma parte de Gastos: guárdalo como `contraprueba.py` en la raíz del repositorio (junto a `backend/`).

```python
# contraprueba.py
"""Contraprueba del módulo 91: quita cada defensa del social login (una a una) y comprueba que su test FALLA.
Luego lo deja todo como estaba.

Uso, desde la raíz del repositorio (con la base de datos de los tests disponible, como para pytest):
    python3 contraprueba.py [filtro]          p. ej. python3 contraprueba.py Apple
Los casos "ej…" necesitan el código de los ejercicios; sin él, se saltan. Un caso del cuerpo que no encuentra su
texto también se salta, pero cuenta como defensa sin comprobar.
"""

import os
import subprocess
import sys

B = os.path.abspath(os.environ.get("GASTOS_BACKEND", "backend"))
T = "usuarios/tests/"
API = T + "infrastructure/api/v1/test_social_api.py::"
PROV = T + "infrastructure/providers/test_proveedores.py::"
CONTRATOS = T + "infrastructure/database/repositories/test_command_repositories.py::"
APP = T + "application/test_completar_login_social_use_case.py::"
DOM = T + "domain/services/test_social_login.py"
OIDC = "usuarios/infrastructure/providers/proveedor_oidc.py"
SOCIAL = "usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py"
DECIDIR = "usuarios/domain/services/social_login.py"
DESTINO = "usuarios/domain/services/destino_seguro.py"
PERFIL = "usuarios/domain/vo/perfil_externo.py"
METODOS = "usuarios/domain/vo/metodos_de_acceso.py"
SESION = "usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py"
COOKIE = "usuarios/infrastructure/api/v1/views/cookie_social.py"

# (qué se quita, [(archivo, texto original, texto sin la defensa)…], tests que deben fallar). El texto original puede
# ser una tupla: el que esté (el del cuerpo del módulo o el de después de los ejercicios)
CASOS = [
    (
        "state: la vuelta es de esta petición",
        [(SOCIAL, "            or not hmac.compare_digest(transaccion.state.encode(), state.encode())  # en tiempo constante\n", "")],
        [API + "test_una_vuelta_que_no_empezo_aqui_no_canjea_nada"],
    ),
    (
        "transacción de un solo uso",
        [("usuarios/infrastructure/cache/transacciones_en_cache.py", "if datos is None or not cache.delete(_clave_cache(clave)):", "if datos is None:")],
        [API + "test_la_vuelta_no_se_puede_reutilizar", CONTRATOS + "test_transacciones_de_un_solo_uso"],
    ),
    (
        "la vuelta, del proveedor al que se fue (mix-up)",
        [(SOCIAL, "            or transaccion.proveedor is not entrada.proveedor\n", "")],
        [APP + "test_la_vuelta_de_un_proveedor_no_vale_para_otro"],
    ),
    (
        "iss en la vuelta (RFC 9207)",
        [(OIDC, ('if "iss" in parametros and ', "if iss is not None and not self.iss_de_respuesta_valido"), "if False and ")],
        [PROV + "test_iss_en_la_vuelta_tiene_que_ser_el_suyo"],
    ),
    (
        "discovery: el issuer exacto",
        [(OIDC, 'if metadatos.get("issuer") != ', 'if False and metadatos.get("issuer") != ')],
        [PROV + "test_el_discovery_de_otro_emisor_no_se_usa"],
    ),
    (
        "PKCE si el proveedor lo anuncia",
        [(OIDC, 'return "S256" in self._metadatos().get("code_challenge_methods_supported", [])', "return False")],
        [PROV + "test_google_pide_openid_con_pkce_nonce_y_la_vuelta_registrada"],
    ),
    (
        "PKCE: lo que pidió la ida",
        [(OIDC, "return transaccion.pkce if transaccion.pkce is not None else self.usa_pkce()", "return self.usa_pkce()")],
        [PROV + "test_el_verifier_se_manda_segun_lo_que_pidio_la_ida_no_segun_el_discovery_de_ahora"],
    ),
    (
        "iss en la vuelta: si se anuncia, tiene que venir",
        [(OIDC, '"iss" not in parametros and self._metadatos().get("authorization_response_iss_parameter_supported")',
          "False")],
        [PROV + "test_si_anuncia_el_iss_en_la_vuelta_tiene_que_venir"],
    ),
    (
        "ID token: nonce",
        [(OIDC, 'params={"nonce": nonce, ', 'params={"nonce": None, ')],
        [PROV + "test_un_id_token_que_no_cuadra_se_rechaza", API + "test_un_code_de_otra_sesion_no_sirve"],
    ),
    (
        "ID token: iss",
        [(OIDC, ('                    "iss": {"essential": True, "values": self.emisores()},\n',  # el del cuerpo
                 '                    "iss": {"essential": True, "validate": lambda claims, iss: self.iss_valido(iss, claims)},\n'),
          "")],
        [PROV + "test_un_id_token_que_no_cuadra_se_rechaza"],
    ),
    (
        "ID token: aud",
        [(OIDC, '                    "aud": {"essential": True, "value": self.client_id},\n', "")],
        [PROV + "test_un_id_token_que_no_cuadra_se_rechaza"],
    ),
    (
        "ID token: at_hash",
        [(OIDC, '"access_token": access_token}', '"access_token": None}')],
        [PROV + "test_un_id_token_que_no_cuadra_se_rechaza"],
    ),
    (
        "ID token: lista blanca de algoritmos",
        [(OIDC, 'algoritmos = ("RS256",)', 'algoritmos = ("RS256", "none")')],
        [PROV + "test_alg_none_y_hs256_con_la_clave_publica_se_rechazan"],
    ),
    (
        "email verificado para crear una cuenta",
        [(DECIDIR, "if not perfil.email or not perfil.email_verificado:", "if not perfil.email:")],
        [API + "test_sin_email_verificado_no_se_crea_ninguna_cuenta", DOM],
    ),
    (
        "el perfil, recortado a lo que cabe",
        [(PERFIL, '(self.nombre or "")[:MAXIMO_NOMBRE]', '(self.nombre or "")')],
        [DOM + "::test_el_perfil_recorta_lo_que_no_cabe"],
    ),
    (
        "cancelar es solo access_denied",
        [(SOCIAL, "if error in CANCELACIONES:", "if True:")],
        [APP + "test_un_error_del_proveedor_no_es_que_la_persona_haya_cancelado"],
    ),
    (
        "GitHub: el principal, verificado",
        [("usuarios/infrastructure/providers/github.py", 'email_verificado=principal.get("verified") is True,', "email_verificado=True,")],
        [PROV + "test_github_un_email_principal_sin_verificar_no_cuenta"],
    ),
    (
        "takeover: vincular por el email",  # quitar la defensa = la política contraria (vincular por email)
        [(SOCIAL, "        dueno = self.identidades.dueno(perfil.proveedor, perfil.sub)\n        existe =",
          "        dueno = self.identidades.dueno(perfil.proveedor, perfil.sub) or self.cuentas.por_email(perfil.email or '')\n        existe =")],
        [API + "test_el_email_de_una_cuenta_existente_no_da_acceso_a_ella"],
    ),
    (
        "volver: solo rutas de la SPA",
        [(DESTINO, ('    if not volver or len(volver) > MAXIMO or not volver.startswith("/") or volver.startswith(("//", "/\\\\")):\n        return "/"\n',  # el del cuerpo
                    '    if not volver or len(volver) > maximo or not volver.startswith("/") or volver.startswith(("//", "/\\\\")):\n        return "/"\n'),
          '    return volver or "/"\n')],
        [API + "test_volver_solo_lleva_a_la_spa", DOM + "::test_solo_se_vuelve_a_rutas_de_gastos"],
    ),
    (
        "el último método de acceso",
        [(METODOS, "        if not quedan.contrasena and not quedan.proveedores:\n            raise UltimoMetodoDeAccesoException()\n", "")],
        [API + "test_metodos_de_acceso_sin_quedarse_nunca_sin_ninguno"],
    ),
    (
        "cuenta desactivada",
        [(SESION, "if not self.cuentas.activa(entrada.usuario_id):", "if False:")],
        [API + "test_una_cuenta_desactivada_no_entra_ni_con_su_proveedor"],
    ),
    (
        "Apple: cookie SameSite=None para el form_post",
        [(COOKIE, 'samesite="None" if ida.form_post else "Lax"', 'samesite="Lax"')],
        [API + "test_apple_vuelve_con_un_post_y_su_cookie_es_samesite_none"],
    ),
    # ── Ejercicios ──
    (
        "ej1: Microsoft, el iss de su tenant",
        [("usuarios/infrastructure/providers/microsoft.py",
          'return isinstance(tid, str) and bool(tid) and iss == self.issuer_del_discovery().replace("{tenantid}", tid)',
          "return True")],
        [T + "infrastructure/providers/test_microsoft.py::test_el_iss_es_el_de_su_tenant"],
    ),
    (
        "ej1: Microsoft, iss de la vuelta con tenant",
        [("usuarios/infrastructure/providers/microsoft.py", "return GUID.fullmatch(tid) is not None", "return True")],
        [T + "infrastructure/providers/test_microsoft.py::test_el_iss_de_la_vuelta_es_el_de_su_tenant"],
    ),
    (
        "ej1: el iss de la vuelta, el del ID token",
        [(OIDC, 'if iss is not None and not self.mismo_emisor(iss, claims["iss"]):', "if False:")],
        [T + "infrastructure/providers/test_microsoft.py::test_el_iss_de_la_vuelta_es_el_de_su_tenant"],
    ),
    (
        "ej1: Microsoft, email verificado solo con xms_edov",
        [("usuarios/infrastructure/providers/microsoft.py", 'email_verificado=es_cierto(claims.get("xms_edov"))',
          "email_verificado=perfil.email_verificado")],
        [T + "infrastructure/providers/test_microsoft.py::test_el_email_solo_cuenta_como_verificado_con_xms_edov"],
    ),
    (
        "ej2: aviso al vincular",
        [(SOCIAL, '            self.eventos.publicar(ProveedorVinculadoEvent(usuario_id, perfil.proveedor.nombre, perfil.email or ""))\n', "")],
        [API + "test_al_vincular_llega_un_aviso_al_email_de_gastos",
         APP + "test_vincular_un_proveedor_avisa_y_entrar_o_crear_la_cuenta_no"],
    ),
    (
        "ej3: el login del AS pasa por IniciarSesion",
        [("oauth/infrastructure/web/views/iniciar_sesion_view.py", "        cuentas.iniciar_sesion().ejecutar(entrada)", "        pass")],
        [API + "test_el_login_con_contrasena_del_authorization_server_pasa_por_iniciar_sesion"],
    ),
    (
        "ej3: desde el AS, solo de vuelta a /authorize",
        [("usuarios/infrastructure/api/v1/views/entrar_social_view.py", "volver = volver if volver.startswith(AUTORIZAR) and len(volver) <= MAXIMO_AUTORIZAR else LOGIN_AUTORIZACION",
          "volver = volver")],
        [API + "test_desde_el_authorization_server_solo_se_vuelve_a_authorize"],
    ),
    # Defensas en dos capas: quitar UNA no rompe nada (la otra sigue); quitando las dos, el test falla
    (
        "la identidad de otro (dominio + constraint)",
        [
            (DECIDIR, "    if dueno is not None and dueno != usuario_id:\n        raise IdentidadDeOtraCuentaException(proveedor=perfil.proveedor.nombre)\n", ""),
            ("usuarios/infrastructure/database/repositories/identidad_command_repository_orm.py",
             '        "identidad_externa_unica": IdentidadDeOtraCuentaException,\n', ""),
        ],
        [API + "test_no_se_puede_vincular_el_google_de_otro"],
    ),
    (
        "Google: PKCE + nonce contra la inyección del code",
        [
            (OIDC, 'return "S256" in self._metadatos().get("code_challenge_methods_supported", [])', "return False"),
            (OIDC, 'params={"nonce": nonce, ', 'params={"nonce": None, '),
        ],
        [API + "test_un_code_de_otra_sesion_no_sirve[google]"],
    ),
]


def main():
    filtro = sys.argv[1] if len(sys.argv) > 1 else ""
    malos = []
    for nombre, cambios, tests in CASOS:
        if filtro not in nombre:
            continue
        copias = {}
        try:
            for archivo, original, cambiado in cambios:
                ruta = os.path.join(B, archivo)
                if not os.path.exists(ruta):
                    raise LookupError(f"{archivo}: no existe (¿falta el commit de los ejercicios?)")
                texto = open(ruta).read()
                copias.setdefault(ruta, texto)  # el original (si hay dos cambios en un archivo, el segundo va encima)
                if isinstance(original, tuple):
                    original = next((o for o in original if o in texto), original[0])
                if texto.count(original) != 1:
                    raise LookupError(f"{archivo}: el texto original no está (o está más de una vez)")
                open(ruta, "w").write(texto.replace(original, cambiado))
            r = subprocess.run(["uv", "run", "pytest", "-q", "-p", "no:randomly", *tests], cwd=B, capture_output=True,
                               text=True)  # fmt: skip
        except LookupError as e:
            print(f"(se salta)    {nombre:48}  {e}")
            if not nombre.startswith("ej"):  # un caso del cuerpo que no se encuentra no ha probado nada
                malos.append(nombre)
            continue
        finally:
            for ruta, texto in copias.items():
                open(ruta, "w").write(texto)
        resumen = r.stdout.strip().splitlines()[-1]
        ok = r.returncode != 0 and "failed" in resumen
        print(f"{'FALLA (bien)' if ok else '¡NO FALLA!'}  {nombre:48}  {resumen}")
        if not ok:
            malos.append(nombre)
    print(
        f"\n{len(malos)} defensas sin test que las detecte: {malos}"
        if malos
        else "\nTodas las defensas tienen su test."
    )


main()
```

Ejecución real contra el cuerpo del módulo (`python3 contraprueba.py` desde la raíz del repositorio; los casos de los ejercicios se saltan aquí y se ven en su solución):

```text
FALLA (bien)  state: la vuelta es de esta petición              3 failed, 1 passed, 1 warning in 18.23s
FALLA (bien)  transacción de un solo uso                        2 failed, 1 passed, 1 warning in 1.93s
FALLA (bien)  la vuelta, del proveedor al que se fue (mix-up)   1 failed, 1 warning in 0.31s
FALLA (bien)  iss en la vuelta (RFC 9207)                       1 failed, 1 warning in 0.68s
FALLA (bien)  discovery: el issuer exacto                       1 failed, 1 warning in 0.74s
FALLA (bien)  PKCE si el proveedor lo anuncia                   1 failed, 1 warning in 0.59s
FALLA (bien)  PKCE: lo que pidió la ida                         1 failed, 1 warning in 0.38s
FALLA (bien)  iss en la vuelta: si se anuncia, tiene que venir  1 failed, 1 warning in 0.49s
FALLA (bien)  ID token: nonce                                   3 failed, 8 passed, 1 warning in 4.64s
FALLA (bien)  ID token: iss                                     1 failed, 8 passed, 1 warning in 2.64s
FALLA (bien)  ID token: aud                                     1 failed, 8 passed, 1 warning in 2.76s
FALLA (bien)  ID token: at_hash                                 1 failed, 8 passed, 1 warning in 3.57s
FALLA (bien)  ID token: lista blanca de algoritmos              1 failed, 2 warnings in 0.45s
FALLA (bien)  email verificado para crear una cuenta            3 failed, 20 passed, 1 warning in 2.53s
FALLA (bien)  el perfil, recortado a lo que cabe                1 failed, 1 warning in 0.25s
FALLA (bien)  cancelar es solo access_denied                    3 failed, 1 warning in 0.44s
FALLA (bien)  GitHub: el principal, verificado                  1 failed, 1 warning in 0.44s
FALLA (bien)  takeover: vincular por el email                   2 failed, 1 warning in 1.53s
FALLA (bien)  volver: solo rutas de la SPA                      14 failed, 4 passed, 1 warning in 2.19s
FALLA (bien)  el último método de acceso                        1 failed, 1 warning in 2.30s
FALLA (bien)  cuenta desactivada                                1 failed, 1 warning in 1.46s
FALLA (bien)  Apple: cookie SameSite=None para el form_post     1 failed, 1 warning in 1.58s
(se salta)    ej1: Microsoft, el iss de su tenant               usuarios/infrastructure/providers/microsoft.py: no existe (¿falta el commit de los ejercicios?)
(se salta)    ej1: Microsoft, iss de la vuelta con tenant       usuarios/infrastructure/providers/microsoft.py: no existe (¿falta el commit de los ejercicios?)
(se salta)    ej1: el iss de la vuelta, el del ID token         usuarios/infrastructure/providers/proveedor_oidc.py: el texto original no está (o está más de una vez)
(se salta)    ej1: Microsoft, email verificado solo con xms_edov  usuarios/infrastructure/providers/microsoft.py: no existe (¿falta el commit de los ejercicios?)
(se salta)    ej2: aviso al vincular                            usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py: el texto original no está (o está más de una vez)
(se salta)    ej3: el login del AS pasa por IniciarSesion       oauth/infrastructure/web/views/iniciar_sesion_view.py: el texto original no está (o está más de una vez)
(se salta)    ej3: desde el AS, solo de vuelta a /authorize     usuarios/infrastructure/api/v1/views/entrar_social_view.py: el texto original no está (o está más de una vez)
FALLA (bien)  la identidad de otro (dominio + constraint)       1 failed, 1 warning in 2.28s
FALLA (bien)  Google: PKCE + nonce contra la inyección del code  1 failed, 1 warning in 1.67s

Todas las defensas tienen su test.
```

Lo que enseña:

- **"takeover: vincular por el email"** no quita una línea: pone la política contraria (buscar la cuenta por su email) y el test del *takeover* falla en sus dos casos, con la cuenta activa y con el registro sin completar.
- **Las dos capas**. Quitando solo la comprobación del dominio, la *constraint* `(proveedor, sub)` sigue impidiendo vincular la identidad de otro; quitando solo PKCE, el `nonce` sigue parando la inyección del *code* de Google (y al revés). Comprobado una a una: con cualquiera de las dos, `test_un_code_de_otra_sesion_no_sirve[google]` sigue pasando; sin las dos, falla. Quitadas una a una fallan **otros** tests (las líneas «PKCE si el proveedor lo anuncia» e «ID token: nonce» de la salida): el de la URL de la ida y, con el `nonce`, el caso `[apple]` de la inyección, donde el `nonce` es la única capa.
- **Lo que no está en la lista** porque no se puede quitar desde Gastos: la firma del ID token (la comprueba `jwt.decode` de joserfc; lo que decide Gastos es **con qué** algoritmos y claves, y eso sí está) y que `CodeIDToken` exija `exp` (lo hace siempre: una opción `"exp": {"essential": True}` en Gastos no añadiría nada, y por eso no está).

## 17. De punta a punta, con un proveedor OIDC falso (Playwright)

Para los E2E (y para probar en local sin cuentas) hace falta un proveedor de verdad, con su pantalla de *login*, su *discovery*, su JWKS y sus redirecciones. `ghcr.io/navikt/mock-oauth2-server` es un servidor OAuth 2.0 / OIDC de pruebas (de la administración noruega, NAV): cada ruta es un emisor (`/google`, `/apple`…), admite PKCE (lo comprueba en el canje), `nonce` y `response_mode=form_post`, y con `interactiveLogin` enseña un formulario donde se escribe el usuario (el `sub`) y los *claims*.

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -238,4 +238,9 @@ jobs:
         image: redis:7-alpine
         ports: ["6379:6379"]
+      oidc:                                    # módulo 91: el proveedor OIDC falso (Google y Apple en los E2E)
+        image: ghcr.io/navikt/mock-oauth2-server:6.1.2
+        env:
+          JSON_CONFIG: '{"interactiveLogin": true}'
+        ports: ["8089:8080"]
 
     env:
diff --git a/compose.yaml b/compose.yaml
--- a/compose.yaml
+++ b/compose.yaml
@@ -36,4 +36,13 @@ services:
     ports: ["1025:1025", "8025:8025"] # 8025: bandeja web
 
+  # Módulo 91: un proveedor OpenID Connect falso para el social login en local y en los E2E. Cada ruta es un emisor:
+  # http://localhost:8089/google, http://localhost:8089/apple… Su pantalla de login acepta cualquier usuario (el
+  # `sub`) y los claims que escribas (email, email_verified…)
+  oidc:
+    image: ghcr.io/navikt/mock-oauth2-server:6.1.2
+    environment:
+      JSON_CONFIG: '{"interactiveLogin": true}'
+    ports: ["8089:8080"]
+
 volumes:
   pgdata:
diff --git a/frontend/playwright.config.ts b/frontend/playwright.config.ts
--- a/frontend/playwright.config.ts
+++ b/frontend/playwright.config.ts
@@ -52,4 +52,12 @@ export default defineConfig({
       timeout: 120_000,
     },
+    {
+      // Módulo 91: el proveedor OIDC falso (hace de Google y de Apple). En el CI es un service del job
+      command: 'docker compose -f ../compose.yaml up oidc',
+      url: 'http://localhost:8089/google/.well-known/openid-configuration',
+      reuseExistingServer: true,
+      stdout: 'ignore',
+      timeout: 120_000,
+    },
     {
       command: 'npx ng serve --port 4200',
```

En el CI es un *service* del *job* `e2e`. En local, Playwright lo reutiliza si ya está en marcha (`reuseExistingServer`) y, si no, lo arranca con `docker compose up oidc`; dentro de `dev` no hay Docker, así que lo arranca el contenedor de desarrollo.

Django corre en `dev` y valida el emisor `http://localhost:8089/google`, el mismo que ve el navegador: dentro de `dev`, `localhost:8089` tiene que llegar a `oidc` (es el caso de la tabla de `socat` del módulo 64). El contenedor de desarrollo lo reenvía y lo arranca con los demás servicios:

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -16,7 +16,7 @@ services:
       # compose.eventos.yaml (kafka, módulo 85) responden cuando los arrancas; mientras, la conexión se corta
       REENVIOS: >-
         5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
-        1025:mailpit:1025 8025:mailpit:8025 4317:collector:4317 4318:collector:4318 9092:kafka:9092
+        1025:mailpit:1025 8025:mailpit:8025 8089:oidc:8080 4317:collector:4317 4318:collector:4318 9092:kafka:9092
     command: ["reenviar-puertos"] # los reenvíos y a esperar: runserver, ng serve… los lanzas tú en la terminal
     init: true
     volumes:
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -3,7 +3,7 @@
   "name": "Gastos",
   "dockerComposeFile": ["../compose.yaml", "compose.yaml"],
   "service": "dev",
-  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "dev"],
+  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "oidc", "dev"],
   "workspaceFolder": "/workspace",
   "shutdownAction": "stopCompose",
   "remoteUser": "dev",
```

Tras cambiar `.devcontainer/`, en VS Code: **Dev Containers: Rebuild Container**.

> 🔎 **Comprobado** con mock-oauth2-server 6.1.2: rechaza una petición sin `openid` en el `scope` (`invalid_request: The scope must include an openid value`), devuelve `invalid_grant` al reutilizar un *code* y, con un `code_verifier` de menos de 43 caracteres, `invalid_request`. Con `form_post`, responde con una página que envía el formulario sola (`<body onload="document.callback.submit()">`), como Apple.

```typescript
// frontend/e2e/social.spec.ts
import { expect, Page, test } from '@playwright/test';

import { DEMO, entrar, simularEstadisticas } from './ayuda';

/**
 * Módulo 91: entrar con Google y con Apple. Los dos son el proveedor OIDC falso (mock-oauth2-server, compose.yaml:
 * oidc): su pantalla de login acepta cualquier usuario (el `sub`) y los claims que se le escriban. Todo lo demás es de
 * verdad: la ida y la vuelta por Django (a través del proxy de ng serve, como en producción a través de Vercel), el
 * canje del code, la validación del ID token, la cookie del refresh y la SPA recuperando la sesión con ella.
 */
async function enElProveedor(page: Page, sub: string, claims: Record<string, unknown>) {
  await expect(page.getByText('Mock OAuth2 Server Sign-in')).toBeVisible();
  await page.locator('input[name=username]').fill(sub);
  await page.locator('textarea[name=claims]').fill(JSON.stringify(claims));
  await page.getByRole('button', { name: 'Sign-in' }).click();
}

async function conProveedor(
  page: Page,
  proveedor: 'Google' | 'Apple',
  sub: string,
  claims: object,
) {
  await simularEstadisticas(page);
  await page.goto('/login');
  await page.getByRole('link', { name: `Continuar con ${proveedor}` }).click();
  await enElProveedor(page, sub, claims);
}

test('una persona nueva entra con Google, se pone contraseña y quita Google', async ({ page }) => {
  await conProveedor(page, 'Google', 'google-nueva', {
    email: 'nueva@gmail.example',
    email_verified: true,
    given_name: 'Nueva',
  });
  await expect(page).toHaveURL(/\/hogares/); // dentro, sin contraseña: la cookie de refresh la ha puesto Django

  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await expect(page.getByText('nueva@gmail.example')).toBeVisible();
  await page.getByRole('menuitem', { name: 'Métodos de acceso' }).click();
  await expect(page.getByText('Tu cuenta no tiene contraseña: entras con Google.')).toBeVisible();
  const google = page.getByRole('listitem').filter({ hasText: 'nueva@gmail.example' });
  await expect(google.getByRole('button', { name: 'Desvincular' })).toBeDisabled(); // la única forma de entrar

  await page.getByLabel('Contraseña nueva').fill('una-clave-muy-larga-77');
  await page.getByRole('button', { name: 'Establecer contraseña' }).click();
  await expect(page.getByText('Tienes contraseña.')).toBeVisible();
  await google.getByRole('button', { name: 'Desvincular' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Desvincular' }).click();
  await expect(page.getByText('nueva@gmail.example')).toHaveCount(0);
});

test('el email de una cuenta que ya existe no da acceso a ella; su dueño vincula Google desde dentro', async ({
  page,
}) => {
  // Alguien entra en "Google" con el email de demo: no entra en la cuenta de demo
  await conProveedor(page, 'Google', 'google-de-otro', { email: DEMO.email, email_verified: true });
  await expect(page).toHaveURL(/\/login\?error_social=cuenta_existente/);
  await expect(page.getByRole('alert')).toContainText(
    'Ya tienes una cuenta en Gastos con ese email',
  );

  // Demo entra con su contraseña y vincula SU Google (con otro email)
  await entrar(page);
  await page.goto('/acceso');
  await page
    .getByRole('listitem')
    .filter({ hasText: 'Google' })
    .getByRole('button', { name: 'Vincular' })
    .click();
  await enElProveedor(page, 'google-de-demo', {
    email: 'demo.personal@gmail.example',
    email_verified: true,
  });
  await expect(page).toHaveURL(/\/acceso$/);
  await expect(page.getByText('Cuenta de Google vinculada')).toBeVisible();
  await expect(page.getByText('demo.personal@gmail.example')).toBeVisible();

  // Desde ahora, "Continuar con Google" lleva a la cuenta de demo
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await page.getByRole('menuitem', { name: 'Cerrar sesión' }).click();
  await conProveedor(page, 'Google', 'google-de-demo', { email: 'demo.personal@gmail.example' });
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await expect(page.getByText(DEMO.email)).toBeVisible();
});

test('Apple vuelve con un POST (form_post) y la sesión se abre igual', async ({ page }) => {
  await conProveedor(page, 'Apple', 'apple-001234.abcd', {
    email: 'x7k2@privaterelay.appleid.com',
    email_verified: 'true', // Apple puede mandarlo como texto
  });
  await expect(page).toHaveURL(/\/hogares/);
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await expect(page.getByText('x7k2@privaterelay.appleid.com')).toBeVisible();
});
```

```text
  ✓   9 [chromium] › e2e/social.spec.ts:30:5 › una persona nueva entra con Google, se pone contraseña y quita Google (4.0s)
  ✓  10 [chromium] › e2e/social.spec.ts:53:5 › el email de una cuenta que ya existe no da acceso a ella; su dueño vincula Google desde dentro (8.5s)
  ✓  11 [chromium] › e2e/social.spec.ts:87:5 › Apple vuelve con un POST (form_post) y la sesión se abre igual (2.1s)
```

Y en Vitest, el *login* y «Métodos de acceso» por separado:

```typescript
// frontend/src/app/features/auth/pages/login/login.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { ProveedoresSociales } from '../../../../core/api/tipos';
import { Navegador } from '../../../../core/auth/social';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import Login from './login';

/** Los enlaces a los proveedores (el login tiene otros: «Crear cuenta», «¿Has olvidado tu contraseña?»). */
const IDAS = 'a[href^="/api/v1/auth/social/"]';

const PROVEEDORES: ProveedoresSociales = {
  origen: 'https://gastos.example',
  proveedores: [
    { id: 'google', nombre: 'Google' },
    { id: 'apple', nombre: 'Apple' },
  ],
};

/** Módulo 91: los botones de Google, GitHub y Apple en el login, y lo que dice si la vuelta trae un error. */
describe('Login con proveedores', () => {
  let ctrl: HttpTestingController;

  function pintar(origen: string, entradas: Record<string, string> = {}) {
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: Navegador, useValue: { origen: () => origen, ir: vi.fn() } },
      ],
    });
    ctrl = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(Login);
    for (const [nombre, valor] of Object.entries(entradas))
      fixture.componentRef.setInput(nombre, valor);
    ctrl.expectOne('/api/v1/auth/social/').flush(PROVEEDORES);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  afterEach(() => ctrl.verify());

  it('enlaza con la ida de cada proveedor, llevando adónde volver', () => {
    const enlaces = [
      ...pintar('https://gastos.example', { volver: '/hogares/3' }).querySelectorAll(IDAS),
    ];
    expect(enlaces.map((a) => a.textContent?.trim())).toEqual([
      'Continuar con Google',
      'Continuar con Apple',
    ]);
    expect(enlaces[0].getAttribute('href')).toBe(
      '/api/v1/auth/social/google/entrar/?volver=%2Fhogares%2F3',
    );
  });

  it('en una preview de Vercel no los ofrece: su vuelta no está registrada', () => {
    const pagina = pintar('https://gastos-git-rama-equipo.vercel.app');
    expect(pagina.querySelectorAll(IDAS)).toHaveLength(0);
    expect(pagina.textContent).toContain(
      'El acceso con Google, Apple solo está disponible en https://gastos.example',
    );
  });

  it('explica por qué no ha entrado cuando vuelve con error_social', () => {
    const pagina = pintar('https://gastos.example', {
      error_social: 'cuenta_existente',
      proveedor: 'google',
    });
    expect(pagina.querySelector('[role=alert]')?.textContent).toContain(
      'Entra con tu contraseña y vincula Google desde «Métodos de acceso»',
    );
    // Y el camino de quien se registró y no lo terminó (esa cuenta no tiene contraseña), sin decir cuál es el caso
    expect(pagina.querySelector('[role=alert]')?.textContent).toContain(
      'ábrelo desde el correo que te enviamos',
    );
  });
});
```

```typescript
// frontend/src/app/features/cuenta/pages/acceso/acceso.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { Acceso as DatosAcceso } from '../../../../core/api/tipos';
import { Navegador } from '../../../../core/auth/social';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import Acceso from './acceso';

const SOLO_GOOGLE: DatosAcceso = {
  contrasena: false,
  identidades: [
    {
      proveedor: 'google',
      nombre: 'Google',
      email: 'ana@gmail.com',
      desde: '2026-10-20T10:00:00Z',
      ultimo_uso: '2026-10-22T18:30:00Z',
    },
  ],
};

/** Módulo 91: «Métodos de acceso». */
describe('Métodos de acceso', () => {
  let ctrl: HttpTestingController;
  let ir: ReturnType<typeof vi.fn>;
  let confirmar: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    ir = vi.fn();
    confirmar = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: Navegador, useValue: { origen: () => 'https://gastos.example', ir } },
        { provide: Confirmaciones, useValue: { preguntar: confirmar } },
      ],
    });
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  const vuelta = () => new Promise((r) => setTimeout(r));

  async function peticion(url: string, metodo = 'GET') {
    for (let i = 0; i < 50; i++) {
      const [r] = ctrl.match((p) => p.url === url && p.method === metodo);
      if (r) return r;
      await vuelta();
    }
    throw new Error(`El componente no ha pedido ${metodo} ${url}`);
  }

  async function hasta(fixture: ComponentFixture<Acceso>, texto: string) {
    await vi.waitFor(async () => {
      await fixture.whenStable();
      expect(fixture.nativeElement.textContent).toContain(texto);
    });
  }

  async function pintar(datos: DatosAcceso) {
    const fixture = TestBed.createComponent(Acceso);
    (await peticion('/api/v1/auth/social/')).flush({
      origen: 'https://gastos.example',
      proveedores: [
        { id: 'google', nombre: 'Google' },
        { id: 'github', nombre: 'GitHub' },
      ],
    });
    (await peticion('/api/v1/auth/acceso/')).flush(datos);
    await hasta(fixture, 'Cuentas vinculadas');
    return fixture;
  }

  const boton = (f: ComponentFixture<Acceso>, texto: string) =>
    [...(f.nativeElement as HTMLElement).querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === texto,
    )!;

  it('no deja quitar la única forma de entrar, y dice por qué', async () => {
    const fixture = await pintar(SOLO_GOOGLE);
    expect(boton(fixture, 'Desvincular').disabled).toBe(true);
    expect(fixture.nativeElement.textContent).toContain('Es tu única forma de entrar');
    expect(fixture.nativeElement.textContent).toContain('entras con Google');
  });

  it('vincular pide la ida al backend (con la sesión) y navega al proveedor', async () => {
    const fixture = await pintar(SOLO_GOOGLE);
    boton(fixture, 'Vincular').click(); // GitHub, el que falta
    const r = await peticion('/api/v1/auth/social/github/vincular/', 'POST');
    r.flush({ url: 'https://github.com/login/oauth/authorize?client_id=x&state=y' });
    await vi.waitFor(() =>
      expect(ir).toHaveBeenCalledWith(
        'https://github.com/login/oauth/authorize?client_id=x&state=y',
      ),
    );
  });

  it('establecer una contraseña enseña los motivos del servidor en el campo', async () => {
    const fixture = await pintar(SOLO_GOOGLE);
    const campo = fixture.nativeElement.querySelector('input[type=password]') as HTMLInputElement;
    campo.value = 'corta';
    campo.dispatchEvent(new Event('input'));
    boton(fixture, 'Establecer contraseña').click();
    (await peticion('/api/v1/auth/establecer-password/', 'POST')).flush(
      {
        type: 'validacion',
        title: 'Los datos enviados no son válidos.',
        status: 400,
        errors: { nueva: ['La contraseña es demasiado corta.'] },
      },
      { status: 400, statusText: 'Bad Request' },
    );
    await hasta(fixture, 'La contraseña es demasiado corta.');
  });

  it('al volver de vincular, lo dice con el nombre que da el backend', async () => {
    const fixture = TestBed.createComponent(Acceso);
    fixture.componentRef.setInput('vinculada', 'github');
    (await peticion('/api/v1/auth/social/')).flush({
      origen: 'https://gastos.example',
      proveedores: [{ id: 'github', nombre: 'GitHub' }],
    });
    (await peticion('/api/v1/auth/acceso/')).flush(SOLO_GOOGLE);
    await hasta(fixture, 'Cuenta de GitHub vinculada.');
  });

  it('con contraseña, desvincular pide confirmación y vuelve a cargar', async () => {
    const fixture = await pintar({ ...SOLO_GOOGLE, contrasena: true });
    confirmar.mockResolvedValue(true);
    boton(fixture, 'Desvincular').click();
    const r = await peticion('/api/v1/auth/acceso/google/', 'DELETE');
    r.flush(null, { status: 204, statusText: 'No Content' });
    (await peticion('/api/v1/auth/acceso/')).flush({ contrasena: true, identidades: [] });
    await vi.waitFor(async () => {
      await fixture.whenStable();
      expect(fixture.nativeElement.textContent).not.toContain('ana@gmail.com');
    });
  });
});
```

## 18. Despliegue y verificación

### 18.1 Lo que cambia en los entornos

```diff
diff --git a/backend/.env.example b/backend/.env.example
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -7,2 +7,6 @@ IA_API_KEY=
 # IA_BASE_URL=http://localhost:11434/v1/   IA_MODELO=<modelo multimodal>   IA_API_KEY=ollama   (alternativa local)
 # Módulo 90 (authorization server): la clave que firma los ID tokens. uv run python manage.py generar_clave_oidc >> .env
+# Módulo 91 (social login): con el proveedor falso de compose.yaml (docker compose up -d oidc), "Google" en local:
+# GOOGLE_CLIENT_ID=gastos-local
+# GOOGLE_CLIENT_SECRET=gastos-local
+# GOOGLE_EMISOR=http://localhost:8089/google
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -20,4 +20,13 @@ OAUTH_ISSUER=https://gastos.tudominio.com/api/oauth
 WS_ORIGENES=https://gastos.tudominio.com
 
+# Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
+#   https://gastos.tudominio.com/api/v1/auth/social/<google|github|apple>/vuelta/
+# Sin client_id, ese proveedor no aparece. Los secretos (y la clave .p8 de Apple), en infra/secretos/
+GOOGLE_CLIENT_ID=
+GITHUB_CLIENT_ID=
+APPLE_SERVICES_ID=
+APPLE_TEAM_ID=
+APPLE_KEY_ID=
+
 # ── Django ──
 DJANGO_SETTINGS_MODULE=config.settings.prod
diff --git a/infra/entornos/staging.env b/infra/entornos/staging.env
--- a/infra/entornos/staging.env
+++ b/infra/entornos/staging.env
@@ -20,4 +20,13 @@ OAUTH_ISSUER=https://staging.gastos.tudominio.com/api/oauth
 WS_ORIGENES=https://staging.gastos.tudominio.com
 
+# Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
+#   https://staging.gastos.tudominio.com/api/v1/auth/social/<google|github|apple>/vuelta/
+# Sin client_id, ese proveedor no aparece. Los secretos (y la clave .p8 de Apple), en infra/secretos/
+GOOGLE_CLIENT_ID=
+GITHUB_CLIENT_ID=
+APPLE_SERVICES_ID=
+APPLE_TEAM_ID=
+APPLE_KEY_ID=
+
 # ── Django ──
 DJANGO_SETTINGS_MODULE=config.settings.prod
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -18,4 +18,10 @@ OIDC_RSA_PRIVATE_KEY=
 OIDC_RSA_PRIVATE_KEYS_INACTIVE=
 
+# Módulo 91: social login (los client_id, en infra/entornos/). La clave .p8 de Apple, en una línea con \n:
+#   python3 -c "import sys; print(open(sys.argv[1]).read().strip().replace(chr(10), chr(92) + 'n'))" AuthKey_XXXX.p8
+GOOGLE_CLIENT_SECRET=
+GITHUB_CLIENT_SECRET=
+APPLE_PRIVATE_KEY=
+
 # ── PostgreSQL y RabbitMQ (la contraseña va dos veces: sola y dentro de la URL) ──
 POSTGRES_PASSWORD=
```

Los `client_id` son configuración en claro; los secretos (y la clave `.p8` de Apple), en SOPS. Y `anonimizar` (módulo 86, ejercicio 2) borra las identidades externas al copiar producción a staging: su email y su `sub` identifican a la persona y, con ellos, su Google entraría en staging.

```diff
diff --git a/backend/core/management/commands/anonimizar.py b/backend/core/management/commands/anonimizar.py
--- a/backend/core/management/commands/anonimizar.py
+++ b/backend/core/management/commands/anonimizar.py
@@ -5,5 +5,6 @@
 Lo usa infra/staging-desde-produccion.sh justo después de restaurar en staging la copia de producción.
 Quita lo que identifica a alguien (emails, nombres, IBAN, notas, texto de los tickets, notificaciones y
-auditoría) y lo que no debe viajar de un entorno a otro (sesiones, refresh tokens, el outbox de eventos).
+auditoría) y lo que no debe viajar de un entorno a otro (sesiones, refresh tokens, el outbox de eventos y, desde el
+módulo 91, las cuentas de Google, GitHub o Apple vinculadas).
 Los importes, fechas, categorías y conceptos se quedan: es lo que hace útil probar con datos de verdad.
 Todos los usuarios quedan con la misma contraseña (la que diga STAGING_PASSWORD) para poder entrar como ellos.
@@ -26,5 +27,5 @@ from hogares.models import Hogar, Invitacion
 from notificaciones.models import Notificacion
 from tickets.models import Ticket
-from usuarios.models import Usuario
+from usuarios.models import IdentidadExterna, Usuario
 
 
@@ -65,4 +66,6 @@ class Command(BaseCommand):
                 "refresh tokens": OutstandingToken.objects.all().delete()[0],  # y su lista negra (CASCADE)
                 "outbox": EventoPendiente.objects.all().delete()[0],  # los de producción, publicados o no
+                # Módulo 91: su email y su `sub` identifican a la persona; y con ellos, su Google entraría en staging
+                "identidades externas": IdentidadExterna.objects.all().delete()[0],
             }
         self.stdout.write(f"{usuarios} usuarios anonimizados; borrado: {borrados}")
```

### 18.2 Con tus cuentas (pasos guiados)

Lo que no se puede ejecutar aquí: necesita tus cuentas de Google, GitHub y Apple y los dominios del módulo 86. Para cada proveedor, **un cliente en staging y otro en producción**, cada uno con su vuelta: `https://staging.gastos.tudominio.com/api/v1/auth/social/<proveedor>/vuelta/` y `https://gastos.tudominio.com/api/v1/auth/social/<proveedor>/vuelta/`.

**Google** (gratis):

1. [console.cloud.google.com](https://console.cloud.google.com): crea un proyecto (`gastos-staging`).
2. *Google Auth Platform → Branding*: nombre "Gastos", email de soporte, dominio autorizado `tudominio.com`. *Audience*: *External*. *Data Access*: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`.
3. *Clients → Create client → Web application*: en *Authorized redirect URIs*, la vuelta de staging, **exacta**. Copia el *Client ID* y el *Client secret*.
4. Mientras pruebas, la app está en *Testing*; con solo `openid email profile` no hace falta apuntar tu cuenta en *Audience → Test users* (§3.1). Cuando funcione, *Publish app*.
5. `GOOGLE_CLIENT_ID` en `infra/entornos/staging.env`; `GOOGLE_CLIENT_SECRET` con `sops edit infra/secretos/staging.env`. Repite con otro proyecto (o cliente) para producción.

**GitHub** (gratis):

1. *Settings → Developer settings → OAuth Apps → New OAuth App* (o una GitHub App con el permiso de cuenta «Email addresses: read-only»).
2. *Homepage URL* `https://staging.gastos.tudominio.com`; *Authorization callback URL*: la vuelta de staging. Deja **desactivada** la *wildcard matching*.
3. *Generate a new client secret*. `GITHUB_CLIENT_ID` en el entorno, `GITHUB_CLIENT_SECRET` en SOPS.

**Apple** (Apple Developer Program, 99 USD al año):

1. *Certificates, Identifiers & Profiles → Identifiers*: un **App ID** (`com.tudominio.gastos`) con *Sign in with Apple* activado (como App ID primario).
2. Otro identificador de tipo **Services ID** (`com.tudominio.gastos.web`): es el `client_id`. *Configure*: el App ID primario, los dominios (`staging.gastos.tudominio.com`, `gastos.tudominio.com`) y las *Return URLs* (las dos vueltas de Apple).
3. *Keys → +*: una clave con *Sign in with Apple*, asociada al App ID. Descarga el `.p8` (**solo se puede una vez**) y anota su *Key ID*. Tu *Team ID* está en los datos de la cuenta (*Membership details*).
4. `APPLE_SERVICES_ID`, `APPLE_TEAM_ID` y `APPLE_KEY_ID` en el entorno; el `.p8` en una línea, en `APPLE_PRIVATE_KEY` (SOPS; el comando está en la plantilla).
5. Si vas a escribir a usuarios con email de relay: *Services → Sign in with Apple for Email Communication*, con el dominio de envío de Resend (módulo 86) y su SPF y DKIM.

Luego, como siempre: *pull request*, CI, despliegue a staging (`migrate` crea `usuarios_identidadexterna`), y prueba en `https://staging.gastos.tudominio.com/login`. En una *preview* verás el aviso de que no está disponible: es lo esperado (§6).

### 18.3 La verificación completa

```bash
cd backend
uv run ruff check . ../cli && uv run ruff format --check . ../cli
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
uv run lint-imports
uv run pytest -n 4
cd ../frontend && npx prettier --check . && npx ng test --watch=false && npx ng build && npx playwright test
```

```text
All checks passed!
1870 files already formatted
No changes detected
Contracts: 25 kept, 0 broken.
734 passed, 1 skipped, 6 warnings in 91.49s (0:01:31)
All matched files use Prettier code style!
      Tests  46 passed (46)
Application bundle generation complete.
  16 passed (1.1m)
```

De los 734 tests de *backend*, 102 son de este módulo (antes, 632); de Vitest, 8 (antes, 38); E2E, 3 (antes, 13). El que se salta es el de Kafka de siempre (módulo 85).

---

## ✅ Resultado del módulo

*Gastos* es **cliente** OpenID Connect de Google y Apple, y cliente OAuth 2.0 de GitHub, con Authlib y joserfc dentro de la arquitectura hexagonal: un *port* `IProveedorIdentidad` con un *adapter* por proveedor, las reglas en el dominio (`decidir_entrada`, `decidir_vinculo`, `MetodosDeAcceso`) y los *use cases* `EmpezarLoginSocialUseCase`, `CompletarLoginSocialUseCase`, `DesvincularUseCase`, `EstablecerContrasenaUseCase` e `IniciarSesionUseCase`. Con el patrón BFF, Django hace la ida y la vuelta (`state` en una transacción de un solo uso, `nonce`, PKCE donde el proveedor lo admite), canjea el *code* con su secreto (en Apple, un JWT ES256 de cinco minutos) y valida el ID token entero; los *tokens* del proveedor no salen del *adapter* (lo vigila un contrato de import-linter) y la SPA recibe la sesión de siempre, emitida en un único sitio. Las cuentas se identifican por (proveedor, `sub`), nunca se vinculan por email (se vinculan desde dentro), solo se crean con un email verificado y nunca se quedan sin forma de entrar. Las *previews* de Vercel no ofrecen el *social login*. Cada defensa tiene un test que falla si se quita, y el recorrido entero se prueba en un navegador contra un proveedor OIDC falso.

## ❌ Errores típicos

- **Buscar la cuenta por el email del proveedor** (o vincularla sola por él): *account takeover* en cuanto un proveedor no verifica bien. La clave es (proveedor, `sub`).
- **Usar el `login` de GitHub** (o cualquier nombre de usuario) como identidad: se cambia y se reasigna. El `id`.
- **Aceptar un email sin verificar** para crear una cuenta, o el primero de `/user/emails` sin mirar `verified`.
- **Validar el ID token a medias**: sin `aud` (vale el de otra aplicación), sin `nonce`, con los algoritmos que diga el *token* o el *discovery*. En Authlib, `CodeIDToken` sin `options` ni `params` no comprueba ni el `iss` ni el `aud`.
- **"Es un cliente confidencial, no necesito PKCE ni `nonce`"**: el secreto autentica a Gastos, pero no liga el *code* a la petición; sin ellos, un *code* inyectado se canjea igual.
- **Guardar `state` en una *cookie* sin más** (firmada pero reutilizable) o no consumirlo: la misma URL de vuelta, copiada de un *log*, vuelve a funcionar.
- **Mandar los *tokens* del proveedor a la SPA** (o guardarlos sin necesidad): más superficie para nada. Si no vas a llamar a su API después, descártalos.
- **Una *cookie* `Lax` para la transacción de Apple**: su vuelta es un POST de otro sitio y llega sin ella.
- **El nombre o el email de Apple sacados del campo `user`**: no va firmado, y solo llega la primera vez. El email, del ID token.
- **Comodines en las *redirect URIs*** para las *previews*, o la vuelta construida con el `Host` de la petición detrás de un *proxy*.
- **Dejar desvincular el último método** (o hacerlo sin bloquear la cuenta: dos peticiones a la vez).
- **Que el *social login* emita su propia sesión** con sus reglas: lo que se exija para entrar (cuenta activa, MFA en el 92) acaba cumpliéndose solo en una de las puertas.
- **Pensar que GitHub hace OIDC** porque su OIDC sale en las búsquedas: ese es el de GitHub Actions, para identificar *workflows*.

## 🏋️ Ejercicio

Tres ejercicios: un **cuarto proveedor** que obliga a pensar en el emisor y en el email, un **aviso de seguridad** al cambiar las formas de entrar, y cerrar el hueco entre los módulos 90 y 91: **una cuenta creada con Google no puede autorizar el CLI**, porque el *login* del *authorization server* pide contraseña.

1. **Microsoft Entra ID como cuarto proveedor, solo con un *adapter* y su configuración.** Cuentas personales y de empresa: el *endpoint* `https://login.microsoftonline.com/common/v2.0`. Lee su *discovery*: ¿qué `issuer` dice? ¿Qué `iss` traen los ID tokens de cada *tenant* y cómo lo validas sin aceptar el de cualquiera? Y busca "nOAuth": ¿puedes fiarte del *claim* `email` de Entra? ¿Qué *claim* opcional te ayuda, y qué haces con quien no lo tenga? Ni una línea en la SPA.
2. **Un aviso por email al vincular un proveedor.** Una forma nueva de entrar en la cuenta es un cambio de seguridad: avisa al usuario ("Has vinculado GitHub a tu cuenta de Gastos… si no has sido tú…"). ¿A qué email, al de Gastos o al del proveedor? ¿Al crear una cuenta con Google, también? ¿Dónde se decide, en la vista, en el *use case* o en el *adapter*? Con su test.
3. **«Continuar con Google» en el *login* del *authorization server*** (el del módulo 90, en `/api/oauth/login/`). Una cuenta sin contraseña tiene que poder dar acceso a `gastos-cli`. La vuelta, en este caso, no abre la sesión de la SPA sino la de Django (la de `/api/oauth/`), y vuelve a la petición de autorización, **y a ningún otro sitio**. Aprovecha para que las dos puertas del *authorization server* (contraseña y proveedor) pasen por `IniciarSesionUseCase`, como las de la SPA: el módulo 92 pondrá ahí el segundo factor. Con un E2E: una cuenta creada con Google autoriza el CLI.

<details>
<summary>Solución</summary>

### 1. Microsoft Entra ID

Con el *endpoint* `common`, el *discovery* no tiene un emisor fijo: dice `https://login.microsoftonline.com/{tenantid}/v2.0`, **con el texto `{tenantid}` literal**, y cada ID token trae el de su *tenant* (`…/9188040d-…/v2.0` para las cuentas personales) y el *claim* `tid`. Comparar con una lista no sirve: hay que comprobar que `iss` es **la plantilla con el `tid` del propio token** (ni otro emisor, ni un `tid` que no cuadra con el `iss`). Y el `iss` de la **vuelta** (RFC 9207), que se comprueba antes de canjear el *code* para no mandarlo al servidor equivocado (*mix-up*), llega cuando todavía no hay ID token ni `tid`: antes del canje, solo se puede exigir que sea de Microsoft con un *tenant* (un GUID); después, que sea **el mismo** `iss` que el del ID token. Son cuatro comprobaciones del emisor, en tres momentos distintos:

| Momento | Qué se sabe | Qué se comprueba | Método |
|---|---|---|---|
| Al leer el *discovery* | Solo la plantilla | `issuer` es la URL con `/{tenantid}/` | `issuer_del_discovery()` |
| En la vuelta, antes del canje | El `iss` de la respuesta, sin ID token | Es la plantilla con un GUID | `iss_de_respuesta_valido()` |
| Al validar el ID token | Su `iss` y su `tid`, firmados | `iss` es la plantilla con **su** `tid` | `iss_valido()` |
| Después del canje | Los dos `iss` | El de la vuelta es el del ID token | `mismo_emisor()` |

Para eso, `ProveedorOIDC` (`infrastructure/providers/proveedor_oidc.py`) gana cuatro métodos: los tres puntos de extensión que Microsoft redefine y `mismo_emisor()`, que redefine Google (lo explica el párrafo que sigue al *diff*):

```diff
diff --git a/backend/usuarios/infrastructure/providers/proveedor_oidc.py b/backend/usuarios/infrastructure/providers/proveedor_oidc.py
--- a/backend/usuarios/infrastructure/providers/proveedor_oidc.py
+++ b/backend/usuarios/infrastructure/providers/proveedor_oidc.py
@@ -37,4 +37,20 @@ class ProveedorOIDC(ClienteOAuth):
         return [self.emisor]
 
+    # Ejercicio 1: tres puntos de extensión para un emisor que no es una URL fija (Microsoft, multi-tenant)
+    def issuer_del_discovery(self) -> str:
+        return self.emisor
+
+    def iss_valido(self, iss: str, claims: dict) -> bool:
+        """El `iss` del ID token (con sus claims al lado)."""
+        return iss in self.emisores()
+
+    def mismo_emisor(self, de_la_vuelta: str, del_id_token: str) -> bool:
+        """¿El `iss` de la vuelta y el del ID token son el mismo emisor? Por defecto, iguales."""
+        return de_la_vuelta == del_id_token
+
+    def iss_de_respuesta_valido(self, iss: str) -> bool:
+        """El `iss` de la vuelta (RFC 9207), antes de canjear el code: todavía no hay ID token."""
+        return iss in self.emisores()
+
     # ── El discovery y el JWKS, una hora en la caché (como un navegador con Cache-Control) ──
 
@@ -43,5 +55,5 @@ class ProveedorOIDC(ClienteOAuth):
         if (metadatos := cache.get(clave)) is None:
             metadatos = self._json("GET", f"{self.emisor}/.well-known/openid-configuration")
-            if metadatos.get("issuer") != self.emisor:  # los endpoints de OTRO emisor: no se usa ninguno
+            if metadatos.get("issuer") != self.issuer_del_discovery():  # los endpoints de OTRO emisor: no se usa
                 logger.warning("%s: el discovery dice issuer=%r", self.proveedor, metadatos.get("issuer"))
                 raise LoginSocialNoValidoException()
@@ -69,12 +81,15 @@ class ProveedorOIDC(ClienteOAuth):
         # RFC 9207: si el proveedor dice quién responde, tiene que ser él (mix-up). Además, cada proveedor tiene su
         # propia redirect URI y la transacción recuerda a cuál se fue: la respuesta de uno no se canjea en otro
-        if "iss" not in parametros and self._metadatos().get("authorization_response_iss_parameter_supported"):
+        iss = parametros.get("iss")
+        if iss is None and self._metadatos().get("authorization_response_iss_parameter_supported"):
             # Si anuncia que lo manda y no viene, alguien lo ha quitado (RFC 9207 §2.4): no basta con mirar si llega
             raise LoginSocialNoValidoException()
-        if "iss" in parametros and parametros["iss"] not in self.emisores():
+        if iss is not None and not self.iss_de_respuesta_valido(iss):
             raise LoginSocialNoValidoException()
         verifier = transaccion.code_verifier if self._pkce(transaccion) else None
         tokens = self._canjear(self._metadatos()["token_endpoint"], parametros.get("code"), verifier)
         claims = self.validar_id_token(tokens.get("id_token"), transaccion.nonce, tokens["access_token"])
+        if iss is not None and not self.mismo_emisor(iss, claims["iss"]):  # el que firma es el que ha respondido
+            raise LoginSocialNoValidoException()
         return self._perfil(claims, parametros)
 
@@ -88,7 +103,7 @@ class ProveedorOIDC(ClienteOAuth):
                 token.header,
                 # CodeIDToken exige que estén iss, sub, aud, exp e iat, y comprueba exp e iat; los VALORES de iss y aud
-                # solo si se le dan: se le dan los dos
+                # solo si se le dan: se le dan los dos (iss, con una función: ejercicio 1)
                 options={
-                    "iss": {"essential": True, "values": self.emisores()},
+                    "iss": {"essential": True, "validate": lambda claims, iss: self.iss_valido(iss, claims)},
                     "aud": {"essential": True, "value": self.client_id},
                 },
```

La última comprobación ("el que firma el ID token es el que ha respondido") compara a través del *adapter*, `mismo_emisor()`, y no con `==`: Google documenta dos formas de su emisor (`https://accounts.google.com` y `accounts.google.com`), y una en la vuelta y otra en el ID token no son dos emisores. `ProveedorOIDC` las compara iguales; Google normaliza el esquema:

```python
# google.py
    def mismo_emisor(self, de_la_vuelta, del_id_token):
        # Con o sin esquema es el mismo: una forma en la vuelta y otra en el ID token no es otro emisor
        return de_la_vuelta.removeprefix("https://") == del_id_token.removeprefix("https://")
```

El test cruza las dos formas en los dos sentidos:

```python
# backend/usuarios/tests/infrastructure/providers/test_proveedores.py (extracto, tras test_google_acepta_su_iss_sin_esquema)
@pytest.mark.parametrize("en_la_vuelta, en_el_id_token", [("con", "sin"), ("sin", "con")])
def test_google_el_iss_de_la_vuelta_y_el_del_id_token_en_formas_distintas(proveedores, en_la_vuelta, en_el_id_token):
    # Ejercicio 1: "el de la vuelta es el que firma", sin rechazar a Google por escribirse con o sin https://
    formas = {"con": "https://accounts.google.example", "sin": "accounts.google.example"}
    proveedores.google.trampas = {"iss": formas[en_el_id_token]}
    adapter = ProveedoresConfigurados().de(Proveedor.GOOGLE)
    vuelta = proveedores.google.autorizar(adapter.url_de_autorizacion(transaccion()))
    assert adapter.completar(transaccion(), vuelta | {"iss": formas[en_la_vuelta]}).sub == "1081"
```

`iss_valido` se le pasa a `CodeIDToken` como `validate` (una función que recibe los *claims*): Authlib la ejecuta después de sus comprobaciones. Y el *adapter*:

```python
# usuarios/infrastructure/providers/microsoft.py — Microsoft Entra ID como cuarto proveedor (módulo 91, ejercicio 1)
#
# OpenID Connect, como Google, con dos diferencias que obligan a pensar:
# - Con el endpoint `common` (cuentas personales y de cualquier empresa) el emisor no es fijo: el discovery dice
#   "https://login.microsoftonline.com/{tenantid}/v2.0" y cada ID token trae el suyo, con el `tid` de su tenant. Se
#   comprueba que `iss` es la plantilla con SU `tid`: ni otro emisor, ni un `tid` que no cuadra con el `iss`.
# - El claim `email` no está verificado: en un tenant, su administrador puede poner el email que quiera a un usuario
#   (el ataque "nOAuth"). Solo cuenta como verificado con el claim opcional `xms_edov` (email domain owner verified:
#   el tenant es dueño del dominio del email), que hay que pedir en el registro de la aplicación. Sin él, con
#   Microsoft no se crea ninguna cuenta: se vincula desde dentro (decidir_vinculo no mira el email).
import re
from dataclasses import replace

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.infrastructure.providers.proveedor_oidc import ProveedorOIDC, es_cierto

GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")  # el formato de un tenant id


class Microsoft(ProveedorOIDC):
    proveedor = Proveedor.MICROSOFT
    scope = "openid email profile"
    parametros_extra = {"prompt": "select_account"}

    def issuer_del_discovery(self) -> str:
        return self.emisor.replace("/common/", "/{tenantid}/")  # …/common/v2.0 → …/{tenantid}/v2.0

    def iss_valido(self, iss: str, claims: dict) -> bool:
        tid = claims.get("tid")
        return isinstance(tid, str) and bool(tid) and iss == self.issuer_del_discovery().replace("{tenantid}", tid)

    def iss_de_respuesta_valido(self, iss: str) -> bool:
        """La vuelta trae el `iss` de SU tenant, que aún no se conoce (va en el ID token): aquí, que sea la plantilla
        con un tenant cualquiera; tras el canje, completar() exige que sea el mismo `iss` que el del ID token."""
        prefijo, _, sufijo = self.issuer_del_discovery().partition("{tenantid}")
        tid = iss.removeprefix(prefijo).removesuffix(sufijo) if iss.startswith(prefijo) and iss.endswith(sufijo) else ""
        return GUID.fullmatch(tid) is not None

    def _perfil(self, claims: dict, parametros: dict[str, str]) -> PerfilExterno:
        perfil = super()._perfil(claims, parametros)
        return replace(perfil, email_verificado=es_cierto(claims.get("xms_edov")))
```

**nOAuth** (2023): en Entra, el email de un usuario lo pone el administrador de su *tenant*, sin verificarlo. Una aplicación multi-*tenant* que busque la cuenta por email deja que el administrador de cualquier *tenant* entre en las cuentas de quien quiera. Gastos ya no busca por email (§4), pero **crear** una cuenta con un email sin verificar también estaría mal: el email solo cuenta como verificado con el *claim* opcional `xms_edov` (*email domain owner verified*: el *tenant* es dueño del dominio del email), que se pide en el registro de la aplicación (*Token configuration → Add optional claim*). Sin él, con Microsoft no se crea ninguna cuenta: se vincula desde dentro, donde el email da igual. Lo demás es configuración:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -339,4 +339,9 @@ SOCIAL_LOGIN = {
         "emisor": env("APPLE_EMISOR", default="https://appleid.apple.com"),
     },
+    "microsoft": {  # ejercicio 1: Microsoft Entra ID, cuentas personales y de empresa (el endpoint `common`)
+        "client_id": env("MICROSOFT_CLIENT_ID", default=""),
+        "client_secret": env("MICROSOFT_CLIENT_SECRET", default=""),
+        "emisor": env("MICROSOFT_EMISOR", default="https://login.microsoftonline.com/common/v2.0"),
+    },
 }
 SOCIAL_LOGIN_SEGUNDOS = 600  # lo que puede tardar la persona en el proveedor (la transacción y su cookie)
diff --git a/backend/usuarios/domain/enums/proveedor.py b/backend/usuarios/domain/enums/proveedor.py
--- a/backend/usuarios/domain/enums/proveedor.py
+++ b/backend/usuarios/domain/enums/proveedor.py
@@ -15,4 +15,5 @@ class Proveedor(StrEnum):
     GITHUB = "github"
     APPLE = "apple"
+    MICROSOFT = "microsoft"  # ejercicio 1
 
     @classmethod
@@ -26,3 +27,3 @@ class Proveedor(StrEnum):
     @property
     def nombre(self) -> str:
-        return {"google": "Google", "github": "GitHub", "apple": "Apple"}[self.value]
+        return {"google": "Google", "github": "GitHub", "apple": "Apple", "microsoft": "Microsoft"}[self.value]
diff --git a/backend/usuarios/infrastructure/providers/proveedores_configurados.py b/backend/usuarios/infrastructure/providers/proveedores_configurados.py
--- a/backend/usuarios/infrastructure/providers/proveedores_configurados.py
+++ b/backend/usuarios/infrastructure/providers/proveedores_configurados.py
@@ -12,4 +12,5 @@ from usuarios.infrastructure.providers.apple import Apple
 from usuarios.infrastructure.providers.github import GitHub
 from usuarios.infrastructure.providers.google import Google
+from usuarios.infrastructure.providers.microsoft import Microsoft
 
-CLASES = {Proveedor.GOOGLE: Google, Proveedor.GITHUB: GitHub, Proveedor.APPLE: Apple}
+CLASES = {Proveedor.GOOGLE: Google, Proveedor.GITHUB: GitHub, Proveedor.APPLE: Apple, Proveedor.MICROSOFT: Microsoft}
```

La SPA no cambia: los nombres los da el *backend*. Los tests, con el mismo `OIDCFalso` y el *discovery* de Microsoft:

```python
# backend/usuarios/tests/infrastructure/providers/test_microsoft.py
"""Ejercicio 1 del módulo 91: Microsoft Entra ID como cuarto proveedor (solo un adapter y su configuración)."""

import pytest
from django.test import Client

from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
from usuarios.domain.vo.transaccion_social import TransaccionSocial
from usuarios.infrastructure.providers.proveedores_configurados import ProveedoresConfigurados
from usuarios.models import Usuario
from usuarios.tests.infrastructure.api.v1.test_social_api import S, con_sesion, destino, entrar, error, vuelta
from usuarios.tests.infrastructure.proveedor_falso import OIDCFalso

pytestmark = pytest.mark.django_db
MS = "https://login.microsoftonline.example/common/v2.0"
TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"


@pytest.fixture
def microsoft(proveedores, settings):
    settings.SOCIAL_LOGIN = settings.SOCIAL_LOGIN | {
        "microsoft": {"client_id": "gastos-entra", "client_secret": "secreto-entra", "emisor": MS}
    }
    falso = OIDCFalso(proveedores.http, MS, "gastos-entra")
    falso.metadatos["issuer"] = "https://login.microsoftonline.example/{tenantid}/v2.0"  # como el de verdad
    falso.trampas = {"iss": f"https://login.microsoftonline.example/{TENANT}/v2.0"}
    falso.claims = falso.claims | {"tid": TENANT, "email_verified": None}  # Entra no manda email_verified
    return falso


def completar(falso, **claims):
    adapter = ProveedoresConfigurados().de(Proveedor.MICROSOFT)
    t = TransaccionSocial(Proveedor.MICROSOFT, "s", "n", "v" * 64, Proposito.ENTRAR)
    return adapter.completar(t, falso.autorizar(adapter.url_de_autorizacion(t), **claims))


def test_el_iss_es_el_de_su_tenant(microsoft):
    assert completar(microsoft).sub == "1081"
    for iss, tid in [
        (f"https://login.microsoftonline.example/{TENANT}/v2.0", "otro-tenant"),  # el iss no es el de su tid
        ("https://login.microsoftonline.example/{tenantid}/v2.0", TENANT),  # la plantilla, literal
        (MS, TENANT),
        (f"https://login.microsoftonline.example/{TENANT}/v2.0", None),  # sin tid
    ]:
        microsoft.trampas = {"iss": iss}
        with pytest.raises(LoginSocialNoValidoException):
            completar(microsoft, tid=tid)


def test_el_iss_de_la_vuelta_es_el_de_su_tenant(microsoft):
    """RFC 9207: el `iss` de la vuelta lleva el tenant, que solo dice el ID token. Antes del canje, que sea de
    Microsoft con un tenant; después, el mismo que el del ID token."""

    def con_iss(iss):
        adapter = ProveedoresConfigurados().de(Proveedor.MICROSOFT)
        t = TransaccionSocial(Proveedor.MICROSOFT, "s", "n", "v" * 64, Proposito.ENTRAR)
        return adapter.completar(t, microsoft.autorizar(adapter.url_de_autorizacion(t)) | {"iss": iss})

    assert con_iss(f"https://login.microsoftonline.example/{TENANT}/v2.0").sub == "1081"
    canjes = len(microsoft.canjes)
    for iss in ("https://login.microsoftonline.example/{tenantid}/v2.0", MS, f"https://otro.example/{TENANT}/v2.0"):
        with pytest.raises(LoginSocialNoValidoException):
            con_iss(iss)
    assert len(microsoft.canjes) == canjes  # ni se ha canjeado el code: el mix-up se para antes
    with pytest.raises(LoginSocialNoValidoException):  # de Microsoft, pero de otro tenant que el del ID token
        con_iss("https://login.microsoftonline.example/72f988bf-86f1-41af-91ab-2d7cd011db47/v2.0")


def test_el_email_solo_cuenta_como_verificado_con_xms_edov(microsoft):
    assert completar(microsoft).email_verificado is False  # nOAuth: lo pone el administrador del tenant
    assert completar(microsoft, email_verified=True).email_verificado is False  # ni aunque lo diga
    assert completar(microsoft, xms_edov=True).email_verificado is True


def test_sin_email_verificado_se_vincula_desde_dentro(microsoft):
    navegador = Client()
    datos = microsoft.autorizar(entrar(navegador, "microsoft"))
    assert error(vuelta(navegador, "microsoft", datos)) == "email_no_verificado"
    ana = con_sesion(Usuario.objects.create_user("ana@empresa.example", "una-clave-muy-larga"))
    r = ana.post(S + "microsoft/vincular/")
    navegador = Client()
    navegador.cookies["social_microsoft"] = r.cookies["social_microsoft"].value
    assert destino(vuelta(navegador, "microsoft", microsoft.autorizar(r.json()["url"])))[1] == {
        "vinculada": "microsoft"
    }
    navegador = Client()  # y desde ahora entra con Microsoft
    assert destino(vuelta(navegador, "microsoft", microsoft.autorizar(entrar(navegador, "microsoft"))))[0].endswith("/")
    assert {"id": "microsoft", "nombre": "Microsoft"} in Client().get(S).json()["proveedores"]
```

> La identidad sigue siendo (proveedor, `sub`). En Entra, `sub` es **por aplicación** (*pairwise*): estable para Gastos, distinto para otra app. Microsoft recomienda `oid` + `tid` cuando varias aplicaciones tienen que reconocer al mismo usuario; para iniciar sesión en una sola, `sub` es lo correcto.

### 2. El aviso al vincular

Al email **de Gastos**: es el que seguro es del dueño de la cuenta. Si quien vincula es un atacante (un *access token* robado, un ordenador prestado), el aviso al email del proveedor le llegaría a él. **Solo al vincular**: al crear una cuenta con Google no había cuenta que proteger, y entrar no cambia nada. Lo decide el *use case* (es una regla de negocio: "una forma nueva de entrar es un evento") y lo publica como un **evento de dominio**; el publicador lo traduce a una tarea de django.tasks en el `on_commit` (módulo 88), y la tarea manda el email en el idioma del usuario.

El *diff* del *use case* lleva ya dos cambios del ejercicio 3, que tocan las mismas líneas: `transaccion.proposito` en las respuestas (para que vuelva `AUTORIZAR`) y `volver` en el contexto de los errores. El test que lo nota está en el ejercicio 3.

```python
# usuarios/domain/events/proveedor_vinculado_event.py (módulo 91, ejercicio 2)
from dataclasses import dataclass


@dataclass(frozen=True)
class ProveedorVinculadoEvent:
    """Ejercicio 2 del módulo 91: se ha añadido una forma de entrar a la cuenta → aviso a su email de Gastos."""

    usuario_id: int
    proveedor: str  # "Google"
    cuenta: str  # el email de la cuenta del proveedor (para que la persona la reconozca)
```

```diff
diff --git a/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py b/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
--- a/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
+++ b/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
@@ -2,4 +2,5 @@
 import hmac
 
+from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from core.domain.exceptions.dominio_exception import DominioException
@@ -16,4 +17,5 @@ from usuarios.application.ports.i_proveedores import IProveedores
 from usuarios.application.ports.i_transacciones import ITransacciones
 from usuarios.domain.enums.proposito import Proposito
+from usuarios.domain.events.proveedor_vinculado_event import ProveedorVinculadoEvent
 from usuarios.domain.exceptions.acceso_cancelado_exception import AccesoCanceladoException
 from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
@@ -37,8 +39,9 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
         identidades: IIdentidadCommandRepository,
         cuentas: ICuentaCommandRepository,
+        eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
     ):
         self.proveedores, self.transacciones, self.identidades = proveedores, transacciones, identidades
-        self.cuentas, self.uow = cuentas, uow
+        self.cuentas, self.eventos, self.uow = cuentas, eventos, uow
 
     def ejecutar(self, entrada: CompletarLoginSocialInputDTO) -> LoginSocialCompletadoOutputDTO:
@@ -53,5 +56,6 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
                 return self._entrar(transaccion, perfil)
         except DominioException as error:
-            error.contexto["proposito"] = transaccion.proposito  # el adapter de entrada decide adónde volver
+            # el adapter de entrada decide adónde volver (ejercicio 3: al login del authorization server, con su `next`)
+            error.contexto |= {"proposito": transaccion.proposito, "volver": transaccion.volver}
             raise
 
@@ -74,5 +78,7 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
             case Entrar(usuario_id):
                 self.identidades.anotar_uso(perfil.proveedor, perfil.sub)
-                return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.ENTRAR, transaccion.volver)
+                return LoginSocialCompletadoOutputDTO(
+                    usuario_id, transaccion.proposito, transaccion.volver
+                )  # o AUTORIZAR
             case CrearCuenta(email, nombre, apellidos):
                 try:
@@ -82,5 +88,5 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
                 self.identidades.vincular(usuario_id, perfil)
                 return LoginSocialCompletadoOutputDTO(
-                    usuario_id, Proposito.ENTRAR, transaccion.volver, cuenta_nueva=True
+                    usuario_id, transaccion.proposito, transaccion.volver, cuenta_nueva=True
                 )
 
@@ -91,3 +97,6 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
         if decidir_vinculo(perfil, usuario_id=usuario_id, dueno=dueno, sub_actual=actual):
             self.identidades.vincular(usuario_id, perfil)
+            # Ejercicio 2: una forma nueva de entrar en la cuenta es un cambio de seguridad: se avisa al email de
+            # Gastos (no al del proveedor), por si no ha sido su dueño (un access token robado, un ordenador prestado)
+            self.eventos.publicar(ProveedorVinculadoEvent(usuario_id, perfil.proveedor.nombre, perfil.email or ""))
         return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.VINCULAR, transaccion.volver)
diff --git a/backend/usuarios/infrastructure/container.py b/backend/usuarios/infrastructure/container.py
--- a/backend/usuarios/infrastructure/container.py
+++ b/backend/usuarios/infrastructure/container.py
@@ -121,4 +121,5 @@ def completar_login_social() -> ICompletarLoginSocialUseCase:
         identidades=IdentidadCommandRepositoryORM(),
         cuentas=CuentaCommandRepositoryORM(),
+        eventos=PublicadorEventosDjango(),  # ejercicio 2: el aviso al vincular
         uow=UnidadDeTrabajoDjango(),
     )
```

```diff
diff --git a/backend/usuarios/apps.py b/backend/usuarios/apps.py
--- a/backend/usuarios/apps.py
+++ b/backend/usuarios/apps.py
@@ -9,4 +9,5 @@ class UsuariosConfig(AppConfig):
         # adapters de entrada que viven en infrastructure/ (módulos 87 y 88)
         from .infrastructure.tasks import (  # noqa: F401
+            enviar_aviso_vinculacion_task,
             enviar_email_completar_registro_task,
             enviar_email_cuenta_existente_task,
diff --git a/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py b/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
--- a/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
+++ b/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
@@ -1,7 +1,8 @@
-# usuarios/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las cuentas (módulo 88)
+# usuarios/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las cuentas (módulos 88 y 91)
 from django.db import transaction
 from django.utils.module_loading import import_string
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
+from usuarios.domain.events.proveedor_vinculado_event import ProveedorVinculadoEvent
 from usuarios.domain.events.recuperacion_pedida_event import RecuperacionPedidaEvent
 from usuarios.domain.events.registro_con_cuenta_activa_event import RegistroConCuentaActivaEvent
@@ -12,4 +13,5 @@ COMPLETAR = "usuarios.tasks.enviar_email_completar_registro"
 CUENTA_EXISTENTE = "usuarios.tasks.enviar_email_cuenta_existente"
 RECUPERACION = "usuarios.tasks.enviar_email_recuperacion"
+VINCULACION = "usuarios.tasks.enviar_aviso_vinculacion"  # módulo 91, ejercicio 2
 
 
@@ -25,4 +27,6 @@ class PublicadorEventosDjango(IPublicadorEventos):
                 case RecuperacionPedidaEvent(usuario_id=u):
                     transaction.on_commit(lambda u=u: import_string(RECUPERACION).enqueue(u))
+                case ProveedorVinculadoEvent(usuario_id=u, proveedor=p, cuenta=c):
+                    transaction.on_commit(lambda u=u, p=p, c=c: import_string(VINCULACION).enqueue(u, p, c))
                 case _:
                     raise TypeError(f"Evento sin traducción: {evento!r}")
diff --git a/backend/usuarios/tasks.py b/backend/usuarios/tasks.py
--- a/backend/usuarios/tasks.py
+++ b/backend/usuarios/tasks.py
@@ -1,7 +1,13 @@
 # usuarios/tasks.py — la ruta de siempre de las tareas de django.tasks (módulo 88). Viven en infrastructure/tasks/;
 # la cola (django-tasks-db) las guarda por su ruta y el worker las busca aquí (core/infrastructure/tasks/ruta_estable.py).
+from usuarios.infrastructure.tasks.enviar_aviso_vinculacion_task import enviar_aviso_vinculacion
 from usuarios.infrastructure.tasks.enviar_email_completar_registro_task import enviar_email_completar_registro
 from usuarios.infrastructure.tasks.enviar_email_cuenta_existente_task import enviar_email_cuenta_existente
 from usuarios.infrastructure.tasks.enviar_email_recuperacion_task import enviar_email_recuperacion
 
-__all__ = ["enviar_email_completar_registro", "enviar_email_cuenta_existente", "enviar_email_recuperacion"]
+__all__ = [
+    "enviar_aviso_vinculacion",
+    "enviar_email_completar_registro",
+    "enviar_email_cuenta_existente",
+    "enviar_email_recuperacion",
+]
diff --git a/backend/usuarios/tests/fakes/mundo.py b/backend/usuarios/tests/fakes/mundo.py
--- a/backend/usuarios/tests/fakes/mundo.py
+++ b/backend/usuarios/tests/fakes/mundo.py
@@ -57,9 +57,9 @@ class Mundo:
         self.proveedores = ProveedoresFake(self.google, self.github)
         self.transacciones, self.identidades = TransaccionesFake(), IdentidadCommandRepositoryFake()
-        self.uow_social = UnidadDeTrabajoFake(self.cuentas, self.identidades)
+        self.uow_social = UnidadDeTrabajoFake(self.cuentas, self.identidades, self.eventos)
         self.empezar = EmpezarLoginSocialUseCase(proveedores=self.proveedores, transacciones=self.transacciones)
         self.completar = CompletarLoginSocialUseCase(
             proveedores=self.proveedores, transacciones=self.transacciones, identidades=self.identidades,
-            cuentas=self.cuentas, uow=self.uow_social,
+            cuentas=self.cuentas, eventos=self.eventos, uow=self.uow_social,
         )  # fmt: skip
         self.desvincular = DesvincularUseCase(identidades=self.identidades, cuentas=self.cuentas, uow=self.uow_social)
```

```python
# usuarios/infrastructure/tasks/enviar_aviso_vinculacion_task.py — un email de la cuenta (django.tasks) (módulo 91, ejercicio 2)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.tasks import task
from django.utils import translation
from django.utils.translation import gettext as _

from core.infrastructure.tasks.ruta_estable import ruta_estable


@task(queue_name="emails")
@ruta_estable("usuarios.tasks")  # la ruta que guarda la cola (ruta_estable.py)
def enviar_aviso_vinculacion(usuario_id: int, proveedor: str, cuenta: str) -> None:
    """Módulo 91, ejercicio 2: a su email de Gastos, que es el que seguro es suyo."""
    usuario = get_user_model().objects.get(pk=usuario_id)
    with translation.override(usuario.idioma):
        send_mail(
            _("Has vinculado %(proveedor)s a tu cuenta de Gastos") % {"proveedor": proveedor},
            _(
                "Desde ahora puedes entrar en Gastos con tu cuenta de %(proveedor)s (%(cuenta)s).\n\n"
                "Si no has sido tú, desvincúlala en %(enlace)s y cambia tu contraseña."
            )
            % {"proveedor": proveedor, "cuenta": cuenta, "enlace": f"{settings.FRONTEND_URL}/acceso"},
            None,
            [usuario.email],
        )
```

```python
# backend/usuarios/tests/application/test_completar_login_social_use_case.py (extracto)
# ── Ejercicio 2: el aviso al vincular ──


def test_vincular_un_proveedor_avisa_y_entrar_o_crear_la_cuenta_no():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))  # cuenta nueva con Google: nada que avisar (no había cuenta)
    vuelta(mundo, ida(mundo))  # entrar: tampoco
    assert mundo.eventos.de_tipo(ProveedorVinculadoEvent) == []
    mundo.github.perfil = PerfilExterno(Proveedor.GITHUB, "583231", "ana@github.example", True)
    vuelta(mundo, ida(mundo, Proveedor.GITHUB, proposito=Proposito.VINCULAR, usuario_id=1), Proveedor.GITHUB)
    vuelta(mundo, ida(mundo, Proveedor.GITHUB, proposito=Proposito.VINCULAR, usuario_id=1), Proveedor.GITHUB)
    assert mundo.eventos.de_tipo(ProveedorVinculadoEvent) == [
        ProveedorVinculadoEvent(1, "GitHub", "ana@github.example")
    ]
```

```python
# backend/usuarios/tests/infrastructure/api/v1/test_social_api.py (extracto)
# ── Ejercicio 2: el aviso al vincular ──


def test_al_vincular_llega_un_aviso_al_email_de_gastos(proveedores, django_capture_on_commit_callbacks, mailoutbox):
    luis = UsuarioFactory(email="luis@trabajo.example")
    r = con_sesion(luis).post(S + "github/vincular/")
    navegador = Client()
    navegador.cookies["social_github"] = r.cookies["social_github"].value
    with django_capture_on_commit_callbacks(execute=True):
        vuelta(navegador, "github", proveedores.github.autorizar(r.json()["url"]))
    (aviso,) = mailoutbox
    assert aviso.to == ["luis@trabajo.example"]  # el de Gastos, no el de GitHub
    assert aviso.subject == "Has vinculado GitHub a tu cuenta de Gastos"
    assert "(ana@gmail.com)" in aviso.body and "https://gastos.example/acceso" in aviso.body
```

### 3. Entrar con un proveedor en el *authorization server*

Primero, el camino que recorre el navegador. Hay dos sesiones distintas (la de la SPA, con sus *tokens*, y la de Django en `/api/oauth/`, la del módulo 90), y este ejercicio abre la segunda con un proveedor:

1. `gastos-cli` abre `/api/oauth/authorize/?…`. Sin sesión de Django, el *authorization server* redirige a su *login*: `/api/oauth/login/?next=<esa petición entera>`.
2. El *login* pinta «Continuar con Google», que apunta a `/api/v1/auth/social/google/entrar/?para=autorizar&volver=<el next>`.
3. La ida guarda en la transacción `proposito=AUTORIZAR` y ese `volver`, y manda a Google.
4. La vuelta valida lo mismo que siempre y llama a `IniciarSesionUseCase` con `Canal.AUTORIZACION`: comprueba lo mismo (la cuenta activa; el segundo factor, cuando lo añada el módulo 92) y no emite *tokens*. Devuelve `None` porque en este canal no hay nada que entregar; se llama igual para que las reglas de entrada se cumplan en todas las puertas.
5. La vista hace el `login()` de Django (la *cookie* de sesión, que solo viaja a `/api/oauth/`) y redirige a `volver`.
6. `/authorize` ya tiene sesión y enseña el consentimiento, como a cualquiera.

Un tercer propósito, `AUTORIZAR`, y un `Canal` para `IniciarSesionUseCase`: `SPA` emite los *tokens* de siempre; `AUTORIZACION` comprueba lo mismo y deja que el *adapter* abra la sesión de Django (`django.contrib.auth.login`), cuya *cookie* solo viaja a `/api/oauth/`.

```python
# usuarios/domain/enums/canal.py — dónde se abre una sesión (ejercicio 3 del módulo 91 y cuerpo del 92)
from enum import StrEnum


class Canal(StrEnum):
    """Dónde se abre la sesión. La SPA recibe sus tokens; las páginas del authorization server (módulo 90: login y
    consentimiento) usan la sesión de Django. Las dos pasan por IniciarSesionUseCase."""

    SPA = "spa"
    AUTORIZACION = "autorizacion"
```

```diff
diff --git a/backend/usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py b/backend/usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py
--- a/backend/usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py
+++ b/backend/usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py
@@ -1,7 +1,10 @@
-# usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py (módulo 91)
+# usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py (módulo 91 y su ejercicio 3)
 from dataclasses import dataclass
 
+from usuarios.domain.enums.canal import Canal
+
 
 @dataclass(frozen=True)
 class IniciarSesionInputDTO:
     usuario_id: int
+    canal: Canal = Canal.SPA  # ejercicio 3: o la sesión de Django del authorization server
diff --git a/backend/usuarios/application/iniciar_sesion_use_case/i_iniciar_sesion_use_case.py b/backend/usuarios/application/iniciar_sesion_use_case/i_iniciar_sesion_use_case.py
--- a/backend/usuarios/application/iniciar_sesion_use_case/i_iniciar_sesion_use_case.py
+++ b/backend/usuarios/application/iniciar_sesion_use_case/i_iniciar_sesion_use_case.py
@@ -8,3 +8,3 @@ from usuarios.application.iniciar_sesion_use_case.dtos.par_de_tokens_output_dto
 class IIniciarSesionUseCase(ABC):
     @abstractmethod
-    def ejecutar(self, entrada: IniciarSesionInputDTO) -> ParDeTokensOutputDTO: ...
+    def ejecutar(self, entrada: IniciarSesionInputDTO) -> ParDeTokensOutputDTO | None: ...
diff --git a/backend/usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py b/backend/usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py
--- a/backend/usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py
+++ b/backend/usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py
@@ -4,8 +4,10 @@
 # proveedor (la vuelta del social login, tras CompletarLoginSocialUseCase). Autenticar (¿quién es?) y abrir la sesión
 # (¿qué se le da?) son dos pasos: lo que haya que exigir antes de dar los tokens se pone aquí, una vez.
+# Ejercicio 3: también antes de abrir la sesión de Django de las páginas del authorization server (Canal.AUTORIZACION).
 from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
 from usuarios.application.iniciar_sesion_use_case.dtos.par_de_tokens_output_dto import ParDeTokensOutputDTO
 from usuarios.application.iniciar_sesion_use_case.i_iniciar_sesion_use_case import IIniciarSesionUseCase
 from usuarios.application.ports.i_tokens import ITokens
+from usuarios.domain.enums.canal import Canal
 from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
@@ -16,6 +18,8 @@ class IniciarSesionUseCase(IIniciarSesionUseCase):
         self.cuentas, self.tokens = cuentas, tokens
 
-    def ejecutar(self, entrada: IniciarSesionInputDTO) -> ParDeTokensOutputDTO:
+    def ejecutar(self, entrada: IniciarSesionInputDTO) -> ParDeTokensOutputDTO | None:
         if not self.cuentas.activa(entrada.usuario_id):  # desactivada por soporte: ni con la contraseña ni con Google
             raise CuentaDesactivadaException()
+        if entrada.canal is not Canal.SPA:  # la sesión del authorization server la abre su adapter (django login)
+            return None
         return ParDeTokensOutputDTO.desde_vo(self.tokens.emitir(entrada.usuario_id))
diff --git a/backend/usuarios/domain/enums/proposito.py b/backend/usuarios/domain/enums/proposito.py
--- a/backend/usuarios/domain/enums/proposito.py
+++ b/backend/usuarios/domain/enums/proposito.py
@@ -6,2 +6,3 @@ class Proposito(StrEnum):
     ENTRAR = "entrar"  # en la pantalla de login: entrar (o crear la cuenta)
     VINCULAR = "vincular"  # desde «Métodos de acceso», ya dentro: añadir esta forma de entrar a MI cuenta
+    AUTORIZAR = "autorizar"  # ejercicio 3: entrar en el authorization server para dar acceso a una aplicación
```

La ida desde el *authorization server* lleva `para=autorizar` y `volver` = el `next` de su *login* (la petición de autorización entera). Solo se acepta si empieza por `/api/oauth/authorize/` y cabe en 2.000 caracteres: si no, vuelve al *login* del *authorization server* (y `destino_seguro` sigue impidiendo salir de Gastos). `destino_seguro` aprende un modo `autorizar`: sin él rechaza `/api/…` (§10.1) y corta a 500, y la petición de autorización es `/api/` y, con `client_id`, `redirect_uri`, `scope`, `state` y `code_challenge`, pasa de 500 con facilidad; con 500, acabaría en `/` y la autorización se perdería:

```python
# usuarios/domain/services/destino_seguro.py (ejercicio 3)
MAXIMO_AUTORIZAR = 2000  # una petición de autorización entera (client_id, redirect_uri, scope, state…)


def destino_seguro(volver: str | None, *, autorizar: bool = False) -> str:
    maximo = MAXIMO_AUTORIZAR if autorizar else MAXIMO
    if not volver or len(volver) > maximo or not volver.startswith("/") or volver.startswith(("//", "/\\")):
        return "/"
    if not autorizar and (volver == "/api" or volver.startswith(("/api/", "/api?"))):
        return "/"
    ...  # lo demás, igual


# empezar_login_social_use_case.py
            volver=destino_seguro(entrada.volver, autorizar=entrada.proposito is Proposito.AUTORIZAR),
```

A la vuelta, la sesión de Django y de vuelta a `/authorize`, que enseñará el consentimiento como a cualquiera; un error vuelve al *login* del *authorization server* con la misma petición:

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/entrar_social_view.py b/backend/usuarios/infrastructure/api/v1/views/entrar_social_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/entrar_social_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/entrar_social_view.py
@@ -5,10 +5,13 @@ from core.domain.exceptions.dominio_exception import DominioException
 from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
     EmpezarLoginSocialInputDTO,
 )
+from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.enums.proveedor import Proveedor
+from usuarios.domain.services.destino_seguro import MAXIMO_AUTORIZAR
 from usuarios.infrastructure import container
 from usuarios.infrastructure.api.v1.views.a_la_spa import a_la_spa
 from usuarios.infrastructure.api.v1.views.cookie_social import recordar
+from usuarios.infrastructure.api.v1.views.rutas_autorizacion import AUTORIZAR, LOGIN_AUTORIZACION
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
 
 
@@ -18,8 +21,13 @@ class EntrarSocialView(VistaPublicaAuth):
     throttle_scope = "social"
 
     def get(self, request, proveedor, **kwargs):
+        volver, proposito = request.query_params.get("volver", ""), Proposito.ENTRAR
+        if request.query_params.get("para") == "autorizar":  # ejercicio 3: desde el login del authorization server
+            proposito = Proposito.AUTORIZAR
+            # Si no es una petición al authorization server, o es demasiado larga, al login del AS (no a la SPA)
+            volver = volver if volver.startswith(AUTORIZAR) and len(volver) <= MAXIMO_AUTORIZAR else LOGIN_AUTORIZACION
         try:
-            entrada = EmpezarLoginSocialInputDTO(Proveedor.de(proveedor), volver=request.query_params.get("volver"))
+            entrada = EmpezarLoginSocialInputDTO(Proveedor.de(proveedor), proposito, volver=volver or None)
             ida = container.empezar_login_social().ejecutar(entrada)
         except DominioException as error:
             return a_la_spa("/login", error_social=error.codigo, proveedor=proveedor)
diff --git a/backend/usuarios/infrastructure/api/v1/views/rutas_autorizacion.py b/backend/usuarios/infrastructure/api/v1/views/rutas_autorizacion.py
--- /dev/null
+++ b/backend/usuarios/infrastructure/api/v1/views/rutas_autorizacion.py
@@ -0,0 +1,4 @@
+# usuarios/infrastructure/api/v1/views/rutas_autorizacion.py — el social login desde el authorization server (módulo 91, ejercicio 3)
+#
+# Entrar en el authorization server (módulo 90) con un proveedor. Se vuelve a /authorize, y solo ahí
+AUTORIZAR, LOGIN_AUTORIZACION = "/api/oauth/authorize/", "/api/oauth/login/"
diff --git a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
@@ -3,4 +3,5 @@
 # Una NAVEGACIÓN del navegador: traduce los errores del dominio a una redirección a la SPA (?error_social=<codigo>) en
 # vez de dejárselos al exception handler, que responde JSON.
+from django.contrib.auth import get_user_model, login
 from django.utils.cache import add_never_cache_headers
 from rest_framework.parsers import FormParser
@@ -11,4 +12,5 @@ from usuarios.application.completar_login_social_use_case.dtos.completar_login_s
 )
 from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.domain.enums.canal import Canal
 from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.enums.proveedor import Proveedor
@@ -17,4 +19,5 @@ from usuarios.infrastructure.api.v1.views.a_la_spa import a_la_spa
 from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
 from usuarios.infrastructure.api.v1.views.cookie_social import cookie_social
+from usuarios.infrastructure.api.v1.views.rutas_autorizacion import LOGIN_AUTORIZACION
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
 
@@ -40,4 +43,11 @@ class VueltaSocialView(VistaPublicaAuth):
             if hecho.proposito is Proposito.VINCULAR:
                 respuesta = a_la_spa("/acceso", vinculada=proveedor)
+            elif hecho.proposito is Proposito.AUTORIZAR:
+                # Ejercicio 3: la sesión del authorization server (la de Django, cookie solo para /api/oauth/), por
+                # el mismo IniciarSesionUseCase; y de vuelta a /authorize, que enseñará el consentimiento
+                container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(hecho.usuario_id, Canal.AUTORIZACION))
+                usuario = get_user_model().objects.get(pk=hecho.usuario_id)
+                login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
+                respuesta = a_la_spa(hecho.volver)
             else:
                 # Los MISMOS tokens que con la contraseña: el refresh, en su cookie; el access lo pide la SPA al
@@ -47,6 +57,12 @@ class VueltaSocialView(VistaPublicaAuth):
                 poner_cookie_refresh(respuesta, sesion.refresh)
         except DominioException as error:  # su `codigo` viaja a la SPA (?error_social=…)
-            pagina = "/acceso" if error.contexto.get("proposito") is Proposito.VINCULAR else "/login"
-            respuesta = a_la_spa(pagina, error_social=error.codigo, proveedor=proveedor)
+            match error.contexto.get("proposito"):
+                case Proposito.VINCULAR:
+                    respuesta = a_la_spa("/acceso", error_social=error.codigo, proveedor=proveedor)
+                case Proposito.AUTORIZAR:  # ejercicio 3: al login del authorization server, con la misma petición
+                    datos = {"next": error.contexto["volver"], "error_social": error.codigo, "proveedor": proveedor}
+                    respuesta = a_la_spa(LOGIN_AUTORIZACION, **datos)
+                case _:
+                    respuesta = a_la_spa("/login", error_social=error.codigo, proveedor=proveedor)
         respuesta.delete_cookie(**cookie)  # gastada (la transacción ya no existe en el servidor)
         add_never_cache_headers(respuesta)
```

En el *authorization server*, los botones (un enlace por proveedor configurado) y el login con contraseña pasando también por `IniciarSesionUseCase`:

```diff
diff --git a/backend/oauth/infrastructure/web/templates/oauth/base.html b/backend/oauth/infrastructure/web/templates/oauth/base.html
--- a/backend/oauth/infrastructure/web/templates/oauth/base.html
+++ b/backend/oauth/infrastructure/web/templates/oauth/base.html
@@ -29,4 +29,7 @@
     .secundario { background: transparent; color: var(--primario); }
     .enlace { background: none; border: 0; padding: 0; color: var(--primario); font-size: 14px; text-decoration: underline; }
+    .separador { text-align: center; margin: 16px 0 8px; }
+    .proveedor { display: block; text-align: center; margin-top: 8px; padding: 10px 24px; border: 1px solid var(--borde);
+                 border-radius: 20px; color: var(--primario); font-size: 14px; font-weight: 500; text-decoration: none; }
   </style>
 </head>
diff --git a/backend/oauth/infrastructure/web/templates/oauth/login.html b/backend/oauth/infrastructure/web/templates/oauth/login.html
--- a/backend/oauth/infrastructure/web/templates/oauth/login.html
+++ b/backend/oauth/infrastructure/web/templates/oauth/login.html
@@ -19,3 +19,11 @@
     <div class="acciones"><button type="submit" class="principal">{% translate "Entrar" %}</button></div>
   </form>
+  {# Módulo 91, ejercicio 3: una cuenta creada con Google no tiene contraseña; también tiene que poder autorizar #}
+  {% if proveedores %}
+    <p class="suave separador">{% translate "o" %}</p>
+    {% for nombre, url in proveedores %}
+      <a class="proveedor" href="{{ url }}">{% blocktranslate %}Continuar con {{ nombre }}{% endblocktranslate %}</a>
+    {% endfor %}
+  {% endif %}
+  {% if error_social %}<p class="error" role="alert">{{ error_social }}</p>{% endif %}
 {% endblock %}
diff --git a/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py b/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
--- a/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
+++ b/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
@@ -1,10 +1,26 @@
-# oauth/infrastructure/web/views/iniciar_sesion_view.py — el login del authorization server (módulo 90)
+# oauth/infrastructure/web/views/iniciar_sesion_view.py — el login del authorization server (módulos 90 y 91)
 #
 # Las pantallas del authorization server son páginas de Django (server-side), no de la SPA: quien pide un token es
 # OTRA aplicación, y la contraseña solo se escribe en una página del propio Gastos (como en Google o en Auth0
 # Universal Login). Si la escribiera en la aplicación cliente, esta la vería: eso es justo lo que OAuth evita.
+from urllib.parse import urlencode
+
 from django.contrib.auth import views as auth_views
+from django.urls import reverse
+from django.utils.translation import gettext_lazy as _
 from rest_framework.throttling import ScopedRateThrottle
 
+from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.domain.enums.canal import Canal
+from usuarios.infrastructure import container as cuentas
+
+# Módulo 91, ejercicio 3: por qué no se ha podido entrar con un proveedor (la vuelta trae ?error_social=<código>)
+ERRORES_SOCIALES = {
+    "cuenta_existente": _("Ya hay una cuenta con ese email: entra con tu contraseña."),
+    "email_no_verificado": _("Tu cuenta del proveedor no tiene un email verificado."),
+    "acceso_cancelado": _("Has cancelado el inicio de sesión."),
+    "cuenta_desactivada": _("Esta cuenta está desactivada."),
+}
+
 
 class IniciarSesionView(auth_views.LoginView):
@@ -18,2 +34,21 @@ class IniciarSesionView(auth_views.LoginView):
             return self.render_to_response(contexto, status=429)
         return super().post(request, *args, **kwargs)
+
+    # ── Módulo 91, ejercicio 3: entrar también con un proveedor, y abrir la sesión por el mismo sitio que la SPA ──
+
+    def get_context_data(self, **kwargs):
+        contexto = super().get_context_data(**kwargs)
+        # La vuelta del proveedor vuelve a esta misma petición de autorización (el `next`, ya comprobado por Django)
+        para = urlencode({"para": "autorizar", "volver": self.get_redirect_url()})
+        contexto["proveedores"] = [
+            (p.nombre, reverse("social-entrar", kwargs={"version": "v1", "proveedor": p.id}) + f"?{para}")
+            for p in cuentas.listar_proveedores().ejecutar()
+        ]
+        if codigo := self.request.GET.get("error_social"):
+            contexto["error_social"] = ERRORES_SOCIALES.get(codigo, _("No se ha podido entrar con el proveedor."))
+        return contexto
+
+    def form_valid(self, form):
+        entrada = IniciarSesionInputDTO(form.get_user().pk, Canal.AUTORIZACION)
+        cuentas.iniciar_sesion().ejecutar(entrada)  # (el MFA del módulo 92, aquí)
+        return super().form_valid(form)
```

`oauth` importa el contenedor de `usuarios`, sus InputDTOs y su dominio (`Canal`): los contratos lo permiten (es lo que una app ofrece a las demás), y `lint-imports` sigue con 25 contratos.

Con este ejercicio, los errores llevan también `volver` en su contexto (el *diff* del *use case* del ejercicio 2), y el test del cuerpo que comprueba ese contexto lo incluye; si no, queda en rojo:

```diff
diff --git a/backend/usuarios/tests/application/test_completar_login_social_use_case.py b/backend/usuarios/tests/application/test_completar_login_social_use_case.py
--- a/backend/usuarios/tests/application/test_completar_login_social_use_case.py
+++ b/backend/usuarios/tests/application/test_completar_login_social_use_case.py
@@ -105,5 +105,5 @@ def test_si_cancela_o_el_proveedor_falla_no_hay_cuenta_y_se_sabe_para_que_era():
     with pytest.raises(AccesoCanceladoException) as e:
         vuelta(mundo, ida(mundo), error="access_denied", code=None)
-    assert e.value.contexto == {"proposito": Proposito.ENTRAR}
+    assert e.value.contexto == {"proposito": Proposito.ENTRAR, "volver": "/"}  # (volver: ejercicio 3)
     mundo.google.fallo = LoginSocialNoValidoException()
     with pytest.raises(LoginSocialNoValidoException):
```

```python
# backend/usuarios/tests/application/test_completar_login_social_use_case.py (extracto)
# ── Ejercicio 3: la sesión del authorization server, por el mismo sitio ──


def test_iniciar_sesion_en_el_authorization_server_no_emite_tokens_pero_comprueba_lo_mismo():
    mundo = Mundo()
    vuelta(mundo, ida(mundo))
    assert (
        mundo.iniciar_sesion.ejecutar(IniciarSesionInputDTO(1, Canal.AUTORIZACION)) is None
    )  # la sesión la abre Django
    mundo.cuentas.usuarios[1]["activo"] = False
    with pytest.raises(CuentaDesactivadaException):
        mundo.iniciar_sesion.ejecutar(IniciarSesionInputDTO(1, Canal.AUTORIZACION))
```

```python
# backend/usuarios/tests/infrastructure/api/v1/test_social_api.py (extracto)
# ── Ejercicio 3: entrar con un proveedor en el authorization server (módulo 90) ──


def test_una_cuenta_sin_contrasena_autoriza_una_aplicacion_entrando_con_google(proveedores):
    from oauth.tests.infrastructure.flujo import peticion, pkce, registrar

    login_google(Client(), proveedores.google)  # ana: creada con Google, sin contraseña
    registrar()  # gastos-cli
    navegador = Client()
    autorizar = navegador.get("/api/oauth/authorize/", peticion(pkce()[1]))
    login = navegador.get(autorizar["Location"])  # el login del authorization server, con su `next`
    siguiente = parse_qs(urlsplit(autorizar["Location"]).query)["next"][0]  # /api/oauth/authorize/?response_type=…
    ida = dict(login.context["proveedores"])["Google"]
    assert parse_qs(urlsplit(ida).query) == {"para": ["autorizar"], "volver": [siguiente]}
    r = navegador.get(ida)
    r = vuelta(navegador, "google", proveedores.google.autorizar(r["Location"]))
    url, _ = destino(r)
    assert url == f"{SPA}/api/oauth/authorize/"  # de vuelta a la misma petición de autorización
    assert r.cookies["sessionid"]["path"] == "/api/oauth/" and "refresh" not in r.cookies  # la sesión del AS, no la SPA
    consentimiento = navegador.get(r["Location"].removeprefix(SPA))
    assert consentimiento.status_code == 200
    assert "ana@gmail.com" in consentimiento.content.decode()  # «Has entrado como ana@gmail.com»


def test_desde_el_authorization_server_solo_se_vuelve_a_authorize(proveedores):
    navegador = Client()
    ida = navegador.get(S + "google/entrar/", {"para": "autorizar", "volver": "https://otra.example/"})["Location"]
    r = vuelta(navegador, "google", proveedores.google.autorizar(ida))
    assert destino(r) == (f"{SPA}/api/oauth/login/", {})


def test_un_error_vuelve_al_login_del_authorization_server_con_su_peticion(proveedores):
    UsuarioFactory(email="ana@gmail.com")
    navegador = Client()
    siguiente = "/api/oauth/authorize/?client_id=gastos-cli"
    ida = navegador.get(S + "google/entrar/", {"para": "autorizar", "volver": siguiente})["Location"]
    r = vuelta(navegador, "google", proveedores.google.autorizar(ida))
    assert destino(r) == (
        f"{SPA}/api/oauth/login/", {"next": siguiente, "error_social": "cuenta_existente", "proveedor": "google"}
    )  # fmt: skip
    pagina = navegador.get(r["Location"].removeprefix(SPA))
    assert "Ya hay una cuenta con ese email: entra con tu contraseña." in pagina.content.decode()


def test_el_login_con_contrasena_del_authorization_server_pasa_por_iniciar_sesion(monkeypatch):
    from usuarios.domain.enums.canal import Canal
    from usuarios.infrastructure import container

    llamadas = []
    original = container.iniciar_sesion

    class Espia:
        def ejecutar(self, entrada):
            llamadas.append((entrada.usuario_id, entrada.canal))
            return original().ejecutar(entrada)

    monkeypatch.setattr(container, "iniciar_sesion", Espia)
    ana = UsuarioFactory(email="ana@example.com")
    r = Client().post("/api/oauth/login/", {"username": "ana@example.com", "password": "clave-segura-123"})
    assert r.status_code == 302 and llamadas == [(ana.pk, Canal.AUTORIZACION)]
```

Y el recorrido en un navegador: una cuenta creada con Google (sin contraseña) da acceso a `gastos-cli`:

```diff
diff --git a/frontend/e2e/social.spec.ts b/frontend/e2e/social.spec.ts
--- a/frontend/e2e/social.spec.ts
+++ b/frontend/e2e/social.spec.ts
@@ -94,2 +94,32 @@ test('Apple vuelve con un POST (form_post) y la sesión se abre igual', async ({
   await expect(page.getByText('x7k2@privaterelay.appleid.com')).toBeVisible();
 });
+
+// Ejercicio 3: una cuenta creada con Google (sin contraseña) autoriza una aplicación entrando con Google en el
+// authorization server (las páginas de Django del módulo 90), no en la SPA
+test('una cuenta sin contraseña autoriza el CLI entrando con Google', async ({ page }) => {
+  await conProveedor(page, 'Google', 'google-cli', {
+    email: 'cli@gmail.example',
+    email_verified: true,
+  });
+  await expect(page).toHaveURL(/\/hogares/);
+
+  let vuelta: URL | undefined; // la redirección del consentimiento: del evento request, como en oauth.spec.ts
+  page.on('request', (r) => {
+    if (r.url().startsWith('http://127.0.0.1:53682/callback')) vuelta = new URL(r.url());
+  });
+  const params = new URLSearchParams({
+    response_type: 'code',
+    client_id: 'gastos-cli',
+    redirect_uri: 'http://127.0.0.1:53682/callback',
+    scope: 'openid email gastos:leer',
+    state: 'estado-e2e',
+    code_challenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
+    code_challenge_method: 'S256',
+  });
+  await page.goto(`/api/oauth/authorize/?${params}`);
+  await page.getByRole('link', { name: 'Continuar con Google' }).click();
+  await enElProveedor(page, 'google-cli', { email: 'cli@gmail.example', email_verified: true });
+  await expect(page.getByText('cli@gmail.example')).toBeVisible(); // «Has entrado como…»
+  await page.getByRole('button', { name: 'Permitir' }).click();
+  await expect.poll(() => vuelta?.searchParams.get('code')).toBeTruthy();
+});
```

```text
  ✓  12 [chromium] › e2e/social.spec.ts:99:5 › una cuenta sin contraseña autoriza el CLI entrando con Google (4.3s)
```

### La contraprueba de los ejercicios

```text
FALLA (bien)  ej1: Microsoft, el iss de su tenant               1 failed, 1 warning in 0.57s
FALLA (bien)  ej1: Microsoft, iss de la vuelta con tenant       1 failed, 1 warning in 0.74s
FALLA (bien)  ej1: el iss de la vuelta, el del ID token         1 failed, 1 warning in 0.59s
FALLA (bien)  ej1: Microsoft, email verificado solo con xms_edov  1 failed, 1 warning in 0.62s
FALLA (bien)  ej2: aviso al vincular                            2 failed, 1 warning in 0.76s
FALLA (bien)  ej3: el login del AS pasa por IniciarSesion       1 failed, 1 warning in 0.57s
FALLA (bien)  ej3: desde el AS, solo de vuelta a /authorize     1 failed, 1 warning in 0.78s

Todas las defensas tienen su test.
```

Con los tres ejercicios, la verificación completa de §18.3 tiene que seguir en verde: a los tests del cuerpo se suman los de cada ejercicio (los de Microsoft, el aviso al vincular y el *authorization server*, más el E2E del CLI), y `lint-imports` sigue con los mismos 25 contratos.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How would you implement 'Sign in with Google' in a web app with a SPA and a backend?" (¿Cómo implementarías «Entrar con Google» en una SPA con backend?)</summary>

**In English:** I'd make the backend the OIDC client, a Backend for Frontend. The SPA just links to a backend endpoint that generates `state`, a `nonce` and a PKCE verifier, stores them server-side for a few minutes with a key in an HttpOnly cookie, and redirects to Google's authorization endpoint. Google redirects back to the backend with a code; the backend checks the state against its transaction, exchanges the code with its client secret and the verifier, validates the ID token (signature from the JWKS with an algorithm allow-list, issuer, audience, expiry, nonce), maps the identity to a local account by issuer and subject, and then issues our own session, the same one as password login: in my project, a refresh token in an HttpOnly cookie and a short-lived access token the SPA gets from the refresh endpoint. Google's tokens never reach the browser.

**En castellano:** la frase clave: "the browser only carries a code; the provider's tokens stay on the server, and the SPA ends up with our own session".
</details>

<details>
<summary>"Why not just look up the user by the email in the ID token?" (¿Por qué no buscar al usuario por el email del ID token?)</summary>

**In English:** Because email isn't an identity. It can change, it can be reused, and depending on the provider it may be unverified or set by someone else: GitHub lets you add unverified addresses, and in Microsoft Entra a tenant admin can set any email for their users, which is the nOAuth attack. If you auto-link by email, one weak provider is enough to take over any account. I key external identities by provider and `sub`, which is stable and never reassigned. I only use a verified email to create a brand-new account, and if an account with that email already exists, I don't link it: the user signs in the usual way and links the provider from their settings, which proves they control both. That's also django-allauth's default.

**En castellano:** menciona también el *pre-account takeover*: una cuenta que ya existe con el email de la víctima (aunque su registro esté sin completar) tampoco se "reclama"; y como el registro no pide contraseña, nadie puede dejar la suya en una cuenta ajena.
</details>

<details>
<summary>"Your backend is a confidential client with a secret. Do you still need PKCE and a nonce?" (Si el cliente es confidencial, ¿hacen falta PKCE y el nonce?)</summary>

**In English:** Yes. The client secret authenticates my backend at the token endpoint, but it doesn't bind the code to the request that started the flow. An attacker who obtains a code issued to my app, for their own account, could inject it into a victim's callback, and my backend would happily redeem it with its own secret: authorization code injection. PKCE binds the code to the verifier stored in the user's transaction, and the nonce binds the ID token to it. OAuth 2.1 requires PKCE for every client. RFC 9700 requires it for public clients and recommends it for confidential ones, and it lets a confidential OpenID Connect client rely on the nonce instead, which is what I do with Apple, since it doesn't advertise PKCE in its discovery document.

**En castellano:** en Gastos hay un test de esa inyección con Google (PKCE y `nonce`) y con Apple (solo `nonce`), y la contraprueba enseña que con Google hay que quitar los dos para que pase.
</details>

<details>
<summary>"What do you validate in an ID token, and what does your library do for you?" (¿Qué validas en un ID token y qué hace la librería por ti?)</summary>

**In English:** The algorithm against an allow-list, RS256, never what the token header or the discovery document says; the signature with the provider's JWKS key matching the `kid`, refetching the JWKS once on an unknown kid; the issuer, exactly; the audience must contain my client ID, and `azp` if there are several audiences; expiry and issued-at with a small clock skew; and the nonce. With Authlib's `CodeIDToken`, the presence of the registered claims and the expiry are checked automatically, but the issuer and audience values are only checked if you pass them as options, and the nonce only if you pass it as a parameter. I learned to read what a library validates by default rather than assume.

**En castellano:** el ejemplo de la sección 0 lo demuestra: el ID token de otra aplicación, firmado por Google de verdad, pasa si no le dices tu `client_id`.
</details>

<details>
<summary>"GitHub doesn't support OpenID Connect for login. How do you authenticate users with it?" (GitHub no tiene OIDC: ¿cómo autenticas con él?)</summary>

**In English:** With plain OAuth 2.0 plus its API. I run the authorization code flow, with PKCE, which GitHub supports since 2025, exchange the code for an access token, and then call `/user` to get the numeric ID and `/user/emails` to see which addresses are verified. There's no signed identity assertion: the trust comes from talking directly to GitHub over TLS with a token just issued to my app. I use the numeric `id` as the subject, never the login, which can be renamed and reclaimed, and I only accept the primary email if it's verified. Also, GitHub returns OAuth errors with a 200 status, so you have to check the body.

**En castellano:** el OIDC de GitHub que sale en las búsquedas es el de GitHub Actions (identifica *workflows*, no personas). GitHub recomienda GitHub Apps frente a OAuth Apps por sus permisos finos; desde agosto de 2026, las dos pueden emitir *tokens* de usuario que caducan y se renuevan (en las OAuth Apps nuevas, por defecto).
</details>

<details>
<summary>"What's special about Sign in with Apple?" (¿Qué tiene de particular Sign in with Apple?)</summary>

**In English:** Three things. The response comes back as a POST, `response_mode=form_post`, whenever you request name or email, so the callback must accept form posts and any cookie it relies on must be `SameSite=None`, because a cross-site POST doesn't carry Lax cookies. The client secret isn't a static string: it's a JWT you sign with ES256 using the private key from your Apple developer account, with your team ID as issuer and your Services ID as subject, valid for at most six months; I generate a fresh one valid for five minutes on every exchange. And the user's name is only sent the first time, outside the ID token, in an unsigned `user` field, so it's only good for display; the email, which may be a private relay address, comes from the signed ID token, and `email_verified` can be a string. Plus it requires the paid developer program and HTTPS return URLs on a real domain.

**En castellano:** y la *guideline* 4.8 de la App Store, si algún día hay app de iOS con *login* social (módulo 90 §8.3).
</details>

<details>
<summary>"How do you protect the OAuth callback against CSRF and replay?" (¿Cómo proteges la vuelta contra CSRF y reutilización?)</summary>

**In English:** The transaction that started the flow is stored server-side, in Redis with a TTL, and the browser only holds a random key in an HttpOnly cookie scoped to that provider's callback path. On the callback I consume the transaction first, atomically, so it can be used once even if the request turns out to be forged, then compare the `state` in constant time, and check that the transaction belongs to the provider whose callback was hit. A callback without the cookie, with a different state, expired, or replayed from a log gets rejected before any call to the token endpoint. Distinct redirect URIs per provider, plus checking `iss` if the provider sends it, defend against mix-up.

**En castellano:** con `state` en una *cookie* firmada sin más, una URL de vuelta copiada podría reutilizarse; el "un solo uso" necesita estado en el servidor.
</details>

<details>
<summary>"How do you handle account linking and unlinking?" (¿Cómo gestionas vincular y desvincular cuentas?)</summary>

**In English:** Linking is only done by an authenticated user from their account settings. The backend starts the flow on their behalf, storing their user ID in the transaction, and on the callback it attaches the external identity to that account regardless of the email, because signing into both proves ownership. It fails if that identity already belongs to another account, which is also enforced by a unique constraint on provider and subject. Unlinking is allowed only if another way to sign in remains, a password or another provider, and I lock the user row while deciding, so two concurrent requests can't remove the last two methods. Users created through a provider have no password and can set one. I also send a security notification to the account's own email when a provider is linked.

**En castellano:** el CSRF de la vinculación (que te vinculen el Google del atacante) lo impiden la ida con el JWT en la cabecera, la *cookie* de la transacción y su `state`.
</details>

<details>
<summary>"How do redirect URIs work across environments and preview deployments?" (¿Y las redirect URIs con varios entornos y previews?)</summary>

**In English:** Providers compare redirect URIs exactly, and they must never be built from the request's Host header behind a proxy; they come from configuration, the public URL of each environment. I register one client per environment, production and staging, each with its own secret and callback. Preview deployments get a new URL per pull request, so they can't be registered, and wildcards would let anyone with a preview receive codes. So previews don't offer social login: the API exposes the canonical origin and the SPA only shows the buttons when it's running there. The alternative is a redirect proxy on a fixed domain, but that's an open redirect carrying codes unless it's very strict.

**En castellano:** en GitHub, además, desactiva la *wildcard matching* de las *callback URLs*.
</details>

<details>
<summary>"Would you build social login yourself or use a library like django-allauth or a service like Auth0?" (¿Lo montarías tú o usarías allauth o Auth0?)</summary>

**In English:** For learning, and for a small number of providers with custom rules, building it on protocol-level pieces like Authlib and joserfc gives full control and makes every check visible and testable. For a product that needs many providers quickly, django-allauth, with its headless API for SPAs, is the standard choice in Django, with sensible security defaults. If the company already uses an identity provider like Auth0, Entra or Keycloak, I'd configure social connections there and have the app speak OIDC only to that provider. Either way, the hard parts are the same: the identity key, the linking policy and validating tokens properly.

**En castellano:** "sé lo que hace la librería por dentro" es lo que se valora.
</details>

<details>
<summary>"How do you make sure a new security rule, like MFA, applies to every way of signing in?" (¿Cómo te aseguras de que una regla nueva, como el MFA, se aplica a todas las formas de entrar?)</summary>

**In English:** I separate authenticating, finding out who the user is, from opening a session, deciding what to give them, and there's a single use case for the second step. Password login and every social provider end up calling it, and so do the pages of my own authorization server. Today it only checks the account is active and issues tokens; adding MFA means changing that one place to return a pending-MFA token instead of a session when needed. If each login path issued its own tokens, a new rule would inevitably be forgotten in one of them.

**En castellano:** es `IniciarSesionUseCase` (§11.2) y el punto donde el módulo 92 engancha el segundo factor.
</details>

<details>
<summary>"How do you test an OAuth/OIDC integration without real accounts?" (¿Cómo pruebas una integración OIDC sin cuentas reales?)</summary>

**In English:** At three levels. Unit tests for each adapter with respx, a fake provider that serves discovery, a JWKS with freshly generated keys and a token endpoint that enforces PKCE and single-use codes and signs ID tokens with the right nonce; then I tamper with the claims, header or key for each negative case. Backend end-to-end tests with Django's test client acting as the browser. And browser end-to-end tests with Playwright against a real mock OIDC server in Docker, mock-oauth2-server, which has a login page, form_post support and PKCE. On top of that, a "counter-test" script removes each defense one at a time and checks that some test fails, so I know every test actually protects something.

**En castellano:** la contraprueba también dice qué no hace falta escribir: una comprobación que la librería ya hace siempre (que el ID token tenga `exp`) no se duplica en Gastos, porque su test nunca podría fallar.
</details>
