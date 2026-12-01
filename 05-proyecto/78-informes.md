# 78 · Proyecto: informes mensuales en PDF, emails y *periodic tasks*

> **Objetivo:** el día 1 de cada mes, sin que nadie haga nada, cada hogar recibe su **informe del mes anterior en PDF** (WeasyPrint, a partir de un *template* de Django con CSS de impresión), por **email** (HTML + texto, con el PDF adjunto, en el idioma de cada miembro) y como notificación en la app. El informe también se puede generar bajo demanda y descargar desde la API. Y de paso, la *periodic task* que mantiene limpia la tabla de resultados de `django.tasks`.
>
> **Módulos que se aplican:** 19 (*management commands*), 20 (archivos), 21 (*templates* de email y PDF), 22 (email con `MAILERS`), 26 (Celery Beat, `django.tasks`), 28 (traducción y formatos), 38 (descargas), 76, 77.

![Primera página del informe mensual generado con WeasyPrint](img/78-informe-pdf.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El banco te manda cada mes un resumen en PDF sin que lo pidas. Gastos quiere lo mismo: el día 1, cada hogar recibe el informe del mes anterior. La versión ingenua es un *cron* del servidor que lanza un comando:

```python
for hogar in Hogar.objects.all():            # 10 000 hogares
    pdf = generar_pdf(hogar, mes)              # 1-2 s cada uno
    for miembro in hogar.miembros.all():
        send_mail(..., adjunto=pdf)            # SMTP: lento y a veces falla
```

1. **Tarda horas** y lo hace un solo proceso.
2. **Si falla en el hogar 6 000** (S3 no responde, el SMTP da un error), ¿qué haces? Si lo relanzas, los 5 999 primeros reciben el informe **dos veces**. Si no, 4 000 hogares se quedan sin él.
3. **¿Quién lo lanza?** Con dos servidores, dos *crons*: dos informes. ¿Y a qué hora, si el servidor está en UTC, un hogar en Madrid y otro en Los Ángeles?
4. **Un PDF que se pueda imprimir.** Cabecera y número de página en cada hoja, tablas que no se corten por la mitad, importes con el formato del idioma. Y cada miembro, el email en **su** idioma.

Las piezas: ***Celery Beat*** (un único *scheduler*, con la *time zone* del proyecto) para (3); una ***task* coordinadora que encola una *task* por hogar** (*fan-out*), cada una con su *retry*, para (1) y (2); **idempotencia** (excluir lo ya hecho, reservar lo que espera en la cola, `UniqueConstraint(hogar, mes)` y un `enviado_en` para el email) para que relanzar sea seguro; y **WeasyPrint** con un *template* de Django y ***CSS Paged Media*** para (4), con un email por destinatario en `django.tasks`.

### La idea en una imagen

![Beat, la coordinadora y una task por hogar](img/78-fanout.svg)

- **Beat no ejecuta nada.** Cada hora en punto (`crontab(minute=0)`) solo **encola un mensaje**; la coordinadora decide en qué zonas horarias son ya las 7:00 del día 1 (§2 y §6). Por eso debe haber **un único proceso Beat**: dos Beat, dos mensajes.
- **La coordinadora** hace una *query* (qué hogares tuvieron movimientos y aún no tienen informe) y encola `generar_informe(hogar, mes)` por cada uno. Termina en segundos.
- **Cada `generar_informe` es independiente**: se reparte entre los *workers*, se reintenta solo (`autoretry_for=(OSError,)`) y, si falla del todo, solo falta ese hogar.
- Al guardar el PDF, en `on_commit`: el *signal* `informe_generado` crea la notificación en la app (módulo 76) y se encola un email por miembro en `django.tasks`, cada uno traducido a su idioma.

**Analogía: el reparto de una editorial.** El despertador (Beat) no reparte periódicos: avisa al jefe de reparto (la coordinadora). El jefe mira la lista de suscriptores que aún no lo tienen y da a cada repartidor una dirección (una *task* por hogar). Si un repartidor pincha, se reintenta esa dirección; no se vuelve a repartir todo el barrio. Y como la lista excluye a quien ya lo tiene, y el jefe apunta a quién ha dado ya una dirección, si le avisan dos veces no se reparte nada dos veces.

El PDF sale de HTML: un *template* de Django que WeasyPrint convierte en páginas. Lo que no tiene el CSS de una web lo pone ***CSS Paged Media***:

![CSS Paged Media: cabecera, pie numerado y tablas que se parten bien](img/78-pagina.svg)

| | Celery (`@shared_task`) | `django.tasks` (`@task`) |
|---|---|---|
| Lo ejecuta | Un *worker* de Celery (`celery -A config worker`) | `manage.py db_worker` (servicio `tasks-worker`) |
| *Broker* | RabbitMQ | La propia base de datos (`django-tasks-db`) |
| Periódicas | Sí, con Beat | No |
| En este módulo | Coordinadora y `generar_informe` (PDF, S3) | `enviar_informe`: un email por destinatario |
| Si no arrancas su *worker* | Los informes no se generan | Los emails se quedan encolados para siempre |

### Pruébalo: un PDF paginado con un *template* de Django

Un *template* con lo esencial de `mensual.html`: cabecera de página con `string-set`, pie con `counter(page)` y una tabla que no cabe en una hoja A6.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/78-informe/`, fuera de Gastos. Crea ahí `informe_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (solo Pango, de abajo, va en el sistema) (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with 'django==6.1.*' --with weasyprint --with pypdfium2 python informe_lab.py
```

(WeasyPrint necesita Pango en el sistema: ya está en el contenedor de desarrollo, módulo 00, que también ve tu carpeta `~/cursos/labs`.)

```python
# informe_lab.py
import django
from django.conf import settings

settings.configure(TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates"}], LANGUAGE_CODE="es")
django.setup()
import pypdfium2 as pdfium
from django.template import engines
from django.utils import translation
from weasyprint import HTML

PLANTILLA = """<style>
  @page { size: A6; margin: 1.6cm 1cm;
          @top-left { content: string(cabecera); font-size: 7pt; }
          @bottom-right { content: "Página " counter(page) " / " counter(pages); font-size: 7pt; } }
  .cabecera { string-set: cabecera content(); }
  thead { display: table-header-group; }
</style>
<p class="cabecera">{{ hogar }} · octubre 2026</p>
<table><thead><tr><th>Concepto</th><th>Importe</th></tr></thead>
{% for concepto, importe in movimientos %}<tr><td>{{ concepto }}</td><td>{{ importe|floatformat:"2g" }} €</td></tr>{% endfor %}
</table>"""

movimientos = [("Muebles", -1234.5)] + [(f"Compra {n}", -n) for n in range(2, 25)]
with translation.override("es"):  # el idioma decide el formato: 1 234,50 en español, 1,234.50 en inglés
    html = engines["django"].from_string(PLANTILLA).render({"hogar": "Casa López & Ruiz", "movimientos": movimientos})
pdf = pdfium.PdfDocument(HTML(string=html).write_pdf())
for n, pagina in enumerate(pdf, 1):
    lineas = [linea for linea in pagina.get_textpage().get_text_range().splitlines() if linea.strip()]
    print(f"página {n} · cabecera: {lineas[-2]!r} · pie: {lineas[-1]!r}")
    print(f"         empieza por: {lineas[0]!r}, {lineas[1]!r}, {lineas[2]!r}")
```

```text
página 1 · cabecera: 'Casa López & Ruiz · octubre 2026' · pie: 'Página 1 / 2'
         empieza por: 'Casa López & Ruiz · octubre 2026', 'Concepto Importe', 'Muebles -1\xa0234,50 €'
página 2 · cabecera: 'Casa López & Ruiz · octubre 2026' · pie: 'Página 2 / 2'
         empieza por: 'Concepto Importe', 'Compra 17 -17,00 €', 'Compra 18 -18,00 €'
```

Lo que tienes que ver:

- **La cabecera y el pie salen en las dos páginas**, y WeasyPrint sabe cuántas hay (`counter(pages)`). La página 2 **empieza repitiendo la fila `Concepto Importe`** del `thead`.
- `floatformat:"2g"` dentro de `translation.override("es")` escribe `-1 234,50` con un espacio duro (`\xa0`) como separador de miles. Con `"en"`, `-1,234.50`.
- **Rómpelo:** cambia `content: string(cabecera)` por `content: "{{ hogar }}"`. La cabecera sale como `Casa López &amp; Ruiz`: el *autoescape* de Django escapa para HTML, y dentro del CSS eso se ve tal cual. Por eso el dato del usuario nunca entra en el CSS: se copia del documento con `string-set`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `CELERY_BEAT_SCHEDULE` + `crontab(...)` | Lanzar algo a una hora fija, en `CELERY_TIMEZONE` | Un *cron* por servidor, con la hora en UTC |
| **Un único** proceso Beat | Cada mensaje programado se encola una vez | Dos Beat: dos coordinadoras, el doble de mensajes |
| `DatabaseScheduler` | Pausar una *periodic task* desde el *backoffice* sin desplegar | Cambiar el código y desplegar para pararla |
| Coordinadora + una *task* por hogar (*fan-out*) | Repartir entre *workers*; *retry* por hogar | Un bucle de horas que, si falla, se repite entero |
| `.exclude(informes__mes=mes)` y una reserva por hogar en la coordinadora | Relanzarla no encola nada repetido, ni lo hecho ni lo que espera en la cola | Informes y emails duplicados si Beat se reinicia a las 7:00 |
| `UniqueConstraint(hogar, mes)` + `select_for_update` **del hogar** | Regenerar reemplaza; Beat y un usuario a la vez no chocan, también la primera vez | Dos informes del mismo mes, o un `IntegrityError` |
| `enviado_en` | El informe automático se manda una vez, aunque se genere dos | Un segundo email a cada miembro si la tarea se vuelve a entregar |
| PDF **fuera** de la *transaction* | No tener un *lock* abierto mientras WeasyPrint trabaja | *Transactions* de segundos que bloquean a otros |
| Nombre de archivo nuevo en cada generación | La URL cambia: ninguna *cache* sirve el PDF viejo | El navegador o la CDN enseñan el informe anterior |
| `string-set` en vez del dato en el CSS | Cabecera con datos del usuario, sin romper el CSS | `&amp;` en la cabecera, o una regla rota por unas comillas |
| `thead { display: table-header-group }` y `break-inside: avoid` | Tablas legibles al cambiar de página | Una página 2 sin cabecera de columnas; categorías partidas |
| `django.tasks` + `translation.override(usuario.idioma)` | Un email por destinatario, en su idioma, con sus reintentos (`core/emails.py`: `django.tasks` no reintenta solo) | Un fallo del SMTP con un miembro corta el envío al resto |
| `FileResponse(as_attachment=True)` | Descargar por trozos con el JWT y los *permissions* de siempre | Cargar el PDF entero en memoria, o servirlo sin control de acceso |
| Test de que las *tasks* de Beat existen | Detectar una errata en el nombre de la *task* | Te enteras cuando le toca ejecutarse, en los *logs* de Beat |

### Dónde encaja en Gastos

- **Antes.** El módulo 71 dejó `CELERY_TIMEZONE = TIME_ZONE` (`Europe/Madrid`) y la *queue* `emails` de `django.tasks`; el 75 instaló WeasyPrint; el 76 creó las notificaciones (aquí, `INFORME_LISTO`); el 77, `dashboard.calcular()`, que el informe reutiliza para que sus cifras sean **las mismas** que las de la pantalla.
- **Este módulo.** Crea la app `informes/` (`models.py` con `InformeMensual`, `services.py`, `tasks.py`, `signals.py`, `templates/informes/` con `mensual.html` y los dos *templates* del email, `api/`), añade `core/tasks.py` (limpieza de resultados de `django.tasks`) y dos entradas a `CELERY_BEAT_SCHEDULE` en `config/settings/base.py`.
- **Después.** El 79 lista las *periodic tasks* y permite pausarlas desde el *backoffice* (gracias al `DatabaseScheduler`). El 81 lista los informes y los descarga (`features/informes/pages/informes/informes.ts`, con `services/informes-api.ts`). En producción (`compose.prod.yaml`, módulo 83) corren el servicio `beat` (uno solo) y `tasks-worker` (el `db_worker` de los emails).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué una coordinadora que encola una <i>task</i> por hogar, y no una sola <i>task</i> con un bucle?</summary>

Porque el bucle es un proceso de horas: si falla en el hogar 6 000, o lo repites entero (y duplicas emails) o dejas sin informe al resto. Con una *task* por hogar, el trabajo se reparte entre todos los *workers*, cada hogar se reintenta por separado y un fallo afecta a un hogar, no a todos.
</details>

<details>
<summary>2. Beat se reinicia justo a las 7:00 y la coordinadora se ejecuta dos veces. ¿Qué pasa?</summary>

Nada malo, pero no gracias a una sola pieza. El `exclude` solo ve los informes **ya generados**, y a las 7:00 y un minuto casi ninguno lo está: los 10 000 siguen en la cola. Lo que evita encolarlos otra vez es la reserva (`cache.add` de cada hogar y mes, que caduca antes de la hora siguiente). Y si aun así dos `generar_informe` del mismo hogar corren a la vez, se bloquea **el hogar** (`select_for_update` del informe no serviría: la primera vez no existe, y un `FOR UPDATE` sin filas no bloquea nada), la segunda reemplaza el archivo y `enviado_en` hace que el email salga una sola vez.
</details>

<details>
<summary>3. ¿Por qué el PDF se genera antes del <code>transaction.atomic()</code> y no dentro?</summary>

Porque WeasyPrint tarda uno o dos segundos. Dentro de la *transaction*, la fila quedaría bloqueada por `select_for_update` todo ese tiempo. Fuera, la *transaction* solo guarda la fila: milisegundos (el archivo también se sube antes, porque con S3 es red).
</details>

<details>
<summary>4. Has programado <code>enviar_informe</code> con <code>django.tasks</code> y los emails no llegan nunca, sin ningún error. ¿Qué miras primero?</summary>

Que esté corriendo `manage.py db_worker` (el servicio `tasks-worker`). Las *tasks* de `django.tasks` **no las ejecuta Celery**: se guardan en PostgreSQL y las procesa su propio *worker*. Sin él, se quedan encoladas para siempre.
</details>

> **Ahora sí, el detalle.** El apartado siguiente resume el flujo. Después: Celery Beat y la limpieza de `django.tasks` (§2), el *model* `InformeMensual` (§3), el *template* del PDF con *CSS Paged Media* (§4), el *service* que genera y reemplaza (§5), las *tasks* y los *templates* del email (§6), la API de descarga (§7) y los tests que leen el texto del PDF (§8).

---

## El flujo

```
Celery Beat (cada hora en punto)
  └─▶ generar_informes_mensuales            coordinadora: en las zonas donde ya son las 7:00 del día 1,
                                            qué hogares tuvieron movimientos el mes pasado
        └─▶ generar_informe(hogar, mes) × N   una tarea por hogar (cola default)
              ├─ PDF: plantilla + WeasyPrint → S3        (InformeMensual, único por hogar y mes)
              ├─ signal informe_generado → notificación "Informe de 10/2026 disponible" (módulo 76)
              └─ django.tasks: enviar_informe(informe, usuario) × miembros   (cola "emails", db_worker)

API:  POST /hogares/{h}/informes/ {"mes": "2026-10"} → 202 (Location: …/informes/2026-10/, Retry-After: 2)
      GET …/informes/  ·  GET …/informes/2026-10/  ·  GET …/informes/2026-10/pdf/
```

## 1. Preparación

```bash
uv run python manage.py startapp informes
mkdir -p informes/api informes/tests informes/templates/informes
touch informes/api/__init__.py informes/tests/__init__.py && rm informes/tests.py informes/views.py
```

WeasyPrint ya se instaló en el módulo 75. Registra `"informes"` en `PROPIAS` y `path("", include("informes.api.urls"))` en `config/api_urls.py`.

## 2. *Periodic tasks* con Celery Beat

El diccionario ya existe: `purgar-claves-idempotencia` viene del módulo 73 (la *task* es del 39), `rescatar-tickets-atascados` del 74 y `rescatar-importaciones-atascadas` del 75. Aquí se añaden `informes-mensuales` y `limpiar-resultados-de-tareas`:

```python
# config/settings/base.py
# Tareas periódicas (módulo 78). Con el DatabaseScheduler de django-celery-beat se copian a la BD al
# arrancar Beat y se pueden pausar desde el backoffice (módulo 79). Horas en CELERY_TIMEZONE (Europe/Madrid).
CELERY_BEAT_SCHEDULE = {
    "purgar-claves-idempotencia": {  # módulo 39
        "task": "core.tasks.purgar_claves_idempotencia",
        "schedule": crontab(minute=0, hour=3),
    },
    "informes-mensuales": {  # cada hora: la tarea decide en qué zonas horarias son ya las 7:00 del día 1
        "task": "informes.tasks.generar_informes_mensuales",
        "schedule": crontab(minute=0),
    },
    "rescatar-tickets-atascados": {  # módulo 74: lo que se quedó en pendiente o procesando sin nadie
        "task": "tickets.tasks.rescatar_tickets_atascados",
        "schedule": crontab(minute="*/15"),
    },
    "rescatar-importaciones-atascadas": {  # módulo 75: lo mismo con los extractos
        "task": "importaciones.tasks.rescatar_importaciones_atascadas",
        "schedule": crontab(minute="7-59/15"),
    },
    "limpiar-resultados-de-tareas": {
        "task": "core.tasks.limpiar_resultados_de_tareas",
        "schedule": crontab(minute=30, hour=3),
    },
}
```

(Con `from celery.schedules import crontab` al principio de `base.py`.)

- **`crontab(minute=0)`: cada hora, no "el día 1 a las 7:00".** Las 7:00 de Madrid no son las 7:00 de nadie más: "este mes" depende de `hogar.zona_horaria` (módulo 77), y a las 7:00 de Madrid del 1 de noviembre en Los Ángeles aún son las 22:00 del 31 de octubre. Un informe de octubre hecho entonces dejaría fuera el último día. Por eso Beat lanza la coordinadora cada hora, y es ella la que decide en qué zonas ya toca (§6). Las horas de Beat se interpretan en `CELERY_TIMEZONE` (`Europe/Madrid`, desde el módulo 71), pero con `minute=0` da igual: el cambio de horario no mueve nada.
- **`DatabaseScheduler`** (el `beat` de producción arranca con él, módulo 83; en desarrollo, el comando de abajo): al iniciarse copia estas entradas a la base de datos, donde se pueden **pausar desde el *backoffice* de la app** (módulo 79) sin hacer un *deployment*. El código sigue siendo la fuente de la configuración inicial.
- **Un único proceso Beat** (módulo 26). Beat no ejecuta nada: solo encola mensajes (*messages*) a la hora indicada; los ejecutan los *workers*.

En desarrollo, tres terminales desde `backend/` (los comandos del README del repositorio):

```bash
uv run celery -A config worker -l info -Q default,ocr   # ejecuta las tasks de Celery: informes, tickets…
uv run celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler  # las encola a su hora
uv run python manage.py db_worker --queue-name "*"     # django.tasks: los emails con el PDF
```

La segunda *periodic task* limpia lo que `django.tasks` va dejando en la base de datos:

```python
# core/tasks.py
from celery import shared_task
from django.core.management import call_command


@shared_task(ignore_result=True)
def limpiar_resultados_de_tareas() -> None:
    """Los resultados de django.tasks se guardan en la BD (django-tasks-db): sin limpiar, la tabla crece sin fin."""
    call_command("prune_db_task_results", queue_name="*", min_age_days=14, failed_min_age_days=30)
```

`django-tasks-db` guarda el resultado de cada *task* (cada email enviado); sin limpieza, la tabla crece para siempre. El comando `prune_db_task_results` (de la propia librería) borra los terminados de hace más de 14 días y los fallidos de hace más de 30.

## 3. El *model*

```python
# informes/models.py
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from hogares.models import Hogar


def ruta_informe(instancia: "InformeMensual", nombre: str) -> str:
    # un nombre nuevo en cada generación: la URL vieja (y la caché del navegador) no sirven el PDF anterior
    return f"informes/{instancia.hogar_id}/{instancia.mes:%Y-%m}-{uuid.uuid4().hex[:8]}.pdf"


class InformeMensual(ModeloConFechas):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="informes")
    mes = models.DateField(_("mes"))
    archivo = models.FileField(upload_to=ruta_informe)
    tamano = models.PositiveIntegerField(default=0)
    generado_por = models.ForeignKey(  # null = generado automáticamente (Celery Beat)
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Cuándo se mandó a los miembros (null: todavía no). El automático se manda UNA vez aunque se genere dos (la
    # coordinadora relanzada, una tarea que se vuelve a entregar)
    enviado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("informe mensual")
        verbose_name_plural = _("informes mensuales")
        ordering = ["-mes"]
        constraints = [
            models.UniqueConstraint(fields=["hogar", "mes"], name="informe_unico_por_mes"),
            models.CheckConstraint(condition=Q(mes__day=1), name="informe_mes_dia_1"),
        ]

    def __str__(self):
        return f"{self.hogar} {self.mes:%Y-%m}"
```

```bash
uv run python manage.py makemigrations informes && uv run python manage.py migrate
```

- **Único por hogar y mes**: regenerar un informe reemplaza el anterior, nunca crea otro.
- **Un nombre de archivo nuevo en cada generación** (sufijo aleatorio): si se regenera, la URL cambia y ni el navegador ni una CDN pueden servir el PDF viejo desde su *cache*.
- **`generado_por` nulo = automático**: el *frontend* lo muestra como "generado automáticamente".

## 4. El *template* del PDF

Los *templates* de Django en este curso son solo para PDF y emails (módulo 21: la interfaz es Angular). WeasyPrint entiende **CSS de impresión** (*CSS Paged Media*): tamaño de página, márgenes, cabeceras (*headers*) y pies (*footers*) con numeración.

```django
{# informes/templates/informes/mensual.html #}
{% load i18n %}{% get_current_language as idioma %}<!doctype html>
<html lang="{{ idioma }}">
<head>
<meta charset="utf-8">
<title>{% translate "Informe mensual" %} · {{ hogar.nombre }}</title>
<style>
  @page {
    size: A4;
    margin: 2cm 1.6cm;
    /* el texto de la cabecera sale del propio documento (string-set): el nombre del hogar no entra en el CSS.
       El color de la categoría sí (abajo): por eso la base de datos solo admite #rrggbb (constraint del módulo 72) */
    @top-left { content: string(cabecera); font: 8pt "DejaVu Sans", sans-serif; color: #777; }
    @bottom-right { content: "{% translate 'Página' %} " counter(page) " / " counter(pages); font: 8pt "DejaVu Sans", sans-serif; color: #777; }
  }
  body { font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #222; }
  h1 { font-size: 18pt; margin: 0 0 4pt; }
  h2 { font-size: 12pt; margin: 18pt 0 6pt; border-bottom: 1px solid #ddd; padding-bottom: 3pt; }
  .sub { color: #666; margin: 0 0 14pt; }
  .cabecera { string-set: cabecera content(); }
  .tarjetas { width: 100%; border-collapse: separate; border-spacing: 6pt 0; margin: 0 -6pt; }
  .tarjetas td { background: #f4f6f8; padding: 8pt; width: 25%; }
  .tarjetas .cifra { font-size: 14pt; font-weight: bold; display: block; }
  table.datos { width: 100%; border-collapse: collapse; }
  table.datos th, table.datos td { text-align: left; padding: 3pt 4pt; border-bottom: 1px solid #eee; }
  table.datos .num { text-align: right; white-space: nowrap; }
  .barra { height: 7pt; background: #e0e0e0; }
  .barra span { display: block; height: 7pt; }
  .excedido { color: #c62828; font-weight: bold; }
  .grupo { break-inside: avoid; }        /* no partir una categoría corta entre dos páginas */
  thead { display: table-header-group; }  /* la cabecera de la tabla se repite en cada página */
</style>
</head>
<body>
  <h1>{% translate "Informe mensual" %}</h1>
  <p class="sub cabecera">{{ hogar.nombre }} · {{ resumen.mes|date:"F Y"|capfirst }}</p>

  <table class="tarjetas"><tr>
    <td>{% translate "Gastos" %}<span class="cifra">{{ resumen.gastos|floatformat:"2g" }} €</span></td>
    <td>{% translate "Ingresos" %}<span class="cifra">{{ resumen.ingresos|floatformat:"2g" }} €</span></td>
    <td>{% translate "Balance" %}<span class="cifra">{{ resumen.balance|floatformat:"2g" }} €</span></td>
    <td>{% translate "Frente al mes anterior" %}<span class="cifra">
      {% if resumen.variacion is None %}—{% else %}{% if resumen.variacion > 0 %}+{% endif %}{{ resumen.variacion|floatformat:1 }} %{% endif %}
    </span></td>
  </tr></table>

  <h2>{% translate "Gasto por categoría" %}</h2>
  <table class="datos">
    <thead><tr><th>{% translate "Categoría" %}</th><th style="width:45%"></th><th class="num">{% translate "Importe" %}</th><th class="num">%</th></tr></thead>
    {% for c in resumen.por_categoria %}
      <tr>
        <td>{{ c.nombre }}</td>
        <td><div class="barra"><span style="width: {{ c.porcentaje|stringformat:'.1f' }}%; background: {{ c.color }}"></span></div></td>
        <td class="num">{{ c.total|floatformat:"2g" }} €</td>
        <td class="num">{{ c.porcentaje|floatformat:1 }}</td>
      </tr>
    {% empty %}
      <tr><td colspan="4">{% translate "Sin gastos este mes." %}</td></tr>
    {% endfor %}
  </table>

  {% if resumen.presupuestos %}
    <h2>{% translate "Presupuestos" %}</h2>
    <table class="datos">
      <thead><tr><th>{% translate "Categoría" %}</th><th class="num">{% translate "Presupuesto" %}</th><th class="num">{% translate "Gastado" %}</th><th class="num">%</th></tr></thead>
      {% for p in resumen.presupuestos %}
        <tr{% if p.porcentaje >= 100 %} class="excedido"{% endif %}>
          <td>{{ p.categoria }}</td>
          <td class="num">{{ p.importe|floatformat:"2g" }} €</td>
          <td class="num">{{ p.gastado|floatformat:"2g" }} €</td>
          <td class="num">{{ p.porcentaje }}</td>
        </tr>
      {% endfor %}
    </table>
  {% endif %}

  <h2>{% translate "Movimientos" %}</h2>
  {% regroup movimientos by categoria as grupos %}
  {% for grupo in grupos %}
    <div class="grupo">
      <h3>{{ grupo.grouper|default_if_none:_("Sin categoría") }}</h3>
      <table class="datos">
        <thead><tr><th style="width:16%">{% translate "Fecha" %}</th><th>{% translate "Concepto" %}</th><th>{% translate "Cuenta" %}</th><th class="num">{% translate "Importe" %}</th></tr></thead>
        {% for m in grupo.list %}
          <tr><td>{{ m.fecha|date:"SHORT_DATE_FORMAT" }}</td><td>{{ m.concepto }}</td><td>{{ m.cuenta.nombre }}</td><td class="num">{{ m.importe|floatformat:"2g" }} €</td></tr>
        {% endfor %}
      </table>
    </div>
  {% empty %}
    <p>{% translate "No hay movimientos este mes." %}</p>
  {% endfor %}

  <p class="sub" style="margin-top: 20pt">{% blocktranslate with fecha=generado|date:"DATETIME_FORMAT" %}Generado el {{ fecha }}.{% endblocktranslate %}</p>
</body>
</html>
```

- **`@page` con cajas de margen** (`@top-left`, `@bottom-right`): cabecera y pie en cada página; `counter(page)` y `counter(pages)` numeran "Página 1 / 3".
- **`string-set`**: el texto de la cabecera de página (`string(cabecera)`) se copia del propio documento, del párrafo con la clase `cabecera`.

> 🔎 **Comprobado:** meter un dato del usuario directamente en el CSS (`content: "{{ hogar.nombre }}"`) es un error: el *autoescape* de Django convierte `&` en `&amp;` (que en CSS se ve tal cual) y un nombre con comillas rompe la regla. Con `escapejs` tampoco, porque produce escapes `\u0026` de JavaScript, que CSS no entiende. Con `string-set` el dato nunca entra en el CSS.

- **`thead { display: table-header-group }`** repite la cabecera de una tabla larga en cada página, y **`break-inside: avoid`** evita partir una categoría corta entre dos páginas.
- **`{% regroup movimientos by categoria as grupos %}`** agrupa en el *template*, sin *queries* extra. Agrupa elementos **consecutivos**: por eso el *service* ordena por `categoria__nombre` y `categoria_id` antes de la fecha.
- **Barras de porcentaje con `div`** de ancho variable: no hace falta una librería de gráficos (*charts*) para un PDF. `stringformat:'.1f'` asegura el punto decimal en el CSS aunque el idioma use coma (`width: 27,1%` no es CSS válido).
- **`floatformat:"2g"`**: dos decimales **con separador de miles según el idioma** activo (módulo 28).

> 🔎 **Comprobado** con Django 6.1: con el idioma `es`, `{{ 1234.5|floatformat:"2g" }}` produce `1 234,50` con un **espacio duro** (`\xa0`) como separador de miles, que es lo que recomienda la RAE para cifras; en inglés, `1,234.50`. Los tests comparan con `"1\xa0254,50 €"`.

## 5. El *service*

```python
# informes/signals.py
from django.dispatch import Signal

# Argumentos: informe, enviar (bool: si hay que mandarlo por email). Lo escuchan las notificaciones.
informe_generado = Signal()
```

```python
# informes/services.py
from datetime import date

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone, translation
from weasyprint import HTML, URLFetcher

from finanzas import dashboard
from finanzas.models import Movimiento
from hogares.models import Hogar

from .models import InformeMensual
from .signals import informe_generado


def contexto(hogar: Hogar, mes: date) -> dict:
    return {
        "hogar": hogar,
        "resumen": dashboard.calcular(hogar, mes),  # los mismos números que el dashboard (módulo 77)
        "movimientos": (
            Movimiento.objects.del_hogar(hogar)
            .del_mes(mes)
            .con_detalle()
            # {% regroup %} agrupa elementos CONSECUTIVOS: la lista debe venir ordenada por el grupo
            .order_by("categoria__nombre", "categoria_id", "fecha", "id")
        ),
        "generado": timezone.localtime(),
    }


def pdf(hogar: Hogar, mes: date, idioma: str | None = None) -> bytes:
    with translation.override(idioma or settings.LANGUAGE_CODE):
        html = render_to_string("informes/mensual.html", contexto(hogar, mes))
    # Sin red ni disco: el informe no necesita nada de fuera (estilos y gráfico van dentro del HTML), y así una URL
    # que acabara en el HTML o el CSS no podría pedir http://169.254.169.254/… (SSRF) ni leer file:///etc/… del servidor
    return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={"data"})).write_pdf()


def generar(hogar_id: int, mes: date, *, usuario=None, enviar: bool = True) -> InformeMensual:
    """Genera (o regenera) el PDF del mes. Idempotente: un informe por hogar y mes (restricción única)."""
    hogar = Hogar.objects.get(pk=hogar_id)
    contenido = pdf(hogar, mes)  # fuera de la transacción: puede tardar segundos
    # El archivo se sube ANTES de la transacción: con S3 es red, y dentro tendría el hogar bloqueado mientras tanto.
    # Si algo falla y ningún informe lo referencia (la transacción no se confirmó), se borra: quedaría huérfano
    campo = InformeMensual._meta.get_field("archivo")
    destino = campo.generate_filename(InformeMensual(hogar=hogar, mes=mes), "informe.pdf")
    nuevo = campo.storage.save(destino, ContentFile(contenido))
    try:
        with transaction.atomic():
            # Se bloquea el HOGAR, no el informe: la primera vez el informe no existe, y un SELECT … FOR UPDATE que no
            # encuentra filas no bloquea nada. Dos generaciones a la vez (Beat y un usuario) acabarían las dos en un
            # INSERT, y la segunda, en un IntegrityError por la restricción única. Así, la segunda espera y ve la fila.
            Hogar.objects.select_for_update().filter(pk=hogar_id).exists()
            informe = InformeMensual.objects.filter(hogar=hogar, mes=mes).first()
            anterior = informe.archivo.name if informe else None
            if informe is None:
                informe = InformeMensual(hogar=hogar, mes=mes)
            informe.generado_por = usuario
            informe.tamano = len(contenido)
            informe.archivo.name = nuevo
            # El email: si lo pide alguien, cada vez que lo pide; el automático (sin usuario), solo la primera vez
            enviar = enviar and (usuario is not None or informe.enviado_en is None)
            if enviar:
                informe.enviado_en = timezone.now()
            informe.save()
            if anterior:
                storage = informe.archivo.storage
                transaction.on_commit(lambda: storage.delete(anterior))
            transaction.on_commit(
                lambda: informe_generado.send_robust(sender=InformeMensual, informe=informe, enviar=enviar)
            )
            if enviar:
                transaction.on_commit(lambda: enviar_a_miembros(informe))
    except BaseException:
        # (y no "si salta una excepción": un on_commit que falle llega aquí con el informe ya guardado)
        if not InformeMensual.objects.filter(archivo=nuevo).exists():
            campo.storage.delete(nuevo)
        raise
    return informe


def enviar_a_miembros(informe: InformeMensual) -> None:
    from .tasks import enviar_informe

    for usuario_id in informe.hogar.membresias.filter(usuario__is_active=True).values_list("usuario_id", flat=True):
        enviar_informe.enqueue(informe.pk, usuario_id)
```

- **`campo.generate_filename(...)`** aplica `upload_to` (`ruta_informe`) a un informe sin guardar para obtener la ruta; `campo.storage.save(...)` sube el archivo y devuelve el nombre definitivo. Dentro de la transacción basta `informe.archivo.name = nuevo`: enlaza la fila con un archivo que ya está subido, sin volver a subirlo.
- **`get_current_language` en los *templates***: `LANGUAGE_CODE` no está en su contexto (no hay *context processor* de i18n), así que el `lang` del HTML sale del idioma activo: el de `translation.override`.
- **El PDF se genera fuera de la *transaction***: puede tardar uno o dos segundos y no tiene sentido mantener una *transaction* (y un *lock*) abierta mientras tanto.
- **Y se sube fuera**: con S3, guardar el archivo es una petición de red, y dentro del `atomic()` el hogar seguiría bloqueado mientras tanto. Dentro solo se asigna `archivo.name`. Si algo falla y **ningún informe referencia** el archivo nuevo, se borra; no "si salta una excepción", porque un `on_commit` que falle (encolar los emails, por ejemplo) también llega al `except`, y entonces el informe ya está guardado con ese archivo.
- **WeasyPrint, sin red ni disco** (`URLFetcher(allowed_protocols={"data"})`): por defecto descarga cualquier `http(s)://` o `file://` que aparezca en el HTML o el CSS. Hoy no hay forma de meter uno (el *autoescape* protege el HTML), pero es la defensa que se pregunta al hablar de generar PDF en el servidor: *SSRF* (que el servidor pida `http://169.254.169.254/…`, los metadatos de la nube) y lectura de archivos locales. El informe no necesita ningún recurso externo; solo se permiten `data:`.
- **`select_for_update` del hogar** al guardar: dos generaciones simultáneas del mismo mes (Beat y un usuario a la vez) van una detrás de otra. Bloquear la fila del informe no basta: la primera vez todavía no existe, y un `SELECT … FOR UPDATE` que no encuentra filas no bloquea nada; las dos harían el `INSERT` y la segunda acabaría en un `IntegrityError` (que no está en `autoretry_for`: la tarea fallaría y su PDF quedaría huérfano en el *storage*). Es la pregunta de entrevista de "¿qué bloquea `FOR UPDATE` si no hay filas?".
- **`enviado_en`**: el informe automático se manda **una** vez. La coordinadora relanzada o una tarea que se vuelve a entregar (`acks_late`, si el *worker* muere después del `COMMIT`) lo generan otra vez, pero el email no sale dos veces. Si un miembro pide que se mande, se manda: lo ha pedido.
- **El archivo anterior se borra en `on_commit`**, como los tickets (módulo 74).
- **Los mismos números que el *dashboard***: el contexto reutiliza `dashboard.calcular` (módulo 77). Un informe que no cuadra con la pantalla genera desconfianza.
- **El PDF se genera en el idioma del proyecto** (uno por hogar, compartido); cada email se escribe en el idioma de su destinatario.

## 6. Las *tasks*

```python
# informes/tasks.py
import logging
from datetime import date
from email.headerregistry import Address
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.tasks import task
from django.template.loader import render_to_string
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from core.emails import enviar_con_reintentos
from finanzas import dashboard
from finanzas.models import Movimiento
from hogares.models import Hogar

from . import services
from .models import InformeMensual

logger = logging.getLogger(__name__)


HORA_INFORMES = 7  # la hora DEL HOGAR a la que sale el informe del mes anterior


def mes_a_informar(ahora_local) -> date | None:
    """El mes cuyo informe toca en esa zona: el anterior, si allí es día 1 y ya son las 7:00. Si no, None."""
    if ahora_local.day != 1 or ahora_local.hour < HORA_INFORMES:
        return None
    return dashboard.mes_anterior(ahora_local.date())


@shared_task(ignore_result=True)
def generar_informes_mensuales() -> int:
    """Coordinadora, CADA HORA (Celery Beat): en cada zona horaria donde ya son las 7:00 del día 1, encola UNA
    tarea por hogar que aún no tenga su informe (módulo 26). Durante el resto del día 1 recoge los que una
    hora caída se dejara. Relanzarla no duplica nada: el `exclude` salta los hechos, la reserva los que esperan
    en la cola y `enviado_en` que el email salga dos veces."""
    ahora, total = timezone.now(), 0
    for zona in Hogar.objects.order_by().values_list("zona_horaria", flat=True).distinct():
        if (mes := mes_a_informar(ahora.astimezone(ZoneInfo(zona)))) is None:
            continue
        con_movimientos = Movimiento.objects.del_mes(mes).values("hogar_id").distinct()
        pendientes = (
            Hogar.objects.filter(zona_horaria=zona, pk__in=con_movimientos)
            .exclude(informes__mes=mes)
            .values_list("pk", flat=True)
        )
        encolados = 0
        for hogar_id in pendientes:
            # El exclude solo ve los informes YA generados: relanzada dentro de la misma hora (Beat que se reinicia),
            # volvería a encolar todos los que siguen en la cola. La reserva lo evita; el email, de todas formas,
            # sale una sola vez (enviado_en). Caduca antes de la siguiente hora, que recoge los que fallaron.
            if cache.add(f"informes:reservado:{hogar_id}:{mes:%Y-%m}", 1, timeout=50 * 60):
                generar_informe.delay(hogar_id, mes.isoformat())
                encolados += 1
        logger.info("Informes de %s encolados en %s: %s", f"{mes:%Y-%m}", zona, encolados)
        total += encolados
    return total


@shared_task(acks_late=True, autoretry_for=(OSError,), retry_backoff=60, max_retries=3)
def generar_informe(hogar_id: int, mes: str, usuario_id: int | None = None, enviar: bool = True) -> int:
    usuario = get_user_model().objects.filter(pk=usuario_id).first() if usuario_id else None
    return services.generar(hogar_id, date.fromisoformat(mes), usuario=usuario, enviar=enviar).pk


@task(queue_name="emails")  # django.tasks: un email por destinatario (y sus reintentos, core/emails.py)
def enviar_informe(informe_id: int, usuario_id: int) -> None:
    informe = InformeMensual.objects.select_related("hogar").get(pk=informe_id)
    usuario = get_user_model().objects.get(pk=usuario_id)
    with translation.override(usuario.idioma):
        contexto = {
            "usuario": usuario,
            "informe": informe,
            "resumen": dashboard.calcular(informe.hogar, informe.mes),
            "enlace": f"/hogares/{informe.hogar_id}/informes",
            "frontend_url": settings.FRONTEND_URL,
        }
        mensaje = EmailMultiAlternatives(
            subject=_("Tu informe de %(mes)s · %(hogar)s")
            % {"mes": f"{informe.mes:%m/%Y}", "hogar": informe.hogar.nombre},
            body=render_to_string("informes/email_informe.txt", contexto),
            to=[Address(display_name=usuario.get_full_name(), addr_spec=usuario.email)],  # módulo 22
        )
        mensaje.attach_alternative(render_to_string("informes/email_informe.html", contexto), "text/html")
    with informe.archivo.open("rb") as f:
        mensaje.attach(f"gastos-{informe.mes:%Y-%m}.pdf", f.read(), "application/pdf")
    enviar_con_reintentos(mensaje.send)
```

La coordinadora, por zonas:

- **"Día 1 y hora ≥ 7", no "hora == 7".** Si Beat está caído a las 7:00, la ejecución de las 8:00 recoge lo pendiente. Las zonas con media hora (India, UTC+5:30) también entran: a las 7:30 la hora ya es ≥ 7.
- **Una *query* por zona, no por hogar.** Una para saber qué zonas distintas hay (`values_list(...).distinct()`) y, por cada zona donde ya toca, una más: `con_movimientos` no se ejecuta aparte, entra como *subquery* en `pk__in`.
- **El `exclude(informes__mes=mes)`** hace que la hora siguiente no repita los informes ya hechos; **la reserva** (`cache.add` por hogar y mes, 50 minutos), que un Beat reiniciado a las 7:00 no vuelva a encolar los que siguen en la cola. Caduca antes de la hora siguiente, que así recoge los que fallaron.

- **La coordinadora reparte** (*fan-out*, módulo 26): una *query* para saber qué hogares tuvieron movimientos y una *task* por hogar. Con 10 000 hogares son 10 000 *tasks* pequeñas repartidas entre los *workers*, que se reintentan por separado, en lugar de un bucle de horas que, si falla en el hogar 6 000, hay que repetir entero.
- ***Idempotent***: `.exclude(informes__mes=mes)` más la reserva. Si Beat se reinicia justo a las 7:00 y la lanza dos veces, la segunda no encola nada; y aunque una tarea se repita, el email sale una vez (`enviado_en`).
- **`autoretry_for=(OSError,)`**: un fallo pasajero al escribir en S3 se reintenta.
- **El email usa `django.tasks`** (*queue* `emails`): una *task* por destinatario, con *templates* HTML y texto (módulos 21 y 22), dirección con `Address` (nunca concatenando texto, módulo 22) y el PDF adjunto leído del *storage*.

> ⚠️ **Las *tasks* de `django.tasks` no las ejecuta Celery.** Se guardan en PostgreSQL y las procesa `manage.py db_worker`. En producción es el servicio `tasks-worker` de `compose.prod.yaml` (módulos 64 y 83, `db_worker --queue-name "*"`); en desarrollo, el Compose solo trae la infraestructura, así que lánzalo en otra terminal con `uv run python manage.py db_worker --queue-name "*"`. Sin él, los emails se quedarían encolados para siempre.

Los *templates* del email:

```django
{# informes/templates/informes/email_informe.txt #}
{% load i18n %}{% blocktranslate with nombre=usuario.nombre %}Hola, {{ nombre }}:{% endblocktranslate %}

{% blocktranslate with mes=informe.mes|date:"F Y" hogar=informe.hogar.nombre %}Te adjuntamos el informe de {{ mes }} de «{{ hogar }}».{% endblocktranslate %}

{% translate "Gastos" %}: {{ resumen.gastos|floatformat:"2g" }} €
{% translate "Ingresos" %}: {{ resumen.ingresos|floatformat:"2g" }} €
{% translate "Balance" %}: {{ resumen.balance|floatformat:"2g" }} €
{% for c in resumen.por_categoria|slice:":3" %}
- {{ c.nombre }}: {{ c.total|floatformat:"2g" }} €{% endfor %}

{% translate "Ver en la app" %}: {{ frontend_url }}{{ enlace }}
```

```django
{# informes/templates/informes/email_informe.html #}
{% load i18n %}{% get_current_language as idioma %}<!doctype html>
<html lang="{{ idioma }}">
<body style="margin:0; padding:0; background:#f4f6f8; font-family: Arial, Helvetica, sans-serif; color:#222;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f8;">
    <tr><td align="center" style="padding:24px 12px;">
      <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px; width:100%; background:#ffffff; border-radius:8px;">
        <tr><td style="padding:24px;">
          <p style="margin:0 0 12px; font-size:16px;">{% blocktranslate with nombre=usuario.nombre %}Hola, {{ nombre }}:{% endblocktranslate %}</p>
          <p style="margin:0 0 20px; font-size:14px;">{% blocktranslate with mes=informe.mes|date:"F Y" hogar=informe.hogar.nombre %}Te adjuntamos el informe de {{ mes }} de «{{ hogar }}».{% endblocktranslate %}</p>
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
            <tr>
              <td style="padding:12px; background:#fdecea; font-size:13px;">{% translate "Gastos" %}<br><strong style="font-size:20px;">{{ resumen.gastos|floatformat:"2g" }} €</strong></td>
              <td style="padding:12px; background:#e8f5e9; font-size:13px;">{% translate "Ingresos" %}<br><strong style="font-size:20px;">{{ resumen.ingresos|floatformat:"2g" }} €</strong></td>
            </tr>
          </table>
          {% if resumen.por_categoria %}
            <p style="margin:20px 0 8px; font-size:14px; font-weight:bold;">{% translate "Donde más has gastado" %}</p>
            <table role="presentation" width="100%" cellpadding="6" cellspacing="0" style="font-size:13px;">
              {% for c in resumen.por_categoria|slice:":3" %}
                <tr><td style="border-bottom:1px solid #eee;"><span style="display:inline-block; width:10px; height:10px; background:{{ c.color }};"></span> {{ c.nombre }}</td>
                    <td align="right" style="border-bottom:1px solid #eee;">{{ c.total|floatformat:"2g" }} €</td></tr>
              {% endfor %}
            </table>
          {% endif %}
          <p style="margin:24px 0 0;"><a href="{{ frontend_url }}{{ enlace }}" style="background:#1565c0; color:#ffffff; padding:10px 16px; border-radius:4px; text-decoration:none; font-size:14px;">{% translate "Ver en la app" %}</a></p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
```

Maquetación con tablas, estilos en línea y 600 px de ancho máximo: lo que entienden Gmail y Outlook (módulo 21).

La notificación en la app la añade el *receiver* de `informe_generado` en `notificaciones/receivers.py`. Antes emite un *event* de hogar, `informes_cambiados`, como hacen los tickets y las importaciones (módulo 76): la notificación sube la campana, pero no refresca nada, y sin el *event* quien está en la pantalla "Informes" (módulo 81) vería el aviso con la lista sin el informe nuevo:

```python
# notificaciones/receivers.py
# ── Informes ──
@receiver(informe_generado, dispatch_uid="notif_informe_generado")
def al_generar_informe(sender, informe, **kwargs):
    emitir_a_hogar(informe.hogar_id, "informes_cambiados", {"id": informe.pk})  # quien está en "Informes" lo ve
    notificar(
        get_user_model().objects.filter(membresias__hogar_id=informe.hogar_id, is_active=True),
        tipo=T.INFORME_LISTO,
        titulo=_("Informe de %(mes)s disponible"),
        contexto={"mes": f"{informe.mes:%m/%Y}"},
        hogar=informe.hogar,
        enlace=f"/hogares/{informe.hogar_id}/informes",
    )
```

(Con `from informes.signals import informe_generado` en los *imports*; `emitir_a_hogar` ya estaba, del módulo 76.)

## 7. La API

```python
# informes/api/serializers.py
from django.utils import timezone
from rest_framework import serializers

from informes.models import InformeMensual


class InformeSerializer(serializers.ModelSerializer):
    mes = serializers.DateField(format="%Y-%m", read_only=True)
    automatico = serializers.SerializerMethodField()

    class Meta:
        model = InformeMensual
        fields = ["id", "mes", "tamano", "automatico", "creado", "actualizado"]
        read_only_fields = fields

    def get_automatico(self, informe) -> bool:
        return informe.generado_por_id is None


class GenerarInformeSerializer(serializers.Serializer):
    mes = serializers.DateField(input_formats=["%Y-%m"], help_text="AAAA-MM")
    enviar = serializers.BooleanField(default=False, help_text="Enviarlo también por email a los miembros")

    def validate_mes(self, valor):
        if valor > timezone.localdate():
            raise serializers.ValidationError("No se puede generar el informe de un mes futuro.")
        return valor.replace(day=1)


class InformeEncoladoSerializer(serializers.Serializer):
    mes = serializers.CharField()
    estado = serializers.CharField()
```

```python
# informes/api/views.py
from datetime import date

from django.http import FileResponse, Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from finanzas.api.views import DelHogarViewSet
from hogares.models import Membresia
from hogares.permissions import NIVEL
from informes.models import InformeMensual
from informes.tasks import generar_informe

from .serializers import GenerarInformeSerializer, InformeEncoladoSerializer, InformeSerializer


class InformeViewSet(DelHogarViewSet):
    """Informes mensuales en PDF: /informes/ · /informes/2026-10/ · /informes/2026-10/pdf/"""

    modelo = InformeMensual
    serializer_class = InformeSerializer
    http_method_names = ["get", "post", "head", "options"]
    pagination_class = None
    lookup_field = "mes"
    lookup_value_regex = r"\d{4}-\d{2}"

    def get_serializer_class(self):
        return GenerarInformeSerializer if self.action == "create" else InformeSerializer

    def get_throttles(self):
        # cada generación es un PDF de 1-2 s en el worker (y, con enviar, un email con adjunto a cada miembro)
        self.throttle_scope = "informes" if self.action == "create" else None
        return super().get_throttles()

    def get_object(self):
        anio, mes = map(int, self.kwargs["mes"].split("-"))
        try:
            informe = self.get_queryset().get(mes=date(anio, mes, 1))
        except (ValueError, InformeMensual.DoesNotExist) as e:  # ValueError: mes 13
            raise Http404 from e
        self.check_object_permissions(self.request, informe)
        return informe

    @extend_schema(request=GenerarInformeSerializer, responses={202: InformeEncoladoSerializer})
    def create(self, request, *args, **kwargs):
        """Genera (o regenera) un informe bajo demanda, en segundo plano."""
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        if entrada.validated_data["enviar"] and NIVEL[self.membresia.rol] < NIVEL[Membresia.Rol.ADMIN]:
            raise PermissionDenied("Solo un administrador del hogar puede enviarlo por email a todos los miembros.")
        mes = entrada.validated_data["mes"]
        generar_informe.delay(self.hogar.pk, mes.isoformat(), request.user.pk, entrada.validated_data["enviar"])
        # 202: aceptado, aún sin hacer. Location dice dónde estará el informe y Retry-After cuándo mirar (el PDF tarda
        # 1-2 s en el worker). Angular no mira: le avisa la notificación (módulo 76)
        ubicacion = self.reverse_action("detail", kwargs={"hogar_pk": self.hogar.pk, "mes": f"{mes:%Y-%m}"})
        return Response(
            {"mes": f"{mes:%Y-%m}", "estado": "generando"},
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": ubicacion, "Retry-After": "2"},
        )

    @extend_schema(responses={(200, "application/pdf"): OpenApiResponse(description="El PDF")})
    @action(detail=True, methods=["get"])
    def pdf(self, request, *args, **kwargs):
        informe = self.get_object()
        return FileResponse(  # se envía por trozos, sin cargar el PDF entero en memoria
            informe.archivo.open("rb"),
            as_attachment=True,  # Content-Disposition: attachment; filename="…" (lo lee Angular, módulo 51)
            filename=f"gastos-{informe.hogar.nombre}-{informe.mes:%Y-%m}.pdf",
            content_type="application/pdf",
        )
```

```python
# informes/api/urls.py
from rest_framework.routers import DefaultRouter

from .views import InformeViewSet

router = DefaultRouter()
router.register(r"hogares/(?P<hogar_pk>\d+)/informes", InformeViewSet, basename="informe")

urlpatterns = router.urls
```

- **El mes es el identificador en la URL** (`lookup_field = "mes"` con `lookup_value_regex`): `/informes/2026-10/pdf/` se lee mejor que `/informes/17/pdf/` y el *frontend* no necesita conocer ids.
- **El 202 dice dónde y cuándo mirar.** `202 Accepted` significa «aceptado, aún sin hacer». El *header* `Location` lleva la URL absoluta donde estará el informe (`…/informes/2026-10/`, la de `retrieve`; `reverse_action("detail", …)` la construye con la versión de la URL) y `Retry-After: 2`, los segundos que conviene esperar antes de mirar (el PDF tarda uno o dos en el *worker*). Es el patrón *asynchronous request-reply*: un cliente sin WebSocket (un *script*, otro servicio) hace `GET` a esa URL, que responde `404` mientras el informe no existe; al regenerarlo, lo que cambia al terminar es `actualizado`. Angular no consulta esa URL: le avisa la notificación del módulo 76.
- **`FileResponse`** envía el archivo por trozos y, con `as_attachment` y `filename`, pone el *header* `Content-Disposition: attachment; filename="…"`, que es la que lee la función de descarga del módulo 51. Aquí la descarga pasa por Django (con el JWT y los *permissions* de siempre); para archivos grandes, mejor una URL firmada como en los tickets (módulo 74).
- **Generar bajo demanda no envía emails** salvo que se pida (`enviar: true`): regenerar un informe para corregirlo no debe llenar el buzón de todo el hogar. Y pedirlo es cosa de **quien administra** el hogar (`403` para los demás): es un email con adjunto a cada miembro.
- **Con límite** (`throttle_scope = "informes"`, 10 por hora, en `get_throttles` solo para `create`): cada generación es un PDF de uno o dos segundos en el *worker*. Tickets e importaciones usan `subidas` por lo mismo.

```python
# config/settings/base.py, en REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        "informes": "10/hour",  # generar un informe bajo demanda (módulo 78)
```

## 8. Tests

```python
# informes/tests/test_informes.py
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pypdfium2 as pdfium
import pytest
from django.conf import settings
from django.core import mail

from config.celery import app
from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from informes import services
from informes.models import InformeMensual
from informes.tasks import generar_informes_mensuales
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
OCT = date(2026, 10, 1)


def texto_pdf(contenido: bytes) -> str:
    pdf = pdfium.PdfDocument(contenido)
    try:
        return "\n".join(p.get_textpage().get_text_range() for p in pdf)
    finally:
        pdf.close()


@pytest.fixture
def hogar_con_datos(hogar_con_roles):
    hogar, roles = hogar_con_roles
    hogar.nombre = "Piso Ruzafa"
    hogar.save()
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    MovimientoFactory(
        cuenta=cuenta, fecha=date(2026, 10, 2), importe=Decimal("-1234.50"), concepto="Muebles", categoria=comida
    )
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 5), importe=Decimal("-20"), concepto="Cine")
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 1), importe=Decimal("2000"), concepto="Nómina")
    return hogar, roles


def test_el_pdf_lleva_el_resumen_y_los_movimientos_agrupados(hogar_con_datos):
    hogar, _ = hogar_con_datos

    contenido = services.pdf(hogar, OCT, idioma="es")

    assert contenido.startswith(b"%PDF-")
    texto = texto_pdf(contenido)
    assert "Informe mensual" in texto and "Octubre 2026" in texto
    assert "Piso Ruzafa · Octubre 2026" in texto  # la cabecera de página (string-set)
    assert "1\xa0254,50 €" in texto  # gastos, con el formato español (separador de miles: espacio duro)
    assert "Muebles" in texto and "Sin categoría" in texto and "Página 1 / 1" in texto


def test_generar_guarda_notifica_y_envia_por_email(hogar_con_datos, django_capture_on_commit_callbacks, monkeypatch):
    hogar, roles = hogar_con_datos
    eventos = []
    monkeypatch.setattr("notificaciones.receivers.emitir_a_hogar", lambda *a: eventos.append(a))

    with django_capture_on_commit_callbacks(execute=True):
        informe = services.generar(hogar.pk, OCT)

    assert eventos == [(hogar.pk, "informes_cambiados", {"id": informe.pk})]  # la lista se refresca sola

    assert informe.tamano > 1000 and informe.archivo.name.startswith(f"informes/{hogar.pk}/2026-10-")
    assert Notificacion.objects.filter(tipo="informe_listo").count() == 3  # admin, miembro y lector
    assert len(mail.outbox) == 3
    correo = mail.outbox[0]
    assert correo.subject == "Tu informe de 10/2026 · Piso Ruzafa"
    assert correo.attachments[0][0] == "gastos-2026-10.pdf" and correo.attachments[0][2] == "application/pdf"
    assert "Ver en la app" in correo.alternatives[0][0] and "1\xa0254,50 €" in correo.body


def test_regenerar_reemplaza_el_archivo(hogar_con_datos, django_capture_on_commit_callbacks):
    hogar, _ = hogar_con_datos
    with django_capture_on_commit_callbacks(execute=True):
        primero = services.generar(hogar.pk, OCT, enviar=False)
    viejo = primero.archivo.name
    with django_capture_on_commit_callbacks(execute=True):
        segundo = services.generar(hogar.pk, OCT, enviar=False)

    assert segundo.pk == primero.pk and segundo.archivo.name != viejo
    assert not segundo.archivo.storage.exists(viejo)
    assert len(mail.outbox) == 0


def test_la_tarea_de_beat_genera_el_mes_anterior_una_sola_vez(hogar_con_datos, time_machine):
    hogar, _ = hogar_con_datos
    HogarFactory()  # sin movimientos en octubre: no recibe informe
    time_machine.move_to(datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))

    assert generar_informes_mensuales() == 1
    assert InformeMensual.objects.get().mes == OCT
    assert generar_informes_mensuales() == 0  # relanzarla no duplica nada


def test_el_informe_automatico_se_manda_una_vez_y_el_que_pide_alguien_cada_vez(
    hogar_con_datos, django_capture_on_commit_callbacks
):
    """La coordinadora relanzada o una tarea que se vuelve a entregar (acks_late) generan el informe otra vez, pero el
    email no sale dos veces (enviado_en). Si un miembro pide que se mande, se manda."""
    hogar, roles = hogar_con_datos
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)  # Beat
        services.generar(hogar.pk, OCT)  # Beat, otra vez
    assert len(mail.outbox) == 3  # uno por miembro, una vez
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT, usuario=roles["admin"], enviar=True)
    assert len(mail.outbox) == 6


def test_relanzar_la_coordinadora_no_vuelve_a_encolar_lo_que_espera(hogar_con_datos, time_machine, mocker):
    """El exclude solo ve los informes YA generados; los que siguen en la cola los salta la reserva."""
    from informes import tasks

    encolar = mocker.patch.object(tasks.generar_informe, "delay")
    time_machine.move_to(datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    assert generar_informes_mensuales() == 1
    assert generar_informes_mensuales() == 0  # ninguno se ha generado todavía: siguen en la cola
    assert encolar.call_count == 1
    time_machine.move_to(datetime(2026, 11, 1, 8, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    assert generar_informes_mensuales() == 1  # una hora después, si sigue sin informe, se vuelve a intentar


@pytest.mark.django_db(transaction=True)
def test_dos_generaciones_a_la_vez_la_primera_vez_no_chocan(hogar_con_datos, mocker):
    """El SELECT … FOR UPDATE del informe no bloquea nada cuando aún no existe: se bloquea el hogar."""
    import threading

    from django.db import connection

    hogar, _ = hogar_con_datos
    mocker.patch.object(services, "pdf", return_value=b"%PDF-1.7 informe")
    errores, barrera = [], threading.Barrier(2)

    def generar():
        try:
            barrera.wait()
            services.generar(hogar.pk, OCT, enviar=False)
        except Exception as e:  # noqa: BLE001  (se comprueba abajo)
            errores.append(e)
        finally:
            connection.close()

    hilos = [threading.Thread(target=generar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert errores == [] and InformeMensual.objects.filter(hogar=hogar, mes=OCT).count() == 1


def hogar_en(zona: str, mes: date) -> HogarFactory:
    hogar = HogarFactory(zona_horaria=zona)
    MovimientoFactory(cuenta=CuentaFactory(hogar=hogar), fecha=mes.replace(day=10))
    return hogar


A, M, L = "Pacific/Auckland", "Europe/Madrid", "America/Los_Angeles"


@pytest.mark.parametrize(
    "ahora_utc, esperados",
    [
        (datetime(2026, 10, 31, 17, 0), set()),  # Auckland: 1 nov 06:00 (UTC+13) → aún no
        (datetime(2026, 10, 31, 18, 0), {A}),  # Auckland: 1 nov 07:00
        (datetime(2026, 11, 1, 5, 0), {A}),  # Madrid: 06:00 → aún no; Auckland sigue en su día 1
        (datetime(2026, 11, 1, 6, 0), {A, M}),  # Madrid: 07:00 (UTC+1 en noviembre)
        (datetime(2026, 11, 1, 11, 0), {M}),  # Auckland: ya es día 2
        (datetime(2026, 11, 1, 15, 0), {M, L}),  # Los Ángeles: 07:00 (UTC−8)
    ],
)
def test_cada_zona_a_sus_7_del_dia_1(time_machine, ahora_utc, esperados):
    # Con la hora de Madrid para todos, Los Ángeles recibiría su octubre antes de que acabara (allí, 31 a las 22:00)
    for zona in (A, M, L):
        hogar_en(zona, OCT)
    time_machine.move_to(ahora_utc.replace(tzinfo=ZoneInfo("UTC")))
    generar_informes_mensuales()
    assert set(InformeMensual.objects.values_list("hogar__zona_horaria", flat=True)) == esperados
    assert all(i.mes == OCT for i in InformeMensual.objects.all())


def test_las_tareas_programadas_existen():
    """Un error tipográfico en CELERY_BEAT_SCHEDULE solo se notaría cuando le tocara ejecutarse…"""
    app.loader.import_default_modules()  # autodiscover_tasks es perezoso: importa los tasks.py como el worker
    for entrada in settings.CELERY_BEAT_SCHEDULE.values():
        assert entrada["task"] in app.tasks


def test_api_generar_listar_y_descargar(hogar_con_datos, cliente, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    base = f"/api/v1/hogares/{hogar.pk}/informes/"

    assert cliente(roles["lector"]).post(base, {"mes": "2026-10"}).status_code == 403
    assert cliente(roles["miembro"]).post(base, {"mes": "2999-01"}).status_code == 400
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["miembro"]).post(base, {"mes": "2026-10"})
    assert r.status_code == 202 and r.data == {"mes": "2026-10", "estado": "generando"}
    assert r["Location"] == f"http://testserver{base}2026-10/" and r["Retry-After"] == "2"  # dónde y cuándo mirar
    assert len(mail.outbox) == 0  # bajo demanda no se envía salvo que se pida

    lector = cliente(roles["lector"])
    assert [i["mes"] for i in lector.get(base).data] == ["2026-10"]
    assert lector.get(base + "2026-10/").data["automatico"] is False
    r = lector.get(base + "2026-10/pdf/")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"] == 'attachment; filename="gastos-Piso Ruzafa-2026-10.pdf"'
    assert b"".join(r.streaming_content).startswith(b"%PDF-")
    assert lector.get(base + "2026-09/pdf/").status_code == 404
    assert lector.get(base + "2026-13/pdf/").status_code == 404
    assert cliente(roles["ajeno"]).get(base).status_code == 404


def test_el_pdf_no_pide_nada_fuera_ni_al_disco(hogar_con_datos, monkeypatch):
    """Una URL que acabara en el HTML o el CSS no sale del servidor (SSRF) ni lee sus archivos: solo data:."""
    import urllib.request

    hogar, _ = hogar_con_datos
    pedidas = []
    abrir = urllib.request.OpenerDirector.open

    def registrar(self, peticion, *args, **kwargs):
        url = getattr(peticion, "full_url", peticion)
        if not url.startswith("data:"):
            pedidas.append(url)
        return abrir(self, peticion, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", registrar)
    html = (
        '<link rel="stylesheet" href="http://169.254.169.254/latest/meta-data/x.css">'
        '<img src="file:///etc/hostname"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'
    )
    monkeypatch.setattr(services, "render_to_string", lambda *a, **k: html)

    assert services.pdf(hogar, OCT).startswith(b"%PDF-")
    assert pedidas == []


def test_si_la_transaccion_falla_el_pdf_ya_subido_se_borra(hogar_con_datos, mocker):
    """El archivo se sube antes de la transacción (con S3 es red); si esta no se confirma, no queda huérfano."""
    hogar, _ = hogar_con_datos
    storage = InformeMensual._meta.get_field("archivo").storage
    subida = mocker.spy(storage, "save")
    mocker.patch.object(InformeMensual, "save", side_effect=RuntimeError("la base de datos se cae"))

    with pytest.raises(RuntimeError):
        services.generar(hogar.pk, OCT, enviar=False)

    assert subida.call_count == 1 and not storage.exists(subida.spy_return)


def test_api_enviar_solo_admin_y_con_limite(hogar_con_datos, cliente, monkeypatch):
    """Cada generación es un PDF en el worker; con enviar, un email con adjunto a cada miembro."""
    from django.core.cache import cache
    from rest_framework.throttling import ScopedRateThrottle

    hogar, roles = hogar_con_datos
    base = f"/api/v1/hogares/{hogar.pk}/informes/"
    encolados = []
    monkeypatch.setattr("informes.api.views.generar_informe.delay", lambda *a: encolados.append(a))
    assert cliente(roles["miembro"]).post(base, {"mes": "2026-10", "enviar": True}).status_code == 403
    assert cliente(roles["admin"]).post(base, {"mes": "2026-10", "enviar": True}).status_code == 202

    cache.clear()
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "informes": "2/hour"}
    )
    codigos = [cliente(roles["miembro"]).post(base, {"mes": "2026-10"}).status_code for _ in range(3)]
    assert codigos == [202, 202, 429] and len(encolados) == 3


def test_el_html_lleva_el_idioma_de_quien_lo_lee(hogar_con_datos, django_capture_on_commit_callbacks):
    """LANGUAGE_CODE no está en el contexto de un template (no hay context processor de i18n): el lang sale de
    get_current_language, el idioma activo al renderizar."""
    from django.template.loader import render_to_string
    from django.utils import translation

    hogar, roles = hogar_con_datos
    roles["admin"].idioma = "en"
    roles["admin"].save(update_fields=["idioma"])
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)

    def html_de(usuario):
        return next(c.alternatives[0][0] for c in mail.outbox if c.to[0].addr_spec == usuario.email)

    assert '<html lang="en">' in html_de(roles["admin"])
    assert '<html lang="es">' in html_de(roles["miembro"])

    with translation.override("en"):
        assert '<html lang="en">' in render_to_string("informes/mensual.html", services.contexto(hogar, OCT))
```

```bash
uv run pytest informes -q
uv run pytest -q
# todos en verde, 0 failed
```

- **El PDF se comprueba leyendo su texto** con pypdfium2: título, mes, la cabecera de página que pone `string-set`, importes con formato español, el "Sin categoría" del `regroup` y la numeración.
- **`test_las_tareas_programadas_existen`**: una errata (*typo*) en `CELERY_BEAT_SCHEDULE` no da ningún error al arrancar; solo se notaría cuando le tocara ejecutarse, en los *logs* de Beat.

> 🔎 **Comprobado:** `app.autodiscover_tasks()` es ***lazy***: los `tasks.py` se importan cuando arranca el *worker*, no al importar Django. En los tests, una *task* de un módulo que nadie importa (`core.tasks`) no está registrada en `app.tasks`, y el test fallaría aunque el nombre fuese correcto. Por eso el test llama antes a `app.loader.import_default_modules()`, que hace lo mismo que el *worker* al arrancar.

## 9. Pruébalo a mano

```bash
# Generar el de octubre para el hogar 1 y mandarlo por email (con el worker de Celery y el db_worker en marcha)
curl -s -X POST localhost:8000/api/v1/hogares/1/informes/ -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"mes": "2026-10", "enviar": true}'

# Descargarlo
curl -s localhost:8000/api/v1/hogares/1/informes/2026-10/pdf/ -H "Authorization: Bearer $TOKEN" -OJ

# Lo que encola la coordinadora para cada hogar, sin esperar al día 1: el informe de octubre del hogar 1.
# La coordinadora misma no haría nada fuera del día 1. Va a la cola default: el worker de Celery debe estar en marcha
uv run python manage.py shell -c "from informes.tasks import generar_informe; print(generar_informe.delay(1, '2026-10-01'))"
```

Los emails los verás en Mailpit (`http://localhost:8025`, módulo 64).

---

## ✅ Resultado de la fase

Informes mensuales automáticos y bajo demanda, con un PDF cuidado (cabeceras, numeración, tablas que se parten bien), emails traducidos con adjunto, notificación en la app, descarga autenticada y *periodic tasks* que se pueden pausar sin hacer un *deployment*.

## 🏋️ Ejercicio

1. **Las 48 horas**: el test del §8 mira horas sueltas. Escribe uno que ejecute la coordinadora cada hora durante dos días seguidos (del 31 de octubre a las 00:00 UTC al 1 de noviembre a las 23:00), con hogares en Auckland, Madrid, Los Ángeles y Calcuta (UTC+5:30), y compruebe que cada hogar recibe **exactamente un** informe.
2. **Gráfico en el PDF**: añade la evolución de 12 meses como un SVG generado en el *template* (WeasyPrint dibuja SVG en línea).
3. **Darse de baja**: añade a `Usuario` la opción de no recibir el informe por email y respétala en `enviar_a_miembros`; incluye el *header* `List-Unsubscribe` (módulo 22).
4. **Informe anual**: un segundo tipo de informe con los 12 meses, generado el 2 de enero.

<details>
<summary>Solución</summary>

**1. Las 48 horas.** Con el `hogar_en` del §8:

```python
# informes/tests/test_ejercicios.py
def test_un_dia_entero_cubre_todas_las_zonas_una_vez(time_machine):
    """El parametrizado de test_informes mira horas sueltas; este, dos días seguidos de ejecuciones horarias."""
    for z in ("Pacific/Auckland", "Europe/Madrid", "America/Los_Angeles", "Asia/Kolkata"):  # Kolkata: UTC+5:30
        hogar_en(z, OCT)
    hora = datetime(2026, 10, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    for h in range(48):  # dos días de ejecuciones horarias
        time_machine.move_to(hora.replace(day=31 if h < 24 else 1, month=10 if h < 24 else 11, hour=h % 24))
        generar_informes_mensuales()
    assert InformeMensual.objects.count() == 4  # cada hogar, una vez
```

Lo que comprueba que el parametrizado no ve: que ninguna hora del día 1 de una zona repite el informe (el `exclude`), que ninguna hora antes de las 7:00 lo genera, y que una zona con media hora (Calcuta) entra a las 7:30 porque la condición es "hora ≥ 7", no "hora == 7".

**2. Gráfico SVG.** Las cuentas en Python (el *template* solo dibuja) y el SVG en un *template* parcial (*partial*) que comparten el mensual y el anual:

```python
# informes/services.py
def grafico_evolucion(evolucion: list[dict], ancho: int = 500, alto: int = 110) -> dict:
    maximo = max([max(m["gastos"], m["ingresos"]) for m in evolucion] + [Decimal("1")])
    paso = ancho / len(evolucion)
    barra = paso * 0.36

    def altura(valor):
        return round(float(valor / maximo) * alto, 1)

    barras = []
    for i, m in enumerate(evolucion):
        x = round(i * paso + paso * 0.12, 1)
        g, ing = altura(m["gastos"]), altura(m["ingresos"])
        barras.append(
            {
                "x_gasto": x,
                "x_ingreso": round(x + barra, 1),
                "ancho": round(barra, 1),
                "y_gasto": round(alto - g, 1),
                "alto_gasto": g,
                "y_ingreso": round(alto - ing, 1),
                "alto_ingreso": ing,
                "x_texto": round(x + barra, 1),
                "etiqueta": f"{m['mes']:%m/%y}",
            }
        )
    return {"ancho": ancho, "alto": alto, "alto_total": alto + 14, "barras": barras}
```

```html
<!-- informes/templates/informes/parciales/grafico.html -->
{% load i18n l10n %}{# Evolución de 12 meses en SVG en línea: WeasyPrint lo dibuja como vectores (nítido al imprimir) #}
{# localize off: con el idioma español, {{ 12.5 }} se escribiría "12,5" y el SVG quedaría roto #}
{% localize off %}
<svg class="grafico" viewBox="0 0 {{ grafico.ancho }} {{ grafico.alto_total }}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{% translate 'Gastos e ingresos de los últimos 12 meses' %}">
  <line x1="0" y1="{{ grafico.alto }}" x2="{{ grafico.ancho }}" y2="{{ grafico.alto }}" stroke="#bbb" stroke-width="0.5"/>
  {% for b in grafico.barras %}
    <rect x="{{ b.x_gasto }}" y="{{ b.y_gasto }}" width="{{ b.ancho }}" height="{{ b.alto_gasto }}" fill="#e57373"/>
    <rect x="{{ b.x_ingreso }}" y="{{ b.y_ingreso }}" width="{{ b.ancho }}" height="{{ b.alto_ingreso }}" fill="#81c784"/>
    <text x="{{ b.x_texto }}" y="{{ grafico.alto_total }}" font-size="7" text-anchor="middle" fill="#666">{{ b.etiqueta }}</text>
  {% endfor %}
</svg>
{% endlocalize %}
<p class="leyenda"><span style="background:#e57373"></span>{% translate "Gastos" %} <span style="background:#81c784"></span>{% translate "Ingresos" %}</p>
```

La trampa es el `{% localize off %}`. Con el idioma español, Django escribe `{{ 12.5 }}` como `12,5`, y `height="12,5"` no es un número para SVG: las barras desaparecen **sin error**. El test lo vigila con una *regular expression* sobre los atributos. En `mensual.html` basta con `{% include "informes/parciales/grafico.html" %}` bajo un `<h2>` y unos estilos: `.grafico { width: 100%; height: 4.4cm; }`.

**3. Darse de baja.** `recibir_informes = models.BooleanField(default=True)` en `Usuario`; `enviar_a_miembros` filtra `usuario__recibir_informes=True`; y el email lleva los dos *headers* y un enlace en el pie:

```python
# informes/services.py
# ── Baja de los emails de informes (ejercicio 3) ──
SAL_BAJA = "informes.baja"


def token_baja(usuario) -> str:
    # Firmado con SECRET_KEY (y aceptado con SECRET_KEY_FALLBACKS al rotar). Sin caducidad a propósito:
    # un enlace de baja de un email de hace un año tiene que seguir funcionando.
    return signing.dumps(usuario.pk, salt=SAL_BAJA)


def usuario_de_token(token: str):
    from django.contrib.auth import get_user_model

    try:
        return get_user_model().objects.filter(pk=signing.loads(token, salt=SAL_BAJA)).first()
    except signing.BadSignature:
        return None


def dar_de_baja(token: str) -> bool:
    usuario = usuario_de_token(token)
    if usuario is None:
        return False
    if usuario.recibir_informes:
        usuario.recibir_informes = False
        usuario.save(update_fields=["recibir_informes"])
    return True
```

```python
# informes/tasks.py
@task(queue_name="emails")  # django.tasks: un email por destinatario (y sus reintentos, core/emails.py)
def enviar_informe(informe_id: int, usuario_id: int) -> None:
    informe = InformeMensual.objects.select_related("hogar").get(pk=informe_id)
    usuario = get_user_model().objects.get(pk=usuario_id)
    token = services.token_baja(usuario)
    with translation.override(usuario.idioma):
        if informe.es_anual:
            resumen = services.contexto_anual(informe.hogar, informe.mes.year)["resumen"]
            asunto = _("Tu informe anual de %(anio)s · %(hogar)s") % {
                "anio": informe.periodo,
                "hogar": informe.hogar.nombre,
            }
        else:
            resumen = dashboard.calcular(informe.hogar, informe.mes)
            asunto = _("Tu informe de %(mes)s · %(hogar)s") % {
                "mes": f"{informe.mes:%m/%Y}",
                "hogar": informe.hogar.nombre,
            }
        contexto = {
            "usuario": usuario,
            "informe": informe,
            "periodo": services.nombre_periodo(informe),
            "resumen": resumen,
            "enlace": f"/hogares/{informe.hogar_id}/informes",
            "frontend_url": settings.FRONTEND_URL,
            "enlace_baja": f"{settings.FRONTEND_URL}/baja-informes?token={token}",  # página con un botón
        }
        mensaje = EmailMultiAlternatives(
            subject=asunto,
            body=render_to_string("informes/email_informe.txt", contexto),
            to=[Address(display_name=usuario.get_full_name(), addr_spec=usuario.email)],  # módulo 22
            headers={
                # RFC 2369 + RFC 8058 (baja en un clic): el cliente de correo hace un POST a esta URL, sin
                # pasar por el navegador. Gmail y Yahoo la exigen a quien envía correo masivo desde 2024.
                "List-Unsubscribe": f"<{settings.FRONTEND_URL}/api/v1/informes/baja/{token}/>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            },
        )
        mensaje.attach_alternative(render_to_string("informes/email_informe.html", contexto), "text/html")
    with informe.archivo.open("rb") as f:
        mensaje.attach(f"gastos-{informe.periodo}.pdf", f.read(), "application/pdf")
    enviar_con_reintentos(mensaje.send)
```

```python
# informes/api/views.py (+ path("informes/baja/<str:token>/", ...) en urls.py y "baja": "30/hour" en las tasas)
class BajaInformes(APIView):
    """POST /informes/baja/<token>/: la URL de `List-Unsubscribe` (baja en un clic, RFC 8058).

    Sin sesión: la hace el cliente de correo, o la página de baja del frontend. Solo POST: un GET no
    puede cambiar nada, porque los antivirus y los clientes de correo abren los enlaces para analizarlos.
    """

    authentication_classes = []  # sin sesión ni CSRF: el token firmado ES la autorización
    permission_classes = [AllowAny]
    throttle_scope = "baja"  # por IP: el token no se puede adivinar, pero no hace falta dejar probar

    @extend_schema(request=None, responses={204: None, 400: None})
    def post(self, request, version, token):
        if not services.dar_de_baja(token):
            return Response({"detail": "Enlace no válido."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
```

¿Por qué dos enlaces? `List-Unsubscribe` + `List-Unsubscribe-Post` es la **baja en un clic** (RFC 8058): el cliente de correo muestra "Cancelar suscripción" junto al remitente y hace él mismo un `POST` a la API. Gmail y Yahoo la exigen a los remitentes masivos desde 2024. El enlace del pie es para las personas, y lleva a una página del *frontend* con un botón, porque el proyecto no usa *templates* de Django para páginas:

```typescript
// features/informes/pages/baja-informes/baja-informes.ts (ruta pública: { path: 'baja-informes', loadComponent: … })
import { Component, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { firstValueFrom } from 'rxjs';

import { InformesApi } from '../../services/informes-api';

/**
 * /baja-informes?token=…: el enlace del pie del email (módulo 78). Pública: no hace falta iniciar sesión.
 * El email lleva además la cabecera List-Unsubscribe, con la que el propio cliente de correo da de baja.
 * Pide un clic a propósito: abrir el enlace (o que lo abra un antivirus) no cambia nada.
 */
@Component({
  selector: 'app-baja-informes',
  imports: [MatCardModule, MatButtonModule],
  templateUrl: './baja-informes.html',
})
export default class BajaInformes {
  private readonly api = inject(InformesApi);
  readonly token = input<string>(); // ?token=… (withComponentInputBinding)
  protected readonly estado = signal<'inicio' | 'enviando' | 'hecho' | 'error'>('inicio');

  protected async darseDeBaja() {
    this.estado.set('enviando');
    try {
      await firstValueFrom(this.api.baja(this.token()!));
      this.estado.set('hecho');
    } catch {
      this.estado.set('error');
    }
  }
}
```

```html
<!-- features/informes/pages/baja-informes/baja-informes.html -->
<div class="grid min-h-full place-items-center p-4">
  <mat-card class="w-full max-w-sm">
    <mat-card-header><mat-card-title>Informes por email</mat-card-title></mat-card-header>
    <mat-card-content class="mt-4">
      @switch (estado()) {
        @case ('hecho') {
          <p role="status">
            Listo: ya no recibirás los informes por email. Puedes volver a activarlos en tus
            preferencias.
          </p>
        }
        @case ('error') {
          <p role="alert" class="text-error">
            El enlace no es válido. Entra en la app y cámbialo en tus preferencias.
          </p>
        }
        @default {
          <p class="mb-4">¿Dejar de recibir los informes mensuales y anuales por email?</p>
          <button
            mat-flat-button
            (click)="darseDeBaja()"
            [disabled]="!token() || estado() === 'enviando'"
          >
            Dejar de recibirlos
          </button>
        }
      }
    </mat-card-content>
  </mat-card>
</div>
```

La *page* no hace HTTP: se lo pide al *service* de su *feature*, `InformesApi`, que gana un método:

```typescript
// features/informes/services/informes-api.ts (extracto)
  /** El enlace del pie del email (módulo 78): pública, sin sesión; el token firmado dice quién se da de baja. */
  baja(token: string) {
    return this.http.post(`${this.api}/informes/baja/${token}/`, null);
  }
```

El usuario puede volver a activarlos desde las preferencias del módulo 76, que ganan el campo `recibir_informes`. Con un segundo *serializer* usando `InformeMensual.Tipo` vuelve el aviso de enums duplicados de drf-spectacular: otra entrada en `ENUM_NAME_OVERRIDES` (`"TipoInformeEnum": "informes.models.InformeMensual.Tipo"`).

**4. Informe anual.** En vez de un *model* nuevo, un campo `tipo` en el que ya existe. El almacenamiento, la descarga, el envío y las notificaciones son idénticos. El anual guarda `mes = 1 de enero` y las restricciones lo garantizan:

```python
class InformeMensual(ModeloConFechas):
    class Tipo(models.TextChoices):
        MENSUAL = "mensual", _("Mensual")
        ANUAL = "anual", _("Anual")

    tipo = models.CharField(max_length=7, choices=Tipo, default=Tipo.MENSUAL)
    ...
        constraints = [
            models.UniqueConstraint(fields=["hogar", "tipo", "mes"], name="informe_unico_por_periodo"),
            models.CheckConstraint(condition=Q(mes__day=1), name="informe_mes_dia_1"),
            models.CheckConstraint(condition=Q(tipo="mensual") | Q(mes__month=1), name="informe_anual_en_enero"),
        ]

    @property
    def periodo(self) -> str:
        """2026-10 (mensual) o 2026 (anual): en la URL, en el nombre del archivo y en el adjunto."""
        return f"{self.mes:%Y}" if self.es_anual else f"{self.mes:%Y-%m}"
```

> 💡 El nombre `InformeMensual` ya no es exacto. Renombrar un *model* es una *migration* `RenameModel` sencilla, pero toca todas las importaciones. Aquí se deja así y lo dice el *docstring*; en un proyecto real lo apuntarías como deuda técnica (*technical debt*), por ejemplo en un ADR.

Con dos tipos, la coordinadora mensual mira solo los informes `MENSUAL` (con una *subquery* explícita: con dos condiciones sobre una relación múltiple, `exclude(informes__tipo=…, informes__mes=…)` no garantiza que las dos se cumplan en **la misma** fila; está documentado en "Spanning multi-valued relationships"), y una segunda coordinadora genera el anual el 2 de enero:

```python
# informes/tasks.py
    ...
    ahora, total = timezone.now(), 0
    for zona in Hogar.objects.order_by().values_list("zona_horaria", flat=True).distinct():
        if (mes := mes_a_informar(ahora.astimezone(ZoneInfo(zona)))) is None:
            continue
        con_movimientos = Movimiento.objects.del_mes(mes).values("hogar_id").distinct()
        ya_hechos = InformeMensual.objects.filter(tipo=InformeMensual.Tipo.MENSUAL, mes=mes).values("hogar_id")
        pendientes = (
            Hogar.objects.filter(zona_horaria=zona, pk__in=con_movimientos)
            .exclude(pk__in=ya_hechos)
            .values_list("pk", flat=True)
        )
        encolados = 0
        for hogar_id in pendientes:
            if cache.add(f"informes:reservado:{hogar_id}:{mes:%Y-%m}", 1, timeout=50 * 60):  # la reserva, igual
                generar_informe.delay(hogar_id, mes.isoformat())
                encolados += 1
        logger.info("Informes de %s encolados en %s: %s", f"{mes:%Y-%m}", zona, encolados)
        total += encolados
    return total




@shared_task(ignore_result=True)
def generar_informes_anuales() -> int:
    """El 2 de enero (ejercicio 4): el informe del año anterior para cada hogar con movimientos en él."""
    anio = timezone.localdate().year - 1
    enero = date(anio, 1, 1)
    con_movimientos = (
        Movimiento.objects.filter(fecha__gte=enero, fecha__lt=date(anio + 1, 1, 1)).values("hogar_id").distinct()
    )
    ya_hechos = InformeMensual.objects.filter(tipo=InformeMensual.Tipo.ANUAL, mes=enero).values("hogar_id")
    pendientes = Hogar.objects.filter(pk__in=con_movimientos).exclude(pk__in=ya_hechos).values_list("pk", flat=True)
    encolados = 0
    for hogar_id in pendientes:  # la misma reserva que los mensuales: relanzarla no encola dos veces
        if cache.add(f"informes:reservado:{hogar_id}:{anio}", 1, timeout=50 * 60):
            generar_informe.delay(hogar_id, enero.isoformat(), tipo=InformeMensual.Tipo.ANUAL)
            encolados += 1
    return encolados
```

```python
# settings/base.py — CELERY_BEAT_SCHEDULE
    "informes-anuales": {
        "task": "informes.tasks.generar_informes_anuales",
        "schedule": crontab(minute=0, hour=7, day_of_month=2, month_of_year=1),
    },
```

El contexto del PDF anual reutiliza las piezas del dashboard sobre un rango de 12 meses:

```python
def contexto_anual(hogar: Hogar, anio: int) -> dict:
    """Ejercicio 4: el año entero con las mismas piezas del dashboard, sobre un rango de 12 meses."""
    del_anio = Movimiento.objects.del_hogar(hogar).filter(fecha__gte=date(anio, 1, 1), fecha__lt=date(anio + 1, 1, 1))
    t = del_anio.aggregate(
        gastos=Coalesce(Sum("importe", filter=Q(importe__lt=0)), CERO),
        ingresos=Coalesce(Sum("importe", filter=Q(importe__gt=0)), CERO),
        num=Count("id"),
    )
    evolucion = [m | {"balance": m["ingresos"] - m["gastos"]} for m in dashboard.evolucion(hogar, date(anio, 12, 1))]
    return {
        "hogar": hogar,
        "anio": anio,
        "resumen": {
            "gastos": -t["gastos"],
            "ingresos": t["ingresos"],
            "balance": t["ingresos"] + t["gastos"],
            "num_movimientos": t["num"],
            "por_categoria": dashboard.por_categoria(del_anio),
            "evolucion": evolucion,
            "top_comercios": list(
                del_anio.gastos()
                .filter(comercio__isnull=False)
                .values("comercio", nombre=F("comercio__nombre"))
                .annotate(total=-Sum("importe"), veces=Count("id"))
                .order_by("-total")[:10]
            ),
        },
        "grafico": grafico_evolucion(evolucion),
        "generado": timezone.localtime(),
    }
```

`anual.html` repite los estilos de `mensual.html`, con las tarjetas del año, el gráfico, una tabla mes a mes, el gasto por categoría y los 10 comercios principales. `generar()` y la *task* reciben `tipo`; el asunto y el adjunto (`gastos-2026.pdf`) salen de `informe.periodo`. La coordinadora anual se parece a la mensual en el reparto (una *task* por hogar), el `exclude` de los ya hechos y la reserva, pero se lanza una sola vez, con `crontab(minute=0, hour=7, day_of_month=2, month_of_year=1)`. Aquí sí vale una hora fija de Madrid: el 2 de enero a las 7:00 de Madrid, el año ya ha terminado en todas las zonas horarias (en la más atrasada, UTC−12, son las 18:00 del día 1). Por eso el enunciado dice "el 2 de enero" y no "el 1". En la API, `lookup_field = "periodo"` con `lookup_value_regex = r"\d{4}(-\d{2})?"`:

```python
    def get_object(self):
        periodo = self.kwargs["periodo"]
        try:
            if len(periodo) == 4:
                informe = self.get_queryset().get(tipo=InformeMensual.Tipo.ANUAL, mes=date(int(periodo), 1, 1))
            else:
                anio, mes = map(int, periodo.split("-"))
                informe = self.get_queryset().get(tipo=InformeMensual.Tipo.MENSUAL, mes=date(anio, mes, 1))
        except (ValueError, InformeMensual.DoesNotExist) as e:  # ValueError: mes 13
            raise Http404 from e
        self.check_object_permissions(self.request, informe)
        return informe
```

`GenerarInformeSerializer` gana `tipo` (y rechaza un anual del año en curso), y en el *frontend* la lista muestra "Año 2026" y descarga por `periodo`. En `create`, el `Location` del 202 también va por periodo: `reverse_action("detail", kwargs={"hogar_pk": …, "periodo": periodo})`, `…/informes/2026/` para el anual.

Tests (`informes/tests/test_ejercicios.py`). La *fixture* `hogar_con_datos` y `texto_pdf` pasan a `informes/tests/conftest.py`:

```python
# informes/tests/test_ejercicios.py
import re
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.template.loader import render_to_string

from conftest import CuentaFactory, HogarFactory, MovimientoFactory, UsuarioFactory
from informes import services
from informes.models import InformeMensual
from informes.tasks import generar_informes_anuales, generar_informes_mensuales

from .conftest import OCT, texto_pdf

pytestmark = pytest.mark.django_db
T = InformeMensual.Tipo


# ── 1. Las 48 horas: cada zona, una vez (también las de media hora) ──
def hogar_en(zona: str, mes: date) -> HogarFactory:
    hogar = HogarFactory(zona_horaria=zona)
    MovimientoFactory(cuenta=CuentaFactory(hogar=hogar), fecha=mes.replace(day=10))
    return hogar


def test_un_dia_entero_cubre_todas_las_zonas_una_vez(time_machine):
    """El parametrizado de test_informes mira horas sueltas; este, dos días seguidos de ejecuciones horarias."""
    for z in ("Pacific/Auckland", "Europe/Madrid", "America/Los_Angeles", "Asia/Kolkata"):  # Kolkata: UTC+5:30
        hogar_en(z, OCT)
    hora = datetime(2026, 10, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    for h in range(48):  # dos días de ejecuciones horarias
        time_machine.move_to(hora.replace(day=31 if h < 24 else 1, month=10 if h < 24 else 11, hour=h % 24))
        generar_informes_mensuales()
    assert InformeMensual.objects.count() == 4  # cada hogar, una vez


# ── 2. Gráfico SVG ──
def test_el_svg_tiene_24_barras_y_numeros_con_punto(hogar_con_datos):
    hogar, _ = hogar_con_datos
    from django.utils import translation

    with translation.override("es"):
        html = render_to_string("informes/mensual.html", services.contexto(hogar, OCT))
    svg = html[html.index("<svg") : html.index("</svg>")]
    assert svg.count("<rect") == 24 and "10/26" in svg
    # sin {% localize off %}, el español escribiría "12,5" y los atributos dejarían de ser números
    assert not re.search(r'(x|y|width|height)="[0-9]+,[0-9]', svg)


def test_el_pdf_con_grafico_se_genera(hogar_con_datos):
    hogar, _ = hogar_con_datos
    texto = texto_pdf(services.pdf(hogar, OCT, idioma="es"))
    assert "Últimos 12 meses" in texto and "10/26" in texto  # las etiquetas del SVG son texto del PDF


def test_grafico_escala_al_maximo():
    evolucion = [{"mes": date(2026, m, 1), "gastos": Decimal(m * 10), "ingresos": Decimal(0)} for m in range(1, 13)]
    g = services.grafico_evolucion(evolucion, alto=100)
    assert g["barras"][-1]["alto_gasto"] == 100 and g["barras"][0]["alto_gasto"] == pytest.approx(8.3)
    vacio = services.grafico_evolucion([{"mes": OCT, "gastos": Decimal(0), "ingresos": Decimal(0)}])
    assert vacio["barras"][0]["alto_gasto"] == 0  # sin datos: sin dividir por cero


# ── 3. Darse de baja ──
def test_quien_se_da_de_baja_no_recibe_el_informe(hogar_con_datos, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    roles["lector"].recibir_informes = False
    roles["lector"].save()
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)
    destinatarios = {m.to[0].addr_spec for m in mail.outbox}  # `to` lleva Address (nombre + email, módulo 22)
    assert destinatarios == {roles["admin"].email, roles["miembro"].email}


def test_cabeceras_y_enlace_de_baja_en_un_clic(hogar_con_datos, api, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)
    correo = next(m for m in mail.outbox if m.to[0].addr_spec == roles["admin"].email)
    assert correo.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    url = correo.extra_headers["List-Unsubscribe"].strip("<>")
    assert url.startswith("http") and "/api/v1/informes/baja/" in url
    assert "/baja-informes?token=" in correo.body  # el enlace "humano" del pie, a la página del frontend

    ruta = url[url.index("/api/") :]
    assert api.get(ruta).status_code == 405  # un GET (antivirus, vista previa) no da de baja
    r = api.post(ruta, "List-Unsubscribe=One-Click", content_type="application/x-www-form-urlencoded")
    assert r.status_code == 204  # así lo hace el cliente de correo (RFC 8058): sin sesión ni CSRF
    roles["admin"].refresh_from_db()
    assert roles["admin"].recibir_informes is False
    assert api.post(ruta).status_code == 204  # repetirlo no falla


def test_token_falso_o_de_otro_uso(api):
    from django.core import signing

    u = UsuarioFactory()
    assert api.post("/api/v1/informes/baja/inventado/").status_code == 400
    otro_uso = signing.dumps(u.pk, salt="otra.cosa")  # firmado, pero para otra cosa
    assert api.post(f"/api/v1/informes/baja/{otro_uso}/").status_code == 400
    u.refresh_from_db()
    assert u.recibir_informes is True


# ── 4. Informe anual ──
def test_informe_anual(hogar_con_datos, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    cuenta = hogar.cuentas.get()
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 3, 10), importe=Decimal("-100"), concepto="Marzo")
    MovimientoFactory(cuenta=cuenta, fecha=date(2025, 12, 31), importe=Decimal("-999"))  # otro año: fuera

    with django_capture_on_commit_callbacks(execute=True):
        informe = services.generar(hogar.pk, date(2026, 7, 1), tipo=T.ANUAL)

    assert (informe.tipo, informe.mes, informe.periodo) == (T.ANUAL, date(2026, 1, 1), "2026")
    assert informe.archivo.name.startswith(f"informes/{hogar.pk}/2026-")
    texto = texto_pdf(informe.archivo.read())
    assert "Informe anual" in texto and "Piso Ruzafa · 2026" in texto
    assert "1\xa0354,50 €" in texto  # 1234,50 + 20 + 100 (sin el de 2025)
    assert "Marzo" not in texto or "Octubre" in texto  # la tabla mes a mes
    correo = mail.outbox[0]
    assert correo.subject == "Tu informe anual de 2026 · Piso Ruzafa"
    assert correo.attachments[0][0] == "gastos-2026.pdf"
    # convive con el mensual de enero (misma fecha, otro tipo)
    with django_capture_on_commit_callbacks(execute=True):
        enero = services.generar(hogar.pk, date(2026, 1, 1), enviar=False)
    assert enero.pk != informe.pk


def test_beat_anual_el_2_de_enero(hogar_con_datos, time_machine):
    time_machine.move_to(datetime(2027, 1, 2, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    HogarFactory()  # sin movimientos en 2026
    assert generar_informes_anuales() == 1
    assert InformeMensual.objects.get().periodo == "2026"
    assert generar_informes_anuales() == 0


def test_api_anual(hogar_con_datos, cliente, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    base = f"/api/v1/hogares/{hogar.pk}/informes/"
    c = cliente(roles["miembro"])
    from django.utils import timezone

    este_anio = timezone.localdate().year
    assert c.post(base, {"tipo": "anual", "mes": f"{este_anio}-01"}).status_code == 400  # año sin terminar
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(base, {"tipo": "anual", "mes": f"{este_anio - 1}-06"})
    assert r.status_code == 202 and r.data["mes"] == str(este_anio - 1)
    assert r["Location"] == f"http://testserver{base}{este_anio - 1}/"  # el anual, por su periodo
    listado = c.get(base).data
    assert listado[0]["tipo"] == "anual" and listado[0]["periodo"] == str(este_anio - 1)
    r = c.get(f"{base}{este_anio - 1}/pdf/")
    assert r.status_code == 200 and f"-{este_anio - 1}.pdf" in r["Content-Disposition"]
```

```console
$ uv run pytest informes
22 passed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Por qué una *task* coordinadora que encola una *task* por hogar en lugar de un bucle?
2. ¿Cómo evitas que una *periodic task* que se lanza dos veces genere dos informes?
3. ¿Qué es `string-set` en CSS de impresión y por qué lo usarías?
4. ¿Qué diferencia hay entre `FileResponse` con `as_attachment` y devolver una URL firmada?
5. ¿Quién ejecuta las *tasks* de `django.tasks` si usas `django-tasks-db`? ¿Y las de Celery?
