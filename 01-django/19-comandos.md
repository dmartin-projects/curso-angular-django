# 19 · Management commands

> **Objetivo:** crear *management commands* propios de `manage.py` para *seeds* de datos, importaciones, mantenimiento y tareas operativas, con argumentos, salida clara, *transactions* y *tests*.
>
> **Documentación oficial:** [Escribir comandos propios](https://docs.djangoproject.com/en/6.1/howto/custom-management-commands/) · [`call_command`](https://docs.djangoproject.com/en/6.1/ref/django-admin/#running-management-commands-from-your-code)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *management commands*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Te pasan un CSV con 500 libros para cargar en la biblioteca. Primera idea: un `importar.py` suelto. Al ejecutarlo, falla: **fuera de Django no hay `settings` ni *models***, así que tienes que añadir a mano `DJANGO_SETTINGS_MODULE` y `django.setup()`. Luego quieres pasarle la ruta y un "solo prueba, no guardes": te toca `sys.argv` a mano, sin `--help`. Lo lanzas en el servidor y falla a mitad: ¿ha terminado bien o mal? Para el *cron* o la CI no hay forma de saberlo si el script siempre acaba igual.

Segunda idea: pegarlo en `manage.py shell`. Funciona… una vez. No se puede repetir, ni programar, ni testear.

Un ***management command*** es ese script, pero **dentro de Django**: lo ejecutas con `python manage.py importar_libros datos.csv --dry-run` y Django ya ha cargado los `settings`, parsea los argumentos con `argparse` (con `--help` gratis), te da `self.stdout` con colores y convierte un `CommandError` en un *exit code* distinto de 0. Es la misma herramienta que usas a diario: `migrate`, `createsuperuser` y `runserver` son *management commands*.

### La idea en una imagen: el comando es una puerta, no la casa

![Al ejecutar manage.py se cargan los settings, se busca el Command, se parsean los argumentos con add_arguments y se llama a handle, que llama a un service; call_command entra sin terminal y una Celery task llama al service directamente](img/19-comando.svg)

- **`manage.py`** prepara Django (`settings`, `django.setup()`) y busca un archivo con el nombre del comando en `<app>/management/commands/`. Dentro tiene que haber una clase **`Command(BaseCommand)`**.
- **`add_arguments(parser)`** declara los argumentos con `argparse` (posicionales, `--opciones`, tipos, `help`). Django los valida antes de llamarte.
- **`handle(*args, **options)`** recibe ya los valores convertidos (`ruta` es un `Path`, `dry_run` un `bool`) y hace el trabajo. `argparse` convierte `--dry-run` en la clave `dry_run`; con ese mismo nombre lo pasas a `call_command()`.
- **El *exit code* es el contrato con quien lo lanzó**: 0 si todo fue bien, 1 si lanzaste `CommandError`, 2 si los argumentos están mal. El *cron* o la CI deciden según ese número.
- La lógica de verdad vive en un ***service***: así la reutilizan los *tests* (`call_command`), una *Celery task* programada (módulo 26) o una *view* de subida.

| | Script suelto | `manage.py shell` | *Management command* | *Celery task* (módulo 26) |
|---|---|---|---|---|
| Django cargado | A mano | Sí | Sí | Sí (en el *worker*) |
| Argumentos y `--help` | A mano | No | `argparse` | Parámetros de la función |
| Quién lo lanza | Tú | Tú, a mano | Tú, un *cron*, la CI, un *deployment* | La app, o un *scheduler* (Beat) |
| Bloquea la terminal | Sí | Sí | Sí | No: va a una *queue* |
| Se puede testear | Difícil | No | `call_command()` | Sí |

### Pruébalo: un comando, cuatro ejecuciones

Un comando normal vive en su carpeta `management/commands/`. Para que quepa en un archivo, aquí lo llamamos con `run_from_argv()`, que es exactamente lo que hace `manage.py` con lo que escribes en la terminal.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/19-comando/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `comando.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()`. `libros.txt` no lo tienes que crear: lo escribe el propio script (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/19-comando && cd ~/cursos/labs/19-comando
# crea comando.py con el código de abajo
uv run --with "django==6.1.*" python comando.py
```

```python
# comando.py — un management command y cómo lo ve la terminal
from pathlib import Path
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(INSTALLED_APPS=["__main__.Biblio"],
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
django.setup()

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, models, transaction

class Libro(models.Model):
    titulo = models.CharField(max_length=100)

class Command(BaseCommand):
    help = "Importa libros desde un archivo con un título por línea"

    def add_arguments(self, parser):
        parser.add_argument("ruta", type=Path)
        parser.add_argument("--dry-run", action="store_true", help="Valida sin guardar")

    def handle(self, *args, ruta, dry_run, **options):
        if not ruta.exists():
            raise CommandError(f"No existe el archivo {ruta}")
        with transaction.atomic():
            titulos = ruta.read_text().splitlines()
            Libro.objects.bulk_create(Libro(titulo=t) for t in titulos)
            if dry_run:
                transaction.set_rollback(True)  # se ejecuta todo y se deshace al final
                self.stdout.write(self.style.NOTICE("Dry run: no se ha guardado nada"))
        self.stdout.write(self.style.SUCCESS(f"Creados: {len(titulos)}"))

def manage(*argv):  # lo que hace manage.py con lo que escribes en la terminal
    print("$ python manage.py importar_libros", *argv)
    try:
        Command().run_from_argv(["manage.py", "importar_libros", *argv])
        codigo = 0
    except SystemExit as e:
        codigo = e.code
    print(f"  exit code {codigo} · libros en la BD: {Libro.objects.count()}")

with connection.schema_editor() as editor:
    editor.create_model(Libro)
Path("libros.txt").write_text("Dune\nEmma\nUbik\n")
manage("libros.txt", "--dry-run")
manage("libros.txt")
manage("no-existe.txt")
manage("--forzar", "libros.txt")
```

```text
$ python manage.py importar_libros libros.txt --dry-run
Dry run: no se ha guardado nada
Creados: 3
  exit code 0 · libros en la BD: 0
$ python manage.py importar_libros libros.txt
Creados: 3
  exit code 0 · libros en la BD: 3
$ python manage.py importar_libros no-existe.txt
CommandError: No existe el archivo no-existe.txt
  exit code 1 · libros en la BD: 3
$ python manage.py importar_libros --limite 5 libros.txt
usage: manage.py importar_libros [-h] [--dry-run] [--version] [-v {0,1,2,3}]
                                 [--settings SETTINGS]
                                 [--pythonpath PYTHONPATH] [--traceback]
                                 [--no-color] [--force-color] [--skip-checks]
                                 ruta
manage.py importar_libros: error: unrecognized arguments: --limite libros.txt
  exit code 2 · libros en la BD: 3
```

Lo que tienes que ver:

- **`--dry-run` ejecuta todo y deshace al final**: dice "Creados: 3", pero en la base de datos hay 0. `transaction.set_rollback(True)` marca la *transaction* para que el `atomic()` haga *rollback* en vez de *commit*. Así un *dry run* encuentra los mismos errores que la ejecución real.
- **Tres formas de terminar, tres *exit codes***: 0 (bien), 1 (`CommandError`, sin *traceback*: un mensaje limpio para quien lo lanzó) y 2 (argumentos que no existen, con el *usage* que `argparse` genera solo).
- Cambia `raise CommandError(...)` por `raise ValueError(...)` y vuelve a ejecutar: verás un *traceback* entero en vez de una línea clara. `CommandError` es para errores **esperables** del usuario del comando.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| La carpeta `<app>/management/commands/` | Django busca ahí los comandos de cada app instalada | `Unknown command: 'importar_libros'` (también si la app no está en `INSTALLED_APPS`) |
| `class Command(BaseCommand)` | Django carga esa clase por nombre | El archivo no es un comando |
| `help` | La descripción en `manage.py help importar_libros` | Nadie sabe para qué sirve |
| `add_arguments()` | Argumentos con tipo, valores por defecto y `--help` | Parsear `sys.argv` a mano |
| `self.stdout.write()` / `self.style` | Salida que los *tests* capturan, con colores | Con `print()`, `call_command(..., stdout=...)` no la ve |
| `CommandError` | *Exit code* 1 y un mensaje limpio | Un *traceback* o, peor, *exit code* 0 tras fallar |
| `transaction.atomic()` + `set_rollback` | Todo o nada, y un `--dry-run` honesto | Media importación guardada tras un error |
| `call_command()` | Ejecutarlo desde un *test* o desde código | Probarlo solo a mano |

### Dónde lo verás en Gastos

- **`seed`** (`finanzas/management/commands/seed.py`, módulo 72): crea un usuario de demo con un hogar y movimientos de ejemplo, y se niega a correr fuera de desarrollo.
- **`personal`** (`core/management/commands/personal.py`, módulo 83): como Gastos no tiene admin, **así se da o se quita acceso al *backoffice*** al personal en producción (`manage.py personal ana@empresa.com --quitar`).
- **`preparar_e2e`** (`core/management/commands/preparar_e2e.py`, módulo 82): deja la base de datos en un estado conocido antes de los *E2E tests*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tu comando falla a mitad en el <i>cron</i> nocturno, pero el <i>cron</i> no avisa. ¿Qué sospechas?</summary>

Que el error se "gestiona" con un `print` o un `self.stderr.write` y el comando termina con *exit code* 0. Para que quien lo lanzó sepa que falló, termina con `raise CommandError(...)` (*exit code* 1).
</details>

<details>
<summary>2. ¿Cómo harías un <code>--dry-run</code> que detecte los mismos errores que la ejecución real?</summary>

Ejecutándolo **todo** dentro de `transaction.atomic()` y, al final, `transaction.set_rollback(True)`. Las *constraints* y los errores de base de datos saltan igual, pero no se guarda nada.
</details>

<details>
<summary>3. La importación del CSV también hay que hacerla desde una pantalla de subida y cada noche de forma automática. ¿Dónde pones la lógica?</summary>

En un *service* (una función normal). El comando, la *view* de subida y la *Celery task* solo lo llaman: cada uno traduce su entrada (argumentos, *request*, parámetros) y su salida.
</details>

<details>
<summary>4. ¿Por qué en un comando <code>self.stdout.write()</code> y no <code>print()</code>?</summary>

Porque `call_command("…", stdout=salida)` sustituye `self.stdout` por lo que le pases: así un *test* lee la salida. Un `print()` va siempre a la terminal real.
</details>

> **Ahora sí, el detalle.** La estructura y un comando completo con `--dry-run` (§1), un *seed* de datos de desarrollo (§2), `call_command` (§3), cómo testearlo (§4) y los comandos típicos de un proyecto, con la frontera entre comando y *Celery task* (§5).

---

## 1. Estructura

```
catalogo/
└── management/
    ├── __init__.py
    └── commands/
        ├── __init__.py
        └── importar_libros.py      ← python manage.py importar_libros
```

```python
# catalogo/management/commands/importar_libros.py
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from catalogo.models import Autor, Libro


class Command(BaseCommand):
    help = "Importa libros desde un CSV (titulo;isbn;autor;publicado)"

    def add_arguments(self, parser):
        parser.add_argument("ruta", type=Path, help="Ruta del CSV")
        parser.add_argument("--delimitador", default=";")
        parser.add_argument("--dry-run", action="store_true", help="Valida sin guardar")
        parser.add_argument("--limite", type=int, default=None)

    def handle(self, *args, ruta: Path, delimitador: str, dry_run: bool, limite: int | None, **options):
        if not ruta.exists():
            raise CommandError(f"No existe el archivo {ruta}")    # sale con código 1

        creados = errores = 0
        with ruta.open(encoding="utf-8") as f, transaction.atomic():
            for n, fila in enumerate(csv.DictReader(f, delimiter=delimitador), start=1):
                if limite and n > limite:
                    break
                try:
                    with transaction.atomic():                   # un savepoint por fila
                        autor, _ = Autor.objects.get_or_create(
                            slug=slugify(fila["autor"]), defaults={"nombre": fila["autor"]},
                        )
                        libro, nuevo = Libro.objects.get_or_create(
                            isbn=fila["isbn"].replace("-", ""),
                            defaults={"titulo": fila["titulo"], "publicado": fila["publicado"] or None},
                        )
                        libro.autores.add(autor)
                    creados += nuevo
                except Exception as e:
                    errores += 1
                    self.stderr.write(self.style.WARNING(f"Línea {n}: {e}"))

            if dry_run:
                transaction.set_rollback(True)                   # deshace todo al final
                self.stdout.write(self.style.NOTICE("Dry run: no se ha guardado nada"))

        self.stdout.write(self.style.SUCCESS(f"Creados: {creados} · Errores: {errores}"))
        if errores:
            # sin esto terminaría con exit code 0 y el cron no se enteraría (la pregunta 1 de la sección 0)
            raise CommandError(f"{errores} filas rechazadas (las demás se han importado)")
```

```bash
uv run python manage.py importar_libros datos/libros.csv --dry-run
uv run python manage.py importar_libros datos/libros.csv --limite 100
uv run python manage.py help importar_libros
```

- `self.stdout.write` / `self.stderr.write` en vez de `print` (los *tests* pueden capturarlos).
- `self.style.SUCCESS / WARNING / ERROR / NOTICE` colorean la salida.
- `CommandError` termina el comando con un mensaje y un *exit code* distinto de 0 (útil en *scripts* y CI).
- La opción global `--verbosity` llega en `options["verbosity"]` (0 a 3).

> ⚠️ Por qué el `atomic()` de cada fila: es un *savepoint* y hace que **cada fila sea todo o nada**. 🔎 Comprobado con un CSV de tres filas cuya segunda trae un ISBN de 14 dígitos: PostgreSQL rechaza el libro (`value too long for type character varying(13)`), la fila sale como `Línea 2: …` y se importan las otras dos. Con el *savepoint*, el autor que esa fila acababa de crear se deshace con ella; sin él, se queda en la BD un autor sin libros. Y la *transaction* de fuera sigue viva para las filas siguientes: un error de base de datos fuera de un *savepoint* la dejaría rota (*"current transaction is aborted"*, módulo 09; `get_or_create` ya protege su propio `INSERT` con otro). Esta estrategia importa las filas buenas y avisa de las malas; la otra, **todo o nada** validando antes todas las filas con el *formset* del módulo 05, es la de la solución del ejercicio.

---

## 2. *Seed* de datos de desarrollo

Datos realistas para desarrollar y hacer demos, generados con **Faker** o *factories* (módulo 31):

```bash
uv add --dev faker factory-boy
```

```python
# core/management/commands/seed.py
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from faker import Faker

from catalogo.models import Autor, Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Rellena la base de datos con datos de prueba"

    def add_arguments(self, parser):
        parser.add_argument("--libros", type=int, default=200)
        parser.add_argument("--socios", type=int, default=50)
        parser.add_argument("--borrar", action="store_true")

    @transaction.atomic
    def handle(self, *args, libros, socios, borrar, **options):
        if not settings.DEBUG:
            raise CommandError("seed solo se ejecuta en desarrollo")

        fake = Faker("es_ES")
        Faker.seed(42)            # datos reproducibles
        random.seed(42)

        if borrar:
            Prestamo.objects.all().delete()       # Prestamo.ejemplar es PROTECT: antes que los ejemplares
            Ejemplar.objects.all().delete()
            Libro.objects.all().delete()

        autores = Autor.objects.bulk_create(
            Autor(nombre=fake.name(), slug=f"autor-{i}") for i in range(libros // 3)
        )
        nuevos = Libro.objects.bulk_create(
            Libro(titulo=fake.sentence(nb_words=4).rstrip("."), isbn=fake.unique.isbn13(separator=""),
                  publicado=fake.date_between("-60y", "today"))
            for _ in range(libros)
        )
        Libro.autores.through.objects.bulk_create(
            Libro.autores.through(libro=libro, autor=random.choice(autores)) for libro in nuevos
        )
        Ejemplar.objects.bulk_create(
            Ejemplar(libro=libro, codigo=f"E-{libro.pk}-{n}") for libro in nuevos for n in range(random.randint(1, 3))
        )
        for i in range(socios):
            Usuario.objects.create_user(email=f"socio{i}@example.com", password="demo1234", nombre=fake.first_name())

        self.stdout.write(self.style.SUCCESS(f"{libros} libros y {socios} socios creados"))
```

> El `ISBNField` valida el dígito de control solo en *forms*; aquí, con `bulk_create`, no se valida. `fake.isbn13()` genera ISBN válidos.

---

## 3. Llamar a *commands* desde código

```python
from io import StringIO
from django.core.management import call_command

call_command("migrate", verbosity=0)
call_command("importar_libros", "datos/libros.csv", dry_run=True)

salida = StringIO()
call_command("seed", libros=10, socios=2, stdout=salida)
```

## 4. Testear un *command*

```python
def test_importar_libros_dry_run(tmp_path, db):
    csv_ = tmp_path / "libros.csv"
    csv_.write_text("titulo;isbn;autor;publicado\nDune;9788497593793;Frank Herbert;1965-08-01\n")

    salida = StringIO()
    call_command("importar_libros", csv_, dry_run=True, stdout=salida)

    assert "Creados: 1" in salida.getvalue()
    assert not Libro.objects.exists()           # dry-run: nada guardado
```

## 5. Usos típicos en un proyecto profesional

| Comando | Para qué |
|---|---|
| `seed` | Datos de desarrollo y demos |
| `importar_*` | Cargas iniciales o migraciones de datos desde otro sistema |
| `recalcular_*` | Reconstruir datos derivados (*search indexes*, estadísticas) |
| `limpiar_*` | Mantenimiento (archivos huérfanos, registros antiguos) |
| `crear_admin_inicial` | Primer *superuser* en un *deployment* automatizado |
| `check_*` | Comprobaciones operativas en CI o tras desplegar |

> **¿*Command* o *Celery task*?** Un *command* se lanza **a mano** o desde un *cron*/CI y bloquea la terminal. Si la operación debe programarse, ejecutarse desde la web o repartirse entre *workers*, es una ***task*** (módulo 26). Lo habitual: la lógica vive en un ***service***, y tanto el *command* como la *task* lo llaman.

---

## ❌ Errores típicos

- Creer que sin los `__init__.py` de `management/` y `commands/` el comando no aparece: en Python 3 son *namespace packages* y Django lo encuentra igual (comprobado con Django 6.1). Ponlos de todos modos: es la estructura que documenta Django, y la cobertura (`coverage`) no informa de los archivos que nunca se ejecutaron si su carpeta no tiene `__init__.py`.
- `print()` en vez de `self.stdout.write()`.
- *Commands* de *seed* que se pueden ejecutar en producción.
- Importaciones grandes con `create()` en bucle en vez de `bulk_create`.
- *Business logic* dentro del *command* en vez de en un *service* reutilizable.

---

## 🏋️ Ejercicio

1. Crea `importar_libros` con `--dry-run`, validando cada fila con el *formset* del módulo 05 antes de guardar nada.
2. Crea `seed` y úsalo para tener 500 libros y 100 socios con préstamos aleatorios.
3. Crea `marcar_vencidos` que envíe el *signal* `prestamo_vencido` (módulo 15) por cada préstamo vencido. Prepáralo para que en el módulo 26 lo llame una *periodic task*.
4. Escribe un *test* para `importar_libros`.

<details>
<summary>Solución</summary>

**1.** La lógica en un ***service*** (lo podrá usar también una *view* de subida o una *task*), y el *command* solo lee argumentos y escribe la salida. Aquí la importación es **todo o nada** (la otra estrategia del aviso de la sección 1): primero se validan **todas** las filas con el *formset* del módulo 05 y solo si todas son válidas se abre la *transaction*.

```python
# catalogo/services.py
import csv
from dataclasses import dataclass, field
from pathlib import Path

from django import forms
from django.db import transaction
from django.utils.text import slugify

from .forms import BaseFilasFormSet, FilaImportacionForm, a_datos_formset
from .models import Autor, Libro


class FilaCSVForm(FilaImportacionForm):
    publicado = forms.DateField(required=False)


FilasCSVFormSet = forms.formset_factory(FilaCSVForm, formset=BaseFilasFormSet, extra=0)


@dataclass
class ResultadoImportacion:
    creados: int = 0
    existentes: int = 0
    errores: list[str] = field(default_factory=list)


def leer_csv(ruta: Path, delimitador: str = ";") -> list[dict]:
    with ruta.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=delimitador))


def importar_libros(filas: list[dict], guardar: bool = True) -> ResultadoImportacion:
    """Valida TODAS las filas con el formset (módulo 05); solo si todas son válidas, guarda."""
    resultado = ResultadoImportacion()
    formset = FilasCSVFormSet(data=a_datos_formset(filas))
    if not formset.is_valid():
        for n, errores in enumerate(formset.errors, start=1):
            for campo, mensajes in errores.items():
                resultado.errores.append(f"Fila {n}, {campo}: {' '.join(mensajes)}")
        resultado.errores += [str(e) for e in formset.non_form_errors()]
        return resultado

    with transaction.atomic():
        for datos in (form.cleaned_data for form in formset):
            autor, _ = Autor.objects.get_or_create(
                slug=slugify(datos["autor"]), defaults={"nombre": datos["autor"]}
            )
            libro, nuevo = Libro.objects.get_or_create(
                isbn=datos["isbn"].replace("-", ""),
                defaults={"titulo": datos["titulo"], "publicado": datos["publicado"]},
            )
            libro.autores.add(autor)
            if nuevo:
                resultado.creados += 1
            else:
                resultado.existentes += 1
        if not guardar:
            transaction.set_rollback(True)  # dry-run: se ha ejecutado todo y se deshace al final
    return resultado
```

```python
# catalogo/management/commands/importar_libros.py
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from catalogo.services import importar_libros, leer_csv


class Command(BaseCommand):
    help = "Importa libros desde un CSV (titulo;isbn;autor;publicado). Todo o nada."

    def add_arguments(self, parser):
        parser.add_argument("ruta", type=Path, help="Ruta del CSV")
        parser.add_argument("--delimitador", default=";")
        parser.add_argument("--dry-run", action="store_true", help="Valida y simula sin guardar")

    def handle(self, *args, ruta: Path, delimitador: str, dry_run: bool, **options):
        if not ruta.exists():
            raise CommandError(f"No existe el archivo {ruta}")  # sale con código 1
        resultado = importar_libros(leer_csv(ruta, delimitador), guardar=not dry_run)
        if resultado.errores:
            for error in resultado.errores:
                self.stderr.write(self.style.ERROR(error))
            raise CommandError(f"{len(resultado.errores)} errores: no se ha importado nada")
        if dry_run:
            self.stdout.write(self.style.NOTICE("Dry run: no se ha guardado nada"))
        self.stdout.write(
            self.style.SUCCESS(
                f"Creados: {resultado.creados} · Ya existían: {resultado.existentes}"
            )
        )
```

`FilaCSVForm` hereda del *form* del módulo 05 y añade `publicado` opcional, que convierte `"1965-08-01"` en una fecha (y `""` en `None`).

**2.** El `seed` de la sección 2, completado con géneros, préstamos y el *search vector*:

```python
# core/management/commands/seed.py
import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from faker import Faker

from catalogo.busqueda import actualizar_busqueda
from catalogo.models import Autor, Ejemplar, Genero, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Rellena la base de datos con datos de prueba"

    def add_arguments(self, parser):
        parser.add_argument("--libros", type=int, default=200)
        parser.add_argument("--socios", type=int, default=50)
        parser.add_argument("--prestamos", type=int, default=300)
        parser.add_argument("--borrar", action="store_true")

    @transaction.atomic
    def handle(self, *args, libros, socios, prestamos, borrar, **options):
        if not settings.DEBUG:
            raise CommandError("seed solo se ejecuta en desarrollo")

        fake = Faker("es_ES")
        Faker.seed(42)  # datos reproducibles
        random.seed(42)

        if borrar:
            Prestamo.objects.all().delete()
            Ejemplar.objects.all().delete()
            Libro.objects.all().delete()
            Autor.objects.filter(slug__startswith="autor-").delete()
            Usuario.objects.filter(email__startswith="socio", is_staff=False).delete()

        generos = list(Genero.objects.all())
        autores = Autor.objects.bulk_create(
            Autor(nombre=fake.name(), slug=f"autor-{i}") for i in range(max(libros // 3, 1))
        )
        nuevos = Libro.objects.bulk_create(
            Libro(
                titulo=fake.sentence(nb_words=4).rstrip("."),
                isbn=fake.unique.isbn13(separator=""),
                publicado=fake.date_between("-60y", "today"),
                sinopsis=fake.paragraph(nb_sentences=3),
            )
            for _ in range(libros)
        )
        Libro.autores.through.objects.bulk_create(
            Libro.autores.through(libro=libro, autor=random.choice(autores)) for libro in nuevos
        )
        Libro.generos.through.objects.bulk_create(
            Libro.generos.through(libro=libro, genero=random.choice(generos))
            for libro in nuevos
            if generos
        )
        ejemplares = Ejemplar.objects.bulk_create(
            Ejemplar(libro=libro, codigo=f"E-{libro.pk}-{n}")
            for libro in nuevos
            for n in range(random.randint(1, 3))
        )
        # create_user (no bulk): calcula el hash y la signal crea el PerfilSocio (módulo 15)
        lectores = [
            Usuario.objects.create_user(
                email=f"socio{i}@example.com", password="demo1234", nombre=fake.first_name()
            )
            for i in range(socios)
        ]

        # Préstamos: un ejemplar distinto para cada uno; uno de cada tres, ya devuelto
        ahora = timezone.now()
        nuevos_prestamos = []
        for ejemplar in random.sample(ejemplares, min(prestamos, len(ejemplares))):
            inicio = ahora - timedelta(days=random.randint(0, 60))
            devuelto = random.random() < 0.33
            nuevos_prestamos.append(
                Prestamo(
                    ejemplar=ejemplar,
                    socio=random.choice(lectores),
                    fecha_inicio=inicio,
                    fecha_limite=inicio + Prestamo.DURACION,
                    estado=Prestamo.Estado.DEVUELTO if devuelto else Prestamo.Estado.ACTIVO,
                    fecha_devolucion=inicio + timedelta(days=random.randint(1, 30))
                    if devuelto
                    else None,
                )
            )
            if not devuelto:
                ejemplar.estado = Ejemplar.Estado.PRESTADO
        Prestamo.objects.bulk_create(nuevos_prestamos)
        Ejemplar.objects.bulk_update(ejemplares, ["estado"], batch_size=1000)

        # bulk_create no emite post_save: el vector de búsqueda (módulo 15) hay que calcularlo aquí
        for libro in nuevos:
            actualizar_busqueda(libro.pk)

        self.stdout.write(
            self.style.SUCCESS(
                f"{libros} libros, {len(ejemplares)} ejemplares, {socios} socios "
                f"y {len(nuevos_prestamos)} préstamos creados"
            )
        )
```

```text
$ uv run python manage.py seed --libros 500 --socios 100 --prestamos 300 --borrar
500 libros, 1021 ejemplares, 100 socios y 300 préstamos creados
```

- `bulk_create` no emite `post_save`, así que la columna de búsqueda del módulo 15 hay que calcularla al final. Y los usuarios se crean con `create_user` (no en lote) para que se calcule el *hash* y el *signal* cree el perfil.
- Tarda unos 15 segundos, casi todo en calcular 100 *hashes* Argon2: es lento **a propósito** (módulo 12).
- Cada préstamo va a un ejemplar distinto (`random.sample`): con un ejemplar repetido, dos préstamos activos chocarían con la *constraint* del módulo 06.

**3.**

```python
# prestamos/management/commands/marcar_vencidos.py
from django.core.management.base import BaseCommand

from prestamos.services import avisar_vencidos


class Command(BaseCommand):
    help = "Emite prestamo_vencido por cada préstamo fuera de plazo (en el módulo 26, una tarea de Beat)."

    def handle(self, *args, **options):
        n = avisar_vencidos()  # la lógica, en el servicio: el comando y la tarea solo lo llaman
        self.stdout.write(self.style.SUCCESS(f"{n} préstamos vencidos avisados"))
```

`avisar_vencidos()` es el *service* del módulo 15. En el módulo 26, la *task* de Celery Beat llamará a la misma función.

**4.** *Tests* de los tres *commands*:

```python
# catalogo/tests/test_comandos.py
"""Ejercicio del módulo 19."""

from io import StringIO

import pytest
from django.contrib.postgres.search import SearchQuery
from django.core.management import CommandError, call_command
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db

CSV_BUENO = """titulo;isbn;autor;publicado
Dune;978-84-9759-379-3;Frank Herbert;1965-08-01
Los desposeídos;9788445076187;Ursula K. Le Guin;
"""


def test_importar_libros(tmp_path):
    ruta = tmp_path / "libros.csv"
    ruta.write_text(CSV_BUENO, encoding="utf-8")
    salida = StringIO()
    call_command("importar_libros", ruta, stdout=salida)
    assert "Creados: 2 · Ya existían: 0" in salida.getvalue()
    assert Libro.objects.get(isbn="9788497593793").autores.get().nombre == "Frank Herbert"
    call_command("importar_libros", ruta, stdout=salida)  # idempotente
    assert "Creados: 0 · Ya existían: 2" in salida.getvalue()


def test_dry_run_no_guarda(tmp_path):
    ruta = tmp_path / "libros.csv"
    ruta.write_text(CSV_BUENO, encoding="utf-8")
    salida = StringIO()
    call_command("importar_libros", ruta, dry_run=True, stdout=salida)
    assert "Dry run" in salida.getvalue() and "Creados: 2" in salida.getvalue()
    assert not Libro.objects.exists()


def test_una_fila_mala_y_no_se_importa_nada(tmp_path):
    ruta = tmp_path / "libros.csv"
    ruta.write_text(CSV_BUENO + "Malo;9788497593794;Nadie;\n", encoding="utf-8")
    errores = StringIO()
    with pytest.raises(CommandError, match="1 errores"):
        call_command("importar_libros", ruta, stderr=errores)
    assert "Fila 3, isbn: El dígito de control del ISBN no es válido." in errores.getvalue()
    assert not Libro.objects.exists()
    with pytest.raises(CommandError, match="No existe"):
        call_command("importar_libros", tmp_path / "no.csv")


def test_seed(settings):
    with pytest.raises(CommandError, match="solo se ejecuta en desarrollo"):
        call_command("seed")
    settings.DEBUG = True
    call_command("seed", libros=30, socios=5, prestamos=20, stdout=StringIO())
    assert Libro.objects.count() == 30 and Usuario.objects.count() == 5
    assert Prestamo.objects.count() == 20
    activos = Prestamo.objects.filter(estado="activo").count()
    assert Ejemplar.objects.filter(estado="prestado").count() == activos
    titulo = Libro.objects.first().titulo.split()[0]
    assert Libro.objects.filter(busqueda=SearchQuery(titulo, config="spanish")).exists()


def test_marcar_vencidos(settings):
    settings.DEBUG = True
    call_command("seed", libros=10, socios=2, prestamos=8, stdout=StringIO())
    vencidos = Prestamo.objects.filter(estado="activo", fecha_limite__lt=timezone.now()).count()
    salida = StringIO()
    call_command("marcar_vencidos", stdout=salida)
    assert f"{vencidos} préstamos vencidos avisados" in salida.getvalue()
```

```text
$ uv run pytest -q
72 passed
```

`settings.DEBUG = True` en el *test*: pytest-django pone `DEBUG = False` durante los tests (igual que `manage.py test`), así que el `seed` se negaría a ejecutarse (y eso también se comprueba).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo creas un *management command* propio y cómo recibe argumentos?
2. ¿Cómo implementarías un `--dry-run` que no guarde nada?
3. ¿Cuándo usarías un *command* y cuándo una *Celery task*?
4. ¿Cómo testeas un *command*?
