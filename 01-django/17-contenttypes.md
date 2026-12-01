# 17 · contenttypes y generic relations

> **Objetivo:** entender el *framework* `contenttypes`, crear *generic relations* (`GenericForeignKey`, `GenericRelation`) y modelar contenido polimórfico (*polymorphism*), sabiendo cuándo conviene y cuándo no.
>
> **Documentación oficial:** [El framework contenttypes](https://docs.djangoproject.com/en/6.1/ref/contrib/contenttypes/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de `contenttypes`: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En la biblioteca quieren poder escribir **notas internas** en un libro ("portada rota"), en un autor ("biografía pendiente") y en un préstamo ("pidió prórroga por teléfono"). Una `ForeignKey` apunta a **un solo** *model*, así que tienes dos salidas a mano, y las dos son malas:

1. **Una columna por destino**: `libro`, `autor` y `prestamo` en `Nota`, todas `null=True`, más un *constraint* para que solo una tenga valor. Mañana quieren notas en los socios: otra columna, otra *migration*, otro `if` en cada sitio que lee la nota.
2. **Una tabla por destino**: `NotaLibro`, `NotaAutor`, `NotaPrestamo`. El mismo código tres veces, y "las últimas 20 notas" ya es una `UNION`.

Lo que quieres es una nota que diga "**soy del objeto 3 del *model* `Libro`**". Para eso, el *model* tiene que poder guardarse como un dato. Eso hace el *framework* **`contenttypes`**: una tabla con una fila por *model* (§1). Encima, Django construye la ***generic relation***: `GenericForeignKey` (de la nota al objeto) y `GenericRelation` (del objeto a sus notas) (§2).

### La idea en una imagen: dos columnas en vez de una

![Una GenericForeignKey es content_type_id (FK real a django_content_type) más object_id (un número sin FK)](img/17-generic-fk.svg)

- **`content_type_id`** es una `ForeignKey` normal a `django_content_type`: dice **qué tabla**.
- **`object_id`** es solo un número: dice **qué fila** de esa tabla. **No hay *foreign key* en la base de datos**, así que nadie impide que apunte a algo borrado.
- **`GenericForeignKey`** no crea ninguna columna: es un atributo de Python que junta las dos y te devuelve el `Libro` o el `Prestamo` (con una *query* extra).
- **`GenericRelation`** en el destino (`Libro.notas`) da la relación inversa, permite filtrar (`Libro.objects.filter(notas__…)`) y, sobre todo, **borra las notas en cascada** al borrar el libro.

Piensa en la etiqueta de un archivador: "**cajón** Préstamos, **carpeta** 3". El cajón está numerado de verdad (la FK a `ContentType`); el número de carpeta es lo que tú escribes a mano en la etiqueta: si alguien tira la carpeta, la etiqueta sigue diciendo "3".

| | `ForeignKey` | `GenericForeignKey` |
|---|---|---|
| Apunta a… | **Un** *model* fijo | **Cualquier** *model* |
| Columnas | Una (`libro_id`) | Dos (`content_type_id` + `object_id`) |
| *Referential integrity* en la BD | Sí: la BD tiene un *foreign key constraint* | **No**: solo lo que haga `GenericRelation` |
| `select_related` | Sí | No: `prefetch_related` / `GenericPrefetch` (§2) |
| Filtrar por campos del destino | `Nota.objects.filter(libro__titulo=…)` | Igual, si el destino declara `GenericRelation(..., related_query_name="libro")` |
| Úsala para… | Casi todo | Cosas que se "enganchan" a muchos *models*: notas, adjuntos, etiquetas, auditoría |

### Pruébalo: una nota para cualquier *model*

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/17-contenttypes/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `notas.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/17-contenttypes && cd ~/cursos/labs/17-contenttypes
# crea notas.py con el código de abajo
uv run --with "django==6.1.*" python notas.py
```

```python
# notas.py — una Nota que se engancha a cualquier modelo
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(
    INSTALLED_APPS=["django.contrib.contenttypes", "__main__.Biblio"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.db import connection, models

class Nota(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)  # QUÉ modelo
    object_id = models.PositiveBigIntegerField()                             # QUÉ fila
    objeto = GenericForeignKey("content_type", "object_id")                  # no es columna
    texto = models.TextField()

class Libro(models.Model):
    titulo = models.CharField(max_length=100)
    notas = GenericRelation(Nota)          # relación inversa + borrado en cascada

class Prestamo(models.Model):              # sin GenericRelation
    socio = models.CharField(max_length=100)

call_command("migrate", verbosity=0)          # la tabla django_content_type
with connection.schema_editor() as editor:    # y las nuestras, sin migrations
    for modelo in (Nota, Libro, Prestamo):
        editor.create_model(modelo)

dune = Libro.objects.create(titulo="Dune")
p = Prestamo.objects.create(socio="Ana")
Nota.objects.create(objeto=dune, texto="Portada rota")
Nota.objects.create(objeto=p, texto="Pidió prórroga")

for n in Nota.objects.all():
    print(n.content_type_id, n.object_id, "→", n.content_type.model, "·", n.texto)
print("notas de Dune:", [n.texto for n in dune.notas.all()])

p.delete()   # Prestamo no tiene GenericRelation: su nota se queda
dune.delete()  # Libro sí: sus notas se borran con él
for n in Nota.objects.all():
    print("queda:", n.texto, "→ objeto =", n.objeto)
```

```text
2 1 → libro · Portada rota
3 1 → prestamo · Pidió prórroga
notas de Dune: ['Portada rota']
queda: Pidió prórroga → objeto = None
```

Lo que tienes que ver:

- Las dos notas tienen **el mismo `object_id` (1)**; lo que las distingue es `content_type_id` (2 = `libro`, 3 = `prestamo`). Los ids de `ContentType` dependen de cada base de datos: **nunca los escribas a mano** en el código; pídelos con `ContentType.objects.get_for_model(Libro)`.
- `Nota.objects.create(objeto=dune, …)` rellena las dos columnas por ti, y `dune.notas.all()` funciona gracias a `GenericRelation`.
- Al borrar, **`Libro` se lleva sus notas y `Prestamo` no**: la nota del préstamo queda **huérfana** (`objeto = None`). Añade `notas = GenericRelation(Nota)` a `Prestamo`, vuelve a ejecutar y la línea "queda:" desaparece.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `django.contrib.contenttypes` en `INSTALLED_APPS` | La tabla con una fila por *model* | No hay `ContentType`; tampoco *permissions* ni historial del admin |
| `content_type` (FK a `ContentType`) | Guardar **qué** *model* | — no hay *generic relation* |
| `object_id` | Guardar **qué** fila | Usa `CharField` si algún destino tiene *primary key* UUID; un entero no cabe |
| `GenericForeignKey("content_type", "object_id")` | Leer y asignar `nota.objeto` como un objeto | Tienes que buscar el objeto a mano con `model_class()` |
| `GenericRelation` en cada destino | Relación inversa, filtros y **borrado en cascada** | Notas huérfanas que apuntan a ids que ya no existen |
| `Index(fields=["content_type", "object_id"])` | Buscar rápido "las notas de este libro" | Cada `libro.notas.all()` recorre la tabla entera (*full scan*) |
| `prefetch_related("objeto")` / `GenericPrefetch` | Listar notas con su objeto sin N+1 | Una *query* por nota |

### Dónde lo verás en Gastos

- **`Adjunto`** (`core/models.py`, módulo 72): un archivo adjunto a **cualquier** objeto (un movimiento, un presupuesto…), con su `GenericForeignKey` y el índice compuesto. `Movimiento` declara `adjuntos = GenericRelation("core.Adjunto", related_query_name="movimiento")` (`finanzas/models.py`).
- **`RegistroAuditoria`** (`core/models.py`) y `registrar()` (`core/auditoria.py`, módulo 72): quién cambió qué y cuándo, sobre cualquier *model*. Su `object_id` es un `CharField` (§4).
- Un detalle real de los *tests* (`finanzas/tests/test_api.py`, módulo 73): `get_for_model()` guarda los `ContentType` en una *cache* del proceso, así que la primera *request* hace una *query* más que las siguientes.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Qué dos columnas añade a la tabla una <code>GenericForeignKey</code>?</summary>

Ninguna. Las columnas son los dos campos que declaras tú: `content_type` (una FK a `ContentType`) y `object_id`. `GenericForeignKey` solo es el atributo de Python que las combina.
</details>

<details>
<summary>2. Borras un préstamo que tenía notas. ¿Qué pasa con ellas?</summary>

Depende de si `Prestamo` tiene `GenericRelation`. Con ella, Django las borra en cascada. Sin ella, se quedan huérfanas: la base de datos no lo impide porque `object_id` no es una *foreign key*.
</details>

<details>
<summary>3. Cada <code>Pedido</code> tiene un <code>Cliente</code>. ¿<code>ForeignKey</code> o <code>GenericForeignKey</code>?</summary>

`ForeignKey`. Siempre es el mismo *model*: ganas *referential integrity*, `select_related` y filtros sencillos. La relación genérica es para cuando el destino puede ser **muchos** *models* distintos.
</details>

<details>
<summary>4. Listas 20 notas y para cada una pintas <code>nota.objeto</code>. ¿Cuántas <i>queries</i>? ¿Cómo lo arreglas?</summary>

1 + 20 (N+1). Con `prefetch_related("objeto")`, 1 + una por cada **tipo** distinto (si son libros y autores, 3 en total). `select_related` no funciona con `GenericForeignKey`.
</details>

> **Ahora sí, el detalle.** La tabla `ContentType` y su API (§1), `GenericForeignKey`, `GenericRelation` y `GenericPrefetch` con código (§2), las tres formas de modelar contenido polimórfico y cuándo elegir cada una (§3) y un registro de actividad completo (§4).

---

## 1. Qué es `ContentType`

`django.contrib.contenttypes` mantiene una tabla con **una fila por cada *model* instalado**:

| id | app_label | model |
|---|---|---|
| 7 | catalogo | libro |
| 8 | catalogo | autor |
| 12 | prestamos | prestamo |

Así, "un *model*" se puede guardar como un dato (una FK a `ContentType`). Django lo usa internamente para las *permissions* (cada `Permission` apunta a un `ContentType`) y para el historial del admin (`LogEntry`).

```python
from django.contrib.contenttypes.models import ContentType

ct = ContentType.objects.get_for_model(Libro)      # cacheado
ct.app_label, ct.model                             # ('catalogo', 'libro')
ct.model_class()                                   # <class 'catalogo.models.Libro'>
ct.get_object_for_this_type(pk=3)                  # el Libro 3
ContentType.objects.get_by_natural_key("catalogo", "libro")
```

---

## 2. Generic relations

Una `ForeignKey` apunta a **un** *model*. Una *generic relation* apunta a **cualquier** *model*, guardando dos cosas: el tipo (`ContentType`) y el id.

Caso típico: **comentarios** (o notas, adjuntos, etiquetas, registro de actividad) que se pueden poner en libros, autores y préstamos.

```python
# core/models.py
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class Nota(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")    # no es una columna

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)  # quien la escribe
    texto = models.TextField()
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]   # imprescindible
        ordering = ["-creada"]
```

```python
Nota.objects.create(objeto=libro, usuario=user, texto="Ejemplar con la portada rota")
Nota.objects.create(objeto=prestamo, usuario=user, texto="El socio pidió prórroga por teléfono")

nota.objeto          # el Libro o el Prestamo (una consulta extra)
```

### `GenericRelation`: la *reverse relation*

```python
from django.contrib.contenttypes.fields import GenericRelation

class Libro(ModeloConFechas):
    ...
    notas = GenericRelation("core.Nota", related_query_name="libro")
```

```python
libro.notas.all()
libro.notas.create(usuario=user, texto="…")
Libro.objects.filter(notas__texto__icontains="rota")       # por el nombre del campo: notas
Nota.objects.filter(libro__titulo__icontains="dune")       # gracias a related_query_name="libro"
Libro.objects.annotate(n_notas=Count("notas"))
```

> ⚠️ Con `GenericRelation`, **al borrar el libro se borran sus notas** (*cascade*). Sin ella, las notas quedarían huérfanas apuntando a un id que ya no existe.

> ⚠️ **`related_query_name` crea un nombre en el *model* `Nota`.** Con `GenericRelation(..., related_query_name="autor")` en `Autor`, `Nota` gana una *reverse relation* llamada `autor`: si `Nota` tuviera además un *field* `autor` (quien la escribe), chocarían y `Nota.objects.create(autor=user, …)` fallaría con *"Direct assignment to the reverse side of a related set is prohibited"*. Por eso el *field* se llama `usuario`. Comprobado al resolver el ejercicio.

### *Performance*: `GenericPrefetch`

`GenericForeignKey` no admite `select_related`. Para listar notas con sus objetos sin N+1:

```python
Nota.objects.prefetch_related("objeto")      # una consulta por cada tipo de modelo

from django.contrib.contenttypes.prefetch import GenericPrefetch
Nota.objects.prefetch_related(
    # prefetch_related("objeto") traería cada tipo con su QuerySet por defecto; GenericPrefetch da uno
    # por tipo, para que pintar prestamo.socio no sea otro N+1
    GenericPrefetch("objeto", [Libro.objects.only("titulo"), Prestamo.objects.select_related("socio")]),
)
```

---

## 3. Contenido polimórfico: tres formas de modelarlo

Ejemplo: el material de una biblioteca puede ser un libro, una revista o un audiolibro, con *fields* comunes y *fields* propios. ¿Cómo lo modelas?

| Opción | Cómo | Ventajas | Inconvenientes |
|---|---|---|---|
| ***Multi-table inheritance*** (módulo 06) | `Material` → `Libro`, `Revista`, `Audiolibro` | Integridad, FK reales, *queries* sobre la base | JOIN por cada acceso; saber el tipo concreto requiere *queries* |
| ***Generic relation*** | Un `Prestamo` con `GenericForeignKey` a cualquier material | Muy flexible, añades tipos sin migrar `Prestamo` | Sin *referential integrity* en la BD; *queries* más complejas |
| **Una tabla + `JSONField`** | `Material(tipo, comunes…, extra=JSON)` | Una tabla, *queries* simples | Validación de `extra` a mano; los *fields* de JSON se consultan peor |

Un *pattern* clásico: un *model* `Contenido` con **orden** (`OrdenField` del módulo 06) que apunta con `GenericForeignKey` a varios tipos, y esos tipos comparten *fields* con una clase base **abstracta** (módulo 06 §8.1; no es la *multi-table inheritance* de la tabla). Es lo que hacen muchas plataformas de cursos (un módulo contiene textos, vídeos, imágenes y archivos en un orden concreto):

```python
class Contenido(models.Model):
    modulo = models.ForeignKey("Modulo", on_delete=models.CASCADE, related_name="contenidos")
    content_type = models.ForeignKey(
        ContentType, on_delete=models.CASCADE,
        limit_choices_to={"model__in": ("texto", "video", "imagen", "archivo")},
    )
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")
    orden = OrdenField(blank=True, para_campos=["modulo"])

    class Meta:
        ordering = ["orden"]


class ItemBase(models.Model):
    titulo = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

class Texto(ItemBase):
    contenido = models.TextField()

class Video(ItemBase):
    url = models.URLField()

class Imagen(ItemBase):
    archivo = models.ImageField(upload_to="imagenes")
```

`limit_choices_to` restringe los tipos válidos en *forms* y admin. En uso (es un ejemplo aparte: la biblioteca no tiene `Modulo`):

```python
Contenido.objects.create(modulo=m, item=Video.objects.create(titulo="Intro", url="https://…"))

for c in m.contenidos.prefetch_related("item"):   # una query por tipo, no una por contenido
    print(c.orden, c.item.titulo)
```

> **Criterio**: si los tipos son pocos y estables, y necesitas integridad y *queries* sobre los *fields* comunes, *multi-table inheritance* o una tabla con columnas. Si los "tipos de cosa a la que se engancha algo" son muchos y abiertos (notas, adjuntos, etiquetas, auditoría), *generic relation*.

---

## 4. Ejemplo práctico: registro de actividad (*audit log*)

Un registro de quién hizo qué sobre cualquier *model*:

```python
class Actividad(models.Model):
    class Accion(models.TextChoices):
        CREAR = "crear"
        EDITAR = "editar"
        BORRAR = "borrar"

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)         # CharField: admite pk enteras y UUID
    objeto = GenericForeignKey("content_type", "object_id")
    accion = models.CharField(max_length=10, choices=Accion)
    cambios = models.JSONField(default=dict)
    fecha = models.DateTimeField(auto_now_add=True)
```

```python
def registrar(usuario, objeto, accion, cambios=None):
    Actividad.objects.create(
        usuario=usuario if usuario and usuario.is_authenticated else None,
        content_type=ContentType.objects.get_for_model(objeto),
        object_id=str(objeto.pk),
        accion=accion,
        cambios=cambios or {},
    )


# en un service, después de guardar
registrar(usuario, libro, Actividad.Accion.EDITAR, {"titulo": ["Dune", "Dune (2026)"]})   # antes y después
```

> El usuario que hace la acción **no está disponible en un *signal*** (los *signals* no conocen la *request*). Por eso la auditoría se registra mejor en el *service* o la *view*, o guardando el usuario de la *request* en un `contextvar` desde un *middleware* (como el `request_id` del módulo 16).

---

## ❌ Errores típicos

- Olvidar el *index* sobre `(content_type, object_id)`: cada *query* inversa recorre la tabla entera.
- Olvidar `GenericRelation` en los *models* destino y acumular filas huérfanas.
- Usar *generic relations* para relaciones que siempre son al mismo *model* (una FK normal es mejor).
- Esperar *referential integrity* de la base de datos: un `object_id` puede apuntar a algo borrado.
- `object_id` entero cuando algún *model* destino usa UUID.

---

## 🏋️ Ejercicio

1. Crea el *model* `Nota` genérico y añade `GenericRelation` a `Libro`, `Autor` y `Prestamo`.
2. Crea una FBV `GET/POST /notas/<app>/<modelo>/<pk>/` que liste y cree notas para cualquier objeto, validando que el *model* es uno de los permitidos.
3. Lista las 20 últimas notas con su objeto sin N+1 (usa `prefetch_related("objeto")` y comprueba el número de *queries*).

<details>
<summary>Solución</summary>

**1.** En `core/models.py` (con los imports de `settings`, `GenericForeignKey` y `ContentType`):

```python
class Nota(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")  # no es una columna

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )  # quien la escribe
    texto = models.TextField()
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]  # imprescindible
        ordering = ["-creada"]

    def __str__(self):
        return self.texto[:50]
```

Y en los tres *models* destino (`from django.contrib.contenttypes.fields import GenericRelation`):

```python
# catalogo/models.py → Autor
notas = GenericRelation("core.Nota", related_query_name="autor")
# catalogo/models.py → Libro
notas = GenericRelation("core.Nota", related_query_name="libro")
# prestamos/models.py → Prestamo
notas = GenericRelation("core.Nota", related_query_name="prestamo")
```

`makemigrations core --name nota`: solo `Nota` tiene tabla; `GenericRelation` no crea columnas.

**2 y 3.**

```python
# core/views.py
import json

from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .models import Nota

PERMITIDOS = {("catalogo", "libro"), ("catalogo", "autor"), ("prestamos", "prestamo")}


def objetos_visibles(request, modelo):
    """Lo que el usuario puede ver de ese modelo: los préstamos, solo los suyos (módulo 14)."""
    qs = modelo._default_manager.all()
    if modelo._meta.label_lower == "prestamos.prestamo" and not request.user.has_perm(
        "prestamos.view_prestamo"
    ):
        qs = qs.filter(socio=request.user)
    return qs


def nota_a_dict(nota: Nota) -> dict:
    return {
        "id": nota.pk,
        "texto": nota.texto,
        "usuario": str(nota.usuario),
        "creada": nota.creada.isoformat(),
    }


@login_required
@require_http_methods(["GET", "POST"])
def notas(request, app, modelo, pk):
    if (app, modelo) not in PERMITIDOS:
        raise Http404
    ct = get_object_or_404(ContentType, app_label=app, model=modelo)
    objeto = get_object_or_404(objetos_visibles(request, ct.model_class()), pk=pk)

    if request.method == "POST":
        try:
            texto = json.loads(request.body).get("texto", "").strip()
        except (json.JSONDecodeError, AttributeError):
            return JsonResponse({"error": "JSON inválido"}, status=400)
        if not texto:
            return JsonResponse({"errores": {"texto": ["Obligatorio."]}}, status=400)
        nota = Nota.objects.create(objeto=objeto, usuario=request.user, texto=texto)
        return JsonResponse(nota_a_dict(nota), status=201)

    lista = Nota.objects.filter(content_type=ct, object_id=objeto.pk).select_related("usuario")
    return JsonResponse({"results": [nota_a_dict(n) for n in lista]})


def ultimas_notas() -> list[dict]:
    """Las 20 últimas notas con su objeto: 1 consulta + 1 por cada TIPO de objeto (no por nota)."""
    lista = Nota.objects.select_related("content_type")[:20].prefetch_related("objeto")
    return [{"texto": n.texto, "sobre": str(n.objeto), "tipo": n.content_type.model} for n in lista]
```

```python
# config/urls.py
from core import views as core_views

path("notas/<str:app>/<str:modelo>/<int:pk>/", core_views.notas, name="notas"),
```

- La *allowlist* `PERMITIDOS` impide pedir notas de `usuarios.usuario` u otros *models* internos.
- El objeto se busca en `objetos_visibles()`: un socio no puede leer ni escribir notas en el préstamo de otro (404), con el mismo principio del módulo 14.
- La *view* usa la *session*, así que el `POST` exige el *token* CSRF como cualquier formulario de Django (módulo 29; Angular lo envía solo, módulo 51). El `client` de los *tests* no lo comprueba.
- `ultimas_notas()`: `prefetch_related("objeto")` agrupa por tipo, así que hace **una *query* por cada *model* distinto**, no por nota.

Comprobado con *tests*:

```python
# core/tests/test_notas.py
"""Ejercicio del módulo 17."""

import json

import pytest
from django.db import connection
from django.db.models import Count
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Libro
from core.models import Nota
from core.views import ultimas_notas
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def escena():
    ana = Usuario.objects.create_user("ana@example.com")
    luis = Usuario.objects.create_user("luis@example.com")
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    autor = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1")
    de_luis = Prestamo.objects.create(ejemplar=ejemplar, socio=luis, fecha_limite=timezone.now())
    return {"ana": ana, "libro": libro, "autor": autor, "de_luis": de_luis}


def test_crear_y_listar_notas_de_cualquier_objeto(client, escena):
    client.force_login(escena["ana"])
    url = f"/notas/catalogo/libro/{escena['libro'].pk}/"
    r = client.post(url, json.dumps({"texto": "Portada rota"}), content_type="application/json")
    assert r.status_code == 201
    client.post(
        f"/notas/catalogo/autor/{escena['autor'].pk}/",
        json.dumps({"texto": "Biografía pendiente"}),
        content_type="application/json",
    )
    assert [n["texto"] for n in client.get(url).json()["results"]] == ["Portada rota"]
    # la relación inversa; el filtro desde Libro (por el nombre de la GenericRelation, notas) y desde Nota
    # (por su related_query_name, libro)
    assert escena["libro"].notas.count() == 1
    assert Libro.objects.filter(notas__texto__icontains="rota").get() == escena["libro"]
    assert Nota.objects.filter(libro__titulo=escena["libro"].titulo).get().texto == "Portada rota"
    assert Libro.objects.annotate(n=Count("notas")).get().n == 1


def test_validaciones_y_permisos(client, escena):
    assert client.get(f"/notas/catalogo/libro/{escena['libro'].pk}/").status_code == 401  # sin sesión (módulo 14)
    client.force_login(escena["ana"])
    assert client.get("/notas/usuarios/usuario/1/").status_code == 404  # modelo no permitido
    assert client.get("/notas/catalogo/libro/999/").status_code == 404
    assert (
        client.get(f"/notas/prestamos/prestamo/{escena['de_luis'].pk}/").status_code == 404
    )  # ajeno
    r = client.post(
        f"/notas/catalogo/libro/{escena['libro'].pk}/", "{}", content_type="application/json"
    )
    assert r.status_code == 400


def test_borrar_el_libro_borra_sus_notas(escena):
    libro = Libro.objects.create(
        titulo="Fundación", isbn="9788497593809"
    )  # sin préstamos (PROTECT)
    Nota.objects.create(objeto=libro, usuario=escena["ana"], texto="x")
    Nota.objects.create(objeto=escena["autor"], usuario=escena["ana"], texto="y")
    libro.delete()
    assert list(Nota.objects.values_list("texto", flat=True)) == ["y"]  # gracias a GenericRelation


def test_ultimas_notas_sin_n_mas_1(escena):
    ana = escena["ana"]
    for i in range(10):
        Nota.objects.create(objeto=escena["libro"], usuario=ana, texto=f"l{i}")
        Nota.objects.create(objeto=escena["autor"], usuario=ana, texto=f"a{i}")
    with CaptureQueriesContext(connection) as consultas:
        resultado = ultimas_notas()
    assert len(resultado) == 20 and {r["tipo"] for r in resultado} == {"libro", "autor"}
    assert len(consultas) == 3  # notas + libros + autores, tengas 20 o 2.000 notas
```

```text
$ uv run pytest -q
62 passed
```

En el *test* de borrado, el libro es uno **sin préstamos**: el de la escena tiene un ejemplar prestado y `Prestamo.ejemplar` es `PROTECT` (módulo 06): el borrado en cascada `Libro → Ejemplar` tropieza con el préstamo y falla con `ProtectedError`, que es justo lo que queremos en una biblioteca.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué guarda la tabla `django_content_type` y para qué la usa Django?
2. ¿Cómo funciona una `GenericForeignKey`? ¿Qué pierdes frente a una `ForeignKey`?
3. ¿Para qué sirve `GenericRelation`?
4. ¿Cómo modelarías contenido polimórfico (*polymorphic models*)? Compara las opciones.
