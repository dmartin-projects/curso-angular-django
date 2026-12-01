# 12 · Usuarios y *authentication*

> **Objetivo:** dominar el sistema de *authentication* de Django: el *custom user model*, cómo se guardan las contraseñas (*password hashing*), `authenticate`/`login`/`logout`, las *views* de *authentication* integradas (*login*, *logout*, cambio y *password reset*), el registro y los *custom authentication backends*.
>
> **Documentación oficial:** [User authentication](https://docs.djangoproject.com/en/6.1/topics/auth/) · [Using the authentication system](https://docs.djangoproject.com/en/6.1/topics/auth/default/) · [Customizing authentication](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/) · [Password management](https://docs.djangoproject.com/en/6.1/topics/auth/passwords/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de seguridad: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La biblioteca necesita que los socios entren con su email y una contraseña. Hecho a mano, lo obvio sería una tabla con `email` y `password`, un formulario que compara las dos y "algo" para recordar que ya has entrado. Cada paso tiene una trampa:

1. **Guardar la contraseña tal cual.** El día que alguien copie la base de datos (un *backup* olvidado, una *SQL injection*), tiene la contraseña de todos tus socios… y la de su email, porque la gente las repite.
2. **Recordar quién eres.** HTTP no tiene memoria: cada *request* llega sola. Algo tiene que decir "esta *request* es de Ana" sin pedirle la contraseña en cada clic.
3. **"He olvidado mi contraseña".** Hay que mandar un enlace que solo sirva a esa persona, una vez y durante un tiempo. ¿Lo guardas en una tabla? ¿Y si te la roban?
4. **Entrar de varias formas.** Email, número de socio, mañana el SSO (*Single Sign-On*) de la empresa. No quieres reescribir el login cada vez.

`django.contrib.auth` trae todas las piezas: un ***custom user model*** (email en vez de `username`), ***password hashing*** (nunca guarda la contraseña), `authenticate()` con ***authentication backends*** enchufables, `login()` con la ***session*** (módulo 13) y las *views* de *login*, *logout* y *password reset* con un *token* que no se guarda en ningún sitio.

### La idea en una imagen: un login, paso a paso

![Del POST del formulario a request.user en las requests siguientes](img/12-login-flujo.svg)

- **`authenticate()`** responde "¿quién eres?". Prueba los `AUTHENTICATION_BACKENDS` en orden: cada uno busca al usuario a su manera y comprueba la contraseña. El primero que devuelve un usuario gana; si ninguno, `None`.
- **`login()`** apunta el id del usuario en la *session*, **cambia el id de la *session*** (`cycle_key()`, contra la *session fixation*: un atacante te hace usar un id de *session* que él conoce antes de que entres; si el id no cambiara al hacer *login*, entraría contigo) y el navegador recibe la *cookie* `sessionid`.
- En cada *request* siguiente, **`AuthenticationMiddleware`** lee la *session* y pone `request.user`: un usuario de verdad o `AnonymousUser`.
- ***Authentication*** es "¿quién eres?" (este módulo). ***Authorization*** es "¿qué puedes hacer?" (módulo 14). Se confunden mucho en las entrevistas.

Piénsalo como la **entrada a un hotel**: en recepción enseñas el DNI una vez (`authenticate`), te dan una tarjeta de habitación (`login` → la *cookie* de *session*) y a partir de ahí las puertas solo miran la tarjeta (`request.user`). La recepción no guarda una fotocopia de tu llave: si pierdes la tarjeta, te hacen otra.

La segunda idea: **Django guarda lo justo para comprobar, nada que sirva para entrar**.

![El hash de la contraseña y el token de reseteo, por dentro](img/12-hash-token.svg)

| | Contraseña | *Token* de reseteo | *Session* |
|---|---|---|---|
| Qué guarda Django | Un *hash* con *salt* (`pbkdf2_sha256$…`; abajo, qué es cada cosa) | **Nada**: lo recalcula al recibirlo | Una fila en `django_session` (módulo 13) |
| Cómo se comprueba | `check_password()`: recalcula y compara | `check_token()`: recalcula el HMAC (*Hash-based Message Authentication Code*) y compara | La *cookie* trae el id de la *session* |
| Deja de valer cuando… | Cambias la contraseña | Cambia la contraseña, vuelves a entrar o caduca | *Logout*, caduca, o cambias la contraseña |

Tres palabras de la tabla:

- Un ***hash*** es el resultado de una función de un solo sentido: de la contraseña sale el *hash*, pero del *hash* no se puede volver a la contraseña. Para comprobarla, se calcula otra vez y se comparan los dos.
- El ***salt*** es un valor aleatorio, distinto para cada usuario, que se mezcla con la contraseña antes de calcular el *hash*. Así, dos usuarios con la misma contraseña tienen *hashes* distintos (lo verás en el laboratorio).
- Un **HMAC** es un *hash* calculado con una clave secreta, aquí la `SECRET_KEY`: solo quien tiene la clave puede generarlo o comprobarlo. Por eso el *token* de reseteo no hace falta guardarlo.

### Pruébalo: *hash*, `authenticate` y el *token* de reseteo

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/12-auth/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `auth.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/12-auth && cd ~/cursos/labs/12-auth
# crea auth.py con el código de abajo
uv run --with "django==6.1.*" python auth.py
```

```python
# auth.py — Django en un solo archivo, SQLite en memoria
import django
from django.conf import settings

settings.configure(SECRET_KEY="solo-para-el-lab",
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes"])
django.setup()
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.management import call_command

call_command("migrate", verbosity=0)
ana = User.objects.create_user("ana@example.com", password="clave-segura-123")
luis = User.objects.create_user("luis@example.com", password="clave-segura-123")

print("1) en la BD:", ana.password[:52] + "…")
print("2) misma contraseña, otro hash:", ana.password != luis.password)
print("3) authenticate bien:", authenticate(username="ana@example.com", password="clave-segura-123"))
print("4) authenticate mal: ", authenticate(username="ana@example.com", password="otra"))

token = default_token_generator.make_token(ana)          # el enlace de "olvidé mi contraseña"
print("5) token de reseteo:", token, "→ válido:", default_token_generator.check_token(ana, token))
ana.set_password("nueva-clave-456")
ana.save()
print("6) tras cambiar la contraseña → válido:", default_token_generator.check_token(ana, token))

ana.is_active = False
ana.save()
print("7) usuario inactivo:", authenticate(username="ana@example.com", password="nueva-clave-456"))
```

```text
1) en la BD: pbkdf2_sha256$1500000$pc0e7FiezjIGWvPuMGjzOw$wEU1q2a…
2) misma contraseña, otro hash: True
3) authenticate bien: ana@example.com
4) authenticate mal:  None
5) token de reseteo: dguknz-b52449e3c52a3720e1be62fc761f29ee → válido: True
6) tras cambiar la contraseña → válido: False
7) usuario inactivo: None
```

(El *salt*, el *hash* y el *token* cambian en cada ejecución.)

Lo que tienes que ver:

- **En la base de datos no está "clave-segura-123"**, sino algoritmo, iteraciones, *salt* y *hash*. Y como el *salt* es aleatorio, Ana y Luis tienen la misma contraseña pero *hashes* distintos.
- **`authenticate()` no dice por qué falla**: contraseña mala o usuario inactivo, la respuesta es `None`. Así no revela qué emails existen ni qué cuentas están bloqueadas.
- Juega con ello: quita las dos líneas de `set_password()` y `save()`. El paso 6 pasa a `True`: el *token* solo caduca porque el *hash* de la contraseña forma parte de lo que se firma.

Aquí usamos el `User` de Django para no necesitar un proyecto; en la práctica harás tu `Usuario` con *login* por email (§2), y todo lo demás funciona igual.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Custom user model* (`AbstractBaseUser` + `PermissionsMixin`) | *Login* por email y campos propios desde el principio | Cambiar el `USERNAME_FIELD` con datos es una *migration* muy delicada |
| `UsuarioManager.create_user()` | Crear usuarios con email normalizado y contraseña *hasheada* | `Usuario(password="…")`: contraseña en claro y que nunca valida |
| `set_password()` / `check_password()` | Nunca guardar ni comparar la contraseña en claro | Una fuga de la base de datos expone todas las contraseñas |
| `PASSWORD_HASHERS` (Argon2 primero) | Algoritmo fuerte; los *hashes* viejos se actualizan al entrar | Si quitas el algoritmo antiguo de la lista, esos usuarios no pueden entrar |
| `AUTHENTICATION_BACKENDS` | Varias formas de entrar (email, número de socio, LDAP, SSO) | Reescribir el *login* para cada caso |
| `login()` | *Session* nueva (`cycle_key()`) con el usuario | *Session fixation*, o pedir la contraseña en cada *request* |
| `AuthenticationMiddleware` | `request.user` en todas las *views* | Leer la *session* a mano en cada *view* |
| `PasswordResetTokenGenerator` | Enlaces de un solo uso sin guardar nada | Una tabla de *tokens* que limpiar y que también se puede robar |

### Dónde lo verás en Gastos

- **`usuarios/models.py`** y **`usuarios/managers.py`** (módulo 71): exactamente el `Usuario(AbstractBaseUser, PermissionsMixin)` con `USERNAME_FIELD = "email"` de este módulo, más `idioma` y `zona_horaria`.
- **`usuarios/enlaces.py`** (módulos 35 y 71): `generar_enlace()` y `usuario_desde_enlace()` usan `default_token_generator` para completar el registro y recuperar la contraseña, con el formulario en una página de Angular en vez de en una *template* de Django.
- **`config/settings/test.py`**: `PASSWORD_HASHERS = [MD5PasswordHasher]`, porque el *hasher* real es lento a propósito y los tests crean muchos usuarios.
- Gastos no usa la *session* de Django para la API, sino **JWT** (`SIMPLE_JWT` en `config/settings/base.py`, módulos 35 y 71). `authenticate()` y el *hash* de la contraseña son los mismos; cambia cómo se recuerda quién eres.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Haces <code>usuario.password = "nueva"; usuario.save()</code>. ¿Qué pasa cuando el usuario intenta entrar con "nueva"?</summary>

No puede: `check_password()` interpreta "nueva" como un *hash* (algoritmo `$` iteraciones `$`…), no reconoce el formato y devuelve `False`. Y además la contraseña está en claro en la base de datos. Siempre `set_password()`.
</details>

<details>
<summary>2. Entrevista: "Tu base de datos se filtra. ¿Qué tiene el atacante y qué no?"</summary>

Tiene los *hashes* con su *salt*, no las contraseñas. Para cada usuario tendría que probar contraseñas una a una, y cada intento cuesta 1,5 millones de iteraciones de PBKDF2 (o la memoria de Argon2). El *salt* impide atacarlas todas a la vez con tablas precalculadas. Las contraseñas débiles ("123456") siguen cayendo: por eso existen los `AUTH_PASSWORD_VALIDATORS`.
</details>

<details>
<summary>3. Un socio pide dos enlaces de reseteo y usa el segundo. ¿Sigue valiendo el primero?</summary>

No. Al usar el segundo cambia la contraseña, y con ella el *hash*, que forma parte de lo que firma el *token*: el primero ya no coincide. Por eso no hace falta guardar ni borrar *tokens*.
</details>

<details>
<summary>4. ¿Por qué tu <i>backend</i> propio debería heredar de <code>ModelBackend</code> y llamar a <code>user_can_authenticate()</code>?</summary>

`ModelBackend` aporta `get_user()` y los *permissions* (`has_perm`, módulo 14). `user_can_authenticate()` rechaza a los usuarios con `is_active=False`: sin esa llamada, una cuenta desactivada podría seguir entrando por tu *backend*.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: *authentication* frente a *authorization* (§1), el *custom user model* (§2), las contraseñas (§3), `authenticate`/`login`/`logout` (§4), las *views* integradas y el *password reset* (§5), el registro (§6), los *backends* propios (§7) y la seguridad del *login* (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. *Authentication* y *authorization*

- ***Authentication***: ¿quién eres? (este módulo).
- ***Authorization***: ¿qué puedes hacer? (módulo 14).

Django incluye ambas en `django.contrib.auth`: el *user model*, *groups*, *permissions*, *password hashers*, *views*, *forms* y el *middleware* que pone `request.user`.

---

## 2. El *custom user model* completo

En el módulo 01 creaste `Usuario(AbstractUser)` sin campos propios, justo para poder ampliarlo ahora. Este módulo lo completa: **login por email** en vez de por nombre de usuario.

### `AbstractUser` o `AbstractBaseUser`

| Base | Qué trae | Cuándo |
|---|---|---|
| `AbstractUser` | Todo el usuario de Django (`username`, `first_name`, `email`, `is_staff`…) | Quieres el usuario de Django + campos extra |
| `AbstractBaseUser` + `PermissionsMixin` | Solo contraseña, `last_login` y *permissions*. Tú defines el resto | Quieres control total (por ejemplo, sin `username`) |

```python
# usuarios/managers.py
from django.contrib.auth.base_user import BaseUserManager


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def _crear(self, email, password, **extra):
        if not email:
            raise ValueError("El email es obligatorio")
        # normalize_email solo baja el dominio; la parte local también: Ana@ y ana@ son el mismo buzón
        email = self.normalize_email(email).lower()
        usuario = self.model(email=email, **extra)
        usuario.set_password(password)  # ⚠️ nunca usuario.password = password
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._crear(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        if not extra["is_staff"] or not extra["is_superuser"]:
            raise ValueError("Un superusuario necesita is_staff e is_superuser")
        return self._crear(email, password, **extra)
```

```python
# usuarios/models.py
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from .managers import UsuarioManager


class Usuario(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField("email", unique=True)
    nombre = models.CharField(max_length=150, blank=True)
    apellidos = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    fecha_alta = models.DateTimeField(default=timezone.now)

    objects = UsuarioManager()

    USERNAME_FIELD = "email"          # campo con el que se identifica
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nombre"]      # los pide createsuperuser (además de email y password)

    class Meta:
        verbose_name = "usuario"
        constraints = [
            # unique=True distingue mayúsculas; esta no: la última barrera si algo no pasa por el manager
            models.UniqueConstraint(
                Lower("email"),
                name="usuario_email_unico_sin_mayusculas",
                violation_error_message="Ya existe un usuario con ese email.",
            ),
        ]

    def __str__(self):
        return self.email

    def clean(self):
        super().clean()
        self.email = self.email.lower()  # los formularios del admin no pasan por el manager

    def get_full_name(self):
        return f"{self.nombre} {self.apellidos}".strip()

    def get_short_name(self):
        return self.nombre
```

Cada pieza tiene su motivo:

| Pieza | Por qué está |
|---|---|
| `BaseUserManager` | Aporta `normalize_email`, que pasa a minúsculas el dominio del email (`Ana@Ejemplo.COM` → `Ana@ejemplo.com`); `_crear` baja también la parte local |
| `UniqueConstraint(Lower("email"))` y `clean()` | Un solo usuario por buzón aunque cambien las mayúsculas: `clean()` cubre los formularios del admin y la *constraint*, todo lo demás |
| `use_in_migrations = True` | El *manager* queda disponible en los *historical models* de `RunPython` (módulo 10 §3) |
| `save(using=self._db)` | Respeta la base de datos del *manager* si el proyecto tiene varias |
| `PermissionsMixin` | Añade `is_superuser`, `groups`, `user_permissions` y `has_perm()`: el sistema de *permissions* del módulo 14 |
| `is_active` e `is_staff` | `AbstractBaseUser` no los trae como campos: el admin exige `is_staff` para entrar, y `ModelBackend` no deja entrar a quien tiene `is_active=False` |
| `USERNAME_FIELD` | El campo con el que se identifica el usuario en `authenticate()` y en el *login* |
| `EMAIL_FIELD` | El que usa el *password reset* para saber a dónde escribir |
| `REQUIRED_FIELDS` | Lo que pregunta `createsuperuser` además de `USERNAME_FIELD` y la contraseña (que nunca van en la lista) |
| `get_full_name()` / `get_short_name()` | La convención de Django para mostrar el nombre: la usan el admin y apps de terceros |

> Si ya migraste con el `Usuario(AbstractUser)` del módulo 01, en la práctica puedes recrear la base de datos (`docker compose down -v`; los cinco comandos, en la solución del ejercicio 1). En un proyecto real, cambiar `USERNAME_FIELD` con datos es una *migration* delicada: por eso se define al empezar.

### Datos extra: ¿en el usuario o en un perfil (*profile*)?

- Datos que usas **en cada *request*** o para autenticar → en el usuario.
- Datos de un **rol concreto** (número de socio, preferencias, dirección) → en un *profile* `OneToOneField`:

```python
class PerfilSocio(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="socio")
    numero = models.CharField(max_length=20, unique=True)
    telefono = models.CharField(max_length=20, blank=True)
    max_prestamos = models.PositiveSmallIntegerField(default=3)
```

El *profile* se suele crear automáticamente con un *signal* `post_save` del usuario (módulo 15).

### El admin del *custom user model*

```python
# usuarios/admin.py
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import UsuarioChangeForm, UsuarioCreationForm
from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    add_form = UsuarioCreationForm
    form = UsuarioChangeForm
    model = Usuario
    ordering = ["email"]
    list_display = ["email", "nombre", "is_staff", "is_active"]
    search_fields = ["email", "nombre", "apellidos"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Datos personales", {"fields": ("nombre", "apellidos")}),
        ("Permisos", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Fechas", {"fields": ("last_login", "fecha_alta")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "nombre", "password1", "password2")}),
    )
```

```python
# usuarios/forms.py
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import Usuario


class UsuarioCreationForm(UserCreationForm):
    class Meta:
        model = Usuario
        fields = ("email", "nombre")


class UsuarioChangeForm(UserChangeForm):
    class Meta:
        model = Usuario
        fields = ("email", "nombre", "apellidos")
```

---

## 3. Contraseñas

Django **nunca guarda la contraseña**: guarda un ***hash*** con algoritmo, iteraciones y *salt*:

```
pbkdf2_sha256$1500000$Wz3fK...$qL8m...=
algoritmo      iteraciones (1,5 M en Django 6.1)   salt   hash
```

```python
usuario.set_password("secreta")      # calcula el hash
usuario.check_password("secreta")    # True
usuario.set_unusable_password()      # usuarios que solo entran con SSO
```

- `PASSWORD_HASHERS` define el algoritmo. Django recomienda **Argon2** (`uv add "django[argon2]"` y ponerlo el primero). Cuando un usuario entra, si su *hash* usa un algoritmo o número de iteraciones antiguo, Django lo **actualiza automáticamente**.
- `AUTH_PASSWORD_VALIDATORS` (módulo 01) define las reglas: longitud, parecido al usuario, contraseñas comunes, solo números. Puedes escribir *validators* propios.

```python
from django.contrib.auth.password_validation import validate_password
validate_password("1234", user=usuario)    # ValidationError con los mensajes
```

---

## 4. `authenticate`, `login` y `logout`

```python
from django.contrib.auth import authenticate, login, logout

def mi_login(request):
    usuario = authenticate(request, username=email, password=password)  # 'username' = USERNAME_FIELD
    if usuario is None:
        ...   # credenciales incorrectas (o usuario inactivo)
    login(request, usuario)     # crea la sesión (módulo 13) y rota el id de sesión
    ...

def mi_logout(request):
    logout(request)             # borra la sesión
```

- **`authenticate`** recorre los `AUTHENTICATION_BACKENDS` hasta que uno devuelve un usuario.
- **`login`** guarda el id del usuario en la *session*. A partir de ahí, `AuthenticationMiddleware` pone `request.user` en cada *request*.
- `request.user.is_authenticated` distingue un usuario real de `AnonymousUser`.
- Versiones *async*: `aauthenticate`, `alogin`, `alogout`, `await request.auser()`.

> 📝 Con una SPA (*Single-Page Application*) en Angular hay dos formas de mantener la *session*: **la *session* de Django con *cookies*** (este módulo + CSRF) o **JWT *tokens*** (módulo 35). Las dos son válidas; lo veremos en DRF.

---

## 5. *Views* de *authentication* integradas

Django trae *views* completas (CBV) para todo el ciclo:

```python
# config/urls.py
urlpatterns = [
    ...,
    path("cuentas/", include("django.contrib.auth.urls")),
]
```

| URL | *View* | Nombre |
|---|---|---|
| `login/` | `LoginView` | `login` |
| `logout/` | `LogoutView` (solo POST desde Django 5.0) | `logout` |
| `password_change/` | `PasswordChangeView` | `password_change` |
| `password_change/done/` | `PasswordChangeDoneView` | `password_change_done` |
| `password_reset/` | `PasswordResetView` (envía email con enlace) | `password_reset` |
| `password_reset/done/` | `PasswordResetDoneView` | `password_reset_done` |
| `reset/<uidb64>/<token>/` | `PasswordResetConfirmView` | `password_reset_confirm` |
| `reset/done/` | `PasswordResetCompleteView` | `password_reset_complete` |

Cada *view* busca su *template* en `registration/` (`login.html`, `password_reset_form.html`…). El admin trae las de cambio y *reset* de contraseña, pero **`registration/login.html` la escribes tú**: sin ella, `/cuentas/login/` (adonde lleva `LOGIN_URL = "login"`) falla con `TemplateDoesNotExist`. La mínima:

```django
{# templates/registration/login.html #}
<form method="post">
  {% csrf_token %}
  {{ form }}
  <input type="hidden" name="next" value="{{ next }}">
  <button type="submit">Entrar</button>
</form>
```

Settings relacionados:

```python
LOGIN_URL = "login"                  # adónde redirige @login_required
LOGIN_REDIRECT_URL = "/"             # tras login, si no hay ?next=
LOGOUT_REDIRECT_URL = "/"
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24   # validez del enlace (segundos)
```

### Cómo funciona el *password reset* (y por qué es seguro)

1. El usuario pide el *reset* con su email. Django **responde lo mismo exista o no el email** (no revela qué emails están registrados).
2. Se genera un ***token*** con `PasswordResetTokenGenerator`: un HMAC firmado con la `SECRET_KEY` a partir del id del usuario, su *hash* de contraseña actual, su `last_login` y la fecha.
3. El enlace lleva `uidb64` (el id en base64) y el *token*. **No se guarda nada en la base de datos.**
4. El *token* deja de valer cuando la contraseña cambia (el *hash* forma parte del *token*), cuando el usuario vuelve a entrar o cuando caduca.

Esto lo reutilizarás en la API: el *frontend* Angular mostrará el *form* y llamará a un *endpoint* que valide `uidb64` + `token` con el mismo generador (módulo 35).

### Personalizar

```python
from django.contrib.auth import views as auth_views

path("cuentas/login/", auth_views.LoginView.as_view(
    template_name="usuarios/login.html",
    redirect_authenticated_user=True,
)),
path("cuentas/password_reset/", auth_views.PasswordResetView.as_view(
    email_template_name="usuarios/emails/reset.txt",
    html_email_template_name="usuarios/emails/reset.html",
    subject_template_name="usuarios/emails/reset_asunto.txt",
)),
```

---

## 6. Registro de usuarios

Django no trae *view* de registro (cada proyecto tiene requisitos distintos), pero sí las piezas: el *token generator* y la *view* que fija una contraseña a partir de un enlace. El diseño que vamos a usar:

1. **El formulario de registro pide solo el email** (y los datos que no son secretos, como el nombre). **No pide contraseña.**
2. Se crea el usuario **inactivo y sin contraseña** (`set_unusable_password()`) y se le envía un enlace de un solo uso: "Completa tu registro: elige tu contraseña".
3. **El enlace lleva a elegir la contraseña.** Al guardarla, la cuenta queda activa, todo en la misma operación.
4. **La respuesta es siempre la misma**, exista o no el email. Si el email ya tiene cuenta, no se crea nada: se le envía a **ese** email un "Ya tienes una cuenta; si no recuerdas la contraseña, elige otra aquí".

> 📁 **Dónde:** esta es la versión con *templates* de Django, para que veas sus piezas. **No la añadas a la biblioteca**: la biblioteca es una API para Angular y el mismo diseño, con las mismas reglas, se implementa en el módulo 35 (`usuarios/enlaces.py`, `usuarios/services.py`, `usuarios/api/views.py` y sus tests).

**Por qué así.** Si el registro pidiera la contraseña y el enlace solo activara la cuenta, alguien podría registrar **tu** email con **su** contraseña antes que tú. Te llega el correo de "confirma tu cuenta", lo pulsas (es tu email, parece tuyo)… y la cuenta queda activa con una contraseña que conoce el atacante: puede entrar cuando quiera y ver todo lo que hagas en ella. Es el ***pre-account takeover*** (o ***account pre-hijacking***). Con este diseño, **quien elige la contraseña es quien controla el buzón**: un atacante que registre tu email solo consigue que te llegue un correo.

```python
# usuarios/forms.py (añade)
from django import forms


class RegistroForm(forms.Form):
    """Solo lo que no es secreto: la contraseña se elige desde el enlace del email."""

    email = forms.EmailField()
    nombre = forms.CharField(max_length=150, required=False)
```

```python
# usuarios/views.py
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.mail import send_mail
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic import FormView

from .forms import RegistroForm

Usuario = get_user_model()


def registro_pendiente(usuario) -> bool:
    """Cuenta creada por el registro que aún no ha elegido su contraseña."""
    return not usuario.is_active and not usuario.has_usable_password()


def enlace(request, nombre_url: str, usuario) -> str:
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)
    return request.build_absolute_uri(reverse(nombre_url, args=[uid, token]))


class RegistroView(FormView):
    form_class = RegistroForm
    template_name = "usuarios/registro.html"
    success_url = reverse_lazy("registro_enviado")  # la misma página, exista o no el email

    def form_valid(self, form):
        email = Usuario.objects.normalize_email(form.cleaned_data["email"]).lower()   # el registro lo baja entero
        usuario = Usuario.objects.filter(email__iexact=email).first()
        if usuario is None:
            usuario = Usuario(email=email, nombre=form.cleaned_data["nombre"], is_active=False)
            usuario.set_unusable_password()  # nadie puede entrar hasta completar el registro
            usuario.save()
        if registro_pendiente(usuario):  # nuevo, o registrado antes sin completar
            url = enlace(self.request, "completar_registro", usuario)
            texto = f"Elige tu contraseña en este enlace:\n{url}"
            send_mail("Completa tu registro", texto, None, [usuario.email])
        elif usuario.is_active:  # ya tiene cuenta: se le avisa a él, no a quien rellena el form
            url = enlace(self.request, "password_reset_confirm", usuario)
            texto = f"Ya tienes una cuenta. Si no recuerdas la contraseña, elige otra aquí:\n{url}"
            send_mail("Ya tienes una cuenta", texto, None, [usuario.email])
        return super().form_valid(form)


class CompletarRegistroView(PasswordResetConfirmView):
    """El mismo mecanismo que el password reset: token de un solo uso + SetPasswordForm."""

    template_name = "usuarios/completar_registro.html"
    success_url = reverse_lazy("login")  # como el reset: entra después con su contraseña

    def get_user(self, uidb64):
        usuario = super().get_user(uidb64)
        return usuario if usuario is not None and registro_pendiente(usuario) else None

    def form_valid(self, form):
        form.user.is_active = True  # form.save() guarda contraseña y activación en un solo UPDATE
        return super().form_valid(form)
```

```python
# usuarios/urls.py
from django.urls import path
from django.views.generic import TemplateView

from . import views

urlpatterns = [
    path("registro/", views.RegistroView.as_view(), name="registro"),
    path(
        "registro/enviado/",
        TemplateView.as_view(template_name="usuarios/registro_enviado.html"),
        name="registro_enviado",
    ),
    path(
        "completar-registro/<uidb64>/<token>/",
        views.CompletarRegistroView.as_view(),
        name="completar_registro",
    ),
]
```

Y en `config/urls.py`, `path("cuentas/", include("usuarios.urls"))` junto al `include("django.contrib.auth.urls")` de la §5.

- **`CompletarRegistroView` reutiliza `PasswordResetConfirmView`**: comprueba el *token*, lo guarda en la *session* y lo quita de la URL, y muestra un `SetPasswordForm` (contraseña dos veces + `AUTH_PASSWORD_VALIDATORS`). Solo cambian dos cosas: acepta únicamente cuentas pendientes (`get_user`) y activa la cuenta al guardar.
- **El enlace es de un solo uso por el mismo motivo que el del *reset***: el *hash* de la contraseña forma parte del *token*, y al elegirla cambia. Una contraseña débil no lo gasta: el formulario muestra el error y el enlace sigue valiendo.
- **Un enlace de *reset* de una cuenta activa no sirve aquí** (`registro_pendiente` es `False`), y una cuenta desactivada por el personal no recibe nada: ni el registro ni el *reset* la reactivan.
- **Completar el registro no inicia sesión**, igual que el *reset* (`post_reset_login = False`): el usuario entra después con su contraseña.
- Si alguien vuelve a registrarse con un email pendiente, recibe otra vez el enlace de completar. El `PasswordResetForm` de Django no envía nada a cuentas sin contraseña utilizable; en la API (módulo 35) "recuperar contraseña" de una cuenta pendiente envía el enlace de completar el registro.

> 🔎 **Comprobado** en un proyecto mínimo de Django 6.1 con estas *views* y el test *client* (con el `User` de Django; en la biblioteca, el registro de la API del módulo 35 tiene sus propios tests): el *POST* del registro responde la misma redirección a `/cuentas/registro/enviado/` para un email nuevo y para uno con cuenta; un `password` enviado en el formulario se ignora (`has_usable_password()` es `False` y no se puede entrar con él); el enlace redirige a `.../set-password/`; con `1234` vuelve el formulario con el error "demasiado corta" y el enlace sigue valiendo; con una buena redirige a `/cuentas/login/` y el usuario ya puede entrar; y el mismo enlace, otra vez, ya no es válido (`validlink` es `False`).

---

## 7. *Custom authentication backends*

Un *backend* es una clase con `authenticate()` y `get_user()`. `authenticate()` se llama una vez, al entrar; `get_user(user_id)`, en cada *request* siguiente (lo usa `AuthenticationMiddleware` para cargar `request.user`). Django prueba los de `AUTHENTICATION_BACKENDS` en orden.

### Entrar con email o con número de socio

```python
# usuarios/backends.py
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

Usuario = get_user_model()


class EmailONumeroSocioBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        try:
            usuario = Usuario.objects.get(Q(email__iexact=username) | Q(socio__numero=username))
        except Usuario.DoesNotExist:
            Usuario().set_password(
                password
            )  # mismo tiempo de respuesta: evita adivinar usuarios por timing
            return None
        except Usuario.MultipleObjectsReturned:
            return None
        if usuario.check_password(password) and self.user_can_authenticate(usuario):
            return usuario
        return None
```

```python
AUTHENTICATION_BACKENDS = [
    "usuarios.backends.EmailONumeroSocioBackend",
    "django.contrib.auth.backends.ModelBackend",
]
```

Heredar de `ModelBackend` mantiene los *permissions* (`has_perm`) funcionando. La segunda línea de la lista no añade nada al *login*: solo prueba el email exacto (`USERNAME_FIELD`), que el primero ya acepta. Puedes quitarla. Otros casos típicos: LDAP/Active Directory, *magic links*, SSO con OAuth2/OIDC (con librerías como `django-allauth` o `mozilla-django-oidc`).

---

## 8. Seguridad de la *authentication*

- **Limitar intentos de *login*** (*brute force*): Django no lo trae; usa `django-axes` o *throttling* en la API (módulo 36).
- La *session* se **rota al hacer *login*** (`login()` llama a `cycle_key()`), lo que evita la *session fixation*.
- Al cambiar la contraseña, **todas** las *sessions* del usuario se invalidan, también la que hizo el cambio: el *hash* de la contraseña guardado en cada *session* ya no coincide. `update_session_auth_hash(request, user)` mantiene viva la actual (las *views* integradas ya lo hacen); si quieres cerrar también esa (p. ej. tras "he perdido el móvil"), no lo llames.
- Mensajes de error genéricos: "email o contraseña incorrectos", nunca "este email no existe".
- **El registro no pide contraseña** (§6): la elige quien abre el enlace del email. Así nadie puede preparar una cuenta con tu email y una contraseña suya (*account pre-hijacking*), y la misma respuesta para cualquier email evita la *user enumeration*.

---

## ❌ Errores típicos

- `usuario.password = "..."` en vez de `set_password` (guarda la contraseña en claro).
- Importar `django.contrib.auth.models.User` en vez de `get_user_model()`.
- Revelar si un email existe en el registro o el *password reset*.
- Pedir la contraseña en el formulario de registro y que el enlace del email solo active la cuenta: quien registró el email primero conoce la contraseña (§6).
- Un *backend* propio que no comprueba `is_active` (`user_can_authenticate`).
- `LogoutView` por GET (desde Django 5.0 solo acepta POST, por seguridad).

---

## 🏋️ Ejercicio

1. Convierte `Usuario` en un usuario con *login* por email (`AbstractBaseUser` + `PermissionsMixin`) con su *manager* y su admin. Recrea la base de datos.
2. Añade `PerfilSocio` y regístralo como *inline* del usuario en el admin.
3. Configura Argon2 como *hasher* principal y comprueba en el admin cómo cambia el *hash* de un usuario al entrar de nuevo.
4. Implementa el *backend* `EmailONumeroSocioBackend` y pruébalo con `authenticate()` en el `shell`.
5. Configura el envío de emails a consola con `MAILERS` (lo verás a fondo en el módulo 22) y prueba el flujo de *password reset* con `django.contrib.auth.urls`.

<details>
<summary>Solución</summary>

**1.** Los archivos de la sección 2 (`managers.py`, `models.py`, `admin.py`, `forms.py`). Como cambia la identidad del usuario, recrea la base de datos y la *migration* de `usuarios`:

```bash
docker compose down -v && docker compose up -d db
rm usuarios/migrations/0*.py
uv run python manage.py makemigrations usuarios
uv run python manage.py migrate
uv run python manage.py createsuperuser      # ahora pide email y nombre
```

> Los tests de los módulos 06-11 crean socios con `create_user("ana@example.com")` y los comparan con `str(socio)`: así funcionan igual con el `AbstractUser` de antes (el email va en `username`) y con este (`__str__` devuelve el email). Si los escribiste con `create_user("ana")` y `socio.username`, cámbialos.

**2.** El *profile*, en `usuarios/models.py` (con `from django.conf import settings`):

```python
class PerfilSocio(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="socio"
    )
    numero = models.CharField(max_length=20, unique=True)
    telefono = models.CharField(max_length=20, blank=True)
    max_prestamos = models.PositiveSmallIntegerField(default=3)

    class Meta:
        verbose_name = "perfil de socio"
        verbose_name_plural = "perfiles de socio"

    def __str__(self):
        return self.numero
```

```python
# usuarios/admin.py
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import UsuarioChangeForm, UsuarioCreationForm
from .models import PerfilSocio, Usuario


class PerfilSocioInline(admin.StackedInline):
    model = PerfilSocio
    can_delete = False


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    inlines = [PerfilSocioInline]
    add_form = UsuarioCreationForm
    form = UsuarioChangeForm
    model = Usuario
    ordering = ["email"]
    list_display = ["email", "nombre", "is_staff", "is_active"]
    search_fields = ["email", "nombre", "apellidos"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Datos personales", {"fields": ("nombre", "apellidos")}),
        (
            "Permisos",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Fechas", {"fields": ("last_login", "fecha_alta")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "nombre", "password1", "password2")}),
    )
```

**3.** `uv add "django[argon2]"` y en `base.py`:

```python
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",  # el preferido
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",  # los que ya existían se leen y se actualizan al entrar
]
```

En el admin, el campo *Password* de un usuario creado antes muestra `algorithm: pbkdf2_sha256`; tras entrar con él, `algorithm: argon2`. Sin `PBKDF2PasswordHasher` en la lista, esos usuarios **no podrían entrar**: Django no sabría verificar su *hash*.

**4.** `usuarios/backends.py` de la sección 7 y `AUTHENTICATION_BACKENDS` en `base.py`.

**5.** En `base.py`:

```python
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24

# Emails: de momento se imprimen en la consola de runserver (módulo 22: Mailpit y SMTP)
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
```

```python
# config/settings/test.py
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}  # mail.outbox
```

```python
# config/urls.py
path("cuentas/", include("django.contrib.auth.urls")),
```

Las *templates* de esas *views* (*form* de *reset*, email, "contraseña cambiada"…) las aporta el admin de Django, así que el flujo funciona sin escribir HTML. La excepción es la de *login*, `templates/registration/login.html` (§5), que la biblioteca sí trae. En `runserver`, el email con el enlace aparece en la consola.

> 🔎 Sin `MAILERS`, Django 6.1 avisa en cada envío: *"Django 2028 will not have a default mailer. Configure settings.MAILERS to avoid errors when sending email."* Configúralo siempre, también en `test.py`.

Todo comprobado con tests:

```python
# usuarios/tests/test_autenticacion.py  (borra el usuarios/tests.py que crea startapp)
"""Ejercicio del módulo 12."""

import re

import pytest
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from usuarios.models import PerfilSocio, Usuario

pytestmark = pytest.mark.django_db


def test_usuario_por_email_y_superusuario():
    u = Usuario.objects.create_user("Ana@Example.COM", password="clave-segura-123", nombre="Ana")
    assert u.email == "ana@example.com"  # el manager lo baja entero, no solo el dominio
    assert u.check_password("clave-segura-123") and not u.is_staff
    admin = Usuario.objects.create_superuser("admin@example.com", "clave-segura-123")
    assert admin.is_staff and admin.is_superuser
    with pytest.raises(ValueError, match="obligatorio"):
        Usuario.objects.create_user("", password="x")


def test_admin_con_perfil_inline(client):
    admin = Usuario.objects.create_superuser("admin@example.com", "clave-segura-123")
    socio = Usuario.objects.create_user("ana@example.com", nombre="Ana")
    PerfilSocio.objects.update_or_create(usuario=socio, defaults={"numero": "S-000001"})
    client.force_login(admin)
    assert client.get("/admin/usuarios/usuario/").status_code == 200
    r = client.get(f"/admin/usuarios/usuario/{socio.pk}/change/")
    assert r.status_code == 200 and b"S-000001" in r.content  # el inline del perfil
    assert client.get("/admin/usuarios/usuario/add/").status_code == 200


def test_entrar_actualiza_el_hash_a_argon2(client, settings):
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.Argon2PasswordHasher",
        "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    ]
    u = Usuario.objects.create_user("ana@example.com")
    u.password = make_password("clave-segura-123", hasher="pbkdf2_sha256")  # un usuario "antiguo"
    u.save()
    assert u.password.startswith("pbkdf2_sha256$")
    assert client.login(username="ana@example.com", password="clave-segura-123")
    u.refresh_from_db()
    assert u.password.startswith("argon2$")  # actualizado al entrar


def test_backend_email_o_numero_de_socio():
    u = Usuario.objects.create_user("ana@example.com", password="clave-segura-123")
    PerfilSocio.objects.update_or_create(usuario=u, defaults={"numero": "S-000001"})
    assert authenticate(username="ANA@example.com", password="clave-segura-123") == u  # iexact
    assert authenticate(username="S-000001", password="clave-segura-123") == u
    assert authenticate(username="S-000001", password="mala") is None
    assert authenticate(username="nadie@example.com", password="x") is None
    u.is_active = False
    u.save()
    assert authenticate(username="ana@example.com", password="clave-segura-123") is None


def test_flujo_de_reseteo_de_contrasena(client):
    Usuario.objects.create_user("ana@example.com", password="vieja-clave-123")
    r = client.post("/cuentas/password_reset/", {"email": "ana@example.com"})
    assert r.status_code == 302 and r["Location"] == "/cuentas/password_reset/done/"
    # un email que no existe recibe exactamente la misma respuesta (y no se envía nada)
    r2 = client.post("/cuentas/password_reset/", {"email": "nadie@example.com"})
    assert r2.status_code == 302 and len(mail.outbox) == 1

    enlace = re.search(r"/cuentas/reset/[^/]+/[^/\s]+/", mail.outbox[0].body).group()
    r = client.get(enlace)  # Django guarda el token en la sesión y redirige a .../set-password/
    assert r.status_code == 302
    r = client.post(
        r["Location"], {"new_password1": "nueva-clave-456", "new_password2": "nueva-clave-456"}
    )
    assert r.status_code == 302 and r["Location"] == "/cuentas/reset/done/"
    assert client.login(username="ana@example.com", password="nueva-clave-456")
    assert client.get(enlace).status_code == 200  # el enlace ya no vale: "enlace no válido"


def test_el_email_se_guarda_en_minusculas_y_no_se_repite_con_otras():
    """Ana@ y ana@ son el mismo buzón: un solo usuario, se cree por donde se cree."""
    ana = Usuario.objects.create_user("Ana.Ruiz@Ejemplo.COM", "x")
    assert ana.email == "ana.ruiz@ejemplo.com"

    # el admin no pasa por el manager: clean() lo baja y validate_constraints lo detecta
    otra = Usuario(email="ANA.RUIZ@ejemplo.com", nombre="Otra")
    with pytest.raises(ValidationError, match="Ya existe"):
        otra.full_clean(exclude=["password"])
    assert otra.email == "ana.ruiz@ejemplo.com"

    # y aunque alguien se salte todo, la BD no deja crear el duplicado
    with pytest.raises(IntegrityError), transaction.atomic():
        Usuario.objects.create(email="Ana.Ruiz@ejemplo.com")
```

```text
$ uv run pytest -q
41 passed
```

- El email se guarda **entero** en minúsculas. El estándar del correo permite que la parte de antes de la `@` distinga mayúsculas, y por eso `normalize_email` solo baja el dominio; pero ningún proveedor normal lo hace, y `Ana@` y `ana@` son el mismo buzón. El *login* busca con `email__iexact` para que la persona pueda entrar aunque escriba `Ana@ejemplo.com` con otras mayúsculas.
- El test de Argon2 cambia `PASSWORD_HASHERS` solo para él (`settings` de pytest-django): en `test.py` usamos MD5 porque Argon2 es lento a propósito y los tests crean muchos usuarios.
- El enlace de *reset*, al abrirlo, redirige a `/cuentas/reset/<uid>/set-password/`: Django guarda el *token* en la *session* y lo quita de la URL (para que no se filtre por el *header* `Referer`).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre `AbstractUser` y `AbstractBaseUser`?
2. ¿Cómo guarda Django las contraseñas? ¿Qué pasa si cambias de algoritmo?
3. ¿Qué hace `login()` además de "iniciar sesión"?
4. ¿Cómo funciona el *password reset token* sin guardarse en la base de datos?
5. ¿Para qué escribirías un *custom authentication backend*?
6. ¿Qué es el *account pre-hijacking* (*pre-account takeover*) y cómo diseñas el registro para evitarlo?
