# 92b · Ampliación: MFA y *login* moderno (b): los *adapters*, la API y el *authorization server*

> **El módulo 92 se lee en tres partes:** 92a (los factores, las decisiones, el dominio y la aplicación) · **92b** (los *adapters*, la API y el *authorization server*) · 92c (Angular, los tests, Playwright, el despliegue y el cierre de la serie). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «92a §6» lleva a su parte.

> Viene de **92a**: lo que ya se ha hecho está allí. El código de referencia está en los *commits* `92` y `92 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.

---

## 14. Los *adapters*

### 14.1 TOTP y el QR: `infrastructure/mfa/`

`paso()` recorre los tres pasos de la ventana con `generate_otp` y devuelve **cuál** coincide (en tiempo constante). Es lo que hace `pyotp.TOTP.verify(codigo, valid_window=1)` por dentro, pero `verify` solo dice sí o no, y Gastos necesita el paso para no aceptarlo otra vez. El QR sale de segno como una *data URI* de SVG (el *adapter* del *port* `ICodigoQr`).

```python
# usuarios/infrastructure/mfa/totp_pyotp.py — ITotp con pyotp (RFC 6238) (módulo 92)
#
# TOTP (RFC 6238) = HOTP (RFC 4226) con el contador sustituido por el tiempo: el paso es floor(unix_time / 30) y el
# código, los 6 últimos dígitos de un HMAC-SHA1(secreto, paso). La app del móvil y Gastos comparten el secreto y el
# reloj; ninguno manda nada al otro.
import hmac

import pyotp

from usuarios.application.ports.i_totp import ITotp


class TotpPyotp(ITotp):
    def nuevo_secreto(self) -> str:
        return pyotp.random_base32()  # 32 caracteres base32 = 160 bits (lo que recomienda el RFC 4226)

    def paso(self, secreto, codigo, ahora):
        """`pyotp.TOTP.verify(codigo, valid_window=1)` hace esto mismo, pero solo dice sí o no. Gastos necesita SABER
        qué paso ha valido: es lo que se guarda para no aceptar el mismo código otra vez (ni uno anterior)."""
        if len(codigo) != 6 or not codigo.isdigit():
            return None
        totp = pyotp.TOTP(secreto)
        actual = totp.timecode(ahora)
        # ±1 paso (±30 s): el reloj del móvil no va a la par y la persona tarda en teclear. Más ventana, más códigos
        # válidos a la vez para quien prueba a ciegas (3 de cada millón con ±1)
        for paso in (actual - 1, actual, actual + 1):
            if hmac.compare_digest(totp.generate_otp(paso), codigo):  # en tiempo constante
                return paso
        return None

    def uri(self, secreto, cuenta):
        return pyotp.TOTP(secreto).provisioning_uri(name=cuenta, issuer_name="Gastos")
```

```python
# usuarios/infrastructure/mfa/codigo_qr_segno.py — ICodigoQr con segno: el QR del alta del TOTP, en SVG (módulo 92)
import segno

from usuarios.application.ports.i_codigo_qr import ICodigoQr


class CodigoQrSegno(ICodigoQr):
    def svg(self, texto: str) -> str:
        """El QR del otpauth://, como data URI de un SVG: la SPA lo pinta en un <img> (la CSP admite img-src data:).
        Se genera en el servidor: el secreto ya ha llegado a la SPA para escribirlo a mano, y así no hace falta otra
        librería en Angular."""
        return segno.make(texto, error="m").svg_data_uri(scale=5, border=2)
```

### 14.2 El secreto cifrado y la rotación de la clave

```python
# usuarios/infrastructure/database/cifrado.py — los secretos TOTP, cifrados en la base de datos (módulo 92)
#
# Un secreto TOTP no se puede guardar con hash, como una contraseña: Gastos lo necesita EN CLARO para calcular el
# código que espera. Así que se cifra (Fernet: AES-128-CBC + HMAC-SHA256, con la versión y el momento dentro) con una
# clave que NO está en la base de datos: MFA_CLAVES, del entorno (SOPS en staging y producción). MultiFernet admite
# varias: cifra con la primera y descifra con cualquiera. Rotar = poner una nueva delante, ejecutar
# `manage.py rotar_clave_mfa` (vuelve a cifrar todo con ella) y, en el siguiente despliegue, quitar la vieja.
from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _cifrador() -> MultiFernet:
    if not settings.MFA_CLAVES:
        raise ImproperlyConfigured("Falta MFA_CLAVES: uv run python manage.py generar_clave_mfa")
    return MultiFernet([Fernet(clave) for clave in settings.MFA_CLAVES])


def cifrar(texto: str) -> str:
    return _cifrador().encrypt(texto.encode()).decode()


def descifrar(cifrado: str) -> str:
    return _cifrador().decrypt(cifrado.encode()).decode()  # InvalidToken si no es de ninguna de las claves


def recifrar(cifrado: str) -> str:
    """Con la clave nueva (la primera), venga de la que venga: la rotación."""
    return _cifrador().rotate(cifrado.encode()).decode()
```

Dos comandos: uno genera una clave y el otro vuelve a cifrar todos los secretos con la primera de `MFA_CLAVES`.

```python
# backend/usuarios/management/commands/generar_clave_mfa.py
"""Una clave para cifrar los secretos TOTP (módulo 92): uv run python manage.py generar_clave_mfa >> .env"""

from cryptography.fernet import Fernet
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Genera una clave Fernet para MFA_CLAVES (módulo 92)"

    def handle(self, *args, **options):
        self.stdout.write(f"MFA_CLAVES={Fernet.generate_key().decode()}")
```

```python
# backend/usuarios/management/commands/rotar_clave_mfa.py
"""Vuelve a cifrar todos los secretos TOTP con la primera clave de MFA_CLAVES (módulo 92, docs/runbook.md).

1. MFA_CLAVES=nueva,vieja y despliega: lo nuevo se cifra con la nueva; lo viejo se sigue descifrando con la vieja.
2. manage.py rotar_clave_mfa: todo pasa a la nueva (una fila cada vez: se puede repetir si se corta).
3. MFA_CLAVES=nueva y despliega.
"""

from django.core.management.base import BaseCommand

from usuarios.infrastructure.database.cifrado import recifrar
from usuarios.models import SegundoFactor


class Command(BaseCommand):
    help = "Vuelve a cifrar los secretos TOTP con la clave nueva (módulo 92)"

    def handle(self, *args, **options):
        hechos = 0
        for fila in SegundoFactor.objects.exclude(secreto="").iterator():
            # Solo si sigue siendo el que se ha leído: si entre medias la persona ha vuelto a activar el TOTP, su
            # secreto nuevo (ya cifrado con la clave nueva) no se pisa con el viejo
            hechos += SegundoFactor.objects.filter(pk=fila.pk, secreto=fila.secreto).update(
                secreto=recifrar(fila.secreto)
            )
        self.stdout.write(f"{hechos} secretos cifrados con la clave nueva")
```

Y el procedimiento, en el *runbook* (con lo que hay que hacer si la clave se filtró **junto con** la base de datos: ahí rotar no basta).

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -85,3 +85,13 @@ Los ID tokens del *authorization server* van firmados con `OIDC_RSA_PRIVATE_KEY`
 Los access y refresh tokens no cambian: son opacos (no van firmados). **Si la clave se filtró**, ve directo al paso 3 con una clave nueva. Eso no anula la vieja al instante en todas partes: un cliente que guarda el JWKS en caché deja de aceptarla cuando vuelve a pedirlo (al ver un token con el `kid` nuevo o al caducar su caché). Hasta entonces, como mucho una hora (`max-age=3600`), aceptaría un ID token firmado con la clave filtrada; si no puedes asumirlo, reinicia tus propios clientes y avisa a los de terceros. `gastos-cli` no guarda el JWKS: lo pide en cada `login`.
 
+## Rotar la clave de los secretos TOTP (módulo 92)
+
+Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
+
+1. `uv run python manage.py generar_clave_mfa` (en tu máquina) y `sops edit infra/secretos/produccion.env`: `MFA_CLAVES=nueva,vieja`; `infra/aws/subir-secretos.sh produccion`. Desplegar. Lo nuevo se cifra con la nueva; lo viejo se sigue leyendo.
+2. `docker compose exec web python manage.py rotar_clave_mfa`: vuelve a cifrar todos los secretos con la nueva.
+3. `MFA_CLAVES=nueva` (`sops edit` y `subir-secretos.sh`). Desplegar.
+
+**Si la clave se filtró junto con una copia de la base de datos**, rotar no basta (con las dos, el atacante ya tiene los secretos): hay que desactivar el MFA de todas las cuentas y pedir a cada persona que lo active de nuevo (otro QR).
+
 ## Rotar una clave de age (módulo 86, ejercicio 3)
```

En los tests, una clave nueva en cada ejecución; en producción, `MFA_CLAVES` sin valor por defecto (si falta, Django no arranca: mejor que descubrirlo cuando alguien intenta activar el MFA). Y que exista no basta: una lista vacía, una clave mal copiada o la de desarrollo arrancarían igual. Para eso hay un *system check* de despliegue: una función que `manage.py check --deploy` ejecuta (en el CI y antes de desplegar) y que devuelve una lista de errores. Con `@checks.register(checks.Tags.security, deploy=True)` solo corre con `--deploy`, no en cada `check` o `migrate` ni en los tests, donde la clave es otra. Tres errores: **`usuarios.E001`**, la lista está vacía; **`usuarios.E002`**, una clave es la de desarrollo de `.env.example`, que es pública; **`usuarios.E003`**, una clave no es una clave de Fernet válida (mal copiada o cortada: construir el `Fernet` da `ValueError`). Los mensajes dicen la posición de la clave, nunca su valor (salen en el *log* del CI).

```python
# usuarios/infrastructure/checks/claves_mfa.py — un system check de despliegue (revisión del módulo 92)
"""MFA_CLAVES cifra los secretos TOTP (Fernet). En producción, settings exige que exista, pero una lista vacía, una
clave mal copiada o la de desarrollo arrancarían igual, y el error saldría cuando alguien active el MFA o cuando una
cuenta con MFA intente entrar. `manage.py check --deploy` (en el CI y antes de desplegar) lo para antes.

Los mensajes dicen QUÉ clave (su posición), nunca su valor."""

from cryptography.fernet import Fernet
from django.conf import settings
from django.core import checks

# La de .env.example: pública, solo para desarrollo
CLAVE_DE_DESARROLLO = "ZGV2LW5vLXVzYXItZW4tcHJvZHVjY2lvbi0wMTIzNDU="


@checks.register(checks.Tags.security, deploy=True)
def claves_mfa(app_configs=None, **kwargs):
    claves = [c for c in settings.MFA_CLAVES if c.strip()]
    if not claves:
        return [
            checks.Error(
                "MFA_CLAVES está vacía: no se podría cifrar ni leer ningún secreto TOTP.",
                hint="uv run python manage.py generar_clave_mfa, y la clave a los secretos (SOPS).",
                id="usuarios.E001",
            )
        ]
    errores = []
    for posicion, clave in enumerate(claves, start=1):
        if clave == CLAVE_DE_DESARROLLO:
            errores.append(
                checks.Error(
                    f"La clave n.º {posicion} de MFA_CLAVES es la de desarrollo (.env.example), que es pública.",
                    hint="Genera una con manage.py generar_clave_mfa.",
                    id="usuarios.E002",
                )
            )
            continue
        try:
            Fernet(clave)
        except ValueError:  # no son 32 bytes en base64 urlsafe: mal copiada o cortada
            errores.append(
                checks.Error(
                    f"La clave n.º {posicion} de MFA_CLAVES no es una clave de Fernet válida.",
                    hint="32 bytes en base64 urlsafe, como los que da manage.py generar_clave_mfa.",
                    id="usuarios.E003",
                )
            )
    return errores
```

El paquete `usuarios/infrastructure/checks/` lleva un `__init__.py` vacío. Django registra el *check* cuando se importa el módulo: el `import` va en `UsuariosConfig.ready()` (el *diff* de `usuarios/apps.py`, en §14.6). Como el *check* valida la clave, en el CI ya no basta con que `MFA_CLAVES` exista: el paso de `check --deploy` genera una clave de Fernet de verdad (92c §22.1).

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -39,4 +39,7 @@ OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = env.str("OIDC_RSA_PRIVATE_KEY", multil
 # (OIDC_RSA_PRIVATE_KEYS_INACTIVE, el de base.py: vacío salvo mientras se rota la clave, ejercicio 2 y runbook)
 
+# ── MFA (módulo 92): sin la clave, nadie podría activar la verificación en dos pasos. Sin valor por defecto ──
+MFA_CLAVES = env.list("MFA_CLAVES")
+
 # ── Base de datos: pool en la web (ASGI) ──
 # Con gunicorn + UvicornWorker cada petición síncrona corre en un hilo, y con CONN_MAX_AGE cada hilo se
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -1,2 +1,4 @@
+from cryptography.fernet import Fernet
+
 from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
 from oauth.infrastructure.crypto.claves import nueva_clave_pem
@@ -21,4 +23,6 @@ EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus ev
 # Módulo 90: una clave de firma nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
+# Módulo 92: una clave nueva para cifrar los secretos TOTP; las de los tests nunca han cifrado nada fuera de ellos
+MFA_CLAVES = [Fernet.generate_key().decode()]
 
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
```

### 14.3 Los modelos

Cinco tablas nuevas: el segundo factor de cada cuenta (el secreto cifrado, el último paso, los fallos), los códigos de recuperación (*selector* y verificador), el *user handle* de WebAuthn de cada cuenta, las *passkeys* y las sesiones.

```python
# usuarios/infrastructure/database/models/segundo_factor_model.py — el TOTP de una cuenta y su contador de fallos (módulo 92)
from django.conf import settings
from django.db import models


class SegundoFactor(models.Model):
    """El TOTP de una cuenta y su contador de fallos. El secreto, cifrado (Fernet con MFA_CLAVES): quien lea la base
    de datos (una copia de seguridad, un volcado) no puede generar códigos."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True)
    secreto = models.TextField(blank=True)  # el token de Fernet: versión, momento, IV, cifrado y HMAC
    activo = models.BooleanField(default=False)
    ultimo_paso = models.BigIntegerField(null=True, blank=True)
    fallos = models.PositiveIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "segundo factor"
        verbose_name_plural = "segundos factores"

    def __str__(self):
        return f"{self.usuario_id}: {'activo' if self.activo else 'inactivo'}"
```

```python
# usuarios/infrastructure/database/models/codigo_recuperacion_model.py — un código de recuperación, con hash (módulo 92)
from django.conf import settings
from django.db import models


class CodigoRecuperacion(models.Model):
    """Un código de un solo uso para cuando no tienes el móvil. Selector + verificador: el selector (4 caracteres)
    encuentra la fila; el verificador (12) se guarda con PBKDF2 y sal (pbkdf2_sha256$iteraciones$sal$hash), como una
    contraseña: una copia de la base de datos no los descubre."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="codigos_recuperacion")
    selector = models.CharField(max_length=4)
    verificador = models.CharField(max_length=128)
    usado = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "código de recuperación"
        verbose_name_plural = "códigos de recuperación"
        constraints = [models.UniqueConstraint(fields=["usuario", "selector"], name="codigo_recuperacion_unico")]

    def __str__(self):
        return f"{self.usuario_id}: {self.selector}…"
```

```python
# usuarios/infrastructure/database/models/manija_webauthn_model.py — el user handle de WebAuthn de una cuenta (módulo 92)
from django.conf import settings
from django.db import models


class ManijaWebAuthn(models.Model):
    """El user handle de WebAuthn de una cuenta: 32 bytes aleatorios, ni el id ni el email (el autenticador lo guarda
    con la passkey y lo devuelve al entrar: así Gastos sabe de quién es sin que nadie escriba su email)."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True)
    manija = models.BinaryField(unique=True)

    def __str__(self):
        return f"{self.usuario_id}"
```

```python
# usuarios/infrastructure/database/models/passkey_model.py — una passkey registrada (módulo 92)
from django.conf import settings
from django.db import models
from django.utils import timezone


class Passkey(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="passkeys")
    credencial_id = models.BinaryField(unique=True)
    clave_publica = models.BinaryField()
    contador = models.BigIntegerField(default=0)
    nombre = models.CharField(max_length=60)
    sincronizada = models.BooleanField(default=False)
    transportes = models.JSONField(default=list, blank=True)
    creada = models.DateTimeField(default=timezone.now)
    ultimo_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "passkey"

    def __str__(self):
        return f"{self.usuario_id}: {self.nombre}"
```

```python
# usuarios/infrastructure/database/models/sesion_model.py — una sesión de Gastos: desde dónde, cuándo, con qué factores (módulo 92)
from django.conf import settings
from django.db import models
from django.utils import timezone


class Sesion(models.Model):
    """Una sesión abierta: la de la SPA (sus refresh tokens rotan, el `sid` se queda) o la del authorization server
    (la de Django, en /api/oauth/). Desde dónde, cuándo y con qué factores: para la lista de «Sesiones», el step-up
    (`autenticada` es el auth_time) y el aviso de dispositivo nuevo."""

    sid = models.UUIDField(primary_key=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sesiones")
    canal = models.CharField(max_length=20)
    factores = models.JSONField(default=list)
    passkey_sincronizada = models.BooleanField(default=False)
    autenticada = models.DateTimeField()  # la última vez que demostró quién es (al entrar o en un step-up)
    creada = models.DateTimeField(default=timezone.now)
    ultimo_uso = models.DateTimeField(default=timezone.now)  # en la SPA, la última rotación de su refresh
    caduca = models.DateTimeField()  # sin usarse hasta entonces, ya no está abierta (vida(), sesiones_orm.py)
    dispositivo = models.CharField(max_length=64)  # SHA-256 de la cookie `dispositivo`, no la cookie
    descripcion = models.CharField(max_length=100, blank=True)  # "Chrome en macOS"
    ip = models.CharField(max_length=50, blank=True)  # aproximada: la red, no la máquina
    refresh_jti = models.CharField(max_length=64, blank=True)  # el del refresh vigente: solo ese la renueva
    refresh_jti_anterior = models.CharField(max_length=64, blank=True)  # el rotado (el de otra pestaña, al momento)
    cerrada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "sesión"
        verbose_name_plural = "sesiones"
        indexes = [models.Index(fields=["usuario", "dispositivo"], name="sesion_usuario_dispositivo")]

    def __str__(self):
        return f"{self.sid} ({self.usuario_id}, {self.canal})"
```

```diff
diff --git a/backend/usuarios/models.py b/backend/usuarios/models.py
--- a/backend/usuarios/models.py
+++ b/backend/usuarios/models.py
@@ -1,6 +1,11 @@
 # usuarios/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models). Viven en
-# infrastructure/database/models/; este módulo es la puerta de entrada (módulos 87, 88 y 91).
+# infrastructure/database/models/; este módulo es la puerta de entrada (módulos 87, 88, 91 y 92).
+from usuarios.infrastructure.database.models.codigo_recuperacion_model import CodigoRecuperacion
 from usuarios.infrastructure.database.models.identidad_externa_model import IdentidadExterna
+from usuarios.infrastructure.database.models.manija_webauthn_model import ManijaWebAuthn
+from usuarios.infrastructure.database.models.passkey_model import Passkey
+from usuarios.infrastructure.database.models.segundo_factor_model import SegundoFactor
+from usuarios.infrastructure.database.models.sesion_model import Sesion
 from usuarios.infrastructure.database.models.usuario_model import Usuario
 
-__all__ = ["IdentidadExterna", "Usuario"]
+__all__ = ["CodigoRecuperacion", "IdentidadExterna", "ManijaWebAuthn", "Passkey", "SegundoFactor", "Sesion", "Usuario"]
```

La migración (`usuarios/migrations/0003_mfa_passkeys_sesiones.py`) la genera `makemigrations`; no tiene nada a mano. La siguiente, sí: la lista negra de simplejwt sale de `INSTALLED_APPS` (92a §7.2), y sin la app instalada Django ya no puede deshacer sus migraciones. Esta borra sus dos tablas (con los *refresh tokens* enteros que guardaban) y su rastro en `django_migrations`; en una base de datos nueva no hay nada que borrar:

```python
# usuarios/migrations/0004_sin_lista_negra.py — módulo 92: la revocación de los refresh tokens es la de Sesion
#
# La lista negra de simplejwt (rest_framework_simplejwt.token_blacklist) sale de INSTALLED_APPS: Sesion recuerda el
# refresh vigente de cada sesión (su jti) y decide si se renueva. Sus dos tablas guardaban cada refresh token entero:
# se borran, con lo que tuvieran. (Sin la app instalada, Django ya no puede deshacer sus migraciones: se hace aquí.)
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("usuarios", "0003_mfa_passkeys_sesiones")]

    operations = [
        migrations.RunSQL(
            [
                "DROP TABLE IF EXISTS token_blacklist_blacklistedtoken",
                "DROP TABLE IF EXISTS token_blacklist_outstandingtoken",
                "DELETE FROM django_migrations WHERE app = 'token_blacklist'",
            ],
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
```

### 14.4 El segundo factor, los códigos y las *passkeys* con el ORM

```python
# usuarios/infrastructure/database/repositories/segundo_factor_command_repository_orm.py — ISegundoFactorCommandRepository con el ORM (módulo 92)
from usuarios.domain.bo.segundo_factor import SegundoFactor
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository
from usuarios.infrastructure.database.cifrado import cifrar, descifrar
from usuarios.infrastructure.database.models.segundo_factor_model import SegundoFactor as SegundoFactorModel


class SegundoFactorCommandRepositoryORM(ISegundoFactorCommandRepository):
    def de(self, usuario_id, *, bloquear=False):
        filas = SegundoFactorModel.objects.filter(usuario_id=usuario_id)
        if bloquear:
            # FOR UPDATE no bloquea una fila que no existe: sin ella (una cuenta sin MFA, en el step-up con la
            # contraseña), los fallos en paralelo contarían como uno. Se crea vacía y se bloquea esa
            SegundoFactorModel.objects.get_or_create(usuario_id=usuario_id)
        fila = (filas.select_for_update() if bloquear else filas).first()
        if fila is None:
            return SegundoFactor(usuario_id)
        return SegundoFactor(
            usuario_id, descifrar(fila.secreto) if fila.secreto else None, fila.activo, fila.ultimo_paso,
            fila.fallos, fila.bloqueado_hasta,
        )  # fmt: skip

    def guardar(self, segundo):
        SegundoFactorModel.objects.update_or_create(
            usuario_id=segundo.usuario_id,
            defaults={
                "secreto": cifrar(segundo.secreto) if segundo.secreto else "",  # nunca en claro en la BD
                "activo": segundo.activo,
                "ultimo_paso": segundo.ultimo_paso,
                "fallos": segundo.fallos,
                "bloqueado_hasta": segundo.bloqueado_hasta,
            },
        )
```

```python
# usuarios/infrastructure/database/services/codigos_de_recuperacion_orm.py — ICodigosDeRecuperacion con el ORM (módulo 92)
import hashlib
import hmac
import secrets

from django.db import transaction
from django.utils import timezone

from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.infrastructure.database.models.codigo_recuperacion_model import (
    CodigoRecuperacion as CodigoRecuperacionModel,
)

# Los códigos de recuperación: 16 caracteres de un alfabeto sin los que se confunden (0/O, 1/I/L, U/V), en 4 grupos.
# Los 4 primeros son el selector (encuentra la fila); los 12 restantes, el verificador: 29^12 ≈ 2^58 posibilidades.
ALFABETO = "ABCDEFGHJKMNPQRSTWXYZ23456789"


ITERACIONES = 100_000  # PBKDF2: 58 bits de azar no necesitan el millón de una contraseña humana; generar 10, al momento


def _derivar(verificador: str, sal: str, iteraciones: int = ITERACIONES) -> str:
    return hashlib.pbkdf2_hmac("sha256", verificador.encode(), sal.encode(), iteraciones).hex()


def normalizar_codigo(codigo: str) -> str:
    """'abcd-efgh jkmn-pqrs' → 'ABCDEFGHJKMNPQRS': como lo escriba la persona."""
    return "".join(c for c in (codigo or "").upper() if c.isalnum())


class CodigosDeRecuperacionORM(ICodigosDeRecuperacion):
    def generar(self, usuario_id):
        codigos, filas = [], []
        while len(codigos) < 10:
            codigo = "".join(secrets.choice(ALFABETO) for _ in range(16))
            if any(c[:4] == codigo[:4] for c in codigos):
                continue  # el selector, único por cuenta
            sal = secrets.token_hex(16)
            filas.append(CodigoRecuperacionModel(
                usuario_id=usuario_id, selector=codigo[:4],
                verificador=f"pbkdf2_sha256${ITERACIONES}${sal}${_derivar(codigo[4:], sal)}",
            ))  # fmt: skip
            codigos.append(codigo)
        with transaction.atomic():
            CodigoRecuperacionModel.objects.filter(usuario_id=usuario_id).delete()  # los anteriores, fuera
            CodigoRecuperacionModel.objects.bulk_create(filas)
        return ["-".join(c[i : i + 4] for i in range(0, 16, 4)) for c in codigos]

    def usar(self, usuario_id, codigo):
        codigo = normalizar_codigo(codigo)
        if len(codigo) != 16:
            return False
        fila = CodigoRecuperacionModel.objects.filter(
            usuario_id=usuario_id, selector=codigo[:4], usado__isnull=True
        ).first()
        if fila is None:
            return False
        _, iteraciones, sal, esperado = fila.verificador.split("$")
        if not hmac.compare_digest(_derivar(codigo[4:], sal, int(iteraciones)), esperado):
            return False
        # Un solo uso, también con dos peticiones a la vez: solo una cambia la fila de "sin usar" a "usado"
        return CodigoRecuperacionModel.objects.filter(pk=fila.pk, usado__isnull=True).update(usado=timezone.now()) == 1

    def quedan(self, usuario_id):
        return CodigoRecuperacionModel.objects.filter(usuario_id=usuario_id, usado__isnull=True).count()

    def borrar(self, usuario_id):
        CodigoRecuperacionModel.objects.filter(usuario_id=usuario_id).delete()
```

```python
# usuarios/infrastructure/database/repositories/passkey_command_repository_orm.py — IPasskeyCommandRepository con el ORM (módulo 92)
import secrets

from django.utils import timezone

from usuarios.domain.bo.passkey import Passkey
from usuarios.domain.exceptions.passkey_no_encontrada_exception import PasskeyNoEncontradaException
from usuarios.domain.repositories.i_passkey_command_repository import IPasskeyCommandRepository
from usuarios.infrastructure.database.models.manija_webauthn_model import ManijaWebAuthn as ManijaWebAuthnModel
from usuarios.infrastructure.database.models.passkey_model import Passkey as PasskeyModel


def _a_dominio(fila: PasskeyModel) -> Passkey:
    return Passkey(
        fila.usuario_id, bytes(fila.credencial_id), bytes(fila.clave_publica), fila.contador, fila.nombre,
        fila.sincronizada, tuple(fila.transportes), fila.pk,
    )  # fmt: skip


class PasskeyCommandRepositoryORM(IPasskeyCommandRepository):
    def de_usuario(self, usuario_id):
        return [_a_dominio(f) for f in PasskeyModel.objects.filter(usuario_id=usuario_id).order_by("creada")]

    def por_credencial(self, credencial_id):
        fila = PasskeyModel.objects.filter(credencial_id=credencial_id).first()
        return _a_dominio(fila) if fila else None

    def guardar(self, passkey):
        if passkey.id is None:
            passkey.id = PasskeyModel.objects.create(
                usuario_id=passkey.usuario_id, credencial_id=passkey.credencial_id,
                clave_publica=passkey.clave_publica, contador=passkey.contador, nombre=passkey.nombre,
                sincronizada=passkey.sincronizada, transportes=list(passkey.transportes),
            ).pk  # fmt: skip
        else:
            PasskeyModel.objects.filter(pk=passkey.id).update(
                contador=passkey.contador, sincronizada=passkey.sincronizada, ultimo_uso=timezone.now()
            )

    def borrar(self, usuario_id, passkey_id):
        fila = PasskeyModel.objects.filter(usuario_id=usuario_id, pk=passkey_id).first()
        if fila is None:
            raise PasskeyNoEncontradaException()
        fila.delete()
        return fila.nombre

    def manija(self, usuario_id):
        fila, _ = ManijaWebAuthnModel.objects.get_or_create(
            usuario_id=usuario_id, defaults={"manija": secrets.token_bytes(32)}
        )
        return bytes(fila.manija)

    def usuario_de_manija(self, manija):
        return ManijaWebAuthnModel.objects.filter(manija=manija).values_list("usuario_id", flat=True).first()
```

- **`SegundoFactorCommandRepositoryORM`** cifra al guardar y descifra al leer: el dominio nunca ve el texto cifrado, y la base de datos nunca ve el secreto. Con `bloquear=True`, `select_for_update()`.
- **`CodigosDeRecuperacionORM.usar`** (un *adapter* de base de datos que no es un repositorio: los códigos no son un objeto del dominio, por eso viven en `database/services/`): el *selector* encuentra la fila sin usar, PBKDF2 compara el verificador en tiempo constante, y el `UPDATE … WHERE usado IS NULL` hace que de dos peticiones con el mismo código solo una lo gaste.
- **`PasskeyCommandRepositoryORM.manija`** crea el *user handle* la primera vez (32 bytes aleatorios) y lo devuelve siempre igual: el autenticador lo guarda con cada *passkey* de la cuenta.

Una *passkey* es otra forma de entrar sin contraseña, como un proveedor social (módulo 91 §10.4): si soporte desactiva una cuenta que solo tiene *passkeys*, tampoco es un registro a medias, y «Recuperar contraseña» no debe reactivarla. Una línea en `estado()`, con el `related_name="passkeys"` del modelo de §14.3, y el *docstring* de `EstadoCuenta.de()` que lo cuenta:

```diff
diff --git a/backend/usuarios/domain/enums/estado_cuenta.py b/backend/usuarios/domain/enums/estado_cuenta.py
--- a/backend/usuarios/domain/enums/estado_cuenta.py
+++ b/backend/usuarios/domain/enums/estado_cuenta.py
@@ -12,5 +12,5 @@ class EstadoCuenta(StrEnum):
     @classmethod
     def de(cls, *, activa: bool, con_contrasena: bool, con_otro_acceso: bool) -> "EstadoCuenta":
-        """con_otro_acceso: un proveedor social vinculado. Desde el módulo 91 una cuenta activa
+        """con_otro_acceso: un proveedor social vinculado o una passkey. Desde el módulo 91 una cuenta activa
         puede no tener contraseña: si soporte la desactiva, "inactiva y sin contraseña" ya no basta para
         decir que es un registro sin completar, y el enlace de completarlo la reactivaría."""
diff --git a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
--- a/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
+++ b/backend/usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py
@@ -20,5 +20,5 @@ class CuentaCommandRepositoryORM(ICuentaCommandRepository):
             activa=usuario.is_active,
             con_contrasena=usuario.has_usable_password(),
-            con_otro_acceso=usuario.identidades.exists(),
+            con_otro_acceso=usuario.identidades.exists() or usuario.passkeys.exists(),
         )
 
```

### 14.5 Las sesiones: `database/services/sesiones_orm.py`

El *adapter* del *port* `ISesiones`: la caducidad en `vigentes()` (las abiertas son las no cerradas **y** sin caducar), la rotación en `rotar` (un `UPDATE` condicionado al `jti` vigente; si no afecta a ninguna fila, la fila dice por qué) y los tres efectos de cerrar una sesión (92a §7.2) en `_cerrar`: la fila, la caché y la *signal* `sesiones_cerradas`, que avisa al servicio de estadísticas y a los WebSocket abiertos (por qué y cómo, en §16.5). `cerrar_todas` (la del módulo 35, al cambiar la contraseña, y también al recuperarla) cierra las filas, sin lista negra que llenar.

```python
# usuarios/infrastructure/database/services/sesiones_orm.py — ISesiones con el ORM (módulos 35 y 92)
#
# Una sesión de la SPA es una cadena de refresh tokens (cada uso rota el anterior); el `sid` la nombra de principio a
# fin (va dentro de cada refresh y de cada access) y la fila recuerda cuál es el refresh vigente (`refresh_jti`). Con
# eso, la fila es la que decide: /auth/refresh/ solo renueva una sesión abierta, sin caducar y con su refresh vigente
# (RenovarSesionUseCase). Por eso aquí no hace falta la lista negra de simplejwt, que guardaba cada refresh token entero en
# la base de datos: de cada uno basta su jti, que no sirve para nada sin la firma.
# Cerrar una sesión tiene tres efectos: la fila queda cerrada (su refresh ya no renueva), su sid queda en la caché
# durante lo que dura un access (JWTConSesion rechaza ya los access de 10 minutos que tenga) y se avisa a quien valida
# esos access sin preguntar aquí (la signal sesiones_cerradas: el servicio de estadísticas y los WebSocket).
import hashlib
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from usuarios.application.ports.i_sesiones import ISesiones
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.estado_renovacion import EstadoRenovacion
from usuarios.domain.enums.factor import Factor
from usuarios.domain.exceptions.sesion_no_encontrada_exception import SesionNoEncontradaException
from usuarios.domain.services.dispositivos import describir_dispositivo, ip_aproximada
from usuarios.domain.services.renovacion import clasificar_refresh
from usuarios.domain.vo.autenticacion import Autenticacion
from usuarios.domain.vo.renovacion import Renovacion
from usuarios.infrastructure.database.models.sesion_model import Sesion as SesionModel
from usuarios.infrastructure.signals.usuarios_signals import sesiones_cerradas


def clave_cerrada(sid: str) -> str:
    return f"sesion:cerrada:{sid}"


def huella(dispositivo: str) -> str:
    return hashlib.sha256(dispositivo.encode()).hexdigest()  # la cookie no se guarda: quien lea la BD no la tiene


def _uuid(sid: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(sid))
    except ValueError:
        return None


def vida(canal: str):
    """Lo que dura una sesión sin usarse: la de la SPA, lo que su refresh (cada renovación vuelve a empezar); la del
    authorization server, lo que su sesión de Django."""
    if canal == Canal.SPA:
        return settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"]
    return timedelta(seconds=settings.SESSION_COOKIE_AGE)


def vigentes():
    """Las sesiones abiertas: ni cerradas ni caducadas (una sesión abandonada no se queda «abierta» para siempre)."""
    return SesionModel.objects.filter(cerrada__isnull=True, caduca__gt=timezone.now())


class SesionesORM(ISesiones):
    def cerrar_todas(self, usuario_id):
        """Al cambiar o recuperar la contraseña: todas sus sesiones, cerradas."""
        self._cerrar(vigentes().filter(usuario_id=usuario_id))

    def abrir(self, *, usuario_id, canal, autenticacion, contexto):
        ahora = timezone.now()
        sesion = SesionModel.objects.create(
            sid=uuid.uuid4(), usuario_id=usuario_id, canal=canal, factores=sorted(autenticacion.factores),
            passkey_sincronizada=autenticacion.passkey_sincronizada, autenticada=autenticacion.momento,
            creada=ahora, ultimo_uso=ahora, caduca=ahora + vida(canal), dispositivo=huella(contexto.dispositivo),
            descripcion=describir_dispositivo(contexto.user_agent), ip=ip_aproximada(contexto.ip),
        )  # fmt: skip
        return str(sesion.sid)

    def refresh_emitido(self, sid, jti):
        SesionModel.objects.filter(sid=_uuid(sid)).update(refresh_jti=jti)

    def autenticacion(self, sid):
        fila = vigentes().filter(sid=_uuid(sid)).first() if _uuid(sid) else None
        if fila is None:
            return None
        return Autenticacion(frozenset(Factor(f) for f in fila.factores), fila.autenticada, fila.passkey_sincronizada)

    def reautenticada(self, sid, autenticacion):
        SesionModel.objects.filter(sid=_uuid(sid)).update(
            factores=sorted(autenticacion.factores), autenticada=autenticacion.momento,
            passkey_sincronizada=autenticacion.passkey_sincronizada,
        )  # fmt: skip

    def rotar(self, sid, *, presentado, nuevo, contexto):
        if _uuid(sid) is None or not presentado:
            return Renovacion(EstadoRenovacion.CERRADA)
        ahora = timezone.now()
        abiertas = vigentes().filter(sid=_uuid(sid))
        cambios = {"refresh_jti": nuevo, "refresh_jti_anterior": presentado, "ultimo_uso": ahora,
                   "caduca": ahora + vida(Canal.SPA)}  # fmt: skip
        if contexto.ip:
            cambios["ip"] = ip_aproximada(contexto.ip)
        # Un UPDATE condicionado al refresh vigente: de dos peticiones con el mismo refresh, solo una lo rota
        if abiertas.filter(refresh_jti=presentado).update(**cambios) == 1:
            return Renovacion(EstadoRenovacion.ROTADA)
        fila = abiertas.first()
        if fila is None:
            return Renovacion(EstadoRenovacion.CERRADA)
        estado = clasificar_refresh(
            presentado=presentado, anterior=fila.refresh_jti_anterior, desde_la_rotacion=ahora - fila.ultimo_uso
        )
        return Renovacion(estado, fila.usuario_id, fila.descripcion)

    def cerrar(self, usuario_id, sid):
        sesiones = vigentes().filter(usuario_id=usuario_id, sid=_uuid(sid))
        if _uuid(sid) is None or not sesiones.exists():
            raise SesionNoEncontradaException()
        self._cerrar(sesiones)

    def cerrar_las_demas(self, usuario_id, sid):
        return self._cerrar(vigentes().filter(usuario_id=usuario_id).exclude(sid=_uuid(sid)))

    def dispositivo_conocido(self, usuario_id, dispositivo):
        return SesionModel.objects.filter(usuario_id=usuario_id, dispositivo=huella(dispositivo)).exists()

    def cuantas(self, usuario_id):
        return SesionModel.objects.filter(usuario_id=usuario_id).count()

    def _cerrar(self, sesiones) -> int:
        """El único sitio que cierra sesiones: lo que haya que hacer al cerrar una, se hace aquí y no se le olvida a
        ninguno de los use cases que cierran (el logout, «Cerrar las demás», la contraseña, un refresh reutilizado)."""
        vida_del_access = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
        sids = [str(sid) for sid in sesiones.values_list("sid", flat=True)]
        if not sids:
            return 0
        for sid in sids:
            cache.set(clave_cerrada(sid), True, timeout=int(vida_del_access.total_seconds()))
        # El cierre y su aviso, juntos: el outbox de Kafka guarda el mensaje en esta transacción (dentro de la de un use
        # case, un savepoint; el logout y «Cerrar las demás» llegan sin ella)
        with transaction.atomic():
            cerradas = sesiones.update(cerrada=timezone.now())
            # Lo saben quienes no preguntan a Django en cada petición: el servicio de estadísticas y los WebSocket
            sesiones_cerradas.send(sender=SesionesORM, sids=sids, hasta=timezone.now() + vida_del_access)
        return cerradas
```

El `sid` entra en el *refresh* al emitirlo, y simplejwt lo copia al *access* y al *refresh* rotado; el `jti` sale con el par, para que la fila sepa cuál es el vigente:

```diff
diff --git a/backend/usuarios/infrastructure/auth/tokens_simple_jwt.py b/backend/usuarios/infrastructure/auth/tokens_simple_jwt.py
--- a/backend/usuarios/infrastructure/auth/tokens_simple_jwt.py
+++ b/backend/usuarios/infrastructure/auth/tokens_simple_jwt.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/auth/tokens_simple_jwt.py — ITokens con simplejwt (módulo 91)
+# usuarios/infrastructure/auth/tokens_simple_jwt.py — ITokens con simplejwt (módulos 91 y 92)
 from django.contrib.auth import get_user_model
 from django.contrib.auth.models import update_last_login
@@ -12,8 +12,11 @@ class TokensSimpleJWT(ITokens):
     """El mismo par que daba el login con contraseña (TokenObtainPairSerializer), para cualquier forma de entrar."""
 
-    def emitir(self, usuario_id):
+    def emitir(self, usuario_id, sid):
         usuario = get_user_model().objects.get(pk=usuario_id)
-        refresh = RefreshToken.for_user(usuario)  # y su OutstandingToken: entra en la blacklist como siempre
+        refresh = RefreshToken.for_user(usuario)
+        # Módulo 92: la sesión a la que pertenece. Al rotar, simplejwt copia los claims al refresh nuevo (y al
+        # access): el sid acompaña a la sesión de principio a fin
+        refresh["sid"] = sid
         if api_settings.UPDATE_LAST_LOGIN:
             update_last_login(None, usuario)
-        return ParDeTokens(access=str(refresh.access_token), refresh=str(refresh))
+        return ParDeTokens(access=str(refresh.access_token), refresh=str(refresh), jti=refresh["jti"])
```

Los *logins* pendientes y los retos de WebAuthn, en la caché, junto a las transacciones del *social login* del 91. Las claves se guardan con *hash* y `consumir` usa que `cache.delete()` dice si existía: de dos peticiones a la vez, solo una gana. `intento` anota un intento antes de comprobar y, sin intentos, borra el pendiente.

```python
# usuarios/infrastructure/cache/pendientes_en_cache.py — IPendientes en la caché de Django (Redis) (módulo 92)
import dataclasses
import hashlib
import secrets
import time

from django.conf import settings
from django.core.cache import cache

from usuarios.application.ports.i_pendientes import IPendientes
from usuarios.domain.enums.factor import Factor
from usuarios.domain.vo.login_pendiente import LoginPendiente


def _clave_pendiente(clave: str) -> str:
    return "mfa:pendiente:" + hashlib.sha256(clave.encode()).hexdigest()


def _clave_intentos(clave: str) -> str:
    # Un contador aparte, con INCR (atómico en Redis): leer, sumar uno y escribir dejaría pasar de 5 intentos a
    # peticiones en paralelo (todas leerían el mismo número)
    return "mfa:intentos:" + hashlib.sha256(clave.encode()).hexdigest()


class PendientesEnCache(IPendientes):
    """El login a medias. Como la transacción social: el navegador lleva una clave aleatoria (cookie HttpOnly) y aquí
    se guarda su hash. No es una sesión: con ella solo se puede intentar el segundo factor, unas pocas veces. (El
    límite de verdad es el de la cuenta, en la base de datos y con la fila bloqueada: SegundoFactor.fallos.)"""

    def guardar(self, pendiente):
        clave = secrets.token_urlsafe(32)
        self._poner(clave, pendiente, time.time() + settings.MFA_PENDIENTE_SEGUNDOS)
        return clave

    def leer(self, clave):
        datos = cache.get(_clave_pendiente(clave))
        if not datos:
            return None
        intentos = cache.get(_clave_intentos(clave), 0)
        return LoginPendiente(
            **datos["pendiente"] | {"primero": Factor(datos["pendiente"]["primero"]), "intentos": intentos}
        )

    def intento(self, clave):
        datos = cache.get(_clave_pendiente(clave))
        if not datos:
            return False
        restante = max(1, int(datos["caduca"] - time.time()))  # lo que le quedaba: un intento no alarga su vida
        cache.add(_clave_intentos(clave), 0, timeout=restante)  # solo si no existe: el primero lo crea a 0
        try:
            intentos = cache.incr(_clave_intentos(clave))
        except ValueError:  # ha caducado entre las dos líneas
            return False
        if intentos > LoginPendiente.MAX_INTENTOS:
            # El login pendiente, fuera; el contador se queda hasta que caduque: si se borrara, otra petición que ya
            # hubiera leído el pendiente lo volvería a crear a 0 y tendría otros cinco intentos
            cache.delete(_clave_pendiente(clave))
            return False
        return True

    def consumir(self, clave):
        pendiente = self.leer(clave)
        # delete() dice si existía: de dos peticiones a la vez, solo una abre la sesión
        if pendiente is None or not cache.delete(_clave_pendiente(clave)):
            return None
        cache.delete(_clave_intentos(clave))
        return pendiente

    def _poner(self, clave, pendiente, caduca: float):
        datos = {"pendiente": dataclasses.asdict(pendiente), "caduca": caduca}
        cache.set(_clave_pendiente(clave), datos, timeout=max(1, int(caduca - time.time())))
```

```python
# usuarios/infrastructure/cache/retos_en_cache.py — IRetos en la caché de Django (Redis) (módulo 92)
import hashlib

from django.core.cache import cache

from usuarios.application.ports.i_retos import IRetos


class RetosEnCache(IRetos):
    def guardar(self, ambito, challenge):
        cache.set("webauthn:reto:" + hashlib.sha256(ambito.encode()).hexdigest(), challenge, timeout=300)

    def consumir(self, ambito):
        clave = "webauthn:reto:" + hashlib.sha256(ambito.encode()).hexdigest()
        challenge = cache.get(clave)
        return challenge if challenge is not None and cache.delete(clave) else None
```

Y los *query services* de las pantallas «Seguridad» y «Sesiones» (con sus *use cases* de consulta, 92a §13.4), y el de «Métodos de acceso», que ahora cuenta las *passkeys*:

```python
# usuarios/infrastructure/database/repositories/seguridad_query_service_orm.py — «Seguridad» (módulo 92)
from usuarios.domain.read_models.passkey_registrada import PasskeyRegistrada
from usuarios.domain.read_models.seguridad import Seguridad
from usuarios.domain.repositories.i_seguridad_query_service import ISeguridadQueryService
from usuarios.infrastructure.database.models.codigo_recuperacion_model import (
    CodigoRecuperacion as CodigoRecuperacionModel,
)
from usuarios.infrastructure.database.models.passkey_model import Passkey as PasskeyModel
from usuarios.infrastructure.database.models.segundo_factor_model import SegundoFactor as SegundoFactorModel


class SeguridadQueryServiceORM(ISeguridadQueryService):
    def de_usuario(self, usuario_id: int) -> Seguridad:
        return Seguridad(
            mfa=SegundoFactorModel.objects.filter(usuario_id=usuario_id, activo=True).exists(),
            codigos_restantes=CodigoRecuperacionModel.objects.filter(usuario_id=usuario_id, usado__isnull=True).count(),
            passkeys=tuple(
                PasskeyRegistrada(p.pk, p.nombre, p.sincronizada, p.creada, p.ultimo_uso)
                for p in PasskeyModel.objects.filter(usuario_id=usuario_id).order_by("creada")
            ),
        )
```

```python
# usuarios/infrastructure/database/repositories/sesion_activa_query_service_orm.py — «Sesiones» (módulo 92)
from usuarios.domain.read_models.sesion_activa import SesionActiva
from usuarios.domain.repositories.i_sesion_activa_query_service import ISesionActivaQueryService
from usuarios.infrastructure.database.services.sesiones_orm import vigentes


class SesionActivaQueryServiceORM(ISesionActivaQueryService):
    def de_usuario(self, usuario_id: int, sid_actual: str | None) -> list[SesionActiva]:
        filas = vigentes().filter(usuario_id=usuario_id).order_by("-ultimo_uso")
        return [
            SesionActiva(str(s.sid), s.canal, s.descripcion, s.ip, s.creada, s.ultimo_uso, tuple(s.factores),
                         str(s.sid) == sid_actual)
            for s in filas
        ]  # fmt: skip
```

```diff
diff --git a/backend/usuarios/infrastructure/database/repositories/acceso_query_service_orm.py b/backend/usuarios/infrastructure/database/repositories/acceso_query_service_orm.py
--- a/backend/usuarios/infrastructure/database/repositories/acceso_query_service_orm.py
+++ b/backend/usuarios/infrastructure/database/repositories/acceso_query_service_orm.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/database/repositories/acceso_query_service_orm.py — «Métodos de acceso» (módulo 91)
+# usuarios/infrastructure/database/repositories/acceso_query_service_orm.py — «Métodos de acceso» (módulos 91 y 92)
 from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.domain.read_models.acceso import Acceso
@@ -7,4 +7,5 @@ from usuarios.infrastructure.database.models.identidad_externa_model import (
     IdentidadExterna as IdentidadExternaModel,
 )
+from usuarios.infrastructure.database.models.passkey_model import Passkey as PasskeyModel
 from usuarios.infrastructure.database.models.usuario_model import Usuario as UsuarioModel
 
@@ -19,3 +20,4 @@ class AccesoQueryServiceORM(IAccesoQueryService):
                 for f in filas
             ),
+            passkeys=PasskeyModel.objects.filter(usuario_id=usuario_id).count(),
         )
```

### 14.6 Los avisos por email

Los eventos nuevos van al publicador (en `on_commit`, módulo 88) y de ahí a dos tareas de django.tasks, en la cola `emails`. Siempre al email de la cuenta, en su idioma y su zona horaria. `AVISOS` tiene un texto por cambio: los de las contraseñas, el MFA, las *passkeys* y los proveedores, los fallos seguidos del segundo factor y su techo, la sesión cerrada por un *refresh* reutilizado y la recuperación de la cuenta (con el enlace a «Aplicaciones conectadas»).

```diff
diff --git a/backend/usuarios/apps.py b/backend/usuarios/apps.py
--- a/backend/usuarios/apps.py
+++ b/backend/usuarios/apps.py
@@ -8,5 +8,9 @@ class UsuariosConfig(AppConfig):
         # Las tareas de django.tasks se importan por su ruta (usuarios.tasks); aquí, como en el resto de apps, los
         # adapters de entrada que viven en infrastructure/ (módulos 87 y 88)
+        from .infrastructure.api.schema import esquema_jwt  # noqa: F401  (módulo 92: el esquema de JWTConSesion)
+        from .infrastructure.checks import claves_mfa  # noqa: F401  (check --deploy de MFA_CLAVES)
         from .infrastructure.tasks import (  # noqa: F401
+            enviar_aviso_dispositivo_nuevo_task,
+            enviar_aviso_seguridad_task,
             enviar_aviso_vinculacion_task,
             enviar_email_completar_registro_task,
diff --git a/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py b/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
--- a/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
+++ b/backend/usuarios/infrastructure/messaging/publicador_eventos_django.py
@@ -1,11 +1,13 @@
-# usuarios/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las cuentas (módulos 88 y 91)
+# usuarios/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las cuentas (módulos 88, 91 y 92)
 from django.db import transaction
 from django.utils.module_loading import import_string
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
+from usuarios.domain.events.inicio_desde_dispositivo_nuevo_event import InicioDesdeDispositivoNuevoEvent
 from usuarios.domain.events.proveedor_vinculado_event import ProveedorVinculadoEvent
 from usuarios.domain.events.recuperacion_pedida_event import RecuperacionPedidaEvent
 from usuarios.domain.events.registro_con_cuenta_activa_event import RegistroConCuentaActivaEvent
 from usuarios.domain.events.registro_por_completar_event import RegistroPorCompletarEvent
+from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
 
 # Las tareas de django.tasks por su ruta estable (la que guarda la cola): el publicador no importa tasks/
@@ -14,4 +16,5 @@ CUENTA_EXISTENTE = "usuarios.tasks.enviar_email_cuenta_existente"
 RECUPERACION = "usuarios.tasks.enviar_email_recuperacion"
 VINCULACION = "usuarios.tasks.enviar_aviso_vinculacion"  # módulo 91, ejercicio 2
+DISPOSITIVO, SEGURIDAD = "usuarios.tasks.enviar_aviso_dispositivo_nuevo", "usuarios.tasks.enviar_aviso_seguridad"  # 92
 
 
@@ -28,4 +31,11 @@ class PublicadorEventosDjango(IPublicadorEventos):
                 case ProveedorVinculadoEvent(usuario_id=u, proveedor=p, cuenta=c):
                     transaction.on_commit(lambda u=u, p=p, c=c: import_string(VINCULACION).enqueue(u, p, c))
+                case InicioDesdeDispositivoNuevoEvent(usuario_id=u, dispositivo=d, ip=ip, momento=m):
+                    momento = m.isoformat()  # la cola guarda los argumentos en JSON
+                    transaction.on_commit(
+                        lambda u=u, d=d, ip=ip, momento=momento: import_string(DISPOSITIVO).enqueue(u, d, ip, momento)
+                    )
+                case SeguridadCambiadaEvent(usuario_id=u, cambio=c, detalle=detalle):
+                    transaction.on_commit(lambda u=u, c=c, d=detalle: import_string(SEGURIDAD).enqueue(u, c, d))
                 case _:
                     raise TypeError(f"Evento sin traducción: {evento!r}")
diff --git a/backend/usuarios/tasks.py b/backend/usuarios/tasks.py
--- a/backend/usuarios/tasks.py
+++ b/backend/usuarios/tasks.py
@@ -1,4 +1,6 @@
-# usuarios/tasks.py — la ruta de siempre de las tareas de django.tasks (módulo 88). Viven en infrastructure/tasks/;
+# usuarios/tasks.py — la ruta de siempre de las tareas de django.tasks (módulos 88, 91 y 92). Viven en infrastructure/tasks/;
 # la cola (django-tasks-db) las guarda por su ruta y el worker las busca aquí (core/infrastructure/tasks/ruta_estable.py).
+from usuarios.infrastructure.tasks.enviar_aviso_dispositivo_nuevo_task import enviar_aviso_dispositivo_nuevo
+from usuarios.infrastructure.tasks.enviar_aviso_seguridad_task import enviar_aviso_seguridad
 from usuarios.infrastructure.tasks.enviar_aviso_vinculacion_task import enviar_aviso_vinculacion
 from usuarios.infrastructure.tasks.enviar_email_completar_registro_task import enviar_email_completar_registro
@@ -7,4 +9,6 @@ from usuarios.infrastructure.tasks.enviar_email_recuperacion_task import enviar_
 
 __all__ = [
+    "enviar_aviso_dispositivo_nuevo",
+    "enviar_aviso_seguridad",
     "enviar_aviso_vinculacion",
     "enviar_email_completar_registro",
```

```python
# usuarios/infrastructure/tasks/enviar_aviso_dispositivo_nuevo_task.py — un email de la cuenta (django.tasks) (módulo 92)
from datetime import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.tasks import task
from django.utils import formats, timezone, translation
from django.utils.translation import gettext as _

from core.infrastructure.tasks.ruta_estable import ruta_estable


@task(queue_name="emails")
@ruta_estable("usuarios.tasks")  # la ruta que guarda la cola (ruta_estable.py)
def enviar_aviso_dispositivo_nuevo(usuario_id: int, dispositivo: str, ip: str, momento: str) -> None:
    """Módulo 92: alguien ha entrado en la cuenta desde un navegador en el que nunca había entrado."""
    usuario = get_user_model().objects.get(pk=usuario_id)
    with translation.override(usuario.idioma), timezone.override(usuario.zona_horaria):
        cuando = formats.date_format(timezone.localtime(datetime.fromisoformat(momento)), "DATETIME_FORMAT")
        send_mail(
            _("Nuevo inicio de sesión en tu cuenta de Gastos"),
            _(
                "Se ha entrado en tu cuenta desde un dispositivo nuevo: %(dispositivo)s (red %(ip)s), el %(cuando)s.\n\n"
                "Si has sido tú, no tienes que hacer nada. Si no, cierra esa sesión en %(enlace)s, cambia tu "
                "contraseña y activa la verificación en dos pasos."
            )
            % {
                "dispositivo": dispositivo,
                "ip": ip or "?",
                "cuando": cuando,
                "enlace": f"{settings.FRONTEND_URL}/sesiones",
            },
            None,
            [usuario.email],
        )
```

```python
# usuarios/infrastructure/tasks/enviar_aviso_seguridad_task.py — un email de la cuenta (django.tasks) (módulo 92)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.tasks import task
from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from core.infrastructure.tasks.ruta_estable import ruta_estable

AVISOS = {  # lazy: se traducen al usarse, en el idioma de cada usuario
    "mfa_activado": gettext_lazy("Has activado la verificación en dos pasos."),
    "mfa_desactivado": gettext_lazy("Has desactivado la verificación en dos pasos."),
    "contrasena_cambiada": gettext_lazy("Has cambiado la contraseña de tu cuenta."),
    "contrasena_establecida": gettext_lazy("Has puesto una contraseña a tu cuenta: desde ahora también puedes entrar con ella."),
    "proveedor_desvinculado": gettext_lazy("Has desvinculado tu cuenta de %(detalle)s: ya no puedes entrar con ella."),
    "passkey_registrada": gettext_lazy("Has añadido la passkey «%(detalle)s»."),
    "passkey_borrada": gettext_lazy("Has quitado la passkey «%(detalle)s»."),
    # Señales de que alguien lo está intentando, y la recuperación de la cuenta
    "fallos_segundo_factor": gettext_lazy(
        "Alguien ha fallado varias veces seguidas el segundo paso al entrar en tu cuenta: quien lo intenta ya tiene "
        "tu contraseña (o ha entrado con tu proveedor)."
    ),
    "segundo_factor_bloqueado": gettext_lazy(
        "Tras demasiados fallos seguidos, la verificación en dos pasos de tu cuenta está bloqueada. Para "
        "desbloquearla, recupera tu contraseña con «¿Has olvidado tu contraseña?» en la pantalla de entrar."
    ),
    "codigo_de_recuperacion_usado": gettext_lazy(
        "Se ha entrado en tu cuenta con un código de recuperación; te quedan %(detalle)s. Si has perdido el móvil, "
        "desactiva la verificación en dos pasos y vuelve a activarla en el nuevo nada más entrar: los 5 primeros "
        "minutos no se te pide confirmar quién eres."
    ),
    "sesion_reutilizada": gettext_lazy(
        "Hemos cerrado la sesión «%(detalle)s»: alguien ha usado un token suyo que ya no valía, y eso suele "
        "significar que se lo han copiado."
    ),
    "aplicacion_conectada": gettext_lazy(
        "Has dado acceso a tu cuenta a la aplicación «%(detalle)s». Las aplicaciones con acceso, y cómo retirárselo, "
        "están en %(aplicaciones)s."
    ),
    "contrasena_recuperada": gettext_lazy(
        "Se ha elegido una contraseña nueva con el enlace de recuperación y hemos cerrado todas las sesiones "
        "abiertas. Las aplicaciones a las que diste acceso lo conservan: si no reconoces alguna, retírasela en "
        "%(aplicaciones)s."
    ),
}


@task(queue_name="emails")
@ruta_estable("usuarios.tasks")  # la ruta que guarda la cola (ruta_estable.py)
def enviar_aviso_seguridad(usuario_id: int, cambio: str, detalle: str = "") -> None:
    """Módulo 92: un cambio en la forma de entrar (MFA, passkeys) o una señal de que alguien lo intenta, al email de
    la cuenta."""
    usuario = get_user_model().objects.get(pk=usuario_id)
    datos = {"detalle": detalle, "aplicaciones": f"{settings.FRONTEND_URL}/aplicaciones"}
    with translation.override(usuario.idioma):
        send_mail(
            _("Cambio de seguridad en tu cuenta de Gastos"),
            _("%(cambio)s\n\nSi no has sido tú, entra en %(enlace)s, cierra las demás sesiones y cambia tu contraseña.")
            % {"cambio": str(AVISOS[cambio]) % datos, "enlace": f"{settings.FRONTEND_URL}/seguridad"},
            None,
            [usuario.email],
        )
```

Cada cambio en las formas de entrar avisa, también los que vienen de antes de este módulo: cambiar la contraseña (35 y 88), ponerle una a una cuenta creada con un proveedor y desvincular un proveedor (91). Quien los hace con una sesión robada (un *access token* de un XSS, un portátil prestado) no debe pasar desapercibido. El *step-up* (92a §6) los protege; el email es lo que queda si alguien pasa también el *step-up*. Los tres *use cases* reciben el publicador (en el *container* y en el `Mundo` de los tests):

```diff
diff --git a/backend/usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py b/backend/usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py
--- a/backend/usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py
+++ b/backend/usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py
@@ -1,2 +1,3 @@
 # usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py (módulos 35 y 88)
+from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
@@ -8,2 +9,3 @@ from usuarios.application.ports.i_tokens import ITokens
 from usuarios.application.shared.contrasenas import exigir_politica
+from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
 from usuarios.domain.exceptions.contrasena_actual_incorrecta_exception import ContrasenaActualIncorrectaException
@@ -21,2 +23,3 @@ class CambiarContrasenaUseCase(ICambiarContrasenaUseCase):
         tokens: ITokens,
+        eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
@@ -24,3 +27,3 @@ class CambiarContrasenaUseCase(ICambiarContrasenaUseCase):
         self.cuentas, self.politica, self.sesiones, self.uow = cuentas, politica, sesiones, uow
-        self.tokens = tokens
+        self.tokens, self.eventos = tokens, eventos
 
@@ -32,2 +35,3 @@ class CambiarContrasenaUseCase(ICambiarContrasenaUseCase):
             self.cuentas.cambiar_contrasena(entrada.usuario_id, entrada.nueva)
+            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "contrasena_cambiada"))
             if not entrada.sid:
diff --git a/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py b/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
--- a/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
+++ b/backend/usuarios/application/desvincular_use_case/desvincular_use_case.py
@@ -1,2 +1,3 @@
 # usuarios/application/desvincular_use_case/desvincular_use_case.py — quitar un proveedor de MI cuenta (módulos 91 y 92)
+from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
@@ -4,2 +5,3 @@ from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import
 from usuarios.application.desvincular_use_case.i_desvincular_use_case import IDesvincularUseCase
+from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
@@ -17,2 +19,3 @@ class DesvincularUseCase(IDesvincularUseCase):
         passkeys: IPasskeyCommandRepository,
+        eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
@@ -20,2 +23,3 @@ class DesvincularUseCase(IDesvincularUseCase):
         self.identidades, self.cuentas, self.passkeys, self.uow = identidades, cuentas, passkeys, uow
+        self.eventos = eventos
 
@@ -33 +37,5 @@ class DesvincularUseCase(IDesvincularUseCase):
             self.identidades.desvincular(entrada.usuario_id, entrada.proveedor)
+            # Como cada cambio en las formas de entrar: un email, por si no ha sido su dueña (una sesión robada)
+            self.eventos.publicar(
+                SeguridadCambiadaEvent(entrada.usuario_id, "proveedor_desvinculado", entrada.proveedor.nombre)
+            )
diff --git a/backend/usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py b/backend/usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py
--- a/backend/usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py
+++ b/backend/usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py
@@ -1,2 +1,3 @@
 # usuarios/application/establecer_contrasena_use_case/establecer_contrasena_use_case.py (módulo 91)
+from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
@@ -12,2 +13,3 @@ from usuarios.application.ports.i_tokens import ITokens
 from usuarios.application.shared.contrasenas import exigir_politica
+from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
 from usuarios.domain.exceptions.ya_tiene_contrasena_exception import YaTieneContrasenaException
@@ -28,2 +30,3 @@ class EstablecerContrasenaUseCase(IEstablecerContrasenaUseCase):
         tokens: ITokens,
+        eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
@@ -31,2 +34,3 @@ class EstablecerContrasenaUseCase(IEstablecerContrasenaUseCase):
         self.cuentas, self.politica, self.sesiones, self.tokens, self.uow = cuentas, politica, sesiones, tokens, uow
+        self.eventos = eventos
 
@@ -38,2 +42,3 @@ class EstablecerContrasenaUseCase(IEstablecerContrasenaUseCase):
             self.cuentas.cambiar_contrasena(entrada.usuario_id, entrada.nueva)
+            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "contrasena_establecida"))  # otra forma
             if not entrada.sid:
```

### 14.7 WebAuthn: `infrastructure/mfa/webauthn_duo.py`

El *adapter* del *port* `IWebAuthn` con py_webauthn. Lo que comprueba la librería y lo que decide Gastos están en la cabecera del archivo; fíjate en `credential_current_sign_count` (sin él, la comprobación del contador no hace nada, 92a §3.3) y en que cualquier motivo de rechazo acaba en **una** excepción genérica, con el motivo en el *log*.

```python
# usuarios/infrastructure/mfa/webauthn_duo.py — IWebAuthn con la librería webauthn de Duo (módulo 92)
#
# Lo que comprueba la librería en cada respuesta: que el challenge es el que se dio, que el origen del navegador
# (clientDataJSON) es el de Gastos, que el hash del rp_id (authenticatorData) es el de Gastos, los flags (presencia
# y, si se exige, verificación del usuario), la firma con la clave pública guardada y que el signCount no retrocede
# (solo si se le da el que había: `credential_current_sign_count`). Lo que decide Gastos: el rp_id y el origen de cada
# entorno, qué exige en cada ceremonia y con qué contador compara.
import logging
from urllib.parse import urlsplit

from django.conf import settings
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.options_to_json_dict import options_to_json_dict
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.vo.credencial_nueva import CredencialNueva
from usuarios.domain.vo.firma_comprobada import FirmaComprobada
from usuarios.domain.vo.reto import Reto

logger = logging.getLogger(__name__)


TRANSPORTES = {t.value for t in AuthenticatorTransport}


def rp_id() -> str:
    """El dominio al que quedan atadas las passkeys: el host de la app (gastos.tudominio.com; en local, localhost).
    El navegador solo deja usar una passkey en ese dominio (o en sus subdominios): una web falsa no puede pedirla."""
    return settings.WEBAUTHN_RP_ID or urlsplit(settings.FRONTEND_URL).hostname


def origen() -> str:
    """El origen exacto desde el que se hacen las ceremonias: el de la SPA (Vercel reenvía /api a Django)."""
    partes = urlsplit(settings.FRONTEND_URL)
    return f"{partes.scheme}://{partes.netloc}"


def _descriptor(credencial_id: bytes, transportes=()) -> PublicKeyCredentialDescriptor:
    validos = [AuthenticatorTransport(t) for t in transportes if t in TRANSPORTES]
    return PublicKeyCredentialDescriptor(id=credencial_id, transports=validos or None)


class WebAuthnDuo(IWebAuthn):
    def opciones_de_registro(self, *, manija, cuenta, nombre, excluir):
        opciones = generate_registration_options(
            rp_id=rp_id(),
            rp_name="Gastos",
            user_id=manija,
            user_name=cuenta,
            user_display_name=nombre or cuenta,
            exclude_credentials=[_descriptor(c) for c in excluir],
            # Una passkey de verdad: la guarda el autenticador (discoverable: se entra sin escribir el email) y pide
            # huella, cara o PIN (sirve sola, sin contraseña). Sin attestation: Gastos no restringe marcas de
            # autenticador, y pedirla solo añade un aviso de privacidad al usuario
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
        )
        return Reto(options_to_json_dict(opciones), opciones.challenge)

    def comprobar_registro(self, respuesta, challenge):
        try:
            hecho = verify_registration_response(
                credential=respuesta, expected_challenge=challenge, expected_rp_id=rp_id(),
                expected_origin=origen(), require_user_verification=True,
            )  # fmt: skip
        except (WebAuthnException, KeyError, TypeError, ValueError) as error:
            logger.info("Registro de passkey rechazado: %s", error)  # el motivo, al log; a la persona, uno genérico
            raise PasskeyNoValidaException() from error
        transportes = tuple(t for t in (respuesta.get("response") or {}).get("transports") or [] if t in TRANSPORTES)
        return CredencialNueva(
            hecho.credential_id, hecho.credential_public_key, hecho.sign_count, hecho.credential_backed_up, transportes
        )

    def opciones_de_entrada(self, *, permitir, exigir_verificacion):
        opciones = generate_authentication_options(
            rp_id=rp_id(),
            allow_credentials=[_descriptor(p.credencial_id, p.transportes) for p in permitir],
            user_verification=(
                UserVerificationRequirement.REQUIRED if exigir_verificacion else UserVerificationRequirement.PREFERRED
            ),
        )
        return Reto(options_to_json_dict(opciones), opciones.challenge)

    def credencial(self, respuesta):
        try:
            credencial_id = base64url_to_bytes(respuesta["rawId"])
            manija = (respuesta.get("response") or {}).get("userHandle")
            return credencial_id, base64url_to_bytes(manija) if manija else None
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise PasskeyNoValidaException() from error

    def comprobar_entrada(self, respuesta, challenge, passkey, *, exigir_verificacion):
        try:
            hecho = verify_authentication_response(
                credential=respuesta, expected_challenge=challenge, expected_rp_id=rp_id(), expected_origin=origen(),
                credential_public_key=passkey.clave_publica,
                credential_current_sign_count=passkey.contador,  # con 0 siempre, la comprobación no haría nada
                require_user_verification=exigir_verificacion,
            )  # fmt: skip
        except (WebAuthnException, KeyError, TypeError, ValueError) as error:
            logger.info("Passkey rechazada: %s", error)
            raise PasskeyNoValidaException() from error
        return FirmaComprobada(hecho.new_sign_count, hecho.credential_backed_up)
```

- **`rp_id()` y `origen()`** salen de `FRONTEND_URL` (o de `WEBAUTHN_RP_ID`). Un solo ajuste por entorno, el mismo que ya decía dónde está la SPA.
- **`opciones_de_registro`**: `resident_key=REQUIRED` (una *passkey* de verdad, descubrible) y `user_verification=REQUIRED`; `exclude_credentials` con las que ya tiene; sin *attestation*.
- **`opciones_de_entrada`**: sin `allow_credentials` para entrar sin contraseña; con las de la cuenta (y sus transportes, para que el navegador sepa si buscar en el propio dispositivo, por USB o con el móvil) como segundo factor.
- **`credencial()`** solo extrae el `rawId` y el `userHandle`, sin comprobar nada: sirve para saber **qué** *passkey* buscar antes de verificar la firma con su clave pública.

---

## 15. La API y los ajustes

### 15.1 Los ajustes

`JWTConSesion` sustituye a la autenticación JWT de simplejwt en toda la API; un *middleware* nuevo para el *authorization server* (§16.3); dos límites nuevos; los ajustes del MFA, con sus valores por defecto; y la lista negra de simplejwt, fuera (`token_blacklist` de `INSTALLED_APPS` y `BLACKLIST_AFTER_ROTATION`): el *refresh* sigue rotando, y lo que decide si vale es la sesión (92a §7.2).

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -31,5 +31,4 @@ DJANGO_APPS = [
 TERCEROS = [
     "rest_framework",
-    "rest_framework_simplejwt.token_blacklist",
     "django_filters",
     "drf_spectacular",
@@ -63,4 +62,5 @@ MIDDLEWARE = [
     "django.middleware.csrf.CsrfViewMiddleware",
     "django.contrib.auth.middleware.AuthenticationMiddleware",
+    "oauth.infrastructure.web.middleware.sesion_vigente.SesionVigente",  # módulo 92: la sesión del authorization server, viva
     "django.contrib.messages.middleware.MessageMiddleware",
     "django.middleware.clickjacking.XFrameOptionsMiddleware",
@@ -183,5 +183,6 @@ TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend", "QUEUES": ["d
 REST_FRAMEWORK = {
     "DEFAULT_AUTHENTICATION_CLASSES": [
-        "rest_framework_simplejwt.authentication.JWTAuthentication",
+        # El JWT de simplejwt; desde el módulo 92, el access de una sesión cerrada se rechaza ya (no a los 10 min)
+        "usuarios.infrastructure.api.authentication.jwt_con_sesion.JWTConSesion",
         "rest_framework.authentication.SessionAuthentication",
     ],
@@ -206,4 +207,6 @@ REST_FRAMEWORK = {
         "subidas": "60/hour",
         "social": "20/min",  # módulo 91: empezar un inicio de sesión con un proveedor
+        "mfa": "10/min",  # módulo 92: el segundo factor y el step-up (además del bloqueo por cuenta)
+        "passkey": "20/min",  # módulo 92: entrar con una passkey (cada reto se guarda en Redis)
     },
     "EXCEPTION_HANDLER": "core.infrastructure.api.exceptions.manejador_errores.manejador_errores",
@@ -218,5 +221,7 @@ SIMPLE_JWT = {
     "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
     "ROTATE_REFRESH_TOKENS": True,
-    "BLACKLIST_AFTER_ROTATION": True,
+    # Módulo 92: el refresh rotado deja de valer porque su Sesion ya recuerda otro (refresh_jti), y uno reutilizado
+    # cierra la sesión: la lista negra de simplejwt (que guardaba cada refresh entero en la BD) ya no hace falta
+    "BLACKLIST_AFTER_ROTATION": False,
     "UPDATE_LAST_LOGIN": True,
     "ALGORITHM": "RS256",
@@ -347,4 +352,14 @@ SOCIAL_LOGIN = {
 SOCIAL_LOGIN_SEGUNDOS = 600  # lo que puede tardar la persona en el proveedor (la transacción y su cookie)
 
+# ── MFA, passkeys, step-up y sesiones (módulo 92) ──
+# Las claves (Fernet) que cifran los secretos TOTP en la base de datos: cifra la primera, descifran todas (rotación:
+# docs/runbook.md). `manage.py generar_clave_mfa`. Sin ellas no se puede activar el MFA.
+MFA_CLAVES = env.list("MFA_CLAVES", default=[])
+MFA_PENDIENTE_SEGUNDOS = 300  # entre la contraseña (o el proveedor) y el segundo factor
+REAUTENTICACION_SEGUNDOS = 300  # una acción sensible exige haberse autenticado hace menos de esto (step-up)
+# El rp_id de WebAuthn: por defecto, el host de FRONTEND_URL (las passkeys quedan atadas a ese dominio). El origen que
+# se comprueba en cada ceremonia es el de FRONTEND_URL
+WEBAUTHN_RP_ID = env("WEBAUTHN_RP_ID", default="")
+
 SPECTACULAR_SETTINGS = {
     "TITLE": "API Gastos",
```

Y la clave en el `.env` de ejemplo y en la plantilla de secretos (SOPS, módulo 86):

```diff
diff --git a/backend/.env.example b/backend/.env.example
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -3,4 +3,6 @@ DJANGO_SECRET_KEY=dev-no-usar-en-produccion
 # Módulo 85: la clave RSA de los JWT. uv run python manage.py generar_clave_jwt >> .env (la pública sale en pantalla)
 JWT_PRIVATE_KEY=
+# Módulo 92: la clave que cifra los secretos TOTP (en staging y producción, una propia: manage.py generar_clave_mfa)
+MFA_CLAVES=ZGV2LW5vLXVzYXItZW4tcHJvZHVjY2lvbi0wMTIzNDU=
 DATABASE_URL=postgres://gastos:gastos@localhost:5432/gastos
 IA_API_KEY=
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -18,4 +18,7 @@ OIDC_RSA_PRIVATE_KEY=
 OIDC_RSA_PRIVATE_KEYS_INACTIVE=
 
+# Módulo 92: la clave que cifra los secretos TOTP. uv run python manage.py generar_clave_mfa (rotarla: runbook)
+MFA_CLAVES=
+
 # Módulo 91: social login (los client_id, en infra/entornos/). La clave .p8 de Apple, en una línea con \n:
 #   python3 -c "import sys; print(open(sys.argv[1]).read().strip().replace(chr(10), chr(92) + 'n'))" AuthKey_XXXX.p8
```

### 15.2 Lo que `usuarios` ofrece a las demás apps: `api/authentication/`, `api/permissions/` y `api/sessions/`

Como la autenticación y los permisos de `oauth` en el módulo 90: la autenticación de las sesiones, el *step-up* y la sesión de las páginas del *authorization server*, para que `hogares`, `oauth` (y quien venga) los usen sin conocer el resto de `usuarios`. Un contrato de import-linter lo hace cumplir (§18).

```python
# usuarios/infrastructure/api/authentication/jwt_con_sesion.py — la autenticación JWT de las APIs (módulo 92)
#
# Es lo que esta app ofrece a las demás (como oauth/infrastructure/api/authentication/): la autenticación de las
# sesiones de la SPA (aquí), el step-up (api/permissions/autenticacion_reciente.py) y lo que las páginas del
# authorization server usan de las sesiones (api/sessions/).
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication

from usuarios.infrastructure.api.sessions.peticion import sesion_cerrada


class JWTConSesion(JWTAuthentication):
    """Un access token dura 10 minutos y no se consulta en la base de datos: si su sesión se cierra (desde «Sesiones»,
    al cambiar la contraseña), su sid queda unos minutos en la caché y aquí se rechaza. Una consulta a Redis, no a
    PostgreSQL, en cada petición."""

    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        if (sid := token.get("sid")) and sesion_cerrada(sid):
            raise exceptions.AuthenticationFailed("La sesión se ha cerrado.", code="sesion_cerrada")
        return token
```

```python
# usuarios/infrastructure/api/schema/esquema_jwt.py — OpenAPI de JWTConSesion (módulo 92). Se registra al importarlo
# (UsuariosConfig.ready)
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme

from usuarios.infrastructure.api.authentication.jwt_con_sesion import JWTConSesion


class EsquemaJWT(SimpleJWTScheme):
    """OpenAPI: el mismo esquema (jwtAuth) que el JWTAuthentication de simplejwt."""

    target_class = JWTConSesion
```

```python
# usuarios/infrastructure/api/permissions/reautenticacion_necesaria_exception.py — el reto del step-up (módulo 92)
from core.domain.exceptions.dominio_exception import DominioException


class ReautenticacionNecesariaException(DominioException):
    """401 con el reto del RFC 9470 (OAuth 2.0 Step Up Authentication Challenge): `insufficient_user_authentication` y
    `max_age`, la antigüedad máxima de la autenticación. La SPA lo reconoce, pide confirmar y repite la petición."""

    codigo = "reautenticacion_requerida"
    status = 401
    mensaje = "Por seguridad, confirma que eres tú para hacer esto."

    def __init__(self, segundos: int):
        super().__init__(max_age=segundos)
        self.cabeceras = {  # (en una cabecera, solo ASCII: la descripción para personas va en el cuerpo, en castellano)
            "WWW-Authenticate": (
                f'Bearer realm="api", error="insufficient_user_authentication", '
                f'error_description="A more recent authentication is required", max_age="{segundos}"'
            )
        }
```

```python
# usuarios/infrastructure/api/permissions/autenticacion_reciente.py — el step-up (RFC 9470) (módulo 92)
from django.conf import settings
from rest_framework.permissions import BasePermission

from usuarios.application.comprobar_autenticacion_reciente_use_case.dtos.comprobar_autenticacion_reciente_input_dto import (  # noqa: E501
    ComprobarAutenticacionRecienteInputDTO,
)
from usuarios.infrastructure import container
from usuarios.infrastructure.api.permissions.reautenticacion_necesaria_exception import (
    ReautenticacionNecesariaException,
)
from usuarios.infrastructure.api.sessions.peticion import sid_de


class AutenticacionReciente(BasePermission):
    """La sesión de esta petición se autenticó (al entrar o con un step-up) hace menos de REAUTENTICACION_SEGUNDOS.
    Con un token de una aplicación (OAuth) nunca: una acción sensible no se delega."""

    def has_permission(self, request, view):
        segundos = settings.REAUTENTICACION_SEGUNDOS
        entrada = ComprobarAutenticacionRecienteInputDTO(sid_de(request), segundos)
        if not container.comprobar_autenticacion_reciente().ejecutar(entrada):
            raise ReautenticacionNecesariaException(segundos)
        return True
```

```python
# usuarios/infrastructure/api/sessions/peticion.py — la sesión y el navegador de una petición (módulo 92)
#
#   sid_de                    el sid del access token de la petición
#   sesion_cerrada            si una sesión se ha cerrado (sus access tokens ya no valen)
#   contexto_de               desde dónde entra alguien (user agent, IP, la cookie `dispositivo`)
#   poner_cookie_dispositivo  la cookie que reconoce a este navegador la próxima vez
from django.core.cache import cache
from rest_framework.throttling import BaseThrottle
from rest_framework_simplejwt.tokens import Token

from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.domain.vo.contexto import Contexto
from usuarios.infrastructure.database.services.sesiones_orm import clave_cerrada

COOKIE_DISPOSITIVO = "dispositivo"


def sid_de(request) -> str | None:
    """El sid del access token de la petición (None con un token OAuth, sin token o con uno sin sesión)."""
    return request.auth.get("sid") if isinstance(request.auth, Token) else None


def sesion_cerrada(sid: str) -> bool:
    """Una consulta a Redis: cerrar una sesión deja su sid ahí lo que dura un access token (SesionesORM)."""
    return bool(cache.get(clave_cerrada(sid)))


def contexto_de(request) -> Contexto:
    return Contexto(
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
        ip=BaseThrottle().get_ident(request),  # la del navegador, detrás de Vercel y Caddy (NUM_PROXIES, módulo 86)
        dispositivo=request.COOKIES.get(COOKIE_DISPOSITIVO, "")[:100],
    )


def poner_cookie_dispositivo(respuesta, sesion: SesionAbiertaOutputDTO) -> None:
    """Una cookie por navegador, para reconocerlo la próxima vez (y avisar si es nuevo). No es una credencial: no
    abre nada. SameSite=None porque la vuelta de Apple es un POST de otro sitio (módulo 91 §5): con Lax llegaría sin
    ella y cada entrada con Apple parecería de un dispositivo nuevo."""
    respuesta.set_cookie(
        COOKIE_DISPOSITIVO, sesion.dispositivo, max_age=400 * 24 * 3600, path="/api/", httponly=True, secure=True,
        samesite="None",
    )  # fmt: skip
```

`secure=True` va fijo porque `SameSite=None` lo exige. Chrome y Firefox aceptan una *cookie* `Secure` en `http://localhost`; **Safari no**: en local con Safari cada *login* parece de un dispositivo nuevo y manda el email de aviso. En producción (HTTPS) no pasa.

```python
# usuarios/infrastructure/api/sessions/sesion_de_django.py — la sesión de Django de las páginas del authorization
# server, atada a su sesión de Gastos (módulo 92)
#
#   entrar_en_django          la sesión de Django de las páginas del authorization server, con su autenticación
#   salir_de_django           y al revés: cerrarla cierra también su sesión de Gastos
#   sesion_de_django_vigente  ¿sigue abierta su sesión de Gastos? (oauth/infrastructure/web/middleware/)
from django.contrib.auth import get_user_model, login, logout

from core.domain.exceptions.dominio_exception import DominioException
from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
from usuarios.application.obtener_autenticacion_use_case.dtos.obtener_autenticacion_input_dto import (
    ObtenerAutenticacionInputDTO,
)
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.infrastructure import container

SESION_DJANGO = "gastos_sesion"  # en la sesión de Django del authorization server: sid, amr, acr, auth_time
PENDIENTE_DJANGO = "gastos_mfa_pendiente"  # ídem: la clave del login pendiente (falta el segundo factor)
SEGUNDO_FACTOR_AUTORIZACION = "/api/oauth/segundo-factor/"  # la página del segundo paso en el authorization server


def entrar_en_django(request, sesion: SesionAbiertaOutputDTO, usuario_id: int) -> None:
    """La sesión de las páginas del authorization server (cookie solo para /api/oauth/), con lo que el ID token tiene
    que contar de esta autenticación: cuándo (auth_time) y cómo (amr, acr)."""
    login(request, get_user_model().objects.get(pk=usuario_id), backend="django.contrib.auth.backends.ModelBackend")
    request.session.pop(PENDIENTE_DJANGO, None)
    request.session[SESION_DJANGO] = datos_de_sesion(sesion)


def salir_de_django(request) -> None:
    """Salir del authorization server («¿No eres tú?», o volver a entrar con prompt=login o max_age): su sesión de
    Gastos se cierra también. Si no, seguiría «abierta» en «Sesiones» sin que nadie pudiera usarla."""
    if request.user.is_authenticated and (datos := request.session.get(SESION_DJANGO)):
        try:
            container.cerrar_sesion().ejecutar(CerrarSesionInputDTO(request.user.pk, datos["sid"]))
        except DominioException:  # ya cerrada (desde «Sesiones») o caducada
            pass
    logout(request)


def datos_de_sesion(sesion: SesionAbiertaOutputDTO) -> dict:
    return {
        "sid": sesion.sid,
        "amr": sesion.autenticacion.amr,
        "acr": sesion.autenticacion.acr,
        "auth_time": int(sesion.autenticacion.momento.timestamp()),
    }


def sesion_de_django_vigente(request) -> bool:
    """¿La sesión de Django del authorization server es de una sesión de Gastos abierta? Sin ella (una sesión de
    antes del módulo 92) o cerrada desde «Sesiones», no."""
    datos = request.session.get(SESION_DJANGO)
    return (
        bool(datos)
        and container.obtener_autenticacion().ejecutar(ObtenerAutenticacionInputDTO(datos["sid"])) is not None
    )
```

- **`JWTConSesion`**: la autenticación de simplejwt más una consulta a Redis. El *access* de una sesión cerrada se rechaza ya, no a los 10 minutos. Su esquema OpenAPI (`EsquemaJWT`, el mismo `jwtAuth` de siempre) lo registra `UsuariosConfig.ready()`.
- **`ReautenticacionNecesariaException`** lleva sus cabeceras; el manejador de errores (módulo 37) las pone en la respuesta, y en los 429 añade `Retry-After`:

```diff
diff --git a/backend/core/infrastructure/api/exceptions/manejador_errores.py b/backend/core/infrastructure/api/exceptions/manejador_errores.py
--- a/backend/core/infrastructure/api/exceptions/manejador_errores.py
+++ b/backend/core/infrastructure/api/exceptions/manejador_errores.py
@@ -1,3 +1,3 @@
-# core/infrastructure/api/exceptions/manejador_errores.py — los errores, en el formato de la API (módulos 38, 87 y 88)
+# core/infrastructure/api/exceptions/manejador_errores.py — los errores, en el formato de la API (módulos 38, 87, 88 y 92)
 import logging
 
@@ -76,5 +76,9 @@ def manejador_errores(exc, context):
             mensajes = getattr(exc, "mensajes", None) or [str(exc.mensaje)]  # varios motivos (una contraseña débil)
             return _problema(400, tipo, titulo, errors={exc.campo: mensajes})
-        return _problema(exc.status, exc.codigo, exc.mensaje, detail=exc.contexto or None)
+        # Módulo 92: algunos llevan sus cabeceras (el WWW-Authenticate del step-up) y un 429, su Retry-After
+        cabeceras = dict(getattr(exc, "cabeceras", None) or {})
+        if exc.status == 429 and "segundos" in exc.contexto:
+            cabeceras["Retry-After"] = str(exc.contexto["segundos"])
+        return _problema(exc.status, exc.codigo, exc.mensaje, detail=exc.contexto or None, headers=cabeceras or None)
 
     # 2. ValidationError de Django (validate_password, full_clean, validadores de modelo) → 400
```

- **`AutenticacionReciente`**: el permiso del *step-up*. Pregunta a `ComprobarAutenticacionRecienteUseCase` por la sesión del `sid` del *token*; sin `sid` (un *token* OAuth de una aplicación), nunca pasa.
- **`contexto_de`**: el *user agent*, la IP (la de `BaseThrottle().get_ident`, que respeta `NUM_PROXIES` detrás de Vercel y Caddy, módulo 86) y la *cookie* del dispositivo.
- **`entrar_en_django`** y **`sesion_de_django_vigente`** (`api/sessions/sesion_de_django.py`): la sesión de las páginas del *authorization server* lleva el `sid`, el `amr`, el `acr` y el `auth_time` de su sesión de Gastos (§16). **`salir_de_django`**, al revés: cerrarla cierra también su sesión de Gastos.

### 15.3 El *login*, el *refresh* y el *logout*

`responder()` (`views/responder.py`) traduce lo que devuelve `IniciarSesionUseCase` a una respuesta HTTP: la sesión (el *access* en el cuerpo, el *refresh* y el dispositivo en sus *cookies*) o el segundo paso (los factores en el cuerpo, la clave en la *cookie* `mfa`). La usan el *login*, el segundo paso y la *passkey*. El *refresh* lee el `jti` del que trae la *cookie* y deja que la sesión decida: rotar, solo un *access* (otra pestaña) o 401. El *logout* la cierra. La comprobación del `Origin` de las dos (`DesdeLaWeb`, módulos 35 y 86) se queda como está y va antes que todo esto. Las *views* del segundo paso y de la *passkey* (§15.4) también leen una *cookie* `Strict` y no la necesitan: desde otra página, con esas *cookies* solo se puede probar un código que esa página no conoce (con el límite `mfa`) o una firma de WebAuthn que el servidor rechaza, porque lleva el origen de la página que la pidió.

```python
# usuarios/infrastructure/api/v1/views/cookie_mfa.py — la cookie del login a medias (módulo 92)
from django.conf import settings

COOKIE_MFA = "mfa"  # el login a medias (falta el segundo factor). Solo viaja a /api/v1/auth/


def poner_cookie_mfa(response, clave: str):
    """La clave del login pendiente: HttpOnly (JavaScript no la lee), Strict y con el path de la autenticación, como
    la del refresh. Nunca en el cuerpo ni en una URL: en la vuelta de un proveedor, la URL acaba en el historial."""
    cfg = settings.JWT_REFRESH_COOKIE
    response.set_cookie(
        COOKIE_MFA, clave, max_age=settings.MFA_PENDIENTE_SEGUNDOS, path=cfg["path"], httponly=True,
        secure=cfg["secure"], samesite="Strict",
    )  # fmt: skip


def borrar_cookie_mfa(response):
    response.delete_cookie(COOKIE_MFA, path=settings.JWT_REFRESH_COOKIE["path"], samesite="Strict")
```

```python
# usuarios/infrastructure/api/v1/views/responder.py — la respuesta de un inicio de sesión de la SPA (módulo 92)
from rest_framework.response import Response

from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.infrastructure.api.sessions.peticion import poner_cookie_dispositivo
from usuarios.infrastructure.api.v1.views.cookie_mfa import borrar_cookie_mfa, poner_cookie_mfa
from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh


def responder(resultado: SesionAbiertaOutputDTO | SegundoFactorPendienteOutputDTO) -> Response:
    """Lo que devuelve un inicio de sesión de la SPA (contraseña, segundo factor, passkey): la sesión o el segundo paso."""
    if isinstance(resultado, SegundoFactorPendienteOutputDTO):
        respuesta = Response({"segundo_factor": resultado.factores})
        poner_cookie_mfa(respuesta, resultado.clave)
        return respuesta
    respuesta = Response({"access": resultado.tokens.access})
    poner_cookie_refresh(respuesta, resultado.tokens.refresh)
    poner_cookie_dispositivo(respuesta, resultado)
    borrar_cookie_mfa(respuesta)
    return respuesta
```

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/login_view.py b/backend/usuarios/infrastructure/api/v1/views/login_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/login_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/login_view.py
@@ -1,9 +1,10 @@
-# usuarios/infrastructure/api/v1/views/login_view.py — adapter de entrada HTTP (simplejwt) (módulos 35, 88 y 91)
-from rest_framework.response import Response
+# usuarios/infrastructure/api/v1/views/login_view.py — adapter de entrada HTTP (simplejwt) (módulos 35, 88, 91 y 92)
 from rest_framework_simplejwt.serializers import TokenObtainSerializer
 
 from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.domain.enums.factor import Factor
 from usuarios.infrastructure import container
-from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
+from usuarios.infrastructure.api.sessions.peticion import contexto_de
+from usuarios.infrastructure.api.v1.views.responder import responder
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
 
@@ -16,7 +17,6 @@ class LoginView(VistaPublicaAuth):
         credenciales = TokenObtainSerializer(data=request.data, context={"request": request})
         credenciales.is_valid(raise_exception=True)
-        # 2. La sesión: el mismo sitio que tras un proveedor (vuelta_social_view.py), IniciarSesionUseCase
-        sesion = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(credenciales.user.pk))
-        response = Response({"access": sesion.access})
-        poner_cookie_refresh(response, sesion.refresh)
-        return response
+        # 2. La sesión (o el segundo paso): el mismo sitio que tras un proveedor (vuelta_social_view.py),
+        #    IniciarSesionUseCase
+        entrada = IniciarSesionInputDTO(credenciales.user.pk, Factor.CONTRASENA, contexto=contexto_de(request))
+        return responder(container.iniciar_sesion().ejecutar(entrada))
diff --git a/backend/usuarios/infrastructure/api/v1/views/logout_view.py b/backend/usuarios/infrastructure/api/v1/views/logout_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/logout_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/logout_view.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/api/v1/views/logout_view.py — adapter de entrada HTTP (simplejwt) (módulos 35 y 88)
+# usuarios/infrastructure/api/v1/views/logout_view.py — adapter de entrada HTTP (simplejwt) (módulos 35, 88 y 92)
 from django.conf import settings
 from rest_framework import status
@@ -7,4 +7,7 @@ from rest_framework_simplejwt.exceptions import TokenError
 from rest_framework_simplejwt.tokens import RefreshToken
 
+from core.domain.exceptions.dominio_exception import DominioException
+from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
+from usuarios.infrastructure import container
 from usuarios.infrastructure.api.permissions.desde_la_web import DesdeLaWeb
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
@@ -18,7 +21,9 @@ class LogoutView(VistaPublicaAuth):
         if refresh := request.COOKIES.get(cfg["key"]):
             try:
-                RefreshToken(refresh).blacklist()
-            except TokenError:
-                pass  # ya caducado o inválido: da igual
+                token = RefreshToken(refresh)
+                entrada = CerrarSesionInputDTO(token["user_id"], token.get("sid", ""))
+                container.cerrar_sesion().ejecutar(entrada)  # su refresh ya no renueva
+            except (TokenError, DominioException, KeyError):
+                pass  # ya caducado, inválido o cerrado: da igual
         response = Response(status=status.HTTP_204_NO_CONTENT)
         response.delete_cookie(cfg["key"], path=cfg["path"], samesite=cfg["samesite"])
diff --git a/backend/usuarios/infrastructure/api/v1/views/refresh_view.py b/backend/usuarios/infrastructure/api/v1/views/refresh_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/refresh_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/refresh_view.py
@@ -1,5 +1,4 @@
-# usuarios/infrastructure/api/v1/views/refresh_view.py — adapter de entrada HTTP (simplejwt) (módulos 35 y 88)
+# usuarios/infrastructure/api/v1/views/refresh_view.py — adapter de entrada HTTP (simplejwt) (módulos 35, 88 y 92)
 from django.conf import settings
-from django.db import transaction
 from rest_framework import status
 from rest_framework.permissions import AllowAny
@@ -7,23 +6,14 @@ from rest_framework.response import Response
 from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
 from rest_framework_simplejwt.serializers import TokenRefreshSerializer
-from rest_framework_simplejwt.settings import api_settings
-from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
 from rest_framework_simplejwt.tokens import RefreshToken
 
+from usuarios.application.renovar_sesion_use_case.dtos.renovar_sesion_input_dto import RenovarSesionInputDTO
+from usuarios.infrastructure import container
 from usuarios.infrastructure.api.permissions.desde_la_web import DesdeLaWeb
+from usuarios.infrastructure.api.sessions.peticion import contexto_de
 from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
 from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth
 
 
-def _bloquear(refresh: str) -> None:
-    """SELECT … FOR UPDATE del token en la tabla de emitidos; el serializer lo valida después."""
-    # Primero se verifica (firma y caducidad: un token inventado → TokenError → 401): ni una consulta con datos
-    # sin firmar (un jti con un byte nulo sería un 500 de PostgreSQL). La lista negra la vuelve a mirar el
-    # serializer, ya con la fila bloqueada. Con .get(): un token sin jti no tiene fila que bloquear
-    jti = RefreshToken(refresh).get(api_settings.JTI_CLAIM)
-    if jti:
-        list(OutstandingToken.objects.select_for_update().filter(jti=jti))
-
-
 class RefreshView(VistaPublicaAuth):
     permission_classes = [AllowAny, DesdeLaWeb]  # la cookie viaja también desde otro subdominio (módulo 86)
@@ -35,12 +25,17 @@ class RefreshView(VistaPublicaAuth):
         serializer = TokenRefreshSerializer(data={"refresh": refresh})
         try:
-            # Rotación atómica: dos requests con la misma cookie (dos pestañas, un robo) se ponen en fila
-            # con el bloqueo, y la segunda ya ve el token en la lista negra → 401. Sin él, las dos rotan
-            with transaction.atomic():
-                _bloquear(refresh)
-                serializer.is_valid(raise_exception=True)
+            presentado = RefreshToken(refresh)  # firma, caducidad y tipo
+            serializer.is_valid(raise_exception=True)
+            nuevo = RefreshToken(serializer.validated_data["refresh"])  # el rotado: el mismo sid, otro jti
         except TokenError as exc:
             raise InvalidToken(exc.args[0]) from exc
+        # Módulo 92: la sesión decide. Cerrada (desde otro dispositivo, al cambiar la contraseña) o con un refresh
+        # que ya no es el vigente (reutilizado: la cierra) → SesionCerradaException, 401
+        entrada = RenovarSesionInputDTO(
+            presentado.get("sid", ""), presentado["jti"], nuevo["jti"], contexto_de(request)
+        )
+        rotar = container.renovar_sesion().ejecutar(entrada)
         response = Response({"access": serializer.validated_data["access"]})
-        poner_cookie_refresh(response, serializer.validated_data["refresh"])  # rotación
+        if rotar:  # (si no, otra pestaña acaba de rotarlo: su cookie ya trae el nuevo)
+            poner_cookie_refresh(response, serializer.validated_data["refresh"])
         return response
```

### 15.4 El segundo paso, las *passkeys*, el *step-up* y las sesiones

Una vista por archivo en `api/v1/views/`, como todas:

```python
# usuarios/infrastructure/api/v1/views/con_step_up.py — la base de las acciones sensibles (módulo 92)
from rest_framework import permissions
from rest_framework.views import APIView

from usuarios.infrastructure.api.permissions.autenticacion_reciente import AutenticacionReciente


class ConStepUp(APIView):
    """Una acción sensible: con la sesión de la SPA y una autenticación reciente (si no: 401 y el reto del RFC 9470)."""

    permission_classes = [permissions.IsAuthenticated, AutenticacionReciente]
```

```python
# usuarios/infrastructure/api/v1/views/segundo_factor_view.py — el segundo paso del login (módulo 92)
from rest_framework.response import Response

from usuarios.application.completar_segundo_factor_use_case.dtos.completar_segundo_factor_input_dto import (
    CompletarSegundoFactorInputDTO,
)
from usuarios.application.obtener_factores_use_case.dtos.obtener_factores_input_dto import ObtenerFactoresInputDTO
from usuarios.application.obtener_login_pendiente_use_case.dtos.obtener_login_pendiente_input_dto import (
    ObtenerLoginPendienteInputDTO,
)
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import contexto_de
from usuarios.infrastructure.api.v1.serializers.segundo_factor_serializer import SegundoFactorSerializer
from usuarios.infrastructure.api.v1.views.cookie_mfa import COOKIE_MFA
from usuarios.infrastructure.api.v1.views.responder import responder
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class SegundoFactorView(VistaPublicaAuth):
    """GET: con qué se puede completar (la pantalla de la SPA tras volver de un proveedor). POST: completarlo."""

    throttle_scope = "mfa"

    def _clave(self, request):
        return request.COOKIES.get(COOKIE_MFA)

    def get(self, request, **kwargs):
        pendiente = container.obtener_login_pendiente().ejecutar(
            ObtenerLoginPendienteInputDTO(self._clave(request), Canal.SPA)
        )
        factores = container.obtener_factores().ejecutar(ObtenerFactoresInputDTO(pendiente.usuario_id))
        return Response({"factores": factores.segundos})

    def post(self, request, **kwargs):
        datos = SegundoFactorSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        entrada = CompletarSegundoFactorInputDTO(
            self._clave(request), Canal.SPA, Factor(datos.validated_data["factor"]),
            datos.validated_data.get("codigo", ""), datos.validated_data.get("respuesta"), contexto_de(request),
        )  # fmt: skip
        sesion, _ = container.completar_segundo_factor().ejecutar(entrada)
        return responder(sesion)
```

```python
# usuarios/infrastructure/api/v1/views/reto_segundo_factor_view.py — una passkey como segundo factor (módulo 92)
from rest_framework.response import Response

from usuarios.application.obtener_login_pendiente_use_case.dtos.obtener_login_pendiente_input_dto import (
    ObtenerLoginPendienteInputDTO,
)
from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.domain.enums.canal import Canal
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.cookie_mfa import COOKIE_MFA
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class RetoSegundoFactorView(VistaPublicaAuth):
    """Las opciones de WebAuthn para usar una passkey como segundo factor: solo las de esa cuenta."""

    throttle_scope = "mfa"

    def post(self, request, **kwargs):
        clave = request.COOKIES.get(COOKIE_MFA)
        pendiente = container.obtener_login_pendiente().ejecutar(ObtenerLoginPendienteInputDTO(clave, Canal.SPA))
        return Response(container.pedir_reto().ejecutar(PedirRetoInputDTO(f"segundo:{clave}", pendiente.usuario_id)))
```

```python
# usuarios/infrastructure/api/v1/views/cookie_reto.py — la cookie del reto de "entrar con passkey" (módulo 92)
COOKIE_RETO = "webauthn"  # el reto de "entrar con passkey" de este navegador (aún no se sabe quién es)
RUTA_RETO = "/api/v1/auth/passkey/"
```

```python
# usuarios/infrastructure/api/v1/views/reto_passkey_view.py — entrar con una passkey, sin contraseña: el reto (módulo 92)
import secrets

from django.conf import settings
from rest_framework.response import Response

from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.cookie_reto import COOKIE_RETO, RUTA_RETO
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class RetoPasskeyView(VistaPublicaAuth):
    throttle_scope = "passkey"

    def post(self, request, **kwargs):
        clave = secrets.token_urlsafe(32)
        respuesta = Response(container.pedir_reto().ejecutar(PedirRetoInputDTO(f"entrar:{clave}")))
        respuesta.set_cookie(
            COOKIE_RETO, clave, max_age=300, path=RUTA_RETO, httponly=True,
            secure=settings.JWT_REFRESH_COOKIE["secure"], samesite="Strict",
        )  # fmt: skip
        return respuesta
```

```python
# usuarios/infrastructure/api/v1/views/entrar_con_passkey_view.py — entrar con una passkey, sin contraseña (módulo 92)
from usuarios.application.entrar_con_passkey_use_case.dtos.entrar_con_passkey_input_dto import (
    EntrarConPasskeyInputDTO,
)
from usuarios.domain.enums.canal import Canal
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import contexto_de
from usuarios.infrastructure.api.v1.views.cookie_reto import COOKIE_RETO, RUTA_RETO
from usuarios.infrastructure.api.v1.views.responder import responder
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class EntrarConPasskeyView(VistaPublicaAuth):
    throttle_scope = "passkey"

    def post(self, request, **kwargs):
        entrada = EntrarConPasskeyInputDTO(
            request.COOKIES.get(COOKIE_RETO), request.data.get("respuesta") or {}, Canal.SPA, contexto_de(request)
        )
        respuesta = responder(container.entrar_con_passkey().ejecutar(entrada))
        respuesta.delete_cookie(COOKIE_RETO, path=RUTA_RETO, samesite="Strict")
        return respuesta
```

```python
# usuarios/infrastructure/api/v1/views/seguridad_view.py — «Seguridad»: verificación en dos pasos y passkeys (módulo 92)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.obtener_seguridad_use_case.dtos.obtener_seguridad_input_dto import ObtenerSeguridadInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.serializers.seguridad_serializer import SeguridadSerializer


class SeguridadView(APIView):
    def get(self, request, **kwargs):
        seguridad = container.obtener_seguridad().ejecutar(ObtenerSeguridadInputDTO(request.user.pk))
        return Response(SeguridadSerializer(seguridad).data)
```

```python
# usuarios/infrastructure/api/v1/views/totp_view.py — activar (empezar) y desactivar el TOTP (módulo 92)
from rest_framework.response import Response

from usuarios.application.desactivar_mfa_use_case.dtos.desactivar_mfa_input_dto import DesactivarMfaInputDTO
from usuarios.application.empezar_totp_use_case.dtos.empezar_totp_input_dto import EmpezarTotpInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class TotpView(ConStepUp):
    def post(self, request, **kwargs):
        """Un secreto nuevo (sin activar todavía) con su QR."""
        alta = container.empezar_totp().ejecutar(EmpezarTotpInputDTO(request.user.pk, request.user.email))
        return Response({"secreto": alta.secreto, "uri": alta.uri, "qr": alta.qr})

    def delete(self, request, **kwargs):
        container.desactivar_mfa().ejecutar(DesactivarMfaInputDTO(request.user.pk))
        return Response(status=204)
```

```python
# usuarios/infrastructure/api/v1/views/confirmar_totp_view.py — el primer código bueno activa el MFA (módulo 92)
from rest_framework.response import Response

from usuarios.application.confirmar_totp_use_case.dtos.confirmar_totp_input_dto import ConfirmarTotpInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class ConfirmarTotpView(ConStepUp):
    def post(self, request, **kwargs):
        entrada = ConfirmarTotpInputDTO(request.user.pk, str(request.data.get("codigo", "")))
        codigos = container.confirmar_totp().ejecutar(entrada)
        return Response({"codigos": codigos})  # la única vez que se ven: se guardan con hash
```

```python
# usuarios/infrastructure/api/v1/views/reto_registro_passkey_view.py — las opciones para crear una passkey (módulo 92)
from rest_framework.response import Response

from usuarios.application.empezar_registro_passkey_use_case.dtos.empezar_registro_passkey_input_dto import (
    EmpezarRegistroPasskeyInputDTO,
)
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import sid_de
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class RetoRegistroPasskeyView(ConStepUp):
    def post(self, request, **kwargs):
        usuario = request.user
        entrada = EmpezarRegistroPasskeyInputDTO(
            usuario.pk, usuario.email, usuario.get_full_name(), sid=sid_de(request)
        )
        return Response(container.empezar_registro_passkey().ejecutar(entrada))
```

```python
# usuarios/infrastructure/api/v1/views/passkeys_view.py — registrar una passkey (módulo 92)
from rest_framework.response import Response

from usuarios.application.registrar_passkey_use_case.dtos.registrar_passkey_input_dto import RegistrarPasskeyInputDTO
from usuarios.domain.services.dispositivos import describir_dispositivo
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import contexto_de, sid_de
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class PasskeysView(ConStepUp):
    def post(self, request, **kwargs):
        nombre = request.data.get("nombre") or f"Passkey de {describir_dispositivo(contexto_de(request).user_agent)}"
        respuesta = request.data.get("respuesta") or {}
        entrada = RegistrarPasskeyInputDTO(request.user.pk, str(nombre), respuesta, sid=sid_de(request))
        return Response({"id": container.registrar_passkey().ejecutar(entrada)}, status=201)
```

```python
# usuarios/infrastructure/api/v1/views/passkey_view.py — quitar una passkey (módulo 92)
from rest_framework.response import Response

from usuarios.application.borrar_passkey_use_case.dtos.borrar_passkey_input_dto import BorrarPasskeyInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class PasskeyView(ConStepUp):
    def delete(self, request, passkey_id, **kwargs):
        container.borrar_passkey().ejecutar(BorrarPasskeyInputDTO(request.user.pk, passkey_id))
        return Response(status=204)
```

```python
# usuarios/infrastructure/api/v1/views/reautenticar_view.py — el step-up: volver a demostrar quién eres (módulo 92)
from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.obtener_acceso_use_case.dtos.obtener_acceso_input_dto import ObtenerAccesoInputDTO
from usuarios.application.obtener_factores_use_case.dtos.obtener_factores_input_dto import ObtenerFactoresInputDTO
from usuarios.application.reautenticar_use_case.dtos.reautenticar_input_dto import ReautenticarInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import sid_de
from usuarios.infrastructure.api.v1.serializers.segundo_factor_serializer import SegundoFactorSerializer


class ReautenticarView(APIView):
    """GET: con qué puede confirmar esta sesión. POST: confirmarlo (la sesión vuelve a ser "reciente")."""

    throttle_scope = "mfa"

    def get(self, request, **kwargs):
        factores = container.obtener_factores().ejecutar(ObtenerFactoresInputDTO(request.user.pk))
        admitidos = ["totp", "passkey"] if factores.totp else ["contrasena", "passkey"]
        disponibles = [f for f in factores.lista if f in admitidos]
        acceso = container.obtener_acceso().ejecutar(ObtenerAccesoInputDTO(request.user.pk))
        proveedores = [i.proveedor for i in acceso.identidades]
        return Response(
            {"factores": disponibles, "proveedores": proveedores, "max_age": settings.REAUTENTICACION_SEGUNDOS}
        )

    def post(self, request, **kwargs):
        datos = SegundoFactorSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        entrada = ReautenticarInputDTO(
            request.user.pk, sid_de(request) or "", Factor(datos.validated_data["factor"]),
            datos.validated_data.get("codigo", ""), datos.validated_data.get("respuesta"),
        )  # fmt: skip
        container.reautenticar().ejecutar(entrada)
        return Response(status=204)
```

```python
# usuarios/infrastructure/api/v1/views/reto_reautenticar_view.py — una passkey para el step-up (módulo 92)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.domain.services.ambitos_de_reto import ambito_reautenticar
from usuarios.infrastructure.api.sessions.peticion import sid_de
from usuarios.infrastructure import container


class RetoReautenticarView(APIView):
    throttle_scope = "mfa"

    def post(self, request, **kwargs):
        usuario_id = request.user.pk
        entrada = PedirRetoInputDTO(ambito_reautenticar(usuario_id, sid_de(request)), usuario_id)
        return Response(container.pedir_reto().ejecutar(entrada))
```

```python
# usuarios/infrastructure/api/v1/views/sesiones_view.py — las sesiones abiertas de mi cuenta (módulo 92)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.listar_sesiones_use_case.dtos.listar_sesiones_input_dto import ListarSesionesInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import sid_de
from usuarios.infrastructure.api.v1.serializers.sesion_activa_serializer import SesionActivaSerializer


class SesionesView(APIView):
    def get(self, request, **kwargs):
        sesiones = container.listar_sesiones().ejecutar(ListarSesionesInputDTO(request.user.pk, sid_de(request)))
        return Response(SesionActivaSerializer(sesiones, many=True).data)
```

```python
# usuarios/infrastructure/api/v1/views/sesion_view.py — cerrar una sesión (módulo 92)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
from usuarios.infrastructure import container


class SesionView(APIView):
    def delete(self, request, sid, **kwargs):
        container.cerrar_sesion().ejecutar(CerrarSesionInputDTO(request.user.pk, str(sid)))
        return Response(status=204)
```

```python
# usuarios/infrastructure/api/v1/views/cerrar_las_demas_view.py — cerrar todas las sesiones menos esta (módulo 92)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.cerrar_las_demas_use_case.dtos.cerrar_las_demas_input_dto import CerrarLasDemasInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import sid_de


class CerrarLasDemasView(APIView):
    def post(self, request, **kwargs):
        cerradas = container.cerrar_las_demas().ejecutar(CerrarLasDemasInputDTO(request.user.pk, sid_de(request) or ""))
        return Response({"cerradas": cerradas})
```

- **`ConStepUp`**: la base de las acciones sensibles, `IsAuthenticated` más `AutenticacionReciente`.
- **`RetoRegistroPasskeyView`, `PasskeysView` y `RetoReautenticarView`** pasan el `sid` del *access token* (`sid_de`): el reto es de esta sesión (92a §13.3), y dos pestañas o dos dispositivos de la misma cuenta no se lo pisan.
- **`SegundoFactorView`** (`/auth/mfa/`) es una vista pública (sin JWT: todavía no hay sesión) con la clave en la *cookie*; GET dice con qué se puede completar (la pantalla que se abre tras volver de un proveedor), POST lo completa.
- **`RetoPasskeyView`** deja el ámbito del reto en una *cookie* `webauthn` (`HttpOnly`, `Strict`, solo para `/api/v1/auth/passkey/`): el reto queda atado a **este navegador** aunque todavía no se sepa quién es.
- **`SeguridadView`** (GET) no es una acción sensible: enseñar si hay MFA o qué *passkeys* hay no cambia nada. Activar, confirmar, registrar y borrar, sí.
- **`ReautenticarView`** (GET) dice con qué se puede confirmar **esta** cuenta: el diálogo de la SPA se pinta con eso.

Las rutas (los *serializers* y la documentación de OpenAPI de estas vistas están en `serializers/` y `esquema.py`, sin nada nuevo que contar):

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/urls.py b/backend/usuarios/infrastructure/api/v1/urls.py
--- a/backend/usuarios/infrastructure/api/v1/urls.py
+++ b/backend/usuarios/infrastructure/api/v1/urls.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/api/v1/urls.py — las rutas de las cuentas: la app es dueña de sus endpoints (módulos 35, 88 y 91)
+# usuarios/infrastructure/api/v1/urls.py — las rutas de las cuentas: la app es dueña de sus endpoints (módulos 35, 88, 91 y 92)
 from django.urls import path
 
@@ -5,6 +5,9 @@ from usuarios.infrastructure.api.v1 import esquema  # noqa: F401  (registra la d
 from usuarios.infrastructure.api.v1.views.acceso_view import AccesoView
 from usuarios.infrastructure.api.v1.views.cambiar_password_view import CambiarPasswordView
+from usuarios.infrastructure.api.v1.views.cerrar_las_demas_view import CerrarLasDemasView
 from usuarios.infrastructure.api.v1.views.completar_registro_view import CompletarRegistroView
 from usuarios.infrastructure.api.v1.views.confirmar_recuperacion_view import ConfirmarRecuperacionView
+from usuarios.infrastructure.api.v1.views.confirmar_totp_view import ConfirmarTotpView
+from usuarios.infrastructure.api.v1.views.entrar_con_passkey_view import EntrarConPasskeyView
 from usuarios.infrastructure.api.v1.views.entrar_social_view import EntrarSocialView
 from usuarios.infrastructure.api.v1.views.establecer_password_view import EstablecerPasswordView
@@ -12,9 +15,21 @@ from usuarios.infrastructure.api.v1.views.jwks_view import JwksView
 from usuarios.infrastructure.api.v1.views.login_view import LoginView
 from usuarios.infrastructure.api.v1.views.logout_view import LogoutView
+from usuarios.infrastructure.api.v1.views.passkey_view import PasskeyView
+from usuarios.infrastructure.api.v1.views.passkeys_view import PasskeysView
 from usuarios.infrastructure.api.v1.views.proveedores_sociales_view import ProveedoresSocialesView
 from usuarios.infrastructure.api.v1.views.quitar_proveedor_view import QuitarProveedorView
+from usuarios.infrastructure.api.v1.views.reautenticar_view import ReautenticarView
 from usuarios.infrastructure.api.v1.views.refresh_view import RefreshView
 from usuarios.infrastructure.api.v1.views.registro_view import RegistroView
+from usuarios.infrastructure.api.v1.views.reto_passkey_view import RetoPasskeyView
+from usuarios.infrastructure.api.v1.views.reto_reautenticar_view import RetoReautenticarView
+from usuarios.infrastructure.api.v1.views.reto_registro_passkey_view import RetoRegistroPasskeyView
+from usuarios.infrastructure.api.v1.views.reto_segundo_factor_view import RetoSegundoFactorView
+from usuarios.infrastructure.api.v1.views.segundo_factor_view import SegundoFactorView
+from usuarios.infrastructure.api.v1.views.seguridad_view import SeguridadView
+from usuarios.infrastructure.api.v1.views.sesion_view import SesionView
+from usuarios.infrastructure.api.v1.views.sesiones_view import SesionesView
 from usuarios.infrastructure.api.v1.views.solicitar_recuperacion_view import SolicitarRecuperacionView
+from usuarios.infrastructure.api.v1.views.totp_view import TotpView
 from usuarios.infrastructure.api.v1.views.vincular_social_view import VincularSocialView
 from usuarios.infrastructure.api.v1.views.vuelta_social_view import VueltaSocialView
@@ -40,3 +55,19 @@ urlpatterns = [
     path("acceso/<str:proveedor>/", QuitarProveedorView.as_view(), name="auth-acceso-proveedor"),
     path("establecer-password/", EstablecerPasswordView.as_view(), name="auth-establecer-password"),
+    # Módulo 92: el segundo paso del login, entrar con una passkey, «Seguridad», el step-up y las sesiones
+    path("mfa/", SegundoFactorView.as_view(), name="auth-mfa"),
+    path("mfa/reto/", RetoSegundoFactorView.as_view(), name="auth-mfa-reto"),
+    path("passkey/reto/", RetoPasskeyView.as_view(), name="auth-passkey-reto"),
+    path("passkey/", EntrarConPasskeyView.as_view(), name="auth-passkey"),
+    path("seguridad/", SeguridadView.as_view(), name="auth-seguridad"),
+    path("seguridad/totp/", TotpView.as_view(), name="auth-totp"),
+    path("seguridad/totp/confirmar/", ConfirmarTotpView.as_view(), name="auth-totp-confirmar"),
+    path("seguridad/passkeys/reto/", RetoRegistroPasskeyView.as_view(), name="auth-passkeys-reto"),
+    path("seguridad/passkeys/", PasskeysView.as_view(), name="auth-passkeys"),
+    path("seguridad/passkeys/<int:passkey_id>/", PasskeyView.as_view(), name="auth-passkey-borrar"),
+    path("reautenticar/", ReautenticarView.as_view(), name="auth-reautenticar"),
+    path("reautenticar/reto/", RetoReautenticarView.as_view(), name="auth-reautenticar-reto"),
+    path("sesiones/", SesionesView.as_view(), name="auth-sesiones"),
+    path("sesiones/cerrar-las-demas/", CerrarLasDemasView.as_view(), name="auth-sesiones-demas"),
+    path("sesiones/<uuid:sid>/", SesionView.as_view(), name="auth-sesion"),
 ]
```

### 15.5 El *social login*, la contraseña y el hogar, con *step-up*

La vuelta de un proveedor pasa por `IniciarSesionInputDTO` con `Factor.PROVEEDOR` y sabe qué hacer con un `SegundoFactorPendienteOutputDTO`: en la SPA, la *cookie* `mfa` y a `/login/segundo-factor`; en el *authorization server*, la sesión de Django y a su página del segundo paso. Vincular, desvincular y establecer la contraseña son acciones sensibles (lo que cambia en `con_tokens_nuevos` y su `sid_de`, más abajo, con cambiar la contraseña).

> 💡 La rama `Proposito.AUTORIZAR` de `VueltaSocialView` (entrar con un proveedor en el *authorization server*) es del ejercicio 3 del 91: si no lo hiciste, no la tienes y te saltas ese trozo del *diff*.

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/establecer_password_view.py b/backend/usuarios/infrastructure/api/v1/views/establecer_password_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/establecer_password_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/establecer_password_view.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/api/v1/views/establecer_password_view.py — poner contraseña a una cuenta sin ella (módulo 91)
+# usuarios/infrastructure/api/v1/views/establecer_password_view.py — poner contraseña a una cuenta sin ella (módulos 91 y 92)
 from rest_framework import generics
 
@@ -7,15 +7,15 @@ from usuarios.application.establecer_contrasena_use_case.dtos.establecer_contras
 from usuarios.infrastructure import container
 from usuarios.infrastructure.api.v1.serializers.establecer_password_serializer import EstablecerPasswordSerializer
-from usuarios.infrastructure.api.v1.views.tokens_nuevos import con_tokens_nuevos
+from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp
+from usuarios.infrastructure.api.v1.views.tokens_nuevos import con_tokens_nuevos, sid_de
 
 
 class EstablecerPasswordView(generics.GenericAPIView):
     serializer_class = EstablecerPasswordSerializer
+    permission_classes = ConStepUp.permission_classes  # módulo 92: añade una forma de entrar
 
     def post(self, request, **kwargs):
         datos = self.get_serializer(data=request.data)
         datos.is_valid(raise_exception=True)
-        container.establecer_contrasena().ejecutar(
-            EstablecerContrasenaInputDTO(request.user.pk, datos.validated_data["nueva"])
-        )
-        return con_tokens_nuevos(request.user)  # el access de antes ya no vale
+        entrada = EstablecerContrasenaInputDTO(request.user.pk, datos.validated_data["nueva"], sid_de(request))
+        return con_tokens_nuevos(container.establecer_contrasena().ejecutar(entrada))
diff --git a/backend/usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py b/backend/usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py
@@ -1,12 +1,12 @@
-# usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py — desvincular un proveedor (módulo 91)
+# usuarios/infrastructure/api/v1/views/quitar_proveedor_view.py — desvincular un proveedor (módulos 91 y 92)
 from rest_framework.response import Response
-from rest_framework.views import APIView
 
 from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
 from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.infrastructure import container
+from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp
 
 
-class QuitarProveedorView(APIView):
+class QuitarProveedorView(ConStepUp):
     def delete(self, request, proveedor, **kwargs):
         container.desvincular().ejecutar(DesvincularInputDTO(request.user.pk, Proveedor.de(proveedor)))
diff --git a/backend/usuarios/infrastructure/api/v1/views/vincular_social_view.py b/backend/usuarios/infrastructure/api/v1/views/vincular_social_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/vincular_social_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/vincular_social_view.py
@@ -1,5 +1,4 @@
-# usuarios/infrastructure/api/v1/views/vincular_social_view.py — la ida al proveedor para vincularlo (módulo 91)
+# usuarios/infrastructure/api/v1/views/vincular_social_view.py — la ida al proveedor para vincularlo (módulos 91 y 92)
 from rest_framework.response import Response
-from rest_framework.views import APIView
 
 from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
@@ -9,9 +8,11 @@ from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.infrastructure import container
+from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp
 from usuarios.infrastructure.api.v1.views.cookie_social import recordar
 
 
-class VincularSocialView(APIView):
-    """POST con el JWT de la SPA: la URL del proveedor para vincularlo a MI cuenta. La SPA navega a ella."""
+class VincularSocialView(ConStepUp):
+    """POST con el JWT de la SPA: la URL del proveedor para vincularlo a MI cuenta. La SPA navega a ella. Añade una
+    forma de entrar: es una acción sensible."""
 
     throttle_scope = "social"
diff --git a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
@@ -1,7 +1,6 @@
-# usuarios/infrastructure/api/v1/views/vuelta_social_view.py — la vuelta del proveedor (módulo 91)
+# usuarios/infrastructure/api/v1/views/vuelta_social_view.py — la vuelta del proveedor (módulos 91 y 92)
 #
 # Una NAVEGACIÓN del navegador: traduce los errores del dominio a una redirección a la SPA (?error_social=<codigo>) en
 # vez de dejárselos al exception handler, que responde JSON.
-from django.contrib.auth import get_user_model, login
 from django.utils.cache import add_never_cache_headers
 from rest_framework.parsers import FormParser
@@ -12,9 +11,18 @@ from usuarios.application.completar_login_social_use_case.dtos.completar_login_s
 )
 from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
 from usuarios.domain.enums.canal import Canal
+from usuarios.domain.enums.factor import Factor
 from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.infrastructure import container
+from usuarios.infrastructure.api.sessions.peticion import contexto_de, poner_cookie_dispositivo
+from usuarios.infrastructure.api.sessions.sesion_de_django import (
+    PENDIENTE_DJANGO,
+    SEGUNDO_FACTOR_AUTORIZACION,
+    entrar_en_django,
+)
 from usuarios.infrastructure.api.v1.views.a_la_spa import a_la_spa
+from usuarios.infrastructure.api.v1.views.cookie_mfa import poner_cookie_mfa
 from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
 from usuarios.infrastructure.api.v1.views.cookie_social import cookie_social
@@ -46,14 +54,28 @@ class VueltaSocialView(VistaPublicaAuth):
                 # Ejercicio 3: la sesión del authorization server (la de Django, cookie solo para /api/oauth/), por
                 # el mismo IniciarSesionUseCase; y de vuelta a /authorize, que enseñará el consentimiento
-                container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(hecho.usuario_id, Canal.AUTORIZACION))
-                usuario = get_user_model().objects.get(pk=hecho.usuario_id)
-                login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
+                inicio = IniciarSesionInputDTO(
+                    hecho.usuario_id, Factor.PROVEEDOR, Canal.AUTORIZACION, contexto_de(request), hecho.volver
+                )
+                resultado = container.iniciar_sesion().ejecutar(inicio)
+                if isinstance(resultado, SegundoFactorPendienteOutputDTO):  # módulo 92: antes, el segundo factor
+                    request.session[PENDIENTE_DJANGO] = resultado.clave
+                    return self._sin_cache(a_la_spa(SEGUNDO_FACTOR_AUTORIZACION, next=hecho.volver), cookie)
+                entrar_en_django(request, resultado, hecho.usuario_id)
                 respuesta = a_la_spa(hecho.volver)
             else:
                 # Los MISMOS tokens que con la contraseña: el refresh, en su cookie; el access lo pide la SPA al
                 # arrancar (POST /auth/refresh/, como tras un F5). Los del proveedor ni se guardan ni llegan aquí
-                sesion = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(hecho.usuario_id))
-                respuesta = a_la_spa(hecho.volver)
-                poner_cookie_refresh(respuesta, sesion.refresh)
+                inicio = IniciarSesionInputDTO(
+                    hecho.usuario_id, Factor.PROVEEDOR, Canal.SPA, contexto_de(request), hecho.volver
+                )
+                resultado = container.iniciar_sesion().ejecutar(inicio)
+                if isinstance(resultado, SegundoFactorPendienteOutputDTO):
+                    # Módulo 92: la cuenta tiene MFA. La SPA pide el segundo factor; la clave, en su cookie
+                    respuesta = a_la_spa("/login/segundo-factor", volver=hecho.volver)
+                    poner_cookie_mfa(respuesta, resultado.clave)
+                else:
+                    respuesta = a_la_spa(hecho.volver)
+                    poner_cookie_refresh(respuesta, resultado.tokens.refresh)
+                    poner_cookie_dispositivo(respuesta, resultado)
         except DominioException as error:  # su `codigo` viaja a la SPA (?error_social=…)
             match error.contexto.get("proposito"):
@@ -65,4 +87,7 @@ class VueltaSocialView(VistaPublicaAuth):
                 case _:
                     respuesta = a_la_spa("/login", error_social=error.codigo, proveedor=proveedor)
+        return self._sin_cache(respuesta, cookie)
+
+    def _sin_cache(self, respuesta, cookie):
         respuesta.delete_cookie(**cookie)  # gastada (la transacción ya no existe en el servidor)
         add_never_cache_headers(respuesta)
```

Cambiar la contraseña, también. Y los *tokens* nuevos no los emiten las dos *views*, sino el *use case*: la sesión tiene nombre (`sid`), así que cierra las **demás** (`cerrar_las_demas(usuario, sid)`, solo al cambiarla), pide a `ITokens` un par nuevo para esta y lo registra como su *refresh* vigente (`refresh_emitido`). Devuelve el `ParDeTokens`, y la *view* lo responde con `con_tokens_nuevos` (`tokens_nuevos.py`, del módulo 88), que recibe el par, o `None` si la petición no viene de una sesión de la SPA (entonces, 204):

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/tokens_nuevos.py b/backend/usuarios/infrastructure/api/v1/views/tokens_nuevos.py
--- a/backend/usuarios/infrastructure/api/v1/views/tokens_nuevos.py
+++ b/backend/usuarios/infrastructure/api/v1/views/tokens_nuevos.py
@@ -1,16 +1,22 @@
-# usuarios/infrastructure/api/v1/views/tokens_nuevos.py — un par nuevo para quien acaba de cambiar o poner su
-# contraseña (módulos 35 y 88)
+# usuarios/infrastructure/api/v1/views/tokens_nuevos.py — el par nuevo de la sesión que acaba de cambiar o poner su
+# contraseña (módulos 35, 88 y 92)
 from rest_framework.response import Response
-from rest_framework_simplejwt.tokens import RefreshToken
 
+from usuarios.domain.vo.par_de_tokens import ParDeTokens
 from usuarios.infrastructure.api.v1.views.cookie_refresh import poner_cookie_refresh
 
 
-def con_tokens_nuevos(usuario) -> Response:
-    """CHECK_REVOKE_TOKEN deja sin valor los access de antes, también el de esta pestaña: se le da un par nuevo (el
-    access en la respuesta, el refresh en su cookie) y quien cambia la contraseña sigue dentro."""
-    usuario.refresh_from_db(fields=["password"])  # el use case la cambió en la BD; el token lleva su hash
-    refresh = RefreshToken.for_user(usuario)
-    respuesta = Response({"access": str(refresh.access_token)})
-    poner_cookie_refresh(respuesta, str(refresh))
+def sid_de(request) -> str:
+    """La sesión de la petición (el claim sid del access, módulo 92). Sin token (force_authenticate), ninguna."""
+    return request.auth.get("sid", "") if request.auth is not None else ""
+
+
+def con_tokens_nuevos(tokens: ParDeTokens | None) -> Response:
+    """CHECK_REVOKE_TOKEN deja sin valor los access de antes, también el de esta pestaña: el use case le da a esta
+    sesión un par nuevo (el access en la respuesta, el refresh en su cookie) y quien cambia la contraseña sigue
+    dentro. Sin sesión de la SPA, no hay nada que renovar."""
+    if tokens is None:
+        return Response(status=204)
+    respuesta = Response({"access": tokens.access})
+    poner_cookie_refresh(respuesta, tokens.refresh)
     return respuesta
```

El `sid_de` de este archivo devuelve `""` en vez de `None` porque es lo que piden los InputDTO de la contraseña (`sid: str = ""`); para todo lo demás, el de `api/sessions/peticion.py` (§15.2).

Las dos *views*:

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/views/cambiar_password_view.py b/backend/usuarios/infrastructure/api/v1/views/cambiar_password_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/cambiar_password_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/cambiar_password_view.py
@@ -1,18 +1,21 @@
-# usuarios/infrastructure/api/v1/views/cambiar_password_view.py — adapter de entrada HTTP de las cuentas (módulos 35 y 88)
-from rest_framework import generics
+# usuarios/infrastructure/api/v1/views/cambiar_password_view.py — adapter de entrada HTTP de las cuentas (módulos 35, 88 y 92)
+from rest_framework import generics, permissions
 
 from usuarios.application.cambiar_contrasena_use_case.dtos.cambiar_contrasena_input_dto import CambiarContrasenaInputDTO
 from usuarios.infrastructure import container
+from usuarios.infrastructure.api.permissions.autenticacion_reciente import AutenticacionReciente
 from usuarios.infrastructure.api.v1.serializers.cambiar_password_serializer import CambiarPasswordSerializer
-from usuarios.infrastructure.api.v1.views.tokens_nuevos import con_tokens_nuevos
+from usuarios.infrastructure.api.v1.views.tokens_nuevos import con_tokens_nuevos, sid_de
 
 
 class CambiarPasswordView(generics.GenericAPIView):
     serializer_class = CambiarPasswordSerializer
+    permission_classes = [permissions.IsAuthenticated, AutenticacionReciente]  # módulo 92: step-up
 
     def post(self, request, **kwargs):
         s = self.get_serializer(data=request.data)
         s.is_valid(raise_exception=True)
-        entrada = CambiarContrasenaInputDTO(request.user.pk, s.validated_data["actual"], s.validated_data["nueva"])
-        container.cambiar_contrasena().ejecutar(entrada)  # y cierra todas las sesiones
-        return con_tokens_nuevos(request.user)  # menos esta: un par nuevo
+        entrada = CambiarContrasenaInputDTO(
+            request.user.pk, s.validated_data["actual"], s.validated_data["nueva"], sid_de(request)
+        )
+        return con_tokens_nuevos(container.cambiar_contrasena().ejecutar(entrada))  # y cierra las demás
```

Y borrar un hogar. El *step-up* se comprueba **después** del rol: a quien no es administrador no se le pide que confirme quién es para luego decirle que no puede. Por eso va al final de `check_object_permissions`, llamado a mano: en `permission_classes` se evaluaría antes de cargar el hogar y de mirar el rol. El valor que devuelve no se mira porque, si falta el *step-up*, `has_permission` no devuelve `False`: lanza la excepción del 401 con el reto (§15.2).

```diff
diff --git a/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py b/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
--- a/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
+++ b/backend/hogares/infrastructure/api/v1/views/hogar_viewset.py
@@ -1,3 +1,3 @@
-# hogares/infrastructure/api/v1/views/hogar_viewset.py — adapter de entrada HTTP (módulos 36, 71, 88 y 90)
+# hogares/infrastructure/api/v1/views/hogar_viewset.py — adapter de entrada HTTP (módulos 36, 71, 88, 90 y 92)
 #
 # Escribir: serializer → InputDTO → use case de comando. Leer (el listado, el detalle y la response de un POST o un
@@ -22,4 +22,5 @@ from hogares.infrastructure.database.models.membresia_model import Membresia as
 from oauth.domain.enums.scope import Scope
 from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
+from usuarios.infrastructure.api.permissions.autenticacion_reciente import AutenticacionReciente
 
 
@@ -77,2 +78,4 @@ class HogarViewSet(AceptaOAuth, viewsets.ModelViewSet):
         if request.method not in ("GET", "HEAD", "OPTIONS") and obj.mi_rol != MembresiaModel.Rol.ADMIN:
             self.permission_denied(request, message="Solo los administradores pueden modificar el hogar.")
+        if self.action == "destroy":  # módulo 92: borrar un hogar es irreversible: step-up (y después del rol)
+            AutenticacionReciente().has_permission(request, self)
```

---

## 16. El *authorization server*: el segundo factor y el ID token

### 16.1 El *login* y el segundo paso

El *login* del módulo 90 (`IniciarSesionView.form_valid`) usa lo que devuelve `IniciarSesionUseCase`: la sesión o el segundo paso. Una página nueva para ese segundo paso y cuatro archivos del módulo 90 que la conocen:

| Archivo | Qué hace | Por qué |
| --- | --- | --- |
| `views/segundo_factor_view.py` (nuevo, el bloque de abajo) | Acepta el código de la app o uno de recuperación, con el límite `mfa`, y vuelve al `next` **solo si es una ruta de `/api/oauth/`** | Un `next` hacia fuera sería un *open redirect* en la página donde se escribe un código |
| `views/iniciar_sesion_view.py` | Con la sesión, entra (`entrar_en_django`); si falta el segundo factor, guarda la clave en la sesión de Django y redirige a `/api/oauth/segundo-factor/` con el `next` de la petición de autorización | El segundo paso del *authorization server* es una página, no la *cookie* `mfa` de la SPA |
| `views/autorizar_view.py` | Mide el `max_age` del módulo 90 con el `auth_time` de **esta** sesión de Gastos; atiende `acr_values` (92a §5): con `urn:gastos:acr:mfa` y una sesión de un factor, al *login* otra vez; sin TOTP en la cuenta, `login_required`; mandar a entrar otra vez (`volver_a_entrar`) llama a `salir_de_django`; y añade la autenticación a las credenciales | Es el `auth_time` que llevará el ID token; la autenticación viaja con las credenciales hasta él (§16.2) |
| `views/cerrar_sesion_view.py` | «¿No eres tú?» llama a `salir_de_django` | Cierra también la sesión de Gastos que va con la de Django (§16.3) |
| `views/descubrimiento_view.py` | Anuncia `acr_values_supported` y los *claims* `amr`, `acr` y `auth_time` | Así un cliente sabe qué puede pedir |

```python
# oauth/infrastructure/web/views/segundo_factor_view.py — el segundo paso en el authorization server (módulo 92)
from urllib.parse import urlencode

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views import View
from rest_framework.throttling import ScopedRateThrottle

from core.domain.exceptions.dominio_exception import DominioException
from usuarios.application.completar_segundo_factor_use_case.dtos.completar_segundo_factor_input_dto import (
    CompletarSegundoFactorInputDTO,
)
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container as cuentas
from usuarios.infrastructure.api.sessions.peticion import contexto_de
from usuarios.infrastructure.api.sessions.sesion_de_django import PENDIENTE_DJANGO, entrar_en_django


class SegundoFactorView(View):
    """El segundo paso en el authorization server: el código de la app (TOTP) o uno de recuperación. (Las passkeys,
    en la SPA: estas páginas no llevan JavaScript; con el MFA activo, siempre hay un TOTP.)"""

    template_name = "oauth/segundo_factor.html"
    throttle_scope = "mfa"

    def _siguiente(self, request) -> str:
        siguiente = request.POST.get("next") or request.GET.get("next") or ""
        seguro = url_has_allowed_host_and_scheme(siguiente, allowed_hosts={request.get_host()}) and siguiente
        return siguiente if seguro and siguiente.startswith("/api/oauth/") else reverse("oauth2_provider:login")

    def _pintar(self, request, status=200, **contexto):
        return render(request, self.template_name, {"next": self._siguiente(request), **contexto}, status=status)

    def get(self, request, *args, **kwargs):
        if not request.session.get(PENDIENTE_DJANGO):
            return HttpResponseRedirect(self._siguiente(request))
        return self._pintar(request)

    def post(self, request, *args, **kwargs):
        if not ScopedRateThrottle().allow_request(request, self):
            return self._pintar(request, 429, error=_("Demasiados intentos. Espera un minuto y vuelve a probar."))
        factor = Factor.RECUPERACION if request.POST.get("factor") == "recuperacion" else Factor.TOTP
        entrada = CompletarSegundoFactorInputDTO(
            request.session.get(PENDIENTE_DJANGO), Canal.AUTORIZACION, factor, request.POST.get("codigo", ""),
            contexto=contexto_de(request),
        )  # fmt: skip
        try:
            sesion, pendiente = cuentas.completar_segundo_factor().ejecutar(entrada)
        except DominioException as error:
            if (
                error.codigo == "login_pendiente_no_valido"
            ):  # caducado o agotado: a la contraseña, con la misma petición
                return HttpResponseRedirect(
                    f"{reverse('oauth2_provider:login')}?{urlencode({'next': self._siguiente(request)})}"
                )
            return self._pintar(request, error.status if error.status == 429 else 400, error=error.mensaje)
        entrar_en_django(request, sesion, pendiente.usuario_id)
        return HttpResponseRedirect(self._siguiente(request))
```

La ruta de la página nueva y los archivos de la tabla:

> 💡 El *diff* de `iniciar_sesion_view.py` parte del ejercicio 3 del 91, que ya pasaba el *login* del *authorization server* por `IniciarSesionUseCase`. Si no lo hiciste, tu vista es la del 90 (solo con `post()`): añade los *imports* de `IniciarSesionInputDTO`, `Canal`, `Factor`, `SegundoFactorPendienteOutputDTO`, `contexto_de`, `PENDIENTE_DJANGO`, `entrar_en_django`, `HttpResponseRedirect`, `reverse` y `urlencode`, y el `form_valid()` entero (sus líneas `+`). Lo de `error_social` es del proveedor en el *authorization server*: sin el ejercicio, no lo tienes ni lo necesitas.

```diff
diff --git a/backend/oauth/infrastructure/web/urls.py b/backend/oauth/infrastructure/web/urls.py
--- a/backend/oauth/infrastructure/web/urls.py
+++ b/backend/oauth/infrastructure/web/urls.py
@@ -1,3 +1,3 @@
-# oauth/infrastructure/web/urls.py — el authorization server, en /api/oauth/ (módulo 90)
+# oauth/infrastructure/web/urls.py — el authorization server, en /api/oauth/ (módulos 90 y 92)
 #
 # Bajo /api/ porque en producción la SPA (Vercel) reenvía /api/* a Django: así el emisor (issuer) es el dominio de la
@@ -12,4 +12,5 @@ from oauth.infrastructure.web.views.cerrar_sesion_view import CerrarSesionView
 from oauth.infrastructure.web.views.descubrimiento_view import DescubrimientoView
 from oauth.infrastructure.web.views.iniciar_sesion_view import IniciarSesionView
+from oauth.infrastructure.web.views.segundo_factor_view import SegundoFactorView
 
 app_name = "oauth2_provider"  # django-oauth-toolkit resuelve sus URLs (discovery) con este namespace
@@ -17,4 +18,5 @@ app_name = "oauth2_provider"  # django-oauth-toolkit resuelve sus URLs (discover
 urlpatterns = [
     path("login/", IniciarSesionView.as_view(), name="login"),
+    path("segundo-factor/", SegundoFactorView.as_view(), name="segundo-factor"),  # módulo 92
     path("salir/", CerrarSesionView.as_view(), name="salir"),
     path("authorize/", AutorizarView.as_view(), name="authorize"),
diff --git a/backend/oauth/infrastructure/web/views/autorizar_view.py b/backend/oauth/infrastructure/web/views/autorizar_view.py
--- a/backend/oauth/infrastructure/web/views/autorizar_view.py
+++ b/backend/oauth/infrastructure/web/views/autorizar_view.py
@@ -1,7 +1,6 @@
-# oauth/infrastructure/web/views/autorizar_view.py — /authorize: la pantalla de consentimiento (módulo 90)
-from datetime import datetime
+# oauth/infrastructure/web/views/autorizar_view.py — /authorize: la pantalla de consentimiento (módulos 90 y 92)
+from datetime import UTC, datetime
 from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
 
-from django.contrib.auth import logout
 from django.contrib.auth.views import redirect_to_login
 from django.utils import timezone
@@ -11,4 +10,10 @@ from oauth2_provider.settings import oauth2_settings
 from oauth2_provider.views import AuthorizationView
 
+from oauth.infrastructure.web.aviso_de_acceso import avisar_del_acceso
+from usuarios.application.obtener_factores_use_case.dtos.obtener_factores_input_dto import ObtenerFactoresInputDTO
+from usuarios.domain.services.factores import ACR_MULTIFACTOR
+from usuarios.infrastructure import container as cuentas
+from usuarios.infrastructure.api.sessions.sesion_de_django import SESION_DJANGO, salir_de_django
+
 # Lo que la URL de /authorize no puede decidir, o que ya se ha cumplido al volver del login
 NO_VUELVEN_AL_AUTHORIZE = ("approval_prompt", "prompt", "max_age")
@@ -21,5 +26,6 @@ class AutorizarView(AuthorizationView):
       es más antigua de lo que admite (`max_age`): OIDC Core dice que el servidor DEBE hacerlo (§3.1.2.3 para
       `prompt=login`, §3.1.2.1 para `max_age`), no solo contarlo en `auth_time`. Antes se cierra la sesión: el login
-      de Gastos devuelve aquí, sin preguntar, a quien ya la tiene (redirect_authenticated_user).
+      de Gastos devuelve aquí, sin preguntar, a quien ya la tiene (redirect_authenticated_user). Módulo 92: y cuando
+      pide el multifactor (`acr_values`) y la sesión es de un factor.
     - El consentimiento lo decide el servidor, no la URL.
     """
@@ -48,6 +54,8 @@ class AutorizarView(AuthorizationView):
 
     def autenticado_en(self, request) -> datetime | None:
-        """Cuándo demostró quién es la sesión de este navegador: el `auth_time` de su ID token."""
-        return request.user.last_login
+        """Cuándo demostró quién es la sesión de este navegador: el `auth_time` de su ID token (módulo 92: el de su
+        sesión de Gastos, el que viaja con el code hasta el ID token)."""
+        datos = request.session.get(SESION_DJANGO)
+        return datetime.fromtimestamp(datos["auth_time"], UTC) if datos else None
 
     def reautenticacion(self, request):
@@ -62,9 +70,16 @@ class AutorizarView(AuthorizationView):
             autenticado_en is None or (timezone.now() - autenticado_en).total_seconds() > int(max_age)
         )
+        # Módulo 92: con `acr_values=urn:gastos:acr:mfa`, una sesión de un factor tampoco vale: otra vez al login, que
+        # ahora pide el segundo factor. Si la cuenta no tiene TOTP (estas páginas no usan passkeys), no hay forma de
+        # cumplirlo: login_required, como un `prompt=none` sin sesión (OIDC Core §3.1.2.6)
+        datos = request.session.get(SESION_DJANGO) or {}
+        un_factor = ACR_MULTIFACTOR in request.GET.get("acr_values", "").split() and datos.get("acr") != ACR_MULTIFACTOR
+        if un_factor and not cuentas.obtener_factores().ejecutar(ObtenerFactoresInputDTO(request.user.pk)).totp:
+            return self.error_oidc(request, "login_required")
         if "none" in prompt:
             # Sin pantallas no se puede volver a entrar (login_required) ni consentir: Gastos pregunta siempre
             # (REQUEST_APPROVAL_PROMPT), así que una sesión válida tampoco basta (consent_required)
-            return self.error_oidc(request, "login_required" if caducada else "consent_required")
-        if "login" in prompt or caducada:
+            return self.error_oidc(request, "login_required" if caducada or un_factor else "consent_required")
+        if "login" in prompt or caducada or un_factor:
             return self.volver_a_entrar(request)
         return None
@@ -73,5 +88,5 @@ class AutorizarView(AuthorizationView):
         """Cierra la sesión de este navegador (si no, el login lo devolvería aquí sin pedir nada) y manda al login.
         Al volver, la misma petición sin `prompt` ni `max_age`: la autenticación que piden ya es la de ahora."""
-        logout(request)
+        salir_de_django(request)  # módulo 92: la de Django y su sesión de Gastos
         consulta = [
             (k, v) for k, v in parse_qsl(request.META.get("QUERY_STRING", "")) if k not in NO_VUELVEN_AL_AUTHORIZE
@@ -94,4 +109,13 @@ class AutorizarView(AuthorizationView):
         return self.redirect(redirect_uri + separador + urlencode(parametros), aplicacion)
 
+    def create_authorization_response(self, request, scopes, credentials, allow):
+        """Módulo 92: cómo se autenticó quien da el acceso (amr, acr, auth_time) viaja con el code hasta el ID token.
+        oauthlib copia cada credencial a su Request: el validador la guarda junto al code (server/validador_gastos.py)."""
+        credentials = {**credentials, "autenticacion": request.session.get(SESION_DJANGO)}
+        respuesta = super().create_authorization_response(request, scopes, credentials, allow)
+        if allow:  # (si oauthlib rechaza la petición, lanza antes: no hay acceso del que avisar)
+            avisar_del_acceso(request.user.pk, credentials["client_id"])
+        return respuesta
+
     def redirect(self, redirect_to, application):
         """La vuelta al cliente lleva siempre `iss` (RFC 9207 §2): DOT 3.4 lo pone en las respuestas con code, pero
diff --git a/backend/oauth/infrastructure/web/views/cerrar_sesion_view.py b/backend/oauth/infrastructure/web/views/cerrar_sesion_view.py
--- a/backend/oauth/infrastructure/web/views/cerrar_sesion_view.py
+++ b/backend/oauth/infrastructure/web/views/cerrar_sesion_view.py
@@ -1,5 +1,7 @@
-# oauth/infrastructure/web/views/cerrar_sesion_view.py — "¿No eres tú?" en el authorization server (módulo 90)
+# oauth/infrastructure/web/views/cerrar_sesion_view.py — "¿No eres tú?" en el authorization server (módulos 90 y 92)
 from django.contrib.auth import views as auth_views
 
+from usuarios.infrastructure.api.sessions.sesion_de_django import salir_de_django
+
 
 class CerrarSesionView(auth_views.LogoutView):
@@ -9,2 +11,6 @@ class CerrarSesionView(auth_views.LogoutView):
     def get_success_url(self):
         return self.get_redirect_url() or "/"
+
+    def post(self, request, *args, **kwargs):
+        salir_de_django(request)  # módulo 92: con su sesión de Gastos
+        return super().post(request, *args, **kwargs)
diff --git a/backend/oauth/infrastructure/web/views/descubrimiento_view.py b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
--- a/backend/oauth/infrastructure/web/views/descubrimiento_view.py
+++ b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
@@ -1,7 +1,9 @@
-# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulo 90)
+# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulos 90 y 92)
 import json
 
 from oauth2_provider.views import ConnectDiscoveryInfoView
 
+from usuarios.domain.services.factores import ACR_MULTIFACTOR, ACR_UN_FACTOR
+
 
 class DescubrimientoView(ConnectDiscoveryInfoView):
@@ -18,4 +20,7 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
         datos = json.loads(respuesta.content)
         datos["id_token_signing_alg_values_supported"] = ["RS256"]
+        # Módulo 92: los ID tokens dicen cómo se autenticó la persona
+        datos["acr_values_supported"] = [ACR_UN_FACTOR, ACR_MULTIFACTOR]
+        datos["claims_supported"] = sorted({*datos.get("claims_supported", []), "amr", "acr", "auth_time"})
         datos["revocation_endpoint"] = self._get_endpoint_url(request, "revoke-token", required=True)
         respuesta.content = json.dumps(datos)
diff --git a/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py b/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
--- a/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
+++ b/backend/oauth/infrastructure/web/views/iniciar_sesion_view.py
@@ -1,3 +1,3 @@
-# oauth/infrastructure/web/views/iniciar_sesion_view.py — el login del authorization server (módulos 90 y 91)
+# oauth/infrastructure/web/views/iniciar_sesion_view.py — el login del authorization server (módulos 90, 91 y 92)
 #
 # Las pantallas del authorization server son páginas de Django (server-side), no de la SPA: quien pide un token es
@@ -7,4 +7,5 @@ from urllib.parse import urlencode
 
 from django.contrib.auth import views as auth_views
+from django.http import HttpResponseRedirect
 from django.urls import reverse
 from django.utils.translation import gettext_lazy as _
@@ -12,6 +13,10 @@ from rest_framework.throttling import ScopedRateThrottle
 
 from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
 from usuarios.domain.enums.canal import Canal
+from usuarios.domain.enums.factor import Factor
 from usuarios.infrastructure import container as cuentas
+from usuarios.infrastructure.api.sessions.peticion import contexto_de
+from usuarios.infrastructure.api.sessions.sesion_de_django import PENDIENTE_DJANGO, entrar_en_django
 
 # Módulo 91, ejercicio 3: por qué no se ha podido entrar con un proveedor (la vuelta trae ?error_social=<código>)
@@ -50,5 +55,15 @@ class IniciarSesionView(auth_views.LoginView):
 
     def form_valid(self, form):
-        entrada = IniciarSesionInputDTO(form.get_user().pk, Canal.AUTORIZACION)
-        cuentas.iniciar_sesion().ejecutar(entrada)  # (el MFA del módulo 92, aquí)
-        return super().form_valid(form)
+        # La contraseña es buena: ahora, lo mismo que en la SPA (cuenta activa, segundo factor), en IniciarSesionUseCase
+        usuario_id = form.get_user().pk
+        entrada = IniciarSesionInputDTO(usuario_id, Factor.CONTRASENA, Canal.AUTORIZACION, contexto_de(self.request))
+        resultado = cuentas.iniciar_sesion().ejecutar(entrada)
+        if isinstance(
+            resultado, SegundoFactorPendienteOutputDTO
+        ):  # módulo 92: sin sesión todavía; la clave, en la de Django
+            self.request.session[PENDIENTE_DJANGO] = resultado.clave
+            return HttpResponseRedirect(
+                f"{reverse('oauth2_provider:segundo-factor')}?{urlencode({'next': self.get_success_url()})}"
+            )
+        entrar_en_django(self.request, resultado, usuario_id)  # login() + cómo se autenticó (para el ID token)
+        return HttpResponseRedirect(self.get_success_url())
```

La plantilla, sin JavaScript, como las demás del *authorization server*:

```html
{# backend/oauth/infrastructure/web/templates/oauth/segundo_factor.html #}
{% extends "oauth/base.html" %}
{% load i18n %}
{% block titulo %}{% translate "Verificación en dos pasos" %}{% endblock %}
{% block contenido %}
  <h1>{% translate "Verificación en dos pasos" %}</h1>
  <p class="suave">{% translate "Escribe el código de 6 cifras de tu app de autenticación." %}</p>
  <form method="post">
    {% csrf_token %}
    <input type="hidden" name="next" value="{{ next }}">
    <input type="hidden" name="factor" value="totp">
    <label for="id_codigo">{% translate "Código" %}</label>
    <input type="text" name="codigo" id="id_codigo" inputmode="numeric" autocomplete="one-time-code" maxlength="7" required autofocus>
    {% if error %}<p class="error" role="alert">{{ error }}</p>{% endif %}
    <div class="acciones"><button type="submit" class="principal">{% translate "Verificar" %}</button></div>
  </form>
  <details>
    <summary class="suave">{% translate "¿No tienes el móvil? Usa un código de recuperación" %}</summary>
    <form method="post">
      {% csrf_token %}
      <input type="hidden" name="next" value="{{ next }}">
      <input type="hidden" name="factor" value="recuperacion">
      <label for="id_recuperacion">{% translate "Código de recuperación" %}</label>
      <input type="text" name="codigo" id="id_recuperacion" autocomplete="off" required>
      <div class="acciones"><button type="submit" class="secundario">{% translate "Usar código" %}</button></div>
    </form>
  </details>
{% endblock %}
```

### 16.2 `amr`, `acr` y `auth_time` en el ID token

El recorrido de 92a §5, en cuatro métodos del validador: guardar la autenticación con el *hash* del *code*, recuperarla al canjearlo, pasarla a la familia de *refresh tokens* con el primero, y ponerla en cada ID token. Uno de los cuatro, `_create_refresh_token`, es un método privado de django-oauth-toolkit (empieza por `_`): es el sitio donde nace cada *refresh token* con su familia, pero una versión nueva de la librería puede cambiarlo sin avisar. Si pasa, lo detecta el test del ID token renovado (`test_puertas.py`, 92c §20.4), que compara su `amr` y su `auth_time` con los del primero.

```diff
diff --git a/backend/oauth/infrastructure/server/validador_gastos.py b/backend/oauth/infrastructure/server/validador_gastos.py
--- a/backend/oauth/infrastructure/server/validador_gastos.py
+++ b/backend/oauth/infrastructure/server/validador_gastos.py
@@ -1,5 +1,14 @@
-# oauth/infrastructure/server/validador_gastos.py — las reglas de Gastos dentro de oauthlib (OAUTH2_VALIDATOR_CLASS, módulo 90)
+# oauth/infrastructure/server/validador_gastos.py — las reglas de Gastos dentro de oauthlib (OAUTH2_VALIDATOR_CLASS,
+# módulos 90 y 92): sin scopes por defecto, cuentas desactivadas fuera, claims del usuario y, desde el 92, amr, acr y
+# auth_time de la autenticación real
+import hashlib
+from datetime import UTC, datetime
+
 from oauth2_provider.oauth2_validators import OAuth2Validator
 
+from oauth.infrastructure.database.models.autenticacion_de_concesion_model import (
+    AutenticacionDeConcesion as AutenticacionDeConcesionModel,
+)
+
 
 class ValidadorGastos(OAuth2Validator):
@@ -26,2 +35,47 @@ class ValidadorGastos(OAuth2Validator):
             "zoneinfo": lambda r: r.user.zona_horaria,
         }
+
+    # ── Módulo 92: el ID token cuenta cómo se autenticó la persona (amr, acr) y cuándo (auth_time) ──
+    # django-oauth-toolkit pone auth_time = last_login (el último login en cualquier sitio, también en la SPA) y no
+    # emite amr ni acr. La autenticación real llega con el consentimiento (AutorizarView la añade a las credenciales),
+    # se guarda con el code, pasa a la familia de refresh tokens al canjearlo y de ahí sale a cada ID token.
+
+    def save_authorization_code(self, client_id, code, request, *args, **kwargs):
+        super().save_authorization_code(client_id, code, request, *args, **kwargs)
+        if datos := getattr(request, "autenticacion", None):
+            AutenticacionDeConcesionModel.objects.create(
+                codigo=_hash(code["code"]), amr=datos["amr"], acr=datos["acr"],
+                auth_time=datetime.fromtimestamp(datos["auth_time"], UTC),
+            )  # fmt: skip
+
+    def validate_code(self, client_id, code, client, request, *args, **kwargs):
+        valido = super().validate_code(client_id, code, client, request, *args, **kwargs)
+        if valido:
+            request.autenticacion = AutenticacionDeConcesionModel.objects.filter(codigo=_hash(code)).first()
+        return valido
+
+    def _create_refresh_token(self, request, refresh_token_code, access_token, previous_refresh_token):
+        refresh = super()._create_refresh_token(request, refresh_token_code, access_token, previous_refresh_token)
+        autenticacion = getattr(request, "autenticacion", None)
+        if previous_refresh_token is None and autenticacion is not None:  # el primero de la familia: el del canje
+            AutenticacionDeConcesionModel.objects.filter(pk=autenticacion.pk).update(
+                codigo=None, familia=refresh.token_family
+            )
+        return refresh
+
+    def get_id_token_dictionary(self, token, token_handler, request):
+        claims, caduca = super().get_id_token_dictionary(token, token_handler, request)
+        autenticacion = getattr(request, "autenticacion", None)
+        if autenticacion is None and (refresh := getattr(request, "refresh_token_instance", None)):
+            autenticacion = AutenticacionDeConcesionModel.objects.filter(familia=refresh.token_family).first()
+        if autenticacion is not None:
+            claims |= {
+                "auth_time": int(autenticacion.auth_time.timestamp()),
+                "amr": list(autenticacion.amr),
+                "acr": autenticacion.acr,
+            }
+        return claims, caduca
+
+
+def _hash(code: str) -> str:
+    return hashlib.sha256(code.encode()).hexdigest()  # como los tokens: el code, ni siquiera mientras vive
```

```python
# oauth/infrastructure/database/models/autenticacion_de_concesion_model.py — cómo se autenticó quien dio el acceso
# (módulo 92)
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone


class AutenticacionDeConcesion(models.Model):
    """Módulo 92: cómo se autenticó la persona que dio el acceso. Sale en los ID tokens de esa concesión (amr, acr y
    auth_time): en el del canje del code y en los que se renuevan con sus refresh tokens. Se guarda primero con el hash
    del code y, al canjearlo, pasa a la familia de sus refresh tokens (token_family de django-oauth-toolkit)."""

    # SHA-256 del code, hasta que se canjea. NULL (y no ""): único entre los que lo tienen, y hay muchos sin él
    codigo = models.CharField(max_length=64, unique=True, null=True)  # noqa: DJ001
    familia = models.UUIDField(unique=True, null=True)
    amr = ArrayField(models.CharField(max_length=10))
    acr = models.CharField(max_length=40)
    auth_time = models.DateTimeField()
    creada = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.acr} ({', '.join(self.amr)})"
```

Su migración, `oauth/migrations/0003_autenticacion_de_concesion.py`, la genera `makemigrations`.

### 16.3 La sesión del *authorization server* sigue a la de Gastos

Las páginas de `/api/oauth/` tienen su propia sesión de Django (módulo 90). Desde este módulo, esa sesión lleva el `sid` de una sesión de Gastos (canal "autorización"), que aparece en «Sesiones». Si Ana la cierra desde allí, este *middleware* cierra la de Django en la siguiente petición: con ella se podría seguir dando acceso a aplicaciones. Una sesión de Django de antes del módulo 92 (sin `sid`) tampoco vale: vuelta al *login*, con su segundo factor.

```python
# oauth/infrastructure/web/middleware/sesion_vigente.py — la sesión de Django del authorization server sigue a su
# sesión de Gastos (módulo 92)
#
# Al entrar en /api/oauth/login/ se abre una sesión de Gastos (Canal.AUTORIZACION) y su sid queda en la sesión de
# Django. Si se cierra desde «Sesiones» (o al cambiar la contraseña), esta sesión de Django deja de valer en la
# siguiente petición: con ella se podría seguir dando acceso a aplicaciones.
from django.contrib.auth import logout

from usuarios.infrastructure.api.sessions.sesion_de_django import sesion_de_django_vigente

PREFIJO = "/api/oauth/"


class SesionVigente:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(PREFIJO) and request.user.is_authenticated and not sesion_de_django_vigente(request):
            logout(request)  # como si no hubiera entrado: el login, otra vez (y con su segundo factor)
        return self.get_response(request)
```

### 16.4 Dar acceso a una aplicación avisa por email

Quien encuentra la sesión abierta del *authorization server* no puede desactivar el MFA (92a §6), pero sí conectar `gastos-cli` y quedarse con los movimientos: ese acceso sobrevive a «Cerrar las demás» y a recuperar la contraseña (92a §7.3). Por eso, cada vez que se da acceso a una aplicación (en el consentimiento o aprobando el código de un dispositivo), un email a la cuenta, con el mismo `enviar_aviso_seguridad` que los demás cambios de seguridad (`aplicacion_conectada`). Las aplicaciones de casa (`skip_authorization`) ni preguntan ni avisan.

Quien decide que hay que avisar es el *authorization server*; las cuentas solo saben mandar el aviso. Por eso es un *use case* de `usuarios` y el *authorization server* lo llama por su *container*, como a `obtener_factores`: el contrato "los *adapters* de usuarios son suyos" no le deja publicar el evento por su cuenta.

```python
# usuarios/application/avisar_acceso_concedido_use_case/avisar_acceso_concedido_use_case.py — un email al dar acceso a una aplicación (módulo 92)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from usuarios.application.avisar_acceso_concedido_use_case.dtos.avisar_acceso_concedido_input_dto import (
    AvisarAccesoConcedidoInputDTO,
)
from usuarios.application.avisar_acceso_concedido_use_case.i_avisar_acceso_concedido_use_case import (
    IAvisarAccesoConcedidoUseCase,
)
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent


class AvisarAccesoConcedidoUseCase(IAvisarAccesoConcedidoUseCase):
    """La cuenta ha dado acceso a una aplicación (el authorization server, módulo 90). Es un acceso que dura y que no
    pasa por un step-up (92a §6.1): quien encuentre la sesión abierta podría conectar gastos-cli. Lo decide el
    authorization server; las cuentas solo avisan, con el mismo email que los demás cambios de seguridad."""

    def __init__(self, *, eventos: IPublicadorEventos):
        self.eventos = eventos

    def ejecutar(self, entrada: AvisarAccesoConcedidoInputDTO) -> None:
        self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "aplicacion_conectada", entrada.aplicacion))
```

```python
# oauth/infrastructure/web/aviso_de_acceso.py — avisar por email cuando se da acceso a una aplicación (módulo 92)
from oauth2_provider.models import get_application_model

from usuarios.application.avisar_acceso_concedido_use_case.dtos.avisar_acceso_concedido_input_dto import (
    AvisarAccesoConcedidoInputDTO,
)
from usuarios.infrastructure import container as cuentas


def avisar_del_acceso(usuario_id: int, client_id: str) -> None:
    """Al dar acceso (en el consentimiento o aprobando un código de dispositivo), un email a la cuenta. Las
    aplicaciones de casa (skip_authorization) ni preguntan ni avisan."""
    aplicacion = get_application_model().objects.filter(client_id=client_id).first()
    if aplicacion is not None and not aplicacion.skip_authorization:
        cuentas.avisar_acceso_concedido().ejecutar(AvisarAccesoConcedidoInputDTO(usuario_id, aplicacion.name))
```

La vista del consentimiento lo llama en `create_authorization_response` (el *diff* de §16.1). Si hiciste el ejercicio 3 del módulo 90 (*device flow*), llámalo también en la vista del dispositivo, al aceptar; si no, sáltate este bloque: el resto del módulo no depende de él.

```python
# oauth/infrastructure/web/views/confirmar_dispositivo_view.py — dar (o no) acceso al dispositivo (ejercicio 3 del módulo 90)
from oauth2_provider.views import device as dot

from oauth.infrastructure.web.aviso_de_acceso import avisar_del_acceso


class ConfirmarDispositivoView(dot.DeviceConfirmView):
    template_name = "oauth/dispositivo_confirmar.html"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        if form.cleaned_data["action"] == "accept":  # módulo 92: como en el consentimiento, un aviso por email
            avisar_del_acceso(self.request.user.pk, self.kwargs["client_id"])
        return respuesta
```

Los tests: `test_dar_acceso_avisa_por_email` (`test_servidor.py`: cancelar no avisa; permitir, sí) y, con el ejercicio 3 del 90, `test_aceptar_avisa_por_email_y_cancelar_no` (`test_dispositivos.py`).

### 16.5 Cerrar una sesión llega a todas partes

92a §7.2 cuenta por qué no basta con Redis: el servicio de estadísticas valida el *access* por su cuenta y un WebSocket abierto no vuelve a preguntar. Las dos cosas salen del mismo sitio: `SesionesORM._cerrar` es **el único que cierra sesiones** (el *logout*, «Cerrar las demás», cambiar o recuperar la contraseña, un *refresh* reutilizado, salir del *authorization server*), así que lo que haya que hacer al cerrar una se hace ahí y no se le olvida a ningún *use case*. Envía una *signal*, `sesiones_cerradas`, dentro de la transacción del cierre; las cuentas no saben quién la escucha.

```python
# usuarios/infrastructure/signals/usuarios_signals.py — el contrato de las cuentas con las demás apps (módulo 92)
from django.dispatch import Signal

# Argumentos: sids (list[str]) y hasta (datetime: cuándo caduca el último access token que pudo emitirse). Se envía
# DENTRO de la transacción que cierra las sesiones, desde el único sitio que las cierra (SesionesORM): el logout,
# «Cerrar las demás», cambiar o recuperar la contraseña, un refresh reutilizado. Lo escuchan quienes validan un access
# token sin preguntar aquí (el servicio de estadísticas, por el outbox de Kafka) o que tienen una conexión abierta
# (el WebSocket de las notificaciones).
sesiones_cerradas = Signal()
```

`_cerrar` (en el bloque de `SesionesORM` de §14.5) abre su propia transacción: el *logout* y «Cerrar las demás» llegan sin la de un *use case*, y el outbox exige una (módulo 85). Dentro de la de un *use case*, es un *savepoint*.

**Hacia el servicio de estadísticas, por Kafka.** `eventos` escucha la *signal* y guarda un mensaje en el outbox por cada sesión, en la misma transacción. Un *topic* nuevo, `gastos.sesiones`, **no compactado**: no es un estado que haya que reconstruir, porque un `sid` solo sirve los 10 minutos que dura un *access token*. Se borra por tiempo, con un día de margen por si el consumidor estuvo parado. El mensaje lleva el `sid` y `hasta` (cuándo caduca el último *access*), nada del usuario ni del dispositivo:

```diff
diff --git a/backend/eventos/domain/services/mensajes.py b/backend/eventos/domain/services/mensajes.py
--- a/backend/eventos/domain/services/mensajes.py
+++ b/backend/eventos/domain/services/mensajes.py
@@ -8,4 +8,5 @@ from eventos.domain.vo.mensaje import Mensaje
 MOVIMIENTOS = "gastos.movimientos"
 MEMBRESIAS = "gastos.membresias"
+SESIONES = "gastos.sesiones"  # módulo 92
 ESQUEMA = "1"  # versión del formato de los mensajes; viaja en la cabecera "esquema"
 
@@ -50,2 +51,9 @@ def membresia(hogar_id: int, usuario_id: int, rol: str, tipo: str = "membresia.g
 def membresia_eliminada(hogar_id: int, usuario_id: int) -> Mensaje:
     return Mensaje(MEMBRESIAS, _clave_membresia(hogar_id, usuario_id), "membresia.eliminada", None)
+
+
+# ── Sesiones cerradas (módulo 92): el servicio de estadísticas valida el JWT sin preguntar a Django ──
+def sesion_cerrada(sid: str, hasta) -> Mensaje:
+    """Sus access tokens dejan de valer ya. `hasta` (datetime): cuándo caduca el último; después, sobra recordarla.
+    Ni usuario ni dispositivo: solo el sid, que ya va dentro de cada token."""
+    return Mensaje(SESIONES, sid, "sesion.cerrada", {"sid": sid, "hasta": hasta.isoformat()})
diff --git a/backend/eventos/application/ports/i_outbox.py b/backend/eventos/application/ports/i_outbox.py
--- a/backend/eventos/application/ports/i_outbox.py
+++ b/backend/eventos/application/ports/i_outbox.py
@@ -6,4 +6,5 @@
 from abc import ABC, abstractmethod
 from collections.abc import Iterable
+from datetime import datetime
 
 
@@ -24,2 +25,6 @@ class IOutbox(ABC):
     @abstractmethod
     def membresia_borrada(self, hogar_id: int, usuario_id: int) -> None: ...
+
+    @abstractmethod
+    def sesion_cerrada(self, sid: str, hasta: datetime) -> None:
+        """Módulo 92: para que el servicio de estadísticas rechace ya sus access tokens."""
diff --git a/backend/eventos/infrastructure/messaging/outbox_django.py b/backend/eventos/infrastructure/messaging/outbox_django.py
--- a/backend/eventos/infrastructure/messaging/outbox_django.py
+++ b/backend/eventos/infrastructure/messaging/outbox_django.py
@@ -88,2 +88,5 @@ class OutboxDjango(IOutbox):
     def membresia_borrada(self, hogar_id: int, usuario_id: int) -> None:
         self._guardar(mensajes.membresia_eliminada(hogar_id, usuario_id))
+
+    def sesion_cerrada(self, sid: str, hasta) -> None:
+        self._guardar(mensajes.sesion_cerrada(sid, hasta))
diff --git a/backend/eventos/infrastructure/messaging/kafka.py b/backend/eventos/infrastructure/messaging/kafka.py
--- a/backend/eventos/infrastructure/messaging/kafka.py
+++ b/backend/eventos/infrastructure/messaging/kafka.py
@@ -4,5 +4,5 @@
 from django.conf import settings
 
-from eventos.domain.services.mensajes import MEMBRESIAS, MOVIMIENTOS
+from eventos.domain.services.mensajes import MEMBRESIAS, MOVIMIENTOS, SESIONES
 
 # ── Los topics (los crea `manage.py crear_topics`: el broker tiene desactivada la creación automática) ──
@@ -18,4 +18,8 @@ COMPACTADO = {
 }
 
+# Las sesiones cerradas no son un estado que reconstruir: un sid solo sirve los 10 minutos que dura un access token.
+# Topic normal (se borra por tiempo), con un día de margen por si el consumidor estuvo parado.
+POR_TIEMPO = {"cleanup.policy": "delete", "retention.ms": str(24 * 3600 * 1000)}
+
 TOPICS = {
     # 3 particiones: hasta 3 consumidores del mismo grupo leyendo en paralelo. El orden se garantiza
@@ -28,4 +32,5 @@ TOPICS = {
     # arrancar que existe. Se guardan 30 días: da tiempo a arreglar lo que falla y reintentarlos
     "estadisticas.aparcados": {"particiones": 1, "config": {"retention.ms": str(30 * 24 * 3600 * 1000)}},
+    SESIONES: {"particiones": 1, "config": POR_TIEMPO},  # módulo 92
 }
 
diff --git a/backend/eventos/infrastructure/signals/receivers.py b/backend/eventos/infrastructure/signals/receivers.py
--- a/backend/eventos/infrastructure/signals/receivers.py
+++ b/backend/eventos/infrastructure/signals/receivers.py
@@ -11,4 +11,5 @@ from eventos.infrastructure.messaging.outbox_django import OutboxDjango
 from finanzas.models import Categoria, Movimiento
 from hogares.models import Membresia
+from usuarios.infrastructure.signals.usuarios_signals import sesiones_cerradas
 
 _outbox = OutboxDjango()
@@ -46,2 +47,10 @@ def al_borrar_categoria(sender, instance, **kwargs):
     if ids := getattr(instance, "_movimientos_afectados", None):
         _outbox.movimientos_cambiados(ids)
+
+
+# Módulo 92: el servicio de estadísticas valida el access token con el JWKS, sin preguntar a Django. Las sesiones que
+# se cierran viajan por el outbox (gastos.sesiones), en la misma transacción que el cierre.
+@receiver(sesiones_cerradas, dispatch_uid="eventos_sesiones_cerradas")
+def al_cerrar_sesiones(sender, sids, hasta, **kwargs):
+    for sid in sids:
+        _outbox.sesion_cerrada(sid, hasta)
```

**El servicio de estadísticas** guarda cada `sid` en una tabla `sesiones_cerradas` hasta su `hasta` (al guardar una, borra las que ya han caducado: la tabla se queda en las de los últimos minutos), y la autenticación de la API la consulta después de validar el JWT. Es una consulta por petición a su propia base de datos, la misma que ya hace para los permisos del hogar. Las piezas nuevas siguen la estructura del módulo 89: un evento del dominio, un *command repository* para el consumidor y un *query service* para la API.

```python
# estadisticas/domain/events/sesion_cerrada_event.py — una sesión de Gastos que se ha cerrado (módulo 92)
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class SesionCerradaEvent:
    """Desde ya, sus access tokens no valen aquí. `hasta`: cuándo caduca el último que pudo emitirse; después ya no
    hace falta recordarla (el token caducado no pasa la validación del JWT)."""

    sid: str
    hasta: datetime
```

```python
# estadisticas/infrastructure/database/repositories/sesion_cerrada_command_repository_sql.py —
# ISesionCerradaCommandRepository con SQLAlchemy y PostgreSQL (módulo 92)
from datetime import datetime

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert

from estadisticas.domain.repositories.i_sesion_cerrada_command_repository import ISesionCerradaCommandRepository
from estadisticas.infrastructure.database.guardado import ejecutar_escritura
from estadisticas.infrastructure.database.models.sesion_cerrada_model import SesionCerradaModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class SesionCerradaCommandRepositorySQL(IDatabaseRepositorySQL, ISesionCerradaCommandRepository):
    async def guardar(self, sid: str, hasta: datetime) -> bool:
        # Las que ya han caducado sobran: la tabla se queda en las de los últimos minutos
        await ejecutar_escritura(self.sesion, delete(SesionCerradaModel).where(SesionCerradaModel.hasta < func.now()))
        sentencia = insert(SesionCerradaModel).values(sid=sid, hasta=hasta)
        sentencia = sentencia.on_conflict_do_update(  # cerrada dos veces (un reintento del relay): la fecha mayor
            index_elements=[SesionCerradaModel.sid],
            set_={"hasta": func.greatest(SesionCerradaModel.hasta, sentencia.excluded.hasta)},
        )
        await ejecutar_escritura(self.sesion, sentencia)
        return True
```

```python
# estadisticas/infrastructure/database/repositories/sesion_cerrada_query_service_sql.py —
# ISesionCerradaQueryService con SQLAlchemy (módulo 92)
from sqlalchemy import exists, func, select

from estadisticas.domain.repositories.i_sesion_cerrada_query_service import ISesionCerradaQueryService
from estadisticas.infrastructure.database.models.sesion_cerrada_model import SesionCerradaModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class SesionCerradaQueryServiceSQL(IDatabaseRepositorySQL, ISesionCerradaQueryService):
    async def cerrada(self, sid: str) -> bool:
        consulta = exists().where(SesionCerradaModel.sid == sid, SesionCerradaModel.hasta > func.now())
        return bool(await self.sesion.scalar(select(consulta)))
```

Los *ports* (`ISesionCerradaCommandRepository.guardar`, `ISesionCerradaQueryService.cerrada`), el modelo (`sid` y `hasta`, con índice en `hasta`) y la migración `0004_sesiones_cerradas.py` de Alembic son los de siempre. Lo que cambia en lo que ya había:

```diff
diff --git a/estadisticas/estadisticas/domain/enums/topic.py b/estadisticas/estadisticas/domain/enums/topic.py
--- a/estadisticas/estadisticas/domain/enums/topic.py
+++ b/estadisticas/estadisticas/domain/enums/topic.py
@@ -9,2 +9,3 @@ class Topic(StrEnum):
     MOVIMIENTOS = "movimientos"
     MEMBRESIAS = "membresias"
+    SESIONES = "sesiones"  # módulo 92: las sesiones cerradas, para rechazar ya sus access tokens
diff --git a/estadisticas/estadisticas/domain/services/interpretacion.py b/estadisticas/estadisticas/domain/services/interpretacion.py
--- a/estadisticas/estadisticas/domain/services/interpretacion.py
+++ b/estadisticas/estadisticas/domain/services/interpretacion.py
@@ -4,6 +4,7 @@
 # qué formato trae (este servicio entiende el "1"); la cabecera "version" es el id del evento en el outbox de
 # Django; un valor vacío (tombstone) es un borrado; la clave es el id del movimiento, o "hogar:usuario" en las
-# membresías.
+# membresías, o el sid en las sesiones (módulo 92).
 import json
+from datetime import datetime
 
 from estadisticas.domain.bo.membresia import Membresia
@@ -15,4 +16,5 @@ from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardad
 from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
 from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
+from estadisticas.domain.events.sesion_cerrada_event import SesionCerradaEvent
 from estadisticas.domain.exceptions.esquema_desconocido_exception import EsquemaDesconocidoException
 from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
@@ -45,4 +47,6 @@ def interpretar(topic: Topic | None, clave: str, valor: bytes | None, cabeceras:
                 return MembresiaEliminadaEvent(hogar_id, usuario_id, version)
             return MembresiaGuardadaEvent(Membresia(hogar_id, usuario_id, datos["rol"], version))
+        if topic is Topic.SESIONES:  # módulo 92: la clave es el sid
+            return SesionCerradaEvent(clave, datetime.fromisoformat(datos["hasta"]))
         return None
     except ERRORES_DE_FORMATO as e:
diff --git a/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py b/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
--- a/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
+++ b/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
@@ -26,8 +26,10 @@
 from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
 from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
+from estadisticas.domain.events.sesion_cerrada_event import SesionCerradaEvent
 from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
 from estadisticas.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
 from estadisticas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
 from estadisticas.domain.repositories.i_progreso_command_repository import IProgresoCommandRepository
+from estadisticas.domain.repositories.i_sesion_cerrada_command_repository import ISesionCerradaCommandRepository
 from estadisticas.domain.services.interpretacion import interpretar
 
@@ -47,4 +49,5 @@ class ProcesarLoteUseCase(IProcesarLoteUseCase):
         membresias: IMembresiaCommandRepository,
         progreso: IProgresoCommandRepository,
+        sesiones: ISesionCerradaCommandRepository,
         aparcados: IAparcados,
         trazas: ITrazas,
@@ -55,4 +58,5 @@ class ProcesarLoteUseCase(IProcesarLoteUseCase):
         self.membresias = membresias
         self.progreso = progreso
+        self.sesiones = sesiones
         self.aparcados = aparcados
         self.trazas = trazas
@@ -110,4 +114,6 @@ class ProcesarLoteUseCase(IProcesarLoteUseCase):
                 borrada = await self.membresias.eliminar(hogar_id, usuario_id, version)
                 return Resultado.BORRADO if borrada else Resultado.IGNORADO
+            case SesionCerradaEvent(sid, hasta):  # módulo 92
+                return Resultado.GUARDADO if await self.sesiones.guardar(sid, hasta) else Resultado.IGNORADO
             case None:
                 logger.warning("Topic desconocido: %s", m.topic)
diff --git a/estadisticas/estadisticas/infrastructure/api/dependencies/usuario_actual.py b/estadisticas/estadisticas/infrastructure/api/dependencies/usuario_actual.py
--- a/estadisticas/estadisticas/infrastructure/api/dependencies/usuario_actual.py
+++ b/estadisticas/estadisticas/infrastructure/api/dependencies/usuario_actual.py
@@ -3,4 +3,6 @@
 # Autenticación con el MISMO JWT que emite Django: el servicio comprueba la firma con la pública de Django y saca el
 # usuario del token, sin llamar a Django. Las claves (el JWKS de Django) se piden al composition root con Depends.
+# Módulo 92: tampoco pregunta a Django si la sesión sigue abierta; las cerradas llegan por Kafka (gastos.sesiones).
+from contextlib import AbstractAsyncContextManager
 from typing import Annotated
 
@@ -8,5 +10,7 @@
 from fastapi import Depends, HTTPException, status
 from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
+from starlette.concurrency import run_in_threadpool
 
+from estadisticas.domain.repositories.i_sesion_cerrada_query_service import ISesionCerradaQueryService
 from estadisticas.infrastructure import container
 
@@ -14,8 +18,14 @@ bearer = HTTPBearer(auto_error=False)
 
 
-def usuario_actual(
+SesionesCerradas = Annotated[
+    AbstractAsyncContextManager[ISesionCerradaQueryService], Depends(container.sesion_cerrada_query_service)
+]
+
+
+async def usuario_actual(
     credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
     claves: Annotated[jwt.PyJWKClient, Depends(container.claves_jwt)],
     emisor: Annotated[str, Depends(container.emisor_jwt)],
+    sesiones: SesionesCerradas,
 ) -> int:
     no_autenticado = HTTPException(
@@ -25,6 +35,7 @@ def usuario_actual(
         raise no_autenticado
     try:
-        # la clave del kid que trae el token, del JWKS de Django (módulo 90)
-        clave = claves.get_signing_key_from_jwt(credenciales.credentials).key
+        # La clave del kid que trae el token, del JWKS de Django (módulo 90). En el threadpool: con un kid nuevo,
+        # PyJWKClient descarga el JWKS con urllib (síncrono), y aquí pararía el event loop mientras tanto
+        clave = (await run_in_threadpool(claves.get_signing_key_from_jwt, credenciales.credentials)).key
         datos = jwt.decode(
             credenciales.credentials,
@@ -41,3 +52,10 @@ def usuario_actual(
     if datos["token_type"] != "access":  # un refresh token no sirve para llamar a la API
         raise no_autenticado
+    # Módulo 92: una sesión cerrada en Gastos (el logout, «Cerrar las demás», la contraseña cambiada) llega por
+    # Kafka (gastos.sesiones) y sus access tokens dejan de valer aquí, sin esperar a los 10 minutos de su vida
+    if sid := datos.get("sid"):
+        async with sesiones as s:  # su transacción, solo para esta comprobación
+            cerrada = await s.cerrada(str(sid))
+        if cerrada:
+            raise no_autenticado
     return int(datos["user_id"])
diff --git a/estadisticas/estadisticas/infrastructure/container.py b/estadisticas/estadisticas/infrastructure/container.py
--- a/estadisticas/estadisticas/infrastructure/container.py
+++ b/estadisticas/estadisticas/infrastructure/container.py
@@ -50,4 +50,5 @@ from estadisticas.application.reconstruir_proyeccion_use_cas
 from estadisticas.domain.repositories.i_membresia_query_service import IMembresiaQueryService
 from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
+from estadisticas.domain.repositories.i_sesion_cerrada_query_service import ISesionCerradaQueryService
 from estadisticas.infrastructure.clock.reloj_sistema import RelojSistema
 from estadisticas.infrastructure.database.repositories.membresia_command_repository_sql import (
@@ -63,4 +64,10 @@ from estadisticas.infrastructure.database.repositories.progr
 )
 from estadisticas.infrastructure.database.repositories.progreso_query_service_sql import ProgresoQueryServiceSQL
+from estadisticas.infrastructure.database.repositories.sesion_cerrada_command_repository_sql import (
+    SesionCerradaCommandRepositorySQL,
+)
+from estadisticas.infrastructure.database.repositories.sesion_cerrada_query_service_sql import (
+    SesionCerradaQueryServiceSQL,
+)
 from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL
 from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import UnidadDeTrabajoSQL
@@ -89,5 +96,5 @@ def emisor_jwt() -> str:
 
 
-# ── Query services que usa la API fuera de un use case (el permiso por hogar y la salud) ──
+# ── Query services que usa la API fuera de un use case (permisos, salud y sesiones cerradas) ──
 @asynccontextmanager
 async def _con_su_transaccion[T: IDatabaseRepositorySQL](servicio: T) -> AsyncIterator[T]:
@@ -104,4 +111,9 @@ def membresia_query_service() -> AbstractAsyncContextManager
 def progreso_query_service() -> AbstractAsyncContextManager[IProgresoQueryService]:
     return _con_su_transaccion(ProgresoQueryServiceSQL())
+
+
+def sesion_cerrada_query_service() -> AbstractAsyncContextManager[ISesionCerradaQueryService]:
+    """Módulo 92: la autenticación rechaza los access tokens de una sesión ya cerrada en Gastos."""
+    return _con_su_transaccion(SesionCerradaQueryServiceSQL())
 
 
@@ -132,13 +144,18 @@ def procesar_lote() -> IProcesarLoteUseCase:
     a = ajustes()
     movimientos, membresias = MovimientoCommandRepositorySQL(), MembresiaCommandRepositorySQL()
-    progreso = ProgresoCommandRepositorySQL()
+    progreso, sesiones = ProgresoCommandRepositorySQL(), SesionCerradaCommandRepositorySQL()
     return ProcesarLoteUseCase(
-        uow=UnidadDeTrabajoSQL(movimientos, membresias, progreso),  # los tres, en la misma transacción
+        uow=UnidadDeTrabajoSQL(movimientos, membresias, progreso, sesiones),  # todos, en la misma transacción
         movimientos=movimientos,
         membresias=membresias,
         progreso=progreso,
+        sesiones=sesiones,
         aparcados=AparcadosKafka(a.kafka_bootstrap_servers, a.topic_dlq),
         trazas=TrazasOTel(),
-        topics={a.topic_movimientos: Topic.MOVIMIENTOS, a.topic_membresias: Topic.MEMBRESIAS},
+        topics={
+            a.topic_movimientos: Topic.MOVIMIENTOS,
+            a.topic_membresias: Topic.MEMBRESIAS,
+            a.topic_sesiones: Topic.SESIONES,
+        },
     )
 
diff --git a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
--- a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
@@ -103,5 +103,5 @@ def ejecutar(parar: threading.Event, consumidor: Consumer |
     comprobar_topic(consumidor, a.topic_dlq)  # sin él, un mensaje venenoso no tendría dónde ir
     procesar = container.procesar_lote()  # el use case, montado por el composition root
-    consumidor.subscribe([a.topic_movimientos, a.topic_membresias])
+    consumidor.subscribe([a.topic_movimientos, a.topic_membresias, a.topic_sesiones])
     espera = 1.0
     # closing(): al salir, consumidor.close() avisa al grupo, y sus particiones pasan a otro sin esperar
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -15,4 +15,5 @@ class Ajustes(BaseSettings):
     topic_movimientos: str = "gastos.movimientos"
     topic_membresias: str = "gastos.membresias"
+    topic_sesiones: str = "gastos.sesiones"  # módulo 92: las sesiones cerradas
     topic_dlq: str = "estadisticas.aparcados"  # ejercicio 3: mensajes que no se pueden aplicar
     # Módulo 90: las claves públicas de Django, de su JWKS (con caché; un kid nuevo hace que se pidan otra vez)
diff --git a/estadisticas/estadisticas/domain/events/evento.py b/estadisticas/estadisticas/domain/events/evento.py
--- a/estadisticas/estadisticas/domain/events/evento.py
+++ b/estadisticas/estadisticas/domain/events/evento.py
@@ -1,3 +1,3 @@
-# estadisticas/domain/events/evento.py — cualquiera de los cuatro eventos que publica Gastos (módulo 89)
+# estadisticas/domain/events/evento.py — cualquiera de los eventos que publica Gastos (módulos 89 y 92)
 #
 # Un alias de tipo (una unión), no una clase: el use case los distingue con `match` (PEP 634).
@@ -6,4 +6,11 @@ from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardad
 from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
 from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
+from estadisticas.domain.events.sesion_cerrada_event import SesionCerradaEvent
 
-Evento = MovimientoGuardadoEvent | MovimientoEliminadoEvent | MembresiaGuardadaEvent | MembresiaEliminadaEvent
+Evento = (
+    MovimientoGuardadoEvent
+    | MovimientoEliminadoEvent
+    | MembresiaGuardadaEvent
+    | MembresiaEliminadaEvent
+    | SesionCerradaEvent  # módulo 92
+)
diff --git a/estadisticas/estadisticas/infrastructure/database/metadata.py b/estadisticas/estadisticas/infrastructure/database/metadata.py
--- a/estadisticas/estadisticas/infrastructure/database/metadata.py
+++ b/estadisticas/estadisticas/infrastructure/database/metadata.py
@@ -6,4 +6,5 @@
 from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
 from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
+from estadisticas.infrastructure.database.models.sesion_cerrada_model import SesionCerradaModel
 from estadisticas.infrastructure.database.models.version_borrada_model import VersionBorradaModel
 from estadisticas.infrastructure.database.sql.base import Base
@@ -16,4 +17,5 @@ __all__ = [
     "MovimientoModel",
     "ProgresoModel",
+    "SesionCerradaModel",
     "VersionBorradaModel",
 ]
```

**`usuario_actual` pasa a ser `async def`**, porque ahora consulta la base de datos con la `AsyncSession` (módulo 89): `async with sesiones as s:` abre una transacción solo para esa comprobación. La descarga del JWKS sigue siendo síncrona (PyJWKClient usa urllib), así que va con `await run_in_threadpool(...)`: con un `kid` nuevo, esa descarga pararía el *event loop* si se hiciera dentro del `async def`.

Mientras Kafka o el consumidor estén parados, el servicio vuelve a aceptar esos *access* hasta que caducan (el máximo de antes, 10 minutos): es un sistema que se pone al día, no una consulta síncrona a Django. Para un servicio de estadísticas de solo lectura, ese es el equilibrio razonable. Uno que hiciera pagos preguntaría a Django (*token introspection*, RFC 7662) en cada petición.

**Hacia los WebSocket.** El *ticket* guarda el `sid` de la sesión que lo pide, el *consumer* se une a un grupo de esa sesión y, al confirmarse el cierre, `notificaciones` manda a ese grupo la orden de cerrar (código 4401, como un *ticket* que no vale). Si la sesión se cierra en los 30 segundos entre pedir el *ticket* y conectar, el aviso llegaría antes de que el socket esté en el grupo: por eso el *middleware* también mira, al conectar, si la sesión está cerrada (con `sesion_cerrada` de `api/sessions/peticion.py`, la misma consulta a Redis que `JWTConSesion`).

```diff
diff --git a/backend/notificaciones/infrastructure/websocket/middleware.py b/backend/notificaciones/infrastructure/websocket/middleware.py
--- a/backend/notificaciones/infrastructure/websocket/middleware.py
+++ b/backend/notificaciones/infrastructure/websocket/middleware.py
@@ -1,3 +1,3 @@
-# notificaciones/infrastructure/websocket/middleware.py — el ticket de un solo uso que autentica el WebSocket (módulos 76 y 88)
+# notificaciones/infrastructure/websocket/middleware.py — el ticket de un solo uso que autentica el WebSocket (módulos 76, 88 y 92)
 import secrets
 from urllib.parse import parse_qs
@@ -9,19 +9,22 @@ from django.contrib.auth.models import AnonymousUser
 from django.core.cache import cache
 
+from usuarios.infrastructure.api.sessions.peticion import sesion_cerrada
+
 DURACION_TICKET = 30  # segundos
 
 
-def crear_ticket(usuario) -> str:
-    """Un ticket de un solo uso y 30 s de vida para abrir el WebSocket (en vez del JWT en la URL)."""
+def crear_ticket(usuario, sid: str | None = None) -> str:
+    """Un ticket de un solo uso y 30 s de vida para abrir el WebSocket (en vez del JWT en la URL). Módulo 92: con el
+    sid de la sesión que lo pide, para cerrar el socket cuando se cierre la sesión."""
     ticket = secrets.token_urlsafe(32)
-    cache.set(f"ws-ticket:{ticket}", usuario.pk, timeout=DURACION_TICKET)
+    cache.set(f"ws-ticket:{ticket}", {"usuario": usuario.pk, "sid": sid}, timeout=DURACION_TICKET)
     return ticket
 
 
-async def _consumir_ticket(ticket: str) -> int | None:
+async def _consumir_ticket(ticket: str) -> dict | None:
     clave = f"ws-ticket:{ticket}"
-    usuario_id = await cache.aget(clave)
-    if usuario_id is not None and await cache.adelete(clave):  # adelete devuelve False si otro lo consumió antes
-        return usuario_id
+    datos = await cache.aget(clave)
+    if datos is not None and await cache.adelete(clave):  # adelete devuelve False si otro lo consumió antes
+        return datos
     return None
 
@@ -35,5 +38,11 @@ class TicketAuthMiddleware(BaseMiddleware):
     async def __call__(self, scope, receive, send):
         ticket = parse_qs(scope["query_string"].decode()).get("ticket", [""])[0]
-        usuario_id = await _consumir_ticket(ticket) if ticket else None
-        scope["user"] = await _usuario(usuario_id) if usuario_id else AnonymousUser()
+        datos = await _consumir_ticket(ticket) if ticket else None
+        sid = datos["sid"] if datos else None
+        # Módulo 92: la sesión se pudo cerrar en los 30 s entre pedir el ticket y conectar (el aviso a su grupo
+        # llegaría antes de que el socket esté en él): se comprueba aquí
+        if datos is None or (sid and await database_sync_to_async(sesion_cerrada)(sid)):
+            scope["user"], scope["sid"] = AnonymousUser(), None
+        else:
+            scope["user"], scope["sid"] = await _usuario(datos["usuario"]), sid
         return await super().__call__(scope, receive, send)
diff --git a/backend/notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py b/backend/notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py
--- a/backend/notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py
+++ b/backend/notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py
@@ -1,3 +1,3 @@
-# notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py — el ticket del WebSocket (módulos 76, 86 y 88)
+# notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py — el ticket del WebSocket (módulos 76, 86, 88 y 92)
 from django.conf import settings
 from drf_spectacular.utils import extend_schema
@@ -8,4 +8,5 @@ from rest_framework.views import APIView
 from notificaciones.infrastructure.api.v1.serializers.ticket_ws_serializer import TicketWsSerializer
 from notificaciones.infrastructure.websocket.middleware import DURACION_TICKET, crear_ticket
+from usuarios.infrastructure.api.sessions.peticion import sid_de
 
 
@@ -16,5 +17,5 @@ class TicketWebSocketView(APIView):
     def post(self, request, *args, **kwargs):
         datos = {
-            "ticket": crear_ticket(request.user),
+            "ticket": crear_ticket(request.user, sid_de(request)),  # módulo 92: el sid, para cerrarlo con su sesión
             "caduca_en": DURACION_TICKET,
             # Módulo 86: con el frontend en Vercel, el socket va directo a la API (Vercel no reenvía WebSockets).
diff --git a/backend/notificaciones/infrastructure/websocket/consumers.py b/backend/notificaciones/infrastructure/websocket/consumers.py
--- a/backend/notificaciones/infrastructure/websocket/consumers.py
+++ b/backend/notificaciones/infrastructure/websocket/consumers.py
@@ -1,3 +1,3 @@
-# notificaciones/infrastructure/websocket/consumers.py — adapter de entrada: el WebSocket (módulos 76 y 88)
+# notificaciones/infrastructure/websocket/consumers.py — adapter de entrada: el WebSocket (módulos 76, 88 y 92)
 from channels.db import database_sync_to_async
 from channels.generic.websocket import AsyncJsonWebsocketConsumer
@@ -23,4 +23,6 @@ class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
         estado = await self._estado_inicial(usuario.pk)
         self.grupos = [grupos.de_usuario(usuario.pk), *(grupos.de_hogar(h) for h in estado.hogares)]
+        if sid := self.scope.get("sid"):  # módulo 92: cerrar la sesión cierra este socket
+            self.grupos.append(grupos.de_sesion(sid))
         for grupo in self.grupos:
             await self.channel_layer.group_add(grupo, self.channel_name)
@@ -48,4 +50,7 @@ class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
         await self.close(code=4000)  # el cliente reconecta y recibe los grupos actualizados
 
+    async def sesion_cerrada(self, evento):
+        await self.close(code=4401)  # módulo 92: como un ticket que no vale; el cliente ya no tiene sesión
+
     @database_sync_to_async
     def _estado_inicial(self, usuario_id):
diff --git a/backend/notificaciones/infrastructure/realtime/grupos.py b/backend/notificaciones/infrastructure/realtime/grupos.py
--- a/backend/notificaciones/infrastructure/realtime/grupos.py
+++ b/backend/notificaciones/infrastructure/realtime/grupos.py
@@ -6,2 +6,7 @@ def de_usuario(usuario_id: int) -> str:
 def de_hogar(hogar_id: int) -> str:
     return f"hogar_{hogar_id}"
+
+
+def de_sesion(sid: str) -> str:
+    """Módulo 92: los sockets abiertos desde una sesión, para cerrarlos cuando se cierra."""
+    return f"sesion_{sid}"
diff --git a/backend/notificaciones/infrastructure/realtime/tiempo_real.py b/backend/notificaciones/infrastructure/realtime/tiempo_real.py
--- a/backend/notificaciones/infrastructure/realtime/tiempo_real.py
+++ b/backend/notificaciones/infrastructure/realtime/tiempo_real.py
@@ -55,2 +55,7 @@ def avisar_cambio_de_grupos(usuario_id: int) -> None:
     """La membresía cambió: el consumer se cierra para que el cliente reconecte con los grupos nuevos."""
     emitir_a_usuario(usuario_id, "grupos.cambiados", {})
+
+
+def cerrar_sockets_de_sesion(sid: str) -> None:
+    """Módulo 92: la sesión se ha cerrado; sus sockets abiertos, también (el ticket solo se comprueba al conectar)."""
+    _enviar(grupos.de_sesion(sid), {"type": "sesion.cerrada"})
diff --git a/backend/notificaciones/infrastructure/signals/receivers.py b/backend/notificaciones/infrastructure/signals/receivers.py
--- a/backend/notificaciones/infrastructure/signals/receivers.py
+++ b/backend/notificaciones/infrastructure/signals/receivers.py
@@ -26,8 +26,13 @@ from notificaciones.application.notificar_use_case.dtos.notificar_input_dto impo
 from notificaciones.domain.enums.tipo_notificacion import TipoNotificacion as T
 from notificaciones.infrastructure import container
-from notificaciones.infrastructure.realtime.tiempo_real import avisar_cambio_de_grupos, emitir_a_hogar
+from notificaciones.infrastructure.realtime.tiempo_real import (
+    avisar_cambio_de_grupos,
+    cerrar_sockets_de_sesion,
+    emitir_a_hogar,
+)
 from notificaciones.infrastructure.tasks.emitir_evento_hogar_task import emitir_evento_hogar
 from tickets.infrastructure.signals.tickets_signals import ticket_terminado
 from tickets.models import Ticket
+from usuarios.infrastructure.signals.usuarios_signals import sesiones_cerradas
 
 
@@ -183,2 +188,13 @@ def al_generar_informe(sender, informe, **kwargs):
         enlace=f"/hogares/{informe.hogar_id}/informes",
     )
+
+
+# ── Sesiones (módulo 92) ──
+@receiver(sesiones_cerradas, dispatch_uid="notif_sesiones_cerradas")
+def al_cerrar_sesiones(sender, sids, **kwargs):
+    # Al confirmarse el cierre: el socket de una sesión cerrada no sigue recibiendo los avisos de los hogares
+    def cerrar_sockets():
+        for sid in sids:
+            cerrar_sockets_de_sesion(sid)
+
+    transaction.on_commit(cerrar_sockets)
```

**Desactivar una cuenta** desde el *backoffice* también cierra todas sus sesiones. Django ya rechaza sus *access* (el usuario está inactivo), pero el servicio de estadísticas y un WebSocket abierto no lo saben si nadie se lo dice. Un *use case* más en las cuentas, que el *backoffice* llama por su *container* (como el *authorization server* llama a `obtener_factores`):

```python
# usuarios/application/cerrar_todas_las_sesiones_use_case/cerrar_todas_las_sesiones_use_case.py — todas las sesiones
# de una cuenta, fuera (módulo 92)
from usuarios.application.cerrar_todas_las_sesiones_use_case.dtos.cerrar_todas_las_sesiones_input_dto import (
    CerrarTodasLasSesionesInputDTO,
)
from usuarios.application.cerrar_todas_las_sesiones_use_case.i_cerrar_todas_las_sesiones_use_case import (
    ICerrarTodasLasSesionesUseCase,
)
from usuarios.application.ports.i_sesiones import ISesiones


class CerrarTodasLasSesionesUseCase(ICerrarTodasLasSesionesUseCase):
    """Lo pide soporte al desactivar una cuenta (el backoffice). Sus access tokens ya los rechaza Django (el usuario
    está inactivo), pero no el servicio de estadísticas ni un WebSocket abierto: cerrar las sesiones se lo cuenta."""

    def __init__(self, *, sesiones: ISesiones):
        self.sesiones = sesiones

    def ejecutar(self, entrada: CerrarTodasLasSesionesInputDTO) -> None:
        self.sesiones.cerrar_todas(entrada.usuario_id)
```

```diff
--- a/backend/backoffice/infrastructure/api/v1/views/usuario_soporte_viewset.py
+++ b/backend/backoffice/infrastructure/api/v1/views/usuario_soporte_viewset.py
@@ class UsuarioSoporteViewSet
         usuario = serializer.save()
         # un usuario desactivado deja de poder usar su access token en la siguiente petición:
-        # JWTAuthentication rechaza a los usuarios inactivos (módulo 35)
+        # JWTAuthentication rechaza a los usuarios inactivos (módulo 35). Pero el servicio de estadísticas y un
+        # WebSocket abierto no preguntan a Django en cada petición: sus sesiones, cerradas, se lo cuentan (módulo 92)
+        if antes["is_active"] and not usuario.is_active:
+            cuentas.cerrar_todas_las_sesiones().ejecutar(CerrarTodasLasSesionesInputDTO(usuario.pk))
```

En la SPA no cambia nada: con un 4401, `TiempoReal` pide otro *ticket*; el *access* ya no vale, el *refresh* tampoco, y la sesión de la SPA se cierra como con cualquier otra petición.

Los tests: `test_ver_las_sesiones_y_cerrar_las_demas` comprueba también el mensaje del outbox; `test_cerrar_la_sesion_cierra_su_socket_y_no_los_demas`, `test_un_ticket_de_una_sesion_ya_cerrada_no_abre_el_socket` y `test_desactivar_la_cuenta_cierra_sus_sockets` (`notificaciones/tests/infrastructure/websocket/test_consumers.py`), los sockets; y en el servicio de estadísticas, `test_el_access_de_una_sesion_cerrada_ya_no_vale` (la API), `test_sesiones_cerradas_sql` (el repositorio), `test_una_sesion_cerrada` (la interpretación del mensaje) y `test_una_sesion_cerrada_se_recuerda_hasta_que_caducan_sus_tokens` (el *use case*). Lo que no prueban es el viaje por un Kafka de verdad: como los demás *topics*, eso lo cubre la prueba de extremo a extremo del módulo 85.

---

## 17. Una ejecución real

Con el *backend* de los E2E (`preparar_e2e` y uvicorn en el 8000 con `config.settings.e2e`) y curl, haciéndose pasar por Chrome en macOS. Lo que sigue son las peticiones y sus respuestas, una a una; el secreto y los códigos se calculan con pyotp.

**1. Entrar con la contraseña (la cuenta aún no tiene MFA) y activar el TOTP.** La URI del QR, y los diez códigos de recuperación, una vez:

```text
otpauth://totp/Gastos:mfa%40example.com?secret=…&issuer=Gastos
10 códigos, p. ej. 3HS3-…
```

**2. Salir y entrar otra vez.** La contraseña es buena, pero no hay sesión: hay un segundo paso. El cuerpo dice con qué se puede dar (no tiene *passkeys*); la clave, en una *cookie* que JavaScript no ve y que solo viaja a `/api/v1/auth/`, cinco minutos:

```text
HTTP/1.1 200 OK
Set-Cookie: mfa=…; HttpOnly; Max-Age=300; Path=/api/v1/auth/; SameSite=Strict; Secure
{"segundo_factor":["totp","recuperacion"]}
```

**3. El segundo paso**, con el código del paso siguiente (el actual ya se usó al activar). Ahora sí: el *refresh*, la *cookie* del dispositivo (400 días; `SameSite=None` por la vuelta de Apple) y la del pendiente, borrada:

```text
HTTP/1.1 200 OK
Set-Cookie: refresh=…; HttpOnly; Max-Age=604800; Path=/api/v1/auth/; SameSite=Strict; Secure
Set-Cookie: dispositivo=…; HttpOnly; Max-Age=34560000; Path=/api/; SameSite=None; Secure
Set-Cookie: mfa=""; Max-Age=0; Path=/api/v1/auth/; SameSite=Strict
```

**4. El mismo código, en otro inicio de sesión** (la contraseña otra vez, otro pendiente, y el código aún dentro de su ventana):

```text
{"type":"validacion","title":"Los datos enviados no son válidos.","status":400,"detail":null,"errors":{"codigo":["El código no es correcto o ya se ha usado."]},"request_id":"…"}  (400)
```

**5. El *access token* lleva el `sid`** de su sesión:

```text
{'token_type': 'access', 'user_id': '3', 'sid': '4e1b1aba-fd62-470b-82ff-87f15d12b3a0'}
```

**6. El *step-up*.** El *endpoint* `e2e/sesiones/envejecer` (solo existe en los E2E) hace que la sesión se autenticara "hace una hora". Pedir el reto para registrar una *passkey* es una acción sensible: 401 con el reto del RFC 9470. El diálogo pregunta con qué se puede confirmar (con MFA, solo el TOTP: no hay *passkeys*). Se confirma, y **la misma petición, con el mismo *access token***, funciona:

```text
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="api", error="insufficient_user_authentication", error_description="A more recent authentication is required", max_age="300"
{"type":"reautenticacion_requerida","title":"Por seguridad, confirma que eres tú para hacer esto.","status":401,"detail":{"max_age":300},"errors":null,"request_id":"…"}
{"factores":["totp"],"proveedores":[],"max_age":300}
reautenticar: 204
(200) rp: {'name': 'Gastos', 'id': 'localhost'} residentKey: required
```

**7. «Sesiones»**: la red aproximada, el dispositivo reconocible y con qué factores se abrió (la del paso 1 se cerró con el *logout*):

```json
[
    {
        "sid": "…",
        "canal": "spa",
        "dispositivo": "Chrome en macOS",
        "ip": "127.0.0.0/24",
        "creada": "2026-10-23T07:53:55.778746+02:00",
        "ultimo_uso": "2026-10-23T07:53:55.778746+02:00",
        "factores": [
            "contrasena",
            "totp"
        ],
        "actual": true
    }
]
```

---

## 18. import-linter y `docs/arquitectura.md`

Tres cambios en los contratos: pyotp, webauthn, segno y cryptography se añaden a lo que el núcleo no puede importar; `infrastructure.mfa` entra en el contrato de capas (al nivel de los demás *adapters* de salida); y un contrato nuevo, **`usuarios-mfa`**, deja la criptografía del segundo factor en un solo sitio. Además, `api/authentication/`, `api/permissions/` y `api/sessions/` pasan a ser lo que las demás apps pueden importar de `usuarios` (como la autenticación y los permisos de `oauth`), y los *adapters* nuevos quedan protegidos.

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -35,8 +35,10 @@ dependencies = [
     "pillow>=13.0.0",
     "psycopg[binary,pool]>=3.3.6",
+    "pyotp>=2.10.0",
     "pypdfium2>=5.14.0",
     "pytesseract>=0.3.13",
     "python-json-logger>=4.2.0",
     "redis[hiredis]>=8.1.0",
+    "segno>=1.6.6",
     "sentry-sdk>=2.72.0",
     "tenacity>=9.2.1",
@@ -44,4 +46,5 @@ dependencies = [
     "uvicorn[standard]>=0.54.0",
     "weasyprint>=70.0",
+    "webauthn>=3.0.1",
     "whitenoise>=6.12.0",
 ]
@@ -99,5 +102,5 @@ name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de
 type = "forbidden"
 source_modules = ["*.domain", "*.application"]
-forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc"]
+forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc", "pyotp", "webauthn", "segno", "cryptography"]
 
 [[tool.importlinter.contracts]]
@@ -122,5 +125,5 @@ layers = [
     "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
-    "(infrastructure.database) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
     "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
@@ -209,4 +212,15 @@ forbidden_modules = ["authlib", "joserfc", "httpx"]
 allow_indirect_imports = true
 
+# ── Módulo 92: TOTP, WebAuthn y el QR, solo en infrastructure/mfa ──
+# La criptografía del segundo factor (RFC 6238, las ceremonias de WebAuthn) vive en sus adapters: una view, un
+# repositorio o un use case no comprueban firmas ni códigos por su cuenta (lo hacen a través del port).
+[[tool.importlinter.contracts]]
+id = "usuarios-mfa"
+name = "Solo infrastructure/mfa habla TOTP y WebAuthn"
+type = "forbidden"
+source_modules = ["usuarios.infrastructure.container", "usuarios.infrastructure.api", "usuarios.infrastructure.database", "usuarios.infrastructure.auth", "usuarios.infrastructure.cache", "usuarios.infrastructure.providers"]
+forbidden_modules = ["pyotp", "webauthn", "segno"]
+allow_indirect_imports = true
+
 # ── Ejercicio 2 del módulo 88: los procesos no se conocen entre sí ──
 # Tickets, importaciones e informes trabajan sobre finanzas y hogares, y avisan por sus signals; ninguno importa a
@@ -223,6 +237,8 @@ modules = ["tickets", "importaciones", "informes"]
 # services (database/repositories/*_query_service_orm.py); sus signals (el contrato de sus avisos); de hogares, la
 # base de las vistas anidadas (api/base), y de oauth, la autenticación y los permisos de la API (api/authentication,
-# api/permissions, api/views/acepta_oauth.py). El resto de sus adapters solo los importa ella (y config, que monta las URLs
-# y el ASGI). El adapter que habla con OTRA app (infrastructure/finanzas/: el anti-corruption layer) también es suyo.
+# api/permissions, api/views/acepta_oauth.py); de usuarios (módulo 92), la autenticación de las sesiones, el step-up y
+# la sesión de las páginas del authorization server (api/authentication, api/permissions, api/sessions). El resto de
+# sus adapters solo los importa ella (y config, que monta las URLs y el ASGI). El adapter que habla con OTRA app
+# (infrastructure/finanzas/: el anti-corruption layer) también es suyo.
 
 [[tool.importlinter.contracts]]
@@ -353,8 +369,13 @@ protected_modules = [
     "usuarios.infrastructure.auth",
     "usuarios.infrastructure.cache",
+    "usuarios.infrastructure.database.cifrado",
     "usuarios.infrastructure.database.models",
     "usuarios.infrastructure.database.repositories.cuenta_command_repository_orm",
     "usuarios.infrastructure.database.repositories.identidad_command_repository_orm",
+    "usuarios.infrastructure.database.repositories.passkey_command_repository_orm",
+    "usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm",
+    "usuarios.infrastructure.database.services",
     "usuarios.infrastructure.messaging",
+    "usuarios.infrastructure.mfa",
     "usuarios.infrastructure.providers",
     "usuarios.infrastructure.tasks",
```

```text
Contracts: 26 kept, 0 broken.
```

Y la documentación de arquitectura, con la regla nueva y la fila de "Sesiones, MFA y *step-up*" en las convenciones:

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -68,11 +68,13 @@ Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que fi
 | `infrastructure/finanzas/` | El *adapter* hacia OTRA app (*anti-corruption layer*): `gastos_en_finanzas.py` → `GastosEnFinanzas(IGastos)`, `movimientos_en_finanzas.py` → `MovimientosEnFinanzas(IMovimientos)`, `datos_del_informe_en_finanzas.py` → `DatosDelInformeEnFinanzas(IDatosDelInforme)` | tickets, importaciones, informes |
 | `infrastructure/ocr/`, `ia/`, `lectores/`, `pdf/` | *Adapters* de salida a servicios externos: `LectorTesseract`, `ExtractorIA` (con su cliente, sus *serializers* de validación y sus excepciones), `LectorDeArchivos` (CSV y PDF de cualquier banco), `MaquetadorWeasyPrint` | tickets, importaciones, informes |
-| `infrastructure/auth/` | Lo que ya resuelve Django detrás de un port: `PoliticaDeContrasenasDjango`, `SesionesSimpleJWT`, `EnlacesDjango`, `TokensSimpleJWT` | usuarios |
-| `infrastructure/providers/`, `cache/` | El social login (módulo 91): un *adapter* por proveedor de identidad (`Google`, `GitHub`, `Apple` sobre `ProveedorOIDC` y `ClienteOAuth`, con Authlib y joserfc) y `ProveedoresConfigurados(IProveedores)`; la transacción entre la ida y la vuelta, en la caché (`TransaccionesEnCache`) | usuarios |
+| `infrastructure/auth/` | Lo que ya resuelve Django detrás de un port: `PoliticaDeContrasenasDjango`, `EnlacesDjango`, `TokensSimpleJWT` | usuarios |
+| `infrastructure/providers/`, `cache/` | El social login (módulo 91): un *adapter* por proveedor de identidad (`Google`, `GitHub`, `Apple` sobre `ProveedorOIDC` y `ClienteOAuth`, con Authlib y joserfc) y `ProveedoresConfigurados(IProveedores)`; la transacción entre la ida y la vuelta, en la caché (`TransaccionesEnCache`; desde el módulo 92, también el login a medias y los retos de WebAuthn: `PendientesEnCache`, `RetosEnCache`) | usuarios |
+| `infrastructure/mfa/` | El segundo factor (módulo 92): TOTP con pyotp (`TotpPyotp`), las passkeys con py_webauthn (`WebAuthnDuo`) y el QR del alta (`CodigoQrSegno`). Los secretos TOTP se cifran en `database/cifrado.py`; las sesiones y los códigos de recuperación son *adapters* de BD que no son repositorios (`database/services/`: `SesionesORM`, `CodigosDeRecuperacionORM`) | usuarios |
+| `infrastructure/api/{authentication,permissions,sessions}/` | Lo que usuarios ofrece a las demás apps (módulo 92): `JWTConSesion` (el access de una sesión cerrada ya no vale), `AutenticacionReciente` (el *step-up*) y la sesión de Django de las páginas del *authorization server* atada a su sesión de Gastos | usuarios |
 | `infrastructure/websocket/` | Adapter de entrada de Channels: `consumers.py`, `middleware.py` (el ticket de un solo uso), `origenes.py`, `routing.py` | notificaciones |
 | `infrastructure/realtime/`, `i18n/` | *Adapters* de salida: la *channel layer* (`tiempo_real.py`, `grupos.py`) y `TraductorDjango(ITraductor)` | notificaciones |
 | `infrastructure/metrics/` | Métricas de negocio de OpenTelemetry (*gauges* que leen un use case de consulta) | tickets, eventos |
 | `infrastructure/messaging/` + `relay/` | El *outbox* (`OutboxDjango(IOutbox)`), Kafka (`BrokerKafka(IBroker)`) y el *relay* que publica los pendientes | eventos |
-| `infrastructure/web/` | Adapter de entrada con páginas de Django: el login y el consentimiento del *authorization server* (`views/`, `urls.py`, `templates/`) y los *endpoints* de django-oauth-toolkit (módulo 90) | oauth |
+| `infrastructure/web/` | Adapter de entrada con páginas de Django: el login, el segundo factor (módulo 92) y el consentimiento del *authorization server* (`views/`, `urls.py`, `templates/`, y `middleware/`: su sesión sigue a la de Gastos) y los *endpoints* de django-oauth-toolkit (módulo 90) | oauth |
 | `infrastructure/server/`, `crypto/` | Lo que se enchufa en los ajustes de django-oauth-toolkit (`ValidadorGastos`, `ScopesPorCliente`, los generadores de tokens) y la clave que firma los ID tokens | oauth |
 | `infrastructure/api/{authentication,permissions,views}/` | La API como *resource server*: `AutenticacionOAuth`, `ScopeRequerido`, `EsServicio` y el *mixin* `AceptaOAuth`, que usan las views de las demás apps | oauth |
@@ -141,5 +143,5 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
    `infrastructure.relay` → `infrastructure.container` → `infrastructure.messaging | infrastructure.finanzas |
    infrastructure.server | infrastructure.providers` → `infrastructure.cache | infrastructure.realtime` → `infrastructure.database | auth |
-   crypto | ocr | ia | lectores | pdf | i18n | signals.<app>_signals` → `application` → `domain`. Nunca hacia
+   crypto | mfa | ocr | ia | lectores | pdf | i18n | signals.<app>_signals` → `application` → `domain`. Nunca hacia
    arriba.
 3. `core.domain` y `core.application` no importan ninguna app.
@@ -151,9 +153,14 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
    (`database/repositories/*_query_service_orm.py`), sus signals (`signals/<app>_signals.py`); de hogares,
    `api/base/` (la base de las vistas anidadas), y de oauth, `api/authentication/`, `api/permissions/` y
-   `api/views/acepta_oauth.py` (la autenticación OAuth y los scopes de la API). El ACL (`infrastructure/finanzas/`) también es de su app. `config`
-   monta las URLs y el ASGI.
+   `api/views/acepta_oauth.py` (la autenticación OAuth y los scopes de la API); de usuarios (módulo 92),
+   `api/authentication/`, `api/permissions/` y `api/sessions/` (el JWT con su sesión, el *step-up* y la sesión de
+   Django del *authorization server*). El ACL (`infrastructure/finanzas/`) también es de su app. `config` monta las
+   URLs y el ASGI.
 6. (Módulo 91) En `usuarios`, solo `infrastructure/providers` importa Authlib, joserfc o httpx: ninguna view,
    repositorio o *adapter* de cuentas habla directamente con Google, GitHub o Apple (ni toca sus tokens). Authlib y
    joserfc, además, prohibidos en todos los núcleos (regla 1).
+7. (Módulo 92) En `usuarios`, solo `infrastructure/mfa` importa pyotp, webauthn (py_webauthn) o segno: las firmas de
+   las passkeys y los códigos TOTP se comprueban detrás de sus ports (`IWebAuthn`, `ITotp`), en un solo sitio. Esas
+   librerías y `cryptography`, además, prohibidas en todos los núcleos (regla 1).
 
 Una app nueva se añade a `root_packages`, a `containers` del contrato de capas y con sus contratos 4 y 5.
@@ -269,4 +276,5 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | Entre apps | Una app pide a otra con el contenedor de la otra, desde su `infrastructure/finanzas/` (*anti-corruption layer*), que traduce a sus propios tipos (un ticket habla de su `total`; finanzas, de un `importe` negativo). Escribir en las tablas de otra app con el ORM está prohibido; leerlas, con sus modelos o sus query services, no. |
 | Social login (módulo 91) | Gastos es el cliente (Relying Party) y el patrón es BFF: Django hace la ida y la vuelta, canjea el code con su secreto y valida el ID token; los tokens del proveedor no salen del *adapter*. Port `IProveedorIdentidad` (un *adapter* por proveedor) que devuelve un `PerfilExterno` ya comprobado; la identidad es (proveedor, `sub`), nunca el email. `CompletarLoginSocialUseCase` decide (dominio: `decidir_entrada`, `decidir_vinculo`) e `IniciarSesionUseCase` emite los tokens de la SPA: es el único sitio donde se abre una sesión, también tras la contraseña (renovarlos en una sesión abierta, el refresh o cambiar la contraseña, va aparte). |
+| Sesiones, MFA y *step-up* (módulo 92) | `IniciarSesionUseCase` es el único sitio donde se abre una sesión (SPA o *authorization server*, contraseña, proveedor o passkey): con MFA activo y un primer factor que no basta, devuelve un `SegundoFactorPendienteOutputDTO` (clave en una cookie HttpOnly o en la sesión de Django del AS) y la sesión la abre `CompletarSegundoFactorUseCase`; los dos terminan en `AperturaDeSesion` (`application/shared/`). Cada sesión tiene nombre (`sid` en el refresh y el access de simplejwt; en la sesión de Django del AS) y una fila `Sesion` con sus factores, su `autenticada` (el auth_time), su caducidad y el jti de su refresh vigente: solo ese la renueva, y uno ya rotado que vuelve la cierra (detección de reutilización, RFC 9700); la base de datos no guarda ningún refresh token. Las acciones sensibles llevan `AutenticacionReciente` (*step-up*, RFC 9470); `ReautenticarUseCase` renueva el momento sin tokens nuevos. El secreto TOTP se cifra en el repositorio (MultiFernet, `MFA_CLAVES`); los códigos de recuperación, con PBKDF2 (selector + verificador). |
 | Actor de un proceso | `Actor.sistema(en_nombre_de=usuario_id)` en tareas que trabajan para alguien (lo creado queda a su nombre); `Actor.soporte(usuario_id)` en el backoffice (rol ADMIN en cualquier hogar, auditado con su usuario). |
 | Escrituras sin use case | Movimientos, presupuestos, categorías y membresías tienen eventos que solo publica el use case. Sus receivers de `post_save`/`post_delete` son una alarma (`vigilar`, en `core/infrastructure/signals/red_de_seguridad.py`): lanzan `EscrituraSinCasoDeUsoException` con `EXIGIR_CASOS_DE_USO=True` (dev, tests, E2E) y en producción dejan un error en el log. El repositorio marca lo que guarda (`publicados_por_caso_de_uso`) y lo que escribe en bloque va dentro de `en_un_caso_de_uso()`; los datos de partida de un test (factories), dentro de `escrituras_directas()`. |
@@ -296,5 +304,5 @@ apps) sin PostgreSQL.
 | finanzas | movimientos, categorías, presupuestos, cuentas (al borrar) | — | su contenedor (también `apuntar_movimientos`, `conciliar_…`, `eliminar_movimientos`, `descartar_propuestos`), query services, `finanzas_signals` |
 | hogares | hogares, membresías, invitaciones | — | su contenedor, query services, `hogares_signals`, `api/base/` |
-| usuarios | registro, recuperación, contraseña, social login y sesiones (módulo 91) | — | `usuarios.models`, su contenedor (`iniciar_sesion`) |
+| usuarios | registro, recuperación, contraseña, social login (módulo 91), sesiones, MFA y passkeys (módulo 92) | — | `usuarios.models`, su contenedor (`iniciar_sesion`, `completar_segundo_factor`, `obtener_factores`…), `JWTConSesion`, `AutenticacionReciente` y la sesión de Django del *authorization server* (`api/sessions/`) |
 | tickets | tickets | `IGastos` → finanzas | `tickets_signals`, `TicketQueryServiceORM` (los atascados) |
 | importaciones | importaciones y sus filas | `IMovimientos` → finanzas | `importaciones_signals` |
```

---

**Sigue en 92c** (Angular, los tests, Playwright, el despliegue y el cierre de la serie).
