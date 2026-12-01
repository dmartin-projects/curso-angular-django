# syntax=docker/dockerfile:1
# .devcontainer/Dockerfile — el entorno de DESARROLLO: donde se ejecutan Django, Celery, Angular y los tests.
# La misma base y los mismos paquetes de sistema que la imagen de producción (backend/Dockerfile): lo que funciona
# aquí funciona en el servidor. Lleva todo lo que usa el curso, desde el primer módulo: no cambia de un módulo a otro.
FROM python:3.13-slim

# Lo de producción: libpq (psycopg), Pango y HarfBuzz (WeasyPrint, módulos 21 y 78), Tesseract en español (OCR,
# módulo 74) y las fuentes DejaVu. Lo de la biblioteca: libmagic (el tipo real de un archivo, módulo 38) y gettext
# (las traducciones, módulo 28). Y lo de desarrollo: git, el cliente de PostgreSQL (psql), age (los secretos del
# módulo 86), socat (los reenvíos de abajo) y lo básico de una shell
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu-core \
        tesseract-ocr tesseract-ocr-spa curl libmagic1t64 gettext \
        git postgresql-client age socat sudo less procps openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# uv (la misma versión que la imagen de producción) y Node 24 (el de Angular), copiados de sus imágenes oficiales
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# El navegador de Playwright (los E2E, módulo 82) con sus librerías: la versión, la de frontend/package-lock.json.
# Con NAVEGADOR=0, solo las librerías (unos 400 MB menos; los E2E no se podrán ejecutar)
ARG PLAYWRIGHT_VERSION=1.64.1 NAVEGADOR=1
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$NAVEGADOR" = 1 ]; then npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium; \
    else npx -y playwright@${PLAYWRIGHT_VERSION} install-deps chromium; fi \
    && mkdir -p /opt/playwright && chmod -R a+rX /opt/playwright && rm -rf /var/lib/apt/lists/* /root/.npm

# localhost:5432 → db:5432, y así con cada servicio de compose (la lista, REENVIOS, en compose.yaml): Django y
# Angular encuentran los servicios donde dicen los docs, y compose.yaml no cambia. En IPv4 y en IPv6 (Node prueba
# primero ::1). Si el servicio no está arrancado, la conexión se abre y se corta enseguida (en tu Mac, se rechaza)
COPY --chmod=755 <<'EOF' /usr/local/bin/reenviar-puertos
#!/bin/bash
for r in $REENVIOS; do
    puerto=${r%%:*} destino=${r#*:}
    socat TCP4-LISTEN:$puerto,bind=127.0.0.1,fork,reuseaddr TCP:$destino &
    socat TCP6-LISTEN:$puerto,bind=[::1],ipv6only=1,fork,reuseaddr TCP:$destino 2>/dev/null &
done
exec sleep infinity
EOF

# Un usuario normal con el uid de tu usuario del Mac (1000 en Linux; Docker Desktop traduce los permisos en macOS)
ARG USUARIO=dev UID=1000
RUN useradd --create-home --uid ${UID} --shell /bin/bash ${USUARIO} \
    && echo "${USUARIO} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/${USUARIO}
USER ${USUARIO}

# Los .venv y node_modules de dentro van en volúmenes (compose.yaml), encima de los de tu carpeta: los de tu Mac son
# de macOS y estos, de Linux. Los .pyc, también aparte: los de tu Mac llevan sus rutas, y un traceback dentro no
# encontraría el código
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PYTHONPYCACHEPREFIX=/home/dev/.cache/pycache
WORKDIR /workspace
