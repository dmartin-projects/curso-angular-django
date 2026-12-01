# 33 · Serializers

> **Objetivo:** dominar la pieza central de DRF: convertir objetos en JSON (***serialization***) y JSON en datos validados (***deserialization***). `Serializer` y `ModelSerializer`, *fields* y sus opciones, validación en tres niveles, *relations* (*nested*, por id, *slug*), *serializers* distintos para leer y escribir, *nested writes* (escritura anidada), `context`, y cómo evitar que un *serializer* dispare cien *queries*.
>
> **Documentación oficial:** [Serializers](https://www.django-rest-framework.org/api-guide/serializers/) · [Serializer fields](https://www.django-rest-framework.org/api-guide/fields/) · [Serializer relations](https://www.django-rest-framework.org/api-guide/relations/) · [Validators](https://www.django-rest-framework.org/api-guide/validators/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *serializers*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Angular envía un gasto nuevo: `{"fecha": "2026-10-22", "importe": "23.45", "concepto": "  Mercadona ", "usuario": 99}`. Antes de guardarlo tienes que:

1. **Convertir tipos.** En JSON todo son textos y números: la fecha hay que pasarla a `date` y el importe a `Decimal`.
2. **Validar cada dato** y devolver **todos** los errores a la vez, cada uno con su campo, para que Angular los pinte junto al *input* correcto.
3. **Validar combinaciones** ("en efectivo, máximo 1.000 €").
4. **Ignorar lo que el cliente no debe decidir.** Ese `"usuario": 99` es un intento de crear el gasto a nombre de otro (*mass assignment*).

Y en la otra dirección, al **leer**, convertir un objeto de Django en algo que quepa en JSON: el `Decimal` como `"23.45"`, la fecha en ISO 8601, las relaciones como id o como objeto anidado… sin enseñar los campos internos.

Hacerlo a mano en cada *view* son decenas de `if`. **El *serializer* es la pieza de DRF que hace las dos cosas**, declarando los campos una vez. Si vienes de Django, ya lo conoces: es el **`Form` de las APIs** (módulo 05).

### La idea en una imagen: dos direcciones

![Un serializer trabaja en las dos direcciones](img/33-direcciones.svg)

- **Lectura (*serialization*):** `LibroSerializer(libro).data` → un `dict` de tipos simples. Por dentro llama a `to_representation()` de cada *field*.
- **Escritura (*deserialization*):** `LibroSerializer(data=request.data)` → `is_valid()` → `validated_data` (ya con `date`, `Decimal`, objetos relacionados…). Por dentro, `to_internal_value()` y los *validators*.
- **`save()`** llama a `create()` o a `update()` según le pasaras una *instance* o no. `ModelSerializer` los trae hechos.
- **Si algo falla**, `is_valid(raise_exception=True)` lanza un `ValidationError`, y DRF responde **400** con un `dict` de errores por *field*.

Lo que más cuesta al principio es **el orden de la validación**: decide dónde poner cada regla.

![is_valid() por dentro: el orden de la validación](img/33-validacion.svg)

- Los pasos 1-3 se repiten **para cada *field***; los errores se acumulan, así que el cliente los recibe todos a la vez.
- Los pasos 4-5 solo se ejecutan **si todos los *fields* pasaron**: en `validate()` los *fields* que llegan ya tienen su tipo (`importe` es un `Decimal`). Ojo: en un `PATCH` (`partial=True`) solo llegan los que envió el cliente, así que usa `datos.get("importe")` o mira `self.instance` (§6).
- **Normaliza en `to_internal_value()`**, que es lo primero. Si quitaras los guiones del ISBN en `validate_isbn()`, el `UniqueValidator` (paso 2) ya habría comparado el valor con guiones (§6).

| | `Serializer` | `ModelSerializer` |
|---|---|---|
| *Fields* | Los declaras tú, uno a uno | Se generan del *model* (tipos, `max_length`, `unique`, `choices`…) |
| `create()` / `update()` | Los escribes tú (si hacen falta) | Vienen hechos |
| Úsalo para | Entradas que **no son un *model***: "prestar el ejemplar 7", filtros, acciones | CRUD de un *model* |

### Pruébalo: un *serializer* en las dos direcciones

Un `Serializer` a secas (sin *models* ni base de datos) para ver la idea pura.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/33-serializer/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `serializer_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/33-serializer && cd ~/cursos/labs/33-serializer
# crea serializer_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python serializer_lab.py
```

```python
# serializer_lab.py: un serializer en las dos direcciones
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import django
from django.conf import settings

settings.configure(INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "rest_framework"])
django.setup()
from rest_framework import serializers

class GastoSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    importe = serializers.DecimalField(max_digits=10, decimal_places=2)
    concepto = serializers.CharField(max_length=50)       # trim_whitespace=True por defecto

    def validate_importe(self, valor):                     # un field
        if valor <= 0:
            raise serializers.ValidationError("Debe ser positivo.")
        return valor

    def validate(self, datos):                             # varios fields a la vez
        if datos["importe"] > 1000 and "regalo" in datos["concepto"].lower():
            raise serializers.ValidationError("Un regalo de más de 1.000 €, ¿seguro?")
        return datos

# ESCRITURA: JSON (ya parseado) → datos validados y con su tipo
entrada = {"fecha": "2026-10-22", "importe": "23.45", "concepto": "  Mercadona ", "usuario": 99}
s = GastoSerializer(data=entrada)
print("1.", s.is_valid(), dict(s.validated_data))

s = GastoSerializer(data={"fecha": "ayer", "importe": "-5", "concepto": "Cena"})
print("2.", s.is_valid(), json.dumps(s.errors, ensure_ascii=False))

# LECTURA: objeto de Python → dict listo para el renderer
gasto = SimpleNamespace(fecha=date(2026, 10, 22), importe=Decimal("23.45"), concepto="Mercadona")
print("3.", GastoSerializer(gasto).data)
```

```text
1. True {'fecha': datetime.date(2026, 10, 22), 'importe': Decimal('23.45'), 'concepto': 'Mercadona'}
2. False {"fecha": ["Date has wrong format. Use one of these formats instead: YYYY-MM-DD."], "importe": ["Debe ser positivo."]}
3. {'fecha': '2026-10-22', 'importe': '23.45', 'concepto': 'Mercadona'}
```

Lo que tienes que ver:

- **En 1, `validated_data` ya tiene tipos de Python** (`date`, `Decimal`), el concepto sin espacios y **ni rastro de `usuario`**: un *field* que no está declarado no entra. Por eso se dice que el *serializer* es tu lista blanca (*allowlist*).
- **En 2 salen los dos errores a la vez**, cada uno en su *field*: es el JSON que recibirá Angular con el 400. `validate()` no se ha ejecutado, porque había *fields* inválidos.
- **En 3, el `Decimal` sale como cadena `"23.45"`**: lo hace el `DecimalField` (`COERCE_DECIMAL_TO_STRING`), no el *renderer*. Así JavaScript no pierde precisión.
- Juega con ello: cambia la entrada de 1 a `"importe": "1500", "concepto": "Regalo de boda"`. Verás `{"non_field_errors": ["Un regalo de más de 1.000 €, ¿seguro?"]}`: un error de `validate()` que no es de ningún *field* concreto.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `fields = [...]` explícito | Decides qué sale y qué entra | Con `"__all__"`, un campo nuevo como `notas_internas` aparece solo en la API (y se puede escribir) |
| `read_only` / `write_only` | Hay datos que solo se leen (`id`, `creado`) o solo se escriben (`password`, `autores_ids`) | El cliente puede cambiar un `id`, o la API devuelve la contraseña |
| `validate_<field>()` | Una regla de un solo dato | La regla acaba en la *view* o en el *model*, y el error no sale en su *field* |
| `validate()` | Reglas entre varios *fields* | Validaciones repartidas, sin un sitio claro |
| `queryset=` de un *related field* | Limita a qué objetos se puede apuntar (*security*) | El usuario asigna su gasto a la categoría de otro hogar |
| `context` (`request`, `hogar`) | El *serializer* sabe quién pide | No puedes filtrar ese `queryset` ni construir URLs absolutas |
| `select_related` / `prefetch_related` en la *view* | Las relaciones que pinta el *serializer* llegan en pocas *queries* | *N+1 queries*: 1 *query* para la lista + 1 por cada fila |
| *Serializer* de entrada ≠ de salida | La entrada es lo que el cliente decide; la salida, lo que le enseñas | Un *serializer* que acepta campos que el *service* ignora (o al revés) |

### Dónde lo verás

- **En la biblioteca de prácticas**, `catalogo/api/serializers.py` tiene `LibroListaSerializer` (pocos *fields*, para la lista) y `LibroSerializer` (objeto para leer, ids para escribir), y `catalogo/api/fields.py`, el `ISBNSerializerField` que normaliza en `to_internal_value()`. En `prestamos/api/serializers.py`, la pareja entrada/salida `PrestarSerializer` / `PrestamoSerializer`.
- **En Gastos**, `finanzas/api/serializers.py` (módulo 73): `MovimientoSerializer` con `validate_importe` y `validate_fecha`, y el `DelHogarMixin`, que usa el `context` para limitar `cuenta` y `categoria` al hogar de la URL. Es el aviso 🔐 del §5 hecho código.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En <code>validate()</code> haces <code>datos["importe"] * 2</code>. Si el importe venía como <code>"abc"</code>, ¿explota?</summary>

No: `validate()` ni se ejecuta. El `DecimalField` falla en el paso 1, el error va a `errors["importe"]` y los pasos 4-5 se saltan. Por eso en `validate()` los datos ya están limpios y con su tipo.
</details>

<details>
<summary>2. Un <code>MovimientoSerializer</code> tiene <code>categoria = PrimaryKeyRelatedField(queryset=Categoria.objects.all())</code>. ¿Qué problema hay?</summary>

Cualquier usuario puede enviar el id de una categoría **de otro hogar**, y se acepta. El `queryset` define a qué se puede apuntar: hay que filtrarlo por el hogar del usuario (con el `context`, §9).
</details>

<details>
<summary>3. Quieres aceptar el ISBN con y sin guiones, y que siga siendo único. ¿Dónde quitas los guiones?</summary>

En `to_internal_value()` de un *field* propio, porque es lo primero que se ejecuta. Si lo hicieras en `validate_isbn()`, el `max_length=13` y el `UniqueValidator` ya habrían visto el valor con guiones (§6).
</details>

<details>
<summary>4. "Prestar un ejemplar" tiene reglas de negocio (¿está disponible?, bloquearlo, fijar el plazo, enviar el email). ¿Las pones en <code>serializer.create()</code>?</summary>

No. El *serializer* valida la **forma** de la entrada (`ejemplar_id` es un entero positivo) y la *view* llama al *service* `prestar()`, donde viven las reglas. Así funcionan igual desde la API, el admin o una *task*.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: las dos direcciones en código (§1), `Serializer` y `ModelSerializer` (§2-3), *fields* calculados y `source` (§4), las relaciones (§5), la validación y el caso del ISBN (§6), `save()`, `create()` y `update()` (§7), la escritura anidada (§8), el `context` (§9), un *serializer* por acción (§10), los *hooks* `to_representation`/`to_internal_value` (§11) y el *performance* (§12).

---

## 1. Qué hace un *serializer*

Un *serializer* es el **`Form` de Django de las APIs** (módulo 05): declara *fields*, valida y convierte. Funciona en dos direcciones:

```
Lectura:   instancia ──serializer(instance).data──▶ dict ──renderer──▶ JSON
Escritura: JSON ──parser──▶ dict ──serializer(data=...).is_valid()──▶ validated_data ──save()──▶ instancia
```

```python
s = LibroSerializer(libro)
s.data                                # {"id": 1, "titulo": "Dune", ...}

s = LibroSerializer(libros, many=True)
s.data                                # [{...}, {...}]

s = LibroSerializer(data=request.data)
s.is_valid(raise_exception=True)      # lanza ValidationError → 400 con los errores
s.validated_data                      # datos limpios y convertidos (str → date, Decimal…)
libro = s.save()                      # llama a create()

s = LibroSerializer(libro, data=request.data, partial=True)   # PATCH
s.is_valid(raise_exception=True)
s.save()                              # llama a update()
```

## 2. `Serializer` explícito

Útil para entradas que **no son un *model*** (un *form* de búsqueda, una acción de negocio):

```python
from rest_framework import serializers


class PrestarSerializer(serializers.Serializer):
    ejemplar_id = serializers.IntegerField(min_value=1)
    # nada más: el socio es quien llama y el plazo lo fija el servicio (no el cliente)
```

```python
# en la vista
entrada = PrestarSerializer(data=request.data)
entrada.is_valid(raise_exception=True)
prestamo = prestar(entrada.validated_data["ejemplar_id"], socio=request.user)
return Response(PrestamoSerializer(prestamo).data, status=201)
```

Si el *form* tuviera más opciones (unos días de plazo a elegir, una nota), irían aquí **y** como parámetros del *service*. Un *serializer* de entrada que acepta *fields* que el *service* ignora engaña al cliente.

***Pattern* muy útil:** un *serializer* para la **entrada** (*input*) y otro para la **salida** (*output*). La entrada es lo que el cliente puede enviar; la salida, lo que le enseñas.

## 3. `ModelSerializer`

Genera los *fields* y validaciones a partir del *model* (tipos, `max_length`, `unique`, `choices`, `null/blank`…):

```python
# catalogo/api/serializers.py
from rest_framework import serializers

from catalogo.models import Autor, Ejemplar, Genero, Libro


class AutorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Autor
        fields = ["id", "nombre", "apellidos", "slug", "nacimiento"]
        read_only_fields = ["slug"]
```

- **Siempre `fields` explícito**, nunca `fields = "__all__"`: si mañana añades `notas_internas` al *model*, no quieres que aparezca sola en la API (ni que sea escribible).
- `read_only_fields = [...]` marca *fields* como solo lectura sin redeclararlos. `extra_kwargs` hace lo mismo con cualquier opción: `extra_kwargs = {"password": {"write_only": True, "min_length": 8}}`.
- `print(repr(AutorSerializer()))` muestra los *fields* generados: muy útil para entender qué ha deducido.

### *Fields* habituales y sus opciones

```python
serializers.CharField(max_length=200, allow_blank=False, trim_whitespace=True)
serializers.EmailField()
serializers.IntegerField(min_value=0)
serializers.DecimalField(max_digits=10, decimal_places=2)          # sale como "23.45"
serializers.DateField() / DateTimeField()                          # ISO 8601
serializers.ChoiceField(choices=Prestamo.Estado.choices)
serializers.BooleanField()
serializers.ListField(child=serializers.IntegerField(), max_length=50)
serializers.DictField() / JSONField()
serializers.FileField() / ImageField()                             # módulo 38
serializers.UUIDField()
serializers.HiddenField(default=serializers.CurrentUserDefault())  # no viene del cliente: lo pone el servidor
```

Opciones comunes: `read_only`, `write_only`, `required`, `default`, `allow_null`, `source`, `validators`, `help_text` (aparece en la documentación OpenAPI). Las cuatro que más se confunden responden a preguntas distintas:

| Opción | Qué permite | JSON de ejemplo | `ModelSerializer` la deduce de… |
|---|---|---|---|
| `required=False` | Que la clave no venga | `{}` | `blank=True`, `null=True` o un `default` en el *model* |
| `allow_null=True` | Que venga `null` | `{"nacimiento": null}` | `null=True` |
| `allow_blank=True` | Que venga `""` (solo en `CharField`) | `{"sinopsis": ""}` | `blank=True` |
| `default=x` | Un valor si no viene (implica `required=False`) | `{}` | — |

## 4. *Fields* calculados y `source`

```python
class LibroListaSerializer(BaseSerializer):          # BaseSerializer: sección 6 (ISBN)
    autores = serializers.StringRelatedField(many=True)                    # usa __str__
    generos = serializers.SlugRelatedField(many=True, read_only=True, slug_field="nombre")   # ["Ciencia ficción", …]
    ejemplares_disponibles = serializers.IntegerField(read_only=True)      # viene de un annotate()
    portada_url = serializers.SerializerMethodField()

    class Meta:
        model = Libro
        fields = ["id", "titulo", "isbn", "publicado", "autores",
                  "generos", "ejemplares_disponibles", "portada_url"]

    def get_portada_url(self, libro) -> str | None:                       # el tipo de retorno lo usa el esquema OpenAPI
        if not libro.portada:
            return None
        request = self.context.get("request")          # el context, en §9; sin request (un test), URL relativa
        return request.build_absolute_uri(libro.portada.url) if request else libro.portada.url


class PrestamoSerializer(serializers.ModelSerializer):
    ejemplar = serializers.CharField(source="ejemplar.codigo", read_only=True)   # sigue relaciones con puntos
    ...
```

`BaseSerializer` es un `ModelSerializer` con un ajuste para el ISBN (§6); de momento, léelo como `ModelSerializer`. `portada_url` es un ejemplo: la biblioteca no lo lleva.

- `source="..."` lee de otro atributo, *property* o método, con puntos para seguir relaciones: `PrestamoSerializer` saca `"ejemplar": "BIB-0001"` de `prestamo.ejemplar.codigo`.
- `SerializerMethodField` llama a `get_<campo>` y es ***read-only*** (solo lectura).
- `ejemplares_disponibles` sale de un `annotate()` en el `queryset` de la *view* (módulo 34): así se calcula **en la *query***, no con una *query* por libro.

> ⚠️ **Los *serializers* son la principal fuente de *N+1 queries* en DRF.** `StringRelatedField(many=True)`, `source="generos.first..."` y cualquier `SerializerMethodField` que consulte se ejecutan **por cada objeto**. Cada relación que el *serializer* toca debe estar en `select_related`/`prefetch_related`/`annotate` del `queryset` (módulo 39). Una trampa típica: si en vez de la lista de géneros quisieras solo el primero con `source="generos.first.nombre"`, `generos.first` haría una *query* por libro **aunque** hayas hecho `prefetch_related("generos")`, porque `first()` sobre un *model* sin `ordering` ordena por `pk` y lanza una *query* nueva (🔎 comprobado: 5 libros → 3 *queries* + 5). Usa `generos.all` y elige en Python, o anota el valor.

## 5. Relaciones (*relations*)

Cómo representar `Ejemplar.libro` (FK) o `Libro.autores` (M2M):

```python
# 1. Por clave primaria (por defecto en ModelSerializer): "libro": 7
libro = serializers.PrimaryKeyRelatedField(queryset=Libro.objects.all())

# 2. Por un campo único legible: "autores": ["frank-herbert", "brian-herbert"]
autores = serializers.SlugRelatedField(slug_field="slug", many=True, queryset=Autor.objects.all())

# 3. Anidado (solo lectura): "libro": {"id": 7, "titulo": "Dune", ...}
libro = LibroMiniSerializer(read_only=True)

# 4. Texto (solo lectura): "libro": "Dune"
libro = serializers.StringRelatedField()
```

### El patrón "id para escribir, objeto para leer"

Angular quiere **leer** el autor completo pero **enviar** solo ids. Con dos *fields*:

```python
class LibroSerializer(BaseSerializer):
    autores = AutorSerializer(many=True, read_only=True)
    autores_ids = serializers.PrimaryKeyRelatedField(
        source="autores", queryset=Autor.objects.all(), many=True, write_only=True,
    )
    generos = serializers.PrimaryKeyRelatedField(queryset=Genero.objects.all(), many=True, required=False)

    class Meta:
        model = Libro
        fields = ["id", "titulo", "isbn", "publicado", "paginas", "sinopsis",
                  "autores", "autores_ids", "generos"]
```

```json
// POST /api/v1/libros/
{"titulo": "Dune", "isbn": "978-0-441-17271-9", "autores_ids": [1], "generos": [2, 5]}
// respuesta
{"id": 9, "titulo": "Dune", "isbn": "9780441172719", "autores": [{"id": 1, "nombre": "Frank Herbert", ...}], "generos": [2, 5]}
```

`source="autores"` hace dos cosas. Al leer, el *field* saca el valor de `libro.autores`. Al escribir, deja el valor en `validated_data["autores"]` (no en `"autores_ids"`), y ya como objetos `Autor`, no como ids. El nombre del *field* (`autores_ids`) es el del JSON, el de `errors` y el de `validate_autores_ids`.

> 🔐 **El `queryset=` de un *related field* es un control de *security*.** Define qué ids se pueden enviar. En la app de gastos, si la categoría se elige por id, el `queryset` debe limitarse a las categorías **del hogar del usuario**; si no, podría asignar categorías ajenas. Lo limitamos en `__init__` usando el `context` (sección 9).

> ⚠️ `ModelSerializer` no escribe M2M con *model* intermedio (`through`), como `Libro.autores` con `Autoria`. Para eso, `create`/`update` propios (sección 7).

## 6. Validación en tres niveles

> Los ejemplos con `Gasto` de las secciones 6, 8 y 9 son ilustrativos, un adelanto del proyecto final (donde el *model* se llama `Movimiento`): no los escribas en la biblioteca. Lo que sí va a la biblioteca lleva la ruta del archivo en la primera línea del bloque.

```python
from django.utils import timezone


class GastoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Gasto
        fields = ["id", "fecha", "importe", "concepto", "categoria", "metodo_pago", "notas"]

    # paso 3. Por campo: validate_<campo>(valor) → valor (o ValidationError)
    def validate_importe(self, valor):
        if valor <= 0:
            raise serializers.ValidationError("El importe debe ser positivo.")
        return valor

    def validate_fecha(self, valor):
        if valor > timezone.localdate():
            raise serializers.ValidationError("La fecha no puede ser futura.")
        return valor

    # paso 5. Del objeto completo (varios campos a la vez)
    def validate(self, datos):
        if datos.get("metodo_pago") == "efectivo" and datos.get("importe", 0) > 1000:
            raise serializers.ValidationError({"importe": "En efectivo, máximo 1.000 €."})
        return datos
```

`datos.get(...)` y no `datos[...]`: en un `PATCH` solo están los *fields* enviados, y `datos["importe"]` sería un `KeyError` (un 500). Para comparar con el valor guardado, `getattr(self.instance, "importe", None)`, como hace el §8.

```python
# pasos 2 y 4. Validadores reutilizables (funciones o clases): del field y de Meta
from catalogo.validators import validar_isbn13           # módulo 05

isbn = serializers.CharField(validators=[validar_isbn13])

class Meta:
    validators = [
        serializers.UniqueTogetherValidator(queryset=Autoria.objects.all(), fields=["libro", "autor"]),
    ]
```

Se ejecutan en cinco pasos, los del diagrama del §0:

| Paso | Dónde lo escribes | Qué ve | Dónde sale el error |
|---|---|---|---|
| 1 | `to_internal_value()` del *field* (el tipo) | El valor crudo | `errors["campo"]` |
| 2 | `validators=[...]` del *field* (incluye `max_length` y `UniqueValidator`) | El valor convertido | `errors["campo"]` |
| 3 | `validate_<campo>()` | El valor convertido | `errors["campo"]` |
| 4 | `Meta.validators` | Todos los *fields* | `non_field_errors` |
| 5 | `validate()` | Todos los *fields* | `non_field_errors` (o el *field* que indiques con un `dict`) |

Si un *field* falla, ni los *validators* de `Meta` ni `validate()` se ejecutan; si falla un *validator* de `Meta`, tampoco `validate()` (🔎 comprobado con DRF 3.18).

- Los *validators* de Django (`django.core.validators` y los tuyos que lanzan `django.core.exceptions.ValidationError`) funcionan en *serializers*.
- `ModelSerializer` genera `UniqueValidator`/`UniqueTogetherValidator` desde `unique=True`, `unique_together` y `UniqueConstraint` (usando su `violation_error_message` desde DRF 3.17).
- ⚠️ **Los `CheckConstraint` y el `clean()` del *model* NO se ejecutan** en un *serializer*. Si una regla es importante, ponla en la BD (*constraint*) **y** en el *serializer* (para dar un error 400 bonito en vez de un `IntegrityError` 500), o en el *service*.

### Normalizar antes de validar: el caso del ISBN

> 🔎 **Comprobado:** con el `ISBNField` del módulo 06 (`max_length=13`, guarda sin guiones), `ModelSerializer` genera un `CharField(max_length=13)` y **rechaza** `"978-0-441-17271-9"` con "Ensure this field has no more than 13 characters": la validación del *serializer* ocurre **antes** de que el *field* del *model* normalice. Y si lo arreglas subiendo `max_length` y quitando guiones en `validate_isbn`, el `UniqueValidator` (que se ejecuta antes que `validate_isbn`) compara el valor **con guiones** y deja pasar un duplicado, que acaba en `IntegrityError` (500).

La solución correcta es normalizar en `to_internal_value`, que se ejecuta **antes** que todos los *validators*, y registrar el *field* para que `ModelSerializer` lo use solo. `ModelSerializer` decide qué *field* de *serializer* corresponde a cada *field* del *model* con el diccionario `serializer_field_mapping` (`models.CharField → serializers.CharField`, `models.DateField → serializers.DateField`…). Le añadimos una entrada, `ISBNField → ISBNSerializerField`; el `**` copia antes las de DRF, y sin él perderías todas las demás:

```python
# catalogo/api/fields.py
from rest_framework import serializers


class ISBNSerializerField(serializers.CharField):
    def to_internal_value(self, data):
        valor = super().to_internal_value(data)
        return valor.replace("-", "").replace(" ", "")
```

```python
# catalogo/api/serializers.py
from catalogo.fields import ISBNField
from .fields import ISBNSerializerField

class BaseSerializer(serializers.ModelSerializer):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        ISBNField: ISBNSerializerField,
    }
```

Los *serializers* de libros heredan de `BaseSerializer` y ya aceptan el ISBN con o sin guiones, validan longitud y unicidad sobre el valor normalizado.

Formato de errores (400):

```json
{
  "importe": ["El importe debe ser positivo."],
  "fecha": ["La fecha no puede ser futura."],
  "non_field_errors": ["..."]
}
```

Angular puede mostrar cada error junto a su *field* (módulo 53).

## 7. `save()`, `create()` y `update()`

`ModelSerializer` implementa `create()` y `update()` por ti. Puedes pasar datos extra que **no vienen del cliente**:

```python
serializer.save(usuario=request.user, hogar=hogar)        # se añaden a validated_data
```

Sobrescríbelos cuando crear implica más que un `objects.create`:

```python
class LibroSerializer(BaseSerializer):
    ...
    def create(self, validated_data):
        autores = validated_data.pop("autores", [])    # la clave es el source, no "autores_ids"
        generos = validated_data.pop("generos", [])
        libro = Libro.objects.create(**validated_data)
        for orden, autor in enumerate(autores):
            Autoria.objects.create(libro=libro, autor=autor, orden=orden)
        libro.generos.set(generos)
        actualizar_busqueda(libro.pk)    # módulo 15: crear Autoria a mano no emite m2m_changed
        return libro

    def update(self, libro, validated_data):
        autores = validated_data.pop("autores", None)
        generos = validated_data.pop("generos", None)
        for campo, valor in validated_data.items():
            setattr(libro, campo, valor)
        libro.save()
        if autores is not None:                       # PATCH sin autores: no tocarlos
            libro.autoria_set.all().delete()
            Autoria.objects.bulk_create(Autoria(libro=libro, autor=a, orden=i) for i, a in enumerate(autores))
            actualizar_busqueda(libro.pk)
        if generos is not None:
            libro.generos.set(generos)
        return libro
```

> **¿Lógica en el *serializer* o en un *service*?** Para CRUD "de datos" (crear un libro con sus autores), `create`/`update` del *serializer* está bien. Cuando la operación tiene **reglas de negocio** (*business rules*: prestar, devolver, procesar un ticket, importar un extracto), el *serializer* **solo valida la entrada** y la *view* llama al ***service***. Así la regla no depende de DRF.

## 8. Escritura anidada (*nested writes*)

Crear un objeto **con sus hijos** en una sola *request* (un gasto con sus líneas, un ticket con sus productos):

```python
class LineaGastoSerializer(serializers.ModelSerializer):
    class Meta:
        model = LineaGasto
        fields = ["id", "descripcion", "cantidad", "precio_unitario"]


class GastoConLineasSerializer(serializers.ModelSerializer):
    lineas = LineaGastoSerializer(many=True)

    class Meta:
        model = Gasto
        fields = ["id", "fecha", "comercio", "importe", "lineas"]

    def validate(self, datos):
        lineas = datos.get("lineas")
        if lineas is None:  # PATCH sin lineas (partial=True): no se tocan, nada que cuadrar
            return datos
        importe = datos.get("importe", getattr(self.instance, "importe", None))  # o el guardado
        total = sum(linea["cantidad"] * linea["precio_unitario"] for linea in lineas)
        if abs(total - importe) > Decimal("0.05"):
            raise serializers.ValidationError("La suma de las líneas no coincide con el importe.")
        return datos

    @transaction.atomic
    def create(self, validated_data):
        lineas = validated_data.pop("lineas")
        gasto = Gasto.objects.create(**validated_data)
        LineaGasto.objects.bulk_create(LineaGasto(gasto=gasto, **linea) for linea in lineas)
        return gasto
```

Para **actualizar** listas *nested* (añadir, modificar y borrar hijos a la vez) la lógica crece mucho. Suele ser más sencillo exponer los hijos como su propio *resource* (`/gastos/7/lineas/`) o reemplazar la lista entera.

> 📝 Desde DRF 3.18, los errores de un *serializer* con `many=True` se devuelven como **diccionario indexado por posición** (`{"1": {"precio_unitario": [...]}}`) en lugar de una lista con huecos vacíos. Angular lo usa para marcar la línea concreta.

## 9. `context`: el *serializer* sabe quién pide

Las *generic views* pasan `context={"request": request, "view": self, "format": ...}`. Úsalo para:

```python
class GastoSerializer(serializers.ModelSerializer):
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            # 🔐 solo las categorías de los hogares del usuario
            self.fields["categoria"].queryset = Categoria.objects.filter(hogar__miembros=request.user)
```

- URLs absolutas (`build_absolute_uri`).
- *Fields* que dependen del usuario (`es_mio`, `puede_editar`).
- Mostrar *fields* solo a ciertos roles (quitar `self.fields["coste"]` si no es bibliotecario).

En llamadas manuales, pásalo tú: `LibroSerializer(libro, context={"request": request})`.

## 10. *Serializers* distintos por *action*

Un listado necesita pocos *fields* (rápido, poco JSON); el detalle, todos; la escritura, otros. En una *view*:

```python
def get_serializer_class(self):
    if self.action == "list":
        return LibroListaSerializer
    if self.action in ("create", "update", "partial_update"):
        return LibroEscrituraSerializer
    return LibroDetalleSerializer
```

`self.action` es el nombre de la operación en un *ViewSet* (`"list"`, `"create"`…; módulo 34). Los nombres son de ejemplo: la biblioteca usa `LibroListaSerializer` para el listado y `LibroSerializer` para el resto. Usa *inheritance* (herencia) para no repetir `Meta`:

```python
class LibroDetalleSerializer(LibroListaSerializer):
    class Meta(LibroListaSerializer.Meta):
        fields = [*LibroListaSerializer.Meta.fields, "sinopsis"]
```

## 11. `to_representation` y `to_internal_value`

Los dos *hooks* de más bajo nivel:

```python
class ImporteConMonedaField(serializers.Field):
    """Lee {"cantidad": "12.50", "moneda": "EUR"} y lo guarda como Decimal en EUR."""

    def to_representation(self, valor):
        return {"cantidad": str(valor), "moneda": "EUR"}

    def to_internal_value(self, datos):
        try:
            if datos["moneda"] != "EUR":
                raise serializers.ValidationError("Solo se admiten euros.")
            return Decimal(datos["cantidad"])
        except (KeyError, TypeError, InvalidOperation):
            raise serializers.ValidationError("Formato: {cantidad, moneda}.")
```

O, a nivel de *serializer*, sobrescribir (*override*) `to_representation(self, instancia)` para retocar la salida completa (por ejemplo, ocultar `null`s). Úsalo con moderación: el *schema* OpenAPI no "ve" esos cambios.

## 11b. Escrituras en bloque: `many=True` y `ListSerializer`

> ⏭️ Esta sección usa el `AutorViewSet` y `@action` del módulo 34 y las *domain exceptions* del 38. Léela ahora por la idea (`ListSerializer`, `list_serializer_class`, `bulk_create`) y escribe el código al terminar el 34.

Dar de alta 40 autores de una importación con 40 `POST` son 40 *requests*, 40 *transactions* y 40 `INSERT`. Mejor un `POST /api/v1/autores/en-bloque/` con la lista entera. `AutorSerializer(data=[...], many=True)` ya sabe validarla: DRF crea por debajo un **`ListSerializer`** que pasa cada elemento por `AutorSerializer`. Lo que DRF no trae es cómo **guardarla**: `ListSerializer.create()` llama a `create()` de cada hijo, un `INSERT` por autor. Para cambiarlo, tu propio `ListSerializer`:

```python
# catalogo/api/serializers.py
class AutoresEnBloqueSerializer(serializers.ListSerializer):
    """AutorSerializer(data=[...], many=True) crea esta lista. Cada autor lo valida AutorSerializer,
    como siempre; aquí va lo que solo se ve mirando la lista entera: nombres repetidos, entre ellos o
    con los que ya existen. Con una query para todos, no una por autor."""

    def to_internal_value(self, data):
        autores = super().to_internal_value(data)  # aquí ya saltan los errores de cada autor
        slugs = [slugify(a["nombre"]) for a in autores]
        existentes = set(Autor.objects.filter(slug__in=slugs).values_list("slug", flat=True))
        errores, vistos = {}, set()
        for posicion, slug in enumerate(slugs):
            if slug in existentes or slug in vistos:
                errores[posicion] = {"nombre": [_("Ya hay un autor con este nombre.")]}
            vistos.add(slug)
        if errores:  # indexados por posición, la misma forma que los de cada autor (DRF 3.18)
            raise serializers.ValidationError(errores)
        return autores

    def create(self, validated_data):
        return services.crear_autores(validated_data)


class AutorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Autor
        fields = ["id", "nombre", "apellidos", "slug", "nacimiento"]
        read_only_fields = ["slug"]
        list_serializer_class = AutoresEnBloqueSerializer  # con many=True
```

```python
# catalogo/services.py
def crear_autores(datos: list[dict]) -> list[Autor]:
    autores = [Autor(**d, slug=slugify(d["nombre"])) for d in datos]
    try:
        with transaction.atomic(), una_invalidacion():
            return Autor.objects.bulk_create(autores)
    except IntegrityError:  # el serializer ya miró los slugs; esto es otra petición a la vez
        raise AutorRepetido() from None  # ErrorDeDominio → 409 "autor_repetido" (módulo 38)
```

```python
# catalogo/api/views.py, en AutorViewSet
@extend_schema(request=AutorSerializer(many=True), responses={201: AutorSerializer(many=True)})
@action(detail=False, methods=["post"], url_path="en-bloque")
def en_bloque(self, request, **kwargs):
    serializer = self.get_serializer(data=request.data, many=True, allow_empty=False, max_length=100)
    serializer.is_valid(raise_exception=True)  # vacía, más de 100 o algún autor mal: 400
    autores = serializer.save()  # → AutoresEnBloqueSerializer.create: una INSERT
    return Response(self.get_serializer(autores, many=True).data, status=201)
```

- **`list_serializer_class`** en el `Meta` del hijo: `many=True` usa tu clase en vez de `ListSerializer`. `get_serializer(..., many=True)` le pasa `allow_empty`, `min_length` y `max_length`: **limita siempre** el tamaño, o un cliente te manda 100.000 filas en un *body*.
- **Errores en su posición.** Los de cada hijo DRF 3.18 los devuelve indexados por posición (`{"1": {"nombre": [...]}}`, §8); los de la lista entera, igual, para que el cliente sepa cuál falla. El *exception handler* del módulo 38 los aplana a `"1.nombre"`. Fíjate en que se lanzan desde `to_internal_value`: un `ValidationError` en `validate()` de un `ListSerializer` acaba en `non_field_errors`, sin posición.
- **Todos o ninguno.** O se crean los 40 o ninguno: el cliente no tiene que averiguar cuáles entraron. Si quisieras lo contrario (crear los buenos y devolver los errores de los malos), sería otro contrato, con `207 Multi-Status` o una respuesta con dos listas; casi nunca compensa.
- **`bulk_create` se salta `save()` y las *signals*.** Por eso el *slug* se calcula en el *service* (en un alta normal lo pone `perform_create` del `AutorViewSet`, módulo 34) y `una_invalidacion()` (módulo 23) sube la versión de la caché del catálogo una vez, al confirmar. Si tu modelo hace algo importante en `save()` o en un `post_save`, `bulk_create` no lo hará.
- **La *constraint* `unique` es la última palabra.** Entre la *query* de los *slugs* y el `INSERT`, otra *request* puede crear el mismo autor: el `IntegrityError` se convierte en un 409 con un mensaje que dice qué hacer, no en un 500.
- **Actualizar en bloque** (`PATCH` de una lista) es más delicado: cada elemento necesita su `instance`. La documentación de DRF lo resuelve sobrescribiendo `ListSerializer.update()` y emparejando por `id`; con `bulk_update(objetos, ["campo"])` para un solo `UPDATE`. En Gastos, la recategorización en bloque del módulo 73 es más simple: `RecategorizarSerializer` con la lista de ids (`ListField(..., max_length=1000)`) y la categoría nueva, y un `update()` del *queryset*.

Los tests están en `catalogo/tests/test_autores_en_bloque.py`, y uno cuenta las *queries*: cinco, sean 2 autores o 100 (el permiso, los *slugs* que ya existen, el `INSERT` y su `SAVEPOINT`).

## 12. *Performance* de los *serializers*

- Cada *field* cuesta: los listados con miles de filas y *nested serializers* son lentos. **Pagina siempre** (*pagination*, módulo 37).
- Para listados enormes y *read-only* (exportaciones, gráficos): `queryset.values(...)` y devolver el `dict` directamente, sin *serializer*.
- Evita `SerializerMethodField` que consulten; precalcula con `annotate`.

---

## ❌ Errores típicos

- `fields = "__all__"`.
- `queryset=Modelo.objects.all()` en *related fields* de datos privados (el usuario puede referenciar objetos ajenos).
- N+1 por relaciones o `SerializerMethodField` sin precargar.
- *Business logic* en `create()` que debería estar en un *service*.
- Creer que `clean()` o los `CheckConstraint` del *model* se validan en el *serializer*.
- Decimales con `FloatField`.
- Olvidar `partial=True` en PATCH (exige todos los *fields* obligatorios).
- `serializer.data` antes de `is_valid()` (error).

---

## 🏋️ Ejercicio

1. Crea `AutorSerializer`, `GeneroSerializer`, `LibroListaSerializer` (pocos *fields* + `ejemplares_disponibles` anotado) y `LibroSerializer` con el patrón "objeto para leer, ids para escribir".
2. Implementa `create`/`update` para escribir `autores` a través de `Autoria` con su orden.
3. Valida el ISBN con el *validator* del módulo 05 y que `publicado` no sea futura.
4. Crea `PrestarSerializer` (entrada) y `PrestamoSerializer` (salida con el libro *nested*) y úsalos en un `POST /api/v1/prestamos/` que llame al *service* `prestar()`.
5. Escribe un test que demuestre que no se puede crear un libro con un `autores_ids` inexistente (400 con el error en el *field*).

<details>
<summary>Solución</summary>

**1. Serializers del catálogo.** `catalogo/api/fields.py` es el `ISBNSerializerField` del §6. El listado necesita una anotación nueva en el `LibroQuerySet` (módulo 08):

```python
# catalogo/models.py, en LibroQuerySet
    def con_disponibles(self):
        """ejemplares_disponibles en la misma consulta (para LibroListaSerializer, módulo 33)."""
        return self.annotate(
            ejemplares_disponibles=Count(
                "ejemplares", filter=Q(ejemplares__estado="disponible"), distinct=True
            )
        )
```

```python
# catalogo/api/serializers.py
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from catalogo.busqueda import actualizar_busqueda
from catalogo.fields import ISBNField
from catalogo.models import Autor, Autoria, Genero, Libro

from .fields import ISBNSerializerField


class BaseSerializer(serializers.ModelSerializer):
    """Normaliza el ISBN ANTES de validar longitud y unicidad (ver §6)."""

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        ISBNField: ISBNSerializerField,
    }


class AutorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Autor
        fields = ["id", "nombre", "apellidos", "slug", "nacimiento"]
        read_only_fields = ["slug"]


class GeneroSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genero
        fields = ["id", "nombre", "padre"]


class LibroListaSerializer(BaseSerializer):
    """Pocos campos para listados. Espera Libro.objects.para_listado().con_disponibles()."""

    autores = serializers.StringRelatedField(many=True)
    generos = serializers.SlugRelatedField(many=True, read_only=True, slug_field="nombre")
    ejemplares_disponibles = serializers.IntegerField(read_only=True)  # de un annotate()

    class Meta:
        model = Libro
        fields = [
            "id",
            "titulo",
            "isbn",
            "publicado",
            "autores",
            "generos",
            "ejemplares_disponibles",
        ]


class LibroSerializer(BaseSerializer):
    """Objeto para leer (autores), ids para escribir (autores_ids)."""

    autores = AutorSerializer(many=True, read_only=True)
    autores_ids = serializers.PrimaryKeyRelatedField(
        source="autores", queryset=Autor.objects.all(), many=True, write_only=True
    )
    generos = serializers.PrimaryKeyRelatedField(
        queryset=Genero.objects.all(), many=True, required=False
    )

    class Meta:
        model = Libro
        fields = [
            "id",
            "titulo",
            "isbn",
            "publicado",
            "paginas",
            "sinopsis",
            "autores",
            "autores_ids",
            "generos",
        ]

    def validate_publicado(self, valor):
        if valor and valor > timezone.localdate():
            raise serializers.ValidationError(_("La fecha de publicación no puede ser futura."))
        return valor

    def validate_autores_ids(self, autores):
        if not autores:
            raise serializers.ValidationError(_("Indica al menos un autor."))
        if len(set(autores)) != len(autores):
            raise serializers.ValidationError(_("Hay autores repetidos."))
        return autores

    @transaction.atomic
    def create(self, validated_data):
        autores = validated_data.pop("autores", [])
        generos = validated_data.pop("generos", [])
        libro = Libro.objects.create(**validated_data)
        Autoria.objects.bulk_create(
            Autoria(libro=libro, autor=autor, orden=orden) for orden, autor in enumerate(autores)
        )
        libro.generos.set(generos)
        # bulk_create no emite m2m_changed: el vector de búsqueda (módulo 15) no se enteraría
        actualizar_busqueda(libro.pk)
        return libro

    @transaction.atomic
    def update(self, libro, validated_data):
        autores = validated_data.pop("autores", None)
        generos = validated_data.pop("generos", None)
        for campo, valor in validated_data.items():
            setattr(libro, campo, valor)
        libro.save()
        if autores is not None:  # PATCH sin autores: no tocarlos
            libro.autoria_set.all().delete()
            Autoria.objects.bulk_create(
                Autoria(libro=libro, autor=a, orden=i) for i, a in enumerate(autores)
            )
            actualizar_busqueda(libro.pk)
        if generos is not None:
            libro.generos.set(generos)
        return libro
```

**2. Autorías con orden.** `create`/`update` del *serializer*, con `bulk_create` (una *query* para todos los autores).

> 🔎 **Comprobado:** crear filas de `Autoria` directamente (con `create` o `bulk_create`) **no** emite `m2m_changed`, así que la *signal* del módulo 15 no recalcula el vector de búsqueda y el libro no aparecería buscando por su autor. Por eso `create` y `update` llaman a `actualizar_busqueda(libro.pk)`. El test lo comprueba buscando en `busqueda` (no con `buscar()`, que usa `icontains` y pasaría igualmente).

**3. Validación.** El ISBN se valida solo: el `ISBNField` del módulo 06 lleva `validar_isbn13` y `ModelSerializer` copia los *validators* del *field* del *model*. `validate_publicado` impide fechas futuras. `validate_autores_ids` exige al menos uno, y sin repetir (la restricción `autoria_unica` daría un 500). Los mensajes propios van con `_()` (`gettext`, módulo 28), como los de DRF: la API los devuelve en el idioma del `Accept-Language`, y sus traducciones están en `locale/en/LC_MESSAGES/django.po` (`makemessages` + `compilemessages`).

**4. Prestar por la API:**

```python
# prestamos/api/serializers.py
from rest_framework import serializers

from catalogo.models import Libro
from prestamos.models import Prestamo


class PrestarSerializer(serializers.Serializer):
    """ENTRADA: lo único que el cliente puede decidir. El socio es quien llama."""

    ejemplar_id = serializers.IntegerField(min_value=1)


class LibroMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Libro
        fields = ["id", "titulo", "isbn"]


class PrestamoSerializer(serializers.ModelSerializer):
    """SALIDA: el préstamo con su libro anidado."""

    libro = LibroMiniSerializer(source="ejemplar.libro", read_only=True)
    ejemplar = serializers.CharField(source="ejemplar.codigo", read_only=True)

    class Meta:
        model = Prestamo
        fields = ["id", "libro", "ejemplar", "estado", "fecha_inicio", "fecha_limite"]
        read_only_fields = fields
```

```python
# prestamos/api/views.py (añade; imports: Ejemplar, EjemplarNoDisponible, LimitePrestamosAlcanzado,
# prestar y los serializers)
class CrearPrestamo(APIView):
    """POST /api/v1/prestamos/ — el socio autenticado se lleva un ejemplar."""

    def post(self, request, version):
        entrada = PrestarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)  # 400 con los errores por campo
        try:
            prestamo = prestar(entrada.validated_data["ejemplar_id"], socio=request.user)
        except Ejemplar.DoesNotExist:
            return Response(
                {"ejemplar_id": [_("No existe ese ejemplar.")]}, status=status.HTTP_400_BAD_REQUEST
            )
        except EjemplarNoDisponible as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        except LimitePrestamosAlcanzado as error:  # el máximo del perfil (módulo 15)
            return Response({"detail": str(error)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        prestamo = Prestamo.objects.get(pk=prestamo.pk)  # recarga: fecha_inicio la pone la BD
        return Response(PrestamoSerializer(prestamo).data, status=status.HTTP_201_CREATED)
```

```python
# prestamos/api/urls.py
    path("prestamos/", views.CrearPrestamo.as_view(), name="api-prestamos"),
```

En el módulo 34 esta *view* y la de devolver se convierten en un `ViewSet` con una *action* `devolver`.

**5 y tests.** Los *serializers* se prueban **directamente** (rápido, sin HTTP) y el *endpoint* con `APIClient`. El último test comprueba que el cliente no puede colar *fields* que no están en el *serializer* de entrada:

```python
"""Ejercicio del módulo 33: serializers de catálogo y préstamos."""

from datetime import timedelta

import pytest
from django.contrib.postgres.search import SearchQuery
from django.utils import timezone
from rest_framework.test import APIClient

from catalogo.api.serializers import LibroListaSerializer, LibroSerializer
from catalogo.models import Autoria, Ejemplar, Genero, Libro
from catalogo.tests.factories import AutorFactory, EjemplarFactory, LibroFactory
from prestamos.models import Prestamo

pytestmark = pytest.mark.django_db
DUNE = "978-0-441-17271-9"  # con guiones: el serializer debe aceptarlo


@pytest.fixture
def herbert():
    return AutorFactory(nombre="Frank Herbert", slug="frank-herbert")


# ── 1 y 2. Libro: objeto para leer, ids para escribir; autorías con orden ──
def test_crear_libro_con_autores_en_orden(herbert):
    brian = AutorFactory(nombre="Brian Herbert", slug="brian-herbert")
    genero, _ = Genero.objects.get_or_create(nombre="Ciencia ficción")
    s = LibroSerializer(
        data={
            "titulo": "Dune",
            "isbn": DUNE,
            "autores_ids": [brian.pk, herbert.pk],
            "generos": [genero.pk],
        }
    )
    assert s.is_valid(), s.errors
    libro = s.save()

    assert libro.isbn == "9780441172719"  # normalizado
    orden = list(Autoria.objects.filter(libro=libro).values_list("autor__slug", "orden"))
    assert orden == [("brian-herbert", 0), ("frank-herbert", 1)]
    datos = LibroSerializer(libro).data
    assert [a["nombre"] for a in datos["autores"]] == ["Brian Herbert", "Frank Herbert"]
    assert "autores_ids" not in datos  # write_only
    assert datos["generos"] == [genero.pk]
    # bulk_create no emite m2m_changed: el servicio actualiza el vector de búsqueda a mano
    consulta = SearchQuery("herbert", config="spanish")
    assert list(Libro.objects.filter(busqueda=consulta)) == [libro]


def test_patch_sin_autores_no_los_toca(herbert):
    libro = LibroSerializer(data={"titulo": "Dune", "isbn": DUNE, "autores_ids": [herbert.pk]})
    libro.is_valid(raise_exception=True)
    libro = libro.save()
    s = LibroSerializer(libro, data={"titulo": "Dune (ed. 2026)"}, partial=True)
    s.is_valid(raise_exception=True)
    s.save()
    assert list(libro.autores.all()) == [herbert]


# ── 3 y 5. Validación ──
def test_autor_inexistente_es_400_en_su_campo(herbert):
    s = LibroSerializer(data={"titulo": "Dune", "isbn": DUNE, "autores_ids": [herbert.pk, 999]})
    assert not s.is_valid()
    assert list(s.errors) == ["autores_ids"]
    assert s.errors["autores_ids"][0].code == "does_not_exist"


@pytest.mark.parametrize(
    ("datos", "campo", "codigo"),
    [
        ({"isbn": "978-0-441-17271-8"}, "isbn", "isbn_control"),  # dígito de control mal
        ({"publicado": "2999-01-01"}, "publicado", "invalid"),
        ({"autores_ids": []}, "autores_ids", "invalid"),
    ],
)
def test_validaciones(herbert, datos, campo, codigo):
    base = {"titulo": "Dune", "isbn": DUNE, "autores_ids": [herbert.pk]}
    s = LibroSerializer(data={**base, **datos})
    assert not s.is_valid()
    assert s.errors[campo][0].code == codigo


def test_isbn_duplicado_con_o_sin_guiones(herbert):
    LibroFactory(isbn="9780441172719")
    s = LibroSerializer(data={"titulo": "Otra", "isbn": DUNE, "autores_ids": [herbert.pk]})
    assert not s.is_valid()  # el UniqueValidator compara el valor YA normalizado
    assert s.errors["isbn"][0].code == "unique"


# ── Listado: pocos campos y ejemplares_disponibles anotado, sin N+1 ──
def test_lista_con_disponibles_sin_n_mas_1(django_assert_num_queries):
    for _ in range(10):
        libro = LibroFactory()
        EjemplarFactory.create_batch(2, libro=libro)
        EjemplarFactory(libro=libro, estado=Ejemplar.Estado.PRESTADO)
    qs = Libro.objects.para_listado().con_disponibles().order_by("titulo")
    with django_assert_num_queries(3):  # libros + autores + géneros, tengas 10 o 1.000
        datos = LibroListaSerializer(qs, many=True).data
    assert len(datos) == 10 and {d["ejemplares_disponibles"] for d in datos} == {2}
    assert set(datos[0]) == {
        "id", "titulo", "isbn", "publicado", "autores", "generos", "ejemplares_disponibles",
    }  # fmt: skip


# ── 4. POST /api/v1/prestamos/ ──
@pytest.fixture
def api(socio):
    cliente = APIClient()
    cliente.force_authenticate(socio)
    return cliente


def test_prestar_por_api(api, socio):
    ejemplar = EjemplarFactory(libro__titulo="Dune")
    r = api.post("/api/v1/prestamos/", {"ejemplar_id": ejemplar.pk})
    assert r.status_code == 201
    datos = r.json()
    assert datos["libro"] == {
        "id": ejemplar.libro.pk,
        "titulo": "Dune",
        "isbn": ejemplar.libro.isbn,
    }
    assert datos["ejemplar"] == ejemplar.codigo and datos["estado"] == "activo"
    assert datos["fecha_inicio"] is not None  # la pone la BD (db_default)
    assert Prestamo.objects.get().socio == socio

    r = api.post("/api/v1/prestamos/", {"ejemplar_id": ejemplar.pk})
    assert r.status_code == 409


@pytest.mark.parametrize(
    ("cuerpo", "error"),
    [
        ({}, "ejemplar_id"),
        ({"ejemplar_id": 0}, "ejemplar_id"),
        ({"ejemplar_id": 999}, "ejemplar_id"),
    ],
)
def test_prestar_entrada_invalida(api, cuerpo, error):
    r = api.post("/api/v1/prestamos/", cuerpo)
    assert r.status_code == 400 and error in r.json()


def test_el_cliente_no_elige_socio_ni_fecha(api, socio):
    otro = AutorFactory()  # cualquier cosa: lo importante es que el campo se ignora
    ejemplar = EjemplarFactory()
    lejos = (timezone.now() + timedelta(days=365)).isoformat()
    r = api.post(
        "/api/v1/prestamos/", {"ejemplar_id": ejemplar.pk, "socio": otro.pk, "fecha_limite": lejos}
    )
    assert r.status_code == 201
    prestamo = Prestamo.objects.get()
    assert prestamo.socio == socio and prestamo.fecha_limite < timezone.now() + timedelta(days=30)
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué hace un *serializer* en cada dirección?
2. ¿Por qué no usar `fields = "__all__"`?
3. ¿En qué orden se ejecutan las validaciones de un *serializer*?
4. ¿Cómo expondrías una FK para leer el objeto completo y escribir solo el id?
5. ¿Por qué el `queryset` de un `PrimaryKeyRelatedField` es una cuestión de *security*?
6. ¿Dónde pondrías la *business logic*: `serializer.create()`, la *view* o un *service*?
7. ¿Por qué los *serializers* provocan *N+1 queries* y cómo lo evitas?
