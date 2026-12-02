# 122 · Microservicios (V): comandos por RabbitMQ entre servicios

> **Parte 9 · Microservicios.** Se lee después del 121. El §0 del 118 es el mapa de la Parte; este módulo desarrolla tres de sus apartados: la fila Django → maquetador → Django (el *command* punto a punto con su respuesta), "Un *broker* también necesita identidades" para RabbitMQ y "Celery entre servicios: no". Y deshace la confusión del "REST asíncrono": compara el *asynchronous request-reply* por HTTP (el 202 + `Location` del 78) con un comando por cola.
>
> **Objetivo:** que Django **encargue** el PDF del informe al maquetador por una cola y siga con lo suyo, y que el maquetador **conteste** cuando termine, sin perder ni duplicar nada aunque se caiga cualquiera de los dos a mitad. El encargo sale por el ***transactional outbox*** de los módulos 85 y 88c, generalizado con un destino por mensaje (Kafka para los eventos, RabbitMQ para los comandos), con ***publisher confirms*** y `mandatory`. El informe es el ***process manager***: `PENDIENTE → ENCARGADO → LISTO | FALLIDO`, con su ***saga timeout*** (un barrido de Beat que reenvía o da por fallido) y su ***compensating action***. La respuesta llega a una cola **duradera** de Django (`reply_to`, con el `correlation_id` del trabajo) y su ***inbox*** descarta las repetidas: entrega ***at-least-once*** con consumidores idempotentes en los dos lados. El PDF no viaja por la cola (***claim check***): el maquetador lo sube a una URL prefirmada del S3 de Django (una ***valet key***), solo si es de una lista permitida (contra SSRF, *server-side request forgery*). Con ***quorum queues***, *retries* con TTL (*time to live*) y *dead-letter exchange*, `delivery-limit`, DLQ (*dead letter queue*) con alerta y contratos en Protobuf, AsyncAPI y Pact de mensajes. Y RabbitMQ con identidad, también para Celery: **solo TLS 1.3** con el certificado `rabbitmq` de la CA del 120, **un usuario por proceso** con permisos `configure`/`write`/`read` mínimos, **un *vhost* para Celery y otro para los servicios**, `user_id` validado por el *broker*, la topología como código y tests de ataque contra un *broker* de verdad que el CI no deja saltarse.
>
> **El código de referencia** está en los *commits* `122` (`7ae9014`) y `122 ejercicios` (`30b9b39`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* se generan sobre ese repo, que también tiene las Partes 7 y 8 y los ejercicios de los módulos anteriores: si no hiciste alguno de esos ejercicios, alguna línea de contexto (`bloquear-imds.sh` y `cuotas.sh` en `desplegar-por-ssm.sh`, la pareja `-b` y `KAFKA_CONTRASENA_ANTERIOR` de la rotación del 121, `KAFKA_SASL_MECANISMO` de su ejercicio 1, `ORIGEN_SECRETO_ANTERIOR` en la plantilla de secretos) no estará en tu archivo. Lo que añades son las líneas con `+`.
>
> **Módulos que se aplican:** 26 (RabbitMQ: *exchanges*, *bindings*, *publisher confirms*, *acks*, *prefetch*, *retries* con *dead-letter exchange*), 71 (Celery en Gastos), 76 (las notificaciones), 78 (el informe, la coordinadora del día 1 y su reserva, y el 202 con `Location`), 84 (OpenTelemetry, métricas y alertas de Grafana), 85 y 88c (el *outbox*, su *relay* y el *port* `IMaquetador`), 86 (SOPS, SSM, el despliegue y el S3 de los archivos), 118 (el maquetador, su contrato Protobuf, `buf` y el *pool* de procesos), 119 (Pact y, en el ejercicio 1, la clave de `gastos-backend`), 120 (la CA interna, los secretos por servicio y la métrica de caducidad) y 121 (la misma idea para Kafka: identidad del *broker*, un `.env` por servicio y `KAFKA_EXIGIR=1`).
>
> **Documentación oficial:** [RabbitMQ: TLS](https://www.rabbitmq.com/docs/ssl) · [*Access control*](https://www.rabbitmq.com/docs/access-control) (*vhosts*, permisos y mecanismos) · [*Validated user ID*](https://www.rabbitmq.com/docs/validated-user-id) · [*Credentials and passwords*](https://www.rabbitmq.com/docs/passwords) · [*Definitions*](https://www.rabbitmq.com/docs/definitions) · [*Quorum queues*](https://www.rabbitmq.com/docs/quorum-queues) · [*Dead letter exchanges*](https://www.rabbitmq.com/docs/dlx) · [TTL](https://www.rabbitmq.com/docs/ttl) · [*Consumer acknowledgements and publisher confirms*](https://www.rabbitmq.com/docs/confirms) · [*Consumer prefetch*](https://www.rabbitmq.com/docs/consumer-prefetch) · [El tutorial de RPC](https://www.rabbitmq.com/tutorials/tutorial-six-python) · [kombu](https://docs.celeryq.dev/projects/kombu/en/stable/) · [aio-pika](https://docs.aio-pika.com/) · [AsyncAPI 3.0](https://www.asyncapi.com/docs/reference/specification/v3.0.0) · [Pact: *message pacts*](https://docs.pact.io/getting_started/how_pact_works) · *Enterprise Integration Patterns*: [*Command Message*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/CommandMessage.html), [*Correlation Identifier*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/CorrelationIdentifier.html), [*Return Address*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/ReturnAddress.html), [*Claim Check*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/StoreInLibrary.html), [*Process Manager*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/ProcessManager.html), [*Idempotent Receiver*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/IdempotentReceiver.html) y [*Dead Letter Channel*](https://www.enterpriseintegrationpatterns.com/patterns/messaging/DeadLetterChannel.html) · microservices.io: [*Transactional outbox*](https://microservices.io/patterns/data/transactional-outbox.html) y [*Saga*](https://microservices.io/patterns/data/saga.html) · Azure Architecture Center: [*Asynchronous Request-Reply*](https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply), [*Claim-Check*](https://learn.microsoft.com/en-us/azure/architecture/patterns/claim-check), [*Valet Key*](https://learn.microsoft.com/en-us/azure/architecture/patterns/valet-key) y [*Compensating Transaction*](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction) · [OWASP: prevenir SSRF](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos veinte minutos, más que en otros módulos, porque aquí se juntan casi todos los patrones de mensajería que salen en una entrevista: *command* frente a *event*, *queue* frente a *topic*, *at-least-once* y cómo se hace seguro, *outbox* e *inbox*, *saga* y compensación, DLQ, *claim check*, por qué no Celery entre servicios y cómo se autentica un *broker*. Todos con el mismo ejemplo de Gastos.

### El problema, con un ejemplo que ya conoces

El día 1 a las 7:00, la coordinadora del 78 encola un `generar_informe` por hogar. Desde el 118, cada una de esas tareas llama al maquetador por **gRPC** y **espera** su PDF. Para la vista previa, con una persona delante de la pantalla, es lo que toca. Para la ráfaga del día 1, en la que no espera nadie, esa espera no aporta nada y cuesta mucho:

- **Cada *worker* se queda bloqueado** mientras el maquetador maqueta. Con cien hogares, la cola `default` (importaciones, presupuestos) espera detrás.
- **Si el maquetador está caído o saturado**, las tareas fallan a la vez: el *circuit breaker* se abre, el *load shedding* responde `RESOURCE_EXHAUSTED` y Celery reintenta. La ráfaga se convierte en una ráfaga de reintentos. Es el ***temporal coupling*** del §0 del 118: Django solo termina si el otro está **en ese momento**.
- Lo que hace falta es otra cosa: **dejar el encargo y seguir**. El maquetador lo coge cuando puede, a su ritmo, y contesta cuando termina. Entre medias, nadie espera.

Eso es un ***command*** por una **cola punto a punto**: "maqueta el informe de octubre del hogar 7, y cuando esté, dímelo aquí". Y en cuanto el mensaje cruza entre servicios, aparecen las preguntas de siempre:

- **¿Y si Django guarda "encargado" y se cae antes de publicar?** O al revés: publica y la transacción se deshace. Es el ***dual write*** del 85.
- **¿Y si el maquetador contesta dos veces?** RabbitMQ entrega **al menos una vez**: si el maquetador cae entre contestar y confirmar (*ack*), el encargo vuelve y lo repite.
- **¿Y si nunca contesta?** El mensaje puede acabar en una DLQ, o el maquetador puede estar caído una hora. Alguien tiene que darse cuenta y decidir.
- **¿El PDF por la cola?** No: el mensaje lleva **dónde** está.
- **¿Quién puede encargar, y quién puede contestar?** Desde el 26, RabbitMQ es el *broker* de Celery, con un solo usuario para todo Django y AMQP (*Advanced Message Queuing Protocol*, el protocolo de RabbitMQ) sin cifrar en el 5672. El 121 dejó Kafka con identidad; RabbitMQ necesita lo mismo, ahora que tiene un segundo servicio: si no, cualquiera que llegue al *broker* podría encargar trabajos, contestar como el maquetador o meter tareas en las colas de Celery.

Cada pieza de este módulo responde a una de esas preguntas:

- **¿Por qué una cola y no gRPC, REST o Kafka?** Porque es un *command* para **un** servicio, sin nadie esperando: lo que mejor lo lleva es una cola punto a punto (§0, las dos comparaciones).
- **¿Cómo sale el encargo si y solo si se guarda?** Con el ***transactional outbox*** de Django, que ahora tiene dos destinos: Kafka para los eventos, RabbitMQ para los comandos (§5).
- **¿Cómo se sabe en qué punto va cada informe, y qué pasa si se para?** El informe es el ***process manager***, con sus estados, su ***saga timeout*** y su compensación (§6).
- **¿Cómo vuelve la respuesta, y qué pasa si vuelve dos veces?** A una cola **duradera** de Django (`reply_to`), con el `correlation_id` del trabajo; el ***inbox*** se queda con la primera (§6).
- **¿Dónde va el PDF?** A una URL prefirmada del S3 de Django: ***claim check*** con una ***valet key*** (§6, §8).
- **¿Qué hace el maquetador con lo que no puede procesar?** *Retries* con espera, un límite de entregas y una DLQ con alerta (§8).
- **¿Quién puede hacer qué en el *broker*?** **Un usuario por proceso**, permisos mínimos, un *vhost* para Celery y otro para los servicios, solo TLS y `user_id` validado (§2, §3).
- **¿Cómo se sabe que los dos lados siguen hablando el mismo idioma?** Protobuf, AsyncAPI y Pact de mensajes (§7, §9).

### *Command* o *event*: lo que se pide y lo que pasó

Los dos son mensajes asíncronos, pero dicen cosas distintas, y eso decide casi todo lo demás:

| | ***Command*** | ***Event*** |
|---|---|---|
| Qué dice | "**Haz** esto" | "Esto **ha pasado**" |
| Para quién | **Un** destinatario, que quien lo manda conoce | Quien quiera escucharlo: cero, uno o muchos, que quien lo publica no conoce |
| Tiempo verbal | Imperativo: `MaquetarInformeEncargo` | Pasado: `movimiento.creado` |
| ¿Se espera respuesta? | Normalmente sí (hecho, o no se pudo) | No |
| ¿Puede rechazarse? | Sí: el destinatario puede decir que no | No: ya ocurrió |
| Quién decide el contrato | El que lo **atiende** (es su API) | El que lo **publica** |
| *Broker* natural | Cola punto a punto (RabbitMQ, SQS) | *Log* / *pub/sub* (Kafka) |
| En Gastos | El encargo del informe al maquetador (este módulo) | Los eventos de Django para estadísticas (85) |

El 26 usó RabbitMQ para *events* entre servicios (`prestamo.creado`, con un *exchange* `topic`), y vale: RabbitMQ sabe hacer *pub/sub*. Pero en Gastos los eventos ya van por Kafka (85), porque allí se quedan y se pueden releer. Lo que RabbitMQ hace mejor que nadie es **repartir trabajo y confirmarlo mensaje a mensaje**. Por eso, aquí, comandos.

### Cola punto a punto, gRPC o Kafka: por qué la cola

| | **gRPC / REST síncrono** (118, 119) | **Cola punto a punto** (RabbitMQ, este módulo) | ***Topic* de Kafka** (85, 121) |
|---|---|---|---|
| Quién espera | El que llama, con su *deadline* | Nadie: el encargo espera en la cola | Nadie |
| Si el maquetador está caído | Falla ahora, o reintenta | El encargo espera; nadie se entera | El mensaje espera |
| La ráfaga del día 1 | La sufre el servidor (o la rechaza) | La absorbe la cola; `prefetch` dice cuánto se trabaja a la vez | La absorbe el *log* |
| Varios *workers* | Un balanceador delante | ***Competing consumers***: cada mensaje, a **uno**, sin más | Como mucho, uno por **partición** |
| *Ack* | — | **Por mensaje**: confirmado, se borra; si no, vuelve | Por ***offset***: confirmar el 7 confirma del 1 al 6 |
| Un mensaje que tarda o falla | — | Solo ese espera o vuelve; los demás siguen | Bloquea su partición (***head-of-line blocking***) |
| Reintentar dentro de un rato | Lo hace el cliente | TTL + *dead-letter exchange*: colas de espera (26) | A mano (otro *topic*, otro consumidor) |
| Mensajes que nunca salen | — | `delivery-limit` y DLQ en la configuración de la cola | A mano (la DLQ de estadísticas, 85) |
| Caducidad por mensaje | El *deadline* | `expiration` | No |
| Respuesta | En la misma llamada | `reply_to` + `correlation_id`, que AMQP trae de fábrica | A mano (otro *topic*) |
| Después de procesarlo | — | **Desaparece** | Se queda (retención): los datos del informe de cada hogar, en un *log* |
| **Cuándo** | Alguien espera el resultado **ahora** (la vista previa) | **Encargar trabajo** a un servicio, que contesta | **Contar lo que pasó** a quien quiera, ahora o dentro de un mes |

La última fila es la respuesta de entrevista a "*queue vs topic*" o "*RabbitMQ vs Kafka*": no compiten, hacen trabajos distintos. Kafka puede repartir trabajo, pero su modelo (un *log* con *offsets* por partición) está pensado para que **varios** lean **los mismos hechos**; RabbitMQ, para que **uno** haga **cada** trabajo y lo confirme.

### *Asynchronous request-reply*: por HTTP o por una cola

No existe un "REST asíncrono" (§0 del 118): existe el patrón ***asynchronous request-reply***, que se puede montar sobre HTTP o sobre una cola. Gastos ya lo usa por HTTP con el navegador: pedir un informe (78) responde `202 Accepted` con `Location` (dónde estará) y `Retry-After`, y Angular no sondea, porque le avisa el WebSocket (76). Entre Django y el maquetador se podría hacer igual: `POST /v1/trabajos` → 202, y Django sondea con `GET` o el maquetador le llama al terminar (un ***callback***).

![Las dos formas del asynchronous request-reply: arriba, por HTTP, el cliente hace POST y recibe 202 con Location y Retry-After, sondea con GET hasta que el recurso existe (o recibe un callback firmado) y el servidor guarda el estado del trabajo; abajo, por cola, Django publica el encargo con correlation_id y reply_to y sigue, el maquetador lo consume cuando puede, sube el PDF y contesta a la cola duradera de Django, que lo procesa cuando llega; el estado lo guarda quien encarga](img/122-request-reply.svg)

| | **202 + `Location` + sondeo (o *callback*)** | **Comando por cola con `reply_to` + `correlation_id`** |
|---|---|---|
| Quién espera | El cliente pregunta cada `Retry-After` (sondeo), o expone un *endpoint* para el *callback*, con su autenticación y su lista de URL permitidas | Nadie pregunta: la respuesta llega a una cola duradera de quien encargó |
| Si el servidor está caído | El `POST` falla: el cliente reintenta, con `Idempotency-Key` para no encargarlo dos veces | El encargo espera en la cola (y antes, en el *outbox*): quien encarga ni se entera |
| Picos | El servidor acepta todo lo que llega, o devuelve 429/503 | La cola absorbe la ráfaga; `prefetch` decide cuánto se trabaja a la vez |
| Dónde vive el estado del trabajo | En el **servidor**: una base de datos para responder al `GET` | En **quien encarga** (aquí, el informe): el maquetador no necesita base de datos |
| *Retries* y mensajes venenosos | Del cliente; el servidor decide qué es 4xx y qué 5xx | Del *broker*: TTL + DLX (*dead-letter exchange*) con esperas, `delivery-limit` y DLQ |
| Identidad | Un *token* por petición (OAuth, 119) | El usuario del *broker* por servicio y `user_id` validado |
| **Cuándo** | Clientes que no comparten *broker* contigo: el navegador, otra empresa, una API pública (así funcionan muchas APIs de exportación o de vídeo) | Servicios propios, con un *broker* común, y trabajo por lotes |

Lo que comparten las dos: **un identificador del trabajo que sobrevive a los reintentos** (`trabajo_id`, el papel de un `Idempotency-Key`), entrega al menos una vez con idempotencia, y que **el resultado grande no va en la respuesta** (en el 202, el `Location`; en la cola, la clave del PDF). En Gastos, el navegador se queda con el 202 (no tiene *broker*) y el maquetador, con la cola.

Un error frecuente: el **RPC del tutorial de RabbitMQ**, en el que el cliente crea una cola temporal exclusiva, publica y **se queda bloqueado** esperando la respuesta en ella. Es la familia síncrona con más piezas: si el cliente muere, la respuesta se pierde con su cola. Aquí el `reply_to` es una cola **duradera** de Django, y la procesa quien esté libre, cuando llegue.

### Celery dentro de Django; entre servicios, mensajes con contrato

Celery ya usa RabbitMQ, así que la tentación es encargar el PDF con `app.send_task("maquetador.tasks.maquetar", args=[…])` y un Celery en el maquetador. El §0 del 118 dijo que no; esto es el porqué, en detalle:

| | **Tarea de Celery** | **Mensaje con contrato** (este módulo) |
|---|---|---|
| Qué dice el mensaje | El **nombre de una función** del otro (`maquetador.tasks.maquetar`), sus `args` y `kwargs` y las cabeceras del protocolo de Celery (`task`, `id`, `argsrepr`…) | Un `type` del contrato (`gastos.maquetador.v1.MaquetarInformeEncargo`) y un cuerpo con esquema |
| Quién puede consumirlo | Python, con Celery, con una versión de protocolo compatible y esa función **importable** | Cualquiera que lea JSON: Python, Go, Java… |
| Cambiar algo | Renombrar la función o un argumento rompe al otro sin aviso | Las reglas del `.proto` (números de campo) y `buf breaking` en el CI; versión en una cabecera |
| *Retries*, *acks*, resultados | Los decide la configuración de Celery de **cada** lado; el resultado, en un *result backend* (otra base de datos compartida) | Los decide el contrato del canal (AsyncAPI) y la topología; la respuesta, otro mensaje con contrato |
| Lo que se comparte | **Código** | Un **formato** |

Celery sigue donde es perfecto: **dentro** de Django (la web y sus *workers*: mismo código, mismo despliegue). Pero en su **propio *vhost***, el `/`, como se verá enseguida.

### RabbitMQ: lo del 26 y tres piezas más

El 26 enseñó tres: ***exchange***, **cola** y ***binding***. Un productor **nunca** publica en una cola, sino en un *exchange*, que copia el mensaje a las colas según sus *bindings* (`direct`: la *routing key* igual a la del *binding*; `fanout`: a todas; `topic`: la que encaje con su patrón). Para separar a unos usuarios de otros hacen falta tres más:

- Un ***vhost*** (*virtual host*) es un **espacio de nombres** aislado dentro del *broker*: sus propios *exchanges*, colas y permisos. Un usuario puede entrar en un *vhost* solo si tiene una entrada de permisos en él.
- Los **permisos** son tres expresiones regulares por usuario y *vhost*, sobre los **nombres** de *exchanges* y colas: `configure` (declarar y borrar), `write` (publicar en un *exchange*, enlazar una cola) y `read` (consumir de una cola, vaciarla).
- 🔎 **El *exchange* por defecto** (`""`, que en los permisos se llama `amq.default`) lleva cada mensaje a la cola **que se llama como su *routing key***. Quien tenga `write` en `amq.default` puede escribir en **cualquier** cola del *vhost*. Y **Celery publica siempre ahí**, con la cola como *routing key* (comprobado: sin ese permiso, `ACCESS_REFUSED` al encolar). Por eso Celery vive en su *vhost*, `/`, donde no hay nada más que sus colas; los servicios, en `/servicios`, donde nadie tiene `write` en `amq.default`.

![La topología de RabbitMQ en Gastos: el vhost / de Celery, con sus colas (default, ocr, asistente y las de control) y el usuario gastos-celery, que escribe en amq.default; y el vhost /servicios, con el exchange y la quorum queue maquetador.encargos (política: DLX y delivery-limit 5), su DLX fanout y su DLQ, el exchange maquetador.reintentos con tres colas de espera (5 s, 30 s y 5 min) que vuelven a la cola de trabajo al caducar, y el exchange y la cola gastos.informes.respuestas con su DLX y su DLQ; las flechas de permisos: gastos-comandos solo escribe encargos, maquetador lee encargos (y mide su DLQ) y escribe respuestas y reintentos, gastos-respuestas lee respuestas (y mide su DLQ); nadie tiene configure; monitor, solo en desarrollo, ve sin leer](img/122-topologia.svg)

### Un *broker* con identidad: TLS, un usuario por proceso, permisos mínimos y `user_id`

La regla de la Parte 9 es la del 121: **todo con autenticación; nada se fía solo de la red**. En RabbitMQ se traduce así:

- **Solo TLS 1.3**, en el 5671, con un certificado `rabbitmq` de la CA interna del 120 (solo de servidor). `listeners.tcp = none`: **el 5672 no existe**, tampoco en desarrollo. El cliente comprueba la CA (solo la nuestra) y el nombre.
- **SASL PLAIN dentro del TLS.** RabbitMQ no tiene SCRAM (121): con PLAIN, el *broker* **recibe** la contraseña (cifrada por TLS) y guarda un *hash*. 🔎 Ese *hash* (`rabbit_password_hashing_sha256`) es **una sola pasada** de SHA-256 con 4 bytes de sal, sin el estiramiento de PBKDF2 que usa SCRAM: barato de probar si se filtra. Por eso las contraseñas son aleatorias de 32 caracteres (unos 190 bits: nadie las adivina, por rápido que sea el *hash*) y el archivo de definiciones vive en un directorio 0700.
- **Un usuario por proceso, con lo mínimo.** El 121 hizo "un usuario por servicio lógico"; aquí Django tiene **tres** usuarios, porque sus procesos hacen cosas muy distintas con el *broker*:

| Usuario | Quién lo usa | *vhost* | `configure` | `write` | `read` |
|---|---|---|---|---|---|
| `gastos-celery` | Todos los procesos de Django (la web y Beat encolan; los *workers* consumen) | `/` | Sus colas | Sus colas y `amq.default` | Sus colas |
| `gastos-comandos` | El *relay* del *outbox* | `/servicios` | `^$` | `maquetador.encargos` | `^$` |
| `gastos-respuestas` | `escuchar_respuestas_maquetador` | `/servicios` | `^$` | `^$` | `gastos.informes.respuestas` y su DLQ |
| `maquetador` | `python -m maquetador.cola` | `/servicios` | `^$` | `gastos.informes.respuestas` y `maquetador.reintentos` | `maquetador.encargos` y su DLQ |
| `monitor` (solo en desarrollo) | El panel, por HTTPS | los dos | `^$` | `^$` | `^$` |

- **`configure ^$` para todos los servicios**: nadie declara ni borra nada. La topología (*vhosts*, colas, *exchanges*, *bindings*, políticas y usuarios) es **infraestructura como código**, en `infra/rabbitmq/definitions.json`, y el *broker* la carga al arrancar. Los clientes solo hacen **declaraciones pasivas** (comprobar que existe), que necesitan algún permiso sobre ese nombre: por eso la DLQ está en el `read` de quien la mide.
- **`user_id` validado.** Quien publica pone la propiedad `user_id`, y RabbitMQ **comprueba** que es el usuario de la conexión; si no, cierra el canal con `406 PRECONDITION_FAILED` (solo un usuario con la etiqueta `impersonator`, que nadie tiene, podría saltárselo). El consumidor lee `user_id` y sabe **quién** publicó sin criptografía propia: el maquetador solo atiende encargos de `gastos-comandos`, y Django solo acepta respuestas de `maquetador`.
- **Y lo que sobra, fuera**: sin `guest` (con definiciones, el *broker* no lo crea), sin el *plugin* de Prometheus (🔎 las imágenes oficiales lo traen activado, en el 15692 y **sin autenticación**), sin panel en producción, la distribución de Erlang (la que usa `rabbitmqctl`) solo en 127.0.0.1 del contenedor, y mensajes de 1 MiB como mucho.

**¿Basta con confiar en el *broker*?** Para mensajes que se producen y se consumen **en el mismo *broker*, en minutos**, sí: el *broker* autentica a cada uno, autoriza cada publicación y valida `user_id`. Firmar cada mensaje (un JWS, *JSON Web Signature*, con la clave del servicio) añade lo que el *broker* no da:

| | **Confiar en el *broker* autenticado** (Gastos) | **Firmar cada mensaje** (JWS, el ejercicio 1) |
|---|---|---|
| Quién publicó | `user_id`, validado por RabbitMQ al publicar | La firma, con la clave del emisor y su JWKS |
| ¿Vale fuera del *broker*? | No: solo dice algo mientras el mensaje está en **este** *broker* | Sí: guardado, reenviado a otro *broker*, reprocesado meses después |
| ¿Quien administra el *broker* puede fabricar un mensaje? | Sí | No (no tiene la clave privada) |
| No repudio | No | Sí |
| Coste | Nada más | Una clave por emisor, su JWKS en cada consumidor, rotación y mensajes más grandes |
| **Cuándo** | *Broker* propio, servicios propios, mensajes de vida corta | Mensajes que cruzan una frontera de confianza (otra organización, un *broker* compartido), que se archivan y se reprocesan, o que una auditoría pide firmados |

### Comando y respuesta: `correlation_id` y un `reply_to` duradero

AMQP trae de fábrica las propiedades que un comando necesita, y cada una tiene un nombre de patrón (*Enterprise Integration Patterns*):

| Propiedad | En el encargo | Para qué |
|---|---|---|
| `type` | `gastos.maquetador.v1.MaquetarInformeEncargo` | Qué mensaje es, según el contrato. Uno que no se conoce, a la DLQ |
| `correlation_id` | El `trabajo_id` (un UUID que Django guarda en el informe) | ***Correlation Identifier***: la respuesta lleva el mismo, y así se sabe de qué trabajo es. El mismo en cada reenvío |
| `message_id` | `<trabajo_id>.<intento>` | Cada envío es un mensaje distinto del mismo trabajo |
| `reply_to` | `gastos.informes.respuestas` | ***Return Address***: dónde contestar. El maquetador solo contesta a las colas de su lista (`responder_a`): un mensaje no decide adónde escribe él |
| `user_id` | `gastos-comandos` | Quién lo publicó, validado por el *broker* |
| `expiration` | El *timeout* del encargo, en milisegundos | Si nadie lo coge a tiempo, el *broker* lo aparta a la DLQ (la cola tiene *dead-letter exchange*; sin él, lo borraría): Django ya lo habrá reenviado |
| `delivery_mode` | 2 (persistente) | Sobrevive a un reinicio del *broker* (en una cola duradera) |
| Cabeceras | `x-version-esquema`, `x-caduca`, `x-intento`, `traceparent` | La versión del cuerpo; la caducidad exacta (🔎 `expiration` se borra cuando un mensaje pasa por una cola de espera); el intento; la traza (84) |

### El flujo completo

![El flujo del encargo: 1, EncargarInformeUseCase guarda el informe PENDIENTE y el encargo en el outbox en la misma transacción; 2, el relay, con gastos-comandos, lo publica con publisher confirms y mandatory en maquetador.encargos, y el informe pasa a ENCARGADO; 3, el maquetador, con su usuario, lo consume (prefetch), comprueba emisor, tipo, versión, caducidad y reply_to, y maqueta en su pool de procesos; 4, sube el PDF con un PUT a la URL prefirmada del S3 de Django, solo si está en MAQUETADOR_ENTREGAS; 5, contesta InformeMaquetado con clave, tamaño y SHA-256 al reply_to, con confirms, y después hace el ack; 6, escuchar_respuestas_maquetador, con gastos-respuestas, la lee; 7, el inbox (RecibirMaquetacionUseCase) comprueba que es del trabajo en curso y lo que hay en S3, y deja el informe LISTO; una respuesta repetida se descarta; 8, Beat barre los encargos sin respuesta tras el timeout](img/122-flujo.svg)

1. **Encargar.** `EncargarInformeUseCase` reúne los datos del mes y, **en la misma transacción**, deja el informe en `PENDIENTE` y escribe el encargo en el *outbox* (con destino `rabbitmq`). No habla con el *broker*.
2. **Publicar.** El *relay* (`publicar_eventos`, el de siempre) lo publica con su usuario, `gastos-comandos`, con ***publisher confirms*** (espera a que el *broker* diga "lo tengo") y `mandatory` (si no llega a ninguna cola, es un error, no un silencio). Solo entonces lo marca como publicado y el informe pasa a `ENCARGADO`.
3. **Atender.** El maquetador (`python -m maquetador.cola`, otro proceso del mismo servicio) lo recibe, comprueba quién lo manda, el tipo, la versión, la caducidad y el `reply_to`, y maqueta con el mismo *use case* y el mismo *pool* de procesos que gRPC.
4. **Dejar el PDF.** Lo sube con un `PUT` a la **URL prefirmada** que trae el encargo, si es de la lista permitida.
5. **Contestar y confirmar, en ese orden.** Publica `InformeMaquetado` (clave, tamaño y SHA-256) en el `reply_to`, con *confirms*, y **después** hace el *ack* del encargo.
6. **Recibir.** `escuchar_respuestas_maquetador` (con `gastos-respuestas`) lee la respuesta.
7. **El *inbox*.** `RecibirMaquetacionUseCase` comprueba que es la respuesta del trabajo **en curso** y que en S3 hay de verdad un PDF con ese tamaño y ese SHA-256, y deja el informe `LISTO`. Una respuesta repetida o tardía se descarta sin tocar nada, y también una cuyo PDF ya ha sustituido otra subida del mismo trabajo (vale la de esa subida).
8. **El *timeout*.** Cada 5 minutos, Beat barre los encargos que llevan demasiado sin respuesta: los reenvía, o los da por fallidos y compensa.

Una analogía: es **una imprenta con un buzón**. Dejas el pedido en el buzón de la imprenta (la cola), con tu número de pedido (el `correlation_id`) y la dirección de tu taquilla (el `reply_to`), y te vas. La imprenta no te devuelve el libro por el buzón: lo deja en tu trastero, con la llave que le diste para esa estantería (la URL prefirmada), y te escribe "está en la estantería 3, pesa 1,2 kg" (la respuesta). Si te llega la misma carta dos veces, ya sabes que ese pedido está recogido. Y si en dos semanas no ha llegado nada, llamas, o anulas el pedido.

### El *outbox* de comandos, y por qué el maquetador no lo necesita

El 85 resolvió el *dual write* de los eventos con el *outbox*: el mensaje se escribe en una tabla **en la misma transacción** que el cambio, y un proceso aparte (el *relay*) lo publica. Un comando tiene el mismo problema: si Django guarda `PENDIENTE` y no publica, el informe se queda esperando una respuesta que no llegará; si publica y la transacción se deshace, el maquetador trabaja para nadie.

- **El mismo *outbox* con dos destinos.** Cada fila lleva `destino` (`kafka` o `rabbitmq`) y, para un comando, sus propiedades de AMQP. El *relay* publica **cada destino por separado**, con su lote y su espera creciente: si RabbitMQ está caído, los eventos siguen saliendo hacia Kafka, y al revés. Es el mismo *use case* con otro *adapter* del *port* `IBroker` (`BrokerKafka`, `BrokerRabbitMQ`).
- **Un comando se marca publicado solo con el *confirm*** del *broker* (en una *quorum queue*, cuando está replicado y en disco). Sin *confirms*, `publish()` vuelve sin saber si llegó.

El maquetador también publica (la respuesta), y **no** necesita *outbox*. La pregunta es siempre la misma: **¿hay dos cosas que tienen que pasar a la vez?**

| | **Django** | **Maquetador** |
|---|---|---|
| Qué cambia en su lado | El estado del informe (en PostgreSQL) | Nada propio: no tiene base de datos |
| Qué publica | El encargo | La respuesta |
| Si cae entre las dos | Un `PENDIENTE` sin encargo, o un encargo sin `PENDIENTE` | El encargo no tiene *ack*: RabbitMQ lo vuelve a entregar y se repite **entero** (maquetar, subir a la **misma** clave y contestar) |
| ¿*Outbox*? | **Sí** | **No**: repetirlo todo da lo mismo, y Django descarta la segunda respuesta |

La regla que lo hace posible: **contestar y después confirmar**. Al revés (confirmar el encargo y después contestar), una caída entre los dos dejaría un encargo atendido y sin respuesta.

### *At-least-once*: de dónde salen los duplicados y quién los para

Ningún *broker* da "exactamente una vez" entre servicios. Lo que se puede tener es ***at-least-once*** (un mensaje puede llegar dos veces, nunca cero) **más** consumidores idempotentes. En este flujo, los duplicados salen de cuatro sitios:

| Dónde | Qué pasa | Quién lo para |
|---|---|---|
| El *relay* cae entre el *confirm* y marcar la fila | El encargo sale otra vez (el mismo `message_id`) | El maquetador lo repite (misma clave); Django se queda con una respuesta y descarta la otra |
| El maquetador cae entre contestar y el *ack* | El encargo vuelve; dos respuestas del mismo trabajo | El *inbox* de Django |
| El barrido reenvía y la primera respuesta llega tarde | Dos respuestas del mismo trabajo, de intentos distintos | El *inbox*: vale la primera que llegue **y cuadre con lo que hay en S3**; la otra, descartada |
| `escuchar_respuestas_maquetador` cae antes del *ack* | La misma respuesta otra vez | El *inbox* |

**El *inbox*** (*idempotent receiver*) es lo que recuerda qué se ha procesado. La forma de libro es una tabla con el `message_id` de cada mensaje procesado, en la misma transacción que su efecto. Aquí no hace falta: **la máquina de estados del informe ya lo dice**. Solo vale una respuesta del trabajo **en curso** (`PENDIENTE` o `ENCARGADO`, con ese `trabajo_id`); con el informe ya `LISTO` o `FALLIDO`, o con otro trabajo, se descarta. Y se comprueba dos veces: fuera de la transacción (para no bloquear el hogar mientras se lee el PDF) y otra dentro, con el hogar bloqueado (por si otra réplica del consumidor procesó la copia a la vez).

| | **Tabla de mensajes procesados** | **El estado del agregado** (Gastos) |
|---|---|---|
| Qué guarda | Cada `message_id` visto | Nada más: el estado y el `trabajo_id` del informe |
| Duplicado exacto | Se descarta | Se descarta (el informe ya no está en curso) |
| Dos mensajes distintos del mismo trabajo (dos intentos) | Los dos se procesarían: hace falta más lógica | Vale el primero que cuadre con S3; el otro se descarta |
| Cuándo | El efecto no tiene un estado que lo diga (un email, un cobro) | Cada mensaje cambia el estado de **un** objeto |

🔎 **El maquetador es idempotente por la clave, no por los bytes.** Los PDF de WeasyPrint no salen byte a byte iguales dos veces (cambian entre procesos con los mismos datos y la misma hora). Repetir un trabajo sube **a la misma clave**, y S3 sustituye el objeto entero de golpe: el resultado es el mismo, aunque el SHA-256 cambie. Django comprueba el de la respuesta que acepta; si el objeto ya es el de una subida posterior (un reenvío, o el maquetador que repitió el encargo), esa respuesta se descarta y vale la siguiente, la de esa subida. Si no llegara, el barrido reenvía o da por fallido.

### El informe como *process manager*: estados, *timeout* y compensación

Un ***process manager*** es un objeto con estado que coordina un proceso de varios pasos: sabe en qué paso va, qué mensaje espera y qué hacer si no llega. Aquí es el propio informe:

![La máquina de estados del informe: encargar crea un trabajo nuevo en PENDIENTE (el encargo en el outbox); el confirm del broker lo pasa a ENCARGADO; una respuesta buena y comprobada, a LISTO; una respuesta del trabajo en curso que falla y se puede reintentar, o el barrido tras el timeout con intentos, lo devuelven a PENDIENTE con otro intento del mismo trabajo; sin intentos o con un fallo que no se puede reintentar, FALLIDO, con su compensación: borrar lo subido, liberar la reserva de la coordinadora y avisar; una respuesta repetida, tardía o de otro trabajo se descarta; regenerar un informe LISTO o FALLIDO empieza otro trabajo, y mientras tanto el PDF anterior sigue descargándose](img/122-estados.svg)

- **`PENDIENTE`**: guardado, con el encargo en el *outbox*. Si se queda aquí, el problema es el *relay* o RabbitMQ.
- **`ENCARGADO`**: el *broker* tiene el encargo. Si se queda aquí, el problema es el maquetador o el consumidor de respuestas.
- **`LISTO`**: el PDF nuevo, comprobado. **`FALLIDO`**: no va a salir.
- **El *saga timeout***: un encargo sin respuesta (el maquetador caído más de 10 minutos, el mensaje en una DLQ sin que pudiera contestar) se quedaría en curso para siempre. Beat lo barre: si quedan intentos, lo **reenvía** (el mismo trabajo, otro mensaje, una URL de subida nueva); si no, lo da por **fallido**.
- **La compensación** de `FALLIDO`: lo que el maquetador hubiera subido para ese trabajo se **borra**, la reserva de la coordinadora del día 1 se **libera** (para que la siguiente pasada pueda volver a encargarlo) y se **avisa** a quien lo pidió (o a los miembros, si era el del día 1) con una notificación nueva, `informe_fallido`.
- **Mientras se regenera, nada se rompe**: el PDF anterior sigue descargándose, y uno que nunca ha tenido PDF no aparece en la lista. La API del 78 no cambia.

**¿Es una *saga*?** Una ***saga*** es una operación de negocio que escribe en varios servicios sin una transacción distribuida: cada paso tiene una ***compensating action*** que lo deshace si un paso posterior falla. Hay dos estilos:

| | ***Choreography*** | ***Orchestration*** |
|---|---|---|
| Quién decide el siguiente paso | Cada servicio, al oír el evento del anterior | Un coordinador (el *orchestrator* o *process manager*), con su estado |
| Mensajes | *Events* | *Commands* y sus respuestas |
| Ventaja | Nadie sabe de todos; añadir un participante no toca a los demás | El proceso está en un sitio: se lee, se prueba y se sabe en qué punto va cada caso |
| Riesgo | Nadie ve el proceso entero; los ciclos y los *timeouts* son difíciles | El coordinador concentra la lógica (y no debe volverse un dios) |
| En Gastos | Django → estadísticas por Kafka (85) | El informe con el maquetador (este módulo) |

Con honestidad: el del informe es un proceso de **un** participante, así que su "compensación" deshace efectos locales (lo subido, la reserva) más que pasos de otros servicios. Gastos no tiene una operación de negocio que escriba en varios servicios, y el curso no la inventa (§0 del 118). Pero el esqueleto es el de una *saga* orquestada: estados, *timeout*, reintentos y compensación. El ejercicio 2 lo completa con esperas crecientes y un plazo total.

### *Claim check* con una *valet key*, y la lista contra SSRF

Un PDF de un mes pesa decenas de KB, y crece con los movimientos del hogar. Por la cola no: el *broker* lo tendría en memoria, la DLQ guardaría PDF, y el `max_message_size` (1 MiB) cortaría uno largo. El patrón ***claim check***: el mensaje lleva **dónde está** el contenido, no el contenido. ¿Pero dónde lo deja el maquetador?

| | **El PDF en el mensaje** | **El maquetador sube a su bucket; Django descarga** | **Django firma una subida a SU bucket** (Gastos) |
|---|---|---|---|
| Credenciales de S3 en el maquetador | — | Sí, de su bucket | **Ninguna** |
| De quién es el PDF | De quien lo lea | Del maquetador, hasta que Django lo copie | De **Django** desde el primer byte |
| Lo que caduca | — | La URL de descarga, del lado del que espera | La URL de subida, del lado del que trabaja |
| Tamaño | 1 MiB como mucho | Sin límite | Sin límite |

La URL prefirmada es una ***valet key***: un permiso **limitado** que Django da para una sola cosa. Vale para **un `PUT`**, a **una clave** (fija por trabajo: repetirlo sobrescribe lo mismo), con el `Content-Type` `application/pdf` **dentro de la firma**, y caduca poco después que el encargo. Viaja en el mensaje (y se queda en el *outbox*, en el *broker* y, si acaba ahí, en la DLQ), así que quien la vea solo puede escribir ese PDF, que Django comprueba antes de darlo por bueno: la clave es la que **él** decidió, y el tamaño, el SHA-256 y la cabecera `%PDF-` cuadran. Mientras no caduca, la URL permite sustituir ese objeto, también después de que Django lo haya comprobado: por eso vive poco, no se escribe en los *logs* (§8.5) y la tabla del *outbox* y la DLQ no las lee cualquiera. Para cerrarlo del todo, Django copiaría el objeto comprobado a otra clave.

**Y del lado del maquetador, SSRF.** Un servicio que hace una petición HTTP a una URL **que llega en un mensaje** es un SSRF de libro: un encargo con `http://169.254.169.254/latest/meta-data/` le haría pedir el servicio de metadatos de la EC2. Por eso solo sube a las URL que empiezan por un prefijo de **su configuración** (`MAQUETADOR_ENTREGAS`: el bucket de los informes y su prefijo), comparando el esquema y el *host* **exactos** (`bucket.s3….evil.com` no pasa), sin segmentos `..`, sin usuario en la URL y **sin seguir redirecciones**. Una URL que no está en la lista no se pide: el encargo se contesta como fallido y va a la DLQ.

### Fiabilidad en RabbitMQ: cada fallo, su pieza

Las garantías de RabbitMQ hay que **pedirlas** una a una (26). Estas son las de este módulo:

- ***Quorum queues*** para todas las colas: replicadas con Raft cuando hay varios nodos, siempre duraderas, y con lo que importa aquí incluso en un solo nodo: el **`delivery-limit`** (cuántas veces se entrega un mensaje antes de apartarlo) y el *dead-lettering* por política. Las *classic queues* replicadas (*mirrored*) ya no existen en RabbitMQ 4.
- ***Publisher confirms*** + **`mandatory`**: un mensaje se da por publicado cuando el *broker* lo confirma, y uno que no llega a ninguna cola (un *binding* que falta) vuelve como error.
- ***Prefetch*** (`basic.qos`): cuántos mensajes sin *ack* puede tener un consumidor. El maquetador pide tantos como procesos tiene su *pool*: más sería quitárselos a otra réplica para tenerlos esperando.
- ***Retries* con espera**: lo que falla **fuera** (la subida a S3: la red, un 5xx) se copia a una **cola de espera** sin consumidores con un TTL (5 s, 30 s, 5 min), que al caducar lo devuelve a la cola de trabajo por su *dead-letter exchange*. Es el circuito del 26.
- **`delivery-limit` 5 y DLQ**: un mensaje que tumba al consumidor (un fallo del código) vuelve a la cola; tras cinco devoluciones (a la sexta entrega fallida), la política lo manda a la DLQ en vez de girar para siempre. 🔎 Desde RabbitMQ 4.3, un `nack` con `requeue` no cuenta para el `delivery-limit`; un `reject` con `requeue` y una caída del consumidor, sí. Por eso lo inesperado se devuelve con `reject`.
- **La DLQ con alerta**: cada servicio mide **su** DLQ por su conexión autenticada (sin el *plugin* de Prometheus) y Grafana avisa con más de 0. Un mensaje en la DLQ no se va solo: alguien tiene que mirarlo.

Son cuatro capas que reintentan, cada una con su contador, y sus nombres se parecen: `x-intento` no es `x-reintento`, e `INFORMES_ENCARGO_INTENTOS` no limita las esperas de 5 s, 30 s y 5 min.

| Quién reintenta | Qué | Contador | Cuántas veces | Y después |
|---|---|---|---|---|
| El *relay* (`publicar_eventos`) | Publicar el encargo (RabbitMQ caído o sin *confirm*) | Ninguno: la fila sigue pendiente en el *outbox* | Sin límite, con una espera que crece hasta 30 s | — |
| El maquetador | La subida a S3 (la red, un 5xx, un 429) | La cabecera `x-reintento` (1, 2, 3) de la copia | 3: en las colas de espera de 5 s, 30 s y 5 min | `MaquetacionFallida` reintentable |
| El *broker* | Una entrega que el consumidor devuelve (un fallo del código) | La cuenta de entregas de la *quorum queue* | `delivery-limit` 5: se aparta al fallar la sexta | La DLQ, sin respuesta |
| Django (el barrido, o una respuesta reintentable) | El trabajo entero, con otra URL de subida | `x-intento` y el `message_id` `<trabajo_id>.<intento>` | `INFORMES_ENCARGO_INTENTOS` (2) envíos | `FALLIDO` y la compensación |

| Qué pasa | Qué hace el maquetador | Qué ve Django |
|---|---|---|
| Un encargo de un emisor que no puede encargar, de otro tipo o versión, caducado, con un `reply_to` no permitido o ilegible | A la DLQ, **sin contestar** (no se sabe a quién, o no se debe) | Nada: el barrido lo reenvía o lo da por fallido |
| Datos que no se pueden maquetar (el veneno: un color que no es `#rrggbb`) o una URL de subida no permitida | `MaquetacionFallida` **no reintentable**, y el encargo a la DLQ (para mirarlo) | `FALLIDO` y la compensación |
| La subida falla por la red o un 5xx/429 | Una copia a la cola de espera; agotadas las esperas, `MaquetacionFallida` **reintentable** y a la DLQ | Lo reenvía (con otra URL) si le quedan intentos; si no, `FALLIDO` |
| La subida da 403 (URL caducada o mal firmada) | `MaquetacionFallida` reintentable sin esperar: con **esa** URL no saldrá nunca | Igual |
| Un error que no se espera (un fallo del código) | `reject(requeue=True)`; tras cinco devoluciones (a la sexta entrega), el `delivery-limit` lo lleva a la DLQ | El barrido |
| La respuesta de otro emisor, ilegible o de otro trabajo | — | `escuchar_respuestas_maquetador` la manda a **su** DLQ |
| PostgreSQL caído mientras se procesa una respuesta | — | Reintenta **en el proceso**, con espera, sin devolver el mensaje: cada devolución con `reject` (lo que hace el `requeue()` de kombu) cuenta para el `delivery-limit` |

| | ***Classic queue*** | ***Quorum queue*** (Gastos) |
|---|---|---|
| Réplicas | No (las *mirrored* se retiraron en RabbitMQ 4) | Sí, con Raft, si hay varios nodos |
| `delivery-limit` | No | Sí (20 por defecto desde la 4.0; Gastos pone 5) |
| Duradera | Opcional | Siempre |
| Cuándo | Datos de usar y tirar, colas temporales | Casi siempre: es la recomendada para lo que importa |

### Contratos: Protobuf para los cuerpos, AsyncAPI para el canal, Pact para comprobarlo

| | Qué describe | Qué lo comprueba |
|---|---|---|
| **`maquetador.proto`** (118) | Los **cuerpos**: el encargo (que reutiliza los datos del informe de gRPC), la respuesta buena y la mala. En la cola viaja su **JSON canónico** (*ProtoJSON*): se lee en una DLQ y Pact lo entiende | `buf breaking` en el CI (también los nombres del JSON) |
| **AsyncAPI 3.0** | El **canal**: qué *exchange* y qué cola, qué propiedades AMQP, qué cabeceras, quién publica, quién lee, y que la operación tiene respuesta (`reply`) | Es documentación con forma de contrato (como un OpenAPI para mensajes) |
| **Pact de mensajes** (*message pacts*) | Lo que cada **consumidor** necesita de cada mensaje, en las dos direcciones: Django de las respuestas, el maquetador del encargo | El otro lado lo verifica en su CI con lo que publica **de verdad** |
| **Tests contra el *broker*** | El **transporte**: colas, permisos, `user_id` | Pact no lo cubre: lo prueban los tests de ataque |

### Pruébalo: un comando, su respuesta dos veces, un veneno y un impostor

Un *broker* de verdad (`rabbitmq:4.2-alpine` en Docker), **solo con TLS**, con una CA de usar y tirar y dos usuarios (`django` y `maquetador`) con permisos mínimos. Con kombu, como Django:

1. Django encarga un trabajo, con `user_id`, `correlation_id` y un `reply_to` duradero, y espera el *confirm*.
2. El maquetador lo atiende y contesta **dos veces**, como si se hubiera caído antes del *ack* y lo repitiera.
3. El *inbox* de Django se queda con la primera y descarta la segunda.
4. Un mensaje que no se puede leer: el maquetador lo rechaza sin `requeue`, y la política de la cola lo lleva a la DLQ.
5. El maquetador intenta publicar con `user_id=django`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/122-rabbitmq/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. Lleva sus dependencias en la cabecera (PEP 723), así que `uv run` las instala solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00). **Necesita Docker**: arranca un contenedor `pruebalo122-…` y lo borra al terminar. La primera vez descarga la imagen de RabbitMQ (unos 90 MB).

```bash
uv run pruebalo.py
```

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["kombu==5.6.2", "cryptography>=46"]
# ///
"""Pruébalo del módulo 122: un comando con respuesta por RabbitMQ, en un archivo (necesita Docker).

    uv run pruebalo.py

Monta en un temporal una CA, el certificado del broker y unas definiciones con dos usuarios (django y maquetador), y
arranca rabbitmq:4.2-alpine solo con TLS. Luego, con kombu:
1. Django ENCARGA un trabajo (user_id=django, correlation_id, reply_to a una cola duradera).
2. El maquetador lo atiende y contesta DOS veces (como si hubiera caído antes del ack y lo hiciera otra vez).
3. El inbox de Django se queda con la primera y descarta la segunda.
4. Un mensaje venenoso: el maquetador lo rechaza sin requeue y la política de la cola lo lleva a la DLQ.
"""

import base64
import datetime as dt
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from kombu import Connection, Consumer, Producer, Queue

PUERTO = 25671
CONTRASENAS = {u: secrets.token_urlsafe(16) for u in ("django", "maquetador")}


def certificados(d: Path) -> None:
    ahora = dt.datetime.now(dt.UTC)
    ca_clave, clave = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    nombre = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])  # noqa: E731
    ca = (
        x509.CertificateBuilder().subject_name(nombre("CA del Pruébalo")).issuer_name(nombre("CA del Pruébalo"))
        .public_key(ca_clave.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(ahora - dt.timedelta(minutes=5)).not_valid_after(ahora + dt.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_clave.public_key()), critical=False)
        .sign(ca_clave, hashes.SHA256())
    )  # fmt: skip
    cert = (
        x509.CertificateBuilder().subject_name(nombre("rabbitmq")).issuer_name(ca.subject)
        .public_key(clave.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(ahora - dt.timedelta(minutes=5)).not_valid_after(ahora + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_clave.public_key()), critical=False)
        .sign(ca_clave, hashes.SHA256())
    )  # fmt: skip
    (d / "ca.crt").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (d / "tls.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "tls.key").write_bytes(
        clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )


def definiciones() -> dict:
    def hash_de(p):
        sal = os.urandom(4)
        return base64.b64encode(sal + hashlib.sha256(sal + p.encode()).digest()).decode()

    q = lambda n: {"name": n, "vhost": "/", "durable": True, "auto_delete": False, "arguments": {"x-queue-type": "quorum"}}  # noqa: E731
    x = lambda n, t="direct": {"name": n, "vhost": "/", "type": t, "durable": True, "auto_delete": False, "internal": False, "arguments": {}}  # noqa: E731
    b = lambda s, d, k: {"source": s, "vhost": "/", "destination": d, "destination_type": "queue", "routing_key": k, "arguments": {}}  # noqa: E731
    return {
        "vhosts": [{"name": "/"}],
        "users": [{"name": u, "password_hash": hash_de(p), "hashing_algorithm": "rabbit_password_hashing_sha256", "tags": []} for u, p in CONTRASENAS.items()],
        "permissions": [
            {"user": "django", "vhost": "/", "configure": "^$", "write": "^encargos$", "read": "^respuestas$"},
            {"user": "maquetador", "vhost": "/", "configure": "^$", "write": "^respuestas$", "read": "^encargos(\\.dlq)?$"},
        ],
        "queues": [q("encargos"), q("encargos.dlq"), q("respuestas")],
        "exchanges": [x("encargos"), x("encargos.dlx", "fanout"), x("respuestas")],
        "bindings": [b("encargos", "encargos", "encargos"), b("encargos.dlx", "encargos.dlq", ""), b("respuestas", "respuestas", "respuestas")],
        "policies": [{"vhost": "/", "name": "dlx", "pattern": "^encargos$", "apply-to": "queues", "priority": 1, "definition": {"dead-letter-exchange": "encargos.dlx", "delivery-limit": 5}}],
    }  # fmt: skip


def conexion(usuario: str, d: Path) -> Connection:
    tls = {"context": {"cafile": str(d / "ca.crt"), "check_hostname": True}, "server_hostname": "localhost"}
    # confirm_publish: publish espera el ack del broker (un confirm_select() a mano no basta: kombu no esperaría)
    c = Connection(
        f"amqps://{usuario}:{CONTRASENAS[usuario]}@localhost:{PUERTO}//", ssl=tls, transport_options={"confirm_publish": True}
    )
    c.connect()
    return c


def publicar(c: Connection, exchange: str, cuerpo: dict | bytes, usuario: str, **propiedades) -> None:
    canal = c.channel()
    datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
    Producer(canal, auto_declare=False).publish(
        datos, exchange=exchange, routing_key=exchange, content_type="application/json", content_encoding="utf-8",
        user_id=usuario, delivery_mode=2, mandatory=True, **propiedades,
    )  # fmt: skip
    canal.close()


def consumir(c: Connection, cola: str, alrecibir, n: int) -> None:
    canal = c.channel()
    vistos = []
    with Consumer(canal, [Queue(cola, channel=canal, no_declare=True)], on_message=lambda m: vistos.append(alrecibir(m)), prefetch_count=1, accept=["application/json"]):  # noqa: E501
        while len(vistos) < n:
            c.drain_events(timeout=5)
    canal.close()


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        certificados(d)
        (d / "definitions.json").write_text(json.dumps(definiciones()))
        (d / "rabbitmq.conf").write_text(
            "listeners.tcp = none\nlisteners.ssl.default = 5671\nssl_options.cacertfile = /run/tls/ca.crt\n"
            "ssl_options.certfile = /run/tls/tls.crt\nssl_options.keyfile = /run/tls/tls.key\n"
            "ssl_options.versions.1 = tlsv1.3\nauth_mechanisms.1 = PLAIN\n"
            "definitions.import_backend = local_filesystem\ndefinitions.local.path = /run/tls/definitions.json\n"
        )
        (d / "plugins").write_text("[].\n")
        for f in d.iterdir():
            f.chmod(0o644)
        d.chmod(0o755)
        nombre = f"pruebalo122-{secrets.token_hex(3)}"
        subprocess.run(
            ["docker", "run", "-d", "--rm", "--name", nombre, "-p", f"127.0.0.1:{PUERTO}:5671", "-v", f"{d}:/run/tls:ro",
             "-v", f"{d / 'rabbitmq.conf'}:/etc/rabbitmq/conf.d/20-pruebalo.conf:ro",
             "-v", f"{d / 'plugins'}:/etc/rabbitmq/enabled_plugins:ro", "rabbitmq:4.2-alpine"],
            check=True, capture_output=True,
        )  # fmt: skip
        try:
            for _ in range(60):
                if subprocess.run(["docker", "exec", "-u", "rabbitmq", nombre, "rabbitmq-diagnostics", "-q", "check_port_listener", "5671"], capture_output=True).returncode == 0:  # noqa: E501
                    break
                time.sleep(1)
            django, maquetador = conexion("django", d), conexion("maquetador", d)
            trabajo = "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"

            publicar(django, "encargos", {"trabajoId": trabajo, "hogar": "Casa"}, "django",
                     correlation_id=trabajo, reply_to="respuestas", type="MaquetarInformeEncargo")  # fmt: skip
            print(f"Django      → encargo {trabajo[:8]} (user_id=django, reply_to=respuestas): confirmado por el broker")

            def atender(m):
                p = m.properties
                print(f"maquetador  ← encargo {p['correlation_id'][:8]} de user_id={p['user_id']}")
                for vez in (1, 2):  # contesta, «cae» antes del ack y lo hace otra vez: al menos una vez
                    publicar(maquetador, "respuestas", {"trabajoId": p["correlation_id"], "clave": "informes/1/x.pdf"},
                             "maquetador", correlation_id=p["correlation_id"], type="InformeMaquetado")  # fmt: skip
                    print(f"maquetador  → respuesta {vez} a {p['reply_to']}")
                m.ack()

            consumir(maquetador, "encargos", atender, 1)

            estado = {trabajo: "ENCARGADO"}  # el inbox de Django: la máquina de estados del informe

            def recibir(m):
                t, quien = m.properties["correlation_id"], m.properties["user_id"]
                if quien == "maquetador" and estado.get(t) == "ENCARGADO":
                    estado[t] = "LISTO"
                    print(f"Django      ← respuesta de {quien}: {t[:8]} ENCARGADO → LISTO")
                else:
                    print(f"Django      ← respuesta de {quien}: {t[:8]} ya está {estado.get(t)}: descartada")
                m.ack()

            consumir(django, "respuestas", recibir, 2)

            publicar(django, "encargos", b'{"trabajoId": ', "django", correlation_id="roto", type="MaquetarInformeEncargo")

            def venenoso(m):
                try:
                    json.loads(m.body)
                except ValueError as e:
                    print(f"maquetador  ← encargo que no se puede leer ({e.msg}): reject sin requeue")
                    m.reject(requeue=False)

            consumir(maquetador, "encargos", venenoso, 1)
            time.sleep(0.5)
            dlq = maquetador.channel().queue_declare("encargos.dlq", passive=True)
            print(f"encargos.dlq: {dlq.message_count} mensaje (lo llevó allí la política de la cola: dead-letter-exchange)")

            try:
                publicar(maquetador, "respuestas", {}, "django")
            except Exception as e:  # noqa: BLE001
                print(f"maquetador firmando como django → {type(e).__name__}: {str(e)[:70]}…")
            django.release()
            maquetador.release()
        finally:
            subprocess.run(["docker", "rm", "-f", nombre], capture_output=True)


if __name__ == "__main__":
    main()
```

```text
Django      → encargo 6f1c2a7e (user_id=django, reply_to=respuestas): confirmado por el broker
maquetador  ← encargo 6f1c2a7e de user_id=django
maquetador  → respuesta 1 a respuestas
maquetador  → respuesta 2 a respuestas
Django      ← respuesta de maquetador: 6f1c2a7e ENCARGADO → LISTO
Django      ← respuesta de maquetador: 6f1c2a7e ya está LISTO: descartada
maquetador  ← encargo que no se puede leer (Expecting value): reject sin requeue
encargos.dlq: 1 mensaje (lo llevó allí la política de la cola: dead-letter-exchange)
maquetador firmando como django → PreconditionFailed: Basic.publish: (406) PRECONDITION_FAILED - user_id property set to 'dj…
```

Ahora el cambio pequeño: copia el archivo como `pruebalo_sin_politica.py` y quita la política de la cola `encargos` (el *dead-letter exchange* y el `delivery-limit`):

```diff
--- pruebalo.py
+++ pruebalo_sin_politica.py
@@ -82,7 +82,7 @@
         "queues": [q("encargos"), q("encargos.dlq"), q("respuestas")],
         "exchanges": [x("encargos"), x("encargos.dlx", "fanout"), x("respuestas")],
         "bindings": [b("encargos", "encargos", "encargos"), b("encargos.dlx", "encargos.dlq", ""), b("respuestas", "respuestas", "respuestas")],
-        "policies": [{"vhost": "/", "name": "dlx", "pattern": "^encargos$", "apply-to": "queues", "priority": 1, "definition": {"dead-letter-exchange": "encargos.dlx", "delivery-limit": 5}}],
+        "policies": [],  # sin la política: ni dead-letter-exchange ni delivery-limit
     }  # fmt: skip
 
 
@@ -185,7 +185,7 @@
             consumir(maquetador, "encargos", venenoso, 1)
             time.sleep(0.5)
             dlq = maquetador.channel().queue_declare("encargos.dlq", passive=True)
-            print(f"encargos.dlq: {dlq.message_count} mensaje (lo llevó allí la política de la cola: dead-letter-exchange)")
+            print(f"encargos.dlq: {dlq.message_count} mensajes (sin dead-letter-exchange, reject sin requeue lo ha borrado)")
 
             try:
                 publicar(maquetador, "respuestas", {}, "django")
```

```text
Django      → encargo 6f1c2a7e (user_id=django, reply_to=respuestas): confirmado por el broker
maquetador  ← encargo 6f1c2a7e de user_id=django
maquetador  → respuesta 1 a respuestas
maquetador  → respuesta 2 a respuestas
Django      ← respuesta de maquetador: 6f1c2a7e ENCARGADO → LISTO
Django      ← respuesta de maquetador: 6f1c2a7e ya está LISTO: descartada
maquetador  ← encargo que no se puede leer (Expecting value): reject sin requeue
encargos.dlq: 0 mensajes (sin dead-letter-exchange, reject sin requeue lo ha borrado)
maquetador firmando como django → PreconditionFailed: Basic.publish: (406) PRECONDITION_FAILED - user_id property set to 'dj…
```

Lo que tienes que ver:

- **El *confirm* es lo que dice "lo tengo".** `publicar()` vuelve cuando el *broker* ha confirmado el encargo (`confirm_publish`). 🔎 Con kombu hay que pedirlo en la conexión: un `confirm_select()` a mano en el canal no hace que `publish()` espere.
- **Dos respuestas, un efecto.** La segunda llega igual que la primera, con el mismo `correlation_id`, y el *inbox* la descarta porque el trabajo ya está `LISTO`. Ni el *broker* ni el maquetador pueden evitar esa segunda respuesta; el consumidor sí puede hacerla inofensiva.
- **Sin *dead-letter exchange*, rechazar es borrar.** Con la política, el mensaje ilegible queda en `encargos.dlq` para mirarlo. Sin ella, el mismo `reject(requeue=False)` lo **tira**: 0 mensajes, y nadie sabrá nunca qué llegó.
- **Nadie firma como otro.** El maquetador puede escribir en `respuestas`, pero no con `user_id=django`: RabbitMQ cierra el canal con `406 PRECONDITION_FAILED`. El `user_id` que lee el consumidor lo ha comprobado el *broker*.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **`listeners.tcp = none`** | Nadie habla en claro | La contraseña puede viajar sin cifrar por el 5672 |
| **TLS con solo nuestra CA y el nombre comprobado** (`check_hostname=True` explícito) | El cliente sabe que habla con el *broker* | 🔎 py-amqp, con un `context`, deja `check_hostname` en `None`: un certificado de nuestra CA para otro servicio haría de *broker* |
| **Un usuario por proceso, `configure ^$`** | Cada uno, solo lo suyo | Un maquetador comprometido encarga trabajos, lee las respuestas o borra colas |
| **Un *vhost* para Celery** | Su `write` en `amq.default` no llega a los comandos | Con el *exchange* por defecto, Celery (y quien tenga su contraseña) escribiría en cualquier cola de servicios |
| **`user_id` validado y comprobado por el consumidor** | Se sabe quién publicó | Cualquiera con `write` en una cola se hace pasar por otro |
| **Definiciones con *hashes*, sin `guest`** | La topología y los usuarios como código, sin contraseñas en el repositorio | `guest/guest` al arrancar, o contraseñas en el repositorio |
| **Sin `rabbitmq_prometheus`** | Nada sin autenticación | Colas, usuarios y conexiones legibles por cualquiera de la red en el 15692 |
| **Nodo con nombre fijo** | Los datos del volumen son siempre del mismo nodo | Recrear el contenedor (otro *hostname*) deja las colas en otro directorio |
| ***Outbox* de comandos** | El encargo sale si y solo si se guarda `PENDIENTE` | Un `PENDIENTE` sin encargo, o un encargo para nadie |
| **Un lote y una espera por destino** | RabbitMQ caído no frena a Kafka | Un *broker* caído para la publicación de los dos |
| ***Publisher confirms* + `mandatory`** | Publicado = el *broker* lo tiene en una cola | Un encargo sin cola se tira y se marca como publicado |
| **`reply_to` duradero y en una lista** | La respuesta sobrevive a reinicios; un mensaje no elige adónde se escribe | Respuestas perdidas con una cola temporal, o un maquetador que escribe donde diga el mensaje |
| **Contestar antes del *ack*** | Un encargo nunca queda atendido y sin respuesta | Una caída entre los dos pierde la respuesta |
| **El *inbox* (el estado del informe)** | Una respuesta repetida no hace nada | Un PDF regenerado, uno borrado y dos emails |
| **Comprobar lo que hay en S3** | No se da por bueno lo que solo se ha contado | Un informe `LISTO` sin PDF, o con otro |
| ***Claim check* con URL prefirmada** | El PDF va directo al bucket de Django | PDF por la cola, o credenciales de S3 en el maquetador |
| **`MAQUETADOR_ENTREGAS`** | Una URL de un mensaje no hace pedir nada a nadie | El maquetador pide el servicio de metadatos de la EC2 (SSRF) |
| ***Retries* con TTL + DLX** | Un 503 de S3 se reintenta con calma | Se reintenta en bucle, o se pierde |
| **`delivery-limit` + DLQ con alerta** | Un mensaje venenoso se aparta y se ve | Gira para siempre, o se pierde en silencio |
| **El barrido (*saga timeout*)** | Un encargo sin respuesta se cierra | Un informe `ENCARGADO` para siempre |
| **La compensación de `FALLIDO`** | Se borra lo subido, la coordinadora puede volver a encargarlo y alguien se entera | La reserva bloquea el informe y nadie sabe nada |
| **Reintentar en el proceso** (las respuestas) | Una caída de PostgreSQL no cuenta como entrega fallida | Una caída larga manda respuestas buenas a la DLQ |
| **`RABBITMQ_EXIGIR=1` en el CI** | Un test de RabbitMQ que se salta, falla | Sin *broker*, los tests de ataque se saltan y el CI sale verde |

### Lo que la plataforma no hace por ti

| Lo que no hace | Por qué importa | Cómo se resuelve |
|---|---|---|
| Las imágenes oficiales traen `rabbitmq_prometheus` activado, sin autenticación | Cualquiera de la red lee nombres de colas, usuarios y conexiones | `enabled_plugins` propio (`[]` en producción); cada servicio mide su DLQ (§8.5) |
| El nodo se llama como el *hostname* del contenedor | Al recrearlo, los datos quedan en otro directorio del volumen | `RABBITMQ_NODENAME=rabbit@localhost` (§2.4) |
| La distribución de Erlang escucha en toda la red | El puerto de `rabbitmqctl`, protegido solo por la *cookie* | `ERL_EPMD_ADDRESS` e `inet_dist_use_interface`, solo en 127.0.0.1 (§2.4) |
| Un `rabbitmq-diagnostics` como *root* que llega antes que el *broker* crea la *cookie* de Erlang como *root* | El *broker* no arranca (`.erlang.cookie: eacces`) | *Healthcheck* con `su-exec rabbitmq` (§2.4) |
| kombu pide `expiration` en **segundos** y la multiplica por 1000 | El texto AMQP en milisegundos (`"600000"`) se repetía mil veces | El *broker* de Django la pasa en segundos (§5.3) |
| py-amqp con `ssl=True` confía en las CA del sistema; con un `context`, no comprueba el nombre | Un certificado de otra CA, o de otro servicio, haría de *broker* | `opciones_tls()`: solo nuestra CA y `check_hostname=True` (§4.1) |
| Una `kombu.Connection` cerrada con `close()` no vuelve a conectar | Tras un error, el *relay* se quedaría sin *broker* para siempre | `collect()` en vez de `close()` (§5.3) |
| El *dead-lettering* de RabbitMQ es *at-most-once* por defecto | Si la DLQ no estuviera, el mensaje apartado se perdería | La DLQ existe por definiciones y nadie puede borrarla; en una empresa, `dead-letter-strategy: at-least-once` (§16) |

### Qué cambiaría en una empresa

| | **Gastos** | **RabbitMQ gestionado** (Amazon MQ, CloudAMQP) | **RabbitMQ en Kubernetes** |
|---|---|---|---|
| Nodos | 1 | 3 o más, en varias zonas | 3 o más (*RabbitMQ Cluster Operator*) |
| Usuarios, permisos y colas | `definitions.json` + `definiciones.py` en cada despliegue | La API o Terraform del proveedor | Recursos `User`, `Permission`, `Queue`, `Policy` (*Messaging Topology Operator*) |
| Contraseñas | SOPS → SSM → un `.env` por servicio | Secrets Manager | Un `Secret` por usuario |
| Identidad | PLAIN dentro de TLS | Igual, o LDAP | PLAIN, o certificados de cliente (`EXTERNAL`) con cert-manager, u OAuth 2.0 (el *plugin* de JWT de RabbitMQ) |
| Contratos | AsyncAPI y Pact en el repositorio | Un catálogo de AsyncAPI y un Pact Broker (`can-i-deploy`) | Igual |

### Dónde encaja en Gastos

- **Antes**: Celery y RabbitMQ (26, 71); el informe, la coordinadora del día 1 y el 202 con `Location` (78); el *outbox* y su *relay* (85, 88c); el maquetador, su contrato y su *pool* (118); la CA y los secretos por servicio (120); la misma idea para Kafka (121).
- **En este módulo**: RabbitMQ con TLS, un usuario por proceso y dos *vhosts* (`infra/rabbitmq/`); el *outbox* con dos destinos; el informe como *process manager* (`EncargarInformeUseCase`, `RecibirMaquetacionUseCase`, el barrido y la compensación); el *claim check*; `escuchar_respuestas_maquetador`; la segunda puerta del maquetador (`python -m maquetador.cola`); AsyncAPI y Pact de mensajes; producción, CI y los tests de ataque.
- **Después**: el 123 añade las llamadas en nombre de una persona (*token exchange*); el 124, la observabilidad, el E2E y el despliegue entre servicios.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. El maquetador maqueta, sube el PDF, contesta… y se cae antes del <i>ack</i>. ¿Qué pasa con el informe?</summary>

Nada malo. RabbitMQ vuelve a entregar el encargo (no tenía *ack*), el maquetador lo repite entero: maqueta, sube a la **misma** clave (S3 sustituye el objeto) y contesta otra vez. A Django le llegan dos respuestas del mismo trabajo. Si lee la primera antes de la segunda subida, la primera deja el informe `LISTO` y la segunda se descarta, porque el informe ya no está en curso (el *inbox*). Si la lee después, el PDF de la clave ya es el de la segunda subida (los PDF no salen iguales byte a byte): la primera se descarta y la segunda deja el informe `LISTO`. En ningún caso queda `FALLIDO`. Si el orden fuera el contrario (*ack* y después contestar), una caída entre los dos dejaría el encargo atendido y sin respuesta, y solo el barrido lo arreglaría.
</details>

<details>
<summary>2. ¿Por qué Django necesita <i>outbox</i> para el encargo y el maquetador no lo necesita para la respuesta?</summary>

Porque Django tiene **dos** cosas que deben pasar a la vez: guardar `PENDIENTE` en PostgreSQL y publicar el encargo. Si solo pasa una, el informe se queda colgado o el maquetador trabaja para nadie. El maquetador no guarda nada propio: si cae entre maquetar, subir y contestar, el encargo vuelve y lo repite todo, con el mismo resultado en el mismo sitio. No hay un estado local que tenga que cambiar a la vez que se publica, que es lo que protege un *outbox*.
</details>

<details>
<summary>3. Un atacante controla el maquetador. ¿Puede encargarse trabajos, leer las respuestas de Django o meter una tarea en Celery?</summary>

No. Su usuario de RabbitMQ solo puede leer `maquetador.encargos` (y medir su DLQ) y escribir en `gastos.informes.respuestas` y `maquetador.reintentos`, en `/servicios`: escribir en `maquetador.encargos` da `ACCESS_REFUSED`, leer las respuestas también, y en el *vhost* `/` de Celery ni entra (`NOT_ALLOWED`). Puede contestar, pero siempre como `maquetador` (el *broker* valida `user_id`), y Django comprueba que la respuesta es del trabajo en curso y que el PDF de verdad está en la clave que **Django** decidió. Lo que sí podría es contestar mal a los trabajos que le lleguen: es el límite de confiar en un servicio para el trabajo que le das.
</details>

<details>
<summary>4. Pregunta de entrevista: "Why not just use Celery between your services?"</summary>

Because a Celery message is a call to a function by name in the other service's code, with Celery's own protocol: the consumer has to be Python, run Celery with a compatible version and import that exact task name. Renaming a task or an argument breaks the other side silently, there's no schema to version or check in CI, and retries, acks and the result backend are decided by each side's Celery configuration. That's sharing code, not integrating services. Between services I send messages with their own contract (here Protobuf as canonical JSON, described in AsyncAPI and checked with Pact), using the broker client directly. Inside a service, Celery is great, and in my project it keeps its own virtual host.
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); el *broker*: su configuración, su certificado y el de desarrollo (§2); la topología, los usuarios y sus permisos como código (§3); la conexión de Django y Celery en su *vhost* (§4); el *outbox* con dos destinos y el *relay* (§5); el informe como *process manager*: dominio, *use cases*, persistencia, compensación, *claim check*, los mensajes y el consumidor de respuestas (§6); el contrato (§7); la segunda puerta del maquetador (§8); Pact de mensajes (§9); producción (§10); el Dev Container y el CI (§11); los tests, con los de ataque contra el *broker* de verdad (§12); el *runbook* (§13); cómo arrancarlo todo (§14); lo que se comprobó (§15) y lo que cambiaría en una empresa (§16).

---
## 1. Qué se construye

```text
infra/
  rabbitmq/rabbitmq.conf                        A  la seguridad del broker: la MISMA en desarrollo, CI y producción
  rabbitmq/desarrollo.conf                      A  solo en desarrollo: el panel por HTTPS
  rabbitmq/plugins, plugins.desarrollo          A  ninguno en producción; el panel en desarrollo (sin Prometheus)
  rabbitmq/definitions.json                     A  vhosts, usuarios (sin contraseña), permisos, colas, exchanges, bindings y políticas
  rabbitmq/definiciones.py                      A  los hashes de las contraseñas: las de desarrollo y, en la EC2, las de SSM
  rabbitmq/pruebas.py                           A  un vhost de usar y tirar con la topología de verdad, para los tests
  ca/crear.py                                   M  el perfil rabbitmq (solo servidor)
  aws/{desplegar-desde-ssm,subir-secretos,desplegar-por-ssm}.sh, desplegar.sh, entornos/*.env, secretos/plantilla.env   M
  observabilidad/grafana/provisioning/alerting/reglas.yaml   M  la alerta de las DLQ
compose.yaml  compose.prod.yaml  .devcontainer/*  .github/workflows/ci.yml  .gitignore  README.md   M
contratos/
  gastos/maquetador/v1/maquetador.proto         M  el encargo y sus dos respuestas
  asyncapi/maquetador.yaml                      A  el canal
  pacts/{gastos-backend-maquetador,maquetador-gastos-backend}.json   A  los contratos de cada consumidor (los escriben los tests)
docs/{runbook,arquitectura}.md                  M
backend/
  core/infrastructure/rabbitmq/conexion.py      A  TLS, solo nuestra CA, el nombre y el usuario de cada proceso
  config/settings/{base,dev,test,prod}.py       M  un usuario por proceso; Celery por amqps a su vhost
  eventos/                                      M  el outbox con destino (kafka | rabbitmq) y BrokerRabbitMQ en el mismo relay
  informes/                                     M  el process manager, los use cases del encargo, el claim check, la cola y el consumidor de respuestas
  notificaciones/                               M  el aviso informe_fallido
maquetador/
  maquetador/cola.py                            A  python -m maquetador.cola
  maquetador/infrastructure/{cola,entrega}/     A  el consumidor (aio-pika) y la subida a la URL prefirmada
  maquetador/application/atender_encargo_use_case/   A
```

Los paquetes nuevos llevan su `__init__.py` vacío (en el *backend*: `core/infrastructure/rabbitmq/`, `eventos/domain/enums/`, `informes/domain/enums/` y `vo/`, `informes/infrastructure/{cache,cola,consumidores,storage}/`, `informes/management/` y `management/commands/`, los cuatro `informes/application/*_use_case/` con su `dtos/`, y los de tests `eventos/tests/infrastructure/rabbitmq/` e `informes/tests/infrastructure/cola/`; en el maquetador: `application/atender_encargo_use_case/` y su `dtos/`, `infrastructure/cola/`, `infrastructure/entrega/`, y en los tests `contratos/`, `infrastructure/cola/` e `infrastructure/entrega/`). Si alguno de esos directorios ya lo tienes de antes, no hace falta otro.

Lo que **no** cambia: la vista previa (sigue por gRPC, con una persona esperando), la API de los informes y Angular, los eventos de Kafka y el servicio de estadísticas.

## 2. El *broker*

### 2.1 `infra/rabbitmq/rabbitmq.conf`: la seguridad, en un solo sitio

Como el `broker.env` de Kafka (121): lo que no cambia entre entornos, **sin secretos**, en el repositorio y en el paquete del despliegue. Se monta en `/etc/rabbitmq/conf.d/`, junto al `10-defaults.conf` de la imagen:

```ini
# infra/rabbitmq/rabbitmq.conf — la seguridad del broker de RabbitMQ, la MISMA en desarrollo, CI y producción (módulo
# 122). Sin secretos: va en el repositorio y en el paquete del despliegue. Se monta en /etc/rabbitmq/conf.d/ (junto al
# 10-defaults.conf de la imagen, que solo manda los logs a la consola) y cada compose añade lo suyo.

# ── Solo TLS ──
# El 5672 (AMQP en claro) no escucha en ningún entorno: ni en desarrollo. Un cliente que no hable TLS no llega ni a
# mandar la contraseña
listeners.tcp = none
listeners.ssl.default = 5671
# El certificado `rabbitmq` de la CA interna (infra/ca/crear.py), montado de solo lectura en /run/tls
ssl_options.cacertfile = /run/tls/ca.crt
ssl_options.certfile = /run/tls/tls.crt
ssl_options.keyfile = /run/tls/tls.key
ssl_options.versions.1 = tlsv1.3
# TLS de servidor: el broker se identifica con su certificado y el cliente, dentro del TLS, con su usuario y su
# contraseña (SASL PLAIN). No se pide certificado de cliente (EXTERNAL): una contraseña por servicio se rota con
# las definiciones, sin volver a emitir certificados ni repartir claves
ssl_options.verify = verify_none
ssl_options.fail_if_no_peer_cert = false
ssl_options.honor_cipher_order = true
# PLAIN y nada más: AMQPLAIN (la variante antigua) y ANONYMOUS, fuera
auth_mechanisms.1 = PLAIN
# Con 0 no hay límite de tamaño de mensaje por encima del de RabbitMQ (16 MiB en la 4.x). Un encargo lleva los datos
# de un mes (decenas de KiB) y la respuesta, una referencia: 1 MiB es de sobra, y lo que pase de ahí es un error
max_message_size = 1048576

# ── La topología, los usuarios y sus permisos, como código ──
# Las definiciones (vhosts, usuarios con el hash de su contraseña, permisos, exchanges, colas, bindings y políticas)
# se cargan al arrancar. Las genera infra/rabbitmq/definiciones.py a partir de infra/rabbitmq/definitions.json (en el
# repositorio, sin contraseñas) y de la contraseña de cada servicio. Con definiciones, el broker NO crea el usuario
# guest ni el vhost por defecto
definitions.import_backend = local_filesystem
definitions.local.path = /etc/rabbitmq/definitions.json
```

- **`listeners.tcp = none`**: el 5672 no escucha. Un cliente que no hable TLS no llega ni a mandar la contraseña.
- **`ssl_options.verify = verify_none`** no es "no verificar": es el lado del **servidor**, y dice que el *broker* no pide certificado de cliente. Quien verifica (la CA y el nombre del *broker*) es el cliente, y los clientes se identifican **dentro** del TLS con su usuario y su contraseña.
- **Por qué PLAIN y no `EXTERNAL`** (el certificado de cliente como identidad): una contraseña por servicio se rota cambiando una definición, sin emitir certificados ni repartir claves. `EXTERNAL` sería la opción con una PKI que rote sola (§16).
- **`max_message_size`**: un encargo lleva los datos de un mes (decenas de KiB) y una respuesta, una referencia. 1 MiB es de sobra, y lo que pase de ahí es un error.
- **Las definiciones**, de un archivo: con ellas, el *broker* **no crea** el usuario `guest` ni el *vhost* por defecto (🔎 comprobado en su *log*: "*Will not seed default virtual host and user*").

### 2.2 Desarrollo: el panel por HTTPS, y ningún *plugin* más

En desarrollo hay panel, también por TLS (`https://localhost:15671`) y sin puerto en claro, para el usuario `monitor`:

```ini
# infra/rabbitmq/desarrollo.conf — lo que solo existe en desarrollo (módulo 122): el panel de RabbitMQ, también por TLS
# (https://localhost:15671, con la CA de desarrollo) y sin puerto en claro. Se entra con el usuario `monitor`
# (contraseña en infra/local/rabbitmq/contrasenas.env): etiqueta `monitoring` y permisos vacíos (^$) en los dos vhosts
# (sin una entrada de permisos, el panel ni siquiera le enseña el vhost). Ve colas, conexiones y mensajes por segundo,
# pero no puede publicar, leer mensajes, purgar ni cambiar nada (lo prueba un test).
# En producción no hay panel: se opera con rabbitmqctl dentro del contenedor (runbook).
management.ssl.port = 15671
management.ssl.cacertfile = /run/tls/ca.crt
management.ssl.certfile = /run/tls/tls.crt
management.ssl.keyfile = /run/tls/tls.key
management.ssl.versions.1 = tlsv1.3
```

Los *plugins*: en producción, ninguno; en desarrollo, solo el panel. 🔎 Las dos imágenes oficiales (`-alpine` y `-management-alpine`) traen `rabbitmq_prometheus` activado, escuchando en el 15692 **sin autenticación** (y la 4.2 no tiene una opción para autenticarlo): en la red interna, cualquiera leería los nombres de las colas, las conexiones y los usuarios. El archivo `enabled_plugins` propio lo deja fuera:

```text
%% infra/rabbitmq/plugins — los plugins del broker en producción (módulo 122): ninguno. La imagen trae
%% rabbitmq_prometheus activado, con su endpoint en claro y sin autenticación (15692): en la red interna, cualquiera
%% leería los nombres de las colas, las conexiones y los usuarios. La profundidad de las DLQ la mide cada servicio por
%% su conexión autenticada (gastos.mensajeria.mensajes)
[].
```

```text
%% infra/rabbitmq/plugins.desarrollo — en desarrollo, solo el panel (desarrollo.conf: por TLS, con el usuario monitor).
%% Sin rabbitmq_prometheus, como en producción (infra/rabbitmq/plugins)
[rabbitmq_management].
```

La profundidad de las DLQ, que es lo que se quería medir, la mide cada servicio por su conexión autenticada (§6.8 y §8.5).

### 2.3 El certificado `rabbitmq`, de la CA del 120

`crear.py` gana el perfil `rabbitmq`, solo de servidor (los clientes no se identifican con certificado: usan usuario y contraseña), y sale con los demás. El test de la CA, con su fila y en la lista de lo que se emite:

```diff
diff --git a/infra/ca/crear.py b/infra/ca/crear.py
--- a/infra/ca/crear.py
+++ b/infra/ca/crear.py
@@ -24,8 +24,8 @@ clave nueva. La CA dura 5 años; cambiarla sin cortes es el ejercicio 2 (dos CA
 
 Claves EC P-256 (ECDSA con SHA-256), también la de la CA: con la misma seguridad que RSA de 3072 bits, la clave ocupa
 unos 240 bytes y el certificado unos 750 (caben de sobra en un parámetro de SSM de 4 KB), la firma del handshake es más
-rápida y la admiten todos los que la van a usar (gRPC con BoringSSL, Python con OpenSSL, httpx y Java en el
-broker de Kafka). RSA solo haría falta para un cliente antiguo que no tuviera ECDSA.
+rápida y la admiten todos los que la van a usar (gRPC con BoringSSL, Python con OpenSSL, httpx, y Java y Erlang en
+los brokers de Kafka y RabbitMQ). RSA solo haría falta para un cliente antiguo que no tuviera ECDSA.
 
 Lo que sale, por servicio, en <salida>/<unidad>/ (el mismo reparto que en la EC2, infra/aws/desplegar-desde-ssm.sh):
     ca.crt   el certificado (o los certificados) de la CA en los que confía
@@ -80,6 +80,9 @@ SERVICIOS: dict[str, Perfil] = {
         # Los que reciben llamadas internas: solo serverAuth (con su certificado no pueden hacerse pasar por un cliente)
         Perfil("maquetador", "maquetador", ("maquetador",), frozenset({SERVIDOR})),
         Perfil("estadisticas-interno", "estadisticas", ("estadisticas-interno",), frozenset({SERVIDOR})),
+        # Módulo 122: el broker de RabbitMQ. Solo servidor: los clientes se identifican con usuario y contraseña (SASL
+        # PLAIN dentro del TLS, infra/rabbitmq/rabbitmq.conf), no con certificado
+        Perfil("rabbitmq", "rabbitmq", ("rabbitmq",), frozenset({SERVIDOR})),
         # Módulo 121: el broker de Kafka. Servidor para los clientes (SASL_SSL) y también cliente: en KRaft, el broker se
         # conecta a su propio controller y a su listener entre brokers con mTLS (infra/kafka/broker.env)
         Perfil("kafka", "kafka", ("kafka",), frozenset({SERVIDOR, CLIENTE})),
```

```diff
diff --git a/backend/core/tests/test_ca.py b/backend/core/tests/test_ca.py
--- a/backend/core/tests/test_ca.py
+++ b/backend/core/tests/test_ca.py
@@ -40,6 +40,7 @@ def test_la_ca_solo_firma_certificados_finales():
         ("gastos-backend", {ExtendedKeyUsageOID.CLIENT_AUTH}, ["gastos-backend"]),
         ("maquetador", {ExtendedKeyUsageOID.SERVER_AUTH}, ["maquetador"]),
         ("estadisticas-interno", {ExtendedKeyUsageOID.SERVER_AUTH}, ["estadisticas-interno"]),
+        ("rabbitmq", {ExtendedKeyUsageOID.SERVER_AUTH}, ["rabbitmq"]),
         # Módulo 121: el broker también es cliente (de su controller, con mTLS)
         ("kafka", {ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH}, ["kafka"]),
     ],
@@ -86,7 +87,7 @@ def test_cada_emision_lleva_una_clave_nueva():
 
 
 def test_los_servicios_que_se_emiten():
-    todos = ["gastos-backend", "maquetador", "estadisticas-interno", "kafka"]
+    todos = ["gastos-backend", "maquetador", "estadisticas-interno", "rabbitmq", "kafka"]
     assert [p.identidad for p in ca.perfiles(None)] == todos
     assert [p.identidad for p in ca.perfiles(["maquetador"])] == ["maquetador"]  # --servicio: solo estos
     with pytest.raises(SystemExit, match="Servicio desconocido: otro"):
@@ -107,7 +108,7 @@ def test_los_archivos_y_sus_permisos(tmp_path):
     )
     salida = tmp_path / "tls"
     ca.guardar([ca.emitir(autoridad, p) for p in ca.perfiles(None)], ca.pem_certificado(autoridad.certificado), salida)
-    assert sorted(d.name for d in salida.iterdir()) == ["backend", "estadisticas", "kafka", "maquetador"]
+    assert sorted(d.name for d in salida.iterdir()) == ["backend", "estadisticas", "kafka", "maquetador", "rabbitmq"]
     assert _modo(salida) == 0o700  # en el equipo, nadie más llega a las claves…
     for d in salida.iterdir():  # …y dentro, legibles para el uid del contenedor que las monta
         assert _modo(d) == 0o755 and {_modo(d / n) for n in ("ca.crt", "tls.crt", "tls.key")} == {0o644}
@@ -142,6 +143,7 @@ def test_emitir_con_la_clave_por_la_entrada_estandar(tmp_path, monkeypatch, caps
         "estadisticas",
         "kafka",
         "maquetador",
+        "rabbitmq",
     ]
     c = x509.load_pem_x509_certificate((tmp_path / "out" / "maquetador" / "tls.crt").read_bytes())
     assert "localhost" not in str(_ext(c, x509.SubjectAlternativeName).value)  # producción: solo su nombre
```

### 2.4 El *broker* de desarrollo: `compose.yaml`

El de desarrollo es el **mismo** *broker* que el de producción: `rabbitmq.conf`, el certificado de la CA de desarrollo y las definiciones de desarrollo (con sus contraseñas, fuera del repositorio). El CI arranca este mismo servicio (§11):

```diff
diff --git a/compose.yaml b/compose.yaml
--- a/compose.yaml
+++ b/compose.yaml
@@ -19,14 +19,35 @@ services:
     image: redis:7-alpine
     ports: ["6379:6379"]
 
+  # Módulo 122: el broker de Celery y de los comandos entre servicios, con la seguridad de producción: solo TLS (5671,
+  # el certificado de la CA de desarrollo), un usuario por servicio con sus permisos y sin guest. Las definiciones
+  # (topología, usuarios y hashes de sus contraseñas) y el certificado salen de `uv run infra/rabbitmq/definiciones.py
+  # desarrollo` y `uv run infra/ca/crear.py desarrollo` (el postCreateCommand), fuera del repositorio. Por eso no está en
+  # los runServices del Dev Container (arrancan antes del postCreateCommand): docker compose up -d rabbitmq, en el Mac
+  # Panel: https://localhost:15671, con el usuario monitor (solo lectura)
   rabbitmq:
     image: rabbitmq:4.2-management-alpine
-    ports: ["5672:5672", "15672:15672"] # 15672: panel web (guest/guest)
-    environment:
-      # El nombre del nodo, fijo. RabbitMQ guarda sus datos en /var/lib/rabbitmq/mnesia/<nodo>, y el nodo se llama
-      # por defecto como el hostname del contenedor, que cambia cada vez que Compose lo recrea: con otro nombre, el
-      # broker arrancaría vacío (sin las colas ni los mensajes pendientes) aunque Compose le deje el mismo volumen
+    ports: ["127.0.0.1:5671:5671", "127.0.0.1:15671:15671"] # solo desde este equipo; el 5672 no existe
+    environment: &rabbitmq-entorno
+      # El nombre del nodo, fijo: los datos (/var/lib/rabbitmq/mnesia/<nodo>) no dependen del hostname del contenedor,
+      # que cambia cada vez que se recrea. Y la distribución de Erlang (el puerto que usa rabbitmqctl, protegido solo
+      # por la cookie), solo en 127.0.0.1 del contenedor: rabbitmqctl se usa desde dentro (docker compose exec)
       RABBITMQ_NODENAME: rabbit@localhost
+      ERL_EPMD_ADDRESS: 127.0.0.1
+      RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS: -kernel inet_dist_use_interface {127,0,0,1}
+    volumes:
+      - rabbitdata:/var/lib/rabbitmq
+      - ./infra/rabbitmq/rabbitmq.conf:/etc/rabbitmq/conf.d/20-gastos.conf:ro
+      - ./infra/rabbitmq/desarrollo.conf:/etc/rabbitmq/conf.d/30-desarrollo.conf:ro
+      - ./infra/rabbitmq/plugins.desarrollo:/etc/rabbitmq/enabled_plugins:ro
+      - ./infra/local/rabbitmq/definitions.json:/etc/rabbitmq/definitions.json:ro
+      - ./infra/local/ca/rabbitmq:/run/tls:ro # su certificado (CN=rabbitmq; SAN rabbitmq, localhost y 127.0.0.1) y la CA
+    healthcheck:
+      # Con el usuario del broker: rabbitmq-diagnostics como root, si llega antes que el broker, crea la cookie de
+      # Erlang como root y el broker ya no la puede leer (no arranca: «.erlang.cookie: eacces»)
+      test: ["CMD", "su-exec", "rabbitmq", "rabbitmq-diagnostics", "-q", "check_port_listener", "5671"]
+      interval: 5s
+      retries: 20
 
   s3:
     image: rustfs/rustfs:1.0.0 # S3 local (MinIO ya no publica imágenes: módulo 00)
@@ -53,3 +74,4 @@ services:
 volumes:
   pgdata:
   s3data:
+  rabbitdata: # módulo 122: las colas duraderas sobreviven también a docker compose down
```

- **Solo en el 127.0.0.1 de tu equipo** (5671 y el panel en 15671). El 5672 no existe.
- **El nombre del nodo, fijo** (`rabbit@localhost`, el del 64), y sus datos en un volumen con nombre, `rabbitdata`. Con el nombre fijo, las colas duraderas sobreviven a recrear el contenedor; con el volumen, también a un `docker compose down`. Sin él, los datos quedan en el volumen que la imagen crea para cada contenedor, y tras un `down` el siguiente `up` empieza con otro, vacío (🔎 comprobado con `rabbitmq:4.2-management-alpine`).
- **La distribución de Erlang, solo en 127.0.0.1** del contenedor (`ERL_EPMD_ADDRESS` y `inet_dist_use_interface`). Es el puerto que usa `rabbitmqctl`, protegido solo por la *cookie* de Erlang, y quien tenga esa *cookie* puede todo. Se opera desde dentro (`docker compose exec`); desde otro contenedor, el 25672 y el 4369 dan `Connection refused` (§10.5).
- **El *healthcheck* con `su-exec rabbitmq`.** 🔎 Un `rabbitmq-diagnostics` como *root* que llega antes que el *broker* crea `/var/lib/rabbitmq/.erlang.cookie` como *root*, y el *broker* ya no puede leerla: no arranca (`.erlang.cookie: eacces`).

En el Dev Container, el reenvío de puertos pasa a los de TLS:

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -16,7 +16,7 @@ services:
       # compose.eventos.yaml (kafka, módulo 85) responden cuando los arrancas; mientras, la conexión se corta. El 9095,
       # el listener OAUTH de Kafka del ejercicio 1 del 121 (compose.kafka-oauth.yaml), solo si lo arrancas
       REENVIOS: >-
-        5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
+        5432:db:5432 6379:redis:6379 5671:rabbitmq:5671 15671:rabbitmq:15671 9000:s3:9000 9001:s3:9001
         1025:mailpit:1025 8025:mailpit:8025 8089:oidc:8080 4317:collector:4317 4318:collector:4318 9092:kafka:9092
         9095:kafka:9095
     command: ["reenviar-puertos"] # los reenvíos y a esperar: uvicorn, ng serve… los lanzas tú en la terminal
```

Y `rabbitmq` sale de los `runServices` del Dev Container (§11.1): monta su certificado y sus definiciones, que crea el `postCreateCommand`, y Compose arranca los `runServices` **antes**. Si Docker monta un archivo que aún no existe, crea una **carpeta** en su sitio, y el *broker* no arranca. Se arranca a mano desde el Mac, como Kafka. El orden, la primera vez:

1. Dentro de `dev`, **antes** de reconstruir: `uv run infra/ca/crear.py desarrollo && uv run infra/rabbitmq/definiciones.py desarrollo` (crean `infra/local/ca/rabbitmq/` y `infra/local/rabbitmq/definitions.json`).
2. **Dev Containers: Rebuild Container** (en la paleta de VS Code). Sin esto, los reenvíos siguen en el 5672, dentro de `dev` no hay nada en `localhost:5671` y Celery no conecta.
3. En la terminal del Mac: `docker compose up -d rabbitmq`.

Si arrancaste el *broker* antes del paso 1, Docker habrá dejado `infra/local/rabbitmq/definitions.json` como carpeta vacía: `definiciones.py desarrollo` la quita (lo avisa) y escribe el archivo, y después `docker compose up -d --force-recreate rabbitmq`.

## 3. La topología, los usuarios y sus permisos, como código

### 3.1 `infra/rabbitmq/definitions.json`

Las ***definitions*** son el formato nativo de RabbitMQ para exportar e importar un *broker* entero: *vhosts*, usuarios, permisos, *exchanges*, colas, *bindings* y políticas. Gastos lo usa al revés: el archivo del repositorio **es** el estado deseado, y el *broker* lo carga al arrancar. Sin contraseñas (el `password_hash` va vacío):

```jsonc
{
  "rabbit_version": "4.2.9",
  "vhosts": [
    {
      "name": "/",
      "description": "Celery: las tareas internas de Django",
      "metadata": {
        "description": "Celery: las tareas internas de Django",
        "tags": []
      }
    },
    {
      "name": "/servicios",
      "description": "Mensajes entre servicios",
      "metadata": {
        "description": "Mensajes entre servicios",
        "tags": []
      }
    }
  ],
  "users": [
    {
      "name": "gastos-celery",
      "password_hash": "",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": [],
      "limits": {}
    },
    {
      "name": "gastos-comandos",
      "password_hash": "",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": [],
      "limits": {}
    },
    {
      "name": "gastos-respuestas",
      "password_hash": "",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": [],
      "limits": {}
    },
    {
      "name": "maquetador",
      "password_hash": "",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": [],
      "limits": {}
    },
    {
      "name": "monitor",
      "password_hash": "",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": [
        "monitoring"
      ],
      "limits": {}
    }
  ],
  "permissions": [
    {
      "user": "gastos-celery",
      "vhost": "/",
      "configure": "^(default|ocr|asistente|celeryev|celery\\.pidbox|reply\\.celery\\.pidbox)$|^celeryev\\..+$|^.+\\.celery\\.pidbox$",
      "write": "^(default|ocr|asistente|celeryev|celery\\.pidbox|reply\\.celery\\.pidbox)$|^celeryev\\..+$|^.+\\.celery\\.pidbox$|^amq\\.default$",
      "read": "^(default|ocr|asistente|celeryev|celery\\.pidbox|reply\\.celery\\.pidbox)$|^celeryev\\..+$|^.+\\.celery\\.pidbox$"
    },
    {
      "user": "gastos-comandos",
      "vhost": "/servicios",
      "configure": "^$",
      "write": "^maquetador\\.encargos$",
      "read": "^$"
    },
    {
      "user": "gastos-respuestas",
      "vhost": "/servicios",
      "configure": "^$",
      "write": "^$",
      "read": "^gastos\\.informes\\.respuestas(\\.dlq)?$"
    },
    {
      "user": "maquetador",
      "vhost": "/servicios",
      "configure": "^$",
      "write": "^(gastos\\.informes\\.respuestas|maquetador\\.reintentos)$",
      "read": "^maquetador\\.encargos(\\.dlq)?$"
    },
    {
      "user": "monitor",
      "vhost": "/",
      "configure": "^$",
      "write": "^$",
      "read": "^$"
    },
    {
      "user": "monitor",
      "vhost": "/servicios",
      "configure": "^$",
      "write": "^$",
      "read": "^$"
    }
  ],
  "topic_permissions": [],
  "parameters": [],
  "global_parameters": [],
  "policies": [
    {
      "vhost": "/servicios",
      "name": "encargos",
      "pattern": "^maquetador\\.encargos$",
      "apply-to": "queues",
      "priority": 10,
      "definition": {
        "dead-letter-exchange": "maquetador.encargos.dlx",
        "delivery-limit": 5
      }
    },
    {
      "vhost": "/servicios",
      "name": "encargos-espera-5s",
      "pattern": "^maquetador\\.encargos\\.espera\\.5s$",
      "apply-to": "queues",
      "priority": 10,
      "definition": {
        "message-ttl": 5000,
        "dead-letter-exchange": "maquetador.encargos",
        "dead-letter-routing-key": "maquetador.encargos"
      }
    },
    {
      "vhost": "/servicios",
      "name": "encargos-espera-30s",
      "pattern": "^maquetador\\.encargos\\.espera\\.30s$",
      "apply-to": "queues",
      "priority": 10,
      "definition": {
        "message-ttl": 30000,
        "dead-letter-exchange": "maquetador.encargos",
        "dead-letter-routing-key": "maquetador.encargos"
      }
    },
    {
      "vhost": "/servicios",
      "name": "encargos-espera-5m",
      "pattern": "^maquetador\\.encargos\\.espera\\.5m$",
      "apply-to": "queues",
      "priority": 10,
      "definition": {
        "message-ttl": 300000,
        "dead-letter-exchange": "maquetador.encargos",
        "dead-letter-routing-key": "maquetador.encargos"
      }
    },
    {
      "vhost": "/servicios",
      "name": "respuestas",
      "pattern": "^gastos\\.informes\\.respuestas$",
      "apply-to": "queues",
      "priority": 10,
      "definition": {
        "dead-letter-exchange": "gastos.informes.respuestas.dlx",
        "delivery-limit": 5
      }
    }
  ],
  "queues": [
    {
      "name": "maquetador.encargos",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "maquetador.encargos.espera.5s",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "maquetador.encargos.espera.30s",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "maquetador.encargos.espera.5m",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "maquetador.encargos.dlq",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "gastos.informes.respuestas",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    },
    {
      "name": "gastos.informes.respuestas.dlq",
      "vhost": "/servicios",
      "durable": true,
      "auto_delete": false,
      "arguments": {
        "x-queue-type": "quorum"
      }
    }
  ],
  "exchanges": [
    {
      "name": "maquetador.encargos",
      "vhost": "/servicios",
      "type": "direct",
      "durable": true,
      "auto_delete": false,
      "internal": false,
      "arguments": {}
    },
    {
      "name": "maquetador.reintentos",
      "vhost": "/servicios",
      "type": "direct",
      "durable": true,
      "auto_delete": false,
      "internal": false,
      "arguments": {}
    },
    {
      "name": "maquetador.encargos.dlx",
      "vhost": "/servicios",
      "type": "fanout",
      "durable": true,
      "auto_delete": false,
      "internal": false,
      "arguments": {}
    },
    {
      "name": "gastos.informes.respuestas",
      "vhost": "/servicios",
      "type": "direct",
      "durable": true,
      "auto_delete": false,
      "internal": false,
      "arguments": {}
    },
    {
      "name": "gastos.informes.respuestas.dlx",
      "vhost": "/servicios",
      "type": "fanout",
      "durable": true,
      "auto_delete": false,
      "internal": false,
      "arguments": {}
    }
  ],
  "bindings": [
    {
      "source": "maquetador.encargos",
      "vhost": "/servicios",
      "destination": "maquetador.encargos",
      "destination_type": "queue",
      "routing_key": "maquetador.encargos",
      "arguments": {}
    },
    {
      "source": "maquetador.reintentos",
      "vhost": "/servicios",
      "destination": "maquetador.encargos.espera.5s",
      "destination_type": "queue",
      "routing_key": "5s",
      "arguments": {}
    },
    {
      "source": "maquetador.reintentos",
      "vhost": "/servicios",
      "destination": "maquetador.encargos.espera.30s",
      "destination_type": "queue",
      "routing_key": "30s",
      "arguments": {}
    },
    {
      "source": "maquetador.reintentos",
      "vhost": "/servicios",
      "destination": "maquetador.encargos.espera.5m",
      "destination_type": "queue",
      "routing_key": "5m",
      "arguments": {}
    },
    {
      "source": "maquetador.encargos.dlx",
      "vhost": "/servicios",
      "destination": "maquetador.encargos.dlq",
      "destination_type": "queue",
      "routing_key": "",
      "arguments": {}
    },
    {
      "source": "gastos.informes.respuestas",
      "vhost": "/servicios",
      "destination": "gastos.informes.respuestas",
      "destination_type": "queue",
      "routing_key": "gastos.informes.respuestas",
      "arguments": {}
    },
    {
      "source": "gastos.informes.respuestas.dlx",
      "vhost": "/servicios",
      "destination": "gastos.informes.respuestas.dlq",
      "destination_type": "queue",
      "routing_key": "",
      "arguments": {}
    }
  ]
}
```

Lo que hay que saber leer:

- **Dos *vhosts***: `/` para Celery y `/servicios` para los mensajes entre servicios (§0).
- **Los permisos de Celery** salen de lo que declara un *worker* de verdad (con `celery inspect ping`): sus colas (`default`, `ocr`, `asistente`), las de control (`celery.pidbox`, `celeryev…`) y **`amq.default`** en `write`. Solo existen en el *vhost* `/`, donde no hay nada más.
- **`configure ^$`** en los cuatro usuarios de `/servicios`: ninguno declara ni borra.
- **`monitor`** (solo en desarrollo) tiene una entrada `^$ ^$ ^$` en cada *vhost*. 🔎 Sin ninguna entrada, el panel ni siquiera le enseña el *vhost* (`/api/queues` devuelve `[]`); con ella, ve las colas y los mensajes por segundo, pero leer un mensaje da 401.
- **Siete *quorum queues***: la de encargos, sus tres colas de espera, su DLQ, la de respuestas y su DLQ. Las opciones de cada cola (DLX, `delivery-limit`, TTL) van en **políticas** y no en sus argumentos: una política se cambia en caliente, y un argumento de una cola obliga a borrarla y crearla otra vez.
- **El circuito de los reintentos** (26): `maquetador.reintentos` (*direct*) lleva cada copia a su cola de espera por la *routing key* (`5s`, `30s`, `5m`); la política de cada una le da su TTL y, al caducar, la devuelve a `maquetador.encargos` por su *dead-letter exchange*.
- **Los DLX son `fanout`**: lo que llega, a su DLQ, con la clave que traiga.

### 3.2 `infra/rabbitmq/definiciones.py`: los *hashes*

El archivo del repositorio no tiene contraseñas, y el *broker* necesita un `password_hash` por usuario. Este *script* (PEP 723, solo la biblioteca estándar: en la EC2 corre con el `python3` del sistema) lo pone:

```python
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""infra/rabbitmq/definiciones.py — los usuarios de RabbitMQ con sus contraseñas, sobre la topología del repositorio
(módulo 122)

    uv run infra/rabbitmq/definiciones.py desarrollo     # contraseñas de desarrollo (las que falten), las definiciones
                                                         # con sus hashes y el .env de cada pieza → infra/local/rabbitmq/
    python3 definiciones.py generar --salida rabbitmq/definitions.json   # producción (desplegar-desde-ssm.sh), con
                                                         # la contraseña de cada usuario en RABBITMQ_CONTRASENA_<USUARIO>

infra/rabbitmq/definitions.json es la topología COMO CÓDIGO, en el formato de definiciones de RabbitMQ: los vhosts,
los usuarios (sin contraseña), sus permisos, los exchanges, las colas, sus bindings y las políticas. El broker la carga
al arrancar (rabbitmq.conf). Ningún servicio declara ni borra nada (`configure ^$`): la topología es infraestructura y
cambia con un commit, no con un despliegue de un servicio.

Este script rellena el `password_hash` de cada usuario: SHA-256 con una sal de 4 bytes, el formato de
rabbit_password_hashing_sha256. El broker guarda solo eso: ni el archivo ni el broker tienen la contraseña. Un usuario
sin contraseña en el entorno no se crea, ni sus permisos (en producción no está `monitor`: no hay panel).

Solo la biblioteca estándar: en la EC2 corre con el python3 del sistema. Las contraseñas no pasan por argv (se verían
en `ps`), sino por el entorno.
"""

from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
TOPOLOGIA = AQUI / "definitions.json"
DESARROLLO = RAIZ / "infra" / "local" / "rabbitmq"  # en .gitignore
SERVICIOS = "/servicios"  # el vhost de los mensajes entre servicios; Celery tiene el suyo, "/"

# El .env de cada pieza de desarrollo: qué usuario y con qué variables lo lee. En producción, las mismas variables
# llegan a cada contenedor por su .env (infra/aws/desplegar-desde-ssm.sh)
PIEZAS = {
    "celery.env": ("gastos-celery", "CELERY_RABBITMQ"),  # todos los procesos de Django (Celery)
    "relay.env": ("gastos-comandos", "RABBITMQ_COMANDOS"),  # el relay del outbox: publica los encargos
    "respuestas.env": ("gastos-respuestas", "RABBITMQ_RESPUESTAS"),  # escuchar_respuestas_maquetador
    "maquetador.env": ("maquetador", "MAQUETADOR_RABBITMQ"),  # el maquetador (python -m maquetador.cola)
}


def variable(usuario: str) -> str:
    """RABBITMQ_CONTRASENA_GASTOS_CELERY…: de dónde lee `generar` la contraseña de cada usuario."""
    return "RABBITMQ_CONTRASENA_" + usuario.upper().replace("-", "_")


def topologia() -> dict:
    return json.loads(TOPOLOGIA.read_text())


def usuarios(defs: dict) -> list[str]:
    return [u["name"] for u in defs["users"]]


def hash_de(contrasena: str, sal: bytes | None = None) -> str:
    """rabbit_password_hashing_sha256: base64(sal + SHA-256(sal + contraseña)), con 4 bytes de sal."""
    sal = secrets.token_bytes(4) if sal is None else sal
    return base64.b64encode(sal + hashlib.sha256(sal + contrasena.encode()).digest()).decode()


def con_contrasenas(defs: dict, contrasenas: dict[str, str]) -> dict:
    """Las definiciones con el hash de cada contraseña. Los usuarios sin contraseña, fuera (y sus permisos)."""
    resultado = copy.deepcopy(defs)
    resultado["users"] = [
        {**u, "password_hash": hash_de(contrasenas[u["name"]])} for u in defs["users"] if contrasenas.get(u["name"])
    ]
    presentes = {u["name"] for u in resultado["users"]}
    resultado["permissions"] = [p for p in defs["permissions"] if p["user"] in presentes]
    return resultado


def con_vhost(defs: dict, nuevo: str, de: str = SERVICIOS) -> dict:
    """Las mismas definiciones del vhost `de` en otro vhost (los tests: cada uno en el suyo, de usar y tirar). Solo lo
    de ese vhost: ni el de Celery ni los usuarios (los permisos sí, en el vhost nuevo)."""
    resultado = {k: [] for k in ("vhosts", "permissions", "policies", "queues", "exchanges", "bindings")}
    resultado["vhosts"] = [{"name": nuevo}]
    for clave in ("permissions", "policies", "queues", "exchanges", "bindings"):
        resultado[clave] = [{**o, "vhost": nuevo} for o in defs[clave] if o["vhost"] == de]
    return resultado


def leer_env(ruta: Path) -> dict[str, str]:
    valores = {}
    if ruta.is_file():
        for linea in ruta.read_text().splitlines():
            if linea.strip() and not linea.lstrip().startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                valores[clave.strip()] = valor.strip()
    return valores


def _escribir(ruta: Path, contenido: str) -> None:
    """0600 desde que nace (y se reemplaza de golpe): ni un instante legible para otros usuarios del equipo."""
    temporal = ruta.with_name(f".{ruta.name}.nuevo")
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(contenido)
    os.chmod(temporal, 0o600)
    os.replace(temporal, ruta)


def nueva_contrasena() -> str:
    return secrets.token_urlsafe(24)  # 32 caracteres [A-Za-z0-9_-]: sin nada que escapar en una URL amqps://


def desarrollo(directorio: Path = DESARROLLO) -> dict[str, str]:
    """Las contraseñas que falten (las que hay no cambian), las definiciones con sus hashes y el .env de cada pieza."""
    directorio.mkdir(parents=True, exist_ok=True)
    os.chmod(directorio, 0o700)
    archivo = directorio / "contrasenas.env"
    contrasenas = {u: v for u, v in leer_env(archivo).items() if v}
    definiciones = directorio / "definitions.json"
    if definiciones.is_dir():
        # El broker arrancó antes que esto: Docker monta un archivo que no existe creando una CARPETA en su sitio. Vacía,
        # no hay nada que perder (si no lo está, rmdir falla y no se toca)
        print(f"{definiciones} era una carpeta (la crea Docker si rabbitmq arranca antes): la quito", file=sys.stderr)
        definiciones.rmdir()
    defs = topologia()
    for u in usuarios(defs):
        contrasenas.setdefault(u, nueva_contrasena())
    _escribir(archivo, "".join(f"{u}={contrasenas[u]}\n" for u in usuarios(defs)))
    _escribir(definiciones, json.dumps(con_contrasenas(defs, contrasenas), indent=2) + "\n")
    # El broker lee las definiciones con su usuario (otro uid): el archivo, legible dentro del 0700
    os.chmod(definiciones, 0o644)
    for nombre, (usuario, prefijo) in PIEZAS.items():
        _escribir(directorio / nombre, f"{prefijo}_USUARIO={usuario}\n{prefijo}_CONTRASENA={contrasenas[usuario]}\n")
    return contrasenas


def generar(salida: Path, entorno: dict[str, str] | None = None) -> list[str]:
    """Las definiciones de producción, con las contraseñas de RABBITMQ_CONTRASENA_<USUARIO>. Devuelve los usuarios."""
    entorno = os.environ if entorno is None else entorno
    defs = topologia()
    contrasenas = {u: entorno.get(variable(u), "") for u in usuarios(defs)}
    resultado = con_contrasenas(defs, contrasenas)
    salida.parent.mkdir(parents=True, exist_ok=True)
    _escribir(salida, json.dumps(resultado, indent=2) + "\n")
    os.chmod(salida, 0o644)  # lo lee el broker (otro uid); el directorio que lo contiene es 0700
    return [u["name"] for u in resultado["users"]]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Las definiciones de RabbitMQ con las contraseñas (módulo 122)")
    ordenes = p.add_subparsers(dest="orden", required=True)
    ordenes.add_parser("desarrollo", help="contraseñas y definiciones de desarrollo en infra/local/rabbitmq/")
    g = ordenes.add_parser("generar", help="definiciones con las contraseñas de RABBITMQ_CONTRASENA_<USUARIO>")
    g.add_argument("--salida", required=True)
    g.add_argument("--exigir", action="append", default=[], help="usuario que tiene que estar (repetible)")
    args = p.parse_args(argv)
    if args.orden == "desarrollo":
        desarrollo()
        print(f"Definiciones y contraseñas de desarrollo en {DESARROLLO.relative_to(RAIZ)}/ (sin enseñar ninguna)")
        return 0
    presentes = generar(Path(args.salida))
    if faltan := sorted(set(args.exigir) - set(presentes)):
        print(f"❌ Sin contraseña: {', '.join(faltan)} ({', '.join(variable(u) for u in faltan)})", file=sys.stderr)
        return 1
    print(f"{args.salida}: {', '.join(presentes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- **`hash_de`** es el formato de `rabbit_password_hashing_sha256`: `base64(sal + SHA-256(sal + contraseña))`, con 4 bytes de sal. Un test lo comprueba byte a byte (§12.3). Ni el archivo ni el *broker* tienen la contraseña.
- **Si `definitions.json` es una carpeta vacía** (la que deja Docker si el *broker* arranca antes, §2.4), `desarrollo` la quita con `rmdir`, que falla y no toca nada si no está vacía.
- **`desarrollo`** genera las contraseñas que falten (32 caracteres; **las que hay no cambian**), escribe las definiciones con sus *hashes* y un `.env` por pieza, con su usuario y su contraseña. Todo en 0600, en un directorio 0700, salvo `definitions.json`, que es 0644 porque lo lee el *broker* con su usuario (otro uid), y ese archivo solo tiene *hashes*.
- **`generar`** (producción) lee la contraseña de cada usuario de **su variable de entorno** (`RABBITMQ_CONTRASENA_<USUARIO>`), nunca de la línea de órdenes (se vería en `ps`). Un usuario sin contraseña no se crea, ni sus permisos: en producción no hay `monitor`. Con `--exigir`, falta una y no hay despliegue.
- **`con_vhost`** copia la topología de `/servicios` a otro *vhost*: lo usan los tests, cada uno en el suyo (§12.1).

Las contraseñas de desarrollo, fuera del repositorio:

```diff
diff --git a/.gitignore b/.gitignore
index e3da520..2ce9efb 100644
--- a/.gitignore
+++ b/.gitignore
@@ -6,3 +6,5 @@ __pycache__/
 infra/local/ca/
 # Módulo 121: las contraseñas de Kafka de desarrollo (uv run infra/kafka/aprovisionar.py desarrollo)
 infra/local/kafka/
+# Módulo 122: las contraseñas y las definiciones (con sus hashes) de RabbitMQ de desarrollo (uv run infra/rabbitmq/definiciones.py desarrollo)
+infra/local/rabbitmq/
```
## 4. La conexión de Django, y Celery en su *vhost*

### 4.1 `core/infrastructure/rabbitmq/conexion.py`

Los tres clientes de RabbitMQ de Django (Celery, el *relay* y el consumidor de respuestas) se conectan igual: `amqps://`, **solo nuestra CA**, el nombre del *broker* comprobado y el usuario de **su** proceso. Va en `core` porque lo usan `eventos`, `informes` y la configuración:

```python
# core/infrastructure/rabbitmq/conexion.py — la conexión a RabbitMQ de cada proceso de Django (módulo 122)
#
# TLS con solo nuestra CA y el nombre del broker comprobado, y dentro del TLS el usuario y la contraseña del proceso
# (SASL PLAIN). Nadie se conecta en claro (el broker no escucha en el 5672) ni sin credenciales. La usan Celery (su
# usuario en el vhost "/", config/settings/base.py), el relay del outbox (gastos-comandos) y quien escucha las
# respuestas del maquetador (gastos-respuestas), cada uno con lo suyo en /servicios.
#
# Sin Django al importar: config/settings/base.py usa opciones_tls() para Celery.
from pathlib import Path
from urllib.parse import quote

SERVICIOS = "/servicios"  # el vhost de los mensajes entre servicios (infra/rabbitmq/definitions.json)


def opciones_tls(ca: str | Path, servidor: str) -> dict:
    """El `ssl` de py-amqp (lo que usan kombu y Celery): un contexto con SOLO nuestra CA (sin las del sistema: un
    certificado de una CA pública para «rabbitmq» no vale) y el nombre del broker comprobado contra su SAN.

    🔎 Con `ssl=True`, py-amqp confía en las CA del sistema; y con {"context": {...}}, si no se le pasa
    check_hostname=True, lo deja en None (no comprueba el nombre), aunque create_default_context lo traiga activado."""
    return {"context": {"cafile": str(ca), "check_hostname": True}, "server_hostname": servidor}


def url(usuario: str, contrasena: str, servidor: str, puerto: int, vhost: str) -> str:
    """amqps://… con el usuario y la contraseña escapados (una contraseña con «/» o «@» rompería la URL)."""
    return f"amqps://{quote(usuario, safe='')}:{quote(contrasena, safe='')}@{servidor}:{puerto}/{quote(vhost, safe='')}"


def conexion(usuario: str, contrasena: str, *, vhost: str = SERVICIOS, variables: str = "", timeout: float = 10):
    """Una kombu.Connection a /servicios con el usuario del proceso. Sin usuario, contraseña o CA no hay conexión:
    ImproperlyConfigured (el proceso no arranca)."""
    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured
    from kombu import Connection

    if not usuario or not contrasena:
        raise ImproperlyConfigured(
            f"RabbitMQ: faltan {variables or 'el usuario y la contraseña'} "
            "(en desarrollo, uv run infra/rabbitmq/definiciones.py desarrollo)"
        )
    ca = Path(settings.RABBITMQ_CA)
    if not ca.is_file():
        raise ImproperlyConfigured(f"RABBITMQ_CA={ca}: no existe (el certificado de la CA interna, módulo 120)")
    return Connection(
        url(usuario, contrasena, settings.RABBITMQ_HOST, settings.RABBITMQ_PUERTO, vhost),
        ssl=opciones_tls(ca, settings.RABBITMQ_HOST),
        connect_timeout=timeout,
        # Publisher confirms en todos los canales: basic_publish espera a que el broker diga que lo tiene (en una
        # quorum queue: en disco). Un nack (o un mensaje sin cola, con mandatory) es una excepción, no un silencio
        transport_options={"confirm_publish": True},
        heartbeat=30,
    )
```

- **`opciones_tls`** es el `ssl` de py-amqp, la librería de AMQP debajo de kombu y de Celery. 🔎 Con `ssl=True`, py-amqp confía en las CA **del sistema**: un certificado de una CA pública para "rabbitmq" valdría. Y con `{"context": {...}}`, si no se le pasa `check_hostname=True`, lo deja en `None` y **no comprueba el nombre**, aunque `create_default_context` lo traiga activado. Las dos cosas, explícitas.
- **`url`** escapa el usuario, la contraseña y el *vhost*: `/servicios` va como `%2Fservicios`, y una contraseña con `/` o `@` rompería la URL.
- **`conexion`** lanza `ImproperlyConfigured` sin usuario, contraseña o CA: el proceso no arranca, en lugar de conectarse "como sea" y fallar más tarde.
- **`confirm_publish`** en todos los canales de esa conexión: cada `publish()` espera el *confirm* del *broker*. 🔎 Un `confirm_select()` a mano en el canal no basta: kombu no esperaría, y el error de canal (un 403, un 406) llegaría en la operación siguiente.
- **`heartbeat=30`**: una conexión que se muere sin cerrarse (la red, el *broker* reiniciado) se detecta en un minuto, no en las dos horas del *keepalive* de TCP.

### 4.2 Los ajustes: un usuario por proceso

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -9,6 +9,8 @@ from celery.schedules import crontab
 from django.core.exceptions import ImproperlyConfigured
 from django.utils.translation import gettext_lazy as _
 
+from core.infrastructure.rabbitmq.conexion import opciones_tls
+from core.infrastructure.rabbitmq.conexion import url as url_amqp
 from core.infrastructure.security.claves_jwt import publica_de
 
 BASE_DIR = Path(__file__).resolve().parent.parent.parent
@@ -175,7 +177,7 @@ WS_ORIGENES = env.list("WS_ORIGENES", default=[])  # orígenes exactos: https://
 # Las previews de UN proyecto de Vercel: https://<proyecto>-<9 letras o cifras>-<equipo>.vercel.app (staging)
 VERCEL_PREVIEW_PROYECTO = env("VERCEL_PREVIEW_PROYECTO", default="")
 VERCEL_PREVIEW_EQUIPO = env("VERCEL_PREVIEW_EQUIPO", default="")
-CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="amqp://guest:guest@localhost:5672//")
+# El broker (RabbitMQ, con TLS y el usuario de Celery): CELERY_BROKER_URL y CELERY_BROKER_USE_SSL, más abajo (módulo 122)
 CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
 CELERY_TIMEZONE = TIME_ZONE
 CELERY_TASK_SERIALIZER = CELERY_RESULT_SERIALIZER = "json"
@@ -206,6 +208,10 @@ CELERY_BEAT_SCHEDULE = {
         "task": "informes.tasks.generar_informes_mensuales",
         "schedule": crontab(minute=0),
     },
+    "informes-barrer-encargos": {  # módulo 122: los encargos al maquetador sin respuesta (el timeout de la saga)
+        "task": "informes.tasks.barrer_encargos",
+        "schedule": crontab(minute="*/5"),
+    },
     "limpiar-resultados-de-tareas": {
         "task": "core.tasks.limpiar_resultados_de_tareas",
         "schedule": crontab(minute=30, hour=3),
@@ -655,12 +661,21 @@ IMPORTACION_DIAS_CONCILIACION = 3  # un gasto manual o de ticket y la fila del b
 # ── Informes: quién hace el PDF (módulo 118) ──
 # local: WeasyPrint en este proceso (módulo 78). grpc: el servicio maquetador (contratos/gastos/maquetador/v1). Es el
 # strangler fig: el mismo port (IMaquetador) con dos adapters, y se cambia de uno a otro sin tocar los use cases.
-# sombra (ejercicio 1): los dos, y se comparan.
+# sombra (ejercicio 1): los dos, y se comparan. cola (módulo 122): el informe del día 1 y el que se pide se ENCARGAN al
+# maquetador por RabbitMQ (comando y respuesta, con el outbox) y la vista previa, con una persona delante, va por gRPC.
 INFORMES_MAQUETADOR = env("INFORMES_MAQUETADOR", default="local")
 MAQUETADOR_GRPC_DESTINO = env("MAQUETADOR_GRPC_DESTINO", default="localhost:50051")
 # Módulo 119: la audiencia del maquetador, el `resource` para el que se pide su token (el `aud` que él comprueba)
 MAQUETADOR_AUDIENCIA = env("MAQUETADOR_AUDIENCIA", default="https://maquetador.gastos.internal")
 
+# ── Informes: el encargo por la cola (módulo 122) ──
+# Cuánto se espera la respuesta del maquetador antes de reenviar el encargo (el barrido de Beat, cada 5 minutos), y
+# cuántos envíos tiene un trabajo antes de darlo por FALLIDO. Un PDF tarda 1-2 s: 10 minutos sin respuesta es que algo
+# se ha parado (el maquetador, el relay, el consumidor de respuestas), no que vaya lento. El encargo caduca a la vez
+# (su `expiration`): el maquetador no gasta CPU en uno que Django ya ha reenviado
+INFORMES_ENCARGO_TIMEOUT = env.float("INFORMES_ENCARGO_TIMEOUT", default=600.0)
+INFORMES_ENCARGO_INTENTOS = env.int("INFORMES_ENCARGO_INTENTOS", default=2)
+
 # ── Informes: la sección de estadísticas (módulo 119) ──
 # El servicio de estadísticas, por REST y con el token de gastos-backend (el endpoint interno, no el de la SPA). Sin URL,
 # el informe no lleva la sección; con ella y el servicio caído, la lleva como una nota («no estaban disponibles»).
@@ -711,6 +726,59 @@ KAFKA_CA = env("KAFKA_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
 # con el JWKS del authorization server. Sin contraseña de Kafka: la rotación es la de las claves del 119
 KAFKA_SASL_MECANISMO = env("KAFKA_SASL_MECANISMO", default="SCRAM-SHA-512")
 KAFKA_OAUTH_AUDIENCIA = env("KAFKA_OAUTH_AUDIENCIA", default="https://kafka.gastos.internal")
+# ── RabbitMQ (módulo 122): Celery y los comandos entre servicios ──
+# Solo TLS (5671) con el certificado de la CA interna, y un usuario por proceso. El broker no tiene usuario guest ni
+# escucha en claro (infra/rabbitmq/). En desarrollo, en localhost (compose.yaml); en producción, rabbitmq
+RABBITMQ_HOST = env("RABBITMQ_HOST", default="localhost")
+RABBITMQ_PUERTO = env.int("RABBITMQ_PUERTO", default=5671)
+# La CA con la que se comprueba el certificado del broker: la interna del 120 (el ca.crt de gastos-backend)
+RABBITMQ_CA = env("RABBITMQ_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
+
+
+def credenciales_rabbitmq() -> dict[str, tuple[str, str]]:
+    """Las de cada proceso, sin valores por defecto para las contraseñas: un proceso sin la suya no se conecta.
+    - Celery (todos los procesos de Django: la web y Beat encolan, los workers leen): gastos-celery, en el vhost "/".
+    - El relay del outbox (publica los encargos): gastos-comandos, en /servicios. En producción, solo en .env.relay.
+    - escuchar_respuestas_maquetador: gastos-respuestas, en /servicios. En producción, solo en .env.respuestas.
+    En desarrollo, las de infra/local/rabbitmq/ (dev.py)."""
+    return {
+        "celery": (
+            env("CELERY_RABBITMQ_USUARIO", default="gastos-celery"),
+            env("CELERY_RABBITMQ_CONTRASENA", default=""),
+        ),
+        "comandos": (
+            env("RABBITMQ_COMANDOS_USUARIO", default="gastos-comandos"),
+            env("RABBITMQ_COMANDOS_CONTRASENA", default=""),
+        ),
+        "respuestas": (
+            env("RABBITMQ_RESPUESTAS_USUARIO", default="gastos-respuestas"),
+            env("RABBITMQ_RESPUESTAS_CONTRASENA", default=""),
+        ),
+    }
+
+
+def leer_rabbitmq_de_desarrollo(*archivos: str) -> None:
+    """Las credenciales de desarrollo (uv run infra/rabbitmq/definiciones.py desarrollo), fuera del repositorio. Lo que
+    ya esté en el entorno (o en .env) manda."""
+    for archivo in archivos:
+        ruta = BASE_DIR.parent / "infra" / "local" / "rabbitmq" / archivo
+        if ruta.is_file():
+            environ.Env.read_env(ruta)
+
+
+def broker_de_celery(usuario: str, contrasena: str) -> str:
+    """La URL del broker de Celery: amqps:// a su vhost ("/", el de Celery: ahí no hay nada más). Sin contraseña, la
+    URL no lleva ninguna y el broker la rechaza (los tests no la usan: CELERY_TASK_ALWAYS_EAGER)."""
+    return url_amqp(usuario, contrasena, RABBITMQ_HOST, RABBITMQ_PUERTO, "/")
+
+
+RABBITMQ = credenciales_rabbitmq()
+CELERY_BROKER_URL = broker_de_celery(*RABBITMQ["celery"])
+CELERY_BROKER_USE_SSL = opciones_tls(RABBITMQ_CA, RABBITMQ_HOST)
+# Celery publica las tareas en el exchange por defecto ("", amq.default) con la cola como routing key: desde él se llega
+# a CUALQUIER cola del vhost. Por eso Celery tiene su vhost ("/") y su usuario solo tiene permisos ahí: en ese vhost
+# no hay nada más que sus colas. Sus permisos, en infra/rabbitmq/definitions.json
+
 # ¿Fallar si un evento se guarda fuera de transaction.atomic()? En dev y tests sí (dev.py, test.py);
 # en producción se registra el error y se sigue: perder el evento es malo, tirar la petición, peor.
 EVENTOS_EXIGIR_TRANSACCION = False
```

- **`credenciales_rabbitmq`**: las de cada proceso, **sin contraseña por defecto**. Celery con `gastos-celery`; el *relay* con `gastos-comandos`; el consumidor de respuestas con `gastos-respuestas`. En producción, cada contenedor solo recibe la suya (§10).
- **Celery por `amqps://` a su *vhost*** (`/`) y con `CELERY_BROKER_USE_SSL`, el mismo `opciones_tls` que los demás. El comentario del final explica el porqué del *vhost* propio: el *exchange* por defecto.
- **`INFORMES_ENCARGO_TIMEOUT`** (600 s) e **`INFORMES_ENCARGO_INTENTOS`** (2): cuánto se espera la respuesta antes de reenviar, y cuántos envíos tiene un trabajo. Un PDF tarda uno o dos segundos: diez minutos sin respuesta es que algo se ha parado, no que vaya lento.
- **El barrido**, en `CELERY_BEAT_SCHEDULE`, cada 5 minutos (§6.9).

En desarrollo, las credenciales de `infra/local/rabbitmq/` (lo que ya esté en el entorno o en `.env` manda):

```diff
diff --git a/backend/config/settings/dev.py b/backend/config/settings/dev.py
index 1237e73..8bf724d 100644
--- a/backend/config/settings/dev.py
+++ b/backend/config/settings/dev.py
@@ -32,3 +32,8 @@ EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() fal
 leer_kafka_de_desarrollo("relay.env", "admin.env")
 KAFKA_USUARIO, KAFKA_CONTRASENA, KAFKA_ADMIN_USUARIO, KAFKA_ADMIN_CONTRASENA = credenciales_kafka()
 EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus eventos) falla en desarrollo
+# Módulo 122: Celery, el relay (los encargos al maquetador) y escuchar_respuestas_maquetador, con las credenciales de
+# desarrollo de RabbitMQ (infra/local/rabbitmq/)
+leer_rabbitmq_de_desarrollo("celery.env", "relay.env", "respuestas.env")
+RABBITMQ = credenciales_rabbitmq()
+CELERY_BROKER_URL = broker_de_celery(*RABBITMQ["celery"])
```

En los tests, solo la CA de desarrollo: ningún proceso tiene credenciales, y cada test usa las del usuario que prueba (§12):

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -58,3 +58,7 @@ KAFKA_CA = env("KAFKA_CA", default=str(BASE_DIR.parent / "infra" / "local" / "ca
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
 SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
+# Módulo 122: los tests de RabbitMQ van contra el broker de desarrollo (compose.yaml; en el CI, el mismo), con su CA y
+# los usuarios del catálogo, cada test en su vhost (eventos/tests/infrastructure/rabbitmq/broker.py). Ningún proceso
+# tiene credenciales por defecto: cada test da las suyas
+RABBITMQ_CA = env("RABBITMQ_CA", default=str(BASE_DIR.parent / "infra" / "local" / "ca" / "ca" / "ca.crt"))
```

Y las capas de import-linter: los consumidores de RabbitMQ son *adapters* de **entrada** (como las tareas de Celery), la cola entre servicios es un *adapter* de **salida** sobre el contrato de gRPC y el *outbox*, y los *adapters* nuevos de `eventos` e `informes` solo los importa su app:

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
index 294d9c4..cb0ce57 100644
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -143,12 +143,13 @@ containers = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "inf
 layers = [
     "(infrastructure.api) | (infrastructure.signals.receivers) | (infrastructure.metrics) | (infrastructure.web)", # adapters de entrada (HTTP, signals, métricas, páginas)
     "(infrastructure.websocket)", # adapter de entrada (Channels); la API reparte sus tickets de conexión
-    "(infrastructure.tasks) | (infrastructure.lambda_)", # adapters de entrada (Celery, django.tasks; la Lambda de SQS, módulo 86b)
+    "(infrastructure.tasks) | (infrastructure.lambda_) | (infrastructure.consumidores)", # adapters de entrada (Celery, django.tasks; la Lambda de SQS, módulo 86b; los consumidores de RabbitMQ, módulo 122)
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
+    "(infrastructure.cola)", # adapter de salida de una cola entre servicios (módulo 122: los encargos al maquetador), sobre el contrato de gRPC y el outbox
     "(infrastructure.messaging) | (infrastructure.grpc) | (infrastructure.estadisticas) | (infrastructure.remoto) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.notificaciones) | (infrastructure.externos) | (infrastructure.mcp) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el cliente gRPC del maquetador (118), el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
-    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.estado) | (infrastructure.embeddings) | (infrastructure.ayuda) | (infrastructure.documentos) | (infrastructure.sql) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.estado) | (infrastructure.embeddings) | (infrastructure.ayuda) | (infrastructure.documentos) | (infrastructure.sql) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals) | (infrastructure.signals.eventos_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
     "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
 ]
@@ -335,6 +336,7 @@ type = "protected"
 protected_modules = [
     "eventos.infrastructure.database",
     "eventos.infrastructure.messaging.broker_kafka",
+    "eventos.infrastructure.messaging.broker_rabbitmq",
     "eventos.infrastructure.messaging.instantanea",
     "eventos.infrastructure.messaging.kafka",
     "eventos.infrastructure.metrics",
@@ -384,6 +386,8 @@ name = "Los adapters de informes son suyos"
 type = "protected"
 protected_modules = [
     "informes.infrastructure.api.v1",
+    "informes.infrastructure.cola",
+    "informes.infrastructure.consumidores",
     "informes.infrastructure.database.mappers",
     "informes.infrastructure.database.models",
     "informes.infrastructure.database.repositories.informe_command_repository_orm",
@@ -392,6 +396,7 @@ protected_modules = [
     "informes.infrastructure.grpc",
     "informes.infrastructure.messaging",
     "informes.infrastructure.pdf",
+    "informes.infrastructure.storage",
     "informes.infrastructure.tasks",
 ]
 allowed_importers = ["informes", "config"]
```

## 5. El *outbox* con dos destinos, y el *relay*

### 5.1 El mensaje y su destino

Un mensaje del *outbox* sabe a qué *broker* va. Para Kafka, como siempre: *topic*, clave y valor. Para RabbitMQ, los mismos campos con otro significado (`topic` es el *exchange*; `clave`, la *routing key*) y las **propiedades de AMQP** que pone quien lo encarga. El `user_id` no: lo pone el *relay*, que es quien se conecta, y el *broker* lo comprueba:

```python
# eventos/domain/enums/destino.py — a qué broker va cada mensaje del outbox (módulo 122)
from enum import StrEnum


class Destino(StrEnum):
    """Un outbox y un relay, dos brokers. Los eventos (pub/sub: quien quiera escucharlos) van a Kafka; los comandos (un
    encargo para UN servicio, que contesta) van a RabbitMQ. El relay publica cada destino por separado: si uno está
    caído, el otro sigue saliendo."""

    KAFKA = "kafka"
    RABBITMQ = "rabbitmq"
```

```diff
diff --git a/backend/eventos/domain/vo/mensaje.py b/backend/eventos/domain/vo/mensaje.py
index abe2183..f0ad58e 100644
--- a/backend/eventos/domain/vo/mensaje.py
+++ b/backend/eventos/domain/vo/mensaje.py
@@ -1,12 +1,21 @@
-# eventos/domain/vo/mensaje.py — un mensaje del outbox (módulos 85 y 88)
-from dataclasses import dataclass
+# eventos/domain/vo/mensaje.py — un mensaje del outbox (módulos 85, 88 y 122)
+from dataclasses import dataclass, field
+
+from eventos.domain.enums.destino import Destino
 
 
 @dataclass(frozen=True)
 class Mensaje:
-    """Un mensaje hacia Kafka: a qué topic, con qué clave (misma clave → misma partición → mismo orden) y qué valor."""
+    """Un mensaje que saldrá por el relay.
+
+    Hacia Kafka (eventos): a qué topic, con qué clave (misma clave → misma partición → mismo orden) y qué valor.
+    Hacia RabbitMQ (comandos, módulo 122): `topic` es el exchange, `clave` la routing key y `propiedades`, las de AMQP
+    que pone quien lo encarga (message_id, correlation_id, reply_to, expiration, headers…). El `user_id` no: lo pone
+    el relay, que es quien se conecta (y el broker lo comprueba)."""
 
     topic: str
     clave: str
-    tipo: str  # movimiento.creado, movimiento.actualizado, movimiento.eliminado, membresia.guardada…
+    tipo: str  # movimiento.creado, movimiento.actualizado, movimiento.eliminado, membresia.guardada… (o el `type` AMQP)
     valor: dict | None  # None = "tombstone": este objeto ya no existe
+    destino: Destino = Destino.KAFKA
+    propiedades: dict = field(default_factory=dict)
```

```diff
diff --git a/backend/eventos/domain/bo/evento_pendiente.py b/backend/eventos/domain/bo/evento_pendiente.py
index 477beb2..1c74b42 100644
--- a/backend/eventos/domain/bo/evento_pendiente.py
+++ b/backend/eventos/domain/bo/evento_pendiente.py
@@ -1,4 +1,4 @@
-# eventos/domain/bo/evento_pendiente.py — lo que el relay tiene que publicar (módulos 85 y 88)
+# eventos/domain/bo/evento_pendiente.py — lo que el relay tiene que publicar (módulos 85, 88 y 122)
 from dataclasses import dataclass
 from datetime import datetime
 
```

La tabla gana `destino` y `propiedades`, y el índice parcial de lo pendiente pasa a ser por destino, porque el *relay* lee cada destino por separado:

```diff
diff --git a/backend/eventos/infrastructure/database/models/evento_pendiente_model.py b/backend/eventos/infrastructure/database/models/evento_pendiente_model.py
index f1a1ab6..bca1e34 100644
--- a/backend/eventos/infrastructure/database/models/evento_pendiente_model.py
+++ b/backend/eventos/infrastructure/database/models/evento_pendiente_model.py
@@ -1,4 +1,4 @@
-# eventos/infrastructure/database/models/evento_pendiente_model.py — la tabla del outbox (módulos 85 y 88)
+# eventos/infrastructure/database/models/evento_pendiente_model.py — la tabla del outbox (módulos 85, 88 y 122)
 from django.db import models
 from django.db.models import Q
 
@@ -9,10 +9,16 @@ class EventoPendiente(models.Model):
     Si la transacción se deshace, el evento desaparece con ella; si se confirma, el relay
     (`manage.py publicar_eventos`) lo publica en Kafka tarde o temprano, aunque Kafka esté caído ahora.
     El id hace de número de versión: es creciente y el relay publica en ese orden.
+
+    Módulo 122: también los comandos para otros servicios (destino rabbitmq), con la misma garantía: el encargo sale si
+    y solo si se guarda el cambio que lo pide. Entonces `topic` es el exchange, `clave` la routing key y `propiedades`
+    las de AMQP (message_id, correlation_id, reply_to…).
     """
 
+    destino = models.CharField(max_length=10, default="kafka")  # eventos.domain.enums.Destino
     topic = models.CharField(max_length=100)
     clave = models.CharField(max_length=100)  # misma clave → misma partición → mismo orden
+    propiedades = models.JSONField(default=dict, blank=True)  # módulo 122: las de AMQP de un comando
     valor = models.JSONField(null=True)  # None = "tombstone": este objeto ya no existe
     tipo = models.CharField(max_length=50)  # movimiento.creado, movimiento.actualizado…
     traceparent = models.CharField(max_length=55, blank=True)  # la traza de quien hizo el cambio (módulo 84)
@@ -23,8 +29,8 @@ class EventoPendiente(models.Model):
         verbose_name = "evento pendiente"
         verbose_name_plural = "eventos pendientes"
         indexes = [
-            # El relay solo busca los no publicados: índice parcial, pequeño aunque la tabla crezca
-            models.Index(fields=["id"], condition=Q(publicado__isnull=True), name="evento_sin_publicar"),
+            # El relay solo busca los no publicados, de un destino cada vez: índice parcial, pequeño aunque la tabla crezca
+            models.Index(fields=["destino", "id"], condition=Q(publicado__isnull=True), name="evento_sin_publicar"),
             models.Index(fields=["publicado"], condition=Q(publicado__isnull=False), name="evento_publicado"),
         ]
 
```

La migración, `backend/eventos/migrations/0002_destinos_y_comandos.py`, la genera Django (`cd backend && uv run python manage.py makemigrations eventos -n destinos_y_comandos`); la tuya debe quedar así. Se aplica con `migrate` antes de arrancar el *relay* (§14):

```python
# backend/eventos/migrations/0002_destinos_y_comandos.py
# Generated by Django 6.1.2 on 2026-11-26 13:21

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("eventos", "0001_initial"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="eventopendiente",
            name="evento_sin_publicar",
        ),
        migrations.AddField(
            model_name="eventopendiente",
            name="destino",
            field=models.CharField(default="kafka", max_length=10),
        ),
        migrations.AddField(
            model_name="eventopendiente",
            name="propiedades",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="eventopendiente",
            index=models.Index(
                condition=models.Q(("publicado__isnull", True)),
                fields=["destino", "id"],
                name="evento_sin_publicar",
            ),
        ),
    ]
```

El repositorio, por destino (con su *fake* para los tests de los *use cases*):

```diff
diff --git a/backend/eventos/domain/repositories/i_evento_pendiente_command_repository.py b/backend/eventos/domain/repositories/i_evento_pendiente_command_repository.py
index 3128377..7a27ff8 100644
--- a/backend/eventos/domain/repositories/i_evento_pendiente_command_repository.py
+++ b/backend/eventos/domain/repositories/i_evento_pendiente_command_repository.py
@@ -1,16 +1,17 @@
-# eventos/domain/repositories/i_evento_pendiente_command_repository.py — el lado de escritura del relay (módulos 85 y 88)
+# eventos/domain/repositories/i_evento_pendiente_command_repository.py — el lado de escritura del relay (módulos 85, 88 y 122)
 from abc import ABC, abstractmethod
 from datetime import datetime
 
 from eventos.domain.bo.evento_pendiente import EventoPendiente
+from eventos.domain.enums.destino import Destino
 
 
 class IEventoPendienteCommandRepository(ABC):
     """La bandeja de salida del relay: lo que falta por publicar y marcarlo como publicado."""
 
     @abstractmethod
-    def pendientes(self, tamano: int) -> list[EventoPendiente]:
-        """Los más antiguos sin publicar, en orden de id y BLOQUEADOS hasta el final de la transacción."""
+    def pendientes(self, tamano: int, destino: Destino = Destino.KAFKA) -> list[EventoPendiente]:
+        """Los más antiguos sin publicar de ese destino, en orden de id y BLOQUEADOS hasta el final de la transacción."""
 
     @abstractmethod
     def marcar_publicados(self, ids: list[int], cuando: datetime) -> None: ...
```

```diff
diff --git a/backend/eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py b/backend/eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py
index bbd7adc..f766ede 100644
--- a/backend/eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py
+++ b/backend/eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py
@@ -1,21 +1,28 @@
-# eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py — la bandeja del relay con el ORM (módulos 85 y 88)
+# eventos/infrastructure/database/repositories/evento_pendiente_command_repository_orm.py — la bandeja del relay con el ORM (módulos 85, 88 y 122)
 from eventos.domain.bo.evento_pendiente import EventoPendiente
+from eventos.domain.enums.destino import Destino
 from eventos.domain.repositories.i_evento_pendiente_command_repository import IEventoPendienteCommandRepository
 from eventos.domain.vo.mensaje import Mensaje
 from eventos.infrastructure.database.models.evento_pendiente_model import EventoPendiente as EventoPendienteModel
 
 
 class EventoPendienteCommandRepositoryORM(IEventoPendienteCommandRepository):
-    def pendientes(self, tamano: int) -> list[EventoPendiente]:
+    def pendientes(self, tamano: int, destino: Destino = Destino.KAFKA) -> list[EventoPendiente]:
         # SKIP LOCKED: si por error arrancan dos relays, no se esperan el uno al otro… pero ver el módulo 85:
         # con dos relays el orden entre lotes ya no está garantizado. Uno solo.
         filas = (
             EventoPendienteModel.objects.select_for_update(skip_locked=True)
-            .filter(publicado__isnull=True)
+            .filter(publicado__isnull=True, destino=destino)
             .order_by("id")[:tamano]
         )
         return [
-            EventoPendiente(f.pk, Mensaje(f.topic, f.clave, f.tipo, f.valor), f.traceparent, f.creado) for f in filas
+            EventoPendiente(
+                f.pk,
+                Mensaje(f.topic, f.clave, f.tipo, f.valor, Destino(f.destino), f.propiedades),
+                f.traceparent,
+                f.creado,
+            )
+            for f in filas
         ]
 
     def marcar_publicados(self, ids: list[int], cuando) -> None:
```

```diff
diff --git a/backend/eventos/tests/fakes/evento_pendiente_command_repository_fake.py b/backend/eventos/tests/fakes/evento_pendiente_command_repository_fake.py
index 0494d53..187e0fe 100644
--- a/backend/eventos/tests/fakes/evento_pendiente_command_repository_fake.py
+++ b/backend/eventos/tests/fakes/evento_pendiente_command_repository_fake.py
@@ -1,7 +1,8 @@
-# eventos/tests/fakes/evento_pendiente_command_repository_fake.py — la bandeja del relay en memoria (módulos 85 y 88)
+# eventos/tests/fakes/evento_pendiente_command_repository_fake.py — la bandeja del relay en memoria (módulos 85, 88 y 122)
 from datetime import UTC, datetime
 
 from eventos.domain.bo.evento_pendiente import EventoPendiente
+from eventos.domain.enums.destino import Destino
 from eventos.domain.repositories.i_evento_pendiente_command_repository import IEventoPendienteCommandRepository
 
 
@@ -10,8 +11,10 @@ class EventoPendienteCommandRepositoryFake(IEventoPendienteCommandRepository):
         self.filas = {i: {"mensaje": m, "publicado": None} for i, m in enumerate(mensajes, start=1)}
         self.creado = creado
 
-    def pendientes(self, tamano):
-        sin = [(i, f) for i, f in sorted(self.filas.items()) if f["publicado"] is None][:tamano]
+    def pendientes(self, tamano, destino=Destino.KAFKA):
+        sin = [
+            (i, f) for i, f in sorted(self.filas.items()) if f["publicado"] is None and f["mensaje"].destino == destino
+        ][:tamano]
         return [EventoPendiente(i, f["mensaje"], "", self.creado) for i, f in sin]
 
     def marcar_publicados(self, ids, cuando):
```

### 5.2 `IOutbox.comando()`

El *port* que usan las demás apps gana un método. Recibe el `Mensaje` **ya traducido** por quien encarga: el contrato del encargo es del maquetador, no de `eventos`, así que `eventos` no sabe nada de informes. Lo guarda en la misma transacción, como los eventos:

```diff
diff --git a/backend/eventos/application/ports/i_outbox.py b/backend/eventos/application/ports/i_outbox.py
index 80610c8..dc24d0f 100644
--- a/backend/eventos/application/ports/i_outbox.py
+++ b/backend/eventos/application/ports/i_outbox.py
@@ -1,12 +1,14 @@
-# eventos/application/ports/i_outbox.py — el outbox, visto desde quien publica (módulos 85 y 88)
+# eventos/application/ports/i_outbox.py — el outbox, visto desde quien publica (módulos 85, 88 y 122)
 #
 # El port que usan los PUBLICADORES de otras apps (finanzas, hogares): se lo da su contenedor como una pieza más, y
-# en un test se puede cambiar por otra (un outbox roto, por ejemplo). Nunca habla con Kafka: guarda el mensaje en la
-# MISMA transacción que el cambio que cuenta.
+# en un test se puede cambiar por otra (un outbox roto, por ejemplo). Nunca habla con Kafka ni con RabbitMQ: guarda el
+# mensaje en la MISMA transacción que el cambio que cuenta.
 from abc import ABC, abstractmethod
 from collections.abc import Iterable
 from datetime import datetime
 
+from eventos.domain.vo.mensaje import Mensaje
+
 
 class IOutbox(ABC):
     @abstractmethod
@@ -28,3 +30,8 @@ class IOutbox(ABC):
     @abstractmethod
     def sesion_cerrada(self, sid: str, hasta: datetime) -> None:
         """Módulo 92: para que el servicio de estadísticas rechace ya sus access tokens."""
+
+    @abstractmethod
+    def comando(self, m: Mensaje) -> None:
+        """Módulo 122: un comando para otro servicio (destino RabbitMQ), ya traducido por quien lo encarga: su contrato
+        es de ese servicio, no de eventos. Dentro de la transacción del cambio que lo pide."""
```

```diff
diff --git a/backend/eventos/infrastructure/messaging/outbox_django.py b/backend/eventos/infrastructure/messaging/outbox_django.py
index 1175895..0647af0 100644
--- a/backend/eventos/infrastructure/messaging/outbox_django.py
+++ b/backend/eventos/infrastructure/messaging/outbox_django.py
@@ -1,4 +1,4 @@
-# eventos/infrastructure/messaging/outbox_django.py — IOutbox con el ORM (módulos 85 y 88)
+# eventos/infrastructure/messaging/outbox_django.py — IOutbox con el ORM (módulos 85, 88 y 122)
 #
 # Todas las escrituras van a la tabla EventoPendiente y NUNCA hablan con Kafka: así el mensaje se guarda en la misma
 # transacción que el cambio. Si el cambio se deshace, el mensaje también. Lo usan los publicadores de las apps
@@ -11,6 +11,7 @@ from django.conf import settings
 from django.db import transaction
 
 from eventos.application.ports.i_outbox import IOutbox
+from eventos.domain.enums.destino import Destino
 from eventos.domain.services import mensajes
 from eventos.domain.vo.mensaje import Mensaje
 from eventos.infrastructure.database.models.evento_pendiente_model import EventoPendiente as EventoPendienteModel
@@ -50,7 +51,15 @@ def traza_en_curso() -> str:
 
 
 def fila_del_outbox(m: Mensaje, traceparent: str) -> EventoPendienteModel:
-    return EventoPendienteModel(topic=m.topic, clave=m.clave, tipo=m.tipo, valor=m.valor, traceparent=traceparent)
+    return EventoPendienteModel(
+        destino=m.destino,
+        topic=m.topic,
+        clave=m.clave,
+        tipo=m.tipo,
+        valor=m.valor,
+        propiedades=m.propiedades,
+        traceparent=traceparent,
+    )
 
 
 class OutboxDjango(IOutbox):
@@ -90,3 +99,8 @@ class OutboxDjango(IOutbox):
 
     def sesion_cerrada(self, sid: str, hasta) -> None:
         self._guardar(mensajes.sesion_cerrada(sid, hasta))
+
+    def comando(self, m: Mensaje) -> None:
+        if m.destino != Destino.RABBITMQ:
+            raise ValueError(f"Un comando va a RabbitMQ, no a {m.destino}: {m.tipo}")
+        self._guardar(m)
```

### 5.3 `BrokerRabbitMQ`: otro *adapter* del mismo *port*

El *relay* que publica los eventos en Kafka publica también los comandos en RabbitMQ: otro *adapter* de `IBroker`. Cambia el *broker*, no la garantía: un comando se marca como publicado solo cuando RabbitMQ lo confirma.

```diff
diff --git a/backend/eventos/application/ports/i_broker.py b/backend/eventos/application/ports/i_broker.py
index a28507d..dd9438f 100644
--- a/backend/eventos/application/ports/i_broker.py
+++ b/backend/eventos/application/ports/i_broker.py
@@ -1,4 +1,4 @@
-# eventos/application/ports/i_broker.py — a dónde publica el relay (Kafka) (módulos 85 y 88)
+# eventos/application/ports/i_broker.py — a dónde publica el relay: Kafka o RabbitMQ (módulos 85, 88 y 122)
 from abc import ABC, abstractmethod
 
 from eventos.domain.bo.evento_pendiente import EventoPendiente
@@ -7,4 +7,5 @@ from eventos.domain.bo.evento_pendiente import EventoPendiente
 class IBroker(ABC):
     @abstractmethod
     def publicar(self, lote: list[EventoPendiente]) -> None:
-        """Envía el lote en orden y espera la confirmación de TODO: si falta alguna, PublicacionNoConfirmadaException."""
+        """Envía el lote en orden y espera la confirmación de TODO: si falta alguna, PublicacionNoConfirmadaException.
+        Un adapter por broker (BrokerKafka, BrokerRabbitMQ): el use case no sabe a cuál habla."""
```

```python
# eventos/infrastructure/messaging/broker_rabbitmq.py — IBroker con kombu, para los comandos (módulo 122)
#
# El mismo relay que publica los eventos en Kafka publica los comandos en RabbitMQ: otro adapter del mismo port. Lo que
# cambia es el broker, no la garantía: un comando se marca como publicado solo cuando RabbitMQ lo confirma.
#
# Cada mensaje sale:
# - con publisher confirms (core/infrastructure/rabbitmq/conexion.py: confirm_publish): basic_publish espera el ack del
#   broker, que en una quorum queue llega cuando el mensaje está en disco. Un nack es una excepción;
# - con mandatory: si el exchange no lo lleva a ninguna cola (un binding que falta), el broker lo devuelve y también es
#   una excepción. Sin mandatory, RabbitMQ lo tiraría y confirmaría igual;
# - con `user_id` = el usuario de la conexión. RabbitMQ comprueba que es el mismo (si no, cierra el canal: 406
#   PRECONDITION_FAILED), así que quien consume sabe quién lo publicó sin firmar nada;
# - persistente (delivery_mode 2), con las propiedades que puso quien lo encargó y la traza en las cabeceras.
import json

from amqp.exceptions import AMQPError
from kombu import Producer
from kombu.exceptions import KombuError, OperationalError
from opentelemetry import context, propagate, trace
from opentelemetry.trace import SpanKind

from eventos.application.ports.i_broker import IBroker
from eventos.domain.bo.evento_pendiente import EventoPendiente
from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException

tracer = trace.get_tracer("gastos.eventos")
PROPIEDADES = ("message_id", "correlation_id", "reply_to", "timestamp")  # las que pasan tal cual


class BrokerRabbitMQ(IBroker):
    """IBroker con una kombu.Connection (la de core/infrastructure/rabbitmq/conexion.py). `usuario`: el de la conexión,
    el que va en user_id."""

    def __init__(self, conexion, *, usuario: str, timeout: float = 10):
        self.conexion, self.usuario, self.timeout = conexion, usuario, timeout

    def publicar(self, lote: list[EventoPendiente]) -> None:
        try:
            canal = (
                self.conexion.channel()
            )  # uno por lote: tras un error de canal (403, 406) el siguiente empieza limpio
            try:
                productor = Producer(canal, auto_declare=False)  # la topología es de las definiciones, no del relay
                for p in lote:
                    self._uno(productor, p)
            finally:
                canal.close()
        except (AMQPError, KombuError, OperationalError, OSError) as e:
            # La conexión puede haber quedado rota (el broker se reinició): se suelta sin cerrarla (collect, no close: un
            # close la deja cerrada para siempre) y el siguiente lote abre otra con los mismos datos
            self.conexion.collect()
            raise PublicacionNoConfirmadaException(f"RabbitMQ: {type(e).__name__}: {e}") from e

    def _uno(self, productor: Producer, p: EventoPendiente) -> None:
        m, props = p.mensaje, p.mensaje.propiedades
        madre = propagate.extract({"traceparent": p.traceparent}) if p.traceparent else context.Context()
        with tracer.start_as_current_span(
            f"publish {m.topic}",
            context=madre,
            kind=SpanKind.PRODUCER,
            attributes={
                "messaging.system": "rabbitmq",
                "messaging.operation.type": "publish",
                "messaging.destination.name": m.topic,
                "messaging.rabbitmq.destination.routing_key": m.clave,
                "messaging.message.id": props.get("message_id", ""),
                "messaging.message.conversation_id": props.get("correlation_id", ""),
                "gastos.comando.tipo": m.tipo,
            },
        ):
            cabeceras = dict(props.get("headers", {}))
            propagate.inject(cabeceras)  # traceparent del span de publicación: el maquetador cuelga de él
            productor.publish(
                json.dumps(m.valor, separators=(",", ":")).encode(),
                exchange=m.topic,
                routing_key=m.clave,
                content_type="application/json",
                content_encoding="utf-8",
                delivery_mode=2,
                mandatory=True,
                headers=cabeceras,
                type=m.tipo,
                user_id=self.usuario,
                retry=False,  # el reintento es del relay (espera creciente) y del outbox (nada se marca sin confirmar)
                confirm_timeout=self.timeout,
                # 🔎 En AMQP, `expiration` son milisegundos en texto (así se guarda en el outbox); kombu la pide en
                # SEGUNDOS y la multiplica por 1000: pasarle el texto lo repetiría mil veces
                expiration=int(props["expiration"]) / 1000 if "expiration" in props else None,
                **{k: props[k] for k in PROPIEDADES if k in props},
            )
```

- **Un canal por lote**: tras un error de canal (un 403, un 406) el canal queda cerrado, y el siguiente lote empieza con uno limpio.
- **`auto_declare=False`**: el *relay* no declara nada (no tiene `configure`); la topología es de las definiciones.
- **`mandatory=True`**: si el *exchange* no lo lleva a ninguna cola (un *binding* que falta), el *broker* lo devuelve y kombu lanza una excepción. Sin `mandatory`, RabbitMQ lo tiraría **y lo confirmaría igual**: un encargo perdido, marcado como publicado.
- **`user_id=self.usuario`**: el de la conexión. RabbitMQ lo comprueba.
- **`retry=False`**: el reintento es del *relay* (con espera creciente) y del *outbox* (nada se marca sin confirmar). Dos capas de reintentos se multiplican.
- 🔎 **`expiration` en segundos.** En AMQP es un texto en milisegundos (`"600000"`, así se guarda en el *outbox*), pero kombu la pide en **segundos** y la multiplica por 1000. Pasarle el texto lo repetiría mil veces (`"600000" * 1000`: `ValueError: Exceeds the limit (4300 digits)`).
- 🔎 **`collect()` y no `close()`** tras un error: una `kombu.Connection` cerrada con `close()` no vuelve a conectar nunca; `collect()` suelta los recursos y la siguiente operación abre otra conexión con los mismos datos.
- **La traza**: un *span* PRODUCER que cuelga de la petición que hizo el cambio (el `traceparent` guardado en la fila, como en el 85), y su propio `traceparent` en las cabeceras del mensaje: el maquetador cuelga de él.

### 5.4 El *use case* y el *relay*, por destino

El mismo `PublicarPendientesUseCase`, con el destino en su entrada. Su salida gana el tipo y el `correlation_id` de cada comando publicado: quien lo encargó tiene que enterarse de que ya está en el *broker*:

```diff
diff --git a/backend/eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py b/backend/eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py
index 01762c0..a3e82c6 100644
--- a/backend/eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py
+++ b/backend/eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py
@@ -1,7 +1,10 @@
-# eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py (módulos 85 y 88)
+# eventos/application/publicar_pendientes_use_case/dtos/publicar_pendientes_input_dto.py (módulos 85, 88 y 122)
 from dataclasses import dataclass
 
+from eventos.domain.enums.destino import Destino
+
 
 @dataclass(frozen=True)
 class PublicarPendientesInputDTO:
     tamano: int = 500
+    destino: Destino = Destino.KAFKA  # cada destino, con su broker y su lote: uno caído no frena al otro
```

```diff
diff --git a/backend/eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py b/backend/eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py
index 6d67197..52193c8 100644
--- a/backend/eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py
+++ b/backend/eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py
@@ -1,4 +1,4 @@
-# eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py (módulos 85 y 88)
+# eventos/application/publicar_pendientes_use_case/dtos/evento_publicado_output_dto.py (módulos 85, 88 y 122)
 from dataclasses import dataclass
 from datetime import datetime
 
@@ -7,12 +7,18 @@ from eventos.domain.bo.evento_pendiente import EventoPendiente
 
 @dataclass(frozen=True, slots=True)
 class EventoPublicadoOutputDTO:
-    """Lo que necesita quien publica para sus métricas: qué, a qué topic y desde cuándo esperaba."""
+    """Lo que necesita quien publica para sus métricas (qué, a qué topic y desde cuándo esperaba) y, de un comando, su
+    tipo y su correlation_id: quien lo encargó se entera de que ya está en el broker (módulo 122)."""
 
     id: int
     topic: str
     creado: datetime
+    tipo: str = ""
+    correlacion: str = ""
 
     @classmethod
     def desde_bo(cls, p: EventoPendiente) -> "EventoPublicadoOutputDTO":
-        return cls(id=p.id, topic=p.mensaje.topic, creado=p.creado)
+        m = p.mensaje
+        return cls(
+            id=p.id, topic=m.topic, creado=p.creado, tipo=m.tipo, correlacion=m.propiedades.get("correlation_id", "")
+        )
```

```diff
diff --git a/backend/eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py b/backend/eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py
index 13d3877..2c9f845 100644
--- a/backend/eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py
+++ b/backend/eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py
@@ -1,8 +1,9 @@
-# eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py — publicar lo pendiente del outbox (módulos 85 y 88)
+# eventos/application/publicar_pendientes_use_case/publicar_pendientes_use_case.py — publicar lo pendiente del outbox (módulos 85, 88 y 122)
 #
 # Garantía: AL MENOS UNA VEZ. Un mensaje se marca como publicado solo después de que el broker lo confirme; si el
 # proceso muere entre la confirmación y la marca, al volver lo publica otra vez. Los consumidores tienen que ser
-# idempotentes (el servicio de estadísticas lo es: se queda con la versión más alta de cada objeto).
+# idempotentes (el servicio de estadísticas lo es: se queda con la versión más alta de cada objeto; el maquetador y
+# quien recibe sus respuestas, por la clave del trabajo: módulo 122).
 from core.application.ports.i_reloj import IReloj
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from eventos.application.ports.i_broker import IBroker
@@ -26,7 +27,7 @@ class PublicarPendientesUseCase(IPublicarPendientesUseCase):
     def ejecutar(self, entrada: PublicarPendientesInputDTO) -> LotePublicadoOutputDTO:
         """Si el broker falla, PublicacionNoConfirmadaException y no se marca nada: se reintentará entero."""
         with self.uow:
-            lote = self.pendientes.pendientes(entrada.tamano)
+            lote = self.pendientes.pendientes(entrada.tamano, entrada.destino)
             if not lote:
                 return LotePublicadoOutputDTO((), None)
             self.broker.publicar(lote)
```

```diff
diff --git a/backend/eventos/infrastructure/container.py b/backend/eventos/infrastructure/container.py
index dd3ad45..eaba7bd 100644
--- a/backend/eventos/infrastructure/container.py
+++ b/backend/eventos/infrastructure/container.py
@@ -1,4 +1,4 @@
-# eventos/infrastructure/container.py — composition root del outbox (módulo 88)
+# eventos/infrastructure/container.py — composition root del outbox (módulos 88 y 122)
 #
 # Las demás apps piden aquí su outbox (finanzas y hogares lo dan a sus publicadores): es una dependencia más, y en un
 # test se puede cambiar.
@@ -13,6 +13,7 @@ from eventos.infrastructure.database.repositories.evento_pendiente_command_repos
     EventoPendienteCommandRepositoryORM,
 )
 from eventos.infrastructure.messaging.broker_kafka import BrokerKafka
+from eventos.infrastructure.messaging.broker_rabbitmq import BrokerRabbitMQ
 from eventos.infrastructure.messaging.outbox_django import OutboxDjango
 
 
@@ -27,3 +28,13 @@ def publicar_pendientes(productor, *, timeout: float = 30) -> IPublicarPendiente
         uow=UnidadDeTrabajoDjango(),
         reloj=RelojDjango(),
     )
+
+
+def publicar_comandos(conexion, *, usuario: str, timeout: float = 10) -> IPublicarPendientesUseCase:
+    """Módulo 122: el mismo use case con el broker de RabbitMQ (los comandos del outbox, destino rabbitmq)."""
+    return PublicarPendientesUseCase(
+        pendientes=EventoPendienteCommandRepositoryORM(),
+        broker=BrokerRabbitMQ(conexion, usuario=usuario, timeout=timeout),
+        uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+    )
```

Cómo se entera quien lo encargó: una *signal* de `eventos`, `comandos_publicados`, que se envía **después** de la transacción del lote. Si nadie la escucha, o el receptor falla, el comando ha salido igual (`send_robust`):

```python
# eventos/infrastructure/signals/eventos_signals.py — lo que el relay cuenta a las demás apps (módulo 122)
from django.dispatch import Signal

# Unos comandos ya están en el broker (confirmados). Argumentos: comandos, [(tipo, correlation_id)]. Se envía después
# de la transacción del lote: si nadie la escucha, o el receptor falla, el comando ha salido igual
comandos_publicados = Signal()
```

```diff
diff --git a/backend/eventos/infrastructure/relay/publicar_lote.py b/backend/eventos/infrastructure/relay/publicar_lote.py
index d80395d..ea069af 100644
--- a/backend/eventos/infrastructure/relay/publicar_lote.py
+++ b/backend/eventos/infrastructure/relay/publicar_lote.py
@@ -1,33 +1,58 @@
-# eventos/infrastructure/relay/publicar_lote.py — el relay del outbox: el use case con sus métricas (módulos 85 y 88)
+# eventos/infrastructure/relay/publicar_lote.py — el relay del outbox: el use case con sus métricas (módulos 85, 88 y
+# 122)
 from opentelemetry import metrics
 from opentelemetry.instrumentation.utils import suppress_instrumentation
 
+from eventos.application.publicar_pendientes_use_case.dtos.lote_publicado_output_dto import LotePublicadoOutputDTO
 from eventos.application.publicar_pendientes_use_case.dtos.publicar_pendientes_input_dto import (
     PublicarPendientesInputDTO,
 )
+from eventos.domain.enums.destino import Destino
 from eventos.infrastructure import container
+from eventos.infrastructure.signals.eventos_signals import comandos_publicados
 
 medidor = metrics.get_meter("gastos.eventos")
 publicados = medidor.create_counter(
-    "gastos.eventos.publicados", unit="{evento}", description="Eventos publicados en Kafka"
+    "gastos.eventos.publicados",
+    unit="{evento}",
+    description="Mensajes del outbox publicados (destino: kafka o rabbitmq)",
 )
 retraso = medidor.create_histogram(
     "gastos.eventos.retraso",
     unit="s",
-    description="Tiempo desde que se guarda el evento hasta que Kafka lo confirma",
+    description="Tiempo desde que se guarda el mensaje hasta que el broker lo confirma",
     explicit_bucket_boundaries_advisory=[0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300],
 )
 
 
 def publicar_lote(productor, *, tamano: int = 500, timeout: float = 30) -> int:
-    """Publica hasta `tamano` eventos pendientes, en orden de id. Devuelve cuántos ha publicado."""
+    """Publica en Kafka hasta `tamano` eventos pendientes, en orden de id. Devuelve cuántos ha publicado."""
     # Sin trazas para las consultas del relay: el sondeo se repite cada 0,5 s y cada consulta sería una traza nueva
     # en Tempo (172.800 al día, que llenarían la búsqueda y esconderían las de las peticiones). Lo que importa
     # del relay son los spans "publish", que crea el broker (suppress_instrumentation no los afecta) y que cuelgan
     # de la petición que hizo el cambio.
     with suppress_instrumentation():
-        lote = container.publicar_pendientes(productor, timeout=timeout).ejecutar(PublicarPendientesInputDTO(tamano))
+        caso = container.publicar_pendientes(productor, timeout=timeout)
+        lote = caso.ejecutar(PublicarPendientesInputDTO(tamano, Destino.KAFKA))
+    return _medir(lote, Destino.KAFKA)
+
+
+def publicar_comandos(conexion, *, usuario: str, tamano: int = 100, timeout: float = 10) -> int:
+    """Módulo 122: publica en RabbitMQ hasta `tamano` comandos pendientes (con publisher confirms) y avisa de cuáles
+    han salido (la signal comandos_publicados: quien los encargó pasa de PENDIENTE a ENCARGADO)."""
+    with suppress_instrumentation():
+        caso = container.publicar_comandos(conexion, usuario=usuario, timeout=timeout)
+        lote = caso.ejecutar(PublicarPendientesInputDTO(tamano, Destino.RABBITMQ))
+    if lote.eventos:
+        # Ya confirmado y marcado (la transacción del lote terminó): un receptor que falla no deshace la publicación
+        comandos_publicados.send_robust(
+            sender=Destino.RABBITMQ, comandos=[(p.tipo, p.correlacion) for p in lote.eventos]
+        )
+    return _medir(lote, Destino.RABBITMQ)
+
+
+def _medir(lote: LotePublicadoOutputDTO, destino: Destino) -> int:
     for p in lote.eventos:
-        retraso.record((lote.cuando - p.creado).total_seconds(), {"topic": p.topic})
-    publicados.add(len(lote.eventos))
+        retraso.record((lote.cuando - p.creado).total_seconds(), {"topic": p.topic, "destino": str(destino)})
+    publicados.add(len(lote.eventos), {"destino": str(destino)})
     return len(lote.eventos)
```

Y el proceso del *relay*: un proceso, dos *brokers*, cada uno con su usuario, su lote y su espera. Si RabbitMQ está caído, ese destino espera cada vez más (hasta 30 s) y Kafka sigue saliendo:

```diff
diff --git a/backend/eventos/management/commands/publicar_eventos.py b/backend/eventos/management/commands/publicar_eventos.py
index 171b1fa..a8a8550 100644
--- a/backend/eventos/management/commands/publicar_eventos.py
+++ b/backend/eventos/management/commands/publicar_eventos.py
@@ -1,23 +1,41 @@
-"""El relay del outbox como proceso (módulo 85): `manage.py publicar_eventos`. UNO por despliegue."""
+"""El relay del outbox como proceso (módulos 85 y 122): `manage.py publicar_eventos`. UNO por despliegue.
+
+Publica los eventos en Kafka y, desde el módulo 122, los comandos en RabbitMQ: un proceso, dos brokers, cada uno con
+su usuario (KAFKA_USUARIO, RABBITMQ_COMANDOS_USUARIO). Cada destino tiene su lote y su espera: si RabbitMQ está caído,
+los eventos siguen saliendo hacia Kafka (y al revés).
+"""
 
 import logging
 import signal
 import threading
+import time
+from dataclasses import dataclass, field
 
 from confluent_kafka import KafkaException
+from django.conf import settings
 from django.core.management.base import BaseCommand
 from django.db import DatabaseError, close_old_connections
 from opentelemetry.instrumentation.utils import suppress_instrumentation
 
+from core.infrastructure.rabbitmq.conexion import conexion
 from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
 from eventos.infrastructure.messaging.kafka import productor
-from eventos.infrastructure.relay.publicar_lote import publicar_lote
+from eventos.infrastructure.relay.publicar_lote import publicar_comandos, publicar_lote
 
 logger = logging.getLogger(__name__)
 
 
+@dataclass
+class _Destino:
+    nombre: str
+    publicar: object  # (tamano) -> int
+    espera: float = 1.0  # tras un error, cada vez más (máximo 30 s)
+    siguiente: float = 0.0  # cuándo se puede volver a intentar (time.monotonic)
+    total: int = field(default=0)
+
+
 class Command(BaseCommand):
-    help = "Publica en Kafka los eventos del outbox. Corre hasta recibir SIGTERM (docker stop)."
+    help = "Publica los eventos del outbox en Kafka y los comandos en RabbitMQ. Corre hasta recibir SIGTERM."
 
     def add_arguments(self, parser):
         parser.add_argument("--intervalo", type=float, default=0.5, help="Segundos de espera si no hay nada")
@@ -30,27 +48,37 @@ class Command(BaseCommand):
             signal.signal(senal, lambda *_: parar.set())
 
         kafka = productor()
-        espera_por_error = 1.0
-        total = 0
+        usuario, contrasena = settings.RABBITMQ["comandos"]
+        rabbitmq = conexion(usuario, contrasena, variables="RABBITMQ_COMANDOS_USUARIO y RABBITMQ_COMANDOS_CONTRASENA")
+        destinos = [
+            _Destino("kafka", lambda n: publicar_lote(kafka, tamano=n)),
+            _Destino("rabbitmq", lambda n: publicar_comandos(rabbitmq, usuario=usuario, tamano=n)),
+        ]
         while not parar.is_set():
             with suppress_instrumentation():  # su "SELECT 1" (CONN_HEALTH_CHECKS), cada 0,5 s, tampoco a Tempo
                 close_old_connections()  # proceso de larga vida: si PostgreSQL se reinició, reconecta
-            try:
-                n = publicar_lote(kafka, tamano=lote)
-            except (PublicacionNoConfirmadaException, KafkaException, DatabaseError) as e:
-                # Kafka o PostgreSQL caídos: nada se ha marcado. Esperar cada vez más (máximo 30 s) y reintentar
-                logger.warning("No se pudo publicar el lote (%s); reintento en %.0f s", e, espera_por_error)
-                parar.wait(espera_por_error)
-                espera_por_error = min(espera_por_error * 2, 30)
-                continue
-            espera_por_error = 1.0
-            total += n
-            if n:
-                logger.info("Publicados %s eventos", n)
-            if una_vez and n < lote:
+            lleno = False
+            for d in destinos:
+                if time.monotonic() < d.siguiente:
+                    continue
+                try:
+                    n = d.publicar(lote)
+                except (PublicacionNoConfirmadaException, KafkaException, DatabaseError) as e:
+                    # Ese broker (o PostgreSQL) caído: nada se ha marcado. Ese destino espera cada vez más; el otro sigue
+                    logger.warning("No se pudo publicar el lote de %s (%s); reintento en %.0f s", d.nombre, e, d.espera)
+                    d.siguiente, d.espera = time.monotonic() + d.espera, min(d.espera * 2, 30)
+                    continue
+                d.espera = 1.0
+                d.total += n
+                lleno |= n == lote
+                if n:
+                    logger.info("Publicados %s mensajes en %s", n, d.nombre)
+            if una_vez and not lleno:
                 break
-            if n < lote:  # lote incompleto: no queda nada; si estaba lleno, seguir sin esperar
+            if not lleno:  # ningún lote lleno: no queda nada; si alguno lo estaba, seguir sin esperar
                 parar.wait(intervalo)
 
         kafka.flush(10)
-        self.stdout.write(f"Relay detenido ({total} eventos publicados)")
+        rabbitmq.release()
+        resumen = ", ".join(f"{d.total} en {d.nombre}" for d in destinos)
+        self.stdout.write(f"Relay detenido ({resumen})")
```

- **Uno por despliegue**, como en el 85: con dos *relays*, el orden entre lotes no está garantizado.
- **"Lleno" por destino**: si cualquiera de los dos lotes vino lleno, queda más, y se sigue sin esperar.
- **Sin credenciales de RabbitMQ, el *relay* no arranca** (`ImproperlyConfigured`): en producción, las dos contraseñas están en `.env.relay` (§10).
## 6. El informe como *process manager*

### 6.1 El dominio: estados y transiciones

Los estados del informe, con su diagrama en el *docstring*:

```python
# informes/domain/enums/estado_del_informe.py — dónde está el informe del mes (módulo 122)
from enum import StrEnum


class EstadoDelInforme(StrEnum):
    """La máquina de estados del informe cuando lo maqueta otro servicio por una cola (el process manager):

        PENDIENTE ──(el broker confirma el encargo)──► ENCARGADO ──(respuesta buena)──► LISTO
            │                                            │
            └──────────(respuesta mala o sin respuesta tras los reintentos: compensación)──► FALLIDO

    Con el maquetador local o por gRPC, el informe nace LISTO (se maqueta en la misma tarea).
    """

    PENDIENTE = "pendiente"  # encargado y guardado, con el encargo en el outbox: aún no está en el broker
    ENCARGADO = "encargado"  # el broker tiene el encargo: falta la respuesta del maquetador
    LISTO = "listo"
    FALLIDO = "fallido"
```

El BO gana el encargo en curso y las transiciones del §0. Con el maquetador local o por gRPC, el informe nace `LISTO`, como siempre:

```diff
diff --git a/backend/informes/domain/bo/informe.py b/backend/informes/domain/bo/informe.py
index 1121631..1fd5eb5 100644
--- a/backend/informes/domain/bo/informe.py
+++ b/backend/informes/domain/bo/informe.py
@@ -1,13 +1,19 @@
-# informes/domain/bo/informe.py — el informe mensual en PDF (módulos 78 y 88)
+# informes/domain/bo/informe.py — el informe mensual en PDF (módulos 78, 88 y 122)
 from dataclasses import dataclass
 from datetime import datetime
 
 from core.domain.vo.mes import Mes
+from informes.domain.enums.estado_del_informe import EstadoDelInforme
+
+EN_CURSO = (EstadoDelInforme.PENDIENTE, EstadoDelInforme.ENCARGADO)
 
 
 @dataclass(eq=False)
 class Informe:
-    """Uno por hogar y mes: regenerarlo reemplaza su PDF (el nombre del archivo cambia: la caché no sirve el viejo)."""
+    """Uno por hogar y mes: regenerarlo reemplaza su PDF (el nombre del archivo cambia: la caché no sirve el viejo).
+
+    Módulo 122: también es el process manager del encargo al maquetador por la cola (EstadoDelInforme). Mientras un
+    encargo está en curso, el PDF anterior (si lo había) sigue siendo el que se descarga."""
 
     hogar_id: int
     mes: Mes
@@ -16,11 +22,23 @@ class Informe:
     generado_por_id: int | None = None  # None: lo generó Celery Beat, el día 1
     enviado_en: datetime | None = None  # cuándo se mandó a los miembros
     id: int | None = None
+    # ── El encargo (módulo 122) ──
+    estado: EstadoDelInforme = EstadoDelInforme.LISTO
+    trabajo_id: str | None = None  # el del encargo en curso, o el del último
+    encargado_en: datetime | None = None  # el último envío: desde aquí cuenta el timeout
+    intentos: int = 0  # envíos del trabajo en curso
+    pedido_por_id: int | None = None  # quién pidió el encargo en curso (None: Beat)
+    enviar_al_terminar: bool = False  # por email a los miembros, cuando esté
+    motivo: str = ""  # por qué falló el último
 
     @property
     def automatico(self) -> bool:
         return self.generado_por_id is None
 
+    @property
+    def en_curso(self) -> bool:
+        return self.estado in EN_CURSO
+
     def mandar(self, pedido: bool, ahora: datetime) -> bool:
         """¿Se manda ahora a los miembros? Si lo pide alguien, cada vez que lo pide; el automático, una sola vez:
         la coordinadora relanzada o una tarea que se vuelve a entregar lo generan otra vez, pero el email no sale
@@ -29,3 +47,50 @@ class Informe:
             return False
         self.enviado_en = ahora
         return True
+
+    # ── El process manager (módulo 122) ──
+    def encargar(self, trabajo_id: str, *, usuario_id: int | None, enviar: bool, ahora: datetime) -> bool:
+        """Empieza un trabajo nuevo (PENDIENTE). Si ya hay uno en curso, no: la coordinadora relanzada, una tarea que
+        se entrega dos veces o dos personas pidiéndolo a la vez acaban en el MISMO trabajo (un encargo, no dos). Solo se
+        suma lo de mandarlo por email. Devuelve si hay que mandar un encargo."""
+        if self.en_curso:
+            self.enviar_al_terminar |= enviar
+            return False
+        self.estado, self.trabajo_id, self.encargado_en, self.intentos = (
+            EstadoDelInforme.PENDIENTE,
+            trabajo_id,
+            ahora,
+            1,
+        )
+        self.pedido_por_id, self.enviar_al_terminar, self.motivo = usuario_id, enviar, ""
+        return True
+
+    def confirmar_encargo(self) -> bool:
+        """El broker ya tiene el encargo: PENDIENTE → ENCARGADO. En cualquier otro estado, nada (llega tarde)."""
+        if self.estado != EstadoDelInforme.PENDIENTE:
+            return False
+        self.estado = EstadoDelInforme.ENCARGADO
+        return True
+
+    def acepta(self, trabajo_id: str) -> bool:
+        """¿Es la respuesta que espera? Solo la del trabajo en curso: una repetida (ya LISTO), una de un trabajo
+        anterior o una de un trabajo que ya se dio por fallido se descartan (el inbox)."""
+        return self.en_curso and self.trabajo_id == trabajo_id
+
+    def vencido(self, ahora: datetime, timeout: float) -> bool:
+        return self.en_curso and self.encargado_en is not None and (ahora - self.encargado_en).total_seconds() > timeout
+
+    def reenviar(self, ahora: datetime) -> None:
+        """Otro intento del MISMO trabajo (sin respuesta a tiempo, o un fallo que se puede reintentar): vuelve a
+        PENDIENTE con un encargo nuevo en el outbox. Una respuesta del intento anterior que llegue ahora también vale."""
+        self.estado, self.encargado_en, self.intentos = EstadoDelInforme.PENDIENTE, ahora, self.intentos + 1
+
+    def terminar(self, archivo: str, tamano: int, ahora: datetime) -> bool:
+        """LISTO con el PDF nuevo. Devuelve si hay que mandarlo a los miembros (como `mandar`)."""
+        self.estado, self.archivo, self.tamano, self.motivo = EstadoDelInforme.LISTO, archivo, tamano, ""
+        self.generado_por_id = self.pedido_por_id
+        return self.mandar(self.enviar_al_terminar, ahora)
+
+    def fallar(self, motivo: str) -> None:
+        """FALLIDO: el encargo no va a salir. El PDF anterior, si lo había, sigue ahí."""
+        self.estado, self.motivo = EstadoDelInforme.FALLIDO, motivo[:200]
```

- **`encargar`** empieza un trabajo nuevo (`PENDIENTE`, `intentos = 1`) y devuelve si hay que mandar un encargo. **Con uno en curso, no**: la coordinadora relanzada, una tarea que Celery entrega dos veces o dos personas pidiéndolo a la vez acaban en el **mismo** trabajo. Solo se suma lo de mandarlo por email.
- **`acepta`** es el *inbox*: solo la respuesta del trabajo en curso.
- **`vencido`**: en curso y con su último envío hace más de `timeout`.
- **`reenviar`**: otro intento del **mismo** trabajo. Una respuesta del intento anterior que llegue ahora también vale (es del mismo trabajo).
- **`terminar`** y **`fallar`**: `LISTO` con el PDF nuevo (y el email, con la regla de `mandar` del 78), o `FALLIDO`. El PDF anterior, si lo había, no se toca hasta `terminar`.

El encargo como *value object* (lo que Django pide), con la entrega del *claim check* y lo que no cuadra de ella (`ProblemaDeEntrega`: el motivo y si el PDF lo ha sustituido otra subida), y el evento de la compensación:

```python
# informes/domain/vo/encargo_de_maquetacion.py — lo que Django le encarga al maquetador por la cola (módulo 122)
from dataclasses import dataclass
from datetime import datetime

from informes.domain.read_models.datos_del_informe import DatosDelInforme


@dataclass(frozen=True, slots=True)
class Entrega:
    """Dónde deja el maquetador el PDF (claim check): una URL de subida para ESA clave, que caduca. Por la cola viaja
    la referencia; los bytes van directos al almacenamiento de Django."""

    url: str
    clave: str


@dataclass(frozen=True, slots=True)
class ProblemaDeEntrega:
    """Lo que no cuadra entre una respuesta buena y lo que hay en su clave."""

    motivo: str
    # En la clave hay un PDF, pero no el de esta respuesta: otra subida del mismo trabajo (un reenvío) lo ha
    # sustituido. Los PDF no son deterministas, así que no es un fallo: la respuesta de esa subida viene detrás
    sustituida: bool = False


@dataclass(frozen=True, slots=True)
class EncargoDeMaquetacion:
    trabajo_id: str  # la clave del trabajo: el correlation_id, y la del objeto en el almacenamiento
    intento: int  # 1, 2…: cada reenvío es otro mensaje (otro message_id) del mismo trabajo
    datos: DatosDelInforme
    # El momento de este envío: el «Generado el …» del pie, el `timestamp` del mensaje y desde cuándo cuenta su
    # caducidad. Cada reenvío lleva el suyo; una entrega repetida del mismo mensaje, el mismo (y el mismo texto)
    generado_en: datetime
    entrega: Entrega
    caduca_en: datetime  # pasado este momento ya no vale hacerlo: Django lo habrá reenviado o dado por fallido
```

```python
# informes/domain/events/informe_fallido_event.py (módulo 122)
from dataclasses import dataclass

from core.domain.vo.mes import Mes


@dataclass(frozen=True)
class InformeFallidoEvent:
    """El encargo no va a salir: la compensación. Se borra lo que el maquetador hubiera subido (`entrega`), la
    coordinadora puede volver a encargarlo y se avisa a quien lo pidió (o a los miembros, si era el del día 1)."""

    informe_id: int
    hogar_id: int
    mes: Mes
    pedido_por_id: int | None
    motivo: str
    entrega: str  # la clave del PDF de ese trabajo (puede no existir)
```

El repositorio gana lo que necesita el *process manager*: guardar el encargo **sin tocar el archivo**, encontrar el informe de un trabajo (con su hogar bloqueado, como `del_mes`), confirmar encargos y listar los vencidos:

```diff
diff --git a/backend/informes/domain/repositories/i_informe_command_repository.py b/backend/informes/domain/repositories/i_informe_command_repository.py
index 4cbb71c..7caccd4 100644
--- a/backend/informes/domain/repositories/i_informe_command_repository.py
+++ b/backend/informes/domain/repositories/i_informe_command_repository.py
@@ -1,5 +1,6 @@
-# informes/domain/repositories/i_informe_command_repository.py — el lado de escritura de los informes (módulo 88)
+# informes/domain/repositories/i_informe_command_repository.py — el lado de escritura de los informes (módulos 88 y 122)
 from abc import ABC, abstractmethod
+from datetime import datetime
 
 from core.domain.vo.mes import Mes
 from informes.domain.bo.informe import Informe
@@ -20,6 +21,25 @@ class IInformeCommandRepository(ABC):
     def guardar(self, informe: Informe, archivo: str) -> str | None:
         """Guarda el informe con su archivo nuevo (ya subido). Devuelve el que tenía (para borrarlo), o None."""
 
+    # ── El encargo al maquetador (módulo 122) ──
+    @abstractmethod
+    def guardar_encargo(self, informe: Informe) -> None:
+        """Guarda el estado del encargo sin tocar el archivo (el PDF anterior, si lo hay, se queda)."""
+
+    @abstractmethod
+    def del_trabajo(self, trabajo_id: str) -> Informe | None:
+        """El informe de ese trabajo (el en curso o el último), con su hogar bloqueado como en del_mes. None si ningún
+        informe tiene ese trabajo (uno ya reemplazado por otro encargo, o un id que no es nuestro)."""
+
+    @abstractmethod
+    def confirmar_encargos(self, trabajo_ids: list[str]) -> int:
+        """PENDIENTE → ENCARGADO para esos trabajos (el broker ya tiene sus encargos). Los demás, como estaban."""
+
+    @abstractmethod
+    def en_curso_desde_antes_de(self, momento: datetime, limite: int = 100) -> list[Informe]:
+        """Los encargos en curso cuyo último envío es anterior a `momento` (sin bloquear: quien los trate, los vuelve a
+        leer con su hogar bloqueado)."""
+
     @abstractmethod
     def descartar(self, archivo: str) -> None:
         """Borra un archivo subido que ningún informe referencia: la transacción falló después de subirlo."""
```

### 6.2 Los *ports*: por qué no es otro *adapter* de `IMaquetador`

`IMaquetador` (88c) es **síncrono**: datos → PDF. Tiene dos *adapters* (WeasyPrint local y gRPC) y el *use case* no sabe cuál usa: es el *strangler fig* del 118. La cola no puede ser un tercero, porque **un *port* síncrono no se vuelve asíncrono cambiando el *adapter***: el PDF no vuelve en la llamada. Lo que cambia es el *use case*, que se parte en dos (encargar y recibir), con el estado entre medias en el informe. Y los *ports* son otros:

```python
# informes/application/ports/i_encargos_de_maquetacion.py — encargar el PDF al maquetador por una cola (módulo 122)
from abc import ABC, abstractmethod

from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion


class IEncargosDeMaquetacion(ABC):
    """El lado asíncrono del maquetador. No es otro adapter de IMaquetador: un port síncrono (datos → PDF) no se vuelve
    asíncrono cambiando el adapter. Cambia el use case, que se parte en dos: EncargarInformeUseCase manda el encargo y
    RecibirMaquetacionUseCase procesa la respuesta, que llega otro día, en otro proceso.

    `encargar` va DENTRO de la transacción que guarda el encargo (el adapter lo escribe en el outbox): sale si y solo si
    se guarda PENDIENTE. Nunca habla con el broker."""

    @abstractmethod
    def encargar(self, encargo: EncargoDeMaquetacion) -> None: ...
```

```python
# informes/application/ports/i_entregas.py — dónde deja el maquetador el PDF de un encargo (módulo 122)
from abc import ABC, abstractmethod
from datetime import timedelta

from core.domain.vo.mes import Mes
from informes.domain.vo.encargo_de_maquetacion import Entrega, ProblemaDeEntrega


class IEntregas(ABC):
    """El claim check, del lado de Django: el PDF no viaja por la cola. Django prepara un sitio en SU almacenamiento (una
    URL de subida que caduca, para una clave fija por trabajo), el maquetador sube ahí, contesta con la clave, el tamaño
    y el SHA-256, y Django comprueba lo que hay antes de darlo por bueno."""

    @abstractmethod
    def clave(self, hogar_id: int, mes: Mes, trabajo_id: str) -> str:
        """La clave del PDF de un trabajo: fija (repetirlo sobrescribe el mismo objeto). La decide Django, no quien
        contesta: una respuesta con otra clave no vale."""

    @abstractmethod
    def preparar(self, hogar_id: int, mes: Mes, trabajo_id: str, validez: timedelta) -> Entrega:
        """La URL de subida para esa clave, válida `validez`."""

    @abstractmethod
    def comprobar(self, clave: str, tamano: int, sha256: str) -> ProblemaDeEntrega | None:
        """None si en `clave` hay un PDF con ese tamaño y ese SHA-256; si no, qué no cuadra (`sustituida` si hay un
        PDF, pero con otro tamaño u otro SHA-256)."""
```

### 6.3 Los *use cases*

Lo que comparten el informe síncrono y el encargo: los datos del mes con su sección de estadísticas y la degradación del 119. Sale del *use case* del 78 a una función compartida, para que los dos maqueten **el mismo informe**:

```python
# informes/application/shared/con_estadisticas.py — los datos del informe con su sección de estadísticas (módulos 119 y 122)
import logging
from dataclasses import replace

from core.domain.vo.mes import Mes
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.domain.read_models.datos_del_informe import DatosDelInforme

logger = logging.getLogger(__name__)


def datos_del_mes(
    datos: IDatosDelInforme, estadisticas: IEstadisticasDelInforme | None, hogar_id: int, mes: Mes
) -> DatosDelInforme:
    """Lo que lleva el PDF (de finanzas y hogares) y, si hay servicio de estadísticas, su sección. Degradación: si
    estadísticas no contesta, el informe sale igual, sin la sección y con una nota. Una sección secundaria no tumba lo
    principal (el PDF del mes). Lo usan el informe síncrono y el encargo por la cola: el mismo informe."""
    del_mes = datos.del_mes(hogar_id, mes)
    if estadisticas is None:
        return del_mes
    try:
        return replace(del_mes, estadisticas=estadisticas.del_mes(hogar_id, mes))
    except EstadisticasNoDisponiblesException as e:
        logger.warning("Informe del hogar %s (%s) sin estadísticas: %s", hogar_id, mes, e.motivo)
        return replace(del_mes, estadisticas_no_disponibles=True)
```

```diff
diff --git a/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py b/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
index 06eb90d..4a3d791 100644
--- a/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
+++ b/backend/informes/application/generar_informe_use_case/generar_informe_use_case.py
@@ -1,7 +1,4 @@
-# informes/application/generar_informe_use_case/generar_informe_use_case.py (módulos 78, 88 y 119)
-import logging
-from dataclasses import replace
-
+# informes/application/generar_informe_use_case/generar_informe_use_case.py (módulos 78, 88, 119 y 122)
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_reloj import IReloj
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
@@ -10,14 +7,13 @@ from informes.application.generar_informe_use_case.i_generar_informe_use_case im
 from informes.application.ports.i_datos_del_informe import IDatosDelInforme
 from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.application.ports.i_maquetador import IMaquetador
+from informes.application.shared.con_estadisticas import datos_del_mes
 from informes.application.shared.dtos.informe_output_dto import InformeOutputDTO
 from informes.domain.bo.informe import Informe
+from informes.domain.enums.estado_del_informe import EstadoDelInforme
 from informes.domain.events.informe_generado_event import InformeGeneradoEvent
-from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
 from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository
 
-logger = logging.getLogger(__name__)
-
 
 class GenerarInformeUseCase(IGenerarInformeUseCase):
     """Genera (o regenera) el PDF del mes. Idempotente: un informe por hogar y mes, y el automático se manda una vez.
@@ -39,14 +35,15 @@ class GenerarInformeUseCase(IGenerarInformeUseCase):
 
     def ejecutar(self, entrada: GenerarInformeInputDTO) -> InformeOutputDTO:
         hogar_id, mes = entrada.hogar_id, entrada.mes
-        datos = self.datos.del_mes(hogar_id, mes)  # lo que lleva el PDF, de finanzas y hogares
-        datos = self._con_estadisticas(datos, hogar_id, mes)  # y, desde el 119, del servicio de estadísticas
+        # Lo que lleva el PDF, de finanzas y hogares, y desde el 119 la sección del servicio de estadísticas
+        datos = datos_del_mes(self.datos, self.estadisticas, hogar_id, mes)
         pdf = self.maquetador.pdf(datos)  # FUERA de la transacción: puede tardar segundos
         archivo = self.informes.subir(hogar_id, mes, pdf)  # también fuera: con S3 es red
         try:
             with self.uow:
                 informe = self.informes.del_mes(hogar_id, mes) or Informe(hogar_id=hogar_id, mes=mes)
                 informe.generado_por_id, informe.tamano = entrada.usuario_id, len(pdf)
+                informe.estado = EstadoDelInforme.LISTO  # módulo 122: maquetado aquí, sin encargo de por medio
                 enviar = informe.mandar(entrada.enviar, self.reloj.ahora())
                 anterior = self.informes.guardar(informe, archivo)
                 self.eventos.publicar(InformeGeneradoEvent(informe.id, enviar, anterior))
@@ -54,14 +51,3 @@ class GenerarInformeUseCase(IGenerarInformeUseCase):
             self.informes.descartar(archivo)  # solo si ningún informe lo referencia: no quedan huérfanos
             raise
         return InformeOutputDTO.desde_bo(informe)
-
-    def _con_estadisticas(self, datos, hogar_id, mes):
-        """Degradación: si estadísticas no contesta, el informe sale igual, sin la sección y con una nota. Una
-        sección secundaria no tumba lo principal (el PDF del mes)."""
-        if self.estadisticas is None:
-            return datos
-        try:
-            return replace(datos, estadisticas=self.estadisticas.del_mes(hogar_id, mes))
-        except EstadisticasNoDisponiblesException as e:
-            logger.warning("Informe del hogar %s (%s) sin estadísticas: %s", hogar_id, mes, e.motivo)
-            return replace(datos, estadisticas_no_disponibles=True)
```

Y lo que comparten quien encarga, quien reintenta y quien compensa: cómo es un encargo (su caducidad y la URL de subida, que vale un poco más) y cómo es un fallo:

```python
# informes/application/shared/encargador.py — el encargo de un informe, para la cola del maquetador (módulo 122)
from datetime import timedelta

from core.application.ports.i_reloj import IReloj
from informes.application.ports.i_entregas import IEntregas
from informes.domain.bo.informe import Informe
from informes.domain.events.informe_fallido_event import InformeFallidoEvent
from informes.domain.read_models.datos_del_informe import DatosDelInforme
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion

MARGEN_DE_SUBIDA = timedelta(minutes=5)  # la URL de subida vale un poco más que el encargo: lo que tarda en maquetar


class Encargador:
    """Lo que comparten quien encarga (EncargarInformeUseCase), quien reintenta (el barrido y una respuesta que se
    puede reintentar) y quien compensa: cómo es un encargo y cómo es un fallo."""

    def __init__(self, *, entregas: IEntregas, reloj: IReloj, timeout: float):
        self.entregas, self.reloj, self.timeout = entregas, reloj, timedelta(seconds=timeout)

    def encargo(self, informe: Informe, datos: DatosDelInforme) -> EncargoDeMaquetacion:
        """El del intento en curso del informe. Vale `timeout`: después, Django lo habrá reenviado o dado por fallido,
        y el maquetador no debe gastar CPU en él."""
        ahora = self.reloj.ahora()
        return EncargoDeMaquetacion(
            trabajo_id=informe.trabajo_id,
            intento=informe.intentos,
            datos=datos,
            generado_en=ahora,
            entrega=self.entregas.preparar(
                informe.hogar_id, informe.mes, informe.trabajo_id, self.timeout + MARGEN_DE_SUBIDA
            ),
            caduca_en=ahora + self.timeout,
        )

    def fallo(self, informe: Informe) -> InformeFallidoEvent:
        return InformeFallidoEvent(
            informe_id=informe.id,
            hogar_id=informe.hogar_id,
            mes=informe.mes,
            pedido_por_id=informe.pedido_por_id,
            motivo=informe.motivo,
            entrega=self.entregas.clave(informe.hogar_id, informe.mes, informe.trabajo_id),
        )
```

**Encargar** (la primera mitad). Los datos se leen **fuera** de la transacción (con la llamada a estadísticas: no se bloquea el hogar mientras tanto); el estado y el encargo, **dentro**, en la misma:

```python
# informes/application/encargar_informe_use_case/dtos/encargar_informe_input_dto.py (módulo 122)
from dataclasses import dataclass

from core.domain.vo.mes import Mes


@dataclass(frozen=True)
class EncargarInformeInputDTO:
    hogar_id: int
    mes: Mes
    usuario_id: int | None = None  # None: Celery Beat, el día 1
    enviar: bool = True  # por email a los miembros, cuando esté
```

```python
# informes/application/encargar_informe_use_case/dtos/encargo_output_dto.py (módulo 122)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EncargoOutputDTO:
    informe_id: int
    trabajo_id: str
    nuevo: bool  # False: ya había uno en curso, y se queda ese (no sale otro encargo)
```

```python
# informes/application/encargar_informe_use_case/i_encargar_informe_use_case.py (módulo 122)
from abc import ABC, abstractmethod

from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.application.encargar_informe_use_case.dtos.encargo_output_dto import EncargoOutputDTO


class IEncargarInformeUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: EncargarInformeInputDTO) -> EncargoOutputDTO: ...
```

```python
# informes/application/encargar_informe_use_case/encargar_informe_use_case.py (módulo 122)
#
# La primera mitad del informe por la cola: reúne los datos y ENCARGA el PDF al maquetador. La segunda mitad
# (RecibirMaquetacionUseCase) llega cuando contesta, en otro proceso. Entre las dos, el estado vive en el informe.
from collections.abc import Callable
from uuid import uuid4

from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.application.encargar_informe_use_case.dtos.encargo_output_dto import EncargoOutputDTO
from informes.application.encargar_informe_use_case.i_encargar_informe_use_case import IEncargarInformeUseCase
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.application.shared.con_estadisticas import datos_del_mes
from informes.application.shared.encargador import Encargador
from informes.domain.bo.informe import Informe
from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository


class EncargarInformeUseCase(IEncargarInformeUseCase):
    """Lo pide la tarea generar_informe (la coordinadora del día 1 o el POST de una persona) con
    INFORMES_MAQUETADOR=cola. Idempotente: con un encargo en curso no sale otro."""

    def __init__(
        self,
        *,
        informes: IInformeCommandRepository,
        datos: IDatosDelInforme,
        encargos: IEncargosDeMaquetacion,
        encargador: Encargador,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        estadisticas: IEstadisticasDelInforme | None = None,
        nuevo_id: Callable[[], str] = lambda: str(uuid4()),
    ):
        self.informes, self.datos, self.encargos, self.encargador = informes, datos, encargos, encargador
        self.uow, self.reloj, self.estadisticas, self.nuevo_id = uow, reloj, estadisticas, nuevo_id

    def ejecutar(self, entrada: EncargarInformeInputDTO) -> EncargoOutputDTO:
        # FUERA de la transacción: leer los datos (y la llamada a estadísticas) no bloquea el hogar
        datos = datos_del_mes(self.datos, self.estadisticas, entrada.hogar_id, entrada.mes)
        with self.uow:
            informe = self.informes.del_mes(entrada.hogar_id, entrada.mes) or Informe(entrada.hogar_id, entrada.mes)
            nuevo = informe.encargar(
                self.nuevo_id(), usuario_id=entrada.usuario_id, enviar=entrada.enviar, ahora=self.reloj.ahora()
            )
            self.informes.guardar_encargo(informe)
            if nuevo:
                # En la MISMA transacción que PENDIENTE (el outbox): el encargo sale si y solo si se guarda el estado
                self.encargos.encargar(self.encargador.encargo(informe, datos))
        return EncargoOutputDTO(informe.id, informe.trabajo_id, nuevo)
```

**Confirmar**: `PENDIENTE → ENCARGADO`, cuando el *relay* tiene el *confirm*. Si se pierde (el *relay* muere justo antes de enviar la *signal*), no pasa nada grave: una respuesta se acepta también en `PENDIENTE`, y el barrido mira los dos estados. Lo que aporta es el diagnóstico: dónde está atascado un encargo:

```python
# informes/application/confirmar_encargos_use_case/dtos/confirmar_encargos_input_dto.py (módulo 122)
from dataclasses import dataclass


@dataclass(frozen=True)
class ConfirmarEncargosInputDTO:
    trabajo_ids: tuple[str, ...]
```

```python
# informes/application/confirmar_encargos_use_case/i_confirmar_encargos_use_case.py (módulo 122)
from abc import ABC, abstractmethod

from informes.application.confirmar_encargos_use_case.dtos.confirmar_encargos_input_dto import (
    ConfirmarEncargosInputDTO,
)


class IConfirmarEncargosUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: ConfirmarEncargosInputDTO) -> int: ...
```

```python
# informes/application/confirmar_encargos_use_case/confirmar_encargos_use_case.py (módulo 122)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from informes.application.confirmar_encargos_use_case.dtos.confirmar_encargos_input_dto import (
    ConfirmarEncargosInputDTO,
)
from informes.application.confirmar_encargos_use_case.i_confirmar_encargos_use_case import IConfirmarEncargosUseCase
from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository


class ConfirmarEncargosUseCase(IConfirmarEncargosUseCase):
    """PENDIENTE → ENCARGADO: el relay ya tiene la confirmación del broker. Si se pierde (el relay muere justo antes),
    no pasa nada grave: una respuesta se acepta también en PENDIENTE y el barrido mira los dos estados. Es lo que dice
    dónde está atascado un encargo: PENDIENTE, en el outbox (el relay o RabbitMQ); ENCARGADO, en el maquetador."""

    def __init__(self, *, informes: IInformeCommandRepository, uow: IUnidadDeTrabajo):
        self.informes, self.uow = informes, uow

    def ejecutar(self, entrada: ConfirmarEncargosInputDTO) -> int:
        with self.uow:
            return self.informes.confirmar_encargos(list(entrada.trabajo_ids))
```

**Recibir** (la segunda mitad, y el *inbox*):

```python
# informes/application/recibir_maquetacion_use_case/dtos/respuesta_de_maquetacion_input_dto.py (módulo 122)
from dataclasses import dataclass


@dataclass(frozen=True)
class RespuestaDeMaquetacionInputDTO:
    """Lo que contesta el maquetador, ya leído del mensaje (InformeMaquetado o MaquetacionFallida)."""

    trabajo_id: str
    maquetado: bool
    clave: str = ""
    tamano: int = 0
    sha256: str = ""
    motivo: str = ""
    reintentable: bool = False
```

```python
# informes/application/recibir_maquetacion_use_case/dtos/resultado_de_recepcion.py (módulo 122)
from enum import StrEnum


class ResultadoDeRecepcion(StrEnum):
    ACEPTADA = "aceptada"  # el informe, LISTO
    DESCARTADA = "descartada"  # repetida, tardía o de un trabajo que no es el en curso: el inbox no hace nada
    REENVIADA = "reenviada"  # un fallo que se puede reintentar, con intentos: otro encargo del mismo trabajo
    FALLIDA = "fallida"  # el informe, FALLIDO (y la compensación)
```

```python
# informes/application/recibir_maquetacion_use_case/i_recibir_maquetacion_use_case.py (módulo 122)
from abc import ABC, abstractmethod

from informes.application.recibir_maquetacion_use_case.dtos.respuesta_de_maquetacion_input_dto import (
    RespuestaDeMaquetacionInputDTO,
)
from informes.application.recibir_maquetacion_use_case.dtos.resultado_de_recepcion import ResultadoDeRecepcion


class IRecibirMaquetacionUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: RespuestaDeMaquetacionInputDTO) -> ResultadoDeRecepcion: ...
```

```python
# informes/application/recibir_maquetacion_use_case/recibir_maquetacion_use_case.py (módulo 122)
#
# La segunda mitad del informe por la cola: la respuesta del maquetador. La entrega es AL MENOS UNA VEZ (el maquetador
# puede contestar dos veces el mismo trabajo: un encargo que se vuelve a entregar, un reenvío por timeout cuya primera
# respuesta llega tarde), así que esto es un consumidor idempotente. El inbox es la máquina de estados del informe:
# solo vale la respuesta del trabajo EN CURSO; la segunda, o una de un trabajo ya cerrado, se descarta sin tocar nada.
# Y una respuesta buena cuyo PDF ya no está (otra subida del mismo trabajo lo ha sustituido), también: vale la de esa.
import logging
from dataclasses import replace

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
from informes.application.ports.i_entregas import IEntregas
from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.application.recibir_maquetacion_use_case.dtos.respuesta_de_maquetacion_input_dto import (
    RespuestaDeMaquetacionInputDTO,
)
from informes.application.recibir_maquetacion_use_case.dtos.resultado_de_recepcion import ResultadoDeRecepcion
from informes.application.recibir_maquetacion_use_case.i_recibir_maquetacion_use_case import (
    IRecibirMaquetacionUseCase,
)
from informes.application.shared.con_estadisticas import datos_del_mes
from informes.application.shared.encargador import Encargador
from informes.domain.events.informe_generado_event import InformeGeneradoEvent
from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository
from informes.domain.vo.encargo_de_maquetacion import ProblemaDeEntrega

logger = logging.getLogger(__name__)


class RecibirMaquetacionUseCase(IRecibirMaquetacionUseCase):
    """Lo pide el consumidor de gastos.informes.respuestas (manage.py escuchar_respuestas_maquetador), sin persona."""

    def __init__(
        self,
        *,
        informes: IInformeCommandRepository,
        entregas: IEntregas,
        encargos: IEncargosDeMaquetacion,
        encargador: Encargador,
        datos: IDatosDelInforme,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        intentos: int,
        estadisticas: IEstadisticasDelInforme | None = None,
    ):
        self.informes, self.entregas, self.encargos, self.encargador = informes, entregas, encargos, encargador
        self.datos, self.eventos, self.uow, self.reloj = datos, eventos, uow, reloj
        self.intentos, self.estadisticas = intentos, estadisticas

    def ejecutar(self, entrada: RespuestaDeMaquetacionInputDTO) -> ResultadoDeRecepcion:
        # 1. Sin bloquear nada largo: ¿es una respuesta que se espera? Lo que haga falta leer fuera (el PDF del
        # almacenamiento, los datos para un reenvío), fuera de la transacción que bloquea el hogar
        with self.uow:
            informe = self.informes.del_trabajo(entrada.trabajo_id)
        if informe is None or not informe.acepta(entrada.trabajo_id):
            logger.info("Respuesta del trabajo %s descartada (repetida o tardía)", entrada.trabajo_id)
            return ResultadoDeRecepcion.DESCARTADA
        motivo, reintentable = entrada.motivo, entrada.reintentable
        if entrada.maquetado:
            problema = self._comprobar(informe, entrada)
            if problema and problema.sustituida:
                # Un reenvío ha vuelto a subir el PDF a la misma clave (no son deterministas): su respuesta viene
                # detrás, y si no llega, el barrido lo reenvía o lo da por fallido
                logger.info(
                    "Respuesta del trabajo %s descartada: %s (otra subida)", entrada.trabajo_id, problema.motivo
                )
                return ResultadoDeRecepcion.DESCARTADA
            motivo, reintentable = problema.motivo if problema else "", False
        datos = None
        if motivo and reintentable and informe.intentos < self.intentos:
            datos = datos_del_mes(self.datos, self.estadisticas, informe.hogar_id, informe.mes)

        # 2. Con el hogar bloqueado, otra vez: otra réplica del consumidor puede haber procesado la copia
        with self.uow:
            informe = self.informes.del_trabajo(entrada.trabajo_id)
            if informe is None or not informe.acepta(entrada.trabajo_id):
                return ResultadoDeRecepcion.DESCARTADA
            ahora = self.reloj.ahora()
            if not motivo:
                enviar = informe.terminar(entrada.clave, entrada.tamano, ahora)
                anterior = self.informes.guardar(informe, entrada.clave)
                self.eventos.publicar(InformeGeneradoEvent(informe.id, enviar, anterior))
                return ResultadoDeRecepcion.ACEPTADA
            if datos is not None:
                logger.warning("Trabajo %s: %s; otro intento (%s)", entrada.trabajo_id, motivo, informe.intentos + 1)
                informe.reenviar(ahora)
                self.informes.guardar_encargo(informe)
                self.encargos.encargar(self.encargador.encargo(informe, datos))
                return ResultadoDeRecepcion.REENVIADA
            logger.error("Trabajo %s fallido: %s", entrada.trabajo_id, motivo)
            informe.fallar(motivo)
            self.informes.guardar_encargo(informe)
            self.eventos.publicar(self.encargador.fallo(informe))
            return ResultadoDeRecepcion.FALLIDA

    def _comprobar(self, informe, entrada: RespuestaDeMaquetacionInputDTO) -> ProblemaDeEntrega | None:
        """Qué no cuadra de una respuesta buena, o None. La clave la decide Django (no la respuesta) y el PDF tiene que
        estar ahí, con ese tamaño y ese SHA-256: no se da por bueno lo que solo se ha contado."""
        esperada = self.entregas.clave(informe.hogar_id, informe.mes, informe.trabajo_id)
        if entrada.clave != esperada:
            return ProblemaDeEntrega(f"la respuesta trae otra clave ({entrada.clave!r})")
        problema = self.entregas.comprobar(entrada.clave, entrada.tamano, entrada.sha256)
        return replace(problema, motivo=f"la entrega no cuadra: {problema.motivo}") if problema else None
```

- **Dos fases.** La primera, sin bloquear nada largo: ¿es una respuesta que se espera? Lo que haga falta leer (el PDF del almacenamiento, para comprobarlo; los datos, para un reenvío) se lee **fuera** de la transacción que bloquea el hogar. La segunda, con el hogar bloqueado, **lo comprueba otra vez**: otra réplica del consumidor puede haber procesado la copia mientras tanto.
- **No se da por bueno lo que solo se ha contado.** La clave tiene que ser la que Django decidió, y en ella tiene que haber un PDF con ese tamaño y ese SHA-256. Otra clave, nada en la clave o algo que no es un PDF: fallo **no reintentable**.
- **Un PDF con otro tamaño u otro SHA-256 no es un fallo.** Los PDF no son deterministas: si el trabajo se repitió (un reenvío del barrido, o el maquetador que cayó antes del *ack*) antes de que Django leyera esta respuesta, la segunda subida ha sustituido el objeto y esta respuesta ya no cuadra. Se descarta (`sustituida`) sin tocar el informe, y vale la respuesta de esa subida, que viene detrás; si no llega, decide el barrido.
- **Un fallo reintentable con intentos** (la subida falló después de las esperas del maquetador): otro envío del mismo trabajo, con una URL nueva. Sin intentos, o no reintentable: `FALLIDO` y la compensación.

**Barrer** (el *saga timeout*). Lee los vencidos sin bloquear y trata cada uno en su transacción, con su hogar bloqueado y comprobando otra vez que sigue vencido (mientras tanto pudo llegar la respuesta, o reenviarlo otro barrido):

```python
# informes/application/barrer_encargos_use_case/dtos/barrer_encargos_input_dto.py (módulo 122)
from dataclasses import dataclass


@dataclass(frozen=True)
class BarrerEncargosInputDTO:
    limite: int = 100  # por pasada: el siguiente barrido sigue con los demás
```

```python
# informes/application/barrer_encargos_use_case/dtos/barrido_output_dto.py (módulo 122)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BarridoOutputDTO:
    reenviados: tuple[str, ...] = ()  # trabajo_id
    fallidos: tuple[str, ...] = ()
```

```python
# informes/application/barrer_encargos_use_case/i_barrer_encargos_use_case.py (módulo 122)
from abc import ABC, abstractmethod

from informes.application.barrer_encargos_use_case.dtos.barrer_encargos_input_dto import BarrerEncargosInputDTO
from informes.application.barrer_encargos_use_case.dtos.barrido_output_dto import BarridoOutputDTO


class IBarrerEncargosUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: BarrerEncargosInputDTO) -> BarridoOutputDTO: ...
```

```python
# informes/application/barrer_encargos_use_case/barrer_encargos_use_case.py (módulo 122)
#
# El timeout de la saga. Un encargo puede quedarse sin respuesta (el maquetador caído más que el timeout, el mensaje en
# su DLQ sin que pudiera contestar, una respuesta perdida en otra DLQ): nadie lo cerraría nunca. Beat lo barre cada
# pocos minutos: lo que lleva más de `timeout` en curso se REENVÍA (otro encargo del mismo trabajo) mientras queden
# intentos, y si no, se da por FALLIDO con su compensación (InformeFallidoEvent).
from datetime import timedelta

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from informes.application.barrer_encargos_use_case.dtos.barrer_encargos_input_dto import BarrerEncargosInputDTO
from informes.application.barrer_encargos_use_case.dtos.barrido_output_dto import BarridoOutputDTO
from informes.application.barrer_encargos_use_case.i_barrer_encargos_use_case import IBarrerEncargosUseCase
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
from informes.application.shared.con_estadisticas import datos_del_mes
from informes.application.shared.encargador import Encargador
from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository


class BarrerEncargosUseCase(IBarrerEncargosUseCase):
    """Lo pide la tarea periódica barrer_encargos (Beat), sin persona: no exige rol."""

    def __init__(
        self,
        *,
        informes: IInformeCommandRepository,
        datos: IDatosDelInforme,
        encargos: IEncargosDeMaquetacion,
        encargador: Encargador,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        timeout: float,
        intentos: int,
        estadisticas: IEstadisticasDelInforme | None = None,
    ):
        self.informes, self.datos, self.encargos, self.encargador = informes, datos, encargos, encargador
        self.eventos, self.uow, self.reloj = eventos, uow, reloj
        self.timeout, self.intentos, self.estadisticas = timeout, intentos, estadisticas

    def ejecutar(self, entrada: BarrerEncargosInputDTO) -> BarridoOutputDTO:
        ahora = self.reloj.ahora()
        reenviados, fallidos = [], []
        for candidato in self.informes.en_curso_desde_antes_de(ahora - timedelta(seconds=self.timeout), entrada.limite):
            quedan = candidato.intentos < self.intentos
            datos = datos_del_mes(self.datos, self.estadisticas, candidato.hogar_id, candidato.mes) if quedan else None
            with self.uow:  # uno a uno: cada informe, con su hogar bloqueado, en su transacción
                informe = self.informes.del_trabajo(candidato.trabajo_id)
                if informe is None or not informe.vencido(ahora, self.timeout):
                    continue  # mientras tanto llegó la respuesta (o lo reenvió otro barrido)
                if informe.intentos < self.intentos and datos is not None:
                    informe.reenviar(ahora)
                    self.informes.guardar_encargo(informe)
                    self.encargos.encargar(self.encargador.encargo(informe, datos))
                    reenviados.append(informe.trabajo_id)
                else:
                    informe.fallar(f"Sin respuesta del maquetador tras {informe.intentos} intentos")
                    self.informes.guardar_encargo(informe)
                    self.eventos.publicar(self.encargador.fallo(informe))
                    fallidos.append(informe.trabajo_id)
        return BarridoOutputDTO(tuple(reenviados), tuple(fallidos))
```

### 6.4 La persistencia

`InformeMensual` gana los campos del encargo. El `trabajo_id` es único (es el `correlation_id` de los mensajes), y un índice parcial sobre lo que está en curso hace que el barrido, cada 5 minutos, no recorra años de informes:

```diff
diff --git a/backend/informes/infrastructure/database/models/informe_mensual_model.py b/backend/informes/infrastructure/database/models/informe_mensual_model.py
index ef040bd..ac3ae80 100644
--- a/backend/informes/infrastructure/database/models/informe_mensual_model.py
+++ b/backend/informes/infrastructure/database/models/informe_mensual_model.py
@@ -1,4 +1,4 @@
-# informes/infrastructure/database/models/informe_mensual_model.py — ruta_informe vive aquí: la migración 0001 la usa como informes.models.ruta_informe (módulos 78 y 88)
+# informes/infrastructure/database/models/informe_mensual_model.py — ruta_informe vive aquí: la migración 0001 la usa como informes.models.ruta_informe (módulos 78, 88 y 122)
 import uuid
 
 from django.conf import settings
@@ -8,6 +8,7 @@ from django.utils.translation import gettext_lazy as _
 
 from core.models import ModeloConFechas
 from hogares.models import Hogar
+from informes.domain.enums.estado_del_informe import EstadoDelInforme
 
 
 def ruta_informe(instancia: "InformeMensual", nombre: str) -> str:
@@ -15,6 +16,15 @@ def ruta_informe(instancia: "InformeMensual", nombre: str) -> str:
     return f"informes/{instancia.hogar_id}/{instancia.mes:%Y-%m}-{uuid.uuid4().hex[:8]}.pdf"
 
 
+ESTADOS = [
+    (EstadoDelInforme.PENDIENTE.value, _("pendiente")),
+    (EstadoDelInforme.ENCARGADO.value, _("encargado")),
+    (EstadoDelInforme.LISTO.value, _("listo")),
+    (EstadoDelInforme.FALLIDO.value, _("fallido")),
+]
+EN_CURSO = [EstadoDelInforme.PENDIENTE.value, EstadoDelInforme.ENCARGADO.value]
+
+
 class InformeMensual(ModeloConFechas):
     hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="informes")
     mes = models.DateField(_("mes"))
@@ -24,6 +34,16 @@ class InformeMensual(ModeloConFechas):
         settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
     )
     enviado_en = models.DateTimeField(null=True, blank=True)  # el automático se manda una vez (Informe.mandar)
+    # ── Módulo 122: el encargo al maquetador por la cola (Informe es su process manager) ──
+    estado = models.CharField(max_length=10, choices=ESTADOS, default=EstadoDelInforme.LISTO.value)
+    trabajo_id = models.UUIDField(null=True, blank=True, unique=True)  # el correlation_id de los mensajes
+    encargado_en = models.DateTimeField(null=True, blank=True)  # el último envío: desde aquí cuenta el timeout
+    intentos = models.PositiveSmallIntegerField(default=0)
+    pedido_por = models.ForeignKey(  # quién pidió el encargo en curso (null: Beat)
+        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
+    )
+    enviar_al_terminar = models.BooleanField(default=False)
+    motivo = models.CharField(max_length=200, blank=True)  # por qué falló el último
 
     class Meta:
         verbose_name = _("informe mensual")
@@ -33,6 +53,10 @@ class InformeMensual(ModeloConFechas):
             models.UniqueConstraint(fields=["hogar", "mes"], name="informe_unico_por_mes"),
             models.CheckConstraint(condition=Q(mes__day=1), name="informe_mes_dia_1"),
         ]
+        indexes = [
+            # El barrido de Beat solo mira los encargos en curso: índice parcial, pequeño aunque haya años de informes
+            models.Index(fields=["encargado_en"], condition=Q(estado__in=EN_CURSO), name="informe_encargo_en_curso"),
+        ]
 
     def __str__(self):
         return f"{self.hogar} {self.mes:%Y-%m}"
```

La migración, `backend/informes/migrations/0003_encargo_al_maquetador.py` (`uv run python manage.py makemigrations informes -n encargo_al_maquetador`, desde `backend/`):

```python
# backend/informes/migrations/0003_encargo_al_maquetador.py
# Generated by Django 6.1.2 on 2026-11-26 13:24

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hogares", "0002_initial"),
        ("informes", "0002_informemensual_enviado_en"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="informemensual",
            name="encargado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="enviar_al_terminar",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="estado",
            field=models.CharField(
                choices=[
                    ("pendiente", "pendiente"),
                    ("encargado", "encargado"),
                    ("listo", "listo"),
                    ("fallido", "fallido"),
                ],
                default="listo",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="intentos",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="motivo",
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="pedido_por",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="informemensual",
            name="trabajo_id",
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
        migrations.AddIndex(
            model_name="informemensual",
            index=models.Index(
                condition=models.Q(("estado__in", ["pendiente", "encargado"])),
                fields=["encargado_en"],
                name="informe_encargo_en_curso",
            ),
        ),
    ]
```

```diff
diff --git a/backend/informes/infrastructure/database/mappers/informe_mapper.py b/backend/informes/infrastructure/database/mappers/informe_mapper.py
index 5feb158..d45ceb2 100644
--- a/backend/informes/infrastructure/database/mappers/informe_mapper.py
+++ b/backend/informes/infrastructure/database/mappers/informe_mapper.py
@@ -1,6 +1,7 @@
-# informes/infrastructure/database/mappers/informe_mapper.py — fila → BO (módulo 88)
+# informes/infrastructure/database/mappers/informe_mapper.py — fila → BO (módulos 88 y 122)
 from core.domain.vo.mes import Mes
 from informes.domain.bo.informe import Informe
+from informes.domain.enums.estado_del_informe import EstadoDelInforme
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
 
 
@@ -13,4 +14,19 @@ def informe_a_bo(fila: InformeMensualModel) -> Informe:
         generado_por_id=fila.generado_por_id,
         enviado_en=fila.enviado_en,
         id=fila.pk,
+        estado=EstadoDelInforme(fila.estado),
+        trabajo_id=str(fila.trabajo_id) if fila.trabajo_id else None,
+        encargado_en=fila.encargado_en,
+        intentos=fila.intentos,
+        pedido_por_id=fila.pedido_por_id,
+        enviar_al_terminar=fila.enviar_al_terminar,
+        motivo=fila.motivo,
     )
+
+
+def bo_a_fila(informe: Informe, fila: InformeMensualModel) -> None:
+    """Lo que cambia del informe (el archivo, aparte: lo pone quien lo sube)."""
+    fila.generado_por_id, fila.tamano, fila.enviado_en = informe.generado_por_id, informe.tamano, informe.enviado_en
+    fila.estado, fila.trabajo_id, fila.encargado_en = informe.estado, informe.trabajo_id, informe.encargado_en
+    fila.intentos, fila.pedido_por_id = informe.intentos, informe.pedido_por_id
+    fila.enviar_al_terminar, fila.motivo = informe.enviar_al_terminar, informe.motivo
```

```diff
diff --git a/backend/informes/infrastructure/database/repositories/informe_command_repository_orm.py b/backend/informes/infrastructure/database/repositories/informe_command_repository_orm.py
index b44fa07..2c8fce1 100644
--- a/backend/informes/infrastructure/database/repositories/informe_command_repository_orm.py
+++ b/backend/informes/infrastructure/database/repositories/informe_command_repository_orm.py
@@ -1,11 +1,14 @@
-# informes/infrastructure/database/repositories/informe_command_repository_orm.py — IInformeCommandRepository con el ORM (módulo 88)
+# informes/infrastructure/database/repositories/informe_command_repository_orm.py — IInformeCommandRepository con el ORM (módulos 88 y 122)
+from datetime import datetime
+
 from django.core.files.base import ContentFile
 
 from core.domain.vo.mes import Mes
 from hogares.models import Hogar as HogarModel
 from informes.domain.bo.informe import Informe
 from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository
-from informes.infrastructure.database.mappers.informe_mapper import informe_a_bo
+from informes.infrastructure.database.mappers.informe_mapper import bo_a_fila, informe_a_bo
+from informes.infrastructure.database.models.informe_mensual_model import EN_CURSO
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
 
 
@@ -25,15 +28,42 @@ class InformeCommandRepositoryORM(IInformeCommandRepository):
         return campo.storage.save(destino, ContentFile(pdf))  # ruta_informe: un nombre nuevo cada vez
 
     def guardar(self, informe: Informe, archivo: str) -> str | None:
-        fila = InformeMensualModel.objects.filter(pk=informe.id).first() or InformeMensualModel(
-            hogar_id=informe.hogar_id, mes=informe.mes.inicio
-        )
+        fila = self._fila(informe)
         anterior = fila.archivo.name or None
-        fila.generado_por_id, fila.tamano, fila.enviado_en = informe.generado_por_id, informe.tamano, informe.enviado_en
+        bo_a_fila(informe, fila)
         fila.archivo.name = archivo
         fila.save()
         informe.id, informe.archivo = fila.pk, fila.archivo.name
-        return anterior
+        return anterior if anterior != archivo else None
+
+    def guardar_encargo(self, informe: Informe) -> None:
+        fila = self._fila(informe)
+        bo_a_fila(informe, fila)
+        fila.save()
+        informe.id = fila.pk
+
+    def del_trabajo(self, trabajo_id: str) -> Informe | None:
+        hogar_id = InformeMensualModel.objects.filter(trabajo_id=trabajo_id).values_list("hogar_id", flat=True).first()
+        if hogar_id is None:
+            return None
+        HogarModel.objects.select_for_update().filter(pk=hogar_id).exists()  # como del_mes: el hogar, bloqueado
+        fila = InformeMensualModel.objects.filter(trabajo_id=trabajo_id).first()
+        return None if fila is None else informe_a_bo(fila)
+
+    def confirmar_encargos(self, trabajo_ids: list[str]) -> int:
+        # Un UPDATE condicional: solo los que siguen PENDIENTES (uno que ya está LISTO no vuelve atrás)
+        return InformeMensualModel.objects.filter(trabajo_id__in=trabajo_ids, estado="pendiente").update(
+            estado="encargado"
+        )
+
+    def en_curso_desde_antes_de(self, momento: datetime, limite: int = 100) -> list[Informe]:
+        filas = InformeMensualModel.objects.filter(estado__in=EN_CURSO, encargado_en__lt=momento)
+        return [informe_a_bo(f) for f in filas.order_by("encargado_en")[:limite]]
+
+    def _fila(self, informe: Informe) -> InformeMensualModel:
+        return InformeMensualModel.objects.filter(pk=informe.id).first() or InformeMensualModel(
+            hogar_id=informe.hogar_id, mes=informe.mes.inicio
+        )
 
     def descartar(self, archivo: str) -> None:
         # (y no "si hubo una excepción": un on_commit que falle llega aquí con el informe ya guardado)
```

- **`confirmar_encargos`** es un `UPDATE` condicional (solo los que siguen `PENDIENTE`): un informe que ya está `LISTO` no vuelve atrás aunque la *signal* llegue tarde.
- **`guardar` no devuelve como "anterior" el mismo archivo que acaba de guardar**: el 78 borra el PDF anterior al confirmar, y con la misma clave borraría el nuevo.

Y lo que se lista y se descarga: lo que **tiene PDF**. Un informe encargado por primera vez no aparece hasta que está `LISTO` (y su `GET` da 404, como en el 78 mientras no existía); uno que se está regenerando sigue sirviendo el anterior. La coordinadora tampoco vuelve a encargar lo que está en curso, pero sí lo `FALLIDO` sin PDF:

```diff
diff --git a/backend/informes/infrastructure/database/repositories/informe_query_service_orm.py b/backend/informes/infrastructure/database/repositories/informe_query_service_orm.py
index 1b28b7c..303711c 100644
--- a/backend/informes/infrastructure/database/repositories/informe_query_service_orm.py
+++ b/backend/informes/infrastructure/database/repositories/informe_query_service_orm.py
@@ -1,10 +1,18 @@
-# informes/infrastructure/database/repositories/informe_query_service_orm.py — IInformeQueryService con el ORM (módulo 88)
+# informes/infrastructure/database/repositories/informe_query_service_orm.py — IInformeQueryService con el ORM (módulos 88
+# y 122)
+from django.db.models import Q
+
 from finanzas.models import Movimiento as MovimientoModel
 from hogares.models import Hogar as HogarModel
 from informes.domain.read_models.informe_listado import InformeListado
 from informes.domain.repositories.i_informe_query_service import IInformeQueryService
+from informes.infrastructure.database.models.informe_mensual_model import EN_CURSO
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
 
+# Módulo 122: un informe encargado por primera vez no tiene PDF todavía. Se lista y se descarga lo que tiene PDF (el
+# de un regenerado en curso o fallido, el anterior); la API no cambia
+CON_PDF = ~Q(archivo="")
+
 
 def _a_read_model(i: InformeMensualModel) -> InformeListado:
     return InformeListado(i.pk, i.mes, i.archivo.name, i.tamano, i.generado_por_id, i.creado, i.actualizado)
@@ -12,10 +20,10 @@ def _a_read_model(i: InformeMensualModel) -> InformeListado:
 
 class InformeQueryServiceORM(IInformeQueryService):
     def listar(self, hogar_id):
-        return [_a_read_model(i) for i in InformeMensualModel.objects.filter(hogar_id=hogar_id)]
+        return [_a_read_model(i) for i in InformeMensualModel.objects.filter(CON_PDF, hogar_id=hogar_id)]
 
     def detalle(self, hogar_id, mes):
-        fila = InformeMensualModel.objects.filter(hogar_id=hogar_id, mes=mes.inicio).first()
+        fila = InformeMensualModel.objects.filter(CON_PDF, hogar_id=hogar_id, mes=mes.inicio).first()
         return None if fila is None else _a_read_model(fila)
 
     def zonas_horarias(self):
@@ -23,9 +31,11 @@ class InformeQueryServiceORM(IInformeQueryService):
 
     def hogares_sin_informe(self, mes, zona):
         con_movimientos = MovimientoModel.objects.del_mes(mes.inicio).values("hogar_id").distinct()
-        # si Beat la lanza otra vez en la hora siguiente (o se reinicia), no se repite nada
+        # si Beat la lanza otra vez en la hora siguiente (o se reinicia), no se repite nada. Módulo 122: tampoco los que
+        # tienen un encargo en curso; uno FALLIDO sin PDF sí se vuelve a encargar (su reserva se liberó al fallar)
+        ya = InformeMensualModel.objects.filter(mes=mes.inicio).filter(CON_PDF | Q(estado__in=EN_CURSO))
         sin_informe = HogarModel.objects.filter(zona_horaria=zona, pk__in=con_movimientos).exclude(
-            informes__mes=mes.inicio
+            pk__in=ya.values("hogar_id")
         )
         return list(sin_informe.values_list("pk", flat=True))
 
```

### 6.5 El *claim check*: `EntregasEnElAlmacen`

```python
# informes/infrastructure/storage/entregas_en_el_almacen.py — IEntregas con el almacenamiento de Django (módulo 122)
#
# El claim check con una valet key: Django firma una URL de subida (PUT) a SU bucket, para una clave y por un rato, y
# el maquetador sube ahí. El maquetador no tiene credenciales de S3 (ni de nada de Django), y Django no tiene que leer
# el almacenamiento de otro servicio: el PDF es un dato de Django desde el primer byte.
#
# La URL viaja en el encargo (y se queda en el outbox, en el broker y, si acaba ahí, en la DLQ): es un permiso de
# escritura sobre UNA clave que caduca con el encargo. Quien la tenga solo puede escribir ese PDF, que Django
# comprueba (tamaño, SHA-256 y cabecera de PDF) antes de darlo por bueno.
import hashlib
import uuid
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import default_storage

from core.domain.vo.mes import Mes
from informes.application.ports.i_entregas import IEntregas
from informes.domain.vo.encargo_de_maquetacion import Entrega, ProblemaDeEntrega

TIPO = "application/pdf"


def ruta_de_entrega(hogar_id: int, mes: Mes, trabajo_id: str) -> str:
    """Fija por trabajo (no aleatoria, como ruta_informe): repetir el trabajo (un reenvío, una entrega repetida)
    sobrescribe el mismo objeto, no deja otro. Junto a los demás PDF del hogar."""
    return f"informes/{hogar_id}/{mes.inicio:%Y-%m}-{uuid.UUID(trabajo_id).hex}.pdf"


class EntregasEnElAlmacen(IEntregas):
    def __init__(self, almacen=None):
        self.almacen = almacen or default_storage

    def clave(self, hogar_id: int, mes: Mes, trabajo_id: str) -> str:
        return ruta_de_entrega(hogar_id, mes, trabajo_id)

    def preparar(self, hogar_id: int, mes: Mes, trabajo_id: str, validez: timedelta) -> Entrega:
        clave = self.clave(hogar_id, mes, trabajo_id)
        conexion = getattr(self.almacen, "connection", None)  # S3Storage (django-storages): el recurso de boto3
        if conexion is None:
            raise ImproperlyConfigured(
                f"INFORMES_MAQUETADOR=cola necesita un almacenamiento S3 (URLs de subida firmadas); hay {self.almacen!r}"
            )
        url = conexion.meta.client.generate_presigned_url(
            "put_object",
            # El Content-Type va en la firma: el maquetador tiene que subir exactamente un application/pdf
            Params={
                "Bucket": self.almacen.bucket_name,
                "Key": self.almacen._normalize_name(clave),
                "ContentType": TIPO,
            },
            ExpiresIn=int(validez.total_seconds()),
            HttpMethod="PUT",
        )
        return Entrega(url=url, clave=clave)

    def comprobar(self, clave: str, tamano: int, sha256: str) -> ProblemaDeEntrega | None:
        if not self.almacen.exists(clave):
            return ProblemaDeEntrega("no hay nada en la clave")
        with self.almacen.open(clave, "rb") as f:
            contenido = f.read()
        if not contenido.startswith(b"%PDF-"):
            return ProblemaDeEntrega("no es un PDF")
        # Un PDF, pero no el de esta respuesta: otra subida del mismo trabajo lo ha sustituido
        if len(contenido) != tamano:
            return ProblemaDeEntrega(f"{len(contenido)} bytes, no {tamano}", sustituida=True)
        if hashlib.sha256(contenido).hexdigest() != sha256.lower():
            return ProblemaDeEntrega("el SHA-256 no es el de la respuesta", sustituida=True)
        return None
```

- **La clave, fija por trabajo** (`informes/<hogar>/<mes>-<trabajo>.pdf`), y no aleatoria como `ruta_informe` del 78: repetir el trabajo sobrescribe el mismo objeto.
- **La URL**, con `generate_presigned_url("put_object", …)` del cliente de boto3 que ya usa django-storages, **con el `ContentType` en la firma**: el maquetador tiene que subir exactamente un `application/pdf`. 🔎 boto3 firma con el *endpoint* **global** (`https://<bucket>.s3.amazonaws.com/…`), y así está en la lista del maquetador en producción (§10.1).
- **Sin S3** (un almacenamiento en disco o en memoria), `ImproperlyConfigured`: no hay URLs que firmar.
- **`comprobar`** lee el objeto y mira, en este orden, que haya algo, que empiece por `%PDF-` y que el tamaño y el SHA-256 sean los de la respuesta. Un PDF que no los tiene sale como `sustituida` (§6.3).
- **Sin comprobar aquí**: S3 contesta con una redirección temporal (307) al *endpoint* regional mientras se propaga el DNS de un *bucket* recién creado fuera de `us-east-1`, y el maquetador no sigue redirecciones (§8.3): la subida falla como reintentable y la URL nueva vuelve a ser la global. Si ves `HTTP 307` en el *log* de `maquetador-cola` con un *bucket* nuevo, espera a que se propague o firma con el *endpoint* regional (`S3_ENDPOINT_URL=https://s3.<región>.amazonaws.com`) y pon en `MAQUETADOR_ENTREGAS` el prefijo con el que salgan las URL.

### 6.6 La compensación

`FALLIDO` publica `InformeFallidoEvent`, y el publicador de eventos de informes lo traduce **al confirmar la transacción** (`on_commit`): borrar lo subido para ese trabajo (ningún informe lo referencia: solo se referencia al quedar `LISTO`), liberar la reserva de la coordinadora y avisar:

```diff
diff --git a/backend/informes/infrastructure/messaging/publicador_eventos_django.py b/backend/informes/infrastructure/messaging/publicador_eventos_django.py
index f7a4239..10d0ff4 100644
--- a/backend/informes/infrastructure/messaging/publicador_eventos_django.py
+++ b/backend/informes/infrastructure/messaging/publicador_eventos_django.py
@@ -1,12 +1,15 @@
-# informes/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de los informes (módulos 78 y 88)
+# informes/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de los informes (módulos 78, 88 y
+# 122)
 from celery import current_app
 from django.core.files.storage import default_storage
 from django.db import transaction
 from django.utils.module_loading import import_string
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
+from informes.domain.events.informe_fallido_event import InformeFallidoEvent
 from informes.domain.events.informe_generado_event import InformeGeneradoEvent
 from informes.domain.events.informe_pedido_event import InformePedidoEvent
+from informes.infrastructure.cache.reservas import liberar
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
 from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
 from informes.infrastructure.signals import informes_signals
@@ -28,6 +31,17 @@ def _generado(e: InformeGeneradoEvent) -> None:
             import_string(ENVIAR).enqueue(e.informe_id, usuario_id)
 
 
+def _fallido(e: InformeFallidoEvent) -> None:
+    """La compensación del encargo que no sale (módulo 122): lo que el maquetador hubiera subido para ese trabajo se
+    borra (ningún informe lo referencia: solo se referencia al quedar LISTO), la coordinadora puede volver a encargarlo
+    y se avisa a quien lo pidió, o a los miembros si era el del día 1."""
+    default_storage.delete(e.entrega)
+    liberar(e.hogar_id, e.mes)
+    informes_signals.informe_fallido.send_robust(
+        sender=InformeMensualModel, hogar_id=e.hogar_id, mes=e.mes.inicio, usuario_id=e.pedido_por_id, motivo=e.motivo
+    )
+
+
 class PublicadorEventosDjango(IPublicadorEventos):
     def publicar(self, *eventos: object) -> None:
         for evento in eventos:
@@ -40,5 +54,7 @@ class PublicadorEventosDjango(IPublicadorEventos):
                     )
                 case InformeGeneradoEvent():
                     transaction.on_commit(lambda e=evento: _generado(e))
+                case InformeFallidoEvent():
+                    transaction.on_commit(lambda e=evento: _fallido(e))
                 case _:
                     raise TypeError(f"Evento sin traducción: {evento!r}")
```

La reserva de la coordinadora del 78 sale a su módulo, con la operación nueva, `liberar`:

```python
# informes/infrastructure/cache/reservas.py — la reserva de la coordinadora del día 1 (módulos 26, 78 y 122)
from django.core.cache import cache

from core.domain.vo.mes import Mes

DURACION = 50 * 60  # caduca antes de la siguiente hora, que recoge los que fallaron


def _clave(hogar_id: int, mes: Mes) -> str:
    return f"informes:reservado:{hogar_id}:{mes}"


def reservar(hogar_id: int, mes: Mes) -> bool:
    """La coordinadora, relanzada dentro de la misma hora, no vuelve a encolar lo que ya encoló (cache.add: atómico)."""
    return cache.add(_clave(hogar_id, mes), 1, timeout=DURACION)


def liberar(hogar_id: int, mes: Mes) -> None:
    """Módulo 122: un encargo FALLIDO libera su reserva (la compensación): la siguiente pasada de la coordinadora
    puede volver a encargarlo, sin esperar a que caduque."""
    cache.delete(_clave(hogar_id, mes))
```

```diff
diff --git a/backend/informes/infrastructure/tasks/generar_informes_mensuales_task.py b/backend/informes/infrastructure/tasks/generar_informes_mensuales_task.py
index 324154a..5a740da 100644
--- a/backend/informes/infrastructure/tasks/generar_informes_mensuales_task.py
+++ b/backend/informes/infrastructure/tasks/generar_informes_mensuales_task.py
@@ -1,14 +1,15 @@
-# informes/infrastructure/tasks/generar_informes_mensuales_task.py — la coordinadora de Celery Beat (módulos 26, 78 y 88)
+# informes/infrastructure/tasks/generar_informes_mensuales_task.py — la coordinadora de Celery Beat (módulos 26, 78, 88 y
+# 122)
 import logging
 
 from celery import shared_task
-from django.core.cache import cache
 from django.utils import timezone
 
 from informes.application.listar_hogares_sin_informe_use_case.dtos.listar_hogares_sin_informe_input_dto import (
     ListarHogaresSinInformeInputDTO,
 )
 from informes.infrastructure import container
+from informes.infrastructure.cache.reservas import reservar
 from informes.infrastructure.tasks.generar_informe_task import generar_informe
 
 logger = logging.getLogger(__name__)
@@ -25,7 +26,7 @@ def generar_informes_mensuales() -> int:
         # "Sin informe" son los YA generados: relanzada dentro de la misma hora (Beat que se reinicia), volvería a
         # encolar los que siguen en la cola. La reserva lo evita; el email, de todas formas, sale una vez
         # (Informe.mandar). Caduca antes de la siguiente hora, que recoge los que fallaron.
-        if cache.add(f"informes:reservado:{hogar_id}:{mes}", 1, timeout=50 * 60):
+        if reservar(hogar_id, mes):
             generar_informe.delay(hogar_id, mes.inicio.isoformat())
             encolados += 1
     logger.info("Informes encolados: %s", encolados)
```

El aviso es una notificación nueva (76), a quien lo pidió o, si era el del día 1, a los miembros. **El motivo no va en el aviso**: es para el *log* (puede hablar de colas y de URLs); la persona solo necesita saber que no está y qué puede hacer:

```diff
diff --git a/backend/informes/infrastructure/signals/informes_signals.py b/backend/informes/infrastructure/signals/informes_signals.py
index 1da4bca..21922a4 100644
--- a/backend/informes/infrastructure/signals/informes_signals.py
+++ b/backend/informes/infrastructure/signals/informes_signals.py
@@ -1,5 +1,8 @@
-# informes/infrastructure/signals/informes_signals.py — el contrato con las notificaciones (módulos 78 y 88)
+# informes/infrastructure/signals/informes_signals.py — el contrato con las notificaciones (módulos 78, 88 y 122)
 from django.dispatch import Signal
 
 # Argumentos: informe, enviar (bool: si hay que mandarlo por email). Lo escuchan las notificaciones.
 informe_generado = Signal()
+# Módulo 122: un encargo que no ha salido. Argumentos: hogar_id, mes (date, día 1), usuario_id (quién lo pidió; None: el
+# del día 1) y motivo (para el log; no va en el aviso)
+informe_fallido = Signal()
```

```diff
diff --git a/backend/notificaciones/domain/enums/tipo_notificacion.py b/backend/notificaciones/domain/enums/tipo_notificacion.py
index 5d0bec7..58c7424 100644
--- a/backend/notificaciones/domain/enums/tipo_notificacion.py
+++ b/backend/notificaciones/domain/enums/tipo_notificacion.py
@@ -1,4 +1,4 @@
-# notificaciones/domain/enums/tipo_notificacion.py (módulos 76 y 88)
+# notificaciones/domain/enums/tipo_notificacion.py (módulos 76, 88 y 122)
 from enum import StrEnum
 
 
@@ -11,3 +11,4 @@ class TipoNotificacion(StrEnum):
     IMPORTACION_ERROR = "importacion_error"
     PRESUPUESTO_SUPERADO = "presupuesto_superado"
     INFORME_LISTO = "informe_listo"
+    INFORME_FALLIDO = "informe_fallido"  # módulo 122: el encargo al maquetador no salió
```

```diff
diff --git a/backend/notificaciones/infrastructure/database/models/notificacion_model.py b/backend/notificaciones/infrastructure/database/models/notificacion_model.py
index d3cbbd2..fad4393 100644
--- a/backend/notificaciones/infrastructure/database/models/notificacion_model.py
+++ b/backend/notificaciones/infrastructure/database/models/notificacion_model.py
@@ -1,4 +1,4 @@
-# notificaciones/infrastructure/database/models/notificacion_model.py (módulos 76 y 88)
+# notificaciones/infrastructure/database/models/notificacion_model.py (módulos 76, 88 y 122)
 from django.conf import settings
 from django.db import models
 from django.db.models import Q
@@ -18,6 +18,7 @@ class Notificacion(ModeloConFechas):
         IMPORTACION_ERROR = "importacion_error", _("Error en una importación")
         PRESUPUESTO_SUPERADO = "presupuesto_superado", _("Presupuesto superado")
         INFORME_LISTO = "informe_listo", _("Informe mensual disponible")
+        INFORME_FALLIDO = "informe_fallido", _("No se ha podido generar un informe")  # módulo 122
 
     usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notificaciones")
     hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
```

`backend/notificaciones/migrations/0002_informe_fallido.py` (`uv run python manage.py makemigrations notificaciones -n informe_fallido`):

```python
# backend/notificaciones/migrations/0002_informe_fallido.py
# Generated by Django 6.1.2 on 2026-11-26 13:31

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notificaciones", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="notificacion",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("ticket_procesado", "Ticket procesado"),
                    ("ticket_revisar", "Ticket pendiente de revisión"),
                    ("ticket_error", "Error al procesar un ticket"),
                    ("importacion_lista", "Importación lista para revisar"),
                    ("importacion_completada", "Importación completada"),
                    ("importacion_error", "Error en una importación"),
                    ("presupuesto_superado", "Presupuesto superado"),
                    ("informe_listo", "Informe mensual disponible"),
                    ("informe_fallido", "No se ha podido generar un informe"),
                ],
                max_length=30,
            ),
        ),
    ]
```

```diff
diff --git a/backend/notificaciones/infrastructure/signals/receivers.py b/backend/notificaciones/infrastructure/signals/receivers.py
index 4325970..87787b6 100644
--- a/backend/notificaciones/infrastructure/signals/receivers.py
+++ b/backend/notificaciones/infrastructure/signals/receivers.py
@@ -1,5 +1,5 @@
 # notificaciones/infrastructure/signals/receivers.py — lo que pasa en las demás apps (sus signals), convertido en
-# avisos para las personas (módulos 15, 76 y 88)
+# avisos para las personas (módulos 15, 76, 88 y 122)
 #
 # Las demás apps no saben que existen las notificaciones: solo emiten señales. Estos receivers son adapters de
 # entrada: eligen el texto y los destinatarios y piden NotificarUseCase; los avisos efímeros (refrescar una
@@ -25,7 +25,7 @@ from importaciones.infrastructure.signals.importaciones_signals import (
     importacion_terminada,
 )
 from importaciones.models import Importacion
-from informes.infrastructure.signals.informes_signals import informe_generado
+from informes.infrastructure.signals.informes_signals import informe_fallido, informe_generado
 from notificaciones.application.notificar_use_case.dtos.notificar_input_dto import NotificarInputDTO
 from notificaciones.domain.enums.tipo_notificacion import TipoNotificacion as T
 from notificaciones.infrastructure import container
@@ -202,6 +202,22 @@ def al_generar_informe(sender, informe, **kwargs):
     )
 
 
+@receiver(informe_fallido, dispatch_uid="notif_informe_fallido")
+def al_fallar_informe(sender, hogar_id, mes, usuario_id, **kwargs):
+    # Módulo 122: a quien lo pidió; el del día 1 (sin nadie detrás), a los miembros. El motivo no va en el aviso: es
+    # para el log (puede hablar de colas y de URLs); la persona solo necesita saber que no está y qué puede hacer
+    destinatarios = {"usuarios": (usuario_id,)} if usuario_id else {"miembros_de": hogar_id}
+    notificar(
+        **destinatarios,
+        tipo=T.INFORME_FALLIDO,
+        titulo=_("No se ha podido generar el informe de %(mes)s"),
+        mensaje=_("Vuelve a pedirlo en un rato desde Informes."),
+        contexto={"mes": f"{mes:%m/%Y}"},
+        hogar_id=hogar_id,
+        enlace=f"/hogares/{hogar_id}/informes",
+    )
+
+
 # ── Sesiones (módulo 92) ──
 @receiver(sesiones_cerradas, dispatch_uid="notif_sesiones_cerradas")
 def al_cerrar_sesiones(sender, sids, **kwargs):
```

El tipo nuevo cambia el esquema de la API (`tipo` de las notificaciones), y con él los tipos de Angular, regenerados con openapi-typescript como siempre:

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index 06d453b..b1feda6 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -4627,6 +4627,7 @@ paths:
           - importacion_completada
           - importacion_error
           - importacion_lista
+          - informe_fallido
           - informe_listo
           - presupuesto_superado
           - ticket_error
@@ -4641,6 +4642,7 @@ paths:
           * `importacion_error` - Error en una importación
           * `presupuesto_superado` - Presupuesto superado
           * `informe_listo` - Informe mensual disponible
+          * `informe_fallido` - No se ha podido generar un informe
       tags:
       - notificaciones
       security:
@@ -6398,6 +6400,7 @@ components:
       - importacion_error
       - presupuesto_superado
       - informe_listo
+      - informe_fallido
       type: string
       description: |-
         * `ticket_procesado` - Ticket procesado
@@ -6408,6 +6411,7 @@ components:
         * `importacion_error` - Error en una importación
         * `presupuesto_superado` - Presupuesto superado
         * `informe_listo` - Informe mensual disponible
+        * `informe_fallido` - No se ha podido generar un informe
     NuevaPasswordRequest:
       type: object
       properties:
```

```diff
diff --git a/frontend/src/app/core/api/esquema.ts b/frontend/src/app/core/api/esquema.ts
index ec55b50..77290f0 100644
--- a/frontend/src/app/core/api/esquema.ts
+++ b/frontend/src/app/core/api/esquema.ts
@@ -2712,9 +2712,10 @@ export interface components {
          *     * `importacion_error` - Error en una importación
          *     * `presupuesto_superado` - Presupuesto superado
          *     * `informe_listo` - Informe mensual disponible
+         *     * `informe_fallido` - No se ha podido generar un informe
          * @enum {string}
          */
-        NotificacionTipoEnum: "ticket_procesado" | "ticket_revisar" | "ticket_error" | "importacion_lista" | "importacion_completada" | "importacion_error" | "presupuesto_superado" | "informe_listo";
+        NotificacionTipoEnum: "ticket_procesado" | "ticket_revisar" | "ticket_error" | "importacion_lista" | "importacion_completada" | "importacion_error" | "presupuesto_superado" | "informe_listo" | "informe_fallido";
         NuevaPasswordRequest: {
             uid: string;
             token: string;
@@ -7133,8 +7134,9 @@ export interface operations {
                  *     * `importacion_error` - Error en una importación
                  *     * `presupuesto_superado` - Presupuesto superado
                  *     * `informe_listo` - Informe mensual disponible
+                 *     * `informe_fallido` - No se ha podido generar un informe
                  */
-                tipo?: "importacion_completada" | "importacion_error" | "importacion_lista" | "informe_listo" | "presupuesto_superado" | "ticket_error" | "ticket_procesado" | "ticket_revisar";
+                tipo?: "importacion_completada" | "importacion_error" | "importacion_lista" | "informe_fallido" | "informe_listo" | "presupuesto_superado" | "ticket_error" | "ticket_procesado" | "ticket_revisar";
             };
             header?: never;
             path?: never;
```

### 6.7 La cola en Django: nombres, mensajes y el *adapter* del *outbox*

Los nombres del canal, los mismos que las definiciones (un test lo comprueba, §12.5) y que AsyncAPI:

```python
# informes/infrastructure/cola/nombres.py — los nombres del canal del maquetador en RabbitMQ (módulo 122)
#
# Los mismos que infra/rabbitmq/definitions.json (un test lo comprueba) y que contratos/asyncapi/maquetador.yaml.
VHOST = "/servicios"
EXCHANGE_ENCARGOS = "maquetador.encargos"  # direct; lo escribe el relay (gastos-comandos)
CLAVE_ENCARGOS = "maquetador.encargos"
COLA_RESPUESTAS = "gastos.informes.respuestas"  # el reply_to: una cola DURADERA de Django
COLA_RESPUESTAS_DLQ = "gastos.informes.respuestas.dlq"
MAQUETADOR = "maquetador"  # el user_id que tiene que traer una respuesta (lo comprueba RabbitMQ al publicar)
VERSION_DEL_ESQUEMA = "1"  # cabecera x-version-esquema
```

Los mensajes, en su contrato (§7). El encargo reutiliza el *mapper* del *adapter* de gRPC (`a_peticion`): los datos del informe se traducen al contrato en **un** sitio. La respuesta se lee **ignorando los campos que no conoce** (uno nuevo del maquetador no rompe a Django), y un tipo desconocido, un JSON roto o un trabajo que no es el del `correlation_id` no valen:

```python
# informes/infrastructure/cola/mensajes.py — los mensajes de la cola del maquetador, en su contrato (módulo 122)
#
# El contrato es el de contratos/gastos/maquetador/v1/maquetador.proto (los mismos datos que por gRPC) y en la cola
# viaja su JSON canónico. Se reutiliza el mapper del adapter de gRPC (a_peticion): los datos del informe se traducen al
# contrato en un solo sitio.
from google.protobuf import json_format

from informes.application.recibir_maquetacion_use_case.dtos.respuesta_de_maquetacion_input_dto import (
    RespuestaDeMaquetacionInputDTO,
)
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion
from informes.infrastructure.cola.nombres import COLA_RESPUESTAS, VERSION_DEL_ESQUEMA
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from informes.infrastructure.grpc.mensajes import a_peticion

ENCARGO = pb.MaquetarInformeEncargo.DESCRIPTOR.full_name  # gastos.maquetador.v1.MaquetarInformeEncargo
MAQUETADO = pb.InformeMaquetado.DESCRIPTOR.full_name
FALLIDA = pb.MaquetacionFallida.DESCRIPTOR.full_name


class MensajeNoValidoException(Exception):
    """Un mensaje que no se puede leer: va a la DLQ (reintentarlo daría lo mismo)."""


def encargo(e: EncargoDeMaquetacion) -> tuple[dict, dict]:
    """(el cuerpo, las propiedades AMQP) del encargo."""
    m = pb.MaquetarInformeEncargo(
        trabajo_id=e.trabajo_id,
        peticion=a_peticion(e.datos, None),
        entrega=pb.Entrega(url=e.entrega.url, clave=e.entrega.clave),
    )
    m.generado_en.FromDatetime(e.generado_en)
    propiedades = {
        "message_id": f"{e.trabajo_id}.{e.intento}",  # cada intento, un mensaje
        "correlation_id": e.trabajo_id,  # el trabajo: lo que vuelve en la respuesta
        "reply_to": COLA_RESPUESTAS,
        # Lo que el broker lo guarda sin entregar: pasado ese tiempo ya se habrá reenviado o dado por fallido. Y en una
        # cabecera, el momento exacto, por si espera en una cola de reintentos (allí la caducidad no cuenta)
        "expiration": str(max(1, int((e.caduca_en - e.generado_en).total_seconds() * 1000))),
        "timestamp": int(e.generado_en.timestamp()),
        "headers": {
            "x-version-esquema": VERSION_DEL_ESQUEMA,
            "x-caduca": e.caduca_en.isoformat(),
            "x-intento": e.intento,
        },
    }
    return json_format.MessageToDict(m), propiedades


def respuesta(tipo: str, cuerpo: bytes, correlation_id: str | None) -> RespuestaDeMaquetacionInputDTO:
    """La respuesta del maquetador. Lee el JSON canónico ignorando lo que no conoce (un campo nuevo del maquetador no
    rompe a Django). Un tipo desconocido, un JSON roto o un trabajo que no es el del correlation_id: no vale."""
    clases = {MAQUETADO: pb.InformeMaquetado, FALLIDA: pb.MaquetacionFallida}
    if tipo not in clases:
        raise MensajeNoValidoException(f"tipo desconocido: {tipo!r}")
    try:
        m = json_format.Parse(cuerpo, clases[tipo](), ignore_unknown_fields=True)
    except (json_format.ParseError, UnicodeDecodeError) as e:
        raise MensajeNoValidoException(f"{tipo}: {e}") from None
    if not m.trabajo_id or m.trabajo_id != correlation_id:
        raise MensajeNoValidoException(f"trabajo {m.trabajo_id!r} con correlation_id {correlation_id!r}")
    if tipo == MAQUETADO:
        return RespuestaDeMaquetacionInputDTO(m.trabajo_id, True, clave=m.clave, tamano=m.tamano, sha256=m.sha256)
    return RespuestaDeMaquetacionInputDTO(m.trabajo_id, False, motivo=m.motivo, reintentable=m.reintentable)
```

El *adapter* de `IEncargosDeMaquetacion`: no habla con RabbitMQ, escribe en el *outbox* con `IOutbox.comando()`:

```python
# informes/infrastructure/cola/encargos_por_outbox.py — IEncargosDeMaquetacion con el outbox de eventos (módulo 122)
#
# No habla con RabbitMQ: escribe el encargo en el outbox, en la transacción del use case. El relay (manage.py
# publicar_eventos) lo publica después, con su usuario (gastos-comandos) y con publisher confirms. Así el encargo sale
# si y solo si se guarda PENDIENTE, aunque RabbitMQ esté caído en ese momento (el dual write sin outbox: guardar el
# estado y publicar, y que una de las dos falle).
from eventos.application.ports.i_outbox import IOutbox
from eventos.domain.enums.destino import Destino
from eventos.domain.vo.mensaje import Mensaje
from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion
from informes.infrastructure.cola import mensajes
from informes.infrastructure.cola.nombres import CLAVE_ENCARGOS, EXCHANGE_ENCARGOS


class EncargosPorOutbox(IEncargosDeMaquetacion):
    def __init__(self, outbox: IOutbox):
        self.outbox = outbox

    def encargar(self, encargo: EncargoDeMaquetacion) -> None:
        cuerpo, propiedades = mensajes.encargo(encargo)
        self.outbox.comando(
            Mensaje(EXCHANGE_ENCARGOS, CLAVE_ENCARGOS, mensajes.ENCARGO, cuerpo, Destino.RABBITMQ, propiedades)
        )
```

Y el *adapter* de entrada que escucha la *signal* del *relay* (§5.4) y confirma los encargos:

```python
# informes/infrastructure/signals/receivers.py — adapter de entrada: lo que cuentan otras apps (módulo 122)
from django.dispatch import receiver

from eventos.infrastructure.signals.eventos_signals import comandos_publicados
from informes.application.confirmar_encargos_use_case.dtos.confirmar_encargos_input_dto import (
    ConfirmarEncargosInputDTO,
)
from informes.infrastructure import container
from informes.infrastructure.cola.mensajes import ENCARGO


@receiver(comandos_publicados, dispatch_uid="informes_encargos_publicados")
def al_publicar_comandos(sender, comandos, **kwargs):
    # El relay ya tiene la confirmación de RabbitMQ: los encargos de esos trabajos pasan a ENCARGADO
    trabajos = tuple(correlacion for tipo, correlacion in comandos if tipo == ENCARGO and correlacion)
    if trabajos:
        container.confirmar_encargos().ejecutar(ConfirmarEncargosInputDTO(trabajos))
```

```diff
diff --git a/backend/informes/apps.py b/backend/informes/apps.py
index d8319da..8bccc23 100644
--- a/backend/informes/apps.py
+++ b/backend/informes/apps.py
@@ -6,7 +6,9 @@ class InformesConfig(AppConfig):
 
     def ready(self):
         # Las tareas de Celery: Celery solo busca <app>.tasks y las nuestras están en infrastructure/tasks/ (módulo 87)
+        from .infrastructure.signals import receivers  # noqa: F401 — módulo 122: los encargos que publica el relay
         from .infrastructure.tasks import (  # noqa: F401
+            barrer_encargos_task,
             enviar_informe_task,
             generar_informe_task,
             generar_informes_mensuales_task,
```

### 6.8 El consumidor de las respuestas

Un *adapter* de entrada, como las tareas de Celery: lee la cola duradera `gastos.informes.respuestas` con `gastos-respuestas` y llama al *use case*:

```python
# informes/infrastructure/consumidores/respuestas_del_maquetador.py — adapter de entrada: las respuestas del maquetador
# por RabbitMQ (módulo 122)
#
# Lee la cola duradera gastos.informes.respuestas (el reply_to de los encargos) con el usuario gastos-respuestas, que
# solo puede leer esa cola (y medir su DLQ). Por cada mensaje:
# 1. ¿Quién lo publicó? El user_id lo comprobó RabbitMQ al publicarlo (tiene que ser el usuario de la conexión que lo
#    mandó): si no es `maquetador`, no es una respuesta, aunque lo parezca. A la DLQ.
# 2. ¿Se puede leer? Un tipo desconocido, un JSON roto o un trabajo que no es el del correlation_id: a la DLQ
#    (reject sin requeue: la política de la cola lo lleva a gastos.informes.respuestas.dlq). Reintentarlo daría lo mismo.
# 3. RecibirMaquetacionUseCase (el inbox: una respuesta repetida se descarta) y, después, el ack. Si el proceso muere
#    antes del ack, RabbitMQ la entrega otra vez: el use case la descarta o la procesa, nunca dos veces.
# Un error transitorio (la base de datos, el almacenamiento) se reintenta AQUÍ, con espera, sin devolver el mensaje a la
# cola: cada devolución cuenta para el delivery-limit de la quorum queue, y una caída larga de PostgreSQL mandaría
# respuestas buenas a la DLQ.
import logging
import threading
import time
from collections.abc import Callable

from django.db import DatabaseError
from kombu import Consumer, Queue
from opentelemetry import metrics
from opentelemetry.metrics import Observation

from informes.application.recibir_maquetacion_use_case.i_recibir_maquetacion_use_case import (
    IRecibirMaquetacionUseCase,
)
from informes.infrastructure.cola import mensajes
from informes.infrastructure.cola.nombres import COLA_RESPUESTAS, COLA_RESPUESTAS_DLQ, MAQUETADOR

logger = logging.getLogger(__name__)
medidor = metrics.get_meter("gastos.informes")
recibidas = medidor.create_counter(
    "gastos.informes.respuestas", unit="{mensaje}", description="Respuestas del maquetador, por resultado"
)
TRANSITORIOS = (DatabaseError, OSError)
MEDIR_CADA = 30.0  # s: la profundidad de la DLQ


class ConsumidorDeRespuestas:
    def __init__(
        self,
        conexion,
        *,
        recibir: Callable[[], IRecibirMaquetacionUseCase],
        prefetch: int = 10,
        emisor: str = MAQUETADOR,
        espera_maxima: float = 30.0,
    ):
        self.conexion, self.recibir, self.prefetch, self.emisor = conexion, recibir, prefetch, emisor
        self.espera_maxima = espera_maxima
        self.parar = threading.Event()
        self.en_dlq: int | None = None

    def procesar(self, mensaje) -> str:
        """Un mensaje, de principio a fin (ack o reject). Devuelve el resultado, para el log y la métrica."""
        props = mensaje.properties
        if props.get("user_id") != self.emisor:
            return self._a_la_dlq(mensaje, f"publicado por {props.get('user_id')!r}, no por {self.emisor!r}")
        try:
            respuesta = mensajes.respuesta(props.get("type"), mensaje.body, props.get("correlation_id"))
        except mensajes.MensajeNoValidoException as e:
            return self._a_la_dlq(mensaje, str(e))
        espera = 1.0
        while True:
            try:
                resultado = str(self.recibir().ejecutar(respuesta))
                break
            except TRANSITORIOS as e:
                if self.parar.is_set():
                    mensaje.requeue()  # al parar, vuelve a la cola: la procesará el siguiente
                    return "devuelta"
                logger.warning("Respuesta %s: %s; reintento en %.0f s", respuesta.trabajo_id, e, espera)
                self.parar.wait(espera)
                espera = min(espera * 2, self.espera_maxima)
        mensaje.ack()
        recibidas.add(1, {"resultado": resultado})
        return resultado

    def _a_la_dlq(self, mensaje, motivo: str) -> str:
        logger.error("Mensaje %s de %s a la DLQ: %s", mensaje.properties.get("message_id"), COLA_RESPUESTAS, motivo)
        mensaje.reject(requeue=False)
        recibidas.add(1, {"resultado": "dlq"})
        return "dlq"

    def escuchar(self) -> None:
        """Hasta que alguien llame a detener() (SIGTERM). Con prefetch: RabbitMQ no le manda más de `prefetch` sin ack."""
        canal = self.conexion.channel()
        cola = Queue(COLA_RESPUESTAS, channel=canal, no_declare=True)  # la topología es de las definiciones
        medida = 0.0
        with Consumer(
            canal, queues=[cola], on_message=self.procesar, prefetch_count=self.prefetch, accept=["application/json"]
        ):
            while not self.parar.is_set():
                if time.monotonic() - medida > MEDIR_CADA:
                    self.medir_dlq(canal)
                    medida = time.monotonic()
                try:
                    self.conexion.drain_events(timeout=1)
                except TimeoutError:
                    continue
        canal.close()

    def medir_dlq(self, canal) -> int:
        """Los mensajes que esperan en la DLQ de las respuestas (una declaración pasiva: no crea nada)."""
        self.en_dlq = canal.queue_declare(COLA_RESPUESTAS_DLQ, passive=True).message_count
        return self.en_dlq

    def detener(self) -> None:
        self.parar.set()

    def observar(self, _opciones):
        if self.en_dlq is not None:
            yield Observation(self.en_dlq, {"cola": COLA_RESPUESTAS_DLQ})


def registrar_metrica(consumidor: ConsumidorDeRespuestas) -> None:
    """gastos.mensajeria.mensajes{cola}: lo que espera en la DLQ. RabbitMQ no la exporta aquí (rabbitmq_prometheus va
    sin autenticación y no está activado): la mide cada servicio por su conexión. Alerta: más de 0 (reglas.yaml)."""
    medidor.create_observable_gauge(
        "gastos.mensajeria.mensajes",
        callbacks=[consumidor.observar],
        unit="{mensaje}",
        description="Mensajes en una cola de RabbitMQ (las DLQ)",
    )
```

- **Primero, quién lo publicó.** Si `user_id` no es `maquetador`, no es una respuesta aunque lo parezca: a la DLQ.
- **Después, que se pueda leer.** Si no, a la DLQ (`reject(requeue=False)`: la política de la cola la lleva a `gastos.informes.respuestas.dlq`). Reintentarlo daría lo mismo.
- **El *use case* y, después, el *ack***. Si el proceso muere antes del *ack*, RabbitMQ la entrega otra vez, y el *inbox* la descarta o la procesa, nunca dos veces.
- **Un error transitorio** (PostgreSQL, el almacenamiento) se reintenta **aquí**, con espera, sin devolver el mensaje: cada devolución (el `requeue()` de kombu es un `reject` con `requeue`) cuenta para el `delivery-limit`, y una caída larga de PostgreSQL mandaría respuestas buenas a la DLQ. Si llega la orden de parar mientras reintenta, el mensaje vuelve a la cola para el siguiente.
- **`prefetch` 10**: RabbitMQ no le manda más de diez sin *ack*. Se pueden arrancar varios (*competing consumers*): el *inbox*, con el hogar bloqueado, impide procesar dos veces la misma.
- **La DLQ, medida** por su conexión cada 30 s (una declaración pasiva) y publicada como `gastos.mensajeria.mensajes{cola}`. La alerta, en §10.6.

El comando que lo arranca, `backend/informes/management/commands/escuchar_respuestas_maquetador.py` (`informes/management/` y `management/commands/` son paquetes nuevos: cada uno, con su `__init__.py` vacío):

```python
# backend/informes/management/commands/escuchar_respuestas_maquetador.py
"""Las respuestas del maquetador (módulo 122): `manage.py escuchar_respuestas_maquetador`. Corre hasta SIGTERM.

Con el usuario gastos-respuestas (RABBITMQ_RESPUESTAS_USUARIO/CONTRASENA: en producción, solo en su contenedor,
.env.respuestas): solo puede leer gastos.informes.respuestas. Se pueden arrancar varios (competing consumers): el inbox
(el estado del informe, con su hogar bloqueado) impide que una respuesta se procese dos veces.
"""

import logging
import signal

from django.conf import settings
from django.core.management.base import BaseCommand

from core.infrastructure.rabbitmq.conexion import conexion
from informes.infrastructure import container
from informes.infrastructure.consumidores.respuestas_del_maquetador import ConsumidorDeRespuestas, registrar_metrica

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Procesa las respuestas del maquetador de la cola gastos.informes.respuestas. Corre hasta recibir SIGTERM."

    def add_arguments(self, parser):
        parser.add_argument("--prefetch", type=int, default=10, help="Mensajes sin ack a la vez (como mucho)")

    def handle(self, *args, prefetch, **opciones):
        usuario, contrasena = settings.RABBITMQ["respuestas"]
        rabbitmq = conexion(
            usuario, contrasena, variables="RABBITMQ_RESPUESTAS_USUARIO y RABBITMQ_RESPUESTAS_CONTRASENA"
        )
        consumidor = ConsumidorDeRespuestas(rabbitmq, recibir=container.recibir_maquetacion, prefetch=prefetch)
        registrar_metrica(consumidor)
        for senal in (signal.SIGTERM, signal.SIGINT):  # docker stop: terminar el mensaje en curso y salir
            signal.signal(senal, lambda *_: consumidor.detener())
        logger.info("Escuchando gastos.informes.respuestas como %s (prefetch %s)", usuario, prefetch)
        consumidor.escuchar()
        rabbitmq.release()
        self.stdout.write("Respuestas: detenido")
```

### 6.9 Las tareas y el *container*

Con `INFORMES_MAQUETADOR=cola`, `generar_informe` (la del día 1 y la del `POST` de una persona) **encarga** y termina; el PDF lo hace el maquetador cuando le llegue. Con `local` o `grpc`, lo de siempre:

```diff
diff --git a/backend/informes/infrastructure/tasks/generar_informe_task.py b/backend/informes/infrastructure/tasks/generar_informe_task.py
index 33af384..c751632 100644
--- a/backend/informes/infrastructure/tasks/generar_informe_task.py
+++ b/backend/informes/infrastructure/tasks/generar_informe_task.py
@@ -1,9 +1,11 @@
-# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78, 88 y 118)
+# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78, 88, 118 y 122)
 from datetime import date
 
 from celery import shared_task
+from django.conf import settings
 
 from core.domain.vo.mes import Mes
+from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
 from informes.application.generar_informe_use_case.dtos.generar_informe_input_dto import GenerarInformeInputDTO
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure import container
@@ -20,6 +22,11 @@ from informes.infrastructure.messaging.publicador_eventos_django import GENERAR
     max_retries=3,
 )
 def generar_informe(hogar_id: int, mes: str, usuario_id: int | None = None, enviar: bool = True) -> int:
-    entrada = GenerarInformeInputDTO(hogar_id, Mes.de(date.fromisoformat(mes)), usuario_id=usuario_id, enviar=enviar)
+    mes_ = Mes.de(date.fromisoformat(mes))
+    if settings.INFORMES_MAQUETADOR == "cola":
+        # Módulo 122: el PDF lo hace el maquetador cuando le llegue el encargo; esta tarea solo lo encarga (y termina)
+        encargo = container.encargar_informe().ejecutar(EncargarInformeInputDTO(hogar_id, mes_, usuario_id, enviar))
+        return encargo.informe_id
+    entrada = GenerarInformeInputDTO(hogar_id, mes_, usuario_id=usuario_id, enviar=enviar)
     informe = container.generar_informe().ejecutar(entrada)
     return informe.id
```

El barrido, cada 5 minutos. Sin encargos en curso (con el maquetador local o por gRPC), es una consulta que no encuentra nada en un índice parcial vacío:

```python
# informes/infrastructure/tasks/barrer_encargos_task.py — el timeout de los encargos al maquetador (módulo 122)
import logging

from celery import shared_task

from informes.application.barrer_encargos_use_case.dtos.barrer_encargos_input_dto import BarrerEncargosInputDTO
from informes.infrastructure import container

logger = logging.getLogger(__name__)


# Cada 5 minutos (CELERY_BEAT_SCHEDULE). Sin encargos en curso (con el maquetador local o por gRPC), una consulta que
# no encuentra nada en un índice parcial vacío
@shared_task(name="informes.tasks.barrer_encargos", ignore_result=True)
def barrer_encargos() -> int:
    barrido = container.barrer_encargos().ejecutar(BarrerEncargosInputDTO())
    if barrido.reenviados or barrido.fallidos:
        logger.warning(
            "Encargos sin respuesta: %s reenviados, %s fallidos", len(barrido.reenviados), len(barrido.fallidos)
        )
    return len(barrido.reenviados) + len(barrido.fallidos)
```

Y el *composition root*: los cuatro *use cases* con sus *adapters*. Con `cola`, lo síncrono (la vista previa) sigue por gRPC:

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index 07f0592..e25a15e 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,10 +1,17 @@
-# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119 y 120)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119, 120 y 122)
 from django.conf import settings
 
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
 from core.infrastructure.identidad.fabrica import tls_de_servicio, tokens_de_servicio
+from eventos.infrastructure import container as eventos
+from informes.application.barrer_encargos_use_case.barrer_encargos_use_case import BarrerEncargosUseCase
+from informes.application.barrer_encargos_use_case.i_barrer_encargos_use_case import IBarrerEncargosUseCase
+from informes.application.confirmar_encargos_use_case.confirmar_encargos_use_case import ConfirmarEncargosUseCase
+from informes.application.confirmar_encargos_use_case.i_confirmar_encargos_use_case import IConfirmarEncargosUseCase
+from informes.application.encargar_informe_use_case.encargar_informe_use_case import EncargarInformeUseCase
+from informes.application.encargar_informe_use_case.i_encargar_informe_use_case import IEncargarInformeUseCase
 from informes.application.generar_informe_use_case.generar_informe_use_case import GenerarInformeUseCase
 from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
 from informes.application.listar_hogares_sin_informe_use_case.i_listar_hogares_sin_informe_use_case import (
@@ -21,9 +28,15 @@ from informes.application.pedir_informe_use_case.i_pedir_informe_use_case import
 from informes.application.pedir_informe_use_case.pedir_informe_use_case import PedirInformeUseCase
 from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.application.ports.i_maquetador import IMaquetador
+from informes.application.recibir_maquetacion_use_case.i_recibir_maquetacion_use_case import (
+    IRecibirMaquetacionUseCase,
+)
+from informes.application.recibir_maquetacion_use_case.recibir_maquetacion_use_case import RecibirMaquetacionUseCase
+from informes.application.shared.encargador import Encargador
 from informes.application.ver_vista_previa_use_case.i_ver_vista_previa_use_case import IVerVistaPreviaUseCase
 from informes.application.ver_vista_previa_use_case.ver_vista_previa_use_case import VerVistaPreviaUseCase
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
+from informes.infrastructure.cola.encargos_por_outbox import EncargosPorOutbox
 from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
 from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
 from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
@@ -32,6 +45,7 @@ from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
 from informes.infrastructure.pdf.maquetador_en_sombra import MaquetadorEnSombra
 from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
+from informes.infrastructure.storage.entregas_en_el_almacen import EntregasEnElAlmacen
 
 
 # ── Quién hace el PDF (módulo 118): INFORMES_MAQUETADOR ──
@@ -39,14 +53,17 @@ def maquetador(*, timeout: float | None = None, sombra: bool = True) -> IMaqueta
     """local (WeasyPrint aquí) o grpc (el servicio maquetador). `timeout`: el deadline de la llamada por gRPC.
 
     Ejercicio 1: sombra, el local y, de sombra, el de gRPC (se comparan; vale el local). Con `sombra=False` (la vista
-    previa: hay alguien esperando), solo el local."""
+    previa: hay alguien esperando), solo el local.
+
+    Módulo 122: cola, el informe del día 1 y el que se pide se ENCARGAN por RabbitMQ (encargar_informe); lo síncrono
+    (la vista previa, con una persona esperando) sigue por gRPC."""
     if settings.INFORMES_MAQUETADOR == "local" or (settings.INFORMES_MAQUETADOR == "sombra" and not sombra):
         return MaquetadorWeasyPrint()
     if settings.INFORMES_MAQUETADOR == "sombra":
         return MaquetadorEnSombra(MaquetadorWeasyPrint(), _grpc(timeout), muestreo=settings.MAQUETADOR_SOMBRA_MUESTREO)
-    if settings.INFORMES_MAQUETADOR == "grpc":
+    if settings.INFORMES_MAQUETADOR in ("grpc", "cola"):
         return _grpc(timeout)
-    raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local, grpc o sombra")
+    raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local, grpc, sombra o cola")
 
 
 def _grpc(timeout: float | None) -> MaquetadorGrpc:
@@ -99,6 +116,61 @@ def generar_informe() -> IGenerarInformeUseCase:
     )
 
 
+# ── El informe por la cola (módulo 122): encargar, recibir, confirmar y barrer ──
+def _encargador() -> Encargador:
+    return Encargador(entregas=EntregasEnElAlmacen(), reloj=RelojDjango(), timeout=settings.INFORMES_ENCARGO_TIMEOUT)
+
+
+def _encargos() -> EncargosPorOutbox:
+    return EncargosPorOutbox(eventos.outbox())
+
+
+def encargar_informe() -> IEncargarInformeUseCase:
+    return EncargarInformeUseCase(
+        informes=InformeCommandRepositoryORM(),
+        datos=DatosDelInformeEnFinanzas(),
+        encargos=_encargos(),
+        encargador=_encargador(),
+        uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+        estadisticas=estadisticas(),
+    )
+
+
+def recibir_maquetacion() -> IRecibirMaquetacionUseCase:
+    return RecibirMaquetacionUseCase(
+        informes=InformeCommandRepositoryORM(),
+        entregas=EntregasEnElAlmacen(),
+        encargos=_encargos(),
+        encargador=_encargador(),
+        datos=DatosDelInformeEnFinanzas(),
+        eventos=PublicadorEventosDjango(),
+        uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+        intentos=settings.INFORMES_ENCARGO_INTENTOS,
+        estadisticas=estadisticas(),
+    )
+
+
+def confirmar_encargos() -> IConfirmarEncargosUseCase:
+    return ConfirmarEncargosUseCase(informes=InformeCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
+def barrer_encargos() -> IBarrerEncargosUseCase:
+    return BarrerEncargosUseCase(
+        informes=InformeCommandRepositoryORM(),
+        datos=DatosDelInformeEnFinanzas(),
+        encargos=_encargos(),
+        encargador=_encargador(),
+        eventos=PublicadorEventosDjango(),
+        uow=UnidadDeTrabajoDjango(),
+        reloj=RelojDjango(),
+        timeout=settings.INFORMES_ENCARGO_TIMEOUT,
+        intentos=settings.INFORMES_ENCARGO_INTENTOS,
+        estadisticas=estadisticas(),
+    )
+
+
 def ver_vista_previa() -> IVerVistaPreviaUseCase:
     return VerVistaPreviaUseCase(
         datos=DatosDelInformeEnFinanzas(),
```
## 7. El contrato

### 7.1 Los cuerpos, en `maquetador.proto`

Los mensajes de la cola van en el **mismo** `.proto` que el servicio gRPC del 118: el encargo reutiliza `MaquetarInformeRequest` (los mismos datos, el idioma y la zona), y el contrato del maquetador es uno, con dos puertas. 🔎 Tampoco podrían ir en otro archivo sin cambiar todo el código generado: con el truco `-I<paquete>=../contratos` del 118, un segundo `.proto` no puede importar el primero.

```diff
diff --git a/contratos/gastos/maquetador/v1/maquetador.proto b/contratos/gastos/maquetador/v1/maquetador.proto
--- a/contratos/gastos/maquetador/v1/maquetador.proto
+++ b/contratos/gastos/maquetador/v1/maquetador.proto
@@ -1,4 +1,4 @@
-// contratos/gastos/maquetador/v1/maquetador.proto — el contrato del maquetador (módulos 118 y 119)
+// contratos/gastos/maquetador/v1/maquetador.proto — el contrato del maquetador (módulos 118, 119 y 122)
 //
 // Django manda los DATOS del informe del mes (no el HTML) y el maquetador devuelve el PDF. La plantilla, sus
 // traducciones y el formato de números y fechas son del maquetador. Reglas para cambiarlo sin romper a nadie (las
@@ -8,6 +8,8 @@ syntax = "proto3";
 
 package gastos.maquetador.v1;
 
+import "google/protobuf/timestamp.proto";
+
 service MaquetadorService {
   // El PDF del informe del mes, en trozos (server streaming): no hay que subir el límite de 4 MB por mensaje de
   // gRPC para un informe largo, y quien llama puede escribir cada trozo según llega.
@@ -106,3 +108,56 @@ message Fecha {
   int32 mes = 2; // 1-12
   int32 dia = 3; // 1-31
 }
+
+// ── Módulo 122: los mensajes de la cola ──
+// Un comando con respuesta por RabbitMQ: Django ENCARGA un informe al maquetador (exchange y cola maquetador.encargos)
+// y el maquetador CONTESTA a la cola duradera que dice `reply_to` (gastos.informes.respuestas) con el mismo
+// `correlation_id`. El canal entero (colas, propiedades AMQP, quién publica y quién lee) está en
+// contratos/asyncapi/maquetador.yaml; aquí, solo los cuerpos. Van en este mismo archivo porque reutilizan los datos
+// del informe (MaquetarInformeRequest): el contrato del maquetador es uno, con dos puertas.
+//
+// En la cola viaja el JSON canónico de estos mensajes (el «ProtoJSON» de protobuf, content_type application/json): el
+// contrato y sus reglas de evolución son los del .proto (buf breaking, WIRE_JSON, comprueba también los nombres del
+// JSON), y el cuerpo se puede leer en una DLQ o en el panel de RabbitMQ. Quien lee ignora los campos que no conoce.
+//
+// No son tareas de Celery. Una tarea de Celery es el nombre de una función del otro lado, con sus args/kwargs en el
+// formato de Celery: el consumidor tendría que ser Python, con Celery, con una versión compatible y con ese nombre
+// importable. Aquí lo que cruza entre servicios es un mensaje con contrato y versión, que cada uno procesa como quiere.
+
+// El encargo (AMQP `type` = gastos.maquetador.v1.MaquetarInformeEncargo). Su `trabajo_id` es también el
+// `correlation_id` del mensaje y la clave del trabajo: repetirlo (un reenvío por timeout, una entrega repetida) es el
+// mismo trabajo, con el mismo resultado en el mismo sitio.
+message MaquetarInformeEncargo {
+  string trabajo_id = 1; // un UUID que genera Django y guarda en el informe
+  MaquetarInformeRequest peticion = 2; // los datos, el idioma y la zona: los mismos que por gRPC
+  // El momento del «Generado el …» del pie: el de este envío del encargo (cada reenvío lleva el suyo). Con él, una
+  // entrega repetida del mismo mensaje da el mismo texto
+  google.protobuf.Timestamp generado_en = 3;
+  Entrega entrega = 4;
+}
+
+// Dónde deja el PDF (claim check): por la cola no viajan los bytes, sino dónde están.
+message Entrega {
+  // Una URL prefirmada de subida (PUT) al almacenamiento de Django, válida para ESA clave y con caducidad: el maquetador
+  // no tiene credenciales del almacenamiento de nadie. Solo sube a las URL que su configuración permite
+  // (MAQUETADOR_ENTREGAS): una URL que llegara de otro sitio no le haría pedir nada a otra máquina
+  string url = 1;
+  string clave = 2; // la clave del objeto: la que vuelve en la respuesta
+}
+
+// La respuesta buena (AMQP `type` = gastos.maquetador.v1.InformeMaquetado): el PDF ya está en `clave`.
+message InformeMaquetado {
+  string trabajo_id = 1;
+  string clave = 2;
+  int64 tamano = 3; // bytes
+  string sha256 = 4; // del PDF, en hexadecimal: Django lo comprueba antes de darlo por bueno
+}
+
+// La respuesta mala (AMQP `type` = gastos.maquetador.v1.MaquetacionFallida): el maquetador no lo va a hacer.
+message MaquetacionFallida {
+  string trabajo_id = 1;
+  string motivo = 2; // para el log y el aviso: sin datos del informe
+  // false: volver a encargarlo igual no sirve (datos que no valen). true: falló lo de fuera (la subida) después de
+  // agotar sus reintentos; un encargo nuevo, con otra URL, puede salir
+  bool reintentable = 3;
+}
```

- **En la cola viaja el JSON canónico** (*ProtoJSON*: `trabajoId`, `generadoEn` como texto RFC 3339, los `int64` como texto), con `content_type: application/json`. El contrato y sus reglas de evolución son los del `.proto`: `buf breaking` comprueba también los nombres del JSON (`WIRE_JSON`). Y el cuerpo se lee en una DLQ o en el panel, y Pact lo entiende sin *plugins*.
- **`generado_en`**: el momento del "Generado el …" del pie lo fija quien encarga, así que una entrega repetida del mismo encargo da el mismo texto.
- **`reintentable`** separa los dos fallos: volver a encargarlo igual no sirve (datos que no valen), o falló lo de fuera y con otro encargo, con otra URL, puede salir.
- **Los comentarios explican por qué no son tareas de Celery** (§0): quien lea el contrato dentro de un año tiene que encontrar el porqué ahí.

`generar.sh` no cambia de forma, solo de descripción: los mensajes salen en el mismo código generado:

```diff
diff --git a/contratos/generar.sh b/contratos/generar.sh
--- a/contratos/generar.sh
+++ b/contratos/generar.sh
@@ -1,5 +1,6 @@
 #!/bin/sh
-# contratos/generar.sh — el código de gRPC de cada lado, generado desde el .proto (módulo 118). Desde la raíz:
+# contratos/generar.sh — el código de gRPC y de los mensajes de cada lado, generado desde el .proto (módulos 118 y
+# 122). Desde la raíz:
 #   sh contratos/generar.sh                # los dos
 #   sh contratos/generar.sh maquetador     # solo uno (el CI de cada servicio comprueba el suyo con git diff)
 #
```

### 7.2 El canal, en AsyncAPI 3.0

Lo que el `.proto` no dice: por dónde viaja cada mensaje, con qué propiedades AMQP y cabeceras, quién lo publica y quién lo lee. AsyncAPI es a los mensajes lo que OpenAPI a una API HTTP. En la 3.0, las **operaciones** (`send`, `receive`) van aparte de los **canales**, y una operación puede declarar su **respuesta** (`reply`, con su dirección en `$message.header#/reply_to`):

```yaml
# contratos/asyncapi/maquetador.yaml — el canal de comandos del maquetador por RabbitMQ (módulo 122)
#
# Lo que el .proto no dice: por dónde viaja cada mensaje, con qué propiedades AMQP, quién lo publica y quién lo lee. Los
# cuerpos son el JSON canónico de los mensajes de contratos/gastos/maquetador/v1/maquetador.proto (el schemaFormat lo
# dice; buf breaking comprueba su evolución). Los permisos, las colas y las políticas, en infra/rabbitmq/definitions.json.
asyncapi: 3.0.0
info:
  title: Maquetador de Gastos · encargos por cola
  version: 1.0.0
  description: |
    Comando punto a punto con respuesta (asynchronous request-reply por mensajes). Django encarga el PDF del informe
    del mes y el maquetador contesta a una cola DURADERA de Django (`reply_to`), con el mismo `correlation_id` (el
    `trabajo_id`). El PDF no viaja por la cola (claim check): el encargo lleva una URL de subida prefirmada del
    almacenamiento de Django y la respuesta, la clave, el tamaño y el SHA-256.

    Entrega AL MENOS UNA VEZ en las dos direcciones: el maquetador es idempotente por `trabajo_id` (misma clave en el
    almacenamiento) y Django descarta las respuestas repetidas (el estado del informe es su inbox).

    Seguridad: TLS 1.3 (5671) con el certificado de la CA interna y SASL PLAIN con un usuario por servicio. El
    `user_id` de cada mensaje lo comprueba RabbitMQ (tiene que ser el usuario de la conexión) y el consumidor exige el
    emisor esperado: gastos-comandos en los encargos y maquetador en las respuestas.
  tags:
    - name: comando
    - name: request-reply
defaultContentType: application/json

servers:
  produccion:
    host: rabbitmq:5671
    protocol: amqps
    pathname: /servicios
    description: El broker del entorno, en la red interna de Docker (vhost /servicios).
    security:
      - $ref: '#/components/securitySchemes/usuarioPorServicio'

channels:
  encargos:
    address: maquetador.encargos
    description: |
      Exchange direct y quorum queue del mismo nombre (delivery-limit 5, dead-letter a maquetador.encargos.dlq). Solo
      escribe gastos-comandos (el relay del outbox de Django); solo lee maquetador.
    messages:
      encargo:
        $ref: '#/components/messages/encargo'
    bindings:
      amqp:
        is: routingKey
        exchange: { name: maquetador.encargos, type: direct, durable: true, autoDelete: false, vhost: /servicios }
        bindingVersion: 0.3.0
  respuestas:
    address: gastos.informes.respuestas
    description: |
      El `reply_to` de los encargos: exchange direct y quorum queue del mismo nombre, de Django (delivery-limit 5,
      dead-letter a gastos.informes.respuestas.dlq). Solo escribe maquetador; solo lee gastos-respuestas.
    messages:
      informeMaquetado:
        $ref: '#/components/messages/informeMaquetado'
      maquetacionFallida:
        $ref: '#/components/messages/maquetacionFallida'
    bindings:
      amqp:
        is: routingKey
        exchange: { name: gastos.informes.respuestas, type: direct, durable: true, autoDelete: false, vhost: /servicios }
        bindingVersion: 0.3.0

operations:
  encargarInforme:
    action: send
    channel: { $ref: '#/channels/encargos' }
    summary: Django encarga el PDF de un informe (lo publica el relay del outbox, con publisher confirms).
    messages:
      - $ref: '#/channels/encargos/messages/encargo'
    reply:
      channel: { $ref: '#/channels/respuestas' }
      address:
        location: $message.header#/reply_to
      messages:
        - $ref: '#/channels/respuestas/messages/informeMaquetado'
        - $ref: '#/channels/respuestas/messages/maquetacionFallida'
  atenderEncargo:
    action: receive
    channel: { $ref: '#/channels/encargos' }
    summary: El maquetador maqueta, sube el PDF a la URL del encargo y contesta; el ack, después de contestar.
    messages:
      - $ref: '#/channels/encargos/messages/encargo'
  recibirRespuesta:
    action: receive
    channel: { $ref: '#/channels/respuestas' }
    summary: Django (manage.py escuchar_respuestas_maquetador) deja el informe LISTO o FALLIDO.
    messages:
      - $ref: '#/channels/respuestas/messages/informeMaquetado'
      - $ref: '#/channels/respuestas/messages/maquetacionFallida'

components:
  securitySchemes:
    usuarioPorServicio:
      type: userPassword
      description: SASL PLAIN dentro de TLS 1.3. Un usuario por servicio con permisos configure/write/read mínimos.

  messageTraits:
    propiedadesAmqp:
      correlationId:
        location: $message.header#/correlation_id
        description: El trabajo_id. El mismo en el encargo, en sus reenvíos y en su respuesta.
      bindings:
        amqp:
          deliveryMode: 2
          bindingVersion: 0.3.0

  messages:
    encargo:
      name: gastos.maquetador.v1.MaquetarInformeEncargo
      title: Encargo de un informe
      contentType: application/json
      traits: [{ $ref: '#/components/messageTraits/propiedadesAmqp' }]
      headers:
        type: object
        required: [x-version-esquema, x-caduca]
        properties:
          x-version-esquema: { type: string, enum: ['1'], description: 'Versión del cuerpo. Una que el maquetador no entiende va a la DLQ.' }
          x-caduca: { type: string, format: date-time, description: 'Pasado este momento no se atiende (Django ya lo habrá reenviado o dado por fallido).' }
          x-intento: { type: integer, description: 'El envío del trabajo (1, 2…). Cada uno, su message_id: <trabajo_id>.<intento>.' }
          traceparent: { type: string, description: 'W3C Trace Context: el span del relay que lo publicó.' }
      bindings:
        amqp:
          messageType: gastos.maquetador.v1.MaquetarInformeEncargo
          bindingVersion: 0.3.0
      payload:
        schemaFormat: application/vnd.google.protobuf;version=3
        schema:
          $ref: '../gastos/maquetador/v1/maquetador.proto#MaquetarInformeEncargo'
      description: |
        Propiedades AMQP: type = gastos.maquetador.v1.MaquetarInformeEncargo, user_id = gastos-comandos (comprobado por
        RabbitMQ), message_id = <trabajo_id>.<intento>, correlation_id = trabajo_id,
        reply_to = gastos.informes.respuestas, expiration = el timeout del encargo (ms), persistente.

    informeMaquetado:
      name: gastos.maquetador.v1.InformeMaquetado
      title: El PDF está en el almacenamiento
      contentType: application/json
      traits: [{ $ref: '#/components/messageTraits/propiedadesAmqp' }]
      bindings:
        amqp:
          messageType: gastos.maquetador.v1.InformeMaquetado
          bindingVersion: 0.3.0
      payload:
        schemaFormat: application/vnd.google.protobuf;version=3
        schema:
          $ref: '../gastos/maquetador/v1/maquetador.proto#InformeMaquetado'
      description: user_id = maquetador. Django comprueba que en `clave` (la que él decidió) hay un PDF con ese tamaño y ese SHA-256.

    maquetacionFallida:
      name: gastos.maquetador.v1.MaquetacionFallida
      title: El maquetador no lo va a hacer
      contentType: application/json
      traits: [{ $ref: '#/components/messageTraits/propiedadesAmqp' }]
      bindings:
        amqp:
          messageType: gastos.maquetador.v1.MaquetacionFallida
          bindingVersion: 0.3.0
      payload:
        schemaFormat: application/vnd.google.protobuf;version=3
        schema:
          $ref: '../gastos/maquetador/v1/maquetador.proto#MaquetacionFallida'
      description: user_id = maquetador. reintentable = false (datos que no valen) da el informe por FALLIDO; true, Django lo reenvía si le quedan intentos.
```

Los cuerpos apuntan al `.proto` (`schemaFormat: application/vnd.google.protobuf;version=3`): el esquema está en un solo sitio.

## 8. La segunda puerta del maquetador: `python -m maquetador.cola`

### 8.1 Los ajustes

```diff
diff --git a/maquetador/maquetador/ajustes.py b/maquetador/maquetador/ajustes.py
--- a/maquetador/maquetador/ajustes.py
+++ b/maquetador/maquetador/ajustes.py
@@ -1,15 +1,19 @@
 # maquetador/ajustes.py — configuración por variables de entorno MAQUETADOR_… (o un .env junto a pyproject.toml), con
-# pydantic-settings (módulos 118, 119 y 120). Solo la leen el composition root y la infraestructura.
+# pydantic-settings (módulos 118, 119, 120 y 122). Solo la leen el composition root y la infraestructura.
 import ipaddress
 from functools import lru_cache
 from pathlib import Path
 
-from pydantic import AnyHttpUrl, field_validator
+from pydantic import AnyHttpUrl, SecretStr, field_validator
 from pydantic_settings import BaseSettings, SettingsConfigDict
 
 
 class Ajustes(BaseSettings):
-    model_config = SettingsConfigDict(env_file=".env", env_prefix="MAQUETADOR_", extra="ignore")
+    # Módulo 122: en desarrollo, también la contraseña de RabbitMQ (infra/local/rabbitmq/maquetador.env, fuera del
+    # repositorio); lo que haya en .env o en el entorno manda
+    model_config = SettingsConfigDict(
+        env_file=("../infra/local/rabbitmq/maquetador.env", ".env"), env_prefix="MAQUETADOR_", extra="ignore"
+    )
 
     # Quién puede pedir PDF (módulo 119): quien manda un JWT de servicio (RFC 9068) del authorization server de Gastos,
     # con `aud` = `audiencia` y el scope maquetador:maquetar (infrastructure/security). El emisor y su JWKS no tienen
@@ -46,6 +50,30 @@ class Ajustes(BaseSettings):
     reflection: bool = False
     zona_horaria: str = "Europe/Madrid"  # la del «Generado el …», como TIME_ZONE de Django
 
+    # ── La cola de encargos (módulo 122): python -m maquetador.cola ──
+    # RabbitMQ con TLS (la CA de tls_dir: solo la nuestra, y el nombre comprobado) y SU usuario: solo puede leer
+    # maquetador.encargos (y medir su DLQ) y escribir en las respuestas y en sus colas de reintentos
+    # (infra/rabbitmq/definitions.json). Sin contraseña, el consumidor no arranca (el servidor gRPC no la necesita)
+    rabbitmq_host: str = "localhost"
+    rabbitmq_puerto: int = 5671
+    rabbitmq_usuario: str = "maquetador"
+    rabbitmq_contrasena: SecretStr | None = None
+    rabbitmq_vhost: str = "/servicios"
+    # Quién puede encargar: el user_id de los encargos, que RabbitMQ comprueba al publicar (el usuario del relay de
+    # Django). Uno de otro usuario no se atiende aunque llegue a la cola
+    emisores: frozenset[str] = frozenset({"gastos-comandos"})
+    # A qué colas se contesta: el reply_to tiene que ser una de estas. Un encargo no decide adónde escribe
+    responder_a: frozenset[str] = frozenset({"gastos.informes.respuestas"})
+    # A qué URL se sube el PDF: la del encargo tiene que empezar por una de estas (el bucket de Django y su prefijo de
+    # informes). Vacío: a ninguna. Sin la lista, una URL de un mensaje haría al maquetador pedir lo que fuera (SSRF)
+    entregas: tuple[str, ...] = ()
+    # Las esperas entre reintentos de lo que falla fuera (la subida), con las colas de espera de las definiciones:
+    # después del último, MaquetacionFallida (reintentable) y el encargo a la DLQ
+    reintentos: tuple[str, ...] = ("5s", "30s", "5m")
+    # Cuántos encargos sin ack a la vez (prefetch): los que puede maquetar a la vez, uno por proceso del pool. Más
+    # sería quitárselos a otra réplica para tenerlos esperando aquí
+    prefetch: int | None = None  # None: `procesos`
+
     @field_validator("direccion_salud")
     @classmethod
     def _solo_loopback(cls, valor: str) -> str:
```

- **El usuario y la contraseña de RabbitMQ**, sin contraseña por defecto: sin ella, el consumidor no arranca (el servidor gRPC no la necesita). En desarrollo, de `infra/local/rabbitmq/maquetador.env`.
- **`emisores`**: quién puede encargar (el `user_id`). Uno de otro usuario no se atiende, aunque llegue a la cola.
- **`responder_a`**: a qué colas se contesta. Un encargo no decide adónde escribe el maquetador.
- **`entregas`**: a qué URL se sube el PDF. **Vacío, a ninguna**: la lista es obligatoria para trabajar.
- **`reintentos`**: las esperas de las colas de las definiciones (`5s`, `30s`, `5m`).
- **`prefetch`**: por defecto, los procesos del *pool*.

```diff
diff --git a/maquetador/.env.example b/maquetador/.env.example
index 8b8f074..124275a 100644
--- a/maquetador/.env.example
+++ b/maquetador/.env.example
@@ -9,3 +9,7 @@ MAQUETADOR_EMISOR=http://localhost:8000/api/oauth
 MAQUETADOR_JWKS_URL=http://localhost:8000/api/oauth/.well-known/jwks.json
 # grpcurl sin el .proto: en desarrollo sí; en un despliegue, nunca (por defecto, apagado)
 MAQUETADOR_REFLECTION=true
+# Módulo 122: la cola de encargos (python -m maquetador.cola). El usuario y la contraseña de RabbitMQ de desarrollo:
+# en infra/local/rabbitmq/maquetador.env (uv run infra/rabbitmq/definiciones.py desarrollo), que lee el consumidor.
+# Sube los PDF solo al S3 de desarrollo (compose.yaml), al prefijo de los informes del bucket de Django
+MAQUETADOR_ENTREGAS=["http://localhost:9000/gastos/informes/"]
```

Añade esa línea también a **tu** `maquetador/.env` (el del 118). Sin ella, el maquetador contesta que la URL no está permitida y el informe queda `FALLIDO` al primer intento.

Las dependencias (aio-pika y httpx; pact-python en desarrollo) y las capas: `cola` es otro punto de entrada del proceso, como `grpc`; `infrastructure.cola` es un *adapter* de entrada que usa el código generado del de gRPC (el contrato), y `infrastructure.entrega`, un *adapter* de salida que no puede tocarlo:

```diff
diff --git a/maquetador/pyproject.toml b/maquetador/pyproject.toml
index efe3924..467e7c6 100644
--- a/maquetador/pyproject.toml
+++ b/maquetador/pyproject.toml
@@ -1,14 +1,16 @@
 [project]
 name = "maquetador"
 version = "0.1.0"
-description = "Maquetador de Gastos: los datos del informe mensual entran por gRPC y sale el PDF (módulo 118)"
+description = "Maquetador de Gastos: los datos del informe mensual entran por gRPC o por una cola de RabbitMQ y sale el PDF (módulos 118 y 122)"
 requires-python = ">=3.13"
 dependencies = [
+    "aio-pika>=10.2",
     "babel>=2.18.0", # números, fechas y el catálogo de traducciones (.po)
     "cryptography>=46", # módulo 120: la caducidad de los certificados (la métrica)
     "grpcio>=1.85.4",
     "grpcio-health-checking>=1.85.4", # grpc.health.v1: lo que consultan Docker y los balanceadores
     "grpcio-reflection>=1.85.4", # grpcurl sin el .proto, solo en desarrollo
+    "httpx>=0.28",
     "jinja2>=3.1.6",
     "opentelemetry-exporter-otlp-proto-http>=1.45.1",
     "opentelemetry-instrumentation-grpc>=0.66b1",
@@ -23,6 +25,7 @@ dependencies = [
 dev = [
     "grpcio-tools>=1.85.4", # protoc para Python: genera el código de infrastructure/grpc/generado
     "import-linter>=2.15",
+    "pact-python>=4.2",
     "pypdfium2>=5.14.0", # el texto de los PDF, en los tests
     "pytest>=9.1.1",
     "pytest-asyncio>=1.4.0",
@@ -65,6 +68,9 @@ forbidden_modules = [
     "opentelemetry",
     "pydantic_settings",
     "jwt",
+    "aio_pika",
+    "aiormq",
+    "httpx",
     "maquetador.ajustes",
 ]
 
@@ -81,10 +87,11 @@ name = "maquetador: cada capa solo importa las de debajo"
 type = "layers"
 containers = ["maquetador"]
 layers = [
-    "grpc | salud", # puntos de entrada del proceso (python -m)
+    "grpc | salud | cola", # puntos de entrada del proceso (python -m)
+    "infrastructure.cola", # adapter de entrada de RabbitMQ (módulo 122): usa el contrato (el código generado) del de gRPC
     "infrastructure.grpc", # adapter de entrada (con el código generado por protoc, que no sale de aquí)
     "infrastructure.container", # composition root: monta el use case con los adapters de salida
-    "infrastructure.pdf | infrastructure.clock | infrastructure.telemetry | infrastructure.security", # adapters de salida, trazas y quién llama
+    "infrastructure.pdf | infrastructure.clock | infrastructure.telemetry | infrastructure.security | infrastructure.entrega", # adapters de salida, trazas, quién llama y la subida del PDF (122)
     "application", # use cases (con sus DTOs) y ports
     "domain", # value objects, enums y excepciones
 ]
@@ -93,7 +100,7 @@ layers = [
 id = "protobuf-en-su-adapter"
 name = "Lo generado por protoc solo lo usa el adapter de gRPC"
 type = "forbidden"
-source_modules = ["maquetador.infrastructure.pdf", "maquetador.infrastructure.clock", "maquetador.infrastructure.container"]
+source_modules = ["maquetador.infrastructure.pdf", "maquetador.infrastructure.clock", "maquetador.infrastructure.container", "maquetador.infrastructure.entrega"]
 forbidden_modules = ["maquetador.infrastructure.grpc", "grpc", "google"]
 
 [[tool.importlinter.contracts]]
```

### 8.2 El *use case*: maquetar y dejar el PDF donde dice

Las dos excepciones nuevas del dominio: la subida que falla (con `aqui`: ¿vale la pena reintentarla aquí, con la misma URL?) y la URL no permitida:

```python
# maquetador/domain/exceptions/subida_fallida_exception.py (módulo 122)


class SubidaFallidaException(Exception):
    """El PDF está hecho, pero no se ha podido dejar donde decía el encargo.

    `aqui`: vale la pena reintentarlo AQUÍ, con la misma URL (la red, un 5xx del almacenamiento). Si no (un 4xx: la URL
    caducó o la firma no vale), solo puede salir con un encargo nuevo, con otra URL: lo decide quien encargó."""

    def __init__(self, motivo: str, *, aqui: bool):
        super().__init__(motivo)
        self.motivo, self.aqui = motivo, aqui
```

```python
# maquetador/domain/exceptions/entrega_no_permitida_exception.py (módulo 122)


class EntregaNoPermitidaException(ValueError):
    """La URL de subida del encargo no es de un almacenamiento permitido (MAQUETADOR_ENTREGAS). No se pide nada a esa
    URL: repetirlo no sirve, y hacerlo sería dejar que un mensaje decida a qué máquina llama el maquetador (SSRF)."""
```

El *port* de salida:

```python
# maquetador/application/ports/i_subida_de_pdf.py — dejar el PDF donde dice el encargo (módulo 122)
from abc import ABC, abstractmethod


class ISubidaDePdf(ABC):
    """El claim check, del lado del maquetador: el PDF no vuelve por la cola, se sube a la URL de subida del encargo
    (una valet key del almacenamiento de quien encarga). SubidaFallidaException o EntregaNoPermitidaException si no."""

    @abstractmethod
    def subir(self, url: str, pdf: bytes) -> None: ...
```

El *use case*, con sus DTOs. Usa el **mismo** `MaquetarInformeUseCase` que gRPC: la cola es otra puerta, no otro maquetador. Y el porqué de "sin *outbox*", en su cabecera:

```python
# maquetador/application/atender_encargo_use_case/dtos/atender_encargo_input_dto.py (módulo 122)
from pydantic import BaseModel, ConfigDict

from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO


class AtenderEncargoInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    trabajo_id: str
    maquetar: MaquetarInformeInputDTO  # los mismos datos que por gRPC
    url: str  # dónde subirlo
    clave: str  # lo que se contesta: la clave de ese objeto
```

```python
# maquetador/application/atender_encargo_use_case/dtos/entregado_output_dto.py (módulo 122)
from pydantic import BaseModel, ConfigDict


class EntregadoOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    trabajo_id: str
    clave: str
    tamano: int
    sha256: str
```

```python
# maquetador/application/atender_encargo_use_case/i_atender_encargo_use_case.py (módulo 122)
from abc import ABC, abstractmethod

from maquetador.application.atender_encargo_use_case.dtos.atender_encargo_input_dto import AtenderEncargoInputDTO
from maquetador.application.atender_encargo_use_case.dtos.entregado_output_dto import EntregadoOutputDTO


class IAtenderEncargoUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: AtenderEncargoInputDTO) -> EntregadoOutputDTO: ...
```

```python
# maquetador/application/atender_encargo_use_case/atender_encargo_use_case.py (módulo 122)
#
# Un encargo de la cola: maquetar (el mismo caso de uso que gRPC) y dejar el PDF donde dice. Lo que se contesta (la
# clave, el tamaño y el SHA-256) lo publica el adapter de la cola DESPUÉS de esto, y el ack va después de publicar.
#
# Idempotente por la clave del trabajo, y por eso sin outbox: el maquetador no guarda nada propio (no tiene base de
# datos). Repetir un encargo (RabbitMQ lo entrega otra vez si el proceso cae antes del ack) vuelve a maquetar y a
# subir a la MISMA clave, que el almacenamiento sustituye de golpe, y vuelve a contestar: quien encargó se queda con la
# primera respuesta. No hay un estado local que deba cambiar a la vez que se publica (lo que el outbox protege en
# Django): si cae en medio, lo que queda a medias se repite entero.
import hashlib

from maquetador.application.atender_encargo_use_case.dtos.atender_encargo_input_dto import AtenderEncargoInputDTO
from maquetador.application.atender_encargo_use_case.dtos.entregado_output_dto import EntregadoOutputDTO
from maquetador.application.atender_encargo_use_case.i_atender_encargo_use_case import IAtenderEncargoUseCase
from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
from maquetador.application.ports.i_subida_de_pdf import ISubidaDePdf


class AtenderEncargoUseCase(IAtenderEncargoUseCase):
    def __init__(self, *, maquetar: IMaquetarInformeUseCase, subida: ISubidaDePdf):
        self.maquetar, self.subida = maquetar, subida

    def ejecutar(self, entrada: AtenderEncargoInputDTO) -> EntregadoOutputDTO:
        pdf = self.maquetar.ejecutar(entrada.maquetar).contenido
        self.subida.subir(entrada.url, pdf)
        return EntregadoOutputDTO(
            trabajo_id=entrada.trabajo_id, clave=entrada.clave, tamano=len(pdf), sha256=hashlib.sha256(pdf).hexdigest()
        )
```

`MaquetarInformeUseCase` acepta el momento del pie que fija quien encarga:

```diff
diff --git a/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py b/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
index 66e23bc..f1e99fc 100644
--- a/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
+++ b/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
@@ -1,4 +1,6 @@
-# maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py (módulo 118)
+# maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py (módulos 118 y 122)
+from datetime import datetime
+
 from pydantic import BaseModel, ConfigDict
 
 from maquetador.domain.vo.datos_del_informe import DatosDelInforme
@@ -10,3 +12,6 @@ class MaquetarInformeInputDTO(BaseModel):
     datos: DatosDelInforme
     idioma: str = ""  # "es", "en"; vacío: español
     zona_horaria: str = ""  # ejercicio 2: la del «Generado el …» (IANA); vacía, la del servicio
+    # Módulo 122: el momento del «Generado el …», si lo fija quien encarga (el del encargo: una entrega repetida del
+    # mismo encargo dice lo mismo). Sin él, el reloj del servicio (gRPC: es ahora)
+    momento: datetime | None = None
```

```diff
diff --git a/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py b/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
index 6ae45b0..d214b65 100644
--- a/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
+++ b/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
@@ -1,7 +1,8 @@
-# maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py (módulo 118)
+# maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py (módulos 118 y 122)
 #
-# El caso de uso del servicio. Lo llama el adapter de entrada de gRPC (y, más adelante, el de la cola de RabbitMQ: el
-# mismo caso de uso con otra puerta). No sabe de gRPC, ni de procesos, ni de WeasyPrint.
+# El caso de uso del servicio. Lo llama el adapter de entrada de gRPC y, desde el módulo 122, el de la cola de RabbitMQ
+# (a través de AtenderEncargoUseCase): el mismo caso de uso con otra puerta. No sabe de gRPC, ni de colas, ni de
+# procesos, ni de WeasyPrint.
 from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
 from maquetador.application.maquetar_informe_use_case.dtos.pdf_output_dto import PdfOutputDTO
 from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
@@ -20,6 +21,8 @@ class MaquetarInformeUseCase(IMaquetarInformeUseCase):
         # La hora del pie, aquí y no en el generador: la decide el servicio (su reloj y su zona) y el generador sigue
         # siendo una función pura, que da igual en qué proceso se ejecute
         generado = self.reloj.ahora()
+        if entrada.momento is not None:  # módulo 122: el del encargo, en la zona del servicio
+            generado = entrada.momento.astimezone(generado.tzinfo)
         if entrada.zona_horaria:  # ejercicio 2: la pide quien llama (el mismo instante, en otra zona)
             generado = generado.astimezone(zona_horaria(entrada.zona_horaria))
         return PdfOutputDTO(contenido=self.generador.pdf(entrada.datos, idioma, generado))
```

### 8.3 La subida, y la lista contra SSRF

```python
# maquetador/infrastructure/entrega/subida_por_http.py — ISubidaDePdf: un PUT a la URL prefirmada (módulo 122)
#
# La URL llega en un mensaje: antes de pedir nada, tiene que empezar por uno de los prefijos permitidos
# (MAQUETADOR_ENTREGAS: el bucket de Django y su prefijo de informes). Sin redirecciones (una respuesta 3xx no lleva a
# otro sitio) y con un tiempo máximo. El Content-Type es el que va en la firma (application/pdf).
from urllib.parse import urlsplit

import httpx

from maquetador.application.ports.i_subida_de_pdf import ISubidaDePdf
from maquetador.domain.exceptions.entrega_no_permitida_exception import EntregaNoPermitidaException
from maquetador.domain.exceptions.subida_fallida_exception import SubidaFallidaException


def permitida(url: str, prefijos: tuple[str, ...]) -> bool:
    """Por prefijo y además por partes: "https://bucket.s3…/informes/" no deja pasar "https://bucket.s3….evil/…" (el
    esquema y el host, exactos) ni "…/informes/../otra" (sin segmentos «..»)."""
    partes = urlsplit(url)
    if ".." in partes.path.split("/") or partes.username or partes.password:
        return False
    for prefijo in prefijos:
        p = urlsplit(prefijo)
        if (partes.scheme, partes.netloc) == (p.scheme, p.netloc) and partes.path.startswith(p.path):
            return True
    return False


class SubidaPorHttp(ISubidaDePdf):
    def __init__(self, prefijos: tuple[str, ...], *, timeout: float = 30.0, cliente: httpx.Client | None = None):
        self.prefijos, self.timeout = prefijos, timeout
        self.cliente = cliente or httpx.Client(timeout=timeout, follow_redirects=False)

    def subir(self, url: str, pdf: bytes) -> None:
        if not permitida(url, self.prefijos):
            host = urlsplit(url).netloc
            raise EntregaNoPermitidaException(f"la URL de subida ({host}) no es de un almacenamiento permitido")
        try:
            respuesta = self.cliente.put(url, content=pdf, headers={"Content-Type": "application/pdf"})
        except httpx.HTTPError as e:  # la red, un timeout: con la misma URL, más tarde
            raise SubidaFallidaException(f"{type(e).__name__}", aqui=True) from None
        if respuesta.status_code >= 500 or respuesta.status_code == 429:
            raise SubidaFallidaException(f"HTTP {respuesta.status_code}", aqui=True)
        if respuesta.status_code >= 300:  # 403: caducada o mal firmada; repetir con ESTA URL no sirve
            raise SubidaFallidaException(f"HTTP {respuesta.status_code}", aqui=False)
```

- **`permitida`** compara **por partes**, no solo por prefijo de texto: el esquema y el *host* exactos (`https://bucket.s3…/informes/` no deja pasar `https://bucket.s3….evil.com/…`), el camino por prefijo, sin segmentos `..` y sin usuario ni contraseña en la URL (`https://alguien@…`).
- **`follow_redirects=False`**: una respuesta 3xx no lleva a otro sitio (una URL de la lista no puede mandarlo fuera de ella). Es un fallo reintentable con otra URL; el caso que puede verse con S3 de verdad, en §6.5.
- **Qué se reintenta aquí**: la red y los 5xx/429, con la misma URL, más tarde. Un 403 (la URL caducó o la firma no vale) no: repetir con **esa** URL no sirve, y lo decide quien encargó.

### 8.4 Los mensajes, en el maquetador

El otro lado del contrato, con el mismo *mapper* que gRPC (`a_entrada`) e ignorando lo que no conoce:

```python
# maquetador/infrastructure/cola/mensajes.py — los mensajes de la cola, en su contrato (módulo 122)
#
# El contrato es contratos/gastos/maquetador/v1/maquetador.proto; en la cola viaja su JSON canónico. Los datos del
# informe se leen con el mismo mapper que gRPC (a_entrada). Se ignora lo que no se conoce: un campo nuevo de Django no
# rompe a un maquetador que aún no lo tiene.
from datetime import UTC

from google.protobuf import json_format

from maquetador.application.atender_encargo_use_case.dtos.atender_encargo_input_dto import AtenderEncargoInputDTO
from maquetador.application.atender_encargo_use_case.dtos.entregado_output_dto import EntregadoOutputDTO
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from maquetador.infrastructure.grpc.mensajes import a_entrada

ENCARGO = pb.MaquetarInformeEncargo.DESCRIPTOR.full_name
MAQUETADO = pb.InformeMaquetado.DESCRIPTOR.full_name
FALLIDA = pb.MaquetacionFallida.DESCRIPTOR.full_name
VERSIONES = frozenset({"1"})  # las de x-version-esquema que se entienden


class MensajeNoValidoException(ValueError):
    """Un encargo que no se puede leer (ni el trabajo): a la DLQ, sin contestar a nadie."""


def leer_encargo(cuerpo: bytes, correlation_id: str | None) -> pb.MaquetarInformeEncargo:
    try:
        m = json_format.Parse(cuerpo, pb.MaquetarInformeEncargo(), ignore_unknown_fields=True)
    except (json_format.ParseError, UnicodeDecodeError) as e:
        raise MensajeNoValidoException(f"no es un {ENCARGO}: {e}") from None
    if not m.trabajo_id or m.trabajo_id != correlation_id:
        raise MensajeNoValidoException(f"trabajo {m.trabajo_id!r} con correlation_id {correlation_id!r}")
    if not m.HasField("peticion") or not m.entrega.url or not m.entrega.clave:
        raise MensajeNoValidoException("sin datos o sin entrega")
    return m


def a_atender(m: pb.MaquetarInformeEncargo) -> AtenderEncargoInputDTO:
    """DatosInvalidosException si los datos no se pueden maquetar (el trabajo sí se conoce: se contesta)."""
    maquetar = a_entrada(m.peticion)
    if m.HasField("generado_en"):
        maquetar = maquetar.model_copy(update={"momento": m.generado_en.ToDatetime(tzinfo=UTC)})
    return AtenderEncargoInputDTO(trabajo_id=m.trabajo_id, maquetar=maquetar, url=m.entrega.url, clave=m.entrega.clave)


def maquetado(e: EntregadoOutputDTO) -> bytes:
    m = pb.InformeMaquetado(trabajo_id=e.trabajo_id, clave=e.clave, tamano=e.tamano, sha256=e.sha256)
    return json_format.MessageToJson(m, indent=None).encode()


def fallida(trabajo_id: str, motivo: str, *, reintentable: bool) -> bytes:
    m = pb.MaquetacionFallida(trabajo_id=trabajo_id, motivo=motivo, reintentable=reintentable)
    return json_format.MessageToJson(m, indent=None).encode()
```

### 8.5 El consumidor, con aio-pika

El servidor gRPC del 118 es un *event loop* (`grpc.aio`) que reparte y un *pool* de procesos que maqueta (el GIL no deja hacerlo en hilos). El consumidor de la cola, igual, con **aio-pika**, el cliente de AMQP para `asyncio`:

```python
# maquetador/infrastructure/cola/consumidor.py — adapter de entrada: los encargos por RabbitMQ (módulo 122)
#
# La segunda puerta del maquetador (la primera es gRPC), sobre el mismo caso de uso. Con aio-pika, en el mismo modelo
# que el servidor gRPC: un event loop que reparte y un pool de procesos que maqueta (el GIL no deja hacerlo en hilos).
#
# Por cada encargo, en este orden:
# 1. Quién lo manda: el user_id, que RabbitMQ comprobó al publicarlo, tiene que ser un emisor permitido
#    (gastos-comandos). La copia de un reintento la publica el propio maquetador (user_id maquetador) y lleva el emisor
#    original en x-emisor, que solo pudo poner él.
# 2. Que se entienda: tipo, versión del esquema, sin caducar (x-caduca), reply_to permitido y un cuerpo que se lee.
#    Si no, a la DLQ (reject sin requeue: la política de la cola lo lleva a maquetador.encargos.dlq) y sin contestar.
# 3. Maquetar y subir (AtenderEncargoUseCase). Datos que no valen o una URL no permitida: MaquetacionFallida (no
#    reintentable) y a la DLQ (el mensaje venenoso, para mirarlo). Una subida que falla por la red o un 5xx: a una cola
#    de espera (5 s, 30 s, 5 min: TTL + dead-letter de vuelta a la cola), y agotadas, MaquetacionFallida (reintentable:
#    con otro encargo puede salir) y a la DLQ.
# 4. Contestar con publisher confirms (InformeMaquetado, al reply_to, con el correlation_id) y SOLO DESPUÉS el ack del
#    encargo. Si cae entre las dos, RabbitMQ lo entrega otra vez y se repite entero: al menos una vez, e idempotente
#    por la clave del trabajo (application/atender_encargo_use_case).
# Un error que no se espera (un fallo del código) devuelve el encargo a la cola: el delivery-limit de la quorum queue
# lo acaba llevando a la DLQ si se repite. Con reject: desde RabbitMQ 4.3, un nack con requeue no cuenta para el límite
# (y el encargo volvería para siempre); un reject con requeue, sí.
import asyncio
import logging
import ssl
from collections.abc import Callable
from datetime import UTC, datetime

import aio_pika
from aio_pika.abc import AbstractIncomingMessage
from opentelemetry import metrics, propagate, trace
from opentelemetry.metrics import Observation
from opentelemetry.trace import SpanKind

from maquetador.ajustes import Ajustes
from maquetador.application.atender_encargo_use_case.i_atender_encargo_use_case import IAtenderEncargoUseCase
from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
from maquetador.domain.exceptions.entrega_no_permitida_exception import EntregaNoPermitidaException
from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException
from maquetador.domain.exceptions.subida_fallida_exception import SubidaFallidaException
from maquetador.infrastructure.cola import mensajes

logger = logging.getLogger(__name__)
tracer = trace.get_tracer("maquetador.cola")
medidor = metrics.get_meter("maquetador.cola")
atendidos = medidor.create_counter("maquetador.encargos", unit="{mensaje}", description="Encargos, por resultado")

ENCARGOS = "maquetador.encargos"
ENCARGOS_DLQ = "maquetador.encargos.dlq"
REINTENTOS = "maquetador.reintentos"
MEDIR_CADA = 30.0  # s: la profundidad de la DLQ


def contexto_tls(ca) -> ssl.SSLContext:
    """Solo nuestra CA, el nombre comprobado (create_default_context lo trae; aiormq pasa el host como server_hostname)
    y TLS 1.3, como el broker."""
    contexto = ssl.create_default_context(cafile=str(ca))
    contexto.minimum_version = ssl.TLSVersion.TLSv1_3
    return contexto


class ConsumidorDeEncargos:
    def __init__(
        self,
        a: Ajustes,
        atender: Callable[[], IAtenderEncargoUseCase],
        *,
        ahora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.a, self.atender, self.ahora = a, atender, ahora
        self.conexion = self.canal = self.cola = self.respuestas = self.reintentos = None
        self.en_dlq: int | None = None

    # ── Conexión ──
    async def conectar(self) -> None:
        if self.a.rabbitmq_contrasena is None:
            raise RuntimeError("Falta MAQUETADOR_RABBITMQ_CONTRASENA (en desarrollo: infra/rabbitmq/definiciones.py)")
        self.conexion = await aio_pika.connect_robust(
            host=self.a.rabbitmq_host,
            port=self.a.rabbitmq_puerto,
            login=self.a.rabbitmq_usuario,
            password=self.a.rabbitmq_contrasena.get_secret_value(),
            virtualhost=self.a.rabbitmq_vhost,
            ssl=True,
            ssl_context=contexto_tls(self.a.tls_dir / "ca.crt"),
            client_properties={"connection_name": "maquetador"},
        )
        self.canal = await self.conexion.channel(publisher_confirms=True)
        await self.canal.set_qos(prefetch_count=self.a.prefetch or self.a.procesos)
        # Declaraciones PASIVAS: comprueban que existe lo que las definiciones crearon. Con `configure ^$` no puede
        # crear ni borrar nada (y si la topología no está, mejor no arrancar que crear una cola sin su DLX)
        self.cola = await self.canal.get_queue(ENCARGOS, ensure=True)
        # Se contesta al exchange del mismo nombre que el reply_to (direct, a su cola): uno por cola permitida
        self.respuestas = {n: await self.canal.get_exchange(n, ensure=True) for n in sorted(self.a.responder_a)}
        self.reintentos = await self.canal.get_exchange(REINTENTOS, ensure=True)

    async def escuchar(self, parar: asyncio.Event) -> None:
        etiqueta = await self.cola.consume(self.procesar)
        try:
            while not parar.is_set():
                await self.medir_dlq()
                try:
                    await asyncio.wait_for(parar.wait(), MEDIR_CADA)
                except TimeoutError:
                    continue
        finally:
            await self.cola.cancel(etiqueta)  # deja de recibir; los que están en curso terminan (o vuelven)

    async def cerrar(self) -> None:
        if self.conexion is not None:
            await self.conexion.close()

    async def medir_dlq(self) -> int:
        cola = await self.canal.declare_queue(ENCARGOS_DLQ, passive=True)
        self.en_dlq = cola.declaration_result.message_count
        return self.en_dlq

    def observar(self, _opciones):
        if self.en_dlq is not None:
            yield Observation(self.en_dlq, {"cola": ENCARGOS_DLQ})

    # ── Un encargo ──
    async def procesar(self, m: AbstractIncomingMessage) -> str:
        madre = propagate.extract({k: str(v) for k, v in (m.headers or {}).items()})
        with tracer.start_as_current_span(
            f"process {ENCARGOS}",
            context=madre,
            kind=SpanKind.CONSUMER,
            attributes={
                "messaging.system": "rabbitmq",
                "messaging.operation.type": "process",
                "messaging.destination.name": ENCARGOS,
                "messaging.message.id": m.message_id or "",
                "messaging.message.conversation_id": m.correlation_id or "",
            },
        ):
            try:
                resultado = await self._procesar(m)
            except Exception:
                logger.exception("Encargo %s: error inesperado; vuelve a la cola", m.message_id)
                await m.reject(requeue=True)  # no nack: desde la 4.3 no cuenta para el delivery-limit
                resultado = "devuelto"
        atendidos.add(1, {"resultado": resultado})
        return resultado

    async def _procesar(self, m: AbstractIncomingMessage) -> str:
        cabeceras = m.headers or {}
        emisor = self.emisor(m)
        if emisor is None:
            return await self._a_la_dlq(m, f"publicado por {m.user_id!r}, que no puede encargar")
        if m.type != mensajes.ENCARGO:
            return await self._a_la_dlq(m, f"tipo {m.type!r}")
        if str(cabeceras.get("x-version-esquema", "")) not in mensajes.VERSIONES:
            return await self._a_la_dlq(m, f"versión del esquema {cabeceras.get('x-version-esquema')!r}")
        if (caduca := cabeceras.get("x-caduca")) and self.ahora() > datetime.fromisoformat(str(caduca)):
            return await self._a_la_dlq(m, "caducado: quien lo encargó ya lo habrá reenviado o dado por fallido")
        if m.reply_to not in self.a.responder_a:
            return await self._a_la_dlq(m, f"reply_to {m.reply_to!r} no permitido")
        try:
            encargo = mensajes.leer_encargo(m.body, m.correlation_id)
        except mensajes.MensajeNoValidoException as e:
            return await self._a_la_dlq(m, str(e))
        try:
            entrada = mensajes.a_atender(encargo)
            # El use case es síncrono y espera a su proceso del pool: en un hilo, para no parar el event loop
            entregado = await asyncio.to_thread(self.atender().ejecutar, entrada)
        except (DatosInvalidosException, IdiomaNoSoportadoException, EntregaNoPermitidaException) as e:
            await self._contestar(m, mensajes.FALLIDA, mensajes.fallida(encargo.trabajo_id, str(e), reintentable=False))
            return await self._a_la_dlq(m, str(e))
        except SubidaFallidaException as e:
            hecho = int(cabeceras.get("x-reintento", 0))
            if e.aqui and hecho < len(self.a.reintentos):
                return await self._reintentar(m, emisor, hecho)
            motivo = f"no se pudo subir el PDF: {e.motivo}"
            await self._contestar(m, mensajes.FALLIDA, mensajes.fallida(encargo.trabajo_id, motivo, reintentable=True))
            return await self._a_la_dlq(m, motivo)
        await self._contestar(m, mensajes.MAQUETADO, mensajes.maquetado(entregado))
        await m.ack()
        logger.info("Trabajo %s maquetado (%s bytes)", entregado.trabajo_id, entregado.tamano)
        return "maquetado"

    def emisor(self, m: AbstractIncomingMessage) -> str | None:
        """El emisor del encargo, o None si no es de nadie que pueda encargar."""
        if m.user_id in self.a.emisores:
            return m.user_id
        cabeceras = m.headers or {}
        original = cabeceras.get("x-emisor")
        if m.user_id == self.a.rabbitmq_usuario and cabeceras.get("x-reintento") and original in self.a.emisores:
            return str(original)  # una copia de un reintento: la publicó este servicio
        return None

    async def _contestar(self, m: AbstractIncomingMessage, tipo: str, cuerpo: bytes) -> None:
        cabeceras = {"x-version-esquema": "1"}
        propagate.inject(cabeceras)
        await self.respuestas[m.reply_to].publish(
            aio_pika.Message(
                cuerpo,
                content_type="application/json",
                content_encoding="utf-8",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                correlation_id=m.correlation_id,
                message_id=f"{m.message_id}.{tipo.rsplit('.', 1)[1]}",
                type=tipo,
                user_id=self.a.rabbitmq_usuario,  # RabbitMQ lo comprueba: Django sabe que es del maquetador
                headers=cabeceras,
            ),
            routing_key=m.reply_to,
            mandatory=True,  # sin cola detrás, una excepción (no un mensaje perdido)
        )

    async def _reintentar(self, m: AbstractIncomingMessage, emisor: str, hecho: int) -> str:
        espera = self.a.reintentos[hecho]
        await self.reintentos.publish(
            aio_pika.Message(
                m.body,
                content_type=m.content_type,
                content_encoding=m.content_encoding,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                correlation_id=m.correlation_id,
                reply_to=m.reply_to,
                message_id=m.message_id,
                type=m.type,
                user_id=self.a.rabbitmq_usuario,
                headers={**(m.headers or {}), "x-reintento": hecho + 1, "x-emisor": emisor},
            ),
            routing_key=espera,
            mandatory=True,
        )
        await m.ack()  # la copia ya está (confirmada) en la cola de espera
        logger.warning("Encargo %s: la subida falló; reintento %s dentro de %s", m.message_id, hecho + 1, espera)
        return "reintento"

    async def _a_la_dlq(self, m: AbstractIncomingMessage, motivo: str) -> str:
        logger.error("Encargo %s a la DLQ: %s", m.message_id, motivo)
        await m.reject(requeue=False)
        return "dlq"


def registrar_metrica(consumidor: ConsumidorDeEncargos) -> None:
    """gastos.mensajeria.mensajes{cola}: lo que espera en su DLQ, por su conexión autenticada (rabbitmq_prometheus no
    está activado: va sin autenticación). El mismo nombre que en Django: una sola alerta (más de 0)."""
    medidor.create_observable_gauge(
        "gastos.mensajeria.mensajes",
        callbacks=[consumidor.observar],
        unit="{mensaje}",
        description="Mensajes en una cola de RabbitMQ (las DLQ)",
    )
```

Lo que hay que saber leer:

- **`connect_robust`**: una conexión que se reconecta sola (y vuelve a consumir) si el *broker* se reinicia. Con TLS 1.3 y solo nuestra CA (`contexto_tls`).
- **`publisher_confirms=True`** en el canal, y **`set_qos(prefetch_count=…)`**.
- **Declaraciones pasivas** (`get_queue(…, ensure=True)`, `get_exchange`): comprueban que existe lo que crearon las definiciones. Con `configure ^$` no podría crear nada, y si la topología no está, mejor no arrancar que trabajar sin DLX.
- **El orden de las comprobaciones** de `_procesar` es el de la cabecera: primero quién (`emisor`), después qué (tipo, versión, caducidad, `reply_to`, cuerpo), y solo entonces trabajo. Lo que no se entiende va a la DLQ **sin contestar**.
- **`emisor`**: el `user_id` tiene que estar en `emisores`. La copia de un reintento la publica el propio maquetador (`user_id=maquetador`), así que lleva el emisor original en `x-emisor`, y solo vale si además lleva `x-reintento` y el emisor original está permitido: `x-emisor` solo pudo ponerlo el maquetador, porque nadie más puede publicar con su `user_id`.
- **`asyncio.to_thread`**: el *use case* es síncrono (espera a su proceso del *pool*); en un hilo, el *event loop* sigue recibiendo y respondiendo a los *heartbeats*.
- **`_contestar` y después `ack`**, con `mandatory` y *confirms*. Si la respuesta no se puede publicar, la excepción llega a `procesar`, que devuelve el encargo a la cola.
- **`_reintentar`**: la copia, **confirmada**, en la cola de espera que toca (por la *routing key*), y solo entonces el *ack* del original. Sin `expiration`: en la cola de espera manda su TTL.
- **Lo inesperado** (un fallo del código): `reject(requeue=True)`. Si se repite, tras cinco devoluciones (a la sexta entrega) el `delivery-limit` de la cola lo lleva a la DLQ. 🔎 No `nack`: desde RabbitMQ 4.3, un `nack` con `requeue` no cuenta para el `delivery-limit` (el encargo volvería para siempre); un `reject` con `requeue` y una caída del consumidor, sí. Un test lo comprueba: seis entregas y una en la DLQ (§12.6).
- **La DLQ, medida** por su conexión cada 30 s, con el **mismo** nombre de métrica que Django (`gastos.mensajeria.mensajes{cola}`): una sola alerta para las dos.

El proceso, otro del mismo servicio (*bulkhead*): la ráfaga del día 1 no quita CPU a la vista previa por gRPC, con una persona esperando, y cada uno tiene su tope de memoria en producción:

```python
# maquetador/cola.py — el consumidor de los encargos por RabbitMQ: `python -m maquetador.cola` (módulo 122)
#
# El código está en infrastructure/cola. Un proceso aparte del servidor gRPC (bulkhead): la ráfaga del día 1 no quita
# CPU a la vista previa, con una persona esperando, y cada uno tiene su tope de memoria. El `if __name__` no es un
# adorno: los procesos del pool de PDF se crean con "spawn" y vuelven a importar este módulo.
import asyncio
import logging
import signal

from maquetador.ajustes import Ajustes, ajustes
from maquetador.infrastructure import container
from maquetador.infrastructure.cola.consumidor import ConsumidorDeEncargos, registrar_metrica
from maquetador.infrastructure.telemetry import caducidad, telemetria


async def servir(a: Ajustes) -> None:
    generador = container.generador()
    generador.calentar()
    consumidor = ConsumidorDeEncargos(a, container.atender_encargo)
    await consumidor.conectar()
    registrar_metrica(consumidor)
    parar = asyncio.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(senal, parar.set)
    logging.getLogger(__name__).info(
        "Maquetador escuchando %s como %s (prefetch %s)",
        "maquetador.encargos",
        a.rabbitmq_usuario,
        a.prefetch or a.procesos,
    )
    try:
        await consumidor.escuchar(parar)
    finally:
        await consumidor.cerrar()
        generador.cerrar()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx escribe cada petición en INFO con la URL entera, y la de subida del PDF es una URL prefirmada: su firma es
    # una credencial temporal (quien la lea en los logs puede escribir en esa clave del bucket mientras no caduque).
    # Sus avisos y errores siguen saliendo
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if telemetria.configurar("maquetador-cola"):
        caducidad.registrar(ajustes().tls_dir)
    asyncio.run(servir(ajustes()))


if __name__ == "__main__":
    main()
```

- **`httpx`, en `WARNING`.** httpx escribe cada petición en INFO con la URL entera, y la del `PUT` es la URL prefirmada del encargo, con su firma (`X-Amz-Signature`). Esa firma es una **credencial temporal**: mientras no caduca, quien lea los *logs* (Loki, una captura en un *issue*) puede subir lo que quiera a esa clave del *bucket*. Así que la URL no se escribe: de httpx solo salen los avisos y los errores. Los *logs* propios del consumidor dicen el `message_id` y el trabajo, nunca la URL, y `SubidaFallidaException` lleva el tipo del error o el estado HTTP, no la URL.

```diff
diff --git a/maquetador/maquetador/infrastructure/container.py b/maquetador/maquetador/infrastructure/container.py
index 6acf11c..b56a504 100644
--- a/maquetador/maquetador/infrastructure/container.py
+++ b/maquetador/maquetador/infrastructure/container.py
@@ -1,14 +1,17 @@
-# maquetador/infrastructure/container.py — composition root del maquetador (módulos 118 y 119)
+# maquetador/infrastructure/container.py — composition root del maquetador (módulos 118, 119 y 122)
 #
 # El ÚNICO sitio que sabe qué implementación va detrás de cada port. Funciones, como en estadísticas (89): el servidor
 # gRPC pide container.maquetar_informe() en cada llamada.
 from functools import lru_cache
 
 from maquetador.ajustes import ajustes
+from maquetador.application.atender_encargo_use_case.atender_encargo_use_case import AtenderEncargoUseCase
+from maquetador.application.atender_encargo_use_case.i_atender_encargo_use_case import IAtenderEncargoUseCase
 from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
 from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
 from maquetador.application.ports.i_reloj import IReloj
 from maquetador.infrastructure.clock.reloj_sistema import RelojSistema
+from maquetador.infrastructure.entrega.subida_por_http import SubidaPorHttp
 from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos
 from maquetador.infrastructure.security.claves_del_emisor import ClavesDelEmisor
 from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
@@ -28,6 +31,16 @@ def maquetar_informe() -> IMaquetarInformeUseCase:
     return MaquetarInformeUseCase(generador=generador(), reloj=reloj())
 
 
+@lru_cache
+def subida() -> SubidaPorHttp:
+    """Una por proceso: su cliente HTTP reutiliza las conexiones con el almacenamiento (módulo 122)."""
+    return SubidaPorHttp(ajustes().entregas)
+
+
+def atender_encargo() -> IAtenderEncargoUseCase:
+    return AtenderEncargoUseCase(maquetar=maquetar_informe(), subida=subida())
+
+
 @lru_cache
 def claves() -> ClavesDelEmisor:
     """Una por proceso: la caché del JWKS vive en ella (módulo 119)."""
```

## 9. Pact de mensajes, en las dos direcciones

Pact (119) también tiene contratos de **mensajes** (*message pacts*, la especificación V4 con interacciones `Async`): el consumidor dice qué necesita de cada mensaje, y el productor lo verifica con lo que publica **de verdad**, sin *broker*. Aquí hay dos consumidores, uno en cada sentido:

| Mensaje | Consumidor (escribe el *pact*) | Productor (lo verifica) | Archivo |
|---|---|---|---|
| Las respuestas | Django, con su *mapper* de verdad | El maquetador, con `mensajes.maquetado` y `mensajes.fallida` | `contratos/pacts/gastos-backend-maquetador.json` |
| El encargo | El maquetador, con `leer_encargo` y `a_atender` | Django, con el encargo que sale de `mensajes.encargo` | `contratos/pacts/maquetador-gastos-backend.json` |

```python
# backend/informes/tests/contratos/test_pact_maquetador_mensajes.py
"""Los contratos de la cola del maquetador, con Pact de mensajes (módulo 122): consumer-driven en las dos direcciones.

- Django CONSUME las respuestas (InformeMaquetado, MaquetacionFallida): este test dice qué necesita de cada una, lo
  comprueba con el mapper DE VERDAD (informes/infrastructure/cola/mensajes.py) y escribe
  contratos/pacts/gastos-backend-maquetador.json. Lo verifica el maquetador
  (maquetador/tests/contratos/test_pact_mensajes.py) con lo que publica de verdad.
- Django PRODUCE los encargos: el contrato lo escribe el maquetador (contratos/pacts/maquetador-gastos-backend.json) y
  aquí se verifica con el encargo que sale de verdad del outbox (mensajes.encargo).

Lo que no cubre un Pact de mensajes: el transporte (colas, permisos, user_id). Eso lo prueban los tests contra RabbitMQ
(eventos/tests/infrastructure/rabbitmq/) y el documento AsyncAPI (contratos/asyncapi/maquetador.yaml) lo describe."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pact import Pact, Verifier, match

from core.domain.vo.mes import Mes
from informes.domain.read_models.datos_del_informe import (
    CategoriaDelInforme,
    DatosDelInforme,
    MovimientoDelInforme,
    ResumenDelInforme,
)
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion, Entrega
from informes.infrastructure.cola import mensajes

PACTS = Path(__file__).parents[4] / "contratos" / "pacts"
UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
TRABAJO = "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"


def test_las_respuestas_que_django_sabe_leer():
    pact = Pact("gastos-backend", "maquetador").with_specification("V4")
    (
        pact.upon_receiving("un informe maquetado", "Async")
        .with_body(
            {
                "trabajoId": match.regex(TRABAJO, regex=UUID),
                "clave": match.regex(f"informes/1/2026-10-{uuid.UUID(TRABAJO).hex}.pdf", regex=r"^informes/.+\.pdf$"),
                "tamano": match.regex("11962", regex=r"^[0-9]+$"),  # int64 en ProtoJSON: texto
                "sha256": match.regex("a" * 64, regex=r"^[0-9a-f]{64}$"),
            },
            "application/json",
        )
        .with_metadata({"type": mensajes.MAQUETADO, "correlation_id": TRABAJO})
    )
    (
        pact.upon_receiving("una maquetación fallida", "Async")
        .with_body(
            {"trabajoId": match.regex(TRABAJO, regex=UUID), "motivo": match.str("Color 'red': tiene que ser #rrggbb")},
            "application/json",
        )
        .with_metadata({"type": mensajes.FALLIDA, "correlation_id": TRABAJO})
    )
    leidas = []

    def manejar(cuerpo, metadatos):
        leidas.append(mensajes.respuesta(metadatos["type"], cuerpo, metadatos["correlation_id"]))

    pact.verify(manejar, "Async")
    pact.write_file(PACTS, overwrite=True)
    buena, mala = sorted(leidas, key=lambda r: not r.maquetado)
    assert buena.maquetado and buena.tamano == 11962 and len(buena.sha256) == 64
    assert not mala.maquetado and not mala.reintentable  # sin el campo: false


def _encargo() -> bytes:
    """El encargo tal como sale del outbox: el mismo mapper que EncargosPorOutbox."""
    oct_ = Mes(2026, 10).inicio
    resumen = ResumenDelInforme(
        oct_, Decimal("1254.50"), Decimal("2000"), Decimal("745.50"), Decimal("12.25"),
        (CategoriaDelInforme("Comida", "#1e88e5", Decimal("1234.50"), Decimal("98.4")),), (),
    )  # fmt: skip
    datos = DatosDelInforme("Casa", resumen, (MovimientoDelInforme(oct_, "Pan", "Común", Decimal("-2.5"), None),))
    ahora = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)
    entrega = Entrega(
        "https://gastos.s3.eu-west-1.amazonaws.com/informes/1/x.pdf?X-Amz-Signature=f", "informes/1/x.pdf"
    )
    cuerpo, _ = mensajes.encargo(EncargoDeMaquetacion(TRABAJO, 1, datos, ahora, entrega, ahora + timedelta(minutes=10)))
    return json.dumps(cuerpo).encode()


def test_los_encargos_que_produce_django_son_los_que_espera_el_maquetador():
    contrato = PACTS / "maquetador-gastos-backend.json"
    if not contrato.is_file():
        pytest.fail(f"Falta {contrato}: lo escribe maquetador/tests/contratos/test_pact_mensajes.py")
    verificador = (
        Verifier("gastos-backend")
        .message_handler(
            {
                "un encargo de informe": {
                    "contents": _encargo(),
                    "metadata": {"type": mensajes.ENCARGO, "correlation_id": TRABAJO},
                    "content_type": "application/json",
                }
            }
        )
        .add_source(contrato)
    )
    verificador.verify()
```

```python
# maquetador/tests/contratos/test_pact_mensajes.py
"""Los contratos de la cola, del lado del maquetador (módulo 122), con Pact de mensajes.

- El maquetador CONSUME los encargos: dice qué necesita de uno, lo lee con el mapper DE VERDAD
  (infrastructure/cola/mensajes.py) y escribe contratos/pacts/maquetador-gastos-backend.json, que Django verifica
  (backend/informes/tests/contratos/test_pact_maquetador_mensajes.py).
- PRODUCE las respuestas: aquí se verifica contratos/pacts/gastos-backend-maquetador.json (lo escribió Django) con lo
  que publica de verdad (mensajes.maquetado y mensajes.fallida)."""

import json
from pathlib import Path

from pact import Pact, Verifier, match

from maquetador.application.atender_encargo_use_case.dtos.entregado_output_dto import EntregadoOutputDTO
from maquetador.infrastructure.cola import mensajes

PACTS = Path(__file__).parents[3] / "contratos" / "pacts"
UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
TRABAJO = "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"
DEC = r"^-?[0-9]+(\.[0-9]+)?$"


def _decimal(ejemplo):
    return {"valor": match.regex(ejemplo, regex=DEC)}


def _fecha():
    return {"anio": match.int(2026), "mes": match.int(10), "dia": match.int(1)}


def test_los_encargos_que_el_maquetador_sabe_atender():
    pact = Pact("maquetador", "gastos-backend").with_specification("V4")
    (
        pact.upon_receiving("un encargo de informe", "Async")
        .with_body(
            {
                "trabajoId": match.regex(TRABAJO, regex=UUID),
                "peticion": {
                    "datos": {
                        "hogar": match.str("Casa"),
                        "resumen": {
                            "mes": _fecha(),
                            "gastos": _decimal("1254.50"),
                            "ingresos": _decimal("2000"),
                            "balance": _decimal("745.50"),
                            "porCategoria": match.each_like(
                                {
                                    "nombre": match.str("Comida"),
                                    "color": match.regex("#1e88e5", regex=r"^#[0-9a-f]{6}$"),
                                    "total": _decimal("1234.50"),
                                    "porcentaje": _decimal("98.4"),
                                }
                            ),
                        },
                        "movimientos": match.each_like(
                            {
                                "fecha": _fecha(),
                                "concepto": match.str("Pan"),
                                "cuenta": match.str("Común"),
                                "importe": _decimal("-2.5"),
                            }
                        ),
                    }
                },
                "generadoEn": match.regex(
                    "2026-11-01T06:00:00Z", regex=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"
                ),
                "entrega": {
                    "url": match.regex(
                        "https://gastos.s3.eu-west-1.amazonaws.com/informes/1/x.pdf?X-Amz-Signature=f",
                        regex=r"^https?://.+",
                    ),
                    "clave": match.regex("informes/1/x.pdf", regex=r"^informes/.+\.pdf$"),
                },
            },
            "application/json",
        )
        .with_metadata({"type": mensajes.ENCARGO, "correlation_id": TRABAJO})
    )
    leidos = []

    def manejar(cuerpo, metadatos):
        encargo = mensajes.leer_encargo(cuerpo, metadatos["correlation_id"])
        leidos.append(mensajes.a_atender(encargo))

    pact.verify(manejar, "Async")
    pact.write_file(PACTS, overwrite=True)
    [entrada] = leidos
    assert entrada.trabajo_id == TRABAJO and entrada.maquetar.momento is not None and entrada.clave.endswith(".pdf")


def test_las_respuestas_que_publica_son_las_que_lee_django():
    entregado = EntregadoOutputDTO(
        trabajo_id=TRABAJO,
        clave="informes/1/2026-10-6f1c2a7e2b9d4c3e9a510d6c1b2e3f40.pdf",
        tamano=11962,
        sha256="b" * 64,
    )
    metadatos = {"correlation_id": TRABAJO}
    Verifier("maquetador").message_handler(
        {
            "un informe maquetado": {
                "contents": mensajes.maquetado(entregado),
                "metadata": metadatos | {"type": mensajes.MAQUETADO},
                "content_type": "application/json",
            },
            "una maquetación fallida": {
                "contents": mensajes.fallida(TRABAJO, "Color 'red': tiene que ser #rrggbb", reintentable=False),
                "metadata": metadatos | {"type": mensajes.FALLIDA},
                "content_type": "application/json",
            },
        }
    ).add_source(PACTS / "gastos-backend-maquetador.json").verify()
    assert json.loads(mensajes.maquetado(entregado))["tamano"] == "11962"
```

- **Los *matchers*** (`match.regex`) dicen la **forma**, no el valor: un UUID, una clave `informes/….pdf`, un SHA-256 de 64 caracteres hexadecimales. Los `int64` van como texto (`"11962"`), que es lo que dice *ProtoJSON*.
- **En el CI**, cada lado escribe su *pact* y un `git diff --exit-code` sobre `contratos/pacts` falla si el contrato cambió sin que el cambio esté en el *commit* (§11.2). Como es un monorrepo, el *pact* viaja en el repositorio; con varios repositorios, iría a un Pact Broker (§16).

Si el maquetador renombra un campo de la respuesta (`sha256` → `hash`), el *pact* de Django lo dice antes de desplegar:

```text
127.0.0.1 - - [26/Nov/2026 15:19:35] "POST /_pact/message HTTP/1.1" 200 -
127.0.0.1 - - [26/Nov/2026 15:19:35] "POST /_pact/message HTTP/1.1" 200 -


Please note:
We are tracking events anonymously to gather important usage statistics like Pact version and operating system. To disable tracking, set the 'PACT_DO_NOT_TRACK' environment variable to 'true'.



Verifying a pact between gastos-backend and maquetador

  un informe maquetado (3ms loading, 19ms verification)
    generates a message which
      includes metadata
        "contentType" with value "application/json" (OK)
        "correlation_id" with value "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40" (OK)
        "type" with value "gastos.maquetador.v1.InformeMaquetado" (OK)
      has a matching body (FAILED)

  una maquetación fallida (3ms loading, 2ms verification)
    generates a message which
      includes metadata
        "contentType" with value "application/json" (OK)
        "type" with value "gastos.maquetador.v1.MaquetacionFallida" (OK)
        "correlation_id" with value "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40" (OK)
      has a matching body (OK)


Failures:

1) Verifying a pact between gastos-backend and maquetador - un informe maquetado
    1.1) has a matching body
           $ -> Actual map is missing the following keys: sha256
    {
    -  "clave": "informes/1/2026-10-6f1c2a7e2b9d4c3e9a510d6c1b2e3f40.pdf",
  "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "tamano": "11962",
    +  "clave": "informes/1/x.pdf",
  "hash": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "tamano": "3",
      "trabajoId": "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"
}


There were 1 pact failures

ROJO: RuntimeError
```
## 10. Producción

### 10.1 `compose.prod.yaml`: el *broker*, dos procesos nuevos y un `.env` para cada uno

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -175,7 +175,9 @@ services:
     <<: *backend
     # Módulo 121: el único proceso de Django con credenciales de Kafka (KAFKA_CONTRASENA, en .env.relay): el usuario
     # gastos-relay solo puede escribir en los topics de eventos (KAFKA_USUARIO, también en .env.relay: el ejercicio 2
-    # turna gastos-relay y gastos-relay-b para rotar sin cortes). La web y los workers no pueden ni conectarse
+    # turna gastos-relay y gastos-relay-b para rotar sin cortes). La web y los workers no pueden ni conectarse.
+    # Módulo 122: y los comandos del outbox a RabbitMQ, con gastos-comandos (RABBITMQ_COMANDOS_CONTRASENA, también en
+    # .env.relay): solo puede publicar en maquetador.encargos
     env_file: [.env, .env.relay]
     environment: { OTEL_SERVICE_NAME: gastos-relay }
     command: ["python", "manage.py", "publicar_eventos"]
@@ -189,6 +191,21 @@ services:
         # (medido: manage.py con prod.py, tras django.setup()), y en marcha, algo más. 512 MB deja margen
         limits: { memory: 512m }
 
+  # Módulo 122: las respuestas del maquetador (gastos.informes.respuestas) con gastos-respuestas, que solo puede leer
+  # esa cola (.env.respuestas). Se pueden poner varias réplicas: el inbox (el estado del informe) evita duplicados
+  informes-respuestas:
+    <<: *backend
+    env_file: [.env, .env.respuestas]
+    environment: { OTEL_SERVICE_NAME: gastos-informes-respuestas }
+    command: ["python", "manage.py", "escuchar_respuestas_maquetador"]
+    depends_on: *tras-migrar
+    stop_grace_period: 30s
+    deploy:
+      resources:
+        # Django entero, como el relay: unos 280 MB de RSS solo al cargarlo (manage.py con prod.py, tras
+        # django.setup()) y unos 330 en marcha, después de recibir respuestas
+        limits: { memory: 512m }
+
   kafka:
     image: apache/kafka:4.3.2
     restart: unless-stopped
@@ -306,6 +323,45 @@ services:
       driver: json-file
       options: { max-size: "10m", max-file: "3" }
 
+  # Módulo 122: la segunda puerta del maquetador, los encargos por RabbitMQ (python -m maquetador.cola). Otro proceso
+  # del mismo servicio (bulkhead): la ráfaga del día 1 no quita CPU a la vista previa por gRPC. Su usuario de RabbitMQ
+  # (MAQUETADOR_RABBITMQ_CONTRASENA, en .env.maquetador) solo lee maquetador.encargos y contesta a las respuestas. Sube
+  # los PDF con la URL prefirmada del encargo, y solo al bucket de los informes (MAQUETADOR_ENTREGAS): sin credenciales
+  # de S3. Con salida a la red (el S3), pero sin el IMDS: es el que pide URL que llegan en mensajes (la etiqueta
+  # gastos.imds, ejercicio 3 del 120)
+  maquetador-cola:
+    image: ghcr.io/${GHCR_OWNER}/gastos-maquetador:${VERSION:-latest}
+    restart: unless-stopped
+    env_file: .env.maquetador
+    command: ["python", "-m", "maquetador.cola"]
+    environment:
+      MAQUETADOR_EMISOR: ${OAUTH_ISSUER:?Falta OAUTH_ISSUER en .env}
+      MAQUETADOR_JWKS_URL: http://web:8000/api/oauth/.well-known/jwks.json
+      MAQUETADOR_RABBITMQ_HOST: rabbitmq
+      MAQUETADOR_ENTREGAS: '["https://${S3_BUCKET:?Falta S3_BUCKET en .env}.s3.amazonaws.com/informes/"]'
+      OTEL_ENABLED: ${OTEL_ENABLED:-false}
+      OTEL_SERVICE_NAME: maquetador-cola
+      OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
+      OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
+    volumes: ["./tls/maquetador/ca.crt:/run/tls/ca.crt:ro"] # solo la CA (la del broker); su clave de servidor, no
+    healthcheck:
+      disable: true # el de la imagen es el de gRPC
+    depends_on:
+      rabbitmq: { condition: service_healthy }
+    stop_grace_period: 30s
+    read_only: true
+    tmpfs: [/tmp]
+    cap_drop: [ALL]
+    security_opt: ["no-new-privileges:true"]
+    labels:
+      gastos.imds: bloqueado # ejercicio 3 del 120: sin el IMDS (infra/aws/bloquear-imds.sh)
+    deploy:
+      resources:
+        limits: { memory: 512m } # como el maquetador: con sus dos procesos de PDF, 250-310 MiB medidos
+    logging:
+      driver: json-file
+      options: { max-size: "10m", max-file: "3" }
+
   estadisticas-consumidor: # hasta 3 réplicas (una por partición de gastos.movimientos)
     <<: *estadisticas
     environment:
@@ -346,35 +402,45 @@ services:
     command: ["redis-server", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "allkeys-lru"]
     volumes: [redisdata:/data]
 
-  rabbitmq: # el broker de Celery
+  # El broker de Celery y, desde el módulo 122, de los comandos entre servicios. La misma seguridad que en desarrollo
+  # (infra/rabbitmq/rabbitmq.conf): solo TLS en el 5671 (el 5672 no existe), un usuario por servicio con permisos
+  # mínimos, sin guest, sin panel y sin el endpoint de Prometheus (infra/rabbitmq/plugins). La topología, los usuarios
+  # y los hashes de sus contraseñas, de rabbitmq/definitions.json, que escribe desplegar-desde-ssm.sh (0700)
+  rabbitmq:
     image: rabbitmq:4.2-alpine
     restart: unless-stopped
+    env_file: .env.rabbitmq # solo la huella de su certificado: si cambia, el broker se recrea con el nuevo
     environment:
-      RABBITMQ_DEFAULT_USER: ${RABBITMQ_USER}
-      RABBITMQ_DEFAULT_PASS: ${RABBITMQ_PASSWORD}
-      # El nombre del nodo, fijo. RabbitMQ guarda sus datos en /var/lib/rabbitmq/mnesia/<nodo>, y el nodo se llama
-      # por defecto como el hostname del contenedor, que cambia cada vez que Compose lo recrea: con otro nombre, el
-      # broker arrancaría vacío (sin las colas ni los mensajes pendientes) aunque el volumen siga ahí
+      # El nombre del nodo, fijo: sus datos (las colas duraderas) no dependen del hostname del contenedor, que cambia
+      # al recrearlo. La distribución de Erlang (la de rabbitmqctl), solo en 127.0.0.1 del contenedor
       RABBITMQ_NODENAME: rabbit@localhost
-    volumes: [rabbitdata:/var/lib/rabbitmq]
-    configs:
-      # Sin plugins. La imagen trae activado rabbitmq_prometheus, que sirve sus métricas en el 15692 sin
-      # autenticación: cualquier contenedor de la red interna leería los nombres de las colas y las conexiones
-      - { source: rabbitmq-plugins, target: /etc/rabbitmq/enabled_plugins }
+      ERL_EPMD_ADDRESS: 127.0.0.1
+      RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS: -kernel inet_dist_use_interface {127,0,0,1}
+    volumes:
+      - rabbitdata:/var/lib/rabbitmq
+      - ./infra/rabbitmq/rabbitmq.conf:/etc/rabbitmq/conf.d/20-gastos.conf:ro
+      - ./infra/rabbitmq/plugins:/etc/rabbitmq/enabled_plugins:ro
+      - ./rabbitmq/definitions.json:/etc/rabbitmq/definitions.json:ro
+      - ./tls/rabbitmq:/run/tls:ro # su certificado (CN=rabbitmq, de SSM: subir-certificados.sh) y la CA
+    expose: ["5671"]
     healthcheck:
-      test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
+      # Con el usuario del broker: rabbitmq-diagnostics como root, si llega antes que el broker, crea la cookie de
+      # Erlang como root y el broker ya no la puede leer (no arranca: «.erlang.cookie: eacces»)
+      test: ["CMD", "su-exec", "rabbitmq", "rabbitmq-diagnostics", "-q", "check_port_listener", "5671"]
       interval: 30s
       retries: 5
+    deploy:
+      resources:
+        limits: { memory: 512m }
+    logging:
+      driver: json-file
+      options: { max-size: "10m", max-file: "3" }
 
 networks:
   edge: # módulo 86: la red compartida con Caddy (la crea desplegar.sh). Solo web y estadisticas-api están en ella
     name: gastos-edge
     external: true
 
-configs:
-  rabbitmq-plugins:
-    content: "[]." # la lista de plugins activados de RabbitMQ: vacía
-
 volumes:
   kafkadata: # módulo 85
   redisdata:
```

- **El *broker***: la misma seguridad que en desarrollo (`rabbitmq.conf`), sin *plugins* ni panel y con la topología, los usuarios y sus *hashes* de `rabbitmq/definitions.json`, que escribe `desplegar-desde-ssm.sh` (§10.3). Su certificado, de `tls/rabbitmq/`, y en `.env.rabbitmq` solo la huella: si cambia, el *broker* se recrea con el nuevo (la rotación del 120). El nodo con nombre fijo, la distribución de Erlang en 127.0.0.1 y el *healthcheck* con `su-exec`, como en desarrollo. 512 MB de memoria.
- **El *relay***, con `.env.relay`: su contraseña de Kafka (121) y la de `gastos-comandos`. Sigue siendo el único proceso de Django que publica fuera de Celery.
- **`informes-respuestas`**, el contenedor de `escuchar_respuestas_maquetador`, con `.env.respuestas`: solo la contraseña de `gastos-respuestas`. Admite réplicas (el *inbox* evita los duplicados). 512 MB, como el *relay*: es Django entero, unos 280 MB solo al cargarlo y unos 330 en marcha.
- **`maquetador-cola`**, la segunda puerta del maquetador: la misma imagen que `maquetador`, con `python -m maquetador.cola`. De `tls/maquetador/` monta **solo el `ca.crt`** (para comprobar el *broker*; su clave de servidor de gRPC no la necesita), de solo lectura, sin *capabilities*, con 512 MB, como `maquetador` (sus dos procesos de PDF, maquetando a la vez, rondan los 300 MiB). `MAQUETADOR_ENTREGAS` es el bucket de los informes del entorno, con el *endpoint* global con el que firma boto3 (§6.5). Tiene salida a la red (el `PUT` a S3) y ninguna credencial de AWS: lo que le impide pedir otra cosa es la lista. Es el contenedor que hace peticiones a URL que llegan en mensajes, así que lleva también la etiqueta `gastos.imds: bloqueado` del ejercicio 3 del 120: si lo hiciste, `bloquear-imds.sh` le corta el servicio de metadatos de la EC2 (y con él las credenciales del rol de la máquina) igual que a `maquetador`, sin tocar el *script*.
- **Celery** (la web, los *workers* y Beat) recibe `CELERY_RABBITMQ_CONTRASENA` en el `.env` de Django: todos los procesos de Django encolan o consumen tareas.

### 10.2 Los secretos

Cuatro contraseñas, cada una con el prefijo de su servicio (120). `gastos-respuestas` es un "servicio" nuevo en SSM (`RESPUESTAS__`), aunque su imagen sea la de Django, igual que el *relay* en el 121:

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
index 394248c..683227e 100644
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -1,6 +1,7 @@
-# infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulos 86 y 120). Sin valores: es la plantilla.
+# infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulos 86, 120, 121 y 122). Sin valores: es la
+# plantilla.
 # Por servicio (módulo 120): sin prefijo, los de Django (→ /gastos/<entorno>/backend/, su .env); MAQUETADOR__…,
-# ESTADISTICAS__…, RELAY__… y KAFKA__… (módulo 121), los de esos servicios (→ /gastos/<entorno>/<servicio>/, su
+# ESTADISTICAS__…, RELAY__… y KAFKA__… (módulo 121) y RESPUESTAS__… (módulo 122), los de esos servicios (→ /gastos/<entorno>/<servicio>/, su
 # .env.<servicio>). Un contenedor solo recibe los suyos. Los certificados de mTLS no van aquí:
 # infra/aws/subir-certificados.sh (los emite con la CA)
 #   cp infra/secretos/plantilla.env infra/secretos/staging.env   # rellénalo (y lo mismo para produccion.env)
@@ -36,9 +37,14 @@ GITHUB_CLIENT_SECRET=
 APPLE_PRIVATE_KEY=
 MICROSOFT_CLIENT_SECRET=
 
-# ── RabbitMQ (la contraseña va dos veces: sola y dentro de la URL). PostgreSQL no: Aurora, con IAM (módulo 86) ──
-RABBITMQ_PASSWORD=
-CELERY_BROKER_URL=amqp://gastos:LA_MISMA_CONTRASEÑA@rabbitmq:5672//
+# ── RabbitMQ (módulo 122): una contraseña por usuario. python3 -c "import secrets; print(secrets.token_urlsafe(24))".
+# El broker no las guarda: desplegar-desde-ssm.sh pone en sus definiciones solo un hash. PostgreSQL no: Aurora, con IAM
+# Celery (gastos-celery, vhost "/"): todos los procesos de Django
+CELERY_RABBITMQ_CONTRASENA=
+# El relay (gastos-comandos: solo publica los encargos al maquetador). Solo la ve su contenedor (.env.relay)
+RELAY__RABBITMQ_COMANDOS_CONTRASENA=
+# escuchar_respuestas_maquetador (gastos-respuestas: solo lee las respuestas). Solo la ve su contenedor (.env.respuestas)
+RESPUESTAS__RABBITMQ_RESPUESTAS_CONTRASENA=
 # ── Servicios externos (S3, sin claves: el rol de la EC2) ──
 # Las imágenes de GHCR (privadas): un token de GitHub de grano fino con SOLO "Packages: read" (módulo 86)
 GHCR_TOKEN=
@@ -69,8 +75,11 @@ ORIGEN_SECRETO=
 # Solo mientras se rota (ejercicio 4 del 86): el valor anterior, que sigue valiendo hasta que Vercel tenga el nuevo
 # ORIGEN_SECRETO_ANTERIOR=
 
-# ── Maquetador (MAQUETADOR__…, módulo 120): de momento ninguno. Su identidad es su certificado (subir-certificados.sh)
-# y no guarda secretos: comprueba tokens con las claves públicas del JWKS ──
+# ── Maquetador (MAQUETADOR__…, módulo 120). Su identidad para gRPC es su certificado (subir-certificados.sh), y
+# comprueba tokens con las claves públicas del JWKS ──
+# Módulo 122: su contraseña de RabbitMQ (usuario maquetador: leer los encargos y contestar). Tras el prefijo, el nombre
+# de la variable tal como la lee el maquetador (sus ajustes van con MAQUETADOR_)
+MAQUETADOR__MAQUETADOR_RABBITMQ_CONTRASENA=
 
 # ── Estadísticas (ESTADISTICAS__…, módulo 120). Su base de datos, con IAM (sin contraseña) ──
 # Ejercicio 1 del 119: el secreto de su cliente de OAuth para la introspección (si se usa)
```

```diff
diff --git a/infra/aws/subir-secretos.sh b/infra/aws/subir-secretos.sh
index f982b14..740867a 100755
--- a/infra/aws/subir-secretos.sh
+++ b/infra/aws/subir-secretos.sh
@@ -1,5 +1,5 @@
 #!/usr/bin/env bash
-# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulos 86, 120 y 121).
+# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulos 86, 120, 121 y 122).
 #
 # SOPS sigue siendo la FUENTE (cifrada y versionada en el repositorio, con su historial y sus revisiones); SSM es
 # donde los LEEN la EC2 y la Lambda, con su rol de IAM. Ni GitHub ni la máquina tienen la clave de age.
@@ -8,6 +8,7 @@
 #   ESTADISTICAS__CLAVE=valor → /gastos/<entorno>/estadisticas/CLAVE
 #   RELAY__CLAVE=valor        → /gastos/<entorno>/relay/CLAVE      (módulo 121: su contraseña de Kafka)
 #   KAFKA__CLAVE=valor        → /gastos/<entorno>/kafka/CLAVE      (módulo 121: la del admin de Kafka)
+#   RESPUESTAS__CLAVE=valor   → /gastos/<entorno>/respuestas/CLAVE (módulo 122: escuchar_respuestas_maquetador)
 #   CLAVE=valor (sin prefijo) → /gastos/<entorno>/backend/CLAVE   (Django: web, workers, beat… y la Lambda)
 # SecureString, cifrado con la clave aws/ssm; nivel estándar, gratis. Los valores no se imprimen ni pasan por la línea
 # de órdenes: van por la entrada estándar, en JSON. Los certificados de mTLS no están aquí: subir-certificados.sh.
@@ -29,7 +30,7 @@ while IFS= read -r linea; do
   if [[ $clave == *__* ]]; then
     servicio=$(tr '[:upper:]' '[:lower:]' <<<"${clave%%__*}")
     clave="${clave#*__}"
-    case "$servicio" in maquetador | estadisticas | relay | kafka) ;; *) echo "❌ Servicio desconocido en la clave: $servicio"; exit 1 ;; esac
+    case "$servicio" in maquetador | estadisticas | relay | kafka | respuestas) ;; *) echo "❌ Servicio desconocido en la clave: $servicio"; exit 1 ;; esac
   fi
   [[ $clave == TLS_* ]] && { echo "❌ $clave: los certificados van con subir-certificados.sh"; exit 1; }
   python3 -c 'import json,sys; print(json.dumps({"Name": sys.argv[1], "Value": sys.stdin.read().removesuffix("\n"), "Type": "SecureString", "Overwrite": True}))' \
```

- **`MAQUETADOR__MAQUETADOR_RABBITMQ_CONTRASENA`**: tras el prefijo del servicio va el nombre de la variable tal como la lee el maquetador, que lleva su `MAQUETADOR_` (pydantic-settings).

### 10.3 `desplegar-desde-ssm.sh`: un `.env` por servicio y las definiciones

```diff
diff --git a/infra/aws/desplegar-desde-ssm.sh b/infra/aws/desplegar-desde-ssm.sh
--- a/infra/aws/desplegar-desde-ssm.sh
+++ b/infra/aws/desplegar-desde-ssm.sh
@@ -1,5 +1,5 @@
 #!/usr/bin/env bash
-# infra/aws/desplegar-desde-ssm.sh — EN la EC2, en el directorio de un entorno (módulos 86 y 120):
+# infra/aws/desplegar-desde-ssm.sh — EN la EC2, en el directorio de un entorno (módulos 86, 120, 121 y 122):
 #   cd /opt/gastos/staging && ./infra/aws/desplegar-desde-ssm.sh staging
 # Lo llaman el CI (por SSM Run Command, tras dejar aquí el paquete) y el arranque de una máquina nueva. Monta los
 # .env con la configuración del paquete (infra/entornos/<entorno>.env) y los secretos de SSM, que lee con el rol de
@@ -17,6 +17,11 @@ REGION="${REGION:-$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $(curl -fsS -m
 #   estadisticas → .env.estadisticas y tls/estadisticas/
 #   relay        → .env.relay (módulo 121: su contraseña de Kafka; sin certificado propio: usa la CA de tls/backend/)
 #   kafka        → .env.kafka (la contraseña del admin, para formatear) y tls/kafka/ (módulo 121)
+#   respuestas   → .env.respuestas (módulo 122: la contraseña de RabbitMQ de escuchar_respuestas_maquetador)
+#   rabbitmq     → .env.rabbitmq (solo la huella) y tls/rabbitmq/ (módulo 122)
+# Y rabbitmq/definitions.json (módulo 122): la topología del paquete (infra/rabbitmq/definitions.json) con el hash de la
+# contraseña de cada usuario de RabbitMQ, que se lee de SU servicio (una sola fuente por secreto). El broker la carga al
+# arrancar y desplegar.sh la vuelve a importar en cada despliegue (una contraseña cambiada vale sin reiniciarlo).
 # Y .env.kafka-admin (módulo 121), para el contenedor que crea usuarios, ACLs y topics: la contraseña del admin y la de
 # cada usuario SCRAM, copiadas de los suyos (una sola fuente por secreto: SOPS → SSM del servicio que la usa).
 # Los TLS_* (los PEM, de varias líneas) van a archivos; el resto, a su .env. Cada .env lleva además la huella de su
@@ -36,6 +41,8 @@ SERVICIOS = {
     "estadisticas": (".env.estadisticas", True),
     "relay": (".env.relay", False),
     "kafka": (".env.kafka", True),
+    "respuestas": (".env.respuestas", False),
+    "rabbitmq": (".env.rabbitmq", True),
 }
 # Los usuarios SCRAM de cada servicio (infra/kafka/aprovisionar.py). KAFKA_USUARIO, en SSM si se ha rotado (ejercicio
 # 2: el usuario y su pareja -b se turnan); si no, el de siempre
@@ -108,6 +115,26 @@ for servicio in USUARIOS_KAFKA:
         lineas.append(f"{variable(pareja(p['KAFKA_USUARIO']))}={p['KAFKA_CONTRASENA_ANTERIOR']}")
 Path(".env.kafka-admin.nuevo").write_text("\n".join(lineas) + "\n")
 os.replace(".env.kafka-admin.nuevo", ".env.kafka-admin")
+
+# Módulo 122: las definiciones de RabbitMQ con los hashes. Cada contraseña, de la variable de su servicio
+CONTRASENAS_RABBITMQ = {
+    "gastos-celery": ("backend", "CELERY_RABBITMQ_CONTRASENA"),
+    "gastos-comandos": ("relay", "RABBITMQ_COMANDOS_CONTRASENA"),
+    "gastos-respuestas": ("respuestas", "RABBITMQ_RESPUESTAS_CONTRASENA"),
+    "maquetador": ("maquetador", "MAQUETADOR_RABBITMQ_CONTRASENA"),
+}
+entorno_rabbitmq = {"PATH": os.environ["PATH"]}
+for usuario, (servicio, clave) in CONTRASENAS_RABBITMQ.items():
+    if not leidos[servicio].get(clave):
+        sys.exit(f"❌ Falta /gastos/{entorno}/{servicio}/{clave} (infra/secretos/{entorno}.env: subir-secretos.sh)")
+    entorno_rabbitmq["RABBITMQ_CONTRASENA_" + usuario.upper().replace("-", "_")] = leidos[servicio][clave]
+Path("rabbitmq").mkdir(mode=0o700, exist_ok=True)
+os.chmod("rabbitmq", 0o700)
+subprocess.run(  # las contraseñas por el entorno del proceso, no por argv (se verían en ps)
+    [sys.executable, "infra/rabbitmq/definiciones.py", "generar", "--salida", "rabbitmq/definitions.json",
+     *[f"--exigir={u}" for u in CONTRASENAS_RABBITMQ]],
+    env=entorno_rabbitmq, check=True, stdout=subprocess.DEVNULL,
+)
 PY
 # Las imágenes son privadas: un token de GitHub de SOLO lectura (read:packages), de SSM como los demás. La máquina
 # es nueva a menudo: el login no puede ser un paso a mano
```

- **`.env.respuestas`** (sin certificado propio: usa la CA de `tls/backend/`) y **`.env.rabbitmq`** (solo la huella de `tls/rabbitmq/`).
- **`rabbitmq/definitions.json`**: la topología del paquete con el *hash* de cada contraseña, que se lee de **su** servicio en SSM. **Una sola fuente por secreto**: la contraseña de `gastos-comandos` está en `/gastos/<entorno>/relay/`, y de ahí salen el `.env.relay` y su *hash*. Si falta una, no hay despliegue.
- **Las contraseñas pasan a `definiciones.py` por el entorno**, no por argumentos (se verían en `ps`), y el directorio queda en 0700.

Probado con un `aws` falso y certificados de una CA de prueba (los valores, ocultos):

```text
$ PATH=<aws falso>:$PATH ./infra/aws/desplegar-desde-ssm.sh staging
(desplegar.sh simulado)

$ ls -la rabbitmq tls/rabbitmq
rabbitmq:
total 20
drwx------ 2 root root 4096 Nov 26 15:05 .
drwxr-xr-x 5 root root 4096 Nov 26 15:06 ..
-rw-r--r-- 1 root root 8208 Nov 26 15:05 definitions.json

tls/rabbitmq:
total 20
drwxr-xr-x 2 root root 4096 Nov 26 15:05 .
drwx------ 7 root root 4096 Nov 26 15:05 ..
-rw-r--r-- 1 root root  660 Nov 26 15:05 ca.crt
-rw-r--r-- 1 root root  725 Nov 26 15:05 tls.crt
-rw-r--r-- 1 root root  241 Nov 26 15:05 tls.key

# usuarios en rabbitmq/definitions.json (sin monitor: en producción no hay panel)
['gastos-celery', 'gastos-comandos', 'gastos-respuestas', 'maquetador']
password_hash, formato: [48, 48, 48, 48] (base64 de 4+32 bytes)

# claves de cada .env (sin valores)
.env.relay: KAFKA_CONTRASENA KAFKA_USUARIO RABBITMQ_COMANDOS_CONTRASENA 
.env.respuestas: RABBITMQ_RESPUESTAS_CONTRASENA 
.env.maquetador: MAQUETADOR_RABBITMQ_CONTRASENA TLS_HUELLA
.env.rabbitmq: TLS_HUELLA 
.env (backend): RABBITMQ_HOST CELERY_RABBITMQ_CONTRASENA 

# sin la contraseña de gastos-respuestas en SSM, no despliega:
❌ Falta /gastos/staging/respuestas/RABBITMQ_RESPUESTAS_CONTRASENA (infra/secretos/staging.env: subir-secretos.sh)
```

### 10.4 El despliegue

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -21,7 +21,7 @@ export VERSION="${NUEVA#v}"                     # v1.4.0 → 1.4.0 (la etiqueta
 COMPOSE="docker compose"                        # COMPOSE_FILE y COMPOSE_PROJECT_NAME, del .env
 # La puerta, con SU directorio y SU nombre: si no, se aplicarían el .env y el COMPOSE_PROJECT_NAME de este entorno
 EDGE="docker compose --project-directory ../edge -p gastos-edge -f ../edge/compose.edge.yaml"
-SERVICIOS="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor estadisticas-interno maquetador"  # 107: worker-asistente; 120: estadisticas-interno y maquetador
+SERVICIOS="web worker worker-ocr worker-asistente beat tasks-worker relay informes-respuestas estadisticas-api estadisticas-consumidor estadisticas-interno maquetador maquetador-cola"  # 107: worker-asistente; 120: estadisticas-interno y maquetador; 122: informes-respuestas y maquetador-cola
 
 echo "▶ $ENTORNO: desplegando $VERSION"
 ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver
@@ -48,7 +48,10 @@ $EDGE exec -T caddy caddy reload --config /etc/caddy/Caddyfile   # el sitio nuev
 
 # ── 2. El entorno (módulos 83-85) ──
 $COMPOSE pull --quiet
-$COMPOSE up -d redis rabbitmq collector kafka  # collector: módulo 84; kafka: módulo 85. La BD es Aurora (fuera)
+$COMPOSE up -d --wait redis rabbitmq collector kafka  # collector: módulo 84; kafka: módulo 85. La BD es Aurora (fuera)
+# Módulo 122: las definiciones de RabbitMQ otra vez (desplegar-desde-ssm.sh acaba de escribirlas): una contraseña o un
+# permiso cambiado vale ya, sin reiniciar el broker ni cortar las conexiones abiertas
+$COMPOSE exec -T rabbitmq rabbitmqctl import_definitions /etc/rabbitmq/definitions.json
 $COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
 $COMPOSE run --rm kafka-admin                  # módulos 85 y 121: usuarios SCRAM, ACLs y topics (idempotente)
 infra/kafka/cuotas.sh                          # ejercicio 3 del 121: las cuotas por usuario (idempotente)
```

- **`up -d --wait`**: el *broker* (y los demás) sanos antes de seguir.
- **`rabbitmqctl import_definitions` en cada despliegue**: `desplegar-desde-ssm.sh` acaba de escribir las definiciones, y una contraseña o un permiso cambiado vale ya, sin reiniciar el *broker* ni cortar las conexiones abiertas. Una contraseña nueva vale para las conexiones **nuevas**; las abiertas siguen hasta que su proceso se recrea, en el mismo despliegue. Entre el `import_definitions` y la recreación de cada contenedor, una conexión **nueva** de un proceso viejo (con la contraseña anterior) se rechaza: unos segundos en los que, por ejemplo, la web no puede encolar. Para rotar sin ese hueco, dos usuarios que se turnan, como en el ejercicio 2 del 121.
- **`informes-respuestas` y `maquetador-cola`**, en la lista de servicios que se despliegan.

Los archivos de RabbitMQ, en el paquete que se copia a la máquina:

```diff
diff --git a/infra/aws/desplegar-por-ssm.sh b/infra/aws/desplegar-por-ssm.sh
--- a/infra/aws/desplegar-por-ssm.sh
+++ b/infra/aws/desplegar-por-ssm.sh
@@ -24,6 +24,7 @@ opcionales=()
 tar -cf "$paquete" VERSION compose.prod.yaml compose.edge.yaml infra/Caddyfile infra/desplegar.sh \
   infra/aws/desplegar-desde-ssm.sh infra/aws/bloquear-imds.sh infra/observabilidad/otelcol.prod.yaml \
   infra/kafka/broker.env infra/kafka/arrancar.sh infra/kafka/aprovisionar.py infra/kafka/cuotas.sh \
+  infra/rabbitmq/rabbitmq.conf infra/rabbitmq/plugins infra/rabbitmq/definitions.json infra/rabbitmq/definiciones.py \
   "infra/entornos/$ENTORNO.env" "${opcionales[@]}"
 rm VERSION
 aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar" --region "$AWS_REGION" --only-show-errors
```

**El primer despliegue con este módulo**, en este orden:

1. Las cuatro contraseñas (`CELERY_RABBITMQ_CONTRASENA`, `RELAY__RABBITMQ_COMANDOS_CONTRASENA`, `RESPUESTAS__RABBITMQ_RESPUESTAS_CONTRASENA` y `MAQUETADOR__MAQUETADOR_RABBITMQ_CONTRASENA`) en `sops edit infra/secretos/<entorno>.env`, y `infra/aws/subir-secretos.sh <entorno>`.
2. `infra/aws/subir-certificados.sh <entorno>`: emite y sube también el certificado `rabbitmq`, que `desplegar-desde-ssm.sh` necesita (`tls/rabbitmq/`).
3. Borrar `RABBITMQ_PASSWORD` y `CELERY_BROKER_URL` de `infra/secretos/<entorno>.env` y de `/gastos/<entorno>/backend/` en SSM (`aws ssm delete-parameters --names …`).
4. En la EC2, el volumen de RabbitMQ vacío: `docker compose down rabbitmq && docker volume rm <proyecto>_rabbitdata` (el porqué, en §13).
5. Desplegar (`git tag` o, a mano, `VERSION=… ./infra/desplegar.sh`).

La configuración de cada entorno: el informe por la cola y el *broker* por su nombre (las credenciales, en los secretos):

```diff
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
index bc06239..6588851 100644
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -22,8 +22,9 @@ OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
 # Módulo 120: los otros servicios, con mTLS (el certificado de gastos-backend, en tls/backend/: desplegar-desde-ssm.sh).
 # La sección de estadísticas del informe, del listener interno de estadísticas
 INFORMES_ESTADISTICAS_URL=https://estadisticas-interno:8443
-# Y el PDF, del maquetador por gRPC (con local, WeasyPrint dentro de Django: es cambiar esta línea)
-INFORMES_MAQUETADOR=grpc
+# Y el PDF, del maquetador: el informe del día 1 y el que se pide, ENCARGADOS por RabbitMQ (módulo 122); la vista previa,
+# por gRPC. Con grpc, todo por gRPC; con local, WeasyPrint dentro de Django: es cambiar esta línea
+INFORMES_MAQUETADOR=cola
 MAQUETADOR_GRPC_DESTINO=maquetador:50051
 WS_ORIGENES=https://gastos.tudominio.com
 
@@ -59,7 +60,7 @@ TICKETS_SQS_URL=https://sqs.eu-west-1.amazonaws.com/ID_DE_CUENTA/gastos-tickets-
 REDIS_URL=redis://redis:6379/1
 REDIS_CHANNELS_URL=redis://redis:6379/2
 CELERY_RESULT_BACKEND=redis://redis:6379/0
-RABBITMQ_USER=gastos
+RABBITMQ_HOST=rabbitmq # módulo 122: TLS en el 5671, un usuario por proceso (las contraseñas, en infra/secretos/)
 
 # ── Archivos: S3, un bucket por entorno (terraform output buckets_archivos). Sin claves: el rol de la EC2 ──
 S3_BUCKET=gastos-archivos-produccion-ID_DE_CUENTA
```

```diff
diff --git a/infra/entornos/staging.env b/infra/entornos/staging.env
index 33597fa..c99888c 100644
--- a/infra/entornos/staging.env
+++ b/infra/entornos/staging.env
@@ -22,8 +22,9 @@ OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
 # Módulo 120: los otros servicios, con mTLS (el certificado de gastos-backend, en tls/backend/: desplegar-desde-ssm.sh).
 # La sección de estadísticas del informe, del listener interno de estadísticas
 INFORMES_ESTADISTICAS_URL=https://estadisticas-interno:8443
-# Y el PDF, del maquetador por gRPC (con local, WeasyPrint dentro de Django: es cambiar esta línea)
-INFORMES_MAQUETADOR=grpc
+# Y el PDF, del maquetador: el informe del día 1 y el que se pide, ENCARGADOS por RabbitMQ (módulo 122); la vista previa,
+# por gRPC. Con grpc, todo por gRPC; con local, WeasyPrint dentro de Django: es cambiar esta línea
+INFORMES_MAQUETADOR=cola
 MAQUETADOR_GRPC_DESTINO=maquetador:50051
 WS_ORIGENES=https://staging.gastos.tudominio.com
 
@@ -59,7 +60,7 @@ TICKETS_SQS_URL=https://sqs.eu-west-1.amazonaws.com/ID_DE_CUENTA/gastos-tickets-
 REDIS_URL=redis://redis:6379/1
 REDIS_CHANNELS_URL=redis://redis:6379/2
 CELERY_RESULT_BACKEND=redis://redis:6379/0
-RABBITMQ_USER=gastos
+RABBITMQ_HOST=rabbitmq # módulo 122: TLS en el 5671, un usuario por proceso (las contraseñas, en infra/secretos/)
 
 # ── Archivos: S3, un bucket por entorno (terraform output buckets_archivos). Sin claves: el rol de la EC2 ──
 S3_BUCKET=gastos-archivos-staging-ID_DE_CUENTA
```

En `prod.py`, la CA con la que se comprueba el *broker* y la contraseña de Celery, que **sí** se exige ahí: la web encola tareas, y sin ella no podría (y el *broker* no tiene `guest`). Las de `gastos-comandos` y `gastos-respuestas` no: solo las tienen sus procesos, y sus conexiones no se montan sin ellas:

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -4,6 +4,8 @@ from pathlib import Path
 
 from django.core.exceptions import ImproperlyConfigured
 
+from core.infrastructure.rabbitmq.conexion import opciones_tls as tls_de_rabbitmq
+
 from .base import *  # noqa: F403
 
 DEBUG = False
@@ -142,6 +144,13 @@ if INFORMES_MAQUETADOR != "local" or INFORMES_ESTADISTICAS_URL:
         )
 if INFORMES_ESTADISTICAS_URL and not INFORMES_ESTADISTICAS_URL.startswith("https://"):
     raise ImproperlyConfigured("INFORMES_ESTADISTICAS_URL: https:// (el listener interno de estadísticas, con mTLS)")
+# ── RabbitMQ (módulo 122): TLS con la misma CA. Celery lo usan todos los procesos (la web encola), así que su
+# contraseña se exige aquí; las de gastos-comandos y gastos-respuestas, no (solo las tienen el relay y
+# escuchar_respuestas_maquetador, y sus conexiones no se montan sin ellas)
+RABBITMQ_CA = env("RABBITMQ_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
+CELERY_BROKER_USE_SSL = tls_de_rabbitmq(RABBITMQ_CA, RABBITMQ_HOST)
+if not RABBITMQ["celery"][1]:
+    raise ImproperlyConfigured("CELERY_RABBITMQ_CONTRASENA: la contraseña de gastos-celery (infra/secretos/)")
 # ── Kafka (módulo 121): el certificado del broker se comprueba con la misma CA ──
 # Las credenciales no se exigen aquí: solo las tienen el relay y kafka-admin, y sus clientes no arrancan sin ellas
 KAFKA_CA = env("KAFKA_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
```

Y como ahora `prod.py` exige esa contraseña al cargar, los ajustes del *build* de la imagen (los de `collectstatic`, módulo 64, que heredan de `prod.py` sin secretos reales) le dan un valor de relleno, como a los demás. Sin él, la imagen del *backend* no se construye: `collectstatic` falla con este `ImproperlyConfigured`.

```diff
diff --git a/backend/config/settings/build.py b/backend/config/settings/build.py
--- a/backend/config/settings/build.py
+++ b/backend/config/settings/build.py
@@ -3,7 +3,8 @@
 import os
 
 for variable in ("DJANGO_SECRET_KEY", "IA_API_KEY", "S3_BUCKET",
-                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "OIDC_RSA_PRIVATE_KEY", "MFA_CLAVES"):  # fmt: skip
+                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "OIDC_RSA_PRIVATE_KEY", "MFA_CLAVES",
+                 "CELERY_RABBITMQ_CONTRASENA"):  # fmt: skip
     os.environ.setdefault(variable, "solo-para-el-build")
 for variable in ("DJANGO_CSRF_TRUSTED_ORIGINS", "FRONTEND_URL", "OAUTH_ISSUER"):
     os.environ.setdefault(variable, "https://build.invalid")
```

La imagen no se construye en el CI sino en staging, así que un olvido así se vería tarde. Un paso del *job* `backend` hace lo mismo que el `Dockerfile` (`collectstatic` con los ajustes del *build*), sin construir la imagen: con `env -i`, para que las variables del *job*, que sí traen la contraseña, no tapen la que falte en `build.py`:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -133,6 +133,10 @@ jobs:
           export MFA_CLAVES
           uv run python manage.py check --deploy --fail-level WARNING
 
+      - name: collectstatic con los ajustes del build de la imagen (lo que hace el Dockerfile, sin construirla)
+        # env -i: como en el build, solo lo que build.py rellena; las variables del job taparían una que faltara
+        run: env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings.build uv run --no-sync python manage.py collectstatic --noinput --dry-run
+
       - name: Auditoría de dependencias
         # Las del PROYECTO, las de uv.lock: sin -r, pip-audit audita el entorno donde corre, que con uvx es el suyo
         # propio (pip-audit y sus dependencias) y saldría limpio aunque Django tuviera un CVE
```

```diff
diff --git a/backend/core/tests/test_ajustes_de_produccion.py b/backend/core/tests/test_ajustes_de_produccion.py
--- a/backend/core/tests/test_ajustes_de_produccion.py
+++ b/backend/core/tests/test_ajustes_de_produccion.py
@@ -30,6 +30,7 @@ COMUNES = {
     "MFA_CLAVES": "x",
     "SENTRY_DSN": "",
     "S3_BUCKET": "gastos-produccion",
+    "CELERY_RABBITMQ_CONTRASENA": "x",  # módulo 122
 }
 LEER = """
 import django, json
@@ -93,11 +94,13 @@ def _arranca(**variables) -> subprocess.CompletedProcess:
 SERVICIOS = [
     {"INFORMES_MAQUETADOR": "grpc"},
     {"INFORMES_MAQUETADOR": "sombra"},
+    {"INFORMES_MAQUETADOR": "cola"},
     {"INFORMES_ESTADISTICAS_URL": "https://estadisticas-interno:8443"},
 ]
+IDS = ["grpc", "sombra", "cola", "estadisticas"]
 
 
-@pytest.mark.parametrize("variables", SERVICIOS, ids=["grpc", "sombra", "estadisticas"])
+@pytest.mark.parametrize("variables", SERVICIOS, ids=IDS)
 def test_sin_el_certificado_de_gastos_backend_no_llama_a_otros_servicios(variables, tmp_path):
     """Módulo 120: el maquetador y estadísticas, solo con mTLS. Sin los tres archivos, no arranca."""
     (tmp_path / "ca.crt").write_text("x")
@@ -107,7 +110,7 @@ def test_sin_el_certificado_de_gastos_backend_no_llama_a_otros_servicios(variabl
     assert "faltan tls.crt, tls.key" in salida.stderr
 
 
-@pytest.mark.parametrize("variables", SERVICIOS, ids=["grpc", "sombra", "estadisticas"])
+@pytest.mark.parametrize("variables", SERVICIOS, ids=IDS)
 def test_con_el_certificado_de_gastos_backend_si(variables):
     assert _arranca(GASTOS_BACKEND_TLS_DIR=str(pki.directorio() / "backend"), **variables).returncode == 0
 
@@ -124,6 +127,12 @@ def test_sin_llamar_a_otros_servicios_no_hace_falta_el_certificado():
     assert _arranca(GASTOS_BACKEND_TLS_DIR="/no/existe").returncode == 0
 
 
+def test_sin_la_contrasena_de_celery_no_arranca():
+    """Módulo 122: la web encola tareas; sin la contraseña de gastos-celery no podría (y el broker no tiene guest)."""
+    salida = _arranca(GASTOS_BACKEND_TLS_DIR="/no/existe", CELERY_RABBITMQ_CONTRASENA="")
+    assert salida.returncode != 0 and "CELERY_RABBITMQ_CONTRASENA" in salida.stderr
+
+
 REDIRIGE = """
 import django, json, sys
 django.setup()
```

Con las variables del CI (§11.2):

```text
System check identified no issues (2 silenced).
```

### 10.5 El *broker* de producción, de verdad

`compose.prod.yaml up rabbitmq` en un directorio que imita la EC2, con las definiciones de `desplegar-desde-ssm.sh` (el `aws` falso) y certificados de una CA de prueba. Desde otro contenedor de la misma red: `gastos-comandos` publica con TLS 1.3 y *confirm*; una contraseña mala, `guest` y `monitor` (que en producción no existe) no entran; los puertos en claro, el panel, Prometheus y los de Erlang no existen; las siete colas están, y `import_definitions` (el paso de `desplegar.sh`) funciona:

```text
gastos-comandos (TLS 1.3: TLSv1.3 ) publica un encargo: confirmado
gastos-comandos → AccessRefused: (0, 0): (403) ACCESS_REFUSED - Login was refused using authentication mechanism PLAIN. For
guest → AccessRefused: (0, 0): (403) ACCESS_REFUSED - Login was refused using authentication mechanism PLAIN. For
monitor → AccessRefused: (0, 0): (403) ACCESS_REFUSED - Login was refused using authentication mechanism PLAIN. For
5672 → ConnectionRefusedError
15672 → ConnectionRefusedError
15692 → ConnectionRefusedError
25672 → ConnectionRefusedError
4369 → ConnectionRefusedError
name	messages
gastos.informes.respuestas	0
maquetador.encargos.dlq	0
maquetador.encargos.espera.5m	0
maquetador.encargos	0
gastos.informes.respuestas.dlq	0
maquetador.encargos.espera.30s	0
maquetador.encargos.espera.5s	0
Successfully started definition import. This process is asynchronous and can take some time. Watch target node logs for completion.
```

🔎 `rabbitmqctl list_queues … messages` va unos segundos por detrás de lo que ya se ha publicado: para contar en un test, mejor una declaración pasiva por AMQP (`message_count`).

### 10.6 La caducidad del certificado, y la alerta de las DLQ

Como con Kafka (121): Beat mide el certificado **que sirve** el *broker*, en un *handshake* TLS contra `RABBITMQ_HOST:RABBITMQ_PUERTO` (sin abrir la sesión AMQP: ni usuario ni contraseña), comprobado con su CA. La serie es `certificado="rabbitmq"`, con la alerta de 14 días del 120:

```diff
diff --git a/backend/core/infrastructure/telemetry/caducidad_tls.py b/backend/core/infrastructure/telemetry/caducidad_tls.py
index 65307d6..944f8d8 100644
--- a/backend/core/infrastructure/telemetry/caducidad_tls.py
+++ b/backend/core/infrastructure/telemetry/caducidad_tls.py
@@ -1,4 +1,5 @@
-# core/infrastructure/telemetry/caducidad_tls.py — cuántos días le quedan al certificado de gastos-backend (módulo 120)
+# core/infrastructure/telemetry/caducidad_tls.py — cuántos días le quedan al certificado de gastos-backend (módulos 120,
+# 121 y 122)
 #
 # Un gauge observable, gastos.tls.dias_restantes (en Prometheus, gastos_tls_dias_restantes), con una serie por
 # certificado: el suyo (tipo=servicio) y cada CA de su ca.crt (tipo=ca). El mismo nombre en el maquetador y en
@@ -8,6 +9,9 @@
 # Módulo 121: y el del broker de Kafka (certificado=kafka). La JVM no exporta esta métrica, y su clave no está en los
 # contenedores de Django: se mide el certificado que SIRVE el broker, en un handshake TLS (sin SASL: no manda
 # credenciales) contra KAFKA_BOOTSTRAP_SERVERS. Así también se ve un broker que no se reinició tras una rotación.
+#
+# Módulo 122: y el de RabbitMQ (certificado=rabbitmq), igual: el que sirve en RABBITMQ_HOST:RABBITMQ_PUERTO (sin abrir
+# la sesión AMQP: ni usuario ni contraseña), comprobado con RABBITMQ_CA.
 import logging
 import socket
 import ssl
@@ -62,6 +66,11 @@ def _observar(_opciones):
         yield Observation(*dias_del_broker(settings.KAFKA_BOOTSTRAP_SERVERS, Path(settings.KAFKA_CA)))
     except (OSError, ValueError) as e:  # Kafka caído o un certificado que no vale: sin dato (avisa outbox-atascado)
         logger.warning("No se pudo medir el certificado de Kafka (%s): %s", settings.KAFKA_BOOTSTRAP_SERVERS, e)
+    rabbitmq = f"{settings.RABBITMQ_HOST}:{settings.RABBITMQ_PUERTO}"
+    try:
+        yield Observation(*dias_del_broker(rabbitmq, Path(settings.RABBITMQ_CA)))
+    except (OSError, ValueError) as e:  # RabbitMQ caído o un certificado que no vale: sin dato
+        logger.warning("No se pudo medir el certificado de RabbitMQ (%s): %s", rabbitmq, e)
 
 
 def registrar() -> None:
```

Y la alerta nueva: cualquier DLQ con mensajes. **`for: 0s`**: un mensaje en la DLQ no se va solo, y alguien tiene que mirarlo:

```diff
diff --git a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
index f018716..427b830 100644
--- a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
+++ b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
@@ -270,3 +270,31 @@ groups:
           - refId: C
             datasourceUid: __expr__
             model: { type: threshold, expression: A, conditions: [{ evaluator: { type: lt, params: [14] } }] }
+  # Módulo 122: los mensajes de RabbitMQ que nadie ha podido procesar. Los mide cada servicio en SU DLQ, por su conexión
+  # autenticada (el plugin de Prometheus del broker no está activado: va sin autenticación): el maquetador la de los
+  # encargos y escuchar_respuestas_maquetador la de las respuestas
+  - orgId: 1
+    name: gastos-mensajeria
+    folder: Gastos
+    interval: 1m
+    rules:
+      - uid: rabbitmq-dlq
+        title: Hay mensajes en una DLQ de RabbitMQ
+        condition: C
+        for: 0s # un mensaje en la DLQ no se va solo: alguien tiene que mirarlo
+        annotations:
+          summary: "{{ $values.A }} mensaje(s) en {{ $labels.cola }}"
+          description: "Runbook, «RabbitMQ: usuarios, colas y DLQ». El motivo, en el log del consumidor (… a la DLQ: …); el informe, FALLIDO o en el barrido"
+        labels: { severidad: aviso }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 300, to: 0 }
+            datasourceUid: prometheus
+            model:
+              expr: max by (cola) (gastos_mensajeria_mensajes{cola=~".*\\.dlq"})
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
```

## 11. Desarrollo y CI: el mismo *broker*

### 11.1 El Dev Container y el README

Al crear el Dev Container, después de la CA (120) y de las contraseñas de Kafka (121), las de RabbitMQ y sus definiciones (las que hay no cambian). Y `rabbitmq` sale de los `runServices`, con el porqué en el comentario: lo arrancas tú desde el Mac, en el orden de §2.4. Los cambios de `devcontainer.json` y de `.devcontainer/compose.yaml` valen tras **Dev Containers: Rebuild Container**:

```diff
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -3,7 +3,10 @@
   "name": "Gastos",
   "dockerComposeFile": ["../compose.yaml", "compose.yaml"],
   "service": "dev",
-  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "oidc", "dev"],
+  // Sin rabbitmq (módulo 122): monta sus definiciones y su certificado, que crea el postCreateCommand, y Compose arranca
+  // los runServices ANTES (sin ellos no arranca, y Docker deja una carpeta donde iba definitions.json). Lo arrancas tú,
+  // como Kafka, en la terminal del Mac: docker compose up -d rabbitmq
+  "runServices": ["db", "redis", "s3", "mailpit", "oidc", "dev"],
   "workspaceFolder": "/workspace",
   "shutdownAction": "stopCompose",
   "remoteUser": "dev",
@@ -11,8 +14,9 @@
   // frontend, las que ya existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los
   // volúmenes nacen de root: primero, que sean de dev. Módulo 120: la CA de desarrollo (si no existe) y certificados
   // nuevos para cada servicio, en infra/local/ca/ (fuera del repositorio; las claves nunca se suben). Módulo 121: las
-  // contraseñas de Kafka de desarrollo (las que falten; las que hay no cambian), en infra/local/kafka/
-  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi && if [ -f infra/ca/crear.py ]; then uv run infra/ca/crear.py desarrollo; fi && if [ -f infra/kafka/aprovisionar.py ]; then uv run infra/kafka/aprovisionar.py desarrollo; fi",
+  // contraseñas de Kafka de desarrollo (las que falten; las que hay no cambian), en infra/local/kafka/. Módulo 122: las de
+  // RabbitMQ y sus definiciones (las que faltan; las que hay no cambian), en infra/local/rabbitmq/
+  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi && if [ -f infra/ca/crear.py ]; then uv run infra/ca/crear.py desarrollo; fi && if [ -f infra/kafka/aprovisionar.py ]; then uv run infra/kafka/aprovisionar.py desarrollo; fi && if [ -f infra/rabbitmq/definiciones.py ]; then uv run infra/rabbitmq/definiciones.py desarrollo; fi",
   "customizations": {
     "vscode": {
       "extensions": [
```

````diff
diff --git a/README.md b/README.md
index 845362f..672b8b4 100644
--- a/README.md
+++ b/README.md
@@ -175,6 +175,17 @@ uv run python -m estadisticas.consumidor    # en otra terminal
 uv run uvicorn estadisticas.api:app --host 0.0.0.0 --port 8100 --reload
 ```
 
+**122 · Comandos por RabbitMQ.** RabbitMQ arranca con `compose.yaml` y solo habla TLS (5671): las definiciones con un
+usuario por servicio y la CA las crea el `postCreateCommand` (`infra/local/rabbitmq/`, `infra/local/ca/`). Con
+`INFORMES_MAQUETADOR=cola`, el informe se encarga al maquetador por la cola (docs/arquitectura.md, §13):
+
+```bash
+cd backend && uv run python manage.py publicar_eventos               # el relay: eventos a Kafka y encargos a RabbitMQ
+cd backend && uv run python manage.py escuchar_respuestas_maquetador # las respuestas del maquetador
+cd maquetador && uv run python -m maquetador.cola                    # los encargos (sube los PDF al S3 de desarrollo)
+# Panel: https://localhost:15671 con el usuario monitor (solo lectura; su contraseña en infra/local/rabbitmq/contrasenas.env)
+```
+
 **86 · Despliegue profesional.** El *frontend* en Vercel (una preview por *pull request*) y la API en AWS (eu-west-1): una EC2 que existe solo mientras practicas, con dos entornos (staging y producción) detrás de un único Caddy, Aurora PostgreSQL con IAM, la infraestructura en Terraform y los secretos en SOPS (fuente) y SSM (donde se leen):
 
 ```
````

### 11.2 El CI: el *broker* de `compose.yaml` y `RABBITMQ_EXIGIR=1`

El *job* del *backend* y el del maquetador generan las definiciones de desarrollo y levantan **el `rabbitmq` de `compose.yaml`** (`--wait`: hasta que su *healthcheck* dice que está sano). El mismo *broker*, con la misma seguridad, que en tu equipo y en producción. Y los dos comprueban que sus *pacts* están al día:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 1754b41..87b8271 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -82,11 +82,17 @@ jobs:
           docker compose -f compose.eventos.yaml up -d --wait kafka
           uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
 
-      - name: Tests (con KAFKA_EXIGIR=1, los de Kafka y los de ataque no se pueden saltar)
-        env: { KAFKA_EXIGIR: "1" }
+      - name: RabbitMQ con TLS y un usuario por servicio (módulo 122) — sus definiciones de desarrollo y el broker de compose.yaml
+        working-directory: .
+        run: |
+          uv run infra/rabbitmq/definiciones.py desarrollo
+          docker compose -f compose.yaml up -d --wait rabbitmq
+
+      - name: Tests (con KAFKA_EXIGIR=1 y RABBITMQ_EXIGIR=1, los de los brokers y los de ataque no se pueden saltar)
+        env: { KAFKA_EXIGIR: "1", RABBITMQ_EXIGIR: "1" }
         run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85
 
-      - name: Contrato de Pact con estadísticas al día (módulo 119; lo escribe el test del consumidor)
+      - name: "Contratos de Pact al día (119: estadísticas; 122: los mensajes del maquetador; los escriben los consumidores)"
         run: git diff --exit-code -- ../contratos/pacts
 
       - name: El contrato, como artefacto (lo verifica el job de estadísticas, y se puede descargar)
@@ -119,6 +125,7 @@ jobs:
           SENTRY_DSN: ""
           OAUTH_ISSUER: https://gastos.example.com/api/oauth # módulo 90
           OIDC_RSA_PRIVATE_KEY: ci # el check no la lee: solo tiene que existir
+          CELERY_RABBITMQ_CONTRASENA: ci # módulo 122: sin ella, prod.py no arranca
         # MFA_CLAVES: una clave de Fernet de verdad, generada aquí y tirada al acabar (el check la valida)
         run: |
           MFA_CLAVES="$(uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
@@ -223,8 +230,17 @@ jobs:
         run: |
           sh ../contratos/generar.sh maquetador
           git diff --exit-code -- maquetador/infrastructure/grpc/generado
-      - name: Tests (dominio, use case, PDF y el servidor gRPC de verdad en un puerto libre)
+      - name: RabbitMQ con TLS (módulo 122) — la CA, las definiciones de desarrollo y el broker de compose.yaml
+        working-directory: .
+        run: |
+          uv run infra/ca/crear.py desarrollo
+          uv run infra/rabbitmq/definiciones.py desarrollo
+          docker compose -f compose.yaml up -d --wait rabbitmq
+      - name: Tests (dominio, use case, PDF, el servidor gRPC de verdad y la cola contra RabbitMQ de verdad)
+        env: { RABBITMQ_EXIGIR: "1" }
         run: uv run pytest
+      - name: Contrato de Pact de los encargos al día (módulo 122; lo escribe el maquetador, que los consume)
+        run: git diff --exit-code -- ../contratos/pacts
 
   contratos: # módulo 118: los .proto, con buf (su imagen de Docker: nada que instalar)
     runs-on: ubuntu-latest
```

**`RABBITMQ_EXIGIR=1`**, como `KAFKA_EXIGIR=1` en el 121: sin *broker*, los tests de RabbitMQ se saltan en tu equipo, pero **en el CI fallan**.

### 11.3 La arquitectura, documentada

La sección nueva de `docs/arquitectura.md`, con el flujo y la comparación del §0 con el 202 + `Location`:

````diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
index a083ff2..42193e2 100644
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -443,3 +443,54 @@ Contratos de import-linter (`estadisticas/pyproject.toml`, *steps* del *job* `es
 
 El CI ejecuta `tests/domain`, `tests/application` y `tests/fakes` sin PostgreSQL ni Kafka (con `DATABASE_URL` y
 `KAFKA_BOOTSTRAP_SERVERS` apuntando a puertos cerrados) y después `tests/infrastructure` con los dos.
+
+## 13. Comandos entre servicios: el informe por la cola del maquetador (módulo 122)
+
+El maquetador tiene dos puertas sobre el mismo caso de uso: gRPC (síncrona, con una persona esperando: la vista
+previa) y una cola de RabbitMQ (el informe del día 1 y el que se pide, con `INFORMES_MAQUETADOR=cola`).
+
+```
+Django: EncargarInformeUseCase ──(misma transacción)──► informe PENDIENTE + encargo en el outbox (destino rabbitmq)
+relay (publicar_eventos, gastos-comandos) ──confirm──► maquetador.encargos ──► informe ENCARGADO (signal)
+maquetador (python -m maquetador.cola) ──maquetar── PUT a la URL prefirmada (S3 de Django) ──confirm──► reply_to ─► ack
+Django: escuchar_respuestas_maquetador (gastos-respuestas) ──► RecibirMaquetacionUseCase ──► LISTO | FALLIDO
+Beat (barrer_encargos, cada 5 min) ──► sin respuesta tras el timeout: reenviar (mismo trabajo) o FALLIDO + compensación
+```
+
+- **Un port síncrono no se vuelve asíncrono cambiando el adapter.** `IMaquetador` (datos → PDF) sirve para local y
+  gRPC. Por la cola, el use case se parte en dos (`EncargarInformeUseCase` y `RecibirMaquetacionUseCase`) y el estado
+  vive entre medias en el informe: `PENDIENTE → ENCARGADO → LISTO | FALLIDO` (`informes/domain/bo/informe.py`, el
+  *process manager*). El port de salida es `IEncargosDeMaquetacion`, que escribe en el outbox.
+- **Outbox en Django, no en el maquetador.** Django tiene que guardar PENDIENTE y publicar el encargo a la vez (si solo
+  pasa una de las dos, el informe se queda colgado o el maquetador trabaja para nadie): el outbox de `eventos`, con un
+  destino por mensaje y un `IBroker` por destino (`BrokerKafka`, `BrokerRabbitMQ`) en el mismo relay. El maquetador no
+  guarda nada propio: repetir un encargo vuelve a subir a la misma clave y vuelve a contestar.
+- **Al menos una vez, con idempotencia en los dos lados.** El maquetador contesta y después hace el ack; Django se queda
+  con la primera respuesta del trabajo en curso (el *inbox* es la máquina de estados) y descarta las demás.
+- **Claim check.** El PDF no viaja por la cola: va a una URL de subida prefirmada del bucket de Django (una *valet key*
+  para una clave fija por trabajo) y la respuesta lleva la clave, el tamaño y el SHA-256, que Django comprueba.
+- **Mensajes con contrato, no tareas de Celery.** Los cuerpos son el JSON canónico de los mensajes de
+  `contratos/gastos/maquetador/v1/maquetador.proto`; el canal, en `contratos/asyncapi/maquetador.yaml`; los contratos de
+  cada lado, con Pact de mensajes (`contratos/pacts/`). Celery sigue dentro de Django, en su vhost (`/`).
+- **Confiar en el broker autenticado.** Un usuario por proceso con permisos mínimos (`infra/rabbitmq/definitions.json`),
+  TLS y `user_id` validado por RabbitMQ: cada consumidor sabe quién publicó sin firmar los mensajes.
+
+### Comparación: *asynchronous request-reply* por HTTP frente a un comando por cola
+
+Gastos usa las dos formas del mismo patrón. Por HTTP, con el navegador: `POST /api/v1/hogares/{id}/informes/` responde
+`202 Accepted` con `Location` (dónde estará el informe) y `Retry-After`; el cliente sondea esa URL o, como Angular,
+espera el aviso por WebSocket (`InformeViewSet.create`). Por cola, entre Django y el maquetador:
+
+| | 202 + `Location` + sondeo (o *callback*) | Comando por cola con `reply_to` + `correlation_id` |
+|---|---|---|
+| Quién espera | El cliente pregunta (sondeo) o expone un *endpoint* para el aviso (*callback*, con su autenticación y su lista de URL permitidas) | Nadie pregunta: la respuesta llega a una cola duradera de quien encargó |
+| Si el servidor está caído | El `POST` falla: el cliente reintenta (con `Idempotency-Key`) | El encargo espera en la cola (y antes, en el outbox): el que encarga no se entera |
+| Picos (el día 1) | El servidor acepta todo lo que llega o devuelve 429/503 | La cola absorbe la ráfaga; `prefetch` decide cuánto se trabaja a la vez (*competing consumers*) |
+| Estado del trabajo | El servidor lo guarda (una base de datos para el `GET` del sondeo) | Lo guarda quien encarga (aquí, el informe): el maquetador no necesita base de datos |
+| Reintentos y venenosos | Del cliente; el servidor decide qué es 4xx y qué 5xx | Del broker: TTL + DLX con esperas, `delivery-limit` y DLQ con alerta |
+| Identidad | Token por petición (OAuth, el 119) | Usuario del broker por servicio y `user_id` validado |
+| Cuándo | Clientes que no comparten broker (el navegador, otra empresa, un tercero) | Servicios propios con un broker común y trabajo en lotes |
+
+Lo que comparten: un identificador del trabajo que sobrevive a los reintentos (`trabajo_id`, como un
+`Idempotency-Key`), al menos una vez con idempotencia, y que el resultado grande no va en la respuesta (en el 202, el
+`Location`; en la cola, la clave del PDF).
````
## 12. Los tests, contra un *broker* de verdad

Los tests de RabbitMQ van contra el *broker* de desarrollo (en el CI, el mismo), con los usuarios del catálogo y sus contraseñas de desarrollo. El *broker* no tiene un administrador por AMQP, así que los *vhosts* de los tests se crean y se borran con `rabbitmqctl` **dentro** del contenedor, como se opera en producción. **Cada test tiene su *vhost*** con la topología y los permisos de `/servicios`: puede llenar y vaciar colas sin pisar a otro test, ni al maquetador que tengas arrancado.

### 12.1 Las ayudas

Compartidas por los dos proyectos (como `crear.py`), solo con la biblioteca estándar:

```python
"""infra/rabbitmq/pruebas.py — un vhost de usar y tirar con la topología de verdad, para los tests (módulo 122)

Lo importan los tests de Django y los del maquetador (como infra/ca/crear.py). Contra el broker de desarrollo
(compose.yaml; en el CI, el mismo): cada test tiene su vhost con las MISMAS colas, exchanges, políticas y permisos que
/servicios (definiciones.con_vhost), y los usuarios del catálogo con sus contraseñas de desarrollo. Nadie más usa ese
vhost, así que un test puede llenar y vaciar colas sin pisar a otro (ni al maquetador que tengas arrancado).

El broker no tiene un usuario administrador: los vhosts se crean y se borran con rabbitmqctl dentro del contenedor
(docker compose exec), como en producción se opera. Solo la biblioteca estándar.
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import time
import uuid
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
CA = RAIZ / "infra" / "local" / "ca" / "ca" / "ca.crt"
HOST, PUERTO = os.environ.get("RABBITMQ_HOST", "localhost"), int(os.environ.get("RABBITMQ_PUERTO", "5671"))
PANEL_PUERTO = int(os.environ.get("RABBITMQ_PANEL_PUERTO", "15671"))  # el panel de desarrollo, también con TLS


def _definiciones():
    import importlib.util

    spec = importlib.util.spec_from_file_location("definiciones_rabbitmq", AQUI / "definiciones.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


definiciones = _definiciones()


def exigido() -> bool:
    """RABBITMQ_EXIGIR=1 (el CI): un test de RabbitMQ que se salta es un fallo."""
    return os.environ.get("RABBITMQ_EXIGIR", "") == "1"


def disponible() -> str | None:
    """None si hay broker con TLS en HOST:PUERTO, la CA de desarrollo y sus contraseñas; si no, por qué no."""
    if not CA.is_file() or not (definiciones.DESARROLLO / "contrasenas.env").is_file():
        return "sin la CA o las contraseñas de desarrollo (crear.py y definiciones.py desarrollo)"
    try:
        contexto = ssl.create_default_context(cafile=str(CA))
        with socket.create_connection((HOST, PUERTO), timeout=2) as s, contexto.wrap_socket(s, server_hostname=HOST):
            return None
    except OSError as e:
        return f"sin RabbitMQ con TLS en {HOST}:{PUERTO} (compose.yaml): {e}"


def contrasenas() -> dict[str, str]:
    return definiciones.leer_env(definiciones.DESARROLLO / "contrasenas.env")


def rabbitmqctl(*argumentos: str, entrada: str | None = None, timeout: float = 60) -> str:
    orden = ["docker", "compose", "-f", str(RAIZ / "compose.yaml"), "exec", "-T", "rabbitmq", "rabbitmqctl", *argumentos]
    resultado = subprocess.run(orden, input=entrada, capture_output=True, text=True, timeout=timeout, check=False)
    if resultado.returncode != 0:
        raise RuntimeError(f"rabbitmqctl {' '.join(argumentos)}: {resultado.stderr.strip() or resultado.stdout.strip()}")
    return resultado.stdout


def crear_vhost(prefijo: str = "/pruebas") -> str:
    """Un vhost nuevo con la topología y los permisos de /servicios. Espera a que la importación (asíncrona) termine."""
    vhost = f"{prefijo}-{uuid.uuid4().hex[:10]}"
    defs = definiciones.con_vhost(definiciones.topologia(), vhost)
    rabbitmqctl("import_definitions", entrada=json.dumps(defs))
    colas = {q["name"] for q in defs["queues"]}
    for _ in range(100):
        salida = rabbitmqctl("-q", "list_queues", "-p", vhost, "name", "--no-table-headers", timeout=30)
        if colas <= {linea.strip() for linea in salida.splitlines()}:
            return vhost
        time.sleep(0.2)
    raise RuntimeError(f"{vhost}: la topología no ha aparecido")


def borrar_vhost(vhost: str) -> None:
    rabbitmqctl("-q", "delete_vhost", vhost)
```

🔎 `import_definitions` lee las definiciones de la entrada estándar, y es **asíncrono**: vuelve antes de que existan las colas. `crear_vhost` espera a verlas. Y con `-q`, `rabbitmqctl import_definitions` leyendo de la entrada estándar se queda colgado; sin `-q`, no.

Las de Django: el módulo de arriba cargado por su ruta, la conexión de verdad (`conexion.py`) como un usuario, y el *skip* (o el fallo, con `RABBITMQ_EXIGIR=1`):

```python
# backend/eventos/tests/infrastructure/rabbitmq/broker.py
"""RabbitMQ de verdad para los tests de Django (módulo 122): el de desarrollo (compose.yaml; en el CI, el mismo), con un
vhost de usar y tirar por test (infra/rabbitmq/pruebas.py) y los usuarios del catálogo con sus contraseñas de
desarrollo. Sin broker, los tests se saltan; con RABBITMQ_EXIGIR=1 (el CI), fallan."""

import importlib.util
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[5]
_spec = importlib.util.spec_from_file_location("pruebas_rabbitmq", RAIZ / "infra" / "rabbitmq" / "pruebas.py")
rmq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rmq)


def exigir_broker() -> None:
    if (motivo := rmq.disponible()) is not None:
        no_disponible(motivo)


def no_disponible(motivo: str) -> None:
    """Lo que hace falta para el test no está: se salta, salvo con RABBITMQ_EXIGIR=1, que falla."""
    if rmq.exigido():
        pytest.fail(f"RABBITMQ_EXIGIR=1 y {motivo}")
    pytest.skip(motivo)


def conectar(usuario: str, vhost: str, *, contrasena: str | None = None):
    """La conexión de Django (core/infrastructure/rabbitmq/conexion.py) como `usuario`, ya abierta."""
    from core.infrastructure.rabbitmq.conexion import conexion

    c = conexion(usuario, rmq.contrasenas()[usuario] if contrasena is None else contrasena, vhost=vhost, timeout=5)
    c.connect()
    return c


def esperar(cola: str, vhost: str, *, usuario: str, segundos: float = 10):
    """El primer mensaje de `cola` (con ack), o None."""
    c = conectar(usuario, vhost)
    try:
        canal = c.channel()
        for _ in range(int(segundos * 10)):
            m = canal.basic_get(cola, no_ack=True)
            if m is not None:
                return m
            time.sleep(0.1)
        return None
    finally:
        c.release()


def contar(cola: str, vhost: str, *, usuario: str) -> int:
    c = conectar(usuario, vhost)
    try:
        return c.channel().queue_declare(cola, passive=True).message_count
    finally:
        c.release()
```

```python
# backend/eventos/tests/infrastructure/rabbitmq/conftest.py
import pytest

from eventos.tests.infrastructure.rabbitmq import broker


@pytest.fixture
def vhost():
    broker.exigir_broker()
    v = broker.rmq.crear_vhost("/pruebas-django")
    yield v
    broker.rmq.borrar_vhost(v)
```

### 12.2 Los ataques

```python
# backend/eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py
"""Lo que el broker no deja hacer (módulo 122), contra RabbitMQ de verdad: cada usuario solo lo suyo, nadie en claro,
nadie con otra CA y nadie firmando como otro (user_id). Los mismos usuarios, contraseñas y permisos que en desarrollo
(infra/rabbitmq/definitions.json), en un vhost de usar y tirar con la topología de /servicios."""

import json
import socket
import ssl
import urllib.error
import urllib.request

import amqp
import pytest
from django.core.exceptions import ImproperlyConfigured
from kombu import Connection

from core.infrastructure.rabbitmq.conexion import conexion, opciones_tls
from eventos.tests.infrastructure.rabbitmq.broker import conectar, esperar, exigir_broker, no_disponible, rmq


def publicar(usuario, vhost, exchange, *, routing_key="", user_id=None):
    c = conectar(usuario, vhost)
    try:
        canal = c.channel()
        canal.confirm_select()
        canal.basic_publish_confirm(
            amqp.Message(b"{}", user_id=user_id or usuario), exchange=exchange, routing_key=routing_key, mandatory=True
        )
    finally:
        c.release()


def test_sin_credenciales_no_hay_conexion():
    with pytest.raises(ImproperlyConfigured, match="RABBITMQ_COMANDOS_USUARIO"):
        conexion("gastos-comandos", "", variables="RABBITMQ_COMANDOS_USUARIO y RABBITMQ_COMANDOS_CONTRASENA")


def test_con_una_contrasena_mala_no_entra(vhost):
    with pytest.raises(amqp.exceptions.AccessRefused, match="ACCESS_REFUSED"):
        conectar("gastos-comandos", vhost, contrasena="la-que-no-es")


def test_guest_no_existe(vhost):
    with pytest.raises(amqp.exceptions.AccessRefused):
        conectar("gastos-comandos", vhost, contrasena="guest").release()
    c = Connection(f"amqps://guest:guest@{rmq.HOST}:{rmq.PUERTO}//", ssl=opciones_tls(rmq.CA, rmq.HOST))
    with pytest.raises(amqp.exceptions.AccessRefused):
        c.connect()


def test_en_claro_no_hay_puerto():
    exigir_broker()  # sin broker, el 5672 cerrado no demostraría nada
    with pytest.raises(OSError):
        socket.create_connection((rmq.HOST, 5672), timeout=2).close()


def test_con_otra_ca_no_hay_handshake(vhost, tmp_path):
    from core.tests import pki

    ca = pki.script()
    otra = ca.crear_ca("Otra CA")
    (tmp_path / "otra.crt").write_bytes(ca.pem_certificado(otra.certificado))
    c = Connection(
        f"amqps://gastos-comandos:x@{rmq.HOST}:{rmq.PUERTO}/", ssl=opciones_tls(tmp_path / "otra.crt", rmq.HOST)
    )
    with pytest.raises(ssl.SSLCertVerificationError, match="certificate verify failed"):
        c.connect()


def test_el_relay_publica_encargos_y_nada_mas(vhost):
    publicar("gastos-comandos", vhost, "maquetador.encargos", routing_key="maquetador.encargos")
    with pytest.raises(amqp.exceptions.AccessRefused, match="write access to exchange 'gastos.informes.respuestas'"):
        publicar("gastos-comandos", vhost, "gastos.informes.respuestas", routing_key="gastos.informes.respuestas")
    with pytest.raises(amqp.exceptions.AccessRefused, match="read access to queue 'maquetador.encargos'"):
        esperar("maquetador.encargos", vhost, usuario="gastos-comandos", segundos=0.1)


def test_quien_escucha_las_respuestas_no_puede_encargar(vhost):
    with pytest.raises(amqp.exceptions.AccessRefused, match="write access to exchange 'maquetador.encargos'"):
        publicar("gastos-respuestas", vhost, "maquetador.encargos", routing_key="maquetador.encargos")
    with pytest.raises(amqp.exceptions.AccessRefused, match="read access to queue 'maquetador.encargos'"):
        esperar("maquetador.encargos", vhost, usuario="gastos-respuestas", segundos=0.1)


def test_el_maquetador_no_puede_escribir_en_la_cola_de_django_que_no_es_la_suya(vhost):
    """Puede contestar (gastos.informes.respuestas), pero no encargar ni tocar el vhost de Celery."""
    with pytest.raises(amqp.exceptions.AccessRefused, match="write access to exchange 'maquetador.encargos'"):
        publicar("maquetador", vhost, "maquetador.encargos", routing_key="maquetador.encargos")
    with pytest.raises(amqp.exceptions.NotAllowed, match="access to vhost '/' refused for user 'maquetador'"):
        conectar("maquetador", "/")


def test_nadie_firma_como_otro(vhost):
    """El user_id lo comprueba RabbitMQ: el relay no puede mandar un encargo «del maquetador» (ni al revés)."""
    with pytest.raises(amqp.exceptions.PreconditionFailed, match="user_id property set to 'maquetador'"):
        publicar(
            "gastos-comandos", vhost, "maquetador.encargos", routing_key="maquetador.encargos", user_id="maquetador"
        )
    with pytest.raises(amqp.exceptions.PreconditionFailed, match="but authenticated user was 'maquetador'"):
        publicar(
            "maquetador",
            vhost,
            "gastos.informes.respuestas",
            routing_key="gastos.informes.respuestas",
            user_id="gastos-comandos",
        )


def test_celery_no_lee_los_comandos(vhost):
    with pytest.raises(amqp.exceptions.NotAllowed, match="refused for user 'gastos-celery'"):
        conectar("gastos-celery", vhost)


def test_celery_en_su_vhost_con_tls(settings):
    """El broker de Celery de verdad: CELERY_BROKER_URL y CELERY_BROKER_USE_SSL de base.py, con su usuario."""
    exigir_broker()
    from config.settings.base import broker_de_celery

    c = Connection(
        broker_de_celery("gastos-celery", rmq.contrasenas()["gastos-celery"]), ssl=opciones_tls(rmq.CA, rmq.HOST)
    )
    c.connect()
    try:
        assert c.connected and c.virtual_host == "/"
        with pytest.raises(amqp.exceptions.AccessRefused, match="configure access to queue 'gastos.informes"):
            c.channel().queue_declare("gastos.informes.respuestas", durable=True)  # en "/" solo lo de Celery
    finally:
        c.release()


def test_nadie_declara_ni_borra_la_topologia(vhost):
    for usuario in ("gastos-comandos", "gastos-respuestas", "maquetador"):
        c = conectar(usuario, vhost)
        try:
            with pytest.raises(amqp.exceptions.AccessRefused, match="configure access"):
                c.channel().queue_delete("maquetador.encargos")
        finally:
            c.release()


def test_el_monitor_del_panel_ve_pero_no_lee_ni_publica(vhost):
    with pytest.raises(amqp.exceptions.AccessRefused, match="read access"):
        esperar("maquetador.encargos", vhost, usuario="monitor", segundos=0.1)
    contrasena = rmq.contrasenas()["monitor"]
    contexto = ssl.create_default_context(cafile=str(rmq.CA))

    def pedir(ruta, cuerpo=None):
        peticion = urllib.request.Request(
            f"https://{rmq.HOST}:{rmq.PANEL_PUERTO}/api/{ruta}", data=cuerpo, method="POST" if cuerpo else "GET"
        )
        peticion.add_header(
            "Authorization", "Basic " + __import__("base64").b64encode(f"monitor:{contrasena}".encode()).decode()
        )
        peticion.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(peticion, context=contexto, timeout=5) as r:
            return json.load(r)

    try:
        colas = {q["name"] for q in pedir(f"queues/{urllib.request.quote(vhost, safe='')}")}
    except urllib.error.URLError as e:
        no_disponible(f"sin el panel de desarrollo en :{rmq.PANEL_PUERTO} ({e})")
    assert "maquetador.encargos" in colas  # lo ve…
    cuerpo = json.dumps({"count": 1, "ackmode": "ack_requeue_true", "encoding": "auto"}).encode()
    with pytest.raises(urllib.error.HTTPError) as e:  # …pero no lee mensajes
        pedir(f"queues/{urllib.request.quote(vhost, safe='')}/maquetador.encargos/get", cuerpo)
    assert e.value.code == 401


def test_los_dias_que_le_quedan_al_certificado_que_sirve_rabbitmq(settings):
    """La métrica de Beat (gastos.tls.dias_restantes{certificado="rabbitmq"}): el certificado que SIRVE el broker."""
    exigir_broker()
    from core.infrastructure.telemetry.caducidad_tls import dias_del_broker

    dias, atributos = dias_del_broker(f"{rmq.HOST}:{rmq.PUERTO}", rmq.CA)
    assert atributos == {"certificado": "rabbitmq", "tipo": "servicio"} and 0 < dias <= 90
```

| Ataque | Lo que pasa | ¿Lo consigue? |
|---|---|---|
| Un proceso sin credenciales | `ImproperlyConfigured`: ni se conecta | No |
| Una contraseña mala; `guest/guest` | `ACCESS_REFUSED` al autenticar | No |
| AMQP en claro, en el 5672 | No hay nada escuchando | No |
| Un *broker* con un certificado de otra CA | `certificate verify failed`: el cliente no manda nada | No |
| El *relay* publica en las respuestas o lee los encargos | `ACCESS_REFUSED` (*write*/*read access*) | No |
| Quien escucha las respuestas encarga, o lee los encargos | `ACCESS_REFUSED` | No |
| El maquetador encarga, o entra en el *vhost* de Celery | `ACCESS_REFUSED` / `NOT_ALLOWED` | No |
| El *relay* publica con `user_id=maquetador`; el maquetador, con `user_id=gastos-comandos` | `406 PRECONDITION_FAILED` | No |
| Celery entra en `/servicios`, o declara en `/` una cola que no es suya | `NOT_ALLOWED` / `ACCESS_REFUSED` (*configure*) | No |
| Cualquier servicio borra una cola | `ACCESS_REFUSED` (*configure*) | No |
| `monitor` lee mensajes (AMQP y panel) | `ACCESS_REFUSED` / HTTP 401 | No |
| El *relay* publica un encargo | Confirmado | **Sí** |
| `monitor` ve las colas en el panel | Las lista | **Sí** |

Y lo que se mide: el certificado que sirve el *broker* (90 días como mucho, `certificado="rabbitmq"`).

### 12.3 La topología y el *script*, sin *broker*

Que cada cola de trabajo tiene su DLQ y su `delivery-limit`, que no hay `guest` ni *hashes* en el repositorio, que nadie configura y cada uno solo puede lo suyo (incluido que nadie de `/servicios` tiene `amq.default`), el formato del *hash* byte a byte, que `generar` solo crea los usuarios con contraseña, que las contraseñas de desarrollo no cambian ni se ven, que la carpeta vacía que deja Docker se quita, y la copia de la topología a otro *vhost*:

```python
# backend/eventos/tests/infrastructure/rabbitmq/test_definiciones.py
"""La topología y los permisos como código (módulo 122), sin broker: infra/rabbitmq/definitions.json y el script que le
pone las contraseñas."""

import base64
import hashlib
import json
import re
import stat

from eventos.tests.infrastructure.rabbitmq.broker import rmq

d = rmq.definiciones
DEFS = d.topologia()
PERMISOS = {(p["user"], p["vhost"]): p for p in DEFS["permissions"]}


def test_cada_cola_de_trabajo_tiene_su_dlq_y_su_limite_de_entregas():
    politicas = {p["pattern"]: p["definition"] for p in DEFS["policies"]}
    for cola in ("maquetador.encargos", "gastos.informes.respuestas"):
        definicion = politicas[f"^{re.escape(cola)}$"]
        assert definicion["dead-letter-exchange"] == f"{cola}.dlx" and definicion["delivery-limit"] == 5


def test_sin_guest_y_un_usuario_por_proceso():
    assert {u["name"] for u in DEFS["users"]} == {
        "gastos-celery", "gastos-comandos", "gastos-respuestas", "maquetador", "monitor"
    }  # fmt: skip
    assert all(u["password_hash"] == "" for u in DEFS["users"])  # en el repositorio, ni hashes


def test_ningun_servicio_configura_y_cada_uno_solo_lo_suyo():
    def puede(usuario, permiso, nombre, vhost="/servicios"):
        p = PERMISOS.get((usuario, vhost))
        return p is not None and re.search(p[permiso], nombre) is not None

    for usuario in ("gastos-comandos", "gastos-respuestas", "maquetador"):
        assert PERMISOS[(usuario, "/servicios")]["configure"] == "^$"
        assert (usuario, "/") not in PERMISOS  # el vhost de Celery, no
    assert puede("gastos-comandos", "write", "maquetador.encargos")
    assert not puede("gastos-comandos", "read", "maquetador.encargos")
    assert puede("maquetador", "read", "maquetador.encargos") and not puede(
        "maquetador", "write", "maquetador.encargos"
    )
    assert puede("maquetador", "write", "gastos.informes.respuestas")
    assert not puede("maquetador", "write", "amq.default")  # con el exchange por defecto llegaría a cualquier cola
    assert puede("gastos-respuestas", "read", "gastos.informes.respuestas")
    assert not puede("gastos-respuestas", "write", "maquetador.encargos")
    assert ("gastos-celery", "/servicios") not in PERMISOS
    assert puede("gastos-celery", "write", "amq.default", "/") and puede("gastos-celery", "read", "default", "/")
    assert not puede("gastos-celery", "read", "maquetador.encargos", "/")
    assert all(PERMISOS[("monitor", v)] == {**PERMISOS[("monitor", v)], "configure": "^$", "write": "^$", "read": "^$"}
               for v in ("/", "/servicios"))  # fmt: skip


def test_el_hash_es_el_de_rabbitmq():
    h = base64.b64decode(d.hash_de("secreto", sal=b"\x01\x02\x03\x04"))
    assert h[:4] == b"\x01\x02\x03\x04" and h[4:] == hashlib.sha256(b"\x01\x02\x03\x04secreto").digest()
    assert d.hash_de("secreto") != d.hash_de("secreto")  # otra sal cada vez


def test_generar_solo_crea_los_usuarios_con_contrasena(tmp_path):
    salida = tmp_path / "rabbitmq" / "definitions.json"
    presentes = d.generar(salida, {d.variable("maquetador"): "m", d.variable("gastos-celery"): "c"})
    resultado = json.loads(salida.read_text())
    assert presentes == ["gastos-celery", "maquetador"]
    assert {p["user"] for p in resultado["permissions"]} == {"gastos-celery", "maquetador"}
    assert '"m"' not in salida.read_text() and all(u["password_hash"] for u in resultado["users"])
    assert stat.S_IMODE(salida.stat().st_mode) == 0o644  # lo lee el broker (otro uid), dentro de un directorio 0700


def test_las_de_desarrollo_no_cambian_ni_se_ven(tmp_path):
    primeras = d.desarrollo(tmp_path)
    assert d.desarrollo(tmp_path) == primeras and set(primeras) == {u["name"] for u in DEFS["users"]}
    assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "relay.env").stat().st_mode) == 0o600
    assert (tmp_path / "relay.env").read_text().startswith("RABBITMQ_COMANDOS_USUARIO=gastos-comandos\n")
    assert all(c not in (tmp_path / "definitions.json").read_text() for c in primeras.values())


def test_si_docker_dejo_una_carpeta_vacia_en_su_sitio_la_quita(tmp_path):
    """Con el broker arrancado antes (el bind mount de un archivo que no existe), Docker crea definitions.json como
    carpeta vacía: no hay nada que perder, y sin esto os.replace fallaría con IsADirectoryError."""
    (tmp_path / "definitions.json").mkdir()
    d.desarrollo(tmp_path)
    assert json.loads((tmp_path / "definitions.json").read_text())["users"]


def test_con_vhost_copia_la_topologia_y_los_permisos():
    copia = d.con_vhost(DEFS, "/otro")
    assert {q["vhost"] for q in copia["queues"]} == {"/otro"} and len(copia["queues"]) == 7
    assert {p["user"] for p in copia["permissions"]} == {
        "gastos-comandos",
        "gastos-respuestas",
        "maquetador",
        "monitor",
    }
    assert "users" not in copia
```

### 12.4 Los comandos del *outbox*, por el *broker*

El `BrokerRabbitMQ` publica con *confirm* y su `user_id`; un mensaje sin cola (`mandatory`) o con el usuario que no puede no se confirma, y la conexión se recupera sola; un encargo de verdad sale por el *relay* y el informe pasa a `ENCARGADO` (la *signal*); y si RabbitMQ no lo confirma, el encargo sigue en el *outbox* y el informe, `PENDIENTE`:

```python
# backend/eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py
"""Los comandos del outbox por RabbitMQ de verdad (módulo 122): el broker los publica con confirmación y su user_id, y
el relay los marca y avisa (la signal) solo cuando el broker los tiene."""

import json
from datetime import UTC, datetime

import pytest

from conftest import HogarFactory
from core.domain.vo.mes import Mes
from eventos.domain.bo.evento_pendiente import EventoPendiente
from eventos.domain.enums.destino import Destino
from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
from eventos.domain.vo.mensaje import Mensaje
from eventos.infrastructure.messaging.broker_rabbitmq import BrokerRabbitMQ
from eventos.infrastructure.relay.publicar_lote import publicar_comandos
from eventos.models import EventoPendiente as EventoPendienteModel
from eventos.tests.infrastructure.rabbitmq.broker import conectar, contar, esperar
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.infrastructure import container as informes
from informes.models import InformeMensual

OCT = Mes(2026, 10)
ENCARGO = "gastos.maquetador.v1.MaquetarInformeEncargo"  # el type del contrato (contratos/asyncapi/maquetador.yaml)


def comando(i=1, clave="maquetador.encargos"):
    m = Mensaje(
        "maquetador.encargos", clave, ENCARGO, {"trabajoId": "t"}, Destino.RABBITMQ,
        {"message_id": f"t.{i}", "correlation_id": "t", "reply_to": "gastos.informes.respuestas", "headers": {"x-intento": i}},
    )  # fmt: skip
    return EventoPendiente(i, m, "", datetime.now(UTC))


def test_el_broker_publica_con_confirmacion_y_su_user_id(vhost):
    c = conectar("gastos-comandos", vhost)
    BrokerRabbitMQ(c, usuario="gastos-comandos").publicar([comando(1), comando(2)])
    c.release()
    primero = esperar("maquetador.encargos", vhost, usuario="maquetador")
    p = primero.properties
    assert (p["user_id"], p["type"], p["correlation_id"], p["reply_to"]) == (
        "gastos-comandos", ENCARGO, "t", "gastos.informes.respuestas"
    )  # fmt: skip
    assert p["delivery_mode"] == 2 and p["content_type"] == "application/json" and p["message_id"] == "t.1"
    assert json.loads(primero.body) == {"trabajoId": "t"}
    assert contar("maquetador.encargos", vhost, usuario="maquetador") == 1  # el segundo


def test_un_mensaje_sin_cola_no_se_confirma(vhost):
    """mandatory: el exchange no lo lleva a ninguna cola (routing key sin binding) → no se marca como publicado."""
    c = conectar("gastos-comandos", vhost)
    with pytest.raises(PublicacionNoConfirmadaException, match="NO_ROUTE|unroutable|312"):
        BrokerRabbitMQ(c, usuario="gastos-comandos").publicar([comando(1, clave="sin-cola")])
    BrokerRabbitMQ(c, usuario="gastos-comandos").publicar([comando(2)])  # la conexión se recupera sola
    c.release()


def test_con_el_usuario_que_no_es_no_se_confirma(vhost):
    c = conectar("gastos-respuestas", vhost)
    with pytest.raises(PublicacionNoConfirmadaException, match="ACCESS_REFUSED"):
        BrokerRabbitMQ(c, usuario="gastos-respuestas").publicar([comando(1)])
    c.release()


@pytest.fixture
def encargar(db, mocker):
    """El EncargarInformeUseCase del container de informes (ORM y outbox de verdad); la URL de subida, de mentira (no
    hay S3 en los tests)."""
    from informes.domain.vo.encargo_de_maquetacion import Entrega

    mocker.patch(
        "informes.infrastructure.storage.entregas_en_el_almacen.EntregasEnElAlmacen.preparar",
        return_value=Entrega("https://s3.example/informes/x.pdf", "informes/x.pdf"),
    )
    EventoPendienteModel.objects.all().delete()
    return informes.encargar_informe()


def test_el_encargo_sale_por_el_relay_y_el_informe_pasa_a_encargado(
    vhost, encargar, django_capture_on_commit_callbacks
):
    hogar = HogarFactory()
    salida = encargar.ejecutar(EncargarInformeInputDTO(hogar.pk, OCT))
    assert InformeMensual.objects.get(trabajo_id=salida.trabajo_id).estado == "pendiente"
    [fila] = EventoPendienteModel.objects.filter(destino="rabbitmq")
    assert fila.publicado is None and fila.tipo == ENCARGO

    c = conectar("gastos-comandos", vhost)
    assert publicar_comandos(c, usuario="gastos-comandos") == 1
    c.release()

    fila.refresh_from_db()
    assert fila.publicado is not None  # confirmado por el broker
    assert InformeMensual.objects.get(trabajo_id=salida.trabajo_id).estado == "encargado"  # la signal
    m = esperar("maquetador.encargos", vhost, usuario="maquetador")
    assert m.properties["correlation_id"] == salida.trabajo_id and m.properties["user_id"] == "gastos-comandos"
    cuerpo = json.loads(m.body)
    assert cuerpo["trabajoId"] == salida.trabajo_id and cuerpo["peticion"]["datos"]["hogar"] == hogar.nombre
    assert m.properties["application_headers"]["x-version-esquema"] == "1"


def test_si_rabbitmq_no_confirma_el_encargo_espera_en_el_outbox(vhost, encargar):
    salida = encargar.ejecutar(EncargarInformeInputDTO(HogarFactory().pk, OCT))
    c = conectar("gastos-respuestas", vhost)  # un usuario sin permiso de escritura: el broker no lo acepta
    with pytest.raises(PublicacionNoConfirmadaException):
        publicar_comandos(c, usuario="gastos-respuestas")
    c.release()
    assert EventoPendienteModel.objects.get(destino="rabbitmq").publicado is None
    assert InformeMensual.objects.get(trabajo_id=salida.trabajo_id).estado == "pendiente"
```

### 12.5 El informe

**Los *use cases*, con *fakes*** (como desde el 88): el *fake* del *port* de encargos y el del repositorio, con lo nuevo:

```python
# informes/tests/fakes/encargos_fake.py — IEncargosDeMaquetacion y IEntregas en memoria (módulo 122)
import hashlib
import uuid

from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
from informes.application.ports.i_entregas import IEntregas
from informes.domain.vo.encargo_de_maquetacion import Entrega, ProblemaDeEntrega


class EncargosFake(IEncargosDeMaquetacion):
    """Lo que se habría escrito en el outbox (participa en la unidad de trabajo: si se deshace, no salió)."""

    def __init__(self):
        self.enviados = []

    def encargar(self, encargo):
        self.enviados.append(encargo)


class EntregasFake(IEntregas):
    """El almacenamiento: lo que «sube» el maquetador, en `objetos` (no transaccional)."""

    def __init__(self):
        self.objetos: dict[str, bytes] = {}

    def clave(self, hogar_id, mes, trabajo_id):
        return f"informes/{hogar_id}/{mes}-{uuid.UUID(trabajo_id).hex}.pdf"

    def preparar(self, hogar_id, mes, trabajo_id, validez):
        clave = self.clave(hogar_id, mes, trabajo_id)
        return Entrega(url=f"https://s3.example/{clave}?caduca={int(validez.total_seconds())}", clave=clave)

    def subir(self, clave, pdf=b"%PDF-1.7 informe"):
        """Lo que haría el maquetador; devuelve (tamaño, sha256) para la respuesta."""
        self.objetos[clave] = pdf
        return len(pdf), hashlib.sha256(pdf).hexdigest()

    def comprobar(self, clave, tamano, sha256):
        if clave not in self.objetos:
            return ProblemaDeEntrega("no hay nada en la clave")
        pdf = self.objetos[clave]
        if not pdf.startswith(b"%PDF-"):
            return ProblemaDeEntrega("no es un PDF")
        if (len(pdf), hashlib.sha256(pdf).hexdigest()) != (tamano, sha256):
            return ProblemaDeEntrega("no cuadra", sustituida=True)
        return None
```

```diff
diff --git a/backend/informes/tests/fakes/informe_command_repository_fake.py b/backend/informes/tests/fakes/informe_command_repository_fake.py
index 6cc8fe1..9afb143 100644
--- a/backend/informes/tests/fakes/informe_command_repository_fake.py
+++ b/backend/informes/tests/fakes/informe_command_repository_fake.py
@@ -1,4 +1,4 @@
-# informes/tests/fakes/informe_command_repository_fake.py — IInformeCommandRepository en memoria (módulo 88)
+# informes/tests/fakes/informe_command_repository_fake.py — IInformeCommandRepository en memoria (módulos 88 y 122)
 from core.tests.fakes.almacen_en_memoria import AlmacenEnMemoria, copia
 from informes.domain.repositories.i_informe_command_repository import IInformeCommandRepository
 
@@ -21,7 +21,26 @@ class InformeCommandRepositoryFake(AlmacenEnMemoria, IInformeCommandRepository):
         self._asignar_id(informe)
         informe.archivo = archivo
         self._datos[informe.id] = copia(informe)
-        return anterior
+        return anterior if anterior != archivo else None
+
+    # ── El encargo (módulo 122) ──
+    def guardar_encargo(self, informe):
+        archivo = self._datos[informe.id].archivo if informe.id in self._datos else ""
+        self._asignar_id(informe)
+        guardado = copia(informe)
+        guardado.archivo = archivo  # el archivo no cambia
+        self._datos[informe.id] = guardado
+
+    def del_trabajo(self, trabajo_id):
+        return next((copia(i) for i in self._datos.values() if i.trabajo_id == trabajo_id), None)
+
+    def confirmar_encargos(self, trabajo_ids):
+        confirmados = [i for i in self._datos.values() if i.trabajo_id in trabajo_ids and i.confirmar_encargo()]
+        return len(confirmados)
+
+    def en_curso_desde_antes_de(self, momento, limite=100):
+        vencidos = [i for i in self._datos.values() if i.en_curso and i.encargado_en < momento]
+        return [copia(i) for i in sorted(vencidos, key=lambda i: i.encargado_en)[:limite]]
 
     def descartar(self, archivo):
         if all(i.archivo != archivo for i in self._datos.values()):
```

Quince casos del *process manager*: encargar (y no encargar dos veces), confirmar, la respuesta buena y la repetida, la de otro trabajo, lo que solo se cuenta, otra clave, el fallo que compensa, el que se reintenta, el barrido, la respuesta del primer intento después de un reenvío, la de una subida ya sustituida por otra (se descarta y vale la siguiente, sin `FALLIDO`), lo que no es un PDF en la clave (eso sí es un fallo), la que llega después de `FALLIDO` y regenerar un informe `LISTO`:

```python
# backend/informes/tests/application/test_encargo_por_la_cola.py
"""El informe por la cola (módulo 122) con fakes: encargar, recibir (el inbox), el barrido (el timeout de la saga) y la
compensación. Ni RabbitMQ, ni base de datos."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from core.domain.vo.mes import Mes
from core.tests.fakes.publicador_eventos_fake import PublicadorEventosFake
from core.tests.fakes.reloj_fake import RelojFake
from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
from informes.application.barrer_encargos_use_case.barrer_encargos_use_case import BarrerEncargosUseCase
from informes.application.barrer_encargos_use_case.dtos.barrer_encargos_input_dto import BarrerEncargosInputDTO
from informes.application.confirmar_encargos_use_case.confirmar_encargos_use_case import ConfirmarEncargosUseCase
from informes.application.confirmar_encargos_use_case.dtos.confirmar_encargos_input_dto import (
    ConfirmarEncargosInputDTO,
)
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.application.encargar_informe_use_case.encargar_informe_use_case import EncargarInformeUseCase
from informes.application.recibir_maquetacion_use_case.dtos.respuesta_de_maquetacion_input_dto import (
    RespuestaDeMaquetacionInputDTO,
)
from informes.application.recibir_maquetacion_use_case.dtos.resultado_de_recepcion import ResultadoDeRecepcion as R
from informes.application.recibir_maquetacion_use_case.recibir_maquetacion_use_case import RecibirMaquetacionUseCase
from informes.application.shared.encargador import Encargador
from informes.domain.enums.estado_del_informe import EstadoDelInforme as E
from informes.domain.events.informe_fallido_event import InformeFallidoEvent
from informes.domain.events.informe_generado_event import InformeGeneradoEvent
from informes.tests.fakes.datos_del_informe_fake import DatosDelInformeFake
from informes.tests.fakes.encargos_fake import EncargosFake, EntregasFake
from informes.tests.fakes.informe_command_repository_fake import InformeCommandRepositoryFake

OCT = Mes(2026, 10)
AHORA = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)
TIMEOUT = 600


class Reloj(RelojFake):
    def avanzar(self, segundos):
        self._ahora += timedelta(seconds=segundos)


class Mundo:
    def __init__(self, intentos=2):
        self.informes, self.encargos, self.entregas = InformeCommandRepositoryFake(), EncargosFake(), EntregasFake()
        self.eventos, self.reloj = PublicadorEventosFake(), Reloj(date(2026, 11, 1), AHORA)
        self.uow = UnidadDeTrabajoFake(self.informes, self.encargos, self.eventos)
        encargador = Encargador(entregas=self.entregas, reloj=self.reloj, timeout=TIMEOUT)
        comunes = dict(informes=self.informes, datos=DatosDelInformeFake(), encargos=self.encargos)
        comunes |= dict(encargador=encargador, uow=self.uow, reloj=self.reloj)
        self.ids = (str(uuid.UUID(int=i)) for i in range(1, 100))
        self.encargar = EncargarInformeUseCase(**comunes, nuevo_id=lambda: next(self.ids))
        self.recibir = RecibirMaquetacionUseCase(
            **comunes, entregas=self.entregas, eventos=self.eventos, intentos=intentos
        )
        self.barrer = BarrerEncargosUseCase(**comunes, eventos=self.eventos, timeout=TIMEOUT, intentos=intentos)
        self.confirmar = ConfirmarEncargosUseCase(informes=self.informes, uow=self.uow)

    def informe(self):
        return self.informes.del_mes(1, OCT)

    def bien(self, trabajo, pdf=b"%PDF-1.7 informe"):
        """La respuesta buena del maquetador: el PDF ya subido a su clave."""
        clave = self.entregas.clave(1, OCT, trabajo)
        tamano, sha = self.entregas.subir(clave, pdf)
        return RespuestaDeMaquetacionInputDTO(trabajo, True, clave=clave, tamano=tamano, sha256=sha)


@pytest.fixture
def mundo():
    return Mundo()


def test_encargar_deja_pendiente_y_un_encargo_en_el_outbox(mundo):
    salida = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7, enviar=True))
    informe = mundo.informe()
    assert salida.nuevo and informe.estado == E.PENDIENTE and informe.trabajo_id == salida.trabajo_id
    [encargo] = mundo.encargos.enviados
    assert (encargo.trabajo_id, encargo.intento, encargo.generado_en) == (salida.trabajo_id, 1, AHORA)
    assert encargo.caduca_en == AHORA + timedelta(seconds=TIMEOUT)
    assert encargo.entrega.clave == mundo.entregas.clave(1, OCT, salida.trabajo_id)


def test_con_uno_en_curso_no_sale_otro(mundo):
    """La coordinadora relanzada o una tarea entregada dos veces: el mismo trabajo, un solo encargo."""
    primero = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, enviar=False))
    otro = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7, enviar=True))
    assert not otro.nuevo and otro.trabajo_id == primero.trabajo_id and len(mundo.encargos.enviados) == 1
    assert mundo.informe().enviar_al_terminar  # lo de mandarlo por email sí se suma


def test_confirmar_pasa_a_encargado(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    assert mundo.confirmar.ejecutar(ConfirmarEncargosInputDTO((t, "otro"))) == 1
    assert mundo.informe().estado == E.ENCARGADO
    assert mundo.confirmar.ejecutar(ConfirmarEncargosInputDTO((t,))) == 0  # ya estaba


def test_la_respuesta_buena_deja_el_informe_listo_y_la_repetida_se_descarta(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7, enviar=True)).trabajo_id
    respuesta = mundo.bien(t)
    assert mundo.recibir.ejecutar(respuesta) == R.ACEPTADA
    informe = mundo.informe()
    assert informe.estado == E.LISTO and informe.archivo == respuesta.clave and informe.generado_por_id == 7
    [generado] = mundo.eventos.de_tipo(InformeGeneradoEvent)
    assert generado.enviar is True
    assert mundo.recibir.ejecutar(respuesta) == R.DESCARTADA  # el inbox: la segunda, nada
    assert len(mundo.eventos.de_tipo(InformeGeneradoEvent)) == 1


def test_una_respuesta_de_otro_trabajo_se_descarta(mundo):
    mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT))
    assert mundo.recibir.ejecutar(mundo.bien(str(uuid.uuid4()))) == R.DESCARTADA
    assert mundo.informe().estado == E.PENDIENTE


def test_no_se_da_por_bueno_lo_que_solo_se_cuenta(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    falsa = RespuestaDeMaquetacionInputDTO(t, True, clave=mundo.entregas.clave(1, OCT, t), tamano=3, sha256="0" * 64)
    assert mundo.recibir.ejecutar(falsa) == R.FALLIDA  # no hay nada subido
    assert "la entrega no cuadra" in mundo.informe().motivo


def test_una_respuesta_con_otra_clave_no_vale(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    buena = mundo.bien(t)
    otra = RespuestaDeMaquetacionInputDTO(t, True, clave="tickets/1/otro.pdf", tamano=buena.tamano, sha256=buena.sha256)
    assert mundo.recibir.ejecutar(otra) == R.FALLIDA and "otra clave" in mundo.informe().motivo


def test_un_fallo_que_no_se_puede_reintentar_compensa(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7)).trabajo_id
    assert mundo.recibir.ejecutar(RespuestaDeMaquetacionInputDTO(t, False, motivo="color")) == R.FALLIDA
    assert mundo.informe().estado == E.FALLIDO
    [fallo] = mundo.eventos.de_tipo(InformeFallidoEvent)
    assert (fallo.pedido_por_id, fallo.motivo, fallo.entrega) == (7, "color", mundo.entregas.clave(1, OCT, t))


def test_un_fallo_reintentable_se_reenvia_mientras_queden_intentos(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    fallo = RespuestaDeMaquetacionInputDTO(t, False, motivo="subida", reintentable=True)
    assert mundo.recibir.ejecutar(fallo) == R.REENVIADA
    assert [e.intento for e in mundo.encargos.enviados] == [1, 2] and mundo.informe().estado == E.PENDIENTE
    assert mundo.recibir.ejecutar(fallo) == R.FALLIDA  # sin intentos


def test_el_barrido_reenvia_y_luego_da_por_fallido(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    assert mundo.barrer.ejecutar(BarrerEncargosInputDTO()).reenviados == ()  # aún no ha vencido
    mundo.reloj.avanzar(TIMEOUT + 1)
    assert mundo.barrer.ejecutar(BarrerEncargosInputDTO()).reenviados == (t,)
    assert [e.intento for e in mundo.encargos.enviados] == [1, 2]
    mundo.reloj.avanzar(TIMEOUT + 1)
    assert mundo.barrer.ejecutar(BarrerEncargosInputDTO()).fallidos == (t,)
    assert mundo.informe().estado == E.FALLIDO and len(mundo.eventos.de_tipo(InformeFallidoEvent)) == 1


def test_la_respuesta_del_primer_intento_vale_despues_de_un_reenvio(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    mundo.reloj.avanzar(TIMEOUT + 1)
    mundo.barrer.ejecutar(BarrerEncargosInputDTO())
    assert mundo.recibir.ejecutar(mundo.bien(t)) == R.ACEPTADA  # la tardía del primero: el mismo trabajo
    assert mundo.recibir.ejecutar(mundo.bien(t)) == R.DESCARTADA  # la del segundo


def test_la_respuesta_de_una_subida_ya_sustituida_se_descarta_y_vale_la_siguiente(mundo):
    """Los PDF no son deterministas: si el trabajo se repite (un reenvío por timeout) antes de que Django lea la
    primera respuesta, la segunda subida cambia el objeto y la primera ya no cuadra. No es un fallo: se descarta, y
    vale la respuesta de la subida que está en la clave."""
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7)).trabajo_id
    primera = mundo.bien(t, b"%PDF-1.7 generado a las 6:00")
    mundo.reloj.avanzar(TIMEOUT + 1)
    mundo.barrer.ejecutar(BarrerEncargosInputDTO())
    segunda = mundo.bien(t, b"%PDF-1.7 generado a las 6:10")  # la misma clave: sobrescribe la primera
    assert mundo.recibir.ejecutar(primera) == R.DESCARTADA
    assert mundo.recibir.ejecutar(segunda) == R.ACEPTADA and mundo.informe().estado == E.LISTO
    assert mundo.eventos.de_tipo(InformeFallidoEvent) == []


def test_lo_que_no_es_un_pdf_en_la_clave_si_es_un_fallo(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    assert mundo.recibir.ejecutar(mundo.bien(t, b"<html>no soy un PDF")) == R.FALLIDA
    assert "no es un PDF" in mundo.informe().motivo


def test_una_respuesta_despues_de_fallido_se_descarta(mundo):
    t = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    for _ in range(2):
        mundo.reloj.avanzar(TIMEOUT + 1)
        mundo.barrer.ejecutar(BarrerEncargosInputDTO())
    assert mundo.recibir.ejecutar(mundo.bien(t)) == R.DESCARTADA and mundo.informe().estado == E.FALLIDO


def test_regenerar_un_informe_listo_es_otro_trabajo_y_conserva_el_pdf_mientras(mundo):
    t1 = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT)).trabajo_id
    mundo.recibir.ejecutar(mundo.bien(t1))
    t2 = mundo.encargar.ejecutar(EncargarInformeInputDTO(1, OCT, usuario_id=7)).trabajo_id
    informe = mundo.informe()
    assert t2 != t1 and informe.estado == E.PENDIENTE and informe.archivo == mundo.entregas.clave(1, OCT, t1)
    assert mundo.recibir.ejecutar(mundo.bien(t2)) == R.ACEPTADA
    [_, segundo] = mundo.eventos.de_tipo(InformeGeneradoEvent)
    assert segundo.archivo_anterior == mundo.entregas.clave(1, OCT, t1)  # el viejo se borra al confirmar
```

**La infraestructura de Django**, sin *broker*: el repositorio guarda el encargo sin tocar el PDF; lo que no tiene PDF no se lista y la coordinadora vuelve a por lo fallido; la URL de subida es una firma de S3 para esa clave, ese tipo y esa caducidad; sin S3 no hay URLs; `comprobar` mira lo que hay de verdad; `FALLIDO` borra lo subido, libera la reserva y avisa a quien lo pidió; el encargo viaja como el JSON canónico del contrato; una respuesta con campos nuevos se lee y una rota no; y con `cola`, la tarea encarga en vez de maquetar:

```python
# backend/informes/tests/infrastructure/cola/test_encargo_en_django.py
"""Las piezas de Django del informe por la cola (módulo 122), sin broker: el repositorio, lo que se lista, la
coordinadora con FALLIDO, la URL de subida, la compensación con su aviso, el contrato de los mensajes y la tarea."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from google.protobuf import json_format

from conftest import HogarFactory, MembresiaFactory
from core.domain.vo.mes import Mes
from informes.domain.bo.informe import Informe
from informes.domain.enums.estado_del_informe import EstadoDelInforme as E
from informes.domain.events.informe_fallido_event import InformeFallidoEvent
from informes.domain.read_models.datos_del_informe import DatosDelInforme, ResumenDelInforme
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion, Entrega, ProblemaDeEntrega
from informes.infrastructure.cache.reservas import reservar
from informes.infrastructure.cola import mensajes
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual
from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
from informes.infrastructure.storage.entregas_en_el_almacen import EntregasEnElAlmacen, ruta_de_entrega
from notificaciones.models import Notificacion

OCT = Mes(2026, 10)
AHORA = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)


@pytest.mark.django_db
def test_el_repositorio_guarda_el_encargo_sin_tocar_el_pdf():
    repo, hogar = InformeCommandRepositoryORM(), HogarFactory()
    listo = Informe(hogar.pk, OCT, tamano=3)
    repo.guardar(listo, repo.subir(hogar.pk, OCT, b"pdf"))
    informe = repo.del_mes(hogar.pk, OCT)
    trabajo = str(uuid.uuid4())
    assert informe.encargar(trabajo, usuario_id=None, enviar=True, ahora=AHORA)
    repo.guardar_encargo(informe)

    leido = repo.del_trabajo(trabajo)
    assert (leido.estado, leido.trabajo_id, leido.encargado_en, leido.intentos) == (E.PENDIENTE, trabajo, AHORA, 1)
    assert leido.archivo == listo.archivo  # el PDF anterior sigue
    assert (
        repo.confirmar_encargos([trabajo, str(uuid.uuid4())]) == 1 and repo.del_trabajo(trabajo).estado == E.ENCARGADO
    )
    assert repo.confirmar_encargos([trabajo]) == 0
    assert [i.trabajo_id for i in repo.en_curso_desde_antes_de(AHORA + timedelta(seconds=1))] == [trabajo]
    assert repo.en_curso_desde_antes_de(AHORA) == []
    assert repo.del_trabajo(str(uuid.uuid4())) is None


@pytest.mark.django_db
def test_lo_que_aun_no_tiene_pdf_no_se_lista_y_la_coordinadora_vuelve_a_por_lo_fallido():
    con_pdf, encargado, fallido = HogarFactory(), HogarFactory(), HogarFactory()
    InformeMensual.objects.create(hogar=con_pdf, mes=OCT.inicio, archivo="informes/x.pdf")
    InformeMensual.objects.create(hogar=encargado, mes=OCT.inicio, estado="encargado", trabajo_id=uuid.uuid4())
    InformeMensual.objects.create(hogar=fallido, mes=OCT.inicio, estado="fallido", trabajo_id=uuid.uuid4())
    q = InformeQueryServiceORM()
    assert len(q.listar(con_pdf.pk)) == 1 and q.listar(encargado.pk) == [] and q.detalle(encargado.pk, OCT) is None

    from conftest import CuentaFactory, MovimientoFactory
    from finanzas.models import Movimiento

    for h in (con_pdf, encargado, fallido):
        MovimientoFactory(cuenta=CuentaFactory(hogar=h), fecha=OCT.inicio, concepto="x")
    assert Movimiento.objects.count() == 3
    assert q.hogares_sin_informe(OCT, con_pdf.zona_horaria) == [fallido.pk]


def test_la_url_de_subida_es_una_firma_de_s3_para_esa_clave_y_ese_tipo():
    from storages.backends.s3 import S3Storage

    almacen = S3Storage(
        bucket_name="gastos-archivos", access_key="AKIAEJEMPLO", secret_key="x", region_name="eu-west-1",
        signature_version="s3v4", endpoint_url="https://s3.eu-west-1.amazonaws.com",
    )  # fmt: skip
    trabajo = str(uuid.uuid4())
    entrega = EntregasEnElAlmacen(almacen).preparar(7, OCT, trabajo, timedelta(minutes=15))
    assert entrega.clave == f"informes/7/2026-10-{uuid.UUID(trabajo).hex}.pdf"
    assert entrega.url.startswith(f"https://s3.eu-west-1.amazonaws.com/gastos-archivos/{entrega.clave}?")
    assert "X-Amz-Expires=900" in entrega.url and "content-type" in entrega.url.lower()


def test_sin_s3_no_hay_urls_de_subida():
    from django.core.exceptions import ImproperlyConfigured

    with pytest.raises(ImproperlyConfigured, match="necesita un almacenamiento S3"):
        EntregasEnElAlmacen().preparar(7, OCT, str(uuid.uuid4()), timedelta(minutes=1))


def test_comprobar_mira_lo_que_hay_de_verdad():
    import hashlib

    pdf = b"%PDF-1.7 x"
    clave = default_storage.save(f"informes/9/{uuid.uuid4().hex}.pdf", ContentFile(pdf))
    e = EntregasEnElAlmacen()
    assert e.comprobar(clave, len(pdf), hashlib.sha256(pdf).hexdigest()) is None
    # Hay un PDF, pero no el de la respuesta: otra subida del mismo trabajo (sustituida)
    assert e.comprobar(clave, 3, hashlib.sha256(pdf).hexdigest()) == ProblemaDeEntrega(f"{len(pdf)} bytes, no 3", True)
    assert e.comprobar(clave, len(pdf), "0" * 64) == ProblemaDeEntrega("el SHA-256 no es el de la respuesta", True)
    assert e.comprobar("informes/9/no.pdf", 1, "") == ProblemaDeEntrega("no hay nada en la clave")
    html = default_storage.save(f"informes/9/{uuid.uuid4().hex}.pdf", ContentFile(b"<html>"))
    assert e.comprobar(html, 6, hashlib.sha256(b"<html>").hexdigest()) == ProblemaDeEntrega("no es un PDF")


@pytest.mark.django_db
def test_fallido_borra_lo_subido_libera_la_reserva_y_avisa_a_quien_lo_pidio(django_capture_on_commit_callbacks):
    membresia = MembresiaFactory()
    hogar, persona = membresia.hogar, membresia.usuario
    trabajo = str(uuid.uuid4())
    clave = default_storage.save(ruta_de_entrega(hogar.pk, OCT, trabajo), ContentFile(b"%PDF"))
    reservar(hogar.pk, OCT)
    with django_capture_on_commit_callbacks(execute=True):
        PublicadorEventosDjango().publicar(InformeFallidoEvent(1, hogar.pk, OCT, persona.pk, "color", clave))
    assert not default_storage.exists(clave)
    assert reservar(hogar.pk, OCT)  # libre otra vez
    [aviso] = Notificacion.objects.filter(usuario=persona)
    assert aviso.tipo == "informe_fallido" and "10/2026" in aviso.titulo and "color" not in aviso.mensaje
    cache.clear()


def test_el_encargo_viaja_como_el_json_canonico_del_contrato():
    datos = DatosDelInforme("Casa", ResumenDelInforme(OCT.inicio, 0, 0, 0, None, (), ()), ())
    trabajo = str(uuid.uuid4())
    e = EncargoDeMaquetacion(
        trabajo, 2, datos, AHORA, Entrega("https://s3/x", "informes/1/x.pdf"), AHORA + timedelta(minutes=10)
    )
    cuerpo, props = mensajes.encargo(e)
    leido = json_format.ParseDict(cuerpo, pb.MaquetarInformeEncargo())
    assert (
        leido.trabajo_id == trabajo
        and leido.peticion.datos.hogar == "Casa"
        and leido.entrega.clave == "informes/1/x.pdf"
    )
    assert leido.generado_en.ToDatetime(tzinfo=UTC) == AHORA and "trabajoId" in cuerpo  # camelCase: el canónico
    assert (props["message_id"], props["correlation_id"], props["reply_to"]) == (
        f"{trabajo}.2",
        trabajo,
        "gastos.informes.respuestas",
    )
    assert props["expiration"] == "600000" and props["headers"]["x-version-esquema"] == "1"


def test_una_respuesta_con_campos_nuevos_se_lee_y_una_rota_no():
    t = str(uuid.uuid4())
    cuerpo = f'{{"trabajoId": "{t}", "clave": "k", "tamano": "3", "sha256": "ab", "unCampoNuevo": 1}}'.encode()
    r = mensajes.respuesta(mensajes.MAQUETADO, cuerpo, t)
    assert (r.maquetado, r.clave, r.tamano) == (True, "k", 3)
    for tipo, malo, correlacion in (
        ("x", cuerpo, t),
        (mensajes.MAQUETADO, b"{", t),
        (mensajes.MAQUETADO, cuerpo, "otro"),
    ):
        with pytest.raises(mensajes.MensajeNoValidoException):
            mensajes.respuesta(tipo, malo, correlacion)


@pytest.mark.django_db
def test_con_cola_la_tarea_encarga_en_vez_de_maquetar(settings, mocker, hogar_con_datos, time_machine):
    from informes.infrastructure.tasks.generar_informe_task import generar_informe

    settings.INFORMES_MAQUETADOR = "cola"
    hogar, _ = hogar_con_datos
    preparar = mocker.patch.object(EntregasEnElAlmacen, "preparar", return_value=Entrega("https://s3/x", "k"))
    time_machine.move_to(datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    informe_id = generar_informe(hogar.pk, "2026-10-01")
    fila = InformeMensual.objects.get(pk=informe_id)
    assert fila.estado == "pendiente" and not fila.archivo and preparar.call_count == 1
    from eventos.models import EventoPendiente

    assert EventoPendiente.objects.filter(destino="rabbitmq", tipo=mensajes.ENCARGO).count() == 1
```

**El consumidor de respuestas, con el *broker***: la buena, la repetida y tres que no valen (JSON roto, otro tipo, otro trabajo), en orden; el informe `LISTO` con su PDF, tres mensajes en la DLQ y la cola vacía. Y que los nombres de Django son los de las definiciones:

```python
# backend/informes/tests/infrastructure/cola/conftest.py
import pytest

from eventos.tests.infrastructure.rabbitmq import broker


@pytest.fixture
def vhost():
    """Un vhost de usar y tirar con la topología de /servicios (infra/rabbitmq/pruebas.py)."""
    broker.exigir_broker()
    v = broker.rmq.crear_vhost("/pruebas-informes")
    yield v
    broker.rmq.borrar_vhost(v)
```

```python
# backend/informes/tests/infrastructure/cola/test_cola_rabbitmq.py
"""Las respuestas del maquetador en Django (módulo 122), contra RabbitMQ de verdad: el consumidor (inbox y DLQ) y los
nombres del canal, los de las definiciones. El encargo que sale por el relay, en eventos/tests/infrastructure/rabbitmq/."""

import hashlib
import json
import threading
import time
import uuid
from datetime import UTC, datetime

import amqp
import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from conftest import HogarFactory
from core.domain.vo.mes import Mes
from eventos.tests.infrastructure.rabbitmq.broker import conectar, contar, rmq
from informes.infrastructure import container as informes
from informes.infrastructure.cola import mensajes, nombres
from informes.infrastructure.consumidores.respuestas_del_maquetador import ConsumidorDeRespuestas
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual
from informes.infrastructure.storage.entregas_en_el_almacen import ruta_de_entrega

OCT = Mes(2026, 10)
DEFS = rmq.definiciones.topologia()


def test_los_nombres_de_django_son_los_de_las_definiciones():
    colas = {q["name"] for q in DEFS["queues"]}
    exchanges = {x["name"] for x in DEFS["exchanges"]}
    assert {nombres.COLA_RESPUESTAS, nombres.COLA_RESPUESTAS_DLQ} <= colas
    assert {nombres.EXCHANGE_ENCARGOS, nombres.COLA_RESPUESTAS} <= exchanges  # el reply_to es exchange y cola
    assert all(q["arguments"]["x-queue-type"] == "quorum" and q["durable"] for q in DEFS["queues"])


# ── Las respuestas ──
def contestar(vhost, tipo, cuerpo, correlation_id, *, usuario="maquetador"):
    c = conectar(usuario, vhost)
    try:
        canal = c.channel()
        canal.confirm_select()
        m = amqp.Message(
            cuerpo, content_type="application/json", correlation_id=correlation_id, type=tipo, user_id=usuario,
            message_id=str(uuid.uuid4()), delivery_mode=2,
        )  # fmt: skip
        canal.basic_publish_confirm(m, exchange="gastos.informes.respuestas", routing_key="gastos.informes.respuestas")
    finally:
        c.release()


def escuchar(vhost, segundos):
    c = conectar("gastos-respuestas", vhost)
    resultados = []
    consumidor = ConsumidorDeRespuestas(c, recibir=informes.recibir_maquetacion)
    original = consumidor.procesar
    consumidor.procesar = lambda m: resultados.append(original(m))
    hilo = threading.Thread(target=consumidor.escuchar, daemon=True)
    hilo.start()
    time.sleep(segundos)
    consumidor.detener()
    hilo.join(5)
    canal = c.channel()
    en_dlq = consumidor.medir_dlq(canal)
    c.release()
    return resultados, en_dlq


@pytest.mark.django_db(transaction=True)
def test_el_consumidor_acepta_la_buena_descarta_la_repetida_y_aparca_lo_ilegible(vhost):
    hogar = HogarFactory()
    trabajo = str(uuid.uuid4())
    InformeMensual.objects.create(
        hogar=hogar, mes=OCT.inicio, estado="encargado", trabajo_id=trabajo, intentos=1, encargado_en=datetime.now(UTC)
    )
    pdf = b"%PDF-1.7 informe"
    clave = default_storage.save(ruta_de_entrega(hogar.pk, OCT, trabajo), ContentFile(pdf))
    bueno = json.dumps(
        {"trabajoId": trabajo, "clave": clave, "tamano": str(len(pdf)), "sha256": hashlib.sha256(pdf).hexdigest()}
    ).encode()
    contestar(vhost, mensajes.MAQUETADO, bueno, trabajo)
    contestar(vhost, mensajes.MAQUETADO, bueno, trabajo)  # la misma, otra vez (un encargo que se entregó dos veces)
    contestar(vhost, mensajes.MAQUETADO, b"{no es json", trabajo)
    contestar(vhost, "celery.task", bueno, trabajo)
    contestar(vhost, mensajes.MAQUETADO, bueno, "otro-trabajo")

    resultados, en_dlq = escuchar(vhost, 3)

    assert resultados == ["aceptada", "descartada", "dlq", "dlq", "dlq"]
    informe = InformeMensual.objects.get(trabajo_id=trabajo)
    assert informe.estado == "listo" and informe.archivo.name == clave and informe.tamano == len(pdf)
    assert en_dlq == 3  # gastos.informes.respuestas.dlq: lo que no se pudo leer, para mirarlo
    assert contar("gastos.informes.respuestas", vhost, usuario="gastos-respuestas") == 0  # todo con ack o reject
```

Y dos ajustes: el *container* conoce `cola`, y la tarea nueva está en la lista de tareas de Celery que comprueba el test de arquitectura:

```diff
diff --git a/backend/informes/tests/infrastructure/test_container.py b/backend/informes/tests/infrastructure/test_container.py
index fee4ac0..7fa4e3a 100644
--- a/backend/informes/tests/infrastructure/test_container.py
+++ b/backend/informes/tests/infrastructure/test_container.py
@@ -25,7 +25,7 @@ def test_grpc_con_su_destino_su_deadline_y_su_circuito(settings):
 
 def test_otro_valor_no_arranca(settings):
     settings.INFORMES_MAQUETADOR = "rest"
-    with pytest.raises(ValueError, match="local, grpc o sombra"):
+    with pytest.raises(ValueError, match="local, grpc, sombra o cola"):
         container.maquetador()
 
 
```

```diff
diff --git a/backend/core/tests/test_arquitectura.py b/backend/core/tests/test_arquitectura.py
index ad111ae..3ac8278 100644
--- a/backend/core/tests/test_arquitectura.py
+++ b/backend/core/tests/test_arquitectura.py
@@ -32,6 +32,7 @@ CELERY = {
     "importaciones.tasks.importacion_fallida",
     "informes.tasks.generar_informes_mensuales",
     "informes.tasks.generar_informe",
+    "informes.tasks.barrer_encargos",  # módulo 122
     "notificaciones.tasks.emitir_evento_hogar",
     "tickets.tasks.procesar_ticket",
 }
```

Los tests de RabbitMQ del *backend*, en una pasada:

```text
PASSED eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py::test_el_encargo_sale_por_el_relay_y_el_informe_pasa_a_encargado
PASSED eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py::test_si_rabbitmq_no_confirma_el_encargo_espera_en_el_outbox
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_el_repositorio_guarda_el_encargo_sin_tocar_el_pdf
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_lo_que_aun_no_tiene_pdf_no_se_lista_y_la_coordinadora_vuelve_a_por_lo_fallido
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_fallido_borra_lo_subido_libera_la_reserva_y_avisa_a_quien_lo_pidio
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_con_cola_la_tarea_encarga_en_vez_de_maquetar
PASSED informes/tests/infrastructure/cola/test_cola_rabbitmq.py::test_el_consumidor_acepta_la_buena_descarta_la_repetida_y_aparca_lo_ilegible
PASSED eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py::test_el_broker_publica_con_confirmacion_y_su_user_id
PASSED eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py::test_un_mensaje_sin_cola_no_se_confirma
PASSED eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py::test_con_el_usuario_que_no_es_no_se_confirma
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_cada_cola_de_trabajo_tiene_su_dlq_y_su_limite_de_entregas
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_sin_guest_y_un_usuario_por_proceso
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_ningun_servicio_configura_y_cada_uno_solo_lo_suyo
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_el_hash_es_el_de_rabbitmq
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_generar_solo_crea_los_usuarios_con_contrasena
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_las_de_desarrollo_no_cambian_ni_se_ven
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_si_docker_dejo_una_carpeta_vacia_en_su_sitio_la_quita
PASSED eventos/tests/infrastructure/rabbitmq/test_definiciones.py::test_con_vhost_copia_la_topologia_y_los_permisos
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_sin_credenciales_no_hay_conexion
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_con_una_contrasena_mala_no_entra
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_guest_no_existe
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_en_claro_no_hay_puerto
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_con_otra_ca_no_hay_handshake
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_el_relay_publica_encargos_y_nada_mas
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_quien_escucha_las_respuestas_no_puede_encargar
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_el_maquetador_no_puede_escribir_en_la_cola_de_django_que_no_es_la_suya
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_nadie_firma_como_otro
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_celery_no_lee_los_comandos
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_celery_en_su_vhost_con_tls
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_nadie_declara_ni_borra_la_topologia
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_el_monitor_del_panel_ve_pero_no_lee_ni_publica
PASSED eventos/tests/infrastructure/rabbitmq/test_seguridad_rabbitmq.py::test_los_dias_que_le_quedan_al_certificado_que_sirve_rabbitmq
PASSED informes/tests/infrastructure/cola/test_cola_rabbitmq.py::test_los_nombres_de_django_son_los_de_las_definiciones
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_la_url_de_subida_es_una_firma_de_s3_para_esa_clave_y_ese_tipo
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_sin_s3_no_hay_urls_de_subida
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_comprobar_mira_lo_que_hay_de_verdad
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_el_encargo_viaja_como_el_json_canonico_del_contrato
PASSED informes/tests/infrastructure/cola/test_encargo_en_django.py::test_una_respuesta_con_campos_nuevos_se_lee_y_una_rota_no
```

### 12.6 El maquetador

Las ayudas: un *vhost* por test, la conexión, un S3 de mentira (un servidor HTTP que acepta `PUT` y puede fallar a propósito), el consumidor de verdad con los ajustes del test y los encargos como los publica el *relay*:

```python
# maquetador/tests/infrastructure/cola/conftest.py
"""Los encargos contra el RabbitMQ de desarrollo (módulo 122): cada test en su vhost, con la topología y los permisos de
/servicios (infra/rabbitmq/pruebas.py) y los usuarios del catálogo. Sin broker, se saltan; con RABBITMQ_EXIGIR=1 (el
CI), fallan."""

import asyncio
import importlib.util
import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import aio_pika
import pytest
from google.protobuf import json_format

from maquetador.ajustes import Ajustes
from maquetador.application.atender_encargo_use_case.atender_encargo_use_case import AtenderEncargoUseCase
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.infrastructure.cola import mensajes
from maquetador.infrastructure.cola.consumidor import ConsumidorDeEncargos, contexto_tls
from maquetador.infrastructure.entrega.subida_por_http import SubidaPorHttp
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.conftest import GENERADO
from tests.infrastructure.grpc.peticion import peticion

RAIZ = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("pruebas_rabbitmq", RAIZ / "infra" / "rabbitmq" / "pruebas.py")
rmq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rmq)
PDF = b"%PDF-1.7 un informe"


def exigir_broker() -> None:
    """Sin broker, el test se salta; con RABBITMQ_EXIGIR=1 (el CI), falla."""
    if (motivo := rmq.disponible()) is not None:
        if rmq.exigido():
            pytest.fail(f"RABBITMQ_EXIGIR=1 y {motivo}")
        pytest.skip(motivo)


@pytest.fixture
def vhost():
    exigir_broker()
    v = rmq.crear_vhost("/pruebas-maquetador")
    yield v
    rmq.borrar_vhost(v)


async def conectar(usuario: str, vhost: str, *, contrasena: str | None = None, **kwargs):
    return await aio_pika.connect(
        host=rmq.HOST,
        port=rmq.PUERTO,
        login=usuario,
        password=rmq.contrasenas()[usuario] if contrasena is None else contrasena,
        virtualhost=vhost,
        ssl=True,
        ssl_context=kwargs.pop("ssl_context", contexto_tls(rmq.CA)),
        **kwargs,
    )


class Almacen:
    """El S3 de Django, en pequeño: acepta PUT en /bucket/… y guarda lo subido. `fallos`: respuestas antes de un 200."""

    def __init__(self):
        self.objetos, self.fallos, self.peticiones = {}, [], 0
        almacen = self

        class Manejador(BaseHTTPRequestHandler):
            def do_PUT(self):  # noqa: N802
                almacen.peticiones += 1
                cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
                codigo = almacen.fallos.pop(0) if almacen.fallos else 200
                if codigo == 200:
                    almacen.objetos[self.path.split("?")[0]] = (cuerpo, self.headers["Content-Type"])
                self.send_response(codigo)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.servidor.server_port}/gastos/informes/"


@pytest.fixture
def almacen():
    a = Almacen()
    yield a
    a.servidor.shutdown()


def ajustes(vhost: str, almacen: Almacen, **cambios) -> Ajustes:
    base = {
        "emisor": "http://localhost:8000/api/oauth",
        "jwks_url": "http://localhost:8000/jwks.json",
        "tls_dir": RAIZ / "infra" / "local" / "ca" / "maquetador",  # la CA de desarrollo: la del broker
        "rabbitmq_host": rmq.HOST,
        "rabbitmq_puerto": rmq.PUERTO,
        "rabbitmq_contrasena": rmq.contrasenas()["maquetador"],
        "rabbitmq_vhost": vhost,
        "entregas": (almacen.base,),
        "reintentos": ("5s",),
        "procesos": 2,
    }
    return Ajustes(_env_file=None, **(base | cambios))


def consumidor(a: Ajustes, generador: GeneradorFake | None = None, **kwargs) -> ConsumidorDeEncargos:
    generador = generador or GeneradorFake(PDF)
    caso = AtenderEncargoUseCase(
        maquetar=MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO)),
        subida=SubidaPorHttp(a.entregas, timeout=5),
    )
    return ConsumidorDeEncargos(a, lambda: caso, **kwargs)


def encargo(almacen: Almacen, *, trabajo_id: str | None = None, url: str | None = None, color: str | None = None):
    trabajo_id = trabajo_id or str(uuid.uuid4())
    p = peticion(datos_de_octubre())
    if color:
        p.datos.resumen.por_categoria[0].color = color
    clave = f"informes/1/2026-10-{uuid.UUID(trabajo_id).hex}.pdf"
    m = pb.MaquetarInformeEncargo(
        trabajo_id=trabajo_id, peticion=p, entrega=pb.Entrega(url=url or f"{almacen.base}{clave}?firma=x", clave=clave)
    )
    m.generado_en.FromDatetime(GENERADO.astimezone(UTC))
    return trabajo_id, json.dumps(json_format.MessageToDict(m)).encode()


def mensaje(cuerpo: bytes, trabajo_id: str, *, usuario="gastos-comandos", caduca=None, **cambios) -> aio_pika.Message:
    caduca = caduca or datetime.now(UTC) + timedelta(minutes=10)
    propiedades = {
        "content_type": "application/json",
        "delivery_mode": aio_pika.DeliveryMode.PERSISTENT,
        "correlation_id": trabajo_id,
        "message_id": f"{trabajo_id}.1",
        "reply_to": "gastos.informes.respuestas",
        "type": mensajes.ENCARGO,
        "user_id": usuario,
        "headers": {"x-version-esquema": "1", "x-caduca": caduca.isoformat(), "x-intento": 1},
    } | cambios
    return aio_pika.Message(cuerpo, **propiedades)


async def publicar_encargo(vhost: str, m: aio_pika.Message, *, usuario="gastos-comandos") -> None:
    async with await conectar(usuario, vhost) as c:
        canal = await c.channel()
        x = await canal.get_exchange("maquetador.encargos", ensure=False)
        await x.publish(m, routing_key="maquetador.encargos")


async def esperar_mensaje(vhost: str, cola: str, *, usuario: str, segundos: float = 10):
    """El primer mensaje de `cola` (con ack), o None si no llega en `segundos`."""
    async with await conectar(usuario, vhost) as c:
        canal = await c.channel()
        q = await canal.get_queue(cola, ensure=False)
        for _ in range(int(segundos * 10)):
            m = await q.get(fail=False, no_ack=True)
            if m is not None:
                return m
            await asyncio.sleep(0.1)
    return None


async def contar(vhost: str, cola: str, *, usuario="maquetador") -> int:
    async with await conectar(usuario, vhost) as c:
        canal = await c.channel()
        return (await canal.declare_queue(cola, passive=True)).declaration_result.message_count
```

El consumidor contra el *broker*: el camino bueno (el PDF subido con su `Content-Type`, la respuesta con `user_id` y el *ack*), el veneno contestado y en la DLQ, una URL de subida no permitida (que ni se pide), lo que no se entiende (otro tipo, otra versión, otro `reply_to`, otro trabajo) a la DLQ sin contestar, el caducado, el reintento con TTL (≥ 5 s de espera, y de vuelta), los reintentos agotados, un error inesperado que devuelve el encargo hasta que el `delivery-limit` lo aparta (seis entregas y una en la DLQ), y los ataques desde el usuario del maquetador:

```python
# maquetador/tests/infrastructure/cola/test_consumidor_rabbitmq.py
"""El consumidor de encargos contra RabbitMQ de verdad (módulo 122): el camino bueno, los mensajes que van a la DLQ,
los reintentos con TTL y lo que el broker no deja hacer al usuario del maquetador."""

import asyncio
import hashlib
import json
import ssl
import time
from datetime import UTC, datetime, timedelta

import aio_pika
import aiormq
import pytest

from maquetador.infrastructure.cola import mensajes
from tests.infrastructure.cola.conftest import (
    PDF,
    ajustes,
    conectar,
    consumidor,
    contar,
    encargo,
    esperar_mensaje,
    exigir_broker,
    mensaje,
    publicar_encargo,
    rmq,
)


async def atender(vhost, almacen, m: aio_pika.Message, **cambios):
    """Publica el encargo como gastos-comandos y deja que el consumidor de verdad lo procese."""
    c = consumidor(ajustes(vhost, almacen, **cambios))
    await c.conectar()
    resultados = []
    original = c.procesar

    async def contando(entrante):
        resultados.append(await original(entrante))

    c.procesar = contando
    parar = asyncio.Event()
    tarea = asyncio.create_task(c.escuchar(parar))
    await publicar_encargo(vhost, m)
    for _ in range(100):
        if resultados:
            break
        await asyncio.sleep(0.1)
    return c, parar, tarea, resultados


async def terminar(c, parar, tarea):
    parar.set()
    await tarea
    await c.cerrar()


async def test_un_encargo_se_maqueta_se_sube_y_se_contesta(vhost, almacen):
    trabajo, cuerpo = encargo(almacen)
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas")
    await terminar(c, parar, tarea)

    assert resultados == ["maquetado"]
    [(subido, tipo)] = almacen.objetos.values()
    assert subido == PDF and tipo == "application/pdf"  # el PDF no viaja por la cola: va al almacenamiento
    assert respuesta.type == mensajes.MAQUETADO and respuesta.correlation_id == trabajo
    assert respuesta.user_id == "maquetador"  # lo comprobó RabbitMQ al publicarla
    datos = json.loads(respuesta.body)
    assert datos["clave"].endswith(".pdf") and int(datos["tamano"]) == len(PDF)
    assert datos["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert await contar(vhost, "maquetador.encargos") == 0  # con ack
    assert await contar(vhost, "maquetador.encargos.dlq") == 0


async def test_datos_que_no_valen_se_contestan_y_el_encargo_va_a_la_dlq(vhost, almacen):
    trabajo, cuerpo = encargo(almacen, color="url(http://169.254.169.254)")  # el veneno: CSS en un style
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas")
    await asyncio.sleep(0.3)
    en_dlq = await contar(vhost, "maquetador.encargos.dlq")
    await terminar(c, parar, tarea)

    assert resultados == ["dlq"] and en_dlq == 1 and almacen.peticiones == 0
    assert respuesta.type == mensajes.FALLIDA
    assert json.loads(respuesta.body).get("reintentable", False) is False


async def test_una_url_de_subida_que_no_es_del_almacenamiento_ni_se_pide(vhost, almacen):
    trabajo, cuerpo = encargo(almacen, url="http://169.254.169.254/latest/meta-data/")
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas")
    await terminar(c, parar, tarea)

    assert resultados == ["dlq"] and almacen.peticiones == 0
    assert "no es de un almacenamiento permitido" in json.loads(respuesta.body)["motivo"]


@pytest.mark.parametrize(
    ("cambios", "motivo"),
    [
        ({"type": "celery.task"}, "otro tipo"),
        ({"headers": {"x-version-esquema": "9"}}, "una versión que no conoce"),
        ({"reply_to": "maquetador.encargos"}, "un reply_to que no es de respuestas"),
        ({"correlation_id": "otro"}, "un trabajo que no es el del correlation_id"),
    ],
)
async def test_lo_que_no_se_entiende_va_a_la_dlq_sin_contestar(vhost, almacen, cambios, motivo):
    trabajo, cuerpo = encargo(almacen)
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo, **cambios))
    await asyncio.sleep(0.3)
    en_dlq = await contar(vhost, "maquetador.encargos.dlq")
    sin_respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas", segundos=1)
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"] and en_dlq == 1 and sin_respuesta is None, motivo


async def test_un_encargo_caducado_no_se_maqueta(vhost, almacen):
    trabajo, cuerpo = encargo(almacen)
    m = mensaje(cuerpo, trabajo, caduca=datetime.now(UTC) - timedelta(seconds=1))
    c, parar, tarea, resultados = await atender(vhost, almacen, m)
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"] and almacen.peticiones == 0


async def test_una_subida_que_falla_se_reintenta_tras_la_espera_con_ttl(vhost, almacen):
    almacen.fallos = [503]  # la primera subida falla; la del reintento, no
    trabajo, cuerpo = encargo(almacen)
    inicio = time.monotonic()
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas", segundos=15)
    espera = time.monotonic() - inicio
    await terminar(c, parar, tarea)

    assert resultados == ["reintento", "maquetado"]
    assert espera >= 5  # la copia esperó en maquetador.encargos.espera.5s (TTL) y volvió por el dead-letter
    assert respuesta.type == mensajes.MAQUETADO and almacen.peticiones == 2
    assert respuesta.correlation_id == trabajo


async def test_agotados_los_reintentos_contesta_que_se_puede_volver_a_encargar(vhost, almacen):
    almacen.fallos = [503, 503]
    trabajo, cuerpo = encargo(almacen)
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas", segundos=15)
    await asyncio.sleep(0.3)
    en_dlq = await contar(vhost, "maquetador.encargos.dlq")
    await terminar(c, parar, tarea)

    assert resultados == ["reintento", "dlq"] and en_dlq == 1
    assert respuesta.type == mensajes.FALLIDA and json.loads(respuesta.body)["reintentable"] is True


async def test_un_error_inesperado_devuelve_el_encargo_y_el_delivery_limit_lo_aparta_a_la_dlq(vhost, almacen):
    """Un fallo del código: el encargo vuelve a la cola, y tras cinco devoluciones (delivery-limit 5), a la sexta, la
    política lo manda a la DLQ. Con reject: desde RabbitMQ 4.3, un nack con requeue no cuenta para el límite."""
    trabajo, cuerpo = encargo(almacen)
    c = consumidor(ajustes(vhost, almacen))
    await c.conectar()
    resultados = []
    original = c.procesar

    async def roto(entrante):
        raise RuntimeError("un fallo del código")

    async def contando(entrante):
        resultados.append(await original(entrante))

    c._procesar, c.procesar = roto, contando
    parar = asyncio.Event()
    tarea = asyncio.create_task(c.escuchar(parar))
    await publicar_encargo(vhost, mensaje(cuerpo, trabajo))
    for _ in range(100):
        if await contar(vhost, "maquetador.encargos.dlq"):
            break
        await asyncio.sleep(0.1)
    en_dlq = await contar(vhost, "maquetador.encargos.dlq")
    await terminar(c, parar, tarea)

    assert en_dlq == 1 and resultados == ["devuelto"] * 6
    assert almacen.peticiones == 0


# ── Lo que el broker no deja hacer (ataques) ──
async def test_el_maquetador_no_puede_encargarse_trabajos(vhost):
    with pytest.raises(aiormq.exceptions.ChannelAccessRefused, match="write access to exchange 'maquetador.encargos'"):
        await publicar_encargo(vhost, aio_pika.Message(b"{}", user_id="maquetador"), usuario="maquetador")


async def test_el_maquetador_no_puede_leer_las_respuestas_de_django(vhost):
    with pytest.raises(aiormq.exceptions.ChannelAccessRefused, match="read access to queue"):
        await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="maquetador", segundos=0.1)


async def test_nadie_puede_hacerse_pasar_por_otro_en_el_user_id(vhost):
    """El maquetador puede escribir en las respuestas, pero no firmar como gastos-comandos: RabbitMQ cierra el canal."""
    async with await conectar("maquetador", vhost) as c:
        canal = await c.channel()
        x = await canal.get_exchange("gastos.informes.respuestas", ensure=False)
        with pytest.raises(
            aiormq.exceptions.ChannelPreconditionFailed, match="user_id property set to 'gastos-comandos'"
        ):
            await x.publish(
                aio_pika.Message(b"{}", user_id="gastos-comandos"), routing_key="gastos.informes.respuestas"
            )


async def test_el_maquetador_no_puede_crear_ni_borrar_colas(vhost):
    async with await conectar("maquetador", vhost) as c:
        canal = await c.channel()
        with pytest.raises(aiormq.exceptions.ChannelAccessRefused, match="configure access"):
            await canal.declare_queue("maquetador.mia", durable=True)


async def test_sin_la_contrasena_buena_no_entra(vhost):
    with pytest.raises(aiormq.exceptions.ProbableAuthenticationError):
        await conectar("maquetador", vhost, contrasena="la-que-no-es")


async def test_no_entra_en_el_vhost_de_celery():
    exigir_broker()
    # 530 NOT_ALLOWED al abrir la conexión (aiormq lo cuenta como un Connection.Close inesperado)
    with pytest.raises((aiormq.exceptions.ConnectionNotAllowed, aiormq.exceptions.InvalidFrameError)):
        await conectar("maquetador", "/")


async def test_con_otra_ca_no_hay_handshake(vhost, tmp_path):
    from tests.infrastructure.conftest import ca

    otra = ca.crear_ca("Otra CA")
    (tmp_path / "otra.crt").write_bytes(ca.pem_certificado(otra.certificado))
    with pytest.raises((ssl.SSLCertVerificationError, aiormq.exceptions.AMQPConnectionError)):
        await conectar("maquetador", vhost, ssl_context=ssl.create_default_context(cafile=str(tmp_path / "otra.crt")))


async def test_el_5672_en_claro_no_existe(vhost):
    with pytest.raises((ConnectionError, OSError, aiormq.exceptions.AMQPConnectionError)):
        await aio_pika.connect(host=rmq.HOST, port=5672, login="maquetador", password="x", virtualhost=vhost, timeout=3)
```

Sin *broker*: el emisor (incluida la copia de un reintento), la lista de URL (el servicio de metadatos, otro *host*, otro esquema, `..`, un usuario en la URL), qué se reintenta aquí y qué no, y el *use case*:

```python
# maquetador/tests/infrastructure/cola/test_emisor.py
"""Quién puede encargar (módulo 122): el user_id que validó RabbitMQ, sin broker."""

from types import SimpleNamespace

from tests.infrastructure.cola.conftest import Almacen, ajustes, consumidor


def _m(user_id, **cabeceras):
    return SimpleNamespace(user_id=user_id, headers=cabeceras)


def test_solo_los_emisores_permitidos_o_la_copia_de_un_reintento():
    almacen = Almacen()
    try:
        c = consumidor(ajustes("/servicios", almacen, rabbitmq_contrasena="x"))
    finally:
        almacen.servidor.shutdown()
    assert c.emisor(_m("gastos-comandos")) == "gastos-comandos"
    assert c.emisor(_m("gastos-celery")) is None  # autenticado, pero no puede encargar
    assert c.emisor(_m(None)) is None  # sin user_id: no se sabe de quién es
    assert c.emisor(_m("maquetador", **{"x-reintento": 1, "x-emisor": "gastos-comandos"})) == "gastos-comandos"
    assert c.emisor(_m("maquetador")) is None  # el propio maquetador, si no es un reintento, no se encarga nada
    assert c.emisor(_m("maquetador", **{"x-reintento": 1, "x-emisor": "gastos-celery"})) is None
```

```python
# maquetador/tests/infrastructure/entrega/test_subida_por_http.py
"""La subida del PDF (módulo 122): solo a las URL permitidas, y qué fallos se reintentan aquí."""

import httpx
import pytest

from maquetador.domain.exceptions.entrega_no_permitida_exception import EntregaNoPermitidaException
from maquetador.domain.exceptions.subida_fallida_exception import SubidaFallidaException
from maquetador.infrastructure.entrega.subida_por_http import SubidaPorHttp, permitida

BASE = "https://gastos-archivos.s3.eu-west-1.amazonaws.com/informes/"


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",  # el IMDS (SSRF)
        "https://gastos-archivos.s3.eu-west-1.amazonaws.com.evil.com/informes/x.pdf",  # el host, exacto
        "http://gastos-archivos.s3.eu-west-1.amazonaws.com/informes/x.pdf",  # el esquema, también
        "https://gastos-archivos.s3.eu-west-1.amazonaws.com/otra-cosa/x.pdf",  # fuera del prefijo
        "https://gastos-archivos.s3.eu-west-1.amazonaws.com/informes/../tickets/x.pdf",  # ni con «..»
        "https://alguien@gastos-archivos.s3.eu-west-1.amazonaws.com/informes/x.pdf",  # ni con usuario
    ],
)
def test_lo_que_no_es_del_almacenamiento_no_se_permite(url):
    assert not permitida(url, (BASE,))
    with pytest.raises(EntregaNoPermitidaException):
        SubidaPorHttp((BASE,)).subir(url, b"%PDF")


def test_sin_lista_no_se_sube_a_ningun_sitio():
    assert not permitida(BASE + "x.pdf", ())


def _con(respuesta):
    return httpx.Client(transport=httpx.MockTransport(respuesta))


def test_sube_con_el_content_type_de_la_firma():
    vistas = []

    def responder(peticion):
        vistas.append((peticion.method, peticion.headers["content-type"], peticion.content))
        return httpx.Response(200)

    SubidaPorHttp((BASE,), cliente=_con(responder)).subir(BASE + "x.pdf?X-Amz-Signature=abc", b"%PDF-1.7")
    assert vistas == [("PUT", "application/pdf", b"%PDF-1.7")]


@pytest.mark.parametrize(("codigo", "aqui"), [(503, True), (429, True), (403, False), (301, False)])
def test_que_se_reintenta_aqui_y_que_no(codigo, aqui):
    with pytest.raises(SubidaFallidaException) as e:
        SubidaPorHttp((BASE,), cliente=_con(lambda _: httpx.Response(codigo))).subir(BASE + "x.pdf", b"%PDF")
    assert e.value.aqui is aqui


def test_la_red_se_reintenta_aqui():
    def caida(_):
        raise httpx.ConnectError("sin red")

    with pytest.raises(SubidaFallidaException) as e:
        SubidaPorHttp((BASE,), cliente=_con(caida)).subir(BASE + "x.pdf", b"%PDF")
    assert e.value.aqui and "ConnectError" in e.value.motivo
```

```python
# maquetador/tests/application/test_atender_encargo_use_case.py
"""AtenderEncargoUseCase (módulo 122) con fakes: maquetar con el momento del encargo, subir y contar lo subido."""

import hashlib
from datetime import UTC, datetime

from maquetador.application.atender_encargo_use_case.atender_encargo_use_case import AtenderEncargoUseCase
from maquetador.application.atender_encargo_use_case.dtos.atender_encargo_input_dto import AtenderEncargoInputDTO
from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.application.ports.i_subida_de_pdf import ISubidaDePdf
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.conftest import GENERADO


class SubidaFake(ISubidaDePdf):
    def __init__(self):
        self.subidas = []

    def subir(self, url, pdf):
        self.subidas.append((url, pdf))


def test_maquetar_subir_y_contar():
    generador, subida = GeneradorFake(b"%PDF-1.7 x"), SubidaFake()
    caso = AtenderEncargoUseCase(
        maquetar=MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO)), subida=subida
    )
    momento = datetime(2026, 11, 1, 6, 0, 5, tzinfo=UTC)
    entrada = AtenderEncargoInputDTO(
        trabajo_id="t", maquetar=MaquetarInformeInputDTO(datos=datos_de_octubre(), momento=momento), url="u", clave="k"
    )

    entregado = caso.ejecutar(entrada)

    assert subida.subidas == [("u", b"%PDF-1.7 x")]
    assert (entregado.clave, entregado.tamano) == ("k", 10)
    assert entregado.sha256 == hashlib.sha256(b"%PDF-1.7 x").hexdigest()
    [(_, _, generado)] = generador.llamadas
    assert generado == momento and generado.tzinfo == GENERADO.tzinfo  # el del encargo, en la zona del servicio
```

Los tests de RabbitMQ y de la subida del maquetador, en una pasada:

```text
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_un_encargo_se_maqueta_se_sube_y_se_contesta
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_datos_que_no_valen_se_contestan_y_el_encargo_va_a_la_dlq
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_una_url_de_subida_que_no_es_del_almacenamiento_ni_se_pide
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_lo_que_no_se_entiende_va_a_la_dlq_sin_contestar[cambios0-otro tipo]
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_lo_que_no_se_entiende_va_a_la_dlq_sin_contestar[cambios1-una versi\xf3n que no conoce]
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_lo_que_no_se_entiende_va_a_la_dlq_sin_contestar[cambios2-un reply_to que no es de respuestas]
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_lo_que_no_se_entiende_va_a_la_dlq_sin_contestar[cambios3-un trabajo que no es el del correlation_id]
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_un_encargo_caducado_no_se_maqueta
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_una_subida_que_falla_se_reintenta_tras_la_espera_con_ttl
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_agotados_los_reintentos_contesta_que_se_puede_volver_a_encargar
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_un_error_inesperado_devuelve_el_encargo_y_el_delivery_limit_lo_aparta_a_la_dlq
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_el_maquetador_no_puede_encargarse_trabajos
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_el_maquetador_no_puede_leer_las_respuestas_de_django
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_nadie_puede_hacerse_pasar_por_otro_en_el_user_id
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_el_maquetador_no_puede_crear_ni_borrar_colas
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_sin_la_contrasena_buena_no_entra
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_no_entra_en_el_vhost_de_celery
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_con_otra_ca_no_hay_handshake
PASSED tests/infrastructure/cola/test_consumidor_rabbitmq.py::test_el_5672_en_claro_no_existe
PASSED tests/infrastructure/cola/test_emisor.py::test_solo_los_emisores_permitidos_o_la_copia_de_un_reintento
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[http://169.254.169.254/latest/meta-data/]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[https://gastos-archivos.s3.eu-west-1.amazonaws.com.evil.com/informes/x.pdf]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[http://gastos-archivos.s3.eu-west-1.amazonaws.com/informes/x.pdf]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[https://gastos-archivos.s3.eu-west-1.amazonaws.com/otra-cosa/x.pdf]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[https://gastos-archivos.s3.eu-west-1.amazonaws.com/informes/../tickets/x.pdf]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_lo_que_no_es_del_almacenamiento_no_se_permite[https://alguien@gastos-archivos.s3.eu-west-1.amazonaws.com/informes/x.pdf]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_sin_lista_no_se_sube_a_ningun_sitio
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_sube_con_el_content_type_de_la_firma
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_que_se_reintenta_aqui_y_que_no[503-True]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_que_se_reintenta_aqui_y_que_no[429-True]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_que_se_reintenta_aqui_y_que_no[403-False]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_que_se_reintenta_aqui_y_que_no[301-False]
PASSED tests/infrastructure/entrega/test_subida_por_http.py::test_la_red_se_reintenta_aqui
PASSED tests/contratos/test_pact_mensajes.py::test_los_encargos_que_el_maquetador_sabe_atender
PASSED tests/contratos/test_pact_mensajes.py::test_las_respuestas_que_publica_son_las_que_lee_django
```
## 13. El *runbook*

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -171,6 +171,18 @@ La siguiente rotación vuelve de `-b` al nombre sin sufijo. Lo prueba `eventos/t
 
 `infra/kafka/cuotas.sh` (lo lanza `desplegar.sh` después de `kafka-admin`) deja una cuota por usuario: estadísticas lee a 2 MiB/s como mucho, el relay escribe a 2 MiB/s, y cualquier otro principal a 4 MiB/s; ninguno ocupa más del 25 % (50 % el de por defecto) de los hilos del broker. Quien se pasa no recibe un error: el broker le retrasa las respuestas. Si una reconstrucción de estadísticas va lenta, es la cuota (`dc exec kafka … kafka-configs.sh … --describe --entity-type users`); subirla un rato: `infra/kafka/cuotas.sh estadisticas consumer_byte_rate=8388608` (el siguiente despliegue la devuelve a la de la tabla).
 
+## RabbitMQ: usuarios, colas y DLQ (módulo 122)
+
+RabbitMQ habla **solo TLS** (5671, el certificado `rabbitmq` de la CA interna, en `tls/rabbitmq/`): el 5672 no existe, no hay usuario `guest`, ni panel, ni endpoint de Prometheus. Un usuario por proceso, con los permisos de `infra/rabbitmq/definitions.json`: `gastos-celery` (vhost `/`, solo las colas de Celery), `gastos-comandos` (el relay: publica en `maquetador.encargos`), `gastos-respuestas` (`informes-respuestas`: lee `gastos.informes.respuestas`) y `maquetador` (`maquetador-cola`: lee los encargos y contesta). Ninguno puede crear, borrar ni cambiar colas.
+
+- **Contraseñas** (SOPS): `CELERY_RABBITMQ_CONTRASENA`, `RELAY__RABBITMQ_COMANDOS_CONTRASENA`, `RESPUESTAS__RABBITMQ_RESPUESTAS_CONTRASENA` y `MAQUETADOR__MAQUETADOR_RABBITMQ_CONTRASENA` (`plantilla.env`). `desplegar-desde-ssm.sh` las reparte a su `.env` y escribe `rabbitmq/definitions.json` con sus hashes (falta una → no despliega). `desplegar.sh` vuelve a importar las definiciones en cada despliegue: una contraseña nueva vale en el acto para las conexiones **nuevas**; las abiertas siguen hasta que su proceso se recrea en el mismo despliegue.
+- **El primer despliegue** con el 122 empieza con el volumen de RabbitMQ **vacío** (`dc down rabbitmq && docker volume rm <proyecto>_rabbitdata`): el volumen guarda el usuario que creó el broker anterior (`RABBITMQ_USER`, administrador, con acceso a todo `/`), y las definiciones añaden usuarios pero no borran los que ya hay. Con el volumen vacío solo existen los de `definitions.json`, y las colas de Celery se vuelven a crear al arrancar los workers. Las tareas que estuvieran en la cola vieja se pierden (Beat las vuelve a programar; un informe pedido, se pide otra vez). `RABBITMQ_USER` y `RABBITMQ_PASSWORD` sobran: bórralos de SSM si los tienes.
+- **Operar a mano**, desde dentro (sin contraseñas: la cookie de Erlang, solo en 127.0.0.1 del contenedor): `dc exec rabbitmq rabbitmqctl list_queues -p /servicios name messages consumers`, `… list_connections user peer_host ssl`, `… list_permissions -p /servicios`.
+- **Un servicio no conecta**: en su log, `ACCESS_REFUSED` al conectar (contraseña: ¿se desplegó con la nueva?), `access to vhost … refused` (vhost equivocado), `write/read access … refused` (falta un permiso en `definitions.json`), `PRECONDITION_FAILED … user_id` (publica con un `user_id` que no es el suyo: un error de código) o `certificate verify failed` (la CA o el nombre: `rabbitmq`).
+- **La alerta «Hay mensajes en una DLQ de RabbitMQ»**: el motivo está en el log de quien lo apartó (`… a la DLQ: …`, en `maquetador-cola` o en `informes-respuestas`). Un encargo apartado no se pierde para el informe: el maquetador ya contestó `MaquetacionFallida` o el barrido lo reenvía o lo da por fallido (la persona recibe el aviso). Cuántos hay: `dc exec rabbitmq rabbitmqctl list_queues -p /servicios name messages`. Cuando se haya entendido (y arreglado) el motivo, se vacía: `dc exec rabbitmq rabbitmqctl purge_queue -p /servicios maquetador.encargos.dlq`. Reencolar a mano un encargo viejo no sirve: caduca (`x-caduca`); si hace falta, se pide el informe otra vez. Si el maquetador ha estado parado más que `INFORMES_ENCARGO_TIMEOUT`, la DLQ tendrá los encargos que caducaron en la cola en ese rato (`x-death` con `reason: expired`): no hay nada que investigar (el barrido ya los reenvió), se vacía.
+- **Informes colgados**: `INFORMES_ENCARGO_TIMEOUT` (10 min) e `INFORMES_ENCARGO_INTENTOS` (2). En PENDIENTE mucho rato: el relay o RabbitMQ (la alerta del outbox); en ENCARGADO: el maquetador (`dc logs maquetador-cola`) o `informes-respuestas`.
+- **El certificado del broker** caduca como los demás: lo mide Beat en el handshake (`gastos_tls_dias_restantes{certificado="rabbitmq"}`, la misma alerta). Rotar = `subir-certificados.sh` y desplegar: cambia la huella de `.env.rabbitmq` y el broker se recrea (unos segundos sin RabbitMQ: los encargos esperan en el outbox, Celery y los consumidores reconectan).
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
```

Lo que hay que hacer a mano, y que el *runbook* deja escrito:

- **El primer despliegue con el 122 empieza con el volumen de RabbitMQ vacío.** El volumen guarda el usuario que creó el *broker* del 83 (`RABBITMQ_USER`, administrador y con acceso a todo `/`), y las definiciones añaden usuarios pero no borran los que ya hay (🔎 comprobado con `rabbitmq:4.2-alpine`: tras arrancar con `definitions.json`, el usuario anterior sigue ahí). Con el volumen vacío solo existen los de `definitions.json`, y las colas de Celery se vuelven a crear al arrancar los *workers*. Las tareas que estuvieran en la cola vieja se pierden: Beat vuelve a programar las suyas, y un informe pedido se pide otra vez.
- **Operar a mano, desde dentro del contenedor** (`rabbitmqctl`, con la *cookie* de Erlang, solo en 127.0.0.1): sin contraseñas y sin panel.
- **Una DLQ con mensajes**: el motivo está en el *log* de quien lo apartó (`… a la DLQ: …`). Un encargo apartado no se pierde para el informe: el maquetador ya contestó `MaquetacionFallida`, o el barrido lo reenvía o lo da por fallido (y la persona recibe el aviso). Reencolar a mano un encargo viejo no sirve: caduca. Si el maquetador ha estado parado más que `INFORMES_ENCARGO_TIMEOUT`, la DLQ tendrá además los encargos que caducaron en la cola en ese rato (`x-death` con `reason: expired`): no hay nada que investigar (el barrido ya los reenvió), se vacía. Esa alerta salta por una caída, no por un veneno.
- **Un informe colgado**: `PENDIENTE` mucho rato es el *relay* o RabbitMQ; `ENCARGADO`, el maquetador o `informes-respuestas`.

## 14. Arrancarlo todo

El orden importa la primera vez (§2.4). En `dev`, desde la raíz, **antes** de reconstruir el contenedor (después, los hace el `postCreateCommand`; repetirlos no cambia las contraseñas):

```bash
uv run infra/ca/crear.py desarrollo && uv run infra/rabbitmq/definiciones.py desarrollo   # CA, certificados, contraseñas y definiciones
```

Después, **Dev Containers: Rebuild Container** (los reenvíos pasan al 5671 y al 15671, y `rabbitmq` sale de los `runServices`). Y en la terminal del Mac, el *broker* (TLS en `localhost:5671`; el panel en `https://localhost:15671`, con `monitor` y su contraseña de `infra/local/rabbitmq/contrasenas.env`):

```bash
docker compose up -d rabbitmq
```

Las colas, los *exchanges* y los usuarios salen de las definiciones al arrancar, y se quedan en el volumen `rabbitdata`.

Dentro de `dev`, las tres migraciones del módulo (`eventos`, `informes` y `notificaciones`), antes que nada:

```bash
cd backend && uv run python manage.py migrate
```

Y dos líneas en tus `.env`: `INFORMES_MAQUETADOR=cola` en `backend/.env` (o delante de cada orden) y `MAQUETADOR_ENTREGAS` en `maquetador/.env` (§8.1). Después, el *relay*, el consumidor de las respuestas, un *worker* de Celery (las tareas del informe) y el maquetador por la cola, cada uno en su terminal:

```bash
cd backend && uv run python manage.py publicar_eventos                 # eventos a Kafka y encargos a RabbitMQ
cd backend && uv run python manage.py escuchar_respuestas_maquetador   # las respuestas del maquetador
cd backend && uv run celery -A config worker -l info -Q default        # generar_informe (Beat, para el barrido: el del 71)
cd maquetador && uv run python -m maquetador.cola                      # sube los PDF al S3 de desarrollo
```

El *relay* necesita también Kafka (el del 121). Para los tests de RabbitMQ, el mismo *broker* arrancado: sin él, se saltan (y con `RABBITMQ_EXIGIR=1`, fallan). Si tu *broker* no está en `localhost:5671`, o su panel no está en el 15671, los tests los buscan en `RABBITMQ_HOST`, `RABBITMQ_PUERTO` y `RABBITMQ_PANEL_PUERTO`.

## 15. Lo que se comprobó

| Suite | En el *commit* `122` | En `122 ejercicios` |
|---|---|---|
| Backend (`pytest -n 4 --cov`, PostgreSQL y Redis locales, Kafka y RabbitMQ de desarrollo, `KAFKA_EXIGIR=1` y `RABBITMQ_EXIGIR=1`) | **2488 passed**, 3 skipped | **2493 passed**, 3 skipped |
| Backend `ruff` / `lint-imports` / `makemigrations --check` | limpio / 30 contratos / sin cambios | igual |
| Backend `spectacular --validate --fail-on-warn` | `schema.yml` con el tipo `informe_fallido` (+4 líneas, en el *commit*) | sin diferencias |
| Backend `check --deploy` (variables del CI) | sin avisos; sin `CELERY_RABBITMQ_CONTRASENA`, `ImproperlyConfigured` (un test) | igual |
| Pact (los dos lados) + `git diff contratos/pacts` | verde, sin diferencias | verde; el *pact* del encargo cambia en el *commit* (versión 2) |
| `contratos/generar.sh` + `git diff`; `buf lint`, `format` y `breaking` | sin diferencias; en verde | igual (un campo nuevo: `breaking` en verde) |
| Maquetador `pytest` (con RabbitMQ) / `ruff` / `lint-imports` | **146 passed** / limpio / 5 contratos | **153 passed** |
| Estadísticas `pytest` (con Kafka) | 160 passed (sin cambios) | igual |
| `shellcheck infra/*.sh infra/aws/*.sh` | limpio | limpio |

Los 3 *skipped* del *backend* son los de los *cassettes* sin grabar. Ninguno es de RabbitMQ.

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **Celery publica siempre en el *exchange* por defecto** (`amq.default`): sin `write` en él, `ACCESS_REFUSED` al encolar. De ahí su *vhost* propio (§0, §3.1).
- **Las imágenes oficiales traen `rabbitmq_prometheus` abierto** en el 15692, sin autenticación (§2.2).
- **El nodo se llama como el *hostname***: sin nombre fijo, recrear el contenedor deja las colas en otro directorio (§2.4).
- **El *healthcheck* como *root*** puede crear la *cookie* de Erlang antes que el *broker*, que entonces no arranca (§2.4).
- **Con definiciones, no hay `guest`** ni *vhost* por defecto; **una declaración pasiva necesita algún permiso** sobre ese nombre; **`monitor` necesita una entrada de permisos** en un *vhost* para verlo en el panel (§3.1).
- **py-amqp**: `ssl=True` confía en las CA del sistema, y con un `context` deja `check_hostname` en `None` (§4.1).
- **kombu**: `expiration` en segundos; `close()` deja la conexión cerrada para siempre (`collect()` no); un `confirm_select()` a mano no hace esperar a `publish()` (§4.1, §5.3).
- **`rabbitmqctl -q import_definitions`** leyendo de la entrada estándar se queda colgado; sin `-q`, no (§12.1).
- **Los PDF de WeasyPrint no son deterministas** byte a byte: la idempotencia es por clave (§0).
- **boto3 firma con el *endpoint* global de S3** (§6.5).
- **`reject(requeue=True)` y no `nack`**: con `delivery-limit` 5, el encargo se entrega seis veces y va a la DLQ al fallar la sexta, en `rabbitmq:4.2` y en la 4.3; con `nack`, en la 4.3 gira sin fin (§8.5).
- **Un encargo que caduca en la cola va a la DLQ** (`x-death` con `reason: expired`), no se borra (§0, §13).
- **Una respuesta cuyo PDF ya sustituyó otra subida** se descarta y vale la siguiente, sin `FALLIDO` (el test de §12.5).
- **Desde otro contenedor**, el 5672, el 15672, el 15692, el 25672 y el 4369 dan `ConnectionRefusedError` (§10.5).

**Sin comprobar aquí:**

- **Nada contra AWS**: ni `subir-secretos.sh` ni una URL prefirmada contra el S3 de verdad (solo su forma, generada sin red), ni el 307 del *endpoint* global con un *bucket* recién creado (§6.5, de la documentación de S3). `desplegar-desde-ssm.sh`, sí, con un `aws` falso (§10.3).
- **Las imágenes de producción**: no se reconstruyeron la de Django ni la del maquetador (con aio-pika). `maquetador-cola`, `informes-respuestas` y el *relay* de producción no se levantaron como contenedores (sí como procesos en los tests, contra el *broker* de desarrollo). El *broker* de producción, sí (§10.5).
- **El camino entero con el S3 de desarrollo**: en los tests, la subida va a un servidor HTTP de prueba, y Django lee con un almacenamiento en memoria.
- **El documento AsyncAPI**, solo como YAML válido con sus `$ref` internas: no se pasó por su validador.
- **El Dev Container real, el CI en GitHub y la alerta en Grafana.**

## 16. Qué cambiaría en una empresa

La tabla del §0 lo resume. En concreto:

- **Un clúster de tres nodos o más**, gestionado (Amazon MQ para RabbitMQ, CloudAMQP) o con el *RabbitMQ Cluster Operator* en Kubernetes. Con un solo nodo, las *quorum queues* no replican: aportan el `delivery-limit` y la política, no la tolerancia a fallos.
- **El *dead-lettering at-least-once*** de las *quorum queues* (`dead-letter-strategy: at-least-once`, con `overflow: reject-publish`): por defecto, un mensaje que va a la DLQ se publica sin *confirm*, y si la DLQ no lo acepta, se pierde.
- **Usuarios, permisos y colas como recursos de la plataforma**: el *Messaging Topology Operator* (`User`, `Permission`, `Queue`, `Policy`) o el Terraform del proveedor. Es lo que hace `definitions.json`, como parte de la infraestructura.
- **Identidad sin contraseñas**: certificados de cliente (`EXTERNAL`) emitidos y rotados por cert-manager o una *service mesh*, o el *plugin* de OAuth 2.0 de RabbitMQ (JWT con *scopes* como permisos), contra el *identity provider* de la empresa.
- **Contratos con un catálogo**: los AsyncAPI de todos los servicios en un portal y un **Pact Broker** con `can-i-deploy`, porque cada servicio vive en su repositorio.
- **Firmar los mensajes que cruzan fronteras** (otra organización, un *broker* compartido): el ejercicio 1.

---

## ✅ Resultado del módulo

Django **encarga** el PDF del informe al maquetador por una cola de RabbitMQ y sigue con lo suyo: un ***command*** punto a punto con su respuesta, la forma de *asynchronous request-reply* que conviene entre servicios propios con un *broker* común (el navegador sigue con el 202 + `Location` del 78). El encargo sale por el ***transactional outbox***, generalizado con un destino por mensaje y un *adapter* de `IBroker` por destino en el mismo *relay* (Kafka para los eventos, RabbitMQ para los comandos, cada uno con su lote y su espera), con ***publisher confirms***, `mandatory` y `user_id`. El informe es el ***process manager*** (`PENDIENTE → ENCARGADO → LISTO | FALLIDO`): `EncargarInformeUseCase` guarda el estado y el encargo en la misma transacción, `RecibirMaquetacionUseCase` es el ***inbox*** que se queda con la primera respuesta del trabajo en curso y comprueba el PDF de verdad, el barrido de Beat es el ***saga timeout*** (reenviar o dar por fallido) y `FALLIDO` compensa (borra lo subido, libera la reserva de la coordinadora y avisa). La respuesta vuelve a una cola **duradera** de Django (`reply_to`, con el `correlation_id` del trabajo) y el maquetador contesta **antes** del *ack*: *at-least-once* con consumidores idempotentes en los dos lados, y sin *outbox* en el maquetador, que no guarda nada propio. El PDF no viaja por la cola (***claim check***): el maquetador lo sube a una URL prefirmada del bucket de Django (una ***valet key*** para una clave y un `Content-Type`), solo si está en `MAQUETADOR_ENTREGAS` (contra SSRF). Con ***quorum queues***, *retries* con TTL y *dead-letter exchange* (5 s, 30 s, 5 min), `delivery-limit` 5, DLQ medidas por cada servicio con alerta, *prefetch*, y contratos en Protobuf (JSON canónico), AsyncAPI 3.0 y Pact de mensajes en las dos direcciones. RabbitMQ tiene **identidad**: solo TLS 1.3 con el certificado `rabbitmq` de la CA del 120 (sin 5672), SASL PLAIN con **un usuario por proceso** y permisos `configure`/`write`/`read` mínimos (`configure ^$` para todos los servicios), Celery en su propio *vhost* (el *exchange* por defecto llega a cualquier cola), `user_id` validado por el *broker*, la topología y los usuarios como código (`definitions.json` con los *hashes* que pone `definiciones.py`), sin `guest`, sin el *plugin* de Prometheus abierto, con nombre de nodo fijo y Erlang en *loopback*. Cada contraseña llega solo a su contenedor (`.env.relay`, `.env.respuestas`, `.env.maquetador`). **2488 tests** del *backend* y **146** del maquetador en verde, con ataques contra un *broker* de verdad que el CI no deja saltarse (`RABBITMQ_EXIGIR=1`).

## ❌ Errores típicos

- **Encargar trabajo con Celery entre servicios** (`send_task` con el nombre de una función del otro): es compartir código; un renombrado rompe al otro sin aviso. Entre servicios, mensajes con contrato.
- **Usar Kafka para encargar trabajo** "porque ya lo tenemos": sin *ack* por mensaje, con *head-of-line blocking* por partición, sin esperas por mensaje ni DLQ de fábrica, y con los datos del encargo retenidos en el *log*.
- **El RPC del tutorial entre servicios** (cola temporal exclusiva y quien encarga esperando): es síncrono con más piezas, y si quien espera muere, la respuesta se pierde.
- **Guardar el estado y publicar por separado** (el *dual write*): un `PENDIENTE` sin encargo, o un encargo para nadie. *Outbox*.
- **Publicar sin *publisher confirms***, o sin `mandatory`: un mensaje que no llegó, o que no llegó a ninguna cola, se da por publicado.
- **Hacer el *ack* antes de contestar**: una caída entre los dos deja el encargo atendido y sin respuesta.
- **Un consumidor que no es idempotente**: RabbitMQ entrega al menos una vez, y la segunda respuesta regenera, borra o manda otro email.
- **Fiarse de lo que dice la respuesta** (la clave, el tamaño): se comprueba lo que hay en el almacenamiento, en la clave que decidió quien encargó. Y al revés, **dar por fallida una respuesta buena porque el PDF cambió**: si el trabajo se repitió, otra subida lo sustituyó, y su respuesta viene detrás.
- **Meter el PDF en el mensaje**: el *broker* no es un almacén de archivos (y la DLQ guardaría PDF). *Claim check*.
- **Pedir cualquier URL que llegue en un mensaje**: SSRF. Una lista de prefijos, comparando esquema y *host* exactos, sin redirecciones.
- **`reject(requeue=True)` para lo que nunca saldrá**: el mensaje vuelve al instante, en bucle. Lo que no se entiende, a la DLQ; lo transitorio, a una cola de espera.
- **Una cola sin *dead-letter exchange***: `reject(requeue=False)` la **borra** (el Pruébalo).
- **Sin `delivery-limit`**: un mensaje que tumba al consumidor gira para siempre. Y lo mismo con `nack(requeue=True)` desde RabbitMQ 4.3, que no cuenta para el límite: `reject(requeue=True)`.
- **Una DLQ sin alerta**: se llena en silencio. Y una DLQ que se vacía sin mirar el motivo.
- **Devolver a la cola un mensaje por un error transitorio** (la base de datos caída): cada devolución cuenta para el `delivery-limit`, y acaba en la DLQ un mensaje bueno. Reintentar en el proceso.
- **Un encargo sin *timeout***: si la respuesta no llega, el proceso se queda en curso para siempre.
- **El `guest` de fábrica, o un usuario para todo**: cualquiera que llegue al *broker* hace lo que quiera, y no se sabe quién hizo qué.
- **Dar `configure` a los servicios** "para que declaren sus colas": pueden borrar las de otros, o crear una sin su DLX. La topología es infraestructura.
- **Celery y los servicios en el mismo *vhost***: el `write` de Celery en `amq.default` llega a cualquier cola.
- **AMQP en claro "porque es la red interna"**, o TLS con las CA del sistema y sin comprobar el nombre (py-amqp no lo comprueba con un `context` si no se le dice).
- **No poner `user_id`**, o no comprobarlo al consumir: cualquiera con `write` en la cola se hace pasar por otro.
- **Dejar `rabbitmq_prometheus` como viene en la imagen**: un *endpoint* sin autenticación con nombres de colas, usuarios y conexiones.
- **Un nodo sin nombre fijo en un contenedor**: al recrearlo, las colas "desaparecen".
- **Tests del *broker* que se saltan en el CI**: sin *broker*, los de ataque no prueban nada y el CI sale verde. `RABBITMQ_EXIGIR=1`.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada pregunta que queda abierta en cuanto los servicios hablan por una cola: **¿y si un mensaje tiene que valer fuera del *broker*?**, **¿cómo se reintenta sin inundar a quien vuelve, y hasta cuándo?** y **¿cómo cambio el mensaje sin parar a nadie?**

1. **Encargos firmados con JWS.** Haz que Django pueda firmar cada encargo con la clave de `gastos-backend` (la del 119) y que el maquetador lo compruebe con su JWKS, **además** del `user_id`. La firma va en una cabecera (`x-firma`), separada del cuerpo, y tiene que atar el cuerpo **y** el mensaje (el trabajo, el `message_id`, el tipo y la caducidad). Prueba que un cuerpo cambiado, la firma de otro mensaje, otra clave, otro `kid`, otro emisor, una firma caducada y un encargo sin firma (si se exige) no se atienden. ¿Por qué no basta con firmar el cuerpo? ¿Qué pasa con el orden de las claves del JSON entre el *outbox* y el *broker*? ¿Cuándo merece la pena firmar, y cuándo basta con el *broker*?
2. **La saga de *timeout*, completa.** El barrido reenvía con la misma espera y da por fallido tras dos envíos. Haz que cada reintento espere **más** que el anterior (un factor: 10 min, 20, 40…) y que la saga entera tenga un **plazo** desde el primer envío, pasado el cual es `FALLIDO` aunque queden intentos. El encargo tiene que caducar a la vez que su espera. Pruébalo con el reloj (`time_machine`) sobre la tarea de Beat de verdad: ¿a qué minutos reenvía, con qué `expiration`, y cuándo da por fallido?
3. **Un consumidor de la versión N y N-1.** La caducidad del encargo va en una cabecera (`x-caduca`). Pásala al cuerpo (un campo nuevo, `atender_antes_de`) como versión 2 del esquema, sin romper los encargos de la versión 1 que estén esperando en una cola cuando despliegues. ¿En qué orden se despliegan el productor y el consumidor? ¿Cuándo se puede dejar de mandar la cabecera? ¿Qué hace el maquetador con una versión que no conoce?

<details>
<summary>Solución</summary>

### 1. Encargos firmados con JWS

**Qué se firma.** No el cuerpo tal cual, sino un JWS compacto (RS256, con el `kid` de la clave de `gastos-backend`) cuyos *claims* son el **SHA-256 del cuerpo** y lo que lo ata a **ese** mensaje: `sub` = el trabajo (`correlation_id`), `mid` = el `message_id`, `typ` = el tipo del contrato, y `iat`/`exp`. Firmar solo el cuerpo dejaría pegar una firma buena a otro mensaje con el mismo cuerpo (otro intento, otro `reply_to`). Y `typ: gastos-encargo+jwt` en la cabecera del JWS, para que no se confunda con un *token* de acceso de la misma clave (la regla del 119).

**La forma canónica.** El *outbox* guarda el cuerpo en un `jsonb`, y PostgreSQL **no conserva el orden de las claves**: los bytes que publica el *relay* no son los que vio quien firmó. Por eso se firma el SHA-256 de la forma canónica (claves ordenadas, sin espacios), que es la misma a los dos lados.

Los ajustes (con los del ejercicio 2):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -675,6 +675,14 @@ MAQUETADOR_AUDIENCIA = env("MAQUETADOR_AUDIENCIA", default="https://maquetador.g
 # (su `expiration`): el maquetador no gasta CPU en uno que Django ya ha reenviado
 INFORMES_ENCARGO_TIMEOUT = env.float("INFORMES_ENCARGO_TIMEOUT", default=600.0)
 INFORMES_ENCARGO_INTENTOS = env.int("INFORMES_ENCARGO_INTENTOS", default=2)
+# Ejercicio 1 del 122: firmar cada encargo (un JWS en la cabecera x-firma, con la clave de gastos-backend del 119) para
+# que el maquetador lo compruebe con el JWKS de gastos-backend, además de fiarse del broker
+INFORMES_FIRMAR_ENCARGOS = env.bool("INFORMES_FIRMAR_ENCARGOS", default=False)
+# Ejercicio 2 del 122, la saga de timeout completa: cada reintento espera `FACTOR` veces más que el anterior (con 2:
+# 10 min, 20, 40…) y la saga entera tiene un plazo desde el primer envío (6 h; vacío, sin plazo). Con los valores de
+# arriba (2 intentos, factor 1) es el barrido del módulo
+INFORMES_ENCARGO_FACTOR = env.float("INFORMES_ENCARGO_FACTOR", default=1.0)
+INFORMES_ENCARGO_PLAZO = env.float("INFORMES_ENCARGO_PLAZO", default=6 * 3600) or None
 
 # ── Informes: la sección de estadísticas (módulo 119) ──
 # El servicio de estadísticas, por REST y con el token de gastos-backend (el endpoint interno, no el de la SPA). Sin URL,
```

La firma, en Django, y el *adapter* del *outbox* que la añade:

```python
# informes/infrastructure/cola/firma.py — ejercicio 1 del 122: los encargos, firmados (JWS en una cabecera)
#
# El módulo confía en el broker autenticado (user_id validado por RabbitMQ). Firmar añade lo que el broker no da: que
# el encargo se pueda comprobar FUERA del broker y DESPUÉS (un mensaje guardado y reprocesado semanas más tarde, uno
# que cruza a un broker de otra organización, una auditoría que quiere no repudio) y que ni quien administra el broker
# pueda fabricarlo. Cuesta una clave por emisor y su JWKS en cada consumidor, y un mensaje más grande.
#
# La firma va SEPARADA del cuerpo, en la cabecera x-firma: un JWS compacto (RS256, con la clave de gastos-backend del
# 119 y su kid) cuyo contenido no es el cuerpo, sino su SHA-256 y lo que lo ata a ESE mensaje: el trabajo
# (correlation_id), el message_id, el tipo y la caducidad. El cuerpo se resume en su forma canónica (claves ordenadas,
# sin espacios): el outbox lo guarda en un jsonb, que no conserva el orden de las claves, así que los bytes que publica
# el relay no son los que vio quien firmó; la forma canónica sí es la misma.
import hashlib
import json
from datetime import datetime

import jwt

from core.infrastructure.identidad.claves_de_servicio import jwk_publica

TIPO = "gastos-encargo+jwt"
CABECERA = "x-firma"


def canonico(cuerpo: dict) -> bytes:
    return json.dumps(cuerpo, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def firmar(
    cuerpo: dict, propiedades: dict, tipo: str, *, clave: str, emisor: str, ahora: datetime, caduca: datetime
) -> str:
    claims = {
        "iss": emisor,
        "sub": propiedades["correlation_id"],
        "mid": propiedades["message_id"],
        "typ": tipo,
        "sha256": hashlib.sha256(canonico(cuerpo)).hexdigest(),
        "iat": int(ahora.timestamp()),
        "exp": int(caduca.timestamp()),
    }
    return jwt.encode(claims, clave, algorithm="RS256", headers={"typ": TIPO, "kid": jwk_publica(clave)["kid"]})
```

```diff
diff --git a/backend/informes/infrastructure/cola/encargos_por_outbox.py b/backend/informes/infrastructure/cola/encargos_por_outbox.py
index aadedee..77e4bba 100644
--- a/backend/informes/infrastructure/cola/encargos_por_outbox.py
+++ b/backend/informes/infrastructure/cola/encargos_por_outbox.py
@@ -9,16 +9,23 @@ from eventos.domain.enums.destino import Destino
 from eventos.domain.vo.mensaje import Mensaje
 from informes.application.ports.i_encargos_de_maquetacion import IEncargosDeMaquetacion
 from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion
-from informes.infrastructure.cola import mensajes
+from informes.infrastructure.cola import firma, mensajes
 from informes.infrastructure.cola.nombres import CLAVE_ENCARGOS, EXCHANGE_ENCARGOS
 
 
 class EncargosPorOutbox(IEncargosDeMaquetacion):
-    def __init__(self, outbox: IOutbox):
-        self.outbox = outbox
+    def __init__(self, outbox: IOutbox, *, firma_con: tuple[str, str] | None = None):
+        """`firma_con` (ejercicio 1): (emisor, clave privada en PEM) para firmar cada encargo; None, sin firma."""
+        self.outbox, self.firma_con = outbox, firma_con
 
     def encargar(self, encargo: EncargoDeMaquetacion) -> None:
         cuerpo, propiedades = mensajes.encargo(encargo)
+        if self.firma_con is not None:
+            emisor, clave = self.firma_con
+            propiedades["headers"][firma.CABECERA] = firma.firmar(
+                cuerpo, propiedades, mensajes.ENCARGO, clave=clave, emisor=emisor,
+                ahora=encargo.generado_en, caduca=encargo.caduca_en,
+            )  # fmt: skip
         self.outbox.comando(
             Mensaje(EXCHANGE_ENCARGOS, CLAVE_ENCARGOS, mensajes.ENCARGO, cuerpo, Destino.RABBITMQ, propiedades)
         )
```

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index e25a15e..2506966 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -118,11 +118,20 @@ def generar_informe() -> IGenerarInformeUseCase:
 
 # ── El informe por la cola (módulo 122): encargar, recibir, confirmar y barrer ──
 def _encargador() -> Encargador:
-    return Encargador(entregas=EntregasEnElAlmacen(), reloj=RelojDjango(), timeout=settings.INFORMES_ENCARGO_TIMEOUT)
+    return Encargador(
+        entregas=EntregasEnElAlmacen(),
+        reloj=RelojDjango(),
+        timeout=settings.INFORMES_ENCARGO_TIMEOUT,
+        factor=settings.INFORMES_ENCARGO_FACTOR,  # ejercicio 2
+    )
 
 
 def _encargos() -> EncargosPorOutbox:
-    return EncargosPorOutbox(eventos.outbox())
+    # Ejercicio 1: con INFORMES_FIRMAR_ENCARGOS, cada encargo lleva su JWS (la clave de gastos-backend del 119)
+    firma_con = None
+    if settings.INFORMES_FIRMAR_ENCARGOS:
+        firma_con = (settings.CLIENTE_DE_SERVICIO["client_id"], settings.CLIENTE_DE_SERVICIO["clave"])
+    return EncargosPorOutbox(eventos.outbox(), firma_con=firma_con)
 
 
 def encargar_informe() -> IEncargarInformeUseCase:
@@ -168,6 +177,8 @@ def barrer_encargos() -> IBarrerEncargosUseCase:
         timeout=settings.INFORMES_ENCARGO_TIMEOUT,
         intentos=settings.INFORMES_ENCARGO_INTENTOS,
         estadisticas=estadisticas(),
+        factor=settings.INFORMES_ENCARGO_FACTOR,  # ejercicio 2: la saga completa
+        plazo=settings.INFORMES_ENCARGO_PLAZO,
     )
 
 
```

En el maquetador, el JWKS de `gastos-backend` (el `gastos-backend.jwks.json` del 119: solo claves públicas), si se exige la firma y qué emisores valen:

```diff
diff --git a/maquetador/maquetador/ajustes.py b/maquetador/maquetador/ajustes.py
--- a/maquetador/maquetador/ajustes.py
+++ b/maquetador/maquetador/ajustes.py
@@ -73,6 +73,13 @@ class Ajustes(BaseSettings):
     # Cuántos encargos sin ack a la vez (prefetch): los que puede maquetar a la vez, uno por proceso del pool. Más
     # sería quitárselos a otra réplica para tenerlos esperando aquí
     prefetch: int | None = None  # None: `procesos`
+    # Ejercicio 1: el JWKS de quien firma los encargos (las públicas de gastos-backend). Con él, una firma que llega se
+    # comprueba; con exigir_firma, además, un encargo sin firma no se atiende
+    firmantes: Path | None = None
+    exigir_firma: bool = False
+    # Quién firma (el `iss` del JWS): la identidad de servicio de Django (su cliente OAuth del 119), no su usuario de
+    # RabbitMQ: la firma vale fuera del broker
+    emisores_de_firma: frozenset[str] = frozenset({"gastos-backend"})
 
     @field_validator("direccion_salud")
     @classmethod
```

```diff
diff --git a/maquetador/.env.example b/maquetador/.env.example
index 124275a..f8842c7 100644
--- a/maquetador/.env.example
+++ b/maquetador/.env.example
@@ -13,3 +13,6 @@ MAQUETADOR_REFLECTION=true
 # en infra/local/rabbitmq/maquetador.env (uv run infra/rabbitmq/definiciones.py desarrollo), que lee el consumidor.
 # Sube los PDF solo al S3 de desarrollo (compose.yaml), al prefijo de los informes del bucket de Django
 MAQUETADOR_ENTREGAS=["http://localhost:9000/gastos/informes/"]
+# Ejercicio 1 del 122: comprobar la firma de los encargos con el JWKS de gastos-backend (el del 119)
+# MAQUETADOR_FIRMANTES=../backend/gastos-backend.jwks.json
+# MAQUETADOR_EXIGIR_FIRMA=true
```

```python
# maquetador/infrastructure/security/firma_de_encargos.py — ejercicio 1 del 122: comprobar la firma de un encargo
#
# El JWS de la cabecera x-firma (lo pone Django: backend/informes/infrastructure/cola/firma.py), comprobado con el JWKS
# de quien encarga (MAQUETADOR_FIRMANTES: las claves PÚBLICAS de gastos-backend, el gastos-backend.jwks.json del 119).
# No sustituye a lo que comprueba el broker (el user_id): lo completa. Una firma vale fuera del broker y después de él.
import hashlib
import json
from pathlib import Path

import jwt

TIPO = "gastos-encargo+jwt"
CABECERA = "x-firma"


class FirmaNoValidaException(ValueError):
    """Sin firma (si se exige), con una que no es de un firmante conocido o que no es de ESTE mensaje: a la DLQ."""


def canonico(cuerpo: bytes) -> bytes:
    """La misma forma que firma Django: claves ordenadas, sin espacios (el orden de los bytes publicados no importa)."""
    return json.dumps(json.loads(cuerpo), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class VerificadorDeFirmas:
    def __init__(self, jwks: dict, *, emisores: frozenset[str]):
        self.claves = {k.key_id: k for k in jwt.PyJWKSet.from_dict(jwks).keys}
        self.emisores = emisores

    @classmethod
    def desde_archivo(cls, ruta: Path, *, emisores: frozenset[str]) -> "VerificadorDeFirmas":
        return cls(json.loads(ruta.read_text()), emisores=emisores)

    def comprobar(self, firma: str | None, cuerpo: bytes, *, tipo: str, correlation_id: str, message_id: str):
        """La caducidad (`exp`) la comprueba PyJWT con el reloj de la máquina, con 5 s de margen."""
        if not firma:
            raise FirmaNoValidaException("sin firma")
        try:
            cabecera = jwt.get_unverified_header(firma)
            if cabecera.get("typ") != TIPO:
                raise FirmaNoValidaException(f"typ {cabecera.get('typ')!r}")
            clave = self.claves.get(cabecera.get("kid"))
            if clave is None:
                raise FirmaNoValidaException(f"kid {cabecera.get('kid')!r} desconocido")
            claims = jwt.decode(
                firma, clave.key, algorithms=["RS256"], options={"require": ["iss", "sub", "mid", "sha256", "exp"]},
                leeway=5,
            )  # fmt: skip
        except jwt.PyJWTError as e:
            raise FirmaNoValidaException(type(e).__name__) from None
        if claims["iss"] not in self.emisores:
            raise FirmaNoValidaException(f"emisor {claims['iss']!r}")
        # Que sea la firma de ESTE mensaje: un JWS bueno copiado a otro encargo (otro trabajo, otro cuerpo) no vale
        if (claims["sub"], claims["mid"], claims.get("typ")) != (correlation_id, message_id, tipo):
            raise FirmaNoValidaException("la firma es de otro mensaje")
        if claims["sha256"] != hashlib.sha256(canonico(cuerpo)).hexdigest():
            raise FirmaNoValidaException("el cuerpo no es el que se firmó")
```

El consumidor comprueba la firma justo después de quién lo manda y qué tipo es (y, con el ejercicio 3, la caducidad sale del cuerpo o de la cabecera según la versión):

```diff
diff --git a/maquetador/maquetador/infrastructure/cola/consumidor.py b/maquetador/maquetador/infrastructure/cola/consumidor.py
--- a/maquetador/maquetador/infrastructure/cola/consumidor.py
+++ b/maquetador/maquetador/infrastructure/cola/consumidor.py
@@ -38,6 +38,7 @@ from maquetador.domain.exceptions.entrega_no_permitida_exception import EntregaN
 from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException
 from maquetador.domain.exceptions.subida_fallida_exception import SubidaFallidaException
 from maquetador.infrastructure.cola import mensajes
+from maquetador.infrastructure.security.firma_de_encargos import CABECERA, FirmaNoValidaException, VerificadorDeFirmas
 
 logger = logging.getLogger(__name__)
 tracer = trace.get_tracer("maquetador.cola")
@@ -69,6 +70,11 @@ class ConsumidorDeEncargos:
         self.a, self.atender, self.ahora = a, atender, ahora
         self.conexion = self.canal = self.cola = self.respuestas = self.reintentos = None
         self.en_dlq: int | None = None
+        self.firmas = (  # ejercicio 1
+            VerificadorDeFirmas.desde_archivo(a.firmantes, emisores=a.emisores_de_firma)
+            if a.firmantes is not None
+            else None
+        )
 
     # ── Conexión ──
     async def conectar(self) -> None:
@@ -149,16 +155,19 @@ class ConsumidorDeEncargos:
             return await self._a_la_dlq(m, f"publicado por {m.user_id!r}, que no puede encargar")
         if m.type != mensajes.ENCARGO:
             return await self._a_la_dlq(m, f"tipo {m.type!r}")
-        if str(cabeceras.get("x-version-esquema", "")) not in mensajes.VERSIONES:
+        if (motivo := self._firma(m)) is not None:  # ejercicio 1
+            return await self._a_la_dlq(m, motivo)
+        version = str(cabeceras.get("x-version-esquema", ""))
+        if version not in mensajes.VERSIONES:
             return await self._a_la_dlq(m, f"versión del esquema {cabeceras.get('x-version-esquema')!r}")
-        if (caduca := cabeceras.get("x-caduca")) and self.ahora() > datetime.fromisoformat(str(caduca)):
-            return await self._a_la_dlq(m, "caducado: quien lo encargó ya lo habrá reenviado o dado por fallido")
         if m.reply_to not in self.a.responder_a:
             return await self._a_la_dlq(m, f"reply_to {m.reply_to!r} no permitido")
         try:
             encargo = mensajes.leer_encargo(m.body, m.correlation_id)
         except mensajes.MensajeNoValidoException as e:
             return await self._a_la_dlq(m, str(e))
+        if (caduca := mensajes.caduca(encargo, version, cabeceras)) and self.ahora() > caduca:
+            return await self._a_la_dlq(m, "caducado: quien lo encargó ya lo habrá reenviado o dado por fallido")
         try:
             entrada = mensajes.a_atender(encargo)
             # El use case es síncrono y espera a su proceso del pool: en un hilo, para no parar el event loop
@@ -188,6 +197,19 @@ class ConsumidorDeEncargos:
             return str(original)  # una copia de un reintento: la publicó este servicio
         return None
 
+    def _firma(self, m: AbstractIncomingMessage) -> str | None:
+        """Ejercicio 1: None si la firma vale (o no se pide ni llega); si no, el motivo."""
+        firma = (m.headers or {}).get(CABECERA)
+        if firma is None and not self.a.exigir_firma:
+            return None
+        if self.firmas is None:
+            return "hay que comprobar la firma y no hay MAQUETADOR_FIRMANTES"
+        try:
+            self.firmas.comprobar(firma, m.body, tipo=m.type, correlation_id=m.correlation_id, message_id=m.message_id)
+        except FirmaNoValidaException as e:
+            return f"firma: {e}"
+        return None
+
     async def _contestar(self, m: AbstractIncomingMessage, tipo: str, cuerpo: bytes) -> None:
         cabeceras = {"x-version-esquema": "1"}
         propagate.inject(cabeceras)
```

Los tests, en los dos lados: en Django, el JWS de la fila del *outbox* (leída del `jsonb`) se verifica con la pública; en el maquetador, cada forma de romperla y, contra RabbitMQ, sin firma exigida → DLQ, la buena → maquetado, y la buena pegada a otro encargo → DLQ:

```python
# backend/informes/tests/infrastructure/cola/test_ejercicio_122_firma.py
"""Ejercicio 1 del 122, del lado de Django: con INFORMES_FIRMAR_ENCARGOS, cada encargo lleva en x-firma un JWS de
gastos-backend que ata el cuerpo (su forma canónica: sobrevive al jsonb del outbox) y el mensaje. Lo comprueba el
maquetador (maquetador/tests/infrastructure/cola/test_ejercicio_122_firma.py)."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from django.conf import settings

from core.infrastructure.identidad.claves_de_servicio import jwk_publica
from eventos.infrastructure import container as eventos
from eventos.models import EventoPendiente
from informes.domain.read_models.datos_del_informe import DatosDelInforme, ResumenDelInforme
from informes.domain.vo.encargo_de_maquetacion import EncargoDeMaquetacion, Entrega
from informes.infrastructure.cola import firma
from informes.infrastructure.cola.encargos_por_outbox import EncargosPorOutbox

AHORA = datetime.now(UTC)


@pytest.mark.django_db(transaction=True)
def test_el_encargo_firmado_se_comprueba_con_la_publica_de_gastos_backend():
    from django.db import transaction

    clave = settings.CLIENTE_DE_SERVICIO["clave"]
    datos = DatosDelInforme("Casa", ResumenDelInforme(AHORA.date().replace(day=1), 0, 0, 0, None, (), ()), ())
    trabajo = "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"
    e = EncargoDeMaquetacion(trabajo, 1, datos, AHORA, Entrega("https://s3/x", "k"), AHORA + timedelta(minutes=10))
    EventoPendiente.objects.all().delete()
    with transaction.atomic():
        EncargosPorOutbox(eventos.outbox(), firma_con=("gastos-backend", clave)).encargar(e)

    fila = EventoPendiente.objects.get()  # leído del jsonb: otro orden de claves que el que se firmó
    jws = fila.propiedades["headers"][firma.CABECERA]
    publica = jwt.PyJWK(jwk_publica(clave)).key
    claims = jwt.decode(jws, publica, algorithms=["RS256"])
    assert jwt.get_unverified_header(jws) == {
        "alg": "RS256",
        "typ": "gastos-encargo+jwt",
        "kid": jwk_publica(clave)["kid"],
    }
    assert (claims["iss"], claims["sub"], claims["mid"]) == ("gastos-backend", trabajo, f"{trabajo}.1")
    publicado = json.dumps(fila.valor, separators=(",", ":")).encode()  # lo que publica el relay
    canon = json.dumps(json.loads(publicado), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert claims["sha256"] == hashlib.sha256(canon).hexdigest()
    EventoPendiente.objects.all().delete()


def test_sin_el_ajuste_no_se_firma():
    from informes.infrastructure import container

    assert settings.INFORMES_FIRMAR_ENCARGOS is False and container._encargos().firma_con is None
```

```python
# maquetador/tests/infrastructure/cola/test_ejercicio_122_firma.py
"""Ejercicio 1 del 122: encargos firmados (JWS en la cabecera x-firma) y comprobados con el JWKS de quien encarga,
además de lo que comprueba el broker. Contra RabbitMQ de verdad."""

import hashlib
import json
import time

import jwt
import pytest

from maquetador.infrastructure.cola import mensajes
from maquetador.infrastructure.security.firma_de_encargos import (
    FirmaNoValidaException,
    VerificadorDeFirmas,
    canonico,
)
from tests.infrastructure.cola.conftest import encargo, mensaje
from tests.infrastructure.cola.test_consumidor_rabbitmq import atender, terminar
from tests.infrastructure.conftest import CLAVE, KID, jwks, nueva_clave


def firmar(cuerpo: bytes, trabajo: str, *, intento=1, clave=CLAVE, kid=KID, iss="gastos-backend", vida=600) -> str:
    """Lo que hace Django (backend/informes/infrastructure/cola/firma.py)."""
    ahora = int(time.time())
    claims = {"iss": iss, "sub": trabajo, "mid": f"{trabajo}.{intento}", "typ": mensajes.ENCARGO}
    claims |= {"sha256": hashlib.sha256(canonico(cuerpo)).hexdigest(), "iat": ahora, "exp": ahora + vida}
    return jwt.encode(claims, clave, algorithm="RS256", headers={"typ": "gastos-encargo+jwt", "kid": kid})


@pytest.fixture
def firmantes(tmp_path):
    ruta = tmp_path / "gastos-backend.jwks.json"
    ruta.write_text(json.dumps(jwks()))
    return ruta


def _comprobar(firma, cuerpo, trabajo, mid=None):
    v = VerificadorDeFirmas(jwks(), emisores=frozenset({"gastos-backend"}))
    v.comprobar(firma, cuerpo, tipo=mensajes.ENCARGO, correlation_id=trabajo, message_id=mid or f"{trabajo}.1")


def test_la_firma_ata_el_cuerpo_y_el_mensaje():
    trabajo = "t-1"
    cuerpo = json.dumps({"b": 1, "a": "x"}).encode()
    _comprobar(firmar(cuerpo, trabajo), cuerpo, trabajo)
    _comprobar(firmar(cuerpo, trabajo), json.dumps({"a": "x", "b": 1}).encode(), trabajo)  # otro orden: lo mismo
    casos = {
        "el cuerpo no es el que se firmó": (firmar(cuerpo, trabajo), b'{"a":"y","b":1}', trabajo, None),
        "la firma es de otro mensaje": (firmar(cuerpo, trabajo), cuerpo, "t-2", None),
        "kid 'otra' desconocido": (firmar(cuerpo, trabajo, kid="otra"), cuerpo, trabajo, None),
        "InvalidSignatureError": (firmar(cuerpo, trabajo, clave=nueva_clave()), cuerpo, trabajo, None),
        "ExpiredSignatureError": (firmar(cuerpo, trabajo, vida=-60), cuerpo, trabajo, None),
        "emisor 'maquetador'": (firmar(cuerpo, trabajo, iss="maquetador"), cuerpo, trabajo, None),
        "sin firma": (None, cuerpo, trabajo, None),
    }
    for motivo, (firma, c, t, mid) in casos.items():
        with pytest.raises(FirmaNoValidaException, match=motivo):
            _comprobar(firma, c, t, mid)


async def test_si_se_exige_un_encargo_sin_firma_no_se_atiende(vhost, almacen, firmantes):
    trabajo, cuerpo = encargo(almacen)
    c, parar, tarea, resultados = await atender(
        vhost, almacen, mensaje(cuerpo, trabajo), firmantes=firmantes, exigir_firma=True
    )
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"] and almacen.peticiones == 0


async def test_con_la_firma_buena_se_atiende_y_con_otra_no(vhost, almacen, firmantes):
    trabajo, cuerpo = encargo(almacen)
    m = mensaje(cuerpo, trabajo)
    m.headers["x-firma"] = firmar(cuerpo, trabajo)
    c, parar, tarea, resultados = await atender(vhost, almacen, m, firmantes=firmantes, exigir_firma=True)
    await terminar(c, parar, tarea)
    assert resultados == ["maquetado"]

    otro, cuerpo_otro = encargo(almacen)  # la firma buena de un trabajo, pegada a otro encargo
    m = mensaje(cuerpo_otro, otro)
    m.headers["x-firma"] = firmar(cuerpo, trabajo)
    c, parar, tarea, resultados = await atender(vhost, almacen, m, firmantes=firmantes, exigir_firma=True)
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"]
```

El despliegue, en tres pasos (en el *runbook*, con la sección del ejercicio 2): primero el maquetador, que comprueba sin exigir; después Django, que firma; y por último exigir. Y rotar la clave de `gastos-backend` obliga a poner la nueva en ese JWKS **antes** de firmar con ella (la idea de la rotación del 119):

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -181,6 +181,8 @@ RabbitMQ habla **solo TLS** (5671, el certificado `rabbitmq` de la CA interna, e
 - **Un servicio no conecta**: en su log, `ACCESS_REFUSED` al conectar (contraseña: ¿se desplegó con la nueva?), `access to vhost … refused` (vhost equivocado), `write/read access … refused` (falta un permiso en `definitions.json`), `PRECONDITION_FAILED … user_id` (publica con un `user_id` que no es el suyo: un error de código) o `certificate verify failed` (la CA o el nombre: `rabbitmq`).
 - **La alerta «Hay mensajes en una DLQ de RabbitMQ»**: el motivo está en el log de quien lo apartó (`… a la DLQ: …`, en `maquetador-cola` o en `informes-respuestas`). Un encargo apartado no se pierde para el informe: el maquetador ya contestó `MaquetacionFallida` o el barrido lo reenvía o lo da por fallido (la persona recibe el aviso). Cuántos hay: `dc exec rabbitmq rabbitmqctl list_queues -p /servicios name messages`. Cuando se haya entendido (y arreglado) el motivo, se vacía: `dc exec rabbitmq rabbitmqctl purge_queue -p /servicios maquetador.encargos.dlq`. Reencolar a mano un encargo viejo no sirve: caduca (`x-caduca`); si hace falta, se pide el informe otra vez. Si el maquetador ha estado parado más que `INFORMES_ENCARGO_TIMEOUT`, la DLQ tendrá los encargos que caducaron en la cola en ese rato (`x-death` con `reason: expired`): no hay nada que investigar (el barrido ya los reenvió), se vacía.
 - **Informes colgados**: `INFORMES_ENCARGO_TIMEOUT` (10 min) e `INFORMES_ENCARGO_INTENTOS` (2). En PENDIENTE mucho rato: el relay o RabbitMQ (la alerta del outbox); en ENCARGADO: el maquetador (`dc logs maquetador-cola`) o `informes-respuestas`.
+- **Saga de los encargos (ejercicio 2)**: con `INFORMES_ENCARGO_FACTOR` > 1 cada reintento espera más (10 min, 20, 40…) y `INFORMES_ENCARGO_PLAZO` (6 h) corta la saga entera; un informe FALLIDO «Fuera de plazo» se vuelve a pedir a mano.
+- **Firmar los encargos (ejercicio 1)**: `INFORMES_FIRMAR_ENCARGOS=true` en Django y, en el maquetador, `MAQUETADOR_FIRMANTES` (el `gastos-backend.jwks.json` del 119, montado de solo lectura) y `MAQUETADOR_EXIGIR_FIRMA=true`. Primero el maquetador (que compruebe sin exigir), después Django (que firme) y por último exigir. Rotar la clave de gastos-backend (más arriba) obliga a poner también la nueva en ese JWKS antes de firmar con ella.
 - **El certificado del broker** caduca como los demás: lo mide Beat en el handshake (`gastos_tls_dias_restantes{certificado="rabbitmq"}`, la misma alerta). Rotar = `subir-certificados.sh` y desplegar: cambia la huella de `.env.rabbitmq` y el broker se recrea (unos segundos sin RabbitMQ: los encargos esperan en el outbox, Celery y los consumidores reconectan).
 
 ## Rotar la clave de los secretos TOTP (módulo 92)
```

Las respuestas:

- **Por qué no basta con firmar el cuerpo**: porque la firma tiene que ser de **este** mensaje. El test pega la firma buena de un trabajo a otro encargo y el maquetador lo rechaza (`la firma es de otro mensaje`).
- **El orden de las claves**: el `jsonb` lo cambia; la forma canónica, no. El test de Django lo comprueba con la fila del *outbox* de verdad.
- **Cuándo merece la pena**: cuando el mensaje tiene que poder comprobarse **fuera** del *broker* o **después** (se archiva y se reprocesa semanas más tarde, cruza a un *broker* de otra organización o compartido con otros clientes, una auditoría pide no repudio) o cuando quien administra el *broker* no debe poder fabricar encargos. Con un *broker* propio en la misma máquina, el `user_id` validado da lo mismo con menos piezas: por eso el módulo no firma por defecto (`INFORMES_FIRMAR_ENCARGOS=false`).
- **Lo que la firma no evita**: que el **mismo** encargo llegue dos veces mientras vale (una entrega repetida del *broker*). Eso ya lo resuelve la idempotencia por trabajo.

### 2. La saga de *timeout*, completa

**Esperas crecientes**: el intento *n* espera `timeout × factor^(n-1)`. Si el maquetador lleva un rato caído, reenviar cada 10 minutos solo llena su cola de copias del mismo trabajo, que tendrá que descartar (caducadas) al volver. Con un factor, le das tiempo. **El plazo**: un informe del día 1 que sale a las 20:00 ya no es el del día 1; pasado el plazo, `FALLIDO` y el aviso, aunque queden intentos.

El *process manager* gana la espera de cada intento, el primer envío y el plazo:

```diff
diff --git a/backend/informes/domain/bo/informe.py b/backend/informes/domain/bo/informe.py
index 1fd5eb5..5171a14 100644
--- a/backend/informes/domain/bo/informe.py
+++ b/backend/informes/domain/bo/informe.py
@@ -26,6 +26,7 @@ class Informe:
     estado: EstadoDelInforme = EstadoDelInforme.LISTO
     trabajo_id: str | None = None  # el del encargo en curso, o el del último
     encargado_en: datetime | None = None  # el último envío: desde aquí cuenta el timeout
+    primer_encargo_en: datetime | None = None  # ejercicio 2: el primero del trabajo, para el plazo de la saga
     intentos: int = 0  # envíos del trabajo en curso
     pedido_por_id: int | None = None  # quién pidió el encargo en curso (None: Beat)
     enviar_al_terminar: bool = False  # por email a los miembros, cuando esté
@@ -63,6 +64,7 @@ class Informe:
             1,
         )
         self.pedido_por_id, self.enviar_al_terminar, self.motivo = usuario_id, enviar, ""
+        self.primer_encargo_en = ahora
         return True
 
     def confirmar_encargo(self) -> bool:
@@ -77,8 +79,21 @@ class Informe:
         anterior o una de un trabajo que ya se dio por fallido se descartan (el inbox)."""
         return self.en_curso and self.trabajo_id == trabajo_id
 
-    def vencido(self, ahora: datetime, timeout: float) -> bool:
-        return self.en_curso and self.encargado_en is not None and (ahora - self.encargado_en).total_seconds() > timeout
+    def espera(self, timeout: float, factor: float = 1.0) -> float:
+        """Ejercicio 2: lo que se espera la respuesta del intento en curso. Con factor > 1, cada reintento espera más que
+        el anterior (backoff): 10 min, 20, 40… Un maquetador caído tiene tiempo de volver sin que lo inundemos."""
+        return timeout * factor ** max(self.intentos - 1, 0)
+
+    def vencido(self, ahora: datetime, timeout: float, factor: float = 1.0) -> bool:
+        if not self.en_curso or self.encargado_en is None:
+            return False
+        return (ahora - self.encargado_en).total_seconds() > self.espera(timeout, factor)
+
+    def fuera_de_plazo(self, ahora: datetime, plazo: float | None) -> bool:
+        """Ejercicio 2: el plazo de la saga entera, desde el primer envío. Pasado, no se reintenta más aunque queden
+        intentos: un informe del día 1 que sale a las 20:00 ya no es el del día 1 (se da por fallido y se avisa)."""
+        inicio = self.primer_encargo_en or self.encargado_en
+        return plazo is not None and inicio is not None and (ahora - inicio).total_seconds() > plazo
 
     def reenviar(self, ahora: datetime) -> None:
         """Otro intento del MISMO trabajo (sin respuesta a tiempo, o un fallo que se puede reintentar): vuelve a
```

El encargo caduca a la vez que su espera (y la URL de subida, un poco después):

```diff
diff --git a/backend/informes/application/shared/encargador.py b/backend/informes/application/shared/encargador.py
index 7f28692..c5fad04 100644
--- a/backend/informes/application/shared/encargador.py
+++ b/backend/informes/application/shared/encargador.py
@@ -15,22 +15,23 @@ class Encargador:
     """Lo que comparten quien encarga (EncargarInformeUseCase), quien reintenta (el barrido y una respuesta que se
     puede reintentar) y quien compensa: cómo es un encargo y cómo es un fallo."""
 
-    def __init__(self, *, entregas: IEntregas, reloj: IReloj, timeout: float):
-        self.entregas, self.reloj, self.timeout = entregas, reloj, timedelta(seconds=timeout)
+    def __init__(self, *, entregas: IEntregas, reloj: IReloj, timeout: float, factor: float = 1.0):
+        self.entregas, self.reloj, self.timeout, self.factor = entregas, reloj, timeout, factor
 
     def encargo(self, informe: Informe, datos: DatosDelInforme) -> EncargoDeMaquetacion:
-        """El del intento en curso del informe. Vale `timeout`: después, Django lo habrá reenviado o dado por fallido,
-        y el maquetador no debe gastar CPU en él."""
+        """El del intento en curso del informe. Vale lo que se espera su respuesta (`timeout`, y en el ejercicio 2, más
+        en cada reintento): después, Django lo habrá reenviado o dado por fallido, y el maquetador no debe gastar CPU en él."""
         ahora = self.reloj.ahora()
+        espera = timedelta(seconds=informe.espera(self.timeout, self.factor))
         return EncargoDeMaquetacion(
             trabajo_id=informe.trabajo_id,
             intento=informe.intentos,
             datos=datos,
             generado_en=ahora,
             entrega=self.entregas.preparar(
-                informe.hogar_id, informe.mes, informe.trabajo_id, self.timeout + MARGEN_DE_SUBIDA
+                informe.hogar_id, informe.mes, informe.trabajo_id, espera + MARGEN_DE_SUBIDA
             ),
-            caduca_en=ahora + self.timeout,
+            caduca_en=ahora + espera,
         )
 
     def fallo(self, informe: Informe) -> InformeFallidoEvent:
```

El barrido, con los dos (los ajustes y el *container*, en el ejercicio 1):

```diff
diff --git a/backend/informes/application/barrer_encargos_use_case/barrer_encargos_use_case.py b/backend/informes/application/barrer_encargos_use_case/barrer_encargos_use_case.py
index 345c900..2053a1c 100644
--- a/backend/informes/application/barrer_encargos_use_case/barrer_encargos_use_case.py
+++ b/backend/informes/application/barrer_encargos_use_case/barrer_encargos_use_case.py
@@ -4,6 +4,9 @@
 # su DLQ sin que pudiera contestar, una respuesta perdida en otra DLQ): nadie lo cerraría nunca. Beat lo barre cada
 # pocos minutos: lo que lleva más de `timeout` en curso se REENVÍA (otro encargo del mismo trabajo) mientras queden
 # intentos, y si no, se da por FALLIDO con su compensación (InformeFallidoEvent).
+#
+# Ejercicio 2, la saga completa: cada reintento espera más que el anterior (`factor`: 10 min, 20, 40…) y la saga tiene
+# un plazo total desde el primer envío (`plazo`): pasado, FALLIDO aunque queden intentos.
 from datetime import timedelta
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
@@ -36,20 +39,26 @@ class BarrerEncargosUseCase(IBarrerEncargosUseCase):
         timeout: float,
         intentos: int,
         estadisticas: IEstadisticasDelInforme | None = None,
+        factor: float = 1.0,
+        plazo: float | None = None,
     ):
         self.informes, self.datos, self.encargos, self.encargador = informes, datos, encargos, encargador
         self.eventos, self.uow, self.reloj = eventos, uow, reloj
         self.timeout, self.intentos, self.estadisticas = timeout, intentos, estadisticas
+        self.factor, self.plazo = factor, plazo
 
     def ejecutar(self, entrada: BarrerEncargosInputDTO) -> BarridoOutputDTO:
         ahora = self.reloj.ahora()
         reenviados, fallidos = [], []
+        # Los que llevan al menos el timeout más corto (el del primer intento); cuál ha vencido lo dice cada uno
         for candidato in self.informes.en_curso_desde_antes_de(ahora - timedelta(seconds=self.timeout), entrada.limite):
-            quedan = candidato.intentos < self.intentos
+            if not candidato.vencido(ahora, self.timeout, self.factor):
+                continue
+            quedan = candidato.intentos < self.intentos and not candidato.fuera_de_plazo(ahora, self.plazo)
             datos = datos_del_mes(self.datos, self.estadisticas, candidato.hogar_id, candidato.mes) if quedan else None
             with self.uow:  # uno a uno: cada informe, con su hogar bloqueado, en su transacción
                 informe = self.informes.del_trabajo(candidato.trabajo_id)
-                if informe is None or not informe.vencido(ahora, self.timeout):
+                if informe is None or not informe.vencido(ahora, self.timeout, self.factor):
                     continue  # mientras tanto llegó la respuesta (o lo reenvió otro barrido)
                 if informe.intentos < self.intentos and datos is not None:
                     informe.reenviar(ahora)
@@ -57,7 +66,10 @@ class BarrerEncargosUseCase(IBarrerEncargosUseCase):
                     self.encargos.encargar(self.encargador.encargo(informe, datos))
                     reenviados.append(informe.trabajo_id)
                 else:
-                    informe.fallar(f"Sin respuesta del maquetador tras {informe.intentos} intentos")
+                    fuera = informe.fuera_de_plazo(ahora, self.plazo)
+                    informe.fallar(
+                        "Fuera de plazo" if fuera else f"Sin respuesta del maquetador tras {informe.intentos} intentos"
+                    )
                     self.informes.guardar_encargo(informe)
                     self.eventos.publicar(self.encargador.fallo(informe))
                     fallidos.append(informe.trabajo_id)
```

Y el primer envío, en la tabla:

```diff
diff --git a/backend/informes/infrastructure/database/models/informe_mensual_model.py b/backend/informes/infrastructure/database/models/informe_mensual_model.py
index ac3ae80..af5745b 100644
--- a/backend/informes/infrastructure/database/models/informe_mensual_model.py
+++ b/backend/informes/infrastructure/database/models/informe_mensual_model.py
@@ -38,6 +38,7 @@ class InformeMensual(ModeloConFechas):
     estado = models.CharField(max_length=10, choices=ESTADOS, default=EstadoDelInforme.LISTO.value)
     trabajo_id = models.UUIDField(null=True, blank=True, unique=True)  # el correlation_id de los mensajes
     encargado_en = models.DateTimeField(null=True, blank=True)  # el último envío: desde aquí cuenta el timeout
+    primer_encargo_en = models.DateTimeField(null=True, blank=True)  # ejercicio 2: el plazo de la saga
     intentos = models.PositiveSmallIntegerField(default=0)
     pedido_por = models.ForeignKey(  # quién pidió el encargo en curso (null: Beat)
         settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
```

```python
# backend/informes/migrations/0004_plazo_de_la_saga.py
# Generated by Django 6.1.2 on 2026-11-26 14:38

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("informes", "0003_encargo_al_maquetador"),
    ]

    operations = [
        migrations.AddField(
            model_name="informemensual",
            name="primer_encargo_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
```

```diff
diff --git a/backend/informes/infrastructure/database/mappers/informe_mapper.py b/backend/informes/infrastructure/database/mappers/informe_mapper.py
index d45ceb2..835e486 100644
--- a/backend/informes/infrastructure/database/mappers/informe_mapper.py
+++ b/backend/informes/infrastructure/database/mappers/informe_mapper.py
@@ -17,6 +17,7 @@ def informe_a_bo(fila: InformeMensualModel) -> Informe:
         estado=EstadoDelInforme(fila.estado),
         trabajo_id=str(fila.trabajo_id) if fila.trabajo_id else None,
         encargado_en=fila.encargado_en,
+        primer_encargo_en=fila.primer_encargo_en,
         intentos=fila.intentos,
         pedido_por_id=fila.pedido_por_id,
         enviar_al_terminar=fila.enviar_al_terminar,
@@ -28,5 +29,9 @@ def bo_a_fila(informe: Informe, fila: InformeMensualModel) -> None:
     """Lo que cambia del informe (el archivo, aparte: lo pone quien lo sube)."""
     fila.generado_por_id, fila.tamano, fila.enviado_en = informe.generado_por_id, informe.tamano, informe.enviado_en
     fila.estado, fila.trabajo_id, fila.encargado_en = informe.estado, informe.trabajo_id, informe.encargado_en
-    fila.intentos, fila.pedido_por_id = informe.intentos, informe.pedido_por_id
+    fila.intentos, fila.pedido_por_id, fila.primer_encargo_en = (
+        informe.intentos,
+        informe.pedido_por_id,
+        informe.primer_encargo_en,
+    )
     fila.enviar_al_terminar, fila.motivo = informe.enviar_al_terminar, informe.motivo
```

El test, con el reloj, sobre la tarea de Beat de verdad (la tarea, el *container*, el ORM y el *outbox*):

```python
# backend/informes/tests/infrastructure/cola/test_ejercicio_122_saga.py
"""Ejercicio 2 del 122: la saga de timeout completa, con el reloj. El barrido de Beat de verdad (la tarea, el container,
el ORM y el outbox) reenvía con esperas crecientes (10 min, 20, 40) y después da por fallido, con la compensación y el
aviso; y el plazo total corta antes aunque queden intentos."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import MembresiaFactory
from core.domain.vo.mes import Mes
from eventos.models import EventoPendiente
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.domain.vo.encargo_de_maquetacion import Entrega
from informes.infrastructure import container
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual
from informes.infrastructure.storage.entregas_en_el_almacen import EntregasEnElAlmacen
from informes.infrastructure.tasks.barrer_encargos_task import barrer_encargos
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
INICIO = datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid"))
MIN = 60


@pytest.fixture
def saga(settings, mocker, time_machine, django_capture_on_commit_callbacks):
    settings.INFORMES_ENCARGO_TIMEOUT, settings.INFORMES_ENCARGO_INTENTOS = 10 * MIN, 4
    settings.INFORMES_ENCARGO_FACTOR, settings.INFORMES_ENCARGO_PLAZO = 2.0, 6 * 3600
    mocker.patch.object(EntregasEnElAlmacen, "preparar", return_value=Entrega("https://s3/x", "informes/x.pdf"))
    membresia = MembresiaFactory()
    EventoPendiente.objects.all().delete()
    time_machine.move_to(INICIO)
    entrada = EncargarInformeInputDTO(membresia.hogar_id, Mes(2026, 10), usuario_id=membresia.usuario_id)
    trabajo = container.encargar_informe().ejecutar(entrada).trabajo_id

    def barrer_a(minutos):
        time_machine.move_to(INICIO + timedelta(minutes=minutos))
        with django_capture_on_commit_callbacks(execute=True):
            barrer_encargos()
        informe = InformeMensual.objects.get(trabajo_id=trabajo)
        return informe.estado, informe.intentos

    return barrer_a, trabajo, membresia


def test_reenvia_con_esperas_crecientes_y_luego_da_por_fallido(saga):
    barrer_a, trabajo, membresia = saga
    assert barrer_a(9) == ("pendiente", 1)  # el primero espera 10 min
    assert barrer_a(11) == ("pendiente", 2)  # reenviado a los 11
    assert barrer_a(11 + 19) == ("pendiente", 2)  # el segundo espera 20
    assert barrer_a(11 + 21) == ("pendiente", 3)  # a los 32
    assert barrer_a(32 + 39) == ("pendiente", 3)  # el tercero, 40
    assert barrer_a(32 + 41) == ("pendiente", 4)  # a los 73
    assert barrer_a(73 + 81) == ("fallido", 4)  # el cuarto esperó 80: sin intentos, FALLIDO

    encargos = EventoPendiente.objects.filter(destino="rabbitmq").order_by("id")
    assert [e.propiedades["message_id"] for e in encargos] == [f"{trabajo}.{n}" for n in (1, 2, 3, 4)]
    assert [e.propiedades["expiration"] for e in encargos] == ["600000", "1200000", "2400000", "4800000"]
    informe = InformeMensual.objects.get(trabajo_id=trabajo)
    assert informe.motivo == "Sin respuesta del maquetador tras 4 intentos"
    [aviso] = Notificacion.objects.filter(usuario_id=membresia.usuario_id, tipo="informe_fallido")
    assert "10/2026" in aviso.titulo


def test_el_plazo_de_la_saga_corta_aunque_queden_intentos(saga, settings):
    barrer_a, trabajo, _ = saga
    settings.INFORMES_ENCARGO_PLAZO = 30 * MIN
    assert barrer_a(11) == ("pendiente", 2)
    assert barrer_a(11 + 21) == ("fallido", 2)  # a los 32 min ya se pasó la media hora
    assert InformeMensual.objects.get(trabajo_id=trabajo).motivo == "Fuera de plazo"


def test_la_respuesta_que_llega_entre_barridos_cierra_la_saga(saga):
    from informes.application.recibir_maquetacion_use_case.dtos.respuesta_de_maquetacion_input_dto import (
        RespuestaDeMaquetacionInputDTO,
    )

    barrer_a, trabajo, _ = saga
    assert barrer_a(11) == ("pendiente", 2)
    falla = RespuestaDeMaquetacionInputDTO(trabajo, False, motivo="Color: tiene que ser #rrggbb")
    assert container.recibir_maquetacion().ejecutar(falla) == "fallida"
    assert barrer_a(500) == ("fallido", 2)  # el barrido ya no lo toca
```

- **Con 4 intentos y factor 2**, cada intento espera 10, 20, 40 y 80 minutos. El test barre justo antes y justo después de cada vencimiento: reenvía a los 11, 32 y 73 minutos, con `expiration` de 600 000, 1 200 000, 2 400 000 y 4 800 000 ms, y a los 154 da `FALLIDO`, con el aviso a quien lo pidió. Con Beat de verdad, cada vencimiento se nota en el barrido siguiente (cada 5 minutos).
- **Con un plazo de 30 minutos**, el segundo barrido ya lo da por fallido ("Fuera de plazo").
- **Una respuesta mala entre barridos cierra la saga**: el barrido ya no lo toca.
- **Con los valores por defecto** (2 intentos, factor 1), es el barrido del módulo.

### 3. Un consumidor de la versión N y N-1

**El orden: primero el consumidor, después el productor** (*expand and contract*). El maquetador aprende la versión 2 **y sigue entendiendo la 1**; cuando ya está desplegado, Django empieza a publicar la 2. Al revés, los encargos de la 2 que llegaran a un maquetador que solo entiende la 1 irían a la DLQ. Y la cabecera `x-caduca` se sigue mandando mientras quede algún consumidor de la 1: con el maquetador en la 2 (y sin encargos de la 1 en las colas, que caducan en minutos), se puede quitar.

El campo nuevo, con un número nuevo: `buf breaking` en verde (un campo que se añade no rompe a nadie):

```diff
diff --git a/contratos/gastos/maquetador/v1/maquetador.proto b/contratos/gastos/maquetador/v1/maquetador.proto
--- a/contratos/gastos/maquetador/v1/maquetador.proto
+++ b/contratos/gastos/maquetador/v1/maquetador.proto
@@ -134,6 +134,10 @@ message MaquetarInformeEncargo {
   // entrega repetida del mismo mensaje da el mismo texto
   google.protobuf.Timestamp generado_en = 3;
   Entrega entrega = 4;
+  // Ejercicio 3 (versión 2 del esquema, x-version-esquema = 2): hasta cuándo vale el encargo, en el cuerpo. En la
+  // versión 1 iba solo en la cabecera x-caduca, que una copia de reintento o un mensaje reenviado a mano pueden perder.
+  // Un campo nuevo con un número nuevo: el maquetador entiende la 1 (sin él) y la 2; buf breaking, verde
+  google.protobuf.Timestamp atender_antes_de = 5;
 }
 
 // Dónde deja el PDF (claim check): por la cola no viajan los bytes, sino dónde están.
```

Django publica la 2 (y el código generado se regenera con `sh contratos/generar.sh`, como en el 118):

```diff
diff --git a/backend/informes/infrastructure/cola/mensajes.py b/backend/informes/infrastructure/cola/mensajes.py
--- a/backend/informes/infrastructure/cola/mensajes.py
+++ b/backend/informes/infrastructure/cola/mensajes.py
@@ -30,12 +30,14 @@ def encargo(e: EncargoDeMaquetacion) -> tuple[dict, dict]:
         entrega=pb.Entrega(url=e.entrega.url, clave=e.entrega.clave),
     )
     m.generado_en.FromDatetime(e.generado_en)
+    m.atender_antes_de.FromDatetime(e.caduca_en)  # ejercicio 3: la versión 2 del esquema
     propiedades = {
         "message_id": f"{e.trabajo_id}.{e.intento}",  # cada intento, un mensaje
         "correlation_id": e.trabajo_id,  # el trabajo: lo que vuelve en la respuesta
         "reply_to": COLA_RESPUESTAS,
         # Lo que el broker lo guarda sin entregar: pasado ese tiempo ya se habrá reenviado o dado por fallido. Y en una
-        # cabecera, el momento exacto, por si espera en una cola de reintentos (allí la caducidad no cuenta)
+        # cabecera, el momento exacto, por si espera en una cola de reintentos (allí la caducidad no cuenta). Ejercicio 3:
+        # en la versión 2 también va en el cuerpo; la cabecera se queda mientras quede algún consumidor de la 1
         "expiration": str(max(1, int((e.caduca_en - e.generado_en).total_seconds() * 1000))),
         "timestamp": int(e.generado_en.timestamp()),
         "headers": {
```

```diff
diff --git a/backend/informes/infrastructure/cola/nombres.py b/backend/informes/infrastructure/cola/nombres.py
index e26101b..3aed17f 100644
--- a/backend/informes/infrastructure/cola/nombres.py
+++ b/backend/informes/infrastructure/cola/nombres.py
@@ -7,4 +7,6 @@ CLAVE_ENCARGOS = "maquetador.encargos"
 COLA_RESPUESTAS = "gastos.informes.respuestas"  # el reply_to: una cola DURADERA de Django
 COLA_RESPUESTAS_DLQ = "gastos.informes.respuestas.dlq"
 MAQUETADOR = "maquetador"  # el user_id que tiene que traer una respuesta (lo comprueba RabbitMQ al publicar)
-VERSION_DEL_ESQUEMA = "1"  # cabecera x-version-esquema
+# Cabecera x-version-esquema. Ejercicio 3: la 2 lleva la caducidad en el cuerpo (atender_antes_de). Se publica la 2 solo
+# cuando el maquetador ya entiende las dos (se despliega antes el consumidor)
+VERSION_DEL_ESQUEMA = "2"
```

El maquetador entiende `{1, 2}`: en la 2 manda el cuerpo; en la 1, la cabecera. Una versión que no conoce **no se adivina**: a la DLQ (el consumidor, en el *diff* del ejercicio 1):

```diff
diff --git a/maquetador/maquetador/infrastructure/cola/mensajes.py b/maquetador/maquetador/infrastructure/cola/mensajes.py
index 9f39c5c..5f93698 100644
--- a/maquetador/maquetador/infrastructure/cola/mensajes.py
+++ b/maquetador/maquetador/infrastructure/cola/mensajes.py
@@ -3,7 +3,7 @@
 # El contrato es contratos/gastos/maquetador/v1/maquetador.proto; en la cola viaja su JSON canónico. Los datos del
 # informe se leen con el mismo mapper que gRPC (a_entrada). Se ignora lo que no se conoce: un campo nuevo de Django no
 # rompe a un maquetador que aún no lo tiene.
-from datetime import UTC
+from datetime import UTC, datetime
 
 from google.protobuf import json_format
 
@@ -15,7 +15,9 @@ from maquetador.infrastructure.grpc.mensajes import a_entrada
 ENCARGO = pb.MaquetarInformeEncargo.DESCRIPTOR.full_name
 MAQUETADO = pb.InformeMaquetado.DESCRIPTOR.full_name
 FALLIDA = pb.MaquetacionFallida.DESCRIPTOR.full_name
-VERSIONES = frozenset({"1"})  # las de x-version-esquema que se entienden
+# Las de x-version-esquema que se entienden. Ejercicio 3: la actual (2) y la anterior (1): el que consume se despliega
+# antes que el que produce, y un encargo de la 1 que espera en una cola (o en una de reintentos) sigue valiendo
+VERSIONES = frozenset({"1", "2"})
 
 
 class MensajeNoValidoException(ValueError):
@@ -34,6 +36,15 @@ def leer_encargo(cuerpo: bytes, correlation_id: str | None) -> pb.MaquetarInform
     return m
 
 
+def caduca(m: pb.MaquetarInformeEncargo, version: str, cabeceras: dict) -> datetime | None:
+    """Hasta cuándo vale el encargo. En la versión 2, en el cuerpo (atender_antes_de); en la 1, solo en la cabecera
+    x-caduca. Sin ninguno de los dos (una 1 sin cabecera), no caduca."""
+    if version == "2" and m.HasField("atender_antes_de"):
+        return m.atender_antes_de.ToDatetime(tzinfo=UTC)
+    valor = cabeceras.get("x-caduca")
+    return datetime.fromisoformat(str(valor)) if valor else None
+
+
 def a_atender(m: pb.MaquetarInformeEncargo) -> AtenderEncargoInputDTO:
     """DatosInvalidosException si los datos no se pueden maquetar (el trabajo sí se conoce: se contesta)."""
     maquetar = a_entrada(m.peticion)
```

El contrato del canal y los *pacts*, al día. 🔎 Pact devuelve los metadatos con forma de número como números (el `"2"` llega como `2`): el consumidor de verdad los lee con `str()` igual:

```diff
diff --git a/contratos/asyncapi/maquetador.yaml b/contratos/asyncapi/maquetador.yaml
index 44d272a..6a567f8 100644
--- a/contratos/asyncapi/maquetador.yaml
+++ b/contratos/asyncapi/maquetador.yaml
@@ -117,8 +117,8 @@ components:
         type: object
         required: [x-version-esquema, x-caduca]
         properties:
-          x-version-esquema: { type: string, enum: ['1'], description: 'Versión del cuerpo. Una que el maquetador no entiende va a la DLQ.' }
-          x-caduca: { type: string, format: date-time, description: 'Pasado este momento no se atiende (Django ya lo habrá reenviado o dado por fallido).' }
+          x-version-esquema: { type: string, enum: ['1', '2'], description: 'Versión del cuerpo. La 2 lleva atender_antes_de; el maquetador entiende las dos, y una que no entiende va a la DLQ.' }
+          x-caduca: { type: string, format: date-time, description: 'Pasado este momento no se atiende (Django ya lo habrá reenviado o dado por fallido). En la versión 2, también en el cuerpo (atender_antes_de), que es el que vale.' }
           x-intento: { type: integer, description: 'El envío del trabajo (1, 2…). Cada uno, su message_id: <trabajo_id>.<intento>.' }
           traceparent: { type: string, description: 'W3C Trace Context: el span del relay que lo publicó.' }
       bindings:
```

```diff
diff --git a/maquetador/tests/contratos/test_pact_mensajes.py b/maquetador/tests/contratos/test_pact_mensajes.py
index bd16990..a7132f8 100644
--- a/maquetador/tests/contratos/test_pact_mensajes.py
+++ b/maquetador/tests/contratos/test_pact_mensajes.py
@@ -18,6 +18,7 @@ PACTS = Path(__file__).parents[3] / "contratos" / "pacts"
 UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
 TRABAJO = "6f1c2a7e-2b9d-4c3e-9a51-0d6c1b2e3f40"
 DEC = r"^-?[0-9]+(\.[0-9]+)?$"
+INSTANTE = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"
 
 
 def _decimal(ejemplo):
@@ -62,9 +63,8 @@ def test_los_encargos_que_el_maquetador_sabe_atender():
                         ),
                     }
                 },
-                "generadoEn": match.regex(
-                    "2026-11-01T06:00:00Z", regex=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"
-                ),
+                "generadoEn": match.regex("2026-11-01T06:00:00Z", regex=INSTANTE),
+                "atenderAntesDe": match.regex("2026-11-01T06:10:00Z", regex=INSTANTE),  # ejercicio 3: versión 2
                 "entrega": {
                     "url": match.regex(
                         "https://gastos.s3.eu-west-1.amazonaws.com/informes/1/x.pdf?X-Amz-Signature=f",
@@ -75,12 +75,14 @@ def test_los_encargos_que_el_maquetador_sabe_atender():
             },
             "application/json",
         )
-        .with_metadata({"type": mensajes.ENCARGO, "correlation_id": TRABAJO})
+        .with_metadata({"type": mensajes.ENCARGO, "correlation_id": TRABAJO, "x-version-esquema": "2"})
     )
     leidos = []
 
     def manejar(cuerpo, metadatos):
         encargo = mensajes.leer_encargo(cuerpo, metadatos["correlation_id"])
+        # (Pact devuelve el "2" de los metadatos como número: el consumidor de verdad lo lee con str() igual)
+        assert mensajes.caduca(encargo, str(metadatos["x-version-esquema"]), {}) is not None
         leidos.append(mensajes.a_atender(encargo))
 
     pact.verify(manejar, "Async")
```

```diff
diff --git a/backend/informes/tests/contratos/test_pact_maquetador_mensajes.py b/backend/informes/tests/contratos/test_pact_maquetador_mensajes.py
index 3eef23d..e03b68b 100644
--- a/backend/informes/tests/contratos/test_pact_maquetador_mensajes.py
+++ b/backend/informes/tests/contratos/test_pact_maquetador_mensajes.py
@@ -95,7 +95,7 @@ def test_los_encargos_que_produce_django_son_los_que_espera_el_maquetador():
             {
                 "un encargo de informe": {
                     "contents": _encargo(),
-                    "metadata": {"type": mensajes.ENCARGO, "correlation_id": TRABAJO},
+                    "metadata": {"type": mensajes.ENCARGO, "correlation_id": TRABAJO, "x-version-esquema": "2"},
                     "content_type": "application/json",
                 }
             }
```

Los tests de Django que miran la versión, y los del maquetador con las dos versiones y una que no conoce:

```diff
diff --git a/backend/eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py b/backend/eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py
index 041d0ce..a0c11d2 100644
--- a/backend/eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py
+++ b/backend/eventos/tests/infrastructure/rabbitmq/test_comandos_rabbitmq.py
@@ -96,7 +96,7 @@ def test_el_encargo_sale_por_el_relay_y_el_informe_pasa_a_encargado(
     assert m.properties["correlation_id"] == salida.trabajo_id and m.properties["user_id"] == "gastos-comandos"
     cuerpo = json.loads(m.body)
     assert cuerpo["trabajoId"] == salida.trabajo_id and cuerpo["peticion"]["datos"]["hogar"] == hogar.nombre
-    assert m.properties["application_headers"]["x-version-esquema"] == "1"
+    assert m.properties["application_headers"]["x-version-esquema"] == "2"
 
 
 def test_si_rabbitmq_no_confirma_el_encargo_espera_en_el_outbox(vhost, encargar):
```

```diff
diff --git a/backend/informes/tests/infrastructure/cola/test_encargo_en_django.py b/backend/informes/tests/infrastructure/cola/test_encargo_en_django.py
--- a/backend/informes/tests/infrastructure/cola/test_encargo_en_django.py
+++ b/backend/informes/tests/infrastructure/cola/test_encargo_en_django.py
@@ -143,7 +143,7 @@ def test_el_encargo_viaja_como_el_json_canonico_del_contrato():
         trabajo,
         "gastos.informes.respuestas",
     )
-    assert props["expiration"] == "600000" and props["headers"]["x-version-esquema"] == "1"
+    assert props["expiration"] == "600000" and props["headers"]["x-version-esquema"] == "2"
 
 
 def test_una_respuesta_con_campos_nuevos_se_lee_y_una_rota_no():
```

```python
# maquetador/tests/infrastructure/cola/test_ejercicio_122_version_anterior.py
"""Ejercicio 3 del 122: un consumidor de la versión N-1. El maquetador entiende la 2 del encargo (la caducidad en el
cuerpo) y la 1 (solo en la cabecera): un encargo de la 1 que esperaba en la cola cuando Django pasó a la 2 sigue
valiendo, y una versión que no conoce va a la DLQ."""

import json
from datetime import UTC, datetime, timedelta

from maquetador.infrastructure.cola import mensajes
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from tests.infrastructure.cola.conftest import contar, encargo, mensaje
from tests.infrastructure.cola.test_consumidor_rabbitmq import atender, terminar

AHORA = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)


def _con_plazo(cuerpo: bytes, plazo: datetime) -> bytes:
    datos = json.loads(cuerpo)
    datos["atenderAntesDe"] = plazo.isoformat().replace("+00:00", "Z")
    return json.dumps(datos).encode()


def test_de_donde_sale_la_caducidad_en_cada_version():
    m = pb.MaquetarInformeEncargo(trabajo_id="t")
    m.atender_antes_de.FromDatetime(AHORA)
    cabecera = {"x-caduca": (AHORA + timedelta(hours=1)).isoformat()}
    assert mensajes.caduca(m, "2", cabecera) == AHORA  # en la 2 vale el cuerpo
    assert mensajes.caduca(pb.MaquetarInformeEncargo(), "1", cabecera) == AHORA + timedelta(
        hours=1
    )  # en la 1, la cabecera
    assert mensajes.caduca(pb.MaquetarInformeEncargo(), "1", {}) is None  # una 1 sin cabecera no caduca


async def test_un_encargo_de_la_version_1_se_sigue_atendiendo(vhost, almacen):
    trabajo, cuerpo = encargo(almacen)  # sin atender_antes_de, con x-caduca y x-version-esquema 1
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(cuerpo, trabajo))
    await terminar(c, parar, tarea)
    assert resultados == ["maquetado"]


async def test_en_la_version_2_manda_el_plazo_del_cuerpo(vhost, almacen):
    trabajo, cuerpo = encargo(almacen)
    caducado = _con_plazo(cuerpo, datetime.now(UTC) - timedelta(seconds=1))
    cabeceras = {"x-version-esquema": "2", "x-caduca": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    c, parar, tarea, resultados = await atender(vhost, almacen, mensaje(caducado, trabajo, headers=cabeceras))
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"] and almacen.peticiones == 0  # la cabecera (vieja) decía que no, el cuerpo manda

    trabajo, cuerpo = encargo(almacen)
    vigente = _con_plazo(cuerpo, datetime.now(UTC) + timedelta(minutes=10))
    c, parar, tarea, resultados = await atender(
        vhost, almacen, mensaje(vigente, trabajo, headers={"x-version-esquema": "2"})
    )
    await terminar(c, parar, tarea)
    assert resultados == ["maquetado"]


async def test_una_version_que_no_conoce_no_se_adivina(vhost, almacen):
    trabajo, cuerpo = encargo(almacen)
    c, parar, tarea, resultados = await atender(
        vhost, almacen, mensaje(cuerpo, trabajo, headers={"x-version-esquema": "3"})
    )
    en_dlq = await contar(vhost, "maquetador.encargos.dlq")
    await terminar(c, parar, tarea)
    assert resultados == ["dlq"] and en_dlq == 1
```

Y lo que dicen los tres, en `docs/arquitectura.md`:

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
index 42193e2..fb98622 100644
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -494,3 +494,22 @@ espera el aviso por WebSocket (`InformeViewSet.create`). Por cola, entre Django
 Lo que comparten: un identificador del trabajo que sobrevive a los reintentos (`trabajo_id`, como un
 `Idempotency-Key`), al menos una vez con idempotencia, y que el resultado grande no va en la respuesta (en el 202, el
 `Location`; en la cola, la clave del PDF).
+
+### Ejercicios del 122
+
+- **Firmar los encargos (ejercicio 1)**: con `INFORMES_FIRMAR_ENCARGOS`, cada encargo lleva en la cabecera `x-firma`
+  un JWS de `gastos-backend` (su clave del 119) separado del cuerpo: firma el SHA-256 de su forma canónica (el `jsonb`
+  del outbox no conserva el orden de las claves) y lo ata al mensaje (`sub` = trabajo, `mid` = message_id, `typ`,
+  `exp`). El maquetador lo comprueba con el JWKS de gastos-backend (`MAQUETADOR_FIRMANTES`; con
+  `MAQUETADOR_EXIGIR_FIRMA`, sin firma no se atiende). **Cuándo merece la pena** frente a confiar en el broker: cuando
+  el mensaje tiene que poder comprobarse fuera del broker o después (se guarda y se reprocesa semanas más tarde, cruza a
+  un broker que no es nuestro o compartido con otros clientes, una auditoría pide no repudio) o cuando quien
+  administra el broker no debe poder fabricar encargos. Aquí, con un broker propio en la misma máquina, el `user_id`
+  validado da lo mismo con menos piezas: por eso el módulo no firma por defecto.
+- **La saga de timeout completa (ejercicio 2)**: `INFORMES_ENCARGO_INTENTOS` envíos, cada uno esperando
+  `INFORMES_ENCARGO_FACTOR` veces más que el anterior (10 min, 20, 40…) y un plazo total desde el primero
+  (`INFORMES_ENCARGO_PLAZO`); después, FALLIDO con su compensación.
+- **Un consumidor de la versión N-1 (ejercicio 3)**: la versión 2 del encargo lleva su caducidad en el cuerpo
+  (`atender_antes_de`, un campo nuevo: `buf breaking` en verde). El maquetador entiende la 2 y la 1 (que solo la traía en
+  `x-caduca`); se despliega antes el consumidor y después el productor, y la cabecera se deja hasta que no quede ningún
+  consumidor de la 1 (*expand and contract*).
```

Los tests de los tres ejercicios, en verde:

```text
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_firma.py::test_la_firma_ata_el_cuerpo_y_el_mensaje
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_firma.py::test_si_se_exige_un_encargo_sin_firma_no_se_atiende
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_firma.py::test_con_la_firma_buena_se_atiende_y_con_otra_no
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_version_anterior.py::test_de_donde_sale_la_caducidad_en_cada_version
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_version_anterior.py::test_un_encargo_de_la_version_1_se_sigue_atendiendo
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_version_anterior.py::test_en_la_version_2_manda_el_plazo_del_cuerpo
rabbitmq-tests-maquetador.txt:PASSED tests/infrastructure/cola/test_ejercicio_122_version_anterior.py::test_una_version_que_no_conoce_no_se_adivina
rabbitmq-tests-backend.txt:PASSED informes/tests/infrastructure/cola/test_ejercicio_122_saga.py::test_reenvia_con_esperas_crecientes_y_luego_da_por_fallido
rabbitmq-tests-backend.txt:PASSED informes/tests/infrastructure/cola/test_ejercicio_122_saga.py::test_el_plazo_de_la_saga_corta_aunque_queden_intentos
rabbitmq-tests-backend.txt:PASSED informes/tests/infrastructure/cola/test_ejercicio_122_saga.py::test_la_respuesta_que_llega_entre_barridos_cierra_la_saga
rabbitmq-tests-backend.txt:PASSED informes/tests/infrastructure/cola/test_ejercicio_122_firma.py::test_el_encargo_firmado_se_comprueba_con_la_publica_de_gastos_backend
rabbitmq-tests-backend.txt:PASSED informes/tests/infrastructure/cola/test_ejercicio_122_firma.py::test_sin_el_ajuste_no_se_firma
```

Con los tres ejercicios, el *backend* queda en **2493 passed** y el maquetador en **153 passed**.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"What's the difference between a command and an event?" (¿Qué diferencia hay entre un <i>command</i> y un <i>event</i>?)</summary>

**In English:** A command asks one specific recipient to do something, in the imperative: "render this report". The sender knows who handles it, usually expects a reply, and the recipient can refuse it; its contract belongs to the service that handles it. An event states that something already happened, in the past tense: "an expense was created". The publisher doesn't know or care who listens, there can be zero or many consumers, nobody can reject it, and the publisher owns its schema. That drives the infrastructure: commands fit point-to-point queues, events fit a log or pub/sub. In my project, the monthly report is commanded to a rendering service through RabbitMQ, while domain events go to an analytics service through Kafka.

**En castellano:** "uno, imperativo, con respuesta" frente a "cualquiera, en pasado, sin respuesta", y quién es dueño del contrato en cada caso.
</details>

<details>
<summary>"Queue or topic? When would you pick RabbitMQ over Kafka?" (¿Cola o <i>topic</i>? ¿Cuándo RabbitMQ y cuándo Kafka?)</summary>

**In English:** They solve different problems. A queue distributes work: each message goes to one of the competing consumers, is acknowledged individually and then disappears; if one message fails or is slow, only that one is redelivered or waits. RabbitMQ also gives you per-message TTL, delayed retries with dead-letter exchanges, delivery limits, dead letter queues and reply-to and correlation ID properties out of the box. Kafka is a replicated log: messages stay for the retention period, consumers track offsets per partition, many consumer groups can read the same facts and replay them, and ordering is per partition. So I use RabbitMQ to hand work to a service and get an answer, and Kafka to publish facts that several services consume or that I may need to replay. Using Kafka for jobs means head-of-line blocking per partition and building retries and DLQs by hand.

**En castellano:** "repartir trabajo y confirmarlo uno a uno" frente a "un *log* de hechos que varios leen y releen". Los ejemplos de Gastos dan contexto.
</details>

<details>
<summary>"Your broker delivers at least once. How do you make that safe?" (Entrega <i>at-least-once</i>: ¿cómo lo haces seguro?)</summary>

**In English:** I accept that duplicates will happen and make every consumer idempotent. First I list where they come from: the publisher crashing after the broker's confirm but before marking the message as sent, the consumer crashing after doing the work but before the ack, or a timeout-driven resend whose first answer arrives late. On the worker side, the job is keyed by a job ID: repeating it writes the same object key in storage and sends the same answer again, so there's no state to corrupt. On the requester side, the report's state machine acts as the inbox: only a reply for the job currently in progress is accepted, and it's checked again inside the transaction with the row locked, so a second reply is discarded. I also ack only after the side effects and the reply are done, never before.

**En castellano:** "los duplicados van a llegar; lo que hago es que no importen", con los tres sitios de donde salen y el *ack* al final.
</details>

<details>
<summary>"What is the transactional outbox, and why don't you need one everywhere?" (¿Qué es el <i>outbox</i>, y por qué no siempre hace falta?)</summary>

**In English:** It solves the dual write problem: updating my database and publishing a message are two systems, and without a distributed transaction one can succeed and the other fail. With an outbox, I write the message into a table in the same database transaction as the state change, and a separate relay publishes it later and marks it as sent only after the broker confirms it. It gives at-least-once publishing, so consumers must be idempotent. You need it when a service has local state that must change if and only if the message goes out. In my project, Django uses it to save a report as pending and enqueue its rendering command atomically, using the same outbox and relay as the Kafka events, with one adapter per broker. The rendering service doesn't need one: it has no state of its own, so if it crashes mid-way the command is redelivered and the whole job is simply repeated.

**En castellano:** el *dual write*, la misma transacción, el *relay* con *confirms*, y la pregunta que decide si hace falta: "¿hay dos cosas que tienen que pasar a la vez?".
</details>

<details>
<summary>"What's an inbox or idempotent consumer?" (¿Qué es un <i>inbox</i> o consumidor idempotente?)</summary>

**In English:** A consumer that produces the same result whether it processes a message once or several times. The textbook inbox is a table of processed message IDs written in the same transaction as the side effect, so a redelivered message is detected and skipped. When each message changes the state of one aggregate, the aggregate's state can be the inbox: in my case a reply is only accepted if the report is still in progress with that exact job ID; once it's ready or failed, any further reply for that job is ignored. That also handles two different messages for the same job, like replies to an original attempt and to a resend, which a plain message-ID table wouldn't catch on its own.

**En castellano:** la tabla de libro y la alternativa del estado del agregado, con su ventaja (dos intentos del mismo trabajo).
</details>

<details>
<summary>"Explain sagas: orchestration versus choreography, and compensation." (<i>Sagas</i>: orquestación, coreografía y compensación)</summary>

**In English:** A saga is a business operation spanning several services without a distributed transaction: a sequence of local transactions where each step has a compensating action that semantically undoes it if a later step fails. In choreography, each service reacts to the previous service's events and nobody owns the whole flow; it's loosely coupled but hard to see and to time out. In orchestration, a coordinator, often called a process manager, holds the state, sends commands and reacts to replies and timeouts, so the flow lives in one place. In my project, the analytics projection is choreographed through Kafka events, and the report rendering is orchestrated: the report has states, a periodic sweep resends commands without a reply or marks them failed after a number of attempts or a deadline, and the failure compensates by deleting any uploaded file, releasing the scheduler's reservation and notifying the user.

**En castellano:** la definición, la tabla de los dos estilos y que la compensación deshace "semánticamente" (no es un *rollback*). Ser honesto: aquí hay un solo participante.
</details>

<details>
<summary>"What do you do with messages that can't be processed?" (¿Qué haces con los mensajes que no se pueden procesar? La DLQ)</summary>

**In English:** I separate three cases. Messages that can never be processed, like an unknown type or a payload that fails validation, are rejected without requeue and the queue's dead-letter exchange routes them to a dead letter queue, so they don't block others and can be inspected. Transient failures, like the storage returning 503, go to a delay queue with a TTL that dead-letters them back to the work queue, with a few increasing delays, and only after the last one do they go to the DLQ. Unexpected errors requeue the message, and the quorum queue's delivery limit moves it to the DLQ after a few attempts, so a poison message can't loop forever. Every DLQ is measured and alerts when it's above zero, and the reason is in the consumer's log. Also, a queue without a dead-letter exchange simply drops rejected messages.

**En castellano:** "lo que nunca saldrá, lo transitorio y lo inesperado", cada uno con su pieza, y la alerta.
</details>

<details>
<summary>"What is the claim check pattern?" (¿Qué es el <i>claim check</i>?)</summary>

**In English:** Instead of putting a large payload in a message, you store it somewhere else and send a reference. Brokers aren't file stores: big messages use broker memory, hit size limits and end up copied into dead letter queues. In my project the rendering service doesn't send the PDF back through the queue. The command carries a pre-signed upload URL to the requester's own bucket, valid for a single object key with the content type in the signature and a short expiry: a valet key. The service uploads there and replies with the key, size and SHA-256, and the requester verifies the object before accepting it. The worker holds no storage credentials, and since the URL comes from a message, it only uploads to an allow-listed prefix, to prevent server-side request forgery.

**En castellano:** "la referencia, no el contenido", la *valet key* y la lista contra SSRF.
</details>

<details>
<summary>"Why not just use Celery between your services?" (¿Por qué no Celery entre servicios?)</summary>

**In English:** A Celery message is a remote call to a function by name in the other service's codebase, in Celery's own protocol, with its args and kwargs. The consumer must be Python, run Celery with a compatible protocol version and have that exact task importable. Renaming a task or an argument breaks the other side silently, there's no schema to version or check, and retries, acks and the result backend are configured separately on each side. That couples code, not services. Between services I publish messages with their own contract, here Protobuf as canonical JSON, described with AsyncAPI and checked with message pacts, using the broker client directly. Celery stays inside each service, and in my setup it even has its own virtual host, because it publishes through the default exchange.

**En castellano:** "comparte código, no un formato", y la nota del *vhost* propio.
</details>

<details>
<summary>"How do you authenticate and authorize services on a message broker?" (¿Cómo autenticas un <i>broker</i>?)</summary>

**In English:** Never just network isolation. TLS only, with clients trusting only our internal CA and checking the broker's hostname; the plaintext port doesn't exist. One user per process with least-privilege permissions: in RabbitMQ, configure, write and read regular expressions per virtual host, with no service allowed to configure, so the topology is infrastructure as code loaded from definitions, and no default guest user. Celery lives in its own virtual host because write access to the default exchange reaches every queue in it. Publishers set the user ID property, which RabbitMQ validates against the connection's user, so consumers know who sent each message and reject unexpected senders. Passwords come from a secrets store, one per container. I'd add message signatures only when messages cross a trust boundary or must be verifiable later.

**En castellano:** las capas (TLS, quién eres, qué puedes, quién publicó) y "confiar en el *broker* o firmar" con su cuándo.
</details>

<details>
<summary>"Isn't 'asynchronous REST' enough? How does async request-reply over HTTP compare to a queue?" (<i>Asynchronous request-reply</i> por HTTP frente a una cola)</summary>

**In English:** There's no asynchronous REST protocol; there's the asynchronous request-reply pattern. Over HTTP, the server accepts the request with 202 Accepted, a Location header with the status URL and Retry-After, and the client polls that URL or exposes a callback endpoint. The server must store the job state, the client retries the POST with an idempotency key if the server is down, and a callback needs its own authentication and an allow-list of URLs. Over a queue, the requester publishes a command with a correlation ID and a durable reply-to queue and moves on; the queue absorbs bursts and outages, the broker handles retries and dead-lettering, and the requester keeps the state, so the worker can be stateless. I use HTTP for clients that don't share a broker, like the browser or third parties, and the queue between my own services.

**En castellano:** "no hay REST asíncrono, hay un patrón", las dos formas con su tabla y el ejemplo de Gastos (el navegador con el 202, el maquetador con la cola).
</details>

<details>
<summary>"What are quorum queues, and why use them?" (¿Qué son las <i>quorum queues</i>?)</summary>

**In English:** They're RabbitMQ's replicated, durable queue type, based on the Raft consensus algorithm: a message is confirmed to the publisher only once a majority of the queue's replicas have it. They replaced classic mirrored queues, which were removed in RabbitMQ 4. Besides replication, they bring features I rely on: a delivery limit, 20 by default since 4.0, after which a message that keeps failing is dead-lettered instead of looping, and optional at-least-once dead-lettering. They're always durable and are the recommended type for anything important. On a single node they don't give you fault tolerance, so in production you'd run at least three nodes; in my single-machine setup I still use them for the delivery limit and the policies.

**En castellano:** Raft, el `delivery-limit` y la honestidad del nodo único.
</details>

<details>
<summary>"How do you evolve a message schema without downtime?" (¿Cómo cambias un mensaje sin parar a nadie?)</summary>

**In English:** Expand and contract, consumer first. Only additive, backward-compatible changes, like a new field with a new number in Protobuf, checked by buf breaking in CI, and consumers that ignore unknown fields. I version the payload in a header. The consumer is deployed first and understands both the old and the new version, because old messages may still be waiting in queues or delay queues; then the producer starts sending the new version; only when no consumer of the old version is left do I drop the old field or header. A version the consumer doesn't know goes to the dead letter queue instead of being guessed. Contract tests on both sides, message pacts in my case, catch a breaking change before deploying.

**En castellano:** "consumidor primero, productor después, retirar al final", y que una versión desconocida no se adivina.
</details>
