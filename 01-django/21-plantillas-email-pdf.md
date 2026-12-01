# 21 · Templates para emails y PDFs

> **Objetivo:** dominar lo esencial del *Django Template Language* (DTL) para lo que sí vas a usar con un *frontend* Angular: **emails HTML**, **PDFs** (facturas, informes) y la personalización del admin. Incluye *filters* y *tags* propios y los *template partials* de Django 6.0.
>
> **Documentación oficial:** [Plantillas](https://docs.djangoproject.com/en/6.1/topics/templates/) · [Lenguaje de plantillas](https://docs.djangoproject.com/en/6.1/ref/templates/language/) · [Tags y filtros incluidos](https://docs.djangoproject.com/en/6.1/ref/templates/builtins/) · [Tags y filtros propios](https://docs.djangoproject.com/en/6.1/howto/custom-template-tags/) · [WeasyPrint](https://doc.courtbouillon.org/weasyprint/stable/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *templates* de Django: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tu *frontend* es Angular: las páginas las pinta el navegador. Pero hay HTML que **solo puede generar el servidor**: el email "tus préstamos vencen pronto" (lo envía una *Celery task*, un proceso en segundo plano del módulo 26, a las 9:00, sin navegador) y el recibo de una multa en PDF.

Primera idea: montar el HTML con *f-strings*:

```python
html = f"<h1>Biblioteca</h1><p>Hola {socio.nombre}</p>" + "".join(f"<li>{p.libro}</li>" for p in prestamos)
```

Funciona hasta que:

1. Un socio se llama `Ana <script>…</script>`: lo has metido tal cual en el HTML. Es un ***XSS*** (*cross-site scripting*) servido por ti.
2. Hay diez emails distintos y todos repiten la cabecera y el pie: cambiar el logo son diez cambios.
3. El HTML, el formato de los importes y la lógica de "qué préstamos" acaban mezclados en la misma función.

El ***Django Template Language*** (DTL) resuelve justo eso: **escapa todo por defecto** (*autoescape*), tiene **herencia** (`{% extends %}`, `{% block %}`) para no repetir el esqueleto, ***filters*** y ***tags*** propios para el formato, y se queda en **presentar**: los datos llegan ya preparados en el ***context***.

### La idea en una imagen: *template* + *context* = un *string*

![Un template y un context entran en render_to_string, que devuelve un string que se usa como cuerpo de un email, para generar un PDF o en el admin](img/21-render.svg)

- Un ***template*** es un archivo de texto con huecos (`{{ socio.nombre }}`) e instrucciones (`{% for %}`, `{% if %}`).
- El ***context*** es un `dict` con los datos. **`render_to_string(template, context)`** devuelve un `str`: ni una *response* ni nada más.
- Ese `str` es el cuerpo de un email (módulo 22), la entrada de WeasyPrint para un PDF (§7) o una página del admin (módulo 18).
- Todo lo que sale por `{{ }}` se escapa: `<` se convierte en `&lt;`. Solo `|safe` (o `mark_safe`) lo desactiva, y **nunca con datos del usuario**.

![Herencia de templates: base.html con blocks vacíos, recordatorio.html extiende y rellena el block contenido con un include, y el resultado combina ambos](img/21-herencia.svg)

Funciona como un **formulario con casillas en blanco**: `base.html` es el impreso (cabecera, pie y huecos con nombre); cada email hijo solo rellena las casillas que le tocan.

| | `{% extends %}` + `{% block %}` | `{% include %}` | Custom *filter* / *tag* |
|---|---|---|---|
| Para… | Compartir el **esqueleto** | Reutilizar un **fragmento** | Reutilizar un **formato** o una consulta pequeña |
| Ejemplo | Cabecera y pie de todos los emails | La tabla de préstamos | `{{ multa.total\|euros }}` → `2,50 €` |
| Va… | La primera línea del hijo | Donde quieras | `{% load mi_libreria %}` y úsalo |

### Pruébalo: un email en HTML y en texto

Los *templates* van en un `dict` (un *loader* en memoria) para que todo quepa en un archivo; en un proyecto real son archivos en `templates/`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/21-plantillas/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `plantillas.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/21-plantillas && cd ~/cursos/labs/21-plantillas
# crea plantillas.py con el código de abajo
uv run --with "django==6.1.*" python plantillas.py
```

```python
# plantillas.py — template + context = string (para un email o un PDF)
import django
from django import template
from django.conf import settings

register = template.Library()

@register.filter
def euros(valor):  # un filter propio: 1234.5 → '1.234,50 €'
    return f"{valor:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")

PLANTILLAS = {
    "emails/base.html": "<h1>Biblioteca</h1>\n{% block contenido %}{% endblock %}\n<small>Email automático</small>",
    "emails/multa.html": (
        '{% extends "emails/base.html" %}{% block contenido %}'
        "<p>Hola {{ socio }}: tienes {{ multas|length }} multa{{ multas|pluralize }}.</p>"
        "{% for m in multas %}\n<li>{{ m.libro }}: {{ m.importe|euros }}</li>{% endfor %}"
        "{% endblock %}"),
    "emails/multa.txt": (
        "{% autoescape off %}Hola {{ socio }}: tienes {{ multas|length }} multa{{ multas|pluralize }}."
        "{% for m in multas %}\n- {{ m.libro }}: {{ m.importe|euros }}{% endfor %}{% endautoescape %}"),
}
settings.configure(TEMPLATES=[{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "OPTIONS": {"loaders": [("django.template.loaders.locmem.Loader", PLANTILLAS)],
                "builtins": ["__main__"]},  # nuestro filter, sin {% load %}
}])
django.setup()

from django.template.loader import render_to_string

contexto = {
    "socio": "Ana <script>alert('hola')</script>",
    "multas": [{"libro": "Dune <edición especial>", "importe": 1234.5},
               {"libro": "Emma", "importe": 2}],
}
print(render_to_string("emails/multa.html", contexto))
print("-" * 40)
print(render_to_string("emails/multa.txt", contexto))
```

```text
<h1>Biblioteca</h1>
<p>Hola Ana &lt;script&gt;alert(&#x27;hola&#x27;)&lt;/script&gt;: tienes 2 multas.</p>
<li>Dune &lt;edición especial&gt;: 1.234,50 €</li>
<li>Emma: 2,00 €</li>
<small>Email automático</small>
----------------------------------------
Hola Ana <script>alert('hola')</script>: tienes 2 multas.
- Dune <edición especial>: 1.234,50 €
- Emma: 2,00 €
```

Lo que tienes que ver:

- **En el HTML, el `<script>` llega escapado** (`&lt;script&gt;`): el cliente de correo lo muestra como texto. Es el *autoescape*, y no has escrito nada para tenerlo.
- **En el texto plano, `{% autoescape off %}`**: ahí `<` no es peligroso y `&lt;` se vería tal cual. Por eso un email lleva **dos *templates***, `.html` y `.txt` (módulo 22).
- `multa.html` solo escribe su `{% block contenido %}`: la cabecera y el pie vienen de `base.html`. Y `|euros` es un *filter* tuyo; `|pluralize` y `|length`, de Django.
- Cambia `{{ socio }}` por `{{ socio|safe }}` en `multa.html` y vuelve a ejecutar: el `<script>` sale **tal cual** en el HTML. Así de fácil se abre un XSS.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Autoescape* (activo por defecto) | Datos del usuario mostrados como texto, no como HTML | Con `\|safe` o `mark_safe` sobre datos del usuario: XSS |
| `{% extends %}` + `{% block %}` | Un esqueleto común | Cabecera y pie copiados en cada email |
| `{% include … only %}` | Un fragmento con solo las variables que le pasas | El fragmento depende de lo que haya en el *context* de quien lo incluye |
| Custom *filter* (`@register.filter`) | Un formato reutilizable (`euros`) | El mismo `replace(...)` repetido en cada *view* |
| `inclusion_tag` | Un fragmento con su propia pequeña consulta | Repetir esa consulta en cada *view* que lo pinta |
| `app/templates/app/…` | Que dos apps no se pisen los nombres | `templates/detalle.html` de otra app "gana" y renderizas la equivocada |
| Versión `.txt` con `{% autoescape off %}` | Clientes de correo sin HTML y menos *spam* | Emails solo HTML, peor *deliverability*: más probabilidad de acabar en *spam* (módulo 22) |
| WeasyPrint (§7) | HTML + CSS de impresión → PDF | Dibujar el PDF a mano con coordenadas |

### Dónde lo verás en Gastos

- **El informe mensual en PDF** (`informes/templates/informes/mensual.html` y `pdf()` en `informes/services.py`, módulo 78): `render_to_string` + `HTML(string=html).write_pdf()`, con `@page` para la numeración, `{% regroup %}` para agrupar por categoría y `{% translate %}` (módulo 28).
- **El email del informe** (`informes/templates/informes/email_informe.html` y `.txt`, enviados desde `informes/tasks.py`, módulo 78): los dos *templates*, HTML y texto, como en el ejemplo.
- Como en Gastos el PDF tarda, se genera en una *Celery task* y se guarda en el *storage* (módulos 20 y 26), no dentro de la *request*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un socio pone como nombre <code>&lt;img src=x onerror=alert(1)&gt;</code>. ¿Qué pasa en el email HTML si usas <code>{{ socio.nombre }}</code>? ¿Y con <code>|safe</code>?</summary>

Con `{{ }}` sale escapado y se ve como texto: no pasa nada. Con `|safe`, la etiqueta llega tal cual al HTML y, si el cliente la ejecuta, es un XSS. `|safe` solo para HTML que has generado tú.
</details>

<details>
<summary>2. ¿Por qué un <i>template</i> no puede hacer <code>{{ socio.prestamos.filter(estado="activo") }}</code>?</summary>

El DTL no llama a métodos con argumentos, a propósito: la lógica va en la *view* o el *service*, que prepara `prestamos_activos` en el *context*. Si se repite en muchos sitios, un *filter* o un `inclusion_tag`.
</details>

<details>
<summary>3. ¿Diferencia entre <code>{% extends %}</code> e <code>{% include %}</code>?</summary>

`extends` dice "soy una variante de este esqueleto" y solo rellena sus *blocks*: va en la primera línea y solo puede haber uno. `include` pega otro *template* en ese punto; puedes usar varios.
</details>

<details>
<summary>4. Un PDF de 50 páginas tarda 6 segundos. ¿Lo generas en la <i>view</i>?</summary>

No: ocuparías un *worker* 6 segundos y el usuario esperaría (o saltaría un *timeout*). Se genera en una *Celery task*, se guarda en el *storage* y se avisa con el enlace (§7, módulo 26).
</details>

> **Ahora sí, el detalle.** Lo esencial del lenguaje (§1), herencia e inclusión (§2), los *template partials* de Django 6.0 (§3), renderizar desde Python (§4), *filters* y *tags* propios (§5), cómo hacer emails HTML que se ven bien (§6) y PDFs con WeasyPrint (§7).

---

## 1. Lo esencial del lenguaje

```django
{# Comentario #}
{{ variable }}                         {# se escapa automáticamente (seguridad XSS) #}
{{ libro.titulo }}                     {# atributo, clave de dict, método sin argumentos o índice #}
{{ libro.autores.all.0.nombre }}

{{ titulo|upper }}                     {# filtros #}
{{ fecha|date:"d/m/Y" }}
{{ importe|floatformat:2 }}
{{ texto|truncatewords:30 }}
{{ valor|default:"—" }}
{{ lista|length }}
{{ html_confiable|safe }}              {# ⚠️ desactiva el escape: solo con contenido que controlas #}

{% if prestamos %}
  {% for p in prestamos %}
    {{ forloop.counter }}. {{ p.ejemplar.libro.titulo }}
  {% empty %}
    No hay préstamos.
  {% endfor %}
{% elif socio.es_nuevo %}
  ¡Bienvenido!
{% endif %}

{% with total=prestamos|length %}{{ total }} préstamo{{ total|pluralize }}{% endwith %}
{% url "catalogo:detalle_libro" pk=libro.pk %}
{% now "Y" %}
```

> 🔐 **El *autoescape*** convierte `<script>` en `&lt;script&gt;`. Nunca uses `|safe` o `mark_safe` con datos del usuario.

> ⚠️ Los *templates* **no** ejecutan código arbitrario: no puedes llamar a métodos con argumentos. Es intencionado: la lógica va en la *view* o en el *service*, y el *template* solo presenta. Si necesitas algo complejo, prepáralo en el *context* o crea un *filter*.

## 2. *Template inheritance* e *include*

```django
{# templates/emails/base.html #}
<!doctype html>
<html lang="es">
<body style="font-family: Arial, sans-serif;">
  <h1 style="color:#1a4d8f">Biblioteca</h1>
  {% block contenido %}{% endblock %}
  <hr>
  {% block pie %}<small>Este email se ha enviado automáticamente.</small>{% endblock %}
</body>
</html>
```

```django
{# templates/emails/recordatorio.html #}
{% extends "emails/base.html" %}
{% block contenido %}
  <p>Hola {{ socio.nombre }},</p>
  <p>Estos préstamos vencen pronto:</p>
  {% include "emails/_tabla_prestamos.html" with prestamos=prestamos only %}
{% endblock %}
```

`only` hace que el fragmento reciba **solo** las variables indicadas (más predecible).

## 3. *Template partials* (Django 6.0)

Fragmentos con nombre dentro del mismo *template*, reutilizables y renderizables por separado. Es un `{% include %}` (§2) sin archivo aparte: el fragmento vive en el mismo *template* que lo usa.

```django
{# templates/emails/factura.html #}
{% partialdef linea %}
  <tr><td>{{ concepto }}</td><td style="text-align:right">{{ importe|floatformat:2 }} €</td></tr>
{% endpartialdef %}

<table>
  {% for l in lineas %}
    {% with concepto=l.concepto importe=l.importe %}{% partial linea %}{% endwith %}
  {% endfor %}
</table>
```

```python
render_to_string("emails/factura.html#linea", {"concepto": "Multa", "importe": 2.5})
```

- `{% partial %}` no acepta argumentos: ve el *context* de donde se llama. Por eso el `{% with %}` le pone los nombres que espera (`concepto`, `importe`).
- `template.html#nombre` renderiza solo ese fragmento: útil para probarlo aislado (como en el *test* del ejercicio) o para devolver un trozo de HTML.

## 4. Renderizar desde Python

```python
from django.template.loader import render_to_string

html = render_to_string("emails/recordatorio.html", {"socio": socio, "prestamos": prestamos})
texto = render_to_string("emails/recordatorio.txt", {"socio": socio, "prestamos": prestamos})
```

Django busca los *templates* en `TEMPLATES[0]["DIRS"]` (`backend/templates/`) y después en la carpeta `templates/` de cada app (`APP_DIRS=True`), en el orden de `INSTALLED_APPS`; **gana el primero que encuentra**. Por eso la convención `app/templates/app/plantilla.html`: sin la subcarpeta, dos apps con `detalle.html` chocan.

## 5. *Custom filters* y *tags*

Hay tres formas, y se elige por lo que devuelven:

| *Decorator* | Qué hace | En el *template* |
|---|---|---|
| `@register.filter` | Transforma **un valor** y devuelve texto | `{{ multa.total\|euros }}` |
| `@register.simple_tag` | Devuelve un texto calculado; admite varios argumentos | `{% saludo %}` |
| `@register.inclusion_tag("x.html")` | Devuelve un **dict** que sirve de *context* para renderizar otro *template* | `{% resumen_prestamos socio %}` |

```
prestamos/
└── templatetags/
    ├── __init__.py
    └── prestamos_extras.py
```

```python
# prestamos/templatetags/prestamos_extras.py
from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def euros(valor):
    """{{ multa.total|euros }} → '2,50 €'"""
    if valor is None:
        return "—"
    return f"{valor:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


@register.filter
def dias_restantes(fecha):
    return (fecha - timezone.now()).days


@register.simple_tag
def saludo():
    hora = timezone.localtime().hour
    return "Buenos días" if hora < 14 else "Buenas tardes"


@register.inclusion_tag("prestamos/_resumen.html")
def resumen_prestamos(socio):
    activos = socio.prestamos.filter(estado="activo").select_related("ejemplar__libro")
    return {"activos": activos}
```

```django
{% load prestamos_extras %}
{% saludo %}, {{ socio.nombre }}.
Tu multa es de {{ multa.total|euros }}. Te quedan {{ prestamo.fecha_limite|dias_restantes }} días.
{% resumen_prestamos socio %}
```

Si un *tag* necesita lo que ve el *template* que lo llama (el `request`, el usuario), se declara con `@register.simple_tag(takes_context=True)` y recibe `context` como primer argumento. `saludo` no lo necesita.

> 💡 Para formatear números y fechas según el idioma, usa `{% load l10n %}` y la *localization* de Django (módulo 28) en vez de reinventarla. El *filter* `euros` es un ejemplo didáctico.

## 6. Emails HTML que se ven bien

Los clientes de correo (Outlook, Gmail) soportan un HTML muy limitado:

- **Estilos en línea** (*inline styles*, `style="..."`), no hojas de estilo externas.
- Maquetación con **tablas**, no con flexbox ni grid.
- Ancho máximo de unos 600 px.
- **Siempre una versión en texto plano** además de la HTML (módulo 22).
- Las imágenes con URL absoluta (`request.build_absolute_uri` o un *setting* `SITE_URL`).

**premailer** (o `css-inline`) convierte tu `<style>` en estilos en línea; **MJML** es un lenguaje propio (`<mj-section>`, `<mj-column>`) que se compila a HTML con tablas compatible con Outlook.

## 7. Generar PDFs con WeasyPrint

WeasyPrint convierte HTML + CSS en PDF (soporta CSS de impresión: tamaños de página, márgenes, numeración).

```bash
uv add weasyprint      # Pango, la librería de sistema que usa, ya está en el contenedor de desarrollo (módulo 00)
```

`SITE_URL` es un *setting* **tuyo** (no de Django): la URL pública del *backend*, para enlaces absolutos en emails y para que WeasyPrint resuelva rutas relativas (imágenes, CSS):

```python
# base.py
SITE_URL = env("SITE_URL", default="http://localhost:8000")
```

```python
# prestamos/pdf.py
from django.conf import settings
from django.template.loader import render_to_string
from weasyprint import HTML


def recibo_multa_pdf(multa) -> bytes:
    html = render_to_string("prestamos/recibo_multa.html", {"multa": multa})
    return HTML(string=html, base_url=settings.SITE_URL).write_pdf()
```

```django
{# templates/prestamos/recibo_multa.html #}
{% load prestamos_extras %}
<html>
<head>
<style>
  @page { size: A4; margin: 2cm; @bottom-right { content: "Página " counter(page) " de " counter(pages); } }
  body { font-family: "DejaVu Sans", sans-serif; font-size: 11pt; }
  table { width: 100%; border-collapse: collapse; }
  td, th { border-bottom: 1px solid #ccc; padding: 6px; }
</style>
</head>
<body>
  <h1>Recibo de multa nº {{ multa.pk }}</h1>
  <p>Socio: {{ multa.prestamo.socio.get_full_name }} ({{ multa.prestamo.socio.email }})</p>
  <table>
    <tr><th>Concepto</th><th>Importe</th></tr>
    <tr><td>Retraso en «{{ multa.prestamo.ejemplar.libro.titulo }}»</td><td>{{ multa.importe_base|euros }}</td></tr>
    <tr><td>Recargo</td><td>{{ multa.recargo|euros }}</td></tr>
    <tr><th>Total</th><th>{{ multa.total|euros }}</th></tr>
  </table>
</body>
</html>
```

```python
@login_required
@require_GET
def descargar_recibo(request, pk):
    multas = Multa.objects.select_related("prestamo__socio", "prestamo__ejemplar__libro")
    if not request.user.has_perm("prestamos.view_prestamo"):  # el socio solo ve las suyas
        multas = multas.filter(prestamo__socio=request.user)
    multa = get_object_or_404(multas, pk=pk)  # ajena → 404, no 403: no revela que existe
    return HttpResponse(
        recibo_multa_pdf(multa),
        content_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="recibo-{pk}.pdf"'},
    )
```

Sin el filtro por dueño, cualquiera que conozca un `pk` descargaría el recibo de otro socio (el IDOR del módulo 14 §7).

> Generar un PDF tarda de cientos de milisegundos a varios segundos. Para informes grandes (el informe mensual del proyecto final), hazlo en una ***Celery task***, guárdalo en S3 y envía el enlace.

---

## ❌ Errores típicos

- `|safe` o `mark_safe` con datos que vienen del usuario.
- *Business logic* en los *templates* o en *filters* que hacen *queries* en un bucle (N+1 dentro del *template*).
- Emails solo en HTML, o con CSS externo.
- Generar PDFs pesados dentro de la *request*.
- *Templates* en `app/templates/plantilla.html` sin la subcarpeta con el nombre de la app (choques).

---

## 🏋️ Ejercicio

1. Crea el *template* base de emails y el de "recordatorio de devolución" (HTML y texto).
2. Crea el *filter* `euros` y el *inclusion tag* `resumen_prestamos`.
3. Genera el recibo de una multa en PDF con WeasyPrint y descárgalo desde una *view* protegida.

<details>
<summary>Solución</summary>

Estructura final:

```
backend/
├── templates/
│   ├── emails/
│   │   ├── base.html
│   │   ├── _tabla_prestamos.html
│   │   ├── recordatorio.html
│   │   ├── recordatorio.txt
│   │   └── factura.html            (el ejemplo de partials del §3)
│   └── prestamos/recibo_multa.html (§7, tal cual)
└── prestamos/
    ├── pdf.py                      (§7, tal cual)
    ├── templatetags/
    │   ├── __init__.py
    │   └── prestamos_extras.py     (§5, tal cual)
    └── templates/prestamos/_resumen.html
```

**1. *Templates* de email.** La base con tablas y *inline styles* (§6):

```django
{# templates/emails/base.html #}
<!doctype html>
<html lang="es">
<body style="margin:0; padding:0; background:#f4f4f4; font-family: Arial, sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center" style="padding:24px;">
      <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="background:#ffffff; max-width:600px;">
        <tr><td style="padding:24px;">
          <h1 style="color:#1a4d8f; font-size:22px; margin:0 0 16px;">Biblioteca</h1>
          {% block contenido %}{% endblock %}
          <hr style="border:none; border-top:1px solid #dddddd; margin:24px 0;">
          {% block pie %}<small style="color:#777777;">Este email se ha enviado automáticamente.</small>{% endblock %}
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
```

```django
{# templates/emails/_tabla_prestamos.html #}
{% load prestamos_extras %}
<table role="presentation" width="100%" cellpadding="6" cellspacing="0" style="border-collapse:collapse;">
  <tr>
    <th align="left" style="border-bottom:2px solid #1a4d8f;">Libro</th>
    <th align="left" style="border-bottom:2px solid #1a4d8f;">Devolver antes del</th>
    <th align="right" style="border-bottom:2px solid #1a4d8f;">Días</th>
  </tr>
  {% for p in prestamos %}
  <tr>
    <td style="border-bottom:1px solid #dddddd;">{{ p.ejemplar.libro.titulo }}</td>
    <td style="border-bottom:1px solid #dddddd;">{{ p.fecha_limite|date:"d/m/Y" }}</td>
    <td align="right" style="border-bottom:1px solid #dddddd;">{{ p.fecha_limite|dias_restantes }}</td>
  </tr>
  {% endfor %}
</table>
```

```django
{# templates/emails/recordatorio.html #}
{% extends "emails/base.html" %}
{% load prestamos_extras %}
{% block contenido %}
  <p>{% saludo %}, {{ socio.nombre|default:socio.email }}:</p>
  <p>{% with total=prestamos|length %}Tienes {{ total }} préstamo{{ total|pluralize }} que vence{{ total|pluralize:"n" }} pronto:{% endwith %}</p>
  {% include "emails/_tabla_prestamos.html" with prestamos=prestamos only %}
  <p>Puedes renovarlos desde <a href="{{ site_url }}/prestamos/" style="color:#1a4d8f;">tu cuenta</a>.</p>
{% endblock %}
```

La versión de texto: `{% autoescape off %}` porque en texto plano `<` no es peligroso y `&lt;` se vería tal cual:

```django
{% load prestamos_extras %}{% autoescape off %}{% saludo %}, {{ socio.nombre|default:socio.email }}:

Estos préstamos vencen pronto:
{% for p in prestamos %}
- {{ p.ejemplar.libro.titulo }}: devolver antes del {{ p.fecha_limite|date:"d/m/Y" }} ({{ p.fecha_limite|dias_restantes }} días)
{% endfor %}
Puedes renovarlos desde tu cuenta: {{ site_url }}/prestamos/

Este email se ha enviado automáticamente.
{% endautoescape %}
```

**2. El *inclusion tag*** necesita su *template* (el *filter* `euros` y el resto del §5 van tal cual):

```django
{# prestamos/templates/prestamos/_resumen.html #}
{% load prestamos_extras %}
{% if activos %}
<ul>
  {% for p in activos %}
  <li>{{ p.ejemplar.libro.titulo }} — {{ p.fecha_limite|dias_restantes }} días</li>
  {% endfor %}
</ul>
{% else %}
<p>No tienes préstamos activos.</p>
{% endif %}
```

**3. Recibo en PDF.** `prestamos/pdf.py` y el *template* del §7, `SITE_URL` en `base.py`, y la *view* protegida: el socio solo descarga **sus** multas; el bibliotecario, todas.

```python
# prestamos/views.py (añade)
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse

from .models import Multa
from .pdf import recibo_multa_pdf


@login_required
@require_GET
def descargar_recibo(request, pk):
    multas = Multa.objects.select_related("prestamo__socio", "prestamo__ejemplar__libro")
    if not request.user.has_perm("prestamos.view_prestamo"):  # el socio solo ve las suyas
        multas = multas.filter(prestamo__socio=request.user)
    multa = get_object_or_404(multas, pk=pk)  # ajena → 404, no 403: no revela que existe
    return HttpResponse(
        recibo_multa_pdf(multa),
        content_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="recibo-{pk}.pdf"'},
    )
```

```python
# prestamos/urls.py (añade)
    path("multas/<int:pk>/recibo/", views.descargar_recibo, name="recibo_multa"),
```

```bash
uv add weasyprint                 # Pango ya está en el contenedor de desarrollo (módulo 00)
uv add --dev pypdf time-machine   # pypdf: leer el texto del PDF en los tests
```

***Tests*.** Se comprueba el texto **dentro** del PDF (no solo que empiece por `%PDF-`), el *autoescape* en HTML y su ausencia en el texto, el *partial* renderizado por separado y que una multa ajena da 404:

```python
"""Ejercicio del módulo 21: plantillas de email, filtros/tags propios y PDF."""

import io
from datetime import timedelta
from decimal import Decimal

import pytest
import time_machine
from django.template import Context, Template
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader

from catalogo.models import Ejemplar, Libro
from prestamos.models import Multa, Prestamo
from prestamos.templatetags.prestamos_extras import euros
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def socio():
    return Usuario.objects.create_user("ana@example.com", nombre="Ana", apellidos="Gil")


@pytest.fixture
def prestamos(socio):
    libro = Libro.objects.create(titulo="Dune <edición especial>", isbn="9788497593793")
    resultado = []
    for i, dias in enumerate([2, 5]):
        ejemplar = Ejemplar.objects.create(libro=libro, codigo=f"D{i}")
        resultado.append(
            Prestamo.objects.create(
                ejemplar=ejemplar,
                socio=socio,
                fecha_limite=timezone.now() + timedelta(days=dias, hours=1),
            )
        )
    return resultado


def test_filtro_euros():
    assert euros(Decimal("1234.5")) == "1.234,50 €"
    assert euros(Decimal("2.5")) == "2,50 €"
    assert euros(None) == "—"


@pytest.mark.parametrize(("hora", "esperado"), [(9, "Buenos días"), (18, "Buenas tardes")])
def test_saludo_segun_la_hora(hora, esperado):
    madrid = timezone.get_current_timezone()
    with time_machine.travel(timezone.datetime(2026, 3, 2, hora, tzinfo=madrid), tick=False):
        assert Template("{% load prestamos_extras %}{% saludo %}").render(Context()) == esperado


def test_recordatorio_html_y_texto(socio, prestamos):
    contexto = {"socio": socio, "prestamos": prestamos, "site_url": "https://biblio.example"}
    html = render_to_string("emails/recordatorio.html", contexto)
    texto = render_to_string("emails/recordatorio.txt", contexto)

    assert "Ana" in html and "Tienes 2 préstamos que vencen pronto" in html
    assert "Dune &lt;edición especial&gt;" in html  # autoescape en el HTML
    assert 'style="' in html and "<link" not in html  # estilos en línea
    assert "Dune <edición especial>" in texto  # el texto plano no se escapa
    assert "(2 días)" in texto and "(5 días)" in texto
    assert "https://biblio.example/prestamos/" in texto


def test_inclusion_tag_resumen(socio, prestamos):
    prestamos[1].estado = Prestamo.Estado.DEVUELTO
    prestamos[1].fecha_devolucion = timezone.now()
    prestamos[1].save()
    plantilla = Template("{% load prestamos_extras %}{% resumen_prestamos socio %}")
    html = plantilla.render(Context({"socio": socio}))
    assert html.count("<li>") == 1  # solo los activos

    otro = Usuario.objects.create_user("luis@example.com")
    assert "No tienes préstamos activos" in plantilla.render(Context({"socio": otro}))


def test_partial_se_renderiza_por_separado():
    html = render_to_string("emails/factura.html#linea", {"concepto": "Multa", "importe": 2.5})
    assert html.strip() == '<tr><td>Multa</td><td style="text-align:right">2,50 €</td></tr>'


@pytest.fixture
def multa(prestamos):
    return Multa.objects.create(
        prestamo=prestamos[0], importe_base=Decimal("2.00"), recargo=Decimal("0.50")
    )


def test_recibo_pdf_solo_para_su_socio_o_bibliotecario(client, socio, multa):
    url = reverse("prestamos:recibo_multa", args=[multa.pk])
    assert client.get(url).status_code == 401  # anónimo (módulo 14)

    client.force_login(Usuario.objects.create_user("luis@example.com"))
    assert client.get(url).status_code == 404  # multa ajena

    client.force_login(socio)
    r = client.get(url)
    assert r.status_code == 200
    assert r["Content-Type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-")

    texto = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert f"Recibo de multa nº {multa.pk}" in texto
    assert "2,50 €" in texto and "Ana Gil" in texto
    assert "Página 1 de 1" in texto
```

Para ver el PDF: `uv run python manage.py shell -c "from prestamos.models import Multa; from prestamos.pdf import recibo_multa_pdf; open('recibo.pdf','wb').write(recibo_multa_pdf(Multa.objects.first()))"` (crea antes una multa desde el admin).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo protege Django los *templates* contra XSS?
2. ¿Diferencia entre `simple_tag` e `inclusion_tag`?
3. ¿Qué son los *template partials* de Django 6.0?
4. ¿Por qué los emails HTML necesitan *inline styles*?
5. ¿Dónde generarías un PDF de 50 páginas y por qué?
