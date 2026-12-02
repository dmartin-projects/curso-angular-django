# 121 · Microservicios (IV): Kafka con identidad: SASL/SCRAM, TLS y ACLs

> **Parte 9 · Microservicios.** Se lee después del 120. El §0 del 118 es el mapa de la Parte; este módulo desarrolla su apartado "Un *broker* también necesita identidades" para Kafka, la fila Django → estadísticas del mapa (la del *pub/sub* de los módulos 85 y 89).
>
> **Objetivo:** que nadie se conecte a Kafka sin decir quién es, y que cada servicio solo pueda hacer lo suyo. El *broker* habla **solo SASL_SSL** (SASL, *Simple Authentication and Security Layer*, sobre TLS): TLS 1.3 con un certificado `kafka` de la CA interna del 120 y, dentro, **SCRAM-SHA-512** con **un usuario por servicio** (`gastos-relay`, `estadisticas` y, en desarrollo, `kafka-ui`). El *broker* nunca guarda las contraseñas, solo un *salted hash*. Un `StandardAuthorizer` con `allow.everyone.if.no.acl.found=false` aplica **ACLs** (*access control lists*) **de mínimo privilegio**: solo el *relay* escribe los eventos, solo estadísticas los lee (con su *consumer group*) y usa su DLQ (*dead letter queue*), y crear *topics* o ACLs es cosa del administrador. Los *listeners* internos de KRaft (el *broker* consigo mismo) van con **mTLS y solo en 127.0.0.1**. Los usuarios y las ACLs se aprovisionan **como código**, de forma declarativa e idempotente (`infra/kafka/aprovisionar.py`). Cada contraseña llega solo a su contenedor (`.env.relay`, `.env.kafka-admin`). Lo mismo en desarrollo, en el CI y en producción, con tests de ataque contra un *broker* de verdad que el CI no deja saltarse.
>
> **El código de referencia** está en los *commits* `121` (`76322bf`) y `121 ejercicios` (`21ceee7`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* se generan sobre ese repo, que también tiene las Partes 7 y 8 y los ejercicios de los módulos anteriores: si no hiciste alguno de esos ejercicios, alguna línea de contexto (`infra/aws/bloquear-imds.sh` en `desplegar-por-ssm.sh`, los *scopes* de los ejercicios del 119 en `Scope`) no estará en tu archivo. Lo que añades son las líneas con `+`.
>
> **Módulos que se aplican:** 64 (Docker), 66 (CI), 84 (métricas, alertas de Grafana y `METRICAS_GLOBALES`), 85 y 89 (Kafka, el *outbox* y su *relay*, el consumidor de estadísticas, su DLQ y `reconstruir`), 86 (SOPS, SSM, `desplegar-desde-ssm.sh` y el *runbook*), 92b (el *topic* `gastos.sesiones`), 119 (el *authorization server* y el cliente de servicio, en el ejercicio 1) y 120 (la CA interna, `crear.py`, los secretos por servicio y la métrica de caducidad).
>
> **Documentación oficial:** [Kafka: *Security*](https://kafka.apache.org/documentation/#security) (*listeners*, SSL, [SASL/SCRAM](https://kafka.apache.org/documentation/#security_sasl_scram), [SASL/OAUTHBEARER](https://kafka.apache.org/documentation/#security_sasl_oauthbearer) y [*Authorization and ACLs*](https://kafka.apache.org/documentation/#security_authz)) · [Kafka: cuotas](https://kafka.apache.org/documentation/#design_quotas) · [RFC 5802: SCRAM](https://www.rfc-editor.org/rfc/rfc5802) · [RFC 7677: SCRAM-SHA-256](https://www.rfc-editor.org/rfc/rfc7677) · [RFC 7628: SASL OAUTHBEARER](https://www.rfc-editor.org/rfc/rfc7628) · [KIP-900: SCRAM al formatear en KRaft](https://cwiki.apache.org/confluence/display/KAFKA/KIP-900%3A+KRaft+kafka-storage.sh+API+additions+to+support+SCRAM+for+Kafka+Brokers) · [KIP-679: el productor idempotente por defecto](https://cwiki.apache.org/confluence/display/KAFKA/KIP-679%3A+Producer+will+enable+the+strongest+delivery+guarantee+by+default) · [KIP-768: OAUTHBEARER con OIDC](https://cwiki.apache.org/confluence/display/KAFKA/KIP-768%3A+Extend+SASL%2FOAUTHBEARER+with+Support+for+OIDC) · [librdkafka: configuración](https://github.com/confluentinc/librdkafka/blob/master/CONFIGURATION.md) · [confluent-kafka para Python: `AdminClient`](https://docs.confluent.io/platform/current/clients/confluent-kafka-python/html/index.html) · [La imagen `apache/kafka`](https://hub.docker.com/r/apache/kafka) · [Amazon MSK: SASL/SCRAM con Secrets Manager](https://docs.aws.amazon.com/msk/latest/developerguide/msk-password.html) · [Amazon MSK: control de acceso con IAM](https://docs.aws.amazon.com/msk/latest/developerguide/iam-access-control.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos quince minutos: es la respuesta a "*How do you secure a Kafka cluster?*" y a "*What's the difference between authentication and authorization in Kafka?*", dos preguntas que salen en cuanto dices en una entrevista que has trabajado con Kafka.

### El problema, con un ejemplo que ya conoces

Desde el 85, Django publica sus eventos en Kafka con el *transactional outbox* y su *relay*, y estadísticas los consume para mantener su *projection*. El *broker* habla `PLAINTEXT`: sin TLS y sin autenticación. Lo protege una sola cosa, que está en la red privada de Docker y no se publica. En producción, esa red (`default`) la comparten, entre otros, `web`, los *workers*, `beat`, el *relay*, los tres procesos de estadísticas y el maquetador. Cualquiera de ellos que caiga en malas manos (el maquetador convierte HTML en PDF, el clásico de SSRF) llega a `kafka:9092`, y desde ahí puede:

- **Publicar un evento falso.** Un `movimiento.creado` inventado en `gastos.movimientos`: estadísticas lo aplica, porque se fía del *topic*, y el panel de un hogar enseña gastos que nadie hizo. La garantía del *outbox* ("un evento si y solo si se guardó el cambio") no sirve de nada si cualquiera puede escribir en el *topic*.
- **Leerlo todo.** Los *topics* de movimientos y membresías son compactados: guardan el último estado de **todos** los movimientos y membresías de todos los hogares, con importes y descripciones.
- **Romper cosas.** Borrar un *topic* o el *consumer group* de estadísticas, o crear *topics* nuevos.
- **Y todo en claro.** Quien pueda escuchar la red (el *ARP spoofing* del 120) lee los eventos al pasar.

El 85 eligió `PLAINTEXT` en una red privada de una sola máquina, y su tabla "Qué cambiaría en una empresa" ya apuntaba el paso siguiente: TLS, SASL y ACLs por *topic* y *consumer group*. La Parte 9 lo decidió para Gastos (§0 del 118): **todo con autenticación; nada se fía solo de la red**. La red dice quién puede **llegar**; este módulo dice **quién es** cada uno y **qué puede hacer**.

Cada pieza de este módulo responde a una pregunta:

- **¿Cómo sabe el cliente que habla con el *broker* de verdad, y que nadie lee el tráfico?** Con **TLS**: el *broker* presenta un certificado `kafka` de la CA interna del 120 (§2).
- **¿Cómo demuestra cada servicio quién es, sin enviar su contraseña?** Con **SASL/SCRAM-SHA-512**, dentro de ese TLS (§2, §4).
- **¿Qué puede hacer cada uno?** Lo que digan sus **ACLs**, y nada sin una ACL: **un usuario por servicio**, con lo mínimo (§3).
- **¿Quién crea los usuarios y las ACLs, y qué impide que se desvíen?** `aprovisionar.py`, **declarativo e idempotente**: deja el *broker* como dice el catálogo, y lo que sobra lo borra (§3).
- **¿Y el *broker* consigo mismo?** Con **mTLS y solo en 127.0.0.1** (§2).
- **¿Cómo llega cada contraseña solo a su contenedor?** Un `.env` por servicio, como en el 120: `.env.relay`, `.env.kafka`, `.env.kafka-admin` (§5).
- **¿Cómo se sabe que funciona?** Con **tests de ataque contra un *broker* de verdad**, que el CI no deja saltarse (`KAFKA_EXIGIR=1`, §6 y §7).

### Autenticación y autorización: dos preguntas, dos momentos

| | ***Authentication*** | ***Authorization*** |
|---|---|---|
| La pregunta | ¿Quién eres? | ¿Puedes hacer **esto**? |
| Cuándo | **Una vez**, al abrir la conexión (el *handshake* de SASL, o el de TLS con mTLS) | **En cada petición**: `Produce`, `Fetch`, `JoinGroup`, `CreateTopics`… |
| La pieza de Kafka | El *listener*, su `security.protocol` y el mecanismo SASL | El *authorizer* (`StandardAuthorizer` en KRaft) y las ACLs |
| El resultado | Un ***principal***: `User:gastos-relay` | ALLOW o DENY, para ese *principal*, ese recurso y esa operación |
| Si falla | `_AUTHENTICATION` (un código de librdkafka: los que empiezan por `_` los pone el cliente, no el *broker*): no hay conexión | `TOPIC_AUTHORIZATION_FAILED`, `GROUP_AUTHORIZATION_FAILED`… La conexión sigue abierta; esa petición no se hace |
| En Gastos | SCRAM-SHA-512 para los clientes; mTLS para el *broker* consigo mismo | Las ACLs del catálogo de `aprovisionar.py` |

**Que las ACLs se comprueben en cada petición tiene consecuencias.** Borrar una ACL corta al momento lo que ese usuario hace, también por conexiones ya abiertas. Cambiar su contraseña, en cambio, solo afecta a las conexiones **nuevas**: las abiertas ya se autenticaron. El ejercicio 2 se apoya en esa diferencia para rotar contraseñas sin cortes.

### La idea en una imagen: SCRAM sobre TLS

![Secuencia de SCRAM-SHA-512 sobre TLS entre el relay y el broker: primero TLS 1.3, donde el broker presenta su certificado kafka y el relay comprueba la CA y el nombre; después client-first con el usuario y un nonce, server-first con los dos nonces, la sal y 8192 iteraciones; el cliente calcula SaltedPassword, ClientKey, StoredKey y ClientProof sin enviar la contraseña; client-final con la prueba; el broker la comprueba con lo que guarda (sal, iteraciones, StoredKey y ServerKey); server-final con la firma del broker; y en cada petición, el StandardAuthorizer mira las ACLs](img/121-scram.svg)

**SCRAM** (*Salted Challenge Response Authentication Mechanism*, RFC 5802) es un mecanismo de **SASL** (*Simple Authentication and Security Layer*, el marco de Kafka para enchufar mecanismos de autenticación). Es un ***challenge-response***: el cliente demuestra que **sabe** la contraseña sin enviarla.

- **El *broker* no guarda la contraseña.** Por cada usuario guarda cuatro cosas: una **sal** aleatoria (*salt*), el número de **iteraciones**, `StoredKey` y `ServerKey`. Las dos claves se derivan de la contraseña con PBKDF2 (*Password-Based Key Derivation Function 2*: la contraseña y la sal, pasadas 8192 veces por HMAC-SHA-512) y un *hash* más, y no se puede volver atrás. `kafka-configs --describe` solo enseña `SCRAM-SHA-512=iterations=8192` (§5.5).
- **Con lo que guarda el *broker* no se entra.** Para entrar hay que mandar `ClientProof`, que se calcula con `ClientKey`, y `ClientKey` solo sale de la contraseña. El *broker* guarda `StoredKey = SHA-512(ClientKey)`: le basta para **comprobar** la prueba, pero no sirve para **fabricarla**. Quien robe los metadatos del *broker* no puede hacerse pasar por `gastos-relay`.
- **La prueba solo vale una vez.** Lleva los dos *nonces* (uno del cliente, otro del *broker*), así que capturarla y repetirla en otra conexión no sirve.
- **Es mutua.** En el último mensaje, el *broker* demuestra con `ServerKey` que tiene la credencial de ese usuario: un *broker* falso no podría.
- **Después, la autorización.** Con la conexión autenticada, cada petición lleva el *principal* `User:gastos-relay`, y el `StandardAuthorizer` busca una ACL que la permita.

Una analogía: en la puerta de un club, el portero no tiene apuntada tu contraseña, sino una **huella** de ella; te hace una pregunta distinta cada noche (el *nonce*) y tu respuesta solo sirve para esa noche. Pero entrar no te da todas las salas: la lista de qué sala puede abrir cada socio (las ACLs) se mira **en cada puerta**.

**Por qué SHA-512.** Kafka admite SCRAM-SHA-256 y SCRAM-SHA-512: el mismo protocolo con distinto *hash*. SHA-512 da más margen por el mismo coste práctico, porque el cálculo caro (las 8192 vueltas) solo se hace una vez por conexión, y es el único que admite Amazon MSK (*Managed Streaming for Apache Kafka*), así que la misma configuración vale en el servicio gestionado. Las **iteraciones** encarecen probar contraseñas a quien consiga una sal y una `StoredKey`: Kafka acepta entre 4096 y 16384, y Gastos usa 8192.

**Por qué siempre sobre TLS.** SCRAM autentica, pero **no cifra nada**:

- Después del *handshake*, los eventos viajarían en claro.
- Quien capture el intercambio tiene la sal, las iteraciones, los *nonces* y la prueba: puede probar contraseñas sin conexión (un ataque de diccionario; con 32 caracteres aleatorios no tiene nada que hacer, pero la regla es general).
- Kafka no usa *channel binding* (las variantes `-PLUS` de SCRAM, que atan la autenticación a la conexión TLS). Sin TLS, alguien en medio puede dejar pasar el intercambio entre el cliente y el *broker*, y quedarse después con la conexión ya autenticada.

Con TLS, además, **el cliente comprueba al *broker* antes de mandar nada**: su certificado, firmado por **nuestra** CA y con el nombre `kafka` en el SAN. La documentación de Kafka lo dice sin rodeos: SCRAM, solo con TLS.

### Los *listeners* y `security.protocol`

Un ***listener*** es una puerta del *broker*: un nombre, un puerto y un protocolo de seguridad (`listener.security.protocol.map`). Cada *listener* tiene, además, su propia configuración (`listener.name.<nombre>.…`): qué mecanismos SASL acepta, si exige certificado de cliente. El cliente elige su lado con `security.protocol`:

| `security.protocol` | ¿Cifrado (TLS)? | ¿Quién es el cliente? | En Gastos |
|---|---|---|---|
| `PLAINTEXT` | No | Nadie (`User:ANONYMOUS`) | En ningún *listener* |
| `SSL` | Sí | Nadie, o el certificado del cliente si el *listener* exige mTLS (`ssl.client.auth=required`) | `BROKER` y `CONTROLLER`, con mTLS |
| `SASL_PLAINTEXT` | No | SASL, con la autenticación en claro | En ningún *listener* |
| **`SASL_SSL`** | **Sí** | **SASL dentro de TLS** | **`INTERNA`** (y `EXTERNA` en desarrollo) |

![Los listeners del broker en producción: el relay, estadísticas, kafka-admin y Beat llegan a INTERNA :9092 (SASL_SSL, TLS 1.3 con el certificado kafka y SCRAM-SHA-512); EXTERNA solo existe en desarrollo; el proceso de Kafka con su StandardAuthorizer; BROKER 127.0.0.1:9094 y CONTROLLER 127.0.0.1:9093 con mTLS, para el broker consigo mismo, el healthcheck y operador.properties; extra_hosts resuelve kafka a 127.0.0.1 dentro del contenedor; desde otro contenedor, 9093 y 9094 dan Connection refused](img/121-listeners.svg)

- **Los clientes, por `INTERNA`**, con `SASL_SSL`. Es la única puerta que ve la red de Docker. En desarrollo hay otra, `EXTERNA`, con la misma seguridad, para los procesos que corren en tu equipo.
- **Del DN (*distinguished name*) del certificado al *principal***: `ssl.principal.mapping.rules` convierte `CN=kafka,O=Gastos` en `User:kafka`. Con SASL, el *principal* es el usuario; con mTLS, sale del certificado.
- **El nombre se comprueba también dentro del contenedor.** El *broker* se conecta a sí mismo como `kafka:9093` y `kafka:9094`, y `extra_hosts` hace que `kafka` sea 127.0.0.1 ahí dentro. Así el certificado de producción (SAN `kafka`, sin `localhost`, como decidió el 120) pasa la verificación del nombre igual que desde fuera.

### KRaft: por qué el *broker* habla consigo mismo con mTLS

En KRaft (Kafka sin ZooKeeper), el propio Kafka guarda los metadatos del clúster en un *log* que sirve el ***controller***: los *topics*, las ACLs y **también las credenciales SCRAM**. Un *broker*, al arrancar, se conecta a su *controller* para registrarse. En Gastos, un solo nodo es *broker* y *controller* a la vez, pero esa conexión existe igual, y hay dos *listeners* para ella: `CONTROLLER` y `BROKER` (el que usarían las réplicas con más nodos, y el que usan el *healthcheck* y las herramientas de operación).

- **¿Por qué no SCRAM?** Los *controllers* no pueden autenticarse entre sí con SCRAM: las credenciales viven en los metadatos que sirven ellos mismos. Un *broker* sí podría entrar en el *controller* con SCRAM si su credencial se crea al formatear (KIP-900; un KIP, *Kafka Improvement Proposal*, es una propuesta de cambio de Kafka), pero sería **otro secreto** que guardar y rotar. Con **mTLS** y el certificado que el *broker* ya tiene, no hace falta ninguno.
- **¿Por qué solo en 127.0.0.1?** El *broker* es *super user* en esos dos *listeners* (lo siguiente). Escuchando solo en el *loopback* del contenedor, nadie más llega a ellos: desde otro contenedor, `kafka:9093` y `kafka:9094` dan `Connection refused` (§5.5).
- **El certificado del *broker* es de servidor y de cliente** (EKU `serverAuth` y `clientAuth`). El 120 daba a cada servicio un solo papel, y aquí no es "por si acaso": el *broker* es servidor para sus clientes **y** cliente de su propio *controller*, y Java comprueba el EKU en los dos lados.

### Las ACLs: *principal*, recurso, operación

Una **ACL** dice: "**este *principal*** puede (ALLOW) o no puede (DENY) hacer **esta operación** sobre **este recurso**, desde este *host*".

| Parte | Valores | En Gastos |
|---|---|---|
| ***Principal*** | `User:<nombre>` (el usuario SASL o lo que salga del certificado) | `User:gastos-relay`, `User:estadisticas`, `User:kafka-ui` |
| **Recurso** | `Topic`, `Group` (un *consumer group*), `Cluster`, `TransactionalId`… con un nombre y un patrón: `LITERAL` (ese nombre, o `*` para todos) o `PREFIXED` (todo lo que empiece así) | Siempre `LITERAL`: cada *topic* y cada grupo, por su nombre |
| **Operación** | `Read`, `Write`, `Describe`, `Create`, `Delete`, `Alter`, `DescribeConfigs`, `AlterConfigs`, `ClusterAction`, `IdempotentWrite`, `All` | Las justas para cada uno (la tabla de abajo) |
| **Permiso** | `Allow` o `Deny` (un DENY gana a cualquier ALLOW) | Solo ALLOW: lo que no se permite ya está prohibido |
| ***Host*** | Una IP, o `*` | `*`: en Docker las IP cambian; la identidad es el usuario |

Algunas operaciones implican otras: `Read`, `Write` y `Delete` dan `Describe`, y `AlterConfigs` da `DescribeConfigs`. Consumir pide **dos** permisos: `Read` sobre el *topic* y `Read` sobre el *consumer group* (para unirse a él y confirmar *offsets*).

Un patrón `PREFIXED` como `gastos.` sería cómodo, porque el *relay* podría escribir en cualquier *topic* nuevo de eventos sin tocar las ACLs. Por eso mismo no se usa: un *topic* nuevo con ese prefijo, sea cual sea, quedaría abierto al *relay* sin que nadie lo decidiera. Con `LITERAL`, cada permiso es explícito.

**Tres ajustes del *broker* lo cierran todo:**

- **`authorizer.class.name=…StandardAuthorizer`**: el *authorizer* de KRaft, que lee las ACLs de los metadatos.
- **`allow.everyone.if.no.acl.found=false`**: si un recurso **no tiene ninguna ACL**, nadie (salvo los *super users*) puede usarlo. Es el valor por defecto, y en Gastos va **explícito**: quitarlo tiene que verse en una revisión. Con `true`, un *topic* sin ACLs queda abierto a **cualquier usuario autenticado**. El Pruébalo lo enseña con un cambio de una línea.
- **`super.users=User:admin;User:kafka`**: los que no pasan por las ACLs. `admin` crea *topics*, usuarios y ACLs, y el único que se conecta con él es el contenedor `kafka-admin` de cada despliegue (el *broker* recibe su contraseña solo para crearlo al formatear). **`kafka` es el propio *broker***, y tiene que serlo: sus peticiones a su *controller* también pasan por el *authorizer*, y mientras el nodo arranca, antes de haber cargado las ACLs de los metadatos, `StandardAuthorizer` solo deja pasar a los *super users*. Solo es `kafka` quien tiene la clave de su certificado, y solo por 127.0.0.1.

### Mínimo privilegio: quién puede qué

![Matriz de ACLs: gastos-relay escribe y describe los tres topics de eventos y nada más; estadisticas lee los eventos, lee, escribe y describe su DLQ, lee y borra su grupo y lee el de reintentos; kafka-ui (solo desarrollo) lee y describe todo sin escribir; admin y kafka son super users (kafka solo por 127.0.0.1); cualquier otro usuario autenticado no puede nada; y web, worker y beat no tienen usuario de Kafka](img/121-acls.svg)

| *Principal* | Recurso | Operaciones | Por qué |
|---|---|---|---|
| `User:gastos-relay` | *Topics* `gastos.movimientos`, `gastos.membresias`, `gastos.sesiones` | `WRITE`, `DESCRIBE` | Publicar los eventos del *outbox*. Ni leerlos, ni crear *topics*, ni tocar la DLQ de estadísticas |
| `User:estadisticas` | Los tres *topics* de eventos | `READ`, `DESCRIBE` | Consumirlos |
| `User:estadisticas` | *Topic* `estadisticas.aparcados` | `READ`, `WRITE`, `DESCRIBE` | Aparcar un mensaje venenoso (`WRITE`) y reintentar los aparcados (`READ`, el ejercicio 1 del 89). Crearlo no: lo crea `crear_topics`, y el consumidor solo comprueba que existe |
| `User:estadisticas` | *Group* `estadisticas` | `READ`, `DELETE` | Consumir y confirmar *offsets*; `DELETE` porque `python -m estadisticas.reconstruir` borra el grupo para volver a leer desde el principio |
| `User:estadisticas` | *Group* `estadisticas-reintentos` | `READ` | El de `python -m estadisticas.reintentar` |
| `User:kafka-ui` (solo en desarrollo) | *Topics* `*` · grupos `*` · el clúster | *Topics*: `READ`, `DESCRIBE`, `DESCRIBE_CONFIGS` · grupos: `DESCRIBE` · clúster: `DESCRIBE`, `DESCRIBE_CONFIGS` | Ver *topics*, mensajes y grupos; nunca escribir, crear ni borrar |
| `User:admin` | — | *Super user* | Solo se conecta con él el contenedor `kafka-admin` (usuarios, ACLs y *topics*, en cada despliegue) |

**Sin `IdempotentWrite`.** El productor del *relay* es idempotente (`enable.idempotence`, módulo 85), y eso pide al *broker* un *producer id* (`InitProducerId`). Hasta Kafka 3.0, esa petición pedía `IdempotentWrite` sobre **el clúster**. Desde 3.0 (KIP-679) basta `WRITE` en cualquier *topic*, e `IdempotentWrite` está obsoleto. Un permiso sobre el clúster es más amplio que tres *topics*, así que el catálogo no lo da. Un test lo prueba: el *relay* publica con idempotencia y sin ningún permiso de clúster (§7.1).

**Un usuario por servicio lógico, no por proceso.** La API, el *listener* interno del 120 (`estadisticas-interno`), el consumidor y los comandos de estadísticas son el mismo servicio, con el mismo código y el mismo equipo: los cuatro son `User:estadisticas` (`estadisticas-interno` no usa Kafka, pero comparte su `.env.estadisticas`). En Django, en cambio, el reparto es por proceso: **el *relay* es el único con credenciales** (`.env.relay`). `web`, los *workers* y `beat` no tienen ninguna, así que **nada de Django puede escribir eventos saltándose el *outbox***. `crear_topics` es el administrador, y solo existe en el contenedor `kafka-admin`.

### Usuarios y ACLs como código

Alguien tiene que crear los usuarios SCRAM y las ACLs. La forma de la documentación son las herramientas de línea de órdenes: `kafka-configs.sh --alter --add-config 'SCRAM-SHA-512=[password=…]'` y `kafka-acls.sh --add …`. Gastos usa un *script* de Python, `infra/kafka/aprovisionar.py`, con un **catálogo** (quién es quién y qué puede) y dos órdenes, `aplicar` y `comprobar`:

| | `kafka-configs.sh` + `kafka-acls.sh` | **`aprovisionar.py`** |
|---|---|---|
| Qué hace | Lo que le dices, orden a orden: añadir esta ACL, quitar aquella | **Lee el estado y aplica la diferencia** con el catálogo: crea lo que falta y **borra lo que sobra** |
| Repetirlo | Depende de la orden | **Idempotente**: la segunda vez, "Nada que cambiar" |
| Una ACL puesta a mano | Se queda para siempre | Desaparece en el siguiente despliegue (`comprobar` la enseña antes, con código de salida 1) |
| Las contraseñas | En la línea de órdenes: las ve `ps` y quedan en el historial | Por el entorno, y nunca en la salida |
| Los tests | Otra cosa distinta | **Importan el mismo catálogo**: las ACLs que se prueban son las que se despliegan |
| Coste | Una JVM por orden | La misma biblioteca que el *relay* y estadísticas (confluent-kafka, sobre librdkafka) |

Es la idea de Terraform aplicada a Kafka: **declarar el estado deseado** y dejar que una herramienta lo alcance. En el despliegue, el contenedor `kafka-admin` ejecuta `aprovisionar.py aplicar` y después `crear_topics`.

### Las alternativas: SCRAM, mTLS, OAUTHBEARER o IAM

| | **SASL/SCRAM sobre TLS** (Gastos) | **mTLS** (certificado de cliente) | **SASL/OAUTHBEARER** | **IAM** (Amazon MSK) |
|---|---|---|---|---|
| La identidad | Usuario y contraseña; el *broker* guarda un *salted hash* | El DN del certificado (`ssl.principal.mapping.rules`) | Un JWT de un *authorization server*; el *principal* es su `sub` | El rol de IAM de quien conecta |
| Quién la comprueba | El *broker*, con sus metadatos | El *broker*, con su *truststore* | El *broker*, con el JWKS del emisor (KIP-768: firma, `iss`, `aud`, `exp`) | MSK, con la firma de AWS |
| La autorización | ACLs de Kafka | ACLs de Kafka | ACLs de Kafka | **Políticas de IAM** (`kafka-cluster:WriteData`…); las ACLs de Kafka no se aplican a esas identidades |
| Rotar | Cambiar la credencial (al instante para las conexiones nuevas; sin cortes, el ejercicio 2) | Volver a emitir y desplegar certificados | La rotación de claves del emisor; en Kafka no hay secretos | La de AWS: credenciales temporales del rol |
| Con librdkafka | Directo | Directo | `oauth_cb` (un *callback* que da el *token*) | Un firmador de AWS que fabrica el *token* y se lo da por OAUTHBEARER |
| **Cuándo** | **Lo más común** con un Kafka propio, y en MSK con Secrets Manager. Pocos servicios, fácil de razonar | Ya tienes una PKI con rotación automática (cert-manager, una *service mesh*), y nada de contraseñas | Ya tienes un *identity provider* central (Keycloak, Okta, Entra ID) y quieres **una identidad para HTTP y Kafka**, con *tokens* de minutos | En AWS, con MSK y roles por tarea: sin ningún secreto |
| En Gastos | Los clientes | El *broker* consigo mismo | El ejercicio 1, con el *authorization server* del 119 | Como alternativa gestionada (§11) |

### Pruébalo: SCRAM, ACLs y lo que pasa sin ellos

Un *broker* KRaft de verdad (la imagen `apache/kafka:4.3.2` en Docker), con una CA y un certificado de usar y tirar, SASL_SSL para los clientes y mTLS para el *controller*. Como `admin`, el *script* crea el *topic* `pruebas`, el usuario `relay` con `WRITE` en él y el usuario `curioso` sin ninguna ACL. Después, cinco intentos de producir en `pruebas`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/121-kafka/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. Lleva sus dependencias en la cabecera (PEP 723), así que `uv run` las instala solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00). **Ejecútalo en una terminal del Mac, no en la de VS Code**: el *script* lanza `docker run`, y el contenedor de desarrollo no lleva Docker dentro (módulo 00). Además, el directorio temporal que monta en el *broker* y el puerto `127.0.0.1:29092` son los del equipo donde corre Docker. En el Mac ya tienes `uv` desde el 120 (`subir-certificados.sh`). Arranca el contenedor `pruebalo-121` y lo borra al terminar. La primera vez descarga la imagen de Kafka (unos 240 MB) y la JVM tarda unos segundos en arrancar.

```bash
uv run pruebalo.py
```

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["confluent-kafka==2.16.0", "cryptography>=46"]
# ///
"""Pruébalo del módulo 121: Kafka con SASL_SSL, SCRAM-SHA-512 y ACLs, en un solo archivo.

    uv run pruebalo.py          # necesita Docker (arranca apache/kafka:4.3.2 y lo borra al terminar)

1. Una CA de usar y tirar y el certificado del broker (CN=kafka, SAN localhost).
2. Un broker KRaft: clientes por SASL_SSL en localhost:29092; el controller, con mTLS por 127.0.0.1. El usuario `admin`
   (super user) se crea al formatear (--add-scram); nada se permite sin una ACL.
3. Como admin: el topic `pruebas`, el usuario `relay` con WRITE en él y el usuario `curioso` sin ninguna ACL.
4. Cinco intentos de producir en `pruebas`.
"""

import datetime as dt
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

from confluent_kafka import KafkaError, KafkaException, Producer
from confluent_kafka.admin import (
    AclBinding,
    AclOperation,
    AclPermissionType,
    AdminClient,
    NewTopic,
    ResourcePatternType,
    ResourceType,
    ScramCredentialInfo,
    ScramMechanism,
    UserScramCredentialUpsertion,
)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PUERTO, NOMBRE = 29092, "pruebalo-121"


def certificados(d: Path) -> None:
    ahora = dt.datetime.now(dt.UTC)
    ca_clave, clave = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA del Pruébalo")])
    ca = (
        x509.CertificateBuilder().subject_name(ca_nombre).issuer_name(ca_nombre).public_key(ca_clave.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(ahora).not_valid_after(ahora + dt.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_clave.public_key()), critical=False)
        .sign(ca_clave, hashes.SHA256())
    )  # fmt: skip
    broker = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Gastos"), x509.NameAttribute(NameOID.COMMON_NAME, "kafka")]))
        .issuer_name(ca_nombre).public_key(clave.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(ahora).not_valid_after(ahora + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("kafka"), x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_clave.public_key()), critical=False)
        .sign(ca_clave, hashes.SHA256())
    )  # fmt: skip
    pem = serialization.Encoding.PEM
    (d / "ca.crt").write_bytes(ca.public_bytes(pem))
    llave = clave.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    (d / "keystore.pem").write_bytes(llave + broker.public_bytes(pem))  # clave PKCS#8 + certificado: el PEM de Kafka
    for f in d.iterdir():
        f.chmod(0o644)


def arrancar(d: Path, admin: str) -> None:
    jaas = "org.apache.kafka.common.security.scram.ScramLoginModule required;"
    entorno = {
        "KAFKA_NODE_ID": "1", "KAFKA_PROCESS_ROLES": "broker,controller", "CLUSTER_ID": "5L6g3nShT-eMCtK--X86sw",
        "KAFKA_CONTROLLER_QUORUM_VOTERS": "1@kafka:9093", "KAFKA_CONTROLLER_LISTENER_NAMES": "CONTROLLER",
        "KAFKA_LISTENERS": "CLIENTES://:9092,BROKER://127.0.0.1:9094,CONTROLLER://127.0.0.1:9093",
        "KAFKA_ADVERTISED_LISTENERS": f"CLIENTES://localhost:{PUERTO},BROKER://kafka:9094",
        "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": "CLIENTES:SASL_SSL,BROKER:SSL,CONTROLLER:SSL",
        "KAFKA_INTER_BROKER_LISTENER_NAME": "BROKER", "KAFKA_SASL_ENABLED_MECHANISMS": "SCRAM-SHA-512",
        "KAFKA_LISTENER_NAME_CLIENTES_SCRAM___SHA___512_SASL_JAAS_CONFIG": jaas,
        "KAFKA_LISTENER_NAME_BROKER_SSL_CLIENT_AUTH": "required", "KAFKA_LISTENER_NAME_CONTROLLER_SSL_CLIENT_AUTH": "required",
        "KAFKA_SSL_PRINCIPAL_MAPPING_RULES": "RULE:^CN=([a-z0-9-]+),O=Gastos$/$1/,DEFAULT",
        "KAFKA_SSL_KEYSTORE_TYPE": "PEM", "KAFKA_SSL_KEYSTORE_LOCATION": "/run/tls/keystore.pem",
        "KAFKA_SSL_TRUSTSTORE_TYPE": "PEM", "KAFKA_SSL_TRUSTSTORE_LOCATION": "/run/tls/ca.crt",
        "KAFKA_SSL_ENABLED_PROTOCOLS": "TLSv1.3", "KAFKA_SSL_ENDPOINT_IDENTIFICATION_ALGORITHM": "https",
        "KAFKA_AUTHORIZER_CLASS_NAME": "org.apache.kafka.metadata.authorizer.StandardAuthorizer",
        "KAFKA_ALLOW_EVERYONE_IF_NO_ACL_FOUND": "false", "KAFKA_SUPER_USERS": "User:admin;User:kafka",
        "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": "1", "KAFKA_LOG_DIRS": "/tmp/datos", "KAFKA_HEAP_OPTS": "-Xmx384m",
    }  # fmt: skip
    minimo = "\n".join(
        f"{k.removeprefix('KAFKA_').lower().replace('_', '.')}={entorno[k]}"
        for k in ("KAFKA_PROCESS_ROLES", "KAFKA_NODE_ID", "KAFKA_CONTROLLER_QUORUM_VOTERS",
                  "KAFKA_CONTROLLER_LISTENER_NAMES", "KAFKA_LISTENERS", "KAFKA_LOG_DIRS")
    )  # fmt: skip
    # Formatear con el admin (KIP-900) y arrancar con el entrypoint de la imagen
    orden = (
        f"printf '%s\\n' '{minimo}' 'listener.security.protocol.map=CLIENTES:SASL_SSL,BROKER:SSL,CONTROLLER:SSL'"
        " 'inter.broker.listener.name=BROKER' > /tmp/minimo.properties && "
        "/opt/kafka/bin/kafka-storage.sh format --cluster-id $CLUSTER_ID --config /tmp/minimo.properties "
        f"--add-scram 'SCRAM-SHA-512=[name=admin,password={admin}]' >/dev/null && exec /etc/kafka/docker/run"
    )
    entorno_args = [x for k, v in entorno.items() for x in ("-e", f"{k}={v}")]
    subprocess.run(["docker", "rm", "-f", NOMBRE], capture_output=True)
    subprocess.run(
        ["docker", "run", "-d", "--name", NOMBRE, "-p", f"127.0.0.1:{PUERTO}:9092", "--add-host", "kafka:127.0.0.1",
         "-v", f"{d}:/run/tls:ro", *entorno_args, "--entrypoint", "bash", "apache/kafka:4.3.2", "-c", orden],
        check=True, capture_output=True,
    )  # fmt: skip


def cliente(ca: Path, usuario: str | None, contrasena: str | None, protocolo: str = "SASL_SSL") -> dict:
    c = {"bootstrap.servers": f"localhost:{PUERTO}", "security.protocol": protocolo, "log_level": 0}
    if protocolo != "PLAINTEXT":
        c |= {"ssl.ca.location": str(ca), "ssl.endpoint.identification.algorithm": "https"}
    if usuario:
        c |= {"sasl.mechanism": "SCRAM-SHA-512", "sasl.username": usuario, "sasl.password": contrasena}
    return c


def producir(config: dict) -> str:
    errores, entregas = [], []
    p = Producer({**config, "error_cb": errores.append, "delivery.timeout.ms": 8000})
    p.produce("pruebas", value=b"hola", on_delivery=lambda e, m: entregas.append(e))
    p.flush(10)
    p.poll(0.5)
    if entregas and entregas[0] is None:
        return "entregado"
    # (sin ==: KafkaError == None deja una excepción pendiente en confluent-kafka 2.16)
    # La causa: el error de la conexión si lo hubo (la entrega solo dice "timed out"); si no, el de la entrega
    e = errores[0] if errores else (entregas[0] if entregas else None)
    if e is None:
        return "sin respuesta"
    return e.str().split("/bootstrap: ")[-1][:150]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        d.chmod(0o755)
        certificados(d)
        claves = {u: secrets.token_urlsafe(24) for u in ("admin", "relay", "curioso")}
        arrancar(d, claves["admin"])
        try:
            admin_cfg = cliente(d / "ca.crt", "admin", claves["admin"])
            admin, limite = AdminClient(admin_cfg), time.monotonic() + 90
            while True:  # el arranque de la JVM
                try:
                    admin.list_topics(timeout=3)
                    break
                except KafkaException:
                    if time.monotonic() > limite:
                        raise
            admin.create_topics([NewTopic("pruebas", 1, 1)])["pruebas"].result()
            info = ScramCredentialInfo(ScramMechanism.SCRAM_SHA_512, 8192)
            for f in admin.alter_user_scram_credentials(
                [UserScramCredentialUpsertion(u, info, claves[u].encode()) for u in ("relay", "curioso")]
            ).values():
                f.result()
            acl = AclBinding(ResourceType.TOPIC, "pruebas", ResourcePatternType.LITERAL, "User:relay", "*",
                             AclOperation.WRITE, AclPermissionType.ALLOW)  # fmt: skip
            admin.create_acls([acl])[acl].result()
            time.sleep(1)  # las credenciales y la ACL llegan al broker por sus metadatos
            ca = d / "ca.crt"
            intentos = [
                ("relay, contraseña buena", cliente(ca, "relay", claves["relay"])),
                ("relay, contraseña mala", cliente(ca, "relay", "no-es-esta-" + "x" * 20)),
                ("curioso (sin ACL)", cliente(ca, "curioso", claves["curioso"])),
                ("sin SASL (solo TLS)", cliente(ca, None, None, "SSL")),
                ("PLAINTEXT", cliente(ca, None, None, "PLAINTEXT")),
            ]
            for nombre, config in intentos:
                print(f"{nombre:26} → {producir(config)}")
        finally:
            subprocess.run(["docker", "rm", "-f", NOMBRE], capture_output=True)


if __name__ == "__main__":
    main()
```

```text
$ uv run pruebalo.py
relay, contraseña buena    → entregado
relay, contraseña mala     → SASL authentication error: Authentication failed during authentication due to invalid credentials with SASL mechanism SCRAM-SHA-512 (after 326ms in st
curioso (sin ACL)          → Broker: Topic authorization failed
sin SASL (solo TLS)        → 1/1 brokers are down
PLAINTEXT                  → 1/1 brokers are down
```

Ahora el cambio pequeño, también en la terminal del Mac: copia el archivo como `pruebalo_todos_si_no_hay_acl.py`, pon `KAFKA_ALLOW_EVERYONE_IF_NO_ACL_FOUND` a `true` y prueba a `curioso` en un segundo *topic*, `abierto`, que no tiene ninguna ACL:

```diff
--- pruebalo.py
+++ pruebalo_todos_si_no_hay_acl.py
@@ -87,7 +87,7 @@
         "KAFKA_SSL_TRUSTSTORE_TYPE": "PEM", "KAFKA_SSL_TRUSTSTORE_LOCATION": "/run/tls/ca.crt",
         "KAFKA_SSL_ENABLED_PROTOCOLS": "TLSv1.3", "KAFKA_SSL_ENDPOINT_IDENTIFICATION_ALGORITHM": "https",
         "KAFKA_AUTHORIZER_CLASS_NAME": "org.apache.kafka.metadata.authorizer.StandardAuthorizer",
-        "KAFKA_ALLOW_EVERYONE_IF_NO_ACL_FOUND": "false", "KAFKA_SUPER_USERS": "User:admin;User:kafka",
+        "KAFKA_ALLOW_EVERYONE_IF_NO_ACL_FOUND": "true", "KAFKA_SUPER_USERS": "User:admin;User:kafka",
         "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": "1", "KAFKA_LOG_DIRS": "/tmp/datos", "KAFKA_HEAP_OPTS": "-Xmx384m",
     }  # fmt: skip
     minimo = "\n".join(
@@ -120,10 +120,10 @@
     return c
 
 
-def producir(config: dict) -> str:
+def producir(config: dict, topic: str = "pruebas") -> str:
     errores, entregas = [], []
     p = Producer({**config, "error_cb": errores.append, "delivery.timeout.ms": 8000})
-    p.produce("pruebas", value=b"hola", on_delivery=lambda e, m: entregas.append(e))
+    p.produce(topic, value=b"hola", on_delivery=lambda e, m: entregas.append(e))
     p.flush(10)
     p.poll(0.5)
     if entregas and entregas[0] is None:
@@ -153,7 +153,8 @@
                 except KafkaException:
                     if time.monotonic() > limite:
                         raise
-            admin.create_topics([NewTopic("pruebas", 1, 1)])["pruebas"].result()
+            for f in admin.create_topics([NewTopic("pruebas", 1, 1), NewTopic("abierto", 1, 1)]).values():
+                f.result()
             info = ScramCredentialInfo(ScramMechanism.SCRAM_SHA_512, 8192)
             for f in admin.alter_user_scram_credentials(
                 [UserScramCredentialUpsertion(u, info, claves[u].encode()) for u in ("relay", "curioso")]
@@ -168,11 +169,12 @@
                 ("relay, contraseña buena", cliente(ca, "relay", claves["relay"])),
                 ("relay, contraseña mala", cliente(ca, "relay", "no-es-esta-" + "x" * 20)),
                 ("curioso (sin ACL)", cliente(ca, "curioso", claves["curioso"])),
+                ("curioso, en «abierto»", cliente(ca, "curioso", claves["curioso"]), "abierto"),
                 ("sin SASL (solo TLS)", cliente(ca, None, None, "SSL")),
                 ("PLAINTEXT", cliente(ca, None, None, "PLAINTEXT")),
             ]
-            for nombre, config in intentos:
-                print(f"{nombre:26} → {producir(config)}")
+            for nombre, config, *topic in intentos:
+                print(f"{nombre:26} → {producir(config, *topic)}")
         finally:
             subprocess.run(["docker", "rm", "-f", NOMBRE], capture_output=True)
 
```

```text
$ uv run pruebalo_todos_si_no_hay_acl.py
relay, contraseña buena    → entregado
relay, contraseña mala     → SASL authentication error: Authentication failed during authentication due to invalid credentials with SASL mechanism SCRAM-SHA-512 (after 351ms in st
curioso (sin ACL)          → Broker: Topic authorization failed
curioso, en «abierto»      → entregado
sin SASL (solo TLS)        → 1/1 brokers are down
PLAINTEXT                  → 1/1 brokers are down
```

Lo que tienes que ver:

- **La contraseña mala no entra**, y el error lo dice: `invalid credentials with SASL mechanism SCRAM-SHA-512`. Pero no lo dice la **entrega** del mensaje, que solo ve `Message timed out`. La causa llega por `error_cb`, el *callback* de los errores que no van ligados a un mensaje. Por eso el `config_base` de Django lleva su `error_cb` y manda una credencial rechazada al *log* como **error** (§4.1).
- **Autenticado no es autorizado.** `curioso` entra (su contraseña es buena), pero `Topic authorization failed`: no tiene ninguna ACL, y con `allow.everyone.if.no.acl.found=false` eso es un "no".
- **Sin SASL o sin TLS, ni conexión.** Con solo TLS, el *broker* espera el *handshake* de SASL y corta; en claro, ni siquiera hay TLS. El cliente solo ve `brokers are down`. El recuento (`1/1`, `0/2`) cambia de una ejecución a otra: es el de librdkafka. Lo que importa es que nunca entrega.
- **Con `true`, un *topic* sin ACLs queda abierto a cualquiera.** En `pruebas`, `curioso` sigue sin poder, porque ese *topic* tiene una ACL (la del *relay*). En `abierto`, que no tiene ninguna, entrega. Basta un *topic* creado sin sus ACLs para dejarlo abierto a todos los usuarios autenticados.

🔎 **Comprobado: en confluent-kafka 2.16, `KafkaError == None` deja una excepción pendiente**, que explota más tarde como `SystemError` en otra llamada. El *script* compara con `is None`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **SASL_SSL en todos los *listeners* de clientes** | Sin identidad no se entra, y nada viaja en claro | Con `PLAINTEXT`, cualquier contenedor de la red lee y escribe eventos |
| **SCRAM-SHA-512** | El cliente demuestra que sabe la contraseña sin enviarla, y el *broker* no la guarda | Con `PLAIN`, la contraseña viaja entera (dentro del TLS) y, por defecto, el *broker* la guarda en claro en su configuración |
| **`ssl.ca.location` con solo nuestra CA** | El cliente solo se fía de certificados de la CA interna | Un certificado de una CA pública para `kafka` valdría |
| **`ssl.endpoint.identification.algorithm=https`** | El nombre al que se conecta tiene que estar en el SAN | Un certificado de nuestra CA para otro servicio haría de *broker* (el test con "otro-servidor") |
| **`StandardAuthorizer` + `allow.everyone.if.no.acl.found=false`** | Nada se puede sin una ACL que lo permita | Un usuario autenticado puede todo lo que no tenga ACL (el Pruébalo) |
| **Un usuario por servicio y ACLs mínimas** | Cada servicio, solo lo suyo | Un estadísticas comprometido publica movimientos falsos |
| **ACLs `LITERAL`** | Cada permiso es explícito | Con `PREFIXED`, un *topic* nuevo queda abierto sin que nadie lo decida |
| **Sin `IdempotentWrite`** | El *relay* no tiene ningún permiso sobre el clúster | Un permiso de clúster que no hace falta (KIP-679) |
| **`DELETE` en el grupo de estadísticas** | `reconstruir` puede borrar su grupo | La reconstrucción de la *projection* falla |
| **mTLS en `BROKER` y `CONTROLLER`, solo en 127.0.0.1** | El *broker* habla consigo mismo sin otro secreto | Un puerto de *super user* abierto a la red |
| **`super.users` con el propio *broker*** | El nodo arranca antes de tener sus ACLs cargadas | El *broker* no puede registrarse en su *controller* |
| **`extra_hosts: kafka → 127.0.0.1`** | El nombre se comprueba también en el *loopback* | Habría que meter `localhost` en el certificado de producción |
| **`--add-scram` al formatear** | Existe un primer usuario con el que entrar | No hay forma de entrar a crear el resto |
| **Credenciales solo en el *relay* y en `kafka-admin`** | La web y los *workers* no pueden ni conectarse | La web podría escribir eventos saltándose el *outbox* |
| **`aprovisionar.py` declarativo** | El *broker* queda como dice el catálogo | Una ACL puesta a mano se queda para siempre |
| **`ImproperlyConfigured` / `KafkaSinConfigurar`** | Sin credenciales o sin CA, el proceso no arranca | Un cliente que se conecta "como sea" y falla en producción |
| **`error_cb` al *log* como error** | Una credencial rechazada se ve | La entrega solo dice "*timed out*" |
| **`KAFKA_EXIGIR=1` en el CI** | Un test de Kafka que se salta, falla | Sin *broker*, los tests de ataque se saltan y el CI sale verde |
| **La caducidad del certificado que sirve el *broker*** | Se ve un *broker* sin recrear tras rotar | Una caducidad descubierta por un corte |

### Lo que la plataforma no hace por ti

Siete cosas de este módulo no salen "solas" con las opciones de la imagen o de Kafka:

| Lo que no hace | Por qué importa | Cómo se resuelve |
|---|---|---|
| La imagen `apache/kafka` formatea el volumen **sin `--add-scram`** | Sin un primer usuario, nadie puede entrar a crear los demás | `arrancar.sh` formatea antes, con el usuario `admin` (KIP-900), y después llama al arranque de la imagen (§2.2) |
| Sin `iterations=`, `--add-scram` usa 4096 (el mínimo) | El administrador quedaría más débil que los demás | `iterations=8192` explícito |
| La imagen convierte **cada** variable `KAFKA_*` en una propiedad de `server.properties` | La contraseña del administrador acabaría escrita en la configuración | Se llama `ADMIN_CONTRASENA` (sin el prefijo) y desaparece con `unset` antes de arrancar |
| Kafka quiere la clave y el certificado **en un solo archivo PEM** | `crear.py` los deja en dos | `arrancar.sh` los junta al arrancar, en 0600 |
| El *healthcheck* de Docker no tiene usuario SASL | Con solo SASL_SSL, no podría preguntar al *broker* | Pregunta por `BROKER` con el certificado del propio *broker* (`operador.properties`) |
| La JVM de Kafka no exporta la métrica de caducidad del 120 | El certificado del *broker* caducaría sin aviso | Beat mide el certificado **que sirve** el *broker*, en un *handshake* TLS (§5.6) |
| confluent-kafka no tiene `AlterClientQuotas` | Las cuotas del ejercicio 3 no se pueden poner desde Python | `kafka-configs.sh` dentro del *broker*, con su certificado |

### Qué cambiaría en una empresa

| | **Gastos** | **Kafka gestionado** (MSK, Confluent Cloud) | **Kafka en Kubernetes** (Strimzi) |
|---|---|---|---|
| Usuarios y ACLs | `aprovisionar.py` en cada despliegue | La API o Terraform del proveedor; en MSK con IAM, políticas | Recursos `KafkaUser` y `KafkaTopic` que un operador aplica (el mismo enfoque declarativo, como objetos de Kubernetes) |
| Las contraseñas | SOPS → SSM → un `.env` por servicio | Secrets Manager (MSK con SCRAM), o sin contraseñas con IAM | Un `Secret` por usuario, que genera el operador |
| El certificado del *broker* | La CA interna del 120, 90 días | El del proveedor | cert-manager o la CA del operador, rotación automática |
| Nodos | 1 (*broker* y *controller*) | 3 o más, en varias zonas | 3 o más |

### Dónde encaja en Gastos

- **Antes**: Kafka, el *outbox* y su *relay*, el consumidor de estadísticas, su DLQ y `reconstruir` (85, 88, 89); el *topic* `gastos.sesiones` (92b); la CA interna y `crear.py`, los secretos por servicio y la métrica de caducidad (120); SOPS, SSM y el despliegue (86).
- **En este módulo**: el *broker* con SASL_SSL, mTLS interno y `StandardAuthorizer` (`infra/kafka/broker.env`, `arrancar.sh`); el certificado `kafka`; usuarios y ACLs como código (`aprovisionar.py`); los clientes de Django y de estadísticas con su usuario; `kafka-admin` y un `.env` para cada uno; la caducidad del certificado del *broker*; desarrollo y CI con el mismo *broker*; los tests de ataque.
- **Después**: el 122 hace lo mismo con RabbitMQ (un usuario por servicio, permisos mínimos y TLS con la misma CA, también para Celery); el 123 añade las llamadas en nombre de una persona; el 124, la observabilidad entre servicios.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un atacante controla el contenedor del maquetador, que está en la misma red de Docker que Kafka. ¿Qué puede hacer con Kafka?</summary>

Abrir una conexión TCP a `kafka:9092`, y poco más. Puede completar el TLS (el certificado del *broker* es público), pero sin usuario ni contraseña no pasa del *handshake* de SASL: `_AUTHENTICATION`. El maquetador no tiene ninguna credencial de Kafka (solo están en `.env.relay`, `.env.estadisticas`, `.env.kafka-admin` y, la del administrador, también en `.env.kafka`). Los puertos de *super user* (9093, 9094) solo escuchan en el *loopback* del contenedor de Kafka: `Connection refused`. Con `PLAINTEXT` habría podido leer y escribir todos los eventos.
</details>

<details>
<summary>2. Para depurar algo, alguien da a mano <code>WRITE</code> en <code>gastos.movimientos</code> al usuario <code>estadisticas</code> con <code>kafka-acls.sh</code>. ¿Qué pasa después?</summary>

Mientras tanto, estadísticas podría escribir eventos, y `aprovisionar.py comprobar` lo enseña (`- ACL User:estadisticas WRITE topic gastos.movimientos`, con código de salida 1). En el siguiente despliegue, `kafka-admin` ejecuta `aplicar`, que deja las ACLs de cada usuario del catálogo **exactas**: la de más se borra. Lo prueba `test_una_acl_puesta_a_mano_desaparece`. Si de verdad hace falta un permiso, se añade al catálogo, con su revisión.
</details>

<details>
<summary>3. El productor del <i>relay</i> es idempotente. ¿Por qué el catálogo no le da <code>IdempotentWrite</code> sobre el clúster?</summary>

Porque desde Kafka 3.0 (KIP-679) no hace falta: la petición que da el *producer id* (`InitProducerId`) se autoriza con `WRITE` en cualquier *topic*, e `IdempotentWrite` está obsoleto. Darlo sería conceder un permiso sobre **el clúster** a quien solo necesita tres *topics*. El test `test_el_relay_es_idempotente_sin_permisos_de_cluster` publica con idempotencia y sin ningún permiso de clúster.
</details>

<details>
<summary>4. Pregunta de entrevista: "SCRAM never sends the password. Why do you still need TLS?"</summary>

Porque SCRAM solo autentica: no cifra. Sin TLS, los mensajes van en claro después del *handshake*. Quien capture el intercambio puede probar contraseñas sin conexión, con la sal, las iteraciones y la prueba. Y como Kafka no usa *channel binding*, alguien en medio podría dejar pasar el intercambio y quedarse con la conexión ya autenticada. TLS además autentica al *broker* **antes** de mandar nada: el cliente comprueba que el certificado es de su CA y lleva el nombre al que llama. La documentación de Kafka lo dice: SCRAM, solo con TLS.
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); el *broker*: `broker.env`, `arrancar.sh`, su certificado y el *broker* de desarrollo (§2); usuarios y ACLs como código (§3); los clientes de Django y de estadísticas (§4); producción: `kafka-admin`, un `.env` por servicio, los secretos, el despliegue y la caducidad del certificado (§5); el Dev Container y el CI (§6); los tests de ataque contra el *broker* de verdad (§7); el *runbook* (§8); cómo arrancarlo todo (§9); lo que se comprobó (§10) y lo que cambiaría en una empresa (§11).

---
## 1. Qué se construye

```text
infra/
  kafka/broker.env                             A  la seguridad del broker: la MISMA en desarrollo, CI y producción
  kafka/arrancar.sh                            A  el entrypoint: keystore PEM, operador.properties y el usuario admin al formatear
  kafka/aprovisionar.py                        A  usuarios SCRAM y ACLs como código (PEP 723: uv run)
  ca/crear.py                                  M  el perfil kafka: servidor y cliente
  aws/{desplegar-desde-ssm,subir-secretos,desplegar-por-ssm}.sh   M  .env.relay, .env.kafka, .env.kafka-admin; prefijos RELAY__ y KAFKA__
  desplegar.sh, staging-desde-produccion.sh    M  kafka-admin; operar el broker con su certificado
  secretos/plantilla.env                       M  las contraseñas de Kafka
.gitignore  .devcontainer/devcontainer.json  .github/workflows/ci.yml  README.md   M
compose.eventos.yaml  compose.prod.yaml        M  SASL_SSL, mTLS interno, kafka-ui con su usuario; kafka-admin
docs/runbook.md                                M  «Kafka: usuarios, ACLs y certificado»
backend/
  config/settings/{base,dev,test,prod}.py      M  credenciales por proceso y KAFKA_CA
  eventos/infrastructure/messaging/kafka.py    M  SASL_SSL con el usuario de cada proceso
  core/infrastructure/telemetry/caducidad_tls.py   M  el certificado que sirve el broker
  core/tests/test_ca.py                        M
  eventos/tests/infrastructure/{conftest.py, kafka/__init__.py, kafka/broker.py, kafka/test_configuracion_kafka.py, kafka/test_seguridad_kafka.py}   A
  eventos/tests/infrastructure/relay/test_publicar_lote.py   M
estadisticas/
  estadisticas/infrastructure/kafka/{__init__.py, conexion.py}   A  la conexión de todos sus clientes
  estadisticas/{ajustes.py, infrastructure/consumer/*, messaging/*, metrics/retraso_consumidor.py, container.py}, pyproject.toml, .env.example   M
  tests/infrastructure/{broker_kafka.py, kafka/__init__.py, kafka/test_conexion_kafka.py}   A ; conftest.py, consumer/, messaging/, database/   M
```

📦 **Lo que se toma del *commit* tal cual:** los tres `__init__.py` vacíos de los paquetes nuevos, `backend/eventos/tests/infrastructure/kafka/`, `estadisticas/estadisticas/infrastructure/kafka/` y `estadisticas/tests/infrastructure/kafka/`. Sin el segundo, la capa nueva del contrato de import-linter (§4.2) apunta a una carpeta que no es un paquete.

Lo que **no** cambia: los eventos y su formato, el *outbox* y la lógica del *relay*, el consumidor y su *projection* (85, 89), la API de Django y la de estadísticas, y el maquetador.

## 2. El *broker*

### 2.1 `infra/kafka/broker.env`: la seguridad, en un solo sitio

Todo lo que no cambia entre entornos va en un archivo **sin secretos**, que está en el repositorio y en el paquete del despliegue. Cada *compose* añade solo lo que cambia: los *listeners* y lo que anuncian, la memoria y el archivo con la contraseña del administrador. Así **la seguridad de desarrollo, del CI y de producción es literalmente la misma**:

```bash
# infra/kafka/broker.env — la seguridad del broker de Kafka, la MISMA en desarrollo, CI y producción (módulo 121).
# Sin secretos: va en el repositorio y en el paquete del despliegue. Cada compose añade lo que cambia (los listeners y
# lo que anuncia, la memoria) y el archivo con la contraseña del administrador.
#
# La imagen oficial (apache/kafka) convierte cada KAFKA_X_Y en la propiedad x.y de server.properties: un «.» es «_», un
# «_» es «__» y un «-» es «___» (SCRAM___SHA___512 → scram-sha-512).
#
# Un solo nodo que es a la vez broker y controller (KRaft: Kafka ya no usa ZooKeeper)
KAFKA_NODE_ID=1
KAFKA_PROCESS_ROLES=broker,controller
# El id del clúster (16 bytes en base64): solo se usa al formatear el volumen, la primera vez
CLUSTER_ID=zdlAXjFJS1GLm3hKMuiTpw
#
# ── Los listeners ──
# INTERNA (y EXTERNA en desarrollo): los clientes. SASL_SSL: TLS de servidor con el certificado de la CA interna (el
#   cliente comprueba la CA y el nombre) y, dentro del TLS, usuario y contraseña con SCRAM-SHA-512.
# BROKER y CONTROLLER: el broker hablando consigo mismo (registrarse en el controller, réplicas con más nodos). En KRaft
#   las credenciales SCRAM viven en los metadatos que sirve el propio controller: los controllers no pueden
#   autenticarse entre sí con SCRAM, y el broker solo podría si su credencial se crea al formatear (--add-scram), con un
#   secreto más. Por eso mTLS con su certificado (CN=kafka → User:kafka) y solo en 127.0.0.1; el compose
#   resuelve `kafka` a 127.0.0.1 dentro del propio contenedor (extra_hosts), así el broker comprueba el nombre del
#   certificado (`kafka`) también aquí.
KAFKA_CONTROLLER_QUORUM_VOTERS=1@kafka:9093
KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER
KAFKA_INTER_BROKER_LISTENER_NAME=BROKER
KAFKA_SASL_ENABLED_MECHANISMS=SCRAM-SHA-512
KAFKA_LISTENER_NAME_INTERNA_SCRAM___SHA___512_SASL_JAAS_CONFIG=org.apache.kafka.common.security.scram.ScramLoginModule required;
KAFKA_LISTENER_NAME_BROKER_SSL_CLIENT_AUTH=required
KAFKA_LISTENER_NAME_CONTROLLER_SSL_CLIENT_AUTH=required
# Del DN del certificado al principal: «CN=kafka,O=Gastos» → User:kafka. Solo nuestro O; cualquier otro DN, entero
KAFKA_SSL_PRINCIPAL_MAPPING_RULES=RULE:^CN=([a-z0-9-]+),O=Gastos$/$1/,DEFAULT
#
# ── TLS: los PEM de infra/ca/crear.py, sin keystores de Java ──
# El keystore (clave PKCS#8 + certificado en un solo archivo) lo monta arrancar.sh con los dos de /run/tls
KAFKA_SSL_KEYSTORE_TYPE=PEM
KAFKA_SSL_KEYSTORE_LOCATION=/opt/kafka/config/tls/keystore.pem
KAFKA_SSL_TRUSTSTORE_TYPE=PEM
KAFKA_SSL_TRUSTSTORE_LOCATION=/run/tls/ca.crt
KAFKA_SSL_PROTOCOL=TLSv1.3
KAFKA_SSL_ENABLED_PROTOCOLS=TLSv1.3
KAFKA_SSL_ENDPOINT_IDENTIFICATION_ALGORITHM=https
#
# ── Autorización: nada sin una ACL ──
KAFKA_AUTHORIZER_CLASS_NAME=org.apache.kafka.metadata.authorizer.StandardAuthorizer
KAFKA_ALLOW_EVERYONE_IF_NO_ACL_FOUND=false
# admin: el que crea topics, usuarios y ACLs (infra/kafka/aprovisionar.py, crear_topics). kafka: el propio broker en
# BROKER y CONTROLLER; tiene que serlo (sus peticiones al controller se autorizan antes de que haya ACLs que leer) y
# solo lo es quien tiene la clave de su certificado, y solo por 127.0.0.1
KAFKA_SUPER_USERS=User:admin;User:kafka
#
# ── Un solo nodo ──
# Los topics internos no pueden tener 3 réplicas (el valor por defecto)
KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1
KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1
KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1
KAFKA_SHARE_COORDINATOR_STATE_TOPIC_REPLICATION_FACTOR=1
KAFKA_SHARE_COORDINATOR_STATE_TOPIC_MIN_ISR=1
KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS=0
# Los topics los crea `manage.py crear_topics` con su configuración: nada de topics "por accidente"
KAFKA_AUTO_CREATE_TOPICS_ENABLE=false
KAFKA_LOG_DIRS=/var/lib/kafka/data
```

- **Cómo se nombran las variables.** La imagen oficial convierte cada `KAFKA_X_Y` en la propiedad `x.y` de `server.properties`. Un `_` de la propiedad se escribe `__`, y un `-`, `___`: `KAFKA_LISTENER_NAME_INTERNA_SCRAM___SHA___512_SASL_JAAS_CONFIG` es `listener.name.interna.scram-sha-512.sasl.jaas.config`.
- **`…_SASL_JAAS_CONFIG` del *listener* `INTERNA`** (JAAS, *Java Authentication and Authorization Service*, es como Java configura la autenticación): el `ScramLoginModule` sin usuario ni contraseña. En el lado del servidor solo dice "este *listener* acepta SCRAM"; las credenciales que comprueba están en los metadatos.
- **`ssl.client.auth=required` solo en `BROKER` y `CONTROLLER`**: ahí, mTLS. En `INTERNA` el cliente no presenta certificado; se identifica con SCRAM.
- **TLS 1.3 y la verificación del nombre**, también en el lado del servidor: el *broker* comprueba el nombre del certificado cuando se conecta a sí mismo.
- **`KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`** (del 85): los *topics* los crea `crear_topics`, con su configuración.

### 2.2 `infra/kafka/arrancar.sh`: el *entrypoint*

Tres cosas que la imagen no hace, y después, su arranque de siempre (`/etc/kafka/docker/run`):

```bash
#!/usr/bin/env bash
# infra/kafka/arrancar.sh — el entrypoint del broker de Kafka (módulo 121), delante del de la imagen apache/kafka.
#
# 1. El keystore PEM: Kafka quiere la clave (PKCS#8) y el certificado en UN archivo; crear.py los deja en dos
#    (/run/tls/tls.key y tls.crt, de solo lectura). Se juntan en /opt/kafka/config/tls/, 0600, al arrancar: un
#    certificado rotado entra al recrear el contenedor.
# 2. operador.properties: para operar DESDE DENTRO del contenedor (kafka-topics.sh, kafka-acls.sh…) por el listener
#    BROKER, con mTLS y el certificado del propio broker (User:kafka). Sin contraseñas en ningún archivo: quien puede
#    hacer `docker compose exec kafka` ya puede leer la clave del broker.
# 3. El primer arranque (volumen sin formatear): formatear con el usuario SCRAM del administrador (KIP-900,
#    `kafka-storage format --add-scram`). Es la única credencial que no puede crear nadie conectado: para conectar
#    hace falta una. Los demás usuarios y las ACLs los crea el administrador (infra/kafka/aprovisionar.py). La imagen
#    formatea sola, pero sin --add-scram: con el volumen ya formateado aquí, ella solo comprueba que lo está.
# Después, ADMIN_CONTRASENA desaparece del entorno y sigue el arranque de la imagen (/etc/kafka/docker/run).
set -euo pipefail
: "${ADMIN_CONTRASENA:?Falta ADMIN_CONTRASENA (la del usuario admin de Kafka): uv run infra/kafka/aprovisionar.py desarrollo}"
for archivo in ca.crt tls.crt tls.key; do
  [[ -r /run/tls/$archivo ]] || { echo "❌ Falta /run/tls/$archivo (el certificado del broker, infra/ca/crear.py)" >&2; exit 1; }
done

PROPIO=/opt/kafka/config/tls
umask 077
mkdir -p "$PROPIO"
cat /run/tls/tls.key /run/tls/tls.crt > "$PROPIO/keystore.pem"
cat > "$PROPIO/operador.properties" <<EOF
security.protocol=SSL
ssl.keystore.type=PEM
ssl.keystore.location=$PROPIO/keystore.pem
ssl.truststore.type=PEM
ssl.truststore.location=/run/tls/ca.crt
ssl.enabled.protocols=TLSv1.3
EOF

if [[ ! -f "${KAFKA_LOG_DIRS:?}/meta.properties" ]]; then
  echo "===> Primer arranque: formateando con el usuario SCRAM admin"
  [[ $ADMIN_CONTRASENA =~ ^[A-Za-z0-9_-]{24,}$ ]] || { echo "❌ ADMIN_CONTRASENA: al menos 24 caracteres [A-Za-z0-9_-]" >&2; exit 1; }
  minimo=$(mktemp)
  # Lo justo para formatear (la configuración entera la escribe después la imagen)
  cat > "$minimo" <<EOF
process.roles=$KAFKA_PROCESS_ROLES
node.id=$KAFKA_NODE_ID
controller.quorum.voters=$KAFKA_CONTROLLER_QUORUM_VOTERS
controller.listener.names=$KAFKA_CONTROLLER_LISTENER_NAMES
listeners=$KAFKA_LISTENERS
listener.security.protocol.map=$KAFKA_LISTENER_SECURITY_PROTOCOL_MAP
inter.broker.listener.name=$KAFKA_INTER_BROKER_LISTENER_NAME
log.dirs=$KAFKA_LOG_DIRS
EOF
  /opt/kafka/bin/kafka-storage.sh format --cluster-id "${CLUSTER_ID:?}" --config "$minimo" \
    --add-scram "SCRAM-SHA-512=[name=admin,password=$ADMIN_CONTRASENA,iterations=8192]" >/dev/null
  rm -f "$minimo"
fi
unset ADMIN_CONTRASENA
exec /etc/kafka/docker/run
```

Es el *entrypoint* del contenedor: dale permiso de ejecución y súbelo así al repositorio (`git` guarda el bit). Sin él, el contenedor no arranca (`permission denied`):

```bash
chmod +x infra/kafka/arrancar.sh
```

- **El *keystore* PEM.** Kafka quiere la clave (PKCS#8) y el certificado en **un** archivo (`ssl.keystore.type=PEM`). `crear.py` los deja en dos, montados de solo lectura en `/run/tls`, así que se juntan al arrancar, con `umask 077`. Un certificado rotado entra al recrear el contenedor.
- **`operador.properties`**, para operar **desde dentro** del contenedor (`kafka-topics.sh`, `kafka-acls.sh`, el *healthcheck*) por `BROKER`, con mTLS y el certificado del propio *broker*. No hay ninguna contraseña en ningún archivo, y no hace falta: quien puede hacer `docker compose exec kafka` ya puede leer la clave del *broker*.
- **El primer arranque** (el volumen sin formatear): `kafka-storage format --add-scram` crea el usuario `admin` en los metadatos (KIP-900). Es **la única credencial que nadie conectado puede crear**, porque para conectar hace falta una. La imagen formatea sola, pero sin `--add-scram`; con el volumen ya formateado, solo comprueba que lo está y sigue.
- **`ADMIN_CONTRASENA`**, sin el prefijo `KAFKA_`, porque la imagen convierte cada `KAFKA_*` en una propiedad y la contraseña acabaría escrita en `server.properties`. El *script* exige 24 caracteres como mínimo (las de `aprovisionar.py desarrollo` tienen 32) y la quita del entorno (`unset`) antes del `exec`: el proceso de Kafka no la hereda.
- **`iterations=8192`**: sin él, `--add-scram` usa 4096, el mínimo. Los demás usuarios llevan 8192 (`aprovisionar.py`).

### 2.3 El certificado `kafka`, de la CA del 120

El perfil `kafka` es uno más de `crear.py`: sale con los demás cuando no se pide `--servicio` (`crear.py desarrollo`, `subir-certificados.sh`), y con los dos usos: **servidor** para sus clientes y **cliente** de su propio *controller* (Java comprueba el EKU en los dos lados del mTLS interno):

```diff
diff --git a/infra/ca/crear.py b/infra/ca/crear.py
--- a/infra/ca/crear.py
+++ b/infra/ca/crear.py
@@ -24,8 +24,8 @@ clave nueva. La CA dura 5 años; cambiarla sin cortes es el ejercicio 2 (dos CA
 
 Claves EC P-256 (ECDSA con SHA-256), también la de la CA: con la misma seguridad que RSA de 3072 bits, la clave ocupa
 unos 240 bytes y el certificado unos 750 (caben de sobra en un parámetro de SSM de 4 KB), la firma del handshake es más
-rápida y la admiten todos los que la van a usar (gRPC con BoringSSL, Python con OpenSSL y httpx). RSA solo haría
-falta para un cliente antiguo que no tuviera ECDSA.
+rápida y la admiten todos los que la van a usar (gRPC con BoringSSL, Python con OpenSSL, httpx y Java en el
+broker de Kafka). RSA solo haría falta para un cliente antiguo que no tuviera ECDSA.
 
 Lo que sale, por servicio, en <salida>/<unidad>/ (el mismo reparto que en la EC2, infra/aws/desplegar-desde-ssm.sh):
     ca.crt   el certificado (o los certificados) de la CA en los que confía
@@ -80,6 +80,9 @@ SERVICIOS: dict[str, Perfil] = {
         # Los que reciben llamadas internas: solo serverAuth (con su certificado no pueden hacerse pasar por un cliente)
         Perfil("maquetador", "maquetador", ("maquetador",), frozenset({SERVIDOR})),
         Perfil("estadisticas-interno", "estadisticas", ("estadisticas-interno",), frozenset({SERVIDOR})),
+        # Módulo 121: el broker de Kafka. Servidor para los clientes (SASL_SSL) y también cliente: en KRaft, el broker se
+        # conecta a su propio controller y a su listener entre brokers con mTLS (infra/kafka/broker.env)
+        Perfil("kafka", "kafka", ("kafka",), frozenset({SERVIDOR, CLIENTE})),
     )
 }
 # En desarrollo los servicios corren también como procesos dentro de `dev`, y se les llama por localhost
```

El certificado lleva `CN=kafka,O=Gastos`, que la regla de `broker.env` convierte en `User:kafka`, y el SAN `kafka` (y en desarrollo, además, `localhost` y `127.0.0.1`). Sus tests, con el perfil nuevo:

```diff
diff --git a/backend/core/tests/test_ca.py b/backend/core/tests/test_ca.py
--- a/backend/core/tests/test_ca.py
+++ b/backend/core/tests/test_ca.py
@@ -40,6 +40,8 @@ def test_la_ca_solo_firma_certificados_finales():
         ("gastos-backend", {ExtendedKeyUsageOID.CLIENT_AUTH}, ["gastos-backend"]),
         ("maquetador", {ExtendedKeyUsageOID.SERVER_AUTH}, ["maquetador"]),
         ("estadisticas-interno", {ExtendedKeyUsageOID.SERVER_AUTH}, ["estadisticas-interno"]),
+        # Módulo 121: el broker también es cliente (de su controller, con mTLS)
+        ("kafka", {ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH}, ["kafka"]),
     ],
 )
 def test_cada_servicio_con_su_nombre_y_sus_usos(identidad, usos, dns):
@@ -84,7 +86,7 @@ def test_cada_emision_lleva_una_clave_nueva():
 
 
 def test_los_servicios_que_se_emiten():
-    todos = ["gastos-backend", "maquetador", "estadisticas-interno"]
+    todos = ["gastos-backend", "maquetador", "estadisticas-interno", "kafka"]
     assert [p.identidad for p in ca.perfiles(None)] == todos
     assert [p.identidad for p in ca.perfiles(["maquetador"])] == ["maquetador"]  # --servicio: solo estos
     with pytest.raises(SystemExit, match="Servicio desconocido: otro"):
@@ -105,7 +107,7 @@ def test_los_archivos_y_sus_permisos(tmp_path):
     )
     salida = tmp_path / "tls"
     ca.guardar([ca.emitir(autoridad, p) for p in ca.perfiles(None)], ca.pem_certificado(autoridad.certificado), salida)
-    assert sorted(d.name for d in salida.iterdir()) == ["backend", "estadisticas", "maquetador"]
+    assert sorted(d.name for d in salida.iterdir()) == ["backend", "estadisticas", "kafka", "maquetador"]
     assert _modo(salida) == 0o700  # en el equipo, nadie más llega a las claves…
     for d in salida.iterdir():  # …y dentro, legibles para el uid del contenedor que las monta
         assert _modo(d) == 0o755 and {_modo(d / n) for n in ("ca.crt", "tls.crt", "tls.key")} == {0o644}
@@ -138,6 +140,7 @@ def test_emitir_con_la_clave_por_la_entrada_estandar(tmp_path, monkeypatch, caps
     assert codigo == 0 and sorted(p.name for p in (tmp_path / "out").iterdir()) == [
         "backend",
         "estadisticas",
+        "kafka",
         "maquetador",
     ]
     c = x509.load_pem_x509_certificate((tmp_path / "out" / "maquetador" / "tls.crt").read_bytes())
```

### 2.4 El *broker* de desarrollo: `compose.eventos.yaml`

El de desarrollo es el **mismo** *broker* que el de producción, con `broker.env`, su certificado de la CA de desarrollo y la contraseña de desarrollo del administrador. El CI arranca este mismo archivo (§6):

```diff
diff --git a/compose.eventos.yaml b/compose.eventos.yaml
--- a/compose.eventos.yaml
+++ b/compose.eventos.yaml
@@ -1,35 +1,36 @@
-# compose.eventos.yaml — Kafka EN LOCAL (módulo 85)
+# compose.eventos.yaml — Kafka EN LOCAL (módulos 85 y 121)
+#   uv run infra/ca/crear.py desarrollo && uv run infra/kafka/aprovisionar.py desarrollo   # (el postCreateCommand)
 #   docker compose -f compose.yaml -f compose.eventos.yaml up -d
-# Django, el relay del outbox y el servicio de estadísticas corren en dev y se conectan a localhost:9092.
-# Panel de Kafka: http://localhost:8090 (topics, particiones, mensajes y grupos de consumidores).
+#   uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka                    # usuarios y ACLs
+#   cd backend && uv run python manage.py crear_topics                                     # los topics (como admin)
+# Django, el relay del outbox y el servicio de estadísticas corren en dev y se conectan a localhost:9092, con
+# SASL_SSL como en producción: la CA de desarrollo (infra/local/ca/) y las contraseñas de desarrollo
+# (infra/local/kafka/), las dos fuera del repositorio. Panel: http://localhost:8090 (de solo lectura).
+# También lo arranca el CI (los tests de Kafka y los de ataque contra este mismo broker).
 services:
   kafka:
     image: apache/kafka:4.3.2
+    entrypoint: ["/opt/gastos/arrancar.sh"] # el keystore PEM y el usuario admin al formatear; luego, el de la imagen
     ports: ["127.0.0.1:9092:9092"] # solo desde este equipo, como todo lo de desarrollo
+    # La seguridad, la misma que en producción (infra/kafka/broker.env); la contraseña del admin, la de desarrollo
+    env_file: [infra/kafka/broker.env, infra/local/kafka/broker.env]
     environment:
-      # Un solo nodo que es a la vez broker y controller (KRaft: Kafka ya no usa ZooKeeper)
-      KAFKA_NODE_ID: 1
-      KAFKA_PROCESS_ROLES: broker,controller
-      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093
-      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
-      # Dos puertas: INTERNA para los contenedores (kafka:19092) y EXTERNA para tu Mac (localhost:9092).
-      # El broker devuelve a cada cliente la dirección "anunciada" de la puerta por la que entró.
-      KAFKA_LISTENERS: INTERNA://:19092,EXTERNA://:9092,CONTROLLER://:9093
-      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:19092,EXTERNA://localhost:9092
-      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:PLAINTEXT,EXTERNA:PLAINTEXT,CONTROLLER:PLAINTEXT
-      KAFKA_INTER_BROKER_LISTENER_NAME: INTERNA
-      # Con un solo nodo, los topics internos no pueden tener 3 réplicas (el valor por defecto)
-      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
-      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
-      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
-      KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0
-      # Los topics los crea `manage.py crear_topics` con su configuración: nada de topics "por accidente"
-      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
-      KAFKA_LOG_DIRS: /var/lib/kafka/data
+      # INTERNA para los contenedores (kafka:19092: kafka-ui) y EXTERNA para tu Mac (localhost:9092). El broker devuelve
+      # a cada cliente la dirección "anunciada" de la puerta por la que entró. BROKER y CONTROLLER, solo dentro
+      KAFKA_LISTENERS: INTERNA://:19092,EXTERNA://:9092,BROKER://127.0.0.1:9094,CONTROLLER://127.0.0.1:9093
+      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:19092,EXTERNA://localhost:9092,BROKER://kafka:9094
+      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:SASL_SSL,EXTERNA:SASL_SSL,BROKER:SSL,CONTROLLER:SSL
+      KAFKA_LISTENER_NAME_EXTERNA_SCRAM___SHA___512_SASL_JAAS_CONFIG: org.apache.kafka.common.security.scram.ScramLoginModule required;
       KAFKA_HEAP_OPTS: -Xms512m -Xmx512m
-    volumes: [kafkadata:/var/lib/kafka/data]
+    # Dentro del contenedor, `kafka` es él mismo por 127.0.0.1: BROKER y CONTROLLER comprueban el nombre del certificado
+    extra_hosts: ["kafka:127.0.0.1"]
+    volumes:
+      - kafkadata:/var/lib/kafka/data
+      - ./infra/kafka/arrancar.sh:/opt/gastos/arrancar.sh:ro
+      - ./infra/local/ca/kafka:/run/tls:ro # su certificado (CN=kafka; SAN kafka, localhost y 127.0.0.1) y la CA
     healthcheck:
-      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092 > /dev/null"]
+      # Metadatos por BROKER con el certificado del propio broker (operador.properties, de arrancar.sh): sin contraseña
+      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties > /dev/null"]
       interval: 10s
       timeout: 10s
       retries: 12
@@ -37,9 +38,17 @@ services:
   kafka-ui:
     image: kafbat/kafka-ui:v1.5.0
     ports: ["127.0.0.1:8090:8080"]
+    env_file: [infra/local/kafka/kafka-ui.env] # su JAAS: el usuario kafka-ui (solo lectura, por ACLs) y su contraseña
     environment:
       KAFKA_CLUSTERS_0_NAME: gastos
       KAFKA_CLUSTERS_0_BOOTSTRAPSERVERS: kafka:19092
+      KAFKA_CLUSTERS_0_READONLY: "true" # la interfaz ni siquiera ofrece escribir; quien lo impide de verdad son las ACLs
+      KAFKA_CLUSTERS_0_PROPERTIES_SECURITY_PROTOCOL: SASL_SSL
+      KAFKA_CLUSTERS_0_PROPERTIES_SASL_MECHANISM: SCRAM-SHA-512
+      KAFKA_CLUSTERS_0_PROPERTIES_SSL_TRUSTSTORE_TYPE: PEM
+      KAFKA_CLUSTERS_0_PROPERTIES_SSL_TRUSTSTORE_LOCATION: /run/tls/ca.crt
+      KAFKA_CLUSTERS_0_PROPERTIES_SSL_ENDPOINT_IDENTIFICATION_ALGORITHM: https
+    volumes: ["./infra/local/ca/ca/ca.crt:/run/tls/ca.crt:ro"] # solo el certificado de la CA: no tiene clave propia
     depends_on:
       kafka: { condition: service_healthy }
 
```

- **Cuatro *listeners***: `INTERNA` (`kafka:19092`, para `kafka-ui` en la red de Docker), `EXTERNA` (`localhost:9092`, publicado solo en el 127.0.0.1 de tu equipo), y `BROKER` y `CONTROLLER`, solo en el *loopback* del contenedor. Los dos primeros con `SASL_SSL`; los dos últimos con mTLS.
- **`extra_hosts: ["kafka:127.0.0.1"]`**: dentro del contenedor, `kafka` es él mismo, y el *broker* comprueba el nombre del certificado al conectarse a `kafka:9093` y `kafka:9094`.
- **El *healthcheck*** pide los metadatos por `BROKER` con `operador.properties`: sin contraseña.
- **`kafka-ui` con su usuario** de solo lectura y solo el certificado de la CA (no tiene clave propia). `KAFKA_CLUSTERS_0_READONLY` quita los botones de escribir de la interfaz, pero **quien lo impide de verdad son las ACLs** (§6.3).

## 3. Usuarios y ACLs como código: `infra/kafka/aprovisionar.py`

Un *script* con su dependencia en la cabecera (PEP 723), como `crear.py`: `uv run infra/kafka/aprovisionar.py …` en tu equipo y en el CI, y `python aprovisionar.py aplicar` en el contenedor `kafka-admin` (que ya tiene confluent-kafka). Lo importan también los tests de los dos proyectos:

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["confluent-kafka==2.16.0"]
# ///
"""infra/kafka/aprovisionar.py — los usuarios SCRAM y las ACLs de Kafka, como código (módulo 121)

    uv run infra/kafka/aprovisionar.py desarrollo                  # contraseñas de desarrollo (las que falten) y los
                                                                   # .env de cada pieza → infra/local/kafka/
    uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka   # desarrollo y CI, con el broker arrancado
    python aprovisionar.py aplicar                                 # producción: contenedor kafka-admin (compose.prod.yaml)
    uv run infra/kafka/aprovisionar.py comprobar --desde …         # qué cambiaría, sin cambiar nada (exit 1 si algo)

Conecta como `admin` (el único super user además del propio broker) y deja el broker como dice el catálogo de abajo:

- Un usuario SCRAM-SHA-512 por servicio. El broker guarda solo un *salted hash* (con su sal y 8192 iteraciones): ni
  el broker ni sus metadatos tienen la contraseña. La calcula el cliente (librdkafka, en esta máquina) y no viaja en
  ninguna línea de órdenes. Si la que hay ya vale (se prueba a conectar con ella), no se toca.
- Las ACLs de cada usuario, EXACTAS: las que faltan se crean y las que sobran se borran. Una ACL puesta a mano a un
  usuario del catálogo desaparece en el siguiente despliegue. Con --podar, también los usuarios y las ACLs de
  principales que no son del catálogo (los de los tests que se quedaron a medias, el usuario viejo de una rotación).

En cada entorno solo existen los usuarios cuya contraseña se da: en producción no hay kafka-ui.

Por qué este script y no `kafka-configs.sh` + `kafka-acls.sh`: lee el estado y aplica la DIFERENCIA (idempotente, y lo
que sobra se va), lo pueden importar los tests (las mismas ACLs sobre topics de usar y tirar), las contraseñas no
pasan por argv (`--add-config 'SCRAM-SHA-512=[password=…]'` se ve en `ps`) y cada orden no arranca una JVM. Es la
misma biblioteca que usan el relay y estadísticas (confluent-kafka 2.16, con librdkafka).

Los nombres de los topics son los de `manage.py crear_topics` (backend/eventos/infrastructure/messaging/kafka.py) y los
de los grupos, los de estadísticas (estadisticas/ajustes.py): un test de Django comprueba que coinciden.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from confluent_kafka import KafkaException
from confluent_kafka.admin import (
    AclBinding,
    AclBindingFilter,
    AclOperation,
    AclPermissionType,
    AdminClient,
    ResourcePatternType,
    ResourceType,
    ScramCredentialInfo,
    ScramMechanism,
    UserScramCredentialDeletion,
    UserScramCredentialUpsertion,
)

RAIZ = Path(__file__).resolve().parents[2]
DESARROLLO = RAIZ / "infra" / "local" / "kafka"  # en .gitignore
CA_DESARROLLO = RAIZ / "infra" / "local" / "ca" / "ca" / "ca.crt"  # la CA de desarrollo del 120 (infra/ca/crear.py)
ADMIN = "admin"  # super.users (infra/kafka/broker.env): lo crea el broker al formatear (infra/kafka/arrancar.sh)
BROKER = "kafka"  # el propio broker (mTLS en BROKER y CONTROLLER): tampoco es del catálogo
ITERACIONES = 8192  # SCRAM: entre 4096 (el mínimo de Kafka) y 16384 (su máximo); las mismas que el admin (arrancar.sh)


# ── El catálogo ──
@dataclass(frozen=True)
class Nombres:
    """Los recursos de Gastos en Kafka. Los tests usan otros (topics y grupos de usar y tirar) con las MISMAS ACLs."""

    movimientos: str = "gastos.movimientos"
    membresias: str = "gastos.membresias"
    sesiones: str = "gastos.sesiones"
    aparcados: str = "estadisticas.aparcados"  # la dead letter queue de estadísticas (la crea crear_topics)
    grupo: str = "estadisticas"  # el consumer group de estadísticas
    grupo_reintentos: str = "estadisticas-reintentos"  # el de `python -m estadisticas.reintentar`

    @property
    def eventos(self) -> tuple[str, str, str]:
        return (self.movimientos, self.membresias, self.sesiones)


@dataclass(frozen=True)
class Permiso:
    recurso: str  # "topic", "group" o "cluster"
    nombre: str  # "*" (literal) es cualquiera
    operaciones: tuple[str, ...]  # READ, WRITE, DESCRIBE, DELETE, DESCRIBE_CONFIGS… (AclOperation)


def _relay(n: Nombres) -> list[Permiso]:
    # Escribir los eventos del outbox, y nada más: ni leerlos, ni crear topics, ni la DLQ de estadísticas. DESCRIBE va
    # implícito en WRITE; se escribe para que `kafka-acls.sh --list` lo diga claro. El productor es idempotente
    # (enable.idempotence) y no necesita IdempotentWrite sobre el clúster: desde Kafka 3.0 (KIP-679) basta WRITE en un
    # topic (test_el_relay_es_idempotente_sin_permisos_de_cluster)
    return [Permiso("topic", t, ("WRITE", "DESCRIBE")) for t in n.eventos]


def _estadisticas(n: Nombres) -> list[Permiso]:
    return [
        *(Permiso("topic", t, ("READ", "DESCRIBE")) for t in n.eventos),
        # Su DLQ: aparcar (WRITE) y reintentar los aparcados (READ). Crearla no: la crea crear_topics
        Permiso("topic", n.aparcados, ("READ", "WRITE", "DESCRIBE")),
        # Su grupo: consumir y confirmar offsets (READ, que incluye DESCRIBE: la métrica del retraso). DELETE: reconstruir
        # la proyección borra el grupo para volver a leer desde el principio (`python -m estadisticas.reconstruir`)
        Permiso("group", n.grupo, ("READ", "DELETE")),
        Permiso("group", n.grupo_reintentos, ("READ",)),
    ]


def _kafka_ui(_n: Nombres) -> list[Permiso]:
    # El panel de desarrollo: ver topics, mensajes, grupos y la configuración; nunca escribir, crear ni borrar
    return [
        Permiso("topic", "*", ("READ", "DESCRIBE", "DESCRIBE_CONFIGS")),
        Permiso("group", "*", ("DESCRIBE",)),
        Permiso("cluster", "kafka-cluster", ("DESCRIBE", "DESCRIBE_CONFIGS")),
    ]


# usuario → (qué es, sus permisos). Un usuario por servicio lógico, no por proceso: la API, el consumidor y los
# comandos de estadísticas son todos `estadisticas`
ROLES: dict[str, Callable[[Nombres], list[Permiso]]] = {
    "relay": _relay,
    "estadisticas": _estadisticas,
    "kafka-ui": _kafka_ui,
}
USUARIOS: dict[str, str] = {"gastos-relay": "relay", "estadisticas": "estadisticas", "kafka-ui": "kafka-ui"}


def permisos(usuario: str, nombres: Nombres | None = None, rol: str | None = None) -> list[Permiso]:
    """Los permisos de un usuario del catálogo (o de `rol`, para un usuario de prueba con otro nombre)."""
    return ROLES[rol or USUARIOS[usuario]](nombres or Nombres())


def enlaces(usuario: str, lista: list[Permiso]) -> set[AclBinding]:
    """Permiso → AclBinding de confluent-kafka: ALLOW, desde cualquier host, patrón LITERAL."""
    tipos = {"topic": ResourceType.TOPIC, "group": ResourceType.GROUP, "cluster": ResourceType.BROKER}
    return {
        AclBinding(
            tipos[p.recurso],
            p.nombre,
            ResourcePatternType.LITERAL,
            f"User:{usuario}",
            "*",
            AclOperation[op],
            AclPermissionType.ALLOW,
        )
        for p in lista
        for op in p.operaciones
    }


# ── Las contraseñas ──
def variable(usuario: str) -> str:
    """gastos-relay → KAFKA_CONTRASENA_GASTOS_RELAY: la variable con su contraseña (la del entorno de kafka-admin)."""
    return "KAFKA_CONTRASENA_" + usuario.upper().replace("-", "_")


def leer_env(ruta: Path) -> dict[str, str]:
    """Un .env sencillo (CLAVE=valor, sin comillas ni comentarios al final), sin pasar por el entorno del proceso."""
    valores = {}
    for linea in ruta.read_text().splitlines():
        if linea.strip() and not linea.lstrip().startswith("#"):
            clave, _, valor = linea.partition("=")
            valores[clave.strip()] = valor.strip()
    return valores


def contrasenas(entorno: dict[str, str]) -> dict[str, str]:
    """{usuario: contraseña} de los del catálogo que tienen la suya en el entorno (los demás no existen aquí)."""
    return {u: entorno[variable(u)] for u in USUARIOS if entorno.get(variable(u))}


# ── La conexión ──
def config(bootstrap: str, usuario: str, contrasena: str, ca: str | Path) -> dict:
    """Lo mismo que usan el relay y estadísticas: SASL_SSL, SCRAM-SHA-512, solo nuestra CA y el nombre comprobado."""
    if not contrasena:
        raise SystemExit(f"Falta la contraseña de Kafka de {usuario}")
    if not Path(ca).is_file():
        raise SystemExit(f"No existe la CA de Kafka: {ca} (uv run infra/ca/crear.py desarrollo)")
    return {
        "bootstrap.servers": bootstrap,
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-512",
        "sasl.username": usuario,
        "sasl.password": contrasena,
        "ssl.ca.location": str(ca),
        "ssl.endpoint.identification.algorithm": "https",
        "client.id": "gastos-aprovisionar",
    }


def puede_conectar(base: dict, usuario: str, contrasena: str, timeout: float = 5) -> bool:
    """¿Autentica `usuario` con `contrasena`? (Sin ACLs basta: pedir metadatos no necesita ninguna.)"""
    errores: list = []
    cliente = AdminClient(
        {**base, "sasl.username": usuario, "sasl.password": contrasena, "log_level": 0, "error_cb": errores.append}
    )
    try:
        cliente.list_topics(timeout=timeout)
        return True
    except KafkaException:
        return False


# ── El plan: lo que hay frente a lo que tiene que haber ──
@dataclass
class Plan:
    usuarios_nuevos: dict[str, str] = field(default_factory=dict)  # usuario → contraseña (crear o cambiar)
    usuarios_al_dia: list[str] = field(default_factory=list)
    usuarios_sobrantes: list[str] = field(default_factory=list)
    acls_nuevas: set[AclBinding] = field(default_factory=set)
    acls_sobrantes: set[AclBinding] = field(default_factory=set)

    def vacio(self) -> bool:
        return not (self.usuarios_nuevos or self.usuarios_sobrantes or self.acls_nuevas or self.acls_sobrantes)


def acls_de(admin: AdminClient, usuario: str | None) -> set[AclBinding]:
    filtro = AclBindingFilter(
        ResourceType.ANY,
        None,
        ResourcePatternType.ANY,
        f"User:{usuario}" if usuario else None,
        None,
        AclOperation.ANY,
        AclPermissionType.ANY,
    )
    return set(admin.describe_acls(filtro, request_timeout=15).result())


def _usuarios_scram(admin: AdminClient) -> set[str]:
    return set(admin.describe_user_scram_credentials(request_timeout=15).result())


def planificar(
    admin: AdminClient,
    base: dict,
    claves: dict[str, str],
    *,
    nombres: Nombres | None = None,
    roles: dict[str, str] | None = None,
    podar: bool = False,
) -> Plan:
    """`claves`: {usuario: contraseña} de los que tienen que existir; `roles`: {usuario: rol} si no son los del
    catálogo (los tests). Sin `podar`, lo que no es de estos usuarios no se mira."""
    roles = roles or {u: USUARIOS[u] for u in claves}
    plan = Plan()
    existentes = _usuarios_scram(admin)
    for usuario, contrasena in claves.items():
        if usuario in existentes and puede_conectar(base, usuario, contrasena):
            plan.usuarios_al_dia.append(usuario)
        else:
            plan.usuarios_nuevos[usuario] = contrasena
    for usuario, rol in roles.items():
        deseadas = enlaces(usuario, permisos(usuario, nombres, rol))
        actuales = acls_de(admin, usuario)
        plan.acls_nuevas |= deseadas - actuales
        plan.acls_sobrantes |= actuales - deseadas
    if podar:
        conocidos = set(roles) | {ADMIN, BROKER}
        plan.usuarios_sobrantes = sorted(existentes - conocidos)
        plan.acls_sobrantes |= {a for a in acls_de(admin, None) if a.principal.removeprefix("User:") not in conocidos}
    return plan


def ejecutar(admin: AdminClient, plan: Plan) -> None:
    if plan.usuarios_nuevos:
        info = ScramCredentialInfo(ScramMechanism.SCRAM_SHA_512, ITERACIONES)
        cambios = [UserScramCredentialUpsertion(u, info, c.encode()) for u, c in plan.usuarios_nuevos.items()]
        for f in admin.alter_user_scram_credentials(cambios, request_timeout=15).values():
            f.result()
    if plan.acls_nuevas:
        for f in admin.create_acls(list(plan.acls_nuevas), request_timeout=15).values():
            f.result()
    if plan.acls_sobrantes:
        # Un filtro EXACTO por ACL: borra esa y ninguna más
        filtros = [
            AclBindingFilter(
                a.restype, a.name, a.resource_pattern_type, a.principal, a.host, a.operation, a.permission_type
            )
            for a in plan.acls_sobrantes
        ]
        for f in admin.delete_acls(filtros, request_timeout=15).values():
            f.result()
    if plan.usuarios_sobrantes:
        borrar = [UserScramCredentialDeletion(u, ScramMechanism.SCRAM_SHA_512) for u in plan.usuarios_sobrantes]
        for f in admin.alter_user_scram_credentials(borrar, request_timeout=15).values():
            f.result()


def esperar_credencial(base: dict, usuario: str, contrasena: str, limite: float = 15) -> None:
    """Una credencial SCRAM nueva llega al broker por sus metadatos: unos milisegundos después de aceptarla."""
    fin = time.monotonic() + limite
    while not puede_conectar(base, usuario, contrasena, timeout=2):
        if time.monotonic() > fin:
            raise TimeoutError(f"{usuario}: la credencial SCRAM no se ha activado en {limite:.0f} s")
        time.sleep(0.2)


def _texto(a: AclBinding) -> str:
    recurso = "cluster" if a.restype == ResourceType.BROKER else a.restype.name.lower()  # BROKER es el clúster
    return f"{a.principal} {a.operation.name} {recurso} {a.name}"


def resumen(plan: Plan) -> list[str]:
    """Lo que hace el plan, sin contraseñas."""
    lineas = [f"usuario {u}: contraseña al día" for u in sorted(plan.usuarios_al_dia)]
    lineas += [f"usuario {u}: credencial SCRAM-SHA-512 nueva" for u in sorted(plan.usuarios_nuevos)]
    lineas += [f"usuario {u}: se borra (no es del catálogo)" for u in plan.usuarios_sobrantes]
    lineas += [f"+ ACL {_texto(a)}" for a in sorted(plan.acls_nuevas, key=_texto)]
    lineas += [f"- ACL {_texto(a)}" for a in sorted(plan.acls_sobrantes, key=_texto)]
    return lineas


# ── Desarrollo: las contraseñas y los .env de cada pieza ──
def _escribir(ruta: Path, contenido: str) -> None:
    temporal = ruta.with_name(f".{ruta.name}.nuevo")
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(contenido)
    os.replace(temporal, ruta)


def preparar_desarrollo(salida: Path | None = None) -> list[Path]:
    """contrasenas.env (la fuente: se generan las que falten y nunca se cambian las que hay) y, a partir de ella, el
    .env de cada pieza. Todo 0600 en un directorio 0700, fuera del repositorio."""
    salida = salida or DESARROLLO
    salida.mkdir(parents=True, exist_ok=True)
    os.chmod(salida, 0o700)
    fuente = salida / "contrasenas.env"
    valores = leer_env(fuente) if fuente.exists() else {}
    for clave in ["KAFKA_ADMIN_CONTRASENA", *(variable(u) for u in USUARIOS)]:
        valores.setdefault(clave, secrets.token_urlsafe(24))  # 32 caracteres [A-Za-z0-9_-]
    cabecera = "# Generado por infra/kafka/aprovisionar.py desarrollo: contraseñas SOLO de desarrollo, fuera del repo\n"
    v = valores
    ui = f'org.apache.kafka.common.security.scram.ScramLoginModule required username="kafka-ui" password="{v[variable("kafka-ui")]}";'
    archivos = {
        "contrasenas.env": "".join(f"{k}={x}\n" for k, x in sorted(v.items())),
        # El broker: solo la del admin, para formatear la primera vez (arrancar.sh)
        "broker.env": f"ADMIN_CONTRASENA={v['KAFKA_ADMIN_CONTRASENA']}\n",
        # Django: crear_topics como admin, y el relay con su usuario (config/settings/dev.py y test.py los leen)
        "admin.env": f"KAFKA_ADMIN_USUARIO={ADMIN}\nKAFKA_ADMIN_CONTRASENA={v['KAFKA_ADMIN_CONTRASENA']}\n",
        "relay.env": f"KAFKA_USUARIO=gastos-relay\nKAFKA_CONTRASENA={v[variable('gastos-relay')]}\n",
        # Estadísticas (estadisticas/ajustes.py lo lee después de su .env)
        "estadisticas.env": f"KAFKA_USUARIO=estadisticas\nKAFKA_CONTRASENA={v[variable('estadisticas')]}\n",
        # kafka-ui (compose.eventos.yaml): su JAAS, con su usuario de solo lectura
        "kafka-ui.env": f"KAFKA_CLUSTERS_0_PROPERTIES_SASL_JAAS_CONFIG={ui}\n",
    }
    escritos = []
    for nombre, contenido in archivos.items():
        _escribir(salida / nombre, cabecera + contenido)
        escritos.append(salida / nombre)
    return escritos


# ── Órdenes ──
def _origen(args) -> tuple[dict, dict[str, str]]:
    """(config del admin, {usuario: contraseña}) del directorio de desarrollo o del entorno (producción)."""
    if args.desde:
        entorno = leer_env(Path(args.desde) / "contrasenas.env")
        ca = args.ca or os.environ.get("KAFKA_CA") or CA_DESARROLLO
    else:
        entorno = dict(os.environ)
        ca = args.ca or os.environ.get("KAFKA_CA", "")
        if not ca:
            raise SystemExit("Falta KAFKA_CA (el certificado de la CA interna)")
    bootstrap = args.bootstrap or os.environ.get("KAFKA_BOOTSTRAP_SERVERS") or "localhost:9092"
    return config(bootstrap, ADMIN, entorno.get("KAFKA_ADMIN_CONTRASENA", ""), ca), contrasenas(entorno)


def _orden_desarrollo(_args) -> int:
    for ruta in preparar_desarrollo():
        print(ruta.relative_to(RAIZ))
    return 0


def _orden_aplicar(args, *, solo_mirar: bool = False) -> int:
    base, claves = _origen(args)
    admin = AdminClient(base)
    try:
        plan = planificar(admin, base, claves, podar=args.podar)
    except KafkaException as e:
        print(f"❌ No se puede hablar con Kafka como {ADMIN}: {e.args[0].str()}", file=sys.stderr)
        return 2
    for linea in resumen(plan):
        print(linea)
    if solo_mirar:
        return 0 if plan.vacio() else 1
    ejecutar(admin, plan)
    for usuario, contrasena in plan.usuarios_nuevos.items():
        esperar_credencial(base, usuario, contrasena)
    print("✅ Kafka al día" if not plan.vacio() else "✅ Nada que cambiar")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Usuarios SCRAM y ACLs de Kafka (módulo 121)")
    ordenes = p.add_subparsers(dest="orden", required=True)
    ordenes.add_parser("desarrollo", help="contraseñas de desarrollo y los .env de cada pieza en infra/local/kafka/")
    for nombre, ayuda in (("aplicar", "deja usuarios y ACLs como dice el catálogo"), ("comprobar", "solo lo muestra")):
        o = ordenes.add_parser(nombre, help=ayuda)
        o.add_argument("--desde", help="directorio con contrasenas.env (desarrollo); sin él, el entorno")
        o.add_argument("--bootstrap", help="por defecto KAFKA_BOOTSTRAP_SERVERS o localhost:9092")
        o.add_argument("--ca", help="por defecto KAFKA_CA (en desarrollo, la CA de infra/local/ca)")
        o.add_argument("--podar", action="store_true", help="borra también usuarios y ACLs que no son del catálogo")
    args = p.parse_args(argv)
    if args.orden == "desarrollo":
        return _orden_desarrollo(args)
    return _orden_aplicar(args, solo_mirar=args.orden == "comprobar")


if __name__ == "__main__":
    sys.exit(main())
```

Lo que hay que saber leer:

- **El catálogo** son tres funciones (`_relay`, `_estadisticas`, `_kafka_ui`), una por rol, que reciben los **nombres** (`Nombres`). En producción, los de Gastos; en los tests, *topics* y grupos de usar y tirar **con las mismas ACLs**. Lo que se prueba es lo que se despliega.
- **`USUARIOS`**: un usuario por servicio lógico. `admin` y `kafka` no están en el catálogo: los crean el formateo y el certificado, y `--podar` no los toca nunca.
- **`planificar` lee el estado y calcula la diferencia**; `ejecutar` la aplica. Las ACLs de cada usuario del catálogo quedan **exactas** (las de más se borran). Las de otros *principals* solo se miran con `--podar`.
- **"Contraseña al día" = se prueba a entrar con ella** (`puede_conectar`). Si entra, no se toca: el despliegue no reescribe credenciales que ya valen, y el plan queda vacío.
- **`UserScramCredentialUpsertion`**: la sal y el *hash* los calcula librdkafka **en esta máquina**. Al *broker* no viaja la contraseña, sino su derivada (la sal y la *SaltedPassword*), y no pasa por ninguna línea de órdenes.
- **`esperar_credencial`**: una credencial nueva llega al *broker* por sus metadatos unos milisegundos después de aceptarse. El *script* espera a poder entrar con ella antes de decir que ha terminado.
- **`resumen` nunca lleva contraseñas**, y hay un test que lo comprueba (§7.1).
- **`desarrollo`** genera las contraseñas que falten (32 caracteres `[A-Za-z0-9_-]`; **las que hay no cambian**, porque el *broker* ya las tiene) y escribe el `.env` de cada pieza: el del *broker* (solo la del administrador, para formatear), `admin.env` y `relay.env` (Django), `estadisticas.env` y `kafka-ui.env` (con su JAAS). Todos en 0600, en un directorio 0700 fuera del repositorio:

```diff
diff --git a/.gitignore b/.gitignore
index af9ea1e..e3da520 100644
--- a/.gitignore
+++ b/.gitignore
@@ -4,3 +4,5 @@
 __pycache__/
 # Módulo 120: la CA de desarrollo y sus certificados (uv run infra/ca/crear.py desarrollo): claves, nunca en el repo
 infra/local/ca/
+# Módulo 121: las contraseñas de Kafka de desarrollo (uv run infra/kafka/aprovisionar.py desarrollo)
+infra/local/kafka/
```

Con el *broker* de desarrollo arrancado y los usuarios ya creados, `comprobar` no encuentra nada que cambiar:

```text
$ uv run infra/kafka/aprovisionar.py comprobar --desde infra/local/kafka
usuario estadisticas: contraseña al día
usuario gastos-relay: contraseña al día
usuario kafka-ui: contraseña al día
exit=0
```

## 4. Los clientes

Todos los clientes de Kafka de Gastos se conectan igual: `SASL_SSL`, `SCRAM-SHA-512`, **su** usuario, **solo nuestra CA** y el nombre del *broker* comprobado. Y ninguno se conecta "como sea": sin usuario, contraseña o CA, el proceso **no arranca**.

### 4.1 Django: el *relay* y `crear_topics`

En Django hay dos clientes de Kafka, cada uno con su usuario:

- **El *relay*** (`publicar_eventos`): `KAFKA_USUARIO` y `KAFKA_CONTRASENA`, el usuario `gastos-relay`.
- **`crear_topics`**: `KAFKA_ADMIN_USUARIO` y `KAFKA_ADMIN_CONTRASENA`, el administrador.

Ninguna tiene valor por defecto. `KAFKA_CA` es el `ca.crt` del directorio de TLS de `gastos-backend` (el del 120):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -676,6 +676,34 @@ MAQUETADOR_SOMBRA_MUESTREO = env.float("MAQUETADOR_SOMBRA_MUESTREO", default=1.0
 
 # ── Eventos: outbox → Kafka (módulo 85) ──
 KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="localhost:9092")
+
+
+def credenciales_kafka() -> tuple[str, str, str, str]:
+    """Módulo 121: SASL_SSL con SCRAM-SHA-512 y un usuario por proceso. El relay (KAFKA_USUARIO, KAFKA_CONTRASENA: en
+    producción, solo en su contenedor, .env.relay) y crear_topics, que es el administrador (KAFKA_ADMIN_*: solo en el
+    contenedor kafka-admin). La web y los workers no tienen ninguna. Sin valores por defecto: el relay y crear_topics no
+    arrancan sin las suyas (eventos/infrastructure/messaging/kafka.py). En desarrollo, las de infra/local/kafka/
+    (dev.py)."""
+    return (
+        env("KAFKA_USUARIO", default=""),
+        env("KAFKA_CONTRASENA", default=""),
+        env("KAFKA_ADMIN_USUARIO", default=""),
+        env("KAFKA_ADMIN_CONTRASENA", default=""),
+    )
+
+
+def leer_kafka_de_desarrollo(*archivos: str) -> None:
+    """Las credenciales de desarrollo (uv run infra/kafka/aprovisionar.py desarrollo), fuera del repositorio. Lo que ya
+    esté en el entorno (o en .env) manda."""
+    for archivo in archivos:
+        ruta = BASE_DIR.parent / "infra" / "local" / "kafka" / archivo
+        if ruta.is_file():
+            environ.Env.read_env(ruta)
+
+
+KAFKA_USUARIO, KAFKA_CONTRASENA, KAFKA_ADMIN_USUARIO, KAFKA_ADMIN_CONTRASENA = credenciales_kafka()
+# La CA con la que se comprueba el certificado del broker: la interna del 120 (el ca.crt de gastos-backend)
+KAFKA_CA = env("KAFKA_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
 # ¿Fallar si un evento se guarda fuera de transaction.atomic()? En dev y tests sí (dev.py, test.py);
 # en producción se registra el error y se sigue: perder el evento es malo, tirar la petición, peor.
 EVENTOS_EXIGIR_TRANSACCION = False
```

En desarrollo, las de `infra/local/kafka/` (lo que ya esté en el entorno o en `.env` manda):

```diff
diff --git a/backend/config/settings/dev.py b/backend/config/settings/dev.py
index 16eeb00..1237e73 100644
--- a/backend/config/settings/dev.py
+++ b/backend/config/settings/dev.py
@@ -28,4 +28,7 @@ STORAGES["default"] = {
 }
 
 EVENTOS_EXIGIR_TRANSACCION = True  # módulo 85: un evento fuera de atomic() falla en desarrollo
+# Módulo 121: el relay y crear_topics, con las credenciales de desarrollo de infra/local/kafka/
+leer_kafka_de_desarrollo("relay.env", "admin.env")
+KAFKA_USUARIO, KAFKA_CONTRASENA, KAFKA_ADMIN_USUARIO, KAFKA_ADMIN_CONTRASENA = credenciales_kafka()
 EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus eventos) falla en desarrollo
```

En los tests, **solo la del administrador**, y el *relay* sin credenciales: cada test que lo necesita le da las de un usuario de usar y tirar (§7.1). La CA es la de desarrollo, porque los tests van contra el *broker* de desarrollo:

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -48,6 +48,13 @@ CLIENTE_DE_SERVICIO["token_url"] = "http://testserver/api/oauth/token/"
 # Módulo 120: el certificado de cliente de gastos-backend, de una CA nueva en cada ejecución (core/tests/pki.py, con
 # infra/ca/crear.py): los tests del maquetador y de estadísticas montan sus servidores con la misma CA
 GASTOS_BACKEND_TLS_DIR = str(pki.directorio() / "backend")
+# Módulo 121: los tests de Kafka van contra el broker de desarrollo (compose.eventos.yaml; en el CI, el mismo): su CA es
+# la de desarrollo y solo se conectan como admin, que crea para cada test sus topics, sus usuarios y sus ACLs. El relay
+# no tiene credenciales: cada test le da las de un usuario de usar y tirar (eventos/tests/infrastructure/kafka/)
+leer_kafka_de_desarrollo("admin.env")
+_, _, KAFKA_ADMIN_USUARIO, KAFKA_ADMIN_CONTRASENA = credenciales_kafka()
+KAFKA_USUARIO = KAFKA_CONTRASENA = ""
+KAFKA_CA = env("KAFKA_CA", default=str(BASE_DIR.parent / "infra" / "local" / "ca" / "ca" / "ca.crt"))
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
 SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
```

Los clientes:

```diff
diff --git a/backend/eventos/infrastructure/messaging/kafka.py b/backend/eventos/infrastructure/messaging/kafka.py
index f23d175..01e7ab5 100644
--- a/backend/eventos/infrastructure/messaging/kafka.py
+++ b/backend/eventos/infrastructure/messaging/kafka.py
@@ -1,10 +1,21 @@
-# eventos/infrastructure/messaging/kafka.py — los clientes y los topics de Kafka (módulos 85 y 88)
+# eventos/infrastructure/messaging/kafka.py — los clientes y los topics de Kafka (módulos 85, 88 y 121)
 #
 # confluent-kafka envuelve librdkafka, el cliente en C de referencia.
+#
+# Módulo 121: SASL_SSL. El broker se identifica con su certificado de la CA interna (el cliente comprueba la CA y el
+# nombre) y el cliente, con SU usuario SCRAM: el relay escribe los eventos; crear_topics es el administrador. Nadie se
+# conecta sin credenciales ni en claro, tampoco en desarrollo.
+import logging
+from pathlib import Path
+
+from confluent_kafka import KafkaError
 from django.conf import settings
+from django.core.exceptions import ImproperlyConfigured
 
 from eventos.domain.services.mensajes import MEMBRESIAS, MOVIMIENTOS, SESIONES
 
+logger = logging.getLogger(__name__)
+
 # ── Los topics (los crea `manage.py crear_topics`: el broker tiene desactivada la creación automática) ──
 # Topics COMPACTADOS: Kafka guarda, para cada clave, al menos el ÚLTIMO mensaje (y borra los anteriores
 # poco a poco). Con la clave = id del objeto, el topic es una copia del estado actual de todos los
@@ -35,19 +46,48 @@ TOPICS = {
 }
 
 
-def config_base() -> dict:
+def config_base(usuario: str, contrasena: str, *, variables: str = "KAFKA_USUARIO y KAFKA_CONTRASENA") -> dict:
+    """La conexión de un cliente: SASL_SSL con SCRAM-SHA-512, solo nuestra CA y el nombre del broker comprobado. Sin
+    usuario, contraseña o CA no hay cliente: ImproperlyConfigured (el proceso no arranca)."""
+    if not usuario or not contrasena:
+        raise ImproperlyConfigured(
+            f"Kafka: faltan {variables} (en desarrollo, uv run infra/kafka/aprovisionar.py desarrollo)"
+        )
+    ca = Path(settings.KAFKA_CA)
+    if not ca.is_file():
+        raise ImproperlyConfigured(f"KAFKA_CA={ca}: no existe (el certificado de la CA interna, módulo 120)")
     return {
         "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
-        "client.id": "gastos-django",
+        "security.protocol": "SASL_SSL",
+        "sasl.mechanism": "SCRAM-SHA-512",
+        "sasl.username": usuario,
+        "sasl.password": contrasena,
+        # Solo nuestra CA (no las del sistema): un certificado de una CA pública para "kafka" no vale
+        "ssl.ca.location": str(ca),
+        # El nombre al que se conecta tiene que estar en el SAN del certificado (es el valor por defecto de librdkafka
+        # desde la 2.0; aquí, explícito: quitarlo tiene que verse en una revisión)
+        "ssl.endpoint.identification.algorithm": "https",
+        "error_cb": _error,
     }
 
 
+def _error(error: KafkaError) -> None:
+    """Los errores del cliente que no van ligados a un mensaje. Una credencial rechazada no se arregla reintentando:
+    al log como error, con su texto (no lleva la contraseña)."""
+    if error.code() in (KafkaError._AUTHENTICATION, KafkaError.SASL_AUTHENTICATION_FAILED):
+        logger.error("Kafka rechaza las credenciales: %s", error.str())
+    else:
+        logger.warning("Kafka: %s", error.str())
+
+
 def productor():
+    """El del relay del outbox, con SU usuario (KAFKA_USUARIO): solo puede escribir en los topics de eventos."""
     from confluent_kafka import Producer
 
     return Producer(
         {
-            **config_base(),
+            **config_base(settings.KAFKA_USUARIO, settings.KAFKA_CONTRASENA),
+            "client.id": "gastos-relay",
             # Idempotente: si un envío se reintenta (se cortó la red tras llegar al broker), el broker
             # descarta la copia. Sin duplicados por reintentos y con el orden de la partición intacto.
             # Implica acks=all: el broker confirma cuando el mensaje está en todas las réplicas en sincronía.
@@ -61,6 +101,12 @@ def productor():
 
 
 def admin():
+    """El de crear_topics: el administrador de Kafka (KAFKA_ADMIN_USUARIO), solo en el contenedor kafka-admin."""
     from confluent_kafka.admin import AdminClient
 
-    return AdminClient(config_base())
+    config = config_base(
+        settings.KAFKA_ADMIN_USUARIO,
+        settings.KAFKA_ADMIN_CONTRASENA,
+        variables="KAFKA_ADMIN_USUARIO y KAFKA_ADMIN_CONTRASENA",
+    )
+    return AdminClient({**config, "client.id": "gastos-crear-topics"})
```

- **`config_base(usuario, contrasena)`** es lo común, y lanza `ImproperlyConfigured` si falta algo: `publicar_eventos` y `crear_topics` no arrancan, en lugar de conectarse sin identidad y fallar más tarde.
- **`ssl.ca.location`: solo nuestra CA**, no las del sistema. Un certificado de una CA pública para `kafka` no vale.
- **`ssl.endpoint.identification.algorithm=https`**, explícito aunque es el valor por defecto de librdkafka desde la 2.0: quitarlo tiene que verse en una revisión.
- **`_error`**: una credencial rechazada no se arregla reintentando. Va al *log* como **error**, con el texto de librdkafka (que no lleva la contraseña). El resto de errores de conexión, como aviso.
- **Un `client.id` por papel** (`gastos-relay`, `gastos-crear-topics`): en los *logs* del *broker* se ve quién es quién.

La web y los *workers* no llaman a `productor()` ni a `admin()`: no necesitan credenciales de Kafka, y en producción no las tienen (§5).

### 4.2 Estadísticas: `infrastructure/kafka/conexion.py`

En estadísticas hay cinco clientes de Kafka: el consumidor, la DLQ, `reintentar`, `reconstruir` y la métrica del retraso. Todos con el usuario `estadisticas`. Los ajustes, sin valores por defecto. En desarrollo, las credenciales salen de `../infra/local/kafka/estadisticas.env`, que se lee antes que el `.env`:

```diff
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -8,7 +8,9 @@ from pydantic_settings import BaseSettings, SettingsConfigDict
 
 
 class Ajustes(BaseSettings):
-    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
+    # Módulo 121: antes que .env, las credenciales de Kafka de desarrollo (uv run infra/kafka/aprovisionar.py
+    # desarrollo, fuera del repositorio). Manda lo último: .env, y por encima de los dos, el entorno
+    model_config = SettingsConfigDict(env_file=("../infra/local/kafka/estadisticas.env", ".env"), extra="ignore")
 
     # Su PROPIA base de datos: el servicio nunca lee la de Django (módulo 85, §1)
     database_url: str = "postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas"
@@ -17,6 +19,13 @@ class Ajustes(BaseSettings):
     db_iam: bool = False
     aws_region: str = "eu-west-1"
     kafka_bootstrap_servers: str = "localhost:9092"
+    # Módulo 121: SASL_SSL con SCRAM-SHA-512 y SU usuario, `estadisticas`: leer los eventos, su grupo y su DLQ (las ACLs
+    # de infra/kafka/aprovisionar.py). Sin valores por defecto: sin ellos no arrancan el consumidor ni los comandos
+    # (infrastructure/kafka/conexion.py). Y la CA interna (módulo 120), para comprobar el certificado del
+    # broker: en desarrollo, ../infra/local/ca/estadisticas/ca.crt (.env.example); en producción, /run/kafka/ca.crt
+    kafka_usuario: str = ""
+    kafka_contrasena: SecretStr = SecretStr("")
+    kafka_ca: Path | None = None
     kafka_grupo: str = "estadisticas"  # el consumer group: Kafka guarda por él hasta dónde ha leído
     topic_movimientos: str = "gastos.movimientos"
     topic_membresias: str = "gastos.membresias"
```

```diff
diff --git a/estadisticas/.env.example b/estadisticas/.env.example
index 9abf51e..84a089d 100644
--- a/estadisticas/.env.example
+++ b/estadisticas/.env.example
@@ -1,6 +1,9 @@
 # Copia este archivo a .env (cp .env.example .env). Valores SOLO para desarrollo.
 DATABASE_URL=postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas
 KAFKA_BOOTSTRAP_SERVERS=localhost:9092
+# Módulo 121: SASL_SSL. La CA de desarrollo para el certificado del broker; el usuario y la contraseña los lee de
+# ../infra/local/kafka/estadisticas.env (uv run infra/kafka/aprovisionar.py desarrollo, desde la raíz)
+KAFKA_CA=../infra/local/ca/estadisticas/ca.crt
 # Las claves públicas de Django, de su JWKS (con el backend arrancado)
 JWT_JWKS_URL=http://localhost:8000/api/v1/auth/jwks/
 # Módulo 120: el listener interno (python -m estadisticas.interno, https://localhost:8443) con mTLS: su certificado y
```

La conexión, en un solo sitio:

```python
# estadisticas/infrastructure/kafka/conexion.py — cómo se conecta el servicio a Kafka (módulo 121)
#
# La usan todos sus clientes: el consumidor, la DLQ, reintentar, reconstruir y la métrica del retraso. SASL_SSL: el
# broker se identifica con su certificado de la CA interna (solo esa CA, y su nombre comprobado) y el servicio, con su
# usuario SCRAM-SHA-512. Sin credenciales o sin la CA, no hay cliente: el proceso no arranca.
from estadisticas.ajustes import Ajustes


class KafkaSinConfigurar(RuntimeError):
    """Faltan las credenciales de Kafka o la CA: el servicio no se conecta en claro ni sin identidad."""


def config_kafka(a: Ajustes) -> dict:
    contrasena = a.kafka_contrasena.get_secret_value()
    if not a.kafka_usuario or not contrasena:
        raise KafkaSinConfigurar(
            "Faltan KAFKA_USUARIO y KAFKA_CONTRASENA (en desarrollo, uv run infra/kafka/aprovisionar.py desarrollo)"
        )
    if a.kafka_ca is None or not a.kafka_ca.is_file():
        raise KafkaSinConfigurar(f"KAFKA_CA={a.kafka_ca}: hace falta el certificado de la CA interna (módulo 120)")
    return {
        "bootstrap.servers": a.kafka_bootstrap_servers,
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-512",
        "sasl.username": a.kafka_usuario,
        "sasl.password": contrasena,
        "ssl.ca.location": str(a.kafka_ca),  # solo nuestra CA, no las del sistema
        "ssl.endpoint.identification.algorithm": "https",  # el nombre del broker, en el SAN de su certificado
        "client.id": "estadisticas",
    }
```

- **`kafka_contrasena` es un `SecretStr`**: no sale en el `repr` de los ajustes ni en un *traceback* (hay un test).
- **`KafkaSinConfigurar`**: el equivalente del `ImproperlyConfigured` de Django. Sin credenciales o sin CA, no hay cliente.

🔎 **Por qué una capa nueva.** La usan el consumidor (`infrastructure.consumer`), la DLQ y el grupo (`infrastructure.messaging`) y la métrica (`infrastructure.metrics`). En el contrato de capas de import-linter (89), `metrics` no puede importar `messaging`, porque están al mismo nivel. La conexión va en su propia capa, `infrastructure.kafka` (el paquete nuevo, con su `__init__.py` vacío), **debajo** de los *adapters* de salida, y la pueden importar todos:

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
index d4ca2ac..1e51c4d 100644
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -83,6 +83,7 @@ layers = [
     "infrastructure.container", # composition root: monta los use cases con los adapters de salida
     "infrastructure.telemetry", # adapter de salida (trazas) que instrumenta la base de datos
     "infrastructure.database | infrastructure.messaging | infrastructure.metrics | infrastructure.clock | infrastructure.security", # adapters de salida (security: el JWKS de Django, módulo 90)
+    "infrastructure.kafka", # módulo 121: la conexión a Kafka (SASL_SSL, su usuario), común a consumer, messaging y metrics
     "application", # use cases (con sus DTOs), ports y shared
     "domain", # bo, vo, enums, exceptions, events, services, read_models, repositories (interfaces)
 ]
```

El consumidor y `reintentar`, con la conexión del servicio:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
index 08903a1..4288cb1 100644
--- a/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/consumer/consumidor_kafka.py
@@ -28,6 +28,7 @@ from estadisticas.domain.exceptions.esquema_desconocido_exception import Esquema
 from estadisticas.domain.services.interpretacion import ILEGIBLE
 from estadisticas.infrastructure import container
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_base_de_datos
+from estadisticas.infrastructure.kafka.conexion import config_kafka
 from estadisticas.infrastructure.messaging.aparcados_kafka import comprobar_topic
 from estadisticas.infrastructure.telemetry import telemetria
 
@@ -38,9 +39,8 @@ def crear_consumidor() -> Consumer:
     a = ajustes()
     return Consumer(
         {
-            "bootstrap.servers": a.kafka_bootstrap_servers,
+            **config_kafka(a),  # módulo 121: SASL_SSL con su usuario; sin credenciales, no arranca
             "group.id": a.kafka_grupo,
-            "client.id": "estadisticas",
             # Sin offset guardado para el grupo (la primera vez, o tras reconstruir): desde el principio
             "auto.offset.reset": "earliest",
             # Los offsets los confirmamos NOSOTROS, después de guardar en PostgreSQL. Con el autocommit,
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py b/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
index fab2dac..47fd019 100644
--- a/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/consumer/reintentos_kafka.py
@@ -21,6 +21,7 @@ from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dt
 from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
 from estadisticas.infrastructure import container
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_base_de_datos
+from estadisticas.infrastructure.kafka.conexion import config_kafka
 
 
 def a_mensaje_original(msg: Message) -> MensajeInputDTO:
@@ -44,7 +45,7 @@ def reintentar(espera_maxima: float = 30) -> int:
     a = ajustes()
     consumidor = Consumer(
         {
-            "bootstrap.servers": a.kafka_bootstrap_servers,
+            **config_kafka(a),  # módulo 121
             "group.id": f"{a.kafka_grupo}-reintentos",
             "enable.auto.commit": False,
         }
```

Los dos *adapters* de salida reciben la conexión (un `dict`) en lugar de la lista de servidores. `GrupoKafka.olvidar()` borra el grupo, y por eso el catálogo da `DELETE` sobre él:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/messaging/aparcados_kafka.py b/estadisticas/estadisticas/infrastructure/messaging/aparcados_kafka.py
index 5fa96b5..559548a 100644
--- a/estadisticas/estadisticas/infrastructure/messaging/aparcados_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/messaging/aparcados_kafka.py
@@ -22,15 +22,15 @@ def comprobar_topic(consumidor: Consumer, topic: str) -> None:
 
 
 class AparcadosKafka(IAparcados):
-    def __init__(self, servidores: str, topic: str):
-        self.servidores = servidores
+    def __init__(self, conexion: dict, topic: str):
+        self.conexion = conexion  # módulo 121: config_kafka() (SASL_SSL, su usuario)
         self.topic = topic
         self._productor: Producer | None = None  # se crea al aparcar el primero: casi nunca hace falta
         self._fallos: list[KafkaError] = []  # las entregas que han fallado desde el último confirmar()
 
     def _producir(self) -> Producer:
         if self._productor is None:
-            self._productor = Producer({"bootstrap.servers": self.servidores, "enable.idempotence": True})
+            self._productor = Producer({**self.conexion, "enable.idempotence": True})
         return self._productor
 
     def aparcar(self, mensaje: MensajeInputDTO, error: Exception) -> None:
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/messaging/grupo_kafka.py b/estadisticas/estadisticas/infrastructure/messaging/grupo_kafka.py
index bbbcda0..d2d7431 100644
--- a/estadisticas/estadisticas/infrastructure/messaging/grupo_kafka.py
+++ b/estadisticas/estadisticas/infrastructure/messaging/grupo_kafka.py
@@ -8,14 +8,14 @@ from estadisticas.domain.exceptions.consumidor_activo_exception import Consumido
 
 
 class GrupoKafka(IGrupoDeConsumidores):
-    def __init__(self, servidores: str, grupo: str):
-        self.servidores = servidores
+    def __init__(self, conexion: dict, grupo: str):
+        self.conexion = conexion  # módulo 121: config_kafka(); borrar el grupo pide DELETE sobre él (su ACL)
         self.grupo = grupo
 
     def olvidar(self) -> None:
         """Borra el grupo en Kafka: sin offsets guardados, `auto.offset.reset=earliest` lo pondrá a leer desde
         el principio de los topics compactados, que guardan el último estado de cada movimiento."""
-        admin = AdminClient({"bootstrap.servers": self.servidores})
+        admin = AdminClient(self.conexion)
         try:
             admin.delete_consumer_groups([self.grupo], request_timeout=15)[self.grupo].result()
         except KafkaException as e:
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/container.py b/estadisticas/estadisticas/infrastructure/container.py
index 85039b2..48a27b7 100644
--- a/estadisticas/estadisticas/infrastructure/container.py
+++ b/estadisticas/estadisticas/infrastructure/container.py
@@ -86,6 +86,7 @@ from estadisticas.infrastructure.database.repositories.sesion_cerrada_query_serv
 )
 from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL
 from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import UnidadDeTrabajoSQL
+from estadisticas.infrastructure.kafka.conexion import config_kafka
 from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka
 from estadisticas.infrastructure.messaging.grupo_kafka import GrupoKafka
 from estadisticas.infrastructure.security.claves_de_django import ClavesDeDjango
@@ -199,7 +200,7 @@ def procesar_lote() -> IProcesarLoteUseCase:
         membresias=membresias,
         progreso=progreso,
         sesiones=sesiones,
-        aparcados=AparcadosKafka(a.kafka_bootstrap_servers, a.topic_dlq),
+        aparcados=AparcadosKafka(config_kafka(a), a.topic_dlq),  # módulo 121: su usuario, que puede escribir en su DLQ
         trazas=TrazasOTel(),
         topics={
             a.topic_movimientos: Topic.MOVIMIENTOS,
@@ -214,7 +215,7 @@ def reconstruir_proyeccion() -> IReconstruirProyeccionUseCase:
     movimientos, membresias = MovimientoCommandRepositorySQL(), MembresiaCommandRepositorySQL()
     progreso = ProgresoCommandRepositorySQL()
     return ReconstruirProyeccionUseCase(
-        grupo=GrupoKafka(a.kafka_bootstrap_servers, a.kafka_grupo),
+        grupo=GrupoKafka(config_kafka(a), a.kafka_grupo),
         uow=UnidadDeTrabajoSQL(movimientos, membresias, progreso),
         movimientos=movimientos,
         membresias=membresias,
```

Y la métrica del retraso (85), que monta su conexión **al registrarse**, es decir, al arrancar la API. Sin credenciales, la API con métricas no arranca: mejor eso que una gráfica vacía sin saber por qué. Leer los *offsets* del grupo pide `DESCRIBE` sobre él y sobre los *topics*, y lo da el `READ` del catálogo:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/metrics/retraso_consumidor.py b/estadisticas/estadisticas/infrastructure/metrics/retraso_consumidor.py
index 9d0d127..3459464 100644
--- a/estadisticas/estadisticas/infrastructure/metrics/retraso_consumidor.py
+++ b/estadisticas/estadisticas/infrastructure/metrics/retraso_consumidor.py
@@ -10,14 +10,16 @@ from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition
 from confluent_kafka.admin import AdminClient, OffsetSpec
 
 from estadisticas.ajustes import ajustes
+from estadisticas.infrastructure.kafka.conexion import config_kafka
 
 logger = logging.getLogger(__name__)
 
 
-def retraso(timeout: float = 5) -> dict[str, int]:
-    """{topic: mensajes pendientes de procesar por el grupo}, sumando sus particiones."""
+def retraso(timeout: float = 5, conexion: dict | None = None) -> dict[str, int]:
+    """{topic: mensajes pendientes de procesar por el grupo}, sumando sus particiones. Con el usuario de estadísticas
+    (módulo 121): DESCRIBE en el grupo y en los topics, que da su READ."""
     a = ajustes()
-    admin = AdminClient({"bootstrap.servers": a.kafka_bootstrap_servers})
+    admin = AdminClient(conexion or config_kafka(a))
     topics = [a.topic_movimientos, a.topic_membresias]
 
     grupo = ConsumerGroupTopicPartitions(a.kafka_grupo)
@@ -43,13 +45,16 @@ def retraso(timeout: float = 5) -> dict[str, int]:
 
 
 def registrar_metrica() -> None:
-    """Un gauge observable: el SDK lo lee al exportar (cada OTEL_METRIC_EXPORT_INTERVAL ms)."""
+    """Un gauge observable: el SDK lo lee al exportar (cada OTEL_METRIC_EXPORT_INTERVAL ms). La conexión se monta aquí,
+    al arrancar la API: sin credenciales de Kafka, la API con métricas no arranca (módulo 121)."""
     from opentelemetry import metrics
     from opentelemetry.metrics import Observation
 
+    conexion = config_kafka(ajustes())
+
     def observar(_opciones):
         try:
-            for topic, pendientes in retraso(timeout=3).items():
+            for topic, pendientes in retraso(timeout=3, conexion=conexion).items():
                 yield Observation(pendientes, {"topic": topic})
         except Exception:  # Kafka caído: sin dato, un hueco en la gráfica y no un 0 falso (ya avisa outbox-atascado)
             logger.warning("No se pudo medir el retraso del consumidor", exc_info=True)
```

## 5. Producción

### 5.1 `compose.prod.yaml`: el *broker*, `kafka-admin` y un `.env` para cada uno

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -35,11 +35,16 @@ x-estadisticas: &estadisticas
   image: ghcr.io/${GHCR_OWNER}/gastos-estadisticas:${VERSION:-latest}
   restart: unless-stopped
   env_file: .env.estadisticas # módulo 120: sus secretos (de /gastos/<entorno>/estadisticas/), y solo los suyos
+  volumes: ["./tls/estadisticas/ca.crt:/run/kafka/ca.crt:ro"] # módulo 121: la CA, para Kafka
   environment: &estadisticas-entorno
     DATABASE_URL: postgresql+psycopg://${ESTADISTICAS_DB_USUARIO}@${DB_HOST}:5432/${ESTADISTICAS_DB_USUARIO}
     DB_IAM: "true" # módulo 86: un token de IAM por conexión, con el rol de la EC2
     AWS_REGION: ${AWS_REGION}
     KAFKA_BOOTSTRAP_SERVERS: kafka:9092
+    # Módulo 121: su usuario SCRAM (la contraseña, KAFKA_CONTRASENA, en .env.estadisticas) y la CA con la que comprueba
+    # el certificado del broker: solo el ca.crt (montado arriba), no su certificado de servidor ni su clave
+    KAFKA_USUARIO: estadisticas
+    KAFKA_CA: /run/kafka/ca.crt
     JWT_JWKS_URL: http://web:8000/api/v1/auth/jwks/ # las públicas de Django, por la red interna
     # Módulo 119: los endpoints internos (/v1/interno/), con el JWT de servicio de gastos-backend: el emisor exacto
     # (el público) y las claves del authorization server, por la red interna
@@ -151,22 +156,32 @@ services:
     depends_on: *tras-migrar
     command: ["python", "manage.py", "db_worker", "--queue-name", "*", "--no-reload"]
 
-  # ── Módulo 85: eventos con Kafka ──
-  topics: # crea los topics con su configuración (idempotente) y termina
+  # ── Módulo 85: eventos con Kafka (módulo 121: SASL_SSL, un usuario SCRAM por servicio y ACLs) ──
+  # Como el administrador de Kafka (super user): usuarios SCRAM y ACLs (infra/kafka/aprovisionar.py, idempotente) y
+  # los topics con su configuración (crear_topics); y termina. Es el ÚNICO contenedor con la contraseña del admin y las
+  # de los servicios (.env.kafka-admin, que monta desplegar-desde-ssm.sh): los de Django no ven ninguna
+  kafka-admin:
     <<: *backend
-    environment: { OTEL_SERVICE_NAME: gastos-topics }
-    command: ["python", "manage.py", "crear_topics"]
+    env_file: [.env, .env.kafka-admin]
+    environment: { OTEL_SERVICE_NAME: gastos-kafka-admin, KAFKA_CA: /run/tls/ca.crt }
+    command: ["sh", "-c", "python /opt/gastos/aprovisionar.py aplicar && python manage.py crear_topics"]
+    volumes:
+      - ./tls/backend:/run/tls:ro # la CA (KAFKA_CA=/run/tls/ca.crt, el valor por defecto de prod.py)
+      - ./infra/kafka/aprovisionar.py:/opt/gastos/aprovisionar.py:ro
     restart: "no"
     depends_on:
       kafka: { condition: service_healthy }
 
   relay: # outbox → Kafka. UNO solo: con dos, el orden de los eventos de un mismo movimiento no está garantizado
     <<: *backend
-    environment: { OTEL_SERVICE_NAME: gastos-relay }
+    # Módulo 121: el único proceso de Django con credenciales de Kafka (KAFKA_CONTRASENA, en .env.relay): el usuario
+    # gastos-relay solo puede escribir en los topics de eventos. La web y los workers no pueden ni conectarse
+    env_file: [.env, .env.relay]
+    environment: { OTEL_SERVICE_NAME: gastos-relay, KAFKA_USUARIO: gastos-relay }
     command: ["python", "manage.py", "publicar_eventos"]
     depends_on:
       migrate: { condition: service_completed_successfully }
-      topics: { condition: service_completed_successfully }
+      kafka-admin: { condition: service_completed_successfully }
     stop_grace_period: 40s # termina el lote en curso (el flush espera hasta 30 s a Kafka)
     deploy:
       resources:
@@ -177,27 +192,27 @@ services:
   kafka:
     image: apache/kafka:4.3.2
     restart: unless-stopped
+    entrypoint: ["/opt/gastos/arrancar.sh"] # el keystore PEM y el usuario admin al formatear; luego, el de la imagen
+    # La seguridad, la misma que en desarrollo y en el CI (infra/kafka/broker.env, en el paquete). .env.kafka: solo la
+    # contraseña del admin (ADMIN_CONTRASENA, para formatear el volumen la primera vez) y la huella de su certificado
+    env_file: [infra/kafka/broker.env, .env.kafka]
     environment:
-      KAFKA_NODE_ID: 1
-      KAFKA_PROCESS_ROLES: broker,controller
-      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093
-      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
-      # En producción, una sola puerta: la red interna de Docker. Kafka no se publica a Internet.
-      KAFKA_LISTENERS: INTERNA://:9092,CONTROLLER://:9093
-      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:9092
-      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:PLAINTEXT,CONTROLLER:PLAINTEXT
-      KAFKA_INTER_BROKER_LISTENER_NAME: INTERNA
-      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
-      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
-      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
-      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
-      KAFKA_LOG_DIRS: /var/lib/kafka/data
+      # En producción, una sola puerta para los clientes: la red interna de Docker. Kafka no se publica a Internet.
+      # BROKER y CONTROLLER, solo en 127.0.0.1 del contenedor (mTLS del broker consigo mismo)
+      KAFKA_LISTENERS: INTERNA://:9092,BROKER://127.0.0.1:9094,CONTROLLER://127.0.0.1:9093
+      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:9092,BROKER://kafka:9094
+      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:SASL_SSL,BROKER:SSL,CONTROLLER:SSL
       # Memoria: la JVM, acotada. El resto lo usa Kafka a través de la caché de disco del sistema operativo
       KAFKA_HEAP_OPTS: ${KAFKA_HEAP_OPTS:--Xms384m -Xmx384m} # módulo 86: staging, menos (entornos/staging.env)
-    volumes: [kafkadata:/var/lib/kafka/data]
+    extra_hosts: ["kafka:127.0.0.1"] # dentro, `kafka` es él mismo: BROKER y CONTROLLER comprueban ese nombre
+    volumes:
+      - kafkadata:/var/lib/kafka/data
+      - ./infra/kafka/arrancar.sh:/opt/gastos/arrancar.sh:ro
+      - ./tls/kafka:/run/tls:ro # su certificado (CN=kafka, de SSM: subir-certificados.sh) y la CA
     expose: ["9092"]
     healthcheck:
-      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092 > /dev/null"]
+      # Por BROKER, con el certificado del propio broker (operador.properties, de arrancar.sh): sin contraseñas
+      test: ["CMD-SHELL", "/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties > /dev/null"]
       interval: 30s
       timeout: 15s
       start_period: 30s
@@ -244,7 +259,7 @@ services:
       INTERNO_HOST: 0.0.0.0
       INTERNO_TLS_DIR: /run/tls
     command: ["python", "-m", "estadisticas.interno"]
-    volumes: ["./tls/estadisticas:/run/tls:ro"]
+    volumes: ["./tls/estadisticas:/run/tls:ro", "./tls/estadisticas/ca.crt:/run/kafka/ca.crt:ro"]
     expose: ["8443"]
     healthcheck:
       # El de la imagen es el de la API (http :8000). Aquí, que el puerto acepte conexiones: el handshake entero
@@ -299,7 +314,7 @@ services:
       disable: true # el de la imagen es el de la API
     depends_on:
       estadisticas-migrate: { condition: service_completed_successfully }
-      topics: { condition: service_completed_successfully }
+      kafka-admin: { condition: service_completed_successfully }
     deploy:
       resources:
         limits: { memory: 256m }
```

- **El *broker***: `arrancar.sh` como *entrypoint*, `broker.env` (del paquete del despliegue) y `.env.kafka` (solo la contraseña del administrador, para formatear la primera vez, y la huella de su certificado). Una sola puerta para los clientes, `INTERNA` en la red de Docker, sin publicar; `BROKER` y `CONTROLLER` en 127.0.0.1. Su certificado, de `tls/kafka/`.
- **`kafka-admin`**, el contenedor de un solo uso que era `topics` en el 85: `aprovisionar.py aplicar` y después `crear_topics`, y termina. Es **el único contenedor que se conecta como administrador, y el único con las contraseñas de los usuarios** (`.env.kafka-admin`): las necesita para dejar cada credencial al día. El *broker* recibe la del administrador solo para formatear (`.env.kafka`; `arrancar.sh` la quita del entorno del proceso de Kafka, pero sigue en la configuración del contenedor). Monta la CA de `tls/backend/` y el *script* del paquete.
- **El *relay*, con `.env.relay`**: el único proceso de Django con una credencial de Kafka, la de `gastos-relay`. `web`, los *workers* y `beat` no tienen ninguna.
- **Estadísticas**: su usuario (`KAFKA_USUARIO: estadisticas`) y, de `tls/estadisticas/`, **solo el `ca.crt`** montado en `/run/kafka/ca.crt`. Ni su certificado de servidor ni su clave: para Kafka no los necesita. La contraseña, en su `.env.estadisticas`.
- **Todo lo que dependía de `topics` depende de `kafka-admin`**: el *relay* y el consumidor no arrancan hasta que sus usuarios, sus ACLs y los *topics* existen.

### 5.2 Los secretos: la plantilla y `subir-secretos.sh`

Tres secretos nuevos, cada uno con el prefijo de su servicio (120): la contraseña de estadísticas (`ESTADISTICAS__`), la del *relay* (`RELAY__`, un "servicio" nuevo en SSM aunque su imagen es la de Django) y la del administrador (`KAFKA__`):

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -1,7 +1,8 @@
 # infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulos 86 y 120). Sin valores: es la plantilla.
-# Por servicio (módulo 120): sin prefijo, los de Django (→ /gastos/<entorno>/backend/, su .env); MAQUETADOR__… y
-# ESTADISTICAS__…, los de esos servicios (→ /gastos/<entorno>/<servicio>/, su .env.<servicio>). Un contenedor solo
-# recibe los suyos. Los certificados de mTLS no van aquí: infra/aws/subir-certificados.sh (los emite con la CA)
+# Por servicio (módulo 120): sin prefijo, los de Django (→ /gastos/<entorno>/backend/, su .env); MAQUETADOR__…,
+# ESTADISTICAS__…, RELAY__… y KAFKA__… (módulo 121), los de esos servicios (→ /gastos/<entorno>/<servicio>/, su
+# .env.<servicio>). Un contenedor solo recibe los suyos. Los certificados de mTLS no van aquí:
+# infra/aws/subir-certificados.sh (los emite con la CA)
 #   cp infra/secretos/plantilla.env infra/secretos/staging.env   # rellénalo (y lo mismo para produccion.env)
 #   sops encrypt -i infra/secretos/staging.env                    # cifrado ANTES del primer git add
 #   sops edit infra/secretos/staging.env                          # para cambiarlo después (descifra en memoria)
@@ -74,3 +75,13 @@ ORIGEN_SECRETO=
 # ── Estadísticas (ESTADISTICAS__…, módulo 120). Su base de datos, con IAM (sin contraseña) ──
 # Ejercicio 1 del 119: el secreto de su cliente de OAuth para la introspección (si se usa)
 # ESTADISTICAS__OAUTH_CLIENT_SECRET=
+# Módulo 121: su contraseña de Kafka (usuario estadisticas: leer los eventos, su grupo y su DLQ)
+ESTADISTICAS__KAFKA_CONTRASENA=
+
+# ── Kafka (módulo 121): SASL_SSL con SCRAM-SHA-512, una contraseña por usuario ──
+# Generarlas con: python3 -c "import secrets; print(secrets.token_urlsafe(24))" (32 caracteres [A-Za-z0-9_-], lo que
+# acepta arrancar.sh). El broker no las guarda: solo un salted hash. Usuarios y permisos: runbook, «Kafka: usuarios, ACLs y certificado»
+# El administrador (super user): lo crea el broker al formatear su volumen; después, solo lo usa kafka-admin
+KAFKA__ADMIN_CONTRASENA=
+# El relay del outbox (usuario gastos-relay: solo escribir los eventos). Solo la ve su contenedor (.env.relay)
+RELAY__KAFKA_CONTRASENA=
```

```diff
diff --git a/infra/aws/subir-secretos.sh b/infra/aws/subir-secretos.sh
index ee4ddc1..f982b14 100755
--- a/infra/aws/subir-secretos.sh
+++ b/infra/aws/subir-secretos.sh
@@ -1,11 +1,13 @@
 #!/usr/bin/env bash
-# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulos 86 y 120).
+# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulos 86, 120 y 121).
 #
 # SOPS sigue siendo la FUENTE (cifrada y versionada en el repositorio, con su historial y sus revisiones); SSM es
 # donde los LEEN la EC2 y la Lambda, con su rol de IAM. Ni GitHub ni la máquina tienen la clave de age.
 # Un prefijo por servicio (módulo 120), para que cada contenedor reciba SOLO lo suyo (desplegar-desde-ssm.sh):
 #   MAQUETADOR__CLAVE=valor   → /gastos/<entorno>/maquetador/CLAVE
 #   ESTADISTICAS__CLAVE=valor → /gastos/<entorno>/estadisticas/CLAVE
+#   RELAY__CLAVE=valor        → /gastos/<entorno>/relay/CLAVE      (módulo 121: su contraseña de Kafka)
+#   KAFKA__CLAVE=valor        → /gastos/<entorno>/kafka/CLAVE      (módulo 121: la del admin de Kafka)
 #   CLAVE=valor (sin prefijo) → /gastos/<entorno>/backend/CLAVE   (Django: web, workers, beat… y la Lambda)
 # SecureString, cifrado con la clave aws/ssm; nivel estándar, gratis. Los valores no se imprimen ni pasan por la línea
 # de órdenes: van por la entrada estándar, en JSON. Los certificados de mTLS no están aquí: subir-certificados.sh.
@@ -27,7 +29,7 @@ while IFS= read -r linea; do
   if [[ $clave == *__* ]]; then
     servicio=$(tr '[:upper:]' '[:lower:]' <<<"${clave%%__*}")
     clave="${clave#*__}"
-    case "$servicio" in maquetador | estadisticas) ;; *) echo "❌ Servicio desconocido en la clave: $servicio"; exit 1 ;; esac
+    case "$servicio" in maquetador | estadisticas | relay | kafka) ;; *) echo "❌ Servicio desconocido en la clave: $servicio"; exit 1 ;; esac
   fi
   [[ $clave == TLS_* ]] && { echo "❌ $clave: los certificados van con subir-certificados.sh"; exit 1; }
   python3 -c 'import json,sys; print(json.dumps({"Name": sys.argv[1], "Value": sys.stdin.read().removesuffix("\n"), "Type": "SecureString", "Overwrite": True}))' \
```

### 5.3 `desplegar-desde-ssm.sh`: `.env.relay`, `.env.kafka` y `.env.kafka-admin`

```diff
diff --git a/infra/aws/desplegar-desde-ssm.sh b/infra/aws/desplegar-desde-ssm.sh
--- a/infra/aws/desplegar-desde-ssm.sh
+++ b/infra/aws/desplegar-desde-ssm.sh
@@ -15,6 +15,10 @@ REGION="${REGION:-$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $(curl -fsS -m
 #   backend      → .env (con la configuración de infra/entornos/<entorno>.env) y tls/backend/
 #   maquetador   → .env.maquetador y tls/maquetador/
 #   estadisticas → .env.estadisticas y tls/estadisticas/
+#   relay        → .env.relay (módulo 121: su contraseña de Kafka; sin certificado propio: usa la CA de tls/backend/)
+#   kafka        → .env.kafka (la contraseña del admin, para formatear) y tls/kafka/ (módulo 121)
+# Y .env.kafka-admin (módulo 121), para el contenedor que crea usuarios, ACLs y topics: la contraseña del admin y la de
+# cada usuario SCRAM, copiadas de los suyos (una sola fuente por secreto: SOPS → SSM del servicio que la usa).
 # Los TLS_* (los PEM, de varias líneas) van a archivos; el resto, a su .env. Cada .env lleva además la huella de su
 # certificado (TLS_HUELLA): si el certificado cambia (una rotación), cambia el .env y `docker compose up -d` recrea esos
 # contenedores, que lo leen al arrancar. Permisos: tls/ 0700 (en la máquina solo llega este usuario); dentro, 0755 y
@@ -25,12 +29,26 @@ import hashlib, json, os, subprocess, sys
 from pathlib import Path
 
 entorno, region = sys.argv[1:]
-SERVICIOS = {"backend": ".env", "maquetador": ".env.maquetador", "estadisticas": ".env.estadisticas"}
+# servicio → (su .env, ¿tiene certificado propio?)
+SERVICIOS = {
+    "backend": (".env", True),
+    "maquetador": (".env.maquetador", True),
+    "estadisticas": (".env.estadisticas", True),
+    "relay": (".env.relay", False),
+    "kafka": (".env.kafka", True),
+}
+# El .env de kafka-admin: variable → (servicio, su parámetro). Los nombres, los de infra/kafka/aprovisionar.py
+KAFKA_ADMIN = {
+    "KAFKA_ADMIN_CONTRASENA": ("kafka", "ADMIN_CONTRASENA"),
+    "KAFKA_CONTRASENA_GASTOS_RELAY": ("relay", "KAFKA_CONTRASENA"),
+    "KAFKA_CONTRASENA_ESTADISTICAS": ("estadisticas", "KAFKA_CONTRASENA"),
+}
+leidos = {}
 ARCHIVOS = {"TLS_CA": "ca.crt", "TLS_CERTIFICADO": "tls.crt", "TLS_CLAVE": "tls.key"}
 tls = Path("tls")
 tls.mkdir(mode=0o700, exist_ok=True)
 os.chmod(tls, 0o700)
-for servicio, env in SERVICIOS.items():
+for servicio, (env, con_tls) in SERVICIOS.items():
     salida = subprocess.run(
         ["aws", "ssm", "get-parameters-by-path", "--region", region, "--path", f"/gastos/{entorno}/{servicio}/",
          "--with-decryption", "--output", "json"],
@@ -42,6 +60,15 @@ for servicio, env in SERVICIOS.items():
     if servicio == "backend" and "DJANGO_SECRET_KEY" not in parametros:
         sys.exit(f"❌ /gastos/{entorno}/backend/ no tiene DJANGO_SECRET_KEY: infra/aws/subir-secretos.sh {entorno} "
                  "(desde el módulo 120, los secretos van por servicio). El .env no se ha tocado")
+    leidos[servicio] = dict(parametros)
+    lineas = []
+    if servicio == "backend":
+        lineas += [Path(f"infra/entornos/{entorno}.env").read_text(), "", f"# ── Secretos: de SSM (/gastos/{entorno}/backend/), al desplegar ──"]
+    if not con_tls:
+        lineas += [f"{k}={v}" for k, v in sorted(parametros.items())]
+        Path(f"{env}.nuevo").write_text("\n".join(lineas) + "\n")
+        os.replace(f"{env}.nuevo", env)
+        continue
     d = tls / servicio
     d.mkdir(exist_ok=True)
     os.chmod(d, 0o755)
@@ -55,13 +82,17 @@ for servicio, env in SERVICIOS.items():
         nuevo.write_text(valor)
         os.chmod(nuevo, 0o644)
         nuevo.replace(d / archivo)
-    lineas = []
-    if servicio == "backend":
-        lineas += [Path(f"infra/entornos/{entorno}.env").read_text(), "", f"# ── Secretos: de SSM (/gastos/{entorno}/backend/), al desplegar ──"]
     lineas += [f"{k}={v}" for k, v in sorted(parametros.items())]
     lineas.append(f"TLS_HUELLA={huella.hexdigest()[:16]}")  # no es un secreto: cambia cuando cambia el certificado
     Path(f"{env}.nuevo").write_text("\n".join(lineas) + "\n")
     os.replace(f"{env}.nuevo", env)
+lineas = ["KAFKA_ADMIN_USUARIO=admin"]
+for variable, (servicio, clave) in KAFKA_ADMIN.items():
+    if not leidos[servicio].get(clave):
+        sys.exit(f"❌ Falta /gastos/{entorno}/{servicio}/{clave} (infra/secretos/{entorno}.env: subir-secretos.sh)")
+    lineas.append(f"{variable}={leidos[servicio][clave]}")
+Path(".env.kafka-admin.nuevo").write_text("\n".join(lineas) + "\n")
+os.replace(".env.kafka-admin.nuevo", ".env.kafka-admin")
 PY
 # Las imágenes son privadas: un token de GitHub de SOLO lectura (read:packages), de SSM como los demás. La máquina
 # es nueva a menudo: el login no puede ser un paso a mano
```

- **`relay`** no tiene certificado propio (usa la CA de `tls/backend/`): su `.env` es solo su contraseña.
- **`kafka`** sí tiene certificado (`tls/kafka/`), así que su `.env` lleva `TLS_HUELLA` y **rotarlo recrea el *broker*** (como en el 120).
- **`.env.kafka-admin`** junta la del administrador y la de cada usuario, **copiadas** de los parámetros de sus servicios: **una sola fuente por secreto**. Si falta una, el despliegue se para.

Probado con un `aws` falso (los valores, ocultos):

```text
$ REGION=eu-west-1 ./infra/aws/desplegar-desde-ssm.sh staging   # con un `aws` falso (los parámetros de /gastos/staging/<servicio>/, en un JSON)
desplegar.sh VERSION=sha-1a2b3c4
== .env.relay
KAFKA_CONTRASENA=<oculto>
== .env.kafka
ADMIN_CONTRASENA=<oculto>
TLS_HUELLA=(huella)
== .env.kafka-admin
KAFKA_ADMIN_USUARIO=admin
KAFKA_ADMIN_CONTRASENA=<oculto>
KAFKA_CONTRASENA_GASTOS_RELAY=<oculto>
KAFKA_CONTRASENA_ESTADISTICAS=<oculto>
== .env.estadisticas
KAFKA_CONTRASENA=<oculto>
TLS_HUELLA=(huella)
== tls/
backend
estadisticas
kafka
maquetador
```

Y lo que recibe cada contenedor según `docker compose config`, con esos `.env`:

```text
contenedor              K_USUARIO      K_CONTRASENA   K_ADMIN_CONTRASENA K_CONTRASENA_GASTOS_RELAY ADMIN_CONTRASENA DJANGO_SECRET_KEY  /run/tls · /run/kafka
web                     no             no             no             no             no             sí              tls/backend->/run/tls
worker                  no             no             no             no             no             sí              tls/backend->/run/tls
beat                    no             no             no             no             no             sí              tls/backend->/run/tls
relay                   gastos-relay   sí             no             no             no             sí              tls/backend->/run/tls
kafka-admin             no             no             sí             sí             no             sí              tls/backend->/run/tls
kafka                   no             no             no             no             sí             no              tls/kafka->/run/tls
estadisticas-api        estadisticas   sí             no             no             no             no              tls/estadisticas/ca.crt->/run/kafka/ca.crt
estadisticas-consumidor estadisticas   sí             no             no             no             no              tls/estadisticas/ca.crt->/run/kafka/ca.crt
estadisticas-interno    estadisticas   sí             no             no             no             no              tls/estadisticas->/run/tls, tls/estadisticas/ca.crt->/run/kafka/ca.crt
maquetador              no             no             no             no             no             no              tls/maquetador->/run/tls
```

Solo el *relay* y estadísticas tienen su contraseña; solo `kafka-admin`, las de todos y la del administrador; el *broker*, solo la del administrador. `estadisticas-interno` recibe también la de Kafka aunque no use Kafka: es el mismo servicio lógico y comparte `.env.estadisticas` con la API y el consumidor. Separarlo pediría otro `.env`, y es una decisión: la identidad es por servicio, no por proceso.

### 5.4 El despliegue

`kafka-admin` en lugar de `topics`, y los tres archivos de `infra/kafka/` en el paquete que se copia a la máquina:

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
index c06db89..b78caf2 100755
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -50,7 +50,7 @@ $EDGE exec -T caddy caddy reload --config /etc/caddy/Caddyfile   # el sitio nuev
 $COMPOSE pull --quiet
 $COMPOSE up -d redis rabbitmq collector kafka  # collector: módulo 84; kafka: módulo 85. La BD es Aurora (fuera)
 $COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
-$COMPOSE run --rm topics                       # módulo 85: los topics (si ya existen, no hace nada)
+$COMPOSE run --rm kafka-admin                  # módulos 85 y 121: usuarios SCRAM, ACLs y topics (idempotente)
 $COMPOSE run --rm estadisticas-migrate         # módulo 85: migraciones de Alembic (su BD: preparar-aurora.sh)
 # --no-deps: migrate ya se ejecutó. Y || : si algo no arranca, con set -e el script terminaría AQUÍ, sin
 # volver atrás; quien decide es la comprobación de salud de abajo.
```

```diff
diff --git a/infra/aws/desplegar-por-ssm.sh b/infra/aws/desplegar-por-ssm.sh
--- a/infra/aws/desplegar-por-ssm.sh
+++ b/infra/aws/desplegar-por-ssm.sh
@@ -23,6 +23,7 @@ opcionales=()
 [[ -f infra/staging-desde-produccion.sh ]] && opcionales+=(infra/staging-desde-produccion.sh)
 tar -cf "$paquete" VERSION compose.prod.yaml compose.edge.yaml infra/Caddyfile infra/desplegar.sh \
   infra/aws/desplegar-desde-ssm.sh infra/aws/bloquear-imds.sh infra/observabilidad/otelcol.prod.yaml \
+  infra/kafka/broker.env infra/kafka/arrancar.sh infra/kafka/aprovisionar.py \
   "infra/entornos/$ENTORNO.env" "${opcionales[@]}"
 rm VERSION
 aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar" --region "$AWS_REGION" --only-show-errors
```

El *script* que rehace *staging* con los datos de producción (86) opera el *broker* desde dentro, con su certificado:

```diff
diff --git a/infra/staging-desde-produccion.sh b/infra/staging-desde-produccion.sh
index 0e76423..3209c3e 100755
--- a/infra/staging-desde-produccion.sh
+++ b/infra/staging-desde-produccion.sh
@@ -33,12 +33,13 @@ docker compose run --rm migrate                   # staging puede ir por delante
 docker compose run --rm web python manage.py rehacer_rol_sql
 docker compose run --rm web python manage.py anonimizar --si
 echo "▶ Kafka de staging: los topics viejos tienen movimientos que ya no existen"
-K="docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092"
+# Módulo 121: desde dentro del broker, por su listener BROKER y con su certificado (sin contraseñas: arrancar.sh)
+K="docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties"
 for topic in gastos.movimientos gastos.membresias; do
   $K --delete --if-exists --topic "$topic"
 done
 until ! $K --list | grep -qx 'gastos.movimientos\|gastos.membresias'; do sleep 1; done  # el borrado es asíncrono
-docker compose run --rm topics
+docker compose run --rm kafka-admin
 docker compose run --rm estadisticas-api python -m estadisticas.reconstruir --si
 echo "▶ Arriba, y los eventos de lo que ahora hay"
 # shellcheck disable=SC2086
```

Terraform no cambia: la política del rol de la EC2 ya cubre `/gastos/<entorno>/*`.

En `prod.py`, la CA. Las credenciales no se exigen ahí: solo las tienen el *relay* y `kafka-admin`, y sus clientes no arrancan sin ellas:

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -142,6 +142,9 @@ if INFORMES_MAQUETADOR != "local" or INFORMES_ESTADISTICAS_URL:
         )
 if INFORMES_ESTADISTICAS_URL and not INFORMES_ESTADISTICAS_URL.startswith("https://"):
     raise ImproperlyConfigured("INFORMES_ESTADISTICAS_URL: https:// (el listener interno de estadísticas, con mTLS)")
+# ── Kafka (módulo 121): el certificado del broker se comprueba con la misma CA ──
+# Las credenciales no se exigen aquí: solo las tienen el relay y kafka-admin, y sus clientes no arrancan sin ellas
+KAFKA_CA = env("KAFKA_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
 
 # ── Logs en JSON (módulo 30) ──
 LOGGING["handlers"]["consola"]["formatter"] = "json"
```

Con las variables del CI, y la prueba de que la web no tiene credenciales y el *relay* sin las suyas no arranca:

```text
$ manage.py check --deploy --fail-level WARNING   # las variables del CI
System check identified no issues (2 silenced).
$ (prod) KAFKA_CA y las credenciales del relay
67 objects imported automatically (use -v 2 for details).

KAFKA_CA = /run/tls/ca.crt
KAFKA_USUARIO vacío: True
ImproperlyConfigured: Kafka: faltan KAFKA_USUARIO y KAFKA_CONTRASENA (en desarrollo, uv run infra/kafka/aprovisionar.py desarrollo)
$ manage.py publicar_eventos   # la web no tiene credenciales de Kafka: el relay sin las suyas no arranca
django.core.exceptions.ImproperlyConfigured: Kafka: faltan KAFKA_USUARIO y KAFKA_CONTRASENA (en desarrollo, uv run infra/kafka/aprovisionar.py desarrollo)
```

**El primer despliegue con el 121**, en este orden (el *runbook* lo deja escrito en «Kafka: usuarios, ACLs y certificado», §8):

1. **Las tres contraseñas**, en tu Mac: `sops edit infra/secretos/<entorno>.env` con `KAFKA__ADMIN_CONTRASENA`, `RELAY__KAFKA_CONTRASENA` y `ESTADISTICAS__KAFKA_CONTRASENA` (32 caracteres aleatorios cada una; el *broker* exige 24 como mínimo para la del administrador), y `infra/aws/subir-secretos.sh <entorno>`.
2. **El certificado `kafka`**: `infra/aws/subir-certificados.sh <entorno>`. Sin él, `desplegar-desde-ssm.sh` se para con `❌ Falta /gastos/<entorno>/kafka/TLS_CA`. Emite certificados nuevos para **todos** los servicios, así que en el despliegue los demás contenedores se recrean con el suyo (como al rotar, 120).
3. **El volumen de Kafka vacío**, en la máquina: `docker compose down kafka && docker volume rm <proyecto>_kafkadata`. El *broker* solo crea el usuario `admin` al formatear, y el volumen del 85 ya está formateado (sin usuarios).
4. **Desplegar** (`git tag` o, a mano, `VERSION=… ./infra/desplegar.sh`): el *broker* formatea con `admin`, y `kafka-admin` crea los usuarios, las ACLs y los *topics*.
5. **Lo ya publicado**, de vuelta en los *topics* nuevos: `publicar_estado` y `reconstruir`, lo de «Restaurar» del *runbook*.

Entre el paso 3 y el final del 4 no hay Kafka: el *outbox* guarda los eventos y el *relay* los publica al volver.

### 5.5 El *broker* de producción, de verdad

`compose.prod.yaml` en un directorio que imita la EC2, con los `.env` de `desplegar-desde-ssm.sh` (el `aws` falso) y certificados de una CA de prueba sin `localhost`. La primera mitad de `kafka-admin` (`aprovisionar.py aplicar`) crea los dos usuarios y sus 18 ACLs (6 del *relay* y 12 de estadísticas), y la segunda vez no hay nada que cambiar:

```text
$ docker compose run --rm kafka-admin   # (su primera mitad: aprovisionar.py aplicar; con una imagen de laboratorio, ver §10)
usuario estadisticas: credencial SCRAM-SHA-512 nueva
usuario gastos-relay: credencial SCRAM-SHA-512 nueva
+ ACL User:estadisticas DELETE group estadisticas
+ ACL User:estadisticas DESCRIBE topic estadisticas.aparcados
+ ACL User:estadisticas DESCRIBE topic gastos.membresias
+ ACL User:estadisticas DESCRIBE topic gastos.movimientos
+ ACL User:estadisticas DESCRIBE topic gastos.sesiones
+ ACL User:estadisticas READ group estadisticas
+ ACL User:estadisticas READ group estadisticas-reintentos
+ ACL User:estadisticas READ topic estadisticas.aparcados
+ ACL User:estadisticas READ topic gastos.membresias
+ ACL User:estadisticas READ topic gastos.movimientos
+ ACL User:estadisticas READ topic gastos.sesiones
+ ACL User:estadisticas WRITE topic estadisticas.aparcados
+ ACL User:gastos-relay DESCRIBE topic gastos.membresias
+ ACL User:gastos-relay DESCRIBE topic gastos.movimientos
+ ACL User:gastos-relay DESCRIBE topic gastos.sesiones
+ ACL User:gastos-relay WRITE topic gastos.membresias
+ ACL User:gastos-relay WRITE topic gastos.movimientos
+ ACL User:gastos-relay WRITE topic gastos.sesiones
✅ Kafka al día
$ (otra vez: idempotente)
usuario estadisticas: contraseña al día
usuario gastos-relay: contraseña al día
✅ Nada que cambiar
```

Desde dentro del *broker*, con su certificado: las ACLs del *relay*, lo que el *broker* sabe de las credenciales (el mecanismo y las iteraciones; ni la contraseña ni el *hash*), los puertos vistos desde otro contenedor y el certificado que sirve:

```text
$ dc exec kafka kafka-acls.sh --bootstrap-server kafka:9094 --command-config …/operador.properties --list --principal User:gastos-relay
ACLs for principal `User:gastos-relay`
Current ACLs for resource `ResourcePattern(resourceType=TOPIC, name=gastos.sesiones, patternType=LITERAL)`:
	(principal=User:gastos-relay, host=*, operation=WRITE, permissionType=ALLOW)
	(principal=User:gastos-relay, host=*, operation=DESCRIBE, permissionType=ALLOW)
Current ACLs for resource `ResourcePattern(resourceType=TOPIC, name=gastos.membresias, patternType=LITERAL)`:
	(principal=User:gastos-relay, host=*, operation=WRITE, permissionType=ALLOW)
	(principal=User:gastos-relay, host=*, operation=DESCRIBE, permissionType=ALLOW)
Current ACLs for resource `ResourcePattern(resourceType=TOPIC, name=gastos.movimientos, patternType=LITERAL)`:
	(principal=User:gastos-relay, host=*, operation=WRITE, permissionType=ALLOW)
	(principal=User:gastos-relay, host=*, operation=DESCRIBE, permissionType=ALLOW)

$ dc exec kafka kafka-configs.sh … --describe --entity-type users   # lo que se ve: mecanismo e iteraciones (ni la contraseña ni el hash)
SCRAM credential configs for user-principal 'estadisticas' are SCRAM-SHA-512=iterations=8192
SCRAM credential configs for user-principal 'gastos-relay' are SCRAM-SHA-512=iterations=8192
SCRAM credential configs for user-principal 'admin' are SCRAM-SHA-512=iterations=8192

# Desde otro contenedor de la red (el de Django): los puertos internos del broker no se ven
kafka:9092 abierto
kafka:9093 ConnectionRefusedError: [Errno 111] Connection refused
kafka:9094 ConnectionRefusedError: [Errno 111] Connection refused

# El certificado que sirve kafka:9092 (comprobado con la CA y el nombre `kafka`)
TLSv1.3 {'organizationName': 'Gastos', 'commonName': 'kafka'} (('DNS', 'kafka'),)
```

### 5.6 La caducidad del certificado del *broker*

El 120 exporta `gastos.tls.dias_restantes` y avisa a 14 días. Pero la JVM de Kafka no exporta esa métrica, y la clave del *broker* no está en los contenedores de Django. Beat (`METRICAS_GLOBALES`, módulo 84) mide el certificado **que sirve** el *broker*, en un *handshake* TLS contra `KAFKA_BOOTSTRAP_SERVERS`, comprobado con nuestra CA y el nombre, igual que el *relay*. No hace SASL, así que no manda credenciales:

```diff
diff --git a/backend/core/infrastructure/telemetry/caducidad_tls.py b/backend/core/infrastructure/telemetry/caducidad_tls.py
index f1e867e..65307d6 100644
--- a/backend/core/infrastructure/telemetry/caducidad_tls.py
+++ b/backend/core/infrastructure/telemetry/caducidad_tls.py
@@ -4,7 +4,13 @@
 # certificado: el suyo (tipo=servicio) y cada CA de su ca.crt (tipo=ca). El mismo nombre en el maquetador y en
 # estadísticas: una sola alerta de Grafana (reglas.yaml), por debajo de 14 días. Lo exporta un solo proceso (Beat, en
 # producción: METRICAS_GLOBALES), porque todos los de Django tienen el mismo certificado.
+#
+# Módulo 121: y el del broker de Kafka (certificado=kafka). La JVM no exporta esta métrica, y su clave no está en los
+# contenedores de Django: se mide el certificado que SIRVE el broker, en un handshake TLS (sin SASL: no manda
+# credenciales) contra KAFKA_BOOTSTRAP_SERVERS. Así también se ve un broker que no se reinició tras una rotación.
 import logging
+import socket
+import ssl
 from datetime import UTC, datetime
 from pathlib import Path
 
@@ -31,12 +37,31 @@ def dias_restantes(directorio: Path, ahora: datetime | None = None) -> list[tupl
     return medidas
 
 
+def dias_del_broker(servidor: str, ca: Path, ahora: datetime | None = None, timeout: float = 3) -> tuple[float, dict]:
+    """(días, atributos) del certificado que presenta el broker en `servidor` (host:puerto), comprobado con nuestra CA y
+    su nombre: lo mismo que comprueba el relay."""
+    host, _, puerto = servidor.split(",")[0].rpartition(":")
+    contexto = ssl.create_default_context(cafile=str(ca))
+    with (
+        socket.create_connection((host, int(puerto)), timeout=timeout) as s,
+        contexto.wrap_socket(s, server_hostname=host) as t,
+    ):
+        c = x509.load_der_x509_certificate(t.getpeercert(binary_form=True))
+    dias = (c.not_valid_after_utc - (ahora or datetime.now(UTC))).total_seconds() / 86400
+    cn = c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
+    return round(dias, 2), {"certificado": cn[0].value if cn else "?", "tipo": "servicio"}
+
+
 def _observar(_opciones):
     try:
         for dias, atributos in dias_restantes(Path(settings.GASTOS_BACKEND_TLS_DIR)):
             yield Observation(dias, atributos)
     except (OSError, ValueError):  # sin certificado (no se llama a otros servicios): sin dato, no un 0 falso
         logger.debug("Sin certificado de gastos-backend en %s", settings.GASTOS_BACKEND_TLS_DIR)
+    try:
+        yield Observation(*dias_del_broker(settings.KAFKA_BOOTSTRAP_SERVERS, Path(settings.KAFKA_CA)))
+    except (OSError, ValueError) as e:  # Kafka caído o un certificado que no vale: sin dato (avisa outbox-atascado)
+        logger.warning("No se pudo medir el certificado de Kafka (%s): %s", settings.KAFKA_BOOTSTRAP_SERVERS, e)
 
 
 def registrar() -> None:
```

La serie es `certificado="kafka"`, `tipo="servicio"`: la misma alerta del 120, sin tocarla. Y como mide lo que **sirve** el *broker*, también se ve un *broker* que no se recreó tras rotar su certificado: el archivo nuevo está en el disco, pero el número no sube.

## 6. Desarrollo y CI: el mismo *broker*

### 6.1 El Dev Container

Al crear el Dev Container, después de la CA de desarrollo del 120, `aprovisionar.py desarrollo` genera las contraseñas que falten. Las que hay no cambian: el volumen del *broker* ya tiene su `admin`.

```diff
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
index 193a224..bd35b51 100644
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -10,8 +10,9 @@
   // la primera vez (y cada vez que reconstruyes): las dependencias de backend, estadisticas, maquetador (módulo 118) y
   // frontend, las que ya existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los
   // volúmenes nacen de root: primero, que sean de dev. Módulo 120: la CA de desarrollo (si no existe) y certificados
-  // nuevos para cada servicio, en infra/local/ca/ (fuera del repositorio; las claves nunca se suben)
-  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi && if [ -f infra/ca/crear.py ]; then uv run infra/ca/crear.py desarrollo; fi",
+  // nuevos para cada servicio, en infra/local/ca/ (fuera del repositorio; las claves nunca se suben). Módulo 121: las
+  // contraseñas de Kafka de desarrollo (las que falten; las que hay no cambian), en infra/local/kafka/
+  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi && if [ -f infra/ca/crear.py ]; then uv run infra/ca/crear.py desarrollo; fi && if [ -f infra/kafka/aprovisionar.py ]; then uv run infra/kafka/aprovisionar.py desarrollo; fi",
   "customizations": {
     "vscode": {
       "extensions": [
```

Y en el README del repositorio, el paso nuevo antes de `crear_topics`:

````diff
diff --git a/README.md b/README.md
index 9011628..845362f 100644
--- a/README.md
+++ b/README.md
@@ -163,7 +163,9 @@ En producción, el servicio `collector` de `compose.prod.yaml` envía a Grafana
 
 ```bash
 docker compose -f compose.yaml -f compose.eventos.yaml up -d   # en la terminal del Mac; Kafka en localhost:9092, panel en http://localhost:8090
-# y dentro del contenedor:
+# y dentro del contenedor (módulo 121: Kafka con SASL_SSL; la CA y las contraseñas de desarrollo las crea el
+# postCreateCommand en infra/local/): los usuarios SCRAM y las ACLs, y luego los topics como admin
+uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
 cd backend
 uv run python manage.py crear_topics
 uv run python manage.py publicar_estado     # una vez: un event por cada movimiento que ya existía
````

### 6.2 El CI: el *broker* de `compose.eventos.yaml` y `KAFKA_EXIGIR=1`

Los dos *jobs* que usan Kafka (el del *backend* y el de estadísticas) no usan un servicio de GitHub Actions (el *diff* quita el de estadísticas): generan la CA y las contraseñas de desarrollo, levantan **el *broker* de `compose.eventos.yaml`** (`--wait`: hasta que su *healthcheck* dice que está sano) y aplican los usuarios y las ACLs. Es el mismo *broker* con la misma seguridad que en tu equipo y en producción:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -74,7 +74,17 @@ jobs:
       - name: Migraciones al día
         run: uv run python manage.py makemigrations --check --dry-run
 
-      - name: Tests
+      - name: Kafka con SASL_SSL (módulo 121) — la CA y las contraseñas de desarrollo, el broker de compose.eventos.yaml, sus usuarios y ACLs
+        working-directory: .
+        run: |
+          sudo sed -i -E 's/^(::1\s+)localhost(\s+|$)/\1/' /etc/hosts # localhost = 127.0.0.1, donde publica el broker (si no, librdkafka prueba antes ::1)
+          uv run infra/ca/crear.py desarrollo
+          uv run infra/kafka/aprovisionar.py desarrollo
+          docker compose -f compose.eventos.yaml up -d --wait kafka
+          uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
+
+      - name: Tests (con KAFKA_EXIGIR=1, los de Kafka y los de ataque no se pueden saltar)
+        env: { KAFKA_EXIGIR: "1" }
         run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85
 
       - name: Contrato de Pact con estadísticas al día (módulo 119; lo escribe el test del consumidor)
@@ -145,7 +154,7 @@ jobs:
       - name: Dominio y use cases, sin base de datos
         run: uv run pytest ./*/tests/domain ./*/tests/application ./*/tests/fakes # el shared kernel y todas las apps
 
-  estadisticas: # módulo 85: el microservicio, con PostgreSQL y Kafka de verdad
+  estadisticas: # módulo 85: el microservicio, con PostgreSQL y Kafka de verdad (módulo 121: el de compose.eventos.yaml)
     runs-on: ubuntu-latest
     defaults:
       run:
@@ -160,9 +169,6 @@ jobs:
         ports: ["5432:5432"]
         options: >-
           --health-cmd "pg_isready -U gastos" --health-interval 5s --health-timeout 5s --health-retries 10
-      kafka: # la configuración por defecto de la imagen: un nodo KRaft escuchando en localhost:9092
-        image: apache/kafka:4.3.2
-        ports: ["9092:9092"]
     steps:
       - uses: actions/checkout@v6
       - uses: astral-sh/setup-uv@v7
@@ -181,14 +187,17 @@ jobs:
           DATABASE_URL: postgresql+psycopg://nadie:nada@localhost:1/no_existe # si alguno la tocara, fallaría
           KAFKA_BOOTSTRAP_SERVERS: localhost:1
         run: uv run pytest tests/domain tests/application tests/fakes
-      - name: Esperar a Kafka
+      - name: Kafka con SASL_SSL (módulo 121) — la CA y las contraseñas de desarrollo, el broker de compose.eventos.yaml, sus usuarios y ACLs
+        working-directory: .
         run: |
-          for _ in $(seq 1 30); do
-            uv run python -c "from confluent_kafka.admin import AdminClient as A; A({'bootstrap.servers':'localhost:9092'}).list_topics(timeout=2)" && exit 0
-            sleep 2
-          done
-          exit 1
-      - name: Tests de infraestructura (también los de Kafka y, módulo 119, la verificación del contrato de Pact)
+          sudo sed -i -E 's/^(::1\s+)localhost(\s+|$)/\1/' /etc/hosts # localhost = 127.0.0.1, donde publica el broker (si no, librdkafka prueba antes ::1)
+          uv run infra/ca/crear.py desarrollo
+          uv run infra/kafka/aprovisionar.py desarrollo
+          docker compose -f compose.eventos.yaml up -d --wait kafka
+          uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
+
+      - name: Tests de infraestructura (también los de Kafka con SASL_SSL y ACLs, y el contrato de Pact del 119)
+        env: { KAFKA_EXIGIR: "1" }
         run: uv run pytest tests/infrastructure
 
   maquetador: # módulo 118: el servicio de PDF por gRPC (sin base de datos ni broker: los tests arrancan su servidor)
```

**`KAFKA_EXIGIR=1`**: sin *broker*, los tests de Kafka se saltan en tu equipo (para que puedas correr el resto sin Docker), pero **en el CI fallan**. Un test de seguridad que se salta en silencio y deja el CI en verde es peor que no tenerlo.

### 6.3 Desarrollo, con su salida

`crear_topics`, como administrador:

```text
2026-11-26 12:09:00,702 INFO axes.apps [-] [-] AXES: BEGIN version 9.0.0, blocking by combination of username and ip_address
Creado gastos.movimientos
Creado gastos.membresias
Creado estadisticas.aparcados
Creado gastos.sesiones
```

El *relay* con su usuario publica lo pendiente del *outbox* (el *log* de cada lote y el total al parar). Y el mismo *relay* con el usuario de estadísticas (sus credenciales, de `infra/local/kafka/estadisticas.env`, por el entorno, que manda sobre las de `relay.env`): el *broker* le niega la escritura, el *relay* reintenta y el *outbox* no pierde nada (`Ctrl+C` para pararlo):

```text
# Lo pendiente del outbox (2019 eventos) y el relay de desarrollo, con su usuario gastos-relay (de los lotes, el último)

pendientes: 2019
$ uv run python manage.py publicar_eventos --una-vez
2026-11-26 12:31:59,470 INFO eventos.management.commands.publicar_eventos [-] [-] Publicados 19 eventos
Relay detenido (2019 eventos publicados)
# El relay con la contraseña de estadísticas: el broker niega la escritura
$ KAFKA_USUARIO=estadisticas KAFKA_CONTRASENA="$(sed -n 's/^KAFKA_CONTRASENA=//p' ../infra/local/kafka/estadisticas.env)" \
    uv run python manage.py publicar_eventos --una-vez

No se pudo publicar el lote (0 sin confirmar, 1 errores: [KafkaError{code=TOPIC_AUTHORIZATION_FAILED,val=29,str="Broker: Topic authorization failed"}]); reintento en 1 s
```

`kafka-ui` con su usuario (http://localhost:8090; abajo, resumido de la API que usa la interfaz): ve los *topics* y lee los mensajes, y escribir desde la interfaz no está ni ofrecido. Aunque se quitara `READONLY`, las ACLs dirían que no (`test_kafka_ui_lee_pero_no_escribe`):

```text
# kafka-ui (usuario kafka-ui: READ/DESCRIBE), resumido de su API: los topics con sus particiones
# (curl -s http://localhost:8090/api/clusters/gastos/topics) y un mensaje de gastos.movimientos
[('estadisticas.aparcados', 1), ('gastos.membresias', 1), ('gastos.movimientos', 3), ('gastos.sesiones', 1)]
mensaje: 0 0 7 movimiento.creado {"id":7,"fecha":"2026-11-06","origen":"manual","importe":"-8
# escribir desde la interfaz: KAFKA_CLUSTERS_0_READONLY; y aunque se quitara, las ACLs dicen que no (test_kafka_ui_lee_pero_no_escribe)
POST /messages → HTTP 405
```

## 7. Los tests, contra un *broker* de verdad

Los tests de Kafka van contra el *broker* de desarrollo (en el CI, el mismo). Solo conocen la contraseña del administrador, y con ella **cada test crea lo suyo y lo borra al terminar**: *topics* de usar y tirar (`test.*`) y **usuarios SCRAM de usar y tirar con los permisos de un rol del catálogo** sobre esos *topics*. Así se prueban las ACLs de verdad sin tocar los usuarios ni los *topics* de desarrollo.

### 7.1 Django

Las ayudas (`backend/eventos/tests/infrastructure/kafka/broker.py`): el catálogo cargado como módulo, la conexión del administrador, el *skip* (o el fallo, con `KAFKA_EXIGIR=1`), los nombres y los usuarios de usar y tirar:

```python
# backend/eventos/tests/infrastructure/kafka/broker.py
"""Kafka de verdad en los tests (módulo 121): el broker de desarrollo (compose.eventos.yaml; en el CI, el mismo), con
SASL_SSL, SCRAM y ACLs, como en producción.

Los tests solo conocen la contraseña del administrador (infra/local/kafka/admin.env, que lee config/settings/test.py).
Con ella, cada test crea lo suyo y lo borra al terminar: topics de usar y tirar (`test.*`) y usuarios SCRAM de usar y
tirar con los permisos de un ROL del catálogo (infra/kafka/aprovisionar.py) sobre esos topics. Así se prueban las
ACLs de verdad sin tocar los usuarios ni los topics de desarrollo.

Sin broker, los tests de Kafka se saltan; con KAFKA_EXIGIR=1 (el CI), fallan: en el CI saltarse un test de seguridad
no puede pasar desapercibido.
"""

import importlib.util
import os
import secrets
import sys
import uuid
from functools import cache
from pathlib import Path

import pytest
from django.conf import settings

RAIZ = Path(__file__).resolve().parents[5]


@cache
def script():
    """infra/kafka/aprovisionar.py como módulo (el catálogo, config, planificar, ejecutar…)."""
    ruta = RAIZ / "infra" / "kafka" / "aprovisionar.py"
    spec = importlib.util.spec_from_file_location("infra_kafka_aprovisionar", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo  # dataclasses lo busca ahí
    spec.loader.exec_module(modulo)
    return modulo


def config_admin() -> dict:
    return script().config(
        settings.KAFKA_BOOTSTRAP_SERVERS,
        settings.KAFKA_ADMIN_USUARIO,
        settings.KAFKA_ADMIN_CONTRASENA,
        settings.KAFKA_CA,
    )


@cache
def motivo_para_no_probar() -> str | None:
    """None si hay broker y el admin entra; si no, por qué (para el skip, o para el fallo con KAFKA_EXIGIR=1)."""
    if not settings.KAFKA_ADMIN_CONTRASENA:
        return "sin credenciales de Kafka (uv run infra/kafka/aprovisionar.py desarrollo)"
    try:
        base = config_admin()
    except SystemExit as e:  # la CA no existe
        return str(e)
    if not script().puede_conectar(base, base["sasl.username"], base["sasl.password"]):
        return f"sin Kafka con SASL_SSL en {settings.KAFKA_BOOTSTRAP_SERVERS} (compose.eventos.yaml)"
    return None


def exigir_broker() -> None:
    if motivo := motivo_para_no_probar():
        if os.environ.get("KAFKA_EXIGIR") == "1":
            pytest.fail(f"KAFKA_EXIGIR=1 y {motivo}")
        pytest.skip(motivo)


def nombres_de_prueba():
    """Los recursos del catálogo con nombres de usar y tirar."""
    sufijo = uuid.uuid4().hex[:8]
    return script().Nombres(
        movimientos=f"test.movimientos.{sufijo}",
        membresias=f"test.membresias.{sufijo}",
        sesiones=f"test.sesiones.{sufijo}",
        aparcados=f"test.aparcados.{sufijo}",
        grupo=f"test-estadisticas-{sufijo}",
        grupo_reintentos=f"test-estadisticas-{sufijo}-reintentos",
    )


def usuario_temporal(admin, rol: str, nombres) -> tuple[str, str]:
    """Un usuario SCRAM nuevo con los permisos de `rol` sobre `nombres` (y nada más). Devuelve (usuario, contraseña)."""
    a = script()
    usuario, contrasena = f"test-{rol}-{uuid.uuid4().hex[:8]}", secrets.token_urlsafe(24)
    base = config_admin()
    plan = a.planificar(admin, base, {usuario: contrasena}, nombres=nombres, roles={usuario: rol})
    a.ejecutar(admin, plan)
    a.esperar_credencial(base, usuario, contrasena)
    return usuario, contrasena


def borrar_usuario(admin, usuario: str) -> None:
    """El usuario y sus ACLs (un plan sin permisos: todas sobran)."""
    a = script()
    plan = a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario])
    a.ejecutar(admin, plan)
```

Las *fixtures* (`backend/eventos/tests/infrastructure/conftest.py`, nuevo): `kafka` (el administrador), `nombres` (los *topics*, creados con sus particiones de producción y borrados al terminar) y `usuario_kafka(rol)` (un usuario nuevo con ese rol):

```python
# backend/eventos/tests/infrastructure/conftest.py
"""Los fixtures de Kafka de verdad (módulo 121): ver eventos/tests/infrastructure/kafka/broker.py."""

import pytest

from eventos.tests.infrastructure.kafka import broker


@pytest.fixture
def kafka():
    """El broker de desarrollo, como admin: {"admin": AdminClient, "base": config del admin}. Sin broker, skip."""
    from confluent_kafka.admin import AdminClient

    broker.exigir_broker()
    base = broker.config_admin()
    return {"admin": AdminClient(base), "base": base}


@pytest.fixture
def nombres(kafka):
    """Los topics del catálogo con nombres de usar y tirar (y sus particiones de producción); se borran al terminar."""
    from confluent_kafka.admin import NewTopic

    n = broker.nombres_de_prueba()
    topics = {n.movimientos: 3, n.membresias: 1, n.sesiones: 1, n.aparcados: 1}
    for f in kafka["admin"].create_topics([NewTopic(t, p, 1) for t, p in topics.items()]).values():
        f.result()
    yield n
    for f in kafka["admin"].delete_topics(list(topics)).values():
        f.result()


@pytest.fixture
def usuario_kafka(kafka, nombres):
    """usuario_kafka("relay") → la config de un cliente con un usuario NUEVO que tiene los permisos de ese rol sobre
    los topics de `nombres` (y nada más). El usuario y sus ACLs se borran al terminar."""
    creados = []

    def crear(rol: str, **cambios) -> dict:
        usuario, contrasena = broker.usuario_temporal(kafka["admin"], rol, nombres)
        creados.append(usuario)
        return {**kafka["base"], "sasl.username": usuario, "sasl.password": contrasena, **cambios}

    yield crear
    for usuario in creados:
        broker.borrar_usuario(kafka["admin"], usuario)
```

Los ataques, contra el *broker* de verdad (`backend/eventos/tests/infrastructure/kafka/test_seguridad_kafka.py`):

```python
# backend/eventos/tests/infrastructure/kafka/test_seguridad_kafka.py
"""Kafka con identidad (módulo 121): quién entra (SASL_SSL, SCRAM) y qué puede hacer (ACLs), contra el broker de verdad.

Cada test usa usuarios de usar y tirar con los permisos de un rol del catálogo (infra/kafka/aprovisionar.py) sobre
topics de usar y tirar (fixtures en ../conftest.py): lo que se prueba son las ACLs que se despliegan.
"""

import socket
import ssl
import threading
import time
import uuid

import pytest
from confluent_kafka import Consumer, KafkaError, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

from core.tests import pki
from eventos.tests.infrastructure.kafka import broker

SILENCIO = {"log_level": 0}  # librdkafka escribe cada reintento en stderr: aquí interesa el error, no el ruido


# ── Ayudas ──
def errores_al_conectar(config: dict, segundos: float = 6) -> list[KafkaError]:
    """Los errores de conexión (error_cb) de un productor que intenta pedir metadatos."""
    errores: list[KafkaError] = []
    p = Producer({**config, **SILENCIO, "error_cb": errores.append})
    with pytest.raises(KafkaException):
        p.list_topics(timeout=segundos)
    p.poll(0.5)
    return errores


def entregar(config: dict, topic: str, n: int = 1) -> list[KafkaError | None]:
    """Produce n mensajes y devuelve el resultado de cada entrega (None = confirmada por el broker)."""
    resultados: list[KafkaError | None] = []
    p = Producer({**config, **SILENCIO, "delivery.timeout.ms": 10_000})
    for i in range(n):
        p.produce(topic, key=b"k", value=f"m{i}".encode(), on_delivery=lambda e, _m: resultados.append(e))
    p.flush(15)
    return resultados


def leer(config: dict, topic: str, grupo: str, segundos: float = 15) -> tuple[list, list[KafkaError]]:
    """(mensajes, errores) de un consumidor de `grupo` suscrito a `topic` desde el principio."""
    c = Consumer(
        {**config, **SILENCIO, "group.id": grupo, "auto.offset.reset": "earliest", "enable.auto.commit": False}
    )
    c.subscribe([topic])
    mensajes, errores, fin = [], [], time.monotonic() + segundos
    try:
        while time.monotonic() < fin and not mensajes and not errores:
            m = c.poll(0.5)
            if m is None:
                continue
            (errores.append(m.error()) if m.error() else mensajes.append(m))
    finally:
        c.close()
    return mensajes, errores


def codigos(errores) -> set:
    return {e.code() for e in errores if e is not None}


# ── Autenticación: sin la credencial buena no se entra ──
def test_el_usuario_bueno_entra(usuario_kafka):
    config = usuario_kafka("relay")
    assert broker.script().puede_conectar(config, config["sasl.username"], config["sasl.password"])


def test_con_una_contrasena_mala_no_se_entra(usuario_kafka):
    config = usuario_kafka("relay", **{"sasl.password": "no-es-la-buena-no-es-la-buena"})
    errores = errores_al_conectar(config)
    assert KafkaError._AUTHENTICATION in codigos(errores)
    # en cualquiera: el primero puede ser el de ::1 (localhost en IPv6, sin broker) antes de probar 127.0.0.1
    assert any("invalid credentials with SASL mechanism SCRAM-SHA-512" in e.str() for e in errores)


def test_un_usuario_que_no_existe_no_entra(kafka):
    config = {**kafka["base"], "sasl.username": f"nadie-{uuid.uuid4().hex[:6]}", "sasl.password": "x" * 32}
    assert KafkaError._AUTHENTICATION in codigos(errores_al_conectar(config))


def test_sin_credenciales_solo_tls_el_broker_corta(kafka):
    """TLS bueno (nuestra CA) pero sin SASL: el broker espera el handshake de SASL y cierra la conexión."""
    config = {k: v for k, v in kafka["base"].items() if not k.startswith("sasl.")} | {"security.protocol": "SSL"}
    errores = errores_al_conectar(config)
    assert codigos(errores) <= {KafkaError._TRANSPORT, KafkaError._ALL_BROKERS_DOWN}
    assert errores  # nunca llega a pedir metadatos


def test_en_claro_plaintext_no_hay_kafka(kafka):
    """El cliente de antes del 121 (PLAINTEXT): el broker no habla Kafka sin TLS en ningún puerto."""
    errores = errores_al_conectar({"bootstrap.servers": kafka["base"]["bootstrap.servers"]})
    assert codigos(errores) <= {KafkaError._TRANSPORT, KafkaError._ALL_BROKERS_DOWN}
    assert errores


def test_con_otra_ca_el_cliente_no_se_fia_del_broker(kafka, tmp_path):
    """El cliente solo confía en NUESTRA CA: con otra, el handshake falla antes de mandar la contraseña."""
    ca = pki.script()
    ajena = tmp_path / "ajena.crt"
    ajena.write_bytes(ca.pem_certificado(ca.crear_ca("Otra CA").certificado))
    errores = errores_al_conectar({**kafka["base"], "ssl.ca.location": str(ajena)})
    assert KafkaError._SSL in codigos(errores)
    assert "certificate verify failed" in " ".join(e.str() for e in errores)


@pytest.fixture
def servidor_tls(tmp_path):
    """servidor_tls(dns) → (puerto, ca, handshakes): un servidor TLS con un certificado de una CA de usar y tirar para
    esos nombres. Cuenta los handshakes completos (después no habla Kafka: basta para ver si el cliente se fía)."""
    ca = pki.script()
    autoridad = ca.crear_ca("CA de la prueba")
    (tmp_path / "ca.crt").write_bytes(ca.pem_certificado(autoridad.certificado))
    hilos, conexiones = [], []

    def crear(dns: tuple[str, ...]):
        e = ca.emitir(autoridad, ca.Perfil("kafka", "kafka", dns, frozenset({ca.SERVIDOR})))
        (tmp_path / "s.crt").write_bytes(ca.pem_certificado(e.certificado))
        (tmp_path / "s.key").write_bytes(ca.pem_clave(e.clave))
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contexto.load_cert_chain(tmp_path / "s.crt", tmp_path / "s.key")
        escucha = socket.create_server(("127.0.0.1", 0))
        escucha.settimeout(8)
        conexiones.append(escucha)
        handshakes = []

        def atender():
            try:
                while True:
                    s, _ = escucha.accept()
                    try:
                        with contexto.wrap_socket(s, server_side=True):
                            handshakes.append(1)
                    except (ssl.SSLError, OSError):
                        pass
            except OSError:
                return

        hilo = threading.Thread(target=atender, daemon=True)
        hilo.start()
        hilos.append(hilo)
        return escucha.getsockname()[1], tmp_path / "ca.crt", handshakes

    yield crear
    for c in conexiones:
        c.close()


@pytest.mark.parametrize(("dns", "se_fia"), [(("otro-servidor",), False), (("localhost",), True)])
def test_el_cliente_comprueba_el_nombre_del_certificado(servidor_tls, settings, dns, se_fia):
    """La configuración del relay con un "broker" de NUESTRA CA (aquí, la de la prueba) pero con otro nombre: con
    ssl.endpoint.identification.algorithm=https, el handshake no termina. Sin broker de verdad: solo el TLS."""
    from eventos.infrastructure.messaging.kafka import config_base

    puerto, ca, handshakes = servidor_tls(dns)
    settings.KAFKA_BOOTSTRAP_SERVERS, settings.KAFKA_CA = f"localhost:{puerto}", str(ca)
    errores: list[KafkaError] = []
    p = Producer({**config_base("u", "p"), **SILENCIO, "error_cb": errores.append})
    with pytest.raises(KafkaException):
        p.list_topics(timeout=3)
    p.poll(0.5)
    assert bool(handshakes) is se_fia
    if not se_fia:
        assert KafkaError._SSL in codigos(errores)
        # el nombre no casa: lo mismo que una CA ajena (en cualquiera de los errores: el primero puede ser el de ::1)
        assert any("certificate verify failed" in e.str() for e in errores)


# ── Autorización: cada usuario, lo suyo ──
def test_el_relay_escribe_en_sus_topics(usuario_kafka, nombres):
    relay = usuario_kafka("relay")
    for topic in nombres.eventos:
        assert entregar(relay, topic) == [None]


def test_el_relay_es_idempotente_sin_permisos_de_cluster(usuario_kafka, nombres, kafka):
    """enable.idempotence pide un producer id (InitProducerId): desde Kafka 3.0 (KIP-679) basta WRITE en un topic,
    sin IdempotentWrite sobre el clúster. El catálogo no lo da, y el relay idempotente funciona."""
    acls = broker.script().enlaces("x", broker.script().permisos("gastos-relay"))
    assert {a.restype.name for a in acls} == {"TOPIC"}
    relay = usuario_kafka("relay", **{"enable.idempotence": True, "acks": "all"})
    assert entregar(relay, nombres.movimientos, n=5) == [None] * 5


def test_el_relay_no_puede_leer(usuario_kafka, nombres):
    relay = usuario_kafka("relay")
    assert entregar(relay, nombres.movimientos) == [None]
    mensajes, errores = leer(relay, nombres.movimientos, nombres.grupo)
    assert not mensajes
    assert codigos(errores) & {KafkaError.GROUP_AUTHORIZATION_FAILED, KafkaError.TOPIC_AUTHORIZATION_FAILED}


def test_el_relay_no_escribe_en_la_dlq_de_estadisticas(usuario_kafka, nombres):
    assert codigos(entregar(usuario_kafka("relay"), nombres.aparcados)) == {KafkaError.TOPIC_AUTHORIZATION_FAILED}


def test_el_relay_no_crea_topics(usuario_kafka):
    relay = AdminClient({**usuario_kafka("relay"), **SILENCIO})
    nombre = f"test.intruso.{uuid.uuid4().hex[:8]}"
    with pytest.raises(KafkaException) as e:
        relay.create_topics([NewTopic(nombre, 1, 1)], request_timeout=10)[nombre].result()
    assert e.value.args[0].code() in (KafkaError.TOPIC_AUTHORIZATION_FAILED, KafkaError.CLUSTER_AUTHORIZATION_FAILED)


def test_estadisticas_lee_los_eventos_con_su_grupo(usuario_kafka, nombres, kafka):
    assert entregar(kafka["base"], nombres.movimientos) == [None]
    mensajes, errores = leer(usuario_kafka("estadisticas"), nombres.movimientos, nombres.grupo)
    assert [m.value() for m in mensajes] == [b"m0"] and not errores


def test_estadisticas_no_puede_escribir_en_gastos_movimientos(usuario_kafka, nombres):
    """Solo el relay publica eventos: un estadisticas comprometido no puede inventarse movimientos."""
    assert codigos(entregar(usuario_kafka("estadisticas"), nombres.movimientos)) == {
        KafkaError.TOPIC_AUTHORIZATION_FAILED
    }


def test_estadisticas_escribe_y_lee_su_dlq(usuario_kafka, nombres):
    estadisticas = usuario_kafka("estadisticas")
    assert entregar(estadisticas, nombres.aparcados) == [None]
    mensajes, _ = leer(estadisticas, nombres.aparcados, nombres.grupo_reintentos)
    assert len(mensajes) == 1


def test_estadisticas_con_otro_grupo_no(usuario_kafka, nombres, kafka):
    assert entregar(kafka["base"], nombres.movimientos) == [None]
    mensajes, errores = leer(usuario_kafka("estadisticas"), nombres.movimientos, "un-grupo-que-no-es-el-suyo")
    assert not mensajes and KafkaError.GROUP_AUTHORIZATION_FAILED in codigos(errores)


def test_estadisticas_no_borra_topics(usuario_kafka, nombres):
    estadisticas = AdminClient({**usuario_kafka("estadisticas"), **SILENCIO})
    with pytest.raises(KafkaException) as e:
        estadisticas.delete_topics([nombres.movimientos], request_timeout=10)[nombres.movimientos].result()
    assert e.value.args[0].code() == KafkaError.TOPIC_AUTHORIZATION_FAILED


def test_kafka_ui_lee_pero_no_escribe(usuario_kafka, nombres, kafka):
    assert entregar(kafka["base"], nombres.movimientos) == [None]
    ui = usuario_kafka("kafka-ui")
    assert codigos(entregar(ui, nombres.movimientos)) == {KafkaError.TOPIC_AUTHORIZATION_FAILED}
    # Lee sin grupo (assign), como el panel: los mensajes de un topic, desde el principio
    from confluent_kafka import TopicPartition

    c = Consumer({**ui, **SILENCIO, "group.id": "kafka-ui-no-confirma", "enable.auto.commit": False})
    particiones = c.list_topics(nombres.movimientos, timeout=10).topics[nombres.movimientos].partitions
    c.assign([TopicPartition(nombres.movimientos, p, 0) for p in particiones])
    mensaje, fin = None, time.monotonic() + 15
    while mensaje is None and time.monotonic() < fin:
        m = c.poll(0.5)
        mensaje = m if m is not None and not m.error() else None
    c.close()
    assert mensaje is not None and mensaje.value() == b"m0"


def test_kafka_ui_no_borra_ni_crea(usuario_kafka, nombres):
    ui = AdminClient({**usuario_kafka("kafka-ui"), **SILENCIO})
    with pytest.raises(KafkaException):
        ui.delete_topics([nombres.movimientos], request_timeout=10)[nombres.movimientos].result()
    nombre = f"test.intruso.{uuid.uuid4().hex[:8]}"
    with pytest.raises(KafkaException):
        ui.create_topics([NewTopic(nombre, 1, 1)], request_timeout=10)[nombre].result()


# ── El aprovisionamiento: idempotente y declarativo ──
def test_aplicar_dos_veces_no_cambia_nada(kafka, nombres):
    a, admin, base = broker.script(), kafka["admin"], kafka["base"]
    usuario, contrasena = broker.usuario_temporal(admin, "estadisticas", nombres)
    try:
        segundo = a.planificar(admin, base, {usuario: contrasena}, nombres=nombres, roles={usuario: "estadisticas"})
        assert segundo.vacio()
        assert a.resumen(segundo) == [f"usuario {usuario}: contraseña al día"]
    finally:
        broker.borrar_usuario(admin, usuario)


def test_una_acl_puesta_a_mano_desaparece(kafka, nombres, usuario_kafka):
    """Alguien da WRITE en gastos.movimientos a estadisticas a mano: el siguiente aplicar la quita."""
    a, admin = broker.script(), kafka["admin"]
    estadisticas = usuario_kafka("estadisticas")
    usuario = estadisticas["sasl.username"]
    de_mas = a.enlaces(usuario, [a.Permiso("topic", nombres.movimientos, ("WRITE",))])
    for f in admin.create_acls(list(de_mas)).values():
        f.result()
    plan = a.planificar(admin, kafka["base"], {}, nombres=nombres, roles={usuario: "estadisticas"})
    assert plan.acls_sobrantes == de_mas and not plan.acls_nuevas
    a.ejecutar(admin, plan)
    assert a.planificar(admin, kafka["base"], {}, nombres=nombres, roles={usuario: "estadisticas"}).vacio()


def test_una_contrasena_cambiada_se_vuelve_a_poner(kafka, nombres, usuario_kafka):
    a, admin = broker.script(), kafka["admin"]
    relay = usuario_kafka("relay")
    usuario, buena = relay["sasl.username"], relay["sasl.password"]
    plan = a.planificar(admin, kafka["base"], {usuario: "otra-" + buena}, nombres=nombres, roles={usuario: "relay"})
    assert list(plan.usuarios_nuevos) == [usuario]
    assert all("otra-" not in linea and buena not in linea for linea in a.resumen(plan))  # sin contraseñas


def test_podar_borra_usuarios_y_acls_que_no_son_del_catalogo(kafka, nombres):
    a, admin, base = broker.script(), kafka["admin"], kafka["base"]
    huerfano, _ = broker.usuario_temporal(admin, "relay", nombres)
    try:
        plan = a.planificar(admin, base, {}, podar=True)
        assert huerfano in plan.usuarios_sobrantes
        assert {x.principal for x in plan.acls_sobrantes} >= {f"User:{huerfano}"}
        assert "admin" not in plan.usuarios_sobrantes and "kafka" not in plan.usuarios_sobrantes
    finally:
        broker.borrar_usuario(admin, huerfano)


# ── La caducidad de su certificado (la alerta certificado-caduca del 120) ──
def test_los_dias_que_le_quedan_al_certificado_que_sirve_el_broker(kafka, settings):
    from pathlib import Path

    from core.infrastructure.telemetry.caducidad_tls import dias_del_broker

    dias, atributos = dias_del_broker(settings.KAFKA_BOOTSTRAP_SERVERS, Path(settings.KAFKA_CA))
    assert atributos == {"certificado": "kafka", "tipo": "servicio"} and 0 < dias <= 90


def test_un_broker_con_un_certificado_de_otra_ca_no_da_dato(servidor_tls, tmp_path):
    from core.infrastructure.telemetry.caducidad_tls import dias_del_broker

    puerto, _ca_de_la_prueba, _ = servidor_tls(("localhost",))
    ca = pki.script()
    otra = tmp_path / "otra.crt"
    otra.write_bytes(ca.pem_certificado(ca.crear_ca("Otra").certificado))
    with pytest.raises(ssl.SSLCertVerificationError):
        dias_del_broker(f"localhost:{puerto}", otra)
```

| Ataque | Lo que pasa | ¿Lo consigue? |
|---|---|---|
| Contraseña mala / usuario que no existe | `_AUTHENTICATION`, "*invalid credentials with SASL mechanism SCRAM-SHA-512*" | No |
| Solo TLS, sin SASL | El *broker* corta la conexión | No |
| `PLAINTEXT` (el cliente del 85) | No hay Kafka en claro en ningún puerto | No |
| Un *broker* con un certificado de otra CA | `_SSL` "*certificate verify failed*": el cliente no manda nada | No |
| Un servidor de nuestra CA con **otro nombre** (`otro-servidor`) | El mismo `certificate verify failed`; con `localhost`, el *handshake* termina | No |
| El *relay* lee, escribe en la DLQ o crea un *topic* | `GROUP/TOPIC_AUTHORIZATION_FAILED`, `TOPIC_AUTHORIZATION_FAILED`, `TOPIC/CLUSTER_AUTHORIZATION_FAILED` | No |
| Estadísticas escribe en `gastos.movimientos` | `TOPIC_AUTHORIZATION_FAILED` | No |
| Estadísticas lee con otro grupo | `GROUP_AUTHORIZATION_FAILED` | No |
| Estadísticas o `kafka-ui` borran un *topic*; `kafka-ui` escribe o crea uno | `TOPIC_AUTHORIZATION_FAILED` | No |
| El *relay* escribe en sus tres *topics*, con idempotencia y sin permisos de clúster | Entregado | **Sí** |
| Estadísticas lee con su grupo, y escribe y lee su DLQ; `kafka-ui` lee sin grupo | Leído / entregado | **Sí** |

🔎 **librdkafka da el mismo error para una CA ajena que para un nombre que no casa**: `certificate verify failed`. Por eso el test del nombre usa un servidor TLS propio (con una CA de la prueba) y cuenta los *handshakes* completos: con `otro-servidor`, ninguno; con `localhost`, uno.

Los del aprovisionamiento, también contra el *broker*: aplicar dos veces no cambia nada, una ACL puesta a mano desaparece, una contraseña cambiada se vuelve a poner (y el resumen no lleva contraseñas), y `--podar` borra lo que no es del catálogo sin tocar nunca `admin` ni `kafka`. Y la caducidad: el certificado que sirve el *broker* (90 días como mucho, `kafka`) y, con otra CA, sin dato.

Sin *broker*: las claves exactas del cliente, que sin credenciales o sin CA no arranca nada (ni el *relay*, ni `publicar_eventos`, ni `crear_topics`), que una credencial rechazada va al *log* como error, y **el catálogo** (los nombres son los de `crear_topics` y los de estadísticas; solo el *relay* escribe eventos y solo estadísticas su DLQ; nadie tiene `CREATE`, `ALTER`, `ALL` ni `IDEMPOTENT_WRITE`; `kafka-ui`, solo lectura). Y las contraseñas de desarrollo: el formato, una distinta por usuario, que no se regeneran, sus permisos y que no salen por pantalla. Todo en `backend/eventos/tests/infrastructure/kafka/test_configuracion_kafka.py`:

```python
# backend/eventos/tests/infrastructure/kafka/test_configuracion_kafka.py
"""La configuración de Kafka del módulo 121, sin broker: los clientes, el catálogo de ACLs y las credenciales de
desarrollo."""

import logging
import re
import stat

import pytest
from confluent_kafka import KafkaError
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

from core.tests import pki
from eventos.infrastructure.messaging import kafka
from eventos.tests.infrastructure.kafka import broker


@pytest.fixture
def credenciales(settings):
    ca = pki.directorio() / "backend" / "ca.crt"  # una CA de verdad (la de los tests): librdkafka la carga
    settings.KAFKA_USUARIO, settings.KAFKA_CONTRASENA = "gastos-relay", "secreta"
    settings.KAFKA_ADMIN_USUARIO, settings.KAFKA_ADMIN_CONTRASENA = "admin", "muy-secreta"
    settings.KAFKA_CA, settings.KAFKA_BOOTSTRAP_SERVERS = str(ca), "kafka:9092"
    return settings


# ── Los clientes ──
def test_el_relay_va_por_sasl_ssl_con_scram_y_su_usuario(credenciales):
    c = kafka.config_base(credenciales.KAFKA_USUARIO, credenciales.KAFKA_CONTRASENA)
    assert {k: v for k, v in c.items() if k != "error_cb"} == {
        "bootstrap.servers": "kafka:9092",
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-512",
        "sasl.username": "gastos-relay",
        "sasl.password": "secreta",
        "ssl.ca.location": credenciales.KAFKA_CA,
        "ssl.endpoint.identification.algorithm": "https",
    }


@pytest.mark.parametrize("falta", ["KAFKA_USUARIO", "KAFKA_CONTRASENA"])
def test_sin_credenciales_el_relay_no_arranca(credenciales, falta):
    setattr(credenciales, falta, "")
    with pytest.raises(ImproperlyConfigured, match="faltan KAFKA_USUARIO y KAFKA_CONTRASENA"):
        kafka.productor()


def test_sin_credenciales_publicar_eventos_no_arranca(credenciales):
    credenciales.KAFKA_CONTRASENA = ""
    with pytest.raises(ImproperlyConfigured):
        call_command("publicar_eventos", "--una-vez")


def test_crear_topics_es_el_admin_y_sin_su_contrasena_no_arranca(credenciales):
    assert kafka.admin() is not None
    credenciales.KAFKA_ADMIN_CONTRASENA = ""
    with pytest.raises(ImproperlyConfigured, match="KAFKA_ADMIN_USUARIO y KAFKA_ADMIN_CONTRASENA"):
        call_command("crear_topics")


def test_sin_la_ca_no_hay_cliente(credenciales, tmp_path):
    credenciales.KAFKA_CA = str(tmp_path / "no-existe.crt")
    with pytest.raises(ImproperlyConfigured, match="KAFKA_CA=.*no existe"):
        kafka.productor()


def test_en_los_tests_el_relay_no_tiene_credenciales():
    """config/settings/test.py: cada test que lo necesita le da un usuario de usar y tirar."""
    from django.conf import settings

    assert settings.KAFKA_USUARIO == "" and settings.KAFKA_CONTRASENA == ""


def test_una_credencial_rechazada_va_al_log_como_error(caplog):
    caplog.set_level(logging.WARNING, logger="eventos.infrastructure.messaging.kafka")
    kafka._error(KafkaError(KafkaError._AUTHENTICATION, "SASL authentication error: invalid credentials"))
    kafka._error(KafkaError(KafkaError._TRANSPORT, "Connection refused"))
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("ERROR", "Kafka rechaza las credenciales: SASL authentication error: invalid credentials"),
        ("WARNING", "Kafka: Connection refused"),
    ]


# ── El catálogo (infra/kafka/aprovisionar.py) ──
def test_el_catalogo_usa_los_topics_de_crear_topics():
    n = broker.script().Nombres()
    assert {*n.eventos, n.aparcados} == set(kafka.TOPICS)


def test_el_catalogo_usa_los_nombres_de_estadisticas():
    """Los de estadisticas/ajustes.py (otro proyecto, otro entorno virtual: se leen del archivo)."""
    ajustes = (broker.RAIZ / "estadisticas" / "estadisticas" / "ajustes.py").read_text()
    valor = {m[0]: m[1] for m in re.findall(r'^\s+(\w+): str = "([^"]*)"', ajustes, re.M)}
    n = broker.script().Nombres()
    assert (valor["kafka_grupo"], valor["topic_dlq"]) == (n.grupo, n.aparcados)
    assert (valor["topic_movimientos"], valor["topic_membresias"], valor["topic_sesiones"]) == n.eventos
    reintentos = broker.RAIZ / "estadisticas" / "estadisticas" / "infrastructure" / "consumer" / "reintentos_kafka.py"
    assert '"group.id": f"{a.kafka_grupo}-reintentos"' in reintentos.read_text()
    assert n.grupo_reintentos == f"{n.grupo}-reintentos"


def _operaciones(usuario: str) -> dict[tuple[str, str], set[str]]:
    a = broker.script()
    resultado: dict[tuple[str, str], set[str]] = {}
    for p in a.permisos(usuario):
        resultado.setdefault((p.recurso, p.nombre), set()).update(p.operaciones)
    return resultado


def test_solo_el_relay_escribe_eventos_y_solo_estadisticas_su_dlq():
    n = broker.script().Nombres()
    escriben = {
        (u, nombre)
        for u in broker.script().USUARIOS
        for (recurso, nombre), ops in _operaciones(u).items()
        if recurso == "topic" and "WRITE" in ops
    }
    assert escriben == {("gastos-relay", t) for t in n.eventos} | {("estadisticas", n.aparcados)}


def test_nadie_del_catalogo_crea_altera_ni_es_todo():
    """Crear topics, cambiar su configuración o las ACLs, y ALL: solo el admin (super user)."""
    peligrosas = {"CREATE", "ALTER", "ALTER_CONFIGS", "ALL", "CLUSTER_ACTION", "IDEMPOTENT_WRITE"}
    for usuario in broker.script().USUARIOS:
        for ops in _operaciones(usuario).values():
            assert not ops & peligrosas, usuario


def test_el_relay_no_tiene_nada_mas_que_sus_tres_topics():
    n = broker.script().Nombres()
    assert _operaciones("gastos-relay") == {("topic", t): {"WRITE", "DESCRIBE"} for t in n.eventos}


def test_kafka_ui_es_de_solo_lectura():
    for (_recurso, _nombre), ops in _operaciones("kafka-ui").items():
        assert ops <= {"READ", "DESCRIBE", "DESCRIBE_CONFIGS"}


def test_la_variable_de_cada_contrasena():
    a = broker.script()
    assert [a.variable(u) for u in a.USUARIOS] == [
        "KAFKA_CONTRASENA_GASTOS_RELAY",
        "KAFKA_CONTRASENA_ESTADISTICAS",
        "KAFKA_CONTRASENA_KAFKA_UI",
    ]
    assert a.contrasenas({"KAFKA_CONTRASENA_GASTOS_RELAY": "x", "KAFKA_CONTRASENA_KAFKA_UI": ""}) == {
        "gastos-relay": "x"
    }


# ── Las credenciales de desarrollo ──
def test_desarrollo_genera_las_que_faltan_y_conserva_las_que_hay(tmp_path):
    a = broker.script()
    salida = tmp_path / "kafka"
    a.preparar_desarrollo(salida)
    antes = a.leer_env(salida / "contrasenas.env")
    assert set(antes) == {"KAFKA_ADMIN_CONTRASENA", *(a.variable(u) for u in a.USUARIOS)}
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{32}", v) for v in antes.values())  # lo que acepta arrancar.sh
    assert len(set(antes.values())) == len(antes)  # una distinta por usuario

    a.preparar_desarrollo(salida)
    assert a.leer_env(salida / "contrasenas.env") == antes  # no las cambia: el broker ya las tiene
    assert stat.S_IMODE(salida.stat().st_mode) == 0o700
    archivos = {p.name: stat.S_IMODE(p.stat().st_mode) for p in salida.iterdir()}
    assert archivos == dict.fromkeys(
        ["contrasenas.env", "broker.env", "admin.env", "relay.env", "estadisticas.env", "kafka-ui.env"], 0o600
    )
    relay = a.leer_env(salida / "relay.env")
    assert relay == {"KAFKA_USUARIO": "gastos-relay", "KAFKA_CONTRASENA": antes["KAFKA_CONTRASENA_GASTOS_RELAY"]}
    assert a.leer_env(salida / "broker.env") == {"ADMIN_CONTRASENA": antes["KAFKA_ADMIN_CONTRASENA"]}
    ui = (salida / "kafka-ui.env").read_text()
    assert f'username="kafka-ui" password="{antes["KAFKA_CONTRASENA_KAFKA_UI"]}"' in ui


def test_desarrollo_no_imprime_contrasenas(tmp_path, capsys, monkeypatch):
    a = broker.script()
    monkeypatch.setattr(a, "DESARROLLO", tmp_path / "infra" / "local" / "kafka")
    monkeypatch.setattr(a, "RAIZ", tmp_path)
    assert a.main(["desarrollo"]) == 0
    salida = capsys.readouterr().out
    for v in a.leer_env(tmp_path / "infra" / "local" / "kafka" / "contrasenas.env").values():
        assert v not in salida
```

El test del *relay* contra un Kafka de verdad (85), con el productor de verdad y un usuario del rol `relay`. Comprueba lo publicado leyendo como administrador, porque el *relay* no puede leer:

```diff
diff --git a/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py b/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
index 76ed748..71daddd 100644
--- a/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
+++ b/backend/eventos/tests/infrastructure/relay/test_publicar_lote.py
@@ -131,44 +131,24 @@ def test_el_sondeo_no_deja_trazas(telemetria):
     ] == []
 
 
-# ── Contra un Kafka de verdad (docker compose -f compose.yaml -f compose.eventos.yaml up -d kafka) ──
-def kafka_disponible() -> bool:
-    from confluent_kafka.admin import AdminClient
-    from django.conf import settings
-
-    try:
-        AdminClient({"bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS}).list_topics(timeout=2)
-        return True
-    except Exception:  # noqa: BLE001
-        return False
-
-
-@pytest.fixture
-def topic_temporal():
-    """Un topic de usar y tirar con 3 particiones, para no mezclarse con los datos de desarrollo."""
-    from confluent_kafka.admin import AdminClient, NewTopic
-
-    admin = AdminClient({"bootstrap.servers": "localhost:9092"})
-    nombre = f"test.movimientos.{uuid.uuid4().hex[:8]}"
-    admin.create_topics([NewTopic(nombre, num_partitions=3, replication_factor=1)])[nombre].result()
-    yield nombre
-    admin.delete_topics([nombre])[nombre].result()
-
-
-@pytest.mark.skipif(not kafka_disponible(), reason="sin Kafka en localhost:9092")
-def test_contra_kafka_de_verdad(tres_eventos, topic_temporal):
+# ── Contra un Kafka de verdad, con SASL_SSL y ACLs (compose.eventos.yaml; fixtures en ../conftest.py) ──
+def test_contra_kafka_de_verdad(tres_eventos, nombres, usuario_kafka, kafka, settings):
+    """El productor del relay (productor(), con su configuración de verdad) y un usuario con los permisos del relay."""
     import time
 
     from confluent_kafka import Consumer
 
     from eventos.infrastructure.messaging.kafka import productor
 
-    EventoPendiente.objects.update(topic=topic_temporal)
+    relay_ = usuario_kafka("relay")
+    settings.KAFKA_USUARIO, settings.KAFKA_CONTRASENA = relay_["sasl.username"], relay_["sasl.password"]
+    EventoPendiente.objects.update(topic=nombres.movimientos)
     assert relay.publicar_lote(productor()) == 3
 
-    consumidor = Consumer({"bootstrap.servers": "localhost:9092", "group.id": f"test-{uuid.uuid4()}",
-                           "auto.offset.reset": "earliest", "enable.auto.commit": False})  # fmt: skip
-    consumidor.subscribe([topic_temporal])
+    # Lo comprueba el admin: el relay no puede leer (test_seguridad_kafka.py)
+    consumidor = Consumer({**kafka["base"], "group.id": f"test-{uuid.uuid4()}", "auto.offset.reset": "earliest",
+                           "enable.auto.commit": False})  # fmt: skip
+    consumidor.subscribe([nombres.movimientos])
     leidos, limite = [], time.monotonic() + 30
     while len(leidos) < 3 and time.monotonic() < limite:
         msg = consumidor.poll(1)
```

### 7.2 Estadísticas

Las mismas ayudas, en el otro proyecto (`estadisticas/tests/infrastructure/broker_kafka.py`; otro entorno virtual: no comparten código, cada uno carga el *script*):

```python
# estadisticas/tests/infrastructure/broker_kafka.py
"""Kafka de verdad en los tests (módulo 121): el broker de desarrollo (compose.eventos.yaml; en el CI, el mismo), con
SASL_SSL, SCRAM y ACLs, como en producción.

Los tests solo conocen la contraseña del administrador: KAFKA_ADMIN_CONTRASENA o ../infra/local/kafka/admin.env (uv run
infra/kafka/aprovisionar.py desarrollo). Con ella, cada test crea sus topics de usar y tirar y un usuario SCRAM de usar
y tirar con los permisos del rol `estadisticas` del catálogo (infra/kafka/aprovisionar.py) sobre ellos, y el servicio
se conecta con ese usuario: lo que se prueba son las ACLs que se despliegan. Sin broker, se saltan; con
KAFKA_EXIGIR=1 (el CI), fallan. Lo mismo que eventos/tests/infrastructure/kafka/broker.py en Django.
"""

import importlib.util
import os
import secrets
import sys
import uuid
from functools import cache
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]


@cache
def script():
    """infra/kafka/aprovisionar.py como módulo (el catálogo, config, planificar, ejecutar…)."""
    ruta = RAIZ / "infra" / "kafka" / "aprovisionar.py"
    spec = importlib.util.spec_from_file_location("infra_kafka_aprovisionar", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo  # dataclasses lo busca ahí
    spec.loader.exec_module(modulo)
    return modulo


def ca() -> Path:
    return Path(os.environ.get("KAFKA_CA") or RAIZ / "infra" / "local" / "ca" / "ca" / "ca.crt")


def bootstrap() -> str:
    return os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")


def _contrasena_admin() -> str:
    if valor := os.environ.get("KAFKA_ADMIN_CONTRASENA"):
        return valor
    archivo = RAIZ / "infra" / "local" / "kafka" / "admin.env"
    return script().leer_env(archivo).get("KAFKA_ADMIN_CONTRASENA", "") if archivo.is_file() else ""


@cache
def motivo_para_no_probar() -> str | None:
    if not _contrasena_admin():
        return "sin credenciales de Kafka (uv run infra/kafka/aprovisionar.py desarrollo)"
    if not ca().is_file():
        return f"sin la CA de desarrollo en {ca()} (uv run infra/ca/crear.py desarrollo)"
    base = config_admin()
    if not script().puede_conectar(base, base["sasl.username"], base["sasl.password"]):
        return f"sin Kafka con SASL_SSL en {bootstrap()} (compose.eventos.yaml)"
    return None


def exigir_broker() -> None:
    if motivo := motivo_para_no_probar():
        if os.environ.get("KAFKA_EXIGIR") == "1":
            pytest.fail(f"KAFKA_EXIGIR=1 y {motivo}")
        pytest.skip(motivo)


def config_admin() -> dict:
    return script().config(bootstrap(), script().ADMIN, _contrasena_admin(), ca())


def usuario_temporal(admin, rol: str, nombres) -> tuple[str, str]:
    """Un usuario SCRAM nuevo con los permisos de `rol` sobre `nombres` (y nada más). Devuelve (usuario, contraseña)."""
    a = script()
    usuario, contrasena = f"test-{rol}-{uuid.uuid4().hex[:8]}", secrets.token_urlsafe(24)
    plan = a.planificar(admin, config_admin(), {usuario: contrasena}, nombres=nombres, roles={usuario: rol})
    a.ejecutar(admin, plan)
    a.esperar_credencial(config_admin(), usuario, contrasena)
    return usuario, contrasena


def borrar_usuario(admin, usuario: str) -> None:
    a = script()
    a.ejecutar(admin, a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario]))
```

La *fixture* `topics` vive en el `conftest.py` de infraestructura y, además de los *topics*, crea un usuario con el rol `estadisticas` y conecta el servicio con él. Los tests del consumidor del 85 y el 89 (orden, *offsets*, fallos, la DLQ, reconstruir, el retraso, `reintentar`) corren así **con las ACLs de producción**:

```diff
diff --git a/estadisticas/tests/infrastructure/conftest.py b/estadisticas/tests/infrastructure/conftest.py
index ebbef6d..9d6ab47 100644
--- a/estadisticas/tests/infrastructure/conftest.py
+++ b/estadisticas/tests/infrastructure/conftest.py
@@ -8,6 +8,7 @@ import io
 import json
 import os
 import time
+import uuid
 from types import SimpleNamespace
 from urllib.error import URLError
 
@@ -162,6 +163,48 @@ def token_de_servicio():
     return _token
 
 
+# ── Módulo 121: Kafka de verdad, con SASL_SSL y las ACLs de estadísticas (tests/infrastructure/broker_kafka.py) ──
+@pytest.fixture
+def topics(monkeypatch):
+    """Topics, grupo y usuario de usar y tirar: un test NUNCA escribe en los topics de desarrollo (ver el módulo 85)
+    y el servicio se conecta con los permisos que tendrá en producción (módulo 121)."""
+    from confluent_kafka.admin import AdminClient, NewTopic
+    from pydantic import SecretStr
+
+    from estadisticas.ajustes import ajustes
+    from tests.infrastructure import broker_kafka
+
+    broker_kafka.exigir_broker()
+    admin = AdminClient(broker_kafka.config_admin())
+    sufijo = uuid.uuid4().hex[:8]
+    nombres = broker_kafka.script().Nombres(
+        movimientos=f"test.movimientos.{sufijo}",
+        membresias=f"test.membresias.{sufijo}",
+        sesiones=f"test.sesiones.{sufijo}",
+        aparcados=f"test.aparcados.{sufijo}",  # el consumidor no lo crea: solo comprueba que existe (como crear_topics)
+        grupo=f"test-{sufijo}",
+        grupo_reintentos=f"test-{sufijo}-reintentos",
+    )
+    nuevos = [NewTopic(nombres.movimientos, 3, 1), NewTopic(nombres.membresias, 1, 1)]
+    nuevos += [NewTopic(nombres.sesiones, 1, 1), NewTopic(nombres.aparcados, 1, 1)]
+    for f in admin.create_topics(nuevos).values():
+        f.result()
+    usuario, contrasena = broker_kafka.usuario_temporal(admin, "estadisticas", nombres)
+    a = ajustes()
+    monkeypatch.setattr(a, "topic_movimientos", nombres.movimientos)
+    monkeypatch.setattr(a, "topic_membresias", nombres.membresias)
+    monkeypatch.setattr(a, "topic_sesiones", nombres.sesiones)  # módulo 92: tampoco se lee el de desarrollo
+    monkeypatch.setattr(a, "kafka_grupo", nombres.grupo)
+    monkeypatch.setattr(a, "topic_dlq", nombres.aparcados)
+    monkeypatch.setattr(a, "kafka_usuario", usuario)
+    monkeypatch.setattr(a, "kafka_contrasena", SecretStr(contrasena))
+    monkeypatch.setattr(a, "kafka_ca", broker_kafka.ca())
+    yield nombres.movimientos
+    broker_kafka.borrar_usuario(admin, usuario)
+    for f in admin.delete_topics([t.topic for t in nuevos]).values():
+        f.result()
+
+
 @pytest.fixture
 async def motor_asincrono(anyio_backend):
     """El motor de los use cases, iniciado en el event loop del test, como lo inicia el lifespan de la API."""
```

```diff
diff --git a/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py b/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
index 265f051..ca76618 100644
--- a/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
+++ b/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
@@ -1,4 +1,5 @@
-"""El consumidor contra un Kafka de verdad (módulos 85 y 89): orden, offsets, fallos y reconstrucción."""
+"""El consumidor contra un Kafka de verdad (módulos 85, 89 y 121): orden, offsets, fallos y reconstrucción, con SASL_SSL
+y con las ACLs del usuario de estadísticas."""
 
 import asyncio
 import json
@@ -19,44 +20,13 @@ from estadisticas.infrastructure.database.repositories.movimiento_command_reposi
     MovimientoCommandRepositorySQL,
 )
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
+from tests.infrastructure import broker_kafka
 
-KAFKA = {"bootstrap.servers": ajustes().kafka_bootstrap_servers}
+# Módulo 121: lo que hacen los tests "desde fuera" (publicar los eventos, leer la DLQ, mirar el grupo) va con el admin;
+# el servicio, con un usuario de usar y tirar con las ACLs de estadísticas (fixture topics). Sin broker, {}
+KAFKA = broker_kafka.config_admin() if broker_kafka.motivo_para_no_probar() is None else {}
 
-
-def kafka_disponible() -> bool:
-    from confluent_kafka.admin import AdminClient
-
-    try:
-        AdminClient(KAFKA).list_topics(timeout=2)
-        return True
-    except Exception:  # noqa: BLE001
-        return False
-
-
-pytestmark = [pytest.mark.kafka, pytest.mark.skipif(not kafka_disponible(), reason=f"sin Kafka en {KAFKA}")]
-
-
-@pytest.fixture
-def topics(monkeypatch):
-    """Topics y grupo de usar y tirar: un test NUNCA escribe en los topics de desarrollo (ver el módulo 85)."""
-    from confluent_kafka.admin import AdminClient, NewTopic
-
-    admin = AdminClient(KAFKA)
-    sufijo = uuid.uuid4().hex[:8]
-    movs, membs, ses = f"test.movimientos.{sufijo}", f"test.membresias.{sufijo}", f"test.sesiones.{sufijo}"
-    dlq = f"test.aparcados.{sufijo}"  # el consumidor no lo crea: solo comprueba que existe (como crear_topics)
-    nuevos = [NewTopic(movs, 3, 1), NewTopic(membs, 1, 1), NewTopic(ses, 1, 1), NewTopic(dlq, 1, 1)]
-    for f in admin.create_topics(nuevos).values():
-        f.result()
-    a = ajustes()
-    monkeypatch.setattr(a, "topic_movimientos", movs)
-    monkeypatch.setattr(a, "topic_membresias", membs)
-    monkeypatch.setattr(a, "topic_sesiones", ses)  # módulo 92: tampoco se lee el de desarrollo
-    monkeypatch.setattr(a, "kafka_grupo", f"test-{sufijo}")
-    monkeypatch.setattr(a, "topic_dlq", dlq)
-    yield movs
-    for f in admin.delete_topics([movs, membs, ses, dlq]).values():
-        f.result()
+pytestmark = pytest.mark.kafka
 
 
 def publicar(topic, eventos):
```

Los tests nuevos, en `estadisticas/tests/infrastructure/kafka/test_conexion_kafka.py`: la conexión (las claves exactas, sin credenciales o sin CA no hay conexión, la contraseña fuera del `repr`, ni el consumidor ni la API con métricas arrancan sin ellas) y, contra el *broker*, con el código del propio servicio: el *adapter* de la DLQ apuntando a `gastos.movimientos` (el *broker* lo niega y `confirmar()` lanza, así que el *use case* no da el lote por bueno), el consumidor con otro grupo y la contraseña de otro:

```python
# estadisticas/tests/infrastructure/kafka/test_conexion_kafka.py
"""Módulo 121: cómo se conecta estadísticas a Kafka. Sin credenciales no arranca; con las suyas, solo hace lo suyo."""

import uuid

import pytest
from pydantic import SecretStr

from estadisticas.ajustes import Ajustes, ajustes
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.infrastructure.consumer import consumidor_kafka
from estadisticas.infrastructure.kafka.conexion import KafkaSinConfigurar, config_kafka
from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka
from estadisticas.infrastructure.metrics import retraso_consumidor
from tests.infrastructure import broker_kafka


def _ajustes(**cambios) -> Ajustes:
    """Sin leer .env ni el de desarrollo: solo lo que dice el test."""
    datos = {
        "kafka_usuario": "estadisticas",
        "kafka_contrasena": "secreta",
        "kafka_ca": broker_kafka.RAIZ / "README.md",
    }
    return Ajustes(_env_file=None, **(datos | cambios))


def test_sasl_ssl_con_scram_su_usuario_y_solo_nuestra_ca():
    a = _ajustes(kafka_bootstrap_servers="kafka:9092")
    assert config_kafka(a) == {
        "bootstrap.servers": "kafka:9092",
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-512",
        "sasl.username": "estadisticas",
        "sasl.password": "secreta",
        "ssl.ca.location": str(broker_kafka.RAIZ / "README.md"),
        "ssl.endpoint.identification.algorithm": "https",
        "client.id": "estadisticas",
    }


@pytest.mark.parametrize("cambios", [{"kafka_usuario": ""}, {"kafka_contrasena": ""}])
def test_sin_credenciales_no_hay_conexion(cambios):
    with pytest.raises(KafkaSinConfigurar, match="Faltan KAFKA_USUARIO y KAFKA_CONTRASENA"):
        config_kafka(_ajustes(**cambios))


@pytest.mark.parametrize("ca", [None, "/no/existe/ca.crt"])
def test_sin_la_ca_no_hay_conexion(ca):
    with pytest.raises(KafkaSinConfigurar, match="KAFKA_CA"):
        config_kafka(_ajustes(kafka_ca=ca))


def test_la_contrasena_no_sale_en_la_representacion_de_los_ajustes():
    assert "secreta" not in repr(_ajustes())


def test_sin_credenciales_el_consumidor_no_arranca(monkeypatch):
    monkeypatch.setattr(ajustes(), "kafka_contrasena", SecretStr(""))
    with pytest.raises(KafkaSinConfigurar):
        consumidor_kafka.crear_consumidor()


def test_sin_credenciales_la_api_con_metricas_no_arranca(monkeypatch):
    """La métrica del retraso monta su conexión al registrarse: sin credenciales, la API no llega a servir."""
    monkeypatch.setattr(ajustes(), "kafka_usuario", "")
    with pytest.raises(KafkaSinConfigurar):
        retraso_consumidor.registrar_metrica()


# ── Contra el broker: lo que el usuario de estadísticas NO puede hacer (fixture topics, en ../conftest.py) ──


def _mensaje(topic: str) -> MensajeInputDTO:
    from datetime import UTC, datetime

    return MensajeInputDTO(
        topic=topic, particion=0, offset=0, clave="1", valor=b"{}", marca=datetime.now(UTC), cabeceras={}
    )


def test_el_adaptador_de_la_dlq_no_puede_escribir_en_gastos_movimientos(topics):
    """El mismo código que aparca, con la conexión del servicio, apuntando a un topic de eventos: el broker lo niega
    y confirmar() lanza (el use case no da el lote por bueno)."""
    a = ajustes()
    intruso = AparcadosKafka({**config_kafka(a), "log_level": 0, "delivery.timeout.ms": 10_000}, a.topic_movimientos)
    intruso.aparcar(_mensaje(a.topic_movimientos), ValueError("prueba"))
    with pytest.raises(RuntimeError, match="TOPIC_AUTHORIZATION_FAILED"):
        intruso.confirmar()


def test_el_adaptador_de_la_dlq_si_escribe_en_la_suya(topics):
    a = ajustes()
    aparcados = AparcadosKafka(config_kafka(a), a.topic_dlq)
    aparcados.aparcar(_mensaje(a.topic_movimientos), ValueError("prueba"))
    aparcados.confirmar()


def test_el_consumidor_con_otro_grupo_no_lee(topics, monkeypatch):
    from confluent_kafka import KafkaError, Producer

    p = Producer(broker_kafka.config_admin())
    p.produce(topics, key=b"1", value=b"{}")
    assert p.flush(10) == 0
    monkeypatch.setattr(ajustes(), "kafka_grupo", f"otro-grupo-{uuid.uuid4().hex[:6]}")
    c = consumidor_kafka.crear_consumidor()
    c.subscribe([topics])
    errores = []
    for _ in range(20):
        m = c.poll(0.5)
        if m is not None and m.error():
            errores.append(m.error().code())
            break
    c.close()
    assert errores == [KafkaError.GROUP_AUTHORIZATION_FAILED]


def test_con_la_contrasena_de_otro_no_entra(topics, monkeypatch):
    from confluent_kafka import KafkaException

    monkeypatch.setattr(ajustes(), "kafka_contrasena", SecretStr("la-de-otro-servicio-la-de-otro"))
    with pytest.raises(KafkaException):
        retraso_consumidor.retraso(timeout=3, conexion={**config_kafka(ajustes()), "log_level": 0})
```

Y dos ajustes en tests que no usan Kafka: los *adapters* reciben la conexión en lugar de los servidores.

```diff
diff --git a/estadisticas/tests/infrastructure/messaging/test_aparcados_kafka.py b/estadisticas/tests/infrastructure/messaging/test_aparcados_kafka.py
index d0798e8..f5fea08 100644
--- a/estadisticas/tests/infrastructure/messaging/test_aparcados_kafka.py
+++ b/estadisticas/tests/infrastructure/messaging/test_aparcados_kafka.py
@@ -36,7 +36,7 @@ class ProductorQueFalla:
 
 
 def test_una_entrega_fallida_hace_que_confirmar_lance():
-    aparcados = AparcadosKafka("kafka:9092", "aparcados")
+    aparcados = AparcadosKafka({"bootstrap.servers": "kafka:9092"}, "aparcados")
     aparcados._productor = ProductorQueFalla(KafkaError(KafkaError.MSG_SIZE_TOO_LARGE))
     aparcados.aparcar(MENSAJE, ValueError("JSON roto"))
     with pytest.raises(RuntimeError):  # el use case deshace el lote y lo repite: mejor eso que perderlo
@@ -44,7 +44,7 @@ def test_una_entrega_fallida_hace_que_confirmar_lance():
 
 
 def test_si_se_entrega_confirmar_no_lanza():
-    aparcados = AparcadosKafka("kafka:9092", "aparcados")
+    aparcados = AparcadosKafka({"bootstrap.servers": "kafka:9092"}, "aparcados")
     aparcados._productor = ProductorQueFalla()
     aparcados.aparcar(MENSAJE, ValueError("JSON roto"))
     aparcados.confirmar()
```

```diff
diff --git a/estadisticas/tests/infrastructure/database/test_procesar_lote_sql.py b/estadisticas/tests/infrastructure/database/test_procesar_lote_sql.py
index 014716d..9069dfe 100644
--- a/estadisticas/tests/infrastructure/database/test_procesar_lote_sql.py
+++ b/estadisticas/tests/infrastructure/database/test_procesar_lote_sql.py
@@ -22,6 +22,7 @@ pytestmark = pytest.mark.anyio
 async def test_lo_que_postgresql_rechaza_se_aparca_y_el_resto_del_lote_se_aplica(monkeypatch, motor_asincrono):
     aparcados = AparcadosFake()
     monkeypatch.setattr(container, "AparcadosKafka", lambda *_: aparcados)
+    monkeypatch.setattr(container, "config_kafka", lambda _a: {})  # sin Kafka: ni su conexión
     mensajes = [
         mundo.movimiento(1, offset=0),
         mundo.movimiento(2, importe="99999999999.00", offset=1),  # Numeric(12, 2): PostgreSQL dice que no cabe
```

## 8. El *runbook*

````diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -71,10 +71,10 @@ Luego, en `infra/entornos/<entorno>.env`, `DB_HOST` y `DATABASE_URL` al endpoint
 
 ```bash
 APP="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor"
-K="docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092"  # (un alias no vale dentro de una variable)
+K="docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties"  # (un alias no vale dentro de una variable; módulo 121: por BROKER, con el certificado del broker)
 for topic in gastos.movimientos gastos.membresias; do $K --delete --if-exists --topic "$topic"; done
 until ! $K --list | grep -qx 'gastos.movimientos\|gastos.membresias'; do sleep 1; done   # el borrado es asíncrono
-dc run --rm topics
+dc run --rm kafka-admin
 dc run --rm estadisticas-api python -m estadisticas.reconstruir --si
 dc up -d --no-deps $APP
 dc exec -T web python manage.py publicar_estado      # un evento por cada movimiento y membresía que hay ahora
@@ -146,6 +146,18 @@ Antes de que caduque la CA (5 años; la misma alerta, con `tipo=ca`), o si se fi
 
 Lo prueba `maquetador/tests/infrastructure/grpc/test_ejercicio_120_rotacion.py`, paso a paso. Si la clave de la CA se filtró, no hay rotación tranquila: los tres pasos seguidos, y el paso 3 cuanto antes (mientras la vieja esté en el ca.crt, quien tenga su clave puede emitir certificados que los servicios aceptan).
 
+## Kafka: usuarios, ACLs y certificado (módulo 121)
+
+Kafka habla **solo SASL_SSL**: TLS 1.3 con el certificado `kafka` de la CA interna (en `tls/kafka/`, lo emite `subir-certificados.sh` con los demás) y SCRAM-SHA-512 con un usuario por servicio. Las ACLs y los usuarios son los de `infra/kafka/aprovisionar.py` (el catálogo): `gastos-relay` solo escribe los eventos, `estadisticas` los lee con su grupo y usa su DLQ, y `admin` (super user, como el propio broker) solo lo usa el contenedor `kafka-admin` de cada despliegue (`aprovisionar.py aplicar` + `crear_topics`). No hay `kafka-ui` en producción.
+
+- **Contraseñas** (SOPS): `KAFKA__ADMIN_CONTRASENA`, `RELAY__KAFKA_CONTRASENA` y `ESTADISTICAS__KAFKA_CONTRASENA` (`plantilla.env`). `desplegar-desde-ssm.sh` las reparte: cada una a su `.env.<servicio>` y todas a `.env.kafka-admin`.
+- **El primer despliegue** con el 121 empieza con el volumen de Kafka **vacío** (`docker compose down kafka && docker volume rm <proyecto>_kafkadata`): el broker formatea con el usuario `admin` (`infra/kafka/arrancar.sh`) y `kafka-admin` crea el resto. El relay vuelve a publicar todo lo pendiente del *outbox*; para lo ya publicado, lo de «Restaurar» de arriba (`publicar_estado` y `reconstruir`).
+- **Operar a mano**, desde dentro del broker y con su certificado (sin contraseñas): `dc exec kafka /opt/kafka/bin/kafka-acls.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties --list` (igual con `kafka-topics.sh`, `kafka-consumer-groups.sh`, `kafka-configs.sh --describe --entity-type users`).
+- **¿Una ACL de más?** `dc run --rm kafka-admin python /opt/gastos/aprovisionar.py comprobar` la muestra (exit 1); el siguiente despliegue la quita. `--podar` borra también usuarios y ACLs que no son del catálogo.
+- **Un servicio no conecta**: en su log, `Kafka rechaza las credenciales` (contraseña o usuario: ¿se desplegó `kafka-admin` después de cambiarla?), `TOPIC_AUTHORIZATION_FAILED`/`GROUP_AUTHORIZATION_FAILED` (falta una ACL en el catálogo) o `certificate verify failed` (la CA o el nombre: `kafka`).
+- **El certificado del broker** caduca como los demás: lo mide Beat en el handshake (`gastos_tls_dias_restantes{certificado="kafka"}`, la misma alerta). Rotar = `subir-certificados.sh` y desplegar: cambia la huella de `.env.kafka` y el broker se recrea (unos segundos sin Kafka; el relay reintenta y el *outbox* no pierde nada).
+- **La contraseña del admin**: el broker solo la usa al formatear. Para cambiarla, desde dentro del broker: `dc exec kafka /opt/kafka/bin/kafka-configs.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties --alter --entity-type users --entity-name admin --add-config 'SCRAM-SHA-512=[iterations=8192,password=…]'` (la contraseña queda en el historial del shell de la máquina: bórralo), y después SOPS, `subir-secretos.sh` y desplegar.
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
````

Lo que hay que hacer a mano, y que el *runbook* deja escrito:

- **El primer despliegue empieza con el volumen de Kafka vacío.** El *broker* solo crea el usuario `admin` al **formatear**, así que un volumen que ya existía (el del 85, sin usuarios) hay que borrarlo. Lo pendiente del *outbox* se vuelve a publicar solo; para lo ya publicado, `publicar_estado` y `reconstruir`, lo de «Restaurar».
- **Operar a mano, desde dentro del *broker* y con su certificado**: `operador.properties`, sin contraseñas.
- **Un servicio que no conecta**: el *log* dice cuál de las tres capas falla (la credencial, una ACL o el certificado).

## 9. Arrancarlo todo

En `dev`, desde la raíz. Los dos primeros los hace el `postCreateCommand`; repetirlos no cambia las contraseñas:

```bash
uv run infra/ca/crear.py desarrollo && uv run infra/kafka/aprovisionar.py desarrollo   # CA, certificados y contraseñas
```

**Tu volumen de Kafka es el del 85 y no tiene usuarios: bórralo una vez**, en la terminal del Mac (el Dev Container no lleva Docker). El *broker* solo crea el usuario `admin` al formatear, y ese volumen ya está formateado. Si no lo borras, el *broker* arranca, pero `aprovisionar.py aplicar` responde `❌ No se puede hablar con Kafka como admin` (y sale con código 2):

```bash
docker compose -f compose.yaml -f compose.eventos.yaml down kafka kafka-ui
docker volume rm $(docker volume ls -q | grep kafkadata)
```

Después, también en la terminal del Mac, el *broker* de desarrollo y `kafka-ui` (en http://localhost:8090):

```bash
docker compose -f compose.yaml -f compose.eventos.yaml up -d
```

Y dentro del contenedor, desde la raíz: la CA de Kafka en el `.env` de estadísticas (una vez: el tuyo viene del 85, y `KAFKA_CA` es nueva en su `.env.example`; sin ella, el consumidor no arranca con `KafkaSinConfigurar: KAFKA_CA=None…`), los usuarios y las ACLs, los *topics* como administrador y el estado de lo que ya existía:

```bash
echo 'KAFKA_CA=../infra/local/ca/estadisticas/ca.crt' >> estadisticas/.env
uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka
(cd backend && uv run python manage.py crear_topics && uv run python manage.py publicar_estado)
```

`publicar_estado` vuelve a poner en los *topics* nuevos (vacíos tras borrar el volumen) el estado de lo que ya existía, como en el 85: escribe en el *outbox* y el *relay* lo publica. El *relay* y el consumidor no terminan, así que cada uno va en su terminal de VS Code, con su usuario:

```bash
cd backend && uv run python manage.py publicar_eventos              # terminal 1: el relay
```

```bash
cd estadisticas && uv run python -m estadisticas.consumidor         # terminal 2: el consumidor
```

Para los tests de Kafka, el mismo *broker* arrancado: sin él, se saltan (y con `KAFKA_EXIGIR=1`, fallan).

## 10. Lo que se comprobó

| Suite | En el *commit* `121` | En `121 ejercicios` |
|---|---|---|
| Backend (`pytest -n 6`, PostgreSQL y Redis locales, el *broker* de `compose.eventos.yaml`, `KAFKA_EXIGIR=1`) | **2418 passed**, 3 skipped | Los 11 tests de los ejercicios (7, 3 y 1), en verde |
| Backend `ruff` / `lint-imports` / `makemigrations --check` / `spectacular --validate` | limpio / 30 contratos / sin cambios / sin diferencias en `schema.yml` | igual; `schema.yml`, con el *scope* `kafka:producir` (+2 líneas) |
| Backend `check --deploy` (variables del CI) | sin avisos; sin credenciales, `productor()` y `publicar_eventos`: `ImproperlyConfigured` | igual |
| Pact: consumidor + `git diff contratos/` | sin diferencias | igual |
| Estadísticas `pytest` (con el proveedor de Pact) / `ruff` / `lint-imports` | **163 passed**, 0 skipped / limpio / 4 contratos | 163 passed |
| Maquetador `pytest` | 110 passed | 110 passed |
| `shellcheck infra/*.sh infra/aws/*.sh infra/kafka/*.sh` | limpio | limpio |

Los 3 *skipped* del *backend* son los de los *cassettes* sin grabar. Ninguno es de Kafka: con `KAFKA_EXIGIR=1`, un test de Kafka del cuerpo del módulo que se salta, falla.

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **La imagen `apache/kafka` formatea sin `--add-scram`** (comprobado en su *wrapper*): de ahí el *entrypoint* propio (§2.2). Y sin `iterations=`, el administrador queda con 4096.
- **Con un solo nodo, el *broker* tiene que ser *super user*** para registrarse en su *controller*, y los *controllers* no se autentican entre sí con SCRAM: de ahí mTLS en *loopback* (§0, §2.1).
- **`extra_hosts: kafka:127.0.0.1`** permite verificar el nombre en el *loopback* sin `localhost` en el certificado de producción (§2.4).
- **El *keystore* PEM de Kafka es la clave y el certificado en un solo archivo** (§2.2).
- **`IdempotentWrite` no hace falta** desde Kafka 3.0 (KIP-679): probado con un usuario sin permisos de clúster (§7.1).
- **librdkafka da el mismo `certificate verify failed`** para una CA ajena y para un nombre que no casa (§7.1).
- **Con una contraseña mala, la entrega solo dice `Message timed out`**: la causa llega por `error_cb` (el Pruébalo, §4.1). Y en confluent-kafka 2.16, `KafkaError == None` deja una excepción pendiente: se compara con `is None`.
- **Desde otro contenedor, 9093 y 9094 dan `Connection refused`**, y `kafka-configs --describe` solo enseña el mecanismo y las iteraciones (§5.5).

**Sin comprobar aquí:**

- **Nada contra AWS**: ni `subir-secretos.sh` (no hay `sops` ni cuenta de AWS en el equipo donde se construyó) ni Terraform (no cambia). `desplegar-desde-ssm.sh`, sí, con un `aws` falso (§5.3), también en los dos pasos de la rotación del ejercicio 2.
- **Las imágenes de producción**: no se pudo construir la de Django (no se podían descargar los paquetes del sistema). La mitad de Kafka de `kafka-admin` se probó en producción con una imagen de laboratorio, y `crear_topics` como administrador, en desarrollo. El *relay* y el consumidor de producción no se levantaron como contenedores (sí sus configuraciones, y como procesos).
- **El Dev Container real** (`aprovisionar.py desarrollo`, sí, a mano), **el CI en GitHub** y **la métrica en Grafana** (sin *collector*).

## 11. Qué cambiaría en una empresa

La tabla del §0 compara las opciones. En concreto, lo que cambiaría:

- **Un Kafka gestionado** (Amazon MSK, Confluent Cloud, Aiven) con tres *brokers* o más en varias zonas. En AWS, con **IAM**: cada servicio con su rol de tarea (ECS *task roles*, EKS *Pod Identity*) y políticas como `kafka-cluster:WriteData` sobre un ARN de *topic*, sin contraseñas que guardar ni rotar.
- **Las contraseñas en Secrets Manager o Vault, con rotación automática**: MSK lee las credenciales SCRAM de Secrets Manager, y Vault puede emitir credenciales dinámicas de vida corta.
- **Usuarios, ACLs y *topics* declarativos en la plataforma**: Terraform (el *provider* de Confluent o uno de la comunidad para Kafka) o, en Kubernetes, los recursos `KafkaUser` y `KafkaTopic` de Strimzi, que un operador aplica. Es lo mismo que hace `aprovisionar.py`, como parte de la infraestructura.
- **Una sola identidad para HTTP y Kafka con OAUTHBEARER** (el ejercicio 1) contra el *identity provider* de la empresa, con *tokens* de minutos.
- **Un Schema Registry con sus propias ACLs**: quién puede registrar o cambiar el esquema de cada *topic*, además de quién puede escribir en él.
- **Cuotas por cliente** (el ejercicio 3) y alertas de *throttling*, para que un consumidor que relee todo no se coma el clúster.

---

## ✅ Resultado del módulo

Kafka tiene **identidad**. El *broker* (KRaft, `apache/kafka:4.3.2`) habla **solo SASL_SSL** con sus clientes: TLS 1.3 con un certificado `kafka` de la CA interna del 120 (el cliente comprueba la CA y el nombre) y, dentro, **SCRAM-SHA-512**, un *challenge-response* en el que el cliente demuestra que sabe su contraseña sin enviarla, y el *broker* solo guarda un *salted hash*. Consigo mismo (`BROKER` y `CONTROLLER`) usa **mTLS y solo 127.0.0.1**, porque los *controllers* no se autentican entre sí con SCRAM y así no hace falta otro secreto. Un `StandardAuthorizer` con `allow.everyone.if.no.acl.found=false` aplica **ACLs de mínimo privilegio** con **un usuario por servicio**: `gastos-relay` solo escribe los tres *topics* de eventos (sin `IdempotentWrite`, KIP-679), `estadisticas` los lee con su grupo, usa su DLQ y puede borrar su grupo para reconstruir, `kafka-ui` solo mira (y solo en desarrollo), y crear *topics* o ACLs es cosa de `admin`, el único *super user* además del propio *broker*. Los usuarios y las ACLs se aprovisionan **como código** con `infra/kafka/aprovisionar.py`, de forma declarativa e idempotente, con el mismo catálogo que usan los tests. Cada contraseña llega **solo a su contenedor**: el *relay* es el único proceso de Django con credenciales (`.env.relay`), y `kafka-admin`, el único que se conecta como administrador (el *broker* recibe esa contraseña solo para formatear). Sin credenciales o sin CA, ningún cliente arranca (`ImproperlyConfigured`, `KafkaSinConfigurar`). La seguridad es **la misma** en desarrollo, en el CI y en producción (`infra/kafka/broker.env`), Beat vigila la caducidad del certificado que sirve el *broker* y `PLAINTEXT` no aparece en ningún sitio. **2418 tests** del *backend* y **160** de estadísticas en verde, con ataques contra un *broker* de verdad que el CI no deja saltarse (`KAFKA_EXIGIR=1`).

## ❌ Errores típicos

- **Fiarse de la red privada**: cualquier contenedor de esa red, comprometido, lee y escribe todos los eventos. La red dice quién llega, no quién es.
- **SASL sin TLS (`SASL_PLAINTEXT`) "porque SCRAM no envía la contraseña"**: los mensajes van en claro, el intercambio se puede atacar sin conexión y, sin *channel binding*, alguien en medio se queda con la conexión.
- **`SASL/PLAIN` en vez de SCRAM**: la contraseña viaja entera y, por defecto, el *broker* la guarda en claro en su configuración.
- **Confiar en las CA del sistema, o desactivar la verificación del nombre** (`ssl.endpoint.identification.algorithm=` vacío) "porque es interno": un certificado de otra CA, o uno de nuestra CA para otro servicio, haría de *broker*.
- **Autenticación sin autorización**: con usuarios pero sin *authorizer* (o con `allow.everyone.if.no.acl.found=true`), cualquiera autenticado hace lo que quiera en lo que no tenga ACL.
- **Un usuario para todos los servicios**: un servicio comprometido puede todo lo que pueden los demás, y no se sabe quién hizo qué.
- **Dar credenciales de Kafka a la web "por si acaso"**: podría publicar eventos saltándose el *outbox*. Solo el proceso que publica.
- **ACLs con patrón `PREFIXED` "para no tocarlas más"**: cualquier *topic* nuevo con ese prefijo queda abierto sin que nadie lo decida.
- **`ALL` o permisos de clúster para el productor**: `IdempotentWrite` no hace falta desde Kafka 3.0; basta `WRITE` en sus *topics*.
- **Olvidar el permiso sobre el *consumer group***: consumir pide `READ` en el *topic* **y** en el grupo. Y borrar el grupo (reconstruir), `DELETE`.
- **Que el consumidor cree su DLQ**: pediría `CREATE`. Los *topics* los crea el administrador, y el consumidor solo comprueba que existen.
- **Que los servicios sean *super users*** "para no pelearse con las ACLs": las ACLs dejan de existir para ellos.
- **SCRAM en el *listener* del *controller* en KRaft**: los *controllers* no se autentican así entre sí. mTLS, con el certificado que el *broker* ya tiene.
- **Los *listeners* internos en `0.0.0.0`**: un puerto de *super user* (el del propio *broker*) abierto a toda la red.
- **Esperar que la imagen cree el primer usuario**: formatea sin `--add-scram`, y sin un usuario no se puede crear ninguno.
- **La contraseña del administrador como `KAFKA_…` en la imagen oficial**: acaba escrita en `server.properties`.
- **Crear usuarios y ACLs a mano con `kafka-acls.sh`**: lo que se pone a mano se queda para siempre, y la contraseña pasa por la línea de órdenes.
- **Esperar que la entrega diga por qué**: con una credencial rechazada solo dice "*timed out*". La causa, en `error_cb`.
- **Tests de Kafka que se saltan en silencio en el CI**: sin *broker*, el CI sale verde sin haber probado nada. `KAFKA_EXIGIR=1`.
- **Cambiar la contraseña de un servicio y desplegar después**: un reinicio entre los dos pasos no entra (el ejercicio 2).
- **Borrar el usuario viejo de una rotación mientras algo lo usa**: las ACLs se comprueban en cada petición, y su conexión abierta deja de escribir.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada pregunta que queda abierta en cuanto Kafka tiene identidad: **¿y si ya tengo un *authorization server*, por qué otra contraseña?**, **¿cómo cambio una contraseña sin cortar nada?** y **¿qué impide que un cliente se coma el *broker*?**

1. **SASL/OAUTHBEARER con el *authorization server* (AS) del 119.** Haz que el *relay* pueda identificarse ante Kafka con un JWT de *client credentials* en lugar de una contraseña: el de `gastos-backend` (con su `private_key_jwt` y la caché del 119), para la audiencia `https://kafka.gastos.internal` y un *scope* nuevo, `kafka:producir`. El *broker* tiene que validarlo **él solo** (KIP-768) con el JWKS de Django, en un *listener* propio, y su `sub` tiene que ser el *principal* de las ACLs. Prueba que un *token* de otra audiencia, con otra firma o caducado no entra, y que uno bueno sin ACL no escribe. ¿Qué comprueba el *broker*, y qué no? ¿Qué ganas y qué pierdes frente a SCRAM?
2. **Rotar una contraseña SCRAM sin cortes.** ¿Qué corta y qué no corta cambiar la contraseña de un usuario? Diseña una rotación con **dos usuarios por servicio** que se turnan (`gastos-relay` ↔ `gastos-relay-b`), pruébala contra el *broker* y escribe los pasos en el *runbook*. ¿En qué orden van los pasos, y por qué no se borra el usuario viejo en el mismo despliegue?
3. **Cuotas.** Una reconstrucción de estadísticas relee los *topics* compactados desde el principio, a toda la velocidad que dé el *broker*. Pon cuotas por usuario (bytes por segundo leídos y escritos, y el porcentaje de los hilos del *broker*) y mide su efecto con un consumidor de verdad. ¿Qué hace Kafka con quien se pasa?

<details>
<summary>Solución</summary>

### 1. SASL/OAUTHBEARER con el AS del 119

**El cliente.** Un ajuste elige el mecanismo del *relay* (SCRAM por defecto) y otro la audiencia:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -369,6 +369,8 @@ OAUTH2_PROVIDER = {
         "estadisticas:purgar": _("Borrar las estadísticas de un hogar (solo servicios internos)"),
         "introspection": _("Preguntar si un token sigue vivo (RFC 7662; solo resource servers internos)"),
         "tickets:leer": _("Reclamar y entregar la lectura de un ticket (solo la Lambda de los tickets)"),
+        # Ejercicio 1 del 121: el relay se identifica ante Kafka con un token de client credentials (OAUTHBEARER)
+        "kafka:producir": _("Publicar los eventos en Kafka (solo el relay)"),
     },
     "SCOPES_BACKEND_CLASS": "oauth.infrastructure.server.scopes_por_cliente.ScopesPorCliente",
     "OAUTH2_VALIDATOR_CLASS": "oauth.infrastructure.server.validador_gastos.ValidadorGastos",
@@ -704,6 +706,11 @@ def leer_kafka_de_desarrollo(*archivos: str) -> None:
 KAFKA_USUARIO, KAFKA_CONTRASENA, KAFKA_ADMIN_USUARIO, KAFKA_ADMIN_CONTRASENA = credenciales_kafka()
 # La CA con la que se comprueba el certificado del broker: la interna del 120 (el ca.crt de gastos-backend)
 KAFKA_CA = env("KAFKA_CA", default=str(Path(GASTOS_BACKEND_TLS_DIR) / "ca.crt"))
+# Ejercicio 1 del 121: el relay con SASL/OAUTHBEARER en vez de SCRAM. Su identidad es la de gastos-backend (el cliente
+# del 119, con private_key_jwt): un JWT de client credentials con `aud` = KAFKA_OAUTH_AUDIENCIA, que el broker comprueba
+# con el JWKS del authorization server. Sin contraseña de Kafka: la rotación es la de las claves del 119
+KAFKA_SASL_MECANISMO = env("KAFKA_SASL_MECANISMO", default="SCRAM-SHA-512")
+KAFKA_OAUTH_AUDIENCIA = env("KAFKA_OAUTH_AUDIENCIA", default="https://kafka.gastos.internal")
 # ¿Fallar si un evento se guarda fuera de transaction.atomic()? En dev y tests sí (dev.py, test.py);
 # en producción se registra el error y se sigue: perder el evento es malo, tirar la petición, peor.
 EVENTOS_EXIGIR_TRANSACCION = False
```

`config_oauth` pide el *token* a un *callback* (`oauth_cb`) en vez de dar usuario y contraseña. librdkafka lo llama al conectar y antes de que el *token* caduque. `token_para_kafka` saca el *token* de la caché del cliente del 119 y lee su `exp` **sin comprobar la firma**, solo para saber cuándo pedir otro: quien lo valida es el *broker*. Un mecanismo desconocido no arranca:

```diff
diff --git a/backend/eventos/infrastructure/messaging/kafka.py b/backend/eventos/infrastructure/messaging/kafka.py
index 01e7ab5..b0794ca 100644
--- a/backend/eventos/infrastructure/messaging/kafka.py
+++ b/backend/eventos/infrastructure/messaging/kafka.py
@@ -6,6 +6,7 @@
 # nombre) y el cliente, con SU usuario SCRAM: el relay escribe los eventos; crear_topics es el administrador. Nadie se
 # conecta sin credenciales ni en claro, tampoco en desarrollo.
 import logging
+from functools import partial
 from pathlib import Path
 
 from confluent_kafka import KafkaError
@@ -80,13 +81,50 @@ def _error(error: KafkaError) -> None:
         logger.warning("Kafka: %s", error.str())
 
 
+def config_oauth(audiencia: str) -> dict:
+    """Ejercicio 1: SASL/OAUTHBEARER sobre el mismo TLS. librdkafka pide el token a `oauth_cb` al conectar y antes de
+    que caduque; el broker lo valida (firma con el JWKS, `iss`, `aud`, `exp`) y su `sub` es el principal de las ACLs."""
+    ca = Path(settings.KAFKA_CA)
+    if not ca.is_file():
+        raise ImproperlyConfigured(f"KAFKA_CA={ca}: no existe (el certificado de la CA interna, módulo 120)")
+    return {
+        "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
+        "security.protocol": "SASL_SSL",
+        "sasl.mechanism": "OAUTHBEARER",
+        "oauth_cb": partial(token_para_kafka, audiencia),
+        "ssl.ca.location": str(ca),
+        "ssl.endpoint.identification.algorithm": "https",
+        "error_cb": _error,
+    }
+
+
+def token_para_kafka(audiencia: str, _config: str | None = None) -> tuple[str, float]:
+    """(token, cuándo caduca): el de gastos-backend para Kafka, de la caché del cliente del 119 (con private_key_jwt).
+    El `exp` se lee sin comprobar la firma solo para saber cuándo pedir otro: quien lo valida es el broker."""
+    import jwt
+
+    from core.infrastructure.identidad.fabrica import tokens_de_servicio
+
+    token = tokens_de_servicio().token(audiencia, frozenset({"kafka:producir"}))
+    return token, float(jwt.decode(token, options={"verify_signature": False})["exp"])
+
+
+def _conexion_del_relay() -> dict:
+    if settings.KAFKA_SASL_MECANISMO == "OAUTHBEARER":
+        return config_oauth(settings.KAFKA_OAUTH_AUDIENCIA)
+    if settings.KAFKA_SASL_MECANISMO != "SCRAM-SHA-512":
+        raise ImproperlyConfigured(f"KAFKA_SASL_MECANISMO={settings.KAFKA_SASL_MECANISMO}: SCRAM-SHA-512 u OAUTHBEARER")
+    return config_base(settings.KAFKA_USUARIO, settings.KAFKA_CONTRASENA)
+
+
 def productor():
-    """El del relay del outbox, con SU usuario (KAFKA_USUARIO): solo puede escribir en los topics de eventos."""
+    """El del relay del outbox, con SU usuario (KAFKA_USUARIO): solo puede escribir en los topics de eventos. Con
+    KAFKA_SASL_MECANISMO=OAUTHBEARER (ejercicio 1), con el token de gastos-backend."""
     from confluent_kafka import Producer
 
     return Producer(
         {
-            **config_base(settings.KAFKA_USUARIO, settings.KAFKA_CONTRASENA),
+            **_conexion_del_relay(),
             "client.id": "gastos-relay",
             # Idempotente: si un envío se reintenta (se cortó la red tras llegar al broker), el broker
             # descarta la copia. Sin duplicados por reintentos y con el orden de la partición intacto.
```

El *scope* nuevo, de servicio:

```diff
diff --git a/backend/oauth/domain/enums/scope.py b/backend/oauth/domain/enums/scope.py
index d33848c..fc13895 100644
--- a/backend/oauth/domain/enums/scope.py
+++ b/backend/oauth/domain/enums/scope.py
@@ -22,3 +22,5 @@ class Scope(StrEnum):
     ESTADISTICAS_PURGAR = "estadisticas:purgar"  # 1: borrar la proyección de un hogar (alto riesgo: introspección)
     INTROSPECTION = "introspection"  # 1: un resource server que pregunta si un token sigue vivo (RFC 7662)
     TICKETS_LEER = "tickets:leer"  # 3: la Lambda de los tickets, con client credentials en vez de HMAC
+    # Ejercicio 1 del 121: el relay ante Kafka con SASL/OAUTHBEARER (audiencia https://kafka.gastos.internal)
+    KAFKA_PRODUCIR = "kafka:producir"
```

```diff
diff --git a/backend/oauth/domain/services/scopes.py b/backend/oauth/domain/services/scopes.py
index 9c3cb8f..f93cbbe 100644
--- a/backend/oauth/domain/services/scopes.py
+++ b/backend/oauth/domain/services/scopes.py
@@ -15,6 +15,7 @@ DE_SERVICIO = frozenset(
         Scope.ESTADISTICAS_PURGAR,  # ejercicio 1 del 119
         Scope.INTROSPECTION,  # ejercicio 1 del 119
         Scope.TICKETS_LEER,  # ejercicio 3 del 119
+        Scope.KAFKA_PRODUCIR,  # ejercicio 1 del 121
     }
 )
 
```

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index 4865e3b..06d453b 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -7710,6 +7710,7 @@ components:
               servers internos)
             tickets:leer: Reclamar y entregar la lectura de un ticket (solo la Lambda
               de los tickets)
+            kafka:producir: Publicar los eventos en Kafka (solo el relay)
         clientCredentials:
           tokenUrl: /api/oauth/token/
           scopes:
@@ -7730,3 +7731,4 @@ components:
               servers internos)
             tickets:leer: Reclamar y entregar la lectura de un ticket (solo la Lambda
               de los tickets)
+            kafka:producir: Publicar los eventos en Kafka (solo el relay)
```

**El *broker*.** Un *listener* `OAUTH` con `OAuthBearerValidatorCallbackHandler`, la audiencia esperada, el `sub` como *principal* y el JWKS refrescado cada hora:

```bash
# infra/kafka/oauth.env — ejercicio 1 del módulo 121: un listener OAUTH (SASL_SSL con OAUTHBEARER) junto a INTERNA.
# Se suma a broker.env (compose.kafka-oauth.yaml). Lo que cambia por entorno (el emisor, el JWKS y las URL permitidas)
# va en el compose.
#
# El cliente manda un JWT de client credentials del authorization server del 119 (el de gastos-backend, con
# private_key_jwt). El broker lo valida él solo (KIP-768): la firma con el JWKS del servidor (que descarga y refresca),
# el emisor, la audiencia y la caducidad. El principal es el `sub` (el client_id): User:gastos-backend, con las ACLs
# del rol relay (aprovisionar.py --oauth).
KAFKA_LISTENER_NAME_OAUTH_SASL_ENABLED_MECHANISMS=OAUTHBEARER
KAFKA_LISTENER_NAME_OAUTH_OAUTHBEARER_SASL_JAAS_CONFIG=org.apache.kafka.common.security.oauthbearer.OAuthBearerLoginModule required;
KAFKA_LISTENER_NAME_OAUTH_OAUTHBEARER_SASL_SERVER_CALLBACK_HANDLER_CLASS=org.apache.kafka.common.security.oauthbearer.OAuthBearerValidatorCallbackHandler
# El `aud` del token: el `resource` que pide el cliente (KAFKA_OAUTH_AUDIENCIA en Django)
KAFKA_SASL_OAUTHBEARER_EXPECTED_AUDIENCE=https://kafka.gastos.internal
KAFKA_SASL_OAUTHBEARER_SUB_CLAIM_NAME=sub
# Las claves rotan (119, ejercicio 2): el broker vuelve a pedir el JWKS cada hora, y antes si llega un `kid` nuevo
KAFKA_SASL_OAUTHBEARER_JWKS_ENDPOINT_REFRESH_MS=3600000
```

Lo que cambia por entorno (el emisor, la URL del JWKS y la lista de URL permitidas), en el *compose* de desarrollo. 🔎 **Desde Kafka 4.0, el *broker* solo descarga de las URL de `org.apache.kafka.sasl.oauthbearer.allowed.urls`** (una propiedad de la JVM, contra SSRF desde la configuración). Sin ella, no descarga el JWKS y ningún *token* vale:

```yaml
# compose.kafka-oauth.yaml — ejercicio 1 del módulo 121: Kafka también con SASL/OAUTHBEARER (listener OAUTH,
# localhost:9095), con los tokens del authorization server de Django (módulo 119)
#   docker compose -f compose.yaml -f .devcontainer/compose.yaml -f compose.eventos.yaml -f compose.kafka-oauth.yaml up -d kafka
#   uv run infra/kafka/aprovisionar.py aplicar --desde infra/local/kafka --oauth        # las ACLs de User:gastos-backend
#   manage.py crear_cliente_oauth … --audiencia https://kafka.gastos.internal=kafka:producir (gastos-backend, el del 119)
#   KAFKA_SASL_MECANISMO=OAUTHBEARER KAFKA_BOOTSTRAP_SERVERS=localhost:9095 uv run python manage.py publicar_eventos
# El broker descarga el JWKS de Django por la red de Docker (dev:8000, el runserver del Dev Container). En producción
# sería http://web:8000/api/oauth/.well-known/jwks.json y el emisor, OAUTH_ISSUER.
services:
  kafka:
    env_file: [infra/kafka/broker.env, infra/kafka/oauth.env, infra/local/kafka/broker.env]
    ports: ["127.0.0.1:9092:9092", "127.0.0.1:9095:9095"]
    environment:
      KAFKA_LISTENERS: INTERNA://:19092,EXTERNA://:9092,OAUTH://:9095,BROKER://127.0.0.1:9094,CONTROLLER://127.0.0.1:9093
      KAFKA_ADVERTISED_LISTENERS: INTERNA://kafka:19092,EXTERNA://localhost:9092,OAUTH://localhost:9095,BROKER://kafka:9094
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNA:SASL_SSL,EXTERNA:SASL_SSL,OAUTH:SASL_SSL,BROKER:SSL,CONTROLLER:SSL
      KAFKA_SASL_OAUTHBEARER_EXPECTED_ISSUER: http://localhost:8000/api/oauth
      KAFKA_SASL_OAUTHBEARER_JWKS_ENDPOINT_URL: http://dev:8000/api/oauth/.well-known/jwks.json
      # Desde Kafka 4.0, el broker solo descarga de las URL de esta lista (contra SSRF desde la configuración)
      KAFKA_OPTS: -Dorg.apache.kafka.sasl.oauthbearer.allowed.urls=http://dev:8000/api/oauth/.well-known/jwks.json
```

**El Dev Container** reenvía también el 9095, para lanzar el *relay* con OAUTHBEARER desde `dev` (la receta de la cabecera de `compose.kafka-oauth.yaml`: el *listener* anuncia `localhost:9095`). Recrea el Dev Container (*Dev Containers: Rebuild Container*) para que tome el reenvío nuevo:

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -13,10 +13,12 @@ services:
       - "8100:8100" # estadisticas (FastAPI, módulo 85)
     environment:
       # puerto en localhost → servicio:puerto. Los de compose.observabilidad.yaml (collector, módulo 84) y
-      # compose.eventos.yaml (kafka, módulo 85) responden cuando los arrancas; mientras, la conexión se corta
+      # compose.eventos.yaml (kafka, módulo 85) responden cuando los arrancas; mientras, la conexión se corta. El 9095,
+      # el listener OAUTH de Kafka del ejercicio 1 del 121 (compose.kafka-oauth.yaml), solo si lo arrancas
       REENVIOS: >-
         5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
         1025:mailpit:1025 8025:mailpit:8025 8089:oidc:8080 4317:collector:4317 4318:collector:4318 9092:kafka:9092
+        9095:kafka:9095
     command: ["reenviar-puertos"] # los reenvíos y a esperar: runserver, ng serve… los lanzas tú en la terminal
     init: true
     volumes:
```

**Las ACLs**: `User:gastos-backend` (el `sub` del *token*, el `client_id` del 119) con el rol `relay`, en el catálogo `OAUTH` y solo con `aplicar --oauth` (en el *diff* de `aprovisionar.py` del ejercicio 2).

**Los tests** (`backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py`), con un *broker* propio y el JWKS del *authorization server* de verdad, servido en la misma red de Docker:

```python
# backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py
"""Ejercicio 1 del 121: el relay ante Kafka con SASL/OAUTHBEARER y la identidad del 119 (gastos-backend).

Un broker propio para estos tests (apache/kafka:4.3.2 en Docker, con broker.env + oauth.env: el listener OAUTH) y el
JWKS del authorization server de Django servido en la misma red de Docker (un contenedor que solo sirve ese archivo).
El token lo emite el authorization server de verdad (client credentials con private_key_jwt, por el cliente del 119)
y lo valida el broker: firma, emisor, audiencia, caducidad.
"""

import json
import os
import secrets
import shutil
import socket
import subprocess
import time
import uuid

import jwt
import pytest
from confluent_kafka import KafkaError, Producer
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from eventos.tests.infrastructure.kafka import broker

KAFKA = broker.RAIZ / "infra" / "kafka"
CERTIFICADO = broker.RAIZ / "infra" / "local" / "ca" / "kafka"
AUDIENCIA = "https://kafka.gastos.internal"
TOPIC = "oauth.pruebas"


def _docker(*args, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def broker_oauth(tmp_path_factory, django_db_setup, django_db_blocker):
    """(bootstrap, nombre del contenedor) de un broker con el listener OAUTH, que confía en el JWKS de este Django."""
    from django.conf import settings
    from django.test import Client

    if not shutil.which("docker") or not (CERTIFICADO / "tls.crt").is_file():
        motivo = "sin Docker o sin el certificado de desarrollo de Kafka (uv run infra/ca/crear.py desarrollo)"
        pytest.fail(motivo) if os.environ.get("KAFKA_EXIGIR") == "1" else pytest.skip(motivo)
    jwks = tmp_path_factory.mktemp("jwks")
    with django_db_blocker.unblock():
        (jwks / "jwks.json").write_bytes(Client().get("/api/oauth/.well-known/jwks.json").content)
    os.chmod(jwks, 0o755)
    os.chmod(jwks / "jwks.json", 0o644)
    sufijo = uuid.uuid4().hex[:6]
    red, servidor, nombre = f"oauth-{sufijo}", f"jwks-{sufijo}", f"kafka-oauth-{sufijo}"
    puerto = _puerto_libre()
    url = "http://jwks:8000/jwks.json"
    _docker("network", "create", red)
    try:
        _docker("run", "-d", "--name", servidor, "--network", red, "--network-alias", "jwks", "-v", f"{jwks}:/jwks:ro",
                "python:3.13-slim", "python", "-m", "http.server", "8000", "-d", "/jwks")  # fmt: skip
        entorno = {
            "ADMIN_CONTRASENA": secrets.token_urlsafe(24),
            "KAFKA_LISTENERS": "OAUTH://:9095,BROKER://127.0.0.1:9094,CONTROLLER://127.0.0.1:9093",
            "KAFKA_ADVERTISED_LISTENERS": f"OAUTH://localhost:{puerto},BROKER://kafka:9094",
            "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": "OAUTH:SASL_SSL,BROKER:SSL,CONTROLLER:SSL",
            "KAFKA_SASL_OAUTHBEARER_EXPECTED_ISSUER": settings.CLIENTE_DE_SERVICIO["emisor"],
            "KAFKA_SASL_OAUTHBEARER_JWKS_ENDPOINT_URL": url,
            "KAFKA_OPTS": f"-Dorg.apache.kafka.sasl.oauthbearer.allowed.urls={url}",
            "KAFKA_HEAP_OPTS": "-Xmx384m",
        }
        _docker(
            "run", "-d", "--name", nombre, "--network", red, "--add-host", "kafka:127.0.0.1",
            "-p", f"127.0.0.1:{puerto}:9095", "--env-file", str(KAFKA / "broker.env"), "--env-file", str(KAFKA / "oauth.env"),
            *[x for k, v in entorno.items() for x in ("-e", f"{k}={v}")],
            "-v", f"{KAFKA / 'arrancar.sh'}:/opt/gastos/arrancar.sh:ro", "-v", f"{CERTIFICADO}:/run/tls:ro",
            "--entrypoint", "/opt/gastos/arrancar.sh", "apache/kafka:4.3.2",
        )  # fmt: skip
        operador = ["--bootstrap-server", "kafka:9094", "--command-config", "/opt/kafka/config/tls/operador.properties"]
        fin = time.monotonic() + 90
        while _docker("exec", nombre, "/opt/kafka/bin/kafka-topics.sh", *operador, "--list", check=False).returncode:
            if time.monotonic() > fin:
                pytest.fail(_docker("logs", nombre, check=False).stdout[-3000:])
            time.sleep(1)
        _docker("exec", nombre, "/opt/kafka/bin/kafka-topics.sh", *operador, "--create", "--topic", TOPIC)
        # Las ACLs de gastos-backend (el `sub` del token), las del rol relay del catálogo, sobre este topic
        a = broker.script()
        for p in a.permisos("gastos-backend", a.Nombres(movimientos=TOPIC)):
            if p.nombre == TOPIC:
                for op in p.operaciones:
                    _docker("exec", nombre, "/opt/kafka/bin/kafka-acls.sh", *operador, "--add",
                            "--allow-principal", "User:gastos-backend", "--operation", op.title(), "--topic", TOPIC)  # fmt: skip
        yield f"localhost:{puerto}", nombre
    finally:
        for contenedor in (nombre, servidor):
            _docker("rm", "-f", contenedor, check=False)
        _docker("network", "rm", red, check=False)


@pytest.fixture
def gastos_backend_con_kafka(db, monkeypatch, settings, broker_oauth):
    """gastos-backend registrado como en producción, más la audiencia de Kafka, y el relay en OAUTHBEARER."""
    import httpx
    from django.conf import settings as ajustes
    from django.test import Client

    from core.infrastructure.identidad import fabrica
    from core.infrastructure.identidad.claves_de_servicio import jwk_publica
    from oauth.domain.enums.tipo_cliente import TipoCliente
    from oauth.tests.infrastructure.flujo import registrar
    from oauth.tests.infrastructure.servicio import MAQUETADOR

    registrar(
        "gastos-backend",
        tipo=TipoCliente.SERVICIO,
        scopes="maquetador:maquetar kafka:producir",
        redirect_uris=(),
        audiencias={MAQUETADOR: frozenset({"maquetador:maquetar"}), AUDIENCIA: frozenset({"kafka:producir"})},
        jwks={"keys": [jwk_publica(ajustes.CLIENTE_DE_SERVICIO["clave"])]},
    )

    def a_django(peticion: httpx.Request) -> httpx.Response:
        tipo = peticion.headers.get("content-type", "")
        r = Client().generic(peticion.method, peticion.url.raw_path.decode(), peticion.content, content_type=tipo)
        return httpx.Response(r.status_code, headers=dict(r.items()), content=r.content)

    monkeypatch.setattr(fabrica, "TRANSPORTE", httpx.MockTransport(a_django))
    settings.KAFKA_SASL_MECANISMO, settings.KAFKA_BOOTSTRAP_SERVERS = "OAUTHBEARER", broker_oauth[0]
    settings.KAFKA_CA = str(CERTIFICADO / "ca.crt")
    # confluent-kafka llama a oauth_cb al crear el cliente desde OTRO hilo: allí el token endpoint de los tests (el
    # Client de Django sobre la transacción del test) no ve a gastos-backend. El primer token se pide aquí, en este
    # hilo; oauth_cb lo encuentra en la caché del cliente del 119 (en el relay de verdad, el token endpoint es HTTP)
    from eventos.infrastructure.messaging import kafka

    kafka.token_para_kafka(AUDIENCIA)
    return fabrica.tokens_de_servicio()


def _entregar(productor: Producer) -> tuple[list, list]:
    errores, entregas = [], []
    productor.produce(TOPIC, value=b"hola", on_delivery=lambda e, _m: entregas.append(e))
    productor.flush(15)
    productor.poll(0.5)
    return entregas, errores


def _productor(config: dict, errores: list) -> Producer:
    return Producer({**config, "log_level": 0, "error_cb": errores.append, "delivery.timeout.ms": 10_000})


def test_el_relay_publica_con_el_token_de_gastos_backend(gastos_backend_con_kafka):
    from eventos.infrastructure.messaging import kafka

    token, caduca = kafka.token_para_kafka(AUDIENCIA)
    claims = jwt.decode(token, options={"verify_signature": False})
    assert (claims["sub"], claims["aud"], claims["scope"]) == ("gastos-backend", AUDIENCIA, "kafka:producir")
    assert caduca == claims["exp"]

    errores: list = []
    p = _productor(kafka._conexion_del_relay(), errores)  # la configuración de productor(), con nuestro error_cb
    entregas, _ = _entregar(p)
    assert len(entregas) == 1 and entregas[0] is None, (entregas, errores)


@pytest.mark.parametrize("caso", ["otra audiencia", "otra firma", "caducado"])
def test_el_broker_rechaza_un_token_que_no_vale(gastos_backend_con_kafka, settings, caso):
    from eventos.infrastructure.messaging import kafka

    bueno, _ = kafka.token_para_kafka(AUDIENCIA)
    claims = jwt.decode(bueno, options={"verify_signature": False})
    cabecera = jwt.get_unverified_header(bueno)
    if caso == "otra audiencia":  # un token de gastos-backend para el maquetador: firmado de verdad, otro `aud`
        from oauth.tests.infrastructure.servicio import MAQUETADOR

        token = gastos_backend_con_kafka.token(MAQUETADOR, frozenset({"maquetador:maquetar"}))
    else:
        otra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        clave = otra.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        if caso == "caducado":  # con la clave buena del servidor (la de los tests), pero de hace una hora
            clave = settings.OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"]
            publica = serialization.load_pem_private_key(clave.encode(), None).public_key()
            jwt.decode(
                bueno, publica, algorithms=["RS256"], audience=AUDIENCIA
            )  # es la clave que firma: solo cambia exp
            claims |= {"iat": claims["iat"] - 3600, "exp": claims["exp"] - 3600}
        token = jwt.encode(claims, clave, algorithm="RS256", headers=cabecera)
    config = {**kafka.config_oauth(AUDIENCIA), "oauth_cb": lambda _c: (token, time.time() + 300)}
    errores: list = []
    entregas, _ = _entregar(_productor(config, errores))
    assert not (entregas and entregas[0] is None)
    assert KafkaError._AUTHENTICATION in {e.code() for e in errores}, [e.str() for e in errores]


def test_con_un_token_bueno_y_sin_acl_no_escribe(gastos_backend_con_kafka, broker_oauth):
    from eventos.infrastructure.messaging import kafka

    otro = f"oauth.sin-acl.{uuid.uuid4().hex[:6]}"
    operador = ["--bootstrap-server", "kafka:9094", "--command-config", "/opt/kafka/config/tls/operador.properties"]
    _docker("exec", broker_oauth[1], "/opt/kafka/bin/kafka-topics.sh", *operador, "--create", "--topic", otro)
    errores, entregas = [], []
    p = _productor(kafka._conexion_del_relay(), errores)
    p.produce(otro, value=b"x", on_delivery=lambda e, _m: entregas.append(e))
    p.flush(15)
    assert entregas and entregas[0] is not None and entregas[0].code() == KafkaError.TOPIC_AUTHORIZATION_FAILED


def test_el_catalogo_da_a_gastos_backend_lo_del_relay_solo_con_oauth():
    a = broker.script()
    assert a.permisos("gastos-backend") == a.permisos("gastos-relay")
    assert "gastos-backend" not in a.USUARIOS  # sin usuario SCRAM: entra con su token
    assert json.dumps(a.OAUTH) == '{"gastos-backend": "relay"}'


def test_un_mecanismo_desconocido_no_arranca(settings):
    from django.core.exceptions import ImproperlyConfigured

    from eventos.infrastructure.messaging import kafka

    settings.KAFKA_SASL_MECANISMO = "PLAIN"
    with pytest.raises(ImproperlyConfigured, match="SCRAM-SHA-512 u OAUTHBEARER"):
        kafka.productor()
```

```text
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_el_relay_publica_con_el_token_de_gastos_backend PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_el_broker_rechaza_un_token_que_no_vale[otra audiencia] PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_el_broker_rechaza_un_token_que_no_vale[otra firma] PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_el_broker_rechaza_un_token_que_no_vale[caducado] PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_con_un_token_bueno_y_sin_acl_no_escribe PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_el_catalogo_da_a_gastos_backend_lo_del_relay_solo_con_oauth PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_oauthbearer.py::test_un_mecanismo_desconocido_no_arranca PASSED
=================== 7 passed, 1 warning in 65.18s (0:01:05) ====================
```

Los que levantan su *broker* propio lanzan `docker`: dentro del Dev Container, que no lleva Docker, se saltan (y con `KAFKA_EXIGIR=1`, fallan). Pasan en el CI, que sí tiene Docker.

🔎 **confluent-kafka llama a `oauth_cb` al crear el cliente, desde otro hilo.** En los tests, ese hilo no ve la transacción del test (donde está registrado `gastos-backend`), así que el primer *token* se pide antes, en el hilo del test, y `oauth_cb` lo encuentra en la caché. En el *relay* de verdad, el *token endpoint* es HTTP y no pasa.

Las respuestas:

- **Qué comprueba el *broker***: la firma (con el JWKS, que vuelve a pedir cada hora y cuando llega un `kid` nuevo, como la rotación del 119), el emisor (`iss`), la audiencia (`aud`) y la caducidad (`exp`). **No mira el `scope`**: la autorización la siguen haciendo las ACLs del `sub`. El *scope* cuenta en el AS, que solo da un *token* para la audiencia de Kafka a quien la tiene registrada.
- **Qué ganas**: ninguna contraseña de Kafka que guardar ni rotar (la rotación es la de las claves del 119), una sola identidad para HTTP y Kafka, y *tokens* de cinco minutos: uno robado vale muy poco tiempo.
- **Qué pierdes**: Kafka depende del AS. Si el AS está caído, el *relay* no consigue un *token* nuevo cuando caduca el suyo, y no abre conexiones nuevas. Las abiertas siguen, porque el *broker* no vuelve a pedir autenticación salvo que se configure (`connections.max.reauth.ms`). Y es más configuración en el *broker* (el emisor, el JWKS, las URL permitidas).

> ⚠️ **Lo que no se probó aquí**: el *listener* `OAUTH` en el *broker* de desarrollo con el `runserver` de verdad (`compose.kafka-oauth.yaml` y el reenvío del 9095, solo con `docker compose config`); los tests usan su propio *broker*. El *relay* de producción sigue con SCRAM.

### 2. Rotar una contraseña SCRAM sin cortes

**Lo que corta y lo que no**: cambiar la contraseña **no corta las conexiones abiertas** (ya se autenticaron), pero **sí las nuevas**. Un *relay* que se reinicia entre el cambio y su despliegue, con la contraseña vieja, no entra. **Borrar las ACLs de un usuario sí corta lo abierto**: se comprueban en cada petición.

**La solución: una pareja por servicio**, con los mismos permisos. Durante la rotación existen los dos; el servicio pasa al otro cuando quiere, y el viejo se borra cuando ya nadie lo usa. En el catálogo, `pareja()`; las contraseñas de las parejas; y la regla: la pareja de un usuario que ya no tiene contraseña es el viejo de una rotación terminada, y se borra con sus ACLs:

```diff
diff --git a/infra/kafka/aprovisionar.py b/infra/kafka/aprovisionar.py
--- a/infra/kafka/aprovisionar.py
+++ b/infra/kafka/aprovisionar.py
@@ -125,11 +125,20 @@ ROLES: dict[str, Callable[[Nombres], list[Permiso]]] = {
     "kafka-ui": _kafka_ui,
 }
 USUARIOS: dict[str, str] = {"gastos-relay": "relay", "estadisticas": "estadisticas", "kafka-ui": "kafka-ui"}
+# Ejercicio 1: principales que entran con un token (SASL/OAUTHBEARER, listener OAUTH): su `sub`, sin SCRAM. El relay
+# con la identidad del 119, gastos-backend. Solo con --oauth
+OAUTH: dict[str, str] = {"gastos-backend": "relay"}
+
+
+def pareja(usuario: str) -> str:
+    """Ejercicio 2, rotar sin cortes: cada usuario tiene su pareja con los mismos permisos (gastos-relay ↔
+    gastos-relay-b). Durante una rotación existen los dos; el servicio pasa al otro y el viejo se borra."""
+    return usuario.removesuffix("-b") if usuario.endswith("-b") else f"{usuario}-b"
 
 
 def permisos(usuario: str, nombres: Nombres | None = None, rol: str | None = None) -> list[Permiso]:
-    """Los permisos de un usuario del catálogo (o de `rol`, para un usuario de prueba con otro nombre)."""
-    return ROLES[rol or USUARIOS[usuario]](nombres or Nombres())
+    """Los permisos de un usuario del catálogo, o de su pareja (o de `rol`, para un usuario de prueba)."""
+    return ROLES[rol or {**USUARIOS, **OAUTH}[usuario.removesuffix("-b")]](nombres or Nombres())
 
 
 def enlaces(usuario: str, lista: list[Permiso]) -> set[AclBinding]:
@@ -167,8 +176,10 @@ def leer_env(ruta: Path) -> dict[str, str]:
 
 
 def contrasenas(entorno: dict[str, str]) -> dict[str, str]:
-    """{usuario: contraseña} de los del catálogo que tienen la suya en el entorno (los demás no existen aquí)."""
-    return {u: entorno[variable(u)] for u in USUARIOS if entorno.get(variable(u))}
+    """{usuario: contraseña} de los del catálogo (y de sus parejas, durante una rotación) que tienen la suya en el
+    entorno: los demás no existen aquí."""
+    nombres = [n for u in USUARIOS for n in (u, pareja(u))]
+    return {u: entorno[variable(u)] for u in nombres if entorno.get(variable(u))}
 
 
 # ── La conexión ──
@@ -229,7 +240,7 @@ def acls_de(admin: AdminClient, usuario: str | None) -> set[AclBinding]:
     return set(admin.describe_acls(filtro, request_timeout=15).result())
 
 
-def _usuarios_scram(admin: AdminClient) -> set[str]:
+def usuarios_scram(admin: AdminClient) -> set[str]:
     return set(admin.describe_user_scram_credentials(request_timeout=15).result())
 
 
@@ -241,12 +252,16 @@ def planificar(
     nombres: Nombres | None = None,
     roles: dict[str, str] | None = None,
     podar: bool = False,
+    oauth: bool = False,
 ) -> Plan:
     """`claves`: {usuario: contraseña} de los que tienen que existir; `roles`: {usuario: rol} si no son los del
-    catálogo (los tests). Sin `podar`, lo que no es de estos usuarios no se mira."""
-    roles = roles or {u: USUARIOS[u] for u in claves}
+    catálogo (los tests). Sin `podar`, lo que no es de estos usuarios no se mira. `oauth`: también las ACLs de los
+    principales de OAUTHBEARER (ejercicio 1)."""
+    roles = roles or {u: USUARIOS[u.removesuffix("-b")] for u in claves}
+    if oauth:
+        roles = {**roles, **OAUTH}
     plan = Plan()
-    existentes = _usuarios_scram(admin)
+    existentes = usuarios_scram(admin)
     for usuario, contrasena in claves.items():
         if usuario in existentes and puede_conectar(base, usuario, contrasena):
             plan.usuarios_al_dia.append(usuario)
@@ -257,9 +272,15 @@ def planificar(
         actuales = acls_de(admin, usuario)
         plan.acls_nuevas |= deseadas - actuales
         plan.acls_sobrantes |= actuales - deseadas
+    # Ejercicio 2: la pareja de un usuario que ya no tiene contraseña es el usuario viejo de una rotación terminada
+    for usuario in claves:
+        vieja = pareja(usuario)
+        if vieja not in claves and vieja in existentes:
+            plan.usuarios_sobrantes.append(vieja)
+            plan.acls_sobrantes |= acls_de(admin, vieja)
     if podar:
         conocidos = set(roles) | {ADMIN, BROKER}
-        plan.usuarios_sobrantes = sorted(existentes - conocidos)
+        plan.usuarios_sobrantes = sorted(set(plan.usuarios_sobrantes) | (existentes - conocidos))
         plan.acls_sobrantes |= {a for a in acls_de(admin, None) if a.principal.removeprefix("User:") not in conocidos}
     return plan
 
@@ -307,7 +328,7 @@ def resumen(plan: Plan) -> list[str]:
     """Lo que hace el plan, sin contraseñas."""
     lineas = [f"usuario {u}: contraseña al día" for u in sorted(plan.usuarios_al_dia)]
     lineas += [f"usuario {u}: credencial SCRAM-SHA-512 nueva" for u in sorted(plan.usuarios_nuevos)]
-    lineas += [f"usuario {u}: se borra (no es del catálogo)" for u in plan.usuarios_sobrantes]
+    lineas += [f"usuario {u}: se borra (ya no tiene contraseña aquí)" for u in plan.usuarios_sobrantes]
     lineas += [f"+ ACL {_texto(a)}" for a in sorted(plan.acls_nuevas, key=_texto)]
     lineas += [f"- ACL {_texto(a)}" for a in sorted(plan.acls_sobrantes, key=_texto)]
     return lineas
@@ -379,7 +400,7 @@ def _orden_aplicar(args, *, solo_mirar: bool = False) -> int:
     base, claves = _origen(args)
     admin = AdminClient(base)
     try:
-        plan = planificar(admin, base, claves, podar=args.podar)
+        plan = planificar(admin, base, claves, podar=args.podar, oauth=args.oauth)
     except KafkaException as e:
         print(f"❌ No se puede hablar con Kafka como {ADMIN}: {e.args[0].str()}", file=sys.stderr)
         return 2
@@ -404,6 +425,7 @@ def main(argv: list[str] | None = None) -> int:
         o.add_argument("--bootstrap", help="por defecto KAFKA_BOOTSTRAP_SERVERS o localhost:9092")
         o.add_argument("--ca", help="por defecto KAFKA_CA (en desarrollo, la CA de infra/local/ca)")
         o.add_argument("--podar", action="store_true", help="borra también usuarios y ACLs que no son del catálogo")
+        o.add_argument("--oauth", action="store_true", help="ejercicio 1: las ACLs de los principales de OAUTHBEARER")
     args = p.parse_args(argv)
     if args.orden == "desarrollo":
         return _orden_desarrollo(args)
```

En el despliegue, `KAFKA_USUARIO` también sale de SSM (si no está, el de siempre) y `KAFKA_CONTRASENA_ANTERIOR` solo llega a `kafka-admin`:

```diff
diff --git a/infra/aws/desplegar-desde-ssm.sh b/infra/aws/desplegar-desde-ssm.sh
--- a/infra/aws/desplegar-desde-ssm.sh
+++ b/infra/aws/desplegar-desde-ssm.sh
@@ -37,12 +37,9 @@ SERVICIOS = {
     "relay": (".env.relay", False),
     "kafka": (".env.kafka", True),
 }
-# El .env de kafka-admin: variable → (servicio, su parámetro). Los nombres, los de infra/kafka/aprovisionar.py
-KAFKA_ADMIN = {
-    "KAFKA_ADMIN_CONTRASENA": ("kafka", "ADMIN_CONTRASENA"),
-    "KAFKA_CONTRASENA_GASTOS_RELAY": ("relay", "KAFKA_CONTRASENA"),
-    "KAFKA_CONTRASENA_ESTADISTICAS": ("estadisticas", "KAFKA_CONTRASENA"),
-}
+# Los usuarios SCRAM de cada servicio (infra/kafka/aprovisionar.py). KAFKA_USUARIO, en SSM si se ha rotado (ejercicio
+# 2: el usuario y su pareja -b se turnan); si no, el de siempre
+USUARIOS_KAFKA = {"relay": "gastos-relay", "estadisticas": "estadisticas"}
 leidos = {}
 ARCHIVOS = {"TLS_CA": "ca.crt", "TLS_CERTIFICADO": "tls.crt", "TLS_CLAVE": "tls.key"}
 tls = Path("tls")
@@ -60,7 +57,10 @@ for servicio, (env, con_tls) in SERVICIOS.items():
     if servicio == "backend" and "DJANGO_SECRET_KEY" not in parametros:
         sys.exit(f"❌ /gastos/{entorno}/backend/ no tiene DJANGO_SECRET_KEY: infra/aws/subir-secretos.sh {entorno} "
                  "(desde el módulo 120, los secretos van por servicio). El .env no se ha tocado")
+    if servicio in USUARIOS_KAFKA:
+        parametros.setdefault("KAFKA_USUARIO", USUARIOS_KAFKA[servicio])
     leidos[servicio] = dict(parametros)
+    parametros.pop("KAFKA_CONTRASENA_ANTERIOR", None)  # solo para kafka-admin: el servicio no la necesita
     lineas = []
     if servicio == "backend":
         lineas += [Path(f"infra/entornos/{entorno}.env").read_text(), "", f"# ── Secretos: de SSM (/gastos/{entorno}/backend/), al desplegar ──"]
@@ -86,11 +86,26 @@ for servicio, (env, con_tls) in SERVICIOS.items():
     lineas.append(f"TLS_HUELLA={huella.hexdigest()[:16]}")  # no es un secreto: cambia cuando cambia el certificado
     Path(f"{env}.nuevo").write_text("\n".join(lineas) + "\n")
     os.replace(f"{env}.nuevo", env)
-lineas = ["KAFKA_ADMIN_USUARIO=admin"]
-for variable, (servicio, clave) in KAFKA_ADMIN.items():
-    if not leidos[servicio].get(clave):
-        sys.exit(f"❌ Falta /gastos/{entorno}/{servicio}/{clave} (infra/secretos/{entorno}.env: subir-secretos.sh)")
-    lineas.append(f"{variable}={leidos[servicio][clave]}")
+# El .env de kafka-admin: la del admin y la de cada usuario SCRAM (KAFKA_CONTRASENA_<USUARIO>, como las espera
+# aprovisionar.py). Durante una rotación (ejercicio 2), también la del usuario anterior, el de la pareja
+def variable(usuario):
+    return "KAFKA_CONTRASENA_" + usuario.upper().replace("-", "_")
+
+
+def pareja(usuario):
+    return usuario.removesuffix("-b") if usuario.endswith("-b") else f"{usuario}-b"
+
+
+if not leidos["kafka"].get("ADMIN_CONTRASENA"):
+    sys.exit(f"❌ Falta /gastos/{entorno}/kafka/ADMIN_CONTRASENA (infra/secretos/{entorno}.env: subir-secretos.sh)")
+lineas = ["KAFKA_ADMIN_USUARIO=admin", f"KAFKA_ADMIN_CONTRASENA={leidos['kafka']['ADMIN_CONTRASENA']}"]
+for servicio in USUARIOS_KAFKA:
+    p = leidos[servicio]
+    if not p.get("KAFKA_CONTRASENA"):
+        sys.exit(f"❌ Falta /gastos/{entorno}/{servicio}/KAFKA_CONTRASENA (infra/secretos/{entorno}.env: subir-secretos.sh)")
+    lineas.append(f"{variable(p['KAFKA_USUARIO'])}={p['KAFKA_CONTRASENA']}")
+    if p.get("KAFKA_CONTRASENA_ANTERIOR"):
+        lineas.append(f"{variable(pareja(p['KAFKA_USUARIO']))}={p['KAFKA_CONTRASENA_ANTERIOR']}")
 Path(".env.kafka-admin.nuevo").write_text("\n".join(lineas) + "\n")
 os.replace(".env.kafka-admin.nuevo", ".env.kafka-admin")
 PY
```

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -41,9 +41,8 @@ x-estadisticas: &estadisticas
     DB_IAM: "true" # módulo 86: un token de IAM por conexión, con el rol de la EC2
     AWS_REGION: ${AWS_REGION}
     KAFKA_BOOTSTRAP_SERVERS: kafka:9092
-    # Módulo 121: su usuario SCRAM (la contraseña, KAFKA_CONTRASENA, en .env.estadisticas) y la CA con la que comprueba
+    # Módulo 121: su usuario SCRAM (KAFKA_USUARIO y KAFKA_CONTRASENA, en .env.estadisticas) y la CA con la que comprueba
     # el certificado del broker: solo el ca.crt (montado arriba), no su certificado de servidor ni su clave
-    KAFKA_USUARIO: estadisticas
     KAFKA_CA: /run/kafka/ca.crt
     JWT_JWKS_URL: http://web:8000/api/v1/auth/jwks/ # las públicas de Django, por la red interna
     # Módulo 119: los endpoints internos (/v1/interno/), con el JWT de servicio de gastos-backend: el emisor exacto
@@ -175,9 +174,10 @@ services:
   relay: # outbox → Kafka. UNO solo: con dos, el orden de los eventos de un mismo movimiento no está garantizado
     <<: *backend
     # Módulo 121: el único proceso de Django con credenciales de Kafka (KAFKA_CONTRASENA, en .env.relay): el usuario
-    # gastos-relay solo puede escribir en los topics de eventos. La web y los workers no pueden ni conectarse
+    # gastos-relay solo puede escribir en los topics de eventos (KAFKA_USUARIO, también en .env.relay: el ejercicio 2
+    # turna gastos-relay y gastos-relay-b para rotar sin cortes). La web y los workers no pueden ni conectarse
     env_file: [.env, .env.relay]
-    environment: { OTEL_SERVICE_NAME: gastos-relay, KAFKA_USUARIO: gastos-relay }
+    environment: { OTEL_SERVICE_NAME: gastos-relay }
     command: ["python", "manage.py", "publicar_eventos"]
     depends_on:
       migrate: { condition: service_completed_successfully }
```

Los pasos, en el *runbook* (con la sección de las cuotas del ejercicio 3):

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -158,6 +158,19 @@ Kafka habla **solo SASL_SSL**: TLS 1.3 con el certificado `kafka` de la CA inter
 - **El certificado del broker** caduca como los demás: lo mide Beat en el handshake (`gastos_tls_dias_restantes{certificado="kafka"}`, la misma alerta). Rotar = `subir-certificados.sh` y desplegar: cambia la huella de `.env.kafka` y el broker se recrea (unos segundos sin Kafka; el relay reintenta y el *outbox* no pierde nada).
 - **La contraseña del admin**: el broker solo la usa al formatear. Para cambiarla, desde dentro del broker: `dc exec kafka /opt/kafka/bin/kafka-configs.sh --bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties --alter --entity-type users --entity-name admin --add-config 'SCRAM-SHA-512=[iterations=8192,password=…]'` (la contraseña queda en el historial del shell de la máquina: bórralo), y después SOPS, `subir-secretos.sh` y desplegar.
 
+### Kafka: rotar una contraseña sin cortes (módulo 121, ejercicio 2)
+
+Cambiar la contraseña de un usuario no corta las conexiones abiertas, pero sí las nuevas: un relay que se reinicia entre el cambio y su despliegue no entra. Por eso cada servicio tiene una **pareja** con los mismos permisos (`gastos-relay` ↔ `gastos-relay-b`, `estadisticas` ↔ `estadisticas-b`) y se turnan. Para el relay (igual con `ESTADISTICAS__`):
+
+1. `sops edit infra/secretos/<entorno>.env`: `RELAY__KAFKA_USUARIO=gastos-relay-b` (la pareja del que se usa ahora), `RELAY__KAFKA_CONTRASENA=<nueva>` y `RELAY__KAFKA_CONTRASENA_ANTERIOR=<la de ahora>`. `subir-secretos.sh` y desplegar: `kafka-admin` crea `gastos-relay-b` con las ACLs del relay y deja el viejo como estaba; luego el relay se recrea con el nuevo. Mientras, el viejo sigue escribiendo.
+2. Comprobar que nadie usa el viejo (`dc ps relay`, sus logs) y quitar la anterior: `RELAY__KAFKA_CONTRASENA_ANTERIOR` fuera de SOPS **y** de SSM (`aws ssm delete-parameter --name /gastos/<entorno>/relay/KAFKA_CONTRASENA_ANTERIOR`: `subir-secretos.sh` no borra). Desplegar: `kafka-admin` borra `gastos-relay` y sus ACLs (`usuario gastos-relay: se borra`). No antes: las ACLs se comprueban en cada petición, y una conexión vieja abierta dejaría de poder escribir.
+
+La siguiente rotación vuelve de `-b` al nombre sin sufijo. Lo prueba `eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py`.
+
+### Kafka: cuotas (módulo 121, ejercicio 3)
+
+`infra/kafka/cuotas.sh` (lo lanza `desplegar.sh` después de `kafka-admin`) deja una cuota por usuario: estadísticas lee a 2 MiB/s como mucho, el relay escribe a 2 MiB/s, y cualquier otro principal a 4 MiB/s; ninguno ocupa más del 25 % (50 % el de por defecto) de los hilos del broker. Quien se pasa no recibe un error: el broker le retrasa las respuestas. Si una reconstrucción de estadísticas va lenta, es la cuota (`dc exec kafka … kafka-configs.sh … --describe --entity-type users`); subirla un rato: `infra/kafka/cuotas.sh estadisticas consumer_byte_rate=8388608` (el siguiente despliegue la devuelve a la de la tabla).
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
```

Los dos pasos, desplegados con el `aws` falso y `kafka-admin`:

```text
# Rotación, paso 1 (SOPS: RELAY__KAFKA_USUARIO=gastos-relay-b, RELAY__KAFKA_CONTRASENA=<nueva>, RELAY__KAFKA_CONTRASENA_ANTERIOR=<vieja>)
$ ./infra/aws/desplegar-desde-ssm.sh staging   # aws falso
== .env.relay
KAFKA_CONTRASENA=<oculto>
KAFKA_USUARIO=gastos-relay-b
== .env.kafka-admin
KAFKA_ADMIN_USUARIO=admin
KAFKA_ADMIN_CONTRASENA=<oculto>
KAFKA_CONTRASENA_GASTOS_RELAY_B=<oculto>
KAFKA_CONTRASENA_GASTOS_RELAY=<oculto>
KAFKA_CONTRASENA_ESTADISTICAS=<oculto>
$ docker compose run --rm kafka-admin   # (aprovisionar.py aplicar)
usuario estadisticas: contraseña al día
usuario gastos-relay: contraseña al día
usuario gastos-relay-b: credencial SCRAM-SHA-512 nueva
+ ACL User:gastos-relay-b DESCRIBE topic gastos.membresias
+ ACL User:gastos-relay-b DESCRIBE topic gastos.movimientos
+ ACL User:gastos-relay-b DESCRIBE topic gastos.sesiones
+ ACL User:gastos-relay-b WRITE topic gastos.membresias
+ ACL User:gastos-relay-b WRITE topic gastos.movimientos
+ ACL User:gastos-relay-b WRITE topic gastos.sesiones
✅ Kafka al día

# Paso 2, cuando el relay ya es gastos-relay-b (SOPS: fuera RELAY__KAFKA_CONTRASENA_ANTERIOR)
$ docker compose run --rm kafka-admin
usuario estadisticas: contraseña al día
usuario gastos-relay-b: contraseña al día
usuario gastos-relay: se borra (ya no tiene contraseña aquí)
- ACL User:gastos-relay DESCRIBE topic gastos.membresias
- ACL User:gastos-relay DESCRIBE topic gastos.movimientos
- ACL User:gastos-relay DESCRIBE topic gastos.sesiones
- ACL User:gastos-relay WRITE topic gastos.membresias
- ACL User:gastos-relay WRITE topic gastos.movimientos
- ACL User:gastos-relay WRITE topic gastos.sesiones
✅ Kafka al día
```

Y los tests, contra el *broker* (`backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py`):

```python
# backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py
"""Ejercicio 2 del 121: rotar la contraseña SCRAM de un servicio sin cortes, con dos usuarios que se turnan.

Contra el broker de desarrollo, con un usuario de usar y tirar (y su pareja -b) con los permisos del relay. Lo que se
ve: cambiar la contraseña de un usuario no corta las conexiones abiertas, pero sí las nuevas (un reinicio en ese
momento, un corte); con la pareja, el servicio cambia de usuario cuando quiere y nada se corta; y borrar el usuario
viejo quita también sus ACLs, que se comprueban en cada petición: solo cuando ningún proceso lo usa.
"""

import secrets
import uuid

from confluent_kafka import KafkaError, Producer

from eventos.tests.infrastructure.kafka import broker

SILENCIO = {"log_level": 0, "delivery.timeout.ms": 10_000}


def _entregar(p: Producer, topic: str) -> KafkaError | None:
    resultado = []
    p.produce(topic, value=b"x", on_delivery=lambda e, _m: resultado.append(e))
    p.flush(15)
    return resultado[0] if resultado else KafkaError(KafkaError._MSG_TIMED_OUT)


def _config(kafka, usuario, contrasena) -> dict:
    return {**kafka["base"], **SILENCIO, "sasl.username": usuario, "sasl.password": contrasena}


def _conecta(kafka, usuario, contrasena) -> bool:
    return broker.script().puede_conectar(kafka["base"], usuario, contrasena, timeout=4)


def _plan(kafka, nombres, claves: dict[str, str]):
    a = broker.script()
    plan = a.planificar(kafka["admin"], kafka["base"], claves, nombres=nombres, roles=dict.fromkeys(claves, "relay"))
    a.ejecutar(kafka["admin"], plan)
    for usuario, contrasena in plan.usuarios_nuevos.items():
        a.esperar_credencial(kafka["base"], usuario, contrasena)
    return plan


def test_cambiar_la_contrasena_no_corta_lo_abierto_pero_si_lo_nuevo(kafka, nombres):
    usuario, vieja, nueva = f"test-relay-{uuid.uuid4().hex[:8]}", secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    _plan(kafka, nombres, {usuario: vieja})
    try:
        abierto = Producer(_config(kafka, usuario, vieja))
        assert _entregar(abierto, nombres.movimientos) is None
        _plan(kafka, nombres, {usuario: nueva})  # la misma persona, otra contraseña
        assert _entregar(abierto, nombres.movimientos) is None  # la conexión ya autenticada sigue
        assert not _conecta(kafka, usuario, vieja)  # un proceso que (re)arranca con la vieja: corte
        assert _conecta(kafka, usuario, nueva)
    finally:
        broker.borrar_usuario(kafka["admin"], usuario)


def test_rotar_con_la_pareja_sin_cortes(kafka, nombres):
    a = broker.script()
    viejo = f"test-relay-{uuid.uuid4().hex[:8]}"
    nuevo = a.pareja(viejo)
    assert (nuevo, a.pareja(nuevo)) == (f"{viejo}-b", viejo)
    c_vieja, c_nueva = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    _plan(kafka, nombres, {viejo: c_vieja})
    try:
        relay_viejo = Producer(_config(kafka, viejo, c_vieja))
        assert _entregar(relay_viejo, nombres.movimientos) is None

        # Paso 1: las dos (RELAY__KAFKA_CONTRASENA_ANTERIOR). Nace la pareja con los MISMOS permisos
        plan = _plan(kafka, nombres, {viejo: c_vieja, nuevo: c_nueva})
        assert list(plan.usuarios_nuevos) == [nuevo] and not plan.usuarios_sobrantes
        assert {x.principal for x in plan.acls_nuevas} == {f"User:{nuevo}"}
        # El despliegue recrea el relay con el usuario nuevo; mientras, el viejo sigue escribiendo
        relay_nuevo = Producer(_config(kafka, nuevo, c_nueva))
        assert _entregar(relay_nuevo, nombres.movimientos) is None
        assert _entregar(relay_viejo, nombres.movimientos) is None
        assert _conecta(kafka, viejo, c_vieja)  # un reinicio a destiempo con la configuración vieja, también entra

        # Paso 2: ya nadie usa el viejo (fuera la ANTERIOR). Se borran él y sus ACLs
        plan = _plan(kafka, nombres, {nuevo: c_nueva})
        assert plan.usuarios_sobrantes == [viejo]
        assert {x.principal for x in plan.acls_sobrantes} == {f"User:{viejo}"}
        assert _entregar(relay_nuevo, nombres.movimientos) is None
        assert not _conecta(kafka, viejo, c_vieja)
        # Por eso el paso 2 va DESPUÉS: una conexión vieja que siguiera abierta ya no puede escribir (las ACLs se
        # comprueban en cada petición, no al autenticar)
        error = _entregar(relay_viejo, nombres.movimientos)
        assert error is not None and error.code() == KafkaError.TOPIC_AUTHORIZATION_FAILED
    finally:
        for u in (viejo, nuevo):
            broker.borrar_usuario(kafka["admin"], u)


def test_la_pareja_tiene_los_permisos_de_su_servicio():
    a = broker.script()
    assert a.permisos("gastos-relay-b") == a.permisos("gastos-relay")
    assert a.permisos("estadisticas-b") == a.permisos("estadisticas")
    assert a.contrasenas({"KAFKA_CONTRASENA_GASTOS_RELAY_B": "n", "KAFKA_CONTRASENA_GASTOS_RELAY": "v"}) == {
        "gastos-relay": "v",
        "gastos-relay-b": "n",
    }
```

```text
eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py::test_cambiar_la_contrasena_no_corta_lo_abierto_pero_si_lo_nuevo PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py::test_rotar_con_la_pareja_sin_cortes PASSED
eventos/tests/infrastructure/kafka/test_ejercicio_121_rotacion.py::test_la_pareja_tiene_los_permisos_de_su_servicio PASSED
======================== 3 passed, 1 warning in 14.56s =========================
```

Las ayudas de los tests borran un usuario solo si aún existe (en la rotación, el plan ya lo borró):

```diff
diff --git a/backend/eventos/tests/infrastructure/kafka/broker.py b/backend/eventos/tests/infrastructure/kafka/broker.py
index 23dd483..a921e21 100644
--- a/backend/eventos/tests/infrastructure/kafka/broker.py
+++ b/backend/eventos/tests/infrastructure/kafka/broker.py
@@ -90,7 +90,8 @@ def usuario_temporal(admin, rol: str, nombres) -> tuple[str, str]:
 
 
 def borrar_usuario(admin, usuario: str) -> None:
-    """El usuario y sus ACLs (un plan sin permisos: todas sobran)."""
+    """El usuario y sus ACLs (un plan sin permisos: todas sobran), si aún existe."""
     a = script()
-    plan = a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario])
+    existe = usuario in a.usuarios_scram(admin)
+    plan = a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario] if existe else [])
     a.ejecutar(admin, plan)
```

```diff
diff --git a/estadisticas/tests/infrastructure/broker_kafka.py b/estadisticas/tests/infrastructure/broker_kafka.py
index 9ed93d6..e5f6318 100644
--- a/estadisticas/tests/infrastructure/broker_kafka.py
+++ b/estadisticas/tests/infrastructure/broker_kafka.py
@@ -82,4 +82,5 @@ def usuario_temporal(admin, rol: str, nombres) -> tuple[str, str]:
 
 def borrar_usuario(admin, usuario: str) -> None:
     a = script()
-    a.ejecutar(admin, a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario]))
+    existe = usuario in a.usuarios_scram(admin)
+    a.ejecutar(admin, a.Plan(acls_sobrantes=a.acls_de(admin, usuario), usuarios_sobrantes=[usuario] if existe else []))
```

**El orden**: primero **crear el nuevo** (con los dos en `kafka-admin`) y desplegar el servicio con él; después, **cuando nadie usa el viejo**, borrarlo. Si se borrara en el mismo despliegue, un proceso viejo que siguiera vivo unos segundos (el *relay* que termina su lote, con `stop_grace_period: 40s`) dejaría de poder escribir a mitad, porque sus ACLs desaparecen. Y un reinicio a destiempo con la configuración vieja no entraría. Es la misma idea que la rotación de claves del 119 y la de la CA del 120: **primero lo nuevo convive con lo viejo; después se retira lo viejo**.

### 3. Cuotas

Kafka **no rechaza** a quien se pasa de su cuota: **lo frena**. El *broker* calcula cuánto se ha pasado en la ventana y retrasa su respuesta (`throttle_time_ms`), y el cliente espera antes de la siguiente petición. Tres límites por *principal*: `consumer_byte_rate`, `producer_byte_rate` y `request_percentage`. Con `kafka-configs.sh` dentro del *broker* y su certificado (🔎 confluent-kafka 2.16 no tiene `AlterClientQuotas`):

```bash
#!/usr/bin/env bash
# infra/kafka/cuotas.sh — ejercicio 3 del módulo 121: cuotas por usuario, para que un cliente no sature el broker.
#   infra/kafka/cuotas.sh                              # las de la tabla (desplegar.sh, después de kafka-admin)
#   infra/kafka/cuotas.sh USUARIO consumer_byte_rate=262144,request_percentage=10        # una (los tests)
#   infra/kafka/cuotas.sh USUARIO -consumer_byte_rate                                    # quitarla
#   KAFKA_EXEC="docker exec -i <contenedor>" infra/kafka/cuotas.sh …                     # otro broker
#
# Kafka no rechaza a quien se pasa: lo FRENA. El broker calcula cuánto se ha pasado en la ventana y retrasa su
# respuesta (throttle_time_ms), y el cliente espera antes de la siguiente petición. Tres límites, por principal:
#   consumer_byte_rate / producer_byte_rate   bytes por segundo leídos / escritos
#   request_percentage                         % del tiempo de los hilos del broker (red + E/S) que puede ocupar
# Una reconstrucción de estadísticas (leer los topics compactados desde el principio) es la que más lee: con su cuota,
# va más despacio, pero el relay y el resto siguen teniendo broker.
#
# Con kafka-configs.sh, dentro del broker y con su certificado (operador.properties, infra/kafka/arrancar.sh):
# confluent-kafka 2.16 no tiene AlterClientQuotas. Cada --alter deja el valor dado (repetirlo no cambia nada).
set -euo pipefail
read -r -a EXEC <<<"${KAFKA_EXEC:-docker compose exec -T kafka}"
OPERADOR=(--bootstrap-server kafka:9094 --command-config /opt/kafka/config/tls/operador.properties)

cuota() { # usuario (o * para el de por defecto) y config
  local entidad=(--entity-name "$1")
  [[ $1 == "*" ]] && entidad=(--entity-default)
  local cambio=(--add-config "$2")
  [[ $2 == -* ]] && cambio=(--delete-config "${2#-}")
  "${EXEC[@]}" /opt/kafka/bin/kafka-configs.sh "${OPERADOR[@]}" --alter --entity-type users "${entidad[@]}" "${cambio[@]}" >/dev/null
  echo "cuota $1: $2"
}

if (($# == 2)); then
  cuota "$1" "$2"
  exit 0
fi
(($# == 0)) || { echo "Uso: $0 [USUARIO CONFIG]" >&2; exit 1; }

MIB=1048576
# Cada usuario y su pareja -b (la de las rotaciones, ejercicio 2)
for u in estadisticas estadisticas-b; do cuota "$u" "consumer_byte_rate=$((2 * MIB)),request_percentage=25"; done
for u in gastos-relay gastos-relay-b; do cuota "$u" "producer_byte_rate=$((2 * MIB)),request_percentage=25"; done
cuota kafka-ui "consumer_byte_rate=$((MIB / 2)),request_percentage=10" # solo en desarrollo
# Y para cualquier otro principal (uno nuevo, el de un test, el admin): un tope generoso, por si acaso
cuota "*" "consumer_byte_rate=$((4 * MIB)),producer_byte_rate=$((4 * MIB)),request_percentage=50"
```

Lo ejecutan directamente `desplegar.sh` y el test, así que necesita permiso de ejecución (`git` guarda el bit):

```bash
chmod +x infra/kafka/cuotas.sh
```

`desplegar.sh` las aplica después de `kafka-admin`, y el *script* va en el paquete:

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
index b78caf2..2300272 100755
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -51,6 +51,7 @@ $COMPOSE pull --quiet
 $COMPOSE up -d redis rabbitmq collector kafka  # collector: módulo 84; kafka: módulo 85. La BD es Aurora (fuera)
 $COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
 $COMPOSE run --rm kafka-admin                  # módulos 85 y 121: usuarios SCRAM, ACLs y topics (idempotente)
+infra/kafka/cuotas.sh                          # ejercicio 3 del 121: las cuotas por usuario (idempotente)
 $COMPOSE run --rm estadisticas-migrate         # módulo 85: migraciones de Alembic (su BD: preparar-aurora.sh)
 # --no-deps: migrate ya se ejecutó. Y || : si algo no arranca, con set -e el script terminaría AQUÍ, sin
 # volver atrás; quien decide es la comprobación de salud de abajo.
```

```diff
diff --git a/infra/aws/desplegar-por-ssm.sh b/infra/aws/desplegar-por-ssm.sh
--- a/infra/aws/desplegar-por-ssm.sh
+++ b/infra/aws/desplegar-por-ssm.sh
@@ -23,7 +23,7 @@ opcionales=()
 [[ -f infra/staging-desde-produccion.sh ]] && opcionales+=(infra/staging-desde-produccion.sh)
 tar -cf "$paquete" VERSION compose.prod.yaml compose.edge.yaml infra/Caddyfile infra/desplegar.sh \
   infra/aws/desplegar-desde-ssm.sh infra/aws/bloquear-imds.sh infra/observabilidad/otelcol.prod.yaml \
-  infra/kafka/broker.env infra/kafka/arrancar.sh infra/kafka/aprovisionar.py \
+  infra/kafka/broker.env infra/kafka/arrancar.sh infra/kafka/aprovisionar.py infra/kafka/cuotas.sh \
   "infra/entornos/$ENTORNO.env" "${opcionales[@]}"
 rm VERSION
 aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar" --region "$AWS_REGION" --only-show-errors
```

El test (`backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_cuotas.py`): los mismos 3 MiB, leídos con la cuota por defecto y con una de 256 KiB/s:

```python
# backend/eventos/tests/infrastructure/kafka/test_ejercicio_121_cuotas.py
"""Ejercicio 3 del 121: una cuota por usuario (infra/kafka/cuotas.sh) frena a un consumidor que lee demasiado.

Contra el broker de desarrollo: 3 MiB en un topic de usar y tirar y un usuario de usar y tirar con los permisos de
estadísticas, leyéndolos con la cuota por defecto (la de cuotas.sh, 4 MiB/s) y con una de 256 KiB/s. Con ella, el broker no corta: retrasa sus respuestas
(throttle) y el consumidor tarda lo que dice la cuota.
"""

import json
import os
import shutil
import subprocess
import time

import pytest
from confluent_kafka import Consumer, Producer

from eventos.tests.infrastructure.kafka import broker

CUOTAS = broker.RAIZ / "infra" / "kafka" / "cuotas.sh"
TAMANO, MENSAJES = 64 * 1024, 48  # 3 MiB


@pytest.fixture
def exec_kafka(kafka):
    """KAFKA_EXEC para cuotas.sh: el contenedor del broker de compose.eventos.yaml."""
    if not shutil.which("docker"):
        pytest.skip("sin Docker")
    salida = subprocess.run(
        ["docker", "compose", "-f", str(broker.RAIZ / "compose.eventos.yaml"), "ps", "-q", "kafka"],
        capture_output=True,
        text=True,
        cwd=broker.RAIZ,
    )
    if not salida.stdout.strip():
        pytest.skip("el broker no es el de compose.eventos.yaml")
    return f"docker exec -i {salida.stdout.strip()}"


def _cuota(exec_kafka: str, usuario: str, config: str) -> str:
    entorno = {**os.environ, "KAFKA_EXEC": exec_kafka}
    return subprocess.run(
        [str(CUOTAS), usuario, config], env=entorno, capture_output=True, text=True, check=True
    ).stdout


def _leer_todo(config: dict, topic: str, grupo: str) -> tuple[float, float]:
    """(segundos, throttle máximo en ms que dicen las estadísticas de librdkafka) en leer los MENSAJES."""
    throttle = [0.0]

    def estadisticas(datos: str) -> None:
        for b in json.loads(datos).get("brokers", {}).values():
            throttle[0] = max(throttle[0], b.get("throttle", {}).get("max", 0))

    c = Consumer(
        {**config, "log_level": 0, "group.id": grupo, "auto.offset.reset": "earliest", "enable.auto.commit": False,
         "fetch.max.bytes": 1024 * 1024, "statistics.interval.ms": 500, "stats_cb": estadisticas}
    )  # fmt: skip
    c.subscribe([topic])
    leidos, inicio = 0, None
    fin = time.monotonic() + 60
    while leidos < MENSAJES and time.monotonic() < fin:
        m = c.poll(0.5)
        if m is not None and not m.error():
            inicio = inicio or time.monotonic()
            leidos += 1
    segundos = time.monotonic() - inicio
    c.poll(1)  # una vuelta más para recibir las últimas estadísticas
    c.close()
    assert leidos == MENSAJES
    return segundos, throttle[0]


def test_con_su_cuota_el_consumidor_va_al_ritmo_que_le_dejan(kafka, nombres, usuario_kafka, exec_kafka):
    p = Producer({**kafka["base"], "log_level": 0, "compression.type": "none"})
    for _ in range(MENSAJES):
        p.produce(nombres.movimientos, partition=0, value=os.urandom(TAMANO))  # aleatorio: no se comprime
    assert p.flush(30) == 0

    por_defecto = usuario_kafka("estadisticas")
    rapido, throttle_sin = _leer_todo(por_defecto, nombres.movimientos, nombres.grupo)

    con_cuota = usuario_kafka("estadisticas")
    usuario = con_cuota["sasl.username"]
    assert _cuota(exec_kafka, usuario, "consumer_byte_rate=262144") == f"cuota {usuario}: consumer_byte_rate=262144\n"
    try:
        lento, throttle_con = _leer_todo(con_cuota, nombres.movimientos, nombres.grupo)
    finally:
        _cuota(exec_kafka, usuario, "-consumer_byte_rate")  # la cuota no se va con el usuario: se quita aparte
    print(
        f"por defecto: {rapido:.1f} s (throttle {throttle_sin} ms); 256 KiB/s: {lento:.1f} s (throttle {throttle_con} ms)"
    )
    assert throttle_sin == 0 and throttle_con > 0
    assert lento > 6 > rapido  # 3 MiB a 256 KiB/s son ~12 s (el primer segundo va sin frenar: la ventana empieza vacía)
```

```text
$ KAFKA_EXEC="docker compose -f compose.eventos.yaml exec -T kafka" infra/kafka/cuotas.sh
cuota estadisticas: consumer_byte_rate=2097152,request_percentage=25
cuota estadisticas-b: consumer_byte_rate=2097152,request_percentage=25
cuota gastos-relay: producer_byte_rate=2097152,request_percentage=25
cuota gastos-relay-b: producer_byte_rate=2097152,request_percentage=25
cuota kafka-ui: consumer_byte_rate=524288,request_percentage=10
cuota *: consumer_byte_rate=4194304,producer_byte_rate=4194304,request_percentage=50
$ dc exec kafka kafka-configs.sh … --describe --entity-type users
Quota configs for user-principal 'kafka-ui' are consumer_byte_rate=524288.0, request_percentage=10.0
Quota configs for user-principal 'gastos-relay' are request_percentage=25.0, producer_byte_rate=2097152.0
Quota configs for user-principal 'estadisticas-b' are consumer_byte_rate=2097152.0, request_percentage=25.0
Quota configs for the default user-principal are consumer_byte_rate=4194304.0, request_percentage=50.0, producer_byte_rate=4194304.0
Quota configs for user-principal 'gastos-relay-b' are request_percentage=25.0, producer_byte_rate=2097152.0
Quota configs for user-principal 'estadisticas' are consumer_byte_rate=2097152.0, request_percentage=25.0
eventos/tests/infrastructure/kafka/test_ejercicio_121_cuotas.py::test_con_su_cuota_el_consumidor_va_al_ritmo_que_le_dejan por defecto: 0.0 s (throttle 0.0 ms); 256 KiB/s: 12.0 s (throttle 1999 ms)
======================== 1 passed, 1 warning in 21.95s =========================
```

Este test ejecuta `kafka-configs.sh` dentro del contenedor del *broker* (`docker compose exec`): dentro del Dev Container se salta siempre («sin Docker»), también con `KAFKA_EXIGIR=1`. Pasa en el CI, que sí tiene Docker.

- **0,0 s frente a 12,0 s**: 3 MiB a 256 KiB/s son unos 12 s. El primer segundo va sin frenar (la ventana empieza vacía), y el *throttle* máximo que ve librdkafka es de casi 2 s por respuesta.
- **Cada usuario y su pareja `-b`**: la cuota es por *principal*, y en una rotación el servicio cambia de usuario.
- **Una cuota por defecto (`*`)** para cualquier otro *principal*: uno nuevo, el de un test, el administrador. Generosa, pero un tope.
- **La cuota no se va con el usuario**: el test la quita aparte al terminar.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How do you secure a Kafka cluster?" (¿Cómo proteges un clúster de Kafka?)</summary>

**In English:** Three layers, and never just network isolation. Encryption and server authentication with TLS on every client listener, with clients trusting only our CA and verifying the broker's hostname. Client authentication with SASL, in my case SCRAM-SHA-512 with one user per service, so the broker only stores salted hashes. And authorization with ACLs and least privilege: the authorizer enabled, `allow.everyone.if.no.acl.found` set to false, only the producer can write to the events topics, only the consumer's principal can read them with its own consumer group, and creating topics or ACLs is reserved to an admin principal. Inter-broker and controller listeners use mTLS and only listen on loopback. Users and ACLs are provisioned declaratively from code, and attack tests run against a real broker in CI.

**En castellano:** las tres capas (cifrado, quién eres, qué puedes) con un ejemplo de cada una. Decir "nunca solo la red" y "un usuario por servicio" es lo que se espera oír.
</details>

<details>
<summary>"What's the difference between authentication and authorization in Kafka?" (Autenticación frente a autorización en Kafka)</summary>

**In English:** Authentication happens once, when the connection is opened: the SASL handshake or the client certificate turns the connection into a principal, like `User:gastos-relay`. If it fails, there's no connection. Authorization happens on every request: the authorizer checks the ACLs for that principal, resource and operation, and if nothing allows it, the request fails with an authorization error, like topic authorization failed, but the connection stays open. That has practical consequences: changing a password doesn't affect connections that are already authenticated, while removing an ACL takes effect immediately.

**En castellano:** "una vez al conectar frente a en cada petición", y la consecuencia para rotar contraseñas.
</details>

<details>
<summary>"What is SCRAM, and why doesn't the broker need to store the password?" (¿Qué es SCRAM?)</summary>

**In English:** SCRAM is a salted challenge-response SASL mechanism. The broker stores, per user, a random salt, an iteration count, and two keys derived from the password: the stored key, which is a hash of the client key, and the server key. On login, the broker sends the salt, the iterations and a nonce; the client derives the salted password with PBKDF2, computes a proof bound to both nonces, and sends only that proof. The broker can verify it with the stored key, but can't produce it, so stealing the broker's metadata doesn't let you log in as that user. The server also proves it knows the server key, so authentication is mutual. It authenticates but doesn't encrypt, so it must always run over TLS.

**En castellano:** la frase clave es que con `StoredKey` se **comprueba** la prueba pero no se **fabrica**. Y "siempre sobre TLS".
</details>

<details>
<summary>"SASL/SCRAM or mTLS for Kafka clients?" (¿SCRAM o mTLS para los clientes de Kafka?)</summary>

**In English:** Both are solid; it depends on what you already operate. mTLS needs no passwords: the principal comes from the certificate's distinguished name through mapping rules, but you need a PKI that issues and rotates client certificates automatically, otherwise rotation becomes painful. SCRAM is simpler to reason about and very common, also on Amazon MSK with Secrets Manager: a username and password per service, over TLS, with rotation through the admin API. ACLs work the same with either. In my project clients use SCRAM, and the broker uses mTLS only for its own internal listeners, because in KRaft controllers can't authenticate each other with SCRAM and the broker already has a certificate.

**En castellano:** "depende de lo que ya operes" (una PKI con rotación automática o no), y el detalle de KRaft demuestra que lo has montado.
</details>

<details>
<summary>"What are Kafka ACLs, and what does <code>allow.everyone.if.no.acl.found</code> do?" (¿Qué son las ACLs de Kafka?)</summary>

**In English:** An ACL says that a principal is allowed or denied an operation on a resource, from a host. Resources are topics, consumer groups, the cluster, transactional IDs, with a literal or prefixed name pattern; operations are things like read, write, describe, create, delete, alter. Deny wins over allow, and some operations imply others, like read implying describe. Consuming needs read on the topic and on the consumer group. `allow.everyone.if.no.acl.found` decides what happens to a resource that has no ACLs at all: with false, which is the default, only super users can use it; with true, any authenticated principal can. I keep it false and explicit, and I use literal patterns so every permission is a deliberate decision.

**En castellano:** las cuatro partes (*principal*, recurso, operación, permiso) y que consumir pide dos permisos.
</details>

<details>
<summary>"What happens if you set <code>allow.everyone.if.no.acl.found=true</code>?" (¿Y si lo pones a <code>true</code>?)</summary>

**In English:** Any resource without ACLs becomes open to every authenticated user. Topics that do have ACLs stay protected, which makes it dangerous: everything looks fine until someone creates a topic and forgets its ACLs, and then any service with credentials can read or write it. I've reproduced it: with it set to true, a user with no ACLs still couldn't write to a topic that had an ACL for another user, but could write to a new topic without any. It's sometimes used during a migration to ACLs, to avoid breaking clients, but it should never stay that way.

**En castellano:** la trampa es que **no** abre los *topics* que ya tienen ACLs, así que no se nota hasta que aparece uno sin ellas.
</details>

<details>
<summary>"Why one user per service?" (¿Por qué un usuario por servicio?)</summary>

**In English:** Least privilege and accountability. Each service gets only what it needs: the outbox relay can write the event topics and nothing else, the statistics service can read them with its own consumer group and use its own dead letter queue, and neither can create or delete topics. If one is compromised, the damage is limited to its permissions; a compromised consumer can't publish fake events. Shared credentials would also mean you can't rotate one service's password without touching all of them, and logs and quotas couldn't tell who did what. I go per logical service, not per process: the consumer, the API and the maintenance commands of the same service share an identity, and in Django only the relay process has Kafka credentials at all.

**En castellano:** "mínimo privilegio, rotar por separado y saber quién hizo qué". Y lo de que la web no tiene credenciales, así no puede saltarse el *outbox*.
</details>

<details>
<summary>"What's SASL/OAUTHBEARER, and how does the broker validate the tokens?" (¿Qué es OAUTHBEARER?)</summary>

**In English:** It's a SASL mechanism where the client authenticates with an OAuth access token instead of a password. The client gets a token, typically with client credentials, and the client library asks for it through a callback when connecting and before it expires. Since KIP-768, Kafka can validate JWTs itself: it downloads the issuer's JWKS, refreshes it periodically, and checks the signature, issuer, audience and expiry; the principal comes from a claim, usually `sub`, and ACLs apply to it as usual. The broker doesn't enforce scopes, so authorization is still the ACLs. The benefit is one identity for HTTP and Kafka and no Kafka passwords; the cost is that new connections depend on the authorization server. In Kafka 4 you also have to allow-list the JWKS URL.

**En castellano:** es el ejercicio 1. Saber que el *broker* no mira el `scope` y que hay que permitir la URL del JWKS demuestra que lo has hecho.
</details>

<details>
<summary>"How does authentication work on Amazon MSK with IAM?" (¿Cómo funciona MSK con IAM?)</summary>

**In English:** With IAM access control, clients authenticate with their AWS credentials, like an ECS task role or an EKS pod identity, by sending a SigV4-signed token over SASL. Java clients use the MSK IAM auth library, and librdkafka-based clients use a signer library that produces the token through the OAUTHBEARER callback. The important difference is that IAM also does the authorization: you write IAM policies with actions like `kafka-cluster:Connect`, `WriteData` or `ReadData` on topic and group ARNs, and Kafka ACLs don't apply to IAM principals. There are no passwords to store or rotate, which is great with per-task roles. The alternatives on MSK are SASL/SCRAM with credentials in Secrets Manager, which only supports SCRAM-SHA-512, and mTLS with AWS Private CA.

**En castellano:** "IAM autentica **y** autoriza, y las ACLs no se aplican" es lo que diferencia a quien lo conoce.
</details>

<details>
<summary>"How do you rotate a Kafka credential without downtime?" (¿Cómo rotas una credencial de Kafka sin cortes?)</summary>

**In English:** The key fact is that changing a SCRAM password doesn't drop existing connections, but new ones need the new password, so a restart at the wrong moment fails. I use two users per service with identical ACLs that alternate. Step one: create the other user with a new password while the old one still exists, and deploy the service with the new user; anything still running with the old configuration keeps working. Step two, once nothing uses the old user: delete it and its ACLs. Not earlier, because ACLs are checked on every request, so an old connection still open would suddenly fail to write. It's the same pattern as rotating signing keys or a CA: introduce the new one alongside the old, switch, then retire the old.

**En castellano:** "dos usuarios que se turnan, y borrar el viejo después" es la respuesta. El porqué del orden (las ACLs, en cada petición) es lo que convence.
</details>

<details>
<summary>"Why does the broker itself need to be a super user, and how do brokers authenticate in KRaft?" (¿Por qué el propio <i>broker</i> es <i>super user</i>?)</summary>

**In English:** In KRaft the broker registers with the controller and sends it heartbeats, and those requests go through the authorizer too. While a node is starting, before it has loaded the ACLs from the metadata log, the standard authorizer only lets super users through, so the broker's principal must be in `super.users`. To keep that safe, the broker authenticates with mTLS using its own certificate, the principal is mapped from the certificate's distinguished name, and the controller and inter-broker listeners only listen on loopback in my single-node setup, so nothing outside the container can reach them. SCRAM isn't an option between controllers, because the SCRAM credentials live in the metadata the controllers themselves serve.

**En castellano:** el *super user* que nadie quiere tener es el que más hay que cerrar: mTLS y solo *loopback*.
</details>

<details>
<summary>"How do you manage Kafka users and ACLs?" (¿Cómo gestionas los usuarios y las ACLs?)</summary>

**In English:** As code, declaratively. In my project a Python script holds a catalogue of users and their permissions, reads the current state from the broker, and applies the difference: it creates missing users and ACLs and removes extra ones, so a permission someone added by hand disappears on the next deploy, and a check mode exits non-zero if anything differs. It's idempotent, passwords never go through the command line, and the tests import the same catalogue, so the ACLs being tested are the ones being deployed. It runs in a one-off admin container on every deploy, the only client that connects as admin. In a company I'd use the same idea with Terraform or, on Kubernetes, Strimzi's `KafkaUser` and `KafkaTopic` resources.

**En castellano:** "declarativo, idempotente, y lo que sobra se borra". Y que los tests usan el mismo catálogo.
</details>

<details>
<summary>"How do you stop one client from overloading the brokers?" (¿Cómo evitas que un cliente sature el <i>broker</i>?)</summary>

**In English:** With quotas per principal: produce and fetch byte rates, and a request percentage that caps how much of the broker's network and I/O thread time a client can use. Kafka doesn't reject a client that exceeds its quota; it throttles it by delaying responses, and the client backs off for the throttle time, so it slows down without errors. I set quotas for each service user, a default quota for any other principal, and I'd alert on throttling. In my project a statistics rebuild that rereads compacted topics from the beginning is the heaviest reader, and with its quota it takes longer but the relay and everything else keep their share of the broker.

**En castellano:** "frena, no rechaza" es la frase. El ejemplo de la reconstrucción le da contexto.
</details>
