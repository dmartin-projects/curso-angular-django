# 66 · *Continuous Integration* y *Continuous Deployment* (CI/CD) con GitHub Actions

> **Objetivo:** que cada *push* compruebe automáticamente que el proyecto está sano (*lint*, tipos, tests de Django con PostgreSQL y Redis reales, *migrations*, `check --deploy`, *OpenAPI schema*, tests y *build* de Angular) y que cada versión con *tag* se **construya como *image* Docker** para la plataforma del servidor (x86; y qué cambia si fuera ARM), se publique en GitHub Container Registry y se **despliegue** en el servidor con *migrations* y posibilidad de volver atrás (*rollback*).
>
> **Documentación oficial:** [GitHub Actions](https://docs.github.com/en/actions) · [Service containers](https://docs.github.com/en/actions/tutorials/use-containerized-services/use-docker-service-containers) · [Publicar imágenes en GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [docker/build-push-action](https://github.com/docker/build-push-action) · [astral-sh/setup-uv](https://github.com/astral-sh/setup-uv) · [Environments y secretos](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta haber escrito nunca un *workflow*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Viernes por la tarde. Añades el campo `lugar` a `Movimiento`, los tests pasan en tu Mac y despliegas a mano: `ssh` al servidor, `git pull`, `docker compose build`, `docker compose up -d`. Esto es lo que puede salir mal, y en los equipos pasa:

1. **Olvidaste subir la *migration*.** En tu máquina funcionaba: hiciste `makemigrations` y `migrate`, pero el archivo de la *migration* se quedó fuera del *commit*. En producción, `column "lugar" does not exist` en cada *request*.
2. **Tus tests pasaron con SQLite** y producción usa PostgreSQL: el *bug* solo existe allí.
3. **Se te olvidó un paso**: reiniciaste la web pero no el *worker*, que sigue ejecutando *tasks* con el código viejo.
4. **Se rompe y no sabes volver.** ¿Cuál era la versión anterior? ¿Qué commit? ¿Hay que reconstruir?

Todo eso son pasos manuales que dependen de que te acuerdes. **CI (*Continuous Integration*) es una máquina que, en cada *push*, comprueba que el proyecto está sano** (los mismos tests, con PostgreSQL de verdad, y comprobaciones que tú olvidarías). **CD (*Continuous Delivery/Deployment*) es un *script* que despliega siempre igual**, con *migrations*, *health check* y *rollback* (volver a la versión anterior). En este curso, las dos cosas las hace **GitHub Actions**.

### La idea en una imagen

![Los dos workflows de Gastos: CI en cada push, CD en cada tag](img/66-flujo.svg)

- Un ***workflow*** es un YAML en `.github/workflows/`. Tiene **cuándo** (`on: push`, `on: pull_request`, `on: push: tags`) y **qué**: uno o varios ***jobs***.
- Cada *job* corre en una máquina limpia (un ***runner***, `runs-on: ubuntu-latest`) y es una lista de ***steps***: o una *action* ya hecha (`uses: actions/checkout@v6`) o un comando (`run: uv run pytest`). Si un *step* termina con error, el *job* se pone en rojo.
- Los *jobs* corren **en paralelo** salvo que digas lo contrario (`needs: [backend, frontend]`). `services:` arranca *containers* auxiliares (PostgreSQL, Redis) durante el *job*.
- ***Branch protection***: GitHub no deja hacer *merge* a `main` si la CI no está en verde. Sin eso, la CI solo es una sugerencia.
- La CD de Gastos empieza con un ***tag*** (`v1.4.0`): construye las *images*, las sube a un ***registry*** (GHCR) con *tags* inmutables y, por SSH (*Secure Shell*), ejecuta `desplegar.sh` en el servidor.

| | CI | *Continuous Delivery* | *Continuous Deployment* |
|---|---|---|---|
| Qué hace | Comprueba cada cambio | Deja cada versión **lista** para producción | La **pone** en producción sin intervención |
| Quién decide desplegar | — | Una persona (un botón, un *tag*) | Nadie: cada *merge* a `main` se despliega |
| En Gastos | `ci.yml` | `release.yml` al crear un *tag* | No (sería quitar el *tag* y desplegar en cada *merge*) |

### Pruébalo: un *deployment* con *health check* y *rollback*

El corazón de la CD es el *script* que corre en el servidor. Esta es su versión mínima, con dos versiones de una "web": la 1 funciona y la 2 está rota.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/66-desplegar/`, fuera de la biblioteca y de Gastos, con Docker Desktop arrancado. Crea ahí los cuatro archivos de abajo (`app.py`, `Dockerfile`, `compose.yaml` y `desplegar.sh`) y lanza el último bloque de comandos desde esa carpeta. Al terminar, `docker compose down` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# app.py: la "web" de cada versión. La 2 está rota: falla al arrancar
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

VERSION = os.environ["APP_VERSION"]
if VERSION == "2":
    raise RuntimeError("versión rota")

class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(f"ok, versión {VERSION}\n".encode())

HTTPServer(("0.0.0.0", 8000), Web).serve_forever()
```

```dockerfile
# Dockerfile
FROM python:3.13-slim
ARG APP_VERSION
ENV APP_VERSION=$APP_VERSION
COPY app.py /app.py
CMD ["python", "-u", "/app.py"]
```

```yaml
# compose.yaml
services:
  web:
    image: demo-web:${VERSION}
    ports: ["8081:8000"]
    restart: unless-stopped
```

```bash
#!/usr/bin/env bash
# desplegar.sh: VERSION=2 ./desplegar.sh
set -euo pipefail
ANTERIOR=$(cat .version-actual 2>/dev/null || echo ninguna)
echo "▶ Desplegando $VERSION (ahora en producción: $ANTERIOR)"
docker compose up -d --quiet-pull 2>/dev/null

for _ in $(seq 1 10); do                                   # health check
  if curl -fsS localhost:8081/ >/dev/null 2>&1; then
    echo "$VERSION" > .version-actual
    echo "✅ $VERSION desplegada"; exit 0
  fi
  sleep 1
done

echo "❌ $VERSION no responde: volviendo a $ANTERIOR"     # rollback
VERSION=$ANTERIOR docker compose up -d 2>/dev/null
exit 1
```

```bash
for v in 1 2; do docker build -q --build-arg APP_VERSION=$v -t demo-web:$v .; done   # lo que haría release.yml
chmod +x desplegar.sh
VERSION=1 ./desplegar.sh; curl -s localhost:8081/
VERSION=2 ./desplegar.sh; echo "exit=$?"; sleep 1; curl -s localhost:8081/   # sleep: la 1 tarda un instante en volver
```

```text
▶ Desplegando 1 (ahora en producción: ninguna)
✅ 1 desplegada
ok, versión 1
▶ Desplegando 2 (ahora en producción: 1)
❌ 2 no responde: volviendo a 1
exit=1
ok, versión 1
```

Lo que tienes que ver:

- **Cada versión es una *image* con su *tag* (`demo-web:1`, `demo-web:2`).** Volver atrás no es reconstruir nada: es arrancar la *image* anterior, que sigue ahí. Por eso no se despliega `:latest` (§4).
- **El *health check* decide, no tú.** Si la versión nueva no responde, el *script* vuelve solo a la anterior y termina con `exit 1`: en GitHub Actions, el *job* sale en rojo y te enteras.
- **Mientras se comprueba la versión rota, la web no responde** (unos 10 s aquí). Con una sola máquina es el precio de este esquema; cero cortes necesita dos *replicas* (§6).

![Qué versión sirve en cada paso de desplegar.sh](img/66-desplegar.svg)

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `services: postgres` en el *job* | Tests contra la misma base de datos que producción | Un *bug* de PostgreSQL que SQLite no tiene llega a producción |
| `makemigrations --check` | Detecta un cambio de *model* sin su *migration* | `column … does not exist` tras desplegar |
| `git diff --exit-code schema.yml` | La API y los tipos de Angular no se desincronizan | El *frontend* compila contra una API que ya no existe |
| `ng build --configuration production` | Los *budgets* y errores de compilación saltan en la CI | El *bundle* engorda sin que nadie lo vea |
| *Branch protection* | Nada entra en `main` sin CI verde | La CI es decorativa: se mergea igual |
| `concurrency` | Cancela ejecuciones viejas; nunca dos *deployments* a la vez | Dos *deployments* pisándose en el servidor |
| *Tags* inmutables (`1.4.0`, `sha-…`) | Saber qué hay en producción y volver atrás | `latest` cambia: no sabes a qué volver |
| `run --rm migrate` **antes** de `up -d` | El *schema* está listo cuando arranca el código nuevo | El código nuevo arranca contra un *schema* viejo |
| *Health check* + *rollback* | Una versión rota no se queda en producción | Web caída hasta que alguien entra por SSH |
| *Environment* `produccion` con sus *secrets* | La clave SSH solo la usa el *job* de *deployment* (y puede pedir aprobación) | Cualquier *workflow*, incluso el de una PR (*Pull Request*), podría usarla |

### Dónde lo verás en Gastos

- **`.github/workflows/ci.yml`** (módulos 66 y 82): los *jobs* `backend`, `frontend` y `e2e` (Playwright, módulo 82).
- **`.github/workflows/release.yml`** (módulos 66 y 83): *images* `backend` y `proxy` para `linux/amd64` (la EC2 del módulo 68) en GHCR, y el *job* `desplegar`.
- **`infra/desplegar.sh`** (módulo 83): el *script* del "Pruébalo" con todo lo que le falta: `pull`, `migrate`, todos los *services*, el *health check* contra `https://$DOMINIO/health/ready/` y el *rollback*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. La CI de una PR está en rojo, pero el botón de <i>merge</i> funciona. ¿Qué falta?</summary>

*Branch protection* en `main` con *Require status checks to pass* (y los *jobs* `backend` y `frontend` marcados como obligatorios). Sin eso, GitHub solo informa.
</details>

<details>
<summary>2. Quieres renombrar la columna <code>importe</code> a <code>cantidad</code>. ¿Por qué no basta con una <i>migration</i> que la renombre?</summary>

Porque `desplegar.sh` ejecuta las *migrations* **mientras sirve el código viejo**, que sigue leyendo `importe`: errores hasta que arranca el nuevo (y otra vez si hay *rollback*). Se hace en pasos *backward compatible*: añadir `cantidad`, escribir en las dos, desplegar, y quitar `importe` en otra versión (módulo 10).
</details>

<details>
<summary>3. ¿Por qué los tests de la CI usan un PostgreSQL en <code>services:</code> y no SQLite, que es más rápido?</summary>

Porque se comportan distinto (tipos, *locks*, `select_for_update`, *constraints*, búsquedas de texto…). Un test que pasa en SQLite no demuestra nada sobre producción (módulo 31).
</details>

<details>
<summary>4. Un *deployment* sale mal a las 23:00. ¿Cómo vuelves a la versión anterior sin reconstruir nada?</summary>

`VERSION=1.3.2 ./infra/desplegar.sh`: la *image* `1.3.2` sigue en el *registry* (y probablemente en el servidor). Solo funciona si desplegaste *tags* inmutables y si la 1.3.2 tolera el *schema* actual.
</details>

> **Ahora sí, el detalle.** El flujo completo (§1), la CI del *backend* con `services:` (§2) y la del *frontend* (§3), la construcción y publicación de las *images* (§4), el *deployment* por SSH con `desplegar.sh` y los *secrets* (§5) y lo que viene después (§6). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. El flujo

```
push / pull request ──▶ CI: lint + tests (backend y frontend en paralelo)
                           │ verde
merge a main ─────────────┤
                           ▼
tag v1.4.0 ───────────▶ CD: build imágenes (amd64) → push a GHCR → deploy por SSH
                                                                  │
                                              migrate → up -d → health check → (rollback si falla)
```

- **CI** (*Continuous Integration*): nada entra en `main` sin pasar las comprobaciones (protege la rama con *branch protection*: *Settings → Branches → Require status checks*).
- **CD** (*Continuous Delivery/Deployment*): desplegar es pulsar un botón (o crear un *tag*), siempre igual, sin pasos manuales olvidados.

## 2. CI del *backend*

```yaml
# .github/workflows/ci.yml
name: CI

on:
  pull_request:
  push:
    branches: [main]
  workflow_call: # release.yml la llama antes de construir nada

concurrency:                                   # cancela ejecuciones viejas de la misma rama
  group: ci-${{ github.ref }}
  cancel-in-progress: true

permissions:
  contents: read # leer el código, y nada más: ni escribir en el repo ni publicar paquetes

jobs:
  backend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend

    services:                                  # contenedores auxiliares durante el job
      postgres:
        image: postgres:17
        env:
          POSTGRES_DB: gastos
          POSTGRES_USER: gastos
          POSTGRES_PASSWORD: gastos
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U gastos" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]

    env:
      DJANGO_SETTINGS_MODULE: config.settings.test
      DATABASE_URL: postgres://gastos:gastos@localhost:5432/gastos
      REDIS_URL: redis://localhost:6379/1
      DJANGO_SECRET_KEY: ci-no-es-secreto
      JWT_SIGNING_KEY: ci-no-es-secreto

    steps:
      - uses: actions/checkout@v6

      - uses: astral-sh/setup-uv@v7
        with:
          enable-cache: true
          cache-dependency-glob: backend/uv.lock

      - name: Sistema (WeasyPrint, Tesseract, gettext)
        working-directory: .
        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 tesseract-ocr tesseract-ocr-spa gettext

      - name: Dependencias
        run: uv sync --locked

      - name: Lint y formato
        run: |
          uv run ruff check .
          uv run ruff format --check .

      - name: Migraciones al día
        run: uv run python manage.py makemigrations --check --dry-run

      - name: Tests
        run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85

      - name: Esquema OpenAPI sin avisos y sin cambios sin commitear
        run: |
          uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
          git diff --exit-code schema.yml

      - name: check --deploy con ajustes de producción
        env:
          DJANGO_SETTINGS_MODULE: config.settings.prod
          DJANGO_SECRET_KEY: ci-una-clave-larga-y-aleatoria-solo-para-el-check-deploy-0123456789
          DJANGO_ALLOWED_HOSTS: gastos.example.com
          DJANGO_CSRF_TRUSTED_ORIGINS: https://gastos.example.com
          FRONTEND_URL: https://gastos.example.com
          IA_API_KEY: ci
          S3_BUCKET: ci
          S3_ENDPOINT_URL: https://s3.example.com
          S3_ACCESS_KEY: ci
          S3_SECRET_KEY: ci
          SMTP_HOST: ci
          SMTP_USER: ci
          SMTP_PASSWORD: ci
          SENTRY_DSN: ""
        run: uv run python manage.py check --deploy --fail-level WARNING

      - name: Auditoría de dependencias
        # Las del PROYECTO, las de uv.lock: sin -r, pip-audit audita el entorno donde corre, que con uvx es el suyo
        # propio (pip-audit y sus dependencias) y saldría limpio aunque Django tuviera un CVE
        run: |
          uv export --frozen --no-emit-project --quiet -o requisitos.txt
          uvx pip-audit --strict --disable-pip -r requisitos.txt
        continue-on-error: true                 # informa sin bloquear (decide tu política)
```

- ***Service containers*** (`services:`): PostgreSQL y Redis reales, como en producción (módulo 31: nada de SQLite en tests).
- **`pip-audit` con `-r`**: `uvx` ejecuta la herramienta en un entorno aislado, y sin `-r` lo que audita es **ese** entorno, el de `pip-audit`, no el del proyecto. `uv export` saca de `uv.lock` las versiones exactas con sus *hashes*, y `--disable-pip` las audita sin instalar nada.

> 🔎 **Comprobado (noviembre de 2026):** `uvx pip-audit --strict` a secas decía "No known vulnerabilities found". Con el `uv.lock` del proyecto salen dos paquetes: `brotli 1.2.0` (2 avisos, arreglado en 1.2.1: se actualiza) y `twisted 26.4.0` (8, arreglados en la 26.10, que primero salió como *release candidate*). Twisted llega con `daphne`, que el proyecto usa solo en los *tests* (`channels.testing` lo importa, módulo 25): no se instala en la *image* de producción, donde sirven las *requests* gunicorn y uvicorn. Por eso el paso informa sin bloquear: un aviso así se lee, se decide y se anota.
- `git diff --exit-code schema.yml`: si alguien cambia la API sin regenerar el *schema* (y los tipos de Angular), la CI falla.
- `makemigrations --check`: falla si un cambio en los *models* no tiene su *migration*.

## 3. CI del *frontend*

```yaml
  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json

      - run: npm ci
      - run: npx prettier --check .                           # formato
      - run: npm run api:tipos # la versión exacta de package.json: una nueva no cambia esquema.ts por su cuenta
      - run: git diff --exit-code src/app/core/api/esquema.ts    # tipos sincronizados con la API (módulo 80)
      - run: npx ng test --watch=false
      - run: npx ng build --configuration production          # falla si se superan los budgets (módulo 57)
      - run: npm audit --audit-level=high
        continue-on-error: true
```

`api:tipos` lee aquí el **archivo** `backend/schema.yml`, no la URL del módulo 51: en la CI no hay ningún Django arrancado. El *job* `backend` comprueba que ese archivo está al día, y este, que los tipos de Angular salen de él (en Gastos, `src/app/core/api/esquema.ts`, módulo 80).

> 🔎 **`esquema.ts` no pasa por Prettier.** `openapi-typescript` lo genera con comillas dobles; si Prettier lo reformatea (comillas simples), `git diff --exit-code` ve miles de líneas de "diferencia" sin un solo cambio real y la comprobación de los tipos falla siempre. Por eso el proyecto tiene un `.prettierignore` con `src/app/core/api/esquema.ts` y el archivo se guarda tal cual lo genera la herramienta. Y los archivos que crean `ng new` y `ng add` (`ngsw-config.json`, `manifest.webmanifest`, los `tsconfig`…) no siempre salen con el formato de Prettier (comprobado: seis en el proyecto): pasa `prettier --write .` una vez antes de activar la CI.

Los dos *jobs* corren **en paralelo**. El tercero, el de E2E con Playwright contra el *backend* real, está en el módulo 82.

En el módulo 80, cuando nace el *frontend* de Gastos, el *job* `frontend` gana un paso más justo después de Prettier, **"fronteras"** (`npm run lint`): ESLint con `angular-eslint` y `eslint-plugin-boundaries` comprueba que cada *feature* solo importa lo que le toca. Es el que verás en el `ci.yml` completo de la solución.

## 4. Construir y publicar las *images*

```yaml
# .github/workflows/release.yml
name: Release

on:
  push:
    tags: ["v*"]                    # git tag v1.4.0 && git push --tags
  workflow_dispatch:

permissions:
  contents: read                    # cada job pide lo suyo: solo `imagenes` publica en ghcr.io

jobs:
  ci: # la suite entera, sobre ESTE commit: una tag no publica ni despliega lo que no pasa los tests
    uses: ./.github/workflows/ci.yml

  imagenes:
    needs: ci
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write # el único job que lo necesita: el que despliega no puede publicar imágenes
    strategy:
      matrix:
        include:
          - nombre: backend
            contexto: backend
            dockerfile: backend/Dockerfile
          - nombre: proxy
            contexto: .
            dockerfile: infra/proxy.Dockerfile
    steps:
      - uses: actions/checkout@v6
      - uses: docker/setup-buildx-action@v4

      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - id: meta
        uses: docker/metadata-action@v6
        with:
          images: ghcr.io/${{ github.repository_owner }}/gastos-${{ matrix.nombre }}
          tags: |
            type=semver,pattern={{version}}
            type=sha,prefix=sha-
            type=raw,value=latest,enable=${{ startsWith(github.ref, 'refs/tags/v') }} # no desde un workflow_dispatch en otra rama

      - uses: docker/build-push-action@v7
        with:
          context: ${{ matrix.contexto }}
          file: ${{ matrix.dockerfile }}
          platforms: linux/amd64 # la EC2 (c7i-flex, módulo 68) es x86_64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha,scope=${{ matrix.nombre }}
          cache-to: type=gha,mode=max,scope=${{ matrix.nombre }}
```

- **`workflow_dispatch`** añade el botón *Run workflow* en la pestaña *Actions*: lanza el *workflow* a mano, desde cualquier rama.
- **`matrix`**: el *job* se ejecuta una vez por cada entrada de `include`, en paralelo y con sus valores en `${{ matrix.… }}`: aquí, dos veces (`backend` y `proxy`), con los mismos pasos.
- Las etiquetas de `metadata-action`:

  | Regla | Con la *tag* `v1.4.0` |
  |---|---|
  | `type=semver,pattern={{version}}` | `1.4.0` (**sin la `v`**) |
  | `type=sha,prefix=sha-` | `sha-abc1234` (el *commit*) |
  | `type=raw,value=latest` | `latest` |

  Por eso `desplegar.sh` quita la `v` (`${NUEVA#v}`) antes de pedir la *image*.

- **Una sola plataforma**, la del servidor: el *runner* de GitHub es x86, igual que la EC2, así que la *image* se construye de forma nativa. Para un servidor ARM (las Graviton de AWS), `linux/arm64` en `platforms` y, antes de `buildx`, `docker/setup-qemu-action` para emularlo (varias veces más lento), o un *runner* ARM (`ubuntu-24.04-arm`).
- ***Tags***: `1.4.0`, `sha-abc1234` y `latest`. Desplegar una versión concreta permite volver a la anterior en segundos.
- `cache-from/to: type=gha`: la *layer cache* de Docker se guarda entre ejecuciones (*builds* mucho más rápidos).
- Si un día se publican las dos, lo que no depende de la arquitectura no se emula: la etapa de Node de `proxy.Dockerfile` lleva `FROM --platform=$BUILDPLATFORM` (la del *runner*), así que `npm ci` y `ng build` corren una vez, nativos, y los dos destinos copian los mismos archivos. Solo la etapa de Caddy sería por plataforma. `$BUILDPLATFORM` y `$TARGETPLATFORM` los define BuildKit solo.

## 5. Desplegar por SSH

```yaml
# .github/workflows/release.yml (el job desplegar)
  desplegar:
    needs: imagenes
    if: startsWith(github.ref, 'refs/tags/v')
    runs-on: ubuntu-latest
    environment: produccion
    concurrency: produccion           # nunca dos despliegues a la vez
    steps:
      - uses: actions/checkout@v6
      # ssh y tar del runner, sin actions de terceros: una action fijada por etiqueta (@v1) puede cambiar sin que
      # cambie la etiqueta, y recibiría la clave SSH de producción
      - name: Preparar SSH
        env:
          SSH_KEY: ${{ secrets.SERVIDOR_SSH_KEY }}
          KNOWN_HOSTS: ${{ secrets.SERVIDOR_KNOWN_HOSTS }} # la huella de la VM: sin ella, ssh confiaría en quien conteste
        run: |
          install -m 700 -d ~/.ssh
          printf '%s\n' "$SSH_KEY" > ~/.ssh/despliegue && chmod 600 ~/.ssh/despliegue
          printf '%s\n' "$KNOWN_HOSTS" > ~/.ssh/known_hosts
      - name: Copiar compose e infra
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
        run: |
          tar -cf - compose.prod.yaml infra/desplegar.sh infra/backup.sh \
            | ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "tar -xf - -C /opt/gastos"
      - name: Desplegar
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
          VERSION: ${{ github.ref_name }} # como variable: dentro del texto del script, una tag v1$(…) se ejecutaría
        run: |
          # La orden remota es TEXTO que interpreta el shell del servidor: solo una versión con el formato esperado
          [[ $VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Versión no válida: $VERSION"; exit 1; }
          ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "cd /opt/gastos && VERSION=$VERSION ./infra/desplegar.sh"
      - name: Borrar la clave del runner
        if: always()
        run: rm -f ~/.ssh/despliegue
```

```bash
#!/usr/bin/env bash
# infra/desplegar.sh — se ejecuta EN el servidor: VERSION=v1.4.0 ./infra/desplegar.sh (módulos 66 y 83)
set -euo pipefail
cd /opt/gastos
NUEVA="${VERSION:?Indica la versión: VERSION=v1.4.0 $0}"   # la del entorno: gana a la que Compose lee de .env
# La versión viene del nombre de una tag (o del commit): solo con el formato esperado, que acaba en el .env,
# en un sed y en el nombre de la imagen
[[ $NUEVA =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "❌ Versión no válida: '$NUEVA'"; exit 1; }
# De .env, solo el dominio (para la comprobación de salud). Sin ". ./.env": Compose y bash no leen igual las comillas,
# los $ ni los espacios (una contraseña con $, un DEFAULT_FROM_EMAIL="Gastos <…>"). Compose ya lee .env él solo
DOMINIO=$(grep -E '^DOMINIO=' .env | cut -d= -f2-)
export VERSION="${NUEVA#v}"                    # v1.4.0 → 1.4.0 (la etiqueta de la imagen)
COMPOSE="docker compose -f compose.prod.yaml"
SERVICIOS="web worker worker-ocr beat tasks-worker proxy"

echo "▶ Desplegando $VERSION"
ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver

$COMPOSE pull --quiet
$COMPOSE up -d db redis rabbitmq
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
# --no-deps: migrate ya se ejecutó. Sin él, compose lo vuelve a lanzar (su imagen ha cambiado) con la web y
# el proxy YA parados: ~12 s más sin servicio (medido en el módulo 83). Y || : si algo no arranca, con set -e
# el script terminaría AQUÍ, sin volver atrás; quien decide es la comprobación de salud de abajo.
# shellcheck disable=SC2086
$COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"

echo "▶ Comprobando salud…"
for _ in $(seq 1 30); do
  if curl -fsS "https://${DOMINIO}/health/ready/" >/dev/null; then
    echo "$VERSION" > .version-actual
    # y en .env: cualquier "docker compose …" que se lance después a mano (run, up -d) usará ESTA
    # versión y no la que hubiera en .env (latest, que tras una vuelta atrás puede ser la rota)
    sed -i "s/^VERSION=.*/VERSION=$VERSION/" .env
    docker image prune -f >/dev/null
    echo "✅ $VERSION desplegada"
    exit 0
  fi
  sleep 2
done

if [[ -z $ANTERIOR ]]; then  # "latest" sería la imagen que se acaba de publicar: la misma que no responde
  echo "❌ La versión $VERSION no responde, y es el primer despliegue: no hay versión anterior. Mira los logs."
  exit 1
fi
echo "❌ La versión $VERSION no responde: volviendo a $ANTERIOR"
# shellcheck disable=SC2086
VERSION=$ANTERIOR $COMPOSE up -d --no-deps $SERVICIOS
sed -i "s/^VERSION=.*/VERSION=$ANTERIOR/" .env
exit 1
```

**Antes de desplegar**

- **Primero, el CI.** Una tag se puede poner en cualquier *commit*, también en uno cuyo CI falló o que nunca pasó por un PR. Con `on: workflow_call` en `ci.yml` y un *job* `ci` con `uses: ./.github/workflows/ci.yml` al principio de `release.yml`, la suite entera se ejecuta sobre ese *commit* y `imagenes` espera (`needs: ci`): si un test falla, no se construye ni se despliega nada.
- **Permisos mínimos, por *job*.** El `GITHUB_TOKEN` de cada *job* tiene los permisos que diga `permissions:`. Arriba, solo `contents: read`; `packages: write` lo pide `imagenes`, el único que publica. El que despliega maneja la clave SSH de producción y, si una *action* suya se viera comprometida, no podría además subir una imagen falsa. `ci.yml` declara lo mismo (`contents: read`): sin `permissions`, el *token* recibe los permisos por defecto del repositorio, que pueden incluir escribir.
- **`latest`, solo desde una tag.** `enable=${{ startsWith(github.ref, 'refs/tags/v') }}`: un `workflow_dispatch` lanzado a mano desde otra rama publica sus imágenes con su `sha-…`, pero no se convierte en `latest`.
- **`if:` y `concurrency:`**: el *job* solo corre con una *tag* `v…` (con `workflow_dispatch` desde una rama, `VERSION` sería `main`, una etiqueta de *image* que no existe), y nunca hay dos despliegues a la vez: el segundo espera.

**La conexión por SSH**

- **`ssh` y `tar` del *runner*, no una *action***. Hay *actions* cómodas para esto (`appleboy/scp-action`, `ssh-action`), pero recibirían la clave SSH de producción, y una etiqueta como `@v1` se puede mover: quien comprometa ese repositorio cambia lo que se ejecuta sin que cambie la etiqueta (le pasó en 2025 a `tj-actions/changed-files`, usada por miles de repositorios). Lo que ya trae el *runner* no tiene ese riesgo. Si una *action* de terceros tiene que ver un secreto, se fija por SHA (*Secure Hash Algorithm*) de *commit* (`uses: org/action@<sha> # v1.2.3`).
- **`known_hosts` desde un *secret*** (`SERVIDOR_KNOWN_HOSTS`, la salida de `ssh-keyscan -t ed25519 <host>` comprobada una vez a mano) y `StrictHostKeyChecking=yes`: el *runner* solo habla con **tu** VM. Sin la huella, aceptaría la primera clave que le presentaran.
- **La versión entra como variable, no como texto del *script*.** `env: VERSION: ${{ github.ref_name }}` le pasa al paso el **valor**; escribir `${{ github.ref_name }}` dentro de `run:` pegaría el nombre de la tag en el programa. Y como la orden de `ssh` también es texto (lo interpreta el *shell* del servidor), el paso comprueba el formato antes de construirla. Una tag de git admite `$(…)`, `;` y comillas invertidas, así que `v1$(curl … | sh)` se ejecutaría en producción con el usuario que despliega: es *command injection*, la misma familia que la *SQL injection* (un dato de fuera dentro del texto de un programa). La regla vale para cualquier `${{ … }}` que venga de fuera (nombres de rama, títulos de PR, mensajes de *commit*): en `run:`, siempre como variable de entorno. Y `desplegar.sh` vuelve a comprobar el formato: es la última puerta y no depende de que el *workflow* esté bien escrito. Por eso también la versión se valida antes de construir la orden remota, y `desplegar.sh` la vuelve a validar (defensa en profundidad).
- **Lo que viaja al servidor**: `compose.prod.yaml` y los *scripts*. El `Caddyfile` no: va dentro de la *image* del *proxy* (módulo 83).

**Lo que hace `desplegar.sh`**

- **`desplegar.sh` lee el dominio de `.env`** y levanta antes `db`, `redis` y `rabbitmq` (en un servidor recién creado aún no existen). Al terminar bien, deja la versión en `.env` con `sed`: un `docker compose …` lanzado después a mano usa la buena, no `latest` (módulo 67 §1).
- ***Migrations* primero**, con la versión nueva, mientras sigue sirviendo la vieja. Por eso las *migrations* deben ser **compatibles hacia atrás** (*backward compatible*; módulo 10: añadir campo con valor por defecto → desplegar → usarlo → en otra versión, quitar lo viejo). Si una *migration* rompe el código viejo, hay una ventana de errores.
- ***Health check*** tras el *deployment* y **vuelta atrás automática** (*rollback*) si no responde.
- 🔎 **El `|| echo` del `up` no es decorativo.** Comprobado desplegando una versión rota a propósito con el `compose.prod.yaml` del proyecto, donde el proxy espera a que `web` esté `healthy`: `up` termina con error ("*dependency failed to start: container gastos-web-1 is unhealthy*"). Sin el `||`, con `set -e` el script se pararía **ahí**: sin *health check*, sin *rollback* y con la web rota sirviendo. Con el `||`, el *deployment* acaba en "❌ … volviendo a 0.1.0", y 20 s después `web` vuelve a estar `healthy` con la *image* anterior.
- *Rollback* a mano: `VERSION=1.3.2 ./infra/desplegar.sh` (si la *migration* de la 1.4.0 no era reversible, el código 1.3.2 debe tolerar el *schema* nuevo: otra razón para *migrations* compatibles).

> 🔎 Los dos *workflows* de este módulo pasaban `actionlint` 1.7 (que además revisa con `shellcheck` los `run:`) y `desplegar.sh` pasa `shellcheck`. Los pasos de SSH sin *actions* de terceros son posteriores: comprobados con `bash -n` y validando el YAML, aún sin pasar por `actionlint`.

### *Secrets*

| *Secret* | Dónde |
|---|---|
| *SSH key* de *deployment* (`SERVIDOR_SSH_KEY`) | GitHub → *Environment* `produccion` (una clave **solo** para desplegar, con usuario sin `sudo` si es posible) |
| Huella del servidor (`SERVIDOR_KNOWN_HOSTS`) | El mismo *Environment*: la salida de `ssh-keyscan -t ed25519 <host>`, comprobada una vez a mano en el servidor (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`) |
| Usuario y dirección del servidor (`SERVIDOR_USUARIO`, `SERVIDOR_HOST`) | El mismo *Environment* |
| *Environment variables* de la app (`DJANGO_SECRET_KEY`, contraseñas…) | En el **servidor**, en `/opt/gastos/.env` (`chmod 600`), no en GitHub |
| `GITHUB_TOKEN` | Automático en cada ejecución (para publicar en GHCR) |

En el servidor, para descargar *images* privadas de GHCR: `docker login ghcr.io` con un *token* de solo lectura (`read:packages`), o haz públicas las *images* si el código es abierto.

## 6. Más allá

- ***Staging environments*** (preproducción): el mismo *workflow* con `environment: staging` al hacer *merge* a `main`, y producción con *tags*.
- ***Zero-downtime deployment* con varias *replicas***: con una sola VM, `up -d` recrea el *container* web (unos segundos de corte). Para cero cortes: dos *replicas* y que el proxy reparta (*load balancing*), o una plataforma que lo gestione.
- **Dependabot** (`.github/dependabot.yml`) para PRs automáticos de actualización de `uv`, `npm`, Actions y Docker.
- ***Pre-commit hooks*** (`pre-commit` con `ruff`, `prettier`) para que los errores de formato no lleguen a la CI.

---

## ❌ Errores típicos

- Tests contra SQLite en la CI y PostgreSQL en producción.
- No comprobar *migrations* pendientes (`makemigrations --check`).
- Desplegar `:latest` sin *immutable tag* (imposible volver atrás con certeza).
- *Images* x86 para un servidor ARM (`exec format error`).
- *Migrations* después de arrancar el código nuevo, o *migrations* incompatibles con el código anterior.
- *Secrets* de la app en el repositorio o en los *logs* de la CI.
- Desplegar sin *health check*.
- Usar la clave SSH personal (con acceso a todo) para la CI.

---

## 🏋️ Ejercicio

> 📌 **Sobre qué proyecto.** Como en el 64: estos ejercicios son de **Gastos**. Léelos ahora y hazlos en el módulo 83.

1. Crea `ci.yml` con los *jobs* `backend` y `frontend`; valídalo con `actionlint` y haz que pase en GitHub.
2. Protege `main` para exigir que la CI esté en verde.
3. Rompe a propósito: un *model* sin *migration*, un test, un *budget* de Angular; comprueba que la CI falla en cada caso.

> Sin GitHub a mano, los pasos `run:` de un *workflow* se pueden ejecutar en local con un *script* de 30 líneas (está en la solución), o con [`act`](https://github.com/nektos/act), que los ejecuta en *containers*.
4. Crea `release.yml` que construya y publique las *images* `backend` y `proxy` para la plataforma del servidor en GHCR al crear el *tag* `v0.1.0`. ¿Qué cambiarías si el servidor fuera ARM?
5. Escribe `desplegar.sh` con *migrations*, *health check* y *rollback*; pruébalo en una VM (o en local con Compose) desplegando una versión rota.
<details>
<summary>Solución</summary>

Los dos *workflows* y el *script* de *deployment* son los del proyecto final:

```yaml
# .github/workflows/ci.yml
name: CI

on:
  pull_request:
  push:
    branches: [main]
  workflow_call: # release.yml la llama antes de construir nada

concurrency:                                   # cancela ejecuciones viejas de la misma rama
  group: ci-${{ github.ref }}
  cancel-in-progress: true

permissions:
  contents: read # leer el código, y nada más: ni escribir en el repo ni publicar paquetes

jobs:
  backend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend

    services:                                  # contenedores auxiliares durante el job
      postgres:
        image: postgres:17
        env:
          POSTGRES_DB: gastos
          POSTGRES_USER: gastos
          POSTGRES_PASSWORD: gastos
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U gastos" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]

    env:
      DJANGO_SETTINGS_MODULE: config.settings.test
      DATABASE_URL: postgres://gastos:gastos@localhost:5432/gastos
      REDIS_URL: redis://localhost:6379/1
      DJANGO_SECRET_KEY: ci-no-es-secreto
      JWT_SIGNING_KEY: ci-no-es-secreto

    steps:
      - uses: actions/checkout@v6

      - uses: astral-sh/setup-uv@v7
        with:
          enable-cache: true
          cache-dependency-glob: backend/uv.lock

      - name: Sistema (WeasyPrint, Tesseract, gettext)
        working-directory: .
        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 tesseract-ocr tesseract-ocr-spa gettext

      - name: Dependencias
        run: uv sync --locked

      - name: Lint y formato
        run: |
          uv run ruff check .
          uv run ruff format --check .

      - name: Migraciones al día
        run: uv run python manage.py makemigrations --check --dry-run

      - name: Tests
        run: uv run pytest -n auto --cov --cov-report=xml --cov-fail-under=85

      - name: Esquema OpenAPI sin avisos y sin cambios sin commitear
        run: |
          uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
          git diff --exit-code schema.yml

      - name: check --deploy con ajustes de producción
        env: # prod.py exige todas estas (sin valores por defecto, a propósito): sin ellas, ImproperlyConfigured
          DJANGO_SETTINGS_MODULE: config.settings.prod
          DJANGO_SECRET_KEY: ci-una-clave-larga-y-aleatoria-solo-para-el-check-deploy-0123456789 # la del job es corta: W009
          DJANGO_ALLOWED_HOSTS: gastos.example.com
          DJANGO_CSRF_TRUSTED_ORIGINS: https://gastos.example.com
          FRONTEND_URL: https://gastos.example.com
          IA_API_KEY: ci
          BANCO_WEBHOOK_SECRET: ci
          S3_BUCKET: ci
          S3_ENDPOINT_URL: https://s3.example.com
          S3_ACCESS_KEY: ci
          S3_SECRET_KEY: ci
          SMTP_HOST: ci
          SMTP_USER: ci
          SMTP_PASSWORD: ci
          SENTRY_DSN: ""
        run: uv run python manage.py check --deploy --fail-level WARNING

      - name: Auditoría de dependencias
        # Las del PROYECTO, las de uv.lock: sin -r, pip-audit audita el entorno donde corre, que con uvx es el suyo
        # propio (pip-audit y sus dependencias) y saldría limpio aunque Django tuviera un CVE
        run: |
          uv export --frozen --no-emit-project --quiet -o requisitos.txt
          uvx pip-audit --strict --disable-pip -r requisitos.txt
        continue-on-error: true                 # informa sin bloquear (decide tu política)

  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json

      - run: npm ci
      - run: npx prettier --check .                           # formato
      - name: fronteras (reglas de dependencia entre features, core y shared, módulo 80)
        run: npm run lint
      - run: npm run api:tipos # la versión exacta de package.json: una nueva no cambia esquema.ts por su cuenta
      - run: git diff --exit-code src/app/core/api/esquema.ts    # tipos sincronizados con la API (módulo 80)
      - run: npx ng test --watch=false
      - run: npx ng build --configuration production          # falla si se superan los budgets (módulo 57)
      - run: npm audit --audit-level=high
        continue-on-error: true
  e2e:
    needs: [backend, frontend]                 # solo si lo rápido ya pasa: E2E es lo más lento
    runs-on: ubuntu-latest
    timeout-minutes: 20

    services:
      postgres:
        image: postgres:17
        env:
          POSTGRES_DB: gastos_e2e                # el nombre que usa config.settings.e2e
          POSTGRES_USER: gastos
          POSTGRES_PASSWORD: gastos
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U gastos -d gastos_e2e" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:                                   # backend de resultados de Celery (el chord de importaciones)
        image: redis:7-alpine
        ports: ["6379:6379"]

    env:
      DATABASE_URL: postgres://gastos:gastos@localhost:5432/gastos_e2e
      DJANGO_SECRET_KEY: ci-no-es-secreto
      JWT_SIGNING_KEY: ci-no-es-secreto
      CELERY_RESULT_BACKEND: redis://localhost:6379/0

    steps:
      - uses: actions/checkout@v6

      - name: Sistema (Tesseract para el OCR real)
        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa

      - uses: astral-sh/setup-uv@v7
        with:
          enable-cache: true
          cache-dependency-glob: backend/uv.lock

      - name: Backend preparado
        working-directory: backend
        env:
          DJANGO_SETTINGS_MODULE: config.settings.e2e
        run: |
          uv sync --locked
          uv run python manage.py migrate --noinput

      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json

      - name: Frontend y navegador
        working-directory: frontend
        run: |
          npm ci
          npx playwright install --with-deps chromium

      - name: Playwright
        working-directory: frontend
        run: npx playwright test               # arranca uvicorn (con preparar_e2e) y ng serve él solo

      - name: Informe y trazas si algo falla
        if: failure()
        uses: actions/upload-artifact@v6
        with:
          name: playwright-report
          path: |
            frontend/playwright-report/
            frontend/test-results/
          retention-days: 7
```

```yaml
# .github/workflows/release.yml — imágenes a GHCR y despliegue en la VM (módulos 66 y 83)
name: Release

on:
  push:
    tags: ["v*"]                    # git tag v1.0.0 && git push --tags
  workflow_dispatch:

permissions:
  contents: read # cada job pide lo suyo: solo `imagenes` publica en GHCR

jobs:
  ci: # la suite entera, sobre ESTE commit: una tag no publica ni despliega lo que no pasa los tests
    uses: ./.github/workflows/ci.yml

  imagenes:
    needs: ci
    permissions:
      contents: read
      packages: write # el único job que lo necesita: el que despliega no puede publicar imágenes
    strategy:
      matrix:
        include:
          - nombre: backend
            contexto: backend
            dockerfile: backend/Dockerfile
          - nombre: proxy
            contexto: .
            dockerfile: infra/proxy.Dockerfile
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - id: meta
        uses: docker/metadata-action@v6
        with:
          images: ghcr.io/${{ github.repository_owner }}/gastos-${{ matrix.nombre }}
          tags: |
            type=semver,pattern={{version}}
            type=sha,prefix=sha-
            type=raw,value=latest,enable=${{ startsWith(github.ref, 'refs/tags/v') }} # no desde un workflow_dispatch en otra rama
      - uses: docker/build-push-action@v7
        with:
          context: ${{ matrix.contexto }}
          file: ${{ matrix.dockerfile }}
          platforms: linux/amd64 # la EC2 (c7i-flex, módulo 68) es x86_64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha,scope=${{ matrix.nombre }}
          cache-to: type=gha,mode=max,scope=${{ matrix.nombre }}

  desplegar:
    needs: imagenes
    if: startsWith(github.ref, 'refs/tags/v')
    runs-on: ubuntu-latest
    environment: produccion
    concurrency: produccion           # nunca dos despliegues a la vez
    steps:
      - uses: actions/checkout@v6
      # ssh y tar del runner, sin actions de terceros: una action fijada por etiqueta (@v1) puede cambiar sin que
      # cambie la etiqueta, y recibiría la clave SSH de producción
      - name: Preparar SSH
        env:
          SSH_KEY: ${{ secrets.SERVIDOR_SSH_KEY }}
          KNOWN_HOSTS: ${{ secrets.SERVIDOR_KNOWN_HOSTS }} # la huella de la VM: sin ella, ssh confiaría en quien conteste
        run: |
          install -m 700 -d ~/.ssh
          printf '%s\n' "$SSH_KEY" > ~/.ssh/despliegue && chmod 600 ~/.ssh/despliegue
          printf '%s\n' "$KNOWN_HOSTS" > ~/.ssh/known_hosts
      - name: Copiar compose e infra
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
        run: |
          tar -cf - compose.prod.yaml infra/desplegar.sh infra/backup.sh \
            | ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "tar -xf - -C /opt/gastos"
      - name: Desplegar
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
          VERSION: ${{ github.ref_name }} # como variable: dentro del texto del script, una tag v1$(…) se ejecutaría
        run: |
          # La orden remota es TEXTO que interpreta el shell del servidor: solo una versión con el formato esperado
          [[ $VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Versión no válida: $VERSION"; exit 1; }
          ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "cd /opt/gastos && VERSION=$VERSION ./infra/desplegar.sh"
      - name: Borrar la clave del runner
        if: always()
        run: rm -f ~/.ssh/despliegue
```

```bash
#!/usr/bin/env bash
# infra/desplegar.sh — se ejecuta EN el servidor: VERSION=v1.4.0 ./infra/desplegar.sh (módulos 66 y 83)
set -euo pipefail
cd /opt/gastos
NUEVA="${VERSION:?Indica la versión: VERSION=v1.4.0 $0}"   # la del entorno: gana a la que Compose lee de .env
# La versión viene del nombre de una tag (o del commit): solo con el formato esperado, que acaba en el .env,
# en un sed y en el nombre de la imagen
[[ $NUEVA =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "❌ Versión no válida: '$NUEVA'"; exit 1; }
# De .env, solo el dominio (para la comprobación de salud). Sin ". ./.env": Compose y bash no leen igual las comillas,
# los $ ni los espacios (una contraseña con $, un DEFAULT_FROM_EMAIL="Gastos <…>"). Compose ya lee .env él solo
DOMINIO=$(grep -E '^DOMINIO=' .env | cut -d= -f2-)
export VERSION="${NUEVA#v}"                    # v1.4.0 → 1.4.0 (la etiqueta de la imagen)
COMPOSE="docker compose -f compose.prod.yaml"
SERVICIOS="web worker worker-ocr beat tasks-worker proxy"

echo "▶ Desplegando $VERSION"
ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver

$COMPOSE pull --quiet
$COMPOSE up -d db redis rabbitmq
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
# --no-deps: migrate ya se ejecutó. Sin él, compose lo vuelve a lanzar (su imagen ha cambiado) con la web y
# el proxy YA parados: ~12 s más sin servicio (medido en el módulo 83). Y || : si algo no arranca, con set -e
# el script terminaría AQUÍ, sin volver atrás; quien decide es la comprobación de salud de abajo.
# shellcheck disable=SC2086
$COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"

echo "▶ Comprobando salud…"
for _ in $(seq 1 30); do
  if curl -fsS "https://${DOMINIO}/health/ready/" >/dev/null; then
    echo "$VERSION" > .version-actual
    # y en .env: cualquier "docker compose …" que se lance después a mano (run, up -d) usará ESTA
    # versión y no la que hubiera en .env (latest, que tras una vuelta atrás puede ser la rota)
    sed -i "s/^VERSION=.*/VERSION=$VERSION/" .env
    docker image prune -f >/dev/null
    echo "✅ $VERSION desplegada"
    exit 0
  fi
  sleep 2
done

if [[ -z $ANTERIOR ]]; then  # "latest" sería la imagen que se acaba de publicar: la misma que no responde
  echo "❌ La versión $VERSION no responde, y es el primer despliegue: no hay versión anterior. Mira los logs."
  exit 1
fi
echo "❌ La versión $VERSION no responde: volviendo a $ANTERIOR"
# shellcheck disable=SC2086
VERSION=$ANTERIOR $COMPOSE up -d --no-deps $SERVICIOS
sed -i "s/^VERSION=.*/VERSION=$ANTERIOR/" .env
exit 1
```

```text
$ actionlint .github/workflows/*.yml        (1.7.7)   → sin errores
$ shellcheck infra/*.sh                               → sin errores
```

**1 y 3. La CI, en verde y rota a propósito.** Sin un repositorio en GitHub, este *script* ejecuta los pasos `run:` de un *job* con su `env` y su `working-directory`, que es lo que hace el *runner*:

```python
# ci_local.py
"""Ejecuta en local los pasos `run:` de un job de un workflow de GitHub Actions (sin los `uses:`).
Uso: python3 ci_local.py RAIZ_PROYECTO JOB [--saltar texto ...]"""
import os, subprocess, sys, time, yaml

raiz, job = sys.argv[1], sys.argv[2]
saltar = sys.argv[sys.argv.index("--saltar") + 1:] if "--saltar" in sys.argv else []
wf = yaml.safe_load(open(os.path.join(raiz, ".github/workflows/ci.yml")))
j = wf["jobs"][job]
dir_job = j.get("defaults", {}).get("run", {}).get("working-directory", ".")
fallos = 0
for paso in j["steps"]:
    if "run" not in paso:
        continue
    nombre = paso.get("name") or paso["run"].splitlines()[0]
    if any(s in nombre or s in paso["run"] for s in saltar):
        print(f"⏭  {nombre}"); continue
    env = {**os.environ, **{k: str(v) for k, v in (j.get("env") or {}).items()}, **{k: str(v) for k, v in (paso.get("env") or {}).items()}}
    cwd = os.path.join(raiz, paso.get("working-directory", dir_job))
    t = time.time()
    r = subprocess.run(["bash", "-eo", "pipefail", "-c", paso["run"]], cwd=cwd, env=env, capture_output=True, text=True)
    ok = r.returncode == 0 or paso.get("continue-on-error")
    fallos += not ok
    print(f"{'✅' if r.returncode == 0 else ('⚠️ ' if ok else '❌')} {nombre}  ({time.time() - t:.0f} s)")
    if r.returncode:
        print("   " + "\n   ".join((r.stdout + r.stderr).strip().splitlines()[-6:]))
sys.exit(1 if fallos else 0)
```

> 🔎 **Dos detalles que hacen que la CI esté en verde desde el primer día:**
>
> - El paso `check --deploy` lleva su propio bloque `env` (§2) porque `prod.py` exige variables sin valor por defecto (`DJANGO_CSRF_TRUSTED_ORIGINS`, `FRONTEND_URL`, `S3_*`, `SMTP_*`…): sin ellas, `ImproperlyConfigured`. Y una `DJANGO_SECRET_KEY` larga: la corta del *job* da el aviso W009 con `--fail-level WARNING`.
> - En el *frontend*, `esquema.ts` fuera de Prettier y el resto formateado (§3).
>
> Ejecutado sobre el proyecto, con PostgreSQL y Redis locales en lugar de los `services:`:
>
> ```
> ⏭  Sistema (WeasyPrint, Tesseract, gettext)
> ✅ Dependencias  (0 s)
> ✅ Lint y formato  (0 s)
> ✅ Migraciones al día  (3 s)
> ✅ Tests  (27 s)
> ✅ Esquema OpenAPI sin avisos y sin cambios sin commitear  (4 s)
> ✅ check --deploy con ajustes de producción  (3 s)
> ✅ Auditoría de dependencias  (1 s)
> ```
>
> ```
> ✅ npm ci  (23 s)
> ✅ npx prettier --check .  (5 s)
> ✅ npx openapi-typescript@7 ../backend/schema.yml -o src/app/core/api/esquema.ts  (3 s)
> ✅ git diff --exit-code src/app/core/api/esquema.ts  (0 s)
> ✅ npx ng test --watch=false  (13 s)
> ✅ npx ng build --configuration production  (24 s)
> ✅ npm audit --audit-level=high  (1 s)
> ```

Rompiendo una cosa cada vez (y deshaciendo con `git checkout .`):

```text
(a) campo nuevo en Cuenta sin migración
❌ Migraciones al día
   Migrations for 'finanzas':  finanzas/migrations/0003_cuenta_nota_interna.py  + Add field nota_interna to cuenta

(b) assert 1 + 1 == 3 en un test parametrizado
❌ Tests
   FAILED finanzas/tests/test_api.py::test_matriz_permisos_movimientos[admin-delete-204]   (y los demás casos)

(c) budget "initial" a 500 kB
❌ npx ng build --configuration production
   ✘ [ERROR] bundle initial exceeded maximum budget. Budget 500.00 kB was not met by 277.40 kB with a total of 777.40 kB.
```

**2. Proteger `main`:** *Settings → Branches → Add rule* (o *Rulesets*), con *Require a pull request before merging* y *Require status checks to pass*, eligiendo `backend`, `frontend` y `e2e` (solo aparecen después de que la CI haya corrido una vez). Por línea de comandos:

```bash
gh api -X PUT repos/OWNER/REPO/branches/main/protection --input - <<'JSON'
{"required_status_checks": {"strict": true, "contexts": ["backend", "frontend", "e2e"]},
 "enforce_admins": true, "required_pull_request_reviews": {"required_approving_review_count": 0},
 "restrictions": null}
JSON
```

`required_pull_request_reviews` con `0` aprobaciones: obliga a pasar por un PR (y por su CI) sin necesitar a otra persona, que es lo que tiene un proyecto de una sola. Con `null`, se podría hacer `push` directo a `main`. En un equipo, `1` o más.

**4. *Images* para el servidor:** `release.yml` (arriba) construye `linux/amd64`, la plataforma de la EC2, de forma nativa en el *runner* (x86). Si el servidor fuera ARM: `platforms: linux/arm64` (o las dos, `linux/amd64,linux/arm64`, si hay máquinas de los dos tipos) y `docker/setup-qemu-action@v4` antes de `buildx`, o un *runner* ARM para no emular. Antes de esperar a que lo haga GitHub, conviene comprobar que todas las dependencias tienen *wheel* para ARM (módulo 64, ejercicio 6: los 220 paquetes la tienen).

**5. *Deployment* con *rollback*, en local con Compose.** Se usaron un *registry* local que hace de `ghcr.io`, `/opt/gastos` con `compose.prod.yaml`, `.env` y `infra/`, y tres versiones de la *image*: 0.1.0 y 0.1.1 buenas, y 0.2.0 **rota** a propósito (la web no arranca, las *migrations* sí):

```dockerfile
FROM ghcr.io/OWNER/gastos-backend:0.1.0
# versión ROTA a propósito: la web no arranca (las migraciones sí)
RUN echo "raise RuntimeError(\"versión rota\")" >> config/asgi.py
```

```text
$ VERSION=v0.1.0 ./infra/desplegar.sh   → ✅ 0.1.0 desplegada            (.version-actual = 0.1.0)
$ VERSION=v0.2.0 ./infra/desplegar.sh   (sin "|| echo" tras el up)
  dependency failed to start: container gastos-web-1 is unhealthy
  → el script TERMINA ahí (set -e): web en 0.2.0 reiniciándose, https://…/health/ready/ sin respuesta
$ VERSION=v0.2.0 ./infra/desplegar.sh   (con "up … || echo")
  ⚠️  docker compose up terminó con error
  ▶ Comprobando salud…
  ❌ La versión 0.2.0 no responde: volviendo a 0.1.0       (exit 1; .version-actual sigue en 0.1.0)
  → 20 s después: gastos-web-1  ghcr.io/…/gastos-backend:0.1.0  Up (healthy)   ready 200
$ VERSION=v0.1.1 ./infra/desplegar.sh   → ✅ 0.1.1 desplegada   (42 s, migraciones incluidas)
```

Mientras se comprueba una versión rota, la web **no responde**: el proxy nuevo espera a una web sana que no llega. Con una sola VM es el precio de este esquema (§6: cero cortes requiere dos *replicas*).
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué comprobarías en la CI de un proyecto Django + Angular?
2. ¿Por qué usar *services* de PostgreSQL/Redis reales en la CI?
3. ¿Qué *tags* pondrías a una *image* y por qué no solo `latest`?
4. ¿En qué orden harías las *migrations* y el *deployment* del código? ¿Qué condición deben cumplir las *migrations*?
5. ¿Cómo volverías a la versión anterior (*rollback*) si un *deployment* falla?
6. ¿Dónde guardarías cada tipo de *secret*?
