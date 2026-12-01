# 05 · *Forms* y validación

> **Objetivo:** dominar la validación de Django con `Form` y `ModelForm`: el ciclo de validación, `clean_<campo>`, `clean`, *validators* reutilizables y *formsets*. Aunque tu frontend sea Angular, los *forms* de Django siguen siendo útiles para **validar datos de entrada** (JSON, CSV importados), para el **admin** y como base para entender los *serializers* de DRF, que copian este diseño.
>
> **Documentación oficial:** [Forms](https://docs.djangoproject.com/en/6.1/topics/forms/) · [Form and field validation](https://docs.djangoproject.com/en/6.1/ref/forms/validation/) · [ModelForm](https://docs.djangoproject.com/en/6.1/topics/forms/modelforms/) · [Formsets](https://docs.djangoproject.com/en/6.1/topics/forms/formsets/) · [Validators](https://docs.djangoproject.com/en/6.1/ref/validators/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está por qué un *form* de Django sirve aunque nunca pintes un formulario HTML. El resto del módulo es el detalle.

### El problema, con un ejemplo que ya conoces

Angular manda un libro nuevo:

```json
{"titulo": "  Dune ", "isbn": "978-84-9759", "paginas": "muchas", "autor": 999, "destacado": true}
```

Si lo validas a mano en la *view*, acabas con cuarenta líneas de `if` y tres problemas:

1. **Todo llega como texto.** `"412"` no es `412`, `"2026-10-22"` no es una fecha. Cada campo necesita su conversión, y cada conversión su `try/except`.
2. **Los errores salen como salen.** Uno devuelve `"isbn mal"`, otro un 500, otro se para en el primer error y no dice nada del resto. Angular no sabe qué mostrar junto a cada campo.
3. **Se cuela lo que no debería.** Si haces `Libro(**datos)`, el cliente puede mandar `"destacado": true` (o `"es_admin": true`) y lo guardas (*mass assignment*). Y la regla "ISBN válido" vive en esta *view*: la importación por CSV y el *admin* no la aplican.

Un ***form*** de Django es, ante todo, **un validador y conversor de datos**: declaras los campos una vez y te devuelve datos de Python (`cleaned_data`) o errores por campo con un *code* estable (`errors`). Un **`ModelForm`** genera esos campos a partir del *model*, aplica sus reglas y solo acepta los campos que listas en `fields`.

### La idea en una imagen

![El ciclo de validación de form.is_valid()](img/05-ciclo.svg)

- **Primero, campo a campo**: convertir (`to_python`), reglas del campo (`required`), ***validators*** (`max_length`, los tuyos) y tu `clean_<campo>()`. Un campo que falla aquí **no entra** en `cleaned_data`.
- **Después, el *form* entero**: `clean()`, para reglas que implican varios campos ("desde ≤ hasta").
- **En un `ModelForm`, además, el *model***: `full_clean()` aplica sus *validators*, `unique` y *constraints*.
- **Salida**: `cleaned_data` (todo bien, con *types* de Python) o `errors` (por campo, con `message` y `code`).

Piénsalo como **el mostrador de facturación de un aeropuerto**. Revisan cada maleta por separado (peso, tamaño: los campos), después tu reserva entera (¿el nombre del billete coincide con el pasaporte?: `clean()`) y por último consultan el sistema de la aerolínea (¿ese asiento ya está ocupado?: `unique`). Al final te dan la tarjeta de embarque (`cleaned_data`) o una lista de lo que falla, maleta por maleta (`errors`).

¿Y dónde pones cada regla? Depende de por cuántos caminos pueden entrar los datos:

![Form, model y base de datos: quién comprueba cada regla](img/05-capas.svg)

| | `Form` | `ModelForm` |
|---|---|---|
| Campos | Los declaras tú | Se generan del *model* (los de `fields`) |
| Sabe guardar | No | Sí: `form.save()` (`INSERT` o, con `instance=`, `UPDATE`) |
| Reglas del *model* (`unique`, *validators*, *constraints*) | No | Sí, vía `full_clean()` |
| Para | Búsquedas, filtros, filas de un CSV, "contacto" | Crear y editar un *model* |

### Pruébalo: un `ModelForm` contra datos de Angular

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/05-formularios/`, fuera de la biblioteca. Crea ahí `formularios.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python formularios.py
```

```python
# formularios.py
import django
from django.conf import settings

settings.configure(
    LANGUAGE_CODE="es-es", INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django import forms  # noqa: E402
from django.core.validators import RegexValidator  # noqa: E402
from django.db import connection, models  # noqa: E402


class Libro(models.Model):
    titulo = models.CharField(max_length=200)
    isbn = models.CharField(max_length=13, unique=True,
                            validators=[RegexValidator(r"^\d{13}$", "13 dígitos", code="isbn_formato")])
    paginas = models.PositiveIntegerField()
    destacado = models.BooleanField(default=False)   # solo lo decide un bibliotecario

    class Meta:
        app_label = "demo"


class LibroForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["titulo", "isbn", "paginas"]       # lista blanca: destacado NO está

    def clean_titulo(self):
        return self.cleaned_data["titulo"].strip()


with connection.schema_editor() as editor:
    editor.create_model(Libro)

# 1) Lo que manda Angular: todo strings, espacios de más y un campo que no debería tocar
form = LibroForm(data={"titulo": "  Dune ", "isbn": "9788497593793", "paginas": "412", "destacado": True})
print("1.", form.is_valid(), form.cleaned_data)
libro = form.save()
print("   guardado:", repr(libro.titulo), "destacado =", libro.destacado)

# 2) Otra vez el mismo ISBN y un número que no es número
form = LibroForm(data={"titulo": "Dune bis", "isbn": "9788497593793", "paginas": "muchas"})
print("2.", form.is_valid(), form.errors.get_json_data())

# 3) Sin formulario: save() NO valida
Libro(titulo="Malo", isbn="123", paginas=1).save()
print("3. guardado sin validar:", Libro.objects.filter(isbn="123").exists())
```

```text
1. True {'titulo': 'Dune', 'isbn': '9788497593793', 'paginas': 412}
   guardado: 'Dune' destacado = False
2. False {'paginas': [{'message': 'Introduzca un número entero.', 'code': 'invalid'}], 'isbn': [{'message': 'Ya existe Libro con este Isbn.', 'code': 'unique'}]}
3. guardado sin validar: True
```

Lo que tienes que ver:

- **`'paginas': 412` sin comillas y `'Dune'` sin espacios**: el *form* convirtió el *type* y aplicó tu `clean_titulo`. **`destacado = False`**: el cliente lo mandó a `True`, pero no está en `fields` y se ignoró.
- **Dos errores a la vez, cada uno en su campo y con su `code`** (`invalid`, `unique`). El mensaje cambia con el idioma; el `code`, no: es lo que debería mirar Angular.
- **El caso 3 guarda un ISBN de 3 dígitos**: el `RegexValidator` del *model* solo corre en `full_clean()`, y `save()` no lo llama. La única defensa que no depende de quién guarda es una *constraint* de base de datos (módulo 06).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Campos del *form* (`IntegerField`, `DateField`…) | Convertir *strings* a *types* de Python | `"412" + 1`, fechas como texto, `try/except` en cada *view* |
| `clean_<campo>()` | Normalizar o validar **un** campo | La regla vive en la *view* y no se reutiliza |
| `clean()` | Reglas entre **varios** campos | "desde > hasta" pasa como válido |
| *Validator* reutilizable (`validar_isbn13`) | Una regla, muchos sitios (*forms*, *models*) | La misma comprobación copiada, y una copia desactualizada |
| `fields = [...]` en `ModelForm` | Lista blanca de lo que el cliente puede tocar | `"__all__"`: un campo nuevo (`es_admin`) queda expuesto sin que nadie lo decida |
| `errors.get_json_data()` + `code=` | Errores por campo que Angular puede interpretar | Un texto suelto, o el primer error solamente |
| `queryset=` limitado en `ModelChoiceField` | Solo opciones del usuario | Asignar un libro de otra biblioteca cambiando un id |
| *Formset* | Validar muchas filas iguales (un CSV) | Un bucle de `if` sin errores por fila |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca, `catalogo/forms.py` y `catalogo/validators.py`**: `BusquedaAvanzadaForm`, `LibroForm`, el *formset* de importación y `validar_isbn13`, tal como los construye este módulo.
- **Gastos no usa *forms***: su API es DRF y valida con *serializers*, que **copian este diseño**. En `usuarios/api/serializers.py` (módulos 35 y 71), `RegistroSerializer` tiene un `validate_email` (el `clean_<campo>` de DRF) que normaliza el email, y la contraseña que se elige al completar el registro pasa por los *validators* de contraseña de Django y vuelve como error de su *field* (400, nunca 500).
- **Gastos, `informes/models.py`** (módulo 78): las reglas que no pueden fallar nunca son *constraints* de base de datos (`UniqueConstraint` "un informe por hogar y mes", `CheckConstraint` "el mes empieza el día 1"): la capa de abajo de la segunda imagen.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Diferencia entre <code>clean_isbn()</code> y <code>clean()</code>? ¿Dónde pondrías "la fecha de devolución debe ser posterior a la de préstamo"?</summary>

`clean_isbn()` valida **un** campo y devuelve su valor (puede transformarlo). `clean()` se ejecuta después, con todos los campos, para reglas que cruzan varios. La de las fechas va en `clean()`, leyendo con `datos.get(...)` por si alguna falló antes.
</details>

<details>
<summary>2. Un compañero pone <code>fields = "__all__"</code> "para no mantener la lista". ¿Qué riesgo hay?</summary>

*Mass assignment*: cuando alguien añada al *model* un campo sensible (`es_admin`, `precio`, `destacado`), el *form* lo aceptará del cliente automáticamente, sin que nadie lo haya decidido. Con una lista explícita, un campo nuevo es privado hasta que lo añades.
</details>

<details>
<summary>3. Un servicio crea préstamos con <code>Prestamo(...).save()</code>. ¿Se aplican los <i>validators</i> del <i>model</i>?</summary>

No: `save()` no llama a `full_clean()`. O llamas a `obj.full_clean()` antes de guardar, o la regla tiene que ser una *constraint* de base de datos, que se aplica siempre (incluido `bulk_create` y el SQL a mano).
</details>

<details>
<summary>4. ¿Por qué devolver el <code>code</code> de cada error y no solo el mensaje?</summary>

Porque el mensaje cambia con el idioma y con la redacción; el `code` (`unique`, `isbn_control`) es estable. Angular puede decidir por el `code` qué mostrar o qué campo marcar, y traducir él mismo.
</details>

> **Ahora sí, el detalle.** Un *form* como validador y conversor (§1), el ciclo de validación completo (§2), *validators* reutilizables (§3), `ModelForm` (§4), validar JSON en una *view* (§5), los campos más usados y cómo limitar opciones (§6), *formsets* (§7) y lo mínimo para pintarlos en HTML (§8).

---

## 🏗️ En tu biblioteca

> El Pruébalo de arriba era un laboratorio aparte. **Desde aquí, lo que escribes va en tu proyecto:** `biblioteca/backend/`, con la terminal de VS Code dentro del contenedor (`cd /workspace/backend`). Este módulo valida los datos de entrada con *forms*: un *validator* de ISBN, `LibroForm`, la *view* `crear_libro` y un *formset* para importar filas.
>
> **Qué copiar y qué no.** Los bloques de código que empiezan con su ruta (`# catalogo/views.py`) van a ese archivo de tu biblioteca. Si la ruta dice *provisional* u *opcional*, es para probarlo y puedes quitarlo después. Los bloques sin ruta son ejemplos para entender la idea: no los copies.

| Paso | Qué haces | Archivos | Dónde |
|---|---|---|---|
| 1 | `BusquedaAvanzadaForm` | `catalogo/forms.py` | §1 |
| 2 | `validar_isbn13` | `catalogo/validators.py` | §3 |
| 3 | `LibroForm`, que usa el *validator* | `catalogo/forms.py` | §4 |
| 4 | `crear_libro`, que valida el JSON con `LibroForm` | `catalogo/views.py`; ruta `libros/nuevo/` en `catalogo/urls.py` | §5 y 🏋️ Ejercicio |
| 5 | El *formset* de importación, que rechaza ISBN repetidos | `catalogo/forms.py` | §7 y 🏋️ Ejercicio |
| 6 | El *test* de los *forms* | `catalogo/tests/test_formularios.py` | 🏋️ Ejercicio |

**Al terminar, comprueba:**

```bash
uv run pytest catalogo/tests/   # los del 03, el 04 y los nuevos, en verde
uv run python manage.py check
```

> **Si te pierdes:** el código de referencia está en `code_base/1.biblioteca-practica/backend/`. Los módulos 01-05 comparten su primer *commit* (`git log` → «hasta 05»): ahí ves cómo queda todo al terminar el 05.

---

## 1. Un *form* es un *validator* y conversor de datos

```python
# catalogo/forms.py
from django import forms

class BusquedaAvanzadaForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, strip=True)
    desde = forms.IntegerField(required=False, min_value=1450, max_value=2100)
    hasta = forms.IntegerField(required=False, min_value=1450, max_value=2100)
    solo_disponibles = forms.BooleanField(required=False)
```

```python
form = BusquedaAvanzadaForm(data={"q": "  dune ", "desde": "1960", "hasta": "abc"})
form.is_valid()          # False
form.errors              # {'hasta': ['Introduzca un número entero.']}
form.cleaned_data        # {'q': 'dune', 'desde': 1960, 'solo_disponibles': False}
```

- **Entrada:** datos crudos (strings de un `QueryDict` o de un JSON).
- **Salida:** `cleaned_data` con ***types* de Python** (`int`, `date`, `Decimal`, objetos de *model*…) y `errors` por campo.
- `form.errors.get_json_data()` devuelve los errores listos para una *response* JSON.

---

## 2. El ciclo de validación

Cuando llamas a `form.is_valid()` (o accedes a `form.errors`), Django ejecuta `full_clean()`:

```
Para cada campo, en orden de declaración:
  1. field.to_python(valor)      → convierte el string al tipo (o ValidationError)
  2. field.validate(valor)       → reglas propias del campo (required, choices…)
  3. field.run_validators(valor) → validadores (min_value, max_length, los tuyos)
  4. form.clean_<campo>()        → tu validación de ESE campo. Devuelve el valor (puedes transformarlo)

Después, una vez:
  5. form.clean()                → validaciones que implican VARIOS campos
  6. (ModelForm) _post_clean()   → construye la instancia y llama a instance.full_clean()
                                   (validadores del modelo, unique, constraints)
```

```python
class BusquedaAvanzadaForm(forms.Form):
    ...

    def clean_q(self):
        q = self.cleaned_data["q"]
        if q and len(q) < 2:
            raise forms.ValidationError("Escribe al menos 2 caracteres.", code="corto")
        return q.lower()                       # puedes normalizar

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde and hasta and desde > hasta:
            # error asociado a un campo concreto
            self.add_error("hasta", "Debe ser mayor o igual que 'desde'.")
        return datos
```

`add_error("hasta", …)` cuelga el error de ese campo. La alternativa es `raise forms.ValidationError("El rango está al revés.", code="rango")` dentro de `clean()`: entonces el error no es de ningún campo. Sale en `form.non_field_errors()` y, en el JSON de §5, bajo la clave `"__all__"`, que Angular tiene que saber leer:

```python
form.errors.get_json_data()
# {'__all__': [{'message': 'El rango está al revés.', 'code': 'rango'}]}
```

> ⚠️ En `clean()` usa `datos.get(...)`, nunca `datos[...]`: si un campo falló antes, **no está** en `cleaned_data`.

> 💡 Usa `code=` en los `ValidationError`. Permite que el frontend distinga errores sin depender del texto (que cambia con el idioma).

---

## 3. *Validators* reutilizables

Un *validator* es un *callable* que recibe un valor y lanza `ValidationError` si no es válido. Se reutiliza en *forms* **y** en *models*.

```python
# catalogo/validators.py
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext as _


def validar_isbn13(valor: str) -> None:
    digitos = valor.replace("-", "")
    if len(digitos) != 13 or not digitos.isdigit():
        raise ValidationError(_("El ISBN debe tener 13 dígitos."), code="isbn_formato")
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digitos[:12]))
    control = (10 - suma % 10) % 10
    if control != int(digitos[12]):
        raise ValidationError(_("El dígito de control del ISBN no es válido."), code="isbn_control")


@deconstructible  # para que una migration pueda escribirlo como texto (abajo)
class PalabrasProhibidasValidator:
    def __init__(self, palabras: list[str]):
        self.palabras = [p.lower() for p in palabras]

    def __call__(self, valor: str) -> None:
        encontradas = [p for p in self.palabras if p in valor.lower()]
        if encontradas:
            raise ValidationError(
                "Contiene palabras no permitidas: %(lista)s",
                code="palabras_prohibidas",
                params={"lista": ", ".join(encontradas)},
            )

    def __eq__(self, other):
        return isinstance(other, PalabrasProhibidasValidator) and self.palabras == other.palabras
```

Si pones `validators=[PalabrasProhibidasValidator(["spam"])]` en un campo del *model*, la *migration* tiene que guardar ese objeto como código Python: `catalogo.validators.PalabrasProhibidasValidator(["spam"])`. `@deconstructible` le enseña a Django a escribirlo así (guarda con qué argumentos se creó). `__eq__` le deja comparar el de la última *migration* con el del *model*: sin él los ve siempre distintos, y `makemigrations` genera una *migration* nueva cada vez que lo ejecutas.

`_()` (`gettext`) marca el mensaje para traducirlo: mientras no haya traducciones sale tal cual, y en el módulo 28 saldrá en el idioma de cada *request* (la API y Angular en inglés lo reciben en inglés). Los *validators* propios se escriben así desde el principio.

Django trae muchos: `MinLengthValidator`, `MaxValueValidator`, `RegexValidator`, `EmailValidator`, `URLValidator`, `FileExtensionValidator`, `validate_slug`…

---

## 4. `ModelForm`

Genera los campos a partir del *model* y sabe guardar.

```python
# catalogo/forms.py (añadido)
from .models import Libro
from .validators import validar_isbn13

class LibroForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["titulo", "isbn", "autor", "publicado"]   # ⚠️ nunca fields = "__all__" (ver errores típicos)
        labels = {"isbn": "ISBN-13"}
        help_texts = {"isbn": "Sin guiones."}
        error_messages = {"isbn": {"unique": "Ya existe un libro con ese ISBN."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["isbn"].validators.append(validar_isbn13)   # añade al campo generado

    def clean_titulo(self):
        return self.cleaned_data["titulo"].strip()
```

> ⚠️ **No redeclares el campo para añadirle un *validator*.** Lo intuitivo sería `isbn = forms.CharField(validators=[validar_isbn13])` en la clase, pero un campo declarado a mano **sustituye** al generado y Django ignora para él lo que pusiste en `Meta`: `labels`, `help_texts`, `max_length`… y `error_messages`. 🔎 Comprobado: con el campo redeclarado, un ISBN duplicado devuelve *"Ya existe Libro con este Isbn."* (el mensaje por defecto) en lugar de *"Ya existe un libro con ese ISBN."*. Añadiendo el *validator* en `__init__` se conserva todo. (Cuando en el módulo 06 el *model* declare sus propios *validators*, el `ModelForm` los recibirá sin hacer nada.)

```python
form = LibroForm(data={"titulo": "Dune", "isbn": "9788497593793", "autor": 1})
if form.is_valid():
    libro = form.save()                 # INSERT
else:
    form.errors

# Edición
form = LibroForm(data=datos, instance=libro)   # UPDATE de ese libro (con todos los campos en datos)

# Guardar sin escribir aún en la BD (para completar campos)
libro = form.save(commit=False)
libro.creado_por = request.user
libro.save()
form.save_m2m()                         # ⚠️ obligatorio con commit=False si hay ManyToMany
```

> ⚠️ **Un `ModelForm` espera todos sus campos** (la semántica de un `PUT`): lo que no llega lo trata como vacío. Con el `PATCH` de los módulos 03 y 04, que solo manda `{"titulo": …}`, `is_valid()` da «Este campo es obligatorio» en `isbn` y `autor`. Para un `PATCH`, completa con los valores actuales:
>
> ```python
> from django.forms.models import model_to_dict
>
> form = LibroForm(data={**model_to_dict(libro, fields=LibroForm.Meta.fields), **datos}, instance=libro)
> ```
>
> DRF lo resuelve con `partial=True` (módulo 33).

### Validación del *model* dentro del `ModelForm`

`ModelForm.is_valid()` también ejecuta `Libro.full_clean()`: *validators* de los campos del *model*, `unique`, `unique_together` y las `constraints` con `violation_error_message`. Por eso conviene **poner las reglas de datos en el *model*** (se aplican en el admin, en los *forms* y, llamándolo, en cualquier sitio) y las reglas de interfaz en el *form*. De datos: "el ISBN tiene 13 dígitos" (vale entre quien entre). De interfaz: "repite la contraseña", "acepta las condiciones", "al menos 2 letras para buscar" (solo tienen sentido en ese formulario).

> ⚠️ `Model.save()` **no** llama a `full_clean()`. Si guardas un *model* a mano en un *service*, valida explícitamente con `obj.full_clean()` o confía en las *constraints* de la base de datos (módulo 06).

---

## 5. Usar *forms* para validar JSON en una *view*

```python
# catalogo/views.py (añadido)
import json

from django.contrib.auth.decorators import permission_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

@permission_required("catalogo.add_libro", raise_exception=True)
@require_POST
def crear_libro(request):
    try:
        datos = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    form = LibroForm(data=datos)
    if not form.is_valid():
        return JsonResponse({"errores": form.errors.get_json_data()}, status=400)

    libro = form.save()
    return JsonResponse(libro_a_dict(libro), status=201)
```

*Response* de error:

```json
{
  "errores": {
    "isbn": [{"message": "El dígito de control del ISBN no es válido.", "code": "isbn_control"}]
  }
}
```

Esto es, en pequeño, lo que hace un *serializer* de DRF (módulo 33).

Una *view* que crea datos declara siempre **quién** puede usarla: `@permission_required("catalogo.add_libro", raise_exception=True)` responde 403 a quien no tenga ese *permission* (anónimos incluidos); los *permissions* los verás en el módulo 14. Y, como en todo `POST`, `CsrfViewMiddleware` exige el *token* CSRF (módulo 29); por eso el ejercicio la prueba con el `Client` de los tests, que no lo pide.

---

## 6. Campos más usados

| Campo | Convierte a | Notas |
|---|---|---|
| `CharField`, `EmailField`, `URLField`, `SlugField` | `str` | `strip=True` por defecto |
| `IntegerField`, `DecimalField`, `FloatField` | `int`, `Decimal`, `float` | `min_value`, `max_value`, `max_digits`, `decimal_places` |
| `DateField`, `DateTimeField`, `TimeField`, `DurationField` | `date`, `datetime`… | `input_formats` |
| `BooleanField` | `bool` | ⚠️ `required=True` significa "debe estar marcado" |
| `ChoiceField`, `MultipleChoiceField`, `TypedChoiceField` | `str` / lista / *type* | `choices` |
| `ModelChoiceField`, `ModelMultipleChoiceField` | instancia / `QuerySet` | `queryset=` limita las opciones válidas |
| `FileField`, `ImageField` | `UploadedFile` | Requieren `files=request.FILES` (módulo 20) |
| `JSONField` | `dict`/`list` | |

### Limitar las opciones según el usuario

Muy importante para la seguridad: un `ModelChoiceField` acepta cualquier id que exista en su `queryset`. Limítalo en `__init__`:

```python
class PrestamoForm(forms.ModelForm):
    class Meta:
        model = Prestamo
        fields = ["ejemplar", "socio"]

    def __init__(self, *args, biblioteca=None, **kwargs):
        super().__init__(*args, **kwargs)
        if biblioteca is not None:
            self.fields["ejemplar"].queryset = Ejemplar.objects.filter(
                biblioteca=biblioteca, disponible=True
            )


# en la view: el filtro lo pone el servidor, no el cliente
form = PrestamoForm(data=request.POST, biblioteca=biblioteca_del_usuario)
```

Un `ejemplar` de otra biblioteca da el error `invalid_choice`, como si no existiera. (Es un caso imaginario, con varias bibliotecas: el `Ejemplar` del curso, que llega en el módulo 06, no tiene campo `biblioteca` porque solo hay una.)

---

## 7. *Formsets*: varios *forms* a la vez

Un *formset* gestiona una lista de *forms* iguales. Lo usarás en el admin (*inlines*, módulo 18) y para validar **filas de una importación**.

Un *formset* nació para HTML: todos los campos de todas las filas llegan en un solo `POST`, así que cada uno lleva el número de su fila delante (`form-0-isbn`, `form-1-isbn`) y dos contadores dicen cuántas hay (el *management form*). Para validar filas de un CSV hay que darle ese formato. Dos filas de entrada:

```python
[{"isbn": "9788497593793", "titulo": "Dune", "autor": "Herbert"},
 {"isbn": "9788445071779", "titulo": "Fundación", "autor": "Asimov"}]
# se convierten en
{"form-TOTAL_FORMS": "2", "form-INITIAL_FORMS": "0",
 "form-0-isbn": "9788497593793", "form-0-titulo": "Dune", "form-0-autor": "Herbert",
 "form-1-isbn": "9788445071779", "form-1-titulo": "Fundación", "form-1-autor": "Asimov"}
```

`extra=0` dice que no añada formularios vacíos de más (en HTML serían filas en blanco para rellenar).

```python
from django.forms import formset_factory

class FilaImportacionForm(forms.Form):
    isbn = forms.CharField(validators=[validar_isbn13])
    titulo = forms.CharField(max_length=300)
    autor = forms.CharField(max_length=200)

FilasFormSet = formset_factory(FilaImportacionForm, extra=0)

# Convertir las filas de un CSV al formato que espera el formset
def a_datos_formset(filas: list[dict]) -> dict:
    datos = {"form-TOTAL_FORMS": str(len(filas)), "form-INITIAL_FORMS": "0"}
    for i, fila in enumerate(filas):
        for clave, valor in fila.items():
            datos[f"form-{i}-{clave}"] = valor
    return datos

formset = FilasFormSet(data=a_datos_formset(filas_csv))
if formset.is_valid():
    validas = [f.cleaned_data for f in formset]
else:
    errores_por_fila = formset.errors        # lista: un dict de errores por fila
```

- `modelformset_factory` y `inlineformset_factory` hacen lo mismo con `ModelForm` (por ejemplo, los ejemplares de un libro).
- Para validaciones entre filas (ISBN repetido en el mismo CSV) se usa un `BaseFormSet` con `clean()`.

---

## 8. Renderizar *forms* (lo mínimo)

Aunque tu frontend sea Angular, conviene saber que Django puede pintar el *form* con errores incluidos:

```html
<form method="post">
  {% csrf_token %}
  {{ form }}                 {# usa la plantilla div por defecto #}
  <button>Guardar</button>
</form>
```

Desde Django 5.0 puedes pintar un campo completo (etiqueta, ayuda, errores) con `{{ form.titulo.as_field_group }}`.

---

## ❌ Errores típicos

- `fields = "__all__"` en un `ModelForm`: cuando alguien añade un campo sensible al *model* (`es_admin`, `precio`), queda expuesto automáticamente. Lista los campos.
- Acceder a `cleaned_data["campo"]` en `clean()` cuando el campo ya falló.
- `commit=False` y olvidar `save_m2m()`.
- Confiar en que `Model.save()` valida.
- No limitar el `queryset` de un `ModelChoiceField` (un usuario puede asignar objetos de otro).
- Validar en la *view* con `if` en vez de en el *form* (la lógica no se reutiliza).

---

## 🏋️ Ejercicio

1. Crea `validar_isbn13` y úsalo en `LibroForm`.
2. Crea la FBV `crear_libro` del apartado 5 y pruébala con:
   ```bash
   curl -X POST localhost:8000/catalogo/libros/nuevo/ \
     -H "Content-Type: application/json" \
     -d '{"titulo":"Dune","isbn":"9788497593794","autor":1}'
   ```
   (Espera un **403 *CSRF verification failed***: Django exige el *token* CSRF en todo `POST` y `curl` no lo envía. Es la protección funcionando, no un fallo de tu *view*. Para ver la validación, usa el *test* de la solución: el `Client` de los *tests* no exige el *token*, y `admin_client` es un superusuario, que tiene todos los *permissions*. En el módulo 29 verás cómo funciona CSRF y en DRF cómo se resuelve con JWT (*JSON Web Token*).)
3. Crea un *formset* que valide una lista de filas `{isbn, titulo, autor}` y que, además, rechace ISBN repetidos dentro de la propia lista (pista: `BaseFormSet.clean`).

<details>
<summary>Solución</summary>

```python
# catalogo/forms.py
from django import forms
from django.forms import BaseFormSet, formset_factory

from .models import Libro
from .validators import validar_isbn13


class BusquedaAvanzadaForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, strip=True)
    desde = forms.IntegerField(required=False, min_value=1450, max_value=2100)
    hasta = forms.IntegerField(required=False, min_value=1450, max_value=2100)
    solo_disponibles = forms.BooleanField(required=False)

    def clean_q(self):
        q = self.cleaned_data["q"]
        if q and len(q) < 2:
            raise forms.ValidationError("Escribe al menos 2 caracteres.", code="corto")
        return q.lower()

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde and hasta and desde > hasta:
            self.add_error("hasta", "Debe ser mayor o igual que 'desde'.")
        return datos


class LibroForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["titulo", "isbn", "autor", "publicado"]
        labels = {"isbn": "ISBN-13"}
        help_texts = {"isbn": "Sin guiones."}
        error_messages = {"isbn": {"unique": "Ya existe un libro con ese ISBN."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["isbn"].validators.append(validar_isbn13)  # el campo generado, con Meta aplicado

    def clean_titulo(self):
        return self.cleaned_data["titulo"].strip()


class FilaImportacionForm(forms.Form):
    isbn = forms.CharField(validators=[validar_isbn13])
    titulo = forms.CharField(max_length=300)
    autor = forms.CharField(max_length=200)


class BaseFilasFormSet(BaseFormSet):
    def clean(self):
        if any(self.errors):
            return
        vistos = set()
        for form in self.forms:
            isbn = form.cleaned_data.get("isbn")
            if isbn in vistos:
                raise forms.ValidationError(
                    f"ISBN repetido en el archivo: {isbn}", code="duplicado"
                )
            vistos.add(isbn)


FilasFormSet = formset_factory(FilaImportacionForm, formset=BaseFilasFormSet, extra=0)


def a_datos_formset(filas: list[dict]) -> dict:
    datos = {"form-TOTAL_FORMS": str(len(filas)), "form-INITIAL_FORMS": "0"}
    for i, fila in enumerate(filas):
        for clave, valor in fila.items():
            datos[f"form-{i}-{clave}"] = valor
    return datos
```

`validar_isbn13` es la del apartado 3 (`catalogo/validators.py`) y `crear_libro` la del apartado 5, en `catalogo/views.py`. Falta su ruta, **antes** de `libros/<int:pk>/` por claridad (aunque `nuevo` no encajaría con `int`):

```python
# catalogo/urls.py (añadido)
path("libros/nuevo/", views.crear_libro, name="crear_libro"),
```

Para el apartado 3, la clave está en `BaseFilasFormSet.clean()`: solo se ejecuta si todas las filas son válidas por separado (`if any(self.errors): return`), y su error no es de ninguna fila sino del conjunto: se lee con `formset.non_form_errors()`.

```python
# catalogo/tests/test_formularios.py
import json

import pytest

from catalogo.forms import BusquedaAvanzadaForm, FilasFormSet, a_datos_formset
from catalogo.models import Autor

pytestmark = pytest.mark.django_db


def test_busqueda_convierte_y_valida():
    form = BusquedaAvanzadaForm(data={"q": "  dune ", "desde": "1960", "hasta": "abc"})
    assert not form.is_valid()
    assert form.errors == {"hasta": ["Introduzca un número entero."]}
    assert form.cleaned_data == {"q": "dune", "desde": 1960, "solo_disponibles": False}
    form = BusquedaAvanzadaForm(data={"desde": "2000", "hasta": "1990"})
    assert not form.is_valid() and "hasta" in form.errors


def test_crear_libro_por_json(admin_client):  # la view exige catalogo.add_libro
    autor = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    malo = {"titulo": "Dune", "isbn": "9788497593794", "autor": autor.pk}
    r = admin_client.post(
        "/catalogo/libros/nuevo/", json.dumps(malo), content_type="application/json"
    )
    assert r.status_code == 400
    assert r.json() == {
        "errores": {
            "isbn": [
                {"message": "El dígito de control del ISBN no es válido.", "code": "isbn_control"}
            ]
        }
    }
    bueno = {**malo, "isbn": "9788497593793", "titulo": "  Dune "}
    r = admin_client.post(
        "/catalogo/libros/nuevo/", json.dumps(bueno), content_type="application/json"
    )
    assert r.status_code == 201 and r.json()["titulo"] == "Dune"
    r = admin_client.post(
        "/catalogo/libros/nuevo/", json.dumps(bueno), content_type="application/json"
    )
    assert r.json()["errores"]["isbn"][0]["message"] == "Ya existe un libro con ese ISBN."


def test_formset_rechaza_isbn_repetido():
    filas = [
        {"isbn": "9788497593793", "titulo": "Dune", "autor": "Herbert"},
        {"isbn": "9788497593793", "titulo": "Dune bis", "autor": "Herbert"},
    ]
    formset = FilasFormSet(data=a_datos_formset(filas))
    assert not formset.is_valid()
    assert formset.non_form_errors() == ["ISBN repetido en el archivo: 9788497593793"]
    filas[1]["isbn"] = "97884"
    formset = FilasFormSet(data=a_datos_formset(filas))
    assert not formset.is_valid() and formset.errors[1] == {
        "isbn": ["El ISBN debe tener 13 dígitos."]
    }
```

🔎 Comprobado: los tres tests pasan. El ISBN `9788497593794` del `curl` del enunciado tiene mal el dígito de control a propósito (el bueno acaba en 3); fíjate en el `code` del error, que es lo que usaría Angular para decidir qué mostrar.
</details>

---

## 🎤 Preguntas de entrevista

1. Describe el orden de validación de un *form* de Django.
2. ¿Diferencia entre `clean_<campo>()` y `clean()`?
3. ¿Por qué no usar `fields = "__all__"`?
4. ¿`Model.save()` ejecuta las validaciones del *model*?
5. ¿Para qué sirve `commit=False` y qué tienes que hacer después si hay ManyToMany?
