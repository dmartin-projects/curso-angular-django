# 124 · Microservicios (VII): observabilidad, E2E y producción entre servicios

> **Parte 9 · Microservicios.** Se lee después del 123 y es el último módulo de la Parte. El §0 del 118 abrió la Parte con **el mapa**; este la cierra: lo que hace falta para **operar** varios servicios (ver por dónde pasa cada petición, saber cuándo algo va mal antes que la persona que lo usa, probar los caminos de punta a punta y desplegarlos), el mapa completo de comunicación e identidad como resumen para estudiar, el patrón **BFF** (*Backend for Frontend*) que dejó anunciado el 123 y la batería final de preguntas de entrevista de toda la Parte.
>
> **Objetivo:** que cualquier petición o informe se pueda seguir de un servicio a otro y que cada camino diga cómo va. **Trazas distribuidas** de punta a punta en los cinco caminos (gRPC, REST M2M, REST OBO, RabbitMQ y Kafka): el `traceparent` de W3C viaja en la *metadata* de gRPC, en las cabeceras HTTP, guardado con el mensaje en el *outbox* y en las cabeceras AMQP y de Kafka, y las respuestas del maquetador cierran la traza del encargo; la identidad de quien llama va en el *span*, nunca el *token*. **Logs correlacionados** en JSON con los mismos campos en los tres servicios: `trace_id` y `span_id` en los tres, y `trabajo_id` (que une las trazas de un informe) en Django y el maquetador, que son los que atienden encargos. **Métricas RED** (*rate, errors, duration*) con la misma convención en los tres (`gastos.camino.cliente.duracion`, `gastos.camino.servidor.duracion`) y el estado de los *circuit breakers* (`gastos.circuito.abierto`). En **Grafana**, el panel «Gastos · servicios» y el grupo de alertas `gastos-caminos`, que avisan de **síntomas**. Un **E2E** (*end-to-end*) entre servicios con la seguridad de producción (`compose.test.yaml` y `e2e-servicios/`), que comprueba cada camino **y su traza entera**, con su *job* en el CI. El ***runbook*** del primer despliegue de la Parte 9, las rotaciones y qué hacer con cada alerta; la **memoria medida** y el coste. Y un **BFF** pequeño y ejecutable en `docs/ejemplos/bff/` que demuestra con `curl` que el navegador no tiene ningún *token*.
>
> **El código de referencia** está en los *commits* `124` (`c46a77f`) y `124 ejercicios` (`cf8be9e`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* se generan sobre ese repo, que también tiene las Partes 7 y 8 y los ejercicios de los módulos anteriores: si no hiciste alguno de esos ejercicios, alguna línea de contexto (el `TokenLigado` del ejercicio 1 del 120 entre los *interceptors* del maquetador, la firma de los encargos del ejercicio 1 del 122 en el consumidor del maquetador y en el *runbook*) no estará en tu archivo. Lo mismo con los apartados de rotación del *runbook* a los que remite su tabla de rotaciones (§7.1): «Rotar la clave de los ID tokens», «Rotar la clave de gastos-backend», «Cambiar de CA sin cortes» y «Kafka: rotar una contraseña sin cortes» son de los ejercicios 2 del 90, 119, 120 y 121, y la tabla lo dice en cada fila. Lo que añades son las líneas con `+`.
>
> **Módulos que se aplican:** 35 (dónde vive cada *token* de la SPA), 66 (el CI), 74 (el *circuit breaker* en Redis), 84 (OpenTelemetry, el *collector*, Tempo, Loki, Prometheus y Grafana, el *tail sampling*), 85 (Kafka, el *outbox* con su `traceparent` y estadísticas), 86 (el despliegue, SSM y el *runbook*), 89 (estadísticas hexagonal), 90 (el *authorization server*) y todos los de la Parte: 118 (gRPC), 119 (*client credentials* y `private_key_jwt`), 120 (mTLS), 121 (Kafka con SCRAM y ACLs), 122 (comandos por RabbitMQ) y 123 (*token exchange*).
>
> **Documentación oficial:** [W3C *Trace Context*](https://www.w3.org/TR/trace-context/) · [OpenTelemetry: *context propagation*](https://opentelemetry.io/docs/concepts/context-propagation/) · [OpenTelemetry: *sampling*](https://opentelemetry.io/docs/concepts/sampling/) · [*Semantic conventions*: *messaging spans*](https://opentelemetry.io/docs/specs/semconv/messaging/messaging-spans/) y [RPC](https://opentelemetry.io/docs/specs/semconv/rpc/rpc-spans/) · [El *connector* `service_graph` del *collector*](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/connector/servicegraphconnector) · [Tom Wilkie: *The RED Method*](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/) · [Brendan Gregg: *The USE Method*](https://www.brendangregg.com/usemethod.html) · [Google SRE: *Monitoring Distributed Systems*](https://sre.google/sre-book/monitoring-distributed-systems/) · [Martin Fowler: *The Practical Test Pyramid*](https://martinfowler.com/articles/practical-test-pyramid.html) · [Pact](https://docs.pact.io/) · [RFC 10017 (BCP 212): *OAuth 2.0 for Browser-Based Applications*](https://www.rfc-editor.org/rfc/rfc10017) (§6.1 el BFF) · [RFC 9700: *OAuth 2.0 Security Best Current Practice*](https://www.rfc-editor.org/rfc/rfc9700) · [OWASP: *CSRF Prevention Cheat Sheet*](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) · [MDN: `Set-Cookie`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos veinte minutos en dos partes. La primera es lo nuevo de este módulo: por qué con varios servicios la observabilidad deja de ser opcional, cómo viaja una traza por cada camino, logs que se pueden cruzar, RED frente a USE, alertas que sirven, el coste del muestreo y la pirámide de tests entre servicios. La segunda cierra la Parte 9: **el mapa completo** de comunicación e identidad de Gastos, en tablas pensadas para repasar antes de una entrevista. El BFF tiene su propia sección (§8).

### El problema, con un ejemplo que ya conoces

El día 1 a las 7:00, Beat encarga el informe de octubre de cada hogar. A las 9:00, Ana escribe: "no me ha llegado el informe". En el monolito del 83 mirarías un *log*. En la Gastos de la Parte 9, ese informe ha pasado por **cinco procesos** de tres servicios (seis si lo pide Ana desde la web: el `gastos-web` que encola la tarea, como en la figura de más abajo):

1. el *worker* de Celery (`gastos-worker`) reúne los datos del mes y pide la sección de estadísticas al *endpoint* interno (REST M2M, 119);
2. `estadisticas-interno` la calcula y contesta;
3. el *worker* guarda el encargo en el *outbox* (122);
4. el *relay* (`gastos-relay`) lo publica en `maquetador.encargos`, segundos después y en otro proceso;
5. `maquetador-cola` hace el PDF, lo sube con la URL prefirmada y publica la respuesta;
6. `gastos-informes-respuestas` la recibe, guarda el PDF y avisa a Ana.

Cualquiera de ellos puede haber fallado, o ido lento, o haberse quedado esperando a otro. Sin nada más:

- **Un *log* por proceso, cada uno en su sitio** y con su formato, sin nada que diga qué líneas son de **este** informe. Buscas por la hora y por el hogar, y rezas.
- **No sabes qué camino va mal en general**: ¿es solo el informe de Ana o fallan el 10 % de los encargos desde ayer? ¿Va lenta la maquetación o la cola está llena?
- **Te enteras por Ana.** Lo que tenía que avisarte (una alerta) no existe, o existe para cosas que no le importan a nadie ("CPU al 80 %").
- **No sabes si los caminos funcionan juntos** hasta producción: cada servicio pasa sus tests, pero ningún test ha comprobado que el *worker*, con su certificado, su *token* y su usuario de RabbitMQ, consigue que el maquetador le conteste.

Con un solo proceso, la observabilidad es una comodidad. **Con varios, es la única forma de saber qué pasa**: el fallo puede estar en la frontera entre dos servicios, donde ningún *log* de un lado lo ve entero. Cada pieza del módulo resuelve una parte:

- **Trazas distribuidas** (*distributed tracing*): una petición o un informe es **una traza** con un *span* por cada paso, en todos los servicios (§2).
- **Logs correlacionados**: cada línea lleva el `trace_id` de su traza y, en Django y el maquetador, el `trabajo_id` del informe, con los mismos nombres de campo en los tres servicios (§3).
- **Métricas RED por camino** y el estado de los *circuit breakers*: cuántas llamadas, cuántas fallan y cuánto tardan, en cada camino (§4).
- **Un panel y alertas de síntomas** en Grafana (§5).
- **Un E2E de los caminos** con la seguridad de producción, que comprueba también que la traza llega entera (§6).
- **El *runbook***: el primer despliegue, las rotaciones y qué hacer con cada alerta; y la memoria medida (§7).

### Trazas distribuidas: *trace*, *span* y contexto

Tres palabras, y con ellas se entiende todo lo demás:

- Una ***trace*** es todo lo que pasó por una petición o un trabajo: un árbol identificado por un `trace_id` (16 bytes, 32 caracteres hexadecimales).
- Un ***span*** es un paso de ese árbol: un nombre, un principio y un fin, atributos, un estado y **su padre** (el *span* del que cuelga). Tiene su `span_id` (8 bytes). El *span* sin padre es la **raíz**.
- El **contexto** es lo mínimo que hay que pasar a otro proceso para que continúe la misma traza: el `trace_id` y el `span_id` del *span* en curso (que será el padre del siguiente), y si se está muestreando.

Ese contexto viaja en un formato estándar, la cabecera **`traceparent`** de **W3C *Trace Context***:

```text
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
             │  │                                │                └─ flags: 01 = sampled (se guarda)
             │  │                                └─ parent-id: el span_id del que llama
             │  └─ trace-id: el de toda la traza
             └─ versión
```

Quien llama la **inyecta** (`propagate.inject`) y quien recibe la **extrae** (`propagate.extract`) y abre su *span* como hijo. Es lo mismo en HTTP que en un mensaje: lo único que cambia es **dónde** viaja. Junto a ella puede ir `tracestate` (datos del proveedor de trazas), que Gastos no usa.

Cuatro tipos de *span* (`SpanKind`) importan entre servicios, y por parejas: **CLIENT** (quien llama) con **SERVER** (quien atiende), y **PRODUCER** (quien publica un mensaje) con **CONSUMER** (quien lo procesa). Una traza bien hecha tiene, en cada frontera, el par completo: el CLIENT o el PRODUCER de un lado y, colgando de él, el SERVER o el CONSUMER del otro.

### Cómo viaja el contexto por cada camino de Gastos

![Una traza que cruza seis procesos: el informe pedido por la cola. La petición de gastos-web encola la tarea de Celery; la tarea del worker pide estadísticas (rest-m2m) con el traceparent en la cabecera HTTP, estadisticas-interno contesta con client_id y act como atributos, y la tarea guarda el encargo en el outbox con el traceparent en la fila. El relay publica después, en otro proceso, como hijo de la tarea; maquetador-cola procesa el encargo con el traceparent de las cabeceras AMQP y publica la respuesta con su propio traceparent, y gastos-informes-respuestas la procesa como su hija](img/124-traza.svg)

| Camino | Dónde viaja el contexto | Quién lo pone | Quién lo lee |
|---|---|---|---|
| **gRPC** (vista previa → maquetador) | En la *metadata* de la llamada (`traceparent`) | El *interceptor* de cliente de la instrumentación de gRPC (Django, 118) | El *interceptor* de servidor del maquetador (`aio_server_interceptor`) |
| **REST** (Django → estadísticas, M2M u OBO) | En la cabecera HTTP `traceparent` | La instrumentación de httpx (`HTTPXClientInstrumentor`, 84) | La de FastAPI en el interno |
| **Celery** (web → *worker*) | En las cabeceras del mensaje de la tarea | La instrumentación de Celery (84) | La misma, en el *worker* |
| **AMQP** (*relay* → maquetador) | **Guardado en la fila del *outbox*** con el encargo; después, en las cabeceras del mensaje | El *use case* (en la misma transacción) y el *relay*, que abre `publish maquetador.encargos` como hijo de ese contexto | El consumidor del maquetador |
| **AMQP** (maquetador → Django, la respuesta) | En las cabeceras de la respuesta | El maquetador, desde su *span* `publish gastos.informes.respuestas` (este módulo) | El consumidor de respuestas de Django (este módulo) |
| **Kafka** (*relay* → estadísticas) | Guardado en el *outbox*; después, en las cabeceras del evento | El *use case* y el *relay* (85) | El consumidor de estadísticas (85) |

Lo que hay que entender de la tabla:

- **Con un *outbox*, el contexto se guarda con el mensaje.** El *relay* publica segundos después, en otro proceso, cuando la petición o la tarea ya terminó: si el contexto no estuviera en la fila, el *relay* empezaría una traza nueva y el encargo quedaría huérfano. Por eso `EventoPendiente` tiene su columna `traceparent` desde el 85 y el 122 la reutiliza.
- **Un hijo puede empezar cuando su padre ya acabó.** El *span* de publicación del *relay* empieza cuando la tarea ya terminó: en la cascada de Tempo se ve un hueco. Es lo normal en lo asíncrono; lo que importa es que cuelgue de quien lo encargó.
- **Cada publicación, su propio *span* PRODUCER.** Lo que viaja en las cabeceras es el contexto del *span* de **publicación**, no el del proceso que la hace: así la arista productor → consumidor existe y el *service graph* la ve (§0, más abajo, y el ejercicio 3).
- **Hijo o *link*.** Las convenciones de OpenTelemetry para *messaging* permiten dos formas de unir un mensaje con quien lo publicó: como **padre** o como ***span link*** (una referencia a otra traza). Gastos usa padre porque cada mensaje lo procesa un consumidor y una vez; un *link* encaja mejor cuando un proceso trata un lote de mensajes de trazas distintas, o cuando una traza que dura horas sería ilegible.
- **Casi todo estaba puesto**: las instrumentaciones de gRPC, httpx, FastAPI y Celery (84, 118) y el `traceparent` del *outbox* (85, 122). Lo que añade este módulo son los **dos extremos de la respuesta** del maquetador, un *span* que agrupa los intentos a estadísticas con su camino, y la identidad en el *span* del interno (§2).

> **La identidad va en el *span*; el *token*, nunca.** Un atributo de traza se guarda semanas en Tempo y lo lee cualquiera con acceso a Grafana: un *bearer token* ahí es una credencial publicada. Lo que sí sirve, y es inofensivo, es **quién** llamaba: `gastos.identidad.client_id`, si era en nombre de alguien y la cadena de `act`. Los tests lo comprueban en los tres servicios.

### Logs correlacionados: `trace_id` no es `trabajo_id`

Una traza es **una ejecución**. Un informe puede cruzar varias: el encargo del día 1, el reenvío del barrido de Beat cinco minutos después (otra ejecución, otra traza) y la respuesta que llega al final. Lo que une todas es un ***correlation id*** de negocio: el `trabajo_id` (el `correlation_id` de los mensajes de la cola, 122).

| | `trace_id` | `trabajo_id` (*correlation id*) |
|---|---|---|
| Qué identifica | Una ejecución: una petición, una tarea, un mensaje y lo que cuelga de ellos | Un trabajo de negocio: el informe de octubre del hogar 3 |
| Cuánto dura | Lo que tarde esa ejecución | Días: sobrevive a reintentos, barridos y reinicios |
| Quién lo crea | OpenTelemetry, al abrir la raíz | El *use case* que encarga |
| Dónde va | En el contexto (`traceparent`), en cada *span* y en cada línea de *log* | En el mensaje (`correlation_id`), en los atributos del *span* (`messaging.message.conversation_id`) y en cada línea de *log* |
| Para qué | "¿Por dónde pasó **esta** petición y cuánto tardó cada paso?" | "¿Qué le pasó a **este** informe, de principio a fin?" |

¿Y el `request_id` del 30? Sigue en los *logs* de Django, y une las líneas de una operación **dentro de Django** (la petición y las tareas de Celery que encarga). El `trace_id` hace lo mismo y además cruza a los otros servicios; el `trabajo_id` va más allá de una ejecución y une varias trazas.

Para cruzarlos hace falta que los tres servicios escriban sus *logs* **igual**: JSON, una línea por evento, con los mismos nombres de campo (`asctime`, `levelname`, `name`, `trace_id`, `span_id`, `trabajo_id`, `message`; estadísticas, sin `trabajo_id`, porque no atiende encargos). Así, en Loki, una sola consulta (`| trabajo_id = "…"`) encuentra las líneas de Django y del maquetador, y de una línea se salta a su traza en Tempo.

🔎 **Un detalle que condiciona cómo se escribe**: los atributos que un `logging.Filter` deja en el registro **viajan también como atributos del *log* de OTLP**. El *log* de OTLP ya lleva su `trace_id` y su `span_id`, y un atributo con el mismo nombre los pisaría en Loki. Por eso Django los guarda en el registro como `traza` y `span` (y el JSON los renombra), y el maquetador y estadísticas los calculan en el formateador, sin dejarlos en el registro (§3).

### Métricas: RED frente a USE

Las trazas cuentan **una** petición; las métricas, **todas**. Hay dos métodos clásicos para decidir qué medir, y miran cosas distintas:

| | **RED** (Tom Wilkie) | **USE** (Brendan Gregg) |
|---|---|---|
| Para qué | **Servicios**: lo que ve quien llama | **Recursos**: CPU, memoria, disco, red, un *pool* de conexiones |
| Qué mide | ***Rate*** (peticiones por segundo), ***Errors*** (cuántas fallan), ***Duration*** (cuánto tardan: percentiles) | ***Utilization*** (cuánto tiempo está ocupado), ***Saturation*** (cuánto trabajo espera), ***Errors*** |
| Pregunta que contesta | "¿Mis usuarios (o mis servicios clientes) están bien atendidos?" | "¿Por qué va mal? ¿Qué recurso se ha agotado?" |
| En Gastos | `gastos.camino.cliente.duracion` y `gastos.camino.servidor.duracion` por camino (§4) | `docker stats`, la profundidad de las colas, el retraso del consumidor de Kafka, la memoria de cada proceso (§7) |

Los dos se complementan: **RED dice que algo va mal; USE ayuda a encontrar por qué**. Las cuatro ***golden signals*** del libro de SRE (*Site Reliability Engineering*) de Google (*latency, traffic, errors, saturation*) son RED más la saturación de USE.

Gastos mide RED con **un histograma por lado** (el que llama y el que atiende) y los mismos atributos en los tres servicios: `gastos.camino` (`grpc`, `rest-m2m`, `rest-obo`, `amqp`, `kafka`), `gastos.operacion`, `gastos.destino` (solo en el cliente), `resultado` y `error.type` (el código de gRPC, el estado HTTP o el motivo: `dlq`, `circuito_abierto`, `aparcado`…). De un histograma salen las tres letras: el *rate* es su `_count` por segundo, los errores son el `_count` con `resultado="error"` entre el total, y la duración, un percentil de sus `_bucket`.

¿Por qué nombres propios y no los de las convenciones semánticas (`rpc.client.call.duration`, `http.client.request.duration`)? Porque las instrumentaciones automáticas **ya los emiten**, sin saber el camino ni la identidad (M2M u OBO), y el mismo nombre con otros atributos se sumaría dos veces en Prometheus.

### Alertas que sirven: síntomas, no causas

Una alerta despierta a alguien. Si salta por algo que no le importa a nadie, la siguiente se ignora (***alert fatigue***). La regla de SRE: **alerta sobre síntomas** (lo que nota quien usa el sistema: errores, lentitud, datos que no llegan) y deja las **causas** (CPU, memoria, una cola con mensajes) en los paneles, para diagnosticar cuando un síntoma salta.

| Alerta (Grafana) | Síntoma de… | Cuándo salta | Severidad | Módulo |
|---|---|---|---|---|
| Falla más del 5 % de las llamadas de un camino entre servicios | Un camino (gRPC, REST, AMQP, Kafka) que no funciona | 5 minutos seguidos | aviso | 124 |
| Un servicio rechaza la identidad de otro (401, 403, `UNAUTHENTICATED`, `PERMISSION_DENIED`) | Una mala configuración (una rotación con un paso saltado) o alguien probando desde dentro | **Al primero** (también el primero de una serie nueva, §5.2): entre servicios propios no hay rechazos "normales" | crítica | 124 |
| La maquetación va lenta (p95 > 5 s) | Una persona esperando la vista previa, o la ráfaga del día 1 atascada | 10 minutos | aviso | 124 |
| Un *circuit breaker* lleva abierto más de 5 minutos | Un destino caído de verdad (abierto un rato es el *breaker* haciendo su trabajo) | 5 minutos sin volver a cerrar (abierto o semiabierto) | crítica | 124 |
| Estadísticas ha aparcado eventos de Kafka | Un evento que no se aplicará solo | Al primero | aviso | 124 |
| Hay mensajes en una DLQ de RabbitMQ | Un encargo o una respuesta que nadie procesará | Al primero | — | 122 |
| Un certificado de mTLS caduca en menos de 14 días | Un corte **seguro** dentro de dos semanas | 14 días antes | — | 120 |
| El servicio de estadísticas va con retraso / Eventos sin publicar en Kafka | Datos que no llegan | — | — | 85 |

La del certificado es la excepción que confirma la regla: es una causa, pero **se convertirá en síntoma con certeza** y da tiempo a evitarlo. Las alertas de prevención valen cuando el futuro es seguro; "CPU al 80 %" no lo es.

### Muestreo y su coste

Guardar todas las trazas de producción cuesta dinero y memoria. **Muestrear** (*sampling*) es guardar solo una parte, y hay dos momentos para decidir:

| | ***Head sampling*** (al empezar, en el SDK) | ***Tail sampling*** (al terminar, en el *collector*) |
|---|---|---|
| Cuándo decide | Al abrir la raíz, al azar (el *flag* `01` del `traceparent` viaja y los demás obedecen) | Con la traza ya completa (espera `decision_wait`) |
| Qué pierde | El 90 % de los errores y de las lentas, si guarda el 10 % | Nada de lo que importa: guarda **todas** las de error o lentas y una parte del resto |
| Qué cuesta | Nada | Memoria en el *collector* (todas las trazas en vuelo durante `decision_wait`) y, con varios *collectors*, que todos los *spans* de una traza lleguen al mismo |
| En Gastos | — | Producción (84): errores, más de 1 s y un 10 % del resto, con `decision_wait: 10s` |

Lo que hay que tener en cuenta entre servicios:

- **Las métricas no se muestrean**: se calculan en cada proceso con todas las peticiones. Por eso las alertas van sobre métricas, no sobre trazas.
- **Lo que se calcula con trazas, antes del muestreo.** El *service graph* (el ejercicio 3) cuenta llamadas con los pares de *spans*: con el 10 % de las trazas contaría una de cada diez. En producción va en un *pipeline* aparte que ve todas.
- **Una traza asíncrona larga puede llegar en trozos.** El *relay* publica segundos después y la respuesta del maquetador puede tardar más que `decision_wait`; un reenvío del barrido es otra traza. Por eso un informe se sigue también por el `trabajo_id`, que va en los *logs*, y los *logs* no se muestrean.
- **En desarrollo y en el E2E no se muestrea**: el *collector* de desarrollo (`otelcol.yaml`) y el del E2E guardan todo.

### La pirámide de tests entre servicios

Cada servicio tiene su pirámide (89): muchos tests unitarios, menos de integración. Entre servicios aparece un piso nuevo, y la tentación de llenar de E2E el de arriba:

| Piso | Qué comprueba | Ejemplo en Gastos | Cuántos | Coste |
|---|---|---|---|---|
| **Unitarios** | El dominio y los *use cases*, con *fakes* | El `MaquetarInformeUseCase`, la política del *token exchange* | Miles (2586 en el *backend*) | Milisegundos |
| **Integración** | Un servicio con lo que tiene al lado de verdad | gRPC con un servidor en un puerto libre y mTLS; RabbitMQ y Kafka reales (`RABBITMQ_EXIGIR=1`, `KAFKA_EXIGIR=1`); el exportador de trazas en memoria | Cientos | Segundos |
| ***Contract tests*** | Que lo que un lado manda es lo que el otro sabe leer, **sin arrancar los dos** | `buf breaking` (118), Pact HTTP (119), Pact de mensajes de RabbitMQ (122) y de Kafka (ejercicio 2) | Uno por interacción | Segundos, en el CI de cada servicio |
| **E2E entre servicios** | Que todo junto funciona: identidades, certificados, *brokers*, configuración, trazas | `e2e-servicios/`: tres tests para los cinco caminos y uno de rechazo (§6) | **Pocos**, que entre todos cubran cada camino crítico | Minutos, y más frágiles |

Por qué pocos E2E y muchos *contract tests*:

- Un *contract test* dice **qué campo** se rompió y **quién** lo rompió, en el CI del que lo rompió, antes de desplegar. Un E2E dice "algo falla en algún sitio".
- Un E2E necesita todos los servicios, los *brokers* y los datos en marcha: tarda, falla por motivos ajenos (un puerto ocupado, un *timeout*) y obliga a desplegar juntos lo que debía desplegarse por separado.
- Pero hay cosas que **solo** ve un E2E: que el certificado de `gastos-backend` lo acepta el interno, que `gastos-backend` está registrado con su política, que el usuario de RabbitMQ puede publicar en esa cola, que la traza no se corta. Por eso hay pocos y no ninguno: **los justos para pasar por cada camino**.

### Qué es un *service graph*

El ***service graph*** (o *service map*) es el dibujo de **quién llama a quién**: un nodo por servicio y una arista por cada relación, con su *rate*, sus errores y su latencia. Nadie lo dibuja a mano: se calcula con las trazas, emparejando cada CLIENT con su SERVER y cada PRODUCER con su CONSUMER (un hijo de otro servicio en la misma traza). Lo que no está instrumentado (una base de datos, un *broker*) aparece como **nodo virtual**, con el nombre que dan los atributos del que llama (`db.system`, `messaging.system`, `peer.service`).

Sirve para ver de un vistazo **dónde** se concentran los errores o la latencia, y para descubrir dependencias que nadie apuntó: en Gastos sale una arista `gastos-web → gastos-web` que sorprende la primera vez (Django pidiéndose *tokens* a sí mismo: el *token exchange* va al *token endpoint* del propio Django). En Gastos lo calcula el *connector* `service_graph` del *collector* (el ejercicio 3).

### Pruébalo: una traza de tres servicios con un `traceparent` escrito a mano

Para ver que el `traceparent` no tiene magia: un *script* que hace de "quien encarga". Prepara un encargo de verdad con el código de Django (el informe queda `ENCARGADO`, con su `trabajo_id`), pero en vez de dejarlo en el *outbox* abre un *span* de publicación, **escribe la cabecera `traceparent` con un f-string** (lo que haría `propagate.inject`) y publica en `maquetador.encargos` con kombu, que no está instrumentado: sin esa cabecera, el maquetador empezaría una traza nueva. Después busca la traza en el archivo del *collector* del E2E.

Necesita el E2E en marcha (§6.5: `procesos.py` sin `--y-probar`), así que vuelve aquí cuando lo hayas montado. Guárdalo como `~/cursos/labs/124-observabilidad/pruebalo.py`. Su entorno tiene que ser el de Django en el E2E (la base de datos `gastos_e2e`, Redis, RabbitMQ, el *collector*, las claves de usar y tirar…), y el *script* lo toma él solo: lo copia del *relay* que está en marcha, de `/proc/<pid>/environ`, con el *pid* que `procesos.py` deja en `salida/contexto.json`, y solo cambia `OTEL_SERVICE_NAME`. Ejecútalo en otra terminal del Dev Container (la misma máquina que los procesos del E2E: `/proc` es de ese contenedor), desde `backend/`:

```bash
cd backend && uv run python ~/cursos/labs/124-observabilidad/pruebalo.py
```

```python
"""Pruébalo del módulo 124: una traza de tres servicios con un traceparent puesto a mano en una cabecera AMQP.

Con el E2E en marcha (procesos.py sin --y-probar). Este script es un servicio más («gastos-pruebalo», con su
OpenTelemetry hacia el mismo collector) que hace de quien encarga: prepara un encargo de verdad con el código de Django
(el informe queda ENCARGADO, con su trabajo_id y su URL de subida), pero NO lo deja en el outbox: abre un span de
publicación y escribe A MANO, con un f-string, la cabecera traceparent de ese span (versión, trace_id, span_id, flags:
lo que haría propagate.inject), y publica en maquetador.encargos como gastos-comandos con kombu (que no está
instrumentado: sin esa cabecera, el maquetador empezaría una traza nueva). Después espera a que el informe esté LISTO
y busca la traza en el archivo del collector: gastos-pruebalo → maquetador-cola → gastos-informes-respuestas.

Su entorno es el de Django en el E2E (la base de datos, Redis, RabbitMQ, el collector, las claves de usar y tirar…):
lo copia del relay en marcha, de /proc/<pid>/environ (procesos.py deja los pids en salida/contexto.json), con otro
OTEL_SERVICE_NAME. En el Dev Container, en otra terminal que la de procesos.py:

    cd backend && uv run python ~/cursos/labs/124-observabilidad/pruebalo.py
"""

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import django

sys.path.insert(0, os.getcwd())  # el código de Django (config, informes…), desde backend/: el script vive en otra carpeta
CONTEXTO = json.loads(Path("../e2e-servicios/salida/contexto.json").read_text())
variables = Path(f"/proc/{CONTEXTO['pids']['gastos-relay']}/environ").read_bytes().decode().split("\0")
os.environ |= dict(v.split("=", 1) for v in variables if v) | {"OTEL_SERVICE_NAME": "gastos-pruebalo"}
django.setup()

from django.conf import settings  # noqa: E402
from kombu import Connection, Exchange, Producer  # noqa: E402
from opentelemetry import trace  # noqa: E402
from opentelemetry.trace import SpanKind  # noqa: E402

from core.domain.vo.mes import Mes  # noqa: E402
from core.infrastructure.rabbitmq.conexion import conexion  # noqa: E402
from hogares.models import Hogar  # noqa: E402
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import (  # noqa: E402
    EncargarInformeInputDTO,
)
from informes.infrastructure import container  # noqa: E402
from informes.infrastructure.cola import mensajes  # noqa: E402
from informes.models import InformeMensual  # noqa: E402

TRAZAS = Path(CONTEXTO["trazas"])


class AMano:
    """En vez del outbox: se queda con el encargo para publicarlo este script."""

    def __init__(self):
        self.encargo = None

    def encargar(self, encargo):
        self.encargo = encargo


hogar = Hogar.objects.order_by("id").first()
caso = container.encargar_informe()
caso.encargos, caso.estadisticas = AMano(), None  # ni outbox ni estadísticas: solo la cola
InformeMensual.objects.filter(hogar=hogar, mes=Mes(2026, 9).inicio).delete()
salida = caso.ejecutar(EncargarInformeInputDTO(hogar.pk, Mes(2026, 9)))
cuerpo, propiedades = mensajes.encargo(caso.encargos.encargo)
usuario, contrasena = settings.RABBITMQ["comandos"]
with (
    trace.get_tracer("pruebalo").start_as_current_span("publish maquetador.encargos (a mano)", kind=SpanKind.PRODUCER)
    as span,
    conexion(usuario, contrasena, vhost="/servicios") as c,
):
    c: Connection
    contexto = span.get_span_context()
    traza, padre = f"{contexto.trace_id:032x}", f"{contexto.span_id:016x}"
    traceparent = f"00-{traza}-{padre}-01"  # ← a mano: W3C Trace Context, versión 00, «sampled»
    propiedades["headers"]["traceparent"] = traceparent
    Producer(c.channel(), auto_declare=False).publish(
        json.dumps(cuerpo, separators=(",", ":")).encode(),
        exchange=Exchange("maquetador.encargos", no_declare=True),
        routing_key="maquetador.encargos",
        content_type="application/json",
        delivery_mode=2,
        type=mensajes.ENCARGO,
        user_id=usuario,
        **{k: v for k, v in propiedades.items() if k in ("message_id", "correlation_id", "reply_to")},
        headers=propiedades["headers"],
    )
print(f"Publicado en maquetador.encargos (trabajo {salida.trabajo_id}) con traceparent: {traceparent}")

for _ in range(60):
    estado = InformeMensual.objects.get(trabajo_id=salida.trabajo_id).estado
    if estado == "listo":
        break
    time.sleep(1)
print(f"Informe: {estado}")
trace.get_tracer_provider().force_flush()
time.sleep(4)  # los procesadores por lotes de cada servicio (500 ms) y el collector (1 s)

spans = []
for linea in TRAZAS.read_text().splitlines():
    for rs in json.loads(linea).get("resourceSpans", []):
        servicio = next(a["value"]["stringValue"] for a in rs["resource"]["attributes"] if a["key"] == "service.name")
        for ss in rs["scopeSpans"]:
            spans += [(servicio, s) for s in ss["spans"] if s["traceId"] == traza]
hijos = defaultdict(list)
for servicio, s in spans:
    hijos[s.get("parentSpanId", "")].append((servicio, s))


servicios = sorted({x for x, _ in spans})
print(f"\nLa traza {traza}: {len(spans)} spans de {len(servicios)} servicios ({', '.join(servicios)})")
consultas = defaultdict(int)


def resumir(span_id: str, nivel: int) -> None:
    """El árbol, con las consultas (SQL, Redis, S3) de cada span contadas en una línea."""
    for servicio, s in sorted(hijos.get(span_id, []), key=lambda x: int(x[1]["startTimeUnixNano"])):
        if not hijos.get(s["spanId"]) and s["name"].split()[0] in ("SELECT", "INSERT", "UPDATE", "ZRANGE",
                                                                     "ZREMRANGEBYSCORE", "S3.HeadObject", "S3.GetObject"):
            consultas[s["parentSpanId"]] += 1
            continue
        ms = (int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"])) / 1e6
        print(f"{'  ' * nivel}{servicio:28} {s['name']}  ({ms:.0f} ms)")
        resumir(s["spanId"], nivel + 1)
        if consultas.get(s["spanId"]):
            print(f"{'  ' * (nivel + 1)}{servicio:28} … y {consultas[s['spanId']]} spans de SQL, Redis y S3")


resumir("", 0)

print("\nY sus logs JSON, con el trabajo_id y el trace_id:")
for proceso in ("maquetador-cola", "gastos-informes-respuestas"):
    for linea in (Path(CONTEXTO["logs"]) / f"{proceso}.log").read_text().splitlines():
        if linea.startswith("{") and salida.trabajo_id in linea:
            print(f"  {proceso}: {linea}")
```

```text
Publicado en maquetador.encargos (trabajo fab05a88-926b-4eb5-bb1d-dc0099e731d4) con traceparent: 00-a492087c1b78eb2abf05d245aebf284c-dae6e602050d5f5e-01
Informe: listo

La traza a492087c1b78eb2abf05d245aebf284c: 29 spans de 3 servicios (gastos-informes-respuestas, gastos-pruebalo, maquetador-cola)
gastos-pruebalo              publish maquetador.encargos (a mano)  (11 ms)
  maquetador-cola              process maquetador.encargos  (196 ms)
    maquetador-cola              publish gastos.informes.respuestas  (4 ms)
      gastos-informes-respuestas   process gastos.informes.respuestas  (54 ms)
        gastos-informes-respuestas   … y 25 spans de SQL, Redis y S3

Y sus logs JSON, con el trabajo_id y el trace_id:
  maquetador-cola: {"asctime": "2026-11-28 09:53:35,629", "levelname": "INFO", "name": "maquetador.infrastructure.cola.consumidor", "trace_id": "a492087c1b78eb2abf05d245aebf284c", "span_id": "05c99be69899ebb0", "trabajo_id": "fab05a88-926b-4eb5-bb1d-dc0099e731d4", "message": "Trabajo fab05a88-926b-4eb5-bb1d-dc0099e731d4 maquetado (12944 bytes)"}
```

(Antes salen por *stderr* dos líneas JSON del arranque de Django: el *relay* tiene `LOG_FORMAT=json`, y el *script* también.)

Lo que tienes que ver:

- **Una traza, tres servicios**, y cada uno cuelga del anterior: el *span* escrito a mano → `process maquetador.encargos` → `publish gastos.informes.respuestas` → `process gastos.informes.respuestas`. El `trace_id` de la cabecera que escribiste es el de toda la traza.
- **El `trabajo_id` y el `trace_id` en la línea JSON del maquetador**: de un *log* a su traza, y de una traza a todas las líneas de ese informe.
- **Con un cambio pequeño, el fallo**: quita la línea que pone `traceparent` en `propiedades["headers"]`. El informe sigue llegando, pero la traza de tu *script* se queda en `1 spans de 1 servicios (gastos-pruebalo)` y la línea del maquetador lleva otro `trace_id`: abrió una traza sin padre. Es exactamente lo que pasaría con un *relay* que no guardara el contexto en el *outbox*.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `traceparent` en la *metadata* de gRPC y en las cabeceras HTTP | Que el servicio llamado continúe la traza | Cada servicio tiene su traza suelta; no ves qué petición causó qué |
| `traceparent` guardado en la fila del *outbox* | Que el *relay*, en otro proceso y más tarde, publique como hijo de quien encargó | El encargo y el evento empiezan trazas huérfanas |
| Un *span* PRODUCER por publicación, con **su** contexto en las cabeceras | La arista productor → consumidor | El consumidor cuelga de un *span* de proceso; el *service graph* no ve la arista |
| El *span* CONSUMER de las respuestas en Django | Que el encargo, su maquetación y su respuesta estén en una traza | La respuesta es una traza aparte: no sabes qué encargo la causó |
| `estadisticas resumen-informe` con `gastos.camino` | Agrupar los reintentos de una llamada y decir con qué identidad se hizo | Tres *spans* de httpx sueltos; no sabes si era M2M u OBO |
| La identidad en el *span* del interno (sin el *token*) | Saber quién llamó, y en nombre de quién, desde la traza | Para saberlo tienes que cruzar con la auditoría a mano; o, peor, alguien añade el *token* "para depurar" |
| `trabajo_id` en un `ContextVar` y en cada línea | Seguir un informe a través de varias trazas | Buscas por la hora y por el hogar |
| *Logs* JSON con los mismos campos en los tres servicios | Una consulta en Loki para todos | Tres formatos, tres consultas, y los *logs* de un servicio sin `trace_id` |
| `traza`/`span` en el registro de Django; calculados en el formateador en los otros | No pisar el `trace_id` del *log* de OTLP | En Loki, los *logs* fuera de una traza llegan con `trace_id="-"` y los enlaces a Tempo se rompen |
| Histogramas RED propios (`gastos.camino.*`) | *Rate*, errores y duración por camino e identidad | Solo las métricas de las instrumentaciones, sin el camino; o el mismo nombre sumado dos veces |
| `error.type` con el código de gRPC, el estado HTTP o el motivo | Saber **por qué** falla un camino desde el panel | "Error" sin más; a los *logs* a buscar |
| El *interceptor* de métricas **antes** de los de seguridad | Contar también los rechazos de identidad | La alerta de autenticación no ve los `UNAUTHENTICATED` |
| `gastos.circuito.abierto` desde un solo proceso (Beat) | Ver que Django ha dejado de llamar a un destino | El *breaker* corta en silencio; la vista previa da 503 y nadie sabe por qué |
| Alertas de síntomas (`gastos-caminos`) | Enterarte antes que Ana | Te enteras por Ana; o alertas de CPU que todos ignoran |
| *Tail sampling* y el *service graph* antes del muestreo | Pagar poco por las trazas sin perder los errores ni contar mal | Con *head sampling*, el 90 % de los errores desaparece; un grafo con el 10 % de las llamadas |
| El E2E de los caminos con su traza | Que identidades, certificados, *brokers* y trazas funcionan **juntos** | Lo descubres en el primer despliegue |
| *Contract tests* (buf, Pact HTTP y de mensajes) | Que cada lado sigue entendiendo al otro, sin arrancarlos juntos | Un campo renombrado rompe al otro servicio en producción |
| El *runbook* con el orden del primer despliegue | Que nadie se salte un paso (registrar `gastos-backend`, la migración de SSM) | La vista previa falla y el informe sale sin la sección, "sin motivo" |
| La memoria medida | Saber si cabe, y si los topes de `compose.prod.yaml` son de verdad | Un `OOMKilled` en bucle en el primer despliegue |

### Dónde encaja en Gastos

- **Antes**: el 84 puso OpenTelemetry, el *collector*, Grafana y el *tail sampling*; el 85, el `traceparent` en el *outbox* y Kafka; cada módulo de la Parte 9 añadió un camino (118-123) con sus instrumentaciones.
- **Aquí**: lo que une los caminos para operarlos (trazas que cruzan, *logs* que se cruzan, RED por camino, panel, alertas, E2E y *runbook*), el BFF como alternativa al modelo de *tokens* de la SPA, y el cierre de la Parte.
- **Después**: la Parte 9 se termina aquí. El mapa de abajo y la batería final de entrevista (🎤) son el resumen para estudiar.

### Parte 9, cerrada: el mapa completo para estudiar

Lo que sigue es lo que deberías poder explicar sin mirar: qué camino usa cada caso de Gastos, por qué ese y no otro, con qué identidad se presenta quien llama y qué pasa si falla.

![El mapa final de la Parte 9: el navegador habla con Django (REST y WebSocket, JWT de la SPA en memoria y refresh en cookie HttpOnly) y con la API de estadísticas (el mismo JWT); dentro de Django, web llama al maquetador por gRPC (mTLS y JWT de client credentials con private_key_jwt) y al interno de estadísticas en nombre de la persona (mTLS y token exchange); el worker llama al interno en su propio nombre (mTLS y client credentials, trusted subsystem); el relay publica los encargos en RabbitMQ (TLS, un usuario por proceso, permisos mínimos y user_id), que llegan al maquetador por su cola y vuelven a informes-respuestas, y publica los eventos en Kafka (SASL_SSL con SCRAM-SHA-512 y ACLs) para el consumidor de estadísticas](img/124-mapa.svg)

#### Qué camino usa cada caso, y por qué

| Caso | Camino | Por qué ese | Identidad de quien llama | Si falla |
|---|---|---|---|---|
| Ana usa la app (movimientos, presupuestos) | Navegador → Django, REST | Una persona espera: síncrono | JWT de la SPA (RS256, 10 min) en memoria; *refresh* en *cookie* `HttpOnly` (35) | La app no funciona: Django es el centro |
| Los gráficos de tendencia | Navegador → estadísticas, REST | Solo lectura de una proyección; estadísticas escala aparte | El mismo JWT, con la audiencia `gastos-estadisticas`, validado con el JWKS (85, 90) | Los gráficos no salen; el resto de la app, sí |
| Avisos en directo | Navegador ↔ Django, WebSocket | El servidor empuja | Un ticket de un solo uso (76) | Sin avisos en directo; los datos siguen ahí |
| La vista previa del PDF | Django web → maquetador, **gRPC** | Una persona espera, el PDF va en `bytes` por trozos (*streaming*), contrato Protobuf | mTLS (certificado de `gastos-backend`) + JWT de *client credentials* con `private_key_jwt`, `aud` del maquetador (118-120) | 503 con `Retry-After`; el *breaker* deja de llamar 30 s tras 5 fallos; pedir el informe sigue funcionando por la cola |
| La sección de estadísticas de la vista previa | Django web → estadísticas interno, **REST OBO** | Hay una persona: decide estadísticas con **ella** | mTLS + *token exchange* (RFC 8693): `sub` = la persona, `act` = `gastos-backend`, `gastos:leer`, `sid` (123) | La vista previa sale sin la sección (degradación) |
| La sección de estadísticas del informe | Django *worker* → estadísticas interno, **REST M2M** | No hay persona: Django en su nombre | mTLS + JWT de *client credentials*, `estadisticas:informes`: *trusted subsystem* auditado (119) | El PDF sale sin la sección y con una nota |
| El PDF del informe (pedido o del día 1) | *Outbox* → *relay* → **RabbitMQ** → maquetador → RabbitMQ → Django | Encargar trabajo con ráfagas (miles el día 1): una cola punto a punto con *ack*, sin que nadie espere | TLS 1.3, un usuario por proceso (`gastos-comandos`, `maquetador`, `gastos-respuestas`) en el *vhost* `/servicios`, permisos mínimos, `user_id` validado por el *broker* (122) | Los encargos esperan en el *outbox* o en la cola; el barrido los reenvía y, pasado el plazo, el informe queda `FALLIDO` y se avisa; un mensaje venenoso, a la DLQ con alerta |
| Un movimiento nuevo llega a estadísticas | *Outbox* → *relay* → **Kafka** → estadísticas | Avisar de un hecho a quien le interese (*pub/sub*), con orden por clave y relectura | SASL_SSL con SCRAM-SHA-512 (`gastos-relay`, `estadisticas`) y ACLs por *topic* y *group* (121) | Los eventos esperan en el *outbox* o en el *log*; estadísticas va con retraso (alerta); uno que no se puede aplicar, a `estadisticas.aparcados` |
| Leer un ticket con IA | Django (*worker*) → la API del proveedor de IA, HTTPS | Un servicio de fuera, en una tarea de Celery (nadie espera) | Clave de API del proveedor | *Timeout*, *retries* con *backoff* y *circuit breaker* (27, 74): con el circuito abierto, la tarea espera a que se enfríe sin llamar |
| El OCR de un ticket | Django ↔ Lambda: SQS + *callback* HTTPS | Trabajo pesado en otra plataforma; la Lambda pide sus datos | Petición firmada con HMAC-SHA256 y ventana de 300 s (86b) | La DLQ de SQS con su alarma |
| `gastos-cli` y otras aplicaciones | Cliente → Django, REST | Una aplicación de terceros por una persona | *Authorization code* + PKCE, *tokens* opacos `gst_at_` (90); su vista previa, con *token exchange* desde el `gst_at_` (ejercicio 3 del 123) | Lo de la API |
| El monitor de colas | Monitor → Django, REST | M2M de solo lectura | *Client credentials* con *token* opaco y `operaciones:leer` (90) | Sin datos en el monitor |
| Las tareas de Celery | Django web → *workers*, AMQP | **No es entre servicios**: el mismo código | Usuario `gastos-celery` en el *vhost* `/`, con permisos solo sobre sus colas, y TLS (122) | Las tareas esperan en la cola |

#### Cómo se identifica cada uno: el resumen

| Mecanismo | Qué prueba | Dónde en Gastos | Su límite |
|---|---|---|---|
| JWT de la SPA (RS256, 10 min) | La persona, ante Django y estadísticas | Navegador → APIs | Lo tiene el navegador: un XSS puede usarlo (el BFF lo evita, §8) |
| *Client credentials* + `private_key_jwt` (RFC 6749 §4.4, RFC 7523) | El servicio ante el AS, con su clave privada y una aserción de un solo uso | `gastos-backend` pidiendo *tokens* | La clave hay que rotarla (*runbook*) |
| JWT de servicio (RFC 9068: `typ: at+jwt`, `aud`, `scope`, 5 min) | Qué puede ese servicio en ese destino | Maquetador y estadísticas lo validan en local con el JWKS | Revocar = esperar a que caduque |
| mTLS con la CA interna | Quién se conecta (el transporte) | gRPC, el interno de estadísticas; TLS con la misma CA en los *brokers* | En una sola EC2, todos comparten máquina y rol (120) |
| SASL/SCRAM-SHA-512 + ACLs | El servicio ante Kafka, y qué *topics* y *groups* puede usar | `gastos-relay`, `estadisticas` | Contraseñas: rotación con dos usuarios por servicio (ejercicio 2 del 121) |
| Usuario de RabbitMQ + `user_id` | Quién publicó el mensaje (el *broker* lo comprueba) | Encargos y respuestas | Confías en el *broker*; firmar con JWS lo quita (ejercicio 1 del 122) |
| *Token exchange* (RFC 8693: `sub` + `act`) | La persona **y** quién actúa por ella | La vista previa → estadísticas | Un *grant* y una política que mantener (123) |
| HMAC-SHA256 de la petición | Que esa petición la firmó quien tiene el secreto, sin cambios | Lambda → Django (86b) | Secreto simétrico: quien verifica también podría firmar |
| Secreto compartido en una cabecera | Que la petición viene de Vercel | Vercel → Caddy (86) | Estático, igual para todos |
| Rol de IAM | Qué puede la máquina en AWS | La EC2 (SSM, Aurora, S3) y la Lambda (86, 86b) | Compartido por todos los contenedores de la EC2 (120) |

Y la regla que recorre toda la Parte: **la red no es una identidad**. Cada camino lleva una prueba de quién llama, aunque vaya por una red privada (*defense in depth*), y **nunca un *token* de persona en una cola**: la identidad viaja como datos y la confianza la da el *broker* (123).

### Compruébalo (sin mirar arriba)

<details>
<summary>Ana dice que no le ha llegado el informe de octubre. ¿Qué miras primero, y cómo lo sigues por todos los procesos por los que ha pasado?</summary>

El estado del `InformeMensual` y su `trabajo_id`. Con el `trabajo_id`, en Loki (o en el panel «Gastos · servicios», «Un trabajo de punta a punta»), salen las líneas de Django y del maquetador de ese informe, de **todas** sus trazas (el encargo, los reenvíos del barrido, la respuesta). De cualquiera de esas líneas se salta a su traza en Tempo con el `trace_id`, y la cascada dice en qué *span* se paró o falló. Si el problema no es de ese informe sino general, el panel RED lo dice antes: qué camino tiene errores y con qué `error.type`.
</details>

<details>
<summary>¿Por qué el <code>traceparent</code> de un encargo se guarda en la fila del <i>outbox</i> y no se pone simplemente al publicar?</summary>

Porque quien publica es el *relay*, en otro proceso y segundos después, cuando la petición o la tarea que encargó ya terminó. En ese momento no hay ningún *span* en curso del que colgar: si el contexto no estuviera guardado con el mensaje, el *relay* empezaría una traza nueva y el encargo quedaría desconectado de quien lo pidió. Se guarda en la misma transacción que el estado del informe, como el resto del mensaje.
</details>

<details>
<summary>Un compañero propone una alerta: "la CPU del maquetador pasa del 80 %". ¿Es buena? ¿Qué pondrías?</summary>

No: es una causa, no un síntoma. El día 1 la CPU del maquetador **debe** estar alta (la ráfaga), y eso no le importa a nadie si los informes salen. Lo que importa es lo que nota quien lo usa: la maquetación lenta (p95 > 5 s), los errores del camino (> 5 %), los encargos en la DLQ. La CPU va en el panel, para diagnosticar cuando salta una de esas.
</details>

<details>
<summary>"Should we rely on end-to-end tests or contract tests between our services?" (¿E2E o <i>contract tests</i> entre servicios?)</summary>

**In English:** Mostly contract tests, plus a few end-to-end tests. Contract tests tell you which field broke and who broke it, in the provider's own pipeline, before deploying, without starting the other services, so each team can still deploy independently. But they can't catch configuration and wiring problems: certificates, credentials, broker permissions, a client that isn't registered, a trace that gets cut. So I keep a few end-to-end tests that together go through every critical path, run with production-like security, and they also check that the whole trace arrives. In my project that's four end-to-end tests next to thousands of unit and integration tests and Pact and buf contracts.

**En castellano:** sobre todo *contract tests*, y unos pocos E2E que pasen por cada camino crítico, para lo que solo se ve con todo junto.
</details>

> **Ahora sí, el detalle.** §1 enseña qué se construye. §2 completa la traza de punta a punta (los extremos de la respuesta del maquetador, el *span* de estadísticas y la identidad en el *span*); §3, los *logs* correlacionados; §4, las métricas RED y el estado de los *breakers*; §5, el panel y las alertas de Grafana; §6, el E2E entre servicios y en qué se diferencia de uno con contenedores; §7, el *runbook*, la memoria medida y el coste; §8, el BFF con su ejemplo ejecutable; §9, lo comprobado, y §10, lo que cambiaría en una empresa.

---

## 1. Qué se construye

```text
backend/
  core/infrastructure/logging/correlacion.py          el trabajo en curso (ContextVar) para los logs          nuevo
  core/infrastructure/logging/request_id.py           el filtro de los logs: también span y trabajo_id
  core/infrastructure/telemetry/red.py                las métricas RED de los caminos                         nuevo
  config/settings/base.py                             el formato JSON con trace_id, span_id y trabajo_id
  eventos/infrastructure/messaging/broker_kafka.py    el RED de Kafka (la latencia de librdkafka)
  eventos/infrastructure/messaging/broker_rabbitmq.py el RED de los encargos y su trabajo_id en los logs
  informes/infrastructure/consumidores/respuestas_del_maquetador.py   el span CONSUMER de las respuestas
  informes/infrastructure/estadisticas/estadisticas_por_http.py       el span que agrupa los intentos, y su RED
  informes/infrastructure/grpc/maquetador_grpc.py     el RED de gRPC del lado de Django
  informes/infrastructure/container.py                los circuitos por nombre; el camino según la identidad
  informes/infrastructure/metrics/metricas_circuitos.py   gastos.circuito.abierto                             nuevo
maquetador/
  infrastructure/cola/consumidor.py                   el span PRODUCER de la respuesta, el trabajo_id y el RED
  infrastructure/grpc/metricas_red.py                 el interceptor RED del servidor gRPC                    nuevo
  infrastructure/telemetry/{red,registro}.py          RED y logs JSON                                         nuevos
  infrastructure/telemetry/telemetria.py              los logs también por OTLP
estadisticas/
  infrastructure/api/dependencies/acceso_al_resumen.py   la identidad en el span (sin el token) y el camino
  infrastructure/api/app.py                           el middleware RED del interno
  infrastructure/telemetry/{red,registro}.py          RED y logs JSON                                         nuevos
  infrastructure/telemetry/{telemetria,trazas_otel,traza_otel}.py   logs por OTLP; el RED de Kafka
infra/observabilidad/
  grafana/dashboards/servicios.json                   el panel «Gastos · servicios»                           nuevo
  grafana/provisioning/alerting/reglas.yaml           el grupo de alertas gastos-caminos
  otelcol.test.yaml                                   el collector del E2E: además, cada span a un archivo    nuevo
compose.test.yaml, e2e-servicios/                     el E2E entre servicios                                  nuevos
compose.prod.yaml                                     LOG_FORMAT en el maquetador y estadísticas
docs/runbook.md                                       la Parte 9: primer despliegue, rotaciones, alertas, memoria
docs/ejemplos/bff/                                    el BFF de ejemplo, fuera de Gastos                      nuevo
.github/workflows/ci.yml                              los jobs e2e-servicios y ejemplo-bff
```

Ningún contrato cambia: ni el `.proto` del maquetador, ni los mensajes de la cola, ni la API de Django (`schema.yml`), ni los eventos de Kafka. Todo lo de este módulo es **cómo se ven** los caminos, no qué dicen.

## 2. La traza de punta a punta

### 2.1 Lo que ya viajaba

Antes de escribir nada hay que mirar camino por camino qué está puesto, porque la mayor parte de la propagación viene de módulos anteriores:

| Camino | Lado que llama | Lado que atiende | Desde |
|---|---|---|---|
| gRPC | `GrpcInstrumentorClient` en Django | `aio_server_interceptor` en el maquetador | 118 |
| REST (M2M y OBO) | `HTTPXClientInstrumentor` (también por el canal con mTLS) | `FastAPIInstrumentor` en el interno | 84, 119, 120 |
| Celery | La instrumentación de Celery | La misma, en el *worker* | 84 |
| Kafka | El `traceparent` en el *outbox* y el *span* `publish` del *relay* como hijo | `propagate.extract` en el consumidor de estadísticas | 85 |
| AMQP, la ida | El mismo *outbox*, `BrokerRabbitMQ` | El consumidor del maquetador | 122 |
| AMQP, la vuelta | — | — | **Este módulo** |

Lo que queda son los **dos extremos de la respuesta** del maquetador, un *span* que diga con qué identidad llama Django a estadísticas, y esa identidad en el lado del interno.

### 2.2 El maquetador: la respuesta, con su propio *span* de publicación

El consumidor del maquetador ya continúa la traza del encargo (122). Al contestar, el contexto que viaja en las cabeceras de la respuesta tiene que ser el de un *span* **de publicación** (PRODUCER), hijo del de proceso: así, en la traza, la respuesta cuelga de "el maquetador publicó", y el *service graph* ve la arista `maquetador-cola → gastos-informes-respuestas`. De paso, cada encargo lleva su `trabajo_id` en los *logs* (`con_trabajo`, §3) y su RED de los dos lados (§4):

```diff
diff --git a/maquetador/maquetador/infrastructure/cola/consumidor.py b/maquetador/maquetador/infrastructure/cola/consumidor.py
--- a/maquetador/maquetador/infrastructure/cola/consumidor.py
+++ b/maquetador/maquetador/infrastructure/cola/consumidor.py
@@ -19,6 +19,11 @@
 # Un error que no se espera (un fallo del código) devuelve el encargo a la cola: el delivery-limit de la quorum queue
 # lo acaba llevando a la DLQ si se repite. Con reject: desde RabbitMQ 4.3, un nack con requeue no cuenta para el límite
 # (y el encargo volvería para siempre); un reject con requeue, sí.
+#
+# Lo que se ve desde fuera (módulo 124): el span de cada encargo, hijo del de la publicación del relay de Django (el
+# traceparent de las cabeceras), y el de la publicación de la respuesta, su hijo, cuyo traceparent viaja en las
+# cabeceras de la respuesta: Django la procesa en la misma traza. Los logs, con el trabajo_id (el correlation_id). Y
+# el RED de los dos lados: el encargo (servidor) y la respuesta (cliente), con red.py.
 import asyncio
 import logging
 import ssl
@@ -39,6 +44,8 @@ from maquetador.domain.exceptions.idioma_no_soportado_exception import IdiomaNoS
 from maquetador.domain.exceptions.subida_fallida_exception import SubidaFallidaException
 from maquetador.infrastructure.cola import mensajes
 from maquetador.infrastructure.security.firma_de_encargos import CABECERA, FirmaNoValidaException, VerificadorDeFirmas
+from maquetador.infrastructure.telemetry import red
+from maquetador.infrastructure.telemetry.registro import con_trabajo
 
 logger = logging.getLogger(__name__)
 tracer = trace.get_tracer("maquetador.cola")
@@ -127,17 +134,21 @@ class ConsumidorDeEncargos:
     # ── Un encargo ──
     async def procesar(self, m: AbstractIncomingMessage) -> str:
         madre = propagate.extract({k: str(v) for k, v in (m.headers or {}).items()})
-        with tracer.start_as_current_span(
-            f"process {ENCARGOS}",
-            context=madre,
-            kind=SpanKind.CONSUMER,
-            attributes={
-                "messaging.system": "rabbitmq",
-                "messaging.operation.type": "process",
-                "messaging.destination.name": ENCARGOS,
-                "messaging.message.id": m.message_id or "",
-                "messaging.message.conversation_id": m.correlation_id or "",
-            },
+        with (
+            con_trabajo(m.correlation_id),
+            red.medir(red.SERVIDOR, red.AMQP, m.type or "desconocido") as medida,
+            tracer.start_as_current_span(
+                f"process {ENCARGOS}",
+                context=madre,
+                kind=SpanKind.CONSUMER,
+                attributes={
+                    "messaging.system": "rabbitmq",
+                    "messaging.operation.type": "process",
+                    "messaging.destination.name": ENCARGOS,
+                    "messaging.message.id": m.message_id or "",
+                    "messaging.message.conversation_id": m.correlation_id or "",
+                },
+            ) as span,
         ):
             try:
                 resultado = await self._procesar(m)
@@ -145,6 +156,9 @@ class ConsumidorDeEncargos:
                 logger.exception("Encargo %s: error inesperado; vuelve a la cola", m.message_id)
                 await m.reject(requeue=True)  # no nack: desde la 4.3 no cuenta para el delivery-limit
                 resultado = "devuelto"
+            span.set_attribute("gastos.resultado", resultado)
+            if resultado != "maquetado":  # dlq, reintento o devuelto: el encargo no salió a la primera
+                medida.error = resultado
         atendidos.add(1, {"resultado": resultado})
         return resultado
 
@@ -211,8 +225,25 @@ class ConsumidorDeEncargos:
         return None
 
     async def _contestar(self, m: AbstractIncomingMessage, tipo: str, cuerpo: bytes) -> None:
+        with (
+            red.medir(red.CLIENTE, red.AMQP, tipo, destino=m.reply_to),
+            tracer.start_as_current_span(
+                f"publish {m.reply_to}",
+                kind=SpanKind.PRODUCER,
+                attributes={
+                    "messaging.system": "rabbitmq",
+                    "messaging.operation.type": "publish",
+                    "messaging.destination.name": m.reply_to or "",
+                    "messaging.message.conversation_id": m.correlation_id or "",
+                    "gastos.mensaje.tipo": tipo,
+                },
+            ),
+        ):
+            await self._publicar_respuesta(m, tipo, cuerpo)
+
+    async def _publicar_respuesta(self, m: AbstractIncomingMessage, tipo: str, cuerpo: bytes) -> None:
         cabeceras = {"x-version-esquema": "1"}
-        propagate.inject(cabeceras)
+        propagate.inject(cabeceras)  # el traceparent del span de publicación: Django procesa la respuesta como su hija
         await self.respuestas[m.reply_to].publish(
             aio_pika.Message(
                 cuerpo,
```

- **`_contestar` abre el *span* y `_publicar_respuesta` publica dentro**: `propagate.inject` lee el *span* en curso, que es el de publicación. Si se inyectara desde el de proceso, la respuesta colgaría del proceso y no habría par PRODUCER → CONSUMER.
- **`gastos.resultado` en el *span* del encargo** (`maquetado`, `dlq`, `reintento`, `devuelto`): en Tempo se filtra por él (`{ span.gastos.resultado = "dlq" }`).
- **Un encargo que no sale a la primera cuenta como error** en el RED del lado del servidor, aunque no haya excepción: `medida.error = resultado`.

### 2.3 Django: las respuestas, como hijas de esa publicación

El consumidor de respuestas (122) extrae el `traceparent` de las cabeceras y procesa cada mensaje en un *span* CONSUMER, con las convenciones de *messaging* (`messaging.message.conversation_id` es el `trabajo_id`). Lo que hacía con cada mensaje (122) pasa a `_procesar`, sin cambios:

```diff
diff --git a/backend/informes/infrastructure/consumidores/respuestas_del_maquetador.py b/backend/informes/infrastructure/consumidores/respuestas_del_maquetador.py
index a7de437..58390be 100644
--- a/backend/informes/infrastructure/consumidores/respuestas_del_maquetador.py
+++ b/backend/informes/infrastructure/consumidores/respuestas_del_maquetador.py
@@ -1,5 +1,5 @@
 # informes/infrastructure/consumidores/respuestas_del_maquetador.py — adapter de entrada: las respuestas del maquetador
-# por RabbitMQ (módulo 122)
+# por RabbitMQ (módulos 122 y 124)
 #
 # Lee la cola duradera gastos.informes.respuestas (el reply_to de los encargos) con el usuario gastos-respuestas, que
 # solo puede leer esa cola (y medir su DLQ). Por cada mensaje:
@@ -12,6 +12,10 @@
 # Un error transitorio (la base de datos, el almacenamiento) se reintenta AQUÍ, con espera, sin devolver el mensaje a la
 # cola: cada devolución cuenta para el delivery-limit de la quorum queue, y una caída larga de PostgreSQL mandaría
 # respuestas buenas a la DLQ.
+#
+# Y lo que se ve desde fuera (módulo 124): cada mensaje, un span CONSUMER hijo del de la publicación del maquetador (el
+# traceparent de sus cabeceras), así que el encargo, su maquetación y su respuesta salen en la misma traza; sus logs,
+# con el trabajo_id (el correlation_id); y el RED del camino del lado del que consume (red.py).
 import logging
 import threading
 import time
@@ -19,9 +23,12 @@ from collections.abc import Callable
 
 from django.db import DatabaseError
 from kombu import Consumer, Queue
-from opentelemetry import metrics
+from opentelemetry import metrics, propagate, trace
 from opentelemetry.metrics import Observation
+from opentelemetry.trace import SpanKind
 
+from core.infrastructure.logging.correlacion import con_trabajo
+from core.infrastructure.telemetry import red
 from informes.application.recibir_maquetacion_use_case.i_recibir_maquetacion_use_case import (
     IRecibirMaquetacionUseCase,
 )
@@ -29,6 +36,7 @@ from informes.infrastructure.cola import mensajes
 from informes.infrastructure.cola.nombres import COLA_RESPUESTAS, COLA_RESPUESTAS_DLQ, MAQUETADOR
 
 logger = logging.getLogger(__name__)
+tracer = trace.get_tracer("gastos.informes")
 medidor = metrics.get_meter("gastos.informes")
 recibidas = medidor.create_counter(
     "gastos.informes.respuestas", unit="{mensaje}", description="Respuestas del maquetador, por resultado"
@@ -54,7 +62,32 @@ class ConsumidorDeRespuestas:
 
     def procesar(self, mensaje) -> str:
         """Un mensaje, de principio a fin (ack o reject). Devuelve el resultado, para el log y la métrica."""
-        props = mensaje.properties
+        props, cabeceras = mensaje.properties, mensaje.headers or {}
+        madre = propagate.extract({k: str(v) for k, v in cabeceras.items()})
+        with (
+            tracer.start_as_current_span(
+                f"process {COLA_RESPUESTAS}",
+                context=madre,
+                kind=SpanKind.CONSUMER,
+                attributes={
+                    "messaging.system": "rabbitmq",
+                    "messaging.operation.type": "process",
+                    "messaging.destination.name": COLA_RESPUESTAS,
+                    "messaging.message.id": props.get("message_id") or "",
+                    "messaging.message.conversation_id": props.get("correlation_id") or "",
+                    "gastos.mensaje.tipo": props.get("type") or "",
+                },
+            ) as span,
+            con_trabajo(props.get("correlation_id")),
+            red.medir(red.SERVIDOR, red.AMQP, str(props.get("type") or "desconocido")) as medida,
+        ):
+            resultado = self._procesar(mensaje, props)
+            span.set_attribute("gastos.resultado", resultado)
+            if resultado in ("dlq", "devuelta"):
+                medida.error = resultado
+            return resultado
+
+    def _procesar(self, mensaje, props) -> str:
         if props.get("user_id") != self.emisor:
             return self._a_la_dlq(mensaje, f"publicado por {props.get('user_id')!r}, no por {self.emisor!r}")
         try:
```

Con esto, el informe pedido por la cola es **una** traza de seis procesos, como la del §0: `gastos-web → gastos-worker → estadisticas-interno → gastos-relay → maquetador-cola → gastos-informes-respuestas`.

### 2.4 Django → estadísticas: un *span* que agrupa los intentos y dice el camino

`EstadisticasPorHttp` (119) reintenta lo transitorio. Cada intento ya tiene su *span* de httpx con su `traceparent`, pero sueltos no dicen **qué** se estaba haciendo ni **con qué identidad**. Un *span* propio, `estadisticas resumen-informe`, los agrupa y lleva `gastos.camino` (`rest-m2m` o `rest-obo`) y `peer.service`. El camino lo decide el *container* con la identidad (§4.2), y el mismo bloque mide el RED de la llamada:

```diff
diff --git a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
index 44be66f..2cea82a 100644
--- a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
+++ b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
@@ -28,6 +28,7 @@ from datetime import date
 from decimal import Decimal
 
 import httpx
+from opentelemetry import trace
 
 from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
 from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
@@ -35,6 +36,7 @@ from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
 from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
+from core.infrastructure.telemetry import red
 from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
 from informes.domain.read_models.datos_del_informe import (
@@ -44,6 +46,7 @@ from informes.domain.read_models.datos_del_informe import (
 )
 
 logger = logging.getLogger(__name__)
+tracer = trace.get_tracer("gastos.informes")
 # Los scopes de cada identidad ante el endpoint interno: el de servicio (trusted subsystem) y, en nombre de una
 # persona (módulo 123), leer sus datos, como el resto de su API
 SCOPES_DE_SERVICIO = frozenset({"estadisticas:informes"})
@@ -62,6 +65,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
         url: str,
         *,
         auth: httpx.Auth,  # quién llama: AuthDeServicio (en su nombre) o AuthDelegada (en el de una persona)
+        camino: str = red.REST_M2M,  # módulo 124: el de las métricas RED (rest-m2m o rest-obo, el de la identidad)
         circuito: CircuitBreaker,
         tls: TlsDeServicio | None = None,  # None: sin certificado de cliente (solo los tests con un transporte propio)
         timeout: float = 2.0,
@@ -72,24 +76,34 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
         azar=random.uniform,
     ):
         self.url, self.circuito, self.timeout, self.intentos, self.espera = url, circuito, timeout, intentos, espera
-        self.auth = auth
+        self.auth, self.camino = auth, camino
         self._verify = tls.contexto_ssl if tls else True
         self._transporte, self._dormir, self._azar = transporte, dormir, azar
 
     def del_mes(self, hogar_id: int, mes: Mes) -> EstadisticasDelInforme:
-        try:
-            cuerpo = self.circuito.llamar(self._pedir, hogar_id, mes)
-        except CircuitoAbiertoException as e:
-            raise EstadisticasNoDisponiblesException(f"{self.url}: circuito abierto") from e
-        except Transitorio as e:
-            raise EstadisticasNoDisponiblesException(f"{self.url}: {e}") from e
+        # Módulo 124: un span que agrupa los intentos (cada uno, su span de httpx con el traceparent) y dice con qué
+        # identidad se pide; y el RED del camino, con el estado HTTP o el motivo del último fallo
+        with (
+            tracer.start_as_current_span(
+                "estadisticas resumen-informe",
+                attributes={"gastos.camino": self.camino, "peer.service": "estadisticas"},
+            ),
+            red.medir(red.CLIENTE, self.camino, "resumen-informe", destino="estadisticas") as medida,
+        ):
+            try:
+                cuerpo = self.circuito.llamar(self._pedir, hogar_id, mes, medida)
+            except CircuitoAbiertoException as e:
+                medida.error = "circuito_abierto"
+                raise EstadisticasNoDisponiblesException(f"{self.url}: circuito abierto") from e
+            except Transitorio as e:
+                raise EstadisticasNoDisponiblesException(f"{self.url}: {e}") from e
         try:
             return _a_read_model(cuerpo)
         except (KeyError, TypeError, ValueError, ArithmeticError) as e:  # contestó, pero no lo del contrato
             logger.error("Estadísticas %s: una respuesta que no es la del contrato (%s)", self.url, e)
             raise EstadisticasNoDisponiblesException(f"{self.url}: respuesta inesperada") from e
 
-    def _pedir(self, hogar_id: int, mes: Mes) -> dict:
+    def _pedir(self, hogar_id: int, mes: Mes, medida: red.Medida) -> dict:
         detalle = ""
         for intento in range(1, self.intentos + 1):
             try:
@@ -103,7 +117,9 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
                     r = http.get(RUTA.format(hogar_id=hogar_id), params={"mes": str(mes)})
                 motivo = f"HTTP {r.status_code}"
                 if r.status_code == 200:
+                    medida.error = None  # un reintento que acaba bien es una llamada buena
                     return r.json()
+                medida.error = str(r.status_code)
                 if r.status_code not in TRANSITORIOS:
                     # Un 401/403 (el token o el scope: configuración), un 404 o un 422: repetirlo da lo mismo. Para el
                     # circuito, «contestó»: no lo abre
@@ -112,9 +128,11 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
             except httpx.TransportError as e:  # no se pudo conectar, se agotó el tiempo, se cortó…
                 # (también un handshake de TLS que no termina: un certificado que el otro lado no acepta)
                 motivo, detalle = type(e).__name__, str(e)
+                medida.error = motivo
             except TokenDeServicioNoDisponibleException:  # sin token tampoco se puede llamar: transitorio
-                motivo = "sin token de servicio"
+                motivo = medida.error = "sin token de servicio"
             except TokenDeServicioRechazadoException as e:
+                medida.error = "token_rechazado"
                 logger.error("Estadísticas %s: el authorization server no da el token (%s)", self.url, e)
                 raise EstadisticasNoDisponiblesException(f"{self.url}: token rechazado") from e
             if intento < self.intentos:
```

- **`medida.error` guarda el motivo del último intento** (`"503"`, `ConnectError`, `token_rechazado`…) y **un reintento que acaba bien lo borra**: la llamada fue buena, aunque tardara más (eso lo cuenta la duración).
- **Con el circuito abierto, el error es `circuito_abierto`**: no se llamó. En el panel se distingue "estadísticas falla" de "Django ha dejado de llamarle".

### 2.5 Estadísticas: la identidad en el *span*, nunca el *token*

Del otro lado, la dependencia que ya sabe quién llama (`acceso_al_resumen`, 123) deja la identidad en el *span* de la petición y el camino en `request.state` para el RED (§4.3):

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py b/estadisticas/estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py
index f7acea8..c0c72fd 100644
--- a/estadisticas/estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py
+++ b/estadisticas/estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py
@@ -11,13 +11,17 @@
 #
 # El control de acceso mira el actor ACTUAL (el `act` de fuera) y la persona; los `act` de dentro (quién actuó antes)
 # solo van a la auditoría. RFC 8693 §4.1: los actores anteriores son informativos, no cuentan para decidir.
+#
+# Módulo 124: la identidad, también en la traza (atributos del span de la petición: client_id, la cadena de act y si
+# es en nombre de alguien; nunca el token) y en las métricas RED (el camino, rest-m2m o rest-obo, en request.state).
 import logging
 from contextlib import AbstractAsyncContextManager
 from dataclasses import dataclass
 from typing import Annotated
 
-from fastapi import Depends, HTTPException, status
+from fastapi import Depends, HTTPException, Request, status
 from fastapi.security import HTTPAuthorizationCredentials
+from opentelemetry import trace
 from starlette.concurrency import run_in_threadpool
 
 from estadisticas.ajustes import Ajustes, ajustes
@@ -31,6 +35,7 @@ from estadisticas.infrastructure.api.dependencies.servicio_actual import (
     token_no_vale,
 )
 from estadisticas.infrastructure.security.token_de_servicio import EnNombreDe, ValidadorDeServicio
+from estadisticas.infrastructure.telemetry import red
 
 logger = logging.getLogger(__name__)
 SCOPE_DE_SERVICIO = "estadisticas:informes"
@@ -51,6 +56,7 @@ Membresias = Annotated[AbstractAsyncContextManager[IMembresiaQueryService], Depe
 
 
 async def acceso_al_resumen(
+    request: Request,
     hogar_id: int,
     credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
     validador: Annotated[ValidadorDeServicio, Depends(container.validador_de_servicio)],
@@ -64,7 +70,15 @@ async def acceso_al_resumen(
 ) -> Acceso:
     # En el threadpool: validar puede descargar el JWKS del authorization server (urllib, síncrono)
     llamante = await run_in_threadpool(quien_llama, credenciales, validador)
-    if not isinstance(llamante, EnNombreDe):
+    delegado = isinstance(llamante, EnNombreDe)
+    request.state.camino = red.REST_OBO if delegado else red.REST_M2M
+    span = trace.get_current_span()
+    span.set_attribute("gastos.camino", request.state.camino)
+    span.set_attribute("gastos.identidad.client_id", llamante.client_id)
+    span.set_attribute("gastos.identidad.en_nombre_de", delegado)
+    if delegado:
+        span.set_attribute("gastos.identidad.act", llamante.cadena)
+    if not delegado:
         exigir_scope(llamante.client_id, llamante.scopes, SCOPE_DE_SERVICIO)
         return Acceso(llamante.client_id, llamante.jti, llamante.client_id)
     # En nombre de una persona: el actor de ahora, y solo él
```

- **`gastos.identidad.client_id`**: el cliente OAuth que llama (`gastos-backend`).
- **`gastos.identidad.en_nombre_de`**: si es un *token* delegado (123).
- **`gastos.identidad.act`**: la cadena de actores (`gastos-backend ← maquetador` si hay `act` anidado). Solo para leerla: para decidir sigue contando solo el de fuera.
- **Ni el *token* ni el `sub` de la persona.** El `sub` es un dato personal, y la traza la ve mucha más gente que la auditoría (que lo tiene, con el `jti`, para cruzarla con la del AS).

### 2.6 Los tests: lo que cruza la red, en cada servicio

Una traza de verdad cruza tres procesos con tres entornos de Python: un test de un solo proceso no puede tenerla entera (eso lo hace el E2E, §6). Lo que sí puede cada servicio es comprobar **su frontera**, con OpenTelemetry en memoria: que lo que recibe el otro lado (la *metadata* de gRPC, la cabecera HTTP, la cabecera AMQP) es el contexto del *span* de cliente o de productor, hijo del que estaba en curso; y que quien recibe continúa la traza.

Django, los caminos síncronos, con el otro lado de verdad en un puerto libre (el servidor gRPC con mTLS del 120 y un HTTPS con mTLS que hace de interno):

```python
# backend/informes/tests/infrastructure/test_trazas_entre_servicios.py
"""La traza y el RED de los caminos síncronos de Django (módulo 124), con OpenTelemetry en memoria (la fixture
`telemetria`) y el otro lado de verdad en un puerto libre: un servidor gRPC con mTLS (el del maquetador) y un HTTPS con
mTLS (el interno de estadísticas). Lo que se comprueba es lo que cruza la red: el `traceparent` que recibe el otro
servicio es el del span de cliente de Django, hijo del span que estaba en curso (la petición de la vista previa o la
tarea del informe). Lo que hace el otro lado con él (continuar la traza) lo prueban sus tests."""

import grpc
import pytest
from django.core.cache import cache
from opentelemetry import trace

from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
from core.infrastructure.telemetry import red
from core.tests import pki
from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
from informes.infrastructure.estadisticas.estadisticas_por_http import (
    SCOPES_DE_SERVICIO,
    EstadisticasPorHttp,
    Transitorio,
)
from informes.tests.infrastructure.estadisticas.test_estadisticas_por_https import interno  # noqa: F401 — fixture
from informes.tests.infrastructure.grpc.test_maquetador_grpc import adapter as adapter_grpc
from informes.tests.infrastructure.grpc.test_maquetador_grpc import datos, servidor  # noqa: F401 — fixture

tracer = trace.get_tracer("pruebas")
CLIENTE = "gastos.camino.cliente.duracion"


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el estado de los circuitos


def partes(traceparent: str) -> tuple[str, str]:
    """00-<trace_id>-<span_id del padre>-<flags> → (trace_id, span_id)."""
    version, traza, padre, _flags = traceparent.split("-")
    assert version == "00"
    return traza, padre


def de_la_traza(telemetria, traza: str):
    return [s for s in telemetria.spans() if f"{s.context.trace_id:032x}" == traza]


@pytest.fixture
def medidas(telemetria):
    """Las medidas de un camino desde que empezó el test: {atributos: cuántas}. El lector de métricas es acumulativo
    (lleva las de toda la sesión), así que se resta lo que había."""
    antes = {k: v[0] for k, v in telemetria.metrica(CLIENTE).items()}

    def _medidas(camino: str) -> dict:
        ahora = {k: v[0] - antes.get(k, 0) for k, v in telemetria.metrica(CLIENTE).items()}
        return {k: n for k, n in ahora.items() if n and ("gastos.camino", camino) in k}

    return _medidas


# ── gRPC: Django → maquetador ──
def test_grpc_el_traceparent_viaja_en_la_metadata_y_cuelga_de_la_peticion(telemetria, servidor):  # noqa: F811
    servicer, destino = servidor
    with tracer.start_as_current_span("GET vista-previa") as peticion:
        adapter_grpc(destino).pdf(datos())

    traza, padre = partes(servicer.metadatos[0]["traceparent"])
    assert traza == f"{peticion.get_span_context().trace_id:032x}"  # la misma traza que la petición
    [cliente] = [s for s in de_la_traza(telemetria, traza) if s.kind is trace.SpanKind.CLIENT]
    assert f"{cliente.context.span_id:016x}" == padre  # el maquetador cuelga del span de cliente de gRPC…
    assert cliente.parent.span_id == peticion.get_span_context().span_id  # …que cuelga de la petición
    assert cliente.attributes["rpc.method"] == "MaquetarInforme"
    assert "authorization" not in str(cliente.attributes).lower()  # el token, nunca en la traza


def test_grpc_red_con_el_codigo_de_la_llamada(medidas, servidor):  # noqa: F811
    servicer, destino = servidor
    adapter_grpc(destino).pdf(datos())
    servicer.fallos = [grpc.StatusCode.RESOURCE_EXHAUSTED]  # load shedding: no se reintenta
    with pytest.raises(MaquetadorNoDisponibleException):
        adapter_grpc(destino).pdf(datos())

    base = (("gastos.camino", "grpc"), ("gastos.destino", "maquetador"), ("gastos.operacion", "MaquetarInforme"))
    assert medidas("grpc") == {
        (*base, ("resultado", "ok")): 1,
        (("error.type", "RESOURCE_EXHAUSTED"), *base, ("resultado", "error")): 1,
    }


def test_grpc_con_el_circuito_abierto_el_error_es_el_circuito(medidas, servidor):  # noqa: F811
    servicer, destino = servidor
    servicer.fallos = [grpc.StatusCode.DEADLINE_EXCEEDED]
    a = adapter_grpc(destino, umbral=1)
    for _ in range(2):
        with pytest.raises(MaquetadorNoDisponibleException):
            a.pdf(datos())
    errores = {dict(k)["error.type"] for k in medidas("grpc") if ("resultado", "error") in k}
    assert errores == {"DEADLINE_EXCEEDED", "circuito_abierto"}
    assert len(servicer.peticiones) == 1  # la segunda ni salió


# ── REST: Django → estadísticas (interno, mTLS) ──
def adapter_http(url: str, camino: str = red.REST_M2M) -> EstadisticasPorHttp:
    return EstadisticasPorHttp(
        url,
        auth=AuthDeServicio(TokensDeServicioFake(), "https://estadisticas.gastos.internal", SCOPES_DE_SERVICIO),
        camino=camino,
        circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
        tls=TlsDeServicio(pki.directorio() / "backend"),
        dormir=lambda s: None,
    )


@pytest.mark.parametrize("camino", [red.REST_M2M, red.REST_OBO])
def test_rest_el_traceparent_viaja_en_la_cabecera_con_el_camino(telemetria, medidas, interno, camino):  # noqa: F811
    https = interno()
    with tracer.start_as_current_span("informe del día 1") as tarea:
        adapter_http(https.url, camino).del_mes(7, Mes(2026, 10))

    traza, padre = partes(https.cabeceras[0]["traceparent"])
    assert traza == f"{tarea.get_span_context().trace_id:032x}"
    spans = {s.name: s for s in de_la_traza(telemetria, traza)}
    agrupa = spans["estadisticas resumen-informe"]
    assert agrupa.attributes["gastos.camino"] == camino and agrupa.parent.span_id == tarea.get_span_context().span_id
    [http] = [s for s in spans.values() if s.kind is trace.SpanKind.CLIENT]
    assert f"{http.context.span_id:016x}" == padre and http.parent.span_id == agrupa.context.span_id
    assert "authorization" not in {k.lower() for k in http.attributes}
    [(clave, n)] = medidas(camino).items()
    assert n == 1 and ("resultado", "ok") in clave and ("gastos.destino", "estadisticas") in clave


def test_rest_red_con_el_estado_http(medidas):
    import httpx

    def contesta(peticion: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "no"})

    a = EstadisticasPorHttp(
        "https://estadisticas.test",
        auth=AuthDeServicio(TokensDeServicioFake(), "https://estadisticas.gastos.internal", SCOPES_DE_SERVICIO),
        circuito=CircuitBreaker("estadisticas:prueba-403", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
        transporte=httpx.MockTransport(contesta),
    )
    with pytest.raises(EstadisticasNoDisponiblesException):
        a.del_mes(7, Mes(2026, 10))
    [clave] = medidas(red.REST_M2M)
    assert ("error.type", "403") in clave and ("resultado", "error") in clave
```

Los servidores de prueba del 119 y el 120 guardan también la *metadata* y las cabeceras de cada petición, para poder leer el `traceparent`:

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
index fc60b37..83cd37e 100644
--- a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
+++ b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
@@ -28,13 +28,15 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
         self.autorizaciones: list[str | None] = []  # la cabecera authorization de cada una
         self.rechaza: set[str] = set()  # las cabeceras authorization que responde con UNAUTHENTICATED
         self.identidades: list[list[str]] = []  # las del certificado de cliente de cada una (el SAN)
+        self.metadatos: list[dict] = []  # la metadata entera de cada una (módulo 124: el traceparent)
         self._lock = threading.Lock()
 
     def MaquetarInforme(self, request, context):  # noqa: N802 — el nombre del RPC
         with self._lock:
             self.peticiones.append(request)
             self.deadlines.append(context.time_remaining())
-            autorizacion = dict(context.invocation_metadata()).get("authorization")
+            self.metadatos.append(dict(context.invocation_metadata()))
+            autorizacion = self.metadatos[-1].get("authorization")
             self.autorizaciones.append(autorizacion)
             self.identidades.append([i.decode() for i in context.peer_identities() or ()])
             fallo = self.fallos.pop(0) if self.fallos else None
```

```diff
diff --git a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
index 0b4adae..6dfbf7c 100644
--- a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
+++ b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
@@ -34,12 +34,14 @@ class Interno:
 
     def __init__(self, tls: Path):
         self.clientes: list[str] = []
+        self.cabeceras: list[dict] = []  # las de cada petición (módulo 124: el traceparent)
         interno = self
 
         class Manejador(BaseHTTPRequestHandler):
             def do_GET(self):  # noqa: N802
                 sujeto = dict(x[0] for x in self.connection.getpeercert()["subject"])
                 interno.clientes.append(sujeto["commonName"])
+                interno.cabeceras.append({k.lower(): v for k, v in self.headers.items()})
                 cuerpo = json.dumps(RESUMEN).encode()
                 self.send_response(200)
                 self.send_header("Content-Type", "application/json")
```

La ida por la cola, contra RabbitMQ de verdad: el encargo guarda en el *outbox* el `traceparent` de quien lo pidió y el *relay*, más tarde, publica como su hijo:

```python
# backend/eventos/tests/infrastructure/rabbitmq/test_trazas_de_los_comandos.py
"""La ida por la cola con su traza (módulo 124), contra RabbitMQ de verdad y con OpenTelemetry en memoria: el encargo
guarda en el outbox el traceparent de quien lo pidió (en la misma transacción) y el relay, más tarde y en otro proceso,
lo publica como hijo de esa traza y pone el suyo en las cabeceras del mensaje: el maquetador colgará de él."""

from opentelemetry import trace

from conftest import HogarFactory
from core.domain.vo.mes import Mes
from eventos.infrastructure.relay.publicar_lote import publicar_comandos
from eventos.models import EventoPendiente as EventoPendienteModel
from eventos.tests.infrastructure.rabbitmq.broker import conectar, esperar
from eventos.tests.infrastructure.rabbitmq.test_comandos_rabbitmq import encargar  # noqa: F401 — fixture
from informes.application.encargar_informe_use_case.dtos.encargar_informe_input_dto import EncargarInformeInputDTO
from informes.tests.infrastructure.test_trazas_entre_servicios import de_la_traza, partes

tracer = trace.get_tracer("pruebas")
OCT = Mes(2026, 10)


def test_el_encargo_cuelga_de_quien_lo_pidio_y_su_traceparent_va_en_el_mensaje(
    vhost,
    encargar,  # noqa: F811
    telemetria,
):
    hogar = HogarFactory()
    with tracer.start_as_current_span("POST informes") as peticion:
        salida = encargar.ejecutar(EncargarInformeInputDTO(hogar.pk, OCT))
    traza = f"{peticion.get_span_context().trace_id:032x}"
    [fila] = EventoPendienteModel.objects.filter(destino="rabbitmq")
    assert partes(fila.traceparent)[0] == traza  # guardado con el mensaje, en la misma transacción

    c = conectar("gastos-comandos", vhost)
    assert publicar_comandos(c, usuario="gastos-comandos") == 1  # el relay, más tarde y en otro proceso
    c.release()

    m = esperar("maquetador.encargos", vhost, usuario="maquetador")
    traza_del_mensaje, padre = partes(m.properties["application_headers"]["traceparent"])
    [publicacion] = [s for s in de_la_traza(telemetria, traza) if s.name == "publish maquetador.encargos"]
    assert traza_del_mensaje == traza and f"{publicacion.context.span_id:016x}" == padre
    assert publicacion.kind is trace.SpanKind.PRODUCER
    assert publicacion.attributes["messaging.message.conversation_id"] == salida.trabajo_id
    clave = next(k for k in telemetria.metrica("gastos.camino.cliente.duracion") if ("gastos.camino", "amqp") in k)
    assert dict(clave)["gastos.destino"] == "maquetador.encargos" and dict(clave)["resultado"] == "ok"
```

Y la vuelta: una respuesta con el `traceparent` que pondría el maquetador, procesada como su hija, con el `trabajo_id` y el `trace_id` en el *log* de error de la que va a la DLQ. Este archivo y el anterior importan `de_la_traza` (el anterior, también `partes`) del de los caminos síncronos (`informes/tests/infrastructure/test_trazas_entre_servicios.py`, el primero de esta sección): con otro nombre o en otra carpeta, el `import` falla:

```python
# backend/informes/tests/infrastructure/cola/test_trazas_de_la_cola.py
"""La traza de las respuestas del maquetador (módulo 124), contra RabbitMQ de verdad y con OpenTelemetry en memoria: la
respuesta trae el traceparent de la publicación del maquetador y Django la procesa como su hija, con el trabajo_id en
los logs. La ida (el encargo por el outbox y el relay), en eventos/tests/infrastructure/rabbitmq/."""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from opentelemetry import trace

from conftest import HogarFactory
from core.infrastructure.logging.request_id import RequestIdFilter
from eventos.tests.infrastructure.rabbitmq.broker import conectar
from informes.infrastructure.cola import mensajes
from informes.infrastructure.database.models.informe_mensual_model import InformeMensual
from informes.infrastructure.storage.entregas_en_el_almacen import ruta_de_entrega
from informes.tests.infrastructure.cola.test_cola_rabbitmq import OCT, escuchar
from informes.tests.infrastructure.test_trazas_entre_servicios import de_la_traza

TRAZA_DEL_MAQUETADOR = "4bf92f3577b34da6a3ce929d0e0e4736"  # la de un encargo, puesta a mano como la pondría él
PUBLICACION_DEL_MAQUETADOR = "00f067aa0ba902b7"


class Registros(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.vistos: list[logging.LogRecord] = []

    def emit(self, record):
        self.vistos.append(record)


def contestar_con_traza(vhost, tipo, cuerpo, trabajo):
    """Una respuesta como la publica el maquetador: con su traceparent en las cabeceras."""
    import amqp

    c = conectar("maquetador", vhost)
    try:
        canal = c.channel()
        canal.confirm_select()
        m = amqp.Message(
            cuerpo, content_type="application/json", correlation_id=trabajo, type=tipo, user_id="maquetador",
            message_id=str(uuid.uuid4()), delivery_mode=2,
            application_headers={"traceparent": f"00-{TRAZA_DEL_MAQUETADOR}-{PUBLICACION_DEL_MAQUETADOR}-01"},
        )  # fmt: skip
        canal.basic_publish_confirm(m, exchange="gastos.informes.respuestas", routing_key="gastos.informes.respuestas")
    finally:
        c.release()


@pytest.mark.django_db(transaction=True)
def test_la_respuesta_se_procesa_en_la_traza_del_maquetador_con_el_trabajo_en_los_logs(vhost, telemetria):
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
    contestar_con_traza(vhost, mensajes.MAQUETADO, bueno, trabajo)
    contestar_con_traza(vhost, mensajes.MAQUETADO, b"{roto", trabajo)  # a la DLQ: con su log de error

    registros = Registros()
    registros.addFilter(RequestIdFilter())  # el filtro del handler de consola de LOGGING: traza, span, trabajo_id
    consumidor = logging.getLogger("informes.infrastructure.consumidores.respuestas_del_maquetador")
    consumidor.addHandler(registros)
    try:
        resultados, _ = escuchar(vhost, 3)
    finally:
        consumidor.removeHandler(registros)

    assert resultados == ["aceptada", "dlq"]
    procesados = [s for s in de_la_traza(telemetria, TRAZA_DEL_MAQUETADOR) if s.name.startswith("process ")]
    assert [s.attributes["gastos.resultado"] for s in procesados] == ["aceptada", "dlq"]
    assert all(f"{s.parent.span_id:016x}" == PUBLICACION_DEL_MAQUETADOR for s in procesados)
    assert all(s.kind is trace.SpanKind.CONSUMER for s in procesados)
    [error] = [r for r in registros.vistos if "a la DLQ" in r.getMessage()]
    assert error.trabajo_id == trabajo and error.traza == TRAZA_DEL_MAQUETADOR  # en el JSON: trabajo_id y trace_id
    servidor = telemetria.metrica("gastos.camino.servidor.duracion")
    assert any(("error.type", "dlq") in k and ("gastos.camino", "amqp") in k for k in servidor)
```

En el maquetador, una *fixture* de sesión con los tres exportadores en memoria (trazas, métricas y *logs*: los proveedores globales de OpenTelemetry se fijan una vez por proceso) y los tests de sus dos puertas:

```diff
diff --git a/maquetador/tests/infrastructure/conftest.py b/maquetador/tests/infrastructure/conftest.py
index f5e5bf5..d448d5b 100644
--- a/maquetador/tests/infrastructure/conftest.py
+++ b/maquetador/tests/infrastructure/conftest.py
@@ -194,3 +194,50 @@ def pki(tmp_path_factory) -> Pki:
         "gastos-backend-otra-clave": _cliente(ca.emitir(buena, backend), confianza),  # ejercicio 1: otra emisión
     }
     return Pki(directorio, clientes)
+
+
+# ── OpenTelemetry en memoria (módulo 124) ──
+class Telemetria:
+    """Lo que ha generado el código bajo prueba: spans, métricas y logs."""
+
+    def __init__(self, trazas, metricas, logs):
+        self._trazas, self._metricas, self._logs = trazas, metricas, logs
+
+    def spans(self, nombre=None):
+        return [s for s in self._trazas.get_finished_spans() if nombre is None or s.name == nombre]
+
+    def logs(self):
+        return [r.log_record for r in self._logs.get_finished_logs()]
+
+    def metrica(self, nombre) -> dict:
+        """{atributos (tupla ordenada): cuántas medidas} de un histograma; acumulativo en toda la sesión."""
+        datos = self._metricas.get_metrics_data()
+        valores = {}
+        for rm in datos.resource_metrics if datos else []:
+            for sm in rm.scope_metrics:
+                for m in sm.metrics:
+                    if m.name == nombre:
+                        for p in m.data.data_points:
+                            valores[tuple(sorted(p.attributes.items()))] = p.count
+        return valores
+
+
+@pytest.fixture(scope="session")
+def _telemetria_sesion():
+    # Los proveedores globales de OpenTelemetry se fijan UNA vez por proceso: el primer test que los pide los configura
+    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
+    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
+    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
+
+    from maquetador.infrastructure.telemetry import telemetria
+
+    trazas, metricas, logs = InMemorySpanExporter(), InMemoryMetricReader(), InMemoryLogRecordExporter()
+    assert telemetria.configurar("maquetador-tests", exportador=trazas, lector=metricas, exportador_logs=logs)
+    return Telemetria(trazas, metricas, logs)
+
+
+@pytest.fixture
+def telemetria(_telemetria_sesion):
+    _telemetria_sesion._trazas.clear()
+    _telemetria_sesion._logs.clear()
+    return _telemetria_sesion
```

```python
# maquetador/tests/infrastructure/telemetry/test_trazas_y_red.py
"""Las dos puertas del maquetador continúan la traza de quien llama y miden su RED (módulo 124), con OpenTelemetry en
memoria: gRPC con el traceparent en la metadata (como lo pone la instrumentación de Django) y la cola con el
traceparent en las cabeceras del encargo (como lo pone el relay). La respuesta lleva el suyo, para Django."""

import asyncio
import logging

import grpc
import pytest

from maquetador.infrastructure.telemetry import red
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.infrastructure.cola.conftest import (  # noqa: F401 — fixtures
    ajustes,
    almacen,
    consumidor,
    encargo,
    esperar_mensaje,
    mensaje,
    publicar_encargo,
    vhost,
)
from tests.infrastructure.conftest import AUTORIZADO
from tests.infrastructure.grpc.conftest import arrancar, maquetar  # noqa: F401 — arrancar, fixture
from tests.infrastructure.grpc.peticion import peticion

TRAZA, PADRE = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
TRACEPARENT = f"00-{TRAZA}-{PADRE}-01"
SERVIDOR = "gastos.camino.servidor.duracion"


@pytest.fixture
def nuevas(telemetria):
    """Las medidas de un histograma desde que empezó el test (el lector es acumulativo)."""
    antes = {n: telemetria.metrica(n) for n in (SERVIDOR, "gastos.camino.cliente.duracion")}

    def _nuevas(nombre=SERVIDOR) -> dict:
        return {
            k: n - antes[nombre].get(k, 0) for k, n in telemetria.metrica(nombre).items() if n != antes[nombre].get(k)
        }

    return _nuevas


def de_la_traza(telemetria):
    return [s for s in telemetria.spans() if f"{s.context.trace_id:032x}" == TRAZA]


# ── gRPC ──
async def test_grpc_el_span_del_servidor_cuelga_del_de_django(telemetria, nuevas, arrancar):  # noqa: F811
    canal = await arrancar(GeneradorFake(b"%PDF-1.7 de prueba"))
    await maquetar(canal, peticion(datos_de_octubre()), metadata=(*AUTORIZADO, ("traceparent", TRACEPARENT)))

    [servidor] = [s for s in de_la_traza(telemetria) if s.name.endswith("/MaquetarInforme")]
    assert f"{servidor.parent.span_id:016x}" == PADRE  # el span de cliente de gRPC de Django
    assert "authorization" not in str(servidor.attributes).lower()
    base = (("gastos.camino", "grpc"), ("gastos.operacion", "MaquetarInforme"))
    assert nuevas() == {(*base, ("resultado", "ok")): 1}


async def test_grpc_las_llamadas_rechazadas_tambien_cuentan(telemetria, nuevas, arrancar):  # noqa: F811
    canal = await arrancar(GeneradorFake())
    with pytest.raises(grpc.aio.AioRpcError) as sin_token:
        await maquetar(canal, peticion(datos_de_octubre()), metadata=())
    with pytest.raises(grpc.aio.AioRpcError) as otro_servicio:
        await maquetar(arrancar.conectar("otro-servicio"), peticion(datos_de_octubre()))

    assert sin_token.value.code() is grpc.StatusCode.UNAUTHENTICATED
    assert otro_servicio.value.code() is grpc.StatusCode.PERMISSION_DENIED
    errores = {dict(k)["error.type"]: n for k, n in nuevas().items()}
    assert errores == {"UNAUTHENTICATED": 1, "PERMISSION_DENIED": 1}  # la alerta de autenticación entre servicios


# ── La cola ──
async def test_la_cola_continua_la_traza_del_relay_y_la_pasa_a_la_respuesta(vhost, almacen, telemetria, nuevas, caplog):  # noqa: F811
    caplog.set_level(logging.INFO)  # el «Trabajo … maquetado» es INFO
    trabajo, cuerpo = encargo(almacen)
    m = mensaje(cuerpo, trabajo)
    m.headers["traceparent"] = TRACEPARENT  # como lo pone el relay de Django: el de su span de publicación
    c = consumidor(ajustes(vhost, almacen))
    await c.conectar()
    parar = asyncio.Event()
    tarea = asyncio.create_task(c.escuchar(parar))
    await publicar_encargo(vhost, m)
    respuesta = await esperar_mensaje(vhost, "gastos.informes.respuestas", usuario="gastos-respuestas")
    parar.set()
    await tarea
    await c.cerrar()

    spans = {s.name: s for s in de_la_traza(telemetria)}
    proceso, publicacion = spans["process maquetador.encargos"], spans["publish gastos.informes.respuestas"]
    assert f"{proceso.parent.span_id:016x}" == PADRE and proceso.attributes["gastos.resultado"] == "maquetado"
    assert publicacion.parent.span_id == proceso.context.span_id
    assert respuesta.headers["traceparent"] == f"00-{TRAZA}-{publicacion.context.span_id:016x}-01"
    [log] = [r for r in telemetria.logs() if "maquetado" in str(r.body)]
    assert log.attributes["trabajo_id"] == trabajo and f"{log.trace_id:032x}" == TRAZA
    assert nuevas() == {(("gastos.camino", "amqp"), ("gastos.operacion", m.type), ("resultado", "ok")): 1}
    [cliente] = nuevas("gastos.camino.cliente.duracion")
    assert ("gastos.destino", "gastos.informes.respuestas") in cliente and red.CLIENTE == "cliente"
```

En estadísticas, lo mismo: la *fixture* de sesión (que también usa el test de trazas del 89, que deja de configurar la suya) y el interno continuando la traza de Django con la identidad en el *span*:

```python
# estadisticas/tests/conftest.py
"""Lo común a todos los tests: el event loop de los tests asíncronos y OpenTelemetry en memoria para los que lo miran
(módulos 89 y 124)."""

import pytest


@pytest.fixture
def anyio_backend():
    """Los tests marcados con pytest.mark.anyio, en asyncio (el event loop de uvicorn); sin esto, anyio los repetiría
    también con trio."""
    return "asyncio"


class Telemetria:
    """Lo que ha generado el código bajo prueba: spans y medidas de los histogramas."""

    def __init__(self, trazas, metricas):
        self._trazas, self._metricas = trazas, metricas

    def spans(self, nombre=None):
        return [s for s in self._trazas.get_finished_spans() if nombre is None or s.name == nombre]

    def metrica(self, nombre) -> dict:
        """{atributos (tupla ordenada): cuántas medidas} de un histograma; acumulativo en toda la sesión."""
        datos = self._metricas.get_metrics_data()
        valores = {}
        for rm in datos.resource_metrics if datos else []:
            for sm in rm.scope_metrics:
                for m in sm.metrics:
                    if m.name == nombre:
                        for p in m.data.data_points:
                            valores[tuple(sorted(p.attributes.items()))] = p.count
        return valores


@pytest.fixture(scope="session")
def _telemetria_sesion():
    # Los proveedores globales se fijan UNA vez por proceso: el primer test que los pide los configura para todos
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from estadisticas.infrastructure.telemetry import telemetria

    trazas, metricas = InMemorySpanExporter(), InMemoryMetricReader()
    assert telemetria.configurar("estadisticas-test", exportador=trazas, lector_metricas=metricas)
    return Telemetria(trazas, metricas)


@pytest.fixture
def telemetria(_telemetria_sesion):
    _telemetria_sesion._trazas.clear()
    return _telemetria_sesion


@pytest.fixture
def nuevas(telemetria):
    """Las medidas de un histograma desde que empezó el test (el lector es acumulativo)."""
    nombres = ("gastos.camino.servidor.duracion", "gastos.camino.cliente.duracion")
    antes = {n: telemetria.metrica(n) for n in nombres}

    def _nuevas(nombre="gastos.camino.servidor.duracion") -> dict:
        ahora = telemetria.metrica(nombre)
        return {k: n - antes[nombre].get(k, 0) for k, n in ahora.items() if n != antes[nombre].get(k)}

    return _nuevas
```

```diff
diff --git a/estadisticas/tests/infrastructure/telemetry/test_trazas_otel.py b/estadisticas/tests/infrastructure/telemetry/test_trazas_otel.py
index dd54305..f8f46f0 100644
--- a/estadisticas/tests/infrastructure/telemetry/test_trazas_otel.py
+++ b/estadisticas/tests/infrastructure/telemetry/test_trazas_otel.py
@@ -5,18 +5,14 @@ para esto no hacen falta ni Kafka ni PostgreSQL.
 """
 
 import pytest
-from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
 
-from estadisticas.infrastructure.telemetry import telemetria
 from estadisticas.infrastructure.telemetry.trazas_otel import TrazasOTel
-from tests.fakes.mundo import Mundo, lote, movimiento
+from tests.fakes.mundo import Mundo, lote, mensaje, movimiento
 
 
-@pytest.fixture(scope="module")
-def spans():
-    exportador = InMemorySpanExporter()
-    assert telemetria.configurar("estadisticas-test", exportador=exportador)
-    return exportador
+@pytest.fixture
+def spans(telemetria):
+    return telemetria._trazas  # el exportador en memoria (tests/conftest.py)
 
 
 @pytest.mark.anyio
@@ -33,7 +29,23 @@ async def test_el_span_de_procesar_cuelga_del_de_publicar(spans):
     assert span.attributes["estadisticas.resultado"] == "guardado"
 
 
-def test_la_api_da_un_span_por_consulta(spans):
+@pytest.mark.anyio
+async def test_modulo_124_el_red_de_kafka_cuenta_lo_aparcado_como_error(spans, nuevas):
+    """Cuenta INTENTOS, como los spans: un lote con un venenoso se aplica deprisa, falla en él (se deshace entero)
+    y se repite con cuidado. El bueno sale dos veces; el venenoso, una con la excepción del primer intento y otra
+    aparcado."""
+    mundo = Mundo()
+    roto = mensaje("gastos.movimientos", "8", b"{no es json", 1, offset=42)  # nunca se podrá aplicar: aparcado
+    await mundo.procesar_lote(trazas=TrazasOTel()).ejecutar(lote([movimiento(7, offset=41), roto]))
+    base = (("gastos.camino", "kafka"), ("gastos.operacion", "gastos.movimientos"))
+    assert nuevas() == {
+        (*base, ("resultado", "ok")): 2,
+        (("error.type", "_HayVenenososException"), *base, ("resultado", "error")): 1,
+        (("error.type", "aparcado"), *base, ("resultado", "error")): 1,
+    }
+
+
+def test_la_api_da_un_span_por_consulta(telemetria):
     """El motor asíncrono también: el instrumentor envolvió create_async_engine, y el lifespan lo llama después."""
     from fastapi.testclient import TestClient
 
@@ -41,5 +53,5 @@ def test_la_api_da_un_span_por_consulta(spans):
 
     with TestClient(app) as cliente:  # el lifespan crea el motor ahora, con la telemetría ya configurada
         assert cliente.get("/estadisticas/v1/salud").status_code == 200
-    consultas = [s.attributes.get("db.statement", "") for s in spans.get_finished_spans()]
+    consultas = [s.attributes.get("db.statement", "") for s in telemetria.spans()]
     assert any(c.startswith("SELECT max(progreso.marca)") for c in consultas)  # la de /salud, con la AsyncSession
```

```python
# estadisticas/tests/infrastructure/api/v1/test_interno_trazas_y_red.py
"""El endpoint interno continúa la traza de Django y la etiqueta con la identidad (módulo 124): el span de la petición
cuelga del span de cliente de httpx de Django (el traceparent de la cabecera) y lleva client_id, si es en nombre de
alguien y la cadena de act (nunca el token). Y su RED, por camino: rest-m2m o rest-obo según el token."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.app import crear_app_interna
from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.api.v1.test_api import miembro

TRAZA, PADRE = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
RUTA = "/interno/hogares/{hogar_id}/resumen-informe"  # la plantilla de la ruta en su router (sin /estadisticas/v1)


@pytest.fixture
def cliente(telemetria):
    """Una aplicación interna creada con OpenTelemetry ya activo (instrumentar_api solo instrumenta así)."""
    app = crear_app_interna()
    app.dependency_overrides[cliente_con_certificado] = lambda: "gastos-backend"
    app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 11, 1))
    with TestClient(app) as c:  # con el lifespan: el motor asíncrono
        yield c


def get(cliente, token=None, hogar=1):
    cabeceras = {"traceparent": f"00-{TRAZA}-{PADRE}-01"}
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    return cliente.get(f"/estadisticas/v1/interno/hogares/{hogar}/resumen-informe", params={"mes": "2026-10"},
                       headers=cabeceras)  # fmt: skip


def servidor(telemetria):
    [span] = [
        s for s in telemetria.spans()
        if f"{s.context.trace_id:032x}" == TRAZA and s.kind.name == "SERVER"
    ]  # fmt: skip
    return span


def test_en_nombre_de_una_persona(cliente, telemetria, nuevas, token_de_servicio):
    miembro(5)
    token = token_de_servicio(sub="5", act={"sub": "gastos-backend", "act": {"sub": "maquetador"}}, scope="gastos:leer")
    assert get(cliente, token).status_code == 200

    span = servidor(telemetria)
    assert f"{span.parent.span_id:016x}" == PADRE  # cuelga de la llamada de Django
    assert span.attributes["gastos.camino"] == "rest-obo" and span.attributes["gastos.identidad.en_nombre_de"]
    assert span.attributes["gastos.identidad.client_id"] == "gastos-backend"
    assert span.attributes["gastos.identidad.act"] == "gastos-backend ← maquetador"
    assert token not in str(span.attributes)
    assert nuevas() == {(("gastos.camino", "rest-obo"), ("gastos.operacion", RUTA), ("resultado", "ok")): 1}


def test_en_su_propio_nombre(cliente, telemetria, nuevas, token_de_servicio):
    assert get(cliente, token_de_servicio()).status_code == 200
    span = servidor(telemetria)
    assert span.attributes["gastos.camino"] == "rest-m2m" and not span.attributes["gastos.identidad.en_nombre_de"]
    assert "gastos.identidad.act" not in span.attributes
    assert nuevas() == {(("gastos.camino", "rest-m2m"), ("gastos.operacion", RUTA), ("resultado", "ok")): 1}


def test_sin_token_cuenta_como_error_de_autenticacion(cliente, nuevas, token_de_servicio):
    miembro(5, hogar_id=1)
    assert get(cliente).status_code == 401
    assert (
        get(cliente, token_de_servicio(sub="6", act={"sub": "gastos-backend"}, scope="gastos:leer")).status_code == 404
    )
    assert nuevas() == {
        (("error.type", "401"), ("gastos.camino", "rest"), ("gastos.operacion", RUTA), ("resultado", "error")): 1,
        (("error.type", "404"), ("gastos.camino", "rest-obo"), ("gastos.operacion", RUTA), ("resultado", "error")): 1,
    }
```

- **`assert token not in str(span.attributes)`** y **`"authorization" not in …`** en los tres servicios: la regla del §0 escrita como test.
- **Los tres usan el mismo `traceparent` de ejemplo** (el de la especificación de W3C): lo que importa es que el padre del *span* del servidor sea **ese** `parent-id`.

## 3. Logs correlacionados

### 3.1 Django: `trabajo_id` en un `ContextVar` y el JSON con los nombres de todos

El `trabajo_id` se fija mientras se trata un encargo o una respuesta, y cualquier *log* de ese hilo o tarea de *asyncio* lo lleva. Un `ContextVar`, como el `request_id` del 30:

```python
# core/infrastructure/logging/correlacion.py — el trabajo en curso en los logs (módulo 124)
#
# El trace_id es de UNA ejecución: el encargo, su reintento cinco minutos después y la respuesta que llega al cabo de
# una hora son trazas distintas. Lo que las une es el trabajo_id (el correlation_id de los mensajes de la cola): con él
# en cada línea, en Loki se sigue un informe de punta a punta aunque cruce tres trazas.
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

trabajo_id_var: ContextVar[str] = ContextVar("trabajo_id", default="-")


@contextmanager
def con_trabajo(trabajo_id: str | None) -> Iterator[None]:
    """Mientras dura el bloque, los logs de este hilo (o tarea de asyncio) llevan ese trabajo_id."""
    token = trabajo_id_var.set(trabajo_id or "-")
    try:
        yield
    finally:
        trabajo_id_var.reset(token)
```

El filtro de siempre añade el *span* y el trabajo. En el registro siguen llamándose `traza` y `span` (el comentario de arriba del filtro explica por qué, desde el 84):

```diff
diff --git a/backend/core/infrastructure/logging/request_id.py b/backend/core/infrastructure/logging/request_id.py
index 9e2a986..69d67c7 100644
--- a/backend/core/infrastructure/logging/request_id.py
+++ b/backend/core/infrastructure/logging/request_id.py
@@ -6,6 +6,8 @@ from contextvars import ContextVar
 
 from opentelemetry import trace
 
+from core.infrastructure.logging.correlacion import trabajo_id_var
+
 request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
 # Lo envía el cliente o el proxy: solo se acepta con forma de id (un "\n" inyectaría líneas falsas en los logs)
 ID_VALIDO = re.compile(r"[A-Za-z0-9-]{1,64}")
@@ -18,8 +20,12 @@ class RequestIdFilter(logging.Filter):
         # de la consola. Sin OpenTelemetry activo, el span actual es "inválido" y queda "-".
         # Se llama "traza" y no "trace_id": el log que sale por OTLP ya lleva su trace_id, y un atributo
         # con el mismo nombre lo pisaría en Loki (y los logs de fuera de una traza llegarían con "-")
+        # Módulo 124: también el span (la línea exacta de la traza) y el trabajo en curso (correlacion.py). En el JSON
+        # salen como trace_id, span_id y trabajo_id, los mismos nombres que en los logs del maquetador y estadísticas
         contexto = trace.get_current_span().get_span_context()
         record.traza = format(contexto.trace_id, "032x") if contexto.is_valid else "-"
+        record.span = format(contexto.span_id, "016x") if contexto.is_valid else "-"
+        record.trabajo_id = trabajo_id_var.get()
         return True
 
 
```

Y el formateador JSON de producción los saca con los nombres que usan los otros dos servicios (`rename_fields` de python-json-logger):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -518,9 +518,13 @@ LOGGING = {
     },
     "formatters": {
         "texto": {"format": "{asctime} {levelname} {name} [{request_id}] [{traza}] {message}", "style": "{"},
+        # Módulo 124: con el span y el trabajo en curso, y los nombres de los otros servicios (trace_id, span_id). En
+        # el registro se siguen llamando traza y span: el log que sale por OTLP ya lleva su trace_id y su span_id, y
+        # un atributo con el mismo nombre los pisaría en Loki
         "json": {
             "()": "pythonjsonlogger.json.JsonFormatter",
-            "fmt": "%(asctime)s %(levelname)s %(name)s %(request_id)s %(traza)s %(message)s",
+            "fmt": "%(asctime)s %(levelname)s %(name)s %(request_id)s %(traza)s %(span)s %(trabajo_id)s %(message)s",
+            "rename_fields": {"traza": "trace_id", "span": "span_id"},
         },
     },
     "handlers": {
```

Quién fija el `trabajo_id`: el *relay*, por cada comando que publica (`BrokerRabbitMQ`, §4.2), y el consumidor de respuestas (§2.3). Un test fija los nombres de los campos, que son un contrato con las consultas de Loki:

```python
# backend/core/tests/infrastructure/logging/test_logs_correlacionados.py
"""Los logs en JSON con la traza y el trabajo en curso (módulo 124): los mismos nombres de campo que el maquetador y
estadísticas (trace_id, span_id, trabajo_id), para buscar en Loki con una sola consulta."""

import io
import json
import logging

from django.conf import settings
from opentelemetry import trace
from pythonjsonlogger.json import JsonFormatter

from core.infrastructure.logging.correlacion import con_trabajo
from core.infrastructure.logging.request_id import RequestIdFilter


def linea_json(mensaje: str) -> dict:
    """La línea que escribe el handler de consola de LOGGING con el formateador json (el de producción)."""
    formato = {k: v for k, v in settings.LOGGING["formatters"]["json"].items() if k != "()"}
    salida = io.StringIO()
    manejador = logging.StreamHandler(salida)
    manejador.setFormatter(JsonFormatter(**formato))
    manejador.addFilter(RequestIdFilter())
    registro = logging.getLogger("informes.prueba.json")
    registro.addHandler(manejador)
    registro.propagate = False
    try:
        registro.warning(mensaje)
    finally:
        registro.removeHandler(manejador)
    return json.loads(salida.getvalue())


def test_fuera_de_una_traza_y_de_un_trabajo():
    datos = linea_json("sin nada")
    assert (datos["trace_id"], datos["span_id"], datos["trabajo_id"], datos["message"]) == ("-", "-", "-", "sin nada")
    assert "traza" not in datos and "span" not in datos  # en el JSON, con los nombres de los otros servicios


def test_con_la_traza_y_el_trabajo(telemetria):
    with trace.get_tracer("pruebas").start_as_current_span("encargo") as span, con_trabajo("t-42"):
        datos = linea_json("maquetado")
    contexto = span.get_span_context()
    assert datos["trace_id"] == f"{contexto.trace_id:032x}" and datos["span_id"] == f"{contexto.span_id:016x}"
    assert datos["trabajo_id"] == "t-42" and datos["request_id"] == "-"


def test_el_trabajo_se_acaba_con_su_bloque():
    from core.infrastructure.logging.correlacion import trabajo_id_var

    with con_trabajo("t-1"):
        with con_trabajo("t-2"):
            assert trabajo_id_var.get() == "t-2"
        assert trabajo_id_var.get() == "t-1"
    assert trabajo_id_var.get() == "-"
```

### 3.2 El maquetador: JSON con la biblioteca estándar, y sus *logs* también por OTLP

Un formateador de veinte líneas no merece una dependencia. `correlacion()` calcula `trace_id`, `span_id` y `trabajo_id` **al escribir la línea**, sin dejarlos en el registro (el 🔎 del §0); `ConTrabajo` es lo único que se añade al *handler* de OTLP, porque el *log* de OTLP no sabe del trabajo:

```python
# maquetador/infrastructure/telemetry/registro.py — los logs del servicio, en texto o en JSON (módulo 124)
#
# LOG_FORMAT=json (producción, como Django): una línea JSON por log con los campos de Django y los mismos nombres:
# asctime, levelname, name, trace_id, span_id, trabajo_id y message (y exc_info si hay excepción). Con el trace_id,
# de una línea en Loki se salta a su traza en Tempo; con el trabajo_id (el correlation_id de los mensajes de la cola),
# se sigue un encargo por todas las trazas por las que pasa. Sin la variable, texto, para leerlo en la consola.
# Solo la biblioteca estándar: es un formateador de veinte líneas, no merece una dependencia.
import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from opentelemetry import trace

trabajo_id_var: ContextVar[str] = ContextVar("trabajo_id", default="-")


@contextmanager
def con_trabajo(trabajo_id: str | None) -> Iterator[None]:
    """Mientras dura el bloque, los logs de esta tarea de asyncio (o este hilo) llevan ese trabajo_id."""
    token = trabajo_id_var.set(trabajo_id or "-")
    try:
        yield
    finally:
        trabajo_id_var.reset(token)


def correlacion() -> dict:
    """El trace_id y el span_id del span en curso (o «-») y el trabajo en curso.

    Los formateadores lo calculan al escribir la línea, sin dejarlo en el registro: el log que sale por OTLP ya lleva su
    trace_id y su span_id, y un atributo con el mismo nombre los pisaría en Loki (como en Django, que los llama traza
    y span en el registro)."""
    contexto = trace.get_current_span().get_span_context()
    return {
        "trace_id": format(contexto.trace_id, "032x") if contexto.is_valid else "-",
        "span_id": format(contexto.span_id, "016x") if contexto.is_valid else "-",
        "trabajo_id": trabajo_id_var.get(),
    }


class FormatoTexto(logging.Formatter):
    def __init__(self):
        super().__init__("%(asctime)s %(levelname)s %(name)s [%(trace_id)s] [%(trabajo_id)s] %(message)s")

    def formatMessage(self, record: logging.LogRecord) -> str:  # noqa: N802 — el nombre de logging
        return self._style._fmt % (record.__dict__ | correlacion())


class FormatoJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos = {"asctime": self.formatTime(record), "levelname": record.levelname, "name": record.name}
        datos |= correlacion()
        datos["message"] = record.getMessage()
        if record.exc_info:
            datos["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False)


class ConTrabajo(logging.Filter):
    """Para el handler de OTLP: el trabajo_id como atributo del log (en Loki se busca por él)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trabajo_id = trabajo_id_var.get()
        return True


def configurar_logs(formato: str | None = None) -> None:
    """El handler de la raíz con su formato (LOG_FORMAT: texto o json). Una vez, al arrancar el proceso, antes de
    telemetria.configurar() (que añade el de OTLP)."""
    manejador = logging.StreamHandler()
    json_ = (formato or os.environ.get("LOG_FORMAT", "texto")) == "json"
    manejador.setFormatter(FormatoJson() if json_ else FormatoTexto())
    logging.basicConfig(level=logging.INFO, handlers=[manejador], force=True)
    # httpx escribe cada petición en INFO con la URL entera: la de subida del PDF es una URL prefirmada (con su firma,
    # una credencial de 15 minutos) y la del JWKS no aporta nada. Sus avisos y errores siguen saliendo
    logging.getLogger("httpx").setLevel(logging.WARNING)
```

`configurar_logs` conserva el `httpx` en WARNING del maquetador (122): httpx escribe cada petición en INFO con la URL entera, y la de subida del PDF es una URL prefirmada, con su firma. El test `test_httpx_no_escribe_las_urls_prefirmadas` de abajo lo vigila.

Y los *logs* del maquetador salen también por OTLP a Loki, como los de Django desde el 84, con el filtro que deja fuera los del propio SDK (con el *collector* caído, cada aviso sería otro envío fallido):

```diff
diff --git a/maquetador/maquetador/infrastructure/telemetry/telemetria.py b/maquetador/maquetador/infrastructure/telemetry/telemetria.py
index 70924bf..c7fabd3 100644
--- a/maquetador/maquetador/infrastructure/telemetry/telemetria.py
+++ b/maquetador/maquetador/infrastructure/telemetry/telemetria.py
@@ -3,12 +3,15 @@
 #
 # Las mismas variables estándar (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo collector que Django: el
 # interceptor de gRPC lee el traceparent de la metadata, y la vista previa y su maquetación salen en la misma traza.
-# Y métricas (módulo 120): las de caducidad de su certificado (caducidad.py).
+# Y métricas (módulo 120): las de caducidad de su certificado (caducidad.py). Desde el 124, las RED (red.py) y los logs
+# por OTLP, con el trace_id (a Loki, como los de Django).
 import logging
 import os
 
 from opentelemetry import trace
 
+from maquetador.infrastructure.telemetry.registro import ConTrabajo
+
 logger = logging.getLogger(__name__)
 _configurado = False
 
@@ -17,8 +20,9 @@ def activo() -> bool:
     return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}
 
 
-def configurar(servicio: str, *, exportador=None, lector=None) -> bool:
-    """Trazas y métricas por OTLP. `exportador` (trazas) y `lector` (métricas) solo para tests (en memoria)."""
+def configurar(servicio: str, *, exportador=None, lector=None, exportador_logs=None) -> bool:
+    """Trazas, métricas y logs por OTLP. `exportador` (trazas), `lector` (métricas) y `exportador_logs`, solo para
+    tests (en memoria)."""
     global _configurado
     if _configurado:
         return True
@@ -46,6 +50,7 @@ def configurar(servicio: str, *, exportador=None, lector=None) -> bool:
 
         proveedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
     trace.set_tracer_provider(proveedor)
+    _logs_por_otlp(proveedor.resource, exportador_logs, en_pruebas=exportador is not None)
     _configurado = True
     logger.info("OpenTelemetry activo")
     return True
@@ -58,3 +63,27 @@ def interceptores() -> list:
     from opentelemetry.instrumentation.grpc import aio_server_interceptor
 
     return [aio_server_interceptor()]
+
+
+def _logs_por_otlp(recurso, exportador_logs, *, en_pruebas: bool) -> None:
+    """Módulo 124: los logging.* del servicio también por OTLP (a Loki, como los de Django), con el trace_id y el
+    span_id de su span: en Grafana, de una traza a sus logs en los tres servicios. Los del propio SDK, no (con el
+    collector caído, cada aviso sería otro envío fallido). En los tests, solo con un exportador en memoria."""
+    if en_pruebas and exportador_logs is None:
+        return
+    from opentelemetry._logs import set_logger_provider
+    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
+    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, SimpleLogRecordProcessor
+
+    logs = LoggerProvider(resource=recurso)
+    if exportador_logs is not None:
+        logs.add_log_record_processor(SimpleLogRecordProcessor(exportador_logs))
+    else:
+        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
+
+        logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
+    set_logger_provider(logs)
+    manejador = LoggingHandler(level=logging.INFO, logger_provider=logs)
+    manejador.addFilter(lambda registro: not registro.name.startswith("opentelemetry"))
+    manejador.addFilter(ConTrabajo())  # el trabajo_id, como atributo del log
+    logging.getLogger().addHandler(manejador)
```

Los dos puntos de entrada configuran los *logs* así (el de gRPC, en §4.3 con su *interceptor*):

```diff
diff --git a/maquetador/maquetador/cola.py b/maquetador/maquetador/cola.py
--- a/maquetador/maquetador/cola.py
+++ b/maquetador/maquetador/cola.py
@@ -11,6 +11,7 @@ from maquetador.ajustes import Ajustes, ajustes
 from maquetador.infrastructure import container
 from maquetador.infrastructure.cola.consumidor import ConsumidorDeEncargos, registrar_metrica
 from maquetador.infrastructure.telemetry import caducidad, telemetria
+from maquetador.infrastructure.telemetry.registro import configurar_logs
 
 
 async def servir(a: Ajustes) -> None:
@@ -36,11 +37,7 @@ async def servir(a: Ajustes) -> None:
 
 
 def main() -> None:
-    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
-    # httpx escribe cada petición en INFO con la URL entera, y la de subida del PDF es una URL prefirmada: su firma es
-    # una credencial temporal (quien la lea en los logs puede escribir en esa clave del bucket mientras no caduque).
-    # Sus avisos y errores siguen saliendo
-    logging.getLogger("httpx").setLevel(logging.WARNING)
+    configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id y el trabajo_id
     if telemetria.configurar("maquetador-cola"):
         caducidad.registrar(ajustes().tls_dir)
     asyncio.run(servir(ajustes()))
```

```python
# maquetador/tests/infrastructure/telemetry/test_registro.py
"""Los logs del maquetador (módulo 124): en JSON con los nombres de Django (trace_id, span_id, trabajo_id) y sin dejar
el trace_id como atributo del registro (lo llevaría también el log de OTLP)."""

import io
import json
import logging

from opentelemetry import trace

from maquetador.infrastructure.telemetry import red
from maquetador.infrastructure.telemetry.registro import ConTrabajo, FormatoJson, FormatoTexto, con_trabajo


def escribir(formateador, mensaje="hola") -> tuple[str, logging.LogRecord]:
    salida, registros = io.StringIO(), []
    manejador = logging.StreamHandler(salida)
    manejador.setFormatter(formateador)
    manejador.addFilter(lambda r: registros.append(r) or True)
    registro = logging.getLogger("maquetador.prueba")
    registro.addHandler(manejador)
    registro.propagate = False
    try:
        registro.warning(mensaje)
    finally:
        registro.removeHandler(manejador)
    return salida.getvalue().strip(), registros[0]


def test_json_con_la_traza_y_el_trabajo(telemetria):
    with trace.get_tracer("pruebas").start_as_current_span("encargo") as span, con_trabajo("t-7"):
        linea, registro = escribir(FormatoJson(), "maquetado")
    datos = json.loads(linea)
    contexto = span.get_span_context()
    assert datos == {
        "asctime": datos["asctime"], "levelname": "WARNING", "name": "maquetador.prueba",
        "trace_id": f"{contexto.trace_id:032x}", "span_id": f"{contexto.span_id:016x}", "trabajo_id": "t-7",
        "message": "maquetado",
    }  # fmt: skip
    assert not hasattr(registro, "trace_id")


def test_texto_fuera_de_una_traza():
    linea, _ = escribir(FormatoTexto())
    assert linea.endswith("WARNING maquetador.prueba [-] [-] hola")


def test_el_filtro_de_otlp_solo_pone_el_trabajo():
    registro = logging.LogRecord("x", logging.INFO, "", 0, "m", (), None)
    with con_trabajo("t-9"):
        assert ConTrabajo().filter(registro)
    assert registro.trabajo_id == "t-9" and not hasattr(registro, "trace_id")


def test_los_nombres_de_las_metricas_red_son_los_de_django(telemetria):
    red.registrar(red.CLIENTE, red.AMQP, "x", 0.01, destino="d")
    red.registrar(red.SERVIDOR, red.GRPC, "x", 0.01)
    assert telemetria.metrica("gastos.camino.cliente.duracion") and telemetria.metrica(
        "gastos.camino.servidor.duracion"
    )
    assert (red.GRPC, red.AMQP) == ("grpc", "amqp")


def test_httpx_no_escribe_las_urls_prefirmadas(monkeypatch):
    """La subida del PDF va a una URL prefirmada: su firma es una credencial y httpx la escribiría entera en INFO."""
    from maquetador.infrastructure.telemetry.registro import configurar_logs

    monkeypatch.setattr(logging, "basicConfig", lambda **_: None)  # sin tocar los handlers de los tests
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.NOTSET)
    configurar_logs("json")
    assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING
```

### 3.3 Estadísticas: lo mismo, sin trabajo

Estadísticas no atiende encargos, así que su JSON lleva `trace_id` y `span_id`, sin `trabajo_id`:

```python
# estadisticas/infrastructure/telemetry/registro.py — los logs del servicio, en texto o en JSON (módulo 124)
#
# LOG_FORMAT=json (producción, como Django): una línea JSON por log con los campos de Django y los mismos nombres:
# asctime, levelname, name, trace_id, span_id y message (y exc_info si hay excepción). Con el trace_id, de una línea en
# Loki se salta a su traza en Tempo, que empieza en Django (la petición, la tarea del informe o la publicación del
# relay). El trabajo_id de Django y del maquetador no está: estadísticas no atiende encargos. Sin la variable, texto,
# para leerlo en la consola.
# Solo la biblioteca estándar: es un formateador de veinte líneas, no merece una dependencia.
import json
import logging
import os

from opentelemetry import trace


def correlacion() -> dict:
    """El trace_id y el span_id del span en curso (o «-»).

    Los formateadores lo calculan al escribir la línea, sin dejarlo en el registro: el log que sale por OTLP ya lleva su
    trace_id y su span_id, y un atributo con el mismo nombre los pisaría en Loki (como en Django, que los llama traza
    y span en el registro)."""
    contexto = trace.get_current_span().get_span_context()
    return {
        "trace_id": format(contexto.trace_id, "032x") if contexto.is_valid else "-",
        "span_id": format(contexto.span_id, "016x") if contexto.is_valid else "-",
    }


class FormatoTexto(logging.Formatter):
    def __init__(self):
        super().__init__("%(asctime)s %(levelname)s %(name)s [%(trace_id)s] %(message)s")

    def formatMessage(self, record: logging.LogRecord) -> str:  # noqa: N802 — el nombre de logging
        return self._style._fmt % (record.__dict__ | correlacion())


class FormatoJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos = {"asctime": self.formatTime(record), "levelname": record.levelname, "name": record.name}
        datos |= correlacion()
        datos["message"] = record.getMessage()
        if record.exc_info:
            datos["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False)


def configurar_logs(formato: str | None = None) -> None:
    """El handler de la raíz con su formato (LOG_FORMAT: texto o json). Una vez, al arrancar el proceso, antes de
    telemetria.configurar() (que añade el de OTLP)."""
    manejador = logging.StreamHandler()
    json_ = (formato or os.environ.get("LOG_FORMAT", "texto")) == "json"
    manejador.setFormatter(FormatoJson() if json_ else FormatoTexto())
    logging.basicConfig(level=logging.INFO, handlers=[manejador], force=True)
    # Como en el maquetador: httpx escribe cada petición en INFO con la URL entera, y una URL puede llevar una
    # credencial (una firma, un token en la query). Sus avisos y errores siguen saliendo
    logging.getLogger("httpx").setLevel(logging.WARNING)
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/telemetry/telemetria.py b/estadisticas/estadisticas/infrastructure/telemetry/telemetria.py
index 1bb5e6e..7ca75c3 100644
--- a/estadisticas/estadisticas/infrastructure/telemetry/telemetria.py
+++ b/estadisticas/estadisticas/infrastructure/telemetry/telemetria.py
@@ -3,6 +3,7 @@
 #
 # Mismas variables estándar que Django (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo collector: en
 # Grafana, una petición a Django y su procesamiento aquí aparecen en la misma traza.
+# Desde el 124, también las métricas RED (red.py) y los logs por OTLP, con el trace_id (a Loki, como los de Django).
 import logging
 import os
 
@@ -16,8 +17,9 @@ def activo() -> bool:
     return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}
 
 
-def configurar(servicio: str, *, exportador=None, lector_metricas=None) -> bool:
-    """Trazas y métricas por OTLP. `exportador` y `lector_metricas` solo para tests (en memoria)."""
+def configurar(servicio: str, *, exportador=None, lector_metricas=None, exportador_logs=None) -> bool:
+    """Trazas, métricas y logs por OTLP. `exportador`, `lector_metricas` y `exportador_logs`, solo para tests (en
+    memoria)."""
     global _configurado
     if _configurado:
         return True
@@ -35,6 +37,7 @@ def configurar(servicio: str, *, exportador=None, lector_metricas=None) -> bool:
 
         proveedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
     trace.set_tracer_provider(proveedor)
+    _logs_por_otlp(proveedor.resource, exportador_logs, en_pruebas=exportador is not None)
 
     # Métricas (módulo 85, ejercicio 2): se agregan en memoria y se envían cada OTEL_METRIC_EXPORT_INTERVAL ms
     from opentelemetry import metrics
@@ -65,3 +68,26 @@ def instrumentar_api(app) -> None:
         from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
 
         FastAPIInstrumentor.instrument_app(app, excluded_urls="salud")
+
+
+def _logs_por_otlp(recurso, exportador_logs, *, en_pruebas: bool) -> None:
+    """Módulo 124: los logging.* del servicio también por OTLP (a Loki, como los de Django), con el trace_id y el
+    span_id de su span: en Grafana, de una traza a sus logs en los tres servicios. Los del propio SDK, no (con el
+    collector caído, cada aviso sería otro envío fallido). En los tests, solo con un exportador en memoria."""
+    if en_pruebas and exportador_logs is None:
+        return
+    from opentelemetry._logs import set_logger_provider
+    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
+    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, SimpleLogRecordProcessor
+
+    logs = LoggerProvider(resource=recurso)
+    if exportador_logs is not None:
+        logs.add_log_record_processor(SimpleLogRecordProcessor(exportador_logs))
+    else:
+        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
+
+        logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
+    set_logger_provider(logs)
+    manejador = LoggingHandler(level=logging.INFO, logger_provider=logs)
+    manejador.addFilter(lambda registro: not registro.name.startswith("opentelemetry"))
+    logging.getLogger().addHandler(manejador)
```

Sus cuatro puntos de entrada (la API, el interno, el consumidor y `reintentar`) cambian el `basicConfig` por `configurar_logs()`:

```diff
diff --git a/estadisticas/estadisticas/api.py b/estadisticas/estadisticas/api.py
index c2bc08e..cb1389c 100644
--- a/estadisticas/estadisticas/api.py
+++ b/estadisticas/estadisticas/api.py
@@ -1,11 +1,11 @@
 # estadisticas/api.py — punto de entrada de la API: `uvicorn estadisticas.api:app` (el CMD del Dockerfile, módulo 85)
 #
 # El código está en infrastructure/api (módulo 89). Este archivo solo existe para que el comando no cambie.
-import logging
 
 from estadisticas.infrastructure.api.app import crear_app
+from estadisticas.infrastructure.telemetry.registro import configurar_logs
 
 # Los logs del servicio. uvicorn configura solo los suyos (uvicorn, uvicorn.access, sin propagar): sin esto, un INFO de
 # estadisticas.* no saldría por ningún sitio. Antes de crear la app, que ya escribe alguno ("OpenTelemetry activo")
-logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
+configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id
 app = crear_app()
```

```diff
diff --git a/estadisticas/estadisticas/interno.py b/estadisticas/estadisticas/interno.py
--- a/estadisticas/estadisticas/interno.py
+++ b/estadisticas/estadisticas/interno.py
@@ -9,7 +9,6 @@
 # y los logs por OTLP: 126 MB medidos con docker stats). Y por qué uvicorn con sus opciones de TLS y no un proxy delante
 # (Caddy, Envoy): el TLS llega hasta el proceso que tiene la ruta; con un proxy, el último salto iría en claro o habría
 # que repetir el mTLS.
-import logging
 import ssl
 
 import uvicorn
@@ -17,8 +16,9 @@ import uvicorn
 from estadisticas.ajustes import ajustes
 from estadisticas.infrastructure.api.app import crear_app_interna
 from estadisticas.infrastructure.api.tls.protocolo_con_certificado import ProtocoloConCertificado
+from estadisticas.infrastructure.telemetry.registro import configurar_logs
 
-logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
+configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id
 app = crear_app_interna()
 
 
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
index 4288cb1..0e93486 100644
--- a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
@@ -31,6 +31,7 @@ from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_
 from estadisticas.infrastructure.kafka.conexion import config_kafka
 from estadisticas.infrastructure.messaging.aparcados_kafka import comprobar_topic
 from estadisticas.infrastructure.telemetry import telemetria
+from estadisticas.infrastructure.telemetry.registro import configurar_logs
 
 logger = logging.getLogger("estadisticas.consumidor")
 
@@ -141,7 +142,7 @@ def ejecutar(parar: threading.Event, consumidor: Consumer | None = None) -> None
 
 
 def main() -> None:
-    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
+    configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id
     telemetria.configurar("estadisticas-consumidor")
     parar = threading.Event()
     for senal in (signal.SIGTERM, signal.SIGINT):
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py b/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
index 47fd019..9b2aa72 100644
--- a/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
@@ -9,7 +9,6 @@
 # Se puede lanzar cuando se quiera: la proyección es idempotente por versión, así que un aparcado más viejo que lo
 # que ya hay se ignora. Lo que vuelva a fallar se aparca otra vez, al final del topic, y no se relee en esta pasada:
 # se lee hasta el final que había al empezar.
-import logging
 import time
 from contextlib import closing
 from datetime import UTC, datetime
@@ -22,6 +21,7 @@ from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputD
 from estadisticas.infrastructure import container
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_base_de_datos
 from estadisticas.infrastructure.kafka.conexion import config_kafka
+from estadisticas.infrastructure.telemetry.registro import configurar_logs
 
 
 def a_mensaje_original(msg: Message) -> MensajeInputDTO:
@@ -88,5 +88,5 @@ def reintentar(espera_maxima: float = 30) -> int:
 
 
 def main() -> None:
-    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
+    configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id
     print(f"Reintentados {reintentar()} mensajes aparcados.")
```

### 3.4 En producción, JSON

`LOG_FORMAT` en el maquetador, `maquetador-cola` y las tres piezas de estadísticas (el ancla `x-estadisticas`), con `texto` por defecto para leerlo en la consola. En producción y en *staging* vale `json` (`LOG_FORMAT=json` en `infra/entornos/produccion.env` y `staging.env`), como el de Django, que en producción escribe JSON desde el 30:

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -53,6 +53,7 @@ x-estadisticas: &estadisticas
     OTEL_ENABLED: ${OTEL_ENABLED:-false}
     OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
     OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
+    LOG_FORMAT: ${LOG_FORMAT:-texto} # módulo 124: json en producción, como Django (trace_id y span_id en cada línea)
   logging:
     driver: json-file
     options: { max-size: "10m", max-file: "3" }
@@ -304,6 +305,7 @@ services:
       OTEL_SERVICE_NAME: maquetador
       OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
       OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
+      LOG_FORMAT: ${LOG_FORMAT:-texto} # módulo 124: json en producción, con trace_id, span_id y trabajo_id
     volumes: ["./tls/maquetador:/run/tls:ro"] # MAQUETADOR_TLS_DIR=/run/tls, el de la imagen
     expose: ["50051"]
     # Como en desarrollo (compose.servicios.yaml): sin escribir en su sistema de archivos (salvo /tmp), sin
@@ -343,6 +345,7 @@ services:
       OTEL_SERVICE_NAME: maquetador-cola
       OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
       OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
+      LOG_FORMAT: ${LOG_FORMAT:-texto} # módulo 124: json en producción, con trace_id, span_id y trabajo_id
     volumes: ["./tls/maquetador/ca.crt:/run/tls/ca.crt:ro"] # solo la CA (la del broker); su clave de servidor, no
     healthcheck:
       disable: true # el de la imagen es el de gRPC
```

En la máquina, `dc logs maquetador-cola | grep '"trabajo_id": "<trabajo>"'` saca las líneas de un informe; en Grafana, Loki con `| trabajo_id = "<trabajo>"`, o el panel del §5.

## 4. Métricas RED y el estado de los *breakers*

### 4.1 `red.py`: dos histogramas y un contrato

```python
# core/infrastructure/telemetry/red.py — las métricas RED (rate, errors, duration) de cada camino entre servicios
# (módulo 124)
#
# Dos histogramas, en segundos, con la MISMA convención en los tres servicios (maquetador y estadísticas tienen su
# copia en infrastructure/telemetry/red.py):
#
#   gastos.camino.cliente.duracion    quien llama o publica: Django → maquetador (grpc), Django → estadísticas
#                                     (rest-m2m, rest-obo), el relay → RabbitMQ (amqp) y → Kafka (kafka), el
#                                     maquetador → la cola de respuestas (amqp)
#   gastos.camino.servidor.duracion   quien atiende o consume: el maquetador (grpc, amqp), estadísticas (rest-m2m,
#                                     rest-obo, kafka) y Django con las respuestas del maquetador (amqp)
#
# Atributos: gastos.camino, gastos.operacion (el método, el endpoint, el tipo de mensaje), gastos.destino (solo en el
# cliente: a quién llama), resultado (ok | error) y error.type si falló (el código de gRPC, el estado HTTP, el motivo:
# dlq, circuito_abierto…). Con un histograma salen las tres letras: R = rate(…_count), E = rate(…_count{resultado=
# "error"}) / R, D = histogram_quantile(0.95, …_bucket).
#
# Por qué nombres propios y no los de las convenciones semánticas (rpc.client.call.duration,
# http.client.request.duration…): las instrumentaciones automáticas ya emiten esos (httpx, Django, FastAPI) sin saber
# el camino ni la identidad (M2M u OBO), y el mismo nombre con otros atributos se sumaría dos veces en Prometheus.
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from opentelemetry import metrics

CLIENTE, SERVIDOR = "cliente", "servidor"
GRPC, REST_M2M, REST_OBO, AMQP, KAFKA = "grpc", "rest-m2m", "rest-obo", "amqp", "kafka"
# Del milisegundo (un mensaje que se descarta) a los 30 s (un PDF grande con la cola llena)
CUBOS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)

_medidor = metrics.get_meter("gastos.caminos")
_histogramas = {
    lado: _medidor.create_histogram(
        f"gastos.camino.{lado}.duracion",
        unit="s",
        description=f"Duración de cada llamada o mensaje entre servicios, del lado del {lado}",
        explicit_bucket_boundaries_advisory=CUBOS,
    )
    for lado in (CLIENTE, SERVIDOR)
}


@dataclass(slots=True)
class Medida:
    """Lo que el código medido puede precisar antes de que termine: el error que tiene que constar (aunque no haya
    excepción, como un mensaje que va a la DLQ) o más atributos."""

    error: str | None = None
    atributos: dict | None = None


def tipo_de_error(e: BaseException) -> str:
    """El código de estado de gRPC si lo hay en la cadena de causas (un RpcError, con code()); si no, la clase."""
    actual: BaseException | None = e
    while actual is not None:
        codigo = getattr(actual, "code", None)
        if callable(codigo):
            try:
                return codigo().name
            except Exception:  # noqa: BLE001 — un code() que no es el de gRPC: no sirve como tipo
                pass
        actual = actual.__cause__
    return type(e).__name__


@contextmanager
def medir(lado: str, camino: str, operacion: str, *, destino: str | None = None) -> Iterator[Medida]:
    medida = Medida()
    inicio = time.perf_counter()
    try:
        yield medida
    except BaseException as e:
        medida.error = medida.error or tipo_de_error(e)
        raise
    finally:
        registrar(
            lado, camino, operacion, time.perf_counter() - inicio, destino=destino, error=medida.error,
            atributos=medida.atributos,
        )  # fmt: skip


def registrar(
    lado: str,
    camino: str,
    operacion: str,
    segundos: float,
    *,
    destino: str | None = None,
    error: str | None = None,
    atributos: dict | None = None,
) -> None:
    """Una medida ya tomada (la latencia que da el propio cliente, como la confirmación de Kafka)."""
    todos = {"gastos.camino": camino, "gastos.operacion": operacion, "resultado": "ok"}
    if destino is not None:
        todos["gastos.destino"] = destino
    if error is not None:
        todos["resultado"], todos["error.type"] = "error", error
    _histogramas[lado].record(segundos, todos | (atributos or {}))
```

Lo que hay que saber leer:

- **Un histograma por lado**, en segundos, con cubos del milisegundo (un mensaje que se descarta) a los 30 s (un PDF con la cola llena). `explicit_bucket_boundaries_advisory` le dice al SDK qué cubos usar sin una `View` aparte.
- **`medir` es un *context manager*** que cuenta también lo que sale por excepción (el tipo, o el código de gRPC de la causa con `tipo_de_error`), y deja al código medido apuntar un error **sin** excepción (`medida.error = "dlq"`: un mensaje a la DLQ no lanza nada, pero es un error del camino).
- **`registrar` para una medida ya tomada**: la latencia que da el propio cliente (Kafka, abajo).
- **El maquetador y estadísticas tienen su copia** (`infrastructure/telemetry/red.py`), idéntica salvo el nombre del medidor. Copiada y no compartida: cada servicio es su paquete y se despliega solo; lo que tiene que coincidir es **el contrato** (los nombres de las métricas y de los atributos), y lo fija un test en cada uno.

🔎 **Cómo llegan a Prometheus.** El *collector* los manda por OTLP y Prometheus traduce los nombres: los puntos pasan a guiones bajos y la unidad se añade como sufijo, así que `gastos.camino.cliente.duracion` con `unit="s"` se consulta como `gastos_camino_cliente_duracion_seconds_count`, `_sum` y `_bucket`, y el atributo `gastos.camino` como la etiqueta `gastos_camino`. Una métrica con `unit="1"` recibiría el sufijo `_ratio`: por eso `gastos.circuito.abierto` va sin unidad (§4.4).

```python
# backend/core/tests/infrastructure/telemetry/test_red.py
"""Las métricas RED de los caminos entre servicios (módulo 124): los nombres y atributos son un contrato con los
paneles y las alertas de Grafana (y con la copia de red.py del maquetador y de estadísticas)."""

import pytest

from core.infrastructure.telemetry import red


class CodigoDeGrpc:
    name = "UNAVAILABLE"


class ErrorDeGrpc(Exception):
    def code(self):
        return CodigoDeGrpc()


def nuevas(telemetria, metrica, antes):
    return {k: v[0] - antes.get(k, (0,))[0] for k, v in telemetria.metrica(metrica).items() if v != antes.get(k)}


def test_los_nombres_y_los_atributos(telemetria):
    antes = telemetria.metrica("gastos.camino.servidor.duracion")
    with red.medir(red.SERVIDOR, red.AMQP, "Encargo") as medida:
        medida.error = "dlq"  # sin excepción: un mensaje que va a la DLQ también es un error
    with pytest.raises(ValueError), red.medir(red.SERVIDOR, red.AMQP, "Encargo"):
        raise ValueError("roto")
    red.registrar(red.SERVIDOR, red.AMQP, "Encargo", 0.2)

    base = (("gastos.camino", "amqp"), ("gastos.operacion", "Encargo"))
    assert nuevas(telemetria, "gastos.camino.servidor.duracion", antes) == {
        (("error.type", "dlq"), *base, ("resultado", "error")): 1,
        (("error.type", "ValueError"), *base, ("resultado", "error")): 1,
        (*base, ("resultado", "ok")): 1,
    }


def test_el_tipo_de_error_es_el_codigo_de_grpc_de_la_causa():
    try:
        try:
            raise ErrorDeGrpc
        except ErrorDeGrpc as e:
            raise RuntimeError("maquetador no disponible") from e
    except RuntimeError as fuera:
        assert red.tipo_de_error(fuera) == "UNAVAILABLE"
    assert red.tipo_de_error(KeyError("x")) == "KeyError"


def test_los_caminos_son_los_de_los_paneles():
    assert (red.GRPC, red.REST_M2M, red.REST_OBO, red.AMQP, red.KAFKA) == (
        "grpc",
        "rest-m2m",
        "rest-obo",
        "amqp",
        "kafka",
    )
```

### 4.2 Quien llama

**gRPC, en Django.** El error es el código de gRPC de la llamada que falló (por la cadena de causas: `MaquetadorNoDisponibleException` lleva el `RpcError` como causa) o `circuito_abierto`:

```diff
diff --git a/backend/informes/infrastructure/grpc/maquetador_grpc.py b/backend/informes/infrastructure/grpc/maquetador_grpc.py
--- a/backend/informes/infrastructure/grpc/maquetador_grpc.py
+++ b/backend/informes/infrastructure/grpc/maquetador_grpc.py
@@ -7,6 +7,8 @@
 # - un circuit breaker por destino (el de core, en Redis: lo comparten web y workers), que deja de llamar a un
 #   maquetador caído en vez de esperar su deadline en cada petición;
 # - y los fallos traducidos a MaquetadorNoDisponibleException, que el resto de Django entiende.
+# La traza la propaga la instrumentación de gRPC (telemetria.py: el traceparent en la metadata); la duración y los
+# errores de cada llamada, las métricas RED (red.py, módulo 124).
 #
 # Quién llama, en dos capas (credenciales.py):
 # - la conexión (120): mTLS, con el certificado de cliente de gastos-backend, y el del maquetador comprobado con
@@ -28,6 +30,7 @@ from core.domain.exceptions.token_de_servicio_no_disponible_exception import Tok
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
 from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
+from core.infrastructure.telemetry import red
 from informes.application.ports.i_maquetador import IMaquetador
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.domain.read_models.datos_del_informe import DatosDelInforme
@@ -113,10 +116,13 @@ class MaquetadorGrpc(IMaquetador):
 
     def pdf(self, datos: DatosDelInforme, idioma: str | None = None) -> bytes:
         peticion = a_peticion(datos, idioma, self.zona_horaria)
-        try:
-            return self.circuito.llamar(self._maquetar, peticion)
-        except CircuitoAbiertoException as e:  # falló hace poco: ni se intenta (ni se espera su deadline)
-            raise MaquetadorNoDisponibleException(f"{self.destino}: circuito abierto") from e
+        # Módulo 124: el RED del camino (red.py). El error, el código de gRPC de la llamada que falló
+        with red.medir(red.CLIENTE, red.GRPC, "MaquetarInforme", destino="maquetador") as medida:
+            try:
+                return self.circuito.llamar(self._maquetar, peticion)
+            except CircuitoAbiertoException as e:  # falló hace poco: ni se intenta (ni se espera su deadline)
+                medida.error = "circuito_abierto"
+                raise MaquetadorNoDisponibleException(f"{self.destino}: circuito abierto") from e
 
     def _maquetar(self, peticion: pb.MaquetarInformeRequest) -> bytes:
         limite = time.monotonic() + self.timeout  # el deadline de todo: también el intento con el token nuevo
```

**El *container*** saca los *circuit breakers* a dos funciones (la métrica del §4.4 tiene que leer la **misma** clave de Redis) y elige el camino con la identidad, a la vez que el `httpx.Auth` (123):

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index 455bf4e..e2a42ae 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,4 +1,4 @@
-# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119, 120, 122 y 123)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119, 120, 122, 123 y 124)
 from django.conf import settings
 
 from core.domain.vo.credencial_de_persona import CredencialDePersona
@@ -8,6 +8,7 @@ from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabaj
 from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
 from core.infrastructure.identidad.auth_delegada import AuthDelegada
 from core.infrastructure.identidad.fabrica import tls_de_servicio, tokens_de_servicio, tokens_delegados
+from core.infrastructure.telemetry import red
 from eventos.infrastructure import container as eventos
 from informes.application.barrer_encargos_use_case.barrer_encargos_use_case import BarrerEncargosUseCase
 from informes.application.barrer_encargos_use_case.i_barrer_encargos_use_case import IBarrerEncargosUseCase
@@ -74,15 +75,25 @@ def maquetador(*, timeout: float | None = None, sombra: bool = True) -> IMaqueta
     raise ValueError(f"INFORMES_MAQUETADOR={settings.INFORMES_MAQUETADOR!r}: local, grpc, sombra o cola")
 
 
+def circuito_del_maquetador(destino: str) -> CircuitBreaker:
+    """Uno por destino: un maquetador caído no abre el circuito de otro. 5 fallos seguidos → 30 s sin llamarlo. El
+    nombre es la clave en Redis: la métrica de su estado (metrics/metricas_circuitos.py) lee el mismo."""
+    return CircuitBreaker(
+        f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
+    )
+
+
+def circuito_de_estadisticas(url: str) -> CircuitBreaker:
+    """Uno por destino: 5 fallos seguidos → 30 s sin llamarlo (los informes salen sin la sección, sin esperar)."""
+    return CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,))
+
+
 def _grpc(timeout: float | None) -> MaquetadorGrpc:
     destino = settings.MAQUETADOR_GRPC_DESTINO
     return MaquetadorGrpc(
         destino,
         timeout=timeout or settings.MAQUETADOR_GRPC_TIMEOUT,
-        # Uno por destino: un maquetador caído no abre el circuito de otro. 5 fallos seguidos → 30 s sin llamarlo
-        circuito=CircuitBreaker(
-            f"maquetador:{destino}", umbral=5, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
-        ),
+        circuito=circuito_del_maquetador(destino),
         # Módulo 119: quién llama. Sin la clave de gastos-backend, ImproperlyConfigured (no hay llamada sin identidad)
         tokens=tokens_de_servicio(),
         audiencia=settings.MAQUETADOR_AUDIENCIA,
@@ -103,15 +114,15 @@ def estadisticas(en_nombre_de: CredencialDePersona | None = None) -> IEstadistic
         return None
     audiencia = settings.ESTADISTICAS_AUDIENCIA
     if en_nombre_de is None:
-        auth = AuthDeServicio(tokens_de_servicio(), audiencia, SCOPES_DE_SERVICIO)
+        auth, camino = AuthDeServicio(tokens_de_servicio(), audiencia, SCOPES_DE_SERVICIO), red.REST_M2M
     else:
-        auth = AuthDelegada(tokens_delegados(), en_nombre_de, audiencia, SCOPES_EN_NOMBRE_DE)
+        auth, camino = AuthDelegada(tokens_delegados(), en_nombre_de, audiencia, SCOPES_EN_NOMBRE_DE), red.REST_OBO
     return EstadisticasPorHttp(
         url,
         auth=auth,
+        camino=camino,  # módulo 124: las métricas RED, por identidad
         tls=tls_de_servicio(),  # módulo 120: el endpoint interno solo se sirve con mTLS
-        # Uno por destino: 5 fallos seguidos → 30 s sin llamarlo (los informes salen sin la sección, sin esperar)
-        circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
+        circuito=circuito_de_estadisticas(url),
         timeout=settings.INFORMES_ESTADISTICAS_TIMEOUT,
     )
 
```

**Kafka, en el *relay*.** El envío es por lotes y en segundo plano: `produce()` vuelve al momento y la confirmación llega en `flush()`. La única duración honesta es la que mide librdkafka del `produce()` a la confirmación del *broker*, `Message.latency()`:

```diff
diff --git a/backend/eventos/infrastructure/messaging/broker_kafka.py b/backend/eventos/infrastructure/messaging/broker_kafka.py
index a0faed1..ea1c713 100644
--- a/backend/eventos/infrastructure/messaging/broker_kafka.py
+++ b/backend/eventos/infrastructure/messaging/broker_kafka.py
@@ -1,9 +1,10 @@
-# eventos/infrastructure/messaging/broker_kafka.py — IBroker con un Producer de confluent-kafka (módulos 85 y 88)
+# eventos/infrastructure/messaging/broker_kafka.py — IBroker con un Producer de confluent-kafka (módulos 85, 88 y 124)
 import json
 
 from opentelemetry import context, propagate, trace
 from opentelemetry.trace import SpanKind
 
+from core.infrastructure.telemetry import red
 from eventos.application.ports.i_broker import IBroker
 from eventos.domain.bo.evento_pendiente import EventoPendiente
 from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
@@ -30,6 +31,12 @@ class BrokerKafka(IBroker):
         def confirmado(error, mensaje):  # librdkafka la llama desde poll()/flush() con el resultado de cada envío
             if error is not None:
                 errores.append(error)
+            # Módulo 124: el RED del camino. La duración, la que mide librdkafka del produce() a la confirmación del
+            # broker (latency()): el envío es por lotes y en segundo plano, así que no hay otro «cuánto tardó»
+            red.registrar(
+                red.CLIENTE, red.KAFKA, "publish", mensaje.latency() or 0.0, destino=mensaje.topic(),
+                error=None if error is None else error.name(),
+            )  # fmt: skip
 
         for p in lote:
             m = p.mensaje
```

**RabbitMQ, en el *relay*.** La publicación de cada comando, con la espera de la confirmación (*publisher confirms*, 122) incluida, y el `trabajo_id` del mensaje en los *logs* (§3.1):

```diff
diff --git a/backend/eventos/infrastructure/messaging/broker_rabbitmq.py b/backend/eventos/infrastructure/messaging/broker_rabbitmq.py
index 563b35f..06f4982 100644
--- a/backend/eventos/infrastructure/messaging/broker_rabbitmq.py
+++ b/backend/eventos/infrastructure/messaging/broker_rabbitmq.py
@@ -11,6 +11,9 @@
 # - con `user_id` = el usuario de la conexión. RabbitMQ comprueba que es el mismo (si no, cierra el canal: 406
 #   PRECONDITION_FAILED), así que quien consume sabe quién lo publicó sin firmar nada;
 # - persistente (delivery_mode 2), con las propiedades que puso quien lo encargó y la traza en las cabeceras.
+# Lo que se ve desde fuera (módulo 124): el span de publicación, hijo de la petición o la tarea que lo encargó (el
+# traceparent guardado con el mensaje en el outbox); el RED del camino (red.py), con la espera de la confirmación
+# incluida; y los logs, con el trabajo_id del mensaje (su correlation_id).
 import json
 
 from amqp.exceptions import AMQPError
@@ -19,6 +22,8 @@ from kombu.exceptions import KombuError, OperationalError
 from opentelemetry import context, propagate, trace
 from opentelemetry.trace import SpanKind
 
+from core.infrastructure.logging.correlacion import con_trabajo
+from core.infrastructure.telemetry import red
 from eventos.application.ports.i_broker import IBroker
 from eventos.domain.bo.evento_pendiente import EventoPendiente
 from eventos.domain.exceptions.publicacion_no_confirmada_exception import PublicacionNoConfirmadaException
@@ -54,19 +59,23 @@ class BrokerRabbitMQ(IBroker):
     def _uno(self, productor: Producer, p: EventoPendiente) -> None:
         m, props = p.mensaje, p.mensaje.propiedades
         madre = propagate.extract({"traceparent": p.traceparent}) if p.traceparent else context.Context()
-        with tracer.start_as_current_span(
-            f"publish {m.topic}",
-            context=madre,
-            kind=SpanKind.PRODUCER,
-            attributes={
-                "messaging.system": "rabbitmq",
-                "messaging.operation.type": "publish",
-                "messaging.destination.name": m.topic,
-                "messaging.rabbitmq.destination.routing_key": m.clave,
-                "messaging.message.id": props.get("message_id", ""),
-                "messaging.message.conversation_id": props.get("correlation_id", ""),
-                "gastos.comando.tipo": m.tipo,
-            },
+        with (
+            con_trabajo(props.get("correlation_id")),
+            red.medir(red.CLIENTE, red.AMQP, m.tipo, destino=m.topic),
+            tracer.start_as_current_span(
+                f"publish {m.topic}",
+                context=madre,
+                kind=SpanKind.PRODUCER,
+                attributes={
+                    "messaging.system": "rabbitmq",
+                    "messaging.operation.type": "publish",
+                    "messaging.destination.name": m.topic,
+                    "messaging.rabbitmq.destination.routing_key": m.clave,
+                    "messaging.message.id": props.get("message_id", ""),
+                    "messaging.message.conversation_id": props.get("correlation_id", ""),
+                    "gastos.comando.tipo": m.tipo,
+                },
+            ),
         ):
             cabeceras = dict(props.get("headers", {}))
             propagate.inject(cabeceras)  # traceparent del span de publicación: el maquetador cuelga de él
```

El productor falso del *relay* aprende `topic()` y `latency()`, y un test cuenta una medida por mensaje, buena o con el error de librdkafka (`_TRANSPORT`):

```diff
diff --git a/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py b/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
index 71daddd..d9cc83f 100644
--- a/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
+++ b/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
@@ -6,6 +6,7 @@ from datetime import date
 from decimal import Decimal
 
 import pytest
+from confluent_kafka import KafkaError
 
 from conftest import CuentaFactory
 from core.domain.vo.actor import Actor
@@ -27,6 +28,19 @@ from finanzas.infrastructure import container as finanzas
 pytestmark = pytest.mark.django_db
 
 
+class MensajeEnviado:
+    """Lo que confluent_kafka pasa a on_delivery: el topic y la latencia (del produce a la confirmación)."""
+
+    def __init__(self, topic):
+        self._topic = topic
+
+    def topic(self):
+        return self._topic
+
+    def latency(self):
+        return 0.004
+
+
 class ProductorFalso:
     """Lo mínimo de confluent_kafka.Producer: guarda los mensajes y confirma (o no) al hacer flush()."""
 
@@ -35,14 +49,14 @@ class ProductorFalso:
 
     def produce(self, topic, key, value, headers, on_delivery):
         self.mensajes.append({"topic": topic, "key": key, "value": value, "headers": dict(headers)})
-        self._pendientes.append(on_delivery)
+        self._pendientes.append((on_delivery, MensajeEnviado(topic)))
 
     def poll(self, timeout):
         return 0
 
     def flush(self, timeout=None):
-        for avisar in self._pendientes:
-            avisar("broker caído" if self.falla else None, None)
+        for avisar, mensaje in self._pendientes:
+            avisar(KafkaError(KafkaError._TRANSPORT) if self.falla else None, mensaje)
         self._pendientes = []
         return 0
 
@@ -164,3 +178,22 @@ def test_contra_kafka_de_verdad(tres_eventos, nombres, usuario_kafka, kafka, set
     assert len({m.partition() for m in leidos}) == 1  # misma clave → las tres en la MISMA partición
     assert leidos[0].offset() < leidos[1].offset() < leidos[2].offset()  # y en orden
     assert leidos[2].value() is None  # el tombstone llega como valor nulo
+
+
+def test_modulo_124_el_red_del_camino_de_kafka(tres_eventos, telemetria):
+    """Una medida por mensaje, con la latencia que da librdkafka (del produce a la confirmación) y el topic."""
+
+    def de_kafka():
+        return {
+            k: v[0]
+            for k, v in telemetria.metrica("gastos.camino.cliente.duracion").items()
+            if ("gastos.camino", "kafka") in k
+        }
+
+    antes = de_kafka()
+    with pytest.raises(PublicacionNoConfirmadaException):
+        relay.publicar_lote(ProductorFalso(falla=True))
+    relay.publicar_lote(ProductorFalso())
+    nuevas = {k: n - antes.get(k, 0) for k, n in de_kafka().items() if n != antes.get(k, 0)}
+    base = (("gastos.camino", "kafka"), ("gastos.destino", MOVIMIENTOS), ("gastos.operacion", "publish"))
+    assert nuevas == {(*base, ("resultado", "ok")): 3, (("error.type", "_TRANSPORT"), *base, ("resultado", "error")): 3}
```

### 4.3 Quien atiende

**gRPC, en el maquetador.** Un *interceptor* que envuelve el *handler* de cada método (el estado final de una llamada solo se sabe dentro, como en `certificado_de_cliente.py` del 120) y registra su duración con el código en que acabó. Para un *stream* de respuesta mide hasta el último trozo:

```python
# maquetador/infrastructure/grpc/metricas_red.py — el RED de las llamadas por gRPC, del lado del servidor (módulo 124)
#
# Un interceptor que envuelve el handler de cada método (como certificado_de_cliente.py: el estado final de la llamada
# solo se sabe dentro) y registra su duración con el código de gRPC en que acabó: OK, o el del abort (UNAUTHENTICATED
# del token, PERMISSION_DENIED del certificado, RESOURCE_EXHAUSTED del load shedding, DEADLINE_EXCEEDED…). Va el
# primero tras el de las trazas, así que también mide las llamadas que los de seguridad rechazan: un pico de
# UNAUTHENTICATED es una alerta (reglas.yaml). La salud no se mide: son las sondas de Docker.
import asyncio
import time

import grpc

from maquetador.infrastructure.security.token_de_servicio import LIBRES
from maquetador.infrastructure.telemetry import red


class MetricasRed(grpc.aio.ServerInterceptor):
    async def intercept_service(self, continuation, details: grpc.HandlerCallDetails):
        handler = await continuation(details)
        if handler is None or details.method in LIBRES:
            return handler
        return medido(handler, details.method.rsplit("/", 1)[-1])


def _codigo(context: grpc.aio.ServicerContext, error: BaseException | None) -> str:
    codigo = context.code()
    if codigo is not None and codigo is not grpc.StatusCode.OK:
        return codigo.name
    if error is None:
        return "OK"
    if isinstance(error, asyncio.CancelledError):  # el cliente colgó o venció su deadline a mitad
        return "CANCELLED"
    return "UNKNOWN"  # una excepción del servicer sin abort: gRPC la devuelve como UNKNOWN


def _registrar(metodo: str, inicio: float, context, error: BaseException | None) -> None:
    codigo = _codigo(context, error)
    red.registrar(
        red.SERVIDOR, red.GRPC, metodo, time.perf_counter() - inicio, error=None if codigo == "OK" else codigo
    )


def medido(handler: grpc.RpcMethodHandler, metodo: str) -> grpc.RpcMethodHandler:
    """El mismo handler (mismo tipo y serialización), medido de principio a fin (con todos los trozos del stream)."""
    de_dentro = handler.stream_stream or handler.stream_unary or handler.unary_stream or handler.unary_unary

    async def unario(peticion, context):
        inicio, error = time.perf_counter(), None
        try:
            return await de_dentro(peticion, context)
        except BaseException as e:
            error = e
            raise
        finally:
            _registrar(metodo, inicio, context, error)

    async def flujo(peticion, context):
        inicio, error = time.perf_counter(), None
        try:
            resultado = de_dentro(peticion, context)
            if hasattr(resultado, "__aiter__"):
                async for respuesta in resultado:
                    yield respuesta
            else:
                await resultado
        except BaseException as e:
            error = e
            raise
        finally:
            _registrar(metodo, inicio, context, error)

    serializacion = {
        "request_deserializer": handler.request_deserializer,
        "response_serializer": handler.response_serializer,
    }
    if handler.request_streaming and handler.response_streaming:
        return grpc.stream_stream_rpc_method_handler(flujo, **serializacion)
    if handler.request_streaming:
        return grpc.stream_unary_rpc_method_handler(unario, **serializacion)
    if handler.response_streaming:
        return grpc.unary_stream_rpc_method_handler(flujo, **serializacion)
    return grpc.unary_unary_rpc_method_handler(unario, **serializacion)
```

El orden de los *interceptors* importa: **el de métricas va el primero después del de trazas**, antes de los de seguridad. Así mide también las llamadas que rechazan `CertificadoDeCliente` (`PERMISSION_DENIED`) y `TokenDeServicio` (`UNAUTHENTICATED`), que es justo lo que vigila la alerta de autenticación:

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/servidor.py b/maquetador/maquetador/infrastructure/grpc/servidor.py
index 51b3205..5596d88 100644
--- a/maquetador/maquetador/infrastructure/grpc/servidor.py
+++ b/maquetador/maquetador/infrastructure/grpc/servidor.py
@@ -1,4 +1,4 @@
-# maquetador/infrastructure/grpc/servidor.py — el servidor gRPC (grpc.aio) y su arranque (módulos 118, 119 y 120)
+# maquetador/infrastructure/grpc/servidor.py — el servidor gRPC (grpc.aio) y su arranque (módulos 118, 119, 120 y 124)
 #
 # Tres servicios en el mismo puerto: el del maquetador, el de salud (grpc.health.v1: SERVING / NOT_SERVING, lo que
 # consultan el healthcheck de Docker, grpcurl o un balanceador) y, solo en desarrollo, reflection.
@@ -26,12 +26,14 @@ from maquetador.infrastructure import container
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from maquetador.infrastructure.grpc.maquetador_servicer import MaquetadorServicer
+from maquetador.infrastructure.grpc.metricas_red import MetricasRed
 from maquetador.infrastructure.security import tls
 from maquetador.infrastructure.security.certificado_de_cliente import CertificadoDeCliente
 from maquetador.infrastructure.security.token_de_servicio import TokenDeServicio
 from maquetador.infrastructure.security.token_ligado import TokenLigado
 from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
 from maquetador.infrastructure.telemetry import caducidad, telemetria
+from maquetador.infrastructure.telemetry.registro import configurar_logs
 
 logger = logging.getLogger(__name__)
 SERVICIO = pb.DESCRIPTOR.services_by_name["MaquetadorService"].full_name  # gastos.maquetador.v1.MaquetadorService
@@ -58,6 +60,7 @@ def crear_servidor(
         # Primero la traza (también la de una llamada rechazada); después, quién se conecta y quién llama
         interceptors=[
             *telemetria.interceptores(),
+            MetricasRed(),  # módulo 124: duración y código de cada llamada, también de las rechazadas
             CertificadoDeCliente(a.clientes),
             TokenLigado(exigir=a.exigir_cnf),  # ejercicio 1 (RFC 8705): el token, de ESTA conexión
             TokenDeServicio(validador),
@@ -107,7 +110,7 @@ async def servir(a: Ajustes) -> None:
 
 
 def main() -> None:
-    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
+    configurar_logs()  # módulo 124: texto o JSON (LOG_FORMAT), con el trace_id
     if telemetria.configurar("maquetador"):
         caducidad.registrar(ajustes().tls_dir)  # los días que le quedan a su certificado (alerta a 14)
     asyncio.run(servir(ajustes()))
```

**REST, en el interno de estadísticas.** Un *middleware* HTTP. El camino no lo sabe el *middleware*: lo deja la dependencia que sabe quién llama (§2.5) en `request.state`; si la petición no llega a ella (sin certificado, sin *token*), queda `rest`. **Un 4xx cuenta como error**: entre servicios propios, un 401 o un 403 no es "culpa del cliente", es una mala configuración o un ataque:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/app.py b/estadisticas/estadisticas/infrastructure/api/app.py
index bf2cb67..3c21886 100644
--- a/estadisticas/estadisticas/infrastructure/api/app.py
+++ b/estadisticas/estadisticas/infrastructure/api/app.py
@@ -5,10 +5,11 @@
 # - crear_app: la API pública (la de Angular, detrás de Caddy), con el JWT de la SPA;
 # - crear_app_interna (módulo 120): los endpoints para otros servicios, solo con mTLS (python -m estadisticas.interno).
 #   En la pública ni existen: una ruta que no está no se puede publicar por error.
+import time
 from collections.abc import AsyncIterator
 from contextlib import asynccontextmanager
 
-from fastapi import Depends, FastAPI
+from fastapi import Depends, FastAPI, Request
 
 from estadisticas.ajustes import ajustes
 from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
@@ -20,7 +21,7 @@ from estadisticas.infrastructure.api.v2.router import router as v2
 from estadisticas.infrastructure.database.sql import sqlalchemy_setup
 from estadisticas.infrastructure.metrics import caducidad
 from estadisticas.infrastructure.metrics.retraso_consumidor import registrar_metrica
-from estadisticas.infrastructure.telemetry import telemetria
+from estadisticas.infrastructure.telemetry import red, telemetria
 
 
 @asynccontextmanager
@@ -52,6 +53,30 @@ def crear_app() -> FastAPI:
     return app
 
 
+async def medir_camino(request: Request, call_next):
+    """Módulo 124: el RED de los endpoints internos, del lado del servidor. El camino lo pone la dependencia que sabe
+    quién llama (rest-m2m o rest-obo); si la petición no llega a ella (sin certificado, sin token), «rest». Un 4xx
+    también cuenta como error: entre servicios propios, un 401 o un 403 es una mala configuración o un ataque."""
+    inicio = time.perf_counter()
+    estado, error = 500, None
+    try:
+        respuesta = await call_next(request)
+        estado = respuesta.status_code
+        return respuesta
+    except Exception as e:
+        error = type(e).__name__
+        raise
+    finally:
+        ruta = request.scope.get("route")
+        red.registrar(
+            red.SERVIDOR,
+            getattr(request.state, "camino", "rest"),
+            getattr(ruta, "path", "sin-ruta"),
+            time.perf_counter() - inicio,
+            error=error or (str(estado) if estado >= 400 else None),
+        )
+
+
 def crear_app_interna() -> FastAPI:
     """Los endpoints internos (/estadisticas/v1/interno/…): cada petición, de una conexión con el certificado de un
     cliente permitido (la dependencia del router) y con su token de servicio (la de cada endpoint)."""
@@ -69,5 +94,6 @@ def crear_app_interna() -> FastAPI:
         interno_router.router, prefix="/estadisticas/v1", dependencies=[Depends(cliente_con_certificado)]
     )
     app.add_exception_handler(MesMalFormadoException, mes_mal_formado)
+    app.middleware("http")(medir_camino)
     telemetria.instrumentar_api(app)
     return app
```

**Kafka, en el consumidor de estadísticas.** El *span* de cada mensaje (85) se envuelve con la medida, y un mensaje aparcado cuenta como error. Para saber si acabó aparcado, `TrazaOTel` recuerda el resultado que le anota el *use case*:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/telemetry/traza_otel.py b/estadisticas/estadisticas/infrastructure/telemetry/traza_otel.py
index 1077fa5..e12047e 100644
--- a/estadisticas/estadisticas/infrastructure/telemetry/traza_otel.py
+++ b/estadisticas/estadisticas/infrastructure/telemetry/traza_otel.py
@@ -8,6 +8,8 @@ from estadisticas.domain.enums.resultado import Resultado
 class TrazaOTel(ITraza):
     def __init__(self, span: Span):
         self.span = span
+        self.anotado: Resultado | None = None  # módulo 124: para las métricas RED (trazas_otel.py)
 
     def resultado(self, resultado: Resultado) -> None:
+        self.anotado = resultado
         self.span.set_attribute("estadisticas.resultado", resultado.value)
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/telemetry/trazas_otel.py b/estadisticas/estadisticas/infrastructure/telemetry/trazas_otel.py
index f444401..864d92b 100644
--- a/estadisticas/estadisticas/infrastructure/telemetry/trazas_otel.py
+++ b/estadisticas/estadisticas/infrastructure/telemetry/trazas_otel.py
@@ -1,5 +1,6 @@
 # estadisticas/infrastructure/telemetry/trazas_otel.py — ITrazas con OpenTelemetry: el span de cada mensaje
-# (módulos 84, 85 y 89)
+# (módulos 84, 85 y 89) y, desde el 124, el RED del camino de Kafka del lado del que consume (red.py): un mensaje
+# aparcado (a la DLQ) o que hace fallar el lote cuenta como error
 from collections.abc import Iterator
 from contextlib import contextmanager
 
@@ -8,6 +9,8 @@ from opentelemetry.trace import SpanKind
 
 from estadisticas.application.ports.i_trazas import ITrazas
 from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
+from estadisticas.domain.enums.resultado import Resultado
+from estadisticas.infrastructure.telemetry import red
 from estadisticas.infrastructure.telemetry.traza_otel import TrazaOTel
 
 
@@ -18,17 +21,23 @@ class TrazasOTel(ITrazas):
     @contextmanager
     def procesando(self, mensaje: MensajeInputDTO) -> Iterator[TrazaOTel]:
         # Este span cuelga del de publicación del relay, que cuelga de la petición que hizo el cambio
-        with self.tracer.start_as_current_span(
-            f"process {mensaje.topic}",
-            context=propagate.extract(mensaje.cabeceras),
-            kind=SpanKind.CONSUMER,
-            attributes={
-                "messaging.system": "kafka",
-                "messaging.operation.type": "process",
-                "messaging.destination.name": mensaje.topic,
-                "messaging.destination.partition.id": str(mensaje.particion),
-                "messaging.kafka.offset": mensaje.offset,
-                "messaging.kafka.message.key": mensaje.clave,
-            },
-        ) as span:
-            yield TrazaOTel(span)
+        with (
+            red.medir(red.SERVIDOR, red.KAFKA, mensaje.topic) as medida,
+            self.tracer.start_as_current_span(
+                f"process {mensaje.topic}",
+                context=propagate.extract(mensaje.cabeceras),
+                kind=SpanKind.CONSUMER,
+                attributes={
+                    "messaging.system": "kafka",
+                    "messaging.operation.type": "process",
+                    "messaging.destination.name": mensaje.topic,
+                    "messaging.destination.partition.id": str(mensaje.particion),
+                    "messaging.kafka.offset": mensaje.offset,
+                    "messaging.kafka.message.key": mensaje.clave,
+                },
+            ) as span,
+        ):
+            traza = TrazaOTel(span)
+            yield traza
+            if traza.anotado is Resultado.APARCADO:
+                medida.error = "aparcado"
```

🔎 **El RED del consumidor de Kafka cuenta intentos, no mensajes.** Un lote con un mensaje venenoso se aplica deprisa, falla en él (se deshace entero) y se repite con cuidado (85). El test lo documenta: el bueno sale dos veces; el venenoso, una con la excepción del primer intento y otra aparcado. Para "cuántos eventos se aplicaron" está el retraso del consumidor; el RED dice cuánto trabajo hizo y cuánto falló.

**AMQP**: el consumidor del maquetador (§2.2) y el de respuestas de Django (§2.3) ya lo miden, con `dlq` y `devuelta` como errores.

### 4.4 `gastos.circuito.abierto`: un *breaker* que corta en silencio

Cuando el *circuit breaker* hacia el maquetador se abre, Django deja de llamarle durante 30 s: la vista previa contesta 503 al momento, y en el RED de cliente solo se ve `circuito_abierto`. Para alertar de "lleva así más de 5 minutos" hace falta el **estado** del circuito como métrica.

¿Qué estado? Pasados los 30 s, la clave `abierto` caduca y el circuito queda **semiabierto** (74): la siguiente llamada hace de prueba. Si nadie llama, sigue semiabierto indefinidamente, con el destino tan caído como antes. Una métrica que valiera 1 solo con `abierto` valdría 1 los 30 s que siguen a cada prueba fallida y 0 el resto: con poco tráfico, la alerta no vería nunca 5 minutos seguidos. Lo que importa es **si Django ha vuelto a conseguir una llamada buena**, así que `CircuitBreaker` gana una propiedad, `cerrado`: ni `abierto` ni `por_probar`:

```diff
diff --git a/backend/core/infrastructure/cache/circuit_breaker.py b/backend/core/infrastructure/cache/circuit_breaker.py
--- a/backend/core/infrastructure/cache/circuit_breaker.py
+++ b/backend/core/infrastructure/cache/circuit_breaker.py
@@ -27,6 +27,12 @@ class CircuitBreaker:
     def abierto(self) -> bool:
         return bool(cache.get(self.clave_abierto))
 
+    @property
+    def cerrado(self) -> bool:
+        """Ni abierto ni semiabierto: desde que se abrió, una llamada de prueba ha salido bien. Semiabierto dura hasta
+        que alguien llama (sin tráfico, indefinidamente): el destino puede seguir caído sin que nadie lo vea (módulo 124)."""
+        return not cache.get_many([self.clave_abierto, self.clave_por_probar])
+
     def llamar(self, funcion, *args, **kwargs):
         if self.abierto:
             raise CircuitoAbiertoException(self.clave_abierto)
```

El estado vive en Redis (74), así que lo puede leer un proceso que nunca llama, y lo exporta **uno solo**: el de las métricas globales (Beat en producción, como el *outbox* y las colas). El paquete `informes/infrastructure/metrics/` es nuevo, con su `__init__.py` vacío:

```python
# informes/infrastructure/metrics/metricas_circuitos.py — el estado de los circuit breakers entre servicios (módulo 124)
#
# gastos.circuito.abierto{circuito}: 1 mientras el circuito de ese destino no ha vuelto a cerrar: abierto (Django no
# llama: el informe sale sin la sección de estadísticas, la vista previa contesta 503) o semiabierto (la próxima llamada
# es la de prueba; sin tráfico, se queda así), 0 si está cerrado. Solo «abierto» valdría 1 los 30 s que siguen a cada
# fallo, y con poco tráfico la alerta no vería nunca 5 minutos seguidos. El estado vive en Redis (CircuitBreaker), así
# que lo puede leer un proceso que nunca llama: lo exporta uno solo, el de las métricas globales (Beat en producción).
# Alerta: más de 5 minutos sin cerrar (reglas.yaml). Abierto un rato es el breaker haciendo su trabajo; tanto, un
# destino caído de verdad.
from django.conf import settings
from opentelemetry import metrics
from opentelemetry.instrumentation.utils import suppress_instrumentation
from opentelemetry.metrics import Observation

from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.telemetry import telemetria
from informes.infrastructure import container


def circuitos() -> dict[str, CircuitBreaker]:
    """Los de los destinos configurados, los mismos que usa el container (la misma clave en Redis)."""
    todos = {"maquetador": container.circuito_del_maquetador(settings.MAQUETADOR_GRPC_DESTINO)}
    if settings.INFORMES_ESTADISTICAS_URL:
        todos["estadisticas"] = container.circuito_de_estadisticas(settings.INFORMES_ESTADISTICAS_URL)
    return todos


def observar(_opciones):
    try:
        with suppress_instrumentation():  # una lectura de Redis por minuto: sin traza propia
            estados = {nombre: not c.cerrado for nombre, c in circuitos().items()}
    except Exception:  # sin Redis no hay dato: un hueco en la gráfica, no un «cerrado» falso
        return
    for nombre, abierto in estados.items():
        yield Observation(1 if abierto else 0, {"circuito": nombre})


def registrar() -> None:
    if not telemetria.metricas_globales():
        return
    metrics.get_meter("gastos.informes").create_observable_gauge(
        "gastos.circuito.abierto",
        callbacks=[observar],  # sin unidad: con "1", Prometheus le añadiría _ratio al nombre
        description="1 si el circuit breaker de ese destino no ha vuelto a cerrar (abierto o semiabierto)",
    )
```

```diff
diff --git a/backend/informes/apps.py b/backend/informes/apps.py
index 8bccc23..77a6849 100644
--- a/backend/informes/apps.py
+++ b/backend/informes/apps.py
@@ -5,6 +5,9 @@ class InformesConfig(AppConfig):
     name = "informes"
 
     def ready(self):
+        # Módulo 124: el estado de los circuit breakers hacia el maquetador y estadísticas, como métrica
+        from .infrastructure.metrics import metricas_circuitos
+
         # Las tareas de Celery: Celery solo busca <app>.tasks y las nuestras están en infrastructure/tasks/ (módulo 87)
         from .infrastructure.signals import receivers  # noqa: F401 — módulo 122: los encargos que publica el relay
         from .infrastructure.tasks import (  # noqa: F401
@@ -13,3 +16,5 @@ class InformesConfig(AppConfig):
             generar_informe_task,
             generar_informes_mensuales_task,
         )
+
+        metricas_circuitos.registrar()  # sin OpenTelemetry activo, el SDK nunca llama a la función
```

- **`not c.cerrado`, no `c.abierto`**: 1 mientras el circuito no ha vuelto a cerrar (abierto o semiabierto), 0 cuando una llamada de prueba sale bien. El test de abajo lo fija: semiabierto sin tráfico sigue valiendo 1.
- **`suppress_instrumentation()`**: una lectura de Redis por minuto no merece una traza.
- **Sin Redis, ninguna observación**: un hueco en la gráfica dice "no sé"; un 0 diría "cerrado", que sería mentira.
- **El nombre del circuito es el del *container***: si alguien cambia la clave en uno y no en el otro, el test lo ve.

```python
# backend/informes/tests/infrastructure/test_metricas_circuitos.py
"""El estado de los circuit breakers como métrica (módulo 124): lee la misma clave de Redis que el container."""

import pytest
from django.core.cache import cache

from informes.infrastructure import container
from informes.infrastructure.metrics import metricas_circuitos


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()


def test_uno_por_destino_y_abierto_cuando_lo_abre_el_container(settings):
    settings.MAQUETADOR_GRPC_DESTINO = "maquetador:50051"
    settings.INFORMES_ESTADISTICAS_URL = "https://estadisticas-interno:8443"
    container.circuito_del_maquetador("maquetador:50051").abrir(60)

    medidas = {o.attributes["circuito"]: o.value for o in metricas_circuitos.observar(None)}

    assert medidas == {"maquetador": 1, "estadisticas": 0}


def test_sin_estadisticas_configurado_solo_el_maquetador(settings):
    settings.INFORMES_ESTADISTICAS_URL = ""
    assert [o.attributes for o in metricas_circuitos.observar(None)] == [{"circuito": "maquetador"}]


def test_semiabierto_sin_trafico_sigue_sin_cerrar_hasta_que_una_prueba_sale_bien(settings):
    """Pasado el enfriamiento (la clave «abierto» caduca), el circuito queda semiabierto hasta que alguien llama: sin
    tráfico, indefinidamente. Para la alerta de «más de 5 minutos» eso sigue siendo un destino sin llamada buena."""
    settings.INFORMES_ESTADISTICAS_URL = ""
    circuito = container.circuito_del_maquetador(settings.MAQUETADOR_GRPC_DESTINO)
    circuito.abrir(60)
    cache.delete(circuito.clave_abierto)  # lo que hace el TTL al acabar el enfriamiento

    assert [o.value for o in metricas_circuitos.observar(None)] == [1]
    circuito.llamar(lambda: "la prueba sale bien")
    assert [o.value for o in metricas_circuitos.observar(None)] == [0]
```

## 5. Grafana: el panel y las alertas

### 5.1 El panel «Gastos · servicios»

`infra/observabilidad/grafana/dashboards/servicios.json`, provisionado como los del 84 (en desarrollo se carga solo; en Grafana Cloud se importa, como `gastos.json` en los pasos 5 y 6 del 84, y las alertas igual). Son unas 600 líneas de JSON hechas con el editor de Grafana, así que aquí va lo que tiene y por qué:

| Fila | Panel | Consulta (resumida) | Para qué |
|---|---|---|---|
| **Quien llama** (Django, el *relay* y el maquetador al contestar) | *Rate*, *Errors* y *Duration* (p95) por camino | `rate(gastos_camino_cliente_duracion_seconds_count[…])` por `gastos_camino`, la proporción con `resultado="error"` y `histogram_quantile(0.95, …_bucket)` | Las tres letras de cada camino, vistas por quien llama |
| | Errores por tipo | `increase(…_count{resultado="error"}[$__range])` por `job`, `gastos_camino`, `gastos_destino` y `error_type` | **Por qué** falla: `UNAVAILABLE`, `DEADLINE_EXCEEDED`, `503`, `circuito_abierto`… |
| | *Circuit breakers* abiertos | `max by (circuito) (gastos_circuito_abierto)` | Si Django ha dejado de llamar a alguien, o aún no le ha salido bien la llamada de prueba |
| | Mensajes en las DLQ | `gastos_mensajeria_mensajes{cola=~".*\\.dlq"}` (122) | Lo que nadie procesará |
| **Quien atiende** (el maquetador, estadísticas y Django con las respuestas) | *Rate*, *Errors* y *Duration* por servicio, camino y operación | Lo mismo con `gastos_camino_servidor_duracion_seconds_*` | Las tres letras vistas por quien atiende (incluye lo que rechaza la seguridad) |
| | Rechazos de autenticación | `…_count{error_type=~"401\|403\|UNAUTHENTICATED\|PERMISSION_DENIED"}` | La alerta crítica, en gráfica |
| | Retraso del consumidor de Kafka | `estadisticas_consumidor_retraso` (85) | USE: cuánto trabajo espera |
| | Días para caducar los certificados | `min by (certificado) (gastos_tls_dias_restantes)` (120) | La alerta de prevención |
| **Un trabajo de punta a punta** | Los *logs* de un trabajo | Loki: `{service_name=~".+"} \| trabajo_id = "$trabajo"`, con una variable de texto arriba | Escribes el `trabajo_id` y salen las líneas de Django y del maquetador de ese informe, con el enlace a cada traza |

Las dos primeras filas son RED desde los dos lados a propósito: si el cliente ve errores y el servidor no, el problema está **entre** ellos (la red, el TLS, un *breaker* abierto); si los ven los dos, en el servidor.

### 5.2 Las alertas: el grupo `gastos-caminos`

Cinco reglas sobre esas métricas. Las de la DLQ de RabbitMQ (122), los certificados (120) y el retraso de estadísticas (85) ya existen y no se repiten:

```diff
diff --git a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
--- a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
+++ b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
@@ -298,3 +298,118 @@ groups:
           - refId: C
             datasourceUid: __expr__
             model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
+  # Módulo 124: los caminos entre servicios, con las métricas RED de los tres (gastos.camino.{cliente,servidor}.duracion,
+  # red.py de cada uno) y el estado de los circuit breakers. Lo de antes no se repite aquí: los mensajes en las DLQ de
+  # RabbitMQ (rabbitmq-dlq), los certificados (certificado-caduca) y el retraso de estadísticas (estadisticas-retraso)
+  - orgId: 1
+    name: gastos-caminos
+    folder: Gastos
+    interval: 1m
+    rules:
+      - uid: camino-errores
+        title: Falla más del 5 % de las llamadas de un camino entre servicios
+        condition: C
+        for: 5m
+        annotations:
+          summary: "El camino {{ $labels.gastos_camino }} falla en el {{ humanizePercentage $values.A.Value }} de las llamadas"
+          description: "Panel «Gastos · servicios», «Errores por tipo (cliente)»: el código o el motivo. Runbook, «Parte 9: cuando algo falla entre servicios»"
+        labels: { severidad: aviso }
+        noDataState: OK # sin tráfico no hay errores
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 300, to: 0 }
+            datasourceUid: prometheus
+            model:
+              expr: sum by (gastos_camino) (rate(gastos_camino_cliente_duracion_seconds_count{resultado="error"}[5m])) / sum by (gastos_camino) (rate(gastos_camino_cliente_duracion_seconds_count[5m]))
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.05] } }] }
+      - uid: camino-autenticacion
+        title: Un servicio rechaza la identidad de otro (401, 403, UNAUTHENTICATED, PERMISSION_DENIED)
+        condition: C
+        for: 0s # entre servicios propios no hay rechazos «normales»: el primero es una mala configuración o un ataque
+        annotations:
+          summary: "{{ $labels.job }} rechaza llamadas por {{ $labels.gastos_camino }}: {{ $labels.error_type }}"
+          description: "El motivo exacto, en los logs de {{ $labels.job }} (por trace_id). Token: audiencia, emisor o clave del JWKS; certificado: CA o SAN. Runbook, «Parte 9: cuando algo falla entre servicios»"
+        labels: { severidad: critica }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 600, to: 0 }
+            datasourceUid: prometheus
+            model:
+              # increase() no ve el primer rechazo: la serie de cada job/camino/código nace con él, ya en 1, y con una
+              # sola subida no hay nada que restar. Por eso, también las series que hace 10 minutos no existían (con
+              # su valor: los rechazos desde que nacieron). En ese orden: «or» se queda con la de la izquierda
+              expr: >-
+                sum by (job, gastos_camino, error_type) ((gastos_camino_servidor_duracion_seconds_count{error_type=~"401|403|UNAUTHENTICATED|PERMISSION_DENIED"} unless gastos_camino_servidor_duracion_seconds_count{error_type=~"401|403|UNAUTHENTICATED|PERMISSION_DENIED"} offset 10m) or increase(gastos_camino_servidor_duracion_seconds_count{error_type=~"401|403|UNAUTHENTICATED|PERMISSION_DENIED"}[10m]))
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
+      - uid: maquetacion-lenta
+        title: La maquetación va lenta (p95 > 5 s)
+        condition: C
+        for: 10m
+        annotations:
+          summary: "El p95 de {{ $labels.gastos_camino }} en el maquetador es de {{ $values.A }} s"
+          description: "Por gRPC hay una persona esperando la vista previa (su deadline es de 8 s). Mira la memoria y la CPU del maquetador y los encargos en cola (la ráfaga del día 1)"
+        labels: { severidad: aviso }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 600, to: 0 }
+            datasourceUid: prometheus
+            model:
+              expr: histogram_quantile(0.95, sum by (le, gastos_camino) (rate(gastos_camino_servidor_duracion_seconds_bucket{job=~"maquetador.*",gastos_camino=~"grpc|amqp"}[10m])))
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [5] } }] }
+      - uid: circuito-abierto
+        title: Un circuit breaker lleva abierto más de 5 minutos
+        condition: C
+        for: 5m
+        annotations:
+          summary: "Django no llama a {{ $labels.circuito }} desde hace más de 5 minutos"
+          description: "Abierto un rato es el breaker haciendo su trabajo; tanto, el destino está caído. Runbook, «Parte 9: cuando algo falla entre servicios», «Un circuit breaker abierto»"
+        labels: { severidad: critica }
+        noDataState: OK # sin dato: Beat no exporta (ya avisan otras alertas)
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 300, to: 0 }
+            datasourceUid: prometheus
+            model:
+              # 1 también semiabierto (metricas_circuitos.py): hasta que una llamada de prueba sale bien, sin huecos
+              expr: max by (circuito) (gastos_circuito_abierto)
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
+      - uid: kafka-aparcados
+        title: Estadísticas ha aparcado eventos de Kafka
+        condition: C
+        for: 0s # un evento aparcado no se aplica solo: alguien tiene que mirarlo
+        annotations:
+          summary: "{{ $values.A }} evento(s) aparcados en estadisticas.aparcados en la última hora"
+          description: "python -m estadisticas.reintentar (módulo 85). El motivo, en la cabecera del mensaje aparcado"
+        labels: { severidad: aviso }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 3600, to: 0 }
+            datasourceUid: prometheus
+            model:
+              # El primer aparcado de cada proceso, también (como en la de rechazos: increase() no ve la serie que nace)
+              expr: >-
+                sum((gastos_camino_servidor_duracion_seconds_count{gastos_camino="kafka",error_type="aparcado"} unless gastos_camino_servidor_duracion_seconds_count{gastos_camino="kafka",error_type="aparcado"} offset 1h) or increase(gastos_camino_servidor_duracion_seconds_count{gastos_camino="kafka",error_type="aparcado"}[1h]))
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
```

- **`noDataState: OK`** en todas: sin tráfico no hay errores. Que Beat no exporte, o que un servicio no mande métricas, ya lo vigilan otras alertas (la del *outbox* atascado, la de estadísticas con retraso).
- **La de autenticación, `for: 0s` y crítica.** Los demás errores pueden ser transitorios; un rechazo de identidad entre servicios propios, no.
- 🔎 **`increase()` no ve el primer rechazo.** La serie de cada `job`, camino y código **nace** con su primer rechazo, ya con el valor 1. `increase()` cuenta subidas entre muestras, y una serie que aparece en 1 y se queda en 1 no sube: da 0, y la alerta no saltaría hasta el segundo rechazo. Por eso las dos reglas que tienen que avisar del primero (rechazos y aparcados) suman también **las series que hace 10 minutos (1 hora en la de aparcados) no existían**, con su valor: `(X unless X offset 10m) or increase(X[10m])`. El orden importa: `or` se queda con la serie de la izquierda cuando está en los dos lados. Comprobado en el Prometheus del E2E con el test 4 una sola vez: `increase()` da 0 y la expresión de la regla, 1.
- **La del *breaker*, sobre el valor instantáneo**: `gastos.circuito.abierto` vale 1 también semiabierto (§4.4), así que no tiene huecos entre una prueba fallida y la siguiente, y el `for` de 5 minutos no se reinicia.
- **Cada `description` remite al *runbook*** por el título exacto de su apartado (§7): quien recibe la alerta a las tres de la mañana no tiene que buscar qué hacer.

### 5.3 Comprobadas en un Grafana de verdad

Con la observabilidad de desarrollo (`compose.observabilidad.yaml`), el E2E del §6.5 en marcha y la API de Grafana para leer el estado de cada regla. Las cinco cargan (`health: ok`), y la de autenticación **salta** con el 401 del test 4 del E2E (un JWT de otra audiencia contra el interno), pasado **una sola vez** contra los procesos recién arrancados (y después del Pruébalo del §0, que encarga informes por la cola):

```text
Falla más del 5 % de las llamadas de un camino entre servicios | ok | inactive
    None None None Normal (NoData) El camino {{ $labels.gastos_camino }} falla en el {{ humanizePercentage $values.A.Value }} de las llamadas
Un servicio rechaza la identidad de otro (401, 403, UNAUTHENTICATED, PERMISSION_DENIED) | ok | firing
    None None None Normal (NoData) [no value] rechaza llamadas por [no value]: [no value]
    estadisticas-interno rest 401 Alerting estadisticas-interno rechaza llamadas por rest: 401
La maquetación va lenta (p95 > 5 s) | ok | inactive
    None amqp None Normal El p95 de amqp en el maquetador es de 0.464068413109492 s
    None grpc None Normal El p95 de grpc en el maquetador es de NaN s
Un circuit breaker lleva abierto más de 5 minutos | ok | inactive
    None None estadisticas Normal Django no llama a estadisticas desde hace más de 5 minutos
    None None maquetador Normal Django no llama a maquetador desde hace más de 5 minutos
Estadísticas ha aparcado eventos de Kafka | ok | inactive
    None None None Normal (NoData) [no value] evento(s) aparcados en estadisticas.aparcados en la última hora
```

- **`estadisticas-interno rest 401`**: el camino es `rest` y no `rest-m2m` porque la petición no llegó a la dependencia que sabe quién llama: el *token* no valía (§4.3).
- **El p95 de la maquetación sale `NaN`** en un camino sin subidas en la ventana: aquí, `grpc`, cuya única llamada (la del test 2) es la que hizo nacer la serie, y `rate()` tampoco ve esa primera muestra. `histogram_quantile` sin datos da `NaN`, `NaN > 5` es falso y la alerta no salta (para una alerta de lentitud, una llamada suelta no tiene que contar). El de `amqp` sale de los encargos del test 3 y del Pruébalo.
- **Los dos circuitos, a 0** (`Normal`): `gastos-beat-metricas` exporta uno por destino, y ninguno se ha abierto.
- **Los nombres de las series**, comprobados en Prometheus antes de escribir las reglas: `gastos_camino_servidor_duracion_seconds_count{gastos_camino="…", error_type="…", job="…"}`. El `job` es el `service.name` de cada proceso.

## 6. El E2E entre servicios

### 6.1 La idea: la infraestructura en Docker, los servicios como procesos

Un E2E entre servicios necesita **todo** en marcha a la vez y con la seguridad de producción: los dos *brokers* con TLS y sus usuarios, S3, la observabilidad, y Django, el maquetador y estadísticas con sus certificados, sus claves y sus *tokens*. Se monta en dos mitades:

- **La infraestructura, en Docker**, con los mismos Compose de desarrollo (`compose.yaml`, `compose.eventos.yaml`, `compose.observabilidad.yaml`) y un *overlay* encima, `compose.test.yaml`, que solo cambia el *collector*: además de mandar a Tempo, escribe cada *span* en un archivo (`e2e-servicios/salida/trazas.jsonl`). El test lee ahí cada traza, sin esperar a que Tempo la indexe.
- **Los servicios, como procesos** de la máquina (o del *runner* del CI), cada uno con **su** código y **su** entorno de `uv`, como en el Dev Container (00): `e2e-servicios/procesos.py` los prepara y los arranca.

Y los tests (`e2e-servicios/tests/`) hablan con ellos **como lo haría la SPA**, sin importar nada de su código: login con contraseña, el JWT en `Authorization`, las mismas URL. Lo que necesitan saber (dónde está cada uno, el archivo de trazas, el usuario) se lo dice un JSON, `E2E_CONTEXTO`. Así, los mismos tests sirven contra procesos o contra contenedores.

### 6.2 `compose.test.yaml` y el *collector* del E2E

```yaml
# compose.test.yaml — la infraestructura del E2E entre servicios (módulo 124), sobre la de desarrollo (como el CI; con lo
# de desarrollo parado: -p gastos-e2e es otro proyecto con los mismos puertos de este equipo; grafana, para mirarlo):
#   docker compose -p gastos-e2e -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml \
#     -f compose.test.yaml up -d --wait db redis rabbitmq kafka s3 collector tempo prometheus loki
#   uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka     # los usuarios y ACLs de Kafka
#   docker compose -p gastos-e2e -f compose.yaml exec -T db createdb -U gastos gastos_e2e     # una vez
#   uv run --project e2e-servicios python e2e-servicios/procesos.py --y-probar
#
# RabbitMQ (TLS, un usuario por servicio), Kafka (SASL_SSL, ACLs) y el S3 son los de compose.yaml y
# compose.eventos.yaml, con la CA y las contraseñas de desarrollo (infra/local/): la misma seguridad que producción. La
# observabilidad, la de compose.observabilidad.yaml, con otro collector: el de otelcol.test.yaml, que además escribe
# cada span en e2e-servicios/salida/trazas.jsonl (ahí mira el test cada traza, sin esperar a que Tempo la indexe).
# Los servicios (Django, el maquetador, estadísticas) los arranca procesos.py como procesos de este equipo.
services:
  collector:
    volumes: !override
      - ./infra/observabilidad/otelcol.test.yaml:/etc/otelcol/config.yaml:ro
      - ./e2e-servicios/salida:/salida # trazas.jsonl
    user: "${E2E_UID:-1000}:${E2E_GID:-1000}" # el archivo, de quien lanza el E2E (la imagen corre como 10001)
```

```yaml
# infra/observabilidad/otelcol.test.yaml — el collector del E2E entre servicios (módulo 124, compose.test.yaml)
# El de desarrollo (otelcol.yaml) y, además, cada span en un archivo (una línea JSON de OTLP por lote): el test de los
# tres caminos lee ahí la traza entera de cada uno, sin esperar a que Tempo la indexe.
receivers:
  otlp:
    protocols:
      grpc: { endpoint: 0.0.0.0:4317 }
      http: { endpoint: 0.0.0.0:4318 }

processors:
  memory_limiter:
    check_interval: 1s
    limit_mib: 400
  batch: { timeout: 1s } # en el E2E, que no espere 200 ms × lotes llenos: cada segundo

exporters:
  otlp_grpc/tempo:
    endpoint: tempo:4317
    tls: { insecure: true }
  otlp_http/loki:
    endpoint: http://loki:3100/otlp
  otlp_http/prometheus:
    endpoint: http://prometheus:9090/api/v1/otlp
    tls: { insecure: true }
  file/trazas:
    path: /salida/trazas.jsonl # el volumen ./e2e/salida (compose.test.yaml)
    flush_interval: 1s

service:
  pipelines:
    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo, file/trazas] }
    metrics: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
    logs: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/loki] }
```

- **`volumes: !override`**: sustituye los volúmenes del `collector` de `compose.observabilidad.yaml` en vez de sumarse a ellos (la configuración del *collector* va en la misma ruta).
- **`user:`**: el archivo de trazas queda de quien lanza el E2E, no del usuario 10001 de la imagen.
- **`batch: { timeout: 1s }`** y el exportador `file/trazas` con `flush_interval: 1s`: el test espera las trazas, y no tiene sentido que esperen lotes llenos.

### 6.3 `procesos.py`: preparar y arrancar

`e2e-servicios/` es un proyecto de `uv` aparte, como cada servicio, pero sin paquete (`package = false`): solo los tests y sus tres dependencias (`httpx` para hablar con los servicios, `pypdfium2` para leer el PDF y `pytest`). No importa nada de Django, del maquetador ni de estadísticas:

```toml
# e2e-servicios/pyproject.toml
[project]
name = "e2e-servicios"
version = "1.0"
description = "Módulo 124: el E2E de los tres caminos entre servicios (gRPC, REST M2M y OBO, RabbitMQ) y Kafka"
requires-python = ">=3.13"
dependencies = []

[dependency-groups]
dev = ["httpx>=0.28", "pypdfium2>=5.14", "pytest>=9.1", "ruff>=0.17"]

[tool.uv]
package = false

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
addopts = "-ra -p no:cacheprovider"

[tool.ruff]
line-length = 120
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]
```

`uv lock`, dentro de `e2e-servicios/`, genera su `uv.lock`, que se sube al repo como los de los servicios (el CI lo instala con `uv sync --locked`). Su `.gitignore`, el de un proyecto de Python, y en el de la raíz, la carpeta donde el E2E deja las trazas, los *logs* de cada proceso y los nombres de las claves:

```bash
# e2e-servicios/.gitignore
.venv
__pycache__/
.pytest_cache/
.ruff_cache/
```

```diff
diff --git a/.gitignore b/.gitignore
index 2ce9efb..fd7db54 100644
--- a/.gitignore
+++ b/.gitignore
@@ -8,3 +8,5 @@ infra/local/ca/
 infra/local/kafka/
 # Módulo 122: las contraseñas y las definiciones (con sus hashes) de RabbitMQ de desarrollo (uv run infra/rabbitmq/definiciones.py desarrollo)
 infra/local/rabbitmq/
+# Módulo 124: lo que deja el E2E entre servicios (las trazas del collector, los logs y las claves de usar y tirar)
+e2e-servicios/salida/
```

Y el que prepara y arranca los procesos:

```python
# e2e-servicios/procesos.py — el E2E entre servicios con los servicios como PROCESOS de este equipo (módulo 124)
#
#   docker compose -p gastos-e2e -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml \
#     -f compose.test.yaml up -d --wait db redis rabbitmq kafka s3 collector tempo prometheus loki
#   uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka     # los usuarios y ACLs de Kafka
#   docker compose -p gastos-e2e -f compose.yaml exec -T db createdb -U gastos gastos_e2e     # una vez
#   uv run --project e2e-servicios python e2e-servicios/procesos.py --y-probar
# (la orden del CI, .github/workflows/ci.yml; con lo de desarrollo parado: -p gastos-e2e usa los mismos puertos)
#
# Los brokers (RabbitMQ con TLS y sus usuarios, Kafka con SASL_SSL y sus ACLs), el S3 y la observabilidad son los de
# Docker (compose.test.yaml); Django, el maquetador y estadísticas, procesos con SU código y SU entorno de uv, como en
# el Dev Container (módulo 00). Con la misma seguridad que en producción: mTLS con la CA de desarrollo entre Django, el
# maquetador y estadísticas; los tokens de servicio (private_key_jwt) y el token exchange del authorization server de
# Django; los usuarios de RabbitMQ y de Kafka de desarrollo. Todos exportan su telemetría al collector del E2E, que
# escribe cada span en salida/trazas.jsonl.
#
# Lo que hace, en orden: las claves de usar y tirar (salida/claves.env), las bases de datos (migrate + seed; alembic),
# los topics, el bucket, gastos-backend registrado con su política de token exchange, y los 10 procesos. Con
# --y-probar, pasa tests/ contra ellos y los para; sin él, se quedan en marcha hasta Ctrl-C (para mirar Grafana).
#
# Lo que NO prueba (y sí probaría el mismo test contra contenedores): las imágenes (Dockerfile, usuario sin
# privilegios, read_only, límites de memoria) ni la red interna de Docker con sus nombres. Ver salida/contexto.json.
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = Path(__file__).resolve().parent / "salida"
CA = RAIZ / "infra" / "local" / "ca"
PUERTOS = {
    "web": int(os.environ.get("E2E_PUERTO_WEB", 8124)),
    "estadisticas_api": int(os.environ.get("E2E_PUERTO_ESTADISTICAS", 8224)),
    "interno": int(os.environ.get("E2E_PUERTO_INTERNO", 8543)),
    "grpc": int(os.environ.get("E2E_PUERTO_GRPC", 50124)),
    "grpc_salud": int(os.environ.get("E2E_PUERTO_GRPC_SALUD", 50125)),
}
RABBITMQ_PUERTO = os.environ.get("RABBITMQ_PUERTO", "5671")
KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
S3 = os.environ.get("E2E_S3", "http://localhost:9000")
OTLP = os.environ.get("E2E_OTLP", "http://localhost:4318")
DJANGO_DB = os.environ.get("E2E_DATABASE_URL", "postgres://gastos:gastos@localhost:5432/gastos_e2e")
ESTADISTICAS_DB = os.environ.get(
    "E2E_ESTADISTICAS_DATABASE_URL", "postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas_e2e"
)
REDIS = os.environ.get("E2E_REDIS_URL", "redis://localhost:6379/14")
WEB = f"http://localhost:{PUERTOS['web']}"
EMISOR = f"{WEB}/api/oauth"


def comun(servicio: str) -> dict:
    """Lo de todos: OpenTelemetry al collector del E2E (con lotes cortos: el test espera las trazas), logs en JSON."""
    return {
        "PATH": os.environ["PATH"],
        "HOME": os.environ.get("HOME", "/tmp"),
        "OTEL_ENABLED": "true",
        "OTEL_SERVICE_NAME": servicio,
        "OTEL_EXPORTER_OTLP_ENDPOINT": OTLP,
        "OTEL_BSP_SCHEDULE_DELAY": "500",
        "OTEL_BLRP_SCHEDULE_DELAY": "500",
        "OTEL_METRIC_EXPORT_INTERVAL": "5000",
        "OTEL_RESOURCE_ATTRIBUTES": "deployment.environment.name=e2e",
        "LOG_FORMAT": "json",
        **{k: v for k, v in os.environ.items() if k in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "UV_CACHE_DIR")},
    }


def django(servicio: str, claves: dict) -> dict:
    return comun(servicio) | claves | {
        "DJANGO_SETTINGS_MODULE": "config.settings.dev",
        "DJANGO_SECRET_KEY": "e2e-no-es-secreto",
        "DATABASE_URL": DJANGO_DB,
        "REDIS_URL": REDIS,
        "MFA_CLAVES": "ZGV2LW5vLXVzYXItZW4tcHJvZHVjY2lvbi0wMTIzNDU=",
        "OAUTH_ISSUER": EMISOR,
        "S3_ENDPOINT_URL": S3,
        "RABBITMQ_PUERTO": RABBITMQ_PUERTO,
        "KAFKA_BOOTSTRAP_SERVERS": KAFKA,
        "INFORMES_MAQUETADOR": "cola",  # el de producción: lo síncrono (vista previa) por gRPC; el informe, por la cola
        "MAQUETADOR_GRPC_DESTINO": f"localhost:{PUERTOS['grpc']}",
        "INFORMES_ESTADISTICAS_URL": f"https://localhost:{PUERTOS['interno']}",
        "METRICAS_GLOBALES": "false",
    }  # fmt: skip


def maquetador(servicio: str) -> dict:
    contrasena = _leer_env(RAIZ / "infra" / "local" / "rabbitmq" / "maquetador.env")["MAQUETADOR_RABBITMQ_CONTRASENA"]
    return comun(servicio) | {
        "MAQUETADOR_DIRECCION": f"127.0.0.1:{PUERTOS['grpc']}",
        "MAQUETADOR_DIRECCION_SALUD": f"127.0.0.1:{PUERTOS['grpc_salud']}",
        "MAQUETADOR_TLS_DIR": str(CA / "maquetador"),
        "MAQUETADOR_EMISOR": EMISOR,
        "MAQUETADOR_JWKS_URL": f"{EMISOR}/.well-known/jwks.json",
        "MAQUETADOR_ENTREGAS": json.dumps([f"{S3}/gastos/informes/"]),
        "MAQUETADOR_RABBITMQ_PUERTO": RABBITMQ_PUERTO,
        "MAQUETADOR_RABBITMQ_CONTRASENA": contrasena,
        "MAQUETADOR_PROCESOS": "1",
    }  # fmt: skip


def estadisticas(servicio: str) -> dict:
    kafka = _leer_env(RAIZ / "infra" / "local" / "kafka" / "estadisticas.env")
    return comun(servicio) | kafka | {
        "DATABASE_URL": ESTADISTICAS_DB,
        "KAFKA_BOOTSTRAP_SERVERS": KAFKA,
        "KAFKA_CA": str(CA / "estadisticas" / "ca.crt"),
        "JWT_JWKS_URL": f"{WEB}/api/v1/auth/jwks/",
        "OAUTH_EMISOR": EMISOR,
        "OAUTH_JWKS_URL": f"{EMISOR}/.well-known/jwks.json",
        "INTERNO_TLS_DIR": str(CA / "estadisticas"),
        "INTERNO_PUERTO": str(PUERTOS["interno"]),
    }  # fmt: skip


def _leer_env(archivo: Path) -> dict:
    return dict(
        linea.split("=", 1) for linea in archivo.read_text().splitlines() if "=" in linea and not linea.startswith("#")
    )


def ejecutar(orden: list[str], *, cwd: Path, entorno: dict, capturar=False) -> str:
    r = subprocess.run(["uv", "run", "-q", *orden], cwd=cwd, env=entorno, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"Falló {' '.join(orden)} en {cwd.name}:\n{r.stdout[-2000:]}\n{r.stderr[-4000:]}")
    return r.stdout if capturar else ""


def claves() -> dict:
    """Las claves de Django (la de la SPA, la de OIDC y la de gastos-backend), nuevas en cada E2E."""
    base = comun("gastos-claves") | {"DJANGO_SETTINGS_MODULE": "config.settings.dev", "DJANGO_SECRET_KEY": "e2e",
                                      "DATABASE_URL": DJANGO_DB, "OTEL_ENABLED": "false"}  # fmt: skip
    salida = ""
    for orden in (["generar_clave_jwt"], ["generar_clave_oidc"],
                  ["generar_clave_de_servicio", "--jwks", str(SALIDA / "gastos-backend.jwks.json")]):  # fmt: skip
        salida += ejecutar(["python", "manage.py", *orden], cwd=RAIZ / "backend", entorno=base, capturar=True)
    encontradas = dict(re.findall(r'^([A-Z_]+)="?(.*?)"?$', salida, re.MULTILINE))
    (SALIDA / "claves.env").write_text("".join(f"{k}=…\n" for k in encontradas))  # solo los nombres: no se guardan
    return encontradas


def preparar(c: dict) -> None:
    entorno = django("gastos-preparar", c) | {"OTEL_ENABLED": "false"}
    b = RAIZ / "backend"
    for orden in (
        ["migrate", "--noinput", "-v", "0"],
        ["flush", "--noinput"],  # cada E2E desde cero (la base de datos es suya: gastos_e2e)
        ["seed", "--movimientos", "120", "--forzar"],  # demo@example.com, su hogar y movimientos (por los use cases)
        ["crear_topics"],
        ["crear_cliente_oauth", "Gastos (backend)", "--tipo", "servicio", "--client-id", "gastos-backend",
         "--scopes", "maquetador:maquetar estadisticas:informes",
         "--audiencia", "https://maquetador.gastos.internal=maquetador:maquetar",
         "--audiencia", "https://estadisticas.gastos.internal=estadisticas:informes",
         "--intercambio", "https://estadisticas.gastos.internal=gastos:leer",
         "--jwks", str(SALIDA / "gastos-backend.jwks.json")],
    ):  # fmt: skip
        ejecutar(["python", "manage.py", *orden], cwd=b, entorno=entorno)
    codigo = (
        f"import boto3; s3 = boto3.client('s3', endpoint_url='{S3}', aws_access_key_id='rustfs', "
        "aws_secret_access_key='rustfs12345', region_name='us-east-1')\n"
        "nombres = [x['Name'] for x in s3.list_buckets().get('Buckets', [])]\n"
        "'gastos' in nombres or s3.create_bucket(Bucket='gastos')"
    )
    ejecutar(["python", "-c", codigo], cwd=b, entorno=entorno)
    e = RAIZ / "estadisticas"
    ejecutar(["python", "-c", _CREAR_BD_ESTADISTICAS.format(url=ESTADISTICAS_DB)], cwd=e, entorno=estadisticas("x"))
    ejecutar(["alembic", "upgrade", "head"], cwd=e, entorno=estadisticas("estadisticas-migrate"))


_CREAR_BD_ESTADISTICAS = """
import psycopg
from sqlalchemy.engine import make_url
u = make_url("{url}")
with psycopg.connect(host=u.host, port=u.port, user=u.username, password=u.password, dbname="postgres",
                     autocommit=True) as c:
    c.execute(f'DROP DATABASE IF EXISTS "{{u.database}}" WITH (FORCE)')
    c.execute(f'CREATE DATABASE "{{u.database}}"')
"""


def procesos(c: dict) -> dict[str, tuple[list[str], Path, dict]]:
    b, m, e = RAIZ / "backend", RAIZ / "maquetador", RAIZ / "estadisticas"
    return {
        "gastos-web": (["gunicorn", "config.asgi:application", "--worker-class", "uvicorn_worker.UvicornWorker",
                        "--bind", f"127.0.0.1:{PUERTOS['web']}", "--workers", "1", "--no-control-socket"],
                       b, django("gastos-web", c)),
        "gastos-worker": (["celery", "-A", "config", "worker", "-l", "info", "-Q", "default", "-c", "1",
                           "-n", "default@e2e"], b, django("gastos-worker", c)),
        "gastos-relay": (["python", "manage.py", "publicar_eventos"], b, django("gastos-relay", c)),
        "gastos-informes-respuestas": (["python", "manage.py", "escuchar_respuestas_maquetador"], b,
                                       django("gastos-informes-respuestas", c)),
        "gastos-beat-metricas": (["python", "manage.py", "shell", "-c", _SOLO_METRICAS], b,
                                 django("gastos-beat", c) | {"METRICAS_GLOBALES": "true"}),
        "maquetador": (["python", "-m", "maquetador.grpc"], m, maquetador("maquetador")),
        "maquetador-cola": (["python", "-m", "maquetador.cola"], m, maquetador("maquetador-cola")),
        "estadisticas-interno": (["python", "-m", "estadisticas.interno"], e, estadisticas("estadisticas-interno")),
        "estadisticas-api": (["uvicorn", "estadisticas.api:app", "--host", "127.0.0.1",
                              "--port", str(PUERTOS["estadisticas_api"])], e, estadisticas("estadisticas-api")),
        "estadisticas-consumidor": (["python", "-m", "estadisticas.consumidor"], e,
                                    estadisticas("estadisticas-consumidor")),
    }  # fmt: skip


# Beat exporta las métricas globales (el estado de los circuitos, el outbox…) y programa tareas; en el E2E solo hace
# falta lo primero: un proceso que carga Django con METRICAS_GLOBALES=true y espera
_SOLO_METRICAS = "import time\nwhile True: time.sleep(60)"


# 180 s: la primera vez cada entorno compila su bytecode mientras arrancan los diez procesos, y en una máquina de 2 CPU
# la API de estadísticas llegó a tardar más de 90 s en contestar. Sin error en su log, es que no le dio tiempo.
def esperar(url: str, *, segundos: float = 180, **kwargs) -> None:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        try:
            with urllib.request.urlopen(url, timeout=2, **kwargs):
                return
        except OSError:
            time.sleep(0.5)
    sys.exit(f"{url} no contesta en {segundos} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--y-probar", action="store_true", help="pasa los tests y lo para todo")
    args = parser.parse_args()
    for senal in (signal.SIGTERM, signal.SIGINT):  # también en segundo plano (ahí SIGINT llega ignorado)
        signal.signal(senal, lambda *_: sys.exit(130))
    # salida/ es también el volumen del collector: se vacía por dentro, sin borrarla (ni trazas.jsonl, que el collector
    # tiene abierto; cada traza tiene su trace_id, así que lo de antes no estorba)
    SALIDA.mkdir(exist_ok=True)
    for viejo in SALIDA.iterdir():
        if viejo.name != "trazas.jsonl":
            shutil.rmtree(viejo) if viejo.is_dir() else viejo.unlink()
    (SALIDA / "logs").mkdir()
    print("Claves y bases de datos…", flush=True)
    c = claves()
    preparar(c)
    vivos: dict[str, subprocess.Popen] = {}
    try:
        for nombre, (orden, cwd, entorno) in procesos(c).items():
            log = open(SALIDA / "logs" / f"{nombre}.log", "w")  # noqa: SIM115 — abierto mientras vive el proceso
            vivos[nombre] = subprocess.Popen(["uv", "run", "-q", *orden], cwd=cwd, env=entorno, stdout=log,
                                             stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip
        esperar(f"{WEB}/health/live/")
        esperar(f"http://localhost:{PUERTOS['estadisticas_api']}/estadisticas/v1/salud")
        time.sleep(5)  # los consumidores (Celery, la cola, Kafka) conectan
        muertos = [n for n, p in vivos.items() if p.poll() is not None]
        if muertos:
            sys.exit(f"Se han parado: {muertos} (salida/logs/)")
        contexto = {
            "web": WEB,
            "estadisticas_api": f"http://localhost:{PUERTOS['estadisticas_api']}",
            "interno": f"https://localhost:{PUERTOS['interno']}",
            "tls": {"backend": str(CA / "backend")},
            "trazas": str(SALIDA / "trazas.jsonl"),
            "logs": str(SALIDA / "logs"),
            "usuario": {"email": "demo@example.com", "password": "demo12345-demo"},
            "modo": "procesos",
            "pids": {n: p.pid for n, p in vivos.items()},
        }
        (SALIDA / "contexto.json").write_text(json.dumps(contexto, indent=2))
        print(f"En marcha: {', '.join(vivos)}", flush=True)
        if args.y_probar:
            entorno = os.environ | {"E2E_CONTEXTO": str(SALIDA / "contexto.json")}
            r = subprocess.run(["uv", "run", "-q", "pytest", "-v"], cwd=Path(__file__).parent, env=entorno)
            sys.exit(r.returncode)
        signal.pause()
    finally:
        for p in vivos.values():
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
        for p in vivos.values():
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)


if __name__ == "__main__":
    main()
```

Lo que hace, en orden, y por qué:

1. **Claves de usar y tirar** en cada ejecución (la del JWT de la SPA, la de OIDC y la de `gastos-backend` con su JWKS), con las mismas órdenes de `manage.py` que en producción. En `salida/claves.env` solo quedan **los nombres**: un archivo de claves en una carpeta de artefactos del CI acabaría descargado por cualquiera.
2. **Las bases de datos desde cero**: `migrate`, `flush` y `seed` en Django, en `gastos_e2e`, que es suya y no la de desarrollo (`migrate` no crea bases de datos: se crea una vez con `createdb`, §6.5); y la de estadísticas, borrada, creada y migrada con Alembic (`_CREAR_BD_ESTADISTICAS`). Cada E2E empieza igual.
3. **Lo que en producción es un paso del *runbook***: `crear_topics`, el *bucket* y **`gastos-backend` registrado** con sus audiencias, su política de *token exchange* y su JWKS. Si falta, la vista previa falla y los informes salen sin la sección: es el paso 6 del primer despliegue (§7.1), y el E2E lo da igual que en producción.
4. **Los diez procesos**, cada uno con su `OTEL_SERVICE_NAME` (será el `service.name` de sus *spans*), `LOG_FORMAT=json` y su *log* en `salida/logs/`: `web` con gunicorn y uvicorn (como en producción), el *worker*, el *relay*, el de respuestas, uno que exporta las métricas globales (el estado de los *breakers*, §4.4), el maquetador por gRPC y por la cola, y estadísticas con su interno, su API y su consumidor.
5. **Con `--y-probar`**, pasa los tests y lo para todo (también si falla: `finally` y `killpg` a cada grupo de procesos). Sin él, se queda en marcha hasta `Ctrl-C`, para mirar Grafana o lanzar el Pruébalo del §0. Los *pids* de los procesos quedan en `salida/contexto.json`.

### 6.4 Los tests: cada camino, y su traza entera

En `e2e-servicios/tests/test_tres_caminos.py` (la carpeta es la de `testpaths` del `pyproject.toml`):

```python
# e2e-servicios/tests/test_tres_caminos.py
"""El E2E entre servicios (módulo 124): cada camino de punta a punta, con la seguridad de producción, y su traza entera.

Contra servicios que ya están en marcha (procesos.py, o los mismos como contenedores): lo que necesita, en el JSON de
E2E_CONTEXTO. Habla con Django como la SPA (login con contraseña, el JWT en Authorization) y lee las trazas del archivo
del collector del E2E (infra/observabilidad/otelcol.test.yaml). Cada petición a Django devuelve su trace_id en la
cabecera `traceresponse` (módulo 84): así se encuentra la traza de cada camino.

  1. Kafka: un movimiento nuevo llega a la proyección de estadísticas (relay → Kafka → consumidor).
  2. gRPC + REST OBO: la vista previa del informe, con la sección de estadísticas pedida en nombre de la persona.
  3. REST M2M + RabbitMQ: el informe pedido, con la sección pedida en nombre de gastos-backend y el PDF por la cola.
  4. Un token de otra audiencia contra el endpoint interno de estadísticas: 401.
"""

import io
import json
import os
import ssl
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import httpx
import pypdfium2
import pytest

CONTEXTO = json.loads(Path(os.environ["E2E_CONTEXTO"]).read_text())
MES = f"{date.today().replace(day=1) - timedelta(days=1):%Y-%m}"  # el mes pasado: el del informe del día 1
CON_ESTADISTICAS = "El día de la semana con más gasto"
SIN_ESTADISTICAS = "Las estadísticas no estaban disponibles"


# ── Las trazas del collector ──
def spans_de(traza: str) -> list[dict]:
    """Los spans de una traza, del archivo del collector: [{servicio, nombre, id, padre, kind, atributos}]."""
    encontrados = []
    contenido = Path(CONTEXTO["trazas"]).read_text()
    lineas = contenido.splitlines()
    if lineas and not contenido.endswith("\n"):
        lineas.pop()  # la última, sin su salto de línea: el collector aún la está escribiendo
    for linea in lineas:
        for rs in json.loads(linea).get("resourceSpans", []):
            recurso = {a["key"]: _valor(a["value"]) for a in rs["resource"].get("attributes", [])}
            for ss in rs.get("scopeSpans", []):
                for s in ss.get("spans", []):
                    if s["traceId"] == traza:
                        encontrados.append({
                            "servicio": recurso.get("service.name"), "nombre": s["name"], "id": s["spanId"],
                            "padre": s.get("parentSpanId", ""), "kind": s.get("kind"),
                            "atributos": {a["key"]: _valor(a["value"]) for a in s.get("attributes", [])},
                        })  # fmt: skip
    return encontrados


def _valor(v: dict):
    return next(iter(v.values())) if v else None


def cortes(spans: list[dict]) -> tuple[list, list]:
    """Las raíces (sin padre) y los huérfanos (su padre no está en la traza): [(servicio, nombre)]."""
    ids = {s["id"] for s in spans}
    raices = [(s["servicio"], s["nombre"]) for s in spans if not s["padre"]]
    huerfanos = [(s["servicio"], s["nombre"]) for s in spans if s["padre"] and s["padre"] not in ids]
    return raices, huerfanos


def esperar_traza(
    traza: str, servicios: set[str], *, nombres: frozenset[str] = frozenset(), segundos: float = 60
) -> list[dict]:
    """La traza, cuando ya está entera: spans de todos esos servicios, alguno con cada nombre de `nombres`, una sola
    raíz y ningún huérfano. Cada proceso exporta sus spans por lotes (cada medio segundo) y por su cuenta, y un span
    sale cuando termina: el de un hijo puede llegar al archivo antes que el de su padre, que termina después. Si al
    cabo de `segundos` no está entera, devuelve lo que haya, y las comprobaciones del test dicen qué falta."""
    fin = time.monotonic() + segundos
    while True:
        spans = spans_de(traza) if Path(CONTEXTO["trazas"]).exists() else []
        raices, huerfanos = cortes(spans)
        entera = (
            servicios <= {s["servicio"] for s in spans}
            and nombres <= {s["nombre"] for s in spans}
            and len(raices) == 1
            and not huerfanos
        )
        if entera or time.monotonic() > fin:
            return spans
        time.sleep(0.5)


def arbol_entero(spans: list[dict]) -> None:
    """Cada span cuelga de otro de la MISMA traza, salvo la raíz: nada se ha cortado por el camino."""
    raices, huerfanos = cortes(spans)
    assert len(raices) == 1 and not huerfanos, (raices, huerfanos)


def padre_de(spans: list[dict], hijo: dict) -> dict:
    return next(s for s in spans if s["id"] == hijo["padre"])


def traza_de(respuesta: httpx.Response) -> str:
    return respuesta.headers["traceresponse"].split("-")[1]  # 00-<trace_id>-<span_id>-01


def logs(proceso: str) -> list[dict]:
    lineas = (Path(CONTEXTO["logs"]) / f"{proceso}.log").read_text().splitlines()
    return [json.loads(x) for x in lineas if x.startswith("{")]


def texto(pdf: bytes) -> str:
    documento = pypdfium2.PdfDocument(io.BytesIO(pdf))
    return " ".join(p.get_textpage().get_text_range() for p in documento).replace("\r\n", " ").replace("\n", " ")


# ── La SPA ──
@pytest.fixture(scope="module")
def spa():
    with httpx.Client(base_url=CONTEXTO["web"], timeout=30, trust_env=False) as c:
        r = c.post("/api/v1/auth/login/", json=CONTEXTO["usuario"])
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access']}"
        yield c


def primero(r: httpx.Response) -> dict:
    """El primer elemento de una lista de la API (paginada o no)."""
    datos = r.json()
    return (datos["results"] if isinstance(datos, dict) else datos)[0]


@pytest.fixture(scope="module")
def hogar(spa) -> int:
    return primero(spa.get("/api/v1/hogares/"))["id"]


def tendencia(spa, hogar) -> dict:
    with httpx.Client(base_url=CONTEXTO["estadisticas_api"], headers=dict(spa.headers), trust_env=False) as c:
        r = c.get(f"/estadisticas/v1/hogares/{hogar}/tendencia", params={"meses": 2})
    assert r.status_code == 200, r.text
    return {m["mes"]: m for m in r.json()["meses"]}


# ── 1. Kafka ──
def test_kafka_un_movimiento_llega_a_estadisticas_en_la_misma_traza(spa, hogar):
    cuenta = primero(spa.get(f"/api/v1/hogares/{hogar}/cuentas/"))["id"]
    hoy = date.today()
    fin = time.monotonic() + 60
    while (antes := tendencia(spa, hogar).get(f"{hoy:%Y-%m}")) is None and time.monotonic() < fin:
        time.sleep(1)  # el seed también llega por Kafka: hasta que la proyección lo tiene
    nuevo = {"fecha": f"{hoy:%Y-%m-%d}", "importe": "-12.34", "concepto": "E2E", "cuenta": cuenta}
    r = spa.post(f"/api/v1/hogares/{hogar}/movimientos/", json=nuevo)
    assert r.status_code == 201, r.text
    fin = time.monotonic() + 60
    while time.monotonic() < fin:
        despues = tendencia(spa, hogar)[f"{hoy:%Y-%m}"]
        if float(despues["gastos"]) == pytest.approx(float(antes["gastos"]) + 12.34):
            break
        time.sleep(1)
    else:
        pytest.fail(f"El movimiento no llega a estadísticas: {antes} → {despues}")

    spans = esperar_traza(
        traza_de(r),
        {"gastos-web", "gastos-relay", "estadisticas-consumidor"},
        nombres=frozenset({"publish gastos.movimientos", "process gastos.movimientos"}),
    )
    arbol_entero(spans)
    [publicar] = [s for s in spans if s["nombre"] == "publish gastos.movimientos"]
    [procesar] = [s for s in spans if s["nombre"] == "process gastos.movimientos"]
    assert publicar["servicio"] == "gastos-relay" and procesar["servicio"] == "estadisticas-consumidor"
    assert procesar["padre"] == publicar["id"]  # el consumidor cuelga de la publicación del relay
    assert procesar["atributos"]["estadisticas.resultado"] == "guardado"


# ── 2. gRPC + REST en nombre de la persona ──
def test_vista_previa_por_grpc_con_las_estadisticas_en_nombre_de_la_persona(spa, hogar):
    r = spa.get(f"/api/v1/hogares/{hogar}/informes/{MES}/vista-previa/")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf", r.text[:300]
    assert CON_ESTADISTICAS in texto(r.content)

    traza = traza_de(r)
    spans = esperar_traza(traza, {"gastos-web", "maquetador", "estadisticas-interno"})
    arbol_entero(spans)
    [grpc] = [s for s in spans if s["servicio"] == "maquetador" and s["nombre"].endswith("/MaquetarInforme")]
    assert padre_de(spans, grpc)["servicio"] == "gastos-web"  # el span de cliente de gRPC de Django
    [interno] = [s for s in spans if s["servicio"] == "estadisticas-interno" and s["kind"] == 2]  # SERVER
    assert interno["atributos"]["gastos.camino"] == "rest-obo"
    assert interno["atributos"]["gastos.identidad.act"] == "gastos-backend"
    [agrupa] = [s for s in spans if s["nombre"] == "estadisticas resumen-informe"]
    assert agrupa["atributos"]["gastos.camino"] == "rest-obo"
    # El token exchange, en la misma traza: la llamada al token endpoint de Django desde Django
    assert any(s["servicio"] == "gastos-web" and "/api/oauth/token" in str(s["atributos"]) for s in spans)
    # Y en los logs JSON de estadísticas, la auditoría con el trace_id de esta traza
    auditoria = [x for x in logs("estadisticas-interno") if x["name"] == "estadisticas.auditoria"]
    assert any(x["trace_id"] == traza and "por el usuario" in x["message"] for x in auditoria)


# ── 3. REST M2M + RabbitMQ ──
def test_informe_por_la_cola_con_las_estadisticas_en_nombre_de_gastos_backend(spa, hogar):
    r = spa.post(f"/api/v1/hogares/{hogar}/informes/", json={"mes": MES})
    assert r.status_code == 202, r.text
    fin = time.monotonic() + 90
    while (pdf := spa.get(f"/api/v1/hogares/{hogar}/informes/{MES}/pdf/")).status_code != 200:
        assert time.monotonic() < fin, "El informe no llega"
        time.sleep(1)
    assert CON_ESTADISTICAS in texto(pdf.content)

    traza = traza_de(r)
    esperados = {"gastos-web", "gastos-worker", "estadisticas-interno", "gastos-relay", "maquetador-cola",
                 "gastos-informes-respuestas"}  # fmt: skip
    spans = esperar_traza(
        traza,
        esperados,
        nombres=frozenset(
            {"publish maquetador.encargos", "process maquetador.encargos", "process gastos.informes.respuestas"}
        ),
    )
    assert esperados <= {s["servicio"] for s in spans}
    arbol_entero(spans)
    [interno] = [s for s in spans if s["servicio"] == "estadisticas-interno" and s["kind"] == 2]
    assert (
        interno["atributos"]["gastos.camino"] == "rest-m2m"
        and not interno["atributos"]["gastos.identidad.en_nombre_de"]
    )
    [encargo] = [s for s in spans if s["nombre"] == "process maquetador.encargos"]
    assert padre_de(spans, encargo)["nombre"] == "publish maquetador.encargos"
    assert padre_de(spans, encargo)["servicio"] == "gastos-relay"
    [respuesta] = [s for s in spans if s["nombre"] == "process gastos.informes.respuestas"]
    assert padre_de(spans, respuesta)["servicio"] == "maquetador-cola"
    trabajo = encargo["atributos"]["messaging.message.conversation_id"]
    assert respuesta["atributos"]["messaging.message.conversation_id"] == trabajo
    # El trabajo_id en los logs JSON del maquetador y de Django, con el trace_id de esta traza
    por_proceso = defaultdict(list)
    for proceso in ("maquetador-cola", "gastos-relay", "gastos-informes-respuestas"):
        por_proceso[proceso] = [x for x in logs(proceso) if x.get("trabajo_id") == trabajo]
    assert any(x["trace_id"] == traza for x in por_proceso["maquetador-cola"]), por_proceso


# ── 4. Identidades que no son ──
def test_un_token_de_otra_audiencia_no_vale_en_estadisticas(spa, hogar):
    """El JWT de la SPA (audiencia gastos-api) contra el endpoint interno, con el certificado de gastos-backend: la
    conexión pasa (mTLS) y el token no (es de otra audiencia y de otro emisor)."""
    tls = Path(CONTEXTO["tls"]["backend"])
    contexto = ssl.create_default_context(cafile=tls / "ca.crt")
    contexto.load_cert_chain(tls / "tls.crt", tls / "tls.key")
    # El TLS como lo monta Django (TlsDeServicio): nuestra CA y el certificado de gastos-backend; directo, sin proxy
    with httpx.Client(verify=contexto, trust_env=False) as c:
        r = c.get(f"{CONTEXTO['interno']}/estadisticas/v1/interno/hogares/{hogar}/resumen-informe",
                  params={"mes": MES}, headers={"Authorization": spa.headers["Authorization"]})  # fmt: skip
    assert r.status_code == 401
    with pytest.raises(httpx.TransportError):  # sin certificado de cliente, el handshake no termina
        sin_certificado = ssl.create_default_context(cafile=tls / "ca.crt")
        httpx.get(f"{CONTEXTO['interno']}/estadisticas/v1/salud", verify=sin_certificado, trust_env=False)
```

| Test | Qué hace | Qué comprueba de la traza |
|---|---|---|
| 1. Kafka | Crea un movimiento por la API y espera a que la tendencia de estadísticas lo sume | Una traza `gastos-web → gastos-relay → estadisticas-consumidor`; `process gastos.movimientos` cuelga de `publish gastos.movimientos` |
| 2. gRPC + REST OBO | Pide la vista previa: un PDF **con** la sección de estadísticas | El maquetador cuelga del cliente gRPC de Django; el interno lleva `rest-obo` y `act = gastos-backend`; la llamada al *token endpoint* del *token exchange* está en la misma traza; y la auditoría JSON de estadísticas tiene ese `trace_id` |
| 3. REST M2M + RabbitMQ | Pide el informe (202) y espera su PDF, con la sección | **Seis** procesos (seis `service.name`) en una traza; el interno, `rest-m2m` y no en nombre de nadie; el encargo cuelga de la publicación del *relay* y la respuesta de la del maquetador, con el mismo `trabajo_id`; y ese `trabajo_id` en los *logs* JSON del maquetador con este `trace_id` |
| 4. Identidades que no son | El JWT de la SPA (otra audiencia) contra el interno, con el certificado de `gastos-backend`; y sin certificado | 401 (el TLS pasa, el *token* no); sin certificado, el *handshake* no termina |

Los cinco caminos, en tres tests: Kafka (1), gRPC y REST OBO (2), REST M2M y RabbitMQ (3); de ahí el nombre del archivo, y los «tres caminos» del *job* del CI. El cuarto no es un camino: comprueba un rechazo.

Lo que hace que sean tests **de la traza** y no solo de la respuesta:

- **`traza_de`**: cada respuesta de Django lleva la cabecera `traceresponse` (84) con su `trace_id`. Así se encuentra la traza de **esa** petición entre todas las del archivo.
- **`arbol_entero`**: una sola raíz y **ningún huérfano** (ningún *span* cuyo padre no esté en la traza). Un servicio que no propague el contexto produce justo eso: un huérfano, o una segunda raíz.
- **`esperar_traza`**: cada proceso exporta por lotes (cada 500 ms en el E2E, `OTEL_BSP_SCHEDULE_DELAY`) y por su cuenta, y un *span* sale cuando termina. Así, el de un hijo puede llegar al archivo antes que el de su padre, que termina después: leída en ese momento, la traza tiene huérfanos que no lo son. Por eso no basta con esperar un rato fijo. Se sondea el archivo, con un plazo, hasta que la traza está **entera**: *spans* de todos los servicios esperados, los *spans* con nombre que el test va a mirar (`nombres`), una sola raíz y ningún huérfano. Si se agota el plazo, `arbol_entero` y las demás comprobaciones dicen qué falta.
- **`spans_de`** se salta la última línea del archivo si aún no tiene su salto de línea: el *collector* la está escribiendo.

La salida, desde cero (con la receta del §6.5):

```text
Claves y bases de datos…
En marcha: gastos-web, gastos-worker, gastos-relay, gastos-informes-respuestas, gastos-beat-metricas, maquetador, maquetador-cola, estadisticas-interno, estadisticas-api, estadisticas-consumidor
============================= test session starts ==============================
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- /workspace/e2e-servicios/.venv/bin/python
rootdir: /workspace/e2e-servicios
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 4 items
tests/test_tres_caminos.py::test_kafka_un_movimiento_llega_a_estadisticas_en_la_misma_traza PASSED [ 25%]
tests/test_tres_caminos.py::test_vista_previa_por_grpc_con_las_estadisticas_en_nombre_de_la_persona PASSED [ 50%]
tests/test_tres_caminos.py::test_informe_por_la_cola_con_las_estadisticas_en_nombre_de_gastos_backend PASSED [ 75%]
tests/test_tres_caminos.py::test_un_token_de_otra_audiencia_no_vale_en_estadisticas PASSED [100%]
============================== 4 passed in 7.43s ===============================
```

### 6.5 Ponerlo en marcha en tu máquina

Es lo que hace el *job* del CI (§6.6), con dos diferencias.

**Sin `-p gastos-e2e`.** En el *runner* del CI no hay nada más arrancado, y el E2E va en un proyecto de Compose propio. En tu equipo está el entorno de desarrollo, el proyecto `gastos-dev` (el `name:` de `compose.yaml`), y otro proyecto chocaría con sus puertos (5432, 6379, 5671, 9000, 9092, 4317 y 4318, 3000). Además, dentro del Dev Container, `localhost:5671`, `:9092`, `:4318`… los reenvía `socat` a los contenedores de `gastos-dev` (los `REENVIOS` de `.devcontainer/compose.yaml`): aunque arrancaras otros, los procesos hablarían con los de desarrollo. Por eso, en tu equipo, el *overlay* se aplica **al mismo proyecto**. Solo se recrea el `collector`, con `otelcol.test.yaml`; lo demás son tus contenedores de siempre. Tus datos no se tocan: el E2E tiene sus bases de datos (`gastos_e2e` y `estadisticas_e2e`) y su base de Redis (la 14). La orden de las cabeceras de `compose.test.yaml` y `procesos.py` es la del CI, con `-p gastos-e2e`: en tu equipo solo vale con todo lo de `gastos-dev` parado y fuera del Dev Container.

**Dónde va cada orden.** Las de `docker compose`, en la terminal del Mac, desde la raíz del repo (el Dev Container no lleva Docker). El resto, en una terminal del Dev Container: ahí están `uv`, las librerías de sistema de WeasyPrint que necesita el maquetador y los reenvíos a `localhost`.

Antes, detén lo que tengas lanzado en el Dev Container (`runserver`, Celery, el *relay*, el maquetador, estadísticas): usan las mismas colas de RabbitMQ y los mismos grupos de consumidores de Kafka que los procesos del E2E, y se quedarían con parte de sus mensajes. Los contenedores pueden seguir arrancados.

En la terminal del Mac, la infraestructura (con `grafana`, para mirarlo después) y la base de datos de Django, esta solo la primera vez:

```bash
mkdir -p e2e-servicios/salida
docker compose -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml -f compose.test.yaml \
  up -d --wait db redis rabbitmq kafka s3 collector tempo prometheus loki grafana
docker compose -f compose.yaml exec -T db createdb -U gastos gastos_e2e     # una vez
```

El *collector* escribe `trazas.jsonl` como el usuario 1000 (`E2E_UID` y `E2E_GID` de `compose.test.yaml`), que es `dev`, el del Dev Container; en macOS, además, Docker Desktop traduce los permisos. Fuera del Dev Container, en Linux, expórtalas antes con tu usuario, como el CI: `export E2E_UID=$(id -u) E2E_GID=$(id -g)`. La carpeta se crea antes para que no la cree Docker, como `root`.

En una terminal del Dev Container, los usuarios y las ACLs de Kafka (si tu volumen de Kafka ya los tiene, dice `✅ Nada que cambiar`), los entornos de cada servicio y el E2E:

```bash
uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
for d in backend maquetador estadisticas e2e-servicios; do (cd $d && uv sync --locked); done
uv run --project e2e-servicios python e2e-servicios/procesos.py --y-probar
```

Sin `createdb`, `procesos.py` se para en el primer `migrate` con `database "gastos_e2e" does not exist`. La primera vez tarda más (cada entorno compila su *bytecode* mientras arrancan diez procesos): si dice que algo «no contesta en 180 s», su *log* está en `e2e-servicios/salida/logs/`; si no hay ningún error, vuelve a lanzarlo.

Para dejarlo en marcha (Grafana en http://localhost:3000, el Pruébalo del §0, el ejercicio 1), `procesos.py` **sin** `--y-probar`, y los tests, cuando quieras, en otra terminal del Dev Container:

```bash
uv run --project e2e-servicios python e2e-servicios/procesos.py      # hasta Ctrl-C
cd e2e-servicios && E2E_CONTEXTO=salida/contexto.json uv run pytest -v
```

Al terminar, en la terminal del Mac, el *collector* de desarrollo otra vez (sin `compose.test.yaml`, vuelve a su `otelcol.yaml`):

```bash
docker compose -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml up -d collector
```

🔎 **Comprobado** en un equipo sin Dev Container, con estas mismas órdenes en un solo proyecto de Compose (y otros puertos en el anfitrión, que allí estaban ocupados): sin `createdb`, el error de arriba; con él, los cuatro tests en verde; una segunda vez, `aprovisionar.py` sin nada que cambiar y otra vez en verde, y el `collector` de vuelta con `otelcol.yaml`.

### 6.6 En el CI

Un *job* `e2e-servicios`, **después** de los de `backend`, `maquetador` y `estadisticas` (`needs`): es el más caro, y si un servicio no pasa sus propios tests no tiene sentido montarlos todos. Si falla, sube `e2e-servicios/salida/` (las trazas y los *logs* de cada proceso) como artefacto: para entender un E2E roto hacen falta los dos. El otro *job* nuevo, `ejemplo-bff`, es el del §8:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 87b8271..d54b28c 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -242,6 +242,58 @@ jobs:
       - name: Contrato de Pact de los encargos al día (módulo 122; lo escribe el maquetador, que los consume)
         run: git diff --exit-code -- ../contratos/pacts
 
+  e2e-servicios: # módulo 124: los tres caminos entre servicios de punta a punta, con la seguridad de producción
+    runs-on: ubuntu-latest
+    needs: [backend, maquetador, estadisticas] # el más caro: solo si cada servicio ya pasa sus tests
+    steps:
+      - uses: actions/checkout@v6
+      - uses: astral-sh/setup-uv@v7
+        with:
+          enable-cache: true
+          cache-dependency-glob: "**/uv.lock"
+      - name: Sistema (WeasyPrint, para el maquetador)
+        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core
+      - name: La CA, las contraseñas de RabbitMQ y de Kafka de desarrollo
+        run: |
+          sudo sed -i -E 's/^(::1\s+)localhost(\s+|$)/\1/' /etc/hosts # localhost = 127.0.0.1, donde publican Kafka y los servicios (si no, se prueba antes ::1)
+          uv run infra/ca/crear.py desarrollo
+          uv run infra/rabbitmq/definiciones.py desarrollo
+          uv run infra/kafka/aprovisionar.py desarrollo
+      - name: La infraestructura del E2E (compose.test.yaml), los usuarios y las ACLs de Kafka y las bases de datos
+        run: |
+          mkdir -p e2e-servicios/salida
+          export E2E_UID=$(id -u) E2E_GID=$(id -g)
+          docker compose -p gastos-e2e -f compose.yaml -f compose.eventos.yaml -f compose.observabilidad.yaml \
+            -f compose.test.yaml up -d --wait db redis rabbitmq kafka s3 collector tempo prometheus loki
+          uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
+          docker compose -p gastos-e2e -f compose.yaml exec -T db createdb -U gastos gastos_e2e
+      - name: Los entornos de cada servicio
+        run: for d in backend maquetador estadisticas e2e-servicios; do (cd $d && uv sync --locked); done
+      - name: E2E (los servicios como procesos de este runner, contra la infraestructura de Docker)
+        run: uv run --project e2e-servicios python e2e-servicios/procesos.py --y-probar
+      - name: Las trazas y los logs, si algo falla
+        if: failure()
+        uses: actions/upload-artifact@v6
+        with: { name: e2e-servicios, path: e2e-servicios/salida, retention-days: 7 }
+
+  ejemplo-bff: # módulo 124: el ejemplo del Backend for Frontend (fuera de Gastos: docs/ejemplos/bff)
+    runs-on: ubuntu-latest
+    defaults:
+      run:
+        working-directory: docs/ejemplos/bff
+    steps:
+      - uses: actions/checkout@v6
+      - uses: astral-sh/setup-uv@v7
+        with:
+          enable-cache: true
+          cache-dependency-glob: docs/ejemplos/bff/uv.lock
+      - run: uv sync --locked
+      - name: Lint, formato y tests
+        run: |
+          uv run ruff check .
+          uv run ruff format --check .
+          uv run pytest
+
   contratos: # módulo 118: los .proto, con buf (su imagen de Docker: nada que instalar)
     runs-on: ubuntu-latest
     steps:
```

### 6.7 Procesos frente a contenedores: lo que prueba y lo que no

Dicho claro, porque un E2E que parece cubrir más de lo que cubre es peor que ninguno:

| | Este E2E (procesos) | Un E2E con contenedores |
|---|---|---|
| Protocolos, TLS y mTLS, `private_key_jwt`, *token exchange*, usuarios y permisos de RabbitMQ, SCRAM y ACLs de Kafka | **Sí**: los de producción, con la CA de desarrollo | Sí |
| Las trazas de punta a punta y los *logs* JSON | **Sí** | Sí |
| Las **imágenes**: el `Dockerfile`, el usuario sin privilegios, `read_only`, lo que trae y lo que no la imagen de producción | **No** | Sí |
| La **red interna de Docker** y sus nombres (`maquetador:50051`, `estadisticas-interno:8443`); los certificados se comprueban contra `localhost` | **No** | Sí |
| Los **topes de memoria** de `compose.prod.yaml` | **No** | Sí (con los mismos topes) |
| Depurar un servicio con el depurador de VS Code mientras corre el E2E | **Sí**: es un proceso de tu máquina | Más difícil |
| Lo que hay que construir antes | Nada: `uv sync` | Las tres imágenes |

Por eso los tests no saben cómo se arrancó cada servicio (`E2E_CONTEXTO`): el siguiente paso natural es un perfil `servicios` en `compose.test.yaml` que arranque las **imágenes** de Django, el maquetador y estadísticas en su red interna, con un `contexto.json` que apunte a ellas, y pase **los mismos tests**. En el CI de GitHub se pueden construir las imágenes; ese perfil no está escrito porque no se ha podido ejecutar (§9).

## 7. Producción: el *runbook*, la memoria y el coste

### 7.1 El *runbook* de la Parte 9

Cada módulo de la Parte añadió al *runbook* su apartado (la CA y los certificados, los secretos por servicio, Kafka, RabbitMQ, la vista previa en nombre de la persona). Este módulo añade lo que los une: **en qué orden** se hace todo la primera vez, las rotaciones en una tabla, y qué hacer con cada alerta nueva:

````diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -198,6 +198,91 @@ RabbitMQ habla **solo TLS** (5671, el certificado `rabbitmq` de la CA interna, e
 - **Firmar los encargos (ejercicio 1)**: `INFORMES_FIRMAR_ENCARGOS=true` en Django y, en el maquetador, `MAQUETADOR_FIRMANTES` (el `gastos-backend.jwks.json` del 119, montado de solo lectura) y `MAQUETADOR_EXIGIR_FIRMA=true`. Primero el maquetador (que compruebe sin exigir), después Django (que firme) y por último exigir. Rotar la clave de gastos-backend (más arriba) obliga a poner también la nueva en ese JWKS antes de firmar con ella.
 - **El certificado del broker** caduca como los demás: lo mide Beat en el handshake (`gastos_tls_dias_restantes{certificado="rabbitmq"}`, la misma alerta). Rotar = `subir-certificados.sh` y desplegar: cambia la huella de `.env.rabbitmq` y el broker se recrea (unos segundos sin RabbitMQ: los encargos esperan en el outbox, Celery y los consumidores reconectan).
 
+## Parte 9: el primer despliegue con los servicios (módulos 118-124)
+
+Lo que hay que hacer una vez por entorno, en este orden, la primera vez que se despliega una versión con la Parte 9 (cada paso tiene su apartado arriba; aquí solo el orden y la comprobación):
+
+1. **La CA y los certificados** («Los certificados de mTLS», «La primera vez»): `infra/ca/<entorno>.crt` y `infra/secretos/ca-<entorno>.key` commiteados y `infra/aws/subir-certificados.sh <entorno>`.
+2. **Los secretos por servicio en SSM.** `infra/aws/subir-secretos.sh <entorno>` sube a `/gastos/<entorno>/<servicio>/` (`backend`, `maquetador`, `estadisticas`, `relay`, `respuestas` y `kafka`). Si el entorno viene del módulo 86, quedan los planos (`/gastos/<entorno>/CLAVE`, sin servicio): `aws ssm get-parameters-by-path --path /gastos/<entorno>/ --query 'Parameters[].Name' --output text` (sin `--recursive`: solo el primer nivel), compáralos con `infra/secretos/plantilla.env` y bórralos con `aws ssm delete-parameters --names …`; después, `terraform apply` (la Lambda de los tickets lee de `/gastos/<entorno>/backend`). Hasta borrarlos no pasa nada: `desplegar-desde-ssm.sh` ya no los lee, pero un secreto viejo olvidado en SSM es un secreto de más.
+3. **La clave de gastos-backend** (módulo 119): `uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json` en tu máquina; la línea `GASTOS_BACKEND_CLAVE_OAUTH=…`, con `sops edit infra/secretos/<entorno>.env`, y `subir-secretos.sh` otra vez.
+4. **Kafka y RabbitMQ con los volúmenes vacíos** («Kafka: usuarios, ACLs y certificado» y «RabbitMQ: usuarios, colas y DLQ», «El primer despliegue»).
+5. **Desplegar** (`git tag` o, a mano, `VERSION=… ./infra/desplegar.sh`).
+6. **Registrar gastos-backend en el authorization server** (una vez; la base de datos lo guarda):
+
+   ```bash
+   dc cp gastos-backend.jwks.json web:/tmp/gastos-backend.jwks.json
+   dc exec web python manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio --client-id gastos-backend \
+     --scopes "maquetador:maquetar estadisticas:informes" \
+     --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
+     --audiencia https://estadisticas.gastos.internal=estadisticas:informes \
+     --intercambio https://estadisticas.gastos.internal=gastos:leer --jwks /tmp/gastos-backend.jwks.json
+   ```
+
+   (si ya existía del 119, solo la política: «La vista previa en nombre de la persona»). Hasta este paso, Django no consigue sus tokens de servicio (el authorization server no conoce a gastos-backend: lo dice el log de `web`), así que la vista previa falla (el maquetador no se llama sin token) y los informes salen por la cola, pero sin la sección de estadísticas.
+7. **Comprobar**: `dc ps` (todo `Up`; `maquetador`, `maquetador-cola`, `estadisticas-interno`, `relay` e `informes-respuestas` incluidos); una vista previa desde la web (con la sección «El día de la semana con más gasto»); pedir un informe y que llegue; en Grafana, el panel «Gastos · servicios» con tráfico en los cinco caminos (`grpc`, `rest-obo`, `rest-m2m`, `amqp`, `kafka`) y las alertas de `gastos-caminos` en verde.
+
+## Parte 9: las rotaciones
+
+Cada una tiene su apartado arriba (cuatro, de los ejercicios 2 del 90, 119, 120 y 121: si no los hiciste, ese apartado no está); todas se hacen sin cortes, en dos o tres despliegues:
+
+| Qué | Cuándo | Dónde |
+|---|---|---|
+| La clave de gastos-backend (`private_key_jwt`) | Una vez al año, o si se filtra | «Rotar la clave de gastos-backend» (ejercicio 2 del 119) |
+| La clave de los ID tokens y de los tokens de servicio (el JWKS) | Una vez al año, o si se filtra | «Rotar la clave de los ID tokens» (ejercicio 2 del 90; la misma clave firma los JWT de servicio y los del token exchange) |
+| Los certificados de mTLS | 90 días (la alerta avisa a 14) | «Los certificados de mTLS», «Rotar» |
+| La CA interna | 5 años, o si se filtra su clave | «Cambiar de CA sin cortes» (ejercicio 2 del 120) |
+| Las contraseñas de Kafka | Si se filtran, o con la persona que las conocía | «Kafka: rotar una contraseña sin cortes» (ejercicio 2 del 121) |
+| Las contraseñas de RabbitMQ | Ídem | «RabbitMQ: usuarios, colas y DLQ» (las definiciones se reimportan en cada despliegue) |
+
+## Parte 9: cuando algo falla entre servicios
+
+**Seguir una petición o un informe.** Cada respuesta de Django lleva su `trace_id` en la cabecera `traceresponse` (y su `X-Request-ID`). En Grafana, Tempo con ese `trace_id` enseña la traza entera, con los tres servicios: la vista previa (Django → maquetador por gRPC, Django → estadísticas en nombre de la persona), el informe (la tarea → estadísticas en nombre de gastos-backend → el relay → `maquetador.encargos` → el maquetador → `gastos.informes.respuestas` → Django) y un movimiento (Django → el relay → Kafka → estadísticas). Un informe puede cruzar varias trazas (un reintento del barrido es otra ejecución): lo que las une es el `trabajo_id`, que va en los logs de Django y del maquetador. En el panel «Gastos · servicios», «Un trabajo de punta a punta»; en Loki, `{service_name=~".+"} | trabajo_id = "<trabajo>"`. En la máquina, los logs son JSON con los mismos campos: `dc logs maquetador-cola | grep '"trabajo_id": "<trabajo>"'`.
+
+### Un circuit breaker abierto
+
+La alerta «Un circuit breaker lleva abierto más de 5 minutos» (`gastos_circuito_abierto{circuito}`): Django ha dejado de llamar a ese destino porque falló cinco veces seguidas, y pasados 30 segundos la llamada siguiente hace de prueba (la métrica vale 1 hasta que una sale bien: sin llamadas, el circuito sigue sin cerrar). Mientras, con `circuito="maquetador"` la vista previa contesta 503 (pedir el informe sigue funcionando: va por la cola) y con `circuito="estadisticas"` los informes salen sin la sección, con la nota. No hay que cerrarlo a mano: se cierra solo con la primera llamada de prueba que sale bien. Lo que hay que mirar es el destino:
+
+- `dc ps maquetador estadisticas-interno` y sus logs: ¿arrancado? ¿sin memoria (`OOMKilled` en `docker inspect`)?
+- El motivo exacto de los fallos, en el panel «Errores por tipo (cliente)»: `UNAVAILABLE` (no contesta, o el handshake de mTLS no termina: el certificado), `DEADLINE_EXCEEDED` o `RESOURCE_EXHAUSTED` (no da abasto: la ráfaga del día 1 o un proceso atascado), `502`/`503`/`504` o `ConnectError` en estadísticas.
+- Si es el certificado («Los certificados de mTLS»): `openssl x509 -in tls/<servicio>/tls.crt -noout -enddate` en la máquina.
+- Para forzar que Django lo pruebe ya (después de arreglarlo): `dc exec web python manage.py shell -c "from django.core.cache import cache; cache.delete_many(['cb:maquetador:maquetador:50051:abierto'])"` (el nombre, `cb:<circuito>:<destino>:abierto`; en estadísticas, `cb:estadisticas:<INFORMES_ESTADISTICAS_URL>:abierto`).
+
+### Un servicio rechaza la identidad de otro
+
+La alerta «Un servicio rechaza la identidad de otro» (`401`/`403` en estadísticas, `UNAUTHENTICATED`/`PERMISSION_DENIED` en el maquetador): entre servicios propios, el primero ya es un incidente o una mala configuración. El motivo está en el log del que rechaza (por `trace_id`): un token de otra audiencia o de otro emisor (`OAUTH_ISSUER` distinto en Django y en el servicio), un `kid` que el JWKS ya no publica (una rotación con un paso saltado), un certificado de otro servicio (el SAN), o un scope que la política del cliente no da (`crear_cliente_oauth`, `intercambios_de_cliente`). Si nadie ha cambiado nada, puede ser alguien probando desde dentro de la red: guarda los logs antes de que roten.
+
+### Un camino con errores o lento
+
+«Falla más del 5 % de las llamadas de un camino» y «La maquetación va lenta»: en «Gastos · servicios», qué camino, qué servicio y qué código. Para la maquetación lenta, `docker stats` del maquetador (CPU: cada PDF son 1-2 s de un núcleo; memoria: el tope es 512 MB) y, el día 1, la cola de encargos (`dc exec rabbitmq rabbitmqctl list_queues -p /servicios name messages consumers`): con la ráfaga, los encargos esperan; no se pierden.
+
+### Eventos aparcados en Kafka
+
+«Estadísticas ha aparcado eventos de Kafka»: un evento que estadísticas no puede aplicar (mal formado, de un esquema que no entiende) está en `estadisticas.aparcados`, con el motivo en sus cabeceras; los demás siguen. Arreglado el motivo (normalmente, una versión de estadísticas), `dc run --rm estadisticas-consumidor python -m estadisticas.reintentar`. Los de RabbitMQ, en «RabbitMQ: usuarios, colas y DLQ».
+
+## Parte 9: memoria y coste
+
+Medido en el E2E entre servicios (`e2e-servicios/`, módulo 124), con un proceso de cada, en marcha y después de los tres caminos. Los procesos de Python, con los ajustes de desarrollo; los brokers y la observabilidad, en Docker:
+
+| Proceso | RSS | Tope en `compose.prod.yaml` |
+|---|---|---|
+| `web` (gunicorn + 1 worker de uvicorn) | 380 MB | 1 GB (con 3 workers) |
+| `worker` (Celery, 1 hijo) | 627 MB | — |
+| `relay`, `informes-respuestas` | 324 MB, 331 MB | 512 MB cada uno |
+| `maquetador` (gRPC), `maquetador-cola`, con 1 proceso de PDF | 246 MB, 229 MB | 512 MB cada uno |
+| `estadisticas-interno`, `-api`, `-consumidor` | 126 MB, 131 MB, 118 MB | 192 MB, 256 MB, 256 MB |
+| RabbitMQ | 112 MB | 512 MB |
+| Kafka (heap de 512 MB; en producción, 384) | 688 MB | 1 GB |
+
+**Lo que el E2E no mide igual que producción:**
+
+- **El maquetador, con un proceso de PDF.** En producción son dos (`MAQUETADOR_PROCESOS`, 2 por defecto): el servidor (o el consumidor) y los dos procesos, maquetando a la vez, ocupan 250-300 MiB, y 310-360 con un mes de 500 movimientos (medido como `docker stats`: la memoria del cgroup sin la caché inactiva).
+- **La web, con un worker.** Cada worker de uvicorn es un Django entero (unos 260 MB de PSS en reposo con `prod.py`, más al atender), y en producción son tres: unos 0,8 GB en reposo, cerca de su tope de 1 GB con carga.
+- **Los ajustes de desarrollo.** `relay` e `informes-respuestas` cargan Django entero, con el asistente y todas las apps: unos 280 MB de RSS solo al arrancar con `prod.py`.
+
+En el primer despliegue, `docker stats --no-stream` con todo en marcha y después de un informe: un proceso que choca con su tope muere (`OOMKilled` en `docker inspect`) y Docker lo reinicia en bucle (el *outbox* no pierde nada, pero no publica).
+
+**Coste en AWS: 0 $ más.** Ni ALB, ni NAT, ni MSK, ni Private CA, ni Secrets Manager: todo va en la EC2 y en el clúster de Aurora que ya existen, y SSM Parameter Store estándar no cobra. Lo que sube es la memoria de la `m7i-flex.large` (8 GB, a 0,107 $/h mientras existe): los procesos nuevos de la Parte 9 (`maquetador`, `maquetador-cola`, `informes-respuestas` y `estadisticas-interno`) suman unos 0,93 GB medidos por entorno (algo más de 1 GB con los dos procesos de PDF de cada maquetador; 1,7 GB con sus topes), el doble con staging. Antes de encender staging con la Parte 9, `free -m` en la máquina con producción en marcha: si no quedan 1,2 GB libres, no cabe.
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
````

Lo que conviene entender del primer despliegue:

- **El orden no es arbitrario.** Los certificados antes que nada (sin ellos no arrancan el maquetador ni el interno); los secretos por servicio antes de desplegar (cada proceso lee **su** `.env`); los *brokers* con los volúmenes vacíos, para que carguen usuarios, ACLs y topología como código; y **registrar `gastos-backend` después de desplegar**, porque el *authorization server* es la propia base de datos de Django.
- **La migración de SSM** es la única parte "de una vez" que no se repite: los parámetros planos del 86 (`/gastos/<entorno>/CLAVE`) pasan a `/gastos/<entorno>/<servicio>/` (120) y los viejos se borran. Un secreto olvidado en SSM no rompe nada, pero es un secreto de más.
- **Qué pasa si te saltas el paso 6**: Django no consigue sus *tokens* de servicio, la vista previa falla (el maquetador no se llama sin *token*) y los informes salen por la cola, pero sin la sección de estadísticas. Es exactamente lo que el E2E prepara (§6.3) y lo que el paso 7 comprueba.
- **Las alertas remiten aquí** por el título del apartado (§5.2): "Un circuit breaker abierto", "Un servicio rechaza la identidad de otro", "Un camino con errores o lento", "Eventos aparcados en Kafka".

### 7.2 La memoria, medida

Con el E2E en marcha (§6.5, sin `--y-probar`) y después de los cuatro tests, el RSS de cada árbol de procesos (sin el propio `uv run`, que en producción no está: la imagen arranca `python` directamente) y `docker stats` de los contenedores. El primero es un *script* con la biblioteca estándar que lee `/proc`, así que va en el Dev Container, la misma máquina que los procesos: guárdalo como `~/cursos/labs/124-observabilidad/memoria.py` y lánzalo desde la raíz del repo con `python3 ~/cursos/labs/124-observabilidad/memoria.py e2e-servicios/salida/contexto.json`. El segundo, en la terminal del Mac: `docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'` (los nombres llevan el prefijo del proyecto de Compose del equipo donde se midió; en el tuyo, `gastos-dev-`):

```python
"""La memoria de los procesos del E2E (RSS de cada árbol: el `uv run` y su proceso de Python, con sus hijos)."""
import json, os, sys
from pathlib import Path

def hijos(pid):
    todos = {}
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                campos = (d / "stat").read_text().rsplit(")", 1)[1].split()
                todos.setdefault(int(campos[1]), []).append(int(d.name))
            except OSError:
                pass
    pila, vistos = [pid], []
    while pila:
        p = pila.pop(); vistos.append(p); pila += todos.get(p, [])
    return vistos

def rss(pid):
    try:
        for l in Path(f"/proc/{pid}/status").read_text().splitlines():
            if l.startswith("VmRSS:"):
                return int(l.split()[1]) / 1024
    except OSError:
        return 0
    return 0

ctx = json.loads(Path(sys.argv[1]).read_text())
total = 0
for nombre, pid in ctx["pids"].items():
    arbol = hijos(pid)
    # sin el propio `uv run` (en producción no está: la imagen arranca python directamente)
    mb = sum(rss(p) for p in arbol[1:])
    total += mb
    print(f"{nombre:28} {mb:7.1f} MB  ({len(arbol) - 1} procesos)")
print(f"{'total':28} {total:7.1f} MB")
```

```text
gastos-web                     379.5 MB  (2 procesos)
gastos-worker                  627.1 MB  (2 procesos)
gastos-relay                   323.7 MB  (1 procesos)
gastos-informes-respuestas     330.6 MB  (1 procesos)
gastos-beat-metricas           296.4 MB  (1 procesos)
maquetador                     245.8 MB  (3 procesos)
maquetador-cola                229.2 MB  (3 procesos)
estadisticas-interno           125.5 MB  (1 procesos)
estadisticas-api               131.4 MB  (1 procesos)
estadisticas-consumidor        118.2 MB  (1 procesos)
total                         2807.5 MB
```

```text
gastos124-grafana-1 207.5MiB / 7.836GiB
gastos124-collector-1 115.1MiB / 7.836GiB
gastos124-s3-1 126.3MiB / 7.836GiB
gastos124-loki-1 117.1MiB / 7.836GiB
gastos124-tempo-1 135.8MiB / 7.836GiB
gastos124-prometheus-1 51.93MiB / 7.836GiB
gastos124-rabbitmq-1 111.6MiB / 7.836GiB
gastos124-kafka-1 688.1MiB / 7.836GiB
```

Cómo leerlo:

- **Lo que añade la Parte 9 a cada entorno** son cuatro procesos: `maquetador` (246 MB), `maquetador-cola` (229 MB), `informes-respuestas` (331 MB) y `estadisticas-interno` (126 MB). Unos **0,93 GB por entorno**, el doble con *staging*.
- **Un proceso que solo carga Django ocupa unos 300 MB** con los ajustes de desarrollo: el *relay* (324 MB), el de respuestas (331 MB) y el de métricas (296 MB) apenas hacen nada más. Es lo que cuesta importar Django con todas sus apps.
- 🔎 **Compara cada cifra con su tope en `compose.prod.yaml`** (la tabla del *runbook*). Un proceso que llega a su tope muere (`OOMKilled`) y Docker lo reinicia, en bucle: el *outbox* no pierde nada, pero no publica. Con `prod.py`, Django ocupa casi lo mismo (unos 280 MB solo al cargarse), y por eso el *relay* y el de respuestas tienen 512 MB. Dos cifras del E2E son menores que en producción: el maquetador, con un proceso de PDF (en producción son dos: 250-360 MiB, medidos como `docker stats`, con su tope de 512 MB), y la web, con un *worker* (en producción, tres, cerca de su tope de 1 GB). En el primer despliegue, `docker stats --no-stream` con todo en marcha, antes de fiarse de un tope: el *runbook* lo pide así.
- **`estadisticas-interno`, el más justo en proporción**: 126 MB con OpenTelemetry y los *logs* por OTLP activos, de un tope de 192 MB (el 65 %, casi como el *relay* y el de respuestas con sus 512 MB; el maquetador y las otras dos piezas de estadísticas no llegan al 52 %). Es de los que hay que mirar primero en `docker stats` en el primer despliegue.
- **Kafka es lo más grande** (688 MB con un *heap* de 512 MB) y ya estaba desde el 85; RabbitMQ, 112 MB.

### 7.3 El coste

**0 $ más en AWS.** Ni ALB, ni NAT, ni MSK, ni AWS Private CA, ni Secrets Manager: todo va en la EC2 y en el clúster de Aurora que ya existen, y SSM Parameter Store estándar no cobra. Lo que sube es la memoria de la `m7i-flex.large` (8 GB). Antes de encender *staging* con la Parte 9, `free -m` en la máquina con producción en marcha: si no queda más de 1,2 GB libre, no cabe (*runbook*, «Parte 9: memoria y coste»). Las alternativas gestionadas que una empresa pagaría (MSK, Private CA, un ALB por servicio) están en cada módulo de la Parte, en su "qué cambiaría en una empresa".

## 8. BFF (*Backend for Frontend*): el navegador sin *tokens*

> Esta sección es teoría y un ejemplo aparte, en `docs/ejemplos/bff/`. **El login de Gastos no cambia**: la SPA sigue con el *access token* en memoria y el *refresh* en una *cookie* `HttpOnly` (35), que es válido y habitual. Lo que queda aquí es entender la alternativa más estricta, saber cuándo la elegiría una empresa y poder explicarla en una entrevista.

### 8.1 Qué es

Un **BFF** es un servidor propio del *frontend*, en su **mismo sitio**, que hace de **cliente OAuth confidencial** por el navegador:

1. **El login lo hace el BFF**: *authorization code* con PKCE, con su secreto (o su clave). La persona inicia sesión en el *authorization server*, como siempre, pero el `code` vuelve al BFF, y es el BFF quien lo cambia por los *tokens*.
2. **Los *tokens* se quedan en el servidor**: el *access token* y el *refresh token* viven en la sesión del BFF (en memoria, Redis o la base de datos).
3. **El navegador recibe una *cookie* de sesión**: un identificador al azar, `HttpOnly`, `Secure` y `SameSite=Strict`, que no es un *token* de nada fuera del BFF.
4. **La SPA llama a la API a través del BFF** (`/bff/api/…`): el BFF busca la sesión por la *cookie*, pone `Authorization: Bearer <access>` y reenvía. Si el *access* está a punto de caducar, lo renueva **él**, con el *refresh*, sin que el navegador se entere.

> **Dos significados del mismo nombre.** "BFF" nació (Sam Newman) como **un *backend* por cada tipo de cliente** (uno para la web, otro para la app móvil), que agrega y adapta las APIs de los microservicios a lo que necesita esa pantalla. El de esta sección es el uso de **seguridad** que define RFC 10017: un *backend* que guarda los *tokens* por el navegador. En la práctica suelen ser la misma pieza; en una entrevista, conviene decir de cuál hablas.

RFC 10017 (BCP 212, *OAuth 2.0 for Browser-Based Applications*, agosto de 2026) describe tres arquitecturas para una aplicación de navegador, de más a menos estricta:

| | §6.1 **BFF** | §6.2 ***Token-mediating backend*** | §6.3 **Cliente OAuth en el navegador** |
|---|---|---|---|
| Quién es el cliente OAuth | El BFF (confidencial) | Un *backend* (confidencial) | La SPA (pública, con PKCE) |
| Dónde está el *access token* | En el servidor | En el navegador (el *backend* se lo da) | En el navegador |
| Dónde está el *refresh token* | En el servidor | En el servidor | En el navegador (rotado o ligado a una clave) |
| Quién llama a la API | El BFF, por el navegador | El navegador, directamente | El navegador, directamente |

El login propio de Gastos (35) no es OAuth: es la API emitiendo sus propios JWT para su SPA, con el *refresh* en una *cookie* `HttpOnly` con `SameSite=Strict` y la ruta `/api/v1/auth/`, rotado en cada uso (y uno reutilizado cierra la sesión, 92). Comparte con §6.2 y §6.3 lo esencial para esta comparación: **el *access token* está en el navegador**.

![Dónde viven los tokens. A la izquierda, la SPA de Gastos: el access token de 10 minutos en memoria (JavaScript lo tiene y lo manda en Authorization) y el refresh en una cookie HttpOnly que solo viaja a /api/v1/auth/; un XSS puede hacerse con el access token y llevárselo, y pedir otro a /auth/refresh/ mientras la página está abierta, pero no puede leer el refresh. A la derecha, el BFF: el navegador solo tiene la cookie __Host-sesion (HttpOnly, Secure, Strict), el BFF guarda el access y el refresh y llama a la API con el Bearer; un XSS puede hacer peticiones por el BFF mientras la página está abierta, pero no se lleva ningún token. Coste del BFF: sesión en el servidor, CSRF en toda la API, todo el tráfico por el BFF y alojarlo](img/124-bff.svg)

### 8.2 Por qué es lo más estricto hoy

Con un BFF, **en el navegador no hay ningún *token* que robar**. Un XSS (*cross-site scripting*: código de un atacante ejecutándose en tu página) puede hacer mucho, pero lo que se lleve no sirve fuera de esa página abierta. RFC 10017 lo dice así: frente a un BFF, el único ataque que queda es **secuestrar la aplicación en el navegador de la persona** (*client hijacking*) mientras la página está abierta, que es un problema de toda aplicación web y que solo evita impedir que el código malicioso se ejecute. Por eso **lo recomienda con fuerza para aplicaciones de empresa, aplicaciones sensibles y aplicaciones que manejan datos personales** (§6.1.4.3).

### 8.3 Qué ataques para y cuáles no

| Ataque | La SPA de Gastos (35) | Con un BFF |
|---|---|---|
| Un XSS lee el *access token* y se lo lleva | **Puede** (está en la memoria de la página: basta con interceptar `fetch` o `XMLHttpRequest`); le vale los minutos que le queden | No hay *access token* en el navegador |
| Un XSS pide un *access token* nuevo y se lo lleva | **Puede**, mientras la página está abierta: llama a `/auth/refresh/` desde tu propia página, la *cookie* viaja sola | No hay ningún *endpoint* que dé *tokens* al navegador |
| Un XSS roba el *refresh token* (la credencial larga) | No: `HttpOnly` | No: está en el servidor |
| Un XSS **usa** la sesión mientras la página está abierta (*client hijacking*, *session riding*) | Puede | **Puede**: el navegador pone la *cookie* y el *script* la cabecera. El BFF reduce el daño a "mientras dura la visita"; no lo evita |
| CSRF (*cross-site request forgery*: otra web hace que tu navegador mande una petición con tus *cookies*) | La API no usa *cookies* (va con `Bearer`); solo las rutas de `/api/v1/auth/`, con `SameSite=Strict` | **Toda la API va con *cookie***: el BFF necesita defensa CSRF en cada petición (`SameSite=Strict` y una cabecera propia, §8.7) |
| Un *token* que acaba en una extensión del navegador, en las herramientas de desarrollo o en un *log* del cliente | Puede | No hay *tokens* que acaben ahí |

La defensa principal es la misma en los dos casos: **que no haya XSS**. Angular escapa por defecto (60), y la CSP (*Content Security Policy*) estricta de Gastos (83, 86) lo refuerza. El BFF es la capa para cuando, aun así, uno se cuela.

### 8.4 Lo que cuesta

- **Sesión en el servidor.** La API de Django es sin estado (un JWT se valida solo); el BFF guarda una sesión por persona en Redis o en la base de datos, con su caducidad, y tiene que escalar con ella.
- **CSRF en toda la API**, porque toda va con *cookie*: `SameSite=Strict`, una cabecera propia que un formulario de otra web no puede poner, y sin CORS (*Cross-Origin Resource Sharing*) abierto.
- **Todo el tráfico de la SPA pasa por el BFF**: un salto más de latencia, una pieza más que tiene que estar arriba (si cae, no funciona nada), y un WebSocket que también tendría que pasar por él.
- **Alojarlo**: el BFF tiene que estar en el **mismo sitio** que la SPA (el mismo dominio registrable, para que `SameSite=Strict` deje pasar la *cookie*) y en su propio *host* (la *cookie* `__Host-` es de ese *host*). En Gastos la SPA está en Vercel y la API detrás de Caddy (86): habría que servir las dos bajo el mismo sitio.
- **El *refresh* con cuidado**: si el *refresh* rota (lo recomendable), dos peticiones a la vez no pueden gastarlo las dos (§8.7, el cerrojo).

### 8.5 Cuándo lo elige una empresa

- **Datos sensibles**: banca, seguros, salud, datos personales; o cuando una auditoría de seguridad o un cliente lo exige. Es lo que dice RFC 10017.
- **Cuando la SPA ya tiene un servidor** (un *framework* con renderizado en el servidor, un *gateway* propio): añadir el BFF es poco más que configurar la sesión.
- **Cuando la SPA habla con muchas APIs**: el BFF centraliza los *tokens* de cada una (y su *token exchange*, como el del 123) y agrega respuestas (el BFF "de Sam Newman").
- **Con piezas hechas**: Duende BFF en .NET, `oauth2-proxy`, Spring Cloud Gateway con su *token relay*, o un *API gateway* con sesión.

Y cuándo no compensa: una SPA con datos de poco riesgo, un equipo pequeño y una API sin estado que se despliega sola. Ahí, el compromiso de Gastos (*access* corto en memoria, *refresh* `HttpOnly` y rotado, CSP estricta) es la elección razonable.

### 8.6 Gastos sigue como está

El *access token* de 10 minutos en memoria y el *refresh* en una *cookie* `HttpOnly`, `Secure`, `SameSite=Strict`, limitada a `/api/v1/auth/` y rotada en cada uso: es **válido y habitual**, y es lo que usa la mayoría de SPAs con su propia API. Gastos lo mantiene porque su API es sin estado, no necesita CSRF en cada *endpoint* y se despliega sin una pieza más delante. El ejercicio 1 enseña cómo se empezaría una migración sin un *big bang*: un BFF delante de **una** pantalla (la vista previa), con el resto de la SPA como está.

### 8.7 El ejemplo, paso a paso

Está en `docs/ejemplos/bff/` y no en Gastos: es material para entender el patrón, no se despliega y no comparte nada con el proyecto (su `pyproject.toml`, su `uv.lock` y su *job* `ejemplo-bff` en el CI, §6.6). Tiene dos piezas: `proveedor.py`, lo que el BFF tiene detrás (un *authorization server* y una API de juguete), y `bff.py`, el BFF.

```toml
# docs/ejemplos/bff/pyproject.toml
[project]
name = "ejemplo-bff"
version = "1.0"
description = "Módulo 124: un Backend for Frontend (BFF) pequeño y ejecutable. El navegador no tiene ningún token."
requires-python = ">=3.13"
dependencies = [
    "cryptography>=46",  # el certificado de la demostración (HTTPS en localhost: las cookies Secure)
    "fastapi>=0.159.1",
    "httpx>=0.28",
    "pyjwt>=2.15.1",
    "python-multipart>=0.0.20",  # el formulario de login del proveedor
    "uvicorn>=0.54.0",
]

[dependency-groups]
dev = ["pytest>=9.1", "pytest-asyncio>=1.4", "ruff>=0.17"]

[tool.uv]
package = false

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
asyncio_mode = "auto"
addopts = "-ra -p no:cacheprovider"

[tool.ruff]
line-length = 120
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]

[tool.ruff.lint.flake8-bugbear]
extend-immutable-calls = ["fastapi.Depends", "fastapi.Form", "fastapi.Header"] # los parámetros de FastAPI
```

**El proveedor.** Lo justo para que el ejemplo funcione sin Gastos: *authorization code* con PKCE (`S256`) para un cliente **confidencial**, *refresh tokens* que **rotan** (uno reutilizado revoca toda la familia, como recomienda RFC 9700), revocación (RFC 7009) y una API que solo entiende `Bearer` con un JWT de vida corta. Lo que no es: un *authorization server* de verdad (el usuario está en el código y los JWT van con HS256 y una clave compartida):

```python
# bff/proveedor.py — lo que el BFF tiene detrás: un authorization server y una API, en una sola aplicación (módulo 124)
#
# Lo justo para que el ejemplo se ejecute sin Gastos: authorization code con PKCE (S256) para un cliente
# CONFIDENCIAL (el BFF, con su secreto), refresh tokens que ROTAN (cada uno vale una vez; uno reutilizado revoca toda
# la familia, como recomienda el RFC 9700 §4.14), revocación (RFC 7009) y una API que exige un Bearer JWT de vida corta.
# En el ejercicio 1, el proveedor es el authorization server de Gastos (módulo 90) y la API, la de Django.
#
# Lo que NO es: un servidor de autorización de verdad. El usuario y su contraseña están en el código, los JWT van con
# HS256 y una clave compartida (en uno de verdad, RS256 y un JWKS), y todo vive en memoria.
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import jwt
from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

CLAVE = "solo-para-el-ejemplo-no-es-un-secreto-de-verdad"
AUDIENCIA = "https://api.ejemplo.test"
USUARIOS = {"ana": "contraseña-de-ana"}


@dataclass
class Cliente:
    secreto: str
    redirect_uris: frozenset[str]


@dataclass
class Estado:
    """Todo lo que el proveedor recuerda (en memoria)."""

    clientes: dict[str, Cliente]
    vida_access: int = 60  # s: corto, como debe ser; el BFF lo renueva sin que el navegador se entere
    codigos: dict[str, dict] = field(default_factory=dict)  # code → {cliente, usuario, redirect_uri, reto, scope}
    refrescos: dict[str, dict] = field(default_factory=dict)  # refresh → {cliente, usuario, scope, familia, usado}
    familias_revocadas: set[str] = field(default_factory=set)
    llamadas_a_la_api: list[dict] = field(default_factory=list)  # lo que llega a la API (para la demostración)


def crear_app(estado: Estado) -> FastAPI:
    app = FastAPI(title="Proveedor del ejemplo (authorization server + API)")

    # ── Authorization endpoint: la persona inicia sesión AQUÍ, no en el BFF ni en la SPA ──
    @app.get("/authorize", response_class=HTMLResponse)
    def autorizar(
        response_type: str, client_id: str, redirect_uri: str, state: str, code_challenge: str,
        code_challenge_method: str, scope: str = "api",
    ):  # fmt: skip
        _cliente_y_redirect(estado, client_id, redirect_uri)
        if response_type != "code" or code_challenge_method != "S256":
            raise HTTPException(400, "Solo authorization code con PKCE S256")
        ocultos = "".join(
            f'<input type="hidden" name="{k}" value="{v}">'
            for k, v in {"client_id": client_id, "redirect_uri": redirect_uri, "state": state,
                         "code_challenge": code_challenge, "scope": scope}.items()
        )  # fmt: skip
        return f"""<form method="post" action="/authorize">{ocultos}
            <input name="usuario" placeholder="usuario"><input name="contrasena" type="password">
            <button>Entrar</button></form>"""

    @app.post("/authorize")
    def autorizar_post(
        client_id: str = Form(), redirect_uri: str = Form(), state: str = Form(), code_challenge: str = Form(),
        scope: str = Form(), usuario: str = Form(), contrasena: str = Form(),
    ):  # fmt: skip
        _cliente_y_redirect(estado, client_id, redirect_uri)
        if USUARIOS.get(usuario) != contrasena:
            raise HTTPException(401, "Usuario o contraseña incorrectos")
        code = secrets.token_urlsafe(24)
        estado.codigos[code] = {"cliente": client_id, "usuario": usuario, "redirect_uri": redirect_uri,
                                "reto": code_challenge, "scope": scope, "caduca": time.time() + 60}  # fmt: skip
        return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=303)

    # ── Token endpoint: solo lo llama el BFF, de servidor a servidor, con su secreto ──
    @app.post("/token")
    def token(grant_type: str = Form(), cliente: str = Depends(_cliente_autenticado(estado)),
              code: str | None = Form(None), redirect_uri: str | None = Form(None),
              code_verifier: str | None = Form(None), refresh_token: str | None = Form(None)):  # fmt: skip
        if grant_type == "authorization_code":
            datos = estado.codigos.pop(code or "", None)  # un code vale UNA vez
            if datos is None or datos["cliente"] != cliente or datos["caduca"] < time.time():
                return _error("invalid_grant")
            if datos["redirect_uri"] != redirect_uri or _s256(code_verifier or "") != datos["reto"]:
                return _error("invalid_grant")  # sin el verifier, un code robado no sirve
            return _emitir(estado, cliente, datos["usuario"], datos["scope"], familia=secrets.token_hex(8))
        if grant_type == "refresh_token":
            datos = estado.refrescos.get(refresh_token or "")
            if datos is None or datos["cliente"] != cliente or datos["familia"] in estado.familias_revocadas:
                return _error("invalid_grant")
            if datos["usado"]:  # reutilizado: alguien tiene una copia. Se revoca la familia entera
                estado.familias_revocadas.add(datos["familia"])
                return _error("invalid_grant")
            datos["usado"] = True
            return _emitir(estado, cliente, datos["usuario"], datos["scope"], familia=datos["familia"])
        return _error("unsupported_grant_type")

    @app.post("/revoke")
    def revocar(token: str = Form(), cliente: str = Depends(_cliente_autenticado(estado))):
        if (datos := estado.refrescos.get(token)) is not None and datos["cliente"] == cliente:
            estado.familias_revocadas.add(datos["familia"])
        return JSONResponse({})  # RFC 7009: 200 aunque no exista

    # ── La API: un resource server corriente, que solo entiende Bearer ──
    def persona(authorization: str = Header("")) -> dict:
        esquema, _, token = authorization.partition(" ")
        if esquema.lower() != "bearer":
            raise HTTPException(401, "Falta el token", headers={"WWW-Authenticate": "Bearer"})
        try:
            claims = jwt.decode(token, CLAVE, algorithms=["HS256"], audience=AUDIENCIA)
        except jwt.InvalidTokenError as e:
            raise HTTPException(
                401, "Token no válido", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}
            ) from e
        return claims

    @app.get("/api/yo")
    def yo(request: Request, claims: dict = Depends(persona)):
        estado.llamadas_a_la_api.append({"ruta": "/api/yo", "cabeceras": dict(request.headers)})
        return {"usuario": claims["sub"], "scope": claims["scope"]}

    @app.post("/api/notas")
    async def nota(request: Request, claims: dict = Depends(persona)):
        estado.llamadas_a_la_api.append({"ruta": "/api/notas", "cabeceras": dict(request.headers)})
        return {"de": claims["sub"], "nota": (await request.json())["texto"]}

    return app


def _cliente_y_redirect(estado: Estado, client_id: str, redirect_uri: str) -> None:
    cliente = estado.clientes.get(client_id)
    if cliente is None or redirect_uri not in cliente.redirect_uris:  # comparación exacta (RFC 9700 §4.1.3)
        raise HTTPException(400, "Cliente o redirect_uri desconocidos")


def _cliente_autenticado(estado: Estado):
    """client_secret_basic: el BFF es un cliente confidencial (una SPA no podría guardar el secreto)."""

    def dependencia(authorization: str = Header("")) -> str:
        esquema, _, valor = authorization.partition(" ")
        try:
            client_id, _, secreto = base64.b64decode(valor).decode().partition(":")
        except ValueError:
            client_id = secreto = ""
        cliente = estado.clientes.get(client_id)
        if esquema.lower() != "basic" or cliente is None or not secrets.compare_digest(cliente.secreto, secreto):
            raise HTTPException(401, "invalid_client", headers={"WWW-Authenticate": "Basic"})
        return client_id

    return dependencia


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _emitir(estado: Estado, cliente: str, usuario: str, scope: str, *, familia: str) -> JSONResponse:
    ahora = int(time.time())
    access = jwt.encode(
        {"sub": usuario, "aud": AUDIENCIA, "scope": scope, "client_id": cliente, "iat": ahora,
         "exp": ahora + estado.vida_access, "jti": secrets.token_hex(8)},
        CLAVE, algorithm="HS256",
    )  # fmt: skip
    refresh = secrets.token_urlsafe(32)
    estado.refrescos[refresh] = {"cliente": cliente, "usuario": usuario, "scope": scope, "familia": familia,
                                 "usado": False}  # fmt: skip
    cuerpo = {"access_token": access, "token_type": "Bearer", "expires_in": estado.vida_access,
              "refresh_token": refresh, "scope": scope}  # fmt: skip
    return JSONResponse(cuerpo, headers={"Cache-Control": "no-store"})


def _error(codigo: str) -> JSONResponse:
    return JSONResponse({"error": codigo}, status_code=400, headers={"Cache-Control": "no-store"})
```

**El BFF:**

```python
# bff/bff.py — el Backend for Frontend (módulo 124): el navegador no tiene ningún token
#
# Lo que recomienda el RFC 10017 (BCP 212, OAuth 2.0 for Browser-Based Applications, §6.1) como lo más seguro cuando
# los datos lo merecen: la SPA habla SOLO con su BFF, en su mismo sitio, y el BFF es un cliente OAuth CONFIDENCIAL que
# guarda el access token y el refresh token en el servidor. Lo que el navegador tiene es una cookie de sesión:
#
#   __Host-sesion=<64 caracteres al azar>; HttpOnly; Secure; SameSite=Strict; Path=/
#
#   HttpOnly           JavaScript no la lee (document.cookie no la ve): un XSS no se la lleva.
#   Secure + __Host-   solo por HTTPS, sin Domain (no la pone ni la lee un subdominio) y con Path=/.
#   SameSite=Strict    el navegador no la manda en ninguna petición que empiece en otro sitio: ni un formulario ni un
#                      enlace de otra web pueden usar la sesión (la primera capa contra CSRF).
#
# Y en cada /bff/api/…, una cabecera propia (X-BFF: 1). Un formulario o un <img> de otra web no pueden ponerla, y un
# fetch de otro origen con ella necesita un preflight de CORS que el BFF no contesta: la segunda capa contra CSRF,
# por si un navegador viejo no sabe de SameSite o la petición viene de un subdominio (mismo sitio, otro origen).
#
# Lo que NO arregla: un XSS en la página ya no se lleva el token, pero SÍ puede llamar a /bff/api/… mientras la página
# está abierta (el navegador pone la cookie y el script, la cabecera). El BFF reduce el daño a «mientras dura la
# visita», no lo evita: lo que evita el XSS es la CSP y el escapado de siempre.
#
# El coste: una sesión en el servidor (aquí en memoria; en producción, Redis o la base de datos), CSRF en toda la API y
# todo el tráfico de la SPA pasando por el BFF (otro salto, y el BFF tiene que escalar con ella).
import asyncio
import base64
import hashlib
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

logger = logging.getLogger("bff")
COOKIE = "__Host-sesion"
COOKIE_LOGIN = "__Host-login"  # el state y el verifier de PKCE mientras dura el login
CABECERA_CSRF = "x-bff"
MARGEN = 10  # s: el access token se renueva si le queda menos que esto (y no a mitad de una petición a la API)
# Las cabeceras que no se reenvían a la API: las de la conexión (hop-by-hop) y las que son del navegador con el BFF
NO_REENVIAR = {"host", "cookie", "authorization", "connection", "content-length", "transfer-encoding", CABECERA_CSRF,
               "origin", "referer", "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest"}  # fmt: skip
NO_DEVOLVER = {"set-cookie", "content-length", "transfer-encoding", "connection", "content-encoding"}


@dataclass(frozen=True)
class Ajustes:
    proveedor: str  # el authorization server, por el canal de servidor a servidor
    proveedor_publico: str  # el mismo, como lo ve el navegador (adonde se le redirige para iniciar sesión)
    api: str  # la API a la que se reenvía /bff/api/…
    client_id: str
    secreto: str
    redirect_uri: str
    scope: str = "api"
    rutas: str = r"^/api/.*$"  # qué rutas de la API se pueden pedir por el BFF (ejercicio 1: solo una pantalla)
    vida_sesion: int = 8 * 3600  # s: sin actividad, la sesión se olvida aunque el refresh siguiera valiendo
    ruta_api: str = "/api"  # el prefijo de la API detrás de /bff (lo que sustituye a /bff/api)


@dataclass
class Sesion:
    usuario: str
    access: str
    refresh: str
    caduca: float  # cuándo deja de valer el access
    ultima: float = field(default_factory=time.time)
    cerrojo: asyncio.Lock = field(default_factory=asyncio.Lock)  # un solo refresh a la vez por sesión


def _huella(valor: str) -> str:
    """Las sesiones se guardan por la huella de su cookie: quien lea el almacén no tiene cookies que valgan."""
    return hashlib.sha256(valor.encode()).hexdigest()


def crear_app(a: Ajustes, *, transporte: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    app = FastAPI(title="BFF del ejemplo", docs_url=None, openapi_url=None, redoc_url=None)
    sesiones: dict[str, Sesion] = {}
    logins: dict[str, dict] = {}
    app.state.sesiones = sesiones  # para los tests y la demostración: ver que los tokens están AQUÍ
    rutas = re.compile(a.rutas)

    def http() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transporte, timeout=10)

    def cookie(respuesta: Response, nombre: str, valor: str, *, max_age: int, same_site: str = "strict") -> None:
        respuesta.set_cookie(nombre, valor, max_age=max_age, httponly=True, secure=True, samesite=same_site, path="/")

    # ── Login: authorization code con PKCE, como un cliente confidencial ──
    @app.get("/bff/login")
    def login():
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        clave = secrets.token_urlsafe(24)
        logins[_huella(clave)] = {"state": state, "verifier": verifier, "caduca": time.time() + 600}
        reto = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        consulta = {
            "response_type": "code", "client_id": a.client_id, "redirect_uri": a.redirect_uri, "state": state,
            "code_challenge": reto, "code_challenge_method": "S256", "scope": a.scope,
        }  # fmt: skip
        respuesta = RedirectResponse(f"{a.proveedor_publico}/authorize?{urlencode(consulta)}", status_code=303)
        # Lax y no Strict: tiene que volver en la redirección desde el proveedor (una navegación que viene de otro
        # sitio). Solo sirve para este login, dura 10 minutos y no da acceso a nada
        cookie(respuesta, COOKIE_LOGIN, clave, max_age=600, same_site="lax")
        return respuesta

    @app.get("/bff/callback")
    async def callback(request: Request, code: str, state: str):
        datos = logins.pop(_huella(request.cookies.get(COOKIE_LOGIN, "")), None)
        if datos is None or datos["caduca"] < time.time() or not secrets.compare_digest(datos["state"], state):
            raise HTTPException(400, "Login caducado o de otro navegador")  # el state: CSRF del propio login
        async with http() as c:
            r = await c.post(f"{a.proveedor}/token", auth=(a.client_id, a.secreto),
                             data={"grant_type": "authorization_code", "code": code, "redirect_uri": a.redirect_uri,
                                   "code_verifier": datos["verifier"]})  # fmt: skip
        if r.status_code != 200:
            raise HTTPException(401, "El proveedor no da los tokens")
        valor = secrets.token_urlsafe(48)
        sesiones[_huella(valor)] = _sesion(r.json(), usuario=_usuario(r.json()))
        # La cookie Strict no viaja en una navegación que empieza en otro sitio (la del proveedor), ni en la redirección
        # que la sigue: por eso esta página y no un 303 a /. Con ella, la navegación a / empieza en este sitio
        respuesta = HTMLResponse('<!doctype html><meta http-equiv="refresh" content="0;url=/"><a href="/">Entrar</a>')
        cookie(respuesta, COOKIE, valor, max_age=a.vida_sesion)
        respuesta.delete_cookie(COOKIE_LOGIN, path="/", secure=True, httponly=True, samesite="lax")
        return respuesta

    # ── La sesión: qué ve el navegador (sin tokens) ──
    @app.get("/bff/sesion")
    def sesion(request: Request):
        s = _de(request)
        return {"usuario": s.usuario}  # ni el token ni cuándo caduca: el navegador no los necesita

    @app.post("/bff/logout")
    async def logout(request: Request):
        _exigir_cabecera(request)
        s = sesiones.pop(_huella(request.cookies.get(COOKIE, "")), None)
        if s is not None:
            async with http() as c:  # que el refresh deje de valer también en el proveedor
                await c.post(f"{a.proveedor}/revoke", auth=(a.client_id, a.secreto), data={"token": s.refresh})
        respuesta = JSONResponse({})
        respuesta.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return respuesta

    # ── El proxy: /bff/api/<ruta> → <api>/api/<ruta>, con el token que el navegador no tiene ──
    @app.api_route("/bff/api/{ruta:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def reenviar(request: Request, ruta: str):
        _exigir_cabecera(request)
        destino = f"{a.ruta_api}/{ruta}"
        if not rutas.fullmatch(destino):
            raise HTTPException(404, "No encontrado")  # lo que el BFF no publica no existe
        s = _de(request)
        access = await _vigente(s)
        cabeceras = {k: v for k, v in request.headers.items() if k.lower() not in NO_REENVIAR}
        async with http() as c:
            r = await c.request(
                request.method, f"{a.api}{destino}", params=request.query_params, content=await request.body(),
                headers=cabeceras | {"authorization": f"Bearer {access}"},
            )  # fmt: skip
        if r.status_code == 401:  # revocado en el proveedor: la sesión ya no sirve
            sesiones.pop(_huella(request.cookies.get(COOKIE, "")), None)
        return Response(r.content, status_code=r.status_code,
                        headers={k: v for k, v in r.headers.items() if k.lower() not in NO_DEVOLVER})  # fmt: skip

    # ── Una página de la «SPA», para verlo en un navegador ──
    @app.get("/", response_class=HTMLResponse)
    def pagina():
        return """<!doctype html><title>BFF</title><p>document.cookie: <code id="c"></code></p>
<button onclick="yo()">GET /bff/api/yo</button> <a href="/bff/login">Iniciar sesión</a><pre id="r"></pre>
<script>
document.getElementById('c').textContent = JSON.stringify(document.cookie); // "" : HttpOnly
async function yo() {
  const r = await fetch('/bff/api/yo', {headers: {'X-BFF': '1'}});  // la cookie la pone el navegador
  document.getElementById('r').textContent = r.status + ' ' + await r.text();
}
</script>"""

    def _de(request: Request) -> Sesion:
        s = sesiones.get(_huella(request.cookies.get(COOKIE, "")))
        if s is None or time.time() - s.ultima > a.vida_sesion:
            raise HTTPException(401, "Sin sesión")
        s.ultima = time.time()
        return s

    async def _vigente(s: Sesion) -> str:
        """El access token de la sesión, renovado en el servidor si está a punto de caducar. Con el cerrojo, dos
        peticiones a la vez no gastan el mismo refresh (rota: el segundo uso revocaría toda la familia)."""
        async with s.cerrojo:
            if s.caduca - time.time() > MARGEN:
                return s.access
            async with http() as c:
                r = await c.post(f"{a.proveedor}/token", auth=(a.client_id, a.secreto),
                                 data={"grant_type": "refresh_token", "refresh_token": s.refresh})  # fmt: skip
            if r.status_code != 200:
                raise HTTPException(401, "La sesión ha caducado")
            nuevo = _sesion(r.json(), usuario=s.usuario)
            s.access, s.refresh, s.caduca = nuevo.access, nuevo.refresh, nuevo.caduca
            logger.info("Access token de %s renovado en el servidor (refresh rotado)", s.usuario)
            return s.access

    return app


def _exigir_cabecera(request: Request) -> None:
    if request.headers.get(CABECERA_CSRF) != "1":
        raise HTTPException(403, "Falta la cabecera X-BFF")


def _sesion(tokens: dict, *, usuario: str) -> Sesion:
    return Sesion(usuario, tokens["access_token"], tokens["refresh_token"], time.time() + int(tokens["expires_in"]))


def _usuario(tokens: dict) -> str:
    """Quién es, para mostrarlo: el `sub` del access token si es un JWT (o del ID token, si lo hay). El BFF los recibió
    del proveedor por su canal TLS, sin pasar por el navegador: para un nombre en pantalla no hace falta validarlos (la
    API sí valida el access token en cada petición). Un token opaco (los `gst_at_` de Gastos) sin ID token: «-»."""
    for nombre in ("access_token", "id_token"):
        try:
            return str(jwt.decode(tokens.get(nombre, ""), options={"verify_signature": False})["sub"])
        except (jwt.InvalidTokenError, KeyError):
            continue
    return "-"
```

Lo que hay que saber leer, por partes:

- **La *cookie* de sesión**: `__Host-sesion`, `HttpOnly` (JavaScript no la lee), `Secure` (solo por HTTPS) y, con el prefijo `__Host-`, sin `Domain` y con `Path=/`: no la pone ni la lee un subdominio. `SameSite=Strict`: el navegador no la manda en ninguna petición que empiece en otro sitio. Son los MUST y SHOULD de RFC 10017 §6.1.3.2, que sugiere además un prefijo que diga que la puso el servidor por HTTP, como `__Host-Http-`; el ejemplo usa `__Host-`, que ya impide compartirla con subdominios.
- **Las sesiones se guardan por la huella de la *cookie*** (`_huella`, SHA-256): quien lea el almacén de sesiones no tiene *cookies* que valgan.
- 🔎 **El login necesita otra *cookie*, `Lax`.** Mientras dura el login, el BFF guarda el `state` y el *verifier* de PKCE. La vuelta desde el proveedor es una navegación que **empieza en otro sitio**, y ahí una *cookie* `Strict` no viaja: la de login es `Lax`, dura 10 minutos y no da acceso a nada.
- 🔎 **Y por eso el *callback* contesta una página, no un 303.** La *cookie* `Strict` recién puesta tampoco viajaría en la redirección que sigue a esa navegación de otro sitio. Con una página que navega a `/`, la siguiente navegación empieza en el sitio del BFF.
- **El `state`, comparado con `compare_digest`**: es la defensa CSRF del propio login (que nadie te meta en su sesión).
- **CSRF en el *proxy*, en dos capas**: `SameSite=Strict` y la cabecera `X-BFF: 1`. Un formulario o un `<img>` de otra web no pueden poner una cabecera, y un `fetch` de otro origen con ella necesita un *preflight* de CORS que el BFF no contesta. La segunda capa cubre lo que `SameSite` no: un navegador viejo, o un subdominio vulnerable (mismo sitio, otro origen), que es el caso que RFC 10017 señala.
- **Lo que se reenvía y lo que no** (`NO_REENVIAR`): ni la *cookie* ni la cabecera `X-BFF` llegan a la API (la *cookie* es del BFF), ni un `Authorization` que mandara el navegador.
- **Lo que el BFF no publica no existe** (`rutas`): 404 para cualquier ruta fuera de la lista. En el ejercicio 1, la lista es **una** ruta.
- 🔎 **El cerrojo del *refresh***: con el *refresh* rotando, dos peticiones a la vez con el *access* caducado usarían el mismo *refresh*; la segunda sería un "reutilizado" y el proveedor revocaría la familia entera (la sesión de la persona, cerrada por una carrera). Un `asyncio.Lock` por sesión: la primera renueva y la segunda usa el nuevo.
- **El *logout* revoca en el proveedor**: borrar la *cookie* no basta si el *refresh* sigue valiendo.

**La demostración** arranca el proveedor y el BFF con uvicorn (el BFF con HTTPS de verdad, con un certificado de usar y tirar: sin HTTPS, el navegador no guarda una *cookie* `Secure`) y hace de navegador con httpx, con su tarro de *cookies*, y con `curl`:

```python
# bff/demostrar.py — `uv run python -m bff.demostrar`: el BFF de verdad, en dos procesos de uvicorn, y lo que ve cada
# uno (módulo 124)
#
# Arranca el proveedor (http://127.0.0.1:9101: authorization server y API) y el BFF (https://localhost:9100, con un
# certificado de usar y tirar: sin HTTPS, el navegador no guarda una cookie Secure). Después hace de navegador con httpx
# (su tarro de cookies, como el de un navegador) y con curl, y enseña:
#   1. la cookie que recibe el navegador y lo que JavaScript puede leer de ella (nada: HttpOnly);
#   2. que en nada de lo que el navegador ha recibido hay un token (están en el BFF);
#   3. la protección CSRF: sin X-BFF, 403; desde otra máquina, sin la cookie, 401;
#   4. el XSS: un script inyectado en la página PUEDE llamar a la API mientras la página está abierta (el navegador pone
#      la cookie), pero no se lleva nada que sirva después; tras cerrar la sesión, ni eso;
#   5. el refresh, en el servidor: el access token dura 12 s y el BFF lo renueva sin que el navegador se entere.
import datetime as dt
import ipaddress
import json
import logging
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from bff import bff, proveedor

BFF, PROVEEDOR = "https://localhost:9100", "http://127.0.0.1:9101"


def certificado(directorio: Path) -> tuple[Path, Path]:
    """Un certificado autofirmado para localhost, solo para esta demostración."""
    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    ahora = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(clave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora).not_valid_after(ahora + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                    x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .sign(clave, hashes.SHA256())
    )  # fmt: skip
    crt, key = directorio / "bff.crt", directorio / "bff.key"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))  # fmt: skip
    return crt, key


def arrancar(app, **opciones) -> uvicorn.Server:
    servidor = uvicorn.Server(uvicorn.Config(app, log_level="warning", **opciones))
    threading.Thread(target=servidor.run, daemon=True).start()
    while not servidor.started:
        time.sleep(0.05)
    return servidor


def titulo(texto: str) -> None:
    print(f"\n── {texto} ──")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="   [servidor del BFF] %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    tmp = Path(tempfile.mkdtemp(prefix="bff-"))
    crt, key = certificado(tmp)
    estado = proveedor.Estado(
        clientes={"bff": proveedor.Cliente("secreto-del-bff", frozenset({f"{BFF}/bff/callback"}))}, vida_access=12
    )
    ajustes = bff.Ajustes(proveedor=PROVEEDOR, proveedor_publico=PROVEEDOR, api=PROVEEDOR, client_id="bff",
                          secreto="secreto-del-bff", redirect_uri=f"{BFF}/bff/callback")  # fmt: skip
    app_bff = bff.crear_app(ajustes)
    servidores = [
        arrancar(proveedor.crear_app(estado), host="127.0.0.1", port=9101),
        arrancar(app_bff, host="127.0.0.1", port=9100, ssl_certfile=str(crt), ssl_keyfile=str(key)),
    ]
    vistas: list[httpx.Response] = []
    navegador = httpx.Client(verify=str(crt), event_hooks={"response": [lambda r: r.read() and None]})
    try:
        titulo("1. Iniciar sesión (el navegador: /bff/login → el proveedor → /bff/callback)")
        r = navegador.get(f"{BFF}/bff/login")
        vistas.append(r)
        consulta = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
        formulario = {k: consulta[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "scope")}
        r = navegador.post(
            f"{PROVEEDOR}/authorize", data=formulario | {"usuario": "ana", "contrasena": "contraseña-de-ana"}
        )
        vistas.append(r)
        r = navegador.get(r.headers["location"])
        vistas.append(r)
        sesion = navegador.cookies["__Host-sesion"]
        print("Set-Cookie:", r.headers["set-cookie"].replace(sesion, "<64 caracteres al azar>"))
        visibles = {c.name: c.value for c in navegador.cookies.jar if not c.has_nonstandard_attr("HttpOnly")}
        print(
            "document.cookie (lo que lee JavaScript):", json.dumps("; ".join(f"{k}={v}" for k, v in visibles.items()))
        )

        titulo("2. ¿Hay algún token en lo que ha recibido el navegador?")
        [s] = app_bff.state.sesiones.values()
        visto = " ".join(x.text + str(x.headers) for x in vistas) + str(dict(navegador.cookies))
        print(f"el access token ({len(s.access)} caracteres, guardado en el BFF), en el navegador: {s.access in visto}")
        print(
            f"el refresh token ({len(s.refresh)} caracteres, guardado en el BFF), en el navegador: {s.refresh in visto}"
        )
        print("cookies del navegador:", sorted(navegador.cookies.keys()), "(un id al azar: no es un token de nada)")

        titulo("3. La API por el BFF, y CSRF")
        r = navegador.get(f"{BFF}/bff/api/yo", headers={"X-BFF": "1"})
        print("GET /bff/api/yo con X-BFF:", r.status_code, r.json())
        print("lo que recibió la API:", {k: v[:24] + "…" for k, v in estado.llamadas_a_la_api[-1]["cabeceras"].items()
                                          if k in ("authorization", "cookie")})  # fmt: skip
        curl = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--cacert", str(crt)]
        peticion = ["-X", "POST", "-H", "Content-Type: application/json", "-d", '{"texto":"transferir"}']
        sin_cabecera = subprocess.run(
            [*curl, *peticion, "-b", f"__Host-sesion={sesion}", f"{BFF}/bff/api/notas"], capture_output=True, text=True
        ).stdout
        print(
            "curl POST /bff/api/notas con la cookie y SIN X-BFF (lo que puede un formulario de otra web):", sin_cabecera
        )
        otra = subprocess.run([*curl, "-H", "X-BFF: 1", f"{BFF}/bff/api/yo"], capture_output=True, text=True).stdout
        print("curl GET /bff/api/yo con X-BFF y SIN la cookie (el atacante desde su máquina):", otra)

        titulo("4. Un XSS en la página")
        r = navegador.post(
            f"{BFF}/bff/api/notas", json={"texto": "lo escribió un script inyectado"}, headers={"X-BFF": "1"}
        )
        print("fetch('/bff/api/notas', {headers: {'X-BFF': '1'}}) desde el script inyectado:", r.status_code, r.json())
        visibles = "; ".join(c.name for c in navegador.cookies.jar if not c.has_nonstandard_attr("HttpOnly"))
        print(
            "lo que el script puede mandarse a su servidor: document.cookie =", json.dumps(visibles), "y las respuestas"
        )
        print("→ puede USAR la sesión mientras la página está abierta; no se LLEVA ningún token que valga después")

        titulo("5. El refresh, en el servidor (el access token dura 12 s)")
        antes = s.access
        time.sleep(3)  # quedan menos de 10 s: el BFF lo renueva antes de llamar
        r = navegador.get(f"{BFF}/bff/api/yo", headers={"X-BFF": "1"})
        print("GET /bff/api/yo:", r.status_code, "· access token nuevo en el BFF:", s.access != antes,
              "· cookies del navegador sin cambios:", sorted(navegador.cookies.keys()))  # fmt: skip

        titulo("6. Cerrar la sesión")
        cerrar = navegador.post(f"{BFF}/bff/logout", headers={"X-BFF": "1"}).status_code
        revocado = estado.refrescos[s.refresh]["familia"] in estado.familias_revocadas
        print("POST /bff/logout:", cerrar, "· refresh revocado en el proveedor:", revocado)
        tras = subprocess.run([*curl, "-H", "X-BFF: 1", "-b", f"__Host-sesion={sesion}", f"{BFF}/bff/api/yo"],
                              capture_output=True, text=True).stdout  # fmt: skip
        print("la cookie de antes (copiada a mano: JavaScript no puede), después del logout:", tras)
    finally:
        navegador.close()
        for servidor in servidores:
            servidor.should_exit = True


if __name__ == "__main__":
    main()
```

```bash
cd docs/ejemplos/bff
uv run python -m bff.demostrar
```

```text

── 1. Iniciar sesión (el navegador: /bff/login → el proveedor → /bff/callback) ──
Set-Cookie: __Host-sesion=<64 caracteres al azar>; HttpOnly; Max-Age=28800; Path=/; SameSite=strict; Secure, __Host-login=""; expires=Thu, 26 Nov 2026 16:52:09 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=lax; Secure
document.cookie (lo que lee JavaScript): ""

── 2. ¿Hay algún token en lo que ha recibido el navegador? ──
el access token (264 caracteres, guardado en el BFF), en el navegador: False
el refresh token (43 caracteres, guardado en el BFF), en el navegador: False
cookies del navegador: ['__Host-sesion'] (un id al azar: no es un token de nada)

── 3. La API por el BFF, y CSRF ──
GET /bff/api/yo con X-BFF: 200 {'usuario': 'ana', 'scope': 'api'}
lo que recibió la API: {'authorization': 'Bearer eyJhbGciOiJIUzI1N…'}
curl POST /bff/api/notas con la cookie y SIN X-BFF (lo que puede un formulario de otra web): 403
curl GET /bff/api/yo con X-BFF y SIN la cookie (el atacante desde su máquina): 401

── 4. Un XSS en la página ──
fetch('/bff/api/notas', {headers: {'X-BFF': '1'}}) desde el script inyectado: 200 {'de': 'ana', 'nota': 'lo escribió un script inyectado'}
lo que el script puede mandarse a su servidor: document.cookie = "" y las respuestas
→ puede USAR la sesión mientras la página está abierta; no se LLEVA ningún token que valga después

── 5. El refresh, en el servidor (el access token dura 12 s) ──
   [servidor del BFF] Access token de ana renovado en el servidor (refresh rotado)
GET /bff/api/yo: 200 · access token nuevo en el BFF: True · cookies del navegador sin cambios: ['__Host-sesion']

── 6. Cerrar la sesión ──
POST /bff/logout: 200 · refresh revocado en el proveedor: True
la cookie de antes (copiada a mano: JavaScript no puede), después del logout: 401
```

Lo que tienes que ver:

- **`document.cookie` es `""`**: lo único que tiene el navegador es `__Host-sesion`, y JavaScript no la ve.
- **Ni el *access token* ni el *refresh* aparecen en nada de lo que recibió el navegador** (cuerpos, cabeceras, *cookies*): están en el BFF. La API sí recibe el `Bearer`, y no recibe la *cookie*.
- **CSRF**: con la *cookie* y sin `X-BFF` (lo que podría un formulario de otra web), 403. Con `X-BFF` y sin la *cookie* (el atacante desde su máquina), 401.
- **El XSS puede usar la sesión** (la nota se guarda: 200) mientras la página está abierta, y lo que puede mandarse a su servidor es `document.cookie = ""` y las respuestas. **No se lleva nada que valga después.**
- **El *refresh*, en el servidor**: el *access* dura 12 s, el BFF lo renueva antes de llamar, y las *cookies* del navegador no cambian.
- **Tras el *logout***, la *cookie* de antes, copiada a mano (algo que JavaScript no puede hacer), da 401: la sesión ya no existe y el *refresh* está revocado en el proveedor.

Los tests, en memoria (el navegador es un `httpx.AsyncClient` contra el BFF por ASGI, y el BFF habla con el proveedor por otro transporte ASGI, sin red):

```python
# docs/ejemplos/bff/tests/test_bff.py
"""El BFF del ejemplo (módulo 124), en memoria: el navegador es un httpx.AsyncClient contra el BFF (con su tarro de
cookies, como un navegador) y el BFF habla con el proveedor por otro transporte ASGI, sin red."""

import asyncio
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from bff import bff, proveedor

BFF = "https://bff.test"
PROVEEDOR = "https://proveedor.test"


def montar(**cambios):
    estado = proveedor.Estado(
        clientes={"bff": proveedor.Cliente("secreto-del-bff", frozenset({f"{BFF}/bff/callback"}))}, vida_access=60
    )
    app_proveedor = proveedor.crear_app(estado)
    ajustes = bff.Ajustes(
        **({"proveedor": PROVEEDOR, "proveedor_publico": PROVEEDOR, "api": PROVEEDOR, "client_id": "bff",
            "secreto": "secreto-del-bff", "redirect_uri": f"{BFF}/bff/callback"} | cambios)
    )  # fmt: skip
    app_bff = bff.crear_app(ajustes, transporte=httpx.ASGITransport(app=app_proveedor))
    navegador = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_bff), base_url=BFF)
    al_proveedor = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_proveedor), base_url=PROVEEDOR)
    return estado, app_bff, navegador, al_proveedor


async def iniciar_sesion(navegador, al_proveedor, *, contrasena="contraseña-de-ana") -> list[httpx.Response]:
    """Lo que hace el navegador: /bff/login → el proveedor (formulario) → /bff/callback. Devuelve las respuestas que
    ve el navegador."""
    vistas = [await navegador.get("/bff/login")]
    autorizar = urlparse(vistas[0].headers["location"])
    consulta = {k: v[0] for k, v in parse_qs(autorizar.query).items()}
    vistas.append(await al_proveedor.get("/authorize", params=consulta))
    formulario = {k: consulta[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "scope")}
    vistas.append(await al_proveedor.post("/authorize", data=formulario | {"usuario": "ana", "contrasena": contrasena}))
    vuelta = urlparse(vistas[-1].headers["location"])
    vistas.append(await navegador.get(vuelta.path, params={k: v[0] for k, v in parse_qs(vuelta.query).items()}))
    return vistas


@pytest.fixture
async def mundo():
    estado, app_bff, navegador, al_proveedor = montar()
    vistas = await iniciar_sesion(navegador, al_proveedor)
    yield estado, app_bff, navegador, vistas
    await navegador.aclose()
    await al_proveedor.aclose()


def la_sesion(app_bff) -> bff.Sesion:
    [s] = app_bff.state.sesiones.values()
    return s


async def test_la_cookie_de_sesion_y_ningun_token_en_el_navegador(mundo):
    _estado, app_bff, navegador, vistas = mundo
    s = la_sesion(app_bff)
    set_cookie = vistas[-1].headers["set-cookie"]
    assert set_cookie.startswith("__Host-sesion=")
    for atributo in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert atributo.lower() in set_cookie.lower()
    assert "domain=" not in set_cookie.lower()  # __Host-: ni la pone ni la lee un subdominio
    # Nada de lo que ha visto el navegador lleva el access ni el refresh: ni cuerpos, ni cabeceras, ni cookies
    visto = " ".join(r.text + str(r.headers) for r in vistas) + str(dict(navegador.cookies))
    assert s.access not in visto and s.refresh not in visto
    assert set(navegador.cookies.keys()) == {"__Host-sesion"}  # la del login ya se borró
    assert (await navegador.get("/bff/sesion")).json() == {"usuario": "ana"}


async def test_la_api_recibe_el_token_y_no_la_cookie(mundo):
    estado, app_bff, navegador, _ = mundo
    r = await navegador.get("/bff/api/yo", headers={"X-BFF": "1"})
    assert r.status_code == 200 and r.json() == {"usuario": "ana", "scope": "api"}
    [llamada] = estado.llamadas_a_la_api
    assert llamada["cabeceras"]["authorization"] == f"Bearer {la_sesion(app_bff).access}"
    assert "cookie" not in llamada["cabeceras"] and "x-bff" not in llamada["cabeceras"]
    r = await navegador.post("/bff/api/notas", json={"texto": "hola"}, headers={"X-BFF": "1"})
    assert r.json() == {"de": "ana", "nota": "hola"}


async def test_csrf_sin_la_cabecera_propia_no(mundo):
    _estado, _app, navegador, _ = mundo
    assert (await navegador.post("/bff/api/notas", json={"texto": "x"})).status_code == 403
    assert (await navegador.get("/bff/api/yo")).status_code == 403
    assert (await navegador.post("/bff/logout")).status_code == 403  # tampoco cerrar la sesión de otro


async def test_sin_la_cookie_no_hay_nada_aunque_tengas_la_cabecera(mundo):
    """El atacante desde su máquina: puede poner X-BFF, pero no tiene la cookie (HttpOnly: un XSS no la lee)."""
    _estado, _app, _navegador, _ = mundo
    async with httpx.AsyncClient(transport=_navegador._transport, base_url=BFF) as otro:
        assert (await otro.get("/bff/api/yo", headers={"X-BFF": "1"})).status_code == 401


async def test_el_refresh_es_del_servidor_y_rota(mundo, caplog):
    caplog.set_level("INFO", logger="bff")
    _estado, app_bff, navegador, _ = mundo
    s = la_sesion(app_bff)
    antes = (s.access, s.refresh)
    s.caduca = time.time()  # el access ha caducado
    r = await navegador.get("/bff/api/yo", headers={"X-BFF": "1"})
    assert r.status_code == 200
    assert s.access != antes[0] and s.refresh != antes[1]  # los dos nuevos, y el navegador ni se ha enterado
    assert "renovado en el servidor" in caplog.text


async def test_dos_peticiones_a_la_vez_gastan_un_solo_refresh(mundo):
    """Sin el cerrojo, las dos usarían el mismo refresh; el segundo uso revocaría la familia (y la sesión)."""
    estado, app_bff, navegador, _ = mundo
    la_sesion(app_bff).caduca = time.time()
    respuestas = await asyncio.gather(*(navegador.get("/bff/api/yo", headers={"X-BFF": "1"}) for _ in range(5)))
    assert [r.status_code for r in respuestas] == [200] * 5
    assert not estado.familias_revocadas
    assert sum(d["usado"] for d in estado.refrescos.values()) == 1


async def test_un_refresh_revocado_cierra_la_sesion(mundo):
    estado, app_bff, navegador, _ = mundo
    s = la_sesion(app_bff)
    estado.familias_revocadas.add(estado.refrescos[s.refresh]["familia"])  # revocado en el proveedor
    s.caduca = time.time()
    assert (await navegador.get("/bff/api/yo", headers={"X-BFF": "1"})).status_code == 401


async def test_logout_revoca_en_el_proveedor_y_borra_la_cookie(mundo):
    estado, app_bff, navegador, _ = mundo
    refresh = la_sesion(app_bff).refresh
    r = await navegador.post("/bff/logout", headers={"X-BFF": "1"})
    assert r.status_code == 200 and "max-age=0" in r.headers["set-cookie"].lower()
    assert estado.refrescos[refresh]["familia"] in estado.familias_revocadas
    assert app_bff.state.sesiones == {}
    assert (await navegador.get("/bff/api/yo", headers={"X-BFF": "1"})).status_code == 401


async def test_solo_las_rutas_publicadas():
    _estado, _app, navegador, al_proveedor = montar(rutas=r"^/api/yo$")
    await iniciar_sesion(navegador, al_proveedor)
    assert (await navegador.get("/bff/api/yo", headers={"X-BFF": "1"})).status_code == 200
    assert (await navegador.post("/bff/api/notas", json={"texto": "x"}, headers={"X-BFF": "1"})).status_code == 404
    assert (await navegador.get("/bff/api/../api/notas", headers={"X-BFF": "1"})).status_code == 404


async def test_el_login_con_otro_state_no_vale():
    _estado, _app, navegador, al_proveedor = montar()
    await navegador.get("/bff/login")  # su cookie de login
    r = await navegador.get("/bff/callback", params={"code": "x", "state": "otro"})
    assert r.status_code == 400 and not _app.state.sesiones


async def test_el_proveedor_no_da_tokens_sin_el_secreto_del_bff():
    """Lo que la SPA no podría hacer: guardar un secreto. El BFF es un cliente confidencial."""
    _estado, _app, _navegador, al_proveedor = montar()
    r = await al_proveedor.post("/token", data={"grant_type": "refresh_token", "refresh_token": "x"})
    assert r.status_code == 401
```

Con `uv run pytest`, **11 passed**.

## 9. Lo que se comprobó

| Suite | El módulo | Con los ejercicios |
|---|---|---|
| Backend (`pytest -n 4`, PostgreSQL y Redis locales, Kafka y RabbitMQ de desarrollo, `KAFKA_EXIGIR=1` y `RABBITMQ_EXIGIR=1`) | **2586 passed**, 3 skipped | **2587 passed**, 3 skipped |
| Backend `ruff` / `lint-imports` / `makemigrations --check` | limpio / 30 contratos / sin cambios | igual |
| Backend `spectacular --validate --fail-on-warn` | sin diferencias (la API no cambia) | igual |
| Backend `check --deploy` (variables del CI) | sin avisos (2 silenciados) | igual |
| Pact de los consumidores + `git diff contratos/` | sin diferencias | un contrato nuevo (los eventos de Kafka), estable |
| `buf lint` y `format` | en verde (el contrato no cambia) | igual |
| Estadísticas `pytest` (con Kafka y Pact) / `ruff` / `lint-imports` | **189 passed** / limpio / 4 contratos | **190 passed** / limpio / 4 contratos |
| Maquetador `pytest` (con RabbitMQ) / `ruff` / `lint-imports` | **162 passed** / limpio / 5 contratos | sin cambios |
| E2E entre servicios (`e2e-servicios`, desde cero) | **4 passed** | **4 passed**, con el *collector* del ejercicio 3 |
| Ejemplo BFF (`docs/ejemplos/bff`) | **11 passed** | **19 passed** |

Los tests nuevos: 18 en el *backend* (y uno más en los ejercicios), 7 en estadísticas (y uno) y 8 en el maquetador. Los 3 *skipped* del *backend* son los del asistente que necesitan sus *cassettes* grabados o su clave; el del panel de RabbitMQ (`test_el_monitor_del_panel_ve_pero_no_lee_ni_publica`) corre, porque el panel de desarrollo contestaba en su puerto (`RABBITMQ_PANEL_PUERTO`, por defecto el 15671).

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **La mayor parte de la propagación ya estaba** (84, 85, 118, 122). En una respuesta por cola hay que poner los **dos extremos**: un *span* PRODUCER propio en quien contesta (para que lo que viaja sea el contexto de la publicación) y un *span* CONSUMER que lo extrae en quien recibe (§2).
- **Los atributos que un `logging.Filter` deja en el registro viajan como atributos del *log* de OTLP**: con el mismo nombre que el `trace_id` del *log*, lo pisan en Loki (§3).
- **`Message.latency()` de librdkafka** es la única duración honesta del envío a Kafka: el envío es por lotes y en segundo plano (§4.2).
- **Prometheus añade la unidad al nombre**: `_seconds` con `unit="s"` y `_ratio` con `unit="1"` (§4.1, §4.4).
- **El RED del consumidor de Kafka cuenta intentos**: un lote con un venenoso aplica dos veces el mensaje bueno (§4.3).
- **El orden de los *interceptors* del maquetador decide qué se mide**: con el de métricas antes de los de seguridad, los rechazos cuentan (§4.3).
- **Las cinco alertas cargan en un Grafana de verdad**, y la de autenticación salta con el 401 del test 4 del E2E pasado una sola vez; con `increase()` a secas daría 0, porque la serie nace con ese rechazo (§5.2, §5.3).
- **La receta del §6.5 y el Pruébalo del §0**, desde cero en un solo proyecto de Compose: sin `createdb`, el primer `migrate` falla; con él, los 4 tests en verde; y el Pruébalo, con el entorno copiado del *relay*, la traza de tres servicios.
- **Una *cookie* `SameSite=Strict` no viaja en la vuelta desde el proveedor**, ni en la redirección que la sigue: la *cookie* de login es `Lax` y el *callback* contesta una página (§8.7).
- **Con el *refresh* rotando, el BFF necesita un cerrojo por sesión**: el test con cinco peticiones a la vez lo fija (§8.7).
- **La demostración del BFF** (`python -m bff.demostrar`) y sus tests, ejecutados otra vez al escribir este texto desde los dos *commits*: la misma salida (salvo la fecha de la *cookie* de login) y 11 y 19 tests en verde.

**Sin comprobar aquí:**

- **El E2E con contenedores.** En la máquina donde se construyó el módulo, `docker build` no podía descargar dependencias (uv, dentro de la construcción, no salía por el *proxy* de la red), como en el 120. Por eso el E2E arranca los servicios como procesos, y el perfil con imágenes (§6.7) no está escrito.
- **El *job* `e2e-servicios` en GitHub**: validado el YAML y ejecutado su equivalente en local, no en el *runner*.
- **Grafana Cloud**: `otelcol.prod.yaml` pasa `otelcol validate`, pero no se ha enviado nada.
- **Nada contra AWS**: el *runbook* del primer despliegue hay que darlo en *staging* y en producción, y medir allí la memoria.

## 10. Qué cambiaría en una empresa

| Aquí | En una empresa |
|---|---|
| `traceparent` a mano en el *outbox* y en kombu | La instrumentación de cada librería (o una ***service mesh*** para HTTP y gRPC). El contexto guardado en el *outbox*, igual: eso no lo hace nadie por ti |
| RED con histogramas propios en cada servicio | Las métricas de la *mesh* (Istio, Linkerd) para HTTP y gRPC; las de negocio (el camino, la identidad), propias igual |
| `red.py` y `registro.py` copiados en tres paquetes | Una librería interna versionada (un "*observability SDK*") que todos los servicios usan |
| Un *collector* en la máquina, con *tail sampling* | Varios *collectors*: una capa que reparte por `trace_id` (el *exporter* `loadbalancing`) delante de los que muestrean, para que todos los *spans* de una traza lleguen al mismo |
| Alertas en YAML provisionado | Lo mismo, como código; y alertas sobre **SLO** (*service level objectives*) con presupuesto de errores (*error budget*), en vez de umbrales fijos |
| El *service graph* del *collector* | El de Tempo o Grafana Cloud, o el del APM (Datadog, Honeycomb, New Relic) |
| E2E con procesos y un archivo de trazas | Entornos efímeros por *pull request* (Kubernetes y Helm), los *contract tests* como puerta (`can-i-deploy` con un Pact Broker) y E2E solo para los caminos críticos; y ***synthetic monitoring***: el mismo recorrido, cada pocos minutos, contra producción |
| El *runbook* en Markdown | El *runbook* enlazado desde cada alerta, una guardia (*on-call*) con rotación y *postmortems* sin culpables |
| Un BFF de ejemplo de 200 líneas | Un BFF de la plataforma o un *gateway* con sesión (Duende BFF, `oauth2-proxy`, el del *API gateway*), con la sesión en Redis |

---

## ✅ Resultado del módulo

Cualquier petición o informe de Gastos se sigue de un servicio a otro, y cada camino dice cómo va. **Trazas distribuidas** de punta a punta en los cinco caminos: el `traceparent` de W3C viaja en la *metadata* de gRPC, en las cabeceras HTTP y de Celery, **guardado con el mensaje** en el *outbox* para RabbitMQ y Kafka, y las respuestas del maquetador cierran la traza del encargo con un *span* PRODUCER propio y un *span* CONSUMER en Django; un informe pedido por la cola es una traza de seis procesos. La identidad de quien llama va en el *span* del interno de estadísticas (`client_id`, en nombre de quién, la cadena de `act`), **nunca el *token***. **Logs** JSON con los mismos campos en los tres servicios (`trace_id` y `span_id` en los tres; `trabajo_id` en Django y el maquetador), sin pisar el `trace_id` del *log* de OTLP, y los del maquetador y estadísticas también por OTLP a Loki; el `trabajo_id` une las trazas de un informe. **Métricas RED** con la misma convención en los tres (`gastos.camino.cliente.duracion` y `gastos.camino.servidor.duracion`, con camino, operación, destino, resultado y `error.type`), medidas en cada extremo de cada camino (un *interceptor* de gRPC antes de los de seguridad, un *middleware* en el interno, la latencia de librdkafka en Kafka), y `gastos.circuito.abierto` desde Beat. En Grafana, el panel «Gastos · servicios» (RED desde los dos lados, errores por tipo, *breakers*, DLQ, rechazos de identidad, certificados y los *logs* de un trabajo) y el grupo `gastos-caminos`, cinco **alertas de síntomas** comprobadas en un Grafana de verdad. Un **E2E entre servicios** con la seguridad de producción (`compose.test.yaml` y `e2e-servicios/`): cuatro tests que comprueban cada camino **y su traza entera** (una raíz, ningún huérfano), con su *job* en el CI y lo que no prueba frente a un E2E con contenedores dicho claro. El ***runbook*** del primer despliegue de la Parte 9 (con la migración de SSM y el registro de `gastos-backend`), las rotaciones y qué hacer con cada alerta; la **memoria medida** (unos 0,93 GB más por entorno) y **0 $ más** en AWS. Y el **BFF**: qué es, por qué es lo más estricto hoy y lo que recomienda RFC 10017 para datos sensibles, qué para y qué no (un XSS ya no se lleva ningún *token*, pero puede usar la sesión mientras la página está abierta), su coste y cuándo lo elige una empresa, con un ejemplo ejecutable que demuestra con `curl` que el navegador no tiene ningún *token*; Gastos sigue con su *access* en memoria y su *refresh* `HttpOnly`. **2586 tests** del *backend*, **186** de estadísticas, **162** del maquetador, **4** E2E y **11** del BFF en verde.

## ❌ Errores típicos

- **Creer que con OpenTelemetry instalado en cada servicio ya hay trazas distribuidas**: si un salto no propaga el contexto (un cliente sin instrumentar, una cola), la traza se parte en dos y nadie lo nota hasta que hace falta.
- **Publicar desde el *relay* sin el contexto guardado en el *outbox***: el *relay* no tiene ningún *span* en curso del que colgar, y cada mensaje empieza una traza huérfana.
- **Inyectar el contexto del *span* de proceso al contestar**, en vez del de un *span* de publicación: el consumidor cuelga de quien no publicó, y el par productor → consumidor no existe.
- **Poner el *token* (o la cabecera `Authorization`) en un atributo del *span* "para depurar"**: la traza se guarda semanas y la lee mucha más gente que la auditoría.
- **Confundir `trace_id` con *correlation id***: un informe cruza varias trazas (reintentos, barridos); buscarlo solo por `trace_id` pierde la mitad.
- **Cada servicio con su formato de *log***: tres consultas, y el servicio que no lleva `trace_id` es justo el que hace falta.
- **Llamar `trace_id` al atributo del registro** cuando los *logs* también salen por OTLP: pisa el del *log* y rompe los enlaces de Loki a Tempo.
- **Medir solo el lado del servidor**: no ves los fallos que no llegan a él (TLS, red, un *breaker* abierto). RED desde los dos lados.
- **Usar los nombres de las convenciones semánticas para métricas propias con otros atributos**: se suman con las de las instrumentaciones.
- **Poner el *interceptor* de métricas después de los de seguridad**: los rechazos de identidad no se cuentan, y la alerta que los vigila nunca salta.
- **Alertar sobre causas** (CPU, memoria, "una cola con mensajes"): la alerta se ignora a la tercera. Síntomas en alertas; causas en paneles.
- **Tratar un 401 entre servicios propios como "error del cliente"**: es una mala configuración o un ataque, y es crítico al primero.
- ***Head sampling* al 10 % "para ahorrar"**: pierdes el 90 % de los errores. *Tail sampling*, y lo que se calcula con trazas (el *service graph*), antes del muestreo.
- **Llenar de E2E el CI**: lentos, frágiles y sin decir qué se rompió. *Contract tests* para cada interacción; unos pocos E2E que pasen por cada camino crítico.
- **Un E2E que solo mira la respuesta**: el PDF llega, pero la traza está cortada o el informe salió sin la sección de estadísticas. Comprueba también la traza y el contenido.
- **Presentar un E2E con procesos como si probara las imágenes, la red de Docker o los topes de memoria**: no lo hace; dilo y planea el siguiente paso.
- **Fiarse de un tope de memoria sin medirlo**: un `OOMKilled` en bucle no pierde datos con un *outbox*, pero no publica nada.
- **Saltarse el registro de `gastos-backend` en el primer despliegue**: todo arranca, la vista previa falla y los informes salen sin la sección, "sin motivo".
- **Decir que guardar el *access token* en memoria "es inseguro" y el BFF "es lo correcto"**: los dos son válidos; el BFF es más estricto y cuesta más. Es una decisión con su contexto.
- **Un BFF sin defensa CSRF**: con toda la API detrás de una *cookie*, cualquier web puede hacer que el navegador llame. `SameSite=Strict` y una cabecera propia.
- **Un BFF con el *refresh* rotando y sin cerrojo**: dos peticiones a la vez revocan la familia y cierran la sesión de la persona.
- **Creer que un BFF hace inofensivo un XSS**: el *script* puede usar la sesión mientras la página está abierta. El BFF limita el daño; la CSP y el escapado lo evitan.

## 🏋️ Ejercicio

Tres ejercicios que llevan lo del módulo un paso más allá: el BFF delante de una pantalla de verdad, un contrato para el camino que todavía no lo tiene, y el dibujo de quién llama a quién.

1. **El BFF delante de la vista previa.** Pon el BFF de `docs/ejemplos/bff/` delante de **una** pantalla de Gastos, la vista previa del informe, sin tocar el login de la SPA: el BFF como cliente del *authorization server* de Gastos (90), y una sola ruta publicada. Necesita el ejercicio 3 del 123 (la vista previa acepta un `gst_at_` con `gastos:leer`). ¿Qué tipo de cliente registras, y con qué *scopes*? ¿Qué *token* recibe el BFF, y cómo sabe quién es la persona? ¿Sale la sección de estadísticas, y en nombre de quién? ¿Qué pasa con cualquier otra ruta de la API pedida por el BFF? ¿Y tras el *logout*?
2. **Pact de mensajes para `gastos.movimientos`.** Los encargos y las respuestas de RabbitMQ tienen su contrato (122); los eventos de Kafka (85), no. Escribe el contrato del lado de estadísticas, que los consume, con su intérprete de verdad, y verifícalo en Django con los mensajes que salen de verdad de su *outbox*. ¿Qué metes en el contrato y qué no? ¿Dónde va la clave del mensaje? ¿Qué rompería el contrato y qué no?
3. **El *service graph*.** Haz que el *collector* calcule quién llama a quién (con su *rate*, sus errores y su latencia) a partir de las trazas, y que Grafana lo dibuje en el panel «Gastos · servicios». En producción hay *tail sampling*: ¿dónde va el cálculo? Con el E2E en marcha, ¿qué aristas salen? ¿Alguna te sorprende?

<details>
<summary>Solución</summary>

### 1. El BFF delante de la vista previa

El BFF necesita saber las rutas del proveedor, porque las de django-oauth-toolkit llevan barra al final y la de revocar se llama `revoke_token/`:

```diff
diff --git a/docs/ejemplos/bff/bff/bff.py b/docs/ejemplos/bff/bff/bff.py
index 415ba62..2774ecb 100644
--- a/docs/ejemplos/bff/bff/bff.py
+++ b/docs/ejemplos/bff/bff/bff.py
@@ -59,6 +59,10 @@ class Ajustes:
     rutas: str = r"^/api/.*$"  # qué rutas de la API se pueden pedir por el BFF (ejercicio 1: solo una pantalla)
     vida_sesion: int = 8 * 3600  # s: sin actividad, la sesión se olvida aunque el refresh siguiera valiendo
     ruta_api: str = "/api"  # el prefijo de la API detrás de /bff (lo que sustituye a /bff/api)
+    # Las rutas del proveedor (ejercicio 1: las de django-oauth-toolkit llevan barra al final, revoke es revoke_token/)
+    ruta_authorize: str = "/authorize"
+    ruta_token: str = "/token"
+    ruta_revoke: str = "/revoke"
 
 
 @dataclass
@@ -100,7 +104,7 @@ def crear_app(a: Ajustes, *, transporte: httpx.AsyncBaseTransport | None = None)
             "response_type": "code", "client_id": a.client_id, "redirect_uri": a.redirect_uri, "state": state,
             "code_challenge": reto, "code_challenge_method": "S256", "scope": a.scope,
         }  # fmt: skip
-        respuesta = RedirectResponse(f"{a.proveedor_publico}/authorize?{urlencode(consulta)}", status_code=303)
+        respuesta = RedirectResponse(f"{a.proveedor_publico}{a.ruta_authorize}?{urlencode(consulta)}", status_code=303)
         # Lax y no Strict: tiene que volver en la redirección desde el proveedor (una navegación que viene de otro
         # sitio). Solo sirve para este login, dura 10 minutos y no da acceso a nada
         cookie(respuesta, COOKIE_LOGIN, clave, max_age=600, same_site="lax")
@@ -112,7 +116,7 @@ def crear_app(a: Ajustes, *, transporte: httpx.AsyncBaseTransport | None = None)
         if datos is None or datos["caduca"] < time.time() or not secrets.compare_digest(datos["state"], state):
             raise HTTPException(400, "Login caducado o de otro navegador")  # el state: CSRF del propio login
         async with http() as c:
-            r = await c.post(f"{a.proveedor}/token", auth=(a.client_id, a.secreto),
+            r = await c.post(f"{a.proveedor}{a.ruta_token}", auth=(a.client_id, a.secreto),
                              data={"grant_type": "authorization_code", "code": code, "redirect_uri": a.redirect_uri,
                                    "code_verifier": datos["verifier"]})  # fmt: skip
         if r.status_code != 200:
@@ -138,7 +142,7 @@ def crear_app(a: Ajustes, *, transporte: httpx.AsyncBaseTransport | None = None)
         s = sesiones.pop(_huella(request.cookies.get(COOKIE, "")), None)
         if s is not None:
             async with http() as c:  # que el refresh deje de valer también en el proveedor
-                await c.post(f"{a.proveedor}/revoke", auth=(a.client_id, a.secreto), data={"token": s.refresh})
+                await c.post(f"{a.proveedor}{a.ruta_revoke}", auth=(a.client_id, a.secreto), data={"token": s.refresh})
         respuesta = JSONResponse({})
         respuesta.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
         return respuesta
@@ -190,7 +194,7 @@ async function yo() {
             if s.caduca - time.time() > MARGEN:
                 return s.access
             async with http() as c:
-                r = await c.post(f"{a.proveedor}/token", auth=(a.client_id, a.secreto),
+                r = await c.post(f"{a.proveedor}{a.ruta_token}", auth=(a.client_id, a.secreto),
                                  data={"grant_type": "refresh_token", "refresh_token": s.refresh})  # fmt: skip
             if r.status_code != 200:
                 raise HTTPException(401, "La sesión ha caducado")
```

Y los ajustes para Gastos, con el registro del cliente en el comentario:

```python
# bff/gastos.py — ejercicio 1 del 124: el mismo BFF delante de UNA pantalla de Gastos, la vista previa del informe
#
# El proveedor es el authorization server de Gastos (módulo 90) y la API, la de Django: el BFF es un cliente WEB
# (confidencial, con secreto) registrado con su redirect URI y solo gastos:leer (y openid), y publica una sola ruta.
# Todo lo demás de la SPA sigue como está (el access token en memoria y el refresh en su cookie, módulo 35): una
# pantalla no obliga a mover el login entero, y es la forma de empezar una migración al BFF sin un big bang.
#
#   manage.py crear_cliente_oauth "Gastos (BFF de la vista previa)" --tipo web --client-id gastos-bff \
#     --scopes "openid gastos:leer" --redirect-uri https://localhost:9100/bff/callback
#
# La vista previa con un gst_at_ (el token de este cliente) ya la acepta Django (ejercicio 3 del 123: AceptaOAuth y
# gastos:leer), y la sección de estadísticas sale en nombre de la persona: Django cambia ese token (token exchange).
from bff.bff import Ajustes

VISTA_PREVIA = r"^/api/v1/hogares/\d+/informes/\d{4}-\d{2}/vista-previa/$"


def ajustes_de_gastos(gastos: str, *, bff: str, secreto: str, client_id: str = "gastos-bff") -> Ajustes:
    """`gastos`: la URL de Django (la API y, en /api/oauth, el authorization server); `bff`: la del BFF."""
    return Ajustes(
        proveedor=f"{gastos}/api/oauth",
        proveedor_publico=f"{gastos}/api/oauth",
        api=gastos,
        client_id=client_id,
        secreto=secreto,
        redirect_uri=f"{bff}/bff/callback",
        scope="openid gastos:leer",  # openid: el ID token, para saber quién es (el gst_at_ es opaco)
        rutas=VISTA_PREVIA,  # nada más: el resto de la API, por donde siempre
        ruta_authorize="/authorize/",  # las rutas de django-oauth-toolkit (con barra al final)
        ruta_token="/token/",
        ruta_revoke="/revoke_token/",
    )
```

```python
# docs/ejemplos/bff/tests/test_gastos.py
"""Ejercicio 1 del 124: el BFF delante de la vista previa de Gastos. Lo que se publica y adónde va cada cosa; el flujo
entero contra el Django de verdad, en el Pruébalo del ejercicio (con el E2E en marcha)."""

import re

import httpx
import pytest

from bff import bff
from bff.gastos import VISTA_PREVIA, ajustes_de_gastos

GASTOS, BFF = "http://gastos.test", "https://bff.test"


def test_las_rutas_del_authorization_server_de_gastos():
    a = ajustes_de_gastos(GASTOS, bff=BFF, secreto="s")
    assert (a.proveedor, a.ruta_authorize, a.ruta_token, a.ruta_revoke) == (
        f"{GASTOS}/api/oauth", "/authorize/", "/token/", "/revoke_token/"
    )  # fmt: skip
    assert a.redirect_uri == f"{BFF}/bff/callback" and a.scope == "openid gastos:leer"


@pytest.mark.parametrize(
    ("ruta", "publicada"),
    [
        ("/api/v1/hogares/3/informes/2026-10/vista-previa/", True),
        ("/api/v1/hogares/3/informes/2026-10/pdf/", False),  # el informe guardado: por donde siempre
        ("/api/v1/hogares/3/informes/", False),
        ("/api/v1/hogares/3/movimientos/", False),
        ("/api/v1/hogares/3/informes/2026-10/vista-previa/../pdf/", False),
        ("/api/v1/auth/login/", False),
    ],
)
def test_solo_la_vista_previa(ruta, publicada):
    assert bool(re.fullmatch(VISTA_PREVIA, ruta)) is publicada


async def test_el_login_va_al_authorize_de_gastos():
    app = bff.crear_app(ajustes_de_gastos(GASTOS, bff=BFF, secreto="s"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BFF) as navegador:
        r = await navegador.get("/bff/login")
        assert r.headers["location"].startswith(
            f"{GASTOS}/api/oauth/authorize/?response_type=code&client_id=gastos-bff"
        )
        assert "scope=openid+gastos%3Aleer" in r.headers["location"]
        otra = await navegador.get("/bff/api/v1/hogares/3/movimientos/", headers={"X-BFF": "1"})
        assert otra.status_code == 404  # ni se mira la sesión: esa ruta no existe en el BFF
```

Con los ejercicios, el ejemplo pasa **19 tests**. Para verlo de verdad, contra el Django del E2E (§6.5, sin `--y-probar`), con `gastos-bff` registrado (`crear_cliente_oauth`, como dice el comentario de `gastos.py`): un *script* que hace de navegador, inicia sesión en la página de Gastos, consiente y pide la vista previa por el BFF. Guárdalo como `~/cursos/labs/124-observabilidad/bff_gastos.py`:

```python
"""Ejercicio 1 del 124, de verdad: el BFF del ejemplo delante de la vista previa de Gastos, con el Django del E2E.

    cd docs/ejemplos/bff && BFF_SECRETO=<el secreto de gastos-bff> PYTHONPATH=. \
        uv run --with pypdfium2 python ~/cursos/labs/124-observabilidad/bff_gastos.py

El navegador (httpx, con su tarro de cookies) entra por /bff/login, inicia sesión en la página del authorization
server de Gastos, consiente y vuelve al BFF con una cookie de sesión. Después pide la vista previa por el BFF: el BFF
pone el gst_at_ de gastos-bff, Django lo acepta (gastos:leer) y lo cambia por un token para estadísticas (token
exchange): la sección de estadísticas sale en nombre de la persona. Nada más de la API pasa por el BFF.
"""

import io
from html import unescape
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urljoin

import httpx
import pypdfium2

from bff import bff
from bff.demostrar import arrancar, certificado
from bff.gastos import ajustes_de_gastos

GASTOS, BFF = "http://localhost:8124", "https://localhost:9100"


def formulario(html: str, ident: str | None = None) -> dict:
    """Los campos (hidden y con valor) del formulario de la página: lo que mandaría el navegador al pulsar."""
    if ident:
        html = html[html.index(f'id="{ident}"') :]
    html = html[: html.index("</form>")]
    return {n: unescape(v) for n, v in re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html)}


def main() -> None:
    crt, key = certificado(Path(tempfile.mkdtemp(prefix="bff-")))
    app = bff.crear_app(ajustes_de_gastos(GASTOS, bff=BFF, secreto=os.environ["BFF_SECRETO"]))
    servidor = arrancar(app, host="127.0.0.1", port=9100, ssl_certfile=str(crt), ssl_keyfile=str(key))
    navegador = httpx.Client(verify=str(crt), trust_env=False, timeout=30)
    try:
        r = navegador.get(f"{BFF}/bff/login")
        print("1. /bff/login →", r.status_code, r.headers["location"].split("?")[0])
        r = navegador.get(r.headers["location"])  # /authorize/ sin sesión de Django: al login de Gastos
        login = urljoin(GASTOS, r.headers["location"])
        print("   /authorize/ →", r.status_code, login.split("?")[0])
        pagina = navegador.get(login)
        campos = formulario(pagina.text) | {"username": "demo@example.com", "password": "demo12345-demo"}
        r = navegador.post(login, data=campos, headers={"Referer": login})
        print("2. login de Gastos →", r.status_code, "(vuelve a /authorize/)")
        consentir = navegador.get(urljoin(GASTOS, r.headers["location"]))
        if 'id="autorizar"' not in consentir.text:
            raise SystemExit(f"Sin la pantalla de consentimiento: {consentir.status_code} {consentir.text[:800]}")
        campos = formulario(consentir.text, "autorizar") | {"allow": "Autorizar"}
        r = navegador.post(str(consentir.url), data=campos, headers={"Referer": str(consentir.url)})
        vuelta = r.headers["location"]
        print("3. consentimiento →", r.status_code, vuelta.split("?")[0], "(code, state e iss en la query)")
        r = navegador.get(vuelta)
        print("4. /bff/callback →", r.status_code)
        [s] = app.state.sesiones.values()
        print(f"   en el BFF: un access token {s.access[:7]}… (opaco) y su refresh; usuario {s.usuario}")
        print("   cookies del navegador:", sorted(c.name for c in navegador.cookies.jar),
              "(__Host-sesion, la del BFF; csrftoken y sessionid, las de la página de login de Gastos)")  # fmt: skip
        r = navegador.get(f"{BFF}/bff/api/v1/hogares/1/informes/2026-10/vista-previa/", headers={"X-BFF": "1"})
        documento = pypdfium2.PdfDocument(io.BytesIO(r.content))
        texto = " ".join(p.get_textpage().get_text_range() for p in documento)
        print("5. vista previa por el BFF →", r.status_code, r.headers.get("content-type"), f"{len(r.content)} bytes")
        print("   con la sección de estadísticas (en nombre de la persona):", "El día de la semana con más gasto" in texto)
        visto = r.text if r.headers.get("content-type", "").startswith("text") else ""
        print("   ¿algún token en lo que ha visto el navegador?", s.access in visto or s.access in str(navegador.cookies))
        for ruta in ("/api/v1/hogares/1/informes/2026-10/pdf/", "/api/v1/hogares/1/movimientos/"):
            print(f"6. {ruta} por el BFF →", navegador.get(f"{BFF}/bff{ruta}", headers={"X-BFF": "1"}).status_code)
        print("7. sin X-BFF →", navegador.get(f"{BFF}/bff/api/v1/hogares/1/informes/2026-10/vista-previa/").status_code)
        print("8. logout →", navegador.post(f"{BFF}/bff/logout", headers={"X-BFF": "1"}).status_code,
              "· el access token, en Django, después:",
              httpx.get(f"{GASTOS}/api/v1/hogares/1/informes/2026-10/vista-previa/", trust_env=False,
                        headers={"Authorization": f"Bearer {s.access}"}).status_code)  # fmt: skip
    finally:
        navegador.close()
        servidor.should_exit = True


if __name__ == "__main__":
    main()
```

```text
1. /bff/login → 303 http://localhost:8124/api/oauth/authorize/
   /authorize/ → 302 http://localhost:8124/api/oauth/login/
2. login de Gastos → 302 (vuelve a /authorize/)
3. consentimiento → 302 https://localhost:9100/bff/callback (code, state e iss en la query)
4. /bff/callback → 200
   en el BFF: un access token gst_at_… (opaco) y su refresh; usuario 1
   cookies del navegador: ['__Host-sesion', 'csrftoken', 'sessionid'] (__Host-sesion, la del BFF; csrftoken y sessionid, las de la página de login de Gastos)
5. vista previa por el BFF → 200 application/pdf 15712 bytes
   con la sección de estadísticas (en nombre de la persona): True
   ¿algún token en lo que ha visto el navegador? False
6. /api/v1/hogares/1/informes/2026-10/pdf/ por el BFF → 404
6. /api/v1/hogares/1/movimientos/ por el BFF → 404
7. sin X-BFF → 403
8. logout → 200 · el access token, en Django, después: 401
{"asctime": "2026-11-26 20:21:25,471", "levelname": "INFO", "name": "estadisticas.auditoria", "trace_id": "ea2f37c4bdedc2b9d82c0bd941c32c82", "span_id": "def3f6a52617ab48", "message": "resumen-informe hogar=1 mes=2026-10 por gastos-backend por el usuario 1 (act gastos-backend) (jti 282cf61ae9bf42d6be6ef79807ad3a69)"}
```

Las respuestas:

- **Un cliente `web`** (confidencial, con secreto) con su `redirect_uri` en el BFF y solo `openid gastos:leer`: lo mínimo para la vista previa. La SPA es un cliente público; el BFF puede guardar un secreto, que es lo que lo hace confidencial.
- **Recibe un `gst_at_`**, opaco (90): el BFF no puede sacar de él quién es la persona. Para eso pide `openid` y lee el `sub` del ID token, que le llega del *authorization server* por su canal TLS, sin pasar por el navegador (`_usuario`). La auditoría dice "usuario 1".
- **Sale la sección de estadísticas, en nombre de la persona**: Django acepta el `gst_at_` en la vista previa y lo cambia por un *token* para estadísticas (*token exchange*, 123). La auditoría de estadísticas lo dice: "por el usuario 1 (act gastos-backend)". El BFF no sabe nada de eso: solo reenvía.
- **Cualquier otra ruta, 404 en el BFF**, sin mirar ni la sesión: el PDF guardado y los movimientos siguen por donde siempre (la SPA con su JWT). Una pantalla detrás del BFF no obliga a mover el login entero: es la forma de empezar una migración sin un *big bang*.
- **Tras el *logout*, el *access token* da 401 en Django**: el BFF revoca el *refresh* en el *authorization server*, y django-oauth-toolkit borra con él su *access token*.
- **Las *cookies* `csrftoken` y `sessionid`** del navegador son las de la página de login de Gastos (el formulario de Django del 90), no del BFF.
- **La parte de Angular no está escrita ni compilada**: en la SPA sería pedir la vista previa a `/bff/api/v1/…` en vez de a `/api/v1/…`, con `withCredentials` y la cabecera `X-BFF: 1`. Y para producción, el BFF tendría que estar en el mismo sitio que la SPA y en su propio *host* (§8.4): no está montado en `compose.prod.yaml` ni en Caddy.

### 2. Pact de mensajes para `gastos.movimientos`

Estadísticas **consume** los eventos, así que escribe el contrato: qué necesita de cada mensaje (el cuerpo, la clave y las cabeceras), leído con su intérprete de verdad (`interpretar`, 89):

```python
# estadisticas/tests/contratos/test_pact_eventos.py
"""Ejercicio 2 del 124: el contrato de los eventos de Kafka (gastos.movimientos) con Pact de mensajes.

Estadísticas CONSUME los eventos: dice qué necesita de cada mensaje (el cuerpo, la clave y las cabeceras), lo lee con
el intérprete DE VERDAD (domain/services/interpretacion.py) y escribe contratos/pacts/estadisticas-gastos-backend.json.
Lo verifica Django con los mensajes que salen de verdad de su outbox
(backend/eventos/tests/contratos/test_pact_eventos_kafka.py).

Pide solo lo que lee (lector tolerante): Django puede añadir campos sin romper el contrato, y quitar o cambiar uno de
estos sí lo rompe. La clave del mensaje (el id del movimiento, que también decide la partición) va en los metadatos
como `clave`; las cabeceras de Kafka, como el resto de metadatos. La cabecera `tipo` (movimiento.creado,
movimiento.actualizado) no está: estadísticas no la lee (le bastan el cuerpo y la versión), así que no es contrato."""

from decimal import Decimal
from pathlib import Path

from pact import Pact, match

from estadisticas.domain.enums.topic import Topic
from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
from estadisticas.domain.services.interpretacion import interpretar

PACTS = Path(__file__).parents[3] / "contratos" / "pacts"
ENTERO = r"^[0-9]+$"
CUERPO = {
    "hogar_id": match.int(1),
    "cuenta_id": match.int(3),
    "fecha": match.regex("2026-10-21", regex=r"^\d{4}-\d{2}-\d{2}$"),
    "importe": match.regex("-12.50", regex=r"^-?[0-9]+(\.[0-9]+)?$"),  # texto: un float perdería céntimos
    "categoria_id": match.int(4),
    "comercio_id": None,  # el campo tiene que venir (lo lee); con un comercio reconocido, un entero
    "origen": match.str("manual"),
    "revisado": match.bool(True),
}
METADATOS = {
    "clave": match.regex("42", regex=ENTERO),
    "version": match.regex("7", regex=ENTERO),  # el id del outbox: ordena las versiones de un movimiento
    "esquema": "1",
}


def test_los_movimientos_que_estadisticas_sabe_aplicar():
    pact = Pact("estadisticas", "gastos-backend").with_specification("V4")
    for descripcion, cambios in (
        ("un movimiento con su categoría", {}),
        ("un movimiento sin categoría", {"categoria_id": None}),
    ):
        pact.upon_receiving(descripcion, "Async").with_body(CUERPO | cambios, "application/json").with_metadata(
            METADATOS
        )
    leidos = []

    def manejar(valor, metadatos):
        cabeceras = {k: str(v) for k, v in metadatos.items() if k != "clave"}
        datos = valor if isinstance(valor, bytes) else str(valor).encode()
        leidos.append(interpretar(Topic.MOVIMIENTOS, str(metadatos["clave"]), datos, cabeceras))

    pact.verify(manejar, "Async")
    pact.write_file(PACTS, overwrite=True)
    assert len(leidos) == 2 and all(isinstance(e, MovimientoGuardadoEvent) for e in leidos)
    con, sin = sorted(leidos, key=lambda e: e.movimiento.categoria_id is None)
    assert con.movimiento.importe == Decimal("-12.50") and con.movimiento.version == 7 and con.movimiento.id == 42
    assert sin.movimiento.categoria_id is None
```

Django **produce** los eventos y lo verifica con los mensajes que salen de verdad: el *use case* de finanzas los deja en el *outbox* y se leen con lo mismo que usa el *relay* para publicarlos (el cuerpo, la clave y `_cabeceras` de `broker_kafka.py`):

```python
# backend/eventos/tests/contratos/test_pact_eventos_kafka.py
"""Ejercicio 2 del 124: Django PRODUCE los eventos de gastos.movimientos; el contrato lo escribe estadísticas, que los
consume (contratos/pacts/estadisticas-gastos-backend.json, de estadisticas/tests/contratos/test_pact_eventos.py), y
aquí se verifica con los mensajes que salen DE VERDAD: el use case de finanzas los deja en el outbox y se leen con lo
mismo que usa el relay para publicarlos (el cuerpo, la clave y las cabeceras de broker_kafka.py)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.db import transaction
from pact import Verifier

from conftest import CategoriaFactory, CuentaFactory
from core.domain.vo.actor import Actor
from eventos.infrastructure.database.repositories.evento_pendiente_command_repository_orm import (
    EventoPendienteCommandRepositoryORM,
)
from eventos.infrastructure.messaging.broker_kafka import _cabeceras
from eventos.models import EventoPendiente
from finanzas.application.modificar_movimiento_use_case.dtos.modificar_movimiento_input_dto import (
    ModificarMovimientoInputDTO,
)
from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.infrastructure import container as finanzas

PACTS = Path(__file__).parents[4] / "contratos" / "pacts"
pytestmark = pytest.mark.django_db


def como_lo_publica_el_relay(fila) -> dict:
    """Lo que el relay manda a Kafka por cada fila del outbox: el cuerpo, la clave y las cabeceras."""
    with transaction.atomic():  # el relay lee el outbox con SELECT … FOR UPDATE: dentro de una transacción
        [p] = [x for x in EventoPendienteCommandRepositoryORM().pendientes(100) if x.id == fila.pk]
    return {
        "contents": json.dumps(p.mensaje.valor).encode(),
        "metadata": {"clave": p.mensaje.clave, **dict(_cabeceras(p))},
        "content_type": "application/json",
    }


def test_los_movimientos_que_publica_django_son_los_que_lee_estadisticas():
    cuenta = CuentaFactory()
    categoria = CategoriaFactory(hogar=cuenta.hogar)
    EventoPendiente.objects.all().delete()
    sistema = Actor.sistema()
    m = finanzas.registrar_movimiento().ejecutar(
        RegistrarMovimientoInputDTO(cuenta.hogar_id, sistema, cuenta.pk, date(2026, 10, 21), Decimal("-12.50"),
                                    "Pan", categoria_id=categoria.pk)
    )  # fmt: skip
    finanzas.modificar_movimiento().ejecutar(
        ModificarMovimientoInputDTO(cuenta.hogar_id, sistema, m.id, {"categoria_id": None})
    )
    creado = EventoPendiente.objects.get(tipo="movimiento.creado")
    sin_categoria = EventoPendiente.objects.get(tipo="movimiento.actualizado")

    Verifier("gastos-backend").message_handler(
        {
            "un movimiento con su categoría": como_lo_publica_el_relay(creado),
            "un movimiento sin categoría": como_lo_publica_el_relay(sin_categoria),
        }
    ).add_source(PACTS / "estadisticas-gastos-backend.json").verify()
```

En el CI, estadísticas escribe el contrato y comprueba que está al día (el `git diff` de siempre), y Django lo verifica con el resto de los suyos:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index d54b28c..9c97bdd 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -92,7 +92,7 @@ jobs:
         env: { KAFKA_EXIGIR: "1", RABBITMQ_EXIGIR: "1" }
         run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85
 
-      - name: "Contratos de Pact al día (119: estadísticas; 122: los mensajes del maquetador; los escriben los consumidores)"
+      - name: "Contratos de Pact al día (119: estadísticas; 122: los mensajes del maquetador; 124: los eventos de Kafka; los escriben los consumidores)"
         run: git diff --exit-code -- ../contratos/pacts
 
       - name: El contrato, como artefacto (lo verifica el job de estadísticas, y se puede descargar)
@@ -194,6 +194,10 @@ jobs:
           DATABASE_URL: postgresql+psycopg://nadie:nada@localhost:1/no_existe # si alguno la tocara, fallaría
           KAFKA_BOOTSTRAP_SERVERS: localhost:1
         run: uv run pytest tests/domain tests/application tests/fakes
+      - name: "Contrato de Pact de los eventos de Kafka (ejercicio 2 del 124: lo escribe estadísticas, que los consume; lo verifica Django)"
+        run: |
+          uv run pytest tests/contratos
+          git diff --exit-code -- ../contratos/pacts
       - name: Kafka con SASL_SSL (módulo 121) — la CA y las contraseñas de desarrollo, el broker de compose.eventos.yaml, sus usuarios y ACLs
         working-directory: .
         run: |
```

Las respuestas:

- **Solo lo que estadísticas lee** (***tolerant reader***): los campos del cuerpo que usa, con *matchers* de tipo o de forma, y las cabeceras `version` y `esquema`. Django puede **añadir** campos sin romper el contrato; quitar o cambiar uno de estos, sí lo rompe.
- **La cabecera `tipo` no está**: estadísticas no la lee (le bastan el cuerpo y la versión), así que no es contrato. Un contrato que pide lo que el consumidor no usa ata al productor sin motivo: obligaría además a fijar el nombre que Django da a cada cambio (`movimiento.actualizado` para una modificación), que a estadísticas le da igual.
- **La clave del mensaje** (el id del movimiento, que decide la partición y el orden) va en los metadatos como `clave`; las cabeceras de Kafka, como el resto de metadatos.
- **El importe, como texto con su forma**: un `float` perdería céntimos (85).
- Con el ejercicio, **2587 tests** en el *backend* y **187** en estadísticas, y un contrato nuevo en `contratos/pacts/estadisticas-gastos-backend.json`.

### 3. El *service graph*

El *connector* `service_graph` del *collector* recibe las trazas como un *exporter* y emite métricas como un *receiver* (`traces_service_graph_request_total`, `…_failed_total` y los histogramas de latencia), con los pares de *spans* CLIENT/SERVER y PRODUCER/CONSUMER de cada traza. En desarrollo y en el E2E, en el mismo *pipeline* de trazas:

```diff
diff --git a/infra/observabilidad/otelcol.yaml b/infra/observabilidad/otelcol.yaml
index ae3153e..d786d50 100644
--- a/infra/observabilidad/otelcol.yaml
+++ b/infra/observabilidad/otelcol.yaml
@@ -12,6 +12,16 @@ processors:
     limit_mib: 400
   batch: {} # agrupa antes de enviar: menos peticiones a Tempo/Loki/Prometheus
 
+connectors:
+  # Ejercicio 3 del 124: el service graph (quién llama a quién, cuántas veces, cuánto tarda, cuántas fallan), calculado
+  # AQUÍ con los pares de spans cliente/servidor y productor/consumidor de cada traza: traces_service_graph_* a
+  # Prometheus, que es lo que dibuja el «Service graph» de Tempo en Grafana (serviceMap en datasources.yaml)
+  service_graph:
+    latency_histogram_buckets: [10ms, 50ms, 100ms, 250ms, 500ms, 1s, 2.5s, 5s, 10s]
+    dimensions: [gastos.camino] # la arista lleva el camino (server_gastos_camino: rest-m2m o rest-obo, del interno)
+    store: { ttl: 30s, max_items: 1000 } # cuánto espera a la otra mitad de un par (el relay publica segundos después)
+    virtual_node_peer_attributes: [peer.service, db.system, messaging.system, server.address]
+
 exporters:
   otlp_grpc/tempo: # trazas → Tempo
     endpoint: tempo:4317
@@ -24,6 +34,6 @@ exporters:
 
 service:
   pipelines:
-    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo] }
-    metrics: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
+    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo, service_graph] }
+    metrics: { receivers: [otlp, service_graph], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
     logs: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/loki] }
```

```diff
diff --git a/infra/observabilidad/otelcol.test.yaml b/infra/observabilidad/otelcol.test.yaml
index 6dc6b95..5a44c93 100644
--- a/infra/observabilidad/otelcol.test.yaml
+++ b/infra/observabilidad/otelcol.test.yaml
@@ -13,6 +13,16 @@ processors:
     limit_mib: 400
   batch: { timeout: 1s } # en el E2E, que no espere 200 ms × lotes llenos: cada segundo
 
+connectors:
+  # Ejercicio 3 del 124: el service graph (quién llama a quién, cuántas veces, cuánto tarda, cuántas fallan), calculado
+  # AQUÍ con los pares de spans cliente/servidor y productor/consumidor de cada traza: traces_service_graph_* a
+  # Prometheus, que es lo que dibuja el «Service graph» de Tempo en Grafana (serviceMap en datasources.yaml)
+  service_graph:
+    latency_histogram_buckets: [10ms, 50ms, 100ms, 250ms, 500ms, 1s, 2.5s, 5s, 10s]
+    dimensions: [gastos.camino] # la arista lleva el camino (server_gastos_camino: rest-m2m o rest-obo, del interno)
+    store: { ttl: 30s, max_items: 1000 } # cuánto espera a la otra mitad de un par (el relay publica segundos después)
+    virtual_node_peer_attributes: [peer.service, db.system, messaging.system, server.address]
+
 exporters:
   otlp_grpc/tempo:
     endpoint: tempo:4317
@@ -28,6 +38,6 @@ exporters:
 
 service:
   pipelines:
-    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo, file/trazas] }
-    metrics: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
+    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo, file/trazas, service_graph] }
+    metrics: { receivers: [otlp, service_graph], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
     logs: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/loki] }
```

En producción, **antes del *tail sampling***, en un *pipeline* aparte que ve todas las trazas: con el 10 % de las trazas, el grafo contaría una de cada diez llamadas:

```diff
diff --git a/infra/observabilidad/otelcol.prod.yaml b/infra/observabilidad/otelcol.prod.yaml
index 490ad02..501c8c3 100644
--- a/infra/observabilidad/otelcol.prod.yaml
+++ b/infra/observabilidad/otelcol.prod.yaml
@@ -24,6 +24,17 @@ processors:
       - { name: el-resto, type: probabilistic, probabilistic: { sampling_percentage: 10 } }
   batch: {}
 
+connectors:
+  # Ejercicio 3 del 124: el service graph (quién llama a quién, cuántas veces, cuánto tarda, cuántas fallan), calculado
+  # AQUÍ con los pares de spans cliente/servidor y productor/consumidor, y ANTES del tail sampling: con el 10 % de las
+  # trazas, el grafo contaría una de cada diez llamadas. traces_service_graph_* a Grafana Cloud, que es lo que dibuja
+  # el «Service graph» de Tempo
+  service_graph:
+    latency_histogram_buckets: [10ms, 50ms, 100ms, 250ms, 500ms, 1s, 2.5s, 5s, 10s]
+    dimensions: [gastos.camino] # la arista lleva el camino (server_gastos_camino: rest-m2m o rest-obo, del interno)
+    store: { ttl: 30s, max_items: 1000 } # cuánto espera a la otra mitad de un par (el relay publica segundos después)
+    virtual_node_peer_attributes: [peer.service, db.system, messaging.system, server.address]
+
 exporters:
   otlp_http/grafana_cloud: # trazas, métricas y logs, todo al mismo endpoint OTLP de Grafana Cloud
     endpoint: ${env:GRAFANA_CLOUD_OTLP_ENDPOINT} # https://otlp-gateway-prod-<región>.grafana.net/otlp
@@ -37,8 +48,12 @@ service:
       receivers: [otlp]
       processors: [memory_limiter, tail_sampling, batch]
       exporters: [otlp_http/grafana_cloud]
-    metrics: # las métricas NO se muestrean: son agregados, ya son baratas
+    traces/grafo: # ejercicio 3 del 124: todas las trazas, sin muestrear, solo para el service graph
       receivers: [otlp]
+      processors: [memory_limiter]
+      exporters: [service_graph]
+    metrics: # las métricas NO se muestrean: son agregados, ya son baratas
+      receivers: [otlp, service_graph]
       processors: [memory_limiter, batch]
       exporters: [otlp_http/grafana_cloud]
     logs:
```

El *datasource* de Tempo lo usa como `serviceMap`, y el panel lo dibuja (un `nodeGraph`) junto a una tabla de llamadas y fallos por arista:

```diff
diff --git a/infra/observabilidad/grafana/provisioning/datasources/datasources.yaml b/infra/observabilidad/grafana/provisioning/datasources/datasources.yaml
index da35654..c51c80c 100644
--- a/infra/observabilidad/grafana/provisioning/datasources/datasources.yaml
+++ b/infra/observabilidad/grafana/provisioning/datasources/datasources.yaml
@@ -24,6 +24,8 @@ datasources:
       tracesToMetrics:
         datasourceUid: prometheus
       nodeGraph: { enabled: true }
+      serviceMap: # ejercicio 3 del 124: el «Service graph», con las traces_service_graph_* del collector
+        datasourceUid: prometheus
   - name: Loki
     uid: loki
     type: loki
```

```diff
diff --git a/infra/observabilidad/grafana/dashboards/servicios.json b/infra/observabilidad/grafana/dashboards/servicios.json
--- a/infra/observabilidad/grafana/dashboards/servicios.json
+++ b/infra/observabilidad/grafana/dashboards/servicios.json
@@ -7,7 +7,7 @@
   ],
   "timezone": "browser",
   "schemaVersion": 41,
-  "version": 1,
+  "version": 2,
   "refresh": "30s",
   "time": {
     "from": "now-1h",
@@ -575,7 +575,7 @@
       "collapsed": false,
       "gridPos": {
         "x": 0,
-        "y": 32,
+        "y": 45,
         "w": 24,
         "h": 1
       },
@@ -592,7 +592,7 @@
       },
       "gridPos": {
         "x": 0,
-        "y": 33,
+        "y": 46,
         "w": 24,
         "h": 10
       },
@@ -615,6 +615,111 @@
         "wrapLogMessage": true,
         "sortOrder": "Ascending"
       }
+    },
+    {
+      "id": 17,
+      "type": "row",
+      "title": "Quién llama a quién (ejercicio 3)",
+      "collapsed": false,
+      "gridPos": {
+        "x": 0,
+        "y": 32,
+        "w": 24,
+        "h": 1
+      },
+      "panels": []
+    },
+    {
+      "id": 18,
+      "title": "Service graph",
+      "type": "nodeGraph",
+      "description": "Las aristas salen de los pares de spans cliente/servidor y productor/consumidor de cada traza (el conector servicegraph del collector: traces_service_graph_*). Un clic en un nodo: sus trazas en Tempo",
+      "datasource": {
+        "type": "tempo",
+        "uid": "tempo"
+      },
+      "gridPos": {
+        "x": 0,
+        "y": 33,
+        "w": 16,
+        "h": 12
+      },
+      "targets": [
+        {
+          "refId": "A",
+          "datasource": {
+            "type": "tempo",
+            "uid": "tempo"
+          },
+          "queryType": "serviceMap"
+        }
+      ],
+      "fieldConfig": {
+        "defaults": {},
+        "overrides": []
+      },
+      "options": {}
+    },
+    {
+      "id": 19,
+      "title": "Llamadas por arista (y las que fallan)",
+      "type": "table",
+      "description": "traces_service_graph_request_total en el intervalo, por arista, y las que fallaron (failed=\"true\"). server_gastos_camino: el camino que pone el endpoint interno de estadísticas (rest-m2m o rest-obo)",
+      "datasource": {
+        "type": "prometheus",
+        "uid": "${prometheus}"
+      },
+      "gridPos": {
+        "x": 16,
+        "y": 33,
+        "w": 8,
+        "h": 12
+      },
+      "targets": [
+        {
+          "refId": "A",
+          "datasource": {
+            "type": "prometheus",
+            "uid": "${prometheus}"
+          },
+          "expr": "sum by (client, server, server_gastos_camino) (increase(traces_service_graph_request_total[$__range]))",
+          "format": "table",
+          "instant": true
+        },
+        {
+          "refId": "B",
+          "datasource": {
+            "type": "prometheus",
+            "uid": "${prometheus}"
+          },
+          "expr": "sum by (client, server, server_gastos_camino) (increase(traces_service_graph_request_total{failed=\"true\"}[$__range]))",
+          "format": "table",
+          "instant": true
+        }
+      ],
+      "fieldConfig": {
+        "defaults": {},
+        "overrides": []
+      },
+      "options": {},
+      "transformations": [
+        {
+          "id": "merge",
+          "options": {}
+        },
+        {
+          "id": "organize",
+          "options": {
+            "excludeByName": {
+              "Time": true
+            },
+            "renameByName": {
+              "Value #A": "llamadas",
+              "Value #B": "fallidas"
+            }
+          }
+        }
+      ]
     }
   ]
 }
```

Las aristas, leídas en Prometheus con el E2E en marcha (`traces_service_graph_request_total` por `client` y `server`, con el número de llamadas):

```text
{'client': 'gastos-relay', 'connection_type': 'messaging_system', 'server': 'estadisticas-consumidor'} 139
{'client': 'gastos-web', 'server': 'gastos-web'} 2
{'client': 'maquetador-cola', 'connection_type': 'messaging_system', 'server': 'gastos-informes-respuestas'} 1
{'client': 'gastos-worker', 'server': 'gastos-web'} 1
{'client': 'gastos-web', 'server': 'estadisticas-interno', 'server_gastos_camino': 'rest-obo'} 1
{'client': 'gastos-web', 'connection_type': 'messaging_system', 'server': 'gastos-worker'} 3
{'client': 'gastos-web', 'server': 'maquetador'} 1
{'client': 'gastos-relay', 'connection_type': 'messaging_system', 'server': 'maquetador-cola'} 1
{'client': 'gastos-worker', 'server': 'estadisticas-interno', 'server_gastos_camino': 'rest-m2m'} 1
```

Las respuestas:

- **Todos los caminos salen como aristas**: `gastos-web → maquetador` (gRPC), `gastos-web → estadisticas-interno` con `rest-obo` y `gastos-worker → estadisticas-interno` con `rest-m2m`, `gastos-relay → maquetador-cola`, `maquetador-cola → gastos-informes-respuestas` y `gastos-relay → estadisticas-consumidor` (las de mensajería, con `connection_type: messaging_system`), y `gastos-web → gastos-worker` (Celery).
- **La que sorprende**: `gastos-web → gastos-web` y `gastos-worker → gastos-web`. Es Django pidiéndose *tokens* a sí mismo: el *token exchange* de la vista previa y los *client credentials* del *worker* van al *token endpoint* del propio Django, por HTTP. Es correcto (el AS vive en Django), y es el tipo de dependencia que un *service graph* descubre: si el AS se separara algún día, esa arista sería otro servicio.
- **El camino del interno sale como `server_gastos_camino`**: el *connector* pone el atributo de la dimensión con el prefijo del lado que lo tiene (`server_` o `client_`). Y los fallos van en su propia serie (`…_failed_total`), no como una etiqueta.
- 🔎 **Lo que no se ha podido ver es el mapa dibujado**: las consultas `serviceMap` de Tempo las lanza el navegador desde la página de Grafana, y la API de consultas de Grafana (`/api/ds/query`) no las acepta, así que sin un navegador solo se comprobaron las series en Prometheus y que el *datasource* y el panel quedan provisionados (`serviceMap: {'datasourceUid': 'prometheus'}`, el panel «Service graph (nodeGraph)»).

</details>

## 🎤 Preguntas de entrevista

La batería final de la Parte 9: lo que cubren los módulos 118-124, en el orden en que suele salir en una entrevista. Cada una con una respuesta corta y modelo en inglés (para decirla) y la idea en castellano (para recordarla).

<details>
<summary>"When would you use synchronous communication between services, and when asynchronous?" (¿Cuándo síncrona y cuándo asíncrona?)</summary>

**In English:** Synchronous, like REST or gRPC, when someone is waiting for the answer and it's needed now, such as a user opening a report preview. The price is temporal coupling: if the other service is down or slow, so am I, so every call needs a deadline, retries only for transient errors, a circuit breaker and a bulkhead. Asynchronous messaging when the caller can move on: a queue to hand off work, like generating thousands of monthly reports at once, or an event stream to tell others something happened, like a new expense that a statistics service projects. It absorbs bursts and outages, at the cost of eventual consistency and more moving parts. Real systems mix both; mine does.

**En castellano:** síncrono si alguien espera (con sus defensas), asíncrono para encargar trabajo o avisar de hechos; el precio de cada uno.
</details>

<details>
<summary>"REST or gRPC for internal calls?" (¿REST o gRPC entre servicios?)</summary>

**In English:** gRPC is great inside the system: a strongly typed Protobuf contract checked in CI for breaking changes, binary payloads, HTTP/2 with streaming, deadlines that propagate, and standard status codes that tell you what's retryable. REST is better at the edges and for anything a browser or a third party consumes: universal tooling, easy debugging, caching, OpenAPI. Both are synchronous. In my project, the PDF service is called over gRPC, streaming the file in chunks, and the statistics service exposes REST because the browser also reads it.

**En castellano:** gRPC dentro (contrato fuerte, binario, *streaming*, *deadlines*), REST en los bordes; los dos son síncronos.
</details>

<details>
<summary>"What is the asynchronous request-reply pattern?" (¿Qué es <i>asynchronous request-reply</i>?)</summary>

**In English:** It's how you expose a long-running operation over HTTP without holding the connection. The server accepts the request with 202 Accepted, a Location header pointing to a status resource and a Retry-After hint; the client polls that resource, or gets a callback, and when the job is done the status points to the result. It's not a different kind of REST, just a pattern on top of it. The same idea over a queue is a command with a reply-to queue and a correlation ID, which is what my report generation uses between services.

**En castellano:** 202 + `Location` + `Retry-After` y sondeo o *callback*; no es "REST asíncrono"; por cola, `reply_to` + `correlation_id` (122).
</details>

<details>
<summary>"Kafka or RabbitMQ?" (¿Kafka o RabbitMQ?)</summary>

**In English:** They solve different problems. RabbitMQ is a broker with queues: you send a command, one of the competing consumers processes it, acknowledges it and it's gone; it gives you per-message acks, retries with dead-lettering and flexible routing. Kafka is a distributed log: events are retained, ordered per partition, and every consumer group reads them at its own pace and can replay them. I use RabbitMQ to hand off work, like "render this PDF and reply", and Kafka to publish facts that several services may consume, like "an expense was created", which my statistics service projects.

**En castellano:** cola de comandos (uno lo procesa y desaparece) frente a *log* de eventos (cada grupo lo lee, se queda, se relee).
</details>

<details>
<summary>"How do your services authenticate each other?" (¿Cómo se autentican tus servicios entre sí?)</summary>

**In English:** The network is not an identity, so every hop carries proof of who's calling. For service-to-service HTTP and gRPC, two layers: mutual TLS with an internal CA, which proves which workload is connecting, and an OAuth 2.0 access token from the client credentials grant, which says what it may do at that destination. The token is a short-lived JWT with one audience and specific scopes, validated locally against the authorization server's JWKS, and the client authenticates to the authorization server with private_key_jwt rather than a shared secret. When a service acts for a user, it uses token exchange. Brokers authenticate too: SCRAM with ACLs per topic and consumer group in Kafka, a user per process with minimal permissions and validated user_id in RabbitMQ, all over TLS.

**En castellano:** la red no es una identidad; mTLS (quién se conecta) + JWT de *client credentials* (qué puede), `private_key_jwt`, *token exchange* por una persona, y los *brokers* con identidad.
</details>

<details>
<summary>"mTLS or JWT for service-to-service authentication?" (¿mTLS o JWT?)</summary>

**In English:** Both, because they answer different questions. mTLS authenticates the connection: both sides present certificates from a CA you trust, so you know which workload is on the other end, and the channel is encrypted. A JWT carries authorization at the application level: audience, scopes, expiry, and possibly the user on whose behalf the call is made, and it survives proxies where TLS terminates. mTLS alone doesn't express permissions or delegation; a bearer JWT alone can be replayed by anyone who steals it. Together they're defense in depth. A service mesh can do the mTLS part for you; the token logic stays in the app.

**En castellano:** mTLS = quién se conecta (transporte); JWT = qué puede y por quién (aplicación); juntos, defensa en profundidad.
</details>

<details>
<summary>"Why private_key_jwt instead of a client secret?" (¿Por qué <code>private_key_jwt</code> y no un secreto?)</summary>

**In English:** With a client secret, the same static value travels in every token request and the authorization server stores something that can be used to impersonate the client if leaked. With private_key_jwt, RFC 7523, the client signs a short-lived assertion with its private key: the issuer and subject are its client ID, the audience is the authorization server's issuer, it expires within a minute and its jti can only be used once. The authorization server only stores the public key, so a database leak doesn't give anyone the client's identity, and key rotation works by publishing the new public key before switching.

**En castellano:** aserción firmada de un solo uso con la clave privada; el AS solo guarda la pública; rotación publicando la nueva antes.
</details>

<details>
<summary>"JWT access tokens or opaque tokens with introspection between services?" (¿JWT o <i>tokens</i> opacos con introspección?)</summary>

**In English:** For service-to-service calls I prefer JWT access tokens following RFC 9068: the resource server validates them locally, checking the typ header so an ID token can't be used instead, the algorithm, signature, issuer, audience, expiry and scope, without calling the authorization server on every request. The trade-off is revocation: a JWT is valid until it expires, so I keep them short, five minutes. Opaque tokens with introspection give immediate revocation but add a network call and a runtime dependency on the authorization server, so I'd use introspection for high-risk operations. In my project, tokens for external resource servers are JWTs and Django's own tokens are opaque, because Django validates them against its own database.

**En castellano:** JWT validado en local (con `typ`, `aud`, `exp`, `scope`) y vida corta; opaco con introspección para alto riesgo o revocación inmediata.
</details>

<details>
<summary>"A service calls another on behalf of a user. What do you do?" (Un servicio llama a otro en nombre de un usuario)</summary>

**In English:** If there's no user, like a scheduled job, the service uses its own identity with a narrow scope: a trusted subsystem, audited. If there is a user waiting, I use token exchange, RFC 8693, what Microsoft calls on-behalf-of: the service presents the user's token to the authorization server, authenticated as itself, and gets a new short-lived token for just the downstream service, with the user as subject and itself as the actor. The downstream authorizes with the user, can require that the actor is allowed, and audits both. Forwarding the user's token is the weakest option, and a user's token never goes into a queue: identity travels as data there.

**En castellano:** sin persona, *trusted subsystem*; con persona, *token exchange* (`sub` + `act`); nunca reenviar ni encolar *tokens* (123).
</details>

<details>
<summary>"How do you secure a message broker?" (¿Cómo aseguras un <i>broker</i>?)</summary>

**In English:** Never trust only the private network. Encrypt with TLS using your internal CA; authenticate every client with its own identity, never a shared or default user; and authorize with least privilege. In Kafka, that's SASL/SCRAM or mTLS with ACLs per principal on specific topics and consumer groups, and an admin user that only provisioning uses; topics are created by provisioning, not by consumers. In RabbitMQ, a user per process, a dedicated vhost, configure, write and read permissions limited to its own queues, and the user_id property, which the broker validates, so a consumer knows who published a message. Users, permissions and topology live as code.

**En castellano:** TLS, una identidad por servicio, mínimo privilegio (ACLs en Kafka; *vhost*, permisos y `user_id` en RabbitMQ), y todo como código (121, 122).
</details>

<details>
<summary>"What's the transactional outbox pattern, and why do you need it?" (¿Qué es el <i>transactional outbox</i>?)</summary>

**In English:** It solves the dual write problem: you need to save a change and publish a message, and you can't have a transaction across your database and the broker. If you publish after committing, a crash loses the message; if you publish before, a rollback leaves a message for a change that never happened. So you write the message into an outbox table in the same transaction as the change, and a separate relay publishes pending rows and marks them sent, using SELECT FOR UPDATE SKIP LOCKED so several relays don't collide. That gives at-least-once delivery, so consumers must be idempotent. The alternative to polling is change data capture with something like Debezium reading the database log. I also store the trace context in the outbox row, so the trace continues when the relay publishes.

**En castellano:** el mensaje en la misma transacción que el cambio, un *relay* que publica (*polling publisher* o CDC), *at-least-once*, y el `traceparent` en la fila.
</details>

<details>
<summary>"How do you handle duplicate messages?" (¿Cómo gestionas los mensajes duplicados?)</summary>

**In English:** Assume they will happen: Kafka, RabbitMQ and SQS all give at-least-once delivery, so a message can arrive twice but never zero times. The consumer must be idempotent. Either the operation is naturally idempotent, like a projection that only applies a version newer than the one it has, or you keep an inbox: you record the message or business ID, in my case the job ID, in the same transaction as the effect, and ignore anything already processed. For the report replies, the report's own state machine acts as the inbox: a reply for a job that's already done or for an older job is acknowledged and dropped.

**En castellano:** *at-least-once* siempre; consumidor idempotente (por versión o con *inbox* en la misma transacción); el estado del informe como *inbox*.
</details>

<details>
<summary>"What's a saga? Orchestration or choreography?" (¿Qué es una saga?)</summary>

**In English:** A saga is a business operation spanning several services without a distributed transaction: a sequence of local transactions where each step has a compensating action to undo it if a later step fails. With choreography, services react to each other's events and nobody is in charge, which is loosely coupled but hard to follow. With orchestration, a coordinator, often a process manager with explicit states and timeouts, tells each service what to do. My project doesn't have a multi-service write that needs compensation, and I wouldn't invent one, but the report generation uses a process manager: pending, requested, done or failed, with a sweeper that resends or fails timed-out jobs and notifies the user, which plays the role of compensation.

**En castellano:** transacciones locales + compensaciones; coreografía frente a orquestación; el *process manager* del informe con *timeout* (122).
</details>

<details>
<summary>"What do you do with messages that can never be processed?" (¿Qué haces con los mensajes que nunca se podrán procesar?)</summary>

**In English:** Move them aside so they don't block the rest: a dead letter queue. Transient failures are retried with increasing delays, using TTL queues and dead-letter exchanges in RabbitMQ, and a delivery limit on quorum queues stops infinite redeliveries. Messages that can't succeed, malformed, an unknown schema, a business rule that will never pass, go straight to the DLQ with the reason. A DLQ with anything in it raises an alert, because a message there won't fix itself, and there's a command to inspect and requeue once the cause is fixed. In Kafka my consumer parks poison events in its own topic and keeps going.

**En castellano:** reintentos con espera para lo transitorio, DLQ para lo imposible, alerta si hay algo y una orden para reencolar.
</details>

<details>
<summary>"Can't you just use Celery between services?" (¿Por qué no Celery entre servicios?)</summary>

**In English:** Celery is great inside one service, but between services it couples them: both need Celery, the same task names, compatible versions and the same serialization, so the consumer's code effectively leaks into the producer. Between services I send messages with their own versioned contract, described with AsyncAPI and checked with Pact message contracts, using a plain AMQP client. Then each service can change language, framework or version independently. In my project Celery still runs Django's internal background tasks.

**En castellano:** Celery acopla código, nombres, versiones y serialización; entre servicios, mensajes con contrato propio; Celery, dentro de un servicio.
</details>

<details>
<summary>"What is consumer-driven contract testing?" (¿Qué es el <i>consumer-driven contract testing</i>?)</summary>

**In English:** The consumer of an API or a message stream writes down, as an executable contract, what it sends and what it actually relies on in the response or message, with matchers for types and shapes. With Pact, the consumer's tests produce a contract file, and the provider verifies it against its real implementation: for HTTP, its real API with provider states; for messages, the real messages it produces. The provider learns before deploying whether it breaks a real consumer, and stays free to change anything nobody uses. For Protobuf I add buf breaking against the main branch. In a company, contracts go to a Pact Broker and each deploy asks can-i-deploy.

**En castellano:** el consumidor escribe lo que usa, el proveedor lo verifica; Pact HTTP y de mensajes, `buf breaking`, Pact Broker en empresa.
</details>

<details>
<summary>"How does distributed tracing follow a request across services, including queues?" (¿Cómo sigue una traza una petición entre servicios, también por colas?)</summary>

**In English:** Each service creates spans and propagates the trace context, the W3C traceparent header with the trace ID, the parent span ID and a sampled flag. Over HTTP and gRPC, instrumentation injects it into headers or metadata and the server extracts it. For messaging, the context goes into the message headers, and with a transactional outbox it has to be stored in the outbox row, because the relay publishes later from another process. Each publish gets its own producer span and the consumer's span is its child, so the trace shows the whole flow and a service graph can be built from the client-server and producer-consumer pairs. In my end-to-end tests I check that each path produces one trace with a single root and no orphan spans.

**En castellano:** `traceparent` inyectado y extraído; en mensajes, en las cabeceras y guardado en el *outbox*; un *span* por publicación; el E2E comprueba el árbol.
</details>

<details>
<summary>"What's the difference between a trace ID and a correlation ID?" (¿<i>Trace id</i> o <i>correlation id</i>?)</summary>

**In English:** A trace ID identifies one execution: a request, a task or a message and everything it caused. A correlation ID identifies a business operation that can span several executions: in my project a monthly report has a job ID that survives retries, a sweeper resending it minutes later and the reply arriving at the end, each of which may be a separate trace. Both go into every log line, in the same JSON fields across services, so I can jump from a log line to its trace, and search all the lines of one report across services.

**En castellano:** una ejecución frente a una operación de negocio; los dos en cada *log*, con los mismos campos en todos los servicios.
</details>

<details>
<summary>"What would you monitor and alert on for a set of microservices?" (¿Qué monitorizas y sobre qué alertas?)</summary>

**In English:** For each service and each path between services, the RED metrics: rate, errors and duration, measured on both the client and the server side, because errors the server never sees, like TLS failures or an open circuit breaker, only show up on the client. For resources, the USE method: utilization, saturation and errors, like queue depth, consumer lag, memory. I alert on symptoms, not causes: error rate above a threshold, latency percentiles, dead-lettered messages, data not arriving, a circuit breaker open for minutes, and any authentication failure between our own services, which is critical immediately. Causes like CPU go on dashboards for diagnosis. Each alert links to its runbook section.

**En castellano:** RED desde los dos lados, USE para los recursos, alertas de síntomas con su *runbook*; un 401 interno es crítico.
</details>

<details>
<summary>"Head sampling or tail sampling?" (¿<i>Head</i> o <i>tail sampling</i>?)</summary>

**In English:** Head sampling decides at the start of a trace, randomly, so if you keep ten percent you lose ninety percent of your errors, because you can't know at the start how a request will end. Tail sampling decides in the collector once the trace is complete, so you can keep all errors and slow traces plus a fraction of the rest. It costs memory, since the collector holds traces until it decides, and with several collectors you need to route all spans of a trace to the same one. Metrics shouldn't depend on sampling, and anything computed from traces, like a service graph, should be computed before sampling. Long asynchronous flows can exceed the decision window, which is one more reason to correlate with business IDs in logs.

**En castellano:** *head* pierde los errores; *tail* los guarda y cuesta memoria; métricas y *service graph* antes del muestreo.
</details>

<details>
<summary>"Where do you store tokens in a single-page application? What is a BFF?" (¿Dónde guardas los <i>tokens</i> en una SPA? ¿Qué es un BFF?)</summary>

**In English:** Never in localStorage. The common, valid compromise is a short-lived access token in memory and the refresh token in an HttpOnly, Secure, SameSite cookie scoped to the refresh path, rotated on use: an XSS can't steal the refresh token, though it can obtain access tokens while the page is open. The strictest option, which RFC 10017, the browser-based apps best current practice, strongly recommends for sensitive data, is a backend for frontend: a server on the same site acts as a confidential OAuth client, keeps the tokens server-side and gives the browser only an HttpOnly session cookie, proxying API calls with the token. An XSS can then only use the session while the page is open; it can't take anything away. The cost is server-side sessions, CSRF protection on every call, all traffic through the BFF, and hosting it on the same site. My project uses the first model, and I built a small BFF to compare.

**En castellano:** memoria + *cookie* `HttpOnly` (válido y habitual) frente a BFF (lo más estricto, RFC 10017): qué para, qué no y lo que cuesta.
</details>

<details>
<summary>"How do you test that several services work together?" (¿Cómo pruebas que varios servicios funcionan juntos?)</summary>

**In English:** A pyramid: thousands of unit tests per service, integration tests against the real neighbors, like a gRPC server on a random port with mTLS or real brokers in CI, contract tests for every interaction, and only a few end-to-end tests, one per critical path. My end-to-end suite starts the brokers and observability in Docker and the services as processes, with production security: mTLS, private_key_jwt, token exchange, broker users and ACLs. It checks each path's result and that its trace arrives complete. I'm explicit about what it doesn't cover: the images, the Docker network and memory limits, which a container-based profile running the same tests would add.

**En castellano:** la pirámide entre servicios, pocos E2E con la seguridad de producción, comprobando la traza, y lo que no cubren, dicho.
</details>

<details>
<summary>"How do you deploy several services and keep them running?" (¿Cómo despliegas y operas varios servicios?)</summary>

**In English:** Build each image once and promote the same artifact through environments. Each service gets only its own secrets, from a parameter store, under its own path, and its own memory limits. Deploy order matters the first time: certificates and secrets first, brokers with their users and permissions provisioned as code, then the services, then one-off registrations like the backend's OAuth client, then verification through the dashboards. Everything rotates without downtime in two or three deploys: keys by publishing the new public key first, certificates every ninety days with an alert at fourteen, broker passwords with two users per service. All of it is written in a runbook that alerts link to. And I measure memory before trusting the limits.

**En castellano:** *build once*, secretos y topes por servicio, el orden del primer despliegue, rotaciones sin cortes y un *runbook* enlazado desde las alertas.
</details>

<details>
<summary>"When would you split a service out of a monolith?" (¿Cuándo separas un servicio de un monolito?)</summary>

**In English:** Start with a well-structured monolith and split only with a concrete reason: very different scaling, like a CPU-heavy burst on the first of the month; system dependencies you want out of the main image; security isolation, like PDF rendering, a classic SSRF risk; a separate team or release cadence. Then use the strangler fig pattern: put the new service behind the same port, switch with a setting, compare in shadow mode, and remove the old path. And be honest about the cost: network failures, distributed identity, observability and end-to-end testing, which is most of what this part of my course is about. My project doesn't need microservices; I built them to learn them properly.

**En castellano:** monolito primero; separar con una razón concreta; *strangler fig*; y el coste dicho, con la honestidad de que Gastos no lo necesita (118).
</details>

<details>
<summary>"How do you make synchronous calls between services resilient?" (¿Cómo haces resistentes las llamadas síncronas?)</summary>

**In English:** A deadline on every call, propagated so downstream services don't work on requests nobody is waiting for; retries only for transient, idempotent failures, like gRPC UNAVAILABLE or HTTP 503, with backoff and jitter, never for client errors; a circuit breaker per destination so a dead service fails fast instead of making everyone wait for timeouts; a bulkhead so one slow dependency can't exhaust all workers; load shedding on the server, returning RESOURCE_EXHAUSTED instead of an infinite queue; and graceful degradation where possible, like a report that comes out without its statistics section. And I export the breaker state as a metric, because an open breaker fails silently.

**En castellano:** *deadline*, *retries* solo de lo transitorio, *circuit breaker*, *bulkhead*, *load shedding*, degradación, y el *breaker* como métrica.
</details>
