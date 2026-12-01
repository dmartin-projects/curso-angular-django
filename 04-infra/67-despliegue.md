# 67 · Puesta en producción: lista de comprobación (*deployment checklist*) completa

> **Objetivo:** reunir en un solo sitio todo lo que hace falta para que la aplicación funcione **de forma fiable** en producción: *settings* de Django, servidor (*hardening* básico de Linux), copias de seguridad (*backups*) **y su restauración** (*restore*), *monitoring* (errores, disponibilidad o *uptime*, *periodic tasks*), *logs*, operación diaria y cómo crecer (*scaling*) cuando una VM se quede pequeña.
>
> **Documentación oficial:** [Deployment checklist de Django](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/) · [pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html) · [Celery: daemonización y operación](https://docs.celeryq.dev/en/stable/userguide/daemonizing.html) · [Ubuntu: firewall (ufw)](https://ubuntu.com/server/docs/how-to/security/firewalls/) · [unattended-upgrades](https://ubuntu.com/server/docs/how-to/software/automatic-updates/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es la lista de comprobación detallada de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Gastos lleva un mes en producción y "funciona". Ninguna de estas cosas se ve en una demo, y todas pasan:

1. **`DEBUG = True` se quedó puesto.** Un error 500 enseña a cualquiera el *traceback*, las *settings* y parte del código.
2. **Alguien prueba contraseñas por SSH** a las 4 de la mañana. Y PostgreSQL tiene su *port* publicado "para conectarme desde casa".
3. **El disco de la VM se llena** de *logs* y PostgreSQL deja de escribir. Te enteras porque te escribe un usuario.
4. **La copia de seguridad nocturna dejó de ejecutarse hace tres semanas.** Nadie lo notó: no falló nada, simplemente no corrió.
5. **El día que la necesitas, la copia no se puede restaurar** (o la tenías en la misma VM que acaba de desaparecer).

Producción no es "la app responde": es **que siga respondiendo, que te enteres cuando no, y que puedas recuperarte**. Este módulo es la lista de comprobación: *settings* de Django (§1), el servidor (*hardening*, §2), *backups* **y su *restore*** (§3), *monitoring* (§4), *logs* (§5), operación (§6) y *scaling* (§7).

### La idea en una imagen

![Quién vigila qué en producción y dónde están las copias](img/67-vigilancia.svg)

- **Tres vigilantes, tres preguntas distintas.** ***Uptime monitoring*** (UptimeRobot): "¿responde la web, vista desde fuera?". ***Error tracking*** (Sentry): "¿ha fallado algo dentro?". ***Dead man's switch*** (Healthchecks.io): "¿ha corrido lo que tenía que correr?".
- **El último es el que se olvida.** Sentry solo ve lo que se ejecuta y falla; un *cron* que no arranca no lanza ninguna excepción. Por eso el *script* hace un *ping* **al terminar bien**, y es la **ausencia** del *ping* lo que dispara el aviso.
- ***Backups* fuera de la VM** (R2/S3). Si la VM desaparece, las copias que estaban dentro desaparecen con ella.
- **Un *firewall* (ufw) con tres *ports***: 22 (SSH, solo con clave), 80 y 443. Y cuidado: los `ports:` de Docker se saltan ufw (§2), por eso solo el *proxy* publica.

![Un dead man's switch avisa cuando el ping no llega](img/67-deadman.svg)

Piénsalo como el pastillero de un abuelo: no te preocupa que se tome una pastilla de más (eso lo verías), te preocupa el día que **no** la toma. Alguien tiene que mirar el hueco vacío.

| | *Backup* | *Restore* |
|---|---|---|
| Qué es | Hacer la copia (`pg_dump`) | Volver a tener una base de datos funcionando con ella (`pg_restore`) |
| Cuándo | Cada noche, automático | Cuando hace falta… y **ensayado antes** |
| Si nunca lo pruebas… | Crees que estás protegido | Descubres que la copia está vacía, corrupta o en un formato que no sabes cargar |

### Pruébalo (1): `check --deploy`, las *settings* de producción en 20 líneas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/67-check/`, fuera de la biblioteca y de Gastos. Crea ahí `check_deploy.py` con el código de abajo y ejecútalo con los dos comandos. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# check_deploy.py: los ajustes de desarrollo, ¿valen para producción?
import sys
import django
from django.conf import settings
from django.core.management import call_command

PROD = "--prod" in sys.argv
settings.configure(
    DEBUG=not PROD,
    SECRET_KEY="dev" if not PROD else "k8Z1rUq0yN3bT6vXcE9wLmA2sJ5pH7dF4gK0tR8uY1iO3eW6qZ9xC2vB5nM7lP0aS4dF",
    ALLOWED_HOSTS=["gastos.example.com"],
    MIDDLEWARE=["django.middleware.security.SecurityMiddleware",
                "django.middleware.csrf.CsrfViewMiddleware",
                "django.middleware.clickjacking.XFrameOptionsMiddleware"],
    SECURE_SSL_REDIRECT=PROD, SESSION_COOKIE_SECURE=PROD, CSRF_COOKIE_SECURE=PROD,
    SECURE_HSTS_SECONDS=3600 if PROD else 0, SECURE_HSTS_INCLUDE_SUBDOMAINS=PROD,
    SILENCED_SYSTEM_CHECKS=["security.W021"],          # HSTS preload: decisión consciente (§1)
)
django.setup()
call_command("check", "--deploy")
```

```bash
uv run --with 'django==6.1.*' python check_deploy.py 2>&1 | cut -c1-110
uv run --with 'django==6.1.*' python check_deploy.py --prod
```

```text
WARNINGS:
?: (security.W004) You have not set a value for the SECURE_HSTS_SECONDS setting. If your entire site is served
?: (security.W008) Your SECURE_SSL_REDIRECT setting is not set to True. Unless your site should be available o
?: (security.W009) Your SECRET_KEY has less than 50 characters, less than 5 unique characters, or it's prefixe
?: (security.W016) You have 'django.middleware.csrf.CsrfViewMiddleware' in your MIDDLEWARE, but you have not s
?: (security.W018) You should not have DEBUG set to True in deployment.

System check identified 5 issues (0 silenced).

System check identified no issues (1 silenced).       ← con --prod
```

### Pruébalo (2): una copia que sí has restaurado

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/67-restaurar/`, fuera de la biblioteca y de Gastos, con Docker Desktop arrancado. Crea ahí `ensayo.sh` con el código de abajo y ejecútalo con `bash ensayo.sh`: arranca dos PostgreSQL de usar y tirar (`prod` y `restaurar`), deja la copia en `copia.dump` y borra los dos *containers* al acabar (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
#!/usr/bin/env bash
# ensayo.sh: copia de "producción" y restauración en un PostgreSQL vacío
set -euo pipefail
docker run -d --name prod -e POSTGRES_PASSWORD=x postgres:17 >/dev/null
docker run -d --name restaurar -e POSTGRES_PASSWORD=x postgres:17 >/dev/null
# pg_isready y no un sleep: la imagen arranca un servidor temporal, lo para y arranca el de verdad
for c in prod restaurar; do until docker exec $c pg_isready -h 127.0.0.1 -q; do sleep 1; done; done
docker exec prod psql -U postgres -qc "create table movimiento(id serial, importe numeric);
  insert into movimiento(importe) select -random()*100 from generate_series(1, 218);"

docker exec prod pg_dump -U postgres --format=custom --no-owner > copia.dump        # la copia
ls -lh copia.dump | awk '{print "copia:", $5}'
docker exec -i restaurar pg_restore -U postgres -d postgres --no-owner < copia.dump  # el ensayo

for db in prod restaurar; do
  echo "$db: $(docker exec $db psql -U postgres -tAc 'select count(*), round(sum(importe), 2) from movimiento')"
done
docker rm -f prod restaurar >/dev/null
```

```text
copia: 5.1K
prod: 218|-10938.74
restaurar: 218|-10938.74
```

Lo que tienes que ver:

- **`check --deploy` es la lista de comprobación de Django**: cada aviso tiene un código (`W004`, `W018`…) que puedes buscar en la documentación. En la CI de Gastos se ejecuta con `--fail-level WARNING`: un aviso rompe el *build* (módulo 66).
- **Silenciar un aviso es una decisión, no un truco**: `security.W021` (HSTS *preload*) se silencia porque entrar en esa lista es casi irreversible (§1).
- **El *restore* se comprueba comparando datos**, no viendo que el comando no dio error: mismo número de filas y misma suma (la suma cambia en cada ejecución, por el `random()`: lo que importa es que coincida en las dos). Es lo que hace el *runbook* de Gastos con `finanzas_movimiento`. Y fíjate en el `-i` de `docker exec`: sin él, `pg_restore` no recibe el archivo por la entrada estándar y falla con `input file is too short (read 0, expected 5)`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `DEBUG = False` + `check --deploy` | Ajustes seguros comprobados por Django | *Tracebacks* y *settings* a la vista de cualquiera |
| `SECURE_PROXY_SSL_HEADER` + `SECURE_SSL_REDIRECT` | Django sabe que va por HTTPS detrás del *proxy* | Bucle de redirecciones, o *cookies* que viajan por HTTP |
| `SECRET_KEY_FALLBACKS` | Rotar la clave sin invalidar lo firmado | Rotarla invalida de golpe los enlaces de recuperación |
| SSH solo con clave + fail2ban | Nadie entra probando contraseñas | Un *brute force* con suerte y tienes un intruso con `sudo` |
| ufw + solo el *proxy* con `ports:` | Nada más que 22/80/443 accesible | PostgreSQL abierto a Internet |
| *Swap* | Un pico de memoria no mata PostgreSQL (*OOM killer*; OOM, *Out Of Memory*) | La base de datos se reinicia en mitad de una importación |
| `pg_dump` diario **fuera** de la VM | Puedes recuperar los datos | Si la VM muere, mueren las copias |
| Ensayo de *restore* | Sabes que la copia sirve | Lo descubres el peor día posible |
| UptimeRobot sobre `/health/ready/` | Te enteras de una caída antes que tus usuarios | Te avisa un usuario (o nadie) |
| Sentry | Cada excepción, con su *traceback* y versión | Errores que solo ves si lees los *logs* |
| Healthchecks.io (*ping* al terminar) | Detecta lo que **dejó de ejecutarse** | Semanas sin copias ni *tasks* periódicas sin saberlo |
| *Runbook* (`docs/runbook.md`) | Los pasos de emergencia, escritos con calma | Improvisar a las 3 de la mañana |

### Dónde lo verás en Gastos

- **`backend/config/settings/prod.py`** (módulos 71 y 83): el `prod.py` del §1, con el *connection pool* para ASGI y el `SECRET_KEY_FALLBACKS` de `base.py`.
- **`core/views.py`** (módulo 71): `/health/live/` (el proceso vive) y `/health/ready/` (PostgreSQL y Redis responden). La primera la usa el `HEALTHCHECK` de Docker; la segunda, Compose, `desplegar.sh` y UptimeRobot.
- **`infra/backup.sh`** y **`docs/runbook.md`** (módulo 83): la copia diaria a S3 con *ping* a Healthchecks.io, y el *runbook* del ejercicio 5.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Sentry no ha enviado ningún aviso en un mes. ¿Significa que las *tasks* nocturnas funcionan?</summary>

No. Sentry avisa de lo que se ejecuta **y falla**. Si `beat` está caído o el *cron* no corre, no hay excepción que enviar. Para eso está el *dead man's switch*: la *task* hace *ping* al terminar y, si el *ping* no llega a su hora, Healthchecks.io avisa.
</details>

<details>
<summary>2. Activas ufw solo con 22, 80 y 443, pero desde fuera puedes conectarte al 5432 de PostgreSQL. ¿Qué ha pasado?</summary>

El *service* `db` tiene `ports: ["5432:5432"]`, y los *ports* publicados por Docker se saltan ufw (Docker escribe sus propias reglas de iptables). Solución: ningún `ports:` salvo el *proxy*; si necesitas entrar, `127.0.0.1:5432:5432` y un túnel SSH.
</details>

<details>
<summary>3. ¿Qué diferencia hay entre <code>/health/live/</code> y <code>/health/ready/</code>? ¿Cuál usarías en UptimeRobot?</summary>

*Liveness*: el proceso está vivo (no consulta nada). *Readiness*: además, sus dependencias (PostgreSQL, Redis) responden y puede atender *requests*. UptimeRobot y el *health check* del *deployment* usan `ready`: una web viva sin base de datos no le sirve a nadie.
</details>

<details>
<summary>4. Gastos va lento con 500 usuarios. ¿Primera medida: una VM el doble de grande?</summary>

No: primero, revisar la aplicación (*N+1 queries*, *indexes* que faltan; módulos 09, 11 y 39). Después, por orden: sacar la base de datos a un servicio gestionado (*managed service*), más *workers* y varias réplicas web detrás de un *load balancer*, que funciona porque la app es *stateless* (§7).
</details>

> **Ahora sí, el detalle.** El `prod.py` completo (§1), el *hardening* del servidor y la trampa de `sshd_config.d` (§2), `backup.sh` con su `trap` y el *restore* (§3), las herramientas de *monitoring* (§4), *logs* (§5), los comandos del día a día y el *runbook* (§6) y cómo crecer (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. `prod.py` completo

Todo lo visto en el curso, reunido:

```python
# config/settings/prod.py
from .base import *  # noqa: F403

DEBUG = False
# (en base.py) SECRET_KEY_FALLBACKS = env.list("DJANGO_SECRET_KEY_FALLBACKS", default=[]): para rotar la clave
# + localhost: el healthcheck de Docker llama a http://localhost:8000/health/live/ desde dentro del contenedor
ALLOWED_HOSTS = [*env.list("DJANGO_ALLOWED_HOSTS"), "localhost"]
SECURE_REDIRECT_EXEMPT = [r"^health/"]  # esas sondas hablan HTTP dentro de la red de Docker
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS")

# ── HTTPS detrás del proxy (módulos 29 y 65) ──
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)      # súbelo a 1 año cuando todo funcione
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# La lista "preload" de los navegadores es casi irreversible: solo cuando HTTPS lleve meses funcionando bien
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS = ["security.W021"]  # decisión consciente: sin esto, check --deploy --fail-level WARNING falla
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
JWT_REFRESH_COOKIE["secure"] = True                                         # módulo 35

# ── Base de datos (módulos 01 y 11) ──
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# La web es ASGI (gunicorn + UvicornWorker): cada petición síncrona corre en un hilo y, con CONN_MAX_AGE,
# cada hilo se queda SU conexión abierta → con carga, "too many clients" (medido en el módulo 83: un 20 %
# de errores con 8 clientes). Django lo advierte: con ASGI, pool en vez de conexiones persistentes.
# Solo en la web (DB_POOL_MAX en compose): los workers de Celery son de un hilo y un pool no convive bien con fork().
if POOL := env.int("DB_POOL_MAX", default=0):
    DATABASES["default"]["CONN_MAX_AGE"] = 0  # obligatorio con pool
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = False
    DATABASES["default"]["OPTIONS"] = {
        **DATABASES["default"].get("OPTIONS", {}),
        "pool": {"min_size": 1, "max_size": POOL, "timeout": 10},  # si se agota, espera hasta 10 s
    }

# ── Archivos (módulo 20) ──
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("S3_BUCKET"),
            # En AWS (módulo 68), sin claves ni endpoint: boto3 usa el rol de la EC2 (credenciales temporales que
            # rota AWS; nada que filtrar). Las claves y el endpoint, solo para un S3 compatible de fuera (R2, MinIO).
            # Vacías = None: boto3 tomaría "" por una clave.
            "endpoint_url": env("S3_ENDPOINT_URL", default="") or None,
            "access_key": env("S3_ACCESS_KEY", default="") or None,
            "secret_key": env("S3_SECRET_KEY", default="") or None,
            "region_name": env("S3_REGION", default="eu-west-1"),  # R2 usa "auto"
            "signature_version": "s3v4",               # URLs firmadas con la firma v4 (la v2 está obsoleta)
            "default_acl": None,
            "querystring_auth": True,                  # URLs firmadas: los archivos son privados
            "querystring_expire": 300,
            "file_overwrite": False,
        },
    },
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# ── Email (módulo 22) ──
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env("SMTP_HOST"), "port": env.int("SMTP_PORT", default=587),
            "username": env("SMTP_USER"), "password": env("SMTP_PASSWORD"),
            "use_tls": True, "timeout": 10,
        },
    },
}

# ── Logs en JSON a la salida estándar (módulo 30) ──
LOGGING["handlers"]["consola"]["formatter"] = "json"

# ── DRF: sin API navegable; IP real detrás del proxy (módulos 32 y 36) ──
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = ["rest_framework.renderers.JSONRenderer"]
REST_FRAMEWORK["NUM_PROXIES"] = 1

# ── Sentry (módulo 30) ──
if dsn := env("SENTRY_DSN", default=""):
    import sentry_sdk
    sentry_sdk.init(dsn=dsn, environment="produccion", release=env("VERSION", default=None),
                    traces_sample_rate=0.1)   # sin datos personales: por defecto (módulo 30)
```

```bash
docker compose -f compose.prod.yaml run --rm web python manage.py check --deploy --fail-level WARNING
# System check identified no issues (1 silenced).      ← el W021 de HSTS preload, a propósito
```

> ⚠️ **`run` y `up` a mano usan la `VERSION` de `.env`**, no la que desplegó `desplegar.sh`. 🔎 Comprobado: con `VERSION=latest` en `.env`, este mismo comando intenta descargar `gastos-backend:latest` en vez de la versión en marcha. Tras un *rollback*, `latest` es justo la versión rota. Por eso el `desplegar.sh` del proyecto escribe en `.env` la versión que queda funcionando (módulo 66).

## 2. El servidor (Linux)

Una VM recién creada en la nube está expuesta a Internet. Lo mínimo:

```bash
# 1. Usuario propio con sudo, acceso SOLO por clave SSH (con Docker ya instalado, módulo 68 §3.4: si no,
#    el grupo docker aún no existe)
sudo adduser despliegue && sudo usermod -aG sudo,docker despliegue
# ⚠️ El grupo docker equivale a root: quien lo tiene arranca un contenedor con / montado. Aquí se asume (una
#    persona, una VM); con más gente, un usuario que administra (sudo) y otro que solo despliega (docker, sin sudo)
# Escribe el archivo de abajo (01-endurecer.conf) y comprueba:
sudo sshd -t && sudo systemctl reload ssh
sudo sshd -T | grep -E "^(passwordauthentication|permitrootlogin) "   # lo que de verdad aplica

# 2. Cortafuegos: solo SSH, HTTP y HTTPS
sudo ufw default deny incoming
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw enable

# 3. Actualizaciones de seguridad automáticas
sudo apt install unattended-upgrades && sudo dpkg-reconfigure -plow unattended-upgrades

# 4. Bloquear IPs que prueban contraseñas por SSH
sudo apt install fail2ban

# 5. Swap (en VMs pequeñas evita que el OOM killer mate PostgreSQL en un pico)
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

El archivo del paso 1:

```text
# /etc/ssh/sshd_config.d/01-endurecer.conf   ← el "01-" importa (ver abajo)
PasswordAuthentication no
PermitRootLogin no
```

> ⚠️ **En `sshd`, gana el PRIMER valor que encuentra**, y los archivos de `sshd_config.d/` se leen en orden alfabético. 🔎 Comprobado con `sshd -T`: si existe un `50-cloudimg-settings.conf` con `PasswordAuthentication yes` (lo crea cloud-init en muchas *cloud images*), un `endurecer.conf` **no** lo cambia, porque "e" va después de "5", y `sshd -T` sigue diciendo `passwordauthentication yes`. Con `01-endurecer.conf`, `no`. Comprueba siempre con `sshd -T`, no leyendo tu archivo.

> ⚠️ **Docker y ufw**: los *ports* publicados por Docker (`ports:`) **saltan** las reglas de ufw (Docker manipula iptables directamente). Por eso en `compose.prod.yaml` solo el proxy publica *ports* y el resto usa `expose` (módulo 64). Si necesitas acceder a PostgreSQL desde tu ordenador, hazlo por un túnel SSH (*SSH tunnel*: `ssh -L 5432:localhost:5432 …` con el *port* publicado solo en `127.0.0.1:5432:5432`).
>
> Entonces, ¿qué protege ufw? Lo que escucha **en la máquina** y no en un *container*: SSH y cualquier cosa que instales fuera de Docker. ufw filtra el tráfico para la propia máquina (la cadena `INPUT`); los *ports* publicados por Docker van por `FORWARD`, donde manda Docker. La regla `80,443` no cambia nada con este Compose: se deja para que el *firewall* diga lo que la máquina ofrece.

En una nube como AWS hay además un *firewall* **de la nube**, fuera de la máquina (el *security group* de la EC2, módulo 68): un *port* tiene que estar abierto ahí **y** en ufw. Y ese sí lo respeta Docker, porque está antes de llegar a la máquina.

## 3. Copias de seguridad o *backups* (y restaurarlas)

**Una copia que nunca has restaurado no es una copia.**

| Qué | Cómo | Frecuencia |
|---|---|---|
| PostgreSQL | `pg_dump` comprimido → almacenamiento externo (S3/R2) | Diaria; se guardan 30 días (un esquema más fino, 7 diarias + 4 semanales + 6 mensuales, pide un *script* de rotación o reglas de ciclo de vida por prefijo) |
| Archivos subidos | Ya están en S3/R2 (con *bucket versioning*), o `rclone sync` del *volume* | Diaria |
| Configuración | `.env` del servidor en un gestor de contraseñas (*password manager*); el resto está en git | Al cambiar |

```bash
#!/usr/bin/env bash
# backup.sh: cron diario en el servidor (03:15), con rclone: vale para cualquier S3 (R2, MinIO, AWS con claves)
set -euo pipefail
umask 077                                      # el volcado, solo legible por este usuario (en /tmp lo vería cualquiera)
cd /opt/gastos
FECHA=$(date +%F-%H%M)
ARCHIVO="/tmp/gastos-${FECHA}.dump"
trap 'rm -f "$ARCHIVO"' EXIT                                   # se borra también si algo falla a medias

docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner > "$ARCHIVO"

rclone copy "$ARCHIVO" r2:gastos-backups/postgres/            # rclone configurado con Cloudflare R2 o S3
rclone delete --min-age 30d r2:gastos-backups/postgres/        # retención simple: 30 días

if [ -n "${HEALTHCHECK_BACKUP_UUID:-}" ]; then                 # "la copia se hizo" (sección 4)
  curl -fsS -m 10 --retry 3 "https://hc-ping.com/${HEALTHCHECK_BACKUP_UUID}" >/dev/null
fi
```

En una máquina de AWS no hace falta `rclone` ni una clave: la máquina tiene un rol de IAM (*Identity and Access Management*) y la copia se sube con `aws s3 cp` (el `infra/backup.sh` de *Gastos*, en el ejercicio 3 y en el módulo 68). Lo demás es igual.

Con `set -e`, si la subida falla el *script* termina en esa línea. Por eso el borrado va en un `trap … EXIT` y no en un `rm` al final: un `rm` detrás de la subida no llegaría a ejecutarse, y cada noche que fallase la subida dejaría otro volcado en `/tmp`.

```cron
# crontab -e (usuario despliegue): cargar variables y lanzar
15 3 * * * set -a; . /opt/gastos/.env; set +a; /opt/gastos/infra/backup.sh >> /opt/gastos/backup.log 2>&1
```

`set -a` exporta todo lo que se defina hasta `set +a`: así `backup.sh` recibe `POSTGRES_USER`, `S3_BACKUP_BUCKET`… Leer `.env` con el *shell* funciona mientras los valores sean válidos para bash (sin `$` ni espacios sin comillas). `desplegar.sh` no lo hace porque solo necesita una variable (módulo 66).

El *log*, en `/opt/gastos` y no en `/var/log`: `despliegue` es un usuario normal y no puede crear archivos en `/var/log`. La redirección fallaría y `cron` ni llegaría a lanzar el *script* (el *ping* a Healthchecks.io no llegaría y avisaría, pero un día tarde). Como es un archivo que solo crece, `logrotate` lo recorta (`/etc/logrotate.d/gastos-backup`: `/opt/gastos/backup.log { weekly rotate 8 compress missingok notifempty }`).

Restaurar (*restore*; practícalo **antes** de necesitarlo, en otra máquina o en local):

```bash
rclone copy r2:gastos-backups/postgres/gastos-2026-10-18-0315.dump .
# De verdad, en el servidor: para lo que escribe en la BD, restaura y vuelve a levantar.
# --clean --if-exists BORRA las tablas actuales antes de cargar la copia.
docker compose -f compose.prod.yaml stop web worker worker-ocr beat tasks-worker
docker compose -f compose.prod.yaml exec -T db pg_restore -U gastos -d gastos --clean --if-exists --no-owner < gastos-2026-10-18-0315.dump
docker compose -f compose.prod.yaml up -d
```

- `--format=custom`: comprimido y restaurable de forma selectiva (una tabla).
- Las copias **fuera** del servidor (si la VM desaparece, las copias también).
- Cifra las copias si contienen datos personales: un remoto `crypt` de rclone encima del de R2 (`rclone config` → *crypt*, `remote = r2:gastos-backups`) y `rclone copy "$ARCHIVO" r2-cifrado:postgres/`. R2 ya cifra en reposo, pero con su clave; con `crypt`, quien lea el *bucket* (una clave filtrada) solo ve ruido, y la contraseña está en tu gestor, no en Cloudflare.

## 4. *Monitoring*

| Qué vigilar | Herramienta (con plan gratuito) |
|---|---|
| Errores de Django, Celery y Angular | **Sentry** (módulo 30) |
| ¿La web responde? | **UptimeRobot** / Better Stack: comprueban `/health/ready/` cada minuto y te avisan |
| ¿Se ejecutan las *periodic tasks* y las copias? | **Healthchecks.io**: cada ejecución hace un *ping*; si falta, te avisa ("*dead man's switch*") |
| *Queues* de Celery | Flower (por túnel SSH, nunca expuesto) o métricas de RabbitMQ |
| Recursos de la VM | `docker stats`, `htop`, `df -h`; o un *agent* (Netdata, Grafana Cloud) |
| Certificado TLS | UptimeRobot avisa de caducidades (Caddy renueva solo, pero conviene saber si falla) |

*Periodic tasks* que hacen *ping*. En la biblioteca, la *task* periódica del módulo 26:

```python
@shared_task
def calcular_multas():
    ...
    avisar_healthchecks(settings.HEALTHCHECK_MULTAS_URL)  # solo si ha terminado bien; nunca rompe la task (solución)
```

## 5. Logs

- Todo a la salida estándar (*stdout*) en JSON (módulo 30); Docker los guarda con *log rotation* (módulo 64).
- `docker compose logs --since 1h web | grep '"levelname": "ERROR"'`.
- Para buscar con comodidad o guardar más tiempo: enviarlos a un servicio (Grafana Loki, Better Stack Logs, Axiom; todos con planes gratuitos pequeños) con el *driver* de Docker o un *agent*.

## 6. Operación diaria

```bash
# Estado
docker compose -f compose.prod.yaml ps
docker stats --no-stream

# Consola de Django y SQL
docker compose -f compose.prod.yaml exec web python manage.py shell
docker compose -f compose.prod.yaml exec db psql -U gastos

# Celery
docker compose -f compose.prod.yaml exec worker celery -A config inspect active
docker compose -f compose.prod.yaml exec rabbitmq rabbitmqctl list_queues name messages consumers

# Reiniciar un servicio
docker compose -f compose.prod.yaml restart worker

# Espacio
docker system df && df -h
```

Escribe un **runbook** (`docs/runbook.md`): cómo desplegar, volver atrás (*rollback*), restaurar una copia, rotar un *secret*, qué hacer si la *queue* de OCR crece sin parar, qué hacer si el disco se llena. Lo agradecerás a las 3 de la mañana.

## 7. Cómo crecer

La arquitectura de *containers* permite crecer **sin rehacer la aplicación**:

1. **Una VM** (lo que tenemos): todo en Docker Compose. Suficiente para cientos o pocos miles de usuarios activos.
2. **Sacar la base de datos** a un servicio gestionado (*managed service*: copias, *replicas*, actualizaciones automáticas): Neon, Supabase, RDS, Cloud SQL. Cambiar `DATABASE_URL`.
3. **Más *workers*** de Celery (más *containers* o una segunda VM conectada al mismo RabbitMQ y Redis).
4. **Varias *replicas* web** detrás de un *load balancer* (las *sessions*/JWT no dependen del servidor; la *cache* y Channels ya están en Redis; los archivos en S3: la app es ***stateless***).
5. ***Orchestrator*** (Kubernetes, ECS —*Elastic Container Service*—, Cloud Run, Fly.io) cuando el número de *services* y *replicas* lo justifique.

Antes de escalar la infraestructura, **revisa la aplicación**: un *N+1* o un *index* que falta (módulos 09, 11 y 39) cuestan más que una VM más grande.

---

## ❌ Errores típicos

- `DEBUG=True` o `check --deploy` sin pasar.
- SSH con contraseña y *ports* de la base de datos abiertos.
- Copias en el mismo servidor, o copias nunca restauradas.
- Enterarte de una caída porque te avisa un usuario.
- *Periodic tasks* que dejan de ejecutarse durante semanas sin que nadie lo note.
- *Logs* sin *rotation* que llenan el disco.
- Escalar la máquina para tapar *queries* lentas.

---

## 🏋️ Ejercicio

> 📌 **Sobre qué proyecto.** Como en el 64: estos ejercicios son de **Gastos**. Léelos ahora y hazlos en el módulo 83. Con la biblioteca puedes hacer ya el punto 4 (Healthchecks.io para su *task* `calcular_multas`).

1. Completa `prod.py` y pasa `check --deploy` sin avisos.
2. Endurece una VM de pruebas: usuario, SSH solo con clave, ufw, unattended-upgrades, fail2ban y swap.
3. Programa `backup.sh` con cron, sube las copias a un *bucket*, y **restaura** una copia en tu máquina local.
4. Configura UptimeRobot sobre `/health/ready/` y Healthchecks.io para la copia diaria y para `calcular_multas`.
5. Escribe el *runbook* con al menos: desplegar, volver atrás (*rollback*), restaurar, rotar `DJANGO_SECRET_KEY` (con `SECRET_KEY_FALLBACKS`, módulo 29).
<details>
<summary>Solución</summary>

**1. `prod.py`** es el del proyecto final (el del §1 más lo que pide el proyecto: el *webhook* del banco y la IA). Desde la *image* de producción:

```text
$ docker compose -f compose.prod.yaml run --rm web python manage.py check --deploy --fail-level WARNING
System check identified no issues (1 silenced).
```

En `base.py` se añade `SECRET_KEY_FALLBACKS = env.list("DJANGO_SECRET_KEY_FALLBACKS", default=[])` para poder rotar la clave (ejercicio 5).

**2. Endurecer la VM (*hardening*).** Probado en un *container* con su propia *network*, que hace de VM recién creada (Ubuntu 24.04). La *swap* no se activa en un *container* (`swapon` tocaría el sistema anfitrión), pero el resto es idéntico:

```text
usuario: uid=1000(despliegue) gid=1000(despliegue) groups=1000(despliegue),27(sudo),100(users)
/run/sshd must be owned by root and not group or world-writable.
Status: active
Logging: on (low)
Default: deny (incoming), allow (outgoing), deny (routed)
New profiles: skip
To                         Action      From
--                         ------      ----
22/tcp (OpenSSH)           ALLOW IN    Anywhere                  
80,443/tcp                 ALLOW IN    Anywhere                  

OK: configuration test is successful
[sshd]

# To use more aggressive sshd modes set filter parameter "mode" in jail.local:
# normal (default), ddos, extra or aggressive (combines all).
Allowed origins are: o=Ubuntu,a=noble, o=Ubuntu,a=noble-security, o=UbuntuESMApps,a=noble-apps-security, o=UbuntuESM,a=noble-infra-security
Packages that will be upgraded: coreutils diffutils dpkg gcc-14-base gpgv gzip libattr1 libbz2-1.0 libc-bin libc6 libcap2 libgcc-s1 libgcrypt20 libgnutls30t64 libp11-kit0 libpam-modules libpam-modules-bin libpam-runtime libpam0g libstdc++6 libtasn1-6 perl-base sed tar zlib1g
Setting up swapspace version 1, size = 64 MiB (67104768 bytes)
sshd -t: OK
permitrootlogin no
passwordauthentication no
--- con el archivo que traen las imágenes cloud de Ubuntu:
passwordauthentication yes
--- renombrado a 01-endurecer.conf:
passwordauthentication no
```

En el *container* de prueba, `sshd -t` pide antes la carpeta `/run/sshd` ("*/run/sshd must be owned by root…*"); en una VM real esa carpeta ya existe con sus permisos. La parte importante es la de la precedencia: el archivo se llama `01-endurecer.conf`.

**3. Copias con cron, subida y restauración (*restore*).** El `infra/backup.sh` de *Gastos*, para la EC2 del módulo 68 (en un VPS fuera de AWS, el de `rclone` del §3):

```bash
#!/usr/bin/env bash
# infra/backup.sh — cron diario en el servidor (módulos 67 y 68): copia de PostgreSQL a S3
set -euo pipefail
umask 077                                      # el volcado, solo legible por este usuario (en /tmp lo vería cualquiera)
cd /opt/gastos
FECHA=$(date +%F-%H%M)
ARCHIVO="/tmp/gastos-${FECHA}.dump"
trap 'rm -f "$ARCHIVO"' EXIT

docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner > "$ARCHIVO"

# Otro bucket que el de los archivos. Sin claves: el rol de la EC2 (módulo 68), que solo puede ESCRIBIR aquí (una
# máquina comprometida no puede borrar las copias). Las de más de 30 días las borra la regla de ciclo de vida del bucket
aws s3 cp "$ARCHIVO" "s3://${S3_BACKUP_BUCKET:?Falta S3_BACKUP_BUCKET}/postgres/" --only-show-errors

if [ -n "${HEALTHCHECK_BACKUP_UUID:-}" ]; then           # "la copia se hizo" (healthchecks.io, módulo 68)
  curl -fsS -m 10 --retry 3 "https://hc-ping.com/${HEALTHCHECK_BACKUP_UUID}" >/dev/null
fi
```

- **Sin claves**: `aws s3 cp` usa el rol de la máquina, que solo puede **escribir** en `postgres/` del *bucket* de copias. Si alguien entra en la máquina, no puede borrar el historial de copias.
- **Sin `rclone delete`**: las de más de 30 días las borra la regla de ciclo de vida del *bucket* (módulo 68, §3.2). El *script* solo sube.

La versión de `rclone` del §3, apuntando a un S3 de pruebas (`[r2] type = s3, provider = Other, endpoint = …`) y con la línea de cron del §3 puesta cada minuto durante la prueba:

```text
$ rclone ls r2:gastos-backups/postgres/
   137149 gastos-2026-10-20-1607.dump
   137149 gastos-2026-10-20-1608.dump
   137149 gastos-2026-10-20-1609.dump
   137149 gastos-2026-10-20-1610.dump        ← cuatro ejecuciones de cron, sin una línea en el log (todo bien)

# restaurar en un PostgreSQL vacío y comparar con producción
$ docker run -d --name restaurar -e POSTGRES_DB=gastos -e POSTGRES_USER=gastos -e POSTGRES_PASSWORD=x postgres:17
$ docker exec -i restaurar pg_restore -U gastos -d gastos --clean --if-exists --no-owner < gastos-2026-10-20-1610.dump
movimientos | usuarios | migraciones
restaurada:   218 | 1 | 79
producción:   218 | 1 | 79
```

También funciona el comando del §3 contra la base de datos de producción **con la app en marcha** (1,5 s con estos datos; con una base grande, para antes los *services*, como dice el *runbook*).

**4. *Monitoring*.**

- **UptimeRobot**: *New monitor* → HTTP(s) → `https://TU-DOMINIO/health/ready/`, cada 5 minutos (1 min en planes de pago), alerta por email o Telegram. Activa también *SSL expiry*.
- **Healthchecks.io**: un *check* "Copia diaria" (*period* 1 día, *grace* 1 h) y otro "Multas" con el *cron* de la *task*. Cada uno da una URL `https://hc-ping.com/UUID`. La de la copia va en `HEALTHCHECK_BACKUP_UUID` del `.env` (la usa `backup.sh`) y la de las multas en `HEALTHCHECK_MULTAS_URL`.

En la biblioteca, `calcular_multas` avisa al terminar, con un *helper* que nunca rompe la *task*:

```python
# core/healthchecks.py
"""Módulo 67: "dead man's switch" con Healthchecks.io. Una tarea periódica avisa de que ha
TERMINADO BIEN; si el aviso no llega a su hora, Healthchecks.io te escribe."""

import logging

import httpx

logger = logging.getLogger(__name__)


def avisar_healthchecks(url: str) -> None:
    """Hace el ping. Nunca rompe la tarea: si Healthchecks.io no responde, solo queda en el log
    (y, como no le llegó el ping, avisará él)."""
    if not url:
        return  # desarrollo y tests: sin URL configurada, nada
    try:
        httpx.get(url, timeout=5).raise_for_status()
    except httpx.HTTPError as e:
        logger.warning("No se pudo avisar a Healthchecks.io: %s", e)
```

```python
# config/settings/base.py
HEALTHCHECK_MULTAS_URL = env("HEALTHCHECK_MULTAS_URL", default="")

# prestamos/tasks.py: al final de calcular_multas()
    avisar_healthchecks(settings.HEALTHCHECK_MULTAS_URL)  # solo si ha llegado hasta aquí
    return n
```

```python
# prestamos/tests/test_healthchecks.py
"""Módulo 67: calcular_multas avisa a Healthchecks.io solo si termina bien."""

import httpx
import pytest
import respx

from prestamos import tasks

pytestmark = pytest.mark.django_db
URL = "https://hc-ping.com/1234-abcd"


@respx.mock
def test_avisa_al_terminar(settings):
    settings.HEALTHCHECK_MULTAS_URL = URL
    ping = respx.get(URL).respond(200)
    tasks.calcular_multas()
    assert ping.call_count == 1


@respx.mock
def test_no_avisa_si_la_tarea_falla(settings, monkeypatch):
    settings.HEALTHCHECK_MULTAS_URL = URL
    ping = respx.get(URL).respond(200)

    def rota(*a, **k):
        raise RuntimeError("BD caída")

    monkeypatch.setattr(tasks.Prestamo.objects, "vencidos", rota)
    with pytest.raises(RuntimeError):
        tasks.calcular_multas()
    assert ping.call_count == 0  # sin ping, Healthchecks.io avisará


@respx.mock
def test_si_healthchecks_no_responde_la_tarea_no_falla(settings, caplog):
    settings.HEALTHCHECK_MULTAS_URL = URL
    respx.get(URL).mock(side_effect=httpx.ConnectTimeout("timeout"))
    assert tasks.calcular_multas() == 0
    assert "No se pudo avisar a Healthchecks.io" in caplog.text


def test_sin_url_no_hace_nada(settings):
    settings.HEALTHCHECK_MULTAS_URL = ""
    tasks.calcular_multas()  # sin respx: si intentara salir a la red, fallaría
```

**5. *Runbook***: `docs/runbook.md` del proyecto. Cubre desplegar, volver atrás, restaurar, rotar la clave, la *queue* de OCR y el disco lleno:

````markdown
# Runbook de Gastos (producción)

Servidor: `/opt/gastos` (usuario `despliegue`). Todo se hace desde ahí:

```bash
cd /opt/gastos
alias dc='docker compose -f compose.prod.yaml'   # usa VERSION de .env, que desplegar.sh mantiene al día
```

## Ver el estado

```bash
dc ps                                   # todo "Up"; web, worker y worker-ocr "(healthy)"
curl -fsS https://$DOMINIO/health/ready/ # 200 = BD y Redis bien
dc logs --since 15m web | grep '"levelname": "ERROR"'
docker stats --no-stream && df -h /
```

## Desplegar una versión

Lo normal: crear la etiqueta `vX.Y.Z` en GitHub y dejar que `release.yml` construya, publique y despliegue. A mano, en el servidor:

```bash
VERSION=v1.4.0 ./infra/desplegar.sh
```

El script descarga las imágenes, ejecuta las migraciones con el código nuevo, levanta los servicios y comprueba `/health/ready/` durante 60 s. Si no responde, **vuelve solo** a la versión anterior (`.version-actual`) y termina con error.

## Volver atrás

```bash
cat .version-actual                    # la que está desplegada
VERSION=v1.3.2 ./infra/desplegar.sh    # cualquier versión anterior publicada en GHCR
```

Las migraciones **no** se deshacen: el código anterior debe tolerar el esquema nuevo (migraciones compatibles hacia atrás, módulo 10). Si una migración no lo era, restaura la copia de antes del despliegue (siguiente apartado) con la web parada.

## Restaurar una copia de la base de datos

Las copias se hacen a las 03:15 (`crontab -l`) en `s3://gastos-copias-ID_DE_CUENTA/postgres/` (S3 borra las de más
de 30 días). El rol de la EC2 puede escribirlas pero **no leerlas** (si alguien entra en la máquina, no puede borrar el
historial): se descargan con una URL firmada que se pide desde tu ordenador, con tu usuario.

```bash
# En TU ordenador: las últimas copias, y una URL firmada para la elegida (caduca en 10 minutos)
aws s3 ls s3://gastos-copias-ID_DE_CUENTA/postgres/ | sort | tail -5
aws s3 presign s3://gastos-copias-ID_DE_CUENTA/postgres/gastos-2026-10-18-0315.dump --expires-in 600

# En el servidor
curl -fsS -o /tmp/gastos-2026-10-18-0315.dump 'URL_FIRMADA'
dc stop web worker worker-ocr beat tasks-worker           # que nadie escriba mientras tanto
dc exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner \
  < /tmp/gastos-2026-10-18-0315.dump
dc up -d web worker worker-ocr beat tasks-worker
rm /tmp/gastos-2026-10-18-0315.dump
```

Ensayo (una vez al trimestre, fuera de producción): restaurar la última copia en un PostgreSQL vacío y comparar recuentos (`select count(*) from finanzas_movimiento`) con producción.

## Rotar `DJANGO_SECRET_KEY`

Si se ha filtrado o toca rotarla. Sin cerrar sesiones ni invalidar enlaces (con una sola réplica, el paso 3 sí corta unos segundos: lo que tarda en recrearse `web`, módulo 66 §6):

1. Generar la nueva: `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
2. En `.env`: la nueva en `DJANGO_SECRET_KEY` y la **vieja** en `DJANGO_SECRET_KEY_FALLBACKS`.
3. `dc up -d web worker worker-ocr beat tasks-worker` (recrea los contenedores con el entorno nuevo).
4. Pasados unos días (lo que duran los enlaces de recuperación y las sesiones), vaciar `DJANGO_SECRET_KEY_FALLBACKS` y repetir el paso 3.

Con la vieja en *fallbacks*, lo firmado antes (enlaces de recuperación de contraseña, valores firmados) sigue valiendo; sin ella, deja de valer (comprobado). **Si la clave se filtró**, sáltate el periodo de gracia: vacía *fallbacks* desde el principio.

Los JWT se firman con `JWT_SIGNING_KEY`, no con `SECRET_KEY`: rotar esta no cierra las sesiones de la app. Para cerrarlas todas (filtración de `JWT_SIGNING_KEY`), cambia `JWT_SIGNING_KEY`: todos los usuarios tendrán que volver a entrar.

## La cola de OCR crece sin parar

```bash
dc exec rabbitmq rabbitmqctl list_queues name messages consumers   # ocr con muchos mensajes y 0-1 consumidores
dc logs --since 30m worker-ocr | tail -50                         # ¿errores de la IA (cuota, clave)?
dc restart worker-ocr
```

Si la IA está caída o sin cuota, los tickets se reintentan solos y acaban en "Revisar" en el *backoffice* (Soporte → Tickets atascados), desde donde se reprocesan.

## El disco se llena

```bash
df -h / && docker system df
docker image prune -a -f --filter "until=168h"   # imágenes de versiones de hace más de una semana
docker builder prune -f
```

Los logs de los contenedores rotan solos (10 MB × 3 por servicio). Si es PostgreSQL: `dc exec db psql -U gastos -c "select pg_size_pretty(pg_database_size('gastos'))"`.

## Contactos y accesos

- Errores: Sentry (proyecto `gastos`). Disponibilidad: UptimeRobot. Copias y tareas: Healthchecks.io.
- Secretos: el gestor de contraseñas del equipo, entrada "Gastos — producción (.env)".
````

> 🔎 **La rotación, comprobada** con la *image* de producción. Se crearon un enlace de recuperación de contraseña y un valor firmado con la clave vieja, y luego:
>
> ```
> clave nueva + la vieja en FALLBACKS → enlace de recuperación válido, firma válida
> clave nueva, FALLBACKS vacío       → enlace de recuperación INVÁLIDO, firma INVÁLIDA
> ```
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué revisarías antes de poner un Django en producción?
2. ¿Cómo harías y comprobarías las copias de seguridad (*backups*) de PostgreSQL?
3. ¿Qué es un *dead man's switch* y para qué sirve con las *periodic tasks*?
4. ¿Por qué los *ports* publicados por Docker pueden saltarse el *firewall*?
5. ¿Qué pasos seguirías para escalar la aplicación cuando una VM no sea suficiente?
6. ¿Qué tiene que tener la aplicación para poder tener varias *replicas* web?
