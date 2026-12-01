# 88c · Ampliación: arquitectura hexagonal (II·c): eventos, informes, notificaciones, *backoffice*, la alarma, import-linter y los tests

> **El módulo 88 se lee en tres partes:** 88a (las decisiones, `core` y lo que ofrece finanzas) · 88b (hogares, usuarios, tickets e importaciones) · **88c** (eventos, informes, notificaciones, *backoffice*, la alarma, import-linter y los tests). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «88b §6» lleva a su parte.

> Viene de **88b**: lo que ya se ha hecho está allí. El código de referencia está en los *commits* `88` y `88 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.

---

## 9. eventos: el *outbox* como *port* de los publicadores

El módulo 85 montó el *outbox* (`EventoPendiente`), el *relay* hacia Kafka y la *instantánea* para la primera carga. En el 87, el publicador de finanzas escribía en él con `from eventos import registro`, y `eventos/receptores.py` recogía con `post_save`/`post_delete` lo que escribían las apps aún sin migrar.

| En el 87 (Django idiomático) | En el 88 |
|---|---|
| `topics.py` + la forma de cada mensaje en `registro.py` | `domain/services/mensajes.py` y `domain/vo/mensaje.py`: el **contrato** con el servicio de estadísticas |
| `registro.py` | `infrastructure/messaging/outbox_django.py`: el *adapter* de `IOutbox` |
| `relay.py` | `application/publicar_pendientes_use_case/` + `infrastructure/relay/publicar_lote.py` (métricas, sin trazas) + `infrastructure/messaging/broker_kafka.py` (`BrokerKafka`) |
| `kafka.py` | `infrastructure/messaging/kafka.py` (clientes y *topics*) |
| `models.py` | `domain/bo/evento_pendiente.py` + `infrastructure/database/{models,repositories}/` (`IEventoPendienteCommandRepository`) |
| `receptores.py` (`post_save`/`post_delete`) | `infrastructure/signals/receivers.py`: **solo cascadas** |

```text
eventos/
├── application/
│   ├── ports/
│   │   ├── i_broker.py
│   │   └── i_outbox.py
│   └── publicar_pendientes_use_case/
│       ├── dtos/
│       │   ├── evento_publicado_output_dto.py
│       │   ├── lote_publicado_output_dto.py
│       │   └── publicar_pendientes_input_dto.py
│       ├── i_publicar_pendientes_use_case.py
│       └── publicar_pendientes_use_case.py
├── domain/
│   ├── bo/
│   │   └── evento_pendiente.py
│   ├── exceptions/
│   │   └── publicacion_no_confirmada_exception.py
│   ├── repositories/
│   │   └── i_evento_pendiente_command_repository.py
│   ├── services/
│   │   └── mensajes.py
│   └── vo/
│       └── mensaje.py
├── infrastructure/
│   ├── database/
│   │   ├── models/
│   │   │   └── evento_pendiente_model.py
│   │   └── repositories/
│   │       └── evento_pendiente_command_repository_orm.py
│   ├── messaging/
│   │   ├── broker_kafka.py
│   │   ├── instantanea.py
│   │   ├── kafka.py
│   │   ├── outbox_django.py
│   │   └── sin_transaccion_exception.py
│   ├── metrics/
│   │   └── metricas_outbox.py
│   ├── relay/
│   │   └── publicar_lote.py
│   ├── signals/
│   │   └── receivers.py
│   ├── tasks/
│   │   └── limpiar_eventos_publicados_task.py
│   └── container.py
├── management/
│   └── commands/
│       ├── crear_topics.py
│       ├── publicar_estado.py
│       └── publicar_eventos.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
├── apps.py
└── models.py
```

![El camino de un evento en dos carriles. La petición, en una sola transacción: el use case de finanzas u hogares llama a su PublicadorEventosDjango, que escribe con OutboxDjango (el adapter de IOutbox) una fila en la tabla EventoPendiente; receivers.py entra también en OutboxDjango con las cascadas (post_delete). El relay, en otro proceso: el comando publicar_eventos llama a publicar_lote, que ejecuta PublicarPendientesUseCase: pendientes() bloquea el lote con FOR UPDATE SKIP LOCKED, BrokerKafka lo envía y espera la confirmación de Kafka, y marcar_publicados lo marca](img/88c-outbox.svg)

### 9.1 El contrato de los mensajes es dominio

Qué viaja (y qué no: ni concepto ni notas), con qué clave (misma clave, misma partición, mismo orden) y qué significa un valor nulo (*tombstone*). Es lo que el servicio de estadísticas espera: un contrato entre dos sistemas, Python puro.

```python
# eventos/domain/vo/mensaje.py — un mensaje del outbox (módulos 85 y 88)
from dataclasses import dataclass


@dataclass(frozen=True)
class Mensaje:
    """Un mensaje hacia Kafka: a qué topic, con qué clave (misma clave → misma partición → mismo orden) y qué valor."""

    topic: str
    clave: str
    tipo: str  # movimiento.creado, movimiento.actualizado, movimiento.eliminado, membresia.guardada…
    valor: dict | None  # None = "tombstone": este objeto ya no existe
```

```python
# eventos/domain/services/mensajes.py — el contrato de los mensajes que salen hacia Kafka (módulos 85 y 88)
#
# Qué viaja y qué no (privacidad: ni concepto ni notas), con qué clave y qué significa un valor nulo (tombstone). Es
# lo que el servicio de estadísticas (módulo 85, y su estructura hexagonal en el 89) espera recibir: un contrato entre
# dos sistemas, y por eso es dominio. Cómo se guarda (outbox) y cómo se publica (Kafka) es infraestructura.
from eventos.domain.vo.mensaje import Mensaje

MOVIMIENTOS = "gastos.movimientos"
MEMBRESIAS = "gastos.membresias"
ESQUEMA = "1"  # versión del formato de los mensajes; viaja en la cabecera "esquema"


# ── Movimientos ──
def datos_movimiento(m) -> dict:
    """Lo que viaja de un movimiento: lo justo para las estadísticas. Ni concepto ni notas (privacidad).

    `m` puede ser el modelo de Django o el BO del dominio (módulo 87): los dos tienen estos atributos.
    """
    return {
        "id": m.id,
        "hogar_id": m.hogar_id,
        "cuenta_id": m.cuenta_id,
        "fecha": str(m.fecha),  # date o "2026-10-21"
        "importe": str(m.importe),  # Decimal o Dinero, como texto ("-12.50"): un float perdería céntimos
        "categoria_id": m.categoria_id,
        "comercio_id": m.comercio_id,
        "origen": str(m.origen),
        "revisado": m.revisado,
    }


def movimiento(m, tipo: str) -> Mensaje:
    return Mensaje(MOVIMIENTOS, str(m.id), tipo, datos_movimiento(m))


def movimiento_eliminado(movimiento_id: int) -> Mensaje:
    return Mensaje(MOVIMIENTOS, str(movimiento_id), "movimiento.eliminado", None)


# ── Membresías: quién puede ver las estadísticas de qué hogar ──
def _clave_membresia(hogar_id: int, usuario_id: int) -> str:
    return f"{hogar_id}:{usuario_id}"


def membresia(hogar_id: int, usuario_id: int, rol: str, tipo: str = "membresia.guardada") -> Mensaje:
    valor = {"hogar_id": hogar_id, "usuario_id": usuario_id, "rol": str(rol)}
    return Mensaje(MEMBRESIAS, _clave_membresia(hogar_id, usuario_id), tipo, valor)


def membresia_eliminada(hogar_id: int, usuario_id: int) -> Mensaje:
    return Mensaje(MEMBRESIAS, _clave_membresia(hogar_id, usuario_id), "membresia.eliminada", None)
```

### 9.2 Las interfaces y el *relay* como *use case*

`IOutbox` es el *port* de los **publicadores de otras apps**; `IEventoPendienteCommandRepository` e `IBroker`, los del *relay*:

```python
# eventos/application/ports/i_outbox.py — el outbox, visto desde quien publica (módulos 85 y 88)
#
# El port que usan los PUBLICADORES de otras apps (finanzas, hogares): se lo da su contenedor como una pieza más, y
# en un test se puede cambiar por otra (un outbox roto, por ejemplo). Nunca habla con Kafka: guarda el mensaje en la
# MISMA transacción que el cambio que cuenta.
from abc import ABC, abstractmethod
from collections.abc import Iterable


class IOutbox(ABC):
    @abstractmethod
    def movimiento_guardado(self, m, *, creado: bool) -> None: ...

    @abstractmethod
    def movimiento_borrado(self, movimiento_id: int) -> None: ...

    @abstractmethod
    def movimientos_cambiados(self, ids: Iterable[int], *, tipo: str = "movimiento.actualizado") -> int:
        """Los cambios EN BLOQUE: lee el estado actual de esos ids (los que ya no existen, como tombstone)."""

    @abstractmethod
    def membresia_guardada(self, hogar_id: int, usuario_id: int, rol: str) -> None: ...

    @abstractmethod
    def membresia_borrada(self, hogar_id: int, usuario_id: int) -> None: ...
```

```python
# eventos/application/ports/i_broker.py — a dónde publica el relay (Kafka) (módulos 85 y 88)
from abc import ABC, abstractmethod

from eventos.domain.bo.evento_pendiente import EventoPendiente


class IBroker(ABC):
    @abstractmethod
    def publicar(self, lote: list[EventoPendiente]) -> None:
        """Envía el lote en orden y espera la confirmación de TODO: si falta alguna, PublicacionNoConfirmadaException."""
```

```python
# eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py — publicar lo pendiente del outbox (módulos 85 y 88)
#
# Garantía: AL MENOS UNA VEZ. Un mensaje se marca como publicado solo después de que el broker lo confirme; si el
# proceso muere entre la confirmación y la marca, al volver lo publica otra vez. Los consumidores tienen que ser
# idempotentes (el servicio de estadísticas lo es: se queda con la versión más alta de cada objeto).
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from eventos.application.ports.i_broker import IBroker
from eventos.application.publicar_pendientes_use_case.dtos.evento_publicado_output_dto import EventoPublicadoOutputDTO
from eventos.application.publicar_pendientes_use_case.dtos.lote_publicado_output_dto import LotePublicadoOutputDTO
from eventos.application.publicar_pendientes_use_case.dtos.publicar_pendientes_input_dto import (
    PublicarPendientesInputDTO,
)
from eventos.application.publicar_pendientes_use_case.i_publicar_pendientes_use_case import IPublicarPendientesUseCase
from eventos.domain.repositories.i_evento_pendiente_command_repository import IEventoPendienteCommandRepository


class PublicarPendientesUseCase(IPublicarPendientesUseCase):
    """Lo pide el relay (el comando publicar_eventos), sin persona: no exige rol."""

    def __init__(
        self, *, pendientes: IEventoPendienteCommandRepository, broker: IBroker, uow: IUnidadDeTrabajo, reloj: IReloj
    ):
        self.pendientes, self.broker, self.uow, self.reloj = pendientes, broker, uow, reloj

    def ejecutar(self, entrada: PublicarPendientesInputDTO) -> LotePublicadoOutputDTO:
        """Si el broker falla, PublicacionNoConfirmadaException y no se marca nada: se reintentará entero."""
        with self.uow:
            lote = self.pendientes.pendientes(entrada.tamano)
            if not lote:
                return LotePublicadoOutputDTO((), None)
            self.broker.publicar(lote)
            cuando = self.reloj.ahora()
            self.pendientes.marcar_publicados([p.id for p in lote], cuando)
        return LotePublicadoOutputDTO(tuple(EventoPublicadoOutputDTO.desde_bo(p) for p in lote), cuando)
```

La garantía (*at-least-once*) se lee en el *use case*: el lote se marca como publicado **después** de que el *broker* lo confirme, dentro de la misma transacción que lo bloqueó. Si Kafka no confirma, `PublicacionNoConfirmadaException` y no se marca nada. Se prueba sin Kafka ni PostgreSQL, con *fakes*: `eventos/tests/application/test_publicar_pendientes_use_case.py` (`test_si_el_broker_no_confirma_no_se_marca_nada`).

Aquí la red va **dentro** de la transacción, al revés que el PDF del §10, y es a propósito. El `FOR UPDATE SKIP LOCKED` de `pendientes()` solo dura lo que dura la transacción: mientras el lote se publica, sus filas siguen bloqueadas, y un segundo *relay* arrancado por error se las salta en lugar de publicarlas otra vez. Y no hace esperar a nadie: las filas bloqueadas son del *outbox*, las peticiones solo insertan filas nuevas y la limpieza solo borra las ya publicadas. En el PDF es al revés: la transacción bloquea el hogar, y dentro haría esperar a quien lo toque.

### 9.3 Los *adapters*

```python
# eventos/infrastructure/messaging/outbox_django.py — IOutbox con el ORM (módulos 85 y 88)
#
# Todas las escrituras van a la tabla EventoPendiente y NUNCA hablan con Kafka: así el mensaje se guarda en la misma
# transacción que el cambio. Si el cambio se deshace, el mensaje también. Lo usan los publicadores de las apps
# (finanzas, hogares), que lo reciben de su contenedor; qué viaja en cada mensaje lo dice
# eventos/domain/services/mensajes.py.
import logging
from collections.abc import Iterable

from django.conf import settings
from django.db import transaction

from eventos.application.ports.i_outbox import IOutbox
from eventos.domain.services import mensajes
from eventos.domain.vo.mensaje import Mensaje
from eventos.infrastructure.database.models.evento_pendiente_model import EventoPendiente as EventoPendienteModel
from eventos.infrastructure.messaging.sin_transaccion_exception import SinTransaccionException

logger = logging.getLogger(__name__)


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
        raise SinTransaccionException(f"El evento {tipo} se guarda fuera de transaction.atomic()")
    logger.error("Evento %s guardado fuera de una transacción", tipo)  # en producción: avisar, no romper


def traza_en_curso() -> str:
    """La traza en curso (módulo 84), para que el consumidor cuelgue de la petición que hizo el cambio."""
    from opentelemetry import propagate

    cabeceras: dict[str, str] = {}
    propagate.inject(cabeceras)  # sin OpenTelemetry activo no escribe nada
    return cabeceras.get("traceparent", "")


def fila_del_outbox(m: Mensaje, traceparent: str) -> EventoPendienteModel:
    return EventoPendienteModel(topic=m.topic, clave=m.clave, tipo=m.tipo, valor=m.valor, traceparent=traceparent)


class OutboxDjango(IOutbox):
    def _guardar(self, m: Mensaje) -> None:
        _exigir_transaccion(m.tipo)
        fila_del_outbox(m, traza_en_curso()).save()

    def movimiento_guardado(self, m, *, creado: bool) -> None:
        self._guardar(mensajes.movimiento(m, "movimiento.creado" if creado else "movimiento.actualizado"))

    def movimiento_borrado(self, movimiento_id: int) -> None:
        self._guardar(mensajes.movimiento_eliminado(movimiento_id))

    def movimientos_cambiados(self, ids: Iterable[int], *, tipo: str = "movimiento.actualizado") -> int:
        """Lee el estado ACTUAL de esos ids: llamarla DESPUÉS del cambio y dentro de la misma transacción."""
        from finanzas.models import Movimiento  # lectura entre apps: el estado completo viaja en el mensaje

        _exigir_transaccion(tipo)
        ids = set(ids)
        traza = traza_en_curso()
        existentes = {m.pk: m for m in Movimiento.objects.filter(pk__in=ids)}
        filas = [
            fila_del_outbox(
                mensajes.movimiento(existentes[pk], tipo) if pk in existentes else mensajes.movimiento_eliminado(pk),
                traza,
            )
            for pk in sorted(ids)
        ]
        EventoPendienteModel.objects.bulk_create(filas, batch_size=1000)
        return len(filas)

    def membresia_guardada(self, hogar_id: int, usuario_id: int, rol: str) -> None:
        self._guardar(mensajes.membresia(hogar_id, usuario_id, rol))

    def membresia_borrada(self, hogar_id: int, usuario_id: int) -> None:
        self._guardar(mensajes.membresia_eliminada(hogar_id, usuario_id))
```

`movimientos_cambiados` lee de `finanzas.models` el estado **actual** de esos ids: los que siguen existiendo salen completos y los que no, como *tombstone*. Es una lectura entre apps (88a §2.2). `SinTransaccionException` (el *outbox* fuera de `atomic()`, módulo 85) vive junto a este *adapter*: es una regla suya, no del dominio.

```python
# eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py — la bandeja del relay con el ORM (módulos 85 y 88)
from eventos.domain.bo.evento_pendiente import EventoPendiente
from eventos.domain.repositories.i_evento_pendiente_command_repository import IEventoPendienteCommandRepository
from eventos.domain.vo.mensaje import Mensaje
from eventos.infrastructure.database.models.evento_pendiente_model import EventoPendiente as EventoPendienteModel


class EventoPendienteCommandRepositoryORM(IEventoPendienteCommandRepository):
    def pendientes(self, tamano: int) -> list[EventoPendiente]:
        # SKIP LOCKED: si por error arrancan dos relays, no se esperan el uno al otro… pero ver el módulo 85:
        # con dos relays el orden entre lotes ya no está garantizado. Uno solo.
        filas = (
            EventoPendienteModel.objects.select_for_update(skip_locked=True)
            .filter(publicado__isnull=True)
            .order_by("id")[:tamano]
        )
        return [
            EventoPendiente(f.pk, Mensaje(f.topic, f.clave, f.tipo, f.valor), f.traceparent, f.creado) for f in filas
        ]

    def marcar_publicados(self, ids: list[int], cuando) -> None:
        EventoPendienteModel.objects.filter(pk__in=ids).update(publicado=cuando)
```

```python
# eventos/infrastructure/messaging/broker_kafka.py — IBroker con un Producer de confluent-kafka (módulos 85 y 88)
import json

from opentelemetry import context, propagate, trace
from opentelemetry.trace import SpanKind

from eventos.application.ports.i_broker import IBroker
from eventos.domain.bo.evento_pendiente import EventoPendiente
from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
from eventos.domain.services.mensajes import ESQUEMA

tracer = trace.get_tracer("gastos.eventos")


def _cabeceras(p: EventoPendiente) -> list[tuple[str, str]]:
    cabeceras = {"tipo": p.mensaje.tipo, "version": str(p.id), "esquema": ESQUEMA}
    propagate.inject(cabeceras)  # traceparent del span de publicación en curso (ver BrokerKafka.publicar)
    return list(cabeceras.items())


class BrokerKafka(IBroker):
    """IBroker con un Producer de confluent-kafka (o cualquier objeto con produce/poll/flush: los tests)."""

    def __init__(self, productor, *, timeout: float = 30):
        self.productor, self.timeout = productor, timeout

    def publicar(self, lote: list[EventoPendiente]) -> None:
        errores: list = []

        def confirmado(error, mensaje):  # librdkafka la llama desde poll()/flush() con el resultado de cada envío
            if error is not None:
                errores.append(error)

        for p in lote:
            m = p.mensaje
            # La traza de quien hizo el cambio (guardada en el outbox) es la madre de este span: en Grafana,
            # petición → publicación (segundos después) → procesamiento en el otro servicio, todo en una traza.
            madre = propagate.extract({"traceparent": p.traceparent}) if p.traceparent else context.Context()
            with tracer.start_as_current_span(
                f"publish {m.topic}",
                context=madre,
                kind=SpanKind.PRODUCER,
                attributes={
                    "messaging.system": "kafka",
                    "messaging.operation.type": "publish",
                    "messaging.destination.name": m.topic,
                    "messaging.kafka.message.key": m.clave,
                    "gastos.evento.tipo": m.tipo,
                },
            ):
                valor = None if m.valor is None else json.dumps(m.valor, separators=(",", ":")).encode()
                self.productor.produce(
                    m.topic, key=m.clave.encode(), value=valor, headers=_cabeceras(p), on_delivery=confirmado
                )
            self.productor.poll(0)  # atiende confirmaciones ya llegadas sin bloquear

        sin_confirmar = self.productor.flush(self.timeout)  # espera a que Kafka confirme TODO el lote
        if sin_confirmar or errores:
            raise PublicacionNoConfirmadaException(
                f"{sin_confirmar} sin confirmar, {len(errores)} errores: {errores[:3]}"
            )
```

```python
# eventos/infrastructure/relay/publicar_lote.py — el relay del outbox: el use case con sus métricas (módulos 85 y 88)
from opentelemetry import metrics
from opentelemetry.instrumentation.utils import suppress_instrumentation

from eventos.application.publicar_pendientes_use_case.dtos.publicar_pendientes_input_dto import (
    PublicarPendientesInputDTO,
)
from eventos.infrastructure import container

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


def publicar_lote(productor, *, tamano: int = 500, timeout: float = 30) -> int:
    """Publica hasta `tamano` eventos pendientes, en orden de id. Devuelve cuántos ha publicado."""
    # Sin trazas para las consultas del relay: el sondeo se repite cada 0,5 s y cada consulta sería una traza nueva
    # en Tempo (172.800 al día, que llenarían la búsqueda y esconderían las de las peticiones). Lo que importa
    # del relay son los spans "publish", que crea el broker (suppress_instrumentation no los afecta) y que cuelgan
    # de la petición que hizo el cambio.
    with suppress_instrumentation():
        lote = container.publicar_pendientes(productor, timeout=timeout).ejecutar(PublicarPendientesInputDTO(tamano))
    for p in lote.eventos:
        retraso.record((lote.cuando - p.creado).total_seconds(), {"topic": p.topic})
    publicados.add(len(lote.eventos))
    return len(lote.eventos)
```

```python
# eventos/infrastructure/container.py — composition root del outbox (módulo 88)
#
# Las demás apps piden aquí su outbox (finanzas y hogares lo dan a sus publicadores): es una dependencia más, y en un
# test se puede cambiar.
from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from eventos.application.ports.i_outbox import IOutbox
from eventos.application.publicar_pendientes_use_case.i_publicar_pendientes_use_case import (
    IPublicarPendientesUseCase,
)
from eventos.application.publicar_pendientes_use_case.publicar_pendientes_use_case import PublicarPendientesUseCase
from eventos.infrastructure.database.repositories.evento_pendiente_command_repository_orm import (
    EventoPendienteCommandRepositoryORM,
)
from eventos.infrastructure.messaging.broker_kafka import BrokerKafka
from eventos.infrastructure.messaging.outbox_django import OutboxDjango


def outbox() -> IOutbox:
    return OutboxDjango()


def publicar_pendientes(productor, *, timeout: float = 30) -> IPublicarPendientesUseCase:
    return PublicarPendientesUseCase(
        pendientes=EventoPendienteCommandRepositoryORM(),
        broker=BrokerKafka(productor, timeout=timeout),
        uow=UnidadDeTrabajoDjango(),
        reloj=RelojDjango(),
    )
```

Los comandos de `manage.py` solo cambian el `import`:

```diff
diff --git a/backend/eventos/management/commands/crear_topics.py b/backend/eventos/management/commands/crear_topics.py
--- a/backend/eventos/management/commands/crear_topics.py
+++ b/backend/eventos/management/commands/crear_topics.py
@@ -5,6 +5,5 @@ from confluent_kafka.admin import NewTopic
 from django.core.management.base import BaseCommand, CommandError
 
-from eventos.kafka import admin
-from eventos.topics import TOPICS
+from eventos.infrastructure.messaging.kafka import TOPICS, admin
 
 
diff --git a/backend/eventos/management/commands/publicar_estado.py b/backend/eventos/management/commands/publicar_estado.py
--- a/backend/eventos/management/commands/publicar_estado.py
+++ b/backend/eventos/management/commands/publicar_estado.py
@@ -8,4 +8,4 @@ from django.core.management.base import BaseCommand
 
-from eventos import registro
+from eventos.infrastructure.messaging.instantanea import instantanea
 
 
@@ -18,3 +18,3 @@ class Command(BaseCommand):
     def handle(self, *args, hogar, **opciones):
-        n = registro.instantanea(hogar_id=hogar)  # cada lote, en su transacción (y con sus filas bloqueadas)
+        n = instantanea(hogar_id=hogar)  # cada lote, en su transacción (y con sus filas bloqueadas)
         self.stdout.write(self.style.SUCCESS(f"{n} eventos al outbox; el relay los publicará"))
diff --git a/backend/eventos/management/commands/publicar_eventos.py b/backend/eventos/management/commands/publicar_eventos.py
--- a/backend/eventos/management/commands/publicar_eventos.py
+++ b/backend/eventos/management/commands/publicar_eventos.py
@@ -10,6 +10,7 @@ from django.db import DatabaseError, close_old_connections
 from opentelemetry.instrumentation.utils import suppress_instrumentation
 
-from eventos import relay
-from eventos.kafka import productor
+from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
+from eventos.infrastructure.messaging.kafka import productor
+from eventos.infrastructure.relay.publicar_lote import publicar_lote
 
 logger = logging.getLogger(__name__)
@@ -36,6 +37,6 @@ class Command(BaseCommand):
                 close_old_connections()  # proceso de larga vida: si PostgreSQL se reinició, reconecta
             try:
-                n = relay.publicar_lote(kafka, tamano=lote)
-            except (relay.ErrorDePublicacion, KafkaException, DatabaseError) as e:
+                n = publicar_lote(kafka, tamano=lote)
+            except (PublicacionNoConfirmadaException, KafkaException, DatabaseError) as e:
                 # Kafka o PostgreSQL caídos: nada se ha marcado. Esperar cada vez más (máximo 30 s) y reintentar
                 logger.warning("No se pudo publicar el lote (%s); reintento en %.0f s", e, espera_por_error)
```

### 9.4 Los *receivers*: solo lo que hace la base de datos sola

```python
# eventos/infrastructure/signals/receivers.py — lo que cambia en la base de datos sin pasar por un use case: las cascadas → outbox (módulos 85 y 88)
#
# Las altas, cambios y bajas los publican los use cases (finanzas y hogares, con su publicador y el port IOutbox).
# Aquí solo quedan los efectos de la propia base de datos: borrar un hogar se lleva sus movimientos y membresías
# (CASCADE) y borrar una categoría deja sus movimientos sin categoría (SET_NULL, un UPDATE sin señales).
from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver

from core.infrastructure.signals.red_de_seguridad import es_cascada
from eventos.infrastructure.messaging.outbox_django import OutboxDjango
from finanzas.models import Categoria, Movimiento
from hogares.models import Hogar, Membresia

_outbox = OutboxDjango()


@receiver(post_delete, sender=Movimiento, dispatch_uid="eventos_movimiento_borrado")
def al_borrar_movimiento(sender, instance, origin=None, **kwargs):
    # Borrar un hogar se lleva sus movimientos (CASCADE) sin pasar por ningún use case: su tombstone, aquí.
    # Lo que borra un use case lo publica él (finanzas/infrastructure/messaging/publicador_eventos_django.py).
    if es_cascada(instance, origin):
        _outbox.movimiento_borrado(instance.pk)


@receiver(post_delete, sender=Membresia, dispatch_uid="eventos_membresia_borrada")
def al_borrar_membresia(sender, instance, origin=None, **kwargs):
    # Las altas, los cambios de rol y las bajas los publica el use case (hogares/infrastructure/messaging/). Aquí solo
    # las cascadas: borrar un hogar se lleva sus membresías sin pasar por ningún use case
    if es_cascada(instance, origin):
        _outbox.membresia_borrada(instance.hogar_id, instance.usuario_id)


# Borrar una categoría deja sus movimientos con categoria=NULL (on_delete=SET_NULL)… con un UPDATE en bloque
# que NO emite post_save. finanzas/infrastructure/signals/receivers.py lo resuelve para el dashboard y los
# presupuestos (con los meses afectados); aquí, al lado y con la misma técnica, para Kafka: sin esto, las
# estadísticas seguirían contando esos gastos en una categoría que ya no existe. pre_delete apunta qué movimientos
# tenía (después del UPDATE ya no se pueden encontrar) y post_delete, con el UPDATE hecho, publica su nuevo estado.
# Las subcategorías (CASCADE) pasan por aquí también.
@receiver(pre_delete, sender=Categoria, dispatch_uid="eventos_categoria_va_a_borrarse")
def antes_de_borrar_categoria(sender, instance, origin=None, **kwargs):
    # Si se borra el hogar entero, sus movimientos se van también, y ya tienen su tombstone (arriba): publicarlos
    # antes como "cambiados" sería una consulta por categoría y el doble de filas en el outbox para nada
    if getattr(origin, "model", type(origin)) is Hogar:
        return
    instance._movimientos_afectados = list(instance.movimientos.values_list("pk", flat=True))


@receiver(post_delete, sender=Categoria, dispatch_uid="eventos_categoria_borrada")
def al_borrar_categoria(sender, instance, **kwargs):
    if ids := getattr(instance, "_movimientos_afectados", None):
        _outbox.movimientos_cambiados(ids)
```

- **Movimientos y membresías, solo en cascada** (`es_cascada`, 88a §2.7). Lo demás lo publica el *use case*.
- **Borrar una categoría** deja sus movimientos con `categoria = NULL` (`on_delete=SET_NULL`) con un `UPDATE` que no emite `post_save`. `pre_delete` apunta qué movimientos tenía; `post_delete`, con el `UPDATE` ya hecho, publica su estado nuevo. No es una cascada de otra app: es la propia base de datos cambiando filas, y este es el sitio donde se ve.
- **Si lo que se borra es el hogar entero**, `antes_de_borrar_categoria` no apunta nada: sus categorías también se borran en la cascada, pero esos movimientos se van con el hogar y ya tienen su *tombstone*; publicarlos antes como «cambiados» sería una consulta por categoría y el doble de filas en el *outbox*. `origin` es una instancia (`hogar.delete()`) o un `QuerySet` (`Hogar.objects.filter(…).delete()`), y `getattr(origin, "model", type(origin))` da el modelo en los dos casos (88a §2.7).

---

## 10. informes: el PDF como *adapter*

El informe mensual (módulo 78): Celery Beat lo genera el día 1 para cada hogar; un miembro puede pedirlo a mano (`POST /informes/`, 202). El PDF lo maqueta WeasyPrint con los números del *dashboard*.

```text
informes/
├── application/
│   ├── generar_informe_use_case/
│   │   ├── dtos/
│   │   │   └── generar_informe_input_dto.py
│   │   ├── generar_informe_use_case.py
│   │   └── i_generar_informe_use_case.py
│   ├── listar_hogares_sin_informe_use_case/
│   │   ├── dtos/
│   │   │   └── listar_hogares_sin_informe_input_dto.py
│   │   ├── i_listar_hogares_sin_informe_use_case.py
│   │   └── listar_hogares_sin_informe_use_case.py
│   ├── listar_informes_use_case/
│   │   ├── dtos/
│   │   │   └── listar_informes_input_dto.py
│   │   ├── i_listar_informes_use_case.py
│   │   └── listar_informes_use_case.py
│   ├── obtener_informe_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_informe_input_dto.py
│   │   ├── i_obtener_informe_use_case.py
│   │   └── obtener_informe_use_case.py
│   ├── pedir_informe_use_case/
│   │   ├── dtos/
│   │   │   └── pedir_informe_input_dto.py
│   │   ├── i_pedir_informe_use_case.py
│   │   └── pedir_informe_use_case.py
│   ├── ports/
│   │   ├── i_datos_del_informe.py
│   │   └── i_maquetador.py
│   └── shared/
│       └── dtos/
│           ├── informe_listado_output_dto.py
│           └── informe_output_dto.py
├── domain/
│   ├── bo/
│   │   └── informe.py
│   ├── events/
│   │   ├── informe_generado_event.py
│   │   └── informe_pedido_event.py
│   ├── exceptions/
│   │   └── mes_futuro_exception.py
│   ├── read_models/
│   │   ├── datos_del_informe.py
│   │   └── informe_listado.py
│   ├── repositories/
│   │   ├── i_informe_command_repository.py
│   │   └── i_informe_query_service.py
│   └── services/
│       └── meses.py
├── infrastructure/
│   ├── api/
│   │   └── v1/
│   │       ├── presenters/
│   │       │   └── informe_presenter.py
│   │       ├── serializers/
│   │       │   ├── generar_informe_serializer.py
│   │       │   ├── informe_encolado_serializer.py
│   │       │   └── informe_serializer.py
│   │       ├── views/
│   │       │   └── informe_viewset.py
│   │       └── urls.py
│   ├── database/
│   │   ├── mappers/
│   │   │   └── informe_mapper.py
│   │   ├── models/
│   │   │   └── informe_mensual_model.py
│   │   └── repositories/
│   │       ├── informe_command_repository_orm.py
│   │       └── informe_query_service_orm.py
│   ├── finanzas/
│   │   └── datos_del_informe_en_finanzas.py
│   ├── messaging/
│   │   └── publicador_eventos_django.py
│   ├── pdf/
│   │   └── maquetador_weasyprint.py
│   ├── signals/
│   │   └── informes_signals.py
│   ├── tasks/
│   │   ├── enviar_informe_task.py
│   │   ├── generar_informe_task.py
│   │   └── generar_informes_mensuales_task.py
│   └── container.py
├── templates/
│   └── informes/
│       ├── email_informe.html
│       ├── email_informe.txt
│       └── mensual.html
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
├── apps.py
├── models.py
└── tasks.py
```

```python
# informes/domain/bo/informe.py — el informe mensual en PDF (módulos 78 y 88)
from dataclasses import dataclass
from datetime import datetime

from core.domain.vo.mes import Mes


@dataclass(eq=False)
class Informe:
    """Uno por hogar y mes: regenerarlo reemplaza su PDF (el nombre del archivo cambia: la caché no sirve el viejo)."""

    hogar_id: int
    mes: Mes
    archivo: str = ""
    tamano: int = 0
    generado_por_id: int | None = None  # None: lo generó Celery Beat, el día 1
    enviado_en: datetime | None = None  # cuándo se mandó a los miembros
    id: int | None = None

    @property
    def automatico(self) -> bool:
        return self.generado_por_id is None

    def mandar(self, pedido: bool, ahora: datetime) -> bool:
        """¿Se manda ahora a los miembros? Si lo pide alguien, cada vez que lo pide; el automático, una sola vez:
        la coordinadora relanzada o una tarea que se vuelve a entregar lo generan otra vez, pero el email no sale
        dos veces."""
        if not pedido or (self.automatico and self.enviado_en is not None):
            return False
        self.enviado_en = ahora
        return True
```

```python
# informes/domain/services/meses.py — de qué meses se puede generar un informe (módulos 78 y 88)
from datetime import date, datetime

from core.domain.vo.mes import Mes
from informes.domain.exceptions.mes_futuro_exception import MesFuturoException


def comprobar_mes(mes: Mes, hoy: date) -> Mes:
    """No se genera el informe de un mes que aún no ha empezado (el mes en curso sí: "lo que llevamos")."""
    if mes.inicio > hoy:
        raise MesFuturoException()
    return mes


HORA_INFORMES = 7  # la hora DEL HOGAR a la que sale el informe del mes anterior


def mes_a_informar(ahora_local: datetime) -> Mes | None:
    """El mes cuyo informe toca a esa hora local: el anterior, si allí ya es día 1 y son las 7:00. Si no, None.
    "Este mes" es el de la zona del hogar (módulo 77): en Los Ángeles, el 1 de noviembre empieza nueve horas después
    que en Madrid, y un informe de octubre hecho a las 7:00 de Madrid se quedaría sin el último día."""
    if ahora_local.day != 1 or ahora_local.hour < HORA_INFORMES:
        return None
    return Mes.de(ahora_local.date()).anterior()
```

Lo que lleva el PDF son datos planos, en las palabras de los informes (`DatosDelInforme`). El *use case* se los pide a un *query port* propio, `IDatosDelInforme` (lo que el informe necesita de finanzas y hogares, como `IGastos` en tickets), y se los da al *port* de salida `IMaquetador`, que solo maqueta:

```python
# informes/domain/read_models/datos_del_informe.py — lo que lleva el PDF del mes (módulo 88)
#
# Datos planos, en las palabras de los informes: los reúne el use case con IDatosDelInforme y se los da al
# maquetador, que no lee nada más. Las piezas solo existen dentro de DatosDelInforme: van en el mismo archivo.
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class CategoriaDelInforme:
    nombre: str  # la categoría principal (las subcategorías suman en su padre), o «Sin categoría»
    color: str
    total: Decimal
    porcentaje: Decimal


@dataclass(frozen=True, slots=True)
class PresupuestoDelInforme:
    categoria: str
    importe: Decimal
    gastado: Decimal
    porcentaje: int


@dataclass(frozen=True, slots=True)
class MovimientoDelInforme:
    fecha: date
    concepto: str
    cuenta: str
    importe: Decimal
    categoria: str | None  # «Padre › Hija» si es una subcategoría; None: sin categoría


@dataclass(frozen=True, slots=True)
class ResumenDelInforme:
    mes: date  # día 1: lo que espera el filtro |date de la plantilla
    gastos: Decimal
    ingresos: Decimal
    balance: Decimal
    variacion: Decimal | None  # frente al mes anterior, en %; None si el anterior no tuvo gastos
    por_categoria: tuple[CategoriaDelInforme, ...]
    presupuestos: tuple[PresupuestoDelInforme, ...]


@dataclass(frozen=True, slots=True)
class DatosDelInforme:
    hogar: str  # su nombre
    resumen: ResumenDelInforme  # los mismos números que el dashboard
    movimientos: tuple[MovimientoDelInforme, ...]  # ordenados por la categoría: {% regroup %} agrupa consecutivos
```

```python
# informes/application/ports/i_datos_del_informe.py — lo que el informe necesita de finanzas y hogares (módulo 88)
from abc import ABC, abstractmethod

from core.domain.vo.mes import Mes
from informes.domain.read_models.datos_del_informe import DatosDelInforme


class IDatosDelInforme(ABC):
    """Un query port: lo que el informe necesita leer de otras apps, en SUS palabras. El adapter
    (infrastructure/finanzas/) lo traduce a los query services de finanzas y al modelo de hogares."""

    @abstractmethod
    def del_mes(self, hogar_id: int, mes: Mes) -> DatosDelInforme:
        """El nombre del hogar, el resumen del mes (como el dashboard) y sus movimientos ordenados por la categoría."""
```

```python
# informes/application/ports/i_maquetador.py — el PDF del mes (módulo 88)
from abc import ABC, abstractmethod

from informes.domain.read_models.datos_del_informe import DatosDelInforme


class IMaquetador(ABC):
    """Convierte los datos del informe en un PDF. Solo maqueta: no lee nada más (los datos se los da el use case)."""

    @abstractmethod
    def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes: ...
```

El repositorio de escritura dice qué hace cada paso de la generación: `subir` devuelve el nombre del archivo nuevo, `guardar` devuelve el que reemplaza y `descartar` borra uno que se ha quedado huérfano. Y los dos eventos, con lo que necesita quien los publica:

```python
# informes/domain/repositories/i_informe_command_repository.py — el lado de escritura de los informes (módulo 88)
from abc import ABC, abstractmethod

from core.domain.vo.mes import Mes
from informes.domain.bo.informe import Informe


class IInformeCommandRepository(ABC):
    @abstractmethod
    def del_mes(self, hogar_id: int, mes: Mes) -> Informe | None:
        """Con el HOGAR bloqueado hasta el final de la transacción: dos generaciones a la vez van una detrás de otra y
        no crean dos (uno por hogar y mes). Bloquear el informe no basta: la primera vez todavía no existe."""

    @abstractmethod
    def subir(self, hogar_id: int, mes: Mes, pdf: bytes) -> str:
        """Sube el PDF con un nombre nuevo y lo devuelve. FUERA de la transacción: con S3 es red, y dentro el hogar
        seguiría bloqueado mientras tanto."""

    @abstractmethod
    def guardar(self, informe: Informe, archivo: str) -> str | None:
        """Guarda el informe con su archivo nuevo (ya subido). Devuelve el que tenía (para borrarlo), o None."""

    @abstractmethod
    def descartar(self, archivo: str) -> None:
        """Borra un archivo subido que ningún informe referencia: la transacción falló después de subirlo."""
```

```python
# informes/domain/events/informe_pedido_event.py (módulo 88)
from dataclasses import dataclass

from core.domain.vo.mes import Mes


@dataclass(frozen=True)
class InformePedidoEvent:
    """Generarlo en segundo plano: un PDF tarda segundos (módulo 78)."""

    hogar_id: int
    mes: Mes
    usuario_id: int | None
    enviar: bool
```

```python
# informes/domain/events/informe_generado_event.py (módulo 88)
from dataclasses import dataclass


@dataclass(frozen=True)
class InformeGeneradoEvent:
    informe_id: int
    enviar: bool  # por email a los miembros
    archivo_anterior: str | None  # el PDF que reemplaza: se borra cuando se confirme
```

```python
# informes/application/pedir_informe_use_case/pedir_informe_use_case.py (módulos 78 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from core.domain.vo.mes import Mes
from informes.application.pedir_informe_use_case.dtos.pedir_informe_input_dto import PedirInformeInputDTO
from informes.application.pedir_informe_use_case.i_pedir_informe_use_case import IPedirInformeUseCase
from informes.domain.events.informe_pedido_event import InformePedidoEvent
from informes.domain.services.meses import comprobar_mes


class PedirInformeUseCase(IPedirInformeUseCase):
    """Bajo demanda (POST /informes/): se genera en segundo plano y la API responde 202 al momento."""

    rol_minimo = Rol.MIEMBRO

    def __init__(self, *, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo, reloj: IReloj):
        self.eventos, self.uow, self.reloj = eventos, uow, reloj

    def ejecutar(self, entrada: PedirInformeInputDTO) -> Mes:
        entrada.actor.exigir(self.rol_minimo)
        if entrada.enviar:  # un email con adjunto a cada miembro: cosa de quien administra el hogar
            entrada.actor.exigir(Rol.ADMIN)
        mes = comprobar_mes(entrada.mes, self.reloj.hoy())
        with self.uow:
            self.eventos.publicar(InformePedidoEvent(entrada.hogar_id, mes, entrada.actor.usuario_id, entrada.enviar))
        return mes
```

```python
# informes/application/generar_informe_use_case/generar_informe_use_case.py (módulos 78 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from informes.application.generar_informe_use_case.dtos.generar_informe_input_dto import GenerarInformeInputDTO
from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_maquetador import IMaquetador
from informes.application.shared.dtos.informe_output_dto import InformeOutputDTO
from informes.domain.bo.informe import Informe
from informes.domain.events.informe_generado_event import InformeGeneradoEvent
from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository


class GenerarInformeUseCase(IGenerarInformeUseCase):
    """Genera (o regenera) el PDF del mes. Idempotente: un informe por hogar y mes, y el automático se manda una vez.
    Lo pide una tarea."""

    def __init__(
        self,
        *,
        informes: IInformeCommandRepository,
        datos: IDatosDelInforme,
        maquetador: IMaquetador,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.informes, self.datos, self.maquetador, self.eventos = informes, datos, maquetador, eventos
        self.uow, self.reloj = uow, reloj

    def ejecutar(self, entrada: GenerarInformeInputDTO) -> InformeOutputDTO:
        hogar_id, mes = entrada.hogar_id, entrada.mes
        datos = self.datos.del_mes(hogar_id, mes)  # lo que lleva el PDF, de finanzas y hogares
        pdf = self.maquetador.pdf(datos)  # FUERA de la transacción: puede tardar segundos
        archivo = self.informes.subir(hogar_id, mes, pdf)  # también fuera: con S3 es red
        try:
            with self.uow:
                informe = self.informes.del_mes(hogar_id, mes) or Informe(hogar_id=hogar_id, mes=mes)
                informe.generado_por_id, informe.tamano = entrada.usuario_id, len(pdf)
                enviar = informe.mandar(entrada.enviar, self.reloj.ahora())
                anterior = self.informes.guardar(informe, archivo)
                self.eventos.publicar(InformeGeneradoEvent(informe.id, enviar, anterior))
        except BaseException:
            self.informes.descartar(archivo)  # solo si ningún informe lo referencia: no quedan huérfanos
            raise
        return InformeOutputDTO.desde_bo(informe)
```

- **`PedirInformeUseCase` no genera nada**: comprueba el mes (con `IReloj.hoy()`) y publica `InformePedidoEvent`; el publicador encola la *task* al confirmar. La API responde 202 al momento.
- **`GenerarInformeUseCase` reúne los datos y después maqueta**: pide `DatosDelInforme` a `IDatosDelInforme` y se los da a `IMaquetador.pdf(datos)`. El maquetador no sabe de dónde salen ni lee la base de datos: se prueba con unos datos escritos a mano, y otra implementación (otro motor de PDF, un servicio aparte) recibiría exactamente lo mismo.
- **`GenerarInformeUseCase` maqueta fuera de la transacción** (segundos) y guarda dentro, con **el hogar bloqueado** (`del_mes` lo hace en el repositorio): dos generaciones a la vez no crean dos. Bloquear el informe no bastaría: la primera vez no existe, y un `FOR UPDATE` sin filas no bloquea nada (módulo 78).
- **`Informe.mandar` decide si se manda el email**, en el dominio: si lo pide alguien, cada vez; el automático, una sola vez (`enviado_en`), aunque la coordinadora se relance o la tarea se vuelva a entregar. La fecha la da `IReloj.ahora()`.
- **El PDF anterior se borra al confirmar**, y solo si el nuevo está guardado (`InformeGeneradoEvent.archivo_anterior`).
- **La *task* de Beat del día 1 también lee por la frontera**: `ListarHogaresSinInformeUseCase` le dice qué hogares tuvieron movimientos ese mes y aún no tienen su informe. La reserva de cada hogar (`cache.add`, para no encolar dos veces lo que espera en la cola) es de la *task*: es infraestructura, como la propia cola.

`IDatosDelInforme` lo implementa el *adapter* hacia otras apps (`infrastructure/finanzas/`, el *anti-corruption layer*, como `GastosEnFinanzas` en tickets). Lee con dos *query services* de finanzas los mismos números que el *dashboard* y los movimientos del mes (`MovimientoDelMes`, con el nombre de la cuenta y de la categoría), y el nombre del hogar con su modelo (`hogares.models`, que se ofrece para leer), y lo traduce a los *read models* de los informes:

```python
# informes/infrastructure/finanzas/datos_del_informe_en_finanzas.py — IDatosDelInforme con finanzas (módulo 88)
#
# Lee con los query services de finanzas (el lado de lectura se puede compartir) y con el modelo de hogares, y lo
# traduce a los read models de los informes. Es la única pieza de informes que conoce finanzas por dentro
# (anti-corruption layer).
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery
from finanzas.infrastructure.database.repositories.dashboard_query_service_orm import DashboardQueryServiceORM
from finanzas.infrastructure.database.repositories.movimiento_query_service_orm import MovimientoQueryServiceORM
from hogares.models import Hogar as HogarModel
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.domain.read_models.datos_del_informe import (
    CategoriaDelInforme,
    DatosDelInforme,
    MovimientoDelInforme,
    PresupuestoDelInforme,
    ResumenDelInforme,
)


class DatosDelInformeEnFinanzas(IDatosDelInforme):
    def del_mes(self, hogar_id, mes):
        # los mismos números que el dashboard (módulo 77): el query service de finanzas
        d = DashboardQueryServiceORM().resumen(DashboardQuery(hogar_id, mes))
        resumen = ResumenDelInforme(
            mes=d.mes,
            gastos=d.gastos,
            ingresos=d.ingresos,
            balance=d.balance,
            variacion=d.variacion,
            por_categoria=tuple(CategoriaDelInforme(c.nombre, c.color, c.total, c.porcentaje) for c in d.por_categoria),
            presupuestos=tuple(
                PresupuestoDelInforme(p.categoria, p.importe, p.gastado, p.porcentaje) for p in d.presupuestos
            ),
        )
        movimientos = tuple(  # del_mes() los da ordenados por la categoría
            MovimientoDelInforme(m.fecha, m.concepto, m.cuenta, m.importe, m.categoria)
            for m in MovimientoQueryServiceORM().del_mes(hogar_id, mes)
        )
        nombre = HogarModel.objects.values_list("nombre", flat=True).get(pk=hogar_id)
        return DatosDelInforme(hogar=nombre, resumen=resumen, movimientos=movimientos)
```

El maquetador recibe esos datos y solo maqueta: no importa finanzas ni hogares. La plantilla del módulo 78 recibe el nombre del hogar como texto, así que sus dos `{{ hogar.nombre }}` pasan a `{{ hogar }}` (`resumen`, `movimientos` y `generado` traen los campos que la plantilla ya usa):

```diff
--- backend/informes/templates/informes/mensual.html   (módulo 78)
+++ backend/informes/templates/informes/mensual.html   (módulo 88)
@@ -5 +5 @@
-<title>{% translate "Informe mensual" %} · {{ hogar.nombre }}</title>
+<title>{% translate "Informe mensual" %} · {{ hogar }}</title>
@@ -34 +34 @@
-  <p class="sub cabecera">{{ hogar.nombre }} · {{ resumen.mes|date:"F Y"|capfirst }}</p>
+  <p class="sub cabecera">{{ hogar }} · {{ resumen.mes|date:"F Y"|capfirst }}</p>
```

```python
# informes/infrastructure/pdf/maquetador_weasyprint.py — IMaquetador: plantilla de Django + WeasyPrint (módulos 78 y 88)
from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone, translation
from weasyprint import HTML, URLFetcher

from informes.application.ports.i_maquetador import IMaquetador
from informes.domain.read_models.datos_del_informe import DatosDelInforme


def contexto(datos: DatosDelInforme) -> dict:
    return {
        "hogar": datos.hogar,
        "resumen": datos.resumen,
        "movimientos": datos.movimientos,
        "generado": timezone.localtime(),
    }


class MaquetadorWeasyPrint(IMaquetador):
    """Solo maqueta: los datos llegan hechos, así que no lee la base de datos ni conoce otras apps."""

    def pdf(self, datos, idioma=None):
        with translation.override(idioma or settings.LANGUAGE_CODE):
            html = render_to_string("informes/mensual.html", contexto(datos))
        # Sin red ni disco: el informe no necesita nada de fuera (estilos y datos van dentro del HTML). Así, una URL
        # en el HTML o el CSS no podría pedir http://169.254.169.254/… (SSRF) ni leer file:///etc/… del servidor
        return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={"data"})).write_pdf()
```

```python
# informes/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de los informes (módulos 78 y 88)
from celery import current_app
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils.module_loading import import_string

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from informes.domain.events.informe_generado_event import InformeGeneradoEvent
from informes.domain.events.informe_pedido_event import InformePedidoEvent
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
from informes.infrastructure.signals import informes_signals

# Las tareas por su nombre (Celery) y por su ruta estable (django.tasks): el publicador no importa tasks/
GENERAR = "informes.tasks.generar_informe"
ENVIAR = "informes.tasks.enviar_informe"


def _generado(e: InformeGeneradoEvent) -> None:
    if e.archivo_anterior:
        default_storage.delete(e.archivo_anterior)  # el PDF reemplazado, solo si el nuevo ya está guardado
    informe = InformeMensualModel.objects.select_related("hogar").get(pk=e.informe_id)
    informes_signals.informe_generado.send_robust(sender=InformeMensualModel, informe=informe, enviar=e.enviar)
    if e.enviar:
        for usuario_id in InformeQueryServiceORM().destinatarios(
            e.informe_id
        ):  # un email por destinatario (cada uno con sus reintentos)
            import_string(ENVIAR).enqueue(e.informe_id, usuario_id)


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case InformePedidoEvent(hogar_id=h, mes=mes, usuario_id=u, enviar=enviar):
                    transaction.on_commit(
                        lambda h=h, mes=mes, u=u, enviar=enviar: current_app.tasks[GENERAR].delay(
                            h, mes.inicio.isoformat(), u, enviar
                        )
                    )
                case InformeGeneradoEvent():
                    transaction.on_commit(lambda e=evento: _generado(e))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

```python
# informes/infrastructure/tasks/generar_informes_mensuales_task.py — la coordinadora de Celery Beat (módulos 26, 78 y 88)
import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from informes.application.listar_hogares_sin_informe_use_case.dtos.listar_hogares_sin_informe_input_dto import (
    ListarHogaresSinInformeInputDTO,
)
from informes.infrastructure import container
from informes.infrastructure.tasks.generar_informe_task import generar_informe

logger = logging.getLogger(__name__)


# name= explícito: el nombre de siempre, el que usa CELERY_BEAT_SCHEDULE (y la tabla de django-celery-beat)
@shared_task(name="informes.tasks.generar_informes_mensuales", ignore_result=True)
def generar_informes_mensuales() -> int:
    """Coordinadora, CADA HORA (Celery Beat): en cada zona horaria donde ya son las 7:00 del día 1, encola UNA tarea
    por hogar (módulo 26), no un bucle de horas. El resto del día 1 recoge lo que una hora caída se dejara."""
    pendientes = container.listar_hogares_sin_informe().ejecutar(ListarHogaresSinInformeInputDTO(timezone.now()))
    encolados = 0
    for hogar_id, mes in pendientes:
        # "Sin informe" son los YA generados: relanzada dentro de la misma hora (Beat que se reinicia), volvería a
        # encolar los que siguen en la cola. La reserva lo evita; el email, de todas formas, sale una vez
        # (Informe.mandar). Caduca antes de la siguiente hora, que recoge los que fallaron.
        if cache.add(f"informes:reservado:{hogar_id}:{mes}", 1, timeout=50 * 60):
            generar_informe.delay(hogar_id, mes.inicio.isoformat())
            encolados += 1
    logger.info("Informes encolados: %s", encolados)
    return encolados
```

La decisión de "en qué zonas toca ya" (día 1 y las 7:00 **del hogar**, módulo 78) es una regla: vive en el dominio, `mes_a_informar` en `informes/domain/services/meses.py`. `ListarHogaresSinInformeUseCase` recibe la hora (`ahora`, con zona), pide al *query service* las zonas horarias de los hogares y, para cada una donde `mes_a_informar` devuelve un mes, los hogares de esa zona sin su informe: devuelve pares `(hogar_id, mes)`. La *task* solo encola.

```python
# informes/infrastructure/container.py — composition root de los informes (módulo 88)
from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from informes.application.generar_informe_use_case.generar_informe_use_case import GenerarInformeUseCase
from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
from informes.application.listar_hogares_sin_informe_use_case.i_listar_hogares_sin_informe_use_case import (
    IListarHogaresSinInformeUseCase,
)
from informes.application.listar_hogares_sin_informe_use_case.listar_hogares_sin_informe_use_case import (
    ListarHogaresSinInformeUseCase,
)
from informes.application.listar_informes_use_case.i_listar_informes_use_case import IListarInformesUseCase
from informes.application.listar_informes_use_case.listar_informes_use_case import ListarInformesUseCase
from informes.application.obtener_informe_use_case.i_obtener_informe_use_case import IObtenerInformeUseCase
from informes.application.obtener_informe_use_case.obtener_informe_use_case import ObtenerInformeUseCase
from informes.application.pedir_informe_use_case.i_pedir_informe_use_case import IPedirInformeUseCase
from informes.application.pedir_informe_use_case.pedir_informe_use_case import PedirInformeUseCase
from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint


def pedir_informe() -> IPedirInformeUseCase:
    return PedirInformeUseCase(eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(), reloj=RelojDjango())


def generar_informe() -> IGenerarInformeUseCase:
    return GenerarInformeUseCase(
        informes=InformeCommandRepositoryORM(),
        datos=DatosDelInformeEnFinanzas(),
        maquetador=MaquetadorWeasyPrint(),
        eventos=PublicadorEventosDjango(),
        uow=UnidadDeTrabajoDjango(),
        reloj=RelojDjango(),
    )


# ── Lectura ──
def listar_informes() -> IListarInformesUseCase:
    return ListarInformesUseCase(informes=InformeQueryServiceORM())


def obtener_informe() -> IObtenerInformeUseCase:
    return ObtenerInformeUseCase(informes=InformeQueryServiceORM())


def listar_hogares_sin_informe() -> IListarHogaresSinInformeUseCase:
    return ListarHogaresSinInformeUseCase(informes=InformeQueryServiceORM())
```

La API lista, enseña y descarga con `ListarInformesUseCase` y `ObtenerInformeUseCase` (el mes de la URL, `AAAA-MM`, es la clave):

```python
# informes/infrastructure/api/v1/views/informe_viewset.py — adapter de entrada HTTP (módulos 78 y 88)
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.domain.vo.mes import Mes
from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
from informes.application.listar_informes_use_case.dtos.listar_informes_input_dto import ListarInformesInputDTO
from informes.application.obtener_informe_use_case.dtos.obtener_informe_input_dto import ObtenerInformeInputDTO
from informes.application.pedir_informe_use_case.dtos.pedir_informe_input_dto import PedirInformeInputDTO
from informes.infrastructure import container
from informes.infrastructure.api.v1.presenters.informe_presenter import presentar
from informes.infrastructure.api.v1.serializers.generar_informe_serializer import GenerarInformeSerializer
from informes.infrastructure.api.v1.serializers.informe_encolado_serializer import InformeEncoladoSerializer
from informes.infrastructure.api.v1.serializers.informe_serializer import InformeSerializer
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel


class InformeViewSet(DelHogarViewSet):
    """Informes mensuales en PDF: /informes/ · /informes/2026-10/ · /informes/2026-10/pdf/"""

    modelo = InformeMensualModel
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

    def _leer(self):
        """El informe del mes de la URL (AAAA-MM), o 404."""
        anio, mes = map(int, self.kwargs["mes"].split("-"))
        try:
            entrada = ObtenerInformeInputDTO(self.hogar.pk, self.actor, Mes(anio, mes))
        except ValueError as e:  # mes 13
            raise Http404 from e
        informe = container.obtener_informe().ejecutar(entrada)
        if informe is None:
            raise Http404
        return informe

    def list(self, request, *args, **kwargs):
        informes = container.listar_informes().ejecutar(ListarInformesInputDTO(self.hogar.pk, self.actor))
        return Response(self.get_serializer([presentar(i) for i in informes], many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(presentar(self._leer())).data)

    @extend_schema(request=GenerarInformeSerializer, responses={202: InformeEncoladoSerializer})
    def create(self, request, *args, **kwargs):
        """Genera (o regenera) un informe bajo demanda, en segundo plano."""
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        pedido = PedirInformeInputDTO(self.hogar.pk, self.actor, **entrada.validated_data)
        mes = container.pedir_informe().ejecutar(pedido)
        # 202: aceptado, aún sin hacer. Location dice dónde estará el informe y Retry-After cuándo mirar (el PDF tarda
        # 1-2 s en el worker). Angular no mira: le avisa la notificación (módulo 76)
        ubicacion = self.reverse_action("detail", kwargs={"hogar_pk": self.hogar.pk, "mes": str(mes)})
        return Response(
            {"mes": str(mes), "estado": "generando"},
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": ubicacion, "Retry-After": "2"},
        )

    @extend_schema(responses={(200, "application/pdf"): OpenApiResponse(description="El PDF")})
    @action(detail=True, methods=["get"])
    def pdf(self, request, *args, **kwargs):
        informe = self._leer()
        return FileResponse(  # se envía por trozos, sin cargar el PDF entero en memoria
            default_storage.open(informe.archivo, "rb"),
            as_attachment=True,  # Content-Disposition: attachment; filename="…" (lo lee Angular, módulo 51)
            filename=f"gastos-{self.hogar.nombre}-{informe.mes:%Y-%m}.pdf",
            content_type="application/pdf",
        )
```

---

## 11. notificaciones: Channels como *adapter*

Las notificaciones (módulo 76) escuchan las *signals* de las demás apps, escriben un aviso por persona en su idioma y lo empujan por WebSocket (Channels). Lo que cambia: `NotificarUseCase` con sus interfaces, y Channels repartido en dos *adapters*: `websocket/` (entrada: *consumers*, el *middleware* del *ticket* de conexión, *routing*, orígenes permitidos) y `realtime/` (salida: enviar a un grupo de la *channel layer*).

![Los dos caminos de un aviso. Persistente, con el presupuesto superado: la signal presupuesto_superado de finanzas llega a receivers.py, que elige el texto y los destinatarios (miembros_de) y pide NotificarUseCase; este lee miembros e idiomas con IDestinatarios, traduce con ITraductor, guarda todas en un INSERT y publica NotificacionesCreadasEvent; el publicador, con on_commit, llama a emitir_a_usuario al confirmar, la channel layer lo lleva a NotificacionesConsumer y de ahí al navegador, y si email=True encola la task del correo. Efímero: movimientos_cambiados llega a receivers.py, que agrupa con agrupar, la task emitir_evento_hogar llama a emitir_a_hogar y el consumer avisa a la página, sin use case ni base de datos](img/88c-notificaciones.svg)

```text
notificaciones/
├── application/
│   ├── contar_no_leidas_use_case/
│   │   ├── dtos/
│   │   │   └── contar_no_leidas_input_dto.py
│   │   ├── contar_no_leidas_use_case.py
│   │   └── i_contar_no_leidas_use_case.py
│   ├── listar_notificaciones_use_case/
│   │   ├── dtos/
│   │   │   └── listar_notificaciones_input_dto.py
│   │   ├── i_listar_notificaciones_use_case.py
│   │   └── listar_notificaciones_use_case.py
│   ├── notificar_use_case/
│   │   ├── dtos/
│   │   │   └── notificar_input_dto.py
│   │   ├── i_notificar_use_case.py
│   │   └── notificar_use_case.py
│   ├── obtener_estado_inicial_use_case/
│   │   ├── dtos/
│   │   │   ├── estado_inicial_output_dto.py
│   │   │   └── obtener_estado_inicial_input_dto.py
│   │   ├── i_obtener_estado_inicial_use_case.py
│   │   └── obtener_estado_inicial_use_case.py
│   ├── obtener_notificacion_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_notificacion_input_dto.py
│   │   ├── i_obtener_notificacion_use_case.py
│   │   └── obtener_notificacion_use_case.py
│   ├── ports/
│   │   ├── i_destinatarios.py
│   │   └── i_traductor.py
│   └── shared/
│       └── dtos/
│           ├── notificacion_listada_output_dto.py
│           └── notificacion_output_dto.py
├── domain/
│   ├── bo/
│   │   └── notificacion.py
│   ├── enums/
│   │   └── tipo_notificacion.py
│   ├── events/
│   │   └── notificaciones_creadas_event.py
│   ├── read_models/
│   │   └── notificacion_listada.py
│   └── repositories/
│       ├── queries/
│       │   └── notificaciones_query.py
│       ├── i_notificacion_command_repository.py
│       └── i_notificacion_query_service.py
├── infrastructure/
│   ├── api/
│   │   └── v1/
│   │       ├── presenters/
│   │       │   └── notificacion_presenter.py
│   │       ├── serializers/
│   │       │   ├── leer_serializer.py
│   │       │   ├── notificacion_serializer.py
│   │       │   └── ticket_ws_serializer.py
│   │       ├── views/
│   │       │   ├── notificacion_viewset.py
│   │       │   ├── paginacion_notificaciones.py
│   │       │   └── ticket_websocket_view.py
│   │       └── urls.py
│   ├── database/
│   │   ├── models/
│   │   │   └── notificacion_model.py
│   │   ├── repositories/
│   │   │   ├── destinatarios_orm.py
│   │   │   ├── notificacion_command_repository_orm.py
│   │   │   └── notificacion_query_service_orm.py
│   │   └── services/
│   │       └── marcar_leidas.py
│   ├── i18n/
│   │   └── traductor_django.py
│   ├── messaging/
│   │   └── publicador_eventos_django.py
│   ├── realtime/
│   │   ├── grupos.py
│   │   └── tiempo_real.py
│   ├── signals/
│   │   └── receivers.py
│   ├── tasks/
│   │   ├── emitir_evento_hogar_task.py
│   │   └── enviar_email_notificacion_task.py
│   ├── websocket/
│   │   ├── consumers.py
│   │   ├── middleware.py
│   │   └── routing.py
│   └── container.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
├── apps.py
├── models.py
└── tasks.py
```

```python
# notificaciones/domain/bo/notificacion.py — un aviso para una persona (módulos 76 y 88)
from dataclasses import dataclass, field

from notificaciones.domain.enums.tipo_notificacion import TipoNotificacion

MAX_TITULO = 150


@dataclass(eq=False)
class Notificacion:
    """Ya escrita en el idioma de su destinatario: se guarda tal cual se enseña."""

    usuario_id: int
    tipo: TipoNotificacion
    titulo: str
    mensaje: str = ""
    hogar_id: int | None = None
    enlace: str = ""  # ruta del frontend: /hogares/3/tickets/7
    datos: dict = field(default_factory=dict)
    id: int | None = None

    def __post_init__(self):
        self.tipo = TipoNotificacion(self.tipo)
        self.titulo = self.titulo[:MAX_TITULO]
        self.datos = {k: str(v) for k, v in self.datos.items()}  # JSON sin sorpresas: Decimal, fechas… como texto
```

```python
# notificaciones/application/ports/i_destinatarios.py (módulo 88)
from abc import ABC, abstractmethod


class IDestinatarios(ABC):
    """Quién recibe los avisos: lectura entre apps (los usuarios y sus idiomas, las membresías)."""

    @abstractmethod
    def idiomas(self, usuario_ids: list[int]) -> dict[int, str]:
        """{usuario: idioma} de los que existen."""

    @abstractmethod
    def miembros_activos(self, hogar_id: int) -> list[int]: ...

    @abstractmethod
    def hogares(self, usuario_id: int) -> list[int]:
        """Los hogares de los que es miembro (los grupos de su WebSocket)."""
```

```python
# notificaciones/application/ports/i_traductor.py (módulo 88)
from abc import ABC, abstractmethod


class ITraductor(ABC):
    @abstractmethod
    def traducir(self, plantilla: object, idioma: str, contexto: dict) -> str:
        """`plantilla` es opaca para el núcleo (en Django, un texto perezoso de gettext con marcadores %(x)s)."""
```

```python
# notificaciones/application/notificar_use_case/notificar_use_case.py (módulos 76 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from notificaciones.application.notificar_use_case.dtos.notificar_input_dto import NotificarInputDTO
from notificaciones.application.notificar_use_case.i_notificar_use_case import INotificarUseCase
from notificaciones.application.ports.i_destinatarios import IDestinatarios
from notificaciones.application.ports.i_traductor import ITraductor
from notificaciones.application.shared.dtos.notificacion_output_dto import NotificacionOutputDTO
from notificaciones.domain.bo.notificacion import Notificacion
from notificaciones.domain.events.notificaciones_creadas_event import NotificacionesCreadasEvent
from notificaciones.domain.repositories.i_notificacion_command_repository import INotificacionCommandRepository


class NotificarUseCase(INotificarUseCase):
    """Una notificación por persona, en SU idioma (RNF7), y el aviso en tiempo real al confirmar.

    Lo piden los receivers: las demás apps no saben que existen las notificaciones, solo emiten señales (módulo 15).
    No exige rol: no lo pide una persona, lo pide lo que ha pasado en otra app.
    """

    def __init__(
        self,
        *,
        notificaciones: INotificacionCommandRepository,
        destinatarios: IDestinatarios,
        traductor: ITraductor,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.notificaciones, self.destinatarios, self.traductor = notificaciones, destinatarios, traductor
        self.eventos, self.uow = eventos, uow

    def ejecutar(self, entrada: NotificarInputDTO) -> list[NotificacionOutputDTO]:
        usuarios = list(entrada.usuarios)
        if entrada.miembros_de is not None:
            usuarios += self.destinatarios.miembros_activos(entrada.miembros_de)
        idiomas = self.destinatarios.idiomas(usuarios)
        nuevas = [
            Notificacion(
                usuario_id=usuario_id,
                tipo=entrada.tipo,
                titulo=self.traductor.traducir(entrada.titulo, idioma, entrada.contexto),
                mensaje=self.traductor.traducir(entrada.mensaje, idioma, entrada.contexto) if entrada.mensaje else "",
                hogar_id=entrada.hogar_id,
                enlace=entrada.enlace,
                datos=entrada.contexto,
            )
            for usuario_id, idioma in idiomas.items()
        ]
        with self.uow:
            self.notificaciones.crear_varias(nuevas)
            if nuevas:
                self.eventos.publicar(NotificacionesCreadasEvent(tuple(x.id for x in nuevas), entrada.email))
        return [NotificacionOutputDTO.desde_bo(x) for x in nuevas]
```

- **El texto se traduce en el *use case***, por destinatario: `ITraductor` es un *port* (`gettext` con `override(idioma)` en el *adapter*). La plantilla es opaca para el núcleo.
- **Una notificación por persona, en un `INSERT`**, y el aviso por WebSocket (y el email, si toca) al confirmar.

```python
# notificaciones/infrastructure/realtime/tiempo_real.py — Channels: empujar avisos a los sockets (módulos 76 y 88)
#
# Un adapter de salida como cualquier otro: el núcleo no sabe que hay WebSockets.
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from notificaciones.infrastructure.realtime import grupos

logger = logging.getLogger(__name__)


def _enviar(grupo: str, mensaje: dict) -> None:
    """Un fallo de la channel layer (Redis caído) nunca debe romper la operación que avisa."""
    try:
        async_to_sync(get_channel_layer().group_send)(grupo, mensaje)
    except Exception:
        logger.exception("No se pudo enviar al grupo %s", grupo)


def datos_ws(n) -> dict:
    return {
        "id": n.pk,
        "tipo": n.tipo,
        "titulo": n.titulo,
        "mensaje": n.mensaje,
        "enlace": n.enlace,
        "hogar": n.hogar_id,
        "creado": n.creado.isoformat(),
    }


def emitir_a_hogar(hogar_id: int, evento: str, datos: dict | None = None) -> None:
    """Aviso efímero a todos los conectados de un hogar ("algo ha cambiado": refresca)."""
    _enviar(
        grupos.de_hogar(hogar_id),
        {"type": "hogar.evento", "evento": evento, "hogar": hogar_id, "datos": datos or {}},
    )


def emitir_a_usuario(usuario_id: int, tipo: str, datos: dict) -> None:
    _enviar(grupos.de_usuario(usuario_id), {"type": tipo, "datos": datos})


def avisar_cambio_de_grupos(usuario_id: int) -> None:
    """La membresía cambió: el consumer se cierra para que el cliente reconecte con los grupos nuevos."""
    emitir_a_usuario(usuario_id, "grupos.cambiados", {})
```

```python
# notificaciones/infrastructure/i18n/traductor_django.py — ITraductor con el i18n de Django (módulos 46 y 88)
from django.utils import translation

from notificaciones.application.ports.i_traductor import ITraductor


class TraductorDjango(ITraductor):
    def traducir(self, plantilla, idioma: str, contexto: dict) -> str:
        # `plantilla`: un gettext_lazy con marcadores %(nombre)s; se traduce en el idioma de cada destinatario (RNF7)
        with translation.override(idioma):
            return str(plantilla) % contexto
```

```python
# notificaciones/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las notificaciones (módulos 76 y 88)
from django.db import transaction
from django.utils.module_loading import import_string

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from notificaciones.domain.events.notificaciones_creadas_event import NotificacionesCreadasEvent
from notificaciones.infrastructure.database.models.notificacion_model import Notificacion as NotificacionModel
from notificaciones.infrastructure.realtime.tiempo_real import datos_ws, emitir_a_usuario

ENVIAR_EMAIL = "notificaciones.tasks.enviar_email_notificacion"  # su ruta estable (django.tasks)


def _al_confirmar(ids: tuple[int, ...], email: bool) -> None:
    for n in NotificacionModel.objects.filter(pk__in=ids).order_by("pk"):
        emitir_a_usuario(n.usuario_id, "notificacion.nueva", datos_ws(n))
        if email:
            import_string(ENVIAR_EMAIL).enqueue(n.pk)


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case NotificacionesCreadasEvent(ids=ids, email=email):
                    transaction.on_commit(lambda ids=ids, email=email: _al_confirmar(ids, email))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

Los *receivers* son *adapters* de entrada: eligen el texto y los destinatarios y piden `NotificarUseCase`. Los avisos efímeros (refrescar una lista, mover una barra de progreso) van directos al *adapter* de tiempo real:

```diff
--- backend/notificaciones/receivers.py   (módulo 87)
+++ backend/notificaciones/infrastructure/signals/receivers.py   (módulo 88)
@@ -1,26 +1,38 @@
-"""Traduce lo que pasa en el dominio (signals de las demás apps) en avisos para las personas.
+# notificaciones/infrastructure/signals/receivers.py — lo que pasa en las demás apps (sus signals), convertido en
+# avisos para las personas (módulos 15, 76 y 88)
+#
+# Las demás apps no saben que existen las notificaciones: solo emiten señales. Estos receivers son adapters de
+# entrada: eligen el texto y los destinatarios y piden NotificarUseCase; los avisos efímeros (refrescar una
+# lista, mover una barra de progreso) van directos al adapter de tiempo real.
 
-Las demás apps no saben que existen las notificaciones: solo emiten señales (módulo 15).
-"""
-
-from django.contrib.auth import get_user_model
 from django.db import transaction
-from django.db.models.signals import post_delete, post_save
+from django.db.models.signals import post_delete
 from django.dispatch import receiver
 from django.utils.translation import gettext_lazy as _
 
-from core.agrupar import agrupar
+from core.infrastructure.signals.red_de_seguridad import es_cascada
+from core.infrastructure.tasks.agrupar import agrupar
 from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados, presupuesto_superado
+from hogares.infrastructure.signals.hogares_signals import miembros_cambiados
 from hogares.models import Membresia
+from importaciones.infrastructure.signals.importaciones_signals import (
+    importacion_analizada,
+    importacion_progreso,
+    importacion_terminada,
+)
 from importaciones.models import Importacion
-from importaciones.signals import importacion_analizada, importacion_progreso, importacion_terminada
-from informes.signals import informe_generado
+from informes.infrastructure.signals.informes_signals import informe_generado
+from notificaciones.application.notificar_use_case.dtos.notificar_input_dto import NotificarInputDTO
+from notificaciones.domain.enums.tipo_notificacion import TipoNotificacion as T
+from notificaciones.infrastructure import container
+from notificaciones.infrastructure.realtime.tiempo_real import avisar_cambio_de_grupos, emitir_a_hogar
+from notificaciones.infrastructure.tasks.emitir_evento_hogar_task import emitir_evento_hogar
+from tickets.infrastructure.signals.tickets_signals import ticket_terminado
 from tickets.models import Ticket
-from tickets.signals import ticket_terminado
 
-from .models import Notificacion
-from .services import avisar_cambio_de_grupos, emitir_a_hogar, notificar
 
-T = Notificacion.Tipo
+def notificar(**datos) -> None:
+    container.notificar().ejecutar(NotificarInputDTO(**datos))
+
 
 # ── Tickets ──
@@ -51,5 +63,5 @@ def al_terminar_ticket(sender, ticket, **kwargs):
     tipo, titulo, mensaje = TEXTOS_TICKET[ticket.estado]
     notificar(
-        [ticket.subido_por],
+        usuarios=(ticket.subido_por_id,),
         tipo=tipo,
         titulo=titulo,
@@ -59,5 +71,5 @@ def al_terminar_ticket(sender, ticket, **kwargs):
             "total": ticket.datos_ia.get("total") or "—",
         },
-        hogar=ticket.hogar,
+        hogar_id=ticket.hogar_id,
         enlace=f"/hogares/{ticket.hogar_id}/tickets/{ticket.pk}",
     )
@@ -74,5 +86,5 @@ def al_analizar(sender, importacion, **kwargs):
     if importacion.subido_por:
         notificar(
-            [importacion.subido_por],
+            usuarios=(importacion.subido_por_id,),
             tipo=T.IMPORTACION_LISTA,
             titulo=_("%(archivo)s está listo para revisar"),
@@ -83,5 +95,5 @@ def al_analizar(sender, importacion, **kwargs):
                 "duplicadas": importacion.duplicados,
             },
-            hogar=importacion.hogar,
+            hogar_id=importacion.hogar_id,
             enlace=_enlace(importacion),
         )
@@ -107,5 +119,5 @@ def al_terminar_importacion(sender, importacion, **kwargs):
         tipo, titulo, mensaje = T.IMPORTACION_ERROR, _("Error al importar %(archivo)s"), _("%(error)s")
     notificar(
-        [importacion.subido_por],
+        usuarios=(importacion.subido_por_id,),
         tipo=tipo,
         titulo=titulo,
@@ -117,5 +129,5 @@ def al_terminar_importacion(sender, importacion, **kwargs):
             "error": importacion.error,
         },
-        hogar=importacion.hogar,
+        hogar_id=importacion.hogar_id,
         enlace=_enlace(importacion),
     )
@@ -126,7 +138,6 @@ def al_terminar_importacion(sender, importacion, **kwargs):
 def al_superar_presupuesto(sender, presupuesto, **kwargs):
     p = presupuesto
-    miembros = get_user_model().objects.filter(membresias__hogar_id=p.hogar_id, is_active=True)
     notificar(
-        miembros,
+        miembros_de=p.hogar_id,
         tipo=T.PRESUPUESTO_SUPERADO,
         titulo=_("Presupuesto de %(categoria)s superado"),
@@ -138,5 +149,5 @@ def al_superar_presupuesto(sender, presupuesto, **kwargs):
             "mes": f"{p.mes:%m/%Y}",
         },
-        hogar=p.hogar,
+        hogar_id=p.hogar_id,
         enlace=f"/hogares/{p.hogar_id}/presupuestos?mes={p.mes:%Y-%m}",
         email=True,
@@ -146,19 +157,17 @@ def al_superar_presupuesto(sender, presupuesto, **kwargs):
 @receiver(movimientos_cambiados, dispatch_uid="notif_movimientos_cambiados")
 def al_cambiar_movimientos(sender, hogar_id, meses, **kwargs):
-    from .tasks import emitir_evento_hogar
-
     agrupar(f"ws-movimientos:{hogar_id}", 2, emitir_evento_hogar, hogar_id, "movimientos_cambiados")
 
 
 # ── Membresías: los grupos del socket dependen de ellas ──
-@receiver(post_save, sender=Membresia, dispatch_uid="notif_membresia_creada")
-def al_crear_membresia(sender, instance, created, **kwargs):
-    if created:
-        transaction.on_commit(lambda: avisar_cambio_de_grupos(instance.usuario_id))
+@receiver(miembros_cambiados, dispatch_uid="notif_miembros_cambiados")
+def al_cambiar_miembros(sender, usuario_id, **kwargs):
+    avisar_cambio_de_grupos(usuario_id)  # hogares la envía al confirmar un alta o una baja
 
 
 @receiver(post_delete, sender=Membresia, dispatch_uid="notif_membresia_borrada")
-def al_borrar_membresia(sender, instance, **kwargs):
-    transaction.on_commit(lambda: avisar_cambio_de_grupos(instance.usuario_id))
+def al_borrar_membresia(sender, instance, origin=None, **kwargs):
+    if es_cascada(instance, origin):  # borrar un hogar se lleva sus membresías sin pasar por ningún use case
+        transaction.on_commit(lambda: avisar_cambio_de_grupos(instance.usuario_id))
 
 
@@ -167,10 +176,10 @@ def al_borrar_membresia(sender, instance, **kwargs):
 def al_generar_informe(sender, informe, **kwargs):
     emitir_a_hogar(informe.hogar_id, "informes_cambiados", {"id": informe.pk})  # quien está en "Informes" lo ve
     notificar(
-        get_user_model().objects.filter(membresias__hogar_id=informe.hogar_id, is_active=True),
+        miembros_de=informe.hogar_id,
         tipo=T.INFORME_LISTO,
         titulo=_("Informe de %(mes)s disponible"),
         contexto={"mes": f"{informe.mes:%m/%Y}"},
-        hogar=informe.hogar,
+        hogar_id=informe.hogar_id,
         enlace=f"/hogares/{informe.hogar_id}/informes",
     )
```

El *consumer* de Channels pide su estado inicial (a qué hogares escuchar, cuántas sin leer) a un *use case* de consulta, `ObtenerEstadoInicialUseCase`; `grupos.py` (los nombres de los grupos) vive en `realtime/`, junto a quien envía: lo usan el *consumer* y el *adapter* de salida.

```diff
--- backend/notificaciones/consumers.py   (módulo 87)
+++ backend/notificaciones/infrastructure/websocket/consumers.py   (módulo 88)
@@ -1,9 +1,11 @@
+# notificaciones/infrastructure/websocket/consumers.py — adapter de entrada: el WebSocket (módulos 76 y 88)
 from channels.db import database_sync_to_async
 from channels.generic.websocket import AsyncJsonWebsocketConsumer
 
-from hogares.models import Membresia
-
-from . import grupos
-from .models import Notificacion
+from notificaciones.application.obtener_estado_inicial_use_case.dtos.obtener_estado_inicial_input_dto import (
+    ObtenerEstadoInicialInputDTO,
+)
+from notificaciones.infrastructure import container
+from notificaciones.infrastructure.realtime import grupos
 
 
@@ -19,10 +21,10 @@ class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
             await self.close(code=4401)
             return
-        hogares, no_leidas = await self._estado_inicial(usuario)
-        self.grupos = [grupos.de_usuario(usuario.pk), *(grupos.de_hogar(h) for h in hogares)]
+        estado = await self._estado_inicial(usuario.pk)
+        self.grupos = [grupos.de_usuario(usuario.pk), *(grupos.de_hogar(h) for h in estado.hogares)]
         for grupo in self.grupos:
             await self.channel_layer.group_add(grupo, self.channel_name)
         await self.accept()
-        await self.send_json({"tipo": "conectado", "no_leidas": no_leidas})
+        await self.send_json({"tipo": "conectado", "no_leidas": estado.no_leidas})
 
     async def disconnect(self, code):
@@ -47,5 +49,4 @@ class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
 
     @database_sync_to_async
-    def _estado_inicial(self, usuario):
-        hogares = list(Membresia.objects.filter(usuario=usuario).values_list("hogar_id", flat=True))
-        return hogares, Notificacion.objects.filter(usuario=usuario, leida=False).count()
+    def _estado_inicial(self, usuario_id):
+        return container.obtener_estado_inicial().ejecutar(ObtenerEstadoInicialInputDTO(usuario_id))
```

`config/asgi.py` monta el *middleware* desde su sitio nuevo:

```diff
diff --git a/backend/config/asgi.py b/backend/config/asgi.py
--- a/backend/config/asgi.py
+++ b/backend/config/asgi.py
@@ -9,6 +9,6 @@ from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
 from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
 
-from notificaciones.middleware import TicketAuthMiddleware  # noqa: E402
-from notificaciones.routing import websocket_urlpatterns  # noqa: E402
+from notificaciones.infrastructure.websocket.middleware import TicketAuthMiddleware  # noqa: E402
+from notificaciones.infrastructure.websocket.routing import websocket_urlpatterns  # noqa: E402
 
 application = ProtocolTypeRouter(
```

La API lista con un cursor (`ListarNotificacionesUseCase`, `PaginacionCursor`) y cuenta las no leídas con `ContarNoLeidasUseCase`; marcar como leídas es CRUD (88a §2.9):

```python
# notificaciones/infrastructure/api/v1/views/notificacion_viewset.py — adapter de entrada HTTP (módulos 76 y 88)
#
# Leer: use case de consulta → OutputDTO → presenter → el serializer de siempre. Marcar como leídas es CRUD
# (database/services/marcar_leidas.py): no tiene reglas ni efectos.
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.infrastructure.api.views import consultas
from notificaciones.application.contar_no_leidas_use_case.dtos.contar_no_leidas_input_dto import ContarNoLeidasInputDTO
from notificaciones.application.listar_notificaciones_use_case.dtos.listar_notificaciones_input_dto import (
    ListarNotificacionesInputDTO,
)
from notificaciones.application.obtener_notificacion_use_case.dtos.obtener_notificacion_input_dto import (
    ObtenerNotificacionInputDTO,
)
from notificaciones.infrastructure import container
from notificaciones.infrastructure.api.v1.presenters.notificacion_presenter import presentar
from notificaciones.infrastructure.api.v1.serializers.leer_serializer import LeerSerializer
from notificaciones.infrastructure.api.v1.serializers.notificacion_serializer import NotificacionSerializer
from notificaciones.infrastructure.api.v1.views.paginacion_notificaciones import PaginacionNotificaciones
from notificaciones.infrastructure.database.models.notificacion_model import Notificacion as NotificacionModel
from notificaciones.infrastructure.database.services.marcar_leidas import marcar_leidas

Contador = inline_serializer("Contador", {"no_leidas": serializers.IntegerField()})
Actualizadas = inline_serializer("Actualizadas", {"actualizadas": serializers.IntegerField()})


class NotificacionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Las notificaciones del usuario autenticado (de todos sus hogares). ?leida=false para las pendientes."""

    serializer_class = NotificacionSerializer
    pagination_class = PaginacionNotificaciones
    filterset_fields = ["leida", "tipo", "hogar"]

    def get_queryset(self):
        # El esquema OpenAPI (y la validación de ?leida, ?tipo, ?hogar) salen del modelo; los datos, del use case
        return NotificacionModel.objects.none()

    def list(self, request, *args, **kwargs):
        filtro = consultas.filtros(consultas.filterset_de_la_view(self, NotificacionModel), request, NotificacionModel)
        datos = filtro.form.cleaned_data
        entrada = ListarNotificacionesInputDTO(
            request.user.pk,
            leida=datos.get("leida"),
            tipo=datos.get("tipo") or None,
            hogar_id=datos["hogar"].pk if datos.get("hogar") else None,
            paginacion=self.paginator.paginacion(request),
        )
        pagina = container.listar_notificaciones().ejecutar(entrada)
        serializados = self.get_serializer([presentar(n) for n in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, serializados)

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"])
    def leer(self, request, *args, **kwargs):
        entrada = ObtenerNotificacionInputDTO(request.user.pk, consultas.id_de_la_url(self))
        if container.obtener_notificacion().ejecutar(entrada) is None:
            raise consultas.no_encontrado(NotificacionModel)  # 404 si no es suya
        marcar_leidas(request.user.pk, [entrada.notificacion_id])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=LeerSerializer, responses={200: Actualizadas})
    @action(detail=False, methods=["post"], url_path="leer-todas")
    def leer_todas(self, request, *args, **kwargs):
        """Sin `ids`, marca todas; con `ids`, solo esas."""
        datos = LeerSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        return Response({"actualizadas": marcar_leidas(request.user.pk, datos.validated_data.get("ids"))})

    @extend_schema(responses={200: Contador})
    @action(detail=False, methods=["get"], url_path="no-leidas", filter_backends=[], pagination_class=None)
    def no_leidas(self, request, *args, **kwargs):
        return Response({"no_leidas": container.contar_no_leidas().ejecutar(ContarNoLeidasInputDTO(request.user.pk))})
```

```python
# notificaciones/infrastructure/database/services/marcar_leidas.py — marcar como leídas (módulo 88)
#
# Marcar como leída no tiene reglas ni efectos (solo las tuyas: lo hace el filtro): CRUD, sin use case (módulo 87).
from django.utils import timezone

from notificaciones.infrastructure.database.models.notificacion_model import Notificacion as NotificacionModel


def marcar_leidas(usuario_id: int, ids=None) -> int:
    qs = NotificacionModel.objects.filter(usuario_id=usuario_id, leida=False)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    return qs.update(leida=True, leida_en=timezone.now())
```

---

## 12. El *backoffice*: un *adapter* de entrada más

El *backoffice* (módulo 79) no tiene reglas propias: es la pantalla del personal de soporte, que **lee** de todas las apps y, para cambiar algo, pide el *use case* de la app dueña con `Actor.soporte`. Lo que sí tiene es su lado de lectura, como cualquier app (88a §2.10): *read models* de soporte, sus *query services* y un *use case* de consulta por pantalla.

```text
backoffice/
├── application/
│   ├── listar_auditoria_use_case/
│   │   ├── dtos/
│   │   │   └── listar_auditoria_input_dto.py
│   │   ├── i_listar_auditoria_use_case.py
│   │   └── listar_auditoria_use_case.py
│   ├── listar_hogares_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── listar_hogares_soporte_input_dto.py
│   │   ├── i_listar_hogares_soporte_use_case.py
│   │   └── listar_hogares_soporte_use_case.py
│   ├── listar_importaciones_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── listar_importaciones_soporte_input_dto.py
│   │   ├── i_listar_importaciones_soporte_use_case.py
│   │   └── listar_importaciones_soporte_use_case.py
│   ├── listar_movimientos_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── listar_movimientos_soporte_input_dto.py
│   │   ├── i_listar_movimientos_soporte_use_case.py
│   │   └── listar_movimientos_soporte_use_case.py
│   ├── listar_tareas_programadas_use_case/
│   │   ├── dtos/
│   │   │   └── listar_tareas_programadas_input_dto.py
│   │   ├── i_listar_tareas_programadas_use_case.py
│   │   └── listar_tareas_programadas_use_case.py
│   ├── listar_tickets_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── listar_tickets_soporte_input_dto.py
│   │   ├── i_listar_tickets_soporte_use_case.py
│   │   └── listar_tickets_soporte_use_case.py
│   ├── listar_usuarios_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── listar_usuarios_soporte_input_dto.py
│   │   ├── i_listar_usuarios_soporte_use_case.py
│   │   └── listar_usuarios_soporte_use_case.py
│   ├── localizar_tickets_use_case/
│   │   ├── dtos/
│   │   │   └── localizar_tickets_input_dto.py
│   │   ├── i_localizar_tickets_use_case.py
│   │   └── localizar_tickets_use_case.py
│   ├── obtener_hogar_de_categoria_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_hogar_de_categoria_input_dto.py
│   │   ├── i_obtener_hogar_de_categoria_use_case.py
│   │   └── obtener_hogar_de_categoria_use_case.py
│   ├── obtener_hogar_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_hogar_soporte_input_dto.py
│   │   ├── i_obtener_hogar_soporte_use_case.py
│   │   └── obtener_hogar_soporte_use_case.py
│   ├── obtener_importacion_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_importacion_soporte_input_dto.py
│   │   ├── i_obtener_importacion_soporte_use_case.py
│   │   └── obtener_importacion_soporte_use_case.py
│   ├── obtener_movimiento_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_movimiento_soporte_input_dto.py
│   │   ├── i_obtener_movimiento_soporte_use_case.py
│   │   └── obtener_movimiento_soporte_use_case.py
│   ├── obtener_registro_auditoria_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_registro_auditoria_input_dto.py
│   │   ├── i_obtener_registro_auditoria_use_case.py
│   │   └── obtener_registro_auditoria_use_case.py
│   ├── obtener_resumen_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_resumen_soporte_input_dto.py
│   │   ├── i_obtener_resumen_soporte_use_case.py
│   │   └── obtener_resumen_soporte_use_case.py
│   ├── obtener_tarea_programada_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_tarea_programada_input_dto.py
│   │   ├── i_obtener_tarea_programada_use_case.py
│   │   └── obtener_tarea_programada_use_case.py
│   ├── obtener_ticket_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_ticket_soporte_input_dto.py
│   │   ├── i_obtener_ticket_soporte_use_case.py
│   │   └── obtener_ticket_soporte_use_case.py
│   ├── obtener_usuario_soporte_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_usuario_soporte_input_dto.py
│   │   ├── i_obtener_usuario_soporte_use_case.py
│   │   └── obtener_usuario_soporte_use_case.py
│   └── shared/
│       └── dtos/
│           ├── hogar_soporte_output_dto.py
│           ├── importacion_soporte_output_dto.py
│           ├── miembro_soporte_output_dto.py
│           ├── movimiento_soporte_output_dto.py
│           ├── por_estado_output_dto.py
│           ├── registro_auditoria_soporte_output_dto.py
│           ├── resumen_soporte_output_dto.py
│           ├── tarea_programada_soporte_output_dto.py
│           ├── ticket_soporte_output_dto.py
│           └── usuario_soporte_output_dto.py
├── domain/
│   ├── read_models/
│   │   ├── hogar_soporte.py
│   │   ├── importacion_soporte.py
│   │   ├── miembro_soporte.py
│   │   ├── movimiento_soporte.py
│   │   ├── por_estado.py
│   │   ├── registro_auditoria_soporte.py
│   │   ├── resumen_soporte.py
│   │   ├── tarea_programada_soporte.py
│   │   ├── ticket_soporte.py
│   │   └── usuario_soporte.py
│   └── repositories/
│       ├── queries/
│       │   └── listado_soporte_query.py
│       ├── i_auditoria_soporte_query_service.py
│       ├── i_hogar_soporte_query_service.py
│       ├── i_importacion_soporte_query_service.py
│       ├── i_movimiento_soporte_query_service.py
│       ├── i_resumen_soporte_query_service.py
│       ├── i_tarea_programada_soporte_query_service.py
│       ├── i_ticket_soporte_query_service.py
│       └── i_usuario_soporte_query_service.py
├── infrastructure/
│   ├── api/
│   │   ├── permissions/
│   │   │   ├── es_personal.py
│   │   │   ├── permisos_por_accion.py
│   │   │   └── personal.py
│   │   └── v1/
│   │       ├── presenters/
│   │       │   └── soporte_presenters.py
│   │       ├── serializers/
│   │       │   ├── auditoria_serializer.py
│   │       │   ├── hogar_detalle_soporte_serializer.py
│   │       │   ├── hogar_soporte_serializer.py
│   │       │   ├── ids_serializer.py
│   │       │   ├── importacion_soporte_serializer.py
│   │       │   ├── miembro_soporte_serializer.py
│   │       │   ├── movimiento_soporte_serializer.py
│   │       │   ├── por_estado_serializer.py
│   │       │   ├── recategorizar_soporte_serializer.py
│   │       │   ├── resultado_lote_serializer.py
│   │       │   ├── resumen_serializer.py
│   │       │   ├── tarea_programada_serializer.py
│   │       │   ├── ticket_soporte_serializer.py
│   │       │   └── usuario_soporte_serializer.py
│   │       ├── views/
│   │       │   ├── auditoria_viewset.py
│   │       │   ├── hogar_soporte_viewset.py
│   │       │   ├── importacion_soporte_viewset.py
│   │       │   ├── listado_soporte_mixin.py
│   │       │   ├── movimiento_soporte_viewset.py
│   │       │   ├── resumen_view.py
│   │       │   ├── tarea_programada_viewset.py
│   │       │   ├── ticket_soporte_viewset.py
│   │       │   └── usuario_soporte_viewset.py
│   │       └── urls.py
│   ├── database/
│   │   └── repositories/
│   │       ├── auditoria_soporte_query_service_orm.py
│   │       ├── hogar_soporte_query_service_orm.py
│   │       ├── importacion_soporte_query_service_orm.py
│   │       ├── listados.py
│   │       ├── movimiento_soporte_query_service_orm.py
│   │       ├── resumen_soporte_query_service_orm.py
│   │       ├── tarea_programada_soporte_query_service_orm.py
│   │       ├── ticket_soporte_query_service_orm.py
│   │       └── usuario_soporte_query_service_orm.py
│   └── container.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
└── apps.py
```

```python
# backoffice/domain/repositories/i_ticket_soporte_query_service.py (módulo 88)
from abc import ABC, abstractmethod

from backoffice.domain.read_models.ticket_soporte import TicketSoporte
from backoffice.domain.repositories.queries.listado_soporte_query import ListadoSoporteQuery
from core.domain.read_models.pagina import Pagina


class ITicketSoporteQueryService(ABC):
    @abstractmethod
    def listar(self, query: ListadoSoporteQuery, *, solo_atascados: bool = False) -> Pagina[TicketSoporte]: ...

    @abstractmethod
    def detalle(self, ticket_id: int) -> TicketSoporte | None: ...

    @abstractmethod
    def localizar(self, ids: list[int]) -> list[tuple[int, int]]:
        """(ticket, hogar) de los que existen: los use cases de tickets trabajan dentro de un hogar."""
```

```python
# backoffice/infrastructure/database/repositories/ticket_soporte_query_service_orm.py — ITicketSoporteQueryService con el ORM (módulo 88)
from backoffice.domain.read_models.ticket_soporte import TicketSoporte
from backoffice.domain.repositories.i_ticket_soporte_query_service import ITicketSoporteQueryService
from backoffice.infrastructure.database.repositories.listados import listar
from tickets.infrastructure.database.repositories.ticket_query_service_orm import atascados
from tickets.models import Ticket as TicketModel

BUSQUEDA = ("=id", "hogar__nombre", "subido_por__email")


def _a_read_model(t: TicketModel) -> TicketSoporte:
    return TicketSoporte(
        id=t.pk,
        hogar_id=t.hogar_id,
        hogar_nombre=t.hogar.nombre,
        subido_por_email=None if t.subido_por is None else t.subido_por.email,
        estado=t.estado,
        intentos=t.intentos,
        confianza=t.confianza,
        error=t.error,
        nombre_original=t.nombre_original,
        creado=t.creado,
        actualizado=t.actualizado,
    )


class TicketSoporteQueryServiceORM(ITicketSoporteQueryService):
    @staticmethod
    def _todos():
        return TicketModel.objects.select_related("hogar", "subido_por")

    def listar(self, query, *, solo_atascados=False):
        qs = self._todos()
        if solo_atascados:
            qs = qs.filter(pk__in=atascados().values("pk"))
        return listar(qs, query, BUSQUEDA, _a_read_model)

    def detalle(self, ticket_id):
        fila = self._todos().filter(pk=ticket_id).first()
        return None if fila is None else _a_read_model(fila)

    def localizar(self, ids):
        return list(TicketModel.objects.filter(pk__in=ids).values_list("pk", "hogar_id"))
```

```python
# backoffice/infrastructure/database/repositories/listados.py — lo que comparten los listados de soporte (módulo 88)
from core.infrastructure.database import paginacion
from core.infrastructure.database.busqueda import buscar


def listar(qs, query, campos_busqueda: tuple[str, ...], a_read_model, *, filtros: dict | None = None):
    """Filtros (traducidos a los campos del modelo), búsqueda (como SearchFilter), orden y una página."""
    qs = qs.filter(**(filtros if filtros is not None else query.filtros))
    qs = buscar(qs, campos_busqueda, query.busqueda)
    if query.orden:
        qs = qs.order_by(*query.orden)
    return paginacion.por_numero(qs, query.paginacion, a_read_model)
```

La búsqueda (`?search=`) la resuelve el *query service* con las mismas reglas que `SearchFilter` de DRF (los prefijos `=`, `^`, `@`, `$` y el `EXISTS` cuando un campo cruza una relación de "muchos"):

```python
# core/infrastructure/database/busqueda.py — ?search=… dentro de un query service (módulo 88)
#
# Lo mismo que hace SearchFilter de DRF con los `search_fields` de una vista: cada término, en alguno de los campos;
# todos los términos a la vez. Los prefijos de siempre: "=" exacto, "^" empieza por, "@" búsqueda de texto completo,
# "$" expresión regular; sin prefijo, contiene (sin distinguir mayúsculas). Si algún campo cruza una relación de
# "muchos" (membresias__usuario__email), una fila podría salir repetida: se filtra con un EXISTS, como SearchFilter.
import operator
from functools import reduce

from django.db.models import Exists, OuterRef, Q

PREFIJOS = {"^": "istartswith", "=": "iexact", "@": "search", "$": "iregex"}


def _consulta(campo: str) -> str:
    if campo[0] in PREFIJOS:
        return f"{campo[1:]}__{PREFIJOS[campo[0]]}"
    return f"{campo}__icontains"


def _cruza_muchos(modelo, campo: str) -> bool:
    opts = modelo._meta
    for parte in campo.lstrip("".join(PREFIJOS)).split("__"):
        field = opts.get_field(parte)
        if not hasattr(field, "get_path_info"):
            return False
        caminos = field.get_path_info()
        if any(c.m2m for c in caminos):
            return True
        opts = caminos[-1].to_opts
    return False


def buscar(qs, campos: tuple[str, ...], terminos: tuple[str, ...]):
    if not campos or not terminos:
        return qs
    consultas = [_consulta(c) for c in campos]
    condiciones = (reduce(operator.or_, (Q(**{c: t}) for c in consultas)) for t in terminos)
    filtrado = qs.filter(reduce(operator.and_, condiciones))
    if any(_cruza_muchos(qs.model, c) for c in campos):
        return qs.filter(Exists(filtrado.filter(pk=OuterRef("pk"))))
    return filtrado
```

Las *views* traducen los *query params* con un *mixin* común y piden el *use case*; las cuatro acciones (reprocesar tickets, deshacer o detener una importación, recategorizar movimientos) llaman a los mismos *use cases* que la API, que deciden reglas, eventos y auditoría:

```python
# backoffice/infrastructure/api/v1/views/listado_soporte_mixin.py — lo que comparten los listados de soporte (módulos 79 y 88)
from backoffice.domain.repositories.queries.listado_soporte_query import ListadoSoporteQuery
from core.infrastructure.api.views import consultas


class ListadoSoporteMixin:
    # Los query params de un listado de soporte (filtros, ?search, ?ordering, ?page), validados con las piezas de
    # siempre (django-filter, SearchFilter, OrderingFilter), traducidos a la consulta del use case. Sin docstring: el
    # de una clase base acabaría en la descripción OpenAPI de cada vista.

    modelo = None  # el modelo del que salen el esquema OpenAPI y la validación de los filtros
    filtros_a_campos: dict[str, str] = {}  # filtro de la URL → campo del read model, cuando no se llaman igual

    def get_queryset(self):
        return self.modelo.objects.none()

    def _query(self, request) -> ListadoSoporteQuery:
        filtros = {}
        if getattr(self, "filterset_fields", None):
            datos = consultas.filtros(consultas.filterset_de_la_view(self, self.modelo), request, self.modelo)
            for nombre, valor in datos.form.cleaned_data.items():
                if valor is None or valor == "":
                    continue
                filtros[self.filtros_a_campos.get(nombre, nombre)] = getattr(valor, "pk", valor)
        return ListadoSoporteQuery(
            filtros=filtros,
            busqueda=consultas.busqueda(request),
            orden=consultas.orden(self, request, self.modelo),
            paginacion=self.paginator.paginacion(request),
        )

    def _pagina(self, request, pagina, presentar):
        datos = self.get_serializer([presentar(x) for x in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, datos)

    def _o_404(self, leido):
        if leido is None:
            raise consultas.no_encontrado(self.modelo)
        return leido
```

```python
# backoffice/infrastructure/api/v1/views/ticket_soporte_viewset.py — adapter de entrada HTTP del personal de soporte (módulos 79 y 88)
#
# El backoffice es un adapter de entrada más: lee de TODOS los hogares con sus use cases de consulta y, para
# cambiar algo, llama a los mismos use cases que la API de los usuarios (mismas reglas, eventos y tareas) con un
# Actor.soporte: quedan registrados en la auditoría con el usuario de soporte que los hizo.
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from backoffice.application.listar_tickets_soporte_use_case.dtos.listar_tickets_soporte_input_dto import (
    ListarTicketsSoporteInputDTO,
)
from backoffice.application.localizar_tickets_use_case.dtos.localizar_tickets_input_dto import LocalizarTicketsInputDTO
from backoffice.application.obtener_ticket_soporte_use_case.dtos.obtener_ticket_soporte_input_dto import (
    ObtenerTicketSoporteInputDTO,
)
from backoffice.infrastructure import container
from backoffice.infrastructure.api.permissions.personal import PERSONAL
from backoffice.infrastructure.api.v1.presenters import soporte_presenters as presentar
from backoffice.infrastructure.api.v1.serializers.ids_serializer import IdsSerializer
from backoffice.infrastructure.api.v1.serializers.resultado_lote_serializer import ResultadoLoteSerializer
from backoffice.infrastructure.api.v1.serializers.ticket_soporte_serializer import TicketSoporteSerializer
from backoffice.infrastructure.api.v1.views.listado_soporte_mixin import ListadoSoporteMixin
from core.domain.vo.actor import Actor
from core.infrastructure.api.views import consultas
from tickets.application.desatascar_ticket_use_case.dtos.desatascar_ticket_input_dto import DesatascarTicketInputDTO
from tickets.application.reprocesar_ticket_use_case.dtos.reprocesar_ticket_input_dto import ReprocesarTicketInputDTO
from tickets.domain.exceptions.estado_no_permitido_exception import (
    EstadoNoPermitidoException as TicketNoReprocesableException,
)
from tickets.infrastructure import container as tickets
from tickets.models import Ticket as TicketModel


class TicketSoporteViewSet(ListadoSoporteMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = TicketSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["tickets.view_ticket"],
        "retrieve": ["tickets.view_ticket"],
        "reprocesar": ["tickets.change_ticket"],
    }
    modelo = TicketModel
    filtros_a_campos = {"hogar": "hogar_id"}
    filterset_fields = ["estado", "hogar"]
    search_fields = ["=id", "hogar__nombre", "subido_por__email"]
    ordering = ["-creado"]

    @extend_schema(
        parameters=[OpenApiParameter("atascado", bool, description="Más de 30 min sin moverse")],
    )
    def list(self, request, *args, **kwargs):
        atascados = request.query_params.get("atascado") == "true"
        entrada = ListarTicketsSoporteInputDTO(self._query(request), solo_atascados=atascados)
        return self._pagina(request, container.listar_tickets_soporte().ejecutar(entrada), presentar.ticket)

    def retrieve(self, request, *args, **kwargs):
        entrada = ObtenerTicketSoporteInputDTO(consultas.id_de_la_url(self))
        leido = self._o_404(container.obtener_ticket_soporte().ejecutar(entrada))
        return Response(self.get_serializer(presentar.ticket(leido)).data)

    @extend_schema(request=IdsSerializer, responses=ResultadoLoteSerializer)
    @action(detail=False, methods=["post"])
    def reprocesar(self, request, *args, **kwargs):
        """Reprocesa varios tickets: los de error o revisión empiezan de cero; los atascados se vuelven a encolar.

        Se omiten los procesados y los que siguen vivos (en pendiente o procesando, pero moviéndose)."""
        ids = IdsSerializer(data=request.data)
        ids.is_valid(raise_exception=True)
        hechos = omitidos = 0
        soporte = Actor.soporte(request.user.pk)
        encontrados = container.localizar_tickets().ejecutar(LocalizarTicketsInputDTO(tuple(ids.validated_data["ids"])))
        for ticket_id, hogar_id in encontrados:
            try:  # el mismo use case que la API: reglas, gasto propuesto descartado, tarea encolada y auditoría
                tickets.reprocesar_ticket().ejecutar(ReprocesarTicketInputDTO(hogar_id, soporte, ticket_id))
                hechos += 1
                continue
            except TicketNoReprocesableException:
                pass
            try:  # no estaba en error ni en revisión: ¿está parado?
                tickets.desatascar_ticket().ejecutar(DesatascarTicketInputDTO(hogar_id, soporte, ticket_id))
                hechos += 1
            except TicketNoReprocesableException:
                omitidos += 1
        return Response({"hechos": hechos, "omitidos": omitidos})
```

Las importaciones, igual: `?parada=true` lista las que llevan más de 30 minutos sin moverse, y `detener` pide `DetenerImportacionUseCase` (88b §8.2):

```python
# backoffice/infrastructure/api/v1/views/importacion_soporte_viewset.py (extracto)
    @extend_schema(parameters=[OpenApiParameter("parada", bool, description="Más de 30 min sin moverse")])
    def list(self, request, *args, **kwargs):
        paradas = request.query_params.get("parada") == "true"
        entrada = ListarImportacionesSoporteInputDTO(self._query(request), solo_paradas=paradas)
        return self._pagina(request, container.listar_importaciones_soporte().ejecutar(entrada), presentar.importacion)

    # … retrieve y deshacer …

    @extend_schema(request=None, responses=ImportacionSoporteSerializer)
    @action(detail=True, methods=["post"])
    def detener(self, request, *args, **kwargs):
        """Una importación parada pasa a error; desde ahí, soporte o el usuario pueden deshacerla."""
        importacion = self._leer(consultas.id_de_la_url(self))
        entrada = DetenerImportacionInputDTO(importacion.hogar_id, Actor.soporte(request.user.pk), importacion.id)
        try:
            importaciones.detener_importacion().ejecutar(entrada)
        except ImportacionNoDeshacibleException as e:
            raise ValidationError({"estado": ["La importación no está parada: sigue avanzando o ya terminó."]}) from e
        return Response(self.get_serializer(presentar.importacion(self._leer(importacion.id))).data)
```

- **El *backoffice* no repite reglas**: "solo se reprocesa un ticket en revisión o con error" la aplica el BO `Ticket`, y "solo se desatasca uno parado", `DesatascarTicketUseCase` (88b §7.2). La *view* prueba uno y luego el otro, y cuenta como omitidos los que ninguno acepta (`EstadoNoPermitidoException` de tickets). "Solo se detiene una importación parada" la decide `DetenerImportacionUseCase`, con un `UPDATE` condicional (`fallar(…, quieta_desde=…)`): si entre medias avanza o termina, no la toca, y la *view* responde 400.
- **La auditoría, con el usuario de soporte**: `Actor.soporte(request.user.pk)` llega al *use case*, que audita con ese `usuario_id`.
- **Recategorizar desde soporte, sin saber el hogar**: la petición trae ids de movimientos y una categoría, pero `RecategorizarMovimientosUseCase` trabaja dentro de un hogar. La *view* pregunta de qué hogar es la categoría (`ObtenerHogarDeCategoriaUseCase`; si no existe, 400) y pide el *use case* con ese `hogar_id` y `Actor.soporte`. Un movimiento de otro hogar no se encuentra (busca "en este hogar", como siempre) y cuenta como omitido:

  ```python
  # backoffice/infrastructure/api/v1/views/movimiento_soporte_viewset.py (extracto)
      @extend_schema(request=RecategorizarSoporteSerializer, responses=ResultadoLoteSerializer)
      @action(detail=False, methods=["post"])
      def recategorizar(self, request, *args, **kwargs):
          datos = RecategorizarSoporteSerializer(data=request.data)
          datos.is_valid(raise_exception=True)
          categoria = datos.validated_data["categoria"]
          hogar_id = container.obtener_hogar_de_categoria().ejecutar(ObtenerHogarDeCategoriaInputDTO(categoria))
          if hogar_id is None:
              raise ValidationError({"categoria": ["No existe."]})
          ids = datos.validated_data["ids"]
          # El mismo use case que la API: solo los movimientos de ESE hogar, revisados, con su outbox, sus avisos y su
          # auditoría (a nombre del personal de soporte)
          entrada = RecategorizarMovimientosInputDTO(hogar_id, Actor.soporte(request.user.pk), tuple(ids), categoria)
          n = finanzas.recategorizar_movimientos().ejecutar(entrada)
          return Response({"hechos": n, "omitidos": len(set(ids)) - n})
  ```
- **Sin docstring en el *mixin***: drf-spectacular usa el *docstring* de la clase como descripción del *endpoint*, y el de una clase base acabaría en la de cada vista. Un comentario no sale en OpenAPI.
- **Activar un usuario y pausar una tarea siguen siendo CRUD** (`perform_update` con su auditoría, en una transacción): no tienen reglas ni efectos.

Las URLs de la API apuntan a cada `infrastructure/api/v1/urls.py`:

```diff
diff --git a/backend/config/api_v1.py b/backend/config/api_v1.py
--- a/backend/config/api_v1.py
+++ b/backend/config/api_v1.py
@@ -1,16 +1,16 @@
 # config/api_v1.py — el router principal de la API v1: SOLO monta, una línea por app (módulo 87)
 #
-# Cada app es dueña de sus endpoints (su infrastructure/api/v1/urls.py, o api/urls.py en las apps que aún no siguen
-# la estructura hexagonal). Aquí no hay views ni lógica: si mañana una app se va a otro servicio, se borra su línea.
+# Cada app es dueña de sus endpoints (su infrastructure/api/v1/urls.py). Aquí no hay views ni lógica: si mañana una
+# app se va a otro servicio, se borra su línea.
 from django.urls import include, path
 
 urlpatterns = [
-    path("auth/", include("usuarios.api.urls")),
-    path("", include("hogares.api.urls")),
+    path("auth/", include("usuarios.infrastructure.api.v1.urls")),
+    path("", include("hogares.infrastructure.api.v1.urls")),
     path("", include("finanzas.infrastructure.api.v1.urls")),
-    path("", include("tickets.api.urls")),
-    path("", include("importaciones.api.urls")),
-    path("", include("notificaciones.api.urls")),
-    path("", include("informes.api.urls")),
-    path("backoffice/", include("backoffice.api.urls")),
+    path("", include("tickets.infrastructure.api.v1.urls")),
+    path("", include("importaciones.infrastructure.api.v1.urls")),
+    path("", include("notificaciones.infrastructure.api.v1.urls")),
+    path("", include("informes.infrastructure.api.v1.urls")),
+    path("backoffice/", include("backoffice.infrastructure.api.v1.urls")),
 ]
```

---
## 13. Retirar la red de seguridad: la alarma

Con tickets, importaciones y el *backoffice* pidiendo los *use cases* de finanzas, los *receivers* de la red ya no recogen nada: todo lo que llega a ellos viene marcado por un repositorio. Es el momento de quitarlos… y de dejar en su sitio la alarma de 88a §2.8.

### 13.1 Los *receivers* de finanzas y hogares

```diff
diff --git a/backend/finanzas/infrastructure/signals/receivers.py b/backend/finanzas/infrastructure/signals/receivers.py
--- a/backend/finanzas/infrastructure/signals/receivers.py
+++ b/backend/finanzas/infrastructure/signals/receivers.py
@@ -1,9 +1,9 @@
-# finanzas/infrastructure/signals/receivers.py — adapters de entrada que reaccionan a signals (módulos 15, 76, 77 y 87)
+# finanzas/infrastructure/signals/receivers.py — adapters de entrada que reaccionan a signals (módulos 15, 76, 77, 87 y 88)
 from django.db import transaction
 from django.db.models.signals import post_delete, post_save, pre_delete
 from django.dispatch import receiver
 
-from core.agrupar import agrupar
-from core.infrastructure.signals.red_de_seguridad import lo_publica_un_caso_de_uso
+from core.infrastructure.signals.red_de_seguridad import vigilar
+from core.infrastructure.tasks.agrupar import agrupar
 from finanzas.application.crear_categorias_por_defecto_use_case.dtos.crear_categorias_por_defecto_input_dto import (
     CrearCategoriasPorDefectoInputDTO,
@@ -16,10 +16,10 @@ from finanzas.infrastructure.database.models.presupuesto_model import Presupuest
 from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
 from finanzas.infrastructure.tasks.comprobar_presupuestos_task import comprobar_presupuestos_tarea
-from hogares.signals import hogar_creado
+from hogares.infrastructure.signals.hogares_signals import hogar_creado
 
 
 @receiver(hogar_creado, dispatch_uid="finanzas_categorias_por_defecto")
-def al_crear_hogar(sender, hogar, **kwargs):
-    container.crear_categorias_por_defecto().ejecutar(CrearCategoriasPorDefectoInputDTO(hogar.pk))
+def al_crear_hogar(sender, hogar_id, **kwargs):
+    container.crear_categorias_por_defecto().ejecutar(CrearCategoriasPorDefectoInputDTO(hogar_id))
 
 
@@ -37,7 +37,7 @@ def invalidar_dashboard(sender, hogar_id, **kwargs):
 # Borrar una categoría deja sus movimientos sin categoría (on_delete=SET_NULL) con un UPDATE en bloque, sin
 # post_save: pre_delete apunta sus meses (después del UPDATE ya no se sabe qué movimientos eran suyos) y
-# post_delete avisa. Las subcategorías, borradas en cascada, pasan también por aquí. No es la red de seguridad
-# de abajo: el SET_NULL lo hace la base de datos también cuando borra un use case (EliminarCategoriaUseCase), igual
-# que los eventos de Kafka de esos movimientos (eventos/receptores.py).
+# post_delete avisa. Las subcategorías, borradas en cascada, pasan también por aquí. No es una escritura sin use
+# case: el SET_NULL lo hace la base de datos cuando EliminarCategoriaUseCase borra, igual que los eventos de Kafka
+# de esos movimientos (eventos/infrastructure/signals/receivers.py).
 @receiver(pre_delete, sender=CategoriaModel, dispatch_uid="finanzas_categoria_va_a_borrarse")
 def antes_de_borrar_categoria(sender, instance, **kwargs):
@@ -52,29 +52,10 @@ def al_borrar_categoria(sender, instance, **kwargs):
 
 
-# ── Red de seguridad hasta el módulo 88 ──
-# Tickets, importaciones, el backoffice, el admin y los borrados en cascada aún guardan con el ORM, sin use
-# case. Para ellos, los mismos avisos de siempre. Lo que guarda un use case viene marcado y se salta: sus
-# avisos ya los ha publicado él (core/infrastructure/signals/red_de_seguridad.py).
-@receiver([post_save, post_delete], sender=MovimientoModel, dispatch_uid="finanzas_movimiento_cambiado")
-def al_cambiar_movimiento(sender, instance, **kwargs):
-    if lo_publica_un_caso_de_uso(instance):
-        return
-    hogar_id, meses = instance.hogar_id, instance.meses_afectados()  # el mes de antes y el de ahora (módulo 76)
-    instance._fecha_cargada = instance.fecha  # el siguiente save() de esta misma instancia parte de aquí
-    transaction.on_commit(lambda: movimientos_cambiados.send(sender=MovimientoModel, hogar_id=hogar_id, meses=meses))
-
-
-@receiver([post_save, post_delete], sender=PresupuestoModel, dispatch_uid="finanzas_presupuesto_cambiado")
-def al_cambiar_presupuesto(sender, instance, **kwargs):
-    if lo_publica_un_caso_de_uso(instance):
-        return
-    hogar_id, meses = instance.hogar_id, {instance.mes}
-    transaction.on_commit(lambda: movimientos_cambiados.send(sender=PresupuestoModel, hogar_id=hogar_id, meses=meses))
-
-
-@receiver([post_save, post_delete], sender=CategoriaModel, dispatch_uid="finanzas_categoria_cambiada")
-def al_cambiar_categoria(sender, instance, **kwargs):
-    if lo_publica_un_caso_de_uso(instance):
-        return
-    hogar_id = instance.hogar_id  # nombre, color o jerarquía cambian el dashboard
-    transaction.on_commit(lambda: dashboard_cache.invalidar(hogar_id))
+# ── La alarma (módulo 88): lo que tiene eventos solo se escribe con un use case ──
+# Tickets, importaciones y el backoffice piden los use cases de finanzas; una escritura con el ORM perdería sus
+# eventos, así que estos receivers no publican nada: avisan (core/infrastructure/signals/red_de_seguridad.py).
+@receiver([post_save, post_delete], sender=MovimientoModel, dispatch_uid="finanzas_vigilar_movimientos")
+@receiver([post_save, post_delete], sender=PresupuestoModel, dispatch_uid="finanzas_vigilar_presupuestos")
+@receiver([post_save, post_delete], sender=CategoriaModel, dispatch_uid="finanzas_vigilar_categorias")
+def vigilar_escrituras(sender, instance, origin=None, raw=False, **kwargs):
+    vigilar(instance, origin=origin, raw=raw)
```

- `al_crear_hogar` recibe `hogar_id` (la *signal* ya no lleva el modelo, 88a §2.3).
- Los tres *receivers* de la red se sustituyen por uno que **vigila**: `vigilar()` no publica nada. Con ellos se va lo que solo usaban ellos: `from_db` y `meses_afectados()` del modelo `Movimiento` (los dos meses de un cambio de fecha los da `Movimiento.modificar()`, módulo 87).
- Los de `pre_delete`/`post_delete` de `Categoria` se quedan: el `SET_NULL` de sus movimientos lo hace la base de datos cuando borra `EliminarCategoriaUseCase`, y no es una escritura sin *use case*.
- Se pasan `origin` y `raw` explícitos: Django los envía siempre en `post_delete` y `post_save`, y `vigilar` los necesita.

Las membresías, igual (88b §5.3): `hogares/infrastructure/signals/receivers.py`. Y `eventos/infrastructure/signals/receivers.py` se queda solo con las cascadas (§9.4).

### 13.2 Los tests: datos de partida frente a cambios

Con la alarma activa en los tests (`EXIGIR_CASOS_DE_USO = True`), cualquier test que escriba un movimiento, un presupuesto, una categoría o una membresía con el ORM falla. Hay tres tipos de escritura en los tests, y cada uno tiene su forma:

| Qué escribe el test | Cómo | Ejemplo |
|---|---|---|
| **Datos de partida** (lo que ya estaba antes de lo que se prueba) | *Factories*, que crean dentro de `escrituras_directas()` | `MovimientoFactory(cuenta=cuenta)`, `PresupuestoFactory(...)` |
| **El cambio que se prueba**, cuando el test mira sus eventos | El *use case* o la API | `registrar(hogar, cuenta)` en `test_outbox_django.py`; `DELETE` por la API |
| **Una *constraint* de la base de datos** (el test prueba PostgreSQL, no la aplicación) | `with escrituras_directas():` explícito | `test_models.py` de finanzas: `Categoria.objects.create` de un nombre repetido |

```diff
diff --git a/backend/conftest.py b/backend/conftest.py
--- a/backend/conftest.py
+++ b/backend/conftest.py
@@ -6,4 +6,5 @@ from factory.django import DjangoModelFactory
 from rest_framework.test import APIClient
 
+from core.infrastructure.signals.red_de_seguridad import escrituras_directas
 from hogares.models import Hogar, Membresia
 from usuarios.models import Usuario
@@ -11,8 +12,10 @@ from usuarios.models import Usuario
 
 class FactoriaAtomica(DjangoModelFactory):
-    """Crea los datos de prueba dentro de atomic(), como el código de la aplicación (módulo 85).
+    """Datos de PARTIDA: los que ya estaban antes de lo que prueba el test (módulos 85 y 88).
 
-    Guardar un movimiento o una membresía escribe un evento en el outbox, y fuera de una transacción eso
-    falla a propósito en los tests (EVENTOS_EXIGIR_TRANSACCION). Los datos de prueba no son la excepción.
+    Movimientos, presupuestos, categorías y membresías solo se escriben con use cases (que publican sus eventos):
+    escribirlos con el ORM hace saltar la alarma (EXIGIR_CASOS_DE_USO). Las factorías no son
+    cambios de la aplicación, como un loaddata: `escrituras_directas()` lo dice explícitamente, y no publican nada.
+    Un test que quiera eventos (outbox, avisos) hace el cambio con un use case o con la API.
     """
 
@@ -22,5 +25,5 @@ class FactoriaAtomica(DjangoModelFactory):
     @classmethod
     def _create(cls, model_class, *args, **kwargs):
-        with transaction.atomic():
+        with escrituras_directas(), transaction.atomic():
             return super()._create(model_class, *args, **kwargs)
 
@@ -102,4 +105,14 @@ class CategoriaFactory(FactoriaAtomica):
 
 
+class PresupuestoFactory(FactoriaAtomica):
+    class Meta:
+        model = "finanzas.Presupuesto"
+
+    categoria = factory.SubFactory(CategoriaFactory)
+    hogar = factory.SelfAttribute("categoria.hogar")
+    mes = factory.Faker("date_this_month", before_today=True)
+    importe = 100
+
+
 class MovimientoFactory(FactoriaAtomica):
     class Meta:
@@ -154,5 +167,5 @@ def _telemetria_sesion():
     from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
 
-    from core import telemetria
+    from core.infrastructure.telemetry import telemetria
 
     trazas, metricas, logs = InMemorySpanExporter(), InMemoryMetricReader(), InMemoryLogRecordExporter()
```

Los tests del *outbox* (módulo 85) creaban movimientos con la *factory* y esperaban su evento `movimiento.creado`. Ahora la *factory* no publica (son datos de partida): el movimiento cuyo ciclo de vida se prueba se crea con el *use case*. Las aserciones (qué mensajes, en qué orden, con qué clave) no cambian, y el archivo pasa a estar en espejo de su *adapter*:

```diff
--- backend/eventos/tests/test_outbox.py   (módulo 87)
+++ backend/eventos/tests/infrastructure/messaging/test_outbox_django.py   (módulo 88)
@@ -1,4 +1,5 @@
 """El outbox (módulo 85): cada cambio de un movimiento o una membresía deja su evento, en la misma transacción."""
 
+from datetime import date
 from decimal import Decimal
 
@@ -7,10 +8,26 @@ from django.db import transaction
 
 from conftest import CategoriaFactory, CuentaFactory, MembresiaFactory, MovimientoFactory
-from eventos import registro
+from core.domain.enums.rol import Rol
+from core.domain.vo.actor import Actor
+from eventos.domain.services.mensajes import MEMBRESIAS, MOVIMIENTOS
+from eventos.infrastructure.messaging.instantanea import instantanea
+from eventos.infrastructure.messaging.outbox_django import OutboxDjango
+from eventos.infrastructure.messaging.sin_transaccion_exception import SinTransaccionException
 from eventos.models import EventoPendiente
-from eventos.topics import MEMBRESIAS, MOVIMIENTOS
+from finanzas.application.eliminar_movimientos_use_case.dtos.eliminar_movimientos_input_dto import (
+    EliminarMovimientosInputDTO,
+)
+from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
+    RegistrarMovimientoInputDTO,
+)
+from finanzas.infrastructure import container as finanzas
 from finanzas.models import Movimiento
-from hogares.models import Membresia
-from hogares.services import crear_hogar
+from hogares.application.aceptar_invitacion_use_case.dtos.aceptar_invitacion_input_dto import (
+    AceptarInvitacionInputDTO,
+)
+from hogares.application.crear_hogar_use_case.dtos.crear_hogar_input_dto import CrearHogarInputDTO
+from hogares.application.expulsar_miembro_use_case.dtos.expulsar_miembro_input_dto import ExpulsarMiembroInputDTO
+from hogares.application.invitar_use_case.dtos.invitar_input_dto import InvitarInputDTO
+from hogares.infrastructure import container as hogares
 
 pytestmark = pytest.mark.django_db
@@ -64,10 +81,18 @@ def test_crear_por_api_deja_el_estado_completo_sin_datos_personales(cliente, esc
 
 
+def registrar(hogar, cuenta, importe="-10"):
+    """Un movimiento creado como en la app: por el use case (las factories no publican eventos)."""
+    entrada = RegistrarMovimientoInputDTO(
+        hogar.pk, Actor.sistema(), cuenta.pk, date(2026, 10, 1), Decimal(importe), "Pan"
+    )
+    return finanzas.registrar_movimiento().ejecutar(entrada)
+
+
 def test_actualizar_y_borrar(cliente, escenario):
     hogar, roles, cuenta, _ = escenario
-    m = MovimientoFactory(cuenta=cuenta, importe=Decimal("-10"))
+    m = registrar(hogar, cuenta)
     c = cliente(roles["admin"])
-    assert c.patch(f"{url(hogar)}{m.pk}/", {"importe": "-11.00"}).status_code == 200
-    assert c.delete(f"{url(hogar)}{m.pk}/").status_code == 204
+    assert c.patch(f"{url(hogar)}{m.id}/", {"importe": "-11.00"}).status_code == 200
+    assert c.delete(f"{url(hogar)}{m.id}/").status_code == 204
     creado, actualizado, borrado = eventos()
     assert [creado.tipo, actualizado.tipo, borrado.tipo] == [
@@ -78,12 +103,12 @@ def test_actualizar_y_borrar(cliente, escenario):
     assert actualizado.valor["importe"] == "-11.00"
     assert borrado.valor is None  # tombstone: con la misma clave, "este movimiento ya no existe"
-    assert {creado.clave, actualizado.clave, borrado.clave} == {str(m.pk)}  # misma clave → misma partición
+    assert {creado.clave, actualizado.clave, borrado.clave} == {str(m.id)}  # misma clave → misma partición
     assert creado.pk < actualizado.pk < borrado.pk  # el id es la versión: crece con cada cambio
 
 
 def test_si_la_transaccion_falla_no_queda_evento(escenario):
-    _, _, cuenta, _ = escenario
+    hogar, _, cuenta, _ = escenario
     with pytest.raises(RuntimeError), transaction.atomic():
-        MovimientoFactory(cuenta=cuenta)
+        registrar(hogar, cuenta)  # su atomic() es un savepoint dentro de este
         raise RuntimeError("algo falla después de guardar")
     assert not Movimiento.objects.exists()
@@ -91,19 +116,15 @@ def test_si_la_transaccion_falla_no_queda_evento(escenario):
 
 
-def test_guardar_fuera_de_una_transaccion_falla_en_desarrollo(escenario):
-    _, _, cuenta, _ = escenario
-    m = MovimientoFactory(cuenta=cuenta)
-    m.concepto = "sin atomic"
-    with pytest.raises(registro.SinTransaccion):
-        m.save()  # en autocommit, el cambio ya estaría guardado y el evento podría perderse
+def test_guardar_fuera_de_una_transaccion_falla_en_desarrollo(db):
+    with pytest.raises(SinTransaccionException):
+        # en autocommit, el cambio ya estaría guardado y el evento podría perderse
+        OutboxDjango().movimiento_borrado(1)
 
 
-def test_en_produccion_solo_avisa(escenario, settings, caplog):
-    _, _, cuenta, _ = escenario
+def test_en_produccion_solo_avisa(db, settings, caplog):
     settings.EVENTOS_EXIGIR_TRANSACCION = False
-    m = MovimientoFactory(cuenta=cuenta)
-    m.save()
+    OutboxDjango().movimiento_borrado(1)
     assert "fuera de una transacción" in caplog.text
-    assert eventos()[-1].tipo == "movimiento.actualizado"  # el evento se guarda igual
+    assert eventos()[-1].tipo == "movimiento.eliminado"  # el evento se guarda igual
 
 
@@ -129,11 +150,9 @@ def test_borrar_una_categoria_publica_sus_movimientos_sin_categoria(cliente, esc
 
 def test_borrar_en_bloque_deja_un_tombstone_por_movimiento(escenario):
-    _, _, cuenta, _ = escenario
-    ids = {str(MovimientoFactory(cuenta=cuenta).pk) for _ in range(2)}
-    with transaction.atomic():
-        # delete() de un QuerySet SÍ emite post_delete por cada objeto (a diferencia de update()), porque hay
-        # receptores conectados: Django carga los objetos para poder avisar (deshacer una importación, módulo 75)
-        Movimiento.objects.filter(cuenta=cuenta).delete()
-    assert {e.clave for e in eventos() if e.valor is None} == ids
+    hogar, roles, cuenta, _ = escenario
+    ids = [registrar(hogar, cuenta).id for _ in range(2)]
+    admin = Actor(roles["admin"].pk, Rol.ADMIN)
+    finanzas.eliminar_movimientos().ejecutar(EliminarMovimientosInputDTO(hogar.pk, admin, tuple(ids)))
+    assert {e.clave for e in eventos() if e.valor is None} == {str(i) for i in ids}
 
 
@@ -142,14 +161,14 @@ def test_membresias(db):
 
     ana, luis = UsuarioFactory(), UsuarioFactory()
-    hogar = crear_hogar(usuario=ana, nombre="Casa")
-    with transaction.atomic():
-        mb = Membresia.objects.create(hogar=hogar, usuario=luis, rol=Membresia.Rol.LECTOR)
-    with transaction.atomic():
-        mb.delete()
+    admin = Actor(ana.pk, Rol.ADMIN)
+    hogar = hogares.crear_hogar().ejecutar(CrearHogarInputDTO(ana.pk, "Casa"))
+    invitacion = hogares.invitar().ejecutar(InvitarInputDTO(hogar.id, admin, luis.email, Rol.LECTOR))
+    mb = hogares.aceptar_invitacion().ejecutar(AceptarInvitacionInputDTO(invitacion.token, luis.pk, luis.email))
+    hogares.expulsar_miembro().ejecutar(ExpulsarMiembroInputDTO(hogar.id, admin, mb.id))
     evs = eventos(MEMBRESIAS)
     assert [(e.clave, e.valor) for e in evs] == [
-        (f"{hogar.pk}:{ana.pk}", {"hogar_id": hogar.pk, "usuario_id": ana.pk, "rol": "admin"}),
-        (f"{hogar.pk}:{luis.pk}", {"hogar_id": hogar.pk, "usuario_id": luis.pk, "rol": "lector"}),
-        (f"{hogar.pk}:{luis.pk}", None),
+        (f"{hogar.id}:{ana.pk}", {"hogar_id": hogar.id, "usuario_id": ana.pk, "rol": "admin"}),
+        (f"{hogar.id}:{luis.pk}", {"hogar_id": hogar.id, "usuario_id": luis.pk, "rol": "lector"}),
+        (f"{hogar.id}:{luis.pk}", None),
     ]
 
@@ -162,5 +181,5 @@ def test_instantanea(escenario):
     EventoPendiente.objects.all().delete()
     with transaction.atomic():
-        n = registro.instantanea(hogar_id=hogar.pk, lote=2)  # lote pequeño: prueba el corte por lotes
+        n = instantanea(hogar_id=hogar.pk, lote=2)  # lote pequeño: prueba el corte por lotes
     assert n == 5 + 3  # 5 movimientos + 3 membresías del hogar (admin, miembro y lector)
     assert {e.tipo for e in EventoPendiente.objects.all()} == {"instantanea"}
```

`SinTransaccionException` (el *outbox* fuera de `atomic()`, módulo 85) se prueba contra el *adapter* directamente: es una propiedad del `OutboxDjango`, no de quién lo llame. Y el borrado en bloque, con `EliminarMovimientosUseCase`.

Por la misma razón, los avisos de un cambio de fecha (avisar de los dos meses) se prueban por la API, con `test_cambiar_la_fecha_a_otro_mes_rearma_la_alerta_del_mes_de_antes`, y no guardando un movimiento con el ORM fuera de un *use case*: eso es justo lo que la alarma impide. Las subidas simultáneas, igual: la carrera se provoca donde ocurre, en el repositorio. `test_dos_subidas_simultaneas_del_mismo_archivo` (tickets) y `test_dos_subidas_simultaneas_del_mismo_extracto` (importaciones) parchean `TicketCommandRepositoryORM.crear` y `ImportacionCommandRepositoryORM.crear` para simular la otra petición: justo antes de insertar, crean con el ORM una fila con la misma huella. Es el hueco entre comprobar la huella y guardar; la *constraint* salta y la respuesta es un 400 («Este ticket ya se subió.», «Este extracto ya se importó.»), no un 500.

### 13.3 La alarma, probada

`core/tests/test_arquitectura.py` prueba lo que import-linter no ve: los nombres de las *tasks* (88a §2.5) y la alarma.

```python
# backend/core/tests/test_arquitectura.py
"""Lo que la arquitectura promete y no comprueba import-linter (módulo 88): los nombres de las tareas y la alarma."""

import logging

import pytest
from django.utils.module_loading import import_string

from conftest import CuentaFactory, MovimientoFactory
from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.infrastructure.signals.escritura_sin_caso_de_uso_exception import EscrituraSinCasoDeUsoException
from core.infrastructure.signals.red_de_seguridad import escrituras_directas
from hogares.application.eliminar_hogar_use_case.dtos.eliminar_hogar_input_dto import EliminarHogarInputDTO
from hogares.infrastructure import container as hogares

# Los nombres que viajan en los mensajes de Celery (y que usan CELERY_TASK_ROUTES y CELERY_BEAT_SCHEDULE).
CELERY = {
    "tickets.tasks.rescatar_tickets_atascados",  # módulo 74
    "importaciones.tasks.rescatar_importaciones_atascadas",  # módulo 75
    "core.tasks.limpiar_resultados_de_tareas",
    "core.tasks.purgar_claves_idempotencia",  # módulo 39
    "eventos.tasks.limpiar_eventos_publicados",
    "finanzas.tasks.comprobar_presupuestos_tarea",
    "importaciones.tasks.analizar_importacion",
    "importaciones.tasks.importar_lote",
    "importaciones.tasks.finalizar_importacion",
    "importaciones.tasks.importacion_fallida",
    "informes.tasks.generar_informes_mensuales",
    "informes.tasks.generar_informe",
    "notificaciones.tasks.emitir_evento_hogar",
    "tickets.tasks.procesar_ticket",
}
# Las rutas que guarda la cola de django.tasks: se importan con import_string() en el worker.
DJANGO_TASKS = {
    "hogares.tasks.enviar_invitacion",
    "informes.tasks.enviar_informe",
    "notificaciones.tasks.enviar_email_notificacion",
    "usuarios.tasks.enviar_email_completar_registro",
    "usuarios.tasks.enviar_email_cuenta_existente",
    "usuarios.tasks.enviar_email_recuperacion",
}


@pytest.mark.django_db  # al cargar las tasks, el fixup de Django de Celery abre la conexión
def test_las_tareas_de_celery_conservan_su_nombre():
    from config.celery import app

    app.loader.import_default_modules()  # lo que hace el worker al arrancar (autodiscover_tasks)
    propias = {n for n in app.tasks if not n.startswith("celery.")}
    assert propias == CELERY


@pytest.mark.parametrize("ruta", sorted(DJANGO_TASKS))
def test_las_tareas_de_django_tasks_conservan_su_ruta(ruta):
    tarea = import_string(ruta)  # lo que hace el worker con la ruta guardada
    assert tarea.module_path == ruta  # y la que se guarda al encolar


def test_las_tareas_de_tickets_van_a_la_cola_ocr():
    from config.celery import app

    assert app.amqp.router.route({}, "tickets.tasks.procesar_ticket")["queue"].name == "ocr"
    assert app.amqp.router.route({}, "importaciones.tasks.importar_lote")["queue"].name == "default"


# ── La alarma: lo que tiene eventos solo se escribe con un use case ──
@pytest.mark.django_db
def test_guardar_un_movimiento_con_el_orm_salta():
    m = MovimientoFactory()  # las factories: datos de partida, dentro de escrituras_directas()
    m.concepto = "a mano"
    with pytest.raises(EscrituraSinCasoDeUsoException, match="sin use case"):
        m.save()


@pytest.mark.django_db
def test_en_produccion_solo_avisa(settings, caplog):
    settings.EXIGIR_CASOS_DE_USO = False
    m = MovimientoFactory()
    with caplog.at_level(logging.ERROR, logger="core.infrastructure.signals.red_de_seguridad"):
        m.delete()
    assert "sin use case" in caplog.text


@pytest.mark.django_db
def test_las_cascadas_y_los_datos_de_partida_no_saltan(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    m = MovimientoFactory(cuenta=cuenta)
    with escrituras_directas():
        m.save()
    # borrar el hogar se lleva sus movimientos por CASCADE: no pasan por su use case, y no es un error
    hogares.eliminar_hogar().ejecutar(EliminarHogarInputDTO(hogar.pk, Actor(roles["admin"].pk, Rol.ADMIN)))
```

> 🔎 **Comprobado**: en los tests, `celery.current_app.tasks` no tiene `core.tasks.limpiar_resultados_de_tareas` hasta que alguien lo pide: `app.autodiscover_tasks()` es **perezoso** y solo importa `<app>.tasks` cuando el *worker* arranca (o alguien llama a `app.loader.import_default_modules()`). Las demás *tasks* aparecen porque `apps.ready()` importa `infrastructure/tasks/`. Por eso el test hace lo mismo que el *worker* antes de mirar, y por eso lleva `django_db`: al importar los módulos, el *fixup* de Django de Celery comprueba los modelos, y eso consulta la base de datos.

---

## 14. import-linter para las nueve apps

> Los contratos de esta sección son los del 88. El 90 (`oauth`) y la Parte 7 (`asistente`) añaden sus apps a `root_packages` y a cada lista: en el repositorio final son once.

El 87 tenía tres contratos (núcleo sin *frameworks*, capas de finanzas, *shared kernel* sin apps). Con nueve apps, hacen falta cinco tipos de regla:

```toml
# backend/pyproject.toml (extracto)
[tool.importlinter]
root_packages = ["config", "core", "finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
include_external_packages = true # para poder prohibir django, rest_framework, celery…

# ── 1. El núcleo (domain + application) de TODAS las apps, sin frameworks ──
[[tool.importlinter.contracts]]
id = "nucleo-sin-frameworks"
name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos"
type = "forbidden"
source_modules = ["*.domain", "*.application"]
forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx"]

[[tool.importlinter.contracts]]
id = "nucleo-compartido"
name = "El shared kernel no depende de ninguna app"
type = "forbidden"
source_modules = ["core.domain", "core.application"]
forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]

# ── 2. Las capas, iguales en todas las apps (las que una app no tiene, entre paréntesis: opcionales) ──
[[tool.importlinter.contracts]]
id = "capas"
name = "Cada capa solo importa las de debajo (en todas las apps)"
type = "layers"
containers = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
layers = [
    "(infrastructure.api) | (infrastructure.signals.receivers) | (infrastructure.metrics)", # adapters de entrada (HTTP, signals, métricas)
    "(infrastructure.websocket)", # adapter de entrada (Channels); la API reparte sus tickets de conexión
    "(infrastructure.tasks)", # adapter de entrada (Celery, django.tasks); los receivers encolan tareas
    "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
    "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
    "(infrastructure.messaging) | (infrastructure.finanzas)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas…
    "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
    "(infrastructure.database) | (infrastructure.auth) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
    "(application)", # use cases, sus DTOs y los ports de la aplicación
    "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
]
```

```toml
# backend/pyproject.toml (extracto)
# ── 3. Apps independientes: el núcleo de una app solo conoce el shared kernel ──
[[tool.importlinter.contracts]]
id = "finanzas-nucleo"
name = "El núcleo de finanzas no importa otras apps (solo el shared kernel)"
type = "forbidden"
source_modules = ["finanzas.domain", "finanzas.application"]
forbidden_modules = ["hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
```

```toml
# backend/pyproject.toml (extracto)
# ── 4. Lo que una app ofrece a las demás ──
# Su contenedor (use cases) con sus InputDTOs y su dominio; para leer, sus modelos (<app>/models.py) y sus query
# services (database/repositories/*_query_service_orm.py); sus signals (el contrato de sus avisos) y, de hogares, la
# base de las vistas anidadas (api/base). El resto de sus adapters solo los importa ella (y config, que monta las URLs
# y el ASGI). El adapter que habla con OTRA app (infrastructure/finanzas/: el anti-corruption layer) también es suyo.

[[tool.importlinter.contracts]]
id = "finanzas-adapters"
name = "Los adapters de finanzas son suyos"
type = "protected"
protected_modules = [
    "finanzas.infrastructure.api.v1",
    "finanzas.infrastructure.cache",
    "finanzas.infrastructure.database.mappers",
    "finanzas.infrastructure.database.models",
    "finanzas.infrastructure.database.querysets",
    "finanzas.infrastructure.database.services",
    "finanzas.infrastructure.database.repositories.categoria_command_repository_orm",
    "finanzas.infrastructure.database.repositories.cuenta_command_repository_orm",
    "finanzas.infrastructure.database.repositories.movimiento_command_repository_orm",
    "finanzas.infrastructure.database.repositories.presupuesto_command_repository_orm",
    "finanzas.infrastructure.messaging",
    "finanzas.infrastructure.signals.receivers",
    "finanzas.infrastructure.tasks",
]
allowed_importers = ["finanzas", "config"]
```

(y lo mismo para las otras ocho apps, cada una con sus módulos).

1. **El núcleo de todas las apps, sin *frameworks***: `source_modules = ["*.domain", "*.application"]`. El comodín cubre las apps de hoy y las de mañana; la lista prohibida crece con Channels, Kafka, WeasyPrint, Tesseract y httpx.
2. **Un solo contrato de capas** con las nueve apps como `containers`. Las capas que una app no tiene van entre paréntesis (`"(infrastructure.websocket)"`): opcionales. Sin paréntesis, import-linter exige que **todas** las apps tengan esa capa.
3. **El núcleo de cada app no importa otras apps**: `forbidden`, uno por app (también el *backoffice*, que tiene `domain` y `application` de lectura). Lo que necesita de otra es un *port* suyo (88a §2.1).
4. **Los *adapters* de cada app son suyos**: contratos `protected`, con la lista de los módulos internos de `infrastructure` (*command repositories*, *mappers*, modelos, el publicador, los *receivers*, las *tasks*, la API, los *adapters* externos y hacia otras apps). Lo que queda fuera de la lista es lo que una app **ofrece**: su `container`, sus *query services* (`database/repositories/*_query_service_orm.py`), sus signals (`signals/<app>_signals.py`), sus modelos por `<app>/models.py` y, de hogares, `api/base/`. `config` puede importarlos todos: monta las URLs y el ASGI.
5. **El *shared kernel* no depende de ninguna app** (como en el 87, con las nueve).

Las capas de cada app, de arriba abajo:

| Capa | Qué hay | Quién la tiene |
|---|---|---|
| `api` \| `signals.receivers` \| `metrics` | *Adapters* de entrada (HTTP, *signals*, *observable gauges*) | Casi todas |
| `websocket` | *Adapter* de entrada de Channels (la API reparte sus *tickets* de conexión) | notificaciones |
| `tasks` | *Adapter* de entrada de Celery / `django.tasks` | Las que tienen trabajo en segundo plano |
| `relay` | El *relay* (lo llaman el comando y la *task*) | eventos |
| `container` | *Composition root* | Todas |
| `messaging` \| `finanzas` | *Adapters* de salida que traducen eventos o hablan con otra app | Las que publican; tickets e importaciones |
| `cache` \| `realtime` | La *cache* del *dashboard*; el aviso por WebSocket | finanzas; notificaciones |
| `database` \| `auth` \| `ocr` \| `ia` \| `lectores` \| `pdf` \| `i18n` \| `signals.<app>_signals` | *Adapters* de salida | Según la app |
| `application` | *Use cases*, DTOs y *ports* | Todas |
| `domain` | BOs, *value objects*, eventos, excepciones, *read models*, interfaces de los repositorios | Todas |

Una decisión que el contrato de capas obligó a tomar: `grupos.py` (los nombres de los grupos de la *channel layer*) lo usan el *consumer* (entrada) y `tiempo_real.py` (salida). En `websocket/`, la salida importaría de una capa superior; en `realtime/`, los dos lo importan "hacia abajo". Por eso `realtime/` es una carpeta propia, separada de `websocket/`.

```text
$ uv run lint-imports
Analyzed … files, … dependencies.
---------------------------------------

El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos KEPT
El shared kernel no depende de ninguna app KEPT
Cada capa solo importa las de debajo (en todas las apps) KEPT
El núcleo de finanzas no importa otras apps (solo el shared kernel) KEPT
El núcleo de hogares no importa otras apps (solo el shared kernel) KEPT
El núcleo de eventos no importa otras apps (solo el shared kernel) KEPT
El núcleo de tickets no importa otras apps (solo el shared kernel) KEPT
El núcleo de importaciones no importa otras apps (solo el shared kernel) KEPT
El núcleo de informes no importa otras apps (solo el shared kernel) KEPT
El núcleo de notificaciones no importa otras apps (solo el shared kernel) KEPT
El núcleo de usuarios no importa otras apps (solo el shared kernel) KEPT
El núcleo de backoffice no importa otras apps (solo el shared kernel) KEPT
Los adapters de finanzas son suyos KEPT
Los adapters de hogares son suyos KEPT
Los adapters de eventos son suyos KEPT
Los adapters de tickets son suyos KEPT
Los adapters de importaciones son suyos KEPT
Los adapters de informes son suyos KEPT
Los adapters de notificaciones son suyos KEPT
Los adapters de usuarios son suyos KEPT
Los adapters de backoffice son suyos KEPT

Contracts: 21 kept, 0 broken.
```

La contraprueba, con tres `import` prohibidos a la vez: `import django` en `tickets/domain/bo/ticket.py`, `from finanzas.infrastructure import container` en el *use case* `ImportarLoteUseCase` y el repositorio de movimientos de finanzas importado desde una *view* de tickets:

```text
Contracts: 18 kept, 3 broken.


----------------
Broken contracts
----------------

El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos
-----------------------------------------------------------------------------

importaciones.application is not allowed to import django:

-   importaciones.application.importar_lote_use_case.importar_lote_use_case ->
finanzas.infrastructure.container (l.59)
    finanzas.infrastructure.container ->
finanzas.infrastructure.database.repositories.movimiento_query_service_orm
(l.135)
    finanzas.infrastructure.database.repositories.movimiento_query_service_orm ->
django (l.10)


tickets.application is not allowed to import django:

-   tickets.application.subir_ticket_use_case.subir_ticket_use_case ->
tickets.domain.bo.ticket (l.9)
    tickets.domain.bo.ticket -> django (l.91)


tickets.domain is not allowed to import django:

-   tickets.domain.bo.ticket -> django (l.91)


importaciones.application is not allowed to import opentelemetry:

-   importaciones.application.importar_lote_use_case.importar_lote_use_case ->
finanzas.infrastructure.container (l.59)
    finanzas.infrastructure.container -> eventos.infrastructure.container (l.12)
    eventos.infrastructure.container ->
eventos.infrastructure.messaging.broker_kafka (l.15)
    eventos.infrastructure.messaging.broker_kafka -> opentelemetry (l.4, l.5)


El núcleo de importaciones no importa otras apps (solo el shared kernel)
------------------------------------------------------------------------

importaciones.application is not allowed to import eventos:

-   importaciones.application.importar_lote_use_case.importar_lote_use_case ->
finanzas.infrastructure.container (l.59)
    finanzas.infrastructure.container -> eventos.infrastructure.container (l.12)


importaciones.application is not allowed to import finanzas:

-   importaciones.application.importar_lote_use_case.importar_lote_use_case ->
finanzas.infrastructure.container (l.59)


importaciones.application is not allowed to import hogares:

-   importaciones.application.importar_lote_use_case.importar_lote_use_case ->
finanzas.infrastructure.container (l.59)
    finanzas.infrastructure.container ->
finanzas.infrastructure.database.repositories.categoria_query_service_orm
(l.127)
    finanzas.infrastructure.database.repositories.categoria_query_service_orm ->
finanzas.infrastructure.database.models.categoria_model (l.6)
    finanzas.infrastructure.database.models.categoria_model -> hogares.models (l.10)


Los adapters de finanzas son suyos
----------------------------------

Illegal imports of protected package
finanzas.infrastructure.database.repositories.movimiento_command_repository_orm:

- tickets.infrastructure.api.v1.views.ticket_viewset ->
finanzas.infrastructure.database.repositories.movimiento_command_repository_orm
(l.139)
```

Fíjate en la primera: el *use case* de importaciones no importa Django ni OpenTelemetry, pero `finanzas.infrastructure.container` → un *query service* → `django`, y `finanzas.infrastructure.container` → `eventos.infrastructure.container` → `broker_kafka.py` → `opentelemetry`. import-linter sigue la cadena entera: llamar al contenedor de otra app desde el núcleo arrastra **toda** su infraestructura. Por eso se llama desde un *adapter*.

### 14.1 El CI

El *job* `arquitectura` (sin PostgreSQL ni Redis) pasa a ejecutar los tests de dominio, *use cases* y *fakes* de todas las apps:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -92,5 +92,5 @@ jobs:
         continue-on-error: true                 # informa sin bloquear (decide tu política)
 
-  arquitectura: # módulo 87: las capas de la arquitectura hexagonal. Sin PostgreSQL, sin Redis: no los necesita
+  arquitectura: # módulos 87 y 88: las capas de la arquitectura hexagonal. Sin PostgreSQL, sin Redis: no los necesita
     runs-on: ubuntu-latest
     defaults:
@@ -111,5 +111,5 @@ jobs:
         run: uv run lint-imports
       - name: Dominio y use cases, sin base de datos
-        run: uv run pytest core/tests/domain finanzas/tests/domain finanzas/tests/application finanzas/tests/fakes
+        run: uv run pytest ./*/tests/domain ./*/tests/application ./*/tests/fakes # el shared kernel y todas las apps
 
   estadisticas: # módulo 85: el microservicio, con PostgreSQL y Kafka de verdad
```

`./*/tests/domain` y no `*/tests/domain`: con un comodín al principio, un directorio que empezara por `-` se leería como una opción (actionlint avisa con SC2035).

---

## 15. Los tests, capa por capa

| App | `tests/domain` | `tests/application` | `tests/fakes` | `tests/infrastructure` (y comandos) |
|---|---|---|---|---|
| core | 10 | — | — | 34 |
| finanzas | 12 | 32 | 1 | 95 |
| hogares | 7 | 6 | — | 23 |
| usuarios | 3 | 5 | — | 24 |
| tickets | 12 | 13 | — | 47 |
| importaciones | 6 | 7 | — | 39 |
| eventos | 2 | 2 | — | 20 |
| informes | 2 | 2 | — | 8 |
| notificaciones | 1 | 2 | — | 13 |
| *backoffice* | — | — | — | 11 |
| **Total** | **55** | **69** | **1** | **314** |

(Recuento de `pytest --collect-only -q` en el *commit* `88`, sin los 25 del módulo 86, que en el repo va antes y aquí se lee después: 439, los del `438 passed, 1 skipped` del §16; con los ejercicios (*commit* `88 ejercicios`), 444. Los tests del §15.5, los de `DesatascarTicketUseCase` y los de los tickets e importaciones atascados están en *commits* posteriores y no cuentan aquí: tu proyecto, siguiendo el texto, tendrá algunos más.)

Los 125 de dominio, *use cases* y *fakes* corren en **0,31 s** sin base de datos (el *job* `arquitectura` les da un `DATABASE_URL` a un puerto cerrado: si uno tocara PostgreSQL, fallaría). Los 314 de infraestructura, con PostgreSQL y Redis, como siempre.

### 15.1 Dominio: la deduplicación sin base de datos

En el 87, probar "esta fila es duplicada, esta se concilia con aquel gasto" necesitaba PostgreSQL, movimientos y un extracto subido. Ahora es una función:

```python
# backend/importaciones/tests/domain/services/test_deduplicacion.py
"""Qué se hace con cada fila del extracto (módulos 75 y 88): lógica pura, sin base de datos."""

from datetime import date, timedelta
from decimal import Decimal

from importaciones.domain.bo.fila import Fila
from importaciones.domain.enums.accion import Accion
from importaciones.domain.services.deduplicacion import clasificar, huellas, repartir
from importaciones.domain.vo.candidato import Candidato
from importaciones.domain.vo.fila_leida import FilaLeida

TRES_DIAS = timedelta(days=3)


def leida(numero, dia, importe, concepto="X", saldo=None):
    return FilaLeida(numero, date(2026, 10, dia), concepto, Decimal(importe), Decimal(saldo) if saldo else None)


def test_huellas_estables_y_distintas_para_movimientos_repetidos():
    cafe = FilaLeida(numero=1, fecha=date(2026, 10, 5), concepto="CAFETERÍA LA PLAZA", importe=Decimal("-1.50"))
    otro_cafe = FilaLeida(numero=2, fecha=date(2026, 10, 5), concepto="Cafeteria la Plaza", importe=Decimal("-1.5"))
    primera, segunda = huellas(1, [cafe, otro_cafe])
    assert primera != segunda  # el mismo café dos veces el mismo día: ocurrencias 1 y 2
    assert huellas(1, [cafe]) == [primera]  # otro extracto que solo trae el primero → misma huella
    assert huellas(2, [cafe]) != [primera]  # otra cuenta, otro movimiento


def test_clasificar_duplicadas_conciliar_y_crear():
    filas = [leida(1, 1, "-45.30"), leida(2, 2, "-45.30"), leida(3, 3, "-9.99"), leida(4, 9, "-61.22")]
    hs = ["h1", "h2", "h3", "h4"]
    candidatos = [
        Candidato(100, date(2026, 10, 2), Decimal("-45.30")),  # el súper apuntado a mano el día 2
        Candidato(200, date(2026, 10, 20), Decimal("-61.22")),  # misma cantidad, pero 11 días después: no
    ]

    resultado = clasificar(filas, hs, existentes={"h3"}, candidatos=candidatos, margen=TRES_DIAS)

    assert [(f.accion, f.coincide_con_id) for f in resultado] == [
        (Accion.CONCILIAR, 100),  # el gasto manual del día 2 "absorbe" la fila del día 1
        (Accion.CREAR, None),  # el mismo importe al día siguiente: ese candidato ya está emparejado
        (Accion.DUPLICADA, None),  # ya importada en otro extracto
        (Accion.CREAR, None),
    ]


def test_repartir_un_lote():
    def fila(huella, accion, coincide=None):
        return Fila(1, date(2026, 10, 1), "X", Decimal("-1"), huella, accion, coincide)

    lote = [
        fila("a", Accion.CREAR),
        fila("b", Accion.CONCILIAR, 7),
        fila("c", Accion.CONCILIAR),
        fila("d", Accion.CREAR),
    ]
    duplicadas, conciliar, crear = repartir(lote, ya_importadas={"d"})  # "d" la creó entretanto otro extracto
    assert [f.huella for f in duplicadas] == ["d"] and [f.huella for f in conciliar] == ["b"]
    assert [(f.huella, f.accion) for f in crear] == [("a", Accion.CREAR), ("c", Accion.CREAR)]  # su gasto ya no existe
```

### 15.2 *Use cases* con *fakes*: tickets sin Tesseract, sin IA y sin finanzas

Las cuatro interfaces de tickets, en memoria, un *fake* por archivo en `tickets/tests/fakes/`. `GastosFake` hace de finanzas: guarda los gastos en un `dict` y sabe qué cuentas existen.

```python
# tickets/tests/fakes/gastos_fake.py — IGastos en memoria: finanzas, vista desde los tickets (módulo 88)
from tickets.application.ports.i_gastos import IGastos


class GastosFake(IGastos):
    """finanzas, vista desde los tickets. Guarda los gastos como dicts; `revisado` decide si se pueden descartar."""

    def __init__(self, *cuentas: tuple[int, int], categorias=("Supermercado", "Ocio")):
        self.cuentas, self.categorias = set(cuentas), list(categorias)
        self.gastos: dict[int, dict] = {}

    def nombres_de_categorias(self, hogar_id):
        return list(self.categorias)

    def existe_cuenta(self, hogar_id, cuenta_id):
        return (hogar_id, cuenta_id) in self.cuentas

    def _nuevo(self, **gasto) -> int:
        pk = len(self.gastos) + 1
        self.gastos[pk] = gasto
        return pk

    def apuntar(
        self, *, hogar_id, actor, cuenta_id, fecha, total, concepto, comercio, nif, categoria_sugerida, revisado
    ):
        return self._nuevo(
            hogar_id=hogar_id,
            creado_por=actor.usuario_id,
            fecha=fecha,
            total=total,
            concepto=concepto,
            revisado=revisado,
            de="ticket",
        )

    def registrar(self, *, hogar_id, actor, cuenta_id, fecha, total, concepto, categoria_id):
        return self._nuevo(
            hogar_id=hogar_id,
            creado_por=actor.usuario_id,
            fecha=fecha,
            total=total,
            concepto=concepto,
            categoria_id=categoria_id,
            revisado=True,
            de="persona",
        )

    def corregir(self, *, hogar_id, actor, movimiento_id, fecha, total, concepto, categoria_id):
        self.gastos[movimiento_id] |= {
            "fecha": fecha,
            "total": total,
            "concepto": concepto,
            "categoria_id": categoria_id,
            "revisado": True,
        }

    def descartar(self, *, hogar_id, actor, movimiento_id):
        if movimiento_id in self.gastos and not self.gastos[movimiento_id]["revisado"]:
            del self.gastos[movimiento_id]
            return True
        return False
```

```python
# backend/tickets/tests/fakes/mundo.py (extracto)
class Mundo:
    def __init__(self, *, respuesta=None, umbral=0.8):
        self.tickets = TicketCommandRepositoryFake()
        self.lector, self.extractor = LectorDeTicketsFake(), ExtractorDeDatosFake(respuesta)
        self.gastos = GastosFake((HOGAR, 10), (OTRO_HOGAR, 20))
        self.auditoria, self.eventos = AuditoriaFake(), PublicadorEventosFake()
        self.uow = UnidadDeTrabajoFake(self.tickets, self.gastos, self.auditoria, self.eventos)
        comun = {"tickets": self.tickets, "eventos": self.eventos, "uow": self.uow}
        self.subir = SubirTicketUseCase(gastos=self.gastos, **comun)
        self.procesar = ProcesarTicketUseCase(
            lector=self.lector,
            extractor=self.extractor,
            gastos=self.gastos,
            reloj=RelojFake(HOY, AHORA),
            umbral_confianza=umbral,
            **comun,
        )
        self.terminar = TerminarSinGastoUseCase(reloj=RelojFake(HOY, AHORA), **comun)
        self.confirmar = ConfirmarTicketUseCase(tickets=self.tickets, gastos=self.gastos, uow=self.uow)
        self.reprocesar = ReprocesarTicketUseCase(gastos=self.gastos, auditoria=self.auditoria, **comun)
        self.borrar = BorrarTicketUseCase(**comun)

    def ticket(self, estado=EstadoTicket.PENDIENTE, hogar_id=HOGAR, **extra) -> Ticket:
        """Un ticket ya subido (sin pasar por SubirTicketUseCase: así cada test prueba UN use case)."""
        t = Ticket(
            hogar_id=hogar_id,
            cuenta_id=10,
            nombre_original="ticket.jpg",
            tipo_archivo="image/jpeg",
            huella_archivo=f"h{len(self.tickets.todos())}",
            subido_por_id=7,
            estado=estado,
            **extra,
        )
        self.tickets.crear(t, b"jpeg")
        return t
```

```python
# backend/tickets/tests/application/test_procesar_ticket_use_case.py
"""ProcesarTicketUseCase con los fakes (módulo 88): OCR, IA y finanzas son interfaces; aquí, sin nada de eso."""

from decimal import Decimal

import pytest

from tickets.application.procesar_ticket_use_case.dtos.procesar_ticket_input_dto import ProcesarTicketInputDTO
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
from tickets.domain.exceptions.datos_ilegibles_exception import DatosIlegiblesException
from tickets.tests.fakes.extractor_de_datos_fake import datos
from tickets.tests.fakes.lector_de_tickets_fake import TEXTO
from tickets.tests.fakes.mundo import HOGAR, HOY, Mundo

E = EstadoTicket


def test_procesar_lee_extrae_y_apunta_el_gasto_a_nombre_de_quien_lo_subio():
    mundo = Mundo()
    t = mundo.ticket()

    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id)) == E.PROCESADO

    guardado = mundo.tickets.obtener(HOGAR, t.id)
    assert (guardado.intentos, guardado.texto_ocr, len(guardado.lineas)) == (1, TEXTO, 2)
    [gasto] = mundo.gastos.gastos.values()
    assert (gasto["total"], gasto["concepto"], gasto["creado_por"], gasto["revisado"]) == (
        Decimal("4.85"),
        "Mercadona",
        7,
        True,
    )
    assert mundo.extractor.llamadas == [(TEXTO, ["Supermercado", "Ocio"], None)]  # sin imagen: el OCR sirvió
    assert mundo.eventos.de_tipo(TicketTerminadoEvent) == [TicketTerminadoEvent(t.id)]


def test_con_dudas_el_gasto_queda_sin_revisar_y_el_ticket_a_revision():
    mundo = Mundo(respuesta=datos(confianza=0.4))
    t = mundo.ticket()
    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id)) == E.REVISAR
    assert [g["revisado"] for g in mundo.gastos.gastos.values()] == [False]


def test_sin_total_no_hay_gasto_y_sin_fecha_se_usa_la_de_hoy():
    mundo = Mundo(respuesta=datos(total=None, lineas=()))
    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(mundo.ticket().id)) == E.REVISAR and mundo.gastos.gastos == {}
    mundo = Mundo(respuesta=datos(fecha=None))
    mundo.procesar.ejecutar(ProcesarTicketInputDTO(mundo.ticket().id))
    assert [g["fecha"] for g in mundo.gastos.gastos.values()] == [HOY]


def test_un_ticket_ya_terminado_no_se_procesa_otra_vez():
    mundo = Mundo()
    t = mundo.ticket()
    mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id))
    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id)) is None  # entrega duplicada de la tarea
    assert len(mundo.gastos.gastos) == 1 and mundo.lector.lecturas == 1


def test_un_reintento_no_repite_el_ocr():
    mundo = Mundo(respuesta=ConnectionError("503"))  # un error pasajero: se propaga, la tarea reintentará
    t = mundo.ticket()
    with pytest.raises(ConnectionError):
        mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id))
    mundo.extractor.respuesta = datos()
    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id)) == E.PROCESADO
    assert mundo.lector.lecturas == 1 and mundo.tickets.obtener(HOGAR, t.id).intentos == 2


def test_si_la_ia_responde_algo_inservible_va_a_revision_sin_gasto():
    mundo = Mundo(respuesta=DatosIlegiblesException("La respuesta no contiene un JSON válido"))
    t = mundo.ticket()
    assert mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id)) == E.REVISAR
    guardado = mundo.tickets.obtener(HOGAR, t.id)
    assert "JSON" in guardado.error and mundo.gastos.gastos == {}
    assert mundo.eventos.publicados == [TicketTerminadoEvent(t.id)]


def test_si_falla_al_guardar_no_queda_ni_gasto_ni_aviso():
    mundo = Mundo()
    t = mundo.ticket()

    def roto(ticket):
        raise RuntimeError("la base de datos se ha caído")

    mundo.tickets.guardar = roto
    with pytest.raises(RuntimeError):
        mundo.procesar.ejecutar(ProcesarTicketInputDTO(t.id))
    assert mundo.gastos.gastos == {} and mundo.eventos.publicados == []  # el gasto, con la transacción del ticket
```

- **`test_si_falla_al_guardar_no_queda_ni_gasto_ni_aviso`**: la unidad de trabajo falsa deshace también `GastosFake` (es un participante más). Si un *fake* no deshiciera, este test pasaría contra un mundo que no existe.
- **`test_un_reintento_no_repite_el_ocr`**: el `LectorDeTicketsFake` cuenta cuántas veces lo llaman.

### 15.3 *Contract tests*, también para los *adapters* entre apps

`GastosFake` imita a `GastosEnFinanzas`. Si el *fake* mintiera (por ejemplo, si `descartar` borrara también un gasto revisado), los tests de tickets pasarían y producción no. Los *contract tests* prueban **los dos** con los mismos tests, contra la base de datos de verdad (y los *use cases* de finanzas de verdad):

```python
# backend/tickets/tests/infrastructure/finanzas/test_gastos_en_finanzas.py
"""Contract test de IGastos (módulo 88): el adapter hacia finanzas y su fake se portan igual."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from conftest import CategoriaFactory, CuentaFactory
from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from finanzas.models import Movimiento as MovimientoModel
from tickets.application.ports.i_gastos import IGastos
from tickets.infrastructure.finanzas.gastos_en_finanzas import GastosEnFinanzas
from tickets.tests.fakes.gastos_fake import GastosFake
from tickets.tests.fakes.mundo import HOGAR, OTRO_HOGAR


@dataclass
class Entorno:
    gastos: IGastos
    hogar: int
    otro_hogar: int
    cuenta: int
    leer_gasto: object  # id → {"total", "concepto", "revisado"}


@pytest.fixture(params=["memoria", "orm"])
def entorno(request) -> Entorno:
    if request.param == "memoria":
        gastos = GastosFake((HOGAR, 10))

        def leer(pk):
            g = gastos.gastos.get(pk)
            return None if g is None else {k: g[k] for k in ("total", "concepto", "revisado")}

        return Entorno(gastos, HOGAR, OTRO_HOGAR, 10, leer)
    request.getfixturevalue("db")
    cuenta, ajena = CuentaFactory(), CuentaFactory()
    CategoriaFactory(hogar=cuenta.hogar, nombre="Supermercado")

    def leer(pk):
        m = MovimientoModel.objects.filter(pk=pk).first()
        return None if m is None else {"total": -m.importe, "concepto": m.concepto, "revisado": m.revisado}

    return Entorno(GastosEnFinanzas(), cuenta.hogar_id, ajena.hogar_id, cuenta.pk, leer)


def test_gastos_apuntar_corregir_y_descartar(entorno):
    g, sistema, ana = entorno.gastos, Actor.sistema(en_nombre_de=None), Actor(None, Rol.MIEMBRO)
    assert "Supermercado" in g.nombres_de_categorias(entorno.hogar)
    assert g.existe_cuenta(entorno.hogar, entorno.cuenta) and not g.existe_cuenta(entorno.otro_hogar, entorno.cuenta)
    comun = {"hogar_id": entorno.hogar, "cuenta_id": entorno.cuenta, "fecha": date(2026, 10, 12)}
    propuesto = g.apuntar(
        actor=sistema,
        total=Decimal("4.85"),
        concepto="Mercadona",
        comercio="Mercadona",
        nif="",
        categoria_sugerida="",
        revisado=False,
        **comun,
    )
    revisado = g.apuntar(
        actor=sistema,
        total=Decimal("1"),
        concepto="Bar",
        comercio="",
        nif="",
        categoria_sugerida="",
        revisado=True,
        **comun,
    )
    assert entorno.leer_gasto(propuesto) == {"total": Decimal("4.85"), "concepto": "Mercadona", "revisado": False}

    assert g.descartar(hogar_id=entorno.hogar, actor=ana, movimiento_id=revisado) is False  # ya revisado: no
    assert g.descartar(hogar_id=entorno.hogar, actor=ana, movimiento_id=propuesto) is True
    assert entorno.leer_gasto(propuesto) is None and entorno.leer_gasto(revisado) is not None

    g.corregir(
        hogar_id=entorno.hogar,
        actor=ana,
        movimiento_id=revisado,
        fecha=date(2026, 10, 12),
        total=Decimal("2.50"),
        concepto="Bar Manolo",
        categoria_id=None,
    )
    assert entorno.leer_gasto(revisado) == {"total": Decimal("2.50"), "concepto": "Bar Manolo", "revisado": True}
    nuevo_id = g.registrar(actor=ana, total=Decimal("12.40"), concepto="Cena", categoria_id=None, **comun)
    assert entorno.leer_gasto(nuevo_id)["revisado"] is True
```

Cada app tiene los suyos en `tests/infrastructure/database/repositories/` (sus repositorios: hogares, miembros, invitaciones, tickets, importaciones, informes, notificaciones, cuentas y el *outbox*), y las que hablan con finanzas, en `tests/infrastructure/finanzas/` (`GastosEnFinanzas`, `MovimientosEnFinanzas`).

### 15.4 La API: las reglas del dominio llegan como *problem details*

```python
# backend/hogares/tests/infrastructure/api/v1/test_reglas_api.py
"""Reglas de los hogares vistas desde la API (módulo 88): las del dominio llegan como problem details."""

import pytest

from conftest import CategoriaFactory, CuentaFactory
from eventos.domain.services.mensajes import MEMBRESIAS, MOVIMIENTOS
from eventos.models import EventoPendiente
from hogares.models import Membresia

pytestmark = pytest.mark.django_db
URL = "/api/v1/hogares/"


def test_el_ultimo_admin_no_puede_expulsarse(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    c = cliente(roles["admin"])
    yo = Membresia.objects.get(hogar=hogar, usuario=roles["admin"])
    r = c.delete(f"{URL}{hogar.pk}/miembros/{yo.pk}/")
    assert r.status_code == 409 and r.json()["type"] == "ultimo_administrador"
    lector = Membresia.objects.get(hogar=hogar, usuario=roles["lector"])
    assert c.delete(f"{URL}{hogar.pk}/miembros/{lector.pk}/").status_code == 204


def test_una_zona_horaria_que_no_existe_es_un_400_y_no_un_dashboard_roto(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    c = cliente(roles["admin"])
    r = c.patch(f"{URL}{hogar.pk}/", {"zona_horaria": "Europa/Madrid"})
    assert r.status_code == 400 and "zona_horaria" in r.json()["errors"]
    assert c.get(f"{URL}{hogar.pk}/dashboard/").status_code == 200  # el dashboard sigue funcionando
    assert c.patch(f"{URL}{hogar.pk}/", {"zona_horaria": "Atlantic/Canary"}).status_code == 200


def test_borrar_un_hogar_deja_un_tombstone_por_movimiento_y_membresia(cliente, hogar_con_roles):
    # La cascada no pasa por ningún use case: la cubren los receivers de cascada de eventos (módulo 88)
    hogar, roles = hogar_con_roles
    c = cliente(roles["admin"])
    cuenta, categoria = CuentaFactory(hogar=hogar), CategoriaFactory(hogar=hogar)
    ids = {
        c.post(
            f"{URL}{hogar.pk}/movimientos/",
            {"fecha": "2026-10-01", "importe": "-5", "concepto": "Pan", "cuenta": cuenta.pk, "categoria": categoria.pk},
        ).json()["id"]  # fmt: skip
        for _ in range(2)
    }
    EventoPendiente.objects.all().delete()
    assert c.delete(f"{URL}{hogar.pk}/").status_code == 204
    tombstones = EventoPendiente.objects.filter(valor__isnull=True)
    assert {int(e.clave) for e in tombstones.filter(topic=MOVIMIENTOS)} == ids
    # Y nada más de esos movimientos: la cascada de sus categorías no los vuelve a publicar como "cambiados"
    assert EventoPendiente.objects.filter(topic=MOVIMIENTOS).count() == len(ids)
    assert {e.clave for e in tombstones.filter(topic=MEMBRESIAS)} == {f"{hogar.pk}:{u.pk}" for u in roles.values()} - {
        f"{hogar.pk}:{roles['ajeno'].pk}"
    }
```

El resto de tests de la API de cada app (los del 74, 75, 76, 78, 79…) solo cambian sus `import` y su sitio (`tests/infrastructure/api/v1/`): mismas rutas, mismas respuestas.

---

### 15.5 Dos peticiones a la vez

Como en el §13.6 del módulo 87: PostgreSQL de verdad, `transaction=True`, dos hilos con su conexión y un retraso en el hueco entre leer y escribir, para que la carrera salga siempre. Dos administradores que se echan a la vez (el orden de los bloqueos del 88b §5.2):

```python
# backend/hogares/tests/infrastructure/test_concurrencia_miembros.py
"""Módulos 71 y 88: dos administradores, y cada uno echa al otro a la vez. La regla (el último no se va) se cumple con
las filas bloqueadas; y el orden de los bloqueos (primero todos los administradores, en orden de pk) hace que la
segunda petición ESPERE a la primera en vez de quedarse en un deadlock, que PostgreSQL resuelve abortando una: un 500
en vez del 409 ultimo_administrador. Con PostgreSQL de verdad y dos hilos, cada uno con su conexión."""

import threading
import time

import pytest
from django.db import connection

from conftest import HogarFactory, MembresiaFactory
from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from hogares.application.expulsar_miembro_use_case.dtos.expulsar_miembro_input_dto import ExpulsarMiembroInputDTO
from hogares.domain.exceptions.ultimo_administrador_exception import UltimoAdministradorException
from hogares.infrastructure import container
from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel
from hogares.infrastructure.database.repositories.membresia_command_repository_orm import (
    MembresiaCommandRepositoryORM,
)


@pytest.mark.django_db(transaction=True)
def test_dos_administradores_que_se_echan_a_la_vez_uno_recibe_ultimo_administrador(mocker):
    hogar = HogarFactory()
    x, y = (MembresiaFactory(hogar=hogar, rol="admin") for _ in range(2))
    dentro, resultados = threading.Event(), {}
    obtener = MembresiaCommandRepositoryORM.obtener

    def obtener_y_esperar(self, *args, **kwargs):
        membresia = obtener(self, *args, **kwargs)
        if threading.current_thread().name == "A":  # A ya tiene sus bloqueos: que B llegue mientras tanto
            dentro.set()
            time.sleep(0.5)
        return membresia

    mocker.patch.object(MembresiaCommandRepositoryORM, "obtener", obtener_y_esperar)

    def echar(quien, a_quien):
        try:
            container.expulsar_miembro().ejecutar(
                ExpulsarMiembroInputDTO(hogar.pk, Actor(usuario_id=quien.usuario_id, rol=Rol.ADMIN), a_quien.pk)
            )
            resultados[threading.current_thread().name] = "fuera"
        except UltimoAdministradorException:
            resultados[threading.current_thread().name] = "ultimo_administrador"
        except Exception as e:  # noqa: BLE001  (un deadlock: lo que no debe pasar)
            resultados[threading.current_thread().name] = type(e).__name__
        finally:
            connection.close()

    a = threading.Thread(target=echar, args=(y, x), name="A")  # Y echa a X
    b = threading.Thread(target=echar, args=(x, y), name="B")  # X echa a Y
    a.start()
    assert dentro.wait(5)
    b.start()
    a.join(10)
    b.join(10)

    assert resultados == {"A": "fuera", "B": "ultimo_administrador"}
    assert list(MembresiaModel.objects.filter(hogar=hogar).values_list("pk", flat=True)) == [y.pk]
```

Con el orden al revés (la membresía primero y los administradores después), `B` acaba en `OperationalError` (*deadlock detected*): el 500 que el test descarta. Y dos extractos solapados que concilian el mismo gasto (el `bloquear=True` del 88a §4.5), en el mismo archivo que el de las categorías:

```python
# backend/finanzas/tests/infrastructure/test_concurrencia.py (extracto)
@pytest.mark.django_db(transaction=True)
def test_dos_extractos_solapados_a_la_vez_concilian_el_gasto_una_sola_vez(mocker):
    """Módulo 88: conciliar decide con lo leído (los que aún no tienen huella) y escribe después. Sin bloquear, los dos
    extractos lo ven libre, los dos creen que lo han conciliado y gana la última huella."""
    from conftest import CuentaFactory, MovimientoFactory
    from finanzas.application.conciliar_movimientos_use_case.dtos.conciliar_movimientos_input_dto import (
        ConciliarMovimientosInputDTO,
    )
    from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
    from finanzas.infrastructure.database.repositories.movimiento_command_repository_orm import (
        MovimientoCommandRepositoryORM,
    )

    cuenta = CuentaFactory()
    gasto = MovimientoFactory(cuenta=cuenta)
    dentro, conciliados = threading.Event(), {}
    obtener_varios = MovimientoCommandRepositoryORM.obtener_varios

    def leer_y_esperar(self, *args, **kwargs):
        leidos = obtener_varios(self, *args, **kwargs)
        if threading.current_thread().name == "A":
            dentro.set()
            time.sleep(0.5)  # el hueco en el que B, sin bloqueo, también lo vería libre
        return leidos

    mocker.patch.object(MovimientoCommandRepositoryORM, "obtener_varios", leer_y_esperar)

    def conciliar(huella):
        try:
            entrada = ConciliarMovimientosInputDTO(cuenta.hogar_id, actor(), {gasto.pk: huella})
            conciliados[threading.current_thread().name] = container.conciliar_movimientos().ejecutar(entrada)
        finally:
            connection.close()

    a = threading.Thread(target=conciliar, args=("a" * 64,), name="A")
    b = threading.Thread(target=conciliar, args=("b" * 64,), name="B")
    a.start()
    assert dentro.wait(5)
    b.start()
    a.join(10)
    b.join(10)

    assert conciliados == {"A": [gasto.pk], "B": []}  # B esperó, y ya lo vio conciliado
    fila = MovimientoModel.objects.get(pk=gasto.pk)
    assert (fila.huella, fila.version) == ("a" * 64, gasto.version + 1)  # y la versión sube: un If-Match viejo, 412
```

Sin el `select_for_update()`, los dos devuelven el gasto como conciliado y la huella que queda es la de `B`. Las dos contrapruebas se hicieron: el test vigila lo que dice.

## 16. Verificación: nada observable cambia

| Comprobación | Resultado |
|---|---|
| Tests del *backend* (`pytest -n 2`) | **438 passed, 1 skipped**: los del *commit* `88` sin los del módulo 86 (con los ejercicios, 443 + 1); con lo que enseña el texto, algunos más (§15) |
| Dominio, *use cases* y *fakes* sin base de datos | 125 tests en 0,31 s (*job* `arquitectura`; 128 con los ejercicios) |
| `ruff check` y `ruff format --check` | Sin cambios |
| `manage.py makemigrations --check --dry-run` | `No changes detected` (mismas tablas, mismo `app_label`) |
| Esquema OpenAPI | `spectacular` **byte a byte igual** al del 87 (`git diff schema.yml` vacío) |
| `lint-imports` | **21 contratos** cumplidos (22 con los ejercicios); 3 rotos en la contraprueba de §14 |
| Las respuestas de la API | 107 peticiones (listados con filtros, búsqueda, orden y páginas; detalles; 404; acciones que fallan) a hogares, `/auth/me/`, tickets, importaciones, notificaciones, informes y el *backoffice*, contra el Gastos del 87 y contra este: mismo *status*, mismas cabeceras y mismo cuerpo. La única diferencia es un texto de la auditoría: la `representacion` de un ticket la da el BO (`Ticket 3 (pendiente)`, con el valor del estado) |
| El *frontend* | Sin cambios: ni una línea (tampoco `esquema.ts`, que se genera del esquema) |
| `manage.py preparar_e2e` (el *seed* por los *use cases*, con la alarma activa) | 318 movimientos (300 + 18 nóminas), 318 eventos `movimiento.creado` y el de la membresía en el *outbox*, un presupuesto |
| El *relay* contra un Kafka de verdad (`apache/kafka:4.3.2`) | Los 24 tests de eventos, **sin *skip***: `test_contra_kafka_de_verdad` publica y consume en un topic de 3 particiones |

Y las contrapruebas: import-linter rompe con un `import` prohibido (§14); el test de los nombres falla sin `name=` (88a §2.5); la alarma salta con un `save()` del ORM y no con una cascada (§13.3); un *fake* que no deshace rompe `test_si_falla_al_guardar_no_queda_ni_gasto_ni_aviso` (§15.2).

---

## 17. Las convenciones, al día

`docs/arquitectura.md` añade lo que trae este módulo: las carpetas de `infrastructure/` que finanzas no tenía (el ACL, *anti-corruption layer*, `infrastructure/finanzas/`, `ocr/`, `ia/`, `lectores/`, `pdf/`, `auth/`, `websocket/`, `realtime/`, `i18n/`, `metrics/`), lo que crece el *shared kernel*, las reglas de import-linter (los cinco tipos), la tabla de convenciones (entre apps, *tasks* de `django.tasks`, excepciones de un *adapter*, *actores* de proceso, la alarma, las cascadas, el *backoffice*, los subdominios genéricos) y un mapa de qué ofrece y qué necesita cada app. La sección "mientras dure la migración" desaparece: ya no hay migración.

````diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -55,4 +55,5 @@ finanzas/
 │   └── container.py      composition root: una función por use case
 ├── models.py             puerta de entrada de los modelos: Django los busca en <app>.models
+├── tasks.py              (solo si tiene tareas de django.tasks) reexporta su ruta estable: <app>.tasks.<función>
 ├── migrations/           en la raíz de la app, como siempre
 ├── management/commands/  donde Django los busca (son adapters de entrada)
@@ -61,10 +62,28 @@ finanzas/
 ```
 
+Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que finanzas no necesita:
+
+| Carpeta | Qué hay | Apps |
+|---|---|---|
+| `infrastructure/finanzas/` | El *adapter* hacia OTRA app (*anti-corruption layer*): `gastos_en_finanzas.py` → `GastosEnFinanzas(IGastos)`, `movimientos_en_finanzas.py` → `MovimientosEnFinanzas(IMovimientos)`, `datos_del_informe_en_finanzas.py` → `DatosDelInformeEnFinanzas(IDatosDelInforme)` | tickets, importaciones, informes |
+| `infrastructure/ocr/`, `ia/`, `lectores/`, `pdf/` | *Adapters* de salida a servicios externos: `LectorTesseract`, `ExtractorIA` (con su cliente, sus *serializers* de validación y sus excepciones), `LectorDeArchivos` (CSV y PDF de cualquier banco), `MaquetadorWeasyPrint` | tickets, importaciones, informes |
+| `infrastructure/auth/` | Lo que ya resuelve Django detrás de un port: `PoliticaDeContrasenasDjango`, `SesionesSimpleJWT`, `EnlacesDjango` | usuarios |
+| `infrastructure/websocket/` | Adapter de entrada de Channels: `consumers.py`, `middleware.py` (el ticket de un solo uso), `routing.py` | notificaciones |
+| `infrastructure/realtime/`, `i18n/` | *Adapters* de salida: la *channel layer* (`tiempo_real.py`, `grupos.py`) y `TraductorDjango(ITraductor)` | notificaciones |
+| `infrastructure/metrics/` | Métricas de negocio de OpenTelemetry (*gauges* que leen un use case de consulta) | tickets, eventos |
+| `infrastructure/messaging/` + `relay/` | El *outbox* (`OutboxDjango(IOutbox)`), Kafka (`BrokerKafka(IBroker)`) y el *relay* que publica los pendientes | eventos |
+
 `core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
 repositories/queries}` (`Dinero`, `Mes`, `Actor`, `Rol`, `Accion`, `DominioException` y sus subclases, `diferencias`,
-`IAuditable`, `Pagina[T]`, `Paginacion`, `PaginacionCursor`), `core/application/dtos/` (`PaginaOutputDTO[T]`),
-`core/application/ports/` (`IUnidadDeTrabajo`, `IPublicadorEventos`, `IAuditoria`, `IReloj`) y
-`core/infrastructure/` (sus adapters de Django, el *exception handler*, la paginación y las piezas de los
-*serializers* que llaman al dominio). Lo que no sea de todas las apps, no va en core.
+`normalizar`, `IAuditable`, `Pagina[T]`, `Paginacion`, `PaginacionCursor`, `ListadoDelHogarQuery`),
+`core/application/dtos/` (`PaginaOutputDTO[T]`), `core/application/ports/` (`IUnidadDeTrabajo`,
+`IPublicadorEventos`, `IAuditoria`, `IReloj`) y `core/infrastructure/`: sus *adapters* de Django
+(`database/`, `clock/`), el *exception handler* y la paginación (`api/`), las piezas que comparten las views
+(`api/views/consultas.py`: los query params de un listado; `roles.py`; `health.py`), la búsqueda de los query
+services (`database/busqueda.py`), las tareas (`tasks/ruta_estable.py`, `tasks/agrupar.py`), la alarma de las
+escrituras sin use case (`signals/red_de_seguridad.py`), el *circuit breaker* (`cache/`), el `request_id` de los
+logs (`logging/`), OpenTelemetry (`telemetry/`), la huella de un archivo (`storage/`) y el texto de una hoja de cálculo
+sin fórmulas (`hojas_de_calculo/`). Sus *fakes*, que usan los tests de todas las apps, en `core/tests/fakes/`. Lo que
+no sea de todas las apps, no va en core.
 
 ## 2. Nombres
@@ -110,12 +129,24 @@ repositories/queries}` (`Dinero`, `Mes`, `Actor`, `Rol`, `Accion`, `DominioExcep
 Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job* `arquitectura` del CI):
 
-1. `*.domain` y `*.application` no importan django, rest_framework, drf_spectacular, django_filters, celery,
-   psycopg ni opentelemetry (ni directa ni indirectamente).
-2. Dentro de la app, de arriba abajo: `infrastructure.api | infrastructure.signals.receivers` →
-   `infrastructure.tasks` → `infrastructure.container` → `infrastructure.messaging` → `infrastructure.cache` →
-   `infrastructure.database | infrastructure.signals.finanzas_signals` → `application` → `domain`. Nunca hacia arriba.
+1. `*.domain` y `*.application` (de todas las apps y de core) no importan django, rest_framework,
+   drf_spectacular, django_filters, celery, channels, psycopg, opentelemetry, confluent_kafka, weasyprint,
+   pytesseract ni httpx (ni directa ni indirectamente).
+2. Dentro de cada app, de arriba abajo (un solo contrato `layers` con todas las apps como `containers`; las capas
+   que una app no tiene van entre paréntesis, opcionales): `infrastructure.api | infrastructure.signals.receivers |
+   infrastructure.metrics` → `infrastructure.websocket` → `infrastructure.tasks` → `infrastructure.relay` →
+   `infrastructure.container` → `infrastructure.messaging | infrastructure.finanzas` → `infrastructure.cache |
+   infrastructure.realtime` → `infrastructure.database | auth | ocr | ia | lectores | pdf | i18n |
+   signals.<app>_signals` → `application` → `domain`. Nunca hacia arriba.
 3. `core.domain` y `core.application` no importan ninguna app.
+4. El núcleo de una app (`domain` + `application`) no importa ninguna otra app (un contrato `<app>-nucleo` por
+   app): lo que necesita de otra es un port suyo, en sus palabras (`IGastos`, `IMovimientos`), y su
+   `infrastructure/finanzas/` lo implementa con la otra.
+5. Los *adapters* de una app son suyos (un contrato `protected` por app): desde fuera solo se importan su
+   `container`, sus InputDTOs, su `domain`, sus modelos (`<app>.models`, para FK y lecturas), sus query services
+   (`database/repositories/*_query_service_orm.py`), sus signals (`signals/<app>_signals.py`) y, de hogares,
+   `api/base/` (la base de las vistas anidadas). El ACL (`infrastructure/finanzas/`) también es de su app. `config`
+   monta las URLs y el ASGI.
 
-Cada app que se reorganiza añade su contrato de capas (copia el de finanzas con sus carpetas).
+Una app nueva se añade a `root_packages`, a `containers` del contrato de capas y con sus contratos 4 y 5.
 
 ## 4. Interfaces con `abc.ABC`, no con `typing.Protocol`
@@ -224,5 +255,13 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | Autorización | `Actor(usuario_id, rol)` lo construye el adapter de entrada (`DelHogarViewSet.actor`; `Actor.sistema()` en tareas). Todo id externo se busca "en este hogar". |
 | Tarea de Celery | Un archivo por tarea en `infrastructure/tasks/`, con `name="<app>.tasks.<función>"`. `apps.ready()` importa los receivers y las tareas. |
-| CRUD puro | Si un recurso no tiene reglas ni efectos (las cuentas), se queda como `ModelViewSet` sobre el ORM. Se extrae a use case con la primera regla. |
+| Tarea de django.tasks | Un archivo en `infrastructure/tasks/` con `@ruta_estable("<app>.tasks")` debajo de `@task` (la ruta es su identidad en la cola) y un `<app>/tasks.py` que la reexporta. El publicador la encola con `import_string(RUTA).enqueue(...)`; las de Celery, por su nombre (`current_app.tasks[NOMBRE]`), sin importar `tasks/` (está por encima). |
+| Excepción de un adapter | La que no es del dominio (`TransitorioIAException`, `CircuitoAbiertoException`, `SinTransaccionException`) vive en un archivo junto a su adapter, con el mismo sufijo. |
+| Entre apps | Una app pide a otra con el contenedor de la otra, desde su `infrastructure/finanzas/` (*anti-corruption layer*), que traduce a sus propios tipos (un ticket habla de su `total`; finanzas, de un `importe` negativo). Escribir en las tablas de otra app con el ORM está prohibido; leerlas, con sus modelos o sus query services, no. |
+| Actor de un proceso | `Actor.sistema(en_nombre_de=usuario_id)` en tareas que trabajan para alguien (lo creado queda a su nombre); `Actor.soporte(usuario_id)` en el backoffice (rol ADMIN en cualquier hogar, auditado con su usuario). |
+| Escrituras sin use case | Movimientos, presupuestos, categorías y membresías tienen eventos que solo publica el use case. Sus receivers de `post_save`/`post_delete` son una alarma (`vigilar`, en `core/infrastructure/signals/red_de_seguridad.py`): lanzan `EscrituraSinCasoDeUsoException` con `EXIGIR_CASOS_DE_USO=True` (dev, tests, E2E) y en producción dejan un error en el log. El repositorio marca lo que guarda (`publicados_por_caso_de_uso`) y lo que escribe en bloque va dentro de `en_un_caso_de_uso()`; los datos de partida de un test (factories), dentro de `escrituras_directas()`. |
+| Cascadas | Lo que borra la base de datos por cascada (borrar un hogar) no pasa por los use cases de los hijos: los receivers lo detectan con el argumento `origin` de `post_delete` (`es_cascada`) y publican solo lo imprescindible (tombstones). |
+| Backoffice | Un adapter de entrada más, sin dominio propio: lee de TODOS los hogares con sus use cases de consulta (`backoffice/domain/repositories/i_<x>_soporte_query_service.py`) y, para cambiar algo, llama a los use cases de la app dueña con `Actor.soporte`. Los permisos son los de Django (`PermisosPorAccion`), no un `rol_minimo`. |
+| CRUD puro | Si un recurso no tiene reglas ni efectos (crear y editar cuentas, `/auth/me/`, marcar notificaciones como leídas, activar un usuario o pausar una tarea desde el backoffice), se queda sobre el ORM. Se extrae a use case con la primera regla. |
+| Subdominio genérico | Lo que ya resuelve Django (usuarios: hash de contraseñas, `AbstractBaseUser`, tokens de un solo uso) se usa a través de un port (`IPoliticaDeContrasenas`, `IEnlaces`, `ISesiones`), sin reescribirlo. `usuarios/managers.py` se queda donde está: las migraciones lo importan por su ruta. |
 
 ## 10. Tests en espejo
@@ -232,26 +271,33 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | `tests/domain/{bo,services}/test_<módulo>.py` | Invariantes y reglas de BOs y domain services | No (pytest-django la bloquea) |
 | `tests/application/test_<use_case>.py` | Orquestación de cada use case con `tests/fakes/` (`Mundo`): permisos, qué se guarda, audita y publica, rollback | No |
-| `tests/fakes/` | Un fake por interfaz (`<x>_fake.py`, hereda de ella), `mundo.py` y los tests de los propios fakes | No |
+| `tests/fakes/` | Un fake por interfaz (`<x>_fake.py`, hereda de ella) y `mundo.py`; los de core (`AuditoriaFake`, `PublicadorEventosFake`, `UnidadDeTrabajoFake`, `RelojFake`, `AlmacenEnMemoria`), en `core/tests/fakes/` | No |
 | `tests/infrastructure/database/repositories/` | *Contract tests* (fake y ORM, los mismos tests) y query services | Sí |
+| `tests/infrastructure/finanzas/` | *Contract test* del ACL: el *adapter* hacia finanzas y su fake, con los mismos tests | Sí |
 | `tests/infrastructure/api/v1/` | La API de extremo a extremo (`test_api.py`, `test_reglas_api.py`, `test_dashboard_view.py`…) | Sí |
 
-El *job* `arquitectura` del CI ejecuta `domain`, `application` y `fakes` sin PostgreSQL.
+El *job* `arquitectura` del CI ejecuta `./*/tests/domain` y `./*/tests/application` (el shared kernel y todas las
+apps) sin PostgreSQL.
+
+## 11. Las apps y sus relaciones
 
-## 11. Mientras dure la migración (hasta el 88)
+| App | Escribe con use cases | Necesita de otras apps (sus ports) | Ofrece |
+|---|---|---|---|
+| finanzas | movimientos, categorías, presupuestos, cuentas (al borrar) | — | su contenedor (también `apuntar_movimientos`, `conciliar_…`, `eliminar_movimientos`, `descartar_propuestos`), query services, `finanzas_signals` |
+| hogares | hogares, membresías, invitaciones | — | su contenedor, query services, `hogares_signals`, `api/base/` |
+| usuarios | registro, recuperación, contraseña | — | `usuarios.models` |
+| tickets | tickets | `IGastos` → finanzas | `tickets_signals`, `TicketQueryServiceORM` (los atascados) |
+| importaciones | importaciones y sus filas | `IMovimientos` → finanzas | `importaciones_signals` |
+| informes | informes mensuales | lee el dashboard y los movimientos del mes (query services de finanzas) | `informes_signals` |
+| notificaciones | notificaciones | `IDestinatarios` (usuarios y membresías, por sus modelos) | — (escucha las signals de las demás) |
+| eventos | el outbox | — | `IOutbox` (lo usan los publicadores de finanzas y hogares) |
+| backoffice | nada propio | los use cases de tickets, importaciones y finanzas, con `Actor.soporte` | — |
 
-- Las apps aún sin esta estructura (tickets, importaciones, backoffice, informes, notificaciones…) siguen escribiendo
-  movimientos con el ORM. Para ellas siguen los receivers de `post_save`/`post_delete` (finanzas y eventos): la
-  **red de seguridad** (`core/infrastructure/signals/red_de_seguridad.py`). Lo que guarda un use case viene marcado y
-  los receivers lo saltan.
-- Desde fuera de finanzas se importa, de momento: `finanzas.models`, `finanzas.infrastructure.signals.finanzas_signals`,
-  `finanzas.infrastructure.database.services.reconocimiento_comercios` y el `DashboardQueryServiceORM` (informes, sin use
-  case hasta el 88). En el 88, las escrituras de otras apps pasan a los use cases de finanzas
-  (por el contenedor) y desaparece la red de seguridad.
+- Los procesos crean y borran movimientos con los use cases de finanzas, así que cada cambio tiene sus eventos
+  (outbox de Kafka, avisos, comprobación de presupuestos) y, si lo pide una persona, su auditoría.
+- Lo que una app avisa a otra va por sus signals (`<app>_signals.py`), que emite su publicador al confirmar la
+  transacción. Quien escucha (las notificaciones) no sabe nada de cómo se produjo.
 
 ## 12. Lo que viene
 
-- **88**: hogares, usuarios, tickets, importaciones, informes, notificaciones, backoffice y eventos con esta misma
-  estructura; tickets e importaciones crean movimientos con use cases de finanzas; el backoffice recategoriza con
-  `RecategorizarMovimientosUseCase` (hoy duplica la lógica); un contrato de independencia entre apps.
 - **89**: estadisticas (FastAPI) con el mismo árbol: `domain`, `application/<use_case>/` con DTOs de Pydantic,
   `infrastructure/{api/v1/{routers,schemas}, database/{models,repositories}, messaging}`, un `APIRouter` por módulo
````

### Lo que viene

- **Módulos 86, 86b y 86c**: el despliegue en AWS (Vercel, *staging* y producción, Terraform, la Lambda de los tickets y el monitor de costes), con los archivos de Django en esta estructura.
- **Módulo 89**: el servicio de estadísticas (FastAPI, módulo 85) con las mismas ideas: `domain`, `application`, `infrastructure/{api,kafka,persistence}`, SQLAlchemy solo en persistencia, `Depends` de FastAPI como *composition root* e import-linter en su CI. Su contrato de entrada es `eventos/domain/services/mensajes.py` (§9.1).
- **Parte 7**: el agente de IA. Sus *tools* son otro *adapter* de entrada: "recategoriza estos gastos" llama a `RecategorizarMovimientosUseCase` con el `Actor` de quien chatea, con sus permisos, su auditoría y sus eventos, sin una línea de lógica nueva; "¿cuánto gasté en súper?" lee con los mismos *use cases* de consulta que la API.

---
## ✅ Resultado del módulo

Las nueve apps de Django de *Gastos* tienen la misma forma: un núcleo de Python puro (BOs, *value objects*, eventos, interfaces, *use cases* con sus DTOs), *adapters* de entrada y de salida en `infrastructure/` y un `infrastructure/container.py` que los monta. tickets lee con un `ILectorDeTickets` (Tesseract) y extrae con un `IExtractorDeDatos` (la IA); importaciones lee con un `ILectorDeExtractos` y decide qué hacer con cada fila en su dominio, sin base de datos; notificaciones habla con Channels por dos *adapters*; el *outbox* es un *port* de los publicadores. Ninguna app escribe en las tablas de otra: tickets, importaciones, el *seed* y el *backoffice* piden los *use cases* de finanzas (`ApuntarMovimientosUseCase`, `ConciliarMovimientosUseCase`, `EliminarMovimientosUseCase`, `RecategorizarMovimientosUseCase`) desde un *adapter* propio, y así cada movimiento pasa por sus reglas, su auditoría y sus eventos. Todo lo que se lee, también en el *backoffice*, cruza un *use case* de consulta y un *query service*. Las *tasks* conservan su identidad (`name=` y `ruta_estable`), las cascadas publican sus *tombstones* gracias a `origin`, y una alarma sustituye a la red de seguridad del 87. 125 tests de dominio, *use cases* y *fakes* corren en 0,31 s sin base de datos, y 21 contratos de import-linter vigilan las capas de cada app y lo que cada una puede importar de las demás. Para el *frontend*, nada ha cambiado: mismo esquema OpenAPI byte a byte, mismas respuestas de la API.

## ❌ Errores típicos

- **Llamar al contenedor de otra app desde un *use case***: arrastra su infraestructura entera al núcleo (import-linter enseña la cadena: `finanzas.container → eventos.container → broker_kafka.py → opentelemetry`, §14). Desde un *adapter*.
- **Reutilizar el repositorio de otra app "porque ya hace lo que necesito"**: guarda, pero se salta las reglas, la auditoría y los eventos del *use case*. El contrato `protected` lo impide.
- **Capturar en el núcleo los errores de otra app**: un `except CuentaNoEncontrada` de finanzas en el núcleo de tickets acopla los dos dominios. Aquí los errores de finanzas son `DominioException` del *shared kernel* y llegan a la API tal cual (el `manejador_errores` los convierte en su 400 o 404); el *adapter* traduce tipos y signos, no errores. Si un día el núcleo tuviera que **decidir** algo ante un error de finanzas (un gasto imposible → a revisión), ese sería el momento de una excepción propia de tickets, lanzada por el *adapter*.
- **Mover una *task* sin fijar su identidad**: en Celery cambia el nombre (y la cola, si `CELERY_TASK_ROUTES` va por nombre); en `django.tasks`, la ruta que guarda la cola.
- **Importar `infrastructure/tasks/` desde el publicador**: ciclo de capas. Se encola por el nombre estable.
- **Leer con un `QuerySet` en la *view* "porque es solo un listado"**: la lectura queda atada a DRF y un comando o el agente de IA no la pueden reutilizar. Un *use case* de consulta y un *presenter*: el JSON es el mismo.
- **Un *use case* por cada hijo de una cascada**: el BO y su auditoría no aportan nada en un borrado en bloque. Django recorre la cascada (carga los hijos y emite las *signals*); un *receiver* mira `origin` y publica los *tombstones*.
- **Creer que la cascada la hace PostgreSQL**: con `on_delete=CASCADE` la hace Django, y por eso hay *signals*. Con `db_on_delete=DB_CASCADE` no las hay, y los *tombstones* se pierden sin avisar.
- **Quitar la red sin poner nada**: la próxima escritura con el ORM perderá su evento en silencio. La alarma falla en desarrollo y avisa en producción.
- **Silenciar la alarma con `escrituras_directas()` en el código de la aplicación**: es para los datos de partida de los tests. Si hace falta en producción, falta un *use case*.
- **Factories que publican eventos**: los tests del *outbox* contarían eventos de los datos de partida. El cambio que se prueba, con el *use case*.
- **Bloquear en un orden distinto en cada *use case***: dos peticiones se esperan en círculo y PostgreSQL aborta una (*deadlock*, un 500). Siempre lo mismo primero y en orden de *pk* (88b §5.2).
- **Decidir con lo leído y escribir después, sin bloquear**: dos procesos a la vez deciden con los mismos datos (88a §4.5). `SELECT … FOR UPDATE` o la condición en el `WHERE`.
- **Un *fake* de otra app sin *contract test***: `GastosFake` puede mentir sobre finanzas igual que un repositorio falso miente sobre PostgreSQL.
- **Reescribir lo que ya resuelve Django** (contraseñas, *tokens* de un solo uso) "para que sea hexagonal": un *port* delante basta.

## 🏋️ Ejercicio

Tres ejercicios: **crecer** un *port* con su *contract test*, **fijar** una decisión de diseño entre apps en el CI y **añadir** una dependencia a unos *use cases* sin tocar sus *adapters* de entrada.

1. **Salir de un hogar.** `POST /hogares/{h}/miembros/salir/`: cualquier miembro (también un lector) se va del hogar; el último administrador no puede (409 `ultimo_administrador`). La regla tiene que ser **la misma** que al expulsar, no una copia. ¿Qué necesita saber el *use case* que hoy no le da ningún *port*?
2. **Los procesos no se conocen.** tickets, importaciones e informes trabajan sobre finanzas y hogares y avisan con *signals*; ninguno debería importar a otro, ni directa ni indirectamente. Haz que el CI lo garantice, y comprueba que lo detecta.
3. **Auditar los cambios de miembros.** Cambiar el rol, expulsar y salir de un hogar quedan en la auditoría: quién cambió qué de quién. Si la auditoría falla, nadie sale del hogar. Sin tocar las *views*.

<details>
<summary>Solución</summary>

### 1. Salir de un hogar

El *use case* necesita **la membresía de quien pide**, y `IMembresiaCommandRepository` solo sabe buscar por id de membresía. La interfaz crece un método:

```diff
diff --git a/backend/hogares/domain/repositories/i_membresia_command_repository.py b/backend/hogares/domain/repositories/i_membresia_command_repository.py
--- a/backend/hogares/domain/repositories/i_membresia_command_repository.py
+++ b/backend/hogares/domain/repositories/i_membresia_command_repository.py
@@ -10,4 +10,8 @@ class IMembresiaCommandRepository(ABC):
         """De ESE hogar, o MiembroNoEncontradoException."""
 
+    @abstractmethod
+    def del_usuario(self, hogar_id: int, usuario_id: int, *, bloquear: bool = False) -> Membresia:
+        """La membresía de esa persona en ese hogar, o MiembroNoEncontradoException (ejercicio 1 del módulo 88)."""
+
     @abstractmethod
     def admins(self, hogar_id: int) -> int:
```

Con sus dos implementaciones, la del ORM y la del *fake*:

```diff
diff --git a/backend/hogares/infrastructure/database/repositories/membresia_command_repository_orm.py b/backend/hogares/infrastructure/database/repositories/membresia_command_repository_orm.py
--- a/backend/hogares/infrastructure/database/repositories/membresia_command_repository_orm.py
+++ b/backend/hogares/infrastructure/database/repositories/membresia_command_repository_orm.py
@@ -23,4 +23,11 @@ class MembresiaCommandRepositoryORM(IMembresiaCommandRepository):
         return membresia_a_bo(fila)
 
+    def del_usuario(self, hogar_id, usuario_id, *, bloquear=False):
+        consulta = MembresiaModel.objects.filter(hogar_id=hogar_id, usuario_id=usuario_id)
+        fila = (consulta.select_for_update() if bloquear else consulta).first()
+        if fila is None:
+            raise MiembroNoEncontradoException()
+        return membresia_a_bo(fila)
+
     def admins(self, hogar_id: int) -> int:
         # FOR UPDATE de los administradores (como el módulo 71): dos peticiones a la vez no pueden quitar cada una a
diff --git a/backend/hogares/tests/fakes/membresia_command_repository_fake.py b/backend/hogares/tests/fakes/membresia_command_repository_fake.py
--- a/backend/hogares/tests/fakes/membresia_command_repository_fake.py
+++ b/backend/hogares/tests/fakes/membresia_command_repository_fake.py
@@ -19,4 +19,10 @@ class MembresiaCommandRepositoryFake(AlmacenEnMemoria, IMembresiaCommandReposito
         return copia(m)
 
+    def del_usuario(self, hogar_id, usuario_id, *, bloquear=False):
+        for m in self._datos.values():
+            if (m.hogar_id, m.usuario_id) == (hogar_id, usuario_id):
+                return copia(m)
+        raise MiembroNoEncontradoException()
+
     def admins(self, hogar_id):
         return sum(1 for m in self._datos.values() if m.hogar_id == hogar_id and m.rol == Rol.ADMIN)
```

Y el *contract test* lo prueba contra los dos, para que el *fake* no mienta:

```diff
diff --git a/backend/hogares/tests/infrastructure/database/repositories/test_command_repositories.py b/backend/hogares/tests/infrastructure/database/repositories/test_command_repositories.py
--- a/backend/hogares/tests/infrastructure/database/repositories/test_command_repositories.py
+++ b/backend/hogares/tests/infrastructure/database/repositories/test_command_repositories.py
@@ -77,4 +77,7 @@ def test_miembros(entorno):
     with pytest.raises(MiembroNoEncontradoException):
         entorno.miembros.obtener(otro.id, luis.id)
+    assert entorno.miembros.del_usuario(h.id, entorno.luis, bloquear=True).id == luis.id
+    with pytest.raises(MiembroNoEncontradoException):
+        entorno.miembros.del_usuario(otro.id, entorno.luis)
     luis.rol = Rol.LECTOR
     entorno.miembros.guardar(luis)
```

El *use case*, en su paquete, reutiliza **la regla** (`exigir_otro_admin`) y el evento (`MiembroExpulsadoEvent`: para el *outbox* y los WebSockets, salir y que te expulsen son lo mismo):

```python
# hogares/application/salir_del_hogar_use_case/dtos/salir_del_hogar_input_dto.py (módulo 88)
from dataclasses import dataclass

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class SalirDelHogarInputDTO:
    hogar_id: int
    actor: Actor  # quien sale: su propia membresía
```

```python
# hogares/application/salir_del_hogar_use_case/salir_del_hogar_use_case.py — irse de un hogar (ejercicio 1 del módulo 88)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from hogares.application.salir_del_hogar_use_case.dtos.salir_del_hogar_input_dto import SalirDelHogarInputDTO
from hogares.application.salir_del_hogar_use_case.i_salir_del_hogar_use_case import ISalirDelHogarUseCase
from hogares.domain.events.miembro_expulsado_event import MiembroExpulsadoEvent
from hogares.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from hogares.domain.services.administradores import exigir_otro_admin


class SalirDelHogarUseCase(ISalirDelHogarUseCase):
    """Irse de un hogar, con cualquier rol. La regla del último administrador es la misma que al expulsar: la decide
    el dominio (exigir_otro_admin), no quien llama. Se audita, como expulsar."""

    rol_minimo = Rol.LECTOR

    def __init__(
        self,
        *,
        miembros: IMembresiaCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.miembros, self.auditoria, self.eventos, self.uow = miembros, auditoria, eventos, uow

    def ejecutar(self, entrada: SalirDelHogarInputDTO) -> None:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            admins = self.miembros.admins(entrada.hogar_id)  # primero los administradores: el orden de bloqueo de todos
            membresia = self.miembros.del_usuario(entrada.hogar_id, entrada.actor.usuario_id, bloquear=True)
            exigir_otro_admin(membresia, admins)
            self.miembros.eliminar(membresia)
            self.auditoria.registrar(Accion.BORRAR, membresia, entrada.actor.usuario_id)
            self.eventos.publicar(MiembroExpulsadoEvent(entrada.hogar_id, membresia.usuario_id))
```

(la `auditoria` es del ejercicio 3). La *view*: una `@action` en `MiembrosViewSet`, con el rol mínimo **tomado del *use case*** (`roles_por_accion`), para que el 403 llegue antes de nada y no haya dos fuentes de verdad:

```diff
diff --git a/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py b/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
--- a/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
+++ b/backend/hogares/infrastructure/api/v1/views/miembros_viewset.py
@@ -17,4 +17,6 @@ from hogares.application.obtener_invitacion_use_case.dtos.obtener_invitacion_inp
 )
 from hogares.application.obtener_miembro_use_case.dtos.obtener_miembro_input_dto import ObtenerMiembroInputDTO
+from hogares.application.salir_del_hogar_use_case.dtos.salir_del_hogar_input_dto import SalirDelHogarInputDTO
+from hogares.application.salir_del_hogar_use_case.salir_del_hogar_use_case import SalirDelHogarUseCase
 from hogares.infrastructure import container
 from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
@@ -35,5 +37,5 @@ class MiembrosViewSet(
     viewsets.GenericViewSet,
 ):
-    """/hogares/{h}/miembros/: ver (todos), cambiar rol y expulsar (admin)."""
+    """/hogares/{h}/miembros/: ver (todos), cambiar rol y expulsar (admin), salir (cualquiera)."""
 
     serializer_class = MiembroSerializer
@@ -46,4 +48,5 @@ class MiembrosViewSet(
         "POST": MembresiaModel.Rol.ADMIN,
     }
+    roles_por_accion = {"salir": SalirDelHogarUseCase.rol_minimo}  # el del use case: 403 antes de nada
     pagination_class = None
 
@@ -90,2 +93,8 @@ class MiembrosViewSet(
         respuesta = InvitacionSerializer(invitacion_presenter.presentar(leida)).data
         return Response(respuesta, status=status.HTTP_201_CREATED)
+
+    @extend_schema(request=None, responses={204: None})
+    @action(detail=False, methods=["post"])
+    def salir(self, request, *args, **kwargs):
+        container.salir_del_hogar().ejecutar(SalirDelHogarInputDTO(self.hogar.pk, self.actor))
+        return Response(status=status.HTTP_204_NO_CONTENT)
```

Los tests, con *fakes* y por la API:

```python
# backend/hogares/tests/application/test_salir_del_hogar_use_case.py
"""SalirDelHogarUseCase con los fakes (ejercicio 1 del módulo 88)."""

import pytest

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from hogares.application.crear_hogar_use_case.dtos.crear_hogar_input_dto import CrearHogarInputDTO
from hogares.application.salir_del_hogar_use_case.dtos.salir_del_hogar_input_dto import SalirDelHogarInputDTO
from hogares.domain.events.miembro_expulsado_event import MiembroExpulsadoEvent
from hogares.domain.exceptions.ultimo_administrador_exception import UltimoAdministradorException
from hogares.tests.fakes.mundo import ANA, LUIS, admin


def test_salir_de_un_hogar(mundo):
    hogar = mundo.crear.ejecutar(CrearHogarInputDTO(ANA, "Casa"))
    mundo.miembro(hogar.id, LUIS, Rol.LECTOR)
    mundo.salir.ejecutar(SalirDelHogarInputDTO(hogar.id, Actor(LUIS, Rol.LECTOR)))  # un lector también puede irse
    assert [m.usuario_id for m in mundo.miembros.de(hogar.id)] == [ANA]
    assert mundo.eventos.de_tipo(MiembroExpulsadoEvent) == [MiembroExpulsadoEvent(hogar.id, LUIS)]
    with pytest.raises(UltimoAdministradorException):  # la misma regla que al expulsar
        mundo.salir.ejecutar(SalirDelHogarInputDTO(hogar.id, admin()))


def test_si_la_auditoria_falla_nadie_sale(mundo):
    hogar = mundo.crear.ejecutar(CrearHogarInputDTO(ANA, "Casa"))
    mundo.miembro(hogar.id, LUIS)
    mundo.auditoria.fallar = True
    with pytest.raises(RuntimeError):
        mundo.salir.ejecutar(SalirDelHogarInputDTO(hogar.id, Actor(LUIS, Rol.MIEMBRO)))
    assert len(mundo.miembros.de(hogar.id)) == 2  # rollback: la unidad de trabajo deshace el borrado
```

```python
# backend/hogares/tests/infrastructure/api/v1/test_reglas_api.py (extracto)
def test_salir_de_un_hogar(cliente, hogar_con_roles):  # ejercicio 1
    hogar, roles = hogar_con_roles
    assert cliente(roles["lector"]).post(f"{URL}{hogar.pk}/miembros/salir/").status_code == 204
    assert not Membresia.objects.filter(hogar=hogar, usuario=roles["lector"]).exists()
    r = cliente(roles["admin"]).post(f"{URL}{hogar.pk}/miembros/salir/")
    assert r.status_code == 409 and r.json()["type"] == "ultimo_administrador"
```

Es un *endpoint* nuevo: `schema.yml` y `esquema.ts` (los tipos del *frontend*) se regeneran en el mismo *commit*, como pide el CI del módulo 80.

### 2. Los procesos no se conocen

Un contrato `independence`: ninguno de los módulos de la lista importa a otro, ni a través de terceros.

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -189,4 +189,14 @@ source_modules = ["backoffice.domain", "backoffice.application"]
 forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios"]
 
+# ── Ejercicio 2 del módulo 88: los procesos no se conocen entre sí ──
+# Tickets, importaciones e informes trabajan sobre finanzas y hogares, y avisan por sus signals; ninguno importa a
+# otro (ni directa ni indirectamente). Si mañana importaciones necesita algo de tickets, es una decisión de diseño:
+# se cambia aquí, a la vista de todos.
+[[tool.importlinter.contracts]]
+id = "procesos-independientes"
+name = "Tickets, importaciones e informes no dependen unos de otros"
+type = "independence"
+modules = ["tickets", "importaciones", "informes"]
+
 # ── 4. Lo que una app ofrece a las demás ──
 # Su contenedor (use cases) con sus InputDTOs y su dominio; para leer, sus modelos (<app>/models.py) y sus query
```

La contraprueba: `from tickets.models import Ticket` en el publicador de importaciones.

```text
Contracts: 21 kept, 1 broken.


----------------
Broken contracts
----------------

Tickets, importaciones e informes no dependen unos de otros
-----------------------------------------------------------

importaciones is not allowed to import tickets:

- importaciones.infrastructure.messaging.publicador_eventos_django ->
tickets.models (l.88)
```

Fíjate en que `tickets.models` sí está permitido por los contratos `protected` (los modelos se ofrecen para leer). Lo que este contrato añade es una **decisión de diseño**: estos tres procesos no se conocen. Si algún día importaciones necesita algo de tickets, se cambia el contrato, a la vista de todos, en un *pull request*.

El contrato vale también para los tests. El que comprueba que borrar un hogar se lleva sus extractos **y** sus tickets (los dos con `cuenta` en `RESTRICT`) vivía en los tests de importaciones e importaba `tickets.models`: es una regla del hogar, así que pasa a `hogares/tests/infrastructure/api/v1/test_reglas_api.py`, que puede conocer a los dos.

```python
# backend/hogares/tests/infrastructure/api/v1/test_reglas_api.py (extracto)
def test_borrar_un_hogar_con_importaciones_y_tickets(cliente, hogar_con_roles):
    # Importacion.cuenta y Ticket.cuenta son RESTRICT: borrar el hogar entero sí puede (y no da un 500).
    # Aquí y no en los tests de importaciones o de tickets: esas apps no se conocen entre sí (import-linter)
    from importaciones.models import Importacion
    from tickets.models import Ticket

    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    Importacion.objects.create(
        hogar=hogar, cuenta=cuenta, archivo="importaciones/x.csv", nombre_original="x.csv", formato="csv"
    )
    Ticket.objects.create(
        hogar=hogar, cuenta=cuenta, archivo="tickets/x.jpg", nombre_original="x.jpg", tipo="image/jpeg"
    )
    assert cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/").status_code == 204
    assert not Importacion.objects.filter(hogar=hogar).exists() and not Ticket.objects.filter(hogar=hogar).exists()
```

### 3. Auditar los cambios de miembros

El BO aprende a auditarse (implementa `IAuditable`: `tipo` y `datos_auditables`, como los del 87):

```diff
diff --git a/backend/hogares/domain/bo/membresia.py b/backend/hogares/domain/bo/membresia.py
--- a/backend/hogares/domain/bo/membresia.py
+++ b/backend/hogares/domain/bo/membresia.py
@@ -1,10 +1,14 @@
 # hogares/domain/bo/membresia.py — quién pertenece a un hogar y con qué rol (módulos 36, 71 y 88)
 from dataclasses import dataclass
+from typing import ClassVar
 
+from core.domain.bo.i_auditable import IAuditable
 from core.domain.enums.rol import Rol
 
 
 @dataclass(eq=False)
-class Membresia:
+class Membresia(IAuditable):
+    tipo: ClassVar[str] = "hogares.membresia"  # para la auditoría (ejercicio 3 del módulo 88)
+
     hogar_id: int
     usuario_id: int
@@ -15,4 +19,10 @@ class Membresia:
         self.rol = Rol(self.rol)
 
+    def __str__(self) -> str:
+        return f"Usuario {self.usuario_id} en el hogar {self.hogar_id} ({self.rol})"
+
+    def datos_auditables(self) -> dict:
+        return {"usuario_id": self.usuario_id, "rol": str(self.rol)}
+
     @property
     def es_admin(self) -> bool:
```

Los *use cases* de miembros declaran la nueva dependencia (`auditoria: IAuditoria`) en su constructor y registran el cambio dentro de la transacción; crear, modificar y eliminar el hogar no cambian:

```diff
diff --git a/backend/hogares/application/cambiar_rol_use_case/cambiar_rol_use_case.py b/backend/hogares/application/cambiar_rol_use_case/cambiar_rol_use_case.py
--- a/backend/hogares/application/cambiar_rol_use_case/cambiar_rol_use_case.py
+++ b/backend/hogares/application/cambiar_rol_use_case/cambiar_rol_use_case.py
@@ -1,5 +1,9 @@
 # hogares/application/cambiar_rol_use_case/cambiar_rol_use_case.py (módulos 71 y 88)
+from dataclasses import replace
+
+from core.application.ports.i_auditoria import IAuditoria
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
+from core.domain.enums.accion import Accion
 from core.domain.enums.rol import Rol
 from hogares.application.cambiar_rol_use_case.dtos.cambiar_rol_input_dto import CambiarRolInputDTO
@@ -12,8 +16,17 @@ from hogares.domain.services.administradores import exigir_otro_admin
 
 class CambiarRolUseCase(ICambiarRolUseCase):
+    """Se audita: quién cambió el rol de quién (ejercicio 3 del módulo 88)."""
+
     rol_minimo = Rol.ADMIN
 
-    def __init__(self, *, miembros: IMembresiaCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
-        self.miembros, self.eventos, self.uow = miembros, eventos, uow
+    def __init__(
+        self,
+        *,
+        miembros: IMembresiaCommandRepository,
+        auditoria: IAuditoria,
+        eventos: IPublicadorEventos,
+        uow: IUnidadDeTrabajo,
+    ):
+        self.miembros, self.auditoria, self.eventos, self.uow = miembros, auditoria, eventos, uow
 
     def ejecutar(self, entrada: CambiarRolInputDTO) -> MembresiaOutputDTO:
@@ -23,9 +36,11 @@ class CambiarRolUseCase(ICambiarRolUseCase):
             # Quitarle el rol a alguien: primero los administradores, el orden de bloqueo de todos (sin deadlocks)
             admins = self.miembros.admins(entrada.hogar_id) if Rol(entrada.rol) != Rol.ADMIN else None
             membresia = self.miembros.obtener(entrada.hogar_id, entrada.membresia_id, bloquear=True)
             if admins is not None:
                 exigir_otro_admin(membresia, admins)
+            antes = replace(membresia)
             membresia.rol = Rol(entrada.rol)
             self.miembros.guardar(membresia)
+            self.auditoria.registrar(Accion.MODIFICAR, membresia, entrada.actor.usuario_id, antes=antes)
             self.eventos.publicar(RolCambiadoEvent(entrada.hogar_id, membresia.usuario_id, membresia.rol))
         return MembresiaOutputDTO.desde_bo(membresia)
diff --git a/backend/hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py b/backend/hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py
--- a/backend/hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py
+++ b/backend/hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py
@@ -1,5 +1,7 @@
 # hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py (módulos 71 y 88)
+from core.application.ports.i_auditoria import IAuditoria
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
+from core.domain.enums.accion import Accion
 from core.domain.enums.rol import Rol
 from hogares.application.expulsar_miembro_use_case.dtos.expulsar_miembro_input_dto import ExpulsarMiembroInputDTO
@@ -12,10 +14,18 @@ from hogares.domain.services.administradores import exigir_otro_admin
 class ExpulsarMiembroUseCase(IExpulsarMiembroUseCase):
     """Sacar a alguien del hogar. El último administrador no puede irse: el hogar se quedaría sin nadie que pudiera
-    gestionarlo (la misma regla que al cambiar de rol: exigir_otro_admin)."""
+    gestionarlo (la misma regla que al cambiar de rol: exigir_otro_admin). Se audita: quién sacó a quién (ejercicio 3
+    del módulo 88)."""
 
     rol_minimo = Rol.ADMIN
 
-    def __init__(self, *, miembros: IMembresiaCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
-        self.miembros, self.eventos, self.uow = miembros, eventos, uow
+    def __init__(
+        self,
+        *,
+        miembros: IMembresiaCommandRepository,
+        auditoria: IAuditoria,
+        eventos: IPublicadorEventos,
+        uow: IUnidadDeTrabajo,
+    ):
+        self.miembros, self.auditoria, self.eventos, self.uow = miembros, auditoria, eventos, uow
 
     def ejecutar(self, entrada: ExpulsarMiembroInputDTO) -> None:
@@ -25,3 +35,4 @@ class ExpulsarMiembroUseCase(IExpulsarMiembroUseCase):
             exigir_otro_admin(membresia, admins)
             self.miembros.eliminar(membresia)
+            self.auditoria.registrar(Accion.BORRAR, membresia, entrada.actor.usuario_id)
             self.eventos.publicar(MiembroExpulsadoEvent(entrada.hogar_id, membresia.usuario_id))
```

El contenedor les da `AuditoriaDjango` (las piezas comunes de los tres, en `_miembros()`), y el `Mundo` de los tests, la `AuditoriaFake`, que además participa en la unidad de trabajo:

```diff
diff --git a/backend/hogares/infrastructure/container.py b/backend/hogares/infrastructure/container.py
--- a/backend/hogares/infrastructure/container.py
+++ b/backend/hogares/infrastructure/container.py
@@ -1,4 +1,5 @@
 # hogares/infrastructure/container.py — composition root de los hogares (módulo 88)
 from core.infrastructure.clock.reloj_django import RelojDjango
+from core.infrastructure.database.auditoria_django import AuditoriaDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
 from eventos.infrastructure import container as eventos
@@ -27,4 +28,6 @@ from hogares.application.obtener_invitacion_use_case.obtener_invitacion_use_case
 from hogares.application.obtener_miembro_use_case.i_obtener_miembro_use_case import IObtenerMiembroUseCase
 from hogares.application.obtener_miembro_use_case.obtener_miembro_use_case import ObtenerMiembroUseCase
+from hogares.application.salir_del_hogar_use_case.i_salir_del_hogar_use_case import ISalirDelHogarUseCase
+from hogares.application.salir_del_hogar_use_case.salir_del_hogar_use_case import SalirDelHogarUseCase
 from hogares.infrastructure.database.repositories.hogar_command_repository_orm import HogarCommandRepositoryORM
 from hogares.infrastructure.database.repositories.hogar_query_service_orm import HogarQueryServiceORM
@@ -64,10 +67,19 @@ def eliminar_hogar() -> IEliminarHogarUseCase:
 
 # ── Los miembros ──
+def _miembros() -> dict:
+    """Los cambios de miembros se auditan: quién cambió el rol de quién, quién sacó a quién (ejercicio 3)."""
+    return {"miembros": MembresiaCommandRepositoryORM(), "auditoria": AuditoriaDjango(), **_transaccion_y_eventos()}
+
+
 def cambiar_rol() -> ICambiarRolUseCase:
-    return CambiarRolUseCase(miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos())
+    return CambiarRolUseCase(**_miembros())
 
 
 def expulsar_miembro() -> IExpulsarMiembroUseCase:
-    return ExpulsarMiembroUseCase(miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos())
+    return ExpulsarMiembroUseCase(**_miembros())
+
+
+def salir_del_hogar() -> ISalirDelHogarUseCase:
+    return SalirDelHogarUseCase(**_miembros())
 
 
diff --git a/backend/hogares/tests/fakes/mundo.py b/backend/hogares/tests/fakes/mundo.py
--- a/backend/hogares/tests/fakes/mundo.py
+++ b/backend/hogares/tests/fakes/mundo.py
@@ -7,4 +7,5 @@ from datetime import UTC, datetime
 from core.domain.enums.rol import Rol
 from core.domain.vo.actor import Actor
+from core.tests.fakes.auditoria_fake import AuditoriaFake
 from core.tests.fakes.publicador_eventos_fake import PublicadorEventosFake
 from core.tests.fakes.reloj_fake import RelojFake
@@ -17,4 +18,5 @@ from hogares.application.expulsar_miembro_use_case.expulsar_miembro_use_case imp
 from hogares.application.invitar_use_case.invitar_use_case import InvitarUseCase
 from hogares.application.modificar_hogar_use_case.modificar_hogar_use_case import ModificarHogarUseCase
+from hogares.application.salir_del_hogar_use_case.salir_del_hogar_use_case import SalirDelHogarUseCase
 from hogares.domain.bo.membresia import Membresia
 from hogares.tests.fakes.hogar_command_repository_fake import HogarCommandRepositoryFake
@@ -34,11 +36,13 @@ class Mundo:
         self.hogares, self.miembros = HogarCommandRepositoryFake(), MembresiaCommandRepositoryFake(emails)
         self.invitaciones, self.eventos = InvitacionCommandRepositoryFake(), PublicadorEventosFake()
-        self.uow = UnidadDeTrabajoFake(self.hogares, self.miembros, self.invitaciones, self.eventos)
+        self.auditoria = AuditoriaFake()
+        self.uow = UnidadDeTrabajoFake(self.hogares, self.miembros, self.invitaciones, self.eventos, self.auditoria)
         comun = {"miembros": self.miembros, "eventos": self.eventos, "uow": self.uow}
         self.crear = CrearHogarUseCase(hogares=self.hogares, **comun)
         self.modificar = ModificarHogarUseCase(hogares=self.hogares, **comun)
         self.eliminar = EliminarHogarUseCase(hogares=self.hogares, uow=self.uow)
-        self.cambiar_rol = CambiarRolUseCase(**comun)
-        self.expulsar = ExpulsarMiembroUseCase(**comun)
+        self.cambiar_rol = CambiarRolUseCase(auditoria=self.auditoria, **comun)
+        self.expulsar = ExpulsarMiembroUseCase(auditoria=self.auditoria, **comun)
+        self.salir = SalirDelHogarUseCase(auditoria=self.auditoria, **comun)
         invitaciones = {"invitaciones": self.invitaciones, "reloj": RelojFake(AHORA.date(), AHORA), **comun}
         self.invitar, self.aceptar = InvitarUseCase(**invitaciones), AceptarInvitacionUseCase(**invitaciones)
```

Las *views* no cambian: piden `container.expulsar_miembro()` igual que antes, y el contenedor monta lo que haga falta. Los tests:

```python
# backend/hogares/tests/application/test_expulsar_miembro_use_case.py (extracto)
# ── Ejercicio 3: los cambios de miembros se auditan ──
def test_cambiar_rol_y_expulsar_se_auditan(mundo):
    hogar = mundo.crear.ejecutar(CrearHogarInputDTO(ANA, "Casa"))
    luis = mundo.miembro(hogar.id, LUIS, Rol.MIEMBRO)
    mundo.cambiar_rol.ejecutar(CambiarRolInputDTO(hogar.id, admin(), luis.id, Rol.LECTOR))
    mundo.expulsar.ejecutar(ExpulsarMiembroInputDTO(hogar.id, admin(), luis.id))
    assert mundo.auditoria.registros == [
        (Accion.MODIFICAR, "hogares.membresia", luis.id, ANA, {"rol": ["miembro", "lector"]}),
        (Accion.BORRAR, "hogares.membresia", luis.id, ANA, {}),
    ]
```

```python
# backend/hogares/tests/infrastructure/api/v1/test_reglas_api.py (extracto)
def test_expulsar_queda_auditado(cliente, hogar_con_roles):  # ejercicio 3
    from core.models import RegistroAuditoria

    hogar, roles = hogar_con_roles
    lector = Membresia.objects.get(hogar=hogar, usuario=roles["lector"])
    assert cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/miembros/{lector.pk}/").status_code == 204
    r = RegistroAuditoria.objects.get(object_id=str(lector.pk), content_type__model="membresia")
    assert (r.accion, r.usuario_id) == ("borrar", roles["admin"].pk)
```

`test_si_la_auditoria_falla_nadie_sale` (en el archivo del ejercicio 1) es el ejercicio 3 del 87 en pequeño: la auditoría va **dentro** de la transacción del *use case*; si falla, la membresía no se borra.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>En un monolito modular, ¿cómo se comunican los módulos entre sí?</summary>

De tres formas, según lo que necesiten. Para **cambiar** algo de otro módulo, se le pide con su *use case* (su API interna, en mi caso el contenedor de la app), nunca escribiendo en sus tablas: así se aplican sus reglas, su auditoría y sus eventos. Para **leer**, sus *query services* o sus modelos (el lado de lectura se comparte). Para **avisar** de algo que ha pasado, eventos internos (*signals* de Django) que se envían al confirmar la transacción; quien avisa no sabe quién escucha. Y lo hago cumplir con import-linter: el núcleo de un módulo no puede importar a otro, y los *adapters* de cada módulo son privados.
</details>

<details>
<summary>¿Qué es una <i>anti-corruption layer</i> y por qué la usarías dentro de un mismo monolito?</summary>

Es un *adapter* que traduce entre dos modelos de dominio para que uno no contamine al otro. En mi proyecto, tickets necesita crear gastos en finanzas: el núcleo de tickets declara un *port* `IGastos` en sus propios términos (un total positivo, el comercio que leyó la IA) y un *adapter* lo implementa llamando al *use case* de finanzas (un importe negativo, el InputDTO de finanzas); sus errores, si el núcleo tuviera que decidir algo con ellos, también se traducirían ahí. Dentro de un monolito tiene sentido cuando los módulos evolucionan por separado: si finanzas cambia un InputDTO, se toca un archivo de tickets. Y facilita extraer un módulo a un servicio: el *adapter* pasaría a hacer una llamada HTTP y el núcleo no se enteraría.
</details>

<details>
<summary>¿Qué pasa si mueves una <i>task</i> de Celery a otro módulo?</summary>

Cambia su nombre, porque Celery la nombra por su módulo, y ese nombre viaja en cada mensaje. Los mensajes ya encolados no encontrarían la función en los *workers* nuevos, y los que encolara la web nueva no los entendería un *worker* viejo durante el despliegue. Además, si el enrutado a colas va por nombre (`CELERY_TASK_ROUTES` con comodines), la *task* puede acabar en otra cola. Se evita con `name=` explícito y un test que compruebe los nombres registrados. Con `django.tasks` es parecido pero sin `name=`: la cola guarda la ruta de la función; la conservo fijando `__module__` y reexportándola desde la ruta vieja.
</details>

<details>
<summary>Usas <i>signals</i> de Django. ¿No son un antipatrón?</summary>

Depende de para qué. Como forma oculta de ejecutar lógica de negocio al guardar un modelo, sí: el flujo no se lee en ningún sitio y se salta con un `update()`. En mi diseño las uso para dos cosas acotadas: avisos entre módulos que el *use case* publica explícitamente como eventos de dominio (y un publicador traduce a *signals* al confirmar), y efectos de la propia base de datos que no pasan por ningún *use case*, como los borrados en cascada, detectados con el argumento `origin` de `post_delete`. Para todo lo demás, los `post_save` solo **vigilan**: si algo escribe sin *use case*, fallan en desarrollo.
</details>

<details>
<summary>¿Cómo pruebas un módulo que depende de otro?</summary>

Con un *fake* del *port* que declara mi módulo, no del otro módulo entero: los tests de los *use cases* de tickets usan un `GastosFake` en memoria y corren sin base de datos. El riesgo es que el *fake* no se porte como el de verdad, así que tengo *contract tests*: los mismos tests contra el *fake* y contra el *adapter* real, que llama a los *use cases* de finanzas con PostgreSQL. Si el *fake* dice que descartar un gasto revisado funciona y el real dice que no, el test falla.
</details>

<details>
<summary>¿Cómo evitas que un borrado en cascada deje datos inconsistentes en otros sistemas?</summary>

Borrar un hogar borra en cascada sus movimientos en PostgreSQL, pero el servicio de estadísticas tiene su propia copia alimentada por Kafka. No ejecuto un *use case* por cada hijo (serían miles de entidades); dejo que la base de datos borre y un *receiver* de `post_delete` escribe un *tombstone* por cada movimiento en el *outbox*, en la misma transacción. El *receiver* distingue la cascada de un borrado normal con `origin`, el objeto con el que empezó el borrado: si es otro objeto, es una cascada; si es el propio movimiento o un `QuerySet` de movimientos, el *use case* ya lo publicó.
</details>

<details>
<summary>Has quitado los <i>receivers</i> que publicaban eventos. ¿Cómo sabes que nadie se salta los <i>use cases</i>?</summary>

Con dos defensas. Estática: import-linter impide que el núcleo importe Django y que una app importe los repositorios de otra. Dinámica: los *receivers* de `post_save`/`post_delete` siguen, pero en vez de publicar, vigilan; si una escritura no viene marcada por un repositorio, ni es una cascada, ni son datos de partida de un test, lanzan una excepción en desarrollo, tests y E2E, y registran un error en producción (tirar la petición sería peor que perder el evento, que se puede reparar con una instantánea). No cubre `update()` ni `bulk_create`, que no emiten *signals*: para eso está la revisión y que esas operaciones solo existan dentro de repositorios.
</details>

<details>
<summary>¿Aplicarías hexagonal a la gestión de usuarios y contraseñas?</summary>

Es un subdominio genérico: Django ya resuelve el *hash*, la política de contraseñas y los *tokens* de un solo uso, y reescribirlo sería arriesgado. Lo que sí hago es poner interfaces delante (`ICuentaCommandRepository`, `IPoliticaDeContrasenas`, `IEnlaces`, `ISesiones`) para que los *use cases* (registrar, recuperar, cambiar la contraseña) se lean de arriba abajo y se prueben sin base de datos, con *adapters* finísimos sobre Django y simplejwt. Hexagonal no significa reimplementar el *framework*; significa que tu lógica no dependa de él.
</details>

<details>
<summary>Refactorizar nueve apps a la vez es arriesgado. ¿Cómo lo hiciste?</summary>

Por pasos, con la suite completa en verde en cada uno, y en un orden concreto: primero lo que usan todos (el *shared kernel*, lo que finanzas ofrece a los demás), después la app que usan todas (hogares), después los clientes de finanzas (tickets e importaciones) y al final los consumidores y el *backoffice*. Mientras alguna app escribía con el ORM, unos *receivers* hacían de red; los quité al final y los convertí en una alarma. Fijé lo observable antes de empezar: el esquema OpenAPI tenía que salir byte a byte igual, `makemigrations --check` limpio, los nombres de las *tasks* comprobados por un test, y las respuestas de la API comparadas petición a petición con las de antes del refactor.
</details>
