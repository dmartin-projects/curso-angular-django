# Biblioteca: el proyecto de práctica del curso (módulos 00-68)

El código de la app de práctica que se usa en los **ejemplos y ejercicios** de las Partes 1 a 4 del curso, con **todos los ejercicios ya resueltos**. Úsalo para **comparar** después de intentarlo tú: la solución explicada de cada ejercicio está en el desplegable "Solución" de su módulo.

Cada carpeta es un repositorio de git con un commit por módulo (o por ejercicio): `git log --oneline` para ver la lista y `git show <commit>` para ver qué cambió.

| Carpeta | Qué es | Módulos |
|---|---|---|
| `backend/` | Django 6.1 + DRF: libros, socios, préstamos, multas, tickets, notificaciones | 01-39 (y 64-68 para Docker y despliegue) |
| `frontend/` | Angular 22 contra la API del backend | 40-62 |
| `gastos-ws/` | *Workspace* de Angular con dos apps y una librería compartida (`@gastos/ui`) | 63 |
| `docker-compose.yml` | Servicios de apoyo: PostgreSQL, Redis, RabbitMQ, S3 (RustFS) y Mailpit | 00 |
| `.devcontainer/` | El entorno de desarrollo: Python, uv, Node y las librerías de sistema, en un contenedor | 00 |
| `consumidor/` | App que instala esa librería desde un registro npm privado (Verdaccio) | 63 |

## Arrancarlo

Todo se ejecuta **dentro de un contenedor de desarrollo** (`.devcontainer/`, módulo 00), con Python 3.13, `uv`,
Node 24 y las librerías de sistema que usa el curso (Pango para los PDF, libmagic, gettext…). En tu Mac solo hacen
falta **Docker Desktop** y **VS Code** con la extensión *Dev Containers*: abre esta carpeta y elige **Dev Containers:
Reopen in Container**. La primera vez construye la imagen e instala las dependencias de `backend/` y `frontend/`; las
terminales de VS Code ya son dentro, y PostgreSQL, Redis, RabbitMQ, S3 y Mailpit arrancan con él, en `localhost`.

Los pasos detallados están en los módulos 00 (entorno), 01 (proyecto Django) y 40 (proyecto Angular). En resumen,
dentro del contenedor:

```bash
cd backend
cp .env.example .env          # y cambia DJANGO_SECRET_KEY y JWT_SIGNING_KEY
uv run python manage.py migrate
uv run pytest                 # los tests del backend
uv run python manage.py runserver 0.0.0.0:8000   # 0.0.0.0: que se vea desde el navegador del Mac

cd ../frontend
npx ng serve --host 0.0.0.0   # http://localhost:4200, con el proxy hacia :8000
npx ng test --watch=false
npm run lint                  # ESLint y las reglas de dependencia entre features (módulo 40)
```

Sin VS Code: `docker compose -f docker-compose.yml -f .devcontainer/compose.yaml up -d --build` y
`docker compose -f docker-compose.yml -f .devcontainer/compose.yaml exec dev bash`.

Redis, RabbitMQ, el S3 local (RustFS) y el servidor de correo de pruebas (Mailpit) están en `docker-compose.yml` (el del módulo 00) y arrancan con el contenedor de desarrollo: los módulos que los usan no necesitan nada más. `docker-compose.yml` no cambia por el contenedor: sus servicios publican sus puertos en tu Mac, y dentro del contenedor `localhost:5432`, `:6379`… llegan a ellos (los reenvía `socat`). Los `docker compose …` de los módulos (`docker compose up -d redis`, `docker compose exec db psql …`) se lanzan desde una terminal del Mac, en esta carpeta, y actúan sobre esos mismos contenedores (el proyecto `biblioteca-dev`).

> El proyecto final del curso (módulos 70-108) es otro: **Gastos**, en `code_base/2.proyecto-final-gastos` (la base de la Parte 5), `code_base/3.proyecto-final-gastos-soluciones-ejercicios` (los ejercicios de 70-86 resueltos) y `code_base/4.proyecto-final-ampliado` (las ampliaciones, 84-108).
