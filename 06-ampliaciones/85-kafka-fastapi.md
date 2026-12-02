# 85 · Ampliación: Kafka y un *microservice* de estadísticas con FastAPI

> **Objetivo:** que *Gastos* **publique lo que pasa** y que otro servicio, con su propio código, su propia base de datos y su propio ritmo, **reaccione** sin que Django sepa ni que existe. Cada cambio de un movimiento o de una membresía se guarda como *event* en la misma *transaction* que el cambio (***outbox pattern***), un proceso lo publica en **Kafka** y un ***microservice* de estadísticas en FastAPI** lo consume y mantiene su propia vista de los datos (una *projection*), con la que responde a una tarjeta nueva del *dashboard*. Con todo lo que hace que esto funcione de verdad: orden por *key*, *idempotency*, *offsets* confirmados a mano (*manual commit*), reconstruir desde el histórico (*replay*), *traces* que cruzan los dos servicios y un *deployment* en la misma VM.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 84 y no toca el proyecto base: el resultado está en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en los *commits* `85` (el cuerpo del módulo) y `85 ejercicios` de ese repo (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 09 (*transactions*), 15 (*signals*), 26 (RabbitMQ y Celery, para comparar), 31 (tests), 35 (JWT), 36 (*permissions*), 64 (Docker), 66 (CI/CD), 68 y 83 (producción), 72 (*models*), 75 (importaciones), 77 (*dashboard*), 84 (OpenTelemetry y Grafana).
>
> **Documentación oficial:** [Kafka: introduction](https://kafka.apache.org/documentation/#introduction) · [Kafka: design (log, compaction, guarantees)](https://kafka.apache.org/documentation/#design) · [*Image* Docker de Apache Kafka](https://hub.docker.com/r/apache/kafka) · [confluent-kafka-python](https://docs.confluent.io/kafka-clients/python/current/overview.html) · [Configuration de librdkafka](https://github.com/confluentinc/librdkafka/blob/master/CONFIGURATION.md) · [*Outbox pattern*](https://microservices.io/patterns/data/transactional-outbox.html) · [FastAPI](https://fastapi.tiangolo.com/) · [SQLAlchemy 2](https://docs.sqlalchemy.org/en/20/) · [Alembic](https://alembic.sqlalchemy.org/) · [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) · [PyJWT](https://pyjwt.readthedocs.io/) · [*Semantic conventions* de *messaging* (OpenTelemetry)](https://opentelemetry.io/docs/specs/semconv/messaging/)

![La tarjeta del servicio de estadísticas en el dashboard, con datos reales del recorrido de prueba](img/85-tarjeta.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 explica **qué** es una *event-driven architecture*; aquí verás **qué hace falta para que funcione sin perder ni duplicar nada**.

### El problema, con un ejemplo que ya conoces

El *dashboard* gana una tarjeta nueva, "¿Qué días gastáis más?". Sus datos los calcula **otro servicio** (FastAPI), con **su propia base de datos**. Cada vez que alguien crea, cambia o borra un movimiento en Django, ese servicio tiene que enterarse. ¿Cómo?

- **"Django llama al servicio por HTTP en cada cambio."** Si el servicio está caído, ¿falla el gasto del usuario? ¿Lo reintentas tú? ¿Y si mañana hay un tercer servicio, tocas Django otra vez?
- **"Django publica en Kafka desde la *view*, después de guardar."** Si el proceso muere justo entre el `COMMIT` y la publicación, el cambio existe y el *event* **no**: el servicio no se entera nunca. Si publicas antes de guardar y el guardado falla, el servicio cuenta un gasto que **no existe**. Es el ***dual write***: dos sistemas y ninguna *transaction* que abarque a los dos.

Y en el lado del servicio aparecen tres problemas más:

1. **Duplicados.** Cualquier sistema que reintenta puede entregar el mismo mensaje dos veces. Si el servicio suma el importe en cada mensaje, cuenta de más.
2. **Mensajes perdidos al leer.** Si el servicio marca un mensaje como leído y muere antes de guardarlo, ese cambio no llega nunca.
3. **Empezar de cero.** El servicio nace hoy, pero los movimientos existen desde hace meses. ¿De dónde saca el histórico?

Cada problema tiene su pieza en este módulo: el ***outbox*** y el ***relay*** (*dual write*), el ***idempotent consumer*** (duplicados), los ***offsets* confirmados a mano** (mensajes perdidos) y los ***compacted topics*** (empezar de cero).

### La idea en una imagen: qué protege cada tramo

![Dónde se puede perder, duplicar o desordenar un event y qué pieza lo evita](img/85-garantias.svg)

- **El *outbox*** es una tabla de Django (`EventoPendiente`). El *event* se guarda **en la misma *transaction*** que el cambio: o se guardan los dos, o ninguno. Publicar ya no es asunto de la *request*.
- **El *relay*** (`manage.py publicar_eventos`) es otro proceso. Lee lo pendiente, lo publica en Kafka y, **cuando Kafka lo confirma**, lo marca como publicado. Si muere entre las dos cosas, al volver lo publica otra vez. Esa garantía se llama ***at-least-once***: duplicados sí, pérdidas no.
- **Kafka ordena por *key***: todas las versiones del movimiento 7 llevan la *key* `"7"`, caen en la misma *partition* y se leen en el orden en que se publicaron.
- **El *consumer* hace dos cosas en orden**: guarda el *batch* en su base de datos (`COMMIT`) y **después** confirma el *offset* a Kafka. Y aplica cada mensaje con un *upsert* que solo gana si la `version` es más alta. Por eso un duplicado o un mensaje viejo no cambian nada: es ***idempotent***.

Es la **bandeja de salida (*outbox*) del correo**: pulsas "Enviar" sin cobertura y no falla nada, porque el mensaje espera en la bandeja y sale solo cuando vuelve la red. Y cada *consumer group* lleva su propio **marcapáginas** (*offset*) en el mismo libro: Kafka no arranca páginas al leerlas.

### El *topic* compactado: el histórico como estado

Kafka no borra un mensaje al leerlo. Un *topic* con `cleanup.policy=compact` va borrando las versiones viejas de cada *key* y conserva **la última**. Leído desde el principio, es una copia del estado actual:

![Un topic compactado antes y después de la compaction, con dos consumer groups](img/85-compactacion.svg)

Por eso el servicio puede nacer hoy, o perder su base de datos, y **reconstruirse** leyendo desde el *offset* 0, sin preguntar nada a Django. Y una columna nueva en la *projection* se rellena igual (ejercicio 4).

| | *Offset* confirmado **antes** de guardar | *Offset* confirmado **después** de guardar |
|---|---|---|
| Si el *consumer* muere en medio | El mensaje se da por leído **sin aplicar**: perdido | Se vuelve a leer y se aplica **otra vez** |
| Garantía | *At-most-once* | *At-least-once* |
| Lo que exige | Nada (y pierdes datos) | Un *idempotent consumer* |
| En Gastos | No (por eso `enable.auto.commit=False`) | **Sí** |

### Pruébalo: *outbox*, *relay* e *idempotent consumer* con SQLite

Sin Docker ni Kafka: dos bases de datos SQLite en memoria (la de Django y la del servicio) y una lista que hace de *topic*. El *relay* muere a propósito tras publicar, y el *consumer* recibe un lote viejo otra vez.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/85-outbox/`, fuera de Gastos. Crea ahí `outbox.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
python3 outbox.py
```

```python
# outbox.py — outbox + relay + consumidor idempotente, con SQLite y una lista haciendo de Kafka
import json
import sqlite3

django = sqlite3.connect(":memory:")
django.executescript("""
    CREATE TABLE movimiento (id INTEGER PRIMARY KEY, importe TEXT);
    CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, clave TEXT, valor TEXT, publicado INTEGER DEFAULT 0);
""")
kafka = []  # el topic: un log al que solo se añade


def guardar(id, importe, fallar=False):
    try:
        with django:  # UNA transacción: el cambio y su evento, o ninguno
            django.execute("INSERT OR REPLACE INTO movimiento VALUES (?, ?)", (id, importe))
            django.execute("INSERT INTO outbox (clave, valor) VALUES (?, ?)", (str(id), json.dumps({"id": id, "importe": importe})))
            if fallar:
                raise RuntimeError(f"falla al guardar el movimiento {id}")
    except RuntimeError as e:
        print("  rollback:", e)


def relay(morir_antes_de_marcar=False):  # otro proceso: publica lo pendiente y lo marca
    for ev, clave, valor in django.execute("SELECT id, clave, valor FROM outbox WHERE publicado = 0 ORDER BY id").fetchall():
        kafka.append({"clave": clave, "version": ev, "valor": json.loads(valor)})
        if morir_antes_de_marcar:
            return print(f"  el relay muere: evento {ev} publicado, pero sin marcar")
        with django:
            django.execute("UPDATE outbox SET publicado = 1 WHERE id = ?", (ev,))


estadisticas = sqlite3.connect(":memory:")  # la base de datos del OTRO servicio
estadisticas.execute("CREATE TABLE proyeccion (id INTEGER PRIMARY KEY, importe TEXT, version INTEGER)")


def consumir(mensajes):  # idempotente: solo gana una versión MÁS ALTA que la guardada
    with estadisticas:
        for m in mensajes:
            estadisticas.execute("""
                INSERT INTO proyeccion VALUES (:id, :importe, :version)
                ON CONFLICT (id) DO UPDATE SET importe = excluded.importe, version = excluded.version
                WHERE excluded.version > proyeccion.version""", {**m["valor"], "version": m["version"]})


guardar(1, "-12.50"); guardar(2, "-30.00"); guardar(3, "-99.00", fallar=True); guardar(1, "-15.00")
relay(morir_antes_de_marcar=True)  # publica el primer evento y muere
relay()                            # al volver publica todo lo pendiente: el primero, otra vez
print("kafka:       ", [(m["clave"], m["version"]) for m in kafka])
consumir(kafka)                    # el consumidor aplica todo…
consumir(kafka[:2])                # …y tras un fallo vuelve a recibir un lote viejo (los dos primeros)
print("django:      ", django.execute("SELECT * FROM movimiento ORDER BY id").fetchall())
print("estadisticas:", estadisticas.execute("SELECT id, importe FROM proyeccion ORDER BY id").fetchall())
```

```text
  rollback: falla al guardar el movimiento 3
  el relay muere: evento 1 publicado, pero sin marcar
kafka:        [('1', 1), ('1', 1), ('2', 2), ('1', 3)]
django:       [(1, '-15.00'), (2, '-30.00')]
estadisticas: [(1, '-15.00'), (2, '-30.00')]
```

Lo que tienes que ver:

- **El movimiento 3 no existe en ningún sitio**: el *rollback* se llevó el cambio **y** su *event*. Con un *dual write*, el servicio lo habría contado.
- **El *event* 1 está dos veces en el *topic*** (*at-least-once*), y aun así la *projection* coincide con Django. La `version` es el id del *outbox*: crece con cada cambio.
- Rompe algo: quita la línea `WHERE excluded.version > proyeccion.version`. El *batch* viejo pisa al nuevo y el servicio dice `(1, '-12.50')` mientras Django dice `-15.00`. Sin *idempotency*, *at-least-once* significa **datos incorrectos**.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Outbox* (`EventoPendiente`) en la misma *transaction* | Cambio y *event*, juntos o ninguno | *Dual write*: cambios sin *event* o *events* sin cambio |
| `transaction.atomic` en las *views* + `_exigir_transaccion()` | Que de verdad haya una *transaction* | En *autocommit*, el cambio y el *event* son dos `COMMIT` |
| Aviso manual tras `bulk_create()`, `update()` y `SET_NULL` | Los cambios en bloque no emiten `post_save` | Importaciones y recategorizaciones que el servicio no ve nunca |
| *Relay* (`publicar_eventos`), uno solo | Publicar fuera de la *request*, con *retries* y en orden | Si Kafka cae, cae la *request*; con dos *relays*, el orden en Kafka deja de ser el real |
| *Key* = id del movimiento | Orden por *partition* | Las versiones de un movimiento se leen desordenadas |
| *Header* `version` (id del *outbox*) | Saber qué mensaje es más nuevo | Una fecha empata en el mismo milisegundo y no cambia con `update()` |
| `cleanup.policy=compact` + *tombstones* | El *topic* guarda el estado actual para siempre | Con 7 días de retención, reconstruir solo recupera una semana |
| *Consumer group* `estadisticas` | Kafka recuerda hasta dónde ha leído | Al reiniciar, o lo relees todo o te saltas mensajes |
| `enable.auto.commit=False`, *commit* tras la BD | No dar por leído lo que no se ha guardado | El *autocommit* confirma cada 5 s, aunque el *batch* no esté en PostgreSQL |
| `_rebobinar()` tras un fallo | Volver al primer mensaje del *batch* fallido | El siguiente `consume()` sigue **después**: mensajes perdidos hasta reiniciar |
| *Upsert* `ON CONFLICT … WHERE version <` | Idempotencia en una sola sentencia | Duplicados que suman dos veces, o "leer y luego escribir" con una *race condition* |
| `publicar_estado` | *Events* para lo que existía antes del *outbox* | El servicio solo conoce los movimientos creados después de instalarlo |
| `AsyncSession` y `async def` en la API | Esperar a PostgreSQL sin ocupar el *event loop* | Con una `Session` normal dentro de un `async def`, cada *query* para todas las peticiones del proceso |

### Dónde encaja en Gastos

- **Antes**: el Gastos del módulo 84, con OpenTelemetry. El *outbox* guarda también el `traceparent` de la *request*, y una *trace* sigue el cambio de Django al *relay*, a Kafka y al *consumer* (§8). Código en `code_base/4.proyecto-final-ampliado/`, *commits* "85" y "85 ejercicios".
- **En Django**, una *app* nueva, `backend/eventos/`: `models.py` (`EventoPendiente`), `registro.py` y `receptores.py` (escribir los *events*), `topics.py`, `relay.py` y los comandos `crear_topics`, `publicar_eventos` y `publicar_estado`.
- **El servicio**, en `estadisticas/estadisticas/`: `proyeccion.py` (el *upsert* *idempotent*), `consumidor.py`, `api.py` (FastAPI), `reconstruir.py`. Y en Angular, `features/dashboard/components/dias-semana/dias-semana.ts` (con su `dias-semana.html`), la tarjeta, y `DashboardApi.diasSemana()` (`services/dashboard-api.ts`), su *resource*.
- **Kafka** se levanta con `compose.eventos.yaml` en local y con siete servicios más en `compose.prod.yaml` (§9): cuatro permanentes (`kafka`, `relay`, `estadisticas-api`, `estadisticas-consumidor`) y tres que hacen su tarea y terminan (`topics`, `estadisticas-bd`, `estadisticas-migrate`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "¿Por qué no publicas en Kafka directamente desde la <i>view</i>, justo después de guardar?"</summary>

Porque es un *dual write*: la base de datos y Kafka son dos sistemas y no hay *transaction* que abarque a los dos. Si el proceso muere entre el `COMMIT` y la publicación, el *event* se pierde para siempre. Con el *outbox*, el *event* se guarda en la misma *transaction* que el cambio y un *relay* lo publica después, reintentando si Kafka no está.
</details>

<details>
<summary>2. El <i>relay</i> garantiza <i>at-least-once</i>. ¿Qué tiene que hacer el <i>consumer</i> para que el resultado sea correcto?</summary>

Ser *idempotent*: aplicar el mismo mensaje dos veces (o una versión vieja que llega tarde) no debe cambiar nada. En Gastos, el *upsert* solo escribe si la `version` del mensaje es mayor que la guardada. Para efectos que no se pueden repetir (sumar a un contador, enviar un email), se guarda el id de cada *event* procesado en la misma *transaction*.
</details>

<details>
<summary>3. El <i>topic</i> tiene 3 <i>partitions</i>. ¿Cuántos <i>consumers</i> del grupo <code>estadisticas</code> trabajan a la vez si arrancas cinco?</summary>

Tres. Cada *partition* se asigna a **un solo** *consumer* del grupo, así que los otros dos se quedan de reserva y entran si cae uno (*rebalance*). Para más paralelismo hacen falta más *partitions*, y se pueden aumentar pero no reducir.
</details>

<details>
<summary>4. Borras la base de datos del servicio de estadísticas por error. ¿Cómo la recuperas sin tocar Django?</summary>

Vacías las tablas y vuelves a leer los *topics* desde el *offset* 0 (borrando el *consumer group* o reseteando sus *offsets*). Como están compactados, contienen la última versión de cada movimiento y membresía: la *projection* queda como estaba. Y si también se perdiera Kafka, `publicar_estado` lo vuelve a llenar desde Django, que es la *source of truth*.
</details>

> **Ahora sí, el detalle.** Qué es (y qué no es) una *event-driven architecture* (§1), Kafka en diez minutos (§2), el diseño y los mensajes (§3), Kafka en local (§4), el *outbox* y el *relay* en Django (§5), el servicio FastAPI con su *consumer*, su *projection* y su API asíncrona (§6), la tarjeta de Angular (§7), la *trace* de punta a punta (§8), producción (§9) y qué cambiaría en una empresa (§10). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. ¿*Gastos* es una aplicación *event-driven*?

Hasta el módulo 84, **no**. Y es importante saber explicar por qué, porque en una entrevista "uso RabbitMQ y Celery" suena a "mi arquitectura es *event-driven*" y no es lo mismo.

*Gastos* es un **monolito (*monolith*) con procesamiento asíncrono**. Cuando subes un ticket, Django encola en RabbitMQ la tarea `procesar_ticket`: un **mensaje de órdenes** (*command*: "haz esto") que solo entiende un *consumer*, el *worker* de Celery, que es **el mismo código** que lo envió, desplegado en otro proceso. Las *signals* de Django (`movimientos_cambiados`, módulo 76) y los avisos por WebSocket (módulo 76) también son *events*, pero **internos**: viven dentro del mismo proyecto, se llaman por su nombre de Python y se despliegan juntos. Si mañana cambias `procesar_ticket`, cambias a la vez quien la encola y quien la ejecuta.

Una arquitectura **dirigida por eventos** (*event-driven architecture*) es otra cosa: un servicio **publica hechos** (*events*) ("ha pasado esto": `pedido.creado`, `movimiento.actualizado`) sin saber quién los va a usar, y **otros servicios**, con su propio código, su propio equipo y su propia base de datos, **se suscriben** a los que les interesan. Quien publica no espera respuesta ni conoce a sus *consumers*: mañana puede aparecer un tercero sin tocar al primero.

| | Mensaje de **órdenes** (*command*: Celery + RabbitMQ) | ***Domain event*** (Kafka, este módulo) |
|---|---|---|
| Qué dice | "Haz esto": `procesar_ticket(42)` | "Ha pasado esto": `movimiento 42 actualizado`, con su estado |
| Quién lo entiende | Un *consumer* concreto, que el emisor (*producer*) conoce | Cualquiera que se suscriba; el emisor no sabe quién |
| Después de consumirlo | Desaparece de la *queue* | Sigue en el *log*: otro *consumer* puede leerlo, ahora o dentro de un mes |
| Si el *consumer* falla | Se reintenta la *task* | El *consumer* retoma desde su último *offset*; los demás ni se enteran |
| Ejemplo | Enviar un email, procesar un OCR | La tienda publica `pedido.creado`; facturación, almacén y analítica reaccionan cada uno a su manera |

El ejemplo clásico es una **tienda *online***: el servicio de pedidos publica `pedido.creado` y no hace nada más. Facturación emite la factura, almacén reserva el stock, marketing actualiza su segmentación y analítica suma la venta, cada uno en su servicio, a su ritmo, con su base de datos. Si analítica está caída una hora, cuando vuelve lee lo que se perdió y se pone al día; mientras tanto, los pedidos siguen entrando.

**¿Qué es un "servicio"?** Una pieza que se **despliega por separado** (su *image*, su proceso, su ciclo de versiones), **es dueña de sus datos** (nadie más escribe ni lee su base de datos) y se comunica con los demás **solo por contratos**: una API HTTP o unos *events* con un formato acordado (*contract*). Si dos "servicios" leen la misma tabla, son un monolito repartido en dos procesos. En este módulo, el servicio de estadísticas cumple las tres: *image* propia, base de datos propia (con un usuario de PostgreSQL que ni siquiera puede abrir la de Django) y dos contratos: los mensajes de Kafka que lee y la API HTTP que ofrece.

> 🎤 **La frase de entrevista:** *"Gastos empezó como un monolito Django con procesamiento asíncrono (Celery sobre RabbitMQ para OCR, IA e importaciones). Después lo convertí en una event-driven architecture: Django publica en Kafka los cambios de su dominio con el outbox pattern, en la misma transaction que el cambio, y un microservice de estadísticas en FastAPI, con su propia base de datos, los consume de forma idempotent y puede reconstruir su estado leyendo los topics desde el principio."* Al terminar este módulo, esta frase **ya es cierta**, y sabrás contestar a la pregunta que siempre viene detrás: *"¿y cómo garantizas que no se pierde ningún event?"* (§3).

### Los *events* que ya tenía *Gastos*

Para no confundirlos con los de este módulo:

| Mecanismo | Alcance | Ejemplo |
|---|---|---|
| *Signals* de Django | Dentro del proceso | `movimientos_cambiados` invalida la *cache* del *dashboard* (77) |
| *Tasks* de Celery por RabbitMQ | Entre procesos del **mismo** código | `procesar_ticket`, `importar_lote`, `comprobar_presupuestos_tarea` |
| Channels (Redis) | Del servidor al navegador | "Ticket procesado", alertas de presupuesto (76) |
| **Kafka (este módulo)** | **Entre servicios distintos**, con histórico | `gastos.movimientos`, `gastos.membresias` |

---

## 2. Kafka en diez minutos

Kafka **no es una *queue*: es un *log***. Un fichero al que solo se añade al final, partido en trozos y replicado. Los *consumers* no "sacan" mensajes: cada uno **lee** a su ritmo y recuerda **por dónde va**.

```text
 topic gastos.movimientos (3 particiones)
 ┌──────────────────────────────────────────────────────────────┐
 │ partición 0 │ m7 v1 │ m3 v1 │ m7 v2 │ m9 v1 │ …              │ ◀── el productor añade al final
 │ partición 1 │ m1 v1 │ m4 v1 │ m1 v2 │ …                      │     (la clave decide la partición)
 │ partición 2 │ m2 v1 │ m5 v1 │ …                              │
 └──────────────────────────────────────────────────────────────┘
                 ▲ offset 0, 1, 2…: la posición de cada mensaje en SU partición
 grupo "estadisticas": "en la 0 voy por el offset 3, en la 1 por el 2…" (lo guarda Kafka)
```

- **Topic**: un nombre (`gastos.movimientos`) para un tipo de mensajes. ***Partition***: cada topic se parte en *N* *logs* independientes; es la unidad de paralelismo y de orden.
- **Offset**: la posición de un mensaje dentro de su *partition*. Kafka **solo garantiza el orden dentro de una *partition***.
- ***Key***: el *producer* manda cada mensaje con una *key* (aquí, el id del movimiento) y Kafka la convierte en *partition* con un *hash*. **Misma *key* → misma *partition* → mismo orden**. Por eso todas las versiones del movimiento 7 se leen en el orden en que se publicaron, aunque haya 3 *partitions*.
- **Consumer group**: varios *consumers* con el mismo `group.id` se **reparten** las *partitions* (cada *partition*, a un solo *consumer* del grupo) y Kafka guarda, **por grupo**, el último *offset* confirmado (*committed offset*) de cada *partition*. Otro grupo lee lo mismo desde donde quiera, sin molestar al primero. Con 3 *partitions*, como mucho 3 *consumers* útiles en un grupo.
- **Retención** (*retention*): Kafka no borra un mensaje al leerlo. Lo borra por tiempo o tamaño (`cleanup.policy=delete`, 7 días por defecto)… o **compacta** (*compaction*, `cleanup.policy=compact`): para cada *key* conserva al menos **el último** mensaje y va borrando los anteriores. Un *compacted topic* con *key* = id es **una copia del estado actual** de todos los objetos, y un *consumer* nuevo lo lee desde el principio y reconstruye su base de datos entera. Es lo que usa este módulo.

  **La *compaction* no es inmediata.** Cada *partition* se guarda en archivos (***segments***); solo se escribe en el último, el *segment* activo, y ese no se compacta. Un hilo de fondo limpia los *segments* cerrados cuando hay suficientes versiones viejas (`min.cleanable.dirty.ratio`). Por eso en el panel verás varias versiones de una misma *key* durante horas, y un *consumer* que lee desde el principio recibe **al menos la última** de cada *key*, a veces precedida de otras anteriores: llegan en orden, y la versión (§3) hace el resto.
- **Tombstone**: un mensaje con valor nulo para una *key* dice "este objeto ya no existe". La *compaction* acaba borrando la *key* entera (pasado `delete.retention.ms`, para que los *consumers* lleguen a verlo).
- **KRaft** (*Kafka Raft*): el *cluster* se coordina solo, sin ZooKeeper (KRaft es estable desde Kafka 3.3; desde la 4.0, el modo ZooKeeper ya no existe). En local y en la VM, un único nodo hace de *broker* (guarda y sirve mensajes) y de *controller* (gestiona el *cluster*).

### ¿Kafka o RabbitMQ?

Los dos están en *Gastos* y no compiten: cada uno hace lo suyo.

| | RabbitMQ (módulo 26) | Kafka |
|---|---|---|
| Modelo | *Queues*: el mensaje se entrega y se borra | *Log*: el mensaje se queda; cada grupo recuerda por dónde va |
| Pensado para | Trabajo: *tasks*, órdenes (*commands*), RPC (*Remote Procedure Call*) | Hechos: *events*, histórico, *streaming*, integración entre servicios |
| Varios *consumers* | Compiten por los mensajes de una *queue* (o un *exchange* copia a varias *queues*) | Cada grupo lee **todo** el topic; dentro de un grupo se reparten *partitions* |
| Releer lo antiguo | No (salvo *streams* de RabbitMQ 3.9+) | Sí: se rebobina el *offset* |
| Orden | Por *queue* (se pierde con varios *consumers* y *retries*) | Por *partition*, con *key* |
| Enrutado | Rico: *exchanges* `direct`, `topic`, `headers`; prioridades; TTL; *dead letter* | Simple: el topic y la *key* |
| Rendimiento (*throughput*) | Decenas de miles de mensajes/s | Cientos de miles o millones por segundo por *cluster* |
| Operación | Ligero; ideal para Celery | Más pesado (JVM (*Java Virtual Machine*), discos); en empresa suele ser un servicio gestionado (*managed service*) |

**Regla práctica**: si el mensaje es una **orden** (*command*) para un *worker* ("procesa este ticket"), RabbitMQ (o la *queue* que traiga tu *framework*). Si es un **hecho** (*event*) que pueden querer varios, ahora o más tarde ("este movimiento ha cambiado"), Kafka.

---

## 3. El diseño

```text
                 transacción de PostgreSQL (BD gastos)
 ┌──────────────────────────────────────────────────────┐
 │ API/backoffice/importación                           │
 │   UPDATE finanzas_movimiento …                       │       Kafka
 │   INSERT eventos_eventopendiente (el outbox) ────────┼──┐   ┌──────────────────────┐
 └──────────────────────────────────────────────────────┘  │   │ gastos.movimientos   │
                                                            │   │ (3 particiones,      │
   relay: manage.py publicar_eventos  ◀── lee el outbox ───┘   │  compactado)         │
     publica en orden y marca "publicado" ─────────────────────▶ gastos.membresias    │
                                                                └─────────┬────────────┘
                                                                          │ grupo "estadisticas"
 servicio de estadísticas (FastAPI, BD estadisticas)                      ▼
   consumidor: aplica cada evento (idempotente) y confirma el offset ─ proyección
   API: GET /estadisticas/v1/hogares/{id}/… ◀── Caddy ◀── Angular (tarjeta del dashboard)
```

### Por qué un *outbox* y no "publicar en Kafka desde la *view*"

Lo intuitivo es esto, y está **mal**:

```python
movimiento.save()  # 1. PostgreSQL
productor.produce("gastos.movimientos", …)  # 2. Kafka
```

Son **dos sistemas** y no hay *transaction* que los abarque a los dos (*dual write*). Si el proceso muere entre 1 y 2, el cambio está guardado y el *event* no existe: el servicio de estadísticas no se entera **nunca**. Si se invierte el orden, publicas un *event* de un cambio que después puede fallar (una *constraint*, un *timeout*): el servicio cuenta un gasto que no existe. Y aunque no muera nada, si Kafka está caído la *request* del usuario falla o tarda 30 segundos por algo que no le importa.

El ***outbox pattern*** lo resuelve con la base de datos que ya tienes: el *event* se guarda en una tabla (`EventoPendiente`) **en la misma *transaction*** que el cambio. O se guardan los dos, o ninguno. Un proceso aparte, el ***relay***, lee esa tabla y publica en Kafka; si Kafka está caído, espera y reintenta, y la aplicación ni se entera. Es lo que se usa en empresas (a mano, como aquí, o con Debezium leyendo el WAL (*Write-Ahead Log*) de PostgreSQL, *Change Data Capture*: §10).

La garantía resultante es **al menos una vez** (*at-least-once delivery*): un *event* puede publicarse dos veces (si el *relay* muere entre "Kafka lo ha confirmado" y "marcar como publicado") pero nunca cero. Así que **el *consumer* tiene que ser *idempotent*** (§6).

### Los mensajes

Cada mensaje de `gastos.movimientos` lleva:

- ***Key***: el id del movimiento (`"42"`). Misma *key* → misma *partition* → orden garantizado, y la *compaction* se queda con la última versión de cada movimiento.
- **Valor** (*value*): el **estado completo** del movimiento (*event-carried state transfer*), en JSON, o `null` si se ha borrado. El *consumer* no tiene que preguntarle nada a Django.
- ***Headers***: `tipo` (`movimiento.creado`, `movimiento.actualizado`, `movimiento.eliminado`, `instantanea`), `version` (el id del *event* en el *outbox*: crece con cada cambio), `esquema` (`"1"`: el formato del mensaje, su *schema*) y `traceparent` (la *trace* del módulo 84).

```json
{"id": 42, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": "-12.50",
 "categoria_id": 3, "comercio_id": null, "origen": "manual", "revisado": true}
```

- **Lo justo, nada personal**: ni el concepto ni las notas. Un *event* que sale de Django se copia en Kafka y en otra base de datos; lo que no viaja no se puede filtrar (*leak*). Si un *consumer* futuro necesita el concepto, se decide entonces y con motivo.
- **Importes como texto**: `"-12.50"` y no `-12.5`. Un `float` de JSON pierde céntimos (módulo 06).
- **`version` y no la fecha**: el campo `actualizado` del *model* (`auto_now`) no cambia con un `update()` en bloque y dos cambios en el mismo milisegundo empatan. El id del *outbox* es único y creciente, y para un mismo movimiento respeta el orden de los cambios: el segundo cambio espera el *row lock* del primero y escribe su *event* después.

`gastos.membresias` hace lo mismo con *key* `"hogar:usuario"` y valor `{hogar_id, usuario_id, rol}`: es como el servicio sabe **quién puede ver qué** sin preguntar a Django.

---

## 4. Kafka en local

Un *compose* aparte, como el de *observability* del módulo 84: Kafka solo se levanta cuando lo necesitas.

```yaml
# compose.eventos.yaml — Kafka EN LOCAL (módulo 85)
#   docker compose -f compose.yaml -f compose.eventos.yaml up -d
# Django, el relay del outbox y el servicio de estadísticas corren en dev y se conectan a localhost:9092.
# Panel de Kafka: http://localhost:8090 (topics, particiones, mensajes y grupos de consumidores).
services:
  kafka:
    image: apache/kafka:4.3.2
    ports: ["127.0.0.1:9092:9092"] # solo desde este equipo, como todo lo de desarrollo
    environment:
      # Un solo nodo que es a la vez broker y controller (KRaft: Kafka ya no usa ZooKeeper)
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      # Dos puertas: INTERNA para los contenedores (kafka:19092) y EXTERNA para tu Mac (localhost:9092).
      # El broker devuelve a cada cliente la dirección "anunciada" de la puerta por la que entró.
      KAFKA_LISTENERS: INTERNA://:19092,EXTERNA://:9092,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:19092,EXTERNA://localhost:9092
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:PLAINTEXT,EXTERNA:PLAINTEXT,CONTROLLER:PLAINTEXT
      KAFKA_INTER_BROKER_LISTENER_NAME: INTERNA
      # Con un solo nodo, los topics internos no pueden tener 3 réplicas (el valor por defecto)
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0
      # Los topics los crea `manage.py crear_topics` con su configuración: nada de topics "por accidente"
      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
      KAFKA_LOG_DIRS: /var/lib/kafka/data
      KAFKA_HEAP_OPTS: -Xms512m -Xmx512m
    volumes: [kafkadata:/var/lib/kafka/data]
    healthcheck:
      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092 > /dev/null"]
      interval: 10s
      timeout: 10s
      retries: 12

  kafka-ui:
    image: kafbat/kafka-ui:v1.5.0
    ports: ["127.0.0.1:8090:8080"]
    environment:
      KAFKA_CLUSTERS_0_NAME: gastos
      KAFKA_CLUSTERS_0_BOOTSTRAPSERVERS: kafka:19092
    depends_on:
      kafka: { condition: service_healthy }

volumes:
  kafkadata:
```

```bash
docker compose -f compose.yaml -f compose.eventos.yaml up -d
# con Grafana también (módulo 84):
docker compose -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml up -d
```

- **Solo `127.0.0.1`** en el puerto publicado (`127.0.0.1:9092:9092`): el *broker* no se ve desde la red de tu casa. Ten en cuenta que `localhost` no siempre es `127.0.0.1`.

> ⚠️ **`localhost` puede ser IPv6.** En muchos Linux (los servidores de GitHub Actions, por ejemplo), `localhost` se resuelve primero como `::1`, la dirección IPv6, y después como `127.0.0.1`. Si el servicio solo escucha en `127.0.0.1`, el primer intento recibe `Connection refused` desde `[::1]:9092`. Parece que Kafka está caído, pero no: el cliente reintenta con la otra dirección, y si su plazo es corto (una consulta con `timeout=10` mientras espera entre reintentos), el test falla antes. Pasa igual con PostgreSQL, Redis o cualquier servicio publicado así. Hay tres salidas: conectar a `127.0.0.1` en lugar de `localhost` (con TLS, el certificado tiene que incluir esa IP; el de desarrollo del módulo 120 la incluye); publicar el puerto también en `[::1]`; o, en una máquina que solo hace eso, como el CI, hacer que `localhost` sea solo `127.0.0.1` en `/etc/hosts` (es lo que hace el CI desde el módulo 121). Y en los tests que esperan un error concreto, no mires solo el primero: puede ser el de `::1`.

- **Dos puertas (*listeners*)**. Un cliente se conecta a cualquier dirección del *broker* y este le contesta "habla conmigo en *esta* dirección" (la **anunciada**). Para tu Mac y para `dev` (por su reenvío), `localhost:9092`; para otro *container*, `kafka:19092`. Con una sola, o funciona por `localhost` o por la red de Docker, no por los dos.
- **`KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`**: con la creación automática, el primer *producer* que escribe en un nombre mal escrito crea un topic nuevo con 1 *partition* y *retention* de 7 días, y nadie se entera. Los topics los crea `manage.py crear_topics` con su configuración (§5).
- **Memoria**: la JVM con 512 MB fijos (`-Xms` = `-Xmx`, así no crece ni encoge). Kafka usa poca *heap*; lo que le da velocidad es la *cache* de disco del sistema operativo (*page cache*).
- **El panel** (*UI*: [kafbat/kafka-ui](https://github.com/kafbat/kafka-ui), sucesor del abandonado *provectus/kafka-ui*) en `http://localhost:8090`: topics, *partitions*, mensajes con sus *headers* y, lo más útil, cada *consumer group* con su **retraso** (*lag*) por *partition*.

Las herramientas de Kafka vienen en la *image*. Recién levantado, Kafka no tiene ni *topics* ni grupos (los crean `crear_topics`, §5, y el *consumer*, §6): vuelve a estos comandos al final del §6 ("Todo en marcha en local"); la salida de abajo es de entonces.

```bash
K="docker compose -f compose.yaml -f compose.eventos.yaml exec kafka /opt/kafka/bin"
$K/kafka-topics.sh --bootstrap-server localhost:9092 --describe --topic gastos.movimientos
$K/kafka-get-offsets.sh --bootstrap-server localhost:9092 --topic gastos.movimientos
$K/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic gastos.membresias \
  --from-beginning --formatter-property print.key=true --formatter-property print.headers=true
$K/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group estadisticas
```

```text
tipo:membresia.guardada,version:1,esquema:1	1:1	{"rol":"admin","hogar_id":1,"usuario_id":1}

GROUP        TOPIC              PARTITION  CURRENT-OFFSET  LOG-END-OFFSET  LAG
estadisticas gastos.membresias  0          1               1               0
estadisticas gastos.movimientos 0          660             660             0
estadisticas gastos.movimientos 1          670             670             0
estadisticas gastos.movimientos 2          691             691             0
```

`LAG` = mensajes que el grupo aún no ha procesado. Es **la** *metric* de un *consumer* de Kafka (ejercicio 2).

### El contenedor de desarrollo

Django, el *relay* y el servicio de estadísticas corren en `dev`. Tres cambios en `.devcontainer/` para ellos:

- **`9092:kafka:9092`** en `REENVIOS`: dentro de `dev`, `localhost:9092` llega a Kafka (y la dirección anunciada, `localhost:9092`, también).
- **El puerto `8100`** publicado: la API de estadísticas (§6) y su documentación, desde el navegador del Mac.
- **Un *volume* `venv-estadisticas`** encima de `estadisticas/.venv` y su `uv sync` en el `postCreateCommand`, como el de `backend/`.

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -10,17 +10,19 @@ services:
     ports:
       - "8000:8000" # Django (uvicorn)
       - "4200:4200" # Angular (ng serve)
+      - "8100:8100" # estadisticas (FastAPI, módulo 85)
     environment:
-      # puerto en localhost → servicio:puerto. Los de compose.observabilidad.yaml (collector, módulo 84) responden
-      # cuando los arrancas; mientras, la conexión se corta
+      # puerto en localhost → servicio:puerto. Los de compose.observabilidad.yaml (collector, módulo 84) y
+      # compose.eventos.yaml (kafka, módulo 85) responden cuando los arrancas; mientras, la conexión se corta
       REENVIOS: >-
         5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
-        1025:mailpit:1025 8025:mailpit:8025 4317:collector:4317 4318:collector:4318
+        1025:mailpit:1025 8025:mailpit:8025 4317:collector:4317 4318:collector:4318 9092:kafka:9092
     command: ["reenviar-puertos"] # los reenvíos y a esperar: uvicorn, ng serve… los lanzas tú en la terminal
     init: true
     volumes:
       - .:/workspace:cached # la raíz del repo (el directorio del proyecto de compose)
       - venv-backend:/workspace/backend/.venv # encima del .venv de tu Mac: cada uno el suyo
+      - venv-estadisticas:/workspace/estadisticas/.venv
       - node_modules:/workspace/frontend/node_modules
       - uvcache:/home/dev/.cache/uv
       - ${HOME}/cursos/labs:/home/dev/cursos/labs # los labs de los módulos: ~/cursos/labs, dentro y fuera
@@ -30,6 +32,7 @@ services:
 
 volumes:
   venv-backend:
+  venv-estadisticas:
   node_modules:
   uvcache:
   claude:
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -7,10 +7,10 @@
   "workspaceFolder": "/workspace",
   "shutdownAction": "stopCompose",
   "remoteUser": "dev",
-  // la primera vez (y cada vez que reconstruyes): las dependencias de backend y frontend, las que ya existan (al
-  // empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los volúmenes nacen de root: primero, que
-  // sean de dev
-  "postCreateCommand": "sudo chown dev:dev backend/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
+  // la primera vez (y cada vez que reconstruyes): las dependencias de backend, estadisticas y frontend, las que ya
+  // existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los volúmenes nacen de root:
+  // primero, que sean de dev
+  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
   "customizations": {
     "vscode": {
       "extensions": [
```

Tras cambiar `.devcontainer/`, en VS Code: **Dev Containers: Rebuild Container**. Al volver, `estadisticas/` ya existe (vacía, con el `.venv/` de su *volume*): el servicio se crea dentro, en el §6.

---

## 5. Django: el *outbox* y el *relay*

Una *app* nueva, `eventos`, y una *dependency*: [confluent-kafka](https://pypi.org/project/confluent-kafka/), el cliente oficial de Confluent. Envuelve **librdkafka**, el cliente de Kafka escrito en C que usan casi todos los lenguajes salvo Java: rápido, completo y con *wheels* para Mac y Linux (también ARM), sin compilar nada.

```bash
cd backend
uv add "confluent-kafka>=2.16"
uv run python manage.py startapp eventos
```

```python
# config/settings/base.py (extracto)
PROPIAS = [
    # …
    "backoffice",
    "eventos",  # módulo 85: outbox → Kafka
]

# ── Eventos: outbox → Kafka (módulo 85) ──
KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="localhost:9092")
# ¿Fallar si un evento se guarda fuera de transaction.atomic()? En dev y tests sí (dev.py, test.py);
# en producción se registra el error y se sigue: perder el evento es malo, tirar la petición, peor.
EVENTOS_EXIGIR_TRANSACCION = False
```

```python
# config/settings/dev.py y config/settings/test.py (añadir al final)
EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() falla
```

### El *model* y los topics

```python
# backend/eventos/models.py
from django.db import models
from django.db.models import Q


class EventoPendiente(models.Model):
    """Outbox (módulo 85): un mensaje para Kafka, guardado en la MISMA transacción que el cambio que cuenta.

    Si la transacción se deshace, el evento desaparece con ella; si se confirma, el relay
    (`manage.py publicar_eventos`) lo publica en Kafka tarde o temprano, aunque Kafka esté caído ahora.
    El id hace de número de versión: es creciente y el relay publica en ese orden.
    """

    topic = models.CharField(max_length=100)
    clave = models.CharField(max_length=100)  # misma clave → misma partición → mismo orden
    valor = models.JSONField(null=True)  # None = "tombstone": este objeto ya no existe
    tipo = models.CharField(max_length=50)  # movimiento.creado, movimiento.actualizado…
    traceparent = models.CharField(max_length=55, blank=True)  # la traza de quien hizo el cambio (módulo 84)
    creado = models.DateTimeField(auto_now_add=True)
    publicado = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "evento pendiente"
        verbose_name_plural = "eventos pendientes"
        indexes = [
            # El relay solo busca los no publicados: índice parcial, pequeño aunque la tabla crezca
            models.Index(fields=["id"], condition=Q(publicado__isnull=True), name="evento_sin_publicar"),
            models.Index(fields=["publicado"], condition=Q(publicado__isnull=False), name="evento_publicado"),
        ]

    def __str__(self):
        return f"{self.tipo} {self.clave} (#{self.pk})"
```

```python
# backend/eventos/topics.py
"""Los topics de Kafka de Gastos (módulo 85) y su configuración.

Los crea `manage.py crear_topics` (el broker tiene desactivada la creación automática): así cada topic
nace con sus particiones y su política, y no con los valores por defecto del primer productor que escriba.
"""

MOVIMIENTOS = "gastos.movimientos"
MEMBRESIAS = "gastos.membresias"

# Topics COMPACTADOS: Kafka guarda, para cada clave, al menos el ÚLTIMO mensaje (y borra los anteriores
# poco a poco). Con la clave = id del objeto, el topic es una copia del estado actual de todos los
# objetos: un consumidor nuevo lo lee desde el principio y reconstruye su base de datos entera.
# Un mensaje con valor nulo ("tombstone") dice "este objeto ya no existe"; se borra pasado delete.retention.ms.
COMPACTADO = {
    "cleanup.policy": "compact",
    "min.cleanable.dirty.ratio": "0.1",  # compacta cuando el 10 % del topic son versiones viejas
    "segment.ms": str(24 * 3600 * 1000),  # el segmento activo (el archivo en uso) no se compacta: se cierra cada día
    "delete.retention.ms": str(7 * 24 * 3600 * 1000),  # los tombstones viven 7 días: da tiempo a verlos
}

TOPICS = {
    # 3 particiones: hasta 3 consumidores del mismo grupo leyendo en paralelo. El orden se garantiza
    # DENTRO de una partición; como la clave es el id del movimiento, todas las versiones de un
    # movimiento van a la misma partición y se leen en el orden en que se publicaron.
    MOVIMIENTOS: {"particiones": 3, "config": COMPACTADO},
    MEMBRESIAS: {"particiones": 1, "config": COMPACTADO},
}

ESQUEMA = "1"  # versión del formato de los mensajes; viaja en la cabecera "esquema"
```

```bash
uv run python manage.py makemigrations eventos && uv run python manage.py migrate
```

- **El índice parcial** (*partial index*) `WHERE publicado IS NULL`: el *relay* pregunta cada medio segundo "¿qué falta por publicar?". Con millones de *events* ya publicados, el *index* solo contiene los pendientes (normalmente ninguno) y la *query* no se entera del tamaño de la tabla.
- ***Partitions***: 3 para movimientos (hasta 3 *consumers* en paralelo; ejercicio 5) y 1 para membresías (pocas y raras). Las *partitions* de un topic **se pueden aumentar pero no reducir**, y al aumentarlas cambia a qué *partition* va cada *key*: los mensajes nuevos de un movimiento podrían adelantar a los viejos. Se eligen al principio con margen.

### Escribir los *events*

`registro.py` es **el único sitio que escribe en el *outbox***, y nunca habla con Kafka. Sus funciones públicas son de tres tipos:

| Función | Quién la llama | Para qué |
|---|---|---|
| `movimiento_guardado`, `movimiento_borrado`, `membresia_guardada`, `membresia_borrada` | Los *receivers* de `receptores.py` (`post_save`/`post_delete`), justo debajo | Los cambios de uno en uno |
| `movimientos_cambiados(ids)` | El código que usa `bulk_create()` o `update()` (importar, recategorizar, el *seed*) y el *receiver* que borra una categoría | Los cambios en bloque, que no emiten *signals* ("Lo que los *signals* no ven") |
| `instantanea()` | El comando `publicar_estado` | El estado inicial, o reparar una *projection* |

Las de las dos primeras filas comprueban antes que hay una *transaction* abierta: `_exigir_transaccion()`, con la ayuda de `_en_transaccion()` y su `_from_testcase` (el porqué, en "La *transaction*, comprobada", más abajo). `instantanea()` abre la suya, un lote cada vez.

```python
# backend/eventos/registro.py
"""Escribir eventos en el outbox (módulo 85).

Todas las funciones escriben en la tabla EventoPendiente y NUNCA hablan con Kafka: así el evento se
guarda en la misma transacción que el cambio. Si el cambio se deshace, el evento también.

Los mensajes llevan el ESTADO COMPLETO del objeto (event-carried state transfer), no solo "algo ha
cambiado": el consumidor no tiene que volver a preguntar a Django, y el topic compactado puede
reconstruir cualquier proyección desde cero.
"""

import logging
from collections.abc import Iterable
from decimal import Decimal

from django.conf import settings
from django.db import transaction

from .models import EventoPendiente
from .topics import MEMBRESIAS, MOVIMIENTOS

logger = logging.getLogger(__name__)


class SinTransaccion(RuntimeError):
    """Se ha intentado guardar un evento fuera de transaction.atomic()."""


def _en_transaccion() -> bool:
    """¿Estamos dentro de un transaction.atomic() del CÓDIGO (no del que envuelve cada test)?

    En los tests de pytest-django cada test va dentro de una transacción, así que `in_atomic_block` siempre
    es True y no serviría para detectar una vista sin atomic(). Django marca esas transacciones de los tests
    con `_from_testcase`: si solo hay esas, el código de verdad no ha abierto ninguna.
    """
    conexion = transaction.get_connection()
    return any(not getattr(bloque, "_from_testcase", False) for bloque in conexion.atomic_blocks)


def _exigir_transaccion(tipo: str) -> None:
    if _en_transaccion():
        return
    # Sin atomic(), el cambio YA está confirmado (autocommit) cuando llega aquí: si el proceso muere antes
    # de guardar el evento, el cambio queda sin evento y la proyección no se entera nunca.
    if settings.EVENTOS_EXIGIR_TRANSACCION:  # en desarrollo y en los tests: que falle y se vea
        raise SinTransaccion(f"El evento {tipo} se guarda fuera de transaction.atomic()")
    logger.error("Evento %s guardado fuera de una transacción", tipo)  # en producción: avisar, no romper


def _traceparent() -> str:
    """La traza en curso (módulo 84), para que el consumidor cuelgue de la petición que hizo el cambio."""
    from opentelemetry import propagate

    cabeceras: dict[str, str] = {}
    propagate.inject(cabeceras)  # sin OpenTelemetry activo no escribe nada
    return cabeceras.get("traceparent", "")


def _evento(topic: str, clave: str, tipo: str, valor: dict | None, traceparent: str) -> EventoPendiente:
    return EventoPendiente(topic=topic, clave=clave, tipo=tipo, valor=valor, traceparent=traceparent)


# ── Movimientos ──
def datos_movimiento(m) -> dict:
    """Lo que viaja de un movimiento: lo justo para las estadísticas. Ni concepto ni notas (privacidad)."""
    return {
        "id": m.pk,
        "hogar_id": m.hogar_id,
        "cuenta_id": m.cuenta_id,
        "fecha": str(m.fecha),  # date o "2026-10-21"
        "importe": str(Decimal(m.importe)),  # como texto: un float perdería céntimos
        "categoria_id": m.categoria_id,
        "comercio_id": m.comercio_id,
        "origen": m.origen,
        "revisado": m.revisado,
    }


def movimiento_guardado(m, *, creado: bool) -> None:
    tipo = "movimiento.creado" if creado else "movimiento.actualizado"
    _exigir_transaccion(tipo)
    _evento(MOVIMIENTOS, str(m.pk), tipo, datos_movimiento(m), _traceparent()).save()


def movimiento_borrado(pk: int) -> None:
    _exigir_transaccion("movimiento.eliminado")
    _evento(MOVIMIENTOS, str(pk), "movimiento.eliminado", None, _traceparent()).save()


def movimientos_cambiados(ids: Iterable[int], *, tipo: str = "movimiento.actualizado") -> int:
    """Para los cambios EN BLOQUE (bulk_create, update(), delete() de un QuerySet), que no emiten señales.

    Lee el estado actual de esos ids: los que existen van con su estado; los que ya no, como tombstone.
    Llamarla DESPUÉS del cambio y dentro de la misma transacción.
    """
    from finanzas.models import Movimiento

    _exigir_transaccion(tipo)
    ids = set(ids)
    traza = _traceparent()
    existentes = {m.pk: m for m in Movimiento.objects.filter(pk__in=ids)}
    eventos = [
        _evento(MOVIMIENTOS, str(pk), tipo, datos_movimiento(existentes[pk]), traza)
        if pk in existentes
        else _evento(MOVIMIENTOS, str(pk), "movimiento.eliminado", None, traza)
        for pk in sorted(ids)
    ]
    EventoPendiente.objects.bulk_create(eventos, batch_size=1000)
    return len(eventos)


# ── Membresías: quién puede ver las estadísticas de qué hogar ──
def _clave_membresia(hogar_id: int, usuario_id: int) -> str:
    return f"{hogar_id}:{usuario_id}"


def membresia_guardada(mb) -> None:
    _exigir_transaccion("membresia.guardada")
    valor = {"hogar_id": mb.hogar_id, "usuario_id": mb.usuario_id, "rol": mb.rol}
    clave = _clave_membresia(mb.hogar_id, mb.usuario_id)
    _evento(MEMBRESIAS, clave, "membresia.guardada", valor, _traceparent()).save()


def membresia_borrada(hogar_id: int, usuario_id: int) -> None:
    _exigir_transaccion("membresia.eliminada")
    clave = _clave_membresia(hogar_id, usuario_id)
    _evento(MEMBRESIAS, clave, "membresia.eliminada", None, _traceparent()).save()


# ── Instantánea: publicar el estado actual entero ──
def instantanea(*, hogar_id: int | None = None, lote: int = 2000) -> int:
    """Un evento por cada movimiento y membresía que existe HOY (tipo "instantanea").

    Para la primera puesta en marcha (los datos de antes del módulo 85 no tienen eventos) y para reparar
    una proyección que se ha desviado. Repetirla es inofensivo: el consumidor se queda con la última versión.

    Cada lote, en su transacción y con sus filas BLOQUEADAS hasta que sus eventos están en el outbox. Sin el
    bloqueo, una lectura podía ver el estado viejo de un movimiento, otra petición cambiarlo (o borrarlo) y
    escribir su evento, y el de la instantánea, insertado después, llevar la versión más alta: el consumidor se
    quedaría con el estado viejo, o resucitaría lo borrado (una membresía borrada volvería a dar acceso).
    Con FOR UPDATE, el cambio concurrente espera y su evento nace después; lo que se borró antes, ya no se lee.
    """
    from finanzas.models import Movimiento
    from hogares.models import Membresia

    traza = _traceparent()
    n = 0
    for filas, evento in (
        (
            Membresia.objects,
            lambda mb: _evento(
                MEMBRESIAS,
                _clave_membresia(mb.hogar_id, mb.usuario_id),
                "instantanea",
                {"hogar_id": mb.hogar_id, "usuario_id": mb.usuario_id, "rol": mb.rol},
                traza,
            ),
        ),
        (Movimiento.objects, lambda m: _evento(MOVIMIENTOS, str(m.pk), "instantanea", datos_movimiento(m), traza)),
    ):
        if hogar_id is not None:
            filas = filas.filter(hogar_id=hogar_id)
        ultimo = 0
        while True:
            with transaction.atomic():  # un lote cada vez: no bloquea 100.000 movimientos durante toda la carga
                bloque = list(filas.filter(pk__gt=ultimo).order_by("pk").select_for_update(of=("self",))[:lote])
                if not bloque:
                    break
                EventoPendiente.objects.bulk_create([evento(x) for x in bloque])
            n += len(bloque)
            ultimo = bloque[-1].pk
    return n
```

```python
# backend/eventos/receptores.py
"""Cambios de uno en uno → outbox (módulo 85).

post_save y post_delete se ejecutan DENTRO de la operación que los dispara, así que el evento entra en la
misma transacción que el cambio… siempre que haya una transacción (ver registro._exigir_transaccion).
Los cambios en bloque no emiten señales: esos llaman a registro.movimientos_cambiados() a mano.
"""

from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

from finanzas.models import Categoria, Movimiento
from hogares.models import Membresia

from . import registro


@receiver(post_save, sender=Movimiento, dispatch_uid="eventos_movimiento_guardado")
def al_guardar_movimiento(sender, instance, created, raw=False, **kwargs):
    if raw:  # loaddata: no es un cambio de la aplicación
        return
    registro.movimiento_guardado(instance, creado=created)


@receiver(post_delete, sender=Movimiento, dispatch_uid="eventos_movimiento_borrado")
def al_borrar_movimiento(sender, instance, **kwargs):
    # También al borrar un hogar o una cuenta: el borrado en cascada emite post_delete por cada movimiento
    registro.movimiento_borrado(instance.pk)


@receiver(post_save, sender=Membresia, dispatch_uid="eventos_membresia_guardada")
def al_guardar_membresia(sender, instance, raw=False, **kwargs):
    if not raw:
        registro.membresia_guardada(instance)


@receiver(post_delete, sender=Membresia, dispatch_uid="eventos_membresia_borrada")
def al_borrar_membresia(sender, instance, **kwargs):
    registro.membresia_borrada(instance.hogar_id, instance.usuario_id)


# Borrar una categoría deja sus movimientos con categoria=NULL (on_delete=SET_NULL)… con un UPDATE en bloque
# que NO emite post_save. finanzas/signals.py ya lo resuelve para el dashboard y los presupuestos (módulo 76,
# con los meses afectados); aquí, al lado y con la misma técnica, para Kafka: sin esto, las estadísticas
# seguirían contando esos gastos en una categoría que ya no existe. pre_delete apunta qué movimientos tenía
# (después del UPDATE ya no se pueden encontrar) y post_delete, con el UPDATE hecho, publica su nuevo estado.
# Las subcategorías (CASCADE) pasan por aquí también.
@receiver(pre_delete, sender=Categoria, dispatch_uid="eventos_categoria_va_a_borrarse")
def antes_de_borrar_categoria(sender, instance, **kwargs):
    instance._movimientos_afectados = list(instance.movimientos.values_list("pk", flat=True))


@receiver(post_delete, sender=Categoria, dispatch_uid="eventos_categoria_borrada")
def al_borrar_categoria(sender, instance, **kwargs):
    if ids := getattr(instance, "_movimientos_afectados", None):
        registro.movimientos_cambiados(ids)
```

```python
# backend/eventos/apps.py
from django.apps import AppConfig


class EventosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "eventos"
    verbose_name = "Eventos (Kafka)"

    def ready(self):
        from . import receptores  # noqa: F401  (registra los receptores de señales)
```

#### Lo que los *signals* no ven

`post_save` y `post_delete` cubren los cambios de uno en uno: la API, el *backoffice*, los tickets. Pero **no todo cambio de un movimiento pasa por ellos**:

| Operación | ¿Emite *signals*? | En *Gastos* | Qué se ha hecho |
|---|---|---|---|
| `save()`, `create()` | `post_save` | API, tickets, *backoffice* | El *receiver* |
| `delete()` de un objeto o de un `QuerySet` | `post_delete` por cada objeto (si hay *receivers*, Django los carga uno a uno para poder avisar) | Borrar, deshacer una importación (75) | El *receiver* |
| `bulk_create()` | **No** | Importar extractos (75), el *seed* | `movimientos_cambiados(ids, tipo="movimiento.creado")` |
| `QuerySet.update()` | **No** | Recategorizar en bloque (73 y 79) | `movimientos_cambiados(ids)` después del `update()` |
| `on_delete=SET_NULL` al borrar una categoría | **No** (es un `UPDATE` en bloque) | Borrar una categoría | `pre_delete` apunta los ids; `post_delete` publica |
| `on_delete=SET_NULL` al borrar un comercio | **No** (lo mismo: `Movimiento.comercio` también es `SET_NULL`, y `comercio_id` viaja en el mensaje) | Ninguno: la aplicación no borra comercios (solo el *admin* o el *shell*) | Nada todavía. Si un día se puede, necesita el mismo par `pre_delete`/`post_delete` |

`bulk_create()` y `update()` ya tenían un aviso manual por el mismo motivo: el *signal* `movimientos_cambiados` de `finanzas.signals`, para la *cache* del módulo 77. Ahí al lado se añade la función del mismo nombre de `eventos.registro`, que escribe el *event*:

```python
# importaciones/services.py — importar_lote(), ya dentro de @transaction.atomic
from eventos import registro as eventos
# …
    for fila, mov in zip(nuevas, movimientos, strict=True):
        fila.movimiento = mov
    # bulk_create no emite post_save: los eventos de Kafka se escriben a mano, en la misma transacción (85)
    eventos.movimientos_cambiados([m.pk for m in movimientos], tipo="movimiento.creado")
```

```python
# finanzas/api/views.py — MovimientoViewSet.recategorizar()
        with transaction.atomic():
            seleccion = self.get_queryset().filter(pk__in=datos.validated_data["ids"])
            meses = set(seleccion.dates("fecha", "month"))
            antes = {m.pk: model_to_dict(m) for m in seleccion}
            # update() no pasa por save(): la versión se sube aquí (un If-Match de antes ya no vale)
            n = seleccion.update(categoria=datos.validated_data["categoria"], revisado=True, version=F("version") + 1)
            eventos.movimientos_cambiados(antes)  # update() tampoco emite post_save: los eventos, a mano (módulo 85)
```

```python
# backoffice/api/views.py — MovimientoSoporteViewSet.recategorizar(), igual
            n = del_hogar.update(categoria=categoria, revisado=True, version=F("version") + 1)  # If-Match
            eventos.movimientos_cambiados(antes)  # update() no emite post_save: eventos a mano (módulo 85)
```

`antes` es un diccionario `{id: estado anterior}`; al recorrerlo, `movimientos_cambiados()` recibe sus ids.

```python
# finanzas/management/commands/seed.py
        with transaction.atomic():  # bulk_create no emite post_save: los eventos de Kafka, a mano (módulo 85)
            creados = Movimiento.objects.bulk_create(nuevos, batch_size=1000)
            eventos.movimientos_cambiados([m.pk for m in creados], tipo="movimiento.creado")
```

> 🔎 **Borrar una categoría tampoco emite `post_save`.** `on_delete=SET_NULL` lo hace el `Collector` de Django con un `UPDATE` en bloque: si borras "Súper" por la API, sus movimientos quedan con `categoria=NULL` en Django y, sin un aviso explícito, el servicio de estadísticas los seguiría contando en "Súper" para siempre. Por eso `pre_delete` apunta los ids y `post_delete` publica (lo comprueba `test_borrar_una_categoria_publica_sus_movimientos_sin_categoria`), la misma técnica con la que `finanzas/signals.py` avisa al *dashboard* y a los presupuestos desde el módulo 76; aquí, al lado, para Kafka. La pista para encontrar estos huecos: **busca cada `update(`, `bulk_create(`, `bulk_update(` y `on_delete=SET_NULL`/`SET_DEFAULT`** de los *models* que publican *events*.

#### La *transaction*, comprobada

Un *event* solo vale si se guarda en la **misma *transaction*** que el cambio. Los *signals* se ejecutan dentro de `save()`, así que el *event* entra en la *transaction*… **si hay una**. Sin `transaction.atomic()`, Django funciona en *autocommit*: el `UPDATE` se confirma solo y el `INSERT` del *event* es otra *transaction*. Si el proceso muere entre los dos, el cambio queda sin *event*.

`_exigir_transaccion()` lo comprueba en cada *event*. En los tests y en desarrollo, **falla**; en producción, registra el error y sigue (perder un *event* es malo; tirar la *request* del usuario, peor).

> 🔎 **Las *views* que escriben ya lo hacen dentro de una *transaction*.** `perform_create`, `perform_update` y `perform_destroy` del `MovimientoViewSet` (módulo 73) llevan `@transaction.atomic`: el movimiento y su auditoría se guardan juntos y, desde este módulo, también su *event* del *outbox*. Con la comprobación activa, cualquier escritura que se saltara ese `atomic()` haría fallar los tests con `SinTransaccion: El evento movimiento.creado se guarda fuera de transaction.atomic()`. Son estos tres *decorators*:
>
> ```python
> # finanzas/api/views.py — MovimientoViewSet (módulo 73)
>     @transaction.atomic  # el movimiento y su registro de auditoría, o los dos o ninguno
>     def perform_create(self, serializer): …
>
>     @transaction.atomic
>     def perform_update(self, serializer): …
>
>     @transaction.atomic
>     def perform_destroy(self, instance): …
> ```
>
> ¿Y `ATOMIC_REQUESTS = True`, que mete cada *request* en una *transaction*? Funciona, pero la *transaction* dura toda la *request*: con una subida de 10 MB a R2 dentro (módulo 74), son segundos con *locks* abiertos. Mejor *transactions* cortas donde se escribe.

En los tests hay un detalle: pytest-django mete cada test en una *transaction*, así que `connection.in_atomic_block` siempre es `True` y no serviría para detectar nada. Django marca esas *transactions* con `_from_testcase`, y `_en_transaccion()` las descarta. `atomic_blocks` y `_from_testcase` son **API privada** de Django (funcionan en la 6.1, no están documentados): si una versión los renombra, `_en_transaccion()` devolvería `True` siempre y la comprobación dejaría de detectar nada sin que nadie se entere. Lo que lo vigila es `test_guardar_fuera_de_una_transaccion_falla_en_desarrollo`: con el atributo renombrado, ese test deja de ver la excepción y falla. Y los datos de prueba también se crean dentro de `atomic()`, con una *factory* base:

```python
# backend/conftest.py
from django.db import transaction


class FactoriaAtomica(DjangoModelFactory):
    """Crea los datos de prueba dentro de atomic(), como el código de la aplicación (módulo 85).

    Guardar un movimiento o una membresía escribe un evento en el outbox, y fuera de una transacción eso
    falla a propósito en los tests (EVENTOS_EXIGIR_TRANSACCION). Los datos de prueba no son la excepción.
    """

    class Meta:
        abstract = True

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        with transaction.atomic():
            return super()._create(model_class, *args, **kwargs)


class HogarFactory(FactoriaAtomica): …
class MembresiaFactory(FactoriaAtomica): …
class CuentaFactory(FactoriaAtomica): …
class CategoriaFactory(FactoriaAtomica): …
class MovimientoFactory(FactoriaAtomica): …
```

### Crear los topics

```python
# backend/eventos/kafka.py
"""Clientes de Kafka (confluent-kafka, que envuelve librdkafka, el cliente en C de referencia)."""

from django.conf import settings


def config_base() -> dict:
    return {
        "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
        "client.id": "gastos-django",
    }


def productor():
    from confluent_kafka import Producer

    return Producer(
        {
            **config_base(),
            # Idempotente: si un envío se reintenta (se cortó la red tras llegar al broker), el broker
            # descarta la copia. Sin duplicados por reintentos y con el orden de la partición intacto.
            # Implica acks=all: el broker confirma cuando el mensaje está en todas las réplicas en sincronía.
            "enable.idempotence": True,
            "acks": "all",
            "linger.ms": 20,  # espera hasta 20 ms para juntar mensajes en un lote (menos peticiones)
            "compression.type": "zstd",
            "delivery.timeout.ms": 30_000,  # si en 30 s no se ha podido entregar, el envío falla
        }
    )


def admin():
    from confluent_kafka.admin import AdminClient

    return AdminClient(config_base())
```

```python
# backend/eventos/management/commands/crear_topics.py
"""Crea los topics de Gastos con su configuración (módulo 85). Se puede repetir: los que existen no se tocan."""

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import NewTopic
from django.core.management.base import BaseCommand, CommandError

from eventos.kafka import admin
from eventos.topics import TOPICS


class Command(BaseCommand):
    help = "Crea los topics de Kafka de Gastos si no existen (idempotente)."

    def add_arguments(self, parser):
        parser.add_argument("--replicas", type=int, default=1, help="Factor de replicación (1 con un solo broker)")

    def handle(self, *args, replicas, **opciones):
        cliente = admin()
        nuevos = [
            NewTopic(nombre, num_partitions=t["particiones"], replication_factor=replicas, config=t["config"])
            for nombre, t in TOPICS.items()
        ]
        for nombre, futuro in cliente.create_topics(nuevos, request_timeout=15).items():
            try:
                futuro.result()
                self.stdout.write(self.style.SUCCESS(f"Creado {nombre}"))
            except KafkaException as e:
                if e.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                    raise CommandError(f"{nombre}: {e}") from e
                self._comprobar(cliente, nombre)

    def _comprobar(self, cliente, nombre: str) -> None:
        """Ya existía: avisa si tiene otras particiones (no se cambian solas, ver el módulo 85)."""
        info = cliente.list_topics(nombre, timeout=10).topics[nombre]
        esperadas = TOPICS[nombre]["particiones"]
        if len(info.partitions) != esperadas:
            self.stdout.write(
                self.style.WARNING(
                    f"{nombre} ya existe con {len(info.partitions)} particiones (se esperaban {esperadas})"
                )
            )
        else:
            self.stdout.write(f"{nombre} ya existe")
```

```bash
uv run python manage.py crear_topics
# Creado gastos.movimientos
# Creado gastos.membresias
uv run python manage.py crear_topics     # repetirlo no hace nada
# gastos.movimientos ya existe
```

### El *relay*

```python
# backend/eventos/relay.py
"""El relay del outbox (módulo 85): lee los eventos pendientes de PostgreSQL y los publica en Kafka.

Garantía: AL MENOS UNA VEZ. Un evento se marca como publicado solo después de que Kafka lo confirme; si
el proceso muere entre la confirmación y el UPDATE, al volver lo publica otra vez. Los consumidores tienen
que ser idempotentes (el servicio de estadísticas lo es: se queda con la versión más alta de cada objeto).
"""

import json
import logging

from django.db import transaction
from django.utils import timezone
from opentelemetry import context, metrics, propagate, trace
from opentelemetry.instrumentation.utils import suppress_instrumentation
from opentelemetry.trace import SpanKind

from .models import EventoPendiente
from .topics import ESQUEMA

logger = logging.getLogger(__name__)
tracer = trace.get_tracer("gastos.eventos")
medidor = metrics.get_meter("gastos.eventos")
publicados = medidor.create_counter(
    "gastos.eventos.publicados", unit="{evento}", description="Eventos publicados en Kafka"
)
retraso = medidor.create_histogram(
    "gastos.eventos.retraso",
    unit="s",
    description="Tiempo desde que se guarda el evento hasta que Kafka lo confirma",
    explicit_bucket_boundaries_advisory=[0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300],
)


class ErrorDePublicacion(Exception):
    """Kafka no ha confirmado todo el lote: no se marca nada y se reintentará."""


def _cabeceras(ev: EventoPendiente) -> list[tuple[str, str]]:
    cabeceras = {"tipo": ev.tipo, "version": str(ev.pk), "esquema": ESQUEMA}
    propagate.inject(cabeceras)  # traceparent del span de publicación en curso (ver publicar_lote)
    return list(cabeceras.items())


def publicar_lote(productor, *, tamano: int = 500, timeout: float = 30) -> int:
    """Publica hasta `tamano` eventos pendientes, en orden de id. Devuelve cuántos ha publicado."""
    # Sin trazas para las consultas del relay: el sondeo se repite cada 0,5 s y cada consulta sería una traza nueva
    # en Tempo (172.800 al día, que llenarían la búsqueda y esconderían las de las peticiones). Lo que importa
    # del relay son los spans "publish", que crea él mismo (suppress_instrumentation no los afecta) y que cuelgan
    # de la petición que hizo el cambio.
    with suppress_instrumentation(), transaction.atomic():
        # SKIP LOCKED: si por error arrancan dos relays, no se esperan el uno al otro… pero ver el módulo 85:
        # con dos relays el orden entre lotes ya no está garantizado. Uno solo.
        lote = list(
            EventoPendiente.objects.select_for_update(skip_locked=True)
            .filter(publicado__isnull=True)
            .order_by("id")[:tamano]
        )
        if not lote:
            return 0

        errores: list = []

        def confirmado(error, mensaje):  # librdkafka la llama desde poll()/flush() con el resultado de cada envío
            if error is not None:
                errores.append(error)

        for ev in lote:
            # La traza de quien hizo el cambio (guardada en el outbox) es la madre de este span: en Grafana,
            # petición → publicación (segundos después) → procesamiento en el otro servicio, todo en una traza.
            madre = propagate.extract({"traceparent": ev.traceparent}) if ev.traceparent else context.Context()
            with tracer.start_as_current_span(
                f"publish {ev.topic}",
                context=madre,
                kind=SpanKind.PRODUCER,
                attributes={
                    "messaging.system": "kafka",
                    "messaging.operation.type": "publish",
                    "messaging.destination.name": ev.topic,
                    "messaging.kafka.message.key": ev.clave,
                    "gastos.evento.tipo": ev.tipo,
                },
            ):
                valor = None if ev.valor is None else json.dumps(ev.valor, separators=(",", ":")).encode()
                productor.produce(
                    ev.topic, key=ev.clave.encode(), value=valor, headers=_cabeceras(ev), on_delivery=confirmado
                )
            productor.poll(0)  # atiende confirmaciones ya llegadas sin bloquear

        sin_confirmar = productor.flush(timeout)  # espera a que Kafka confirme TODO el lote
        if sin_confirmar or errores:
            raise ErrorDePublicacion(f"{sin_confirmar} sin confirmar, {len(errores)} errores: {errores[:3]}")

        ahora = timezone.now()
        EventoPendiente.objects.filter(pk__in=[ev.pk for ev in lote]).update(publicado=ahora)

    for ev in lote:
        retraso.record((ahora - ev.creado).total_seconds(), {"topic": ev.topic})
    publicados.add(len(lote))
    return len(lote)
```

```python
# backend/eventos/management/commands/publicar_eventos.py
"""El relay del outbox como proceso (módulo 85): `manage.py publicar_eventos`. UNO por despliegue."""

import logging
import signal
import threading

from confluent_kafka import KafkaException
from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections
from opentelemetry.instrumentation.utils import suppress_instrumentation

from eventos import relay
from eventos.kafka import productor

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Publica en Kafka los eventos del outbox. Corre hasta recibir SIGTERM (docker stop)."

    def add_arguments(self, parser):
        parser.add_argument("--intervalo", type=float, default=0.5, help="Segundos de espera si no hay nada")
        parser.add_argument("--lote", type=int, default=500)
        parser.add_argument("--una-vez", action="store_true", help="Publica lo pendiente y termina")

    def handle(self, *args, intervalo, lote, una_vez, **opciones):
        parar = threading.Event()
        for senal in (signal.SIGTERM, signal.SIGINT):  # docker stop manda SIGTERM: terminar el lote y salir
            signal.signal(senal, lambda *_: parar.set())

        kafka = productor()
        espera_por_error = 1.0
        total = 0
        while not parar.is_set():
            with suppress_instrumentation():  # su "SELECT 1" (CONN_HEALTH_CHECKS), cada 0,5 s, tampoco a Tempo
                close_old_connections()  # proceso de larga vida: si PostgreSQL se reinició, reconecta
            try:
                n = relay.publicar_lote(kafka, tamano=lote)
            except (relay.ErrorDePublicacion, KafkaException, DatabaseError) as e:
                # Kafka o PostgreSQL caídos: nada se ha marcado. Esperar cada vez más (máximo 30 s) y reintentar
                logger.warning("No se pudo publicar el lote (%s); reintento en %.0f s", e, espera_por_error)
                parar.wait(espera_por_error)
                espera_por_error = min(espera_por_error * 2, 30)
                continue
            espera_por_error = 1.0
            total += n
            if n:
                logger.info("Publicados %s eventos", n)
            if una_vez and n < lote:
                break
            if n < lote:  # lote incompleto: no queda nada; si estaba lleno, seguir sin esperar
                parar.wait(intervalo)

        kafka.flush(10)
        self.stdout.write(f"Relay detenido ({total} eventos publicados)")
```

- **Un solo *relay***. Con dos, `SKIP LOCKED` evita que se bloqueen, pero cada uno coge un *batch* distinto: el *relay* A se lleva los *events* 1-500 y el B, los 501-1000. Si B confirma antes, Kafka recibe el *event* 600 del movimiento 7 antes que el 400: el orden de la *partition* ya no es el de los cambios. Si el 600 es un cambio normal, no pasa nada: el *consumer* ignora el 400 porque su versión es más baja. Si el 600 es un *tombstone*, sí: el *consumer* borra la fila y, con ella, su versión; cuando llega el 400 no hay fila con la que comparar, entra por el `INSERT` y **el movimiento borrado reaparece**. Con un solo *relay* no ocurre (el módulo 89 lo cierra del todo guardando la versión de cada borrado, `versiones_borradas`). En `compose.prod.yaml` es un servicio sin *replicas*.
- **La *transaction* abierta mientras se publica**: el `SELECT … FOR UPDATE` bloquea (*row lock*) las filas del *batch* hasta que Kafka confirma (como mucho 30 s, `delivery.timeout.ms`). Son filas del *outbox*, que solo toca el *relay*: no bloquea a nadie.
- **`close_old_connections()`**: un comando que corre días no pasa por el ciclo *request*/*response*, que es quien cierra las conexiones viejas. Sin esto, tras un reinicio de PostgreSQL el *relay* fallaría para siempre con "connection already closed".
- **SIGTERM**: `docker stop` avisa y espera 10 s (40 s en `compose.prod.yaml`, `stop_grace_period`). El *relay* termina el *batch* en curso y sale (*graceful shutdown*); lo que no ha marcado como publicado sale con el siguiente arranque.

```bash
uv run python manage.py publicar_eventos              # en otra terminal, como el worker de Celery
uv run python manage.py publicar_eventos --una-vez    # publica lo pendiente y termina
```

> 🔎 **Medido**: con el *seed* (2.018 movimientos y una membresía), `publicar_eventos --una-vez` publicó los 2.019 *events* en ~2 s, en *batches* de 500, repartidos 660 / 667 / 691 entre las tres *partitions*.

> 🔎 **El sondeo del *relay* no deja *traces*.** Con la telemetría del módulo 84 activa y sin más, aparecería en Grafana una *trace* `SELECT` de `gastos-relay` cada medio segundo: el sondeo (*polling*) del *outbox* (y el `SELECT 1` de `CONN_HEALTH_CHECKS` en `close_old_connections()`), aunque no haya nada que publicar. Son 172.800 *traces* al día sin información, que pagas en almacenamiento y que tapan las que importan. Por eso `suppress_instrumentation()` apaga la *auto-instrumentation* (psycopg, en este caso) dentro de su bloque; los *spans* que crea el propio *relay* para cada *event* publicado sí se guardan, porque se crean a mano con el `traceparent` del *event*. El test `test_el_sondeo_no_deja_trazas` lo vigila. Las que quedan son las *queries* de las *metrics* del sistema (`tickets/metricas.py` del 84 y las del *outbox* de aquí): una por minuto, y solo en Beat (`METRICAS_GLOBALES`, módulo 84).

### El estado inicial: `publicar_estado`

Los movimientos que ya existían antes de este módulo **no tienen *events***: nadie los creó después de instalar el *outbox*. `publicar_estado` escribe uno por cada movimiento y membresía actual (tipo `instantanea`), y el *relay* los publica:

```python
# backend/eventos/management/commands/publicar_estado.py
"""Publica el estado ACTUAL de todos los movimientos y membresías (módulo 85).

Para la primera vez que se despliega el módulo 85 (los datos anteriores no tienen eventos) y para reparar
una proyección desviada. Repetirlo es inofensivo: los consumidores se quedan con la versión más reciente.
"""

from django.core.management.base import BaseCommand

from eventos import registro


class Command(BaseCommand):
    help = "Escribe en el outbox un evento 'instantanea' por cada movimiento y membresía actual."

    def add_arguments(self, parser):
        parser.add_argument("--hogar", type=int, help="Solo este hogar")

    def handle(self, *args, hogar, **opciones):
        n = registro.instantanea(hogar_id=hogar)  # cada lote, en su transacción (y con sus filas bloqueadas)
        self.stdout.write(self.style.SUCCESS(f"{n} eventos al outbox; el relay los publicará"))
```

```bash
uv run python manage.py publicar_estado      # una vez, al instalar el módulo 85 (también en producción, §9)
```

Repetirlo es inofensivo (*idempotent*): los *events* nuevos tienen versiones más altas y el *consumer* se queda con la última. Por eso sirve también para **reparar** una *projection* que se ha desviado.

> ⚠️ **Con tráfico, leer no basta: hay que bloquear.** El argumento del §3 ("el segundo cambio espera el *row lock* del primero") vale para `save()` y `update()`, que bloquean la fila, no para una lectura. Si la instantánea leyera sin bloquear, esta secuencia sería posible: lee el movimiento 7 (estado S0) → otra petición lo cambia a S1, escribe su *event* (id 100) y confirma → la instantánea inserta el suyo, con S0, y recibe el id 150. El *consumer* aplica 100 y después 150, y se queda con S0. Con un borrado es peor: el *tombstone* (100) y luego el objeto "vivo" (150) **resucitan** el movimiento o, si es una membresía, el acceso de alguien a quien ya expulsaron. Por eso cada lote se lee con `select_for_update()` y escribe sus *events* antes de soltar el bloqueo: el cambio concurrente espera, y su *event* nace después, con una versión mayor. Y un lote por transacción (paginando por `pk`, no con `iterator()`), para no tener bloqueada media base de datos mientras se recorre.

### Limpiar el *outbox*

```python
# backend/eventos/tasks.py
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import EventoPendiente


@shared_task(ignore_result=True)
def limpiar_eventos_publicados(dias: int = 7) -> int:
    """El outbox no es el histórico (eso es Kafka): los ya publicados se borran pasados unos días.

    Los NO publicados nunca se borran: si se acumulan, el relay está parado y hay que verlo (módulo 85).
    """
    borrados, _ = EventoPendiente.objects.filter(publicado__lt=timezone.now() - timedelta(days=dias)).delete()
    return borrados
```

```python
# config/settings/base.py — CELERY_BEAT_SCHEDULE
    "limpiar-eventos-publicados": {  # módulo 85
        "task": "eventos.tasks.limpiar_eventos_publicados",
        "schedule": crontab(minute=45, hour=3),
    },
```

### Tests

```python
# backend/eventos/tests/test_outbox.py
"""El outbox (módulo 85): cada cambio de un movimiento o una membresía deja su evento, en la misma transacción."""

from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from conftest import CategoriaFactory, CuentaFactory, MembresiaFactory, MovimientoFactory
from eventos import registro
from eventos.models import EventoPendiente
from eventos.topics import MEMBRESIAS, MOVIMIENTOS
from finanzas.models import Movimiento
from hogares.models import Membresia
from hogares.services import crear_hogar

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    super_ = CategoriaFactory(hogar=hogar, nombre="Súper")
    EventoPendiente.objects.all().delete()  # solo los eventos de cada test
    return hogar, roles, cuenta, super_


def eventos(topic=MOVIMIENTOS):
    return list(EventoPendiente.objects.filter(topic=topic).order_by("id"))


def url(hogar):
    return f"/api/v1/hogares/{hogar.pk}/movimientos/"


def test_crear_por_api_deja_el_estado_completo_sin_datos_personales(cliente, escenario):
    hogar, roles, cuenta, super_ = escenario
    r = cliente(roles["miembro"]).post(
        url(hogar),
        {
            "fecha": "2026-10-01",
            "importe": "-12.50",
            "concepto": "Farmacia Pérez",
            "cuenta": cuenta.pk,
            "categoria": super_.pk,
        },
    )
    assert r.status_code == 201
    [ev] = eventos()
    assert (ev.tipo, ev.clave) == ("movimiento.creado", str(r.data["id"]))
    assert ev.valor == {
        "id": r.data["id"],
        "hogar_id": hogar.pk,
        "cuenta_id": cuenta.pk,
        "fecha": "2026-10-01",
        "importe": "-12.50",
        "categoria_id": super_.pk,
        "comercio_id": None,
        "origen": "manual",
        "revisado": True,
    }
    assert "Farmacia" not in str(ev.valor)  # ni el concepto ni las notas salen de Django
    assert ev.publicado is None  # el relay aún no lo ha publicado


def test_actualizar_y_borrar(cliente, escenario):
    hogar, roles, cuenta, _ = escenario
    m = MovimientoFactory(cuenta=cuenta, importe=Decimal("-10"))
    c = cliente(roles["admin"])
    assert (
        c.patch(f"{url(hogar)}{m.pk}/", {"importe": "-11.00"}, headers={"If-Match": f'"{m.version}"'}).status_code
        == 200
    )
    assert c.delete(f"{url(hogar)}{m.pk}/").status_code == 204
    creado, actualizado, borrado = eventos()
    assert [creado.tipo, actualizado.tipo, borrado.tipo] == [
        "movimiento.creado",
        "movimiento.actualizado",
        "movimiento.eliminado",
    ]
    assert actualizado.valor["importe"] == "-11.00"
    assert borrado.valor is None  # tombstone: con la misma clave, "este movimiento ya no existe"
    assert {creado.clave, actualizado.clave, borrado.clave} == {str(m.pk)}  # misma clave → misma partición
    assert creado.pk < actualizado.pk < borrado.pk  # el id es la versión: crece con cada cambio


def test_si_la_transaccion_falla_no_queda_evento(escenario):
    _, _, cuenta, _ = escenario
    with pytest.raises(RuntimeError), transaction.atomic():
        MovimientoFactory(cuenta=cuenta)
        raise RuntimeError("algo falla después de guardar")
    assert not Movimiento.objects.exists()
    assert eventos() == []  # ni movimiento ni evento: todo o nada


def test_guardar_fuera_de_una_transaccion_falla_en_desarrollo(escenario):
    _, _, cuenta, _ = escenario
    m = MovimientoFactory(cuenta=cuenta)
    m.concepto = "sin atomic"
    with pytest.raises(registro.SinTransaccion):
        m.save()  # en autocommit, el cambio ya estaría guardado y el evento podría perderse


def test_en_produccion_solo_avisa(escenario, settings, caplog):
    _, _, cuenta, _ = escenario
    settings.EVENTOS_EXIGIR_TRANSACCION = False
    m = MovimientoFactory(cuenta=cuenta)
    m.save()
    assert "fuera de una transacción" in caplog.text
    assert eventos()[-1].tipo == "movimiento.actualizado"  # el evento se guarda igual


def test_recategorizar_en_bloque_tambien_publica(cliente, escenario):
    hogar, roles, cuenta, super_ = escenario
    ids = [MovimientoFactory(cuenta=cuenta).pk for _ in range(3)]
    EventoPendiente.objects.all().delete()
    r = cliente(roles["miembro"]).post(f"{url(hogar)}recategorizar/", {"ids": ids, "categoria": super_.pk})
    assert r.status_code == 200
    evs = eventos()
    assert sorted(int(e.clave) for e in evs) == sorted(ids)  # update() no emite post_save: se escriben a mano
    assert {e.valor["categoria_id"] for e in evs} == {super_.pk}


def test_borrar_una_categoria_publica_sus_movimientos_sin_categoria(cliente, escenario):
    hogar, roles, cuenta, super_ = escenario
    m = MovimientoFactory(cuenta=cuenta, categoria=super_)
    EventoPendiente.objects.all().delete()
    assert cliente(roles["admin"]).delete(f"/api/v1/hogares/{hogar.pk}/categorias/{super_.pk}/").status_code == 204
    [ev] = eventos()
    assert ev.clave == str(m.pk) and ev.valor["categoria_id"] is None  # SET_NULL no emite post_save


def test_borrar_en_bloque_deja_un_tombstone_por_movimiento(escenario):
    _, _, cuenta, _ = escenario
    ids = {str(MovimientoFactory(cuenta=cuenta).pk) for _ in range(2)}
    with transaction.atomic():
        # delete() de un QuerySet SÍ emite post_delete por cada objeto (a diferencia de update()), porque hay
        # receptores conectados: Django carga los objetos para poder avisar (deshacer una importación, módulo 75)
        Movimiento.objects.filter(cuenta=cuenta).delete()
    assert {e.clave for e in eventos() if e.valor is None} == ids


def test_membresias(db):
    from conftest import UsuarioFactory

    ana, luis = UsuarioFactory(), UsuarioFactory()
    hogar = crear_hogar(usuario=ana, nombre="Casa")
    with transaction.atomic():
        mb = Membresia.objects.create(hogar=hogar, usuario=luis, rol=Membresia.Rol.LECTOR)
    with transaction.atomic():
        mb.delete()
    evs = eventos(MEMBRESIAS)
    assert [(e.clave, e.valor) for e in evs] == [
        (f"{hogar.pk}:{ana.pk}", {"hogar_id": hogar.pk, "usuario_id": ana.pk, "rol": "admin"}),
        (f"{hogar.pk}:{luis.pk}", {"hogar_id": hogar.pk, "usuario_id": luis.pk, "rol": "lector"}),
        (f"{hogar.pk}:{luis.pk}", None),
    ]


def test_instantanea(escenario):
    hogar, _, cuenta, _ = escenario
    for _ in range(5):
        MovimientoFactory(cuenta=cuenta)
    MembresiaFactory()  # de otro hogar: no entra
    EventoPendiente.objects.all().delete()
    with transaction.atomic():
        n = registro.instantanea(hogar_id=hogar.pk, lote=2)  # lote pequeño: prueba el corte por lotes
    assert n == 5 + 3  # 5 movimientos + 3 membresías del hogar (admin, miembro y lector)
    assert {e.tipo for e in EventoPendiente.objects.all()} == {"instantanea"}


def test_la_instantanea_bloquea_cada_lote_hasta_escribir_sus_eventos(escenario):
    # Sin el FOR UPDATE, un cambio entre la lectura y el INSERT dejaría el evento viejo con la versión más alta
    hogar, *_ = escenario
    with CaptureQueriesContext(connection) as consultas:
        registro.instantanea(hogar_id=hogar.pk)
    lecturas = [q["sql"] for q in consultas.captured_queries if q["sql"].startswith("SELECT")]
    assert lecturas and all("FOR UPDATE" in sql for sql in lecturas)
```

```python
# backend/importaciones/tests/test_eventos.py
"""Importar y deshacer un extracto también llega a Kafka (módulo 85), aunque use bulk_create y delete() en bloque."""

import pytest

from eventos.models import EventoPendiente
from eventos.topics import MOVIMIENTOS
from finanzas.models import Movimiento

from .test_api import en_commit, escenario, subir, url  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db


def test_importar_y_deshacer(escenario, subir, cliente, en_commit, settings):  # noqa: F811
    hogar, roles, cuenta = escenario
    settings.IMPORTACION_TAMANO_LOTE = 2  # varios lotes, cada uno en su transacción
    imp_id = subir(hogar, roles["miembro"], cuenta).data["id"]
    EventoPendiente.objects.all().delete()

    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp_id}/confirmar/"), {})
    creados = set(Movimiento.objects.values_list("pk", flat=True))
    evs = EventoPendiente.objects.filter(topic=MOVIMIENTOS)
    assert {int(e.clave) for e in evs} == creados and {e.tipo for e in evs} == {"movimiento.creado"}

    EventoPendiente.objects.all().delete()
    en_commit(cliente(roles["admin"]).post, url(hogar, f"{imp_id}/deshacer/"))
    tombstones = EventoPendiente.objects.filter(topic=MOVIMIENTOS, valor__isnull=True)
    assert {int(e.clave) for e in tombstones} == creados
```

```python
# backend/eventos/tests/test_relay.py
"""El relay (módulo 85): publica en orden, marca solo lo confirmado y reintenta lo que falla."""

import json
import uuid

import pytest
from django.db import transaction

from conftest import CuentaFactory, MovimientoFactory
from eventos import relay
from eventos.models import EventoPendiente
from eventos.topics import MOVIMIENTOS

pytestmark = pytest.mark.django_db


class ProductorFalso:
    """Lo mínimo de confluent_kafka.Producer: guarda los mensajes y confirma (o no) al hacer flush()."""

    def __init__(self, falla=False):
        self.mensajes, self.falla, self._pendientes = [], falla, []

    def produce(self, topic, key, value, headers, on_delivery):
        self.mensajes.append({"topic": topic, "key": key, "value": value, "headers": dict(headers)})
        self._pendientes.append(on_delivery)

    def poll(self, timeout):
        return 0

    def flush(self, timeout=None):
        for avisar in self._pendientes:
            avisar("broker caído" if self.falla else None, None)
        self._pendientes = []
        return 0


@pytest.fixture
def tres_eventos(db):
    cuenta = CuentaFactory()
    EventoPendiente.objects.all().delete()
    m = MovimientoFactory(cuenta=cuenta)
    with transaction.atomic():
        m.importe = -1
        m.save()
        m.delete()
    return list(EventoPendiente.objects.order_by("id"))


def test_publica_en_orden_con_cabeceras_y_marca(tres_eventos):
    kafka = ProductorFalso()
    assert relay.publicar_lote(kafka) == 3
    claves = {m["key"] for m in kafka.mensajes}
    assert len(claves) == 1  # misma clave: Kafka los pondrá en la misma partición, en este orden
    assert [m["headers"]["tipo"] for m in kafka.mensajes] == [
        "movimiento.creado",
        "movimiento.actualizado",
        "movimiento.eliminado",
    ]
    assert [int(m["headers"]["version"]) for m in kafka.mensajes] == [e.pk for e in tres_eventos]
    assert kafka.mensajes[0]["headers"]["esquema"] == "1"
    assert json.loads(kafka.mensajes[1]["value"])["importe"] == "-1"
    assert kafka.mensajes[2]["value"] is None  # tombstone
    assert not EventoPendiente.objects.filter(publicado__isnull=True).exists()
    assert relay.publicar_lote(kafka) == 0  # ya no queda nada


def test_si_kafka_no_confirma_no_se_marca_nada(tres_eventos):
    with pytest.raises(relay.ErrorDePublicacion):
        relay.publicar_lote(ProductorFalso(falla=True))
    assert EventoPendiente.objects.filter(publicado__isnull=True).count() == 3  # se reintentará entero
    kafka = ProductorFalso()
    assert relay.publicar_lote(kafka) == 3  # Kafka vuelve: sale todo, en el mismo orden


def test_lotes(tres_eventos):
    kafka = ProductorFalso()
    assert relay.publicar_lote(kafka, tamano=2) == 2
    assert relay.publicar_lote(kafka, tamano=2) == 1
    assert [int(m["headers"]["version"]) for m in kafka.mensajes] == [e.pk for e in tres_eventos]


def test_la_traza_viaja_en_la_cabecera(tres_eventos, telemetria):
    from opentelemetry import trace

    with trace.get_tracer("test").start_as_current_span("POST /movimientos/") as peticion, transaction.atomic():
        m = MovimientoFactory(cuenta=CuentaFactory())  # el outbox guarda la traza de quien hace el cambio
    ev = EventoPendiente.objects.get(clave=str(m.pk), tipo="movimiento.creado")
    assert f"{peticion.get_span_context().trace_id:032x}" in ev.traceparent

    kafka = ProductorFalso()
    relay.publicar_lote(kafka)
    [publicar] = [
        s
        for s in telemetria.spans(f"publish {MOVIMIENTOS}")
        if s.attributes["messaging.kafka.message.key"] == str(m.pk)
    ]
    assert publicar.context.trace_id == peticion.get_span_context().trace_id  # misma traza que la petición
    cabecera = next(x["headers"]["traceparent"] for x in kafka.mensajes if x["key"] == str(m.pk).encode())
    assert f"{publicar.context.span_id:016x}" in cabecera  # el consumidor colgará del span de publicación


def test_el_sondeo_no_deja_trazas(telemetria):
    """El relay pregunta cada 0,5 s: sin suppress_instrumentation(), 172.800 trazas "SELECT" al día en Tempo."""
    EventoPendiente.objects.all().delete()
    antes = {id(s) for s in telemetria.spans()}
    for _ in range(3):
        assert relay.publicar_lote(ProductorFalso()) == 0
    nuevos = [s for s in telemetria.spans() if id(s) not in antes]
    assert [
        (s.name, s.attributes.get("db.statement", s.attributes.get("db.query.text", ""))[:60]) for s in nuevos
    ] == []


# ── Contra un Kafka de verdad (docker compose -f compose.yaml -f compose.eventos.yaml up -d kafka) ──
def kafka_disponible() -> bool:
    from confluent_kafka.admin import AdminClient
    from django.conf import settings

    try:
        AdminClient({"bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS}).list_topics(timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture
def topic_temporal():
    """Un topic de usar y tirar con 3 particiones, para no mezclarse con los datos de desarrollo."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": "localhost:9092"})
    nombre = f"test.movimientos.{uuid.uuid4().hex[:8]}"
    admin.create_topics([NewTopic(nombre, num_partitions=3, replication_factor=1)])[nombre].result()
    yield nombre
    admin.delete_topics([nombre])[nombre].result()


@pytest.mark.skipif(not kafka_disponible(), reason="sin Kafka en localhost:9092")
def test_contra_kafka_de_verdad(tres_eventos, topic_temporal):
    import time

    from confluent_kafka import Consumer

    from eventos.kafka import productor

    EventoPendiente.objects.update(topic=topic_temporal)
    assert relay.publicar_lote(productor()) == 3

    consumidor = Consumer({"bootstrap.servers": "localhost:9092", "group.id": f"test-{uuid.uuid4()}",
                           "auto.offset.reset": "earliest", "enable.auto.commit": False})  # fmt: skip
    consumidor.subscribe([topic_temporal])
    leidos, limite = [], time.monotonic() + 30
    while len(leidos) < 3 and time.monotonic() < limite:
        msg = consumidor.poll(1)
        if msg is not None and not msg.error():
            leidos.append(msg)
    consumidor.close()

    assert [dict(m.headers())["tipo"] for m in leidos] == [
        b"movimiento.creado",
        b"movimiento.actualizado",
        b"movimiento.eliminado",
    ]
    assert len({m.partition() for m in leidos}) == 1  # misma clave → las tres en la MISMA partición
    assert leidos[0].offset() < leidos[1].offset() < leidos[2].offset()  # y en orden
    assert leidos[2].value() is None  # el tombstone llega como valor nulo
```

- **`ProductorFalso`** imita lo justo de `confluent_kafka.Producer` (`produce`, `poll`, `flush` y la llamada de confirmación, el *delivery callback*) para probar el *relay* sin Kafka (un *fake*): orden, *headers*, *tombstones* y, sobre todo, que **si Kafka no confirma no se marca nada**.
- **Contra Kafka de verdad**, el último test comprueba lo que un falso no puede: que las tres versiones de un movimiento acaban en **la misma *partition***, en orden. Si no hay Kafka en `localhost:9092`, se salta.

> 🔎 **Los tests nunca escriben en topics compartidos.** La base de datos de los tests es otra que la de desarrollo, pero los ids coinciden. Un test que publicara en `gastos.movimientos` (el topic de desarrollo) un *tombstone* para el movimiento 56 con versión 184 (el id de su *outbox*) ganaría a la versión 56 de desarrollo, y el *consumer* de desarrollo borraría ese movimiento de su *projection*. Por eso cada test crea su propio topic, con un nombre aleatorio, y lo borra al terminar (la *fixture* `topic_temporal`). Y una segunda lección: **la versión solo se puede comparar dentro de una misma fuente**. Si aun así una *projection* se desvía, `publicar_estado` (§5) publica todo con versiones nuevas y la deja como Django.

### El JWT de Django, con RS256

El servicio de estadísticas va a aceptar los JWT que emite Django **sin preguntarle**: comprueba la firma él solo. Con HS256 (una sola clave que firma y comprueba), eso obligaría a darle **la clave con la que se firman**: un servicio comprometido podría fabricar tokens de cualquier usuario. Por eso, desde aquí, Django firma con **RS256**: una clave **privada** que solo tiene Django y una **pública** que puede tener cualquiera, porque solo sirve para comprobar.

| Pieza | Qué hace | Sin ella |
|---|---|---|
| `"ALGORITHM": "RS256"`, privada y pública | Django firma; el servicio solo comprueba | Quien comprueba también puede firmar |
| `AUDIENCE` | El *access* dice para qué APIs vale (`gastos-api` y `gastos-estadisticas`), y cada una exige la suya | Un token emitido para otra API también valdría aquí. Ojo con la otra cara: como **el mismo** token lleva las dos audiencias, el que recibe el servicio de estadísticas también vale contra Django. Una audiencia por token sería lo estricto; aquí la SPA usa uno para las dos, y por eso el *access* dura poco (§10) |
| `ISSUER` | Quién lo emitió (`gastos`) | Un token de otro emisor con la misma forma pasaría |
| `kid` en la cabecera | El identificador de la clave (su huella, RFC 7638) | Al rotarla (módulo 90), quien verifica no sabría con cuál comprobar |

Las claves, sin Django (las usan los ajustes, los de tests y el comando):

```python
# core/claves_jwt.py — las claves de los JWT de la SPA (módulo 85)
#
# Sin Django: la usan los ajustes (la pública se deriva de la privada), los de tests y E2E (una clave nueva en cada
# arranque) y el comando generar_clave_jwt. Django firma con la privada; quien solo verifica (el servicio de
# estadísticas) tiene la pública, que no sirve para fabricar tokens.
import base64
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm


def nueva_clave_privada() -> str:
    """Una clave RSA de 2048 bits en PEM (PKCS#8): el mínimo de RS256 (RFC 7518 §3.3)."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return clave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


def publica_de(privada: str) -> str:
    """La pública (PEM) de una privada. Vacía si no hay privada: `check` y `spectacular` arrancan sin clave."""
    if not privada:
        return ""
    clave = serialization.load_pem_private_key(privada.encode(), password=None)
    return (
        clave.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def jwk_de(publica: str) -> dict:
    """La clave pública como JWK, con su `kid`: la huella del RFC 7638 (la misma la calcule quien la calcule)."""
    jwk = RSAAlgorithm.to_jwk(serialization.load_pem_public_key(publica.encode()), as_dict=True)
    canonica = json.dumps({k: jwk[k] for k in ("e", "kty", "n")}, separators=(",", ":"), sort_keys=True)
    kid = base64.urlsafe_b64encode(hashlib.sha256(canonica.encode()).digest()).rstrip(b"=").decode()
    return {**jwk, "kid": kid, "alg": "RS256", "use": "sig"}
```

simplejwt firma sin `kid`, así que su `TokenBackend` se sustituye por uno que lo añade, al arrancar (`CoreConfig.ready()`):

```python
# core/jwt_kid.py — el TokenBackend de simplejwt, con la cabecera `kid` (módulo 85)
from functools import cached_property

import jwt
from rest_framework_simplejwt.backends import TokenBackend

from core.claves_jwt import jwk_de


class TokenBackendConKid(TokenBackend):
    """Firma como el de simplejwt y añade `kid` a la cabecera: con varias claves publicadas (al rotar, módulo 90),
    quien verifica sabe con cuál comprobar la firma sin probarlas todas."""

    @cached_property
    def kid(self) -> str:
        return jwk_de(self.verifying_key)["kid"]

    def encode(self, payload: dict) -> str:
        datos = dict(payload)
        if self.audience is not None:
            datos["aud"] = self.audience
        if self.issuer is not None:
            datos["iss"] = self.issuer
        return jwt.encode(
            datos,
            self.prepared_signing_key,
            algorithm=self.algorithm,
            json_encoder=self.json_encoder,
            headers={"kid": self.kid},
        )

    @classmethod
    def instalar(cls) -> None:
        """simplejwt crea su backend en `rest_framework_simplejwt.state` y cada token lo busca ahí al usarse: se
        sustituye por este, con los mismos ajustes. En CoreConfig.ready(), antes de emitir ningún token."""
        from rest_framework_simplejwt import state
        from rest_framework_simplejwt.settings import api_settings as s

        state.token_backend = cls(
            s.ALGORITHM, s.SIGNING_KEY, s.VERIFYING_KEY, s.AUDIENCE, s.ISSUER, s.JWK_URL, s.LEEWAY, s.JSON_ENCODER
        )
```

¿Por qué sustituir un objeto de la librería y no un ajuste? simplejwt tuvo uno, `TOKEN_BACKEND_CLASS`, pero en la versión instalada está entre sus `REMOVED_SETTINGS` (definirlo da error al arrancar), y `state.py` construye `TokenBackend` directamente. Lo que sí está garantizado es el otro lado: cada token busca su *backend* con `import_string("rest_framework_simplejwt.state.token_backend")` **al usarse**, no al importarse. Por eso basta con reasignarlo en `CoreConfig.ready()`, antes de emitir ningún token, y el test `test_el_access_va_firmado_con_rs256_para_las_dos_apis` comprueba la cabecera `kid` del token que da `/auth/login/`.

```python
# config/settings/base.py (lo que cambia en SIMPLE_JWT)
JWT_PRIVATE_KEY = env.str("JWT_PRIVATE_KEY", multiline=True, default="")
SIMPLE_JWT = {
    # …
    "ALGORITHM": "RS256",
    "SIGNING_KEY": JWT_PRIVATE_KEY,
    "VERIFYING_KEY": publica_de(JWT_PRIVATE_KEY),
    # el access vale para las dos APIs, y cada una exige la suya: un token de otra audiencia no sirve
    "AUDIENCE": ["gastos-api", "gastos-estadisticas"],
    "ISSUER": env("JWT_ISSUER", default="gastos"),
    # …
}
```

```python
# config/settings/test.py (y e2e.py, igual): una clave nueva en cada ejecución
SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
```

La clave de desarrollo se genera una vez; el comando escribe la privada para el `.env` de Django y enseña la pública, que va al del servicio:

```python
# core/management/commands/generar_clave_jwt.py — la clave con la que Django firma los JWT de la SPA (módulo 85)
from django.core.management import BaseCommand

from core.claves_jwt import nueva_clave_privada, publica_de


def una_linea(pem: str) -> str:
    # En una sola línea, con \n: así cabe en un .env y en SOPS; los ajustes la leen con env.str(multiline=True)
    return pem.strip().replace("\n", "\\n")


class Command(BaseCommand):
    help = "Escribe JWT_PRIVATE_KEY=… (para backend/.env o los secretos) y, aparte, la pública para estadísticas."

    def handle(self, **opciones):
        privada = nueva_clave_privada()
        self.stdout.write(f'JWT_PRIVATE_KEY="{una_linea(privada)}"')
        # por stderr: con `>> .env` la privada va al .env de Django y la pública queda en pantalla
        self.stderr.write(f'# para estadisticas/.env:\nJWT_PUBLIC_KEY="{una_linea(publica_de(privada))}"')
```

```bash
cd backend && uv run python manage.py generar_clave_jwt >> .env   # la pública sale en pantalla: a estadisticas/.env
```

> 🔎 **Comprobado:** `test_el_access_va_firmado_con_rs256_para_las_dos_apis` (en `usuarios/tests/test_auth.py`) entra con email y contraseña y comprueba la cabecera (`alg` RS256 y el `kid` de la pública) y los *claims* (`aud` con las dos APIs, `iss`). En CI no hace falta ninguna clave: los ajustes de test y E2E generan la suya.


---

## 6. El servicio de estadísticas (FastAPI)

Un proyecto **aparte**, en `estadisticas/` junto a `backend/` y `frontend/`, con su propio `pyproject.toml`, su *image* y su base de datos. No importa nada de Django.

```text
estadisticas/
├── pyproject.toml, uv.lock, .env.example, Dockerfile, alembic.ini
├── estadisticas/
│   ├── ajustes.py      configuración (pydantic-settings)
│   ├── bd.py           SQLAlchemy 2: tablas, motores y sesiones
│   ├── proyeccion.py   aplicar un evento (sin Kafka: fácil de probar)
│   ├── consumidor.py   el proceso que lee de Kafka
│   ├── api.py          FastAPI: lo que consulta Angular
│   ├── reconstruir.py  volver a leer todo desde el principio
│   └── telemetria.py   OpenTelemetry (módulo 84)
├── migraciones/        Alembic
└── tests/
```

**¿Por qué FastAPI y no otro Django?** Para un servicio pequeño, de lectura y sin *admin*, FastAPI es lo habitual en empresa: tipado con Pydantic (*type hints*), OpenAPI automática e *dependency injection*, y nada que no uses. Y es buena práctica en un curso de Django: ver el mismo problema (*settings*, ORM, *migrations*, *authentication*, tests) resuelto con otras piezas (pydantic-settings, SQLAlchemy, Alembic, PyJWT, pytest a secas).

```bash
cd estadisticas                           # ya existe: la crea el volume venv-estadisticas
uv init --app --name estadisticas --python 3.13 --no-readme && rm main.py
uv add fastapi "uvicorn[standard]" "sqlalchemy[asyncio]>=2.1" alembic "psycopg[binary,pool]" "confluent-kafka>=2.16" \
       pydantic-settings pyjwt opentelemetry-sdk opentelemetry-exporter-otlp-proto-http \
       opentelemetry-instrumentation-fastapi opentelemetry-instrumentation-sqlalchemy
uv add --dev pytest httpx ruff
mkdir estadisticas tests && touch estadisticas/__init__.py
cp .env.example .env                      # el de abajo
docker compose exec db createdb -U gastos estadisticas   # su base de datos (en desarrollo, el mismo PostgreSQL)
```

```toml
# estadisticas/pyproject.toml
[project]
name = "estadisticas"
version = "0.1.0"
description = "Estadísticas de Gastos: un microservicio que se alimenta de los eventos de Kafka (módulo 85)"
requires-python = ">=3.13"
dependencies = [
    "alembic>=1.20.0",
    "confluent-kafka>=2.16",
    "fastapi>=0.159.1",
    "opentelemetry-exporter-otlp-proto-http>=1.45.1",
    "opentelemetry-instrumentation-fastapi>=0.66b1",
    "opentelemetry-instrumentation-sqlalchemy>=0.66b1",
    "opentelemetry-sdk>=1.45.1",
    "psycopg[binary,pool]>=3.3.6",
    "pydantic-settings>=2.16.1",
    "pyjwt[crypto]>=2.15.1",  # RS256: la firma la comprueba cryptography
    "sqlalchemy[asyncio]>=2.1",  # [asyncio]: greenlet, que necesita el motor asíncrono
    "uvicorn[standard]>=0.54.0",
]

[dependency-groups]
dev = [
    "httpx>=0.28.1",
    "pytest>=9.1.1",
    "ruff>=0.17.1",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
addopts = "-ra -p no:cacheprovider"
markers = ["kafka: necesita Kafka en localhost:9092 (docker compose ... up -d kafka)"]

[tool.ruff]
line-length = 120

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]
```

```bash
# Copia este archivo a .env (cp .env.example .env). Valores SOLO para desarrollo.
DATABASE_URL=postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
# La pública de Django (la escribe en pantalla `manage.py generar_clave_jwt`, en backend/): comprueba sus tokens
JWT_PUBLIC_KEY=
```

### Configuración y base de datos

```python
# estadisticas/estadisticas/ajustes.py
"""Configuración por variables de entorno (o un .env junto a pyproject.toml), con pydantic-settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Ajustes(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Su PROPIA base de datos: el servicio nunca lee la de Django (módulo 85, §1)
    database_url: str = "postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_grupo: str = "estadisticas"  # el consumer group: Kafka guarda por él hasta dónde ha leído
    topic_movimientos: str = "gastos.movimientos"
    topic_membresias: str = "gastos.membresias"
    # La clave PÚBLICA de Django (JWT_PUBLIC_KEY, una línea con \n): con ella se comprueban sus JWT sin preguntarle.
    # No sirve para firmar: aunque se filtre, nadie fabrica tokens con ella
    jwt_public_key: str
    jwt_issuer: str = "gastos"  # el ISSUER de SIMPLE_JWT
    # "Hoy" (el mes en curso, hasta qué día cuenta): en la zona del proyecto, como TIME_ZONE de Django. El contenedor
    # va en UTC: con date.today(), entre las 00:00 y las 02:00 de Madrid "hoy" sería ayer, y el día 1, el mes anterior
    zona_horaria: str = "Europe/Madrid"
    # La documentación (/estadisticas/docs) y el esquema OpenAPI: en desarrollo sí; en producción, no se publican
    # (caen dentro del handle /estadisticas/* de Caddy). compose.prod.yaml: PUBLICAR_DOCS=false
    publicar_docs: bool = True


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
```

```python
# estadisticas/estadisticas/bd.py
"""SQLAlchemy 2: los motores, las sesiones y las tablas del servicio."""

from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import BigInteger, Date, DateTime, Index, Integer, Numeric, String, create_engine
from sqlalchemy.ext import asyncio as sqlalchemy_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .ajustes import ajustes


class Base(DeclarativeBase):
    pass


class Movimiento(Base):
    """Proyección: lo que el servicio sabe de cada movimiento, tal como llegó en su último evento."""

    __tablename__ = "movimientos"
    __table_args__ = (Index("movimientos_hogar_fecha", "hogar_id", "fecha"),)  # todas las consultas: hogar + fechas

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # el id de Django
    hogar_id: Mapped[int] = mapped_column(BigInteger)
    cuenta_id: Mapped[int] = mapped_column(BigInteger)
    fecha: Mapped[date] = mapped_column(Date)
    importe: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    categoria_id: Mapped[int | None] = mapped_column(BigInteger)
    comercio_id: Mapped[int | None] = mapped_column(BigInteger)
    origen: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(BigInteger)  # el id del evento en el outbox: crece con cada cambio


class Membresia(Base):
    """Quién es miembro de qué hogar: para decidir quién puede ver qué, sin preguntar a Django."""

    __tablename__ = "membresias"

    hogar_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rol: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(BigInteger)


class Progreso(Base):
    """Hasta dónde ha llegado la proyección en cada partición (para decir "datos de hace X segundos")."""

    __tablename__ = "progreso"

    topic: Mapped[str] = mapped_column(String(100), primary_key=True)
    particion: Mapped[int] = mapped_column(Integer, primary_key=True)
    offset: Mapped[int] = mapped_column(BigInteger)
    marca: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # cuándo se publicó el último aplicado


# ── El motor SÍNCRONO: el consumidor, reconstruir y Alembic (procesos sin event loop) ──
@lru_cache
def motor():
    # pool_pre_ping: si PostgreSQL se ha reiniciado, la conexión rota se descarta en vez de dar un error
    return create_engine(ajustes().database_url, pool_pre_ping=True, pool_size=5)


def sesion() -> Session:
    return sessionmaker(motor(), expire_on_commit=False)()


# ── El motor ASÍNCRONO: la API ──
def crear_motor_asincrono() -> AsyncEngine:
    """Uno por proceso de la API, creado en su lifespan (api.py) y cerrado al parar. La misma DATABASE_URL: con
    create_async_engine, `postgresql+psycopg` elige solo la variante asíncrona de psycopg 3."""
    # Por el módulo y no `from … import create_async_engine`: con OpenTelemetry activo, su instrumentor ha envuelto
    # sqlalchemy.ext.asyncio.create_async_engine, y así cada motor nuevo sale con un span por consulta (telemetria.py)
    return sqlalchemy_asyncio.create_async_engine(ajustes().database_url, pool_pre_ping=True, pool_size=5)


def fabrica_de_sesiones(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """expire_on_commit=False: tras un commit, los objetos cargados se siguen pudiendo leer. Con True, el siguiente
    acceso a un atributo iría a la base de datos sin `await`, y en una AsyncSession eso es un MissingGreenlet."""
    return async_sessionmaker(engine, expire_on_commit=False)
```

- **`autoincrement=False`** en `Movimiento.id`: el id lo pone Django, no esta base de datos.
- **Su propia base de datos.** En desarrollo, otra base de datos en el mismo PostgreSQL; en producción, además, con su propio usuario (§9). El servicio **nunca** lee las tablas de Django: si lo hiciera, cualquier *migration* de Django podría romperlo sin que nadie se enterara, y ya no serían dos servicios.
- **Dos motores, uno por forma de trabajar.** La API es asíncrona: un `AsyncEngine` y una `AsyncSession` por petición, para que esperar a PostgreSQL no ocupe nada (§6, «La API»). El *consumer*, `reconstruir.py` y Alembic son **síncronos**, con `motor()` y `Session`. No es una mitad sin terminar, es lo que pide cada proceso:
  - **el *consumer***: confluent-kafka es síncrono (`consume()` bloquea su hilo mientras espera mensajes) y el proceso hace una sola cosa cada vez, un *batch*, su *transaction* y sus *offsets*, en ese orden. No hay peticiones que atender mientras tanto, así que un *event loop* no ganaría nada y sí añadiría piezas;
  - **Alembic**: las *migrations* se ejecutan una vez, en el *deployment*, y sin nada en paralelo. Podría usar el motor asíncrono con `connection.run_sync(...)`, pero sería la misma *migration* con más código.
- **El motor asíncrono lo crea la aplicación al arrancar, no el módulo al importarse.** `crear_motor_asincrono()` lo llama el *lifespan* de FastAPI (en `api.py`), y `await motor.dispose()` lo cierra al parar. Tres motivos: sus conexiones pertenecen al *event loop* en el que se abrieron; un test o una configuración distinta pueden crear otro sin tocar el código; y al parar se cierran las conexiones en vez de dejarlas a medias. El síncrono sí puede ser un `@lru_cache`: no depende de ningún *event loop*.
- **Un *driver* para los dos: psycopg 3.** psycopg 3 trae su variante asíncrona, y `create_async_engine` la elige sola con la misma URL `postgresql+psycopg://` (su nombre explícito es `postgresql+psycopg_async`). Una `DATABASE_URL` y ninguna dependencia nueva. El *extra* `sqlalchemy[asyncio]` instala greenlet, que SQLAlchemy necesita para su capa asíncrona.

  | | psycopg 3 asíncrono (`postgresql+psycopg_async`) | asyncpg (`postgresql+asyncpg`) |
  |---|---|---|
  | Dependencias | Ya instalada: el mismo *driver* que el motor síncrono | Otra más, solo para la parte asíncrona |
  | URL | La misma para los dos motores | Otra para el asíncrono |
  | *Performance* | Suficiente para esta API: unas pocas *queries* por petición | Algo más rápido en *benchmarks* con muchas filas o muchas *queries* pequeñas |
  | Comportamiento | El de psycopg en todo el proyecto (Django también lo usa) | Sus propias reglas: *prepared statements* que chocan con PgBouncer en modo *transaction* si no se desactivan |
  | Cuándo elegirlo | Un servicio que ya usa psycopg, como este | Un servicio solo asíncrono donde cada milisegundo cuenta |

- **`expire_on_commit=False`** en las dos fábricas de sesiones. Con `True` (el valor por defecto), tras un `commit` cada objeto cargado se marca como caducado y el siguiente acceso a un atributo lanza otra *query*. En una `Session` es una *query* de más; en una `AsyncSession` es un error: esa *query* tendría que ir sin `await`, y SQLAlchemy lanza `MissingGreenlet`. Por lo mismo, en una `AsyncSession` **no hay *lazy loading* implícito**: una *relationship* se carga en la misma *query* con `selectinload()`, o se lee con `await objeto.awaitable_attrs.relacion` si el *model* hereda de `AsyncAttrs`. Aquí no hace falta ninguna de las dos: las *queries* de la API devuelven filas agregadas, no objetos con *relationships*.
- **`pool_pre_ping=True`**: antes de entregar una conexión del *pool*, un `SELECT 1` rápido; si PostgreSQL se ha reiniciado, la conexión rota se descarta y se abre otra, en vez de dar un error a la primera petición. `pool_recycle=N` es la otra herramienta: cierra las conexiones con más de N segundos aunque funcionen. Hace falta cuando algo entre el servicio y PostgreSQL corta las conexiones inactivas sin avisar (un *firewall*, un *proxy*, un *load balancer* con su *timeout*); aquí no hay nada así, y `pool_pre_ping` basta. `pool_size=5`: cinco conexiones abiertas por proceso, y hasta diez más en un pico (`max_overflow`, por defecto 10). En el motor asíncrono el *pool* es el mismo; lo que cambia es que esperar una conexión libre ya no ocupa un hilo.

### *Migrations* con Alembic

Alembic es a SQLAlchemy lo que `makemigrations`/`migrate` a Django:

```bash
uv run alembic init -t generic migraciones
uv run alembic revision --autogenerate -m "inicial" --rev-id 0001   # compara bd.py con la BD y escribe la migración
uv run alembic upgrade head                                          # la aplica
uv run alembic downgrade -1                                          # deshace la última
```

En `alembic.ini` se borra la línea `sqlalchemy.url = …`: la URL sale de `ajustes.py`, como todo lo demás.

```python
# estadisticas/migraciones/env.py
"""Alembic (las migraciones de SQLAlchemy): la URL y las tablas salen del propio servicio."""

from alembic import context

from estadisticas.ajustes import ajustes
from estadisticas.bd import Base, motor

config = context.config
target_metadata = Base.metadata  # para `alembic revision --autogenerate`


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: imprime el SQL sin conectarse."""
    context.configure(url=ajustes().database_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with motor().connect() as conexion:
        context.configure(connection=conexion, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

```python
# estadisticas/migraciones/versions/0001_inicial.py
"""inicial

Revision ID: 0001
Revises:
Create Date: 2026-10-22 00:43:12.999149

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "membresias",
        sa.Column("hogar_id", sa.BigInteger(), nullable=False),
        sa.Column("usuario_id", sa.BigInteger(), nullable=False),
        sa.Column("rol", sa.String(length=10), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("hogar_id", "usuario_id"),
    )
    op.create_table(
        "movimientos",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("hogar_id", sa.BigInteger(), nullable=False),
        sa.Column("cuenta_id", sa.BigInteger(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("importe", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("categoria_id", sa.BigInteger(), nullable=True),
        sa.Column("comercio_id", sa.BigInteger(), nullable=True),
        sa.Column("origen", sa.String(length=10), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("movimientos_hogar_fecha", "movimientos", ["hogar_id", "fecha"], unique=False)
    op.create_table(
        "progreso",
        sa.Column("topic", sa.String(length=100), nullable=False),
        sa.Column("particion", sa.Integer(), nullable=False),
        sa.Column("offset", sa.BigInteger(), nullable=False),
        sa.Column("marca", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("topic", "particion"),
    )
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_table("progreso")
    op.drop_index("movimientos_hogar_fecha", table_name="movimientos")
    op.drop_table("movimientos")
    op.drop_table("membresias")
    # ### end Alembic commands ###
```

> Revisa siempre lo que genera `--autogenerate` antes de aplicarlo: detecta tablas, columnas e *indexes*, pero no renombrados (los ve como "borrar y crear", con pérdida de datos) ni cambios de tipo en todos los casos.

### La *projection*: aplicar un *event*, de forma *idempotent*

```python
# estadisticas/estadisticas/proyeccion.py
"""Aplicar un evento de Kafka a la base de datos del servicio (módulo 85). Sin Kafka: fácil de probar.

IDEMPOTENTE: cada mensaje lleva en la cabecera "version" el id del evento en el outbox de Django, que crece
con cada cambio. Solo se aplica si es más nuevo que lo que ya hay. Así da igual recibir un mensaje dos
veces (el relay y el consumidor garantizan "al menos una vez") o volver a leer el topic desde el principio.
"""

import json
import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .ajustes import ajustes
from .bd import Membresia, Movimiento

logger = logging.getLogger(__name__)
ESQUEMAS = {"1"}  # versiones del formato que este servicio entiende


class EsquemaDesconocido(Exception):
    """Un mensaje con un formato que este servicio todavía no entiende (ver el módulo 85, §6 y §10)."""


def aplicar(sesion: Session, topic: str, clave: str, valor: bytes | None, cabeceras: dict[str, str]) -> str:
    """Aplica un mensaje. Devuelve lo que ha hecho: "guardado", "borrado" o "ignorado"."""
    if cabeceras.get("esquema") not in ESQUEMAS:
        raise EsquemaDesconocido(f"{topic} {clave}: esquema {cabeceras.get('esquema')!r}")
    version = int(cabeceras["version"])
    datos = None if valor is None else json.loads(valor)
    a = ajustes()
    if topic == a.topic_movimientos:
        return _movimiento(sesion, int(clave), datos, version)
    if topic == a.topic_membresias:
        hogar_id, usuario_id = (int(x) for x in clave.split(":"))
        return _membresia(sesion, hogar_id, usuario_id, datos, version)
    logger.warning("Topic desconocido: %s", topic)
    return "ignorado"


def _movimiento(sesion: Session, pk: int, datos: dict | None, version: int) -> str:
    if datos is None:  # tombstone: el movimiento ya no existe
        r = sesion.execute(delete(Movimiento).where(Movimiento.id == pk, Movimiento.version < version))
        return "borrado" if r.rowcount else "ignorado"
    fila = {
        "id": pk,
        "hogar_id": datos["hogar_id"],
        "cuenta_id": datos["cuenta_id"],
        "fecha": date.fromisoformat(datos["fecha"]),
        "importe": Decimal(datos["importe"]),
        "categoria_id": datos["categoria_id"],
        "comercio_id": datos["comercio_id"],
        "origen": datos["origen"],
        "version": version,
    }
    # INSERT … ON CONFLICT DO UPDATE … WHERE: un "upsert" que solo pisa la fila si el evento es más nuevo.
    # Una sola sentencia: sin "leer y luego escribir", que con dos consumidores sería una condición de carrera.
    sentencia = insert(Movimiento).values(fila)
    sentencia = sentencia.on_conflict_do_update(
        index_elements=[Movimiento.id],
        set_={k: getattr(sentencia.excluded, k) for k in fila if k != "id"},
        where=Movimiento.version < sentencia.excluded.version,
    ).returning(Movimiento.id)
    # RETURNING y no rowcount: en esta sentencia SQLAlchemy devuelve rowcount = -1 ("no lo sé"), que es
    # verdadero en Python: con rowcount, todo contaría como "guardado", también lo que el WHERE ha descartado
    return "guardado" if sesion.execute(sentencia).first() else "ignorado"


def _membresia(sesion: Session, hogar_id: int, usuario_id: int, datos: dict | None, version: int) -> str:
    clave = (Membresia.hogar_id == hogar_id) & (Membresia.usuario_id == usuario_id)
    if datos is None:
        r = sesion.execute(delete(Membresia).where(clave, Membresia.version < version))
        return "borrado" if r.rowcount else "ignorado"
    sentencia = insert(Membresia).values(hogar_id=hogar_id, usuario_id=usuario_id, rol=datos["rol"], version=version)
    sentencia = sentencia.on_conflict_do_update(
        index_elements=[Membresia.hogar_id, Membresia.usuario_id],
        set_={"rol": sentencia.excluded.rol, "version": sentencia.excluded.version},
        where=Membresia.version < sentencia.excluded.version,
    ).returning(Membresia.hogar_id)
    return "guardado" if sesion.execute(sentencia).first() else "ignorado"
```

- ***Idempotent* por versión.** El mismo mensaje dos veces, o una versión vieja que llega tarde, no cambia nada. Así da igual que el *relay* publique dos veces o que el *consumer* relea un *batch*: el resultado final es el mismo. Lo que no cubre: un cambio anterior que llegue **después** de un *tombstone* (el caso de los dos *relays* del §5).
- **Una sola sentencia** (`INSERT … ON CONFLICT DO UPDATE … WHERE`). "Leer la fila, comparar la versión y luego escribir" serían dos sentencias, y con dos *consumers* en paralelo los dos podrían leer la versión vieja a la vez (una *race condition*).
- **Lector tolerante** (*tolerant reader*): el servicio coge los campos que necesita e ignora el resto (`revisado`, por ahora; ejercicio 4). Django puede **añadir** campos sin romper a nadie. **Quitar** o **cambiar** un campo, no: eso es un *schema* nuevo (`esquema: "2"`), y este servicio se para en vez de interpretarlo mal (§10).

> 🔎 **`RETURNING`, no `rowcount`.** En esta sentencia SQLAlchemy devuelve `rowcount = -1` ("no lo sé"), que en Python es verdadero: un `return "guardado" if r.rowcount else "ignorado"` diría "guardado" también para una versión vieja (aunque los datos quedarían bien, porque el `WHERE` impide el cambio). Con `RETURNING` la base de datos dice exactamente qué filas ha tocado, y los tests de versiones viejas lo comprueban.

### El *consumer*

```python
# estadisticas/estadisticas/consumidor.py
"""El consumidor de Kafka (módulo 85): `python -m estadisticas.consumidor`.

Un proceso aparte de la API: se escala por separado (hasta tantos consumidores como particiones) y si se
cae, la API sigue respondiendo con los datos que ya tiene.

Ciclo: leer un lote → aplicarlo en UNA transacción de PostgreSQL → confirmar la transacción → confirmar a
Kafka el offset ("hasta aquí he procesado"). Si el proceso muere entre los dos commits, al volver relee
ese lote: la proyección es idempotente, así que no pasa nada (al menos una vez + idempotencia).
"""

import logging
import signal
import threading
from datetime import UTC, datetime

from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind
from sqlalchemy.dialects.postgresql import insert

from . import telemetria
from .ajustes import ajustes
from .bd import Progreso, sesion
from .proyeccion import EsquemaDesconocido, aplicar

logger = logging.getLogger("estadisticas.consumidor")
tracer = trace.get_tracer("estadisticas.consumidor")


def crear_consumidor() -> Consumer:
    a = ajustes()
    return Consumer(
        {
            "bootstrap.servers": a.kafka_bootstrap_servers,
            "group.id": a.kafka_grupo,
            "client.id": "estadisticas",
            # Sin offset guardado para el grupo (la primera vez, o tras reconstruir): desde el principio
            "auto.offset.reset": "earliest",
            # Los offsets los confirmamos NOSOTROS, después de guardar en PostgreSQL. Con el autocommit,
            # Kafka podría dar por leído un mensaje que todavía no está en la base de datos.
            "enable.auto.commit": False,
            # Reparto incremental: al entrar o salir un consumidor, solo se mueven las particiones necesarias
            "partition.assignment.strategy": "cooperative-sticky",
        }
    )


def _cabeceras(msg) -> dict[str, str]:
    return {k: v.decode() for k, v in (msg.headers() or [])}


def procesar_lote(mensajes) -> int:
    """Aplica un lote en una transacción. Devuelve cuántos mensajes válidos había."""
    validos = [m for m in mensajes if not m.error()]
    progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
    with sesion() as s, s.begin():
        for msg in validos:
            cabeceras = _cabeceras(msg)
            # Este span cuelga del de publicación del relay, que cuelga de la petición que hizo el cambio
            with tracer.start_as_current_span(
                f"process {msg.topic()}",
                context=propagate.extract(cabeceras),
                kind=SpanKind.CONSUMER,
                attributes={
                    "messaging.system": "kafka",
                    "messaging.operation.type": "process",
                    "messaging.destination.name": msg.topic(),
                    "messaging.destination.partition.id": str(msg.partition()),
                    "messaging.kafka.offset": msg.offset(),
                    "messaging.kafka.message.key": msg.key().decode(),
                },
            ) as span:
                resultado = aplicar(s, msg.topic(), msg.key().decode(), msg.value(), cabeceras)
                span.set_attribute("estadisticas.resultado", resultado)
            _tipo, marca_ms = msg.timestamp()
            progreso[(msg.topic(), msg.partition())] = (msg.offset(), datetime.fromtimestamp(marca_ms / 1000, UTC))
        for (topic, particion), (offset, marca) in progreso.items():
            fila = insert(Progreso).values(topic=topic, particion=particion, offset=offset, marca=marca)
            s.execute(fila.on_conflict_do_update(index_elements=["topic", "particion"], set_=fila.excluded))
    return len(validos)


def _rebobinar(consumidor: Consumer, mensajes) -> None:
    """Tras un fallo, vuelve al primer mensaje del lote en cada partición: sin esto, el siguiente consume()
    seguiría DESPUÉS del lote fallido y esos mensajes se perderían hasta reiniciar el proceso."""
    primeros: dict[tuple[str, int], int] = {}
    for m in mensajes:
        if not m.error():
            clave = (m.topic(), m.partition())
            primeros[clave] = min(primeros.get(clave, m.offset()), m.offset())
    for (topic, particion), offset in primeros.items():
        consumidor.seek(TopicPartition(topic, particion, offset))


def ejecutar(parar: threading.Event, consumidor: Consumer | None = None) -> None:
    a = ajustes()
    consumidor = consumidor or crear_consumidor()
    consumidor.subscribe([a.topic_movimientos, a.topic_membresias])
    espera = 1.0
    try:
        while not parar.is_set():
            mensajes = consumidor.consume(num_messages=500, timeout=1.0)
            if not mensajes:
                continue
            for m in mensajes:
                if m.error() and m.error().code() != KafkaError._PARTITION_EOF:
                    logger.error("Error de Kafka: %s", m.error())
            if all(m.error() for m in mensajes):  # solo errores (el broker no responde): nada que aplicar
                continue
            try:
                n = procesar_lote(mensajes)
            except EsquemaDesconocido:
                # Un formato nuevo que este servicio no entiende: parar en vez de saltárselo en silencio.
                # Se actualiza el servicio y, al volver, sigue por aquí (el offset no se ha confirmado).
                logger.exception("Mensaje con un esquema desconocido: el consumidor se detiene")
                raise
            except Exception:  # PostgreSQL caído, un bug…: nada confirmado ni en la BD ni en Kafka
                logger.exception("No se pudo aplicar el lote; reintento en %.0f s", espera)
                _rebobinar(consumidor, mensajes)
                parar.wait(espera)
                espera = min(espera * 2, 30)
                continue
            espera = 1.0
            try:
                consumidor.commit(asynchronous=False)  # DESPUÉS de confirmar en PostgreSQL
            except KafkaException as e:
                # Un rebalance a mitad, el broker caído… El lote ya está en PostgreSQL: si alguien lo relee, la
                # proyección es idempotente, y el siguiente commit confirma también estos offsets. No hay que parar
                logger.warning("No se pudo confirmar el offset en Kafka: %s", e)
            logger.info("Aplicados %s eventos", n)
    finally:
        consumidor.close()  # avisa al grupo: sus particiones pasan a otro consumidor sin esperar


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    telemetria.configurar("estadisticas-consumidor")
    parar = threading.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, lambda *_: parar.set())
    ejecutar(parar)


if __name__ == "__main__":
    main()
```

- **`enable.auto.commit=False`**: con el *autocommit* de librdkafka, el *offset* se confirma cada 5 s **aunque el *batch* todavía no esté en PostgreSQL**. Un fallo en ese momento y esos mensajes se dan por leídos sin haberse aplicado: perdidos. Aquí se confirma a Kafka **después** de confirmar la *transaction* de la base de datos.
- **Un *batch*, una *transaction***: hasta 500 mensajes por `consume()`, aplicados en una sola *transaction* (mucho más rápido que una por mensaje) junto con la tabla `progreso`.
- **`cooperative-sticky`**: cuando entra o sale un *consumer* del grupo, solo se mueven las *partitions* necesarias; con el reparto clásico (*eager rebalance*), todos los *consumers* sueltan todas sus *partitions* y se paran mientras dura el reparto.
- **`EsquemaDesconocido` para el *consumer*.** Mejor parado y avisando que guardando datos mal interpretados. Se despliega la versión que entiende el *schema* nuevo y sigue por donde iba (el *offset* no se había confirmado).

> 🔎 **Sin `_rebobinar()` se perderían mensajes.** Si `procesar_lote()` falla (PostgreSQL caído un momento), la *transaction* se deshace (*rollback*) y no se confirma el *offset*… pero el *consumer* ya ha **avanzado su posición en memoria**, y el siguiente `consume()` sigue **después** del *batch* fallido. Esos mensajes no se procesan hasta que el proceso se reinicia (entonces sí, desde el *offset* confirmado). El test `test_si_falla_la_bd_rebobina_y_no_pierde_nada` lo comprueba: sin `_rebobinar()`, falla. La alternativa simple es dejar que el proceso muera y que Docker lo reinicie (`restart: unless-stopped`), que también funciona; rebobinar (*seek*) evita el reinicio y el reparto del grupo (*rebalance*) que provoca.

```bash
uv run alembic upgrade head
uv run python -m estadisticas.consumidor
# … INFO estadisticas.consumidor Aplicados 500 eventos (×4)
# … INFO estadisticas.consumidor Aplicados 22 eventos
```

> 🔎 **Comprobado contra Django.** Con los 2.018 movimientos del *seed*: la *projection* tiene 2.018 filas y suman −31.073,50 €, como `finanzas_movimiento`; y los totales mensuales de la API coinciden céntimo a céntimo con un `GROUP BY` sobre la base de datos de Django.

### La API

```python
# estadisticas/estadisticas/api.py
"""La API del servicio de estadísticas (módulo 85): `uvicorn estadisticas.api:app`.

Solo lectura, sobre su propia base de datos. Autenticación con el MISMO JWT que emite Django: el servicio
comprueba la firma con la pública de Django y saca el usuario del token, sin llamar a Django.
"""

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import MAXYEAR, MINYEAR, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import Integer, case, cast, extract, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from . import telemetria
from .ajustes import ajustes
from .bd import Membresia, Movimiento, Progreso, crear_motor_asincrono, fabrica_de_sesiones

# Los logs del servicio. uvicorn configura solo los suyos (uvicorn, uvicorn.access, sin propagar): sin esto, un INFO de
# estadisticas.* no saldría por ningún sitio. Antes de la telemetría, que ya escribe uno ("OpenTelemetry activo")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
telemetria.configurar("estadisticas-api")
# En producción, sin documentación ni esquema públicos (Django tampoco publica el suyo): PUBLICAR_DOCS=false
DOCS = ajustes().publicar_docs


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    """El motor asíncrono nace con la aplicación (dentro de su event loop) y se cierra con ella: `dispose()` cierra
    las conexiones del pool en vez de dejarlas a medias al parar uvicorn."""
    motor = crear_motor_asincrono()
    app.state.sesiones = fabrica_de_sesiones(motor)
    yield
    await motor.dispose()


app = FastAPI(title="Estadísticas de Gastos", version="1.0", redoc_url=None, lifespan=ciclo_de_vida,
              docs_url="/estadisticas/docs" if DOCS else None,
              openapi_url="/estadisticas/openapi.json" if DOCS else None)  # fmt: skip
telemetria.instrumentar_api(app)
PREFIJO = "/estadisticas/v1"  # el mismo en desarrollo y detrás de Caddy: sin reescribir rutas


# ── Dependencias ──
async def bd(request: Request) -> AsyncIterator[AsyncSession]:
    """Una AsyncSession por petición: al terminar, `async with` la cierra y devuelve su conexión al pool."""
    async with request.app.state.sesiones() as s:
        yield s


Bd = Annotated[AsyncSession, Depends(bd)]
bearer = HTTPBearer(auto_error=False)


def usuario_actual(credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> int:
    no_autenticado = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Credenciales no válidas", {"WWW-Authenticate": "Bearer"}
    )
    if credenciales is None:
        raise no_autenticado
    try:
        datos = jwt.decode(
            credenciales.credentials,
            ajustes().jwt_public_key.replace("\\n", "\n"),  # la pública: verifica, no firma
            algorithms=["RS256"],  # SIEMPRE la lista explícita: nunca aceptar el algoritmo que diga el token
            audience="gastos-estadisticas",  # un token para otra API no sirve aquí
            issuer=ajustes().jwt_issuer,
            options={"require": ["exp", "iss", "aud", "user_id", "token_type"]},
        )
    except jwt.InvalidTokenError as e:  # firma mala, caducado, mal formado…
        raise no_autenticado from e
    if datos["token_type"] != "access":  # un refresh token no sirve para llamar a la API
        raise no_autenticado
    return int(datos["user_id"])


async def hogar_permitido(hogar_id: int, usuario: Annotated[int, Depends(usuario_actual)], s: Bd) -> int:
    consulta = select(func.count()).where(Membresia.hogar_id == hogar_id, Membresia.usuario_id == usuario)
    es_miembro = await s.scalar(consulta)
    if not es_miembro:  # 404 y no 403: no revelar que el hogar existe (como en Django, módulo 36)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontrado")
    return hogar_id


Hogar = Annotated[int, Depends(hogar_permitido)]


# ── Respuestas ──
class Mes(BaseModel):
    mes: str  # "2026-10"
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal


class Tendencia(BaseModel):
    hogar_id: int
    # Cuándo se publicó el último cambio que ya está aplicado. El servicio va unos instantes por detrás de
    # Django (consistencia eventual): la interfaz puede decir "datos de hace X segundos"
    ultimo_evento: datetime | None
    meses: list[Mes]


class DiaSemana(BaseModel):
    dia: int  # 1 = lunes … 7 = domingo (ISO)
    nombre: str
    gasto_medio: Decimal


class DiasSemana(BaseModel):
    hogar_id: int
    ultimo_evento: datetime | None
    desde: date
    hasta: date  # el último día contado (el mes en curso, solo hasta hoy)
    dias: list[DiaSemana]


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def hoy() -> date:
    """La fecha de hoy en la zona del proyecto, no en la del contenedor (UTC): date.today() sería la del servidor."""
    return datetime.now(ZoneInfo(ajustes().zona_horaria)).date()


AAAA_MM = re.compile(r"([0-9]{4})-([0-9]{2})")  # [0-9], no \d (que acepta "２０２６"); "2026-1" no vale


def _mes(texto: str | None) -> date:
    if texto is None:
        return hoy().replace(day=1)
    partes = AAAA_MM.fullmatch(texto)
    if partes is None or not 1 <= int(partes[2]) <= 12 or not 1 <= int(partes[1]) < MAXYEAR:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "hasta: formato AAAA-MM")
    return date(int(partes[1]), int(partes[2]), 1)


def _restar_meses(d: date, n: int) -> date:
    total = d.year * 12 + d.month - 1 - n
    if not MINYEAR <= total // 12 <= MAXYEAR:  # hasta=0001-01 con meses=12: el periodo empezaría en el año 0
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "hasta y meses: el periodo se sale de las fechas")
    return date(total // 12, total % 12 + 1, 1)


async def _ultimo_evento(s: AsyncSession) -> datetime | None:
    return await s.scalar(select(func.max(Progreso.marca)))


# ── Endpoints ──
@app.get(f"{PREFIJO}/salud", include_in_schema=False)
async def salud(s: Bd) -> dict:
    await s.execute(text("SELECT 1"))
    return {"bd": "ok", "ultimo_evento": await _ultimo_evento(s)}


@app.get(f"{PREFIJO}/hogares/{{hogar_id}}/tendencia", response_model=Tendencia)
async def tendencia(
    hogar_id: Hogar, s: Bd, meses: Annotated[int, Query(ge=1, le=36)] = 12, hasta: str | None = None
) -> Tendencia:
    """Gastos, ingresos y ahorro de los últimos `meses` (incluido el de `hasta`, por defecto el actual)."""
    ultimo = _mes(hasta)
    primero = _restar_meses(ultimo, meses - 1)
    mes = func.date_trunc("month", Movimiento.fecha).label("mes")
    consulta = (
        select(
            mes,
            func.coalesce(func.sum(case((Movimiento.importe < 0, -Movimiento.importe), else_=0)), 0),
            func.coalesce(func.sum(case((Movimiento.importe > 0, Movimiento.importe), else_=0)), 0),
        )
        .where(
            Movimiento.hogar_id == hogar_id, Movimiento.fecha >= primero, Movimiento.fecha < _restar_meses(ultimo, -1)
        )
        .group_by(mes)
    )
    filas = (await s.execute(consulta)).all()  # await: mientras PostgreSQL calcula, el event loop atiende otras
    por_mes = {f.mes.date(): (Decimal(f[1]), Decimal(f[2])) for f in filas}
    resultado = []
    for i in range(meses):  # todos los meses, también los que no tienen movimientos (para el gráfico)
        m = _restar_meses(ultimo, meses - 1 - i)
        gastos, ingresos = por_mes.get(m, (Decimal("0"), Decimal("0")))
        resultado.append(Mes(mes=f"{m:%Y-%m}", gastos=gastos, ingresos=ingresos, ahorro=ingresos - gastos))
    return Tendencia(hogar_id=hogar_id, ultimo_evento=await _ultimo_evento(s), meses=resultado)


@app.get(f"{PREFIJO}/hogares/{{hogar_id}}/dias-semana", response_model=DiasSemana)
async def dias_semana(
    hogar_id: Hogar, s: Bd, meses: Annotated[int, Query(ge=1, le=36)] = 6, hasta: str | None = None
) -> DiasSemana:
    """Cuánto se gasta de media cada día de la semana: total de ese día ÷ cuántos hubo en el periodo."""
    # Un mes futuro cuenta como el actual: el periodo no puede acabar después de hoy (si no, empezaría después
    # de terminar y las medias no tendrían sentido)
    ultimo = min(_mes(hasta), hoy().replace(day=1))
    fin = _restar_meses(ultimo, -1)  # primer día del mes siguiente (excluido)
    inicio = _restar_meses(fin, meses)
    # El mes en curso, solo hasta hoy: si no, los días que aún no han llegado bajarían la media
    fin = min(fin, hoy() + timedelta(days=1))
    dia = cast(extract("isodow", Movimiento.fecha), Integer).label("dia")
    consulta = (
        select(dia, func.sum(-Movimiento.importe))
        .where(Movimiento.hogar_id == hogar_id, Movimiento.importe < 0)
        .where(Movimiento.fecha >= inicio, Movimiento.fecha < fin)
        .group_by(dia)
    )
    totales = dict((await s.execute(consulta)).all())
    dias_totales = (fin - inicio).days
    cuantos = {
        d: dias_totales // 7 + (1 if (d - inicio.isoweekday()) % 7 < dias_totales % 7 else 0) for d in range(1, 8)
    }
    # Un periodo de menos de 7 días (?meses=1 los primeros días del mes) no tiene algún día: su media es 0, no un 0/0
    dias = [
        DiaSemana(
            dia=d,
            nombre=DIAS[d - 1],
            gasto_medio=(Decimal(totales.get(d, 0)) / cuantos[d]).quantize(Decimal("0.01")) if cuantos[d] else Decimal(0),
        )
        for d in range(1, 8)
    ]
    return DiasSemana(
        hogar_id=hogar_id, ultimo_evento=await _ultimo_evento(s), desde=inicio, hasta=fin - timedelta(days=1), dias=dias
    )
```

> 💡 **La clave pública en una variable**, para entender qué verifica quién. Es válida en producción con un solo emisor y una rotación planificada: se cambian Django y los servicios a la vez. La forma más profesional es que el emisor **publique** sus claves (un JWKS (*JSON Web Key Set*), cada una con su `kid`) y los servicios las descarguen: rotar deja de ser un cambio coordinado. Es lo que hace el [módulo 90, §6](90-oauth2-oidc.md#6-el-jwks-de-la-spa-el-servicio-de-estadísticas-descubre-la-clave), y lo que se aprende aquí (algoritmo fijo, `aud`, `iss`, el tipo de *token*) sigue valiendo allí.

- ***Authentication* sin preguntar a Django, con RS256.** Django firma los JWT con su clave **privada** (`JWT_PRIVATE_KEY`); el servicio solo tiene la **pública** (`JWT_PUBLIC_KEY`), y con ella comprueba la firma, la caducidad, el emisor (`iss`), que el token sea **para él** (`aud` contiene `gastos-estadisticas`) y que sea un *access token*. Con HS256, quien comprueba la firma tiene la misma clave que la crea: un servicio comprometido podría fabricar tokens de cualquier usuario. Con RS256, la pública no sirve para firmar. El `user_id` del token y la tabla `membresias` (alimentada por Kafka) dicen qué hogares puede ver.
- **`algorithms=["RS256"]` siempre explícito.** Sin él, una librería que "confía en el *header* del token" acepta un token con `"alg": "none"` (sin firma) o uno HS256 firmado con la clave **pública** como si fuera un secreto (la *algorithm confusion*: la pública la tiene cualquiera). `test_alg_none_rechazado` y `test_hs256_con_la_clave_publica_rechazado` lo comprueban, y `test_401` prueba además la firma de otra clave, un `aud` de otra API y otro `iss`.
- **404 y no 403** para un hogar ajeno, como en Django (módulo 36).
- **`hasta` se valida entero, con una expresión regular.** `strptime(texto, "%Y-%m")` aceptaría `2026-1` (y lo leería como enero), y `\d` aceptaría dígitos de otros alfabetos (`２０２６`). El año tiene que ser menor que `MAXYEAR` (9999) porque el final del periodo es el primer día del mes siguiente (`_restar_meses(ultimo, -1)`): con `9999-12` sería el año 10000, que no cabe en un `date`, y sin validarlo, un 500. Por la otra punta, `_restar_meses` no deja salir del año 1 al 9999: `hasta=0001-01` con `meses=12` empezaría en el año 0, y es un 422, no el `ValueError` de `date`. Lo prueba `test_hasta_mal_formado`.
- **Un `hasta` de un mes futuro cuenta como el actual.** El periodo nunca acaba después de hoy: si no, empezaría después de terminar y las medias no tendrían sentido. Lo prueba `test_un_mes_futuro_cuenta_como_el_actual`.
- **La media es el total ÷ cuántas veces cayó ese día en el periodo.** Todo periodo tiene `días // 7` semanas completas (una vez cada día) y un resto de `días % 7` días, que empiezan por el día de la semana de `inicio`. Septiembre de 2026: 30 días desde un martes → 4 semanas (4 de cada) y 2 días de resto (martes y miércoles): 5 martes, 5 miércoles y 4 de los demás. 100 € gastados en martes → 20,00 € de media. `_restar_meses(d, -1)` **suma** un mes: el primer día del mes siguiente, que es el final (excluido) del periodo, en `dias_semana` y en `tendencia`.
- **`logging.basicConfig()` al importar, antes de `telemetria.configurar()`.** uvicorn configura solo sus propios *loggers* (`uvicorn`, `uvicorn.access`, que no propagan al raíz): sin esa línea, los INFO de `estadisticas.*` (como «OpenTelemetry activo») no salen por ningún sitio, y los WARNING salen solo con el mensaje, sin hora ni *logger*, por el *handler* de último recurso de Python (`logging.lastResort`). El *consumer* hace lo mismo en su `main()`.
- **`async def` y `await` en los *endpoints* y en `hogar_permitido`.** Cada `await s.execute(...)` cede el *event loop* mientras PostgreSQL trabaja: con un solo proceso, la API atiende otras peticiones durante esa espera. La *dependency* `bd()` es un *generator* asíncrono: `async with` abre la `AsyncSession` y, cuando la *response* ya está hecha, la cierra y devuelve su conexión al *pool*. `usuario_actual` sigue siendo `def`: solo comprueba una firma, sin I/O, y FastAPI ejecuta las funciones `def` en su *threadpool*, así que no bloquea nada.
- **El mismo prefijo en todas partes** (`/estadisticas/v1`): con `ng serve` (*proxy*), con Caddy y en los tests. Sin reescribir *routes*, sin `root_path`.
- **`ultimo_evento`**: el servicio va **por detrás** de Django (*eventual consistency*: normalmente menos de un segundo; si el *consumer* está parado, lo que tarde en volver). La *response* dice hasta cuándo llegan sus datos para que la *UI* lo pueda decir.

```bash
uv run uvicorn estadisticas.api:app --host 0.0.0.0 --port 8100 --reload
# documentación: http://localhost:8100/estadisticas/docs
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login/ -H 'Content-Type: application/json' \
  -d '{"email": "demo@example.com", "password": "demo12345-demo"}' | jq -r .access)
curl -s -H "Authorization: Bearer $TOKEN" "localhost:8100/estadisticas/v1/hogares/1/tendencia?meses=2" | jq
```

```json
{
  "hogar_id": 1,
  "ultimo_evento": "2026-10-21T22:43:52.542000Z",
  "meses": [
    { "mes": "2026-09", "gastos": "4035.85", "ingresos": "2150.00", "ahorro": "-1885.85" },
    { "mes": "2026-10", "gastos": "2897.79", "ingresos": "2150.00", "ahorro": "-747.79" }
  ]
}
```

### `async def` y el *event loop*: qué bloquea y qué no

Un proceso de uvicorn tiene **un *event loop***: un solo hilo que va saltando de una petición a otra cada vez que una de ellas espera algo con `await`. FastAPI trata distinto cada tipo de función:

| El *endpoint* es… | Y dentro hace… | Qué pasa |
|---|---|---|
| `def` | I/O bloqueante (`Session`, `requests`) | FastAPI lo ejecuta en su *threadpool* (40 hilos por defecto): espera un hilo, el *event loop* sigue libre |
| `async def` | `await` de I/O asíncrona (`AsyncSession`, `httpx.AsyncClient`) | Espera sin ocupar nada: miles de peticiones pueden esperar a la vez |
| `async def` | I/O bloqueante, sin `await` | **Se para el *event loop* entero**: ninguna otra petición avanza hasta que termine |

La tercera fila es el **error típico en proyectos reales**, y en una estructura habitual en proyectos FastAPI aparece así: los *routers* son `async def` (porque FastAPI los enseña así) y llaman a *use cases* y *repositories* síncronos, con una `Session` normal. Cada *query* congela el proceso. Con poco tráfico no se nota; con diez peticiones a la vez, la décima espera a las nueve anteriores. La medida, con un *endpoint* que espera 0,2 s a PostgreSQL (`pg_sleep`):

```python
# bloqueo.py — 10 peticiones a la vez contra tres endpoints que esperan 0,2 s a PostgreSQL (pg_sleep)
import asyncio
import time

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

URL = "postgresql+psycopg://gastos:gastos@localhost:5432/postgres"
motor = create_engine(URL, pool_size=10)
motor_asincrono = create_async_engine(URL, pool_size=10)  # la misma URL: elige la variante asíncrona de psycopg
app = FastAPI()


@app.get("/def")  # FastAPI la manda al threadpool: espera en un hilo, el event loop sigue libre
def con_def():
    with motor.connect() as c:
        c.execute(text("SELECT pg_sleep(0.2)"))


@app.get("/async-bloqueante")  # ANTIPATRÓN: async def con una llamada bloqueante; el event loop se para 0,2 s
async def async_bloqueante():
    with motor.connect() as c:
        c.execute(text("SELECT pg_sleep(0.2)"))


@app.get("/async")  # await: mientras PostgreSQL espera, el event loop atiende las demás
async def con_async():
    async with motor_asincrono.connect() as c:
        await c.execute(text("SELECT pg_sleep(0.2)"))


async def medir(ruta: str) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as cliente:
        await cliente.get(ruta)  # calentar: abrir la primera conexión del pool
        inicio = time.perf_counter()
        await asyncio.gather(*(cliente.get(ruta) for _ in range(10)))
        print(f"{ruta:20} 10 peticiones en {time.perf_counter() - inicio:.2f} s")


async def main():
    for ruta in ("/def", "/async-bloqueante", "/async"):
        await medir(ruta)
    await motor_asincrono.dispose()


asyncio.run(main())
```

```bash
uv run --with "fastapi==0.159.*" --with "sqlalchemy[asyncio]==2.1.*" --with "psycopg[binary]" --with httpx python bloqueo.py
```

```text
/def                 10 peticiones en 0.27 s
/async-bloqueante    10 peticiones en 2.04 s
/async               10 peticiones en 0.27 s
```

- **`/async-bloqueante` tarda diez veces 0,2 s**: las peticiones van una detrás de otra, porque mientras una espera a PostgreSQL el *event loop* no puede ni empezar la siguiente.
- **`/def` y `/async` tardan lo que una sola**: las diez esperan a la vez, una en diez hilos y la otra en el *event loop*.
- **`def` no es el error**: es la opción correcta para código bloqueante. Lo que nunca debe pasar es mezclar `async def` con una llamada bloqueante. Si un *endpoint* `async def` necesita una librería síncrona, se llama con `await run_in_threadpool(funcion, ...)` (de `starlette.concurrency`).

**Cuándo gana lo asíncrono, y cuándo no.** Gana cuando la mayor parte del tiempo de una petición es **esperar**: a la base de datos, a otra API. No gana nada cuando la petición **calcula** (CPU): un `await` solo cede el *event loop* mientras se espera, y un cálculo largo lo ocupa igual. Para eso, más procesos (`--workers`). Con pocas peticiones a la vez, `def` + *threadpool* y `async def` + `AsyncSession` rinden igual; lo asíncrono escala mejor cuando hay cientos esperando a la vez, porque una corrutina cuesta mucho menos que un hilo.

### Reconstruir desde el histórico

```python
# estadisticas/estadisticas/reconstruir.py
"""Reconstruir la proyección desde cero (módulo 85): `python -m estadisticas.reconstruir --si`.

Con el consumidor PARADO: borra el consumer group en Kafka (se olvidan los offsets) y vacía las tablas. Al
arrancar el consumidor, sin offsets guardados, `auto.offset.reset=earliest` lo pone a leer desde el principio
de los topics compactados, que guardan el último estado de cada movimiento: la base de datos queda igual que
si hubiera estado escuchando desde el primer día.

Para cuando cambias cómo se calcula algo (una tabla nueva, un bug en la proyección) o pierdes la base de datos.
"""

import argparse
import sys

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient
from sqlalchemy import text

from .ajustes import ajustes
from .bd import motor


class ConsumidorActivo(Exception):
    pass


def reconstruir() -> None:
    a = ajustes()
    admin = AdminClient({"bootstrap.servers": a.kafka_bootstrap_servers})
    try:
        admin.delete_consumer_groups([a.kafka_grupo], request_timeout=15)[a.kafka_grupo].result()
    except KafkaException as e:
        codigo = e.args[0].code()
        if codigo == KafkaError.NON_EMPTY_GROUP:  # Kafka no deja borrar un grupo con consumidores conectados
            raise ConsumidorActivo("Para el consumidor antes de reconstruir") from e
        if codigo != KafkaError.GROUP_ID_NOT_FOUND:  # no existía: nada que olvidar
            raise
    # Después de borrar el grupo, no antes: si hay un consumidor en marcha, ni se toca la base de datos
    with motor().begin() as c:
        c.execute(text("TRUNCATE movimientos, membresias, progreso"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--si", action="store_true", help="Confirmo que quiero vaciar la base de datos del servicio")
    if not p.parse_args().si:
        sys.exit("Vacía la base de datos del servicio. Para hacerlo: --si")
    try:
        reconstruir()
    except ConsumidorActivo as e:
        sys.exit(str(e))
    print("Hecho. Arranca el consumidor: leerá los topics desde el principio.")


if __name__ == "__main__":
    main()
```

```bash
# con el consumidor PARADO
uv run python -m estadisticas.reconstruir --si
uv run python -m estadisticas.consumidor           # lee los topics desde el offset 0
```

**Cuándo reconstruir en vez de retomar.** Un ejemplo:

1. **Día 0**: el *consumer* se para en el *offset* 100. El movimiento 7 está en su *projection*.
2. **Día 1**: se borra el movimiento 7 → *tombstone* en el *offset* 150.
3. **Día 9**: pasados más de 7 días (`delete.retention.ms`), la *compaction* ya ha podido borrar ese *tombstone*, y antes las versiones anteriores de la *key* `7`.
4. **Día 10**: el *consumer* vuelve y **retoma** desde el 100. El *tombstone* ya no está: nadie le dice que borre el 7, y la fila se queda en su *projection* para siempre.

Si en vez de retomar **reconstruye** (tablas vacías, desde el *offset* 0), la *key* `7` no tiene ningún mensaje: el movimiento ni se crea. **Regla: si el *consumer* ha estado parado más que `delete.retention.ms`, no retomes: reconstruye.** Lo mismo para cualquier *consumer* que empiece a leer a mitad del *topic* con datos ya cargados.

Lo mismo con las herramientas de Kafka, sin borrar el grupo:

```bash
$K/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --group estadisticas \
  --reset-offsets --to-earliest --all-topics --execute
```

Funciona porque los topics están **compactados** (*compacted topics*): guardan la última versión de cada movimiento para siempre (los movimientos borrados desaparecen pasados 7 días de su *tombstone*, que es lo que queremos; y, mientras la *compaction* no pasa, también alguna versión anterior, que llega antes y en orden). Con `cleanup.policy=delete` y 7 días de *retention*, reconstruir solo recuperaría la última semana. Es la diferencia entre usar Kafka como **tubería** (*pipe*) y usarlo como ***source of truth* del histórico de *events***. Y si un día se perdiera también Kafka, la *source of truth* última sigue siendo Django: `publicar_estado` y vuelta a empezar.

### Tests del servicio

```python
# estadisticas/tests/conftest.py
"""Tests del servicio de estadísticas: PostgreSQL de verdad (la proyección usa INSERT … ON CONFLICT)."""

import os
import time

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Antes de importar el servicio: su configuración se lee una vez (lru_cache)
BD_TEST = "estadisticas_test"
os.environ["DATABASE_URL"] = f"postgresql+psycopg://gastos:gastos@localhost:5432/{BD_TEST}"


def _par_de_claves() -> tuple[str, str]:
    """Un par RSA como el de Django: la privada firma (aquí, los tests); la pública es la que conoce el servicio."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    privada = clave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    publica = (
        clave.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return privada, publica


PRIVADA, PUBLICA = _par_de_claves()
OTRA_PRIVADA, _ = _par_de_claves()  # la de alguien que no es Django
os.environ["JWT_PUBLIC_KEY"] = PUBLICA


@pytest.fixture
def clave_publica() -> str:
    return PUBLICA


@pytest.fixture(scope="session", autouse=True)
def base_de_datos():
    """Crea la base de datos de los tests y le aplica las migraciones de Alembic (así también se prueban)."""
    with psycopg.connect("postgresql://gastos:gastos@localhost:5432/postgres", autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {BD_TEST} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {BD_TEST}")
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
    yield


@pytest.fixture(autouse=True)
def tablas_vacias():
    from sqlalchemy import text

    from estadisticas.bd import motor

    with motor().begin() as c:
        c.execute(text("TRUNCATE movimientos, membresias, progreso"))
    yield


@pytest.fixture
def token():
    """token(usuario_id) → un access token como los de Django (simplejwt: user_id en texto; RS256 con kid)."""

    def _token(
        usuario_id: int,
        *,
        tipo="access",
        caduca_en=600,
        firma_ajena=False,
        aud=("gastos-api", "gastos-estadisticas"),
        iss="gastos",
        kid="clave-1",
        clave=None,
    ):
        ahora = int(time.time())
        datos = {"token_type": tipo, "exp": ahora + caduca_en, "iat": ahora, "jti": "x", "user_id": str(usuario_id)}
        datos |= {"aud": list(aud), "iss": iss}
        privada = clave or (OTRA_PRIVADA if firma_ajena else PRIVADA)
        return jwt.encode(datos, privada, algorithm="RS256", headers={"kid": kid})

    return _token
```

```python
# estadisticas/tests/test_proyeccion.py
"""Aplicar eventos: idempotente y a prueba de desorden (módulo 85)."""

import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from estadisticas.bd import Membresia, Movimiento, sesion
from estadisticas.proyeccion import EsquemaDesconocido, aplicar

MOV, MEMB = "gastos.movimientos", "gastos.membresias"


def mov(pk=7, importe="-10.00", **extra) -> bytes:
    datos = {"id": pk, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": importe,
             "categoria_id": 3, "comercio_id": None, "origen": "manual", "revisado": True} | extra  # fmt: skip
    return json.dumps(datos).encode()


def cab(version, esquema="1", tipo="movimiento.actualizado"):
    return {"version": str(version), "esquema": esquema, "tipo": tipo}


def aplicar_uno(*args):
    with sesion() as s, s.begin():
        return aplicar(s, *args)


def importe(pk=7):
    with sesion() as s:
        return s.scalar(select(Movimiento.importe).where(Movimiento.id == pk))


def test_crea_y_actualiza():
    assert aplicar_uno(MOV, "7", mov(importe="-10.00"), cab(1)) == "guardado"
    assert aplicar_uno(MOV, "7", mov(importe="-12.50"), cab(2)) == "guardado"
    assert importe() == Decimal("-12.50")


def test_un_duplicado_no_cambia_nada():
    aplicar_uno(MOV, "7", mov(importe="-10.00"), cab(5))
    assert aplicar_uno(MOV, "7", mov(importe="-10.00"), cab(5)) == "ignorado"  # al menos una vez → a veces dos


def test_una_version_vieja_no_pisa_una_nueva():
    aplicar_uno(MOV, "7", mov(importe="-20.00"), cab(9))
    assert aplicar_uno(MOV, "7", mov(importe="-10.00"), cab(4)) == "ignorado"
    assert importe() == Decimal("-20.00")


def test_tombstone_borra_y_uno_viejo_no_resucita_si_llega_despues_de_otra_version():
    aplicar_uno(MOV, "7", mov(), cab(1))
    assert aplicar_uno(MOV, "7", None, cab(2, tipo="movimiento.eliminado")) == "borrado"
    assert importe() is None
    assert aplicar_uno(MOV, "7", None, cab(2)) == "ignorado"  # el tombstone repetido no hace nada


def test_tombstone_viejo_no_borra_una_version_nueva():
    aplicar_uno(MOV, "7", mov(), cab(10))
    assert aplicar_uno(MOV, "7", None, cab(3)) == "ignorado"
    assert importe() is not None


def test_campos_nuevos_se_ignoran():
    """Lector tolerante: Django puede añadir campos al mensaje sin romper a quien no los usa."""
    assert aplicar_uno(MOV, "7", mov(etiquetas=["viaje"], moneda="EUR"), cab(1)) == "guardado"


def test_esquema_desconocido_para():
    with pytest.raises(EsquemaDesconocido):
        aplicar_uno(MOV, "7", mov(), cab(1, esquema="2"))


def test_membresias():
    assert (
        aplicar_uno(MEMB, "1:5", json.dumps({"hogar_id": 1, "usuario_id": 5, "rol": "lector"}).encode(), cab(1))
        == "guardado"
    )
    assert (
        aplicar_uno(MEMB, "1:5", json.dumps({"hogar_id": 1, "usuario_id": 5, "rol": "admin"}).encode(), cab(2))
        == "guardado"
    )
    with sesion() as s:
        assert s.scalar(select(Membresia.rol)) == "admin"
    assert aplicar_uno(MEMB, "1:5", None, cab(3)) == "borrado"
```

```python
# estadisticas/tests/test_api.py
"""La API: autenticación con el JWT de Django, permisos por hogar y los cálculos (módulo 85)."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from estadisticas import api
from estadisticas.api import app
from estadisticas.bd import sesion
from estadisticas.proyeccion import aplicar

cliente = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _ciclo_de_vida():
    """`with cliente`: arranca el lifespan (crea el motor asíncrono) y usa UN event loop para todas las peticiones del
    módulo. Sin él, la API no tendría motor, y cada petición iría en un event loop distinto del de sus conexiones."""
    with cliente:
        yield


URL = "/estadisticas/v1/hogares/1"
version = iter(range(1, 10_000))


def evento(topic, clave, datos):
    with sesion() as s, s.begin():
        aplicar(s, topic, clave, json.dumps(datos).encode(), {"version": str(next(version)), "esquema": "1"})


def miembro(usuario_id=5, hogar_id=1):
    evento(
        "gastos.membresias",
        f"{hogar_id}:{usuario_id}",
        {"hogar_id": hogar_id, "usuario_id": usuario_id, "rol": "lector"},
    )


def movimiento(pk, fecha, importe, hogar_id=1):
    evento("gastos.movimientos", str(pk), {"id": pk, "hogar_id": hogar_id, "cuenta_id": 1, "fecha": fecha,
                                           "importe": importe, "categoria_id": None, "comercio_id": None,
                                           "origen": "manual"})  # fmt: skip


def get(url, tk=None, **params):
    return cliente.get(url, params=params, headers={"Authorization": f"Bearer {tk}"} if tk else {})


# ── Autenticación y permisos ──
@pytest.mark.parametrize(
    "caso",
    ["sin_token", "firma_mala", "caducado", "refresh", "basura", "aud_ajena", "iss_ajeno"],
)
def test_401(token, caso):
    miembro()
    tk = {
        "sin_token": None,
        "firma_mala": token(5, firma_ajena=True),  # firmado con otra clave privada
        "caducado": token(5, caduca_en=-10),
        "refresh": token(5, tipo="refresh"),
        "basura": "esto.no.es-un-jwt",
        "aud_ajena": token(5, aud=["gastos-api"]),  # solo para la API de Django
        "iss_ajeno": token(5, iss="otro-emisor"),
    }[caso]
    assert get(f"{URL}/tendencia", tk).status_code == 401


def test_alg_none_rechazado(token):
    """El ataque clásico: un token sin firma que dice "alg": "none". algorithms=["RS256"] lo para."""
    import jwt

    miembro()
    falso = jwt.encode({"token_type": "access", "exp": 9999999999, "user_id": "5"}, None, algorithm="none")
    assert get(f"{URL}/tendencia", falso).status_code == 401


def test_hs256_con_la_clave_publica_rechazado(clave_publica):
    """La confusión de algoritmos: un token HS256 firmado con la clave PÚBLICA (la tiene cualquiera) como secreto.
    Un servicio que aceptara HS256 lo daría por bueno. algorithms=["RS256"] lo para."""
    import base64
    import hashlib
    import hmac
    import json

    miembro()

    def b64(datos: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()

    datos = {"token_type": "access", "exp": 9999999999, "user_id": "5", "aud": "gastos-estadisticas", "iss": "gastos"}
    cuerpo = f"{b64({'alg': 'HS256', 'typ': 'JWT', 'kid': 'clave-1'})}.{b64(datos)}"
    firma = hmac.new(clave_publica.encode(), cuerpo.encode(), hashlib.sha256).digest()
    falso = f"{cuerpo}.{base64.urlsafe_b64encode(firma).rstrip(b'=').decode()}"
    assert get(f"{URL}/tendencia", falso).status_code == 401


def test_no_miembro_es_404(token):
    miembro(usuario_id=5)
    assert get(f"{URL}/tendencia", token(6)).status_code == 404  # 404: ni siquiera se sabe si el hogar existe
    assert get(f"{URL}/tendencia", token(5)).status_code == 200


# ── Cálculos ──
def test_tendencia_con_meses_vacios(token):
    miembro()
    movimiento(1, "2026-08-03", "-30.00")
    movimiento(2, "2026-08-20", "-20.50")
    movimiento(3, "2026-10-01", "2000.00")
    movimiento(4, "2026-10-02", "-100.00")
    movimiento(5, "2026-10-02", "-999.00", hogar_id=2)  # de otro hogar: no cuenta
    r = get(f"{URL}/tendencia", token(5), meses=3, hasta="2026-10")
    assert r.status_code == 200
    assert r.json()["meses"] == [
        {"mes": "2026-08", "gastos": "50.50", "ingresos": "0", "ahorro": "-50.50"},
        {"mes": "2026-09", "gastos": "0", "ingresos": "0", "ahorro": "0"},  # sin movimientos, pero está
        {"mes": "2026-10", "gastos": "100.00", "ingresos": "2000.00", "ahorro": "1900.00"},
    ]


def test_dias_semana(token):
    miembro()
    # Septiembre de 2026: empieza en martes y tiene 30 días → 5 martes y 5 miércoles, 4 de los demás
    assert date(2026, 9, 1).isoweekday() == 2
    movimiento(1, "2026-09-01", "-50.00")  # martes
    movimiento(2, "2026-09-08", "-50.00")  # martes
    movimiento(3, "2026-09-07", "-40.00")  # lunes
    movimiento(4, "2026-09-09", "100.00")  # miércoles, ingreso: no es gasto
    movimiento(5, "2026-08-31", "-999.00")  # agosto: fuera del periodo
    r = get(f"{URL}/dias-semana", token(5), meses=1, hasta="2026-09").json()
    assert (r["desde"], r["hasta"]) == ("2026-09-01", "2026-09-30")
    medias = {d["nombre"]: d["gasto_medio"] for d in r["dias"]}
    assert medias["martes"] == "20.00"  # 100 € entre 5 martes
    assert medias["lunes"] == "10.00"  # 40 € entre 4 lunes
    assert medias["miércoles"] == "0.00"


def test_el_mes_en_curso_solo_cuenta_hasta_hoy(token):
    miembro()
    hoy = api.hoy()  # el mismo "hoy" que la API (en la zona del proyecto)
    r = get(f"{URL}/dias-semana", token(5), meses=1).json()
    assert r["desde"] == f"{hoy:%Y-%m}-01" and r["hasta"] == hoy.isoformat()


def test_un_mes_futuro_cuenta_como_el_actual(token):
    miembro()
    hoy = api.hoy()  # el mismo "hoy" que la API (en la zona del proyecto)
    r = get(f"{URL}/dias-semana", token(5), meses=1, hasta=f"{hoy.year + 1}-{hoy.month:02d}")
    assert r.status_code == 200
    assert (r.json()["desde"], r.json()["hasta"]) == (f"{hoy:%Y-%m}-01", hoy.isoformat())
    assert all(d["gasto_medio"] == "0.00" for d in r.json()["dias"])  # sin gastos: 0, nunca "-0.00"


def test_hasta_mal_formado(token):
    miembro()
    for hasta in ("octubre", "2026-1", "2026-13", "9999-12"):  # 9999-12: el mes siguiente ya no cabe en date
        assert get(f"{URL}/tendencia", token(5), hasta=hasta).status_code == 422, hasta
    for ruta in ("tendencia", "dias-semana"):  # 0001-01 y 12 meses: el primero del periodo caería en el año 0
        assert get(f"{URL}/{ruta}", token(5), hasta="0001-01", meses=12).status_code == 422, ruta


def test_salud():
    assert get("/estadisticas/v1/salud").json() == {"bd": "ok", "ultimo_evento": None}
```

```python
# estadisticas/tests/test_consumidor.py
"""El consumidor contra un Kafka de verdad (módulo 85): orden, offsets, fallos y reconstrucción."""

import json
import threading
import time
import uuid

import pytest
from sqlalchemy import func, select

from estadisticas import consumidor
from estadisticas.ajustes import ajustes
from estadisticas.bd import Movimiento, Progreso, sesion


def kafka_disponible() -> bool:
    from confluent_kafka.admin import AdminClient

    try:
        AdminClient({"bootstrap.servers": "localhost:9092"}).list_topics(timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = [pytest.mark.kafka, pytest.mark.skipif(not kafka_disponible(), reason="sin Kafka en localhost:9092")]


@pytest.fixture
def topics(monkeypatch):
    """Topics y grupo de usar y tirar: un test NUNCA escribe en los topics de desarrollo (ver el módulo 85)."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": "localhost:9092"})
    sufijo = uuid.uuid4().hex[:8]
    movs, membs = f"test.movimientos.{sufijo}", f"test.membresias.{sufijo}"
    for f in admin.create_topics([NewTopic(movs, 3, 1), NewTopic(membs, 1, 1)]).values():
        f.result()
    a = ajustes()
    monkeypatch.setattr(a, "topic_movimientos", movs)
    monkeypatch.setattr(a, "topic_membresias", membs)
    monkeypatch.setattr(a, "kafka_grupo", f"test-{sufijo}")
    yield movs
    for f in admin.delete_topics([movs, membs]).values():
        f.result()


def publicar(topic, eventos):
    """eventos: [(id, importe o None, version)] con el formato que publica el relay de Django."""
    from confluent_kafka import Producer

    p = Producer({"bootstrap.servers": "localhost:9092"})
    for pk, importe, version in eventos:
        valor = (
            None
            if importe is None
            else json.dumps(
                {
                    "id": pk,
                    "hogar_id": 1,
                    "cuenta_id": 1,
                    "fecha": "2026-10-01",
                    "importe": importe,
                    "categoria_id": None,
                    "comercio_id": None,
                    "origen": "manual",
                }  # fmt: skip
            ).encode()
        )
        p.produce(topic, key=str(pk).encode(), value=valor, headers=[("version", str(version)), ("esquema", "1")])
    assert p.flush(10) == 0


def en_marcha():
    """Arranca el consumidor en un hilo; devuelve la función para pararlo."""
    parar = threading.Event()
    hilo = threading.Thread(target=consumidor.ejecutar, args=(parar,), daemon=True)
    hilo.start()

    def _parar():
        parar.set()
        hilo.join(15)

    return _parar


def esperar(condicion, segundos=30):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.2)
    return False


def filas():
    with sesion() as s:
        return dict(s.execute(select(Movimiento.id, Movimiento.importe)).all())


def test_aplica_en_orden_y_confirma_offsets(topics):
    # 20 movimientos con tres versiones cada uno: si el orden por clave fallara, quedaría alguna vieja
    eventos = [(pk, f"-{v}.00", pk * 10 + v) for v in (1, 2, 3) for pk in range(1, 21)]
    eventos += [(pk, None, pk * 10 + 4) for pk in range(1, 6)]  # y 5 borrados
    publicar(topics, eventos)
    parar = en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 15 and set(map(str, filas().values())) == {"-3.00"})
    finally:
        parar()
    with sesion() as s:  # el progreso guardado cubre las 3 particiones
        assert s.scalar(select(func.count()).select_from(Progreso).where(Progreso.topic == topics)) == 3

    # Los offsets confirmados: al volver a arrancar NO se relee nada (y si se releyera, daría igual)
    from confluent_kafka import Consumer

    c = Consumer({"bootstrap.servers": "localhost:9092", "group.id": ajustes().kafka_grupo})
    from confluent_kafka import TopicPartition

    confirmados = c.committed([TopicPartition(topics, p) for p in range(3)], timeout=10)
    c.close()
    assert sum(tp.offset for tp in confirmados) == len(eventos)


def test_si_falla_la_bd_rebobina_y_no_pierde_nada(topics, monkeypatch):
    publicar(topics, [(pk, "-1.00", pk) for pk in range(1, 11)])
    original, fallos = consumidor.aplicar, []

    def a_veces_falla(*args):
        if len(fallos) < 2:  # los dos primeros intentos de lote: "PostgreSQL caído"
            fallos.append(1)
            raise ConnectionError("PostgreSQL no responde")
        return original(*args)

    monkeypatch.setattr(consumidor, "aplicar", a_veces_falla)
    parar = en_marcha()
    try:
        # Sin _rebobinar(), los mensajes del lote fallido se saltaban: quedaban menos de 10 filas
        assert esperar(lambda: len(filas()) == 10, segundos=40), filas()
    finally:
        parar()
    assert len(fallos) == 2


def test_reconstruir_desde_el_principio(topics, monkeypatch):
    publicar(topics, [(pk, "-5.00", pk) for pk in range(1, 6)])
    parar = en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 5)
    finally:
        parar()
    from estadisticas import reconstruir

    reconstruir.reconstruir()  # vacía las tablas y borra el grupo: el próximo arranque lee desde el offset 0
    assert filas() == {}
    parar = en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 5)
    finally:
        parar()
```

```bash
uv run pytest                    # 27 tests (29 con los de traces del §8); los de Kafka se saltan si no hay Kafka en localhost:9092
```

- **PostgreSQL de verdad** (`estadisticas_test`, que la *fixture* crea y migra con Alembic): la *projection* usa `INSERT … ON CONFLICT`, que SQLite no tiene igual, y así también se prueban las *migrations*.
- **`with cliente:` en una *fixture* del módulo** (`_ciclo_de_vida`). `TestClient` solo ejecuta el *lifespan* dentro de un `with`: sin él, la API no tendría motor. Y dentro del `with`, todas las peticiones usan **el mismo *event loop***, el del motor y sus conexiones. Los tests siguen siendo funciones normales: `TestClient` lleva la API asíncrona en su propio hilo. Para probar una función `async def` directamente hace falta un *plugin* de pytest; se usa en el módulo 89, con los *use cases*.
- **Los datos se preparan con la `Session` síncrona** (`sesion()`, la del *consumer*): los tests no necesitan un *event loop* propio para escribir unas filas.
- **Kafka de verdad, en topics de usar y tirar** (`test.movimientos.<aleatorio>`, borrados al final) y un grupo nuevo por test. Nunca los de desarrollo (el 🔎 del §5).
- **`test_aplica_en_orden_y_confirma_offsets`**: 20 movimientos con tres versiones cada uno, repartidos por las 3 *partitions*, y 5 borrados. Si el orden por *key* fallara, quedaría alguna versión vieja. Y comprueba que la suma de los *offsets* confirmados es exactamente el número de mensajes.

### Todo en marcha en local

El orden importa: sin *topics*, el *relay* y el *consumer* fallan; sin *relay*, lo que escribe `publicar_estado` se queda en el *outbox*. Una terminal por cada proceso que no termina:

```bash
# 1. Infraestructura, con Kafka y su panel (§4)
docker compose -f compose.yaml -f compose.eventos.yaml up -d
# 2. Django, una vez (en backend/)
uv run python manage.py migrate
uv run python manage.py crear_topics
uv run python manage.py generar_clave_jwt >> .env    # la pública, a estadisticas/.env (§5)
# 3. Django y el relay (en backend/, una terminal cada uno)
uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
uv run python manage.py publicar_eventos
# 4. El estado de partida, una vez (en backend/)
uv run python manage.py publicar_estado
# 5. La base de datos del servicio, una vez (en estadisticas/)
docker compose exec db createdb -U gastos estadisticas
uv run alembic upgrade head
# 6. El servicio (en estadisticas/, una terminal cada uno)
uv run python -m estadisticas.consumidor
uv run uvicorn estadisticas.api:app --host 0.0.0.0 --port 8100 --reload
# 7. Angular, con el proxy del §7 (en frontend/)
npx ng serve --host 0.0.0.0
```

Qué mirar: `kafka-consumer-groups.sh … --describe --group estadisticas` (§4) con `LAG` 0 en todas las *partitions*, y la tarjeta "¿Qué días gastáis más?" en el *dashboard* (§7).

---

## 7. Angular: una tarjeta que no viene de Django

La tarjeta "¿Qué días gastáis más?" del *dashboard* pide sus datos al servicio de estadísticas. Tres cambios:

**1. El token también va al servicio.** La URL del servicio entra en `APP_CONFIG`, junto a la de Django, y `esApiPropia` (la pregunta que se hace el *interceptor* del módulo 80 antes de poner el JWT) reconoce las dos. A ninguna otra URL va el token:

```typescript
// src/app/core/config.ts
export const APP_CONFIG = new InjectionToken<AppConfig>('APP_CONFIG', {
  providedIn: 'root',
  factory: () => ({ apiUrl: '/api/v1', estadisticasUrl: '/estadisticas/v1' }),
});

/**
 * ¿La petición va a una de NUESTRAS APIs (Django y el servicio de estadísticas)? A ninguna otra URL va el
 * token. En un contexto de inyección (los interceptores lo son).
 */
export function esApiPropia(url: string): boolean {
  const { apiUrl, estadisticasUrl } = inject(APP_CONFIG);
  return url.startsWith(apiUrl) || url.startsWith(estadisticasUrl);
}
```

```typescript
// src/app/core/interfaces/config.models.ts
/** La configuración de la app: el valor de APP_CONFIG (core/config.ts). */
export interface AppConfig {
  apiUrl: string; // la API de Django
  estadisticasUrl: string; // el servicio de estadísticas (FastAPI, módulo 85)
}
```

El *interceptor* no cambia. Si el *access token* ha caducado, el servicio responde 401 y el *interceptor* hace lo de siempre: refresca contra Django y repite la *request*. El de las cabeceras (`core/http/cabeceras.ts`) sigue mandando el idioma, la zona y el `X-Request-ID` solo a Django: es quien los lee.

**2. El *proxy* de desarrollo:**

```json
// proxy.conf.json
  "/estadisticas": { "target": "http://localhost:8100", "secure": false }
```

**3. La tarjeta.** Su modelo, en `interfaces/`; la *request*, en el *service* de la *feature*; y la tarjeta, *presentational*: recibe el *resource* y pinta "cargando", "error" o los datos.

```typescript
// frontend/src/app/features/dashboard/interfaces/dashboard.models.ts
/** Respuesta de GET /estadisticas/v1/hogares/{id}/dias-semana (el servicio de FastAPI, módulo 85). */
export interface DiasSemana {
  hogar_id: number;
  ultimo_evento: string | null;
  desde: string;
  hasta: string;
  dias: { dia: number; nombre: string; gasto_medio: string }[];
}
```

```typescript
// frontend/src/app/features/dashboard/services/dashboard-api.ts
import { HttpClient, HttpContext, httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';

import { Dashboard } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { SIN_AVISO_ERROR } from '../../../core/http/contexto';
import { DiasSemana } from '../interfaces/dashboard.models';

@Service()
export class DashboardApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly estadisticas = inject(APP_CONFIG).estadisticasUrl;

  /** Todo el resumen del mes (AAAA-MM) en una petición (módulo 77). */
  resumen(hogarId: number, mes: string) {
    return this.http.get<Dashboard>(`${this.api}/hogares/${hogarId}/dashboard/`, {
      params: { mes },
    });
  }

  /**
   * Del servicio de estadísticas (módulo 85), no de Django: un httpResource propio, que se vuelve a pedir solo
   * cuando cambia el hogar. Crea un resource: se llama en el contexto de inyección de quien lo usa (una page).
   */
  diasSemana(hogarId: Signal<number | null>) {
    return httpResource<DiasSemana>(() => {
      const id = hogarId();
      if (id === null) return undefined; // sin hogar activo no pide (la URL sería /hogares/null/…, un 422)
      return {
        url: `${this.estadisticas}/hogares/${id}/dias-semana`,
        // Sin el aviso global de error (snackbar): si el servicio cae, lo dice SU tarjeta y nadie más
        context: new HttpContext().set(SIN_AVISO_ERROR, true),
      };
    });
  }
}
```

```typescript
// frontend/src/app/features/dashboard/components/dias-semana/dias-semana.ts
import { DatePipe } from '@angular/common';
import { Component, computed, input, Resource } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import type { ChartData } from 'chart.js';

import { Grafico } from '../../../../shared/components/grafico/grafico';
import { DiasSemana } from '../../interfaces/dashboard.models';

/**
 * La única tarjeta del dashboard que NO viene de Django, sino del servicio de estadísticas. Va por su
 * cuenta (su propio resource, que le pasa la page) a propósito: si el servicio está caído o va con retraso,
 * esta tarjeta lo dice y el resto del dashboard ni se entera. Recibe un `Resource` (de @angular/core): sabe
 * pintar "cargando", "error" y "datos", no de dónde salen.
 */
@Component({
  selector: 'app-dias-semana',
  imports: [DatePipe, MatCardModule, Grafico],
  templateUrl: './dias-semana.html',
})
export class DiasSemanaCard {
  readonly datos = input.required<Resource<DiasSemana | undefined>>();

  protected readonly grafico = computed<ChartData<'bar'>>(() => {
    const datos = this.datos();
    const dias = datos.hasValue() ? datos.value()!.dias : [];
    return {
      labels: dias.map((d) => d.nombre),
      datasets: [{ label: 'Gasto medio (€)', data: dias.map((d) => Number(d.gasto_medio)) }],
    };
  });
}
```

```html
<!-- frontend/src/app/features/dashboard/components/dias-semana/dias-semana.html -->
<mat-card class="p-4">
  <h2 class="mb-2 font-medium">¿Qué días gastáis más?</h2>
  @let r = datos();
  @if (r.error()) {
    <p class="text-sm text-texto-suave" role="status">
      Las estadísticas no están disponibles ahora mismo. El resto de la aplicación funciona con
      normalidad.
    </p>
  } @else if (r.hasValue()) {
    @let d = r.value();
    @defer (on viewport) {
      <app-grafico
        tipo="bar"
        [datos]="grafico()"
        [etiqueta]="'Gasto medio por día de la semana, del ' + d.desde + ' al ' + d.hasta"
        class="h-64"
      />
    } @placeholder {
      <div class="h-64 animate-pulse rounded-lg bg-superficie-alta"></div>
    }
    <p class="mt-2 text-xs text-texto-suave">
      Gasto medio de los últimos 6 meses · servicio de estadísticas
      @if (d.ultimo_evento) {
        · último cambio recibido {{ d.ultimo_evento | date: 'd/M HH:mm:ss' }}
      }
    </p>
  } @else {
    <div class="h-64 animate-pulse rounded-lg bg-superficie-alta"></div>
  }
</mat-card>
```

En el *dashboard*, la *page* añade `DiasSemanaCard` a sus `imports`, crea el *resource* (en su contexto de inyección: un campo de la clase) y se lo pasa a la tarjeta:

```typescript
// frontend/src/app/features/dashboard/pages/dashboard/dashboard.ts (extracto)
import { DiasSemanaCard } from '../../components/dias-semana/dias-semana';
import { DashboardApi } from '../../services/dashboard-api';
// …
  /** Módulo 85: la tarjeta del servicio de estadísticas, con su propio resource (si cae, solo cae ella). */
  protected readonly diasSemana = this.api.diasSemana(this.store.activoId);
```

```html
<!-- frontend/src/app/features/dashboard/pages/dashboard/dashboard.html (extracto): al final, dentro del @if (resumen.data(); as d) -->
  <!-- Módulo 85: del servicio de estadísticas, no de Django -->
  <section class="mt-6 grid gap-4 md:grid-cols-2">
    <app-dias-semana [datos]="diasSemana" />
  </section>
```

- **Su propia *request*** (`httpResource`), no dentro de la del *dashboard*. Si el servicio está caído, falla **esta** *request* y nada más.
- **El `httpResource` vive en el *service***, como todo el HTTP de la *feature*: `diasSemana(hogarId)` recibe un *signal* y devuelve el *resource*, que se vuelve a pedir solo cuando cambia el hogar. Sin hogar activo, la función devuelve `undefined` y el *resource* no pide nada: es la forma de `httpResource` de decir "todavía no" (con `activoId()!` pediría `/hogares/null/dias-semana`). Hoy el `hogarGuard` garantiza el hogar antes de entrar en la *page*; así no depende de eso. La tarjeta recibe un `Resource` de `@angular/core` (`hasValue()`, `value()`, `error()`): no importa nada de `@angular/common/http`, y en su test se le puede dar el *resource* real o uno hecho a mano.
- **`SIN_AVISO_ERROR`**: sin él, el *interceptor* de errores del módulo 80 sacaría el aviso global "Error inesperado" por un 502 del servicio, en mitad de una pantalla que funciona. Lo dice la tarjeta, en su sitio y con `role="status"`.

```typescript
// frontend/src/app/features/dashboard/components/dias-semana/dias-semana.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { Avisos } from '../../../../core/http/avisos';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import { DiasSemana } from '../../interfaces/dashboard.models';
import { DashboardApi } from '../../services/dashboard-api';
import { DiasSemanaCard } from './dias-semana';

describe('DiasSemanaCard (servicio de estadísticas, módulo 85)', () => {
  /** Como en el dashboard: el resource lo crea DashboardApi y la tarjeta lo recibe. */
  function montar() {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    const datos = TestBed.runInInjectionContext(() =>
      TestBed.inject(DashboardApi).diasSemana(signal(3)),
    );
    const fixture = TestBed.createComponent(DiasSemanaCard);
    fixture.componentRef.setInput('datos', datos);
    fixture.detectChanges();
    return { fixture, ctrl: TestBed.inject(HttpTestingController) };
  }

  it('pide los datos del hogar al servicio de estadísticas', async () => {
    const { fixture, ctrl } = montar();
    const datos: DiasSemana = {
      hogar_id: 3,
      ultimo_evento: '2026-10-21T22:43:52Z',
      desde: '2026-05-01',
      hasta: '2026-10-21',
      dias: [{ dia: 1, nombre: 'lunes', gasto_medio: '115.94' }],
    };
    ctrl.expectOne('/estadisticas/v1/hogares/3/dias-semana').flush(datos);
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toContain('servicio de estadísticas');
    ctrl.verify();
  });

  it('si el servicio está caído: la tarjeta lo dice y NO salta el aviso global', async () => {
    const { fixture, ctrl } = montar();
    const aviso = vi.spyOn(TestBed.inject(Avisos), 'error');
    ctrl
      .expectOne('/estadisticas/v1/hogares/3/dias-semana')
      .flush('Bad Gateway', { status: 502, statusText: 'Bad Gateway' }); // lo que responde Caddy
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toContain('no están disponibles');
    expect(aviso).not.toHaveBeenCalled(); // el resto de la app sigue como si nada
  });
});
```

Los E2E del módulo 82 prueban la aplicación de Django y no arrancan el servicio: sin más, cada E2E fallaría por el `502` en la consola (`vigilarConsola`). La *response* del servicio se **simula en el navegador** (`page.route`, un *mock*), y dos E2E nuevos prueban la tarjeta con el servicio "vivo" y "caído":

```typescript
// e2e/ayuda.ts
export async function entrar(page: Page, usuario = DEMO, estadisticas = simularEstadisticas) {
  await estadisticas(page);
  await page.goto('/login');
  // … (igual)
}

/**
 * El servicio de estadísticas (módulo 85) no se arranca en estos E2E, que prueban la aplicación de Django:
 * su respuesta se simula en el navegador. El servicio tiene sus propios tests (estadisticas/tests) y el
 * recorrido contra la producción levantada en local lo prueba de verdad, con Kafka.
 */
export async function simularEstadisticas(page: Page) {
  await page.route('**/estadisticas/v1/**', (r) =>
    r.fulfill({
      json: {
        hogar_id: 1,
        ultimo_evento: '2026-10-21T22:43:52Z',
        desde: '2026-05-01',
        hasta: '2026-10-21',
        dias: ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'].map(
          (nombre, i) => ({ dia: i + 1, nombre, gasto_medio: String(10 + i) }),
        ),
      },
    }),
  );
}

/** El servicio de estadísticas caído: Caddy responde 502. */
export async function estadisticasCaidas(page: Page) {
  await page.route('**/estadisticas/v1/**', (r) => r.fulfill({ status: 502, body: 'Bad Gateway' }));
}
```

```typescript
// frontend/e2e/estadisticas.spec.ts
import { expect, test } from '@playwright/test';

import { entrar, estadisticasCaidas } from './ayuda';

test('la tarjeta del servicio de estadísticas', async ({ page }) => {
  await entrar(page);
  const tarjeta = page.locator('app-dias-semana');
  await tarjeta.scrollIntoViewIfNeeded();
  await expect(
    tarjeta.getByRole('img', { name: /Gasto medio por día de la semana/ }),
  ).toBeVisible();
  await expect(tarjeta).toContainText('servicio de estadísticas');
});

test('con el servicio de estadísticas caído, el resto del dashboard funciona', async ({ page }) => {
  await entrar(page, undefined, estadisticasCaidas);
  await expect(page.getByRole('region', { name: 'Resumen' })).toBeVisible(); // lo que viene de Django
  const tarjeta = page.locator('app-dias-semana');
  await tarjeta.scrollIntoViewIfNeeded();
  await expect(tarjeta.getByRole('status')).toContainText('no están disponibles');
  await expect(page.locator('mat-snack-bar-container')).toHaveCount(0); // ni un aviso de error global
});
```

---

## 8. Una *trace* de Django a FastAPI

Con OpenTelemetry activo (módulo 84) en los cuatro procesos (`gastos-web`, `gastos-relay`, `estadisticas-consumidor` y `estadisticas-api`; este último no sale aquí porque no interviene en un `POST`), un `POST` de un movimiento es **una sola *trace*** aunque cruce dos servicios y Kafka:

```text
   inicio  servicio                 span                                                           duración
     0 ms  gastos-web               POST api/<str:version>/hogares/(?P<hogar_pk>\d+)/movimientos   547 ms
   431 ms  gastos-web               apply_async/finanzas.tasks.comprobar_presupuestos_tarea           92 ms
   571 ms  gastos-relay             publish gastos.movimientos                                         0,1 ms
  1195 ms  estadisticas-consumidor  process gastos.movimientos                                        17 ms
```

El camino del *context* (*context propagation*):

1. La *request* guarda en el *outbox* el `traceparent` de su *span* (`registro._traceparent()`).
2. El *relay* abre `publish gastos.movimientos` **como hijo de ese *context*** (aunque pasen segundos y sea otro proceso) y mete su propio `traceparent` en los *headers* del mensaje.
3. El *consumer* abre `process gastos.movimientos` como hijo del *span* de publicación (`propagate.extract(cabeceras)`).

Así se ve lo que tarda cada tramo. El `POST` termina a los 547 ms; el *relay* publica a los 571 ms y el *consumer* aplica el *event* a los 1.195 ms: **unos 0,6 s desde que el usuario recibe su *response*** hasta que el servicio tiene el dato (1,2 s desde que envió la *request*; el *relay* revisa el *outbox* cada 0,5 s y el *consumer* espera hasta 1 s a juntar un *batch*). Son dos parámetros que se pueden bajar (con más *queries* a PostgreSQL y más llamadas a Kafka) si hiciera falta.

```python
# estadisticas/estadisticas/telemetria.py
"""OpenTelemetry del servicio (módulo 85, sobre lo del 84). Apagado salvo con OTEL_ENABLED=true.

Mismas variables estándar que Django (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo
collector: en Grafana, una petición a Django y su procesamiento aquí aparecen en la misma traza.
"""

import logging
import os

logger = logging.getLogger(__name__)
_configurado = False


def activo() -> bool:
    return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}


def configurar(servicio: str, *, exportador=None) -> bool:
    """Trazas por OTLP. `exportador` solo para tests (uno en memoria)."""
    global _configurado
    if _configurado:
        return True
    if not (activo() or exportador):
        return False
    from opentelemetry import trace
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    proveedor = TracerProvider(resource=Resource.create({SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", servicio)}))
    if exportador:
        proveedor.add_span_processor(SimpleSpanProcessor(exportador))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        proveedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(proveedor)

    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    from .bd import motor

    # Un span por consulta, como psycopg en Django: en el motor síncrono (el consumidor) y en cada motor asíncrono que
    # se cree después (el de la API, en su lifespan: el instrumentor envuelve create_async_engine). skip_dep_check: la
    # 0.66b1 declara sqlalchemy < 2.1 y, sin él, avisa y no instrumenta nada; con la 2.1 funciona (test_trazas.py)
    SQLAlchemyInstrumentor().instrument(engine=motor(), skip_dep_check=True)
    _configurado = True
    logger.info("OpenTelemetry activo")
    return True


def instrumentar_api(app) -> None:
    """Un span por petición HTTP, que continúa la traza si la petición trae `traceparent`."""
    if _configurado:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="salud")
```

```python
# estadisticas/tests/test_trazas.py
"""La traza cruza de Django al servicio por la cabecera `traceparent` del mensaje (módulos 84 y 85)."""

import json

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from estadisticas import consumidor, telemetria


class MensajeFalso:
    """Lo que devuelve Consumer.consume(): solo los métodos que usa procesar_lote()."""

    def __init__(self, cabeceras, offset=0):
        self._cabeceras = cabeceras
        self._offset = offset

    def error(self):
        return None

    def topic(self):
        return "gastos.movimientos"

    def partition(self):
        return 1

    def offset(self):
        return self._offset

    def key(self):
        return b"7"

    def value(self):
        return json.dumps({"id": 7, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": "-1.00",
                           "categoria_id": None, "comercio_id": None, "origen": "manual"}).encode()  # fmt: skip

    def headers(self):
        return [(k, v.encode()) for k, v in self._cabeceras.items()]

    def timestamp(self):
        return (1, 1_792_620_000_000)


@pytest.fixture(scope="module")
def spans():
    exportador = InMemorySpanExporter()
    assert telemetria.configurar("estadisticas-test", exportador=exportador)
    return exportador


def test_el_span_de_procesar_cuelga_del_de_publicar(spans):
    traza, padre = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
    cabeceras = {"version": "1", "esquema": "1", "traceparent": f"00-{traza}-{padre}-01"}
    consumidor.procesar_lote([MensajeFalso(cabeceras, offset=41)])
    [span] = [s for s in spans.get_finished_spans() if s.name == "process gastos.movimientos"]
    assert f"{span.context.trace_id:032x}" == traza  # la misma traza que la petición a Django
    assert f"{span.parent.span_id:016x}" == padre  # hija del span de publicación del relay
    assert span.attributes["messaging.kafka.offset"] == 41
    assert span.attributes["estadisticas.resultado"] == "guardado"


def test_la_api_da_un_span_por_consulta(spans):
    """El motor asíncrono también: el instrumentor envolvió create_async_engine, y el lifespan lo llama después."""
    from fastapi.testclient import TestClient

    from estadisticas.api import app

    with TestClient(app) as cliente:  # el lifespan crea el motor ahora, con la telemetría ya configurada
        assert cliente.get("/estadisticas/v1/salud").status_code == 200
    consultas = [s.attributes.get("db.statement") for s in spans.get_finished_spans()]
    assert "SELECT 1" in consultas  # la de /salud, hecha con la AsyncSession
```

```bash
# como en el módulo 84, con estas variables en cada terminal (o en los .env)
export OTEL_ENABLED=true OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
OTEL_SERVICE_NAME=gastos-relay uv run python manage.py publicar_eventos                # en backend/
OTEL_SERVICE_NAME=estadisticas-consumidor uv run python -m estadisticas.consumidor    # en estadisticas/
OTEL_SERVICE_NAME=estadisticas-api uv run uvicorn estadisticas.api:app --host 0.0.0.0 --port 8100
```

---

## 9. Producción

En la misma VM, con el mismo `compose.prod.yaml` (módulo 83): siete servicios nuevos y un *volume*. Cuatro permanentes (`kafka`, `relay`, `estadisticas-api`, `estadisticas-consumidor`) y tres que hacen su tarea y terminan (`topics`, `estadisticas-bd`, `estadisticas-migrate`).

```yaml
# compose.prod.yaml (lo que añade el módulo 85)
# Módulo 85: el servicio de estadísticas (FastAPI). Su propia imagen, su propia base de datos (en el mismo
# PostgreSQL, con su propio usuario) y su propia configuración: no recibe el .env de Django.
x-estadisticas: &estadisticas
  image: ghcr.io/${GHCR_OWNER}/gastos-estadisticas:${VERSION:-latest}
  restart: unless-stopped
  environment: &estadisticas-entorno
    DATABASE_URL: postgresql+psycopg://estadisticas:${ESTADISTICAS_DB_PASSWORD}@db:5432/estadisticas
    KAFKA_BOOTSTRAP_SERVERS: kafka:9092
    JWT_PUBLIC_KEY: ${JWT_PUBLIC_KEY} # la pública de Django: con ella comprueba sus tokens
    PUBLICAR_DOCS: "false" # sin /estadisticas/docs ni openapi.json en producción (Django tampoco publica el suyo)
    OTEL_ENABLED: ${OTEL_ENABLED:-false}
    OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
    OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
  logging:
    driver: json-file
    options: { max-size: "10m", max-file: "3" }

services:
  # ── Módulo 85: eventos con Kafka ──
  topics: # crea los topics con su configuración (idempotente) y termina
    <<: *backend
    environment: { OTEL_SERVICE_NAME: gastos-topics }
    command: ["python", "manage.py", "crear_topics"]
    restart: "no"
    depends_on:
      kafka: { condition: service_healthy }

  relay: # outbox → Kafka. UNO solo: con dos, el orden de los eventos de un mismo movimiento no está garantizado
    <<: *backend
    environment: { OTEL_SERVICE_NAME: gastos-relay }
    command: ["python", "manage.py", "publicar_eventos"]
    depends_on:
      migrate: { condition: service_completed_successfully }
      topics: { condition: service_completed_successfully }
    stop_grace_period: 40s # termina el lote en curso (el flush espera hasta 30 s a Kafka)
    deploy:
      resources:
        limits: { memory: 256m }

  kafka:
    image: apache/kafka:4.3.2
    restart: unless-stopped
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      # En producción, una sola puerta: la red interna de Docker. Kafka no se publica a Internet.
      KAFKA_LISTENERS: INTERNA://:9092,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:9092
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:PLAINTEXT,CONTROLLER:PLAINTEXT
      KAFKA_INTER_BROKER_LISTENER_NAME: INTERNA
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
      KAFKA_LOG_DIRS: /var/lib/kafka/data
      # Memoria: la JVM, acotada. El resto lo usa Kafka a través de la caché de disco del sistema operativo
      KAFKA_HEAP_OPTS: -Xms384m -Xmx384m
    volumes: [kafkadata:/var/lib/kafka/data]
    expose: ["9092"]
    healthcheck:
      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092 > /dev/null"]
      interval: 30s
      timeout: 15s
      start_period: 30s
      retries: 5
    deploy:
      resources:
        limits: { memory: 1g }
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "3" }

  estadisticas-bd: # crea (si no existen) el usuario y la base de datos del servicio, y termina
    image: postgres:17
    restart: "no"
    environment:
      PGHOST: db
      PGUSER: ${POSTGRES_USER}
      PGPASSWORD: ${POSTGRES_PASSWORD}
      PGDATABASE: ${POSTGRES_DB}
      ESTADISTICAS_DB_PASSWORD: ${ESTADISTICAS_DB_PASSWORD}
    volumes: ["./infra/estadisticas-bd.sh:/estadisticas-bd.sh:ro"]
    command: ["sh", "/estadisticas-bd.sh"]
    depends_on:
      db: { condition: service_healthy }

  estadisticas-migrate:
    <<: *estadisticas
    environment:
      <<: *estadisticas-entorno
      OTEL_ENABLED: "false"
    command: ["alembic", "upgrade", "head"]
    restart: "no"
    depends_on:
      estadisticas-bd: { condition: service_completed_successfully }

  estadisticas-api:
    <<: *estadisticas
    environment:
      <<: *estadisticas-entorno
      OTEL_SERVICE_NAME: estadisticas-api
    expose: ["8000"]
    depends_on:
      estadisticas-migrate: { condition: service_completed_successfully }
    deploy:
      resources:
        limits: { memory: 256m }

  estadisticas-consumidor: # hasta 3 réplicas (una por partición de gastos.movimientos)
    <<: *estadisticas
    environment:
      <<: *estadisticas-entorno
      OTEL_SERVICE_NAME: estadisticas-consumidor
    command: ["python", "-m", "estadisticas.consumidor"]
    healthcheck:
      disable: true # el de la imagen es el de la API
    depends_on:
      estadisticas-migrate: { condition: service_completed_successfully }
      topics: { condition: service_completed_successfully }
    deploy:
      resources:
        limits: { memory: 256m }
  # … (los de los módulos 64-84)

volumes:
  kafkadata: # módulo 85
  # … (los de siempre)
```

```bash
#!/bin/sh
# infra/estadisticas-bd.sh — usuario y base de datos del servicio de estadísticas (módulo 85). Idempotente.
# Lo ejecuta el servicio estadisticas-bd de compose.prod.yaml con el usuario administrador de PostgreSQL.
# El servicio solo puede tocar SU base de datos: ni ve ni puede abrir la de Django.
set -eu
psql -v ON_ERROR_STOP=1 -v clave="$ESTADISTICAS_DB_PASSWORD" -v bd_django="$PGDATABASE" <<'SQL'
SELECT format('CREATE ROLE estadisticas LOGIN PASSWORD %L', :'clave')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'estadisticas') \gexec
-- La contraseña, siempre la del .env (por si se ha rotado)
SELECT format('ALTER ROLE estadisticas PASSWORD %L', :'clave') \gexec
SELECT 'CREATE DATABASE estadisticas OWNER estadisticas'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'estadisticas') \gexec
-- Por defecto, cualquier usuario puede CONECTARSE a cualquier base de datos (luego no ve las tablas sin
-- permisos, pero mejor que ni entre): solo el dueño de la de Django puede abrirla
SELECT format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', :'bd_django') \gexec
SQL
echo "Base de datos de estadísticas lista"
```

- **Kafka sin publicar puertos**: solo `expose`, en la red interna. Una única puerta (`INTERNA://kafka:9092`) porque fuera de Docker nadie lo usa. Kafka sin TLS ni *authentication* (`PLAINTEXT`) **solo** es aceptable así, dentro de una red privada de una sola máquina (§10).
- **`estadisticas-bd`** prepara el usuario y la base de datos del servicio con el usuario administrador, y se va. Es ***idempotent*** (`\gexec` con `WHERE NOT EXISTS`): se ejecuta en cada *deployment*. Los *scripts* de `docker-entrypoint-initdb.d` de la *image* de PostgreSQL no sirven: solo se ejecutan cuando el *volume* está **vacío**, y en la VM ya tiene los datos de *Gastos*.
- **`REVOKE CONNECT … FROM PUBLIC`**: por defecto **cualquier** usuario de PostgreSQL puede conectarse a cualquier base de datos (luego no ve las tablas sin *permissions*, pero mejor que ni entre). 🔎 Comprobado: `psql -U estadisticas -d gastos` → `User does not have CONNECT privilege`.
- **El servicio no recibe el `.env` de Django**: solo sus siete *environment variables* (`&estadisticas-entorno`). Si se compromete, no tiene la clave de R2, ni la de la IA, ni la `SECRET_KEY` de Django, ni la **privada** de los JWT: solo la pública, que sirve para comprobar una firma y no para hacer una (§5). Es lo que se gana con RS256 frente a una clave compartida.
- **Límites de memoria** para todo lo nuevo.

**Caddy** envía `/estadisticas/*` al servicio:

```text
# infra/Caddyfile (antes de la SPA)
	# Módulo 85: el servicio de estadísticas (FastAPI). Si está caído, Caddy responde 502 SOLO aquí: el resto
	# de la aplicación sigue funcionando (y la tarjeta de Angular dice "no disponible")
	handle /estadisticas/* {
		reverse_proxy estadisticas-api:8000
	}
```

El *proxy* **no depende** de `estadisticas-api` en el *compose*: si el servicio no arranca, *Gastos* se publica igual.

**El `.env` del servidor** gana cuatro variables. Las dos del JWT son imprescindibles: sin la privada, Django no firma; sin la pública, el servicio contesta 401 a todo (un `${JWT_PUBLIC_KEY}` vacío es un `str` válido para pydantic, así que no falla al arrancar):

```bash
# ── Eventos y servicio de estadísticas (módulo 85) ──
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
# Contraseña del usuario "estadisticas" de PostgreSQL (lo crea el servicio estadisticas-bd)
ESTADISTICAS_DB_PASSWORD=
# ── JWT con RS256 (§5): uv run python manage.py generar_clave_jwt ──
JWT_PRIVATE_KEY=   # solo Django
JWT_PUBLIC_KEY=    # para el servicio de estadísticas
```

(A partir del módulo 86, que se lee después del 88c, la configuración vive en `infra/entornos/` y `infra/secretos/`, sin `.env.example`.)

**El *deployment*** (`infra/desplegar.sh`) prepara lo nuevo antes de cambiar de versión:

```bash
SERVICIOS="web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor proxy"  # 85: relay y estadísticas
# …
$COMPOSE up -d db redis rabbitmq collector kafka   # collector: módulo 84; kafka: módulo 85
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
$COMPOSE run --rm topics                       # módulo 85: los topics (si ya existen, no hace nada)
$COMPOSE run --rm estadisticas-bd              # módulo 85: usuario y BD del servicio (idempotente)
$COMPOSE run --rm estadisticas-migrate         # módulo 85: migraciones de Alembic del servicio
```

**CI/CD**: `release.yml` construye una tercera *image* (`gastos-estadisticas`, arm64 y amd64) y copia `infra/estadisticas-bd.sh` al servidor; `ci.yml` gana un *job* `estadisticas` con PostgreSQL y Kafka como servicios de GitHub Actions (la configuración por defecto de la *image* de Kafka ya es un nodo KRaft en `localhost:9092`).

```dockerfile
# syntax=docker/dockerfile:1
# estadisticas/Dockerfile — una imagen para la API, el consumidor y las migraciones (módulo 85)
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

FROM python:3.13-slim AS runtime
RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Por capas, como el backend (módulo 64): las dependencias, que casi nunca cambian, y después el código
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app . /app
USER app
EXPOSE 8000
# Por defecto, la API. El consumidor y las migraciones usan la misma imagen con otro command (compose.prod.yaml)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/estadisticas/v1/salud', timeout=4)"
CMD ["uvicorn", "estadisticas.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers"]
```

**La primera vez** que despliegas este módulo, los datos que ya hay en producción no tienen *events*:

```bash
ssh gastos 'cd /opt/gastos && docker compose -f compose.prod.yaml exec web python manage.py publicar_estado'
```

**Copias de seguridad** (*backups*): la de PostgreSQL (módulo 67) cubre la base de datos de Django, que es **la *source of truth***. La del servicio no hace falta: se reconstruye desde Kafka (§6). Y si se perdiera también el *volume* de Kafka, `publicar_estado` lo vuelve a llenar desde Django.

> ⚠️ **Restaurar una copia de PostgreSQL no basta: hay que rehacer lo de detrás.** `pg_restore --clean` devuelve la secuencia de `eventos_eventopendiente` al valor de la copia, pero Kafka y la base de datos del servicio conservan versiones posteriores. Los cambios nuevos nacerían con versiones **más bajas** y el *consumer* los ignoraría (la versión solo se compara dentro de una misma fuente, §5), y los movimientos creados después de la copia seguirían sumando en las estadísticas sin su *tombstone*. Tras restaurar: borrar y recrear los *topics*, `estadisticas.reconstruir --si`, arrancar todo y `publicar_estado`. Es lo que hace `infra/staging-desde-produccion.sh` (lo verás en el ejercicio 2 del 86) y lo que dice el *runbook*. Buena pregunta de entrevista: «¿qué pasa con tus *projections* cuando restauras la *source of truth*?».

### Comprobado en local con las *images* oficiales

Las tres *images* construidas desde `python:3.13-slim`, `node:24-alpine` y `caddy:2.10-alpine`, y `compose.prod.yaml` con los *test doubles* del módulo 83 (ejercicio 4) para R2, el correo y la IA:

- `up -d --wait`: todos los servicios sanos en **58 s**; `topics`, `estadisticas-bd` y `estadisticas-migrate` terminan con código 0. `seed --movimientos 300` → el *relay* publica 319 *events* (300 movimientos, 18 nóminas y la membresía) → el *consumer* los aplica en ~1 s → `GET https://localhost/estadisticas/v1/hogares/1/tendencia` (a través de Caddy, con el JWT de Django) devuelve los totales. Sin token, 401.
- **Servicio de estadísticas caído** (`docker compose stop estadisticas-api`): el *dashboard* carga, Caddy responde 502 solo en `/estadisticas/`, la tarjeta dice "no están disponibles" y **no aparece ningún aviso global** (*snackbar*) (Playwright: `snackbar visible: 0`).
- **Kafka caído** (`docker compose stop kafka`): tres `POST` de movimientos responden 201 en 20–60 ms, como siempre; quedan 3 *events* en el *outbox*. Al arrancar Kafka, el *relay* los publica en 9 s y el gasto del mes en el servicio pasa de 362,00 a 392,00 €: los tres de 10 €.
- `estadisticas-bd`, `topics` y `estadisticas-migrate` repetidos: no hacen nada (*idempotent*).

**Memoria medida** (`docker stats`, en reposo): Kafka 337 MB, `estadisticas-api` 165 MB (2 procesos de uvicorn), `relay` 113 MB, `estadisticas-consumidor` 53 MB. **~670 MB más** en una VM de 12 GB.

---

## 10. Qué cambiaría en una empresa

Lo de este módulo es correcto y está probado, pero dimensionado para una VM. En una empresa con varios equipos:

| Aquí | En empresa | Por qué |
|---|---|---|
| 1 nodo KRaft, `replication.factor=1` | 3+ *brokers* (y 3 *controllers*), `replication.factor=3`, `min.insync.replicas=2`; o un servicio gestionado (*managed service*: Confluent Cloud, Amazon MSK (*Amazon Managed Streaming for Apache Kafka*), Aiven, Redpanda) | Un nodo es un punto único de fallo (*single point of failure*): si se pierde su disco, se pierde el histórico. Con `acks=all` + `min.insync.replicas=2`, un mensaje confirmado está en al menos dos máquinas |
| `PLAINTEXT` en una red privada | TLS + SASL (SCRAM u OAuth) y ACLs por topic y *consumer group*. Lo monta el módulo 121: Kafka con SASL/SCRAM, TLS y ACLs, un usuario por servicio (SASL, *Simple Authentication and Security Layer*; SCRAM, *Salted Challenge Response Authentication Mechanism*; ACL, *Access Control List*) | Que cada servicio solo pueda leer y escribir lo suyo |
| JSON + *header* `esquema` | **Schema Registry** con Avro, Protobuf o JSON Schema, y reglas de compatibilidad (`BACKWARD`…) | El registro **rechaza** un *producer* que rompe el contrato antes de que llegue a los *consumers* |
| *Outbox* + *relay* propio | **CDC** (*Change Data Capture*) con Debezium (lee el WAL de PostgreSQL y publica la tabla del *outbox*) | Sin *polling* ni código propio, y la misma garantía |
| Un *access* con dos audiencias (`gastos-api` y `gastos-estadisticas`) | Un token por audiencia: *token exchange* (RFC 8693) o un BFF que pide el de cada API | Un servicio comprometido (o un *log* suyo con la cabecera) no puede reutilizar el token contra la API principal |
| JWT RS256 con la clave pública en una variable de entorno | Un **JWKS** que el servicio descarga y cachea (lo hace el módulo 90), o un *gateway* que valida | Rotar la clave sin tocar la configuración de cada servicio: ven un `kid` nuevo y vuelven a pedir el JWKS |
| Mismo PostgreSQL, otra base de datos | Otra instancia (o un almacén pensado para analítica, un *data warehouse*: ClickHouse, BigQuery…) | Que una *query* pesada de estadísticas no frene a Django |
| Un *compose* | Kubernetes (o ECS, Nomad), con *autoscaling* de *consumers* por *lag* (KEDA) | Más *consumers* cuando crece el *lag*, hasta el número de *partitions* |
| Tests contra Kafka real | Además, ***contract tests*** (Pact o el propio Schema Registry) entre equipos | El equipo de Django sabe que va a romper a otro **antes** de desplegar |

Y *patterns* que aparecen en cuanto hay varios servicios que **escriben**: **sagas** (una operación repartida entre servicios, con acciones de compensación (*compensating actions*) si un paso falla), ***idempotency keys*** en las APIs, y **Kafka Streams / Flink** para procesar los *events* en *real-time* (*windows*, *joins* entre topics) en lugar de proyectarlos a una base de datos.

---

## 11. Lo que se comprobó

| Qué | Cómo | Resultado |
|---|---|---|
| *Events* en la misma *transaction* | `test_si_la_transaccion_falla_no_queda_evento` | Ni movimiento ni *event* |
| Cambios fuera de `atomic()` | `EVENTOS_EXIGIR_TRANSACCION` en toda la *suite* de Django de antes | Ninguna escritura fuera de una *transaction* (`POST`/`PATCH`/`DELETE` de movimientos incluidos) |
| Cambios en bloque | Tests de importar, deshacer, recategorizar y borrar categoría | Todos publican, también el `SET_NULL` de borrar una categoría |
| Orden por *key* | 60 mensajes (20 movimientos × 3 versiones) en 3 *partitions* contra Kafka real | Siempre la última versión |
| *Idempotency* | Duplicados y versiones viejas, en tests | "ignorado" y sin cambios (con `RETURNING`: `rowcount` da -1) |
| No perder mensajes si falla la BD | Dos fallos simulados en el *consumer* | 10 de 10; sin rebobinar, se perderían |
| Reconstruir | `reconstruir` + *consumer* | La misma *projection* desde el *offset* 0 |
| *Projection* = Django | 2.018 movimientos, totales mensuales | Idénticos al céntimo |
| Una *trace* *end-to-end* | Tempo, con los cuatro procesos | web → *relay* → *consumer*: ~0,6 s desde la *response* del `POST` |
| Aislamiento entre tests y desarrollo | Cada test con su topic temporal (`topic_temporal`) | Ningún test escribe en los topics de desarrollo |
| Producción | `compose.prod.yaml` con las *images* oficiales | Sano en 58 s; servicio caído y Kafka caído sin afectar a *Gastos* |
| Tests | Django, servicio, Angular, E2E | 181 + 29 + 13 + 9, en verde (con los ejercicios: 183 + 35) |

---

## ✅ Resultado del módulo

*Gastos* publica lo que pasa: cada cambio de un movimiento o de una membresía sale a Kafka **sin perderse** (*outbox* en la misma *transaction*) y **en orden** (*key* = id). Un *microservice* en FastAPI, con su propia base de datos, lo consume **sin duplicar** (*idempotent* por versión), **sin saltarse nada** (*offsets* confirmados después de la base de datos, rebobinado tras un fallo) y puede **reconstruirse** entero desde los *compacted topics*. Angular le pide datos con el mismo JWT y, si está caído, solo se apaga su tarjeta. Una *request* se sigue en Grafana de Django a FastAPI. Y en producción son siete servicios más en la misma VM (cuatro permanentes, ~670 MB), sin publicar Kafka a Internet. Y con las trampas típicas cubiertas por tests: escrituras fuera de una *transaction*, borrados en bloque que no emiten *signals*, un `rowcount` que no dice la verdad, mensajes perdidos tras un fallo y tests que escriben donde no deben.

## ❌ Errores típicos

- **Publicar en Kafka desde la *view*** (*dual write*): un *event* sin cambio o un cambio sin *event*, según qué falle primero.
- **Creer que los *signals* lo ven todo**: `bulk_create`, `update()` y `on_delete=SET_NULL` no emiten `post_save`.
- **El *outbox* fuera de la *transaction***: sin `transaction.atomic()`, el cambio y el *event* son dos *commits*.
- ***Consumers* no *idempotent***: con "al menos una vez" (*at-least-once*), un contador que suma en cada mensaje cuenta de más.
- **Confirmar el *offset* antes de guardar** (o el *autocommit* de librdkafka): un fallo en medio y el mensaje se da por leído sin haberse aplicado.
- **Seguir consumiendo tras un fallo sin rebobinar**: el siguiente `consume()` continúa después del *batch* fallido.
- **Esperar orden entre *keys* o entre *partitions***: Kafka solo ordena dentro de una *partition*.
- **Elegir mal las *partitions***: no se pueden reducir, y aumentarlas cambia la *partition* de cada *key*.
- **Topics con *retention* por tiempo para reconstruir**: con `delete` y 7 días, reconstruir solo recupera una semana.
- **El servicio leyendo la base de datos de Django**: ya no son dos servicios, y cualquier *migration* lo rompe.
- **Mandar todo en el *event***: conceptos, notas, emails… copiados en Kafka y en otra base de datos.
- **`jwt.decode()` sin `algorithms`**: la puerta al token sin firma.
- **Un *endpoint* `async def` que llama a código bloqueante** (una `Session` normal, `requests`): el *event loop* se para y las peticiones van de una en una (§6).
- **Crear el motor asíncrono al importar el módulo**: queda atado al primer *event loop* que lo usa, y los tests no lo pueden cambiar. Se crea en el *lifespan*.
- **Un mensaje que nunca se puede aplicar**, reintentado para siempre: la *partition* entera se atasca (ejercicio 3).
- **Tests que escriben en los topics de desarrollo**.

## 🏋️ Ejercicio

Cinco mejoras de **operación**: lo que hace falta para dormir tranquilo con Kafka en producción. Cada una con su test.

1. **El *outbox* atascado.** Si el *relay* se para, Django sigue funcionando y los *events* se acumulan en silencio. Publica dos *metrics* (cuántos *events* sin publicar y cuántos segundos lleva esperando el más antiguo) y una *alert* de Grafana si el más antiguo pasa de 5 minutos. Pista: ¿desde qué proceso las exportarías para que sigan llegando con el *relay* caído?
2. **El retraso del *consumer* (*consumer lag*).** El *lag* de `kafka-consumer-groups.sh`, como *metric* de Prometheus y con *alert*. Pista: igual que antes, ¿quién lo mide si el *consumer* está muerto?
3. **Mensajes venenosos (*poison messages*).** Publica a mano en `gastos.movimientos` un mensaje con JSON roto, en la misma *partition* que otros buenos, y mira qué hace el *consumer*. Haz que lo **aparque** en otro topic (con el error y su origen) y siga, sin perder los fallos pasajeros (*transient errors*: PostgreSQL caído), que se tienen que reintentar. Mide lo que cuesta tu solución con 20.000 mensajes.
4. **Un dato que el servicio ignoraba.** Los mensajes llevan `revisado` desde el principio, pero la *projection* no lo guarda. Añade la columna (con su *migration* de Alembic) y un *endpoint* "pendiente de revisar por mes". ¿Qué pasa con las filas que ya existían? Arréglalo sin tocar Django.
5. **Varios *consumers*.** Arranca dos *consumers* del mismo grupo y comprueba cómo se reparten las *partitions*; para uno y mira qué pasa. ¿Cuántos *consumers* útiles caben? ¿Y en producción, cómo lo harías?

<details>
<summary>Solución</summary>

### 1. El *outbox* atascado

Dos *observable gauges* (como los tickets atascados del módulo 84): el SDK los **lee** cuando exporta. No los exporta el *relay*: con el *relay* caído es justo cuando hacen falta, y un proceso muerto no exporta nada. Los exporta **un solo proceso que no es el *relay***: Beat en producción (`metricas_globales()`, la misma regla que las *metrics* del sistema del módulo 84, ejercicio 2). En Grafana, `max()`, por si un *deployment* deja dos a la vez.

```python
# backend/eventos/metricas.py
"""Módulo 85, ejercicio 1: el outbox atascado como métrica, para que Grafana avise.

Si el relay se para (o Kafka no responde), Django sigue funcionando y los eventos se acumulan en silencio.
La proyección se queda atrás y nadie lo nota hasta que alguien mira las estadísticas. Con estas dos
métricas, Grafana avisa en minutos.

No las exporta el relay: con el relay caído es justo cuando más falta hace el dato, y un proceso muerto no
exporta nada. Las exporta un solo proceso que no es el relay (Beat en producción, METRICAS_GLOBALES, módulo
84). En Grafana, max() y no sum(), por si un despliegue deja dos a la vez.
"""

from django.db import connection
from django.db.models import Count, Min
from django.utils import timezone
from opentelemetry import metrics
from opentelemetry.instrumentation.utils import suppress_instrumentation
from opentelemetry.metrics import Observation

from core import telemetria

from .models import EventoPendiente


def estado_outbox() -> tuple[int, float]:
    """(cuántos eventos sin publicar, segundos que lleva esperando el más antiguo)."""
    datos = EventoPendiente.objects.filter(publicado__isnull=True).aggregate(n=Count("id"), mas_antiguo=Min("creado"))
    edad = (timezone.now() - datos["mas_antiguo"]).total_seconds() if datos["mas_antiguo"] else 0.0
    return datos["n"], edad


def _observar(indice: int):
    """Callback para el SDK. Cada métrica hace su consulta (una vez por minuto: cuesta nada) en vez de
    compartir una caché, que dependería del orden en que el SDK las lee."""

    def callback(_opciones):
        try:
            with suppress_instrumentation():  # una consulta por minuto: sin traza propia en Tempo
                valor = estado_outbox()[indice]
            yield Observation(valor)
        except Exception:  # sin base de datos no hay dato: un hueco en la gráfica, no un 0 falso
            return
        finally:
            if not connection.in_atomic_block:  # mismo motivo que en tickets/metricas.py (módulo 84)
                with suppress_instrumentation():
                    connection.close()

    return callback


def registrar() -> None:
    if not telemetria.metricas_globales():  # un solo proceso las exporta (Beat, en producción; módulo 84)
        return
    medidor = metrics.get_meter("gastos.eventos")
    medidor.create_observable_gauge(
        "gastos.eventos.pendientes",
        callbacks=[_observar(0)],
        unit="{evento}",
        description="Eventos del outbox que aún no se han publicado en Kafka",
    )
    medidor.create_observable_gauge(
        "gastos.eventos.antiguedad",
        callbacks=[_observar(1)],
        unit="s",
        description="Segundos que lleva esperando el evento sin publicar más antiguo (0 si no hay)",
    )
```

```python
# backend/eventos/apps.py
    def ready(self):
        from . import metricas, receptores  # noqa: F401  (receptores: registra las señales)

        metricas.registrar()  # ejercicio 1: sin OpenTelemetry activo, el SDK nunca llama a los callbacks
```

```python
# backend/eventos/tests/test_metricas.py
"""Módulo 85, ejercicio 1: las métricas del outbox."""

from datetime import timedelta

import pytest
from django.utils import timezone

from eventos.models import EventoPendiente

pytestmark = pytest.mark.django_db


def test_sin_pendientes_es_cero(telemetria):
    EventoPendiente.objects.all().delete()
    assert telemetria.metrica("gastos.eventos.pendientes") == {(): 0}
    assert telemetria.metrica("gastos.eventos.antiguedad") == {(): 0}


def test_cuenta_los_no_publicados_y_la_edad_del_mas_antiguo(telemetria):
    EventoPendiente.objects.all().delete()
    ahora = timezone.now()
    viejo = EventoPendiente.objects.create(topic="t", clave="1", tipo="x", valor=None)
    EventoPendiente.objects.create(topic="t", clave="2", tipo="x", valor=None)
    EventoPendiente.objects.create(topic="t", clave="3", tipo="x", valor=None, publicado=ahora)  # ya salió
    EventoPendiente.objects.filter(pk=viejo.pk).update(creado=ahora - timedelta(minutes=10))
    assert telemetria.metrica("gastos.eventos.pendientes") == {(): 2}
    [edad] = telemetria.metrica("gastos.eventos.antiguedad").values()
    assert 599 < edad < 660
```

```yaml
# infra/observabilidad/grafana/provisioning/alerting/reglas.yaml (grupo gastos-negocio)
      # Módulo 85, ejercicio 1: el relay del outbox está parado (o Kafka no responde)
      - uid: outbox-atascado
        title: Eventos sin publicar en Kafka
        condition: C
        for: 5m
        annotations:
          summary: "Hay eventos esperando desde hace {{ $values.A }} s: las estadísticas se están quedando atrás"
          description: "¿Está vivo el relay (docker compose ps relay)? ¿Responde Kafka? Los eventos no se pierden: salen al volver"
        labels: { severidad: aviso }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 300, to: 0 }
            datasourceUid: prometheus
            model:
              expr: max(gastos_eventos_antiguedad_seconds)
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [300] } }] }
```

🔎 Comprobado con el *stack* del módulo 84: con el *relay* parado y tres `POST`, Prometheus recibe `max(gastos_eventos_pendientes) = 3` y `gastos_eventos_antiguedad_seconds = 22`; al arrancar el *relay*, `0`. El nombre en Prometheus sale de la unidad: `s` → sufijo `_seconds`; `{evento}` → sin sufijo.

### 2. El retraso del *consumer* (*consumer lag*)

*Lag* = último *offset* de cada *partition* (*high watermark*) − último confirmado por el grupo. Se mide con `AdminClient` **desde la API**, no desde el *consumer*: si el *consumer* se muere, el *lag* crece y alguien tiene que verlo.

```python
# estadisticas/estadisticas/retraso.py
"""Módulo 85, ejercicio 2: el retraso del consumidor (lag), medido DESDE FUERA del consumidor.

Retraso de una partición = último offset escrito (high watermark) − último offset confirmado por el grupo.
Lo mide la API, no el consumidor: si el consumidor se cae, es justo cuando el retraso crece, y un
consumidor muerto no puede contar nada. Es lo mismo que enseña `kafka-consumer-groups.sh --describe`.
"""

import logging

from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition
from confluent_kafka.admin import AdminClient, OffsetSpec

from .ajustes import ajustes

logger = logging.getLogger(__name__)


def retraso(timeout: float = 5) -> dict[str, int]:
    """{topic: mensajes pendientes de procesar por el grupo}, sumando sus particiones."""
    a = ajustes()
    admin = AdminClient({"bootstrap.servers": a.kafka_bootstrap_servers})
    topics = [a.topic_movimientos, a.topic_membresias]

    grupo = ConsumerGroupTopicPartitions(a.kafka_grupo)
    confirmados = {
        (tp.topic, tp.partition): tp.offset
        for tp in admin.list_consumer_group_offsets([grupo], request_timeout=timeout)[a.kafka_grupo]
        .result()
        .topic_partitions
    }
    meta = admin.list_topics(timeout=timeout).topics
    particiones = [TopicPartition(t, p) for t in topics for p in meta[t].partitions]
    finales = admin.list_offsets({tp: OffsetSpec.latest() for tp in particiones}, request_timeout=timeout)
    iniciales = admin.list_offsets({tp: OffsetSpec.earliest() for tp in particiones}, request_timeout=timeout)

    resultado = dict.fromkeys(topics, 0)
    for tp, futuro in finales.items():
        fin = futuro.result().offset
        # Sin offset confirmado (grupo nuevo o tras reconstruir), todo lo que queda en el topic está pendiente
        confirmado = confirmados.get((tp.topic, tp.partition), -1)
        desde = confirmado if confirmado >= 0 else iniciales[tp].result().offset
        resultado[tp.topic] += max(fin - desde, 0)
    return resultado


def registrar_metrica() -> None:
    """Un gauge observable: el SDK lo lee al exportar (cada OTEL_METRIC_EXPORT_INTERVAL ms)."""
    from opentelemetry import metrics
    from opentelemetry.metrics import Observation

    def observar(_opciones):
        try:
            for topic, pendientes in retraso(timeout=3).items():
                yield Observation(pendientes, {"topic": topic})
        except Exception:  # Kafka caído: sin dato, un hueco en la gráfica y no un 0 falso (ya avisa outbox-atascado)
            logger.warning("No se pudo medir el retraso del consumidor", exc_info=True)

    metrics.get_meter("estadisticas").create_observable_gauge(
        "estadisticas.consumidor.retraso",
        callbacks=[observar],
        unit="{mensaje}",
        description="Mensajes de Kafka que el consumidor de estadísticas aún no ha procesado",
    )
```

```python
# estadisticas/estadisticas/api.py
if telemetria.configurar("estadisticas-api"):
    from .retraso import registrar_metrica

    registrar_metrica()  # ejercicio 2: el retraso del consumidor, medido desde la API
```

`telemetria.configurar()` gana un `MeterProvider` (en el cuerpo del módulo el servicio solo exportaba *traces*):

```python
# estadisticas/estadisticas/telemetria.py
"""OpenTelemetry del servicio (módulo 85, sobre lo del 84). Apagado salvo con OTEL_ENABLED=true.

Mismas variables estándar que Django (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo
collector: en Grafana, una petición a Django y su procesamiento aquí aparecen en la misma traza.
"""

import logging
import os

logger = logging.getLogger(__name__)
_configurado = False


def activo() -> bool:
    return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}


def configurar(servicio: str, *, exportador=None, lector_metricas=None) -> bool:
    """Trazas y métricas por OTLP. `exportador` y `lector_metricas` solo para tests (en memoria)."""
    global _configurado
    if _configurado:
        return True
    if not (activo() or exportador):
        return False
    from opentelemetry import trace
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    proveedor = TracerProvider(resource=Resource.create({SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", servicio)}))
    if exportador:
        proveedor.add_span_processor(SimpleSpanProcessor(exportador))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        proveedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(proveedor)

    # Métricas (ejercicio 2): se agregan en memoria y se envían cada OTEL_METRIC_EXPORT_INTERVAL ms
    from opentelemetry import metrics
    from opentelemetry.sdk.metrics import MeterProvider

    if lector_metricas is None and not exportador:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

        lector_metricas = PeriodicExportingMetricReader(OTLPMetricExporter())
    if lector_metricas is not None:
        metrics.set_meter_provider(MeterProvider(resource=proveedor.resource, metric_readers=[lector_metricas]))

    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    from .bd import motor

    # Un span por consulta, como psycopg en Django: en el motor síncrono (el consumidor) y en cada motor asíncrono que
    # se cree después (el de la API, en su lifespan: el instrumentor envuelve create_async_engine). skip_dep_check: la
    # 0.66b1 declara sqlalchemy < 2.1 y, sin él, avisa y no instrumenta nada; con la 2.1 funciona (test_trazas.py)
    SQLAlchemyInstrumentor().instrument(engine=motor(), skip_dep_check=True)
    _configurado = True
    logger.info("OpenTelemetry activo")
    return True


def instrumentar_api(app) -> None:
    """Un span por petición HTTP, que continúa la traza si la petición trae `traceparent`."""
    if _configurado:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="salud")
```

```python
# tests/test_consumidor.py
def test_retraso(topics):
    from estadisticas.retraso import retraso

    publicar(topics, [(pk, "-1.00", pk) for pk in range(1, 8)])
    assert retraso()[topics] == 7  # nadie ha leído aún: todo pendiente
    parar = en_marcha()
    try:
        assert esperar(lambda: retraso()[topics] == 0)  # el consumidor ha confirmado hasta el final
    finally:
        parar()
    publicar(topics, [(99, "-1.00", 99)])  # con el consumidor parado, el retraso crece
    assert retraso()[topics] == 1
```

```yaml
# infra/observabilidad/grafana/provisioning/alerting/reglas.yaml (grupo gastos-negocio)
      # Módulo 85, ejercicio 2: el consumidor de estadísticas no da abasto (o está parado)
      - uid: estadisticas-retraso
        title: El servicio de estadísticas va con retraso
        condition: C
        for: 10m
        annotations:
          summary: "{{ $values.A }} mensajes de Kafka sin procesar desde hace más de 10 minutos"
          description: "¿Está vivo estadisticas-consumidor? Mira sus logs (mensajes aparcados, PostgreSQL) y el grupo en Kafka"
        labels: { severidad: aviso }
        noDataState: OK # sin dato = Kafka caído o la API sin arrancar: con Kafka caído ya avisa outbox-atascado
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 300, to: 0 }
            datasourceUid: prometheus
            model:
              expr: sum(estadisticas_consumidor_retraso)
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [100] } }] }
```

🔎 Comprobado: tras publicar 3 *events* con el *consumer* parado, Prometheus muestra `estadisticas_consumidor_retraso{topic="gastos.movimientos"} = 3` y `0` para `gastos.membresias`.

### 3. Mensajes venenosos (*poison messages*)

Lo que pasa sin hacer nada: el mensaje falla, la *transaction* se deshace, el *consumer* rebobina (§6)… y vuelve a fallar, para siempre. **Toda la *partition* se atasca**: los mensajes buenos que van detrás no se aplican nunca. (Comprobado: el test de abajo, con la lista `VENENOSOS` vacía, se queda esperando el último mensaje hasta el *timeout*.)

La solución separa dos tipos de fallo:

- **Venenoso** (`ValueError` —incluido el JSON roto—, `KeyError`, `TypeError`, un importe imposible, `DataError`, `IntegrityError`): **nunca** se va a poder aplicar. Se aparca en `estadisticas.aparcados` con el error y su origen (topic/*partition*/*offset*), y se sigue.
- **Pasajero** (*transient*; `OperationalError`: PostgreSQL caído): se reintenta, como antes.

La opción obvia, un **SAVEPOINT por mensaje** (para poder deshacer solo el malo), cuesta: **20.000 mensajes en 34 s, frente a 21 s sin él** (+60 %). Por eso la solución aplica el *batch* entero de una vez (lo normal) y **solo si hay un venenoso** lo repite con un SAVEPOINT por mensaje: 21 s.

```python
# estadisticas/estadisticas/ajustes.py
    topic_dlq: str = "estadisticas.aparcados"  # ejercicio 3: mensajes que no se pueden aplicar
```

El topic de aparcados lo crea `crear_topics`, como los demás (§5): el *consumer* lee y escribe, pero no crea topics. Al arrancar, solo comprueba que existe.

```python
# backend/eventos/topics.py, en TOPICS (ejercicio 3)
    # Los mensajes que estadísticas no puede aplicar (su dead letter queue, topic_dlq en estadisticas/ajustes.py;
    # módulo 85, ejercicio 3). Es suyo, pero lo crea crear_topics, como todos: el consumidor solo comprueba al
    # arrancar que existe. Se guardan 30 días: da tiempo a arreglar lo que falla y reintentarlos
    "estadisticas.aparcados": {"particiones": 1, "config": {"retention.ms": str(30 * 24 * 3600 * 1000)}},
```

```bash
uv run python manage.py crear_topics     # (en backend/) crea estadisticas.aparcados; los demás ya existen
```

```python
# estadisticas/estadisticas/consumidor.py (sustituye a procesar_lote(); los imports nuevos:
# Producer, DataError, IntegrityError)
# ── Ejercicio 3: mensajes venenosos → topic de "aparcados" (dead letter queue) ──
# Un mensaje que NUNCA se va a poder aplicar (JSON roto, un importe "abc", falta un campo) bloquearía su
# partición para siempre: falla, se rebobina, vuelve a fallar… Se aparca en otro topic, con el error, y se
# sigue. Los fallos PASAJEROS (PostgreSQL caído: OperationalError) no son venenosos: esos se reintentan.
VENENOSOS = (ValueError, KeyError, TypeError, ArithmeticError, DataError, IntegrityError)
_productor: Producer | None = None


_fallos_dlq: list[KafkaError] = []  # las entregas al topic de aparcados que han fallado


def _entregado(error, _mensaje) -> None:
    if error is not None:  # demasiado grande, sin permiso, el topic borrado…: flush() no lo cuenta
        _fallos_dlq.append(error)


def _productor_dlq() -> Producer:
    global _productor
    if _productor is None:
        _productor = Producer({"bootstrap.servers": ajustes().kafka_bootstrap_servers, "enable.idempotence": True})
    return _productor


def comprobar_dlq(consumidor: Consumer) -> None:
    """El topic de aparcados lo crea `manage.py crear_topics` (Django), con los demás: el consumidor lee y escribe,
    pero no crea topics. Si falta, mejor no arrancar que descubrirlo al aparcar el primer mensaje."""
    topic = ajustes().topic_dlq
    meta = consumidor.list_topics(topic, timeout=10).topics[topic]
    if meta.error is not None:  # UNKNOWN_TOPIC_OR_PART: no existe
        raise RuntimeError(f"Falta el topic {topic}: créalo con `manage.py crear_topics` ({meta.error})")


def _aparcar(msg, error: Exception) -> None:
    cabeceras = list(msg.headers() or []) + [
        ("error", repr(error)[:500].encode()),
        ("origen", f"{msg.topic()}/{msg.partition()}/{msg.offset()}".encode()),
    ]
    _productor_dlq().produce(
        ajustes().topic_dlq, key=msg.key(), value=msg.value(), headers=cabeceras, on_delivery=_entregado
    )
    logger.error("Mensaje aparcado %s/%s/%s: %r", msg.topic(), msg.partition(), msg.offset(), error)


class _HayVenenosos(Exception):
    pass


def procesar_lote(mensajes) -> int:
    """Aplica un lote en una transacción. Devuelve cuántos mensajes válidos había.

    Primero, el lote entero de una vez (lo normal: rápido). Solo si algún mensaje es venenoso, se repite el
    lote mensaje a mensaje con un SAVEPOINT cada uno, para aparcar los malos y aplicar los buenos. Medido con
    20.000 mensajes: con SAVEPOINT siempre, 34 s; así, 21 s (el SAVEPOINT por mensaje cuesta un 60 %).
    """
    validos = [m for m in mensajes if not m.error()]
    try:
        _aplicar(validos, con_cuidado=False)
    except _HayVenenosos:
        _aplicar(validos, con_cuidado=True)  # la transacción anterior se deshizo entera: no queda nada a medias
    return len(validos)


def _aplicar(validos, *, con_cuidado: bool) -> None:
    progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
    aparcados = 0
    with sesion() as s, s.begin():
        for msg in validos:
            cabeceras = _cabeceras(msg)
            # Una clave que no es UTF-8 no puede lanzar aquí, fuera del try: el lote se rebobinaría sin fin. Con
            # "replace", aplicar() la recibe ilegible, no la puede interpretar y el mensaje se aparca
            clave = (msg.key() or b"").decode(errors="replace")
            # Este span cuelga del de publicación del relay, que cuelga de la petición que hizo el cambio
            with tracer.start_as_current_span(
                f"process {msg.topic()}",
                context=propagate.extract(cabeceras),
                kind=SpanKind.CONSUMER,
                attributes={
                    "messaging.system": "kafka",
                    "messaging.operation.type": "process",
                    "messaging.destination.name": msg.topic(),
                    "messaging.destination.partition.id": str(msg.partition()),
                    "messaging.kafka.offset": msg.offset(),
                    "messaging.kafka.message.key": clave,
                },
            ) as span:
                if not con_cuidado:
                    try:
                        resultado = aplicar(s, msg.topic(), clave, msg.value(), cabeceras)
                    except VENENOSOS as e:
                        raise _HayVenenosos from e  # deshace el lote y se repite con cuidado
                else:
                    try:
                        with s.begin_nested():  # SAVEPOINT: si este mensaje falla, se deshace solo él
                            resultado = aplicar(s, msg.topic(), clave, msg.value(), cabeceras)
                    except VENENOSOS as e:
                        _aparcar(msg, e)
                        aparcados += 1
                        resultado = "aparcado"
                span.set_attribute("estadisticas.resultado", resultado)
            _tipo, marca_ms = msg.timestamp()
            progreso[(msg.topic(), msg.partition())] = (msg.offset(), datetime.fromtimestamp(marca_ms / 1000, UTC))
        for (topic, particion), (offset, marca) in progreso.items():
            fila = insert(Progreso).values(topic=topic, particion=particion, offset=offset, marca=marca)
            s.execute(fila.on_conflict_do_update(index_elements=["topic", "particion"], set_=fila.excluded))
        # Antes de confirmar nada: los aparcados tienen que estar a salvo en Kafka. Si no, excepción → el
        # lote se repite (y quizá se aparquen dos veces: mejor eso que perder el mensaje)
        # flush() devuelve cuántos quedan EN COLA: una entrega que termina con error sale de la cola y solo la
        # cuenta su on_delivery (_entregado)
        if aparcados and (_productor_dlq().flush(10) or _fallos_dlq):
            _fallos_dlq.clear()
            raise RuntimeError("No se pudieron guardar los mensajes aparcados")


def ejecutar(parar: threading.Event, consumidor: Consumer | None = None) -> None:
    a = ajustes()
    consumidor = consumidor or crear_consumidor()
    comprobar_dlq(consumidor)  # ← nuevo: sin él, un mensaje venenoso no tendría dónde ir
    consumidor.subscribe([a.topic_movimientos, a.topic_membresias])
    # … (igual)
# y _cabeceras(), sin lanzar por lo mismo: {k: v.decode(errors="replace") for k, v in (msg.headers() or [])}
```

En los tests, el de aparcados también es de usar y tirar (un test nunca escribe en los topics de desarrollo), y la *fixture* `topics` lo crea, como `crear_topics`:

```diff
--- estadisticas/tests/test_consumidor.py   (§6)
+++ estadisticas/tests/test_consumidor.py   (ejercicio 3)
@@ def topics(monkeypatch):
     movs, membs = f"test.movimientos.{sufijo}", f"test.membresias.{sufijo}"
-    for f in admin.create_topics([NewTopic(movs, 3, 1), NewTopic(membs, 1, 1)]).values():
+    dlq = f"test.aparcados.{sufijo}"  # el consumidor no lo crea: solo comprueba que existe (como crear_topics)
+    for f in admin.create_topics([NewTopic(movs, 3, 1), NewTopic(membs, 1, 1), NewTopic(dlq, 1, 1)]).values():
         f.result()
     a = ajustes()
     monkeypatch.setattr(a, "topic_movimientos", movs)
     monkeypatch.setattr(a, "topic_membresias", membs)
     monkeypatch.setattr(a, "kafka_grupo", f"test-{sufijo}")
+    monkeypatch.setattr(a, "topic_dlq", dlq)
     yield movs
-    for f in admin.delete_topics([movs, membs]).values():
+    for f in admin.delete_topics([movs, membs, dlq]).values():
         f.result()
```

```python
# tests/test_consumidor.py
def test_un_mensaje_venenoso_se_aparca_y_no_bloquea_la_particion(topics):
    from confluent_kafka import Consumer, Producer

    p = Producer({"bootstrap.servers": "localhost:9092"})
    cab = [("version", "1"), ("esquema", "1")]
    publicar(topics, [(1, "-1.00", 1)])
    p.produce(topics, key=b"1", value=b"{esto no es JSON", headers=cab)  # misma clave → misma partición
    p.produce(topics, key=b"1", value=json.dumps({"id": 1, "importe": "abc"}).encode(), headers=cab)
    p.flush(10)
    publicar(topics, [(1, "-3.00", 5)])  # detrás de los venenosos, en la misma partición

    parar = en_marcha()
    try:
        assert esperar(lambda: str(filas().get(1)) == "-3.00")  # el último llega: la partición no se atasca
    finally:
        parar()

    c = Consumer({"bootstrap.servers": "localhost:9092", "group.id": f"lector-{uuid.uuid4()}",
                  "auto.offset.reset": "earliest"})  # fmt: skip
    c.subscribe([ajustes().topic_dlq])
    aparcados = []
    limite = time.monotonic() + 20
    while len(aparcados) < 2 and time.monotonic() < limite:
        m = c.poll(1)
        if m is not None and not m.error():
            aparcados.append(dict(m.headers()))
    c.close()
    assert [h["error"].decode().split("(")[0] for h in aparcados] == ["JSONDecodeError", "KeyError"]
    assert all(h["origen"].decode().startswith(topics) for h in aparcados)  # topic/partición/offset de origen
```

Para revisar lo aparcado:

```bash
$K/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic estadisticas.aparcados \
  --from-beginning --formatter-property print.headers=true
# version:1,esquema:1,error:JSONDecodeError('Expecting property name enclosed in double quotes: line 1 column 2 (char 1)'),origen:gastos.movimientos/2/662	{esto no es JSON
```

Una vez corregido el problema (un *bug* del *producer*, normalmente), se pueden volver a publicar en el topic original con un pequeño *script*. `EsquemaDesconocido` **no** se aparca a propósito: no es un mensaje roto sino uno que este servicio aún no sabe leer, y aparcarlo sería perderlo en silencio.

### 4. Un dato que el servicio ignoraba

```python
# estadisticas/estadisticas/bd.py — Movimiento
    # Ejercicio 4: venía en los mensajes desde el principio, pero el servicio lo ignoraba. Las filas que ya
    # existen reciben True; para que sean correctas hay que RECONSTRUIR desde los topics (reconstruir.py)
    revisado: Mapped[bool] = mapped_column(Boolean, server_default=true())
```

```python
# estadisticas/estadisticas/proyeccion.py — _movimiento()
        "revisado": datos.get("revisado", True),  # .get: los mensajes antiguos sin el campo siguen valiendo
```

```bash
uv run alembic revision --autogenerate -m "revisado" --rev-id 0002 && uv run alembic upgrade head
```

```python
# estadisticas/migraciones/versions/0002_revisado.py
"""revisado

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-22 01:07:07.755185

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.add_column("movimientos", sa.Column("revisado", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_column("movimientos", "revisado")
    # ### end Alembic commands ###
```

```python
# estadisticas/estadisticas/api.py (añadir al final)
# ── Ejercicio 4: un dato que el servicio ignoraba, recuperado reconstruyendo desde Kafka ──
class MesSinRevisar(BaseModel):
    mes: str
    movimientos: int
    gastos: Decimal


class SinRevisar(BaseModel):
    hogar_id: int
    ultimo_evento: datetime | None
    meses: list[MesSinRevisar]


@app.get(f"{PREFIJO}/hogares/{{hogar_id}}/sin-revisar", response_model=SinRevisar)
async def sin_revisar(
    hogar_id: Hogar, s: Bd, meses: Annotated[int, Query(ge=1, le=36)] = 6, hasta: str | None = None
) -> SinRevisar:
    """Cuántos movimientos (y cuánto gasto) quedan por revisar, mes a mes: lo que trajo la IA o el banco."""
    ultimo = _mes(hasta)
    primero = _restar_meses(ultimo, meses - 1)
    mes = func.date_trunc("month", Movimiento.fecha).label("mes")
    consulta = (
        select(
            mes,
            func.count(),
            func.coalesce(func.sum(case((Movimiento.importe < 0, -Movimiento.importe), else_=0)), 0),
        )
        .where(Movimiento.hogar_id == hogar_id, Movimiento.revisado.is_(False))
        .where(Movimiento.fecha >= primero, Movimiento.fecha < _restar_meses(ultimo, -1))
        .group_by(mes)
    )
    filas = (await s.execute(consulta)).all()
    por_mes = {f.mes.date(): (f[1], Decimal(f[2])) for f in filas}
    resultado = []
    for i in range(meses):
        m = _restar_meses(ultimo, meses - 1 - i)
        n, gastos = por_mes.get(m, (0, Decimal("0")))
        resultado.append(MesSinRevisar(mes=f"{m:%Y-%m}", movimientos=n, gastos=gastos))
    return SinRevisar(hogar_id=hogar_id, ultimo_evento=await _ultimo_evento(s), meses=resultado)
```

**Las filas que ya existían** reciben `revisado = true` (el valor por defecto de la columna), aunque sus mensajes digan otra cosa. No hace falta tocar Django ni pedirle nada: los *compacted topics* tienen la última versión de cada movimiento, **con** `revisado`. Se reconstruye (§6) y listo:

```bash
docker compose -f compose.prod.yaml stop estadisticas-consumidor
docker compose -f compose.prod.yaml run --rm estadisticas-migrate
docker compose -f compose.prod.yaml run --rm estadisticas-consumidor python -m estadisticas.reconstruir --si
docker compose -f compose.prod.yaml up -d estadisticas-consumidor estadisticas-api
```

```python
# tests/test_consumidor.py
def test_reconstruir_recupera_revisado(topics):
    from sqlalchemy import text, update

    from estadisticas import reconstruir
    from estadisticas.bd import motor

    def evento(pk, revisado, version):
        return json.dumps({"id": pk, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": "-1.00",
                           "categoria_id": None, "comercio_id": None, "origen": "extracto",
                           "revisado": revisado}).encode()  # fmt: skip

    from confluent_kafka import Producer

    p = Producer({"bootstrap.servers": "localhost:9092"})
    for pk in range(1, 5):
        p.produce(
            topics,
            key=str(pk).encode(),
            value=evento(pk, pk % 2 == 0, pk),
            headers=[("version", str(pk)), ("esquema", "1")],
        )
    p.flush(10)

    def sin_revisar():
        with motor().connect() as c:
            return c.execute(text("SELECT count(*) FROM movimientos WHERE NOT revisado")).scalar()

    parar = en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 4)
    finally:
        parar()
    assert sin_revisar() == 2
    # Así quedaría una proyección que existía ANTES de la migración 0002: todo con el valor por defecto
    with sesion() as s, s.begin():
        s.execute(update(Movimiento).values(revisado=True))
    assert sin_revisar() == 0  # mal: los mensajes decían otra cosa

    reconstruir.reconstruir()
    parar = en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 4 and sin_revisar() == 2)  # releídos desde el offset 0
    finally:
        parar()
```

Es **la** ventaja de tener el histórico en Kafka: una *projection* nueva (o corregida) se calcula sobre todos los datos de siempre, sin *data migrations* ni *scripts* contra la base de datos de otro.

### 5. Varios *consumers*

```bash
# producción: tres consumidores (una partición cada uno)
docker compose -f compose.prod.yaml up -d --scale estadisticas-consumidor=3
docker compose -f compose.prod.yaml exec kafka /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server localhost:9092 --describe --group estadisticas --members --verbose
```

```python
# tests/test_consumidor.py
def test_dos_consumidores_se_reparten_las_particiones(topics):
    from confluent_kafka.admin import AdminClient

    publicar(topics, [(pk, "-1.00", pk) for pk in range(1, 61)])  # 60 claves: caen en las 3 particiones
    parar_a, parar_b = en_marcha(), en_marcha()
    try:
        assert esperar(lambda: len(filas()) == 60)
        admin = AdminClient({"bootstrap.servers": "localhost:9092"})

        def reparto():
            grupo = admin.describe_consumer_groups([ajustes().kafka_grupo])[ajustes().kafka_grupo].result()
            return sorted(
                len([tp for tp in m.assignment.topic_partitions if tp.topic == topics]) for m in grupo.members
            )

        assert esperar(lambda: reparto() == [1, 2])  # 3 particiones entre 2 consumidores: 1 + 2
        parar_b()  # uno se va: el otro se queda con todo (rebalanceo)
        assert esperar(lambda: reparto() == [3])
    finally:
        parar_a()
        parar_b()
```

- **Como mucho, tantos *consumers* útiles como *partitions***: con 3 *partitions*, un cuarto *consumer* se queda sin nada que leer (de reserva: si cae otro, entra él).
- **Al irse uno, el grupo se reparte otra vez** (*rebalance*): con `cooperative-sticky`, solo se mueven las *partitions* del que se fue. Las que pasan al otro *consumer* siguen **desde el último *offset* confirmado**: si el que se fue había aplicado un *batch* sin confirmarlo, el nuevo lo vuelve a aplicar. Otra vez, la *idempotency*.
- **¿Hace falta?** Hoy no: un *consumer* aplica más de 900 mensajes por segundo (medido en el ejercicio 3) y *Gastos* produce unos pocos por minuto. Se escala cuando el **retraso** (*lag*, ejercicio 2) crece de forma sostenida.

</details>

---

## 🎤 Preguntas de entrevista

<details>
<summary>¿Qué pasa si un <i>endpoint</i> <code>async def</code> de FastAPI hace una <i>query</i> con una <code>Session</code> síncrona?</summary>

Bloquea el *event loop*: mientras espera a la base de datos, el proceso no atiende ninguna otra petición. Con diez peticiones a la vez que esperan 0,2 s cada una, la última tarda 2 s. Hay dos formas correctas: un `def` (FastAPI lo ejecuta en su *threadpool*) o un `async def` con una `AsyncSession` y `await`. Lo asíncrono gana cuando hay muchas peticiones esperando I/O a la vez; para trabajo de CPU no gana nada.
</details>

<details>
<summary>¿Cómo garantizas que no se pierde ningún <i>event</i>?</summary>

Con el *outbox pattern*: el *event* se guarda en una tabla de la misma base de datos, **en la misma *transaction*** que el cambio, así que o se guardan los dos o ninguno. Un proceso aparte (el *relay*) lo publica en Kafka y solo lo marca como publicado cuando Kafka lo confirma (`acks=all`). Si Kafka está caído, los *events* esperan en la tabla. La garantía es "al menos una vez" (*at-least-once*), así que los *consumers* son *idempotent*. Y una comprobación hace fallar los tests si algún código guarda un *event* fuera de una *transaction*: ninguna *view* puede olvidarla sin que se note.
</details>

<details>
<summary>¿Qué diferencia hay entre Kafka y RabbitMQ? ¿Cuándo usarías cada uno?</summary>

RabbitMQ es una *queue*: entrega el mensaje a un *consumer* y lo borra; tiene un enrutado (*routing*) muy rico y es ideal para **órdenes** de trabajo (*commands*: Celery). Kafka es un *log*: el mensaje se queda (por tiempo o compactado), cada *consumer group* recuerda por dónde va y puede releer, y el orden se garantiza por *partition*. Es para **hechos** (*events*) que pueden interesar a varios, ahora o más tarde. En *Gastos* conviven: RabbitMQ para el OCR y las importaciones, Kafka para los *domain events* que consume otro servicio.
</details>

<details>
<summary>¿Cómo garantizas el orden?</summary>

Kafka solo ordena dentro de una *partition*. Todos los *events* de un mismo movimiento llevan la misma *key* (su id), así que van a la misma *partition* y se leen en orden. Entre movimientos distintos no hay orden, y no hace falta. Además, cada mensaje lleva una versión creciente y el *consumer* ignora las versiones viejas, por si algo llegara desordenado (dos *relays*, una reconstrucción). Con una excepción en este módulo: una versión vieja que llega **después** del *tombstone* de su objeto lo resucita, porque al borrar la fila se va también su versión; el módulo 89 guarda la versión de cada borrado (`versiones_borradas`).
</details>

<details>
<summary>¿Qué es un <i>idempotent consumer</i> y cómo lo has hecho?</summary>

Uno al que le da igual recibir el mismo mensaje varias veces: el resultado final es el mismo. Con "al menos una vez" es obligatorio. Lo hice con la versión del *event*: un `INSERT … ON CONFLICT DO UPDATE … WHERE version < nueva`, en una sola sentencia (sin *race condition*). Para efectos que no se pueden repetir (un contador, un email) se guarda el id de cada *event* procesado en la misma *transaction*.
</details>

<details>
<summary>¿Cuándo confirmas (<i>commit</i>) el <i>offset</i> y por qué?</summary>

Después de confirmar la *transaction* de la base de datos, con el *autocommit* de Kafka desactivado. Si confirmara antes y el proceso cayera, el mensaje se daría por leído sin haberse aplicado. Al revés, como mucho se aplica dos veces, y la *idempotency* lo absorbe. Y si un *batch* falla, el *consumer* rebobina a su primer mensaje: si no, el siguiente `consume()` seguiría después y esos mensajes se perderían hasta reiniciar.
</details>

<details>
<summary>¿Qué haces con un mensaje que no se puede procesar?</summary>

Distinguir: si es pasajero (*transient*: la base de datos no responde), reintentar con espera (*retry* con *backoff*). Si nunca se va a poder aplicar (JSON roto, falta un campo), aparcarlo en un topic aparte (*dead letter topic*) con el error y su origen, y seguir, porque si no, atasca toda su *partition*. Y si es un formato nuevo que el servicio aún no entiende, parar y avisar en vez de interpretarlo mal.
</details>

<details>
<summary>¿Cómo reconstruirías la base de datos del servicio?</summary>

Los topics están compactados (*compacted*): guardan la última versión de cada objeto. Con el *consumer* parado, vacío las tablas y borro el *consumer group* (o reseteo sus *offsets* al principio); al arrancar, lee todo desde el *offset* 0 y la base de datos queda como si hubiera estado escuchando desde el primer día. Lo usé para un dato que el servicio ignoraba al principio: columna nueva, *migration* y reconstruir (*replay*), sin tocar el otro servicio.
</details>

<details>
<summary>¿Cómo se autentica el usuario en el <i>microservice</i>?</summary>

Con el mismo JWT que emite Django, firmado con RS256: el servicio comprueba la firma con la clave **pública** de Django (con la lista de algoritmos explícita, para que no cuele un `alg: none` ni un HS256 firmado con esa pública), la caducidad, el emisor, que el `aud` lo incluya y el tipo de token. Qué hogares puede ver lo sabe por los *events* de membresías que también le llegan por Kafka, sin llamar a Django. Con HS256, quien valida también podría firmar; con RS256, la pública no sirve para fabricar tokens. Y con un JWKS (módulo 90), la clave se rota sin tocar el servicio.
</details>

<details>
<summary>¿Qué es la <i>eventual consistency</i> y cómo la gestionas en la <i>UI</i>?</summary>

El servicio de estadísticas va unos instantes por detrás de Django (aquí, ~0,6 s desde que Django responde; más si el *consumer* está parado). La API devuelve hasta cuándo llegan sus datos y la tarjeta lo dice. Y la tarjeta es independiente: si el servicio está caído o atrasado, solo ella lo nota; el resto del *dashboard* viene de Django. Para lo que no admite retraso (el saldo después de un gasto), se lee de la fuente (*source of truth*), no de una *projection*.
</details>
