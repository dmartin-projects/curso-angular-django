# 23 · Cache

> **Objetivo:** usar el *cache framework* de Django con Redis: *cache* por *view*, por fragmento y de bajo nivel (*low-level*), diseño de claves, versionado, *invalidation* (con *signals*) y los problemas clásicos (*cache stampede*, *stale data*).
>
> **Documentación oficial:** [El framework de caché](https://docs.djangoproject.com/en/6.1/topics/cache/) · [Caché de Redis](https://docs.djangoproject.com/en/6.1/topics/cache/#redis) · [Cabeceras de caché HTTP](https://docs.djangoproject.com/en/6.1/topics/conditional-view-processing/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *cache*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El *dashboard* de la biblioteca muestra préstamos activos, vencidos y préstamos por mes. Son tres *queries* con `COUNT` y agrupaciones sobre toda la tabla: 300 ms. Cada bibliotecario lo abre varias veces por hora y **el resultado casi nunca cambia** entre una visita y la siguiente. Estás pagando 300 ms de base de datos para recalcular lo mismo una y otra vez.

Guardar el resultado "en algún sitio" parece fácil: una variable global. Pero:

1. Con 4 procesos de Gunicorn hay **4 variables distintas**, y ninguna se entera de lo que hacen las otras.
2. **¿Cuándo la borras?** Si alguien presta un libro, el *dashboard* sigue diciendo lo de antes.
3. Si la borras y llegan 50 *requests* a la vez, **las 50 recalculan** a la vez y tumban la base de datos.

El *cache framework* de Django da una API única (`cache.get`, `cache.set`, `cache.delete`…) sobre un *backend* compartido por todos los procesos (**Redis**, §2). Encima, tú decides **qué** guardar (§1), **con qué clave** (§4), **cuándo invalidar** (§5) y cómo evitar la estampida (§6).

### La idea en una imagen: *cache-aside*

![Cache-aside: estadisticas() mira en la cache; si hay HIT devuelve sin queries; si hay MISS calcula, guarda con timeout y devuelve. Al escribir, post_save + on_commit borran la clave](img/23-cache-aside.svg)

- **Leer**: primero la *cache*. Si está (***hit***), 0 *queries*. Si no (***miss***), calculas, guardas con un ***TTL*** (*time to live*, `timeout`) y devuelves. `cache.get_or_set()` hace las tres cosas.
- **Escribir**: cuando el dato cambia, **borras la clave** (*invalidation*). La siguiente lectura será un *miss* y recalculará el dato bueno. Con `on_commit()`, para no invalidar antes de que el cambio exista.
- **El TTL es la red de seguridad**: si algo cambia por un camino que no invalida (un `update()`, que no dispara *signals*), el dato viejo solo dura hasta que caduca.
- La **clave** tiene que llevar todo lo que hace variar el resultado: si el *dashboard* es por usuario, el usuario va en la clave. Si no, **un usuario ve los datos de otro**.

Es la **pizarra del bar**: el menú del día se escribe una vez por la mañana (*miss* + `set`) y todos los clientes lo leen sin preguntar a la cocina (*hit*). Si se acaba un plato, alguien tiene que borrarlo (*invalidation*); y al día siguiente se borra todo de todas formas (*TTL*).

Y cuando una clave muy leída caduca, cuidado con la estampida:

![Cache stampede: sin lock, 50 requests recalculan a la vez; con cache.add como lock, una calcula y las demás esperan y leen el hit](img/23-estampida.svg)

¿Qué tipo de *cache* uso? Hay cuatro niveles y se confunden:

| | *Low-level* (`cache.get/set`) | *Per-view* (`@cache_page`) | *Template fragment* (`{% cache %}`) | *HTTP caching* (`Cache-Control`, `ETag`) |
|---|---|---|---|---|
| Qué guarda | Lo que quieras (un `dict`) | La *response* entera | Un trozo de HTML | Nada en el servidor: el navegador o el *proxy* |
| Clave | La eliges tú | La URL | Nombre + variables | La URL |
| Invalidar a mano | Fácil (`delete`) | Difícil | Difícil | No: esperas a que caduque o validas |
| En una API con Angular | **La más útil** (§3) | Solo contenido público (§7) | No aplica | Sí, con `ETag` (§9) |

### Pruébalo: *hit*, *miss* y un dato viejo

Con `LocMemCache` (en memoria, sin Redis) para que todo quepa en un archivo.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/23-cache/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `cache_aside.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/23-cache && cd ~/cursos/labs/23-cache
# crea cache_aside.py con el código de abajo
uv run --with "django==6.1.*" python cache_aside.py
```

```python
# cache_aside.py — get_or_set, invalidación con signal + on_commit, y qué pasa sin ella
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(
    INSTALLED_APPS=["__main__.Biblio"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
django.setup()

from django.core.cache import cache
from django.db import connection, models, transaction
from django.db.models.signals import post_save
from django.test.utils import CaptureQueriesContext

class Prestamo(models.Model):
    activo = models.BooleanField(default=True)

INVALIDAR = True

def invalidar(sender, **kwargs):
    if INVALIDAR:
        transaction.on_commit(lambda: cache.delete("estadisticas"))
post_save.connect(invalidar, sender=Prestamo)

def calcular():  # imagina tres queries pesadas
    return {"activos": Prestamo.objects.filter(activo=True).count()}

def estadisticas():
    return cache.get_or_set("estadisticas", calcular, timeout=600)  # cache-aside

def leer(texto):
    with CaptureQueriesContext(connection) as q:
        datos = estadisticas()
    print(f"  {texto:24} → {datos}  ({len(q)} queries)")

with connection.schema_editor() as editor:
    editor.create_model(Prestamo)

for INVALIDAR in (True, False):
    cache.clear(); Prestamo.objects.all().delete()
    print(f"INVALIDAR = {INVALIDAR}")
    leer("1ª lectura: miss")
    leer("2ª lectura: hit")
    Prestamo.objects.create()
    leer("tras crear un préstamo")
```

```text
INVALIDAR = True
  1ª lectura: miss         → {'activos': 0}  (1 queries)
  2ª lectura: hit          → {'activos': 0}  (0 queries)
  tras crear un préstamo   → {'activos': 1}  (1 queries)
INVALIDAR = False
  1ª lectura: miss         → {'activos': 0}  (1 queries)
  2ª lectura: hit          → {'activos': 0}  (0 queries)
  tras crear un préstamo   → {'activos': 0}  (0 queries)
```

Lo que tienes que ver:

- **El *hit* no toca la base de datos**: 0 *queries*. Con tres *queries* de 100 ms, es la diferencia entre 300 ms y 1 ms.
- **Con invalidación**, crear un préstamo borra la clave y la siguiente lectura recalcula: `activos: 1`.
- **Sin invalidación**, la *cache* sigue diciendo `activos: 0` con total tranquilidad: 0 *queries*, rápido… y **mal**. Seguiría así hasta que caduque el `timeout` (600 s). Ese es el precio de una *cache*: decidir cuánto tiempo aceptas un dato viejo (*stale data*).
- `LocMemCache` vive en la memoria **de este proceso**: con varios procesos, cada uno tendría su propia copia y la invalidación de uno no llegaría a los demás. Por eso, en producción, Redis.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Redis como `CACHES["default"]` | Una *cache* compartida por todos los procesos y servidores | Con `LocMemCache`, cada proceso con su versión: invalidas en uno y los otros siguen sirviendo lo viejo |
| `timeout` (TTL) | Que ningún dato viejo viva para siempre | Un dato que nadie invalida se queda ahí indefinidamente |
| El usuario (idioma, filtros…) en la clave | Que cada combinación tenga su entrada | Un usuario ve el *dashboard* de otro |
| Guardar `dict`/`list` (`values()`), no *model instances* ni *QuerySets* | Datos simples que se *serializan* bien | Un `QuerySet` sin evaluar no tiene datos; un objeto se rompe al cambiar el *model* |
| Invalidar con *signal* + `on_commit()` | Ver el cambio al instante | El dato viejo hasta que caduque, o una *race condition* que vuelve a guardar el viejo |
| Versión en la clave (`v3`) | Invalidar muchas claves de golpe en O(1) | Buscar y borrar claves una a una (`SCAN`) |
| *Lock* con `cache.add()` (§6) | Que solo una *request* recalcule | *Cache stampede*: 50 cálculos iguales a la vez |

### Dónde lo verás en Gastos

- **El *dashboard*** (`finanzas/dashboard.py`, módulo 77): `get_or_set` con la clave `dashboard:<hogar>:v<versión>:<mes>`. Al cambiar un movimiento, `finanzas/signals.py` sube la versión del hogar con `on_commit()`: invalidación por **versionado**, como en §4.
- **El *circuit breaker* de la IA** (`core/circuito.py`, módulo 74): cuenta fallos con `cache.add()` + `cache.incr()` y "abre el circuito" con una clave que caduca. Solo funciona si la *cache* es compartida.
- **Los *tickets* del WebSocket** (`notificaciones/middleware.py`, módulo 76): `cache.set()` con 30 s de vida para un acceso de un solo uso.
- **Los *tests*** (`conftest.py`): vacían la *cache* antes y después de cada *test*, como en el ejercicio de este módulo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Cacheas el <i>dashboard</i> con la clave <code>"dashboard"</code>. ¿Qué problema tiene si cada usuario ve sus datos?</summary>

Que el primero que lo calcula lo guarda para todos: el resto ve **los datos de otro usuario** hasta que caduque. La clave tiene que incluir al usuario (o al hogar): `dashboard:u{usuario_id}` (§4).
</details>

<details>
<summary>2. Funciona en local con <code>runserver</code>, pero en producción (4 procesos) a veces se ven datos viejos tras invalidar. ¿Qué sospechas?</summary>

`LocMemCache`: cada proceso tiene su propia *cache* y el `delete()` solo borra la del proceso que lo ejecuta. Hace falta una *cache* compartida: Redis.
</details>

<details>
<summary>3. Invalidas con <code>post_save</code>, pero el <i>dashboard</i> sigue mostrando datos viejos tras un <code>Prestamo.objects.filter(...).update(...)</code>. ¿Por qué?</summary>

`update()` va directo a SQL y no dispara *signals*: nadie invalida. O invalidas a mano después del `update()`, o aceptas el dato viejo hasta el TTL.
</details>

<details>
<summary>4. ¿Qué es un <i>cache stampede</i> y cómo lo evitas?</summary>

Una clave muy leída caduca y muchas *requests* la encuentran vacía a la vez: todas recalculan lo mismo y saturan la base de datos. Se evita con un *lock* (`cache.add()`: solo una recalcula), con TTL con algo de aleatoriedad (*jitter*) o recalculando en segundo plano antes de que caduque (§6).
</details>

> **Ahora sí, el detalle.** Qué cachear y qué no (§1), Redis como *backend* (§2), la API de *low-level cache* y `get_or_set` (§3), diseño de claves y versionado (§4), estrategias de *invalidation* (§5), estampida y datos obsoletos (§6), y la *cache* por *view*, por fragmento y HTTP (§7-9).

---

## 1. Cuándo cachear

Cachea lo que es **caro de calcular** y **se lee mucho más de lo que cambia**:

| Buen candidato | Mal candidato |
|---|---|
| Estadísticas del *dashboard* | El saldo de una cuenta (debe ser exacto al instante) |
| Catálogo público, géneros, categorías | Datos que cambian en cada *request* |
| *Responses* de APIs externas lentas o con cuota | Datos distintos por usuario sin incluir el usuario en la clave |
| Resultados de cálculos pesados | Algo que ya es rápido (una *query* por *index*) |

> "Hay dos cosas difíciles en informática: invalidar la *cache* y poner nombres." La parte fácil es guardar; la difícil es **saber cuándo borrar**.

---

## 2. Configurar Redis

```bash
docker compose up -d redis
uv add "redis[hiredis]"
```

```python
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://localhost:6379/1"),
        "KEY_PREFIX": "biblioteca",
        "TIMEOUT": 300,               # por defecto 5 minutos
    },
}
```

Otros *backends*: `LocMemCache` (memoria del proceso; por defecto; **no se comparte** entre procesos ni servidores), `DatabaseCache`, `FileBasedCache`, `DummyCache` (no cachea: útil en *tests*). En producción con varios procesos, **Redis**.

> Usa bases de datos de Redis distintas para cosas distintas: `/0` para Celery (si usas Redis como *result backend*), `/1` para la *cache*, `/2` para Channels. Así un `FLUSHDB` de la *cache* no borra las *tasks*.

---

## 3. *Low-level cache* (la más útil)

```python
from django.core.cache import cache

cache.set("estadisticas:prestamos", datos, timeout=600)
datos = cache.get("estadisticas:prestamos")              # None si no existe o caducó
datos = cache.get("x", default={})
cache.delete("estadisticas:prestamos")
cache.get_many(["a", "b"]); cache.set_many({"a": 1, "b": 2})
cache.incr("contador:visitas")                           # atómico en Redis
cache.add("bloqueo:importacion", 1, timeout=60)          # solo si NO existe → True/False (cerrojo simple)
cache.touch("clave", timeout=600)                        # renueva la caducidad
cache.clear()                                            # ⚠️ borra TODO
```

### El *pattern* *cache-aside* con `get_or_set`

```python
def estadisticas_prestamos() -> dict:
    return cache.get_or_set("estadisticas:prestamos", _calcular_estadisticas, timeout=600)

def _calcular_estadisticas() -> dict:
    return {
        "activos": Prestamo.objects.activos().count(),
        "vencidos": Prestamo.objects.vencidos().count(),
        "por_mes": list(Prestamo.objects.annotate(mes=TruncMonth("fecha_inicio"))
                         .values("mes").annotate(total=Count("id")).order_by("mes")),
    }
```

Pasar una **función** (no su resultado) hace que solo se calcule si no está en *cache*.

> ⚠️ `cache.get(clave)` devuelve `None` tanto si la clave no existe como si guardaste `None`. `get_or_set` lo resuelve por ti (distingue los dos casos por dentro: un cálculo que da `None` se hace una vez, no en cada llamada). Si usas `get` a mano, como `con_cerrojo` (§6), o no guardes `None` (guarda `{}` o `0`) o pásale un centinela como valor por defecto:
>
> ```python
> FALTA = object()
> valor = cache.get(clave, FALTA)
> if valor is FALTA:      # no está (si guardaste None, valor es None, no FALTA)
>     ...
> ```

### Qué se puede guardar

Cualquier cosa que se pueda *serializar* con `pickle`: dicts, listas, objetos de *model*… Pero **guarda datos simples** (dicts, listas, `values()`), no *model instances* ni *QuerySets*:
- Un objeto de *model* cacheado arrastra su *state* (y un cambio de *model* puede romper la *deserialization*).
- Un `QuerySet` sin evaluar no tiene datos: guarda `list(qs.values(...))`.

---

## 4. Diseño de claves

```python
def clave_libros_autor(autor_id: int, pagina: int) -> str:
    return f"libros:autor:{autor_id}:p{pagina}"

def clave_dashboard(usuario_id: int, mes: str) -> str:
    return f"dashboard:u{usuario_id}:{mes}"        # ⚠️ datos por usuario → el usuario en la clave
```

- **Incluye todo lo que hace variar el resultado**: usuario, idioma, filtros, página.
- Prefijo por tipo (`libros:`, `dashboard:`) para poder razonar sobre ellas.
- Claves cortas y sin espacios.

### Versionado para invalidar en bloque

Borrar todas las claves `libros:autor:7:p*` no es trivial (Redis tiene `SCAN`, pero el *framework* no lo expone). Truco: una **versión** guardada en *cache* que forma parte de la clave:

```python
def version_catalogo() -> int:
    return cache.get_or_set("version:catalogo", 1, timeout=None)

def clave_listado(filtros: str) -> str:
    return f"catalogo:v{version_catalogo()}:{filtros}"

def invalidar_catalogo():
    try:
        cache.incr("version:catalogo")      # todas las claves antiguas quedan inaccesibles y caducarán solas
    except ValueError:
        cache.set("version:catalogo", 1, timeout=None)
```

Con datos: con la versión 3 lees `catalogo:v3:q=dune`. Alguien edita un libro → `incr` → versión 4. La siguiente lectura busca `catalogo:v4:q=dune`: *miss*, recalcula. Las `v3:*` siguen en Redis, pero nadie las pide y caducan por su TTL.

- `incr` lanza `ValueError` si la clave no existe (Redis reiniciado, *cache* vaciada): por eso el `except`.
- El precio: un `get` más por lectura, el de la versión.

---

## 5. *Invalidation*

| Estrategia | Cómo | Cuándo |
|---|---|---|
| **Caducidad (TTL)** | `timeout=` | Datos que pueden estar unos minutos desactualizados |
| **Invalidar al escribir** | Borrar la clave en el *service* o en un *signal* | Cuando debe verse el cambio al instante |
| **Versionado** | Incrementar una versión | Invalidar muchas claves relacionadas |
| **Escribir al actualizar** (*write-through*) | Recalcular y guardar al cambiar | Datos muy leídos que no pueden esperar al recálculo |

Con *signals* (módulo 15):

```python
@receiver([post_save, post_delete], sender=Prestamo, dispatch_uid="cache_estadisticas")
def invalidar_estadisticas(sender, **kwargs):
    transaction.on_commit(lambda: cache.delete("estadisticas:prestamos"))
```

> `on_commit` también aquí: si invalidas antes del `COMMIT`, otra *request* puede volver a llenar la *cache* con los datos **anteriores** justo antes de que se confirme el cambio (*race condition*). Paso a paso:

| | *Request* A (crea un préstamo) | *Request* B (lee el *dashboard*) |
|---|---|---|
| 1 | `INSERT` del préstamo, aún sin `COMMIT` | |
| 2 | `cache.delete("estadisticas:prestamos")` | |
| 3 | | *Miss*: calcula, y **aún no ve el `INSERT`** de A |
| 4 | | `cache.set(...)` con `activos=0` |
| 5 | `COMMIT` | |

Resultado: la *cache* dice 0 hasta que caduque. Con `on_commit`, el `delete` va después del paso 5, y B ya ve el préstamo.

---

## 6. Problemas clásicos

### Estampida (*cache stampede*)

La clave caduca y 50 *requests* a la vez la encuentran vacía y recalculan lo mismo: la base de datos se satura. `get_or_set` no lo evita, porque no bloquea: si las 50 ven el *miss* a la vez, las 50 ejecutan `calcular`. Para claves baratas da igual; para una clave **muy leída y cara**, usa un cerrojo:

```python
# core/cache.py
import time

from django.core.cache import cache


def con_cerrojo(clave: str, calcular, timeout: int = 600, espera: float = 0.1, intentos: int = 50):
    """Cache-aside con cerrojo: si la clave falta, solo UN proceso recalcula; el resto espera."""
    valor = cache.get(clave)
    if valor is not None:
        return valor
    for _ in range(intentos):
        if cache.add(f"lock:{clave}", 1, timeout=30):  # solo uno consigue el cerrojo
            try:
                valor = calcular()
                cache.set(clave, valor, timeout)
            finally:
                cache.delete(f"lock:{clave}")
            return valor
        time.sleep(espera)  # los demás esperan y vuelven a mirar
        valor = cache.get(clave)
        if valor is not None:
            return valor
    return calcular()  # el que tenía el cerrojo murió: no te quedes colgado
```

El bucle importa: si los demás miraran **una sola vez** tras 100 ms y el cálculo tardara 200 ms, todos acabarían recalculando igualmente.

Otras: TTL con algo de aleatoriedad (*jitter*: `timeout=600 + random.randint(0, 60)`) para que no caduque todo a la vez, o **recalcular en segundo plano** con Celery Beat antes de que caduque (una entrada más en `CELERY_BEAT_SCHEDULE`, módulo 26 §15).

### Datos obsoletos (*stale data*) tras desplegar

Si cambias la forma de lo que guardas, el código nuevo leerá datos con la forma vieja. Cambia el prefijo o la versión de la clave en el *deployment* (`KEY_PREFIX` o un sufijo `:v2`).

---

## 7. *Per-view cache*

```python
from django.views.decorators.cache import cache_page

@cache_page(60 * 15)                    # 15 minutos
def catalogo_publico(request): ...

# en urls.py
path("catalogo/", cache_page(60 * 15)(CatalogoView.as_view())),
```

- La clave incluye la URL completa (con la *query string*).
- **No varía por usuario por defecto**: no la uses en *views* que dependen de quién está logueado, o añade `@vary_on_cookie` / `@vary_on_headers("Authorization")`: añaden la *header* `Vary` a la *response*, y `cache_page` mete el valor de esa *header* de la *request* en la clave (cada *cookie*, cada usuario, tiene su entrada). Funciona, pero multiplica las entradas: para datos por usuario es mejor la *low-level cache* con el usuario en la clave.
- Es difícil de invalidar antes de tiempo (la clave la genera Django). Úsala para contenido público que puede estar unos minutos desactualizado.

## 8. *Template fragment caching*

```django
{% load cache %}
{% cache 600 resumen_socio socio.pk %}
  … HTML caro de generar …
{% endcache %}
```

`600` son los segundos; `resumen_socio`, el nombre del fragmento; `socio.pk`, lo que hace variar el contenido (entra en la clave, igual que en el §4). Con Angular solo lo usarás en emails o PDF caros.

## 9. *HTTP caching* (en el navegador y en *proxies*)

Complementa a la de servidor: si el navegador ya tiene la *response*, la *request* ni llega. Hay dos mecanismos:

- **`max_age`** (`Cache-Control: max-age=300`): durante 5 minutos el navegador usa su copia **sin preguntar**.
- **Validación**, cuando caduca o no hay `max_age`. La primera *request* recibe un 200 con `Last-Modified: …` (o `ETag: "abc"`). En la siguiente, el navegador añade `If-Modified-Since` (o `If-None-Match: "abc"`). Django ejecuta **solo** la función de comprobación (una *query* barata) y, si no ha cambiado, responde `304 Not Modified` sin cuerpo. Te ahorras la *view* y el ancho de banda, no la *request*.

```python
from django.views.decorators.cache import cache_control
from django.views.decorators.http import condition

@cache_control(public=True, max_age=300)
def generos(request): ...

def ultima_modificacion(request, pk):
    return Libro.objects.filter(pk=pk).values_list("actualizado", flat=True).first()

@condition(last_modified_func=ultima_modificacion)
def detalle_libro(request, pk): ...      # responde 304 Not Modified si no ha cambiado

# con ETag: una función que devuelva una cadena que cambie cuando cambie el libro
@condition(etag_func=lambda request, pk: str(ultima_modificacion(request, pk)))
def detalle_libro_etag(request, pk): ...
```

DRF y Angular sacarán partido de esto con los ETag (módulos 39 y 52).

---

## ❌ Errores típicos

- Cachear datos por usuario con una clave que no incluye el usuario (un usuario ve datos de otro).
- `cache_page` en *views* autenticadas.
- Cachear *QuerySets* sin evaluar u objetos de *model*.
- Invalidar dentro de la *transaction* en vez de con `on_commit`.
- `LocMemCache` en producción con varios procesos (cada uno con su *cache* distinta).
- Cachear sin medir: añadir complejidad a algo que ya era rápido.

---

## 🏋️ Ejercicio

1. Configura Redis como *cache* y como *backend* de *sessions* (`cached_db`, módulo 13).
2. Cachea `estadisticas_prestamos()` con `get_or_set` e invalídala con *signals* al crear o devolver préstamos.
3. Implementa el versionado del catálogo y úsalo en la lista JSON de libros con filtros.
4. Usa `redis-cli` (`docker compose exec redis redis-cli`) para ver las claves (`KEYS biblioteca*`) y su TTL (`TTL clave`).
5. Simula una estampida con 50 *threads* y compara el número de cálculos con y sin `con_cerrojo`.

<details>
<summary>Solución</summary>

**1. Redis como *cache* y *sessions*** (`uv add "redis[hiredis]"`, `docker compose up -d redis`):

```python
# base.py
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://localhost:6379/1"),
        "KEY_PREFIX": "biblioteca",
        "TIMEOUT": 300,
    },
}
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"  # lee de Redis, persiste en la BD
```

Los *tests* no deben depender de Redis ni verse entre sí: *cache* en memoria y vaciada en cada *test*.

```python
# config/settings/test.py (añade)
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
```

```python
# conftest.py — fixtures compartidas por todos los tests
import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def cache_limpia():
    """Cada test empieza con la caché vacía (módulo 23): sin esto, un test ve lo que dejó otro."""
    cache.clear()
    yield
    cache.clear()
```

**2. Estadísticas cacheadas e invalidadas.** El *service* y un *receiver* que se conecta en `ready()`:

```python
# prestamos/estadisticas.py — estadísticas cacheadas (módulo 23)
from django.core.cache import cache
from django.db.models import Count
from django.db.models.functions import TruncMonth

from .models import Prestamo

CLAVE_ESTADISTICAS = "estadisticas:prestamos"


def estadisticas_prestamos() -> dict:
    return cache.get_or_set(CLAVE_ESTADISTICAS, _calcular_estadisticas, timeout=600)


def _calcular_estadisticas() -> dict:
    por_mes = (
        Prestamo.objects.annotate(mes=TruncMonth("fecha_inicio"))
        .values("mes")
        .annotate(total=Count("id"))
        .order_by("mes")
    )
    return {
        "activos": Prestamo.objects.activos().count(),
        "vencidos": Prestamo.objects.vencidos().count(),
        "por_mes": [{"mes": f["mes"].date().isoformat(), "total": f["total"]} for f in por_mes],
    }


def invalidar_estadisticas() -> None:
    cache.delete(CLAVE_ESTADISTICAS)
```

```python
# prestamos/receptores.py — invalidar la caché al cambiar préstamos (módulo 23)
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .estadisticas import invalidar_estadisticas
from .models import Prestamo


@receiver([post_save, post_delete], sender=Prestamo, dispatch_uid="cache_estadisticas")
def invalidar_al_cambiar(sender, **kwargs):
    # on_commit: si borras antes del COMMIT, otra petición puede rellenar la caché con datos viejos
    transaction.on_commit(invalidar_estadisticas)
```

```python
# prestamos/apps.py
class PrestamosConfig(AppConfig):
    name = "prestamos"

    def ready(self):
        from . import receptores  # noqa: F401
```

> ⚠️ `marcar_vencidos` (módulo 19) usa `update()`, que **no** dispara *signals*: las estadísticas quedarán desactualizadas hasta que caduquen (10 min). Si eso no vale, llama a `invalidar_estadisticas()` al final del *command*.

**3. Versionado del catálogo.** Las utilidades de versión van junto a `con_cerrojo` en `core/cache.py`:

```python
# core/cache.py (añade)
def obtener_version(nombre: str) -> int:
    return cache.get_or_set(f"version:{nombre}", 1, timeout=None)


def subir_version(nombre: str) -> None:
    try:
        cache.incr(f"version:{nombre}")  # las claves con la versión antigua quedan inaccesibles
    except ValueError:  # no existía (Redis reiniciado, caché vaciada)
        cache.set(f"version:{nombre}", 1, timeout=None)
```

La *view* JSON del módulo 04 guarda el **diccionario** ya calculado; los filtros se ordenan para que `?q=a&desde=2000` y `?desde=2000&q=a` compartan clave:

```python
# catalogo/views.py
from urllib.parse import urlencode

from django.core.cache import cache

from core.cache import obtener_version


class LibroListJSON(JSONResponseMixin, FiltrosLibroMixin, BaseListView):
    paginate_by = 20

    def get(self, request, *args, **kwargs):
        filtros = urlencode(sorted(request.GET.items()))
        clave = f"catalogo:v{obtener_version('catalogo')}:libros:{filtros}"
        datos = cache.get(clave)
        if datos is None:
            self.object_list = self.get_queryset()
            datos = self.get_data(self.get_context_data())
            cache.set(clave, datos, timeout=600)
        return JsonResponse(datos)

    def get_data(self, context): ...  # igual que antes
```

```python
# catalogo/signals.py (añade; importa subir_version, post_delete y transaction)
@receiver([post_save, post_delete], sender=Libro, dispatch_uid="libro_invalida_catalogo")
@receiver([post_save, post_delete], sender=Autor, dispatch_uid="autor_invalida_catalogo")
@receiver(m2m_changed, sender=Libro.autores.through, dispatch_uid="autoria_invalida_catalogo")
def invalidar_catalogo(sender, **kwargs):
    if kwargs.get("action", "post_").startswith("pre_"):  # m2m_changed avisa antes y después
        return
    transaction.on_commit(lambda: subir_version("catalogo"))
```

**4. `redis-cli`:**

```bash
uv run python manage.py shell -c "from prestamos.estadisticas import estadisticas_prestamos; estadisticas_prestamos()"
docker compose exec redis redis-cli -n 1        # -n 1: la base de datos /1 de la caché
127.0.0.1:6379[1]> KEYS biblioteca*
1) "biblioteca:1:estadisticas:prestamos"        # prefijo : versión de Django : tu clave
2) "biblioteca:1:version:catalogo"
127.0.0.1:6379[1]> TTL biblioteca:1:estadisticas:prestamos
(integer) 594
127.0.0.1:6379[1]> TTL biblioteca:1:version:catalogo
(integer) -1                                     # timeout=None: sin caducidad
```

(`KEYS` recorre todo Redis: bien en desarrollo, nunca en producción; allí, `SCAN`.)

**5 y *tests*.** La estampida se simula con una `Barrier` para que los 50 *threads* lleguen a la vez con la *cache* vacía:

```python
"""Ejercicio del módulo 23: caché de estadísticas, versionado del catálogo y estampida."""

import threading
import time
from datetime import timedelta

import pytest
import redis
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Libro
from core.cache import con_cerrojo
from prestamos.estadisticas import CLAVE_ESTADISTICAS, estadisticas_prestamos
from prestamos.models import Prestamo
from prestamos.services import devolver
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def libro():
    return Libro.objects.create(titulo="Dune", isbn="9788497593793")


@pytest.fixture
def socio():
    return Usuario.objects.create_user("ana@example.com")


def prestar(libro, socio, codigo, dias=21):
    ejemplar = Ejemplar.objects.create(libro=libro, codigo=codigo)
    return Prestamo.objects.create(
        ejemplar=ejemplar, socio=socio, fecha_limite=timezone.now() + timedelta(days=dias)
    )


# ── 2. Estadísticas: get_or_set + invalidación con signals ──
def test_estadisticas_se_cachean(django_assert_num_queries, libro, socio):
    prestar(libro, socio, "D1")
    with django_assert_num_queries(3):  # activos, vencidos, por_mes
        primera = estadisticas_prestamos()
    with django_assert_num_queries(0):  # de la caché
        assert estadisticas_prestamos() == primera
    assert primera["activos"] == 1
    assert primera["por_mes"][0]["total"] == 1


def test_crear_y_devolver_invalidan(django_capture_on_commit_callbacks, libro, socio):
    assert estadisticas_prestamos()["activos"] == 0
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = prestar(libro, socio, "D1")
    assert cache.get(CLAVE_ESTADISTICAS) is None  # borrada al confirmar
    assert estadisticas_prestamos()["activos"] == 1

    with django_capture_on_commit_callbacks(execute=True):
        devolver(prestamo)
    assert estadisticas_prestamos()["activos"] == 0


def test_sin_commit_no_se_invalida(django_capture_on_commit_callbacks, libro, socio):
    estadisticas_prestamos()
    with django_capture_on_commit_callbacks(execute=False):
        prestar(libro, socio, "D1")
    assert cache.get(CLAVE_ESTADISTICAS) is not None  # hasta el COMMIT, nada


# ── 3. Versionado del catálogo ──
def test_listado_cacheado_por_filtros_e_invalidado(client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        dune = Libro.objects.create(titulo="Dune", isbn="9788497593793")
        dune.autores.add(Autor.objects.create(nombre="Frank Herbert", slug="herbert"))
    url = reverse("catalogo:lista_libros_cbv")

    with CaptureQueriesContext(connection) as consultas:
        assert client.get(url).json()["count"] == 1
    assert len(consultas) > 0
    with CaptureQueriesContext(connection) as consultas:
        assert client.get(url).json()["count"] == 1
    assert len(consultas) == 0  # misma URL → caché
    with CaptureQueriesContext(connection) as consultas:
        client.get(url, {"q": "dune"})
    assert len(consultas) > 0  # otros filtros → otra clave

    with django_capture_on_commit_callbacks(execute=True):
        Libro.objects.create(titulo="Hyperion", isbn="9788498003253")
    assert client.get(url).json()["count"] == 2  # nueva versión → recalcula

    with django_capture_on_commit_callbacks(execute=True):
        Autor.objects.filter(slug="herbert").update(nombre="F. Herbert")  # update(): sin signals
    assert "Frank Herbert" in str(client.get(url).json())  # ⚠️ la caché no se ha enterado

    with django_capture_on_commit_callbacks(execute=True):
        autor = Autor.objects.get(slug="herbert")
        autor.save()  # save() sí dispara post_save → nueva versión
    assert "F. Herbert" in str(client.get(url).json())


def test_orden_de_parametros_no_duplica_claves(client):
    url = reverse("catalogo:lista_libros_cbv")
    client.get(url + "?q=a&desde=2000")
    with CaptureQueriesContext(connection) as consultas:
        client.get(url + "?desde=2000&q=a")
    assert len(consultas) == 0


# ── 5. Estampida ──
def simular_estampida(obtener, hilos=50) -> int:
    calculos = 0
    candado = threading.Lock()

    def calcular():
        nonlocal calculos
        with candado:
            calculos += 1
        time.sleep(0.2)  # una consulta lenta
        return {"total": 42}

    barrera = threading.Barrier(hilos)

    def peticion():
        barrera.wait()  # todos a la vez, con la caché vacía
        assert obtener("estampida", calcular) == {"total": 42}

    trabajadores = [threading.Thread(target=peticion) for _ in range(hilos)]
    for t in trabajadores:
        t.start()
    for t in trabajadores:
        t.join()
    return calculos


def sin_cerrojo(clave, calcular):
    valor = cache.get(clave)
    if valor is None:
        valor = calcular()
        cache.set(clave, valor, 600)
    return valor


def test_estampida_con_y_sin_cerrojo():
    sin = simular_estampida(sin_cerrojo)
    cache.clear()
    con = simular_estampida(con_cerrojo)
    print(f"\nsin cerrojo: {sin} cálculos · con cerrojo: {con}")
    assert sin > 10
    assert con == 1


# ── 1 y 4. Redis de verdad (se salta si no está levantado) ──
def redis_disponible() -> bool:
    try:
        return redis.Redis.from_url("redis://localhost:6379/1").ping()
    except redis.ConnectionError:
        return False


@pytest.mark.skipif(not redis_disponible(), reason="docker compose up -d redis")
def test_redis_real_prefijo_y_ttl(settings):
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://localhost:6379/1",
            "KEY_PREFIX": "biblioteca-test",
        }
    }
    from django.core.cache import cache as cache_redis

    cache_redis.set("estadisticas:prestamos", {"activos": 1}, timeout=600)
    r = redis.Redis.from_url("redis://localhost:6379/1")
    (clave,) = r.keys("biblioteca-test*")
    assert clave == b"biblioteca-test:1:estadisticas:prestamos"  # prefijo:versión:clave
    assert 590 < r.ttl(clave) <= 600
    cache_redis.delete("estadisticas:prestamos")


def test_sesiones_en_cache_con_respaldo_en_bd():
    assert settings.SESSION_ENGINE == "django.contrib.sessions.backends.cached_db"
```

```bash
uv run pytest prestamos/tests/test_cache.py -s
# sin cerrojo: 50 cálculos · con cerrojo: 1
```

Fíjate en el *test* del catálogo: un `update()` no avisa a nadie y la *cache* sigue sirviendo el nombre viejo; un `save()` sí. Es la misma limitación de los *signals* del módulo 15.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué datos cachearías y cuáles no?
2. ¿Cómo invalidarías la *cache* de las estadísticas cuando cambia un préstamo?
3. ¿Qué es un *cache stampede* y cómo lo evitas?
4. ¿Por qué `cache_page` es peligroso en *views* autenticadas?
5. ¿Por qué Redis y no `LocMemCache` en producción?
