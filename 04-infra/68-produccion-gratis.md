# 68 · Producción en AWS con el plan gratuito: una EC2 con Docker Compose

> **Objetivo:** poner **el proyecto completo** (Django + Celery + RabbitMQ + Redis + PostgreSQL + Channels + Angular) en Internet, con dominio y HTTPS, pagando con los créditos del plan gratuito de AWS: una EC2 x86 con Docker Compose y Caddy, S3 para los archivos y las copias **sin una sola clave** (con el rol de la máquina), un presupuesto que avisa por email y la máquina encendida solo cuando la usas.
>
> **Documentación oficial:** [AWS Free Tier](https://aws.amazon.com/free/) · [Planes gratuito y de pago](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) · [EC2 en el plan gratuito](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) · [Roles de IAM para EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html) · [IMDSv2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html) · [El *port* 25 en EC2](https://repost.aws/knowledge-center/ec2-port-25-throttle) · [Docker en Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Caddy](https://caddyserver.com/docs/)
>
> ⚠️ **Los planes gratuitos y los precios cambian.** Todo lo de este módulo está comprobado en noviembre de 2026, en la región `eu-west-1` (Irlanda); revisa las páginas oficiales antes de empezar.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el paso a paso de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Quieres enseñar Gastos en una entrevista: "aquí está, en `https://tugastos.duckdns.org`, súbele un ticket". Y no quieres pagar. Buscas un *hosting* gratuito y te encuentras con esto:

1. **Las plataformas gratuitas se duermen.** Render apaga tu *backend* a los 15 minutos sin tráfico: el entrevistador espera un minuto mirando una pantalla en blanco.
2. **No hay sitio para los procesos de fondo.** Gastos no es solo una web: son diez *containers* (PostgreSQL, RabbitMQ, Redis, dos *workers*, *beat*…). Casi ningún plan gratuito ejecuta *background workers* de forma permanente.
3. **Una máquina en la nube trae sus propios problemas.** ¿Cómo lee la app el *bucket* de S3 sin dejar una clave de AWS en un `.env` que acabará en un *backup*, un *log* o un *commit*? ¿Y qué pasa si alguien encuentra un fallo en tu app y lo usa para pedirle esa clave a la máquina?

La solución de este módulo: **una EC2 del plan gratuito de AWS para todo lo que tiene procesos o *state***, con el mismo `compose.prod.yaml` de los módulos 64-67; **S3 para los archivos y las copias, con el rol de IAM de la máquina** (credenciales temporales que AWS rota sola: nada que copiar ni que filtrar); y la máquina **apagada cuando no la usas**, porque los créditos se gastan por horas encendida.

### La idea en una imagen

![Qué va dentro de la EC2 y qué servicios van fuera](img/68-mapa.svg)

- **Dentro de la EC2**, lo que no puede dormirse y lo que guarda datos: el *proxy*, la web, los *workers*, PostgreSQL, Redis y RabbitMQ. Cabe en 4 GB: ~1,2 GB en reposo, y la *swap* para los picos del OCR (§2).
- **Fuera**, lo que otros hacen mejor: los archivos y las copias en S3 (si la máquina desaparece, siguen ahí), el email por un proveedor SMTP (AWS restringe el *port* 25), las *images* en GHCR y la vigilancia.
- **x86** (`amd64`): la `c7i-flex.large` es Intel. Por eso `release.yml` construye solo `linux/amd64`, sin QEMU (módulo 66).
- **Portabilidad**: el *deployment* no depende de AWS. Copiar `compose.prod.yaml`, `infra/` y `.env` a otra máquina es todo el "cambio de proveedor"; lo único propio de AWS es que S3 se lee con el rol, y fuera de AWS se le pasan claves (§4).

![Cómo consigue el container credenciales temporales sin una sola clave en .env](img/68-credenciales.svg)

La segunda imagen es la idea nueva del módulo. La EC2 lleva un **perfil de instancia** con un rol de IAM (`gastos-ec2`), y dentro de la máquina hay un servicio de metadatos, el **IMDS** (*Instance Metadata Service*), en la dirección `169.254.169.254`. boto3 (lo que usa `django-storages` para S3) le pide al IMDS las credenciales temporales del rol, y con ellas firma cada petición a S3. En `.env` no hay `S3_ACCESS_KEY` ni `S3_SECRET_KEY`.

Ese IMDS es también la puerta que hay que vigilar:

- **Con IMDSv1** respondía a cualquier `GET`. Si tu app tiene una vulnerabilidad **SSRF** (*Server-Side Request Forgery*: la app hace una petición a la URL que le manda el usuario, sin mirar adónde va), un atacante le pide `http://169.254.169.254/…/security-credentials/gastos-ec2` y se lleva las credenciales del rol. Fue el agujero del robo a Capital One en 2019.
- **IMDSv2** exige primero un `PUT` con una cabecera especial para conseguir un *token*, y luego el `GET` con ese *token*. Una SSRF típica (la app hace un `GET` a una URL) no puede hacer ni lo uno ni lo otro. En Gastos: **solo v2** (`HttpTokens=required`).
- **El *hop limit*.** La respuesta del `PUT` sale con un TTL de IP igual al *hop limit*. Desde un *container* hay un salto más (el *bridge* de Docker): con *hop limit* 1, el *token* nunca llega al *container* y boto3 se queda sin credenciales. En Gastos: **2**.

### Pruébalo: el IMDS, con una SSRF de por medio

No hace falta una cuenta de AWS para verlo. Un *container* hace de IMDS, en su misma IP (`169.254.169.254`) y con sus dos versiones; otro hace de app con una SSRF; y un tercero hace de atacante.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/68-imds/`, fuera de la biblioteca y de Gastos, con Docker Desktop arrancado. Crea ahí los tres archivos de abajo (`imds.py`, `app.py` y `probar.sh`) y lanza el último desde esa carpeta. `probar.sh` crea la red y los *containers*, y los borra al acabar (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# imds.py: un servicio de metadatos de EC2 de juguete (IMDS), con sus dos versiones
import os, secrets, time
from http.server import BaseHTTPRequestHandler, HTTPServer

VERSION = os.environ["IMDS"]          # "v1": responde a cualquier GET · "v2": exige antes un token de sesión (PUT)
ROL = "gastos-ec2"
CREDENCIALES = '{"AccessKeyId": "ASIA-DE-JUGUETE", "SecretAccessKey": "secreto-de-juguete", "Token": "..."}'
TOKENS = {}                           # token -> caducidad

class IMDS(BaseHTTPRequestHandler):
    def do_PUT(self):
        if self.path != "/latest/api/token" or "X-aws-ec2-metadata-token-ttl-seconds" not in self.headers:
            return self._responder(400, "")
        token = secrets.token_urlsafe(32)
        TOKENS[token] = time.time() + int(self.headers["X-aws-ec2-metadata-token-ttl-seconds"])
        self._responder(200, token)

    def do_GET(self):
        if VERSION == "v2" and TOKENS.get(self.headers.get("X-aws-ec2-metadata-token", ""), 0) < time.time():
            return self._responder(401, "")
        rutas = {"/latest/meta-data/iam/security-credentials/": ROL,
                 f"/latest/meta-data/iam/security-credentials/{ROL}": CREDENCIALES}
        self._responder(200, rutas[self.path]) if self.path in rutas else self._responder(404, "")

    def _responder(self, codigo, cuerpo):
        self.send_response(codigo); self.end_headers(); self.wfile.write(cuerpo.encode())

    def log_message(self, *args): pass

HTTPServer(("", 80), IMDS).serve_forever()
```

```python
# app.py: una "vista previa de enlaces" con el fallo de siempre: pide la URL que le den, sin mirar adónde va (SSRF)
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

class App(BaseHTTPRequestHandler):
    def do_GET(self):
        url = parse_qs(urlparse(self.path).query).get("url", [""])[0]
        try:
            cuerpo, codigo = urlopen(url, timeout=3).read(), 200      # ← la línea del fallo
        except Exception as e:
            cuerpo, codigo = f"{e}".encode(), 502
        self.send_response(codigo); self.end_headers(); self.wfile.write(cuerpo)

    def log_message(self, *args): pass

HTTPServer(("", 8000), App).serve_forever()
```

```bash
#!/usr/bin/env bash
# probar.sh: la app y el IMDS en una red con la IP de verdad del IMDS (169.254.169.254), y un ataque por SSRF
set -u
CREDS=http://169.254.169.254/latest/meta-data/iam/security-credentials/
docker network create --subnet 169.254.169.0/24 ec2 >/dev/null
docker run -d --name app --network ec2 -v ./app.py:/app.py:ro python:3.13-slim python /app.py >/dev/null
for version in v1 v2; do
  docker run -d --name imds --network ec2 --ip 169.254.169.254 -e IMDS=$version -v ./imds.py:/imds.py:ro \
    python:3.13-slim python /imds.py >/dev/null
  sleep 2
  echo "== IMDS$version · el atacante pide a la app: /?url=$CREDS"
  rol=$(docker run --rm --network ec2 curlimages/curl:8.23.0 -s "http://app:8000/?url=$CREDS")
  echo "   respuesta: $rol"
  [[ $rol == gastos-ec2 ]] && docker run --rm --network ec2 curlimages/curl:8.23.0 -s "http://app:8000/?url=$CREDS$rol" && echo
  docker rm -f imds >/dev/null
done
echo "== IMDSv2 desde la propia máquina (lo que hace boto3): PUT del token y luego GET con él"
docker run -d --name imds --network ec2 --ip 169.254.169.254 -e IMDS=v2 -v ./imds.py:/imds.py:ro \
  python:3.13-slim python /imds.py >/dev/null
sleep 2
docker run --rm --network ec2 curlimages/curl:8.23.0 -s -o /dev/null -w "   sin token: %{http_code}\n" ${CREDS}gastos-ec2
docker run --rm --network ec2 --entrypoint sh curlimages/curl:8.23.0 -c '
  T=$(curl -s -X PUT -H "X-aws-ec2-metadata-token-ttl-seconds: 60" http://169.254.169.254/latest/api/token)
  curl -s -o /dev/null -w "   con token: %{http_code}\n" -H "X-aws-ec2-metadata-token: $T" '"${CREDS}gastos-ec2"
docker rm -f imds app >/dev/null; docker network rm ec2 >/dev/null
```

```bash
chmod +x probar.sh && ./probar.sh
```

```text
== IMDSv1 · el atacante pide a la app: /?url=http://169.254.169.254/latest/meta-data/iam/security-credentials/
   respuesta: gastos-ec2
{"AccessKeyId": "ASIA-DE-JUGUETE", "SecretAccessKey": "secreto-de-juguete", "Token": "..."}
== IMDSv2 · el atacante pide a la app: /?url=http://169.254.169.254/latest/meta-data/iam/security-credentials/
   respuesta: HTTP Error 401: Unauthorized
== IMDSv2 desde la propia máquina (lo que hace boto3): PUT del token y luego GET con él
   sin token: 401
   con token: 200
```

Lo que tienes que ver:

- **Con v1, dos peticiones bastan:** la primera da el nombre del rol, la segunda sus credenciales. El atacante no ha entrado en la máquina: ha usado tu app como recadero.
- **Con v2, la misma SSRF recibe un 401.** La app hace un `GET` sin cabecera; el IMDS exige un *token* que solo se consigue con un `PUT`. boto3 sí lo hace (el último bloque), así que a la app legítima no le cambia nada.
- **IMDSv2 es defensa en profundidad, no el arreglo.** El arreglo es no tener la SSRF: si un día Gastos pide URLs que manda el usuario (importar un extracto desde un enlace, por ejemplo), se valida el destino (solo `https`, nada de IPs privadas ni de `169.254.0.0/16`) antes de pedirla. Lo mismo que con las consultas SQL: lo que llega del usuario nunca va tal cual a una petición.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| EC2 `c7i-flex.large` (2 vCPU / 4 GB) | Sitio para los diez *containers*, sin dormirse | Un plan gratuito que se duerme y no tiene *workers* |
| *Swap* de 4 GB | Los picos del OCR no tumban PostgreSQL | El *OOM killer* mata un *container* con cada ticket grande |
| **Elastic IP** | La IP no cambia al apagar y encender la máquina | El DNS apunta a una IP que ya no es tuya |
| *Security group* (22, 80, 443) | El tráfico llega a Caddy y a SSH, y nada más | Sin 80/443, la web no responde; con todo abierto, PostgreSQL a la vista |
| Rol `gastos-ec2` (perfil de instancia) | S3 sin claves en `.env` | Claves de larga duración que acaban en un *backup* o un *log* |
| IMDSv2 (`HttpTokens=required`) | Una SSRF no puede robar las credenciales del rol | El agujero de Capital One |
| *Hop limit* 2 | Los *containers* llegan al IMDS | `NoCredentialsError` al subir el primer ticket |
| *Images* `linux/amd64` | Corren en la `c7i-flex` (Intel) | `exec format error` si alguien publica solo `arm64` |
| Dominio (DuckDNS o propio) apuntando a la Elastic IP | Caddy puede pedir el certificado a Let's Encrypt | Sin HTTPS, y Let's Encrypt reintentando cada vez más despacio |
| Proveedor SMTP por el 587 | Los emails salen (y no van a *spam* con SPF, *Sender Policy Framework*, y DKIM) | AWS restringe el 25: los emails no salen |
| Presupuesto de 30 $ sin contar créditos | Te enteras de lo que gastas **antes** de que se acaben los créditos | Los créditos se agotan en silencio y la cuenta se cierra (§1) |
| `stop-instances` al acabar | Los créditos se gastan solo mientras practicas | ~66 $ al mes con la máquina siempre encendida |

### Dónde lo verás en Gastos

- **`compose.prod.yaml`** y **`infra/desplegar.sh`** (módulos 64, 66 y 83): exactamente los mismos que en local; en la EC2 solo cambian `.env`, el dominio y los servicios externos.
- **`backend/config/settings/prod.py`** (módulo 83): S3 con `access_key`, `secret_key` y `endpoint_url` a `None` si las variables están vacías. Con `None`, boto3 busca las credenciales en su cadena (*credential chain*), y en la EC2 la encuentra en el IMDS.
- **`infra/backup.sh`** (módulos 67 y 83): `aws s3 cp` al *bucket* de copias, con el mismo rol.
- **`.github/workflows/release.yml`** (módulo 83): construye `linux/amd64` y despliega por SSH en `/opt/gastos`.
- **`.env.example`** (módulo 83): `DOMINIO`, `S3_BUCKET`, `S3_BACKUP_BUCKET`, `SMTP_*`, `IA_API_KEY`… lo que rellenas en el servidor (`chmod 600`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. La app arranca en la EC2 pero subir un ticket da <code>NoCredentialsError</code>. Desde la propia máquina, <code>aws s3 ls</code> funciona. ¿Qué miras?</summary>

El *hop limit* del IMDS. La máquina está a un salto del IMDS y el *container* a dos: con *hop limit* 1, el *token* de IMDSv2 se pierde en el *bridge* de Docker. `aws ec2 modify-instance-metadata-options --instance-id … --http-put-response-hop-limit 2` lo arregla en caliente, sin reiniciar.
</details>

<details>
<summary>2. ¿Por qué no crear un usuario de IAM con una clave de acceso y ponerla en <code>.env</code>? Es lo que dicen muchos tutoriales.</summary>

Porque esa clave no caduca: si se filtra (un `.env` en un *backup*, un `docker inspect` en un *log*, un *commit* despistado), sirve hasta que alguien se dé cuenta y la revoque. Las del rol son temporales y AWS las rota sola, no están en ningún archivo y solo se pueden pedir desde la máquina. Y con IMDSv2, ni siquiera a través de la app.
</details>

<details>
<summary>3. Has apagado la EC2 con <code>stop-instances</code> para no gastar. ¿Pierdes los datos de PostgreSQL? ¿Y si la terminas (<code>terminate-instances</code>)?</summary>

Con *stop*, no: el disco (EBS, *Elastic Block Store*) sigue ahí, con los *volumes* de Docker dentro, y la Elastic IP también. Al encenderla, `restart: unless-stopped` levanta los *containers* solos. Con *terminate*, el disco de arranque se borra con la máquina: PostgreSQL desaparece y solo te quedan los archivos y las copias de S3. Por eso las copias van fuera.
</details>

<details>
<summary>4. Te piden mover Gastos de AWS a un VPS de Hetzner. ¿Qué cambia?</summary>

Casi nada: instalar Docker, copiar `compose.prod.yaml`, `infra/` y `.env`, apuntar el DNS a la nueva IP, restaurar la última copia de la base de datos y ejecutar `desplegar.sh`. Lo único propio de AWS es S3 con el rol: fuera de AWS no hay IMDS, así que en `.env` van `S3_ENDPOINT_URL` y las claves de un S3 compatible (Cloudflare R2, por ejemplo), y `backup.sh` necesita otra forma de subir la copia.
</details>

> **Ahora sí, el detalle.** Qué da el plan gratuito y cuánto cuesta cada hora (§1), si cabe todo en 4 GB (§2), el paso a paso: cuenta, S3 y rol, máquina, servidor, dominio, email, *deployment* y encender y apagar (§3), y qué hacer sin AWS (§4). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué da el plan gratuito de AWS (noviembre de 2026)

Desde julio de 2025, las cuentas nuevas eligen al registrarse entre el **plan gratuito** (*Free Plan*) y el de pago:

| | Plan gratuito |
|---|---|
| Créditos | **100 $** al registrarte y **hasta 100 $ más** completando actividades (lanzar una EC2, crear un presupuesto…) |
| Duración | **6 meses** o hasta que se acaben los créditos, lo que llegue antes |
| Al terminar | La cuenta **se cierra**: pierdes el acceso a los recursos. AWS los guarda **90 días**, y en ese plazo puedes pasar al plan de pago (los créditos que queden se aplican a las facturas). Después, lo borra todo |
| EC2 permitidas | `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`, **`c7i-flex.large`**, **`m7i-flex.large`** |
| Lo que no deja | Lo que podría gastar más que los créditos: *Savings Plans*, *Reserved Instances*, algunas ofertas del *Marketplace* |

**Los créditos se gastan por uso**, y esto cambia cómo trabajas. Precios *on-demand* en `eu-west-1`:

| Recurso | Precio | Al mes, siempre encendido |
|---|---|---|
| EC2 `c7i-flex.large` (2 vCPU, 4 GB) | 0,091 $/h | ~66 $ |
| EC2 `m7i-flex.large` (2 vCPU, 8 GB) | 0,107 $/h | ~78 $ |
| Disco gp3 de 30 GB | por GB al mes | ~2,6 $ (encendida o apagada) |
| IPv4 pública (la Elastic IP) | 0,005 $/h | ~3,6 $ (encendida o apagada) |

Con la máquina siempre encendida, los créditos duran unos tres meses. **Apagada (`stop`) no se pagan las horas de EC2**, solo el disco y la IP (~6 $/mes). Si la enciendes para practicar o para una entrevista, unas pocas horas a la semana, los créditos duran los seis meses de sobra. Por eso el módulo termina con dos órdenes, encender y apagar (§3.9).

**¿Por qué `c7i-flex.large` y no `t3.small`?** Las `t3` y `t4g` son *burstable*: acumulan "créditos de CPU" en reposo y los gastan en los picos. Con 2 GB y un OCR que se come la CPU, una `t3.small` se queda corta de memoria y de CPU a la vez. Las `flex` garantizan siempre un 40 % de cada vCPU y pueden usar el 100 % el 95 % del tiempo: en la práctica, toda la CPU salvo que la tengas al máximo de forma continua. Y no hay créditos de CPU que vigilar. Y las `t4g` son ARM (Graviton): funcionarían con *images* `arm64`, pero el resto del curso (módulo 86) usa `amd64`.

> 💡 **¿Y después de los seis meses?** Si el proyecto ya te ha servido (las entrevistas, la demo), puedes dejar que la cuenta se cierre, o pasar al plan de pago y seguir con el mismo presupuesto. El *deployment* también funciona tal cual en un VPS de 4-6 €/mes (§4).

## 2. ¿Cabe todo en 4 GB?

| *Service* | Memoria aproximada |
|---|---|
| PostgreSQL 17 | 0,5 - 1,5 GB |
| Redis (*cache*, Channels, resultados) | 50 - 256 MB (limitado con `maxmemory`) |
| RabbitMQ | 150 - 300 MB |
| Web (gunicorn, 3 *workers* uvicorn) | 450 - 700 MB |
| Celery *worker* (2 procesos) | 300 - 500 MB |
| Celery *worker* OCR (1 proceso, Tesseract) | 300 MB - 1,5 GB en picos |
| Celery *beat* | ~100 MB |
| *Worker* de `django.tasks` (`db_worker`) | ~100 MB |
| Caddy + *static files* | ~50 MB |
| **Total** | **~2,0 - 5,0 GB** con carga |

> 🔎 Medido con `docker stats` en el proyecto desplegado con `compose.prod.yaml`, en reposo y con datos de ejemplo: web 355 MB, *worker* 236 MB, *worker* OCR 135 MB (sube mientras procesa un ticket), *beat* 112 MB, `db_worker` 107 MB, RabbitMQ 108 MB, PostgreSQL 72 MB, Caddy 32 MB y Redis 6 MB. Total: **~1,2 GB**. La tabla de arriba es el margen para la carga real.

En reposo sobra la mitad de la memoria. Con carga, el peor caso pasa de 4 GB: para eso está la *swap* de 4 GB (§3.4), que absorbe los picos del OCR sin que el *OOM killer* mate a nadie. Si vas a enseñarlo con varios usuarios subiendo tickets a la vez, la `m7i-flex.large` (8 GB) es la misma máquina con el doble de memoria, por 0,016 $ más la hora: se cambia apagándola, `modify-instance-attribute --instance-type` y encendiéndola.

La CPU (2 vCPU) es suficiente para un proyecto personal o de demostración con decenas de usuarios. Lo más pesado es el OCR: por eso tiene su propia *queue* con un solo proceso (módulos 26 y 64), para que nunca se coma la CPU de la web.

## 3. Paso a paso

> 📁 **Dónde:** en una terminal **del Mac** (no en el contenedor de desarrollo: `aws configure sso` abre el navegador), con la CLI instalada (`brew install awscli`). Haz §3.1-§3.3 en la misma terminal: cada bloque usa variables del anterior (`$CUENTA`, `$SG`, `$INSTANCIA`, `$EIP`).

Todo con la CLI de AWS (`aws`), para que puedas repetirlo y ver qué hace cada paso. La consola web hace lo mismo con formularios; donde un ajuste está escondido, se dice dónde.

> 🔎 Las órdenes de §3.1 a §3.9 están comprobadas contra moto (un simulador de AWS; lo usan los tests del módulo 86b), que valida su sintaxis y sus parámetros. Lo que solo puede comprobarse en AWS (el arranque real, el IMDS, Let's Encrypt) está marcado como tal en el ejercicio.

### 3.1 La cuenta

1. Regístrate en AWS y elige el **plan gratuito**.
2. **MFA en el usuario *root*** (el email con el que te registraste): *Security credentials → Assign MFA device*. El *root* puede cerrar la cuenta y cambiar el método de pago: es lo primero que se protege.
3. **No trabajes con el *root*.** En *IAM Identity Center*, crea tu usuario con el conjunto de permisos `AdministratorAccess`, y en tu ordenador:

```bash
aws configure sso                 # el portal de IAM Identity Center, tu usuario, la región eu-west-1
aws sts get-caller-identity       # tu cuenta y tu usuario: ya puedes usar la CLI
```

Con SSO, la CLI tampoco guarda claves de larga duración: pide credenciales temporales al iniciar sesión (`aws sso login`), igual que la EC2 al IMDS.

4. **El presupuesto, antes que nada más.** 30 $ al mes, **sin contar los créditos** (`IncludeCredit: false`): así mide lo que estás gastando de verdad. Con los créditos dentro, el gasto neto sería 0 $ hasta que se acabaran, y te enterarías tarde.

```bash
CUENTA=$(aws sts get-caller-identity --query Account --output text)
EMAIL=tu@email.com
aws budgets create-budget --account-id "$CUENTA" \
  --budget '{"BudgetName": "gastos", "BudgetType": "COST", "TimeUnit": "MONTHLY",
             "BudgetLimit": {"Amount": "30", "Unit": "USD"},
             "CostTypes": {"IncludeCredit": false}}' \
  --notifications-with-subscribers "[
    {\"Notification\": {\"NotificationType\": \"ACTUAL\", \"ComparisonOperator\": \"GREATER_THAN\", \"Threshold\": 50},
     \"Subscribers\": [{\"SubscriptionType\": \"EMAIL\", \"Address\": \"$EMAIL\"}]},
    {\"Notification\": {\"NotificationType\": \"FORECASTED\", \"ComparisonOperator\": \"GREATER_THAN\", \"Threshold\": 100},
     \"Subscribers\": [{\"SubscriptionType\": \"EMAIL\", \"Address\": \"$EMAIL\"}]}]"
```

Dos avisos: cuando lo **gastado** pasa del 50 % (15 $) y cuando lo **previsto** para el mes pasa del 100 %. El segundo es el útil: si te dejas la máquina encendida, la previsión del mes pasa de 30 $ antes de que lo gastado llegue a 15 $. (AWS necesita unas semanas de historial para prever: el primer mes, el aviso que cuenta es el del 50 %).

### 3.2 S3 y el rol de la máquina

Dos *buckets*: los archivos de la app (tickets, extractos) y las copias de PostgreSQL. Los nombres de S3 son únicos en todo el mundo: el ID de la cuenta al final los hace tuyos.

```bash
REGION=eu-west-1
CUENTA=$(aws sts get-caller-identity --query Account --output text)
ARCHIVOS=gastos-archivos-$CUENTA
COPIAS=gastos-copias-$CUENTA

for b in "$ARCHIVOS" "$COPIAS"; do
  aws s3api create-bucket --bucket "$b" --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  aws s3api put-public-access-block --bucket "$b" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
done
# Las copias de más de 30 días, las borra S3 sola: backup.sh solo sube
aws s3api put-bucket-lifecycle-configuration --bucket "$COPIAS" --lifecycle-configuration \
  '{"Rules": [{"ID": "copias-de-30-dias", "Status": "Enabled", "Filter": {"Prefix": "postgres/"}, "Expiration": {"Days": 30}}]}'
```

- **Privados los dos.** Los *buckets* nuevos ya bloquean el acceso público, pero el `put-public-access-block` lo deja escrito: nadie lo quita sin querer. Las fotos de los tickets se ven con URLs firmadas que caducan a los 5 minutos (`querystring_expire = 300`, módulo 83).
- **Cifrados**: S3 cifra todo objeto nuevo con SSE-S3 por defecto.

Ahora el rol. Dos políticas: la de **confianza** (quién puede asumir el rol: el servicio EC2) y la de **permisos** (qué puede hacer: lo justo en esos dos *buckets*).

```bash
aws iam create-role --role-name gastos-ec2 --query Role.Arn --output text --assume-role-policy-document \
  '{"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}'

cat > politica-s3.json <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {"Sid": "Archivos", "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
     "Resource": "arn:aws:s3:::$ARCHIVOS/*"},
    {"Sid": "ListarArchivos", "Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::$ARCHIVOS"},
    {"Sid": "Copias", "Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::$COPIAS/postgres/*"}
  ]
}
JSON
aws iam put-role-policy --role-name gastos-ec2 --policy-name s3 --policy-document file://politica-s3.json

# El perfil de instancia: el "envoltorio" con el que una EC2 lleva un rol
aws iam create-instance-profile --instance-profile-name gastos-ec2 >/dev/null
aws iam add-role-to-instance-profile --instance-profile-name gastos-ec2 --role-name gastos-ec2
```

Fíjate en lo que **no** puede hacer el rol: no puede leer ni borrar las copias, solo escribirlas en `postgres/`. Si alguien entra en la máquina, puede llevarse la base de datos que ya tiene delante, pero no borrar el historial de copias para que no puedas recuperarte. Es el **mínimo privilegio** (*least privilege*): cada permiso, para una tarea concreta.

### 3.3 La máquina

```bash
# Tu clave SSH pública (la privada no sale de tu ordenador)
aws ec2 import-key-pair --key-name gastos --public-key-material fileb://~/.ssh/id_ed25519.pub

# El cortafuegos: SSH, HTTP, HTTPS y HTTP/3. Nada más (ni PostgreSQL, ni RabbitMQ, ni Redis)
SG=$(aws ec2 create-security-group --group-name gastos --description "Gastos: SSH, HTTP y HTTPS" \
  --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
  'IpProtocol=tcp,FromPort=22,ToPort=22,IpRanges=[{CidrIp=0.0.0.0/0,Description=SSH solo con clave}]' \
  'IpProtocol=tcp,FromPort=80,ToPort=80,IpRanges=[{CidrIp=0.0.0.0/0}]' \
  'IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=0.0.0.0/0}]' \
  'IpProtocol=udp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=0.0.0.0/0,Description=HTTP/3}]' >/dev/null

# Ubuntu 24.04 amd64: Canonical publica el ID de su última AMI en un parámetro público de SSM
AMI=$(aws ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)

INSTANCIA=$(aws ec2 run-instances --image-id "$AMI" --instance-type c7i-flex.large --key-name gastos \
  --security-group-ids "$SG" --iam-instance-profile Name=gastos-ec2 \
  --metadata-options HttpTokens=required,HttpPutResponseHopLimit=2,HttpEndpoint=enabled \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=30,VolumeType=gp3,Encrypted=true}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=gastos}]' \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids "$INSTANCIA"

# La Elastic IP: la misma aunque apagues y enciendas la máquina
EIP=$(aws ec2 allocate-address --domain vpc --tag-specifications 'ResourceType=elastic-ip,Tags=[{Key=Name,Value=gastos}]' \
  --query AllocationId --output text)
aws ec2 associate-address --instance-id "$INSTANCIA" --allocation-id "$EIP" >/dev/null
aws ec2 describe-addresses --allocation-ids "$EIP" --query 'Addresses[0].PublicIp' --output text
```

Lo que hace cada parámetro de `run-instances`:

- **`--iam-instance-profile`**: el rol de §3.2. Es lo que hace que S3 funcione sin claves.
- **`--metadata-options`**: `HttpTokens=required` es "solo IMDSv2" y `HttpPutResponseHopLimit=2` deja llegar a los *containers* (§0). En la consola, los dos están en *Advanced details → Metadata version* y *Metadata response hop limit*.
- **`--block-device-mappings`**: 30 GB gp3 **cifrado**. Las *images* de Docker (~3 GB), PostgreSQL y la *swap* caben con holgura; el disco se paga encendida o apagada, así que no te pases.
- **La VPC (*Virtual Private Cloud*) por defecto**: sin `--subnet-id`, la máquina va a la red que AWS crea en cada región, con *subnets* públicas. Para una sola máquina basta; el módulo 86 la describe con Terraform.

**El *port* 22 abierto a todo el mundo** necesita una explicación. Lo ideal sería abrirlo solo a tu IP, pero el *deployment* de `release.yml` entra por SSH **desde los *runners* de GitHub**, y sus IPs cambian en cada ejecución. Así que SSH queda abierto, pero solo con clave (sin contraseñas, sin *root*: el *hardening* de §3.4) y con fail2ban. El módulo 86 cierra el 22 del todo: el *deployment* va por SSM (*AWS Systems Manager*), sin SSH.

> ⚠️ **Una Elastic IP sin asociar también cuesta** (los mismos 0,005 $/h). Si un día borras la máquina para siempre, libérala: `aws ec2 release-address --allocation-id "$EIP"`.

### 3.4 Preparar el servidor

Antes del primer SSH, la **huella** (*fingerprint*) de la máquina. La primera conexión pregunta "¿te fías de esta clave?", y la respuesta correcta no es "sí" a ciegas: cloud-init escribe las huellas en la consola de arranque, que solo puedes leer tú con la CLI.

```bash
aws ec2 get-console-output --instance-id "$INSTANCIA" --latest --output text | grep -A4 'BEGIN SSH HOST KEY FINGERPRINTS'
ssh ubuntu@IP_ELASTICA        # compara la huella ED25519 que te enseña con la de arriba antes de decir "yes"
```

En la máquina:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl unattended-upgrades fail2ban
sudo snap install aws-cli --classic   # para backup.sh: aws s3 cp, con el rol de la máquina

# Docker. get.docker.com es el script de conveniencia de Docker: añade su repositorio apt e instala la última
# versión, sin preguntar. Docker no lo recomienda para producción; la alternativa son los pasos a mano de
# docs.docker.com/engine/install/ubuntu (las mismas órdenes, con la versión fijada)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu && newgrp docker   # ubuntu: ver la nota de abajo
docker run --rm hello-world

# swap de 4 GB (módulo 67)
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

sudo mkdir -p /opt/gastos && sudo chown ubuntu:ubuntu /opt/gastos

# ¿Llega el rol? (desde la máquina: un salto)
aws sts get-caller-identity --query Arn --output text     # …:assumed-role/gastos-ec2/i-0…
```

En la AMI (*Amazon Machine Image*) de Ubuntu ya existe el usuario `ubuntu`, con `sudo` y tu clave: hace el papel del `despliegue` del módulo 67, y la CI se conecta con él. Donde el 67 o el *runbook* digan `despliegue`, aquí es `ubuntu`.

Y el endurecimiento (*hardening*) de SSH del módulo 67 (`PasswordAuthentication no`, `PermitRootLogin no`).

**¿Y ufw?** No hace falta. El *security group* ya es el cortafuegos, y está **fuera** de la máquina: ni Docker ni un error tuyo dentro de la máquina lo pueden saltar. ufw, en cambio, filtra la cadena `INPUT`, y los *ports* que publica Docker van por `FORWARD` (módulo 67): aquí solo añadiría reglas que no deciden nada.

### 3.5 Dominio

Caddy necesita un nombre de dominio que apunte a la IP para obtener el certificado HTTPS:

| Opción | Coste | Notas |
|---|---|---|
| Subdominio gratuito (**DuckDNS**: `tugastos.duckdns.org`) | 0 € | Basta para un proyecto personal; funciona con Caddy |
| Dominio propio (`.es`, `.dev`, `.com`) | ~10 €/año | Más profesional; DNS en **Cloudflare** (gratis) o en Route 53 (0,50 $ al mes por zona) |

Crea un registro `A` → la Elastic IP. Con Cloudflare, deja el proxy (nube naranja) **desactivado**: Caddy obtiene el certificado él solo, y la app ve la IP real de cada usuario.

Activarlo (Cloudflare delante: protección DDoS y *cache*, con el modo SSL "*Full (strict)*") no es solo pulsar el botón. Con dos *proxies*, la conexión que le llega a Caddy es la de Cloudflare: Caddy no se fía del `X-Forwarded-For` que trae, y le pasa a Django la IP **de Cloudflare**. Con `NUM_PROXIES = 1` (DRF) e `IP_NUM_PROXIES = 1` (django-axes), el *throttling* y el bloqueo de *logins* contarían a todos los usuarios que entran por el mismo nodo de Cloudflare como **uno**: cinco *logins* fallidos de cualquiera bloquearían a los demás. Hay que decirle a Caddy en quién confiar y de dónde sacar la IP:

```caddyfile
{
    servers {
        # TODOS los rangos de Cloudflare, IPv4 e IPv6, copiados de https://www.cloudflare.com/ips/ (aquí, solo
        # los dos primeros: completa la lista, y revísala de vez en cuando, porque cambia)
        trusted_proxies static 173.245.48.0/20 103.21.244.0/22
        client_ip_headers CF-Connecting-IP
    }
}
```

Y que solo Cloudflare pueda llegar a los *ports* 80 y 443 (el *security group* abierto solo a esos rangos): si no, cualquiera saltaría Cloudflare yendo a la IP directamente, con un `CF-Connecting-IP` inventado.

### 3.6 Archivos subidos: S3 con el rol

En `.env`, solo el *bucket* y la región. Las claves y el *endpoint*, **vacíos**:

```bash
S3_BUCKET=gastos-archivos-123456789012
S3_REGION=eu-west-1
S3_PUBLIC_ORIGIN=https://*.s3.eu-west-1.amazonaws.com   # la CSP del frontend: las fotos firmadas vienen de aquí
S3_ENDPOINT_URL=
S3_ACCESS_KEY=
S3_SECRET_KEY=
S3_BACKUP_BUCKET=gastos-copias-123456789012
```

`prod.py` convierte las vacías en `None` (`env("S3_ACCESS_KEY", default="") or None`). Es importante: con `""`, boto3 creería que le has dado una clave (vacía) y fallaría la firma; con `None`, la busca en su cadena de credenciales y la encuentra en el IMDS. El test `core/tests/test_ajustes_de_produccion.py` comprueba los dos casos: en AWS, `None`; fuera de AWS, con un *endpoint* compatible, sus claves.

Las copias de PostgreSQL (`backup.sh`, módulo 67) van a `S3_BACKUP_BUCKET` con `aws s3 cp`, desde la máquina y con el mismo rol.

### 3.7 Email

AWS **restringe el *port* 25** de salida en las EC2 (se puede pedir que lo quite, pero no merece la pena). No montes un servidor de correo: usa un proveedor SMTP con plan gratuito (Brevo, Resend, Mailjet…) por el *port* 587 con TLS, configurado en `MAILERS` (módulo 22). Amazon SES también vale, pero empieza en modo *sandbox*: solo envía a direcciones verificadas hasta que pides salir de él. Configura SPF y DKIM (*DomainKeys Identified Mail*) en el DNS del dominio para que tus emails no vayan a *spam*.

### 3.8 Desplegar

El *workflow* `release.yml` (módulo 83) despliega por SSH. Necesita cuatro *secrets* en el *Environment* `produccion` (*Settings → Environments → produccion → Environment secrets*; el *job* `desplegar` lo declara con `environment: produccion`, módulo 66):

| *Secret* | Valor |
|---|---|
| `SERVIDOR_HOST` | La Elastic IP (o el dominio) |
| `SERVIDOR_USUARIO` | `ubuntu` |
| `SERVIDOR_SSH_KEY` | Una clave privada **solo para la CI** (`ssh-keygen -t ed25519 -f gastos-ci`); su pública, en `~/.ssh/authorized_keys` de la máquina |
| `SERVIDOR_KNOWN_HOSTS` | `ssh-keyscan -t ed25519 IP_ELASTICA`, **después** de comprobar que la huella coincide con la de la consola (§3.4) |

El orden importa: la *tag* lanza `release.yml`, que entra por SSH y ejecuta `desplegar.sh`, y este necesita el `.env` del servidor (el `tar` del *workflow* solo copia `compose.prod.yaml`, `desplegar.sh` y `backup.sh`).

```bash
# 1. En tu máquina: la plantilla del .env, al servidor
scp .env.example ubuntu@IP_ELASTICA:/opt/gastos/.env

# 2. En el servidor: rellénalo con los valores reales y protégelo; la pública de la CI, en authorized_keys
cd /opt/gastos && nano .env && chmod 600 .env
echo "$GHCR_TOKEN" | docker login ghcr.io -u tu-usuario --password-stdin     # si las imágenes son privadas

# 3. Los cuatro secrets de la tabla, en GitHub. 4. En tu máquina: la tag construye linux/amd64, publica y despliega
git tag v1.0.0 && git push --tags

# 5. Cuando el workflow termine, en el servidor:
# tu usuario: regístrate en la app (o createsuperuser) y date acceso al backoffice, que no es el admin (módulo 83)
docker compose -f compose.prod.yaml exec web python manage.py personal tu@email.com
```

En `.env`, el dominio real: `DOMINIO=tugastos.duckdns.org` (el `Caddyfile` del proyecto lo lee como `{$DOMINIO}`). Al arrancar el proxy, Caddy obtiene el certificado; en un minuto deberías ver la app en `https://tugastos.duckdns.org`.

Comprobaciones finales:

```bash
curl -I https://tugastos.duckdns.org                       # 200, cabeceras de seguridad
curl https://tugastos.duckdns.org/health/ready/            # {"db": "ok", "cache": "ok"}
docker compose -f compose.prod.yaml ps                     # todos "healthy" / "running"
docker stats --no-stream                                   # memoria por servicio
```

Y desde el navegador: login, subir un ticket (comprueba que llega la notificación por WebSocket cuando el *worker* lo procesa, y que la foto se ve: viene de S3 con una URL firmada), descargar el informe PDF.

### 3.9 Encender y apagar

```bash
INSTANCIA=$(aws ec2 describe-instances --filters Name=tag:Name,Values=gastos \
  --query 'Reservations[].Instances[].InstanceId' --output text)

aws ec2 stop-instances --instance-ids "$INSTANCIA"     # al acabar: dejan de contar las horas
aws ec2 start-instances --instance-ids "$INSTANCIA"    # para practicar o enseñarlo: en un minuto, la web responde
```

- **Al encender**, Docker arranca solo y `restart: unless-stopped` levanta los *containers* tal como estaban. La Elastic IP y el certificado de Caddy (en su *volume*) siguen ahí: no hay que tocar nada.
- **Nunca `terminate-instances`** si quieres conservar los datos: borra el disco con la máquina (§0, pregunta 3).
- **Las tareas de *beat*** que tocaba hacer con la máquina apagada (el informe mensual, la limpieza) no se recuperan solas: si una importa, lánzala a mano al encender.
- **La copia diaria** (`cron`, módulo 67: `crontab -e` con el usuario `ubuntu`, la línea del 67 y `HEALTHCHECK_BACKUP_UUID=` en el `.env` con el *check* de Healthchecks.io) solo corre con la máquina encendida. Healthchecks.io avisará de que falta: es correcto, y sirve para recordarte que la máquina estaba apagada.

### 3.10 Vigilancia

| Para | Servicio |
|---|---|
| CPU, red y disco de la EC2 | CloudWatch (las métricas básicas, cada 5 minutos, no cuestan nada) |
| Errores | Sentry (plan *Developer*) |
| Disponibilidad | UptimeRobot / Better Stack (**ponlo en pausa** mientras la máquina esté apagada, o te avisará cada 5 minutos) |
| *Periodic tasks* y copias | Healthchecks.io |
| Gasto | El presupuesto de §3.1 |
| *Images* Docker | GitHub Container Registry |
| CI/CD | GitHub Actions (minutos gratuitos en repos públicos, cuota en privados) |
| IA para el OCR de tickets (módulo 74) | Nivel gratuito de la API de Google Gemini (con límites de *requests*; revisa sus condiciones de uso de datos) |

## 4. Sin AWS

El *deployment* no depende de AWS, y conviene saber qué hacer cuando se acaben los seis meses o si prefieres no usar una cuenta con tarjeta. En 2026 **casi no quedan plataformas que ejecuten gratis y de forma permanente un *backend* con procesos en segundo plano (*background workers*)**:

- Render: las instancias gratuitas se **duermen** tras 15 minutos sin tráfico (≈1 minuto en despertar), 512 MB, y no son para producción; su PostgreSQL gratuito caduca a los 30 días.
- Koyeb: ya no tiene computación gratuita para usuarios nuevos.
- Fly.io: sin plan gratuito para cuentas nuevas desde 2024 (solo una prueba corta).
- Railway: prueba con crédito y luego un crédito mensual muy pequeño.

Opciones realistas:

| Plan | Coste | Cómo |
|---|---|---|
| **VPS barato** | ~4-6 €/mes | Una VM x86 de 4 GB de un proveedor europeo (p. ej., Hetzner). **El mismo *deployment*** (Docker Compose + Caddy). Sin rol de máquina: S3 de Cloudflare R2 (10 GB gratis) con `S3_ENDPOINT_URL`, `S3_ACCESS_KEY` y `S3_SECRET_KEY`, y la copia con `rclone` en vez de `aws s3 cp` |
| **Gratis con recortes** | 0 € | *Frontend* en Cloudflare Pages; *backend* en un servicio que se duerme; sin Celery ni RabbitMQ (*tasks* con `django.tasks` + `ImmediateBackend`, módulo 26) ni WebSockets. Sirve como escaparate, no como el proyecto completo |
| **Tu propio equipo** | 0 € | Un ordenador viejo en casa con **Cloudflare Tunnel** (sin abrir *ports* del router). Mismo Compose |

El curso está diseñado para que el cambio sea copiar los mismos archivos a otra máquina y cambiar unas variables: esa es la ventaja de empaquetarlo todo en *containers*.

---

## ❌ Errores típicos

- Poner claves de un usuario de IAM en `.env` en vez de usar el rol de la máquina.
- Dejar IMDSv1 activo (`HttpTokens=optional`): una SSRF basta para robar el rol.
- *Hop limit* 1 con la app en Docker: `NoCredentialsError`, y desde la máquina todo parece bien.
- Dejar `S3_ACCESS_KEY=""` en vez de vacía **y convertida a `None`**: boto3 usa la clave vacía y falla la firma.
- No reservar una Elastic IP (la pública cambia al apagar y encender, y el DNS deja de apuntar).
- Dejarse la máquina encendida "un rato" y descubrirlo a fin de mes. El presupuesto con previsión lo evita.
- `terminate` en vez de `stop`: el disco se va con la máquina.
- Una Elastic IP sin asociar olvidada: cuesta lo mismo que asociada.
- Abrir en el *security group* los *ports* de PostgreSQL, RabbitMQ o Redis "para conectarme desde casa". Para eso está el túnel SSH (`ssh -L 5432:localhost:5432 …`).
- Intentar enviar email por el *port* 25.
- Proxy de Cloudflare activado antes de que Caddy obtenga el certificado (o modo SSL "*Flexible*", que provoca bucles de redirección).

---

## 🏋️ Ejercicio

> 📌 **Sobre qué proyecto.** Como en el 64: estos ejercicios son de **Gastos**. Léelos ahora y hazlos en el módulo 83.

1. Crea la cuenta con el plan gratuito, MFA en el *root*, tu usuario de IAM Identity Center y el presupuesto de 30 $ sin créditos.
2. Crea los dos *buckets* y el rol `gastos-ec2` con sus permisos mínimos.
3. Lanza la `c7i-flex.large` con IMDSv2, *hop limit* 2, el rol y la Elastic IP. Comprueba la huella antes del primer SSH.
4. Instala Docker, endurece SSH, añade *swap* y comprueba que la máquina **y un container** llegan al rol.
5. Consigue un dominio (DuckDNS o propio) y apúntalo a la Elastic IP.
6. Despliega el proyecto con `release.yml` y comprueba todo el flujo: login, ticket con OCR (y su foto desde S3), notificación en tiempo real, informe PDF y una copia en el *bucket* de copias.
7. Apágala, comprueba que la web deja de responder, enciéndela y comprueba que vuelve sola con los mismos datos.
<details>
<summary>Solución</summary>

Este ejercicio se hace en **tu** cuenta de AWS, con **tu** dominio y **tus** servicios. Lo que sigue es la lista de comprobación, con lo que se ha podido verificar fuera de AWS marcado como tal.

**1. Cuenta.** §3.1. Comprueba el presupuesto con `aws budgets describe-budget --account-id "$CUENTA" --budget-name gastos --query 'Budget.CostTypes.IncludeCredit'`: debe decir `false`. Y que te llega el email de confirmación de la suscripción.

**2. *Buckets* y rol.** §3.2. Comprueba que el *bucket* es privado: `curl -sI https://gastos-archivos-$CUENTA.s3.eu-west-1.amazonaws.com/` da `403`.

**3. Máquina.** §3.3 y la huella de §3.4. Comprueba las opciones del IMDS:

```bash
aws ec2 describe-instances --instance-ids "$INSTANCIA" \
  --query 'Reservations[0].Instances[0].[InstanceType,MetadataOptions.HttpTokens,MetadataOptions.HttpPutResponseHopLimit,IamInstanceProfile.Arn]' \
  --output text
# c7i-flex.large  required  2  arn:aws:iam::…:instance-profile/gastos-ec2
```

🔎 Comprobado contra moto: las órdenes de §3.2 y §3.3 crean los *buckets*, el rol, el perfil, el *security group*, la máquina con esas opciones y la Elastic IP, y `stop`/`start` cambian su estado.

**4. Servidor y rol.** §3.4. Desde la máquina, `aws sts get-caller-identity` da el rol. Y desde un *container* (dos saltos), con la misma *image* de la app:

```bash
docker run --rm python:3.13-slim sh -c "pip -q install boto3 && python -c \
  'import boto3; print(boto3.client(\"sts\", region_name=\"eu-west-1\").get_caller_identity()[\"Arn\"])'"
```

Si esto falla y desde la máquina funciona, es el *hop limit* (§0, pregunta 1). Prueba también que IMDSv1 está cerrado: `curl -s -o /dev/null -w "%{http_code}\n" http://169.254.169.254/latest/meta-data/` desde la máquina da `401`.

**5. Dominio.** En DuckDNS, *add domain* `tugastos` → `current ip` = la Elastic IP. Comprueba desde tu ordenador que `dig +short tugastos.duckdns.org` devuelve esa IP **antes** de arrancar Caddy: si no, Let's Encrypt fallará y lo reintentará con esperas cada vez más largas.

**6. *Deployment* y flujo completo.** Los cuatro *secrets* de §3.8, `.env` a partir de `.env.example` (`chmod 600`, claves de S3 vacías) y `git tag v1.0.0 && git push --tags`. Después, `manage.py personal tu@email.com` y `curl -s https://tugastos.duckdns.org/health/ready/`. La copia: `./infra/backup.sh` a mano y `aws s3 ls s3://gastos-copias-$CUENTA/postgres/` desde la máquina… que **falla**, y es correcto: el rol puede escribir copias, no listarlas. Compruébalo desde tu ordenador, con tu usuario.

🔎 El mismo `compose.prod.yaml` con las mismas *images* está comprobado en local (módulo 64): login, *dashboard*, ticket con OCR e IA que llega "Listo" por WebSocket y *backoffice*. También el *deployment* con *rollback* (módulo 66), las copias y su restauración (módulo 67), y los ajustes de producción con S3 sin claves (`test_ajustes_de_produccion.py`). En la EC2 solo cambian el dominio, el certificado (Let's Encrypt en vez del local de Caddy) y los servicios externos (S3 con el rol, el SMTP de verdad, la clave de Gemini).

**7. Apagar y encender.** §3.9. Con la máquina apagada, `curl -m 5 https://tugastos.duckdns.org` da *timeout* (no hay nadie al otro lado). Al encenderla, en un minuto o dos la web vuelve, con tus tickets, sin tocar nada. Si no vuelve, `docker compose -f compose.prod.yaml ps` en la máquina: un *service* sin `restart` no se levanta solo.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cómo accede tu aplicación a S3 desde la EC2 sin guardar claves? ¿Qué ventajas tiene frente a una clave de acceso?
2. ¿Qué es IMDSv2 y qué ataque evita? ¿Por qué necesitas un *hop limit* de 2 con Docker?
3. ¿Cómo controlas el gasto en una cuenta de AWS para no llevarte sorpresas?
4. ¿Qué diferencia hay entre parar (*stop*) y terminar (*terminate*) una EC2? ¿Qué pasa con la IP pública?
5. ¿Qué hiciste para que el OCR no afecte al *performance* de la web en una máquina pequeña?
6. ¿Cómo moverías este *deployment* a otro proveedor? ¿Qué es lo único que depende de AWS?
