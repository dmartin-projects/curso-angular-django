# 92a · Ampliación: MFA y *login* moderno (a): los factores, las decisiones, el dominio y la aplicación

> **Objetivo:** que una contraseña robada no baste para entrar en Gastos (MFA, *multi-factor authentication*), y que entrar sea más cómodo. Añadimos la **verificación en dos pasos** con una app de autenticación (TOTP, *Time-based One-Time Password*, RFC 6238), con su secreto **cifrado en la base de datos** y códigos que **valen una vez**; **códigos de recuperación** guardados con *hash*; ***passkeys*** (WebAuthn) como segundo factor y como forma de entrar **sin contraseña**, con el autorrelleno del navegador (*conditional UI*); el ***step-up***, que pide confirmar quién eres antes de una acción sensible y luego **repite la petición sola**; y las **sesiones con nombre**: desde qué dispositivo, cuándo, con qué factores, y el botón «Cerrar las demás». Todo pasa por el sitio que el módulo 91 dejó preparado, `IniciarSesionUseCase`, así que las **cuatro puertas** (contraseña y proveedor, en la SPA y en el *authorization server*) piden el segundo factor sin excepción, y el ID token del módulo 90 por fin dice **cómo** se autenticó la persona (`amr`, `acr`, `auth_time`).
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 91 y no toca el proyecto base: el resultado está en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en los *commits* `92` y `92 ejercicios` de ese repo (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el **último de la serie de autenticación**: el 90 hizo de Gastos un *authorization server*, el 91 un cliente de Google, GitHub y Apple, y este cierra la serie con el segundo factor y las sesiones. Al final (92c §23) hay un resumen del sistema entero y una batería de preguntas de entrevista sobre autenticación y autorización.
>
> **Módulos que se aplican:** 26 (django.tasks: los avisos por email), 29 (*cookies*, CSRF), 35 (simplejwt: *access* en memoria, *refresh* en *cookie* `HttpOnly`, la lista negra), 38 (OpenAPI), 51 (los *interceptors*), 80 (el *login* de la SPA), 82 (Playwright), 86 (Vercel, *previews*, SOPS), 87-88 (arquitectura hexagonal, import-linter), **90** (el *authorization server*, sus páginas y su ID token) y **91** (`IniciarSesionUseCase`, el patrón BFF, los proveedores).
>
> **Documentación oficial:** [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html) · [RFC 6238: TOTP](https://www.rfc-editor.org/rfc/rfc6238) · [RFC 4226: HOTP](https://www.rfc-editor.org/rfc/rfc4226) · [WebAuthn nivel 3 (W3C)](https://www.w3.org/TR/webauthn-3/) · [passkeys.dev](https://passkeys.dev/) · [MDN: Web Authentication API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Authentication_API) · [RFC 9470: *Step Up Authentication Challenge*](https://www.rfc-editor.org/rfc/rfc9470) · [RFC 8176: valores de `amr`](https://www.rfc-editor.org/rfc/rfc8176) · [OpenID Connect Core 1.0 (`auth_time`, `acr`, `amr`, `max_age`)](https://openid.net/specs/openid-connect-core-1_0.html) · [OWASP: *Multifactor Authentication Cheat Sheet*](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html) · [pyotp](https://pyauth.github.io/pyotp/) · [py_webauthn](https://github.com/duo-labs/py_webauthn) · [segno](https://segno.readthedocs.io/) · [cryptography: Fernet](https://cryptography.io/en/latest/fernet/) · [Chrome DevTools: WebAuthn](https://developer.chrome.com/docs/devtools/webauthn) · [SimpleWebAuthn](https://simplewebauthn.dev/) · [django-allauth: MFA](https://docs.allauth.org/en/latest/mfa/index.html)
>
> **Versiones (comprobadas en octubre de 2026):** pyotp 2.10.0, webauthn (py_webauthn) 3.0.1, segno 1.6.6, cryptography 50.0.2 (ya estaba: la usa joserfc), django-oauth-toolkit 3.4.1 y simplejwt 5.5.1 (los del proyecto), Django 6.1, DRF 3.18, Angular 22 y Playwright con Chromium. Para comparar: @simplewebauthn/browser 14.0.0 y django-allauth 65.20.1.

---

> **El módulo 92 se lee en tres partes:** **92a** (los factores, las decisiones, el dominio y la aplicación) · 92b (los *adapters*, la API y el *authorization server*) · 92c (Angular, los tests, Playwright, el despliegue y el cierre de la serie). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «92a §6» lleva a su parte.


## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: qué protege cada pieza, por qué un código de seis cifras es seguro solo si no se puede probar un millón de veces, y por qué una *passkey* no se puede "teclear" en una web falsa.

### El problema, con un ejemplo que ya conoces

La contraseña de Ana aparece en una filtración de otra web en la que usaba la misma. Con el Gastos del módulo 91, quien la tenga entra en su cuenta: ve sus movimientos, invita a quien quiera a su hogar y, si quiere, cambia la contraseña y la deja fuera. Añadir "un código del móvil" parece la solución, pero hecho a medias falla en cinco sitios:

1. **El código se pide en una puerta y en otra no.** La SPA lo pide tras la contraseña, pero la vuelta de Google abre la sesión sin él, o las páginas del *authorization server* del módulo 90 siguen dando acceso a `gastos-cli` con la contraseña sola. Un segundo factor que se puede saltar no es un segundo factor.
2. **El código se puede probar a ciegas.** Seis cifras son un millón de combinaciones; con la tolerancia de reloj habitual, tres de ellas valen en cada momento. Sin un límite, un *script* acierta en horas. Y si el mismo código vale dos veces en sus 30 segundos, quien lo vea por encima del hombro (o lo capture una web de *phishing*) lo reutiliza.
3. **El secreto del TOTP está en claro en la base de datos.** No se puede guardar con *hash*, como una contraseña: Gastos lo necesita para calcular el código. Una copia de seguridad filtrada sería, además, el segundo factor de todas las cuentas.
4. **Una vez dentro, todo vale para siempre.** Quien se encuentra el portátil de Ana con la sesión abierta puede desactivar el MFA, añadir su propia *passkey* o borrar el hogar sin demostrar nada. Y Ana no tiene forma de ver ni de cerrar esa sesión desde el móvil.
5. **El código del móvil también se puede "pescar".** Una web falsa que imita a Gastos pide la contraseña **y** el código, y los reenvía a Gastos en el momento. TOTP no lo impide: el código no sabe en qué web se ha escrito.

Lo que resuelve cada cosa, en este módulo: **un único sitio** que decide si hace falta el segundo factor (`IniciarSesionUseCase`, de nuevo); el **bloqueo** por login pendiente y por cuenta, y aceptar cada código **una vez**; el secreto **cifrado** con una clave que no está en la base de datos; el ***step-up*** para las acciones sensibles y las **sesiones** que se pueden ver y cerrar; y las ***passkeys***, que el navegador solo firma para el dominio de Gastos.

### La idea en una imagen

![Las cuatro puertas de Gastos (contraseña en la SPA, proveedor en la SPA, contraseña en el authorization server, proveedor en el authorization server) más la passkey llegan a IniciarSesionUseCase. Si la cuenta tiene MFA y el primer factor no basta, sale un login pendiente (cookie HttpOnly o sesión de Django) que se completa con TOTP, un código de recuperación o una passkey; si no, se abre la sesión, con su sid, sus factores y su auth_time](img/92-puertas.svg)

- **Primer factor y segundo factor.** La contraseña o un proveedor (Google, GitHub, Apple) dicen *quién dice ser*; el segundo factor, que además *tiene* algo: el móvil con la app (TOTP), una *passkey* o un código de recuperación impreso.
- **Una *passkey* sola son dos factores**: algo que tienes (el dispositivo con la clave privada) y algo que eres o sabes (la huella, la cara o el PIN que la desbloquea). Por eso entra sin contraseña y sin segundo paso.
- **El *login* pendiente no es una sesión.** Entre el primer factor y el segundo hay cinco minutos, cinco intentos y una clave en una *cookie* `HttpOnly`. No da acceso a nada.
- **La sesión tiene nombre (`sid`)**, guarda **con qué factores** se abrió y **cuándo** se autenticó por última vez. Con eso se decide el *step-up*, se rellenan `amr`, `acr` y `auth_time` del ID token, y se puede cerrar desde otro dispositivo.

Es **la caja fuerte de un banco**. La llave (la contraseña) no basta: hace falta también la combinación que cambia cada minuto (el TOTP) o la huella del titular (la *passkey*). Al que prueba combinaciones, la caja se bloquea un rato, cada vez más. Y para sacar algo de valor (las acciones sensibles), aunque ya estés en la sala, el empleado te pide que vuelvas a identificarte si hace rato que entraste.

| | Contraseña sola (módulo 91) | Contraseña + TOTP | *Passkey* |
|---|---|---|---|
| Qué se demuestra | Algo que sabes | Algo que sabes + algo que tienes | Algo que tienes + algo que eres/sabes, en un gesto |
| Si se filtra la base de datos | *Hashes* (lentos de romper) | *Hashes* + secretos **cifrados** (sin la clave, no sirven) | Claves **públicas**: no sirven para entrar |
| Contra una web falsa (*phishing*) | Nada | Poco: el código se reenvía en el momento | **Inmune**: el navegador solo firma para el dominio de Gastos |
| Qué teclea la persona | La contraseña | La contraseña y 6 cifras | Nada (huella, cara o PIN) |

### Pruébalo: un código TOTP, lo que hace la librería y lo que falta

Un archivo, sin servidor ni red. Un secreto, un código, y tres preguntas: ¿cuánto tiempo vale?, ¿cuántas veces?, ¿y cuánto tarda alguien en adivinarlo?

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/92-mfa/` (la crea el primer comando), fuera de Gastos. Crea ahí `mfa_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala pyotp solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/92-mfa && cd ~/cursos/labs/92-mfa
# crea mfa_lab.py con el código de abajo
uv run --with "pyotp==2.10.0" python mfa_lab.py
```

```python
# mfa_lab.py
"""Un código TOTP: lo que hace la librería, lo que tiene que añadir Gastos y por qué hace falta frenar a quien prueba."""

from datetime import UTC, datetime, timedelta

import pyotp

app = pyotp.TOTP(pyotp.random_base32())  # el secreto que comparten el móvil (la app) y Gastos
ahora = datetime(2026, 10, 23, 10, 0, 10, tzinfo=UTC)
codigo = app.at(ahora)

# 1. pyotp.verify con ±1 paso: dice sí o no… y no recuerda nada
print("verify, ahora:          ", app.verify(codigo, for_time=ahora, valid_window=1))
print("verify, 5 s después:    ", app.verify(codigo, for_time=ahora + timedelta(seconds=5), valid_window=1))
print("verify, 50 s después:   ", app.verify(codigo, for_time=ahora + timedelta(seconds=50), valid_window=1))

# 2. Gastos: qué paso ha valido, y ninguno igual o anterior otra vez
ultimo_paso = None


def aceptar(codigo: str, momento: datetime) -> bool:
    global ultimo_paso
    actual = app.timecode(momento)
    paso = next((p for p in (actual - 1, actual, actual + 1) if app.generate_otp(p) == codigo), None)
    if paso is None or (ultimo_paso is not None and paso <= ultimo_paso):
        return False
    ultimo_paso = paso
    return True


print("Gastos, ahora:          ", aceptar(codigo, ahora))
print("Gastos, 5 s después:    ", aceptar(codigo, ahora + timedelta(seconds=5)))
print("Gastos, el siguiente:   ", aceptar(app.at(ahora + timedelta(seconds=30)), ahora + timedelta(seconds=31)))

# 3. A ciegas: 3 códigos válidos (±1 paso) de 1.000.000. ¿Cuántos intentos en un día, y con qué probabilidad de acertar?
def acierto(intentos: int) -> str:
    return f"{intentos:>9,} intentos → {1 - (1 - 3 / 1_000_000) ** intentos:.4%}".replace(",", ".")


print("sin límite (10/s):      ", acierto(10 * 86_400))
segundos, fallos = 0, 0  # el bloqueo de Gastos: cada 5 fallos seguidos, una espera (1, 2, 4… minutos, hasta 1 h)
while segundos < 86_400:
    fallos += 1
    if fallos % 5 == 0:
        segundos += min(60 * 2 ** (fallos // 5 - 1), 3600)
print("solo con las esperas:   ", acierto(fallos))
print("con el techo (100):     ", acierto(min(fallos, 100)))  # el fallo 100 bloquea hasta recuperar la cuenta (§8)
```

```text
verify, ahora:           True
verify, 5 s después:     True
verify, 50 s después:    False
Gastos, ahora:           True
Gastos, 5 s después:     False
Gastos, el siguiente:    True
sin límite (10/s):         864.000 intentos → 92.5130%
solo con las esperas:          145 intentos → 0.0435%
con el techo (100):            100 intentos → 0.0300%
```

Lo que tienes que ver:

- **`verify` dice sí o no y no recuerda nada.** El mismo código vale a los 5 segundos, y con `valid_window=1` sigue valiendo hasta que acaba el paso siguiente: entre 30 y 60 segundos más. El RFC 6238 (§5.2) pide no aceptar un código ya usado; eso lo tiene que hacer Gastos, guardando **qué paso** de 30 segundos ha valido y rechazando ese y los anteriores. Por eso Gastos no usa `verify` sino `generate_otp` paso a paso (92b §14.1).
- **El siguiente código sí vale**: rechazar el repetido no deja fuera a nadie; basta esperar al siguiente.
- **Seis cifras no son seguras por sí mismas.** Con ±1 paso, en cada momento valen 3 de 1.000.000 códigos. A 10 intentos por segundo, en un día se acierta con un 92 % de probabilidad. Con el bloqueo de Gastos (cada 5 fallos seguidos, una espera de 1, 2, 4… minutos, hasta una hora), en un día cabrían 145 intentos (un 0,04 %), pero el fallo 100 bloquea el segundo factor hasta que la persona recupere la cuenta: 100 intentos, un 0,03 %, y no al día sino en total. Lo que protege es **el límite**, no el código.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **`IniciarSesionUseCase` decide el segundo factor** | Las cuatro puertas y la *passkey* pasan por el mismo sitio | Una puerta (la vuelta de Google, el *login* del *authorization server*) se salta el MFA |
| **El *login* pendiente** (cookie `HttpOnly`, 5 min, 5 intentos, un solo uso) | Entre el primer y el segundo factor no hay sesión, y no se puede probar sin fin | Un "*token* de MFA" en el cuerpo o en la URL que acaba en un *log*; intentos ilimitados |
| **Un código TOTP vale una vez** (`ultimo_paso`) | Un código visto u oído no sirve después | Quien lo mira por encima del hombro (o lo captura) entra en los siguientes 60 s |
| **±1 paso, no más** | Tolerancia al reloj del móvil sin abrir la puerta | Con ±3 pasos, 7 códigos válidos a la vez: más del doble de fácil de adivinar |
| **Bloqueo progresivo por cuenta, con techo** | Probar códigos cuesta horas, aunque se empiece otro *login*; a los 100 fallos, solo recuperando la cuenta | Un *script* acierta en un día; sin techo, un atacante paciente tiene un 12 % de acertar en un año (§8) |
| **El secreto cifrado** (`MFA_CLAVES`, rotable) | Una copia de la base de datos no da los segundos factores | La filtración de un *backup* entrega el MFA de todas las cuentas |
| **Códigos de recuperación con *hash*, de un solo uso** | Perder el móvil no es perder la cuenta, y robar la BD no da los códigos | Cuentas perdidas para siempre, o códigos que valen mil veces |
| ***Passkeys*** (WebAuthn): origen, `rp_id`, reto de un solo uso, contador | Una firma que solo vale para Gastos, para este reto y de esta clave | *Phishing*, respuestas repetidas, autenticadores clonados sin detectar |
| **Verificación del usuario (UV) al entrar sin contraseña y en el *step-up*** | La *passkey* sola es multifactor solo si se desbloqueó con huella o PIN | Quien coge el móvil desbloqueado entra sin más; quien coge el portátil con la sesión abierta y la llave puesta, la toca y cambia la contraseña |
| ***Step-up*** (RFC 9470) | Las acciones sensibles exigen haberse autenticado hace poco | Una sesión olvidada abierta desactiva el MFA o añade la *passkey* del atacante |
| **Sesiones con `sid`** y su *refresh* vigente | Ver desde dónde se ha entrado, cerrar una o todas las demás, y detectar un *refresh* copiado | Una sesión robada dura lo que dure su *refresh*: semanas |
| **Aviso de dispositivo nuevo** | Ana se entera de que alguien ha entrado | El primer aviso es el hogar vacío |
| **`amr`, `acr` y `auth_time` en el ID token** | Una aplicación cliente sabe cómo y cuándo se autenticó la persona | Un cliente que exige MFA no tiene forma de comprobarlo |

### Dónde lo verás en Gastos

- **`backend/usuarios/domain/`**: las reglas en sus `vo/`, `bo/` y `services/` (cuándo hace falta el segundo factor, un código una vez, el bloqueo, `amr` y `acr`). §12.
- **`backend/usuarios/application/`**: un paquete por *use case* (`iniciar_sesion_use_case/`, `completar_segundo_factor_use_case/`, `reautenticar_use_case/`, `empezar_totp_use_case/`, `registrar_passkey_use_case/`…) y en `shared/` lo que comparten (abrir la sesión, comprobar un factor). §13.
- **`backend/usuarios/infrastructure/mfa/`** (pyotp, segno, py_webauthn), **`database/`** (el cifrado, los códigos, las sesiones) y **`api/authentication/`**, **`api/permissions/`** (lo que usan las demás apps: la autenticación con sesión y el *step-up*). 92b §14-92b §15.
- **`backend/oauth/`**: el segundo factor en las páginas del *authorization server* y `amr`/`acr`/`auth_time` en su ID token. 92b §16.
- **`frontend/src/app/core/auth/`** (`passkeys.ts`, `reautenticacion.ts` y su diálogo, el *login* en dos pasos de `AuthStore`) y **`features/`** (la *page* del segundo paso en `auth/`; «Seguridad» y «Sesiones» en `cuenta/`, con su `CuentaApi`). 92c §19.
- **Los tests** de cada defensa, la contraprueba que las quita una a una (92c §20) y un **E2E** con el autenticador virtual de Chromium (92c §21).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Si la cuenta tiene MFA, ¿por qué no basta con pedir el código en la pantalla de <i>login</i> de la SPA?</summary>

Porque la SPA no es la única puerta. Se entra también volviendo de Google, GitHub o Apple (módulo 91) y por las páginas del *authorization server* (módulo 90), con contraseña o con proveedor. Si cada puerta abre su sesión por su cuenta, basta con olvidar una. En Gastos todas llaman a `IniciarSesionUseCase`, que decide: con MFA activo y un primer factor que no basta, devuelve un *login* pendiente en vez de la sesión. Un test recorre las cuatro puertas con el primer factor solo y comprueba que ninguna abre sesión (92c §20).
</details>

<details>
<summary>2. ¿Por qué el secreto TOTP se cifra y la contraseña se guarda con <i>hash</i>?</summary>

Porque para comprobar una contraseña basta con calcular su *hash* y compararlo, pero para comprobar un código TOTP hay que **calcularlo**, y para eso hace falta el secreto en claro. Lo que se puede hacer es cifrarlo con una clave que **no** está en la base de datos (`MFA_CLAVES`, en el entorno): quien se lleve una copia de la base de datos no tiene los secretos. Los códigos de recuperación sí se guardan con *hash*: solo hay que compararlos.
</details>

<details>
<summary>3. ¿Por qué una <i>passkey</i> resiste el <i>phishing</i> y un código TOTP no?</summary>

Porque el código TOTP no sabe dónde se escribe: la web falsa lo pide y lo reenvía a Gastos en el momento. Con una *passkey*, quien firma es el navegador junto al autenticador, y la firma incluye **el origen** de la página (`clientDataJSON`) y el *hash* del dominio para el que se creó la clave (`rp_id`). En `gastos-falso.com`, el navegador ni siquiera ofrece la *passkey* de `gastos.tudominio.com`; y si una web reenviara una respuesta, Gastos vería un origen que no es el suyo.
</details>

<details>
<summary>4. Ana entró hace dos horas. Pulsa «Desactivar la verificación en dos pasos». ¿Qué pasa?</summary>

La API responde **401** con el reto del RFC 9470 (`WWW-Authenticate: Bearer error="insufficient_user_authentication", max_age="300"`): esta acción exige una autenticación de hace menos de cinco minutos. El *interceptor* de la SPA lo reconoce, abre «Confirma que eres tú» (con MFA, el código de la app o una *passkey*), y al confirmarlo **repite la petición**. El *backend* ha apuntado la nueva autenticación en la sesión, así que el mismo *access token* ya vale. Ana solo ha visto un diálogo.
</details>

> **Ahora sí, el detalle.** La teoría: factores, niveles y lo que dice NIST (*National Institute of Standards and Technology*, §1), TOTP (§2), WebAuthn y las *passkeys* (§3), el *login* en dos pasos y las puertas (§4), `amr` y `acr` (§5), el *step-up* (§6), las sesiones (§7), frenar a quien prueba (§8), escribirlo o usar una librería (§9) y lo que decidimos (§10). Luego el código: las dependencias (§11), el dominio (§12), la aplicación (§13), los *adapters* (92b §14), la API (92b §15), el *authorization server* (92b §16), una ejecución real (92b §17), import-linter (92b §18), Angular (92c §19), los tests y la contraprueba (92c §20), el E2E (92c §21) y el despliegue (92c §22). Después, el resultado, los errores típicos, los ejercicios y las preguntas de entrevista del módulo; y, para cerrar la serie, el sistema de autenticación entero (92c §23) con su batería de preguntas.

---

## 1. Factores, niveles y lo que dice NIST

Un **factor** es una forma de demostrar quién eres, y se clasifican en tres tipos: **algo que sabes** (una contraseña, un PIN), **algo que tienes** (el móvil con su app, una llave USB, una *passkey* en el dispositivo) y **algo que eres** (la huella, la cara). La **autenticación multifactor** (MFA) combina factores **de tipos distintos**: dos contraseñas son un solo factor dos veces. La idea es que un atacante tenga que conseguir dos cosas de naturaleza distinta: robar una contraseña en una filtración es fácil; robarla **y** tener el móvil de Ana, no.

La referencia más citada es la guía del NIST, **SP 800-63B**, cuya cuarta revisión (**800-63B-4**) es final desde julio de 2025. Define tres **niveles de garantía** (*Authenticator Assurance Levels*, AAL):

| Nivel | Qué exige | En Gastos |
|---|---|---|
| **AAL1** | Un factor (la contraseña sola vale) | Una cuenta sin MFA |
| **AAL2** | Dos factores distintos (o un autenticador multifactor, como una *passkey* con verificación del usuario). El verificador **debe ofrecer** una opción resistente al *phishing* | Contraseña o proveedor + TOTP; *passkey* sola; la opción resistente al *phishing*: las *passkeys* |
| **AAL3** | Un autenticador **resistente al *phishing*** y con la clave **no exportable** (*hardware*) | No: las *passkeys* sincronizadas valen para AAL2, no para AAL3 (la clave sale del dispositivo, cifrada, hacia la nube) |

Lo que importa para este módulo de la 800-63B-4:

- **Un código OTP (*One-Time Password*) no es resistente al *phishing*.** Una web falsa lo pide y lo reenvía. WebAuthn sí lo es, porque la firma va **ligada al origen** (§3).
- **Un OTP se acepta una sola vez** dentro de su ventana de validez (lo mismo que dice el RFC 6238 §5.2).
- **Límite de intentos**: como mucho **100 fallos seguidos** en una cuenta; recomienda frenar antes con esperas crecientes y, al llegar al límite, que la persona tenga que recuperar la cuenta. Gastos hace las dos cosas (§8).
- **SMS** (la red telefónica, PSTN) es un autenticador **restringido**: se permite con avisos y alternativas, por el *SIM swapping* y la interceptación. **El email no** se admite como canal fuera de banda para autenticar. Gastos no usa ninguno de los dos como segundo factor; el email solo **avisa** (§7.4).
- **Las *passkeys* sincronizadas** (*syncable authenticators*) se admiten en AAL2 con condiciones (la clave sincronizada cifrada, el acceso a la cuenta de sincronización protegido con MFA). Es lo que hace iCloud Keychain o el gestor de contraseñas de Google.
- **La reautenticación**: en AAL2, como mucho cada 24 horas de sesión o tras 1 hora de inactividad; en AAL3, 12 horas y 15 minutos. Es sobre la sesión entera. El *step-up* de Gastos (§6) es otra cosa, más estricta y solo para acciones concretas.

> **Cuidado con "el proveedor ya hace MFA".** Si Ana entra con Google y su cuenta de Google tiene verificación en dos pasos, ¿cuenta como segundo factor en Gastos? Google no lo dice en el ID token (no da `amr`), Apple tampoco, y en Microsoft Entra lo controla el administrador de cada *tenant*. Gastos no puede comprobarlo, así que **no cuenta**: si Ana activa el MFA en Gastos, se lo pide también al volver de Google (§4.3). Y por lo mismo, **la contraseña y el proveedor no son dos factores**: entrar con Google y confirmar con la contraseña de Gastos (o al revés) es "algo que sabes" dos veces, la contraseña de Google y la de Gastos.

---

## 2. TOTP: la app de autenticación

### 2.1 Cómo funciona

**HOTP** (RFC 4226, 2005) calcula un código a partir de un secreto compartido y un **contador**: `HMAC-SHA1(secreto, contador)`, recortado a 6 cifras. **TOTP** (RFC 6238, 2011) sustituye el contador por **el tiempo**: el paso actual es `⌊unix_time / 30⌋`. El móvil y Gastos comparten el secreto y el reloj, y ninguno manda nada al otro: los dos calculan el mismo código.

![TOTP: cinco pasos de 30 segundos con sus códigos; la ventana aceptada es p−1, p y p+1. Ana entra con el código del paso p y Gastos guarda ultimo_paso = p; el mismo código otra vez se rechaza, el del paso anterior también (aún está dentro de la ventana) y el del paso siguiente vale](img/92-totp.svg)

- **El secreto**: 160 bits aleatorios (lo que recomienda el RFC 4226), en **base32** (RFC 4648) para poder escribirlo a mano. `pyotp.random_base32()` da 32 caracteres.
- **El alta**: una URI `otpauth://totp/Gastos:ana@example.com?secret=…&issuer=Gastos` (el formato de Google Authenticator, que entienden todas las apps), en un **código QR** (*Quick Response*). Gastos lo genera en el servidor con segno y lo manda como un SVG en una *data URI*: la SPA lo pinta en un `<img>` sin otra librería (el secreto ya llega a la SPA de todas formas, para quien no pueda escanear).
- **La confirmación**: el MFA no se activa al enseñar el QR, sino cuando la persona escribe **un primer código bueno**. Si escaneó mal, o su app no funciona, no se queda fuera de su cuenta.
- **La tolerancia**: ±1 paso (±30 segundos). El reloj del móvil puede ir algo desviado y teclear lleva unos segundos. Cada paso más de ventana es un código más que vale a la vez para quien prueba a ciegas.
- **Un código, una vez**: Gastos guarda el **paso** del último código aceptado y rechaza ese y los anteriores. Por eso no le sirve `pyotp.TOTP.verify()`, que solo dice sí o no: necesita saber **qué paso** ha valido (92b §14.1).
- **En tiempo constante**: la comparación del código usa `hmac.compare_digest`, para no dar pistas por lo que tarda en responder.

### 2.2 El secreto, cifrado en reposo

Un TOTP es un **secreto compartido**: Gastos necesita el secreto **en claro** para calcular el código que espera. No se puede guardar con *hash*. Lo que se hace es **cifrarlo** con una clave que **no está en la base de datos**:

- **Fernet** (de la librería `cryptography`): AES-128-CBC más HMAC-SHA256; el *token* lleva delante, en claro pero cubiertos por el HMAC, la versión y el momento en que se cifró (se pueden leer sin la clave, no se pueden cambiar). Es cifrado autenticado: un texto manipulado no se descifra.
- **La clave**, en `MFA_CLAVES` (del entorno: en staging y producción, cifrada con SOPS como el resto de secretos del módulo 86). `manage.py generar_clave_mfa` crea una.
- **Rotarla**: `MultiFernet` acepta **varias** claves, cifra con la primera y descifra con cualquiera. Rotar es poner una nueva delante, desplegar, ejecutar `manage.py rotar_clave_mfa` (que vuelve a cifrar todos los secretos con la nueva) y, en el siguiente despliegue, quitar la vieja. Sin tiempo de parada y sin que nadie tenga que volver a escanear el QR.

> **Por qué no `SECRET_KEY`.** Es tentador derivar la clave de la `SECRET_KEY` de Django. Pero la `SECRET_KEY` firma sesiones, enlaces de recuperación y todo lo que pasa por `django.core.signing`, y se rota por motivos que no tienen nada que ver. Para las firmas, Django rota sin cortar nada con `SECRET_KEY_FALLBACKS` (la clave vieja sigue valiendo para comprobar mientras está en la lista); para un cifrado no hay nada equivalente: los secretos TOTP cifrados con una clave derivada de la vieja habría que volver a cifrarlos a mano, y si se olvida, todas las cuentas con MFA se quedan fuera. Una clave por propósito, con su propia rotación (`MultiFernet`).

### 2.3 Los códigos de recuperación

Si Ana pierde el móvil, necesita otra forma de demostrar que es ella. Al activar el MFA, Gastos le da **diez códigos de un solo uso** para imprimir o guardar en su gestor de contraseñas, y **se enseñan una sola vez**: en la base de datos se guardan con *hash*.

- **El formato**: 16 caracteres de un alfabeto sin los que se confunden (sin 0/O, 1/I/L, U/V), en grupos de cuatro: `K7QX-M2HD-9RWT-ZPA4`. Se aceptan en minúsculas, con o sin guiones o espacios.
- ***Selector* y verificador**: los 4 primeros caracteres localizan la fila; los 12 siguientes se comprueban con PBKDF2. Sin el selector, para comprobar un código habría que calcular el *hash* contra los diez códigos guardados (diez derivaciones lentas por intento). Es el patrón de los *tokens* de "recuérdame" de toda la vida.
- **100.000 iteraciones de PBKDF2**, no el millón largo que usa Django para las contraseñas: un verificador de 12 caracteres de un alfabeto de 29 tiene unos 58 bits de azar, que no se rompen por fuerza bruta aunque se filtre el *hash*. Las iteraciones de una contraseña están pensadas para contraseñas humanas, que son previsibles.
- **Un solo uso, también con dos peticiones a la vez**: el código se marca como usado con un `UPDATE … WHERE usado IS NULL` y solo vale si ha cambiado exactamente una fila.
- **Generar códigos nuevos invalida los anteriores** (el ejercicio 2 lo ofrece en «Seguridad»).
- **Usar uno avisa por email**, con cuántos quedan (`codigo_de_recuperacion_usado`): quien lo usa ha perdido el móvil o tiene la contraseña y la hoja de los códigos, y en el segundo caso Ana tiene que enterarse (es lo que recomienda la *cheat sheet* de MFA de OWASP).
- **El recorrido de quien ha perdido el móvil**:
  1. Entra con la contraseña y un código de recuperación.
  2. En «Seguridad», **en los cinco primeros minutos**, desactiva la verificación en dos pasos. Es una acción sensible (§6), pero la sesión acaba de autenticarse y en ese rato no se pide el *step-up*.
  3. La vuelve a activar con el móvil nuevo.

  Pasado ese rato, el *step-up* pide el código de la app (que ya no tiene) o una *passkey*. **Un código de recuperación no vale ahí**: `ReautenticarUseCase` solo admite TOTP o *passkey* con el MFA activo (§6.3), porque los códigos de recuperación son para volver a entrar, no para confirmar acciones. Sin *passkey*, la salida es cerrar sesión y entrar otra vez con otro código: hay otros cinco minutos. El email del aviso lo explica.

---

## 3. WebAuthn y las *passkeys*

### 3.1 Qué es una *passkey*

**WebAuthn** (W3C; la especificación de navegador de **FIDO2**, junto con CTAP, el protocolo entre el navegador y el autenticador) permite que una web registre un **par de claves** en un **autenticador**: el chip seguro del móvil o del portátil, una llave USB o NFC, o un gestor de contraseñas. La web guarda la **clave pública**; la privada no sale del autenticador. Para entrar, la web manda un **reto** aleatorio, el autenticador lo firma con la clave privada y la web comprueba la firma con la pública.

Una ***passkey*** es una credencial WebAuthn **descubrible** (*discoverable credential*, antes *resident key*: el autenticador la guarda junto con a qué cuenta pertenece, así que se puede entrar sin escribir el email), normalmente **con verificación del usuario** (la huella, la cara o el PIN del dispositivo) y, muy a menudo, **sincronizada** entre los dispositivos de la persona (iCloud Keychain, el gestor de contraseñas de Google, 1Password, Bitwarden…).

![Entrar con una passkey: la SPA pide un reto a Gastos (challenge de un uso, rpId, userVerification); el navegador pide al autenticador una firma para el rpId del origen; el autenticador pide huella, cara o PIN y firma authData más el hash de clientData; la SPA manda la respuesta con toJSON(); Gastos comprueba reto, origen, hash del rpId, UV, la firma con la clave pública, que el signCount sube y quién es su dueña, y abre una sesión con amr hwk o swk, user y mfa](img/92-webauthn.svg)

### 3.2 Las dos ceremonias

**Registro** (`navigator.credentials.create()`), desde «Seguridad», con la sesión abierta:

1. Gastos genera las opciones: el **reto** (aleatorio, de un solo uso), el **`rp`** (el nombre y el **`rp_id`**, el dominio al que quedará atada), el **`user`** (un identificador aleatorio de 32 bytes, el *user handle*, nunca el email ni el id de la base de datos; y el nombre que verá la persona en su lista de *passkeys*), los algoritmos aceptados y las credenciales que ya tiene (`excludeCredentials`, para no registrar dos veces el mismo autenticador).
2. El navegador comprueba que el `rp_id` es el dominio de la página (o un sufijo suyo), y el autenticador crea el par de claves tras pedir la huella o el PIN.
3. La respuesta lleva `clientDataJSON` (el tipo, el reto y **el origen, escrito por el navegador**), `attestationObject` (los `authenticatorData` con el *hash* del `rp_id`, los *flags*, el contador y la clave pública) y los transportes.
4. Gastos comprueba el reto, el origen, el *hash* del `rp_id` y los *flags*, y guarda la clave pública, el id de la credencial, el contador y si está sincronizada.

**Autenticación** (`navigator.credentials.get()`): un reto nuevo; el autenticador firma `authenticatorData ‖ SHA-256(clientDataJSON)`; Gastos comprueba el reto, el origen, el *hash* del `rp_id`, los *flags*, **la firma con la clave pública guardada** y **el contador**.

Los *flags* de `authenticatorData` que importan:

| *Flag* | Qué dice | Qué hace Gastos |
|---|---|---|
| **UP** (*user present*) | Alguien tocó o confirmó | Siempre exigido (lo comprueba la librería) |
| **UV** (*user verified*) | Con huella, cara o PIN | **Exigido al registrar, al entrar sin contraseña y en el *step-up***: en los tres, la *passkey* es lo único que se comprueba. Como segundo factor (tras la contraseña), "preferido" |
| **BE** (*backup eligible*) | La credencial **puede** sincronizarse | — |
| **BS** (*backup state*) | **Está** sincronizada (en la nube) | Se guarda: en el `amr`, `swk` (*software key*) en vez de `hwk` (*hardware key*), y la lista de *passkeys* lo enseña. Ojo: sin *attestation* (§3.8) Gastos no sabe si la clave está de verdad en un chip; `hwk` significa "no sincronizada", no "certificada" (un gestor de contraseñas local sin sincronizar también da BS=0) |

### 3.3 El contador (`signCount`)

Un autenticador puede llevar un contador que sube con cada firma. Si una firma llega con un contador **menor o igual** al guardado, puede que haya **dos copias** de la clave (un autenticador clonado): py_webauthn la rechaza. Pero **solo si le das el contador guardado** (`credential_current_sign_count`): con 0 siempre, la comprobación no hace nada. Las *passkeys* sincronizadas (iCloud, Google) mandan **siempre 0**, porque varios dispositivos comparten la clave y no podrían llevar un contador común; con 0 guardado y 0 recibido, la especificación dice que no se compruebe. Gastos guarda lo que llega y lo pasa siempre: la defensa funciona con las llaves de *hardware* y no estorba con las sincronizadas.

### 3.4 Por qué resiste el *phishing*

El origen de `clientDataJSON` lo escribe **el navegador**, no la página, y el autenticador firma el *hash* del `rp_id`. En `gastos-falso.com`, el navegador no ofrece la *passkey* de `gastos.tudominio.com` (otro `rp_id`); y aunque una web consiguiera una firma, diría `origin: "https://gastos-falso.com"` y Gastos la rechazaría. No hay nada que teclear ni que reenviar. Es la diferencia fundamental con un código TOTP (§1).

### 3.5 *Passkeys* como segundo factor y sin contraseña

Gastos usa las *passkeys* de las dos formas:

- **Segundo factor** tras la contraseña o un proveedor, en las cuentas con el MFA activo (un TOTP confirmado, §4.3): las opciones llevan `allowCredentials` con **las *passkeys* de esa cuenta** (y solo esas: la *passkey* de otra persona no sirve aunque la firma sea buena).
- **Sin contraseña** (*passwordless*): sin `allowCredentials` (todavía no se sabe quién es), con la verificación del usuario **obligatoria**. El autenticador ofrece las *passkeys* que tenga para el `rp_id`, y la respuesta lleva el ***user handle***: Gastos busca la *passkey* por su id y comprueba que el *user handle* es el de su dueña. Como la *passkey* ya son dos factores, **no hay segundo paso**.

El ***conditional UI*** (*conditional mediation*) es el autorrelleno: la SPA llama a `navigator.credentials.get({ mediation: 'conditional' })` al cargar el *login*, y el navegador ofrece las *passkeys* de Gastos en el desplegable del campo email (que lleva `autocomplete="username webauthn"`), junto a las contraseñas guardadas. Sin botones ni ventanas: la promesa espera hasta que la persona elige una. Lo admiten Chrome 108+, Safari 16.1+ y Firefox 122+ (passkeys.dev, octubre de 2026); la SPA lo pregunta con `PublicKeyCredential.isConditionalMediationAvailable()` y, si no, queda el botón «Entrar con una passkey».

Dónde se pueden usar *passkeys* sincronizadas hoy, según passkeys.dev: iOS 16+, macOS 13+, Android 9+ y ChromeOS 129+; en Windows, Windows Hello guarda *passkeys* locales (la sincronización propia de la plataforma figura como "planificada"), y el gestor de Chrome y los de terceros las sincronizan también allí. Los gestores de terceros pueden guardar *passkeys* en iOS 17+ y Android 14+. Y desde cualquier dispositivo se puede usar la del móvil con un QR (el transporte `hybrid`).

### 3.6 El `rp_id` y el origen, por entorno (y las *previews* de Vercel)

Una *passkey* queda atada a su `rp_id` **para siempre**: si cambias de dominio, las *passkeys* registradas dejan de servir. En Gastos, el `rp_id` es el **host de `FRONTEND_URL`** (`WEBAUTHN_RP_ID` permite fijar otro, por ejemplo el dominio padre para compartirlas entre subdominios) y el origen esperado es el de `FRONTEND_URL`. La SPA y la API están en el mismo origen (Vercel reenvía `/api` a Django, módulo 86), así que las ceremonias se hacen desde ese origen.

| Entorno | `rp_id` | Notas |
|---|---|---|
| Local | `localhost` | Los navegadores tratan `http://localhost` como origen seguro: WebAuthn funciona sin HTTPS |
| Staging | `staging.gastos.tudominio.com` | Sus *passkeys* no valen en producción, ni al revés: son entornos distintos |
| Producción | `gastos.tudominio.com` | |
| *Previews* de Vercel | — | **No se ofrecen** |

Las *previews* tienen una URL nueva en cada *pull request* (`gastos-git-rama-equipo.vercel.app`). El `rp_id` no puede ser `vercel.app`, porque está en la *Public Suffix List* (sería como registrar *passkeys* para `.com`), y cada *preview* es un dominio registrable distinto. WebAuthn tiene un mecanismo para usar una *passkey* en varios orígenes, las ***Related Origin Requests*** (el `rp_id` publica en `/.well-known/webauthn` la lista de orígenes relacionados), pero los navegadores admiten como mucho **cinco** etiquetas de dominio distintas en esa lista: no sirve para un número ilimitado de *previews*. Así que en las *previews* la SPA esconde las *passkeys* (con la misma comprobación que esconde el *social login* en el módulo 91 §6), y se prueban en local o en staging.

### 3.7 ¿La API nativa o @simplewebauthn/browser?

Las opciones de WebAuthn tienen campos binarios (`challenge`, `user.id`, los ids de las credenciales) que en JSON viajan en **base64url** y que la API del navegador quiere como `ArrayBuffer`. Hasta hace poco, convertirlos a mano era el motivo de usar una librería como **@simplewebauthn/browser** (14.0.0 en octubre de 2026), que lo hace y además normaliza errores.

WebAuthn nivel 3 añadió los métodos que hacen esa conversión: **`PublicKeyCredential.parseCreationOptionsFromJSON()`**, **`parseRequestOptionsFromJSON()`** y **`credential.toJSON()`**, y son **Baseline desde 2025** (Chrome, Edge, Firefox y Safari). py_webauthn genera las opciones en ese mismo JSON de la especificación. Gastos usa **la API nativa**:

- Ni una dependencia más en el *bundle* para algo que el navegador ya hace.
- El código que se ve es WebAuthn, no la API de una librería: es lo que se aprende aquí.
- Un navegador sin esos métodos (muy antiguo) no ve las *passkeys*: el servicio pregunta `disponible()` y la SPA no las ofrece. La contraseña y el TOTP siguen funcionando.

Si tu público usa navegadores de antes de 2025 (un parque de equipos corporativos sin actualizar, por ejemplo), @simplewebauthn/browser es la opción sensata: hace lo mismo con *polyfills* y tiene una API casi idéntica (`startRegistration`, `startAuthentication`).

### 3.8 *Attestation*: no

Al registrar, la web puede pedir una ***attestation***: una prueba firmada por el fabricante de **qué modelo** de autenticador es. Sirve si tienes que restringir marcas (un banco que solo admite llaves certificadas). Gastos no restringe nada, y pedirla solo añade un aviso de privacidad al usuario y metadatos que validar (el FIDO (*Fast IDentity Online*) Metadata Service). Va sin ella (`attestation: "none"`, el valor por defecto de py_webauthn).

---

## 4. El *login* en dos pasos y las puertas

### 4.1 El *login* pendiente

Con MFA activo (la cuenta ha confirmado un TOTP: §4.3), la contraseña no abre la sesión: abre un ***login* pendiente**. Es lo mínimo para el segundo paso: de quién es, con qué primer factor entró, desde qué canal (la SPA o el *authorization server*), cuántos intentos lleva y adónde volver. Vive en Redis, cinco minutos, detrás de una **clave opaca** aleatoria:

- **En la SPA**, en una ***cookie* `mfa`**: `HttpOnly` (JavaScript no la lee), `SameSite=Strict`, `Secure` y con el *path* de la autenticación (`/api/v1/auth/`), como la del *refresh*. Nunca en el cuerpo ni en una URL: tras la vuelta de un proveedor, una URL acaba en el historial y en los *logs*.
- **En el *authorization server***, en su sesión de Django (`request.session`), que ya es una *cookie* `HttpOnly` limitada a `/api/oauth/`.

La respuesta del *login* dice qué falta y con qué se puede dar: `{"segundo_factor": ["totp", "passkey", "recuperacion"]}`. El *login* pendiente se **consume** al completarse (un solo uso), se **agota** a los cinco fallos (vuelta a la contraseña) y **es del canal donde empezó**: el de la SPA no completa un *login* del *authorization server*, ni al revés.

### 4.2 Las puertas

| Puerta | Primer factor | Dónde está el pendiente | Segundo paso |
|---|---|---|---|
| SPA, contraseña | `pwd` | *Cookie* `mfa` | `/login/segundo-factor` (TOTP, *passkey*, recuperación) |
| SPA, proveedor (vuelta del 91) | `fed` | *Cookie* `mfa` (la pone la vuelta) | La misma pantalla |
| *Authorization server*, contraseña | `pwd` | Sesión de Django | `/api/oauth/segundo-factor/` (TOTP, recuperación) |
| *Authorization server*, proveedor (ejercicio 3 del 91) | `fed` | Sesión de Django | La misma página |
| SPA, *passkey* | `hwk`/`swk` + `user` | — | Ninguno: la *passkey* ya son dos factores |

Las páginas del *authorization server* son HTML de Django **sin JavaScript** (módulo 90): no pueden hacer una ceremonia WebAuthn. Ahí el segundo paso es el TOTP o un código de recuperación, y con el MFA activo siempre hay un TOTP. La consecuencia: para autorizar `gastos-cli` hace falta la contraseña o un proveedor (y, con MFA, el código), aunque la persona tenga *passkeys*; y una cuenta que **solo** tenga *passkeys* no puede autorizarlo. Llevar WebAuthn a esa página es la ampliación natural (92c §23.3).

### 4.3 La política: qué basta y qué no

**«MFA activo» significa una cosa: la cuenta ha confirmado un TOTP** (`SegundoFactor.activo`, que se pone a `True` con el primer código bueno). Registrar una *passkey* no lo activa: la *passkey* añade una forma de entrar (sin contraseña) y, si el TOTP está activo, una alternativa al código en el segundo paso. **Una cuenta con contraseña y *passkey*, pero sin TOTP, sigue entrando con la contraseña sola**, en un factor: la *passkey* solo protege la puerta de la contraseña cuando hay un TOTP detrás.

| La cuenta tiene | Entra con la contraseña | Entra con la *passkey* | *Step-up* con |
|---|---|---|---|
| Contraseña | Sí, un factor | — | La contraseña |
| Contraseña + *passkey* (sin TOTP) | Sí, un factor | Sí, dos factores | La contraseña o la *passkey* |
| Contraseña + TOTP (+ *passkey*) | No basta: segundo paso (TOTP, *passkey* o código de recuperación) | Sí, dos factores | El TOTP o la *passkey* |

`exige_segundo_factor(primero, mfa_activo)` es la regla entera, en el dominio:

- **Sin MFA**, cualquier primer factor basta.
- **Con MFA**, la contraseña y un **proveedor** no bastan. El MFA del proveedor no cuenta (§1): Gastos no puede verlo.
- **Una *passkey*** basta siempre.

Y qué es una **sesión de dos factores** (`Autenticacion.multifactor`, lo que dicen `amr` y `acr` y lo que exige el *backoffice* en el ejercicio 1): uno de los **primeros** factores (contraseña o proveedor) **más** uno de los **segundos** (TOTP, código de recuperación o *passkey*), o una *passkey* sola (con la verificación del usuario que se exige al entrar sin contraseña). Contraseña + proveedor, no: ninguno de los dos es "algo que tienes".

Y otra regla, que viene del módulo 91: **siempre queda una forma de entrar**. Una *passkey* es una forma de entrar, así que una cuenta creada con Google puede quitar Google si tiene una *passkey*, y no puede borrar su última *passkey* si no le queda otra cosa.

---

## 5. Cómo se autenticó: `amr` y `acr`

Un ID token de OpenID Connect puede decir **cómo** se autenticó la persona:

- **`auth_time`**: **cuándo** (segundos *epoch*). No es cuándo se emitió el *token*, sino cuándo la persona demostró quién era por última vez.
- **`amr`** (*Authentication Methods References*, RFC 8176): **con qué**, una lista de valores registrados: `pwd` (contraseña), `otp` (un código de un solo uso), `hwk` y `swk` (una clave en *hardware* o en *software*: una *passkey* no sincronizada o sincronizada), `user` (*user presence*: alguien estaba delante y tocó o confirmó; es el *flag* UP de §3.2, que WebAuthn exige siempre), `mfa` (más de un factor)… Gastos añade `fed` para "un proveedor federado", que no está en el registro del RFC pero es el que usa Microsoft Entra y el más claro para un cliente. El RFC no tiene un valor para la verificación del usuario en general: tiene los concretos (`pin`, `fpt` para la huella, `face`…), y WebAuthn no dice cuál de ellos se usó. Por eso en Gastos la UV (*user verification*) no aparece como valor propio: se ve en `mfa` y en el `acr`: una *passkey* sola cuenta como dos factores porque ahí la UV es obligatoria (al entrar sin contraseña, §3.5 y §4.3).
- **`acr`** (*Authentication Context Class Reference*): **qué nivel**, un identificador que define cada servidor. Gastos publica dos: `urn:gastos:acr:1fa` y `urn:gastos:acr:mfa`.

| Cómo entró Ana | `amr` | `acr` |
|---|---|---|
| Contraseña | `["pwd"]` | `urn:gastos:acr:1fa` |
| Contraseña + TOTP | `["mfa", "otp", "pwd"]` | `urn:gastos:acr:mfa` |
| Google + código de recuperación | `["fed", "mfa", "otp"]` | `urn:gastos:acr:mfa` |
| *Passkey* de una llave USB | `["hwk", "mfa", "user"]` | `urn:gastos:acr:mfa` |
| *Passkey* de iCloud | `["mfa", "swk", "user"]` | `urn:gastos:acr:mfa` |
| Google, y un *step-up* con la contraseña | `["fed", "pwd"]` | `urn:gastos:acr:1fa` |

¿Para qué los quiere un cliente? Una aplicación que se conecta a Gastos (módulo 90) puede **exigir** MFA para algo suyo, comprobando `acr` o `amr` en el ID token, sin saber nada de cómo funciona el MFA de Gastos. Es lo que hace un *backoffice* corporativo con un `acr` de su IdP. Y puede **pedirlo**: con `acr_values=urn:gastos:acr:mfa` en `/authorize`, una sesión de un factor vuelve al *login* (que, con el MFA activo, pide el segundo factor), como con `prompt=login` o `max_age` (módulo 90). Si la cuenta no tiene TOTP no hay forma de cumplirlo en esas páginas, y la respuesta es `login_required` (OIDC Core §3.1.2.6). Y `max_age` se mide con el `auth_time` de esa sesión, el mismo que lleva el ID token.

Por defecto, django-oauth-toolkit pone en `auth_time` el `last_login` del usuario (su último *login* **en cualquier sitio**, también en la SPA) y no emite ni `amr` ni `acr`.

En el 90, `max_age` se mide con ese mismo `last_login` (`autenticado_en()` de la vista de autorización), con el límite que allí se cuenta: lo mueve cualquier *login* de la persona. En este módulo, cuándo se autenticó esta sesión vive en la sesión de Gastos (`Sesion.autenticada`), junto a los factores; la sesión de Django del *authorization server* guarda una copia (`auth_time`), y `autenticado_en()` lee esa (92b §16.1).

Para que el ID token cuente la autenticación **real** de quien dio el consentimiento, los datos viajan así:

1. Al entrar, la sesión de Django del *authorization server* guarda `sid`, `amr`, `acr` y `auth_time`.
2. La vista de autorización los pasa con las credenciales.
3. El validador los guarda junto al *code* (con su *hash*).
4. Al canjearlo, pasan a la **familia** de *refresh tokens* de esa concesión.
5. Cada ID token (el primero y los renovados) los lee de ahí.

Así, también el ID token que se renueva semanas después con un *refresh* dice cómo se autenticó la persona **al dar el acceso** (92b §16.2).

---

## 6. El *step-up*: confirmar quién eres antes de una acción sensible

### 6.1 El problema y el reto del RFC 9470

Una sesión de Gastos dura lo que dura su *refresh*. Si Ana se deja el portátil abierto, quien lo coja puede hacer cualquier cosa… salvo que las acciones **sensibles** pidan volver a demostrar quién es. Es el ***step-up***: subir el nivel de autenticación de una sesión **para una acción concreta**.

Las acciones sensibles en Gastos: cambiar o establecer la contraseña, activar o desactivar el MFA, registrar o borrar una *passkey*, vincular o desvincular un proveedor, y **borrar un hogar**. Todas añaden o quitan una forma de entrar, o no tienen vuelta atrás. Y se exige una autenticación de **hace menos de cinco minutos** (`REAUTENTICACION_SEGUNDOS = 300`).

Dar acceso a una aplicación (el consentimiento de `gastos-cli`, aprobar el código de un dispositivo) **no** está en la lista, aunque cree un acceso que dura: la pantalla de consentimiento sale **cada vez** (el servidor no la salta nunca, módulo 90), y pedir además la contraseña haría que cada inicio de sesión en una aplicación costara dos pantallas. Lo que se hace es avisar: cada acceso concedido manda un email (92b §16.4), y quien no lo reconozca lo retira en «Aplicaciones conectadas». Si Gastos tuviera aplicaciones de terceros con permisos de escritura, sí valdría la pena: 92c §23.3.

Para decirle al cliente "tienes un *token* válido, pero tu autenticación no es lo bastante reciente", el **RFC 9470** (*OAuth 2.0 Step Up Authentication Challenge Protocol*, 2023) define un error para la cabecera `WWW-Authenticate`:

```http
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="api", error="insufficient_user_authentication",
  error_description="A more recent authentication is required", max_age="300"
```

Con `max_age` (la antigüedad máxima) o con `acr_values` (el nivel que hace falta). Gastos usa `max_age`; el ejercicio 1 usa la otra idea (exigir una sesión multifactor). La cabecera solo admite ASCII: el texto para personas, en castellano, va en el cuerpo (el `application/problem+json` de siempre, módulo 37).

### 6.2 Dónde vive el `auth_time`

La pregunta de diseño es dónde guardar **cuándo se autenticó** la sesión:

- **En el JWT** (un *claim* `auth_time` en el *access token*). Tras confirmar, hace falta un *access token* nuevo, y la petición que falló hay que repetirla **con el nuevo**: el *interceptor* tiene que pedirlo, guardarlo y cambiar la cabecera. Y si la confirmación se hace en otra pestaña, la primera no se entera.
- **En el servidor**, en la fila de la sesión (`Sesion.autenticada`). El *access token* solo lleva el `sid`; la comprobación lee la sesión. Tras confirmar, **el mismo *access token* ya vale**: el *interceptor* solo repite la petición.

Gastos lo guarda en el servidor. Cuesta una consulta en las acciones sensibles (que son pocas y no van en bucle), y a cambio la SPA es mucho más simple y el *step-up* funciona igual desde cualquier pestaña.

![Step-up: el componente hace DELETE /hogares/3/; Django comprueba el rol (bien) y el auth_time (hace 2 h: mal) y responde 401 insufficient_user_authentication; el interceptor abre el diálogo «Confirma que eres tú», hace POST /auth/reautenticar/ (Django apunta autenticada = ahora, 204) y repite el DELETE con el mismo access token; 204, y el componente no se ha enterado de nada](img/92-step-up.svg)

### 6.3 Con qué se confirma

- **Con MFA activo**: el código de la app o una *passkey*. **La contraseña no**: una sesión que entró con dos factores no se "renueva" con uno. Si alguien ha visto la contraseña de Ana, no debe poder desactivar su MFA con ella.
- **Sin MFA**: la contraseña o una *passkey*.
- **Con una *passkey***, siempre con la verificación del usuario (huella o PIN), como al entrar sin contraseña. En el *step-up* no hay contraseña delante, y lo que §6.1 quiere parar es justo a quien tiene delante el portátil con la sesión abierta: con una llave USB puesta, le bastaría con tocarla. Como segundo factor, tras la contraseña, basta con tener la *passkey*.
- **Con el proveedor** (una cuenta creada con Google, sin TOTP): volver a autenticarse en él, comprobando de verdad que lo ha hecho (`max_age=0` y su `auth_time`). Es el ejercicio 3. La API lo admite en cualquier cuenta sin TOTP, también con contraseña o *passkeys* (es tan fuerte como la contraseña); el diálogo solo lo enseña si no hay otra forma, para no ofrecer tres caminos a la vez.

Los fallos del *step-up* cuentan para el mismo bloqueo que los del segundo paso (§8): el *step-up* no es una puerta trasera para probar códigos.

### 6.4 Los *tokens* de aplicaciones, nunca

Con un *token* OAuth de una aplicación conectada (módulo 90), una acción sensible **nunca** pasa el *step-up*: esos *tokens* son una delegación (`gastos-cli` actuando en nombre de Ana con unos *scopes*), no una sesión de Ana. Cambiar su contraseña o borrar su hogar no se delega.

---

## 7. Las sesiones

### 7.1 Una sesión con nombre

Desde el módulo 35, una "sesión" de la SPA es una **cadena de *refresh tokens***: cada uso rota el anterior (y lo pone en la lista negra de simplejwt; un `SELECT … FOR UPDATE` sobre su fila, `_bloquear`, evita que dos pestañas a la vez lo roten las dos). No hay nada que la nombre de principio a fin, así que "cerrar la sesión del móvil" solo puede ser "cerrar todas" (poner en la lista negra todos los *refresh* del usuario, como al cambiar la contraseña).

En este módulo, cada sesión es una **fila** (`Sesion`) con un **`sid`** (UUID), que va como *claim* en el *refresh* y, por tanto, en cada *access* que se emite con él: simplejwt copia los *claims* del *refresh* al *access* y al *refresh* rotado. La fila guarda:

- **El canal**: la SPA o el *authorization server*.
- **Los factores** con que se abrió (o se confirmó en un *step-up*) y **cuándo** (`autenticada`, el `auth_time`), y si la *passkey* era sincronizada.
- **El dispositivo**: una descripción legible del *user agent* ("Chrome en macOS"), el *hash* de la *cookie* `dispositivo` (§7.4) y la **red aproximada** (la IP con la máscara /24 en IPv4 o /48 en IPv6: basta para reconocer "es mi casa" y no guarda la IP exacta de nadie, por minimización de datos).
- **El último uso** (cada `/auth/refresh/`) y el **`jti` del *refresh* vigente** (y el del anterior): el identificador del *token*, no el *token*.
- **Cuándo caduca**: la de la SPA, a los 7 días sin usarse (lo que su *refresh*; cada renovación vuelve a empezar); la del *authorization server*, lo que su sesión de Django (`SESSION_COOKIE_AGE`, dos semanas). Una sesión abandonada no se queda "abierta" para siempre en la lista.
- **`cerrada`**, si se ha cerrado.

![Una sesión con nombre: en el móvil, login con sid 7f3… y jti a; el refresh rota (a → b → c) y el sid se queda. Desde el portátil, «Cerrar las demás»: 1. la fila queda cerrada (/refresh/ ya no renueva); 2. el sid en la caché lo que dura un access (10 min): JWTConSesion responde 401 ya. Y si vuelve el jti a, un refresh ya rotado, alguien lo copió: se cierra la sesión y llega un aviso. El móvil recibe 401 en su access y en su refresh](img/92-sesiones.svg)

### 7.2 Renovar y cerrar una sesión

**Renovar** (`/auth/refresh/`, `RenovarSesionUseCase`): con la fila, la sesión decide. Solo se renueva una sesión abierta, sin caducar, y **solo con su *refresh* vigente**: el `UPDATE` que lo rota lleva la condición "el `jti` vigente es el que traes", así que de dos peticiones con el mismo *refresh* solo una lo rota. Un *refresh* **ya rotado** que vuelve es que **lo tiene alguien más** (lo ha copiado de la *cookie*, de un *backup* del navegador…). No se sabe quién de los dos es el legítimo, así que la sesión **se cierra para los dos** y llega un aviso por email: el legítimo vuelve a entrar; el otro, ya no puede. Es la detección de reutilización del RFC 9700 (§4.14.2), la misma que hace el *authorization server* del módulo 90 con los *refresh tokens* de las aplicaciones.

La excepción son las pestañas. Dos pestañas de la SPA que arrancan a la vez piden su *refresh* con la misma *cookie*, y la segunda llega con el que la primera acaba de rotar. Eso no es un robo: si llega **en los 10 segundos siguientes** (`MARGEN_ENTRE_PESTANAS`) y es justo el anterior, recibe un *access*, sin rotar (su navegador ya tiene la *cookie* nueva) y la sesión sigue. El margen es pequeño a propósito: con el *refresh* anterior solo se consiguen 10 minutos de *access*, nunca la cadena.

Con la fila como fuente de verdad, la lista negra de los módulos 35 y 71 **deja de hacer falta**: sale de `INSTALLED_APPS` y una migración borra sus tablas (92b §15.1).

| | Módulos 35 y 71: lista negra | Módulo 92: fila `Sesion` |
|---|---|---|
| Qué se puede cerrar | Todas las sesiones del usuario | Una, las demás o todas |
| Dos peticiones con el mismo *refresh* | `_bloquear`: `SELECT … FOR UPDATE` sobre `OutstandingToken` | `UPDATE … WHERE refresh_jti = <el presentado>`: solo una cambia la fila; la otra cae en el margen entre pestañas |
| Un *refresh* ya rotado que vuelve | Rechazado | Rechazado, **y** la sesión se cierra y se avisa |
| Qué guarda la base de datos | Cada *refresh token* entero (`OutstandingToken`) | Solo el `jti`, que sin la firma no sirve para nada |

Es el mismo criterio que los *tokens* OAuth del módulo 90, guardados con *hash*: un volcado de la base de datos no da acceso.

**Cerrar** una sesión (desde «Sesiones», con «Cerrar las demás», con el *logout*, al cambiar o recuperar la contraseña, al salir de las páginas del *authorization server*, o cuando soporte desactiva la cuenta desde el *backoffice*) tiene tres efectos:

1. **La fila queda cerrada**: `/auth/refresh/` ya no la renueva, traiga el *refresh* que traiga.
2. **Su `sid`, en la caché** (Redis) durante lo que dura un *access token* (10 minutos): `JWTConSesion` rechaza ya los *access* que queden vivos, sin esperar a que caduquen. Una consulta a Redis por petición, no a PostgreSQL.

3. **Lo saben quienes no preguntan a Django en cada petición.** El servicio de estadísticas (módulos 85 y 89) valida el mismo JWT por su cuenta, con el JWKS, y no ve Redis: le llega por Kafka cada sesión cerrada y rechaza sus *access* desde ese momento. Y un WebSocket abierto (módulo 76) se autentica una vez, al conectar: cerrar su sesión le manda la orden de cerrarse. Las dos cosas, en 92b §16.5. Es la pregunta clásica de la revocación con JWT validados en local: el *access* corto acota el daño, y un evento de "sesión cerrada" lo cierra del todo en cuanto llega.

**Recuperar la contraseña** (el enlace que llega por email) cierra **todas** las sesiones, como cambiarla: quien la recupera suele creer que alguien más la tiene, y las sesiones de ese alguien no deben sobrevivir a la contraseña nueva.

### 7.3 Las sesiones, simplejwt y los *tokens* OAuth

¿Qué aparece en «Sesiones» y qué no?

| Qué | Dónde se ve | Cómo se cierra |
|---|---|---|
| La SPA en cada navegador (simplejwt) | «Sesiones» | Cerrar una, «Cerrar las demás», *logout* |
| Las páginas del *authorization server* (sesión de Django, `/api/oauth/`) | «Sesiones» (canal "autorización") | Igual: un *middleware* cierra la sesión de Django en su siguiente petición |
| `gastos-cli` y demás aplicaciones (*tokens* OAuth del módulo 90) | **«Aplicaciones conectadas»** (módulo 90) | Revocar el acceso de la aplicación |

Una aplicación conectada **no es una sesión de Ana**: es una **delegación**. Sus *tokens* sobreviven a que Ana cierre sus sesiones (como cuando cierras sesión en Google, las apps a las que diste acceso siguen funcionando) y tienen su propia pantalla. Lo que sí cambia con este módulo: el ID token que reciben dice cómo se autenticó Ana al dar el acceso (§5).

¿Y al **recuperar la contraseña**? Las sesiones se cierran todas, pero las aplicaciones conectadas **se conservan, y se avisa**: el email de la recuperación lo dice, con el enlace a «Aplicaciones conectadas». Cada aplicación es un permiso que Ana dio a sabiendas, con sus *scopes* (nunca la cuenta, la seguridad ni el *backoffice*: módulo 90), y muchas no tienen a nadie delante para volver a conectarse (el CLI en un servidor, el agente de la Parte 7). Desconectarlas todas castigaría a quien solo olvidó la contraseña; enseñárselas deja que Ana retire la que no reconozca, con un clic. Es la decisión de Google o GitHub; un servicio con datos más delicados (un banco) revocaría también las delegaciones.

### 7.4 El aviso de dispositivo nuevo

Cuando alguien entra en la cuenta de Ana **desde un navegador en el que no había entrado nunca**, Gastos le manda un email: «Se ha entrado en tu cuenta desde un dispositivo nuevo: Chrome en Windows (red 83.45.120.0/24), el …. Si has sido tú, no tienes que hacer nada. Si no, cierra esa sesión en …/sesiones, cambia tu contraseña y activa la verificación en dos pasos».

¿Cómo se sabe que un navegador es nuevo? Con una ***cookie* `dispositivo`**: un valor aleatorio que Gastos deja al entrar (`HttpOnly`, `Secure`, 400 días, el máximo que admiten los navegadores; `path=/api/`; `SameSite=None` para que llegue también en la vuelta de Apple, que es un POST de otro sitio). En la base de datos se guarda su *hash*. No es una credencial: no abre nada, solo sirve para reconocer el navegador. No se usa el *user agent* ni la IP: cambian (una actualización del navegador, otra wifi) y se repiten (todo un piso de oficinas con la misma IP).

La primera vez que alguien entra en una cuenta recién creada no hay aviso (no hay nada de lo que avisar). El aviso va al **email de Gastos** de la cuenta, nunca a otro. Y también se avisa de los **cambios de seguridad** (activar o desactivar el MFA, añadir o borrar una *passkey*), de las **señales de ataque** (fallos seguidos del segundo factor, §8; un *refresh* reutilizado, §7.2) y de la **recuperación** de la cuenta.

---

## 8. Frenar a quien prueba

Un código de 6 cifras solo es seguro si no se puede probar un millón de veces (lo has visto en el Pruébalo). Gastos tiene cuatro capas, de fuera a dentro:

1. **Por IP**, el *throttling* de DRF: `mfa` a 10 por minuto (el segundo paso y el *step-up*) y `passkey` a 20 por minuto (cada reto se guarda en Redis). Frena a un *script* desde una máquina; no a una *botnet*.
2. **Por *login* pendiente**: 5 intentos y se acabó (con un contador atómico, `INCR` de Redis: 20 peticiones a la vez con la misma clave no pasan de 5); vuelta a la contraseña (que tiene su propio límite, `login`, 5 por minuto).
3. **Por cuenta**, el bloqueo progresivo: cada 5 fallos **seguidos** de cualquier segundo factor (en el *login* o en un *step-up*), una espera de 1, 2, 4, 8… minutos, hasta una hora. Un acierto pone la cuenta a cero. Con la cuenta bloqueada, ni se mira el código: 429 con `Retry-After`.
4. **El techo**: en el fallo **100** seguido (el límite de NIST), ya no hay espera que valga. El segundo factor queda **bloqueado hasta que la persona recupere la cuenta** (el enlace de recuperación a su email, que además cambia la contraseña que el atacante ya tiene). 429 sin `Retry-After`: esperar no sirve.

La tercera y la cuarta son las importantes, porque no dependen de la IP ni de empezar *logins* nuevos. Las cuentas: con esperas de una hora, un atacante paciente haría 5 intentos por hora, unos 44.000 al año, y con 3 aciertos por millón (6 cifras, ±1 paso) tendría alrededor de un 12 % de acertar en un año. Con el techo, 100 intentos en total: un 0,03 %.

Y **avisos por email**: a los 5 fallos seguidos ("alguien tiene tu contraseña") y al llegar al techo ("está bloqueado; recupera la cuenta"). Quien falla el segundo factor ya ha pasado el primero: es justo lo que Ana tiene que saber.

Cuatro detalles de implementación que la contraprueba vigila:

- **La espera se calcula sin desbordar.** `2 ** (tramos - 1)` minutos crece sin límite, y a partir de 210 fallos el número ya no cabe en un `timedelta`: `OverflowError`. Por eso el exponente se acota **antes** de calcular, y un test de propiedad comprueba que `espera_tras(n)` no lanza, no pasa de una hora y no baja nunca, para cualquier `n`.
- **El fallo se guarda aunque la petición falle.** Si el *use case* lanzara la excepción dentro de su transacción, el `rollback` desharía también el contador de fallos, y el bloqueo nunca llegaría. `ComprobarFactor` devuelve el fallo como un **resultado**; el *use case* confirma la transacción y lanza la excepción después.
- ***Fail closed*.** Si algo inesperado impide guardar el resultado (la base de datos, un *bug*), el intento cuenta como **bloqueado** (429), no como un 500 que se puede repetir sin que nada quede anotado. Y el intento del *login* pendiente se cuenta **antes** de mirar el código: aunque la comprobación falle a medias, ya está gastado.
- **Dos intentos a la vez, uno detrás de otro**: la fila del segundo factor se lee con `SELECT … FOR UPDATE`.

¿Y si un atacante bloquea a Ana a propósito? Para llegar al segundo paso hace falta **el primer factor**: quien puede bloquear el segundo factor de Ana ya tiene su contraseña, y el problema es otro (y Ana recibe el aviso). Las esperas son de una hora como máximo; el techo pide recuperar la cuenta, que Ana puede hacer en cualquier momento (y que deja al atacante sin la contraseña). Las *passkeys* no tienen ese problema: no hay nada que adivinar, y entrar con una no pasa por el segundo paso.

---

## 9. ¿Escribirlo o usar una librería?

| Opción | Qué da | Por qué no aquí |
|---|---|---|
| **django-allauth** (`allauth.mfa`) | TOTP, códigos de recuperación, WebAuthn (como segundo factor y para entrar sin contraseña), y su API *headless* para SPAs | Trae su propio modelo de sesión y de *login*; Gastos ya tiene `IniciarSesionUseCase`, simplejwt y el *authorization server*, y este módulo es para entender las piezas |
| **django-otp** (+ django-two-factor-auth) | Dispositivos OTP (TOTP, HOTP, email…) enchufados al *login* de Django | Pensado para el *login* de plantillas de Django; ni WebAuthn ni SPA |
| **Un servicio de identidad** (Auth0, Microsoft Entra ID, Keycloak, AWS Cognito, Okta) | Todo: MFA, *passkeys*, detección de riesgo, políticas por grupo | La autenticación sale de Gastos (que en el módulo 90 decidimos que fuera su propio *authorization server*) |
| **Escribirlo con pyotp y py_webauthn** | Las primitivas, probadas; la integración, nuestra | Más código y más responsabilidad |

Lo **que no se escribe nunca** a mano: el cálculo del TOTP (pyotp), la verificación de las respuestas WebAuthn (CBOR (*Concise Binary Object Representation*), COSE (*CBOR Object Signing and Encryption*), las firmas y los *flags*: py_webauthn) y el cifrado (Fernet). Lo que sí: **la política** (cuándo se exige, qué basta, el bloqueo, el *step-up*) y la **integración** con las sesiones y las puertas, que es justo lo que ninguna librería conoce de tu aplicación.

En un producto real sin requisitos especiales, django-allauth (que ya trae todo esto, bien hecho) o un servicio de identidad son la elección razonable. Lo que cambia por haberlo construido una vez: sabes qué preguntar ("¿acepta un código dos veces?", "¿comprueba el contador?", "¿qué hace con el MFA del proveedor?") y qué configurar.

---

## 10. Lo que decidimos y por qué

| Decisión | Alternativa | Por qué |
|---|---|---|
| El segundo factor, en `IniciarSesionUseCase` | En cada vista de *login* | Una regla, un sitio: las cuatro puertas y las que vengan |
| *Login* pendiente en Redis + *cookie* `HttpOnly` | Un JWT de "MFA pendiente" en el cuerpo | Se consume, se agota y se borra en el servidor; JavaScript no lo ve |
| `ultimo_paso` por cuenta | Una lista de códigos usados | Un entero basta: rechaza el repetido y los anteriores |
| Secreto con Fernet y `MFA_CLAVES` (rotable) | En claro; o con la `SECRET_KEY` | Una clave por propósito, fuera de la base de datos, que se puede rotar sin que nadie vuelva a escanear |
| Códigos con *selector* + PBKDF2 (100.000) | `make_password` de Django | Una derivación por intento, no diez; iteraciones a la medida de 58 bits de azar |
| WebAuthn con la API nativa | @simplewebauthn/browser | Baseline 2025; sin dependencia; se ve WebAuthn tal cual |
| UV obligatoria para registrar, para entrar sin contraseña y en el *step-up* | "Preferida" siempre | Una *passkey* sola es multifactor solo con UV |
| Sin *attestation* | Pedirla | No restringimos marcas; evita un aviso de privacidad |
| *Passkeys* escondidas en las *previews* | *Related Origin Requests* | Máximo cinco etiquetas: no escala a una URL por PR |
| El MFA del proveedor no cuenta | Fiarse de `amr` cuando lo haya | No se puede comprobar en Google ni en Apple; en Entra depende de cada *tenant* |
| *Step-up* con `auth_time` en el servidor | `auth_time` en el JWT | El mismo *access token* vale tras confirmar: la SPA solo repite |
| Con MFA, el *step-up* es con el segundo factor | La contraseña vale | Una contraseña filtrada no debe poder desactivar el MFA |
| `sid` en el *refresh* + fila `Sesion` | Solo la lista negra de simplejwt | Cerrar una sesión concreta, ver dónde se ha entrado y el `auth_time` |
| La fila recuerda el `jti` vigente; uno reutilizado cierra la sesión; sin lista negra | La lista negra de simplejwt | Detección de reutilización (RFC 9700) y ningún *refresh token* en la base de datos |
| 10 s para el *refresh* anterior (otra pestaña), solo un *access* | Sin margen | Dos pestañas que arrancan a la vez no cierran la sesión; el anterior nunca da la cadena |
| Bloqueo progresivo + techo de 100 fallos y avisos | Solo esperas | NIST SP 800-63B-4; con esperas solas, un atacante paciente prueba unos 44.000 códigos al año (un 12 % de acertar) |
| Recuperar la contraseña cierra todas las sesiones; las aplicaciones se conservan, con aviso | Revocar también las aplicaciones | Las aplicaciones son delegaciones con *scopes*, a veces sin nadie delante; Ana las revisa con el enlace del email |
| `sid` cerrado en la caché | Consultar la fila en cada petición | Redis en cada petición, PostgreSQL solo en las sensibles |
| *Cookie* `dispositivo` para el aviso | *User agent* o IP | Cambian y se repiten; la *cookie* reconoce el navegador |
| En el *authorization server*, segundo paso con TOTP o recuperación | WebAuthn también | Sus páginas no llevan JavaScript; con MFA siempre hay TOTP |
| `amr`/`acr` guardados por concesión | Calcularlos en cada ID token | Cuentan la autenticación de quien dio el acceso, también en los *refresh* |

---

## 11. Las dependencias, por capas

```bash
cd backend
uv add "pyotp>=2.10.0" "segno>=1.6.6" "webauthn>=3.0.1"
```

| Paquete | Para qué | Dónde se puede importar |
|---|---|---|
| **pyotp** 2.10.0 | Calcular los códigos TOTP (RFC 6238) y la URI `otpauth://` | Solo `usuarios/infrastructure/mfa/` |
| **segno** 1.6.6 | El QR, como SVG (sin Pillow ni dependencias) | Solo `infrastructure/mfa/` |
| **webauthn** (py_webauthn, de Duo Labs) 3.0.1 | Generar las opciones y verificar las respuestas de WebAuthn (CBOR, COSE, firmas, *flags*) | Solo `infrastructure/mfa/` |
| **cryptography** 50.0.2 (ya estaba) | Fernet y MultiFernet para el secreto TOTP | Solo `infrastructure/database/cifrado.py` |

La regla de siempre (módulo 87): el dominio y la aplicación no importan ninguna (el contrato `nucleo-sin-frameworks` las añade a su lista), y un contrato nuevo, `usuarios-mfa`, impide que una vista, un repositorio o el *composition root* compruebe un código o una firma por su cuenta: todo pasa por los *ports* `ITotp` e `IWebAuthn` (92b §18).

En el *frontend*, ninguna: WebAuthn con la API del navegador (§3.7) y el QR llega hecho del servidor.

---

## 12. El dominio

Lo que el módulo añade al dominio de `usuarios`, cada pieza en su carpeta (el árbol de todas las apps, módulo 87):

```text
usuarios/domain/
├── bo/
│   ├── passkey.py
│   └── segundo_factor.py
├── enums/
│   ├── aviso_de_fallos.py
│   ├── canal.py
│   ├── estado_cuenta.py
│   ├── estado_renovacion.py
│   ├── factor.py
│   ├── proposito.py
│   └── proveedor.py
├── events/
│   ├── inicio_desde_dispositivo_nuevo_event.py
│   ├── proveedor_vinculado_event.py
│   ├── recuperacion_pedida_event.py
│   ├── registro_con_cuenta_activa_event.py
│   ├── registro_por_completar_event.py
│   └── seguridad_cambiada_event.py
├── exceptions/
│   ├── acceso_cancelado_exception.py
│   ├── codigo_no_valido_exception.py
│   ├── contrasena_actual_incorrecta_exception.py
│   ├── contrasena_incorrecta_exception.py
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
│   ├── login_pendiente_no_valido_exception.py
│   ├── login_social_no_valido_exception.py
│   ├── mfa_no_activo_exception.py
│   ├── mfa_ya_activo_exception.py
│   ├── nombre_de_passkey_no_valido_exception.py
│   ├── passkey_no_encontrada_exception.py
│   ├── passkey_no_valida_exception.py
│   ├── proveedor_no_disponible_exception.py
│   ├── proveedor_ya_vinculado_exception.py
│   ├── segundo_factor_bloqueado_exception.py
│   ├── segundo_factor_bloqueado_hasta_recuperar_exception.py
│   ├── sesion_cerrada_exception.py
│   ├── sesion_no_encontrada_exception.py
│   ├── ultimo_metodo_de_acceso_exception.py
│   └── ya_tiene_contrasena_exception.py
├── read_models/
│   ├── acceso.py
│   ├── identidad_vinculada.py
│   ├── passkey_registrada.py
│   ├── seguridad.py
│   └── sesion_activa.py
├── repositories/
│   ├── i_acceso_query_service.py
│   ├── i_cuenta_command_repository.py
│   ├── i_identidad_command_repository.py
│   ├── i_passkey_command_repository.py
│   ├── i_segundo_factor_command_repository.py
│   ├── i_seguridad_query_service.py
│   └── i_sesion_activa_query_service.py
├── services/
│   ├── ambitos_de_reto.py
│   ├── bloqueo_progresivo.py
│   ├── destino_seguro.py
│   ├── dispositivos.py
│   ├── emails.py
│   ├── factores.py
│   ├── renovacion.py
│   └── social_login.py
└── vo/
    ├── autenticacion.py
    ├── contexto.py
    ├── crear_cuenta.py
    ├── credencial_nueva.py
    ├── entrar.py
    ├── factores_disponibles.py
    ├── firma_comprobada.py
    ├── login_pendiente.py
    ├── metodos_de_acceso.py
    ├── par_de_tokens.py
    ├── perfil_externo.py
    ├── renovacion.py
    ├── reto.py
    ├── segundo_factor_pendiente.py
    ├── sesion_abierta.py
    └── transaccion_social.py
```

### 12.1 El segundo factor

Las reglas, en cuatro piezas. Fíjate en cuatro cosas: `Autenticacion` (con qué factores y cuándo; de ella salen `amr`, `acr` y "¿es reciente?"), `exige_segundo_factor` (la política entera en una línea), `SegundoFactor.aceptar` (un código, una vez: el paso tiene que ser **posterior** al último aceptado) y `espera_tras` con `TECHO_DE_FALLOS` (el bloqueo progresivo y su techo).

```python
# usuarios/domain/enums/factor.py — con qué ha demostrado alguien quién es (módulo 92)
from enum import StrEnum


class Factor(StrEnum):
    """Con qué ha demostrado alguien quién es. Primeros factores: contraseña, proveedor y passkey (que, con
    verificación del usuario, ya es multifactor). Segundos: TOTP, passkey y código de recuperación."""

    CONTRASENA = "contrasena"
    PROVEEDOR = "proveedor"  # Google, GitHub, Apple… (módulo 91)
    TOTP = "totp"
    RECUPERACION = "recuperacion"
    PASSKEY = "passkey"
```

```python
# usuarios/domain/services/factores.py — qué factores hay, qué cuenta como multifactor y cuándo hace falta el segundo (módulo 92)
from usuarios.domain.enums.factor import Factor

PRIMEROS_FACTORES = frozenset({Factor.CONTRASENA, Factor.PROVEEDOR})  # los que, solos, son un factor


SEGUNDOS_FACTORES = frozenset({Factor.TOTP, Factor.RECUPERACION, Factor.PASSKEY})


# Los valores de `amr` (RFC 8176) de cada factor. "fed" no está en el registro del RFC: es el que usa Microsoft Entra
# para "un proveedor federado", y el más claro para un cliente. Un código de recuperación es una contraseña de un solo
# uso de una lista: "otp".
AMR = {Factor.CONTRASENA: "pwd", Factor.PROVEEDOR: "fed", Factor.TOTP: "otp", Factor.RECUPERACION: "otp"}


ACR_UN_FACTOR, ACR_MULTIFACTOR = "urn:gastos:acr:1fa", "urn:gastos:acr:mfa"


def exige_segundo_factor(primero: Factor, *, mfa_activo: bool) -> bool:
    """Con MFA activo, la contraseña o un proveedor no bastan. Política de Gastos: el MFA del proveedor no cuenta
    (Google y Apple no dicen si lo hubo; Entra lo dice, pero lo controla el administrador de cada tenant). Una passkey
    sí basta: ya son dos factores en un gesto."""
    return mfa_activo and primero in (Factor.CONTRASENA, Factor.PROVEEDOR)
```

```python
# usuarios/domain/vo/autenticacion.py — cómo y cuándo se ha autenticado una sesión (módulo 92)
from dataclasses import dataclass
from datetime import datetime, timedelta

from usuarios.domain.enums.factor import Factor
from usuarios.domain.services.factores import ACR_MULTIFACTOR, ACR_UN_FACTOR, AMR, PRIMEROS_FACTORES, SEGUNDOS_FACTORES


@dataclass(frozen=True, slots=True)
class Autenticacion:
    """Cómo se abrió (o se renovó con un step-up) una sesión: los factores y el momento (el `auth_time` de OIDC)."""

    factores: frozenset[Factor]
    momento: datetime
    passkey_sincronizada: bool = False  # una passkey en iCloud o Google: la clave sale del dispositivo ("swk")

    @property
    def multifactor(self) -> bool:
        """Dos factores de TIPOS distintos: uno de los primeros más uno de los segundos (algo que sabes + algo que
        tienes). Contraseña y proveedor no lo son: los dos acaban en "una contraseña", la de Gastos o la de Google, y
        la política es que el MFA del proveedor no cuenta. Una passkey sola, sí: al entrar sin contraseña se exige
        verificación del usuario (huella, PIN), y es algo que tienes + algo que eres o sabes en un gesto."""
        if self.factores == {Factor.PASSKEY}:
            return True
        return bool(self.factores & PRIMEROS_FACTORES) and bool(self.factores & SEGUNDOS_FACTORES)

    def amr(self) -> list[str]:
        valores = {AMR[f] for f in self.factores if f in AMR}
        if Factor.PASSKEY in self.factores:
            valores |= {"swk" if self.passkey_sincronizada else "hwk", "user"}
        return sorted(valores | ({"mfa"} if self.multifactor else set()))

    def acr(self) -> str:
        return ACR_MULTIFACTOR if self.multifactor else ACR_UN_FACTOR

    def reciente(self, ahora: datetime, segundos: int) -> bool:
        """Para el step-up: ¿se autenticó hace menos de `segundos`?"""
        return ahora - self.momento <= timedelta(seconds=segundos)

    def con(self, factor: Factor, momento: datetime, *, sincronizada: bool = False) -> "Autenticacion":
        """La misma sesión tras demostrar otro factor (el segundo, o un step-up): el momento es el de ahora."""
        return Autenticacion(self.factores | {factor}, momento, self.passkey_sincronizada or sincronizada)
```

```python
# usuarios/domain/services/bloqueo_progresivo.py — frenar a quien prueba códigos (módulo 92)
from datetime import timedelta

# ── Frenar a quien prueba códigos ──
# Un código de 6 cifras con ±1 paso de tolerancia acierta 3 de cada millón de intentos. Lo que lo hace seguro es que
# no se puedan hacer millones: 5 intentos por inicio de sesión pendiente (luego, vuelta a la contraseña) y, por cuenta,
# un bloqueo que crece con los fallos seguidos. Y un techo: NIST SP 800-63B-4 (§3.2.2) pide como mucho 100 fallos
# seguidos; después, el segundo factor queda bloqueado hasta que la persona recupere la cuenta (el enlace de
# recuperación a su email, que además cambia la contraseña que el atacante ya tiene).
FALLOS_POR_TRAMO = 5


ESPERA_MAXIMA = timedelta(hours=1)


TECHO_DE_FALLOS = 100


def espera_tras(fallos: int) -> timedelta:
    """0-4 fallos: nada; 5: 1 min; 10: 2 min; 15: 4 min… hasta 1 hora. El exponente se acota ANTES de calcular: con
    2 ** (tramos - 1) sin acotar, a partir de 210 fallos el número no cabe en un timedelta (OverflowError)."""
    tramos = fallos // FALLOS_POR_TRAMO
    return timedelta(0) if tramos <= 0 else min(timedelta(minutes=2 ** min(tramos - 1, 6)), ESPERA_MAXIMA)
```

```python
# usuarios/domain/enums/aviso_de_fallos.py — qué contar a la persona cuando falla el segundo factor (módulo 92)
from enum import StrEnum


class AvisoDeFallos(StrEnum):
    """Lo que hay que contar a la persona (por email): quien falla el segundo factor YA tiene su contraseña."""

    INTENTOS = "fallos_segundo_factor"  # los primeros FALLOS_POR_TRAMO fallos seguidos
    BLOQUEO = "segundo_factor_bloqueado"  # el techo: bloqueado hasta recuperar la cuenta
```

```python
# usuarios/domain/bo/segundo_factor.py — el segundo factor de una cuenta (módulo 92)
#
# Cómo se ha autenticado alguien (con qué factores y cuándo), cuándo hace falta un segundo factor, qué hace falta para
# que un código TOTP valga (una vez, en su ventana) y cómo se frena a quien prueba códigos. La criptografía (RFC 6238,
# WebAuthn, el cifrado del secreto) es de los adapters; las reglas, de aquí.
from dataclasses import dataclass
from datetime import datetime

from usuarios.domain.enums.aviso_de_fallos import AvisoDeFallos
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.mfa_no_activo_exception import MfaNoActivoException
from usuarios.domain.exceptions.mfa_ya_activo_exception import MfaYaActivoException
from usuarios.domain.exceptions.segundo_factor_bloqueado_exception import SegundoFactorBloqueadoException
from usuarios.domain.exceptions.segundo_factor_bloqueado_hasta_recuperar_exception import (
    SegundoFactorBloqueadoHastaRecuperarException,
)
from usuarios.domain.services.bloqueo_progresivo import FALLOS_POR_TRAMO, TECHO_DE_FALLOS, espera_tras


@dataclass(eq=False)
class SegundoFactor:
    """El segundo factor de una cuenta: su TOTP y el contador de fallos (de cualquier segundo factor).

    El secreto está aquí en claro: lo cifra el repositorio al guardarlo (y lo descifra al leerlo).
    """

    usuario_id: int
    secreto: str | None = None  # base32 (RFC 4648), el que se enseña en el QR
    activo: bool = False  # el TOTP se ha confirmado con un primer código: el MFA está activo
    ultimo_paso: int | None = None  # el paso de 30 s del último código aceptado (RFC 6238 §5.2: un solo uso)
    fallos: int = 0  # seguidos, de cualquier segundo factor
    bloqueado_hasta: datetime | None = None

    def empezar(self, secreto: str) -> None:
        """Un secreto nuevo, pendiente de confirmar. Con el MFA ya activo, no: hay que desactivarlo antes."""
        if self.activo:
            raise MfaYaActivoException()
        self.secreto, self.ultimo_paso = secreto, None

    def confirmar(self, paso: int) -> None:
        if self.activo:
            raise MfaYaActivoException()
        self.aceptar(paso)
        self.activo = True

    def desactivar(self) -> None:
        if not self.activo:
            raise MfaNoActivoException()
        self.secreto, self.activo, self.ultimo_paso = None, False, None

    def aceptar(self, paso: int) -> None:
        """Un código vale una vez: el de un paso ya usado (o anterior) es un código visto, no uno nuevo."""
        if self.ultimo_paso is not None and paso <= self.ultimo_paso:
            raise CodigoNoValidoException()
        self.ultimo_paso = paso

    def exigir_desbloqueado(self, ahora: datetime) -> None:
        if self.fallos >= TECHO_DE_FALLOS:
            raise SegundoFactorBloqueadoHastaRecuperarException()
        if self.bloqueado_hasta is not None and ahora < self.bloqueado_hasta:
            raise SegundoFactorBloqueadoException(segundos=int((self.bloqueado_hasta - ahora).total_seconds()) + 1)

    def anotar_fallo(self, ahora: datetime) -> AvisoDeFallos | None:
        self.fallos += 1
        if self.fallos >= TECHO_DE_FALLOS:  # ya no hay espera que valga: hasta recuperar la cuenta
            return AvisoDeFallos.BLOQUEO if self.fallos == TECHO_DE_FALLOS else None
        if self.fallos % FALLOS_POR_TRAMO == 0:  # cada 5 fallos seguidos, una espera (cada vez, el doble)
            self.bloqueado_hasta = ahora + espera_tras(self.fallos)
        return AvisoDeFallos.INTENTOS if self.fallos == FALLOS_POR_TRAMO else None

    def anotar_acierto(self) -> None:
        self.fallos, self.bloqueado_hasta = 0, None

    def desbloquear(self) -> None:
        """Al recuperar la cuenta (ConfirmarRecuperacionUseCase): la persona ha demostrado que el email es suyo y la
        contraseña ya es otra. Los fallos empiezan de cero."""
        self.anotar_acierto()
```

El `canal` del *login* pendiente es un `Canal` (`enums/canal.py`), con dos valores: `Canal.SPA` (la sesión recibe sus *tokens*) y `Canal.AUTORIZACION` (las páginas del *authorization server*, con la sesión de Django). Las dos puertas piden el segundo factor, así que el canal viaja con el *login* pendiente y con `IniciarSesionInputDTO`. Si hiciste el ejercicio 3 del módulo 91, ya lo tienes; si no, créalo:

```python
# usuarios/domain/enums/canal.py — dónde se abre una sesión (ejercicio 3 del módulo 91 y cuerpo del 92)
from enum import StrEnum


class Canal(StrEnum):
    """Dónde se abre la sesión. La SPA recibe sus tokens; las páginas del authorization server (módulo 90: login y
    consentimiento) usan la sesión de Django. Las dos pasan por IniciarSesionUseCase."""

    SPA = "spa"
    AUTORIZACION = "autorizacion"
```

```python
# usuarios/domain/vo/login_pendiente.py — el inicio de sesión a medias (módulo 92)
from dataclasses import dataclass

from usuarios.domain.enums.factor import Factor


@dataclass(frozen=True, slots=True)
class LoginPendiente:
    """Entre el primer factor y el segundo: unos minutos, unos pocos intentos y nada más. No es una sesión."""

    usuario_id: int
    primero: Factor
    canal: str  # Canal (enums/canal.py): dónde se abrirá la sesión al completarlo
    intentos: int = 0
    volver: str = "/"

    MAX_INTENTOS = 5

    @property
    def agotado(self) -> bool:
        return self.intentos >= self.MAX_INTENTOS
```

```python
# usuarios/domain/vo/factores_disponibles.py — con qué puede completar el segundo paso una cuenta (módulo 92)
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class FactoresDisponibles:
    """Con qué puede completar el segundo paso (o un step-up) esta cuenta."""

    totp: bool = False
    passkeys: bool = False
    recuperacion: bool = False
    contrasena: bool = False  # solo para el step-up de una cuenta sin MFA
    proveedores: list[str] = field(default_factory=list)  # ídem, sin contraseña: volver a entrar con el proveedor

    def lista(self) -> list[str]:
        nombres = {"totp": self.totp, "passkey": self.passkeys, "recuperacion": self.recuperacion,
                   "contrasena": self.contrasena}  # fmt: skip
        return [n for n, si in nombres.items() if si]

    def segundos(self) -> list[str]:
        """Los que completan el segundo paso del login."""
        return [n for n in self.lista() if n != "contrasena"]
```

- **`Autenticacion.con()`** devuelve una autenticación nueva con un factor más y **el momento de ahora**: lo usan el segundo paso (la contraseña de hace un minuto más el TOTP de ahora) y el *step-up*.
- **`multifactor`**: uno de los `PRIMEROS_FACTORES` más uno de los `SEGUNDOS_FACTORES`; contraseña + proveedor no (§4.3). Una *passkey* sola cuenta como dos factores, porque Gastos exige la verificación del usuario al entrar sin contraseña.
- **`aceptar(paso)`** rechaza el paso ya usado **y los anteriores**: con ±1 paso de tolerancia, el código del paso anterior aún "vale" para pyotp un rato después de usar el del actual.
- **`anotar_fallo`** pone una espera cada 5 fallos seguidos y, en el fallo 100, deja el segundo factor bloqueado sin fecha; devuelve el **aviso** que toca (`AvisoDeFallos`: a los 5 fallos y en el techo), y el *use case* lo publica. `exigir_desbloqueado` hace cumplir las dos cosas; `anotar_acierto` pone el contador a cero, y `desbloquear` (al recuperar la cuenta) también. Los fallos son de **cualquier** segundo factor: probar códigos de recuperación también cuenta.
- **`espera_tras`** (un *domain service*: la regla no es de un objeto) acota el exponente **antes** de elevar: `2 ** min(tramos - 1, 6)`. Sin eso, con 210 fallos el resultado no cabe en un `timedelta`.
- **`LoginPendiente`** es inmutable y no tiene nada que dé acceso: un `usuario_id`, el primer factor, el canal, los intentos y adónde volver.
- **`FactoresDisponibles`** es lo que se le ofrece a la persona: `segundos()` para el segundo paso, `lista()` (con la contraseña) para el *step-up*.

### 12.2 Las *passkeys*

Una *passkey* para el dominio es poco: de quién es, su id, su clave pública (en COSE, opaca para el dominio), el contador, su nombre y si está sincronizada. El nombre se valida aquí (lo pone la persona). `Reto`, `CredencialNueva` y `FirmaComprobada` son lo que el *port* `IWebAuthn` devuelve, ya sin nada de la librería.

```python
# usuarios/domain/bo/passkey.py — una passkey de una cuenta (módulo 92)
#
# Una passkey es un par de claves que crea el autenticador (el del móvil, el portátil, una llave USB o el gestor de
# contraseñas) para ESTE sitio (el rp_id): Gastos guarda la clave pública; la privada no sale del autenticador (o de
# su sincronización cifrada). Al entrar, el autenticador firma un reto de un solo uso: no hay nada que robar en Gastos
# ni nada que teclear en una web falsa (la firma incluye el origen).
from dataclasses import dataclass

from usuarios.domain.exceptions.nombre_de_passkey_no_valido_exception import NombreDePasskeyNoValidoException


@dataclass(eq=False)
class Passkey:
    usuario_id: int
    credencial_id: bytes  # lo elige el autenticador; único en el mundo
    clave_publica: bytes  # COSE (RFC 9052): la que comprueba las firmas
    contador: int  # signCount: si un autenticador lo lleva, solo puede crecer (uno que retrocede, ¿un clon?)
    nombre: str
    sincronizada: bool = False  # backup state (BS): vive en iCloud, Google Password Manager, 1Password…
    transportes: tuple[str, ...] = ()  # internal, hybrid, usb…: el navegador sabe por dónde buscarla
    id: int | None = None

    def __post_init__(self):
        self.nombre = (self.nombre or "").strip()
        if not 1 <= len(self.nombre) <= 60:
            raise NombreDePasskeyNoValidoException()
```

```python
# usuarios/domain/vo/reto.py — el reto de una ceremonia de WebAuthn (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Reto:
    """Lo que la SPA pasa a navigator.credentials (las opciones, en JSON) y el challenge que hay que recordar."""

    opciones: dict
    challenge: bytes
```

```python
# usuarios/domain/vo/credencial_nueva.py — una passkey recién creada por el autenticador (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CredencialNueva:
    credencial_id: bytes
    clave_publica: bytes
    contador: int
    sincronizada: bool
    transportes: tuple[str, ...] = ()
```

```python
# usuarios/domain/vo/firma_comprobada.py — lo que se sabe de una firma de WebAuthn comprobada (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FirmaComprobada:
    contador: int
    sincronizada: bool
```

### 12.3 Las sesiones

La sesión deja de ser "el par de *tokens*" y pasa a tener nombre: una sesión abierta es una `SesionAbierta` (con su `sid`, su `Autenticacion` y, en la SPA, los *tokens*); cuando falta el segundo factor, en su lugar hay un `SegundoFactorPendiente` (la clave del pendiente y qué factores ofrecer). `IniciarSesionUseCase` devuelve una de las dos, como OutputDTO, y el *adapter* de entrada sabe qué hacer con cada una (92b §15). El `Contexto` es desde dónde entra alguien. Tres funciones puras para el aviso de dispositivo nuevo y la pantalla de sesiones (`services/dispositivos.py`). Y la renovación: `ParDeTokens` lleva el `jti` del *refresh*, y `clasificar_refresh` (`services/renovacion.py`) decide qué es un *refresh* que no es el vigente (otra pestaña, en los 10 segundos de `MARGEN_ENTRE_PESTANAS`, o una reutilización, §7.2).

```python
# usuarios/domain/vo/contexto.py — desde dónde entra alguien (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Contexto:
    """Desde dónde entra alguien: lo pone el adapter de entrada (cabeceras y cookies de la petición)."""

    user_agent: str = ""
    ip: str = ""
    dispositivo: str = ""  # el valor de la cookie `dispositivo` (aleatorio, de este navegador); "" si no la trae
```

```python
# usuarios/domain/vo/sesion_abierta.py — una sesión recién abierta (módulo 92)
#
# La sesión como algo con nombre: desde dónde, cuándo y con qué factores
from dataclasses import dataclass

from usuarios.domain.vo.autenticacion import Autenticacion
from usuarios.domain.vo.par_de_tokens import ParDeTokens


@dataclass(frozen=True, slots=True)
class SesionAbierta:
    sid: str  # el identificador de la sesión: va en el refresh (y en el access) como claim `sid`
    autenticacion: Autenticacion
    tokens: ParDeTokens | None = None  # Canal.SPA; en Canal.AUTORIZACION la sesión es la de Django
    dispositivo: str = ""  # el que hay que dejar en la cookie (nuevo si no traía uno)
```

```python
# usuarios/domain/vo/segundo_factor_pendiente.py — en vez de la sesión: falta el segundo factor (módulo 92)
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SegundoFactorPendiente:
    """En vez de la sesión: falta el segundo factor. `clave` va en una cookie HttpOnly (o en la sesión del
    authorization server), nunca en una URL; `factores`, lo que la pantalla puede ofrecer."""

    clave: str
    factores: list[str] = field(default_factory=list)
```

```diff
diff --git a/backend/usuarios/domain/vo/par_de_tokens.py b/backend/usuarios/domain/vo/par_de_tokens.py
--- a/backend/usuarios/domain/vo/par_de_tokens.py
+++ b/backend/usuarios/domain/vo/par_de_tokens.py
@@ -1,3 +1,3 @@
-# usuarios/domain/vo/par_de_tokens.py — lo que recibe la SPA al entrar, con contraseña o con un proveedor (módulos 35 y 91)
+# usuarios/domain/vo/par_de_tokens.py — lo que recibe la SPA al entrar, con contraseña o con un proveedor (módulos 35, 91 y 92)
 from dataclasses import dataclass
 
@@ -7,2 +7,3 @@ class ParDeTokens:
     access: str  # JWT de 10 minutos: la SPA lo guarda en memoria
     refresh: str  # rota en cada uso: va en la cookie HttpOnly que solo viaja a /api/v1/auth/
+    jti: str = ""  # módulo 92: el identificador del refresh (su claim `jti`): la sesión recuerda cuál es el vigente
```

```python
# usuarios/domain/services/dispositivos.py — desde dónde entra alguien, para que lo reconozca (módulo 92)
import ipaddress
import re


def describir_dispositivo(user_agent: str) -> str:
    """'Mozilla/5.0 (Macintosh; …) Chrome/141…' → 'Chrome en macOS'. Para que la persona reconozca sus sesiones,
    no para identificar a nadie: el user agent lo escribe el navegador y se puede falsificar."""
    ua = user_agent or ""
    navegador = next(
        # En iOS todos usan WebKit y dicen "Safari/": Chrome se delata con CriOS/, Firefox con FxiOS/, Edge con EdgiOS/
        (n for patron, n in (("Edg/", "Edge"), ("EdgiOS/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                             ("FxiOS/", "Firefox"), ("Chrome/", "Chrome"), ("CriOS/", "Chrome"), ("Safari/", "Safari"))
         if patron in ua),
        "Navegador",
    )  # fmt: skip
    sistema = next(
        (s for patron, s in ((r"iPhone|iPad", "iOS"), (r"Android", "Android"), (r"Windows", "Windows"),
                             (r"Mac OS X|Macintosh", "macOS"), (r"CrOS", "ChromeOS"), (r"Linux", "Linux"))
         if re.search(patron, ua)),
        None,
    )  # fmt: skip
    return f"{navegador} en {sistema}" if sistema else navegador


def ip_aproximada(ip: str) -> str:
    """La red, no la máquina: /24 en IPv4 y /48 en IPv6. Basta para reconocer "es mi casa" y no guarda la IP exacta
    de nadie (minimización de datos, RGPD)."""
    try:
        direccion = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    prefijo = 24 if direccion.version == 4 else 48
    return str(ipaddress.ip_network(f"{direccion}/{prefijo}", strict=False))


def es_dispositivo_nuevo(*, conocido: bool, sesiones_anteriores: int) -> bool:
    """¿Avisar por email? Si este navegador no ha abierto nunca una sesión de esta cuenta… y la cuenta tiene alguna
    (la primera vez que alguien entra en su cuenta nueva no hay nada de lo que avisar)."""
    return not conocido and sesiones_anteriores > 0
```

```python
# usuarios/domain/enums/estado_renovacion.py — qué pasa al renovar una sesión (módulo 92)
from enum import StrEnum


class EstadoRenovacion(StrEnum):
    ROTADA = "rotada"  # era el vigente: se rota
    CONCURRENTE = "concurrente"  # el anterior, recién rotado por otra pestaña: un access, sin rotar
    REUTILIZADA = "reutilizada"  # uno ya rotado, fuera de ese margen: lo tiene alguien más
    CERRADA = "cerrada"  # la sesión está cerrada, ha caducado o no existe
```

```python
# usuarios/domain/vo/renovacion.py — el resultado de renovar una sesión (módulo 92)
from dataclasses import dataclass

from usuarios.domain.enums.estado_renovacion import EstadoRenovacion


@dataclass(frozen=True, slots=True)
class Renovacion:
    estado: EstadoRenovacion
    usuario_id: int | None = None
    descripcion: str = ""  # "Chrome en macOS": para el aviso si se cierra
```

```python
# usuarios/domain/services/renovacion.py — renovar la sesión: el refresh vigente, uno reutilizado y el de otra pestaña (módulo 92)
from datetime import timedelta

from usuarios.domain.enums.estado_renovacion import EstadoRenovacion

# ── Renovar la sesión: el refresh vigente, uno reutilizado y el de otra pestaña ──
# Dos pestañas de la SPA que arrancan a la vez piden su refresh con la misma cookie: una lo rota, la otra llega con el
# anterior un instante después. Eso no es un robo. Un refresh ya rotado que llega más tarde, sí lo parece.
MARGEN_ENTRE_PESTANAS = timedelta(seconds=10)


def clasificar_refresh(*, presentado: str, anterior: str, desde_la_rotacion: timedelta) -> EstadoRenovacion:
    """Un refresh de una sesión abierta que NO es el vigente: ¿la otra pestaña, o alguien que lo ha robado?"""
    if anterior and presentado == anterior and desde_la_rotacion <= MARGEN_ENTRE_PESTANAS:
        return EstadoRenovacion.CONCURRENTE
    return EstadoRenovacion.REUTILIZADA
```

`describir_dispositivo` no identifica a nadie (el *user agent* lo escribe el navegador y se falsifica): solo ayuda a reconocer "esta soy yo, en el móvil". `ip_aproximada` guarda la red, no la máquina.

### 12.4 Los métodos de acceso, los eventos y las excepciones

Una *passkey* también es una forma de entrar: `MetodosDeAcceso` la cuenta, y la regla del módulo 91 ("nunca sin forma de entrar") se aplica igual al borrar una *passkey* que al desvincular un proveedor.

```diff
diff --git a/backend/usuarios/domain/vo/metodos_de_acceso.py b/backend/usuarios/domain/vo/metodos_de_acceso.py
--- a/backend/usuarios/domain/vo/metodos_de_acceso.py
+++ b/backend/usuarios/domain/vo/metodos_de_acceso.py
@@ -1,3 +1,3 @@
-# usuarios/domain/vo/metodos_de_acceso.py — que nadie se quede sin forma de entrar (módulo 91)
+# usuarios/domain/vo/metodos_de_acceso.py — que nadie se quede sin forma de entrar (módulos 91 y 92)
 from dataclasses import dataclass, replace
 
@@ -9,14 +9,21 @@ from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoM
 @dataclass(frozen=True, slots=True)
 class MetodosDeAcceso:
-    """Las formas de entrar de una cuenta: su contraseña (si tiene) y sus identidades externas."""
+    """Las formas de entrar de una cuenta: su contraseña (si tiene), sus identidades externas y (módulo 92) sus
+    passkeys, que también abren la sesión por sí solas."""
 
     contrasena: bool
     proveedores: frozenset[Proveedor]
+    passkeys: int = 0
 
     def sin(self, proveedor: Proveedor) -> "MetodosDeAcceso":
         if proveedor not in self.proveedores:
             raise IdentidadNoVinculadaException()
-        quedan = replace(self, proveedores=self.proveedores - {proveedor})
-        if not quedan.contrasena and not quedan.proveedores:
+        return replace(self, proveedores=self.proveedores - {proveedor})._quedan_formas_de_entrar()
+
+    def sin_una_passkey(self) -> "MetodosDeAcceso":
+        return replace(self, passkeys=self.passkeys - 1)._quedan_formas_de_entrar()
+
+    def _quedan_formas_de_entrar(self) -> "MetodosDeAcceso":
+        if not self.contrasena and not self.proveedores and self.passkeys <= 0:
             raise UltimoMetodoDeAccesoException()
-        return quedan
+        return self
```

Dos eventos nuevos, que acaban en un email (92b §14.6): el inicio de sesión desde un dispositivo nuevo y los cambios de seguridad (con las señales de ataque y la recuperación de la cuenta).

```python
# usuarios/domain/events/inicio_desde_dispositivo_nuevo_event.py — (módulo 92)
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class InicioDesdeDispositivoNuevoEvent:
    usuario_id: int
    dispositivo: str  # "Chrome en macOS"
    ip: str  # aproximada: "83.45.120.0/24"
    momento: datetime
```

```python
# usuarios/domain/events/seguridad_cambiada_event.py — (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True)
class SeguridadCambiadaEvent:
    """Un cambio en la forma de entrar (el MFA activado o desactivado, una passkey más o menos) o una señal de que
    alguien lo está intentando (fallos seguidos del segundo factor, un refresh token reutilizado), y la recuperación
    de la cuenta."""

    usuario_id: int
    cambio: str  # "mfa_activado", "passkey_registrada", "fallos_segundo_factor", "contrasena_recuperada"…
    detalle: str = ""  # el nombre de la passkey, el dispositivo de la sesión cerrada
```

Las excepciones, una por archivo, cada una con su código y su *status* (el `application/problem+json` del módulo 37). Fíjate en cuatro: `SegundoFactorBloqueadoException` es un **429** con los segundos que faltan (van en el `**contexto` de `DominioException`, `SegundoFactorBloqueadoException(segundos=…)`, y el manejador de errores los pone en `Retry-After`); `SegundoFactorBloqueadoHastaRecuperarException`, el del techo, es su variante **sin** segundos (esperar no sirve); `PasskeyNoValidaException` es **una sola**, diga lo que diga la librería (el motivo va al *log*, no a quien prueba); y `LoginPendienteNoValidoException` no distingue "caducado", "agotado" y "de otro canal".

```python
# usuarios/domain/exceptions/segundo_factor_bloqueado_exception.py — (módulo 92)
from core.domain.exceptions.dominio_exception import DominioException


class SegundoFactorBloqueadoException(DominioException):
    codigo = "segundo_factor_bloqueado"
    status = 429
    mensaje = "Demasiados intentos fallidos. Espera unos minutos y vuelve a probar."
```

```python
# usuarios/domain/exceptions/segundo_factor_bloqueado_hasta_recuperar_exception.py — (módulo 92)
from usuarios.domain.exceptions.segundo_factor_bloqueado_exception import SegundoFactorBloqueadoException


class SegundoFactorBloqueadoHastaRecuperarException(SegundoFactorBloqueadoException):
    """El techo de fallos seguidos (TECHO_DE_FALLOS): ya no se espera, se recupera la cuenta. Sin Retry-After."""

    codigo = "segundo_factor_bloqueado_hasta_recuperar"
    mensaje = (
        "Demasiados intentos fallidos seguidos: la verificación en dos pasos está bloqueada. Para desbloquearla, "
        "recupera tu contraseña con «¿Has olvidado tu contraseña?»."
    )
```

```python
# usuarios/domain/exceptions/passkey_no_valida_exception.py — (módulo 92)
from core.domain.exceptions.dominio_exception import DominioException


class PasskeyNoValidaException(DominioException):
    """La respuesta del autenticador no cuadra (firma, origen, rp_id, challenge, contador) o no es de esta cuenta."""

    codigo = "passkey_no_valida"
    status = 400
    mensaje = "No se ha podido comprobar la passkey. Vuelve a intentarlo."
```

```python
# usuarios/domain/exceptions/login_pendiente_no_valido_exception.py — (módulo 92)
from core.domain.exceptions.dominio_exception import DominioException


class LoginPendienteNoValidoException(DominioException):
    """Sin la cookie del primer paso, caducada, agotada o de otro canal: hay que volver a empezar."""

    codigo = "login_pendiente_no_valido"
    status = 401
    mensaje = "El inicio de sesión ha caducado. Vuelve a entrar."
```

Las demás: `CodigoNoValidoException`, `ContrasenaIncorrectaException`, `MfaYaActivoException`, `MfaNoActivoException`, `NombreDePasskeyNoValidoException`, `PasskeyNoEncontradaException`, `SesionCerradaException` y `SesionNoEncontradaException`.

### 12.5 Las interfaces (del dominio y de la aplicación)

`ISesiones` crece (abrir con nombre, el primer *refresh*, leer la autenticación, el *step-up*, rotar el *refresh* vigente, cerrar una o las demás, reconocer el dispositivo) e `ITokens.emitir` recibe el `sid` (y devuelve el `jti`). Lo nuevo: dos *command repositories* en el dominio (el segundo factor y las *passkeys*), dos *query services* para las pantallas («Seguridad» y «Sesiones», con sus *read models*) y seis *ports* en `application/ports/`: el TOTP, el QR, los códigos de recuperación, las ceremonias WebAuthn, los retos y los *logins* pendientes. Lee los *docstrings*: son el contrato que comprueban los *contract tests* (92c §20.4).

Los *ports* de `application/ports/`: lo que los *use cases* piden al exterior.

```diff
diff --git a/backend/usuarios/application/ports/i_codigo_qr.py b/backend/usuarios/application/ports/i_codigo_qr.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_codigo_qr.py
@@ -0,0 +1,8 @@
+# usuarios/application/ports/i_codigo_qr.py — el QR del alta del TOTP (módulo 92)
+from abc import ABC, abstractmethod
+
+
+class ICodigoQr(ABC):
+    @abstractmethod
+    def svg(self, texto: str) -> str:
+        """El QR de `texto` (el otpauth://), como data URI de un SVG: la SPA lo pinta en un <img>."""
diff --git a/backend/usuarios/application/ports/i_codigos_de_recuperacion.py b/backend/usuarios/application/ports/i_codigos_de_recuperacion.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_codigos_de_recuperacion.py
@@ -0,0 +1,19 @@
+# usuarios/application/ports/i_codigos_de_recuperacion.py (módulo 92)
+from abc import ABC, abstractmethod
+
+
+class ICodigosDeRecuperacion(ABC):
+    @abstractmethod
+    def generar(self, usuario_id: int) -> list[str]:
+        """Diez nuevos (los anteriores dejan de valer). Se enseñan UNA vez: se guardan con hash."""
+
+    @abstractmethod
+    def usar(self, usuario_id: int, codigo: str) -> bool:
+        """True si es uno de los suyos sin usar; y ya no vale más."""
+
+    @abstractmethod
+    def quedan(self, usuario_id: int) -> int:
+        """Cuántos le quedan sin usar."""
+
+    @abstractmethod
+    def borrar(self, usuario_id: int) -> None: ...
diff --git a/backend/usuarios/application/ports/i_pendientes.py b/backend/usuarios/application/ports/i_pendientes.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_pendientes.py
@@ -0,0 +1,23 @@
+# usuarios/application/ports/i_pendientes.py (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.vo.login_pendiente import LoginPendiente
+
+
+class IPendientes(ABC):
+    """Los inicios de sesión a medias (falta el segundo factor). Clave aleatoria → LoginPendiente, unos minutos."""
+
+    @abstractmethod
+    def guardar(self, pendiente: LoginPendiente) -> str: ...
+
+    @abstractmethod
+    def leer(self, clave: str) -> LoginPendiente | None: ...
+
+    @abstractmethod
+    def intento(self, clave: str) -> bool:
+        """Anota un intento ANTES de comprobar el factor. False si ya no quedan (y se borra: vuelta a la contraseña)."""
+
+    @abstractmethod
+    def consumir(self, clave: str) -> LoginPendiente | None:
+        """UNA vez: dos peticiones con el mismo segundo factor no abren dos sesiones."""
+        ...
diff --git a/backend/usuarios/application/ports/i_retos.py b/backend/usuarios/application/ports/i_retos.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_retos.py
@@ -0,0 +1,12 @@
+# usuarios/application/ports/i_retos.py (módulo 92)
+from abc import ABC, abstractmethod
+
+
+class IRetos(ABC):
+    """Los challenges de WebAuthn mientras el navegador habla con el autenticador: unos minutos y un solo uso."""
+
+    @abstractmethod
+    def guardar(self, ambito: str, challenge: bytes) -> None: ...
+
+    @abstractmethod
+    def consumir(self, ambito: str) -> bytes | None: ...
diff --git a/backend/usuarios/application/ports/i_sesiones.py b/backend/usuarios/application/ports/i_sesiones.py
--- a/backend/usuarios/application/ports/i_sesiones.py
+++ b/backend/usuarios/application/ports/i_sesiones.py
@@ -1,8 +1,54 @@
-# usuarios/application/ports/i_sesiones.py (módulo 88)
+# usuarios/application/ports/i_sesiones.py — las sesiones de una cuenta (módulos 88 y 92)
 from abc import ABC, abstractmethod
 
+from usuarios.domain.enums.canal import Canal
+from usuarios.domain.vo.autenticacion import Autenticacion
+from usuarios.domain.vo.contexto import Contexto
+from usuarios.domain.vo.renovacion import Renovacion
+
 
 class ISesiones(ABC):
     @abstractmethod
     def cerrar_todas(self, usuario_id: int) -> None:
-        """Invalida todos sus refresh tokens: las demás sesiones tendrán que volver a entrar."""
+        """Cierra todas sus sesiones: sus refresh tokens dejan de renovar y sus access, de valer."""
+
+    # Módulo 92: cada sesión, con nombre (sid), desde dónde, cuándo y con qué factores
+    @abstractmethod
+    def abrir(self, *, usuario_id: int, canal: Canal, autenticacion: Autenticacion, contexto: Contexto) -> str:
+        """Devuelve el sid. Recuerda el dispositivo (la cookie, con hash) para reconocerlo la próxima vez. Caduca
+        como su credencial: la de la SPA, como su refresh; la del authorization server, como su sesión de Django."""
+
+    @abstractmethod
+    def refresh_emitido(self, sid: str, jti: str) -> None:
+        """El primer refresh de la sesión (la SPA): el vigente."""
+
+    @abstractmethod
+    def autenticacion(self, sid: str) -> Autenticacion | None:
+        """La de una sesión abierta; None si está cerrada, ha caducado o no existe."""
+
+    @abstractmethod
+    def reautenticada(self, sid: str, autenticacion: Autenticacion) -> None:
+        """Tras un step-up: la sesión pasa a tener los factores y el momento (auth_time) de `autenticacion`."""
+
+    @abstractmethod
+    def rotar(self, sid: str, *, presentado: str, nuevo: str, contexto: Contexto) -> Renovacion:
+        """Si `presentado` es el refresh vigente de una sesión abierta, `nuevo` pasa a serlo (de una vez: de dos
+        peticiones con el mismo, solo una rota), con el último uso y la caducidad renovados. Si no, por qué no."""
+
+    @abstractmethod
+    def cerrar(self, usuario_id: int, sid: str) -> None:
+        """La sesión de ESE usuario (SesionNoEncontradaException si no es suya o ya está cerrada): su refresh ya no la
+        renueva y su access se rechaza desde ya."""
+
+    @abstractmethod
+    def cerrar_las_demas(self, usuario_id: int, sid: str) -> int:
+        """Cierra sus sesiones abiertas menos `sid` (la de quien lo pide), como `cerrar`. Devuelve cuántas."""
+
+    @abstractmethod
+    def dispositivo_conocido(self, usuario_id: int, dispositivo: str) -> bool:
+        """Si alguna de sus sesiones (abierta o cerrada) se abrió desde ese dispositivo (la cookie, con hash)."""
+
+    @abstractmethod
+    def cuantas(self, usuario_id: int) -> int:
+        """Las que ha abierto alguna vez (abiertas o cerradas)."""
+        ...
diff --git a/backend/usuarios/application/ports/i_tokens.py b/backend/usuarios/application/ports/i_tokens.py
--- a/backend/usuarios/application/ports/i_tokens.py
+++ b/backend/usuarios/application/ports/i_tokens.py
@@ -1,3 +1,3 @@
-# usuarios/application/ports/i_tokens.py (módulo 91)
+# usuarios/application/ports/i_tokens.py (módulos 91 y 92)
 from abc import ABC, abstractmethod
 
@@ -7,4 +7,6 @@ from usuarios.domain.vo.par_de_tokens import ParDeTokens
 class ITokens(ABC):
     @abstractmethod
-    def emitir(self, usuario_id: int) -> ParDeTokens:
-        """El par de tokens de la SPA (módulo 35). Anota el último login."""
+    def emitir(self, usuario_id: int, sid: str) -> ParDeTokens:
+        """El par de tokens de la SPA (módulo 35), con el sid de su sesión (y el jti del refresh). Anota el último
+        login."""
+        ...
diff --git a/backend/usuarios/application/ports/i_totp.py b/backend/usuarios/application/ports/i_totp.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_totp.py
@@ -0,0 +1,19 @@
+# usuarios/application/ports/i_totp.py (módulo 92)
+from abc import ABC, abstractmethod
+from datetime import datetime
+
+
+class ITotp(ABC):
+    """RFC 6238: códigos de 6 cifras cada 30 s a partir de un secreto compartido."""
+
+    @abstractmethod
+    def nuevo_secreto(self) -> str: ...
+
+    @abstractmethod
+    def paso(self, secreto: str, codigo: str, ahora: datetime) -> int | None:
+        """El paso (ahora ±1, por los relojes que no van a la par) cuyo código es `codigo`; None si ninguno."""
+
+    @abstractmethod
+    def uri(self, secreto: str, cuenta: str) -> str:
+        """otpauth://totp/Gastos:ana@…?secret=…&issuer=Gastos: lo que lleva el QR."""
+        ...
diff --git a/backend/usuarios/application/ports/i_webauthn.py b/backend/usuarios/application/ports/i_webauthn.py
--- /dev/null
+++ b/backend/usuarios/application/ports/i_webauthn.py
@@ -0,0 +1,31 @@
+# usuarios/application/ports/i_webauthn.py (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.bo.passkey import Passkey
+from usuarios.domain.vo.credencial_nueva import CredencialNueva
+from usuarios.domain.vo.firma_comprobada import FirmaComprobada
+from usuarios.domain.vo.reto import Reto
+
+
+class IWebAuthn(ABC):
+    """Las ceremonias de WebAuthn: las opciones para el navegador y la comprobación de su respuesta (firma, challenge,
+    origen, rp_id, flags y contador). El rp_id y el origen son los del entorno."""
+
+    @abstractmethod
+    def opciones_de_registro(self, *, manija: bytes, cuenta: str, nombre: str, excluir: list[bytes]) -> Reto: ...
+
+    @abstractmethod
+    def comprobar_registro(self, respuesta: dict, challenge: bytes) -> CredencialNueva: ...
+
+    @abstractmethod
+    def opciones_de_entrada(self, *, permitir: list[Passkey], exigir_verificacion: bool) -> Reto:
+        """`permitir` vacía: discoverable credentials (el autenticador ofrece las suyas para este sitio)."""
+
+    @abstractmethod
+    def credencial(self, respuesta: dict) -> tuple[bytes, bytes | None]:
+        """(rawId, userHandle) de una respuesta, sin comprobar nada: para saber de qué passkey es."""
+
+    @abstractmethod
+    def comprobar_entrada(
+        self, respuesta: dict, challenge: bytes, passkey: Passkey, *, exigir_verificacion: bool
+    ) -> FirmaComprobada: ...
```

Los *read models* de las dos pantallas («Seguridad» y «Sesiones»):

```diff
diff --git a/backend/usuarios/domain/read_models/acceso.py b/backend/usuarios/domain/read_models/acceso.py
--- a/backend/usuarios/domain/read_models/acceso.py
+++ b/backend/usuarios/domain/read_models/acceso.py
@@ -1,3 +1,3 @@
-# usuarios/domain/read_models/acceso.py — las formas de entrar de una cuenta (módulo 91)
+# usuarios/domain/read_models/acceso.py — las formas de entrar de una cuenta (módulos 91 y 92)
 from dataclasses import dataclass
 
@@ -9,2 +9,3 @@ class Acceso:
     contrasena: bool
     identidades: tuple[IdentidadVinculada, ...] = ()
+    passkeys: int = 0  # módulo 92: también son formas de entrar
diff --git a/backend/usuarios/domain/read_models/passkey_registrada.py b/backend/usuarios/domain/read_models/passkey_registrada.py
--- /dev/null
+++ b/backend/usuarios/domain/read_models/passkey_registrada.py
@@ -0,0 +1,12 @@
+# usuarios/domain/read_models/passkey_registrada.py — una passkey, en la pantalla «Seguridad» (módulo 92)
+from dataclasses import dataclass
+from datetime import datetime
+
+
+@dataclass(frozen=True, slots=True)
+class PasskeyRegistrada:
+    id: int
+    nombre: str
+    sincronizada: bool
+    creada: datetime
+    ultimo_uso: datetime | None
diff --git a/backend/usuarios/domain/read_models/seguridad.py b/backend/usuarios/domain/read_models/seguridad.py
--- /dev/null
+++ b/backend/usuarios/domain/read_models/seguridad.py
@@ -0,0 +1,11 @@
+# usuarios/domain/read_models/seguridad.py — la verificación en dos pasos y las passkeys de una cuenta (módulo 92)
+from dataclasses import dataclass
+
+from usuarios.domain.read_models.passkey_registrada import PasskeyRegistrada
+
+
+@dataclass(frozen=True, slots=True)
+class Seguridad:
+    mfa: bool  # la verificación en dos pasos (TOTP) está activa
+    codigos_restantes: int
+    passkeys: tuple[PasskeyRegistrada, ...] = ()
diff --git a/backend/usuarios/domain/read_models/sesion_activa.py b/backend/usuarios/domain/read_models/sesion_activa.py
--- /dev/null
+++ b/backend/usuarios/domain/read_models/sesion_activa.py
@@ -0,0 +1,15 @@
+# usuarios/domain/read_models/sesion_activa.py — una sesión abierta, en la pantalla «Sesiones» (módulo 92)
+from dataclasses import dataclass
+from datetime import datetime
+
+
+@dataclass(frozen=True, slots=True)
+class SesionActiva:
+    sid: str
+    canal: str  # "spa" o "autorizacion" (las páginas donde se da acceso a otras aplicaciones)
+    dispositivo: str  # "Chrome en macOS"
+    ip: str  # aproximada
+    creada: datetime
+    ultimo_uso: datetime
+    factores: tuple[str, ...]
+    actual: bool  # es la de esta petición
```

Los repositorios y *query services* del dominio:

```diff
diff --git a/backend/usuarios/domain/repositories/i_passkey_command_repository.py b/backend/usuarios/domain/repositories/i_passkey_command_repository.py
--- /dev/null
+++ b/backend/usuarios/domain/repositories/i_passkey_command_repository.py
@@ -0,0 +1,27 @@
+# usuarios/domain/repositories/i_passkey_command_repository.py — las passkeys de cada cuenta (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.bo.passkey import Passkey
+
+
+class IPasskeyCommandRepository(ABC):
+    @abstractmethod
+    def de_usuario(self, usuario_id: int) -> list[Passkey]: ...
+
+    @abstractmethod
+    def por_credencial(self, credencial_id: bytes) -> Passkey | None: ...
+
+    @abstractmethod
+    def guardar(self, passkey: Passkey) -> None:
+        """Nueva (pone el id) o un uso (contador y sincronizada)."""
+
+    @abstractmethod
+    def borrar(self, usuario_id: int, passkey_id: int) -> str:
+        """Devuelve su nombre. PasskeyNoEncontradaException si no es de ese usuario."""
+
+    @abstractmethod
+    def manija(self, usuario_id: int) -> bytes:
+        """El user handle de WebAuthn: aleatorio y fijo por cuenta (ni el id ni el email: no identifica a nadie)."""
+
+    @abstractmethod
+    def usuario_de_manija(self, manija: bytes) -> int | None: ...
diff --git a/backend/usuarios/domain/repositories/i_segundo_factor_command_repository.py b/backend/usuarios/domain/repositories/i_segundo_factor_command_repository.py
--- /dev/null
+++ b/backend/usuarios/domain/repositories/i_segundo_factor_command_repository.py
@@ -0,0 +1,16 @@
+# usuarios/domain/repositories/i_segundo_factor_command_repository.py — el segundo factor de cada cuenta (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.bo.segundo_factor import SegundoFactor
+
+
+class ISegundoFactorCommandRepository(ABC):
+    @abstractmethod
+    def de(self, usuario_id: int, *, bloquear: bool = False) -> SegundoFactor:
+        """El de esa cuenta (uno vacío si nunca lo ha configurado). Con `bloquear`, nadie más lo cambia hasta el final
+        de la transacción: dos intentos a la vez con el mismo código no lo aceptan los dos."""
+
+    @abstractmethod
+    def guardar(self, segundo: SegundoFactor) -> None:
+        """Cifra el secreto antes de guardarlo."""
+        ...
diff --git a/backend/usuarios/domain/repositories/i_seguridad_query_service.py b/backend/usuarios/domain/repositories/i_seguridad_query_service.py
--- /dev/null
+++ b/backend/usuarios/domain/repositories/i_seguridad_query_service.py
@@ -0,0 +1,10 @@
+# usuarios/domain/repositories/i_seguridad_query_service.py — lectura: la pantalla «Seguridad» (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.read_models.seguridad import Seguridad
+
+
+class ISeguridadQueryService(ABC):
+    @abstractmethod
+    def de_usuario(self, usuario_id: int) -> Seguridad:
+        """La verificación en dos pasos y las passkeys de una cuenta, para la pantalla «Seguridad»."""
diff --git a/backend/usuarios/domain/repositories/i_sesion_activa_query_service.py b/backend/usuarios/domain/repositories/i_sesion_activa_query_service.py
--- /dev/null
+++ b/backend/usuarios/domain/repositories/i_sesion_activa_query_service.py
@@ -0,0 +1,10 @@
+# usuarios/domain/repositories/i_sesion_activa_query_service.py — lectura: la pantalla «Sesiones» (módulo 92)
+from abc import ABC, abstractmethod
+
+from usuarios.domain.read_models.sesion_activa import SesionActiva
+
+
+class ISesionActivaQueryService(ABC):
+    @abstractmethod
+    def de_usuario(self, usuario_id: int, sid_actual: str | None) -> list[SesionActiva]:
+        """Las abiertas (ni cerradas ni caducadas), la más reciente primero."""
```

---

## 13. La aplicación

### 13.1 Abrir una sesión, el segundo paso, el *step-up* y cerrar sesiones

En el 91, `IniciarSesionUseCase` era el único sitio donde se abría una sesión; ahora, además, **decide si falta el segundo factor**. Lo que comparten el inicio de sesión, el segundo paso y el *step-up* vive en `application/shared/` (como lo que comparten los *use cases* de finanzas, módulo 87). Léelo en este orden:

1. **`IniciarSesionUseCase`**: cuenta activa; ¿hace falta el segundo factor? Si sí, guarda un `LoginPendiente` y devuelve un `SegundoFactorPendienteOutputDTO` con los factores que se pueden ofrecer (`FactoresDeCuenta`). Si no, abre la sesión.
2. **`AperturaDeSesion.abrir`**: la sesión de verdad. Vuelve a mirar que la cuenta siga activa: entre la contraseña y el segundo paso pueden pasar cinco minutos, y soporte puede haberla desactivado. La *cookie* del dispositivo (una nueva si no traía), la fila con su `sid`, el aviso si el dispositivo es nuevo y, en la SPA, los *tokens* con el `sid` dentro (y el `jti` del *refresh*, el vigente, en la fila). Solo la usan `IniciarSesionUseCase` y el segundo paso.
3. **`ComprobarFactor`**: comprueba **un** factor (TOTP, recuperación, contraseña o *passkey*) y lleva la cuenta de los fallos, con sus avisos. Devuelve un `Comprobacion` en vez de lanzar: el fallo **tiene que quedar guardado**, y una excepción dentro de la transacción del *use case* lo desharía.
4. **`CompletarSegundoFactorUseCase`**: el pendiente (de este canal, `leer_pendiente`), **el intento contado antes de comprobar** (5 y se acabó), la comprobación y el error, o el éxito: consume el pendiente **una vez** y abre la sesión por el mismo `AperturaDeSesion`, con los dos factores. Devuelve la sesión y el pendiente consumido: el *adapter* del *authorization server* necesita su `usuario_id` para abrir también la sesión de Django (la SPA no lo usa).
5. **`ReautenticarUseCase`**: el *step-up*. Con MFA, TOTP o *passkey*; sin él, contraseña o *passkey*. Apunta la nueva autenticación en la sesión.
6. **`fallo_cerrado`**: lo que envuelve la transacción de los dos anteriores. Un error de dominio sigue su camino; cualquier otra cosa (no se ha podido guardar el fallo) se anota en el *log* y sale como un bloqueo, nunca como un 500 que se puede repetir sin límite.
7. **`RenovarSesionUseCase`**: rota el *refresh* vigente; uno reutilizado cierra la sesión y avisa; el de otra pestaña recibe solo un *access* (§7.2). **`CerrarSesionUseCase`** y **`CerrarLasDemasUseCase`**: lo que usan el *logout* y «Sesiones».

```python
# usuarios/application/iniciar_sesion_use_case/dtos/iniciar_sesion_input_dto.py (módulos 35, 91 y 92)
from dataclasses import dataclass

from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.domain.vo.contexto import Contexto


@dataclass(frozen=True)
class IniciarSesionInputDTO:
    usuario_id: int
    factor: Factor  # el primero: CONTRASENA, PROVEEDOR o PASSKEY
    canal: Canal = Canal.SPA  # o la sesión de Django del authorization server (módulo 92)
    contexto: Contexto = Contexto()
    volver: str = "/"  # adónde ir tras el segundo paso (la vuelta de un proveedor: una ruta ya comprobada)
    passkey_sincronizada: bool = False
```

```python
# usuarios/application/iniciar_sesion_use_case/iniciar_sesion_use_case.py — abrir una sesión, o pedir antes el segundo factor (módulos 35, 91 y 92)
from core.application.ports.i_reloj import IReloj
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.application.iniciar_sesion_use_case.i_iniciar_sesion_use_case import IIniciarSesionUseCase
from usuarios.application.ports.i_pendientes import IPendientes
from usuarios.application.shared.apertura_de_sesion import AperturaDeSesion
from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.application.shared.factores_de_cuenta import FactoresDeCuenta
from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository
from usuarios.domain.services.factores import exige_segundo_factor
from usuarios.domain.vo.autenticacion import Autenticacion
from usuarios.domain.vo.login_pendiente import LoginPendiente
from usuarios.domain.vo.segundo_factor_pendiente import SegundoFactorPendiente


class IniciarSesionUseCase(IIniciarSesionUseCase):
    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        segundos: ISegundoFactorCommandRepository,
        pendientes: IPendientes,
        factores: FactoresDeCuenta,
        apertura: AperturaDeSesion,
        reloj: IReloj,
    ):
        self.cuentas, self.segundos, self.pendientes = cuentas, segundos, pendientes
        self.factores, self.apertura, self.reloj = factores, apertura, reloj

    def ejecutar(self, entrada: IniciarSesionInputDTO) -> SesionAbiertaOutputDTO | SegundoFactorPendienteOutputDTO:
        if not self.cuentas.activa(entrada.usuario_id):  # desactivada por soporte: ni con la contraseña ni con Google
            raise CuentaDesactivadaException()
        if exige_segundo_factor(entrada.factor, mfa_activo=self.segundos.de(entrada.usuario_id).activo):
            pendiente = LoginPendiente(entrada.usuario_id, entrada.factor, entrada.canal, volver=entrada.volver)
            clave = self.pendientes.guardar(pendiente)
            return SegundoFactorPendienteOutputDTO.desde_vo(
                SegundoFactorPendiente(clave, self.factores.de(entrada.usuario_id).segundos())
            )
        autenticacion = Autenticacion(frozenset({entrada.factor}), self.reloj.ahora(), entrada.passkey_sincronizada)
        sesion = self.apertura.abrir(entrada.usuario_id, autenticacion, entrada.canal, entrada.contexto)
        return SesionAbiertaOutputDTO.desde_vo(sesion)
```

```python
# usuarios/application/shared/factores_de_cuenta.py — con qué puede completar una cuenta el segundo paso (módulo 92)
from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository
from usuarios.domain.vo.factores_disponibles import FactoresDisponibles


class FactoresDeCuenta:
    """Lo que la pantalla del segundo paso (o la del step-up) puede ofrecer a una cuenta."""

    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        segundos: ISegundoFactorCommandRepository,
        codigos: ICodigosDeRecuperacion,
        passkeys: IPasskeyCommandRepository,
    ):
        self.cuentas, self.segundos, self.codigos, self.passkeys = cuentas, segundos, codigos, passkeys

    def de(self, usuario_id: int) -> FactoresDisponibles:
        return FactoresDisponibles(
            totp=self.segundos.de(usuario_id).activo,
            passkeys=bool(self.passkeys.de_usuario(usuario_id)),
            recuperacion=self.codigos.quedan(usuario_id) > 0,
            contrasena=self.cuentas.tiene_contrasena(usuario_id),
        )
```

```python
# usuarios/application/shared/apertura_de_sesion.py — abrir la sesión, ya con todos los factores (módulo 92)
import secrets

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.ports.i_sesiones import ISesiones
from usuarios.application.ports.i_tokens import ITokens
from usuarios.domain.enums.canal import Canal
from usuarios.domain.events.inicio_desde_dispositivo_nuevo_event import InicioDesdeDispositivoNuevoEvent
from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.services.dispositivos import describir_dispositivo, es_dispositivo_nuevo, ip_aproximada
from usuarios.domain.vo.autenticacion import Autenticacion
from usuarios.domain.vo.contexto import Contexto
from usuarios.domain.vo.sesion_abierta import SesionAbierta


class AperturaDeSesion:
    """La sesión, ya con todos los factores que hacían falta. Solo la usan IniciarSesionUseCase y el segundo paso
    (CompletarSegundoFactorUseCase): es el final común de cualquier forma de entrar."""

    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        sesiones: ISesiones,
        tokens: ITokens,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.cuentas, self.sesiones, self.tokens, self.eventos, self.uow = cuentas, sesiones, tokens, eventos, uow

    def abrir(self, usuario_id: int, autenticacion: Autenticacion, canal: Canal, contexto: Contexto) -> SesionAbierta:
        # Otra vez, aquí: entre la contraseña y el segundo paso pueden pasar 5 minutos, y soporte puede haberla desactivado
        if not self.cuentas.activa(usuario_id):
            raise CuentaDesactivadaException()
        dispositivo = contexto.dispositivo or secrets.token_urlsafe(32)  # la primera vez: una cookie nueva
        contexto = Contexto(contexto.user_agent, contexto.ip, dispositivo)
        with self.uow:
            nuevo = es_dispositivo_nuevo(
                conocido=self.sesiones.dispositivo_conocido(usuario_id, dispositivo),
                sesiones_anteriores=self.sesiones.cuantas(usuario_id),
            )
            sid = self.sesiones.abrir(
                usuario_id=usuario_id, canal=canal, autenticacion=autenticacion, contexto=contexto
            )
            if nuevo:  # un aviso al email de la cuenta: "¿has sido tú?"
                self.eventos.publicar(
                    InicioDesdeDispositivoNuevoEvent(
                        usuario_id, describir_dispositivo(contexto.user_agent), ip_aproximada(contexto.ip),
                        autenticacion.momento,
                    )
                )  # fmt: skip
            # La sesión del authorization server la abre su adapter (django.contrib.auth.login): aquí, sin tokens
            tokens = self.tokens.emitir(usuario_id, sid) if canal is Canal.SPA else None
            if tokens is not None:
                self.sesiones.refresh_emitido(sid, tokens.jti)  # el vigente: solo ese renueva la sesión
        return SesionAbierta(sid, autenticacion, tokens, dispositivo)
```

```python
# usuarios/application/shared/dtos/sesion_abierta_output_dto.py — una sesión recién abierta (módulo 92)
from dataclasses import dataclass

from usuarios.application.shared.dtos.autenticacion_output_dto import AutenticacionOutputDTO
from usuarios.application.shared.dtos.par_de_tokens_output_dto import ParDeTokensOutputDTO
from usuarios.domain.vo.sesion_abierta import SesionAbierta


@dataclass(frozen=True)
class SesionAbiertaOutputDTO:
    sid: str  # va en el refresh (y en el access) como claim `sid`
    autenticacion: AutenticacionOutputDTO
    tokens: ParDeTokensOutputDTO | None  # Canal.SPA; en Canal.AUTORIZACION la sesión es la de Django
    dispositivo: str  # el que hay que dejar en la cookie (nuevo si no traía uno)

    @classmethod
    def desde_vo(cls, sesion: SesionAbierta) -> "SesionAbiertaOutputDTO":
        return cls(
            sid=sesion.sid,
            autenticacion=AutenticacionOutputDTO.desde_vo(sesion.autenticacion),
            tokens=ParDeTokensOutputDTO.desde_vo(sesion.tokens) if sesion.tokens is not None else None,
            dispositivo=sesion.dispositivo,
        )
```

```python
# usuarios/application/shared/dtos/autenticacion_output_dto.py — cómo y cuándo se autenticó una sesión (módulo 92)
from dataclasses import dataclass
from datetime import datetime

from usuarios.domain.enums.factor import Factor
from usuarios.domain.vo.autenticacion import Autenticacion


@dataclass(frozen=True)
class AutenticacionOutputDTO:
    factores: frozenset[Factor]
    momento: datetime  # el `auth_time` de OIDC
    passkey_sincronizada: bool
    multifactor: bool
    amr: list[str]  # RFC 8176: "pwd", "otp", "fed", "hwk"/"swk", "user", "mfa"
    acr: str  # urn:gastos:acr:1fa o urn:gastos:acr:mfa

    @classmethod
    def desde_vo(cls, autenticacion: Autenticacion) -> "AutenticacionOutputDTO":
        return cls(
            factores=autenticacion.factores,
            momento=autenticacion.momento,
            passkey_sincronizada=autenticacion.passkey_sincronizada,
            multifactor=autenticacion.multifactor,
            amr=autenticacion.amr(),
            acr=autenticacion.acr(),
        )
```

```python
# usuarios/application/shared/comprobacion.py — el resultado de comprobar un factor (módulo 92)
from dataclasses import dataclass


@dataclass(frozen=True)
class Comprobacion:
    error: Exception | None = None  # CodigoNoValidoException, PasskeyNoValidaException o ContrasenaIncorrectaException
    sincronizada: bool = False  # la passkey (para el amr)
```

```python
# usuarios/application/shared/comprobar_factor.py — comprobar un factor y llevar la cuenta de los fallos (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.application.ports.i_retos import IRetos
from usuarios.application.ports.i_totp import ITotp
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.application.shared.comprobacion import Comprobacion
from usuarios.domain.enums.factor import Factor
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.contrasena_incorrecta_exception import ContrasenaIncorrectaException
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository


class ComprobarFactor:
    """Comprueba un factor de una cuenta (un código TOTP, uno de recuperación, una passkey o la contraseña) y lleva la
    cuenta de los fallos. Lo usan el segundo paso del login y el step-up, dentro de su transacción.

    Un factor que no vale no es una excepción AQUÍ sino un resultado: el fallo tiene que quedar guardado, y una
    excepción dentro de la transacción del use case lo desharía. El use case confirma la transacción y lanza después.
    Los fallos seguidos avisan por email: quien falla el segundo factor ya tiene la contraseña.
    """

    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        segundos: ISegundoFactorCommandRepository,
        totp: ITotp,
        codigos: ICodigosDeRecuperacion,
        passkeys: IPasskeyCommandRepository,
        webauthn: IWebAuthn,
        retos: IRetos,
        eventos: IPublicadorEventos,
        reloj: IReloj,
    ):
        self.cuentas, self.segundos, self.totp, self.codigos = cuentas, segundos, totp, codigos
        self.passkeys, self.webauthn, self.retos, self.eventos, self.reloj = passkeys, webauthn, retos, eventos, reloj

    def comprobar(self, usuario_id: int, factor: Factor, *, codigo="", respuesta=None, ambito="") -> Comprobacion:
        segundo = self.segundos.de(usuario_id, bloquear=True)  # dos intentos a la vez, uno detrás de otro
        segundo.exigir_desbloqueado(self.reloj.ahora())  # SegundoFactorBloqueadoException: ni se mira el código
        try:
            sincronizada = self._comprobar(usuario_id, segundo, factor, codigo, respuesta, ambito)
        except (CodigoNoValidoException, PasskeyNoValidaException, ContrasenaIncorrectaException) as error:
            aviso = segundo.anotar_fallo(self.reloj.ahora())
            self.segundos.guardar(segundo)
            if aviso is not None:  # 5 fallos seguidos, o el techo: "alguien tiene tu contraseña"
                self.eventos.publicar(SeguridadCambiadaEvent(usuario_id, aviso.value))
            return Comprobacion(error=error)
        segundo.anotar_acierto()
        self.segundos.guardar(segundo)
        return Comprobacion(sincronizada=sincronizada)

    def _comprobar(self, usuario_id, segundo, factor, codigo, respuesta, ambito) -> bool:
        match factor:
            case Factor.TOTP:
                codigo = "".join((codigo or "").split())  # "123 456" es 123456 (la contraseña, tal cual)
                paso = self.totp.paso(segundo.secreto, codigo, self.reloj.ahora()) if segundo.activo else None
                if paso is None:
                    raise CodigoNoValidoException()
                segundo.aceptar(paso)  # CodigoNoValidoException si ese paso ya se usó: un código, una vez
            case Factor.RECUPERACION:
                if not self.codigos.usar(usuario_id, codigo):
                    raise CodigoNoValidoException()
                # Quien usa uno ha perdido el móvil... o tiene la contraseña y la hoja de los códigos: que lo sepa
                quedan = self.codigos.quedan(usuario_id)
                self.eventos.publicar(SeguridadCambiadaEvent(usuario_id, "codigo_de_recuperacion_usado", str(quedan)))
            case Factor.CONTRASENA:
                if not self.cuentas.comprobar_contrasena(usuario_id, codigo):
                    raise ContrasenaIncorrectaException()
            case Factor.PASSKEY:
                return self._passkey(usuario_id, respuesta or {}, ambito)
            case _:
                raise CodigoNoValidoException()
        return False

    def _passkey(self, usuario_id: int, respuesta: dict, ambito: str) -> bool:
        challenge = self.retos.consumir(ambito)
        credencial_id, _ = self.webauthn.credencial(respuesta)
        passkey = self.passkeys.por_credencial(credencial_id)
        if challenge is None or passkey is None or passkey.usuario_id != usuario_id:
            raise PasskeyNoValidaException()
        # Tras la contraseña, la passkey es el segundo factor y basta con tenerla. En el step-up no hay contraseña
        # delante: quien coge el portátil con la sesión abierta solo tendría que tocar la llave. Ahí, huella o PIN.
        firma = self.webauthn.comprobar_entrada(
            respuesta, challenge, passkey, exigir_verificacion=ambito.startswith("reautenticar:")
        )
        passkey.contador, passkey.sincronizada = firma.contador, firma.sincronizada
        self.passkeys.guardar(passkey)
        return firma.sincronizada
```

```python
# usuarios/application/shared/login_pendiente.py — leer el login a medias de un canal (módulo 92)
from usuarios.application.ports.i_pendientes import IPendientes
from usuarios.domain.enums.canal import Canal
from usuarios.domain.exceptions.login_pendiente_no_valido_exception import LoginPendienteNoValidoException
from usuarios.domain.vo.login_pendiente import LoginPendiente


def leer_pendiente(pendientes: IPendientes, clave: str | None, canal: Canal) -> LoginPendiente:
    pendiente = pendientes.leer(clave) if clave else None
    if pendiente is None or pendiente.canal != canal:  # la de la SPA no vale en el authorization server
        raise LoginPendienteNoValidoException()
    return pendiente
```

```python
# usuarios/application/completar_segundo_factor_use_case/completar_segundo_factor_use_case.py — el segundo paso del login (módulo 92)
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.completar_segundo_factor_use_case.dtos.completar_segundo_factor_input_dto import (
    CompletarSegundoFactorInputDTO,
)
from usuarios.application.completar_segundo_factor_use_case.i_completar_segundo_factor_use_case import (
    ICompletarSegundoFactorUseCase,
)
from usuarios.application.ports.i_pendientes import IPendientes
from usuarios.application.shared.apertura_de_sesion import AperturaDeSesion
from usuarios.application.shared.comprobar_factor import ComprobarFactor
from usuarios.application.shared.dtos.login_pendiente_output_dto import LoginPendienteOutputDTO
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.application.shared.fallo_cerrado import fallo_cerrado
from usuarios.application.shared.login_pendiente import leer_pendiente
from usuarios.domain.enums.factor import Factor
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.login_pendiente_no_valido_exception import LoginPendienteNoValidoException
from usuarios.domain.vo.autenticacion import Autenticacion


class CompletarSegundoFactorUseCase(ICompletarSegundoFactorUseCase):
    def __init__(
        self,
        *,
        apertura: AperturaDeSesion,
        comprobar: ComprobarFactor,
        pendientes: IPendientes,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.apertura, self.comprobar, self.pendientes, self.uow, self.reloj = (
            apertura,
            comprobar,
            pendientes,
            uow,
            reloj,
        )

    def ejecutar(
        self, entrada: CompletarSegundoFactorInputDTO
    ) -> tuple[SesionAbiertaOutputDTO, LoginPendienteOutputDTO]:
        pendiente = leer_pendiente(self.pendientes, entrada.clave, entrada.canal)
        if entrada.factor not in (Factor.TOTP, Factor.RECUPERACION, Factor.PASSKEY):
            raise CodigoNoValidoException()
        # El intento se cuenta ANTES de mirar el código: si algo falla a medias, ya está gastado (fail closed).
        # 5 y se acabó: vuelta a la contraseña
        if not self.pendientes.intento(entrada.clave):
            raise LoginPendienteNoValidoException()
        with fallo_cerrado(), self.uow:
            hecho = self.comprobar.comprobar(
                pendiente.usuario_id, entrada.factor, codigo=entrada.codigo, respuesta=entrada.respuesta,
                ambito=f"segundo:{entrada.clave}",
            )  # fmt: skip
        if hecho.error:
            raise hecho.error
        if self.pendientes.consumir(entrada.clave) is None:  # otra petición lo ha completado a la vez
            raise LoginPendienteNoValidoException()
        primero = Autenticacion(frozenset({pendiente.primero}), self.reloj.ahora())
        autenticacion = primero.con(entrada.factor, self.reloj.ahora(), sincronizada=hecho.sincronizada)
        sesion = self.apertura.abrir(pendiente.usuario_id, autenticacion, entrada.canal, entrada.contexto)
        return SesionAbiertaOutputDTO.desde_vo(sesion), LoginPendienteOutputDTO.desde_vo(pendiente)
```

```python
# usuarios/application/reautenticar_use_case/reautenticar_use_case.py — el step-up: volver a demostrar quién eres (módulo 92)
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.ports.i_sesiones import ISesiones
from usuarios.application.reautenticar_use_case.dtos.reautenticar_input_dto import ReautenticarInputDTO
from usuarios.application.reautenticar_use_case.i_reautenticar_use_case import IReautenticarUseCase
from usuarios.application.shared.comprobar_factor import ComprobarFactor
from usuarios.application.shared.dtos.autenticacion_output_dto import AutenticacionOutputDTO
from usuarios.application.shared.factores_de_cuenta import FactoresDeCuenta
from usuarios.application.shared.fallo_cerrado import fallo_cerrado
from usuarios.domain.enums.factor import Factor
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException
from usuarios.domain.services.ambitos_de_reto import ambito_reautenticar


class ReautenticarUseCase(IReautenticarUseCase):
    """Step-up: la sesión vuelve a demostrar quién es antes de una acción sensible. Con MFA, un segundo factor (la
    contraseña sola no sube el nivel de una sesión que entró con dos); sin MFA, la contraseña o una passkey."""

    def __init__(
        self,
        *,
        factores: FactoresDeCuenta,
        comprobar: ComprobarFactor,
        sesiones: ISesiones,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.factores, self.comprobar, self.sesiones, self.uow, self.reloj = factores, comprobar, sesiones, uow, reloj

    def ejecutar(self, entrada: ReautenticarInputDTO) -> AutenticacionOutputDTO:
        autenticacion = self.sesiones.autenticacion(entrada.sid)
        if autenticacion is None:
            raise SesionCerradaException()
        factores = self.factores.de(entrada.usuario_id)
        admitidos = {Factor.TOTP, Factor.PASSKEY} if factores.totp else {Factor.CONTRASENA, Factor.PASSKEY}
        if entrada.factor not in admitidos:
            raise CodigoNoValidoException(
                "Con la verificación en dos pasos activa, confirma con tu app o con una passkey."
            )
        with fallo_cerrado(), self.uow:
            hecho = self.comprobar.comprobar(
                entrada.usuario_id, entrada.factor, codigo=entrada.codigo, respuesta=entrada.respuesta,
                ambito=ambito_reautenticar(entrada.usuario_id, entrada.sid),
            )  # fmt: skip
            if not hecho.error:
                nueva = autenticacion.con(entrada.factor, self.reloj.ahora(), sincronizada=hecho.sincronizada)
                self.sesiones.reautenticada(entrada.sid, nueva)
        if hecho.error:
            raise hecho.error
        return AutenticacionOutputDTO.desde_vo(nueva)
```

```python
# usuarios/application/shared/fallo_cerrado.py — fail closed al comprobar un factor (módulo 92)
import logging
from contextlib import contextmanager

from core.domain.exceptions.dominio_exception import DominioException
from usuarios.domain.exceptions.segundo_factor_bloqueado_exception import SegundoFactorBloqueadoException

logger = logging.getLogger(__name__)


@contextmanager
def fallo_cerrado():
    """Fail closed al comprobar un factor: si algo inesperado impide guardar el resultado (la base de datos, un bug),
    el intento cuenta como bloqueado (429), no como un 500 que se puede repetir sin que nada quede anotado."""
    try:
        yield
    except DominioException:
        raise
    except Exception as error:
        logger.exception("No se ha podido anotar un intento del segundo factor: se trata como un bloqueo")
        raise SegundoFactorBloqueadoException(segundos=60) from error
```

```python
# usuarios/application/renovar_sesion_use_case/renovar_sesion_use_case.py — renovar una sesión de la SPA (POST /auth/refresh/) (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.ports.i_sesiones import ISesiones
from usuarios.application.renovar_sesion_use_case.dtos.renovar_sesion_input_dto import RenovarSesionInputDTO
from usuarios.application.renovar_sesion_use_case.i_renovar_sesion_use_case import IRenovarSesionUseCase
from usuarios.domain.enums.estado_renovacion import EstadoRenovacion
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException


class RenovarSesionUseCase(IRenovarSesionUseCase):
    """POST /auth/refresh/: renueva la sesión si sigue abierta (no cerrada desde otro dispositivo, ni al cambiar o
    recuperar la contraseña, ni caducada) y si el refresh es el vigente: cada uso lo rota, y uno ya rotado que vuelve
    es que lo tiene alguien más (RFC 9700 §4.14.2, detección de reutilización): la sesión se cierra para los dos y
    llega un aviso. La excepción: el anterior, segundos después de rotarlo (otra pestaña de la misma SPA que pidió su
    refresh a la vez): vale para un access, sin rotar.

    Devuelve si hay que rotar (True) o solo dar un access (False, la otra pestaña)."""

    def __init__(self, *, sesiones: ISesiones, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
        self.sesiones, self.eventos, self.uow = sesiones, eventos, uow

    def ejecutar(self, entrada: RenovarSesionInputDTO) -> bool:
        if not entrada.sid:
            raise SesionCerradaException()
        with self.uow:
            renovacion = self.sesiones.rotar(
                entrada.sid, presentado=entrada.presentado, nuevo=entrada.jti, contexto=entrada.contexto
            )
            if renovacion.estado is EstadoRenovacion.REUTILIZADA:
                self.sesiones.cerrar(renovacion.usuario_id, entrada.sid)
                self.eventos.publicar(
                    SeguridadCambiadaEvent(renovacion.usuario_id, "sesion_reutilizada", renovacion.descripcion)
                )
        if renovacion.estado in (EstadoRenovacion.REUTILIZADA, EstadoRenovacion.CERRADA):
            raise SesionCerradaException()
        return renovacion.estado is EstadoRenovacion.ROTADA
```

```python
# usuarios/application/cerrar_sesion_use_case/cerrar_sesion_use_case.py — cerrar una sesión de MI cuenta (módulo 92)
from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
from usuarios.application.cerrar_sesion_use_case.i_cerrar_sesion_use_case import ICerrarSesionUseCase
from usuarios.application.ports.i_sesiones import ISesiones


class CerrarSesionUseCase(ICerrarSesionUseCase):
    def __init__(self, *, sesiones: ISesiones):
        self.sesiones = sesiones

    def ejecutar(self, entrada: CerrarSesionInputDTO) -> None:
        self.sesiones.cerrar(entrada.usuario_id, entrada.sid)  # SesionNoEncontradaException si no es suya
```

Los *use cases* reciben el reloj (`IReloj`, del *shared kernel*) en vez de preguntar la hora: en los tests de este módulo el reloj es `RelojDelSistemaFake`, un *fake* que da la hora real: el `TotpFake` calcula sus códigos con ella, y con un reloj fijo un *step-up* no sería posterior al *login*. Y devuelven OutputDTOs, nunca los *value objects*: `AutenticacionOutputDTO` lleva ya calculados `amr`, `acr` y `multifactor`.

Tres detalles que la contraprueba vigila:

- **El orden en `CompletarSegundoFactorUseCase`**: primero se cuenta el intento del pendiente, luego se comprueba el factor (y se guarda el fallo) y, **después**, se consume el pendiente. Si se consumiera antes de comprobar, un código mal escrito obligaría a volver a la contraseña; si no se consumiera, dos peticiones con el mismo código abrirían dos sesiones; y si el intento se contara después, una comprobación que falla a medias no gastaría nada.
- **El ámbito del reto de la *passkey*** en el segundo paso es `segundo:{clave del pendiente}`: un reto pedido para otro *login* no vale aquí.
- **`ComprobarFactor._passkey` comprueba que la *passkey* es de esa cuenta** antes de mirar la firma: la *passkey* de Luis no completa el *login* de Ana aunque Luis la firme de verdad.

Y uno que promete §2.3: **usar un código de recuperación avisa a la persona**, con cuántos le quedan (`codigo_de_recuperacion_usado`). `ComprobarFactor` publica el `SeguridadCambiadaEvent` dentro de la misma transacción que marca el código como usado, y el publicador encola el email con `transaction.on_commit`: si la transacción se deshace, ni el código queda gastado ni sale el aviso.

### 13.2 Activar y desactivar el TOTP

Dos pasos para activar: `EmpezarTotpUseCase` guarda un secreto **sin activar** y devuelve la URI y su QR (un SVG, por el *port* `ICodigoQr`); `ConfirmarTotpUseCase` lo activa con el primer código bueno (ese código ya cuenta como usado) y genera los diez códigos de recuperación, que se devuelven **una vez**. `DesactivarMfaUseCase` borra el secreto y los códigos. Las dos últimas publican un `SeguridadCambiadaEvent` (el aviso por email) y las tres son acciones sensibles: la API exige el *step-up* antes de llegar aquí.

```python
# usuarios/application/empezar_totp_use_case/empezar_totp_use_case.py — un secreto TOTP nuevo, todavía sin activar (módulo 92)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.empezar_totp_use_case.dtos.alta_totp_output_dto import AltaTotpOutputDTO
from usuarios.application.empezar_totp_use_case.dtos.empezar_totp_input_dto import EmpezarTotpInputDTO
from usuarios.application.empezar_totp_use_case.i_empezar_totp_use_case import IEmpezarTotpUseCase
from usuarios.application.ports.i_codigo_qr import ICodigoQr
from usuarios.application.ports.i_totp import ITotp
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository


class EmpezarTotpUseCase(IEmpezarTotpUseCase):
    """Un secreto nuevo, todavía sin activar: el MFA no cuenta hasta que la persona demuestra que su app genera bien
    los códigos (ConfirmarTotpUseCase). Así nadie se queda fuera por un QR mal escaneado."""

    def __init__(self, *, segundos: ISegundoFactorCommandRepository, totp: ITotp, qr: ICodigoQr, uow: IUnidadDeTrabajo):
        self.segundos, self.totp, self.qr, self.uow = segundos, totp, qr, uow

    def ejecutar(self, entrada: EmpezarTotpInputDTO) -> AltaTotpOutputDTO:
        with self.uow:
            segundo = self.segundos.de(entrada.usuario_id, bloquear=True)
            segundo.empezar(self.totp.nuevo_secreto())  # MfaYaActivoException
            self.segundos.guardar(segundo)
        uri = self.totp.uri(segundo.secreto, entrada.cuenta)
        return AltaTotpOutputDTO(segundo.secreto, uri, self.qr.svg(uri))
```

```python
# usuarios/application/confirmar_totp_use_case/confirmar_totp_use_case.py — el primer código bueno activa el MFA (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.confirmar_totp_use_case.dtos.confirmar_totp_input_dto import ConfirmarTotpInputDTO
from usuarios.application.confirmar_totp_use_case.i_confirmar_totp_use_case import IConfirmarTotpUseCase
from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.application.ports.i_totp import ITotp
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository


class ConfirmarTotpUseCase(IConfirmarTotpUseCase):
    """El primer código bueno activa el MFA y da los códigos de recuperación (se enseñan una vez)."""

    def __init__(
        self,
        *,
        segundos: ISegundoFactorCommandRepository,
        totp: ITotp,
        codigos: ICodigosDeRecuperacion,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.segundos, self.totp, self.codigos, self.eventos, self.uow, self.reloj = (
            segundos, totp, codigos, eventos, uow, reloj
        )  # fmt: skip

    def ejecutar(self, entrada: ConfirmarTotpInputDTO) -> list[str]:
        with self.uow:
            segundo = self.segundos.de(entrada.usuario_id, bloquear=True)
            codigo = "".join(entrada.codigo.split())
            paso = self.totp.paso(segundo.secreto, codigo, self.reloj.ahora()) if segundo.secreto else None
            if paso is None:
                raise CodigoNoValidoException()
            segundo.confirmar(paso)  # MfaYaActivoException
            self.segundos.guardar(segundo)
            codigos = self.codigos.generar(entrada.usuario_id)
            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "mfa_activado"))
        return codigos
```

```python
# usuarios/application/desactivar_mfa_use_case/desactivar_mfa_use_case.py — quitar la verificación en dos pasos (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.desactivar_mfa_use_case.dtos.desactivar_mfa_input_dto import DesactivarMfaInputDTO
from usuarios.application.desactivar_mfa_use_case.i_desactivar_mfa_use_case import IDesactivarMfaUseCase
from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository


class DesactivarMfaUseCase(IDesactivarMfaUseCase):
    def __init__(
        self,
        *,
        segundos: ISegundoFactorCommandRepository,
        codigos: ICodigosDeRecuperacion,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.segundos, self.codigos, self.eventos, self.uow = segundos, codigos, eventos, uow

    def ejecutar(self, entrada: DesactivarMfaInputDTO) -> None:
        with self.uow:
            segundo = self.segundos.de(entrada.usuario_id, bloquear=True)
            segundo.desactivar()  # MfaNoActivoException
            self.segundos.guardar(segundo)
            self.codigos.borrar(entrada.usuario_id)
            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "mfa_desactivado"))
```

### 13.3 Las *passkeys*

Cada ceremonia tiene dos viajes, y el reto vive en medio (Redis, cinco minutos, un solo uso) con un **ámbito**:

| Ceremonia | Ámbito del reto | Quién es |
|---|---|---|
| Registrar (desde «Seguridad») | `registro:{usuario}:{sid}` | La sesión |
| Segundo factor | `segundo:{clave del pendiente}` | El pendiente |
| *Step-up* | `reautenticar:{usuario}:{sid}` | La sesión |
| Entrar sin contraseña | `entrar:{cookie webauthn}` | Nadie todavía: una *cookie* aleatoria de este navegador |

El `sid` en el registro y en el *step-up* no da ninguna seguridad extra (el reto ya es de ese usuario): evita que dos pestañas o dos dispositivos de la misma persona se pisen el reto, y que la primera ceremonia falle (en el *step-up*, contando como un fallo del segundo factor). Los ámbitos salen de una pieza del dominio:

```python
# usuarios/domain/services/ambitos_de_reto.py — de quién es un reto de WebAuthn (módulo 92)
#
# Un reto se guarda con un ámbito y se consume una vez. Con solo el usuario, dos pestañas o dos dispositivos de la
# misma persona se pisarían el reto: la primera ceremonia fallaría (y en el step-up contaría como un fallo del
# segundo factor). Con la sesión, cada una tiene el suyo. No da ventaja a nadie: el reto sigue siendo de ese usuario.


def ambito_registro(usuario_id: int, sid: str | None) -> str:
    return f"registro:{usuario_id}:{sid or ''}"


def ambito_reautenticar(usuario_id: int, sid: str | None) -> str:
    return f"reautenticar:{usuario_id}:{sid or ''}"
```

y los InputDTOs del registro (`EmpezarRegistroPasskeyInputDTO`, `RegistrarPasskeyInputDTO`) llevan el `sid`, que las vistas sacan del *access token* (`sid_de(request)`).

```python
# usuarios/application/pedir_reto_use_case/pedir_reto_use_case.py — las opciones de navigator.credentials.get() de un ámbito (módulo 92)
from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.application.pedir_reto_use_case.i_pedir_reto_use_case import IPedirRetoUseCase
from usuarios.application.ports.i_retos import IRetos
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository


class PedirRetoUseCase(IPedirRetoUseCase):
    """Las opciones de navigator.credentials.get() para un ámbito. Con `usuario_id` (segundo paso, step-up), solo sus
    passkeys; sin él (entrar sin contraseña), ninguna: el autenticador ofrece las que tenga para este sitio.

    Los retos se guardan por `ambito`: el registro y el step-up, por usuario y sesión (ambitos_de_reto); el segundo paso, por
    su login pendiente; entrar sin contraseña, por una cookie de ese navegador (todavía no se sabe quién es)."""

    def __init__(self, *, passkeys: IPasskeyCommandRepository, webauthn: IWebAuthn, retos: IRetos):
        self.passkeys, self.webauthn, self.retos = passkeys, webauthn, retos

    def ejecutar(self, entrada: PedirRetoInputDTO) -> dict:
        permitir = self.passkeys.de_usuario(entrada.usuario_id) if entrada.usuario_id is not None else []
        # Sin contraseña (entrar con passkey, el step-up), la passkey es lo único que se comprueba: la verificación del
        # usuario (huella, PIN) es obligatoria. En el segundo paso, tras la contraseña, basta con tenerla.
        exigir = entrada.usuario_id is None or entrada.ambito.startswith("reautenticar:")
        reto = self.webauthn.opciones_de_entrada(permitir=permitir, exigir_verificacion=exigir)
        self.retos.guardar(entrada.ambito, reto.challenge)
        return reto.opciones
```

```python
# usuarios/application/empezar_registro_passkey_use_case/empezar_registro_passkey_use_case.py — las opciones de navigator.credentials.create() (módulo 92)
from usuarios.application.empezar_registro_passkey_use_case.dtos.empezar_registro_passkey_input_dto import (
    EmpezarRegistroPasskeyInputDTO,
)
from usuarios.application.empezar_registro_passkey_use_case.i_empezar_registro_passkey_use_case import (
    IEmpezarRegistroPasskeyUseCase,
)
from usuarios.application.ports.i_retos import IRetos
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.domain.services.ambitos_de_reto import ambito_registro


class EmpezarRegistroPasskeyUseCase(IEmpezarRegistroPasskeyUseCase):
    def __init__(self, *, passkeys: IPasskeyCommandRepository, webauthn: IWebAuthn, retos: IRetos):
        self.passkeys, self.webauthn, self.retos = passkeys, webauthn, retos

    def ejecutar(self, entrada: EmpezarRegistroPasskeyInputDTO) -> dict:
        reto = self.webauthn.opciones_de_registro(
            manija=self.passkeys.manija(entrada.usuario_id), cuenta=entrada.cuenta, nombre=entrada.nombre,
            excluir=[p.credencial_id for p in self.passkeys.de_usuario(entrada.usuario_id)],  # no registrar dos veces la misma
        )  # fmt: skip
        self.retos.guardar(ambito_registro(entrada.usuario_id, entrada.sid), reto.challenge)
        return reto.opciones
```

```python
# usuarios/application/registrar_passkey_use_case/registrar_passkey_use_case.py — guardar una passkey nueva (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.ports.i_retos import IRetos
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.application.registrar_passkey_use_case.dtos.registrar_passkey_input_dto import RegistrarPasskeyInputDTO
from usuarios.application.registrar_passkey_use_case.i_registrar_passkey_use_case import IRegistrarPasskeyUseCase
from usuarios.domain.bo.passkey import Passkey
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.domain.services.ambitos_de_reto import ambito_registro


class RegistrarPasskeyUseCase(IRegistrarPasskeyUseCase):
    def __init__(
        self,
        *,
        passkeys: IPasskeyCommandRepository,
        webauthn: IWebAuthn,
        retos: IRetos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.passkeys, self.webauthn, self.retos, self.eventos, self.uow = passkeys, webauthn, retos, eventos, uow

    def ejecutar(self, entrada: RegistrarPasskeyInputDTO) -> int:
        challenge = self.retos.consumir(ambito_registro(entrada.usuario_id, entrada.sid))
        if challenge is None:
            raise PasskeyNoValidaException()
        nueva = self.webauthn.comprobar_registro(entrada.respuesta, challenge)  # PasskeyNoValidaException
        if self.passkeys.por_credencial(nueva.credencial_id) is not None:
            raise PasskeyNoValidaException()
        passkey = Passkey(
            entrada.usuario_id, nueva.credencial_id, nueva.clave_publica, nueva.contador, entrada.nombre,
            nueva.sincronizada, nueva.transportes,
        )  # fmt: skip
        with self.uow:
            self.passkeys.guardar(passkey)
            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "passkey_registrada", passkey.nombre))
        return passkey.id
```

```python
# usuarios/application/borrar_passkey_use_case/borrar_passkey_use_case.py — quitar una passkey de MI cuenta (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.borrar_passkey_use_case.dtos.borrar_passkey_input_dto import BorrarPasskeyInputDTO
from usuarios.application.borrar_passkey_use_case.i_borrar_passkey_use_case import IBorrarPasskeyUseCase
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso


class BorrarPasskeyUseCase(IBorrarPasskeyUseCase):
    """Una passkey también es una forma de entrar: no la última."""

    def __init__(
        self,
        *,
        passkeys: IPasskeyCommandRepository,
        cuentas: ICuentaCommandRepository,
        identidades: IIdentidadCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.passkeys, self.cuentas, self.identidades, self.eventos, self.uow = (
            passkeys, cuentas, identidades, eventos, uow
        )  # fmt: skip

    def ejecutar(self, entrada: BorrarPasskeyInputDTO) -> None:
        with self.uow:
            self.cuentas.bloquear(entrada.usuario_id)
            MetodosDeAcceso(
                contrasena=self.cuentas.tiene_contrasena(entrada.usuario_id),
                proveedores=frozenset(self.identidades.de_usuario(entrada.usuario_id)),
                passkeys=len(self.passkeys.de_usuario(entrada.usuario_id)),
            ).sin_una_passkey()  # UltimoMetodoDeAccesoException
            nombre = self.passkeys.borrar(entrada.usuario_id, entrada.passkey_id)  # PasskeyNoEncontradaException
            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "passkey_borrada", nombre))
```

```python
# usuarios/application/entrar_con_passkey_use_case/entrar_con_passkey_use_case.py — entrar sin contraseña (discoverable credentials) (módulo 92)
import secrets

from usuarios.application.entrar_con_passkey_use_case.dtos.entrar_con_passkey_input_dto import EntrarConPasskeyInputDTO
from usuarios.application.entrar_con_passkey_use_case.i_entrar_con_passkey_use_case import IEntrarConPasskeyUseCase
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.application.iniciar_sesion_use_case.i_iniciar_sesion_use_case import IIniciarSesionUseCase
from usuarios.application.ports.i_retos import IRetos
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository


class EntrarConPasskeyUseCase(IEntrarConPasskeyUseCase):
    """Sin contraseña (discoverable credentials): el autenticador dice de quién es la passkey (userHandle) y Gastos
    comprueba que la firma es de la clave pública que tiene guardada para ella."""

    def __init__(
        self,
        *,
        passkeys: IPasskeyCommandRepository,
        webauthn: IWebAuthn,
        retos: IRetos,
        inicio: IIniciarSesionUseCase,
    ):
        self.passkeys, self.webauthn, self.retos, self.inicio = passkeys, webauthn, retos, inicio

    def ejecutar(self, entrada: EntrarConPasskeyInputDTO) -> SesionAbiertaOutputDTO | SegundoFactorPendienteOutputDTO:
        challenge = self.retos.consumir(f"entrar:{entrada.clave}") if entrada.clave else None
        credencial_id, manija = self.webauthn.credencial(entrada.respuesta)
        passkey = self.passkeys.por_credencial(credencial_id)
        if challenge is None or passkey is None:
            raise PasskeyNoValidaException()
        # El userHandle que manda el autenticador tiene que ser el de la cuenta dueña de esa credencial
        if manija is None or not secrets.compare_digest(manija, self.passkeys.manija(passkey.usuario_id)):
            raise PasskeyNoValidaException()
        firma = self.webauthn.comprobar_entrada(entrada.respuesta, challenge, passkey, exigir_verificacion=True)
        passkey.contador, passkey.sincronizada = firma.contador, firma.sincronizada
        self.passkeys.guardar(passkey)
        return self.inicio.ejecutar(
            IniciarSesionInputDTO(passkey.usuario_id, Factor.PASSKEY, entrada.canal, entrada.contexto,
                                  passkey_sincronizada=firma.sincronizada)
        )  # fmt: skip
```

- **`PedirRetoUseCase`** sin usuario (entrar sin contraseña) pide la verificación del usuario **obligatoria** y no lista credenciales; con usuario (segundo factor, *step-up*), solo las de esa cuenta, y en el *step-up* también con la verificación obligatoria (`ComprobarFactor` la exige al comprobar la firma en el ámbito `reautenticar:`).
- **`RegistrarPasskeyUseCase`** rechaza una credencial que ya existe (en cualquier cuenta): el id de una credencial es único en el mundo, y uno repetido es un intento de algo raro.
- **`BorrarPasskeyUseCase`** bloquea la cuenta (`SELECT … FOR UPDATE`) antes de contar las formas de entrar, como `DesvincularUseCase` en el 91: dos borrados a la vez no dejan la cuenta sin nada.
- **`EntrarConPasskeyUseCase`** comprueba que el *user handle* que manda el autenticador es **el de la dueña** de la credencial (en tiempo constante) antes de verificar la firma, y luego entra por `IniciarSesionUseCase` con `Factor.PASSKEY`: también aquí, una sola puerta.

### 13.4 Lo que cambia en el *social login* y la recuperación, las consultas y el *composition root*

`DesvincularUseCase` (módulo 91) cuenta ahora también las *passkeys*:

```diff
diff --git a/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py b/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
--- a/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
+++ b/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
@@ -1,3 +1,3 @@
-# usuarios/application/desvincular_use_case/desvincular_use_case.py — quitar un proveedor de MI cuenta (módulo 91)
+# usuarios/application/desvincular_use_case/desvincular_use_case.py — quitar un proveedor de MI cuenta (módulos 91 y 92)
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
@@ -5,4 +5,5 @@ from usuarios.application.desvincular_use_case.i_desvincular_use_case import IDe
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
 from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
+from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
 from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso
 
@@ -10,7 +11,12 @@ from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso
 class DesvincularUseCase(IDesvincularUseCase):
     def __init__(
-        self, *, identidades: IIdentidadCommandRepository, cuentas: ICuentaCommandRepository, uow: IUnidadDeTrabajo
+        self,
+        *,
+        identidades: IIdentidadCommandRepository,
+        cuentas: ICuentaCommandRepository,
+        passkeys: IPasskeyCommandRepository,
+        uow: IUnidadDeTrabajo,
     ):
-        self.identidades, self.cuentas, self.uow = identidades, cuentas, uow
+        self.identidades, self.cuentas, self.passkeys, self.uow = identidades, cuentas, passkeys, uow
 
     def ejecutar(self, entrada: DesvincularInputDTO) -> None:
@@ -22,4 +28,5 @@ class DesvincularUseCase(IDesvincularUseCase):
                 contrasena=self.cuentas.tiene_contrasena(entrada.usuario_id),
                 proveedores=frozenset(self.identidades.de_usuario(entrada.usuario_id)),
+                passkeys=len(self.passkeys.de_usuario(entrada.usuario_id)),  # módulo 92: también abren la sesión
             )
             metodos.sin(entrada.proveedor)  # UltimoMetodoDeAccesoException, IdentidadNoVinculadaException
```

Recuperar la contraseña (módulo 35) cierra ahora todas las sesiones, como cambiarla; desbloquea el segundo factor si había llegado al techo (la persona ha demostrado que el email es suyo, y la contraseña ya es otra) y avisa por email, con el enlace a las aplicaciones conectadas, que se conservan (§7.3):

```diff
diff --git a/backend/usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py b/backend/usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py
--- a/backend/usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py
+++ b/backend/usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py
@@ -1,3 +1,4 @@
-# usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py (módulos 35 y 88)
+# usuarios/application/confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py (módulos 35, 88 y 92)
+from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from usuarios.application.confirmar_recuperacion_use_case.dtos.confirmar_recuperacion_input_dto import (
@@ -12,9 +13,20 @@ from usuarios.application.ports.i_sesiones import ISesiones
 from usuarios.application.shared.contrasenas import exigir_politica
 from usuarios.domain.enums.estado_cuenta import EstadoCuenta
+from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
 from usuarios.domain.exceptions.enlace_no_valido_exception import EnlaceNoValidoException
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
+from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository
 
 
 class ConfirmarRecuperacionUseCase(IConfirmarRecuperacionUseCase):
+    """Módulo 92: quien recupera la contraseña suele hacerlo porque cree que alguien más la tiene. Así que, como al
+    cambiarla, se cierran TODAS las sesiones abiertas (las de quien la tuviera), y el segundo factor bloqueado por el
+    techo de fallos se desbloquea (la persona ha demostrado que el email es suyo, y la contraseña ya es otra).
+
+    Las aplicaciones a las que dio acceso (OAuth, módulo 90) NO se desconectan: cada una es un permiso que dio a
+    sabiendas, con sus scopes (nunca la cuenta, la seguridad ni el backoffice), y muchas no tienen a nadie delante
+    para volver a conectarse (el CLI en un servidor, un servicio). Pero sí se le avisa, con el enlace a «Aplicaciones
+    conectadas»: si no reconoce alguna, se la retira con un clic."""
+
     def __init__(
         self,
@@ -24,8 +36,10 @@ class ConfirmarRecuperacionUseCase(IConfirmarRecuperacionUseCase):
         enlaces: IEnlaces,
         sesiones: ISesiones,
+        segundos: ISegundoFactorCommandRepository,
+        eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
     ):
         self.cuentas, self.politica, self.enlaces = cuentas, politica, enlaces
-        self.sesiones, self.uow = sesiones, uow
+        self.sesiones, self.segundos, self.eventos, self.uow = sesiones, segundos, eventos, uow
 
     def ejecutar(self, entrada: ConfirmarRecuperacionInputDTO) -> None:
@@ -36,4 +50,8 @@ class ConfirmarRecuperacionUseCase(IConfirmarRecuperacionUseCase):
         with self.uow:
             self.cuentas.cambiar_contrasena(usuario_id, entrada.password)  # cambia el hash: el enlace deja de valer
-            # como al cambiarla: quien recupera la contraseña suele creer que alguien más la tiene
             self.sesiones.cerrar_todas(usuario_id)
+            segundo = self.segundos.de(usuario_id, bloquear=True)
+            if segundo.fallos:
+                segundo.desbloquear()
+                self.segundos.guardar(segundo)
+            self.eventos.publicar(SeguridadCambiadaEvent(usuario_id, "contrasena_recuperada"))
```

Las consultas de las pantallas nuevas (92b §14.5) son *use cases* de consulta, como todas las lecturas: «Seguridad» (`ObtenerSeguridadUseCase`), «Sesiones» (`ListarSesionesUseCase`) y las que necesitan las vistas y el *authorization server*: los factores de una cuenta (`ObtenerFactoresUseCase`), el *login* pendiente (`ObtenerLoginPendienteUseCase`), la autenticación de una sesión (`ObtenerAutenticacionUseCase`) y el *step-up* (`ComprobarAutenticacionRecienteUseCase`).

```python
# usuarios/application/obtener_seguridad_use_case/dtos/seguridad_output_dto.py (módulo 92)
from dataclasses import dataclass

from usuarios.application.obtener_seguridad_use_case.dtos.passkey_registrada_output_dto import (
    PasskeyRegistradaOutputDTO,
)
from usuarios.domain.read_models.seguridad import Seguridad


@dataclass(frozen=True, slots=True)
class SeguridadOutputDTO:
    mfa: bool  # la verificación en dos pasos (TOTP) está activa
    codigos_restantes: int
    passkeys: tuple[PasskeyRegistradaOutputDTO, ...]

    @classmethod
    def desde_read_model(cls, rm: Seguridad) -> "SeguridadOutputDTO":
        return cls(
            rm.mfa, rm.codigos_restantes, tuple(PasskeyRegistradaOutputDTO.desde_read_model(p) for p in rm.passkeys)
        )
```

```python
# usuarios/application/listar_sesiones_use_case/listar_sesiones_use_case.py — las sesiones abiertas de MI cuenta (módulo 92)
from usuarios.application.listar_sesiones_use_case.dtos.listar_sesiones_input_dto import ListarSesionesInputDTO
from usuarios.application.listar_sesiones_use_case.dtos.sesion_activa_output_dto import SesionActivaOutputDTO
from usuarios.application.listar_sesiones_use_case.i_listar_sesiones_use_case import IListarSesionesUseCase
from usuarios.domain.repositories.i_sesion_activa_query_service import ISesionActivaQueryService


class ListarSesionesUseCase(IListarSesionesUseCase):
    def __init__(self, *, sesiones: ISesionActivaQueryService):
        self.sesiones = sesiones

    def ejecutar(self, entrada: ListarSesionesInputDTO) -> list[SesionActivaOutputDTO]:
        filas = self.sesiones.de_usuario(entrada.usuario_id, entrada.sid_actual)
        return [SesionActivaOutputDTO.desde_read_model(s) for s in filas]
```

```python
# usuarios/application/comprobar_autenticacion_reciente_use_case/comprobar_autenticacion_reciente_use_case.py — ¿se autenticó esta sesión hace poco? (step-up) (módulo 92)
from core.application.ports.i_reloj import IReloj
from usuarios.application.comprobar_autenticacion_reciente_use_case.dtos.comprobar_autenticacion_reciente_input_dto import (
    ComprobarAutenticacionRecienteInputDTO,
)
from usuarios.application.comprobar_autenticacion_reciente_use_case.i_comprobar_autenticacion_reciente_use_case import (
    IComprobarAutenticacionRecienteUseCase,
)
from usuarios.application.ports.i_sesiones import ISesiones


class ComprobarAutenticacionRecienteUseCase(IComprobarAutenticacionRecienteUseCase):
    def __init__(self, *, sesiones: ISesiones, reloj: IReloj):
        self.sesiones, self.reloj = sesiones, reloj

    def ejecutar(self, entrada: ComprobarAutenticacionRecienteInputDTO) -> bool:
        autenticacion = self.sesiones.autenticacion(entrada.sid) if entrada.sid else None
        return autenticacion is not None and autenticacion.reciente(self.reloj.ahora(), entrada.segundos)
```

Y el *composition root*: cada *use case* con sus *adapters*. `FactoresDeCuenta`, `AperturaDeSesion` y `ComprobarFactor` se montan una vez y se comparten entre el inicio de sesión, el segundo paso y el *step-up*.

```diff
diff --git a/backend/usuarios/infrastructure/container.py b/backend/usuarios/infrastructure/container.py
--- a/backend/usuarios/infrastructure/container.py
+++ b/backend/usuarios/infrastructure/container.py
@@ -1,6 +1,13 @@
-# usuarios/infrastructure/container.py — composition root de las cuentas (módulos 88 y 91)
+# usuarios/infrastructure/container.py — composition root de las cuentas (módulos 88, 91 y 92)
+from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
+from usuarios.application.borrar_passkey_use_case.borrar_passkey_use_case import BorrarPasskeyUseCase
+from usuarios.application.borrar_passkey_use_case.i_borrar_passkey_use_case import IBorrarPasskeyUseCase
 from usuarios.application.cambiar_contrasena_use_case.cambiar_contrasena_use_case import CambiarContrasenaUseCase
 from usuarios.application.cambiar_contrasena_use_case.i_cambiar_contrasena_use_case import ICambiarContrasenaUseCase
+from usuarios.application.cerrar_las_demas_use_case.cerrar_las_demas_use_case import CerrarLasDemasUseCase
+from usuarios.application.cerrar_las_demas_use_case.i_cerrar_las_demas_use_case import ICerrarLasDemasUseCase
+from usuarios.application.cerrar_sesion_use_case.cerrar_sesion_use_case import CerrarSesionUseCase
+from usuarios.application.cerrar_sesion_use_case.i_cerrar_sesion_use_case import ICerrarSesionUseCase
 from usuarios.application.completar_login_social_use_case.completar_login_social_use_case import (
     CompletarLoginSocialUseCase,
@@ -11,4 +18,16 @@ from usuarios.application.completar_login_social_use_case.i_completar_login_soci
 from usuarios.application.completar_registro_use_case.completar_registro_use_case import CompletarRegistroUseCase
 from usuarios.application.completar_registro_use_case.i_completar_registro_use_case import ICompletarRegistroUseCase
+from usuarios.application.completar_segundo_factor_use_case.completar_segundo_factor_use_case import (
+    CompletarSegundoFactorUseCase,
+)
+from usuarios.application.completar_segundo_factor_use_case.i_completar_segundo_factor_use_case import (
+    ICompletarSegundoFactorUseCase,
+)
+from usuarios.application.comprobar_autenticacion_reciente_use_case.comprobar_autenticacion_reciente_use_case import (
+    ComprobarAutenticacionRecienteUseCase,
+)
+from usuarios.application.comprobar_autenticacion_reciente_use_case.i_comprobar_autenticacion_reciente_use_case import (
+    IComprobarAutenticacionRecienteUseCase,
+)
 from usuarios.application.confirmar_recuperacion_use_case.confirmar_recuperacion_use_case import (
     ConfirmarRecuperacionUseCase,
@@ -17,4 +36,8 @@ from usuarios.application.confirmar_recuperacion_use_case.i_confirmar_recuperaci
     IConfirmarRecuperacionUseCase,
 )
+from usuarios.application.confirmar_totp_use_case.confirmar_totp_use_case import ConfirmarTotpUseCase
+from usuarios.application.confirmar_totp_use_case.i_confirmar_totp_use_case import IConfirmarTotpUseCase
+from usuarios.application.desactivar_mfa_use_case.desactivar_mfa_use_case import DesactivarMfaUseCase
+from usuarios.application.desactivar_mfa_use_case.i_desactivar_mfa_use_case import IDesactivarMfaUseCase
 from usuarios.application.desvincular_use_case.desvincular_use_case import DesvincularUseCase
 from usuarios.application.desvincular_use_case.i_desvincular_use_case import IDesvincularUseCase
@@ -23,4 +46,14 @@ from usuarios.application.empezar_login_social_use_case.i_empezar_login_social_u
     IEmpezarLoginSocialUseCase,
 )
+from usuarios.application.empezar_registro_passkey_use_case.empezar_registro_passkey_use_case import (
+    EmpezarRegistroPasskeyUseCase,
+)
+from usuarios.application.empezar_registro_passkey_use_case.i_empezar_registro_passkey_use_case import (
+    IEmpezarRegistroPasskeyUseCase,
+)
+from usuarios.application.empezar_totp_use_case.empezar_totp_use_case import EmpezarTotpUseCase
+from usuarios.application.empezar_totp_use_case.i_empezar_totp_use_case import IEmpezarTotpUseCase
+from usuarios.application.entrar_con_passkey_use_case.entrar_con_passkey_use_case import EntrarConPasskeyUseCase
+from usuarios.application.entrar_con_passkey_use_case.i_entrar_con_passkey_use_case import IEntrarConPasskeyUseCase
 from usuarios.application.establecer_contrasena_use_case.establecer_contrasena_use_case import (
     EstablecerContrasenaUseCase,
@@ -33,6 +66,35 @@ from usuarios.application.iniciar_sesion_use_case.iniciar_sesion_use_case import
 from usuarios.application.listar_proveedores_use_case.i_listar_proveedores_use_case import IListarProveedoresUseCase
 from usuarios.application.listar_proveedores_use_case.listar_proveedores_use_case import ListarProveedoresUseCase
+from usuarios.application.listar_sesiones_use_case.i_listar_sesiones_use_case import IListarSesionesUseCase
+from usuarios.application.listar_sesiones_use_case.listar_sesiones_use_case import ListarSesionesUseCase
 from usuarios.application.obtener_acceso_use_case.i_obtener_acceso_use_case import IObtenerAccesoUseCase
 from usuarios.application.obtener_acceso_use_case.obtener_acceso_use_case import ObtenerAccesoUseCase
+from usuarios.application.obtener_autenticacion_use_case.i_obtener_autenticacion_use_case import (
+    IObtenerAutenticacionUseCase,
+)
+from usuarios.application.obtener_autenticacion_use_case.obtener_autenticacion_use_case import (
+    ObtenerAutenticacionUseCase,
+)
+from usuarios.application.obtener_factores_use_case.i_obtener_factores_use_case import IObtenerFactoresUseCase
+from usuarios.application.obtener_factores_use_case.obtener_factores_use_case import ObtenerFactoresUseCase
+from usuarios.application.obtener_login_pendiente_use_case.i_obtener_login_pendiente_use_case import (
+    IObtenerLoginPendienteUseCase,
+)
+from usuarios.application.obtener_login_pendiente_use_case.obtener_login_pendiente_use_case import (
+    ObtenerLoginPendienteUseCase,
+)
+from usuarios.application.obtener_seguridad_use_case.i_obtener_seguridad_use_case import IObtenerSeguridadUseCase
+from usuarios.application.obtener_seguridad_use_case.obtener_seguridad_use_case import ObtenerSeguridadUseCase
+from usuarios.application.pedir_reto_use_case.i_pedir_reto_use_case import IPedirRetoUseCase
+from usuarios.application.pedir_reto_use_case.pedir_reto_use_case import PedirRetoUseCase
+from usuarios.application.reautenticar_use_case.i_reautenticar_use_case import IReautenticarUseCase
+from usuarios.application.reautenticar_use_case.reautenticar_use_case import ReautenticarUseCase
+from usuarios.application.registrar_passkey_use_case.i_registrar_passkey_use_case import IRegistrarPasskeyUseCase
+from usuarios.application.registrar_passkey_use_case.registrar_passkey_use_case import RegistrarPasskeyUseCase
+from usuarios.application.renovar_sesion_use_case.i_renovar_sesion_use_case import IRenovarSesionUseCase
+from usuarios.application.renovar_sesion_use_case.renovar_sesion_use_case import RenovarSesionUseCase
+from usuarios.application.shared.apertura_de_sesion import AperturaDeSesion
+from usuarios.application.shared.comprobar_factor import ComprobarFactor
+from usuarios.application.shared.factores_de_cuenta import FactoresDeCuenta
 from usuarios.application.solicitar_recuperacion_use_case.i_solicitar_recuperacion_use_case import (
     ISolicitarRecuperacionUseCase,
@@ -45,6 +107,7 @@ from usuarios.application.solicitar_registro_use_case.solicitar_registro_use_cas
 from usuarios.infrastructure.auth.enlaces_django import EnlacesDjango
 from usuarios.infrastructure.auth.politica_de_contrasenas_django import PoliticaDeContrasenasDjango
-from usuarios.infrastructure.auth.sesiones_simple_jwt import SesionesSimpleJWT
 from usuarios.infrastructure.auth.tokens_simple_jwt import TokensSimpleJWT
+from usuarios.infrastructure.cache.pendientes_en_cache import PendientesEnCache
+from usuarios.infrastructure.cache.retos_en_cache import RetosEnCache
 from usuarios.infrastructure.cache.transacciones_en_cache import TransaccionesEnCache
 from usuarios.infrastructure.database.repositories.acceso_query_service_orm import AccesoQueryServiceORM
@@ -53,5 +116,16 @@ from usuarios.infrastructure.database.repositories.identidad_command_repository_
     IdentidadCommandRepositoryORM,
 )
+from usuarios.infrastructure.database.repositories.passkey_command_repository_orm import PasskeyCommandRepositoryORM
+from usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm import (
+    SegundoFactorCommandRepositoryORM,
+)
+from usuarios.infrastructure.database.repositories.seguridad_query_service_orm import SeguridadQueryServiceORM
+from usuarios.infrastructure.database.repositories.sesion_activa_query_service_orm import SesionActivaQueryServiceORM
+from usuarios.infrastructure.database.services.codigos_de_recuperacion_orm import CodigosDeRecuperacionORM
+from usuarios.infrastructure.database.services.sesiones_orm import SesionesORM
 from usuarios.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
+from usuarios.infrastructure.mfa.codigo_qr_segno import CodigoQrSegno
+from usuarios.infrastructure.mfa.totp_pyotp import TotpPyotp
+from usuarios.infrastructure.mfa.webauthn_duo import WebAuthnDuo
 from usuarios.infrastructure.providers.proveedores_configurados import ProveedoresConfigurados
 
@@ -83,10 +157,8 @@ def solicitar_recuperacion() -> ISolicitarRecuperacionUseCase:
 def confirmar_recuperacion() -> IConfirmarRecuperacionUseCase:
     return ConfirmarRecuperacionUseCase(
-        cuentas=CuentaCommandRepositoryORM(),
-        politica=PoliticaDeContrasenasDjango(),
-        enlaces=EnlacesDjango(),
-        sesiones=SesionesSimpleJWT(),
+        cuentas=CuentaCommandRepositoryORM(), politica=PoliticaDeContrasenasDjango(), enlaces=EnlacesDjango(),
+        sesiones=SesionesORM(), segundos=SegundoFactorCommandRepositoryORM(), eventos=PublicadorEventosDjango(),
         uow=UnidadDeTrabajoDjango(),
-    )
+    )  # fmt: skip
 
 
@@ -95,5 +167,6 @@ def cambiar_contrasena() -> ICambiarContrasenaUseCase:
         cuentas=CuentaCommandRepositoryORM(),
         politica=PoliticaDeContrasenasDjango(),
-        sesiones=SesionesSimpleJWT(),
+        sesiones=SesionesORM(),
+        tokens=TokensSimpleJWT(),
         uow=UnidadDeTrabajoDjango(),
     )
@@ -104,5 +177,8 @@ def cambiar_contrasena() -> ICambiarContrasenaUseCase:
 
 def iniciar_sesion() -> IIniciarSesionUseCase:
-    return IniciarSesionUseCase(cuentas=CuentaCommandRepositoryORM(), tokens=TokensSimpleJWT())
+    return IniciarSesionUseCase(
+        cuentas=CuentaCommandRepositoryORM(), segundos=SegundoFactorCommandRepositoryORM(),
+        pendientes=PendientesEnCache(), factores=_factores(), apertura=_apertura(), reloj=RelojDjango(),
+    )  # fmt: skip
 
 
@@ -128,12 +204,145 @@ def completar_login_social() -> ICompletarLoginSocialUseCase:
 def desvincular() -> IDesvincularUseCase:
     return DesvincularUseCase(
-        identidades=IdentidadCommandRepositoryORM(), cuentas=CuentaCommandRepositoryORM(), uow=UnidadDeTrabajoDjango()
-    )
+        identidades=IdentidadCommandRepositoryORM(), cuentas=CuentaCommandRepositoryORM(),
+        passkeys=PasskeyCommandRepositoryORM(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
 
 
 def establecer_contrasena() -> IEstablecerContrasenaUseCase:
-    return EstablecerContrasenaUseCase(cuentas=CuentaCommandRepositoryORM(), politica=PoliticaDeContrasenasDjango())
+    return EstablecerContrasenaUseCase(
+        cuentas=CuentaCommandRepositoryORM(),
+        politica=PoliticaDeContrasenasDjango(),
+        sesiones=SesionesORM(),
+        tokens=TokensSimpleJWT(),
+        uow=UnidadDeTrabajoDjango(),
+    )
 
 
 def obtener_acceso() -> IObtenerAccesoUseCase:
     return ObtenerAccesoUseCase(acceso=AccesoQueryServiceORM())
+
+
+# ── Módulo 92: segundo factor, passkeys, step-up y sesiones ──
+
+
+def _factores() -> FactoresDeCuenta:
+    return FactoresDeCuenta(
+        cuentas=CuentaCommandRepositoryORM(), segundos=SegundoFactorCommandRepositoryORM(),
+        codigos=CodigosDeRecuperacionORM(), passkeys=PasskeyCommandRepositoryORM(),
+    )  # fmt: skip
+
+
+def _apertura() -> AperturaDeSesion:
+    return AperturaDeSesion(
+        cuentas=CuentaCommandRepositoryORM(), sesiones=SesionesORM(), tokens=TokensSimpleJWT(),
+        eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
+
+
+def _comprobar() -> ComprobarFactor:
+    return ComprobarFactor(
+        cuentas=CuentaCommandRepositoryORM(), segundos=SegundoFactorCommandRepositoryORM(), totp=TotpPyotp(),
+        codigos=CodigosDeRecuperacionORM(), passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(),
+        retos=RetosEnCache(), eventos=PublicadorEventosDjango(), reloj=RelojDjango(),
+    )  # fmt: skip
+
+
+def completar_segundo_factor() -> ICompletarSegundoFactorUseCase:
+    return CompletarSegundoFactorUseCase(
+        apertura=_apertura(), comprobar=_comprobar(), pendientes=PendientesEnCache(), uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+    )  # fmt: skip
+
+
+def obtener_login_pendiente() -> IObtenerLoginPendienteUseCase:
+    return ObtenerLoginPendienteUseCase(pendientes=PendientesEnCache())
+
+
+def obtener_factores() -> IObtenerFactoresUseCase:
+    return ObtenerFactoresUseCase(factores=_factores())
+
+
+def reautenticar() -> IReautenticarUseCase:
+    return ReautenticarUseCase(
+        factores=_factores(), comprobar=_comprobar(), sesiones=SesionesORM(), uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+    )  # fmt: skip
+
+
+def obtener_autenticacion() -> IObtenerAutenticacionUseCase:
+    """La autenticación de una sesión abierta (el authorization server: ¿sigue viva su sesión de Django?)."""
+    return ObtenerAutenticacionUseCase(sesiones=SesionesORM())
+
+
+def comprobar_autenticacion_reciente() -> IComprobarAutenticacionRecienteUseCase:
+    return ComprobarAutenticacionRecienteUseCase(sesiones=SesionesORM(), reloj=RelojDjango())
+
+
+def renovar_sesion() -> IRenovarSesionUseCase:
+    return RenovarSesionUseCase(sesiones=SesionesORM(), eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango())
+
+
+def cerrar_sesion() -> ICerrarSesionUseCase:
+    return CerrarSesionUseCase(sesiones=SesionesORM())
+
+
+def cerrar_las_demas() -> ICerrarLasDemasUseCase:
+    return CerrarLasDemasUseCase(sesiones=SesionesORM())
+
+
+def listar_sesiones() -> IListarSesionesUseCase:
+    return ListarSesionesUseCase(sesiones=SesionActivaQueryServiceORM())
+
+
+def obtener_seguridad() -> IObtenerSeguridadUseCase:
+    return ObtenerSeguridadUseCase(seguridad=SeguridadQueryServiceORM())
+
+
+def empezar_totp() -> IEmpezarTotpUseCase:
+    return EmpezarTotpUseCase(
+        segundos=SegundoFactorCommandRepositoryORM(), totp=TotpPyotp(), qr=CodigoQrSegno(), uow=UnidadDeTrabajoDjango()
+    )
+
+
+def confirmar_totp() -> IConfirmarTotpUseCase:
+    return ConfirmarTotpUseCase(
+        segundos=SegundoFactorCommandRepositoryORM(), totp=TotpPyotp(), codigos=CodigosDeRecuperacionORM(),
+        eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(), reloj=RelojDjango(),
+    )  # fmt: skip
+
+
+def desactivar_mfa() -> IDesactivarMfaUseCase:
+    return DesactivarMfaUseCase(
+        segundos=SegundoFactorCommandRepositoryORM(), codigos=CodigosDeRecuperacionORM(),
+        eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
+
+
+def pedir_reto() -> IPedirRetoUseCase:
+    return PedirRetoUseCase(passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(), retos=RetosEnCache())
+
+
+def empezar_registro_passkey() -> IEmpezarRegistroPasskeyUseCase:
+    return EmpezarRegistroPasskeyUseCase(
+        passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(), retos=RetosEnCache()
+    )
+
+
+def registrar_passkey() -> IRegistrarPasskeyUseCase:
+    return RegistrarPasskeyUseCase(
+        passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(), retos=RetosEnCache(),
+        eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
+
+
+def borrar_passkey() -> IBorrarPasskeyUseCase:
+    return BorrarPasskeyUseCase(
+        passkeys=PasskeyCommandRepositoryORM(), cuentas=CuentaCommandRepositoryORM(),
+        identidades=IdentidadCommandRepositoryORM(), eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
+
+
+def entrar_con_passkey() -> IEntrarConPasskeyUseCase:
+    return EntrarConPasskeyUseCase(
+        passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(), retos=RetosEnCache(), inicio=iniciar_sesion()
+    )
```

---

**Sigue en 92b** (los *adapters*, la API y el *authorization server*).
