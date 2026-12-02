# Gastos — proyecto final de referencia

El código completo del proyecto final del curso (módulos 70-83), tal como queda al terminar el módulo 83. Úsalo para **comparar** cuando algo no te funcione, no para copiarlo de golpe: el curso explica por qué cada archivo es como es.

Estado comprobado: 173 tests de *backend* (cobertura 93,6 %), 20 de *frontend* (Vitest) y 8 de punta a punta (Playwright), todos en verde.

## Estructura

```
backend/            Django 6.1 + DRF + Celery + Channels (módulos 71-79)
frontend/           Angular 22 (módulos 80-81), Playwright en e2e/ (módulo 82)
infra/              Caddyfile, proxy.Dockerfile, csp.mjs, desplegar.sh, backup.sh (módulo 83)
compose.yaml        infraestructura de desarrollo: PostgreSQL, Redis, RabbitMQ, S3 (RustFS), Mailpit
compose.prod.yaml   producción (módulo 83)
docs/               runbook.md (operar producción, módulo 83)
.github/workflows/  ci.yml (con el job E2E) y release.yml
.devcontainer/      el entorno de desarrollo: Python, uv, Node, Pango, Tesseract y Playwright en un contenedor (módulo 00)
```

## Plan por fases (módulo 70)

| Fase | Módulo | Resultado |
|---|---|---|
| 1. Base | 71 | Proyecto, usuario, hogares y roles, infraestructura de desarrollo |
| 2. Dominio | 72 | Modelos, migraciones, datos por defecto, *seed* |
| 3. API | 73 | CRUD con permisos por hogar, filtros, paginación, exportación |
| 4. Tickets | 74 | Subida → OCR → IA → gasto, con revisión |
| 5. Extractos | 75 | Importación idempotente |
| 6. Tiempo real | 76 | Notificaciones y alertas de presupuesto |
| 7. Dashboard | 77 | Agregaciones y caché |
| 8. Informes | 78 | PDF mensual, email, tareas programadas |
| 9. *Backoffice* | 79 | API de soporte dentro de la app (sin Django admin) |
| 10. *Frontend* | 80, 81 | App Angular completa |
| 11. Calidad | 82 | Tests de todo el *stack* |
| 12. Producción | 83 | Despliegue gratuito con CI/CD (`docs/runbook.md` para operarlo) |

## El entorno de desarrollo (Dev Containers)

Todo se ejecuta **dentro de un contenedor**, con la misma base y los mismos paquetes de sistema que la imagen de
producción (`backend/Dockerfile`): Python 3.13, `uv`, Node 24, Pango (WeasyPrint), Tesseract en español (OCR) y el
navegador de Playwright. En tu Mac solo hacen falta **Docker Desktop** y **VS Code** con la extensión *Dev
Containers*. Nada de `brew install`: lo que funciona aquí funciona en el servidor.

1. Abre la carpeta del repo en VS Code y elige **Dev Containers: Reopen in Container**. La primera vez construye la
   imagen (`.devcontainer/Dockerfile`, unos minutos) e instala las dependencias (`uv sync` y `npm ci`).
2. Las terminales de VS Code ya son **dentro** del contenedor: los comandos de abajo y los de los módulos se escriben
   igual. PostgreSQL, Redis, RabbitMQ, S3 y Mailpit arrancan con él (`compose.yaml` + `.devcontainer/compose.yaml`).
   `compose.yaml` no cambia: sus servicios publican sus puertos en tu Mac, como siempre, y dentro del contenedor
   `localhost:5432`, `:6379`… llegan a ellos (los reenvía `socat`). Los `docker compose …` de los módulos se lanzan
   desde una terminal del Mac, en la raíz del repo.
3. Claude Code: la extensión se instala dentro; la primera vez, inicia sesión desde su panel.

Sin VS Code, lo mismo desde una terminal del Mac:

```bash
docker compose -f compose.yaml -f .devcontainer/compose.yaml up -d --build
docker compose -f compose.yaml -f .devcontainer/compose.yaml exec dev bash   # y dentro, lo de abajo
```

El `.venv`, `node_modules` y los `.pyc` del contenedor van en volúmenes, no en tu carpeta: no se mezclan con los de
macOS si algún día ejecutas algo fuera. Cada repo del curso es su propio proyecto de compose (`gastos-base-dev`): sus
contenedores y su base de datos no se mezclan con los de otro.

## Arrancar en local

Dentro del contenedor (desde la raíz del repo):

```bash
# 1. El bucket "gastos" en el S3 local (o créalo en la consola: http://localhost:9001/rustfs/console/, rustfs / rustfs12345)
(cd backend && uv run python -c "import boto3; boto3.client('s3', endpoint_url='http://localhost:9000', aws_access_key_id='rustfs', aws_secret_access_key='rustfs12345', region_name='us-east-1').create_bucket(Bucket='gastos')")

# 2. Backend
cd backend
cp .env.example .env              # pon tu IA_API_KEY de Gemini si quieres leer tickets con IA
uv run python manage.py migrate
uv run python manage.py seed      # demo@example.com / demo12345-demo, con datos de ejemplo
uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000   # API en http://localhost:8000/api/docs/ (0.0.0.0: que se vea desde el Mac)

# 3. Procesos en segundo plano (cada uno en su terminal, desde backend/)
uv run celery -A config worker -l info -Q default,ocr
uv run celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
uv run python manage.py db_worker --queue-name "*"

# 4. Frontend
cd ../frontend
npx ng serve --host 0.0.0.0       # http://localhost:4200 (el proxy envía /api y /ws a Django)
```

Personal de soporte (el *backoffice* está dentro de la app, no hay Django admin): regístrate o usa el usuario demo y ejecuta `uv run python manage.py personal demo@example.com`.

## Tests

```bash
cd backend && uv run pytest -n 2 --cov                 # 208 tests
cd frontend && npx ng test --watch=false                # 29 tests
# punta a punta (módulo 82): una vez, crea la BD de E2E
PGPASSWORD=gastos createdb -h localhost -U gastos gastos_e2e   # el cliente de PostgreSQL ya está en el contenedor
cd backend && DJANGO_SETTINGS_MODULE=config.settings.e2e uv run python manage.py migrate
cd ../frontend && npx playwright test   # el navegador ya está en el contenedor
```
