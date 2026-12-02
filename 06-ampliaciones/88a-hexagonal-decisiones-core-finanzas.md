# 88a · Ampliación: arquitectura hexagonal (II·a): las decisiones, `core` y lo que ofrece finanzas

> **Objetivo:** llevar las convenciones del módulo 87 a **todas** las apps de Django de *Gastos*: `hogares`, `usuarios`, `tickets` (el OCR y la IA como ***ports***), `importaciones` (los lectores como ***adapters*** y la deduplicación en el dominio), `informes`, `notificaciones` (Channels como *adapter*), `eventos` (el *outbox* del 85 como un *port* de los publicadores) y el `backoffice` (que pasa a usar los mismos *use cases* que la API). Con eso, ninguna app escribe en las tablas de otra: **tickets e importaciones crean movimientos con *use cases* de finanzas**, a través de un *adapter* propio (*anti-corruption layer*); **todo lo que se lee pasa por un *use case* de consulta**, también en el *backoffice*; las *tasks* conservan su identidad al moverse (`name=` en Celery, una ruta estable en `django.tasks`); y los *receivers* que el 87 dejó para el código aún sin migrar se convierten en una **alarma** que falla si algo escribe sin *use case*. import-linter vigila las capas de las nueve apps y lo que cada una puede importar de las demás.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 87 y no toca el proyecto base. El código de referencia está en los *commits* `88` (el cuerpo del módulo) y `88 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el segundo de tres: el **87** fijó las convenciones con finanzas; el **89** las aplica al servicio de estadísticas (FastAPI).
>
> **Módulos que se aplican:** 15 (*signals*), 26 (Celery y `django.tasks`), 31 (tests), 35 (registro y contraseñas), 36 (permisos por hogar), 71 (hogares y miembros), 74 (tickets: OCR + IA), 75 (importación de extractos), 76 (notificaciones y WebSocket), 78 (informes en PDF), 79 (*backoffice* y auditoría), 84 (métricas y trazas), 85 (*outbox* y Kafka) y 87 (las convenciones hexagonales).
>
> **Documentación oficial:** [Alistair Cockburn: *Hexagonal Architecture*](https://alistair.cockburn.us/hexagonal-architecture/) · [*Architecture Patterns with Python*: *Events and the Message Bus*](https://www.cosmicpython.com/book/chapter_08_events_and_message_bus.html) · [Martin Fowler: *Bounded Context*](https://martinfowler.com/bliki/BoundedContext.html) · [Microsoft: *Anti-corruption Layer pattern*](https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer) · [import-linter: tipos de contrato](https://import-linter.readthedocs.io/en/stable/contract_types.html) · [Celery: nombres de las *tasks*](https://docs.celeryq.dev/en/stable/userguide/tasks.html#names) · [Django: *Tasks framework*](https://docs.djangoproject.com/en/6.1/topics/tasks/) · [Django: `pre_delete`/`post_delete` y su argumento `origin`](https://docs.djangoproject.com/en/6.1/ref/signals/#post-delete) · [Django: `on_delete=RESTRICT`](https://docs.djangoproject.com/en/6.1/ref/models/fields/#django.db.models.RESTRICT)

---

> **El módulo 88 se lee en tres partes:** **88a** (las decisiones, `core` y lo que ofrece finanzas) · 88b (hogares, usuarios, tickets e importaciones) · 88c (eventos, informes, notificaciones, *backoffice*, la alarma, import-linter y los tests). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «88b §6» lleva a su parte.


## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el mapa: **cómo se hablan las apps** cuando cada una tiene su hexágono, y qué cuidar al mover *tasks*, *signals* y borrados en cascada.

### El problema, con un ejemplo que ya conoces

Ana sube la foto de un ticket de Mercadona. En el Gastos del módulo 87, ¿qué código toca ese gasto?

- `tickets/services.py` llama a Tesseract y a la IA, importa `reconocer_o_crear_comercio` y `sugerir_categoria` de `finanzas.infrastructure.database.services.reconocimiento_comercios` y crea el movimiento con **`Movimiento.objects.create`**.
- Como no pasa por el *use case* de finanzas, el evento del *outbox* (Kafka, módulo 85) y el aviso al *dashboard* los pone un `post_save` de otra app: la **red de seguridad** que el 87 dejó para el código aún sin migrar.
- `importaciones/services.py` hace lo mismo a lo grande: `bulk_create` de movimientos, `bulk_update` de la huella y, como `bulk_create` no emite `post_save`, los eventos **a mano**.
- El *backoffice* reprocesa tickets y deshace importaciones con su propia copia de cada operación.

Funciona, y es la forma natural en un Django idiomático: las apps comparten modelos. Pero ahora que finanzas tiene reglas en su dominio, cada `Movimiento.objects.create` de otra app **se las salta**: ni `Movimiento.registrar`, ni su auditoría, ni sus eventos, salvo que una red los recoja. Y quedan preguntas abiertas para el resto de apps:

1. **¿Cómo pide una app algo a otra** sin conocer sus tablas, y sin que el núcleo de una dependa del de la otra?
2. **¿Qué pasa con las *tasks* al moverlas a `infrastructure/`?** Su identidad viaja en cada mensaje: el nombre en Celery, la **ruta** en `django.tasks`.
3. **¿Quién publica lo que se borra en cascada?** Borrar un hogar se lleva sus movimientos y membresías (Django recorre la cascada), sin *use case*.
4. **¿Cómo te enteras si alguien vuelve a escribir con el ORM "solo esta vez"?** Sin red, su evento se perdería en silencio.

Este módulo responde con cuatro piezas: un ***port* en la app que pide (una interfaz `I<X>`) y un *adapter* que habla con el contenedor de la otra** (*anti-corruption layer*); **nombres estables** para las *tasks*; ***receivers* de cascada** que miran el argumento `origin` de `post_delete`; y una **alarma** que sustituye a la red y falla en desarrollo.

### La idea en una imagen

![Las nueve apps, cada una con su hexágono: tickets, importaciones y backoffice escriben con los use cases de finanzas; informes lee su dashboard; finanzas y hogares escriben en el outbox de eventos; las signals llegan a notificaciones](img/88-mapa.svg)

- **Para escribir, se pide el *use case* de la otra app** por su contenedor (`finanzas.infrastructure.container.apuntar_movimientos()`), desde un *adapter* de la app que pide (`tickets/infrastructure/finanzas/gastos_en_finanzas.py`). El núcleo de tickets solo ve su *port* `IGastos`.
- **Para leer, *query services***: informes usa el `DashboardQueryServiceORM` de finanzas; importaciones pregunta qué huellas existen con el `MovimientoQueryServiceORM`. El lado de lectura se comparte, siempre por la misma frontera que usa la propia app (CQRS, módulo 87).
- **Para avisar, *signals*** emitidas por el publicador de cada app al confirmar la transacción. Notificaciones escucha; quien avisa no sabe que existe.
- **El *outbox* es un *port*** (`IOutbox`) que el contenedor de eventos entrega a los publicadores de finanzas y hogares: el mensaje se guarda en la misma transacción que el cambio.

Es como **los departamentos de una empresa**. Contabilidad no deja que Compras escriba en su libro mayor: Compras rellena el formulario de Contabilidad (el InputDTO de su *use case*), y quien lo rellena es su gestor, que conoce los dos idiomas (el *adapter*). Para consultar saldos sí puedes mirar el informe público (el *query service*). Y las circulares (las *signals*) se envían a todos sin saber quién las lee.

| | Django idiomático (apps que comparten modelos) | Hexagonal entre apps |
|---|---|---|
| Crear un movimiento desde tickets | `Movimiento.objects.create(...)` | `GastosEnFinanzas.apuntar()` → `container.apuntar_movimientos()` de finanzas |
| Reglas, auditoría y eventos | Los de quien escribe (o un *receiver* de la otra app) | Siempre los del *use case* de finanzas |
| Errores de la otra app | `IntegrityError`, `Movimiento.DoesNotExist` | Errores de dominio (`DominioException` del *shared kernel*); traducidos por el *adapter* cuando tu núcleo tiene que decidir algo con ellos |
| Probar tickets | Con PostgreSQL y finanzas de verdad | Con un *fake* de `IGastos`: milisegundos |
| Que nadie se lo salte | Revisión de código | import-linter (contratos `forbidden`, `layers` y `protected`) + la alarma |

Las dos opciones son válidas: con dos apps pequeñas, compartir modelos es más simple. Cuando una app tiene reglas propias y varias apps escriben en ella (tickets, importaciones, *backoffice*, en la Parte 7 un agente de IA), compensa que **solo ella** escriba en sus tablas.

![Un ticket de punta a punta: la API sube el ticket, la tarea lo procesa, el OCR y la IA son ports, el gasto se pide a finanzas por el port Gastos y el aviso sale al confirmar](img/88-ticket.svg)

- **Cada flecha naranja cruza una interfaz**: `ITicketCommandRepository`, `ILectorDeTickets` (Tesseract), `IExtractorDeDatos` (la IA) e `IGastos` (finanzas). En los tests, las cuatro son *fakes*.
- **Las llamadas lentas, fuera de la transacción**: el OCR y la IA pueden tardar segundos; la transacción empieza al aplicar el resultado, con el ticket bloqueado.
- **El gasto, a nombre de Ana**: la tarea actúa como `Actor.sistema(en_nombre_de=ana)`; el permiso se comprobó al subir.

### Pruébalo: dos "apps" que se hablan por un *port*

Sin Django: finanzas ofrece un *use case* con su InputDTO; tickets declara lo que necesita (su *port* `IGastos`, una `ABC`) y un *adapter* traduce en las dos direcciones, también los errores.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/88-acl/`, fuera de Gastos. Crea ahí `acl.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# acl.py — dos "apps" que se hablan por un port, sin Django (módulo 88)
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


# ── finanzas: lo que ofrece a las demás apps (su use case y su InputDTO) ──
class CuentaNoEncontradaException(Exception): ...

@dataclass(frozen=True)
class ApuntarMovimientoInputDTO:
    hogar_id: int
    cuenta_id: int
    importe: Decimal
    concepto: str

class ApuntarMovimientoUseCase:  # el contenedor de finanzas lo devolvería montado
    def __init__(self):
        self.apuntados = []
    def ejecutar(self, entrada: ApuntarMovimientoInputDTO) -> int:
        if entrada.cuenta_id != 7:
            raise CuentaNoEncontradaException()
        self.apuntados.append(entrada)
        return len(self.apuntados)


# ── tickets: su port (lo que NECESITA, en sus palabras) y su use case ──
class GastoImposibleException(Exception): ...

class IGastos(ABC):
    @abstractmethod
    def apuntar(self, *, hogar_id: int, cuenta_id: int, total: Decimal, comercio: str) -> int: ...

def confirmar_ticket(gastos: IGastos, total: str, comercio: str) -> str:
    try:
        gasto = gastos.apuntar(hogar_id=1, cuenta_id=7, total=Decimal(total), comercio=comercio)
    except GastoImposibleException:
        return "ticket en revisión: la cuenta ya no existe"
    return f"ticket procesado: gasto {gasto}"


# ── el adapter de tickets hacia finanzas (anti-corruption layer): traduce ida y vuelta ──
class GastosEnFinanzas(IGastos):
    def __init__(self, apuntar: ApuntarMovimientoUseCase):
        self.apuntar_uc = apuntar
    def apuntar(self, *, hogar_id, cuenta_id, total, comercio):
        entrada = ApuntarMovimientoInputDTO(hogar_id, cuenta_id, -total, comercio)  # un ticket es un gasto
        try:
            return self.apuntar_uc.ejecutar(entrada)
        except CuentaNoEncontradaException as e:  # el error de finanzas no sale de aquí
            raise GastoImposibleException() from e

class GastosFake(IGastos):  # el fake de los tests de tickets: ni finanzas ni base de datos
    def __init__(self, falla=False):
        self.falla = falla
    def apuntar(self, **datos):
        if self.falla:
            raise GastoImposibleException()
        return 99


finanzas = ApuntarMovimientoUseCase()
print(confirmar_ticket(GastosEnFinanzas(finanzas), "4.85", "Mercadona"))
print("en finanzas:", finanzas.apuntados)
print(confirmar_ticket(GastosFake(), "4.85", "Mercadona"))
print(confirmar_ticket(GastosFake(falla=True), "4.85", "Mercadona"))
```

```bash
python3 acl.py
```

```text
ticket procesado: gasto 1
en finanzas: [ApuntarMovimientoInputDTO(hogar_id=1, cuenta_id=7, importe=Decimal('-4.85'), concepto='Mercadona')]
ticket procesado: gasto 99
ticket en revisión: la cuenta ya no existe
```

Cambia `cuenta_id=7` por `cuenta_id=8` en `confirmar_ticket` y vuelve a ejecutarlo: la primera línea pasa a `ticket en revisión: la cuenta ya no existe` y `en finanzas: []`.

Lo que tienes que ver:

- **`confirmar_ticket` no importa nada de finanzas**: ni el InputDTO, ni la excepción. Si finanzas renombra `ApuntarMovimientoInputDTO`, solo cambia el *adapter*. Tampoco sabe que en finanzas un gasto es un importe negativo: eso también lo traduce el *adapter*.
- **El error cruza la frontera traducido**: `CuentaNoEncontradaException` (de finanzas) llega a tickets como `GastoImposibleException` (suyo). Un `except` del núcleo de tickets nunca menciona otra app. Esto es el laboratorio, donde el núcleo **decide** algo con el error. En Gastos no hace falta todavía: los errores de finanzas son `DominioException` del *shared kernel* y llegan a la API tal cual, así que `GastosEnFinanzas` traduce tipos y signos, no errores (88b §7.4, y "Errores típicos").
- **El *fake* sustituye a finanzas entera**: así se prueban los *use cases* de tickets en el *job* del CI sin PostgreSQL.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Port* de la app que pide (`IGastos`, `IMovimientos`) | El núcleo dice lo que necesita en sus palabras | El *use case* importa `finanzas.application…`: el núcleo de tickets depende del de finanzas |
| *Adapter* hacia la otra app (`infrastructure/finanzas/`) | Traduce InputDTOs y tipos (y los errores, cuando el núcleo tiene que decidir algo con ellos) en un solo archivo (*anti-corruption layer*) | Cada cambio de finanzas rompe código repartido por tickets |
| `ApuntarMovimientosUseCase` | La puerta de entrada de los **procesos** (ticket, extracto, *seed*): reconoce comercio y categoría, un `INSERT` | Cada proceso reinventa el reconocimiento… o escribe con el ORM |
| *Use cases* de consulta en todas las apps | Toda lectura cruza la misma frontera (`I<X>QueryService` → `Pagina[T]` → OutputDTO), también el *backoffice* | Las *views* leen `QuerySet`s: la lectura queda atada a DRF y no la puede reutilizar un comando o el agente de IA |
| `Actor.sistema(en_nombre_de=…)` / `Actor.soporte(…)` | Quién actúa cuando no es una petición del hogar | Los gastos de un ticket sin `creado_por`; el *backoffice* sin auditoría con su usuario |
| `name=` (Celery) y `ruta_estable` (`django.tasks`) | La *task* conserva su identidad al moverla | Los mensajes en cola no encuentran su función; el ticket va a la cola equivocada |
| Publicador que encola por nombre (`current_app.tasks[...]`, `import_string`) | El publicador (abajo) no importa `infrastructure/tasks/` (arriba) | Un ciclo de capas que import-linter rechaza |
| *Receivers* de cascada (`origin`) | Tombstones de lo que Django borra en cascada | Borrar un hogar deja sus movimientos vivos en la proyección de Kafka |
| La alarma (`vigilar`, `EXIGIR_CASOS_DE_USO`) | Una escritura sin *use case* falla en desarrollo y se registra en producción | El evento se pierde en silencio y nadie lo nota hasta que las estadísticas no cuadran |
| Contratos `protected` de import-linter | Los *adapters* de una app son suyos | Otra app importa su repositorio "porque está ahí" |

### Dónde encaja en Gastos

- **Antes**: el 87 dejó finanzas en hexagonal y `docs/arquitectura.md` con las convenciones; el resto de apps seguía en Django idiomático, con una red de *receivers* para sus escrituras.
- **Ahora**: las nueve apps con la misma estructura (`domain`, `application`, `infrastructure` con su `container.py`), 125 tests de dominio, *use cases* y *fakes* que corren sin base de datos y 21 contratos de import-linter.
- **Después**: el **89** aplica las mismas ideas al servicio de estadísticas en FastAPI; en la **Parte 7**, las *tools* del agente de IA son otro *adapter* de entrada que llama a estos mismos *use cases*.

### Compruébalo (sin mirar arriba)

<details>
<summary>Tickets necesita crear un gasto. ¿Por qué no importa directamente <code>finanzas.application.apuntar_movimientos_use_case</code> en su <i>use case</i>?</summary>

Porque el núcleo de tickets pasaría a depender del de finanzas: cualquier cambio en un InputDTO de finanzas rompería tickets, y los tests de tickets necesitarían finanzas montada. El *use case* depende de su *port* `IGastos`; el *adapter* `GastosEnFinanzas` (infraestructura de tickets) es el único que conoce los InputDTOs de finanzas y traduce sus errores.
</details>

<details>
<summary>Mueves <code>procesar_ticket</code> de <code>tickets/tasks.py</code> a <code>tickets/infrastructure/tasks/procesar_ticket_task.py</code> sin <code>name=</code>. Los tests pasan. ¿Qué se rompe en producción?</summary>

Celery nombra la *task* por su módulo: pasaría a llamarse `tickets.infrastructure.tasks.procesar_ticket_task.procesar_ticket`. Los mensajes ya encolados con el nombre viejo no encontrarían función, y `CELERY_TASK_ROUTES = {"tickets.tasks.*": {"queue": "ocr"}}` dejaría de mandarla a la cola de los *workers* con Tesseract. En `django.tasks` pasa lo mismo con la ruta que guarda la cola: por eso `ruta_estable("hogares.tasks")` y un `hogares/tasks.py` que la reexporta.
</details>

<details>
<summary>Borras un hogar con 300 movimientos. Ningún <i>use case</i> de finanzas se ejecuta. ¿Quién escribe los tombstones en el <i>outbox</i>, y cómo sabe que no son borrados "normales"?</summary>

Un *receiver* de `post_delete` en `eventos`, solo para cascadas. Django pasa `origin` (el objeto o `QuerySet` con el que empezó el borrado): si es **otro** objeto (el hogar), es una cascada y nadie más va a publicarlo. Si el borrado empezó por el propio movimiento (o por un `QuerySet` de movimientos de un *use case*), el *use case* ya lo publicó y el *receiver* no hace nada.
</details>

<details>
<summary>En producción, alguien añade un comando que hace <code>Movimiento.objects.filter(...).update(...)</code>. ¿Salta la alarma?</summary>

No: `update()` no emite `post_save` (por eso los *use cases* en bloque publican sus eventos a mano). La alarma cubre `save()` y `delete()`; para `update()` y `bulk_create` la defensa es la otra: import-linter (un comando es un *adapter* de entrada y solo debería llamar al contenedor) y la revisión. Es una red, no un muro.
</details>

> **Ahora sí, el detalle.** §1 repasa el punto de partida y el orden del refactor; §2, las decisiones nuevas entre apps; §3 a §12 (de 88a a 88c) recorren cada app (el `core`, lo que finanzas ofrece a las demás y las ocho restantes); 88c §13 cambia la red por la alarma; 88c §14 extiende import-linter a todas las apps; 88c §15 son los tests, 88c §16 la verificación y 88c §17 las convenciones al día.

---

## 1. El punto de partida y el orden

El módulo 87 dejó tres cosas:

- **finanzas en hexagonal**: BOs, *use cases* con sus InputDTOs y OutputDTOs, interfaces (`ABC`), *command repositories* y *query services*, y `infrastructure/container.py`.
- **`docs/arquitectura.md`** con las convenciones (capas, nombres, tests por capa) y una sección "mientras dure la migración".
- **Una red de seguridad** en `finanzas/infrastructure/signals/receivers.py` y `eventos/receptores.py` (con las piezas comunes en `core/infrastructure/signals/red_de_seguridad.py`): *receivers* de `post_save`/`post_delete` que publicaban los avisos de lo que **otras** apps guardaban con el ORM. Lo que guardaba un *use case* venía marcado y los *receivers* lo saltaban.

Las otras ocho apps seguían con la estructura de Django de siempre: `models.py`, `services.py`, `api/`, `tasks.py`, `signals.py`. Así estaban, por ejemplo, tickets y eventos:

```text
tickets/                         eventos/
├── api/{serializers,urls,views} ├── kafka.py, topics.py      clientes y topics de Kafka
├── exceptions.py                ├── models.py                 EventoPendiente (el outbox)
├── ia.py        cliente de la IA├── registro.py               escribir en el outbox
├── ocr.py       Tesseract       ├── receptores.py             post_save/post_delete → outbox
├── metricas.py                  ├── relay.py                  outbox → Kafka
├── models.py                    ├── metricas.py, tasks.py
├── services.py  todo el proceso └── management/commands/…
├── signals.py, tasks.py
```

El refactor va **de dentro afuera y de lo que nadie usa a lo que todos usan**, con la suite completa en verde después de cada paso:

| Paso | Qué | Por qué en este orden |
|---|---|---|
| 1 | `core`: `Actor.sistema(en_nombre_de)`, `Actor.soporte`, `IReloj.ahora`, `ruta_estable` y lo que quedaba suelto en `core/` (*logging*, telemetría, *circuit breaker*, *health checks*…) en `core/infrastructure/` | Lo usan todas las apps de después |
| 2 | finanzas: lo que ofrece a los procesos (`ApuntarMovimientosUseCase`, conciliar, eliminar en bloque) y el *outbox* como *port* del publicador. Incluye lo mínimo de eventos que pide ese publicador: `IOutbox`, su *adapter* `OutboxDjango` y `container.outbox()` (88c §9.1-§9.3); el resto de eventos espera al paso 7 | tickets e importaciones lo necesitan antes de migrar |
| 3 | hogares | Lo usan todas (la base de las vistas anidadas, los permisos, `hogar_creado`) |
| 4 | usuarios | Independiente; un subdominio genérico (88b §6) |
| 5 | tickets | El primer cliente de `ApuntarMovimientos` |
| 6 | importaciones | El cliente grande: lotes, conciliación, deshacer |
| 7 | eventos | Cuando ya nadie escribe en el *outbox* por su cuenta |
| 8 | informes, notificaciones | Consumidores: solo leen y escuchan |
| 9 | *backoffice* | Usa los *use cases* de tickets, importaciones y finanzas |
| 10 | Retirar la red de seguridad; la alarma | Cuando ya no queda ninguna escritura sin *use case* |
| 11 | import-linter para todas las apps, CI, `docs/arquitectura.md` | Fijar lo conseguido |

Lo que **no** cambia, y se comprueba en 88c §16: las rutas de la API, sus respuestas y el esquema OpenAPI (byte a byte), los nombres de las *tasks*, los mensajes de Kafka y el *frontend*.

---

## 2. Las decisiones nuevas: cómo se hablan las apps

El 87 decidió cómo es **una** app por dentro. Con nueve, hacen falta reglas para lo que pasa **entre** ellas. Todas quedan en `docs/arquitectura.md` (88c §17).

### 2.1 Escribir en otra app: su contenedor, desde un *adapter* propio

Una app nunca escribe en las tablas de otra. Si tickets necesita un gasto, **se lo pide a finanzas** con un *use case* de finanzas, que aplica sus reglas, audita si toca, publica sus eventos y abre su transacción (que se une a la del que pide: `transaction.atomic` anidado es un *savepoint*).

Pero el *use case* de tickets no importa finanzas: declara un *port* en su capa de aplicación (`tickets/application/ports/i_gastos.py: IGastos`) con lo que necesita **en su idioma** ("el gasto de este ticket": un total positivo, un comercio, una categoría sugerida por la IA). Un *adapter* de la infraestructura de tickets (`tickets/infrastructure/finanzas/gastos_en_finanzas.py: GastosEnFinanzas`) lo implementa llamando a `finanzas.infrastructure.container`. Es el patrón ***anti-corruption layer***: el único archivo de tickets que sabe cómo es finanzas por dentro, y la carpeta lleva el nombre de la app con la que habla.

- **Por qué un *adapter* y no llamar al contenedor desde el *use case***: el contenedor de finanzas importa el ORM, así que el *use case* de tickets dejaría de ser Python puro. Con el *adapter*, el núcleo de tickets sigue sin Django y sus tests usan un *fake* de `IGastos`.
- **Por qué el contenedor y no el repositorio de finanzas**: el repositorio guarda; el *use case* decide (reglas, auditoría, eventos). Saltárselo es exactamente lo que hacía `Movimiento.objects.create`.
- **Lo que se le pide a la otra app es su InputDTO**, no un modelo: ids y valores (`ApuntarMovimientosInputDTO(hogar_id, actor, cuenta_id, origen, movimientos)`).

**El *outbox* es el caso contrario, a propósito.** `IOutbox` lo declara eventos (`eventos/application/ports/i_outbox.py`), no cada app que publica, y los publicadores de finanzas y hogares importan esa interfaz y piden su implementación a `eventos.infrastructure.container`. Quien lo usa no es el núcleo de finanzas, sino su publicador (`infrastructure/messaging/`), que ya es un *adapter*: el núcleo sigue viendo solo `IPublicadorEventos`. No hay nada que traducir (el mensaje tiene el formato del contrato de Kafka, que es de eventos, 88c §9.1), y un *port* propio en cada app serían interfaces iguales. La regla: ***port* propio y *anti-corruption layer* cuando quien pide es un *use case***; **la interfaz que publica la otra app cuando quien pide ya es infraestructura**.

### 2.2 Leer de otra app: sus *query services* (y sus modelos)

Leer no tiene reglas que saltarse. Los *adapters* de tickets, importaciones e informes leen con los *query services* de finanzas (`CuentaQueryServiceORM.existe`, `MovimientoQueryServiceORM.huellas_existentes`, `DashboardQueryServiceORM`), que devuelven *read models* del dominio de finanzas y nunca un `QuerySet`; las FK siguen apuntando a `finanzas.models` o `hogares.models` (el `<app>/models.py` puerta de entrada, como en el 87). Es el CQRS del 87 aplicado entre apps: **escritura por la puerta, lectura por la ventana**. Hay una excepción, a la vista: `OutboxDjango` (eventos) lee `Movimiento` con el ORM (`finanzas.models`) para escribir en el *outbox* el estado completo de cada movimiento, en la misma transacción y en bloque, y se lo pasa a `eventos/domain/services/mensajes.py`. Un *query service* de finanzas que devolviera *read models* sería lo estricto; aquí pesa más que el *outbox* es infraestructura de mensajería, que lee lo que publica en el formato del contrato de Kafka (módulo 85), y que hacerlo en dos saltos costaría una conversión por fila.

### 2.3 Avisar: *signals* del publicador, al confirmar

Las *signals* de cada app (`ticket_terminado`, `importacion_terminada`, `informe_generado`, `presupuesto_superado`, `hogar_creado`, `miembros_cambiados`) siguen siendo el contrato público de sus avisos (módulo 15). Viven en `infrastructure/signals/<app>_signals.py`.

- **Quién y cuándo**: **solo las envía el publicador**, al traducir un evento de dominio, y con `on_commit` (si la transacción se deshace, no hay aviso).
- **La excepción, `hogar_creado`**: se envía **dentro** de la transacción, porque finanzas crea en ella las categorías por defecto (nunca hay un hogar sin categorías). Lleva `hogar_id` y no el modelo: el evento de dominio (`HogarCreadoEvent`) solo trae el id, y su único *receiver* (el de finanzas) solo necesita el id para su *use case*; cargar el modelo sería una consulta que nadie usa.
- **Qué llevan las demás**: lo que leen sus *receivers*. Casi todas, su modelo (`ticket=`, `importacion=`, `informe=`, `presupuesto=`), que el publicador carga ya tras el *commit*: es el contrato de siempre, y quien las recibe (notificaciones) lee los campos que necesita. `miembros_cambiados` lleva el `usuario_id` cuyos grupos del WebSocket cambian.

Es una regla más laxa que la de los *use cases*, y a propósito: una *signal* es un aviso dentro del monolito, no una frontera de dominio. Si notificaciones se fuera a otro servicio, sus avisos pasarían por el *outbox* con ids, como los de Kafka.

### 2.4 Quién actúa cuando no es una persona del hogar

`Actor` (módulo 87) tenía `Actor.sistema()` sin usuario. Ahora hay dos variantes:

- **`Actor.sistema(en_nombre_de=usuario_id)`**: un proceso que trabaja para alguien. La tarea que procesa el ticket de Ana crea el gasto con `creado_por = Ana`; el permiso se comprobó al subir el ticket. Lo mismo para los lotes de una importación. Es una decisión: **el trabajo aceptado se termina**. Si a Ana la expulsan del hogar entre la subida y el final de la tarea (minutos, o los reintentos), el gasto se crea igualmente a su nombre. La alternativa sería que el *use case* preguntara a un *port* si sigue siendo miembro y, si no, dejara el ticket en revisión; para un gasto que ella misma subió, no compensa.
- **`Actor.soporte(usuario_id)`**: el personal del *backoffice*. No es miembro del hogar; dentro de él actúa como administrador, y la auditoría lo apunta con su usuario. Lo que puede hacer en el *backoffice* lo deciden los permisos de su grupo (módulo 79), comprobados en el *adapter* de entrada.

### 2.5 Las *tasks* conservan su identidad

Mover `tickets/tasks.py` a `tickets/infrastructure/tasks/procesar_ticket_task.py` cambia el módulo de la función, y el módulo es parte de la identidad de una *task*:

- **Celery** la nombra `"<módulo>.<función>"` y guarda ese nombre en cada mensaje. `name="tickets.tasks.procesar_ticket"` lo fija (como el 87 hizo con la de presupuestos). Además, `CELERY_TASK_ROUTES = {"tickets.tasks.*": {"queue": "ocr"}}` enruta **por nombre**: sin `name=`, el ticket iría a la cola `default`, la de los *workers* sin Tesseract.
- **`django.tasks`** (los emails, módulo 26) no tiene `name=`. El *backend* de base de datos guarda `task.module_path` (`"hogares.tasks.enviar_invitacion"`) y el *worker* hace `import_string()` de esa ruta. La solución tiene dos partes: un decorador `ruta_estable("hogares.tasks")` que fija `__module__` de la función, y un `hogares/tasks.py` de una línea que la reexporta para que la ruta se pueda importar. Tiene un coste: `__module__` deja de decir dónde está el código, y lo leen también las trazas, `inspect.getmodule`, `pickle` y un *logger* que se llame como el módulo. La alternativa, para un solo despliegue, es vaciar la cola `emails` antes de desplegar (o una *data migration* que reescriba `task_path` en las filas pendientes); `ruta_estable` evita tener que coordinarlo.

> 🔎 **Comprobado**: `task(queue_name="emails")` sobre una función con `__module__ = "hogares.infrastructure.tasks.enviar_invitacion_task"` da `module_path == "hogares.infrastructure.tasks.enviar_invitacion_task.enviar_invitacion"`; con `@ruta_estable("hogares.tasks")`, `"hogares.tasks.enviar_invitacion"`. `django_tasks_db` guarda exactamente ese texto en la columna `task_path`, y el *worker* lo resuelve con `import_string`. Quitar el `name=` de `procesar_ticket` hace fallar el test de 88c §13.3 con `Extra items in the left set: 'tickets.infrastructure.tasks.procesar_ticket_task.procesar_ticket'`.

### 2.6 El publicador encola por nombre

Las capas del 87 ponen `infrastructure.tasks` (*adapter* de entrada) **por encima** de `infrastructure.container` e `infrastructure.messaging`: una *task* pide un *use case* al contenedor, y el contenedor monta el publicador. Si el publicador importara `infrastructure/tasks/` para hacer `procesar_ticket.delay()`, habría un ciclo. El publicador encola **por el nombre estable**, que es justo lo que viaja en el mensaje:

- Celery: `current_app.tasks["tickets.tasks.procesar_ticket"].delay(ticket_id)`.
- `django.tasks`: `import_string("hogares.tasks.enviar_invitacion").enqueue(invitacion_id)`.

Los nombres son constantes del publicador (`PROCESAR_TICKET`) y las *tasks* las usan en su `name=`: un solo sitio.

### 2.7 Las cascadas no pasan por *use cases*

`EliminarHogarUseCase` borra el hogar y `on_delete=CASCADE` se lleva sus cuentas, movimientos, membresías, tickets, importaciones… Ojo con quién borra: **no es PostgreSQL**, es Django. Su `Collector` carga los hijos, emite `pre_delete`/`post_delete` por cada uno y lanza los `DELETE`; por eso existe `origin`. Ningún *use case* de finanzas ni de hogares se ejecuta por cada hijo (el BO, sus reglas y su auditoría no pintan nada en un borrado en bloque), pero la proyección de Kafka necesita un *tombstone* por cada movimiento y cada membresía, y los WebSockets de los miembros tienen que cambiar de grupo.

> ⚠️ Con la cascada **de la base de datos** (`db_on_delete=DB_CASCADE`, Django 6.1; módulos 06 y 15) no se emite ninguna *signal*: los *tombstones* de este apartado se perderían en silencio. Si algún día pasas a `DB_CASCADE` por rendimiento, los *tombstones* tienen que salir de otro sitio (el *use case*, con una consulta de ids y un `bulk_create` antes de borrar).

Django lo dice en el argumento **`origin`** de `pre_delete`/`post_delete` (desde la 4.1): el objeto o el `QuerySet` con el que empezó el borrado. `es_cascada()`, en `core/infrastructure/signals/red_de_seguridad.py`:

- `origin` es la propia instancia → borrado directo (lo ha publicado su *use case*).
- `origin` es un `QuerySet` del mismo modelo → borrado en bloque de un *use case* (`EliminarMovimientosUseCase`), ya publicado.
- `origin` es **otro** objeto (el hogar) o un `QuerySet` de otro modelo → **cascada**: la publica el *receiver* de eventos o de notificaciones.

### 2.8 De la red de seguridad a la alarma

Cuando ninguna app escribe ya con el ORM, los *receivers* de la red no tienen nada que recoger… salvo lo que alguien escriba mañana sin *use case*. Ese evento se perdería en silencio (el *dashboard* se invalida tarde, la proyección de estadísticas no se entera nunca). Así que los *receivers* se quedan, pero **no publican: vigilan** (figura de abajo):

![post_save/post_delete de Movimiento: si lo guardó un repositorio, si es en bloque desde un use case, si son datos de partida de un test o si es una cascada, no pasa nada; si no, la alarma](img/88-alarma.svg)

- En desarrollo, tests y E2E (`EXIGIR_CASOS_DE_USO = True`), **una excepción** (`EscrituraSinCasoDeUsoException`): el test o la pantalla fallan donde está la escritura.
- En producción, **un `logger.error`**: el cambio ya está hecho; tirar la petición sería peor (la misma política que `EVENTOS_EXIGIR_TRANSACCION` del módulo 85).
- Los datos de partida de los tests (*factories*) no son cambios de la aplicación, como un `loaddata` (`raw=True`): se crean dentro de `escrituras_directas()`.

### 2.9 Qué se queda como CRUD, y qué es un subdominio genérico

La regla del 87 se mantiene: **se extrae a *use case* con la primera regla o el primer efecto**. Se quedan sobre el ORM: crear y editar cuentas (finanzas, módulo 87), `/auth/me/` (los datos de quien ha iniciado sesión), marcar notificaciones como leídas (un `UPDATE` del propio usuario, en `database/services/marcar_leidas.py`) y, en el *backoffice*, activar un usuario o pausar una tarea programada (un `PATCH` con su auditoría de siempre).

**usuarios** es un ***generic subdomain***: registro, contraseñas y enlaces de un solo uso ya los resuelve Django (`AbstractBaseUser`, `validate_password`, `default_token_generator`) y simplejwt. Se usan **detrás de interfaces** (el repositorio `ICuentaCommandRepository` de usuarios, que guarda la cuenta de una persona y no tiene nada que ver con el de las cuentas bancarias de finanzas, y los *ports* `IPoliticaDeContrasenas`, `IEnlaces` e `ISesiones`) para que los *use cases* se prueben sin base de datos, pero no se reescriben. `usuarios/managers.py` se queda donde está: las *migrations* lo importan por esa ruta.

### 2.10 Leer, también por la frontera

La regla de lectura del 87 vale para las nueve apps: **toda lectura cruza la misma frontera que una escritura**. Una *view* no tiene `QuerySet`: su `list()` traduce los *query params* a un InputDTO (con las piezas de DRF de siempre, para conservar validaciones y esquema), pide el *use case* de consulta (`ListarTicketsUseCase`, `ObtenerHogarUseCase`, `ListarAuditoriaUseCase`…), que pregunta a su `I<X>QueryService` y devuelve una `PaginaOutputDTO[...]`; un *presenter* le da la forma que lee el *serializer* de siempre, y `paginator.respuesta()` escribe el JSON de siempre.

- **El detalle y el 404, igual**: `retrieve()` y las acciones (`confirmar`, `reprocesar`, `filas`…) leen con `Obtener<X>UseCase`; si devuelve `None`, `consultas.no_encontrado(Modelo)` es el mismo 404 que daba `get_object()`.
- **El *backoffice* también**: no tiene dominio, pero sí sus *query services* de soporte (`ITicketSoporteQueryService`…) y sus *use cases* de consulta, con la búsqueda (`?search=`) resuelta en el *query service* con las mismas reglas que `SearchFilter` (`core/infrastructure/database/busqueda.py`).
- **El `QuerySet` no sale de infraestructura**: es lo que permite que un comando, una *task* o las *tools* del agente (Parte 7) lean exactamente lo mismo que la API, sin DRF.

---

## 3. `core`: lo que necesitan todas

El *shared kernel* crece poco, y solo con lo que usan varias apps.

### 3.1 Lo que ya era de todas: en core desde el 87

`normalizar` (la usan finanzas, tickets e importaciones: la huella de cada fila del extracto tiene que normalizar igual que el reconocimiento de comercios), `ListadoDelHogarQuery` (la *query* de los listados sin filtros) y, en `core/infrastructure/api/views/`, `consultas.py` y `roles.py` (las piezas que usan las *views* de todas las apps) nacieron en el *shared kernel* en el módulo 87, con sus tests y sus *fakes*. Aquí no se mueven: lo que cambia es que ahora las usan las nueve apps.

Si comparas con el repo: el *commit* `87` aún tiene estas piezas (y los *fakes* de §3.7) dentro de `finanzas/`, y es el *commit* `88` el que las lleva a `core/`; por eso aparecen en `git show --stat` del 88. El código es el mismo que enseña el 87.

### 3.2 `Actor.sistema(en_nombre_de)`, `Actor.soporte` e `IReloj.ahora`

```diff
diff --git a/backend/core/domain/vo/actor.py b/backend/core/domain/vo/actor.py
--- a/backend/core/domain/vo/actor.py
+++ b/backend/core/domain/vo/actor.py
@@ -1,3 +1,3 @@
-# core/domain/vo/actor.py — quién pide un use case y con qué rol (módulo 87)
+# core/domain/vo/actor.py — quién pide un use case y con qué rol (módulos 87 y 88)
 from dataclasses import dataclass
 
@@ -18,7 +18,18 @@ class Actor:
 
     @classmethod
-    def sistema(cls) -> "Actor":
-        """Procesos internos (crear las categorías de un hogar nuevo, tareas programadas): sin usuario."""
-        return cls(usuario_id=None, rol=Rol.ADMIN)
+    def sistema(cls, en_nombre_de: int | None = None) -> "Actor":
+        """Procesos internos (crear las categorías de un hogar nuevo, tareas programadas).
+
+        `en_nombre_de` (módulo 88): el proceso trabaja para alguien (el OCR del ticket que subió Ana, la importación
+        que confirmó Luis). Lo que cree queda a su nombre (`creado_por`); el permiso se comprobó al pedirlo.
+        """
+        return cls(usuario_id=en_nombre_de, rol=Rol.ADMIN)
+
+    @classmethod
+    def soporte(cls, usuario_id: int) -> "Actor":
+        """El personal de soporte en el backoffice (módulos 79 y 88). No es miembro del hogar: lo que puede hacer lo
+        deciden los permisos de su grupo (los comprueba el backoffice); dentro del hogar actúa como un administrador
+        y la auditoría lo apunta con su usuario."""
+        return cls(usuario_id=usuario_id, rol=Rol.ADMIN)
 
     def exigir(self, minimo: Rol) -> None:
```

Los dos dan `Rol.ADMIN`: el permiso de verdad ya se comprobó en otro sitio (al subir el ticket; en los permisos del grupo de soporte). Lo que cambia es **a nombre de quién** queda lo que se haga: `creado_por` de un movimiento, `usuario` de un registro de auditoría.

Los procesos de este módulo apuntan **cuándo** pasa algo (el ticket procesado, la importación terminada, la invitación que caduca). El *port* del reloj crece un método, para que esos *use cases* se sigan probando con una hora fija:

```diff
diff --git a/backend/core/application/ports/i_reloj.py b/backend/core/application/ports/i_reloj.py
--- a/backend/core/application/ports/i_reloj.py
+++ b/backend/core/application/ports/i_reloj.py
@@ -1,10 +1,10 @@
-# core/application/ports/i_reloj.py (módulo 87)
+# core/application/ports/i_reloj.py (módulos 87 y 88)
 from abc import ABC, abstractmethod
-from datetime import date
+from datetime import date, datetime
 
 
 class IReloj(ABC):
-    """Qué día es hoy. En Django, el de verdad; en los tests, una fecha fija."""
+    """Qué día es hoy (en la zona que se pida) y qué hora es (aware, en UTC). En Django, los de verdad; en los tests, fijos."""
 
     @abstractmethod
     def hoy(self, zona: str | None = None) -> date:
@@ -10,0 +11,4 @@
+
+    @abstractmethod
+    def ahora(self) -> datetime:
+        """Con zona horaria (aware): caducidades, fechas de proceso, marcas de publicación (módulo 88)."""
diff --git a/backend/core/infrastructure/clock/reloj_django.py b/backend/core/infrastructure/clock/reloj_django.py
--- a/backend/core/infrastructure/clock/reloj_django.py
+++ b/backend/core/infrastructure/clock/reloj_django.py
@@ -1,5 +1,5 @@
-# core/infrastructure/clock/reloj_django.py — IReloj con Django (módulo 87)
-from datetime import date
+# core/infrastructure/clock/reloj_django.py — IReloj con Django (módulos 87 y 88)
+from datetime import date, datetime
 from zoneinfo import ZoneInfo
 
 from django.utils import timezone
@@ -11,3 +11,6 @@
     def hoy(self, zona: str | None = None) -> date:
         # Sin zona, la del proyecto (TIME_ZONE). La del hogar ya está validada (comprobar_zona_horaria)
         return timezone.localdate(timezone=ZoneInfo(zona)) if zona else timezone.localdate()
+
+    def ahora(self) -> datetime:
+        return timezone.now()  # aware, en UTC: como auto_now y los DateTimeField
```

### 3.3 Auditar muchos de una vez

Deshacer una importación de 500 movimientos se audita **uno a uno**, pero no con 500 `INSERT`: con `IAuditoria.registrar_varios`, el mismo que usa recategorizar desde el módulo 87 (un `bulk_create` para todos los registros). La interfaz y su *adapter* no cambian.

`AuditoriaDjango` busca el `content_type` de cada registro con `ContentType.objects.get_by_natural_key` (87 §5.6), que está en la *cache* de `ContentType` desde la primera llamada: el `bulk_create` es la única consulta.

### 3.4 Quién publica los eventos de una escritura

`core/infrastructure/signals/red_de_seguridad.py` ya marcaba en el 87 las instancias que guarda un repositorio (`publicados_por_caso_de_uso`). Ahora tiene todo lo de §2.7 y §2.8: los dos contextos (`en_un_caso_de_uso`, `escrituras_directas`), `es_cascada` y `vigilar`. A `vigilar` la llaman los *receivers* de `post_save`/`post_delete` de finanzas y hogares (88c §13.1):

```python
# core/infrastructure/signals/red_de_seguridad.py — quién publica los eventos de una escritura (módulos 87 y 88)
#
# Los use cases publican sus eventos EXPLÍCITAMENTE (outbox y avisos internos). Si alguien guarda un movimiento con
# el ORM "solo esta vez", su evento se perdería EN SILENCIO (la proyección de estadísticas no se enteraría nunca).
# Por eso los receivers de post_save / post_delete de lo que tiene eventos no publican: VIGILAN. `vigilar()` falla en
# desarrollo y en los tests, y en producción deja un error en el log (como EVENTOS_EXIGIR_TRANSACCION del módulo 85).
import logging
from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings

from core.infrastructure.signals.escritura_sin_caso_de_uso_exception import EscrituraSinCasoDeUsoException

logger = logging.getLogger(__name__)
_ATRIBUTO = "_eventos_del_caso_de_uso"
_directas: ContextVar[bool] = ContextVar("escrituras_directas", default=False)


def publicados_por_caso_de_uso(instancia):
    """Marca la instancia de Django: la guarda un repositorio y sus eventos los publica el use case."""
    setattr(instancia, _ATRIBUTO, True)
    return instancia


def lo_publica_un_caso_de_uso(instancia) -> bool:
    return getattr(instancia, _ATRIBUTO, False)


@contextmanager
def en_un_caso_de_uso():
    """Para lo que un repositorio escribe en bloque (QuerySet.delete()): no hay instancias que marcar una a una."""
    token = _directas.set(True)
    try:
        yield
    finally:
        _directas.reset(token)


@contextmanager
def escrituras_directas():
    """Datos de partida que no son cambios de la aplicación (las factorías de los tests): sin eventos y sin alarma.

    Es la versión explícita de `raw=True` de loaddata. En el código de la aplicación no se usa: si hace falta,
    falta un use case.
    """
    token = _directas.set(True)
    try:
        yield
    finally:
        _directas.reset(token)


def es_cascada(instancia, origin) -> bool:
    """post_delete de un borrado en CASCADA: borrar un hogar se lleva sus movimientos; una categoría, sus hijas.

    Django pasa `origin` (la instancia o el QuerySet con el que empezó el borrado) desde la versión 4.1. Es cascada si
    el borrado empezó por OTRO objeto: otra instancia (aunque sea del mismo modelo) o un QuerySet de otro modelo.
    """
    if origin is None or origin is instancia:
        return False
    if hasattr(origin, "model"):  # un QuerySet: si es del mismo modelo, el borrado era de estas filas
        return origin.model is not type(instancia)
    return True


def vigilar(instancia, *, origin=None, raw=False) -> None:
    """Receiver de post_save / post_delete: ¿esta escritura viene de un use case (o de una cascada)?"""
    if raw or lo_publica_un_caso_de_uso(instancia) or _directas.get() or es_cascada(instancia, origin):
        return
    mensaje = (
        f"{type(instancia).__name__} {instancia.pk} se ha escrito con el ORM, sin use case: sus eventos se pierden"
    )
    if settings.EXIGIR_CASOS_DE_USO:  # en desarrollo y en los tests: que falle y se vea
        raise EscrituraSinCasoDeUsoException(mensaje)
    logger.error(mensaje)  # en producción: avisar, no romper (el cambio ya está hecho)
```

```python
# core/infrastructure/signals/escritura_sin_caso_de_uso_exception.py (módulo 88)
class EscrituraSinCasoDeUsoException(RuntimeError):
    """Se ha guardado o borrado con el ORM algo cuyos eventos solo publica un use case (la alarma)."""
```

- **Un `ContextVar`, no una variable global**: con ASGI (los WebSockets del módulo 76) varias peticiones comparten hilo; cada una ve su propio valor.
- **`en_un_caso_de_uso()` y `escrituras_directas()` hacen lo mismo** y se llaman distinto a propósito: el primero lo usa un repositorio (código de la aplicación); el segundo, las *factories* de los tests. Un `grep` de `escrituras_directas` en el código de la aplicación tiene que dar cero.
- **`raw=True`** es lo que pasa `loaddata` a los *receivers*: un *fixture* no es un cambio de la aplicación.
- **La excepción, en su propio archivo junto al *adapter***: no es un error del dominio (nadie la traduce a una respuesta HTTP); es la alarma de la infraestructura.

Settings: la alarma falla en desarrollo, tests y E2E, y avisa en producción:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -8,5 +8,5 @@ from celery.schedules import crontab
 from django.utils.translation import gettext_lazy as _
 
-from core.claves_jwt import publica_de
+from core.infrastructure.security.claves_jwt import publica_de
 
 BASE_DIR = Path(__file__).resolve().parent.parent.parent
@@ -55,5 +55,5 @@ MIDDLEWARE = [
     "django.middleware.security.SecurityMiddleware",
     "whitenoise.middleware.WhiteNoiseMiddleware",
-    "core.logging.request_id_middleware",
+    "core.infrastructure.logging.request_id.request_id_middleware",
     "django.contrib.sessions.middleware.SessionMiddleware",
     "django.middleware.locale.LocaleMiddleware",
@@ -163,5 +163,5 @@ CELERY_BEAT_SCHEDULE = {
 }
 
-# core/agrupar.py: throttle de tareas repetidas (módulo 76). Solo se desactiva en E2E.
+# core/infrastructure/tasks/agrupar.py: throttle de tareas repetidas (módulo 76). Solo se desactiva en E2E.
 AGRUPAR_TAREAS = True
 
@@ -235,5 +235,5 @@ LOGGING = {
     "version": 1,
     "disable_existing_loggers": False,
-    "filters": {"request_id": {"()": "core.logging.RequestIdFilter"}},
+    "filters": {"request_id": {"()": "core.infrastructure.logging.request_id.RequestIdFilter"}},
     "formatters": {
         "texto": {"format": "{asctime} {levelname} {name} [{request_id}] [{traza}] {message}", "style": "{"},
@@ -281,2 +281,6 @@ KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="localhost:9092
 # en producción se registra el error y se sigue: perder el evento es malo, tirar la petición, peor.
 EVENTOS_EXIGIR_TRANSACCION = False
+
+# ¿Fallar si se escribe con el ORM algo cuyos eventos solo publica un use case? En dev, tests y E2E sí; en producción
+# se registra el error y se sigue (core/infrastructure/signals/red_de_seguridad.py, módulo 88).
+EXIGIR_CASOS_DE_USO = False
diff --git a/backend/config/settings/dev.py b/backend/config/settings/dev.py
--- a/backend/config/settings/dev.py
+++ b/backend/config/settings/dev.py
@@ -28,2 +28,3 @@ STORAGES["default"] = {
 
 EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() falla en desarrollo
+EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus eventos) falla en desarrollo
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -4,5 +4,5 @@ DJANGO_SETTINGS_MODULE=config.settings.e2e uv run uvicorn config.asgi:applicatio
 """
 
-from core.claves_jwt import nueva_clave_privada, publica_de
+from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
 
 from .base import *  # noqa: F403
@@ -32,4 +32,5 @@ IA_API_KEY = "e2e"
 # Los tests entran muchas veces por minuto: el límite real de "login" (5/min, módulo 35) los haría fallar
 REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {**REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "login": "1000/min"}
+EXIGIR_CASOS_DE_USO = True  # módulo 88: los E2E también fallan si algo escribe sin use case
 
 # Módulo 85: una clave RSA nueva en cada arranque (cada worker de xdist, la suya); nada que configurar
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -1,3 +1,3 @@
-from core.claves_jwt import nueva_clave_privada, publica_de
+from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
 
 from .base import *  # noqa: F403
@@ -17,4 +17,5 @@ MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend
 
 EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() rompe el test
+EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus eventos) rompe el test
 
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
```

### 3.5 La ruta estable de las *tasks* de `django.tasks`

```python
# core/infrastructure/tasks/ruta_estable.py — el "name=" que django.tasks no tiene (módulo 88)
#
# Celery guarda en cada mensaje el NOMBRE de la tarea, y se fija con name= al moverlas. django.tasks guarda la
# RUTA de la función ("hogares.tasks.enviar_invitacion") en la tabla de la cola (django-tasks-db) y el worker la
# importa con import_string(). Mover la función a infrastructure/tasks/ cambia esa ruta: las tareas ya encoladas
# no encontrarían su función, y las que encole la web nueva no las entendería un worker viejo.
#
# La solución tiene dos partes: la función conserva su ruta de siempre (este decorador) y <app>/tasks.py la
# reexporta, para que esa ruta se pueda importar.


def ruta_estable(modulo: str):
    """Pon @ruta_estable("<app>.tasks") DEBAJO de @task: la tarea se encola con la ruta de antes."""

    def decorar(funcion):
        funcion.__module__ = modulo
        return funcion

    return decorar
```

Se usa así (hogares; usuarios, informes y notificaciones igual):

```python
# hogares/infrastructure/tasks/enviar_invitacion_task.py — el email de la invitación (django.tasks) (módulos 26, 71 y 88)
from django.conf import settings
from django.core.mail import send_mail
from django.tasks import task
from django.utils.translation import gettext as _

from core.infrastructure.tasks.ruta_estable import ruta_estable
from hogares.infrastructure.database.models.invitacion_model import Invitacion as InvitacionModel


# django.tasks guarda en la cola la RUTA de la función: ruta_estable() conserva la de siempre (hogares.tasks…)
# y hogares/tasks.py la reexporta para que se pueda importar (core/infrastructure/tasks/ruta_estable.py)
@task(queue_name="emails")
@ruta_estable("hogares.tasks")
def enviar_invitacion(invitacion_id: int) -> None:
    inv = InvitacionModel.objects.select_related("hogar", "invitado_por").get(pk=invitacion_id)
    enlace = f"{settings.FRONTEND_URL}/invitaciones/{inv.token}"
    send_mail(
        _("Te han invitado a «%(hogar)s»") % {"hogar": inv.hogar.nombre},
        _("%(quien)s te invita a compartir las cuentas de «%(hogar)s». Acepta aquí: %(enlace)s")
        % {
            "quien": inv.invitado_por.get_full_name() if inv.invitado_por else "",
            "hogar": inv.hogar.nombre,
            "enlace": enlace,
        },
        None,
        [inv.email],
    )
```

```python
# hogares/tasks.py — la ruta de siempre de la tarea de django.tasks (módulo 88). Vive en infrastructure/tasks/; la
# cola (django-tasks-db) la guarda por su ruta y el worker la busca aquí (core/infrastructure/tasks/ruta_estable.py).
from hogares.infrastructure.tasks.enviar_invitacion_task import enviar_invitacion

__all__ = ["enviar_invitacion"]
```

El orden de los decoradores importa: `@ruta_estable` va **debajo** de `@task`, para que cambie la función **antes** de que `task()` la envuelva.

### 3.6 Varios motivos para un mismo campo

Una contraseña débil puede tener tres motivos a la vez ("demasiado corta", "demasiado común", "parecida al email"). El *exception handler* acepta una lista en el error de dominio:

```diff
diff --git a/backend/core/infrastructure/api/exceptions/manejador_errores.py b/backend/core/infrastructure/api/exceptions/manejador_errores.py
--- a/backend/core/infrastructure/api/exceptions/manejador_errores.py
+++ b/backend/core/infrastructure/api/exceptions/manejador_errores.py
@@ -1,3 +1,3 @@
-# core/infrastructure/api/exceptions/manejador_errores.py — los errores, en el formato de la API (módulos 38 y 87)
+# core/infrastructure/api/exceptions/manejador_errores.py — los errores, en el formato de la API (módulos 38, 87 y 88)
 import logging
 
@@ -11,5 +11,5 @@ from core.domain.exceptions.cursor_no_valido_exception import CursorNoValidoExce
 from core.domain.exceptions.dominio_exception import DominioException
 from core.domain.exceptions.pagina_no_valida_exception import PaginaNoValidaException
-from core.logging import request_id_var
+from core.infrastructure.logging.request_id import request_id_var
 
 logger = logging.getLogger(__name__)
@@ -74,4 +74,5 @@ def manejador_errores(exc, context):
         if exc.campo:
             tipo, titulo = TITULOS[400]
-            return _problema(400, tipo, titulo, errors={exc.campo: [str(exc.mensaje)]})
+            mensajes = getattr(exc, "mensajes", None) or [str(exc.mensaje)]  # varios motivos (una contraseña débil)
+            return _problema(400, tipo, titulo, errors={exc.campo: mensajes})
         return _problema(exc.status, exc.codigo, exc.mensaje, detail=exc.contexto or None)
```

La excepción que trae `mensajes` es `ContrasenaNoValidaException`, de usuarios (88b §6.1); las demás siguen con su `mensaje` de siempre.

### 3.7 Los *fakes* del *shared kernel*, para todas las apps

Los *fakes* de las interfaces de core (auditoría, publicador, unidad de trabajo, reloj) viven en `core/tests/fakes/` desde el 87, uno por archivo, junto a los tests de quien declara el *port*. Ahora los usan los tests de las nueve apps: cada una monta su `Mundo` con estos y con los suyos:

```text
core/tests/fakes/
├── almacen_en_memoria.py
├── auditoria_fake.py
├── publicador_eventos_fake.py
├── reloj_fake.py
└── unidad_de_trabajo_fake.py
```

La unidad de trabajo falsa es la del 87 (87 §13.2), sin cambios; se repite aquí porque es la pieza que más usan los tests de las demás apps:

```python
# core/tests/fakes/unidad_de_trabajo_fake.py — IUnidadDeTrabajo en memoria que deshace de verdad (módulos 87 y 88)
import copy

from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo


class UnidadDeTrabajoFake(IUnidadDeTrabajo):
    """Una transacción de verdad para los fakes: si el bloque falla, todo vuelve a como estaba."""

    def __init__(self, *participantes):
        self._participantes = participantes
        self._copias: list = []
        self.confirmadas = self.deshechas = 0

    def __enter__(self):
        # memo: los participantes que se apuntan entre sí (presupuestos → movimientos) siguen apuntándose al
        # MISMO objeto tras deshacer, no a una copia
        memo = {id(p): p for p in self._participantes}
        self._copias.append([copy.deepcopy(p.__dict__, memo.copy()) for p in self._participantes])

    def __exit__(self, tipo, *_):
        copias = self._copias.pop()
        if tipo is None:
            self.confirmadas += 1
            return None
        self.deshechas += 1
        for participante, copia in zip(self._participantes, copias, strict=True):
            participante.__dict__.update(copia)
        return None  # la excepción sigue su camino
```

La unidad de trabajo falsa **deshace** a sus participantes (los repositorios en memoria, el publicador, la auditoría… y el *fake* de otra app, 88c §15.2) si el bloque falla: es lo que permite probar sin base de datos que un error a mitad no deja nada.

### 3.8 El resto de core, con la misma estructura

Lo que quedaba suelto en `core/` (piezas de los módulos 22, 29, 30, 39, 73, 79, 83 y 84) se ordena con el árbol de cualquier app. Ninguna cambia de comportamiento:

| En el 87 | En el 88 | Qué es |
|---|---|---|
| `core/logging.py` | `core/infrastructure/logging/request_id.py` | El `request_id` de cada petición en los *logs* (*middleware* y *filter*) |
| `core/telemetria.py` | `core/infrastructure/telemetry/telemetria.py` | OpenTelemetry: trazas, métricas y *logs* (módulo 84) |
| `core/circuito.py` | `core/infrastructure/cache/circuit_breaker.py` + `circuito_abierto_exception.py` | El *circuit breaker* de la IA, con su estado en Redis |
| `core/agrupar.py` | `core/infrastructure/tasks/agrupar.py` | El *throttle* de *tasks* repetidas |
| `core/tasks.py` | `core/infrastructure/tasks/limpiar_resultados_de_tareas_task.py` y `purgar_claves_idempotencia_task.py` | La limpieza de resultados de Celery y la purga diaria de las `Idempotency-Key` (`name=` de siempre) |
| `core/seguridad.py` | `core/infrastructure/security/bloqueo_de_logins.py` | Lo propio del bloqueo de django-axes (módulo 29): el email del intento, la IP detrás de Caddy y el 429. `AXES_*_CALLABLE` apunta aquí |
| `core/archivos.py` | `core/infrastructure/storage/huella_archivo.py` | La huella SHA-256 de un archivo subido |
| `core/hojas_de_calculo.py` | `core/infrastructure/hojas_de_calculo/celdas_de_texto.py` | El texto de un CSV sin fórmulas (*CSV injection*). Es del formato de salida, no una regla del negocio: lo usan los *adapters* que escriben hojas de cálculo, como el `MovimientoViewSet` |
| `core/consultas.py`, `core/grupos.py`, `core/auditoria.py` | `core/infrastructure/database/{consultas,grupos,auditoria_de_modelos}.py` | Contadores en subconsultas, los grupos de permisos, auditar un modelo (*backoffice*) |
| `core/views.py` | `core/infrastructure/api/views/health.py` | *Liveness* y *readiness* (módulo 83) |
| `core/models.py` | `core/infrastructure/database/models/` (un archivo por modelo) | `ModeloConFechas`, `Adjunto`, `RegistroAuditoria`, `ClaveIdempotencia`; `core/models.py` es la puerta de entrada |

Los *settings* (`MIDDLEWARE`, el *filter* de `LOGGING`, `prod.py`) y `config/urls.py` apuntan a las rutas nuevas; las *migrations* no cambian (mismas tablas, mismo `app_label`).

---

## 4. finanzas: lo que ofrece a las demás apps

finanzas ya era hexagonal. Lo que cambia es que ahora tiene **clientes**: tickets, importaciones, el *backoffice* y el *seed*. Cada uno necesita algo que una persona en la API no necesitaba.

### 4.1 El dominio: la huella del banco y el gasto "propuesto"

```diff
diff --git a/backend/finanzas/domain/bo/movimiento.py b/backend/finanzas/domain/bo/movimiento.py
--- a/backend/finanzas/domain/bo/movimiento.py
+++ b/backend/finanzas/domain/bo/movimiento.py
@@ -1,3 +1,3 @@
-# finanzas/domain/bo/movimiento.py — el business object Movimiento y sus reglas (módulo 87)
+# finanzas/domain/bo/movimiento.py — el business object Movimiento y sus reglas (módulos 87 y 88)
 from dataclasses import dataclass, field, fields, replace
 from datetime import date
@@ -11,4 +11,5 @@ from finanzas.domain.exceptions.concepto_vacio_exception import ConceptoVacioExc
 from finanzas.domain.exceptions.fecha_futura_exception import FechaFuturaException
 from finanzas.domain.exceptions.importe_cero_exception import ImporteCeroException
+from finanzas.domain.exceptions.movimiento_ya_conciliado_exception import MovimientoYaConciliadoException
 
 
@@ -58,4 +59,8 @@ class Movimiento(IAuditable):
     revisado: bool = True
     creado_por_id: int | None = None
+    # La fila del extracto del banco con la que se ha conciliado (módulos 75 y 88): sha256 de cuenta, fecha, importe,
+    # concepto y nº de ocurrencia. Importaciones no escribe en esta tabla: se lo pide a finanzas, y la regla "una
+    # fila del banco por movimiento" vive aquí.
+    huella: str = ""
     id: int | None = None
 
@@ -91,4 +96,22 @@ class Movimiento(IAuditable):
         return {"categoria_id": categoria_id, "revisado": True}
 
+    @property
+    def es_propuesta(self) -> bool:
+        """Lo creó un proceso (un ticket, un extracto) y nadie lo ha revisado: aún no es un dato de nadie."""
+        return not self.revisado and self.origen != Origen.MANUAL
+
+    @property
+    def conciliado(self) -> bool:
+        return bool(self.huella)
+
+    def conciliar(self, huella: str) -> None:
+        """El gasto apuntado a mano "absorbe" la fila del banco: no se importará otra vez (módulo 75)."""
+        if self.conciliado and self.huella != huella:
+            raise MovimientoYaConciliadoException()
+        self.huella = huella
+
+    def desconciliar(self) -> None:
+        self.huella = ""
+
     @property
     def mes(self) -> Mes:
diff --git a/backend/finanzas/domain/events/movimientos_apuntados_event.py b/backend/finanzas/domain/events/movimientos_apuntados_event.py
--- /dev/null
+++ b/backend/finanzas/domain/events/movimientos_apuntados_event.py
@@ -0,0 +1,13 @@
+# finanzas/domain/events/movimientos_apuntados_event.py (módulo 88)
+from dataclasses import dataclass
+
+from core.domain.vo.mes import Mes
+
+
+@dataclass(frozen=True)
+class MovimientosApuntadosEvent:
+    """Los que trae un proceso (ticket, extracto), muchos de una vez."""
+
+    hogar_id: int
+    ids: tuple[int, ...]
+    meses: frozenset[Mes]
diff --git a/backend/finanzas/domain/events/movimientos_eliminados_event.py b/backend/finanzas/domain/events/movimientos_eliminados_event.py
--- /dev/null
+++ b/backend/finanzas/domain/events/movimientos_eliminados_event.py
@@ -0,0 +1,13 @@
+# finanzas/domain/events/movimientos_eliminados_event.py (módulo 88)
+from dataclasses import dataclass
+
+from core.domain.vo.mes import Mes
+
+
+@dataclass(frozen=True)
+class MovimientosEliminadosEvent:
+    """Varios de una vez: deshacer una importación, descartar el gasto que propuso un ticket."""
+
+    hogar_id: int
+    ids: tuple[int, ...]
+    meses: frozenset[Mes]
diff --git a/backend/finanzas/domain/exceptions/movimiento_ya_conciliado_exception.py b/backend/finanzas/domain/exceptions/movimiento_ya_conciliado_exception.py
--- /dev/null
+++ b/backend/finanzas/domain/exceptions/movimiento_ya_conciliado_exception.py
@@ -0,0 +1,7 @@
+# finanzas/domain/exceptions/movimiento_ya_conciliado_exception.py (módulo 88)
+from core.domain.exceptions.dominio_exception import DominioException
+
+
+class MovimientoYaConciliadoException(DominioException):
+    codigo = "movimiento_ya_conciliado"
+    mensaje = "El movimiento ya está conciliado con otra fila del banco."
diff --git a/backend/finanzas/domain/read_models/movimiento_del_mes.py b/backend/finanzas/domain/read_models/movimiento_del_mes.py
--- /dev/null
+++ b/backend/finanzas/domain/read_models/movimiento_del_mes.py
@@ -0,0 +1,17 @@
+# finanzas/domain/read_models/movimiento_del_mes.py — los movimientos de un mes, para el informe (módulo 88)
+from dataclasses import dataclass
+from datetime import date
+from decimal import Decimal
+
+
+@dataclass(frozen=True, slots=True)
+class MovimientoDelMes:
+    """Una línea del informe mensual en PDF (módulo 78): con los nombres, no con ids."""
+
+    id: int
+    fecha: date
+    concepto: str
+    importe: Decimal
+    cuenta: str
+    categoria_id: int | None
+    categoria: str | None  # como la enseña la app: «Padre › Hija» si es una subcategoría
diff --git a/backend/finanzas/domain/read_models/movimiento_sin_conciliar.py b/backend/finanzas/domain/read_models/movimiento_sin_conciliar.py
--- /dev/null
+++ b/backend/finanzas/domain/read_models/movimiento_sin_conciliar.py
@@ -0,0 +1,13 @@
+# finanzas/domain/read_models/movimiento_sin_conciliar.py — lo que leen las importaciones para conciliar (módulo 88)
+from dataclasses import dataclass
+from datetime import date
+from decimal import Decimal
+
+
+@dataclass(frozen=True, slots=True)
+class MovimientoSinConciliar:
+    """Un gasto de la cuenta sin fila del banco (apuntado a mano o de un ticket): puede ser el de una fila."""
+
+    id: int
+    fecha: date
+    importe: Decimal
```

- **`huella`** estaba en el modelo desde el módulo 75 (la fila del extracto con la que se concilia un movimiento), pero solo la escribía importaciones, con `bulk_update`. Ahora es parte del BO y la regla "**una fila del banco por movimiento**" es suya: `conciliar()` lanza `MovimientoYaConciliadoException` si ya tenía otra.
- **`es_propuesta`**: lo creó un proceso y nadie lo ha revisado. Es la regla de "reprocesar un ticket descarta su gasto… si nadie lo ha tocado" (módulo 74), con nombre.
- **Dos eventos en bloque**: `MovimientosApuntadosEvent` (los que trae un proceso) y `MovimientosEliminadosEvent` (deshacer una importación). Uno por operación, con todos los ids: el publicador escribe el *outbox* en una sola consulta.
- **Dos *read models* para las otras apps**: `MovimientoSinConciliar` (los candidatos de importaciones) y `MovimientoDelMes` (las líneas del informe en PDF, con los nombres de la cuenta y de la categoría, no sus ids).

### 4.2 Las interfaces: operaciones en bloque y lo que hacían los procesos con los comercios

```diff
diff --git a/backend/finanzas/application/ports/i_reconocedor_comercios.py b/backend/finanzas/application/ports/i_reconocedor_comercios.py
--- a/backend/finanzas/application/ports/i_reconocedor_comercios.py
+++ b/backend/finanzas/application/ports/i_reconocedor_comercios.py
@@ -1,3 +1,3 @@
-# finanzas/application/ports/i_reconocedor_comercios.py — un servicio que usa la aplicación (módulos 70, 74 y 87)
+# finanzas/application/ports/i_reconocedor_comercios.py — un servicio que usa la aplicación (módulos 70, 74, 87 y 88)
 from abc import ABC, abstractmethod
 
@@ -7,2 +7,16 @@ class IReconocedorComercios(ABC):
     def reconocer(self, hogar_id: int, texto: str) -> int | None:
         """El id del comercio de ESTE hogar que más se parece al texto ("MERCADONA SA 0042" → Mercadona), o None."""
+
+    # ── Módulo 88: para los procesos (tickets, extractos), que apuntan con ApuntarMovimientosUseCase ──
+    @abstractmethod
+    def reconocer_o_crear(self, hogar_id: int, nombre: str, nif: str = "") -> tuple[int, str] | None:
+        """(id, nombre comercial) del comercio de este hogar; si no lo conoce, se da de alta EN ESE HOGAR. None si el
+        nombre está vacío.
+
+        Cada hogar tiene sus comercios (el hogar es el tenant, módulo 70): lo que un hogar escribe o confirma no
+        sale de él, ni como nombre ni como pista para reconocer los movimientos de otro.
+        """
+
+    @abstractmethod
+    def categoria_habitual(self, hogar_id: int, comercio_id: int | None, sugerida: str = "") -> int | None:
+        """La categoría que ESTE hogar suele poner a ese comercio; si no hay costumbre, la `sugerida` (por nombre)."""
diff --git a/backend/finanzas/domain/repositories/i_cuenta_query_service.py b/backend/finanzas/domain/repositories/i_cuenta_query_service.py
--- a/backend/finanzas/domain/repositories/i_cuenta_query_service.py
+++ b/backend/finanzas/domain/repositories/i_cuenta_query_service.py
@@ -1,7 +1,7 @@
-# finanzas/domain/repositories/i_cuenta_query_service.py (módulo 87)
+# finanzas/domain/repositories/i_cuenta_query_service.py (módulos 87 y 88)
 from abc import ABC, abstractmethod
 
 from core.domain.repositories.queries.listado_del_hogar_query import ListadoDelHogarQuery
 from finanzas.domain.read_models.cuenta_con_saldo import CuentaConSaldo
 
 
@@ -13,2 +13,6 @@ class ICuentaQueryService(ABC):
     @abstractmethod
     def detalle(self, hogar_id: int, cuenta_id: int) -> CuentaConSaldo | None: ...
+
+    @abstractmethod
+    def existe(self, hogar_id: int, cuenta_id: int) -> bool:
+        """¿Es una cuenta de ESE hogar? Sin calcular el saldo (lo preguntan los tickets y los extractos)."""
diff --git a/backend/finanzas/domain/repositories/i_movimiento_command_repository.py b/backend/finanzas/domain/repositories/i_movimiento_command_repository.py
--- a/backend/finanzas/domain/repositories/i_movimiento_command_repository.py
+++ b/backend/finanzas/domain/repositories/i_movimiento_command_repository.py
@@ -1,3 +1,3 @@
-# finanzas/domain/repositories/i_movimiento_command_repository.py — el lado de ESCRITURA (CQRS, módulo 87)
+# finanzas/domain/repositories/i_movimiento_command_repository.py — el lado de ESCRITURA (CQRS, módulos 87 y 88)
 #
 # SOLO lo que necesita la escritura: cargar el BO, guardarlo, borrarlo y una operación en bloque. Los listados,
@@ -18,3 +18,6 @@ class IMovimientoCommandRepository(ABC):
     @abstractmethod
-    def obtener_varios(self, hogar_id: int, ids: Iterable[int]) -> list[Movimiento]:
+    def obtener_varios(self, hogar_id: int, ids: Iterable[int], *, bloquear: bool = False) -> list[Movimiento]:
         """Los de `ids` que sean de ESE hogar, ordenados por id. Los demás no existen para quien pregunta.
+
+        `bloquear` (dentro de una transacción): SELECT … FOR UPDATE, en orden de id. Para los use cases que deciden con
+        lo leído (los libres, las propuestas) y escriben después: sin él, otra petición puede cambiarlos en medio."""
@@ -31,2 +31,15 @@ class IMovimientoCommandRepository(ABC):
         """Aplica `cambios` a los movimientos de `ids` que sean del hogar, en una sola operación.
         Devuelve los ids afectados y sus meses."""
+
+    # ── En bloque (módulo 88): lo que traen y deshacen los procesos (tickets, extractos) ──
+    @abstractmethod
+    def crear_varios(self, movimientos: list[Movimiento]) -> None:
+        """Inserta todos de una vez (con su huella, si la traen) y les pone el id."""
+
+    @abstractmethod
+    def eliminar_varios(self, hogar_id: int, ids: Iterable[int]) -> None: ...
+
+    @abstractmethod
+    def guardar_huellas(self, movimientos: list[Movimiento]) -> None:
+        """Solo la huella (conciliar no cambia ningún otro dato del movimiento), y sube la versión: un If-Match leído
+        antes de conciliar ya no vale."""
diff --git a/backend/finanzas/domain/repositories/i_movimiento_query_service.py b/backend/finanzas/domain/repositories/i_movimiento_query_service.py
--- a/backend/finanzas/domain/repositories/i_movimiento_query_service.py
+++ b/backend/finanzas/domain/repositories/i_movimiento_query_service.py
@@ -1,9 +1,13 @@
 # finanzas/domain/repositories/i_movimiento_query_service.py — el lado de LECTURA de los movimientos (CQRS, módulo 87)
 from abc import ABC, abstractmethod
-from collections.abc import Iterator
+from collections.abc import Iterable, Iterator
+from datetime import date
 
 from core.domain.read_models.pagina import Pagina
+from core.domain.vo.mes import Mes
+from finanzas.domain.read_models.movimiento_del_mes import MovimientoDelMes
 from finanzas.domain.read_models.movimiento_exportado import MovimientoExportado
 from finanzas.domain.read_models.movimiento_listado import MovimientoListado
+from finanzas.domain.read_models.movimiento_sin_conciliar import MovimientoSinConciliar
 from finanzas.domain.repositories.queries.movimientos_query import MovimientosQuery
 
@@ -24,2 +28,15 @@ class IMovimientoQueryService(ABC):
     def exportar(self, query: MovimientosQuery) -> Iterator[MovimientoExportado]:
         """Todos los que cumplen los filtros, en el orden pedido, sin cargarlos de golpe en memoria."""
+
+    # ── Lo que leen otras apps (módulo 88) ──
+    @abstractmethod
+    def del_mes(self, hogar_id: int, mes: Mes) -> list[MovimientoDelMes]:
+        """Los del mes agrupables por categoría: por nombre de categoría, categoría, fecha e id (el informe)."""
+
+    @abstractmethod
+    def huellas_existentes(self, cuenta_id: int, huellas: Iterable[str]) -> set[str]:
+        """Cuáles de esas filas del banco ya están en la cuenta (importadas o conciliadas)."""
+
+    @abstractmethod
+    def sin_conciliar(self, cuenta_id: int, desde: date, hasta: date) -> list[MovimientoSinConciliar]:
+        """Los movimientos de la cuenta en esas fechas que aún no tienen fila del banco, en el orden de siempre."""
```

`IReconocedorComercios.reconocer_o_crear` es la única forma de **dar de alta** un comercio desde un *use case*, siempre en el hogar que se le pasa, y solo la llama `ApuntarMovimientosUseCase` con nombres comerciales de verdad (los que lee la IA en un ticket), no con el texto libre de un concepto.

### 4.3 `ApuntarMovimientosUseCase`: la puerta de entrada de los procesos

`RegistrarMovimientoUseCase` es "una persona apunta un gasto": un movimiento, fecha no futura, auditoría. Un proceso es otra cosa: trae **uno o quinientos**, con la fecha que diga el banco o el ticket, y no lo apunta una persona (el ticket o la importación ya dicen de dónde sale). Es otro *use case*:

```python
# finanzas/application/apuntar_movimientos_use_case/dtos/movimiento_apuntado_input_dto.py (módulo 88)
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class MovimientoApuntadoInputDTO:
    """Un movimiento tal como lo trae un proceso. Lo que no sepa, lo completa finanzas."""

    fecha: date
    importe: Decimal
    concepto: str
    comercio: str = ""  # el nombre comercial, si quien apunta lo conoce (el ticket lo lee); si no, por el concepto
    nif: str = ""
    comercio_id: int | None = None  # ya resuelto (el seed)
    categoria_id: int | None = None  # ya elegida; si no, la habitual del hogar para ese comercio
    categoria_sugerida: str = ""  # la que propone otro (la IA del ticket) si el hogar aún no tiene costumbre
    huella: str = ""  # la fila del extracto del banco (importaciones)
    revisado: bool = True
```

Y el de la operación, el que construyen tickets, importaciones y el *seed*: una cuenta, un origen y los movimientos.

```python
# finanzas/application/apuntar_movimientos_use_case/dtos/apuntar_movimientos_input_dto.py (módulo 88)
from dataclasses import dataclass

from core.domain.vo.actor import Actor
from finanzas.application.apuntar_movimientos_use_case.dtos.movimiento_apuntado_input_dto import (
    MovimientoApuntadoInputDTO,
)
from finanzas.domain.enums.origen import Origen


@dataclass(frozen=True)
class ApuntarMovimientosInputDTO:
    hogar_id: int
    actor: Actor  # normalmente Actor.sistema(en_nombre_de=quien subió el ticket o el extracto)
    cuenta_id: int
    origen: Origen
    movimientos: tuple[MovimientoApuntadoInputDTO, ...]
```

```python
# finanzas/application/apuntar_movimientos_use_case/apuntar_movimientos_use_case.py — lo que apuntan los procesos: tickets, extractos, el seed (módulo 88)
#
# Tickets e importaciones no crean movimientos ni buscan comercios: se lo piden a finanzas. Este use case es la
# puerta de entrada de los procesos, como RegistrarMovimientoUseCase lo es de una persona.
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from core.domain.services.normalizacion import normalizar
from core.domain.vo.dinero import Dinero
from finanzas.application.apuntar_movimientos_use_case.dtos.apuntar_movimientos_input_dto import (
    ApuntarMovimientosInputDTO,
)
from finanzas.application.apuntar_movimientos_use_case.dtos.movimiento_apuntado_input_dto import (
    MovimientoApuntadoInputDTO,
)
from finanzas.application.apuntar_movimientos_use_case.i_apuntar_movimientos_use_case import IApuntarMovimientosUseCase
from finanzas.application.ports.i_reconocedor_comercios import IReconocedorComercios
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria, exigir_cuenta
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.events.movimientos_apuntados_event import MovimientosApuntadosEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class ApuntarMovimientosUseCase(IApuntarMovimientosUseCase):
    """Movimientos que trae un proceso, uno o quinientos: un INSERT.

    Sin la regla de la fecha futura (el banco y el ticket traen la fecha que traen: es de Movimiento.registrar(),
    "una persona apunta un gasto") y sin auditoría (no los apunta una persona: el ticket o la importación ya dicen
    de dónde salen). El comercio y la categoría, como siempre: se reconocen una vez por concepto (en un extracto,
    "MERCADONA" se repite mucho).
    """

    rol_minimo = Rol.MIEMBRO

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        cuentas: ICuentaCommandRepository,
        categorias: ICategoriaCommandRepository,
        comercios: IReconocedorComercios,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.movimientos, self.cuentas, self.categorias, self.comercios = movimientos, cuentas, categorias, comercios
        self.eventos, self.uow = eventos, uow

    def _clasificador(self, hogar_id: int):
        vistos: dict[tuple, tuple[int | None, str | None, int | None]] = {}

        def clasificar(a: MovimientoApuntadoInputDTO) -> tuple[int | None, str | None, int | None]:
            """(comercio_id, su nombre comercial si se ha reconocido por el nombre, categoria_id), una vez por texto."""
            if a.comercio_id is not None:  # ya resuelto: solo falta, quizá, la categoría
                return (
                    a.comercio_id,
                    None,
                    self.comercios.categoria_habitual(hogar_id, a.comercio_id, a.categoria_sugerida),
                )
            texto = a.comercio or a.concepto
            clave = (bool(a.comercio), normalizar(texto), a.nif, a.categoria_sugerida)
            if clave not in vistos:
                comercio_id, nombre = None, None
                if a.comercio:
                    comercio_id, nombre = self.comercios.reconocer_o_crear(hogar_id, a.comercio, a.nif) or (None, None)
                else:
                    comercio_id = self.comercios.reconocer(hogar_id, a.concepto)
                vistos[clave] = (
                    comercio_id,
                    nombre,
                    self.comercios.categoria_habitual(hogar_id, comercio_id, a.categoria_sugerida),
                )
            return vistos[clave]

        return clasificar

    def ejecutar(self, entrada: ApuntarMovimientosInputDTO) -> list[int]:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            exigir_cuenta(self.cuentas, entrada.hogar_id, entrada.cuenta_id)
            for categoria_id in {a.categoria_id for a in entrada.movimientos} - {None}:
                exigir_categoria(self.categorias, entrada.hogar_id, categoria_id, "categoria")
            clasificar = self._clasificador(entrada.hogar_id)
            nuevos = []
            for a in entrada.movimientos:
                if a.comercio_id is not None and a.categoria_id is not None:
                    comercio_id, nombre, categoria_id = a.comercio_id, None, a.categoria_id  # nada que reconocer
                else:
                    comercio_id, nombre, habitual = clasificar(a)
                    categoria_id = a.categoria_id if a.categoria_id is not None else habitual
                nuevos.append(
                    Movimiento(
                        hogar_id=entrada.hogar_id,
                        cuenta_id=entrada.cuenta_id,
                        fecha=a.fecha,
                        importe=Dinero(a.importe),
                        concepto=nombre
                        or a.concepto,  # el ticket: su nombre comercial ("Mercadona", no "MERCADONA SA")
                        comercio_id=comercio_id,
                        categoria_id=categoria_id,
                        origen=entrada.origen,
                        revisado=a.revisado,
                        creado_por_id=entrada.actor.usuario_id,
                        huella=a.huella,
                    )
                )
            self.movimientos.crear_varios(nuevos)
            if nuevos:
                ids = tuple(m.id for m in nuevos)
                self.eventos.publicar(
                    MovimientosApuntadosEvent(entrada.hogar_id, ids, frozenset(m.mes for m in nuevos))
                )
        return [m.id for m in nuevos]
```

El clasificador sigue un camino distinto según lo que traiga cada cliente:

| Quién apunta | Lo que trae | Qué hace el clasificador | Concepto que queda | Categoría |
|---|---|---|---|---|
| Ticket | `comercio` (el nombre que lee la IA), `nif`, `categoria_sugerida`, `revisado` | `reconocer_o_crear`: si el hogar no tiene ese comercio, lo da de alta | El nombre del comercio: el que ya tiene el hogar («Mercadona») o, si es nuevo, el que leyó la IA | La habitual del hogar para ese comercio; si no hay, la sugerida (si el hogar tiene una categoría con ese nombre) |
| Extracto | `concepto` (`"COMPRA MERCADONA 0042"`) y `huella` | `reconocer` por el concepto: nunca crea un comercio | El del banco, tal cual | La habitual, o ninguna |
| *Seed* | `comercio_id` y `categoria_id` | Nada: no entra en el clasificador | El que trae | La que trae |
| Comercio resuelto, sin categoría | `comercio_id` | Solo `categoria_habitual` | El que trae | La habitual, o la sugerida |

`bool(a.comercio)` va en la clave porque el mismo texto se resuelve distinto si es un nombre comercial (se puede crear) o un concepto (solo se reconoce).

**Conciliar** (módulo 75): una fila del extracto coincide con un gasto que alguien apuntó a mano (o que vino de un ticket); en lugar de crear otro movimiento, ese gasto guarda la huella de la fila. Lo piden las importaciones con un diccionario `{id del movimiento: huella}`:

```python
# finanzas/application/conciliar_movimientos_use_case/dtos/conciliar_movimientos_input_dto.py (módulo 88)
from dataclasses import dataclass

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class ConciliarMovimientosInputDTO:
    hogar_id: int
    actor: Actor
    huellas: dict[int, str]  # id del movimiento → huella de la fila del extracto
```

Por eso el *use case* usa `entrada.huellas` de dos formas: como lista de ids (iterar un `dict` da sus claves) para leer los movimientos, y como mapa para saber qué huella le toca a cada uno.

```python
# finanzas/application/conciliar_movimientos_use_case/conciliar_movimientos_use_case.py — el gasto apuntado a mano "absorbe" la fila del banco (módulo 75) (módulo 88)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from finanzas.application.conciliar_movimientos_use_case.dtos.conciliar_movimientos_input_dto import (
    ConciliarMovimientosInputDTO,
)
from finanzas.application.conciliar_movimientos_use_case.i_conciliar_movimientos_use_case import (
    IConciliarMovimientosUseCase,
)
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class ConciliarMovimientosUseCase(IConciliarMovimientosUseCase):
    """Vincula movimientos con filas del banco. Devuelve los que se han conciliado: uno que ya lo estaba con otra
    fila (otro extracto solapado) no se toca, y quien importa decide qué hacer con esa fila (crear un movimiento).

    Sin eventos: la huella no viaja a Kafka ni cambia ningún número del dashboard.
    """

    rol_minimo = Rol.MIEMBRO

    def __init__(self, *, movimientos: IMovimientoCommandRepository, uow: IUnidadDeTrabajo):
        self.movimientos, self.uow = movimientos, uow

    def ejecutar(self, entrada: ConciliarMovimientosInputDTO) -> list[int]:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            # Bloqueados hasta el commit: otro extracto solapado, a la vez, no puede conciliar el mismo gasto con otra
            # huella (la UniqueConstraint no lo para: son huellas distintas) ni pisar la nuestra
            leidos = self.movimientos.obtener_varios(entrada.hogar_id, entrada.huellas, bloquear=True)
            libres = [m for m in leidos if not m.conciliado]
            for m in libres:
                m.conciliar(entrada.huellas[m.id])
            self.movimientos.guardar_huellas(libres)
        return [m.id for m in libres]
```

El inverso, para deshacer una importación: los gastos conciliados vuelven a quedar sin fila del banco. Su InputDTO lleva `hogar_id`, `actor` e `ids`. `rol_minimo` es `MIEMBRO`, como al conciliar: solo cambia la huella; lo que borra los movimientos importados es `EliminarMovimientosUseCase` (§4.4), que exige administrador.

```python
# finanzas/application/desconciliar_movimientos_use_case/desconciliar_movimientos_use_case.py (módulo 88)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from finanzas.application.desconciliar_movimientos_use_case.dtos.desconciliar_movimientos_input_dto import (
    DesconciliarMovimientosInputDTO,
)
from finanzas.application.desconciliar_movimientos_use_case.i_desconciliar_movimientos_use_case import (
    IDesconciliarMovimientosUseCase,
)
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class DesconciliarMovimientosUseCase(IDesconciliarMovimientosUseCase):
    """Deshacer una importación devuelve los gastos conciliados a como estaban: sin fila del banco."""

    rol_minimo = Rol.MIEMBRO

    def __init__(self, *, movimientos: IMovimientoCommandRepository, uow: IUnidadDeTrabajo):
        self.movimientos, self.uow = movimientos, uow

    def ejecutar(self, entrada: DesconciliarMovimientosInputDTO) -> int:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            leidos = self.movimientos.obtener_varios(entrada.hogar_id, entrada.ids, bloquear=True)  # como al conciliar
            conciliados = [m for m in leidos if m.conciliado]
            for m in conciliados:
                m.desconciliar()
            self.movimientos.guardar_huellas(conciliados)
        return len(conciliados)
```

- **El clasificador recuerda lo que ya ha resuelto**: en un extracto, "MERCADONA" aparece 40 veces; el comercio y la categoría se buscan una vez por texto (y por categoría sugerida).
- **El concepto del movimiento** es el nombre comercial reconocido si quien apunta da un comercio (el ticket: "Mercadona", no "MERCADONA SA"); si no, el concepto tal cual (el extracto).
- **`ConciliarMovimientosUseCase` no publica nada**: la huella no viaja a Kafka ni cambia el *dashboard*. Devuelve los que ha conciliado; uno que ya tenía otra fila (dos extractos solapados) se queda como estaba y quien importa decide.
- **La regla «una fila del banco por movimiento» está dos veces, con papeles distintos**: el BO **se niega** (`conciliar()` lanza `MovimientoYaConciliadoException`: el invariante no depende de quién lo llame) y el *use case* **no lo intenta** con los que ya tienen fila (los filtra con el bloqueo puesto), porque para una importación eso no es un error sino un dato: esa fila acabará como movimiento nuevo. Ningún camino de la aplicación llega a lanzar la excepción; la comprueba el test del BO.
- **Sin auditoría** en los procesos; **con auditoría** en lo que hace una persona (confirmar un ticket es `ModificarMovimientoUseCase`, que audita).

### 4.4 Los demás *use cases* de movimientos

```diff
diff --git a/backend/finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py b/backend/finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py
--- a/backend/finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py
+++ b/backend/finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py
@@ -1,3 +1,3 @@
-# finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py (módulo 87)
+# finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py (módulos 87 y 88)
 from dataclasses import replace
 
@@ -24,5 +24,5 @@ class RecategorizarMovimientosUseCase(IRecategorizarMovimientosUseCase):
     La regla ("elegir la categoría es revisarlo") sigue siendo del dominio: cambios_al_recategorizar.
 
-    Se audita uno a uno (en un solo INSERT), como cualquier modificación de un movimiento.
+    Se audita, uno a uno (en un solo INSERT), lo pida la API o el backoffice: las dos llaman a este use case.
     """
 
diff --git a/backend/finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py b/backend/finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py
--- a/backend/finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py
+++ b/backend/finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py
@@ -1,3 +1,3 @@
-# finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py (módulo 87)
+# finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py (módulos 87 y 88)
 from dataclasses import dataclass, field
 from datetime import date
@@ -5,4 +5,5 @@ from decimal import Decimal
 
 from core.domain.vo.actor import Actor
+from finanzas.domain.enums.origen import Origen
 
 
@@ -19,2 +20,3 @@ class RegistrarMovimientoInputDTO:
     notas: str = ""
     revisado: bool = True
+    origen: Origen = Origen.MANUAL  # confirmar un ticket sin gasto lo registra una persona, pero es de ticket
diff --git a/backend/finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py b/backend/finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py
--- a/backend/finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py
+++ b/backend/finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py
@@ -1,3 +1,3 @@
-# finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py (módulo 87)
+# finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py (módulos 87 y 88)
 #
 # Un use case ORQUESTA: comprueba quién lo pide (autorización por hogar), abre la transacción, construye o carga
@@ -21,5 +21,4 @@ from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria,
 from finanzas.application.shared.dtos.movimiento_output_dto import MovimientoOutputDTO
 from finanzas.domain.bo.movimiento import Movimiento
-from finanzas.domain.enums.origen import Origen
 from finanzas.domain.events.movimiento_registrado_event import MovimientoRegistradoEvent
 from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
@@ -59,5 +58,5 @@ class RegistrarMovimientoUseCase(IRegistrarMovimientoUseCase):
             notas=entrada.notas,
             revisado=entrada.revisado,
-            origen=Origen.MANUAL,
+            origen=entrada.origen,
             creado_por_id=entrada.actor.usuario_id,
         )
```

- `RegistrarMovimientoInputDTO.origen`: confirmar a mano un ticket sin total lo registra una **persona** (con su auditoría y la regla de la fecha), pero el movimiento es de **ticket**.
- `RecategorizarMovimientosUseCase` (que audita cada movimiento desde el 87: antes y después, en un `INSERT`) lo llaman ahora la API y el *backoffice*: la operación, y su auditoría, en un solo sitio.

El borrado en bloque tiene dos *use cases*, con la misma orquestación (auditar, borrar, publicar) y reglas distintas:

```python
# finanzas/application/eliminar_movimientos_use_case/eliminar_movimientos_use_case.py — borrar en bloque (módulo 88)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from finanzas.application.eliminar_movimientos_use_case.dtos.eliminar_movimientos_input_dto import (
    EliminarMovimientosInputDTO,
)
from finanzas.application.eliminar_movimientos_use_case.i_eliminar_movimientos_use_case import (
    IEliminarMovimientosUseCase,
)
from finanzas.domain.events.movimientos_eliminados_event import MovimientosEliminadosEvent
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class EliminarMovimientosUseCase(IEliminarMovimientosUseCase):
    """Varios de una vez (deshacer una importación). Las mismas reglas que EliminarMovimientoUseCase: admin, y se
    audita cada uno (en un INSERT)."""

    rol_minimo = Rol.ADMIN

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.movimientos, self.auditoria, self.eventos, self.uow = movimientos, auditoria, eventos, uow

    def ejecutar(self, entrada: EliminarMovimientosInputDTO) -> list[int]:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            borrar = self.movimientos.obtener_varios(entrada.hogar_id, entrada.ids, bloquear=True)
            if not borrar:
                return []
            ids = tuple(m.id for m in borrar)
            self.auditoria.registrar_varios(Accion.BORRAR, borrar, entrada.actor.usuario_id)
            self.movimientos.eliminar_varios(entrada.hogar_id, ids)
            self.eventos.publicar(MovimientosEliminadosEvent(entrada.hogar_id, ids, frozenset(m.mes for m in borrar)))
        return list(ids)
```

```python
# finanzas/application/descartar_propuestos_use_case/descartar_propuestos_use_case.py — el gasto que propuso un proceso, si nadie lo ha revisado (módulo 88)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from finanzas.application.descartar_propuestos_use_case.dtos.descartar_propuestos_input_dto import (
    DescartarPropuestosInputDTO,
)
from finanzas.application.descartar_propuestos_use_case.i_descartar_propuestos_use_case import (
    IDescartarPropuestosUseCase,
)
from finanzas.domain.events.movimientos_eliminados_event import MovimientosEliminadosEvent
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class DescartarPropuestosUseCase(IDescartarPropuestosUseCase):
    """Reprocesar un ticket descarta el gasto que propuso… si nadie lo ha revisado (módulos 74 y 88).

    La misma orquestación que EliminarMovimientosUseCase (auditar, borrar, publicar) con otra regla: un miembro
    puede, porque ese gasto aún no es un dato de nadie (Movimiento.es_propuesta). Uno revisado no se toca.
    """

    rol_minimo = Rol.MIEMBRO

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.movimientos, self.auditoria, self.eventos, self.uow = movimientos, auditoria, eventos, uow

    def ejecutar(self, entrada: DescartarPropuestosInputDTO) -> list[int]:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            # Bloqueados: si otra persona confirma el ticket en medio, ese gasto ya no es una propuesta y no se borra
            leidos = self.movimientos.obtener_varios(entrada.hogar_id, entrada.ids, bloquear=True)
            borrar = [m for m in leidos if m.es_propuesta]
            if not borrar:
                return []
            ids = tuple(m.id for m in borrar)
            self.auditoria.registrar_varios(Accion.BORRAR, borrar, entrada.actor.usuario_id)
            self.movimientos.eliminar_varios(entrada.hogar_id, ids)
            self.eventos.publicar(MovimientosEliminadosEvent(entrada.hogar_id, ids, frozenset(m.mes for m in borrar)))
        return list(ids)
```

- **`EliminarMovimientosUseCase`** es el de un administrador (deshacer una importación): todos los que pida, de ese hogar.
- **`DescartarPropuestosUseCase`** lo puede pedir un miembro, y solo borra los `es_propuesta` (el gasto que propuso un ticket y nadie ha revisado). Son dos *use cases* y no una subclase: cada uno se lee de arriba abajo, con su `rol_minimo` y su regla a la vista.

### 4.5 Persistencia: las operaciones en bloque

```diff
diff --git a/backend/finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py b/backend/finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py
--- a/backend/finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py
+++ b/backend/finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py
@@ -1,6 +1,7 @@
-# finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py (módulo 87)
+# finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py (módulos 87 y 88)
 #
-# El lado de escritura con el ORM: traduce entre el BO y su fila (mappers/) y marca lo que guarda para que los
-# receivers de red de seguridad no publiquen otra vez lo que ya publica el use case.
+# El lado de escritura con el ORM: traduce entre el BO y su fila (mappers/) y marca lo que guarda: sus eventos los
+# publica el use case, y la alarma (core/infrastructure/signals/red_de_seguridad.py) sabe que no es una escritura
+# sin use case.
 from django.db.models import F
 
@@ -9,5 +10,5 @@
 from core.domain.vo.mes import Mes
 from core.infrastructure.database.guardado import guardar_fila
-from core.infrastructure.signals.red_de_seguridad import publicados_por_caso_de_uso
+from core.infrastructure.signals.red_de_seguridad import en_un_caso_de_uso, publicados_por_caso_de_uso
 from finanzas.domain.bo.movimiento import Movimiento
 from finanzas.domain.exceptions.movimiento_no_encontrado_exception import MovimientoNoEncontradoException
@@ -41,10 +42,10 @@ class MovimientoCommandRepositoryORM(IMovimientoCommandRepository):
         return movimiento_a_bo(fila)
 
-    def obtener_varios(self, hogar_id, ids):
+    def obtener_varios(self, hogar_id, ids, *, bloquear=False):
         filas = MovimientoModel.objects.filter(hogar_id=hogar_id, pk__in=list(ids)).order_by("pk")
-        return [movimiento_a_bo(f) for f in filas]
+        return [movimiento_a_bo(f) for f in (filas.select_for_update() if bloquear else filas)]
 
     def guardar(self, movimiento: Movimiento) -> None:
-        fila = publicados_por_caso_de_uso(movimiento_a_modelo(movimiento))  # los receivers no publican: el use case sí
+        fila = publicados_por_caso_de_uso(movimiento_a_modelo(movimiento))  # sus eventos, del use case
         if fila.pk is not None:
             # Bloqueo optimista (módulo 39): solo sobre la versión que se leyó. FOR UPDATE: entre comparar y guardar
@@ -72,2 +73,23 @@ class MovimientoCommandRepositoryORM(IMovimientoCommandRepository):
             filas_afectadas.update(**_columnas(cambios), version=F("version") + 1)
         return afectados, {Mes.de(fecha) for _, fecha in filas}
+
+    # ── En bloque (módulo 88) ──
+    def crear_varios(self, movimientos):
+        # bulk_create: un INSERT por cada 1.000 y sin post_save (los eventos los publica el use case). PostgreSQL
+        # devuelve los ids (RETURNING). Una huella repetida (dos extractos solapados a la vez) es un IntegrityError:
+        # la tarea del lote se reintenta y entonces la ve como duplicada (módulo 75).
+        filas = MovimientoModel.objects.bulk_create([movimiento_a_modelo(m) for m in movimientos], batch_size=1000)
+        for movimiento, fila in zip(movimientos, filas, strict=True):
+            movimiento.id = fila.pk
+
+    def eliminar_varios(self, hogar_id, ids):
+        # delete() de un QuerySet: Django carga los objetos para borrar en cascada sus adjuntos y emitir post_delete.
+        # Ninguna instancia está marcada: el bloque `en_un_caso_de_uso()` le dice a la alarma que esto es un use case.
+        with en_un_caso_de_uso():
+            MovimientoModel.objects.filter(hogar_id=hogar_id, pk__in=list(ids)).delete()
+
+    def guardar_huellas(self, movimientos):
+        filas = [MovimientoModel(pk=m.id, huella=m.huella) for m in movimientos]
+        MovimientoModel.objects.bulk_update(filas, ["huella"], batch_size=1000)  # un UPDATE … CASE, sin señales
+        # Y la versión, como actualizar_en_bloque: quien editaba con un If-Match de antes recibe un 412
+        MovimientoModel.objects.filter(pk__in=[m.id for m in movimientos]).update(version=F("version") + 1)
```

- `crear_varios` con `bulk_create`: un `INSERT` por cada 1.000 filas, y PostgreSQL devuelve los ids (`RETURNING`). Aquí el repositorio deja pasar el `IntegrityError` de una huella repetida sin traducirlo a un error de dominio (87 §3.11): nadie se lo enseña al usuario, porque lo reintenta la *task* del lote (88b §8.3).
- `eliminar_varios` con `QuerySet.delete()`, que **sí** emite `post_delete` por cada fila (Django las carga para las cascadas): sin instancias que marcar, el bloque `en_un_caso_de_uso()` le dice a la alarma que es un *use case*.
- `guardar_huellas` con `bulk_update`: un `UPDATE … CASE` para todas. Y sube la versión, como `actualizar_en_bloque`: el bloqueo optimista de `guardar` (módulo 39) se entera, y quien editaba el gasto con un `If-Match` de antes de conciliar recibe un 412.
- `obtener_varios(..., bloquear=True)`: `SELECT … FOR UPDATE` en orden de id. Lo usan los *use cases* que **deciden con lo leído** y escriben después: conciliar (los que aún no tienen huella), descartar (los que siguen siendo propuesta), eliminar y desconciliar. Sin bloquear, dos extractos solapados importados a la vez ven el mismo gasto libre, los dos creen que lo han conciliado y gana la última huella (la `UniqueConstraint` no lo para: son huellas distintas); y descartar puede borrar un gasto que otra persona acaba de confirmar. El test, con dos hilos, en el 88c §15.5.

Los comercios, con ids en vez de modelos (la interfaz no conoce el ORM):

```diff
diff --git a/backend/finanzas/infrastructure/database/services/reconocedor_comercios_orm.py b/backend/finanzas/infrastructure/database/services/reconocedor_comercios_orm.py
--- a/backend/finanzas/infrastructure/database/services/reconocedor_comercios_orm.py
+++ b/backend/finanzas/infrastructure/database/services/reconocedor_comercios_orm.py
@@ -1,6 +1,10 @@
 # finanzas/infrastructure/database/services/reconocedor_comercios_orm.py — el port IReconocedorComercios
-# (módulos 74 y 87)
+# (módulos 74, 87 y 88)
 from finanzas.application.ports.i_reconocedor_comercios import IReconocedorComercios
-from finanzas.infrastructure.database.services.reconocimiento_comercios import reconocer_comercio
+from finanzas.infrastructure.database.services.reconocimiento_comercios import (
+    reconocer_comercio,
+    reconocer_o_crear_comercio,
+    sugerir_categoria,
+)
 
 
@@ -11,2 +15,9 @@ class ReconocedorComerciosORM(IReconocedorComercios):
         comercio = reconocer_comercio(hogar_id, texto)
         return comercio.pk if comercio else None
+
+    def reconocer_o_crear(self, hogar_id: int, nombre: str, nif: str = "") -> tuple[int, str] | None:
+        comercio = reconocer_o_crear_comercio(hogar_id, nombre, nif)
+        return (comercio.pk, comercio.nombre) if comercio else None
+
+    def categoria_habitual(self, hogar_id: int, comercio_id: int | None, sugerida: str = "") -> int | None:
+        return sugerir_categoria(hogar_id, comercio_id, sugerida)
diff --git a/backend/finanzas/infrastructure/database/services/reconocimiento_comercios.py b/backend/finanzas/infrastructure/database/services/reconocimiento_comercios.py
--- a/backend/finanzas/infrastructure/database/services/reconocimiento_comercios.py
+++ b/backend/finanzas/infrastructure/database/services/reconocimiento_comercios.py
@@ -1,12 +1,12 @@
 # finanzas/infrastructure/database/services/reconocimiento_comercios.py — reconocer comercios con pg_trgm
-# (módulos 70, 72, 74 y 87)
+# (módulos 70, 72, 74, 87 y 88)
 #
-# Funciones de base de datos que usan tickets e importaciones tal cual (hasta el módulo 88); los use cases de
-# finanzas no las llaman: usan el port IReconocedorComercios (reconocedor_comercios_orm.py).
+# Solo las usa finanzas, a través del port IReconocedorComercios (reconocedor_comercios_orm.py): los procesos
+# (tickets, importaciones) apuntan sus movimientos con ApuntarMovimientosUseCase.
 from django.contrib.postgres.search import TrigramSimilarity
 from django.db import IntegrityError, transaction
 from django.db.models import Count
 
 from core.domain.services.normalizacion import normalizar
 from finanzas.infrastructure.database.models.categoria_model import Categoria
 from finanzas.infrastructure.database.models.comercio_model import Comercio
@@ -46,17 +46,23 @@ def reconocer_o_crear_comercio(hogar_id: int, nombre: str, nif: str = "") -> Comercio | None:
 
 
-def sugerir_categoria(hogar, comercio: Comercio | None, nombre_sugerido: str = "") -> Categoria | None:
-    """1º lo que este hogar suele elegir para ese comercio; 2º la categoría que propone la IA."""
-    if comercio is not None:
+def sugerir_categoria(hogar_id: int, comercio_id: int | None, nombre_sugerido: str = "") -> int | None:
+    """1º lo que este hogar suele elegir para ese comercio; 2º la categoría que propone la IA (por su nombre)."""
+    if comercio_id is not None:
         habitual = (
-            Movimiento.objects.filter(hogar=hogar, comercio=comercio, categoria__isnull=False, revisado=True)
+            Movimiento.objects.filter(
+                hogar_id=hogar_id, comercio_id=comercio_id, categoria__isnull=False, revisado=True
+            )
             .values("categoria")
             .annotate(veces=Count("id"))
-            .order_by("-veces", "categoria")  # a igualdad de veces, siempre la misma (la más antigua)
+            .order_by("-veces", "categoria")  # a igualdad de veces, siempre la misma (y el fake, igual)
             .first()
         )
         if habitual:
-            return Categoria.objects.get(pk=habitual["categoria"])
+            return habitual["categoria"]
     if nombre_sugerido:
-        return Categoria.objects.filter(hogar=hogar, nombre__iexact=nombre_sugerido).first()
+        return (
+            Categoria.objects.filter(hogar_id=hogar_id, nombre__iexact=nombre_sugerido)
+            .values_list("pk", flat=True)
+            .first()
+        )
     return None
```

Y los *query services* que leen las demás apps (y que devuelven *read models*, nunca un `QuerySet`):

```diff
diff --git a/backend/finanzas/infrastructure/database/repositories/cuenta_query_service_orm.py b/backend/finanzas/infrastructure/database/repositories/cuenta_query_service_orm.py
--- a/backend/finanzas/infrastructure/database/repositories/cuenta_query_service_orm.py
+++ b/backend/finanzas/infrastructure/database/repositories/cuenta_query_service_orm.py
@@ -1,10 +1,10 @@
 # finanzas/infrastructure/database/repositories/cuenta_query_service_orm.py — ICuentaQueryService con el ORM
-# (módulo 87)
+# (módulos 87 y 88)
 from django.db.models import DecimalField, Sum, Value
 from django.db.models.functions import Coalesce
 
 from core.domain.repositories.queries.listado_del_hogar_query import ListadoDelHogarQuery
 from finanzas.domain.read_models.cuenta_con_saldo import CuentaConSaldo
 from finanzas.domain.repositories.i_cuenta_query_service import ICuentaQueryService
 from finanzas.infrastructure.database.models.cuenta_model import Cuenta as CuentaModel
 
@@ -27,2 +27,5 @@ class CuentaQueryServiceORM(ICuentaQueryService):
         fila = self._con_saldo(hogar_id).filter(pk=cuenta_id).first()
         return None if fila is None else _a_read_model(fila)
+
+    def existe(self, hogar_id: int, cuenta_id: int) -> bool:
+        return CuentaModel.objects.filter(hogar_id=hogar_id, pk=cuenta_id).exists()
diff --git a/backend/finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py b/backend/finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py
--- a/backend/finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py
+++ b/backend/finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py
@@ -1,4 +1,4 @@
 # finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py — IMovimientoQueryService con el ORM
-# (módulos 34, 37, 73 y 87)
+# (módulos 34, 37, 73, 87 y 88)
 #
 # Todo el ORM dentro: select_related para los nombres (una consulta, no N), Count de los adjuntos, values_list e
@@ -13,6 +13,8 @@ from core.domain.read_models.pagina import Pagina
 from core.domain.repositories.queries.paginacion_cursor import PaginacionCursor
 from core.infrastructure.database import paginacion
+from finanzas.domain.read_models.movimiento_del_mes import MovimientoDelMes
 from finanzas.domain.read_models.movimiento_exportado import MovimientoExportado
 from finanzas.domain.read_models.movimiento_listado import MovimientoListado
+from finanzas.domain.read_models.movimiento_sin_conciliar import MovimientoSinConciliar
 from finanzas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
 from finanzas.domain.repositories.queries.filtros_movimientos_query import FiltrosMovimientosQuery
@@ -77,4 +79,11 @@ def _a_listado(fila: MovimientoModel) -> MovimientoListado:
 
 
+def _categoria(nombre: str | None, padre: str | None) -> str | None:
+    """Como la enseña la app (Categoria.__str__): «Padre › Hija» si es una subcategoría."""
+    if nombre is None:
+        return None
+    return f"{padre} › {nombre}" if padre else nombre
+
+
 class MovimientoQueryServiceORM(IMovimientoQueryService):
     @staticmethod
@@ -99,2 +108,34 @@ class MovimientoQueryServiceORM(IMovimientoQueryService):
         for fecha, concepto, importe, cuenta, categoria, etiquetas in filas.iterator(chunk_size=2000):
             yield MovimientoExportado(fecha, concepto, importe, cuenta, categoria, tuple(etiquetas))
+
+    # ── Lo que leen otras apps (módulo 88) ──
+    def del_mes(self, hogar_id, mes):
+        # {% regroup %} del informe agrupa elementos CONSECUTIVOS: ordenados por la categoría
+        filas = (
+            MovimientoModel.objects.filter(hogar_id=hogar_id)
+            .del_mes(mes.inicio)
+            .order_by("categoria__nombre", "categoria_id", "fecha", "id")
+            .values_list(
+                "pk",
+                "fecha",
+                "concepto",
+                "importe",
+                "cuenta__nombre",
+                "categoria_id",
+                "categoria__nombre",
+                "categoria__padre__nombre",
+            )
+        )
+        return [
+            MovimientoDelMes(pk, fecha, concepto, importe, cuenta, categoria_id, _categoria(nombre, padre))
+            for pk, fecha, concepto, importe, cuenta, categoria_id, nombre, padre in filas
+        ]
+
+    def huellas_existentes(self, cuenta_id, huellas):
+        filas = MovimientoModel.objects.filter(cuenta_id=cuenta_id, huella__in=list(huellas))
+        return set(filas.values_list("huella", flat=True))
+
+    def sin_conciliar(self, cuenta_id, desde, hasta):
+        filas = MovimientoModel.objects.filter(cuenta_id=cuenta_id, huella="", fecha__range=(desde, hasta))
+        # el orden de siempre (Meta.ordering): a igual distancia, se empareja el mismo que en el módulo 75
+        return [MovimientoSinConciliar(*fila) for fila in filas.values_list("pk", "fecha", "importe")]
```

### 4.6 El publicador recibe el *outbox* como *port*

```diff
diff --git a/backend/finanzas/infrastructure/messaging/publicador_eventos_django.py b/backend/finanzas/infrastructure/messaging/publicador_eventos_django.py
--- a/backend/finanzas/infrastructure/messaging/publicador_eventos_django.py
+++ b/backend/finanzas/infrastructure/messaging/publicador_eventos_django.py
@@ -1,16 +1,18 @@
 # finanzas/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos con Django
-# (módulos 76, 77, 85 y 87)
+# (módulos 76, 77, 85, 87 y 88)
 #
 # Traduce cada evento de dominio a lo que significa en ESTE sistema:
-#   - un evento en el outbox (EventoPendiente), en la misma transacción que el cambio → Kafka (módulo 85);
+#   - un mensaje en el outbox (el port IOutbox de eventos), en la misma transacción que el cambio → Kafka (85);
 #   - un aviso interno (finanzas_signals.py) cuando la transacción se confirme → dashboard, presupuestos y WebSocket.
 from django.db import transaction
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
-from eventos import registro
+from eventos.application.ports.i_outbox import IOutbox
 from finanzas.domain.events.categorias_cambiadas_event import CategoriasCambiadasEvent
 from finanzas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
 from finanzas.domain.events.movimiento_modificado_event import MovimientoModificadoEvent
 from finanzas.domain.events.movimiento_registrado_event import MovimientoRegistradoEvent
+from finanzas.domain.events.movimientos_apuntados_event import MovimientosApuntadosEvent
+from finanzas.domain.events.movimientos_eliminados_event import MovimientosEliminadosEvent
 from finanzas.domain.events.movimientos_recategorizados_event import MovimientosRecategorizadosEvent
 from finanzas.domain.events.presupuesto_superado_event import PresupuestoSuperadoEvent
@@ -41,5 +43,11 @@ def _avisar_presupuesto_superado(presupuesto_id: int, gastado) -> None:
 
 class PublicadorEventosDjango(IPublicadorEventos):
+    def __init__(self, *, outbox: IOutbox):
+        # El outbox es un port del publicador (módulo 88): se lo da el contenedor, y en un test se puede cambiar
+        # por uno que falle sin tocar nada más.
+        self.outbox = outbox
+
     def publicar(self, *eventos: object) -> None:
+        registro = self.outbox
         for evento in eventos:
             match evento:
@@ -56,4 +64,10 @@ class PublicadorEventosDjango(IPublicadorEventos):
                     registro.movimientos_cambiados(ids)  # lee su estado ya actualizado, en esta transacción
                     _al_confirmar_movimientos_cambiados(MovimientoModel, hogar_id, meses)
+                case MovimientosApuntadosEvent(hogar_id=hogar_id, ids=ids, meses=meses):  # módulo 88
+                    registro.movimientos_cambiados(ids, tipo="movimiento.creado")
+                    _al_confirmar_movimientos_cambiados(MovimientoModel, hogar_id, meses)
+                case MovimientosEliminadosEvent(hogar_id=hogar_id, ids=ids, meses=meses):  # módulo 88
+                    registro.movimientos_cambiados(ids)  # ya no existen: un tombstone por cada uno
+                    _al_confirmar_movimientos_cambiados(MovimientoModel, hogar_id, meses)
                 case CategoriasCambiadasEvent(hogar_id=hogar_id):
                     transaction.on_commit(lambda hogar_id=hogar_id: dashboard_cache.invalidar(hogar_id))
```

El publicador no importa `eventos` por dentro: la interfaz `IOutbox` está en `eventos/application/ports/i_outbox.py` (88c §9.2; por qué la declara eventos y no finanzas, en §2.1) y el contenedor de finanzas pide la implementación al de eventos:

```diff
diff --git a/backend/finanzas/infrastructure/container.py b/backend/finanzas/infrastructure/container.py
--- a/backend/finanzas/infrastructure/container.py
+++ b/backend/finanzas/infrastructure/container.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/container.py — composition root de finanzas (módulo 87)
+# finanzas/infrastructure/container.py — composition root de finanzas (módulos 87 y 88)
 #
 # El ÚNICO sitio que sabe qué implementación va detrás de cada interfaz. Las views, las tareas, los receivers y los
@@ -10,4 +10,7 @@ from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.auditoria_django import AuditoriaDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
+from eventos.infrastructure import container as eventos
+from finanzas.application.apuntar_movimientos_use_case.apuntar_movimientos_use_case import ApuntarMovimientosUseCase
+from finanzas.application.apuntar_movimientos_use_case.i_apuntar_movimientos_use_case import IApuntarMovimientosUseCase
 from finanzas.application.comprobar_presupuestos_use_case.comprobar_presupuestos_use_case import (
     ComprobarPresupuestosUseCase,
@@ -16,4 +19,10 @@ from finanzas.application.comprobar_presupuestos_use_case.i_comprobar_presupuest
     IComprobarPresupuestosUseCase,
 )
+from finanzas.application.conciliar_movimientos_use_case.conciliar_movimientos_use_case import (
+    ConciliarMovimientosUseCase,
+)
+from finanzas.application.conciliar_movimientos_use_case.i_conciliar_movimientos_use_case import (
+    IConciliarMovimientosUseCase,
+)
 from finanzas.application.crear_categoria_use_case.crear_categoria_use_case import CrearCategoriaUseCase
 from finanzas.application.crear_categoria_use_case.i_crear_categoria_use_case import ICrearCategoriaUseCase
@@ -26,4 +35,14 @@ from finanzas.application.crear_categorias_por_defecto_use_case.i_crear_categori
 from finanzas.application.crear_presupuesto_use_case.crear_presupuesto_use_case import CrearPresupuestoUseCase
 from finanzas.application.crear_presupuesto_use_case.i_crear_presupuesto_use_case import ICrearPresupuestoUseCase
+from finanzas.application.descartar_propuestos_use_case.descartar_propuestos_use_case import DescartarPropuestosUseCase
+from finanzas.application.descartar_propuestos_use_case.i_descartar_propuestos_use_case import (
+    IDescartarPropuestosUseCase,
+)
+from finanzas.application.desconciliar_movimientos_use_case.desconciliar_movimientos_use_case import (
+    DesconciliarMovimientosUseCase,
+)
+from finanzas.application.desconciliar_movimientos_use_case.i_desconciliar_movimientos_use_case import (
+    IDesconciliarMovimientosUseCase,
+)
 from finanzas.application.eliminar_categoria_use_case.eliminar_categoria_use_case import EliminarCategoriaUseCase
 from finanzas.application.eliminar_categoria_use_case.i_eliminar_categoria_use_case import IEliminarCategoriaUseCase
@@ -34,4 +53,8 @@ from finanzas.application.eliminar_movimiento_use_case.i_eliminar_movimiento_use
     IEliminarMovimientoUseCase,
 )
+from finanzas.application.eliminar_movimientos_use_case.eliminar_movimientos_use_case import EliminarMovimientosUseCase
+from finanzas.application.eliminar_movimientos_use_case.i_eliminar_movimientos_use_case import (
+    IEliminarMovimientosUseCase,
+)
 from finanzas.application.eliminar_presupuesto_use_case.eliminar_presupuesto_use_case import (
     EliminarPresupuestoUseCase,
@@ -120,5 +143,5 @@ from finanzas.infrastructure.messaging.publicador_eventos_django import Publicad
 
 def _transaccion_y_eventos() -> dict:
-    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango()}
+    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango(outbox=eventos.outbox())}
 
 
@@ -162,4 +185,35 @@ def recategorizar_movimientos() -> IRecategorizarMovimientosUseCase:
 
 
+def eliminar_movimientos() -> IEliminarMovimientosUseCase:
+    return EliminarMovimientosUseCase(
+        movimientos=MovimientoCommandRepositoryORM(), auditoria=AuditoriaDjango(), **_transaccion_y_eventos()
+    )
+
+
+def descartar_propuestos() -> IDescartarPropuestosUseCase:
+    return DescartarPropuestosUseCase(
+        movimientos=MovimientoCommandRepositoryORM(), auditoria=AuditoriaDjango(), **_transaccion_y_eventos()
+    )
+
+
+# ── Lo que apuntan los procesos: tickets, extractos, el seed (módulo 88) ──
+def apuntar_movimientos() -> IApuntarMovimientosUseCase:
+    return ApuntarMovimientosUseCase(
+        movimientos=MovimientoCommandRepositoryORM(),
+        cuentas=CuentaCommandRepositoryORM(),
+        categorias=CategoriaCommandRepositoryORM(),
+        comercios=ReconocedorComerciosORM(),
+        **_transaccion_y_eventos(),
+    )
+
+
+def conciliar_movimientos() -> IConciliarMovimientosUseCase:
+    return ConciliarMovimientosUseCase(movimientos=MovimientoCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
+def desconciliar_movimientos() -> IDesconciliarMovimientosUseCase:
+    return DesconciliarMovimientosUseCase(movimientos=MovimientoCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
 # ── Categorías ──
 def crear_categoria() -> ICrearCategoriaUseCase:
```

Si hiciste el ejercicio 3 del 87, su test (`finanzas/tests/infrastructure/test_container.py`) sigue cambiando el publicador entero; solo cambia el `__init__` de su doble, que ahora recibe el `outbox` que le pasa el contenedor (y no lo usa). Con el *port*, un test podría ir más fino y cambiar solo `eventos.infrastructure.container.outbox` por uno que falle.

### 4.7 El *seed*: un proceso más

El *seed* se reescribe cuando hogares ya tiene su contenedor (paso 3 de §1, 88b §5); se enseña aquí porque es un cliente más de `ApuntarMovimientosUseCase`.

`manage.py seed` (el de desarrollo y el de los E2E) es un proceso que apunta 2.000 movimientos: crea el hogar con `CrearHogarUseCase` (y con él sus categorías por defecto), apunta con `ApuntarMovimientosUseCase` con el comercio y la categoría ya resueltos, y crea un presupuesto con `CrearPresupuestoUseCase`. Los eventos del *outbox* salen solos. El usuario, la cuenta y los comercios siguen siendo ORM: la cuenta es CRUD (§2.9), el usuario de demostración no es un registro de verdad (no hay email que confirmar) y los comercios se crean directamente porque el *seed* necesita sus ids antes de apuntar (los pasa ya resueltos en `comercio_id`): son datos de partida, como los de una *factory*. Ninguno de los tres tiene eventos, así que la alarma (§2.8) no los vigila: solo vigila lo que tiene eventos (movimientos, presupuestos, categorías y membresías, 88c §13.1).

Como crea `demo@example.com` con una contraseña que está en el repositorio, sin `DEBUG` no se ejecuta salvo con `--forzar` (los E2E y el despliegue local del 64 lo piden a sabiendas).

```python
# backend/finanzas/management/commands/seed.py
import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.domain.vo.actor import Actor
from finanzas.application.apuntar_movimientos_use_case.dtos.apuntar_movimientos_input_dto import (
    ApuntarMovimientosInputDTO,
)
from finanzas.application.apuntar_movimientos_use_case.dtos.movimiento_apuntado_input_dto import (
    MovimientoApuntadoInputDTO,
)
from finanzas.application.crear_presupuesto_use_case.dtos.crear_presupuesto_input_dto import CrearPresupuestoInputDTO
from finanzas.domain.enums.origen import Origen
from finanzas.infrastructure import container as finanzas
from finanzas.models import Categoria, Comercio, Cuenta
from hogares.application.crear_hogar_use_case.dtos.crear_hogar_input_dto import CrearHogarInputDTO
from hogares.infrastructure import container as hogares
from usuarios.models import Usuario

COMERCIOS = [
    ("Mercadona", "Supermercado", (-120, -8)),
    ("Lidl", "Supermercado", (-80, -5)),
    ("Repsol", "Combustible", (-70, -30)),
    ("Metro de Madrid", "Transporte público", (-20, -2)),
    ("Netflix", "Suscripciones", (-13, -13)),
    ("Farmacia Sol", "Farmacia", (-35, -4)),
    ("Bar Manolo", "Restaurantes", (-45, -6)),
    ("Zara", "Ropa", (-90, -15)),
]


class Command(BaseCommand):
    help = "Crea un usuario demo con un hogar y movimientos de ejemplo (solo desarrollo)."

    def add_arguments(self, parser):
        parser.add_argument("--movimientos", type=int, default=2000)
        parser.add_argument("--email", default="demo@example.com")
        parser.add_argument("--forzar", action="store_true", help="Sin DEBUG (la CI de producción, los tests)")

    @transaction.atomic
    def handle(self, *args, movimientos, email, forzar=False, **opciones):
        # Crea un usuario con una contraseña publicada en el curso: en producción, solo si se pide a sabiendas
        if not settings.DEBUG and not forzar:
            raise CommandError("seed crea demo@example.com con una contraseña conocida: solo con DEBUG, o --forzar.")
        usuario, creado = Usuario.objects.get_or_create(email=email, defaults={"nombre": "Demo", "is_active": True})
        if creado:
            usuario.set_password("demo12345-demo")
            usuario.save()
        hogar_id = hogares.crear_hogar().ejecutar(CrearHogarInputDTO(usuario.pk, "Casa demo")).id
        cuenta = Cuenta.objects.create(hogar_id=hogar_id, nombre="Cuenta común")
        categorias = dict(Categoria.objects.filter(hogar_id=hogar_id).values_list("nombre", "id"))
        comercios = [
            (Comercio.objects.get_or_create(hogar_id=hogar_id, nombre=n)[0], cat, r) for n, cat, r in COMERCIOS
        ]

        hoy = date.today()
        nuevos = []
        for _ in range(movimientos):
            comercio, cat, (minimo, maximo) = random.choice(comercios)
            nuevos.append(
                MovimientoApuntadoInputDTO(
                    fecha=hoy - timedelta(days=random.randint(0, 540)),
                    importe=Decimal(random.uniform(minimo, maximo)).quantize(Decimal("0.01")),
                    concepto=comercio.nombre.upper(),
                    comercio_id=comercio.pk,
                    categoria_id=categorias.get(cat),
                )
            )
        for mes in range(18):  # nóminas
            # meses del calendario (año * 12 + mes), no "30 días por mes": desde el 1 de marzo, enero y dos diciembres
            anio, indice = divmod(hoy.year * 12 + hoy.month - 1 - mes, 12)
            dia = date(anio, indice + 1, 28)
            if dia > hoy:  # la de este mes, solo si ya ha llegado el 28
                continue
            nuevos.append(
                MovimientoApuntadoInputDTO(
                    fecha=dia, importe=Decimal("2150.00"), concepto="NOMINA", categoria_id=categorias["Nómina"]
                )
            )
        # Como cualquier otro proceso: por los use cases de finanzas (un INSERT y sus eventos para Kafka)
        actor = Actor.sistema(en_nombre_de=usuario.pk)
        finanzas.apuntar_movimientos().ejecutar(
            ApuntarMovimientosInputDTO(hogar_id, actor, cuenta.pk, Origen.MANUAL, tuple(nuevos))
        )
        finanzas.crear_presupuesto().ejecutar(
            CrearPresupuestoInputDTO(hogar_id, actor, categorias["Supermercado"], hoy.replace(day=1), Decimal("400"))
        )
        self.stdout.write(self.style.SUCCESS(f"Hogar {hogar_id} con {len(nuevos)} movimientos para {email}"))
```

Con sus tests (los primeros que tiene):

```python
# backend/finanzas/tests/management/commands/test_seed.py
"""El seed de desarrollo (y de los E2E) entra por los use cases, como cualquier otro proceso."""

from datetime import date

import pytest
import time_machine
from django.core.management import CommandError, call_command

from eventos.models import EventoPendiente
from finanzas.models import Movimiento, Presupuesto

pytestmark = pytest.mark.django_db


@time_machine.travel("2026-03-01 10:00", tick=False)
def test_seed():
    call_command("seed", movimientos=30, email="demo@example.com", forzar=True, stdout=None)
    assert Movimiento.objects.count() == 30 + 17  # y las nóminas: la de marzo aún no ha llegado
    assert not Movimiento.objects.filter(comercio__isnull=True).exclude(concepto="NOMINA").exists()
    assert Presupuesto.objects.count() == 1
    assert EventoPendiente.objects.filter(tipo="movimiento.creado").count() == 47  # sus eventos para Kafka


@time_machine.travel("2026-03-01 10:00", tick=False)
def test_una_nomina_por_mes_aunque_se_ejecute_el_dia_1():
    """El día 1 de marzo, las 17 nóminas son de 17 meses distintos y la última es la de febrero (aún no es 28)."""
    call_command("seed", movimientos=0, forzar=True, stdout=None)
    meses = sorted(Movimiento.objects.filter(concepto="NOMINA").values_list("fecha", flat=True))
    assert meses[-1] == date(2026, 2, 28) and meses[0] == date(2024, 10, 28)
    assert len({(f.year, f.month) for f in meses}) == len(meses) == 17


def test_sin_debug_no_se_ejecuta_a_menos_que_se_fuerce(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="solo con DEBUG, o --forzar"):
        call_command("seed", movimientos=0, stdout=None)
    assert not Movimiento.objects.exists()
```

---

**Sigue en 88b** (hogares, usuarios, tickets e importaciones).
