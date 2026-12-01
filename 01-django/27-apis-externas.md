# 27 · Consumir APIs externas

> **Objetivo:** integrar servicios de terceros (Open Library, una API de IA, un banco) como lo haría un equipo profesional: un ***client* por servicio**, *timeouts*, *retries* con *backoff*, *circuit breaker*, *cache* de *responses*, secretos en el entorno, *webhooks* entrantes verificados y *tests* sin red.
>
> **Documentación oficial:** [HTTPX](https://www.python-httpx.org/) · [Timeouts en HTTPX](https://www.python-httpx.org/advanced/timeouts/) · [Tenacity](https://tenacity.readthedocs.io/) · [respx (mocks para httpx)](https://lundberg.github.io/respx/) · [Open Library API](https://openlibrary.org/developers/api)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de httpx ni de tenacity: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Gastos manda la foto de cada ticket a una API de IA para leerlo. La primera versión es una línea: `requests.post(url, json=datos).json()`. Funciona en tu máquina. En producción, un mes después:

1. **Un día la API tarda 10 minutos en contestar.** `requests` no tiene *timeout* por defecto: tus *workers* se quedan colgados esperando y dejan de procesar nada más.
2. **Otro día devuelve un 503 durante 20 segundos.** Cada ticket de esos 20 s falla para siempre, aunque bastaba con volver a intentarlo un poco después.
3. **Otro día se cae una hora.** Ahora tu código **reintenta** cada ticket con todas sus fuerzas: cientos de llamadas a un servicio que ya sabes que no contesta, y los *workers* atascados esperando.
4. **El proveedor cambia un campo del JSON.** Tu código lo leía en cinco sitios distintos: `KeyError` en cinco sitios.
5. **Los *tests* llaman a la API de verdad**: lentos, inestables y gastando cuota.
6. **Otro día no falla: solo va lento.** Cada llamada tarda 7 s y, con un pico, todos los *workers* están esperando a la misma API.

Ninguno es un *bug* de tu lógica. Son la **red**, que es lenta, falla y cambia. Este módulo pone una **capa** para cada fallo: un ***client*** por servicio que esconde HTTP al resto del código, un ***timeout*** para no esperar para siempre, ***retries*** con ***backoff*** para los fallos momentáneos, un ***circuit breaker*** para las caídas largas, *cache* para no preguntar dos veces y ***mocks*** (respx) para los *tests*.

### La idea en una imagen (1): una capa para cada fallo

![Una llamada atraviesa circuit breaker, cache, retry y httpx con timeout antes de llegar a la API externa](img/27-capas.svg)

- **El *client*** (`OpenLibraryClient`) es la frontera. Dentro hay HTTP, JSON y códigos de estado; fuera solo salen un objeto validado (`DatosLibro`) o **una excepción propia**: `OpenLibraryNoDisponible` si el servicio está mal (merece reintentar) y `OpenLibraryError` si el dato o la respuesta no sirven (reintentar no lo arregla). Si la API cambia, se arregla en un sitio.
- **No todo error merece un *retry*.** Un 503, un 429 o un *timeout* son ***transient errors***: mañana (o en un segundo) puede ir bien. Un 400 o un 404 son errores de datos: repetirlos no cambia nada y solo carga más al proveedor.
- ***Backoff* exponencial con *jitter***: cada espera es más larga que la anterior (0,5 s, 1 s, 2 s…) y con algo de azar, para que mil *tasks* no reintenten todas en el mismo milisegundo (*thundering herd*).

### La idea en una imagen (2): el *circuit breaker*

![El circuit breaker pasa de CLOSED a OPEN tras 5 fallos seguidos; tras el enfriamiento pasa a HALF-OPEN y una llamada de prueba decide si cierra o vuelve a abrir](img/27-circuit-breaker.svg)

La analogía está en tu cuadro eléctrico: **el diferencial salta** cuando algo va mal, y durante un rato no hay corriente aunque le des al interruptor. Así no quemas nada insistiendo. El *circuit breaker* hace lo mismo con una API caída: tras N fallos seguidos, **las llamadas fallan al instante sin salir a la red**, y la *task* se reprograma para más tarde. Pasado el enfriamiento, **una** llamada de prueba (*half-open*) decide si el circuito se cierra o vuelve a abrirse.

| | *Retry* | *Circuit breaker* |
|---|---|---|
| Para qué fallo | Momentáneo (un 503 suelto) | Largo (la API lleva caída 10 min) |
| Qué hace | Vuelve a llamar, esperando cada vez más | **Deja de llamar** durante un tiempo |
| Ámbito | Una llamada | **Todas** las llamadas de todos los *workers* (estado en Redis) |
| Si lo usas solo… | Ante una caída larga, multiplica la carga | Ante un fallo suelto, se rinde demasiado pronto |

Se complementan: el *retry* dentro de cada llamada, el *circuit breaker* alrededor.

### Pruébalo: *retries* solo para lo transitorio, sin red

Una API falsa con `httpx.MockTransport` (viene con httpx): devuelve 503, 503 y luego 200. Y un ISBN que no existe (404).

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/27-apis/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `cliente_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala httpx y tenacity solo para esa ejecución. No sale nada a la red (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/27-apis && cd ~/cursos/labs/27-apis
# crea cliente_lab.py con el código de abajo
uv run --with httpx --with tenacity python cliente_lab.py
```

```python
# cliente_lab.py — timeout, retries solo para errores transitorios y backoff, sin red
import time
import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

llamadas = []
def api_falsa(request):                      # simula Open Library: 503, 503 y por fin 200
    llamadas.append(request.url.path)
    if "0000" in request.url.path:
        return httpx.Response(404)           # ese ISBN no existe
    if len(llamadas) < 3:
        return httpx.Response(503)           # caída momentánea
    return httpx.Response(200, json={"title": "Dune"})

http = httpx.Client(base_url="https://openlibrary.test", timeout=httpx.Timeout(8.0, connect=3.0),
                    transport=httpx.MockTransport(api_falsa))   # en real: sin transport

def es_transitorio(exc):
    if isinstance(exc, httpx.TransportError):                  # timeout, conexión rechazada…
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {429, 502, 503, 504}

@retry(retry=retry_if_exception(es_transitorio), wait=wait_exponential(multiplier=0.2),
       stop=stop_after_attempt(4), reraise=True)
def get(ruta):
    r = http.get(ruta)
    r.raise_for_status()                     # 4xx/5xx → HTTPStatusError
    return r.json()

inicio = time.perf_counter()
print(get("/isbn/9780441172719.json"), f"· {len(llamadas)} intentos · {time.perf_counter() - inicio:.1f} s")
llamadas.clear()
try:
    get("/isbn/9780000000000.json")
except httpx.HTTPStatusError as e:
    print(f"{e.response.status_code} · {len(llamadas)} intento(s)")
```

```text
{'title': 'Dune'} · 3 intentos · 0.6 s
404 · 1 intento(s)
```

Lo que tienes que ver:

- **Dos 503 seguidos y el usuario ni se entera**: tenacity reintenta esperando 0,2 s y luego 0,4 s (*backoff*), y a la tercera sale bien.
- **El 404 se intenta una sola vez**: `es_transitorio` dice que no merece la pena. Es **la decisión más importante** de un *retry*.
- **Rómpelo a propósito:** borra `retry=retry_if_exception(es_transitorio), ` y vuelve a ejecutar. Ahora sale `404 · 4 intento(s)`: estás martilleando al proveedor por un libro que no existe. Multiplica eso por 5.000 libros.
- `MockTransport` es la misma idea que respx en los *tests* del §9: **el código no cambia, solo el *transport***. Ningún *test* toca la red.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Un *client* por servicio | HTTP y el formato del proveedor, en un solo sitio | `httpx.get` repartido por el código; un cambio en la API rompe cinco sitios |
| Excepción propia (`OpenLibraryError`) | El resto del código no conoce httpx | Las *views* y *tasks* capturan `httpx.HTTPStatusError`, `KeyError`… |
| `timeout` | Una API colgada no te cuelga a ti | Un *worker* de gunicorn o Celery bloqueado indefinidamente |
| *Retry* solo de *transient errors* | Los fallos momentáneos se arreglan solos | O se pierden datos por un 503 suelto, o reintentas 4xx sin sentido |
| *Backoff* + *jitter* | Esperas crecientes y repartidas | Atacas al servicio justo cuando intenta recuperarse |
| *Circuit breaker* | Una caída larga no atasca a todos los *workers* | Miles de llamadas inútiles, *timeouts* en cadena |
| *Bulkhead* (compartimento por servicio) | Un servicio **lento** solo ocupa sus plazas, no las de todos | Un pico de peticiones deja cientos de llamadas colgadas y la app entera deja de responder |
| *Cache* (también negativa) | No preguntar dos veces lo mismo; ahorra cuota | Superas el *rate limit* del proveedor |
| Validar la respuesta (*parsing* defensivo) | El JSON raro se detecta al entrar | Basura guardada en tu BD |
| Firma HMAC en los *webhooks* | Solo el proveedor real puede llamarte | Cualquiera puede inventarse un "pago confirmado" |
| respx / `MockTransport` | *Tests* rápidos, deterministas y sin red | *Tests* lentos, inestables, que gastan cuota |

### Dónde lo verás en Gastos

- **`tickets/ia.py`** (módulo 74): `ClienteIA`, el *client* de la API de IA. Lleva su *timeout*, convierte los errores de red en `ErrorTransitorioIA` y valida la respuesta con *serializers* de DRF (`DatosTicketSerializer`): si la IA devuelve algo inservible, `ErrorRespuestaIA`.
- **`core/circuito.py`** (módulo 74): el mismo `CircuitBreaker` de este módulo, con el estado en Redis.
- **`tickets/tasks.py`** (módulo 74): los *retries* los hace Celery (`autoretry_for=(ErrorTransitorioIA, CircuitoAbierto)` con `retry_backoff`), y `rate_limit="30/m"` respeta la cuota del proveedor.
- **`tickets/tests/test_ia.py`**: los *tests* del *client* con respx, sin llamar nunca a la IA real.
- **La cola `ocr` y su *worker* propio** (`worker-ocr` en `compose.prod.yaml`, módulos 74 y 83): el *bulkhead* de §4b en su forma de Celery. El OCR y la IA, lentos y dependientes de un proveedor, nunca ocupan los *workers* que envían emails o importan extractos. El asistente (Parte 7) tiene la suya por lo mismo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. La API devuelve <code>422 Unprocessable Entity</code>. ¿Reintentas?</summary>

No. Es un 4xx: el problema está en lo que enviaste. Repetirlo dará el mismo 422. Registra el error y márcalo para revisión (en Gastos, el ticket pasa a "revisar").
</details>

<details>
<summary>2. ¿Por qué el contador del <i>circuit breaker</i> está en Redis y no en una variable de Python?</summary>

Porque tienes varios procesos (*workers* de Celery, procesos de gunicorn). Una variable solo la ve su proceso: cada uno tendría que descubrir la caída por su cuenta. En Redis, cuando uno abre el circuito, **todos** dejan de llamar.
</details>

<details>
<summary>3. Mil <i>tasks</i> fallan a la vez por un 503 y todas reintentan "dentro de 2 s". ¿Qué pasa y cómo lo evitas?</summary>

A los 2 s, mil llamadas a la vez contra un servicio que intenta levantarse: lo vuelves a tumbar (*thundering herd*). El *jitter* añade azar a cada espera para repartirlas en el tiempo.
</details>

<details>
<summary>4. Un banco te avisa por <i>webhook</i> de un pago. ¿Qué tres cosas haces?</summary>

Verificar la firma HMAC (con `hmac.compare_digest`), responder `200` enseguida y procesar en una *task*, y ser *idempotent* guardando el id del *event*: el banco reintentará si no respondes a tiempo, así que puede llegar dos veces.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: los principios (§1), httpx y sus *timeouts* (§2), un *client* completo con *retries*, *cache* y excepción propia (§3), el *circuit breaker* (§4), varias APIs en paralelo (§5), los *rate limits* (§6), los *webhooks* entrantes (§7), los secretos (§8) y los *tests* sin red con respx (§9).

---

## 1. Principios

1. **Nunca confíes en la red**: todo puede tardar, fallar, devolver basura o cambiar de formato.
2. **Aísla cada servicio en un *client*** (un módulo/clase): el resto del código no sabe que existe HTTP.
3. **Llamadas lentas → fuera de la *request*** (Celery, módulo 26). Si no hay más remedio que hacerlas en la *request*, *timeouts* cortos y un plan B.
4. **Valida lo que recibes** antes de guardarlo.
5. **Los secretos, en el entorno** (`.env`, *secrets manager*), nunca en el repositorio.

## 2. httpx: el *client* HTTP

`httpx` tiene la misma API que `requests`, pero además soporta **async** y HTTP/2. Usaremos siempre httpx.

```bash
uv add httpx tenacity
uv add --dev respx
```

```python
import httpx

r = httpx.get("https://openlibrary.org/isbn/9780441172719.json", timeout=5)
r.raise_for_status()            # lanza HTTPStatusError en 4xx/5xx
datos = r.json()
```

Con un `Client` reutilizas conexiones (*connection pooling*), configuras una vez *base URL*, *headers* y *timeouts*:

```python
cliente = httpx.Client(
    base_url="https://openlibrary.org",
    timeout=httpx.Timeout(10.0, connect=3.0),     # 3 s para conectar; 10 s para cada fase (read, write, pool)
    headers={"User-Agent": "Biblioteca/1.0 (contacto@biblioteca.example)"},
)
```

> ⚠️ **Sin *timeout*, una *request* puede quedarse colgada indefinidamente** y bloquear un *worker* de gunicorn o Celery. httpx pone 5 s por defecto (requests no pone ninguno), pero decídelo tú siempre.

## 3. Un *client* por servicio

```python
# catalogo/clients/openlibrary.py
import logging
from dataclasses import dataclass

import httpx
from django.conf import settings
from django.core.cache import cache
from tenacity import (retry, retry_if_exception, stop_after_attempt,
                      wait_exponential_jitter)

logger = logging.getLogger(__name__)


class OpenLibraryError(Exception):
    """Error al hablar con Open Library (el resto del código solo conoce esta excepción y su hija)."""


class OpenLibraryNoDisponible(OpenLibraryError):
    """El servicio está mal (timeout, red, 5xx, 429): lo único que merece un reintento o abrir el circuito.

    Un 4xx o una respuesta que no se entiende es un problema del dato: OpenLibraryError a secas.
    """


@dataclass(frozen=True)
class DatosLibro:
    isbn: str
    titulo: str
    autores: list[str]
    paginas: int | None
    anio: int | None


def _es_transitorio(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {429, 502, 503, 504}


class OpenLibraryClient:
    def __init__(self, http: httpx.Client | None = None):
        self.http = http or httpx.Client(
            base_url=settings.OPENLIBRARY_URL,
            timeout=httpx.Timeout(8.0, connect=3.0),
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )

    @retry(
        retry=retry_if_exception(_es_transitorio),
        wait=wait_exponential_jitter(multiplier=0.5, max=8),   # 0,5 s, 1 s, 2 s… + jitter
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def _get(self, ruta: str, **params) -> dict:
        r = self.http.get(ruta, params=params)
        r.raise_for_status()
        return r.json()

    def buscar_isbn(self, isbn: str) -> DatosLibro | None:
        clave = f"openlibrary:isbn:{isbn}"
        if (en_cache := cache.get(clave)) is not None:
            return en_cache or None                       # {} = "sabemos que no existe"
        try:
            datos = self._get(f"/isbn/{isbn}.json")
        except httpx.HTTPStatusError as exc:
            codigo = exc.response.status_code
            if codigo == 404:
                cache.set(clave, {}, timeout=60 * 60 * 24)  # caché negativa
                return None
            if codigo == 429 or codigo >= 500:
                raise OpenLibraryNoDisponible(f"Open Library respondió {codigo}") from exc
            raise OpenLibraryError(f"Open Library respondió {codigo}") from exc
        except httpx.HTTPError as exc:
            raise OpenLibraryNoDisponible("Open Library no responde") from exc
        except ValueError as exc:  # un 200 que no es JSON (una página de error en HTML)
            raise OpenLibraryError("Open Library dio una respuesta inesperada") from exc

        try:
            libro = self._parsear(isbn, datos)
        except (AttributeError, TypeError, ValueError) as exc:  # JSON válido, pero no un objeto
            raise OpenLibraryError("Open Library dio una respuesta inesperada") from exc
        cache.set(clave, libro, timeout=60 * 60 * 24 * 7)
        return libro

    @staticmethod
    def _parsear(isbn: str, datos: dict) -> DatosLibro:
        # Valida y normaliza: no confíes en que los campos existan
        anio = None
        if fecha := datos.get("publish_date"):
            digitos = "".join(c for c in fecha if c.isdigit())[-4:]
            anio = int(digitos) if len(digitos) == 4 else None
        return DatosLibro(
            isbn=isbn,
            titulo=str(datos.get("title", "")).strip()[:300],
            autores=[a.get("key", "") for a in datos.get("authors", [])],
            paginas=datos.get("number_of_pages") if isinstance(datos.get("number_of_pages"), int) else None,
            anio=anio,
        )
```

Lo que aporta esta estructura:

- **Excepciones propias**: la *view* o la *task* no necesitan conocer httpx, y saben qué hacer con cada una: `OpenLibraryNoDisponible` (*timeout*, red, 5xx, 429) se reintenta y cuenta para el *circuit breaker*; `OpenLibraryError` (un 4xx, un 200 con HTML o con una lista) no.
- ***Retries* solo para errores transitorios** (*transient errors*: red, 429, 5xx), con *exponential backoff* y *jitter*.
- ***Cache***, incluida la negativa (*negative caching*: un 404 no se vuelve a preguntar cada vez).
- ***Parsing* defensivo** a un objeto propio (`DatosLibro`): si la API cambia, se rompe en un solo sitio.
- ***Dependency injection* del *client* HTTP** (`http=`) para los *tests*.

> 💡 Para validar *responses* complejas puedes usar **Pydantic** (`DatosLibro.model_validate(json)`); o, ya que tienes DRF, un `Serializer` (módulo 33) como *validator* de entrada.

## 4. *Circuit breaker*

Si un servicio está caído, reintentar en **cada** *request* multiplica la carga y hace lento todo tu sistema. Un *circuit breaker* "abre el circuito" tras N fallos seguidos y **falla rápido** durante un tiempo. Al acabar ese tiempo no vuelve a dejar pasar todo de golpe: pasa a ***half-open*** (semiabierto) y deja pasar **una** llamada de prueba. Si sale bien, cierra; si falla, vuelve a abrir otro periodo entero:

```python
# core/circuit_breaker.py
from django.core.cache import cache


class CircuitoAbierto(Exception):
    pass


class CircuitBreaker:
    """CLOSED → (umbral fallos seguidos) → OPEN → (enfriamiento) → HALF-OPEN: una sola llamada de prueba.

    El estado vive en la caché (Redis), así que lo comparten todos los procesos.
    """

    def __init__(self, nombre: str, umbral: int = 5, enfriamiento: int = 60, cuenta=(Exception,)):
        self.clave_fallos = f"cb:{nombre}:fallos"
        self.clave_abierto = f"cb:{nombre}:abierto"  # existe mientras está abierto (TTL)
        self.clave_por_probar = f"cb:{nombre}:por_probar"  # se abrió y aún no ha vuelto a cerrar
        self.clave_probando = f"cb:{nombre}:probando"  # la llamada de prueba en curso
        self.umbral, self.enfriamiento = umbral, enfriamiento
        # Qué excepciones dicen "el servicio está mal". Las demás (un 4xx: el dato era malo) significan que el
        # servicio respondió: no abren el circuito y cuentan como una llamada que ha salido bien
        self.cuenta = cuenta

    def llamar(self, funcion, *args, **kwargs):
        if cache.get(self.clave_abierto):
            raise CircuitoAbierto(self.clave_abierto)
        semiabierto = bool(cache.get(self.clave_por_probar))
        # cache.add es atómico: de todas las llamadas que llegan a la vez, solo una prueba
        if semiabierto and not cache.add(self.clave_probando, True, timeout=self.enfriamiento):
            raise CircuitoAbierto(self.clave_probando)
        try:
            resultado = funcion(*args, **kwargs)
        except self.cuenta:
            if semiabierto:
                self._abrir()  # la prueba falla: abierto otra vez, sin esperar a `umbral` fallos
                raise
            cache.add(
                self.clave_fallos, 0, timeout=self.enfriamiento
            )  # crea el contador si no existe
            fallos = cache.incr(self.clave_fallos)  # incremento atómico en Redis
            if fallos >= self.umbral:
                self._abrir()
            raise
        except Exception:
            self._respondio(semiabierto)
            raise
        self._respondio(semiabierto)
        return resultado

    def _respondio(self, semiabierto: bool):
        if semiabierto:  # la prueba ha salido bien: cerrado
            cache.delete_many([self.clave_fallos, self.clave_por_probar, self.clave_probando])
        else:  # una llamada que empezó antes de abrirse no cierra nada: solo pone a cero los fallos
            cache.delete(self.clave_fallos)

    def _abrir(self):
        cache.set(self.clave_abierto, True, timeout=self.enfriamiento)
        cache.set(self.clave_por_probar, True, timeout=None)  # al caducar 'abierto': semiabierto
        cache.delete_many([self.clave_fallos, self.clave_probando])


breaker_ia = CircuitBreaker("ia", umbral=5, enfriamiento=120)
```

```python
try:
    datos = breaker_ia.llamar(cliente_ia.extraer_ticket, imagen)
except CircuitoAbierto:
    raise self.retry(countdown=120)        # en una tarea: vuelve a intentarlo cuando se haya enfriado
```

Al usar la *cache* (Redis) el estado del circuito se comparte entre todos los procesos. Cada estado es una combinación de las cuatro claves:

| Estado | `abierto` (con TTL) | `por_probar` | `probando` (con TTL) | Qué hace `llamar()` |
|---|---|---|---|---|
| *Closed* | no | no | no | Llama; si falla, suma en `fallos` |
| *Open* | **sí** | sí | no | `CircuitoAbierto`, sin llamar |
| *Half-open*, sin prueba en curso | caducó | sí | no | Esta llamada es **la prueba** (gana el `cache.add`) |
| *Half-open*, prueba en curso | caducó | sí | **sí** | `CircuitoAbierto` |

`fallos` también tiene TTL (`enfriamiento`): el circuito se abre con `umbral` fallos sin un éxito entre medias **en menos de `enfriamiento` segundos**, no con `umbral` fallos "seguidos" sin límite de tiempo.

- **Por qué el estado *half-open***: sin él, al caducar `abierto` todo el tráfico acumulado (cientos de *tasks* reprogramadas a la vez) cae sobre un servicio que quizá acaba de levantarse, y lo vuelve a tumbar (*thundering herd*). Con él, una llamada tantea y el resto sigue esperando.
- **Solo la llamada de prueba cierra**: una llamada lenta que salió con el circuito cerrado puede acabar bien cuando ya se ha abierto; si borrara `por_probar`, al caducar `abierto` pasaría todo el tráfico de golpe. Por eso, sin ser la prueba, un éxito solo pone a cero `fallos` (lo comprueba `test_una_llamada_que_empezo_antes_de_abrirse_no_cierra_el_circuito`).
- **`cache.add` como *lock***: `add` solo escribe si la clave no existe, y en Redis es atómico. De todas las llamadas que llegan a la vez al circuito semiabierto, solo una consigue `probando`; su TTL libera la prueba si el proceso que probaba muere a medias.
- **Una prueba fallida reabre al instante**, sin esperar a `umbral` fallos: el servicio aún no está bien.
- Es el *pattern* de *Release It!* (Michael Nygard); en Python lo implementa `pybreaker`, con el estado en Redis si se lo pides. Escribirlo una vez a mano es la mejor forma de entender sus tres estados.

## 4b. *Bulkhead*: que un servicio lento no inunde lo demás

El *circuit breaker* deja de llamar a un servicio que **falla**. Pero el caso más dañino es otro: un servicio que **tarda**. Open Library no da errores: responde bien, pero tarda 7 segundos, justo por debajo del *timeout* de 8 s. Con un pico de peticiones, cientos de llamadas se quedan esperando a la vez, cada una ocupando un *worker*, un hilo o una conexión, y la aplicación entera deja de responder, también en las páginas que no tienen nada que ver con Open Library. El *circuit breaker* no salta, porque no hay fallos.

El ***bulkhead*** (mamparo, compartimento estanco) viene de los barcos: el casco se divide en compartimentos para que una vía de agua solo inunde uno. Aplicado aquí: **cada servicio externo tiene un número máximo de llamadas en vuelo**, y con todas las plazas ocupadas la siguiente **no espera**, falla al momento. Quien llama hace lo mismo que si el servicio hubiera fallado.

En las *views* asíncronas (las del módulo 24), con un semáforo por servicio:

```python
# core/bulkhead.py
class Compartimento:
    def __init__(self, nombre: str, maximo: int):
        self.nombre = nombre
        self._plazas = asyncio.Semaphore(maximo)

    async def llamar(self, llamada):
        if self._plazas.locked():  # todas ocupadas: fuera, sin hacer cola
            llamada.close()  # sin esto, Python avisa de una corrutina que nunca se esperó
            raise CompartimentoLleno(self.nombre)
        async with self._plazas:
            return await llamada
```

```python
# catalogo/asincrono.py
COMPARTIMENTOS = {
    "openlibrary": Compartimento("openlibrary", 20),
    "google_books": Compartimento("google_books", 20),
}

def _peticiones(client, isbn):
    return [
        COMPARTIMENTOS["openlibrary"].llamar(client.get(OPENLIBRARY.format(isbn=isbn))),
        COMPARTIMENTOS["google_books"].llamar(client.get(GOOGLE_BOOKS, params={"q": f"isbn:{isbn}"})),
        COMPARTIMENTOS["openlibrary"].llamar(client.head(PORTADA.format(isbn=isbn))),  # mismo servicio
    ]

# y en la view del módulo 24:
# resultados = await asyncio.gather(*_peticiones(client, isbn), return_exceptions=True)
```

Como el `asyncio.gather` ya tenía `return_exceptions=True` (una API que falla no tumba las demás), un `CompartimentoLleno` se trata igual que un error: esa parte de la respuesta sale vacía y Google Books sigue a lo suyo. Lo importante es el `locked()` antes de entrar: un semáforo normal (`async with`) haría **cola**, y la cola es justo lo que agota los recursos.

En Celery, el *bulkhead* no es un semáforo sino **una cola propia con sus propios *workers***:

```python
# config/settings/base.py
CELERY_TASK_ROUTES = {
    "*.tasks.enviar_*": {"queue": "emails"},
    "tickets.tasks.*": {"queue": "ocr"},
    "catalogo.tasks.completar_desde_openlibrary": {"queue": "apis_externas"},  # el compartimento
}
```

```bash
uv run celery -A config worker -l info -Q apis_externas -c 2 -n apis@%h   # como mucho 2 a la vez
```

Si Open Library tarda, las tareas de completar libros esperan en su cola y solo ocupan esos dos procesos: los *workers* de `default` siguen importando y los de `emails` enviando. Es el mismo patrón que la cola `ocr` del módulo 26.

Tres matices que conviene saber explicar:

- **El límite es por proceso.** Con 3 procesos de gunicorn y 20 plazas, hasta 60 llamadas a la vez en total. Para un límite global hace falta un contador compartido (en Redis, como el estado del *circuit breaker*), que solo compensa si el proveedor limita llamadas simultáneas.
- **El número sale de medir**: cuántas llamadas en vuelo aguanta el proveedor (o su *rate limit*) y cuántas puedes permitirte que estén ocupadas sin que el resto se resienta.
- ***Bulkhead* y *circuit breaker* se combinan**: el compartimento limita el daño mientras el servicio está lento; si además empieza a fallar, el *circuit breaker* deja de llamar del todo.

## 5. Async: varias APIs en paralelo

Visto en el módulo 24. Con `httpx.AsyncClient` y `asyncio.gather`, tres llamadas de 1 s tardan ~1 s en total, no 3.

## 6. Límites de uso (*rate limits*)

- Respeta `429 Too Many Requests` y la *header* `Retry-After`. El *client* del §3 no la lee: reintenta el 429 con su *backoff* (como mucho 8 s). Si el proveedor la envía con una espera mayor, no reintentes en el *client*: lanza la excepción y que la *task* haga `self.retry(countdown=int(r.headers["Retry-After"]))`.
- Si el proveedor permite 60 *requests*/minuto, limita en **origen**: Celery `rate_limit="60/m"` en la *task* que llama, o un contador en Redis. Ojo: el `rate_limit` de Celery es **por *worker***. Con la *queue* propia y un solo *worker* (§4b) es exacto; con tres *workers* serían 180/min, así que divide la cuota o usa el contador en Redis.
- Cachea todo lo que se pueda: es la forma más barata de no superar la cuota.

## 7. *Webhooks* entrantes (el proveedor te llama a ti)

Un banco o un servicio de pagos te notifica *events* con un POST. Hay que:

1. **Verificar la firma** (HMAC con un secreto compartido): cualquiera puede llamar a tu URL. El HMAC es un *hash* del cuerpo calculado **con el secreto** (módulo 12): el proveedor lo envía en una *header* (el nombre cambia: `X-Signature`, `Stripe-Signature`…) y tú lo recalculas. Quien no tiene el secreto no puede fabricar una firma válida.
2. **Responder rápido** (`200`) y procesar en una *task*.
3. Ser ***idempotent***: el proveedor reintentará si no respondes a tiempo, así que el mismo *event* puede llegar varias veces.

El *model* que guarda los *events* recibidos (un ejemplo: la biblioteca no recibe *webhooks*):

```python
class EventoWebhook(models.Model):
    proveedor = models.CharField(max_length=30)
    evento_id = models.CharField(max_length=100)
    payload = models.JSONField()
    recibido = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["proveedor", "evento_id"], name="evento_unico")]
```

La *constraint* es la que hace *idempotent* el *webhook*: sin ella, dos entregas simultáneas del mismo *event* crearían dos filas, porque `get_or_create` busca y luego crea (módulo 07 §11).

```python
import hashlib
import hmac
import json

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import EventoWebhook
from .tasks import procesar_evento_banco


@csrf_exempt                       # no viene de un navegador con sesión: la protección es la firma
@require_POST
def webhook_banco(request):
    firma_recibida = request.headers.get("X-Signature", "")
    firma_esperada = hmac.new(settings.BANCO_WEBHOOK_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(firma_recibida, firma_esperada):     # comparación en tiempo constante
        return HttpResponseForbidden()

    evento = json.loads(request.body)
    _, creado = EventoWebhook.objects.get_or_create(
        proveedor="banco", evento_id=evento["id"], defaults={"payload": evento},
    )
    if creado:   # on_commit: que la task no busque el evento antes de que esté guardado
        transaction.on_commit(lambda: procesar_evento_banco.delay(evento["id"]))
    return HttpResponse(status=200)
```

## 8. Secretos y configuración

```python
# base.py
OPENLIBRARY_URL = env("OPENLIBRARY_URL", default="https://openlibrary.org")
HTTP_USER_AGENT = env("HTTP_USER_AGENT", default="Biblioteca/1.0")
IA_API_KEY = env("IA_API_KEY")                  # sin valor por defecto: si falta, falla al arrancar
BANCO_WEBHOOK_SECRET = env("BANCO_WEBHOOK_SECRET")
```

> Las dos últimas son un ejemplo: añádelas solo cuando tengas el servicio, o el proyecto dejará de arrancar sin esas variables en `.env` (que es justo lo que se busca en producción).

- Nunca registres en los *logs* *headers* `Authorization` ni *responses* con datos personales.
- Rota las claves si se filtran; ten una clave por entorno.

## 9. *Tests* sin red

Los *tests* **no deben** llamar a APIs reales: son lentos, inestables (*flaky*) y gastan cuota. Con **respx** interceptas (*mock*) httpx:

```python
import httpx
import pytest
import respx
from tenacity import wait_none

from catalogo.clients.openlibrary import OpenLibraryClient, OpenLibraryError

# cache_limpia: la fixture autouse del conftest.py raíz (módulo 23) vacía la caché antes y después de cada test.
# ⚠️ El cliente cachea: sin ella, un test "ve" la respuesta de otro (la nota de abajo)


@pytest.fixture
def cliente(monkeypatch):
    # sin esperas entre reintentos; monkeypatch lo deshace al acabar el test
    monkeypatch.setattr(OpenLibraryClient._get.retry, "wait", wait_none())
    return OpenLibraryClient(httpx.Client(base_url="https://openlibrary.test"))


@respx.mock
def test_buscar_isbn_ok(cliente, settings):
    respx.get("https://openlibrary.test/isbn/9780441172719.json").respond(
        200, json={"title": "Dune", "number_of_pages": 412, "publish_date": "1990", "authors": []}
    )
    libro = cliente.buscar_isbn("9780441172719")
    assert libro.titulo == "Dune" and libro.anio == 1990


@respx.mock
def test_reintenta_y_falla_si_sigue_caido(cliente):
    ruta = respx.get(url__regex=r".*/isbn/.*").mock(side_effect=httpx.ConnectTimeout("lento"))
    with pytest.raises(OpenLibraryError):
        cliente.buscar_isbn("9780441172719")
    assert ruta.call_count == 3                  # los 3 intentos de tenacity


@respx.mock
def test_404_devuelve_none(cliente):
    respx.get(url__regex=r".*/isbn/.*").respond(404)
    assert cliente.buscar_isbn("9780000000000") is None
```

tenacity deja en la función decorada un atributo `.retry` con su configuración (`wait`, `stop`…): cambiar `wait` por `wait_none()` quita las esperas sin tocar el número de intentos.

> 🔎 **Comprobado:** quita el *fixture* `cache_limpia` y el *test* del *timeout* falla con `DID NOT RAISE`: el *test* anterior dejó "Dune" en la *cache* (LocMem en *tests*) y el *client* ni llega a la red. Y un segundo *test* del caso feliz pasaría sin llamar a la API: no probaría nada. Cuando un componente cachea, los *tests* empiezan con la *cache* vacía.

Prueba también el ***parsing*** con *responses* raras (campos ausentes, tipos inesperados) y guarda ejemplos reales de *responses* en `tests/fixtures/*.json`.

---

## ❌ Errores típicos

- Llamadas sin *timeout*.
- Llamar a la API dentro de la *request* del usuario cuando podría hacerse en una *background task*.
- Hacer *retry* de errores 4xx (los datos están mal, no va a mejorar).
- *Retries* sin *backoff* (atacas al servicio caído).
- Repartir llamadas `httpx.get(...)` por todo el código en vez de un *client*.
- Guardar la *response* tal cual sin validar.
- *Webhooks* sin verificar firma o sin *idempotency*.
- Comparar firmas con `==` (vulnerable a *timing attacks*): `hmac.compare_digest`.
- *Tests* que llaman a la API real.

---

## 🏋️ Ejercicio

1. Crea `OpenLibraryClient` con *retries*, *cache* (positiva y negativa) y excepción propia.
2. Añade al admin de `Libro` una *action* "Completar datos desde Open Library" que encole una *task* por libro (módulos 18 y 26).
3. Envuelve el *client* con el `CircuitBreaker` y demuestra con un *test* que tras 5 fallos deja de llamar.
4. Escribe los *tests* con respx para: éxito, 404, *timeout* con *retries* y *response* con campos ausentes.

<details>
<summary>Solución</summary>

**1. *Client*.** `uv add tenacity`; el *client* del §3 tal cual en `catalogo/clients/openlibrary.py` (con un `catalogo/clients/__init__.py` vacío) y los *settings*:

```python
# base.py
OPENLIBRARY_URL = env("OPENLIBRARY_URL", default="https://openlibrary.org")
HTTP_USER_AGENT = env("HTTP_USER_AGENT", default="Biblioteca/1.0 (contacto@biblioteca.example)")
```

Pruébalo contra la API real (es pública, sin clave):

```bash
uv run python manage.py shell -c "from catalogo.clients.openlibrary import OpenLibraryClient; print(OpenLibraryClient().buscar_isbn('9780441172719'))"
# DatosLibro(isbn='9780441172719', titulo='Dune', autores=['/authors/OL…'], paginas=…, anio=…)
```

**2 y 3. *Task* con *circuit breaker* y *action* del admin.** `core/circuit_breaker.py` del §4 tal cual. La *task*, en `catalogo/tasks.py`:

```python
# catalogo/tasks.py (añade)
from datetime import date

from core.circuit_breaker import CircuitBreaker, CircuitoAbierto

from .clients.openlibrary import OpenLibraryClient, OpenLibraryError, OpenLibraryNoDisponible
from .models import Libro

breaker_openlibrary = CircuitBreaker(
    "openlibrary", umbral=5, enfriamiento=120, cuenta=(OpenLibraryNoDisponible,)  # un 4xx no abre el circuito
)


@shared_task(bind=True, rate_limit="60/m", max_retries=5)  # límite de uso en origen
def completar_desde_openlibrary(self, libro_id: int) -> str:
    libro = Libro.objects.get(pk=libro_id)
    try:
        datos = breaker_openlibrary.llamar(OpenLibraryClient().buscar_isbn, libro.isbn)
    except CircuitoAbierto as exc:
        raise self.retry(exc=exc, countdown=120) from exc  # cuando el circuito se enfríe
    except OpenLibraryNoDisponible as exc:  # el servicio está mal: más tarde puede ir bien
        raise self.retry(exc=exc, countdown=60) from exc
    except OpenLibraryError as exc:  # el dato es malo (un 4xx): reintentar no lo arregla
        logger.warning("Open Library no puede completar el libro %s: %s", libro_id, exc)
        return f"error: {exc}"
    if datos is None:
        return "no encontrado"

    cambios = []
    if libro.paginas is None and datos.paginas:  # solo rellena huecos: no pisa lo editado a mano
        libro.paginas = datos.paginas
        cambios.append("paginas")
    if libro.publicado is None and datos.anio:
        libro.publicado = date(datos.anio, 1, 1)
        cambios.append("publicado")
    libro.metadatos = {**libro.metadatos, "openlibrary": {"autores": datos.autores}}
    libro.save(update_fields=[*cambios, "metadatos"])
    return f"actualizado: {', '.join(cambios) or 'nada'}"
```

- Qué cuenta como fallo: solo lo que indica que el **servicio** está mal (*timeout*, red, 5xx, 429), y eso es lo único que la *task* reintenta. Un 404 devuelve `None` (el servicio funciona; el libro no está) y un 4xx es un problema del dato: ni se reintenta ni abre el circuito. Gastos hace lo mismo con `ErrorTransitorioIA` y `ErrorRespuestaIA`.
- `rate_limit="60/m"`: cada *worker* no pasa de 60 llamadas por minuto, aunque encoles 5.000.
- Aquí hay **dos capas de *retry*** apiladas, y hacen cosas distintas:

| | *Retry* en el *client* (tenacity, §3) | *Retry* de la *task* (Celery) |
|---|---|---|
| Espera | Segundos, **dentro** de la llamada: el *worker* queda ocupado | Minutos: la *task* vuelve a la *queue* y el *worker* queda libre |
| Sirve para | Un 503 suelto, también dentro de una *request* | Caídas de minutos; solo en segundo plano |
| En el ejercicio | 3 intentos | 5 reintentos: hasta 18 llamadas HTTP por libro en el peor caso |

  Para el *circuit breaker*, los 3 intentos de tenacity cuentan como **un** fallo: envuelve a `buscar_isbn` entero. En una *view* solo tendrías la primera capa; en Gastos, que todo lo externo lo llama desde *tasks*, solo reintenta Celery.
- Solo rellena campos vacíos: si el bibliotecario corrigió las páginas, Open Library no las pisa.

La *action*, en `LibroAdmin` (el *import* con alias evita confundir la *task* con el método de la *action*, que se llama igual):

```python
# catalogo/admin.py
from django.contrib import admin, messages
from django.db import transaction

from .tasks import completar_desde_openlibrary as tarea_completar


class LibroAdmin(admin.ModelAdmin):
    ...
    actions = ["completar_desde_openlibrary"]

    @admin.action(description="Completar datos desde Open Library", permissions=["change"])
    def completar_desde_openlibrary(self, request, queryset):
        ids = list(queryset.values_list("pk", flat=True))
        for libro_id in ids:  # una tarea por libro: se reparten entre workers y se reintentan solas
            transaction.on_commit(lambda pk=libro_id: tarea_completar.delay(pk))
        self.message_user(
            request, f"{len(ids)} libro(s) en cola. Se actualizarán en segundo plano.", messages.INFO
        )
```

Con el *worker* arrancado, marca unos libros en `/admin/catalogo/libro/`, elige la *action* y mira el *log* del *worker*: `completar_desde_openlibrary[…] succeeded: 'actualizado: paginas, publicado'`.

**4. Tests.** El *fixture* `cache_limpia` ya lo tienes en el `conftest.py` raíz (módulo 23); aquí, además, una URL de pruebas para que ningún *test* pueda llegar a la API real:

```python
"""Ejercicio del módulo 27: cliente de Open Library, circuit breaker, tarea y acción del admin."""

from datetime import date, timedelta

import httpx
import pytest
import respx
import time_machine
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.urls import reverse
from django.utils import timezone
from tenacity import wait_none

from catalogo.clients.openlibrary import (
    DatosLibro,
    OpenLibraryClient,
    OpenLibraryError,
    OpenLibraryNoDisponible,
)
from catalogo.models import Libro
from catalogo.tasks import breaker_openlibrary, completar_desde_openlibrary
from core.circuit_breaker import CircuitBreaker, CircuitoAbierto
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
BASE = "https://openlibrary.test"
ISBN = "9780441172719"
DUNE = {"title": " Dune ", "number_of_pages": 412, "publish_date": "June 1990", "authors": []}


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch, settings):
    """Sin esperas entre reintentos y con una URL que nunca es la real."""
    monkeypatch.setattr(OpenLibraryClient._get.retry, "wait", wait_none())
    settings.OPENLIBRARY_URL = BASE


@pytest.fixture
def cliente():
    return OpenLibraryClient(httpx.Client(base_url=BASE))


# ── 1 y 4. Cliente ──
@respx.mock
def test_buscar_isbn_ok_y_cacheado(cliente):
    ruta = respx.get(f"{BASE}/isbn/{ISBN}.json").respond(200, json=DUNE)
    libro = cliente.buscar_isbn(ISBN)
    assert libro == DatosLibro(isbn=ISBN, titulo="Dune", autores=[], paginas=412, anio=1990)
    cliente.buscar_isbn(ISBN)
    assert ruta.call_count == 1  # la segunda, de la caché


@respx.mock
def test_404_devuelve_none_y_se_cachea(cliente):
    ruta = respx.get(url__regex=r".*/isbn/.*").respond(404)
    assert cliente.buscar_isbn("9780000000002") is None
    assert cliente.buscar_isbn("9780000000002") is None
    assert ruta.call_count == 1  # caché negativa


@respx.mock
def test_timeout_reintenta_3_veces_y_falla(cliente):
    ruta = respx.get(url__regex=r".*/isbn/.*").mock(side_effect=httpx.ConnectTimeout("lento"))
    with pytest.raises(OpenLibraryError, match="no responde"):
        cliente.buscar_isbn(ISBN)
    assert ruta.call_count == 3


@respx.mock
def test_503_transitorio_se_recupera(cliente):
    ruta = respx.get(url__regex=r".*/isbn/.*").mock(
        side_effect=[httpx.Response(503), httpx.Response(429), httpx.Response(200, json=DUNE)]
    )
    assert cliente.buscar_isbn(ISBN).titulo == "Dune"
    assert ruta.call_count == 3


@respx.mock
def test_400_no_se_reintenta(cliente):
    ruta = respx.get(url__regex=r".*/isbn/.*").respond(400)
    with pytest.raises(OpenLibraryError, match="400") as error:
        cliente.buscar_isbn(ISBN)
    assert ruta.call_count == 1  # un 4xx no mejora reintentando
    assert not isinstance(error.value, OpenLibraryNoDisponible)  # el dato es malo, no el servicio


@respx.mock
@pytest.mark.parametrize("respuesta", [{"text": "<html>Error</html>"}, {"json": ["no", "un", "objeto"]}])
def test_una_respuesta_inesperada_sale_como_error_propio(cliente, respuesta):
    # la frontera es estanca: ni ValueError (no es JSON) ni AttributeError (una lista) salen del cliente
    respx.get(url__regex=r".*/isbn/.*").respond(200, **respuesta)
    with pytest.raises(OpenLibraryError, match="inesperada"):
        cliente.buscar_isbn(ISBN)


@respx.mock
def test_los_4xx_no_abren_el_circuito_ni_se_reintentan_en_la_tarea():
    ruta = respx.get(f"{BASE}/isbn/{ISBN}.json").respond(400)
    libro = Libro.objects.create(titulo="Dune", isbn=ISBN)
    for _ in range(breaker_openlibrary.umbral + 1):
        assert completar_desde_openlibrary.delay(libro.pk).get().startswith("error:")
    ruta.respond(200, json=DUNE)
    assert completar_desde_openlibrary.delay(libro.pk).get().startswith("actualizado")  # sigue cerrado


@respx.mock
def test_campos_ausentes_o_raros(cliente):
    respx.get(url__regex=r".*/isbn/.*").respond(
        200,
        json={"number_of_pages": "muchas", "publish_date": "s. f.", "authors": [{"key": "/a/1"}]},
    )
    libro = cliente.buscar_isbn(ISBN)
    assert libro == DatosLibro(isbn=ISBN, titulo="", autores=["/a/1"], paginas=None, anio=None)



@respx.mock
def test_campos_ausentes_o_raros(cliente):
    respx.get(url__regex=r".*/isbn/.*").respond(
        200,
        json={"number_of_pages": "muchas", "publish_date": "s. f.", "authors": [{"key": "/a/1"}]},
    )
    libro = cliente.buscar_isbn(ISBN)
    assert libro == DatosLibro(isbn=ISBN, titulo="", autores=["/a/1"], paginas=None, anio=None)


# ── 3. Circuit breaker ──
def test_tras_5_fallos_deja_de_llamar():
    breaker = CircuitBreaker("prueba", umbral=5, enfriamiento=60)
    llamadas = 0

    def caida():
        nonlocal llamadas
        llamadas += 1
        raise OpenLibraryError("caída")

    for _ in range(5):
        with pytest.raises(OpenLibraryError):
            breaker.llamar(caida)
    with pytest.raises(CircuitoAbierto):  # el 6.º falla rápido…
        breaker.llamar(caida)
    assert llamadas == 5  # …sin llamar


def test_un_exito_reinicia_el_contador():
    breaker = CircuitBreaker("prueba", umbral=3)
    for _ in range(2):
        with pytest.raises(ValueError):
            breaker.llamar(int, "x")
    assert breaker.llamar(int, "7") == 7
    for _ in range(2):
        with pytest.raises(ValueError):
            breaker.llamar(int, "x")
    assert breaker.llamar(int, "8") == 8  # nunca se llegó a 3 seguidos


def test_semiabierto_deja_pasar_una_sola_prueba():
    breaker = CircuitBreaker("prueba", umbral=2, enfriamiento=60)
    for _ in range(2):
        with pytest.raises(ValueError):
            breaker.llamar(int, "x")  # abre
    inicio = timezone.now()

    def prueba_que_falla():
        with pytest.raises(CircuitoAbierto):  # mientras se prueba, el resto falla rápido
            breaker.llamar(int, "1")
        raise ValueError("sigue caída")

    with time_machine.travel(inicio + timedelta(seconds=61), tick=False):  # enfriado
        with pytest.raises(ValueError):
            breaker.llamar(prueba_que_falla)
        with pytest.raises(CircuitoAbierto):  # una prueba fallida basta para volver a abrir
            breaker.llamar(int, "1")
    with time_machine.travel(inicio + timedelta(seconds=122), tick=False):
        assert breaker.llamar(int, "7") == 7  # la prueba sale bien: cerrado…
        assert breaker.llamar(int, "8") == 8  # …y pasan todas


def test_una_llamada_que_empezo_antes_de_abrirse_no_cierra_el_circuito():
    breaker = CircuitBreaker("prueba", umbral=2, enfriamiento=60)
    inicio = timezone.now()

    def lenta_que_acaba_bien():
        for _ in range(2):  # mientras tanto, otras fallan y lo abren
            with pytest.raises(ValueError):
                breaker.llamar(int, "x")
        return "tarde"

    assert breaker.llamar(lenta_que_acaba_bien) == "tarde"
    with time_machine.travel(inicio + timedelta(seconds=61), tick=False):  # enfriado: semiabierto

        def prueba():
            with pytest.raises(CircuitoAbierto):  # sigue habiendo UNA sola prueba
                breaker.llamar(int, "1")
            return "ok"

        assert breaker.llamar(prueba) == "ok"


# ── 2. Tarea y acción del admin ──
@respx.mock
def test_tarea_rellena_solo_huecos():
    respx.get(f"{BASE}/isbn/{ISBN}.json").respond(200, json=DUNE)
    libro = Libro.objects.create(titulo="Dune", isbn=ISBN, paginas=500)
    assert completar_desde_openlibrary.delay(libro.pk).get() == "actualizado: publicado"
    libro.refresh_from_db()
    assert libro.paginas == 500  # el dato editado a mano se respeta
    assert libro.publicado == date(1990, 1, 1)


def test_tarea_con_circuito_abierto_reintenta_mas_tarde(mocker, celery_sin_propagar):
    libro = Libro.objects.create(titulo="Dune", isbn=ISBN)
    mocker.patch.object(breaker_openlibrary, "llamar", side_effect=CircuitoAbierto("cb"))
    retry = mocker.spy(completar_desde_openlibrary, "retry")
    completar_desde_openlibrary.apply(args=[libro.pk])
    assert retry.call_args.kwargs["countdown"] == 120


def test_accion_del_admin_encola_una_tarea_por_libro(
    client, mocker, django_capture_on_commit_callbacks
):
    admin = Usuario.objects.create_superuser("admin@example.com", password="x")
    client.force_login(admin)
    libros = [
        Libro.objects.create(titulo="Dune", isbn=ISBN),
        Libro.objects.create(titulo="Hyperion", isbn="9788498003253"),
    ]
    delay = mocker.patch("catalogo.admin.tarea_completar.delay")
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(
            reverse("admin:catalogo_libro_changelist"),
            {
                "action": "completar_desde_openlibrary",
                ACTION_CHECKBOX_NAME: [libro.pk for libro in libros],
            },
            follow=True,
        )
    assert "2 libro(s) en cola" in r.text
    assert sorted(c.args[0] for c in delay.call_args_list) == sorted(lb.pk for lb in libros)
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Por qué encapsular cada API externa en un *client* propio?
2. ¿De qué errores harías *retry* y de cuáles no? ¿Por qué con *backoff* y *jitter*?
3. ¿Qué problema resuelve un *circuit breaker*?
4. ¿Cómo aseguras un *webhook* entrante?
5. ¿Cómo testeas código que llama a APIs externas?
