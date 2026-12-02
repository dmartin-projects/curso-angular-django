# 118 · Microservicios (I): extraer un servicio, el maquetador, por gRPC

> **Parte 9 · Microservicios.** Se lee después del 108: se apoya en el código de las Partes 7 y 8 (por ejemplo, el `token_view.py` del 104, que amplían el 119 y el 123). Este módulo abre la Parte: su §0 empieza con **el mapa** de cómo se comunican los servicios (las dos familias, los patrones, la autenticación entre servicios, cuándo separar uno), que los módulos 119-124 desarrollan uno a uno.
>
> **Objetivo:** sacar de Django la generación del PDF del informe mensual a un **servicio propio, el `maquetador`**, sin un "día del gran cambio" (*strangler fig*). Django le manda los **datos** del informe por **gRPC** (*gRPC Remote Procedure Calls*: llamadas a otro proceso sobre HTTP/2; no el HTML), con un contrato Protobuf versionado y comprobado con `buf` en el CI; el servicio tiene la misma arquitectura hexagonal que estadísticas (89), su plantilla Jinja2 + Babel con el CSS del 78 y WeasyPrint en un *pool* de procesos. Y todo lo que una llamada por la red necesita y una llamada local no: ***deadlines*** que viajan con la llamada, ***retry policy*** solo para `UNAVAILABLE` (lo que casi siempre no llegó a empezar), ***circuit breaker*** por destino, ***load shedding*** (`RESOURCE_EXHAUSTED`), ***health checking***, canales creados **después** del *fork* de Celery, una vista previa síncrona que responde 503 cuando el servicio no puede, y la primera capa de autenticación entre servicios: un secreto compartido en la *metadata* y una red de Docker interna.
>
> **El código de referencia** está en los *commits* `118` (`d0022a4`) y `118 ejercicios` (`551e589`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* de Django se generan sobre ese repo, que también tiene las Partes 7 y 8: en las listas largas hay líneas de contexto del asistente (`openai`, `(infrastructure.llm)`…). Lo que añades son las líneas con `+` y, en esas listas, solo lo de este módulo (`grpc`, `google`, `(infrastructure.grpc)`). El repo incluye también las soluciones de los ejercicios: si no hiciste alguno, puede que un *diff* muestre líneas de contexto que tú no tienes; aplica a mano solo las líneas `+` y `-` en su sitio (el resto del módulo no depende de esos ejercicios).
>
> **Módulos que se aplican:** 26 (Celery y RabbitMQ), 31 (tests), 64 (Docker), 66 (CI), 74 (el *circuit breaker* en Redis), 76 (WebSocket), 78 (el PDF del informe y el 202 con `Location`), 84 (OpenTelemetry), 85 (Kafka, *outbox*, el servicio de estadísticas), 86 (despliegue, secretos e IAM), 86b (la Lambda y su petición firmada), 88c (el *port* `IMaquetador` con los datos del informe), 89 (hexagonal en un servicio que no es Django), 90 (OAuth 2.0, JWKS, *client credentials*) y 92 (las cabeceras de un error de dominio).
>
> **Documentación oficial:** [gRPC: *core concepts*](https://grpc.io/docs/what-is-grpc/core-concepts/) · [gRPC: *deadlines*](https://grpc.io/docs/guides/deadlines/) · [gRPC: *retry*](https://grpc.io/docs/guides/retry/) y [gRFC A6](https://github.com/grpc/proposal/blob/master/A6-client-retries.md) · [gRPC: *status codes*](https://grpc.io/docs/guides/status-codes/) · [gRPC: *health checking*](https://grpc.io/docs/guides/health-checking/) · [gRPC: *reflection*](https://grpc.io/docs/guides/reflection/) · [gRPC: *authentication*](https://grpc.io/docs/guides/auth/) · [gRPC Python (`grpc.aio`)](https://grpc.github.io/grpc/python/) · [gRPC: *fork support*](https://github.com/grpc/grpc/blob/master/doc/fork_support.md) · [Protocol Buffers: proto3](https://protobuf.dev/programming-guides/proto3/) · [Protocol Buffers: *dos and don'ts*](https://protobuf.dev/programming-guides/dos-donts/) · [buf: reglas de *lint*](https://buf.build/docs/lint/rules/) y de [*breaking changes*](https://buf.build/docs/breaking/rules/) · [Martin Fowler: *Strangler Fig*](https://martinfowler.com/bliki/StranglerFigApplication.html) · [Azure Architecture Center: *Bulkhead*](https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead) y [*Asynchronous Request-Reply*](https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply) · [microservices.io: patrones](https://microservices.io/patterns/) · [Docker Compose: redes `internal`](https://docs.docker.com/reference/compose-file/networks/#internal) · [Babel](https://babel.pocoo.org/en/latest/) · [Jinja2: extensión i18n](https://jinja.palletsprojects.com/en/stable/extensions/#i18n-extension) · [WeasyPrint](https://doc.courtbouillon.org/weasyprint/stable/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Es más larga que la de otros módulos porque abre una Parte entera: primero **el mapa** (unos veinte minutos), que te sirve para los siete módulos y para cualquier entrevista sobre microservicios; después, **lo propio de este módulo** (otros diez). Cada tema del mapa tiene su detalle en el §0 del módulo que lo construye.

### Parte 9: el mapa

#### Las dos familias: síncrona y asíncrona

Cuando un servicio necesita algo de otro, hay dos maneras de pedirlo, y casi todo lo demás sale de esa elección.

![Las dos familias: síncrona (Django espera la respuesta del maquetador) y asíncrona, con una cola punto a punto (un comando lo procesa un consumidor) o un log de eventos (cada grupo de consumidores lee cada hecho)](img/118-familias.svg)

- **Síncrona (*request/response*).** El que llama **espera** la respuesta: REST (*Representational State Transfer*) sobre HTTP, o **gRPC**. Es lo natural cuando hay alguien esperando el resultado (una persona delante de la pantalla). El precio es el ***temporal coupling*** (acoplamiento temporal): si el otro no está o va lento, el que llama falla o va lento con él. Por eso toda llamada síncrona necesita sus defensas: ***timeout*** (en gRPC, ***deadline***), ***retries*** con *backoff*, ***circuit breaker*** y ***bulkhead***.
- **Asíncrona (*messaging*).** El que llama deja un mensaje en un ***broker*** y sigue; otro lo procesa cuando puede. Hay dos formas, y no se deben confundir:
  - **Cola punto a punto** (RabbitMQ, SQS, el *Simple Queue Service* de AWS): sirve para **encargar trabajo**. El mensaje es un ***command*** ("haz este PDF"), lo procesa **uno** de los consumidores (***competing consumers***) y, cuando confirma (*ack*), desaparece.
  - ***Event streaming* / *pub/sub*** (Kafka): sirve para **avisar de que algo pasó**. El mensaje es un ***event*** ("se guardó un movimiento"), lo lee **cada** *consumer group* que le interese, a su ritmo, y el *log* se queda: se puede releer (*replay*).

Una analogía: la síncrona es **una llamada de teléfono** (si no lo coge, no hay conversación); la cola es **la bandeja de pedidos de una cocina** (el camarero deja la comanda y vuelve a la sala; la coge el primer cocinero libre); el *pub/sub* es **el tablón de anuncios** (se cuelga una vez y lo lee quien pase, cuando pase).

Las empresas **combinan las dos**: síncrono donde alguien espera, asíncrono donde se puede esperar o hay que absorber ráfagas. Gastos también, como verás en el mapa.

| | Síncrona (REST, gRPC) | Cola punto a punto (RabbitMQ, SQS) | *Pub/sub* (Kafka) |
|---|---|---|---|
| Qué viaja | Una petición y su respuesta | Un *command*: "haz esto" | Un *event*: "esto pasó" |
| Quién lo procesa | El servidor al que llamas | **Uno** de los consumidores | **Cada** *consumer group* |
| Si el otro está caído | Fallas ahora (o reintentas) | El mensaje espera en la cola | El evento espera en el *log* |
| Ráfagas | Las sufre el servidor (o las rechaza) | Las absorbe la cola | Las absorbe el *log* |
| Consistencia | Inmediata: tienes la respuesta | Eventual | Eventual |
| Después de procesarlo | — | Desaparece | Se queda (retención o *compaction*) |
| Defensas típicas | *Deadline*, *retry*, *circuit breaker*, *bulkhead* | *Ack*, *retries* con espera, DLQ (*dead letter queue*), consumidor idempotente | *Offsets* manuales, consumidor idempotente, DLQ |

#### Cuatro confusiones habituales

| Se oye | Lo correcto |
|---|---|
| "gRPC es asíncrono porque usa HTTP/2 y *streaming*" | gRPC es **síncrono**: el cliente espera la respuesta (o el *stream*) de **ese** servidor, y si no está, falla. Que la librería tenga una API `async` (`grpc.aio`) o que la respuesta llegue en trozos no cambia la familia: eso es cómo esperas, no si dependes del otro. |
| "REST es para lo síncrono y RabbitMQ para lo asíncrono, así que usar RabbitMQ me da desacoplamiento" | RabbitMQ es asíncrono, sí. Pero si el que encarga se queda bloqueado esperando la respuesta en una cola temporal (el RPC del tutorial de RabbitMQ), has vuelto a la familia síncrona, con más piezas. Lo que desacopla es **no esperar**: el estado del encargo se guarda y la respuesta se procesa cuando llegue. |
| "REST asíncrono: convierto mi API en asíncrona" | No existe un "REST asíncrono" como protocolo: es el patrón ***asynchronous request-reply***. El servidor acepta con `202 Accepted`, una cabecera `Location` (dónde mirar el estado) y `Retry-After`; el cliente **sondea** (*polling*) o recibe un ***callback***. Gastos ya lo usa: pedir un informe (78) responde 202 con `Location` y avisa por WebSocket cuando está. |
| "Kafka es una cola más rápida" | Kafka es un ***log***: los mensajes no se borran al leerlos, el orden se garantiza por partición y cada *consumer group* lleva su propio *offset*. Para repartir trabajo entre *workers* sirve, pero su punto fuerte es que **varios** consumidores lean **los mismos hechos**, ahora o dentro de un mes. |

#### El mapa de Gastos

Gastos ya es un sistema distribuido pequeño: el navegador, Django con sus *workers*, el servicio de estadísticas, la Lambda de los tickets y tres *brokers*. La Parte 9 añade un servicio (el maquetador) y tres formas de hablar que todavía no tiene.

![El mapa de comunicación de Gastos: navegador, Django (web y workers), estadísticas, Kafka, SQS y la Lambda, y lo que añade la Parte 9: gRPC al maquetador (118), REST M2M a estadísticas (119) y encargos por RabbitMQ (122)](img/118-mapa.svg)

| Quién → quién | Familia y patrón | Protocolo | Autenticación | Módulo |
|---|---|---|---|---|
| Navegador → Django | Síncrona; el informe bajo demanda es *asynchronous request-reply* (202 + `Location` + `Retry-After`, y aviso por WebSocket) | REST + WebSocket | JWT (*JSON Web Token*) de la SPA (*single-page application*) firmado con RS256, *refresh* en una *cookie* `HttpOnly`; para el WebSocket, un ticket de un solo uso | 35, 73, 76, 78 |
| Navegador → estadísticas | Síncrona, solo lectura | REST (FastAPI) | El **mismo** JWT de la SPA (audiencia `gastos-estadisticas`), validado en local con el JWKS (*JSON Web Key Set*) de Django | 85, 90 |
| Django → estadísticas | Asíncrona, *pub/sub*: ***event-driven*** con ***choreography***. ***Transactional outbox*** + *relay*, CQRS (*Command Query Responsibility Segregation*) con su ***projection***, ***eventual consistency***. **Django nunca llama a estadísticas** | Kafka | Ninguna todavía: la red privada de Docker (121 lo cambia) | 85, 89 |
| Django ↔ Lambda de tickets | Asíncrona: cola de trabajo + ***callback*** a la API | SQS + HTTPS | Petición firmada con HMAC (*hash-based message authentication code*) SHA-256: momento, método, ruta y cuerpo, con una ventana de 300 s | 86b |
| Monitor de colas → Django | Síncrona, M2M (*machine to machine*) | REST | OAuth 2.0 *client credentials*, *token* opaco con su *scope* | 90 |
| `gastos-cli` → Django | Síncrona, en nombre de una persona | REST | OAuth 2.0 *authorization code* + PKCE | 90 |
| Django web → *workers* | Tareas del **mismo** código (no es entre servicios) | AMQP (Celery sobre RabbitMQ) | El usuario de RabbitMQ (122 le da permisos mínimos y TLS) | 26, 71 |
| Django → APIs externas (la IA de los tickets) | Síncrona con *timeout*, *retries* y *circuit breaker* | HTTPS | Claves de API | 27, 74 |
| **Django → maquetador** | **Síncrona** (la vista previa, con una persona esperando) | **gRPC** | **118**: secreto compartido en la *metadata* + red interna. **119**: JWT de servicio. **120**: mTLS | **118**-120 |
| **Django → estadísticas** | **Síncrona M2M**, en su propio nombre: el informe del día 1, sin persona (***trusted subsystem***) | **REST** | *Client credentials* con `private_key_jwt`; JWT con `aud` y `scope` | **119** |
| **Django → maquetador → Django** | **Asíncrona**: *command* punto a punto con su respuesta (*request-reply* por mensajes), ***claim check***, ***process manager*** | **RabbitMQ** | Un usuario por servicio, *vhost* propio, permisos mínimos, TLS, `user_id` validado por el *broker* | **122** |
| **Django → estadísticas, por una persona** | Síncrona, *on-behalf-of* (OBO) | REST | ***Token exchange*** (RFC 8693) | **123** |

Lo que añade cada módulo de la Parte:

| Módulo | Qué añade |
|---|---|
| **118** (este) | El maquetador como servicio, gRPC con contrato Protobuf y `buf`, *deadlines*, *retry policy*, *circuit breaker*, *load shedding*, *health checking*; la vista previa síncrona; la primera capa de autenticación (secreto compartido + red interna) |
| **119** | Identidad de servicio con OAuth 2.0: *client credentials*, JWT de *access token* (RFC 9068) con `aud` y `scope`, `private_key_jwt`; el JWT sustituye al secreto del maquetador; REST síncrono Django → estadísticas |
| **120** | mTLS (*mutual TLS*) con una CA (*certificate authority*) interna, y un secreto por servicio |
| **121** | Kafka con identidad: SASL/SCRAM, TLS y ACLs (*access control lists*) por *topic* y *consumer group* |
| **122** | Comandos por RabbitMQ entre servicios: la segunda entrada del maquetador, *outbox* de comandos, *inbox*, *process manager*, DLQ; RabbitMQ con usuarios y permisos, también para Celery; el 202 + `Location` comparado con la cola |
| **123** | En nombre de alguien: *token exchange* (RFC 8693) |
| **124** | Observabilidad, E2E (*end-to-end*) y producción entre servicios |

#### Los patrones, por su nombre

En una entrevista se nombran. Estos son los que verás en la Parte 9 (o ya has visto), con el sitio de Gastos donde aparecen:

| Patrón | Qué resuelve | En Gastos |
|---|---|---|
| ***Transactional outbox*** | Publicar un mensaje **si y solo si** se guarda el cambio: se escribe en una tabla de la misma transacción y otro proceso (el *relay*) lo publica | Eventos a Kafka (85, 88c); comandos a RabbitMQ (122) |
| ***Polling publisher*** frente a **CDC** (*change data capture*) | Cómo sale el *outbox*: un proceso que lee la tabla cada poco, o una herramienta (Debezium) que lee el *log* de la base de datos (el WAL, *write-ahead log*, de PostgreSQL) | *Polling publisher* (`SELECT … FOR UPDATE SKIP LOCKED`, 85); Debezium, como alternativa de empresa |
| **CQRS** y ***projections*** | Separar escritura y lectura; el lado de lectura es una vista construida con los eventos | Las tablas de estadísticas (85, 89) |
| ***Database per service*** | Cada servicio es dueño de sus datos; nadie lee la base de datos de otro | Estadísticas tiene la suya; el maquetador no necesita ninguna (es una función: datos → PDF) |
| ***API gateway*** | Un único punto de entrada que enruta, termina TLS y aplica políticas | Caddy delante de Django y estadísticas (86) |
| ***Distributed tracing*** | Seguir una petición a través de los servicios (`traceparent`) | OpenTelemetry (84), Kafka (85), gRPC (este módulo) |
| ***Saga*** (orquestación o coreografía) y ***compensating actions*** | Una operación de negocio que escribe en varios servicios sin transacción distribuida: cada paso tiene su acción que lo deshace | Gastos no tiene una operación así (y no se inventa); la idea aparece en el *process manager* del 122 |
| ***Process manager*** | Un objeto con estados que coordina los pasos de un proceso largo y sus *timeouts* | `InformeMensual` con el encargo al maquetador (122) |
| ***Claim check*** | No meter un archivo grande en un mensaje: se guarda aparte y el mensaje lleva su referencia | El PDF en S3 y su clave en la respuesta (122); la foto del ticket en el 86b |
| ***Inbox*** / ***idempotent consumer*** | Procesar dos veces el mismo mensaje no cambia nada | La proyección por versión (85); la respuesta del maquetador (122) |
| ***At-least-once*** | Lo que garantizan Kafka, RabbitMQ y SQS: un mensaje puede llegar dos veces, nunca cero | Por eso todo consumidor de Gastos es idempotente |
| **DLQ** (*dead letter queue*) | Apartar el mensaje que nunca se podrá procesar (*poison message*) para que no bloquee a los demás | `estadisticas.aparcados` (85), la DLQ de SQS (86b), la de RabbitMQ (122) |
| ***Circuit breaker*** | Dejar de llamar a un servicio caído durante un rato en vez de esperar su *timeout* en cada petición | La IA de los tickets (74) y el maquetador (este módulo) |
| ***Bulkhead*** | Compartimentos estancos: que una parte saturada no hunda a las demás | La cola `ocr` propia (74); el maquetador en su contenedor, con su límite de memoria y su *pool* (este módulo) |
| ***Strangler fig*** | Sustituir una parte de un sistema poco a poco, con las dos versiones conviviendo | El maquetador (este módulo) |

#### Cómo se autentican los servicios entre sí

Es una de las preguntas de entrevista más frecuentes sobre microservicios, y la respuesta corta es: **la red no es una identidad**. Que un contenedor esté en tu red privada no dice quién es ni qué puede hacer; si otro contenedor de esa red se ve comprometido, puede llamar a todo lo que no pida nada más. Por eso cada llamada lleva una prueba de **quién llama**, además de la red (***defense in depth***; llevado al extremo, ***zero trust***).

**Las que ya hay en el curso**, y qué protege cada una:

| Forma | Cómo funciona | Dónde | Qué no protege |
|---|---|---|---|
| **JWT del usuario propagado** | El servicio recibe el mismo JWT que la SPA mandó a Django y lo valida con el JWKS | Navegador → estadísticas (85, 90) | Un *token* con varias audiencias sirve contra todas ellas; no sirve cuando no hay persona (un proceso del día 1) |
| **Petición firmada (HMAC)** | Quien llama firma momento, método, ruta y cuerpo con un secreto compartido; quien recibe recalcula la firma y comprueba la ventana de tiempo. Es lo que hacen los *webhooks* de Stripe (`Stripe-Signature`) y GitHub (`X-Hub-Signature-256`), y la idea de SigV4 (*Signature Version 4*) de AWS | Lambda → Django (86b) | El secreto es simétrico: quien verifica también podría firmar; hay que repartirlo y rotarlo en los dos lados |
| **Secreto compartido en una cabecera** | Una cabecera con un valor que solo conocen los dos | Vercel → Caddy (`X-Origen-Vercel`, 86); Django → maquetador (este módulo) | Es estático (sin caducidad ni audiencia), igual para todos los que llaman y, sin TLS, viaja en claro |
| **Identidad de la plataforma** | El servicio no guarda secretos: la plataforma le da credenciales temporales por su rol (IAM, *Identity and Access Management*) | La EC2 lee SSM y entra en Aurora con su rol (86); la Lambda con el suyo (86b) | En Gastos, todos los contenedores de la EC2 comparten el rol de la máquina (lo trata el 120) |
| **OAuth 2.0 *client credentials*** | El servicio pide al *authorization server* un *token* con su propia identidad y lo manda como `Bearer` | Monitor de colas → Django (90) | Con un `client_secret`, ese secreto viaja en cada petición de *token* |

**Las que se usan en empresa para máquina a máquina:**

| Forma | Qué aporta | En la Parte 9 |
|---|---|---|
| **OAuth 2.0 *client credentials*** (RFC 6749 §4.4) con **`private_key_jwt`** (RFC 7523) | El servicio se autentica ante el *authorization server* (AS) con una aserción firmada con **su clave privada**, que caduca en segundos y no se puede repetir; el AS solo guarda la clave pública. Mejor que un `client_secret` | 119 |
| **JWT de servicio** con `aud` y `scope` (RFC 9068) | El destino lo valida **en local** (firma con el JWKS, `iss`, `aud`, `exp`, `scope`) sin preguntar al AS en cada llamada; un *token* por audiencia, así que un *token* para estadísticas no vale en el maquetador | 119 |
| **mTLS** (*mutual TLS*), a mano o con una ***service mesh*** (Istio, Linkerd) | Los dos extremos presentan un certificado: identidad en el **transporte** (quién se conecta), además del *token* (qué puede hacer). Una *mesh* lo hace sin tocar el código | 120 (la *mesh*, como alternativa de empresa) |
| **SPIFFE** (*Secure Production Identity Framework For Everyone*) / SPIRE | Una identidad estándar para cada *workload* (`spiffe://dominio/servicio`), en certificados o JWT que la plataforma emite y rota sola | 120, como alternativa |
| **Identidad de la plataforma** por tarea | Un rol de IAM por contenedor (ECS *task roles*, la *Pod Identity* de EKS, *Elastic Kubernetes Service*) o la *workload identity* de GCP y Azure: sin secretos en el servicio | 120, como lo que cambiaría en una empresa |

**Y cuando el servicio llama en nombre de una persona** (la vista previa con datos de estadísticas), hay tres opciones:

| | Reenviar el JWT de la persona | ***Trusted subsystem*** | ***Token exchange*** (RFC 8693) |
|---|---|---|---|
| Cómo | Django pasa el JWT que recibió | Django llama con **su** *token* de servicio y dice de qué hogar se trata | Django cambia el *token* de la persona por uno nuevo para el destino, con `sub` = la persona y `act` = Django |
| Quién decide el permiso | El destino, con la persona | **Django**: el destino se fía | El destino, con la persona, y sabe quién actúa |
| Riesgo | Un *token* con varias audiencias se reutiliza contra otra API; un *token* opaco (el de `gastos-cli`) no se puede reenviar | ***Confused deputy***: un fallo en Django da acceso a cualquier hogar | Más piezas: un *grant* nuevo y una política de quién puede cambiar qué |
| En Gastos | SPA → estadísticas (85) | El informe del día 1, sin persona (119) | La vista previa con estadísticas (123) |

Una regla que vale para todas: **nunca se mete el *token* de una persona en un mensaje de cola**. Caduca antes de procesarse y queda guardado en el *broker*. En lo asíncrono, quién pidió el encargo viaja como **datos** (`hogar_id`, `pedido_por`), y la confianza la da un *broker* autenticado.

#### Un *broker* también necesita identidades

Un *broker* sin autenticación, protegido solo porque está en la red privada, **no es aceptable en una empresa**: cualquier proceso de esa red podría publicar un evento falso ("se guardó este movimiento") o leer todos los datos que pasan por él. Por eso, en Gastos, **todo con autenticación; nada se fía solo de la red** (lo ponen el 121 para Kafka y el 122 para RabbitMQ).

| | Kafka | RabbitMQ |
|---|---|---|
| Quién eres | SASL (*Simple Authentication and Security Layer*) con SCRAM-SHA-512 (*Salted Challenge Response Authentication Mechanism*: usuario y contraseña, y el *broker* no guarda la contraseña) u OAUTHBEARER (un JWT); o mTLS; en Amazon MSK (*Managed Streaming for Apache Kafka*), IAM | Un usuario **por servicio** (y sin el `guest` de fábrica); o un certificado de cliente |
| Cifrado | TLS (`SASL_SSL`) | TLS (puerto 5671) |
| Qué puedes hacer | ACLs por *topic* y por *consumer group*: `Write` solo para quien publica, `Read` solo para quien consume | Un *vhost* por ámbito y permisos `configure` / `write` / `read` (expresiones regulares sobre los nombres de *exchanges* y colas), los mínimos |
| Quién publicó | El principal de la conexión | La propiedad `user_id` del mensaje, que RabbitMQ **comprueba** que coincide con el usuario conectado |

#### Celery entre servicios: no

Celery es perfecto **dentro** de un servicio (Django y sus *workers*: el mismo código, el mismo despliegue). **Entre** servicios, no:

- El mensaje es **el formato de Celery**: el nombre de una función del otro equipo (`informes.tasks.generar…`), la forma de sus `args` y `kwargs` y las cabeceras de su protocolo. El que consume tiene que ser Python, con Celery y con una versión compatible. Eso es compartir código, no comunicar servicios.
- No hay un esquema que validar ni versionar: renombrar una tarea rompe al otro sin aviso.
- Los *retries*, los *acks* y el *result backend* (otra base de datos compartida) los decide la configuración de cada lado.

Entre servicios, **mensajes con contrato propio** (Protobuf o JSON Schema, descritos con AsyncAPI), publicados con un cliente del *broker* (kombu, aio-pika). Cada servicio puede seguir usando Celery por dentro. Es lo que hace el 122.

#### Cuándo separar un servicio (y por qué Gastos lo hace)

**Monolito primero** (Martin Fowler lo llama *MonolithFirst*): un monolito bien modulado (el hexagonal de la Parte 6) se cambia, se prueba y se despliega mucho más fácil que diez servicios. Se separa un servicio cuando hay **una razón concreta**:

| Razón | Ejemplo |
|---|---|
| **Escala de otra manera** | El día 1 a las 7:00 se generan los informes de todos los hogares de golpe: una ráfaga de CPU que no tiene nada que ver con la carga de la API |
| **Dependencias de sistema propias** | WeasyPrint necesita Pango, HarfBuzz y fuentes: fuera de la imagen de Django, esa imagen es más pequeña, con menos CVE (*Common Vulnerabilities and Exposures*) y se parchea sin tocar los PDF |
| **Otro equipo** | En una empresa, "documentos" suele ser un equipo que hace facturas, extractos e informes para varios productos |
| **Otro ritmo de despliegue** | Cambiar la plantilla del PDF no debería obligar a desplegar la API |
| **Aislamiento de seguridad** (*blast radius*) | Convertir HTML en PDF es un clásico de SSRF (*server-side request forgery*); un servicio sin las credenciales de la base de datos de Django limita el daño |

Si ninguna se cumple, separar solo añade latencia, fallos parciales, contratos que versionar y más cosas que desplegar y vigilar.

**Con honestidad: Gastos no lo necesita.** Un hogar, o unos cientos, no justifican un servicio de PDF; el monolito con su cola `default` lo hace bien. La Parte 9 lo hace **para aprender** a hacerlo como en una empresa, con un caso que tiene las razones de verdad (la ráfaga, Pango, el SSRF), aunque a esta escala no pesen. Es la misma honestidad que el "Qué cambiaría en una empresa" del 85.

#### Lo que una empresa añadiría

Cosas que la Parte 9 explica pero no monta, porque necesitan varios equipos, varios repositorios o un presupuesto:

- **Schema registry** (Confluent, Apicurio): un servicio que guarda las versiones de los esquemas de los mensajes y rechaza un cambio incompatible antes de publicarlo.
- **Pact Broker**: guarda los *contract tests* de cada consumidor y responde a `can-i-deploy` ("¿puedo desplegar esta versión sin romper a nadie?").
- **Service mesh**: mTLS, *retries*, *timeouts* y métricas en un *sidecar* (un contenedor *proxy* junto a cada servicio) o en el nodo, sin tocar el código.
- **Un rol por tarea** (ECS, EKS): cada contenedor con sus permisos de AWS, y no los de la máquina.
- **Kubernetes**: el orquestador donde suele vivir todo lo anterior.

### El problema de este módulo, con un ejemplo que ya conoces

El informe mensual del 78 se genera en un *worker* de Celery: el *use case* reúne los datos del mes (88c) y se los da a `MaquetadorWeasyPrint`, que pinta el HTML y lo convierte en PDF con WeasyPrint. Funciona, y para Gastos es la forma adecuada. Pero piensa en una empresa con miles de hogares:

- **El día 1 a las 7:00** la coordinadora encola un informe por hogar. Cada PDF son 1-2 s de CPU, en la misma cola `default` donde van las importaciones y los presupuestos: durante una hora, todo lo demás espera.
- **La imagen de Django lleva Pango, HarfBuzz y fuentes** solo para eso. Cada CVE de una de esas librerías obliga a reconstruir y desplegar la API entera.
- **Convertir HTML en PDF es una superficie de ataque** (una URL en el HTML podría pedir `http://169.254.169.254/…`, el servicio de metadatos de la EC2). Está cerrada (`url_fetcher` solo admite `data:`), pero si algo falla, el proceso que lo sufre tiene las credenciales de la base de datos.
- Y ahora se quiere una **vista previa**: el PDF del mes **al momento**, con la persona esperando delante de la pantalla. Ahí no vale "te avisamos cuando esté".

Sacar el PDF a un servicio resuelve las tres primeras. Pero en cuanto el PDF está **al otro lado de la red**, aparecen los problemas que una llamada a una función no tiene: el servicio puede no estar, ir lento, estar saturado, o recibir datos que no entiende; y hay que saber **quién** lo llama. Cada pieza de este módulo responde a una de esas preguntas:

- **Qué se manda y cómo se versiona**: un contrato Protobuf con los **datos** del informe, comprobado con `buf` en el CI (§2).
- **Cómo se cambia sin romper nada**: el *strangler fig*, con un ajuste que elige el *adapter* (§10).
- **Cuánto se espera**: un *deadline* en cada llamada, que el servidor respeta (§7, §10).
- **Qué se reintenta**: solo `UNAVAILABLE`, en la configuración del canal (§10).
- **Qué pasa si está caído**: un *circuit breaker* por destino y un 503 con `Retry-After` en la vista previa (§10, §11).
- **Qué pasa si está saturado**: `RESOURCE_EXHAUSTED` al momento, en vez de una cola infinita (§7).
- **Quién llama**: un secreto en la *metadata*, en una red interna (§7, §9).

### Por qué el maquetador

De todo Gastos, el PDF es el mejor candidato a servicio, porque tiene **casi todas las razones de la tabla anterior** a la vez: ráfaga propia (el día 1), dependencias de sistema propias (Pango), superficie de ataque propia (SSRF) y, en una empresa, un equipo propio ("documentos"). Y su nombre ya existe: es el *port* `IMaquetador` del 88c, que recibe los datos del informe y devuelve los bytes del PDF. Un servicio que cumple ese *port* es **otro *adapter***, y el *use case* ni se entera.

Lo que **no** lo justifica es el rendimiento de Gastos: un hogar no lo necesita. Se hace para aprender.

### *Strangler fig*: el servicio nuevo crece junto al viejo

La higuera estranguladora crece alrededor de un árbol hasta que puede sostenerse sola. En software, ***strangler fig pattern*** es **sustituir una parte de un sistema poco a poco**: la versión nueva convive con la vieja, se le manda tráfico de forma controlada y la vieja se retira cuando ya no la usa nadie. Lo contrario es el *big bang*: un día se apaga lo viejo y se enciende lo nuevo, y si algo falla, falla todo.

![Strangler fig en tres etapas: hasta ahora, solo el adapter local; en este módulo, el local y MaquetadorGrpc elegidos con INFORMES_MAQUETADOR; al final, solo el servicio y Pango fuera de la imagen de Django](img/118-strangler.svg)

- **El *port* es la costura.** `GenerarInformeUseCase` habla con `IMaquetador`; `INFORMES_MAQUETADOR=local|grpc` elige en el *composition root* quién lo cumple. Volver atrás es cambiar un ajuste.
- **Producción sigue con el local** en este módulo (`prod.py` lo exige): el maquetador todavía no tiene la identidad ni el cifrado de producción (119, 120).
- **El modo sombra** (ejercicio 1) genera los dos PDF, entrega el local y **compara el texto**: así se sabe que el servicio dice lo mismo antes de darle el tráfico de verdad.
- **Pango sale de la imagen de Django** solo cuando se retire el *adapter* local; mientras exista, lo necesita.

### Contrato con datos, no con HTML

Hay dos maneras de partir el PDF en dos servicios, y la elección decide qué es el contrato:

| | A: Django manda HTML (un servicio genérico HTML → PDF) | **B: Django manda los datos; el servicio tiene la plantilla** (la elegida) |
|---|---|---|
| El contrato | Una cadena: cualquier cambio de la plantilla viaja sin control | Mensajes Protobuf con tipos (`Decimal`, `Fecha`, `optional`), versionables y comprobables con `buf breaking` |
| Quién formatea números y fechas | Django (sus *templates* y su i18n) | El servicio (Jinja2 + Babel) |
| De quién son las cifras | De Django | **También de Django**: las mismas consultas que el *dashboard* (78, 88c). El servicio es una **función pura**: datos → PDF |
| Se parece a | Gotenberg (comprar una pieza genérica: *buy*) | Un servicio de documentos de empresa (construir: *build*) |
| Lo que enseña | Poco nuevo | Contratos, versionado y quién es dueño de qué |

Con B, el servicio **valida** lo que le llega: es otro servicio, con su propio ciclo de despliegue, y no se fía de quien lo llama. Un color que no es `#rrggbb` acabaría dentro de un atributo `style` (inyección de CSS), así que el dominio del maquetador lo rechaza (`INVALID_ARGUMENT`).

### Por qué gRPC aquí

**gRPC** es un *framework* de RPC (*remote procedure call*): defines el servicio y sus mensajes en un archivo `.proto`, un compilador (`protoc`) genera el código del cliente y del servidor, y la llamada parece una función (`stub.MaquetarInforme(peticion, timeout=6)`). Por debajo va sobre **HTTP/2**, con los mensajes en **Protobuf** (binario).

| | REST + JSON (estadísticas) | gRPC + Protobuf (maquetador) |
|---|---|---|
| Contrato | OpenAPI (FastAPI lo genera del código) | El `.proto` es la fuente; el código se genera de él. `buf lint` y `buf breaking` en el CI |
| Formato | JSON (texto) | Protobuf (binario): un PDF va en `bytes`, sin base64 |
| Respuestas grandes | Una respuesta (o *chunked*) | ***Server streaming***: el PDF en trozos, sin el límite de 4 MB por mensaje de gRPC |
| Tiempo máximo | Un *timeout* del cliente; el servidor no lo sabe | Un ***deadline*** que **viaja** con la llamada (`grpc-timeout`): el servidor sabe cuánto le queda a quien espera |
| Errores | Códigos HTTP + RFC 9457 | `grpc.StatusCode`: `INVALID_ARGUMENT`, `DEADLINE_EXCEEDED`, `RESOURCE_EXHAUSTED`, `UNAVAILABLE`, `UNAUTHENTICATED`… |
| *Retries* | Una librería (`tenacity`) | ***Retry policy*** en la configuración del canal |
| Desde el navegador | Sí | No (haría falta gRPC-Web): por eso gRPC se usa **entre servicios** |
| Depurar | `curl` | `grpcurl` (con ***reflection*** encendida, solo en desarrollo) |

Para el maquetador encaja: tráfico **interno**, un contrato fuerte, un resultado binario y grande, y un *deadline* que el servidor puede usar para no trabajar en balde. Estadísticas ya enseña REST, FastAPI y OpenAPI: gRPC no repite nada.

### La idea en una imagen: una llamada con *deadline*, *retry* y *circuit breaker*

![La vista previa por gRPC: en Django, la view, el use case, el circuit breaker, el canal con su retryPolicy y el interceptor que pone el secreto; en el maquetador, el interceptor que lo comprueba, el servicer que mira el deadline, el use case y el pool de procesos; y qué hace Django con cada código de gRPC](img/118-llamada.svg)

- **Django pone un *deadline*** (6 s en la vista previa, porque la persona no debería esperar más de unos 8 s en total y reunir los datos se lleva hasta 2; 60 s en el *worker*). Viaja en la cabecera `grpc-timeout` y cubre la llamada **entera, reintentos incluidos**: los *retries* no alargan la espera.
- **El servidor lo mira antes de empezar**: si le quedan menos de 2 s, responde `DEADLINE_EXCEEDED` sin maquetar. Empezar un PDF que nadie va a recibir quita CPU a los que sí.
- **Solo se reintenta `UNAVAILABLE`**: casi siempre significa que la llamada no llegó a empezar (no hay servidor, o estaba parando). gRPC no lo garantiza (también llega si la conexión se corta a mitad), pero maquetar es una función pura: repetirla no duplica nada. En una operación que escribe (un cobro), `UNAVAILABLE` no bastaría: haría falta que fuera idempotente. `DEADLINE_EXCEEDED` no (el tiempo ya se gastó) y `RESOURCE_EXHAUSTED` tampoco (el servidor dice que está lleno: insistir es justo lo que no hay que hacer).
- **El *circuit breaker* cuenta lo que dice "no está"** (`UNAVAILABLE`, `DEADLINE_EXCEEDED`, `RESOURCE_EXHAUSTED`): con 5 seguidos se abre y durante 30 s ni se llama. Un `INVALID_ARGUMENT` no cuenta: el servicio está, el error es nuestro.
- **El servidor no acepta más de lo que puede hacer**: con 4 llamadas en curso, la quinta recibe `RESOURCE_EXHAUSTED` en unos milisegundos.

### *Deadline*, *retry policy*, *circuit breaker*, *bulkhead* y *load shedding*

Son cinco defensas distintas; en una entrevista conviene no mezclarlas:

| Pieza | Pregunta que responde | En este módulo |
|---|---|---|
| ***Deadline*** (o *timeout*) | ¿Cuánto espero, como mucho? | 6 s en la vista previa, 60 s en el *worker*; el servidor no empieza con menos de 2 s |
| ***Retry policy*** | ¿Qué fallos repito, cuántas veces y con qué espera? | Solo `UNAVAILABLE`, 3 intentos, *backoff* exponencial de 0,1 s a 1 s con *jitter* (gRPC varía cada espera un ±20 % al azar, para que los clientes no reintenten todos a la vez) |
| ***Circuit breaker*** | ¿Dejo de llamar a un servicio que está fallando? | El de `core` (74), con su estado en Redis (lo comparten web y *workers*), uno por destino: 5 fallos → 30 s abierto → una llamada de prueba |
| ***Bulkhead*** | ¿Puede una parte saturada hundir a las demás? | El PDF en su propio contenedor con su límite de memoria (512 MB) y un *pool* de 2 procesos: una ráfaga de PDF no se come la CPU ni la memoria de la API |
| ***Load shedding*** | ¿Qué hago con lo que no puedo atender? | Rechazarlo al momento (`maximum_concurrent_rpcs` → `RESOURCE_EXHAUSTED`), en vez de dejarlo en una cola sin fondo hasta que venza su *deadline* |

Una analogía para las dos últimas: el ***bulkhead*** son los compartimentos estancos de un barco (si se inunda uno, no se hunde el barco); el ***load shedding*** es el portero de un local lleno, que dice "ahora no" en la puerta en vez de dejar entrar a todos y que nadie pueda moverse.

En la medición del ejercicio 3 (20 llamadas a la vez, con un *deadline* de 3 s, en una máquina de 2 CPU) se ve el porqué: **sin límite** salen los mismos 4 PDF útiles, pero 16 llamadas esperan los 3 s enteros para nada y el servidor gasta CPU en 6 PDF que nadie recibe; **con límite**, el rechazo llega en unos 20 ms y quien llama decide (la vista previa responde 503 y remite al camino del 202).

### gRPC y el *fork* de Celery

Celery (*prefork*) y gunicorn crean sus procesos con `fork()`: el hijo es una copia del padre, con su memoria. Un canal de gRPC es más que memoria: hilos, *sockets* y estado de la librería en C. **Un canal abierto en el padre no vale en el hijo**. Lo comprobado con grpcio 1.85.4 (§15): con un canal heredado y en uso, unos hijos se cuelgan y otros reciben `UNAVAILABLE`, sin un patrón fijo; y `GRPC_ENABLE_FORK_SUPPORT=true` no lo arregla en ese caso.

La regla es la que da la propia documentación de gRPC: **crear los objetos de gRPC después del *fork***. Por eso `Canales` guarda un canal **por destino y por proceso** (`os.getpid()`), creado al primer uso; nada se abre al importar, y si el proceso cambia, los heredados se olvidan sin tocarlos (son del padre).

En el **servidor**, el mismo motivo decide cómo se paraleliza: WeasyPrint es CPU y en buena parte Python, así que con hilos el GIL (*global interpreter lock*) deja hacer un PDF a la vez. Cada PDF va a un `ProcessPoolExecutor` cuyos procesos se crean con **`spawn`** (un intérprete nuevo), no con *fork*, porque el proceso que los crea es un servidor gRPC.

### Quién llama: la autenticación de este módulo

Se construye por capas, y cada capa es correcta para lo que hace:

- **La red decide quién llega.** En `compose.servicios.yaml` el maquetador solo está en la red `servicios`, declarada `internal: true`: sin salida a internet y sin puertos publicados en el Mac. En esa red solo está `dev` (donde corre Django). Desde la red `default` (la de `db`, `redis`…), el nombre `maquetador` ni existe.
- **Un secreto compartido dice que quien llama lo conoce.** Cada llamada lleva `authorization: Bearer <MAQUETADOR_SECRETO>` en la ***metadata*** de gRPC (las cabeceras de la llamada). Un ***server interceptor*** (un *middleware* de gRPC) lo compara con `hmac.compare_digest` antes de llegar al servicio; si falta o no coincide, `UNAUTHENTICATED`. La salud (`grpc.health.v1`) queda libre, porque la consulta Docker.

![Redes y puertos en desarrollo: el Mac solo ve los puertos publicados; la red default con db, redis y los demás; la red servicios, interna, con el maquetador; y dev en las dos](img/118-redes.svg)

**Sus límites, dichos claro:** el secreto es **estático** (sin caducidad ni audiencia), **igual para todos** los que llaman, rotarlo pide cambiarlo **a la vez** en los dos lados y, **sin TLS, viaja en claro** por la red interna. Cualquiera que lo tenga puede llamar. Por eso el maquetador se queda en desarrollo: `prod.py` exige el *adapter* local.

La forma está pensada para las capas siguientes: en el cliente, la cabecera sale de **una función** (`cabecera()`), y en el servidor la comprueba **un interceptor**. En el **119** esa función devuelve un JWT de servicio que se renueva solo (`aud` con la URL interna del maquetador, `https://maquetador.gastos.internal`, y su `scope`), y el interceptor valida su firma, su audiencia y su *scope*: cambia **qué** se manda y **qué** se comprueba, no **dónde**. En el **120**, mTLS cifra el canal y autentica la conexión.

> 🔎 **Por qué un *client interceptor* y no las *call credentials* de gRPC**, que serían lo idiomático (`grpc.metadata_call_credentials`): gRPC **solo manda *call credentials* por un canal seguro**. Por uno sin TLS, la llamada falla con `UNAUTHENTICATED` "*Established channel does not have a sufficient security level to transfer call credential*" (comprobado con grpcio 1.85.4). Con `local_channel_credentials` funciona, pero solo hacia `127.0.0.1`, no de un contenedor a otro. Con el TLS del 120, *call credentials*.

### Pruébalo: un *deadline* que vence y un `UNAVAILABLE` reintentado

Un servidor y un cliente gRPC en el mismo archivo, sin `.proto` (los mensajes son *bytes* tal cual): un método que falla dos veces con `UNAVAILABLE` y contesta a la tercera, y otro que tarda 2 s.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/118-grpc/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto: `uv run --with` instala grpcio solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with grpcio==1.85.4 python pruebalo.py
```

```python
# pruebalo.py — un servidor y un cliente gRPC en un archivo, sin .proto (los mensajes son bytes tal cual)
import json, time
from concurrent import futures
import grpc

intentos = 0

def inestable(peticion, contexto):  # falla dos veces con UNAVAILABLE y a la tercera contesta
    global intentos
    intentos += 1
    if intentos < 3:
        contexto.abort(grpc.StatusCode.UNAVAILABLE, f"intento {intentos}: aún no")
    return b"hecho al intento %d" % intentos

def lento(peticion, contexto):  # tarda 2 s; mira cuánto le queda a quien espera
    print(f"  servidor: me quedan {contexto.time_remaining():.2f} s del deadline")
    time.sleep(2)
    return b"tarde"

servidor = grpc.server(futures.ThreadPoolExecutor(4))
servidor.add_generic_rpc_handlers([grpc.method_handlers_generic_handler("demo.Demo", {
    "Inestable": grpc.unary_unary_rpc_method_handler(inestable),
    "Lento": grpc.unary_unary_rpc_method_handler(lento),
})])
puerto = servidor.add_insecure_port("127.0.0.1:0")
servidor.start()

config = {"methodConfig": [{"name": [{"service": "demo.Demo"}], "retryPolicy": {
    "maxAttempts": 3, "initialBackoff": "0.1s", "maxBackoff": "1s", "backoffMultiplier": 2,
    "retryableStatusCodes": ["UNAVAILABLE"]}}]}
canal = grpc.insecure_channel(f"127.0.0.1:{puerto}", options=[("grpc.service_config", json.dumps(config))])

try:
    grpc.insecure_channel(f"127.0.0.1:{puerto}").unary_unary("/demo.Demo/Inestable")(b"", timeout=5)
except grpc.RpcError as e:
    print("0) sin retryPolicy:", e.code().name, "-", e.details())
intentos = 0
print("1) con retryPolicy:", canal.unary_unary("/demo.Demo/Inestable")(b"", timeout=5))
inicio = time.monotonic()
try:
    canal.unary_unary("/demo.Demo/Lento")(b"", timeout=0.5)
except grpc.RpcError as e:
    print(f"2) deadline de 0,5 s: {e.code().name} a los {time.monotonic() - inicio:.2f} s")
canal.close()
servidor.stop(grace=3)  # deja terminar a «lento», que sigue durmiendo aunque nadie espere
```

```text
$ uv run --with grpcio==1.85.4 python pruebalo.py
0) sin retryPolicy: UNAVAILABLE - intento 1: aún no
1) con retryPolicy: b'hecho al intento 3'
  servidor: me quedan 0.50 s del deadline
2) deadline de 0,5 s: DEADLINE_EXCEEDED a los 0.50 s
```

Lo que tienes que ver:

- **Sin *retry policy*, el primer `UNAVAILABLE` llega al que llama** (0). **Con ella, el canal repite solo** y el que llama ve únicamente la respuesta buena, la del tercer intento (1). El código de la llamada es el mismo: la política está en la configuración del canal.
- **El servidor sabe cuánto le queda a quien espera** (`time_remaining()`: 0,50 s). Es lo que usa el maquetador para no empezar un PDF que no puede acabar.
- **El cliente se rinde a los 0,50 s** con `DEADLINE_EXCEEDED`, aunque el servidor siga durmiendo: el *deadline* corta la espera, no el trabajo del otro lado. Por eso el servidor tiene que mirarlo **antes** de empezar.
- **Cambia `"maxAttempts": 3` por `2`** y vuelve a ejecutarlo: el paso 1 termina con `_InactiveRpcError` … `UNAVAILABLE` "intento 2: aún no". Los reintentos tienen un tope, y lo que no cabe en él llega al que llama.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **El `.proto` + `buf breaking`** en el CI | El contrato entre los dos servicios, versionado y comprobado | Un cambio de tipo (`idioma` de `string` a `int32`) llega a producción y rompe a los clientes ya desplegados |
| **Datos tipados** (`Decimal` en texto, `Fecha`, `optional`) | El dinero exacto; "no viene" distinto de "vale 0" o de "" | Importes en `double` (0,1 + 0,2 ≠ 0,3); una variación ausente pintada como "0 %" |
| ***Deadline*** en cada llamada | Quien llama no espera más de lo que puede | El servidor maqueta PDF que nadie espera (6 tirados en la medición) |
| **`tiempo_minimo`** en el servidor | No empezar lo que no se puede acabar a tiempo | CPU gastada en PDF que llegan tarde, quitándosela a los que sí llegarían |
| **`retryPolicy` solo para `UNAVAILABLE`** | Repetir lo que casi siempre no llegó a empezar, dentro del *deadline* (y maquetar se puede repetir sin duplicar nada) | Reintentar `RESOURCE_EXHAUSTED` o `DEADLINE_EXCEEDED` empeora la saturación |
| ***Circuit breaker*** por destino | Dejar de llamar a un maquetador caído | Cada vista previa vuelve a intentarlo contra un servicio caído y, si está colgado, espera los 6 s del *deadline* |
| **Canal después del *fork*** (`Canales`) | Cada proceso de Celery o gunicorn con su canal | Hijos colgados o `UNAVAILABLE` sin patrón (§15) |
| **Pool de procesos `spawn`** | Varios PDF a la vez sin el GIL, y sin *fork* de un servidor gRPC | Un PDF a la vez (hilos) o un servidor gRPC copiado con *fork* |
| **`maximum_concurrent_rpcs`** | *Load shedding*: rechazar al momento lo que no se puede atender | Colas sin fondo: todos esperan y casi nadie recibe su PDF a tiempo |
| ***Health checking*** (`grpc.health.v1`) | Docker (y un balanceador) saben si está listo; al parar, `NOT_SERVING` primero | El contenedor nunca está `healthy`, o al parar se cortan las llamadas en curso |
| ***Reflection* solo en desarrollo** | `grpcurl` sin el `.proto` mientras desarrollas | Se enseña el contrato entero a quien llegue |
| **Interceptor con el secreto** (`compare_digest`) | Solo quien conoce el secreto pide PDF | Cualquier contenedor de la red pide PDF; con `==`, el tiempo de respuesta deja adivinarlo por partes |
| **Salud sin secreto** | El *healthcheck* de Docker no necesita conocerlo | El contenedor nunca sería `healthy`, o el secreto acabaría en el `Dockerfile` |
| **Red `internal: true`**, sin `ports` | Solo llega quien está en la red, y el servicio no sale a internet | Lo ve cualquier contenedor de `default` (y el Mac), y un SSRF tendría salida |
| **Secreto sin valor por defecto + validador** | No se puede arrancar sin él, ni con el de desarrollo fuera de desarrollo | Se despliega con el de `.env.example`, que está en el repositorio |
| **Validar `#rrggbb`** en el dominio | El color no puede ser otra cosa que un color | Inyección de CSS en el PDF (`url(…)`) |
| **`url_fetcher` solo `data:`** | El PDF no pide nada fuera | SSRF (`http://169.254.169.254/…`) o `file:///etc/…` del contenedor |
| **Los números con la regla de Django** | El mismo texto con los dos *adapters* | El PDF cambia al cambiar de *adapter* ("1.254,50" frente a "1 254,50") |

### Dónde encaja en Gastos

- **Antes**: el PDF del 78 (WeasyPrint, el CSS de *Paged Media*, el 202 con `Location` del informe bajo demanda); el *port* `IMaquetador.pdf(datos, idioma)` y `IDatosDelInforme` del 88c (el *use case* reúne los datos; el maquetador solo pinta); el *circuit breaker* de `core` (74, 88a); las cabeceras de un error de dominio (92), que dan el `Retry-After` del 503; y la estructura hexagonal de un servicio que no es Django (89).
- **En este módulo**: `contratos/` (el `.proto`, `buf.yaml`, `generar.sh`); el servicio `maquetador/` entero, con su `Dockerfile`; `compose.servicios.yaml` y la red interna en `.devcontainer/`; en Django, `informes/infrastructure/grpc/` (el *adapter*, el *mapper* y el interceptor), la excepción `MaquetadorNoDisponibleException`, el *use case* y la acción de la vista previa, el ajuste `INFORMES_MAQUETADOR` y los *jobs* `maquetador` y `contratos` del CI. `GenerarInformeUseCase` no cambia.
- **Después**: el 119 cambia el secreto por un JWT de servicio y añade la llamada REST a estadísticas; el 120, mTLS; el 122, la segunda entrada del maquetador (la cola de RabbitMQ) para el informe del día 1; el 124, el despliegue entre servicios.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "Is gRPC synchronous or asynchronous?"</summary>

Síncrono: el cliente espera la respuesta (o el *stream*) de ese servidor, y si no está, la llamada falla. Que la librería tenga una API `async` o que la respuesta llegue en trozos es **cómo** se espera, no **si** se depende del otro. Lo asíncrono es dejar un mensaje en un *broker* y seguir: si el consumidor no está, el mensaje espera.
</details>

<details>
<summary>2. Un <code>DEADLINE_EXCEEDED</code> y un <code>UNAVAILABLE</code>: ¿por qué uno se reintenta y el otro no?</summary>

`UNAVAILABLE` significa, casi siempre, que la llamada **no llegó a empezar** (no hay servidor, o estaba parando), y probablemente funcione en otra conexión. gRPC no garantiza que el servidor no la viera (también llega si la conexión se corta a mitad): repetirla es seguro aquí porque maquetar es idempotente; en una operación que escribe, no lo sería sin más. `DEADLINE_EXCEEDED` significa que **el tiempo ya se gastó**: un reintento no tendría tiempo (el *deadline* cubre la llamada entera, reintentos incluidos), y si el servidor iba lento, otra petición lo pone peor. `RESOURCE_EXHAUSTED` tampoco: el servidor dice "estoy lleno".
</details>

<details>
<summary>3. El maquetador está caído. Sin <i>circuit breaker</i>, ¿qué ve la persona que pide la vista previa? ¿Y con él?</summary>

Sin *breaker*: cada petición intenta conectar, la *retry policy* repite los `UNAVAILABLE` y, si el servidor no contesta, espera hasta el *deadline* (6 s); cada vista previa tarda eso y acaba en 503, y los procesos de la web están ocupados esperando. Con *breaker*: tras 5 fallos seguidos el circuito se abre, y durante 30 s la vista previa responde 503 con `Retry-After: 30` **al momento**, sin llamar; después, una sola llamada de prueba decide si se cierra.
</details>

<details>
<summary>4. ¿Por qué el maquetador está en una red interna <b>y</b> pide un secreto? ¿No basta con una de las dos?</summary>

Responden a preguntas distintas. La red decide **quién llega**: solo los contenedores de `servicios`. El secreto dice que quien llama **conoce algo**: un contenedor que acabe en esa red por error, o uno comprometido, no puede pedir PDF sin él. Es *defense in depth*: ninguna capa se da por suficiente. Y ninguna de las dos es todavía una identidad de verdad (el secreto es el mismo para todos y viaja en claro): eso llega con el JWT de servicio (119) y mTLS (120).
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); el contrato y `buf` (§2); el proyecto del maquetador y sus ajustes (§3); el dominio (§4) y la aplicación (§5); el PDF, el reloj y el *composition root* (§6); el servidor gRPC, con el interceptor del secreto, la salud y la *reflection* (§7); sus tests (§8); la imagen y la red interna (§9); el cliente en Django (§10); la vista previa (§11) y sus tests (§12); el CI (§13); cómo arrancar cada pieza (§14); lo que se comprobó (§15) y lo que cambiaría en una empresa (§16).

---

## 1. Qué se construye

Un servicio nuevo junto a `backend/` y `estadisticas/`, una carpeta para los contratos compartidos y lo justo en Django:

```text
contratos/                                   el contrato, de nadie y de los dos
  buf.yaml                                   lint STANDARD y breaking WIRE_JSON
  generar.sh                                 el código de gRPC de cada lado
  gastos/maquetador/v1/maquetador.proto      paquete gastos.maquetador.v1
maquetador/                                  el servicio (hexagonal, como estadísticas en el 89)
  pyproject.toml  .python-version  .gitignore  .dockerignore  .env.example  babel.cfg  Dockerfile
  maquetador/
    ajustes.py                               MAQUETADOR_… (pydantic-settings)
    grpc.py  salud.py                        python -m maquetador.grpc / python -m maquetador.salud
    domain/        enums/idioma.py  exceptions/  vo/datos_del_informe.py
    application/   ports/{i_reloj, i_generador_de_pdf}.py  maquetar_informe_use_case/
    infrastructure/
      container.py                           composition root
      clock/reloj_sistema.py
      pdf/                                   formatos, traducciones, plantilla, .po, WeasyPrint y el pool
      grpc/                                  servidor, servicer, mensajes y generado/ (protoc)
      security/secreto_compartido.py         el server interceptor
      telemetry/telemetria.py
  tests/           fakes/  domain/  application/  infrastructure/{pdf,grpc,security}/
compose.servicios.yaml                       el maquetador como contenedor, en la red interna
backend/
  informes/infrastructure/grpc/              MaquetadorGrpc, el mapper, el client interceptor y generado/
  informes/domain/exceptions/maquetador_no_disponible_exception.py
  informes/application/ver_vista_previa_use_case/
  M informes/infrastructure/{container.py, api/v1/views/informe_viewset.py, tasks/generar_informe_task.py}
  M config/settings/{base,prod,test}.py  M core/infrastructure/telemetry/telemetria.py  M pyproject.toml  M .env.example
M .devcontainer/{compose.yaml, devcontainer.json}   M .github/workflows/ci.yml
```

Lo que **no** cambia: `GenerarInformeUseCase`, `MaquetadorWeasyPrint` (el *adapter* local sigue igual, y es el de producción), Angular y `compose.prod.yaml`.

## 2. El contrato: `contratos/`

El contrato no es de Django ni del maquetador: es **de los dos**, así que vive fuera de los dos, en `contratos/`. Cada lado genera su código de él.

### 2.1 `buf.yaml`

[buf](https://buf.build/) es la herramienta estándar para *lint* y compatibilidad de Protobuf. No se instala: se usa su imagen de Docker.

```yaml
# contratos/buf.yaml — los contratos Protobuf de los servicios de Gastos (módulo 118). En el CI, con la imagen de buf:
#   docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 lint contratos
#   docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 breaking contratos --against '.git#branch=main,subdir=contratos'
version: v2
lint:
  use: [STANDARD] # nombres, paquetes versionados (…v1), un directorio por paquete, Request/Response por RPC…
breaking:
  use: [WIRE_JSON] # lo que rompe a un cliente ya desplegado: en binario (gRPC) y en JSON
```

- **`STANDARD`** exige, entre otras cosas, que el paquete lleve versión (`…v1`), que el directorio coincida con el paquete (`PACKAGE_DIRECTORY_MATCH`: por eso el archivo está en `gastos/maquetador/v1/` y no en `maquetador/v1/`), que el servicio acabe en `Service` y que cada RPC tenga su `…Request` y su `…Response` propios.
- **`WIRE_JSON`** es la categoría de *breaking changes* que rompen a un cliente **ya desplegado**, en binario (gRPC) y en JSON: cambiar el tipo o el número de un campo, borrarlo sin reservarlo… Renombrar un campo no rompe el binario, pero sí el JSON, y también lo detecta.

### 2.2 `maquetador.proto`

```protobuf
// contratos/gastos/maquetador/v1/maquetador.proto — el contrato del maquetador (módulo 118)
//
// Django manda los DATOS del informe del mes (no el HTML) y el maquetador devuelve el PDF. La plantilla, sus
// traducciones y el formato de números y fechas son del maquetador. Reglas para cambiarlo sin romper a nadie (las
// comprueba `buf breaking` en el CI): no se cambia ni se reutiliza el número de un campo (si se quita uno, su número
// va a `reserved`); un campo nuevo es opcional para quien no lo conoce; un cambio incompatible es otro paquete (v2).
syntax = "proto3";

package gastos.maquetador.v1;

service MaquetadorService {
  // El PDF del informe del mes, en trozos (server streaming): no hay que subir el límite de 4 MB por mensaje de
  // gRPC para un informe largo, y quien llama puede escribir cada trozo según llega.
  //
  // Errores: INVALID_ARGUMENT (datos que no valen: un color que no es #rrggbb, un idioma que no se maqueta…);
  // DEADLINE_EXCEEDED (al llegar le queda menos tiempo del que necesita: ni empieza); RESOURCE_EXHAUSTED (ya está
  // maquetando todo lo que admite: vuelve a intentarlo más tarde); UNAVAILABLE (no está, o está parando).
  rpc MaquetarInforme(MaquetarInformeRequest) returns (stream MaquetarInformeResponse);
}

message MaquetarInformeRequest {
  DatosDelInforme datos = 1;
  // "es" o "en" (BCP 47). Vacío: "es".
  string idioma = 2;
}

message MaquetarInformeResponse {
  // Un trozo del PDF (64 KiB como mucho). El PDF es la concatenación de los trozos en el orden en que llegan.
  bytes trozo = 1;
}

message DatosDelInforme {
  string hogar = 1; // su nombre
  ResumenDelInforme resumen = 2; // los mismos números que el dashboard
  repeated MovimientoDelInforme movimientos = 3; // ordenados por la categoría: se agrupan los consecutivos
}

message ResumenDelInforme {
  Fecha mes = 1; // el día 1 del mes
  Decimal gastos = 2;
  Decimal ingresos = 3;
  Decimal balance = 4;
  Decimal variacion = 5; // frente al mes anterior, en %; sin él, el anterior no tuvo gastos
  repeated CategoriaDelInforme por_categoria = 6;
  repeated PresupuestoDelInforme presupuestos = 7;
}

message CategoriaDelInforme {
  string nombre = 1; // la categoría principal (las subcategorías suman en su padre), o «Sin categoría»
  string color = 2; // #rrggbb
  Decimal total = 3;
  Decimal porcentaje = 4;
}

message PresupuestoDelInforme {
  string categoria = 1;
  Decimal importe = 2;
  Decimal gastado = 3;
  int32 porcentaje = 4;
}

message MovimientoDelInforme {
  Fecha fecha = 1;
  string concepto = 2;
  string cuenta = 3;
  Decimal importe = 4;
  optional string categoria = 5; // «Padre › Hija» si es una subcategoría; sin él, sin categoría
}

// Un número decimal exacto, en texto ("-1234.50": signo, cifras y "." como separador). Nunca un double: 0.1 + 0.2
// no es 0.3, y en dinero eso no se admite. Es la misma idea que google.type.Decimal, sin depender de googleapis.
message Decimal {
  string valor = 1;
}

// Una fecha del calendario, sin hora ni zona (como google.type.Date).
message Fecha {
  int32 anio = 1;
  int32 mes = 2; // 1-12
  int32 dia = 3; // 1-31
}
```

Las decisiones, una por una:

- **Los datos, no el HTML** (§0): los mismos campos que `DatosDelInforme` de Django (88c), con nombres del dominio.
- **`returns (stream …)`**: ***server streaming***. El PDF llega en trozos de hasta 64 KiB. gRPC limita por defecto **cada mensaje** a 4 MB al recibir; con *streaming*, un informe largo no obliga a subir ese límite en los dos lados.
- **`Decimal { string valor }`** y **`Fecha`**, propios. Son la idea de `google.type.Decimal` y `google.type.Date` sin depender de los *googleapis* (ni de la red en el CI para descargarlos). **El dinero nunca va como `double`**.
- **`variacion` es un mensaje** (un `Decimal`), no un número: en proto3, un mensaje tiene **presencia** (`HasField`), así que "no viene" (el mes anterior no tuvo gastos) se distingue de "vale 0".
- **`optional string categoria`**: lo mismo para un texto. Sin `optional`, un campo ausente y uno vacío son indistinguibles.
- **Los errores, documentados en el propio contrato**: qué significa cada código para quien llama.
- **Las reglas para cambiarlo**, en la cabecera: no se reutiliza un número, lo que se quita va a `reserved`, lo nuevo es opcional y lo incompatible es otro paquete (`v2`), servido a la vez que el `v1`.

### 2.3 `generar.sh`: el código de cada lado

`protoc` (el compilador de Protobuf) genera, para Python, tres archivos por `.proto`: `maquetador_pb2.py` (los mensajes), `maquetador_pb2.pyi` (sus tipos, para el editor) y `maquetador_pb2_grpc.py` (el *stub* del cliente y la clase base del servidor). `grpcio-tools` trae `protoc` como paquete de Python, así que no hay nada que instalar en el sistema.

```bash
#!/bin/sh
# contratos/generar.sh — el código de gRPC de cada lado, generado desde el .proto (módulo 118). Desde la raíz:
#   sh contratos/generar.sh                # los dos
#   sh contratos/generar.sh maquetador     # solo uno (el CI de cada servicio comprueba el suyo con git diff)
#
# Con el grpcio-tools de CADA proyecto (su grupo dev): el código generado comprueba al importarse que el grpcio y el
# protobuf instalados no son más viejos que los que lo generaron. Va solo en infrastructure/: el dominio y la
# aplicación no saben que existe gRPC (import-linter). `-I<paquete>=../contratos` coloca el .proto «dentro» del
# paquete de destino, así el import que escribe protoc (from <paquete>.gastos.maquetador.v1 import …) funciona sin
# retocar los archivos generados.
set -eu
cd "$(dirname "$0")/.."

generar() { # $1: el proyecto (la carpeta de su pyproject.toml); $2: el paquete donde va el código generado
    rm -rf "${1:?}/${2:?}" # :? por si acaso: con los dos vacíos, sería rm -rf /
    mkdir -p "$1/$2"
    (cd "$1" && uv run --frozen python -m grpc_tools.protoc -I"$2=../contratos" \
        --python_out=. --pyi_out=. --grpc_python_out=. ../contratos/gastos/maquetador/v1/maquetador.proto)
    find "$1/$2" -type d -exec sh -c 'printf "# Generado por contratos/generar.sh: no lo edites\n" > "$0/__init__.py"' {} \;
}

[ $# -gt 0 ] || set -- maquetador backend
for lado in "$@"; do
    case "$lado" in
        maquetador) generar maquetador maquetador/infrastructure/grpc/generado ;;
        backend) generar backend informes/infrastructure/grpc/generado ;;
        *) echo "¿$lado? maquetador o backend" >&2; exit 2 ;;
    esac
done
```

- **Con el `grpcio-tools` de cada proyecto** (`uv run` dentro de `maquetador/` y de `backend/`): el código generado comprueba al importarse que el `grpcio` y el `protobuf` instalados no son más viejos que los que lo generaron.
- **Solo en `infrastructure/`**: en el maquetador, `maquetador/infrastructure/grpc/generado/`; en Django, `informes/infrastructure/grpc/generado/`. El dominio y la aplicación no saben que existe gRPC (lo vigila import-linter).
- **`-I<paquete>=../contratos`** coloca el `.proto`, para `protoc`, "dentro" del paquete de destino. Así el *import* que escribe `protoc` en `maquetador_pb2_grpc.py` (`from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2`) funciona sin retocar los archivos generados.
- **El código generado se sube al repositorio** (como `schema.yml` y `esquema.ts`), y el CI lo regenera y comprueba con `git diff --exit-code` que nadie ha cambiado el `.proto` sin regenerar. Ruff y la cobertura lo excluyen.

Se ejecuta desde la raíz del repositorio, dentro de `dev`, cuando ya existen los dos `pyproject.toml` con `grpcio-tools` (§3 y §10):

```bash
sh contratos/generar.sh               # los dos lados
sh contratos/generar.sh maquetador    # solo uno
```

No escribe nada por pantalla. Deja esto (sin contar `__pycache__`):

```text
maquetador/maquetador/infrastructure/grpc/generado/__init__.py
maquetador/maquetador/infrastructure/grpc/generado/gastos/__init__.py
maquetador/maquetador/infrastructure/grpc/generado/gastos/maquetador/__init__.py
maquetador/maquetador/infrastructure/grpc/generado/gastos/maquetador/v1/__init__.py
maquetador/maquetador/infrastructure/grpc/generado/gastos/maquetador/v1/maquetador_pb2.py
maquetador/maquetador/infrastructure/grpc/generado/gastos/maquetador/v1/maquetador_pb2.pyi
maquetador/maquetador/infrastructure/grpc/generado/gastos/maquetador/v1/maquetador_pb2_grpc.py
backend/informes/infrastructure/grpc/generado/…                                (los mismos siete)
```

Cada `__init__.py` lleva una sola línea, `# Generado por contratos/generar.sh: no lo edites`. No se copian aquí los `_pb2`: son del compilador, y si los escribes a mano no coincidirán con los suyos.

### 2.4 `buf lint`, `format` y `breaking`

Desde una **terminal del Mac**, en la raíz del repositorio (los comandos `docker` van fuera del contenedor de desarrollo, como en todo el curso):

```bash
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 lint contratos
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 format --diff --exit-code contratos
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 breaking contratos --against '.git#branch=main,subdir=contratos'
```

`lint` y `format` terminan sin escribir nada y con `exit 0`. `breaking` compara el contrato de tu copia de trabajo con el de la rama `main` del propio repositorio (`.git#branch=…`): **hasta que hagas el primer *commit* de `contratos/` en `main`**, responde `Failure: Module "path: "contratos"" had no .proto files` (no hay con qué comparar; por eso el CI mira antes si la base tiene `contratos/buf.yaml`, §13). Después de ese *commit*, termina también sin escribir nada y con `exit 0`. Cómo se ve un cambio que rompe, en el ejercicio 2.

## 3. El proyecto del maquetador

### 3.1 `pyproject.toml` y lo que lo acompaña

Dentro de `dev`, en la raíz del repositorio: `mkdir -p maquetador/maquetador && cd maquetador`, y crea estos archivos. Como en el 89, cada carpeta de `maquetador/maquetador/` y de `maquetador/tests/` lleva su `__init__.py` vacío (`maquetador/__init__.py`, `maquetador/domain/__init__.py`, `tests/__init__.py`, `tests/fakes/__init__.py`…; los de `infrastructure/grpc/generado/` los escribe `generar.sh`, §2.3). Las dependencias, las de un servidor gRPC con su salud y su *reflection*, la plantilla y el PDF; en el grupo `dev`, `grpcio-tools` (el `protoc` de Python) y lo de los tests. Los contratos de import-linter son los del 89, con lo propio de gRPC:

```toml
# maquetador/pyproject.toml
[project]
name = "maquetador"
version = "0.1.0"
description = "Maquetador de Gastos: los datos del informe mensual entran por gRPC y sale el PDF (módulo 118)"
requires-python = ">=3.13"
dependencies = [
    "babel>=2.18.0", # números, fechas y el catálogo de traducciones (.po)
    "grpcio>=1.85.4",
    "grpcio-health-checking>=1.85.4", # grpc.health.v1: lo que consultan Docker y los balanceadores
    "grpcio-reflection>=1.85.4", # grpcurl sin el .proto, solo en desarrollo
    "jinja2>=3.1.6",
    "opentelemetry-exporter-otlp-proto-http>=1.45.1",
    "opentelemetry-instrumentation-grpc>=0.66b1",
    "opentelemetry-sdk>=1.45.1",
    "protobuf>=7.36.2,<8",
    "pydantic-settings>=2.16.1",
    "weasyprint>=70.0",
]

[dependency-groups]
dev = [
    "grpcio-tools>=1.85.4", # protoc para Python: genera el código de infrastructure/grpc/generado
    "import-linter>=2.15",
    "pypdfium2>=5.14.0", # el texto de los PDF, en los tests
    "pytest>=9.1.1",
    "pytest-asyncio>=1.4.0",
    "ruff>=0.17.1",
    "time-machine>=3.5.1",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
addopts = "-ra -p no:cacheprovider"
asyncio_mode = "auto" # los tests async (el servidor grpc.aio) sin @pytest.mark.asyncio en cada uno
asyncio_default_fixture_loop_scope = "function"

[tool.ruff]
line-length = 120
extend-exclude = ["maquetador/infrastructure/grpc/generado"] # lo escribe protoc (contratos/generar.sh)

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]

# ── Arquitectura (módulo 118, como estadísticas en el 89): `uv run lint-imports` en el CI ──
[tool.importlinter]
root_packages = ["maquetador"]
include_external_packages = true # para poder prohibir grpc, google.protobuf, weasyprint…

[[tool.importlinter.contracts]]
id = "nucleo-sin-frameworks"
name = "El dominio y la aplicación no conocen gRPC, Protobuf, la plantilla, el motor de PDF ni la configuración"
type = "forbidden"
source_modules = ["maquetador.domain", "maquetador.application"]
forbidden_modules = [
    "grpc",
    "grpc_health",
    "grpc_reflection",
    "google", # google.protobuf (import-linter solo admite el paquete de arriba de uno externo)
    "jinja2",
    "babel",
    "weasyprint",
    "opentelemetry",
    "pydantic_settings",
    "maquetador.ajustes",
]

[[tool.importlinter.contracts]]
id = "dominio-puro"
name = "El dominio es Python puro: ni siquiera Pydantic"
type = "forbidden"
source_modules = ["maquetador.domain"]
forbidden_modules = ["pydantic"]

[[tool.importlinter.contracts]]
id = "maquetador-capas"
name = "maquetador: cada capa solo importa las de debajo"
type = "layers"
containers = ["maquetador"]
layers = [
    "grpc | salud", # puntos de entrada del proceso (python -m)
    "infrastructure.grpc", # adapter de entrada (con el código generado por protoc, que no sale de aquí)
    "infrastructure.container", # composition root: monta el use case con los adapters de salida
    "infrastructure.pdf | infrastructure.clock | infrastructure.telemetry | infrastructure.security", # adapters de salida, trazas y quién llama
    "application", # use cases (con sus DTOs) y ports
    "domain", # value objects, enums y excepciones
]

[[tool.importlinter.contracts]]
id = "protobuf-en-su-adapter"
name = "Lo generado por protoc solo lo usa el adapter de gRPC"
type = "forbidden"
source_modules = ["maquetador.infrastructure.pdf", "maquetador.infrastructure.clock", "maquetador.infrastructure.container"]
forbidden_modules = ["maquetador.infrastructure.grpc", "grpc", "google"]

[[tool.importlinter.contracts]]
id = "seguridad-sin-contrato"
name = "La autenticación es de gRPC, no del contrato: no conoce los mensajes del maquetador"
type = "forbidden"
source_modules = ["maquetador.infrastructure.security"]
forbidden_modules = ["maquetador.infrastructure.grpc", "google"]
```

- **`nucleo-sin-frameworks`** prohíbe `google` y no `google.protobuf`, porque import-linter no admite un subpaquete de un paquete externo (`Invalid forbidden module google.protobuf: subpackages of external packages are not valid`).
- **`maquetador-capas`**: los puntos de entrada (`grpc`, `salud`) → el *adapter* de entrada (`infrastructure.grpc`) → el *composition root* → los *adapters* de salida → `application` → `domain`.
- **`protobuf-en-su-adapter`** y **`seguridad-sin-contrato`**: lo generado por `protoc` solo lo usa `infrastructure/grpc`, y el interceptor de seguridad no conoce los mensajes del maquetador (comprueba una cabecera, nada más).

```text
# maquetador/.python-version
3.13
```

```text
# maquetador/.gitignore
.venv
__pycache__/
.env
.pytest_cache/
.ruff_cache/
.import_linter_cache/
```

`.env.example`, con los valores **de desarrollo** (§3.2 explica por qué el secreto de aquí no arranca fuera de desarrollo):

```bash
# maquetador/.env.example
# Copia este archivo a .env (cp .env.example .env). Valores SOLO para desarrollo.
MAQUETADOR_ENTORNO=desarrollo
MAQUETADOR_DIRECCION=127.0.0.1:50051
# El que manda Django (backend/.env: el mismo valor). Fuera de desarrollo, el servicio no arranca con este
MAQUETADOR_SECRETO=desarrollo-no-es-un-secreto
# grpcurl sin el .proto: en desarrollo sí; en un despliegue, nunca (por defecto, apagado)
MAQUETADOR_REFLECTION=true
```

`babel.cfg`, para que `pybabel extract` sepa de dónde sacar las cadenas de la plantilla:

```ini
# babel.cfg — de dónde saca `pybabel extract` las cadenas que se traducen (módulo 118)
[jinja2: maquetador/infrastructure/pdf/plantillas/**.html]
extensions = jinja2.ext.i18n
```

Y las dependencias, con `uv sync` (crea `uv.lock` y el `.venv`). Sigues en `maquetador/`:

```bash
cp .env.example .env && uv sync
```

De momento el `.venv` queda en la carpeta del proyecto, la que se monta desde el Mac. En el §9.3 pasa a su propio volumen, como los de `backend/` y `estadisticas/`, y el `postCreateCommand` lo vuelve a instalar al reconstruir el contenedor (porque ya existe `maquetador/uv.lock`).

### 3.2 `ajustes.py`

Como en estadísticas, `pydantic-settings`, aquí con el prefijo `MAQUETADOR_` (un prefijo por servicio):

```python
# maquetador/ajustes.py — configuración por variables de entorno MAQUETADOR_… (o un .env junto a pyproject.toml), con
# pydantic-settings (módulo 118). Solo la leen el composition root y la infraestructura.
from functools import lru_cache

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# El secreto de .env.example y compose.servicios.yaml: está en el repositorio, así que solo vale en desarrollo
SECRETO_DE_DESARROLLO = "desarrollo-no-es-un-secreto"


class Ajustes(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="MAQUETADOR_", extra="ignore")

    # "desarrollo" solo donde lo dice .env.example o compose.servicios.yaml; sin decir nada, el entorno es de verdad y
    # se exige un secreto de verdad
    entorno: str = "produccion"
    # Quién puede pedir PDF: quien manda `authorization: Bearer <secreto>` (infrastructure/security). Sin valor por
    # defecto: sin él, el servicio no arranca. Un secreto compartido, estático y (sin TLS) en claro: la identidad de
    # servicio de verdad, un JWT por llamada, llega en el 119, y mTLS en el 120
    secreto: SecretStr
    # Dónde escucha el servidor gRPC. Por defecto, solo en este equipo; en un contenedor, 0.0.0.0:50051, y Compose lo
    # deja en una red interna sin publicar el puerto (compose.servicios.yaml)
    direccion: str = "127.0.0.1:50051"
    # Load shedding: cuántas llamadas atiende a la vez. La siguiente recibe RESOURCE_EXHAUSTED al momento, en vez de
    # esperar en una cola sin fondo hasta que venza su deadline
    concurrentes: int = 4
    procesos: int = 2  # cuántos PDF se maquetan a la vez (uno por núcleo: es CPU)
    # Si a una llamada le queda menos que esto de su deadline, ni empieza (DEADLINE_EXCEEDED): un PDF tarda 1-2 s, y
    # empezar uno que nadie va a recibir quita CPU a los que sí
    tiempo_minimo: float = 2.0
    trozo: int = 64 * 1024  # bytes por mensaje del stream
    # Reflection (grpcurl sin el .proto): enseña el contrato entero. Solo en desarrollo (.env.example), y con el secreto
    reflection: bool = False
    zona_horaria: str = "Europe/Madrid"  # la del «Generado el …», como TIME_ZONE de Django

    @model_validator(mode="after")
    def _secreto_de_verdad(self) -> "Ajustes":
        """Fuera de desarrollo, ni el secreto del repositorio ni uno corto: el servicio no llega a arrancar."""
        if self.entorno != "desarrollo":
            secreto = self.secreto.get_secret_value()
            if secreto == SECRETO_DE_DESARROLLO:
                raise ValueError("MAQUETADOR_SECRETO: el de desarrollo (está en el repositorio) fuera de desarrollo")
            if len(secreto) < 32:
                # uno bueno: python -c "import secrets; print(secrets.token_urlsafe(32))"
                raise ValueError("MAQUETADOR_SECRETO: al menos 32 caracteres")
        return self


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
```

- **`secreto: SecretStr` sin valor por defecto**: sin `MAQUETADOR_SECRETO`, `Ajustes()` lanza `ValidationError` y el servicio no arranca. `SecretStr` hace que `repr()` (y por tanto un *log* descuidado) muestre `**********`.
- **`entorno` es `produccion` si no se dice nada**: el valor seguro es el de producción. Fuera de `desarrollo`, el validador rechaza el secreto del repositorio y cualquiera de menos de 32 caracteres.
- **`concurrentes`**, **`procesos`** y **`tiempo_minimo`** son las perillas del *load shedding*, del *pool* y del *deadline* (§7).
- **`reflection` apagada por defecto**: solo `.env.example` y `compose.servicios.yaml` la encienden.
- **`zona_horaria`**: la del pie "Generado el …". El contenedor va en UTC; sin zona, un informe generado a las 7:00 de Madrid diría las 6:00.

## 4. El dominio

Python puro: ni gRPC, ni Pydantic, ni WeasyPrint. Las dos excepciones primero:

```python
# maquetador/domain/exceptions/datos_invalidos_exception.py (módulo 118)


class DatosInvalidosException(ValueError):
    """Los datos del informe no se pueden maquetar tal como llegan. Por gRPC, INVALID_ARGUMENT: repetir no sirve."""
```

```python
# maquetador/domain/exceptions/idioma_no_soportado_exception.py (módulo 118)
from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException


class IdiomaNoSoportadoException(DatosInvalidosException):
    """Un idioma en el que el maquetador no tiene plantilla ni formatos."""
```

Los idiomas en los que se maqueta. `desde("")` es español: un cliente que no manda el campo recibe el idioma por defecto.

```python
# maquetador/domain/enums/idioma.py — los idiomas en los que se maqueta (módulo 118)
from enum import StrEnum

from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException


class Idioma(StrEnum):
    ES = "es"  # el de los textos de la plantilla (los msgid del catálogo)
    EN = "en"

    @classmethod
    def desde(cls, texto: str) -> "Idioma":
        """De "es", "en" o "" (el que no dice nada: español) al Idioma; otro, IdiomaNoSoportadoException."""
        try:
            return cls(texto or cls.ES)
        except ValueError:
            raise IdiomaNoSoportadoException(f"No se maqueta en {texto!r}: {', '.join(cls)}") from None
```

Y los datos del informe, como *value objects* que **se validan al crearse**. Son los mismos campos que el *read model* `DatosDelInforme` de Django, pero en el modelo de este servicio: llegan por un contrato, no por un *import*, y el maquetador no se fía de quien lo llama.

```python
# maquetador/domain/vo/datos_del_informe.py — lo que lleva el PDF del mes (módulo 118)
#
# Los mismos datos que DatosDelInforme de Django (informes/domain/read_models, módulo 88), en el modelo de ESTE
# servicio: llegan por un contrato (el .proto), no por un import. Son value objects que se validan al crearse: el
# maquetador no se fía de quien lo llama (otro servicio, con su propio ciclo de despliegue), y un dato que no vale es
# DatosInvalidosException (INVALID_ARGUMENT), no un PDF raro ni un 500.
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException

COLOR = re.compile(r"#[0-9a-fA-F]{6}")


@dataclass(frozen=True, slots=True)
class CategoriaDelInforme:
    nombre: str  # la categoría principal (las subcategorías suman en su padre), o «Sin categoría»
    color: str  # #rrggbb
    total: Decimal
    porcentaje: Decimal

    def __post_init__(self):
        # El color acaba dentro de un atributo style: con cualquier texto, sería CSS de quien llama (otra regla, una
        # url(…)). Solo un #rrggbb no puede ser otra cosa
        if not COLOR.fullmatch(self.color):
            raise DatosInvalidosException(f"Color {self.color!r}: tiene que ser #rrggbb")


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
    mes: date  # el día 1 del mes
    gastos: Decimal
    ingresos: Decimal
    balance: Decimal
    variacion: Decimal | None  # frente al mes anterior, en %; None si el anterior no tuvo gastos
    por_categoria: tuple[CategoriaDelInforme, ...]
    presupuestos: tuple[PresupuestoDelInforme, ...]

    def __post_init__(self):
        if self.mes.day != 1:
            raise DatosInvalidosException(f"El mes es su día 1, no {self.mes:%Y-%m-%d}")


@dataclass(frozen=True, slots=True)
class DatosDelInforme:
    hogar: str  # su nombre
    resumen: ResumenDelInforme
    movimientos: tuple[MovimientoDelInforme, ...]  # ordenados por la categoría: se agrupan los consecutivos

    def __post_init__(self):
        if not self.hogar.strip():
            raise DatosInvalidosException("El informe necesita el nombre del hogar")
```

- **El color, `#rrggbb` y nada más.** Acaba dentro de un `style="background: …"`: con cualquier texto, quien llama podría escribir CSS (otra regla, una `url(…)` que haga una petición). Un `#rrggbb` no puede ser otra cosa.
- **El mes es su día 1** y **el hogar tiene nombre**: lo que no se cumple es `DatosInvalidosException`, que el *adapter* de gRPC traduce a `INVALID_ARGUMENT` (repetir no sirve), no un PDF raro ni un error 500.

## 5. La aplicación

Dos *ports*: el reloj y el generador del PDF.

```python
# maquetador/application/ports/i_reloj.py — qué hora es (módulo 118)
from abc import ABC, abstractmethod
from datetime import datetime


class IReloj(ABC):
    """El momento de ahora, con su zona (la del servicio): el «Generado el …» del pie. Fijo en los tests."""

    @abstractmethod
    def ahora(self) -> datetime: ...
```

```python
# maquetador/application/ports/i_generador_de_pdf.py — la plantilla y el motor de PDF (módulo 118)
from abc import ABC, abstractmethod
from datetime import datetime

from maquetador.domain.enums.idioma import Idioma
from maquetador.domain.vo.datos_del_informe import DatosDelInforme


class IGeneradorDePdf(ABC):
    """Convierte los datos en el PDF, en un idioma. Una función pura: lo que pinta le llega entero en los argumentos
    (también la hora del pie), así que el mismo adapter vale en este proceso o en otro."""

    @abstractmethod
    def pdf(self, datos: DatosDelInforme, idioma: Idioma, generado: datetime) -> bytes: ...
```

**El generador es una función pura**: todo lo que pinta le llega en los argumentos, también la hora del pie. Así da igual en qué proceso se ejecute (el *pool* de §6.5 lo manda a otro), y un test puede fijar la hora en el proceso del servidor.

Los DTOs y la interfaz del *use case*, como en el 89 (Pydantic, `frozen`):

```python
# maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py (módulo 118)
from pydantic import BaseModel, ConfigDict

from maquetador.domain.vo.datos_del_informe import DatosDelInforme


class MaquetarInformeInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)  # DatosDelInforme: un value object del dominio

    datos: DatosDelInforme
    idioma: str = ""  # "es", "en"; vacío: español
```

```python
# maquetador/application/maquetar_informe_use_case/dtos/pdf_output_dto.py (módulo 118)
from pydantic import BaseModel, ConfigDict


class PdfOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    contenido: bytes  # el PDF entero: el adapter de entrada decide cómo enviarlo (gRPC, en trozos)
```

```python
# maquetador/application/maquetar_informe_use_case/i_maquetar_informe_use_case.py (módulo 118)
from abc import ABC, abstractmethod

from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
from maquetador.application.maquetar_informe_use_case.dtos.pdf_output_dto import PdfOutputDTO


class IMaquetarInformeUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: MaquetarInformeInputDTO) -> PdfOutputDTO: ...
```

```python
# maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py (módulo 118)
#
# El caso de uso del servicio. Lo llama el adapter de entrada de gRPC (y, más adelante, el de la cola de RabbitMQ: el
# mismo caso de uso con otra puerta). No sabe de gRPC, ni de procesos, ni de WeasyPrint.
from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
from maquetador.application.maquetar_informe_use_case.dtos.pdf_output_dto import PdfOutputDTO
from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
from maquetador.application.ports.i_generador_de_pdf import IGeneradorDePdf
from maquetador.application.ports.i_reloj import IReloj
from maquetador.domain.enums.idioma import Idioma


class MaquetarInformeUseCase(IMaquetarInformeUseCase):
    def __init__(self, *, generador: IGeneradorDePdf, reloj: IReloj):
        self.generador, self.reloj = generador, reloj

    def ejecutar(self, entrada: MaquetarInformeInputDTO) -> PdfOutputDTO:
        idioma = Idioma.desde(entrada.idioma)  # antes de maquetar: un idioma que no hay no gasta ni un segundo de CPU
        # La hora del pie, aquí y no en el generador: la decide el servicio (su reloj y su zona) y el generador sigue
        # siendo una función pura, que da igual en qué proceso se ejecute
        return PdfOutputDTO(contenido=self.generador.pdf(entrada.datos, idioma, self.reloj.ahora()))
```

- **El idioma se comprueba antes de maquetar**: un idioma que no existe no gasta ni un segundo de CPU.
- **La hora la pone el *use case***, con su reloj, y no el generador: es una decisión del servicio (su reloj, su zona), y el generador sigue siendo puro.

## 6. Los *adapters* de salida: el PDF, el reloj y el *composition root*

### 6.1 Números y fechas: `formatos.py`

```python
# maquetador/infrastructure/pdf/formatos.py — números y fechas de la plantilla, por idioma (módulo 118)
#
# Los nombres de los meses y los patrones de fecha, de Babel (CLDR). Los números, con los separadores de la tabla:
# 🔎 Babel 2.18 escribe 1254,5 en español «1.254,50» (CLDR: punto para los miles), y la plantilla de Django
# (floatformat:"2g", módulo 78), «1 254,50» (espacio duro: THOUSAND_SEPARATOR de django/conf/locale/es). Mientras
# Gastos pasa de un maquetador a otro, el PDF tiene que decir lo mismo con los dos (un test compara su texto): se
# queda la regla de Django. Y su redondeo: floatformat redondea la mitad hacia arriba (ROUND_HALF_UP); Decimal, por
# defecto, al par (2,25 → 2,2).
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from babel.dates import format_date, format_datetime

from maquetador.domain.enums.idioma import Idioma


@dataclass(frozen=True, slots=True)
class Formato:
    decimal: str
    miles: str
    fecha_corta: str  # patrones de Babel (LDML)
    fecha_y_hora: str


FORMATOS = {
    Idioma.ES: Formato(",", "\xa0", "dd/MM/y", "d 'de' MMMM 'de' y 'a las' HH:mm"),  # SHORT_DATE y DATETIME de Django
    Idioma.EN: Formato(".", ",", "MM/dd/y", "MMM d, y, h:mm a"),
}


class Formateador:
    """Las funciones que usa la plantilla, ya con su idioma: importe(x), decimal(x, 1), mes(fecha)…"""

    def __init__(self, idioma: Idioma):
        self.idioma, self.formato = idioma, FORMATOS[idioma]

    def decimal(self, valor: Decimal, decimales: int = 2, *, miles: bool = False) -> str:
        redondeado = valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
        texto = f"{redondeado:,.{decimales}f}" if miles else f"{redondeado:.{decimales}f}"
        return texto.translate(str.maketrans({",": self.formato.miles, ".": self.formato.decimal}))

    def importe(self, valor: Decimal) -> str:
        return self.decimal(valor, 2, miles=True)

    def mes(self, dia_1: date) -> str:
        """«Octubre 2026»: el nombre del mes solo (LLLL), con mayúscula como capfirst."""
        texto = format_date(dia_1, "LLLL y", locale=self.idioma)
        return texto[:1].upper() + texto[1:]

    def fecha(self, dia: date) -> str:
        return format_date(dia, self.formato.fecha_corta, locale=self.idioma)

    def fecha_y_hora(self, momento: datetime) -> str:
        return format_datetime(momento, self.formato.fecha_y_hora, tzinfo=momento.tzinfo, locale=self.idioma)
```

> 🔎 **Babel y Django no escriben igual 1254,5 en español.** Babel 2.18 (con los datos de CLDR) da "1.254,50"; la plantilla de Django (`floatformat:"2g"`, módulo 78) da "1 254,50", con un espacio duro, porque es el `THOUSAND_SEPARATOR` de su *locale* `es`. Y redondean distinto: `floatformat` redondea la mitad hacia arriba (12,25 → 12,3) y `Decimal`, por defecto, al par (12,25 → 12,2). Mientras convivan los dos *adapters*, el PDF tiene que decir **lo mismo** con cualquiera de ellos (un test lo compara, §12), así que los números siguen la regla de Django. Los nombres de los meses y los patrones de fecha sí vienen de Babel.

### 6.2 Los textos en cada idioma: `traducciones.py` y el `.po`

Los `msgid` están en español, como en Django: el español no necesita catálogo. El inglés va en un `.po` que se lee con Babel y se compila **en memoria** (`write_mo`): son una veintena de cadenas, y así no hay un `.mo` generado que olvidar en la imagen.

```python
# maquetador/infrastructure/pdf/traducciones.py — los textos de la plantilla en cada idioma (módulo 118)
#
# Los msgid están en español (como en Django): el español no necesita catálogo. Los demás, en
# locale/<idioma>/LC_MESSAGES/maquetador.po. Se leen con Babel al primer uso y se compilan en memoria (write_mo): son
# una veintena de cadenas, y así no hay un .mo generado que olvidar en la imagen. Para sacar las cadenas nuevas de la
# plantilla: `uv run pybabel extract -F babel.cfg -o maquetador.pot .` y `uv run pybabel update …` (o a mano).
import io
from functools import cache
from gettext import NullTranslations
from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from babel.support import Translations

from maquetador.domain.enums.idioma import Idioma

LOCALE = Path(__file__).parent / "locale"


@cache
def traducciones(idioma: Idioma) -> NullTranslations:
    po = LOCALE / idioma / "LC_MESSAGES" / "maquetador.po"
    if not po.exists():
        return NullTranslations()  # el msgid tal cual
    with po.open("rb") as f:
        catalogo = read_po(f, locale=str(idioma))
    mo = io.BytesIO()
    write_mo(mo, catalogo)
    mo.seek(0)
    return Translations(mo, domain="maquetador")
```

```text
# maquetador/infrastructure/pdf/locale/en/LC_MESSAGES/maquetador.po — los textos del informe en inglés (módulo 118)
msgid ""
msgstr ""
"Project-Id-Version: maquetador\n"
"Language: en\n"
"MIME-Version: 1.0\n"
"Content-Type: text/plain; charset=UTF-8\n"
"Content-Transfer-Encoding: 8bit\n"

msgid "Informe mensual"
msgstr "Monthly report"

msgid "Página"
msgstr "Page"

msgid "Gastos"
msgstr "Expenses"

msgid "Ingresos"
msgstr "Income"

msgid "Balance"
msgstr "Balance"

msgid "Frente al mes anterior"
msgstr "Compared with last month"

msgid "Gasto por categoría"
msgstr "Spending by category"

msgid "Categoría"
msgstr "Category"

msgid "Importe"
msgstr "Amount"

msgid "Sin gastos este mes."
msgstr "No expenses this month."

msgid "Presupuestos"
msgstr "Budgets"

msgid "Presupuesto"
msgstr "Budget"

msgid "Gastado"
msgstr "Spent"

msgid "Movimientos"
msgstr "Transactions"

msgid "Sin categoría"
msgstr "Uncategorized"

msgid "Fecha"
msgstr "Date"

msgid "Concepto"
msgstr "Description"

msgid "Cuenta"
msgstr "Account"

msgid "No hay movimientos este mes."
msgstr "No transactions this month."

#, python-format
msgid "Generado el %(fecha)s."
msgstr "Generated on %(fecha)s."
```

> Django no tiene catálogo en inglés para este informe (no hay `locale/en` en el *backend*): con `idioma="en"`, el PDF local sale con los textos en español y los números en inglés, y el del maquetador, entero en inglés. La paridad entre los dos se comprueba en español, que es el que usa el informe (`GenerarInformeUseCase` llama a `pdf(datos)` sin idioma).

### 6.3 La plantilla

La del 78, en Jinja2: el mismo HTML y el mismo CSS de *Paged Media*. Los textos van con `_()` y los números y fechas con `f` (el `Formateador` del idioma del informe).

```html
{#- maquetador/infrastructure/pdf/plantillas/mensual.html — el informe del mes (módulos 78 y 118). La de Django
    (informes/templates/informes/mensual.html), en Jinja2: el mismo HTML y el mismo CSS de Paged Media. Los textos van
    con _() (el catálogo de traducciones) y los números y fechas, con f (formatos.py, en el idioma del informe). -#}
<!doctype html>
<html lang="{{ idioma }}">
<head>
<meta charset="utf-8">
<title>{{ _("Informe mensual") }} · {{ hogar }}</title>
<style>
  @page {
    size: A4;
    margin: 2cm 1.6cm;
    /* el texto de la cabecera sale del propio documento (string-set): nunca se mete un dato del usuario en el CSS */
    @top-left { content: string(cabecera); font: 8pt "DejaVu Sans", sans-serif; color: #777; }
    @bottom-right { content: "{{ _('Página') }} " counter(page) " / " counter(pages); font: 8pt "DejaVu Sans", sans-serif; color: #777; }
  }
  body { font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #222; }
  h1 { font-size: 18pt; margin: 0 0 4pt; }
  h2 { font-size: 12pt; margin: 18pt 0 6pt; border-bottom: 1px solid #ddd; padding-bottom: 3pt; }
  .sub { color: #666; margin: 0 0 14pt; }
  .cabecera { string-set: cabecera content(); }
  .tarjetas { width: 100%; border-collapse: separate; border-spacing: 6pt 0; margin: 0 -6pt; }
  .tarjetas td { background: #f4f6f8; padding: 8pt; width: 25%; }
  .tarjetas .cifra { font-size: 14pt; font-weight: bold; display: block; }
  table.datos { width: 100%; border-collapse: collapse; }
  table.datos th, table.datos td { text-align: left; padding: 3pt 4pt; border-bottom: 1px solid #eee; }
  table.datos .num { text-align: right; white-space: nowrap; }
  .barra { height: 7pt; background: #e0e0e0; }
  .barra span { display: block; height: 7pt; }
  .excedido { color: #c62828; font-weight: bold; }
  .grupo { break-inside: avoid; }        /* no partir una categoría corta entre dos páginas */
  thead { display: table-header-group; }  /* la cabecera de la tabla se repite en cada página */
</style>
</head>
<body>
  <h1>{{ _("Informe mensual") }}</h1>
  <p class="sub cabecera">{{ hogar }} · {{ f.mes(resumen.mes) }}</p>

  <table class="tarjetas"><tr>
    <td>{{ _("Gastos") }}<span class="cifra">{{ f.importe(resumen.gastos) }} €</span></td>
    <td>{{ _("Ingresos") }}<span class="cifra">{{ f.importe(resumen.ingresos) }} €</span></td>
    <td>{{ _("Balance") }}<span class="cifra">{{ f.importe(resumen.balance) }} €</span></td>
    <td>{{ _("Frente al mes anterior") }}<span class="cifra">
      {% if resumen.variacion is none %}—{% else %}{% if resumen.variacion > 0 %}+{% endif %}{{ f.decimal(resumen.variacion, 1) }} %{% endif %}
    </span></td>
  </tr></table>

  <h2>{{ _("Gasto por categoría") }}</h2>
  <table class="datos">
    <thead><tr><th>{{ _("Categoría") }}</th><th style="width:45%"></th><th class="num">{{ _("Importe") }}</th><th class="num">%</th></tr></thead>
    {% for c in resumen.por_categoria %}
      <tr>
        <td>{{ c.nombre }}</td>
        {#- el color es un #rrggbb (lo exige el dominio) y el ancho, un número: nada de quien llama llega al CSS tal cual #}
        <td><div class="barra"><span style="width: {{ '%.1f'|format(c.porcentaje) }}%; background: {{ c.color }}"></span></div></td>
        <td class="num">{{ f.importe(c.total) }} €</td>
        <td class="num">{{ f.decimal(c.porcentaje, 1) }}</td>
      </tr>
    {% else %}
      <tr><td colspan="4">{{ _("Sin gastos este mes.") }}</td></tr>
    {% endfor %}
  </table>

  {% if resumen.presupuestos %}
    <h2>{{ _("Presupuestos") }}</h2>
    <table class="datos">
      <thead><tr><th>{{ _("Categoría") }}</th><th class="num">{{ _("Presupuesto") }}</th><th class="num">{{ _("Gastado") }}</th><th class="num">%</th></tr></thead>
      {% for p in resumen.presupuestos %}
        <tr{% if p.porcentaje >= 100 %} class="excedido"{% endif %}>
          <td>{{ p.categoria }}</td>
          <td class="num">{{ f.importe(p.importe) }} €</td>
          <td class="num">{{ f.importe(p.gastado) }} €</td>
          <td class="num">{{ p.porcentaje }}</td>
        </tr>
      {% endfor %}
    </table>
  {% endif %}

  <h2>{{ _("Movimientos") }}</h2>
  {#- grupos: los movimientos consecutivos de la misma categoría (como {% regroup %}; el groupby de Jinja ordena) #}
  {% for categoria, movimientos in grupos %}
    <div class="grupo">
      <h3>{{ _("Sin categoría") if categoria is none else categoria }}</h3>
      <table class="datos">
        <thead><tr><th style="width:16%">{{ _("Fecha") }}</th><th>{{ _("Concepto") }}</th><th>{{ _("Cuenta") }}</th><th class="num">{{ _("Importe") }}</th></tr></thead>
        {% for m in movimientos %}
          <tr><td>{{ f.fecha(m.fecha) }}</td><td>{{ m.concepto }}</td><td>{{ m.cuenta }}</td><td class="num">{{ f.importe(m.importe) }} €</td></tr>
        {% endfor %}
      </table>
    </div>
  {% else %}
    <p>{{ _("No hay movimientos este mes.") }}</p>
  {% endfor %}

  <p class="sub" style="margin-top: 20pt">{{ _("Generado el %(fecha)s.", fecha=f.fecha_y_hora(generado)) }}</p>
</body>
</html>
```

- **`{% regroup %}` de Django pasa a `itertools.groupby`** en el generador (§6.4): el filtro `groupby` de Jinja **ordena** antes de agrupar, y comparar `None` (sin categoría) con un `str` sería un `TypeError`. Aquí se agrupan los **consecutivos**, como hace `regroup`.
- **Nada de quien llama llega al CSS tal cual**: el color es un `#rrggbb` validado y el ancho, un número formateado.

### 6.4 `GeneradorWeasyPrint`

```python
# maquetador/infrastructure/pdf/generador_weasyprint.py — IGeneradorDePdf: Jinja2 + Babel + WeasyPrint (módulo 118)
from datetime import datetime
from functools import cache
from itertools import groupby
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from weasyprint import HTML, URLFetcher

from maquetador.application.ports.i_generador_de_pdf import IGeneradorDePdf
from maquetador.domain.enums.idioma import Idioma
from maquetador.domain.vo.datos_del_informe import DatosDelInforme
from maquetador.infrastructure.pdf.formatos import Formateador
from maquetador.infrastructure.pdf.traducciones import traducciones

PLANTILLAS = Path(__file__).parent / "plantillas"


@cache
def entorno(idioma: Idioma) -> Environment:
    """Uno por idioma, con su catálogo instalado: las plantillas compiladas se reutilizan y dos llamadas en idiomas
    distintos no se pisan el gettext. autoescape: el nombre del hogar o un concepto con «<» se escriben como texto;
    StrictUndefined: una variable que falta es un error, no un hueco en el PDF."""
    e = Environment(
        loader=FileSystemLoader(PLANTILLAS),
        autoescape=select_autoescape(["html"]),
        undefined=StrictUndefined,
        extensions=["jinja2.ext.i18n"],
    )
    e.install_gettext_translations(traducciones(idioma), newstyle=True)  # newstyle: _("… %(fecha)s", fecha=…)
    return e


class GeneradorWeasyPrint(IGeneradorDePdf):
    def pdf(self, datos: DatosDelInforme, idioma: Idioma, generado: datetime) -> bytes:
        # Sin red ni disco: el informe no necesita nada de fuera (estilos y datos van dentro del HTML). Así, una URL
        # en el HTML o el CSS no podría pedir http://169.254.169.254/… (SSRF) ni leer file:///etc/… del contenedor
        html = self.html(datos, idioma, generado)
        return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={"data"})).write_pdf()

    def html(self, datos: DatosDelInforme, idioma: Idioma, generado: datetime) -> str:
        grupos = [(c, list(ms)) for c, ms in groupby(datos.movimientos, key=lambda m: m.categoria)]  # consecutivos
        return (
            entorno(idioma)
            .get_template("mensual.html")
            .render(
                idioma=idioma.value,
                hogar=datos.hogar,
                resumen=datos.resumen,
                grupos=grupos,
                generado=generado,
                f=Formateador(idioma),
            )
        )
```

- **Un `Environment` por idioma** (`@cache`), con su catálogo instalado: las plantillas compiladas se reutilizan y dos llamadas en idiomas distintos no se pisan el `gettext`.
- **`autoescape`**: un concepto con `<script>` se escribe como texto. **`StrictUndefined`**: una variable que falta es un error, no un hueco en el PDF.
- **`URLFetcher(allowed_protocols={"data"})`**: sin red ni disco, como en el 78. El informe no necesita nada de fuera.

### 6.5 `GeneradorEnProcesos`: el *pool*

```python
# maquetador/infrastructure/pdf/generador_en_procesos.py — IGeneradorDePdf en un pool de procesos (módulo 118)
#
# Maquetar es CPU (el layout de WeasyPrint, en buena parte Python): con hilos, el GIL deja hacer un PDF a la vez. Cada
# PDF va a un proceso del pool, y el servidor gRPC sigue atendiendo (health checks, RESOURCE_EXHAUSTED…) mientras.
#
# Los procesos se crean con "spawn" (un intérprete nuevo), no con fork: el proceso que los crea es el servidor gRPC, y
# gRPC no admite fork en el lado del servidor (doc/fork_support.md: solo clientes, y con condiciones).
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from multiprocessing import get_context

from maquetador.application.ports.i_generador_de_pdf import IGeneradorDePdf
from maquetador.domain.enums.idioma import Idioma
from maquetador.domain.vo.datos_del_informe import DatosDelInforme
from maquetador.infrastructure.pdf.generador_weasyprint import GeneradorWeasyPrint


def _pdf(datos: DatosDelInforme, idioma: Idioma, generado: datetime) -> bytes:
    return GeneradorWeasyPrint().pdf(datos, idioma, generado)  # en el proceso hijo: los datos llegan con pickle


def _calentar() -> None:
    import weasyprint  # noqa: F401 — lo que más tarda la primera vez (Pango, fuentes): mejor al arrancar


class GeneradorEnProcesos(IGeneradorDePdf):
    def __init__(self, procesos: int):
        self.procesos = procesos
        self.pool = ProcessPoolExecutor(max_workers=procesos, mp_context=get_context("spawn"))

    def pdf(self, datos: DatosDelInforme, idioma: Idioma, generado: datetime) -> bytes:
        return self.pool.submit(_pdf, datos, idioma, generado).result()  # espera en un hilo, no en el event loop

    def calentar(self) -> None:
        for futuro in [self.pool.submit(_calentar) for _ in range(self.procesos)]:
            futuro.result()

    def cerrar(self) -> None:
        self.pool.shutdown(cancel_futures=True)
```

- **`spawn`, no *fork***: quien crea el *pool* es el servidor gRPC (§0).
- **`calentar()`** importa WeasyPrint en cada proceso al arrancar: lo que más tarda la primera vez (Pango, las fuentes) no lo paga el primer PDF.
- **`pdf()` bloquea** esperando a su proceso; el servidor lo llama desde un hilo (`asyncio.to_thread`, §7.2), así que el *event loop* sigue atendiendo la salud y los rechazos mientras tanto.

### 6.6 El reloj y el *composition root*

```python
# maquetador/infrastructure/clock/reloj_sistema.py (módulo 118)
from datetime import datetime
from zoneinfo import ZoneInfo

from maquetador.application.ports.i_reloj import IReloj


class RelojSistema(IReloj):
    """La hora del sistema en la zona del servicio. El contenedor va en UTC: sin zona, el pie diría las 06:00 de un
    informe generado a las 07:00 de Madrid."""

    def __init__(self, zona: str):
        self.zona = ZoneInfo(zona)

    def ahora(self) -> datetime:
        return datetime.now(self.zona)
```

```python
# maquetador/infrastructure/container.py — composition root del maquetador (módulo 118)
#
# El ÚNICO sitio que sabe qué implementación va detrás de cada port. Funciones, como en estadísticas (89): el servidor
# gRPC pide container.maquetar_informe() en cada llamada.
from functools import lru_cache

from maquetador.ajustes import ajustes
from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.application.ports.i_reloj import IReloj
from maquetador.infrastructure.clock.reloj_sistema import RelojSistema
from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos


def reloj() -> IReloj:
    return RelojSistema(ajustes().zona_horaria)


@lru_cache
def generador() -> GeneradorEnProcesos:
    """Uno por proceso: es el pool, y sus procesos viven lo que vive el servidor."""
    return GeneradorEnProcesos(ajustes().procesos)


def maquetar_informe() -> IMaquetarInformeUseCase:
    return MaquetarInformeUseCase(generador=generador(), reloj=reloj())
```

El generador va con `@lru_cache`: **uno por proceso**, porque es el *pool*, y sus procesos viven lo que vive el servidor.

## 7. El *adapter* de entrada: el servidor gRPC

Antes de esta sección, genera el código del lado del maquetador: `sh contratos/generar.sh maquetador` (§2.3).

### 7.1 Del mensaje al modelo: `mensajes.py`

El *mapper* del *adapter* de entrada. Lo generado por `protoc` no sale de `infrastructure/grpc`: aquí se convierte en los *value objects* del dominio.

```python
# maquetador/infrastructure/grpc/mensajes.py — del mensaje de Protobuf al modelo del servicio (módulo 118)
#
# El mapper del adapter de entrada: lo generado por protoc no sale de infrastructure/grpc. Lo que no se puede leer
# (un decimal que no es un número, una fecha imposible) es DatosInvalidosException, como lo que el dominio rechaza.
from datetime import date
from decimal import Decimal, InvalidOperation

from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
from maquetador.domain.vo.datos_del_informe import (
    CategoriaDelInforme,
    DatosDelInforme,
    MovimientoDelInforme,
    PresupuestoDelInforme,
    ResumenDelInforme,
)
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb


def a_entrada(peticion: pb.MaquetarInformeRequest) -> MaquetarInformeInputDTO:
    d, r = peticion.datos, peticion.datos.resumen
    resumen = ResumenDelInforme(
        mes=_fecha(r.mes),
        gastos=_decimal(r.gastos),
        ingresos=_decimal(r.ingresos),
        balance=_decimal(r.balance),
        variacion=_decimal(r.variacion) if r.HasField("variacion") else None,
        por_categoria=tuple(
            CategoriaDelInforme(c.nombre, c.color, _decimal(c.total), _decimal(c.porcentaje)) for c in r.por_categoria
        ),
        presupuestos=tuple(
            PresupuestoDelInforme(p.categoria, _decimal(p.importe), _decimal(p.gastado), p.porcentaje)
            for p in r.presupuestos
        ),
    )
    movimientos = tuple(
        MovimientoDelInforme(
            fecha=_fecha(m.fecha),
            concepto=m.concepto,
            cuenta=m.cuenta,
            importe=_decimal(m.importe),
            categoria=m.categoria if m.HasField("categoria") else None,  # optional: "" es una categoría, sin él no
        )
        for m in d.movimientos
    )
    return MaquetarInformeInputDTO(
        datos=DatosDelInforme(hogar=d.hogar, resumen=resumen, movimientos=movimientos), idioma=peticion.idioma
    )


def _decimal(d: pb.Decimal) -> Decimal:
    try:
        valor = Decimal(d.valor)
    except InvalidOperation:
        raise DatosInvalidosException(f"{d.valor!r} no es un decimal") from None
    if not valor.is_finite():  # Decimal("NaN") e "Infinity" se leen, pero no son importes
        raise DatosInvalidosException(f"{d.valor!r} no es un decimal")
    return valor


def _fecha(f: pb.Fecha) -> date:
    try:
        return date(f.anio, f.mes, f.dia)
    except ValueError:  # un mensaje sin el campo trae 0/0/0: tampoco es una fecha
        raise DatosInvalidosException(f"{f.anio}-{f.mes}-{f.dia} no es una fecha") from None
```

- **`HasField`** distingue "no viene" de "vacío" en `variacion` (un mensaje) y en `categoria` (`optional`).
- **Lo que no se puede leer** (un decimal que no es un número, `NaN`, `Infinity`, una fecha imposible o un mensaje sin el campo, que trae `0/0/0`) es `DatosInvalidosException`, igual que lo que el dominio rechaza.

### 7.2 El servicio: `MaquetadorServicer`

```python
# maquetador/infrastructure/grpc/maquetador_servicer.py — adapter de entrada: el servicio gRPC (módulo 118)
import asyncio
from collections.abc import AsyncIterator, Callable

import grpc

from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.grpc.mensajes import a_entrada


class MaquetadorServicer(pb_grpc.MaquetadorServiceServicer):
    def __init__(self, maquetar: Callable[[], IMaquetarInformeUseCase], *, tiempo_minimo: float, trozo: int):
        self.maquetar, self.tiempo_minimo, self.trozo = maquetar, tiempo_minimo, trozo

    async def MaquetarInforme(  # el nombre del RPC en el .proto (CamelCase)
        self, request: pb.MaquetarInformeRequest, context: grpc.aio.ServicerContext
    ) -> AsyncIterator[pb.MaquetarInformeResponse]:
        # El deadline viaja con la llamada (cabecera grpc-timeout): el servidor sabe cuánto le queda a quien espera.
        # Si no llega para un PDF, ni empieza: el que llama ya habrá desistido cuando termine
        restante = context.time_remaining()
        if restante is not None and restante < self.tiempo_minimo:
            await context.abort(
                grpc.StatusCode.DEADLINE_EXCEEDED,
                f"Quedan {restante:.2f} s del deadline; maquetar necesita al menos {self.tiempo_minimo:g} s",
            )
        try:
            entrada = a_entrada(request)
            # El use case es síncrono y espera a su proceso del pool: en un hilo, para no parar el event loop
            pdf = await asyncio.to_thread(self.maquetar().ejecutar, entrada)
        except DatosInvalidosException as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        for inicio in range(0, len(pdf.contenido), self.trozo):
            yield pb.MaquetarInformeResponse(trozo=pdf.contenido[inicio : inicio + self.trozo])
```

- **`context.time_remaining()`**: lo que le queda a quien espera, calculado con la cabecera `grpc-timeout` que llegó con la llamada. `None` si el cliente no puso *deadline* (entonces maqueta: no hay nada que respetar).
- **`context.abort(...)`** termina la llamada con un código y un mensaje; no vuelve.
- **`asyncio.to_thread`**: el *use case* es síncrono y espera a su proceso del *pool*. En un hilo, el *event loop* del servidor sigue libre.
- **`yield` por trozos**: es un método de *server streaming*; cada `yield` es un `MaquetarInformeResponse`.

### 7.3 Quién llama: `SecretoCompartido`

Un ***server interceptor*** de `grpc.aio`: se ejecuta antes de que la llamada llegue al servicio, como un *middleware* de Django.

```python
# maquetador/infrastructure/security/secreto_compartido.py — quién puede llamar al maquetador (módulo 118)
#
# Un server interceptor: antes de cada llamada, la metadata tiene que traer `authorization: Bearer <secreto>`. Si falta
# o no coincide, UNAUTHENTICATED y el servicer ni se entera. La salud (grpc.health.v1) queda libre: la consultan el
# healthcheck de Docker y los balanceadores, y no dice nada que no se sepa.
#
# Es la primera capa, con sus límites dichos: un secreto compartido y estático (sin caducidad, igual para todos los que
# llaman) y, sin TLS, en claro por la red interna. El módulo 119 cambia QUÉ se comprueba aquí (un JWT de servicio, con
# su firma, `aud` y `scope`) y el 120 añade mTLS; el sitio y la forma (un interceptor) se quedan.
import hmac

import grpc

LIBRES = frozenset({"/grpc.health.v1.Health/Check", "/grpc.health.v1.Health/Watch"})


class SecretoCompartido(grpc.aio.ServerInterceptor):
    def __init__(self, secreto: str):
        self._esperado = f"Bearer {secreto}".encode()

    async def intercept_service(self, continuation, details: grpc.HandlerCallDetails):
        if details.method in LIBRES:
            return await continuation(details)
        cabecera = dict(details.invocation_metadata or ()).get("authorization", "")
        # compare_digest: el tiempo no depende de cuántos caracteres aciertan (un == sí, y deja adivinarlo por partes)
        if hmac.compare_digest(cabecera.encode(), self._esperado):
            return await continuation(details)
        return _rechazar(await continuation(details))


async def _abortar(_peticion, context: grpc.aio.ServicerContext):
    await context.abort(grpc.StatusCode.UNAUTHENTICATED, "Falta authorization: Bearer <secreto>, o no es el bueno")


def _rechazar(handler: grpc.RpcMethodHandler | None) -> grpc.RpcMethodHandler | None:
    """Un handler del mismo tipo (unary o stream) que el del método, que solo responde UNAUTHENTICATED."""
    if handler is None:  # un método que no existe: UNIMPLEMENTED, como sin interceptor
        return None
    serializacion = {
        "request_deserializer": handler.request_deserializer,
        "response_serializer": handler.response_serializer,
    }
    if handler.request_streaming and handler.response_streaming:
        return grpc.stream_stream_rpc_method_handler(_abortar, **serializacion)
    if handler.request_streaming:
        return grpc.stream_unary_rpc_method_handler(_abortar, **serializacion)
    if handler.response_streaming:
        return grpc.unary_stream_rpc_method_handler(_abortar, **serializacion)
    return grpc.unary_unary_rpc_method_handler(_abortar, **serializacion)
```

- **`hmac.compare_digest`**, no `==`: con `==`, la comparación se para en el primer carácter distinto, y midiendo cuánto tarda la respuesta se puede adivinar el secreto carácter a carácter (*timing attack*). `compare_digest` tarda lo mismo acierte lo que acierte.
- **La salud queda libre** (`Check` y `Watch` de `grpc.health.v1`): la consulta el *healthcheck* de Docker, y no dice nada que no se sepa. La *reflection* sí pide el secreto.
- **El rechazo es un *handler* del mismo tipo** que el del método (*unary* o *stream*), que solo aborta con `UNAUTHENTICATED`; el servicio ni se llama. El mensaje no dice el secreto.
- **Un método que no existe** sigue dando `UNIMPLEMENTED`, como sin interceptor.

### 7.4 Trazas: `telemetria.py`

Como la de estadísticas (89): apagada salvo con `OTEL_ENABLED=true`, y las mismas variables estándar. El interceptor de OpenTelemetry lee el `traceparent` de la *metadata*, así que la vista previa y su maquetación salen en la misma traza.

```python
# maquetador/infrastructure/telemetry/telemetria.py — OpenTelemetry del servicio (módulo 118, como el de estadísticas
# del 89). Apagado salvo con OTEL_ENABLED=true.
#
# Las mismas variables estándar (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo collector que Django: el
# interceptor de gRPC lee el traceparent de la metadata, y la vista previa y su maquetación salen en la misma traza.
import logging
import os

from opentelemetry import trace

logger = logging.getLogger(__name__)
_configurado = False


def activo() -> bool:
    return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}


def configurar(servicio: str, *, exportador=None) -> bool:
    """Trazas por OTLP. `exportador` solo para tests (en memoria)."""
    global _configurado
    if _configurado:
        return True
    if not (activo() or exportador):
        return False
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
    _configurado = True
    logger.info("OpenTelemetry activo")
    return True


def interceptores() -> list:
    """Los server interceptors de gRPC: un span por llamada, que continúa la traza de quien llama."""
    if not _configurado:
        return []
    from opentelemetry.instrumentation.grpc import aio_server_interceptor

    return [aio_server_interceptor()]
```

### 7.5 El servidor y su arranque

```python
# maquetador/infrastructure/grpc/servidor.py — el servidor gRPC (grpc.aio) y su arranque (módulo 118)
#
# Tres servicios en el mismo puerto: el del maquetador, el de salud (grpc.health.v1: SERVING / NOT_SERVING, lo que
# consultan el healthcheck de Docker, grpcurl o un balanceador) y, solo en desarrollo, reflection.
#
# Quién llama: un secreto compartido en la metadata (infrastructure/security/secreto_compartido.py). Sin TLS todavía: en
# este módulo el servicio solo existe en desarrollo, en una red interna de Docker y sin puerto publicado. El JWT de
# servicio (119) sustituye al secreto, y mTLS (120) cifra el canal y autentica la conexión.
import asyncio
import logging
import signal
from collections.abc import Callable

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection

from maquetador.ajustes import Ajustes, ajustes
from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_case import IMaquetarInformeUseCase
from maquetador.infrastructure import container
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.grpc.maquetador_servicer import MaquetadorServicer
from maquetador.infrastructure.security.secreto_compartido import SecretoCompartido
from maquetador.infrastructure.telemetry import telemetria

logger = logging.getLogger(__name__)
SERVICIO = pb.DESCRIPTOR.services_by_name["MaquetadorService"].full_name  # gastos.maquetador.v1.MaquetadorService
PARADA = 10.0  # s: lo que se deja terminar a las llamadas en curso al parar (Docker espera 10 s antes de SIGKILL)


def crear_servidor(
    a: Ajustes, maquetar: Callable[[], IMaquetarInformeUseCase]
) -> tuple[grpc.aio.Server, health.aio.HealthServicer, int]:
    """El servidor montado y sin arrancar, con el puerto en el que escucha (con "…:0", uno libre: los tests)."""
    servidor = grpc.aio.server(
        # Load shedding: con `concurrentes` llamadas en curso, la siguiente recibe RESOURCE_EXHAUSTED sin esperar
        maximum_concurrent_rpcs=a.concurrentes,
        # Primero la traza (también la de una llamada rechazada) y después quién llama
        interceptors=[*telemetria.interceptores(), SecretoCompartido(a.secreto.get_secret_value())],
    )
    servicer = MaquetadorServicer(maquetar, tiempo_minimo=a.tiempo_minimo, trozo=a.trozo)
    pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
    salud = health.aio.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(salud, servidor)
    if a.reflection:
        nombres = (SERVICIO, health_pb2.DESCRIPTOR.services_by_name["Health"].full_name, reflection.SERVICE_NAME)
        reflection.enable_server_reflection(nombres, servidor)
    puerto = servidor.add_insecure_port(a.direccion)
    return servidor, salud, puerto


async def marcar(salud: health.aio.HealthServicer, estado) -> None:
    for nombre in ("", SERVICIO):  # "": el servidor entero, lo que pregunta un health check sin servicio
        await salud.set(nombre, estado)


async def servir(a: Ajustes) -> None:
    generador = container.generador()
    generador.calentar()  # los procesos del pool, con WeasyPrint ya importado: el primer PDF no paga el arranque
    servidor, salud, puerto = crear_servidor(a, container.maquetar_informe)
    await servidor.start()
    await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
    logger.info("Maquetador escuchando en el puerto %s (reflection: %s)", puerto, a.reflection)

    parar = asyncio.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(senal, parar.set)
    await parar.wait()
    # Parada ordenada: primero NOT_SERVING (quien mira la salud deja de mandar), y las llamadas en curso terminan;
    # las nuevas reciben UNAVAILABLE, que el cliente reintenta en otro sitio (su retryPolicy)
    await marcar(salud, health_pb2.HealthCheckResponse.NOT_SERVING)
    await servidor.stop(PARADA)
    generador.cerrar()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    telemetria.configurar("maquetador")
    asyncio.run(servir(ajustes()))
```

- **Tres servicios en el mismo puerto**: el del maquetador, el de **salud** (`grpc.health.v1`: `SERVING` o `NOT_SERVING`, para `""` —el servidor entero— y para el servicio) y, solo con `MAQUETADOR_REFLECTION`, la ***reflection*** (que deja a `grpcurl` descubrir los servicios y sus mensajes sin el `.proto`).
- **`maximum_concurrent_rpcs`**: el *load shedding*. Con `concurrentes` llamadas en curso, la siguiente recibe `RESOURCE_EXHAUSTED` al momento.
- **Los interceptores, en orden**: primero la traza (también se traza una llamada rechazada) y después quién llama.
- **`add_insecure_port`**: sin TLS en este módulo (el 120 lo añade). Con `127.0.0.1:0`, el sistema elige un puerto libre y `crear_servidor` lo devuelve: es lo que usan los tests.
- **Parada ordenada**: con `SIGTERM` (lo que manda `docker stop`), primero `NOT_SERVING` (quien mira la salud deja de mandar), después `stop(10)`: las llamadas en curso tienen 10 s para terminar (Docker espera 10 s antes del `SIGKILL`) y las nuevas reciben `UNAVAILABLE`, que el cliente reintenta.

### 7.6 Los puntos de entrada: `grpc.py` y `salud.py`

```python
# maquetador/grpc.py — el punto de entrada del servidor gRPC: `python -m maquetador.grpc` (CMD del Dockerfile, 118)
#
# El código está en infrastructure/grpc. El `if __name__` no es un adorno: los procesos del pool de PDF se crean con
# "spawn" y vuelven a importar este módulo, y sin él cada uno arrancaría otro servidor.
from maquetador.infrastructure.grpc.servidor import main

if __name__ == "__main__":
    main()
```

El `if __name__ == "__main__"` no es un adorno: los procesos del *pool* se crean con `spawn`, vuelven a importar el módulo principal, y sin él cada uno arrancaría otro servidor.

```python
# maquetador/salud.py — `python -m maquetador.salud`: el HEALTHCHECK del Dockerfile (módulo 118)
#
# Pregunta al servicio de salud de gRPC (grpc.health.v1) del propio contenedor: 0 si responde SERVING, 1 si no. El
# grpc_health_probe oficial es otro binario que meter en la imagen; con grpcio ya instalado, son diez líneas.
import sys

import grpc
from grpc_health.v1 import health_pb2, health_pb2_grpc

from maquetador.ajustes import ajustes


def main() -> int:
    puerto = ajustes().direccion.rsplit(":", 1)[1]
    with grpc.insecure_channel(f"127.0.0.1:{puerto}") as canal:
        try:
            r = health_pb2_grpc.HealthStub(canal).Check(health_pb2.HealthCheckRequest(service=""), timeout=3)
        except grpc.RpcError as e:
            print(f"maquetador: {e.code().name}", file=sys.stderr)
            return 1
    print(f"maquetador: {health_pb2.HealthCheckResponse.ServingStatus.Name(r.status)}")
    return 0 if r.status == health_pb2.HealthCheckResponse.SERVING else 1


if __name__ == "__main__":
    sys.exit(main())
```

Es el `HEALTHCHECK` del `Dockerfile` (§9.1). El `grpc_health_probe` oficial es otro binario que meter en la imagen; con grpcio ya instalado, son diez líneas.

Arráncalo dentro de `dev` y pregúntale por su salud desde otra terminal:

```text
$ cd maquetador && uv run python -m maquetador.grpc
2026-11-24 17:40:00,113 INFO maquetador.infrastructure.grpc.servidor Maquetador escuchando en el puerto 50051 (reflection: True)

$ uv run python -m maquetador.salud        # en otra terminal
maquetador: SERVING
```

`Ctrl+C` (o `SIGTERM`) lo para de forma ordenada (§7.5).

## 8. Los tests del maquetador

En espejo de las capas, como en el 89: dominio y aplicación con *fakes*, en milisegundos; el PDF de verdad; y el servidor gRPC **de verdad**, en un puerto libre de `127.0.0.1`, con un cliente de verdad.

### 8.1 Los *fakes*

```python
# maquetador/tests/fakes/datos.py
"""Unos datos del informe de ejemplo, los mismos del test del PDF de Django (módulos 78 y 88)."""

from datetime import date
from decimal import Decimal

from maquetador.domain.vo.datos_del_informe import (
    CategoriaDelInforme,
    DatosDelInforme,
    MovimientoDelInforme,
    PresupuestoDelInforme,
    ResumenDelInforme,
)

OCT = date(2026, 10, 1)


def datos_de_octubre(hogar: str = "Casa") -> DatosDelInforme:
    resumen = ResumenDelInforme(
        mes=OCT,
        gastos=Decimal("1254.50"),
        ingresos=Decimal("2000"),
        balance=Decimal("745.50"),
        variacion=Decimal("12.25"),
        por_categoria=(
            CategoriaDelInforme("Comida", "#1e88e5", Decimal("1234.50"), Decimal("98.4")),
            CategoriaDelInforme("Sin categoría", "#9e9e9e", Decimal("20.00"), Decimal("1.6")),
        ),
        presupuestos=(PresupuestoDelInforme("Comida", Decimal("1000"), Decimal("1234.50"), 123),),
    )
    movimientos = (
        MovimientoDelInforme(date(2026, 10, 2), "Muebles", "Común", Decimal("-1234.50"), "Comida"),
        MovimientoDelInforme(date(2026, 10, 5), "Cine", "Común", Decimal("-20"), None),
    )
    return DatosDelInforme(hogar=hogar, resumen=resumen, movimientos=movimientos)
```

```python
# maquetador/tests/fakes/generador_fake.py
"""IGeneradorDePdf: un «PDF» de unos bytes, y lo que ha recibido (módulo 118)."""

import threading

from maquetador.application.ports.i_generador_de_pdf import IGeneradorDePdf


class GeneradorFake(IGeneradorDePdf):
    def __init__(self, contenido: bytes = b"%PDF-1.7 fake", *, espera: threading.Event | None = None):
        self.contenido, self.espera = contenido, espera
        self.llamadas = []  # (datos, idioma, generado)

    def pdf(self, datos, idioma, generado):
        self.llamadas.append((datos, idioma, generado))
        if self.espera is not None:  # un PDF que tarda lo que el test quiera: hasta que suelte el evento
            self.espera.wait(timeout=10)
        return self.contenido
```

```python
# maquetador/tests/fakes/reloj_fake.py
"""IReloj con un momento fijo (módulo 118)."""

from datetime import datetime

from maquetador.application.ports.i_reloj import IReloj


class RelojFake(IReloj):
    def __init__(self, ahora: datetime):
        self._ahora = ahora

    def ahora(self) -> datetime:
        return self._ahora
```

### 8.2 Dominio y aplicación

```python
# maquetador/tests/domain/test_datos_del_informe.py
"""Los datos del informe se validan al crearse: el maquetador no se fía de quien lo llama (módulo 118)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from maquetador.domain.enums.idioma import Idioma
from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException
from maquetador.domain.vo.datos_del_informe import CategoriaDelInforme
from tests.fakes.datos import datos_de_octubre


@pytest.mark.parametrize("color", ["#1e88e5", "#ABCDEF"])
def test_un_color_rrggbb_vale(color):
    assert CategoriaDelInforme("Ocio", color, Decimal("1"), Decimal("100")).color == color


@pytest.mark.parametrize("color", ["red", "#fff", "#1e88e5; background-image: url(http://x)", "#1e88e5\n", ""])
def test_un_color_que_no_es_rrggbb_no_llega_al_css(color):
    """El color acaba en un atributo style: cualquier otra cosa sería CSS de quien llama."""
    with pytest.raises(DatosInvalidosException, match="#rrggbb"):
        CategoriaDelInforme("Ocio", color, Decimal("1"), Decimal("100"))


def test_el_mes_es_su_dia_1():
    datos = datos_de_octubre()
    with pytest.raises(DatosInvalidosException, match="día 1"):
        replace(datos.resumen, mes=date(2026, 10, 15))


@pytest.mark.parametrize("hogar", ["", "   "])
def test_el_informe_lleva_el_nombre_del_hogar(hogar):
    with pytest.raises(DatosInvalidosException, match="nombre del hogar"):
        datos_de_octubre(hogar=hogar)


@pytest.mark.parametrize(("texto", "idioma"), [("es", Idioma.ES), ("en", Idioma.EN), ("", Idioma.ES)])
def test_los_idiomas_que_se_maquetan(texto, idioma):
    assert Idioma.desde(texto) is idioma


def test_otro_idioma_es_un_dato_invalido():
    with pytest.raises(IdiomaNoSoportadoException, match="'fr'") as e:
        Idioma.desde("fr")
    assert isinstance(e.value, DatosInvalidosException)  # por gRPC, INVALID_ARGUMENT como los demás
```

```python
# maquetador/tests/application/test_maquetar_informe_use_case.py
"""El caso de uso con fakes: ni WeasyPrint, ni gRPC, ni reloj de verdad (módulo 118)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.domain.enums.idioma import Idioma
from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.fakes.reloj_fake import RelojFake

AHORA = datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid"))


@pytest.fixture
def generador():
    return GeneradorFake(b"%PDF-1.7 octubre")


@pytest.fixture
def maquetar(generador):
    return MaquetarInformeUseCase(generador=generador, reloj=RelojFake(AHORA))


def test_maqueta_los_datos_en_su_idioma_con_la_hora_del_servicio(maquetar, generador):
    datos = datos_de_octubre()

    pdf = maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos, idioma="en"))

    assert pdf.contenido == b"%PDF-1.7 octubre"
    assert generador.llamadas == [(datos, Idioma.EN, AHORA)]


def test_sin_idioma_en_espanol(maquetar, generador):
    maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos_de_octubre()))
    assert generador.llamadas[0][1] is Idioma.ES


def test_un_idioma_que_no_hay_ni_llega_al_generador(maquetar, generador):
    with pytest.raises(IdiomaNoSoportadoException):
        maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos_de_octubre(), idioma="fr"))
    assert generador.llamadas == []
```

### 8.3 El PDF

```python
# maquetador/tests/infrastructure/conftest.py
from datetime import datetime
from zoneinfo import ZoneInfo

import pypdfium2 as pdfium
import pytest

GENERADO = datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid"))
SECRETO = "secreto-de-los-tests-de-32-caracteres"
AUTORIZADO = (("authorization", f"Bearer {SECRETO}"),)


def texto_pdf(contenido: bytes) -> str:
    """El texto del PDF, como en los tests del 78: los bytes no se comparan (llevan la fecha de creación)."""
    pdf = pdfium.PdfDocument(contenido)
    try:
        return "\n".join(p.get_textpage().get_text_range() for p in pdf)
    finally:
        pdf.close()


@pytest.fixture
def generado():
    return GENERADO
```

```python
# maquetador/tests/infrastructure/pdf/test_generador_weasyprint.py
"""El PDF del mes con Jinja2, Babel y WeasyPrint (módulo 118): el mismo texto que el de Django."""

from dataclasses import replace

from babel.messages.extract import extract_from_file

from maquetador.domain.enums.idioma import Idioma
from maquetador.infrastructure.pdf import generador_weasyprint
from maquetador.infrastructure.pdf.generador_weasyprint import PLANTILLAS, GeneradorWeasyPrint
from maquetador.infrastructure.pdf.traducciones import traducciones
from tests.fakes.datos import datos_de_octubre
from tests.infrastructure.conftest import texto_pdf


def test_el_pdf_lleva_el_resumen_y_los_movimientos_agrupados(generado):
    contenido = GeneradorWeasyPrint().pdf(datos_de_octubre(), Idioma.ES, generado)

    assert contenido.startswith(b"%PDF-")
    texto = texto_pdf(contenido)
    assert "Informe mensual" in texto and "Casa · Octubre 2026" in texto  # también la cabecera de página
    assert "1\xa0254,50 €" in texto  # los miles con espacio duro, como floatformat:"2g" de Django en español
    assert "+12,3 %" in texto  # 12,25 → 12,3: la mitad, hacia arriba (como floatformat)
    assert "02/10/2026 Muebles Común -1\xa0234,50 €" in texto and "05/10/2026 Cine Común -20,00 €" in texto
    assert "Sin categoría" in texto and "Comida 1\xa0000,00 € 1\xa0234,50 € 123" in texto
    assert "Generado el 1 de noviembre de 2026 a las 07:00." in texto and "Página 1 / 1" in texto


def test_en_ingles_con_sus_textos_y_sus_formatos(generado):
    texto = texto_pdf(GeneradorWeasyPrint().pdf(datos_de_octubre(), Idioma.EN, generado))

    assert "Monthly report" in texto and "Casa · October 2026" in texto
    assert "10/02/2026 Muebles Común -1,234.50 €" in texto and "Uncategorized" in texto
    # Según la versión de CLDR, Babel separa «AM» con un espacio estrecho (U+202F) o con uno normal
    assert "Generated on Nov 1, 2026, 7:00\u202fAM." in texto or "Generated on Nov 1, 2026, 7:00 AM." in texto


def test_el_nombre_del_hogar_es_texto_no_html(generado):
    html = GeneradorWeasyPrint().html(datos_de_octubre(hogar="<b>Casa</b>"), Idioma.ES, generado)
    assert "&lt;b&gt;Casa&lt;/b&gt;" in html and "<b>Casa</b>" not in html  # autoescape


def test_sin_movimientos_ni_gastos(generado):
    datos = datos_de_octubre()
    vacio = replace(datos, resumen=replace(datos.resumen, por_categoria=(), presupuestos=()), movimientos=())
    texto = texto_pdf(GeneradorWeasyPrint().pdf(vacio, Idioma.ES, generado))
    assert "Sin gastos este mes." in texto and "No hay movimientos este mes." in texto
    assert "Presupuestos" not in texto


def test_todas_las_cadenas_de_la_plantilla_estan_traducidas():
    """Las que saca `pybabel extract` (babel.cfg) tienen su traducción en cada catálogo."""
    cadenas = {m[1] for m in extract_from_file("jinja2.ext:babel_extract", PLANTILLAS / "mensual.html", options={})}
    assert len(cadenas) == 20
    ingles = traducciones(Idioma.EN)
    assert [c for c in cadenas if ingles.gettext(c) == c and c != "Balance"] == []


def test_el_pdf_no_pide_nada_fuera_ni_al_disco(monkeypatch, generado):
    """Una URL que acabara en el HTML o el CSS no sale del contenedor (SSRF) ni lee sus archivos: solo data:."""
    import urllib.request

    pedidas = []
    abrir = urllib.request.OpenerDirector.open

    def registrar(self, peticion, *args, **kwargs):
        url = getattr(peticion, "full_url", peticion)
        if not url.startswith("data:"):
            pedidas.append(url)
        return abrir(self, peticion, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", registrar)
    html = (
        '<link rel="stylesheet" href="http://169.254.169.254/latest/meta-data/x.css">'
        '<img src="file:///etc/hostname"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'
    )
    monkeypatch.setattr(generador_weasyprint.GeneradorWeasyPrint, "html", lambda *a: html)

    assert GeneradorWeasyPrint().pdf(datos_de_octubre(), Idioma.ES, generado).startswith(b"%PDF-")
    assert pedidas == []
```

```python
# maquetador/tests/infrastructure/pdf/test_generador_en_procesos.py
"""El generador en un pool de procesos "spawn" (módulo 118): el mismo PDF, maquetado en otro intérprete."""

import os

import pytest

from maquetador.domain.enums.idioma import Idioma
from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos
from tests.fakes.datos import datos_de_octubre
from tests.infrastructure.conftest import texto_pdf


@pytest.fixture
def en_procesos():
    g = GeneradorEnProcesos(procesos=2)
    yield g
    g.cerrar()


def test_maqueta_en_otro_proceso(en_procesos, generado):
    en_procesos.calentar()
    assert {en_procesos.pool.submit(os.getpid).result() for _ in range(4)} - {os.getpid()}  # en otro proceso

    texto = texto_pdf(en_procesos.pdf(datos_de_octubre(), Idioma.ES, generado))

    assert "Casa · Octubre 2026" in texto and "Generado el 1 de noviembre de 2026 a las 07:00." in texto


def test_los_procesos_no_son_un_fork_del_servidor(en_procesos):
    assert en_procesos.pool._mp_context.get_start_method() == "spawn"
```

### 8.4 El servidor gRPC

Una petición de prueba, con el mensaje tal como lo manda Django:

```python
# maquetador/tests/infrastructure/grpc/peticion.py
"""Del modelo al mensaje de Protobuf: lo que hace el cliente (Django), aquí para escribir los tests (módulo 118)."""

from maquetador.domain.vo.datos_del_informe import DatosDelInforme
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb


def peticion(datos: DatosDelInforme, idioma: str = "es") -> pb.MaquetarInformeRequest:
    r = datos.resumen

    def dec(valor):
        return pb.Decimal(valor=str(valor))

    def fecha(d):
        return pb.Fecha(anio=d.year, mes=d.month, dia=d.day)

    resumen = pb.ResumenDelInforme(
        mes=fecha(r.mes),
        gastos=dec(r.gastos),
        ingresos=dec(r.ingresos),
        balance=dec(r.balance),
        variacion=dec(r.variacion) if r.variacion is not None else None,
        por_categoria=[
            pb.CategoriaDelInforme(nombre=c.nombre, color=c.color, total=dec(c.total), porcentaje=dec(c.porcentaje))
            for c in r.por_categoria
        ],
        presupuestos=[
            pb.PresupuestoDelInforme(
                categoria=p.categoria, importe=dec(p.importe), gastado=dec(p.gastado), porcentaje=p.porcentaje
            )
            for p in r.presupuestos
        ],
    )
    movimientos = [
        pb.MovimientoDelInforme(
            fecha=fecha(m.fecha), concepto=m.concepto, cuenta=m.cuenta, importe=dec(m.importe), categoria=m.categoria
        )
        for m in datos.movimientos
    ]
    return pb.MaquetarInformeRequest(
        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos), idioma=idioma
    )
```

```python
# maquetador/tests/infrastructure/grpc/test_mensajes.py
"""Del mensaje de Protobuf al modelo del servicio (módulo 118)."""

import pytest

from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from maquetador.infrastructure.grpc.mensajes import a_entrada
from tests.fakes.datos import datos_de_octubre
from tests.infrastructure.grpc.peticion import peticion


def test_ida_y_vuelta():
    datos = datos_de_octubre()
    entrada = a_entrada(peticion(datos, "en"))
    assert entrada.datos == datos and entrada.idioma == "en"


def test_sin_variacion_ni_categoria_son_none_no_cero_ni_vacio():
    """`variacion` es un mensaje (tiene presencia) y `categoria`, optional: «no viene» no es 0 ni ""."""
    p = peticion(datos_de_octubre())
    p.datos.resumen.ClearField("variacion")
    entrada = a_entrada(p)
    assert entrada.datos.resumen.variacion is None
    assert entrada.datos.movimientos[1].categoria is None and entrada.datos.movimientos[0].categoria == "Comida"


@pytest.mark.parametrize("valor", ["", "1,5", "abc", "NaN", "Infinity"])
def test_un_decimal_que_no_es_un_numero(valor):
    p = peticion(datos_de_octubre())
    p.datos.resumen.gastos.valor = valor
    with pytest.raises(DatosInvalidosException, match="no es un decimal"):
        a_entrada(p)


def test_una_peticion_vacia_no_es_un_informe():
    with pytest.raises(DatosInvalidosException, match="no es una fecha"):
        a_entrada(pb.MaquetarInformeRequest())
```

El servidor entero: trozos, *deadline* (sin empezar, venciendo a mitad y sin *deadline*), `INVALID_ARGUMENT`, *load shedding*, salud, *reflection* y el secreto.

```python
# maquetador/tests/infrastructure/grpc/test_servidor.py
"""El servidor gRPC de verdad, en un puerto libre de este equipo (módulo 118): deadlines, códigos de estado, load
shedding, salud y reflection. El caso de uso, con el generador de verdad o con uno que tarda lo que el test quiera."""

import asyncio
import threading
import time

import grpc
import pytest
from grpc_health.v1 import health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc

from maquetador.ajustes import Ajustes
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.grpc.servidor import SERVICIO, crear_servidor, marcar
from maquetador.infrastructure.pdf.generador_weasyprint import GeneradorWeasyPrint
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.conftest import AUTORIZADO, GENERADO, SECRETO, texto_pdf
from tests.infrastructure.grpc.peticion import peticion


@pytest.fixture
async def arrancar():
    """await arrancar(generador, **ajustes) → un canal a un servidor nuevo, ya SERVING. Al acabar, todo se cierra."""
    abiertos = []

    async def _arrancar(generador, **cambios):
        a = Ajustes(
            _env_file=None, **({"direccion": "127.0.0.1:0", "tiempo_minimo": 0.0, "secreto": SECRETO} | cambios)
        )
        caso_de_uso = MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO))
        servidor, salud, puerto = crear_servidor(a, lambda: caso_de_uso)
        await servidor.start()
        await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
        canal = grpc.aio.insecure_channel(f"127.0.0.1:{puerto}")
        abiertos.append((servidor, canal))
        return canal

    yield _arrancar
    for servidor, canal in abiertos:
        await canal.close()
        await servidor.stop(None)


async def maquetar(canal, p, *, metadata=AUTORIZADO, **kwargs) -> tuple[bytes, int]:
    llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(p, metadata=metadata, **kwargs)
    trozos = [r.trozo async for r in llamada]
    return b"".join(trozos), len(trozos)


async def test_el_pdf_llega_en_trozos(arrancar):
    canal = await arrancar(GeneradorWeasyPrint(), trozo=4096)

    pdf, trozos = await maquetar(canal, peticion(datos_de_octubre()), timeout=10)

    assert trozos > 1 and trozos == -(-len(pdf) // 4096)  # el PDF entero, en trozos de 4 KiB como mucho
    assert "Casa · Octubre 2026" in texto_pdf(pdf) and "Generado el 1 de noviembre de 2026 a las 07:00." in texto_pdf(
        pdf
    )


async def test_si_no_le_queda_tiempo_ni_empieza(arrancar):
    generador = GeneradorFake()
    canal = await arrancar(generador, tiempo_minimo=2.0)

    inicio = time.monotonic()
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await maquetar(canal, peticion(datos_de_octubre()), timeout=0.5)

    assert e.value.code() is grpc.StatusCode.DEADLINE_EXCEEDED
    assert "maquetar necesita al menos 2 s" in e.value.details()  # lo dice el servidor: no venció en el cliente
    assert time.monotonic() - inicio < 0.4 and generador.llamadas == []  # al momento, y sin maquetar


async def test_el_deadline_que_vence_mientras_maqueta(arrancar):
    suelta = threading.Event()
    canal = await arrancar(GeneradorFake(espera=suelta))
    try:
        with pytest.raises(grpc.aio.AioRpcError) as e:
            await maquetar(canal, peticion(datos_de_octubre()), timeout=0.3)
        assert e.value.code() is grpc.StatusCode.DEADLINE_EXCEEDED
    finally:
        suelta.set()


async def test_sin_deadline_tambien_maqueta(arrancar):
    canal = await arrancar(GeneradorFake(b"%PDF-1.7 sin prisa"), tiempo_minimo=2.0)
    assert await maquetar(canal, peticion(datos_de_octubre())) == (b"%PDF-1.7 sin prisa", 1)


@pytest.mark.parametrize(
    ("estropear", "detalle"),
    [
        (lambda p: setattr(p.datos.resumen.por_categoria[0], "color", "red; x: url(http://a)"), "#rrggbb"),
        (lambda p: setattr(p, "idioma", "fr"), "No se maqueta en 'fr'"),
        (lambda p: setattr(p.datos.resumen.gastos, "valor", "mil"), "no es un decimal"),
    ],
)
async def test_unos_datos_que_no_valen_son_invalid_argument(arrancar, estropear, detalle):
    generador = GeneradorFake()
    canal = await arrancar(generador)
    p = peticion(datos_de_octubre())
    estropear(p)

    with pytest.raises(grpc.aio.AioRpcError) as e:
        await maquetar(canal, p, timeout=5)

    assert e.value.code() is grpc.StatusCode.INVALID_ARGUMENT and detalle in e.value.details()
    assert generador.llamadas == []


async def test_load_shedding_lo_que_no_cabe_es_resource_exhausted_al_momento(arrancar):
    suelta = threading.Event()
    generador = GeneradorFake(espera=suelta)
    canal = await arrancar(generador, concurrentes=1)
    primera = asyncio.create_task(maquetar(canal, peticion(datos_de_octubre()), timeout=10))
    while not generador.llamadas:  # la primera ya está maquetando
        await asyncio.sleep(0.01)

    inicio = time.monotonic()
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await maquetar(canal, peticion(datos_de_octubre()), timeout=10)

    assert e.value.code() is grpc.StatusCode.RESOURCE_EXHAUSTED
    assert time.monotonic() - inicio < 0.5  # no espera su turno: se descarta (y quien llama decide)
    suelta.set()
    assert (await primera)[0] == b"%PDF-1.7 fake"  # la que estaba en curso termina bien


async def test_la_salud_del_servidor_y_del_servicio(arrancar):
    canal = await arrancar(GeneradorFake())
    salud = health_pb2_grpc.HealthStub(canal)
    for nombre in ("", SERVICIO):
        r = await salud.Check(health_pb2.HealthCheckRequest(service=nombre), timeout=2)
        assert r.status == health_pb2.HealthCheckResponse.SERVING
    assert SERVICIO == "gastos.maquetador.v1.MaquetadorService"


async def listar_servicios(canal, metadata=AUTORIZADO) -> list[str]:
    llamada = reflection_pb2_grpc.ServerReflectionStub(canal).ServerReflectionInfo(
        iter([reflection_pb2.ServerReflectionRequest(list_services="")]), timeout=2, metadata=metadata
    )
    async for respuesta in llamada:
        return sorted(s.name for s in respuesta.list_services_response.service)


async def test_sin_reflection_por_defecto(arrancar):
    canal = await arrancar(GeneradorFake())
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await listar_servicios(canal)
    assert e.value.code() is grpc.StatusCode.UNIMPLEMENTED


async def test_con_reflection_en_desarrollo(arrancar):
    canal = await arrancar(GeneradorFake(), reflection=True)
    assert await listar_servicios(canal) == [
        "gastos.maquetador.v1.MaquetadorService",
        "grpc.health.v1.Health",
        "grpc.reflection.v1alpha.ServerReflection",
    ]


# ── Quién llama: authorization: Bearer <secreto> en la metadata ──
@pytest.mark.parametrize(
    "metadata",
    [
        None,
        (("authorization", "Bearer otro"),),
        (("authorization", SECRETO),),
        (("authorization", f"bearer {SECRETO}"),),
    ],
    ids=["sin-metadata", "otro-secreto", "sin-bearer", "bearer-en-minusculas"],
)
async def test_sin_el_secreto_unauthenticated_y_ni_se_maqueta(arrancar, metadata):
    generador = GeneradorFake()
    canal = await arrancar(generador)

    with pytest.raises(grpc.aio.AioRpcError) as e:
        await maquetar(canal, peticion(datos_de_octubre()), metadata=metadata, timeout=5)

    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and generador.llamadas == []
    assert SECRETO not in e.value.details()  # el mensaje no dice cuál es


async def test_con_el_secreto_maqueta(arrancar):
    canal = await arrancar(GeneradorFake(b"%PDF-1.7 autorizado"))
    assert await maquetar(canal, peticion(datos_de_octubre()), timeout=5) == (b"%PDF-1.7 autorizado", 1)


async def test_la_salud_no_pide_secreto(arrancar):
    """La consulta el healthcheck de Docker (maquetador/salud.py), que no tiene por qué conocerlo."""
    canal = await arrancar(GeneradorFake())
    r = await health_pb2_grpc.HealthStub(canal).Check(health_pb2.HealthCheckRequest(service=""), timeout=2)
    assert r.status == health_pb2.HealthCheckResponse.SERVING


async def test_reflection_tambien_pide_el_secreto(arrancar):
    canal = await arrancar(GeneradorFake(), reflection=True)
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await listar_servicios(canal, metadata=None)
    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
```

Y el proceso de verdad: `python -m maquetador.grpc` arranca, responde a la salud, maqueta un PDF y para con `SIGTERM` (después, la salud da 1).

```python
# maquetador/tests/infrastructure/grpc/test_proceso.py
"""El proceso entero, como en el contenedor (módulo 118): `python -m maquetador.grpc`, su healthcheck
(`python -m maquetador.salud`) y la parada con SIGTERM."""

import os
import signal
import socket
import subprocess
import sys
import time

import grpc

from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from tests.fakes.datos import datos_de_octubre
from tests.infrastructure.conftest import AUTORIZADO, SECRETO, texto_pdf
from tests.infrastructure.grpc.peticion import peticion


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def salud(entorno) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "maquetador.salud"], env=entorno, capture_output=True, text=True)


def test_arranca_responde_y_para_con_sigterm():
    puerto = puerto_libre()
    entorno = os.environ | {
        "MAQUETADOR_DIRECCION": f"127.0.0.1:{puerto}",
        "MAQUETADOR_PROCESOS": "1",
        "MAQUETADOR_SECRETO": SECRETO,
    }
    servidor = subprocess.Popen([sys.executable, "-m", "maquetador.grpc"], env=entorno, stderr=subprocess.PIPE)
    try:
        for _ in range(100):  # el pool de PDF se calienta antes de abrir el puerto
            if (r := salud(entorno)).returncode == 0:
                break
            time.sleep(0.1)
        assert r.stdout == "maquetador: SERVING\n"

        with grpc.insecure_channel(f"127.0.0.1:{puerto}") as canal:
            llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
                peticion(datos_de_octubre()), timeout=20, metadata=AUTORIZADO
            )
            assert "Casa · Octubre 2026" in texto_pdf(b"".join(t.trozo for t in llamada))
    finally:
        servidor.send_signal(signal.SIGTERM)
        assert servidor.wait(timeout=15) == 0  # para ordenadamente: NOT_SERVING, termina lo que tenga y sale
    assert salud(entorno).returncode == 1
```

### 8.5 Los ajustes del secreto

```python
# maquetador/tests/infrastructure/security/test_ajustes.py
"""El secreto del maquetador (módulo 118): obligatorio y, fuera de desarrollo, ni el del repositorio ni uno corto."""

import pytest
from pydantic import ValidationError

from maquetador.ajustes import SECRETO_DE_DESARROLLO, Ajustes


def test_sin_secreto_no_arranca(monkeypatch):
    monkeypatch.delenv("MAQUETADOR_SECRETO", raising=False)
    with pytest.raises(ValidationError, match="secreto"):
        Ajustes(_env_file=None)


def test_el_de_desarrollo_solo_en_desarrollo():
    assert Ajustes(_env_file=None, entorno="desarrollo", secreto=SECRETO_DE_DESARROLLO)
    with pytest.raises(ValidationError, match="el de desarrollo"):
        Ajustes(_env_file=None, secreto=SECRETO_DE_DESARROLLO)  # sin decir el entorno: es de verdad


def test_fuera_de_desarrollo_al_menos_32_caracteres():
    with pytest.raises(ValidationError, match="32 caracteres"):
        Ajustes(_env_file=None, secreto="corto")
    assert Ajustes(_env_file=None, secreto="x" * 32).secreto.get_secret_value() == "x" * 32


def test_el_secreto_no_sale_en_los_logs():
    assert "x" * 32 not in repr(Ajustes(_env_file=None, secreto="x" * 32))  # SecretStr: '**********'
```

### 8.6 En verde

```text
$ uv run pytest
============================= test session starts ==============================
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0
rootdir: …/maquetador
configfile: pyproject.toml
testpaths: tests
plugins: time-machine-3.6.0, asyncio-1.5.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collected 56 items
tests/application/test_maquetar_informe_use_case.py ...                  [  5%]
tests/domain/test_datos_del_informe.py ..............                    [ 30%]
tests/infrastructure/grpc/test_mensajes.py ........                      [ 44%]
tests/infrastructure/grpc/test_proceso.py .                              [ 46%]
tests/infrastructure/grpc/test_servidor.py ..................            [ 78%]
tests/infrastructure/pdf/test_generador_en_procesos.py ..                [ 82%]
tests/infrastructure/pdf/test_generador_weasyprint.py ......             [ 92%]
tests/infrastructure/security/test_ajustes.py ....                       [100%]
============================== 56 passed in 5.81s ==============================
$ uv run lint-imports
---------

Analyzed 77 files, 112 dependencies.
------------------------------------

El dominio y la aplicación no conocen gRPC, Protobuf, la plantilla, el motor de 
PDF ni la configuración KEPT
El dominio es Python puro: ni siquiera Pydantic KEPT
maquetador: cada capa solo importa las de debajo KEPT
Lo generado por protoc solo lo usa el adapter de gRPC KEPT
La autenticación es de gRPC, no del contrato: no conoce los mensajes del 
maquetador KEPT

Contracts: 5 kept, 0 broken.
```

Con tu `maquetador/.env` (el de §3.1, que enciende la *reflection*) también: los tests que crean `Ajustes` lo hacen con `_env_file=None`, así que no dependen de lo que tengas en desarrollo. Y `uv run ruff check .`, `uv run ruff format --check .` y `uv run lint-imports` (5 contratos), limpios. El aviso `HarfBuzz-Subset will be required by future versions of WeasyPrint` sale si al sistema le falta `libharfbuzz-subset0`; el Dev Container y las dos imágenes la instalan.

## 9. La imagen y la red interna

En desarrollo, lo normal es el maquetador **como proceso** dentro de `dev` (§7.6): se depura con VS Code y se reinicia en un segundo. El contenedor sirve para ver **la imagen de verdad** (con su usuario, su sistema de archivos de solo lectura y su límite de memoria) y **la red**.

### 9.1 El `Dockerfile`

Como el de estadísticas (85): `uv`, dos etapas y un usuario sin privilegios. Lo propio: Pango, HarfBuzz y las fuentes de WeasyPrint, que en esta Parte solo necesita este servicio (y Django mientras exista el *adapter* local).

```dockerfile
# syntax=docker/dockerfile:1
# maquetador/Dockerfile — el servidor gRPC del maquetador (módulo 118). Como el de estadísticas (85): uv, dos etapas,
# usuario sin privilegios. Lo propio: Pango, HarfBuzz y las fuentes de WeasyPrint, que solo necesita este servicio.
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

FROM python:3.13-slim AS runtime
# Los mismos paquetes de WeasyPrint que la imagen de Django (backend/Dockerfile, módulo 78)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app
# XDG_CACHE_HOME: la caché de fontconfig (WeasyPrint) donde el usuario app puede escribir
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/.cache \
    MAQUETADOR_DIRECCION=0.0.0.0:50051
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app . /app
USER app
EXPOSE 50051
# grpc.health.v1 del propio contenedor (maquetador/salud.py): SERVING o no
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD ["python", "-m", "maquetador.salud"]
CMD ["python", "-m", "maquetador.grpc"]
```

```text
# maquetador/.dockerignore
.venv
**/__pycache__/
**/*.pyc
.env
.pytest_cache/
.ruff_cache/
```

- **`XDG_CACHE_HOME=/tmp/.cache`**: fontconfig (las fuentes de WeasyPrint) escribe una caché, y con el sistema de archivos de solo lectura solo `/tmp` (en memoria) es escribible.
- **`MAQUETADOR_DIRECCION=0.0.0.0:50051`**: dentro de un contenedor hay que escuchar en todas las interfaces; quién llega lo decide la red (§9.2), no la dirección.
- **`HEALTHCHECK`** con `python -m maquetador.salud`: Docker marca el contenedor `healthy` cuando el servicio responde `SERVING`.

### 9.2 `compose.servicios.yaml`

Los servicios propios como **contenedores**, en el mismo proyecto de Compose que `compose.yaml` y el Dev Container (`gastos-dev`):

```yaml
# compose.servicios.yaml — los servicios propios como CONTENEDORES, en DESARROLLO (módulo 118)
#   docker compose -f compose.yaml -f compose.servicios.yaml up -d --build maquetador
#
# El mismo proyecto (gastos-dev) que compose.yaml y el Dev Container. Mientras depuras el maquetador, lo normal es el
# proceso dentro de `dev` (localhost:50051, el valor por defecto); este archivo es para ver la imagen de verdad y la red.
#
# La red `servicios` es interna (internal: true): sus contenedores se ven entre ellos, pero no salen a internet ni se
# llega a ellos desde fuera. En ella solo están el maquetador y `dev` (.devcontainer/compose.yaml): Django lo encuentra
# en maquetador:50051 (INFORMES_MAQUETADOR=grpc MAQUETADOR_GRPC_DESTINO=maquetador:50051), y el resto de contenedores
# (db, redis…) ni lo ven. SIN `ports`: el 50051 no se publica en tu Mac.
#
# Y además, quién llama: cada llamada lleva `authorization: Bearer <MAQUETADOR_SECRETO>` (el de desarrollo, el mismo que
# backend/.env.example). Es un secreto compartido y, sin TLS, va en claro por la red interna: el JWT de servicio llega
# en el 119 y mTLS en el 120. Hasta entonces el maquetador no está en compose.prod.yaml, y prod.py no deja usarlo.
# grpcurl, desde otro contenedor de la misma red (reflection, solo aquí, y también pide el secreto):
#   docker run --rm --network gastos-dev_servicios fullstorydev/grpcurl -plaintext \
#     -H 'authorization: Bearer desarrollo-no-es-un-secreto' maquetador:50051 list
services:
  maquetador:
    build: ./maquetador
    image: gastos-maquetador:dev
    environment:
      MAQUETADOR_ENTORNO: desarrollo # con otro valor, el secreto de desarrollo no arranca
      MAQUETADOR_SECRETO: desarrollo-no-es-un-secreto
      MAQUETADOR_REFLECTION: "true" # solo en desarrollo: enseña el contrato
    networks: [servicios] # solo la interna: ni internet ni los demás contenedores
    expose: ["50051"] # documenta el puerto; no lo publica
    # Lo mínimo para hacer PDF: sin escribir en su sistema de archivos (salvo /tmp, en memoria: la caché de
    # fontconfig), sin capabilities de Linux y con un tope de memoria. El servidor y sus dos procesos de WeasyPrint:
    # unos 180 MiB tras un PDF, 270 con los dos maquetando a la vez y 330 con un mes de 500 movimientos (medido como
    # docker stats: la memoria del cgroup sin la caché inactiva)
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 512m

networks:
  servicios:
    internal: true # la misma red que declara .devcontainer/compose.yaml para `dev`
```

- **`networks: [servicios]`** y la red con **`internal: true`**: sus contenedores se ven entre ellos, pero no salen a internet ni tienen puertos en el Mac. El maquetador **solo** está en esa red: `db`, `redis`, `rabbitmq`… (en la red `default`) ni lo encuentran.
- **`expose`, no `ports`**: documenta el puerto, no lo publica.
- **Lo mínimo para hacer PDF**: `read_only` (salvo `/tmp`, un `tmpfs`), sin *capabilities* de Linux (`cap_drop: [ALL]`), sin escalar privilegios (`no-new-privileges`) y un tope de memoria, 512 MB. Medido como `docker stats` (la memoria del *cgroup* sin la caché inactiva): unos 180 MiB tras un PDF, unos 270 con los dos procesos del *pool* maquetando a la vez y unos 330 con un mes de 500 movimientos (§15).
- **El secreto de desarrollo y la *reflection***, aquí y nunca en una imagen.

### 9.3 `dev`, en las dos redes

Para que Django (que corre en `dev`) llegue al contenedor, `dev` entra también en la red `servicios`. Y el `.venv` del maquetador va en su propio volumen, como los de los otros dos proyectos de Python:

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
index fdd7a7f..fe6696d 100644
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -23,16 +23,24 @@ services:
       - .:/workspace:cached # la raíz del repo (el directorio del proyecto de compose)
       - venv-backend:/workspace/backend/.venv # encima del .venv de tu Mac: cada uno el suyo
       - venv-estadisticas:/workspace/estadisticas/.venv
+      - venv-maquetador:/workspace/maquetador/.venv # módulo 118
       - node_modules:/workspace/frontend/node_modules
       - uvcache:/home/dev/.cache/uv
       - ${HOME}/cursos/labs:/home/dev/cursos/labs # los labs de los módulos: ~/cursos/labs, dentro y fuera
       - claude:/home/dev/.claude # la sesión de Claude Code dentro del contenedor (no se pierde al reconstruirlo)
     depends_on:
       db: { condition: service_healthy }
+    # default: db, redis… (compose.yaml). servicios (módulo 118): la red interna del maquetador (compose.servicios.yaml)
+    networks: [default, servicios]
+
+networks:
+  servicios:
+    internal: true # sin salida a internet; dev sale por default
 
 volumes:
   venv-backend:
   venv-estadisticas:
+  venv-maquetador:
   node_modules:
   uvcache:
   claude:
```

```diff
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
index 2539f17..27a6cc2 100644
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -7,10 +7,10 @@
   "workspaceFolder": "/workspace",
   "shutdownAction": "stopCompose",
   "remoteUser": "dev",
-  // la primera vez (y cada vez que reconstruyes): las dependencias de backend, estadisticas y frontend, las que ya
-  // existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los volúmenes nacen de root:
-  // primero, que sean de dev
-  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
+  // la primera vez (y cada vez que reconstruyes): las dependencias de backend, estadisticas, maquetador (módulo 118) y
+  // frontend, las que ya existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los
+  // volúmenes nacen de root: primero, que sean de dev
+  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
   "customizations": {
     "vscode": {
       "extensions": [
```

Tras cambiar `.devcontainer/`, en VS Code: **Dev Containers: Rebuild Container**. `dev` sigue saliendo a internet por `default`; la red `servicios` no le quita nada.

El diagrama de redes y puertos del §0 resume quién llega a quién. Lo comprobado con el contenedor de verdad está en el §14.

## 10. Django: el cliente gRPC

### 10.1 Dependencias, código generado y capas

`grpcio` (el cliente) y su instrumentación de OpenTelemetry; `grpcio-tools` en `dev`. Y en import-linter: `grpc` y `google` prohibidos en el núcleo, `(infrastructure.grpc)` entre los *adapters* de salida y protegido (solo lo usa el *composition root*). Ruff y la cobertura excluyen lo generado.

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
index dd81051..b0d70be 100644
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -26,6 +26,7 @@ dependencies = [
     "djangorestframework-simplejwt>=5.5.1",
     "drf-spectacular>=0.30.0",
     "fastembed>=0.9.1",
+    "grpcio>=1.85.4",  # módulo 118: el cliente del maquetador (el código generado, en informes/infrastructure/grpc)
     "gunicorn>=26.2.0",
     "httpx>=0.28.1",
     "markdown-it-py>=4.2.0",  # módulo 102: un parser CommonMark de verdad para sanear la respuesta
@@ -36,6 +37,7 @@ dependencies = [
     "opentelemetry-instrumentation-botocore>=0.66b1",
     "opentelemetry-instrumentation-celery>=0.66b1",
     "opentelemetry-instrumentation-django>=0.66b1",
+    "opentelemetry-instrumentation-grpc>=0.66b1",
     "opentelemetry-instrumentation-httpx>=0.66b1",
     "opentelemetry-instrumentation-logging>=0.66b1",
     "opentelemetry-instrumentation-psycopg>=0.66b1",
@@ -66,6 +68,7 @@ dependencies = [
 dev = [
     "factory-boy>=3.3.3",
     "fpdf2>=2.8",
+    "grpcio-tools>=1.85.4",  # módulo 118: protoc para Python (contratos/generar.sh)
     "import-linter>=2.15",
     "moto[sqs,ssm]>=5.2",
     "pytest>=9.1.1",
@@ -86,7 +89,7 @@ lambda = [
 
 [tool.ruff]
 line-length = 120
-extend-exclude = ["*/migrations/*"]
+extend-exclude = ["*/migrations/*", "*/infrastructure/grpc/generado"]  # generado: lo escribe protoc (118)
 
 [tool.ruff.lint]
 select = ["E", "F", "I", "B", "UP", "DJ"]
@@ -102,7 +105,7 @@ override-dependencies = ["django>=6.1,<6.2"]
 
 [tool.coverage.run]
 source = ["."]
-omit = ["*/migrations/*", "*/tests/*", "conftest.py", "manage.py", "config/asgi.py", "config/wsgi.py", "config/settings/*", "config/urls_e2e.py", ".venv/*"]
+omit = ["*/migrations/*", "*/infrastructure/grpc/generado/*", "*/tests/*", "conftest.py", "manage.py", "config/asgi.py", "config/wsgi.py", "config/settings/*", "config/urls_e2e.py", ".venv/*"]
 branch = true
 
 [tool.coverage.report]
@@ -121,7 +124,7 @@ id = "nucleo-sin-frameworks"
 name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos"
 type = "forbidden"
 source_modules = ["*.domain", "*.application"]
-forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc", "pyotp", "webauthn", "segno", "cryptography", "openai", "anthropic", "httpx2", "pdfplumber", "docx", "bs4"]
+forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "grpc", "google", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc", "pyotp", "webauthn", "segno", "cryptography", "openai", "anthropic", "httpx2", "pdfplumber", "docx", "bs4"]
 
 [[tool.importlinter.contracts]]
 id = "nucleo-compartido"
@@ -142,7 +145,7 @@ layers = [
     "(infrastructure.tasks) | (infrastructure.lambda_)", # adapters de entrada (Celery, django.tasks; la Lambda de SQS, módulo 86b)
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
-    "(infrastructure.messaging) | (infrastructure.remoto) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.notificaciones) | (infrastructure.externos) | (infrastructure.mcp) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
+    "(infrastructure.messaging) | (infrastructure.grpc) | (infrastructure.remoto) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.notificaciones) | (infrastructure.externos) | (infrastructure.mcp) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el cliente gRPC del maquetador (118), el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
     "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.estado) | (infrastructure.embeddings) | (infrastructure.ayuda) | (infrastructure.documentos) | (infrastructure.sql) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
@@ -384,6 +387,7 @@ protected_modules = [
     "informes.infrastructure.database.models",
     "informes.infrastructure.database.repositories.informe_command_repository_orm",
     "informes.infrastructure.finanzas",
+    "informes.infrastructure.grpc",
     "informes.infrastructure.messaging",
     "informes.infrastructure.pdf",
     "informes.infrastructure.tasks",
```

```bash
cd backend && uv sync && cd .. && sh contratos/generar.sh backend
```

Los paquetes nuevos de Django, con su `__init__.py` vacío: `informes/infrastructure/grpc/__init__.py` (el de `generado/` lo escribe `generar.sh`) e `informes/tests/infrastructure/grpc/__init__.py`.

### 10.2 Los ajustes

`INFORMES_MAQUETADOR` elige el *adapter* (el *strangler fig*); el destino, el secreto y los dos *deadlines*; y un *throttle* para la vista previa:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
index 6226331..3c58cb1 100644
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -269,6 +269,7 @@ REST_FRAMEWORK = {
         "errores_cliente": "30/min",  # los informes de Angular (módulo 51)
         "subidas": "60/hour",
         "informes": "10/hour",  # generar un informe bajo demanda (módulo 78)
+        "vista_previa": "30/hour",  # módulo 118: un PDF al momento (1-2 s de CPU cada uno)
         "social": "20/min",  # módulo 91: empezar un inicio de sesión con un proveedor
         "mfa": "10/min",  # módulo 92: el segundo factor y el step-up (además del bloqueo por cuenta)
         "passkey": "20/min",  # módulo 92: entrar con una passkey (cada reto se guarda en Redis)
@@ -600,6 +601,18 @@ IMPORTACION_TAMANO_MAXIMO = 5 * 1024 * 1024  # 5 MB
 IMPORTACION_TAMANO_LOTE = 500  # filas por tarea del chord
 IMPORTACION_DIAS_CONCILIACION = 3  # un gasto manual o de ticket y la fila del banco pueden diferir unos días
 
+# ── Informes: quién hace el PDF (módulo 118) ──
+# local: WeasyPrint en este proceso (módulo 78). grpc: el servicio maquetador (contratos/gastos/maquetador/v1). Es el
+# strangler fig: el mismo port (IMaquetador) con dos adapters, y se cambia de uno a otro sin tocar los use cases.
+INFORMES_MAQUETADOR = env("INFORMES_MAQUETADOR", default="local")
+MAQUETADOR_GRPC_DESTINO = env("MAQUETADOR_GRPC_DESTINO", default="localhost:50051")
+# El secreto que pide el maquetador (Bearer, en la metadata). Sin valor por defecto: el de desarrollo está en
+# .env.example; con grpc y sin secreto, el container no monta el adapter
+MAQUETADOR_SECRETO = env("MAQUETADOR_SECRETO", default="")
+# Deadlines: la vista previa tiene una persona esperando (8 s en total; unos 2 para reunir los datos); el worker, no
+MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA = env.float("MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA", default=6.0)
+MAQUETADOR_GRPC_TIMEOUT = env.float("MAQUETADOR_GRPC_TIMEOUT", default=60.0)
+
 # ── Eventos: outbox → Kafka (módulo 85) ──
 KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="localhost:9092")
 # ¿Fallar si un evento se guarda fuera de transaction.atomic()? En dev y tests sí (dev.py, test.py);
```

**`MAQUETADOR_SECRETO` sin valor por defecto**: con `grpc` y sin secreto, el *container* no monta el *adapter* (`ImproperlyConfigured`, §10.7). En producción, el PDF lo hace Django: el maquetador entra en producción con la identidad y el cifrado de los módulos 119 y 120.

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
index 1954c1d..9104324 100644
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -1,5 +1,7 @@
 """Producción (módulo 83): lo del módulo 67, con lo propio de este proyecto."""
 
+from django.core.exceptions import ImproperlyConfigured
+
 from .base import *  # noqa: F403
 
 DEBUG = False
@@ -115,6 +117,14 @@ MAILERS = {
 # ── IA (módulo 74): sin clave no hay tickets; que falle al arrancar, no con el primer ticket ──
 IA_API_KEY = env("IA_API_KEY")
 
+# ── Informes (módulo 118): en producción, el PDF lo hace Django ──
+# El maquetador por gRPC solo se autentica con un secreto compartido que, sin TLS, viaja en claro: en este módulo existe
+# solo en desarrollo. Entra en producción con el JWT de servicio (119) y mTLS (120)
+if INFORMES_MAQUETADOR != "local":
+    raise ImproperlyConfigured("INFORMES_MAQUETADOR: en producción, local (el maquetador aún no tiene mTLS ni JWT)")
+if MAQUETADOR_SECRETO == "desarrollo-no-es-un-secreto":  # el de .env.example: está en el repositorio
+    raise ImproperlyConfigured("MAQUETADOR_SECRETO: el de desarrollo, en producción")
+
 # ── Logs en JSON (módulo 30) ──
 LOGGING["handlers"]["consola"]["formatter"] = "json"
 
```

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
index 4ec4d13..8ee2d74 100644
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -37,7 +37,12 @@ ASISTENTE_DETECTOR_INYECCION = ""
 ASISTENTE_MCP_URL = "http://testserver/api/mcp"
 # Módulo 101: el rol del text-to-SQL (la contraseña la pone un fixture de sesión con ALTER ROLE)
 ASISTENTE_SQL_PASSWORD = "gastos-asistente-sql-test"
+# Módulo 118: el PDF, en el proceso, aunque tu .env diga INFORMES_MAQUETADOR=grpc (base.py lo lee): los tests no
+# dependen de tu .env. Los del maquetador lo cambian con el fixture settings
+INFORMES_MAQUETADOR = "local"
 
+# Módulo 118: el secreto que el adapter manda al maquetador (los tests con un servidor de verdad lo comprueban)
+MAQUETADOR_SECRETO = "secreto-de-los-tests-de-32-caracteres"
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
 SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
```

En `test.py`, el secreto de los tests y `INFORMES_MAQUETADOR = "local"`: `base.py` lee tu `backend/.env`, y así los tests no dependen de lo que pongas en él (los del maquetador lo cambian con el *fixture* `settings`).

El de desarrollo, en `.env.example` (el mismo que el del maquetador):

```diff
diff --git a/backend/.env.example b/backend/.env.example
index 64c7360..d335ff9 100644
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -14,3 +14,9 @@ IA_API_KEY=
 # GOOGLE_EMISOR=http://localhost:8089/google
 # Parte 7 (el asistente): tu clave de Groq (console.groq.com/keys). Sin ella, el asistente no arranca; los tests no la necesitan
 GROQ_API_KEY=
+# Módulo 118: el PDF por gRPC, con el maquetador arrancado (en `dev`: cd maquetador && uv run python -m maquetador.grpc;
+# como contenedor, compose.servicios.yaml y MAQUETADOR_GRPC_DESTINO=maquetador:50051). Sin esto, local (WeasyPrint aquí)
+# INFORMES_MAQUETADOR=grpc
+# MAQUETADOR_GRPC_DESTINO=localhost:50051
+# El mismo que maquetador/.env.example (solo para desarrollo: prod.py no lo acepta)
+MAQUETADOR_SECRETO=desarrollo-no-es-un-secreto
```

El *diff* es del ejemplo: añade también la línea del secreto a tu `backend/.env`, que existe desde hace muchos módulos. Sin ella, con `INFORMES_MAQUETADOR=grpc` la primera vista previa acaba en `ImproperlyConfigured`.

```bash
# backend/.env (añádela)
MAQUETADOR_SECRETO=desarrollo-no-es-un-secreto
```

### 10.3 Una excepción del dominio para "ahora no se puede"

```python
# informes/domain/exceptions/maquetador_no_disponible_exception.py (módulo 118)
from core.domain.exceptions.dominio_exception import DominioException


class MaquetadorNoDisponibleException(DominioException):
    """El PDF no se puede hacer AHORA: el maquetador no está, está saturado, no ha llegado a tiempo o su circuito está
    abierto. Es transitorio: la tarea de Celery lo reintenta, y la vista previa responde 503 con Retry-After.

    `motivo` es para los logs (el destino, el código de gRPC): a quien llama a la API solo le llega el mensaje."""

    codigo = "maquetador_no_disponible"
    status = 503
    mensaje = (
        "La vista previa no se puede generar ahora. Pide el informe (POST …/informes/): se genera en segundo plano "
        "y te avisamos cuando esté."
    )
    cabeceras = {"Retry-After": "30"}  # lo que tarda el circuito en dejar probar otra vez (enfriamiento)

    def __init__(self, motivo: str = ""):
        super().__init__()
        self.motivo = motivo
```

Es un `DominioException` con `status = 503` y sus `cabeceras` (las que el *exception handler* sabe poner desde el módulo 92): la vista previa no necesita ningún `try/except`. El `motivo` (destino y código de gRPC) es para los *logs*; a quien llama a la API solo le llega el mensaje, que le remite al camino del 202.

### 10.4 De `DatosDelInforme` al mensaje: `mensajes.py`

El *mapper* del *adapter* de salida: el resto de Django nunca ve un mensaje de Protobuf.

```python
# informes/infrastructure/grpc/mensajes.py — de DatosDelInforme al mensaje del contrato (módulo 118)
#
# El mapper del adapter de salida: el resto de Django no ve nunca un mensaje de Protobuf.
from datetime import date
from decimal import Decimal

from informes.domain.read_models.datos_del_informe import DatosDelInforme
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb


def a_peticion(datos: DatosDelInforme, idioma: str | None) -> pb.MaquetarInformeRequest:
    r = datos.resumen
    resumen = pb.ResumenDelInforme(
        mes=_fecha(r.mes),
        gastos=_decimal(r.gastos),
        ingresos=_decimal(r.ingresos),
        balance=_decimal(r.balance),
        variacion=None if r.variacion is None else _decimal(r.variacion),  # sin el campo: «no hubo gastos antes»
        por_categoria=[
            pb.CategoriaDelInforme(
                nombre=c.nombre, color=c.color, total=_decimal(c.total), porcentaje=_decimal(c.porcentaje)
            )
            for c in r.por_categoria
        ],
        presupuestos=[
            pb.PresupuestoDelInforme(
                categoria=p.categoria, importe=_decimal(p.importe), gastado=_decimal(p.gastado), porcentaje=p.porcentaje
            )
            for p in r.presupuestos
        ],
    )
    movimientos = [
        pb.MovimientoDelInforme(
            fecha=_fecha(m.fecha),
            concepto=m.concepto,
            cuenta=m.cuenta,
            importe=_decimal(m.importe),
            categoria=m.categoria,  # optional: con None, el campo no va (y el maquetador lee None, no "")
        )
        for m in datos.movimientos
    ]
    return pb.MaquetarInformeRequest(
        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos), idioma=idioma or ""
    )


def _decimal(valor: Decimal) -> pb.Decimal:
    return pb.Decimal(valor=format(valor, "f"))  # "f": siempre "1000.00", nunca "1E+3"


def _fecha(dia: date) -> pb.Fecha:
    return pb.Fecha(anio=dia.year, mes=dia.month, dia=dia.day)
```

- **`format(valor, "f")`**: un `Decimal("2E+3")` viaja como `"2000"`, nunca como `"2E+3"` (que el otro lado podría no leer igual).
- **`variacion=None`** y **`categoria=None`**: el campo no va, y el maquetador lee `None`, no un 0 ni un `""`.

### 10.5 Quién llama: el *client interceptor*

```python
# informes/infrastructure/grpc/autorizacion.py — quién llama al maquetador: Django (módulo 118)
#
# Un client interceptor que añade `authorization: <cabecera()>` a la metadata de cada llamada. `cabecera` es una función
# y no un valor: hoy devuelve "Bearer <MAQUETADOR_SECRETO>"; en el módulo 119, un JWT de servicio que se renueva solo.
#
# 🔎 No es grpc.metadata_call_credentials, que sería lo idiomático: gRPC solo manda call credentials por un canal
# seguro, y por uno sin TLS la llamada falla con UNAUTHENTICATED «Established channel does not have a sufficient
# security level to transfer call credential» (comprobado con grpcio 1.85.4; con local_channel_credentials funciona,
# pero solo hacia 127.0.0.1, no de un contenedor a otro). Con el TLS del módulo 120, call credentials.
from collections import namedtuple
from collections.abc import Callable

import grpc


class _Detalles(
    namedtuple("_Detalles", ("method", "timeout", "metadata", "credentials", "wait_for_ready", "compression")),
    grpc.ClientCallDetails,
):
    """Los detalles de la llamada, con la metadata cambiada (grpc.ClientCallDetails no se puede copiar con otra)."""


class Autorizacion(grpc.UnaryStreamClientInterceptor):
    def __init__(self, cabecera: Callable[[], str]):
        self.cabecera = cabecera

    def intercept_unary_stream(self, continuation, detalles, peticion):
        metadata = [*(detalles.metadata or ()), ("authorization", self.cabecera())]
        return continuation(
            _Detalles(
                detalles.method,
                detalles.timeout,
                metadata,
                detalles.credentials,
                detalles.wait_for_ready,
                detalles.compression,
            ),
            peticion,
        )
```

- **`cabecera` es una función, no un valor**: hoy devuelve `Bearer <secreto>`; en el 119, un JWT de servicio que se renueva solo. El interceptor no cambia.
- **`_Detalles`**: `grpc.ClientCallDetails` no se puede copiar con otra *metadata*, así que se construye uno nuevo con los mismos campos.
- **Va también en los reintentos**: la *retry policy* repite la llamada ya con su *metadata* (hay un test, §12).

### 10.6 `MaquetadorGrpc`

Otro *adapter* del **mismo** *port* que `MaquetadorWeasyPrint`:

```python
# informes/infrastructure/grpc/maquetador_grpc.py — IMaquetador por gRPC: el servicio maquetador (módulo 118)
#
# Otro adapter del MISMO port que MaquetadorWeasyPrint: el use case no cambia (strangler fig: INFORMES_MAQUETADOR elige
# uno u otro). Lo que añade una llamada por la red, y que el local no necesitaba:
# - un deadline en cada llamada (viaja al servidor, que no empieza si no le llega);
# - reintentos de lo que casi siempre no llegó a empezar (UNAVAILABLE), en la configuración del canal (retryPolicy);
# - un circuit breaker por destino (el de core, en Redis: lo comparten web y workers), que deja de llamar a un
#   maquetador caído en vez de esperar su deadline en cada petición;
# - y los fallos traducidos a MaquetadorNoDisponibleException, que el resto de Django entiende.
#
# Quién llama: `authorization: Bearer <MAQUETADOR_SECRETO>` en cada llamada (autorizacion.py). Un secreto compartido y,
# sin TLS, en claro por la red interna: en este módulo el maquetador solo existe en desarrollo (prod.py no deja usarlo).
# En el 119 la cabecera lleva un JWT de servicio, y en el 120 el canal va con mTLS.
import json
import logging
import os
import threading

import grpc

from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
from informes.application.ports.i_maquetador import IMaquetador
from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.domain.read_models.datos_del_informe import DatosDelInforme
from informes.infrastructure.grpc.autorizacion import Autorizacion
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from informes.infrastructure.grpc.mensajes import a_peticion

logger = logging.getLogger(__name__)
SERVICIO = pb.DESCRIPTOR.services_by_name["MaquetadorService"].full_name  # gastos.maquetador.v1.MaquetadorService

# La service config del canal (gRFC A6). Solo se reintenta UNAVAILABLE: casi siempre, la llamada no llegó a empezar (no
# hay servidor, o estaba parando). gRPC no lo garantiza (también llega si la conexión se corta a mitad), pero maquetar
# es idempotente: repetirlo no duplica nada (en una operación que escribe, UNAVAILABLE no bastaría). DEADLINE_EXCEEDED
# no: el tiempo ya se ha gastado. RESOURCE_EXHAUSTED tampoco: el servidor dice que está lleno, e insistir es justo lo
# que no hay que hacer. Una llamada se da por «comprometida» en cuanto llegan las cabeceras o el primer trozo de la
# respuesta: a partir de ahí ya no se repite. Y los reintentos caben dentro del deadline: no lo alargan.
CONFIGURACION = {
    "methodConfig": [
        {
            "name": [{"service": SERVICIO}],
            "retryPolicy": {
                "maxAttempts": 3,
                "initialBackoff": "0.1s",
                "maxBackoff": "1s",
                "backoffMultiplier": 2,  # unos 0,1 s y 0,2 s (gRPC varía cada espera un ±20 %: jitter)
                "retryableStatusCodes": ["UNAVAILABLE"],
            },
        }
    ]
}
TRANSITORIOS = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.RESOURCE_EXHAUSTED}


class Canales:
    """Un canal por destino y POR PROCESO, creado al primer uso.

    gRPC no admite fork (doc/fork_support.md): un canal abierto en un proceso no vale en sus hijos, y Celery prefork y
    gunicorn crean los suyos con fork. Por eso nada de canales al importar: cada worker crea el suyo después del fork,
    y si el proceso cambia (os.getpid()), los heredados se olvidan sin tocarlos (ni close(): son del padre)."""

    def __init__(self):
        self._pid, self._canales, self._lock = None, {}, threading.Lock()

    def stub(self, destino: str, cabecera) -> pb_grpc.MaquetadorServiceStub:
        """El stub sobre el canal de este proceso, con `cabecera` en cada llamada. Lo caro (el canal: la conexión
        HTTP/2) se guarda por destino; envolverlo con el interceptor de la cabecera no cuesta nada, y así cada adapter
        manda la suya (también en los reintentos de la retryPolicy, que repite la llamada ya con su metadata)."""
        with self._lock:
            if self._pid != os.getpid():
                self._pid, self._canales = os.getpid(), {}
            if destino not in self._canales:
                self._canales[destino] = grpc.insecure_channel(
                    destino,
                    options=[("grpc.service_config", json.dumps(CONFIGURACION)), ("grpc.enable_retries", 1)],
                )
            canal = self._canales[destino]
        return pb_grpc.MaquetadorServiceStub(grpc.intercept_channel(canal, Autorizacion(cabecera)))


canales = Canales()  # el objeto sí al importar: vacío, no abre nada


class MaquetadorGrpc(IMaquetador):
    def __init__(self, destino: str, *, timeout: float, circuito: CircuitBreaker, secreto: str):
        self.destino, self.timeout, self.circuito = destino, timeout, circuito
        self._secreto = secreto  # nunca en un log ni en una excepción

    def _cabecera(self) -> str:
        return f"Bearer {self._secreto}"

    def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes:
        peticion = a_peticion(datos, idioma)
        try:
            return self.circuito.llamar(self._maquetar, peticion)
        except CircuitoAbiertoException as e:  # falló hace poco: ni se intenta (ni se espera su deadline)
            raise MaquetadorNoDisponibleException(f"{self.destino}: circuito abierto") from e

    def _maquetar(self, peticion: pb.MaquetarInformeRequest) -> bytes:
        try:
            # timeout: el deadline de la llamada entera, reintentos incluidos. Los trozos se juntan según llegan
            trozos = canales.stub(self.destino, self._cabecera).MaquetarInforme(peticion, timeout=self.timeout)
            return b"".join(t.trozo for t in trozos)
        except grpc.RpcError as e:
            if e.code() not in TRANSITORIOS:
                # INVALID_ARGUMENT, UNAUTHENTICATED (el secreto de los dos lados no coincide), INTERNAL…: un error de
                # configuración o de código, no de disponibilidad. Ni se reintenta ni abre el circuito: un 500
                raise
            logger.warning("Maquetador %s: %s (%s)", self.destino, e.code().name, e.details())
            raise MaquetadorNoDisponibleException(f"{self.destino}: {e.code().name}") from e
```

- **`CONFIGURACION`** es la ***service config*** del canal (el formato del gRFC A6): la *retry policy* por servicio. gRPC da una llamada por **comprometida** en cuanto llegan las cabeceras o el primer trozo de la respuesta, y a partir de ahí ya no la repite: un *stream* a medias nunca se duplica.
- **`Canales`**: un canal por destino y por proceso, creado al primer uso, con un *lock* para que dos hilos no creen dos. Lo caro (el canal: la conexión HTTP/2) se guarda; envolverlo con el interceptor de cada *adapter* no cuesta nada.
- **`timeout=self.timeout`** en la llamada: es el *deadline*, que cubre los reintentos.
- **`TRANSITORIOS`** se traducen a `MaquetadorNoDisponibleException` (y cuentan para el *circuit breaker*); cualquier otro código se propaga como `grpc.RpcError`: un error de datos o de configuración, que es un 500 y no debe abrir el circuito.
- **El circuito abierto** también es `MaquetadorNoDisponibleException`: ni se llama ni se espera.

### 10.7 El *composition root*

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index de83ae4..7369f7f 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,4 +1,8 @@
-# informes/infrastructure/container.py — composition root de los informes (módulo 88)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88 y 118)
+from django.conf import settings
+from django.core.exceptions import ImproperlyConfigured
+
+from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
 from informes.application.generar_informe_use_case.generar_informe_use_case import GenerarInformeUseCase
@@ -15,13 +19,39 @@ from informes.application.obtener_informe_use_case.i_obtener_informe_use_case im
 from informes.application.obtener_informe_use_case.obtener_informe_use_case import ObtenerInformeUseCase
 from informes.application.pedir_informe_use_case.i_pedir_informe_use_case import IPedirInformeUseCase
 from informes.application.pedir_informe_use_case.pedir_informe_use_case import PedirInformeUseCase
+from informes.application.ports.i_maquetador import IMaquetador
+from informes.application.ver_vista_previa_use_case.i_ver_vista_previa_use_case import IVerVistaPreviaUseCase
+from informes.application.ver_vista_previa_use_case.ver_vista_previa_use_case import VerVistaPreviaUseCase
+from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
 from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
+from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
 from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
 
 
+# ── Quién hace el PDF (módulo 118): INFORMES_MAQUETADOR ──
+def maquetador(*, timeout: float | None = None) -> IMaquetador:
+    """local (WeasyPrint aquí) o grpc (el servicio maquetador). `timeout`: el deadline de la llamada por gRPC."""
+    if settings.INFORMES_MAQUETADOR == "local":
+        return MaquetadorWeasyPrint()
+    if settings.INFORMES_MAQUETADOR == "grpc":
+        destino = settings.MAQUETADOR_GRPC_DESTINO
+        if not settings.MAQUETADOR_SECRETO:
+            raise ImproperlyConfigured("INFORMES_MAQUETADOR=grpc necesita MAQUETADOR_SECRETO (el del maquetador)")
+        return MaquetadorGrpc(
+            destino,
+            timeout=timeout or settings.MAQUETADOR_GRPC_TIMEOUT,
+            # Uno por destino: un maquetador caído no abre el circuito de otro. 5 fallos seguidos → 30 s sin llamarlo
+            circuito=CircuitBreaker(
+                f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
+            ),
+            secreto=settings.MAQUETADOR_SECRETO,
+        )
+    raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local o grpc")
+
+
 def pedir_informe() -> IPedirInformeUseCase:
     return PedirInformeUseCase(eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(), reloj=RelojDjango())
 
@@ -30,13 +60,21 @@ def generar_informe() -> IGenerarInformeUseCase:
     return GenerarInformeUseCase(
         informes=InformeCommandRepositoryORM(),
         datos=DatosDelInformeEnFinanzas(),
-        maquetador=MaquetadorWeasyPrint(),
+        maquetador=maquetador(),
         eventos=PublicadorEventosDjango(),
         uow=UnidadDeTrabajoDjango(),
         reloj=RelojDjango(),
     )
 
 
+def ver_vista_previa() -> IVerVistaPreviaUseCase:
+    return VerVistaPreviaUseCase(
+        datos=DatosDelInformeEnFinanzas(),
+        maquetador=maquetador(timeout=settings.MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA),
+        reloj=RelojDjango(),
+    )
+
+
 # ── Lectura ──
 def listar_informes() -> IListarInformesUseCase:
     return ListarInformesUseCase(informes=InformeQueryServiceORM())
```

- **Un `CircuitBreaker` por destino** (`maquetador:<destino>`): un maquetador caído no abre el circuito de otro. El estado vive en Redis, así que lo comparten la web y los *workers*. Solo cuenta `MaquetadorNoDisponibleException` (el parámetro `cuentan` del 74).
- **`generar_informe()`** usa el *deadline* largo (60 s: sin persona esperando) y **`ver_vista_previa()`**, el corto (6 s).
- **Un valor que no es `local` ni `grpc`** no arranca: mejor un error al montar que un PDF que nunca sale.

### 10.8 La tarea reintenta lo transitorio

Sin persona esperando, un minuto después vale igual:

```diff
diff --git a/backend/informes/infrastructure/tasks/generar_informe_task.py b/backend/informes/infrastructure/tasks/generar_informe_task.py
index 7eb72f0..33af384 100644
--- a/backend/informes/infrastructure/tasks/generar_informe_task.py
+++ b/backend/informes/infrastructure/tasks/generar_informe_task.py
@@ -1,15 +1,24 @@
-# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78 y 88)
+# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78, 88 y 118)
 from datetime import date
 
 from celery import shared_task
 
 from core.domain.vo.mes import Mes
 from informes.application.generar_informe_use_case.dtos.generar_informe_input_dto import GenerarInformeInputDTO
+from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure import container
 from informes.infrastructure.messaging.publicador_eventos_django import GENERAR
 
 
-@shared_task(name=GENERAR, acks_late=True, autoretry_for=(OSError,), retry_backoff=60, max_retries=3)
+# Reintenta lo transitorio: el almacenamiento (OSError) y, con INFORMES_MAQUETADOR=grpc, un maquetador que ahora no
+# puede (módulo 118): sin persona esperando, un minuto después vale igual
+@shared_task(
+    name=GENERAR,
+    acks_late=True,
+    autoretry_for=(OSError, MaquetadorNoDisponibleException),
+    retry_backoff=60,
+    max_retries=3,
+)
 def generar_informe(hogar_id: int, mes: str, usuario_id: int | None = None, enviar: bool = True) -> int:
     entrada = GenerarInformeInputDTO(hogar_id, Mes.de(date.fromisoformat(mes)), usuario_id=usuario_id, enviar=enviar)
     informe = container.generar_informe().ejecutar(entrada)
```

### 10.9 Las trazas

```diff
diff --git a/backend/core/infrastructure/telemetry/telemetria.py b/backend/core/infrastructure/telemetry/telemetria.py
index e08f9c8..9434e78 100644
--- a/backend/core/infrastructure/telemetry/telemetria.py
+++ b/backend/core/infrastructure/telemetry/telemetria.py
@@ -151,6 +151,7 @@ def _instrumentar() -> None:
     from opentelemetry.instrumentation.botocore import BotocoreInstrumentor
     from opentelemetry.instrumentation.celery import CeleryInstrumentor
     from opentelemetry.instrumentation.django import DjangoInstrumentor
+    from opentelemetry.instrumentation.grpc import GrpcInstrumentorClient
     from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
     from opentelemetry.instrumentation.propagators import TraceResponsePropagator, set_global_response_propagator
     from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor
@@ -166,6 +167,7 @@ def _instrumentar() -> None:
     RedisInstrumentor().instrument()  # caché, channel layer y resultados de Celery
     HTTPXClientInstrumentor().instrument()  # las llamadas a la IA
     BotocoreInstrumentor().instrument()  # S3/R2: subir y leer las fotos de los tickets
+    GrpcInstrumentorClient().instrument()  # módulo 118: las llamadas al maquetador (traceparent en la metadata)
 
 
 # ── Privacidad ──
```

`GrpcInstrumentorClient` pone el `traceparent` en la *metadata* de cada llamada; el interceptor del maquetador (§7.4) lo lee.

## 11. La vista previa

`GET /api/v1/hogares/{id}/informes/2026-10/vista-previa/`: el PDF del mes **al momento**, para verlo en el navegador. No se guarda ni se envía. Es otro *use case* con el **mismo** *port*:

```python
# informes/application/ver_vista_previa_use_case/dtos/ver_vista_previa_input_dto.py (módulo 118)
from dataclasses import dataclass

from core.domain.vo.actor import Actor
from core.domain.vo.mes import Mes


@dataclass(frozen=True)
class VerVistaPreviaInputDTO:
    hogar_id: int
    actor: Actor
    mes: Mes
    idioma: str | None = None  # None: el del proyecto (LANGUAGE_CODE)
```

```python
# informes/application/ver_vista_previa_use_case/i_ver_vista_previa_use_case.py (módulo 118)
from abc import ABC, abstractmethod

from informes.application.ver_vista_previa_use_case.dtos.ver_vista_previa_input_dto import VerVistaPreviaInputDTO


class IVerVistaPreviaUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: VerVistaPreviaInputDTO) -> bytes: ...
```

```python
# informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py (módulo 118)
from core.application.ports.i_reloj import IReloj
from core.domain.enums.rol import Rol
from informes.application.ports.i_datos_del_informe import IDatosDelInforme
from informes.application.ports.i_maquetador import IMaquetador
from informes.application.ver_vista_previa_use_case.dtos.ver_vista_previa_input_dto import VerVistaPreviaInputDTO
from informes.application.ver_vista_previa_use_case.i_ver_vista_previa_use_case import IVerVistaPreviaUseCase
from informes.domain.services.meses import comprobar_mes


class VerVistaPreviaUseCase(IVerVistaPreviaUseCase):
    """El PDF del mes AL MOMENTO, con una persona esperando (GET …/informes/2026-10/vista-previa/): no se guarda ni se
    envía. Lo que ve es lo que ya puede ver en el dashboard, así que basta con leer el hogar.

    Síncrono de punta a punta: si el maquetador no puede ahora, MaquetadorNoDisponibleException (un 503). El camino
    asíncrono (PedirInformeUseCase: un 202 y la notificación) sigue disponible para eso."""

    rol_minimo = Rol.LECTOR

    def __init__(self, *, datos: IDatosDelInforme, maquetador: IMaquetador, reloj: IReloj):
        self.datos, self.maquetador, self.reloj = datos, maquetador, reloj

    def ejecutar(self, entrada: VerVistaPreviaInputDTO) -> bytes:
        entrada.actor.exigir(self.rol_minimo)
        mes = comprobar_mes(entrada.mes, self.reloj.hoy())
        return self.maquetador.pdf(self.datos.del_mes(entrada.hogar_id, mes), entrada.idioma)
```

- **Rol `LECTOR`**: lo que ve es lo que ya puede ver en el *dashboard*.
- **`comprobar_mes`** (88c): un mes futuro no se puede previsualizar.

La acción en el *viewset*:

```diff
diff --git a/backend/informes/infrastructure/api/v1/views/informe_viewset.py b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
index 3317cc4..538dced 100644
--- a/backend/informes/infrastructure/api/v1/views/informe_viewset.py
+++ b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
@@ -1,4 +1,6 @@
-# informes/infrastructure/api/v1/views/informe_viewset.py — adapter de entrada HTTP (módulos 78 y 88)
+# informes/infrastructure/api/v1/views/informe_viewset.py — adapter de entrada HTTP (módulos 78, 88 y 118)
+import io
+
 from django.core.files.storage import default_storage
 from django.http import FileResponse, Http404
 from drf_spectacular.utils import OpenApiResponse, extend_schema
@@ -11,6 +13,7 @@ from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
 from informes.application.listar_informes_use_case.dtos.listar_informes_input_dto import ListarInformesInputDTO
 from informes.application.obtener_informe_use_case.dtos.obtener_informe_input_dto import ObtenerInformeInputDTO
 from informes.application.pedir_informe_use_case.dtos.pedir_informe_input_dto import PedirInformeInputDTO
+from informes.application.ver_vista_previa_use_case.dtos.ver_vista_previa_input_dto import VerVistaPreviaInputDTO
 from informes.infrastructure import container
 from informes.infrastructure.api.v1.presenters.informe_presenter import presentar
 from informes.infrastructure.api.v1.serializers.generar_informe_serializer import GenerarInformeSerializer
@@ -33,17 +36,22 @@ class InformeViewSet(DelHogarViewSet):
         return GenerarInformeSerializer if self.action == "create" else InformeSerializer
 
     def get_throttles(self):
-        # cada generación es un PDF de 1-2 s en el worker (y, con enviar, un email con adjunto a cada miembro)
-        self.throttle_scope = "informes" if self.action == "create" else None
+        # cada generación es un PDF de 1-2 s en el worker (y, con enviar, un email con adjunto a cada miembro); la
+        # vista previa, uno al momento
+        self.throttle_scope = {"create": "informes", "vista_previa": "vista_previa"}.get(self.action)
         return super().get_throttles()
 
-    def _leer(self):
-        """El informe del mes de la URL (AAAA-MM), o 404."""
+    def _mes(self) -> Mes:
+        """El mes de la URL (AAAA-MM), o 404."""
         anio, mes = map(int, self.kwargs["mes"].split("-"))
         try:
-            entrada = ObtenerInformeInputDTO(self.hogar.pk, self.actor, Mes(anio, mes))
+            return Mes(anio, mes)
         except ValueError as e:  # mes 13
             raise Http404 from e
+
+    def _leer(self):
+        """El informe del mes de la URL, o 404."""
+        entrada = ObtenerInformeInputDTO(self.hogar.pk, self.actor, self._mes())
         informe = container.obtener_informe().ejecutar(entrada)
         if informe is None:
             raise Http404
@@ -82,3 +90,24 @@ class InformeViewSet(DelHogarViewSet):
             filename=f"gastos-{self.hogar.nombre}-{informe.mes:%Y-%m}.pdf",
             content_type="application/pdf",
         )
+
+    @extend_schema(
+        responses={
+            (200, "application/pdf"): OpenApiResponse(description="El PDF del mes, al momento (no se guarda)"),
+            503: OpenApiResponse(description="El maquetador no puede ahora: Retry-After, o pedir el informe (202)"),
+        }
+    )
+    @action(detail=True, methods=["get"], url_path="vista-previa")
+    def vista_previa(self, request, *args, **kwargs):
+        """El PDF del mes al momento, para verlo en el navegador: no se guarda ni se envía. Si ahora no se puede
+        generar, 503 con Retry-After; pedir el informe (POST a la lista) sigue funcionando y avisa cuando está."""
+        # Módulo 118: síncrono de punta a punta (con INFORMES_MAQUETADOR=grpc, un deadline de 6 s). El 503 lo pone
+        # MaquetadorNoDisponibleException en el exception handler, como cualquier error de dominio
+        pdf = container.ver_vista_previa().ejecutar(VerVistaPreviaInputDTO(self.hogar.pk, self.actor, self._mes()))
+        respuesta = FileResponse(  # inline: el navegador lo abre en vez de descargarlo; filename, bien escapado
+            io.BytesIO(pdf),
+            filename=f"gastos-{self.hogar.nombre}-{self.kwargs['mes']}.pdf",
+            content_type="application/pdf",
+        )
+        respuesta["Cache-Control"] = "no-store"  # son los datos de ahora: el siguiente movimiento ya los cambia
+        return respuesta
```

- **`_mes()`** sale de `_leer()`: las dos acciones leen el mes de la URL igual (y un mes 13 es 404).
- **`inline`** (por defecto en `FileResponse` sin `as_attachment`): el navegador lo abre en vez de descargarlo.
- **`Cache-Control: no-store`**: son los datos de ahora; el siguiente movimiento ya los cambia.
- **El *throttle* `vista_previa`** (30 por hora): cada una son 1-2 s de CPU.
- **Sin `try/except`**: el 503 con `Retry-After: 30` lo pone el *exception handler* a partir de `MaquetadorNoDisponibleException`.

Es un *endpoint* nuevo, así que `schema.yml` y los tipos del *frontend* se regeneran en el mismo *commit* (el CI lo comprueba, como desde el 80). Angular no lo usa todavía.

```bash
cd backend && uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
cd ../frontend && npm run api:tipos
```

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index e26e9c4..1983eae 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -3404,6 +3404,36 @@ paths:
       responses:
         '200':
           description: El PDF
+  /api/v1/hogares/{hogar_pk}/informes/{mes}/vista-previa/:
+    get:
+      operationId: hogares_informes_vista_previa_retrieve
+      description: |-
+        El PDF del mes al momento, para verlo en el navegador: no se guarda ni se envía. Si ahora no se puede
+        generar, 503 con Retry-After; pedir el informe (POST a la lista) sigue funcionando y avisa cuando está.
+      parameters:
+      - in: path
+        name: hogar_pk
+        schema:
+          type: string
+          pattern: ^\d+$
+        required: true
+      - in: path
+        name: mes
+        schema:
+          type: string
+          pattern: ^\d{4}-\d{2}$
+        required: true
+      tags:
+      - hogares
+      security:
+      - jwtAuth: []
+      - cookieAuth: []
+      responses:
+        '200':
+          description: El PDF del mes, al momento (no se guarda)
+        '503':
+          description: 'El maquetador no puede ahora: Retry-After, o pedir el informe
+            (202)'
   /api/v1/hogares/{hogar_pk}/miembros/:
     get:
       operationId: hogares_miembros_list
```

`esquema.ts` gana las 48 líneas que `openapi-typescript` genera para esa ruta.

## 12. Los tests de Django

### 12.1 Un servidor gRPC de prueba

Un servidor de verdad en un puerto libre, con un servicio que apunta lo que recibe y falla cuando el test quiere:

```python
# informes/tests/infrastructure/grpc/servidor_de_prueba.py
"""Un servidor gRPC de verdad (en un puerto libre de este equipo) con el contrato del maquetador y el comportamiento
que pida cada test: fallar con un código las primeras N veces, tardar, devolver unos trozos… (módulo 118).

Es el lado servidor del MISMO código generado que usa el adapter: lo que se prueba es el adapter y la red (deadlines,
reintentos, códigos de estado), no el maquetador (que tiene sus propios tests, y uno de paridad: test_paridad.py)."""

import threading
import time
from concurrent import futures

import grpc

from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc


class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
    def __init__(self):
        self.trozos = [b"%PDF-1.7 ", b"de prueba"]
        self.fallos: list[grpc.StatusCode] = []  # uno por llamada, hasta que se acaban
        self.tarda = 0.0
        self.peticiones: list[pb.MaquetarInformeRequest] = []
        self.deadlines: list[float | None] = []  # lo que le quedaba a cada una al llegar
        self.autorizaciones: list[str | None] = []  # la cabecera authorization de cada una
        self.exige: str | None = None  # si se pone, lo que tiene que traer authorization (si no, UNAUTHENTICATED)
        self._lock = threading.Lock()

    def MaquetarInforme(self, request, context):  # noqa: N802 — el nombre del RPC
        with self._lock:
            self.peticiones.append(request)
            self.deadlines.append(context.time_remaining())
            autorizacion = dict(context.invocation_metadata()).get("authorization")
            self.autorizaciones.append(autorizacion)
            fallo = self.fallos.pop(0) if self.fallos else None
        if self.exige is not None and autorizacion != self.exige:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "de prueba: no es el secreto")
        if fallo is not None:
            context.abort(fallo, f"de prueba: {fallo.name}")
        time.sleep(self.tarda)
        for trozo in self.trozos:
            yield pb.MaquetarInformeResponse(trozo=trozo)


def arrancar() -> tuple[grpc.Server, MaquetadorDePrueba, str]:
    servidor = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    servicer = MaquetadorDePrueba()
    pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
    puerto = servidor.add_insecure_port("127.0.0.1:0")
    servidor.start()
    return servidor, servicer, f"127.0.0.1:{puerto}"
```

### 12.2 `MaquetadorGrpc`

El mensaje tipado, el *deadline* que llega al servidor, qué se reintenta y qué no, el *circuit breaker*, los canales después del *fork* y el secreto (también en los reintentos):

```python
# informes/tests/infrastructure/grpc/test_maquetador_grpc.py
"""MaquetadorGrpc contra un servidor gRPC de verdad (módulo 118): el mensaje que manda, el deadline, qué se reintenta
y qué no, el circuit breaker y los canales después del fork."""

import socket
import subprocess
import sys
import time
from datetime import date
from decimal import Decimal

import grpc
import pytest
from django.core.cache import cache

from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.domain.read_models.datos_del_informe import (
    CategoriaDelInforme,
    DatosDelInforme,
    MovimientoDelInforme,
    PresupuestoDelInforme,
    ResumenDelInforme,
)
from informes.infrastructure.grpc import maquetador_grpc
from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
from informes.tests.infrastructure.grpc.servidor_de_prueba import arrancar

SECRETO = "secreto-de-los-tests-de-32-caracteres"
U, D, X = grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.RESOURCE_EXHAUSTED


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el estado del circuito vive en la caché


@pytest.fixture
def servidor():
    s, servicer, destino = arrancar()
    yield servicer, destino
    s.stop(None)


def adapter(destino, *, timeout=5.0, umbral=5, secreto=SECRETO) -> MaquetadorGrpc:
    circuito = CircuitBreaker(
        f"maquetador:{destino}", umbral=umbral, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
    )
    return MaquetadorGrpc(destino, timeout=timeout, circuito=circuito, secreto=secreto)


def datos() -> DatosDelInforme:
    resumen = ResumenDelInforme(
        mes=date(2026, 10, 1),
        gastos=Decimal("1254.50"),
        ingresos=Decimal("2E+3"),  # un Decimal con exponente: viaja como "2000"
        balance=Decimal("745.50"),
        variacion=None,
        por_categoria=(CategoriaDelInforme("Comida", "#1e88e5", Decimal("1234.50"), Decimal("98.4")),),
        presupuestos=(PresupuestoDelInforme("Comida", Decimal("1000"), Decimal("1234.50"), 123),),
    )
    movimientos = (
        MovimientoDelInforme(date(2026, 10, 2), "Muebles", "Común", Decimal("-1234.50"), "Comida"),
        MovimientoDelInforme(date(2026, 10, 5), "Cine", "Común", Decimal("-20"), None),
    )
    return DatosDelInforme(hogar="Casa", resumen=resumen, movimientos=movimientos)


def test_manda_los_datos_tipados_y_junta_los_trozos(servidor):
    servicer, destino = servidor

    assert adapter(destino).pdf(datos(), "en") == b"%PDF-1.7 de prueba"

    (p,) = servicer.peticiones
    assert p.idioma == "en" and p.datos.hogar == "Casa"
    r = p.datos.resumen
    assert (r.mes.anio, r.mes.mes, r.mes.dia) == (2026, 10, 1)
    assert (r.gastos.valor, r.ingresos.valor) == ("1254.50", "2000")  # texto exacto, nunca un double
    assert not r.HasField("variacion")  # None: el campo no va (no es un 0)
    assert r.presupuestos[0].porcentaje == 123 and r.por_categoria[0].color == "#1e88e5"
    assert p.datos.movimientos[0].categoria == "Comida"
    assert not p.datos.movimientos[1].HasField("categoria")  # optional: None no es ""


def test_el_deadline_viaja_con_la_llamada(servidor):
    servicer, destino = servidor
    adapter(destino, timeout=4.0).pdf(datos())
    # el servidor sabe cuánto le queda a quien espera (unos milisegundos de holgura: los relojes de los dos lados)
    assert 3.0 < servicer.deadlines[0] <= 4.1


def test_unavailable_se_reintenta_y_acaba_bien(servidor):
    """retryPolicy de la service config: UNAVAILABLE (casi siempre, no llegó a empezar; y maquetar es idempotente),
    hasta 3 intentos con backoff."""
    servicer, destino = servidor
    servicer.fallos = [U, U]

    assert adapter(destino).pdf(datos()) == b"%PDF-1.7 de prueba"
    assert len(servicer.peticiones) == 3  # dos UNAVAILABLE y la buena: el que llama solo ve la buena


def test_unavailable_tres_veces_es_maquetador_no_disponible(servidor):
    servicer, destino = servidor
    servicer.fallos = [U, U, U, U]

    with pytest.raises(MaquetadorNoDisponibleException) as e:
        adapter(destino).pdf(datos())
    assert e.value.motivo.endswith("UNAVAILABLE") and len(servicer.peticiones) == 3  # maxAttempts: 3


@pytest.mark.parametrize("codigo", [X, D])
def test_resource_exhausted_y_deadline_no_se_reintentan(servidor, codigo):
    servicer, destino = servidor
    servicer.fallos = [codigo, codigo]

    with pytest.raises(MaquetadorNoDisponibleException):
        adapter(destino).pdf(datos())
    assert len(servicer.peticiones) == 1


def test_un_deadline_que_vence_esperando(servidor):
    servicer, destino = servidor
    servicer.tarda = 1.0

    inicio = time.monotonic()
    with pytest.raises(MaquetadorNoDisponibleException) as e:
        adapter(destino, timeout=0.3).pdf(datos())
    assert e.value.motivo.endswith("DEADLINE_EXCEEDED") and time.monotonic() - inicio < 0.9


def test_un_dato_que_no_vale_no_es_falta_de_disponibilidad(servidor):
    """INVALID_ARGUMENT: un error del contrato o de los datos. Ni se reintenta ni abre el circuito: un 500."""
    servicer, destino = servidor
    servicer.fallos = [grpc.StatusCode.INVALID_ARGUMENT] * 3
    a = adapter(destino, umbral=2)

    for _ in range(3):
        with pytest.raises(grpc.RpcError) as e:
            a.pdf(datos())
        assert e.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert len(servicer.peticiones) == 3 and not a.circuito.abierto


def puerto_cerrado() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{s.getsockname()[1]}"  # al salir del with, nadie escucha ahí


def test_sin_servidor_el_circuito_se_abre_y_deja_de_llamar():
    destino = puerto_cerrado()
    a = adapter(destino, umbral=2)
    for _ in range(2):
        with pytest.raises(MaquetadorNoDisponibleException):
            a.pdf(datos())  # UNAVAILABLE, con sus reintentos
    assert a.circuito.abierto

    inicio = time.monotonic()
    with pytest.raises(MaquetadorNoDisponibleException) as e:
        a.pdf(datos())
    assert e.value.motivo.endswith("circuito abierto") and time.monotonic() - inicio < 0.05  # ni lo intenta


def test_el_circuito_es_por_destino(servidor):
    _, destino = servidor
    caido = adapter(puerto_cerrado(), umbral=1)
    with pytest.raises(MaquetadorNoDisponibleException):
        caido.pdf(datos())
    assert caido.circuito.abierto
    assert adapter(destino).pdf(datos()) == b"%PDF-1.7 de prueba"  # el otro destino, con su circuito cerrado


# Un proceso nuevo, como el principal de un worker de Celery prefork: importa Django y el adapter (sin abrir ningún
# canal) y crea sus hijos con fork; cada hijo llama al maquetador con su propio canal.
PREFORK = """
import multiprocessing, sys
import django
django.setup()
from informes.tests.infrastructure.grpc.test_maquetador_grpc import adapter, datos

def hijo(cola):
    cola.put(adapter(sys.argv[1]).pdf(datos()))

if __name__ == "__main__":
    contexto = multiprocessing.get_context("fork")
    cola = contexto.Queue()
    hijos = [contexto.Process(target=hijo, args=(cola,)) for _ in range(3)]
    for h in hijos:
        h.start()
    for h in hijos:
        h.join(timeout=20)
    print([cola.get(timeout=1) for _ in hijos], [h.exitcode for h in hijos])
"""


def test_los_canales_se_crean_despues_del_fork(servidor):
    _, destino = servidor
    r = subprocess.run([sys.executable, "-c", PREFORK, destino], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "[b'%PDF-1.7 de prueba', b'%PDF-1.7 de prueba', b'%PDF-1.7 de prueba'] [0, 0, 0]", (
        r.stderr
    )


def test_un_proceso_nuevo_no_usa_los_canales_del_padre(servidor, monkeypatch):
    _, destino = servidor
    canales = maquetador_grpc.Canales()
    canales.stub(destino, lambda: "Bearer x")
    canal = canales._canales[destino]
    canales.stub(destino, lambda: "Bearer y")
    assert canales._canales[destino] is canal  # el mismo proceso: el mismo canal (con la cabecera de cada uno)
    monkeypatch.setattr(maquetador_grpc.os, "getpid", lambda: -1)  # como si fuera el hijo de un fork
    canales.stub(destino, lambda: "Bearer x")
    assert canales._canales[destino] is not canal


# ── Quién llama ──
def test_cada_llamada_lleva_el_secreto_tambien_los_reintentos(servidor):
    servicer, destino = servidor
    servicer.fallos = [U, U]
    adapter(destino).pdf(datos())
    assert servicer.autorizaciones == [f"Bearer {SECRETO}"] * 3


def test_un_secreto_que_no_es_el_suyo_es_un_error_de_configuracion(servidor):
    """UNAUTHENTICATED no es «no disponible»: ni se reintenta ni abre el circuito (un 500 que hay que mirar)."""
    servicer, destino = servidor
    servicer.exige = f"Bearer {SECRETO}"
    a = adapter(destino, umbral=1, secreto="otro")

    with pytest.raises(grpc.RpcError) as e:
        a.pdf(datos())

    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and len(servicer.peticiones) == 1
    assert not a.circuito.abierto
    assert adapter(destino).pdf(datos()) == b"%PDF-1.7 de prueba"  # con el bueno, sí
```

### 12.3 La paridad: el maquetador de verdad dice lo mismo que el local

La red de seguridad del *strangler fig*: el test arranca el maquetador de verdad (`uv run` en `maquetador/`), le pide el PDF por gRPC y compara su **texto** con el del *adapter* local. El texto y no los bytes, porque cada PDF lleva su fecha de creación.

```python
# informes/tests/infrastructure/grpc/test_paridad.py
"""El PDF del maquetador (el servicio de verdad, por gRPC) dice lo mismo que el de Django (módulo 118).

Es la red de seguridad del strangler fig: mientras los dos adapters existen, cambiar INFORMES_MAQUETADOR no puede
cambiar el informe. Se compara el TEXTO (pypdfium2, como en el 78), no los bytes: cada PDF lleva su fecha de creación.
La hora, congelada en los dos procesos (el pie dice «Generado el …»)."""

import os
import shutil
import socket
import subprocess
from pathlib import Path

import grpc
import pytest
import time_machine
from django.conf import settings
from django.core.cache import cache

from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import OCT, texto_pdf

MAQUETADOR = Path(__file__).parents[5] / "maquetador"  # la raíz del repo: backend/../maquetador
AHORA = "2026-11-01 07:00+01:00"
# El servidor, con la hora del test: time-machine en el proceso del maquetador antes de arrancarlo
ARRANCAR = f"""
import time_machine
time_machine.travel("{AHORA}", tick=True).start()
from maquetador.infrastructure.grpc.servidor import main
main()
"""


@pytest.fixture(scope="module")
def maquetador_real():
    uv = shutil.which("uv")
    if uv is None or not (MAQUETADOR / "uv.lock").exists():
        pytest.skip("Hace falta uv y el proyecto maquetador/ (en el CI, su uv sync)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        destino = f"127.0.0.1:{s.getsockname()[1]}"
    entorno = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {
        "MAQUETADOR_DIRECCION": destino,
        "MAQUETADOR_PROCESOS": "1",
        "MAQUETADOR_SECRETO": settings.MAQUETADOR_SECRETO,  # el de los tests: el maquetador exige el mismo
    }
    proceso = subprocess.Popen(
        [uv, "run", "--frozen", "python", "-c", ARRANCAR],
        cwd=MAQUETADOR,
        env=entorno,  # sus logs, con los de pytest
    )
    try:
        with grpc.insecure_channel(destino) as canal:
            grpc.channel_ready_future(canal).result(timeout=60)  # hasta que escucha (uv sync y el pool, la 1.ª vez)
        yield destino
    finally:
        proceso.terminate()
        proceso.wait(timeout=20)


@pytest.mark.django_db
def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_real):
    cache.clear()
    hogar, _ = hogar_con_datos
    datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
    circuito = CircuitBreaker("maquetador:paridad", cuentan=(MaquetadorNoDisponibleException,))

    with time_machine.travel(AHORA, tick=False):
        local = MaquetadorWeasyPrint().pdf(datos, "es")
    remoto = MaquetadorGrpc(maquetador_real, timeout=20, circuito=circuito, secreto=settings.MAQUETADOR_SECRETO)
    remoto = remoto.pdf(datos, "es")

    assert texto_pdf(remoto) == texto_pdf(local)
    assert "Piso Ruzafa · Octubre 2026" in texto_pdf(remoto) and "1\xa0254,50 €" in texto_pdf(remoto)
    assert "Generado el 1 de noviembre de 2026 a las 07:00." in texto_pdf(remoto)
```

> 🔎 **time-machine y los *deadlines* de gRPC.** grpcio calcula el *deadline* con `time.time() + timeout`. Con la hora congelada semanas atrás (`time_machine.travel(...)`) en el proceso del test, la llamada **nace vencida**: `DEADLINE_EXCEEDED` al momento. Por eso la llamada gRPC se hace fuera del `travel`, y la hora del pie se congela **en el proceso del maquetador** (con `tick=True`, que deja correr el reloj desde ese momento).

### 12.4 El *container*, el *use case* y la API

```python
# informes/tests/infrastructure/test_container.py
"""Quién hace el PDF (módulo 118): INFORMES_MAQUETADOR elige el adapter; el use case es el mismo."""

import pytest

from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.infrastructure import container
from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
from informes.infrastructure.tasks.generar_informe_task import generar_informe


def test_local_por_defecto():
    assert isinstance(container.maquetador(), MaquetadorWeasyPrint)


def test_grpc_con_su_destino_su_deadline_y_su_circuito(settings):
    settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_GRPC_DESTINO = "grpc", "maquetador:50051"

    del_worker, de_la_vista_previa = container.maquetador(), container.ver_vista_previa().maquetador

    assert isinstance(del_worker, MaquetadorGrpc) and del_worker.destino == "maquetador:50051"
    assert (del_worker.timeout, de_la_vista_previa.timeout) == (60.0, 6.0)
    assert del_worker.circuito.clave_abierto == "cb:maquetador:maquetador:50051:abierto"  # uno por destino


def test_otro_valor_no_arranca(settings):
    settings.INFORMES_MAQUETADOR = "rest"
    with pytest.raises(ValueError, match="local o grpc"):
        container.maquetador()


def test_la_tarea_reintenta_un_maquetador_que_ahora_no_puede():
    assert MaquetadorNoDisponibleException in generar_informe.autoretry_for


def test_grpc_sin_secreto_no_se_monta(settings):
    from django.core.exceptions import ImproperlyConfigured

    settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_SECRETO = "grpc", ""
    with pytest.raises(ImproperlyConfigured, match="MAQUETADOR_SECRETO"):
        container.maquetador()
```

```python
# informes/tests/application/test_ver_vista_previa_use_case.py
"""VerVistaPreviaUseCase con fakes (módulo 118): los datos del mes, al maquetador, y el PDF de vuelta sin guardarlo."""

from datetime import date

import pytest

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.domain.vo.mes import Mes
from core.tests.fakes.reloj_fake import RelojFake
from informes.application.ver_vista_previa_use_case.dtos.ver_vista_previa_input_dto import VerVistaPreviaInputDTO
from informes.application.ver_vista_previa_use_case.ver_vista_previa_use_case import VerVistaPreviaUseCase
from informes.domain.exceptions.mes_futuro_exception import MesFuturoException
from informes.tests.fakes.datos_del_informe_fake import DatosDelInformeFake
from informes.tests.fakes.maquetador_fake import MaquetadorFake


@pytest.fixture
def maquetador():
    return MaquetadorFake()


@pytest.fixture
def ver(maquetador):
    return VerVistaPreviaUseCase(
        datos=DatosDelInformeFake(), maquetador=maquetador, reloj=RelojFake(date(2026, 10, 15))
    )


def test_basta_con_leer_el_hogar(ver, maquetador):
    pdf = ver.ejecutar(VerVistaPreviaInputDTO(1, Actor(7, Rol.LECTOR), Mes(2026, 10)))

    assert pdf == b"%PDF-1.7 Hogar 1 2026-10"  # lo que devuelve el maquetador, tal cual
    assert [d.hogar for d in maquetador.maquetados] == ["Hogar 1"]


def test_ni_un_mes_futuro(ver, maquetador):
    with pytest.raises(MesFuturoException):
        ver.ejecutar(VerVistaPreviaInputDTO(1, Actor(7, Rol.LECTOR), Mes(2026, 11)))
    assert maquetador.maquetados == []
```

```python
# informes/tests/infrastructure/api/v1/test_vista_previa.py
"""La vista previa del informe (módulo 118): síncrona, con el maquetador local o por gRPC, y 503 si no puede."""

import socket

import pytest
from django.core.cache import cache

from informes.tests.infrastructure.grpc.servidor_de_prueba import arrancar
from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import texto_pdf

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el circuito y los throttles


def url(hogar, mes="2026-10"):
    return f"/api/v1/hogares/{hogar.pk}/informes/{mes}/vista-previa/"


def test_el_pdf_del_mes_al_momento(hogar_con_datos, cliente):
    hogar, roles = hogar_con_datos

    r = cliente(roles["lector"]).get(url(hogar))

    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"] == 'inline; filename="gastos-Piso Ruzafa-2026-10.pdf"'  # se abre, no se descarga
    assert r["Cache-Control"] == "no-store"
    assert "Piso Ruzafa · Octubre 2026" in texto_pdf(b"".join(r.streaming_content))


def test_ni_de_otro_hogar_ni_de_un_mes_futuro(hogar_con_datos, cliente):
    hogar, roles = hogar_con_datos
    assert cliente(roles["ajeno"]).get(url(hogar)).status_code == 404
    assert cliente(roles["lector"]).get(url(hogar, "2999-01")).status_code == 400
    assert cliente(roles["lector"]).get(url(hogar, "2026-13")).status_code == 404


def test_por_grpc(hogar_con_datos, cliente, settings):
    servidor, servicer, destino = arrancar()
    settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_GRPC_DESTINO = "grpc", destino
    hogar, roles = hogar_con_datos
    try:
        r = cliente(roles["lector"]).get(url(hogar))
    finally:
        servidor.stop(None)

    assert r.status_code == 200 and b"".join(r.streaming_content) == b"%PDF-1.7 de prueba"
    assert servicer.peticiones[0].datos.hogar == "Piso Ruzafa"
    assert servicer.autorizaciones == ["Bearer secreto-de-los-tests-de-32-caracteres"]  # MAQUETADOR_SECRETO
    assert 4.0 < servicer.deadlines[0] <= 6.0  # MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA: hay alguien esperando


def test_sin_maquetador_503_con_retry_after(hogar_con_datos, cliente, settings):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        settings.MAQUETADOR_GRPC_DESTINO = f"127.0.0.1:{s.getsockname()[1]}"  # nadie escucha
    settings.INFORMES_MAQUETADOR = "grpc"
    hogar, roles = hogar_con_datos

    respuestas = [cliente(roles["lector"]).get(url(hogar)) for _ in range(6)]

    assert {r.status_code for r in respuestas} == {503}
    r = respuestas[-1]  # la sexta, ya con el circuito abierto (5 fallos): sin llamar al maquetador
    assert r["Retry-After"] == "30" and r.data["type"] == "maquetador_no_disponible"
    assert "POST …/informes/" in r.data["title"]  # el camino asíncrono (202) sigue abierto
    assert "127.0.0.1" not in str(r.data)  # el motivo (destino, código de gRPC) va a los logs, no a la respuesta


def test_con_su_propio_limite(hogar_con_datos, cliente, monkeypatch):
    from rest_framework.throttling import ScopedRateThrottle

    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "vista_previa": "2/hour"}
    )
    hogar, roles = hogar_con_datos
    assert [cliente(roles["lector"]).get(url(hogar)).status_code for _ in range(3)] == [200, 200, 429]
```

### 12.5 En verde

Con PostgreSQL y Redis del Dev Container:

```text
$ uv run pytest informes -n 2
============================= test session starts ==============================
2 workers [52 items]

....................................................                     [100%]
============================= 52 passed in 18.13s ==============================
$ uv run lint-imports
Contracts: 30 kept, 0 broken.
```

La suite entera del *backend* sigue en verde (su número depende de los módulos que hayas hecho), con `ruff check`, `ruff format --check`, `makemigrations --check` (este módulo no tiene *migrations*) y `spectacular --validate --fail-on-warn` limpios.

## 13. El CI

Tres cambios: en el *job* del *backend*, el maquetador instalado (el test de paridad lo arranca) y el código generado al día; un *job* `maquetador` (*lint*, capas, código generado y tests); y un *job* `contratos` con `buf`.

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 47af6b1..f53fe73 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -46,7 +46,9 @@ jobs:
       - uses: astral-sh/setup-uv@v7
         with:
           enable-cache: true
-          cache-dependency-glob: backend/uv.lock
+          cache-dependency-glob: |
+            backend/uv.lock
+            maquetador/uv.lock
 
       - name: Sistema (WeasyPrint, Tesseract, gettext)
         working-directory: .
@@ -55,6 +57,15 @@ jobs:
       - name: Dependencias
         run: uv sync --locked
 
+      - name: El maquetador, para el test de paridad (módulo 118; lo arranca el propio test)
+        working-directory: maquetador
+        run: uv sync --locked
+
+      - name: Código de gRPC generado al día con el .proto (módulo 118)
+        run: |
+          sh ../contratos/generar.sh backend
+          git diff --exit-code -- informes/infrastructure/grpc/generado
+
       - name: Lint y formato
         run: |
           uv run ruff check . ../cli
@@ -171,6 +182,54 @@ jobs:
       - name: Tests de infraestructura (también los de Kafka)
         run: uv run pytest tests/infrastructure
 
+  maquetador: # módulo 118: el servicio de PDF por gRPC (sin base de datos ni broker: los tests arrancan su servidor)
+    runs-on: ubuntu-latest
+    defaults:
+      run:
+        working-directory: maquetador
+    steps:
+      - uses: actions/checkout@v6
+      - uses: astral-sh/setup-uv@v7
+        with:
+          enable-cache: true
+          cache-dependency-glob: maquetador/uv.lock
+      - name: Sistema (WeasyPrint)
+        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core
+      - run: uv sync --locked
+      - name: Lint y formato
+        run: |
+          uv run ruff check .
+          uv run ruff format --check .
+      - name: Capas (import-linter, contratos en pyproject.toml)
+        run: uv run lint-imports
+      - name: Código de gRPC generado al día con el .proto
+        run: |
+          sh ../contratos/generar.sh maquetador
+          git diff --exit-code -- maquetador/infrastructure/grpc/generado
+      - name: Tests (dominio, use case, PDF y el servidor gRPC de verdad en un puerto libre)
+        run: uv run pytest
+
+  contratos: # módulo 118: los .proto, con buf (su imagen de Docker: nada que instalar)
+    runs-on: ubuntu-latest
+    steps:
+      - uses: actions/checkout@v6
+        with:
+          fetch-depth: 0 # buf breaking compara con otra versión del repositorio: hace falta la historia
+      - name: "buf (con el usuario del runner: así git, dentro del contenedor, acepta el repositorio como suyo; su caché, en /tmp, porque ese usuario no puede escribir en /)"
+        run: echo "BUF=docker run --rm --user $(id -u):$(id -g) -e XDG_CACHE_HOME=/tmp/buf -v $PWD:/repo -w /repo bufbuild/buf:1.75.0" >> "$GITHUB_ENV"
+      - name: buf lint y formato
+        run: |
+          $BUF lint contratos
+          $BUF format --diff --exit-code contratos
+      - name: buf breaking (contra la base del PR; en main, contra el commit anterior)
+        env:
+          BASE: ${{ github.event.pull_request.base.sha || github.event.before }}
+        run: |
+          if ! git cat-file -e "$BASE:contratos/buf.yaml" 2>/dev/null; then
+            echo "En $BASE aún no hay contratos: nada con que comparar"; exit 0
+          fi
+          $BUF breaking contratos --against ".git#ref=$BASE,subdir=contratos"
+
   frontend:
     runs-on: ubuntu-latest
     defaults:
```

- **`fetch-depth: 0`**: `buf breaking` compara con otra versión del repositorio, así que necesita la historia.
- **La base**: en un *pull request*, el *commit* de la rama de destino; en un *push* a `main`, el anterior (`github.event.before`). Si esa base todavía no tiene `contratos/`, no hay con qué comparar y el paso termina en verde.
- **`--user $(id -u):$(id -g)`**: git, dentro del contenedor de buf, solo acepta un repositorio del mismo usuario (*safe.directory*); con el usuario del *runner*, lo es.

## 14. Arrancarlo todo

### 14.1 El maquetador como proceso, y Django contra él

Es la forma normal de trabajar. En `dev`, una terminal para el maquetador (§7.6) y otra para Django:

```bash
cd backend && INFORMES_MAQUETADOR=grpc uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
```

`MAQUETADOR_GRPC_DESTINO` vale `localhost:50051` por defecto, y `MAQUETADOR_SECRETO` sale del `.env` (el mismo valor que el del maquetador). Con la sesión iniciada en Angular (o con el JWT de un usuario en `curl`), `GET /api/v1/hogares/<id>/informes/<AAAA-MM>/vista-previa/` devuelve el PDF. Para el *worker*, lo mismo: `INFORMES_MAQUETADOR=grpc uv run celery -A config worker -l info -Q default,ocr`. Para el PDF del día 1 o el bajo demanda no cambia nada más: es el mismo *use case* con otro *adapter*.

Para ver el 503, para el maquetador (`Ctrl+C`) y repite la vista previa: la respuesta es `503` con `Retry-After: 30` y el mensaje que remite al `POST …/informes/`; tras cinco seguidas, el circuito se abre y las siguientes responden sin esperar.

### 14.2 El maquetador como contenedor, en la red interna

En una **terminal del Mac**, en la raíz del repositorio:

```bash
docker compose -f compose.yaml -f compose.servicios.yaml up -d --build maquetador
docker ps --filter name=maquetador --format '{{.Names}} {{.Status}} ports=[{{.Ports}}]'
```

```text
gastos-dev-maquetador-1 Up 9 seconds (healthy) ports=[50051/tcp]
```

`healthy` (el *healthcheck* no pide secreto) y el puerto expuesto pero no publicado. El `up` avisa además de un contenedor huérfano:

```text
Found orphan containers (gastos-dev-dev-1) for this project. If you removed or renamed this service in your compose file, you can run this command with the --remove-orphans flag to clean it up.
```

Es `dev`: está en `.devcontainer/compose.yaml`, otro archivo del mismo proyecto que este comando no lee. No uses `--remove-orphans`, que lo borraría. La red `servicios`, declarada igual en los dos archivos, es la misma: `dev` sigue conectado a ella. Compruébalo con un `grpcurl` que use la red de `dev` (`--network container:…`):

```bash
docker run --rm --network container:gastos-dev-dev-1 fullstorydev/grpcurl -plaintext \
  -H 'authorization: Bearer desarrollo-no-es-un-secreto' maquetador:50051 list
```

```text
gastos.maquetador.v1.MaquetadorService
grpc.health.v1.Health
grpc.reflection.v1alpha.ServerReflection
```

Y Django, en `dev`, contra el contenedor:

```bash
cd backend && INFORMES_MAQUETADOR=grpc MAQUETADOR_GRPC_DESTINO=maquetador:50051 uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
```

La vista previa (§14.1) devuelve el PDF. El maquetador no escribe una línea por llamada (`docker logs gastos-dev-maquetador-1` solo tiene `Maquetador escuchando en el puerto 50051 (reflection: True)`), así que, para ver que responde el contenedor, páralo desde el Mac (`docker compose -f compose.yaml -f compose.servicios.yaml stop maquetador`) y repite la vista previa: `503` con `Retry-After: 30`.

### 14.3 `grpcurl`, desde dentro de la red

`grpcurl` es el `curl` de gRPC. Como el puerto no está publicado, va en un contenedor **dentro de la red** `gastos-dev_servicios` (en `--network`, el nombre que le da Compose: proyecto + red). Para no repetir el `docker run` entero, en una **terminal del Mac**, una función y dos variables (valen en zsh y en bash; `-i` deja que `docker run` pase la entrada al contenedor, que es por donde le llega la petición):

```bash
grpcurl() { docker run --rm -i --network gastos-dev_servicios fullstorydev/grpcurl -plaintext "$@"; }
S="authorization: Bearer desarrollo-no-es-un-secreto"
M=gastos.maquetador.v1.MaquetadorService/MaquetarInforme
```

Qué servicios hay, sin el secreto y con él:

```bash
grpcurl maquetador:50051 list
grpcurl -H "$S" maquetador:50051 list
```

Para llamar al RPC, una petición en JSON (el mapeo JSON de Protobuf usa los nombres en *camelCase*: `porCategoria`). Guárdala como `peticion.json` en la raíz del repositorio:

```json
{"idioma": "es", "datos": {"hogar": "Casa", "resumen": {"mes": {"anio": 2026, "mes": 10, "dia": 1}, "gastos": {"valor": "20.00"}, "ingresos": {"valor": "0"}, "balance": {"valor": "-20.00"}, "porCategoria": [{"nombre": "Ocio", "color": "#1e88e5", "total": {"valor": "20.00"}, "porcentaje": {"valor": "100"}}]}, "movimientos": [{"fecha": {"anio": 2026, "mes": 10, "dia": 5}, "concepto": "Cine", "cuenta": "Común", "importe": {"valor": "-20.00"}, "categoria": "Ocio"}]}}
```

El PDF; el mismo con un *deadline* de 1 s; con un color que no es `#rrggbb`; y la salud sin el secreto:

```bash
grpcurl -H "$S" -d @ maquetador:50051 $M < peticion.json
grpcurl -H "$S" -max-time 1 -d @ maquetador:50051 $M < peticion.json
sed 's/#1e88e5/red/' peticion.json | grpcurl -H "$S" -d @ maquetador:50051 $M
grpcurl maquetador:50051 grpc.health.v1.Health/Check
```

Y la red, desde fuera y desde dentro: un `grpcurl` en la red `default` (la de `db`, `redis`…) y una petición a internet desde el maquetador:

```bash
docker run --rm --network gastos-dev_default fullstorydev/grpcurl -plaintext maquetador:50051 list
docker exec gastos-dev-maquetador-1 python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=3)"
```

Lo que se obtiene (el PDF en base64, recortado, y del *traceback* de Python, la última línea):

```text
$ grpcurl maquetador:50051 list
Failed to list services: rpc error: code = Unauthenticated desc = Falta authorization: Bearer <secreto>, o no es el bueno
$ grpcurl -H "$S" maquetador:50051 list
gastos.maquetador.v1.MaquetadorService
grpc.health.v1.Health
grpc.reflection.v1alpha.ServerReflection
$ grpcurl -H "$S" -d @ maquetador:50051 $M < peticion.json
{
  "trozo": "JVBERi0xLjcKJfCflqQKNSAwIG9iago8PC9GaWx0ZXIgL0ZsYXRlRGVjb2…
}
$ grpcurl -H "$S" -max-time 1 -d @ maquetador:50051 $M < peticion.json
ERROR:
  Code: DeadlineExceeded
  Message: Quedan 0.99 s del deadline; maquetar necesita al menos 2 s
$ sed 's/#1e88e5/red/' peticion.json | grpcurl -H "$S" -d @ maquetador:50051 $M
ERROR:
  Code: InvalidArgument
  Message: Color 'red': tiene que ser #rrggbb
$ grpcurl maquetador:50051 grpc.health.v1.Health/Check
Error invoking method "grpc.health.v1.Health/Check": rpc error: code = Unauthenticated desc = failed to query for service descriptor "grpc.health.v1.Health": Falta authorization: Bearer <secreto>, o no es el bueno
$ docker run --rm --network gastos-dev_default fullstorydev/grpcurl -plaintext maquetador:50051 list
Failed to dial target host "maquetador:50051": connection error: desc = "transport: error while dialing: dial tcp: lookup maquetador on 127.0.0.11:53: no such host"
$ docker exec gastos-dev-maquetador-1 python -c "import urllib.request; …"
urllib.error.URLError: <urlopen error [Errno -3] Temporary failure in name resolution>
```

- **Sin la cabecera, `UNAUTHENTICATED`**, también para listar los servicios: la *reflection* pide el secreto.
- **Con él, la *reflection* enseña los tres servicios**, y el RPC devuelve el PDF (en JSON, los `bytes` salen en base64). Un PDF de un movimiento, de unos 10 KB, llega en un solo trozo.
- **Los dos códigos de error que decide el servidor**: `-max-time 1` hace que grpcurl mande un *deadline* de 1 s, y el servidor ni empieza (`DEADLINE_EXCEEDED`); un color que no es `#rrggbb` es `INVALID_ARGUMENT`.
- **`grpcurl … Health/Check` sin cabecera falla, pero por la *reflection***: grpcurl pide antes el descriptor del servicio. Con `-H "$S"` responde `"status": "SERVING"`. El *healthcheck* de Docker no tiene ese problema: usa el cliente de Python, que ya conoce los mensajes.
- **Desde la red `default`, `no such host`**, y **desde el maquetador, sin salida a internet**.

## 15. Lo que se comprobó

**gRPC y *fork*** (grpcio 1.85.4, Python 3.13, Linux; un servidor en otro proceso y seis hijos creados con *fork*, 200 llamadas cada uno). Los *scripts* son de laboratorio, no del repositorio:

```text
# grpcio 1.85.4, Python 3.13, Linux. Servidor gRPC (health) en otro proceso; el padre forkea 6 hijos (multiprocessing "fork").
# fork.py despues: el padre no ha creado ningún canal; cada hijo crea el suyo y hace 200 llamadas
GRPC_ENABLE_FORK_SUPPORT= None caso: despues -> [('ok', 1), ('ok', 1), ('ok', 1), ('ok', 1), ('ok', 1), ('ok', 1)] vivos: 0   (x2)
# fork3.py: el padre tiene un canal abierto Y en uso (un hilo haciendo llamadas) al forkear; los hijos usan el canal heredado, 200 llamadas
GRPC_ENABLE_FORK_SUPPORT= None -> [('error', '_InactiveRpcError: StatusCode.UNAVAILABLE'), ('ok', 1), ('ok', 1), ('ok', 1)] colgados: 2 exitcodes: [0, 0, 0, 0, None, None]
GRPC_ENABLE_FORK_SUPPORT= None -> [('error', '_InactiveRpcError: StatusCode.UNAVAILABLE'), ('error', '_InactiveRpcError: StatusCode.UNAVAILABLE'), ('ok', 1), ('ok', 1), ('ok', 1), ('ok', 1)] colgados: 0
# lo mismo con GRPC_ENABLE_FORK_SUPPORT=true GRPC_POLL_STRATEGY=poll (lo que pide doc/fork_support.md)
GRPC_ENABLE_FORK_SUPPORT= true -> [] colgados: 6 exitcodes: [None, None, None, None, None, None]   (x2)
# fork2.py (canal abierto en el padre pero sin uso concurrente, 1 llamada por hijo): todos ok, con y sin la variable
```

Con un canal heredado **y en uso**, unos hijos se cuelgan y otros reciben `UNAVAILABLE`, sin un patrón fijo; `GRPC_ENABLE_FORK_SUPPORT=true` (con `GRPC_POLL_STRATEGY=poll`, lo que pide la documentación) no lo arregla en este caso: se colgaron los seis. Con un canal abierto en el padre pero **sin uso concurrente**, todo salió bien, así que el fallo no aparece en una prueba pequeña. Lo que funciona siempre es crear el canal **después** del *fork*, que es lo que hace `Canales` y lo que cubre `test_los_canales_se_crean_despues_del_fork`.

Y además:

- ***Call credentials* sin TLS**: `UNAUTHENTICATED` "*Established channel does not have a sufficient security level to transfer call credential*", por llamada o con `composite_channel_credentials(insecure_channel_credentials(), …)`. Con `local_channel_credentials(LOCAL_TCP)` funciona, solo hacia *loopback*.
- **El contenedor** con `--read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true --memory 384m` arranca y maqueta. `docker stats` tras un PDF: **181,6 MiB / 384 MiB**, con los dos procesos del *pool*. Con los dos maquetando a la vez, unos 270 MiB, y con un mes de 500 movimientos, unos 330 (medido en un *cgroup* de memoria, contado como `docker stats`): por eso el tope de `compose.servicios.yaml` es 512 MB. La imagen ocupa 409 MB en disco.
- **El rechazo por *load shedding*** llega en unos 0,02 s, y el *deadline* sin empezar en menos de 0,4 s (lo comprueban los tests; la medición entera, en el ejercicio 3).
- **El circuito abierto** responde en menos de 0,05 s sin llamar.
- **La red del §14.2**, con un contenedor de prueba en el papel de `dev` (en `default` y `servicios`, y en otro archivo del mismo proyecto): el `up` del maquetador avisa del huérfano, no recrea la red y, desde la red de ese contenedor, `maquetador:50051` responde.
- **Sin comprobar aquí**: una traza de punta a punta (Django → gRPC → maquetador) en un *collector*, y Django dentro del Dev Container de verdad llamando al contenedor (la red sí, con el contenedor de prueba, y Django contra el maquetador como proceso).

## 16. Qué cambiaría en una empresa

- **Producción con identidad y cifrado** (119, 120), y el maquetador en su propio despliegue, con varias réplicas detrás de un balanceador que entienda HTTP/2 (gRPC hace conexiones largas: un balanceador de conexiones TCP reparte mal; hace falta uno por petición, o balanceo en el cliente).
- **Contratos en un registro** (Buf Schema Registry) y un repositorio de contratos compartido entre equipos, con `buf breaking` contra la versión publicada.
- **Una *service mesh*** que ponga mTLS, *retries* y métricas sin tocar el código, y una cuota por cliente en el maquetador (quién gasta cuánta CPU).
- **Gotenberg u otro servicio comprado**, si lo que hace falta es solo HTML → PDF genérico: el *build* de este módulo se justifica por el contrato con datos y el equipo propio.

---

## ✅ Resultado del módulo

El PDF del informe tiene un **servicio propio**, el `maquetador`, con la misma arquitectura hexagonal que estadísticas: un dominio que valida lo que llega (el color, el mes, el idioma), un *use case* puro, la plantilla del 78 en Jinja2 + Babel con los números de Django, WeasyPrint sin red en un *pool* de procesos `spawn`, y un servidor `grpc.aio` con *server streaming*, *health checking*, *reflection* solo en desarrollo, *load shedding* (`RESOURCE_EXHAUSTED`) y *deadline* respetado (`DEADLINE_EXCEEDED` sin empezar). El contrato es un `.proto` con datos tipados, versionado en `contratos/` y comprobado con `buf lint` y `buf breaking` en el CI; cada lado genera su código en `infrastructure/`. Django lo usa como **otro *adapter*** de `IMaquetador` (`INFORMES_MAQUETADOR=local|grpc`), con *deadline*, *retry policy* solo para `UNAVAILABLE`, *circuit breaker* por destino y canales creados después del *fork*; la vista previa síncrona responde el PDF o un 503 con `Retry-After`, y un test compara el texto del PDF de los dos *adapters*. Solo llama quien manda el secreto compartido, y solo llega quien está en la red interna; producción sigue con el *adapter* local hasta tener identidad y cifrado. **56 tests** del maquetador y **52** de `informes/` en verde, 5 contratos de import-linter en el maquetador y 30 en el *backend*.

## ❌ Errores típicos

- **Mandar HTML al servicio** "para no duplicar la plantilla": el contrato pasa a ser una cadena sin tipos, y cualquier cambio de la plantilla viaja sin control.
- **El dinero como `double`** en el `.proto`: 0,1 + 0,2 no es 0,3. Un `Decimal` en texto, o céntimos en un entero.
- **Un `string` sin `optional`** (o un número en vez de un mensaje) para algo que puede no venir: "no viene" y "vacío" (o "0") se vuelven lo mismo.
- **Cambiar el tipo o el número de un campo**, o borrarlo sin `reserved`: rompe a los clientes ya desplegados. Lo para `buf breaking`, si está en el CI.
- **Editar el código generado** a mano: el siguiente `generar.sh` lo pisa, y el CI lo detecta con `git diff`.
- **Una llamada sin *deadline***: con el servicio colgado, el que llama espera para siempre (y sus procesos con él).
- **Reintentar `DEADLINE_EXCEEDED` o `RESOURCE_EXHAUSTED`**: alarga la espera y empeora la saturación. Solo `UNAVAILABLE`, y dentro del *deadline*.
- **Reintentar con un bucle propio encima de la *retry policy***: los intentos se multiplican (3 × 3) y el *deadline* deja de cubrirlos.
- **Contar un `INVALID_ARGUMENT` para el *circuit breaker***: un dato malo de un hogar abre el circuito para todos.
- **Crear el canal al importar el módulo**: con Celery *prefork* o gunicorn, los hijos heredan un canal que no funciona.
- **`ThreadPoolExecutor` para WeasyPrint**: con el GIL, un PDF a la vez. Y un *pool* con *fork* desde un servidor gRPC.
- **Dejar que las llamadas se acumulen** sin `maximum_concurrent_rpcs`: todas esperan, vencen sus *deadlines* y el servidor sigue gastando CPU en PDF que nadie recibe.
- **Comparar el secreto con `==`**: el tiempo de respuesta deja adivinarlo por partes. `hmac.compare_digest`.
- **Pedir el secreto también a la salud**: el *healthcheck* de Docker tendría que conocerlo, o el contenedor nunca estaría `healthy`.
- **Darle un valor por defecto al secreto** "para que arranque": se despliega con el del repositorio. Sin valor por defecto, y rechazado fuera de desarrollo.
- **Usar `grpc.metadata_call_credentials` sin TLS**: la llamada falla con `UNAUTHENTICATED` ("*insufficient security level*"). Sin TLS, un *client interceptor*.
- **Publicar el puerto del maquetador** (`ports`) "para probar con grpcurl": cualquiera en tu red llega a él. `grpcurl` en un contenedor dentro de la red.
- **Congelar la hora con time-machine alrededor de una llamada gRPC**: el *deadline* nace vencido.
- **Creer que la red interna es una identidad**: decide quién llega, no quién es.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada cosa que una empresa hace antes de fiarse de un servicio nuevo: **comprobar con tráfico real** que dice lo mismo que el viejo, **cambiar el contrato** sin romper a nadie y **medir** qué pasa cuando no da abasto.

1. **Modo sombra.** Añade `INFORMES_MAQUETADOR=sombra`: el informe del *worker* sale del *adapter* local (el que vale), y además se pide al maquetador por gRPC y se **compara el texto** de los dos PDF. Una diferencia o un fallo de la sombra se registra (un *log* con solo las líneas distintas y una métrica) y **nunca** llega a quien pidió el PDF. Con un ajuste de muestreo (qué parte de los informes se comparan). ¿Por qué el texto y no los bytes? ¿Por qué en el *worker* y no en la vista previa?
2. **Un campo nuevo sin romper.** Añade al contrato la zona horaria del pie ("Generado el …"): si llega vacía, la del servicio. Comprueba con `buf breaking` que el cambio es compatible y que un cliente que no manda el campo sigue funcionando. Después, prueba tres cambios que **sí** rompen y mira qué dice buf: `idioma` pasa de `string` a `int32`; `trozo` pasa del número 1 al 4; se borra `MovimientoDelInforme.cuenta`. ¿Cómo se borra un campo sin romper?
3. **Load shedding medido.** Escribe `maquetador/scripts/medir_carga.py`: arranca el servidor de verdad en un puerto libre (2 procesos de PDF), lanza 20 llamadas a la vez con un *deadline* de 3 s y PDF de 100 movimientos, y cuenta cuántas terminan bien, cuántas con `RESOURCE_EXHAUSTED` y cuántas con `DEADLINE_EXCEEDED`, con su mediana y su p95, y cuántos PDF hizo el servidor que nadie recibió. Compara `maximum_concurrent_rpcs` = 2, 4 y "sin límite" (1000).

<details>
<summary>Solución</summary>

### 1. Modo sombra

Un *adapter* más de `IMaquetador`, que envuelve a otros dos: el **principal** (el que vale) y la **sombra** (la que se compara). Es un ***decorator***: el *use case* sigue sin enterarse.

```python
# informes/infrastructure/pdf/maquetador_en_sombra.py — modo sombra (ejercicio 1 del módulo 118)
#
# El paso del strangler fig entre «solo el local» y «solo el maquetador»: el PDF que se usa sigue siendo el del
# principal (el local), y el de la sombra (gRPC) se hace también y solo se COMPARA. Así se ve con tráfico real si el
# servicio nuevo dice lo mismo, antes de que nadie dependa de él. Se compara el texto (pypdfium2), no los bytes: cada
# PDF lleva su fecha de creación.
#
# La sombra nunca afecta a quien pidió el PDF: si falla o dice otra cosa, se registra (log y la métrica
# informes.maquetador.sombra, con resultado=igual|distinto|error) y se devuelve el del principal. Es síncrona: tarda lo
# que tarde la sombra, así que el container la pone en el worker (nadie esperando) y no en la vista previa.
import difflib
import logging
import random

import pypdfium2 as pdfium
from opentelemetry import metrics

from informes.application.ports.i_maquetador import IMaquetador
from informes.domain.read_models.datos_del_informe import DatosDelInforme

logger = logging.getLogger(__name__)
comparados = metrics.get_meter("gastos.informes").create_counter(
    "informes.maquetador.sombra", description="PDF del maquetador comparados con los del local, por resultado"
)


def texto(pdf: bytes) -> str:
    documento = pdfium.PdfDocument(pdf)
    try:
        return "\n".join(p.get_textpage().get_text_range() for p in documento)
    finally:
        documento.close()


class MaquetadorEnSombra(IMaquetador):
    def __init__(self, principal: IMaquetador, sombra: IMaquetador, *, muestreo: float = 1.0):
        self.principal, self.sombra, self.muestreo = principal, sombra, muestreo

    def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes:
        pdf = self.principal.pdf(datos, idioma)  # si falla el principal, falla como siempre: la sombra ni se llama
        if random.random() < self.muestreo:  # muestreo < 1: en producción, una parte del tráfico basta
            self._comparar(pdf, datos, idioma)
        return pdf

    def _comparar(self, pdf: bytes, datos: DatosDelInforme, idioma: str | None) -> None:
        try:
            esperado, obtenido = texto(pdf), texto(self.sombra.pdf(datos, idioma))
        except Exception:  # la sombra no puede romper nada: ni un maquetador caído ni un PDF ilegible
            logger.warning("Modo sombra: la sombra ha fallado", exc_info=True)
            comparados.add(1, {"resultado": "error"})
            return
        if esperado == obtenido:
            comparados.add(1, {"resultado": "igual"})
            return
        comparados.add(1, {"resultado": "distinto"})
        diferencia = difflib.unified_diff(esperado.splitlines(), obtenido.splitlines(), "local", "maquetador", n=0)
        # Solo las líneas que cambian, y como mucho 20: el log no debe llevar el informe entero (son datos personales)
        logger.warning("Modo sombra: el PDF del maquetador dice otra cosa\n%s", "\n".join(list(diferencia)[:20]))
```

- **El texto, no los bytes**: cada PDF lleva su fecha de creación. Lo que importa es lo que lee la persona; `pypdfium2` (74) lo extrae.
- **La sombra no puede romper nada**: si el principal falla, falla como siempre (la sombra ni se llama); si falla la sombra, se registra y se devuelve el del principal.
- **El *log* lleva solo lo distinto, y como mucho 20 líneas**: un informe entero en los *logs* serían datos personales.
- **La métrica** `informes.maquetador.sombra` con `resultado=igual|distinto|error` es la que dice, con el tráfico de verdad, cuándo se puede pasar a `grpc`.

En el *composition root*, `sombra` solo donde no hay nadie esperando (es síncrona: tarda lo que tarde la sombra). La vista previa pide `sombra=False` y recibe el local. Y `_grpc()` sale de `maquetador()` para usarlo en los dos sitios (con la zona horaria del ejercicio 2):

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index 7369f7f..6a623dd 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -28,28 +28,39 @@ from informes.infrastructure.database.repositories.informe_query_service_orm imp
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
+from informes.infrastructure.pdf.maquetador_en_sombra import MaquetadorEnSombra
 from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
 
 
 # ── Quién hace el PDF (módulo 118): INFORMES_MAQUETADOR ──
-def maquetador(*, timeout: float | None = None) -> IMaquetador:
-    """local (WeasyPrint aquí) o grpc (el servicio maquetador). `timeout`: el deadline de la llamada por gRPC."""
-    if settings.INFORMES_MAQUETADOR == "local":
+def maquetador(*, timeout: float | None = None, sombra: bool = True) -> IMaquetador:
+    """local (WeasyPrint aquí) o grpc (el servicio maquetador). `timeout`: el deadline de la llamada por gRPC.
+
+    Ejercicio 1: sombra, el local y, de sombra, el de gRPC (se comparan; vale el local). Con `sombra=False` (la vista
+    previa: hay alguien esperando), solo el local."""
+    if settings.INFORMES_MAQUETADOR == "local" or (settings.INFORMES_MAQUETADOR == "sombra" and not sombra):
         return MaquetadorWeasyPrint()
+    if settings.INFORMES_MAQUETADOR == "sombra":
+        return MaquetadorEnSombra(MaquetadorWeasyPrint(), _grpc(timeout), muestreo=settings.MAQUETADOR_SOMBRA_MUESTREO)
     if settings.INFORMES_MAQUETADOR == "grpc":
-        destino = settings.MAQUETADOR_GRPC_DESTINO
-        if not settings.MAQUETADOR_SECRETO:
-            raise ImproperlyConfigured("INFORMES_MAQUETADOR=grpc necesita MAQUETADOR_SECRETO (el del maquetador)")
-        return MaquetadorGrpc(
-            destino,
-            timeout=timeout or settings.MAQUETADOR_GRPC_TIMEOUT,
-            # Uno por destino: un maquetador caído no abre el circuito de otro. 5 fallos seguidos → 30 s sin llamarlo
-            circuito=CircuitBreaker(
-                f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
-            ),
-            secreto=settings.MAQUETADOR_SECRETO,
-        )
-    raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local o grpc")
+        return _grpc(timeout)
+    raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local, grpc o sombra")
+
+
+def _grpc(timeout: float | None) -> MaquetadorGrpc:
+    destino = settings.MAQUETADOR_GRPC_DESTINO
+    if not settings.MAQUETADOR_SECRETO:
+        raise ImproperlyConfigured("INFORMES_MAQUETADOR=grpc necesita MAQUETADOR_SECRETO (el del maquetador)")
+    return MaquetadorGrpc(
+        destino,
+        timeout=timeout or settings.MAQUETADOR_GRPC_TIMEOUT,
+        # Uno por destino: un maquetador caído no abre el circuito de otro. 5 fallos seguidos → 30 s sin llamarlo
+        circuito=CircuitBreaker(
+            f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
+        ),
+        secreto=settings.MAQUETADOR_SECRETO,
+        zona_horaria=settings.TIME_ZONE,  # ejercicio 2 del 118: la misma que usa el adapter local
+    )
 
 
 def pedir_informe() -> IPedirInformeUseCase:
@@ -70,7 +81,7 @@ def generar_informe() -> IGenerarInformeUseCase:
 def ver_vista_previa() -> IVerVistaPreviaUseCase:
     return VerVistaPreviaUseCase(
         datos=DatosDelInformeEnFinanzas(),
-        maquetador=maquetador(timeout=settings.MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA),
+        maquetador=maquetador(timeout=settings.MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA, sombra=False),
         reloj=RelojDjango(),
     )
 
```

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
index 3c58cb1..f4b407c 100644
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -604,6 +604,7 @@ IMPORTACION_DIAS_CONCILIACION = 3  # un gasto manual o de ticket y la fila del b
 # ── Informes: quién hace el PDF (módulo 118) ──
 # local: WeasyPrint en este proceso (módulo 78). grpc: el servicio maquetador (contratos/gastos/maquetador/v1). Es el
 # strangler fig: el mismo port (IMaquetador) con dos adapters, y se cambia de uno a otro sin tocar los use cases.
+# sombra (ejercicio 1): los dos, y se comparan.
 INFORMES_MAQUETADOR = env("INFORMES_MAQUETADOR", default="local")
 MAQUETADOR_GRPC_DESTINO = env("MAQUETADOR_GRPC_DESTINO", default="localhost:50051")
 # El secreto que pide el maquetador (Bearer, en la metadata). Sin valor por defecto: el de desarrollo está en
@@ -612,6 +613,9 @@ MAQUETADOR_SECRETO = env("MAQUETADOR_SECRETO", default="")
 # Deadlines: la vista previa tiene una persona esperando (8 s en total; unos 2 para reunir los datos); el worker, no
 MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA = env.float("MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA", default=6.0)
 MAQUETADOR_GRPC_TIMEOUT = env.float("MAQUETADOR_GRPC_TIMEOUT", default=60.0)
+# Ejercicio 1 del 118, INFORMES_MAQUETADOR=sombra: vale el PDF local y el del maquetador se compara. Qué parte de los
+# informes se comparan (1.0: todos)
+MAQUETADOR_SOMBRA_MUESTREO = env.float("MAQUETADOR_SOMBRA_MUESTREO", default=1.0)
 
 # ── Eventos: outbox → Kafka (módulo 85) ──
 KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="localhost:9092")
```

Los tests: el decorador con una sombra de mentira (igual, distinta, que falla, con muestreo 0) y el *container*.

```python
# informes/tests/infrastructure/pdf/test_maquetador_en_sombra.py
"""Ejercicio 1 del módulo 118: el modo sombra. Vale el PDF del principal; el de la sombra solo se compara."""

import logging
from dataclasses import replace

import pytest

from core.domain.vo.mes import Mes
from informes.application.ports.i_maquetador import IMaquetador
from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.infrastructure import container
from informes.infrastructure.pdf.maquetador_en_sombra import MaquetadorEnSombra, texto
from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
from informes.tests.fakes.datos_del_informe_fake import DatosDelInformeFake

DATOS = DatosDelInformeFake().del_mes(1, Mes(2026, 10))


class Sombra(IMaquetador):
    """La sombra: un PDF de verdad, de los datos que se le pidan (o un fallo)."""

    def __init__(self, hogar: str | None = None, *, falla: Exception | None = None):
        self.hogar, self.falla, self.llamadas = hogar, falla, 0

    def pdf(self, datos, idioma=None):
        self.llamadas += 1
        if self.falla:
            raise self.falla
        return MaquetadorWeasyPrint().pdf(replace(datos, hogar=self.hogar or datos.hogar), idioma)


@pytest.fixture
def principal():
    return MaquetadorWeasyPrint()


def test_si_dicen_lo_mismo_no_hay_nada_que_contar(principal, caplog, time_machine):
    time_machine.move_to("2026-11-01 07:00+01:00", tick=False)  # el pie («Generado el …»), igual en los dos
    sombra = Sombra()
    pdf = MaquetadorEnSombra(principal, sombra).pdf(DATOS)
    assert pdf.startswith(b"%PDF-") and sombra.llamadas == 1
    assert "Modo sombra" not in caplog.text


def test_si_la_sombra_dice_otra_cosa_se_registra_y_vale_el_principal(principal, caplog, time_machine):
    time_machine.move_to("2026-11-01 07:00+01:00", tick=False)
    caplog.set_level(logging.WARNING)

    pdf = MaquetadorEnSombra(principal, Sombra(hogar="Otro hogar")).pdf(DATOS)

    assert "Hogar 1 · Octubre 2026" in texto(pdf)  # el del principal
    assert "el PDF del maquetador dice otra cosa" in caplog.text
    assert "-Hogar 1 · Octubre 2026" in caplog.text and "+Otro hogar · Octubre 2026" in caplog.text  # solo lo distinto


def test_si_la_sombra_falla_no_pasa_nada(principal, caplog):
    sombra = Sombra(falla=MaquetadorNoDisponibleException("localhost:50051: UNAVAILABLE"))
    assert MaquetadorEnSombra(principal, sombra).pdf(DATOS).startswith(b"%PDF-")
    assert "la sombra ha fallado" in caplog.text


def test_con_muestreo_solo_una_parte(principal):
    sombra = Sombra()
    for _ in range(3):
        MaquetadorEnSombra(principal, sombra, muestreo=0.0).pdf(DATOS)
    assert sombra.llamadas == 0


def test_en_el_worker_si_en_la_vista_previa_no(settings):
    settings.INFORMES_MAQUETADOR = "sombra"
    assert isinstance(container.generar_informe().maquetador, MaquetadorEnSombra)
    assert isinstance(container.ver_vista_previa().maquetador, MaquetadorWeasyPrint)  # hay alguien esperando
```

```diff
diff --git a/backend/informes/tests/infrastructure/test_container.py b/backend/informes/tests/infrastructure/test_container.py
index d6b6de3..024147c 100644
--- a/backend/informes/tests/infrastructure/test_container.py
+++ b/backend/informes/tests/infrastructure/test_container.py
@@ -25,7 +25,7 @@ def test_grpc_con_su_destino_su_deadline_y_su_circuito(settings):
 
 def test_otro_valor_no_arranca(settings):
     settings.INFORMES_MAQUETADOR = "rest"
-    with pytest.raises(ValueError, match="local o grpc"):
+    with pytest.raises(ValueError, match="local, grpc o sombra"):
         container.maquetador()
 
 
@@ -39,3 +39,8 @@ def test_grpc_sin_secreto_no_se_monta(settings):
     settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_SECRETO = "grpc", ""
     with pytest.raises(ImproperlyConfigured, match="MAQUETADOR_SECRETO"):
         container.maquetador()
+
+
+def test_ejercicio_2_el_maquetador_recibe_la_zona_horaria_del_proyecto(settings):
+    settings.INFORMES_MAQUETADOR = "grpc"
+    assert container.maquetador().zona_horaria == "Europe/Madrid"  # TIME_ZONE: la del «Generado el …» local
```

Y uno contra el maquetador de verdad, en el archivo de la paridad. La hora del local se fija solo en su *adapter* (`monkeypatch`), no con time-machine: con la hora congelada, la llamada gRPC nacería vencida (§12.3).

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_paridad.py b/backend/informes/tests/infrastructure/grpc/test_paridad.py
index dfccf99..1d1515a 100644
--- a/backend/informes/tests/infrastructure/grpc/test_paridad.py
+++ b/backend/informes/tests/infrastructure/grpc/test_paridad.py
@@ -8,7 +8,9 @@ import os
 import shutil
 import socket
 import subprocess
+from datetime import datetime
 from pathlib import Path
+from zoneinfo import ZoneInfo
 
 import grpc
 import pytest
@@ -19,8 +21,10 @@ from django.core.cache import cache
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
+from informes.infrastructure import container
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
+from informes.infrastructure.pdf import maquetador_weasyprint
 from informes.infrastructure.pdf.maquetador_weasyprint import MaquetadorWeasyPrint
 from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import OCT, texto_pdf
 
@@ -77,3 +81,25 @@ def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_
     assert texto_pdf(remoto) == texto_pdf(local)
     assert "Piso Ruzafa · Octubre 2026" in texto_pdf(remoto) and "1\xa0254,50 €" in texto_pdf(remoto)
     assert "Generado el 1 de noviembre de 2026 a las 07:00." in texto_pdf(remoto)
+
+
+@pytest.mark.django_db
+def test_ejercicio_1_en_sombra_contra_el_maquetador_de_verdad(
+    hogar_con_datos, maquetador_real, settings, caplog, monkeypatch
+):
+    """INFORMES_MAQUETADOR=sombra: el informe del worker sale del local, y el del maquetador se compara sin diferencias.
+
+    La hora del local se fija solo en su adapter, no con time-machine: grpcio calcula el deadline con time.time(), y
+    con la hora congelada en el 1 de noviembre la llamada nacería vencida (DEADLINE_EXCEEDED al momento)."""
+    cache.clear()
+    pie = datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid"))
+    monkeypatch.setattr(maquetador_weasyprint.timezone, "localtime", lambda *a: pie)
+    settings.INFORMES_MAQUETADOR, settings.MAQUETADOR_GRPC_DESTINO = "sombra", maquetador_real
+    hogar, _ = hogar_con_datos
+    sombra = container.generar_informe().maquetador
+    datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
+
+    pdf = sombra.pdf(datos, "es")
+
+    assert "Piso Ruzafa · Octubre 2026" in texto_pdf(pdf)
+    assert "Modo sombra" not in caplog.text  # ni distinto ni error
```

### 2. Un campo nuevo sin romper

El campo, con un **número nuevo** (el 3). Un cliente que no lo conoce no lo manda (y el servidor lo lee vacío); un cliente nuevo contra un servidor viejo tampoco rompe nada (el servidor ignora un campo que no conoce):

```diff
diff --git a/contratos/gastos/maquetador/v1/maquetador.proto b/contratos/gastos/maquetador/v1/maquetador.proto
index e342230..526ef2e 100644
--- a/contratos/gastos/maquetador/v1/maquetador.proto
+++ b/contratos/gastos/maquetador/v1/maquetador.proto
@@ -22,6 +22,10 @@ message MaquetarInformeRequest {
   DatosDelInforme datos = 1;
   // "es" o "en" (BCP 47). Vacío: "es".
   string idioma = 2;
+  // Ejercicio 2 del 118: la zona horaria del «Generado el …» (IANA: "Europe/Madrid"). Vacío: la del maquetador. Un
+  // campo nuevo con un número nuevo: un cliente que no lo conoce no lo manda, y uno nuevo contra un servidor viejo
+  // tampoco rompe nada (el servidor lo ignora). buf breaking: verde.
+  string zona_horaria = 3;
 }
 
 message MaquetarInformeResponse {
```

```bash
sh contratos/generar.sh        # en dev: los dos lados
docker run --rm -v "$PWD:/repo" -w /repo bufbuild/buf:1.75.0 breaking contratos --against '.git#branch=main,subdir=contratos'   # en el Mac
```

Las salidas de buf, con el campo nuevo (verde) y con cada uno de los tres cambios que rompen (las líneas de los mensajes son las del `.proto` de cada prueba):

```text
$ buf lint contratos && buf breaking contratos --against ".git#branch=main,subdir=contratos"
exit=0
--- rojo 1: idioma pasa de string a int32
contratos/gastos/maquetador/v1/maquetador.proto:24:3:Field "2" with name "idioma" on message "MaquetarInformeRequest" changed type from "string" to "int32". See https://developers.google.com/protocol-buffers/docs/proto3#updating for wire compatibility rules and https://developers.google.com/protocol-buffers/docs/proto3#json for JSON compatibility rules.
exit=100
--- rojo 2: trozo pasa del 1 al 4
contratos/gastos/maquetador/v1/maquetador.proto:31:1:Previously present field "1" with name "trozo" on message "MaquetarInformeResponse" was deleted without reserving the name "trozo".
contratos/gastos/maquetador/v1/maquetador.proto:31:1:Previously present field "1" with name "trozo" on message "MaquetarInformeResponse" was deleted without reserving the number "1".
exit=100
--- rojo 3: se borra MovimientoDelInforme.cuenta sin reserved
contratos/gastos/maquetador/v1/maquetador.proto:66:1:Previously present field "3" with name "cuenta" on message "MovimientoDelInforme" was deleted without reserving the name "cuenta".
contratos/gastos/maquetador/v1/maquetador.proto:66:1:Previously present field "3" with name "cuenta" on message "MovimientoDelInforme" was deleted without reserving the number "3".
exit=100
--- y con reserved 3; reserved "cuenta";
exit=0
```

- **Cambiar el tipo** de `idioma` rompe el binario (un `int32` y un `string` no se codifican igual) y el JSON.
- **Renumerar** `trozo` buf lo ve como lo que es: borrar el campo 1 sin reservarlo (y crear un 4). Un cliente viejo mandaría y esperaría el 1.
- **Borrar `cuenta`** sin más deja libres su número y su nombre: un campo futuro podría reutilizar el 3 y un cliente viejo lo leería como `cuenta`. **Con `reserved 3; reserved "cuenta";`, buf da verde.** Ojo: buf comprueba el formato, no el significado; el maquetador dejaría de pintar la cuenta, y eso es una decisión de producto que el contrato no ve.

En el maquetador, la zona es un dato que puede no valer, así que la valida el dominio (una zona que no existe es `INVALID_ARGUMENT`, no un 500):

```python
# maquetador/domain/vo/zona_horaria.py — una zona horaria de la base de datos IANA (ejercicio 2 del módulo 118)
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException


def zona_horaria(nombre: str) -> ZoneInfo:
    """De "Europe/Madrid" a su ZoneInfo; una que no existe es un dato inválido (INVALID_ARGUMENT), no un 500."""
    try:
        return ZoneInfo(nombre)
    except (ZoneInfoNotFoundError, ValueError):  # ValueError: "../x", una ruta en vez de un nombre
        raise DatosInvalidosException(f"Zona horaria {nombre!r}: no es una de la base de datos IANA") from None
```

```diff
diff --git a/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py b/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
index 577de86..66e23bc 100644
--- a/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
+++ b/maquetador/maquetador/application/maquetar_informe_use_case/dtos/maquetar_informe_input_dto.py
@@ -9,3 +9,4 @@ class MaquetarInformeInputDTO(BaseModel):
 
     datos: DatosDelInforme
     idioma: str = ""  # "es", "en"; vacío: español
+    zona_horaria: str = ""  # ejercicio 2: la del «Generado el …» (IANA); vacía, la del servicio
```

```diff
diff --git a/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py b/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
index 4ec68d3..6ae45b0 100644
--- a/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
+++ b/maquetador/maquetador/application/maquetar_informe_use_case/maquetar_informe_use_case.py
@@ -8,6 +8,7 @@ from maquetador.application.maquetar_informe_use_case.i_maquetar_informe_use_cas
 from maquetador.application.ports.i_generador_de_pdf import IGeneradorDePdf
 from maquetador.application.ports.i_reloj import IReloj
 from maquetador.domain.enums.idioma import Idioma
+from maquetador.domain.vo.zona_horaria import zona_horaria
 
 
 class MaquetarInformeUseCase(IMaquetarInformeUseCase):
@@ -18,4 +19,7 @@ class MaquetarInformeUseCase(IMaquetarInformeUseCase):
         idioma = Idioma.desde(entrada.idioma)  # antes de maquetar: un idioma que no hay no gasta ni un segundo de CPU
         # La hora del pie, aquí y no en el generador: la decide el servicio (su reloj y su zona) y el generador sigue
         # siendo una función pura, que da igual en qué proceso se ejecute
-        return PdfOutputDTO(contenido=self.generador.pdf(entrada.datos, idioma, self.reloj.ahora()))
+        generado = self.reloj.ahora()
+        if entrada.zona_horaria:  # ejercicio 2: la pide quien llama (el mismo instante, en otra zona)
+            generado = generado.astimezone(zona_horaria(entrada.zona_horaria))
+        return PdfOutputDTO(contenido=self.generador.pdf(entrada.datos, idioma, generado))
```

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/mensajes.py b/maquetador/maquetador/infrastructure/grpc/mensajes.py
index d28c983..676b125 100644
--- a/maquetador/maquetador/infrastructure/grpc/mensajes.py
+++ b/maquetador/maquetador/infrastructure/grpc/mensajes.py
@@ -44,7 +44,9 @@ def a_entrada(peticion: pb.MaquetarInformeRequest) -> MaquetarInformeInputDTO:
         for m in d.movimientos
     )
     return MaquetarInformeInputDTO(
-        datos=DatosDelInforme(hogar=d.hogar, resumen=resumen, movimientos=movimientos), idioma=peticion.idioma
+        datos=DatosDelInforme(hogar=d.hogar, resumen=resumen, movimientos=movimientos),
+        idioma=peticion.idioma,
+        zona_horaria=peticion.zona_horaria,  # ejercicio 2: un cliente que no conoce el campo manda "" (la del servicio)
     )
 
 
```

El mismo instante, en otra zona (`astimezone`): el reloj sigue siendo el del servicio. En Django, el *adapter* manda `TIME_ZONE` (la que usa el local) y el *mapper* lo pone en la petición:

```diff
diff --git a/backend/informes/infrastructure/grpc/maquetador_grpc.py b/backend/informes/infrastructure/grpc/maquetador_grpc.py
index 5cbcd24..9d6e32e 100644
--- a/backend/informes/infrastructure/grpc/maquetador_grpc.py
+++ b/backend/informes/infrastructure/grpc/maquetador_grpc.py
@@ -84,15 +84,16 @@ canales = Canales()  # el objeto sí al importar: vacío, no abre nada
 
 
 class MaquetadorGrpc(IMaquetador):
-    def __init__(self, destino: str, *, timeout: float, circuito: CircuitBreaker, secreto: str):
+    def __init__(self, destino: str, *, timeout: float, circuito: CircuitBreaker, secreto: str, zona_horaria: str = ""):
         self.destino, self.timeout, self.circuito = destino, timeout, circuito
         self._secreto = secreto  # nunca en un log ni en una excepción
+        self.zona_horaria = zona_horaria  # ejercicio 2: la del «Generado el …» (TIME_ZONE, como el local)
 
     def _cabecera(self) -> str:
         return f"Bearer {self._secreto}"
 
     def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes:
-        peticion = a_peticion(datos, idioma)
+        peticion = a_peticion(datos, idioma, self.zona_horaria)
         try:
             return self.circuito.llamar(self._maquetar, peticion)
         except CircuitoAbiertoException as e:  # falló hace poco: ni se intenta (ni se espera su deadline)
```

```diff
diff --git a/backend/informes/infrastructure/grpc/mensajes.py b/backend/informes/infrastructure/grpc/mensajes.py
index 1fe0062..d1c5446 100644
--- a/backend/informes/infrastructure/grpc/mensajes.py
+++ b/backend/informes/infrastructure/grpc/mensajes.py
@@ -8,7 +8,7 @@ from informes.domain.read_models.datos_del_informe import DatosDelInforme
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 
 
-def a_peticion(datos: DatosDelInforme, idioma: str | None) -> pb.MaquetarInformeRequest:
+def a_peticion(datos: DatosDelInforme, idioma: str | None, zona_horaria: str = "") -> pb.MaquetarInformeRequest:
     r = datos.resumen
     resumen = pb.ResumenDelInforme(
         mes=_fecha(r.mes),
@@ -40,7 +40,9 @@ def a_peticion(datos: DatosDelInforme, idioma: str | None) -> pb.MaquetarInforme
         for m in datos.movimientos
     ]
     return pb.MaquetarInformeRequest(
-        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos), idioma=idioma or ""
+        datos=pb.DatosDelInforme(hogar=datos.hogar, resumen=resumen, movimientos=movimientos),
+        idioma=idioma or "",
+        zona_horaria=zona_horaria,  # ejercicio 2: un maquetador que aún no conoce el campo lo ignora
     )
 
 
```

Los tests: el *use case* con y sin zona (y con una que no existe), el servidor con un cliente que **no** manda el campo, y el mensaje de Django:

```diff
diff --git a/maquetador/tests/application/test_maquetar_informe_use_case.py b/maquetador/tests/application/test_maquetar_informe_use_case.py
index 7fcafd7..d9bc5f2 100644
--- a/maquetador/tests/application/test_maquetar_informe_use_case.py
+++ b/maquetador/tests/application/test_maquetar_informe_use_case.py
@@ -8,6 +8,7 @@ import pytest
 from maquetador.application.maquetar_informe_use_case.dtos.maquetar_informe_input_dto import MaquetarInformeInputDTO
 from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
 from maquetador.domain.enums.idioma import Idioma
+from maquetador.domain.exceptions.datos_invalidos_exception import DatosInvalidosException
 from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoSoportadoException
 from tests.fakes.datos import datos_de_octubre
 from tests.fakes.generador_fake import GeneradorFake
@@ -44,3 +45,17 @@ def test_un_idioma_que_no_hay_ni_llega_al_generador(maquetar, generador):
     with pytest.raises(IdiomaNoSoportadoException):
         maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos_de_octubre(), idioma="fr"))
     assert generador.llamadas == []
+
+
+def test_ejercicio_2_la_hora_del_pie_en_la_zona_que_pide_quien_llama(maquetar, generador):
+    """El mismo instante (las 7:00 de Madrid) en Los Ángeles: aún es el 31 de octubre."""
+    maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos_de_octubre(), zona_horaria="America/Los_Angeles"))
+    generado = generador.llamadas[0][2]
+    assert generado == AHORA and (generado.day, generado.hour, generado.tzname()) == (31, 23, "PDT")
+
+
+@pytest.mark.parametrize("zona", ["Marte/Olympus", "../etc/passwd"])
+def test_ejercicio_2_una_zona_que_no_existe_es_un_dato_invalido(maquetar, generador, zona):
+    with pytest.raises(DatosInvalidosException, match="IANA"):
+        maquetar.ejecutar(MaquetarInformeInputDTO(datos=datos_de_octubre(), zona_horaria=zona))
+    assert generador.llamadas == []
```

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_servidor.py b/maquetador/tests/infrastructure/grpc/test_servidor.py
index a5a73f8..867fa1f 100644
--- a/maquetador/tests/infrastructure/grpc/test_servidor.py
+++ b/maquetador/tests/infrastructure/grpc/test_servidor.py
@@ -202,3 +202,16 @@ async def test_reflection_tambien_pide_el_secreto(arrancar):
     with pytest.raises(grpc.aio.AioRpcError) as e:
         await listar_servicios(canal, metadata=None)
     assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
+
+
+async def test_ejercicio_2_el_campo_nuevo_y_un_cliente_que_no_lo_conoce(arrancar):
+    """zona_horaria (el campo 3): con él, el pie en esa zona; sin él (lo que manda un cliente del contrato anterior),
+    la del servicio. El mismo servidor atiende a los dos."""
+    canal = await arrancar(GeneradorWeasyPrint())
+    p = peticion(datos_de_octubre())
+    p.zona_horaria = "America/Los_Angeles"
+    con_zona, _ = await maquetar(canal, p, timeout=10)
+    sin_zona, _ = await maquetar(canal, peticion(datos_de_octubre()), timeout=10)
+
+    assert "Generado el 31 de octubre de 2026 a las 23:00." in texto_pdf(con_zona)
+    assert "Generado el 1 de noviembre de 2026 a las 07:00." in texto_pdf(sin_zona)
```

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
index faee88b..9ec3728 100644
--- a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
+++ b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
@@ -71,7 +71,7 @@ def test_manda_los_datos_tipados_y_junta_los_trozos(servidor):
     assert adapter(destino).pdf(datos(), "en") == b"%PDF-1.7 de prueba"
 
     (p,) = servicer.peticiones
-    assert p.idioma == "en" and p.datos.hogar == "Casa"
+    assert p.idioma == "en" and p.datos.hogar == "Casa" and p.zona_horaria == ""
     r = p.datos.resumen
     assert (r.mes.anio, r.mes.mes, r.mes.dia) == (2026, 10, 1)
     assert (r.gastos.valor, r.ingresos.valor) == ("1254.50", "2000")  # texto exacto, nunca un double
```

### 3. *Load shedding* medido

```python
# maquetador/scripts/medir_carga.py
"""Ejercicio 3 del módulo 118: load shedding, medido.

    uv run python -m scripts.medir_carga --concurrentes 2      # con load shedding
    uv run python -m scripts.medir_carga --concurrentes 1000   # sin él (todas entran y esperan su turno)

Arranca el servidor de verdad (en un puerto libre, con el pool de procesos y WeasyPrint) y le manda `--llamadas` a la
vez, cada una con su deadline. Cuenta qué código recibe cada una y cuánto tarda, y cuántos PDF llegó a hacer el
servidor: un PDF terminado cuando su llamada ya ha vencido es CPU tirada.
"""

import argparse
import asyncio
import statistics
import threading
import time
from collections import defaultdict

import grpc
from grpc_health.v1 import health_pb2

from maquetador.ajustes import Ajustes
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.infrastructure.clock.reloj_sistema import RelojSistema
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.grpc.servidor import crear_servidor, marcar
from maquetador.infrastructure.pdf.generador_en_procesos import GeneradorEnProcesos

SECRETO = "medir-carga"  # el servidor es de este script: un secreto cualquiera
AUTORIZADO = (("authorization", f"Bearer {SECRETO}"),)
PETICION = pb.MaquetarInformeRequest(
    datos=pb.DatosDelInforme(
        hogar="Casa",
        resumen=pb.ResumenDelInforme(
            mes=pb.Fecha(anio=2026, mes=10, dia=1),
            gastos=pb.Decimal(valor="20.00"),
            ingresos=pb.Decimal(valor="0"),
            balance=pb.Decimal(valor="-20.00"),
        ),
        movimientos=[  # unas páginas: un PDF de unos cientos de ms
            pb.MovimientoDelInforme(
                fecha=pb.Fecha(anio=2026, mes=10, dia=1 + i % 28),
                concepto=f"Compra {i}",
                cuenta="Común",
                importe=pb.Decimal(valor="-1.00"),
                categoria=f"Categoría {i % 10}",
            )
            for i in range(100)
        ],
    )
)


class Contador(GeneradorEnProcesos):
    """El generador del servidor, contando los PDF que termina (los entregue o no)."""

    def __init__(self, procesos):
        super().__init__(procesos)
        self.hechos, self._lock = 0, threading.Lock()

    def pdf(self, *args):
        contenido = super().pdf(*args)
        with self._lock:
            self.hechos += 1
        return contenido


async def una(stub, deadline) -> tuple[str, float]:
    inicio = time.monotonic()
    try:
        async for _ in stub.MaquetarInforme(PETICION, timeout=deadline, metadata=AUTORIZADO):
            pass
        codigo = "OK"
    except grpc.aio.AioRpcError as e:
        codigo = e.code().name
    return codigo, time.monotonic() - inicio


async def medir(a: argparse.Namespace) -> None:
    generador = Contador(a.procesos)
    generador.calentar()
    ajustes = Ajustes(  # _env_file=None: sin leer maquetador/.env
        _env_file=None,
        direccion="127.0.0.1:0",
        concurrentes=a.concurrentes,
        procesos=a.procesos,
        secreto=SECRETO,
        entorno="desarrollo",
    )
    servidor, salud, puerto = crear_servidor(
        ajustes, lambda: MaquetarInformeUseCase(generador=generador, reloj=RelojSistema(ajustes.zona_horaria))
    )
    await servidor.start()
    await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
    async with grpc.aio.insecure_channel(f"127.0.0.1:{puerto}") as canal:
        stub = pb_grpc.MaquetadorServiceStub(canal)
        _, solo = await una(stub, 30)  # lo que tarda uno, sin nadie más
        generador.hechos = 0
        inicio = time.monotonic()
        resultados = await asyncio.gather(*(una(stub, a.deadline) for _ in range(a.llamadas)))
        total = time.monotonic() - inicio
        await asyncio.sleep(a.deadline)  # lo que el servidor sigue maquetando cuando ya nadie espera
    await servidor.stop(None)
    generador.cerrar()

    por_codigo = defaultdict(list)
    for codigo, segundos in resultados:
        por_codigo[codigo].append(segundos)
    print(
        f"concurrentes={a.concurrentes} procesos={a.procesos} llamadas={a.llamadas} deadline={a.deadline:g} s "
        f"(un PDF solo: {solo:.2f} s; todas: {total:.2f} s)"
    )
    for codigo, tiempos in sorted(por_codigo.items()):
        p95 = statistics.quantiles(tiempos, n=20, method="inclusive")[-1] if len(tiempos) > 1 else tiempos[0]
        print(f"  {codigo:<20} {len(tiempos):>3}   mediana {statistics.median(tiempos):5.2f} s   p95 {p95:5.2f} s")
    hechos, entregados = generador.hechos, len(por_codigo["OK"])
    print(f"  PDF hechos por el servidor: {hechos} (entregados: {entregados}; tirados: {hechos - entregados})")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--concurrentes", type=int, default=2)
    p.add_argument("--procesos", type=int, default=2)
    p.add_argument("--llamadas", type=int, default=20)
    p.add_argument("--deadline", type=float, default=3.0)
    asyncio.run(medir(p.parse_args()))
```

```bash
cd maquetador && uv run python -m scripts.medir_carga --concurrentes 2
```

En una máquina de 2 CPU (una ejecución por caso; los números variarán en la tuya):

```text
$ uv run python -m scripts.medir_carga --concurrentes 2
concurrentes=2 procesos=2 llamadas=20 deadline=3 s (un PDF solo: 1.17 s; todas: 1.10 s)
  OK                     2   mediana  1.06 s   p95  1.10 s
  RESOURCE_EXHAUSTED    18   mediana  0.02 s   p95  0.02 s
  PDF hechos por el servidor: 2 (entregados: 2; tirados: 0)
$ uv run python -m scripts.medir_carga --concurrentes 4
concurrentes=4 procesos=2 llamadas=20 deadline=3 s (un PDF solo: 1.10 s; todas: 2.17 s)
  OK                     4   mediana  1.63 s   p95  2.16 s
  RESOURCE_EXHAUSTED    16   mediana  0.02 s   p95  0.02 s
  PDF hechos por el servidor: 4 (entregados: 4; tirados: 0)
$ uv run python -m scripts.medir_carga --concurrentes 1000
concurrentes=1000 procesos=2 llamadas=20 deadline=3 s (un PDF solo: 1.00 s; todas: 3.00 s)
  DEADLINE_EXCEEDED     16   mediana  3.00 s   p95  3.00 s
  OK                     4   mediana  1.73 s   p95  2.25 s
  PDF hechos por el servidor: 10 (entregados: 4; tirados: 6)
```

- **Con el límite en 2 o en 4**, las que caben terminan (2 y 4 PDF) y las demás reciben `RESOURCE_EXHAUSTED` en unos **20 ms**. Ningún PDF se tira: todo lo que el servidor hace, alguien lo recibe.
- **Sin límite**, salen los **mismos 4 PDF útiles**, pero 16 llamadas esperan los **3 s enteros** para acabar en `DEADLINE_EXCEEDED`, y el servidor hace **10 PDF, de los que tira 6**: CPU gastada en respuestas que nadie espera, quitada a las que sí.
- Con 4 en vez de 2, más PDF por ronda, pero cada uno tarda más (1,63 s de mediana frente a 1,06): con 2 procesos, 4 llamadas hacen cola en el *pool*. El límite se ajusta a la CPU que hay, y lo que sobra se rechaza **en la puerta**, que es lo barato. El que recibe el `RESOURCE_EXHAUSTED` decide: la vista previa responde 503 y remite al camino del 202; el *worker* reintenta un minuto después.

Con los tres ejercicios, `uv run pytest` en el maquetador da **60 passed** y `uv run pytest informes` en Django, **59 passed**; `buf breaking` contra el `118` sigue en verde.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How do your services authenticate to each other?" (¿Cómo se autentican tus servicios entre sí?)</summary>

**In English:** First, I don't treat the network as an identity: being inside a private network says nothing about who you are, so every call carries proof of the caller, on top of network isolation. Which proof depends on the case: a user's JWT forwarded to a service that validates it against the JWKS; a request signed with HMAC over the timestamp, method, path and body, like Stripe or GitHub webhooks, which I used from a Lambda to the API; or OAuth 2.0 client credentials, where a service gets a token with its own identity, which I used for a queue monitor. For the PDF service I started with the simplest layer that's still correct: it sits on an internal Docker network, with no published ports and no internet access, and every gRPC call carries a shared secret in the metadata, which a server interceptor compares in constant time; only the health check is open, so Docker can probe it. And I'm explicit about its limits: the secret is static, it's the same for every caller, rotating it means changing both sides at once, and without TLS it travels in plain text. That's why production still renders the PDF in-process. The proper answer for production is a short-lived service token per audience and mutual TLS.

**En castellano:** la frase que más se valora es "la red no es una identidad" (*defense in depth*). Y saber decir los límites de lo que se ha hecho: el secreto compartido de este módulo es estático, igual para todos y viaja en claro sin TLS; por eso no va a producción. La respuesta completa (JWT de servicio, mTLS y *token exchange*), en el 119.
</details>

<details>
<summary>"Synchronous or asynchronous communication: when would you use each?" (Síncrona o asíncrona: ¿cuándo usarías cada una?)</summary>

**In English:** Synchronous, REST or gRPC, when the caller needs the answer now, typically because a user is waiting: it's simple and consistent, but it creates temporal coupling, so the caller fails or slows down with the dependency, and every call needs a deadline, careful retries and a circuit breaker. Asynchronous messaging when the work can wait or I need to absorb bursts: the broker keeps the message if the consumer is down. There are two kinds: a point-to-point queue, like RabbitMQ or SQS, for commands, where one consumer does the job; and event streaming, like Kafka, for facts that several consumers can read at their own pace and replay. The price is eventual consistency, at-least-once delivery, so idempotent consumers, and one more piece to operate. Most systems use both: in my project the report preview is a synchronous gRPC call because someone is waiting, while the monthly reports for every household go through a queue.

**En castellano:** el matiz que distingue una buena respuesta es separar cola (comandos, un consumidor) y *pub/sub* (eventos, cada grupo). Y que "asíncrono" no es "más rápido": es "no dependo de que el otro esté ahora".
</details>

<details>
<summary>"REST or gRPC? Why did you choose gRPC for that service?" (¿REST o gRPC? ¿Por qué gRPC para ese servicio?)</summary>

**In English:** REST with JSON is the default for public and browser-facing APIs: universal tooling, easy to debug with curl, cacheable. gRPC fits internal service-to-service calls: the `.proto` file is the contract and the client and server code is generated from it, messages are binary Protobuf, it runs on HTTP/2 with streaming, and deadlines propagate, so the server knows how much time the caller has left. I chose it for the PDF service because the traffic is internal, the contract is strongly typed and versioned with `buf breaking` in CI, the result is a large binary that streams in chunks without base64, and the server uses the deadline to refuse work it can't finish in time. The trade-offs: browsers need gRPC-Web, debugging needs grpcurl, and load balancing must be request-aware because connections are long-lived.

**En castellano:** no es "gRPC es más rápido": es contrato fuerte, *streaming* y *deadlines*. Y los dos son síncronos.
</details>

<details>
<summary>"When would you split a service out of a monolith?" (¿Cuándo separarías un servicio del monolito?)</summary>

**In English:** Monolith first, and only split with a concrete reason: a part that scales differently, like a burst of PDF generation on the first day of the month; system dependencies the rest doesn't need, like Pango and fonts for WeasyPrint, which also enlarge the main image's attack surface; a separate team or release cadence; or security isolation, since HTML-to-PDF is a classic SSRF target and a separate container has no database credentials. Without a reason like that, you pay for network latency, partial failures, versioned contracts and more to deploy and monitor. I'd also do it incrementally with the strangler fig pattern: a second adapter behind the same port, a setting to switch, shadow mode to compare outputs with real traffic, and only then retire the old path. And to be honest, for my project's scale it wasn't necessary: I did it to learn the professional way.

**En castellano:** la honestidad ("mi app no lo necesitaba") suma en una entrevista: demuestra criterio, no solo técnica.
</details>

<details>
<summary>"Would you use Celery to communicate between services?" (¿Usarías Celery para comunicar servicios?)</summary>

**In English:** No. Celery is great inside one service, where the web process and the workers share the same code and deploy together. Between services it couples them: the message is Celery's own format, it carries the name of a function in the other team's code, both sides need Python, Celery and compatible versions, and there's no schema to validate or version, so renaming a task breaks the other service silently. Between services I publish messages with their own contract, Protobuf or JSON Schema described with AsyncAPI, using the broker's client library directly, and each service can still use Celery internally.

**En castellano:** el argumento clave es "eso es compartir código, no comunicar servicios".
</details>

<details>
<summary>"How do you handle timeouts and retries in gRPC?" (¿Cómo gestionas <i>timeouts</i> y reintentos en gRPC?)</summary>

**In English:** Every call has a deadline, which travels with the request in the `grpc-timeout` header and covers the whole call, retries included. The server reads the time remaining and refuses to start if it can't finish: my PDF service returns `DEADLINE_EXCEEDED` if less than two seconds are left. Retries are configured in the channel's service config, not in a loop of mine: only `UNAVAILABLE`, which usually means the call never started, and retrying is safe here because rendering a PDF is idempotent; three attempts, with exponential backoff and jitter. I don't retry `DEADLINE_EXCEEDED`, because the time is gone, or `RESOURCE_EXHAUSTED`, because the server is telling me it's full. And gRPC stops retrying once the call is committed, when response headers arrive, so a half-received stream is never duplicated.

**En castellano:** el error típico es poner un bucle de reintentos encima de la *retry policy*: los intentos se multiplican y el *deadline* deja de cubrirlos.
</details>

<details>
<summary>"What's a circuit breaker, and how is it different from retries?" (¿Qué es un <i>circuit breaker</i> y en qué se diferencia de los reintentos?)</summary>

**In English:** Retries handle a single transient failure: try again, briefly. A circuit breaker handles a dependency that's down: after a number of consecutive failures it opens and, for a cooldown period, calls fail immediately without touching the dependency; then it lets one trial call through, and closes again if it succeeds. Without it, every request waits for the full timeout against a dead service and ties up workers. Two details matter: it should only count failures that mean "the service isn't there", not a bad request from one user, which would open it for everyone; and in a multi-process app its state should be shared, in my case in Redis, one breaker per destination.

**En castellano:** en Gastos, el *breaker* del 74 con `cuentan`: `UNAVAILABLE`, `DEADLINE_EXCEEDED` y `RESOURCE_EXHAUSTED` cuentan; `INVALID_ARGUMENT` no.
</details>

<details>
<summary>"What are bulkheads and load shedding?" (¿Qué son <i>bulkhead</i> y <i>load shedding</i>?)</summary>

**In English:** A bulkhead isolates resources so one overloaded part can't sink the rest, like watertight compartments in a ship: separate pools, queues or containers with their own limits. Load shedding is rejecting work you can't handle, quickly and at the door, instead of queueing it until it times out. In my PDF service the server caps concurrent calls, and the next one gets `RESOURCE_EXHAUSTED` in about twenty milliseconds. I measured it: without the cap, twenty concurrent calls produced the same four useful PDFs, but sixteen callers waited the full three seconds for nothing and the server wasted CPU on six PDFs nobody received. With the cap, nothing was wasted and the caller could decide: the preview answers 503 and points to the asynchronous path.

**En castellano:** una cola sin fondo no es "aguantar más carga": es repartir el fallo entre todos.
</details>

<details>
<summary>"How do you evolve a Protobuf contract without breaking clients?" (¿Cómo cambias un contrato Protobuf sin romper a los clientes?)</summary>

**In English:** New fields get new numbers and are optional for anyone who doesn't know them: old clients don't send them and old servers ignore them. You never change a field's type or number, and when you remove a field you reserve both its number and its name so nobody reuses them. An incompatible change is a new package version, `v2`, served alongside `v1` until clients migrate. I enforce it in CI with `buf lint` and `buf breaking` against the base branch, using the `WIRE_JSON` category, which catches what breaks deployed clients in both binary and JSON. And I keep in mind that buf checks the format, not the meaning: a reserved field is wire-compatible, but the feature it carried is gone.

**En castellano:** el ejercicio 2 tiene las tres salidas en rojo de buf: cambiar un tipo, renumerar y borrar sin `reserved`.
</details>

<details>
<summary>"Is gRPC safe to use with Celery prefork or gunicorn?" (¿Se puede usar gRPC con Celery <i>prefork</i> o gunicorn?)</summary>

**In English:** Yes, if you create the channels after the fork. A gRPC channel holds threads, sockets and C-core state, and a channel created in the parent isn't usable in the forked children: I reproduced hangs and `UNAVAILABLE` errors with an inherited channel that was in use, and the fork-support environment variable didn't fix that case. So I keep one channel per destination per process, created lazily and keyed by the process id, and nothing is opened at import time. On the server side, I parallelise CPU-bound work with a process pool started with `spawn`, not fork, because forking a gRPC server isn't supported.

**En castellano:** el detalle que convence es haberlo comprobado (§15), no solo haberlo leído.
</details>

<details>
<summary>"What's the strangler fig pattern?" (¿Qué es el patrón <i>strangler fig</i>?)</summary>

**In English:** It's replacing part of a system incrementally instead of with a big-bang cutover. The new implementation lives next to the old one behind the same seam, and traffic moves gradually: a setting chooses which one serves, a shadow mode calls both and compares the results without affecting users, and the old path is retired only when nothing depends on it. Every step is deployable and reversible. In my project the seam was a hexagonal port, `IMaquetador`: the use case didn't change at all, I added a gRPC adapter next to the local one, compared the text of both PDFs in a test and in shadow mode, and production stays on the local adapter until the service has proper identity and encryption.

**En castellano:** la costura ya estaba hecha por la arquitectura hexagonal; es el mejor argumento a favor de los *ports*.
</details>
