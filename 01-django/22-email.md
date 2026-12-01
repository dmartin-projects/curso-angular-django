# 22 · Email

> **Objetivo:** enviar emails como en producción: configuración con `MAILERS` (el sistema nuevo de Django 6.1), texto + HTML, adjuntos (*attachments*), varios proveedores, envío en segundo plano (*background task*) y *tests*.
>
> **Documentación oficial:** [Enviar email](https://docs.djangoproject.com/en/6.1/topics/email/) · [Migrar a mailers](https://docs.djangoproject.com/en/6.1/howto/email-mailers/) · [Notas de Django 6.1: Mailers](https://docs.djangoproject.com/en/6.1/releases/6.1/#mailers)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de email en Django: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Cuando un socio se lleva un libro, le mandas un email de confirmación. Lo obvio es llamar a `send_mail()` en la *view*, justo después de guardar el préstamo. Y aparecen cinco problemas:

1. **Lento**: el servidor SMTP (*Simple Mail Transfer Protocol*) tarda uno o dos segundos en contestar, y el usuario los espera delante de la pantalla.
2. **Frágil**: si el SMTP está caído, la *view* lanza una *exception*: un 500… y el préstamo, ¿se guardó o no?
3. **Mentiroso**: si envías dentro de la *transaction* y luego algo falla (*rollback*), el socio ya tiene un email de un préstamo que no existe.
4. **Peligroso**: si construyes `f"{nombre} <{email}>"` con el nombre del usuario, un salto de línea en el nombre puede colar un `Bcc:` (*header injection*).
5. **Incómodo de probar**: en desarrollo y en los *tests* no quieres mandar emails de verdad a nadie.

Django lo separa en piezas: **qué** envías (`EmailMultiAlternatives`, con texto + HTML y destinatarios como `Address`, §2-3), **por dónde** sale (`MAILERS`, el sistema nuevo de Django 6.1, §1) y **cuándo** (`on_commit` + una *task* en segundo plano, §4). Para los *tests*, un *backend* en memoria con `mail.outbox` (§6).

### La idea en una imagen: construir, encolar y entregar

![Un service guarda, on_commit encola una task, la task construye un EmailMultiAlternatives y send() lo entrega al mailer configurado en MAILERS: console, locmem, smtp a Mailpit o un proveedor](img/22-viaje.svg)

- Tu código **construye** el mensaje: asunto, cuerpo en texto, alternativa HTML (los *templates* del módulo 21), destinatarios y adjuntos.
- **`MAILERS`** decide por dónde sale, igual que `DATABASES` decide a qué base de datos vas: consola en desarrollo, `locmem` en los *tests* (automático), SMTP o un proveedor con API en producción. **El código que envía no cambia.**
- **`on_commit()`** espera a que la *transaction* termine bien; la ***task*** envía fuera de la *request*, con *retries* si el SMTP falla.

Es como **echar una carta al buzón de Correos**: tú escribes y cierras el sobre (construir el mensaje), la dejas en el buzón y te vas (encolar la *task*), y el cartero la reparte cuando puede, volviendo a intentarlo si no hay nadie (el *worker* con *retries*).

![Línea de tiempo: con send() en la view el usuario espera 2 segundos al SMTP; con on_commit y una task la response sale en 30 ms y el worker envía después](img/22-tiempos.svg)

| | `send_mail()` | `EmailMultiAlternatives` |
|---|---|---|
| Para… | Un aviso de texto rápido | Lo que de verdad envías a usuarios |
| Texto + HTML | Con `html_message=` | `attach_alternative(html, "text/html")` |
| Adjuntos, `reply_to`, *headers* | No | Sí |
| Destinatarios con nombre (`Address`) | Solo *strings* | Sí |

### Pruébalo: el email que avisa de algo que no pasó

Con el *backend* `locmem` nada sale de tu máquina: los mensajes se quedan en `mail.outbox`, como en los *tests*.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/22-email/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `emails.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/22-email && cd ~/cursos/labs/22-email
# crea emails.py con el código de abajo
uv run --with "django==6.1.*" python emails.py
```

```python
# emails.py — texto + HTML, on_commit e inyección de headers, sin SMTP
from email.headerregistry import Address
import django
from django.conf import settings

settings.configure(
    MAILERS={"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}},
    DEFAULT_FROM_EMAIL='"Biblioteca" <no-responder@biblioteca.example>',
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.db import transaction

def confirmacion(nombre, email):
    m = EmailMultiAlternatives("Préstamo confirmado", "Tu préstamo de «Dune» está confirmado.",
                               to=[Address(display_name=nombre, addr_spec=email)])
    m.attach_alternative("<p>Tu préstamo de <b>Dune</b> está confirmado.</p>", "text/html")
    return m

def prestar(enviar_con_on_commit, falla):
    mail.outbox = []
    try:
        with transaction.atomic():           # guardar el préstamo…
            if enviar_con_on_commit:
                transaction.on_commit(lambda: confirmacion("Ana Gil", "ana@example.com").send())
            else:
                confirmacion("Ana Gil", "ana@example.com").send()
            if falla:
                raise ValueError("el ejemplar ya estaba prestado")  # → rollback
    except ValueError:
        pass
    return len(mail.outbox)

print("send() dentro y rollback:   ", prestar(False, falla=True), "email(s)  ← avisas de algo que no pasó")
print("on_commit() y rollback:     ", prestar(True, falla=True), "email(s)")
print("on_commit() y commit:       ", prestar(True, falla=False), "email(s)")

m = mail.outbox[0]
print("para:", [str(d) for d in m.to], "· mailer:", m.sent_using)
print("partes:", [p.get_content_type() for p in m.message().iter_parts()])
try:
    confirmacion("Ana\nBcc: espia@example.com", "ana@example.com").send()
except ValueError as e:
    print("inyección:", type(e).__name__, "-", e)
```

```text
send() dentro y rollback:    1 email(s)  ← avisas de algo que no pasó
on_commit() y rollback:      0 email(s)
on_commit() y commit:        1 email(s)
para: ['Ana Gil <ana@example.com>'] · mailer: default
partes: ['text/plain', 'text/html']
inyección: ValueError - invalid arguments; address parts cannot contain CR or LF
```

Lo que tienes que ver:

- **Un email enviado no se puede deshacer.** Con `send()` dentro de la *transaction*, el *rollback* deshace el préstamo pero el email ya salió. Con `on_commit()`, solo se envía si el préstamo se guardó. En el proyecto, lo que va en el `on_commit()` es **encolar la *task***, no el `send()` (§4).
- **Un mensaje, dos partes**: `text/plain` y `text/html`. El cliente de correo elige cuál mostrar.
- **`Address` rechaza un nombre con salto de línea** antes de que llegue a ningún *header*. Con `f"{nombre} <{email}>"` no tendrías esa protección.
- `m.sent_using` dice qué *mailer* lo envió (`"default"`): con varios en `MAILERS`, eliges con `send(using="marketing")`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `MAILERS` por entorno (consola, `locmem`, SMTP) | Mismo código, distinto destino | Emails reales en desarrollo, o ninguno en producción (`check --deploy` avisa: `mail.E001`) |
| `"timeout"` en las `OPTIONS` del SMTP | Un SMTP colgado no bloquea el proceso | Un *worker* esperando para siempre |
| Versión de texto + `attach_alternative()` | Clientes sin HTML y filtros de *spam* | Emails solo HTML: peor *deliverability* |
| `Address(display_name=…, addr_spec=…)` | Nombres de usuario seguros en los *headers* | *Header injection*: un `Bcc:` a quien quiera el atacante |
| `transaction.on_commit()` | Enviar solo lo que de verdad ocurrió | Emails de operaciones deshechas |
| *Task* (con *retries* si es Celery, módulo 26) | La *request* no espera al SMTP; con Celery, además, reintenta si falla | *Responses* de 2 s y errores 500 cuando el SMTP falla |
| `mail.outbox` (*backend* `locmem`) | Comprobar en los *tests* qué se envió | *Tests* que mandan emails de verdad o que no comprueban nada |

### Dónde lo verás en Gastos

- **`MAILERS`** en `config/settings/base.py` (consola), `test.py` (`locmem`) y `prod.py` (SMTP con `timeout`), módulos 71 y 83.
- **Emails de cuenta** (`usuarios/tasks.py`, módulo 71): completar el registro, "ya tienes una cuenta" y recuperación de contraseña, cada uno como una *task* de `django.tasks` en la *queue* `emails`.
- **La invitación a un hogar** (`hogares/services.py`, módulo 71): `transaction.on_commit(lambda: enviar_invitacion.enqueue(...))`, el patrón del ejemplo.
- **El informe mensual** (`enviar_informe` en `informes/tasks.py`, módulo 78): `EmailMultiAlternatives` con texto + HTML, destinatario como `Address` y el PDF adjunto.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. El SMTP de producción se cae diez minutos. Con <code>send_mail()</code> en la <i>view</i>, ¿qué ven los usuarios? ¿Y con una <i>task</i> con <i>retries</i>?</summary>

Con `send_mail()` en la *view*: *requests* lentas hasta el *timeout* y errores 500, aunque su operación fuera correcta. Con la *task*: la app responde normal y los emails salen con retraso, cuando el SMTP vuelve.
</details>

<details>
<summary>2. ¿Por qué <code>transaction.on_commit()</code> y no enviar justo después del <code>save()</code>?</summary>

Porque después del `save()` la *transaction* aún puede hacer *rollback*. `on_commit()` ejecuta la función solo si el *commit* se completa; si hay *rollback*, se descarta.
</details>

<details>
<summary>3. ¿Cómo compruebas en un <i>test</i> que se envió el email, sin enviarlo?</summary>

El *test runner* usa el *backend* `locmem`: los mensajes quedan en `mail.outbox`. Compruebas `len(mail.outbox)`, `to`, `subject`, `alternatives` y `attachments` (§6).
</details>

<details>
<summary>4. ¿Qué ganas con <code>MAILERS</code> respecto a <code>EMAIL_BACKEND</code>?</summary>

Varios *mailers* con nombre (por ejemplo, uno transaccional y otro de *marketing*), configurados como `DATABASES` o `CACHES`, y elegibles con `using=`. `EMAIL_BACKEND` y compañía siguen funcionando en 6.1, pero son *deprecated* (§1).
</details>

> **Ahora sí, el detalle.** La configuración con `MAILERS` (§1), enviar texto + HTML y adjuntos (§2), la *header injection* (§3), por qué nunca dentro de la *request* (§4), los emails de error a `ADMINS` (§5) y cómo testearlo, también con un SMTP de pega (§6).

---

## 1. `MAILERS` (Django 6.1)

Django 6.1 introduce `MAILERS`: **varios *backends* de email con nombre**, configurados igual que `DATABASES` o `CACHES`. Sustituye a `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, etc., que siguen funcionando pero están ***deprecated*** (desaparecerán en "Django 2028", la versión que antes se iba a llamar 7.0).

```python
# base.py
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",   # desarrollo: se imprime en consola
    },
}
DEFAULT_FROM_EMAIL = '"Biblioteca" <no-responder@biblioteca.example>'
SERVER_EMAIL = "errores@biblioteca.example"     # remitente de los avisos de error a ADMINS
```

```python
# prod.py
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env("SMTP_HOST"),
            "port": env.int("SMTP_PORT", default=587),
            "username": env("SMTP_USER"),
            "password": env("SMTP_PASSWORD"),
            "use_tls": True,
            "timeout": 10,              # ⚠️ sin timeout, un SMTP caído bloquea el proceso
        },
    },
    "marketing": {                      # otro proveedor para envíos masivos
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {"host": env("SMTP_MARKETING_HOST"), "use_tls": True},
    },
}
```

> 📝 **Si trabajas con Django 5.2 LTS** (o mantienes un proyecto anterior), la configuración equivalente es con los *settings* `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` y `EMAIL_TIMEOUT`, y en vez de `using=` se pasa `connection=get_connection(...)`. La guía oficial "Migrating email to mailers" explica la equivalencia.

*Backends* incluidos: `smtp`, `console`, `filebased` (escribe archivos, útil en desarrollo), `locmem` (memoria: los *tests* lo usan automáticamente) y `dummy` (no hace nada). Para proveedores con API (Amazon SES, *Simple Email Service*; Postmark, Brevo, Mailgun) se usa **django-anymail**, que ofrece *backends* compatibles.

Desde 6.1, `check --deploy` falla (`mail.E001`) si el *mailer* `default` de producción es de desarrollo (consola, archivo, memoria).

---

## 2. Enviar

### Lo simple

```python
from django.core.mail import send_mail

send_mail(
    "Tu préstamo vence mañana",
    "Hola, recuerda devolver «Dune» antes del 15/11.",
    None,                              # None → DEFAULT_FROM_EMAIL
    [socio.email],
)
send_mail(..., using="marketing")      # otro mailer
```

### Texto + HTML (lo correcto)

```python
from email.headerregistry import Address

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def enviar_recordatorio(socio, prestamos):
    contexto = {"socio": socio, "prestamos": prestamos}
    mensaje = EmailMultiAlternatives(
        subject="Tus préstamos vencen pronto",
        body=render_to_string("emails/recordatorio.txt", contexto),
        to=[Address(display_name=socio.get_full_name(), addr_spec=socio.email)],   # Address: ver §3
        reply_to=["biblioteca@biblioteca.example"],
        headers={"List-Unsubscribe": "<mailto:baja@biblioteca.example>"},
    )
    mensaje.attach_alternative(render_to_string("emails/recordatorio.html", contexto), "text/html")
    mensaje.send()
```

- `reply_to`: a dónde va la respuesta si el socio pulsa "Responder" (el remitente es `no-responder@`).
- `List-Unsubscribe`: Gmail y Outlook muestran un botón "Darse de baja", y penalizan los envíos masivos que no lo llevan.

### Adjuntos (*attachments*)

```python
mensaje.attach(f"recibo-{multa.pk}.pdf", recibo_multa_pdf(multa), "application/pdf")
mensaje.attach_file("/ruta/normas.pdf")
```

### Muchos emails con una sola *connection*

Cada `mensaje.send()` abre una conexión SMTP, se autentica y la cierra: para 500 recordatorios, 500 *handshakes*. Con el *mailer* como *context manager* se abre una y se reutiliza.

```python
from django.core import mail

with mail.mailers["default"] as backend:
    backend.send_messages([crear_mensaje(s) for s in socios])
```

---

## 3. Seguridad: *header injection*

Nunca construyas direcciones concatenando texto del usuario (`f"{nombre} <{email}>"`): un nombre con saltos de línea podría inyectar *headers* (`Bcc:` a terceros). Usa `Address`:

```python
from email.headerregistry import Address

to = [Address(display_name=socio.get_full_name(), addr_spec=socio.email)]
```

Desde 6.0 Django usa la API moderna de `email` de Python, que rechaza *headers* con saltos de línea (`ValueError`). Esa es la segunda barrera: un nombre con un salto de línea da un error 500 en vez de un `Bcc:` inyectado, pero el email no sale. `Address` es la primera, y hace dos cosas más:

- Valida nombre y dirección por separado, así que el error salta al **construir** el destinatario, en tu código, y no al enviar.
- Entrecomilla los nombres con caracteres especiales. Con un *f-string*, `Gil, Ana <ana@example.com>` se lee como **dos** destinatarios (`Gil` y `Ana <ana@example.com>`); `Address(display_name="Gil, Ana", …)` escribe `"Gil, Ana" <ana@example.com>` y el email sale bien.

La comprobación de Django al enviar es la red de seguridad, no la herramienta.

---

## 4. Nunca envíes emails dentro de la *request*

Un SMTP puede tardar segundos o fallar. Si envías dentro de la *view*:
- la *response* tarda lo que tarde el servidor de correo;
- si falla, ¿falla también la operación del usuario?;
- si la *transaction* hace *rollback*, ya has enviado el email.

*Pattern* profesional: **la *view*/*service* encola una *task* con `on_commit`**, y la *task* envía el email. Si no puede perderse, con *retries* (Celery, módulo 26):

```python
# prestamos/tasks.py   (Celery, módulo 26 §11)
from .emails import enviar_recordatorio as componer_y_enviar_recordatorio   # la del §2, con otro nombre


@shared_task(
    bind=True,
    autoretry_for=(SMTPException, ConnectionError),
    retry_backoff=5, retry_backoff_max=600, max_retries=8,   # cubre ~20 min de SMTP caído (módulo 26 §11)
)
def enviar_recordatorio(self, prestamo_id: int) -> None:
    prestamo = Prestamo.objects.select_related("socio", "ejemplar__libro").get(pk=prestamo_id)
    componer_y_enviar_recordatorio(prestamo.socio, [prestamo])

# prestamos/services.py: se pasa el pk, no el objeto (el porqué, en el módulo 26 §6)
transaction.on_commit(lambda: enviar_recordatorio.delay(prestamo.pk))
```

`django.tasks` (módulo 26) también saca el envío de la *request*, pero **no reintenta solo**: si el SMTP falla, la *task* queda en `FAILED` y hay que reenviarla. Vale para emails que el usuario puede volver a pedir (recuperar la contraseña, que es lo que hace Gastos). Si un email no puede perderse, Celery con `autoretry_for`.

---

## 5. Emails de error a los administradores

```python
ADMINS = ["equipo@biblioteca.example"]       # desde 6.0, strings (no tuplas)
```

Con `DEBUG=False`, Django envía un email a `ADMINS` por cada error 500 (con el *traceback*). En proyectos profesionales se prefiere un sistema de *monitoring* como Sentry (módulo 30): agrupa errores y no inunda el buzón.

---

## 6. *Tests*

El *test runner* usa automáticamente el *backend* `locmem`: nada sale de verdad y los mensajes se guardan en `mail.outbox`.

```python
from django.core import mail

def test_recordatorio(db, socio_con_prestamos):
    enviar_recordatorio(socio_con_prestamos, socio_con_prestamos.prestamos.all())

    assert len(mail.outbox) == 1
    m = mail.outbox[0]
    assert [str(d) for d in m.to] == ["Ana Gil <ana@example.com>"]  # m.to guarda los Address
    assert "vencen pronto" in m.subject
    assert m.alternatives[0].mimetype == "text/html"
    assert m.sent_using == "default"          # Django 6.1
```

Para ver los emails en desarrollo con una bandeja real, usa **Mailpit** (captura todo lo enviado por SMTP y lo muestra en una web). Ya está en el `docker-compose.yml` del módulo 00: `docker compose up -d mailpit` y abre `http://localhost:8025`. La configuración SMTP que apunta a él:

```python
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.smtp.EmailBackend",
                       "OPTIONS": {"host": "localhost", "port": 1025}}}
```

---

## ❌ Errores típicos

- Enviar emails de forma *sync* dentro de la *view*.
- Enviar dentro de una *transaction* sin `on_commit`.
- SMTP sin `timeout`.
- Solo HTML sin versión de texto.
- Concatenar nombres y direcciones de usuario.
- Credenciales SMTP en el código.

---

## 🏋️ Ejercicio

1. Configura `MAILERS` con consola en desarrollo y Mailpit en Docker. Comprueba los emails en `http://localhost:8025`.
2. Implementa `enviar_recordatorio(socio, prestamos)` con texto + HTML usando los *templates* del módulo 21.
3. Envía el recibo de una multa como PDF adjunto.
4. Escribe un *test* que compruebe destinatario, asunto, versión HTML y adjunto.

<details>
<summary>Solución</summary>

**1. `MAILERS`.** Consola por defecto en `base.py` (ya lo tenías desde el módulo 12) más los remitentes, y Mailpit opcional en `dev.py`:

```python
# base.py
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
DEFAULT_FROM_EMAIL = '"Biblioteca" <no-responder@biblioteca.example>'
SERVER_EMAIL = "errores@biblioteca.example"
```

```python
# dev.py (añade)
# Emails (módulo 22): consola por defecto; con USAR_MAILPIT=1 en .env, a Mailpit (http://localhost:8025)
if env.bool("USAR_MAILPIT", default=False):  # noqa: F405
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {"host": "localhost", "port": 1025, "timeout": 5},
        }
    }
```

```bash
docker compose up -d mailpit        # el servicio ya está en el docker-compose.yml del módulo 00
echo "USAR_MAILPIT=1" >> .env
uv run python manage.py shell -c "from django.core.mail import send_mail; send_mail('Hola', 'Prueba', None, ['ana@example.com'])"
# → aparece en http://localhost:8025
```

**2, 3. *Service* de emails.** La composición va en su propio módulo; las *tasks* (módulo 26) solo lo llamarán:

```python
# prestamos/emails.py — composición de emails (módulo 22)
from email.headerregistry import Address

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from .pdf import recibo_multa_pdf


def destinatario(usuario) -> Address:
    """Nunca f"{nombre} <{email}>": un nombre con saltos de línea inyectaría cabeceras."""
    return Address(display_name=usuario.get_full_name(), addr_spec=usuario.email)


def crear_recordatorio(socio, prestamos) -> EmailMultiAlternatives:
    contexto = {"socio": socio, "prestamos": prestamos, "site_url": settings.SITE_URL}
    mensaje = EmailMultiAlternatives(
        subject="Tus préstamos vencen pronto",
        body=render_to_string("emails/recordatorio.txt", contexto),
        to=[destinatario(socio)],
        reply_to=["biblioteca@biblioteca.example"],
        headers={"List-Unsubscribe": "<mailto:baja@biblioteca.example>"},
    )
    mensaje.attach_alternative(render_to_string("emails/recordatorio.html", contexto), "text/html")
    return mensaje


def enviar_recordatorio(socio, prestamos) -> None:
    crear_recordatorio(socio, prestamos).send()


def enviar_recibo_multa(multa) -> None:
    socio = multa.prestamo.socio
    mensaje = EmailMultiAlternatives(
        subject=f"Recibo de la multa nº {multa.pk}",
        body=(
            f"Hola {socio.get_short_name()}:\n\n"
            "Te adjuntamos el recibo de tu multa en PDF.\n\nBiblioteca"
        ),
        to=[destinatario(socio)],
    )
    mensaje.attach(f"recibo-{multa.pk}.pdf", recibo_multa_pdf(multa), "application/pdf")
    mensaje.send()
```

**4. *Tests*.** `mail.outbox` para el contenido y, además, un servidor SMTP de pega (un *fake*) con **aiosmtpd** (`uv add --dev aiosmtpd`) que demuestra que la configuración SMTP funciona de verdad, sin Docker. Es lo mismo que hace Mailpit:

```python
"""Ejercicio del módulo 22: emails con texto + HTML, adjunto y SMTP real (simulado)."""

import socket
from datetime import timedelta
from decimal import Decimal
from email import message_from_bytes, policy

import pytest
from aiosmtpd.controller import Controller
from django.core import mail
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.emails import enviar_recibo_multa, enviar_recordatorio
from prestamos.models import Multa, Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def socio_con_prestamos():
    socio = Usuario.objects.create_user("ana@example.com", nombre="Ana", apellidos="Gil")
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1")
    Prestamo.objects.create(
        ejemplar=ejemplar, socio=socio, fecha_limite=timezone.now() + timedelta(days=2)
    )
    return socio


def test_recordatorio(socio_con_prestamos):
    socio = socio_con_prestamos
    enviar_recordatorio(socio, socio.prestamos.all())

    assert len(mail.outbox) == 1
    m = mail.outbox[0]
    assert [str(d) for d in m.to] == ["Ana Gil <ana@example.com>"]  # m.to guarda los Address
    assert m.from_email == '"Biblioteca" <no-responder@biblioteca.example>'
    assert "vencen pronto" in m.subject
    assert "Dune" in m.body  # texto plano
    html, tipo = m.alternatives[0]
    assert tipo == "text/html" and "<table" in html
    assert m.extra_headers["List-Unsubscribe"] == "<mailto:baja@biblioteca.example>"
    assert m.sent_using == "default"  # Django 6.1


def test_recibo_adjunto(socio_con_prestamos):
    prestamo = socio_con_prestamos.prestamos.get()
    multa = Multa.objects.create(prestamo=prestamo, importe_base=Decimal("2.50"))
    enviar_recibo_multa(multa)

    (m,) = mail.outbox
    nombre, contenido, tipo = m.attachments[0]
    assert nombre == f"recibo-{multa.pk}.pdf"
    assert tipo == "application/pdf" and contenido.startswith(b"%PDF-")


def test_no_se_pueden_inyectar_cabeceras(socio_con_prestamos):
    socio = socio_con_prestamos
    socio.nombre = "Ana\nBcc: espia@example.com"
    with pytest.raises(ValueError):
        enviar_recordatorio(socio, socio.prestamos.all())
    assert mail.outbox == []


class Buzon:
    """Servidor SMTP de pega: guarda lo que recibe (como Mailpit, sin Docker)."""

    def __init__(self):
        self.mensajes = []

    async def handle_DATA(self, server, session, envelope):  # noqa: N802 (API de aiosmtpd)
        self.mensajes.append(
            message_from_bytes(envelope.content, policy=policy.default)
        )  # decodifica cabeceras
        return "250 OK"


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_envio_por_smtp(settings, socio_con_prestamos):
    buzon = Buzon()
    servidor = Controller(buzon, hostname="127.0.0.1", port=puerto_libre())
    servidor.start()
    try:
        settings.MAILERS = {  # lo mismo que dev.py con USAR_MAILPIT=1
            "default": {
                "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
                "OPTIONS": {"host": "127.0.0.1", "port": servidor.port, "timeout": 5},
            }
        }
        enviar_recordatorio(socio_con_prestamos, socio_con_prestamos.prestamos.all())
    finally:
        servidor.stop()

    (recibido,) = buzon.mensajes
    assert recibido["Subject"] == "Tus préstamos vencen pronto"
    assert recibido.get_content_type() == "multipart/alternative"
    tipos = [parte.get_content_type() for parte in recibido.iter_parts()]
    assert tipos == ["text/plain", "text/html"]
```

El *test* de *header injection* comprueba lo del §3: con `Address`, un nombre con `\n` hace fallar el envío en vez de colar un `Bcc:`.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué cambia `MAILERS` en Django 6.1 respecto a `EMAIL_BACKEND`?
2. ¿Por qué no enviar emails dentro de la *request*?
3. ¿Cómo evitas la *header injection* en un email?
4. ¿Cómo testeas que se ha enviado un email?
