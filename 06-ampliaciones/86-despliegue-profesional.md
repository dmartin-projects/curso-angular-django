# 86 · Ampliación: despliegue profesional (Vercel, staging y producción, Terraform y secretos)

> **Se lee después del 88c**: el despliegue parte del Gastos con la arquitectura hexagonal de los módulos 87 y 88, y sus archivos de Django van con esas rutas (`core/infrastructure/…`, `notificaciones/infrastructure/…`). Detrás vienen el 86b y el 86c, y luego el 89.
>
> **Objetivo:** desplegar *Gastos* como se hace en un equipo de verdad, sin pagar nada más que el dominio que ya tienes (lo de AWS sale de los créditos del plan gratuito, módulo 68 §1). El *frontend* en **Vercel** con tu dominio (`gastos.tudominio.com`) y **una preview por cada *pull request***; la API en una EC2 de AWS (`api.gastos.tudominio.com`) con **dos entornos**, ***staging* y producción**, detrás de un único Caddy, y los datos en **Aurora PostgreSQL** (sin contraseñas: IAM) y S3; el flujo **PR → preview, *merge* → staging, etiqueta → producción con aprobación**; la infraestructura como código con **Terraform** (la máquina, sus permisos, S3 y el acceso de GitHub en AWS; proyecto y variables en Vercel; DNS en Hostinger); los **secretos fuera de los `.env` en claro**, cifrados con **SOPS (*Secrets OPerationS*) + age** y servidos a la máquina desde **SSM Parameter Store**; y el despliegue **sin SSH ni claves guardadas**: GitHub entra en AWS con OIDC (*OpenID Connect*) y la EC2 se despliega con SSM Run Command. La máquina existe solo mientras la usas: `encendida = false` y `apply` la destruyen sin perder nada. Más el correo con tu dominio y todo lo que cambia al poner dos *proxies* delante de Django: *cookies*, IP real, WebSocket, CSP y *cache*.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 88c y no toca el proyecto base: el resultado está en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en los *commits* `86` (el cuerpo del módulo, «86: despliegue profesional…»), `86 ejercicios` y los dos «Módulo 86 (AWS)» que lo llevan a AWS («…sin contraseñas ni claves, con el rol de la EC2…» y «…la infraestructura como código en AWS…») de ese repo (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Dos ampliaciones van aparte**, cada una con su documento y detrás de este: **86b** (la lectura de tickets en una Lambda detrás de SQS (*Simple Queue Service*)) y **86c** (el monitor de costes). Cada una añade lo suyo a los archivos de este módulo (Terraform, *workflows*, `.env`).
>
> **Módulos que se aplican:** 25 y 76 (Channels y el ticket del WebSocket), 29 (seguridad, CSRF, *headers*), 35 (JWT y *cookie* de *refresh*), 36 (*throttling*), 60 (CSP), 61 (*service worker*), 64 a 68 (Docker, Caddy, CI/CD, *deployment checklist*, AWS con el plan gratuito), 83 (producción), 84 (OpenTelemetry), 85 (Kafka) y 87-88 (la arquitectura hexagonal: dónde va cada archivo de Django e import-linter).
>
> **Documentación oficial:** [Vercel: `vercel.json` (`routes`, `env`, `transforms`)](https://vercel.com/docs/project-configuration/vercel-json#routes) · [Vercel: *rewrites* a orígenes externos](https://vercel.com/docs/routing/rewrites) · [Vercel: *request headers*](https://vercel.com/docs/headers/request-headers) · [Vercel: URLs generadas](https://vercel.com/docs/deployments/generated-urls) · [Vercel: dominios propios](https://vercel.com/docs/domains/working-with-domains/add-a-domain) · [Vercel CLI: `deploy`](https://vercel.com/docs/cli/deploy) y [`alias`](https://vercel.com/docs/cli/alias) · [Vercel: *Protection Bypass for Automation*](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/protection-bypass-automation) · [Hostinger: DNS Zone Editor](https://www.hostinger.com/support/?p=6735) · [Terraform: backend `s3` y `use_lockfile`](https://developer.hashicorp.com/terraform/language/backend/s3) · [Terraform: datos sensibles, *ephemeral* y *write-only*](https://developer.hashicorp.com/terraform/language/manage-sensitive-data) · [Terraform: tests con *mocks*](https://developer.hashicorp.com/terraform/language/tests/mocking) · providers [aws](https://registry.terraform.io/providers/hashicorp/aws/latest/docs), [vercel](https://registry.terraform.io/providers/vercel/vercel/latest/docs) y [hostinger](https://github.com/hostinger/terraform-provider-hostinger) · [GitHub: OIDC en AWS](https://docs.github.com/en/actions/security-for-github-actions/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services) · [SSM Run Command](https://docs.aws.amazon.com/systems-manager/latest/userguide/run-command.html) · [SSM Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html) · [Aurora: autenticación con IAM](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/UsingWithRDS.IAMDBAuth.html) · [Aurora Serverless v2: escalar a cero](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2-auto-pause.html) · [SOPS](https://getsops.io/docs/) · [age](https://github.com/FiloSottile/age) · [Caddy: `reverse_proxy` y sus *headers*](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#headers) · [Channels: seguridad y `OriginValidator`](https://channels.readthedocs.io/en/latest/topics/security.html) · [Django: `SECURE_PROXY_SSL_HEADER`](https://docs.djangoproject.com/en/6.1/ref/settings/#secure-proxy-ssl-header) · [DRF: cómo identifica a los clientes el *throttling*](https://www.django-rest-framework.org/api-guide/throttling/#how-clients-are-identified) · [GitHub: *environments*](https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment) · [Resend: SMTP](https://resend.com/docs/send-with-smtp) y [DNS en Hostinger](https://resend.com/docs/knowledge-base/hostinger)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El resto del módulo es mucho código de configuración; aquí verás **qué problema resuelve cada archivo**.

### El problema, con un ejemplo que ya conoces

Hasta ahora, *Gastos* vive entero en **una** máquina (la EC2 del módulo 68): Caddy sirve Angular y reenvía `/api` a Django, y PostgreSQL está en un *container* al lado. Todo en `https://gastos.tudominio.com`. Funciona, pero:

- **No hay dónde probar.** Cada etiqueta va directa a producción. Si una *migration* rompe algo, lo descubren tus usuarios. Y para enseñar un cambio a medias a alguien, no tienes URL.
- **La infraestructura está en tu cabeza.** La máquina, su rol, los *buckets* y el DNS se crearon a mano, orden a orden (módulo 68). Si mañana tuvieras que rehacerlo, ¿recordarías el *hop limit* del IMDS?
- **Los datos viven en la máquina.** PostgreSQL está en un *volume* de su disco: apagarla para no gastar es fácil, pero destruirla y crear otra (otra Ubuntu, otro tipo de máquina) obliga a restaurar copias.
- **Los secretos viven en un `.env` editado a mano en el servidor.** Nadie sabe qué cambió, cuándo ni por qué, y la copia buena está… ¿en tu gestor de contraseñas?
- **El CI entra por SSH con una clave guardada en GitHub**, y el *port* 22 está abierto a todo Internet porque las IPs de los *runners* cambian.

La respuesta de una empresa tiene seis piezas, y son las de este módulo:

1. **El *frontend* en una CDN con previews** (Vercel): cada *pull request* tiene su URL, y la web se sirve desde cerca del usuario.
2. **Dos entornos, *staging* y producción**, con el **mismo** código de despliegue: lo que llega a producción ya ha pasado por *staging*, con las **mismas *images***.
3. ***Infrastructure as Code*** (Terraform): la máquina, sus permisos, los *buckets*, el proyecto de Vercel y el DNS, en archivos que se revisan en un PR.
4. **Secretos cifrados en el repositorio** (SOPS + age): versionados, revisables (se ve *qué* cambió, no el valor) y descifrables solo por quien debe. La máquina no los descifra: los lee de **SSM Parameter Store** con su rol.
5. **Los datos fuera de la máquina**: PostgreSQL en **Aurora** (gestionada, con copias continuas y sin contraseña: cada conexión lleva un *token* de IAM) y los archivos en S3. La máquina pasa a ser **desechable**: se destruye al terminar de practicar y se crea otra, que se levanta sola con la última versión.
6. **Ninguna credencial de larga duración**: GitHub entra en AWS con **OIDC** (credenciales de una hora) y despliega con **SSM Run Command**, sin SSH y sin el *port* 22.

Y una consecuencia que es la parte más delicada: **ahora hay dos *proxies* delante de Django** (Vercel y Caddy), y la página y la API ya no son el mismo servidor. *Cookies*, IP del cliente, WebSocket, CSP y *cache* se tienen que pensar otra vez.

### La idea en una imagen: quién sirve qué

![Quién sirve qué: Vercel sirve la página y reenvía /api; la EC2 tiene Caddy y dos entornos; el WebSocket va directo](img/86-topologia.svg)

- **Vercel sirve la SPA** (archivos estáticos con *hash*, desde su CDN) y, para el navegador, **también la API**: un ***rewrite*** reenvía `/api/*` a la API del entorno que toque. El navegador solo habla con `gastos.tudominio.com`: **mismo origen**, sin CORS, y la *cookie* de *refresh* sigue siendo de la web.
- **Los WebSockets no pasan por Vercel** (sus *rewrites* son HTTP de ida y vuelta, de 120 s como mucho). El socket va **directo** a `wss://api.gastos.tudominio.com`. Por eso el *backend* dice en el ticket (módulo 76) a qué URL conectarse, y Channels tiene que aceptar el *Origin* de la web, que ya no coincide con el host de la API.
- **En la EC2, un solo Caddy** (la "puerta", el único con los *ports* 80/443) y **dos proyectos de Docker Compose** con el mismo `compose.prod.yaml`: `gastos` (producción) y `gastos-staging`, cada uno con su Redis, su RabbitMQ, su Kafka y su red. **Las bases de datos, fuera**: las dos en el mismo clúster de Aurora, cada entorno con la suya y sus usuarios.
- **El DNS es tuyo** (Hostinger): dos `CNAME` hacia Vercel y dos `A` hacia la Elastic IP de la EC2. Los registros de tu web actual (raíz y `www`) **no se tocan**.

Es como una **tienda con escaparate en un centro comercial**: el escaparate (Vercel) está en la mejor calle y lo monta el centro; el almacén (la EC2) está en un polígono. El cliente solo ve el escaparate; los pedidos (`/api`) los pasa el dependiente por un tubo al almacén (el *rewrite*), y para avisos en *real-time* hay una línea directa (el WebSocket).

### La idea en una imagen: de un *pull request* a producción

![Tres disparadores: PR → preview contra staging; merge a main → imágenes sha y staging; etiqueta → aprobación y las mismas imágenes en producción](img/86-flujo.svg)

- **Pull request** → `preview.yml` construye el *frontend* y lo publica como *preview* de Vercel, **contra la API de *staging***. El *backend* del PR no se despliega (sería un tercer entorno por PR: caro y raro con una sola máquina).
- ***Merge* a `main`** → cuando el CI pasa, `staging.yml` construye las *images* con la etiqueta del *commit* (`sha-1a2b3c4`), despliega *staging* en la EC2 (por SSM, sin SSH) y luego el *frontend* en `staging.gastos.tudominio.com`.
- **Etiqueta `v1.4.0`** → `produccion.yml` **espera tu aprobación** (*GitHub Environment* con *required reviewers*), **no construye nada**: pone la etiqueta `1.4.0` a las *images* `sha-1a2b3c4` que ya pasaron por *staging* (***build once, deploy many***) y despliega.

### La idea en una imagen: configuración y secretos

![Configuración en claro y secretos cifrados en git; tú los subes a SSM; la EC2 los lee con su rol y genera el .env; Terraform pone en Vercel el mismo secreto que usa Caddy](img/86-secretos.svg)

- **Configuración** (`infra/entornos/staging.env`): hosts, nombres, versiones. En claro: se revisa en el PR como cualquier código.
- **Secretos** (`infra/secretos/staging.env`): contraseñas y claves, **cifrados con SOPS**. Las claves (*keys*) se ven; los valores, no. Los descifras tú, en tu ordenador, y `infra/aws/subir-secretos.sh` los sube a **SSM Parameter Store** (`/gastos/staging/…`, cifrados con KMS (*Key Management Service*)). Ni GitHub ni la máquina tienen la clave de age.
- **El `.env` de la EC2 se genera en cada despliegue**: la máquina junta la configuración (que llega en el paquete del despliegue) y los secretos, que lee de SSM con **su** rol. Nadie lo edita a mano: un cambio a mano se perdería en el siguiente despliegue, que es justo lo que queremos.
- **Lo que no es un secreto porque no existe**: ni contraseña de PostgreSQL (Aurora con IAM), ni claves de S3 (el rol de la máquina), ni clave de AWS en GitHub (OIDC), ni clave SSH (SSM).

| | Antes (módulo 83) | Ahora (módulo 86) |
|---|---|---|
| Angular | Dentro de la *image* de Caddy, en la EC2 | Vercel (CDN), una preview por PR |
| Entornos | Producción | *Staging* + producción, mismo `compose.prod.yaml` |
| Llegar a producción | Etiqueta → *build* → despliegue | *Merge* → *staging*; etiqueta → **aprobación** → **las mismas *images*** |
| PostgreSQL | Un *container* en la máquina, con contraseña; copias con `pg_dump` | Aurora (las dos BDs en un clúster), con IAM; copias continuas de 7 días |
| Máquina, permisos y DNS | A mano con la CLI y en las consolas | Terraform (aws, vercel, hostinger); la máquina, desechable |
| Secretos | `.env` editado en el servidor | SOPS + age en git → SSM; `.env` generado en la máquina |
| Cómo despliega el CI | SSH con una clave guardada en GitHub | OIDC → SSM Run Command, sin el *port* 22 |
| IP del cliente para Django | La pone Caddy (la de quien conecta) | La da Vercel; Caddy deja **una** sola IP |

### Pruébalo: la IP que ve Django con dos *proxies*

El fallo más fácil de cometer, en 25 líneas: la misma función que usa el *throttling* de DRF (`get_ident`), con el `NUM_PROXIES = 1` del módulo 83 y lo que llega a Django en cada caso.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/86-ip-real/`, fuera de Gastos. Crea ahí `ip_real.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" --with djangorestframework python ip_real.py
```

```python
# ip_real.py — ¿qué IP ve Django detrás de Vercel + Caddy? La misma función que usa el throttling de DRF
import django
from django.conf import settings

settings.configure(REST_FRAMEWORK={"NUM_PROXIES": 1}, ALLOWED_HOSTS=["*"])  # NUM_PROXIES: el del módulo 83
django.setup()
from rest_framework.test import APIRequestFactory  # noqa: E402
from rest_framework.throttling import BaseThrottle  # noqa: E402

VERCEL, CADDY = "76.76.21.9", "172.19.0.2"  # el borde de Vercel que reenvía y Caddy (red interna de Docker)


def ip_para_drf(xff: str) -> str:
    request = APIRequestFactory().get("/", HTTP_X_FORWARDED_FOR=xff, REMOTE_ADDR=CADDY)
    return BaseThrottle().get_ident(request)


casos = {  # Caddy, por defecto, ignora el X-Forwarded-For que recibe y pone la IP de quien le conecta
    "módulo 83: navegador → Caddy": "81.40.1.1",
    "navegador → Vercel → Caddy": VERCEL,
    "otro navegador, mismo borde de Vercel": VERCEL,
    "Caddy pone el X-Real-IP (§5)": "95.20.7.7",
}
for caso, xff in casos.items():
    print(f"{caso:40} X-Forwarded-For: {xff:24} → cuenta para {ip_para_drf(xff)}")
```

```text
módulo 83: navegador → Caddy             X-Forwarded-For: 81.40.1.1                → cuenta para 81.40.1.1
navegador → Vercel → Caddy               X-Forwarded-For: 76.76.21.9               → cuenta para 76.76.21.9
otro navegador, mismo borde de Vercel    X-Forwarded-For: 76.76.21.9               → cuenta para 76.76.21.9
Caddy pone el X-Real-IP (§5)             X-Forwarded-For: 95.20.7.7                → cuenta para 95.20.7.7
```

Lo que tienes que ver:

- **Con un *proxy* más, la "IP del cliente" pasa a ser la de Vercel.** Dos usuarios distintos cuentan como uno: el *throttling* del login (5 por minuto, módulo 36) bloquearía a todos los que entren por el mismo borde de Vercel.
- **Subir `NUM_PROXIES` a 2 no cambia nada.** Cámbialo y vuelve a ejecutarlo: a Django solo le llega una IP, la de Vercel, y sigue contando `76.76.21.9`. Para que le llegaran dos, Caddy tendría que fiarse de la cabecera que recibe (`trusted_proxies`) y, como las IPs de Vercel cambian, fiarse de cualquiera. Entonces quien llama **directo** a Caddy elige su IP: añade el caso `"6.6.6.6, 81.40.1.1"` (una cabecera inventada que Caddy deja pasar) y, con `NUM_PROXIES = 2`, Django cuenta `6.6.6.6`.
- **La que funciona: que Caddy deje una sola IP**, la que Vercel le pasa en `X-Real-IP`, y **solo** cuando la *request* trae el secreto que únicamente Vercel conoce (§5). En el ensayo de §12, con el `Caddyfile` sin esa línea, un segundo navegador recibe **429** sin haber hecho nada.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `routes` de `vercel.json` con `env` | El mismo *build* habla con la API de producción o la de *staging* según el entorno de Vercel | Las previews tocarían producción (o producción, *staging*) |
| Secreto `X-Origen-Vercel` (Vercel lo pone, Caddy lo exige) | Saber que la *request* viene de Vercel, para fiarse de su `X-Real-IP` | Cualquiera llama a la API directamente y elige su IP para el *throttling* |
| `header_up X-Forwarded-For {X-Real-IP}` en Caddy | Una sola IP, la del navegador | Todos los usuarios comparten contador de *throttling* (y los *logs* dicen la IP de Vercel) |
| `x-vercel-enable-rewrite-caching: 0` | Que la CDN no guarde respuestas de la API | Un `Cache-Control` público en una respuesta y otro usuario podría verla |
| Ruta `status: 404` tras `handle: filesystem` | Un *chunk* que ya no existe da 404, no `index.html` | El *preset* de Angular de Vercel devuelve HTML como si fuera JS, con *cache* `immutable` |
| `WS_URL` en el ticket | El *frontend* sabe dónde abrir el socket sin configurarse por entorno | El socket intenta abrirse contra Vercel y falla |
| `ValidadorOrigen` (Channels) | Aceptar `gastos.tudominio.com` y las previews de **tu** proyecto | `AllowedHostsOriginValidator` rechaza todo (el *Origin* ya no es la API); con `*.vercel.app`, cualquiera |
| `compose.edge.yaml` (un Caddy para los dos) | Solo un proceso puede tener los *ports* 80/443 | El segundo entorno no arranca: *port already allocated* |
| `name:` del proyecto por entorno | BD, *volumes* y red separados | *Staging* escribiría en la base de datos de producción |
| Etiqueta `sha-…` y promoción | Producción ejecuta exactamente lo que probó *staging* | Reconstruir en la etiqueta puede dar otra *image* (dependencias, base) |
| *Environment* `produccion` con aprobación | Nadie (ni un *workflow* mal hecho) despliega sin que lo apruebes | Una etiqueta por error va a producción |
| SOPS + age → SSM, por entorno | Secretos versionados y revisables; la máquina los lee con su rol, por entorno | `.env` a mano, sin historial; o la clave de age en GitHub, a un `run:` de distancia de cualquier *workflow* |
| Aurora con IAM (`rds-db:connect`) | Ninguna contraseña de PostgreSQL que guardar, rotar o filtrar | Una `DATABASE_URL` con contraseña en un `.env`, un *log* o un *backup* |
| OIDC + rol `gastos-despliegue` | El CI entra en AWS con credenciales de una hora, solo desde **tus** *environments* | Una `AWS_ACCESS_KEY_ID` en GitHub que vale hasta que alguien la revoque |
| SSM Run Command (sin SSH) | Desplegar sin el *port* 22 y sin claves SSH | El 22 abierto a Internet y una clave privada en los secretos de GitHub |
| Terraform (aws, vercel, hostinger) | Rehacer o revisar la infraestructura leyendo código | "¿Qué *hop limit* puse?" y una máquina imposible de reproducir |
| `encendida` + `arranque.sh` + `actual.tar` | La máquina se destruye al terminar y la nueva se levanta sola con la última versión | Pagar horas de máquina sin usarla, o rehacer cada despliegue a mano al encenderla |
| `prevent_destroy` en la Elastic IP y en los *buckets* | Un `apply` no borra la IP (y con ella el DNS) ni los archivos de los hogares | Un `destroy` por error y los tickets de todos, perdidos |

### Dónde encaja en Gastos

- **Antes**: el Gastos del módulo 88c (el del 85, con Kafka y el servicio de estadísticas, en arquitectura hexagonal: módulos 87 y 88), desplegado como en el módulo 83. Código de referencia en `code_base/4.proyecto-final-ampliado/` (los *commits* del módulo, en la cabecera).
- **En el *backend***, poco y muy concreto: qué páginas son de Gastos (`core/infrastructure/security/origenes.py`) y sus dos usos, el WebSocket (`notificaciones/infrastructure/websocket/origenes.py`) y el *refresh* y el *logout* (`usuarios/infrastructure/api/permissions/desde_la_web.py`); el ticket con `url` (`notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py`); Aurora con IAM (`core/infrastructure/database/aurora_iam/`); comentarios de *proxies* en `config/settings/prod.py`, y los tests (`notificaciones/tests/infrastructure/websocket/test_origenes.py`, `core/tests/test_proxies.py`).
- **En el *frontend***: `frontend/vercel.json` y la URL del socket en `core/tiempo-real/tiempo-real.ts`.
- **En la infraestructura**, casi todo: `compose.edge.yaml`, `infra/Caddyfile`, `infra/desplegar.sh`, `infra/entornos/`, `infra/secretos/`, `infra/terraform/`, `.github/workflows/{preview,staging,produccion}.yml` e `infra/local/vercel-local.mjs` para servir en local la salida de `vercel build`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "Tu SPA está en Vercel y tu API en otro servidor. ¿Cómo evitas CORS y mantienes la <i>cookie</i> de <i>refresh</i> en <code>HttpOnly</code> con <code>SameSite=Strict</code>?"</summary>

Con un *rewrite* en la CDN: el navegador pide `https://gastos.tudominio.com/api/...` y Vercel lo reenvía a la API. Para el navegador es **el mismo origen**: no hay CORS, y la *cookie* que pone Django (sin `Domain`) se guarda para el host de la web y viaja en las siguientes *requests* a `/api/v1/auth/`. La alternativa (llamar a `api.gastos.tudominio.com` directamente) necesita CORS con credenciales y, en las previews de `*.vercel.app`, la *cookie* sería *cross-site* y `SameSite=Strict` no la enviaría.
</details>

<details>
<summary>2. ¿Por qué el WebSocket no pasa por el mismo <i>rewrite</i>?</summary>

Porque los *rewrites* a orígenes externos de Vercel son un *proxy* HTTP de *request/response* con un límite de 120 s por *request*, y Vercel no documenta que reenvíen el *upgrade* a WebSocket; aunque lo hicieran, una conexión que dura horas no cabe en ese límite. El navegador abre el socket directo contra la API; por eso el *backend* tiene que aceptar el *Origin* de la web (otro host) y el *frontend* tiene que saber la URL de la API (se la da el ticket).
</details>

<details>
<summary>3. Producción y <i>staging</i> están en la misma máquina. ¿Qué impide que <i>staging</i> escriba en la base de datos de producción?</summary>

Que cada entorno entra en Aurora con **su** usuario (`gastos` o `gastos_staging`), dueño de **su** base de datos, y que a cada base de datos solo puede conectarse su dueño (`REVOKE CONNECT … FROM PUBLIC`, en `preparar-aurora.sh`). La `DATABASE_URL` de *staging* nombra `gastos_staging`: aunque alguien la cambiara a `gastos`, PostgreSQL rechazaría la conexión. Además, son dos proyectos de Compose distintos (`gastos` y `gastos-staging`), cada uno con su red privada, y `JWT_PRIVATE_KEY` y el secreto de Vercel son distintos: un token de *staging* da 401 en producción (comprobado en §12). Lo que **no** separa nada es el rol de la máquina: puede pedir *tokens* para los usuarios de los dos entornos (§13, el aviso ⚠️ del paso 7).
</details>

<details>
<summary>4. ¿Qué gana producción con desplegar la <i>image</i> <code>sha-1a2b3c4</code> en vez de construir una nueva al crear la etiqueta?</summary>

Que es **byte a byte** lo que probaste en *staging*. Construir otra vez puede dar otra *image* (una dependencia sin fijar, la *image* base actualizada, otra plataforma) y entonces lo que llega a producción no se ha probado nunca. Además es más rápido y, si el *commit* no pasó por *staging*, la *image* no existe y el despliegue se para solo.
</details>

> **Ahora sí, el detalle.** Qué cambia y las decisiones, con sus alternativas (§1 y §2), el dominio y el DNS de Hostinger (§3), `vercel.json` (§4), Django detrás de dos *proxies* y el Caddy común (§5), el WebSocket (§6), los dos entornos en la EC2 y Aurora (§7), los secretos y SSM (§8), Terraform (§9), CI/CD (§10), el correo con tu dominio (§11), el ensayo completo en local (§12), los pasos con tus cuentas (§13), la alternativa sin dominio con Duck DNS (§14) y qué cambiaría en una empresa (§15).

---

## 1. Qué cambia respecto al módulo 83

| Archivo | Qué hace en el módulo 86 |
|---|---|
| `frontend/vercel.json` | **Nuevo.** Cómo construye Vercel el *frontend*, el *rewrite* de `/api` y `/estadisticas`, *headers* de seguridad, CSP y *cache* |
| `compose.prod.yaml` | **Un entorno**, no "producción": el nombre del proyecto sale del `.env`. Sin `proxy` ni `db` (Aurora). `web` y `estadisticas-api` se unen a la red `gastos-edge` |
| `compose.edge.yaml` | **Nuevo.** Caddy (la *image* oficial), el único con los *ports* 80/443, para los dos entornos |
| `infra/Caddyfile` | Solo API: dos *hostnames*, `/api` solo desde Vercel, una sola IP en `X-Forwarded-For`. Sin la SPA |
| `infra/proxy.Dockerfile` | **Borrado**: Angular ya no va dentro de Caddy |
| `infra/csp.mjs` | Los *hashes* de `autoCsp` ya no van a un `csp.caddy`: los pone en la CSP de la salida de `vercel build` (§4) |
| `infra/desplegar.sh` | Por entorno: registra el entorno en Caddy, comprueba la salud por HTTPS a través de Caddy, vuelve atrás |
| `infra/aws/` | **Nuevo.** Crear el estado de Terraform y Aurora, preparar sus bases de datos y usuarios, subir los secretos a SSM, desplegar por SSM (desde el CI y en la máquina) y retirar lo que el módulo 68 creó a mano (`retirar-68.sh`) |
| `backend/core/infrastructure/database/aurora_iam/` | **Nuevo.** El *backend* de base de datos que pide un *token* de IAM por conexión (con y sin *pool*) |
| `infra/entornos/*.env` | **Nuevos.** La configuración (no secreta) de cada entorno |
| `infra/secretos/plantilla.env` y `.sops.yaml` | **Nuevos.** Qué secretos hay y quién puede descifrarlos |
| `.env.example` | **Borrado**: lo sustituyen los dos anteriores |
| `infra/terraform/` | **Nuevo.** La EC2, su rol, S3, el acceso de GitHub y Aurora (aws), proyecto, dominios y variables (vercel), DNS y correo (hostinger), con tests |
| `.github/workflows/` | `release.yml` se divide en `preview.yml`, `staging.yml` y `produccion.yml` (con OIDC, sin SSH); `ci.yml` gana el *job* `infra` |
| `infra/vercel-desplegar.sh`, `infra/duckdns.sh` | **Nuevos.** El despliegue del *frontend* con la CLI; la alternativa sin dominio |
| `infra/local/vercel-local.mjs` | **Nuevo.** Un "Vercel" local: sirve la salida de `vercel build` con sus rutas, la pieza reutilizable del ensayo (§12) |
| *Backend* | Los orígenes de Gastos (en `core`, para el WebSocket y para `DesdeLaWeb`) y el ticket con `url`; en `prod.py`, los comentarios de *proxies* y Aurora con IAM; los tests de los dos |
| *Frontend* | `urlWebSocket()` en `tiempo-real.ts`, con su *spec* |
| `infra/backup.sh` | **Borrado**: Aurora hace copias continuas (§7) |
| `docs/runbook.md` | Adaptado a un directorio por entorno, a Aurora y a SSM |

---

## 2. Las decisiones (y sus alternativas)

En una entrevista, *por qué* elegiste algo vale más que *qué* elegiste. Estas son las diez decisiones del módulo.

### 2.1 Un subdominio de tu dominio, no una ruta

Con un dominio propio en Hostinger, *Gastos* vive en **subdominios** que no existían:

| Nombre | Apunta a | Para qué |
|---|---|---|
| `gastos.tudominio.com` | Vercel (`CNAME`) | La web, producción |
| `staging.gastos.tudominio.com` | Vercel (`CNAME`) | La web, *staging* |
| `api.gastos.tudominio.com` | La Elastic IP de la EC2 (`A`) | La API de producción (y su WebSocket) |
| `api.staging.gastos.tudominio.com` | La Elastic IP de la EC2 (`A`) | La API de *staging* |
| `gastos-<9 letras>-<equipo>.vercel.app` | — (lo crea Vercel) | Una preview por PR |

**Añadir subdominios no afecta a la web que ya tenga el dominio** (la raíz `tudominio.com` y `www`): son registros con **otros nombres**. Mientras no toques los que ya existen, la web de siempre, el correo (`MX`) y las verificaciones (`TXT`) siguen igual.

¿Y `www.tudominio.com/gastos`? **No**, por dos razones:

- **Quién sirve `www` no es tuyo.** Si `www` es, por ejemplo, una tienda Shopify, la sirve Shopify: no hay forma de decirle "lo que empiece por `/gastos`, pídeselo a Vercel". Un subdominio, en cambio, lo decides tú en el DNS.
- **Una SPA en una subruta complica todo**: `<base href="/gastos/">` y el *router* de Angular, el *service worker* con su *scope*, la *cookie* con `Path=/gastos/api/v1/auth/`, una CSP que comparte origen con la tienda (sus *scripts* y los tuyos)… y cualquier fallo de la tienda puede romper tu app.

### 2.2 ¿*Rewrite* por Vercel o llamar a la API directamente?

Con dominio propio, `gastos.tudominio.com` y `api.gastos.tudominio.com` son **el mismo *site*** (mismo dominio registrable: el navegador las considera *same-site*, aunque sean orígenes distintos). Eso abre una segunda opción: que Angular llame a `https://api.gastos.tudominio.com` directamente.

| | **A. *Rewrite*: `/api` a través de Vercel** (la elegida) | **B. Directo a `api.gastos.…`** |
|---|---|---|
| Para el navegador | Mismo origen: sin CORS | Otro origen: CORS con credenciales (`django-cors-headers`) |
| *Cookie* de *refresh* | De `gastos.tudominio.com`, `SameSite=Strict` | De `api.gastos…`; *same-site* en producción y *staging*… |
| **Previews (`*.vercel.app`)** | **Igual que producción** | ***Cross-site***: `SameSite=Strict` (y `Lax`) no la envía, y los navegadores bloquean cada vez más las *cookies* de terceros → **sin sesión al recargar** |
| Latencia | Un salto más (navegador → borde de Vercel → EC2) | Directo |
| Límites | 120 s por *request*; el tamaño de los *uploads* hay que comprobarlo (§13) | Los tuyos (12 MB en Caddy) |
| IP del cliente | La manda Vercel (hay que fiarse solo de Vercel: §5) | La ve Caddy directamente |

**Elegida: A**, por las previews. En el plan gratuito de Vercel (*Hobby*), las previews **solo** pueden vivir en `*.vercel.app` (poner las previews bajo tu dominio, *Preview Deployment Suffix*, es de Pro), y con B las previews no tendrían sesión. Con A, producción, *staging* y cada preview funcionan **exactamente igual**: lo que pruebas en la preview es lo que corre en producción.

¿Y en una empresa? Las dos son habituales. Con previews bajo el dominio de la empresa (`*.preview.empresa.com`), B es lo normal: `app.empresa.com` + `api.empresa.com` con CORS y la *cookie* en la API. A (o un BFF, *backend for frontend*, en el mismo dominio) es lo normal cuando el *frontend* lo sirve una plataforma con previews en su propio dominio. Lo importante es saber decir **qué cambia** con cada una (la tabla de arriba).

Lo que sí aprovecha el dominio propio, aunque sigamos con A:

- **Listas fijas en vez de patrones**: `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `FRONTEND_URL` y los orígenes del WebSocket son nombres estables. Solo las previews necesitan un patrón, y solo en *staging*.
- **El WebSocket va a un host del mismo *site*** (`api.gastos…` desde `gastos…`), y la CSP lo nombra exactamente.
- **El correo sale de tu dominio** (§11), con SPF, DKIM y DMARC (*Domain-based Message Authentication, Reporting and Conformance*).
- **Los certificados**: los de `gastos.…` los gestiona Vercel; los de `api.…`, Caddy con Let's Encrypt.

### 2.3 ¿La integración Git de Vercel o la CLI desde GitHub Actions?

La integración Git es lo más cómodo: conectas el repositorio y Vercel despliega cada *push* (previews) y cada *merge* a `main` (producción). Pero aquí **producción no sale de `main`**: sale de una etiqueta, con aprobación, y **después** de que la API nueva esté desplegada. Con la integración, el *frontend* nuevo llegaría a producción al hacer *merge*, antes que su API.

**Elegida: la CLI desde Actions** (`vercel pull` → `vercel build` → `vercel deploy --prebuilt`), con la integración conectada **solo** para que el dominio de *staging* pueda ir "a la rama `main`" y con los despliegues automáticos apagados (`"git": {"deploymentEnabled": false}` en `vercel.json`). A cambio: un secreto más (`VERCEL_TOKEN`) y el comentario con la URL de la preview lo hace nuestro *workflow*. Ganamos: el orden (API antes que web), la aprobación de GitHub delante de producción, el *build* en el mismo *runner* que el CI y el *log* entero en Actions.

### 2.4 Un `vercel.json` que sirve para los dos entornos

Los `rewrites` de `vercel.json` **no leen *environment variables***, y la preview y producción tienen que hablar con APIs distintas. Opciones que da Vercel hoy:

| Opción | Cómo | Pega |
|---|---|---|
| Generar `vercel.json` en el *build* | Un *script* escribe el archivo según `VERCEL_ENV` | Vercel lee la configuración **antes** del *build*: hay que escribir la *Build Output API* a mano |
| `vercel.ts` | Configuración en TypeScript que se evalúa **en el *build*** con `process.env` | Otra dependencia (`@vercel/config`) y otra forma de configurar que aprender |
| *Routing Middleware* | Código que se ejecuta en cada *request* y reescribe | Una función por *request*: más coste y más piezas |
| **`routes` con `env`** | `"dest": "${API_ORIGEN}/$1/$2", "env": ["API_ORIGEN"]` | `handle: filesystem` está marcado como obsoleto en `vercel.json` (§4) |

**Elegida: `routes` con `env`**. La variable se sustituye **en cada *request*** con el valor del entorno de Vercel (*Production* o *Preview*), que pone Terraform. El mismo `vercel.json`, el mismo *build*, ningún código extra. Y para la cabecera secreta, lo mismo con `transforms`.

### 2.5 *Staging*: ¿completo o reducido?

Medido con `docker stats` en el ensayo (§12), en reposo, los dos entornos completos (con Kafka, estadísticas y el *collector* del módulo 84):

| | Producción (`gastos`) | *Staging* (`gastos-staging`) |
|---|---|---|
| `web` | 335 MB | 384 MB |
| `worker` / `worker-ocr` | 247 / 174 MB | 219 / 143 MB |
| `kafka` | 380 MB (*heap* 384 MB) | 349 MB (*heap* 256 MB) |
| `estadisticas-api` / `consumidor` | 168 / 55 MB | 170 / 55 MB |
| `beat`, `tasks-worker`, `relay` | 118, 109, 111 MB | 118, 111, 115 MB |
| `db`, `rabbitmq`, `redis`, `collector` | 70, 100, 4, 39 MB | 92, 119, 4, 55 MB |
| **Total** | **1,91 GB** | **1,93 GB** |

Más Caddy (13 MB): **3,85 GB**, y en la EC2 son unos 160 MB menos, porque los dos PostgreSQL (`db`) están en Aurora. En la `c7i-flex.large` de 4 GB del módulo 68 no queda margen (ni para el sistema ni para un pico del OCR), y por eso este módulo usa la `m7i-flex.large` (8 GB, la otra máquina grande del plan gratuito: módulo 68 §1): 0,107 $/h en vez de 0,091. Ahí cabe con holgura, así que ***staging* lleva lo mismo que producción**: un *staging* sin Kafka no prueba el *outbox* ni las estadísticas, que es justo lo que puede romperse en un despliegue. Lo único reducido es el **techo** de Kafka (`KAFKA_HEAP_OPTS` en `infra/entornos/staging.env`): en reposo apenas cambia la memoria, pero limita lo que *staging* puede quitarle a producción en un pico.

> 🔎 **Con 192 MB de *heap*, Kafka 4.3 no arranca**: `java.lang.OutOfMemoryError: Java heap space` en `Error starting LogManager`, y el *healthcheck* nunca pasa (el despliegue de *staging* se queda parado en `topics`). Con 256 MB arranca y funciona.

### 2.6 Secretos: SOPS + age como fuente, SSM como entrega

| | ***GitHub Environment secrets*** | **SOPS + age, y el CI descifra** | **SOPS + age → SSM, y la máquina lee** (la elegida) |
|---|---|---|---|
| Dónde está la verdad | En GitHub, uno a uno (~17 por entorno) | Un archivo cifrado por entorno, en git | Lo mismo: git, cifrado |
| Historial y revisión | No: se sobrescriben sin rastro | Sí: el PR muestra **qué clave** cambió (no el valor) | Sí |
| Quién tiene con qué descifrar | GitHub | GitHub (`SOPS_AGE_KEY` por *environment*) | **Solo tú**: GitHub y la máquina no tienen clave de age |
| Cómo llegan a la máquina | Por SSH, en un `.env` | Por SSH, en un `.env` | La máquina los lee de SSM con **su rol**, al desplegar |
| Si se compromete un *workflow* | Lee los secretos de su *environment* | Lee los secretos de su *environment* | No hay secretos en el *runner*: puede pedir un despliegue (OIDC), no leerlos |

**Elegida: SOPS + age como fuente** (versionada y revisable) **y SSM Parameter Store como entrega**. `infra/aws/subir-secretos.sh` descifra en tu ordenador y sube cada valor a `/gastos/<entorno>/<CLAVE>` como `SecureString` (cifrado con la clave de KMS `aws/ssm`; el nivel estándar no cuesta nada). La máquina, al desplegar, los pide con su rol, que solo puede leer `/gastos/produccion/*` y `/gastos/staging/*`. ¿Por qué no solo SSM? Porque SSM no tiene revisión: cambiar un secreto ahí es invisible. Con SOPS, el cambio pasa por un PR (se ve *que* cambió `SMTP_PASSWORD`) y luego se sube. ¿Y Secrets Manager? Rota contraseñas de RDS y cuesta 0,40 $ al mes por secreto; aquí no hay contraseñas de base de datos que rotar (IAM), y Parameter Store basta.

### 2.7 El estado de Terraform: remoto, en S3

Terraform guarda en un archivo de estado (*state*) qué ha creado y con qué IDs. Opciones:

| | Local (`terraform.tfstate` en tu Mac) | S3 + tabla de DynamoDB para el bloqueo | **S3 con `use_lockfile`** (la elegida) |
|---|---|---|---|
| Si pierdes el Mac | Pierdes el estado (y Terraform "olvida" la máquina) | Seguro, con versiones | Seguro, con versiones |
| Dos `apply` a la vez | Nadie lo impide | Bloqueo, en DynamoDB | **Bloqueo**, con un `.tflock` en el propio *bucket* (escrituras condicionales de S3) |
| Piezas | Ninguna | Un *bucket* y una tabla | Un *bucket* |
| Coste | 0 | Céntimos | Céntimos |

El bloqueo con DynamoDB fue lo habitual durante años; desde Terraform 1.10, `use_lockfile = true` lo hace con S3 solo, y la tabla está obsoleta. El *bucket* lo crea **una vez** `infra/aws/crear-estado.sh`, porque el estado no puede guardarse en algo que el propio Terraform crea: privado, cifrado y con versiones (un estado roto se recupera de la versión anterior). El estado contiene datos sensibles (IDs, la IP, valores de variables). Por eso, además, los dos secretos de Vercel van como atributos ***write-only*** con variables ***ephemeral***, que Terraform envía pero **no guarda** ni en el estado ni en el plan (§9).

### 2.8 La base de datos: Aurora, no PostgreSQL en la máquina

| | PostgreSQL en un *container* (módulo 83) | RDS PostgreSQL | **Aurora PostgreSQL Serverless v2** (la elegida) |
|---|---|---|---|
| Copias | `pg_dump` diario (lo que pase después, perdido) | Automáticas, a cualquier segundo de los últimos días (PITR (*Point-In-Time Recovery*)) | Lo mismo: PITR de 7 días |
| Si la máquina desaparece | Los datos, con ella (o restaurar la última copia) | Nada: la BD está fuera | Nada |
| Contraseña | Sí, en un `.env` | Sí (o IAM) | **Solo IAM** en el plan gratuito (*express configuration*) |
| Coste en reposo | El disco de la máquina | La instancia, siempre encendida | **0 ACU** (*Aurora Capacity Unit*, la unidad de capacidad de Aurora Serverless: unos 2 GB de memoria con su CPU y su red): se pausa a los 5 minutos sin conexiones y solo cuesta el almacenamiento |

**Elegida: Aurora**, porque hace desechable a la máquina. Con los datos fuera, destruir la EC2 al terminar de practicar no pierde nada, y una máquina nueva se conecta a la misma base de datos. En el plan gratuito, Aurora solo existe con ***express configuration***: hasta 4 ACU y 1 GB por clúster, sin VPC (se llega por un *internet access gateway* con TLS) y **solo autenticación IAM**. Lo que parece una limitación es justo lo que queremos: no hay contraseña. Cada conexión lleva un *token* de 15 minutos firmado con las credenciales del rol de la máquina (`rds-db:connect` en su política, usuario a usuario).

**Un clúster para los dos entornos**, cada uno con su base de datos y sus usuarios (`gastos` y `gastos_staging`, `estadisticas` y `estadisticas_staging`): un segundo clúster costaría lo mismo en almacenamiento, pero el plan gratuito permite dos por cuenta y conviene guardar uno para probar. Lo que se comparte es la capacidad (4 ACU): un pico de *staging* puede ralentizar producción. En una empresa, un clúster por entorno (y una cuenta por entorno: §15).

**Terraform no lo crea.** El *provider* de AWS aún no sabe crear clústeres con *express configuration* (el *issue* `hashicorp/terraform-provider-aws#47117`), así que lo crea `infra/aws/crear-aurora.sh` con la CLI, y Terraform solo lo **lee** (`data "aws_rds_cluster"`) para los permisos y la salida del *endpoint*. Es una situación real y frecuente: un servicio nuevo llega antes a la CLI que a Terraform.

### 2.9 Desplegar sin SSH: OIDC y SSM Run Command

| | SSH desde el *runner* (módulo 83) | **OIDC + SSM Run Command** (la elegida) |
|---|---|---|
| Qué guarda GitHub | La clave privada SSH y la huella del servidor | Nada secreto: el ARN (*Amazon Resource Name*) del rol (una variable) |
| Puertos abiertos | El 22, a todo Internet (las IPs de los *runners* cambian) | Ninguno además de 80/443: el agente de SSM sale hacia AWS |
| Quién puede desplegar | Quien tenga la clave | Un *job* de **este** repositorio, en el *environment* `staging` o `produccion` (la condición `sub` del rol) |
| Qué queda registrado | El *log* del *runner* | Además, CloudTrail: quién mandó qué comando a qué máquina |

**Elegida: OIDC + SSM.** El *workflow* pide a GitHub un *token* OIDC firmado ("soy el repo X, en el *environment* Y") y AWS lo cambia por credenciales de una hora del rol `gastos-despliegue`, que solo puede: subir el paquete del despliegue a S3, mandar **un** documento (`AWS-RunShellScript`) a **la** máquina con la etiqueta `Name=gastos` y actualizar la Lambda de los tickets. La máquina recibe la orden por su agente de SSM (que viene en la AMI de Ubuntu), baja el paquete, lee sus secretos de SSM y ejecuta `desplegar.sh`. Para entrar a mirar, **Session Manager** (`aws ssm start-session`): una consola en la máquina sin SSH.

### 2.10 La máquina, bajo demanda

Con los datos en Aurora y S3, en la EC2 solo queda lo que es **de paso**: Redis (caché y resultados), RabbitMQ (colas que se vacían), Kafka y los `.env` (que se regeneran). Los *topics* de Kafka nacen vacíos en cada máquina nueva, y no se pierde nada: la *projection* de estadísticas está en su base de datos de Aurora, y los eventos pendientes, en el *outbox*, también en Aurora (el *relay* los publica al arrancar). Lo único que no se puede en una máquina recién creada es **reconstruir** la *projection* desde los *topics* (módulo 85): antes hay que rellenarlos con `publicar_estado`. Así que la máquina **existe solo mientras la usas**: `encendida = true` y `terraform apply` la crean; `encendida = false` y `apply` la destruyen. Lo que no se destruye: la Elastic IP (`prevent_destroy`: el DNS no cambia nunca), Aurora (que se pausa sola) y los *buckets*.

Al crearse, `arranque.sh.tftpl` (el *user data*) instala Docker y baja de S3 el último paquete desplegado de cada entorno (`<entorno>/actual.tar`, que deja el CI): **la máquina nueva se levanta sola, con la última versión**. Y si el CI despliega con la máquina apagada, no falla: deja el paquete como `actual.tar` y lo levantará la siguiente.

| | Apagar (`stop`), módulo 68 | **Destruir y crear** (la elegida) |
|---|---|---|
| Coste apagada | Disco (30 GB) + IP | Solo la IP (y el almacenamiento de Aurora) |
| Al encender | La misma máquina, tal cual | Una nueva: la Ubuntu más reciente, parches incluidos |
| Requisito | Ninguno | Que nada importante viva en la máquina (§2.8) |
| Lo que prueba | Nada | Que la infraestructura se puede rehacer desde cero, **cada vez** |
| Lo que gasta de los créditos (precios del módulo 68 §1) | Encendida, la máquina (0,107 $/h la `m7i-flex.large`); apagada, ~6 $/mes de disco e IP | Encendida, lo mismo; destruida, la IP (~3,6 $/mes) y el almacenamiento de Aurora (como mucho 1 GB). Más Aurora despierta mientras la máquina existe (§7) |

---

## 3. El dominio y el DNS de Hostinger

Cuatro registros nuevos, todos **dentro de** `gastos.`:

| Tipo | Nombre (en Hostinger) | Apunta a | TTL |
|---|---|---|---|
| `CNAME` | `gastos` | El que te dé Vercel para el proyecto (p. ej. `d1d4fc829fe7bc7c.vercel-dns-017.com`) | 3600 |
| `CNAME` | `staging.gastos` | El mismo valor | 3600 |
| `A` | `api.gastos` | La **Elastic IP** de la EC2 | 3600 |
| `A` | `api.staging.gastos` | La misma IP | 3600 |

- **El valor del `CNAME` es propio de tu proyecto**: la documentación actual de Vercel dice que cada proyecto tiene uno (del tipo `xxxx.vercel-dns-0xx.com`) y lo enseña en *Settings → Domains* al añadir el dominio. Terraform lo lee de Vercel (`data "vercel_domain_config"` → `recommended_cname`), así que no lo copias a mano.
- **Un nombre con `CNAME` no puede tener ningún otro registro** (es una regla del DNS, RFC 1034). Por eso los registros del correo (§11) **no** van en `gastos`, sino en `send.gastos`, `resend._domainkey.gastos` y `_dmarc.gastos`.
- **Las previews no necesitan DNS**: viven en `*.vercel.app`.

### Con Terraform (lo normal en este módulo)

Hostinger tiene un *provider* oficial, [`hostinger/hostinger`](https://github.com/hostinger/terraform-provider-hostinger) (en el GitHub de Hostinger y con una guía en su centro de ayuda), que gestiona registros DNS con su API. `infra/terraform/dns.tf` crea los cuatro (§9).

> 🔎 **Antes de fiarte de un *provider* que toca tu DNS, mira qué hace.** Es una versión 0.x (la 0.1.7 al escribir esto), así que va fijada en `versions.tf`. Leyendo su código: al **crear** un registro hace un `PUT` a la zona con `overwrite: true`, que según la API de Hostinger **sustituye los registros con el mismo nombre y tipo** (no la zona entera); al **borrarlo**, filtra por nombre y tipo y vuelve a crear los demás valores de ese par. Con nombres nuevos (`gastos`, `api.gastos`…) no hay nada que pisar, y `@`, `www` o `MX` nunca entran en juego (hay un test que lo comprueba, §9). Su documentación en GitHub ya describe un argumento `overwrite` que la 0.1.7 **no** tiene (`terraform providers schema` no lo muestra): la documentación va por delante de la versión publicada.

### A mano, en hPanel (si prefieres no darle a Terraform acceso al DNS)

1. **Comprueba que el dominio usa los *nameservers* de Hostinger.** El editor deja cambiar los registros siempre, pero solo se aplican si el dominio apunta a sus *nameservers* (`ns1.dns-parking.com`, `ns2.dns-parking.com`). Si tu dominio usa los de otro sitio (por ejemplo, Cloudflare), los registros se crean **allí**.
2. Abre el editor. Con un plan de *hosting*: ***Websites* → tu web → *Advanced* → *DNS Zone Editor***. Si solo tienes el dominio: ***Domains* → tu dominio → *DNS / Nameservers***.
3. En ***Manage DNS records***, añade cada registro de la tabla: *Type* (`A` o `CNAME`), *Name* **solo la parte de delante** (`api.gastos`, no `api.gastos.tudominio.com`), *Points to* o *Target* (la IP o el valor de Vercel), *TTL* 3600 → ***Add Record***.
4. **No pulses *Reset DNS Records*** (al final del editor): devuelve la zona a los valores por defecto y se lleva por delante tus registros, también los de la web y el correo.
5. Comprueba (puede tardar de minutos a horas; Hostinger habla de hasta 24 h):

```bash
dig +short gastos.tudominio.com CNAME        # d1d4fc829fe7bc7c.vercel-dns-017.com.
dig +short api.gastos.tudominio.com A        # la Elastic IP
dig +short tudominio.com A                   # la de siempre: no ha cambiado
```

---

## 4. `vercel.json`: el *rewrite*, las cabeceras y la *cache*

`frontend/vercel.json` (en la raíz del proyecto de Vercel, que es `frontend/`):

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "framework": "angular",
  "installCommand": "npm ci",
  "buildCommand": "npx ng build --configuration production",
  "outputDirectory": "dist/gastos/browser",
  "git": { "deploymentEnabled": false },
  "routes": [
    {
      "src": "^/(api|estadisticas)/(.*)$",
      "dest": "${API_ORIGEN}/$1/$2",
      "env": ["API_ORIGEN"],
      "headers": { "x-vercel-enable-rewrite-caching": "0" },
      "transforms": [
        {
          "type": "request.headers",
          "op": "set",
          "target": { "key": "x-origen-vercel" },
          "args": "${ORIGEN_SECRETO}",
          "env": ["ORIGEN_SECRETO"]
        }
      ]
    },
    {
      "src": "^/(.*)$",
      "headers": {
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "X-Frame-Options": "DENY",
        "Permissions-Policy": "geolocation=(), microphone=()",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'; img-src 'self' data: blob: https://*.s3.eu-west-1.amazonaws.com; style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self' wss://api.gastos.tudominio.com wss://api.staging.gastos.tudominio.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
        "Cache-Control": "no-cache"
      },
      "continue": true
    },
    {
      "src": "^/.*-[0-9A-Za-z_-]{8}\\.(?:js|css|woff2?)$",
      "headers": { "Cache-Control": "public, max-age=31536000, immutable" },
      "continue": true
    },
    { "handle": "filesystem" },
    {
      "src": "^/.*-[0-9A-Za-z_-]{8}\\.(?:js|css|woff2?)$",
      "status": 404,
      "headers": { "Cache-Control": "no-store" }
    },
    { "src": "^/(.*)$", "dest": "/index.html" }
  ]
}
```

Ruta a ruta, en el orden en que Vercel las evalúa:

1. **`/api/*` y `/estadisticas/*` → la API de su entorno.** `dest` usa `${API_ORIGEN}`, que Vercel sustituye **en cada *request*** con la variable del entorno del despliegue (*Production*: `https://api.gastos.tudominio.com`; *Preview*: `https://api.staging.gastos.tudominio.com`). El `transforms` añade `x-origen-vercel` con `${ORIGEN_SECRETO}`: con `op: set`, si el navegador manda esa cabecera, se **sustituye** (no se puede falsificar a través de Vercel). Y `x-vercel-enable-rewrite-caching: 0` le dice a la CDN que **no guarde** respuestas de la API: desde abril de 2026, en proyectos nuevos, Vercel respeta el `Cache-Control` que devuelva el origen y podría cachearlas.
2. **Cabeceras para todo lo demás** (`continue: true`: aplica y sigue): las de seguridad que antes ponía Caddy, la CSP y `Cache-Control: no-cache` (`index.html`, `ngsw.json`, el *service worker* y el *manifest* se revalidan siempre: son los que dicen **qué versión** cargar).
3. **Los archivos con *hash*** (`main-3NGIBP3R.js`, `chunk-Dr3-pg_K.js`, las fuentes en `fuentes/`): `immutable` durante un año. Sustituye al `no-cache` de la ruta anterior (gana la última).
4. **`handle: filesystem`**: si el archivo existe, se sirve aquí.
5. **Un archivo con *hash* que no existe → 404 con `no-store`**. Es el *chunk* de la versión anterior que pide una pestaña abierta antes del despliegue (el mismo caso del módulo 83 en Caddy).
6. **Todo lo demás → `index.html`** (el *fallback* de la SPA: `/hogares/3/tickets` es una ruta de Angular).

> 🔎 **El *preset* de Angular de Vercel taparía los *chunks* perdidos.** Si en `routes` dejas solo el *proxy* y usas lo recomendado para lo demás (`headers` y un `rewrite` para la SPA que excluya los archivos con *hash*), el resultado del `vercel build` de verdad (`.vercel/output/config.json`) enseña lo que pasa: el *preset* de Angular **añade** detrás de tus reglas un `{"src": "/(.*)", "dest": "/index.html"}` (está en `@vercel/static-build`), y lo hace **aunque pongas `"framework": null`**: lo detecta por la dependencia `@angular/cli`. Un *chunk* perdido acabaría en `index.html` con **200** y con la cabecera `immutable` de la regla 3: el navegador guardaría HTML como si fuera ese JS durante un año (y si un día vuelves a esa versión, ese usuario tiene la app rota). Con `routes` y `handle: filesystem`, la regla 5 responde antes: la del *preset* sigue ahí, pero ya no se alcanza. `handle` aparece como obsoleto en la documentación de `vercel.json` (te remiten a `rewrites`, que comprueban el sistema de archivos solos), pero es la forma nativa de la *Build Output API* (lo que genera `vercel build`) y la única que permite responder **después** de mirar el sistema de archivos y **antes** de las reglas del *preset*. El *job* `infra` del CI comprueba que sigue en la salida del *build*.

**La CSP** es la de Caddy en el módulo 83 con dos cambios. El primero: `connect-src` nombra los dos WebSockets (`wss://api.gastos.tudominio.com` y `wss://api.staging.gastos.tudominio.com`). Cambia `tudominio.com` por tu dominio aquí y en `infra/entornos/*.env`. Si te olvidas, el *dashboard* carga pero el socket no: en la consola, `Refused to connect to 'wss://…' because it violates the following Content Security Policy directive: "connect-src …"` (comprobado en el ensayo con los nombres de prueba, §12).

**¿Y el `connect-src` de las previews?** Usan la API de *staging*, que ya está en la lista. Por eso basta un solo `vercel.json` para todos los entornos.

El segundo cambio es el `script-src`. Con `autoCsp` (módulo 83), Angular pone en `index.html` una CSP en un `<meta>` con el *hash* de cada `<script>` en línea; la cabecera también se aplica, y el navegador exige **las dos**. En el 83, `infra/csp.mjs` copiaba esos *hashes* a la cabecera de Caddy al construir la *image*. Aquí la cabecera la pone Vercel, y `vercel.json` es estático: no puede saber los *hashes* de cada *build*. Por eso `vercel.json` lleva un `script-src 'self'` provisional, y `infra/csp.mjs` lo sustituye en la salida de `vercel build` (`.vercel/output/config.json`), justo antes de `vercel deploy --prebuilt` (`vercel-desplegar.sh`, §10):

```javascript
// infra/csp.mjs — la CSP con los hashes de autoCsp, en la salida de `vercel build` (módulos 83 y 86)
// Con "autoCsp", Angular calcula el hash de cada <script> en línea de index.html (el cargador de main.js y el
// que activa la hoja de estilos tras el CSS crítico) y los pone en un <meta>. Una CSP en <meta> no basta:
// la cabecera también se aplica, y la política efectiva es la intersección de las dos. vercel.json no puede
// saber los hashes (cambian con cada versión de index.html): tras `vercel build`, este script cambia el
// script-src de la CSP de .vercel/output/config.json por el de index.html. Lo demás, como en vercel.json.
// Uso (lo hace infra/vercel-desplegar.sh): node infra/csp.mjs .vercel/output
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const salida = process.argv[2];
const html = readFileSync(join(salida, "static", "index.html"), "utf8");
const meta = html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/);
const scriptSrc = meta?.[1].match(/script-src ([^;]+)/)?.[1];
if (!scriptSrc?.includes("'sha256-")) {
  console.error("index.html sin CSP de autoCsp: ¿falta security.autoCsp en angular.json?");
  process.exit(1);
}
const archivo = join(salida, "config.json");
const config = JSON.parse(readFileSync(archivo, "utf8"));
const conCsp = config.routes.filter((ruta) => ruta.headers?.["Content-Security-Policy"]);
if (conCsp.length !== 1) {
  console.error(`Se esperaba UNA ruta con Content-Security-Policy en ${archivo} y hay ${conCsp.length}`);
  process.exit(1);
}
const [ruta] = conCsp;
// 'strict-dynamic' + hashes: lo que cargue el cargador hereda la confianza
ruta.headers["Content-Security-Policy"] = ruta.headers["Content-Security-Policy"].replace(
  /script-src [^;]+/,
  `script-src ${scriptSrc}`,
);
writeFileSync(archivo, JSON.stringify(config, null, 2));
console.log(ruta.headers["Content-Security-Policy"]);
```

```text
$ node infra/csp.mjs .vercel/output
default-src 'self'; script-src 'strict-dynamic' 'sha256-4jE8YelfMuoMMKvn5l06UmhtMoiliIUUMZngx8+3KI0=' 'sha256-LMY6wYoFV9I4wWzxaq1N/dTpl4iurQktw706UCHK3vM=' https: 'unsafe-inline'; worker-src 'self'; img-src 'self' data: blob: https://*.s3.eu-west-1.amazonaws.com; style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self' wss://api.gastos.tudominio.com wss://api.staging.gastos.tudominio.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'
```

(`https:` y `'unsafe-inline'` son el respaldo para navegadores sin CSP 3: los que entienden `'strict-dynamic'` los ignoran.) Y `img-src` solo admite S3 de la región (`https://*.s3.eu-west-1.amazonaws.com`: las URLs firmadas llevan el *bucket* en el nombre del *host*, y el comodín cubre los de los dos entornos), no `https:`: con cualquier servidor HTTPS, una imagen es el canal típico para sacar datos si alguna vez se cuela HTML (módulo 83). El *job* `infra` del CI ejecuta lo mismo tras su `vercel build`: si el `index.html` no trae la CSP de `autoCsp`, falla.

> 🔎 **Sin ese paso, la app no arranca.** Servida con `vercel-local.mjs` (§12) y abierta en Chromium: con los *hashes*, `/login` carga y la consola no dice nada de la CSP; con el `script-src 'self'` de `vercel.json` tal cual, la página se queda en blanco y la consola dice `Refused to execute inline script because it violates the following Content Security Policy directive: "script-src 'self'"` (el cargador de `main.js` es uno de esos *scripts* en línea).

---

## 5. Django detrás de dos *proxies*, y el Caddy común

Una *request* a la API recorre ahora **navegador → borde de Vercel → Caddy → Django**. Lo que le llega a Django no lo decide el navegador: lo decide la última pieza de confianza, Caddy.

| Cabecera | Qué pone Vercel | Qué deja Caddy | Para qué la usa Django |
|---|---|---|---|
| `Host` | El del destino: `api.gastos.tudominio.com` (*) | Igual | `ALLOWED_HOSTS` (el de la API, no el de la web) |
| `X-Forwarded-Host` | `gastos.tudominio.com` | Igual | Nada: `USE_X_FORWARDED_HOST` sigue en `False` |
| `X-Forwarded-Proto` | `https` | **La suya**: `https` | `SECURE_PROXY_SSL_HEADER` → `request.is_secure()`, *cookies* `Secure`, sin bucle de `SECURE_SSL_REDIRECT` |
| `X-Forwarded-For` | **Sobrescrita** con la IP del navegador (Vercel no acepta la que mande el cliente) | **Una sola IP**: la de `X-Real-IP` si trae el secreto | `NUM_PROXIES = 1` → la IP del *throttling* y de los *logs* |
| `X-Real-IP` | La IP del navegador | Igual | — |
| `x-origen-vercel` | El secreto del entorno | **Exigido** en `/api` y `/estadisticas`, y **quitado** antes de Django | — |

(*) La documentación de Vercel describe `x-forwarded-host`, `x-forwarded-for`, `x-real-ip` y `x-forwarded-proto` para los orígenes externos, pero no dice qué `Host` envía. Es el del destino en cualquier *proxy* que funcione con TLS y *virtual hosts* (el certificado y el sitio de Caddy son los de `api.gastos…`), y es lo primero que compruebas con la cuenta de verdad (§13, paso 10).

### El Caddyfile: solo la API, dos *hostnames*

```caddyfile
# infra/Caddyfile — la puerta de la EC2 (módulos 65, 83 y 86): SOLO la API, para los dos entornos
# Angular ya no está aquí (lo sirve Vercel). Cada entorno se registra con su propio sitio, que escribe
# desplegar.sh en entornos/<entorno>.caddy (host y secreto). Así un entorno se añade o cambia con "caddy reload"
# (sin cortes), en vez de recrear el contenedor, que cortaría también al otro entorno (módulo 86, §7).
{
	{$CADDY_GLOBAL}
	email {$ACME_EMAIL}
}

# args[0]: la web (Django) del entorno; args[1]: su servicio de estadísticas; args[2]: el secreto de Vercel;
# args[3]: el anterior mientras se rota (ejercicio 4; si no se rota, el mismo otra vez)
(api) {
	encode zstd gzip

	header {
		# El mismo valor que Django (SECURE_HSTS_SECONDS): esta cabecera escribe encima de la suya. Empieza en
		# una hora y se sube a un año cuando todo funcione (módulo 65). Lo escribe desplegar.sh en edge/.env
		Strict-Transport-Security "max-age={$SECURE_HSTS_SECONDS:3600}; includeSubDomains"
		X-Content-Type-Options "nosniff"
		Referrer-Policy "same-origin"
		X-Frame-Options "DENY"
		-Server
	}

	request_body {
		max_size 12MB # tickets de hasta 10 MB (módulo 74) + la envoltura multipart
	}

	# /api y /estadisticas, SOLO a través de Vercel: el rewrite añade X-Origen-Vercel con el secreto del
	# entorno. Directo, 403: así la IP de X-Real-IP (la pone Vercel) es de fiar y nadie se salta Vercel.
	@vercel {
		path /api/* /estadisticas/*
		# Dos valores del mismo campo, en dos líneas (cada header admite uno): Caddy los combina con OR. El segundo
		# es el anterior mientras se rota el secreto (ejercicio 4); sin rotación, desplegar.sh repite el mismo
		header X-Origen-Vercel {args[2]}
		header X-Origen-Vercel {args[3]}
	}
	@directo path /api/* /estadisticas/*

	handle @vercel {
		# Para Django, UNA sola IP: la del navegador (NUM_PROXIES = 1). Sin esto, Caddy pondría la de quien le
		# conecta (Vercel) y el throttling contaría a todos los usuarios como uno.
		handle /estadisticas/* {
			reverse_proxy {args[1]} {
				header_up X-Forwarded-For {http.request.header.X-Real-IP}
				header_up -X-Origen-Vercel
			}
		}
		# X-Request-ID: el que manda Angular pasa tal cual (Django lo valida, o crea uno si falta o no es válido).
		handle {
			reverse_proxy {args[0]} {
				header_up X-Forwarded-For {http.request.header.X-Real-IP}
				header_up -X-Origen-Vercel
			}
		}
	}
	handle @directo {
		respond "La API se usa a traves de la web" 403
	}

	# El WebSocket (Vercel no lo reenvía: el navegador viene directo, módulo 86) y las sondas de salud.
	# X-Forwarded-For: la IP de quien conecta (Caddy ignora la que traiga la petición).
	@abierto path /ws/* /health/*
	handle @abierto {
		reverse_proxy {args[0]}
	}

	handle {
		respond 404
	}
}

import entornos/*.caddy
```

- **`/api` y `/estadisticas` solo con el secreto.** Sin él, 403. Es lo que la documentación de Vercel recomienda para orígenes detrás de un *rewrite* (*Restricting your origin to Vercel traffic*): sin esto, cualquiera podría llamar a `api.gastos.tudominio.com/api/...` directamente con un `X-Real-IP` inventado.
- **`header_up X-Forwarded-For {http.request.header.X-Real-IP}`**: Caddy **sustituye** la cabecera por la IP que le pasa Vercel. Por defecto, Caddy no se fía del `X-Forwarded-For` que recibe (Vercel no está en sus `trusted_proxies`, ni puede estarlo: sus IPs cambian) y pondría **la IP de Vercel**.
- **`/ws/*` y `/health/*` directos**: el WebSocket no pasa por Vercel, y `desplegar.sh` y los monitores de disponibilidad comprueban `/health/ready/`. Aquí Caddy pone la IP de quien conecta.
- **Lo demás, 404**: la API ya no sirve nada en `/`.
- **Un sitio por entorno con el *snippet* `(api)`**: los dos entornos tienen las mismas reglas; cambian la `web` a la que reenvían (`web-produccion`, `web-staging`: *aliases* en la red compartida, §7) y su secreto. Cada sitio vive en **su archivo**, `entornos/<entorno>.caddy`, que escribe `desplegar.sh` (§7), y el `Caddyfile` los incluye todos con `import entornos/*.caddy` (sin ninguno también es válido: el primer despliegue funciona igual).
- **Dos líneas `header X-Origen-Vercel`**: cada una admite un valor, y Caddy combina con OR las del mismo campo. Normalmente los dos son el mismo secreto; durante una rotación, el nuevo y el anterior (ejercicio 4).

### Lo que cambia en Django

Casi nada de código, y es intencionado: Django ya estaba preparado para un *proxy* (módulos 29, 67 y 83). Lo que cambia es **por qué** cada ajuste tiene su valor:

```python
# backend/config/settings/prod.py (extracto)
# ── HTTPS detrás del proxy (módulos 29 y 65) ──
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # lo pone Caddy (no se fía del que llega)
# USE_X_FORWARDED_HOST sigue en False (módulo 86): el Host que valida Django es el de la API, el que pone Vercel
# al reenviar. Las URLs que el navegador ve (los enlaces de los correos) salen de FRONTEND_URL.
```

```python
# backend/config/settings/prod.py (extracto)
# La IP del navegador, para el throttling, en X-Forwarded-For. Con el frontend en Vercel (módulo 86) hay DOS
# proxies (Vercel → Caddy), pero Caddy deja UNA sola IP: la que manda Vercel si la petición trae su secreto, o
# la de quien conecta si no. Sin el header_up, la que quedaría es la de Vercel: un contador para todos.
REST_FRAMEWORK["NUM_PROXIES"] = 1
```

Y uvicorn, para que los *logs* de acceso digan la IP del navegador y no la de Caddy (`FORWARDED_ALLOW_IPS`; el resto del servicio `web` lo explica §7):

```yaml
# compose.prod.yaml (extracto: web)
  web:
    <<: *backend
    depends_on: *tras-migrar
    environment:
      DB_POOL_MAX: "4" # pool de conexiones por proceso (prod.py): ASGI + CONN_MAX_AGE agota PostgreSQL
      # Módulo 86: que uvicorn crea el X-Forwarded-For de Caddy (por defecto solo el de 127.0.0.1). Así los logs
      # de acceso dicen la IP del navegador, no la de Caddy. Solo para eso: a web:8000 llega también cualquier contenedor
      # de la red default (estadísticas, que pide ahí el JWKS), y puede poner el suyo. Por eso nada se decide por
      # REMOTE_ADDR: el throttling y el bloqueo de logins cuentan X-Forwarded-For con NUM_PROXIES
      FORWARDED_ALLOW_IPS: "*"
      OTEL_SERVICE_NAME: gastos-web # módulo 84: cada proceso, con su nombre en Grafana
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost:8000/health/ready/"]
      interval: 30s
      timeout: 5s
      start_period: 20s
    expose: ["8000"]
    networks:
      default:
      edge: # módulo 86: Caddy (compose.edge.yaml) la encuentra como web-produccion o web-staging
        aliases: ["web-${ENTORNO:?Falta ENTORNO en .env}"]
    deploy:
      resources:
        limits: { memory: 1g }
```

Los tests lo fijan, con los ajustes de producción y las cabeceras **tal como las deja Caddy**:

```python
# backend/core/tests/test_proxies.py
"""Módulo 86: Django detrás de DOS proxies, Vercel (el rewrite de /api) y Caddy (en la EC2).

Lo que llega a Django, porque Caddy lo deja así (infra/Caddyfile):
- Host: el de la API (api.gastos.tudominio.com), no el de la web;
- X-Forwarded-Proto: https;
- X-Forwarded-For: UNA sola IP, la del navegador (la que dice Vercel, si la petición trae su secreto).
El navegador, en cambio, cree que habla con https://gastos.tudominio.com: la cookie es de ese host.
"""

import pytest
from django.core.cache import cache
from django.test import Client

from conftest import UsuarioFactory

API = "api.gastos.tudominio.com"
DETRAS_DE_CADDY = {"HTTP_HOST": API, "HTTP_X_FORWARDED_PROTO": "https", "HTTP_ORIGIN": "https://gastos.tudominio.com"}
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def produccion(settings):
    """Lo que importa aquí de config/settings/prod.py."""
    settings.ALLOWED_HOSTS = [API]
    settings.WS_ORIGENES = ["https://gastos.tudominio.com"]  # infra/entornos/produccion.env
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    settings.SECURE_SSL_REDIRECT = True
    settings.JWT_REFRESH_COOKIE = {**settings.JWT_REFRESH_COOKIE, "secure": True}
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    cache.clear()  # el throttling cuenta en la caché


def login(c, ip, password="clave-segura-123", email="ana@example.com"):
    datos = {"email": email, "password": password}
    return c.post(
        "/api/v1/auth/login/", datos, content_type="application/json", HTTP_X_FORWARDED_FOR=ip, **DETRAS_DE_CADDY
    )


def test_la_cookie_de_refresh_sirve_a_traves_del_rewrite():
    UsuarioFactory(email="ana@example.com")
    c = Client(enforce_csrf_checks=True)  # como un navegador: sin saltarse la protección CSRF

    r = login(c, "203.0.113.7")
    assert r.status_code == 200 and r.wsgi_request.is_secure()  # https gracias a SECURE_PROXY_SSL_HEADER
    cookie = r.cookies["refresh"]
    assert cookie["domain"] == ""  # sin Domain: el navegador la guarda para el host que VE (el de Vercel)
    assert cookie["path"] == "/api/v1/auth/" and cookie["secure"] and cookie["httponly"]
    assert cookie["samesite"] == "Strict"  # la página y /api son el mismo sitio: viaja igual

    # F5: Angular pide un access nuevo solo con la cookie. El Origin es el de la web, no el de la API: CSRF no aplica
    # (DRF sin SessionAuthentication), y DesdeLaWeb lo acepta porque está en WS_ORIGENES
    r = c.post("/api/v1/auth/refresh/", **DETRAS_DE_CADDY)
    assert r.status_code == 200 and "access" in r.json()
    # Otra página del mismo dominio (la tienda): la cookie viajaría (mismo *site*), pero no es una página de Gastos
    r = c.post("/api/v1/auth/refresh/", **{**DETRAS_DE_CADDY, "HTTP_ORIGIN": "https://www.tudominio.com"})
    assert r.status_code == 403


def test_sin_x_forwarded_proto_django_cree_que_es_http():
    r = Client().get("/api/v1/auth/login/", HTTP_HOST=API)
    assert r.status_code == 301 and r["Location"].startswith("https://")  # SECURE_SSL_REDIRECT: bucle infinito


def test_el_host_de_vercel_no_es_un_host_de_django():
    # USE_X_FORWARDED_HOST sigue en False: Django valida el Host que pone el proxy (la API), no el de la web
    r = Client().post("/api/v1/auth/login/", HTTP_HOST="gastos.tudominio.com", HTTP_X_FORWARDED_PROTO="https")
    assert r.status_code == 400  # DisallowedHost


def test_el_throttling_cuenta_por_navegador_y_no_por_proxy():
    UsuarioFactory(email="ana@example.com")
    c = Client()
    # login: 5 por minuto (DEFAULT_THROTTLE_RATES). Cada intento, con otro email: así el bloqueo de django-axes
    # (5 fallos por email e IP, módulo 29) no se adelanta
    for i in range(5):
        assert login(c, "203.0.113.7", password="mal", email=f"ana{i}@example.com").status_code == 401
    assert login(c, "203.0.113.7", password="mal").status_code == 429
    # Otro navegador, mismo Vercel y mismo Caddy: con NUM_PROXIES mal puesto, este también recibiría 429
    assert login(c, "198.51.100.20", password="mal").status_code == 401
```

- **La *cookie* sin `Domain`** es lo que hace que funcione el *rewrite*: el navegador la guarda para el host que **ve** (`gastos.tudominio.com`, o la preview), con `Path=/api/v1/auth/`. Si Django pusiera `Domain=api.gastos…`, el navegador la rechazaría (no es el host de la página).
- **`Client(enforce_csrf_checks=True)`**: el *refresh* funciona con un `Origin` que no es el de Django porque las *views* de DRF no usan la protección CSRF de Django salvo con `SessionAuthentication` (y estas usan `authentication_classes = []`). La *cookie* tiene dos defensas. La primera, `SameSite=Strict`: desde otro *site* no viaja. Y `vercel.app` está en la *Public Suffix List*: `otro-proyecto.vercel.app` es **otro *site*** que tu preview, no "el mismo dominio". Con dominio propio pasa lo contrario: `www.tudominio.com` (la tienda del §2.1) y cualquier otro subdominio **son el mismo *site*** que `gastos.tudominio.com` (*same-site* no es *same-origin*), y una página suya sí puede lanzar `POST /api/v1/auth/refresh/` o el *logout* con la *cookie*. No puede leer la respuesta (no hay CORS), así que no se lleva el *access token*; pero sí podría cerrar la sesión o rotar el *refresh*. La segunda defensa cierra ese hueco: el *refresh* y el *logout* exigen que el `Origin` (o, si falta, el `Referer`) sea una página de Gastos, con la misma lista que el WebSocket (§6): `WS_ORIGENES` y las previews, o `ALLOWED_HOSTS` sin configurar. Desde la tienda, 403 (lo comprueba el final del test). Sin ninguna de las dos cabeceras pasa: un navegador manda `Origin` en todo `POST`, así que esa petición no es la de una página ajena.
- **El último test** reproduce el fallo del apartado 0: si la última IP de `X-Forwarded-For` fuera la de Vercel (`76.76.21.21`, la que deja Caddy sin el `header_up`) en vez de la del navegador, el segundo navegador recibiría 429 (contraprueba hecha: `AssertionError: assert 429 == 401`).

La comprobación del `Origin` es un *permission* de DRF, un *adapter* de entrada de `usuarios`:

```python
# usuarios/infrastructure/api/permissions/desde_la_web.py — refresh y logout, solo desde Gastos (módulos 35 y 86)
from urllib.parse import urlparse

from rest_framework.permissions import BasePermission

from core.infrastructure.security.origenes import es_de_gastos


class DesdeLaWeb(BasePermission):
    """Las views que usan la cookie del refresh: solo desde una página de Gastos (Origin o, si falta, Referer), con
    la misma lista que el WebSocket. SameSite=Strict la frena desde otro *site*, pero otro subdominio del dominio
    (la tienda en www.tudominio.com) es el mismo *site*: su página podría cerrar la sesión o rotar el refresh. Sin
    Origin ni Referer, pasa: un navegador manda Origin en todo POST, así que no es una página ajena (es curl, un
    test…)."""

    message = "Origen no permitido."

    def has_permission(self, request, view):
        origen = request.headers.get("Origin") or request.headers.get("Referer")
        return origen is None or es_de_gastos(urlparse(origen))
```

- **`permission_classes = [AllowAny, DesdeLaWeb]`** en `RefreshView` y `LogoutView`. `AllowAny` va delante porque drf-spectacular lo mira para describir la *view* como pública en el esquema de OpenAPI (`schema.yml`); quien decide es `DesdeLaWeb`.
- **`es_de_gastos()`** es la función del §6: la web y sus previews, la misma decisión que para abrir el WebSocket.

---

## 6. El WebSocket: directo a la API

### Dónde conectarse: lo dice el ticket

El *frontend* no tiene una URL de API por entorno (es el mismo *build* para todos). La sabe el *backend*: cada entorno tiene la suya en `WS_URL`, y la devuelve con el ticket del módulo 76.

```python
# backend/config/settings/base.py (extracto)
# ── WebSocket con el frontend en Vercel (módulo 86) ──
# Vercel no hace de proxy de WebSockets: el navegador abre el socket DIRECTAMENTE contra la API. Por eso
# la URL pública viaja en el ticket (WS_URL) y el Origin que llega es el de Vercel, no el de la API.
# Sin configurar (desarrollo, E2E, tests): el mismo host que la página y orígenes = ALLOWED_HOSTS.
# La misma lista vale para el refresh y el logout de la cookie (DesdeLaWeb): solo desde una página de Gastos.
WS_URL = env("WS_URL", default="")  # wss://api.gastos.tudominio.com/ws/notificaciones/
WS_ORIGENES = env.list("WS_ORIGENES", default=[])  # orígenes exactos: https://gastos.tudominio.com
# Las previews de UN proyecto de Vercel: https://<proyecto>-<9 letras o cifras>-<equipo>.vercel.app (staging)
VERCEL_PREVIEW_PROYECTO = env("VERCEL_PREVIEW_PROYECTO", default="")
VERCEL_PREVIEW_EQUIPO = env("VERCEL_PREVIEW_EQUIPO", default="")
```

```python
# notificaciones/infrastructure/api/v1/views/ticket_websocket_view.py — el ticket del WebSocket (módulos 76, 86 y 88)
from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from notificaciones.infrastructure.api.v1.serializers.ticket_ws_serializer import TicketWsSerializer
from notificaciones.infrastructure.websocket.middleware import DURACION_TICKET, crear_ticket


class TicketWebSocketView(APIView):
    """Ticket de un solo uso para abrir el WebSocket: el JWT nunca viaja en la URL."""

    @extend_schema(request=None, responses={201: TicketWsSerializer})
    def post(self, request, *args, **kwargs):
        datos = {
            "ticket": crear_ticket(request.user),
            "caduca_en": DURACION_TICKET,
            # Módulo 86: con el frontend en Vercel, el socket va directo a la API (Vercel no reenvía WebSockets).
            # La URL la pone el backend de cada entorno: el mismo frontend vale para staging y producción.
            "url": settings.WS_URL or None,
        }
        return Response(datos, status=status.HTTP_201_CREATED)
```

```python
# notificaciones/infrastructure/api/v1/serializers/ticket_ws_serializer.py (módulos 76, 86 y 88)
from rest_framework import serializers


class TicketWsSerializer(serializers.Serializer):
    ticket = serializers.CharField()
    caduca_en = serializers.IntegerField(help_text="Segundos")
    url = serializers.CharField(
        allow_null=True, help_text="Dónde abrir el WebSocket (módulo 86). null: en el mismo host que la página"
    )
```

En Angular, el tipo sale del esquema OpenAPI regenerado (`npm run api:tipos`, módulo 80), y la URL, de una función pura que se puede probar:

```typescript
// frontend/src/app/core/tiempo-real/tiempo-real.ts (extracto)
/**
 * Dónde abrir el socket (módulo 86). En producción y staging la página está en Vercel, que no reenvía
 * WebSockets: el backend de cada entorno dice su URL pública en el ticket. Sin ella (desarrollo, E2E),
 * el mismo host que la página, que el proxy de `ng serve` lleva a Django.
 */
export function urlWebSocket(
  { ticket, url }: TicketWs,
  pagina: Pick<Location, 'protocol' | 'host'>,
) {
  const base =
    url ?? `${pagina.protocol === 'https:' ? 'wss' : 'ws'}://${pagina.host}/ws/notificaciones/`;
  return `${base}?ticket=${encodeURIComponent(ticket)}`;
}
```

```typescript
// frontend/src/app/core/tiempo-real/tiempo-real.ts (extracto: el ticket y el socket)
  private readonly conexion$: Observable<MensajeWs> = defer(() => {
    this._estado.set('conectando');
    return this.http.post<TicketWs>(`${this.api}/notificaciones/ws-ticket/`, null);
  }).pipe(
    switchMap((respuesta) => {
      const cerrado = new Subject<void>();
      const socket = webSocket<MensajeWs | { accion: 'ping' }>({
        url: urlWebSocket(respuesta, location),
```

```typescript
// frontend/src/app/core/tiempo-real/tiempo-real.spec.ts
import { urlWebSocket } from './tiempo-real';

/** Módulo 86: el socket se abre donde diga el backend (la API), no donde esté la página (Vercel). */
describe('urlWebSocket', () => {
  const vercel = { protocol: 'https:', host: 'gastos.tudominio.com' };

  it('usa la URL pública que manda el backend en el ticket', () => {
    const url = urlWebSocket(
      { ticket: 'abc', caduca_en: 30, url: 'wss://api.gastos.tudominio.com/ws/notificaciones/' },
      vercel,
    );
    expect(url).toBe('wss://api.gastos.tudominio.com/ws/notificaciones/?ticket=abc');
  });

  it('sin URL en el ticket, el mismo host que la página (desarrollo y E2E)', () => {
    expect(urlWebSocket({ ticket: 'abc', caduca_en: 30, url: null }, vercel)).toBe(
      'wss://gastos.tudominio.com/ws/notificaciones/?ticket=abc',
    );
    expect(
      urlWebSocket(
        { ticket: 'abc', caduca_en: 30, url: null },
        { protocol: 'http:', host: 'localhost:4200' },
      ),
    ).toBe('ws://localhost:4200/ws/notificaciones/?ticket=abc');
  });

  it('el ticket va codificado en la query', () => {
    expect(urlWebSocket({ ticket: 'a+b/c=', caduca_en: 30, url: null }, vercel)).toContain(
      '?ticket=a%2Bb%2Fc%3D',
    );
  });
});
```

En desarrollo y en los E2E (módulo 82) `WS_URL` está vacía: `url` es `null` y el socket va al mismo host que la página, que `ng serve` reenvía a Django como siempre (los 10 E2E siguen en verde).

### Qué *Origin* puede abrirlo

`AllowedHostsOriginValidator` (módulo 76) compara el *Origin* con `ALLOWED_HOSTS`, que ahora es `api.gastos.tudominio.com`. Pero el *Origin* es la **web**: `https://gastos.tudominio.com`, o una preview. Hay que decir cuáles valen.

La lista vive en `core` y no en `notificaciones` porque la usan dos apps: el WebSocket y el *refresh* y el *logout* de la *cookie* (§5, `DesdeLaWeb`). Un *adapter* de `usuarios` no puede importar los de `notificaciones` (lo prohíbe import-linter), y los dos importan de `core`:

```python
# core/infrastructure/security/origenes.py — qué páginas son de Gastos (módulo 86)
"""Con el frontend en Vercel, la página vive en https://gastos.tudominio.com (o en una preview) y la API en
https://api.gastos.tudominio.com: el Origin ya no coincide con ALLOWED_HOSTS (el host de la API). Lo usan el
WebSocket (notificaciones/infrastructure/websocket/origenes.py) y el refresh y el logout de la cookie
(usuarios/infrastructure/api/permissions/desde_la_web.py). Se permite:

- WS_ORIGENES: orígenes exactos (la web de producción o la de staging);
- las previews de UN proyecto y UN equipo de Vercel, con el formato de sus URLs generadas
  (<proyecto>-<9 letras o cifras>-<equipo>.vercel.app). Nunca "*.vercel.app": cualquiera puede publicar ahí.

Sin nada configurado (desarrollo, E2E, tests), lo de siempre: el host del Origin tiene que estar en
ALLOWED_HOSTS. Los ajustes se leen en cada llamada (no al importar): override_settings funciona.
"""

import re
from urllib.parse import ParseResult

from channels.security.websocket import OriginValidator
from django.conf import settings


def patron_previews() -> re.Pattern | None:
    proyecto, equipo = settings.VERCEL_PREVIEW_PROYECTO, settings.VERCEL_PREVIEW_EQUIPO
    if not (proyecto and equipo):
        return None
    # re.escape: un "." sin escapar en el nombre aceptaría cualquier carácter
    return re.compile(rf"https://{re.escape(proyecto)}-[a-z0-9]{{9}}-{re.escape(equipo)}\.vercel\.app")


def origen_permitido(origen: str) -> bool:
    origen = origen.lower().rstrip("/")
    if origen in (o.lower().rstrip("/") for o in settings.WS_ORIGENES):
        return True
    patron = patron_previews()
    return bool(patron and patron.fullmatch(origen))  # fullmatch: ni prefijos ni sufijos de más


def es_de_gastos(origen: ParseResult) -> bool:
    """¿Viene de una página de Gastos? `origen`, el Origin (o un Referer) ya con urlparse."""
    if settings.WS_ORIGENES or patron_previews():
        return origen_permitido(f"{origen.scheme}://{origen.netloc}")
    # Sin configurar: como AllowedHostsOriginValidator (el patrón de Channels, con su "." de subdominios)
    return OriginValidator(None, settings.ALLOWED_HOSTS).validate_origin(origen)
```

```python
# notificaciones/infrastructure/websocket/origenes.py — qué páginas pueden abrir el WebSocket (módulos 86 y 88)
"""El OriginValidator de Channels con la lista de páginas de Gastos (core/infrastructure/security/origenes.py): la
web de producción o de staging y sus previews de Vercel, o, sin configurar, el host del Origin en ALLOWED_HOSTS."""

from channels.security.websocket import OriginValidator

from core.infrastructure.security.origenes import es_de_gastos


class ValidadorOrigen(OriginValidator):
    def __init__(self, application):
        super().__init__(application, allowed_origins=[])

    def valid_origin(self, parsed_origin):
        return parsed_origin is not None and es_de_gastos(parsed_origin)  # sin cabecera Origin: no es un navegador
```

```python
# backend/config/asgi.py
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django_asgi_app = get_asgi_application()  # ⚠️ ANTES de importar consumers (carga las apps, módulo 25)

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from notificaciones.infrastructure.websocket.middleware import TicketAuthMiddleware  # noqa: E402
from notificaciones.infrastructure.websocket.origenes import ValidadorOrigen  # noqa: E402
from notificaciones.infrastructure.websocket.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        # Módulo 86: los orígenes de Vercel (producción, staging y las previews de ESTE proyecto), no ALLOWED_HOSTS
        "websocket": ValidadorOrigen(TicketAuthMiddleware(URLRouter(websocket_urlpatterns))),
    }
)
```

- **Producción**: `WS_ORIGENES=https://gastos.tudominio.com`. Una lista fija: gracias al dominio propio.
- ***Staging***: su web **y las previews**, que tienen URLs con un *hash* aleatorio. Según la documentación de Vercel, las de un *commit* son `<proyecto>-<9 letras o cifras>-<equipo>.vercel.app`. El patrón se construye con el proyecto y el equipo (`VERCEL_PREVIEW_PROYECTO`, `VERCEL_PREVIEW_EQUIPO`), con `re.escape` y `fullmatch`.
- **¿Por qué no `*.vercel.app`?** Porque cualquiera puede publicar ahí en un minuto. Y tampoco vale cualquier forma de URL de Vercel: la de rama (`<proyecto>-git-<rama>-<equipo>`) admite guiones en la rama, y un equipo llamado `x-davids-projects` produciría `gastos-git-main-x-davids-projects.vercel.app`, que **encaja** en un patrón ingenuo. Con el *hash* de 9 caracteres sin guiones, no (hay un test para cada uno). La URL que el *workflow* comenta en el PR es la única del despliegue, la que imprime `vercel deploy` (compruébalo en tu primera preview: §13, paso 9).
- **¿Es grave aceptar un *Origin* de más?** Aquí, menos que en otras apps: el socket se abre con un **ticket** que solo se consigue con el JWT (módulo 76), no con una *cookie*, así que una página ajena no puede secuestrarlo (*cross-site WebSocket hijacking*). El *Origin* es una segunda barrera (*defense in depth*), y por eso se hace bien.

```python
# backend/notificaciones/tests/infrastructure/websocket/test_origenes.py
"""Módulo 86: el WebSocket con el frontend en Vercel (otro origen que la API)."""

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import override_settings

from config.asgi import application
from conftest import UsuarioFactory
from core.infrastructure.security.origenes import origen_permitido
from notificaciones.infrastructure.websocket.middleware import crear_ticket

PRODUCCION = "https://gastos.tudominio.com"
STAGING = "https://staging.gastos.tudominio.com"
VERCEL = override_settings(
    WS_ORIGENES=[PRODUCCION, STAGING], VERCEL_PREVIEW_PROYECTO="gastos", VERCEL_PREVIEW_EQUIPO="davids-projects"
)


@VERCEL
@pytest.mark.parametrize(
    "origen",
    [
        PRODUCCION,
        STAGING,
        "https://GASTOS.tudominio.com",  # el host no distingue mayúsculas
        "https://gastos-a1b2c3d4e-davids-projects.vercel.app",  # una preview de este proyecto
    ],
)
def test_origenes_permitidos(origen):
    assert origen_permitido(origen)


@VERCEL
@pytest.mark.parametrize(
    "origen",
    [
        "http://gastos.tudominio.com",  # sin TLS
        "https://gastos.tudominio.com:8443",  # otro puerto
        "https://gastos.tudominio.com.evil.example",  # un dominio que EMPIEZA igual
        "https://otro-a1b2c3d4e-davids-projects.vercel.app",  # otro proyecto del mismo equipo
        "https://gastos-a1b2c3d4e-otro-equipo.vercel.app",  # el mismo nombre de proyecto en otro equipo
        "https://gastos-a1b2c3d4e-x-davids-projects.vercel.app",  # un equipo "x-davids-projects"
        "https://gastos-a1b2c3d4e-davids-projects.vercel.app.evil.example",  # sufijo de más
        "https://gastos-a1b2c3d4ef-davids-projects.vercel.app",  # 10 caracteres: no es un hash de Vercel
        "https://gastos-a1b2c3d4e-davids-projectsXvercel.app",  # el "." de ".vercel.app", escapado
        "https://api.gastos.tudominio.com",  # la propia API: ya no es un origen de la app
    ],
)
def test_origenes_rechazados(origen):
    assert not origen_permitido(origen)


@override_settings(WS_ORIGENES=[], VERCEL_PREVIEW_PROYECTO="", VERCEL_PREVIEW_EQUIPO="")
def test_sin_configurar_no_hay_patron_de_previews():
    assert not origen_permitido("https://gastos-a1b2c3d4e-davids-projects.vercel.app")


async def _conectar(origen: bytes | None):
    usuario = await sync_to_async(UsuarioFactory)()
    ticket = await sync_to_async(crear_ticket)(usuario)
    cabeceras = [(b"origin", origen)] if origen else []
    ws = WebsocketCommunicator(application, f"/ws/notificaciones/?ticket={ticket}", headers=cabeceras)
    conectado, _ = await ws.connect()
    if conectado:
        assert (await ws.receive_json_from())["tipo"] == "conectado"
        await ws.disconnect()
    return conectado


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_el_websocket_acepta_vercel_y_rechaza_lo_demas():
    with VERCEL:
        assert await _conectar(PRODUCCION.encode())
        assert await _conectar(b"https://gastos-a1b2c3d4e-davids-projects.vercel.app")
        assert not await _conectar(b"https://gastos-a1b2c3d4e-otro-equipo.vercel.app")
        assert not await _conectar(b"http://testserver")  # configurado: ALLOWED_HOSTS ya no cuenta
        assert not await _conectar(None)  # sin Origin
    assert await _conectar(b"http://testserver")  # sin configurar: como antes (desarrollo, E2E)


@pytest.mark.django_db
def test_el_ticket_dice_donde_conectar(cliente, settings):
    c = cliente(UsuarioFactory())
    assert c.post("/api/v1/notificaciones/ws-ticket/").data["url"] is None  # desarrollo: el mismo host
    settings.WS_URL = "wss://api.gastos.tudominio.com/ws/notificaciones/"
    assert c.post("/api/v1/notificaciones/ws-ticket/").data["url"] == settings.WS_URL
```

> 🔎 **Contrapruebas**: con el `\.vercel\.app` sin escapar (un `.` que acepta cualquier carácter), falla `gastos-a1b2c3d4e-davids-projectsXvercel.app`; con el `AllowedHostsOriginValidator` de antes, falla `test_el_websocket_acepta_vercel_y_rechaza_lo_demas`. El validador lee los ajustes **en cada conexión** (no al importar `asgi.py`): por eso `override_settings` funciona en los tests.

---

## 7. Dos entornos en la EC2, y sus datos en Aurora

### Quién llama a quién en un despliegue

Tres *scripts* de nombre parecido, cada uno en un sitio y con sus credenciales. Se ejecutan en este orden, y el texto los explica al revés (del que hace el trabajo al que lo dispara): `desplegar.sh` aquí, `desplegar-desde-ssm.sh` en §8 y `desplegar-por-ssm.sh` en §10.

```text
Despliegue desde el CI (staging.yml, produccion.yml)

  GitHub Actions (rol OIDC)        S3 (despliegues)               SSM               EC2 (/opt/gastos/<entorno>)
  desplegar-por-ssm.sh
    1. el paquete ───────────────▶ <entorno>/paquetes/<v>.tar
       (VERSION, compose, infra/,
        entornos/<entorno>.env)
    2. send-command ─────────────────────────────────────────────▶ Run Command ───▶ baja el paquete y lo abre
                                                                                    desplegar-desde-ssm.sh
                                                                                      configuración del paquete
                                                                                      + secretos de SSM → .env
                                                                                    desplegar.sh
                                                                                      Caddy, migrate, up, salud
    3. si fue bien ──────────────▶ <entorno>/actual.tar

Máquina nueva (terraform apply con encendida = true)

                                   <entorno>/actual.tar ─────────────────────────▶ arranque.sh.tftpl (user data)
                                                                                    desplegar-desde-ssm.sh → desplegar.sh
```

| *Script* | Dónde se ejecuta | Con qué credenciales | Dónde se explica |
|---|---|---|---|
| `desplegar-por-ssm.sh` | En el *runner* de GitHub Actions | Las del rol `gastos-despliegue` (OIDC, una hora) | §10 |
| `desplegar-desde-ssm.sh` | En la EC2, en el directorio del entorno | Las del rol de la máquina (lee SSM) | §8 |
| `desplegar.sh` | En la EC2, en el mismo directorio | Ninguna propia: Docker y el `.env` (los *containers* usan el rol de la máquina para Aurora y S3) | §7, abajo |

El **paquete** es lo que hay en cada directorio de entorno: los archivos del despliegue, la configuración de **su** entorno y un archivo `VERSION`, sin un solo secreto. Si la máquina está apagada, el paso 2 no ocurre: el CI deja el paquete como `actual.tar` y lo levanta la siguiente máquina.

### Un directorio por entorno

```
/opt/gastos/
├── produccion/   compose.prod.yaml, compose.edge.yaml, infra/, VERSION, .env (generado), .version-actual
├── staging/      lo mismo, con SU .env
└── edge/         compose.edge.yaml y caddy/Caddyfile: lo copia ahí el desplegar.sh de cualquiera de los dos
```

Cada entorno tiene **su copia** de `compose.prod.yaml`: la de producción es la de la última versión de producción, y un cambio en el *compose* que aún está en *staging* no afecta a producción. Lo que hay en cada directorio llega en el **paquete** del despliegue (el del apartado anterior): los archivos del árbol y la configuración de su entorno, sin un solo secreto. El `.env` de cada directorio dice qué entorno es:

```bash
# infra/entornos/produccion.env — la configuración NO secreta de producción (módulo 86), en claro y revisable.
# Los secretos: cifrados en infra/secretos/produccion.env (SOPS) y subidos a SSM con infra/aws/subir-secretos.sh. En
# la EC2, infra/aws/desplegar-desde-ssm.sh junta los dos en /opt/gastos/produccion/.env: nadie edita ese .env a mano.

# ── El entorno ──
ENTORNO=produccion
COMPOSE_PROJECT_NAME=gastos # sus contenedores y volúmenes (de paso: los datos están en Aurora y S3)
COMPOSE_FILE=compose.prod.yaml # "docker compose …" en el directorio del entorno, sin -f
GHCR_OWNER=tu-usuario-de-github
ACME_EMAIL=tu@email.com

# ── Nombres públicos (dominio propio en Hostinger: gastos.tudominio.com → Vercel, api.… → la Elastic IP de la EC2) ──
API_HOST=api.gastos.tudominio.com
FRONTEND_URL=https://gastos.tudominio.com
DJANGO_ALLOWED_HOSTS=api.gastos.tudominio.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.tudominio.com
WS_URL=wss://api.gastos.tudominio.com/ws/notificaciones/
WS_ORIGENES=https://gastos.tudominio.com

# ── Django ──
DJANGO_SETTINGS_MODULE=config.settings.prod
SECURE_HSTS_SECONDS=3600
# Las métricas del sistema (un COUNT por minuto) solo desde Beat: su servicio pone METRICAS_GLOBALES=true
METRICAS_GLOBALES=false
LOG_FORMAT=json

# ── AWS (módulo 86): Aurora con IAM (sin contraseña), S3 con el rol de la EC2 ──
AWS_REGION=eu-west-1
DB_IAM=true
DB_HOST=gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com # terraform output aurora_endpoint
DATABASE_URL=postgres://gastos@gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com:5432/gastos
ESTADISTICAS_DB_USUARIO=estadisticas # y su base de datos, que se llama igual
# ── Redis y RabbitMQ (en la red privada del entorno) ──
REDIS_URL=redis://redis:6379/1
REDIS_CHANNELS_URL=redis://redis:6379/2
CELERY_RESULT_BACKEND=redis://redis:6379/0
RABBITMQ_USER=gastos

# ── Archivos: S3, un bucket por entorno (terraform output buckets_archivos). Sin claves: el rol de la EC2 ──
S3_BUCKET=gastos-archivos-produccion-ID_DE_CUENTA

# ── Correo (Resend, desde el subdominio de envío gastos.tudominio.com: módulo 86) e IA ──
DEFAULT_FROM_EMAIL='"Gastos" <avisos@gastos.tudominio.com>'
SMTP_HOST=smtp.resend.com
SMTP_PORT=587
SMTP_USER=resend
IA_MODELO=gemini-3.8-flash

# ── Eventos (módulo 85) ──
KAFKA_BOOTSTRAP_SERVERS=kafka:9092

# ── OpenTelemetry → Grafana Cloud (módulo 84) ──
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318
OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=produccion
GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-prod-eu-west-2.grafana.net/otlp
GRAFANA_CLOUD_INSTANCE_ID=
GRAFANA_TRAZA_URL=
```

*Staging* es igual salvo los nombres y lo propio de *staging*. `diff infra/entornos/produccion.env infra/entornos/staging.env`, sin la cabecera de comentarios:

```text
2,3c2,3
< ENTORNO=produccion
< COMPOSE_PROJECT_NAME=gastos # sus contenedores y volúmenes (de paso: los datos están en Aurora y S3)
---
> ENTORNO=staging
> COMPOSE_PROJECT_NAME=gastos-staging # otro proyecto: sus propios contenedores, volúmenes y red
9,14c9,14
< API_HOST=api.gastos.tudominio.com
< FRONTEND_URL=https://gastos.tudominio.com
< DJANGO_ALLOWED_HOSTS=api.gastos.tudominio.com
< DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.tudominio.com
< WS_URL=wss://api.gastos.tudominio.com/ws/notificaciones/
< WS_ORIGENES=https://gastos.tudominio.com
---
> API_HOST=api.staging.gastos.tudominio.com
> FRONTEND_URL=https://staging.gastos.tudominio.com
> DJANGO_ALLOWED_HOSTS=api.staging.gastos.tudominio.com
> DJANGO_CSRF_TRUSTED_ORIGINS=https://staging.gastos.tudominio.com
> WS_URL=wss://api.staging.gastos.tudominio.com/ws/notificaciones/
> WS_ORIGENES=https://staging.gastos.tudominio.com
27,28c27,28
< DATABASE_URL=postgres://gastos@gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com:5432/gastos
< ESTADISTICAS_DB_USUARIO=estadisticas # y su base de datos, que se llama igual
---
> DATABASE_URL=postgres://gastos_staging@gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com:5432/gastos_staging
> ESTADISTICAS_DB_USUARIO=estadisticas_staging # y su base de datos, que se llama igual
36c36
< S3_BUCKET=gastos-archivos-produccion-ID_DE_CUENTA
---
> S3_BUCKET=gastos-archivos-staging-ID_DE_CUENTA
39c39
< DEFAULT_FROM_EMAIL='"Gastos" <avisos@gastos.tudominio.com>'
---
> DEFAULT_FROM_EMAIL='"Gastos (staging)" <avisos@gastos.tudominio.com>'
51c51
< OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=produccion
---
> OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=staging
54a55,61
> 
> # ── Solo en staging (módulo 86) ──
> # Las previews de Vercel (una por pull request) usan esta API: el WebSocket acepta las de ESTE proyecto y equipo
> VERCEL_PREVIEW_PROYECTO=gastos
> VERCEL_PREVIEW_EQUIPO=tu-equipo-de-vercel
> # Menos memoria que producción (medido en el módulo 86)
> KAFKA_HEAP_OPTS="-Xms256m -Xmx256m"
```

- **`COMPOSE_PROJECT_NAME`** da nombre a todo lo que queda en la máquina: `gastos-staging-web-1`, `gastos-staging_kafkadata`, la red `gastos-staging_default`…
- **`COMPOSE_FILE`**: dentro del directorio del entorno, `docker compose ps` (sin `-f`) ya sabe qué archivo usar. El *runbook* lo aprovecha (`alias dc='docker compose'`).
- **`DATABASE_URL` sin contraseña**: el usuario (`gastos` o `gastos_staging`) y su base de datos. `DB_IAM=true` hace que `prod.py` use el *backend* `core.infrastructure.database.aurora_iam`, que pide a AWS un *token* de IAM para cada conexión nueva (y lo pone como contraseña) y la abre con TLS verificado (§7, más abajo).
- **Un *bucket* por entorno**, sin claves: el rol de la máquina puede leer y escribir los dos *buckets*, pero cada entorno solo conoce el suyo (`S3_BUCKET`). Los nombres salen de `terraform output` (§9).
- **`OTEL_RESOURCE_ATTRIBUTES`**: en Grafana (módulo 84) separas producción de *staging* por `deployment.environment.name`.

### `compose.prod.yaml`: lo que cambia

```yaml
# compose.prod.yaml (extracto: el principio)
# compose.prod.yaml — un ENTORNO de Gastos en la EC2 (módulos 64, 83 y 86)
# Módulo 86: el mismo archivo para producción y staging. Cada uno en su directorio (/opt/gastos/produccion,
# /opt/gastos/staging) con su .env, que da el nombre del proyecto: contenedores, volúmenes y red propios.
# La base de datos no está aquí: es Aurora (fuera de la máquina, con IAM). Lo que queda en la máquina es de paso
# (Redis, RabbitMQ, Kafka): se puede destruir y crear otra sin perder datos.
# La puerta (Caddy, puertos 80/443) ya no está aquí: es compartida, compose.edge.yaml.
name: ${COMPOSE_PROJECT_NAME:?Falta COMPOSE_PROJECT_NAME en .env (gastos o gastos-staging)}
```

```yaml
# compose.prod.yaml (extracto: el servicio de estadísticas, también con IAM)
x-estadisticas: &estadisticas
  image: ghcr.io/${GHCR_OWNER}/gastos-estadisticas:${VERSION:-latest}
  restart: unless-stopped
  environment: &estadisticas-entorno
    DATABASE_URL: postgresql+psycopg://${ESTADISTICAS_DB_USUARIO}@${DB_HOST}:5432/${ESTADISTICAS_DB_USUARIO}
    DB_IAM: "true" # módulo 86: un token de IAM por conexión, con el rol de la EC2
    AWS_REGION: ${AWS_REGION}
    KAFKA_BOOTSTRAP_SERVERS: kafka:9092
    JWT_PUBLIC_KEY: ${JWT_PUBLIC_KEY} # la pública de Django: con ella comprueba sus tokens
    PUBLICAR_DOCS: "false" # sin /estadisticas/docs ni openapi.json en producción (Django tampoco publica el suyo)
    OTEL_ENABLED: ${OTEL_ENABLED:-false}
    OTEL_EXPORTER_OTLP_ENDPOINT: http://collector:4318
    OTEL_RESOURCE_ATTRIBUTES: ${OTEL_RESOURCE_ATTRIBUTES:-}
```

```yaml
# compose.prod.yaml (extracto: estadisticas-api)
  estadisticas-api:
    <<: *estadisticas
    environment:
      <<: *estadisticas-entorno
      OTEL_SERVICE_NAME: estadisticas-api
    expose: ["8000"]
    networks:
      default:
      edge:
        aliases: ["estadisticas-${ENTORNO}"]
    depends_on:
      estadisticas-migrate: { condition: service_completed_successfully }
    deploy:
      resources:
        limits: { memory: 256m }
```

```yaml
# compose.prod.yaml (extracto: la red compartida)
networks:
  edge: # módulo 86: la red compartida con Caddy (la crea desplegar.sh). Solo web y estadisticas-api están en ella
    name: gastos-edge
    external: true
```

- **`name: ${COMPOSE_PROJECT_NAME:?…}`**: sin `.env`, el *compose* no arranca (mejor que arrancar con un nombre por defecto que podría ser el de producción).
- **Sin `db`** (ni su *volume* `pgdata`): la base de datos está en Aurora. Lo que queda en la máquina se puede perder sin perder datos, y por eso la máquina se puede destruir (§2.10).
- **El servicio de estadísticas** (FastAPI y SQLAlchemy, módulo 85) entra igual: su propio usuario y su base de datos, y un *listener* `do_connect` de SQLAlchemy que pone el *token* en cada conexión nueva (abajo).
- **La red `gastos-edge`** es *external*: la crea `desplegar.sh`, y la comparten Caddy y las `web` y `estadisticas-api` de los dos entornos. **Solo** esas: `redis`, `kafka`… siguen en la red privada de su proyecto.
- **Los *aliases*** (`web-produccion`, `web-staging`): en la red compartida, el nombre `web` sería ambiguo (hay dos). Caddy usa el *alias*.
- **El servicio `proxy` desaparece** (y su *volume* con certificados): ahora es `compose.edge.yaml`.

En el servicio de estadísticas, el *token* lo pone SQLAlchemy. Dos ajustes nuevos (con `boto3` y `certifi` en sus dependencias, `uv add boto3 certifi`):

```python
# estadisticas/estadisticas/ajustes.py (extracto)
    # Módulo 86: Aurora no tiene contraseñas. Con db_iam, DATABASE_URL va sin ella y cada conexión lleva un token de
    # IAM firmado con el rol de la EC2 (y TLS verificado)
    db_iam: bool = False
    aws_region: str = "eu-west-1"
```

Y los motores, al final de `bd.py`:

```python
# estadisticas/estadisticas/bd.py (extracto: los motores, módulos 85 y 86)
from functools import cache, lru_cache

import boto3
import certifi
from sqlalchemy import Engine, create_engine, event  # (y los tipos de columna de las tablas, como en el 85)
from sqlalchemy.ext import asyncio as sqlalchemy_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session, sessionmaker  # (y DeclarativeBase, Mapped, mapped_column)

from .ajustes import Ajustes, ajustes

# … las tablas, como en el módulo 85 …


@cache
def _cliente_rds(region: str):
    return boto3.client("rds", region_name=region)


def _opciones_tls() -> dict:
    """El gateway de Aurora presenta certificados de las Amazon Root CA, que vienen en el bundle de certifi."""
    return {"sslmode": "verify-full", "sslrootcert": certifi.where()}


def _opciones_de_conexion(a: Ajustes) -> dict:
    # Módulo 86: con Aurora, TLS verificado y un token de IAM por conexión. connect_timeout: si Aurora estaba en
    # pausa (scale-to-zero), la primera conexión espera a que despierte
    return {**_opciones_tls(), "connect_timeout": 10} if a.db_iam else {}


def _con_token_de_iam(engine: Engine, a: Ajustes) -> None:
    """Antes de CADA conexión nueva del pool, un token de IAM como contraseña. El token sirve 15 minutos para abrir una
    conexión: en la URL caducaría, y desde entonces cada conexión nueva fallaría. Los eventos son del motor síncrono:
    en el asíncrono, de su `sync_engine`, el que lleva dentro."""

    @event.listens_for(engine, "do_connect")
    def con_token_de_iam(dialect, conn_rec, cargs, cparams):
        cparams["password"] = _cliente_rds(a.aws_region).generate_db_auth_token(
            DBHostname=cparams["host"], Port=int(cparams.get("port", 5432)), DBUsername=cparams["user"]
        )


# ── El motor SÍNCRONO: el consumidor, reconstruir y Alembic (procesos sin event loop) ──
def crear_motor(a: Ajustes) -> Engine:
    # pool_pre_ping: si PostgreSQL se ha reiniciado, la conexión rota se descarta en vez de dar un error
    engine = create_engine(a.database_url, pool_pre_ping=True, pool_size=5, connect_args=_opciones_de_conexion(a))
    if a.db_iam:
        _con_token_de_iam(engine, a)
    return engine


@lru_cache
def motor() -> Engine:
    return crear_motor(ajustes())


def sesion() -> Session:
    return sessionmaker(motor(), expire_on_commit=False)()


# ── El motor ASÍNCRONO: la API ──
def crear_motor_asincrono(a: Ajustes | None = None) -> AsyncEngine:
    """Uno por proceso de la API, creado en su lifespan (api.py) y cerrado al parar. La misma DATABASE_URL: con
    create_async_engine, `postgresql+psycopg` elige solo la variante asíncrona de psycopg 3."""
    a = a or ajustes()
    # Por el módulo y no `from … import create_async_engine`: con OpenTelemetry activo, su instrumentor ha envuelto
    # sqlalchemy.ext.asyncio.create_async_engine, y así cada motor nuevo sale con un span por consulta (telemetria.py)
    engine = sqlalchemy_asyncio.create_async_engine(
        a.database_url, pool_pre_ping=True, pool_size=5, connect_args=_opciones_de_conexion(a)
    )
    if a.db_iam:
        _con_token_de_iam(engine.sync_engine, a)
    return engine


def fabrica_de_sesiones(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """expire_on_commit=False: tras un commit, los objetos cargados se siguen pudiendo leer. Con True, el siguiente
    acceso a un atributo iría a la base de datos sin `await`, y en una AsyncSession eso es un MissingGreenlet."""
    return async_sessionmaker(engine, expire_on_commit=False)
```

- **`do_connect`** se dispara antes de **cada** conexión nueva del *pool*: el *token* vale 15 minutos para abrir una conexión, así que no puede ir en la `DATABASE_URL` (caducaría, y desde entonces toda conexión nueva fallaría). Alembic usa el mismo `motor()`, así que las migraciones también entran con IAM.
- **TLS `verify-full`** con el *bundle* de `certifi`: el *gateway* de Aurora presenta certificados de las Amazon Root CA. Y `connect_timeout`, porque si Aurora estaba en pausa (escala a cero) la primera conexión espera a que despierte.
- **Los dos motores, con el mismo *token***: el síncrono (el *consumer*, `reconstruir` y Alembic) y el asíncrono de la API. Los eventos de SQLAlchemy son del motor síncrono, así que en el asíncrono el *listener* va en `engine.sync_engine`, el motor síncrono que lleva dentro. `crear_motor_asincrono()` acepta unos ajustes por el mismo motivo que `crear_motor(a)`: para probarlo con `db_iam=True` sin tocar los del servicio.
- **Sin `db_iam`** (desarrollo, tests) los motores son los del módulo 85: la contraseña va en la URL.

### Crear el clúster y sus usuarios

Aurora se crea una vez, desde tu ordenador y antes del primer despliegue (§13, paso 1), con dos *scripts* de la CLI (Terraform aún no sabe crearlo: §2.8).

```bash
#!/usr/bin/env bash
# infra/aws/crear-aurora.sh — el clúster de Aurora PostgreSQL, con express configuration (módulo 86). Idempotente.
#
# Por qué un script y no Terraform: en el Free Plan Aurora solo existe con express configuration, y el provider de
# AWS aún no la tiene (hashicorp/terraform-provider-aws#47117). Terraform lo lee (data "aws_rds_cluster").
# Express configuration = sin VPC, con internet access gateway y SOLO autenticación IAM: no hay contraseña que
# filtrar, y se entra con un token de 15 minutos firmado con tus credenciales (o el rol de la EC2).
#   AWS_PROFILE=gastos infra/aws/crear-aurora.sh
set -euo pipefail
REGION="${REGION:-eu-west-1}"
CLUSTER="${CLUSTER:-gastos}"

if ! aws rds describe-db-clusters --region "$REGION" --db-cluster-identifier "$CLUSTER" >/dev/null 2>&1; then
  echo "▶ Creando $CLUSTER (unos segundos: express configuration)…"
  aws rds create-db-cluster --region "$REGION" --db-cluster-identifier "$CLUSTER" \
    --engine aurora-postgresql --with-express-configuration >/dev/null
fi
aws rds wait db-cluster-available --region "$REGION" --db-cluster-identifier "$CLUSTER"

# Scale-to-zero: 0 ACU en reposo (solo se paga el almacenamiento) y se pausa a los 5 minutos sin conexiones.
# Máximo 4: el tope del Free Plan. Copias continuas de 7 días (PITR): volver a cualquier segundo de esa semana
echo "▶ Capacidad 0-4 ACU, pausa a los 300 s, copias de 7 días"
aws rds modify-db-cluster --region "$REGION" --db-cluster-identifier "$CLUSTER" --apply-immediately \
  --serverless-v2-scaling-configuration MinCapacity=0,MaxCapacity=4,SecondsUntilAutoPause=300 \
  --backup-retention-period 7 --deletion-protection >/dev/null
aws rds wait db-cluster-available --region "$REGION" --db-cluster-identifier "$CLUSTER"
aws rds describe-db-clusters --region "$REGION" --db-cluster-identifier "$CLUSTER" \
  --query 'DBClusters[0].{endpoint:Endpoint,motor:EngineVersion,capacidad:ServerlessV2ScalingConfiguration,copias:BackupRetentionPeriod}'
echo "✅ Siguiente: infra/aws/preparar-aurora.sh (bases de datos y usuarios)"
```

```bash
#!/usr/bin/env bash
# infra/aws/preparar-aurora.sh — las bases de datos y los usuarios de Gastos en Aurora (módulos 85 y 86).
# Idempotente: se puede ejecutar otra vez. Desde tu ordenador, como el usuario administrador (postgres) con IAM.
#
# Producción y staging comparten clúster: cada uno con SU base de datos y SUS usuarios (los roles son del clúster
# entero, por eso staging lleva sufijo). Ninguno tiene contraseña: todos entran con IAM (rds_iam).
#   - gastos[_staging]: dueño de su base de datos
#   - estadisticas[_staging]: el servicio del módulo 85, dueño de SU base de datos; no puede abrir la de Django
#   AWS_PROFILE=gastos infra/aws/preparar-aurora.sh
set -euo pipefail
REGION="${REGION:-eu-west-1}"
CLUSTER="${CLUSTER:-gastos}"
HOST=$(aws rds describe-db-clusters --region "$REGION" --db-cluster-identifier "$CLUSTER" --query 'DBClusters[0].Endpoint' --output text)
export PGPASSWORD
PGPASSWORD=$(aws rds generate-db-auth-token --region "$REGION" --hostname "$HOST" --port 5432 --username postgres)
# El certificado: el internet access gateway presenta uno de las Amazon Root CA (las del sistema)
CONEXION="host=$HOST port=5432 user=postgres sslmode=verify-full sslrootcert=system"

for sufijo in "" "_staging"; do
  psql "$CONEXION dbname=postgres" -v ON_ERROR_STOP=1 -v app="gastos$sufijo" -v est="estadisticas$sufijo" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'app') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'est') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'est') \gexec
SELECT format('GRANT rds_iam TO %I', :'app') \gexec
SELECT format('GRANT rds_iam TO %I', :'est') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'app', :'app') WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'app') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'est', :'est') WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'est') \gexec
-- Por defecto cualquiera puede CONECTARSE a cualquier base de datos: solo su dueño (y los roles que él dé)
SELECT format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', :'app') \gexec
SELECT format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', :'est') \gexec
SQL
  echo "✅ gastos$sufijo y estadisticas$sufijo"
done
echo "Host para infra/entornos/*.env: $HOST"
```

- **`--with-express-configuration`**: el clúster del plan gratuito, sin VPC, con su *internet access gateway* y **solo** autenticación IAM (§2.8). Se crea en segundos.
- **Escala de 0 a 4 ACU, con pausa a los 300 s** (`SecondsUntilAutoPause`): en reposo no gasta capacidad, solo almacenamiento; 4 es el techo del plan gratuito. Y `--deletion-protection`, porque las copias continuas (PITR, abajo) no sirven si se borra el clúster entero.
- **`GRANT rds_iam`**: sin este rol de PostgreSQL, Aurora rechaza el *token* aunque IAM lo permita (`PAM authentication failed`). Hacen falta los dos lados: `rds_iam` en la base de datos y `rds-db:connect` para ese usuario en el rol de IAM (`iam.tf`, §9).
- **`REVOKE CONNECT … FROM PUBLIC`**: por defecto, cualquier usuario puede conectarse a cualquier base de datos del clúster. Tras el `REVOKE`, solo su dueño: es lo que impide que el usuario de *staging* abra la base de datos de producción.
- **Idempotente**: cada `CREATE` va con su `WHERE NOT EXISTS` (y `\gexec` ejecuta la orden que sale de la consulta), así que se puede volver a ejecutar sin errores.

### Aurora: un *token* por conexión

En `prod.py`, con `DB_IAM=true`:

```python
# backend/config/settings/prod.py (extracto)
if DB_IAM:
    from core.infrastructure.database.aurora_iam.token import opciones_tls

    DATABASES["default"]["ENGINE"] = "core.infrastructure.database.aurora_iam"
    DATABASES["default"]["OPTIONS"] = {
        **DATABASES["default"].get("OPTIONS", {}),
        **opciones_tls(),
        "connect_timeout": 10,
    }
```

- **Un *backend* propio, pequeño**: hereda el de PostgreSQL de Django y solo cambia de dónde sale la contraseña. Sin *pool*, en `get_connection_params()`; con el *pool* de psycopg (la web, módulo 83), en la clase de conexión que usa el *pool*, porque el *pool* abre conexiones por su cuenta, mucho después de que Django leyera los parámetros, y un *token* caduca a los 15 minutos.
- **El *token*** lo firma boto3 (`generate_db_auth_token`) **en local**, con las credenciales del rol: no hay llamada a AWS por conexión, y no cuesta nada. Aurora comprueba la firma y que el rol tiene `rds-db:connect` para **ese** usuario.
- **TLS verificado** (`sslmode=verify-full`), con las autoridades de `certifi`. El *internet access gateway* presenta un certificado de las **Amazon Root CA**, que no están en el paquete binario de psycopg; `certifi` las trae (y es la misma lista que usa boto3).
- **`connect_timeout: 10`**: Aurora en pausa (0 ACU) tarda en despertar de cientos de milisegundos a unos segundos. La primera *request* después de una pausa espera; las siguientes, no.
- 🔎 Los tests (`core/tests/infrastructure/database/test_aurora_iam.py` y `core/tests/test_ajustes_de_produccion.py`) comprueban que cada conexión pide su *token*, con y sin *pool*, que `prod.py` no deja contraseña y que exige `verify-full`. **Con Aurora de verdad solo se puede probar en tu cuenta** (§13).

¿Cuándo se pausa? A los 5 minutos **sin conexiones**. Con la máquina encendida eso no pasa nunca (Beat consulta su planificación, `tasks-worker` (el `db_worker` de `django.tasks`) sondea sus tareas y el *relay* del *outbox* busca eventos cada pocos segundos); con la máquina destruida, sí. Es lo que buscamos: mientras practicas, la base de datos responde al momento; al terminar, deja de costar.

### La puerta: `compose.edge.yaml`

```yaml
# compose.edge.yaml — la puerta de la EC2 (módulo 86): Caddy, el ÚNICO que publica puertos 80/443, delante de
# los dos entornos. Vive en /opt/gastos/edge; cada desplegar.sh lo actualiza y registra su entorno
# (caddy/entornos/<entorno>.caddy).
name: gastos-edge
services:
  caddy:
    image: caddy:2.10-alpine
    restart: unless-stopped
    ports: ["80:80", "443:443", "443:443/udp"] # 443/udp: HTTP/3
    environment: # de edge/.env (lo escribe desplegar.sh); los sitios de cada entorno, en caddy/entornos/
      ACME_EMAIL: ${ACME_EMAIL:?Falta ACME_EMAIL}
      CADDY_GLOBAL: ${CADDY_GLOBAL:-} # vacío en la EC2; "local_certs" para ensayar en local (certificados propios)
      SECURE_HSTS_SECONDS: ${SECURE_HSTS_SECONDS:-3600} # el de Django: HSTS tiene un solo valor (módulo 83)
    volumes:
      # el DIRECTORIO, no el archivo: montar un archivo suelto ata el contenedor a su inodo, y un editor, sed -i
      # o git lo sustituyen por otro: caddy reload seguiría leyendo el viejo (comprobado en el módulo 86)
      - ./caddy:/etc/caddy:ro
      - caddydata:/data # los certificados: que sobrevivan a recrear el contenedor (límites de Let's Encrypt)
      - caddyconfig:/config
    networks: [edge]
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "3" }

networks:
  edge:
    name: gastos-edge
    external: true # la crea desplegar.sh: la comparten Caddy y la web de cada entorno

volumes:
  caddydata:
  caddyconfig:
```

> 🔎 **Montar un archivo suelto ata el contenedor a su inodo.** Con `./Caddyfile:/etc/caddy/Caddyfile`, un cambio hecho con `sed -i` seguido de `caddy reload` no surte efecto: Caddy sigue con la configuración vieja, porque `sed -i` (y la mayoría de editores, y `git checkout`) escriben un archivo **nuevo** y lo renombran, y el contenedor sigue viendo el inodo anterior (comprobado en la contraprueba de §12). Por eso se monta el **directorio** (`./caddy:/etc/caddy`): el contenedor ve siempre lo que hay. (`cp` sobre el archivo sí funciona, porque reescribe el mismo inodo, pero es demasiado frágil para depender de ello).

### `desplegar.sh`, por entorno

```bash
#!/usr/bin/env bash
# infra/desplegar.sh — se ejecuta EN el servidor, en el directorio de un entorno (módulos 66, 83 y 86):
#   cd /opt/gastos/staging    && VERSION=sha-1a2b3c4 ./infra/desplegar.sh
#   cd /opt/gastos/produccion && VERSION=v1.4.0      ./infra/desplegar.sh
# Qué entorno es lo dice su .env (ENTORNO, COMPOSE_PROJECT_NAME, API_HOST…), que acaba de montar
# infra/aws/desplegar-desde-ssm.sh con infra/entornos/<entorno>.env y los secretos de SSM.
set -euo pipefail
cd "$(dirname "$0")/.."                         # /opt/gastos/<entorno>
NUEVA="${VERSION:?Indica la versión: VERSION=v1.4.0 $0}"
# La versión viene del nombre de una tag (o del commit): solo con el formato esperado, que acaba en el .env,
# en un sed y en el nombre de la imagen
[[ $NUEVA =~ ^(v?[0-9]+\.[0-9]+\.[0-9]+|sha-[0-9a-f]{7})$ ]] || { echo "❌ Versión no válida: '$NUEVA'"; exit 1; }

# Del .env, solo lo que necesita el script (sin "source": un valor con espacios lo rompería)
valor() { grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//; s/^"(.*)"$/\1/'; }
ENTORNO=$(valor ENTORNO)
API_HOST=$(valor API_HOST)
case "$ENTORNO" in produccion | staging) ;; *) echo "❌ ENTORNO desconocido en .env: '$ENTORNO'"; exit 1 ;; esac

export VERSION="${NUEVA#v}"                     # v1.4.0 → 1.4.0 (la etiqueta de la imagen)
COMPOSE="docker compose"                        # COMPOSE_FILE y COMPOSE_PROJECT_NAME, del .env
# La puerta, con SU directorio y SU nombre: si no, se aplicarían el .env y el COMPOSE_PROJECT_NAME de este entorno
EDGE="docker compose --project-directory ../edge -p gastos-edge -f ../edge/compose.edge.yaml"
SERVICIOS="web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor"

echo "▶ $ENTORNO: desplegando $VERSION"
ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver

# ── 1. La puerta (Caddy, compartida): registrar este entorno y que esté arriba ──
docker network inspect gastos-edge >/dev/null 2>&1 || docker network create gastos-edge
mkdir -p ../edge/caddy/entornos
cp compose.edge.yaml ../edge/compose.edge.yaml
cp infra/Caddyfile ../edge/caddy/Caddyfile
# Su sitio en Caddy: un archivo por entorno, con el secreto de Vercel (solo legible por este usuario)
(
  umask 077
  # Ejercicio 4: durante una rotación valen el nuevo y el anterior (ORIGEN_SECRETO_ANTERIOR), hasta que Vercel tenga el nuevo
  SECRETO=$(valor ORIGEN_SECRETO)
  # Vacío, Caddy dejaría pasar la cabecera vacía (o un valor por defecto conocido): la API, abierta sin Vercel
  [ -n "$SECRETO" ] || { echo "❌ ORIGEN_SECRETO vacío en el .env de $ENTORNO: no se despliega" >&2; exit 1; }
  ANTERIOR_SECRETO=$(valor ORIGEN_SECRETO_ANTERIOR || true) # si no está, grep falla: con set -e, el script pararía
  printf '# Generado por desplegar.sh (%s): no lo edites\n%s {\n\timport api web-%s:8000 estadisticas-%s:8000 %s %s\n}\n' \
    "$ENTORNO" "$API_HOST" "$ENTORNO" "$ENTORNO" "$SECRETO" "${ANTERIOR_SECRETO:-$SECRETO}" > "../edge/caddy/entornos/$ENTORNO.caddy"
)
printf 'ACME_EMAIL=%s\nSECURE_HSTS_SECONDS=%s\n' "$(valor ACME_EMAIL)" "$(valor SECURE_HSTS_SECONDS)" > ../edge/.env
$EDGE up -d --quiet-pull                        # crea Caddy si no existe (no lo recrea si nada cambió)
$EDGE exec -T caddy caddy reload --config /etc/caddy/Caddyfile   # el sitio nuevo o cambiado, sin cortes

# ── 2. El entorno (módulos 83-85) ──
$COMPOSE pull --quiet
$COMPOSE up -d redis rabbitmq collector kafka  # collector: módulo 84; kafka: módulo 85. La BD es Aurora (fuera)
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
$COMPOSE run --rm topics                       # módulo 85: los topics (si ya existen, no hace nada)
$COMPOSE run --rm estadisticas-migrate         # módulo 85: migraciones de Alembic (su BD: preparar-aurora.sh)
# --no-deps: migrate ya se ejecutó. Y || : si algo no arranca, con set -e el script terminaría AQUÍ, sin
# volver atrás; quien decide es la comprobación de salud de abajo.
# shellcheck disable=SC2086
$COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"

# ── 3. ¿Responde a través de Caddy, con su certificado? ──
# --resolve: a este mismo servidor, sin depender del DNS (ni de que la máquina se alcance a sí misma por su IP pública)
echo "▶ Comprobando salud en https://$API_HOST …"
for _ in $(seq 1 30); do
  if curl -fsS --resolve "$API_HOST:443:127.0.0.1" "https://$API_HOST/health/ready/" >/dev/null; then
    echo "$VERSION" > .version-actual
    # y en .env: cualquier "docker compose …" que se lance después a mano usará ESTA versión
    sed -i "s/^VERSION=.*/VERSION=$VERSION/" .env
    grep -q '^VERSION=' .env || echo "VERSION=$VERSION" >> .env
    docker image prune -f >/dev/null
    echo "✅ $ENTORNO: $VERSION desplegada"
    exit 0
  fi
  sleep 2
done

if [[ -z $ANTERIOR ]]; then  # "latest" sería la imagen recién publicada: la misma que no responde
  echo "❌ $ENTORNO: la versión $VERSION no responde, y es el primer despliegue: no hay versión anterior. Mira los logs."
  exit 1
fi
echo "❌ $ENTORNO: la versión $VERSION no responde: volviendo a $ANTERIOR"
# shellcheck disable=SC2086
VERSION=$ANTERIOR $COMPOSE up -d --no-deps $SERVICIOS
sed -i "s/^VERSION=.*/VERSION=$ANTERIOR/" .env
exit 1
```

- **Se ejecuta en el directorio del entorno** (`cd "$(dirname "$0")/.."`), y lo que necesita del `.env` lo lee con `grep`, **sin `source`**: `KAFKA_HEAP_OPTS="-Xms256m -Xmx256m"` sin comillas haría que bash intentara ejecutar `-Xmx256m`.
- **El paso 1 registra el entorno en la puerta**: escribe su sitio, `../edge/caddy/entornos/<entorno>.caddy` (su host y su secreto, `umask 077`), copia `compose.edge.yaml` y el `Caddyfile`, y `up -d` + `caddy reload`. La puerta con su propio nombre y directorio (`--project-directory ../edge -p gastos-edge`): si no, Compose leería el `.env` del entorno y su `COMPOSE_PROJECT_NAME`, y trataría a Caddy como parte de *staging*.
- **La salud se comprueba a través de Caddy, con HTTPS y el certificado de verdad** (`--resolve` hacia `127.0.0.1`: no depende del DNS ni de que la máquina se alcance a sí misma por su IP pública). Si no responde en 60 s, vuelve a la versión anterior, como en el módulo 83.
- **La base de datos no se arranca**: es Aurora. `migrate` y `estadisticas-migrate` se conectan a ella con IAM; la base de datos del servicio de estadísticas la crea una vez `preparar-aurora.sh` (§13), no el despliegue.
- 🔎 **Si la versión no existe**, falla la descarga (`pull`, o `run --rm migrate` si la *image* no está) y el script se para **antes** de tocar nada: lo que estaba sirviendo sigue sirviendo (comprobado al pedir `v86.0.0` sin haberla etiquetado).

> 🔎 **Por qué un archivo por entorno y no variables de entorno.** La forma directa sería que cada entorno escribiera su host y su secreto en un `edge.env` y Caddy los leyera con `env_file` (`{$API_HOST_STAGING}` en el `Caddyfile`). Funciona, pero cambiar una variable obliga a Compose a **recrear** el contenedor de Caddy, y durante ese segundo **el otro entorno también** se queda sin puerta: medido sondeando *staging* cada 0,1 s mientras se desplegaba producción con un secreto nuevo, **4 fallos de 171** (`Failed to connect … port 443`). Con un archivo por entorno, basta `caddy reload`, que es *graceful* (carga la configuración nueva y la cambia sin cerrar conexiones): **0 fallos de 169** con el mismo sondeo. La regla general: lo que cambia en caliente, en configuración que se recarga; no en el entorno del proceso.

### Copias de seguridad

**Las hace Aurora, de forma continua**: `crear-aurora.sh` deja 7 días de retención, y se puede volver a **cualquier segundo** de esa semana (*point-in-time recovery*, PITR). Es mucho más que el `pg_dump` diario del módulo 83 (que perdía lo que pasara después de las 03:15), y no hay *script*, *cron* ni *bucket* de copias que mantener: `infra/backup.sh` desaparece.

Restaurar crea un clúster **nuevo**; el roto se queda como estaba, por si hay que mirar qué pasó:

```bash
aws rds restore-db-cluster-to-point-in-time --region eu-west-1 --source-db-cluster-identifier gastos \
  --db-cluster-identifier gastos-restaurado --restore-to-time 2026-10-18T03:15:00Z
```

Luego, el *endpoint* nuevo en `infra/entornos/<entorno>.env`, `aurora_cluster = "gastos-restaurado"` en `terraform.tfvars` y `terraform apply` (los permisos `rds-db:connect` van por el *resource id* del clúster, que es otro), y desplegar. Kafka y el servicio de estadísticas van **por delante** de la copia y hay que rehacerlos desde lo restaurado: los pasos están en `docs/runbook.md` (*Restaurar una copia de la base de datos*).

Lo que PITR **no** cubre: borrar el clúster entero (por eso `--deletion-protection`) y un error que se descubre a los ocho días. Para lo segundo, una instantánea manual antes de algo arriesgado (`aws rds create-db-cluster-snapshot`), que no caduca.

### Pasar del Gastos que ya tienes desplegado (módulos 83-85), sin perder datos

Los datos del Gastos que ya tienes desplegado están en dos sitios del módulo 68: la base de datos, en el PostgreSQL de su máquina, y los archivos (tickets, extractos), en el *bucket* `gastos-archivos-<cuenta>`. Los dos cambian de sitio: la base de datos va a Aurora y los archivos, al *bucket* de producción que crea Terraform, `gastos-archivos-produccion-<cuenta>`. Cuándo se hace cada parte está en §13, paso 1 bis: la base de datos, **antes** del primer `terraform apply`, porque para entonces la máquina vieja tiene que estar terminada.

```bash
# 1. En la máquina vieja (ssh ubuntu@IP_ELASTICA): parado todo lo que escribe, y la copia
cd /opt/gastos
docker compose -f compose.prod.yaml stop web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor
docker compose -f compose.prod.yaml exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' > /tmp/gastos.dump

# 2. En TU ordenador: la copia, fuera de la máquina (se va a terminar)
scp ubuntu@IP_ELASTICA:/tmp/gastos.dump ~/gastos.dump

# 3. En TU ordenador: a Aurora, con el usuario dueño de la base de datos (el token dura 15 minutos)
HOST=$(aws rds describe-db-clusters --region eu-west-1 --db-cluster-identifier gastos \
  --query 'DBClusters[0].Endpoint' --output text)
TOKEN=$(aws rds generate-db-auth-token --region eu-west-1 --hostname "$HOST" --port 5432 --username gastos)
docker run --rm -i -e PGPASSWORD="$TOKEN" postgres:17 pg_restore --no-owner --no-privileges \
  --dbname="host=$HOST port=5432 user=gastos dbname=gastos sslmode=verify-full sslrootcert=system" < ~/gastos.dump

# 4. Después del primer terraform apply (§13, paso 6): los archivos, del bucket del 68 al de producción
CUENTA=$(aws sts get-caller-identity --query Account --output text)
aws s3 sync "s3://gastos-archivos-$CUENTA" "s3://gastos-archivos-produccion-$CUENTA"
```

- **Parado todo lo que escribe**: la web y los *workers*, pero también el *relay* (marca los eventos del *outbox* como publicados) y el servicio de estadísticas (módulo 85). Desde aquí hasta la primera producción (§13, paso 11), Gastos no está en línea.
- **El *token* y el *host*, en el mismo sitio**: los dos salen de tu ordenador, con tu usuario de AWS, y `pg_restore` corre ahí en un *container* de PostgreSQL 17 (la versión que hizo el *dump*). Aurora se alcanza desde Internet con TLS (*express configuration*, §2.8).
- **`--no-owner --no-privileges`**: los dueños y permisos del PostgreSQL viejo no existen en Aurora; las tablas quedan del usuario que restaura (`gastos`), que es el dueño de la base de datos.
- **Los archivos viven en otro *bucket***: cada ticket restaurado guarda la clave de su archivo, y esa clave tiene que existir en el *bucket* de producción. Sin el paso 4, los tickets no tienen foto. `sync` copia de *bucket* a *bucket* dentro de S3 (no pasa por tu ordenador) y se puede repetir: solo copia lo que falta.
- **Antes de restaurar**, `preparar-aurora.sh` (§13, paso 1): crea las bases de datos y los usuarios a los que va la copia.
- **El servicio de estadísticas** no se copia: se reconstruye desde Kafka y la base de datos de Django (`estadisticas.reconstruir` y `publicar_estado`, como en el ejercicio 2).
- **`~/gastos.dump` son los datos de todos los hogares, en claro**: guárdalo hasta que producción funcione y luego bórralo.

Lo que queda del módulo 68 (la máquina, su rol, su *security group*, su Elastic IP, su clave SSH, los *buckets* y los secretos de GitHub) se retira en §13, paso 1 bis, casi todo con `infra/aws/retirar-68.sh`: algunos se llaman igual que lo que crea Terraform.

---

## 8. Secretos: SOPS + age, y SSM

### Las claves

```bash
brew install sops age                                   # en tu Mac
age-keygen -o ~/.config/sops/age/keys.txt               # TU clave (SOPS la busca ahí). Cópiala al gestor de contraseñas
age-keygen -o produccion.txt                            # la de producción (al gestor de contraseñas)
age-keygen -o staging.txt                               # la de staging (para quien solo edite staging)
grep 'public key' ~/.config/sops/age/keys.txt produccion.txt staging.txt   # age1… (esto sí se puede compartir)
```

Una clave age son dos líneas: la **pública** (`age1…`, para cifrar: va en `.sops.yaml`) y la **privada** (`AGE-SECRET-KEY-1…`, para descifrar: nunca en git).

```yaml
# .sops.yaml — quién puede descifrar cada archivo de infra/secretos/ (módulo 86).
# Cada entorno, con DOS destinatarios (recipients) de age: tú (tu clave, en tu Mac y en tu gestor de
# contraseñas) y la clave de ESE entorno (para quien solo deba editar ese entorno: la de staging no abre producción).
# Ni GitHub ni la EC2 tienen clave de age: los secretos llegan a SSM con infra/aws/subir-secretos.sh, y de ahí los
# lee la máquina con su rol. Tras cambiar destinatarios: sops updatekeys <archivo>.
creation_rules:
  - path_regex: infra/secretos/produccion\.env$
    age: >-
      age1TU_CLAVE_PUBLICA_PERSONAL,
      age1LA_CLAVE_PUBLICA_DE_PRODUCCION
  - path_regex: infra/secretos/staging\.env$
    age: >-
      age1TU_CLAVE_PUBLICA_PERSONAL,
      age1LA_CLAVE_PUBLICA_DE_STAGING
```

### Los archivos de secretos

```bash
# infra/secretos/plantilla.env — la lista de secretos de UN entorno (módulo 86). Sin valores: es la plantilla.
#   cp infra/secretos/plantilla.env infra/secretos/staging.env   # rellénalo (y lo mismo para produccion.env)
#   sops encrypt -i infra/secretos/staging.env                    # cifrado ANTES del primer git add
#   sops edit infra/secretos/staging.env                          # para cambiarlo después (descifra en memoria)
#   infra/aws/subir-secretos.sh staging                           # y a SSM, de donde los lee la EC2
# Sin comentarios al final de una línea con valor: SOPS los cifraría como parte del valor.
# Claves y contraseñas: python3 -c "import secrets; print(secrets.token_urlsafe(50))"
# ORIGEN_SECRETO: openssl rand -hex 32 (solo letras y cifras: va en una cabecera y en el Caddyfile)

# ── Django ──
DJANGO_SECRET_KEY=
# Al rotar la clave: la anterior aquí (separadas por comas) unos días; luego, vacío (runbook)
DJANGO_SECRET_KEY_FALLBACKS=
# Módulo 85: la clave privada que firma los JWT de la SPA. Una línea: uv run python manage.py generar_clave_jwt
JWT_PRIVATE_KEY=
# La pública, para el servicio de estadísticas (la escribe el mismo comando)
JWT_PUBLIC_KEY=

# ── RabbitMQ (la contraseña va dos veces: sola y dentro de la URL). PostgreSQL no: Aurora, con IAM (módulo 86) ──
RABBITMQ_PASSWORD=
CELERY_BROKER_URL=amqp://gastos:LA_MISMA_CONTRASEÑA@rabbitmq:5672//
# ── Servicios externos (S3, sin claves: el rol de la EC2) ──
# Las imágenes de GHCR (privadas): un token de GitHub de grano fino con SOLO "Packages: read" (módulo 86)
GHCR_TOKEN=
# Resend: una API key (re_…) con permiso "Sending access" solo para el dominio gastos.tudominio.com
SMTP_PASSWORD=
IA_API_KEY=
SENTRY_DSN=
GRAFANA_CLOUD_TOKEN=

# ── Solo staging (ejercicio 2 del módulo 86): la contraseña de TODOS los usuarios tras anonimizar ──
STAGING_PASSWORD=

# ── Vercel → Caddy: el mismo valor que la variable ORIGEN_SECRETO de Vercel para este entorno (Terraform) ──
ORIGEN_SECRETO=
# Solo mientras se rota (ejercicio 4 del 86): el valor anterior, que sigue valiendo hasta que Vercel tenga el nuevo
# ORIGEN_SECRETO_ANTERIOR=
```

```bash
cp infra/secretos/plantilla.env infra/secretos/staging.env
# rellénalo (valores nuevos: staging NO comparte secretos con producción)
sops encrypt -i infra/secretos/staging.env              # ANTES del primer git add
head -3 infra/secretos/staging.env
```

```text
DJANGO_SECRET_KEY=ENC[AES256_GCM,data:w+ADIEDIy7oGnEaC1YQlYm+P3OcvG3bofZllQpAb8SDoCZRIG6dN…,type:str]
DJANGO_SECRET_KEY_FALLBACKS=
JWT_PRIVATE_KEY=ENC[AES256_GCM,data:uXBXov1NVsGUHGs/BSgk49HYFcgKPe1J0UVfnA02R8CFwH9Bc4MF9u…,type:str]
```

- **Las claves se ven, los valores no**: en un PR, el *diff* dice "ha cambiado `SMTP_PASSWORD`". Los valores vacíos se quedan vacíos (no hay nada que cifrar).
- **`sops edit infra/secretos/staging.env`** abre el archivo descifrado en tu editor y lo vuelve a cifrar al guardar: el texto en claro no toca el disco.
- 🔎 **Comprobado con claves de prueba**: la clave de *staging* descifra `staging.env` y **no** `produccion.env` (`at least one key has to be successful, but none were`); la de producción, al revés; la tuya, las dos.
- **Sin `POSTGRES_PASSWORD` ni `DATABASE_URL` con contraseña** (Aurora con IAM), **sin `S3_ACCESS_KEY`** (el rol), **sin claves de AWS ni SSH**: la lista de secretos se acorta a lo que de verdad es de otros servicios (Resend, la IA, Sentry, Grafana) o propio de la app (las claves de Django, los JWT, el secreto de Vercel).
- 🔎 **Los comentarios al final de una línea con valor** (`SMTP_PASSWORD= # la API key…`) se cifrarían como **parte del valor**. Por eso en la plantilla van en su propia línea.
- **El *job* `infra` del CI falla si `produccion.env` o `staging.env` están en claro** (`sops filestatus`): el error más caro de este módulo es hacer *commit* de un secreto sin cifrar (está en el historial para siempre, aunque lo borres después).

### De SOPS a SSM: `subir-secretos.sh`

Desde tu ordenador, con tu clave de age y tu usuario de AWS, cada vez que cambies un secreto:

```bash
#!/usr/bin/env bash
# infra/aws/subir-secretos.sh — los secretos de un entorno, de SOPS a SSM Parameter Store (módulo 86).
#
# SOPS sigue siendo la FUENTE (cifrada y versionada en el repositorio, con su historial y sus revisiones); SSM es
# donde los LEE la EC2, con su rol de IAM. Ni GitHub ni la máquina tienen la clave de age.
# Cada línea CLAVE=valor → /gastos/<entorno>/CLAVE (SecureString, cifrado con la clave aws/ssm; nivel estándar,
# gratis). Los valores no se imprimen ni pasan por la línea de órdenes: van por la entrada estándar, en JSON.
#   AWS_PROFILE=gastos infra/aws/subir-secretos.sh staging
set -euo pipefail
ENTORNO="${1:?Uso: $0 produccion|staging}"
case "$ENTORNO" in produccion | staging) ;; *) echo "❌ Entorno desconocido: $ENTORNO"; exit 1 ;; esac
REGION="${REGION:-eu-west-1}"
cd "$(dirname "$0")/../.."

n=0
while IFS= read -r linea; do
  [[ -z $linea || $linea == \#* ]] && continue
  clave="${linea%%=*}"
  valor="${linea#*=}"
  [[ $clave =~ ^[A-Z][A-Z0-9_]*$ ]] || { echo "❌ Clave no válida: $clave"; exit 1; }
  [[ -z $valor ]] && continue # vacía: ese servicio no se usa en este entorno
  python3 -c 'import json,sys; print(json.dumps({"Name": sys.argv[1], "Value": sys.stdin.read().removesuffix("\n"), "Type": "SecureString", "Overwrite": True}))' \
    "/gastos/$ENTORNO/$clave" <<<"$valor" \
    | aws ssm put-parameter --region "$REGION" --cli-input-json file:///dev/stdin >/dev/null
  n=$((n + 1))
done < <(sops decrypt "infra/secretos/$ENTORNO.env")
echo "✅ $n secretos de $ENTORNO en /gastos/$ENTORNO/ (los valores no se han mostrado)"
```

- **Los valores no tocan la línea de órdenes**: `aws ssm put-parameter --value …` dejaría el secreto en el historial del *shell* y en la lista de procesos (`ps`). Van en un JSON por la entrada estándar (`--cli-input-json file:///dev/stdin`), y el JSON lo construye Python con el valor que lee de **su** entrada estándar.
- **Las claves se validan** (`^[A-Z][A-Z0-9_]*$`) porque acaban en una ruta de SSM y, en la máquina, en una línea de `.env`.
- **Los vacíos no se suben**: un servicio sin configurar en un entorno (Apple en *staging*, por ejemplo) se queda sin parámetro, y la app lo trata como ausente.
- **Un secreto que se borra de SOPS no se borra de SSM** (el *script* solo escribe). Para retirarlo: `aws ssm delete-parameter --name /gastos/<entorno>/<CLAVE>`.

### De SSM al `.env` de la máquina: `desplegar-desde-ssm.sh`

En la EC2, en el directorio del entorno, como parte de cada despliegue (§10) y del arranque de una máquina nueva:

```bash
#!/usr/bin/env bash
# infra/aws/desplegar-desde-ssm.sh — EN la EC2, en el directorio de un entorno (módulo 86):
#   cd /opt/gastos/staging && ./infra/aws/desplegar-desde-ssm.sh staging
# Lo llaman el CI (por SSM Run Command, tras dejar aquí el paquete) y el arranque de una máquina nueva. Monta el
# .env con la configuración del paquete (infra/entornos/<entorno>.env) y los secretos de SSM, que lee con el rol de
# la máquina, y despliega la versión que trae el paquete (el archivo VERSION).
set -euo pipefail
ENTORNO="${1:?Uso: $0 produccion|staging}"
case "$ENTORNO" in produccion | staging) ;; *) echo "❌ Entorno desconocido: $ENTORNO"; exit 1 ;; esac
cd "$(dirname "$0")/../.."                      # /opt/gastos/<entorno>
REGION="${REGION:-$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $(curl -fsS -m 2 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)" http://169.254.169.254/latest/meta-data/placement/region)}"

umask 077
{
  cat "infra/entornos/$ENTORNO.env"
  echo
  echo "# ── Secretos: de SSM (/gastos/$ENTORNO/), al desplegar ──"
  aws ssm get-parameters-by-path --region "$REGION" --path "/gastos/$ENTORNO/" --with-decryption --recursive \
    --query 'Parameters[].[Name,Value]' --output text \
    | while IFS=$'\t' read -r nombre valor; do printf '%s=%s\n' "${nombre##*/}" "$valor"; done
} > .env.nuevo
mv .env.nuevo .env
# Las imágenes son privadas: un token de GitHub de SOLO lectura (read:packages), de SSM como los demás. La máquina
# es nueva a menudo: el login no puede ser un paso a mano
TOKEN=$(grep -E '^GHCR_TOKEN=' .env | tail -n 1 | cut -d= -f2- || true)
if [[ -n $TOKEN ]]; then
  printf '%s' "$TOKEN" | docker login ghcr.io -u "$(grep -E '^GHCR_OWNER=' .env | cut -d= -f2 | cut -d' ' -f1)" --password-stdin >/dev/null
fi
VERSION=$(cat VERSION) ./infra/desplegar.sh
```

- **`umask 077` y `mv`**: el `.env` nace legible solo por `ubuntu`, y se escribe en `.env.nuevo` y se renombra: si algo falla a medias, el `.env` anterior sigue entero.
- **La región, del IMDS** (con IMDSv2: el `PUT` del *token* y el `GET` con él, como en el laboratorio del módulo 68). La máquina no necesita configuración para saber dónde está.
- **El rol solo puede leer `/gastos/produccion/*` y `/gastos/staging/*`** (`iam.tf`, §9). Los dos, porque los dos entornos viven en la misma máquina (el aviso ⚠️ de §13, paso 7).
- **El *login* en GHCR** se hace aquí, con un *token* de GitHub de **solo lectura** (`Packages: read`) que también está en SSM: la máquina es nueva a menudo (§2.10), y el *login* no puede ser un paso a mano.

Nadie edita el `.env` del servidor: cambiar un secreto es un PR (`sops edit`), `subir-secretos.sh` y un despliegue.

---

## 9. Terraform: la máquina, Vercel y el DNS como código

### Terraform en seis palabras

Terraform lee archivos `.tf` (en HCL, su lenguaje de configuración), los compara con lo que apuntó la última vez en su estado (*state*, §2.7) y crea, cambia o borra lo necesario para que la cuenta quede como dicen los archivos. Con estas palabras se lee todo lo que sigue:

| Palabra | Qué es | Ejemplo de este módulo |
|---|---|---|
| *provider* | El *plugin* que habla con la API de un servicio | `aws`, `vercel`, `hostinger` (`versions.tf`) |
| `resource` | Algo que Terraform **crea** y mantiene | `resource "aws_eip" "gastos"`: la Elastic IP |
| `data` | Algo que ya existe y Terraform solo **lee** | `data "aws_rds_cluster" "gastos"`: Aurora, creada con la CLI (§2.8) |
| `variable` / `locals` / `output` | Lo que entra (de `terraform.tfvars`), nombres intermedios y lo que sale | `var.encendida`, `local.entornos`, `output "ip"` |
| `plan` | Compara el código con el *state* y dice qué cambiaría, sin tocar nada | `will be created`, `must be replaced`, `will be destroyed` |
| `apply` | Ejecuta ese plan y apunta el resultado en el *state* | — |

- **`count` y `for_each` hacen copias.** `count = var.encendida ? 1 : 0` crea cero o una (así existe la máquina solo cuando la usas); `for_each = local.entornos` crea una por entorno, y cada una se nombra con su clave: `aws_s3_bucket.archivos["staging"]`.
- **Una referencia ordena.** `value = aws_eip.gastos.public_ip` (en `outputs.tf`, y lo mismo en los registros `A` de `dns.tf`) le dice a Terraform que primero va la IP y luego lo que la usa. No hay que escribir el orden.
- **Tres piezas más que verás**: `lifecycle { prevent_destroy = true }` (un `plan` que borraría ese recurso falla, en vez de borrarlo), `templatefile()` (un archivo con huecos que Terraform rellena: el `arranque.sh.tftpl`) y los bloques `dynamic` (un bloque repetido con `for_each` dentro de un recurso, en `s3.tf`).

### Los archivos

```
infra/terraform/
├── versions.tf            Terraform, providers y el backend del estado (S3)
├── variables.tf           lo que cambia de una cuenta a otra
├── locals.tf              nombres que se repiten (entornos, usuarios de la base de datos)
├── ec2.tf                 la máquina (bajo demanda), su cortafuegos y la Elastic IP
├── arranque.sh.tftpl      lo que hace la máquina al crearse
├── iam.tf                 el rol de la máquina
├── s3.tf                  los archivos de cada entorno y los paquetes de despliegue
├── github.tf              el acceso de GitHub Actions (OIDC) y su rol
├── aurora.tf              Aurora, solo leída (§2.8)
├── vercel.tf              proyecto, dominios y variables por entorno
├── dns.tf                 los cuatro registros en Hostinger
├── correo.tf              los del correo (§11)
├── outputs.tf
└── tests/plan.tftest.hcl  terraform test, sin credenciales
```

```hcl
# infra/terraform/versions.tf — Terraform y sus providers (módulo 86)
terraform {
  required_version = ">= 1.11" # 1.10: ephemeral; 1.11: atributos write-only

  required_providers {
    aws       = { source = "hashicorp/aws", version = "~> 6.73" }
    vercel    = { source = "vercel/vercel", version = "~> 5.24" }
    hostinger = { source = "hostinger/hostinger", version = "~> 0.1.7" } # 0.x: versión fija, revisa antes de subir
  }

  # El estado, en S3 con bloqueo NATIVO (use_lockfile, Terraform 1.10+): dos "apply" a la vez no se pisan, sin una
  # tabla de DynamoDB. Configuración parcial: bucket y región en estado.s3.hcl
  # (terraform init -backend-config=estado.s3.hcl). El bucket lo crea infra/aws/crear-estado.sh, una vez.
  backend "s3" {
    key          = "gastos/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region # las credenciales: las de tu usuario (aws configure sso) o, en GitHub, las del rol OIDC
  default_tags {
    tags = { proyecto = "gastos", gestionado = "terraform" } # para filtrar en la factura
  }
}

provider "vercel" {
  team = var.vercel_equipo # el token, en VERCEL_API_TOKEN
}

provider "hostinger" {} # el token, en HOSTINGER_API_TOKEN (hPanel → API)
```

```hcl
# infra/terraform/variables.tf (módulo 86). Los valores, en terraform.tfvars (plantilla: terraform.tfvars.example)

# ── AWS ──
variable "region" {
  type    = string
  default = "eu-west-1" # Irlanda
}
variable "encendida" {
  type        = bool
  default     = false
  description = "La EC2 existe (true) o no (false). Al terminar de practicar: false y apply. Aurora se pausa sola."
}
variable "tipo_instancia" {
  type        = string
  default     = "m7i-flex.large" # 2 vCPU, 8 GB: el stack completo. Del Free Plan (se paga con créditos)
  description = "Elegibles en el Free Plan: t3.micro, t3.small, t4g.micro, t4g.small, c7i-flex.large, m7i-flex.large"
}
variable "disco_gb" {
  type    = number
  default = 30 # imágenes de Docker y volúmenes de Redis, RabbitMQ y Kafka (los datos, en Aurora y S3)
}
variable "aurora_cluster" {
  type        = string
  default     = "gastos"
  description = "El identificador del clúster que crea infra/aws/crear-aurora.sh (Terraform aún no sabe crearlo en el Free Plan)"
}

# ── Nombres ──
variable "dominio" {
  type        = string
  description = "Tu dominio en Hostinger, p. ej. tudominio.com. Se crean gastos., staging.gastos., api.gastos. y api.staging.gastos."
}
variable "github_repo" {
  type        = string
  description = "usuario/repositorio en GitHub: el rol de despliegue solo se lo da a sus environments, y Vercel asigna staging a su rama main"
}

# ── Vercel ──
variable "vercel_equipo" {
  type        = string
  description = "Slug de tu equipo (scope) de Vercel: el que aparece en sus URLs, p. ej. davids-projects"
}
# Los secretos de Vercel → Caddy: los mismos valores que ORIGEN_SECRETO en infra/secretos/<entorno>.env.
# ephemeral + value_wo: Terraform los envía a Vercel pero NO los guarda ni en el estado ni en el plan.
#   export TF_VAR_origen_secreto_produccion=$(sops decrypt --extract '["ORIGEN_SECRETO"]' ../secretos/produccion.env)
variable "origen_secreto_produccion" {
  type      = string
  sensitive = true
  ephemeral = true
}
variable "origen_secreto_staging" {
  type      = string
  sensitive = true
  ephemeral = true
}
variable "version_secretos" {
  type        = number
  default     = 1
  description = "Súbelo (2, 3…) al rotar los secretos: los atributos write-only no se comparan, solo se reenvían si cambia esto"
}
```

- **`ephemeral = true`** (Terraform 1.10+): el valor existe mientras dura el comando, no se guarda en el plan ni en el estado. Solo se puede usar donde Terraform sabe que tampoco se guarda: un atributo ***write-only*** (`value_wo`, Terraform 1.11+), como el de la variable de Vercel.
- **El secreto sale de SOPS**, no de un `terraform.tfvars`: una sola fuente de verdad. El de Vercel y el de Caddy son el mismo valor (`ORIGEN_SECRETO` de cada `infra/secretos/<entorno>.env`).

- **Las credenciales de AWS no están en ningún archivo**: el *provider* usa las de tu sesión (`aws configure sso` y `AWS_PROFILE`), que son temporales. En GitHub no se ejecuta Terraform: solo `terraform test`, que no necesita credenciales.
- **`default_tags`**: todo lo que crea Terraform lleva `proyecto = gastos`. Así se filtra en la factura.

### AWS: la máquina, su rol, S3, GitHub y Aurora

```hcl
# infra/terraform/locals.tf — nombres que se repiten (módulo 86)
data "aws_caller_identity" "yo" {}

locals {
  cuenta   = data.aws_caller_identity.yo.account_id
  entornos = toset(["produccion", "staging"])
  # El sufijo de cada entorno en los nombres de PostgreSQL: los roles son del clúster entero, y staging y producción
  # comparten clúster (cada uno con su base de datos)
  sufijo_bd = { produccion = "", staging = "_staging" }
  # Los usuarios de la base de datos que puede usar la EC2 (rds-db:connect). Sin contraseña: token de IAM
  usuarios_bd = flatten([for e in local.entornos : [
    "gastos${local.sufijo_bd[e]}", "estadisticas${local.sufijo_bd[e]}",
  ]])
}
```

```hcl
# infra/terraform/ec2.tf — la máquina, BAJO DEMANDA (módulo 86): existe solo con encendida = true
#
# Lo que vive en ella es de paso (Redis, RabbitMQ, Kafka, los .env): los datos están en Aurora y en S3. Destruirla
# no pierde nada, y al crearla otra vez se levanta sola con la última versión desplegada de cada entorno
# (arranque.sh.tftpl). La IP es una Elastic IP que NO se destruye: el DNS no cambia nunca.

# La red por defecto de la región: subredes públicas, sin NAT Gateway (que cuesta ~35 $/mes aunque no se use)
data "aws_vpc" "defecto" {
  default = true
}

# La última Ubuntu 24.04 de Canonical (amd64, como m7i-flex), publicada en SSM: sin buscar AMIs a mano
data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

# El cortafuegos: solo Caddy. Ni el 22: se entra con Session Manager (sin claves SSH que guardar ni puerto abierto)
resource "aws_security_group" "gastos" {
  name        = "gastos"
  description = "Caddy: HTTP (certificados), HTTPS y HTTP/3. Sin SSH: Session Manager"
  vpc_id      = data.aws_vpc.defecto.id
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = { http = ["tcp", 80], https = ["tcp", 443], http3 = ["udp", 443] }
  security_group_id = aws_security_group.gastos.id
  description       = each.key
  ip_protocol       = each.value[0]
  from_port         = each.value[1]
  to_port           = each.value[1]
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "todo" {
  security_group_id = aws_security_group.gastos.id
  description       = "Salida: imagenes, Aurora (gateway), S3, SQS, IA, correo"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_instance" "gastos" {
  count                  = var.encendida ? 1 : 0
  ami                    = data.aws_ssm_parameter.ubuntu.value
  instance_type          = var.tipo_instancia
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  vpc_security_group_ids = [aws_security_group.gastos.id]
  user_data = templatefile("${path.module}/arranque.sh.tftpl", {
    region      = var.region
    despliegues = aws_s3_bucket.despliegues.bucket
  })
  user_data_replace_on_change = true # un arranque distinto es una máquina nueva: es de paso

  metadata_options {
    http_tokens                 = "required" # IMDSv2: un SSRF en la app no puede leer las credenciales del rol
    http_put_response_hop_limit = 2          # 2: los contenedores (un salto más) sí llegan al rol de la máquina
  }

  root_block_device {
    volume_size           = var.disco_gb
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true # nada que conservar: los datos están en Aurora y en S3
  }

  tags = { Name = "gastos" }
}

# La IP fija: se reserva una vez y se asocia a la máquina que haya. Una IPv4 pública cuesta ~3,6 $/mes, asociada o
# no; a cambio, api.gastos y api.staging.gastos apuntan siempre al mismo sitio
resource "aws_eip" "gastos" {
  domain = "vpc"
  tags   = { Name = "gastos" }
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_eip_association" "gastos" {
  count         = var.encendida ? 1 : 0
  instance_id   = aws_instance.gastos[0].id
  allocation_id = aws_eip.gastos.id
}
```

```bash
#!/usr/bin/env bash
# infra/terraform/arranque.sh.tftpl — el user_data de la EC2 (módulo 86): se ejecuta UNA vez, al crearla.
# Prepara Docker y, si ya hubo despliegues, levanta la última versión de cada entorno: encender la máquina basta.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update && apt-get -y upgrade
apt-get install -y ca-certificates curl unattended-upgrades
curl -fsSL https://get.docker.com | sh
usermod -aG docker ubuntu
snap install aws-cli --classic # el agente de SSM ya viene en la AMI de Ubuntu (Session Manager y Run Command)

fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
mkdir -p /opt/gastos/produccion /opt/gastos/staging /opt/gastos/edge
chown -R ubuntu:ubuntu /opt/gastos

# La última versión desplegada de cada entorno (la deja ahí el CI): con el rol de la máquina, sin claves
for entorno in produccion staging; do
  if aws s3 cp "s3://${despliegues}/$entorno/actual.tar" "/tmp/$entorno.tar" --region "${region}"; then
    tar -xf "/tmp/$entorno.tar" -C "/opt/gastos/$entorno" && chown -R ubuntu:ubuntu "/opt/gastos/$entorno"
    sudo -u ubuntu -i bash -c "cd /opt/gastos/$entorno && ./infra/aws/desplegar-desde-ssm.sh $entorno" \
      || echo "No se pudo levantar $entorno: el siguiente despliegue del CI lo intentará otra vez"
  fi
done
```

- **`count = var.encendida ? 1 : 0`**: la máquina y la asociación de la IP existen solo con `encendida = true`. Con `false`, `apply` las destruye; la Elastic IP, el rol y los *buckets* se quedan.
- **Sin SSH en el *security group***: ni el 22. Se entra con **Session Manager** (`terraform output consola`), y el CI despliega con **Run Command**. Los dos usan el agente de SSM, que viene en la AMI de Ubuntu y **sale** hacia AWS (no abre ningún *port*): lo autoriza la política gestionada `AmazonSSMManagedInstanceCore` del rol.
- **`metadata_options`**: IMDSv2 obligatorio y *hop limit* 2, como en el módulo 68 (el laboratorio de la SSRF).
- **La red por defecto** de la región: *subnets* públicas, sin NAT (*Network Address Translation*) Gateway (unos 35 $ al mes aunque no pase nada por él). La máquina tiene IP pública, pero su cortafuegos solo deja entrar a Caddy.
- **`user_data_replace_on_change`**: un `arranque.sh` distinto es una máquina nueva. Con una máquina desechable, es lo correcto: no hay que preocuparse por "la máquina que se preparó con el *script* viejo".
- **La AMI, de un parámetro de SSM**: Canonical publica ahí la última Ubuntu 24.04. Cada máquina nueva sale con la más reciente (con sus parches), y como la máquina es desechable, no hay que fijarla para que un `apply` no la recree.
- **`arranque.sh.tftpl`** prepara Docker, la *swap* y los directorios, y levanta **la última versión desplegada de cada entorno** con el paquete que dejó el CI en S3 (`actual.tar`) y el mismo `desplegar-desde-ssm.sh` que usa el despliegue normal. Si falla (por ejemplo, Aurora tarda en despertar), no rompe el arranque: el siguiente despliegue lo intenta otra vez.

```hcl
# infra/terraform/iam.tf — el rol de la EC2 (módulo 86): lo justo, recurso a recurso y sin "*"
#
# Las dos apps (producción y staging) viven en la misma máquina: su rol puede lo de las dos. Aislarlas del todo
# pediría una máquina (y un rol) por entorno: el doble de coste. Lo que sí queda separado: los buckets, los
# parámetros de SSM y los usuarios de la base de datos de cada entorno.

data "aws_iam_policy_document" "ec2_asume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ec2" {
  name               = "gastos-ec2"
  assume_role_policy = data.aws_iam_policy_document.ec2_asume.json
}

# Session Manager (la consola sin SSH) y Run Command (los despliegues del CI): la política gestionada de AWS
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "ec2" {
  statement {
    sid       = "ArchivosDeLosHogares"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [for b in aws_s3_bucket.archivos : "${b.arn}/*"]
  }
  statement {
    sid       = "ListarArchivos" # django-storages comprueba si un nombre existe antes de guardar
    actions   = ["s3:ListBucket"]
    resources = [for b in aws_s3_bucket.archivos : b.arn]
  }
  statement {
    sid       = "LeerDespliegues" # lo que arranque.sh necesita para levantar la última versión
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.despliegues.arn}/*"]
  }
  statement {
    sid     = "SecretosDeSusEntornos" # SecureString con la clave aws/ssm: no hace falta permiso de KMS aparte
    actions = ["ssm:GetParametersByPath", "ssm:GetParameters"]
    resources = flatten([for e in local.entornos : [
      "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${e}",
      "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${e}/*",
    ]])
  }
  statement {
    sid     = "EntrarEnAurora" # un token de IAM por conexión, para cada usuario de la base de datos
    actions = ["rds-db:connect"]
    resources = [
      for u in local.usuarios_bd : "arn:aws:rds-db:${var.region}:${local.cuenta}:dbuser:${data.aws_rds_cluster.gastos.cluster_resource_id}/${u}"
    ]
  }
}

resource "aws_iam_role_policy" "ec2" {
  name   = "gastos-ec2"
  role   = aws_iam_role.ec2.id
  policy = data.aws_iam_policy_document.ec2.json
}

resource "aws_iam_instance_profile" "ec2" {
  name = "gastos-ec2"
  role = aws_iam_role.ec2.name
}
```

- **Recurso a recurso, sin `*`**: los *buckets* de archivos (`s3:GetObject`, `PutObject`, `DeleteObject`, y `ListBucket` porque `django-storages` comprueba si un nombre existe), **leer** los paquetes de despliegue (no escribirlos), leer **sus** parámetros de SSM y `rds-db:connect` **usuario a usuario**.
- **`rds-db:connect`** es la acción que autoriza a pedir un *token* de IAM para un usuario de la base de datos: `…:dbuser:<resource id del clúster>/<usuario>`. El *resource id* sale del `data "aws_rds_cluster"` (`aurora.tf`).
- **Un rol para los dos entornos**: la máquina es una, y su rol puede lo de las dos. Lo que separa los entornos son los nombres (sus *buckets*, sus rutas de SSM, sus usuarios), no los permisos. Lo decimos claro en §13 (paso 7).

```hcl
# infra/terraform/s3.tf — los archivos de los hogares y los paquetes de despliegue (módulos 68 y 86)
resource "aws_s3_bucket" "archivos" {
  for_each = local.entornos
  bucket   = "gastos-archivos-${each.key}-${local.cuenta}" # los nombres son globales: con el ID de la cuenta
  lifecycle {
    prevent_destroy = true # aquí están los tickets y los extractos de los hogares
  }
}

resource "aws_s3_bucket" "despliegues" {
  bucket        = "gastos-despliegues-${local.cuenta}"
  force_destroy = true # paquetes que el CI vuelve a generar: nada que conservar
}

# Todo privado: los tickets y los extractos se descargan con URLs firmadas que caducan en 5 minutos
resource "aws_s3_bucket_public_access_block" "todos" {
  for_each                = merge({ for e, b in aws_s3_bucket.archivos : e => b.id }, { despliegues = aws_s3_bucket.despliegues.id })
  bucket                  = each.value
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "archivos" {
  for_each = aws_s3_bucket.archivos
  bucket   = each.value.id
  versioning_configuration {
    status = "Enabled" # un borrado o una sobrescritura por error se deshacen (30 días: abajo)
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "archivos" {
  for_each = aws_s3_bucket.archivos
  bucket   = each.value.id
  rule {
    id     = "versiones-antiguas"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30 # y no para siempre: lo que se borra tiene que acabar borrado
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "despliegues" {
  bucket = aws_s3_bucket.despliegues.id
  dynamic "rule" {
    for_each = local.entornos
    content {
      id     = "paquetes-viejos-${rule.value}"
      status = "Enabled"
      filter {
        prefix = "${rule.value}/paquetes/" # <entorno>/actual.tar no caduca: es lo que levanta una máquina nueva
      }
      expiration {
        days = 30
      }
    }
  }
}
```

- **`prevent_destroy` en los *buckets* de archivos**: los tickets y los extractos de los hogares. Un `terraform destroy` se para con un error en vez de borrarlos.
- **Versiones durante 30 días**: un borrado o una sobrescritura por error se deshacen. Después, se borran de verdad: cuando alguien borra sus datos, también tienen que desaparecer de las versiones antiguas.
- **El *bucket* de despliegues**: los paquetes de cada versión caducan a los 30 días; `<entorno>/actual.tar` no, porque es lo que levanta una máquina nueva. `force_destroy`: todo lo que hay ahí lo vuelve a generar el CI.

```hcl
# infra/terraform/github.tf — GitHub Actions entra en AWS con OIDC: sin claves de larga duración (módulo 86)
#
# El workflow pide a GitHub un token firmado que dice "soy el repo X, en el environment Y" y lo cambia en STS por
# credenciales que duran una hora. Ni AWS_ACCESS_KEY_ID en los secretos de GitHub, ni nada que rotar.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github_asume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      # Solo los jobs de ESTE repo que corren en un environment (con sus reglas de protección), no cualquier rama
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [for e in local.entornos : "repo:${var.github_repo}:environment:${e}"]
    }
  }
}

resource "aws_iam_role" "despliegue" {
  name                 = "gastos-despliegue"
  assume_role_policy   = data.aws_iam_policy_document.github_asume.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "despliegue" {
  statement {
    sid       = "SubirElPaquete"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.despliegues.arn}/*"]
  }
  statement {
    sid       = "DesplegarEnLaMaquina" # Run Command, solo en la máquina con la etiqueta Name=gastos
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ec2:${var.region}:${local.cuenta}:instance/*"]
    condition {
      test     = "StringEquals"
      variable = "ssm:resourceTag/Name"
      values   = ["gastos"]
    }
  }
  statement {
    sid       = "SoloEseDocumento"
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ssm:${var.region}::document/AWS-RunShellScript"]
  }
  statement {
    # Estas acciones no admiten permisos por recurso en IAM: o "*" o nada (lo dice la referencia de cada servicio).
    # Solo leen: qué máquina hay y cómo fue el comando
    sid       = "SinPermisosPorRecurso"
    actions   = ["ec2:DescribeInstances", "ssm:GetCommandInvocation"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "despliegue" {
  name   = "gastos-despliegue"
  role   = aws_iam_role.despliegue.id
  policy = data.aws_iam_policy_document.despliegue.json
}
```

- **El proveedor OIDC de GitHub** se registra una vez por cuenta. El rol `gastos-despliegue` solo se lo da a *tokens* con `aud = sts.amazonaws.com` y `sub = repo:<tu repo>:environment:staging` (o `produccion`). Un *workflow* de otra rama sin *environment*, un *fork* o un repositorio de otro **no** pueden asumirlo. Y como `produccion` exige tu aprobación (§10), nadie consigue credenciales de producción sin que apruebes el *job*.
- **Lo que puede el rol**: subir el paquete (no leer nada de S3), mandar `AWS-RunShellScript` solo a la máquina con la etiqueta `Name=gastos`. Las dos acciones que AWS no deja limitar por recurso (`ec2:DescribeInstances`, `ssm:GetCommandInvocation`) solo leen, y lo dice el comentario.
- **¿Puede el rol leer los secretos?** No: no tiene `ssm:GetParameter*`. Puede pedir a la máquina que despliegue, y la máquina los lee con **su** rol. Un *workflow* comprometido no ve ni un secreto.

```hcl
# infra/terraform/aurora.tf — Aurora PostgreSQL Serverless v2 (módulo 86), solo para LEERLA
#
# En una cuenta del Free Plan, Aurora solo existe con "express configuration" (máx. 4 ACU y 1 GB por clúster, sin
# VPC, internet access gateway y solo autenticación IAM), y el provider de AWS todavía no sabe crearla así (issue
# hashicorp/terraform-provider-aws#47117). La crea y la ajusta infra/aws/crear-aurora.sh (scale-to-zero: 0-4 ACU,
# pausa a los 5 min); las bases de datos y los usuarios, infra/aws/preparar-aurora.sh. Terraform solo necesita
# saber dónde está: el endpoint (para los .env) y su resource id (para los permisos rds-db:connect).
data "aws_rds_cluster" "gastos" {
  cluster_identifier = var.aurora_cluster
}
```

Los módulos 86b y 86c añaden `tickets.tf` (la cola y la Lambda que leen los tickets) y `costes.tf` (el presupuesto, las alertas y el freno de gasto), y lo que cada uno necesita en estos archivos.

### Vercel: proyecto, dominios y variables

```hcl
# infra/terraform/vercel.tf — el proyecto de Vercel, sus dominios y sus variables (módulo 86)
# Los despliegues NO los hace Terraform: los hace GitHub Actions con la CLI (preview.yml, staging.yml y produccion.yml).

resource "vercel_project" "gastos" {
  name           = "gastos"
  root_directory = "frontend" # el framework y los comandos, en frontend/vercel.json (una sola fuente)
  # Conectado al repositorio solo para que el dominio de staging pueda ir "a la rama main". Vercel no despliega
  # nada por su cuenta: vercel.json lleva git.deploymentEnabled = false. Quien despliega es GitHub Actions.
  git_repository = {
    type = "github"
    repo = var.github_repo
  }
  git_comments = {
    on_commit       = false
    on_pull_request = false # el enlace de la preview lo comenta el workflow
  }
  # Las previews y staging, solo para quien tenga sesión en tu equipo de Vercel; producción, pública
  vercel_authentication = {
    deployment_type = "standard_protection_new"
  }
  enable_preview_feedback = false # la barra de Vercel en las previews: su script lo bloquearía nuestra CSP
}

# ── Dominios ──
resource "vercel_project_domain" "produccion" {
  project_id = vercel_project.gastos.id
  domain     = "gastos.${var.dominio}"
}

# Con rama: un dominio SIN rama se asigna solo a cada despliegue de PRODUCCIÓN. Además, el workflow lo
# asigna explícitamente (vercel alias set) a cada despliegue de staging.
resource "vercel_project_domain" "staging" {
  project_id = vercel_project.gastos.id
  domain     = "staging.gastos.${var.dominio}"
  git_branch = "main"
}

# Qué CNAME pide Vercel para cada subdominio (uno propio por proyecto: xxxx.vercel-dns-0xx.com)
data "vercel_domain_config" "produccion" {
  domain             = vercel_project_domain.produccion.domain
  project_id_or_name = vercel_project.gastos.id
}

data "vercel_domain_config" "staging" {
  domain             = vercel_project_domain.staging.domain
  project_id_or_name = vercel_project.gastos.id
}

# ── Variables de entorno: las lee vercel.json EN CADA PETICIÓN (routes → "env") ──
# Producción habla con la API de producción; las previews (y staging, que es una preview), con la de staging.
resource "vercel_project_environment_variable" "api_produccion" {
  project_id = vercel_project.gastos.id
  key        = "API_ORIGEN"
  value      = "https://api.gastos.${var.dominio}"
  target     = ["production"]
  sensitive  = false
}

resource "vercel_project_environment_variable" "api_staging" {
  project_id = vercel_project.gastos.id
  key        = "API_ORIGEN"
  value      = "https://api.staging.gastos.${var.dominio}"
  target     = ["preview"]
  sensitive  = false
}

resource "vercel_project_environment_variable" "secreto_produccion" {
  project_id       = vercel_project.gastos.id
  key              = "ORIGEN_SECRETO"
  value_wo         = var.origen_secreto_produccion # write-only: ni en el estado ni en el plan
  value_wo_version = var.version_secretos
  target           = ["production"]
  sensitive        = true # ni la API ni el panel de Vercel lo vuelven a mostrar
}

resource "vercel_project_environment_variable" "secreto_staging" {
  project_id       = vercel_project.gastos.id
  key              = "ORIGEN_SECRETO"
  value_wo         = var.origen_secreto_staging
  value_wo_version = var.version_secretos
  target           = ["preview"]
  sensitive        = true
}
```

- **Sin `framework` en Terraform**: lo dice `vercel.json`. 🔎 Además, con `framework = "angular"`, `terraform validate` necesita red: el *provider* descarga la lista de *frameworks* de `api-frameworks.zeit.sh` para validar el valor (sin acceso, `Unable to retrieve Vercel frameworks`). Una sola fuente y un `validate` que funciona sin red.
- **El dominio de *staging*, con `git_branch = "main"`**: la documentación de `vercel alias` lo explica: un dominio del proyecto **sin rama** se asigna solo a **cada despliegue de producción**. Con rama, no; y el *workflow* se lo asigna explícitamente a cada despliegue de *staging* (`vercel alias set`).
- **`data "vercel_domain_config"`** da el `CNAME` recomendado para cada subdominio: el que se escribe en Hostinger (`dns.tf`).
- **Las previews y *staging*, protegidas** (`vercel_authentication`): para verlas hay que tener sesión en tu equipo de Vercel. Producción, pública.
- **La barra de Vercel (*Vercel Toolbar*) desactivada en las previews**: carga un *script* de otro dominio que nuestra CSP bloquearía (y llenaría la consola de errores).

### Hostinger: los registros

```hcl
# infra/terraform/dns.tf — los cuatro registros en el DNS de Hostinger (módulo 86)
# Solo se crean nombres NUEVOS bajo gastos.: el provider reemplaza, como mucho, los registros con el MISMO nombre
# y tipo. La raíz (@), www, el correo (MX) y lo demás de tudominio.com no se tocan.
# El dominio tiene que usar los nameservers de Hostinger; si no, crea estos registros donde esté su DNS.

locals {
  ip_maquina = aws_eip.gastos.public_ip # la Elastic IP: la misma aunque la máquina se destruya y se cree otra
}

resource "hostinger_dns_record" "front_produccion" {
  zone  = var.dominio
  name  = "gastos"
  type  = "CNAME"
  value = trimsuffix(data.vercel_domain_config.produccion.recommended_cname, ".")
  ttl   = 3600
}

resource "hostinger_dns_record" "front_staging" {
  zone  = var.dominio
  name  = "staging.gastos"
  type  = "CNAME"
  value = trimsuffix(data.vercel_domain_config.staging.recommended_cname, ".")
  ttl   = 3600
}

resource "hostinger_dns_record" "api_produccion" {
  zone  = var.dominio
  name  = "api.gastos"
  type  = "A"
  value = local.ip_maquina
  ttl   = 3600
}

resource "hostinger_dns_record" "api_staging" {
  zone  = var.dominio
  name  = "api.staging.gastos"
  type  = "A"
  value = local.ip_maquina
  ttl   = 3600
}
```

```hcl
# infra/terraform/outputs.tf (módulo 86)
output "ip" {
  description = "La Elastic IP (registros A de api.gastos y api.staging.gastos): no cambia aunque la máquina sí"
  value       = aws_eip.gastos.public_ip
}

output "consola" {
  description = "Entrar en la máquina, sin SSH (plugin de Session Manager del AWS CLI)"
  value       = var.encendida ? "aws ssm start-session --region ${var.region} --target ${aws_instance.gastos[0].id}" : "apagada (encendida = false)"
}

output "aurora_endpoint" {
  description = "Para DATABASE_URL en infra/entornos/*.env"
  value       = data.aws_rds_cluster.gastos.endpoint
}

output "buckets_archivos" {
  description = "Para S3_BUCKET en infra/entornos/*.env"
  value       = { for e, b in aws_s3_bucket.archivos : e => b.bucket }
}

output "github" {
  description = "Para GitHub (variables del repo): AWS_ROL_DESPLIEGUE y AWS_BUCKET_DESPLIEGUES"
  value = {
    AWS_ROL_DESPLIEGUE     = aws_iam_role.despliegue.arn
    AWS_BUCKET_DESPLIEGUES = aws_s3_bucket.despliegues.bucket
  }
}

output "vercel_project_id" {
  description = "Para GitHub: variable VERCEL_PROJECT_ID"
  value       = vercel_project.gastos.id
}

output "vercel_team_id" {
  description = "Para GitHub: variable VERCEL_ORG_ID"
  value       = vercel_project.gastos.team_id
}

output "urls" {
  value = {
    produccion = "https://gastos.${var.dominio}  →  https://api.gastos.${var.dominio}"
    staging    = "https://staging.gastos.${var.dominio}  →  https://api.staging.gastos.${var.dominio}"
  }
}
```

### El estado

```hcl
# infra/terraform/estado.s3.hcl.example — dónde guardar el estado de Terraform (módulo 86). Cópialo a estado.s3.hcl
# y: terraform init -backend-config=estado.s3.hcl
# El bucket lo crea UNA vez infra/aws/crear-estado.sh (el estado no puede guardarse en algo que él mismo crea):
# privado, cifrado y con versionado (un estado roto se recupera de la versión anterior).
bucket = "gastos-tfstate-ID_DE_TU_CUENTA" # los nombres de bucket son globales: con tu ID de cuenta, no choca
region = "eu-west-1"
```

```text
# infra/terraform/.gitignore
.terraform/
*.tfstate
*.tfstate.*
terraform.tfvars
estado.s3.hcl
```

El *bucket* lo crea `infra/aws/crear-estado.sh` (§13, paso 1), una vez y con la CLI, con el nombre `gastos-tfstate-<cuenta>`: privado, cifrado y con versiones. También escribe `estado.s3.hcl`:

```bash
#!/usr/bin/env bash
# infra/aws/crear-estado.sh — el bucket del estado de Terraform, UNA vez y desde tu ordenador (módulo 86).
# El estado no puede guardarse en algo que el propio Terraform crea: este bucket va aparte. Privado, cifrado y
# con versionado (un estado roto se recupera de la versión anterior). El bloqueo lo hace Terraform (use_lockfile).
#   AWS_PROFILE=gastos infra/aws/crear-estado.sh
set -euo pipefail
REGION="${REGION:-eu-west-1}"
CUENTA=$(aws sts get-caller-identity --query Account --output text)
BUCKET="gastos-tfstate-$CUENTA"
if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "Ya existe: $BUCKET"
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" --create-bucket-configuration "LocationConstraint=$REGION"
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
printf 'bucket = "%s"\nregion = "%s"\n' "$BUCKET" "$REGION" > "$(dirname "$0")/../terraform/estado.s3.hcl"
echo "✅ $BUCKET listo. Ahora: cd infra/terraform && terraform init -backend-config=estado.s3.hcl"
```

El `.terraform.lock.hcl` (las versiones exactas y los *hashes* de los *providers*) **sí** va a git, pero lo generas tú (§13): debe llevar los *hashes* de tu Mac (`darwin_arm64`) y de Linux (`linux_amd64`, el CI).

### Tests sin credenciales: `terraform test` con *providers* simulados

Sin cuentas no se puede hacer `plan` ni `apply`. Pero desde Terraform 1.7, `terraform test` puede sustituir cada *provider* por un *mock* (`mock_provider`): no llama a ninguna API y devuelve valores inventados (o los que le digas con `override_*`). Así se comprueba **la lógica** del código: qué nombres DNS salen, a qué IP apuntan, qué variable va a qué entorno.

```hcl
# infra/terraform/tests/plan.tftest.hcl — terraform test, SIN credenciales ni red (módulo 86): los providers
# son simulados (mock_provider) y se comprueba lo que se va a crear: la máquina bajo demanda, sus permisos, el DNS
# y Vercel.

mock_provider "aws" {
  # Los ARN que usan otros recursos: el simulado inventaría cadenas que no lo son
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/gastos" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::gastos-bucket" }
  }
  mock_data "aws_iam_policy_document" { # el simulado inventaría el JSON; los roles exigen uno válido
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  override_data {
    target = data.aws_caller_identity.yo
    values = { account_id = "123456789012" }
  }
  override_data {
    target = data.aws_vpc.defecto
    values = { id = "vpc-0abc" }
  }
  override_data {
    target = data.aws_ssm_parameter.ubuntu
    values = { value = "ami-0ubuntu2404" }
  }
  override_data {
    target = data.aws_rds_cluster.gastos
    values = { cluster_resource_id = "cluster-ABCDEF", endpoint = "gastos.cluster-x.eu-west-1.rds.amazonaws.com" }
  }
  override_resource {
    target = aws_eip.gastos
    values = { public_ip = "203.0.113.10" }
  }
}

mock_provider "vercel" {
  override_data {
    target = data.vercel_domain_config.produccion
    values = { recommended_cname = "d1d4fc829fe7bc7c.vercel-dns-017.com." }
  }
  override_data {
    target = data.vercel_domain_config.staging
    values = { recommended_cname = "d1d4fc829fe7bc7c.vercel-dns-017.com." }
  }
}

mock_provider "hostinger" {}

variables {
  dominio                   = "tudominio.com"
  vercel_equipo             = "davids-projects"
  github_repo               = "david/gastos"
  origen_secreto_produccion = "secreto-de-produccion"
  origen_secreto_staging    = "secreto-de-staging"
}

run "apagada" {
  command = apply # con providers simulados: no toca nada real

  assert {
    condition     = length(aws_instance.gastos) == 0 && length(aws_eip_association.gastos) == 0
    error_message = "Con encendida = false no hay máquina (ni asociación de IP)"
  }
  assert {
    condition     = hostinger_dns_record.api_produccion.value == "203.0.113.10" && hostinger_dns_record.api_staging.value == "203.0.113.10"
    error_message = "El DNS apunta a la Elastic IP, exista o no la máquina"
  }
}

run "encendida" {
  command = apply
  variables {
    encendida = true
  }
  assert {
    condition     = aws_instance.gastos[0].instance_type == "m7i-flex.large" && aws_instance.gastos[0].ami == "ami-0ubuntu2404"
    error_message = "Una m7i-flex.large con la última Ubuntu 24.04"
  }
  assert {
    condition     = aws_instance.gastos[0].metadata_options[0].http_tokens == "required"
    error_message = "IMDSv2 obligatorio: un SSRF no debe poder leer las credenciales del rol"
  }
  assert {
    condition     = aws_instance.gastos[0].root_block_device[0].encrypted
    error_message = "El disco, cifrado"
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_ingress_rule.web : r.from_port != 22]) && length(aws_vpc_security_group_ingress_rule.web) == 3
    error_message = "Solo 80, 443 y 443/UDP: nada de SSH (se entra con Session Manager)"
  }
  assert {
    condition     = aws_eip_association.gastos[0].allocation_id == aws_eip.gastos.id
    error_message = "La máquina nueva recibe la Elastic IP de siempre"
  }
}

run "permisos" {
  command = apply
  assert {
    condition = contains(flatten([for s in data.aws_iam_policy_document.ec2.statement : s.resources if s.sid == "EntrarEnAurora"]),
    "arn:aws:rds-db:eu-west-1:123456789012:dbuser:cluster-ABCDEF/estadisticas_staging")
    error_message = "La EC2 entra en Aurora como cada usuario de cada entorno (también el de las estadísticas de staging)"
  }
  assert {
    condition     = alltrue([for s in data.aws_iam_policy_document.ec2.statement : !contains(s.resources, "*")])
    error_message = "El rol de la EC2, sin \"*\""
  }
  assert {
    condition     = toset(flatten([for s in data.aws_iam_policy_document.github_asume.statement : [for c in s.condition : c.values if c.variable == "token.actions.githubusercontent.com:sub"]])) == toset(["repo:david/gastos:environment:produccion", "repo:david/gastos:environment:staging"])
    error_message = "El rol de despliegue, solo para los environments de ESTE repo"
  }
}

run "dns_y_vercel" {
  command = apply # con providers simulados: no toca nada real

  assert {
    condition     = hostinger_dns_record.api_produccion.name == "api.gastos" && hostinger_dns_record.api_produccion.type == "A"
    error_message = "api.gastos: registro A a la Elastic IP"
  }
  assert {
    condition     = hostinger_dns_record.api_staging.name == "api.staging.gastos" && hostinger_dns_record.api_staging.type == "A"
    error_message = "api.staging.gastos: registro A a la Elastic IP"
  }
  assert {
    condition     = hostinger_dns_record.front_produccion.type == "CNAME" && hostinger_dns_record.front_produccion.value == "d1d4fc829fe7bc7c.vercel-dns-017.com"
    error_message = "gastos: CNAME al valor que recomienda Vercel, sin el punto final"
  }
  assert {
    condition     = alltrue([for r in [hostinger_dns_record.front_produccion, hostinger_dns_record.front_staging, hostinger_dns_record.api_produccion, hostinger_dns_record.api_staging] : r.zone == "tudominio.com" && r.name != "@" && r.name != "www"])
    error_message = "Nunca se tocan la raíz ni www del dominio"
  }
  assert {
    condition     = vercel_project_environment_variable.api_produccion.target == toset(["production"]) && vercel_project_environment_variable.api_produccion.value == "https://api.gastos.tudominio.com"
    error_message = "Producción (Vercel) → API de producción"
  }
  assert {
    condition     = vercel_project_environment_variable.api_staging.target == toset(["preview"]) && vercel_project_environment_variable.api_staging.value == "https://api.staging.gastos.tudominio.com"
    error_message = "Previews y staging (Vercel) → API de staging"
  }
  assert {
    condition     = vercel_project_domain.staging.git_branch == "main" && vercel_project_domain.produccion.git_branch == null
    error_message = "El dominio de staging, de la rama main (si no, Vercel lo asignaría a producción)"
  }
  assert {
    condition     = length(hostinger_dns_record.correo_mx) == 0
    error_message = "Sin los valores de Resend, no se crean registros de correo"
  }
}

run "correo" {
  command = apply
  variables {
    resend_mx      = "feedback-smtp.eu-west-1.amazonses.com"
    resend_dkim    = "p=MIGfMA0prueba"
    dmarc_informes = "dmarc@tudominio.com"
  }
  assert {
    condition     = hostinger_dns_record.correo_mx[0].name == "send.gastos" && hostinger_dns_record.correo_mx[0].value == "10 feedback-smtp.eu-west-1.amazonses.com"
    error_message = "MX de rebotes en send.gastos"
  }
  assert {
    condition     = hostinger_dns_record.correo_dmarc[0].name == "_dmarc.gastos" && startswith(hostinger_dns_record.correo_dmarc[0].value, "v=DMARC1; p=none")
    error_message = "DMARC en _dmarc.gastos, empezando por p=none"
  }
  assert {
    condition     = !contains([for r in concat(hostinger_dns_record.correo_mx, hostinger_dns_record.correo_spf, hostinger_dns_record.correo_dkim, hostinger_dns_record.correo_dmarc) : r.name], "gastos")
    error_message = "Ningún registro de correo en 'gastos' (es un CNAME a Vercel: no admite más registros)"
  }
}
```

```text
$ terraform test
tests/plan.tftest.hcl... in progress
  run "apagada"... pass
  run "encendida"... pass
  run "permisos"... pass
  run "dns_y_vercel"... pass
  run "correo"... pass
tests/plan.tftest.hcl... tearing down
tests/plan.tftest.hcl... pass

Success! 5 passed, 0 failed.
```

- **`apagada`** y **`encendida`**: con `encendida = false` no hay máquina ni asociación de la IP (pero sí la IP); con `true`, una máquina con IMDSv2, *hop limit* 2, disco cifrado y sin el 22 en su cortafuegos.
- **`permisos`**: que la máquina puede entrar en Aurora como cada usuario de cada entorno, que su rol no tiene ningún `*`, y que el rol de despliegue solo se lo da a los *environments* de tu repositorio.

🔎 **Contraprueba**: quitando el `trimsuffix(…, ".")` del `CNAME` (Vercel lo da con el punto final), falla `gastos: CNAME al valor que recomienda Vercel, sin el punto final` (el *mock* lo devuelve con punto final, el formato de los archivos de zona; el `trimsuffix` cubre los dos casos). Y un `assert` impide que algún día se toquen `@` o `www`.

---

## 10. CI/CD: preview, *staging* y producción

### El *frontend*, con la CLI de Vercel

Un *script* para los tres *workflows* (y para probarlo con `shellcheck`):

```bash
#!/usr/bin/env bash
# infra/vercel-desplegar.sh — construye el frontend y lo publica en Vercel con su CLI (módulo 86).
# Lo usan staging.yml y produccion.yml (código de main o de una tag), desde la raíz del repositorio. preview.yml
# no: el código de un PR no se ejecuta con VERCEL_TOKEN delante (lo hace en tres jobs, módulo 86).
#   infra/vercel-desplegar.sh preview                                 → una preview; imprime su URL
#   infra/vercel-desplegar.sh preview staging.gastos.tudominio.com    → y además le asigna ese dominio
#   infra/vercel-desplegar.sh production                              → gastos.tudominio.com
# Necesita VERCEL_TOKEN, VERCEL_ORG_ID y VERCEL_PROJECT_ID (la CLI lee los dos últimos del entorno).
set -euo pipefail
ENTORNO="${1:?Uso: $0 preview|production [dominio]}"
DOMINIO="${2:-}"
: "${VERCEL_TOKEN:?Falta VERCEL_TOKEN}" "${VERCEL_ORG_ID:?Falta VERCEL_ORG_ID}" "${VERCEL_PROJECT_ID:?Falta VERCEL_PROJECT_ID}"
vercel() { npx --yes vercel@65.1.0 "$@" --token="$VERCEL_TOKEN"; }   # versión fija, como cualquier dependencia

# La configuración del proyecto (directorio raíz, variables de ESE entorno) → .vercel/
vercel pull --yes --environment="$ENTORNO" >&2
# El build, aquí en el runner (mismo Node, mismos tests que el CI); a Vercel solo se sube el resultado
if [ "$ENTORNO" = production ]; then
  vercel build --prod >&2
  node infra/csp.mjs .vercel/output >&2           # la CSP, con los hashes de ESTE index.html (autoCsp)
  URL=$(vercel deploy --prebuilt --prod --archive=tgz)
else
  vercel build >&2
  node infra/csp.mjs .vercel/output >&2
  # githubCommitRef: el despliegue "es de la rama", para el dominio asignado a main (vercel.tf)
  URL=$(vercel deploy --prebuilt --archive=tgz \
    --meta githubDeployment=1 --meta "githubCommitRef=${GITHUB_HEAD_REF:-${GITHUB_REF_NAME:-local}}")
fi
if [ -n "$DOMINIO" ]; then
  vercel alias set "$URL" "$DOMINIO" >&2
fi
echo "$URL"                                      # stdout: solo la URL (el resto, a stderr)
```

- **`vercel pull`** trae la configuración del proyecto (el directorio raíz, `frontend/`) y las variables de **ese** entorno a `.vercel/` (en `.gitignore`).
- **`vercel build`** ejecuta el *build* de `vercel.json` **en el *runner*** y deja el resultado en `.vercel/output` (la *Build Output API*); **`vercel deploy --prebuilt`** sube solo eso. Vercel no vuelve a construir.
- **La salida estándar es solo la URL** (todo lo demás va a *stderr*): el *workflow* la captura con `$(…)`.
- **La CLI, con versión fija** (`vercel@65.1.0`): como cualquier dependencia del CI.

### Una preview por *pull request*

```yaml
# .github/workflows/preview.yml — una preview de Vercel por cada pull request (módulo 86)
# El frontend del PR, contra la API de STAGING (las variables "preview" de Vercel). El backend del PR no se
# despliega: si el PR cambia la API, la preview no lo verá hasta que llegue a main (y a staging).
#
# Tres jobs, para que el código del PR nunca se ejecute con VERCEL_TOKEN delante. Ese token es de la cuenta (o
# del equipo) de Vercel, no de un entorno: con él se publica también producción. Y "construir" ejecuta código
# del PR: los scripts de instalación de sus dependencias, el build de Angular, infra/csp.mjs.
#   preparar  (token, sin el código del PR): vercel pull → la configuración del proyecto
#   construir (sin token):                   vercel build con el código del PR → .vercel/output
#   publicar  (token, sin el código del PR): vercel deploy --prebuilt de esa salida y el comentario
name: Preview

on:
  pull_request:

permissions:
  contents: read

concurrency: # un push nuevo al PR cancela la preview anterior a medio hacer
  group: preview-${{ github.event.pull_request.number }}
  cancel-in-progress: true

env:
  VERCEL_CLI: vercel@65.1.0 # versión fija, como cualquier dependencia
  VERCEL_ORG_ID: ${{ vars.VERCEL_ORG_ID }}
  VERCEL_PROJECT_ID: ${{ vars.VERCEL_PROJECT_ID }}

jobs:
  preparar:
    # Los PR desde un fork no reciben secretos: sin VERCEL_TOKEN no hay preview
    if: github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    environment: preview
    steps:
      # Sin checkout: en un directorio vacío no hay .npmrc ni package.json del PR que cambien qué ejecuta npx
      - uses: actions/setup-node@v6
        with:
          node-version: 24
      - name: vercel pull (las variables "sensitive", como ORIGEN_SECRETO, no las devuelve)
        env:
          VERCEL_TOKEN: ${{ secrets.VERCEL_TOKEN }}
        run: npx --yes "$VERCEL_CLI" pull --yes --environment=preview --token="$VERCEL_TOKEN"
      - uses: actions/upload-artifact@v6
        with:
          name: vercel-proyecto
          path: .vercel
          include-hidden-files: true
          retention-days: 1

  construir:
    needs: preparar
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - uses: actions/download-artifact@v7
        with:
          name: vercel-proyecto
          path: .vercel
      - name: vercel build (sin token)
        run: |
          npx --yes "$VERCEL_CLI" build
          node infra/csp.mjs .vercel/output # la CSP, con los hashes de ESTE index.html (autoCsp)
      - uses: actions/upload-artifact@v6
        with:
          name: vercel-salida
          path: |
            .vercel/project.json
            .vercel/output
          include-hidden-files: true
          retention-days: 1

  publicar:
    needs: construir
    runs-on: ubuntu-latest
    environment:
      name: preview
      url: ${{ steps.desplegar.outputs.url }}
    permissions:
      contents: read
      pull-requests: write # para comentar el enlace
    steps:
      - uses: actions/setup-node@v6
        with:
          node-version: 24
      - uses: actions/download-artifact@v7
        with:
          name: vercel-salida
          path: .vercel
      - id: desplegar
        env:
          VERCEL_TOKEN: ${{ secrets.VERCEL_TOKEN }}
          RAMA: ${{ github.head_ref }}
        run: |
          # githubCommitRef: el despliegue "es de la rama" (vercel.tf); --prebuilt: lo que se sube es la salida
          url=$(npx --yes "$VERCEL_CLI" deploy --prebuilt --archive=tgz --token="$VERCEL_TOKEN" \
            --meta githubDeployment=1 --meta "githubCommitRef=$RAMA")
          echo "url=$url" >> "$GITHUB_OUTPUT"
      - name: Comentar el enlace en el PR
        env:
          GH_TOKEN: ${{ github.token }}
          URL: ${{ steps.desplegar.outputs.url }}
          PR: ${{ github.event.pull_request.number }}
          REPO: ${{ github.repository }}
        run: |
          texto="🔍 Preview: $URL (API de staging · commit ${GITHUB_SHA::7})"
          gh pr comment "$PR" -R "$REPO" --edit-last --body "$texto" || gh pr comment "$PR" -R "$REPO" --body "$texto"
```

- **Tres *jobs*, y el código del PR nunca ve el token.** `VERCEL_TOKEN` es de tu cuenta (o del equipo) de Vercel, no de un entorno: con él se publica también producción (`vercel deploy --prod`), sin pasar por la aprobación de GitHub. Y construir la preview **ejecuta código del PR**: los *scripts* de instalación de sus dependencias (`npm ci`), el *build* de Angular, `infra/csp.mjs`. Con el token en el `env:` del *job*, una dependencia comprometida (o una rama de alguien con acceso) podía leerlo. Por eso `preparar` (con token) hace `vercel pull` en un directorio vacío, sin *checkout*; `construir` (sin token) hace el *build* con el código del PR; y `publicar` (con token, sin *checkout*) sube la salida ya construida con `--prebuilt`. Lo que pasa de un *job* a otro son *artifacts*: la configuración del proyecto (las variables `sensitive`, como `ORIGEN_SECRETO`, no las devuelve `vercel pull`) y la web construida, que va a ser pública de todos modos. Lo que queda abierto: quien puede cambiar `preview.yml` en su rama puede cambiar también los *jobs*. Eso se cierra con revisores en el *environment* `preview` (alguien aprueba antes de que el *job* reciba el token) o, mejor, con un token que no exista: OIDC, en el §15.
- **El *environment* `preview`** guarda el `VERCEL_TOKEN` y, con `url:`, GitHub enseña un botón **View deployment** en el PR.
- **Los PR desde un *fork* no reciben secretos**: sin token no hay preview (y está bien: nadie de fuera publica en tu cuenta).
- **El comentario se edita** (`--edit-last`): un solo comentario por PR con la última URL, no uno por *push*.

### *Staging*: cada *commit* de `main` que pasa el CI

```yaml
# .github/workflows/staging.yml — cada commit de main que pasa el CI, a staging (módulos 66, 83 y 86)
# Imágenes con la etiqueta sha-<commit> → backend en /opt/gastos/staging → frontend en staging.gastos.<dominio>.
# Producción usará ESTAS MISMAS imágenes (produccion.yml solo les pone la etiqueta de la versión).
name: Staging

on:
  workflow_run:
    workflows: [CI]
    types: [completed]
    branches: [main]

permissions:
  contents: read # cada job pide lo suyo: solo `imagenes` escribe en GHCR

concurrency: staging # nunca dos despliegues a la vez en el mismo entorno

jobs:
  imagenes:
    permissions:
      contents: read
      packages: write # el único job que publica: los que despliegan no pueden tocar las imágenes
    if: github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.event == 'push'
    strategy:
      matrix:
        include:
          - nombre: backend
            contexto: backend
          - nombre: estadisticas # módulo 85
            contexto: estadisticas
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
        with:
          ref: ${{ github.event.workflow_run.head_sha }} # el commit que pasó el CI, no el último de main
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - name: Etiqueta del commit
        id: etiqueta
        env:
          SHA: ${{ github.event.workflow_run.head_sha }}
        run: echo "version=sha-${SHA::7}" >> "$GITHUB_OUTPUT"
      - uses: docker/build-push-action@v7
        with:
          context: ${{ matrix.contexto }}
          platforms: linux/amd64 # la EC2 (m7i-flex) es x86_64
          push: true
          tags: ghcr.io/${{ github.repository_owner }}/gastos-${{ matrix.nombre }}:${{ steps.etiqueta.outputs.version }}
          cache-from: type=gha,scope=${{ matrix.nombre }}
          cache-to: type=gha,mode=max,scope=${{ matrix.nombre }}

  backend:
    needs: imagenes
    runs-on: ubuntu-latest
    environment: staging # el rol de AWS solo se lo da a los jobs de este environment (github.tf)
    permissions:
      contents: read
      id-token: write # el token OIDC que se cambia por credenciales de AWS de una hora: ni una clave guardada
    env:
      AWS_REGION: ${{ vars.AWS_REGION }}
      BUCKET: ${{ vars.AWS_BUCKET_DESPLIEGUES }}
    steps:
      - uses: actions/checkout@v6
        with:
          ref: ${{ github.event.workflow_run.head_sha }}
      - name: Etiqueta del commit
        id: etiqueta
        env:
          SHA: ${{ github.event.workflow_run.head_sha }}
        run: |
          [[ $SHA =~ ^[0-9a-f]{40}$ ]] || { echo "::error::SHA no válido: $SHA"; exit 1; }
          echo "version=sha-${SHA::7}" >> "$GITHUB_OUTPUT"
      - uses: aws-actions/configure-aws-credentials@v5
        with:
          role-to-assume: ${{ vars.AWS_ROL_DESPLIEGUE }} # terraform output github
          aws-region: ${{ vars.AWS_REGION }}
      # Sin SSH ni secretos en GitHub: el paquete a S3 y la EC2 lo despliega por SSM Run Command, con los secretos
      # que lee de SSM con SU rol. Si la máquina está apagada, queda como la versión que levantará al encenderla
      - name: Desplegar
        env:
          VERSION: ${{ steps.etiqueta.outputs.version }} # por variable, no dentro del texto del script
        run: infra/aws/desplegar-por-ssm.sh staging "$VERSION"

  frontend:
    needs: backend # el frontend nuevo, cuando su API ya está
    runs-on: ubuntu-latest
    environment:
      name: staging
      url: https://staging.gastos.${{ vars.DOMINIO }}
    env:
      VERCEL_TOKEN: ${{ secrets.VERCEL_TOKEN }}
      VERCEL_ORG_ID: ${{ vars.VERCEL_ORG_ID }}
      VERCEL_PROJECT_ID: ${{ vars.VERCEL_PROJECT_ID }}
    steps:
      - uses: actions/checkout@v6
        with:
          ref: ${{ github.event.workflow_run.head_sha }}
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - run: infra/vercel-desplegar.sh preview "staging.gastos.${{ vars.DOMINIO }}"
```

- **`workflow_run`**: se dispara cuando **termina** el *workflow* CI en `main`, y el `if` exige que haya terminado bien. Todo usa `head_sha` (el *commit* que pasó el CI), no "lo último de `main`", que podría ser otro.

> 💡 Hasta que completes «La primera vez» (§13), este *workflow* arranca después de cada CI en verde y **falla en el paso de AWS**: aún no existen ni el rol ni la máquina. Es lo esperado. Si te molesta verlo en rojo, desactívalo en *Actions → Staging → Disable workflow* y vuelve a activarlo al terminar el §13.

- **Las *images*, con la etiqueta del *commit*** (`sha-1a2b3c4`): son las que producción reutilizará. Solo `linux/amd64`: la EC2 es Intel.
- **Tres *jobs* en orden**: *images* → *backend* → *frontend* (cuando su API ya responde). `concurrency: staging`: nunca dos a la vez.
- **`id-token: write` y `configure-aws-credentials`**: el *job* pide a GitHub su *token* OIDC y AWS lo cambia por credenciales de una hora del rol `gastos-despliegue` (§9, `github.tf`). En GitHub no hay ni una clave de AWS: `AWS_ROL_DESPLIEGUE` y `AWS_BUCKET_DESPLIEGUES` son **variables** (`vars.`), no secretos, porque no dan acceso a nada sin el *token* OIDC del *environment*.
- **`desplegar-por-ssm.sh`** hace el resto (abajo). Y si la máquina está **apagada** (`encendida = false`), no falla: deja el paquete como la versión que levantará la siguiente máquina.
- **El SHA y la versión se validan** antes de usarlos (`^[0-9a-f]{40}$`, y en el *script*, `sha-` con siete hexadecimales): acaban dentro de una orden que interpreta el *shell* de la máquina.

### El despliegue en la máquina: `desplegar-por-ssm.sh`

```bash
#!/usr/bin/env bash
# infra/aws/desplegar-por-ssm.sh — desde GitHub Actions, con las credenciales del rol OIDC (módulo 86):
#   infra/aws/desplegar-por-ssm.sh staging sha-1a2b3c4
#   infra/aws/desplegar-por-ssm.sh produccion v1.4.0
# Sin SSH: deja el paquete (sin secretos) en S3 y pide a la EC2, con SSM Run Command, que lo despliegue. La máquina
# lee los secretos de SSM con su propio rol.
# Variables: AWS_REGION y BUCKET (el de despliegues).
set -euo pipefail
ENTORNO="${1:?Uso: $0 produccion|staging VERSION}"
VERSION="${2:?Uso: $0 produccion|staging VERSION}"
case "$ENTORNO" in produccion | staging) ;; *) echo "::error::Entorno desconocido: $ENTORNO"; exit 1 ;; esac
# La versión acaba en una orden que interpreta el shell de la máquina: solo con el formato esperado
[[ $VERSION =~ ^(v[0-9]+\.[0-9]+\.[0-9]+|sha-[0-9a-f]{7})$ ]] || { echo "::error::Versión no válida: $VERSION"; exit 1; }
: "${AWS_REGION:?}" "${BUCKET:?}"

# ── 1. El paquete: lo que necesita el entorno en la máquina (sin un solo secreto) ──
paquete=$(mktemp)
trap 'rm -f "$paquete"' EXIT
printf '%s\n' "$VERSION" > VERSION
# staging-desde-produccion.sh es del ejercicio 2 del módulo 86: va en el paquete solo si lo tienes
opcionales=()
[[ -f infra/staging-desde-produccion.sh ]] && opcionales+=(infra/staging-desde-produccion.sh)
tar -cf "$paquete" VERSION compose.prod.yaml compose.edge.yaml infra/Caddyfile infra/desplegar.sh \
  infra/aws/desplegar-desde-ssm.sh infra/observabilidad/otelcol.prod.yaml \
  "infra/entornos/$ENTORNO.env" "${opcionales[@]}"
rm VERSION
aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar" --region "$AWS_REGION" --only-show-errors

# ── 2. ¿Está encendida? ──
INSTANCIA=$(aws ec2 describe-instances --region "$AWS_REGION" \
  --filters Name=tag:Name,Values=gastos Name=instance-state-name,Values=running \
  --query 'Reservations[].Instances[].InstanceId' --output text)
if [[ -z $INSTANCIA ]]; then
  # Apagada: la siguiente que se cree levantará ESTA versión (arranque.sh lee actual.tar)
  aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/actual.tar" --region "$AWS_REGION" --only-show-errors
  echo "::notice::La máquina está apagada (encendida = false): $VERSION se levantará al encenderla"
else
  # ── 3. Run Command: como el usuario ubuntu, en el directorio del entorno ──
  orden="cd /opt/gastos/$ENTORNO && aws s3 cp s3://$BUCKET/$ENTORNO/paquetes/$VERSION.tar - --region $AWS_REGION | tar -xf - && ./infra/aws/desplegar-desde-ssm.sh $ENTORNO"
  parametros=$(python3 -c 'import json,sys; print(json.dumps({"commands": ["sudo -u ubuntu -i bash -c " + json.dumps(sys.argv[1])], "executionTimeout": ["1200"]}))' "$orden")
  ID=$(aws ssm send-command --region "$AWS_REGION" --instance-ids "$INSTANCIA" --document-name AWS-RunShellScript \
    --comment "gastos $ENTORNO $VERSION" --parameters "$parametros" --query Command.CommandId --output text)
  echo "▶ $ENTORNO $VERSION en $INSTANCIA (comando $ID)"
  for _ in $(seq 1 120); do # hasta 20 min (el waiter del CLI se rinde a los 100 s)
    ESTADO=$(aws ssm get-command-invocation --region "$AWS_REGION" --command-id "$ID" --instance-id "$INSTANCIA" \
      --query Status --output text 2>/dev/null || echo Pending)
    [[ $ESTADO == Pending || $ESTADO == InProgress || $ESTADO == Delayed ]] || break
    sleep 10
  done
  aws ssm get-command-invocation --region "$AWS_REGION" --command-id "$ID" --instance-id "$INSTANCIA" \
    --query '[StandardOutputContent,StandardErrorContent]' --output text
  [[ $ESTADO == Success ]] || { echo "::error::El despliegue terminó en $ESTADO"; exit 1; }
  aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/actual.tar" --region "$AWS_REGION" --only-show-errors
fi

echo "✅ $ENTORNO: $VERSION"
```

- **El paquete no lleva secretos**: los archivos del despliegue, la configuración del entorno y un archivo `VERSION`. Va a S3 (el rol de despliegue puede escribir ahí; la máquina, leer).
- **`opcionales`**: `staging-desde-produccion.sh` (ejercicio 2) va en el paquete solo si existe. Si un archivo de la lista de `tar` no existe, `tar` falla (`Cannot stat`) y `set -e` corta el despliegue: por eso lo que no siempre está va aparte.
- **Run Command como `ubuntu`**: el agente de SSM ejecuta como `root`; `sudo -u ubuntu -i` deja los archivos y los *containers* del mismo usuario que en el arranque.
- **La orden se construye con `json.dumps`**, no pegando texto en un JSON: la versión ya está validada, pero la regla es la de siempre (un dato nunca se pega en el texto de un programa).
- **Espera hasta 20 minutos** con su propio bucle: el *waiter* de la CLI (`aws ssm wait command-executed`) se rinde a los 100 segundos, y un primer despliegue (descargar las *images*) tarda más.
- **La salida del comando** (lo que imprime `desplegar.sh` en la máquina) aparece en el *log* del *job*: el despliegue se sigue desde GitHub, aunque no haya SSH.
- **`actual.tar` solo se actualiza si el despliegue funcionó**: una máquina nueva levanta la última versión **buena**.

### Producción: una etiqueta, tu aprobación y las mismas *images*

```yaml
# .github/workflows/produccion.yml — una versión a producción, con aprobación (módulos 66, 83 y 86)
#   git tag v1.4.0 <commit que ya está en staging> && git push --tags
# No se construye nada: las imágenes de ESE commit (sha-…) ya pasaron por staging; se les pone la etiqueta
# 1.4.0. El environment "produccion" de GitHub exige que lo apruebes tú (Required reviewers) antes de seguir.
name: Producción

on:
  push:
    tags: ["v*"]

permissions:
  contents: read # cada job pide lo suyo: solo `imagenes` escribe en GHCR

concurrency: produccion

jobs:
  imagenes:
    permissions:
      contents: read
      packages: write # el único job que publica: los que despliegan no pueden tocar las imágenes
    runs-on: ubuntu-latest
    steps:
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - name: Promocionar las imágenes probadas en staging
        env:
          OWNER: ${{ github.repository_owner }}
        run: |
          origen="sha-${GITHUB_SHA::7}"
          version="${GITHUB_REF_NAME#v}"
          for nombre in backend estadisticas; do
            img="ghcr.io/$OWNER/gastos-$nombre"
            # Sin la imagen del commit, el commit no pasó por staging (o falló el CI): no se despliega
            docker buildx imagetools inspect "$img:$origen" > /dev/null \
              || { echo "::error::$img:$origen no existe: ¿ese commit pasó por staging?"; exit 1; }
            # Sin "latest": este job corre ANTES de la aprobación, y una etiqueta que se mueve sola no la aprueba nadie
            docker buildx imagetools create -t "$img:$version" "$img:$origen"
          done

  backend:
    needs: imagenes
    runs-on: ubuntu-latest
    environment: produccion # aprobación manual; y el rol de AWS solo se lo da a los jobs de este environment
    permissions:
      contents: read
      id-token: write # OIDC: credenciales de AWS de una hora, sin claves guardadas en GitHub
    env:
      AWS_REGION: ${{ vars.AWS_REGION }}
      BUCKET: ${{ vars.AWS_BUCKET_DESPLIEGUES }}
    steps:
      - uses: actions/checkout@v6
      - uses: aws-actions/configure-aws-credentials@v5
        with:
          role-to-assume: ${{ vars.AWS_ROL_DESPLIEGUE }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Desplegar
        env:
          VERSION: ${{ github.ref_name }} # como variable: dentro del texto del script, una tag v1$(…) se ejecutaría
        run: infra/aws/desplegar-por-ssm.sh produccion "$VERSION"

  frontend:
    needs: backend
    runs-on: ubuntu-latest
    environment:
      name: produccion
      url: https://gastos.${{ vars.DOMINIO }}
    env:
      VERCEL_TOKEN: ${{ secrets.VERCEL_TOKEN }}
      VERCEL_ORG_ID: ${{ vars.VERCEL_ORG_ID }}
      VERCEL_PROJECT_ID: ${{ vars.VERCEL_PROJECT_ID }}
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - run: infra/vercel-desplegar.sh production
      - name: La web llega a la API (Vercel → Caddy → Django)
        env:
          DOMINIO: ${{ vars.DOMINIO }}
        run: |
          # Sin cookie, el refresh responde el 401 de Django ("Sin sesión"): el rewrite y el secreto funcionan.
          # Un 403 sería Caddy rechazando el secreto; un 404 o HTML, que el rewrite no se aplica.
          respuesta=$(curl -s -X POST "https://gastos.$DOMINIO/api/v1/auth/refresh/")
          echo "$respuesta"
          echo "$respuesta" | grep -q "Sin sesión"
```

- **`environment: produccion`** con ***Required reviewers*** (tú) en GitHub (en un repositorio público, o privado con Enterprise: ver §13, paso 7): el *job* `backend` **se para** hasta que lo apruebes en la pestaña *Actions*. Y como `frontend` también nombra `produccion` y va después (`needs: backend`), GitHub pide **otra** aprobación al llegar a él: la aprobación es por *job* que entra en el *environment*, no por ejecución. Son dos clics en la misma pestaña; si molesta, `frontend` puede usar un *environment* sin revisores con los secretos de Vercel (la puerta ya la pasó `backend`). Y en *Deployment branches and tags*, solo etiquetas `v*`: ni siquiera un *workflow* modificado en una rama puede usar sus secretos.
- **`imagetools create`** copia el manifiesto de `sha-1a2b3c4` como `1.4.0` en el registro, **sin construir** (y sin descargar capas). Si `sha-…` no existe, ese *commit* no pasó por *staging*: error y fin. Este *job* no tiene `environment`, así que corre **antes** de la aprobación: por eso no mueve `latest`. Una etiqueta `1.4.0` nueva no despliega nada mientras nadie apruebe; `latest`, en cambio, es la que usaría cualquier `docker compose up` sin `VERSION`.
- **`VERSION` entra como variable (`env:`)**, nunca escrita dentro del `run:`. El nombre de una tag de git admite `$(…)`, `;` y comillas invertidas: con `${{ github.ref_name }}` en el texto del *script*, una tag `v1$(curl …|sh)` se ejecutaría en el *runner* con las credenciales de producción. Es la misma regla que con SQL: un dato de fuera nunca se pega en el texto de un programa. Y `desplegar-por-ssm.sh` y `desplegar.sh` comprueban además el formato (`v1.2.3` o `sha-` y siete hexadecimales).
- **La última comprobación** pide `POST /api/v1/auth/refresh/` a la web pública, sin *cookie*: la respuesta tiene que ser el 401 **de Django** (`Sin sesión.`). Si es 403, el secreto de Vercel y el de Caddy no coinciden; si es HTML, el *rewrite* no se aplica.

### El CI: lo que se puede comprobar sin cuentas

```yaml
# .github/workflows/ci.yml (extracto: el job nuevo)
  infra: # módulo 86: Terraform, scripts, secretos cifrados y la configuración de Vercel
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: hashicorp/setup-terraform@v4
        with:
          terraform_version: 1.17.0
      - name: Terraform (formato, validez y tests con providers simulados, sin credenciales ni estado)
        working-directory: infra/terraform
        run: |
          terraform fmt -check -recursive
          terraform init -backend=false -input=false
          terraform validate
          terraform test
      - name: Scripts
        run: shellcheck infra/*.sh infra/aws/*.sh
      - name: Los secretos están cifrados
        run: |
          curl -fsSLo /usr/local/bin/sops https://github.com/getsops/sops/releases/download/v3.13.3/sops-v3.13.3.linux.amd64
          # Su suma, la de sops-v3.13.3.checksums.txt: este binario va a descifrar los secretos, y una descarga
          # cambiada por el camino (o una release sustituida) no debe llegar a ejecutarse
          echo "e5bec3346a873ae91d871550f3e698c1aad962aff462a080e40f25fde17fef6b  /usr/local/bin/sops" | sha256sum -c -
          chmod +x /usr/local/bin/sops
          for f in infra/secretos/produccion.env infra/secretos/staging.env; do
            [ -f "$f" ] || continue                          # aún sin crear: nada que comprobar
            sops filestatus "$f" | grep -q '"encrypted":true' || { echo "::error file=$f::¡$f está EN CLARO!"; exit 1; }
          done
      - uses: actions/setup-node@v6
        with:
          node-version: 24
      - name: vercel.json (lo compila la CLI de Vercel, sin cuenta)
        working-directory: frontend
        run: |
          npm ci
          mkdir -p .vercel && echo '{"projectId":"_","orgId":"_","settings":{}}' > .vercel/project.json
          npx --yes vercel@65.1.0 build --yes
          jq -e '.routes[] | select(.handle == "filesystem")' .vercel/output/config.json > /dev/null
          node ../infra/csp.mjs .vercel/output > /dev/null    # la CSP con los hashes de autoCsp (como al desplegar)
```

> 🔎 **actionlint 1.7.12 + shellcheck 0.11** marcan `SC2034: i appears unused` en un bucle de espera como `for i in $(seq 1 30)`, donde la variable no se usa. Por eso el bucle que espera a Kafka es `for _ in …`.

---

## 11. El correo con tu dominio

*Gastos* envía correos (informes del módulo 78, avisos, recuperar la contraseña) por SMTP con un proveedor transaccional (módulos 22 y 68). Con dominio propio, deben salir **de tu dominio** y **autenticados**: si no, acaban en *spam* o rechazados.

### Desde un subdominio de envío, no desde el dominio de la marca

Remitente: **`avisos@gastos.tudominio.com`**. Nunca `@tudominio.com`:

- **La reputación de envío va por dominio.** Si un fallo de *Gastos* manda mil correos de golpe o rebota contra direcciones viejas, el que sufre es `gastos.tudominio.com`, no el correo de tu empresa o tu tienda (`hola@tudominio.com`).
- **Cada subdominio tiene su política** (SPF, DKIM, DMARC) sin tocar la del dominio principal, que quizá ya usa Google Workspace u Hostinger Email.

### El proveedor: Resend (con una nota sobre Brevo)

| | **Resend** (el elegido) | Brevo |
|---|---|---|
| Plan gratuito | 3.000 correos/mes, **100 al día**, 3 dominios | **300 al día** |
| SMTP | `smtp.resend.com:587`, usuario `resend`, contraseña = una API key | `smtp-relay.brevo.com:587` |
| Registros DNS | En `send.<subdominio>` (MX y SPF) y `resend._domainkey.<subdominio>` (DKIM) | Un `TXT` `brevo-code:…` **en el propio dominio de envío**, dos `CNAME` de DKIM y SPF/DMARC |
| Con remitente `@gastos.tudominio.com` | ✅ Ningún registro en `gastos` | ❌ `gastos` es un `CNAME` (a Vercel): **no admite** su `TXT` |

Con **Brevo**, el subdominio de envío tendría que ser otro sin `CNAME` (por ejemplo `correo.tudominio.com`, remitente `avisos@correo.tudominio.com`). Con Resend, el que es natural funciona, y 100 al día sobra para *Gastos*.

### Los registros (en Hostinger)

En Resend: ***Domains* → *Add domain* → `gastos.tudominio.com`**. Te enseña los valores exactos (la región del MX y la clave DKIM son tuyas). En Hostinger, el *Name* es **solo la parte de delante** de `tudominio.com`:

| Tipo | Nombre | Valor | Para qué |
|---|---|---|---|
| `MX` (prioridad 10) | `send.gastos` | `feedback-smtp.<región>.amazonses.com` | Los rebotes vuelven a Resend (*Return-Path*) |
| `TXT` | `send.gastos` | `v=spf1 include:amazonses.com ~all` | **SPF**: quién puede enviar como `send.gastos…` |
| `TXT` | `resend._domainkey.gastos` | `p=MIGfMA0GCSq…` (la de Resend) | **DKIM**: la clave pública para comprobar la firma |
| `TXT` | `_dmarc.gastos` | `v=DMARC1; p=none; rua=mailto:dmarc@tudominio.com` | **DMARC**: qué hacer si SPF y DKIM no cuadran con el *From*, y a quién informar |

Los cuatro están en `infra/terraform/correo.tf` (se crean cuando pones los valores de Resend en `terraform.tfvars`):

```hcl
# infra/terraform/correo.tf — el correo de Gastos con tu dominio: Resend desde gastos.tudominio.com (módulo 86)
# Los valores los da Resend (Domains → Add domain → gastos.tudominio.com). Hasta que los pongas en
# terraform.tfvars, estos registros no se crean (count = 0).
# Ninguno está EN gastos.tudominio.com (ese nombre es un CNAME a Vercel y un CNAME no admite otros registros):
# van en send.gastos (SPF y rebotes), resend._domainkey.gastos (DKIM) y _dmarc.gastos (DMARC).

variable "resend_mx" {
  type        = string
  default     = ""
  description = "El MX de 'send' que muestra Resend, p. ej. feedback-smtp.eu-west-1.amazonses.com"
}
variable "resend_dkim" {
  type        = string
  default     = ""
  description = "El valor TXT de resend._domainkey (p=MIGfMA0…)"
}
variable "dmarc_informes" {
  type        = string
  default     = ""
  description = "Buzón para los informes DMARC (rua), p. ej. dmarc@tudominio.com"
}

locals {
  correo = var.resend_mx != "" && var.resend_dkim != "" ? 1 : 0
}

resource "hostinger_dns_record" "correo_mx" {
  count = local.correo
  zone  = var.dominio
  name  = "send.gastos"
  type  = "MX"
  value = "10 ${var.resend_mx}"
  ttl   = 3600
}

resource "hostinger_dns_record" "correo_spf" {
  count = local.correo
  zone  = var.dominio
  name  = "send.gastos"
  type  = "TXT"
  value = "v=spf1 include:amazonses.com ~all"
  ttl   = 3600
}

resource "hostinger_dns_record" "correo_dkim" {
  count = local.correo
  zone  = var.dominio
  name  = "resend._domainkey.gastos"
  type  = "TXT"
  value = var.resend_dkim
  ttl   = 3600
}

# DMARC: empieza en p=none (solo informa) y, con los informes limpios unas semanas, sube a p=quarantine
resource "hostinger_dns_record" "correo_dmarc" {
  count = local.correo
  zone  = var.dominio
  name  = "_dmarc.gastos"
  type  = "TXT"
  value = var.dmarc_informes != "" ? "v=DMARC1; p=none; rua=mailto:${var.dmarc_informes}" : "v=DMARC1; p=none"
  ttl   = 3600
}
```

- **DMARC empieza en `p=none`**: solo informa. Con unas semanas de informes limpios (todo `pass`), súbelo a `p=quarantine`: un correo que diga ser tuyo y no lo sea irá a *spam*.
- **La guía de Resend para Hostinger** avisa: si ya tienes un `MX` con prioridad 10 **en el mismo nombre**, usa otra; aquí es un nombre nuevo (`send.gastos`), no choca con el `MX` de `tudominio.com`.

### Las variables

En `infra/entornos/*.env` (en claro) `DEFAULT_FROM_EMAIL`, `SMTP_HOST`, `SMTP_PORT` y `SMTP_USER=resend`; en `infra/secretos/*.env`, `SMTP_PASSWORD` (una API key de Resend con permiso ***Sending access*** solo para ese dominio):

```bash
# infra/entornos/produccion.env (extracto)
# ── Correo (Resend, desde el subdominio de envío gastos.tudominio.com: módulo 86) e IA ──
DEFAULT_FROM_EMAIL='"Gastos" <avisos@gastos.tudominio.com>'
SMTP_HOST=smtp.resend.com
SMTP_PORT=587
SMTP_USER=resend
```

`prod.py` no cambia: `MAILERS` ya usa `SMTP_*` con `use_tls=True` (STARTTLS en el 587, módulo 22).

### Compruébalo

Con Resend verificado (los cuatro registros en verde) y desplegado, envíate uno a una cuenta de Gmail:

```bash
cd /opt/gastos/produccion
docker compose exec web python manage.py shell -c \
  "from django.core.mail import send_mail; send_mail('Prueba de Gastos', 'Hola', None, ['tu@gmail.com'])"
```

En Gmail, el correo → **⋮ → Mostrar original**. Arriba tienen que salir tres `PASS` (SPF, DKIM y DMARC), y en las cabeceras algo así (es el formato de Gmail con los nombres de este módulo; sin cuenta de Resend no lo he podido enviar de verdad):

```text
Authentication-Results: mx.google.com;
       dkim=pass header.i=@gastos.tudominio.com …;
       spf=pass (google.com: domain of …@send.gastos.tudominio.com designates … as permitted sender) smtp.mailfrom=…@send.gastos.tudominio.com;
       dmarc=pass (p=NONE sp=NONE dis=NONE) header.from=gastos.tudominio.com
```

- **`dkim=pass` con `@gastos.tudominio.com`**: lo firmó Resend con tu clave, y el dominio de la firma es el del *From*.
- **`spf=pass` con `send.gastos…`**: el SPF se comprueba sobre el *Return-Path*, no sobre el *From*. DMARC lo acepta porque los dos comparten el dominio organizativo (`tudominio.com`: alineación *relaxed*).
- **`dmarc=pass`**: con al menos uno de los dos alineado, basta.

> **¿Y un buzón de Hostinger Email?** Si tienes Hostinger Email (por ejemplo, *Business Starter*), su SMTP permite **1.000 mensajes al día por buzón** (3.000 en *Business Premium*, según su centro de ayuda). Funcionaría, pero **no es lo indicado para una app**: es un buzón personal y su reputación es la de tu correo de todos los días (un fallo de la app te puede llevar a *spam* también tus correos normales); no gestiona rebotes ni bajas por ti; no tiene API ni *webhooks* (entregado, abierto, rebotado); y sus límites están pensados para personas, no para un proceso. Un servicio transaccional (Resend, Brevo, SES…) es justo lo contrario. El buzón **sí** tiene sentido para **recibir**: `soporte@tudominio.com` como dirección de respuesta (`Reply-To`) o de contacto.

En local nada de esto hace falta: el `compose.yaml` de desarrollo ya trae **Mailpit** (módulo 22), que recoge todos los correos en `http://localhost:8025`.

---

## 12. El ensayo: toda la topología en local

Sin cuentas no se puede desplegar en Vercel ni en AWS. Lo que **sí** se puede es reproducir la topología entera (Vercel, la puerta, los dos entornos, el WebSocket) en una máquina con Docker y comprobar en un navegador de verdad todo lo que no depende de las cuentas. Este ensayo es el banco de pruebas con el que se comprobó el módulo: aquí está lo que se montó y lo que salió. De él, en el repositorio queda la pieza reutilizable, `infra/local/vercel-local.mjs`; el resto (`preparar.sh`, `entornos.json`, los certificados, `/etc/hosts`) es del banco de pruebas y no está en el repositorio. La parte de AWS tiene sus propias pruebas sin cuenta: los tests de Aurora con IAM (§7), `terraform test` (§9) y los de la Lambda con moto (módulo 86b).

| Pieza real | En el ensayo |
|---|---|
| Vercel | `infra/local/vercel-local.mjs`, sirviendo la salida de un **`vercel build` de verdad** |
| La EC2 | Esta máquina: `/opt/gastos/{produccion,staging,edge}` en un directorio, con `desplegar.sh` |
| Aurora | Un PostgreSQL 17 por entorno en su red de Compose, con contraseña (`DB_IAM=false`), que el ensayo arranca antes de `desplegar.sh` |
| Hostinger | `/etc/hosts` y las *host-resolver-rules* de Chromium, con nombres `.test`: `gastos.tudominio.test`, `api.gastos.tudominio.test`… |
| Let's Encrypt | `CADDY_GLOBAL=local_certs` (la CA interna de Caddy, añadida a las de confianza del sistema) |
| GitHub Actions y SSM | `preparar.sh`: el `.env` de cada entorno con la configuración y los secretos (SOPS con claves de prueba, `cat` + `sops decrypt`), lo mismo que monta `desplegar-desde-ssm.sh` con los de SSM |
| GHCR | Las *images* construidas en local (y un `docker` que convierte `compose pull` en nada) |
| S3, SMTP, IA | Valores de mentira: el recorrido no sube tickets ni manda correos (eso ya se probó en los módulos 83-85) |

### El "Vercel" local

`vercel build` funciona **sin cuenta** si existe `.vercel/project.json`, y escribe exactamente lo que Vercel desplegaría: `.vercel/output/static` y `.vercel/output/config.json` (las rutas ya compiladas, con las del *preset*). `vercel-local.mjs` aplica esas rutas como Vercel: en orden, con `continue`, las fases `filesystem` y `error`, las variables del entorno en `dest` y `transforms`, y el *proxy* con las cabeceras de Vercel (`x-forwarded-for` **sobrescrita**, `x-real-ip`…). Es un subconjunto (lo que usa *Gastos*), no Vercel: sin funciones, sin *cache* de CDN y **sin WebSockets** (los rechaza, como hay que asumir que hace Vercel).

```javascript
// infra/local/vercel-local.mjs — un "Vercel" de bolsillo para ensayar en tu máquina (módulo 86). Sin dependencias.
//
// No lee vercel.json: lee lo que el `vercel build` DE VERDAD genera a partir de él (.vercel/output/config.json
// y .vercel/output/static), y aplica sus rutas como lo hace Vercel: en orden, con "continue", las fases
// "filesystem" y "error", las variables de entorno de cada entorno en `dest` y en `transforms`, y el proxy
// a orígenes externos con las cabeceras que Vercel añade (x-forwarded-for SOBRESCRITA, x-real-ip…).
// Es un subconjunto (lo que usa Gastos), no Vercel: sin funciones, sin caché de CDN, sin WebSockets.
//
//   cd frontend && vercel build                       # o: npx vercel@65 build (sin cuenta: ver el módulo)
//   node ../infra/local/vercel-local.mjs .vercel/output entornos.json
//
// entornos.json: { "puerto": 8443, "cert": "cert.pem", "clave": "clave.pem",
//   "hosts": { "gastos.tudominio.test": "production", "staging.gastos.tudominio.test": "preview" },
//   "env": { "production": { "API_ORIGEN": "https://api.gastos.tudominio.test", "ORIGEN_SECRETO": "…" },
//            "preview":    { "API_ORIGEN": "https://api.staging.gastos.tudominio.test", "ORIGEN_SECRETO": "…" } } }
import { randomUUID } from 'node:crypto';
import { existsSync, readFileSync, statSync, createReadStream } from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import { dirname, extname, join, normalize, resolve } from 'node:path';

const [salida, archivoEntornos] = process.argv.slice(2);
const entornos = JSON.parse(readFileSync(archivoEntornos, 'utf8'));
const { routes } = JSON.parse(readFileSync(join(salida, 'config.json'), 'utf8'));
const estaticos = join(salida, 'static');
const TIPOS = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.webmanifest': 'application/manifest+json',
  '.ico': 'image/x-icon',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.txt': 'text/plain',
};
const SALTO = [
  'connection',
  'keep-alive',
  'transfer-encoding',
  'upgrade',
  'proxy-connection',
  'te',
  'trailer',
];

const archivo = (ruta) => {
  const p = normalize(join(estaticos, decodeURIComponent(ruta)));
  if (!p.startsWith(estaticos)) return null;
  if (existsSync(p) && statSync(p).isFile()) return p;
  if (existsSync(join(p, 'index.html'))) return join(p, 'index.html');
  return null;
};

// $1, $nombre (grupos de src) y ${VAR}/$VAR (solo las variables de la lista "env" de la ruta o del transform)
function sustituir(plantilla, m, permitidas, env) {
  return plantilla.replace(/\$\{(\w+)\}|\$(\w+)/g, (todo, a, b) => {
    const k = a ?? b;
    if (/^\d+$/.test(k)) return m[Number(k)] ?? '';
    if (m.groups && k in m.groups) return m.groups[k] ?? '';
    if (permitidas?.includes(k) && k in env) return env[k];
    return todo; // como Vercel: si no está, se queda literal
  });
}

function enrutar(req) {
  const host = (req.headers.host ?? '').split(':')[0];
  const entorno = entornos.hosts[host];
  const env = entornos.env[entorno] ?? {};
  const url = new URL(req.url, `https://${host}`);
  let ruta = url.pathname;
  const cabeceras = {}; // de la respuesta, acumuladas por las rutas con "continue"
  const transformaciones = [];
  let fase = null;
  for (const r of routes) {
    if (r.handle) {
      if (r.handle === 'filesystem') {
        const f = archivo(ruta);
        if (f) return { tipo: 'archivo', f, cabeceras };
      }
      fase = r.handle;
      continue;
    }
    if (fase === 'error') continue; // se trata abajo
    const m = new RegExp(r.src).exec(ruta);
    if (!m) continue;
    for (const t of r.transforms ?? []) {
      const v = t.args === undefined ? undefined : sustituir(String(t.args), m, t.env, env);
      transformaciones.push({ ...t, valor: v });
    }
    for (const [k, v] of Object.entries(r.headers ?? {}))
      cabeceras[k.toLowerCase()] = sustituir(v, m, [], {});
    const destino = r.dest ? sustituir(r.dest, m, r.env, env) : null;
    if (r.continue) {
      if (destino) ruta = destino;
      continue;
    }
    if (destino && /^https?:\/\//.test(destino))
      return {
        tipo: 'proxy',
        destino,
        url,
        cabeceras,
        transformaciones,
        entorno,
      };
    if (r.status && !destino) return { tipo: 'estado', estado: r.status, cabeceras };
    if (destino) ruta = destino.split('?')[0];
    if (r.check && !archivo(ruta)) continue;
    const f = archivo(ruta);
    if (f) return { tipo: 'archivo', f, cabeceras, estado: r.status };
  }
  return { tipo: 'estado', estado: 404, cabeceras };
}

function proxy(req, res, d) {
  const destino = new URL(d.destino);
  for (const [k, v] of d.url.searchParams)
    if (!destino.searchParams.has(k)) destino.searchParams.append(k, v);
  const ip = req.socket.remoteAddress.replace(/^::ffff:/, '');
  const h = {};
  for (const [k, v] of Object.entries(req.headers))
    if (!SALTO.includes(k) && k !== 'host') h[k] = v;
  Object.assign(h, {
    host: destino.host, // el del ORIGEN (la API), no el de Vercel
    'x-forwarded-host': req.headers.host,
    'x-forwarded-proto': 'https',
    'x-forwarded-for': ip, // Vercel SOBRESCRIBE lo que mande el cliente (anti-spoofing)
    'x-real-ip': ip,
    'x-vercel-forwarded-for': ip,
    'x-vercel-id': `local::${randomUUID().slice(0, 8)}`,
  });
  for (const t of d.transformaciones) {
    if (t.type !== 'request.headers') continue;
    const k = t.target.key.toLowerCase();
    if (t.op === 'set') h[k] = t.valor;
    else if (t.op === 'delete') delete h[k];
    else if (t.op === 'append') h[k] = h[k] ? `${h[k]}, ${t.valor}` : t.valor;
  }
  const salidaReq = (destino.protocol === 'https:' ? https : http).request(
    destino,
    { method: req.method, headers: h, timeout: 120_000 },
    (r) => {
      const hs = { ...r.headers, ...d.cabeceras };
      for (const k of SALTO) delete hs[k];
      res.writeHead(r.statusCode, hs);
      r.pipe(res);
    },
  );
  salidaReq.on('timeout', () => salidaReq.destroy(new Error('ROUTER_EXTERNAL_TARGET_ERROR')));
  salidaReq.on('error', (e) => {
    if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain' });
    res.end(`ROUTER_EXTERNAL_TARGET_ERROR: ${e.message}`);
  });
  req.pipe(salidaReq);
}

const servidor = https.createServer(
  {
    // rutas relativas a entornos.json
    cert: readFileSync(resolve(dirname(archivoEntornos), entornos.cert)),
    key: readFileSync(resolve(dirname(archivoEntornos), entornos.clave)),
  },
  (req, res) => {
    const d = enrutar(req);
    const marca = `${req.method} ${req.headers.host}${req.url}`;
    if (d.tipo === 'proxy') {
      console.log(`${marca} → ${d.destino} [${d.entorno}]`);
      return proxy(req, res, d);
    }
    if (d.tipo === 'archivo') {
      const tipo = TIPOS[extname(d.f)] ?? 'application/octet-stream';
      const cache = d.cabeceras['cache-control'] ?? 'public, max-age=0, must-revalidate'; // el de Vercel
      console.log(`${marca} → ${d.f.slice(estaticos.length)} ${d.estado ?? 200}`);
      res.writeHead(d.estado ?? 200, {
        ...d.cabeceras,
        'content-type': tipo,
        'cache-control': cache,
      });
      return createReadStream(d.f).pipe(res);
    }
    console.log(`${marca} → ${d.estado}`);
    res.writeHead(d.estado, { ...d.cabeceras, 'content-type': 'text/plain' });
    res.end(`${d.estado}\n`);
  },
);
// Vercel no hace de proxy de WebSockets: la conexión se corta
servidor.on('upgrade', (req, socket) => {
  console.log(`UPGRADE ${req.headers.host}${req.url} → rechazado (Vercel no reenvía WebSockets)`);
  socket.end('HTTP/1.1 404 Not Found\r\n\r\n');
});
servidor.listen(entornos.puerto, entornos.ip ?? '127.0.0.1', () =>
  console.log(`vercel-local en https://${entornos.ip ?? '127.0.0.1'}:${entornos.puerto}`),
);
```

```bash
cd frontend
mkdir -p .vercel && echo '{"projectId":"_","orgId":"_","settings":{}}' > .vercel/project.json
npx --yes vercel@65.1.0 build --yes            # → .vercel/output (sin cuenta ni red hacia Vercel)
node ../infra/csp.mjs .vercel/output           # la CSP con los hashes de autoCsp, como al desplegar
sed -i 's/tudominio\.com/tudominio.test/g' .vercel/output/config.json    # la CSP, con los nombres del ensayo
NODE_EXTRA_CA_CERTS=caddy-root.crt node ../infra/local/vercel-local.mjs .vercel/output entornos.json
```

### Lo que se comprobó

Con los dos entornos desplegados por `desplegar.sh` (*staging* en 53 s y producción en 55 s, desde cero) y el recorrido de Playwright en Chromium:

| Qué | Cómo | Resultado |
|---|---|---|
| Login a través del *rewrite* | Producción, *staging* y una preview (`gastos-a1b2c3d4e-davids-projects.vercel.app`) | ✅ Los tres |
| *Cookie* de *refresh* | `context.cookies()` | `domain` = el host de la web, `path=/api/v1/auth/`, `httpOnly`, `secure`, `sameSite=Strict` |
| Recargar (F5) | `page.reload()` y luego `GET /api/v1/hogares/` | Sigue dentro; 200 |
| WebSocket directo | `page.on('websocket')` | `wss://api.gastos.tudominio.test/ws/notificaciones/…` → `{"tipo": "conectado", "no_leidas": 1}` |
| *Origin* no permitido | Una "preview" de **otro** proyecto (`otro-a1b2c3d4e-…`) | 4 intentos de socket, ninguno aceptado; la app funciona sin *real-time* |
| *Origins* uno a uno | `curl` con `Upgrade: websocket` contra *staging* | *staging* y la preview: **101**; producción, otro proyecto, sufijo `.evil.example`, sin *Origin*: **403** |
| WebSocket a través de "Vercel" | `curl` con `Upgrade` a `staging.gastos…/ws/` | 404: no pasa |
| Aislamiento | Usuario creado solo en *staging*; token de *staging* contra producción | Producción: 401 en el login y 401 con el token |
| API sin Vercel | `curl https://api.gastos…/api/v1/auth/refresh/`, con y sin un `X-Origen-Vercel` inventado | **403** los dos; `/health/ready/` 200; `/` 404 |
| IP real (*throttling*) | 6 logins fallidos desde la máquina (con un `X-Forwarded-For: 9.9.9.9` falso) y uno desde un contenedor | Máquina: `401 ×4, 429, 429`; el contenedor: **401** (otro contador). En los *logs*: `127.0.0.1` y `172.17.0.2`, nunca `9.9.9.9` |
| **Contraprueba** | El mismo, sin `header_up X-Forwarded-For` en el Caddyfile | El contenedor: **429** sin haber fallado nunca; los *logs*, con la IP del "Vercel" (`172.19.0.1`) para todos |
| *Cache* | `curl -D -` a cada tipo de archivo | `index.html`, rutas de Angular, `ngsw.json`, *manifest*: `no-cache`; `main-3NGIBP3R.js`: `immutable`; `chunk-ZZZZZZZZ.js` (no existe): **404 `no-store`** |
| CSP | La primera vuelta, con la CSP de `tudominio.com` | `Refused to connect to 'wss://api.gastos.tudominio.test/…'`: la CSP está activa y protege |
| Rotar el secreto de un entorno | Sondear *staging* cada 0,1 s mientras se despliega producción con otro secreto | 0 fallos de 169 con un archivo por entorno (con variables de entorno y `env_file`, 4 de 171: §7) |
| Memoria | `docker stats` en reposo | 1,91 GB producción + 1,93 GB *staging* + 13 MB Caddy, con el PostgreSQL de cada uno (§2.5) |

> 🔎 **Lo que el ensayo no puede decir de Vercel.** El emulador hace lo que dice la documentación; lo que no está documentado (el `Host` exacto que llega al origen, el tamaño máximo de una subida a través del *rewrite*) se comprueba con la cuenta de verdad: está en §13, con lo que tienes que ver.

> 🔎 **El *service worker* no se registra con certificados propios** (`An SSL certificate error occurred when fetching the script`): Chromium no lo permite aunque se ignoren los errores de certificado. En el ensayo da igual (la app funciona sin él); con Vercel, el certificado es de verdad.

---

## 13. Paso a paso con tus cuentas

Esto es lo que este módulo **no** ha podido hacer por ti: necesita tus cuentas de AWS, Vercel, Hostinger, Resend y GitHub. En cada paso, lo que tienes que ver; si ves otra cosa, para ahí.

**0. Herramientas** en tu Mac: `brew install terraform sops age awscli libpq` (Terraform 1.11 o más; probado con 1.17. `libpq` trae `psql`, para preparar Aurora) y el *plugin* de Session Manager de la CLI de AWS (`brew install --cask session-manager-plugin`). La CLI de Vercel no hace falta instalarla: los *scripts* usan `npx vercel@65.1.0`.

**1. AWS.**
1. La cuenta como en el módulo 68 (§3.1): plan gratuito, MFA en el *root*, tu usuario de IAM Identity Center y el presupuesto. El monitor de costes del módulo 86c lo sustituye después.
2. `aws configure sso --profile gastos` (región `eu-west-1`) y, en cada terminal, `export AWS_PROFILE=gastos`. Comprueba con `aws sts get-caller-identity`.
3. El *bucket* del estado: `infra/aws/crear-estado.sh`. Escribe `infra/terraform/estado.s3.hcl` con su nombre.
4. Aurora: `infra/aws/crear-aurora.sh`. Tienes que ver el *endpoint*, el motor, `{"MinCapacity": 0.0, "MaxCapacity": 4.0, "SecondsUntilAutoPause": 300}` y `copias: 7`.
5. Sus bases de datos y usuarios: `infra/aws/preparar-aurora.sh`. Tienes que ver `✅ gastos y estadisticas`, `✅ gastos_staging y estadisticas_staging` y el *host*, que va a `DB_HOST` y `DATABASE_URL` de `infra/entornos/*.env`. Si `psql` dice `PAM authentication failed`, tu usuario de IAM Identity Center no tiene permiso `rds-db:connect` para `postgres` (con `AdministratorAccess`, sí).

**1 bis. Si vienes del módulo 68.** Tu cuenta ya tiene recursos creados a mano, y algunos se llaman igual que los que crea Terraform. El `plan` del paso 5 no lo ve (Terraform solo conoce lo que está en su estado) y el `apply` del paso 6 fallaría con un error de nombre duplicado. Por eso, aquí y en este orden: los datos fuera de la máquina vieja, la máquina terminada y sus nombres libres.

| Del módulo 68 | Con qué choca | Qué hacer |
|---|---|---|
| La base de datos (el PostgreSQL de la máquina) | — | Copiarla a Aurora **ahora**: órdenes 1 a 3 de §7 («Pasar del Gastos que ya tienes desplegado») |
| La máquina | — | Terminarla después de la copia (`retirar-68.sh`) |
| El rol y el perfil de instancia `gastos-ec2` | `aws_iam_role.ec2` y `aws_iam_instance_profile.ec2` (`iam.tf`) | Borrarlos antes del paso 6 (`retirar-68.sh`) |
| El *security group* `gastos` | `aws_security_group.gastos` (`ec2.tf`) | Borrarlo antes del paso 6 (`retirar-68.sh`). No lo importes con `terraform import`: su regla del *port* 22 seguiría abierta, porque `ec2.tf` gestiona las reglas como recursos aparte |
| Su Elastic IP | — (Terraform reserva otra) | Liberarla: sin asociar también cuesta (módulo 68, §3.3) (`retirar-68.sh`) |
| El par de claves `gastos` | — | Borrarlo: en el 86 nadie entra por SSH (`retirar-68.sh`) |
| El *bucket* `gastos-archivos-<cuenta>` | — (los de Terraform llevan el entorno en el nombre) | Conservarlo hasta copiar los archivos, después del paso 6 (orden 4 de §7); luego, `aws s3 rb s3://gastos-archivos-<cuenta> --force` |
| El *bucket* `gastos-copias-<cuenta>` y los secretos `SERVIDOR_*` de GitHub | — | Borrarlos cuando producción funcione (paso 11): Aurora hace las copias y nadie entra por SSH |

Lo que se borra antes del `apply` lo hace un *script*, después de la copia (órdenes 1 a 3 de §7):

```bash
AWS_PROFILE=gastos infra/aws/retirar-68.sh   # pide escribir «retirar»
```

```bash
#!/usr/bin/env bash
# infra/aws/retirar-68.sh — lo que el módulo 68 creó a mano, fuera, ANTES del primer terraform apply (módulo 86).
# Terraform crea el rol y el perfil "gastos-ec2" y el security group "gastos" con los MISMOS nombres que el 68: el
# plan sale limpio (Terraform no conoce lo que no está en su estado) y el apply falla con un nombre duplicado. No se
# importan: el security group del 68 trae el puerto 22 abierto y el rol, su política de las copias.
# Antes de ejecutarlo: la copia de PostgreSQL de la máquina vieja, FUERA de ella (§7). Termina esa máquina.
#   AWS_PROFILE=gastos infra/aws/retirar-68.sh
# Solo toca recursos SIN la etiqueta gestionado=terraform (la que pone Terraform a todo lo suyo): ejecutarlo dos
# veces, o después del apply, no borra nada de lo del 86. Los buckets del 68 no se tocan (ver el final).
# shellcheck disable=SC2016 # las comillas invertidas de --query son literales de JMESPath, no del shell
set -euo pipefail
REGION="${REGION:-eu-west-1}"
export AWS_DEFAULT_REGION="$REGION"
del_68() { [[ $(aws "$@" --output text) != terraform ]]; } # ¿no tiene gestionado=terraform?

INSTANCIAS=$(aws ec2 describe-instances --filters Name=tag:Name,Values=gastos \
  Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[?!(Tags[?Key==`gestionado`].Value | [0] == `terraform`)].InstanceId' --output text)
echo "Se van a borrar: la máquina ${INSTANCIAS:-(ninguna)}, su Elastic IP, el rol y el perfil gastos-ec2,"
echo "el security group gastos y la clave SSH gastos (los del módulo 68)."
read -r -p "¿Tienes la copia de PostgreSQL fuera de la máquina? Escribe 'retirar' para seguir: " RESPUESTA
[[ $RESPUESTA == retirar ]] || { echo "Nada borrado."; exit 1; }

# 1. La máquina (y con ella, quien usa el perfil y el security group)
if [[ -n $INSTANCIAS ]]; then
  # shellcheck disable=SC2086
  aws ec2 terminate-instances --instance-ids $INSTANCIAS >/dev/null
  # shellcheck disable=SC2086
  aws ec2 wait instance-terminated --instance-ids $INSTANCIAS
fi

# 2. La Elastic IP: sin asociar también cuesta (módulo 68)
for EIP in $(aws ec2 describe-addresses --filters Name=tag:Name,Values=gastos \
  --query 'Addresses[?!(Tags[?Key==`gestionado`].Value | [0] == `terraform`)].AllocationId' --output text); do
  aws ec2 release-address --allocation-id "$EIP"
done

# 3. El perfil y el rol: primero sacar el rol del perfil y borrar sus políticas, si no IAM no deja borrarlos
if aws iam get-role --role-name gastos-ec2 >/dev/null 2>&1 &&
  del_68 iam list-role-tags --role-name gastos-ec2 --query 'Tags[?Key==`gestionado`].Value | [0]'; then
  if aws iam get-instance-profile --instance-profile-name gastos-ec2 >/dev/null 2>&1; then
    aws iam remove-role-from-instance-profile --instance-profile-name gastos-ec2 --role-name gastos-ec2 || true
    aws iam delete-instance-profile --instance-profile-name gastos-ec2
  fi
  for P in $(aws iam list-role-policies --role-name gastos-ec2 --query PolicyNames --output text); do
    aws iam delete-role-policy --role-name gastos-ec2 --policy-name "$P"
  done
  for P in $(aws iam list-attached-role-policies --role-name gastos-ec2 --query 'AttachedPolicies[].PolicyArn' --output text); do
    aws iam detach-role-policy --role-name gastos-ec2 --policy-arn "$P"
  done
  aws iam delete-role --role-name gastos-ec2
fi

# 4. El security group (el del puerto 22) y la clave SSH: en el 86 no hay SSH
for SG in $(aws ec2 describe-security-groups --filters Name=group-name,Values=gastos \
  --query 'SecurityGroups[?!(Tags[?Key==`gestionado`].Value | [0] == `terraform`)].GroupId' --output text); do
  aws ec2 delete-security-group --group-id "$SG"
done
aws ec2 delete-key-pair --key-name gastos >/dev/null 2>&1 || true

CUENTA=$(aws sts get-caller-identity --query Account --output text)
echo "✅ Retirado lo del módulo 68. Ya puedes hacer terraform apply."
echo "   Los buckets siguen ahí: gastos-archivos-$CUENTA se copia al de producción tras el apply (§7) y luego"
echo "   se borra a mano, como gastos-copias-$CUENTA (aws s3 rb s3://… --force)."
```

- **Solo lo que no es de Terraform**: cada recurso se filtra por la etiqueta `gestionado=terraform`, la que `default_tags` pone a todo lo de este módulo. Ejecutarlo dos veces, o después del `apply`, no borra nada del 86.
- **En este orden**, porque AWS no deja otro: la máquina primero (mientras existe, usa el perfil y el *security group*); del rol, primero sacarlo del perfil y quitarle sus políticas, o IAM no deja borrarlo.
- **Pide confirmación** con la pregunta de la copia: sin ella, terminar la máquina se lleva la base de datos. Entre este paso y la primera producción (paso 11), Gastos no está en línea (ya lo estaba desde el `stop` de la orden 1).
- **Los *buckets* no los toca**: el de los archivos hace falta hasta después del paso 6, y el *script* lo recuerda al acabar.

Lo que tienes que ver: `✅ Retirado lo del módulo 68. Ya puedes hacer terraform apply.` y ningún error. `aws iam get-role --role-name gastos-ec2` da `NoSuchEntity` y `aws ec2 describe-security-groups --group-names gastos`, `InvalidGroup.NotFound`: los nombres están libres para Terraform.

**2. Hostinger.** En [hpanel.hostinger.com/profile/api](https://hpanel.hostinger.com/profile/api) crea un *token* de API. `export HOSTINGER_API_TOKEN=…` en la terminal donde vayas a usar Terraform (no lo guardes en ningún archivo del repositorio). Confirma que tu dominio usa los *nameservers* de Hostinger (§3).

**3. Vercel.** *Account Settings → Tokens → Create*, con el alcance (*scope*) de tu equipo. `export VERCEL_API_TOKEN=…`. El ***slug*** del equipo es el que aparece en tus URLs (`vercel.com/<slug>`). Instala la **app de Vercel en GitHub** para tu repositorio (te lo pide Vercel la primera vez que conectas uno): sin ella, Terraform no puede enlazar `git_repository` (en el plan *Hobby*, el repositorio tiene que ser de tu usuario, no de una organización de GitHub).

**4. Los secretos.**
1. Las claves de age (§8) y sus públicas en `.sops.yaml`.
2. `infra/secretos/staging.env` y `produccion.env` desde la plantilla, con **valores distintos** en cada uno. Si vienes del módulo 83, las claves de Django y de los JWT de tu `.env` pueden pasar tal cual a `produccion.env` (así nadie pierde la sesión); `ORIGEN_SECRETO` y la contraseña de RabbitMQ, nuevos. `GHCR_TOKEN`: en GitHub, *Settings → Developer settings → Fine-grained tokens*, con **solo** *Packages: read*.
3. `sops encrypt -i` los dos, `git add` y comprueba con `git diff --cached` que solo se ven `ENC[…]`.
4. A SSM: `infra/aws/subir-secretos.sh staging` y `infra/aws/subir-secretos.sh produccion`. Comprueba **los nombres**, nunca los valores: `aws ssm get-parameters-by-path --path /gastos/staging/ --query 'Parameters[].Name'`.
5. Cambia `tudominio.com`, `tu-usuario-de-github`, `tu@email.com` y `tu-equipo-de-vercel` en `infra/entornos/*.env` y en `frontend/vercel.json` (la CSP).

**5. Terraform: el primer `plan`**, con `encendida = false` (la máquina, después).

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars        # rellénalo
terraform init -backend-config=estado.s3.hcl
terraform providers lock -platform=darwin_arm64 -platform=linux_amd64   # el lock, para tu Mac y para el CI
export TF_VAR_origen_secreto_produccion=$(sops decrypt --extract '["ORIGEN_SECRETO"]' ../secretos/produccion.env)
export TF_VAR_origen_secreto_staging=$(sops decrypt --extract '["ORIGEN_SECRETO"]' ../secretos/staging.env)
terraform plan
```

Lo que tienes que ver: `will be created` para la Elastic IP, el *security group*, los roles, los *buckets*, el proveedor OIDC de GitHub, el proyecto de Vercel con sus dominios y variables, y los cuatro registros DNS. **Ningún `will be destroyed`**. Ninguna `aws_instance` (está apagada).

**6. `terraform apply`.** Al terminar, `terraform output`:
- `ip`: la Elastic IP. En Hostinger, los dos `A` apuntan ahí, y **los registros de siempre, intactos**. `dig` (§3) desde tu Mac.
- `buckets_archivos` y `aurora_endpoint`: a `S3_BUCKET` y `DB_HOST`/`DATABASE_URL` de cada `infra/entornos/*.env`. Haz *commit*.
- Si vienes del módulo 68: los archivos, del *bucket* viejo al de producción (orden 4 de §7).
- `github`: los dos valores para las variables de GitHub (paso 7). `vercel_project_id` y `vercel_team_id`, también.
- En Vercel → el proyecto → *Settings → Domains*: `gastos.tudominio.com` y `staging.gastos.tudominio.com` con ***Valid Configuration*** (cuando el DNS se propague).

**7. GitHub.** *Settings → Environments*:

| *Environment* | Secretos | Protección |
|---|---|---|
| `preview` | `VERCEL_TOKEN` | — |
| `staging` | `VERCEL_TOKEN`, y los de la prueba de humo (ejercicio 1) | *Deployment branches*: `main` |
| `produccion` | `VERCEL_TOKEN` | ***Required reviewers***: tú. *Deployment branches and tags*: etiquetas `v*` |

Ni una clave de AWS, ni SSH, ni de age. Y en *Settings → Secrets and variables → Actions → Variables* (del repositorio, no secretas): `VERCEL_ORG_ID` (`vercel_team_id`), `VERCEL_PROJECT_ID`, `DOMINIO`, `AWS_REGION` (`eu-west-1`), `AWS_ROL_DESPLIEGUE` y `AWS_BUCKET_DESPLIEGUES` (de `terraform output github`).

> ⚠️ **Lo que esta separación NO separa: la máquina.** El rol `gastos-despliegue` se lo da AWS a los *jobs* de `staging` **y** de `produccion`, y puede mandar órdenes a la única máquina, que tiene los dos entornos. El *job* `backend` de `staging.yml` no pide aprobación y se dispara con cada *merge* a `main`: un cambio malicioso en `desplegar-por-ssm.sh` que llegue a `main` podría mandar **cualquier** orden a la máquina (Run Command ejecuta como `root`) y, con el rol de la máquina, leer los secretos de producción de SSM o entrar en la base de datos de producción. OIDC y SSM quitan las credenciales de larga duración; no separan entornos que comparten máquina. Cómo se cierra, de menos a más:
>
> - **Un rol de despliegue por entorno** (cada uno con la condición `sub` de **su** *environment*) **y un documento de SSM propio**, en vez de `AWS-RunShellScript`: un documento que solo acepta un parámetro (la versión, con su expresión regular) y solo ejecuta `desplegar-desde-ssm.sh` en el directorio de **su** entorno. El rol de *staging* podría desplegar *staging*, y nada más.
> - **Una máquina por entorno**, cada una con su rol (sus *buckets*, sus parámetros de SSM, sus usuarios de Aurora). Con máquinas bajo demanda, *staging* solo existe mientras pruebas: cuesta poco más.
> - **Una cuenta de AWS por entorno** (AWS Organizations), que es lo que hace una empresa: ni un permiso mal escrito cruza de una a otra.
>
> En este módulo se queda una máquina, y lo decimos: para un proyecto personal es un riesgo aceptado, no un descuido. Lo que no vale es creer que el *environment* de GitHub lo separa.

> 🔎 **Ojo con el plan de GitHub.** Según su documentación, los *environments* con secretos y reglas de ramas en un repositorio **privado** necesitan GitHub Pro, Team o Enterprise, y los ***required reviewers* en un repositorio privado solo existen en Enterprise**: con Free, Pro o Team, solo en repositorios **públicos**. Opciones: (a) **repositorio público**, lo más sencillo para un proyecto de aprendizaje: los secretos están cifrados con SOPS y en GitHub no hay ninguno de la app; (b) privado con **Pro**: *environments* sí, pero la aprobación pasa a ser un `workflow_dispatch` (el botón *Run workflow*: lanzarlo a mano **es** la aprobación); (c) privado con **Free**: sin *environments*, y entonces la condición `sub` del rol de AWS tiene que ser la rama o la etiqueta (`repo:<tu repo>:ref:refs/heads/main`, `…:ref:refs/tags/v*`) en lugar del *environment*.

**8. La máquina.** `encendida = true` en `terraform.tfvars` y `terraform apply`: la `m7i-flex.large` y la asociación de la IP. La primera vez no hay paquetes en S3, así que el arranque solo prepara Docker. Entra con `$(terraform output -raw consola)` (Session Manager: sin SSH) y comprueba `sudo -u ubuntu docker ps` y el final de `/var/log/cloud-init-output.log`. Si vienes del módulo 68, la base de datos ya está en Aurora y los archivos en su *bucket* (pasos 1 bis y 6): el primer despliegue de producción (paso 11) los usa tal cual.

**9. El primer *staging*.** Abre un PR con cualquier cambio. Tienes que ver: el CI y el *workflow* Preview a la vez; en el PR, el comentario `🔍 Preview: https://gastos-…-tu-equipo.vercel.app` y el botón *View deployment*. Al abrirla, Vercel te pide iniciar sesión (está protegida). **Mira la URL**: `gastos-` + 9 letras o cifras + `-tu-equipo.vercel.app` es lo que acepta el WebSocket de *staging* (§6). Si la tuya tuviera otra forma, la preview funciona pero sin *real-time* (en *DevTools*, el socket se cierra al abrirse): ajusta `patron_previews()` a lo que veas, con su test. Haz *merge*: CI → Staging (tres *jobs*). En `https://staging.gastos.tudominio.com`, entra (con un usuario de *staging*: créalo registrándote ahí), recarga y mira en *DevTools → Network → WS* el socket a `wss://api.staging.gastos.tudominio.com`.

**10. Comprobaciones que solo puedes hacer con Vercel de verdad** (en *staging*):

| Qué | Cómo | Lo que tienes que ver |
|---|---|---|
| El `Host` que llega a Caddy | Si entras, es el de la API | Si Vercel mandara el suyo, Caddy no encontraría el sitio (respuesta vacía) o Django daría 400 (`DisallowedHost`) |
| La IP real | `terraform output consola` (Session Manager) y `cd /opt/gastos/staging && docker compose logs web \| tail` mientras navegas | **Tu** IP, no una de Vercel |
| Sin *cache* en la API | *DevTools*: la cabecera `x-vercel-cache` de las respuestas de `/api` | `MISS` o `BYPASS`, nunca `HIT` |
| Subir un ticket grande | Un PDF o una foto de ~9 MB desde la web | 202. La documentación no da un límite de tamaño para los *rewrites* externos (sí para las funciones: 4,5 MB); si vieras 413, la salida es subir directamente al *bucket* con una URL firmada (*presigned* `PUT`), con CORS en el *bucket* para tus orígenes |
| La API sin Vercel | `curl -X POST https://api.staging.gastos.tudominio.com/api/v1/auth/refresh/` | `403 La API se usa a traves de la web` |
| Un secreto mal puesto | Si el 9 falla con 403 en todas las *requests* | `ORIGEN_SECRETO` de Vercel ≠ el de SSM: repite el paso 5 con el de SOPS y `version_secretos` + 1, o `subir-secretos.sh` y despliega |
| Aurora con IAM | `curl https://api.staging.gastos.tudominio.com/health/ready/` | `{"db": "ok", …}`: la web abre conexiones con su *token*. Un `PAM authentication failed` en los *logs* es un usuario sin `rds_iam` (paso 1) o sin `rds-db:connect` en el rol (`terraform apply`) |
| La máquina, desechable | `encendida = false` y `apply`; luego `true` y `apply` | La IP no cambia, y en unos minutos `https://staging.gastos…` vuelve **sola**, con tus datos (el *log* del arranque: `/var/log/cloud-init-output.log`) |
| Estadísticas tras recrear la máquina | Después de la fila anterior, crea un movimiento y mira el panel de estadísticas | El total lo incluye: la *projection* sigue en Aurora y el *outbox* publica en los *topics* nuevos (§2.10) |
| Aurora en pausa | Con la máquina destruida, 10 minutos | En la consola de RDS, la métrica `ServerlessDatabaseCapacity` a **0**; la primera *request* al encender tarda un par de segundos más |

**11. La primera producción.** `git tag v1.0.0 <commit de staging> && git push --tags`. En *Actions → Producción*, el *job* `imagenes` pasa solo y `backend` dice ***Waiting for review***: apruébalo. Al final, el paso "La web llega a la API" imprime `{"detail":"Sin sesión."}`. Comprueba `https://gastos.tudominio.com`, el login, F5, el socket, y que **tu web de siempre** (`https://tudominio.com`, `www`) sigue como estaba. Si vienes del módulo 68, con los tickets viejos ya con su foto: borra los dos *buckets* del 68 (`aws s3 rb s3://gastos-archivos-<cuenta> --force` y lo mismo con `gastos-copias-<cuenta>`) y los secretos `SERVIDOR_*` de GitHub.

**12. El correo** (§11): Resend → *Add domain*, los valores en `terraform.tfvars`, `terraform apply`, *Verify* en Resend y el correo de prueba.

**13. Al terminar de practicar**: `encendida = false` y `terraform apply`. La máquina desaparece; la IP, Aurora (que se pausa a los 5 minutos), los *buckets* y lo desplegado (`actual.tar`) se quedan. La próxima vez, `true` y `apply`, y en unos minutos todo está como lo dejaste.

---

## 14. La alternativa sin dominio: Duck DNS

Si no tienes dominio, todo funciona con un subdominio gratuito de [Duck DNS](https://www.duckdns.org) para la API y las URLs `*.vercel.app` para la web. Lo que cambia:

| | Con dominio propio (este módulo) | Con Duck DNS |
|---|---|---|
| Web | `gastos.tudominio.com`, `staging.gastos.…` | `gastos-tunombre.vercel.app` (dominio del proyecto en Vercel) y `gastos-staging-tunombre.vercel.app` (con `vercel alias set`) |
| API | `api.gastos.…`, `api.staging.gastos.…` | `gastos-api-tunombre.duckdns.org`, `gastos-api-staging-tunombre.duckdns.org` |
| DNS | Hostinger, con Terraform | `infra/duckdns.sh` (Duck DNS no tiene *provider*: una URL con tu *token*); sin `dns.tf` ni `correo.tf` |
| Web y API, ¿mismo *site*? | Sí | **No**: `duckdns.org` y `vercel.app` están en la *Public Suffix List*. Con el *rewrite* da igual (la *cookie* es de la web); un día sin *rewrite*, sería *cross-site* |
| CSP, `WS_ORIGENES`, `ALLOWED_HOSTS` | Nombres de tu dominio | Los de Vercel y Duck DNS |
| Certificados | Vercel y Let's Encrypt | Igual (Caddy + Let's Encrypt funcionan con Duck DNS; como está en la PSL, los límites de Let's Encrypt cuentan por subdominio) |
| Correo | Desde `gastos.tudominio.com`, con SPF/DKIM/DMARC | Sin dominio no hay DKIM ni DMARC propios: el remitente sería una dirección de Gmail o la de pruebas del proveedor, y los correos acaban en *spam* (o solo llegan a ti) |

```bash
#!/usr/bin/env bash
# infra/duckdns.sh — la ALTERNATIVA sin dominio propio (módulo 86): apunta tus subdominios de Duck DNS a la EC2.
# Duck DNS no tiene provider de Terraform: se actualiza con una URL. Una vez, con la Elastic IP (terraform
# output ip): es la misma aunque la máquina se destruya y se cree otra.
#   DUCKDNS_TOKEN=… ./infra/duckdns.sh gastos-api-tunombre,gastos-api-staging-tunombre 203.0.113.10
set -euo pipefail
SUBDOMINIOS="${1:?Uso: $0 sub1,sub2 [ip]  (sin .duckdns.org)}"
IP="${2:-}"                                     # vacía: Duck DNS usa la IP desde la que llamas
: "${DUCKDNS_TOKEN:?Falta DUCKDNS_TOKEN (está en https://www.duckdns.org al iniciar sesión)}"

respuesta=$(curl -fsS --get "https://www.duckdns.org/update" \
  --data-urlencode "domains=$SUBDOMINIOS" --data-urlencode "token=$DUCKDNS_TOKEN" --data-urlencode "ip=$IP")
if [ "$respuesta" != "OK" ]; then                 # Duck DNS responde 200 también cuando falla: "KO"
  echo "❌ Duck DNS respondió '$respuesta' (¿token o subdominio mal?)" >&2
  exit 1
fi
echo "✅ $SUBDOMINIOS → ${IP:-la IP de este equipo}"
```

```bash
DUCKDNS_TOKEN=… ./infra/duckdns.sh gastos-api-tunombre,gastos-api-staging-tunombre "$(terraform -chdir=infra/terraform output -raw ip)"
```

🔎 **Duck DNS responde 200 también cuando falla** (con el texto `KO`): el *script* comprueba el texto, no solo el código (probado con un `curl` simulado que devuelve `OK` y `KO`).

---

## 15. Qué cambiaría en una empresa

| Aquí | En empresa | Por qué |
|---|---|---|
| Una máquina y un clúster de Aurora con dos entornos | **Cuentas separadas** por entorno (AWS Organizations), cada una con su red, su base de datos y sus roles | Un fallo, un pico o un error de permisos en *staging* no puede tocar producción |
| *Staging* recibe cada *merge* | Además, **entornos efímeros** por PR (*backend* incluido), con datos sintéticos | Probar cambios de API antes del *merge* |
| Previews en `*.vercel.app` | *Preview Deployment Suffix* (`*.preview.empresa.com`) y API directa con CORS | Todo el mismo *site*; sin un salto por la CDN |
| SOPS + age → Parameter Store | Secrets Manager (o Vault) con rotación automática, y quizá sin SOPS: los secretos se crean y se rotan allí | Rotación sin intervención y auditoría de cada lectura |
| OIDC → SSM Run Command con `AWS-RunShellScript` | Un documento de SSM propio, un rol por entorno, o despliegue por *pull* (Argo CD, Flux) en Kubernetes | El *pipeline* de *staging* no puede mandar cualquier orden a producción (§13, paso 7) |
| `VERCEL_TOKEN` en GitHub | OIDC también hacia Vercel, si el proveedor lo admite | Ni un *token* de larga duración en el CI |
| Terraform desde tu Mac | Terraform en el CI (`plan` en cada PR, `apply` al aprobar: Atlantis, HCP Terraform), con detección de *drift* | Nadie cambia la infraestructura sin revisión |
| Caddy en la máquina | Un *load balancer* gestionado (ALB (*Application Load Balancer*)) + WAF (*Web Application Firewall*); la CDN (CloudFront) delante también de la API | Varias máquinas detrás; protección DDoS |
| Una máquina bajo demanda | Un grupo de *autoscaling* o contenedores gestionados (ECS Fargate) | Más máquinas con carga, y ninguna que mantener |
| Aprobación manual | *Canary* o *blue-green* con métricas (módulo 84) que deciden solas | Menos riesgo por despliegue, sin depender de una persona |

---

## ✅ Resultado del módulo

*Gastos* se despliega como en un equipo: cada PR tiene su preview en Vercel contra *staging*; cada *merge* que pasa el CI llega a *staging* (API en la EC2, web en `staging.gastos.tudominio.com`); y una etiqueta, **con tu aprobación**, lleva a producción **las mismas *images*** que probó *staging*. Los dos entornos comparten máquina y puerta (un Caddy con dos *hostnames*) y clúster de Aurora, pero no bases de datos, usuarios ni claves. **No hay una sola contraseña de base de datos ni clave de AWS o SSH**: Aurora entra con IAM, la máquina usa su rol, GitHub entra con OIDC y despliega por SSM. La infraestructura (la máquina, sus permisos, S3, el acceso de GitHub, Vercel, DNS y correo) es código revisable y con tests, y la máquina es desechable: se destruye al terminar y la siguiente se levanta sola con la última versión. Los secretos, archivos cifrados con su historial que llegan a la máquina por SSM. Y la web y su API siguen siendo, para el navegador, una sola: mismo origen, la *cookie* de siempre, la IP real para el *throttling*, el WebSocket directo con los orígenes justos, la CSP y la *cache* bien puestas. Y con las trampas de esta topología a la vista: un *preset* que serviría HTML como JavaScript, un Kafka que no arranca con poca memoria, un *bind mount* que no ve los cambios, un registro de entorno que cortaría al otro si fuera por variables (§7) y un *provider* con la documentación por delante de su versión.

## ❌ Errores típicos

- **Subir `NUM_PROXIES` en vez de controlar `X-Forwarded-For`**: con Caddy tal como viene no cambia nada (a Django solo le llega una IP, la de Vercel); y si para que lleguen dos haces que Caddy se fíe de la cabecera que recibe, la IP del cliente la elige quien llama directo a tu servidor.
- **Fiarse del `X-Real-IP` sin comprobar que viene de Vercel**: cualquiera puede mandarlo. El secreto entre Vercel y Caddy es lo que lo hace fiable.
- **Aceptar `*.vercel.app` (o un patrón con la rama) como origen**: cualquiera puede publicar ahí.
- **Un dominio de Vercel sin rama para *staging***: se asigna solo a cada despliegue de producción.
- **Dejar que Vercel cachee la API** (desde 2026 respeta el `Cache-Control` del origen por defecto).
- **Un `CNAME` y otros registros con el mismo nombre** (el SPF del correo en `gastos.tudominio.com`): el DNS no lo permite.
- **Pulsar *Reset DNS Records* en Hostinger**, o editar los registros de `@` y `www`: la web de siempre deja de funcionar.
- **Datos en la máquina "desechable"**: un `apply` con `encendida = false` se los lleva. Todo lo que importa, en Aurora o en S3.
- **Una clave de AWS en los secretos de GitHub** en vez de OIDC: vale hasta que alguien la revoque, y se puede usar desde fuera del CI.
- **La condición `sub` del rol OIDC con un comodín** (`repo:usuario/*`, o sin `environment:`): cualquier rama, o cualquier repositorio tuyo, despliega en producción.
- **Pasar un secreto en la línea de órdenes** (`aws ssm put-parameter --value …`): queda en el historial y en `ps`.
- **Olvidar `--deletion-protection` en Aurora**: PITR no te salva de borrar el clúster entero.
- **Confirmar que "el rol es de mínimo privilegio" sin mirar las acciones que no admiten recurso** (`*`): justifícalas una a una, como en `github.tf`.
- **El estado de Terraform en el portátil**, o en un *bucket* público.
- **Hacer *commit* de un `infra/secretos/*.env` sin cifrar**: borrarlo después no lo saca del historial (rota todos los valores).
- **La clave de age en GitHub o en la máquina**: quien la tenga descifra todo el historial de secretos. Aquí, solo la tienen personas.
- **Construir otra vez al etiquetar**: lo que llega a producción no es lo que probaste.
- **Montar un archivo suelto en un contenedor que luego se recarga** (`caddy reload`): un editor lo sustituye y el contenedor sigue viendo el viejo.
- **Enviar correo desde el dominio raíz de la marca** o desde un buzón personal.

## 🏋️ Ejercicio

Cuatro mejoras de **operación**: lo que separa "está desplegado" de "lo puedo operar tranquilo".

1. **Una prueba de humo tras cada despliegue a *staging*.** Un test de Playwright contra *staging* **de verdad** que compruebe lo que solo existe ahí: login a través del *rewrite*, la *cookie* en el dominio de la web, el WebSocket **directo** a la API y que la sesión sobrevive a F5. *Staging* está protegido por Vercel: ¿cómo entra el test sin tu sesión? ¿Y cómo evitas que el secreto de paso viaje también a tu API?
2. ***Staging* con los datos de producción, anonimizados.** Un *script* que copie la base de datos de producción a *staging* y quite todo lo que identifique a alguien, conservando lo que hace útil probar con datos reales. Que sea **imposible** ejecutar la anonimización en producción. Pista: ¿qué más hay en *staging* que depende de su base de datos y quedaría desfasado (módulo 85)?
3. **Rotar una clave de age.** Alguien que tenía la clave de *staging* deja el equipo. Rótala y comprueba que la vieja ya no descifra el archivo. ¿Basta con eso?
4. **Rotar el secreto de Vercel sin 403.** `ORIGEN_SECRETO` está en dos sitios: en el `.env` del entorno (Caddy lo exige) y en la variable de Vercel (Vercel lo manda). Si cambias uno antes que el otro, la web recibe 403 hasta que el segundo se actualiza. Haz que durante el cambio valgan los dos, y escribe los pasos de la rotación.

<details>
<summary>Solución</summary>

### 1. Prueba de humo contra *staging*

Otra configuración de Playwright, sin servidores locales (la del módulo 82 arranca Django y `ng serve`):

```typescript
// frontend/playwright.despliegue.config.ts
import { defineConfig, devices } from '@playwright/test';

/**
 * Prueba de humo contra un entorno YA desplegado (módulo 86, ejercicio 1): staging tras cada despliegue.
 *   HUMO_URL=https://staging.gastos.tudominio.com HUMO_EMAIL=… HUMO_PASSWORD=… \
 *   VERCEL_AUTOMATION_BYPASS_SECRET=… npx playwright test -c playwright.despliegue.config.ts
 * Sin servidores locales (no hay webServer): todo es el entorno de verdad, Vercel, Caddy y Django.
 */
export default defineConfig({
  testDir: 'e2e-despliegue',
  workers: 1,
  retries: 1, // la red de verdad puede fallar una vez; dos seguidas, no
  reporter: process.env['CI'] ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env['HUMO_URL'],
    locale: 'es-ES',
    trace: 'retain-on-failure',
    // Solo para ensayarlo en local (certificados propios y nombres .test); en el CI, vacíos
    ignoreHTTPSErrors: !!process.env['HUMO_LOCAL'],
    launchOptions: {
      ...(process.env['CHROMIUM_PATH'] ? { executablePath: process.env['CHROMIUM_PATH'] } : {}),
      args: process.env['HUMO_RESOLVER']
        ? [`--host-resolver-rules=${process.env['HUMO_RESOLVER']}`]
        : [],
    },
  },
});
```

```typescript
// frontend/e2e-despliegue/humo.spec.ts
import { expect, test } from '@playwright/test';

/**
 * Lo que solo se puede comprobar con el entorno de verdad (módulo 86, ejercicio 1): el rewrite de Vercel,
 * la cookie de refresh a través de él, Caddy con su secreto y el WebSocket DIRECTO a la API.
 * Usuario propio de la prueba (HUMO_EMAIL), sin datos de nadie: en staging, créalo una vez.
 */
test('login, recargar, la API y el WebSocket en el entorno desplegado', async ({
  page,
  context,
}) => {
  const { HUMO_EMAIL, HUMO_PASSWORD, VERCEL_AUTOMATION_BYPASS_SECRET: bypass } = process.env;
  test.skip(!HUMO_EMAIL || !HUMO_PASSWORD, 'Faltan HUMO_EMAIL y HUMO_PASSWORD');

  // Las previews y staging están protegidas (Vercel Authentication): una cookie de paso, una sola vez.
  // Por la URL y no como cabecera de todas las peticiones: así el secreto no viaja también a la API.
  if (bypass) {
    await page.goto(`/?x-vercel-protection-bypass=${bypass}&x-vercel-set-bypass-cookie=true`);
  }

  const conectado = new Promise<string>((listo) =>
    page.on('websocket', (ws) =>
      ws.on('framereceived', ({ payload }) => {
        if (String(payload).includes('"conectado"')) listo(ws.url());
      }),
    ),
  );

  await page.goto('/login');
  await page.getByLabel('Email').fill(HUMO_EMAIL!);
  await page.getByLabel('Contraseña').fill(HUMO_PASSWORD!);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).not.toHaveURL(/login/);

  const web = new URL(page.url()).hostname;
  const refresh = (await context.cookies()).find((c) => c.name === 'refresh');
  expect(refresh, 'la cookie de refresh llega a través del rewrite').toMatchObject({
    domain: web,
    path: '/api/v1/auth/',
    httpOnly: true,
    secure: true,
  });

  const socket = new URL(await conectado);
  expect(socket.hostname, 'el WebSocket va directo a la API, no a Vercel').not.toBe(web);

  await page.reload(); // la sesión vuelve solo con la cookie
  await expect(page).not.toHaveURL(/login/);
  await expect(page.getByRole('heading').first()).toBeVisible();
});
```

- **Vercel *Protection Bypass for Automation*** (disponible en todos los planes): un secreto por proyecto que salta la protección. La documentación propone mandarlo como cabecera en `extraHTTPHeaders`, pero esa cabecera iría en **todas** las *requests*, también en las de `/api` que Vercel reenvía a tu VM. Por eso se usa **una vez**, en la URL, con `x-vercel-set-bypass-cookie=true`: Vercel responde con una *cookie* de paso y lo demás viaja limpio.
- **Un usuario propio para la prueba** (`HUMO_EMAIL`): créalo una vez en *staging*. Nada de usuarios reales.
- **`HUMO_LOCAL` y `HUMO_RESOLVER`** solo existen para ensayarlo en local; en el CI van vacíos.

El secreto, con Terraform, y el paso en `staging.yml`:

```hcl
# infra/terraform/vercel.tf (lo que añade el ejercicio 1)
# Ejercicio 1: la llave para que la prueba de humo de GitHub Actions entre en staging (protegido con Vercel
# Authentication). terraform output -raw vercel_bypass → secreto VERCEL_AUTOMATION_BYPASS_SECRET del environment staging
resource "vercel_project_protection_bypass" "humo" {
  project_id = vercel_project.gastos.id
  note       = "Prueba de humo de GitHub Actions (staging.yml)"
}
```

```hcl
# infra/terraform/outputs.tf (lo que añade el ejercicio 1)
output "vercel_bypass" {
  description = "Para GitHub (environment staging): secreto VERCEL_AUTOMATION_BYPASS_SECRET"
  value       = vercel_project_protection_bypass.humo.secret
  sensitive   = true
}
```

```yaml
# .github/workflows/staging.yml (lo que añade el ejercicio 1)
      # Ejercicio 1: la prueba de humo, contra staging de verdad (Vercel → Caddy → Django y el WebSocket)
      - name: Prueba de humo
        working-directory: frontend
        env:
          HUMO_URL: https://staging.gastos.${{ vars.DOMINIO }}
          HUMO_EMAIL: ${{ secrets.HUMO_EMAIL }}
          HUMO_PASSWORD: ${{ secrets.HUMO_PASSWORD }}
          VERCEL_AUTOMATION_BYPASS_SECRET: ${{ secrets.VERCEL_AUTOMATION_BYPASS_SECRET }}
        run: |
          npm ci
          npx playwright install --with-deps chromium
          npx playwright test -c playwright.despliegue.config.ts
      - name: Informe si la prueba de humo falla
        if: failure()
        uses: actions/upload-artifact@v6
        with:
          name: humo-staging
          path: frontend/test-results/
          retention-days: 7
```

🔎 **Probado contra el ensayo** (§12), con *staging* de verdad detrás del "Vercel" local: `1 passed (2.5s)`. **Contraprueba**: apuntando a la "preview de otro proyecto" (`otro-a1b2c3d4e-…`), el login funciona pero el WebSocket se rechaza y el test **falla** esperando el `conectado`. Es justo lo que tiene que detectar.

### 2. *Staging* con datos de producción, anonimizados

El comando de Django, que **solo** funciona con `ENTORNO=staging` (lo pone el `.env` del entorno en el contenedor):

```python
# backend/core/management/commands/anonimizar.py
"""Staging con datos de producción, sin datos personales (módulo 86, ejercicio 2).

    docker compose run --rm web python manage.py anonimizar --si      # SOLO con ENTORNO=staging en el .env

Lo usa infra/staging-desde-produccion.sh justo después de restaurar en staging la copia de producción.
Quita lo que identifica a alguien (emails, nombres, IBAN, notas, texto de los tickets, notificaciones y
auditoría) y lo que no debe viajar de un entorno a otro (sesiones, refresh tokens, el outbox de eventos, los
intentos de login y las respuestas guardadas de Idempotency-Key).
Los importes, fechas, categorías y conceptos se quedan: es lo que hace útil probar con datos de verdad.

Una lista que se queda vieja en cuanto un módulo añade un modelo es justo lo que no puede pasar aquí: por eso
TRATADOS y SIN_DATOS_PERSONALES clasifican TODOS los modelos con texto, y un test falla si aparece uno nuevo sin
decidir qué se hace con él (core/tests/management/commands/test_anonimizar.py).
Todos los usuarios quedan con la misma contraseña (la que diga STAGING_PASSWORD) para poder entrar como ellos.
"""

import os

from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import CharField, F, Value
from django.db.models.functions import Cast, Concat
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from core.models import Adjunto, ClaveIdempotencia, RegistroAuditoria
from eventos.models import EventoPendiente
from finanzas.models import Cuenta, Movimiento
from hogares.models import Hogar, Invitacion
from importaciones.models import Importacion
from notificaciones.models import Notificacion
from tickets.models import Ticket
from usuarios.models import Usuario

# Lo que este comando cambia o borra…
TRATADOS = {
    "usuarios.Usuario",
    "hogares.Invitacion",
    "hogares.Hogar",
    "finanzas.Cuenta",
    "finanzas.Movimiento",
    "tickets.Ticket",
    "importaciones.Importacion",
    "core.Adjunto",
    "core.ClaveIdempotencia",
    "core.RegistroAuditoria",
    "notificaciones.Notificacion",
    "eventos.EventoPendiente",
    "axes.AccessAttempt",
    "axes.AccessFailureLog",
    "axes.AccessLog",
}
# …y lo que se queda tal cual, con el motivo
SIN_DATOS_PERSONALES = {
    "finanzas.Categoria": "nombres de categoría (Comida, Ocio…)",
    "finanzas.Comercio": "catálogo de comercios (nombre y NIF de empresas)",
    "tickets.LineaTicket": "descripción de lo comprado: como el concepto de un movimiento",
    "importaciones.FilaImportacion": "concepto del banco: como el de un movimiento",
    "informes.InformeMensual": "ruta del PDF (el archivo no viaja: staging tiene su almacenamiento)",
    "django_celery_beat.CrontabSchedule": "horarios de las tareas periódicas",
    "django_celery_beat.PeriodicTask": "tareas periódicas y sus argumentos (sin datos de usuarios)",
}


def _con_id(prefijo: str, sufijo: str = ""):
    return Concat(Value(prefijo), Cast(F("id"), CharField()), Value(sufijo))


class Command(BaseCommand):
    help = "Anonimiza una copia de producción restaurada en staging (módulo 86)"

    def add_arguments(self, parser):
        parser.add_argument("--si", action="store_true", help="Confirmo que esta base de datos es una COPIA")

    def handle(self, *args, si, **options):
        # La comprobación que importa: el .env del entorno. En producción, este comando no hace nada.
        if (entorno := os.environ.get("ENTORNO")) != "staging":
            raise CommandError(f"Solo en staging (ENTORNO=staging). Aquí ENTORNO={entorno!r}")
        if not si:
            raise CommandError("Sobrescribe datos de todos los usuarios. Para hacerlo: --si")
        clave = os.environ.get("STAGING_PASSWORD")
        if not clave or len(clave) < 12:
            raise CommandError("Falta STAGING_PASSWORD (12 caracteres o más): será la contraseña de todos")

        with transaction.atomic():
            # update() en bloque: sin signals (ni auditoría ni eventos por cada fila) y en segundos
            usuarios = Usuario.objects.update(
                email=_con_id("usuario", "@staging.invalid"), nombre=_con_id("Usuario "), password=make_password(clave)
            )
            Invitacion.objects.update(email=_con_id("invitado", "@staging.invalid"))
            Hogar.objects.update(nombre=_con_id("Hogar "))
            Cuenta.objects.exclude(iban="").update(iban="")
            Movimiento.objects.exclude(notas="").update(notas="")
            Ticket.objects.update(texto_ocr="", datos_ia={}, nombre_original=_con_id("ticket-", ".jpg"))
            Importacion.objects.update(nombre_original=_con_id("extracto-", ".csv"), error="")
            Adjunto.objects.update(nombre=_con_id("adjunto-"))
            borrados = {
                "notificaciones": Notificacion.objects.all().delete()[0],
                "auditoría": RegistroAuditoria.objects.all().delete()[0],
                "sesiones": Session.objects.all().delete()[0],
                "refresh tokens": OutstandingToken.objects.all().delete()[0],  # y su lista negra (CASCADE)
                "outbox": EventoPendiente.objects.all().delete()[0],  # los de producción, publicados o no
                # Módulo 29: los intentos de login de django-axes guardan el email y la IP de quien lo intentó
                "intentos de login": AccessAttempt.objects.all().delete()[0]
                + AccessFailureLog.objects.all().delete()[0]
                + AccessLog.objects.all().delete()[0],
                # Las respuestas guardadas para repetir un POST (módulo 39): llevan el cuerpo, con lo que se escribió
                "claves de idempotencia": ClaveIdempotencia.objects.all().delete()[0],
            }
        self.stdout.write(f"{usuarios} usuarios anonimizados; borrado: {borrados}")
        self.stdout.write("Siguiente: publicar_estado (staging tiene topics nuevos) y reconstruir las estadísticas")
```

```python
# backend/core/tests/management/commands/test_anonimizar.py
"""Módulo 86, ejercicio 2: anonimizar en staging una copia de producción."""

import pytest
from django.contrib.auth import authenticate
from django.core.management import CommandError, call_command
from django.http import HttpRequest

from conftest import CuentaFactory, MembresiaFactory, MovimientoFactory
from core.models import RegistroAuditoria
from hogares.models import Invitacion
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
CLAVE = "clave-de-staging-123"


@pytest.fixture
def datos_reales():
    m = MembresiaFactory(usuario__email="ana.garcia@gmail.com", usuario__nombre="Ana García", hogar__nombre="Casa Ana")
    cuenta = CuentaFactory(hogar=m.hogar, iban="ES9121000418450200051332")
    mov = MovimientoFactory(cuenta=cuenta, concepto="MERCADONA", notas="regalo para Luis", importe=-23)
    Invitacion.objects.create(hogar=m.hogar, email="luis@gmail.com", invitado_por=m.usuario)
    Notificacion.objects.create(usuario=m.usuario, tipo="informe_listo", titulo="Tu informe, Ana")
    RegistroAuditoria.objects.create(
        usuario=m.usuario, accion="crear", objeto=mov, representacion=str(mov), cambios={"notas": mov.notas}
    )
    return m, mov


def test_anonimiza_y_conserva_lo_util(datos_reales, monkeypatch):
    m, mov = datos_reales
    monkeypatch.setenv("ENTORNO", "staging")
    monkeypatch.setenv("STAGING_PASSWORD", CLAVE)
    call_command("anonimizar", "--si")

    m.usuario.refresh_from_db()
    m.hogar.refresh_from_db()
    mov.refresh_from_db()
    assert m.usuario.email == f"usuario{m.usuario.pk}@staging.invalid" and m.usuario.nombre == f"Usuario {m.usuario.pk}"
    assert m.hogar.nombre == f"Hogar {m.hogar.pk}"
    assert mov.cuenta.__class__.objects.get(pk=mov.cuenta_id).iban == ""
    assert mov.notas == "" and mov.concepto == "MERCADONA" and mov.importe == -23  # lo útil, intacto
    assert Invitacion.objects.get().email.endswith("@staging.invalid")
    assert not Notificacion.objects.exists() and not RegistroAuditoria.objects.exists()
    # django-axes (módulo 29) cuenta los intentos por petición: authenticate() necesita una
    assert authenticate(HttpRequest(), email=m.usuario.email, password=CLAVE) == m.usuario  # se puede entrar como él


@pytest.mark.parametrize("entorno", [None, "produccion"])
def test_fuera_de_staging_no_hace_nada(datos_reales, monkeypatch, entorno):
    if entorno:
        monkeypatch.setenv("ENTORNO", entorno)
    else:
        monkeypatch.delenv("ENTORNO", raising=False)
    monkeypatch.setenv("STAGING_PASSWORD", CLAVE)
    with pytest.raises(CommandError, match="Solo en staging"):
        call_command("anonimizar", "--si")
    assert datos_reales[0].usuario.__class__.objects.filter(email="ana.garcia@gmail.com").exists()


def test_pide_confirmacion_y_una_clave_de_verdad(datos_reales, monkeypatch):
    monkeypatch.setenv("ENTORNO", "staging")
    monkeypatch.setenv("STAGING_PASSWORD", CLAVE)
    with pytest.raises(CommandError, match="--si"):
        call_command("anonimizar")
    monkeypatch.setenv("STAGING_PASSWORD", "corta")
    with pytest.raises(CommandError, match="STAGING_PASSWORD"):
        call_command("anonimizar", "--si")


def test_cada_modelo_con_texto_esta_clasificado():
    """Un modelo nuevo con texto (CharField, TextField, JSONField, archivos) tiene que estar en TRATADOS o en
    SIN_DATOS_PERSONALES. Si no, staging recibiría sus datos tal cual sin que nadie lo decidiera."""
    from django.apps import apps
    from django.conf import settings
    from django.db import models

    from core.management.commands.anonimizar import SIN_DATOS_PERSONALES, TRATADOS

    con_texto = (models.CharField, models.TextField, models.JSONField, models.FileField, models.BinaryField)
    nuestras = {a.split(".")[0] for a in settings.INSTALLED_APPS if not a.startswith(("django.", "rest_framework"))}
    sin_clasificar = sorted(
        m._meta.label
        for m in apps.get_models()
        if m._meta.app_label in nuestras
        and any(isinstance(f, con_texto) and not f.choices for f in m._meta.get_fields())
        and m._meta.label not in TRATADOS | SIN_DATOS_PERSONALES.keys()
    )
    assert sin_clasificar == [], f"Decide en anonimizar.py qué se hace con: {sin_clasificar}"
```

- **`TRATADOS` y `SIN_DATOS_PERSONALES` clasifican todos los modelos con texto**, también los de *apps* de terceros: django-axes guarda el email y la IP de cada intento de *login* (módulo 29), y `ClaveIdempotencia`, el cuerpo de cada `POST` repetible (módulo 39). Una lista que nadie vigila se queda vieja: el módulo que añade un modelo con datos de personas tendría que acordarse de ponerlo aquí, y si se olvida, *staging* recibe esos datos tal cual sin que nadie lo decida. `test_cada_modelo_con_texto_esta_clasificado` lo impide: recorre los modelos de las *apps* del proyecto y falla con el nombre del que falte, así que el CI se pone en rojo hasta que alguien decide qué se hace con él (contraprueba: sin `"core.ClaveIdempotencia"` en `TRATADOS`, falla con `assert ['core.ClaveIdempotencia'] == []`).
- **`update()` en bloque**: sin *signals* (ni una fila de auditoría ni un evento por usuario) y en segundos.
- **Qué se queda**: importes, fechas, categorías y conceptos. Lo que hace útil un *staging* con datos de verdad (rendimiento con 50.000 movimientos, gráficas reales). Los conceptos **pueden** contener nombres ("Bizum a Luis"): si tus datos los tienen, añade una regla.
- **Qué se va además de lo personal**: sesiones y *refresh tokens* (los de producción no valen en *staging*, que tiene otra `JWT_PRIVATE_KEY`), el *outbox* (eventos de producción que el *relay* de *staging* publicaría), los intentos de *login* y las respuestas guardadas de `Idempotency-Key`.

Y el *script* que lo orquesta en la EC2 (llega en el paquete de cada despliegue):

```bash
#!/usr/bin/env bash
# infra/staging-desde-produccion.sh — staging con los datos de producción, anonimizados (módulo 86, ejercicio 2).
# En la EC2:  /opt/gastos/staging/infra/staging-desde-produccion.sh
# Staging se queda SIN sus datos actuales. Producción solo se lee (pg_dump no bloquea a nadie).
# Las dos bases de datos están en Aurora (mismo clúster): pg_dump y pg_restore en un contenedor de PostgreSQL 17,
# cada uno con el token de IAM de SU usuario (el rol de la máquina puede pedir los dos).
set -euo pipefail
cd "$(dirname "$0")/.."                           # /opt/gastos/staging
grep -qx 'ENTORNO=staging' .env || { echo "❌ Esto se ejecuta en el directorio de STAGING"; exit 1; }
valor() { grep -E "^$1=" "$2" | tail -n 1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//; s/^"(.*)"$/\1/'; }
HOST=$(valor DB_HOST .env)
REGION=$(valor AWS_REGION .env)
token() { aws rds generate-db-auth-token --region "$REGION" --hostname "$HOST" --port 5432 --username "$1"; }
PG() { # $1 = usuario (y base de datos, que se llama igual); el resto, la orden
  local usuario=$1; shift
  docker run --rm -i -e PGPASSWORD="$(token "$usuario")" postgres:17 "$@" \
    --dbname="host=$HOST port=5432 user=$usuario dbname=$usuario sslmode=verify-full sslrootcert=system"
}
COPIA=$(mktemp /tmp/staging-desde-produccion.XXXXXX)
trap 'rm -f "$COPIA"' EXIT
APP="web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor"

echo "▶ Copia de producción"
# Sin dueños ni permisos: en staging los roles se llaman distinto (gastos_staging)
PG gastos pg_dump --format=custom --no-owner --no-privileges > "$COPIA"
echo "▶ Staging, parado y restaurado"
# shellcheck disable=SC2086
docker compose stop $APP
PG gastos_staging pg_restore --clean --if-exists --no-owner --no-privileges < "$COPIA"
docker compose run --rm migrate                   # staging puede ir por delante de producción
docker compose run --rm web python manage.py anonimizar --si
echo "▶ Kafka de staging: los topics viejos tienen movimientos que ya no existen"
K="docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092"
for topic in gastos.movimientos gastos.membresias; do
  $K --delete --if-exists --topic "$topic"
done
until ! $K --list | grep -qx 'gastos.movimientos\|gastos.membresias'; do sleep 1; done  # el borrado es asíncrono
docker compose run --rm topics
docker compose run --rm estadisticas-api python -m estadisticas.reconstruir --si
echo "▶ Arriba, y los eventos de lo que ahora hay"
# shellcheck disable=SC2086
docker compose up -d --no-deps $APP
docker compose exec -T web python manage.py publicar_estado
echo "✅ Staging con los datos de producción (anonimizados). Todos entran con STAGING_PASSWORD."
```

- **`migrate` después de restaurar**: *staging* puede ir una versión por delante de producción.
- **Kafka**: los *topics* compactados de *staging* guardan movimientos de **su** base de datos anterior, que ya no existen (sin *tombstone*). Se borran y se recrean, se reconstruye la proyección (módulo 85) y `publicar_estado` publica lo que ahora hay.
- **`STAGING_PASSWORD`**: una línea más en `infra/secretos/staging.env` (está en la plantilla).
- **Con Aurora, `pg_dump` y `pg_restore` en un *container* de PostgreSQL 17**, cada uno con el *token* de IAM de **su** usuario: el rol de la máquina puede pedir los dos (y eso, otra vez, es el límite de compartir máquina: §13, paso 7). `--no-owner --no-privileges`, porque en *staging* los roles se llaman distinto.

🔎 **Probado en el ensayo** (con un PostgreSQL por entorno en *containers*, §12): 40 s; *staging* pasa a tener los 2018 movimientos de producción, `usuario1@staging.invalid` (y el usuario que solo existía en *staging*, desaparecido), producción intacta (`demo@example.com`), la proyección de estadísticas **reconstruida con 2018** movimientos y el login con `STAGING_PASSWORD` a través del "Vercel" local. Borró 2019 filas del *outbox*: los eventos de producción, publicados o no. Tests: 5 nuevos (también que en producción, o sin `ENTORNO`, no hace nada, y que cada modelo con texto está clasificado: `5 passed` contra el código del 88c).

### 3. Rotar una clave de age

~~~~markdown
## Rotar una clave de age (módulo 86, ejercicio 3)

Cuando alguien deja el equipo o una clave pudo filtrarse. La clave de un entorno solo la tienen las personas que editan sus secretos: ni GitHub ni la máquina (que los lee de SSM).

```bash
age-keygen -o staging-nueva.txt                       # la clave nueva del entorno (pública en la 2ª línea)
# .sops.yaml: la pública vieja de staging → la nueva
sops updatekeys -y infra/secretos/staging.env         # quién puede descifrar (con tu clave personal)
sops rotate -i infra/secretos/staging.env             # y una clave de datos nueva
# la privada nueva, al gestor de contraseñas; luego bórrala del disco
```

La clave vieja ya no descifra el archivo nuevo, **pero sí todas sus versiones anteriores en git**. Si se filtró, rota también los secretos que contiene (los valores), no solo la clave.
~~~~

🔎 **Comprobado** con claves de prueba en un repositorio de git: tras `updatekeys` + `rotate`, la clave vieja da `at least one key has to be successful, but none were`; la nueva descifra. Pero `git show HEAD~1:infra/secretos/staging.env | sops decrypt` con la **vieja** sigue funcionando: el historial no se reescribe. **No basta** si la clave pudo filtrarse: hay que cambiar los **valores** (contraseñas, claves, el secreto de Vercel), que es lo que realmente protegía.

### 4. Rotar el secreto de Vercel sin 403

El problema es el de cualquier credencial compartida entre dos sistemas: no se pueden cambiar los dos a la vez. La salida de siempre es un periodo en el que **valen las dos**. En el `Caddyfile`, el *matcher* acepta un cuarto argumento, en una segunda línea `header` con el mismo campo (Caddy combina con OR los valores del mismo campo):

```text
# infra/Caddyfile (en el snippet (api))
	@vercel {
		path /api/* /estadisticas/* …
		header X-Origen-Vercel {args[2]}
		header X-Origen-Vercel {args[3]}
	}
```

Y `desplegar.sh` lo rellena con `ORIGEN_SECRETO_ANTERIOR` si existe (si no, el mismo secreto otra vez):

```bash
# infra/desplegar.sh (paso 1)
  SECRETO=$(valor ORIGEN_SECRETO)
  # Vacío, Caddy dejaría pasar la cabecera vacía (o un valor por defecto conocido): la API, abierta sin Vercel
  [ -n "$SECRETO" ] || { echo "❌ ORIGEN_SECRETO vacío en el .env de $ENTORNO: no se despliega" >&2; exit 1; }
  ANTERIOR_SECRETO=$(valor ORIGEN_SECRETO_ANTERIOR || true) # si no está, grep falla: con set -e, el script pararía
  printf '# Generado por desplegar.sh (%s): no lo edites\n%s {\n\timport api web-%s:8000 estadisticas-%s:8000 %s %s\n}\n' \
    "$ENTORNO" "$API_HOST" "$ENTORNO" "$ENTORNO" "$SECRETO" "${ANTERIOR_SECRETO:-$SECRETO}" > "../edge/caddy/entornos/$ENTORNO.caddy"
```

La rotación, en tres despliegues:

1. En `infra/secretos/<entorno>.env` (con `sops edit`): el valor actual pasa a `ORIGEN_SECRETO_ANTERIOR` y uno nuevo (`openssl rand -hex 32`) a `ORIGEN_SECRETO`. Despliega: Caddy acepta los dos, y Vercel sigue mandando el viejo.
2. `terraform apply` con el secreto nuevo y `version_secretos` + 1 (§9). Vercel empieza a mandar el nuevo, y vuelve a desplegar la web para que lo use.
3. Quita `ORIGEN_SECRETO_ANTERIOR` y despliega: el viejo deja de valer.

Lo que hay que tener en cuenta:

- **El `|| true` no es decorativo.** `valor` es un `grep` en una tubería, y con `set -euo pipefail` una clave que no está hace fallar la sustitución y para el script. Probado con un `.env` con y sin `ORIGEN_SECRETO_ANTERIOR`: con ella, `nuevo viejo`; sin ella, `nuevo nuevo`.
- **El paso 3 es el que se olvida**, y entonces el secreto viejo vale para siempre. Que el *runbook* lo ponga como paso, con fecha.
- **Sin ejecutar contra Caddy**: que varios valores de un campo de `header` se combinen con OR es el comportamiento documentado del *matcher*. Compruébalo en *staging* en el paso 1 de la primera rotación, llamando directo a la API con cada secreto: `curl -X POST -H "X-Origen-Vercel: $SECRETO" https://api.staging.gastos.tudominio.com/api/v1/auth/refresh/` (con `SECRETO=$(sops decrypt --extract '["ORIGEN_SECRETO"]' infra/secretos/staging.env)`, y lo mismo con `ORIGEN_SECRETO_ANTERIOR`). Con los dos tiene que contestar Django (`{"detail":"Sin sesión."}`); con otro valor, Caddy (`403 La API se usa a traves de la web`).

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>¿Cómo despliegas un <i>frontend</i> en una CDN y la API en otro servidor sin CORS?</summary>

Con un *rewrite* (o *reverse proxy*) en la CDN: el navegador pide `/api/...` a la misma web, y la CDN lo reenvía a la API. Para el navegador es el mismo origen: sin CORS, y la *cookie* `HttpOnly` de *refresh* sigue siendo de la web con `SameSite=Strict`. A cambio, hay un salto más y dos *proxies* delante de Django: hay que decidir de quién te fías para la IP del cliente. Lo elegí sobre llamar a la API directamente porque las previews viven en `*.vercel.app`, y ahí la *cookie* sería *cross-site*.
</details>

<details>
<summary>Detrás de varios <i>proxies</i>, ¿cómo sabes la IP real del cliente?</summary>

Confiando solo en las cabeceras que pone el último *proxy* de confianza, y haciendo que ese *proxy* solo se fíe de quien debe. Vercel sobrescribe `X-Forwarded-For` y manda `X-Real-IP`; Caddy exige un secreto que solo conoce Vercel y, con él, deja en `X-Forwarded-For` **una** IP, la de `X-Real-IP`. Django usa `NUM_PROXIES = 1`. Subir `NUM_PROXIES` a 2 no arregla nada: Caddy no se fía del `X-Forwarded-For` que recibe, así que a Django solo le llega la IP de Vercel. Y si le dices que se fíe (`trusted_proxies`, abierto a cualquiera porque las IPs de Vercel cambian), quien llame directo al servidor con una cabecera inventada elige su IP: lo comprobé con la función que usa el *throttling* de DRF.
</details>

<details>
<summary>¿Cómo validas el <i>Origin</i> de un WebSocket cuando la web y la API están en dominios distintos?</summary>

Con una lista explícita de orígenes (la web de producción, la de *staging*) y, para las previews, un patrón acotado a **mi** proyecto y **mi** equipo de Vercel, con el formato documentado de sus URLs, escapado y con *fullmatch*. Nunca `*.vercel.app`, y tampoco el formato con el nombre de la rama, porque un equipo con un *slug* parecido puede encajar. Además, el socket se autentica con un ticket de un solo uso pedido con el JWT, no con una *cookie*: el *Origin* es una segunda barrera contra el *cross-site WebSocket hijacking*.
</details>

<details>
<summary>¿Cómo organizas <i>staging</i> y producción con pocos recursos?</summary>

Mismo código de despliegue y mismo `compose`, distinto `.env`: dos proyectos de Compose con su Redis, su Kafka y su red, detrás de un único *reverse proxy* con un *hostname* por entorno, y las bases de datos en el mismo clúster de Aurora, cada entorno con la suya y sus usuarios (a cada base de datos solo se conecta su dueño). Secretos distintos (un token de *staging* da 401 en producción). Medí la memoria: unos 1,9 GB por entorno, así que en una máquina de 8 GB *staging* lleva todo lo que lleva producción, con un techo menor para Kafka. Y dije el límite: el rol de la máquina y el de despliegue son de los dos entornos. En empresa, una cuenta por entorno.
</details>

<details>
<summary>¿Qué significa <i>build once, deploy many</i> y cómo lo haces?</summary>

Que el artefacto que llega a producción es exactamente el que se probó antes. Cada *merge* construye *images* con la etiqueta del *commit* (`sha-1a2b3c4`) y las despliega en *staging*; la etiqueta de versión no construye nada: copia esa *image* como `1.4.0` (`docker buildx imagetools create`) y la despliega. Si el *commit* no pasó por *staging*, la *image* no existe y el despliegue se para.
</details>

<details>
<summary>¿Dónde guardas los secretos y cómo llegan al servidor?</summary>

Cifrados con SOPS y age en el propio repositorio, un archivo por entorno: es la fuente, con historial y revisión (el PR dice *qué* cambió, no el valor). Desde mi ordenador, un *script* los sube a SSM Parameter Store como `SecureString`, y la máquina los lee con su rol al desplegar y genera el `.env`. Ni GitHub ni la máquina tienen la clave de age, y muchos "secretos" ni existen: Aurora entra con IAM, S3 y SQS con el rol, y GitHub con OIDC. Riesgo que digo: si se filtra una clave de age, el historial entero es legible, así que hay que rotar los valores, no solo la clave. En empresa, Secrets Manager o Vault con rotación automática.
</details>

<details>
<summary>¿Qué precauciones tomas con Terraform sobre una máquina que tiene datos?</summary>

La mejor precaución es que la máquina **no** tenga datos: los saqué a Aurora y S3, y la máquina se destruye y se crea con `apply` (y se levanta sola con la última versión). Lo que sí guarda algo lleva `prevent_destroy`: la Elastic IP (el DNS apunta ahí) y los *buckets* de archivos; Aurora, `--deletion-protection` y copias continuas. Además: leer el `plan` buscando `must be replaced` y `will be destroyed`; el estado remoto en S3, privado, con versiones y bloqueo (`use_lockfile`); los secretos como atributos *write-only* con variables *ephemeral* para que no queden en el estado. Y tests con *providers* simulados (`terraform test` con `mock_provider`) para comprobar la lógica sin credenciales.
</details>

<details>
<summary>¿Cómo se conecta tu aplicación a la base de datos sin contraseña?</summary>

Con autenticación IAM de Aurora. El usuario de PostgreSQL tiene el rol `rds_iam`, y el rol de IAM de la máquina tiene `rds-db:connect` para **ese** usuario. Para cada conexión nueva, boto3 firma en local un *token* de 15 minutos con las credenciales temporales del rol, y se usa como contraseña, con TLS verificado. En Django lo hace un *backend* pequeño que hereda el de PostgreSQL: con el *pool* de psycopg el *token* se pide en la clase de conexión, porque el *pool* abre conexiones mucho después de leer la configuración. No hay contraseña que guardar, rotar ni filtrar.
</details>

<details>
<summary>¿Cómo despliega tu CI en AWS sin guardar claves?</summary>

Con OIDC: el *workflow* pide a GitHub un *token* firmado que dice qué repositorio y qué *environment* es, y STS (*Security Token Service*) lo cambia por credenciales de una hora de un rol cuya política de confianza solo acepta mi repositorio y mis *environments*. Con ellas sube el paquete (sin secretos) a S3 y manda a la máquina un SSM Run Command, que baja el paquete, lee los secretos de SSM con el rol de la máquina y despliega. Sin SSH ni el *port* 22. El límite que digo: ese rol sirve a *staging* y a producción y `AWS-RunShellScript` acepta cualquier orden; lo siguiente sería un rol por entorno con un documento de SSM propio que solo acepte la versión.
</details>

<details>
<summary>Tu máquina de producción se destruye cada noche. ¿Cómo es posible?</summary>

Porque no guarda nada que no se pueda rehacer: los datos están en Aurora (que se pausa sola sin conexiones) y en S3; Redis, RabbitMQ y Kafka son de paso. Terraform la crea con un *user data* que instala Docker y levanta la última versión desplegada de cada entorno, que el CI deja en S3; la IP es una Elastic IP que no se destruye, así que el DNS no cambia. Además de ahorrar, prueba cada día que la infraestructura se puede reconstruir desde cero.
</details>

<details>
<summary>¿Qué cabeceras de <i>cache</i> pones a una SPA y por qué?</summary>

Los archivos con *hash* en el nombre, `immutable` y un año: el nombre cambia con el contenido. `index.html`, el manifiesto y el *service worker*, `no-cache`: son los que dicen qué versión cargar y se revalidan siempre. Y un archivo con *hash* que no existe tiene que dar **404**, nunca `index.html`: si no, el navegador guarda HTML como si fuera ese JS. Ojo con el *preset* de Angular de Vercel, que añade su propio *fallback*: se ve en la configuración que genera `vercel build`.
</details>

<details>
<summary>¿Por qué no envías el correo de la app desde un buzón normal ni desde tu dominio principal?</summary>

Porque la reputación de envío va por dominio y por remitente: un fallo de la app (mil correos de golpe, rebotes) castigaría el correo de la empresa. Uso un subdominio solo para la app (`gastos.tudominio.com`) y un proveedor transaccional, con SPF, DKIM y DMARC, que gestiona rebotes y bajas y tiene API y *webhooks*. Lo compruebo con las cabeceras `Authentication-Results` (`spf=pass dkim=pass dmarc=pass`). Un buzón normal sirve para recibir, por ejemplo `soporte@`.
</details>
