# 120 · Microservicios (III): mTLS con una CA interna, y un secreto por servicio

> **Parte 9 · Microservicios.** Se lee después del 119. El §0 del 118 es el mapa de la Parte; este módulo desarrolla su capa de **identidad en el transporte** (la fila "mTLS" de "Cómo se autentican los servicios entre sí") y el límite que el mapa dejó apuntado: **todos los contenedores de la EC2 comparten el rol de la máquina**.
>
> **Objetivo:** que las dos llamadas entre servicios de Gastos (Django → maquetador por gRPC y Django → estadísticas por REST) vayan **cifradas** y que **los dos extremos se identifiquen en la conexión**, con ***mutual TLS*** (mTLS) y una **CA (*certificate authority*) interna** propia. Un *script* de Python con `cryptography` (`infra/ca/crear.py`) crea la CA (EC P-256, 5 años) y un certificado por servicio (90 días, SAN —*Subject Alternative Name*— con su nombre en la red de Docker, EKU —*Extended Key Usage*— `clientAuth` para quien llama y `serverAuth` para quien recibe). El maquetador exige certificado de cliente en el *handshake* y, después, que sea el de un cliente permitido; Django presenta el de `gastos-backend`, comprueba el del servidor y manda su JWT del 119 como ***call credentials***, que gRPC solo envía por un canal seguro. Los *endpoints* internos de estadísticas pasan a un **listener propio** con mTLS (`python -m estadisticas.interno`). La clave de la CA **no vive en la máquina**: está cifrada con SOPS y solo se descifra en tu Mac. Los secretos se separan **por servicio** (SOPS → SSM `/gastos/<entorno>/<servicio>/` → un `.env` por servicio), una métrica cuenta los días que le quedan a cada certificado y una alerta avisa a 14. Con todo eso, las dos llamadas entran por fin en producción.
>
> **El código de referencia** está en los *commits* `120` (`0f46a4e`) y `120 ejercicios` (`3b79172`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* se generan sobre ese repo, que también tiene las Partes 7 y 8 (de ahí, en el contexto, `worker-asistente` en `SERVICIOS` de `infra/desplegar.sh`, `ASISTENTE_TOKENS_POR_VUELTA` en `config/settings/test.py` y `GROQ_API_KEY` en `backend/.env.example`) y los ejercicios de los módulos anteriores: si no hiciste alguno, alguna línea de contexto no estará en tu archivo (por ejemplo, `TICKETS_LAMBDA_AUTENTICACION == "oauth"`, del ejercicio 3 del 119). Lo que añades son las líneas con `+`.
>
> **Módulos que se aplican:** 64 (Docker), 66 (CI), 68 (la EC2 con IMDSv2 y el *hop limit*), 84 (OpenTelemetry, métricas y alertas de Grafana, `METRICAS_GLOBALES`), 85 y 89 (el servicio de estadísticas), 86 (SOPS, SSM, Terraform, `desplegar-desde-ssm.sh` y el *runbook*), 86b (la Lambda de los tickets y sus secretos), 90 (el *authorization server*), 118 (el maquetador, gRPC, la salud y los canales después del *fork*) y 119 (el JWT de servicio, su validación en el maquetador y en estadísticas, y el *endpoint* interno).
>
> **Documentación oficial:** [RFC 8446: TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446) (§4.3.2 *CertificateRequest*, §4.4 autenticación, §9.1 lo obligatorio) · [RFC 5280: certificados X.509](https://www.rfc-editor.org/rfc/rfc5280) (§4.2.1.2 SKI, §4.2.1.1 AKI, §4.2.1.3 *keyUsage*, §4.2.1.6 SAN, §4.2.1.9 *basicConstraints*, §4.2.1.12 EKU) · [RFC 9525: identidad del servicio en TLS](https://www.rfc-editor.org/rfc/rfc9525) · [RFC 8705: OAuth 2.0 mTLS y *certificate-bound tokens*](https://www.rfc-editor.org/rfc/rfc8705) · [RFC 9440: la cabecera `Client-Cert`](https://www.rfc-editor.org/rfc/rfc9440) · [`cryptography`: X.509](https://cryptography.io/en/latest/x509/) · [Python: `ssl`](https://docs.python.org/3/library/ssl.html) (`VERIFY_X509_STRICT`) · [gRPC: *authentication*](https://grpc.io/docs/guides/auth/) y [gRPC Python: `ssl_server_credentials`, `metadata_call_credentials`](https://grpc.github.io/grpc/python/grpc.html) · [ASGI: extensión TLS](https://asgi.readthedocs.io/en/latest/specs/tls.html) · [uvicorn: HTTPS](https://www.uvicorn.org/settings/#https) · [HTTPX: SSL](https://www.python-httpx.org/advanced/ssl/) · [Docker Compose: `secrets`](https://docs.docker.com/reference/compose-file/secrets/) · [AWS: SSM Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html) · [AWS: IMDS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html) · [Docker: `DOCKER-USER`](https://docs.docker.com/engine/network/packet-filtering-firewalls/) · [AWS Private CA: precios](https://aws.amazon.com/private-ca/pricing/) · [SPIFFE](https://spiffe.io/docs/latest/spiffe-about/overview/) · [Istio: *mutual TLS*](https://istio.io/latest/docs/concepts/security/#mutual-tls-authentication) · [CA/Browser Forum: *ballot* SC-081v3](https://cabforum.org/2025/04/11/ballot-sc081v3-introduce-schedule-of-reducing-validity-and-data-reuse-periods/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos quince minutos: es la respuesta a "*What's mTLS and why would you use it between services if you already have JWTs?*" y a "*Where do you keep your secrets, and how do you keep one service from reading another's?*", dos preguntas que salen en cuanto se habla de microservicios en una entrevista.

### El problema, con un ejemplo que ya conoces

Desde el 119, cada llamada de Django al maquetador lleva un JWT de servicio: el maquetador sabe **quién llama** y **qué puede hacer**. Pero ese JWT y los datos del informe (los gastos de un hogar, por categoría y por día) viajan **en claro** por la red interna de Docker, y quedan tres huecos que el *token* no tapa:

- **Quien pueda leer el tráfico se lleva el *token* y los datos.** En una red *bridge* de Docker, un contenedor con `NET_RAW` (una de las *capabilities* que Docker da por defecto) puede hacerse pasar por otro en la red (*ARP spoofing*) y ver lo que pasa. El JWT caduca en cinco minutos, pero los datos del informe no caducan.
- **Django no sabe con quién habla.** El JWT protege al **servidor** (el maquetador comprueba quién llama), no al **cliente**. Si otro contenedor consigue responder en `maquetador:50051`, Django le manda el *token* y los datos del hogar sin pestañear.
- **Cualquiera que llegue a la red puede intentarlo.** El maquetador recibe la llamada, lee la *metadata* y solo entonces rechaza el *token*. La conexión ya existe: cualquier fallo en ese código está expuesto a todos los contenedores de la red.

Por eso el 119 dejó las dos llamadas fuera de producción (`prod.py` las prohibía). Y hay un cuarto problema, el de los secretos: hasta ahora había **un único `.env`** con todo lo de Django, y cada servicio nuevo trae los suyos (sus certificados, sus claves). Un contenedor comprometido no debería poder leer los secretos de los demás.

Cada pieza de este módulo responde a una pregunta:

- **¿Cómo se cifra el canal y se sabe quién está al otro lado?** Con **TLS**: el servidor presenta un certificado y el cliente lo comprueba (§3, §4).
- **¿Y cómo sabe el servidor quién se conecta?** Con **mTLS**: el cliente también presenta el suyo, y el *handshake* no termina sin él (§3, §5).
- **¿Quién firma esos certificados?** Una **CA interna**, creada con un *script* de Python (§2).
- **¿Cómo se distingue a `gastos-backend` de otro servicio con un certificado de la misma CA?** Por el **SAN** del certificado y su **EKU** (§2, §3.3, §5.4).
- **¿Qué pasa cuando caducan?** Duran **90 días**; se rotan volviendo a emitir y desplegando, y una **alerta avisa a 14** (§8, §9).
- **¿Dónde vive la clave de la CA?** Cifrada con SOPS, y solo se descifra en tu Mac (§2, §8).
- **¿Cómo recibe cada contenedor solo sus secretos?** **SOPS → SSM por servicio → un `.env` por servicio** (§8).

### TLS y mTLS: qué autentica cada uno

Ya usas TLS todos los días: el navegador abre `https://gastos.tudominio.com`, Caddy presenta un certificado de Let's Encrypt para ese nombre y el navegador lo comprueba. El canal va cifrado y **el navegador sabe que habla con Gastos**. Pero Gastos no sabe quién es el navegador: para eso está el JWT de la SPA. Eso es TLS "de servidor", el normal.

En **mTLS** (*mutual TLS*), el servidor además **pide un certificado al cliente** (`CertificateRequest`) y lo comprueba igual. Al terminar el *handshake*, **los dos lados saben quién es el otro**, antes de que viaje un solo byte de la aplicación.

| | TLS (de servidor) | **mTLS** |
|---|---|---|
| Quién presenta certificado | Solo el servidor | **Los dos** |
| Qué sabe el cliente | Que habla con quien dice el certificado del servidor | Lo mismo |
| Qué sabe el servidor | Nada del cliente (lo dirá la aplicación: un JWT, una *cookie*) | **Qué certificado tiene el cliente**, firmado por una CA en la que confía |
| Sin el certificado que toca | El cliente no se conecta a un impostor | Además, **el servidor no acepta la conexión** |
| Dónde se usa | La web pública (Caddy y el navegador) | Entre servicios propios, con una CA propia |
| En Gastos | Navegador → Caddy (86) | Django → maquetador y Django → estadísticas (este módulo) |

Un certificado es un documento firmado que dice **"esta clave pública es de este nombre, hasta esta fecha, para estos usos"**. Presentarlo no basta: en el *handshake*, cada lado firma con **su clave privada** (`CertificateVerify`) y el otro comprueba esa firma con la clave pública del certificado. Así, **un certificado robado sin su clave no sirve de nada**: es público por diseño.

### La idea en una imagen: el *handshake* de mTLS

![Secuencia del handshake de TLS 1.3 con certificado de cliente: Django manda ClientHello; el maquetador responde con su certificado, CertificateRequest, CertificateVerify y Finished; Django comprueba su certificado (CA, vigencia, SAN maquetador, serverAuth) y, si no vale, no manda nada; Django manda el certificado de gastos-backend con su CertificateVerify; el maquetador lo comprueba (CA, vigencia, clientAuth) y el interceptor CertificadoDeCliente mira que el SAN sea gastos-backend; después viaja la llamada con el JWT como call credentials](img/120-handshake.svg)

- **La CA no participa.** Firmó los certificados el día que se emitieron y ya no está: cada lado tiene el certificado de la CA (`ca.crt`) y comprueba la firma en local. Por eso la clave de la CA puede (y debe) vivir lejos de la máquina.
- **El cliente comprueba primero** (paso 3). Si el certificado del servidor no es de nuestra CA, ha caducado o no es para el nombre al que llama (`maquetador`), **Django no manda nada**: ni el *token* ni los datos. Es lo que el JWT no podía dar.
- **El servidor comprueba después** (paso 5). En TLS 1.3, el certificado del cliente va **cifrado** y llega al final; si no vale, el servidor corta la conexión. El porqué queda en **su** *log*.
- **"De nuestra CA" no dice "es `gastos-backend`".** La CA firma los certificados de todos los servicios. Mirar **cuál** es (el SAN) lo hace la aplicación (paso 6): el *interceptor* `CertificadoDeCliente` en el maquetador y la dependencia `cliente_con_certificado` en estadísticas.
- **El JWT sigue viajando** (paso 7), ahora dentro del canal cifrado. Son **dos capas**: el certificado dice quién se conecta; el *token*, quién llama, para qué servicio y con qué permiso.

Una analogía: en un edificio de oficinas, la **tarjeta de empleado** la emite recursos humanos (la CA). En la puerta de la sala de máquinas, el vigilante mira tu tarjeta y tú miras la suya (mTLS): los dos llevan el holograma de la empresa. Pero que seas empleado no te deja entrar a cualquier sala: el vigilante comprueba **tu nombre** en su lista (el SAN), y además pides la **orden de trabajo** del día (el JWT, con su `scope` y su caducidad).

### La CA, la cadena de confianza y lo que lleva un certificado

Una **CA** es, en el fondo, **una pareja de claves y un certificado firmado por ella misma** (autofirmado). Con su clave privada firma los certificados de los servicios. **Confiar en una CA** es tener su certificado en la lista de "CA en las que confío" (el *trust store*; aquí, el archivo `ca.crt` de cada servicio). La **cadena de confianza** (*chain of trust*) va del certificado del servicio (el *leaf*) a la CA que lo firmó (la raíz, o *root*), a veces con CA intermedias en medio.

En Gastos, la raíz firma directamente los certificados de los servicios, y lleva `path_length=0`: **no puede crear CA intermedias**. En una empresa es habitual una raíz guardada sin conexión (*offline root*) que solo firma una intermedia, y la intermedia firma el día a día: si la intermedia se ve comprometida, se cambia sin tocar la raíz que tiene todo el mundo.

Lo que lleva cada certificado de `infra/ca/crear.py`, y por qué:

| Campo | En la CA | En un servicio | Para qué |
|---|---|---|---|
| *Subject* (CN, *Common Name*) | `Gastos CA interna (produccion)` | `gastos-backend`, `maquetador`, `estadisticas-interno` | El nombre, para las personas y los *logs* |
| **SAN** (*Subject Alternative Name*) | — | DNS = su nombre en la red de Docker (`maquetador`); en desarrollo, también `localhost` y `127.0.0.1` | **Lo que se comprueba**: el cliente mira que el SAN sea el host al que llama (RFC 9525; el CN ya no cuenta), y el servidor mira el SAN del cliente para saber quién es |
| **EKU** (*Extended Key Usage*) | — | `clientAuth` para `gastos-backend`; `serverAuth` para el maquetador y estadísticas | Para qué vale: un certificado solo `serverAuth` **no vale como cliente** |
| *Key Usage* | `keyCertSign`, `cRLSign` (crítica) | `digitalSignature` (crítica) | La CA solo firma certificados; el servicio solo firma el *handshake* |
| *Basic Constraints* | `ca=True`, `path_length=0` (crítica) | `ca=False` (crítica) | Un servicio no puede firmar certificados aunque quiera |
| Validez | 5 años | **90 días** (y nunca más que la CA) | Lo corto limita el daño de una clave robada |
| SKI / AKI (*Subject* / *Authority Key Identifier*) | SKI (la huella de su clave) | SKI y AKI (la huella de la clave de la CA que lo firmó) | Encontrar en la cadena qué CA firmó qué; con dos CA durante una rotación, imprescindible |
| *Serial* | aleatorio | aleatorio, uno por emisión | Identificar cada certificado |

**El EKU es lo que impide un uso cruzado.** Si el maquetador cae en manos de un atacante, su certificado y su clave le permiten **ser** el maquetador, pero no **llamar** a estadísticas como cliente: su certificado solo dice `serverAuth`, y el *handshake* lo rechaza (el test "el-del-servidor", §3.7 y §5.6).

🔎 **Comprobado: Python 3.13 verifica en modo estricto.** Desde 3.13, `ssl.create_default_context()` activa `VERIFY_X509_STRICT`, que exige lo que RFC 5280 pide y muchas CA caseras se saltan: `keyUsage` en la CA y AKI en los certificados que firma. Sin ellos, **el certificado bueno también falla** (el Pruébalo lo enseña con un cambio de cinco líneas). `crear.py` los pone siempre.

### Por qué EC P-256

| | **EC P-256** (ECDSA) | RSA 2048 | RSA 3072 |
|---|---|---|---|
| Seguridad (bits equivalentes) | **~128** | ~112 | ~128 |
| La clave privada, en PEM (*Privacy-Enhanced Mail*, el formato de texto) | **241 bytes** | 1.704 bytes | 2.484 bytes |
| Un certificado de servicio de Gastos, en PEM | **733-786 bytes** | — | — |
| Firmar el *handshake* | Más rápido | Más lento | Bastante más lento |
| Quién la admite | Todos: TLS 1.3 la hace **obligatoria** (RFC 8446 §9.1) | Todos | Todos |

Las cifras de tamaño son las de `crear.py` medidas en este equipo. Con P-256, la misma seguridad que RSA de 3072 bits en una clave diez veces más pequeña: el certificado, la clave y la CA caben de sobra en un parámetro estándar de SSM (4 KB), y gRPC (BoringSSL), Python (OpenSSL) y httpx la entienden. RSA solo haría falta para un cliente antiguo sin ECDSA, y entre servicios propios no lo hay.

### 90 días, y cómo se rota

Gastos no publica listas de revocación (CRL) ni tiene un servicio OCSP (*Online Certificate Status Protocol*): **un certificado emitido vale hasta que caduca**. Una clave robada sirve, como mucho, hasta esa fecha. De ahí los **90 días** (lo que ha usado Let's Encrypt toda la vida, y la dirección en la que va todo: el *ballot* SC-081v3 del CA/Browser Forum baja el máximo de los certificados públicos a 200 días desde marzo de 2026, 100 en 2027 y 47 en 2029).

Rotar es **volver a emitir y desplegar**:

1. `infra/aws/subir-certificados.sh <entorno>` emite certificados **con claves nuevas** para todos y los sube a SSM.
2. El despliegue escribe cada uno en `tls/<servicio>/` y pone su **huella** (`TLS_HUELLA`) en el `.env` de ese servicio. Como el `.env` cambia, `docker compose up -d` **recrea** ese contenedor, que lee el certificado al arrancar.
3. Mientras tanto, un proceso con el certificado viejo y otro con el nuevo **se entienden**: los dos son de la misma CA.

Y para no depender de acordarse: los tres servicios exportan la métrica `gastos.tls.dias_restantes` y Grafana avisa **por debajo de 14 días** (§9). La CA dura 5 años; cambiarla sin cortes (las dos CA en el `ca.crt` durante un tiempo) es el ejercicio 2.

### Dónde vive la clave de la CA

Quien tenga la clave de la CA puede emitir un certificado `gastos-backend` y **ser** Django ante el maquetador. Es el secreto más valioso del módulo:

| Dónde | Quién podría emitir certificados | En Gastos |
|---|---|---|
| En la EC2 | Cualquiera que entre en la máquina (o en un contenedor con acceso a ese archivo) | **No** |
| En SSM | Cualquier contenedor de la EC2, con el rol de la máquina (lo explica "Secretos por servicio", más abajo) | **No** |
| **Cifrada con SOPS, descifrada solo en tu Mac** hacia la entrada estándar del *script* | Quien tenga tu clave de age | **Sí**: `infra/secretos/ca-<entorno>.key`, con una regla de `.sops.yaml` que solo te incluye a ti |
| En un HSM (*hardware security module*) o un servicio como AWS Private CA | Quien tenga permiso de IAM para pedir certificados: la clave **nunca sale** del hardware | Lo que haría una empresa |

La EC2 recibe el certificado de la CA (público) y el certificado y la clave **de cada servicio**, nunca la clave de la CA. Quien entre en la máquina puede usar los certificados que hay (hasta que caduquen), pero no fabricar otros.

### Pruébalo: un servidor que pide certificado

Un servidor TLS que exige certificado de cliente de **nuestra** CA, y tres clientes: sin certificado, con uno de **otra CA** (con el mismo nombre, `gastos-backend`) y con el bueno. Todo con la biblioteca estándar de Python y `cryptography`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/120-mtls/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto: `uv run --with` instala `cryptography` solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00). Hace falta Python 3.13 o posterior (el modo estricto del cambio pequeño de abajo llega en 3.13).

```bash
uv run --no-project --python 3.13 --with cryptography python pruebalo.py
```

```python
# Pruébalo del módulo 120: un servidor TLS que PIDE certificado de cliente, y tres clientes.
#   uv run --no-project --python 3.13 --with cryptography python pruebalo.py
import datetime as dt
import socket
import ssl
import tempfile
import queue
import threading
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID as EKU, NameOID

dir_ = Path(tempfile.mkdtemp())
ahora = dt.datetime.now(dt.UTC)


def certificado(cn, firmante=None, *, ca=False, uso=None, dns=None):
    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    c = (x509.CertificateBuilder().subject_name(nombre).public_key(clave.public_key())
         .issuer_name(firmante[0].subject if firmante else nombre).serial_number(x509.random_serial_number())
         .not_valid_before(ahora - dt.timedelta(minutes=5)).not_valid_after(ahora + dt.timedelta(days=90))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(clave.public_key()), critical=False))
    # Python 3.13 verifica en modo estricto (VERIFY_X509_STRICT): la CA, con keyUsage; los demás, con AKI
    if ca:
        c = c.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    else:
        c = c.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(firmante[1].public_key()), critical=False)
    if uso:
        c = c.add_extension(x509.ExtendedKeyUsage([uso]), critical=False)
    if dns:
        c = c.add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), critical=False)
    c = c.sign(firmante[1] if firmante else clave, hashes.SHA256())
    return c, clave


def guardar(nombre, c, k):
    (dir_ / f"{nombre}.crt").write_bytes(c.public_bytes(serialization.Encoding.PEM))
    (dir_ / f"{nombre}.key").write_bytes(
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


ca = certificado("CA interna", ca=True)
guardar("ca", *ca)
guardar("servidor", *certificado("maquetador", ca, uso=EKU.SERVER_AUTH, dns="localhost"))
guardar("bueno", *certificado("gastos-backend", ca, uso=EKU.CLIENT_AUTH))
otra = certificado("Otra CA", ca=True)
guardar("impostor", *certificado("gastos-backend", otra, uso=EKU.CLIENT_AUTH))  # mismo nombre, otra CA

# El servidor: CERT_REQUIRED = sin un certificado de NUESTRA CA, no hay conexión
servidor = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=dir_ / "ca.crt")
servidor.verify_mode = ssl.CERT_REQUIRED
servidor.load_cert_chain(dir_ / "servidor.crt", dir_ / "servidor.key")
escucha = socket.create_server(("127.0.0.1", 0))
lo_que_ve = queue.Queue()
puerto = escucha.getsockname()[1]


def atender():
    while True:
        conexion, _ = escucha.accept()
        try:
            with servidor.wrap_socket(conexion, server_side=True) as tls:
                quien = dict(x[0] for x in tls.getpeercert()["subject"])["commonName"]
                tls.sendall(f"hola, {quien}".encode())
                lo_que_ve.put(f"conectado: {quien}")
        except ssl.SSLError as e:
            lo_que_ve.put(e.reason)


threading.Thread(target=atender, daemon=True).start()

for nombre, cert in [("sin certificado", None), ("de otra CA", "impostor"), ("el bueno", "bueno")]:
    cliente = ssl.create_default_context(cafile=dir_ / "ca.crt")  # el cliente también comprueba al servidor
    if cert:
        cliente.load_cert_chain(dir_ / f"{cert}.crt", dir_ / f"{cert}.key")
    try:
        with cliente.wrap_socket(socket.create_connection(("127.0.0.1", puerto)), server_hostname="localhost") as tls:
            respuesta = tls.recv(100).decode() or "(cerrada)"
    except (ssl.SSLError, ConnectionError) as e:
        respuesta = f"{type(e).__name__}: {getattr(e, 'reason', None) or e}"
    print(f"{nombre:16} cliente: {respuesta:45} servidor: {lo_que_ve.get(timeout=5)}")
```

```text
sin certificado  cliente: SSLError: TLSV13_ALERT_CERTIFICATE_REQUIRED   servidor: PEER_DID_NOT_RETURN_A_CERTIFICATE
de otra CA       cliente: SSLError: TLSV1_ALERT_UNKNOWN_CA              servidor: CERTIFICATE_VERIFY_FAILED
el bueno         cliente: hola, gastos-backend                          servidor: conectado: gastos-backend
```

Ahora el cambio pequeño: copia el archivo como `pruebalo_sin_extensiones.py` y **quita el `keyUsage` de la CA y el AKI de los demás** (las cinco líneas del *diff*):

```diff
--- pruebalo.py
+++ pruebalo_sin_extensiones.py
@@ -25,11 +25,6 @@
          .not_valid_before(ahora - dt.timedelta(minutes=5)).not_valid_after(ahora + dt.timedelta(days=90))
          .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(clave.public_key()), critical=False))
-    # Python 3.13 verifica en modo estricto (VERIFY_X509_STRICT): la CA, con keyUsage; los demás, con AKI
-    if ca:
-        c = c.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
-    else:
-        c = c.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(firmante[1].public_key()), critical=False)
     if uso:
         c = c.add_extension(x509.ExtendedKeyUsage([uso]), critical=False)
     if dns:
```

```text
sin certificado  cliente: SSLCertVerificationError: CERTIFICATE_VERIFY_FAILED servidor: SSLV3_ALERT_CERTIFICATE_UNKNOWN
de otra CA       cliente: SSLCertVerificationError: CERTIFICATE_VERIFY_FAILED servidor: SSLV3_ALERT_CERTIFICATE_UNKNOWN
el bueno         cliente: SSLCertVerificationError: CERTIFICATE_VERIFY_FAILED servidor: SSLV3_ALERT_CERTIFICATE_UNKNOWN
```

Lo que tienes que ver:

- **Sin certificado, el *handshake* no termina.** El cliente recibe la alerta `CERTIFICATE_REQUIRED`, y el servidor dice por qué en su lado (`PEER_DID_NOT_RETURN_A_CERTIFICATE`).
- **El nombre no basta.** El impostor se llama `gastos-backend`, pero su certificado lo firmó otra CA: `UNKNOWN_CA`. Lo que da identidad es **la firma de nuestra CA**, no lo que el certificado dice de sí mismo.
- **Con el bueno, el servidor sabe quién es** (`conectado: gastos-backend`) antes de leer un solo byte de la aplicación.
- **Sin `keyUsage` ni AKI, falla hasta el bueno**, y falla **el cliente** al comprobar el certificado del servidor (con `verify_message`, Python dice `Missing Authority Key Identifier`). El servidor solo ve que el cliente le rechazó (`CERTIFICATE_UNKNOWN`). Es el modo estricto de Python 3.13: una CA hecha a mano sin esas extensiones funciona con `openssl s_client` y falla con Python.
- **Aquí el cliente ve el motivo porque lee del *socket* directamente** (`recv`): en TLS 1.3 su parte del *handshake* ya había terminado, y el rechazo del servidor le llega como una alerta al leer. Con httpx o gRPC, ese mismo rechazo se queda en "conexión cortada" o `UNAVAILABLE` (§5.5, §13.2): por eso el sitio donde mirar es el *log* del servidor.

### Identidad del canal + *token*: defensa en profundidad

![Las cuatro capas que tiene que pasar una llamada: la red (quién puede llegar), mTLS (quién se conecta y a quién), el JWT (quién llama y para qué servicio) y el scope (si puede hacer eso), con los ataques que para cada una; y el límite honesto de una sola EC2: root en el host lo tiene todo, el rol de la máquina es compartido, y si cae web solo queda aud, scope y la auditoría](img/120-capas.svg)

Cada capa responde a una pregunta distinta, y **ninguna se da por suficiente**. La tabla, ataque por ataque:

| Ataque | Lo para | Qué ve el atacante |
|---|---|---|
| Un contenedor de otra red (Caddy, la *edge*) intenta llamar al maquetador | **La red**: el maquetador solo está en la red interna, sin puerto publicado | No hay ruta |
| Un contenedor de la misma red, sin certificado (un proceso comprometido en `estadisticas-api`, que no tiene ninguno montado) | **mTLS** | El *handshake* no termina: `UNAVAILABLE`, o la conexión cortada |
| Ese mismo contenedor, con un JWT bueno robado de un *log* | **mTLS**: sin el certificado de `gastos-backend` no hay conexión donde mandarlo | Lo mismo |
| Un servicio con un certificado **válido** de nuestra CA, pero suyo (el maquetador comprometido llamando a estadísticas) | **mTLS + EKU** (su certificado es solo `serverAuth`); si fuera de cliente, **el SAN** | El *handshake* falla; con otro certificado de cliente, `PERMISSION_DENIED` / 403 |
| Un impostor del servidor (alguien que responde en `maquetador:50051`) | **mTLS en el cliente**: Django comprueba CA, vigencia y nombre | Django no le manda ni el *token* ni los datos |
| Escuchar el tráfico de la red | **TLS**: va cifrado | Bytes cifrados |
| El certificado y la clave de `gastos-backend`, sin *token* | **El JWT** (119) | `UNAUTHENTICATED` "Falta el token de servicio" |
| Un *token* de estadísticas contra el maquetador | **El `aud` del JWT** | `UNAUTHENTICATED` |
| Un *token* de `gastos-backend` para otra cosa | **El `scope`** | `PERMISSION_DENIED` / 403 |
| `web` comprometido entero (tiene certificado, clave de OAuth y *tokens*) | **Nada lo para del todo**: limitan el daño el `aud` y el `scope` (solo maquetar PDF y leer resúmenes) y la auditoría | Lo que `gastos-backend` puede hacer |

**El límite honesto: una sola EC2.** Todo Gastos corre en una máquina: el tráfico entre contenedores **nunca sale del *host***, y `root` en el *host* tiene todas las claves, los certificados y los `.env`. mTLS protege de **un contenedor comprometido**, no de la máquina. En una sola EC2, la mejora real es pequeña; se hace para aprenderlo bien, y porque es exactamente lo que hay que hacer en cuanto los servicios viven en máquinas distintas (dos EC2, un clúster de Kubernetes), donde el tráfico sí cruza una red que no controlas.

### Secretos por servicio

![El camino de los secretos: en el repositorio, cifrados con SOPS, infra/secretos/<entorno>.env con prefijos por servicio y la clave de la CA aparte; en tu Mac, subir-secretos.sh reparte por prefijo y subir-certificados.sh emite con la clave de la CA por la entrada estándar; en SSM, /gastos/<e>/backend, maquetador y estadisticas; en la EC2, desplegar-desde-ssm.sh escribe un .env y un tls/ por servicio con su huella; y cada contenedor recibe solo lo suyo. Lo que no separa: el rol único de la EC2 y el hop limit 2](img/120-secretos.svg)

- **La fuente sigue siendo SOPS** (86): `infra/secretos/<entorno>.env`, cifrado y versionado. Un prefijo dice de quién es cada línea: `MAQUETADOR__…`, `ESTADISTICAS__…`, y sin prefijo, Django (así no hay que reescribir las líneas que ya tenías).
- **En SSM, un prefijo por servicio**: `/gastos/<entorno>/backend/`, `…/maquetador/`, `…/estadisticas/`. Los certificados de cada uno van en el suyo (`TLS_CA`, `TLS_CERTIFICADO`, `TLS_CLAVE`), subidos por otro *script* que los emite con la CA.
- **En la EC2, un `.env` por servicio** (`.env`, `.env.maquetador`, `.env.estadisticas`) y un directorio `tls/<servicio>/` montado de solo lectura en `/run/tls`. Cada contenedor tiene su `env_file`: **el maquetador no ve `DJANGO_SECRET_KEY`**.

**El límite: el rol de la EC2 es uno.** `desplegar-desde-ssm.sh` necesita leer los secretos de todos para repartirlos, así que el rol de la máquina lee `/gastos/<entorno>/*` entero. Y con `http_put_response_hop_limit = 2` (módulo 68), **cualquier contenedor** llega al IMDS (*Instance Metadata Service*) y obtiene ese rol. Un maquetador comprometido no tiene `DJANGO_SECRET_KEY` en su entorno, pero podría pedirla a SSM. Las salidas:

| | **Rol compartido** (Gastos) | Cortar el IMDS al contenedor (ejercicio 3) | **Rol por tarea** (empresa) |
|---|---|---|---|
| Cómo | Un rol para la EC2; todos los contenedores llegan a él | Una regla de `iptables` en `DOCKER-USER` corta el tráfico del maquetador a `169.254.169.254` | ECS *task roles*, EKS *Pod Identity* o IRSA: cada contenedor recibe credenciales de **su** rol |
| Qué lee un contenedor comprometido | Todo lo que lea el rol | Nada de AWS (si no necesitaba AWS) | Solo lo de su rol |
| Coste | Ninguno | Una regla que hay que rehacer en cada despliegue (cambia la IP) | ECS o EKS |

**Activar el maquetador en producción cuesta memoria**: con sus dos procesos de PDF maquetando a la vez, unos 300 MiB (con un límite de 512 MB), más el *listener* interno de estadísticas (límite de 192 MB), en cada entorno. Y es **una línea** de `infra/entornos/<entorno>.env`: con `INFORMES_MAQUETADOR=local`, el PDF vuelve a hacerlo Django.

### Lo que la plataforma no hace por ti

Cinco cosas de este módulo no salen "solas" con las opciones de cada biblioteca, y el código lo resuelve de una forma concreta. Conviene saber por qué:

| Lo que no hace | Por qué importa | Cómo se resuelve |
|---|---|---|
| `grpc.aio` no da el certificado del cliente en `intercept_service` | El *interceptor* tiene que saber quién se conecta | El *interceptor* **envuelve el *handler*** del método: la comprobación corre dentro, donde sí está el `context` de la conexión (§3.3) |
| El *healthcheck* de Docker no tiene certificado | Con un solo puerto mTLS, el contenedor nunca estaría `healthy` | **Un segundo puerto sin TLS, solo en *loopback***, por el que solo responde `grpc.health.v1` (§3.5) |
| uvicorn hace mTLS, pero no le dice a la aplicación **quién** se conectó (no implementa la extensión TLS de ASGI) | Estadísticas no podría comprobar el SAN | Una subclase de su protocolo HTTP que la añade (§5.3) |
| `composite_channel_credentials` ata el *token* al canal | El canal se comparte por destino; cada *adapter* tiene que mandar **su** *token* | El *token* como ***call credentials* por llamada** (§4.3) |
| Docker Compose **ignora** `uid`, `gid` y `mode` de `secrets:` con `file:` (es un *bind mount*) | Con una clave 0600, el usuario del contenedor (otro uid) no puede leerla | El directorio padre en 0700 y los archivos en 0644 (§8.4) |

### Qué cambiaría en una empresa

Gastos construye su CA con un *script* para entender cada pieza. Una empresa con decenas de servicios no lo haría a mano:

| | **Gastos**: `crear.py` + SOPS | **AWS Private CA** | **SPIFFE / SPIRE** | ***Service mesh*** (Istio, Linkerd) |
|---|---|---|---|---|
| Quién emite | Tú, desde tu Mac | Un servicio gestionado; la clave de la CA en un HSM | El servidor de SPIRE, a cada *workload* que demuestra quién es (*attestation*: su *pod*, su proceso) | El plano de control de la *mesh* |
| Identidad | El SAN DNS (`gastos-backend`) | Lo que pongas en el certificado | Un **SPIFFE ID** estándar: `spiffe://gastos.example/backend`, en un certificado (X.509-SVID) o un JWT | La *service account* de Kubernetes, como SPIFFE ID |
| Vida | 90 días | La que configures (en su modo de certificados de vida corta, 7 días como mucho) | Horas, y se renueva sola | Horas (Istio, 24 h por defecto) |
| Rotación | `subir-certificados.sh` + desplegar | API de ACM / tu automatización | Automática | Automática |
| ¿Toca el código? | Sí (este módulo) | Sí | Poco (una librería o un *sidecar*) | **No**: el *sidecar* (o el nodo, en el modo *ambient*) hace el mTLS |
| Coste | 0 $ | 400 $/mes por CA (modo general) o 50 $/mes (vida corta), más cada certificado | La infraestructura de SPIRE | La de la *mesh* (CPU y memoria de cada *sidecar*) |

Con una *mesh*, los servicios hablan en claro con su *sidecar* y es el *sidecar* el que hace mTLS con el otro: la aplicación no sabe nada de certificados. Es lo más habitual en Kubernetes. El precio es una pieza más que operar, y que el JWT (la identidad de la **aplicación**) sigue haciendo falta igual: la *mesh* da la del **transporte**.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **TLS** en las dos llamadas | El *token* y los datos del informe no viajan en claro | Quien escuche la red se los lleva |
| **`require_client_auth=True`** / **`CERT_REQUIRED`** | Sin certificado de nuestra CA no hay conexión | TLS de servidor: cualquier contenedor de la red conecta (cifrado, pero sin saber quién) |
| **El cliente comprueba al servidor** (nuestras CA, su nombre) | Django sabe con quién habla | El *token* y los datos salen hacia un impostor |
| **Solo nuestras CA** en el cliente (no las del sistema) | Un certificado público para ese nombre no vale | Un certificado de Let's Encrypt para `estadisticas-interno` pasaría |
| **Comprobar el SAN del cliente** | Saber **cuál** de los servicios de la CA se conecta | Cualquier servicio con certificado de la CA entra |
| **EKU según el papel** | El certificado de un servidor no vale como cliente | El maquetador comprometido llamaría a estadísticas con el suyo |
| ***Call credentials*** (no un *interceptor*) | gRPC se niega a mandar el *token* por un canal sin TLS | Un canal mal configurado mandaría el *token* en claro |
| **El *token* por llamada**, no en el canal | Cada *adapter* manda el suyo por un canal compartido | El *token* de uno viajaría en las llamadas del otro |
| **El JWT, además del certificado** | Quién llama, para qué servicio y con qué permiso | Con el certificado de `gastos-backend` se podría hacer todo |
| **Puerto de salud solo en *loopback*** | El *healthcheck* sin certificado, y nada más | Un puerto sin TLS abierto a la red |
| **Un *listener* aparte para lo interno** | Las rutas internas no existen en la API pública | Un error en Caddy las publicaría |
| **La extensión TLS de ASGI** (`ProtocoloConCertificado`) | Estadísticas sabe qué certificado se conectó | Con mTLS en uvicorn, pero sin saber **quién** |
| **TLS 1.3 como mínimo** | Entre servicios propios no hay clientes antiguos | Versiones y cifrados que no hacen falta |
| **CA con `keyUsage`, certificados con AKI** | Python 3.13 (`VERIFY_X509_STRICT`) los acepta | Falla hasta el certificado bueno |
| **`path_length=0` y `ca=False`** | Nadie más que la CA firma certificados | Un certificado de servicio podría firmar otros |
| **La clave de la CA en SOPS, por la entrada estándar** | Quien entra en la EC2 no puede emitir certificados | Cualquier contenedor con acceso a SSM podría ser `gastos-backend` |
| **90 días + métrica + alerta a 14** | La caducidad se ve venir | Una caducidad descubierta por un corte |
| **`TLS_HUELLA` en el `.env`** | Rotar recrea los contenedores afectados | Los procesos siguen con el certificado viejo hasta que caduca |
| **Un `.env` por servicio** | Cada contenedor ve solo sus secretos | El maquetador ve `DJANGO_SECRET_KEY` |
| **`tls/` en 0700, dentro 0644** | El contenedor lee su clave; nadie más en la máquina | Con 0600, el contenedor no puede leerla; con todo 0644, cualquier usuario del *host* |
| **`prod.py` exige el certificado** | Sin él, falla al arrancar | Falla con el primer informe, en producción |
| **El mismo `crear.py` en desarrollo, tests y producción** | Lo que se prueba es lo que se despliega | Certificados de los tests distintos de los de verdad |

### Dónde encaja en Gastos

- **Antes**: el maquetador del 118 (gRPC con `grpc.aio`, su salud, los canales creados después del *fork*); el JWT de servicio del 119, el *interceptor* `TokenDeServicio` y `AuthDeServicio`; el *endpoint* interno de estadísticas (119), que Caddy no publica; SOPS, SSM y `desplegar-desde-ssm.sh` (86); el rol de la EC2 con IMDSv2 y *hop limit* 2 (68); las métricas y alertas de Grafana (84).
- **En este módulo**: la CA (`infra/ca/crear.py`); mTLS en el maquetador (puerto TLS, interceptor del certificado, salud en *loopback*); en Django, el canal TLS y el *token* como *call credentials*, y el cliente HTTPS hacia estadísticas; el *listener* interno de estadísticas; `prod.py` y los entornos con las dos llamadas activadas; los secretos por servicio; la métrica y la alerta de caducidad; el Dev Container y el *runbook*.
- **Después**: la misma CA servirá a los *brokers*: el 121 da identidad a Kafka y el 122 a RabbitMQ, con TLS y sus certificados (cada uno añade su perfil a `crear.py`); el 123 añade las llamadas en nombre de una persona; el 124, la observabilidad entre servicios.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un atacante controla el contenedor del consumidor de estadísticas (red interna, sin certificado) y ha encontrado en un <i>log</i> un JWT de servicio de <code>gastos-backend</code> para el maquetador, aún vigente. ¿Qué pasa si lo intenta, y dónde se para?</summary>

Se para en el *handshake*: el maquetador exige un certificado de cliente de nuestra CA y él no tiene ninguno, así que la conexión ni se establece (`UNAVAILABLE` en su cliente; `PEER_DID_NOT_RETURN_A_CERTIFICATE` en el *log* del maquetador). El *token* no llega a enviarse. Sin mTLS, ese *token* le habría valido los minutos que le quedaban. Y si además tuviera un certificado válido de otro servicio de la CA, lo pararía el SAN (`PERMISSION_DENIED`).
</details>

<details>
<summary>2. ¿Por qué el certificado del maquetador lleva solo <code>serverAuth</code> y el de <code>gastos-backend</code> solo <code>clientAuth</code>?</summary>

Porque cada uno hace una sola cosa: el maquetador recibe llamadas, Django las hace. Con el EKU justo, si el maquetador se viera comprometido, su certificado le permitiría hacerse pasar por el maquetador, pero no conectarse como cliente a estadísticas: el *handshake* lo rechaza por el EKU. Y al revés: el certificado de Django no sirve para montar un servidor falso que Django mismo aceptara como maquetador (ni tiene el SAN `maquetador`).
</details>

<details>
<summary>3. Rotas los certificados de producción. Durante unos segundos, <code>web</code> tiene ya el nuevo y el maquetador todavía el viejo. ¿Se cortan las llamadas?</summary>

No. Los dos certificados los firmó la misma CA, y cada lado solo comprueba que el del otro sea de una CA de su `ca.crt`, esté vigente y tenga el nombre y el EKU que toca. El viejo sigue vigente hasta su fecha. Lo que sí cortaría es **cambiar de CA** de golpe: por eso el ejercicio 2 pone las dos CA en el `ca.crt` durante la transición.
</details>

<details>
<summary>4. Pregunta de entrevista: "If you have mTLS between services, why do you still need JWTs?"</summary>

Porque responden a preguntas distintas. mTLS identifica **la conexión**: qué *workload* hay al otro lado, y cifra el canal. El JWT identifica **la llamada**: qué cliente la hace, para qué servicio (`aud`), con qué permisos (`scope`), y caduca en minutos. Con solo mTLS, cualquier cosa que tenga el certificado puede hacerlo todo; con solo JWT, el *token* viaja por un canal que puede leerse y el cliente no sabe con quién habla. Además el JWT puede llevar a un usuario (*on-behalf-of*), y el certificado no. Las dos capas juntas son *defense in depth*.
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); la CA y sus tests (§2); el maquetador con mTLS, el *interceptor* del certificado y la salud en *loopback* (§3); Django con el canal TLS y el *token* como *call credentials* (§4); el *listener* interno de estadísticas y su cliente en Django (§5); `prod.py` y los entornos (§6); Compose en desarrollo y en producción (§7); los secretos por servicio (§8); la métrica y la alerta de caducidad (§9); el Dev Container y el CI (§10); el *runbook* (§11); los tests de ataque de un vistazo (§12); cómo arrancarlo todo, con las salidas reales (§13); lo que se comprobó (§14) y lo que cambiaría en una empresa (§15).

---
## 1. Qué se construye

```text
infra/
  ca/crear.py                                  A  la CA interna y los certificados de servicio (PEP 723: uv run)
  aws/subir-certificados.sh                    A  emitir con la clave de la CA (SOPS, por la entrada estándar) y subir a SSM
  aws/subir-secretos.sh, aws/desplegar-desde-ssm.sh   M  un prefijo de SSM y un .env por servicio
  desplegar.sh                                 M  los servicios nuevos: maquetador y estadisticas-interno
  entornos/{produccion,staging}.env            M  las dos llamadas, activadas
  secretos/plantilla.env                       M  prefijos MAQUETADOR__ y ESTADISTICAS__
  terraform/{iam,tickets}.tf, tests/plan.tftest.hcl   M  la Lambda lee /gastos/<e>/backend
  observabilidad/grafana/provisioning/alerting/reglas.yaml   M  la alerta de caducidad
.gitignore  .sops.yaml  .devcontainer/devcontainer.json  .github/workflows/{staging,produccion}.yml   M
compose.prod.yaml  compose.servicios.yaml      M  certificados montados; maquetador y estadisticas-interno en producción
docs/runbook.md                                M  los certificados de mTLS
infra/Caddyfile                                M  el comentario de los endpoints internos de estadísticas
maquetador/
  maquetador/ajustes.py, salud.py, Dockerfile, .env.example, pyproject.toml, uv.lock   M  tls_dir, clientes, el puerto de la salud
  maquetador/infrastructure/security/{tls,certificado_de_cliente}.py   A  el certificado del servidor; quién se conecta
  maquetador/infrastructure/grpc/servidor.py   M  el puerto mTLS y el de la salud
  maquetador/infrastructure/telemetry/{caducidad.py A, telemetria.py M}   la métrica
  tests/infrastructure/{conftest.py M, grpc/conftest.py A, grpc/test_mtls.py A}
  tests/infrastructure/telemetry/{__init__.py, test_caducidad.py}   A  un paquete de tests nuevo
backend/
  core/infrastructure/identidad/tls_de_servicio.py   A  el certificado de gastos-backend; fabrica.py M
  core/infrastructure/telemetry/caducidad_tls.py     A  la métrica; core/apps.py M
  core/tests/{pki,test_ca}.py                        A  la PKI de los tests y los tests del script
  core/tests/test_desplegar_desde_ssm.py             A  sin los secretos de Django en su prefijo, no se despliega
  informes/infrastructure/grpc/credenciales.py       A  el canal TLS y el token como call credentials
  informes/infrastructure/grpc/autorizacion.py       D  (el client interceptor del 118-119)
  informes/infrastructure/grpc/maquetador_grpc.py, container.py, estadisticas/estadisticas_por_http.py   M
  informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py   A  Django → estadísticas, contra HTTPS de verdad
  config/settings/{base,prod,test,lambda_}.py  .env.example   M
estadisticas/
  estadisticas/interno.py                      A  python -m estadisticas.interno: el listener con mTLS
  estadisticas/infrastructure/api/tls/{__init__.py, protocolo_con_certificado.py}   A  la extensión TLS de ASGI (un paquete nuevo)
  estadisticas/infrastructure/api/dependencies/cliente_con_certificado.py   A  quién se conecta
  estadisticas/infrastructure/metrics/caducidad.py   A
  estadisticas/{ajustes.py, infrastructure/api/app.py, infrastructure/api/v1/router.py}, pyproject.toml, uv.lock, .env.example   M
  tests/{pki.py A, infrastructure/api/v1/test_mtls.py A}
```

Lo que **no** cambia: Angular, la API pública de Django y la de estadísticas, el JWT de la SPA, el JWT de servicio y cómo se valida (119), el contrato Protobuf (`contratos/generar.sh` no genera nada distinto) y el de Pact.

## 2. La CA interna

### 2.1 `infra/ca/crear.py`

Un solo *script* para los tres usos: el certificado de desarrollo de cada servicio, los de los tests y los de producción. Solo usa `cryptography` y la biblioteca estándar, y lleva su dependencia en la cabecera (PEP 723), así que `uv run infra/ca/crear.py …` la instala en un entorno de usar y tirar: no hay que instalar `openssl`, `cfssl` ni `step-ca`.

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["cryptography>=46"]
# ///
"""infra/ca/crear.py — la CA interna de Gastos y los certificados de cada servicio (módulo 120)

Solo `cryptography` y la biblioteca estándar: ni openssl, ni cfssl, ni step-ca que instalar. `uv run` lee la cabecera
de arriba (PEP 723) y pone `cryptography` en un entorno de usar y tirar.

    uv run infra/ca/crear.py desarrollo          # Dev Container (postCreateCommand): la CA de desarrollo, si no existe,
                                                 # y certificados nuevos → infra/local/ca/ (fuera del repositorio)
    uv run infra/ca/crear.py ca --nombre "Gastos CA interna (produccion)" --salida DIR      # una vez, en tu Mac
    … | uv run infra/ca/crear.py emitir --ca-cert infra/ca/produccion.crt --ca-clave - --salida DIR
    uv run infra/ca/crear.py caducidad DIR/*/tls.crt

La clave de la CA de producción NO vive en la máquina: está cifrada con SOPS en infra/secretos/ca-<entorno>.key y solo
se descifra en tu Mac, hacia la entrada estándar de este script (`--ca-clave -`), sin tocar el disco. Lo hace
infra/aws/subir-certificados.sh, que además sube los certificados emitidos a SSM. La EC2 recibe el certificado de la CA
(público) y el certificado y la clave de cada servicio, nunca la clave de la CA: quien entre en la máquina no puede
emitir certificados nuevos.

Rotar = volver a emitir y desplegar: los certificados duran 90 días (las alertas avisan a 14) y cada emisión crea una
clave nueva. La CA dura 5 años; cambiarla sin cortes es el ejercicio 2 (dos CA en el ca.crt de confianza).

Claves EC P-256 (ECDSA con SHA-256), también la de la CA: con la misma seguridad que RSA de 3072 bits, la clave ocupa
unos 240 bytes y el certificado unos 750 (caben de sobra en un parámetro de SSM de 4 KB), la firma del handshake es más
rápida y la admiten todos los que la van a usar (gRPC con BoringSSL, Python con OpenSSL y httpx). RSA solo haría
falta para un cliente antiguo que no tuviera ECDSA.

Lo que sale, por servicio, en <salida>/<unidad>/ (el mismo reparto que en la EC2, infra/aws/desplegar-desde-ssm.sh):
    ca.crt   el certificado (o los certificados) de la CA en los que confía
    tls.crt  su certificado: 90 días, SAN DNS con su nombre en la red de Docker, EKU según lo que haga
    tls.key  su clave privada (PKCS#8, sin cifrar: la lee el proceso al arrancar)
Permisos: el directorio raíz 0700 (en el equipo, nadie más llega a las claves) y dentro 0755/0644, para que el usuario
de cada contenedor (otro uid) pueda leer la suya en el volumen de solo lectura en el que se monta.
"""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

RAIZ = Path(__file__).resolve().parents[2]
DESARROLLO = RAIZ / "infra" / "local" / "ca"  # en .gitignore
DIAS_CA = 5 * 365
DIAS_SERVICIO = 90
MARGEN_DE_RELOJ = dt.timedelta(minutes=5)  # not_valid_before un poco antes: un reloj algo atrasado no lo rechaza
ORGANIZACION = "Gastos"

SERVIDOR, CLIENTE = ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH


@dataclass(frozen=True)
class Perfil:
    """Un certificado de servicio: su identidad (CN y primer SAN), dónde se despliega y para qué vale."""

    identidad: str  # lo que comprueba quien lo recibe (el maquetador: «el cliente es gastos-backend»)
    unidad: str  # el directorio y el prefijo de SSM (/gastos/<entorno>/<unidad>/TLS_*): el servicio que lo usa
    dns: tuple[str, ...]  # los nombres con los que se le llama en la red de Docker (los comprueba el cliente)
    usos: frozenset = field(default_factory=frozenset)  # EKU: SERVIDOR (serverAuth), CLIENTE (clientAuth) o los dos


# Los servicios y lo que hace cada uno. Un certificado por servicio LÓGICO, no por proceso: web, worker, beat… son todos
# gastos-backend (la misma identidad que su cliente de OAuth, módulo 119)
SERVICIOS: dict[str, Perfil] = {
    p.identidad: p
    for p in (
        # Django solo llama (al maquetador por gRPC y a estadísticas por REST): solo clientAuth
        Perfil("gastos-backend", "backend", ("gastos-backend",), frozenset({CLIENTE})),
        # Los que reciben llamadas internas: solo serverAuth (con su certificado no pueden hacerse pasar por un cliente)
        Perfil("maquetador", "maquetador", ("maquetador",), frozenset({SERVIDOR})),
        Perfil("estadisticas-interno", "estadisticas", ("estadisticas-interno",), frozenset({SERVIDOR})),
    )
}
# En desarrollo los servicios corren también como procesos dentro de `dev`, y se les llama por localhost
LOCALES = ("localhost",)
IP_LOCAL = ipaddress.ip_address("127.0.0.1")


@dataclass(frozen=True)
class Autoridad:
    certificado: x509.Certificate
    clave: ec.EllipticCurvePrivateKey


@dataclass(frozen=True)
class Emitido:
    perfil: Perfil
    certificado: x509.Certificate
    clave: ec.EllipticCurvePrivateKey


def _ahora() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _nombre(cn: str) -> x509.Name:
    return x509.Name(
        [x509.NameAttribute(NameOID.ORGANIZATION_NAME, ORGANIZACION), x509.NameAttribute(NameOID.COMMON_NAME, cn)]
    )


def crear_ca(nombre: str, *, dias: int = DIAS_CA, ahora: dt.datetime | None = None) -> Autoridad:
    """Una CA raíz: solo firma certificados de servicio (path_length=0: no puede crear CA intermedias)."""
    ahora = ahora or _ahora()
    clave = ec.generate_private_key(ec.SECP256R1())
    publica = clave.public_key()
    certificado = (
        x509.CertificateBuilder()
        .subject_name(_nombre(nombre))
        .issuer_name(_nombre(nombre))
        .public_key(publica)
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - MARGEN_DE_RELOJ)
        .not_valid_after(ahora + dt.timedelta(days=dias))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(publica), critical=False)
        .sign(clave, hashes.SHA256())
    )
    return Autoridad(certificado, clave)


def emitir(
    ca: Autoridad,
    perfil: Perfil,
    *,
    dias: int = DIAS_SERVICIO,
    desarrollo: bool = False,
    ahora: dt.datetime | None = None,
) -> Emitido:
    """El certificado de un servicio, con una clave nueva. `desarrollo`: los servidores, más localhost y 127.0.0.1."""
    if not perfil.usos:
        raise ValueError(f"{perfil.identidad}: sin usos (serverAuth o clientAuth)")
    ahora = ahora or _ahora()
    clave = ec.generate_private_key(ec.SECP256R1())
    nombres: list[x509.GeneralName] = [x509.DNSName(d) for d in perfil.dns]
    if desarrollo and SERVIDOR in perfil.usos:
        nombres += [x509.DNSName(d) for d in LOCALES] + [x509.IPAddress(IP_LOCAL)]
    caduca = min(ahora + dt.timedelta(days=dias), ca.certificado.not_valid_after_utc)  # nunca más que la CA
    certificado = (
        x509.CertificateBuilder()
        .subject_name(_nombre(perfil.identidad))
        .issuer_name(ca.certificado.subject)
        .public_key(clave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - MARGEN_DE_RELOJ)
        .not_valid_after(caduca)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(  # ECDSA: solo firma (el handshake); nada de cifrar con la clave
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage(sorted(perfil.usos, key=lambda o: o.dotted_string)), critical=False)
        .add_extension(x509.SubjectAlternativeName(nombres), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(clave.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.certificado.public_key()), critical=False)
        .sign(ca.clave, hashes.SHA256())
    )
    return Emitido(perfil, certificado, clave)


# ── PEM y archivos ──
def pem_certificado(c: x509.Certificate) -> bytes:
    return c.public_bytes(serialization.Encoding.PEM)


def pem_clave(k: ec.EllipticCurvePrivateKey) -> bytes:
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def leer_ca(certificado: bytes, clave: bytes) -> Autoridad:
    ca = Autoridad(x509.load_pem_x509_certificate(certificado), serialization.load_pem_private_key(clave, None))
    if ca.certificado.public_key().public_numbers() != ca.clave.public_key().public_numbers():
        raise ValueError("La clave no es la del certificado de la CA")
    return ca


def _escribir(ruta: Path, contenido: bytes, modo: int) -> None:
    """Sin pasar nunca por otros permisos: el archivo nace con los suyos (y se reemplaza de golpe)."""
    temporal = ruta.with_name(f".{ruta.name}.nuevo")
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)
    with os.fdopen(fd, "wb") as f:
        f.write(contenido)
    os.chmod(temporal, modo)  # por si el umask quitó algo
    os.replace(temporal, ruta)


def _directorio(ruta: Path, modo: int) -> None:
    ruta.mkdir(parents=True, exist_ok=True)
    os.chmod(ruta, modo)


def guardar_ca(ca: Autoridad, salida: Path) -> None:
    """ca.crt y ca.key en `salida` (0700). No sobrescribe: una CA nueva invalida todos los certificados emitidos."""
    _directorio(salida, 0o700)
    if (salida / "ca.key").exists():
        raise FileExistsError(f"{salida / 'ca.key'} ya existe: una CA nueva deja sin validez todo lo emitido")
    _escribir(salida / "ca.key", pem_clave(ca.clave), 0o600)
    _escribir(salida / "ca.crt", pem_certificado(ca.certificado), 0o644)


def guardar(emitidos: list[Emitido], confianza: bytes, salida: Path) -> list[Path]:
    """<salida>/<unidad>/{ca.crt,tls.crt,tls.key}. `confianza`: el ca.crt (una CA o varias, durante una rotación)."""
    _directorio(salida, 0o700)
    escritos = []
    for e in emitidos:
        d = salida / e.perfil.unidad
        _directorio(d, 0o755)
        _escribir(d / "ca.crt", confianza, 0o644)
        _escribir(d / "tls.crt", pem_certificado(e.certificado), 0o644)
        _escribir(d / "tls.key", pem_clave(e.clave), 0o644)  # 0644 DENTRO de un 0700: ver la cabecera
        escritos.append(d)
    return escritos


def dias_para_caducar(certificado: x509.Certificate, ahora: dt.datetime | None = None) -> float:
    return (certificado.not_valid_after_utc - (ahora or _ahora())).total_seconds() / 86400


def perfiles(nombres: list[str] | None) -> list[Perfil]:
    if not nombres:
        return list(SERVICIOS.values())
    desconocidos = sorted(set(nombres) - SERVICIOS.keys())
    if desconocidos:
        raise SystemExit(f"Servicio desconocido: {', '.join(desconocidos)} (hay: {', '.join(SERVICIOS)})")
    return [SERVICIOS[n] for n in nombres]


# ── Órdenes ──
def _orden_desarrollo(args) -> None:
    ca_dir = DESARROLLO / "ca"
    if not (ca_dir / "ca.key").exists():
        guardar_ca(crear_ca("Gastos CA interna (desarrollo)"), ca_dir)
        print(f"CA de desarrollo nueva en {ca_dir.relative_to(RAIZ)}")
    ca = leer_ca((ca_dir / "ca.crt").read_bytes(), (ca_dir / "ca.key").read_bytes())
    emitidos = [emitir(ca, p, desarrollo=True, dias=args.dias) for p in perfiles(args.servicio)]
    for d in guardar(emitidos, (ca_dir / "ca.crt").read_bytes(), DESARROLLO):
        print(f"{d.relative_to(RAIZ)}/  {_resumen(x509.load_pem_x509_certificate((d / 'tls.crt').read_bytes()))}")


def _orden_ca(args) -> None:
    ca = crear_ca(args.nombre, dias=args.dias)
    guardar_ca(ca, Path(args.salida))
    print(f"CA nueva en {args.salida}: cifra ca.key con SOPS (infra/secretos/ca-<entorno>.key) y bórrala de aquí")


def _orden_emitir(args) -> None:
    confianza = Path(args.ca_cert).read_bytes()
    clave = sys.stdin.buffer.read() if args.ca_clave == "-" else Path(args.ca_clave).read_bytes()
    # La CA que firma es la PRIMERA del ca.crt; detrás pueden ir otras en las que también se confía (rotación)
    ca = leer_ca(confianza, clave)
    emitidos = [emitir(ca, p, dias=args.dias) for p in perfiles(args.servicio)]
    for d in guardar(emitidos, confianza, Path(args.salida)):
        print(f"{d}/  {_resumen(x509.load_pem_x509_certificate((d / 'tls.crt').read_bytes()))}")


def _orden_caducidad(args) -> int:
    peor = None
    for ruta in args.certificados:
        for c in x509.load_pem_x509_certificates(Path(ruta).read_bytes()):
            dias = dias_para_caducar(c)
            peor = dias if peor is None else min(peor, dias)
            print(f"{dias:7.1f} días  {c.subject.rfc4514_string()}  ({ruta})")
    return 1 if peor is not None and peor < args.aviso else 0


def _resumen(c: x509.Certificate) -> str:
    san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    eku = c.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    usos = "+".join(sorted({SERVIDOR: "servidor", CLIENTE: "cliente"}[u] for u in eku))
    nombres = ",".join(str(n.value) for n in san)
    return f"{c.subject.rfc4514_string()}  SAN={nombres}  {usos}  hasta {c.not_valid_after_utc:%Y-%m-%d}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="La CA interna de Gastos y los certificados de servicio (módulo 120)")
    ordenes = p.add_subparsers(dest="orden", required=True)

    d = ordenes.add_parser(
        "desarrollo", help="CA de desarrollo (si no existe) y certificados nuevos en infra/local/ca/"
    )
    d.add_argument("--servicio", action="append", help="solo estos (repetible); por defecto, todos")
    d.add_argument("--dias", type=int, default=DIAS_SERVICIO)
    d.set_defaults(funcion=_orden_desarrollo)

    c = ordenes.add_parser("ca", help="una CA raíz nueva (ca.crt y ca.key)")
    c.add_argument("--nombre", required=True)
    c.add_argument("--salida", required=True)
    c.add_argument("--dias", type=int, default=DIAS_CA)
    c.set_defaults(funcion=_orden_ca)

    e = ordenes.add_parser("emitir", help="certificados de servicio firmados por una CA que ya existe")
    e.add_argument("--ca-cert", required=True, help="el ca.crt (la primera, la que firma; detrás, otras de confianza)")
    e.add_argument("--ca-clave", required=True, help="su clave; '-' para leerla de la entrada estándar (sops decrypt)")
    e.add_argument("--salida", required=True)
    e.add_argument("--servicio", action="append", help="solo estos (repetible); por defecto, todos")
    e.add_argument("--dias", type=int, default=DIAS_SERVICIO)
    e.set_defaults(funcion=_orden_emitir)

    k = ordenes.add_parser("caducidad", help="los días que le quedan a cada certificado (1 si alguno baja del aviso)")
    k.add_argument("certificados", nargs="+")
    k.add_argument("--aviso", type=float, default=14)
    k.set_defaults(funcion=_orden_caducidad)

    args = p.parse_args(argv)
    return args.funcion(args) or 0


if __name__ == "__main__":
    sys.exit(main())
```

Lo que hay que saber leer:

- **Un certificado por servicio lógico, no por proceso.** `web`, `worker`, `beat`… son todos `gastos-backend`: la misma identidad que su cliente de OAuth del 119.
- **`Perfil` dice quién es (`identidad`, el CN y el primer SAN), dónde va (`unidad`: el directorio y el prefijo de SSM) y para qué vale (`usos`).** Sin `--servicio`, salen todos; con él (repetible), solo esos.
- **Cuatro órdenes**: `desarrollo` (la CA de desarrollo si no existe, y certificados nuevos en `infra/local/ca/`), `ca` (una CA nueva; no pisa una que ya existe), `emitir` (con `--ca-clave -`, la clave de la CA llega por la entrada estándar) y `caducidad` (sale con código 1 si alguno baja de 14 días).
- **`not_valid_before` cinco minutos antes**: una máquina con el reloj un poco atrasado no rechaza un certificado recién emitido.
- **`_escribir` crea cada archivo ya con sus permisos y lo cambia de golpe** (`os.replace`): nunca hay un instante con la clave legible por otros, ni un archivo a medias.
- **La CA que firma es la primera del `ca.crt`.** Detrás pueden ir otras en las que también se confía: es lo que permite cambiar de CA sin cortes (ejercicio 2).

Con `uv run infra/ca/crear.py desarrollo`, desde la raíz:

```text
CA de desarrollo nueva en infra/local/ca/ca
infra/local/ca/backend/  CN=gastos-backend,O=Gastos  SAN=gastos-backend  cliente  hasta 2027-02-24
infra/local/ca/maquetador/  CN=maquetador,O=Gastos  SAN=maquetador,localhost,127.0.0.1  servidor  hasta 2027-02-24
infra/local/ca/estadisticas/  CN=estadisticas-interno,O=Gastos  SAN=estadisticas-interno,localhost,127.0.0.1  servidor  hasta 2027-02-24
```

### 2.2 Fuera del repositorio: `.gitignore` y `.sops.yaml`

La CA de desarrollo y sus certificados viven en `infra/local/ca/`, que no se sube nunca:

```diff
diff --git a/.gitignore b/.gitignore
index 91a1677..af9ea1e 100644
--- a/.gitignore
+++ b/.gitignore
@@ -2,3 +2,5 @@
 .DS_Store
 .vercel
 __pycache__/
+# Módulo 120: la CA de desarrollo y sus certificados (uv run infra/ca/crear.py desarrollo): claves, nunca en el repo
+infra/local/ca/
```

La clave de la CA de cada entorno sí está en el repositorio, **cifrada** con SOPS, como los demás secretos del 86. Pero con una regla propia: **solo con tu clave de age**. La de cada entorno (la que tendría quien solo edita los secretos de *staging*) no la abre, y ni GitHub ni la EC2 tienen clave de age:

```diff
diff --git a/.sops.yaml b/.sops.yaml
index 27f237f..fadb36f 100644
--- a/.sops.yaml
+++ b/.sops.yaml
@@ -1,9 +1,13 @@
 # .sops.yaml — quién puede descifrar cada archivo de infra/secretos/ (módulo 86).
 # Cada entorno, con DOS destinatarios (recipients) de age: tú (tu clave, en tu Mac y en tu gestor de
 # contraseñas) y la clave de ESE entorno (para quien solo deba editar ese entorno: la de staging no abre producción).
+# Módulo 120: la clave de la CA interna de cada entorno (ca-<entorno>.key), con SOLO tu clave: no la sube nadie a SSM
+# ni la necesita la EC2. La descifra infra/aws/subir-certificados.sh en tu Mac para emitir los certificados.
 # Ni GitHub ni la EC2 tienen clave de age: los secretos llegan a SSM con infra/aws/subir-secretos.sh, y de ahí los
 # leen la máquina y la Lambda con su rol. Tras cambiar destinatarios: sops updatekeys <archivo>.
 creation_rules:
+  - path_regex: infra/secretos/ca-(produccion|staging)\.key$
+    age: age1TU_CLAVE_PUBLICA_PERSONAL
   - path_regex: infra/secretos/produccion\.env$
     age: >-
       age1TU_CLAVE_PUBLICA_PERSONAL,
```

El certificado de la CA (`infra/ca/<entorno>.crt`) es público: va en el repositorio tal cual. Los dos se crean la primera vez a mano, en tu Mac (§11).

### 2.3 La PKI de los tests

Los tests de los tres proyectos **cargan el mismo `crear.py`** como módulo: lo que se prueba es lo que se despliega. En Django, una PKI (*public key infrastructure*: la CA y los certificados) nueva por proceso, en un directorio temporal, como las claves RSA de `config/settings/test.py`:

```python
# backend/core/tests/pki.py
"""La PKI de los tests (módulo 120), con el MISMO script que en desarrollo y en producción: infra/ca/crear.py.

Una por proceso (cada worker de xdist, la suya), en un directorio temporal, como las claves RSA de config/settings/
test.py: la CA (con su clave, para que los tests emitan lo que necesiten) y los directorios de cada servicio, con el
mismo reparto que en la EC2 (backend/, maquetador/, estadisticas/). Los servidores, con localhost (como en desarrollo).
Un subproceso de un test usa la de su padre: VARIABLE en su entorno (entorno()).
"""

import atexit
import datetime as dt
import importlib.util
import os
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
VARIABLE = "GASTOS_PKI_DE_LOS_TESTS"


@cache
def script():
    """infra/ca/crear.py como módulo (crear_ca, emitir, guardar, SERVICIOS…)."""
    ruta = RAIZ / "infra" / "ca" / "crear.py"
    spec = importlib.util.spec_from_file_location("infra_ca_crear", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo  # dataclasses lo busca ahí
    spec.loader.exec_module(modulo)
    return modulo


@cache
def directorio() -> Path:
    if heredada := os.environ.get(VARIABLE):
        return Path(heredada)
    raiz = Path(tempfile.mkdtemp(prefix="gastos-pki-"))
    atexit.register(shutil.rmtree, raiz, ignore_errors=True)
    ca = script()
    autoridad = ca.crear_ca("Gastos CA interna (tests)")
    ca.guardar_ca(autoridad, raiz / "ca")
    emitidos = [ca.emitir(autoridad, p, desarrollo=True) for p in ca.perfiles(None)]
    ca.guardar(emitidos, ca.pem_certificado(autoridad.certificado), raiz)
    return raiz


def autoridad():
    ca = script()
    return ca.leer_ca((directorio() / "ca" / "ca.crt").read_bytes(), (directorio() / "ca" / "ca.key").read_bytes())


def emitir_en(destino: Path, identidad: str, *, de=None, desarrollo=True, caducado=False, usos=None) -> Path:
    """Un directorio de servicio más (ca.crt de la CA de los tests, tls.crt y tls.key): `de` otra CA, para un
    impostor; `caducado`, vencido hace 10 días; `usos`, otro EKU. Devuelve `destino`/<unidad>."""
    ca = script()
    base = ca.SERVICIOS.get(identidad) or ca.Perfil(identidad, identidad, (identidad,), frozenset({ca.CLIENTE}))
    perfil = ca.Perfil(base.identidad, base.unidad, base.dns, usos or base.usos)
    ahora = dt.datetime.now(dt.UTC) - dt.timedelta(days=100) if caducado else None
    emitido = ca.emitir(de or autoridad(), perfil, desarrollo=desarrollo, ahora=ahora)
    (directorio_de,) = ca.guardar([emitido], (directorio() / "ca" / "ca.crt").read_bytes(), destino)
    return directorio_de


def entorno() -> dict[str, str]:
    """El entorno de un subproceso que tiene que confiar (y ser de confianza) con la misma CA que este proceso."""
    return os.environ | {VARIABLE: str(directorio())}
```

- **Una por proceso**: cada *worker* de xdist tiene la suya, y un subproceso que lanza un test (el del *fork* de Celery, el maquetador de verdad del test de paridad) **hereda** la de su padre por la variable `GASTOS_PKI_DE_LOS_TESTS` (`entorno()`).
- **`emitir_en`** fabrica lo que piden los ataques: un certificado de otra CA (`de=`), uno caducado hace diez días o uno con otro EKU.

Y los tests del propio *script*: el perfil de la CA, cada servicio con su nombre y sus usos, los permisos, que una CA nueva no pise la que hay, que la clave sea la de la CA, que `emitir --ca-clave -` no imprima ninguna clave, que `desarrollo` conserve la CA y renueve los certificados, y que `caducidad` avise por debajo de 14 días:

> **El último test importa la métrica de §9.1** (`core/infrastructure/telemetry/caducidad_tls.py`, unas 45 líneas). Créala ya, copiándola de §9.1, o ejecuta estos tests con `-k "not metrica"` hasta llegar allí: si no, el archivo entero falla al importarse.

```python
# backend/core/tests/test_ca.py
"""infra/ca/crear.py (módulo 120): la CA interna y los certificados de servicio. Lo que se emite (claves, SAN, EKU,
vigencia, restricciones de la CA), dónde y con qué permisos, y las órdenes de la línea de comandos."""

import datetime as dt
import io
import stat
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID

from core.infrastructure.telemetry import caducidad_tls
from core.tests import pki

ca = pki.script()
AHORA = dt.datetime(2026, 11, 26, 12, tzinfo=dt.UTC)


def _ext(certificado, clase):
    return certificado.extensions.get_extension_for_class(clase)


def test_la_ca_solo_firma_certificados_finales():
    autoridad = ca.crear_ca("Gastos CA interna (produccion)", ahora=AHORA)
    c = autoridad.certificado
    assert isinstance(autoridad.clave, ec.EllipticCurvePrivateKey) and autoridad.clave.curve.name == "secp256r1"
    restricciones = _ext(c, x509.BasicConstraints)
    assert restricciones.critical and restricciones.value.ca and restricciones.value.path_length == 0
    usos = _ext(c, x509.KeyUsage).value
    assert usos.key_cert_sign and usos.crl_sign and not usos.digital_signature
    assert c.not_valid_after_utc - AHORA == dt.timedelta(days=5 * 365)
    assert c.subject == c.issuer  # raíz


@pytest.mark.parametrize(
    ("identidad", "usos", "dns"),
    [
        ("gastos-backend", {ExtendedKeyUsageOID.CLIENT_AUTH}, ["gastos-backend"]),
        ("maquetador", {ExtendedKeyUsageOID.SERVER_AUTH}, ["maquetador"]),
        ("estadisticas-interno", {ExtendedKeyUsageOID.SERVER_AUTH}, ["estadisticas-interno"]),
    ],
)
def test_cada_servicio_con_su_nombre_y_sus_usos(identidad, usos, dns):
    autoridad = ca.crear_ca("CA", ahora=AHORA)
    e = ca.emitir(autoridad, ca.SERVICIOS[identidad], ahora=AHORA)
    c = e.certificado
    assert c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value == identidad
    assert _ext(c, x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName) == dns
    assert set(_ext(c, x509.ExtendedKeyUsage).value) == usos
    assert not _ext(c, x509.BasicConstraints).value.ca and _ext(c, x509.KeyUsage).value.digital_signature
    assert c.not_valid_after_utc - AHORA == dt.timedelta(days=90)
    assert AHORA - c.not_valid_before_utc == dt.timedelta(minutes=5)  # el margen de reloj
    assert c.issuer == autoridad.certificado.subject
    assert (
        _ext(c, x509.AuthorityKeyIdentifier).value.key_identifier
        == _ext(autoridad.certificado, x509.SubjectKeyIdentifier).value.digest
    )
    c.verify_directly_issued_by(autoridad.certificado)  # la firma de la CA


def test_en_desarrollo_los_servidores_tambien_son_localhost():
    autoridad = ca.crear_ca("CA", ahora=AHORA)
    san = _ext(
        ca.emitir(autoridad, ca.SERVICIOS["maquetador"], desarrollo=True).certificado, x509.SubjectAlternativeName
    )
    assert san.value.get_values_for_type(x509.DNSName) == ["maquetador", "localhost"]
    assert [str(i) for i in san.value.get_values_for_type(x509.IPAddress)] == ["127.0.0.1"]
    cliente = ca.emitir(autoridad, ca.SERVICIOS["gastos-backend"], desarrollo=True).certificado
    assert _ext(cliente, x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName) == ["gastos-backend"]


def test_un_certificado_nunca_dura_mas_que_su_ca():
    autoridad = ca.crear_ca("CA", dias=30, ahora=AHORA)
    c = ca.emitir(autoridad, ca.SERVICIOS["maquetador"], ahora=AHORA).certificado
    assert c.not_valid_after_utc == autoridad.certificado.not_valid_after_utc


def test_cada_emision_lleva_una_clave_nueva():
    autoridad = ca.crear_ca("CA")
    una, otra = (ca.emitir(autoridad, ca.SERVICIOS["maquetador"]) for _ in range(2))
    assert una.clave.private_numbers() != otra.clave.private_numbers()


def test_los_servicios_que_se_emiten():
    todos = ["gastos-backend", "maquetador", "estadisticas-interno"]
    assert [p.identidad for p in ca.perfiles(None)] == todos
    assert [p.identidad for p in ca.perfiles(["maquetador"])] == ["maquetador"]  # --servicio: solo estos
    with pytest.raises(SystemExit, match="Servicio desconocido: otro"):
        ca.perfiles(["otro"])


def _modo(ruta: Path) -> int:
    return stat.S_IMODE(ruta.stat().st_mode)


def test_los_archivos_y_sus_permisos(tmp_path):
    autoridad = ca.crear_ca("CA")
    ca.guardar_ca(autoridad, tmp_path / "ca")
    assert (_modo(tmp_path / "ca"), _modo(tmp_path / "ca" / "ca.key"), _modo(tmp_path / "ca" / "ca.crt")) == (
        0o700,
        0o600,
        0o644,
    )
    salida = tmp_path / "tls"
    ca.guardar([ca.emitir(autoridad, p) for p in ca.perfiles(None)], ca.pem_certificado(autoridad.certificado), salida)
    assert sorted(d.name for d in salida.iterdir()) == ["backend", "estadisticas", "maquetador"]
    assert _modo(salida) == 0o700  # en el equipo, nadie más llega a las claves…
    for d in salida.iterdir():  # …y dentro, legibles para el uid del contenedor que las monta
        assert _modo(d) == 0o755 and {_modo(d / n) for n in ("ca.crt", "tls.crt", "tls.key")} == {0o644}
    assert not list(salida.rglob(".*.nuevo"))


def test_una_ca_nueva_no_pisa_la_que_hay(tmp_path):
    ca.guardar_ca(ca.crear_ca("CA"), tmp_path)
    with pytest.raises(FileExistsError, match="deja sin validez todo lo emitido"):
        ca.guardar_ca(ca.crear_ca("Otra"), tmp_path)


def test_la_clave_tiene_que_ser_la_de_la_ca():
    una, otra = ca.crear_ca("Una"), ca.crear_ca("Otra")
    with pytest.raises(ValueError, match="no es la del certificado"):
        ca.leer_ca(ca.pem_certificado(una.certificado), ca.pem_clave(otra.clave))


def test_emitir_con_la_clave_por_la_entrada_estandar(tmp_path, monkeypatch, capsys):
    """Como lo hace subir-certificados.sh: `sops decrypt … | crear.py emitir --ca-clave -` (la clave no toca el disco)."""
    autoridad = ca.crear_ca("CA de producción")
    (tmp_path / "ca.crt").write_bytes(ca.pem_certificado(autoridad.certificado))
    entrada = io.TextIOWrapper(io.BytesIO(ca.pem_clave(autoridad.clave)))
    monkeypatch.setattr("sys.stdin", entrada)

    codigo = ca.main(
        ["emitir", "--ca-cert", str(tmp_path / "ca.crt"), "--ca-clave", "-", "--salida", str(tmp_path / "out")]
    )

    assert codigo == 0 and sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "backend",
        "estadisticas",
        "maquetador",
    ]
    c = x509.load_pem_x509_certificate((tmp_path / "out" / "maquetador" / "tls.crt").read_bytes())
    assert "localhost" not in str(_ext(c, x509.SubjectAlternativeName).value)  # producción: solo su nombre
    assert "BEGIN" not in capsys.readouterr().out  # ni una clave en la salida


def test_desarrollo_conserva_la_ca_y_renueva_los_certificados(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "DESARROLLO", tmp_path / "infra" / "local" / "ca")
    monkeypatch.setattr(ca, "RAIZ", tmp_path)
    ca.main(["desarrollo"])
    primera = (tmp_path / "infra/local/ca/ca/ca.crt").read_bytes()
    clave = (tmp_path / "infra/local/ca/maquetador/tls.key").read_bytes()
    ca.main(["desarrollo"])
    assert (tmp_path / "infra/local/ca/ca/ca.crt").read_bytes() == primera
    assert (tmp_path / "infra/local/ca/maquetador/tls.key").read_bytes() != clave  # rotar = volver a ejecutar


def test_caducidad_avisa_por_debajo_de_14_dias(tmp_path, capsys):
    autoridad = ca.crear_ca("CA")
    vieja = ca.emitir(autoridad, ca.SERVICIOS["maquetador"], ahora=dt.datetime.now(dt.UTC) - dt.timedelta(days=80))
    (tmp_path / "vieja.crt").write_bytes(ca.pem_certificado(vieja.certificado))
    (tmp_path / "nueva.crt").write_bytes(
        ca.pem_certificado(ca.emitir(autoridad, ca.SERVICIOS["maquetador"]).certificado)
    )
    assert ca.main(["caducidad", str(tmp_path / "nueva.crt")]) == 0
    assert ca.main(["caducidad", str(tmp_path / "nueva.crt"), str(tmp_path / "vieja.crt")]) == 1
    assert "10.0 días  CN=maquetador,O=Gastos" in capsys.readouterr().out


def test_la_metrica_de_django_lee_su_certificado_y_su_ca():
    medidas = caducidad_tls.dias_restantes(pki.directorio() / "backend")
    assert [(a["certificado"], a["tipo"]) for _, a in medidas] == [
        ("gastos-backend", "servicio"),
        ("Gastos CA interna (tests)", "ca"),
    ]
    assert 89 < medidas[0][0] <= 90
```

## 3. El maquetador con mTLS

Al terminar esta sección, el maquetador **solo habla TLS** en su puerto, exige un certificado de cliente de nuestra CA, comprueba que sea el de un cliente permitido y sigue validando el JWT del 119. No hay un modo sin TLS: sin su certificado, no arranca.

### 3.1 Los ajustes, la imagen y el `.env.example`

Tres ajustes nuevos: `tls_dir` (sin valor por defecto: sin él, `Ajustes` no se puede crear), `clientes` (las identidades que pueden conectarse) y `direccion_salud` (el puerto de la salud, que un validador obliga a que esté en *loopback*):

```diff
diff --git a/maquetador/maquetador/ajustes.py b/maquetador/maquetador/ajustes.py
--- a/maquetador/maquetador/ajustes.py
+++ b/maquetador/maquetador/ajustes.py
@@ -1,8 +1,10 @@
 # maquetador/ajustes.py — configuración por variables de entorno MAQUETADOR_… (o un .env junto a pyproject.toml), con
-# pydantic-settings (módulos 118 y 119). Solo la leen el composition root y la infraestructura.
+# pydantic-settings (módulos 118, 119 y 120). Solo la leen el composition root y la infraestructura.
+import ipaddress
 from functools import lru_cache
+from pathlib import Path
 
-from pydantic import AnyHttpUrl
+from pydantic import AnyHttpUrl, field_validator
 from pydantic_settings import BaseSettings, SettingsConfigDict
 
 
@@ -20,6 +22,15 @@ class Ajustes(BaseSettings):
     # Dónde escucha el servidor gRPC. Por defecto, solo en este equipo; en un contenedor, 0.0.0.0:50051, y Compose lo
     # deja en una red interna sin publicar el puerto (compose.servicios.yaml)
     direccion: str = "127.0.0.1:50051"
+    # mTLS (módulo 120): el directorio con ca.crt (las CA en las que confía), tls.crt y tls.key (su certificado y su
+    # clave), como los deja infra/ca/crear.py. Sin valor por defecto: el servidor no tiene un modo sin TLS
+    tls_dir: Path
+    # Las identidades (el SAN del certificado de cliente) que pueden llamar: además del token, la conexión
+    # tiene que venir de uno de ellos. Un certificado válido de la CA pero de otro servicio, PERMISSION_DENIED
+    clientes: frozenset[str] = frozenset({"gastos-backend"})
+    # La salud, sin TLS y solo en loopback: el healthcheck de Docker (maquetador/salud.py) no tiene certificado. Por
+    # ese puerto solo responde grpc.health.v1: lo demás exige el certificado de un cliente permitido
+    direccion_salud: str = "127.0.0.1:50052"
     # Load shedding: cuántas llamadas atiende a la vez. La siguiente recibe RESOURCE_EXHAUSTED al momento, en vez de
     # esperar en una cola sin fondo hasta que venza su deadline
     concurrentes: int = 4
@@ -32,6 +43,22 @@ class Ajustes(BaseSettings):
     reflection: bool = False
     zona_horaria: str = "Europe/Madrid"  # la del «Generado el …», como TIME_ZONE de Django
 
+    @field_validator("direccion_salud")
+    @classmethod
+    def _solo_loopback(cls, valor: str) -> str:
+        host = valor.rsplit(":", 1)[0].strip("[]")
+        if host != "localhost" and not (_es_ip(host) and ipaddress.ip_address(host).is_loopback):
+            raise ValueError(f"{valor}: la salud va sin TLS, así que solo en loopback (127.0.0.1:…)")
+        return valor
+
+
+def _es_ip(host: str) -> bool:
+    try:
+        ipaddress.ip_address(host)
+    except ValueError:
+        return False
+    return True
+
 
 @lru_cache
 def ajustes() -> Ajustes:
```

```diff
diff --git a/maquetador/.env.example b/maquetador/.env.example
index ddaf771..8b8f074 100644
--- a/maquetador/.env.example
+++ b/maquetador/.env.example
@@ -1,5 +1,8 @@
 # Copia este archivo a .env (cp .env.example .env). Valores SOLO para desarrollo.
 MAQUETADOR_DIRECCION=127.0.0.1:50051
+# Módulo 120: mTLS. Su certificado y la CA de desarrollo (uv run infra/ca/crear.py desarrollo, desde la raíz; lo hace
+# el postCreateCommand del Dev Container). La salud, sin TLS en 127.0.0.1:50052 (MAQUETADOR_DIRECCION_SALUD)
+MAQUETADOR_TLS_DIR=../infra/local/ca/maquetador
 # Módulo 119: quién puede llamar, un JWT de servicio del authorization server de Django (uvicorn en el 8000). El
 # emisor es el `iss` exacto (OAUTH_ISSUER de Django); sus claves públicas, de su JWKS
 MAQUETADOR_EMISOR=http://localhost:8000/api/oauth
```

Tu `maquetador/.env` (el que copiaste del `.env.example` en el 118) necesita la misma línea: sin ella, `Ajustes` no se puede crear (`tls_dir: Field required`). Añade `MAQUETADOR_TLS_DIR=../infra/local/ca/maquetador` (relativa a `maquetador/`, desde donde se arranca).

En la imagen, `MAQUETADOR_TLS_DIR=/run/tls`, donde Compose monta el certificado:

```diff
diff --git a/maquetador/Dockerfile b/maquetador/Dockerfile
index a5700e3..8957c5a 100644
--- a/maquetador/Dockerfile
+++ b/maquetador/Dockerfile
@@ -17,13 +17,14 @@ RUN apt-get update && apt-get install -y --no-install-recommends \
     && rm -rf /var/lib/apt/lists/*
 RUN groupadd --system app && useradd --system --gid app --home /app app
 WORKDIR /app
-# XDG_CACHE_HOME: la caché de fontconfig (WeasyPrint) donde el usuario app puede escribir
+# XDG_CACHE_HOME: la caché de fontconfig (WeasyPrint) donde el usuario app puede escribir. MAQUETADOR_TLS_DIR (módulo
+# 120): su certificado, su clave y la CA, en un volumen de solo lectura (Compose); sin ellos el servicio no arranca
 ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/.cache \
-    MAQUETADOR_DIRECCION=0.0.0.0:50051
+    MAQUETADOR_DIRECCION=0.0.0.0:50051 MAQUETADOR_TLS_DIR=/run/tls
 COPY --from=builder --chown=app:app /app/.venv /app/.venv
 COPY --chown=app:app . /app
 USER app
 EXPOSE 50051
-# grpc.health.v1 del propio contenedor (maquetador/salud.py): SERVING o no
+# grpc.health.v1 del propio contenedor (maquetador/salud.py), por el puerto de la salud (127.0.0.1:50052, sin TLS)
 HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD ["python", "-m", "maquetador.salud"]
 CMD ["python", "-m", "maquetador.grpc"]
```

Y `cryptography`, para leer la fecha de caducidad de los certificados (la métrica, §9):

```diff
diff --git a/maquetador/pyproject.toml b/maquetador/pyproject.toml
index 5a2bbca..efe3924 100644
--- a/maquetador/pyproject.toml
+++ b/maquetador/pyproject.toml
@@ -5,6 +5,7 @@ description = "Maquetador de Gastos: los datos del informe mensual entran por gR
 requires-python = ">=3.13"
 dependencies = [
     "babel>=2.18.0", # números, fechas y el catálogo de traducciones (.po)
+    "cryptography>=46", # módulo 120: la caducidad de los certificados (la métrica)
     "grpcio>=1.85.4",
     "grpcio-health-checking>=1.85.4", # grpc.health.v1: lo que consultan Docker y los balanceadores
     "grpcio-reflection>=1.85.4", # grpcurl sin el .proto, solo en desarrollo
```

`uv add cryptography` (o el primer `uv run` tras editar el `pyproject.toml`) actualiza `maquetador/uv.lock`: súbelo con el cambio, porque el CI y el `Dockerfile` instalan con el *lock*.

### 3.2 `tls.py`: el certificado del servidor

```python
# maquetador/infrastructure/security/tls.py — el certificado del maquetador y las CA en las que confía (módulo 120)
#
# Los tres archivos que deja infra/ca/crear.py en el directorio de cada servicio (y desplegar-desde-ssm.sh en la EC2):
# ca.crt, tls.crt y tls.key. Se leen al arrancar: rotar es emitir otros y reiniciar (el despliegue lo hace solo).
from dataclasses import dataclass
from pathlib import Path

import grpc


@dataclass(frozen=True, slots=True)
class MaterialTls:
    ca: bytes  # una o varias CA (durante una rotación de la CA, las dos)
    certificado: bytes
    clave: bytes

    def __repr__(self) -> str:  # la clave, nunca en un log ni en un traceback
        return "MaterialTls(…)"


def leer(directorio: Path) -> MaterialTls:
    faltan = [n for n in ("ca.crt", "tls.crt", "tls.key") if not (directorio / n).is_file()]
    if faltan:
        raise FileNotFoundError(
            f"{directorio}: faltan {', '.join(faltan)} (en desarrollo: uv run infra/ca/crear.py desarrollo)"
        )
    return MaterialTls(
        (directorio / "ca.crt").read_bytes(),
        (directorio / "tls.crt").read_bytes(),
        (directorio / "tls.key").read_bytes(),
    )


def credenciales_de_servidor(m: MaterialTls) -> grpc.ServerCredentials:
    """TLS con certificado de cliente OBLIGATORIO y firmado por una de nuestras CA: sin él, el handshake ni termina
    (el cliente ve UNAVAILABLE y aquí no llega ninguna llamada). Quién es ese cliente: certificado_de_cliente.py."""
    return grpc.ssl_server_credentials([(m.clave, m.certificado)], root_certificates=m.ca, require_client_auth=True)
```

- **`require_client_auth=True`** convierte el TLS de servidor en mTLS: sin un certificado de cliente firmado por una de las CA de `root_certificates`, el *handshake* no termina, el cliente ve `UNAVAILABLE` y aquí no llega ninguna llamada.
- **`__repr__` sin la clave**: un `MaterialTls` que acabe en un *traceback* o en un *log* no enseña nada.

### 3.3 `CertificadoDeCliente`: quién se conecta

El *handshake* garantiza que el cliente tiene un certificado de **nuestra** CA, vigente y con su clave. Este *interceptor* mira **cuál**: el SAN, que gRPC da como `peer_identities()`, tiene que estar en `MAQUETADOR_CLIENTES`.

```python
# maquetador/infrastructure/security/certificado_de_cliente.py — QUIÉN se conecta: la identidad del certificado de
# cliente (módulo 120)
#
# El handshake de mTLS (tls.py) ya garantiza que el cliente tiene un certificado de NUESTRA CA, vigente y con su clave.
# Pero la CA firma los de todos los servicios: eso no dice que sea gastos-backend. Este interceptor lo mira en la
# conexión (el SAN, que gRPC da como peer_identities) y deja pasar solo a los de `permitidos`. Es la identidad de
# TRANSPORTE; el JWT (token_de_servicio.py) sigue siendo la de APLICACIÓN, con su audiencia y su scope. Hacen falta
# las dos: un contenedor de la red sin el certificado no conecta, y con un token robado pero otro certificado, tampoco.
#
# Sin certificado (solo por el puerto de la salud, en loopback y sin TLS) se responde UNAUTHENTICATED; con el de otro
# servicio, PERMISSION_DENIED. La salud queda libre en los dos puertos.
#
# El contexto de la conexión solo existe dentro del handler, así que el interceptor envuelve el del método: la
# comprobación va antes que todo lo demás, también antes que la respuesta del interceptor del token.
import logging
from collections.abc import Callable

import grpc

from maquetador.infrastructure.security.token_de_servicio import LIBRES

logger = logging.getLogger(__name__)


class CertificadoDeCliente(grpc.aio.ServerInterceptor):
    def __init__(self, permitidos: frozenset[str]):
        self.permitidos = permitidos

    async def intercept_service(self, continuation, details: grpc.HandlerCallDetails):
        handler = await continuation(details)
        if handler is None or details.method in LIBRES:
            return handler
        return _envolver(handler, lambda context: self._comprobar(context, details.method))

    def _comprobar(self, context: grpc.aio.ServicerContext, metodo: str) -> tuple[grpc.StatusCode, str] | None:
        identidades = {i.decode() for i in (context.peer_identities() or ())}
        if not identidades:
            return grpc.StatusCode.UNAUTHENTICATED, "Falta el certificado de cliente"
        if identidades.isdisjoint(self.permitidos):
            logger.warning("Certificado de %s en %s: no es un cliente permitido", sorted(identidades), metodo)
            return grpc.StatusCode.PERMISSION_DENIED, "El certificado no es de un cliente permitido"
        return None


def _envolver(handler: grpc.RpcMethodHandler, comprobar: Callable) -> grpc.RpcMethodHandler:
    """El mismo handler (mismo tipo y serialización), con `comprobar(context)` antes de la llamada. El de dentro
    puede devolver una respuesta, un iterador asíncrono (stream) o nada (el que solo aborta, del token)."""

    async def unario(peticion, context):
        if fallo := comprobar(context):
            await context.abort(*fallo)
        return await _de(handler)(peticion, context)

    async def flujo(peticion, context):
        if fallo := comprobar(context):
            await context.abort(*fallo)
        resultado = _de(handler)(peticion, context)
        if hasattr(resultado, "__aiter__"):
            async for respuesta in resultado:
                yield respuesta
        else:
            await resultado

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


def _de(handler: grpc.RpcMethodHandler):
    return handler.stream_stream or handler.stream_unary or handler.unary_stream or handler.unary_unary
```

🔎 **Por qué envuelve el *handler*.** En `grpc.aio`, `intercept_service` recibe los detalles de la llamada (método y *metadata*), pero **no el `context` de la conexión**: el certificado del cliente solo se puede leer dentro del *handler*, que es donde gRPC pasa el `context`. Por eso el *interceptor* devuelve el mismo *handler* (mismo tipo de RPC y misma serialización) **envuelto** en una función que comprueba primero. Dos consecuencias:

- **Su respuesta va antes que la del *token*.** El *interceptor* del 119 (`TokenDeServicio`) decide en `intercept_service` y, si el *token* no vale, devuelve un *handler* que solo aborta. `CertificadoDeCliente` envuelve **ese** *handler*, así que, a la hora de la llamada, el certificado se comprueba primero: un certificado de otro servicio da `PERMISSION_DENIED` aunque el *token* sea bueno (o malo).
- **Tiene que servir para los cuatro tipos de RPC** (*unary* y *streaming* en cada sentido), y el *handler* de dentro puede devolver una respuesta, un iterador asíncrono o nada (el que solo aborta). `flujo` cubre los dos casos.

Las respuestas, separadas como en el 119: **sin certificado** (solo puede pasar por el puerto de la salud, que no tiene TLS) es `UNAUTHENTICATED`; **con el de otro servicio**, `PERMISSION_DENIED` (está identificado, pero no puede). El motivo, con las identidades, al *log*.

### 3.4 El *token*, dentro del canal

El *interceptor* del 119 no cambia; solo su comentario, que ya no tiene que avisar de que el *token* viaja en claro:

```diff
diff --git a/maquetador/maquetador/infrastructure/security/token_de_servicio.py b/maquetador/maquetador/infrastructure/security/token_de_servicio.py
index 3b4d849..3c0e1b8 100644
--- a/maquetador/maquetador/infrastructure/security/token_de_servicio.py
+++ b/maquetador/maquetador/infrastructure/security/token_de_servicio.py
@@ -8,8 +8,9 @@
 # Un token que no vale es UNAUTHENTICATED (y el servicer ni se entera); no poder comprobarlo (el JWKS no se puede
 # descargar y no hay claves conocidas), UNAVAILABLE. La salud (grpc.health.v1) queda libre: la consulta Docker.
 #
-# Sin TLS, el token viaja en claro por la red interna hasta el módulo 120 (mTLS). Pero, a diferencia de un secreto
-# compartido, caduca en 5 minutos, solo vale para este servicio y dice quién llama (client_id, a los logs).
+# A diferencia de un secreto compartido, caduca en 5 minutos, solo vale para este servicio y dice quién llama
+# (client_id, a los logs). Viaja dentro del mTLS (módulo 120), que además identifica la conexión
+# (certificado_de_cliente.py): las dos capas.
 import asyncio
 import logging
 
```

### 3.5 El servidor: un puerto con mTLS y otro para la salud

> **`servidor.py` importa `caducidad`**, la métrica de §9.1 (`maquetador/maquetador/infrastructure/telemetry/caducidad.py`, unas 40 líneas). Créala ya, copiándola de §9.1, para que el servidor y los tests de esta sección arranquen; el `MeterProvider` de `telemetria.py` puede esperar a §9.1 (sin él, la métrica no se exporta, pero nada falla).

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/servidor.py b/maquetador/maquetador/infrastructure/grpc/servidor.py
index 4e00135..503dbd1 100644
--- a/maquetador/maquetador/infrastructure/grpc/servidor.py
+++ b/maquetador/maquetador/infrastructure/grpc/servidor.py
@@ -1,15 +1,20 @@
-# maquetador/infrastructure/grpc/servidor.py — el servidor gRPC (grpc.aio) y su arranque (módulo 118)
+# maquetador/infrastructure/grpc/servidor.py — el servidor gRPC (grpc.aio) y su arranque (módulos 118, 119 y 120)
 #
 # Tres servicios en el mismo puerto: el del maquetador, el de salud (grpc.health.v1: SERVING / NOT_SERVING, lo que
 # consultan el healthcheck de Docker, grpcurl o un balanceador) y, solo en desarrollo, reflection.
 #
-# Quién llama (módulo 119): un JWT de servicio en la metadata, comprobado con el JWKS del authorization server de Gastos
-# (infrastructure/security/token_de_servicio.py). Sin TLS todavía: el servicio va en una red interna de Docker y sin
-# puerto publicado, y mTLS (120) cifra el canal y autentica también la conexión.
+# Quién llama, en dos capas:
+# - la conexión (120): mTLS. El puerto solo habla TLS, y el handshake exige un certificado de cliente de nuestra CA
+#   (security/tls.py); después, que ese certificado sea de un cliente permitido (security/certificado_de_cliente.py);
+# - la llamada (119): un JWT de servicio en la metadata, comprobado con el JWKS del authorization server de Gastos
+#   (security/token_de_servicio.py), que viaja dentro del TLS.
+# Y un segundo puerto, sin TLS y solo en loopback, para el healthcheck del contenedor: por él no pasa nada más (el
+# interceptor del certificado rechaza cualquier otro método sin certificado).
 import asyncio
 import logging
 import signal
 from collections.abc import Callable
+from dataclasses import dataclass
 
 import grpc
 from grpc_health.v1 import health, health_pb2, health_pb2_grpc
@@ -21,26 +26,36 @@ from maquetador.infrastructure import container
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from maquetador.infrastructure.grpc.maquetador_servicer import MaquetadorServicer
+from maquetador.infrastructure.security import tls
+from maquetador.infrastructure.security.certificado_de_cliente import CertificadoDeCliente
 from maquetador.infrastructure.security.token_de_servicio import TokenDeServicio
 from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
-from maquetador.infrastructure.telemetry import telemetria
+from maquetador.infrastructure.telemetry import caducidad, telemetria
 
 logger = logging.getLogger(__name__)
 SERVICIO = pb.DESCRIPTOR.services_by_name["MaquetadorService"].full_name  # gastos.maquetador.v1.MaquetadorService
 PARADA = 10.0  # s: lo que se deja terminar a las llamadas en curso al parar (Docker espera 10 s antes de SIGKILL)
 
 
+@dataclass(frozen=True, slots=True)
+class Puertos:
+    servicio: int  # mTLS
+    salud: int  # sin TLS, en loopback
+
+
 def crear_servidor(
     a: Ajustes, maquetar: Callable[[], IMaquetarInformeUseCase], validador: ValidadorDeTokens | None = None
-) -> tuple[grpc.aio.Server, health.aio.HealthServicer, int]:
-    """El servidor montado y sin arrancar, con el puerto en el que escucha (con "…:0", uno libre: los tests).
-    `validador`: el de los tokens (por defecto, contra el JWKS de `a.jwks_url`; los tests pasan uno con sus claves)."""
+) -> tuple[grpc.aio.Server, health.aio.HealthServicer, Puertos]:
+    """El servidor montado y sin arrancar, con los puertos en los que escucha (con "…:0", uno libre: los tests).
+    `validador`: el de los tokens (por defecto, contra el JWKS de `a.jwks_url`; los tests pasan uno con sus claves).
+    Sin su certificado (a.tls_dir), no se monta: no hay un modo sin TLS."""
+    material = tls.leer(a.tls_dir)
     validador = validador or container.validador_de_tokens()
     servidor = grpc.aio.server(
         # Load shedding: con `concurrentes` llamadas en curso, la siguiente recibe RESOURCE_EXHAUSTED sin esperar
         maximum_concurrent_rpcs=a.concurrentes,
-        # Primero la traza (también la de una llamada rechazada) y después quién llama
-        interceptors=[*telemetria.interceptores(), TokenDeServicio(validador)],
+        # Primero la traza (también la de una llamada rechazada); después, quién se conecta y quién llama
+        interceptors=[*telemetria.interceptores(), CertificadoDeCliente(a.clientes), TokenDeServicio(validador)],
     )
     servicer = MaquetadorServicer(maquetar, tiempo_minimo=a.tiempo_minimo, trozo=a.trozo)
     pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
@@ -49,8 +64,11 @@ def crear_servidor(
     if a.reflection:
         nombres = (SERVICIO, health_pb2.DESCRIPTOR.services_by_name["Health"].full_name, reflection.SERVICE_NAME)
         reflection.enable_server_reflection(nombres, servidor)
-    puerto = servidor.add_insecure_port(a.direccion)
-    return servidor, salud, puerto
+    puertos = Puertos(
+        servicio=servidor.add_secure_port(a.direccion, tls.credenciales_de_servidor(material)),
+        salud=servidor.add_insecure_port(a.direccion_salud),  # el validador de Ajustes: solo loopback
+    )
+    return servidor, salud, puertos
 
 
 async def marcar(salud: health.aio.HealthServicer, estado) -> None:
@@ -61,10 +79,15 @@ async def marcar(salud: health.aio.HealthServicer, estado) -> None:
 async def servir(a: Ajustes) -> None:
     generador = container.generador()
     generador.calentar()  # los procesos del pool, con WeasyPrint ya importado: el primer PDF no paga el arranque
-    servidor, salud, puerto = crear_servidor(a, container.maquetar_informe)
+    servidor, salud, puertos = crear_servidor(a, container.maquetar_informe)
     await servidor.start()
     await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
-    logger.info("Maquetador escuchando en el puerto %s (reflection: %s)", puerto, a.reflection)
+    logger.info(
+        "Maquetador escuchando en el puerto %s con mTLS (salud: %s; reflection: %s)",
+        puertos.servicio,
+        puertos.salud,
+        a.reflection,
+    )
 
     parar = asyncio.Event()
     for senal in (signal.SIGTERM, signal.SIGINT):
@@ -79,5 +102,6 @@ async def servir(a: Ajustes) -> None:
 
 def main() -> None:
     logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
-    telemetria.configurar("maquetador")
+    if telemetria.configurar("maquetador"):
+        caducidad.registrar(ajustes().tls_dir)  # los días que le quedan a su certificado (alerta a 14)
     asyncio.run(servir(ajustes()))
```

- **`add_secure_port`** con las credenciales de `tls.py`: el puerto del servicio solo habla TLS. Un cliente sin TLS ni siquiera completa la conexión HTTP/2.
- **El orden de los *interceptors***: la traza (también la de una llamada rechazada), quién se conecta, quién llama.
- **`crear_servidor` devuelve `Puertos`**, los dos, para los tests (con `…:0` el sistema elige uno libre).

**Por qué un segundo puerto para la salud.** El `HEALTHCHECK` de la imagen (`python -m maquetador.salud`) no tiene certificado, y con un solo puerto mTLS el contenedor nunca estaría `healthy`. Darle un certificado al *healthcheck* sería repartir otra clave por la imagen. La solución: **un puerto sin TLS, solo en *loopback*** (`127.0.0.1:50052`; el validador de `Ajustes` rechaza `0.0.0.0`, `[::]` o un nombre que no sea `localhost`), al que solo llega el propio contenedor. Y como gRPC sirve todos los servicios en todos sus puertos, por ese puerto **solo responde `grpc.health.v1`**: cualquier otro método llega sin certificado y `CertificadoDeCliente` lo rechaza con `UNAUTHENTICATED`.

```diff
diff --git a/maquetador/maquetador/salud.py b/maquetador/maquetador/salud.py
index 5ba6d67..e2832ab 100644
--- a/maquetador/maquetador/salud.py
+++ b/maquetador/maquetador/salud.py
@@ -1,7 +1,9 @@
-# maquetador/salud.py — `python -m maquetador.salud`: el HEALTHCHECK del Dockerfile (módulo 118)
+# maquetador/salud.py — `python -m maquetador.salud`: el HEALTHCHECK del Dockerfile (módulos 118 y 120)
 #
 # Pregunta al servicio de salud de gRPC (grpc.health.v1) del propio contenedor: 0 si responde SERVING, 1 si no. El
 # grpc_health_probe oficial es otro binario que meter en la imagen; con grpcio ya instalado, son diez líneas.
+# Por el puerto de la salud (MAQUETADOR_DIRECCION_SALUD), sin TLS y en loopback: el healthcheck no tiene certificado
+# de cliente, y el puerto del servicio exige uno.
 import sys
 
 import grpc
@@ -11,8 +13,7 @@ from maquetador.ajustes import ajustes
 
 
 def main() -> int:
-    puerto = ajustes().direccion.rsplit(":", 1)[1]
-    with grpc.insecure_channel(f"127.0.0.1:{puerto}") as canal:
+    with grpc.insecure_channel(ajustes().direccion_salud) as canal:
         try:
             r = health_pb2_grpc.HealthStub(canal).Check(health_pb2.HealthCheckRequest(service=""), timeout=3)
         except grpc.RpcError as e:
```

### 3.6 `medir_carga.py`, con mTLS

El *script* del *load shedding* del 118 mide el servidor de verdad, así que también monta su TLS: una CA de usar y tirar con `crear.py`, en un directorio temporal.

```diff
diff --git a/maquetador/scripts/medir_carga.py b/maquetador/scripts/medir_carga.py
index a997a6d..fcec556 100644
--- a/maquetador/scripts/medir_carga.py
+++ b/maquetador/scripts/medir_carga.py
@@ -5,15 +5,20 @@
 
 Arranca el servidor de verdad (en un puerto libre, con el pool de procesos y WeasyPrint) y le manda `--llamadas` a la
 vez, cada una con su deadline. Cuenta qué código recibe cada una y cuánto tarda, y cuántos PDF llegó a hacer el
-servidor: un PDF terminado cuando su llamada ya ha vencido es CPU tirada.
+servidor: un PDF terminado cuando su llamada ya ha vencido es CPU tirada. Con mTLS (módulo 120), como en producción:
+una CA de usar y tirar (infra/ca/crear.py) en un directorio temporal.
 """
 
 import argparse
 import asyncio
+import importlib.util
 import statistics
+import sys
+import tempfile
 import threading
 import time
 from collections import defaultdict
+from pathlib import Path
 
 import grpc
 import jwt
@@ -37,6 +42,19 @@ _CLAIMS |= {"iat": int(time.time()), "exp": int(time.time()) + 3600, "jti": "med
 AUTORIZADO = (("authorization", "Bearer " + jwt.encode(_CLAIMS, _CLAVE, "RS256", headers={"typ": "at+jwt"})),)
 
 
+def _pki(directorio: Path) -> grpc.ChannelCredentials:
+    """El certificado del servidor en `directorio`/maquetador y las credenciales del cliente (gastos-backend)."""
+    ruta = Path(__file__).resolve().parents[2] / "infra" / "ca" / "crear.py"
+    spec = importlib.util.spec_from_file_location("infra_ca_crear", ruta)
+    ca = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
+    spec.loader.exec_module(ca)
+    autoridad = ca.crear_ca("Gastos CA (medir carga)")
+    confianza = ca.pem_certificado(autoridad.certificado)
+    ca.guardar([ca.emitir(autoridad, ca.SERVICIOS["maquetador"], desarrollo=True)], confianza, directorio)
+    cliente = ca.emitir(autoridad, ca.SERVICIOS["gastos-backend"])
+    return grpc.ssl_channel_credentials(confianza, ca.pem_clave(cliente.clave), ca.pem_certificado(cliente.certificado))
+
+
 class SuClave:
     """Las «claves del emisor» del script: la pública de su clave, sin JWKS."""
 
@@ -92,25 +110,28 @@ async def una(stub, deadline) -> tuple[str, float]:
     return codigo, time.monotonic() - inicio
 
 
-async def medir(a: argparse.Namespace) -> None:
+async def medir(a: argparse.Namespace, tls: Path) -> None:
+    credenciales = _pki(tls)
     generador = Contador(a.procesos)
     generador.calentar()
     ajustes = Ajustes(
         _env_file=None,
         direccion="127.0.0.1:0",
+        direccion_salud="127.0.0.1:0",
+        tls_dir=tls / "maquetador",
         concurrentes=a.concurrentes,
         procesos=a.procesos,
         emisor=EMISOR,
         jwks_url="http://medir-carga/jwks",  # no se pide: SuClave
     )
-    servidor, salud, puerto = crear_servidor(
+    servidor, salud, puertos = crear_servidor(
         ajustes,
         lambda: MaquetarInformeUseCase(generador=generador, reloj=RelojSistema(ajustes.zona_horaria)),
         ValidadorDeTokens(SuClave(), emisor=EMISOR, audiencia=AUDIENCIA),
     )
     await servidor.start()
     await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
-    async with grpc.aio.insecure_channel(f"127.0.0.1:{puerto}") as canal:
+    async with grpc.aio.secure_channel(f"localhost:{puertos.servicio}", credenciales) as canal:
         stub = pb_grpc.MaquetadorServiceStub(canal)
         _, solo = await una(stub, 30)  # lo que tarda uno, sin nadie más
         generador.hechos = 0
@@ -141,4 +162,5 @@ if __name__ == "__main__":
     p.add_argument("--procesos", type=int, default=2)
     p.add_argument("--llamadas", type=int, default=20)
     p.add_argument("--deadline", type=float, default=3.0)
-    asyncio.run(medir(p.parse_args()))
+    with tempfile.TemporaryDirectory() as tls:
+        asyncio.run(medir(p.parse_args(), Path(tls)))
```

### 3.7 Los tests del maquetador

La PKI de los tests, con el mismo `crear.py`, y los clientes de los ataques: sin certificado, de otra CA (con el nombre `gastos-backend`), caducado, de otro servicio y el del propio servidor (solo `serverAuth`):

```diff
diff --git a/maquetador/tests/infrastructure/conftest.py b/maquetador/tests/infrastructure/conftest.py
index f0c3779..35f9464 100644
--- a/maquetador/tests/infrastructure/conftest.py
+++ b/maquetador/tests/infrastructure/conftest.py
@@ -1,11 +1,17 @@
+import datetime as dt
+import importlib.util
 import json
+import sys
 import threading
 import time
 import uuid
+from dataclasses import dataclass
 from datetime import datetime
 from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
+from pathlib import Path
 from zoneinfo import ZoneInfo
 
+import grpc
 import jwt
 import pypdfium2 as pdfium
 import pytest
@@ -124,3 +130,66 @@ def emisor():
     e = Emisor()
     yield e
     e.servidor.shutdown()
+
+
+# ── Módulo 120: la PKI de los tests, con el MISMO script que en desarrollo y en producción (infra/ca/crear.py) ──
+def _script_de_la_ca():
+    ruta = Path(__file__).resolve().parents[3] / "infra" / "ca" / "crear.py"
+    spec = importlib.util.spec_from_file_location("infra_ca_crear", ruta)
+    modulo = importlib.util.module_from_spec(spec)
+    sys.modules[spec.name] = modulo  # dataclasses lo busca ahí
+    spec.loader.exec_module(modulo)
+    return modulo
+
+
+ca = _script_de_la_ca()
+
+
+@dataclass(frozen=True)
+class Cliente:
+    """Lo que tendría un cliente: las CA en las que confía y, si lo tiene, su certificado y su clave."""
+
+    confianza: bytes
+    certificado: bytes | None = None
+    clave: bytes | None = None
+
+    def credenciales(self) -> grpc.ChannelCredentials:
+        return grpc.ssl_channel_credentials(self.confianza, self.clave, self.certificado)
+
+
+@dataclass(frozen=True)
+class Pki:
+    directorio: Path  # <directorio>/maquetador/{ca.crt,tls.crt,tls.key}: el MAQUETADOR_TLS_DIR de los tests
+    clientes: dict[str, Cliente]
+
+    @property
+    def maquetador(self) -> Path:
+        return self.directorio / "maquetador"
+
+
+def _cliente(emitido, confianza: bytes) -> Cliente:
+    return Cliente(confianza, ca.pem_certificado(emitido.certificado), ca.pem_clave(emitido.clave))
+
+
+@pytest.fixture(scope="session")
+def pki(tmp_path_factory) -> Pki:
+    """La CA de los tests y los clientes de los ataques. El servidor, con localhost (como en desarrollo)."""
+    directorio = tmp_path_factory.mktemp("pki")
+    buena, otra = ca.crear_ca("Gastos CA interna (tests)"), ca.crear_ca("Otra CA (un atacante)")
+    confianza = ca.pem_certificado(buena.certificado)
+    servidor = ca.emitir(buena, ca.SERVICIOS["maquetador"], desarrollo=True)
+    ca.guardar([servidor], confianza, directorio)
+    backend = ca.SERVICIOS["gastos-backend"]
+    hace_cien_dias = datetime.now(dt.UTC) - dt.timedelta(days=100)
+    otro_servicio = ca.Perfil(
+        "estadisticas-consumidor", "estadisticas", ("estadisticas-consumidor",), frozenset({ca.CLIENTE})
+    )
+    clientes = {
+        "gastos-backend": _cliente(ca.emitir(buena, backend), confianza),
+        "sin-certificado": Cliente(confianza),
+        "otra-ca": _cliente(ca.emitir(otra, backend), confianza),  # mismo nombre, otra CA
+        "otro-servicio": _cliente(ca.emitir(buena, otro_servicio), confianza),  # de la CA, pero no el permitido
+        "caducado": _cliente(ca.emitir(buena, backend, ahora=hace_cien_dias), confianza),  # venció hace 10 días
+        "el-del-servidor": _cliente(servidor, confianza),  # el del maquetador: solo serverAuth
+    }
+    return Pki(directorio, clientes)
```

La *fixture* `arrancar` y la función `maquetar` pasan a su propio `conftest.py` (las usan `test_servidor.py`, `test_mtls.py` y los tests de los ejercicios): el servidor de verdad con su certificado, y `arrancar.conectar(cliente)` para abrir un canal con cualquier cliente de la PKI, o sin TLS al puerto de la salud:

```python
# maquetador/tests/infrastructure/grpc/conftest.py
"""El servidor gRPC de verdad para los tests (módulos 118-120): `arrancar` y `maquetar`."""

import grpc
import pytest
from grpc_health.v1 import health_pb2

from maquetador.ajustes import Ajustes
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.grpc.servidor import crear_servidor, marcar
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.conftest import AUTORIZADO, EMISOR, GENERADO, validador


@pytest.fixture
async def arrancar(pki):
    """await arrancar(generador, **ajustes) → un canal (con el certificado de gastos-backend) a un servidor nuevo, ya
    SERVING. `arrancar.conectar(cliente)`: otro canal al último, con otro cliente de la PKI de los tests (o `None`, sin
    TLS, al puerto de la salud). Al acabar, todo se cierra."""
    servidores, canales = [], []

    def conectar(cliente: str | None = "gastos-backend") -> grpc.aio.Channel:
        if cliente is None:
            canal = grpc.aio.insecure_channel(f"127.0.0.1:{_arrancar.puertos.salud}")
        else:  # localhost: el nombre de su certificado (SAN), que el cliente comprueba
            credenciales = pki.clientes[cliente].credenciales()
            canal = grpc.aio.secure_channel(f"localhost:{_arrancar.puertos.servicio}", credenciales)
        canales.append(canal)
        return canal

    async def _arrancar(generador, *, claves=None, **cambios):
        base = {"direccion": "127.0.0.1:0", "direccion_salud": "127.0.0.1:0", "tls_dir": pki.maquetador}
        base |= {"tiempo_minimo": 0.0, "emisor": EMISOR, "jwks_url": "http://as.test/jwks"}
        a = Ajustes(_env_file=None, **(base | cambios))
        caso_de_uso = MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO))
        servidor, salud, _arrancar.puertos = crear_servidor(a, lambda: caso_de_uso, validador(claves))
        await servidor.start()
        await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
        servidores.append(servidor)
        return conectar()

    _arrancar.conectar = conectar
    yield _arrancar
    for canal in canales:
        await canal.close()
    for servidor in servidores:
        await servidor.stop(None)


async def maquetar(canal, p, *, metadata=AUTORIZADO, **kwargs) -> tuple[bytes, int]:
    llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(p, metadata=metadata, **kwargs)
    trozos = [r.trozo async for r in llamada]
    return b"".join(trozos), len(trozos)
```

Los ataques, contra el servidor de verdad:

```python
# maquetador/tests/infrastructure/grpc/test_mtls.py
"""mTLS (módulo 120): quién puede CONECTAR con el maquetador. Los ataques, contra el servidor de verdad con su TLS: sin
certificado, con uno de otra CA, caducado, con uno válido de otro servicio, con el del propio servidor (solo
serverAuth), sin TLS; y el bueno. En ninguno de los malos se maqueta. El token (119) es siempre el bueno: lo que se
prueba es la conexión."""

import grpc
import pytest

from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
from maquetador.infrastructure.security import tls
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.infrastructure.grpc.conftest import maquetar
from tests.infrastructure.grpc.peticion import peticion


async def llamar(canal) -> grpc.aio.AioRpcError | bytes:
    try:
        return (await maquetar(canal, peticion(datos_de_octubre()), timeout=3))[0]
    except grpc.aio.AioRpcError as e:
        return e


@pytest.mark.parametrize(
    "cliente",
    [
        "sin-certificado",  # TLS, pero sin certificado de cliente: el handshake no termina
        "otra-ca",  # «gastos-backend», pero firmado por otra CA
        "caducado",  # de nuestra CA, pero venció hace 10 días
        "el-del-servidor",  # de nuestra CA y vigente, pero solo serverAuth: no vale como cliente (EKU)
    ],
)
async def test_sin_un_certificado_de_cliente_que_valga_ni_conecta(arrancar, cliente):
    generador = GeneradorFake()
    await arrancar(generador)

    e = await llamar(arrancar.conectar(cliente))

    assert isinstance(e, grpc.aio.AioRpcError) and e.code() is grpc.StatusCode.UNAVAILABLE  # no llega a ser una llamada
    assert generador.llamadas == []


async def test_un_certificado_valido_de_otro_servicio_permission_denied(arrancar):
    """La CA lo firmó y está vigente: conecta. Pero no es gastos-backend, y el token (que es bueno) no basta."""
    generador = GeneradorFake()
    await arrancar(generador)

    e = await llamar(arrancar.conectar("otro-servicio"))

    assert e.code() is grpc.StatusCode.PERMISSION_DENIED and generador.llamadas == []
    assert e.details() == "El certificado no es de un cliente permitido"


async def test_sin_tls_solo_responde_la_salud(arrancar):
    """El puerto de la salud no tiene TLS (lo usa el healthcheck): por él, nada más, ni con un token bueno."""
    generador = GeneradorFake()
    await arrancar(generador)

    e = await llamar(arrancar.conectar(None))

    assert e.code() is grpc.StatusCode.UNAUTHENTICATED and e.details() == "Falta el certificado de cliente"
    assert generador.llamadas == []


async def test_un_cliente_sin_tls_contra_el_puerto_del_servicio(arrancar):
    await arrancar(GeneradorFake())
    canal = grpc.aio.insecure_channel(f"127.0.0.1:{arrancar.puertos.servicio}")
    try:
        e = await llamar(canal)
    finally:
        await canal.close()
    assert e.code() is grpc.StatusCode.UNAVAILABLE


async def test_con_el_certificado_de_gastos_backend_y_su_token_maqueta(arrancar):
    await arrancar(GeneradorFake(b"%PDF-1.7 por mTLS"))
    assert await llamar(arrancar.conectar("gastos-backend")) == b"%PDF-1.7 por mTLS"


async def test_el_certificado_no_sustituye_al_token(arrancar):
    """Defensa en profundidad: con el certificado bueno pero sin token, UNAUTHENTICATED (el del 119)."""
    generador = GeneradorFake()
    canal = await arrancar(generador)
    llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(peticion(datos_de_octubre()), timeout=3)
    with pytest.raises(grpc.aio.AioRpcError) as e:
        [r async for r in llamada]
    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and e.value.details() == "Falta el token de servicio"
    assert generador.llamadas == []


async def test_el_permitido_es_un_ajuste(arrancar):
    await arrancar(GeneradorFake(), clientes=frozenset({"estadisticas-consumidor"}))
    assert isinstance(await llamar(arrancar.conectar("otro-servicio")), bytes)
    assert (await llamar(arrancar.conectar("gastos-backend"))).code() is grpc.StatusCode.PERMISSION_DENIED


def test_sin_sus_archivos_no_se_monta(tmp_path):
    (tmp_path / "ca.crt").write_text("x")
    with pytest.raises(FileNotFoundError, match="faltan tls.crt, tls.key"):
        tls.leer(tmp_path)
    assert "BEGIN" not in repr(tls.MaterialTls(b"ca", b"-----BEGIN", b"-----BEGIN PRIVATE KEY"))
```

| Quién conecta | Lo que ve el cliente | ¿Se maqueta? |
|---|---|---|
| TLS sin certificado de cliente | `UNAVAILABLE` (el *handshake* no termina) | No |
| `gastos-backend`, pero de otra CA | `UNAVAILABLE` | No |
| `gastos-backend` caducado | `UNAVAILABLE` | No |
| El certificado del propio maquetador (solo `serverAuth`) | `UNAVAILABLE` | No |
| Un certificado válido de la CA, de otro servicio, con un *token* bueno | `PERMISSION_DENIED` "El certificado no es de un cliente permitido" | No |
| Sin TLS, al puerto de la salud, con un *token* bueno | `UNAUTHENTICATED` "Falta el certificado de cliente" | No |
| Sin TLS, al puerto del servicio | `UNAVAILABLE` | No |
| `gastos-backend` sin *token* | `UNAUTHENTICATED` "Falta el token de servicio" (119) | No |
| `gastos-backend` con su *token* | El PDF | **Sí** |

El *token* de los ataques es siempre el bueno: lo que se prueba es la conexión. Los tests del 118 y el 119 se quedan como estaban, ahora sobre un canal con el certificado de `gastos-backend`, y la salud se comprueba por los dos puertos:

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_servidor.py b/maquetador/tests/infrastructure/grpc/test_servidor.py
index 6fd29a9..b8fc87d 100644
--- a/maquetador/tests/infrastructure/grpc/test_servidor.py
+++ b/maquetador/tests/infrastructure/grpc/test_servidor.py
@@ -1,5 +1,6 @@
 """El servidor gRPC de verdad, en un puerto libre de este equipo (módulo 118): deadlines, códigos de estado, load
-shedding, salud y reflection. El caso de uso, con el generador de verdad o con uno que tarda lo que el test quiera."""
+shedding, salud y reflection. El caso de uso, con el generador de verdad o con uno que tarda lo que el test quiera.
+Desde el 120, con mTLS: cada canal es el de gastos-backend (su certificado de la CA de los tests)."""
 
 import asyncio
 import threading
@@ -11,56 +12,22 @@ import pytest
 from grpc_health.v1 import health_pb2, health_pb2_grpc
 from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc
 
-from maquetador.ajustes import Ajustes
-from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
-from maquetador.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
-from maquetador.infrastructure.grpc.servidor import SERVICIO, crear_servidor, marcar
+from maquetador.infrastructure.grpc.servidor import SERVICIO
 from maquetador.infrastructure.pdf.generador_weasyprint import GeneradorWeasyPrint
 from tests.fakes.datos import datos_de_octubre
 from tests.fakes.generador_fake import GeneradorFake
-from tests.fakes.reloj_fake import RelojFake
 from tests.infrastructure.conftest import (
     AUTORIZADO,
-    EMISOR,
-    GENERADO,
     autorizado,
     jwks,
     nueva_clave,
     texto_pdf,
     token,
-    validador,
 )
+from tests.infrastructure.grpc.conftest import maquetar
 from tests.infrastructure.grpc.peticion import peticion
 
 
-@pytest.fixture
-async def arrancar():
-    """await arrancar(generador, **ajustes) → un canal a un servidor nuevo, ya SERVING. Al acabar, todo se cierra."""
-    abiertos = []
-
-    async def _arrancar(generador, *, claves=None, **cambios):
-        base = {"direccion": "127.0.0.1:0", "tiempo_minimo": 0.0, "emisor": EMISOR, "jwks_url": "http://as.test/jwks"}
-        a = Ajustes(_env_file=None, **(base | cambios))
-        caso_de_uso = MaquetarInformeUseCase(generador=generador, reloj=RelojFake(GENERADO))
-        servidor, salud, puerto = crear_servidor(a, lambda: caso_de_uso, validador(claves))
-        await servidor.start()
-        await marcar(salud, health_pb2.HealthCheckResponse.SERVING)
-        canal = grpc.aio.insecure_channel(f"127.0.0.1:{puerto}")
-        abiertos.append((servidor, canal))
-        return canal
-
-    yield _arrancar
-    for servidor, canal in abiertos:
-        await canal.close()
-        await servidor.stop(None)
-
-
-async def maquetar(canal, p, *, metadata=AUTORIZADO, **kwargs) -> tuple[bytes, int]:
-    llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(p, metadata=metadata, **kwargs)
-    trozos = [r.trozo async for r in llamada]
-    return b"".join(trozos), len(trozos)
-
-
 async def test_el_pdf_llega_en_trozos(arrancar):
     canal = await arrancar(GeneradorWeasyPrint(), trozo=4096)
 
@@ -259,10 +226,12 @@ async def test_sin_el_jwks_y_sin_claves_conocidas_unavailable(arrancar):
 
 
 async def test_la_salud_no_pide_token(arrancar):
-    """La consulta el healthcheck de Docker (maquetador/salud.py), que no tiene credenciales."""
+    """La consulta el healthcheck de Docker (maquetador/salud.py), que no tiene credenciales: por su puerto, sin TLS
+    (y por el del servicio, con el certificado y sin token)."""
     canal = await arrancar(GeneradorFake())
-    r = await health_pb2_grpc.HealthStub(canal).Check(health_pb2.HealthCheckRequest(service=""), timeout=2)
-    assert r.status == health_pb2.HealthCheckResponse.SERVING
+    for c in (canal, arrancar.conectar(None)):
+        r = await health_pb2_grpc.HealthStub(c).Check(health_pb2.HealthCheckRequest(service=""), timeout=2)
+        assert r.status == health_pb2.HealthCheckResponse.SERVING
 
 
 async def test_reflection_pide_un_token_pero_no_el_scope(arrancar):
```

El proceso entero (`python -m maquetador.grpc` y su *healthcheck*), con su certificado y la salud por su puerto:

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_proceso.py b/maquetador/tests/infrastructure/grpc/test_proceso.py
index 881db2f..f986662 100644
--- a/maquetador/tests/infrastructure/grpc/test_proceso.py
+++ b/maquetador/tests/infrastructure/grpc/test_proceso.py
@@ -1,5 +1,6 @@
 """El proceso entero, como en el contenedor (módulo 118): `python -m maquetador.grpc`, su healthcheck
-(`python -m maquetador.salud`) y la parada con SIGTERM. Desde el 119, con el JWKS de un emisor de verdad (HTTP)."""
+(`python -m maquetador.salud`) y la parada con SIGTERM. Desde el 119, con el JWKS de un emisor de verdad (HTTP); desde
+el 120, con mTLS (sus archivos, los de la PKI de los tests) y la salud por su puerto sin TLS."""
 
 import os
 import signal
@@ -27,10 +28,12 @@ def salud(entorno) -> subprocess.CompletedProcess:
     return subprocess.run([sys.executable, "-m", "maquetador.salud"], env=entorno, capture_output=True, text=True)
 
 
-def test_arranca_responde_y_para_con_sigterm(emisor):
+def test_arranca_responde_y_para_con_sigterm(emisor, pki):
     puerto = puerto_libre()
     entorno = os.environ | {
         "MAQUETADOR_DIRECCION": f"127.0.0.1:{puerto}",
+        "MAQUETADOR_DIRECCION_SALUD": f"127.0.0.1:{puerto_libre()}",
+        "MAQUETADOR_TLS_DIR": str(pki.maquetador),
         "MAQUETADOR_PROCESOS": "1",
         "MAQUETADOR_EMISOR": EMISOR,
         "MAQUETADOR_JWKS_URL": emisor.url,
@@ -43,7 +46,7 @@ def test_arranca_responde_y_para_con_sigterm(emisor):
             time.sleep(0.1)
         assert r.stdout == "maquetador: SERVING\n"
 
-        with grpc.insecure_channel(f"127.0.0.1:{puerto}") as canal:
+        with grpc.secure_channel(f"localhost:{puerto}", pki.clientes["gastos-backend"].credenciales()) as canal:
             llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
                 peticion(datos_de_octubre()), timeout=20, metadata=AUTORIZADO
             )
```

Y los ajustes: sin certificado no arranca, la salud solo en *loopback* y los clientes desde el entorno:

```diff
diff --git a/maquetador/tests/infrastructure/security/test_ajustes.py b/maquetador/tests/infrastructure/security/test_ajustes.py
index 0742fb7..eabe15c 100644
--- a/maquetador/tests/infrastructure/security/test_ajustes.py
+++ b/maquetador/tests/infrastructure/security/test_ajustes.py
@@ -1,21 +1,40 @@
-"""Quién puede llamar al maquetador (módulo 119): sin el emisor y su JWKS, el servicio no arranca."""
+"""Quién puede llamar al maquetador (módulos 119 y 120): sin el emisor, su JWKS y su certificado, no arranca."""
 
 import pytest
 from pydantic import ValidationError
 
 from maquetador.ajustes import Ajustes
 
+BASE = {"emisor": "http://e", "jwks_url": "http://web:8000/api/oauth/.well-known/jwks.json", "tls_dir": "/run/tls"}
 
-def test_sin_emisor_ni_jwks_no_arranca(monkeypatch):
-    for variable in ("MAQUETADOR_EMISOR", "MAQUETADOR_JWKS_URL"):
+
+def test_sin_emisor_jwks_ni_certificado_no_arranca(monkeypatch):
+    for variable in ("MAQUETADOR_EMISOR", "MAQUETADOR_JWKS_URL", "MAQUETADOR_TLS_DIR"):
         monkeypatch.delenv(variable, raising=False)
     with pytest.raises(ValidationError) as e:
         Ajustes(_env_file=None)
-    assert {error["loc"][0] for error in e.value.errors()} == {"emisor", "jwks_url"}
+    assert {error["loc"][0] for error in e.value.errors()} == {"emisor", "jwks_url", "tls_dir"}
 
 
 def test_el_jwks_es_una_url_y_la_audiencia_la_del_maquetador():
     with pytest.raises(ValidationError, match="jwks_url"):
-        Ajustes(_env_file=None, emisor="http://localhost:8000/api/oauth", jwks_url="jwks.json")
-    a = Ajustes(_env_file=None, emisor="http://e", jwks_url="http://web:8000/api/oauth/.well-known/jwks.json")
+        Ajustes(_env_file=None, **(BASE | {"jwks_url": "jwks.json"}))
+    a = Ajustes(_env_file=None, **BASE)
     assert a.audiencia == "https://maquetador.gastos.internal"
+    assert a.clientes == {"gastos-backend"} and a.direccion_salud == "127.0.0.1:50052"
+
+
+@pytest.mark.parametrize("direccion", ["0.0.0.0:50052", "maquetador:50052", "[::]:50052", "10.0.0.5:50052"])
+def test_la_salud_sin_tls_solo_en_loopback(direccion):
+    with pytest.raises(ValidationError, match="solo en loopback"):
+        Ajustes(_env_file=None, **(BASE | {"direccion_salud": direccion}))
+
+
+@pytest.mark.parametrize("direccion", ["127.0.0.1:50052", "localhost:50052", "[::1]:50052", "127.0.0.1:0"])
+def test_la_salud_en_loopback(direccion):
+    assert Ajustes(_env_file=None, **(BASE | {"direccion_salud": direccion})).direccion_salud == direccion
+
+
+def test_los_clientes_permitidos_desde_el_entorno(monkeypatch):
+    monkeypatch.setenv("MAQUETADOR_CLIENTES", '["gastos-backend", "otro"]')
+    assert Ajustes(_env_file=None, **BASE).clientes == {"gastos-backend", "otro"}
```

## 4. Django → maquetador: el canal TLS y el *token* como *call credentials*

### 4.1 Los ajustes

`GASTOS_BACKEND_TLS_DIR`: el directorio con `ca.crt`, `tls.crt` y `tls.key` de `gastos-backend`. En desarrollo, por defecto, el de la CA de desarrollo (`infra/local/ca/backend`); en producción, `/run/tls` (§6). Y el comentario de `INFORMES_ESTADISTICAS_URL`, que ahora apunta al *listener* interno con `https://`:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -417,6 +417,12 @@ def cliente_de_servicio(emisor: str) -> dict:
 
 
 CLIENTE_DE_SERVICIO = cliente_de_servicio(OAUTH_ISSUER)
+# Módulo 120: y su certificado de cliente para mTLS (ca.crt, tls.crt y tls.key, de infra/ca/crear.py). En desarrollo,
+# el de la CA de desarrollo (infra/local/ca/, fuera del repositorio: uv run infra/ca/crear.py desarrollo); en
+# producción, /run/tls (compose.prod.yaml lo monta desde SSM)
+GASTOS_BACKEND_TLS_DIR = env(
+    "GASTOS_BACKEND_TLS_DIR", default=str(BASE_DIR.parent / "infra" / "local" / "ca" / "backend")
+)
 
 # Módulo 119: lo que vive un token de servicio (un JWT: el resource server no pregunta, así que no se entera de una
 # revocación; con 5 minutos, uno robado sirve poco). Los demás, ACCESS_TOKEN_EXPIRE_SECONDS
@@ -652,7 +658,8 @@ MAQUETADOR_AUDIENCIA = env("MAQUETADOR_AUDIENCIA", default="https://maquetador.g
 # ── Informes: la sección de estadísticas (módulo 119) ──
 # El servicio de estadísticas, por REST y con el token de gastos-backend (el endpoint interno, no el de la SPA). Sin URL,
 # el informe no lleva la sección; con ella y el servicio caído, la lleva como una nota («no estaban disponibles»).
-# En desarrollo, http://localhost:8100 (uvicorn en dev); en producción, por la red interna (http://estadisticas-api:8000)
+# El endpoint interno solo se sirve con mTLS (módulo 120), en su propio proceso: en desarrollo, https://localhost:8443
+# (python -m estadisticas.interno en dev); en producción, por la red interna (https://estadisticas-interno:8443)
 INFORMES_ESTADISTICAS_URL = env("INFORMES_ESTADISTICAS_URL", default="")
 ESTADISTICAS_AUDIENCIA = env("ESTADISTICAS_AUDIENCIA", default="https://estadisticas.gastos.internal")
 INFORMES_ESTADISTICAS_TIMEOUT = env.float("INFORMES_ESTADISTICAS_TIMEOUT", default=2.0)  # una sección, no el informe
```

```diff
diff --git a/backend/.env.example b/backend/.env.example
index bb27160..d12a3f3 100644
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -22,3 +22,8 @@ GROQ_API_KEY=
 # uv run python manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json >> .env
 # y registra la pública (una vez): manage.py crear_cliente_oauth … --jwks gastos-backend.jwks.json (lo dice su cabecera)
 GASTOS_BACKEND_CLAVE_OAUTH=
+# Módulo 120: mTLS hacia los otros servicios. El certificado de gastos-backend lo crea `uv run infra/ca/crear.py
+# desarrollo` (desde la raíz; el postCreateCommand del Dev Container) en infra/local/ca/backend/, que es el valor por
+# defecto de GASTOS_BACKEND_TLS_DIR. La sección de estadísticas del informe, de su listener interno (en `dev`:
+# cd estadisticas && INTERNO_TLS_DIR=../infra/local/ca/estadisticas uv run python -m estadisticas.interno)
+# INFORMES_ESTADISTICAS_URL=https://localhost:8443
```

En los tests, el certificado de `gastos-backend` sale de la PKI de §2.3, nueva en cada ejecución:

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -1,6 +1,7 @@
 from cryptography.fernet import Fernet
 
 from core.infrastructure.security.claves_jwt import nueva_clave_privada, publica_de
+from core.tests import pki
 from oauth.infrastructure.crypto.claves import nueva_clave_pem
 
 from .base import *  # noqa: F403
@@ -44,6 +45,9 @@ ASISTENTE_TOKENS_POR_VUELTA = None
 # oauth/tests/infrastructure/servicio.py), y su token endpoint en el host del cliente de pruebas
 CLIENTE_DE_SERVICIO["clave"] = nueva_clave_pem()
 CLIENTE_DE_SERVICIO["token_url"] = "http://testserver/api/oauth/token/"
+# Módulo 120: el certificado de cliente de gastos-backend, de una CA nueva en cada ejecución (core/tests/pki.py, con
+# infra/ca/crear.py): los tests del maquetador y de estadísticas montan sus servidores con la misma CA
+GASTOS_BACKEND_TLS_DIR = str(pki.directorio() / "backend")
 # Módulo 85: una clave RSA nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 SIMPLE_JWT["SIGNING_KEY"] = nueva_clave_privada()
 SIMPLE_JWT["VERIFYING_KEY"] = publica_de(SIMPLE_JWT["SIGNING_KEY"])
```

### 4.2 `TlsDeServicio` y la fábrica

La identidad de **transporte** de Django, como `ITokenDeServicio` es la de **aplicación**. Un objeto con los tres archivos que da lo que pide cada cliente: los PEM para gRPC y un `ssl.SSLContext` para httpx.

```python
# core/infrastructure/identidad/tls_de_servicio.py — el certificado de gastos-backend para mTLS (módulo 120)
#
# La identidad de TRANSPORTE de Django cuando llama a otro servicio (el maquetador por gRPC, estadísticas por REST): su
# certificado de cliente y las CA en las que confía para reconocer al servidor. La de APLICACIÓN es el token de
# servicio (tokens_de_servicio_oauth.py): con mTLS viajan las dos, y el token nunca va en claro.
#
# Tres archivos en un directorio (GASTOS_BACKEND_TLS_DIR), como los deja infra/ca/crear.py: ca.crt, tls.crt y tls.key.
# En la EC2, desplegar-desde-ssm.sh los escribe desde SSM y Compose los monta en /run/tls, de solo lectura.
import ssl
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

ARCHIVOS = ("ca.crt", "tls.crt", "tls.key")


@dataclass(frozen=True)
class TlsDeServicio:
    directorio: Path

    def __post_init__(self):
        faltan = [n for n in ARCHIVOS if not (self.directorio / n).is_file()]
        if faltan:
            raise ImproperlyConfigured(
                f"GASTOS_BACKEND_TLS_DIR={self.directorio}: faltan {', '.join(faltan)} "
                "(en desarrollo: uv run infra/ca/crear.py desarrollo, desde la raíz del repositorio)"
            )

    @property
    def ca(self) -> Path:
        return self.directorio / "ca.crt"

    @property
    def certificado(self) -> Path:
        return self.directorio / "tls.crt"

    @property
    def clave(self) -> Path:
        return self.directorio / "tls.key"

    def pem(self) -> tuple[bytes, bytes, bytes]:
        """(CA, certificado, clave) en PEM: lo que piden las credenciales de gRPC."""
        return self.ca.read_bytes(), self.certificado.read_bytes(), self.clave.read_bytes()

    @cached_property
    def contexto_ssl(self) -> ssl.SSLContext:
        """Para httpx (verify=…): verifica al servidor con NUESTRAS CA (no las del sistema: un certificado público de
        Let's Encrypt para «estadisticas-interno» no valdría) y presenta el certificado de gastos-backend."""
        contexto = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=self.ca)
        contexto.minimum_version = ssl.TLSVersion.TLSv1_3  # entre servicios propios no hay clientes antiguos
        contexto.load_cert_chain(self.certificado, self.clave)
        return contexto

    def __repr__(self) -> str:
        return f"TlsDeServicio({self.directorio})"
```

- **Solo nuestras CA** (`cafile=`), no las del sistema: un certificado público de Let's Encrypt para `estadisticas-interno` no debe valer. Y `check_hostname` (activo por defecto en `create_default_context`): el SAN tiene que ser el *host* de la URL.
- **TLS 1.3 como mínimo**: entre servicios propios no hay clientes antiguos que atender.
- **`contexto_ssl` se crea una vez** (`cached_property`): cargar un certificado y su clave en cada petición sería trabajo tirado.

Uno por proceso, como los *tokens*, en la misma fábrica del 119:

```diff
diff --git a/backend/core/infrastructure/identidad/fabrica.py b/backend/core/infrastructure/identidad/fabrica.py
index ee7fd5d..a93a630 100644
--- a/backend/core/infrastructure/identidad/fabrica.py
+++ b/backend/core/infrastructure/identidad/fabrica.py
@@ -1,17 +1,22 @@
-# core/infrastructure/identidad/fabrica.py — el ITokenDeServicio de Django, uno por proceso (módulo 119)
+# core/infrastructure/identidad/fabrica.py — la identidad de gastos-backend, una por proceso (módulos 119 y 120)
 #
 # Uno por proceso y no uno por adapter: la caché de tokens vive en él, y el maquetador y estadísticas comparten cliente
-# (gastos-backend) aunque cada uno tenga su audiencia. Lo piden los containers de las apps que llaman a otro servicio.
+# (gastos-backend) aunque cada uno tenga su audiencia. Lo mismo su certificado de mTLS (el contexto TLS, ya cargado).
+# Lo piden los containers de las apps que llaman a otro servicio.
+from pathlib import Path
+
 import httpx
 from django.conf import settings
 from django.core.exceptions import ImproperlyConfigured
 
 from core.application.ports.i_token_de_servicio import ITokenDeServicio
+from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from core.infrastructure.identidad.tokens_de_servicio_oauth import TokensDeServicioOAuth
 
 TRANSPORTE: httpx.BaseTransport | None = None  # los tests: el token endpoint de Django sin red (conftest.py)
 _tokens: TokensDeServicioOAuth | None = None
 _ajustes: tuple | None = None
+_tls: TlsDeServicio | None = None
 
 
 def tokens_de_servicio() -> ITokenDeServicio:
@@ -34,3 +39,15 @@ def tokens_de_servicio() -> ITokenDeServicio:
             ajustes,
         )
     return _tokens
+
+
+def tls_de_servicio() -> TlsDeServicio:
+    """El certificado de cliente de gastos-backend y las CA de confianza (GASTOS_BACKEND_TLS_DIR). Sin ellos,
+    ImproperlyConfigured: no hay llamada a otro servicio sin TLS."""
+    global _tls
+    if not settings.GASTOS_BACKEND_TLS_DIR:
+        raise ImproperlyConfigured("GASTOS_BACKEND_TLS_DIR: el directorio con ca.crt, tls.crt y tls.key (módulo 120)")
+    directorio = Path(settings.GASTOS_BACKEND_TLS_DIR)
+    if _tls is None or _tls.directorio != directorio:
+        _tls = TlsDeServicio(directorio)
+    return _tls
```

### 4.3 Las credenciales: las del canal y las de la llamada

gRPC separa dos tipos de credenciales: las del **canal** (la conexión, aquí TLS con el certificado de `gastos-backend`) y las de **cada llamada** (*call credentials*: *metadata* que un *plugin* añade a cada RPC, aquí `authorization: Bearer <JWT>`).

```python
# informes/infrastructure/grpc/credenciales.py — con qué se presenta Django al maquetador (módulos 119 y 120)
#
# Dos credenciales, una por capa, como las combina gRPC:
# - las del CANAL (la conexión): TLS con el certificado de cliente de gastos-backend, y el del maquetador comprobado con
#   NUESTRAS CA (y su nombre, el del destino: «maquetador»). Es mTLS: los dos lados se identifican en el handshake;
# - las de la LLAMADA: `authorization: Bearer <JWT de servicio>` en la metadata de cada una (también de cada reintento
#   de la retryPolicy), con grpc.metadata_call_credentials.
# gRPC solo manda call credentials por un canal seguro: por uno sin TLS, la llamada ni sale (UNAUTHENTICATED
# «Established channel does not have a sufficient security level to transfer call credential»). Así, el token no puede
# viajar en claro aunque alguien configure mal el canal.
from collections.abc import Callable

import grpc

from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio


def del_canal(tls: TlsDeServicio) -> grpc.ChannelCredentials:
    ca, certificado, clave = tls.pem()
    return grpc.ssl_channel_credentials(root_certificates=ca, private_key=clave, certificate_chain=certificado)


class _TokenDeServicio(grpc.AuthMetadataPlugin):
    def __init__(self, cabecera: Callable[[], str]):
        self.cabecera = cabecera

    def __call__(self, context: grpc.AuthMetadataContext, callback: grpc.AuthMetadataPluginCallback) -> None:
        callback((("authorization", self.cabecera()),), None)


def de_la_llamada(cabecera: Callable[[], str]) -> grpc.CallCredentials:
    """`cabecera()`: "Bearer <JWT>". Una función, para que cada llamada (y cada adapter) mande la suya."""
    return grpc.metadata_call_credentials(_TokenDeServicio(cabecera), name="token-de-servicio")
```

**Por qué *call credentials* y no el *client interceptor* del 118.** gRPC **solo manda *call credentials* por un canal seguro**: por uno sin TLS, la llamada ni sale (`UNAUTHENTICATED` "*Established channel does not have a sufficient security level to transfer call credential*", y hay un test que lo fija). Era el motivo para usar un *interceptor* mientras no había TLS; ahora es justo lo que se quiere: **si alguien configura mal el canal, el *token* no puede salir en claro**. El *interceptor* se borra:

```diff
diff --git a/backend/informes/infrastructure/grpc/autorizacion.py b/backend/informes/infrastructure/grpc/autorizacion.py
deleted file mode 100644
--- a/backend/informes/infrastructure/grpc/autorizacion.py
+++ /dev/null
@@ -1,40 +0,0 @@
-# informes/infrastructure/grpc/autorizacion.py — quién llama al maquetador: Django (módulos 118 y 119)
-#
-# Un client interceptor que añade `authorization: <cabecera()>` a la metadata de cada llamada (también a los reintentos
-# de la retryPolicy). `cabecera` es una función: "Bearer <JWT de servicio>", con el token que se renueva solo.
-#
-# 🔎 No es grpc.metadata_call_credentials, que sería lo idiomático: gRPC solo manda call credentials por un canal
-# seguro, y por uno sin TLS la llamada falla con UNAUTHENTICATED «Established channel does not have a sufficient
-# security level to transfer call credential» (comprobado con grpcio 1.85.4; con local_channel_credentials funciona,
-# pero solo hacia 127.0.0.1, no de un contenedor a otro). Con el TLS del módulo 120, call credentials
-# por llamada (grpc.metadata_call_credentials, con credentials= en cada RPC).
-from collections import namedtuple
-from collections.abc import Callable
-
-import grpc
-
-
-class _Detalles(
-    namedtuple("_Detalles", ("method", "timeout", "metadata", "credentials", "wait_for_ready", "compression")),
-    grpc.ClientCallDetails,
-):
-    """Los detalles de la llamada, con la metadata cambiada (grpc.ClientCallDetails no se puede copiar con otra)."""
-
-
-class Autorizacion(grpc.UnaryStreamClientInterceptor):
-    def __init__(self, cabecera: Callable[[], str]):
-        self.cabecera = cabecera
-
-    def intercept_unary_stream(self, continuation, detalles, peticion):
-        metadata = [*(detalles.metadata or ()), ("authorization", self.cabecera())]
-        return continuation(
-            _Detalles(
-                detalles.method,
-                detalles.timeout,
-                metadata,
-                detalles.credentials,
-                detalles.wait_for_ready,
-                detalles.compression,
-            ),
-            peticion,
-        )
```

### 4.4 `MaquetadorGrpc` y el *container*

```diff
diff --git a/backend/informes/infrastructure/grpc/maquetador_grpc.py b/backend/informes/infrastructure/grpc/maquetador_grpc.py
--- a/backend/informes/infrastructure/grpc/maquetador_grpc.py
+++ b/backend/informes/infrastructure/grpc/maquetador_grpc.py
@@ -8,10 +8,13 @@
 #   maquetador caído en vez de esperar su deadline en cada petición;
 # - y los fallos traducidos a MaquetadorNoDisponibleException, que el resto de Django entiende.
 #
-# Quién llama (módulo 119): `authorization: Bearer <JWT de servicio>` en cada llamada (autorizacion.py). El token es de
-# gastos-backend para la audiencia del maquetador, con el scope maquetador:maquetar (ITokenDeServicio, de core: caché y
-# renovación). Si el maquetador lo rechaza (UNAUTHENTICATED: caducado, de una clave que ya no se publica…), se tira y
-# se repite UNA vez con uno nuevo. Sin TLS, el token va en claro por la red interna hasta el mTLS del 120.
+# Quién llama, en dos capas (credenciales.py):
+# - la conexión (120): mTLS, con el certificado de cliente de gastos-backend, y el del maquetador comprobado con
+#   nuestras CA. Si el maquetador no lo acepta (otra CA, caducado), el handshake no termina: UNAVAILABLE;
+# - la llamada (119): `authorization: Bearer <JWT de servicio>`, como call credentials. El token es de gastos-backend
+#   para la audiencia del maquetador, con el scope maquetador:maquetar (ITokenDeServicio, de core: caché y
+#   renovación). Si el maquetador lo rechaza (UNAUTHENTICATED: caducado, de una clave que ya no se publica…), se tira
+#   y se repite UNA vez con uno nuevo.
 import json
 import logging
 import os
@@ -24,10 +27,11 @@ from core.application.ports.i_token_de_servicio import ITokenDeServicio
 from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
+from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from informes.application.ports.i_maquetador import IMaquetador
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.domain.read_models.datos_del_informe import DatosDelInforme
-from informes.infrastructure.grpc.autorizacion import Autorizacion
+from informes.infrastructure.grpc import credenciales
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from informes.infrastructure.grpc.mensajes import a_peticion
@@ -60,29 +64,32 @@ SCOPES = frozenset({"maquetador:maquetar"})
 
 
 class Canales:
-    """Un canal por destino y POR PROCESO, creado al primer uso.
+    """Un canal por destino (y certificado) y POR PROCESO, creado al primer uso.
 
     gRPC no admite fork (doc/fork_support.md): un canal abierto en un proceso no vale en sus hijos, y Celery prefork y
     gunicorn crean los suyos con fork. Por eso nada de canales al importar: cada worker crea el suyo después del fork,
-    y si el proceso cambia (os.getpid()), los heredados se olvidan sin tocarlos (ni close(): son del padre)."""
+    y si el proceso cambia (os.getpid()), los heredados se olvidan sin tocarlos (ni close(): son del padre).
+
+    Lo caro (el canal: la conexión HTTP/2 y su handshake de TLS) se guarda; el token va en cada llamada (call
+    credentials), no en el canal. Con grpc.composite_channel_credentials el token quedaría atado al canal compartido, y
+    cada adapter no podría mandar el suyo."""
 
     def __init__(self):
         self._pid, self._canales, self._lock = None, {}, threading.Lock()
 
-    def stub(self, destino: str, cabecera) -> pb_grpc.MaquetadorServiceStub:
-        """El stub sobre el canal de este proceso, con `cabecera` en cada llamada. Lo caro (el canal: la conexión
-        HTTP/2) se guarda por destino; envolverlo con el interceptor de la cabecera no cuesta nada, y así cada adapter
-        manda la suya (también en los reintentos de la retryPolicy, que repite la llamada ya con su metadata)."""
+    def stub(self, destino: str, tls: TlsDeServicio) -> pb_grpc.MaquetadorServiceStub:
         with self._lock:
             if self._pid != os.getpid():
                 self._pid, self._canales = os.getpid(), {}
-            if destino not in self._canales:
-                self._canales[destino] = grpc.insecure_channel(
-                    destino,
+            clave = (destino, tls.directorio)
+            if clave not in self._canales:
+                self._canales[clave] = grpc.secure_channel(
+                    destino,  # el host del destino es el nombre que tiene que traer el certificado del maquetador
+                    credenciales.del_canal(tls),
                     options=[("grpc.service_config", json.dumps(CONFIGURACION)), ("grpc.enable_retries", 1)],
                 )
-            canal = self._canales[destino]
-        return pb_grpc.MaquetadorServiceStub(grpc.intercept_channel(canal, Autorizacion(cabecera)))
+            canal = self._canales[clave]
+        return pb_grpc.MaquetadorServiceStub(canal)
 
 
 canales = Canales()  # el objeto sí al importar: vacío, no abre nada
@@ -97,9 +104,10 @@ class MaquetadorGrpc(IMaquetador):
         circuito: CircuitBreaker,
         tokens: ITokenDeServicio,
         audiencia: str,
+        tls: TlsDeServicio,
         zona_horaria: str = "",
     ):
-        self.destino, self.timeout, self.circuito = destino, timeout, circuito
+        self.destino, self.timeout, self.circuito, self.tls = destino, timeout, circuito, tls
         self.tokens, self.audiencia = tokens, audiencia  # el token, nunca en un log ni en una excepción
         self.zona_horaria = zona_horaria  # ejercicio 2: la del «Generado el …» (TIME_ZONE, como el local)
 
@@ -116,8 +124,11 @@ class MaquetadorGrpc(IMaquetador):
             token = self._token()
             try:
                 # timeout: el deadline de la llamada entera, reintentos incluidos. Los trozos se juntan según llegan
-                stub = canales.stub(self.destino, lambda token=token: f"Bearer {token}")
-                trozos = stub.MaquetarInforme(peticion, timeout=max(0.0, limite - time.monotonic()))
+                trozos = canales.stub(self.destino, self.tls).MaquetarInforme(
+                    peticion,
+                    timeout=max(0.0, limite - time.monotonic()),
+                    credentials=credenciales.de_la_llamada(lambda token=token: f"Bearer {token}"),
+                )
                 return b"".join(t.trozo for t in trozos)
             except grpc.RpcError as e:
                 if e.code() is grpc.StatusCode.UNAUTHENTICATED and intento == 1:
@@ -125,8 +136,9 @@ class MaquetadorGrpc(IMaquetador):
                     continue
                 if e.code() not in TRANSITORIOS:
                     # INVALID_ARGUMENT, UNAUTHENTICATED dos veces (otro emisor u otra audiencia en los dos lados),
-                    # PERMISSION_DENIED (falta el scope), INTERNAL…: un error de configuración o de código, no de
-                    # disponibilidad. Ni se reintenta ni abre el circuito: un 500
+                    # PERMISSION_DENIED (falta el scope, o el certificado no es de un cliente permitido), INTERNAL…: un
+                    # error de configuración o de código, no de disponibilidad. Ni se reintenta ni abre el circuito: un
+                    # 500. (Un certificado que el otro lado no acepta no llega aquí: el handshake falla, UNAVAILABLE)
                     raise
                 logger.warning("Maquetador %s: %s (%s)", self.destino, e.code().name, e.details())
                 raise MaquetadorNoDisponibleException(f"{self.destino}: {e.code().name}") from e
```

- **El canal se guarda por destino y certificado, y por proceso** (lo del *fork* del 118 sigue igual). Es lo caro: la conexión HTTP/2 y su *handshake* de TLS.
- **El *token* va en cada llamada** (`credentials=` en `MaquetarInforme`). No con `grpc.composite_channel_credentials`, que lo ataría al canal: el canal es compartido, y dos *adapters* al mismo destino (con dos clientes distintos) mandarían el mismo *token*. Hay un test con dos *adapters* y dos *tokens*.
- **El destino es el nombre del certificado.** `maquetador:50051`: el *host* (`maquetador`) es lo que Django compara con el SAN del certificado del servidor. En desarrollo y en los tests, `localhost`.
- **Un certificado que el otro lado no acepta no es un error de configuración "visible"**: el *handshake* no termina, la llamada da `UNAVAILABLE` y el *adapter* lo trata como "no está" (reintento, *breaker* y 503 en la vista previa). El porqué está en el *log* del lado que rechazó.

El *container* le pasa el certificado a los dos *adapters* que llaman a otro servicio (el de estadísticas lo usa en §5.5). Sin él, `ImproperlyConfigured`:

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index 94f8467..07f0592 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,10 +1,10 @@
-# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118 y 119)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119 y 120)
 from django.conf import settings
 
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
-from core.infrastructure.identidad.fabrica import tokens_de_servicio
+from core.infrastructure.identidad.fabrica import tls_de_servicio, tokens_de_servicio
 from informes.application.generar_informe_use_case.generar_informe_use_case import GenerarInformeUseCase
 from informes.application.generar_informe_use_case.i_generar_informe_use_case import IGenerarInformeUseCase
 from informes.application.listar_hogares_sin_informe_use_case.i_listar_hogares_sin_informe_use_case import (
@@ -61,6 +61,7 @@ def _grpc(timeout: float | None) -> MaquetadorGrpc:
         # Módulo 119: quién llama. Sin la clave de gastos-backend, ImproperlyConfigured (no hay llamada sin identidad)
         tokens=tokens_de_servicio(),
         audiencia=settings.MAQUETADOR_AUDIENCIA,
+        tls=tls_de_servicio(),  # módulo 120: mTLS. Sin el certificado de gastos-backend, ImproperlyConfigured
         zona_horaria=settings.TIME_ZONE,  # ejercicio 2 del 118: la misma que usa el adapter local
     )
 
@@ -75,6 +76,7 @@ def estadisticas() -> IEstadisticasDelInforme | None:
         url,
         tokens=tokens_de_servicio(),
         audiencia=settings.ESTADISTICAS_AUDIENCIA,
+        tls=tls_de_servicio(),  # módulo 120: el endpoint interno solo se sirve con mTLS
         # Uno por destino: 5 fallos seguidos → 30 s sin llamarlo (los informes salen sin la sección, sin esperar)
         circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
         timeout=settings.INFORMES_ESTADISTICAS_TIMEOUT,
```

### 4.5 Los tests de Django contra el maquetador

El *fake* de *tokens* aprende a dar otro prefijo, para el test de los dos *adapters*:

```diff
diff --git a/backend/core/tests/fakes/tokens_de_servicio_fake.py b/backend/core/tests/fakes/tokens_de_servicio_fake.py
index 45e2eae..f19fd90 100644
--- a/backend/core/tests/fakes/tokens_de_servicio_fake.py
+++ b/backend/core/tests/fakes/tokens_de_servicio_fake.py
@@ -4,18 +4,19 @@ from core.domain.exceptions.token_de_servicio_no_disponible_exception import Tok
 
 
 class TokensDeServicioFake(ITokenDeServicio):
-    """token-1, token-2…: uno nuevo tras cada descartar. Con `caido`, como si el authorization server no contestara."""
+    """token-1, token-2…: uno nuevo tras cada descartar. Con `caido`, como si el authorization server no contestara.
+    `prefijo`: otro nombre para los tokens (dos clientes distintos en un mismo test)."""
 
     def __init__(self):
-        self.n, self.pedidos, self.descartados, self.caido = 1, [], [], False
+        self.n, self.pedidos, self.descartados, self.caido, self.prefijo = 1, [], [], False, "token"
 
     def token(self, audiencia, scopes):
         if self.caido:
             raise TokenDeServicioNoDisponibleException("de prueba")
         self.pedidos.append((audiencia, frozenset(scopes)))
-        return f"token-{self.n}"
+        return f"{self.prefijo}-{self.n}"
 
     def descartar(self, audiencia, scopes, token):
         self.descartados.append(token)
-        if token == f"token-{self.n}":
+        if token == f"{self.prefijo}-{self.n}":
             self.n += 1
```

El servidor gRPC de prueba (el del 118) pasa a hablar mTLS, como el de verdad, y apunta qué identidad ve en cada llamada:

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
index c050e12..fc60b37 100644
--- a/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
+++ b/backend/informes/tests/infrastructure/grpc/servidor_de_prueba.py
@@ -1,5 +1,7 @@
 """Un servidor gRPC de verdad (en un puerto libre de este equipo) con el contrato del maquetador y el comportamiento
-que pida cada test: fallar con un código las primeras N veces, tardar, devolver unos trozos… (módulo 118).
+que pida cada test: fallar con un código las primeras N veces, tardar, devolver unos trozos… (módulo 118). Con mTLS
+(120), como el de verdad: su certificado (por defecto, el del maquetador de la PKI de los tests) y certificado de
+cliente obligatorio de la CA de los tests; apunta quién se conectó.
 
 Es el lado servidor del MISMO código generado que usa el adapter: lo que se prueba es el adapter y la red (deadlines,
 reintentos, códigos de estado), no el maquetador (que tiene sus propios tests, y uno de paridad: test_paridad.py)."""
@@ -7,9 +9,11 @@ reintentos, códigos de estado), no el maquetador (que tiene sus propios tests,
 import threading
 import time
 from concurrent import futures
+from pathlib import Path
 
 import grpc
 
+from core.tests import pki
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 
@@ -23,6 +27,7 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
         self.deadlines: list[float | None] = []  # lo que le quedaba a cada una al llegar
         self.autorizaciones: list[str | None] = []  # la cabecera authorization de cada una
         self.rechaza: set[str] = set()  # las cabeceras authorization que responde con UNAUTHENTICATED
+        self.identidades: list[list[str]] = []  # las del certificado de cliente de cada una (el SAN)
         self._lock = threading.Lock()
 
     def MaquetarInforme(self, request, context):  # noqa: N802 — el nombre del RPC
@@ -31,6 +36,7 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
             self.deadlines.append(context.time_remaining())
             autorizacion = dict(context.invocation_metadata()).get("authorization")
             self.autorizaciones.append(autorizacion)
+            self.identidades.append([i.decode() for i in context.peer_identities() or ()])
             fallo = self.fallos.pop(0) if self.fallos else None
         if autorizacion in self.rechaza:
             context.abort(grpc.StatusCode.UNAUTHENTICATED, "de prueba: el token de servicio no vale")
@@ -41,10 +47,21 @@ class MaquetadorDePrueba(pb_grpc.MaquetadorServiceServicer):
             yield pb.MaquetarInformeResponse(trozo=trozo)
 
 
-def arrancar() -> tuple[grpc.Server, MaquetadorDePrueba, str]:
+def arrancar(tls: Path | None = None, *, sin_tls: bool = False) -> tuple[grpc.Server, MaquetadorDePrueba, str]:
+    """El destino es localhost:<puerto>: el nombre del certificado del servidor. `tls`: otro directorio de servidor
+    (uno de otra CA, caducado, de otro servicio…); `sin_tls`: un servidor sin TLS."""
     servidor = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
     servicer = MaquetadorDePrueba()
     pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
-    puerto = servidor.add_insecure_port("127.0.0.1:0")
+    if sin_tls:
+        puerto = servidor.add_insecure_port("127.0.0.1:0")
+    else:
+        d = tls or pki.directorio() / "maquetador"
+        credenciales = grpc.ssl_server_credentials(
+            [((d / "tls.key").read_bytes(), (d / "tls.crt").read_bytes())],
+            root_certificates=(pki.directorio() / "ca" / "ca.crt").read_bytes(),
+            require_client_auth=True,
+        )
+        puerto = servidor.add_secure_port("127.0.0.1:0", credenciales)
     servidor.start()
-    return servidor, servicer, f"127.0.0.1:{puerto}"
+    return servidor, servicer, f"localhost:{puerto}"
```

Los tests del *adapter*: los de antes con TLS, y los nuevos. Django presenta el certificado de `gastos-backend`; **no habla con un servidor que no sea el maquetador** (de otra CA, caducado, con el certificado de otro servicio, sin TLS), y el impostor no recibe ninguna llamada; gRPC **no manda el *token*** por un canal sin TLS; y sin el certificado, el *container* no monta el *adapter*:

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
--- a/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
+++ b/backend/informes/tests/infrastructure/grpc/test_maquetador_grpc.py
@@ -13,6 +13,8 @@ import pytest
 from django.core.cache import cache
 
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
+from core.tests import pki
 from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.domain.read_models.datos_del_informe import (
@@ -42,12 +44,13 @@ def servidor():
     s.stop(None)
 
 
-def adapter(destino, *, timeout=5.0, umbral=5, tokens=None) -> MaquetadorGrpc:
+def adapter(destino, *, timeout=5.0, umbral=5, tokens=None, tls=None) -> MaquetadorGrpc:
     circuito = CircuitBreaker(
         f"maquetador:{destino}", umbral=umbral, enfriamiento=30, cuentan=(MaquetadorNoDisponibleException,)
     )
     tokens = tokens or TokensDeServicioFake()
-    return MaquetadorGrpc(destino, timeout=timeout, circuito=circuito, tokens=tokens, audiencia=MAQUETADOR)
+    tls = tls or TlsDeServicio(pki.directorio() / "backend")
+    return MaquetadorGrpc(destino, timeout=timeout, circuito=circuito, tokens=tokens, audiencia=MAQUETADOR, tls=tls)
 
 
 def datos() -> DatosDelInforme:
@@ -213,7 +216,9 @@ if __name__ == "__main__":
 
 def test_los_canales_se_crean_despues_del_fork(servidor):
     _, destino = servidor
-    r = subprocess.run([sys.executable, "-c", PREFORK, destino], capture_output=True, text=True, timeout=60)
+    r = subprocess.run(
+        [sys.executable, "-c", PREFORK, destino], capture_output=True, text=True, timeout=60, env=pki.entorno()
+    )
     assert r.stdout.strip() == "[b'%PDF-1.7 de prueba', b'%PDF-1.7 de prueba', b'%PDF-1.7 de prueba'] [0, 0, 0]", (
         r.stderr
     )
@@ -221,14 +226,15 @@ def test_los_canales_se_crean_despues_del_fork(servidor):
 
 def test_un_proceso_nuevo_no_usa_los_canales_del_padre(servidor, monkeypatch):
     _, destino = servidor
+    tls = TlsDeServicio(pki.directorio() / "backend")
     canales = maquetador_grpc.Canales()
-    canales.stub(destino, lambda: "Bearer x")
-    canal = canales._canales[destino]
-    canales.stub(destino, lambda: "Bearer y")
-    assert canales._canales[destino] is canal  # el mismo proceso: el mismo canal (con la cabecera de cada uno)
+    canales.stub(destino, tls)
+    canal = canales._canales[(destino, tls.directorio)]
+    canales.stub(destino, tls)
+    assert canales._canales[(destino, tls.directorio)] is canal  # el mismo proceso: el mismo canal
     monkeypatch.setattr(maquetador_grpc.os, "getpid", lambda: -1)  # como si fuera el hijo de un fork
-    canales.stub(destino, lambda: "Bearer x")
-    assert canales._canales[destino] is not canal
+    canales.stub(destino, tls)
+    assert canales._canales[(destino, tls.directorio)] is not canal
 
 
 # ── Quién llama (módulo 119): el token de servicio ──
@@ -271,3 +277,100 @@ def test_sin_token_de_servicio_el_maquetador_no_esta_disponible(servidor):
         adapter(destino, tokens=tokens).pdf(datos())
     assert e.value.motivo.endswith("sin token de servicio")
     assert servicer.peticiones == []  # ni se llama
+
+
+def test_dos_adapters_al_mismo_destino_cada_uno_con_su_token(servidor):
+    """El canal (la conexión TLS) se comparte; el token va en cada llamada (call credentials), no en el canal."""
+    servicer, destino = servidor
+    uno, otro = TokensDeServicioFake(), TokensDeServicioFake()
+    otro.prefijo = "otro"
+    adapter(destino, tokens=uno).pdf(datos())
+    adapter(destino, tokens=otro).pdf(datos())
+    assert servicer.autorizaciones == ["Bearer token-1", "Bearer otro-1"]
+
+
+# ── Con qué se conecta (módulo 120): mTLS ──
+def test_se_conecta_con_el_certificado_de_gastos_backend(servidor):
+    servicer, destino = servidor
+    adapter(destino).pdf(datos())
+    assert servicer.identidades == [["gastos-backend"]]  # lo que ve el servidor en el handshake
+
+
+@pytest.fixture
+def impostor(tmp_path):
+    """Un servidor gRPC con el certificado que diga cada test (el cliente lo tiene que rechazar)."""
+    abiertos = []
+
+    def _arrancar(**como):
+        s, servicer, destino = arrancar(pki.emitir_en(tmp_path / str(len(abiertos)), **como))
+        abiertos.append(s)
+        return servicer, destino
+
+    yield _arrancar
+    for s in abiertos:
+        s.stop(None)
+
+
+@pytest.mark.parametrize(
+    "como",
+    [
+        {"identidad": "maquetador", "de": "otra"},  # su nombre, pero de otra CA
+        {"identidad": "maquetador", "caducado": True},  # de la CA, pero vencido
+        {"identidad": "estadisticas-interno", "desarrollo": False},  # válido, pero de otro servicio (otro nombre)
+    ],
+    ids=["otra-ca", "caducado", "otro-nombre"],
+)
+def test_no_habla_con_un_servidor_que_no_es_el_maquetador(impostor, como):
+    """El cliente también comprueba al servidor: el token no sale hacia un impostor. Para el adapter es «no está»
+    (UNAVAILABLE: el handshake no termina), y el impostor no recibe ninguna llamada."""
+    if como.get("de") == "otra":
+        como["de"] = pki.script().crear_ca("Otra CA (un atacante)")
+    servicer, destino = impostor(**como)
+
+    with pytest.raises(MaquetadorNoDisponibleException) as e:
+        adapter(destino).pdf(datos())
+
+    assert e.value.motivo.endswith("UNAVAILABLE") and servicer.peticiones == []
+
+
+def test_no_habla_con_un_servidor_sin_tls():
+    s, servicer, destino = arrancar(sin_tls=True)
+    try:
+        with pytest.raises(MaquetadorNoDisponibleException):
+            adapter(destino).pdf(datos())
+    finally:
+        s.stop(None)
+    assert servicer.peticiones == []
+
+
+def test_grpc_no_manda_el_token_por_un_canal_sin_tls():
+    """Lo que hace imposible un descuido: call credentials sobre un canal sin TLS, y la llamada ni sale."""
+    from informes.infrastructure.grpc import credenciales
+    from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2 as pb
+    from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
+
+    s, servicer, destino = arrancar(sin_tls=True)
+    try:
+        with grpc.insecure_channel(destino) as canal, pytest.raises(grpc.RpcError) as e:
+            llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
+                pb.MaquetarInformeRequest(), timeout=3, credentials=credenciales.de_la_llamada(lambda: "Bearer x")
+            )
+            list(llamada)
+    finally:
+        s.stop(None)
+    assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED and "security level" in e.value.details()
+    assert servicer.peticiones == []
+
+
+def test_sin_el_certificado_de_gastos_backend_no_se_monta(settings, tmp_path):
+    from django.core.exceptions import ImproperlyConfigured
+
+    from informes.infrastructure import container
+
+    settings.INFORMES_MAQUETADOR = "grpc"
+    settings.GASTOS_BACKEND_TLS_DIR = str(tmp_path)
+    with pytest.raises(ImproperlyConfigured, match="faltan ca.crt, tls.crt, tls.key"):
+        container.maquetador()
+    settings.GASTOS_BACKEND_TLS_DIR = ""
+    with pytest.raises(ImproperlyConfigured, match="GASTOS_BACKEND_TLS_DIR"):
+        container.maquetador()
```

El test de paridad del 118 arranca el maquetador **de verdad** (`uv run python -m maquetador.grpc`), ahora con su certificado de la PKI de los tests. Y un test nuevo con un *token* **bueno** desde una conexión con el certificado válido de otro servicio: el maquetador mira quién se conecta, `PERMISSION_DENIED`.

```diff
diff --git a/backend/informes/tests/infrastructure/grpc/test_paridad.py b/backend/informes/tests/infrastructure/grpc/test_paridad.py
index 919bdd2..f4e9b98 100644
--- a/backend/informes/tests/infrastructure/grpc/test_paridad.py
+++ b/backend/informes/tests/infrastructure/grpc/test_paridad.py
@@ -4,7 +4,8 @@ Es la red de seguridad del strangler fig: mientras los dos adapters existen, cam
 cambiar el informe. Se compara el TEXTO (pypdfium2, como en el 78), no los bytes: cada PDF lleva su fecha de creación.
 La hora del pie («Generado el …»), fija en los dos procesos. Desde el 119, con la identidad de verdad: el token
 de gastos-backend lo emite el authorization server de Django y el maquetador lo comprueba con su JWKS (que este test
-sirve por HTTP: el mismo documento que /api/oauth/.well-known/jwks.json)."""
+sirve por HTTP: el mismo documento que /api/oauth/.well-known/jwks.json). Desde el 120, con mTLS: el maquetador, con
+su certificado de la PKI de los tests, y Django con el de gastos-backend."""
 
 import json
 import os
@@ -27,9 +28,13 @@ from oauth2_provider.utils import jwk_from_pem
 
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.infrastructure.identidad.fabrica import tls_de_servicio
+from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
+from core.tests import pki
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure import container
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
+from informes.infrastructure.grpc import credenciales
 from informes.infrastructure.grpc.generado.gastos.maquetador.v1 import maquetador_pb2_grpc as pb_grpc
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.grpc.mensajes import a_peticion
@@ -86,11 +91,16 @@ def maquetador_real(jwks_de_django):
     uv = shutil.which("uv")
     if uv is None or not (MAQUETADOR / "uv.lock").exists():
         pytest.skip("Hace falta uv y el proyecto maquetador/ (en el CI, su uv sync)")
-    with socket.socket() as s:
-        s.bind(("127.0.0.1", 0))
-        destino = f"127.0.0.1:{s.getsockname()[1]}"
+    puertos = []
+    for _ in range(2):
+        with socket.socket() as s:
+            s.bind(("127.0.0.1", 0))
+            puertos.append(s.getsockname()[1])
+    destino = f"localhost:{puertos[0]}"  # el nombre de su certificado
     entorno = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {
-        "MAQUETADOR_DIRECCION": destino,
+        "MAQUETADOR_DIRECCION": f"127.0.0.1:{puertos[0]}",
+        "MAQUETADOR_DIRECCION_SALUD": f"127.0.0.1:{puertos[1]}",
+        "MAQUETADOR_TLS_DIR": str(pki.directorio() / "maquetador"),
         "MAQUETADOR_PROCESOS": "1",
         "MAQUETADOR_EMISOR": settings.OAUTH2_PROVIDER["OIDC_ISS_ENDPOINT"],  # el `iss` de los tokens de servicio
         "MAQUETADOR_JWKS_URL": jwks_de_django,
@@ -101,7 +111,7 @@ def maquetador_real(jwks_de_django):
         env=entorno,  # sus logs, con los de pytest
     )
     try:
-        with grpc.insecure_channel(destino) as canal:
+        with grpc.secure_channel(destino, credenciales.del_canal(tls_de_servicio())) as canal:
             grpc.channel_ready_future(canal).result(timeout=60)  # hasta que escucha (uv sync y el pool, la 1.ª vez)
         yield destino
     finally:
@@ -124,6 +134,7 @@ def test_el_pdf_por_grpc_dice_lo_mismo_que_el_local(hogar_con_datos, maquetador_
         circuito=circuito,
         tokens=gastos_backend,  # el token, del authorization server de Django (private_key_jwt)
         audiencia=settings.MAQUETADOR_AUDIENCIA,
+        tls=tls_de_servicio(),  # y el certificado de gastos-backend (módulo 120)
     ).pdf(datos, "es")
 
     assert texto_pdf(remoto) == texto_pdf(local)
@@ -150,7 +161,12 @@ def test_la_seccion_de_estadisticas_dice_lo_mismo_por_los_dos_caminos(
     with time_machine.travel(AHORA, tick=False):
         local = texto_pdf(MaquetadorWeasyPrint().pdf(datos, "es"))
     remoto = MaquetadorGrpc(
-        maquetador_real, timeout=20, circuito=circuito, tokens=gastos_backend, audiencia=settings.MAQUETADOR_AUDIENCIA
+        maquetador_real,
+        timeout=20,
+        circuito=circuito,
+        tokens=gastos_backend,
+        audiencia=settings.MAQUETADOR_AUDIENCIA,
+        tls=tls_de_servicio(),
     ).pdf(datos, "es")
 
     assert texto_pdf(remoto) == local
@@ -186,10 +202,31 @@ def test_el_maquetador_de_verdad_no_acepta_un_token_de_otra_audiencia(hogar_con_
     datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
     de_estadisticas = gastos_backend.token("https://estadisticas.gastos.internal", frozenset({"estadisticas:informes"}))
 
-    with grpc.insecure_channel(maquetador_real) as canal, pytest.raises(grpc.RpcError) as e:
+    canal = grpc.secure_channel(maquetador_real, credenciales.del_canal(tls_de_servicio()))
+    with canal, pytest.raises(grpc.RpcError) as e:
         llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
             a_peticion(datos, "es"), metadata=[("authorization", f"Bearer {de_estadisticas}")], timeout=20
         )
         list(llamada)
 
     assert e.value.code() is grpc.StatusCode.UNAUTHENTICATED
+
+
+@pytest.mark.django_db
+def test_el_maquetador_de_verdad_no_acepta_otro_certificado_aunque_el_token_valga(
+    hogar_con_datos, maquetador_real, gastos_backend, tmp_path
+):
+    """Módulo 120: un token bueno (robado, digamos) desde una conexión con el certificado válido de OTRO servicio de la
+    CA: el maquetador mira quién se conecta, PERMISSION_DENIED."""
+    hogar, _ = hogar_con_datos
+    datos = DatosDelInformeEnFinanzas().del_mes(hogar.pk, Mes.de(OCT))
+    token = gastos_backend.token(settings.MAQUETADOR_AUDIENCIA, frozenset({"maquetador:maquetar"}))
+    otro = TlsDeServicio(pki.emitir_en(tmp_path, "estadisticas-consumidor"))
+
+    with grpc.secure_channel(maquetador_real, credenciales.del_canal(otro)) as canal, pytest.raises(grpc.RpcError) as e:
+        llamada = pb_grpc.MaquetadorServiceStub(canal).MaquetarInforme(
+            a_peticion(datos, "es"), metadata=[("authorization", f"Bearer {token}")], timeout=20
+        )
+        list(llamada)
+
+    assert e.value.code() is grpc.StatusCode.PERMISSION_DENIED
```

## 5. Estadísticas: el *listener* interno con mTLS

En el 119, el *endpoint* interno (`/estadisticas/v1/interno/hogares/{id}/resumen-informe`) vivía en la API pública de estadísticas, detrás de una regla de Caddy que no lo publicaba. Ahora vive **en otro proceso y otro puerto**, que solo habla mTLS.

### 5.1 Los ajustes, el `.env.example` y las dependencias

```diff
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
index 98defd9..a45af8e 100644
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -1,6 +1,7 @@
 # estadisticas/ajustes.py — configuración por variables de entorno (o un .env junto a pyproject.toml), con
 # pydantic-settings (módulo 85). Solo la leen el composition root y la infraestructura (módulo 89).
 from functools import lru_cache
+from pathlib import Path
 
 from pydantic import SecretStr
 from pydantic_settings import BaseSettings, SettingsConfigDict
@@ -29,6 +30,14 @@ class Ajustes(BaseSettings):
     oauth_emisor: str = "http://localhost:8000/api/oauth"  # el `iss` exacto: OAUTH_ISSUER de Django
     oauth_jwks_url: str = "http://localhost:8000/api/oauth/.well-known/jwks.json"
     oauth_audiencia: str = "https://estadisticas.gastos.internal"  # el `resource` que pide Django: el `aud`
+    # Módulo 120: los endpoints internos se sirven SOLO en su listener, con mTLS (python -m estadisticas.interno): ni
+    # siquiera existen en la API pública (la de Caddy). Su certificado de servidor y las CA de confianza, en un
+    # directorio con ca.crt, tls.crt y tls.key (infra/ca/crear.py); sin él, el listener no arranca
+    interno_host: str = "127.0.0.1"
+    interno_puerto: int = 8443
+    interno_tls_dir: Path | None = None  # desarrollo: ../infra/local/ca/estadisticas; en la imagen, /run/tls
+    # Quién puede conectar (el SAN de su certificado de cliente), además de su token
+    interno_clientes: frozenset[str] = frozenset({"gastos-backend"})
     # Ejercicio 1 del 119: la introspección (RFC 7662) de las operaciones de alto riesgo. Sin URL, esas operaciones
     # no se hacen (503). Estadísticas pregunta como cliente `estadisticas` (scope introspection) con su secreto
     oauth_introspeccion_url: str = ""  # http://web:8000/api/oauth/introspect/
```

```diff
diff --git a/estadisticas/.env.example b/estadisticas/.env.example
index 2ed5d54..9abf51e 100644
--- a/estadisticas/.env.example
+++ b/estadisticas/.env.example
@@ -3,3 +3,6 @@ DATABASE_URL=postgresql+psycopg://gastos:gastos@localhost:5432/estadisticas
 KAFKA_BOOTSTRAP_SERVERS=localhost:9092
 # Las claves públicas de Django, de su JWKS (con el backend arrancado)
 JWT_JWKS_URL=http://localhost:8000/api/v1/auth/jwks/
+# Módulo 120: el listener interno (python -m estadisticas.interno, https://localhost:8443) con mTLS: su certificado y
+# la CA de desarrollo (uv run infra/ca/crear.py desarrollo, desde la raíz)
+INTERNO_TLS_DIR=../infra/local/ca/estadisticas
```

En tu `estadisticas/.env` (el que copiaste en el 85), la misma línea: `INTERNO_TLS_DIR=../infra/local/ca/estadisticas`. Sin ella, `python -m estadisticas.interno` no arranca ("INTERNO_TLS_DIR: el directorio…").

`cryptography` (para leer el SAN del certificado del cliente y la caducidad) y `interno` como punto de entrada en el contrato de capas de import-linter:

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
index 6c5aaba..d4ca2ac 100644
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -8,6 +8,7 @@ dependencies = [
     "boto3>=1.43",
     "certifi>=2025.1",
     "confluent-kafka>=2.16",
+    "cryptography>=46", # módulo 120: el certificado de cliente (su SAN) y la caducidad
     "fastapi>=0.159.1",
     "opentelemetry-exporter-otlp-proto-http>=1.45.1",
     "opentelemetry-instrumentation-fastapi>=0.66b1",
@@ -77,7 +78,7 @@ name = "estadisticas: cada capa solo importa las de debajo"
 type = "layers"
 containers = ["estadisticas"]
 layers = [
-    "api | consumidor | reconstruir | reintentar", # puntos de entrada del proceso (uvicorn, python -m)
+    "api | interno | consumidor | reconstruir | reintentar", # puntos de entrada del proceso (uvicorn, python -m)
     "infrastructure.api | infrastructure.consumer | infrastructure.cli", # adapters de entrada (HTTP, Kafka, línea de comandos)
     "infrastructure.container", # composition root: monta los use cases con los adapters de salida
     "infrastructure.telemetry", # adapter de salida (trazas) que instrumenta la base de datos
```

Como en el maquetador, `estadisticas/uv.lock` cambia con la dependencia nueva: súbelo con ella.

### 5.2 Por qué un *listener* aparte

| | Las rutas internas en la API pública, detrás de una regla de Caddy (119) | **Un *listener* aparte con mTLS** (`python -m estadisticas.interno`) |
|---|---|---|
| Si Caddy se configura mal | Las rutas internas quedan publicadas (con su JWT, pero publicadas) | **No existen** en la API pública: no hay nada que publicar por error |
| TLS | Caddy termina el TLS público; de Caddy a uvicorn, en claro | **De extremo a extremo** hasta el proceso que tiene la ruta |
| Configuración de TLS | Una para todo | La pública (Caddy) y la interna (mTLS, TLS 1.3, nuestra CA), cada una la suya |
| Escalar y reiniciar | Juntas | Por separado |
| Coste | — | Un proceso más (con un límite de 192 MB en producción) |

¿Y un *proxy* (Caddy, Envoy) delante con el mTLS? Haría el *handshake*, pero el último salto, del *proxy* al proceso, iría en claro (o habría que repetir el mTLS), y el *proxy* tendría que contarle a la aplicación quién se conectó en una cabecera, con todo lo que eso implica (el ejercicio 1 lo hace para otra cosa, y se ve el cuidado que pide). Con uvicorn y sus opciones de TLS, el certificado llega hasta quien lo necesita.

### 5.3 `ProtocoloConCertificado`: la extensión TLS de ASGI

🔎 **uvicorn hace el mTLS entero** (`ssl_cert_reqs=CERT_REQUIRED` con nuestras CA: sin un certificado válido, el *handshake* no termina), **pero no le dice a la aplicación quién se conectó**: no implementa la [extensión TLS de ASGI](https://asgi.readthedocs.io/en/latest/specs/tls.html), que es la forma estándar de pasar el certificado del cliente en `scope["extensions"]["tls"]`. Comprobado con uvicorn 0.54. Esta clase es el protocolo HTTP de uvicorn más esa extensión, en un paquete nuevo, `estadisticas/estadisticas/infrastructure/api/tls/` (con su `__init__.py` vacío):

```python
# estadisticas/infrastructure/api/tls/protocolo_con_certificado.py — el certificado del cliente, para la aplicación
# (módulo 120)
#
# uvicorn hace el mTLS entero (ssl_cert_reqs=CERT_REQUIRED con nuestras CA: sin un certificado válido, el handshake no
# termina), pero no le cuenta a la aplicación QUIÉN se conectó: no implementa la extensión TLS de ASGI
# (https://asgi.readthedocs.io/en/latest/specs/tls.html). Este protocolo es el de uvicorn más esa extensión: en cada
# conexión lee el certificado verificado del socket y lo deja en scope["extensions"]["tls"] de cada petición
# (client_cert_chain, client_cert_name, tls_version). Así la dependencia que comprueba la identidad
# (cliente_con_certificado.py) solo lee ASGI estándar: si uvicorn la implementa algún día, esta clase sobra.
import asyncio
import ssl

from uvicorn.protocols.http.auto import AutoHTTPProtocol

VERSIONES = {"TLSv1.2": 0x0303, "TLSv1.3": 0x0304}


class ProtocoloConCertificado(AutoHTTPProtocol):  # type: ignore[misc, valid-type]
    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        tls = extension_tls(transport.get_extra_info("ssl_object"))
        app = self.app

        async def con_tls(scope, receive, send):
            if tls is not None and scope["type"] in ("http", "websocket"):
                scope.setdefault("extensions", {})["tls"] = tls
            await app(scope, receive, send)

        self.app = con_tls


def extension_tls(ssl_object: ssl.SSLObject | None) -> dict | None:
    if ssl_object is None:
        return None
    der = ssl_object.getpeercert(binary_form=True)  # solo si se verificó (CERT_REQUIRED): si no, None
    sujeto = ssl_object.getpeercert() or {}
    nombre = ",".join(f"{k}={v}" for rdn in reversed(sujeto.get("subject", ())) for k, v in rdn) or None
    return {
        "server_cert": None,
        "client_cert_chain": [ssl.DER_cert_to_PEM_cert(der)] if der else [],
        "client_cert_name": nombre,
        "client_cert_error": None,
        "tls_version": VERSIONES.get(ssl_object.version()),
        "cipher_suite": None,  # el ssl de Python da el nombre, no el número IANA que pide la especificación
    }
```

- **En cada conexión**, lee el certificado ya verificado del *socket* (`getpeercert(binary_form=True)`) y envuelve la aplicación para que cada petición de esa conexión lleve la extensión.
- **La dependencia que comprueba la identidad solo lee ASGI estándar**: si uvicorn la implementa algún día, esta clase sobra y nada más cambia.

### 5.4 Quién se conecta, la aplicación interna y el proceso

La identidad del certificado, en una dependencia de FastAPI. Un certificado válido de otro servicio da **403 sin llegar a mirar el *token***:

```python
# estadisticas/infrastructure/api/dependencies/cliente_con_certificado.py — QUIÉN se conecta al listener interno: la
# identidad del certificado de cliente (módulo 120)
#
# El handshake (uvicorn, CERT_REQUIRED) ya ha comprobado que el certificado es de NUESTRA CA, está vigente y el cliente
# tiene su clave. Pero la CA firma los de todos los servicios: aquí se mira que sea uno de los permitidos (su SAN DNS,
# gastos-backend). Es la identidad de TRANSPORTE; el token de servicio (servicio_actual.py) sigue siendo la de
# APLICACIÓN. Un certificado válido de otro servicio: 403, sin llegar a mirar el token.
import logging
from typing import Annotated

from cryptography import x509
from fastapi import Depends, HTTPException, Request, status

from estadisticas.ajustes import Ajustes, ajustes

logger = logging.getLogger(__name__)


def identidades(pem: str) -> set[str]:
    certificado = x509.load_pem_x509_certificate(pem.encode())
    try:
        san = certificado.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return set()
    return set(san.get_values_for_type(x509.DNSName))


def cliente_con_certificado(request: Request, a: Annotated[Ajustes, Depends(ajustes)]) -> str:
    """La identidad (de entre las permitidas) del certificado con el que se conectó el cliente."""
    tls = request.scope.get("extensions", {}).get("tls") or {}
    cadena = tls.get("client_cert_chain") or []
    if not cadena:  # sin TLS o sin certificado: el listener interno no debería dejarlo llegar aquí
        logger.warning("Petición interna sin certificado de cliente: %s", request.url.path)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta el certificado de cliente")
    suyas = identidades(cadena[0])
    permitidas = suyas & a.interno_clientes
    if not permitidas:
        logger.warning("Certificado de %s en %s: no es un cliente permitido", sorted(suyas), request.url.path)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "El certificado no es de un cliente permitido")
    return min(permitidas)
```

Dos aplicaciones FastAPI, cada una en su proceso: la pública de siempre y la interna, con el *router* interno del 119 y la dependencia del certificado para todas sus rutas. Sin documentación ni OpenAPI publicados. La interna registra la métrica de caducidad (`estadisticas/estadisticas/infrastructure/metrics/caducidad.py`, unas 40 líneas, de §9.1): créala ya, copiándola de §9.1, para que `app.py` y los tests de esta sección se importen.

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/app.py b/estadisticas/estadisticas/infrastructure/api/app.py
index a26bffb..bf2cb67 100644
--- a/estadisticas/estadisticas/infrastructure/api/app.py
+++ b/estadisticas/estadisticas/infrastructure/api/app.py
@@ -1,25 +1,32 @@
-# estadisticas/infrastructure/api/app.py — la aplicación FastAPI: el router principal (módulos 85 y 89)
+# estadisticas/infrastructure/api/app.py — las aplicaciones FastAPI: los routers montados (módulos 85, 89 y 120)
 #
-# Como config/api_v1.py en el monolito, solo MONTA: la telemetría, cada versión de la API con su prefijo y los
-# exception handlers. Ni un endpoint.
+# Como config/api_v1.py en el monolito, solo MONTAN: la telemetría, cada versión de la API con su prefijo y los
+# exception handlers. Ni un endpoint. Dos aplicaciones, cada una en su proceso y su puerto:
+# - crear_app: la API pública (la de Angular, detrás de Caddy), con el JWT de la SPA;
+# - crear_app_interna (módulo 120): los endpoints para otros servicios, solo con mTLS (python -m estadisticas.interno).
+#   En la pública ni existen: una ruta que no está no se puede publicar por error.
 from collections.abc import AsyncIterator
 from contextlib import asynccontextmanager
 
-from fastapi import FastAPI
+from fastapi import Depends, FastAPI
 
 from estadisticas.ajustes import ajustes
 from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
+from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
 from estadisticas.infrastructure.api.exceptions.mes_mal_formado_handler import mes_mal_formado
 from estadisticas.infrastructure.api.v1.router import router as v1
+from estadisticas.infrastructure.api.v1.routers import interno_router
 from estadisticas.infrastructure.api.v2.router import router as v2
 from estadisticas.infrastructure.database.sql import sqlalchemy_setup
+from estadisticas.infrastructure.metrics import caducidad
 from estadisticas.infrastructure.metrics.retraso_consumidor import registrar_metrica
 from estadisticas.infrastructure.telemetry import telemetria
 
 
 @asynccontextmanager
 async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
-    """El motor asíncrono nace con la aplicación, dentro de su event loop, y se cierra con ella."""
+    """El motor asíncrono nace con la aplicación, dentro de su event loop, y se cierra con ella (las dos aplicaciones,
+    cada una en su proceso)."""
     sqlalchemy_setup.iniciar()
     yield
     await sqlalchemy_setup.cerrar()
@@ -43,3 +50,24 @@ def crear_app() -> FastAPI:
     app.add_exception_handler(MesMalFormadoException, mes_mal_formado)
     telemetria.instrumentar_api(app)
     return app
+
+
+def crear_app_interna() -> FastAPI:
+    """Los endpoints internos (/estadisticas/v1/interno/…): cada petición, de una conexión con el certificado de un
+    cliente permitido (la dependencia del router) y con su token de servicio (la de cada endpoint)."""
+    if telemetria.configurar("estadisticas-interno") and ajustes().interno_tls_dir:
+        caducidad.registrar(ajustes().interno_tls_dir)  # los días que le quedan a su certificado (alerta a 14)
+    app = FastAPI(
+        title="Estadísticas de Gastos (interno)",
+        version="1.0",
+        docs_url=None,
+        openapi_url=None,
+        redoc_url=None,
+        lifespan=ciclo_de_vida,
+    )
+    app.include_router(
+        interno_router.router, prefix="/estadisticas/v1", dependencies=[Depends(cliente_con_certificado)]
+    )
+    app.add_exception_handler(MesMalFormadoException, mes_mal_formado)
+    telemetria.instrumentar_api(app)
+    return app
```

El *router* interno sale de la API pública:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/v1/router.py b/estadisticas/estadisticas/infrastructure/api/v1/router.py
index c205bc7..e5b92a9 100644
--- a/estadisticas/estadisticas/infrastructure/api/v1/router.py
+++ b/estadisticas/estadisticas/infrastructure/api/v1/router.py
@@ -6,7 +6,6 @@ from fastapi import APIRouter
 
 from estadisticas.infrastructure.api.v1.routers import (
     dias_semana_router,
-    interno_router,
     salud_router,
     sin_revisar_router,
     tendencia_router,
@@ -17,4 +16,4 @@ router.include_router(salud_router.router)
 router.include_router(tendencia_router.router)
 router.include_router(dias_semana_router.router)
 router.include_router(sin_revisar_router.router)
-router.include_router(interno_router.router)  # módulo 119: para otros servicios (el informe de Django)
+# Los internos (para otros servicios: el informe de Django) no están aquí: los sirve app.crear_app_interna (módulo 120)
```

Y el comentario del `Caddyfile` del 119, que decía por dónde llama Django a esas rutas:

```diff
diff --git a/infra/Caddyfile b/infra/Caddyfile
--- a/infra/Caddyfile
+++ b/infra/Caddyfile
@@ -47,8 +47,9 @@
 	handle @vercel {
 		# Para Django, UNA sola IP: la del navegador (NUM_PROXIES = 1). Sin esto, Caddy pondría la de quien le
 		# conecta (Vercel) y el throttling contaría a todos los usuarios como uno.
-		# Módulo 119: los endpoints internos de estadísticas son para otros servicios, por la red interna (Django
-		# llama a estadisticas-api:8000). Desde fuera ni existen, además de pedir un JWT de servicio
+		# Módulo 119: los endpoints internos de estadísticas son para otros servicios, por la red interna (desde el
+		# 120, Django los llama en estadisticas-interno:8443, con mTLS). Desde fuera ni existen, además de pedir un
+		# JWT de servicio
 		handle /estadisticas/v1/interno/* {
 			respond 404
 		}
```

Y el proceso, con la configuración de uvicorn en una función (`configuracion`) que usan el arranque y los tests: TLS 1.3, certificado de cliente obligatorio de nuestras CA y el protocolo de §5.3. Sin directorio de TLS, no arranca:

```python
# estadisticas/interno.py — el listener INTERNO, con mTLS: `python -m estadisticas.interno` (módulo 120)
#
# Los endpoints para otros servicios (/estadisticas/v1/interno/…), en su propio proceso y su propio puerto (8443), con
# TLS y certificado de cliente OBLIGATORIO. La API pública (uvicorn estadisticas.api:app, detrás de Caddy) no cambia.
#
# Por qué un proceso aparte y no un segundo puerto en el de la API pública: las rutas internas no existen en la pública
# (ni un error de Caddy las publica), cada una tiene su configuración de TLS (Caddy termina el TLS público; aquí, mTLS
# extremo a extremo) y se escalan y reinician por separado. Cuesta un proceso (unos 130 MB de memoria con OpenTelemetry
# y los logs por OTLP: 126 MB medidos con docker stats). Y por qué uvicorn con sus opciones de TLS y no un proxy delante
# (Caddy, Envoy): el TLS llega hasta el proceso que tiene la ruta; con un proxy, el último salto iría en claro o habría
# que repetir el mTLS.
import logging
import ssl

import uvicorn

from estadisticas.ajustes import ajustes
from estadisticas.infrastructure.api.app import crear_app_interna
from estadisticas.infrastructure.api.tls.protocolo_con_certificado import ProtocoloConCertificado

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = crear_app_interna()


def configuracion(**cambios) -> uvicorn.Config:
    """La de uvicorn: TLS 1.3, certificado de cliente obligatorio y de nuestras CA, y el protocolo que le cuenta a la
    aplicación quién se conectó. Sin su directorio de TLS, no hay listener (no existe un modo sin TLS)."""
    a = ajustes()
    if a.interno_tls_dir is None:
        raise SystemExit("INTERNO_TLS_DIR: el directorio con ca.crt, tls.crt y tls.key (infra/ca/crear.py)")
    d = a.interno_tls_dir
    faltan = [n for n in ("ca.crt", "tls.crt", "tls.key") if not (d / n).is_file()]
    if faltan:
        raise SystemExit(f"INTERNO_TLS_DIR={d}: faltan {', '.join(faltan)}")

    def contexto(_config, por_defecto) -> ssl.SSLContext:
        c = por_defecto()
        c.minimum_version = ssl.TLSVersion.TLSv1_3  # entre servicios propios no hay clientes antiguos
        return c

    return uvicorn.Config(
        app,
        **(
            {
                "host": a.interno_host,
                "port": a.interno_puerto,
                "http": ProtocoloConCertificado,
                "ssl_certfile": d / "tls.crt",
                "ssl_keyfile": d / "tls.key",
                "ssl_ca_certs": d / "ca.crt",
                "ssl_cert_reqs": ssl.CERT_REQUIRED,
                "ssl_context_factory": contexto,
                "log_level": "info",
            }
            | cambios
        ),
    )


def main() -> None:
    uvicorn.Server(configuracion()).run()


if __name__ == "__main__":
    main()
```

`ssl_context_factory` recibe la configuración y la función que construye el contexto por defecto de uvicorn: se usa la de uvicorn (que ya carga el certificado, la clave y las CA) y solo se sube la versión mínima.

### 5.5 Django → estadísticas por HTTPS

El *adapter* del 119 recibe el `TlsDeServicio` y lo pasa a httpx como `verify=` (httpx 0.28 desaconseja `cert=`: el contexto lleva las CA y el certificado del cliente a la vez):

```diff
diff --git a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
index b640619..3f468a9 100644
--- a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
+++ b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
@@ -6,6 +6,8 @@
 # GET /estadisticas/v1/interno/hogares/{id}/resumen-informe?mes=AAAA-MM, y lo fija Pact (tests/contratos/).
 #
 # Lo que añade una llamada por la red:
+# - mTLS (módulo 120): el certificado de cliente de gastos-backend, y el de estadísticas comprobado con nuestras CA (y
+#   su nombre); el endpoint interno solo se sirve así, en su propio puerto;
 # - el token, en cada petición, con AuthDeServicio (httpx.Auth, de core): un 401 invalid_token lo tira y repite UNA vez;
 # - un timeout corto (2 s): es una sección del informe, no el informe;
 # - reintentos SOLO de lo transitorio (no se pudo conectar, se agotó el tiempo, 502/503/504), con backoff exponencial y
@@ -29,6 +31,7 @@ from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
 from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
+from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
 from informes.domain.read_models.datos_del_informe import (
@@ -55,6 +58,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
         tokens: ITokenDeServicio,
         audiencia: str,
         circuito: CircuitBreaker,
+        tls: TlsDeServicio | None = None,  # None: sin certificado de cliente (solo los tests con un transporte propio)
         timeout: float = 2.0,
         intentos: int = 3,
         espera: float = 0.2,  # el máximo del primer reintento; se dobla en cada uno
@@ -64,6 +68,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
     ):
         self.url, self.circuito, self.timeout, self.intentos, self.espera = url, circuito, timeout, intentos, espera
         self.auth = AuthDeServicio(tokens, audiencia, SCOPES)
+        self._verify = tls.contexto_ssl if tls else True
         self._transporte, self._dormir, self._azar = transporte, dormir, azar
 
     def del_mes(self, hogar_id: int, mes: Mes) -> EstadisticasDelInforme:
@@ -80,10 +85,15 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
             raise EstadisticasNoDisponiblesException(f"{self.url}: respuesta inesperada") from e
 
     def _pedir(self, hogar_id: int, mes: Mes) -> dict:
+        detalle = ""
         for intento in range(1, self.intentos + 1):
             try:
                 with httpx.Client(
-                    base_url=self.url, auth=self.auth, timeout=self.timeout, transport=self._transporte
+                    base_url=self.url,
+                    auth=self.auth,
+                    timeout=self.timeout,
+                    verify=self._verify,
+                    transport=self._transporte,
                 ) as http:
                     r = http.get(RUTA.format(hogar_id=hogar_id), params={"mes": str(mes)})
                 motivo = f"HTTP {r.status_code}"
@@ -95,7 +105,8 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
                     logger.error("Estadísticas %s: %s %s", self.url, r.status_code, r.text[:200])
                     raise EstadisticasNoDisponiblesException(f"{self.url}: {motivo}")
             except httpx.TransportError as e:  # no se pudo conectar, se agotó el tiempo, se cortó…
-                motivo = type(e).__name__
+                # (también un handshake de TLS que no termina: un certificado que el otro lado no acepta)
+                motivo, detalle = type(e).__name__, str(e)
             except TokenDeServicioNoDisponibleException:  # sin token tampoco se puede llamar: transitorio
                 motivo = "sin token de servicio"
             except TokenDeServicioRechazadoException as e:
@@ -103,7 +114,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
                 raise EstadisticasNoDisponiblesException(f"{self.url}: token rechazado") from e
             if intento < self.intentos:
                 self._dormir(self._azar(0, self.espera * 2 ** (intento - 1)))  # full jitter
-        logger.warning("Estadísticas %s: %s tras %s intentos", self.url, motivo, self.intentos)
+        logger.warning("Estadísticas %s: %s tras %s intentos %s", self.url, motivo, self.intentos, detalle)
         raise Transitorio(motivo)
 
 
```

🔎 **Con TLS 1.3, el cliente rechazado solo ve la conexión cortada.** En TLS 1.3, el cliente da el *handshake* por terminado cuando manda su `Finished`; el servidor comprueba el certificado del cliente **después**. Si no lo acepta, corta, y lo que ve httpx es un error al leer la respuesta (`ReadError` o `RemoteProtocolError`), no un error de TLS con su motivo. El porqué está en el *log* del servidor. Por eso el *adapter* guarda el texto del error de transporte en su *log* (`detalle`): cuando es Django quien rechaza al servidor, sí aparece `CERTIFICATE_VERIFY_FAILED`. Para el *adapter*, los dos casos son transitorios (reintentos, *breaker* y la nota en el PDF): un certificado que no encaja no se arregla reintentando, pero tampoco debe tumbar el informe.

### 5.6 Los tests de estadísticas y de Django

La PKI de los tests de estadísticas, con el mismo `crear.py`:

```python
# estadisticas/tests/pki.py
"""La PKI de los tests (módulo 120), con el MISMO script que en desarrollo y en producción: infra/ca/crear.py."""

import datetime as dt
import importlib.util
import sys
from pathlib import Path

RUTA = Path(__file__).resolve().parents[2] / "infra" / "ca" / "crear.py"
_spec = importlib.util.spec_from_file_location("infra_ca_crear", RUTA)
ca = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ca  # dataclasses lo busca ahí
_spec.loader.exec_module(ca)


def crear(directorio: Path) -> dict[str, Path]:
    """El listener interno (estadisticas/, con localhost) y los clientes de los ataques, cada uno en su directorio."""
    buena, otra = ca.crear_ca("Gastos CA interna (tests)"), ca.crear_ca("Otra CA (un atacante)")
    confianza = ca.pem_certificado(buena.certificado)
    backend = ca.SERVICIOS["gastos-backend"]
    otro = ca.Perfil("estadisticas-consumidor", "otro-servicio", ("estadisticas-consumidor",), frozenset({ca.CLIENTE}))
    hace_cien_dias = dt.datetime.now(dt.UTC) - dt.timedelta(days=100)
    servidor = ca.emitir(buena, ca.SERVICIOS["estadisticas-interno"], desarrollo=True)
    casos = {
        "estadisticas": servidor,
        "backend": ca.emitir(buena, backend),
        "otra-ca": ca.emitir(otra, backend),
        "otro-servicio": ca.emitir(buena, otro),
        "caducado": ca.emitir(buena, backend, ahora=hace_cien_dias),
        "el-del-servidor": servidor,  # solo serverAuth
    }
    for nombre, emitido in casos.items():
        ca.guardar([emitido], confianza, directorio / nombre)
    return {nombre: directorio / nombre / emitido.perfil.unidad for nombre, emitido in casos.items()}
```

Los ataques, contra **uvicorn de verdad** con la configuración de `estadisticas.interno` (en un puerto libre, en un hilo), y clientes httpx con cada certificado:

```python
# estadisticas/tests/infrastructure/api/v1/test_mtls.py
"""El listener interno con mTLS (módulo 120), de verdad: uvicorn con su configuración (estadisticas.interno) en
un puerto libre, y clientes httpx con cada certificado. Sin certificado, de otra CA, caducado o el del propio
servidor (solo serverAuth): el handshake no termina y la petición ni llega. Uno válido de otro servicio: 403 aunque
el token sea bueno. El de gastos-backend con su token: 200. Y la API pública no tiene las rutas internas."""

import socket
import ssl
import threading
import time
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from estadisticas.ajustes import ajustes
from estadisticas.api import app as publica
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.tls.protocolo_con_certificado import extension_tls
from estadisticas.interno import app, configuracion
from tests import pki
from tests.fakes.reloj_fake import RelojFake

RUTA = "/estadisticas/v1/interno/hogares/1/resumen-informe?mes=2026-10"


@pytest.fixture(scope="module")
def certificados(tmp_path_factory):
    return pki.crear(tmp_path_factory.mktemp("pki"))


@pytest.fixture
def interno(certificados, monkeypatch):
    """La URL del listener interno de verdad, con el certificado del servidor de la PKI de los tests."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    monkeypatch.setattr(ajustes(), "interno_tls_dir", certificados["estadisticas"])
    llegadas = []  # cada petición que llega a un endpoint (el reloj lo pide el use case)
    app.dependency_overrides[container.reloj] = lambda: llegadas.append(1) or RelojFake(date(2026, 11, 1))
    servidor = uvicorn.Server(configuracion(port=puerto, log_level="warning"))
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    while not servidor.started:
        time.sleep(0.05)
    yield SimpleNamespace(url=f"https://localhost:{puerto}", llegadas=llegadas)
    servidor.should_exit = True
    hilo.join(5)
    app.dependency_overrides.pop(container.reloj, None)


def cliente(certificados, nombre: str | None) -> httpx.Client:
    """Confía en la CA de los tests; con el certificado de `nombre` (o sin ninguno)."""
    contexto = ssl.create_default_context(cafile=certificados["estadisticas"] / "ca.crt")
    if nombre is not None:
        d = certificados[nombre]
        contexto.load_cert_chain(d / "tls.crt", d / "tls.key")
    return httpx.Client(verify=contexto, timeout=5)


@pytest.mark.parametrize("nombre", [None, "otra-ca", "caducado", "el-del-servidor"])
def test_sin_un_certificado_de_cliente_que_valga_ni_llega_la_peticion(interno, certificados, nombre, token_de_servicio):
    with cliente(certificados, nombre) as http, pytest.raises(httpx.TransportError) as e:
        http.get(interno.url + RUTA, headers={"Authorization": f"Bearer {token_de_servicio()}"})
    # TLS 1.3: el servidor rechaza el certificado después de que el cliente termine su parte del handshake, así que el
    # cliente no lo ve al conectar sino al leer la respuesta: una conexión cortada, sin más explicación
    assert isinstance(e.value, (httpx.RemoteProtocolError, httpx.ReadError)), repr(e.value)
    assert interno.llegadas == []


def test_un_certificado_valido_de_otro_servicio_403(interno, certificados, token_de_servicio):
    with cliente(certificados, "otro-servicio") as http:
        r = http.get(interno.url + RUTA, headers={"Authorization": f"Bearer {token_de_servicio()}"})
    assert interno.llegadas == []
    assert r.status_code == 403 and r.json() == {"detail": "El certificado no es de un cliente permitido"}


def test_con_el_de_gastos_backend_y_su_token_200(interno, certificados, token_de_servicio):
    with cliente(certificados, "backend") as http:
        r = http.get(interno.url + RUTA, headers={"Authorization": f"Bearer {token_de_servicio()}"})
    assert r.status_code == 200 and r.json()["mes"] == "2026-10"


def test_el_certificado_no_sustituye_al_token(interno, certificados):
    with cliente(certificados, "backend") as http:
        r = http.get(interno.url + RUTA)
    assert r.status_code == 401 and r.json() == {"detail": "Falta el token de servicio"}


def test_sin_tls_no_hay_http(interno):
    with pytest.raises(httpx.TransportError):
        httpx.get(interno.url.replace("https://", "http://") + RUTA, timeout=5)


def test_la_api_publica_no_tiene_las_rutas_internas(token_de_servicio):
    r = TestClient(publica).get(RUTA, headers={"Authorization": f"Bearer {token_de_servicio()}"})
    assert r.status_code == 404


def test_sin_su_directorio_de_tls_el_listener_no_arranca(monkeypatch, tmp_path):
    monkeypatch.setattr(ajustes(), "interno_tls_dir", None)
    with pytest.raises(SystemExit, match="INTERNO_TLS_DIR"):
        configuracion()
    monkeypatch.setattr(ajustes(), "interno_tls_dir", tmp_path)
    with pytest.raises(SystemExit, match="faltan ca.crt, tls.crt, tls.key"):
        configuracion()


def test_sin_tls_no_hay_extension():
    assert extension_tls(None) is None
```

| Quién conecta | Lo que ve el cliente | ¿Llega al *endpoint*? |
|---|---|---|
| Sin certificado, de otra CA, caducado o el del propio servidor | Error de transporte (la conexión cortada) | No |
| Un certificado válido de otro servicio, con *token* bueno | 403 "El certificado no es de un cliente permitido" | No |
| `gastos-backend` sin *token* | 401 (119) | No |
| `gastos-backend` con su *token* | 200 | **Sí** |
| Sin TLS | Error de transporte | No |
| La API pública, a la ruta interna | 404: no existe | No |

Los tests funcionales del 119 (el *endpoint*, Pact y la introspección del ejercicio 1) usan ahora la aplicación interna con `TestClient`, que no hace *handshake*: la dependencia del certificado se sustituye por "conectado como `gastos-backend`". El mTLS se prueba en `test_mtls.py`.

```diff
diff --git a/estadisticas/tests/infrastructure/api/v1/test_interno.py b/estadisticas/tests/infrastructure/api/v1/test_interno.py
index a417ecb..ee33818 100644
--- a/estadisticas/tests/infrastructure/api/v1/test_interno.py
+++ b/estadisticas/tests/infrastructure/api/v1/test_interno.py
@@ -9,8 +9,9 @@ from decimal import Decimal
 import pytest
 from fastapi.testclient import TestClient
 
-from estadisticas.api import app
 from estadisticas.infrastructure import container
+from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
+from estadisticas.interno import app
 from tests.fakes.reloj_fake import RelojFake
 from tests.infrastructure.api.v1.test_api import movimiento
 from tests.infrastructure.conftest import _par_de_claves
@@ -25,6 +26,14 @@ def _ciclo_de_vida():
         yield
 
 
+@pytest.fixture(autouse=True)
+def conectado_con_el_certificado_de_gastos_backend():
+    """El listener interno (módulo 120), sin su TLS: el TestClient no hace handshake. El mTLS, en test_mtls.py."""
+    app.dependency_overrides[cliente_con_certificado] = lambda: "gastos-backend"
+    yield
+    app.dependency_overrides.pop(cliente_con_certificado, None)
+
+
 URL = "/estadisticas/v1/interno/hogares/1/resumen-informe"
 
 
@@ -120,5 +129,9 @@ def test_503_si_no_se_puede_comprobar(token_de_servicio, jwks):
 
 
 def test_el_token_de_servicio_no_abre_los_endpoints_de_las_personas(token_de_servicio):
-    r = cliente.get("/estadisticas/v1/hogares/1/tendencia", headers={"Authorization": f"Bearer {token_de_servicio()}"})
+    from estadisticas.api import app as publica
+
+    r = TestClient(publica).get(
+        "/estadisticas/v1/hogares/1/tendencia", headers={"Authorization": f"Bearer {token_de_servicio()}"}
+    )
     assert r.status_code == 401
```

```diff
diff --git a/estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py b/estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py
index bd9a6c0..0c51aa7 100644
--- a/estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py
+++ b/estadisticas/tests/infrastructure/api/v1/test_pact_proveedor.py
@@ -6,7 +6,8 @@ de los tests) y el verifier de Pact le repite cada petición del contrato y comp
 de cada una, el «provider state» (`given(...)`) deja la base de datos como esa interacción espera.
 
 El token no va en el contrato (caduca, y es de quien lo emite): el verifier pone uno de verdad para estadísticas en la
-cabecera Authorization de cada petición, firmado con la clave del authorization server de los tests."""
+cabecera Authorization de cada petición, firmado con la clave del authorization server de los tests. Desde el 120, la
+app del listener interno (estadisticas.interno) sin su TLS: el contrato es el HTTP; el mTLS, en test_mtls.py."""
 
 import socket
 import threading
@@ -19,9 +20,10 @@ import uvicorn
 from pact import Verifier
 from sqlalchemy import text
 
-from estadisticas.api import app
 from estadisticas.infrastructure import container
+from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor
+from estadisticas.interno import app
 from tests.fakes.reloj_fake import RelojFake
 from tests.infrastructure.api.v1.test_api import movimiento
 
@@ -32,6 +34,7 @@ PACT = Path(__file__).parents[5] / "contratos" / "pacts" / "gastos-backend-estad
 def api():
     """La API de verdad en un puerto libre, con «hoy» el 1 de noviembre de 2026 (el día del informe de octubre)."""
     app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 11, 1))
+    app.dependency_overrides[cliente_con_certificado] = lambda: "gastos-backend"
     with socket.socket() as s:
         s.bind(("127.0.0.1", 0))
         puerto = s.getsockname()[1]
@@ -44,6 +47,7 @@ def api():
     servidor.should_exit = True
     hilo.join(5)
     app.dependency_overrides.pop(container.reloj, None)
+    app.dependency_overrides.pop(cliente_con_certificado, None)
 
 
 def vaciar():
```

```diff
diff --git a/estadisticas/tests/infrastructure/api/v1/test_ejercicio_119_introspeccion.py b/estadisticas/tests/infrastructure/api/v1/test_ejercicio_119_introspeccion.py
index 9834cbf..b4ed300 100644
--- a/estadisticas/tests/infrastructure/api/v1/test_ejercicio_119_introspeccion.py
+++ b/estadisticas/tests/infrastructure/api/v1/test_ejercicio_119_introspeccion.py
@@ -12,11 +12,12 @@ import pytest
 from fastapi.testclient import TestClient
 from sqlalchemy import func, select
 
-from estadisticas.api import app
 from estadisticas.infrastructure import container
+from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
 from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
 from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
 from estadisticas.infrastructure.security.introspeccion import Introspeccion, IntrospeccionNoDisponible
+from estadisticas.interno import app
 from tests.infrastructure.api.v1.test_api import miembro, movimiento
 
 cliente = TestClient(app)
@@ -29,6 +30,14 @@ def _ciclo_de_vida():
         yield
 
 
+@pytest.fixture(autouse=True)
+def conectado_con_el_certificado_de_gastos_backend():
+    """El listener interno (módulo 120), sin su TLS: el TestClient no hace handshake. El mTLS, en test_mtls.py."""
+    app.dependency_overrides[cliente_con_certificado] = lambda: "gastos-backend"
+    yield
+    app.dependency_overrides.pop(cliente_con_certificado, None)
+
+
 # El de urllib, antes de que la fixture `jwks` (conftest) lo cambie: lo cambia en el módulo urllib.request, que es el
 # mismo para PyJWKClient y para la introspección
 BUILD_OPENER = urllib.request.build_opener
```

Y el lado de Django, contra un servidor HTTPS de verdad que exige certificado de cliente: presenta el de `gastos-backend`, **no manda el *token*** a un servidor de otra CA, caducado o con el nombre de otro servicio (y en el *log* queda `CERTIFICATE_VERIFY_FAILED`), y si su propio certificado no vale, el servidor corta y no llega nada:

```python
# backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
"""EstadisticasPorHttp con mTLS (módulo 120), contra un servidor HTTPS de verdad en un puerto libre que, como el
listener interno de estadísticas, exige un certificado de cliente de nuestra CA. Lo que se prueba es el lado de Django:
presenta el certificado de gastos-backend y comprueba el del servidor (CA, vigencia y nombre). Los ataques contra el
servidor (sin certificado, otra CA, otro servicio, caducado) están en los tests de estadísticas."""

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from django.core.cache import cache

from core.domain.vo.mes import Mes
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
from core.tests import pki
from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
from informes.tests.infrastructure.estadisticas.test_estadisticas_por_http import RESUMEN


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()


class Interno:
    """Un HTTPS que pide certificado de cliente (CERT_REQUIRED, CA de los tests) y apunta el CN de cada uno."""

    def __init__(self, tls: Path):
        self.clientes: list[str] = []
        interno = self

        class Manejador(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                sujeto = dict(x[0] for x in self.connection.getpeercert()["subject"])
                interno.clientes.append(sujeto["commonName"])
                cuerpo = json.dumps(RESUMEN).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def log_message(self, *args):
                pass

        contexto = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=pki.directorio() / "ca" / "ca.crt")
        contexto.verify_mode = ssl.CERT_REQUIRED
        contexto.load_cert_chain(tls / "tls.crt", tls / "tls.key")
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.servidor.socket = contexto.wrap_socket(self.servidor.socket, server_side=True)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.url = f"https://localhost:{self.servidor.server_port}"

    def parar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture
def interno(tmp_path):
    abiertos = []

    def _arrancar(tls: Path | None = None) -> Interno:
        s = Interno(tls or pki.directorio() / "estadisticas")
        abiertos.append(s)
        return s

    yield _arrancar
    for s in abiertos:
        s.parar()


def adapter(url: str, tls: TlsDeServicio | None = None) -> EstadisticasPorHttp:
    return EstadisticasPorHttp(
        url,
        tokens=TokensDeServicioFake(),
        audiencia="https://estadisticas.gastos.internal",
        circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
        tls=tls or TlsDeServicio(pki.directorio() / "backend"),
        dormir=lambda s: None,
    )


def test_con_mtls_presenta_el_certificado_de_gastos_backend(interno):
    servidor = interno()
    assert adapter(servidor.url).del_mes(7, Mes(2026, 10)).dia_de_mas_gasto.dia == 5
    assert servidor.clientes == ["gastos-backend"]


@pytest.mark.parametrize(
    "como",
    [
        {"identidad": "estadisticas-interno", "de": "otra"},  # su nombre, pero de otra CA
        {"identidad": "estadisticas-interno", "caducado": True},
        {"identidad": "maquetador", "desarrollo": False},  # de la CA y vigente, pero de otro servicio (otro nombre)
    ],
    ids=["otra-ca", "caducado", "otro-nombre"],
)
def test_no_manda_el_token_a_un_servidor_que_no_es_estadisticas(interno, tmp_path, como, caplog):
    if como.get("de") == "otra":
        como["de"] = pki.script().crear_ca("Otra CA (un atacante)")
    servidor = interno(pki.emitir_en(tmp_path, **como))

    with pytest.raises(EstadisticasNoDisponiblesException) as e:
        adapter(servidor.url).del_mes(7, Mes(2026, 10))

    assert e.value.motivo.endswith("ConnectError") and servidor.clientes == []  # ni llegó la petición
    assert "CERTIFICATE_VERIFY_FAILED" in caplog.text  # el porqué, en el log


def test_sin_su_certificado_de_cliente_el_servidor_corta(interno, tmp_path):
    """Un gastos-backend con un certificado de otra CA: el servidor no lo acepta (en TLS 1.3, lo dice después del
    handshake del cliente: un error al leer la respuesta). Transitorio para el adapter, y nada llega."""
    otra = pki.script().crear_ca("Otra CA (un atacante)")
    impostor = pki.emitir_en(tmp_path, "gastos-backend", de=otra)
    # Confía en nuestra CA para el servidor; su propio certificado, de la otra
    (impostor / "ca.crt").write_bytes((pki.directorio() / "ca" / "ca.crt").read_bytes())
    servidor = interno()

    with pytest.raises(EstadisticasNoDisponiblesException):
        adapter(servidor.url, TlsDeServicio(impostor)).del_mes(7, Mes(2026, 10))

    assert servidor.clientes == []


def test_el_contexto_tls_solo_confia_en_nuestras_ca_y_pide_tls_1_3():
    contexto = TlsDeServicio(pki.directorio() / "backend").contexto_ssl
    assert contexto.minimum_version is ssl.TLSVersion.TLSv1_3 and contexto.check_hostname
    assert [c["subject"] for c in contexto.get_ca_certs()] == [
        ((("organizationName", "Gastos"),), (("commonName", "Gastos CA interna (tests)"),))
    ]
```

## 6. Producción: `prod.py` y los entornos

En el 119, `prod.py` **prohibía** las dos llamadas (el *token* habría viajado en claro). Ahora las deja, con una condición: si Django va a llamar a otro servicio, **tiene que tener su certificado**, y estadísticas, por `https://`. Si falta algo, `ImproperlyConfigured` al arrancar, no con el primer informe:

```diff
diff --git a/backend/config/settings/prod.py b/backend/config/settings/prod.py
--- a/backend/config/settings/prod.py
+++ b/backend/config/settings/prod.py
@@ -1,5 +1,7 @@
 """Producción (módulo 83): lo del módulo 67, con lo propio de este proyecto."""
 
+from pathlib import Path
+
 from django.core.exceptions import ImproperlyConfigured
 
 from .base import *  # noqa: F403
@@ -126,15 +128,20 @@ MAILERS = {
 # ── IA (módulo 74): sin clave no hay tickets; que falle al arrancar, no con el primer ticket ──
 IA_API_KEY = env("IA_API_KEY")
 
-# ── Informes (módulo 118): en producción, el PDF lo hace Django ──
-# Las llamadas al maquetador ya llevan un JWT de servicio (119), pero sin TLS ese token viaja en claro por la red
-# interna: el maquetador y la sección de estadísticas entran en producción con mTLS (120)
-if INFORMES_MAQUETADOR != "local":
-    raise ImproperlyConfigured("INFORMES_MAQUETADOR: en producción, local (el maquetador aún no tiene mTLS)")
-if INFORMES_ESTADISTICAS_URL:
-    raise ImproperlyConfigured(
-        "INFORMES_ESTADISTICAS_URL: en producción, vacía (el token de servicio no viaja sin TLS hasta el 120)"
-    )
+# ── Llamadas a los otros servicios (módulos 118-120): el maquetador y la sección de estadísticas del informe ──
+# Solo con mTLS: el certificado de gastos-backend (desplegar-desde-ssm.sh lo deja en tls/backend/ y compose.prod.yaml lo
+# monta en /run/tls). Sin él, ni el canal de gRPC ni el cliente HTTPS se pueden montar: que falle al arrancar, no con
+# el primer informe. Y estadísticas, por https:// (su listener interno): por http:// el token viajaría en claro
+GASTOS_BACKEND_TLS_DIR = env("GASTOS_BACKEND_TLS_DIR", default="/run/tls")
+if INFORMES_MAQUETADOR != "local" or INFORMES_ESTADISTICAS_URL:
+    _faltan = [n for n in ("ca.crt", "tls.crt", "tls.key") if not (Path(GASTOS_BACKEND_TLS_DIR) / n).is_file()]
+    if _faltan:
+        raise ImproperlyConfigured(
+            f"GASTOS_BACKEND_TLS_DIR={GASTOS_BACKEND_TLS_DIR}: faltan {', '.join(_faltan)}. Con INFORMES_MAQUETADOR="
+            f"{INFORMES_MAQUETADOR} o INFORMES_ESTADISTICAS_URL, Django llama a otros servicios con mTLS"
+        )
+if INFORMES_ESTADISTICAS_URL and not INFORMES_ESTADISTICAS_URL.startswith("https://"):
+    raise ImproperlyConfigured("INFORMES_ESTADISTICAS_URL: https:// (el listener interno de estadísticas, con mTLS)")
 
 # ── Logs en JSON (módulo 30) ──
 LOGGING["handlers"]["consola"]["formatter"] = "json"
```

```diff
diff --git a/backend/core/tests/test_ajustes_de_produccion.py b/backend/core/tests/test_ajustes_de_produccion.py
--- a/backend/core/tests/test_ajustes_de_produccion.py
+++ b/backend/core/tests/test_ajustes_de_produccion.py
@@ -11,6 +11,8 @@ from pathlib import Path
 
 import pytest
 
+from core.tests import pki
+
 BACKEND = Path(__file__).resolve().parents[2]
 COMUNES = {
     "DJANGO_SETTINGS_MODULE": "config.settings.prod",
@@ -80,16 +82,46 @@ def test_s3_compatible_fuera_de_aws_con_sus_claves():
     assert (a["s3"]["access_key"], a["s3"]["region_name"]) == ("ak", "auto")
 
 
-@pytest.mark.parametrize(
-    ("variable", "valor"),
-    [("INFORMES_MAQUETADOR", "grpc"), ("INFORMES_ESTADISTICAS_URL", "http://estadisticas-api:8000")],
-)
-def test_sin_tls_los_tokens_de_servicio_no_salen_en_produccion(variable, valor):
-    """Módulo 119: el JWT de servicio viajaría en claro por la red interna; las dos llamadas entran con mTLS (120)."""
-    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "S3_", "DB_", "DATABASE_"))}
-    entorno |= COMUNES | {"DATABASE_URL": "postgresql://gastos@db/gastos", variable: valor}
-    salida = subprocess.run([sys.executable, "-c", LEER], cwd=BACKEND, env=entorno, capture_output=True, text=True)
-    assert salida.returncode != 0 and variable in salida.stderr
+def _arranca(**variables) -> subprocess.CompletedProcess:
+    entorno = {
+        k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "S3_", "DB_", "DATABASE_", "GASTOS_"))
+    }
+    entorno |= COMUNES | {"DATABASE_URL": "postgresql://gastos@db/gastos"} | variables
+    return subprocess.run([sys.executable, "-c", LEER], cwd=BACKEND, env=entorno, capture_output=True, text=True)
+
+
+SERVICIOS = [
+    {"INFORMES_MAQUETADOR": "grpc"},
+    {"INFORMES_MAQUETADOR": "sombra"},
+    {"INFORMES_ESTADISTICAS_URL": "https://estadisticas-interno:8443"},
+]
+
+
+@pytest.mark.parametrize("variables", SERVICIOS, ids=["grpc", "sombra", "estadisticas"])
+def test_sin_el_certificado_de_gastos_backend_no_llama_a_otros_servicios(variables, tmp_path):
+    """Módulo 120: el maquetador y estadísticas, solo con mTLS. Sin los tres archivos, no arranca."""
+    (tmp_path / "ca.crt").write_text("x")
+    for directorio in ("/no/existe", str(tmp_path)):
+        salida = _arranca(GASTOS_BACKEND_TLS_DIR=directorio, **variables)
+        assert salida.returncode != 0 and "GASTOS_BACKEND_TLS_DIR" in salida.stderr
+    assert "faltan tls.crt, tls.key" in salida.stderr
+
+
+@pytest.mark.parametrize("variables", SERVICIOS, ids=["grpc", "sombra", "estadisticas"])
+def test_con_el_certificado_de_gastos_backend_si(variables):
+    assert _arranca(GASTOS_BACKEND_TLS_DIR=str(pki.directorio() / "backend"), **variables).returncode == 0
+
+
+def test_estadisticas_solo_por_https():
+    salida = _arranca(
+        GASTOS_BACKEND_TLS_DIR=str(pki.directorio() / "backend"),
+        INFORMES_ESTADISTICAS_URL="http://estadisticas-interno:8443",
+    )
+    assert salida.returncode != 0 and "INFORMES_ESTADISTICAS_URL: https://" in salida.stderr
+
+
+def test_sin_llamar_a_otros_servicios_no_hace_falta_el_certificado():
+    assert _arranca(GASTOS_BACKEND_TLS_DIR="/no/existe").returncode == 0
 
 
 REDIRIGE = """
```

Con las variables del CI y con cada caso (`manage.py check --deploy`):

```text
$ manage.py check --deploy   (las variables del CI)
System check identified no issues (2 silenced).
$ … INFORMES_MAQUETADOR=grpc INFORMES_ESTADISTICAS_URL=https://estadisticas-interno:8443 (sin certificado)
django.core.exceptions.ImproperlyConfigured: GASTOS_BACKEND_TLS_DIR=/run/tls: faltan ca.crt, tls.crt, tls.key. Con INFORMES_MAQUETADOR=grpc o INFORMES_ESTADISTICAS_URL, Django llama a otros servicios con mTLS
$ … lo mismo con GASTOS_BACKEND_TLS_DIR=../infra/local/ca/backend
System check identified no issues (2 silenced).
$ … INFORMES_ESTADISTICAS_URL=http://estadisticas-interno:8443
django.core.exceptions.ImproperlyConfigured: INFORMES_ESTADISTICAS_URL: https:// (el listener interno de estadísticas, con mTLS)
```

Y los dos entornos, con las llamadas activadas: la sección de estadísticas del informe, por el *listener* interno, y el PDF, del maquetador por gRPC:

```diff
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
index 8113942..bc06239 100644
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -17,9 +17,14 @@ DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.tudominio.com
 WS_URL=wss://api.gastos.tudominio.com/ws/notificaciones/
 # Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
 OAUTH_ISSUER=https://gastos.tudominio.com/api/oauth
-# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio). La sección de
-# estadísticas del informe (INFORMES_ESTADISTICAS_URL) se queda apagada aquí hasta el 120: sin TLS, el token viajaría en claro
+# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio)
 OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
+# Módulo 120: los otros servicios, con mTLS (el certificado de gastos-backend, en tls/backend/: desplegar-desde-ssm.sh).
+# La sección de estadísticas del informe, del listener interno de estadísticas
+INFORMES_ESTADISTICAS_URL=https://estadisticas-interno:8443
+# Y el PDF, del maquetador por gRPC (con local, WeasyPrint dentro de Django: es cambiar esta línea)
+INFORMES_MAQUETADOR=grpc
+MAQUETADOR_GRPC_DESTINO=maquetador:50051
 WS_ORIGENES=https://gastos.tudominio.com
 
 # Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
```

```diff
diff --git a/infra/entornos/staging.env b/infra/entornos/staging.env
index e51b87d..33597fa 100644
--- a/infra/entornos/staging.env
+++ b/infra/entornos/staging.env
@@ -17,9 +17,14 @@ DJANGO_CSRF_TRUSTED_ORIGINS=https://staging.gastos.tudominio.com
 WS_URL=wss://api.staging.gastos.tudominio.com/ws/notificaciones/
 # Módulo 90: el authorization server, en el dominio de la app (Vercel reenvía /api/* a Django)
 OAUTH_ISSUER=https://staging.gastos.tudominio.com/api/oauth
-# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio). La sección de
-# estadísticas del informe (INFORMES_ESTADISTICAS_URL) se queda apagada aquí hasta el 120: sin TLS, el token viajaría en claro
+# Módulo 119: el token endpoint por la red interna (gastos-backend pide ahí sus tokens de servicio)
 OAUTH_TOKEN_URL_INTERNA=http://web:8000/api/oauth/token/
+# Módulo 120: los otros servicios, con mTLS (el certificado de gastos-backend, en tls/backend/: desplegar-desde-ssm.sh).
+# La sección de estadísticas del informe, del listener interno de estadísticas
+INFORMES_ESTADISTICAS_URL=https://estadisticas-interno:8443
+# Y el PDF, del maquetador por gRPC (con local, WeasyPrint dentro de Django: es cambiar esta línea)
+INFORMES_MAQUETADOR=grpc
+MAQUETADOR_GRPC_DESTINO=maquetador:50051
 WS_ORIGENES=https://staging.gastos.tudominio.com
 
 # Módulo 91: social login. Un cliente por entorno en cada proveedor, con su vuelta registrada EXACTA:
```

`INFORMES_MAQUETADOR=grpc` es una decisión, no una obligación: cuesta memoria en cada entorno (el maquetador, unos 300 MiB con sus dos procesos de PDF maquetando a la vez, con un límite de 512 MB, más el *listener* interno de estadísticas), y volver a `local` es cambiar esa línea (y, si quieres liberar la memoria, quitar `maquetador` de `SERVICIOS` en `desplegar.sh`). Pango sigue en la imagen de Django mientras exista el *adapter* local.

La Lambda de los tickets (86b) lee sus secretos de SSM con un prefijo: ahora, el de Django (§8):

```diff
diff --git a/backend/config/settings/lambda_.py b/backend/config/settings/lambda_.py
index 850a2d7..1e61154 100644
--- a/backend/config/settings/lambda_.py
+++ b/backend/config/settings/lambda_.py
@@ -22,7 +22,7 @@ DATABASES = {}  # ni una consulta: si algo lo intentara, ImproperlyConfigured
 CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
 
 TICKETS_API_URL = env("TICKETS_API_URL", default="")  # el origen de la API: https://api.gastos.example.com
-SSM_PREFIJO = env("SSM_PREFIJO", default="")  # /gastos/produccion
+SSM_PREFIJO = env("SSM_PREFIJO", default="")  # /gastos/produccion/backend (módulo 120: los de Django)
 SECRETOS = ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"]
 if TICKETS_LAMBDA_AUTENTICACION == "oauth":  # noqa: F405 — ejercicio 3 del 119: su clave, no el secreto compartido
     SECRETOS = ["IA_API_KEY", "TICKETS_LAMBDA_CLAVE_OAUTH"]
```

## 7. Compose: desarrollo y producción

### 7.1 Desarrollo: el maquetador como contenedor, con mTLS

El maquetador en la red interna de desarrollo (118) monta su certificado de la CA de desarrollo, igual que en producción. `grpcurl`, desde otro contenedor de esa red, con el certificado de `gastos-backend` (lo dice la cabecera):

```diff
diff --git a/compose.servicios.yaml b/compose.servicios.yaml
--- a/compose.servicios.yaml
+++ b/compose.servicios.yaml
@@ -11,12 +11,14 @@
 #
 # Y además, quién llama (módulo 119): cada llamada lleva un JWT de servicio de gastos-backend (`aud` el del maquetador,
 # scope maquetador:maquetar), y el maquetador lo comprueba con el JWKS del authorization server de Django, que pide a
-# `dev` por esta misma red (uvicorn en 0.0.0.0:8000; dev.py admite el host `dev`). Sin TLS, el token va en claro por la
-# red interna hasta el mTLS del 120: hasta entonces el maquetador no está en compose.prod.yaml, y prod.py no deja usarlo.
-# grpcurl, desde otro contenedor de la misma red (reflection, solo aquí, y también pide un token):
+# `dev` por esta misma red (uvicorn en 0.0.0.0:8000; dev.py admite el host `dev`).
+# Y con qué conexión (módulo 120): mTLS, como en producción, con la CA de desarrollo (uv run infra/ca/crear.py
+# desarrollo): el certificado del maquetador (SAN maquetador y localhost) montado en /run/tls, y Django con el de
+# gastos-backend (infra/local/ca/backend/). grpcurl, desde otro contenedor de la misma red, con ese mismo certificado
+# (reflection, solo aquí, y también pide un token):
 #   TOKEN=$(cd backend && uv run python manage.py token_de_servicio https://maquetador.gastos.internal maquetador:maquetar)
-#   docker run --rm --network gastos-dev_servicios fullstorydev/grpcurl -plaintext \
-#     -H "authorization: Bearer $TOKEN" maquetador:50051 list
+#   docker run --rm --network gastos-dev_servicios -v "$PWD/infra/local/ca/backend:/tls:ro" fullstorydev/grpcurl \
+#     -cacert /tls/ca.crt -cert /tls/tls.crt -key /tls/tls.key -H "authorization: Bearer $TOKEN" maquetador:50051 list
 services:
   maquetador:
     build: ./maquetador
@@ -25,6 +27,7 @@ services:
       MAQUETADOR_EMISOR: http://localhost:8000/api/oauth # el `iss` exacto: el OAUTH_ISSUER de Django en desarrollo
       MAQUETADOR_JWKS_URL: http://dev:8000/api/oauth/.well-known/jwks.json # sus claves, por la red interna
       MAQUETADOR_REFLECTION: "true" # solo en desarrollo: enseña el contrato
+    volumes: ["./infra/local/ca/maquetador:/run/tls:ro"] # módulo 120: su certificado (MAQUETADOR_TLS_DIR=/run/tls)
     networks: [servicios] # solo la interna: ni internet ni los demás contenedores
     expose: ["50051"] # documenta el puerto; no lo publica
     # Lo mínimo para hacer PDF: sin escribir en su sistema de archivos (salvo /tmp, en memoria: la caché de
```

### 7.2 Producción: el maquetador y `estadisticas-interno`

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -9,6 +9,9 @@ x-backend: &backend
   image: ghcr.io/${GHCR_OWNER}/gastos-backend:${VERSION:-latest}
   env_file: .env
   restart: unless-stopped
+  # Módulo 120: el certificado de cliente de gastos-backend (mTLS hacia el maquetador y estadísticas), de SSM
+  # (desplegar-desde-ssm.sh). Solo lectura; GASTOS_BACKEND_TLS_DIR=/run/tls es el valor por defecto de prod.py
+  volumes: ["./tls/backend:/run/tls:ro"]
   depends_on:
     redis: { condition: service_started }
     rabbitmq: { condition: service_healthy }
@@ -31,6 +34,7 @@ x-tras-migrar: &tras-migrar
 x-estadisticas: &estadisticas
   image: ghcr.io/${GHCR_OWNER}/gastos-estadisticas:${VERSION:-latest}
   restart: unless-stopped
+  env_file: .env.estadisticas # módulo 120: sus secretos (de /gastos/<entorno>/estadisticas/), y solo los suyos
   environment: &estadisticas-entorno
     DATABASE_URL: postgresql+psycopg://${ESTADISTICAS_DB_USUARIO}@${DB_HOST}:5432/${ESTADISTICAS_DB_USUARIO}
     DB_IAM: "true" # módulo 86: un token de IAM por conexión, con el rol de la EC2
@@ -229,6 +233,62 @@ services:
       resources:
         limits: { memory: 256m }
 
+  # Módulo 120: los endpoints para otros servicios (/estadisticas/v1/interno/), en su propio proceso, con mTLS: TLS y
+  # certificado de cliente obligatorio de la CA interna. Solo en la red interna (ni en `edge`, ni puertos publicados):
+  # Django lo llama en https://estadisticas-interno:8443 (INFORMES_ESTADISTICAS_URL, infra/entornos/)
+  estadisticas-interno:
+    <<: *estadisticas
+    environment:
+      <<: *estadisticas-entorno
+      OTEL_SERVICE_NAME: estadisticas-interno
+      INTERNO_HOST: 0.0.0.0
+      INTERNO_TLS_DIR: /run/tls
+    command: ["python", "-m", "estadisticas.interno"]
+    volumes: ["./tls/estadisticas:/run/tls:ro"]
+    expose: ["8443"]
+    healthcheck:
+      # El de la imagen es el de la API (http :8000). Aquí, que el puerto acepte conexiones: el handshake entero
+      # pediría un certificado de cliente que el healthcheck no tiene
+      test: ["CMD", "python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8443), 3).close()"]
+      interval: 30s
+      timeout: 5s
+      start_period: 10s
+    depends_on:
+      estadisticas-migrate: { condition: service_completed_successfully }
+    deploy:
+      resources:
+        limits: { memory: 192m }
+
+  # Módulo 120: el maquetador (PDF por gRPC, módulo 118), con mTLS. Solo en la red interna: ni Caddy ni Vercel lo
+  # ven. Su certificado, en ./tls/maquetador; su configuración, aquí; sus secretos (si los tiene), en .env.maquetador
+  maquetador:
+    image: ghcr.io/${GHCR_OWNER}/gastos-maquetador:${VERSION:-latest}
+    restart: unless-stopped
+    env_file: .env.maquetador
+    environment:
+      MAQUETADOR_EMISOR: ${OAUTH_ISSUER:?Falta OAUTH_ISSUER en .env} # el `iss` exacto de los tokens de servicio
+      MAQUETADOR_JWKS_URL: http://web:8000/api/oauth/.well-known/jwks.json # por la red interna
+      OTEL_ENABLED: ${OTEL_ENABLED:-false}
+      OTEL_SERVICE_NAME: maquetador
+      OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
+      OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
+    volumes: ["./tls/maquetador:/run/tls:ro"] # MAQUETADOR_TLS_DIR=/run/tls, el de la imagen
+    expose: ["50051"]
+    # Como en desarrollo (compose.servicios.yaml): sin escribir en su sistema de archivos (salvo /tmp), sin
+    # capabilities y con un tope de memoria
+    read_only: true
+    tmpfs: [/tmp]
+    cap_drop: [ALL]
+    security_opt: ["no-new-privileges:true"]
+    deploy:
+      resources:
+        # El servidor y sus dos procesos de PDF (MAQUETADOR_PROCESOS, 2 por defecto): unos 300 MiB con los dos
+        # maquetando a la vez y 360 con un mes de 500 movimientos (medido como docker stats)
+        limits: { memory: 512m }
+    logging:
+      driver: json-file
+      options: { max-size: "10m", max-file: "3" }
+
   estadisticas-consumidor: # hasta 3 réplicas (una por partición de gastos.movimientos)
     <<: *estadisticas
     environment:
```

- **Cada contenedor monta su certificado** de `./tls/<servicio>/` en `/run/tls`, de solo lectura. Los de Django (`web`, los *workers*, `beat`…) lo heredan del *anchor* `x-backend`.
- **Cada uno, su `env_file`**: Django `.env`, estadísticas `.env.estadisticas`, el maquetador `.env.maquetador` (§8).
- **El maquetador y `estadisticas-interno`, solo en la red `default`**: ni en `edge` (la de Caddy) ni con puertos publicados. Nadie de fuera de la máquina, ni el propio Caddy, llega a ellos.
- **El maquetador, como en desarrollo**: `read_only`, sin *capabilities*, `no-new-privileges` y 512 MB como mucho: con sus dos procesos de PDF maquetando a la vez son unos 300 MiB, y unos 360 con un mes de 500 movimientos (medido como `docker stats`).
- **El *healthcheck* de `estadisticas-interno` solo comprueba que el puerto acepta conexiones.** El de la imagen es el de la API pública (HTTP en el 8000), y un *handshake* completo pediría un certificado de cliente que el *healthcheck* no tiene. Es más débil que el del maquetador (que pregunta a `grpc.health.v1` por su puerto de *loopback*), y es una decisión: dice "el proceso escucha", no "responde bien".

### 7.3 `desplegar.sh`

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
index 85df743..52f5e12 100755
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -21,7 +21,7 @@ export VERSION="${NUEVA#v}"                     # v1.4.0 → 1.4.0 (la etiqueta
 COMPOSE="docker compose"                        # COMPOSE_FILE y COMPOSE_PROJECT_NAME, del .env
 # La puerta, con SU directorio y SU nombre: si no, se aplicarían el .env y el COMPOSE_PROJECT_NAME de este entorno
 EDGE="docker compose --project-directory ../edge -p gastos-edge -f ../edge/compose.edge.yaml"
-SERVICIOS="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor"  # 107: worker-asistente
+SERVICIOS="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor estadisticas-interno maquetador"  # 107: worker-asistente; 120: estadisticas-interno y maquetador
 
 echo "▶ $ENTORNO: desplegando $VERSION"
 ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver
```

## 8. Secretos por servicio

### 8.1 La plantilla: un prefijo por servicio

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -1,4 +1,7 @@
-# infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulo 86). Sin valores: es la plantilla.
+# infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulos 86 y 120). Sin valores: es la plantilla.
+# Por servicio (módulo 120): sin prefijo, los de Django (→ /gastos/<entorno>/backend/, su .env); MAQUETADOR__… y
+# ESTADISTICAS__…, los de esos servicios (→ /gastos/<entorno>/<servicio>/, su .env.<servicio>). Un contenedor solo
+# recibe los suyos. Los certificados de mTLS no van aquí: infra/aws/subir-certificados.sh (los emite con la CA)
 #   cp infra/secretos/plantilla.env infra/secretos/staging.env   # rellénalo (y lo mismo para produccion.env)
 #   sops encrypt -i infra/secretos/staging.env                    # cifrado ANTES del primer git add
 #   sops edit infra/secretos/staging.env                          # para cambiarlo después (descifra en memoria)
@@ -64,3 +67,10 @@ STAGING_PASSWORD=
 ORIGEN_SECRETO=
 # Solo mientras se rota (ejercicio 4 del 86): el valor anterior, que sigue valiendo hasta que Vercel tenga el nuevo
 # ORIGEN_SECRETO_ANTERIOR=
+
+# ── Maquetador (MAQUETADOR__…, módulo 120): de momento ninguno. Su identidad es su certificado (subir-certificados.sh)
+# y no guarda secretos: comprueba tokens con las claves públicas del JWKS ──
+
+# ── Estadísticas (ESTADISTICAS__…, módulo 120). Su base de datos, con IAM (sin contraseña) ──
+# Ejercicio 1 del 119: el secreto de su cliente de OAuth para la introspección (si se usa)
+# ESTADISTICAS__OAUTH_CLIENT_SECRET=
```

**Sin prefijo, Django.** Así las cuarenta líneas que ya tenías siguen igual; solo lo de otros servicios lleva prefijo. El maquetador no tiene secretos propios: su identidad es su certificado, y los *tokens* los comprueba con las claves **públicas** del JWKS.

### 8.2 `subir-secretos.sh`: de SOPS a SSM, por servicio

```diff
diff --git a/infra/aws/subir-secretos.sh b/infra/aws/subir-secretos.sh
index 801c63f..ee4ddc1 100755
--- a/infra/aws/subir-secretos.sh
+++ b/infra/aws/subir-secretos.sh
@@ -1,10 +1,14 @@
 #!/usr/bin/env bash
-# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulo 86).
+# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulos 86 y 120).
 #
 # SOPS sigue siendo la FUENTE (cifrada y versionada en el repositorio, con su historial y sus revisiones); SSM es
 # donde los LEEN la EC2 y la Lambda, con su rol de IAM. Ni GitHub ni la máquina tienen la clave de age.
-# Cada línea CLAVE=valor → /gastos/<entorno>/CLAVE (SecureString, cifrado con la clave aws/ssm; nivel estándar,
-# gratis). Los valores no se imprimen ni pasan por la línea de órdenes: van por la entrada estándar, en JSON.
+# Un prefijo por servicio (módulo 120), para que cada contenedor reciba SOLO lo suyo (desplegar-desde-ssm.sh):
+#   MAQUETADOR__CLAVE=valor   → /gastos/<entorno>/maquetador/CLAVE
+#   ESTADISTICAS__CLAVE=valor → /gastos/<entorno>/estadisticas/CLAVE
+#   CLAVE=valor (sin prefijo) → /gastos/<entorno>/backend/CLAVE   (Django: web, workers, beat… y la Lambda)
+# SecureString, cifrado con la clave aws/ssm; nivel estándar, gratis. Los valores no se imprimen ni pasan por la línea
+# de órdenes: van por la entrada estándar, en JSON. Los certificados de mTLS no están aquí: subir-certificados.sh.
 #   AWS_PROFILE=gastos infra/aws/subir-secretos.sh staging
 set -euo pipefail
 ENTORNO="${1:?Uso: $0 produccion|staging}"
@@ -19,9 +23,16 @@ while IFS= read -r linea; do
   valor="${linea#*=}"
   [[ $clave =~ ^[A-Z][A-Z0-9_]*$ ]] || { echo "❌ Clave no válida: $clave"; exit 1; }
   [[ -z $valor ]] && continue # vacía: ese servicio no se usa en este entorno
+  servicio=backend
+  if [[ $clave == *__* ]]; then
+    servicio=$(tr '[:upper:]' '[:lower:]' <<<"${clave%%__*}")
+    clave="${clave#*__}"
+    case "$servicio" in maquetador | estadisticas) ;; *) echo "❌ Servicio desconocido en la clave: $servicio"; exit 1 ;; esac
+  fi
+  [[ $clave == TLS_* ]] && { echo "❌ $clave: los certificados van con subir-certificados.sh"; exit 1; }
   python3 -c 'import json,sys; print(json.dumps({"Name": sys.argv[1], "Value": sys.stdin.read().removesuffix("\n"), "Type": "SecureString", "Overwrite": True}))' \
-    "/gastos/$ENTORNO/$clave" <<<"$valor" \
+    "/gastos/$ENTORNO/$servicio/$clave" <<<"$valor" \
     | aws ssm put-parameter --region "$REGION" --cli-input-json file:///dev/stdin >/dev/null
   n=$((n + 1))
 done < <(sops decrypt "infra/secretos/$ENTORNO.env")
-echo "✅ $n secretos de $ENTORNO en /gastos/$ENTORNO/ (los valores no se han mostrado)"
+echo "✅ $n secretos de $ENTORNO en /gastos/$ENTORNO/<servicio>/ (los valores no se han mostrado)"
```

Rechaza las claves `TLS_*`: los certificados no se escriben a mano en un `.env`, se emiten.

### 8.3 `subir-certificados.sh`: emitir y subir

En **tu Mac**, con `sops`, `uv` y la AWS CLI:

```bash
#!/usr/bin/env bash
# infra/aws/subir-certificados.sh — los certificados de mTLS de un entorno, emitidos y subidos a SSM (módulo 120).
#   AWS_PROFILE=gastos infra/aws/subir-certificados.sh staging      # en TU Mac, con sops, uv y la AWS CLI
#
# 1. Descifra la clave de la CA (infra/secretos/ca-<entorno>.key, SOPS) hacia la entrada estándar de infra/ca/crear.py:
#    la clave no toca el disco, y nunca sale de tu Mac.
# 2. Emite un certificado nuevo (90 días, clave nueva) para cada servicio, en un directorio temporal que se borra al
#    terminar (también si algo falla).
# 3. Sube cada uno a /gastos/<entorno>/<servicio>/TLS_CA, TLS_CERTIFICADO y TLS_CLAVE (SecureString; los valores no se
#    imprimen). desplegar-desde-ssm.sh los escribe en tls/<servicio>/ y reinicia los contenedores cuyo certificado cambió.
# Rotar = esto + desplegar. El certificado de la CA (público) está en el repositorio: infra/ca/<entorno>.crt (durante
# una rotación de la CA, con las dos: la nueva primero, que es la que firma).
set -euo pipefail
ENTORNO="${1:?Uso: $0 produccion|staging}"
case "$ENTORNO" in produccion | staging) ;; *) echo "❌ Entorno desconocido: $ENTORNO"; exit 1 ;; esac
REGION="${REGION:-eu-west-1}"
cd "$(dirname "$0")/../.."
[[ -f "infra/ca/$ENTORNO.crt" ]] || { echo "❌ Falta infra/ca/$ENTORNO.crt (crear.py ca, la primera vez: runbook)"; exit 1; }

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
sops decrypt --input-type binary --output-type binary "infra/secretos/ca-$ENTORNO.key" \
  | uv run --quiet infra/ca/crear.py emitir --ca-cert "infra/ca/$ENTORNO.crt" --ca-clave - --salida "$dir"

n=0
for servicio in "$dir"/*/; do
  servicio=$(basename "$servicio")
  for par in TLS_CA:ca.crt TLS_CERTIFICADO:tls.crt TLS_CLAVE:tls.key; do
    python3 -c 'import json,sys; print(json.dumps({"Name": sys.argv[1], "Value": open(sys.argv[2]).read(), "Type": "SecureString", "Overwrite": True}))' \
      "/gastos/$ENTORNO/$servicio/${par%%:*}" "$dir/$servicio/${par#*:}" \
      | aws ssm put-parameter --region "$REGION" --cli-input-json file:///dev/stdin >/dev/null
    n=$((n + 1))
  done
done
echo "✅ $n parámetros de TLS en /gastos/$ENTORNO/<servicio>/ (las claves no se han mostrado). Ahora, desplegar"
```

- **La clave de la CA va de `sops decrypt` a la entrada estándar de `crear.py`**: no se escribe en el disco en ningún momento.
- **Los certificados emitidos van a un `mktemp -d`** que `trap … EXIT` borra al terminar, también si algo falla.
- **Los valores van a SSM por la entrada estándar, en JSON** (como en `subir-secretos.sh`): nunca en la línea de órdenes, donde los vería `ps`.

### 8.4 `desplegar-desde-ssm.sh`: un `.env` y un `tls/` por servicio

```diff
diff --git a/infra/aws/desplegar-desde-ssm.sh b/infra/aws/desplegar-desde-ssm.sh
--- a/infra/aws/desplegar-desde-ssm.sh
+++ b/infra/aws/desplegar-desde-ssm.sh
@@ -1,7 +1,7 @@
 #!/usr/bin/env bash
-# infra/aws/desplegar-desde-ssm.sh — EN la EC2, en el directorio de un entorno (módulo 86):
+# infra/aws/desplegar-desde-ssm.sh — EN la EC2, en el directorio de un entorno (módulos 86 y 120):
 #   cd /opt/gastos/staging && ./infra/aws/desplegar-desde-ssm.sh staging
-# Lo llaman el CI (por SSM Run Command, tras dejar aquí el paquete) y el arranque de una máquina nueva. Monta el
+# Lo llaman el CI (por SSM Run Command, tras dejar aquí el paquete) y el arranque de una máquina nueva. Monta los
 # .env con la configuración del paquete (infra/entornos/<entorno>.env) y los secretos de SSM, que lee con el rol de
 # la máquina, y despliega la versión que trae el paquete (el archivo VERSION).
 set -euo pipefail
@@ -10,16 +10,59 @@ case "$ENTORNO" in produccion | staging) ;; *) echo "❌ Entorno desconocido: $E
 cd "$(dirname "$0")/../.."                      # /opt/gastos/<entorno>
 REGION="${REGION:-$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $(curl -fsS -m 2 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)" http://169.254.169.254/latest/meta-data/placement/region)}"
 
+# Un .env por servicio (módulo 120): cada contenedor recibe SOLO lo suyo (su env_file en compose.prod.yaml), y su
+# certificado de mTLS en tls/<servicio>/ (montado en /run/tls, de solo lectura). De /gastos/<entorno>/<servicio>/:
+#   backend      → .env (con la configuración de infra/entornos/<entorno>.env) y tls/backend/
+#   maquetador   → .env.maquetador y tls/maquetador/
+#   estadisticas → .env.estadisticas y tls/estadisticas/
+# Los TLS_* (los PEM, de varias líneas) van a archivos; el resto, a su .env. Cada .env lleva además la huella de su
+# certificado (TLS_HUELLA): si el certificado cambia (una rotación), cambia el .env y `docker compose up -d` recrea esos
+# contenedores, que lo leen al arrancar. Permisos: tls/ 0700 (en la máquina solo llega este usuario); dentro, 0755 y
+# 0644, para que el usuario de cada contenedor (otro uid) lea el suyo.
 umask 077
-{
-  cat "infra/entornos/$ENTORNO.env"
-  echo
-  echo "# ── Secretos: de SSM (/gastos/$ENTORNO/), al desplegar ──"
-  aws ssm get-parameters-by-path --region "$REGION" --path "/gastos/$ENTORNO/" --with-decryption --recursive \
-    --query 'Parameters[].[Name,Value]' --output text \
-    | while IFS=$'\t' read -r nombre valor; do printf '%s=%s\n' "${nombre##*/}" "$valor"; done
-} > .env.nuevo
-mv .env.nuevo .env
+python3 - "$ENTORNO" "$REGION" <<'PY'
+import hashlib, json, os, subprocess, sys
+from pathlib import Path
+
+entorno, region = sys.argv[1:]
+SERVICIOS = {"backend": ".env", "maquetador": ".env.maquetador", "estadisticas": ".env.estadisticas"}
+ARCHIVOS = {"TLS_CA": "ca.crt", "TLS_CERTIFICADO": "tls.crt", "TLS_CLAVE": "tls.key"}
+tls = Path("tls")
+tls.mkdir(mode=0o700, exist_ok=True)
+os.chmod(tls, 0o700)
+for servicio, env in SERVICIOS.items():
+    salida = subprocess.run(
+        ["aws", "ssm", "get-parameters-by-path", "--region", region, "--path", f"/gastos/{entorno}/{servicio}/",
+         "--with-decryption", "--output", "json"],
+        check=True, capture_output=True, text=True,
+    )
+    parametros = {p["Name"].rsplit("/", 1)[1]: p["Value"] for p in json.loads(salida.stdout)["Parameters"]}
+    # Antes de escribir nada: un entorno que viene del 86 tiene los secretos de Django en /gastos/<entorno>/CLAVE, y
+    # aquí solo estarían los TLS_*. Sin esto, el .env se reescribiría sin DJANGO_SECRET_KEY ni GHCR_TOKEN
+    if servicio == "backend" and "DJANGO_SECRET_KEY" not in parametros:
+        sys.exit(f"❌ /gastos/{entorno}/backend/ no tiene DJANGO_SECRET_KEY: infra/aws/subir-secretos.sh {entorno} "
+                 "(desde el módulo 120, los secretos van por servicio). El .env no se ha tocado")
+    d = tls / servicio
+    d.mkdir(exist_ok=True)
+    os.chmod(d, 0o755)
+    huella = hashlib.sha256()
+    for clave, archivo in ARCHIVOS.items():
+        if clave not in parametros:
+            sys.exit(f"❌ Falta /gastos/{entorno}/{servicio}/{clave}: infra/aws/subir-certificados.sh {entorno}")
+        valor = parametros.pop(clave)
+        huella.update(valor.encode())
+        nuevo = d / f".{archivo}.nuevo"
+        nuevo.write_text(valor)
+        os.chmod(nuevo, 0o644)
+        nuevo.replace(d / archivo)
+    lineas = []
+    if servicio == "backend":
+        lineas += [Path(f"infra/entornos/{entorno}.env").read_text(), "", f"# ── Secretos: de SSM (/gastos/{entorno}/backend/), al desplegar ──"]
+    lineas += [f"{k}={v}" for k, v in sorted(parametros.items())]
+    lineas.append(f"TLS_HUELLA={huella.hexdigest()[:16]}")  # no es un secreto: cambia cuando cambia el certificado
+    Path(f"{env}.nuevo").write_text("\n".join(lineas) + "\n")
+    os.replace(f"{env}.nuevo", env)
+PY
 # Las imágenes son privadas: un token de GitHub de SOLO lectura (read:packages), de SSM como los demás. La máquina
 # es nueva a menudo: el login no puede ser un paso a mano
 TOKEN=$(grep -E '^GHCR_TOKEN=' .env | tail -n 1 | cut -d= -f2- || true)
```

- **Python dentro del *script***: los PEM tienen varias líneas, y un `while read` de *shell* con `--output text` los rompería.
- **Sin los secretos de Django en su prefijo, el despliegue se para antes de tocar el `.env`** ("❌ /gastos/<e>/backend/ no tiene DJANGO_SECRET_KEY…"). Un entorno que viene del 86 los tiene en `/gastos/<e>/CLAVE`, sin servicio, y en `/gastos/<e>/backend/` solo estarían los `TLS_*` que sube `subir-certificados.sh`: sin la guarda, el *script* reescribiría el `.env` sin `DJANGO_SECRET_KEY` ni `GHCR_TOKEN`. La guarda está justo después de leer los parámetros de `backend`, el primer servicio.
- **Sin un certificado, el despliegue se para** ("Falta /gastos/<e>/<servicio>/TLS_CA"): mejor que arrancar un servicio que no puede hablar con nadie.
- **`TLS_HUELLA`** (los primeros 16 caracteres del SHA-256 de los tres PEM) en cada `.env`. No es un secreto: es lo que hace que **rotar recree los contenedores**. `docker compose up -d` recrea un contenedor cuando cambia su configuración, y un `env_file` que cambia es configuración que cambia. Sin la huella, el certificado nuevo estaría en el disco y los procesos seguirían con el viejo hasta su caducidad.

🔎 **Por qué el directorio en 0700 y los archivos en 0644.** Lo natural sería usar `secrets:` de Compose con `mode: 0400` y el `uid` del usuario del contenedor. Pero Compose, con `secrets:` de tipo `file:`, **hace un *bind mount* e ignora `uid`, `gid` y `mode`** (comprobado con Docker: el contenedor, que corre con otro usuario, no puede leer una clave en 0600). La solución que funciona: el directorio `tls/` en **0700** (en la máquina, solo llega el usuario que despliega) y dentro **0755/0644**, para que el usuario del contenedor lea el suyo en su volumen de solo lectura. `crear.py` usa el mismo reparto en desarrollo.

Probado con un `aws` falso que devuelve los PEM de la CA de desarrollo (los valores secretos, ocultos):

```text
$ REGION=eu-west-1 ./infra/aws/desplegar-desde-ssm.sh staging   # con un `aws` falso que devuelve los PEM de infra/local/ca
desplegar.sh VERSION=sha-1a2b3c4
tls:
total 20
drwx------ 5 root root 4096 Nov 26 11:01 .
drwxr-xr-x 4 root root 4096 Nov 26 11:01 ..
drwxr-xr-x 2 root root 4096 Nov 26 11:01 backend
drwxr-xr-x 2 root root 4096 Nov 26 11:01 estadisticas
drwxr-xr-x 2 root root 4096 Nov 26 11:01 maquetador

tls/backend/:
total 20
drwxr-xr-x 2 root root 4096 Nov 26 11:01 .
drwx------ 5 root root 4096 Nov 26 11:01 ..
-rw-r--r-- 1 root root  660 Nov 26 11:01 ca.crt
-rw-r--r-- 1 root root  745 Nov 26 11:01 tls.crt
-rw-r--r-- 1 root root  241 Nov 26 11:01 tls.key

tls/estadisticas/:
total 20
drwxr-xr-x 2 root root 4096 Nov 26 11:01 .
drwx------ 5 root root 4096 Nov 26 11:01 ..
-rw-r--r-- 1 root root  660 Nov 26 11:01 ca.crt
-rw-r--r-- 1 root root  786 Nov 26 11:01 tls.crt
-rw-r--r-- 1 root root  241 Nov 26 11:01 tls.key

tls/maquetador/:
total 20
drwxr-xr-x 2 root root 4096 Nov 26 11:01 .
drwx------ 5 root root 4096 Nov 26 11:01 ..
-rw-r--r-- 1 root root  660 Nov 26 11:01 ca.crt
-rw-r--r-- 1 root root  753 Nov 26 11:01 tls.crt
-rw-r--r-- 1 root root  241 Nov 26 11:01 tls.key
== .env
ENTORNO=staging
API_HOST=x


# ── Secretos: de SSM (/gastos/staging/backend/), al desplegar ──
DJANGO_SECRET_KEY=<oculto>
TLS_HUELLA=9906ea822d9ded15
== .env.maquetador
TLS_HUELLA=959dde7cf5a5cc33
== .env.estadisticas
OAUTH_CLIENT_SECRET=<oculto>
TLS_HUELLA=5133339d1793c080
```

Y con los secretos de Django todavía en el prefijo plano del 86 (lo que pasaría si el despliegue llegara antes de `subir-secretos.sh`):

```text
$ REGION=eu-west-1 ./infra/aws/desplegar-desde-ssm.sh staging   # aws falso: en /gastos/staging/backend/ solo los TLS_*; DJANGO_SECRET_KEY, en /gastos/staging/ (86)
❌ /gastos/staging/backend/ no tiene DJANGO_SECRET_KEY: infra/aws/subir-secretos.sh staging (desde el módulo 120, los secretos van por servicio). El .env no se ha tocado
$ echo $?
1
$ cat .env
DJANGO_SECRET_KEY=la-del-despliegue-anterior
```

La guarda tiene su test, que ejecuta el *script* en una copia con un `aws` de mentira en el `PATH`:

```python
# backend/core/tests/test_desplegar_desde_ssm.py
"""infra/aws/desplegar-desde-ssm.sh (módulo 120): con los secretos de Django aún en el prefijo plano del 86, se para
antes de tocar el .env. Contra un `aws` de mentira (un script en el PATH que contesta desde un JSON), en una copia."""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
AWS = """#!PYTHON
import json, sys
ruta = sys.argv[sys.argv.index("--path") + 1]
parametros = json.load(open(sys.argv[0] + ".json")).get(ruta, {})
print(json.dumps({"Parameters": [{"Name": ruta + k, "Value": v} for k, v in parametros.items()]}))
"""
TLS = {"TLS_CA": "ca", "TLS_CERTIFICADO": "certificado", "TLS_CLAVE": "clave"}


def _desplegar(tmp_path: Path, parametros: dict[str, dict[str, str]]) -> subprocess.CompletedProcess:
    entorno = tmp_path / "staging"
    (entorno / "infra/aws").mkdir(parents=True)
    (entorno / "infra/entornos").mkdir()
    shutil.copy(RAIZ / "infra/aws/desplegar-desde-ssm.sh", entorno / "infra/aws/")
    (entorno / "infra/entornos/staging.env").write_text("OAUTH_ISSUER=https://staging.example/api/oauth\n")
    (entorno / ".env").write_text("DJANGO_SECRET_KEY=la-del-despliegue-anterior\n")
    binarios = tmp_path / "bin"
    binarios.mkdir()
    aws = binarios / "aws"
    aws.write_text(AWS.replace("PYTHON", sys.executable))
    (binarios / "aws.json").write_text(json.dumps(parametros))
    aws.chmod(aws.stat().st_mode | stat.S_IXUSR)
    variables = {**os.environ, "PATH": f"{binarios}:{os.environ['PATH']}", "REGION": "eu-west-1"}
    return subprocess.run(
        ["bash", "infra/aws/desplegar-desde-ssm.sh", "staging"],
        cwd=entorno,
        env=variables,
        capture_output=True,
        text=True,
    )


def test_sin_los_secretos_de_django_en_su_prefijo_no_toca_el_env(tmp_path):
    """El primer despliegue del 120 con los secretos aún en /gastos/<e>/CLAVE (86): solo están los TLS_* que deja
    subir-certificados.sh. Sin la guarda, el .env se reescribiría sin DJANGO_SECRET_KEY ni GHCR_TOKEN."""
    salida = _desplegar(tmp_path, {"/gastos/staging/backend/": TLS, "/gastos/staging/": {"DJANGO_SECRET_KEY": "x"}})
    assert salida.returncode != 0
    assert "/gastos/staging/backend/ no tiene DJANGO_SECRET_KEY" in salida.stderr
    assert "subir-secretos.sh staging" in salida.stderr
    assert (tmp_path / "staging/.env").read_text() == "DJANGO_SECRET_KEY=la-del-despliegue-anterior\n"


def test_con_los_secretos_de_django_sigue(tmp_path):
    """Con DJANGO_SECRET_KEY en su prefijo, la guarda no para: escribe el .env (y se para después, en lo que aquí falta)."""
    salida = _desplegar(tmp_path, {"/gastos/staging/backend/": TLS | {"DJANGO_SECRET_KEY": "nueva"}})
    assert "no tiene DJANGO_SECRET_KEY" not in salida.stderr
    assert "DJANGO_SECRET_KEY=nueva" in (tmp_path / "staging/.env").read_text()
```

Y lo que recibe cada contenedor según `docker compose config`, con esos `.env`:

```text
$ docker compose -f compose.prod.yaml config   (con los .env de desplegar-desde-ssm.sh)
web                    DJANGO_SECRET_KEY=sí  OAUTH_CLIENT_SECRET(estadísticas)=no  TLS_HUELLA=9906ea822d9ded15  volúmenes=['backend->/run/tls:ro']  redes=['default', 'edge']
worker                 DJANGO_SECRET_KEY=sí  OAUTH_CLIENT_SECRET(estadísticas)=no  TLS_HUELLA=9906ea822d9ded15  volúmenes=['backend->/run/tls:ro']  redes=['default']
maquetador             DJANGO_SECRET_KEY=no  OAUTH_CLIENT_SECRET(estadísticas)=no  TLS_HUELLA=959dde7cf5a5cc33  volúmenes=['maquetador->/run/tls:ro']  redes=['default']
estadisticas-interno   DJANGO_SECRET_KEY=no  OAUTH_CLIENT_SECRET(estadísticas)=sí  TLS_HUELLA=5133339d1793c080  volúmenes=['estadisticas->/run/tls:ro']  redes=['default']
estadisticas-api       DJANGO_SECRET_KEY=no  OAUTH_CLIENT_SECRET(estadísticas)=sí  TLS_HUELLA=5133339d1793c080  volúmenes=[]  redes=['default', 'edge']
```

`estadisticas-api` (la pública) recibe `.env.estadisticas` (comparte el *anchor* con el interno) pero no monta ningún certificado: no llama a nadie con mTLS ni lo recibe.

### 8.5 Terraform: la Lambda y el rol de la EC2

La Lambda de los tickets lee sus dos secretos del prefijo de Django. El rol de la EC2 no cambia (ya cubría `/gastos/<entorno>/*`); su comentario dice el límite, que el §0 explica:

```diff
diff --git a/infra/terraform/tickets.tf b/infra/terraform/tickets.tf
index 361dce7..c6c5de1 100644
--- a/infra/terraform/tickets.tf
+++ b/infra/terraform/tickets.tf
@@ -127,8 +127,9 @@ data "aws_iam_policy_document" "tickets" {
   statement {
     sid     = "SusDosSecretos"
     actions = ["ssm:GetParameters"]
+    # Módulo 120: los secretos van por servicio (/gastos/<entorno>/<servicio>/); estos dos son los de Django (backend)
     resources = [for n in ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"] :
-    "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${each.key}/${n}"]
+    "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${each.key}/backend/${n}"]
   }
 }
 
@@ -155,7 +156,7 @@ resource "aws_lambda_function" "tickets" {
   environment {
     variables = {
       TICKETS_API_URL = "https://api.${each.key == "staging" ? "staging." : ""}gastos.${var.dominio}"
-      SSM_PREFIJO     = "/gastos/${each.key}" # los secretos, de SSM al arrancar: no en estas variables
+      SSM_PREFIJO     = "/gastos/${each.key}/backend" # los secretos, de SSM al arrancar: no en estas variables
     }
   }
   lifecycle {
```

```diff
diff --git a/infra/terraform/iam.tf b/infra/terraform/iam.tf
index bd4aab7..ce02a28 100644
--- a/infra/terraform/iam.tf
+++ b/infra/terraform/iam.tf
@@ -47,7 +47,10 @@ data "aws_iam_policy_document" "ec2" {
     resources = [for c in aws_sqs_queue.tickets : c.arn]
   }
   statement {
-    sid     = "SecretosDeSusEntornos" # SecureString con la clave aws/ssm: no hace falta permiso de KMS aparte
+    # SecureString con la clave aws/ssm: no hace falta permiso de KMS aparte. Módulo 120: debajo, uno por servicio
+    # (/gastos/<entorno>/<servicio>/). La máquina los lee TODOS (desplegar-desde-ssm.sh reparte a cada contenedor lo
+    # suyo): con un solo rol para la EC2 (y hop limit 2), separar de verdad por servicio pediría un rol por tarea
+    sid     = "SecretosDeSusEntornos"
     actions = ["ssm:GetParametersByPath", "ssm:GetParameters"]
     resources = flatten([for e in local.entornos : [
       "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${e}",
```

```diff
diff --git a/infra/terraform/tests/plan.tftest.hcl b/infra/terraform/tests/plan.tftest.hcl
index 3da1877..a21c0ba 100644
--- a/infra/terraform/tests/plan.tftest.hcl
+++ b/infra/terraform/tests/plan.tftest.hcl
@@ -142,6 +142,10 @@ run "tickets" {
     condition     = !contains(keys(aws_lambda_function.tickets["produccion"].environment[0].variables), "IA_API_KEY")
     error_message = "Los secretos no van en variables de entorno: los lee de SSM al arrancar"
   }
+  assert {
+    condition     = aws_lambda_function.tickets["staging"].environment[0].variables.SSM_PREFIJO == "/gastos/staging/backend"
+    error_message = "Módulo 120: la Lambda lee los secretos de Django, en su prefijo de servicio (backend)"
+  }
   assert {
     condition     = aws_sqs_queue.tickets["produccion"].visibility_timeout_seconds >= 6 * aws_lambda_function.tickets["produccion"].timeout
     error_message = "visibility timeout ≥ 6 × el timeout de la Lambda (si no, dos lecturas a la vez del mismo ticket)"
```

## 9. La caducidad: una métrica y una alerta

### 9.1 `gastos.tls.dias_restantes`, en los tres servicios

Un *gauge* observable con una serie por certificado: el del servicio (`tipo=servicio`) y cada CA de su `ca.crt` (`tipo=ca`). Se lee del disco cada vez que el SDK exporta, así que también ve un certificado que se cambió sin reiniciar. El mismo nombre en los tres servicios: **una sola alerta**.

En Django, solo lo exporta un proceso (`METRICAS_GLOBALES`, módulo 84: Beat en producción), porque todos tienen el mismo certificado:

```python
# core/infrastructure/telemetry/caducidad_tls.py — cuántos días le quedan al certificado de gastos-backend (módulo 120)
#
# Un gauge observable, gastos.tls.dias_restantes (en Prometheus, gastos_tls_dias_restantes), con una serie por
# certificado: el suyo (tipo=servicio) y cada CA de su ca.crt (tipo=ca). El mismo nombre en el maquetador y en
# estadísticas: una sola alerta de Grafana (reglas.yaml), por debajo de 14 días. Lo exporta un solo proceso (Beat, en
# producción: METRICAS_GLOBALES), porque todos los de Django tienen el mismo certificado.
import logging
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from django.conf import settings
from opentelemetry import metrics
from opentelemetry.metrics import Observation

from core.infrastructure.telemetry import telemetria

logger = logging.getLogger(__name__)
NOMBRE = "gastos.tls.dias_restantes"


def dias_restantes(directorio: Path, ahora: datetime | None = None) -> list[tuple[float, dict[str, str]]]:
    """[(días, atributos)] de tls.crt y de cada CA de ca.crt. Negativo: ya caducó."""
    ahora = ahora or datetime.now(UTC)
    medidas = []
    for archivo, tipo in (("tls.crt", "servicio"), ("ca.crt", "ca")):
        for c in x509.load_pem_x509_certificates((directorio / archivo).read_bytes()):
            dias = (c.not_valid_after_utc - ahora).total_seconds() / 86400
            cn = c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
            medidas.append((round(dias, 2), {"certificado": cn[0].value if cn else "?", "tipo": tipo}))
    return medidas


def _observar(_opciones):
    try:
        for dias, atributos in dias_restantes(Path(settings.GASTOS_BACKEND_TLS_DIR)):
            yield Observation(dias, atributos)
    except (OSError, ValueError):  # sin certificado (no se llama a otros servicios): sin dato, no un 0 falso
        logger.debug("Sin certificado de gastos-backend en %s", settings.GASTOS_BACKEND_TLS_DIR)


def registrar() -> None:
    if not telemetria.metricas_globales():
        return
    metrics.get_meter("gastos.tls").create_observable_gauge(
        NOMBRE, callbacks=[_observar], unit="{dia}", description="Días que le quedan a cada certificado de TLS"
    )
```

```diff
diff --git a/backend/core/apps.py b/backend/core/apps.py
index db2d634..3295ee0 100644
--- a/backend/core/apps.py
+++ b/backend/core/apps.py
@@ -23,6 +23,11 @@ class CoreConfig(AppConfig):
 
         configurar("gastos")
 
+        # Módulo 120: los días que le quedan al certificado de mTLS de gastos-backend (la alerta, a 14)
+        from .infrastructure.telemetry import caducidad_tls
+
+        caducidad_tls.registrar()
+
         # Módulo 85: los JWT de la SPA llevan `kid` (el TokenBackend de simplejwt, sustituido por el nuestro)
         from .infrastructure.security.token_backend_con_kid import TokenBackendConKid
 
```

En el maquetador, que hasta ahora solo exportaba trazas, su telemetría gana un `MeterProvider`:

```python
# maquetador/infrastructure/telemetry/caducidad.py — cuántos días le quedan a su certificado (módulo 120)
#
# Un gauge observable, gastos.tls.dias_restantes (en Prometheus, gastos_tls_dias_restantes), con una serie por
# certificado: el suyo (tipo=servicio) y cada CA de su ca.crt (tipo=ca). El SDK lo lee al exportar; se lee del disco
# cada vez, así que también ve un certificado que se cambió sin reiniciar. La alerta de Grafana (reglas.yaml) salta por
# debajo de 14 días: rotar es volver a emitir (infra/ca/crear.py) y desplegar.
import logging
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509

logger = logging.getLogger(__name__)
NOMBRE = "gastos.tls.dias_restantes"


def dias_restantes(directorio: Path, ahora: datetime | None = None) -> list[tuple[float, dict[str, str]]]:
    """[(días, atributos)] de tls.crt y de cada CA de ca.crt. Negativo: ya caducó."""
    ahora = ahora or datetime.now(UTC)
    medidas = []
    for archivo, tipo in (("tls.crt", "servicio"), ("ca.crt", "ca")):
        for c in x509.load_pem_x509_certificates((directorio / archivo).read_bytes()):
            dias = (c.not_valid_after_utc - ahora).total_seconds() / 86400
            cn = c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
            medidas.append((round(dias, 2), {"certificado": cn[0].value if cn else "?", "tipo": tipo}))
    return medidas


def registrar(directorio: Path) -> None:
    from opentelemetry import metrics
    from opentelemetry.metrics import Observation

    def observar(_opciones):
        try:
            for dias, atributos in dias_restantes(directorio):
                yield Observation(dias, atributos)
        except (OSError, ValueError):  # sin dato, un hueco en la gráfica (y el servicio ni habría arrancado)
            logger.warning("No se pudieron leer los certificados de %s", directorio, exc_info=True)

    metrics.get_meter("gastos.tls").create_observable_gauge(
        NOMBRE, callbacks=[observar], unit="{dia}", description="Días que le quedan a cada certificado de TLS"
    )
```

```diff
diff --git a/maquetador/maquetador/infrastructure/telemetry/telemetria.py b/maquetador/maquetador/infrastructure/telemetry/telemetria.py
index cb86b6d..70924bf 100644
--- a/maquetador/maquetador/infrastructure/telemetry/telemetria.py
+++ b/maquetador/maquetador/infrastructure/telemetry/telemetria.py
@@ -3,6 +3,7 @@
 #
 # Las mismas variables estándar (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo collector que Django: el
 # interceptor de gRPC lee el traceparent de la metadata, y la vista previa y su maquetación salen en la misma traza.
+# Y métricas (módulo 120): las de caducidad de su certificado (caducidad.py).
 import logging
 import os
 
@@ -16,18 +17,28 @@ def activo() -> bool:
     return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}
 
 
-def configurar(servicio: str, *, exportador=None) -> bool:
-    """Trazas por OTLP. `exportador` solo para tests (en memoria)."""
+def configurar(servicio: str, *, exportador=None, lector=None) -> bool:
+    """Trazas y métricas por OTLP. `exportador` (trazas) y `lector` (métricas) solo para tests (en memoria)."""
     global _configurado
     if _configurado:
         return True
     if not (activo() or exportador):
         return False
+    from opentelemetry import metrics
+    from opentelemetry.sdk.metrics import MeterProvider
+    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
     from opentelemetry.sdk.resources import SERVICE_NAME, Resource
     from opentelemetry.sdk.trace import TracerProvider
     from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
 
-    proveedor = TracerProvider(resource=Resource.create({SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", servicio)}))
+    recurso = Resource.create({SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", servicio)})
+    if lector is None and not exportador:
+        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
+
+        lector = PeriodicExportingMetricReader(OTLPMetricExporter())
+    if lector is not None:
+        metrics.set_meter_provider(MeterProvider(resource=recurso, metric_readers=[lector]))
+    proveedor = TracerProvider(resource=recurso)
     if exportador:
         proveedor.add_span_processor(SimpleSpanProcessor(exportador))
     else:
```

En estadísticas, el *listener* interno (es el que tiene certificado) la registra al crear su aplicación (§5.4):

```python
# estadisticas/infrastructure/metrics/caducidad.py — cuántos días le quedan al certificado del listener interno
# (módulo 120)
#
# Un gauge observable, gastos.tls.dias_restantes (en Prometheus, gastos_tls_dias_restantes), con una serie por
# certificado: el suyo (tipo=servicio) y cada CA de su ca.crt (tipo=ca). El mismo nombre en Django y en el maquetador:
# una sola alerta de Grafana (reglas.yaml), por debajo de 14 días. Se lee del disco en cada exportación.
import logging
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509

logger = logging.getLogger(__name__)
NOMBRE = "gastos.tls.dias_restantes"


def dias_restantes(directorio: Path, ahora: datetime | None = None) -> list[tuple[float, dict[str, str]]]:
    """[(días, atributos)] de tls.crt y de cada CA de ca.crt. Negativo: ya caducó."""
    ahora = ahora or datetime.now(UTC)
    medidas = []
    for archivo, tipo in (("tls.crt", "servicio"), ("ca.crt", "ca")):
        for c in x509.load_pem_x509_certificates((directorio / archivo).read_bytes()):
            dias = (c.not_valid_after_utc - ahora).total_seconds() / 86400
            cn = c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
            medidas.append((round(dias, 2), {"certificado": cn[0].value if cn else "?", "tipo": tipo}))
    return medidas


def registrar(directorio: Path) -> None:
    from opentelemetry import metrics
    from opentelemetry.metrics import Observation

    def observar(_opciones):
        try:
            for dias, atributos in dias_restantes(directorio):
                yield Observation(dias, atributos)
        except (OSError, ValueError):  # sin dato: un hueco en la gráfica
            logger.warning("No se pudieron leer los certificados de %s", directorio, exc_info=True)

    metrics.get_meter("gastos.tls").create_observable_gauge(
        NOMBRE, callbacks=[observar], unit="{dia}", description="Días que le quedan a cada certificado de TLS"
    )
```

Las tres funciones `dias_restantes` son iguales: cada servicio es un proyecto aparte y no comparten código (ni deben: un paquete común entre servicios es acoplamiento).

### 9.2 La alerta: menos de 14 días

```diff
diff --git a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
--- a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
+++ b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
@@ -243,3 +243,30 @@ groups:
           - refId: C
             datasourceUid: __expr__
             model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
+  # Módulo 120: los certificados de mTLS (los de servicio duran 90 días; la CA, 5 años). Cada servicio exporta los
+  # suyos: gastos-backend (Beat), maquetador y estadisticas-interno
+  - orgId: 1
+    name: gastos-servicios
+    folder: Gastos
+    interval: 1h
+    rules:
+      - uid: certificado-caduca
+        title: Un certificado de mTLS caduca en menos de 14 días
+        condition: C
+        for: 0s # no es un pico: el número solo baja
+        annotations:
+          summary: "Al certificado {{ $labels.certificado }} ({{ $labels.tipo }}) le quedan {{ $values.A }} días"
+          description: "Rotar: infra/aws/subir-certificados.sh <entorno> y desplegar (runbook, «Los certificados de mTLS», «Rotar»). Si es la CA: ejercicio 2 del 120"
+        labels: { severidad: critica }
+        noDataState: OK # sin dato: el servicio no está arrancado (ya avisan sus otras alertas)
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 3600, to: 0 }
+            datasourceUid: prometheus
+            model:
+              expr: min by (certificado, tipo) (gastos_tls_dias_restantes)
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: lt, params: [14] } }] }
```

- **`for: 0s`**: no es un pico que pueda bajar solo; el número solo baja.
- **`noDataState: OK`**: sin dato, el servicio no está arrancado, y eso ya lo avisan sus otras alertas.
- **14 días**: tiempo de sobra para rotar sin prisas (y lo que mira también `crear.py caducidad`).

### 9.3 Los tests

En un paquete de tests nuevo, `maquetador/tests/infrastructure/telemetry/` (con su `__init__.py` vacío):

```python
# maquetador/tests/infrastructure/telemetry/test_caducidad.py
"""La métrica de caducidad (módulo 120): los días que le quedan al certificado del servicio y a su CA, exportados."""

import datetime as dt

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from maquetador.infrastructure.telemetry import caducidad
from tests.infrastructure.conftest import ca


def test_los_dias_del_certificado_y_de_cada_ca(tmp_path):
    ahora = dt.datetime(2026, 11, 25, tzinfo=dt.UTC)
    autoridad = ca.crear_ca("CA de la prueba", ahora=ahora)
    otra = ca.crear_ca("CA nueva (rotación)", dias=30, ahora=ahora)
    emitido = ca.emitir(autoridad, ca.SERVICIOS["maquetador"], ahora=ahora - dt.timedelta(days=80))
    confianza = ca.pem_certificado(autoridad.certificado) + ca.pem_certificado(otra.certificado)
    ca.guardar([emitido], confianza, tmp_path)

    medidas = caducidad.dias_restantes(tmp_path / "maquetador", ahora=ahora)

    assert medidas == [
        (10.0, {"certificado": "maquetador", "tipo": "servicio"}),  # 90 días, emitido hace 80
        (1825.0, {"certificado": "CA de la prueba", "tipo": "ca"}),
        (30.0, {"certificado": "CA nueva (rotación)", "tipo": "ca"}),
    ]


def test_el_gauge_exportado(pki, monkeypatch):
    lector = InMemoryMetricReader()
    proveedor = MeterProvider(metric_readers=[lector])
    monkeypatch.setattr("opentelemetry.metrics.get_meter", proveedor.get_meter)

    caducidad.registrar(pki.maquetador)

    metricas = [m for rm in lector.get_metrics_data().resource_metrics for sm in rm.scope_metrics for m in sm.metrics]
    (metrica,) = [m for m in metricas if m.name == "gastos.tls.dias_restantes"]
    puntos = {p.attributes["tipo"]: p.value for p in metrica.data.data_points}
    assert 89 < puntos["servicio"] <= 90 and puntos["ca"] > 1800
    assert metrica.unit == "{dia}"
```

(El de la métrica de Django está con los del *script*, en `test_ca.py`.)

## 10. El Dev Container y el CI

**Desarrollo igual que producción**: al crear el Dev Container, `postCreateCommand` ejecuta `crear.py desarrollo`. La primera vez crea la CA de desarrollo; las siguientes, la conserva y renueva los certificados (rotar en desarrollo es reconstruir el contenedor o volver a ejecutarlo):

```diff
diff --git a/.devcontainer/devcontainer.json b/.devcontainer/devcontainer.json
index 27a6cc2..193a224 100644
--- a/.devcontainer/devcontainer.json
+++ b/.devcontainer/devcontainer.json
@@ -9,8 +9,9 @@
   "remoteUser": "dev",
   // la primera vez (y cada vez que reconstruyes): las dependencias de backend, estadisticas, maquetador (módulo 118) y
   // frontend, las que ya existan (al empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los
-  // volúmenes nacen de root: primero, que sean de dev
-  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
+  // volúmenes nacen de root: primero, que sean de dev. Módulo 120: la CA de desarrollo (si no existe) y certificados
+  // nuevos para cada servicio, en infra/local/ca/ (fuera del repositorio; las claves nunca se suben)
+  "postCreateCommand": "sudo chown dev:dev backend/.venv estadisticas/.venv maquetador/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f estadisticas/uv.lock ]; then (cd estadisticas && uv sync); fi && if [ -f maquetador/uv.lock ]; then (cd maquetador && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi && if [ -f infra/ca/crear.py ]; then uv run infra/ca/crear.py desarrollo; fi",
   "customizations": {
     "vscode": {
       "extensions": [
```

**El CI no necesita ningún secreto nuevo**: cada ejecución de los tests crea su propia CA con `crear.py` (§2.3). Lo que cambia son los dos *workflows* de despliegue, que construyen y promocionan la imagen del maquetador:

```diff
diff --git a/.github/workflows/staging.yml b/.github/workflows/staging.yml
index 77e955d..6936546 100644
--- a/.github/workflows/staging.yml
+++ b/.github/workflows/staging.yml
@@ -27,6 +27,8 @@ jobs:
             contexto: backend
           - nombre: estadisticas # módulo 85
             contexto: estadisticas
+          - nombre: maquetador # módulo 120: a producción, con mTLS
+            contexto: maquetador
     runs-on: ubuntu-latest
     steps:
       - uses: actions/checkout@v6
```

```diff
diff --git a/.github/workflows/produccion.yml b/.github/workflows/produccion.yml
index 0fee43d..4281ca9 100644
--- a/.github/workflows/produccion.yml
+++ b/.github/workflows/produccion.yml
@@ -33,7 +33,7 @@ jobs:
         run: |
           origen="sha-${GITHUB_SHA::7}"
           version="${GITHUB_REF_NAME#v}"
-          for nombre in backend estadisticas; do
+          for nombre in backend estadisticas maquetador; do # maquetador: módulo 120
             img="ghcr.io/$OWNER/gastos-$nombre"
             # Sin la imagen del commit, el commit no pasó por staging (o falló el CI): no se despliega
             docker buildx imagetools inspect "$img:$origen" > /dev/null \
```

## 11. El *runbook*: la primera vez, rotar y los parámetros del 86

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -117,6 +117,25 @@ Django llama al maquetador y a estadísticas como el cliente `gastos-backend`, c
 
 Los tokens ya emitidos no cambian: los firma el servidor (con la clave de OIDC), no el cliente. **Si la privada se filtró**, añade la nueva y retira la vieja en el acto (paso 3 justo después del 1, y despliega): mientras, quien la tenga podría pedir tokens de servicio (de 5 minutos).
 
+## Los certificados de mTLS (módulo 120)
+
+Cada servicio tiene su certificado de la CA interna del entorno (`gastos-backend`, `maquetador`, `estadisticas-interno`), de 90 días. La clave de la CA está cifrada con SOPS en `infra/secretos/ca-<entorno>.key` (solo con tu clave de age) y su certificado, público, en `infra/ca/<entorno>.crt`. La EC2 nunca tiene la clave de la CA.
+
+**La primera vez**, en este orden (primero *staging*, después producción; las órdenes, para producción). Los pasos 1 a 4, en tu Mac:
+
+1. **La CA del entorno**: `uv run infra/ca/crear.py ca --nombre "Gastos CA interna (produccion)" --salida /tmp/ca-produccion`; después, `cp /tmp/ca-produccion/ca.crt infra/ca/produccion.crt` y `sops encrypt --filename-override infra/secretos/ca-produccion.key --input-type binary --output-type binary /tmp/ca-produccion/ca.key > infra/secretos/ca-produccion.key` (el override, para que se aplique la regla de `.sops.yaml` de ese nombre), y `rm -rf /tmp/ca-produccion`. Commitea los dos.
+2. **`infra/aws/subir-secretos.sh produccion`**: los secretos, a `/gastos/produccion/<servicio>/` («Secretos por servicio», abajo). Si el entorno viene del módulo 86, los parámetros planos siguen ahí y lo desplegado no se entera.
+3. **`infra/aws/subir-certificados.sh produccion`**: emite los certificados y los sube a `/gastos/produccion/<servicio>/TLS_*`.
+4. **`terraform apply`** (en `infra/terraform`): la Lambda de los tickets pasa a leer `/gastos/produccion/backend`, que ya tiene sus secretos desde el paso 2.
+5. **Desplegar** (*staging*, con el *merge* a `main`; producción, con su etiqueta).
+6. **Comprobar** (`dc ps` con `maquetador` y `estadisticas-interno` *healthy*; un informe con la sección de estadísticas y su PDF) y, solo entonces, **borrar los parámetros planos** del 86 con las dos órdenes de `aws ssm` de «Secretos por servicio». Antes del paso 4, la Lambda se quedaría sin secretos.
+
+Si el despliegue llega antes de los pasos 2 y 3, `desplegar-desde-ssm.sh` se para sin tocar el `.env` («no tiene DJANGO_SECRET_KEY» o «Falta …/TLS_CA») y lo desplegado sigue funcionando: se hacen los pasos que faltan y se vuelve a desplegar.
+
+**Rotar** (la alerta «Un certificado de mTLS caduca en menos de 14 días» avisa; también si se filtra una clave de servicio): `infra/aws/subir-certificados.sh produccion` y desplegar. Emite certificados y claves nuevos para todos; `desplegar-desde-ssm.sh` los escribe en `tls/<servicio>/` y, como cambia la huella de cada `.env`, `docker compose up -d` recrea los contenedores afectados. Durante esos segundos, un proceso con el certificado viejo y otro con el nuevo se entienden: los dos son de la misma CA. Comprobar, en la máquina: `for c in tls/*/tls.crt; do openssl x509 -in "$c" -noout -subject -enddate; done` (en tu Mac, `uv run infra/ca/crear.py caducidad …`).
+
+**Secretos por servicio:** `subir-secretos.sh` sube a `/gastos/<entorno>/<servicio>/` (`backend`, `maquetador`, `estadisticas`) y `desplegar-desde-ssm.sh` escribe `.env`, `.env.maquetador` y `.env.estadisticas`. Si el entorno viene del módulo 86 (parámetros en `/gastos/<entorno>/CLAVE`, sin servicio), sube los secretos con el script nuevo y borra los planos: `aws ssm get-parameters-by-path --path /gastos/<entorno>/ --query 'Parameters[].Name' --output text` (sin `--recursive`: solo los del primer nivel) y `aws ssm delete-parameters --names …`. La Lambda de los tickets ya los lee de `/gastos/<entorno>/backend` (Terraform: `apply`).
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
```

**El primer despliegue de este módulo, en un entorno que viene del 86**, en este orden (primero *staging*, después producción). La CA no existe hasta que la creas, y los secretos siguen en `/gastos/<entorno>/CLAVE`, sin servicio:

1. **Crear la CA del entorno**, en tu Mac (el paso 1 de "La primera vez" del *runbook*, que da esta misma lista): `uv run infra/ca/crear.py ca …`, `infra/ca/<entorno>.crt` en el repositorio y la clave cifrada con `sops encrypt --filename-override infra/secretos/ca-<entorno>.key …`. *Commit* de los dos.
2. **`infra/aws/subir-secretos.sh <entorno>`**: sube los secretos a `/gastos/<entorno>/backend/…` (y a los prefijos de los otros servicios). Los parámetros planos del 86 siguen ahí, así que lo que está desplegado no se entera.
3. **`infra/aws/subir-certificados.sh <entorno>`**: emite los certificados y los sube a `/gastos/<entorno>/<servicio>/TLS_*`.
4. **`terraform apply`** (en `infra/terraform`, como en el 86): la Lambda de los tickets pasa a leer `/gastos/<entorno>/backend`, que ya tiene sus secretos desde el paso 2.
5. **Desplegar** el código de este módulo: el *merge* a `main` despliega *staging*; producción, con su etiqueta (86).
6. **Comprobar** (un informe con la sección de estadísticas y su PDF; `docker compose ps` con el maquetador y `estadisticas-interno` *healthy*) y, solo entonces, **borrar los parámetros planos** con las dos órdenes de `aws ssm` del *runbook* (`get-parameters-by-path` sin `--recursive` para listarlos y `delete-parameters`). Si se borran antes del paso 4, la Lambda se queda sin secretos.

Si el *merge* llega a `main` antes de los pasos 2 y 3, el despliegue automático de *staging* se para en `desplegar-desde-ssm.sh` sin tocar el `.env` (sin los secretos de Django, "no tiene DJANGO_SECRET_KEY"; sin los certificados, "Falta …/TLS_CA"), y lo desplegado sigue funcionando: se hacen los pasos que faltan y se vuelve a lanzar el despliegue.

Y para **comprobar la caducidad en la máquina**, `openssl` (está en cualquier EC2); `crear.py caducidad` necesita `uv`, que está en tu Mac.

## 12. Los tests de ataque, de un vistazo

Cada regla del módulo tiene un test que intenta saltársela, **desde los dos lados** de cada llamada. Son los primeros que hay que mirar si se toca este código:

| Ataque | gRPC: el maquetador (§3.7) | gRPC: Django (§4.5) | REST: estadísticas (§5.6) | REST: Django (§5.6) |
|---|---|---|---|---|
| Cliente sin certificado | `UNAVAILABLE`, no maqueta | — | Conexión cortada, no llega | — |
| Cliente de otra CA (con el nombre bueno) | `UNAVAILABLE` | — | Conexión cortada | El servidor corta; nada llega |
| Cliente caducado | `UNAVAILABLE` | — | Conexión cortada | — |
| El certificado de un servidor usado como cliente (EKU) | `UNAVAILABLE` | — | Conexión cortada | — |
| Cliente válido de otro servicio (SAN), con *token* bueno | `PERMISSION_DENIED` (también contra el maquetador de verdad) | — | 403 | — |
| Sin TLS | Al puerto del servicio, `UNAVAILABLE`; al de la salud, `UNAUTHENTICATED` | Servidor sin TLS: no se habla con él | Error de transporte | — |
| Servidor de otra CA, caducado o con el nombre de otro | — | `UNAVAILABLE`, el impostor no recibe nada | — | `CERTIFICATE_VERIFY_FAILED`, ni llega la petición |
| *Call credentials* por un canal sin TLS | — | gRPC se niega: `UNAUTHENTICATED` "*security level*" | — | — |
| Certificado bueno, sin *token* | `UNAUTHENTICATED` | — | 401 | — |
| La ruta interna en la API pública | — | — | 404 | — |

## 13. Arrancarlo todo

### 13.1 En desarrollo, como procesos

En `dev`, desde la raíz (lo hace el `postCreateCommand`; repetirlo renueva los certificados):

```bash
uv run infra/ca/crear.py desarrollo          # → infra/local/ca/{ca,backend,maquetador,estadisticas}
```

Antes, tus `.env` (los copiaste en el 85 y el 118; los *diffs* de §3.1 y §5.1 solo cambian los `.env.example`):

- `maquetador/.env`: `MAQUETADOR_TLS_DIR=../infra/local/ca/maquetador`. Sin ella, el maquetador no arranca (`tls_dir: Field required`).
- `estadisticas/.env`: `INTERNO_TLS_DIR=../infra/local/ca/estadisticas`. Sin ella, `estadisticas.interno` sale con "INTERNO_TLS_DIR: el directorio…".
- `backend/.env`: si en el 119 pusiste `INFORMES_ESTADISTICAS_URL=http://localhost:8100`, cámbiala a `https://localhost:8443`: el *endpoint* interno ya no está en la API pública. El certificado de `gastos-backend` no hace falta ponerlo: `GASTOS_BACKEND_TLS_DIR` apunta por defecto a `infra/local/ca/backend`.

Las rutas son relativas al directorio desde el que arranca cada servicio. Cada servicio en su terminal:

```bash
cd maquetador && uv run python -m maquetador.grpc          # mTLS en 127.0.0.1:50051, salud en 127.0.0.1:50052
cd estadisticas && uv run python -m estadisticas.interno   # https://localhost:8443, con certificado de cliente
cd backend && INFORMES_MAQUETADOR=grpc INFORMES_ESTADISTICAS_URL=https://localhost:8443 \
  uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
```

`MAQUETADOR_GRPC_DESTINO` es `localhost:50051` en desarrollo: `localhost` está en el SAN de los certificados de servidor de la CA de desarrollo. La vista previa y el informe con la sección de estadísticas funcionan como en el 119, ahora con mTLS.

### 13.2 El maquetador como contenedor, con `grpcurl`

**En la terminal del Mac** (el Dev Container no lleva Docker): `docker compose -f compose.yaml -f compose.servicios.yaml up -d --build maquetador` (la red interna del 118) y `grpcurl` desde otro contenedor de esa red, con la orden de la cabecera de `compose.servicios.yaml`. La salida de abajo es la de un laboratorio, un caso por línea: sin certificado de cliente, de otra CA, de otro servicio, el de `gastos-backend` sin *token*, sin TLS y el puerto de la salud desde fuera. Los casos sin certificado, sin *token*, sin TLS y el de la salud los repites con `infra/local/ca/backend` y la orden de la cabecera, quitando lo que toque. Un `gastos-backend` de **otra CA** se fabrica con dos órdenes (y se monta en lugar de `infra/local/ca/backend`):

```bash
uv run infra/ca/crear.py ca --nombre Otra --salida /tmp/otra/ca
uv run infra/ca/crear.py emitir --ca-cert /tmp/otra/ca/ca.crt --ca-clave /tmp/otra/ca/ca.key --salida /tmp/otra --servicio gastos-backend
```

El de **otro servicio** con `clientAuth` (`estadisticas-consumidor`) sale de la PKI de los tests (`emitir_en`, §3.7): `crear.py` solo emite los perfiles de Gastos.


```text
# El maquetador del 120 como contenedor (compose.yaml + compose.servicios.yaml, red interna), con la CA de desarrollo
$ grpcurl -cacert ca.crt maquetador:50051 list                                  # TLS, sin certificado de cliente
Failed to dial target host "maquetador:50051": context deadline exceeded
$ grpcurl -cacert ca.crt -cert otra-ca/tls.crt -key otra-ca/tls.key maquetador:50051 list   # «gastos-backend» de otra CA
Failed to dial target host "maquetador:50051": context deadline exceeded
$ grpcurl -cacert ca.crt -cert otro-servicio/tls.crt -key … maquetador:50051 list   # válido (de la CA), de otro servicio
Failed to list services: rpc error: code = PermissionDenied desc = El certificado no es de un cliente permitido
$ grpcurl -cacert ca.crt -cert backend/tls.crt -key backend/tls.key maquetador:50051 list   # gastos-backend, sin token
Failed to list services: rpc error: code = Unauthenticated desc = Falta el token de servicio
$ grpcurl -plaintext maquetador:50051 list                                     # sin TLS
Failed to dial target host "maquetador:50051": context deadline exceeded
$ grpcurl -plaintext maquetador:50052 list                                     # el puerto de la salud, desde otro contenedor
Failed to dial target host "maquetador:50052": connection error: desc = "transport: error while dialing: dial tcp 172.19.0.2:50052: connect: connection refused"
$ docker exec gastos-dev-maquetador-1 python -m maquetador.salud                  # dentro: loopback, sin TLS
maquetador: SERVING
$ docker inspect --format {{.State.Health.Status}} gastos-dev-maquetador-1
healthy
# log del maquetador (las líneas de gRPC, recortadas):
2026-11-26 10:04:35,592 WARNING maquetador.infrastructure.security.certificado_de_cliente Certificado de ['estadisticas-consumidor'] en /grpc.reflection.v1alpha.ServerRef…
I1126 10:04:30.230877     128 ssl_transport_security.cc:2563] Handshake failed with error SSL_ERROR_SSL: error:1000007d:SSL routines:OPENSSL_internal:CERTIFICATE_VERIFY_F…
I1126 10:03:23.399044     130 ssl_transport_security.cc:2563] Handshake failed with error SSL_ERROR_SSL: error:100000c0:SSL routines:OPENSSL_internal:PEER_DID_NOT_RETURN_…
I1126 10:03:34.660866     128 ssl_transport_security.cc:2563] Handshake failed with error SSL_ERROR_SSL: error:100000f7:SSL routines:OPENSSL_internal:WRONG_VERSION_NUMBER…
```

- **`grpcurl` no dice por qué falla un *handshake* rechazado**: solo "*context deadline exceeded*" (reintenta la conexión hasta agotar su tiempo). El porqué está en el *log* del maquetador: `PEER_DID_NOT_RETURN_A_CERTIFICATE` (sin certificado), `CERTIFICATE_VERIFY_FAILED` (otra CA), `WRONG_VERSION_NUMBER` (alguien habló sin TLS a un puerto TLS).
- **Con un certificado válido de otro servicio, conecta y le dicen que no** (`PermissionDenied`), con el motivo en el *log* (`Certificado de ['estadisticas-consumidor']…`).
- **Con el de `gastos-backend` y sin *token***, la segunda capa: `Unauthenticated: Falta el token de servicio`.
- **El puerto de la salud no existe desde otro contenedor** (`connection refused`): escucha en el *loopback* del maquetador. Dentro, el *healthcheck* responde `SERVING` y Docker marca el contenedor `healthy`.

## 14. Lo que se comprobó

| Suite | En el *commit* `120` | En `120 ejercicios` |
|---|---|---|
| Backend (`pytest -n 4`, PostgreSQL 16, aunque el curso usa el 17, y Redis) | **2363 passed**, 4 skipped | 2373 passed, 4 skipped |
| Backend `ruff` / `lint-imports` / `makemigrations --check` / `spectacular --validate` | limpio / 30 contratos / sin cambios / sin diferencias en `schema.yml` | igual |
| Backend `check --deploy` (variables del CI) | sin avisos; con las llamadas y sin certificado, o con `http://`, `ImproperlyConfigured` | igual |
| Pact: consumidor + `git diff contratos/` | 1 passed, sin diferencias | igual |
| `contratos/generar.sh` + `git diff` | sin diferencias (el contrato no cambia) | igual |
| Maquetador `pytest` / `ruff` / `lint-imports` | **100 passed** / limpio / 5 contratos | 110 passed |
| Estadísticas `pytest` / `ruff` / `lint-imports` | **142 passed**, 9 skipped (Kafka) / limpio / 4 contratos | 142 passed, 9 skipped |
| `shellcheck infra/*.sh infra/aws/*.sh` / `tofu fmt -check` | limpio / limpio | igual |

Los 4 *skipped* del *backend* son los de siempre (*cassettes* y Kafka).

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **En `grpc.aio`, el certificado del cliente no está en `intercept_service`**: solo en el `context` del *handler*. Por eso `CertificadoDeCliente` envuelve el *handler* (§3.3).
- **gRPC no manda *call credentials* por un canal sin TLS** (`UNAUTHENTICATED` "*…sufficient security level…*"). Es lo que hace imposible mandar el *token* en claro por descuido, y un test lo fija (§4.3).
- **uvicorn 0.54 no implementa la extensión TLS de ASGI**: hace el mTLS pero no dice quién se conectó (§5.3).
- **Python 3.13 verifica en modo estricto** (`VERIFY_X509_STRICT`): sin `keyUsage` en la CA y AKI en los certificados, falla hasta el bueno (el Pruébalo).
- **Con TLS 1.3, el cliente rechazado ve la conexión cortada** (httpx: `ReadError` o `RemoteProtocolError`), sin el motivo; el motivo, en el *log* del servidor (§5.5). Con un *socket* directo, como en el Pruébalo, sí llega la alerta.
- **Docker Compose ignora `uid`, `gid` y `mode` de `secrets:` con `file:`**: es un *bind mount*. De ahí el 0700 del padre y el 0644 dentro (§8.4).
- **`grpcurl` solo dice "*context deadline exceeded*"** cuando el *handshake* falla (§13.2).

**Sin comprobar aquí:**

- **Nada contra AWS**: ni `subir-secretos.sh` ni `subir-certificados.sh` se ejecutaron (no hay `sops` ni cuenta de AWS en el equipo donde se construyó; los comandos de `sops` del *runbook*, con `--filename-override` y `--input-type binary`, tampoco), ni `terraform test` (no se pudieron descargar los *providers*; `tofu fmt`, sí). `desplegar-desde-ssm.sh`, sí, con un `aws` falso (§8.4).
- **Las imágenes de producción**: no se pudo hacer el `docker build` completo (no se podían descargar los paquetes del sistema). Para §13.2 se usó una imagen de laboratorio con el código de este módulo sobre la del 118. `estadisticas-interno` no se levantó como contenedor (sí como proceso, en los tests, con su configuración de verdad).
- **El Dev Container** real (`crear.py desarrollo` sí, a mano), **la métrica y la alerta en Grafana** (sin *collector*) y **el CI en GitHub**.

## 15. Qué cambiaría en una empresa

La tabla del §0 compara las opciones; lo que cambiaría, en concreto:

- **La CA, gestionada**: AWS Private CA (o Vault PKI, o la del proveedor de nube), con la clave en un HSM y certificados de días u horas, renovados por un agente o por cert-manager en Kubernetes, sin un *script* en el Mac de nadie.
- **Una raíz *offline* y una intermedia** que firma el día a día.
- **Identidades SPIFFE** (`spiffe://gastos.example/backend`) en vez de nombres DNS en el SAN: no dependen de cómo se llame el servicio en la red.
- **Una *service mesh*** que haga el mTLS sin tocar el código (y con políticas de autorización por identidad en la propia *mesh*), y el JWT para la identidad de la aplicación.
- **Roles por tarea** (ECS *task roles*, EKS *Pod Identity*): cada servicio lee solo sus secretos con sus propias credenciales, y el IMDS de la máquina no le sirve de nada.
- **Secrets Manager o Vault con rotación automática** para lo que tenga contraseña, y los secretos montados como archivos por la plataforma (no en variables de entorno, que acaban en volcados de procesos y en *logs* de arranque).

---

## ✅ Resultado del módulo

Las dos llamadas entre servicios de Gastos van **cifradas y con identidad en la conexión**. Una **CA interna** creada con `cryptography` (`infra/ca/crear.py`: EC P-256, 5 años, `path_length=0`, con `keyUsage` y SKI/AKI para el modo estricto de Python 3.13) emite un certificado por servicio lógico: 90 días, SAN con su nombre en la red de Docker y EKU según su papel (`clientAuth` para `gastos-backend`, `serverAuth` para el maquetador y `estadisticas-interno`). El **maquetador** solo habla mTLS en su puerto (`require_client_auth=True`), comprueba con un *interceptor* que envuelve el *handler* que el certificado sea el de un cliente permitido (`PERMISSION_DENIED` si no) y sigue validando el JWT del 119; su salud va por un puerto sin TLS **solo en *loopback***. **Django** presenta el certificado de `gastos-backend`, comprueba el del servidor solo con nuestras CA y manda el JWT como ***call credentials*** por llamada, que gRPC se niega a enviar sin TLS. Los *endpoints* internos de **estadísticas** viven en su propio **listener** (`python -m estadisticas.interno`: uvicorn con TLS 1.3 y `CERT_REQUIRED`, más la extensión TLS de ASGI que uvicorn no trae), y la API pública ya no los tiene. La clave de la CA está **cifrada con SOPS y solo se descifra en tu Mac**, hacia la entrada estándar del *script*. Los secretos van **por servicio**: prefijos en SOPS, `/gastos/<entorno>/<servicio>/` en SSM y un `.env` y un `tls/` por servicio, con la huella del certificado para que rotar recree los contenedores; el límite del rol compartido de la EC2 (*hop limit* 2) queda dicho. La métrica `gastos.tls.dias_restantes` y una alerta a 14 días vigilan la caducidad. `prod.py` exige el certificado y `https://`, y **las dos llamadas entran en producción**. **2363 tests** del *backend*, **100** del maquetador y **139** de estadísticas en verde, con ataques desde los dos lados de cada llamada.

## ❌ Errores típicos

- **Creer que el JWT protege el canal**: sin TLS viaja en claro, y el cliente no sabe con quién habla.
- **TLS sin `require_client_auth`** (o sin `CERT_REQUIRED`) "porque ya hay JWT": cifrado, pero cualquier contenedor de la red conecta.
- **Dar por buena cualquier conexión con un certificado de la CA**: la CA firma los de todos los servicios. Hay que mirar el SAN.
- **Mirar el CN en vez del SAN**: los clientes modernos ignoran el CN (RFC 9525), y gRPC da el SAN.
- **El mismo certificado para todos los servicios**, o con `serverAuth` y `clientAuth` a la vez "por si acaso": un servicio comprometido se hace pasar por cualquiera, en cualquier papel.
- **Confiar en las CA del sistema entre servicios propios**: un certificado público para el mismo nombre valdría. Solo las nuestras.
- **`verify=False` (o `check_hostname=False`) en desarrollo "porque es autofirmado"**: el código que se prueba no es el que se despliega. Una CA de desarrollo de verdad cuesta una línea.
- **Una CA casera sin `keyUsage` ni AKI**: funciona con `openssl s_client` y falla con Python 3.13.
- **La clave de la CA en la EC2 o en SSM**: quien llegue a ella fabrica el certificado de cualquier servicio.
- **Certificados de cinco años "para no rotar"**: sin revocación, una clave robada vale cinco años. Con 90 días y una alerta, rotar es rutina.
- **Rotar el certificado en el disco y no reiniciar**: el proceso sigue con el que leyó al arrancar hasta que caduca. La huella en el `.env` lo resuelve.
- **Cambiar de CA de golpe**: todo lo que tenga certificados de la vieja deja de conectar a la vez. Las dos en el `ca.crt` durante la transición (ejercicio 2).
- **El *healthcheck* por el puerto mTLS con un certificado "del *healthcheck*"**, o un puerto sin TLS abierto a toda la red: el de la salud, sin TLS y solo en *loopback*.
- **Un *client interceptor* para el *token* una vez que hay TLS**: por un canal mal configurado saldría en claro. Las *call credentials* no salen.
- **Atar el *token* al canal** con `composite_channel_credentials` y compartir el canal: todos los que lo usan mandan el mismo *token*.
- **Esperar que el cliente rechazado diga por qué**: con TLS 1.3 solo ve la conexión cortada, y `grpcurl`, "*deadline exceeded*". El porqué, en el *log* del servidor.
- **Poner un *proxy* con mTLS delante y pasar el certificado en una cabecera sin más**: si alguien más llega al servicio, se inventa la cabecera (el ejercicio 1 enseña lo que pide hacerlo bien).
- **Decidir por `REMOTE_ADDR` si una petición viene del *proxy***: con `FORWARDED_ALLOW_IPS="*"` (el `web` del 86), uvicorn la toma de `X-Forwarded-For`, que elige quien llama. Un secreto del *proxy* sí lo demuestra.
- **`secrets:` de Compose con `mode: 0400` y otro usuario en el contenedor**: Compose lo ignora con `file:`, y el contenedor no lee su clave.
- **Un `.env` con los secretos de todos los servicios**: un contenedor comprometido los tiene todos.
- **Creer que un `.env` por servicio aísla del todo**: con un rol de máquina compartido y *hop limit* 2, un contenedor comprometido puede leer SSM entero.
- **Vender mTLS en una sola EC2 como una gran mejora**: protege de un contenedor comprometido, no de la máquina. Saber decir el límite es parte de la respuesta.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada pregunta que queda abierta en cuanto el mTLS funciona: **¿y si roban el *token* y también tienen un certificado?**, **¿cómo se cambia la CA sin cortar nada?** y **¿qué hago con el rol compartido?**

1. **Tokens ligados al certificado: RFC 8705 con la cabecera `Client-Cert` (RFC 9440).** Hoy, un JWT de servicio robado vale en cualquier conexión con un certificado de `gastos-backend` (por ejemplo, el de otra emisión). Haz que el *authorization server* **ligue** el *token* al certificado con el que Django lo pidió (`cnf: {"x5t#S256": …}`, RFC 8705 §3) y que el maquetador lo compruebe contra el certificado de la conexión (con un ajuste para **exigir** `cnf`). El *token endpoint* está detrás de uvicorn, sin TLS: pon un Caddy **interno** con mTLS delante de él que pase el certificado a Django en la cabecera `Client-Cert` (RFC 9440). ¿De quién puede aceptar Django esa cabecera? ¿Qué pasa si el cliente manda la suya?
2. **Cambiar de CA sin cortes.** La CA dura cinco años (o se filtra su clave). Diseña la rotación con las dos CA en el `ca.crt` y pruébala con el maquetador de verdad y clientes de cada CA en cada paso. Escribe los pasos en el *runbook*. ¿Por qué no basta con emitir todo con la nueva y desplegar?
3. **El maquetador sin acceso al IMDS.** Con *hop limit* 2, el maquetador (el que convierte HTML en PDF: el clásico de SSRF) puede pedir las credenciales del rol de la EC2. Escribe un *script* que, en cada despliegue, corte su tráfico a `169.254.169.254` con una regla en la cadena `DOCKER-USER`, sin tocar a los demás contenedores. ¿Por qué hay que rehacerla en cada despliegue? ¿Qué tendría que hacer el maquetador si un día necesitara S3?

<details>
<summary>Solución</summary>

### 1. *Tokens* ligados al certificado (RFC 8705 + RFC 9440)

**El *proxy***: un Caddy interno (no el de `compose.edge.yaml`: este no se publica) con mTLS delante **solo** del *token endpoint*. 🔎 Caddy 2.10.2 tiene el certificado del cliente en el *placeholder* `{http.request.tls.client.certificate_der_base64}` (el DER, *Distinguished Encoding Rules*, en *base64* estándar); los dos puntos de RFC 9440 (un *Byte Sequence* de RFC 8941) los pone la configuración. Caddy añade además `X-Proxy-Interno` con un secreto que solo tienen él y Django (`OAUTH_CLIENT_CERT_SECRETO`, de su entorno). Y `header_up` **sustituye** las dos cabeceras: un `Client-Cert` o un `X-Proxy-Interno` inventados por el cliente no llegan nunca a Django.

```text
# infra/caddy/interno.caddy — ejercicio 1 del módulo 120: el token endpoint con mTLS (RFC 8705), detrás de un Caddy
# INTERNO (no el de compose.edge.yaml: este no se publica a Internet). Django (gastos-backend) pide sus tokens aquí con
# su certificado; Caddy lo verifica con la CA interna y se lo pasa a Django en Client-Cert (RFC 9440), que lo usa para
# ligar el token (cnf.x5t#S256: oauth/infrastructure/server/certificado_del_cliente.py).
#
#   OAUTH_TOKEN_URL_INTERNA=https://token-interno:8444/api/oauth/token/   (el .env de Django)
#   OAUTH_CLIENT_CERT_SECRETO=<el mismo valor en el .env de Django y en el de este Caddy>   (SOPS → SSM, como todos)
#
# header_up SUSTITUYE la cabecera: un Client-Cert que mande el cliente no llega nunca a Django (comprobado con
# Caddy 2.10). Y como Django solo la acepta con el secreto de este Caddy (X-Proxy-Interno), otro contenedor que hable
# directamente con web:8000 tampoco puede inventarla. Por la IP no valdría: web corre con FORWARDED_ALLOW_IPS="*"
# (86), y REMOTE_ADDR es lo que diga X-Forwarded-For.
{
	auto_https off
	admin off
}

https://token-interno:8444 {
	tls /run/tls/tls.crt /run/tls/tls.key {
		protocols tls1.3
		client_auth {
			mode require_and_verify
			trust_pool file /run/tls/ca.crt
		}
	}
	# Solo el token endpoint: lo demás de Django no se sirve por aquí
	@token path /api/oauth/token/
	handle @token {
		reverse_proxy web:8000 {
			header_up Client-Cert ":{http.request.tls.client.certificate_der_base64}:"
			header_up X-Proxy-Interno {$OAUTH_CLIENT_CERT_SECRETO}
		}
	}
	respond 404
}
```

Con `curl` contra ese Caddy (y un eco detrás que devuelve las cabeceras que recibe), con el certificado bueno, intentando colar las dos cabeceras, sin certificado y fuera del *token endpoint*:

```text
# Caddy 2.10.2 con infra/caddy/interno.caddy tal cual (OAUTH_CLIENT_CERT_SECRETO=el-secreto-del-lab), y detrás, en web:8000,
# un eco que devuelve las dos cabeceras que recibe. curl desde el host, con --resolve token-interno:8444:127.0.0.1
$ curl --cacert ca.crt --cert backend/tls.crt --key backend/tls.key -X POST https://token-interno:8444/api/oauth/token/
Client-Cert: :MIIB8TCCAZegAwIBAgIUEDIxNvlZIPJwl7+nUh+6icnjVMYwCgYIKoZIzj0EAwIwMzEPMA0GA1UE…
X-Proxy-Interno: el-secreto-del-lab
$ … -H "Client-Cert: :ZmFsc28=:" -H "X-Proxy-Interno: inventado"     # el cliente intenta colar las suyas
Client-Cert: :MIIB8TCCAZegAwIBAgIUEDIxNvlZIPJwl7+nUh+6icnjVMYwCgYIKoZIzj0EAwIwMzEPMA0GA1UE…
X-Proxy-Interno: el-secreto-del-lab
# (¿es el certificado de la conexión? sí: el DER de backend/tls.crt empieza por MIIB8TCCAZegAwIBAgIUEDIxNvlZIPJw…)
# x5t#S256 de ese certificado (RFC 8705 §3.1): _uSXfwgbzznXc5qorxzRclTBo-IEmcS_sOJI2jGyUhU
$ curl --cacert ca.crt -X POST https://token-interno:8444/api/oauth/token/      # sin certificado
curl: (56) OpenSSL SSL_read: OpenSSL/3.0.13: error:0A00045C:SSL routines::tlsv13 alert certificate required, errno 0
$ curl --cacert ca.crt --cert backend/tls.crt --key backend/tls.key -o /dev/null -w '%{http_code}\n' https://token-interno:8444/api/v1/hogares/
404
```

**En el AS**: una cabecera la puede poner cualquiera que llegue a Django, así que **solo vale si la petición viene del *proxy***. Y eso no lo puede decir la IP: `web` corre con `FORWARDED_ALLOW_IPS: "*"` (`compose.prod.yaml`, 86), así que uvicorn pone en `REMOTE_ADDR` lo que diga `X-Forwarded-For`, y cualquier contenedor que llegue a `web:8000` elige la suya. Lo dice un **secreto compartido**, como el `X-Origen-Vercel` del 86: Caddy lo manda en `X-Proxy-Interno` y Django lo compara con `OAUTH_CLIENT_CERT_SECRETO` (con `hmac.compare_digest`, en tiempo constante; vacío, nunca):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -427,6 +427,10 @@ GASTOS_BACKEND_TLS_DIR = env(
 # Módulo 119: lo que vive un token de servicio (un JWT: el resource server no pregunta, así que no se entera de una
 # revocación; con 5 minutos, uno robado sirve poco). Los demás, ACCESS_TOKEN_EXPIRE_SECONDS
 OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS = 300
+# Ejercicio 1 del 120 (RFC 8705 + 9440): el secreto con el que el proxy interno que termina el mTLS del token endpoint
+# demuestra que la cabecera Client-Cert es suya (X-Proxy-Interno). Por la IP no se puede: con FORWARDED_ALLOW_IPS="*"
+# (86), REMOTE_ADDR sale de X-Forwarded-For. Vacío: de nadie (los tokens no se ligan a un certificado)
+OAUTH_CLIENT_CERT_SECRETO = env("OAUTH_CLIENT_CERT_SECRETO", default="")
 
 # ── Social login: Gastos como cliente (Relying Party) de Google, GitHub y Apple (módulo 91) ──
 # Un proveedor aparece en el login solo si tiene client_id. Su redirect URI, la que se registra en su consola, es
```

```python
# oauth/infrastructure/server/certificado_del_cliente.py — el certificado de mTLS del cliente, que llega del proxy
# (ejercicio 1 del módulo 120: RFC 8705 §3 y RFC 9440)
#
# Para ligar un token a un certificado (certificate-bound access token, `cnf: {"x5t#S256": …}`), el authorization
# server tiene que VER el certificado con el que se conectó el cliente. Django está detrás de un proxy que termina el
# TLS (el Caddy interno del ejercicio: infra/caddy/interno.caddy), así que el certificado le llega en una cabecera:
# `Client-Cert: :<DER en base64>:` (RFC 9440: un Byte Sequence de RFC 8941, entre dos puntos).
#
# Una cabecera la puede poner cualquiera que llegue a Django: solo vale si la petición viene del proxy. Y eso no lo
# dice la IP: web corre con FORWARDED_ALLOW_IPS="*" (compose.prod.yaml, módulo 86), así que uvicorn pone en
# REMOTE_ADDR lo que diga X-Forwarded-For, y cualquier contenedor que llegue a web:8000 elige la suya. Lo dice un
# secreto que solo tienen el proxy y Django (OAUTH_CLIENT_CERT_SECRETO; vacío, nunca), en X-Proxy-Interno, como el
# X-Origen-Vercel del 86. El proxy, además, sustituye las dos cabeceras siempre: un cliente no puede colar las suyas
# (RFC 9440 §2.4).
import base64
import hashlib
import hmac
import logging

from cryptography import x509
from django.conf import settings

logger = logging.getLogger(__name__)


def huella_del_certificado(cabeceras: dict) -> str | None:
    """x5t#S256 (RFC 8705 §3.1: SHA-256 del DER, en base64url sin relleno) del certificado del proxy de confianza, o
    None si no hay (o no se puede fiar de quien lo manda, o no es un certificado)."""
    valor = (cabeceras.get("HTTP_CLIENT_CERT") or "").strip()
    if not valor:
        return None
    secreto = settings.OAUTH_CLIENT_CERT_SECRETO.encode()
    if not secreto or not hmac.compare_digest((cabeceras.get("HTTP_X_PROXY_INTERNO") or "").encode(), secreto):
        logger.warning(
            "Client-Cert sin el secreto del proxy de confianza (desde %s): se ignora", cabeceras.get("REMOTE_ADDR")
        )
        return None
    if not (len(valor) > 2 and valor[0] == valor[-1] == ":"):
        logger.warning("Client-Cert mal formada (RFC 9440: :base64:): se ignora")
        return None
    try:
        der = base64.b64decode(valor[1:-1], validate=True)
        x509.load_der_x509_certificate(der)
    except ValueError:
        logger.warning("Client-Cert no es un certificado: se ignora")
        return None
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()
```

Y el JWT de servicio lleva `cnf.x5t#S256` (el SHA-256 del DER, en *base64url* sin relleno) cuando la huella existe:

```diff
diff --git a/backend/oauth/infrastructure/server/tokens_de_servicio.py b/backend/oauth/infrastructure/server/tokens_de_servicio.py
index e21eafe..0440570 100644
--- a/backend/oauth/infrastructure/server/tokens_de_servicio.py
+++ b/backend/oauth/infrastructure/server/tokens_de_servicio.py
@@ -15,6 +15,8 @@ import jwt
 from oauth2_provider.settings import oauth2_settings
 from oauth2_provider.utils import jwk_from_pem
 
+from oauth.infrastructure.server.certificado_del_cliente import huella_del_certificado
+
 TYP = "at+jwt"
 
 
@@ -38,4 +40,8 @@ def firmar(request) -> str:
         "exp": ahora + request.expires_in,  # la vida que ha decidido el servidor (ServidorGastos): 300 s
         "jti": uuid.uuid4().hex,  # para los logs y, si un servicio quiere, para no aceptarlo dos veces
     }
+    # Ejercicio 1 del 120 (RFC 8705): si el cliente llegó con mTLS a través del proxy, el token queda ligado a SU
+    # certificado. Un resource server que lo comprueba no lo acepta por otra conexión, aunque alguien lo robe
+    if huella := huella_del_certificado(request.headers):
+        claims["cnf"] = {"x5t#S256": huella}
     return jwt.encode(claims, pem, algorithm="RS256", headers={"typ": TYP, "kid": _kid(pem)})
```

**En Django como cliente**: si el *token endpoint* es `https://` (el del *proxy*), pide sus *tokens* con su certificado:

```diff
diff --git a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
--- a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
+++ b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
@@ -11,6 +11,7 @@
 # - si el servidor de autorización no contesta y el token que se tiene aún no ha caducado, se sigue usando.
 import os
 import random
+import ssl
 import threading
 import time
 import uuid
@@ -46,6 +47,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         token_url: str,
         timeout: float = 5.0,
         transporte: httpx.BaseTransport | None = None,  # los tests: el token endpoint de Django sin red
+        verify: ssl.SSLContext | bool = True,  # ejercicio 1 del 120: con el certificado de mTLS (token endpoint https)
         reloj=time.monotonic,
         azar=random.uniform,
     ):
@@ -53,7 +55,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         self._clave = clave_privada  # nunca en un log ni en una excepción
         publica = jwk_publica(clave_privada)
         self._kid, self._alg = publica["kid"], publica["alg"]  # el kid que tiene registrado (RFC 7638: su huella)
-        self._transporte, self._reloj, self._azar = transporte, reloj, azar
+        self._transporte, self._verify, self._reloj, self._azar = transporte, verify, reloj, azar
         self._pid, self._guardados, self._cerrojos, self._cerrojo = None, {}, {}, threading.Lock()
 
     def token(self, audiencia: str | None, scopes: frozenset[str]) -> str:
@@ -121,7 +123,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         if audiencia:  # RFC 8707: el servicio al que se va a llamar (el `aud` del token)
             datos["resource"] = audiencia
         try:
-            with httpx.Client(transport=self._transporte, timeout=self.timeout) as http:
+            with httpx.Client(transport=self._transporte, timeout=self.timeout, verify=self._verify) as http:
                 respuesta = http.post(self.token_url, data=datos)
         except httpx.HTTPError as e:
             raise TokenDeServicioNoDisponibleException(f"Token endpoint: {type(e).__name__}") from e
```

```diff
diff --git a/backend/core/infrastructure/identidad/fabrica.py b/backend/core/infrastructure/identidad/fabrica.py
index a93a630..f74f74d 100644
--- a/backend/core/infrastructure/identidad/fabrica.py
+++ b/backend/core/infrastructure/identidad/fabrica.py
@@ -28,6 +28,9 @@ def tokens_de_servicio() -> ITokenDeServicio:
             "GASTOS_BACKEND_CLAVE_OAUTH: la clave privada de gastos-backend (manage.py generar_clave_de_servicio)"
         )
     if _tokens is None or _ajustes != ajustes:  # (los tests cambian los ajustes: con otros, otro cliente)
+        # Ejercicio 1 del 120: un token endpoint https:// es el del proxy interno con mTLS (RFC 8705): Django pide sus
+        # tokens con su certificado, y el servidor los liga a él
+        verify = tls_de_servicio().contexto_ssl if c["token_url"].startswith("https://") else True
         _tokens, _ajustes = (
             TokensDeServicioOAuth(
                 client_id=c["client_id"],
@@ -35,6 +38,7 @@ def tokens_de_servicio() -> ITokenDeServicio:
                 emisor=c["emisor"],
                 token_url=c["token_url"],
                 transporte=TRANSPORTE,
+                verify=verify,
             ),
             ajustes,
         )
```

```python
# backend/oauth/tests/infrastructure/web/test_ejercicio_120_cnf.py
"""Ejercicio 1 del 120: tokens ligados al certificado del cliente (RFC 8705 §3, `cnf.x5t#S256`), con el certificado
en la cabecera Client-Cert (RFC 9440) que pone el proxy que termina el mTLS. Solo si la petición viene del proxy: lo
demuestra su secreto (X-Proxy-Interno), no la IP."""

import base64
import hashlib

import jwt
import pytest
from django.test import Client

from core.tests import pki
from oauth.tests.infrastructure.servicio import TIPO, TOKEN, asercion, registrar_backend

pytestmark = pytest.mark.django_db
DER = base64.b64decode("".join((pki.directorio() / "backend" / "tls.crt").read_text().strip().splitlines()[1:-1]))
CABECERA = f":{base64.b64encode(DER).decode()}:"
HUELLA = base64.urlsafe_b64encode(hashlib.sha256(DER).digest()).rstrip(b"=").decode()
SECRETO = "el-secreto-del-proxy-interno"


@pytest.fixture(autouse=True)
def backend(settings):
    settings.OAUTH_CLIENT_CERT_SECRETO = SECRETO
    return registrar_backend()


def claims(client_cert: str | None, secreto: str | None = SECRETO, desde="10.0.5.2") -> dict:
    datos = {"grant_type": "client_credentials", "scope": "maquetador:maquetar", "client_assertion_type": TIPO}
    datos |= {"client_assertion": asercion(), "resource": "https://maquetador.gastos.internal"}
    cabeceras = {"Client-Cert": client_cert} if client_cert is not None else {}
    if secreto is not None:
        cabeceras["X-Proxy-Interno"] = secreto
    r = Client().post(TOKEN, datos, headers=cabeceras, REMOTE_ADDR=desde)
    assert r.status_code == 200, r.content
    return jwt.decode(r.json()["access_token"], options={"verify_signature": False})


def test_desde_el_proxy_el_token_queda_ligado_a_su_certificado():
    assert claims(CABECERA)["cnf"] == {"x5t#S256": HUELLA}


@pytest.mark.parametrize(
    ("cabecera", "secreto"),
    [
        (CABECERA, None),  # la cabecera, puesta por otro contenedor (no el proxy): se ignora
        (CABECERA, "otro-secreto"),
        (None, SECRETO),  # sin certificado: un token como los del 119
        (base64.b64encode(DER).decode(), SECRETO),  # sin los «:» de RFC 9440
        (":no-es-base64!:", SECRETO),
        (f":{base64.b64encode(b'no es un certificado').decode()}:", SECRETO),
    ],
    ids=["sin-secreto", "otro-secreto", "sin-cabecera", "sin-dos-puntos", "no-base64", "no-certificado"],
)
def test_si_no_viene_del_proxy_o_no_vale_no_hay_cnf(cabecera, secreto):
    assert "cnf" not in claims(cabecera, secreto)


def test_sin_secreto_configurado_nunca(settings):
    settings.OAUTH_CLIENT_CERT_SECRETO = ""
    assert "cnf" not in claims(CABECERA, secreto="")


def test_con_el_token_endpoint_del_proxy_django_pide_sus_tokens_con_su_certificado(settings):
    """OAUTH_TOKEN_URL_INTERNA=https://token-interno:8444/… (infra/caddy/interno.caddy): el cliente de tokens de
    gastos-backend usa su contexto de mTLS. Por http://, el de siempre."""
    import ssl

    from core.infrastructure.identidad import fabrica

    settings.CLIENTE_DE_SERVICIO = settings.CLIENTE_DE_SERVICIO | {
        "token_url": "https://token-interno:8444/api/oauth/token/"
    }
    contexto = fabrica.tokens_de_servicio()._verify
    assert isinstance(contexto, ssl.SSLContext) and contexto is fabrica.tls_de_servicio().contexto_ssl
    settings.CLIENTE_DE_SERVICIO = settings.CLIENTE_DE_SERVICIO | {"token_url": "http://web:8000/api/oauth/token/"}
    assert fabrica.tokens_de_servicio()._verify is True


def _remote_addr_tras_uvicorn(desde: str, x_forwarded_for: str) -> str:
    """El REMOTE_ADDR que ve Django detrás de uvicorn con FORWARDED_ALLOW_IPS="*" (web, compose.prod.yaml, 86)."""
    import asyncio

    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    visto = {}

    async def django(scope, receive, send):
        visto.update(scope)

    alcance = {"type": "http", "client": (desde, 40000), "headers": [(b"x-forwarded-for", x_forwarded_for.encode())]}
    asyncio.run(ProxyHeadersMiddleware(django, trusted_hosts="*")(alcance, None, None))
    return visto["client"][0]


def test_otro_contenedor_con_un_x_forwarded_for_inventado_no_consigue_cnf():
    """Cualquier contenedor que llegue a web:8000 elige su REMOTE_ADDR con X-Forwarded-For: la IP no dice si la
    petición viene del proxy (por eso el secreto)."""
    remoto = _remote_addr_tras_uvicorn(desde="10.0.6.9", x_forwarded_for="10.0.5.2")
    assert remoto == "10.0.5.2"
    assert "cnf" not in claims(CABECERA, secreto=None, desde=remoto)
```

**En el maquetador**: otro *interceptor*, con la misma técnica de envolver el *handler* (por eso `envolver` pasa a ser pública), que compara la huella del certificado de la conexión (`auth_context()["x509_pem_cert"]`) con la del `cnf`:

```diff
diff --git a/maquetador/maquetador/ajustes.py b/maquetador/maquetador/ajustes.py
--- a/maquetador/maquetador/ajustes.py
+++ b/maquetador/maquetador/ajustes.py
@@ -31,6 +31,9 @@ class Ajustes(BaseSettings):
     # La salud, sin TLS y solo en loopback: el healthcheck de Docker (maquetador/salud.py) no tiene certificado. Por
     # ese puerto solo responde grpc.health.v1: lo demás exige el certificado de un cliente permitido
     direccion_salud: str = "127.0.0.1:50052"
+    # Ejercicio 1 del 120 (RFC 8705): solo tokens ligados al certificado de la conexión (`cnf`). Sin él, los que lo
+    # traen se comprueban igual, y los que no, valen
+    exigir_cnf: bool = False
     # Load shedding: cuántas llamadas atiende a la vez. La siguiente recibe RESOURCE_EXHAUSTED al momento, en vez de
     # esperar en una cola sin fondo hasta que venza su deadline
     concurrentes: int = 4
```

```diff
diff --git a/maquetador/maquetador/infrastructure/security/certificado_de_cliente.py b/maquetador/maquetador/infrastructure/security/certificado_de_cliente.py
index 821a44a..2f73205 100644
--- a/maquetador/maquetador/infrastructure/security/certificado_de_cliente.py
+++ b/maquetador/maquetador/infrastructure/security/certificado_de_cliente.py
@@ -30,7 +30,7 @@ class CertificadoDeCliente(grpc.aio.ServerInterceptor):
         handler = await continuation(details)
         if handler is None or details.method in LIBRES:
             return handler
-        return _envolver(handler, lambda context: self._comprobar(context, details.method))
+        return envolver(handler, lambda context: self._comprobar(context, details.method))
 
     def _comprobar(self, context: grpc.aio.ServicerContext, metodo: str) -> tuple[grpc.StatusCode, str] | None:
         identidades = {i.decode() for i in (context.peer_identities() or ())}
@@ -42,7 +42,7 @@ class CertificadoDeCliente(grpc.aio.ServerInterceptor):
         return None
 
 
-def _envolver(handler: grpc.RpcMethodHandler, comprobar: Callable) -> grpc.RpcMethodHandler:
+def envolver(handler: grpc.RpcMethodHandler, comprobar: Callable) -> grpc.RpcMethodHandler:
     """El mismo handler (mismo tipo y serialización), con `comprobar(context)` antes de la llamada. El de dentro
     puede devolver una respuesta, un iterador asíncrono (stream) o nada (el que solo aborta, del token)."""
 
```

```python
# maquetador/infrastructure/security/token_ligado.py — un token ligado a un certificado solo vale por ESA conexión
# (ejercicio 1 del módulo 120: RFC 8705 §3)
#
# Si el JWT trae `cnf: {"x5t#S256": …}` (el authorization server lo puso porque el cliente pidió el token con mTLS),
# la huella SHA-256 del certificado de esta conexión tiene que ser esa. Así, un token robado no sirve a quien no tenga
# también la clave privada de ese certificado: es un token «con dueño», no al portador. Con `exigir` (MAQUETADOR_
# EXIGIR_CNF), además, un token sin `cnf` no vale.
#
# El token ya lo ha validado token_de_servicio.py (firma, iss, aud…): aquí solo se lee su `cnf`. Si no vale, la
# respuesta será la de ese interceptor (este solo mira los que pasan).
import base64
import hashlib
import logging
import ssl

import grpc
import jwt

from maquetador.infrastructure.security.certificado_de_cliente import envolver
from maquetador.infrastructure.security.token_de_servicio import LIBRES

logger = logging.getLogger(__name__)


def huella(pem: bytes) -> str:
    der = ssl.PEM_cert_to_DER_cert(pem.decode())
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


class TokenLigado(grpc.aio.ServerInterceptor):
    def __init__(self, *, exigir: bool = False):
        self.exigir = exigir

    async def intercept_service(self, continuation, details: grpc.HandlerCallDetails):
        handler = await continuation(details)
        if handler is None or details.method in LIBRES:
            return handler
        return envolver(handler, lambda context: self._comprobar(context, details.method))

    def _comprobar(self, context: grpc.aio.ServicerContext, metodo: str) -> tuple[grpc.StatusCode, str] | None:
        _, _, token = dict(context.invocation_metadata() or ()).get("authorization", "").partition(" ")
        try:
            cnf = jwt.decode(token, options={"verify_signature": False}).get("cnf") or {}
        except jwt.PyJWTError:
            return None  # no es un JWT: lo rechaza token_de_servicio.py
        esperada = cnf.get("x5t#S256")
        if esperada is None:
            return (
                (grpc.StatusCode.UNAUTHENTICATED, "El token no está ligado a un certificado") if self.exigir else None
            )
        pem = (context.auth_context().get("x509_pem_cert") or [b""])[0]
        if not pem or huella(pem) != esperada:
            logger.warning("Token ligado a otro certificado en %s", metodo)
            return grpc.StatusCode.UNAUTHENTICATED, "El token está ligado a otro certificado"
        return None
```

```diff
diff --git a/maquetador/maquetador/infrastructure/grpc/servidor.py b/maquetador/maquetador/infrastructure/grpc/servidor.py
index 503dbd1..51b3205 100644
--- a/maquetador/maquetador/infrastructure/grpc/servidor.py
+++ b/maquetador/maquetador/infrastructure/grpc/servidor.py
@@ -29,6 +29,7 @@ from maquetador.infrastructure.grpc.maquetador_servicer import MaquetadorService
 from maquetador.infrastructure.security import tls
 from maquetador.infrastructure.security.certificado_de_cliente import CertificadoDeCliente
 from maquetador.infrastructure.security.token_de_servicio import TokenDeServicio
+from maquetador.infrastructure.security.token_ligado import TokenLigado
 from maquetador.infrastructure.security.validador_de_tokens import ValidadorDeTokens
 from maquetador.infrastructure.telemetry import caducidad, telemetria
 
@@ -55,7 +56,12 @@ def crear_servidor(
         # Load shedding: con `concurrentes` llamadas en curso, la siguiente recibe RESOURCE_EXHAUSTED sin esperar
         maximum_concurrent_rpcs=a.concurrentes,
         # Primero la traza (también la de una llamada rechazada); después, quién se conecta y quién llama
-        interceptors=[*telemetria.interceptores(), CertificadoDeCliente(a.clientes), TokenDeServicio(validador)],
+        interceptors=[
+            *telemetria.interceptores(),
+            CertificadoDeCliente(a.clientes),
+            TokenLigado(exigir=a.exigir_cnf),  # ejercicio 1 (RFC 8705): el token, de ESTA conexión
+            TokenDeServicio(validador),
+        ],
     )
     servicer = MaquetadorServicer(maquetar, tiempo_minimo=a.tiempo_minimo, trozo=a.trozo)
     pb_grpc.add_MaquetadorServiceServicer_to_server(servicer, servidor)
```

```diff
diff --git a/maquetador/tests/infrastructure/conftest.py b/maquetador/tests/infrastructure/conftest.py
index 35f9464..f5e5bf5 100644
--- a/maquetador/tests/infrastructure/conftest.py
+++ b/maquetador/tests/infrastructure/conftest.py
@@ -191,5 +191,6 @@ def pki(tmp_path_factory) -> Pki:
         "otro-servicio": _cliente(ca.emitir(buena, otro_servicio), confianza),  # de la CA, pero no el permitido
         "caducado": _cliente(ca.emitir(buena, backend, ahora=hace_cien_dias), confianza),  # venció hace 10 días
         "el-del-servidor": _cliente(servidor, confianza),  # el del maquetador: solo serverAuth
+        "gastos-backend-otra-clave": _cliente(ca.emitir(buena, backend), confianza),  # ejercicio 1: otra emisión
     }
     return Pki(directorio, clientes)
```

```python
# maquetador/tests/infrastructure/grpc/test_ejercicio_120_token_ligado.py
"""Ejercicio 1 del 120 (RFC 8705): un token con `cnf.x5t#S256` solo vale por la conexión con ESE certificado."""

import grpc
import pytest

from maquetador.infrastructure.security.token_ligado import huella
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.infrastructure.conftest import autorizado
from tests.infrastructure.grpc.conftest import maquetar
from tests.infrastructure.grpc.peticion import peticion


def ligado_a(pki, cliente: str):
    return autorizado(cnf={"x5t#S256": huella(pki.clientes[cliente].certificado)})


async def llamar(canal, metadata):
    try:
        return (await maquetar(canal, peticion(datos_de_octubre()), metadata=metadata, timeout=3))[0]
    except grpc.aio.AioRpcError as e:
        return e


async def test_ligado_a_su_certificado_vale(arrancar, pki):
    canal = await arrancar(GeneradorFake(b"%PDF ligado"))
    assert await llamar(canal, ligado_a(pki, "gastos-backend")) == b"%PDF ligado"


async def test_ligado_a_otro_certificado_no_vale_aunque_sea_de_gastos_backend(arrancar, pki):
    """El token se pidió con un certificado y se usa con otro (otra instancia, o alguien que lo robó y tiene un
    certificado de la CA): la firma y el `aud` valen, pero no es su conexión."""
    generador = GeneradorFake()
    canal = await arrancar(generador)
    e = await llamar(canal, ligado_a(pki, "gastos-backend-otra-clave"))
    assert e.code() is grpc.StatusCode.UNAUTHENTICATED and e.details() == "El token está ligado a otro certificado"
    assert generador.llamadas == []


async def test_sin_cnf_vale_salvo_que_se_exija(arrancar):
    canal = await arrancar(GeneradorFake(b"%PDF"))
    assert await llamar(canal, autorizado()) == b"%PDF"
    exigente = await arrancar(GeneradorFake(), exigir_cnf=True)
    e = await llamar(exigente, autorizado())
    assert e.code() is grpc.StatusCode.UNAUTHENTICATED and e.details() == "El token no está ligado a un certificado"


@pytest.mark.parametrize("metadata", [None, (("authorization", "Bearer no-es-un-jwt"),)])
async def test_un_token_que_no_vale_lo_responde_el_del_token(arrancar, metadata):
    e = await llamar(await arrancar(GeneradorFake(), exigir_cnf=True), metadata)
    assert e.code() is grpc.StatusCode.UNAUTHENTICATED and e.details() in (
        "Falta el token de servicio",
        "El token de servicio no vale",
    )
```

Las respuestas a las preguntas:

- **De quién acepta Django la cabecera**: solo del Caddy interno, y lo demuestra el secreto de `X-Proxy-Interno`, no la dirección. Sin el secreto (o con otro), la cabecera se ignora, con un WARNING, y el *token* sale sin `cnf`. Por la IP no valdría: con `FORWARDED_ALLOW_IPS="*"`, un contenedor que manda `X-Forwarded-For: <la IP del proxy>` llega a Django con esa `REMOTE_ADDR` (el último test lo comprueba con el *middleware* de uvicorn). Y el camino bueno tampoco encajaría: el Caddy interno añade a `X-Forwarded-For` la IP de quien pidió el *token* (`worker`, `beat`…), así que `REMOTE_ADDR` no sería la del *proxy*. Si no, cualquier contenedor que hable con `web:8000` se inventaría el certificado que quisiera.
- **Si el cliente manda la suya**: Caddy sustituye las dos cabeceras (`header_up`), así que Django solo ve la del certificado de verdad de la conexión (RFC 9440 §2.4 pide justo eso al *proxy*: quitar o sobrescribir la que llegue; §4 lo repite).
- **Qué se gana**: un *token* robado ya no es "al portador" (*bearer*): solo vale por una conexión con **ese** certificado, cuya clave no viaja nunca. Es lo mismo que DPoP (RFC 9449) consigue en la capa de aplicación, firmando cada petición con una clave del cliente, cuando no hay mTLS de por medio.

> ⚠️ **Lo que no se probó aquí**: el Caddy interno, solo delante de un eco (no de Django de verdad); el lado de Django, en sus tests; y `estadisticas-interno` no comprueba `cnf` (solo el maquetador). Para usarlo en un entorno: el servicio de Caddy en `compose.prod.yaml` con su certificado (un perfil más en `crear.py`), `OAUTH_TOKEN_URL_INTERNA` apuntando a él y `OAUTH_CLIENT_CERT_SECRETO`, el mismo, en el `.env` de Django y en el del Caddy (un secreto más en SOPS).

### 2. Cambiar de CA sin cortes

Tres pasos, cada uno con `subir-certificados.sh` y un despliegue: **confiar en las dos** (sigue firmando la vieja), **firmar con la nueva** (mientras se recrean los contenedores, conviven certificados de las dos y todos se entienden) y **retirar la vieja**. `crear.py emitir` ya firma con la **primera** CA del `ca.crt` y comprueba que la clave sea la suya:

```python
# maquetador/tests/infrastructure/grpc/test_ejercicio_120_rotacion.py
"""Ejercicio 2 del 120: cambiar de CA sin cortes, con las dos CA en el ca.crt de confianza durante la rotación.

Los tres pasos del runbook, con el servidor de verdad y clientes de cada CA:
1. todos confían en las dos (la vieja sigue firmando);
2. se firma con la nueva (unos servicios ya tienen el certificado nuevo y otros aún el viejo: se entienden);
3. se retira la vieja (lo que aún tuviera un certificado de ella deja de conectar)."""

import grpc
import pytest

from maquetador.ajustes import Ajustes
from maquetador.application.maquetar_informe_use_case.maquetar_informe_use_case import MaquetarInformeUseCase
from maquetador.infrastructure.grpc.servidor import crear_servidor
from tests.fakes.datos import datos_de_octubre
from tests.fakes.generador_fake import GeneradorFake
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.conftest import EMISOR, GENERADO, ca, validador
from tests.infrastructure.grpc.conftest import maquetar
from tests.infrastructure.grpc.peticion import peticion

VIEJA, NUEVA = ca.crear_ca("Gastos CA interna (2026)"), ca.crear_ca("Gastos CA interna (2031)")
PEM = {"vieja": ca.pem_certificado(VIEJA.certificado), "nueva": ca.pem_certificado(NUEVA.certificado)}


def confianza(*cuales: str) -> bytes:
    return b"".join(PEM[c] for c in cuales)


async def servidor(tmp_path, firma, *confia):
    """El maquetador con su certificado de `firma` y las CA de `confia` en su ca.crt. Devuelve el puerto."""
    autoridad = VIEJA if firma == "vieja" else NUEVA
    ca.guardar([ca.emitir(autoridad, ca.SERVICIOS["maquetador"], desarrollo=True)], confianza(*confia), tmp_path)
    a = Ajustes(
        _env_file=None,
        direccion="127.0.0.1:0",
        direccion_salud="127.0.0.1:0",
        tls_dir=tmp_path / "maquetador",
        emisor=EMISOR,
        jwks_url="http://as.test/jwks",
        tiempo_minimo=0.0,
    )
    caso = MaquetarInformeUseCase(generador=GeneradorFake(b"%PDF"), reloj=RelojFake(GENERADO))
    s, _, puertos = crear_servidor(a, lambda: caso, validador())
    await s.start()
    return s, puertos.servicio


async def conecta(puerto, firma, *confia) -> bool:
    """¿Maqueta un gastos-backend con un certificado de `firma` que confía en `confia`?"""
    autoridad = VIEJA if firma == "vieja" else NUEVA
    e = ca.emitir(autoridad, ca.SERVICIOS["gastos-backend"])
    credenciales = grpc.ssl_channel_credentials(
        confianza(*confia), ca.pem_clave(e.clave), ca.pem_certificado(e.certificado)
    )
    async with grpc.aio.secure_channel(f"localhost:{puerto}", credenciales) as canal:
        try:
            return (await maquetar(canal, peticion(datos_de_octubre()), timeout=3))[0] == b"%PDF"
        except grpc.aio.AioRpcError as error:
            assert error.code() is grpc.StatusCode.UNAVAILABLE  # el handshake no termina
            return False


@pytest.mark.parametrize(
    ("paso", "servidor_firma", "confianza_paso", "esperado"),
    [
        # antes: todo de la vieja; un cliente con la nueva no conecta (aún nadie confía en ella)
        ("antes", "vieja", ("vieja",), {"vieja": True, "nueva": False}),
        # 1: todos confían en las dos; los certificados siguen siendo de la vieja (y uno nuevo ya valdría)
        ("1-confiar", "vieja", ("vieja", "nueva"), {"vieja": True, "nueva": True}),
        # 2: el servidor ya tiene el de la nueva; los clientes, unos y otros: todos conectan
        ("2-firmar", "nueva", ("nueva", "vieja"), {"vieja": True, "nueva": True}),
        # 3: fuera la vieja; lo que quedara con un certificado suyo, fuera
        ("3-retirar", "nueva", ("nueva",), {"vieja": False, "nueva": True}),
    ],
    ids=lambda v: v if isinstance(v, str) else None,
)
async def test_los_tres_pasos(tmp_path, paso, servidor_firma, confianza_paso, esperado):
    s, puerto = await servidor(tmp_path, servidor_firma, *confianza_paso)
    try:
        for firma_cliente, conecta_esperado in esperado.items():
            assert await conecta(puerto, firma_cliente, *confianza_paso) is conecta_esperado, (paso, firma_cliente)
    finally:
        await s.stop(None)


def test_emitir_firma_con_la_primera_del_ca_crt(tmp_path, monkeypatch, capsys):
    """El paso 2: `crear.py emitir` con «nueva + vieja» en el ca.crt firma con la nueva y reparte las dos."""
    import io

    (tmp_path / "ca.crt").write_bytes(confianza("nueva", "vieja"))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(ca.pem_clave(NUEVA.clave))))
    ca.main(["emitir", "--ca-cert", str(tmp_path / "ca.crt"), "--ca-clave", "-", "--salida", str(tmp_path / "out")])
    emitido = ca.x509.load_pem_x509_certificate((tmp_path / "out" / "maquetador" / "tls.crt").read_bytes())
    assert emitido.issuer == NUEVA.certificado.subject
    assert (tmp_path / "out" / "maquetador" / "ca.crt").read_bytes() == confianza("nueva", "vieja")
    with pytest.raises(ValueError, match="no es la del certificado"):  # la clave de la vieja con «nueva» delante
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(ca.pem_clave(VIEJA.clave))))
        ca.main(["emitir", "--ca-cert", str(tmp_path / "ca.crt"), "--ca-clave", "-", "--salida", str(tmp_path / "o2")])
```

```diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -136,6 +136,16 @@ Si el despliegue llega antes de los pasos 2 y 3, `desplegar-desde-ssm.sh` se par
 
 **Secretos por servicio:** `subir-secretos.sh` sube a `/gastos/<entorno>/<servicio>/` (`backend`, `maquetador`, `estadisticas`) y `desplegar-desde-ssm.sh` escribe `.env`, `.env.maquetador` y `.env.estadisticas`. Si el entorno viene del módulo 86 (parámetros en `/gastos/<entorno>/CLAVE`, sin servicio), sube los secretos con el script nuevo y borra los planos: `aws ssm get-parameters-by-path --path /gastos/<entorno>/ --query 'Parameters[].Name' --output text` (sin `--recursive`: solo los del primer nivel) y `aws ssm delete-parameters --names …`. La Lambda de los tickets ya los lee de `/gastos/<entorno>/backend` (Terraform: `apply`).
 
+### Cambiar de CA sin cortes (módulo 120, ejercicio 2)
+
+Antes de que caduque la CA (5 años; la misma alerta, con `tipo=ca`), o si se filtrara su clave. La CA que firma es la **primera** de `infra/ca/<entorno>.crt`; las que van detrás también son de confianza. Cada paso es `infra/aws/subir-certificados.sh <entorno>` y desplegar:
+
+1. **Confiar en las dos.** `uv run infra/ca/crear.py ca --nombre "Gastos CA interna (produccion, 2031)" --salida /tmp/ca-nueva` (y su clave, cifrada aparte: `sops encrypt --filename-override infra/secretos/ca-produccion-nueva.key --input-type binary --output-type binary /tmp/ca-nueva/ca.key > infra/secretos/ca-produccion-nueva.key`, con la regla de `.sops.yaml` de las claves de la CA). `infra/ca/produccion.crt` = la vieja **y después** la nueva. Sigue firmando la vieja, pero todos los servicios ya aceptan certificados de las dos.
+2. **Firmar con la nueva.** `infra/ca/produccion.crt` = la nueva y después la vieja; `infra/secretos/ca-produccion.key` = la clave nueva. Mientras se recrean los contenedores, unos tienen certificado de la nueva y otros de la vieja: se entienden, porque todos confían en las dos.
+3. **Retirar la vieja**, cuando todos los certificados sean de la nueva (`openssl x509 -in tls/<servicio>/tls.crt -noout -issuer` en la máquina): `infra/ca/produccion.crt` = solo la nueva. Borra la clave vieja.
+
+Lo prueba `maquetador/tests/infrastructure/grpc/test_ejercicio_120_rotacion.py`, paso a paso. Si la clave de la CA se filtró, no hay rotación tranquila: los tres pasos seguidos, y el paso 3 cuanto antes (mientras la vieja esté en el ca.crt, quien tenga su clave puede emitir certificados que los servicios aceptan).
+
 ## Rotar la clave de los secretos TOTP (módulo 92)
 
 Los secretos de la verificación en dos pasos están cifrados en la base de datos con `MFA_CLAVES` (Fernet: cifra la primera, descifran todas). Una copia de la base de datos sin la clave no sirve para generar códigos. Para cambiarla, sin que nadie se quede fuera:
```

La clave de la CA nueva se cifra con su nombre (`ca-<entorno>-nueva.key`), y `.sops.yaml` tiene que tener una regla que case con él: la misma de las claves de la CA, solo tu clave de age.

```diff
diff --git a/.sops.yaml b/.sops.yaml
--- a/.sops.yaml
+++ b/.sops.yaml
@@ -6,7 +6,7 @@
 # Ni GitHub ni la EC2 tienen clave de age: los secretos llegan a SSM con infra/aws/subir-secretos.sh, y de ahí los
 # leen la máquina y la Lambda con su rol. Tras cambiar destinatarios: sops updatekeys <archivo>.
 creation_rules:
-  - path_regex: infra/secretos/ca-(produccion|staging)\.key$
+  - path_regex: infra/secretos/ca-(produccion|staging)(-nueva)?\.key$ # -nueva: la de la CA que la sustituye (ejercicio 2)
     age: age1TU_CLAVE_PUBLICA_PERSONAL
   - path_regex: infra/secretos/produccion\.env$
     age: >-
```

**Por qué no basta con emitir todo con la nueva y desplegar**: durante el despliegue, unos contenedores tendrían ya el certificado de la nueva y otros aún el de la vieja, y cada uno solo confiaría en la suya: las llamadas entre ellos fallarían hasta que acabara. Y cualquier cosa que no se redespliegue a la vez (un *worker* que tarda en parar, una máquina que no se actualizó) quedaría fuera. Con el paso 1 primero, cuando llega el certificado nuevo, todos ya confían en él.

### 3. El maquetador sin acceso al IMDS

Una cadena propia en `DOCKER-USER` (la que Docker deja para reglas de quien administra la máquina, y que evalúa antes que las suyas), vaciada y rellenada en cada ejecución (idempotente), con un `DROP` hacia `169.254.169.254` por cada IP de los contenedores con la etiqueta `gastos.imds=bloqueado`:

```bash
#!/usr/bin/env bash
# infra/aws/bloquear-imds.sh — ejercicio 3 del módulo 120: los contenedores que no necesitan AWS (el maquetador), sin
# acceso al IMDS (169.254.169.254).
#   sudo infra/aws/bloquear-imds.sh gastos            # el COMPOSE_PROJECT_NAME del entorno (lo llama desplegar.sh)
#
# Con http_put_response_hop_limit = 2 (infra/terraform/ec2.tf), CUALQUIER contenedor puede pedir al IMDS las
# credenciales del rol de la EC2 (y con ellas leer de SSM los secretos de todos los servicios). El maquetador no
# necesita AWS para nada (sus PDF salen por gRPC), y es el que convierte HTML en PDF: el clásico de SSRF. Un DROP en la
# cadena DOCKER-USER (la que Docker deja para reglas propias, y que evalúa antes que las suyas) corta su tráfico al
# IMDS, sin tocar a los demás contenedores.
#
# Qué contenedores: los del proyecto con la etiqueta gastos.imds=bloqueado, que cada servicio declara en
# compose.prod.yaml (`labels`). Así el script no lleva una lista de servicios que mantener aparte: un servicio nuevo sin
# AWS se protege con su etiqueta, al lado del resto de su configuración.
#
# Por IP de contenedor: cambia cada vez que Compose lo recrea, así que la regla se rehace en cada despliegue (cadena
# propia, vaciada y rellenada: idempotente). Un contenedor nuevo entre `up` y este script tiene unos segundos sin
# regla. Si el maquetador necesitara S3 (sus propios PDF), tendría que usar credenciales propias o URL prefirmadas que
# le mande Django: el rol de la máquina, nunca. En una empresa: un rol por tarea (ECS task roles, EKS Pod Identity).
# No se puede probar fuera de una EC2 (no hay IMDS): comprueba con
#   docker compose exec maquetador python -c "import urllib.request as u; u.urlopen('http://169.254.169.254/', timeout=2)"
# (TimeoutError con la regla; la respuesta del IMDS sin ella).
set -euo pipefail
PROYECTO="${1:?Uso: $0 COMPOSE_PROJECT_NAME}"
[[ $PROYECTO =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "❌ Proyecto no válido: $PROYECTO"; exit 1; }
CADENA="GASTOS-IMDS-${PROYECTO^^}"
CADENA="${CADENA:0:28}" # iptables: nombres de cadena de 28 caracteres como mucho

iptables -N "$CADENA" 2>/dev/null || iptables -F "$CADENA"
iptables -C DOCKER-USER -j "$CADENA" 2>/dev/null || iptables -I DOCKER-USER 1 -j "$CADENA"

n=0
servicios=()
for id in $(docker ps -q --filter "label=com.docker.compose.project=$PROYECTO" --filter "label=gastos.imds=bloqueado"); do
  servicios+=("$(docker inspect -f '{{index .Config.Labels "com.docker.compose.service"}}' "$id")")
  for ip in $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$id"); do
    iptables -A "$CADENA" -s "$ip" -d 169.254.169.254 -j DROP
    n=$((n + 1))
  done
done
echo "✅ $CADENA: $n IP sin acceso al IMDS (${servicios[*]:-ningún contenedor con gastos.imds=bloqueado})"
```

Qué contenedores se quedan sin IMDS lo declara cada servicio en `compose.prod.yaml`, con una etiqueta junto al resto de su configuración, y no una lista de nombres dentro del *script*: un servicio nuevo que tampoco necesite AWS se protege con la misma línea.

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -280,6 +280,8 @@ services:
     tmpfs: [/tmp]
     cap_drop: [ALL]
     security_opt: ["no-new-privileges:true"]
+    labels:
+      gastos.imds: bloqueado # ejercicio 3 del 120: sin el IMDS (infra/aws/bloquear-imds.sh)
     deploy:
       resources:
         # El servidor y sus dos procesos de PDF (MAQUETADOR_PROCESOS, 2 por defecto): unos 300 MiB con los dos
```

`desplegar.sh` lo llama justo después de `docker compose up`, y va en el paquete que se copia a la máquina:

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -56,6 +56,9 @@ $COMPOSE run --rm estadisticas-migrate         # módulo 85: migraciones de Alem
 # volver atrás; quien decide es la comprobación de salud de abajo.
 # shellcheck disable=SC2086
 $COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"
+# Ejercicio 3 del 120: los servicios con la etiqueta gastos.imds=bloqueado (el maquetador), sin el IMDS (y sin las
+# credenciales del rol de la máquina). Sus IP acaban de cambiar: la regla se rehace aquí
+sudo infra/aws/bloquear-imds.sh "$(valor COMPOSE_PROJECT_NAME | cut -d' ' -f1)" || echo "⚠️  no se pudo bloquear el IMDS"
 
 # ── 3. ¿Responde a través de Caddy, con su certificado? ──
 # --resolve: a este mismo servidor, sin depender del DNS (ni de que la máquina se alcance a sí misma por su IP pública)
```

```diff
diff --git a/infra/aws/desplegar-por-ssm.sh b/infra/aws/desplegar-por-ssm.sh
--- a/infra/aws/desplegar-por-ssm.sh
+++ b/infra/aws/desplegar-por-ssm.sh
@@ -22,7 +22,7 @@ printf '%s\n' "$VERSION" > VERSION
 opcionales=()
 [[ -f infra/staging-desde-produccion.sh ]] && opcionales+=(infra/staging-desde-produccion.sh)
 tar -cf "$paquete" VERSION compose.prod.yaml compose.edge.yaml infra/Caddyfile infra/desplegar.sh \
-  infra/aws/desplegar-desde-ssm.sh infra/observabilidad/otelcol.prod.yaml \
+  infra/aws/desplegar-desde-ssm.sh infra/aws/bloquear-imds.sh infra/observabilidad/otelcol.prod.yaml \
   "infra/entornos/$ENTORNO.env" "${opcionales[@]}"
 rm VERSION
 aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar" --region "$AWS_REGION" --only-show-errors
```

Ejecutado dos veces (idempotente) con un maquetador (con la etiqueta) y otro contenedor (sin ella) en marcha, y las reglas que deja:

```text
$ sudo infra/aws/bloquear-imds.sh gastos120   (dos veces: idempotente)
✅ GASTOS-IMDS-GASTOS120: 1 IP sin acceso al IMDS (maquetador)
✅ GASTOS-IMDS-GASTOS120: 1 IP sin acceso al IMDS (maquetador)
$ iptables -S DOCKER-USER; iptables -S GASTOS-IMDS-GASTOS120
-N DOCKER-USER
-A DOCKER-USER -j GASTOS-IMDS-GASTOS120
-N GASTOS-IMDS-GASTOS120
-A GASTOS-IMDS-GASTOS120 -s 172.23.0.3/32 -d 169.254.169.254/32 -j DROP
# maquetador: 172.23.0.3 
# web: 172.23.0.2 
```

> ⚠️ **No se pudo probar contra un IMDS real**: fuera de una EC2 no hay `169.254.169.254` que responda. Lo comprobado es que el *script* crea las reglas (y no las duplica). El corte se comprueba en la máquina con el comando de su cabecera: con la regla, `TimeoutError`; sin ella, la respuesta del IMDS.

- **Por qué en cada despliegue**: la regla va por IP, y la IP del contenedor cambia cada vez que Compose lo recrea. Entre el `up` y el *script* hay unos segundos sin regla.
- **Si el maquetador necesitara S3**: credenciales propias con un permiso mínimo, o URLs prefirmadas que le mande Django (*valet key*, como en el 86b). El rol de la máquina, nunca.
- **Lo de verdad, en una empresa**: un rol por tarea (ECS *task roles*, EKS *Pod Identity*). Bloquear el IMDS por IP es un parche para una sola máquina.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"What's the difference between TLS and mutual TLS?" (¿Qué diferencia hay entre TLS y mTLS?)</summary>

**In English:** In regular TLS only the server presents a certificate: the client checks it against the CAs it trusts and the hostname it's calling, so the client knows who the server is and the channel is encrypted, but the server knows nothing about the client at the transport level. In mutual TLS the server also sends a certificate request, the client presents its own certificate and proves it holds the private key by signing the handshake, and the server validates it against its trusted CAs. After the handshake both sides know who the other is, before any application data flows. It's the common choice for service-to-service traffic with a private CA, while browsers use regular TLS plus cookies or tokens.

**En castellano:** la clave es decir **qué autentica cada uno**: TLS, al servidor; mTLS, a los dos. Y que presentar un certificado no basta: hay que demostrar que tienes su clave (`CertificateVerify`).
</details>

<details>
<summary>"What is a certificate authority, and what's a chain of trust?" (¿Qué es una CA y qué es una cadena de confianza?)</summary>

**In English:** A CA is a key pair plus a certificate whose job is to sign other certificates. Trusting a CA means having its certificate in your trust store; then any certificate it signed, directly or through intermediate CAs, is accepted if the signatures check out, it's within its validity period, and its extensions allow the use: basic constraints say whether it can sign others, key usage and extended key usage say what it's for, and the subject alternative name says which identities it covers. A typical setup is an offline root that only signs an intermediate, and the intermediate issues day-to-day certificates. The CA doesn't take part in handshakes, so its private key can live in an HSM or offline.

**En castellano:** en Gastos, una raíz con `path_length=0` que firma directamente los certificados de servicio, y su clave cifrada con SOPS, solo en el Mac. En una empresa, raíz *offline* más intermedia.
</details>

<details>
<summary>"How do you rotate certificates without downtime?" (¿Cómo rotas certificados sin cortes?)</summary>

**In English:** For leaf certificates it's straightforward if they're short-lived and rotation is automated: issue a new certificate with a new key, deploy it, and restart or hot-reload the process; while some instances have the old one and others the new one, they still trust each other because both are signed by the same CA. I make sure processes actually pick up the new file, for example by putting a fingerprint of the certificate in the service's configuration so the orchestrator recreates the container, and I monitor days to expiry with an alert well before. Rotating the CA itself is the tricky part: first distribute a trust bundle with both the old and the new CA, then start issuing from the new one, and only once every certificate is from the new CA remove the old one from the bundle.

**En castellano:** "primero confiar, después firmar, al final retirar": la misma idea que la rotación de claves de firma del 119 (publicar antes de firmar).
</details>

<details>
<summary>"mTLS or JWTs for service-to-service authentication?" (¿mTLS o JWT entre servicios?)</summary>

**In English:** Both, because they answer different questions. mTLS authenticates the connection: which workload is on the other end, and it encrypts the channel, so the caller also knows it isn't sending data to an impostor. A JWT authenticates the call: which client is making it, which service it's for through the audience, what it may do through scopes, and it expires in minutes; it can also carry an end user when a service acts on someone's behalf. With mTLS alone, anything holding the certificate can do everything; with JWTs alone, tokens travel over a channel that can be read and the client doesn't verify the server. In my project the gRPC server checks the client certificate's identity first and then validates the JWT, and the client sends the JWT as call credentials, which gRPC refuses to send over a non-TLS channel.

**En castellano:** "las dos, porque responden a preguntas distintas" es la respuesta. Y el detalle de las *call credentials* demuestra que lo has montado.
</details>

<details>
<summary>"What's a service mesh, and what does it give you for security?" (¿Qué es una <i>service mesh</i>?)</summary>

**In English:** A service mesh, like Istio or Linkerd, puts a proxy next to each service, as a sidecar or in a per-node mode, and a control plane that configures all of them. For security, the main thing is automatic mTLS: the control plane acts as a CA, issues each workload a short-lived certificate tied to its identity, usually its Kubernetes service account, and rotates it, and the proxies do the mTLS handshake, so application code talks plain HTTP to its local proxy and never handles certificates. On top of that you get authorization policies by workload identity, plus retries, timeouts and telemetry. The cost is another system to run and resource overhead per pod. It doesn't replace application-level identity: you still want JWTs to know which client or user a call is for.

**En castellano:** en Gastos el mTLS está en el código, para entenderlo; una *mesh* lo sacaría del código. Decir el coste (otra pieza que operar) da credibilidad.
</details>

<details>
<summary>"What is SPIFFE?" (¿Qué es SPIFFE?)</summary>

**In English:** SPIFFE is a set of open standards for workload identity. Each workload gets an identity in the form of a URI, like `spiffe://example.org/billing`, delivered as an SVID (SPIFFE Verifiable Identity Document), either an X.509 certificate with that URI in the subject alternative name or a JWT. SPIRE is the reference implementation: agents attest a workload, checking things like which Kubernetes pod or which process it is, before the server issues its SVID, and they rotate them automatically with short lifetimes. The point is that identity doesn't depend on network location or DNS names, and the same identity works across clusters and clouds. Service meshes like Istio use SPIFFE IDs under the hood.

**En castellano:** la diferencia con Gastos: aquí la identidad es el nombre DNS del SAN (`gastos-backend`) y la emite un *script*; con SPIFFE es un ID estándar que la plataforma emite tras comprobar quién eres (*attestation*).
</details>

<details>
<summary>"What are certificate-bound access tokens?" (¿Qué son los <i>certificate-bound tokens</i>?)</summary>

**In English:** They're OAuth access tokens tied to the client's TLS certificate, defined in RFC 8705. When the client gets the token over a mutual TLS connection, the authorization server puts the SHA-256 thumbprint of the client certificate in a `cnf` claim, `x5t#S256`. The resource server then accepts the token only over a connection authenticated with that same certificate, so a stolen token is useless without the matching private key: it stops being a pure bearer token. If TLS is terminated at a proxy, the proxy has to forward the client certificate, for example in the `Client-Cert` header from RFC 9440, and the application must only trust that header from the proxy, which must always overwrite it. And "from the proxy" can't be decided by source IP if the app server takes the client address from X-Forwarded-For, so I have the proxy add a shared secret header that the application checks in constant time. DPoP, RFC 9449, achieves a similar binding at the application layer with a per-request signed proof, when you can't rely on mTLS.

**En castellano:** el ejercicio 1 es exactamente esto. Lo que más se valora: saber que la cabecera del *proxy* solo vale si el *proxy* lo demuestra (un secreto, no la IP, que con `X-Forwarded-For` elige cualquiera) y si el *proxy* la sustituye siempre.
</details>

<details>
<summary>"Where do you store secrets, and how do you keep them separate per service?" (¿Dónde guardas los secretos y cómo los separas por servicio?)</summary>

**In English:** The source of truth is encrypted in the repository with SOPS and age, so changes are versioned and reviewed, and nobody but me can decrypt the production files. A script pushes them to AWS SSM Parameter Store as SecureStrings, under one prefix per service, `/gastos/<environment>/<service>/`. At deploy time the machine reads them with its IAM role and writes one env file per service plus a directory with that service's certificate, and each container only mounts its own, so the PDF service never sees Django's secret key. The honest limit: all containers share the EC2 instance role, and with the metadata hop limit at two any container could get those credentials and read every parameter. Real per-service isolation needs per-task roles, like ECS task roles or EKS Pod Identity; as a stopgap I block the metadata endpoint for containers that don't need AWS.

**En castellano:** la estructura (fuente cifrada → almacén con permisos → solo lo suyo a cada servicio) y **el límite dicho por ti** antes de que lo pregunten. Y la clave de la CA, aparte: ni en SSM.
</details>

<details>
<summary>"Where would you keep the private key of an internal CA?" (¿Dónde guardarías la clave de una CA interna?)</summary>

**In English:** Never on the machines that use the certificates, and not in the same secret store the services can read, because whoever has it can mint a certificate for any service and impersonate it. Ideally in an HSM or a managed CA, like AWS Private CA, where the key never leaves the hardware and issuance is an audited API call controlled by IAM. In my project, which is small, it's encrypted with SOPS so only my key can open it, it's decrypted on my laptop straight into the issuing script's standard input, never touching the disk, and the servers only receive the CA certificate and each service's own certificate and key.

**En castellano:** el argumento es "quien tiene la clave de la CA es cualquier servicio". Saber el precio de la alternativa gestionada (AWS Private CA: 400 $/mes por CA, o 50 $ en el modo de certificados de vida corta) demuestra criterio.
</details>

<details>
<summary>"Why short-lived certificates? Why not revoke them?" (¿Por qué certificados de vida corta? ¿Por qué no revocarlos?)</summary>

**In English:** Revocation in practice is weak: CRLs and OCSP need infrastructure, clients often don't check them or fail open, and for an internal CA you'd have to build and run all of that. Short lifetimes bound the damage of a leaked key without any of it: a stolen key is only useful until the certificate expires. The price is that rotation must be automated and monitored, otherwise short-lived certificates turn into outages, so I export days-to-expiry as a metric and alert at fourteen days. The industry is moving the same way: public TLS certificates are going down to 200 days in 2026 and 47 by 2029, and meshes use certificates that live hours.

**En castellano:** "vida corta en vez de revocación, a cambio de automatizar y vigilar la rotación" es la frase.
</details>

<details>
<summary>"Your services all run on one VM. Does mTLS still make sense?" (Todo corre en una VM: ¿tiene sentido mTLS?)</summary>

**In English:** It helps less than people think, and I'd say so. On a single host the traffic never leaves the machine, and root on the host has every key anyway, so mTLS doesn't protect against a host compromise. What it does protect against is a compromised container on the same network: it can't connect to services without a certificate, it can't impersonate a server to steal tokens, and it can't sniff plaintext traffic. It also means the setup is already correct when services move to separate machines or a cluster, where traffic does cross a network you don't control. The bigger gap on a single VM is usually the shared instance role, which per-task roles fix.

**En castellano:** decir el límite antes de que te lo digan; es lo que separa a quien lo ha montado de quien lo ha leído.
</details>

<details>
<summary>"How would you debug a failing mTLS handshake?" (¿Cómo depuras un <i>handshake</i> de mTLS que falla?)</summary>

**In English:** First, look at the server's logs, not the client's: with TLS 1.3 the server verifies the client certificate after the client has finished its part of the handshake, so a rejected client often just sees the connection closed, or with grpcurl a deadline exceeded. The server log names the reason: no certificate, unknown CA, verification failed, or wrong version when someone speaks plain text to a TLS port. Then check the certificates themselves with `openssl x509 -text`: issuer and the CA bundle, validity dates and clock skew, subject alternative names against the hostname the client uses, extended key usage for the role, and with Python 3.13's strict mode, key usage on the CA and the authority key identifier. Finally test the handshake directly with `openssl s_client -cert -key -CAfile` to separate TLS problems from application ones.

**En castellano:** "el porqué está en el *log* del servidor" y la lista de lo que se mira en el certificado (emisor, fechas, SAN, EKU) es lo que se espera oír.
</details>
