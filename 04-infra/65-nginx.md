# 65 · *Reverse proxy*: nginx y Caddy

> **Objetivo:** poner delante de Django y Angular un ***reverse proxy*** (*proxy inverso*) que sirva la SPA y los *static files*, reenvíe `/api` y `/ws` (WebSockets) a Django, termine **HTTPS**, comprima, ponga *headers* de *cache* y de seguridad, limite tamaños y *requests*, y sirva archivos privados con `X-Accel-Redirect`. Con **nginx** (el estándar que verás en todas partes) y con **Caddy** (lo que usaremos en el *deployment* gratuito por su HTTPS automático).
>
> **Documentación oficial:** [nginx: reverse proxy](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [nginx: WebSocket proxying](https://nginx.org/en/docs/http/websocket.html) · [nginx: limit_req](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html) · [Caddy: Caddyfile](https://caddyserver.com/docs/caddyfile) · [Caddy: reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [Caddy: HTTPS automático](https://caddyserver.com/docs/automatic-https) · [Django: despliegue](https://docs.djangoproject.com/en/6.1/howto/deployment/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta haber tocado nunca nginx: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tienes Gastos en un servidor: Gunicorn escucha en el *port* 8000 y la SPA de Angular está compilada en una carpeta. ¿Abres el 8000 a Internet y listo? Esto es lo que pasa:

1. **¿Quién sirve la SPA?** Si lo hace Django, cada `main-….js` (cientos de KB) ocupa un *worker* de Python. Con tres *workers*, tres usuarios descargando JavaScript bloquean la API.
2. **HTTPS.** Alguien tiene que tener el certificado, renovarlo cada 90 días o menos y redirigir HTTP a HTTPS. Gunicorn no está pensado para eso.
3. **Dos orígenes.** Si la SPA está en `app.gastos.com` y la API en `api.gastos.com:8000`, necesitas CORS y la *cookie* del *refresh token* se complica (módulos 29 y 35).
4. **Recargar una ruta de Angular.** Estás en `/hogares/3/tickets` y pulsas F5: el servidor busca un archivo con ese nombre, no existe, **404**.
5. **Clientes lentos y abusivos.** Un móvil con mala cobertura subiendo una foto de 15 MB tiene un *worker* ocupado medio minuto; alguien probando contraseñas, igual.

La solución es una sola pieza delante de todo: un ***reverse proxy*** (*proxy inverso*). **Es la única puerta de entrada**: termina HTTPS, sirve los archivos, pone las *headers* de *cache* y de seguridad, corta lo que es demasiado grande y solo pasa a Django lo que es de Django.

### La idea en una imagen

![Un reverse proxy delante de Django y de la SPA](img/65-proxy.svg)

- **Un dominio, una puerta.** El navegador solo ve `https://gastos.example.com`. Que detrás haya un Django en `web:8000` y una carpeta con la SPA es invisible para él: **sin CORS**.
- ***TLS termination***: el HTTPS acaba en el *proxy*; hacia dentro va HTTP normal. Django sabe que el original era HTTPS por la *header* `X-Forwarded-Proto` (`SECURE_PROXY_SSL_HEADER`, módulo 29).
- **Decide por la ruta.** En nginx, bloques `location`; en Caddy, *matchers* (`@django path /api/*`). `/api/` y `/ws/` van a Django (`proxy_pass` / `reverse_proxy`); el resto son archivos (`file_server`).
- **Un *forward proxy* trabaja para el cliente** (el *proxy* de tu empresa, que sale a Internet por ti). **Un *reverse proxy* trabaja para el servidor**: el cliente cree que habla con la app y habla con el *proxy*. Piensa en la recepción de un hotel: tú no vas a buscar al de mantenimiento, se lo pides a recepción y recepción sabe a quién llamar.

| | nginx | Caddy |
|---|---|---|
| Configuración | `server { location … { proxy_pass … } }` | `dominio { reverse_proxy web:8000 }` |
| HTTPS | A mano: certbot + renovación + *reload* | **Automático** (Let's Encrypt) |
| Lo encontrarás en… | Casi cualquier empresa | Proyectos pequeños, VPS (*Virtual Private Server*) propios; **Gastos** |

### Pruébalo: un *reverse proxy* en 20 líneas

Una carpeta con `spa/index.html` (cualquier HTML), `spa/main-NLPK26ND.js` (cualquier JS), un "Django" de mentira y la configuración de nginx.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/65-nginx/`, fuera de la biblioteca, con Docker Desktop arrancado. Crea ahí `api.py`, `proxy.conf` y `compose.yaml` con el código de abajo, y la SPA de relleno con `mkdir spa && echo '<h1>SPA de Gastos</h1>' > spa/index.html && echo 'console.log("main")' > spa/main-NLPK26ND.js` (el `<h1>` es lo que busca el `grep`). Lanza los comandos desde `65-nginx/` y, al terminar, `docker compose down` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# api.py: un "Django" de mentira que cuenta qué le llega del proxy
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

class Api(BaseHTTPRequestHandler):
    def do_GET(self):
        cuerpo = json.dumps({"ruta": self.path, "X-Forwarded-Proto": self.headers["X-Forwarded-Proto"],
                             "X-Real-IP": self.headers["X-Real-IP"]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(cuerpo)

HTTPServer(("0.0.0.0", 8000), Api).serve_forever()
```

```nginx
# proxy.conf
server {
    listen 80;
    root /srv/frontend;                                  # la SPA compilada

    location ^~ /api/ {                                  # la API → el container "web"
        proxy_pass http://web:8000;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location ~ "-[0-9A-Za-z_-]{8}\.(?:js|css)$" {          # con hash en el nombre: cache de un año
        add_header Cache-Control "public, max-age=31536000, immutable";
    }

    location / {                                         # cualquier otra ruta → index.html
        add_header Cache-Control "no-cache";
        try_files $uri /index.html;
    }
}
```

```yaml
# compose.yaml
services:
  web:
    image: python:3.13-slim
    command: ["python", "-u", "/api.py"]
    volumes: ["./api.py:/api.py:ro"]
  proxy:
    image: nginx:alpine
    ports: ["8080:80"]                                   # el ÚNICO que publica un port
    volumes: ["./proxy.conf:/etc/nginx/conf.d/default.conf:ro", "./spa:/srv/frontend:ro"]
```

```bash
docker compose up -d
for u in /hogares/3/tickets /main-NLPK26ND.js /api/movimientos/; do
  echo "== $u"; curl -si localhost:8080$u | grep -iE '^HTTP|cache-control|^\{|^<h1'
done
curl -s -m 3 localhost:8000/api/ || echo "no responde"      # Django directamente, desde fuera
```

```text
== /hogares/3/tickets
HTTP/1.1 200 OK
Cache-Control: no-cache
<h1>SPA de Gastos</h1>
== /main-NLPK26ND.js
HTTP/1.1 200 OK
Cache-Control: public, max-age=31536000, immutable
== /api/movimientos/
HTTP/1.1 200 OK
{"ruta": "/api/movimientos/", "X-Forwarded-Proto": "http", "X-Real-IP": "172.19.0.1"}
no responde                ← web no publica ningún port: solo el proxy llega a él
```

Lo que tienes que ver:

- **Una ruta de Angular que no es un archivo devuelve `index.html`** (200), gracias a `try_files`. Comenta esa línea, recarga nginx (`docker compose exec proxy nginx -s reload`) y la misma URL da `404 Not Found`: es el "F5 rompe la app".
- **Django recibe la *request* con *headers* nuevas**: `X-Forwarded-Proto` y `X-Real-IP` las ha puesto el *proxy*. Sin ellas, Django no sabría si el cliente usó HTTPS ni quién es.
- Para `web` (`docker compose stop web`) y repite la tercera: **`502 Bad Gateway`**. El *proxy* está bien; lo que no responde es el *upstream*. (Es también lo que verás si el *proxy* arranca antes de que Python esté escuchando.)

![Qué responde el proxy a cada request de una SPA](img/65-spa-cache.svg)

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `proxy_pass` / `reverse_proxy` | Manda a Django solo lo que es de Django | Python sirviendo JavaScript y fotos |
| `try_files $uri /index.html` | Las rutas de Angular funcionan al recargar | **404 con F5** en cualquier pantalla que no sea `/` |
| `Cache-Control: no-cache` en `index.html` | El navegador comprueba siempre si hay versión nueva | Usuarios con la versión vieja días después del *deployment* |
| `immutable` en archivos con *hash* | El navegador no vuelve a pedirlos | Cada visita descarga otra vez todo el JavaScript |
| `X-Forwarded-Proto` / `X-Forwarded-For` | Django sabe que era HTTPS y la IP real | Bucle de redirecciones con `SECURE_SSL_REDIRECT`; el *throttling* ve a todos con la IP del *proxy* |
| `Upgrade` / `Connection` + *timeout* largo | Los WebSockets atraviesan el *proxy* | El WebSocket no conecta o se corta a los 60 s |
| `client_max_body_size` / `max_size` | Corta las subidas enormes antes de Python | Un *worker* ocupado recibiendo 500 MB |
| *Buffering* (por defecto) y `X-Accel-Buffering: no` | Django suelta la *response* aunque el cliente sea lento; lo que va en *streaming* lo apaga por respuesta | Sin *buffering*, cada cliente lento ocupa un *worker*; con él en un *stream*, el chat no se ve hasta el final |
| `limit_req` (*rate limiting*) | Frena la fuerza bruta antes de llegar a Python | Miles de *logins* por minuto contra tu API |
| *Security headers* (HSTS, CSP…) | Protegen el navegador (módulo 29) | Nota baja en securityheaders.com… y menos protección real |

### Dónde lo verás en Gastos

- **`infra/Caddyfile`** (módulo 83): `/api/*`, `/ws/*` y `/health/*` → `reverse_proxy web:8000`; el resto es la SPA con `try_files {path} /index.html`, *cache* de un año para lo que lleva *hash* y 404 para un *chunk* de una versión anterior. Es el §3 de este módulo, más la CSP que genera el *build* de la *image* con los *hashes* de `autoCsp` (`import /etc/caddy/csp.caddy`).
- **`infra/proxy.Dockerfile`** (módulo 83): la *image* del *proxy* lleva **dentro** la SPA compilada; los *static files* de Django los sirve WhiteNoise.
- **`compose.prod.yaml`** (módulos 64 y 83): `proxy` es el **único** *service* con `ports: 80, 443`, y guarda los certificados en el *volume* `caddydata`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Despliegas una versión nueva y un usuario sigue viendo la vieja aunque recargue. ¿Qué <i>header</i> está mal y en qué archivo?</summary>

El `Cache-Control` de `index.html`: tiene *cache* larga. `index.html` es el que dice qué `main-<hash>.js` cargar, así que debe ser `no-cache`. Los `.js` con *hash* sí pueden tener un año: si cambian, cambia su nombre.
</details>

<details>
<summary>2. Django está detrás del <i>proxy</i> con <code>SECURE_SSL_REDIRECT = True</code> y el navegador entra en un bucle de redirecciones. ¿Qué falta?</summary>

Que el *proxy* envíe `X-Forwarded-Proto: https` y que Django lo lea (`SECURE_PROXY_SSL_HEADER`). Sin eso, Django ve llegar HTTP (el tramo interno), redirige a HTTPS, el *proxy* vuelve a mandarle HTTP… para siempre.
</details>

<details>
<summary>3. El usuario sube un ticket de 15 MB y recibe un 413 en HTML en vez del error JSON de la API. ¿Quién lo ha rechazado y por qué es mejor dejar margen?</summary>

El *proxy* (`client_max_body_size 12m`): Django ni se entera. Por eso el límite del *proxy* es algo **mayor** que el de Django (10 MB): así un archivo de 11 MB llega a Django, que responde con el mensaje claro en JSON que Angular sabe mostrar (§2, ejercicio 6).
</details>

<details>
<summary>4. ¿Por qué no publicar directamente el <i>port</i> 8000 de Gunicorn?</summary>

Porque te saltas todo lo anterior: sin HTTPS, sin límites de tamaño ni de *requests*, Python sirviendo archivos y aguantando clientes lentos, y Django expuesto sin las *security headers*. Además, dos orígenes: CORS.
</details>

> **Ahora sí, el detalle.** Por qué el *proxy* (§1), una configuración de nginx completa con WebSockets, *rate limiting*, *headers* y `X-Accel-Redirect` (§2), lo mismo con Caddy y su HTTPS automático (§3), cuál elegir (§4) y cómo comprobarlo (§5). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué hace el proxy y por qué

```
                        ┌───────────────────────── proxy (nginx / Caddy) ──────────────────────────┐
navegador ── HTTPS ──▶  │  /                → SPA de Angular (index.html + JS/CSS con hash)         │
                        │  /api/, /admin/   → Django (gunicorn+uvicorn :8000)                        │
                        │  /ws/             → Django (WebSocket, Channels)                           │
                        │  /static/         → estáticos de Django (admin, DRF)                       │
                        │  /media/privado/  → solo tras autorización de Django (X-Accel-Redirect)    │
                        └────────────────────────────────────────────────────────────────────────────┘
```

- **Un solo dominio** para Angular y la API: sin CORS, la cookie del *refresh* funciona (módulos 29 y 35).
- **TLS** (HTTPS) en el proxy: Django recibe HTTP interno y sabe que el original era HTTPS por `X-Forwarded-Proto` (módulo 29: `SECURE_PROXY_SSL_HEADER`).
- El proxy es **muy eficiente** sirviendo archivos y gestionando miles de conexiones lentas; los procesos de Python, no. Que Python solo atienda lo que necesita Python.

## 2. nginx

Esta es la configuración **clásica** de un Django detrás de nginx, con lo que encontrarás en una empresa: `/admin/`, los estáticos servidos por nginx (`/static/`) y archivos privados en disco (`/media/privado/`). Gastos no usa ninguna de las tres (backoffice propio, WhiteNoise y S3) y va con Caddy: su configuración real es la del §3.

```nginx
# infra/nginx/gastos.conf

upstream django {
    server web:8000;                     # nombre del servicio en Docker Compose
    keepalive 16;
}

# Para WebSockets: Connection: upgrade solo si el cliente lo pide
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

# El X-Request-ID que manda Angular (el que el usuario ve en el aviso de error), y si no trae, el de
# nginx. Con "$request_id" a secas, nginx lo pisaría siempre y esa referencia no aparecería en los
# logs de Django. Django lo valida igualmente (módulo 30): un id con saltos de línea no entra
map $http_x_request_id $id_peticion {
    default $http_x_request_id;
    ""      $request_id;
}

# Rate limiting: 10 peticiones/s por IP en la API, 5/min en el login
limit_req_zone $binary_remote_addr zone=api:10m   rate=10r/s;
limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;
limit_req_status 429;                    # por defecto nginx responde 503, y el interceptor de reintentos
                                         # de Angular (módulo 51) REINTENTA los 503: justo lo contrario

server {
    listen 80;
    server_name gastos.example.com;
    location /.well-known/acme-challenge/ { root /var/www/certbot; }   # renovación de certificados
    location / { return 301 https://$host$request_uri; }               # todo a HTTPS
}

server {
    listen 443 ssl;
    http2 on;                            # nginx ≥ 1.25.1 (antes: listen 443 ssl http2;)
    server_name gastos.example.com;

    ssl_certificate     /etc/letsencrypt/live/gastos.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/gastos.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    client_max_body_size 12m;            # algo más que los 10 MB de Django (tickets, módulo 74): ver §0
    server_tokens off;                    # no anunciar la versión de nginx

    # ── Cabeceras de seguridad, en un archivo aparte: hay que REPETIRLAS en cada location que
    #    tenga su propio add_header (ver "add_header no se hereda", abajo) ──
    include /etc/nginx/seguridad.conf;

    # ── Compresión ──
    gzip on;
    gzip_comp_level 5;
    gzip_types text/css application/javascript application/json image/svg+xml text/plain;
    gzip_min_length 1024;

    # ── API de Django ──
    location ^~ /api/ {
        limit_req zone=api burst=20 nodelay;
        proxy_pass http://django;
        include /etc/nginx/proxy_django.conf;
    }

    location = /api/v1/auth/login/ {
        limit_req zone=login burst=3 nodelay;
        proxy_pass http://django;
        include /etc/nginx/proxy_django.conf;
    }

    location ^~ /admin/ {
        # allow 203.0.113.0/24; deny all;    # opcional: admin solo desde tu IP o VPN
        proxy_pass http://django;
        include /etc/nginx/proxy_django.conf;
    }

    # ── Sondas de salud (módulo 30): sin limit_req (las pide el load balancer cada pocos segundos y un
    #    429 lo haría creer que la app ha caído) y sin access log (miles de líneas al día que no dicen nada).
    #    Sin este bloque, /health/ caería en la SPA de abajo: un 200 con index.html, una sonda que miente ──
    location ^~ /health/ {
        access_log off;
        proxy_pass http://django;
        include /etc/nginx/proxy_django.conf;
    }

    # ── WebSockets (Channels) ──
    location ^~ /ws/ {
        proxy_pass http://django;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 1h;               # conexiones largas: sin esto nginx corta a los 60 s
    }

    # ── Estáticos de Django (admin, DRF) ──
    location ^~ /static/ {
        alias /srv/static/;
        add_header Cache-Control "public, max-age=31536000, immutable";
        include /etc/nginx/seguridad.conf;
    }

    # ── Archivos privados: solo si Django lo autoriza (módulo 20) ──
    location ^~ /media/privado/ {
        internal;                            # inaccesible directamente desde fuera
        alias /srv/media/privado/;
    }

    # ── SPA de Angular ──
    # Los prefijos de arriba llevan ^~: sin él, nginx prueba después las regex y la de abajo GANA a
    # cualquier prefijo. Un /static/fuentes/roboto-latin-AbCd1234.woff2 o un /media/privado/informe-a1b2c3d4.css
    # acabarían aquí (404)
    root /srv/frontend;

    # Solo lo que lleva el hash en el NOMBRE (main-NLPK26ND.js, chunk-C-wDPNTR.js, las fuentes): eso nunca cambia.
    # favicon.ico, los iconos del manifest, ngsw-worker.js o lo de public/ conservan su nombre entre versiones: con
    # immutable no se actualizarían en un año. Esos van por "location /", con no-cache, como index.html
    location ~ "-[0-9A-Za-z_-]{8}\.(?:js|css|woff2?)$" {
        # (Sin "expires 1y": añadiría OTRA cabecera Cache-Control)
        add_header Cache-Control "public, max-age=31536000, immutable";
        include /etc/nginx/seguridad.conf;
        try_files $uri =404;
    }

    location = /index.html {
        add_header Cache-Control "no-cache";             # siempre comprobar si hay versión nueva
        include /etc/nginx/seguridad.conf;
        add_header Content-Security-Policy "default-src 'self'; img-src 'self' data: blob: https:; connect-src 'self' wss://gastos.example.com; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
    }

    location / {
        add_header Cache-Control "no-cache";
        include /etc/nginx/seguridad.conf;
        try_files $uri $uri/ /index.html;                # cualquier ruta de la SPA → index.html
    }
}
```

- `try_files … /index.html` es una redirección **interna**: nginx vuelve a elegir `location` con la URI `/index.html` y aplica el bloque `location = /index.html`, con su CSP. Los archivos que sí existen y no llevan *hash* se quedan en `location /`.
- La CSP va solo en `index.html`: es el documento el que la aplica a todo lo que carga. Con `autoCsp` (módulo 60) el navegador exige además la del `<meta>`, y esta cabecera, con `default-src 'self'` y sin `script-src`, bloquearía los *scripts* en línea que `autoCsp` autoriza con su *hash*: o se añade `script-src` con esos *hashes* (Gastos lo genera con `infra/csp.mjs`, módulo 83), o la cabecera no restringe los *scripts*.
- `limit_req`: `rate=5r/m` no es "cinco por minuto de golpe", es **una cada 12 s**. `burst=3` añade una cola de tres peticiones de margen y `nodelay` las atiende al momento en vez de espaciarlas: de siete *logins* seguidos pasan cuatro (1 + 3) y el resto recibe 429; el margen se recupera a una cada 12 s. `zone=login:10m` es la memoria compartida donde nginx apunta cada IP (`$binary_remote_addr`).

```nginx
# infra/nginx/seguridad.conf (se monta en /etc/nginx/seguridad.conf)
add_header Strict-Transport-Security "max-age=3600; includeSubDomains" always;  # el mismo valor que Django (abajo)
add_header X-Content-Type-Options "nosniff" always;
add_header Referrer-Policy "same-origin" always;
add_header X-Frame-Options "DENY" always;
add_header Permissions-Policy "camera=(self), geolocation=(), microphone=()" always;
```

```nginx
# infra/nginx/proxy_django.conf
proxy_http_version 1.1;
proxy_set_header Connection "";
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Request-ID $id_peticion;         # módulo 30: el del cliente, o uno de nginx
proxy_read_timeout 60s;                              # sin un byte en 60 s, nginx corta (504)
# proxy_buffering on (por defecto): nginx lee la respuesta de Django entera y la envía a su ritmo, y el worker de
# Django queda libre aunque el cliente sea lento. Lo que va en streaming (SSE, el chat del módulo 97, el CSV del 73)
# lo apaga desde Django con la cabecera X-Accel-Buffering: no
# Las security headers de lo que viene de Django, solo una vez: seguridad.conf también se incluye en el server, y
# add_header de nginx AÑADE (no sustituye) a las que ya manda Django (SecurityMiddleware, XFrameOptionsMiddleware)
proxy_hide_header Strict-Transport-Security;
proxy_hide_header X-Content-Type-Options;
proxy_hide_header X-Frame-Options;
proxy_hide_header Referrer-Policy;
```

Detalles que conviene entender:

- **`try_files $uri $uri/ /index.html`**: si alguien recarga `/hogares/3/tickets`, no existe ese archivo; nginx devuelve `index.html` y el *router* de Angular pinta la pantalla. Sin esto, 404 al recargar.
- **Cache**: archivos con *hash* **en el nombre** (`main-NLPK26ND.js`) → un año; `index.html` y lo demás → `no-cache` (si no, los usuarios se quedan con la versión vieja tras el *deployment*). La regex mira el *hash*, no la extensión: `favicon.ico`, los iconos del *manifest* o `ngsw-worker.js` se llaman igual en cada versión, y con `immutable` por extensión no se actualizarían en un año. Es la misma regla que el `@conHash` de Caddy (§3).
- ***Buffering***: por defecto nginx **acumula** la *response* de Django y la envía al ritmo del cliente; el *worker* de Django queda libre aunque el cliente vaya por 3G. Es lo que quieres casi siempre, y lo que rompe lo que va en *streaming* (*server-sent events*, el chat del módulo 97, el CSV del 73): el usuario no vería nada hasta el final. Django lo apaga por respuesta con `X-Accel-Buffering: no` (módulo 24), sin tocar nginx. Y `proxy_read_timeout 60s` corta una respuesta que pase 60 s **sin enviar un byte**: un *stream* que manda algo de vez en cuando no se corta; uno que piensa en silencio, sí.
- **`location ^~ /static/`** (y en `/api/`, `/media/privado/`…): nginx elige primero el prefijo más largo, pero **después prueba las regex**, y si una casa, gana ella. Sin `^~`, un archivo de `/static/` o de `/media/privado/` cuyo nombre acabe como los de Angular (guion, ocho caracteres y `.js`, `.css` o `.woff2`: `/static/fuentes/roboto-latin-AbCd1234.woff2`, un `X-Accel-Redirect` a `/media/privado/informe-a1b2c3d4.css`) caería en la regex de los archivos con *hash*, que lo busca en `/srv/frontend`: 404. Hoy casi ningún nombre lo cumple, pero `^~` quita esa dependencia de cómo se llamen los archivos. `^~` dice "si este prefijo casa, no mires las regex". El `location = /api/v1/auth/login/` (exacto) sigue ganando a todos.
- **`$id_peticion` y no `$request_id`**: el `X-Request-ID` lo genera Angular y lo enseña al usuario en el aviso de error (módulo 51). Si nginx lo sustituyera por el suyo, esa referencia no aparecería en los *logs* de Django. El `map` respeta el del cliente y solo usa el de nginx si no trae ninguno; Django lo valida igualmente (módulo 30). En Caddy basta con no tocar la cabecera.
- **`add_header` no se hereda** si un `location` define los suyos: **todas** las del `server` desaparecen en ese `location`. 🔎 Comprobado con `curl -I`: si el `location` de `index.html` repite solo HSTS y la CSP, la *response* sale **sin** `X-Frame-Options`, `nosniff`, `Referrer-Policy` ni `Permissions-Policy`, y los `.js` (con su propio `add_header Cache-Control`) sin ninguna *security header*. Además, `expires 1y` junto a `add_header Cache-Control` produce **dos** *headers* `Cache-Control`. De ahí `seguridad.conf` incluido en cada `location` con `add_header`.
- **HSTS tiene un solo dueño.** Django también la pone (`SECURE_HSTS_SECONDS`, módulo 29), y la del *proxy* va encima: si el *proxy* dice un año y Django una hora, gana el año desde el primer despliegue. Y HSTS no tiene marcha atrás: el navegador la recuerda todo ese tiempo, aunque luego el certificado falle. Por eso se empieza en una hora y se sube a un año (`31536000`) cuando todo funciona, con **la misma variable** en los dos sitios. En Caddy, `{$SECURE_HSTS_SECONDS:3600}` la lee del entorno del contenedor; en nginx, el valor va escrito y se cambia a la vez que el de Django.
- **`limit_req`** responde **503** por defecto: `limit_req_status 429` (comprobado: con 503, el sexto login seguido daba "Service Unavailable").
- **`X-Forwarded-For`** + `NUM_PROXIES = 1` en DRF (módulo 36) para que Django vea la IP real.
- **`keepalive 16` en el `upstream`** mantiene abiertas hasta 16 conexiones con Django en vez de abrir una por *request*. Solo funciona con HTTP/1.1 y sin la cabecera `Connection: close` que nginx envía por defecto: de ahí `proxy_http_version 1.1` y `Connection ""` en `proxy_django.conf`. En `/ws/` la cabecera es otra porque ahí sí hay que pasar el `upgrade`.
- **WebSockets**: `Upgrade`/`Connection` y un `proxy_read_timeout` largo.
- **`client_max_body_size`**: si es menor que el archivo, nginx responde 413 y Django ni se entera.
- **`limit_req`**: protege antes de llegar a Python (módulo 29).

### X-Accel-Redirect: archivos privados servidos por nginx

```python
# vista de Django: comprueba permisos y delega el envío a nginx (from urllib.parse import quote)
def descargar_ticket(request, pk):
    ticket = get_object_or_404(Ticket.objects.filter(hogar__membresias__usuario=request.user), pk=pk)
    respuesta = HttpResponse()
    # codificada: nginx busca el archivo por la URI, y un espacio o una "ñ" sin codificar no la encuentra
    respuesta["X-Accel-Redirect"] = "/media/privado/" + quote(ticket.imagen.name)
    respuesta["Content-Type"] = ""                        # que lo deduzca nginx
    respuesta["Content-Disposition"] = f'inline; filename="ticket-{pk}.jpg"'
    return respuesta
```

Django decide **si** se puede (*permissions*) y nginx **envía** el archivo (eficiente). Si los archivos están en S3, se usa una URL firmada (*presigned URL*, módulo 20) en su lugar.

### HTTPS con Let's Encrypt (certbot)

```bash
docker compose run --rm certbot certonly --webroot -w /var/www/certbot -d gastos.example.com --email tu@email --agree-tos
# renovación: certbot renew (cron o contenedor con un bucle) + nginx -s reload
```

Funciona, pero hay piezas que coordinar (*port* 80 para el reto o *ACME challenge*, renovación cada 60-90 días, o antes con los certificados más cortos que anuncia Let's Encrypt, *reload* de nginx). Caddy lo hace solo.

## 3. Caddy: lo mismo, con HTTPS automático

```caddyfile
# infra/Caddyfile
{
    email tu@email.com                              # avisos de Let's Encrypt
}

gastos.example.com {
    encode zstd gzip

    header {
        Strict-Transport-Security "max-age={$SECURE_HSTS_SECONDS:3600}; includeSubDomains"   # el de Django
        X-Content-Type-Options "nosniff"
        Referrer-Policy "same-origin"
        X-Frame-Options "DENY"
        -Server
    }

    # API, WebSockets y sondas → Django (los WebSockets funcionan sin configuración extra; no hay /admin:
    # el backoffice está en la app, módulo 79). X-Request-ID: el que manda Angular pasa tal cual
    @django path /api/* /ws/* /health/*
    handle @django {
        request_body {
            max_size 12MB                           # tickets de hasta 10 MB (módulo 74) + la envoltura multipart
        }
        reverse_proxy web:8000
    }

    # SPA de Angular (los estáticos de Django los sirve WhiteNoise desde la propia app: módulo 64)
    root * /srv/frontend
    # con hash en el nombre (main-NLPK26ND.js, chunk-C-wDPNTR.js, fuentes): caché de un año
    @conHash {
        path_regexp -[0-9A-Za-z_-]{8}\.(js|css|woff2?)$
        file
    }
    handle @conHash {
        header Cache-Control "public, max-age=31536000, immutable"
        file_server
    }
    # con hash pero inexistente (un chunk de la versión anterior): 404, nunca index.html
    @hashPerdido path_regexp -[0-9A-Za-z_-]{8}\.(js|css|woff2?)$
    handle @hashPerdido {
        respond 404
    }
    # todo lo demás (index.html también en rutas profundas, ngsw.json, manifest): revalidar siempre
    handle {
        header Cache-Control "no-cache"
        try_files {path} /index.html
        file_server
    }
}
```

- Los bloques `handle` son **excluyentes**: Caddy ejecuta solo el primero cuyo *matcher* casa (un `handle` sin *matcher* es el "si no"). Un *matcher* con varias líneas las exige todas: `@conHash` = el nombre lleva *hash* **y** (`file`) el archivo existe en `root`.

  | Petición | Bloque | Respuesta |
  |---|---|---|
  | `/main-NLPK26ND.js` (existe) | `@conHash` | 200, *cache* de un año |
  | `/chunk-VIEJO123.js` (no existe) | `@hashPerdido` | 404 (nunca `index.html` con tipo `.js`) |
  | `/hogares/3/tickets` | el `handle` final | `index.html`, `no-cache` |

- 🔎 **Comprobado ejecutando Caddy 2.10 con un *build* real de Angular 22:** una ruta profunda o *deep link* (`/hogares/3/tickets`) devuelve 200 con `index.html` y `Cache-Control: no-cache`; los `.js`, `.css` y fuentes con *hash*, *cache* de un año; y un *chunk* que no existe, 404. Ojo con dos detalles: Angular nombra los archivos con **guion** (`main-NLPK26ND.js`), no con punto como en la época de webpack (`main.abc123.js`), y el *hash* de los *chunks* mezcla mayúsculas, minúsculas, `_` y `-` (`chunk-BAK_5sRo.js`). Una expresión regular (*regex*) que no lo contemple deja los archivos sin *cache*. Por qué el 404 y el `no-cache` en las rutas profundas importan: módulo 83.
- **HTTPS automático**: al arrancar, Caddy obtiene el certificado de Let's Encrypt para `gastos.example.com` (el DNS debe apuntar al servidor y los *ports* 80/443 estar abiertos) y lo **renueva solo**. Redirige HTTP→HTTPS automáticamente.
- `reverse_proxy` ya envía `X-Forwarded-For`, `X-Forwarded-Proto` y `X-Forwarded-Host`, y soporta WebSockets sin directivas extra.
- Para el *rate limiting*, Caddy necesita un módulo externo (`caddy-ratelimit`); con el *throttling* de DRF (módulo 36) y, si usas Cloudflare (módulo 68), sus reglas, es suficiente para un proyecto pequeño.
- Los certificados se guardan en `/data`: **monta un *volume*** (`caddydata:/data`, módulo 64); si no, en cada reinicio pediría certificados nuevos y Let's Encrypt te bloquearía temporalmente por exceso de *requests* (su *rate limit*).

### *Image* del proxy con la SPA dentro

```dockerfile
# syntax=docker/dockerfile:1
# infra/proxy.Dockerfile — Caddy con la SPA dentro (contexto: la raíz del proyecto)
# --platform=$BUILDPLATFORM: Angular se compila en la arquitectura del runner. Lo que sale son archivos estáticos,
# iguales para cualquier plataforma: si un día se publica también arm64, no se compila otra vez bajo QEMU
FROM --platform=$BUILDPLATFORM node:24-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ .
RUN npx ng build --configuration production

FROM caddy:2.10-alpine
COPY infra/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /app/dist/gastos/browser /srv/frontend
```

Así el *deployment* son dos *images* versionadas (*backend* y *proxy*) y nada que copiar a mano al servidor. En el módulo 83 gana tres líneas: la CSP con los *hashes* que calcula Angular, que el `Caddyfile` importa (el archivo completo, en el 64, solución 2).

> 💡 **La variante clásica: el *proxy* sirve también los *static files* de Django.** Otro *stage* `FROM ghcr.io/<usuario>/gastos-backend:<versión> AS backend`, `COPY --from=backend /app/staticfiles /srv/static` y un `handle_path /static/*` en el `Caddyfile`. Ahorra a Django servir el CSS del backoffice, pero ata la *image* del *proxy* a una versión del *backend* (hay que construirla después). Gastos no lo necesita: sus únicos estáticos de Django son los de DRF y los de los informes, y WhiteNoise los sirve con su *cache* desde la propia app.

## 4. nginx o Caddy

| | nginx | Caddy |
|---|---|---|
| HTTPS | Manual (certbot + renovación + *reload*) | **Automático** |
| Configuración | Más verbosa, muy flexible | Concisa |
| Ecosistema | Enorme: lo encontrarás en casi todas las empresas | Creciente |
| *Rate limiting*, *proxy cache*, `X-Accel-Redirect` | Integrados | Con módulos externos, o con otras soluciones (*presigned URLs* de S3) |
| Ideal para | Producción "clásica", control fino | *Deployments* pequeños, VPS propios, empezar rápido |

En el curso: **Caddy en el *deployment* gratuito** (módulo 68) y **nginx explicado a fondo** porque es lo que te vas a encontrar.

## 5. Comprobar la configuración

> 🔎 **Comprobado:** la configuración de nginx de este módulo pasa `nginx -t` (con certificados de prueba y nginx 1.24, cambiando `http2 on;` por `listen 443 ssl http2;`, porque esa directiva no existe antes de la 1.25.1; la *image* oficial `nginx:alpine` actual sí la tiene), y el `Caddyfile` pasa `caddy validate` con Caddy 2.10.

```bash
docker compose exec proxy nginx -t                     # nginx: sintaxis
docker compose exec proxy nginx -s reload              # recargar sin cortar conexiones
docker compose exec proxy caddy validate --config /etc/caddy/Caddyfile
docker compose exec proxy caddy reload --config /etc/caddy/Caddyfile

curl -I https://gastos.example.com/                    # cabeceras de la SPA
curl -I https://gastos.example.com/main-NLPK26ND.js     # caché larga
curl -I https://gastos.example.com/hogares/3/tickets   # 200 (index.html), no 404
```

Y herramientas externas: [SSL Labs](https://www.ssllabs.com/ssltest/) (configuración TLS) y [securityheaders.com](https://securityheaders.com/) (*headers*).

---

## ❌ Errores típicos

- Sin `try_files … /index.html`: 404 al recargar rutas de Angular.
- `index.html` con *cache* larga: los usuarios no ven las nuevas versiones.
- WebSockets sin `Upgrade`/`Connection` o con el *timeout* por defecto (se cortan al minuto).
- `client_max_body_size` menor que el máximo de subida de Django (413).
- `add_header` en un `location` que anula las *security headers* globales.
- Caddy sin *volume* para `/data` (certificados perdidos y bloqueo de Let's Encrypt).
- No pasar `X-Forwarded-Proto` (Django cree que todo es HTTP y redirige en bucle con `SECURE_SSL_REDIRECT`).
- Exponer el *port* 8000 de Django directamente a Internet.

---

## 🏋️ Ejercicio

> 📌 **Sobre qué proyecto.** Como en el 64: estos ejercicios son de **Gastos**. Léelos ahora y hazlos en el módulo 83.

1. Escribe la configuración de nginx de este módulo y valídala con `nginx -t` en un *container* `nginx:alpine`.
2. Escribe el `Caddyfile` y valídalo con `caddy validate`.
3. Con Compose y Caddy en local (`localhost` en vez del dominio: Caddy usa un certificado local), comprueba: la SPA, recargar una ruta profunda, `/api/v1/…` y el WebSocket de notificaciones.
4. Comprueba con `curl -I` las *headers* de *cache* de `index.html` y de un `.js` con *hash*.
5. Implementa la descarga de tickets con `X-Accel-Redirect` en nginx.
6. Sube un archivo de 15 MB y comprueba quién lo rechaza y con qué código.
<details>
<summary>Solución</summary>

**1. nginx.** Los tres archivos del §2 (`gastos.conf`, `seguridad.conf`, `proxy_django.conf`), montados en un *container* que comparte *network* con el `web` del módulo 64:

```bash
docker run --rm --network gastos_default \
  -v ./infra/nginx/gastos.conf:/etc/nginx/conf.d/gastos.conf:ro \
  -v ./infra/nginx/seguridad.conf:/etc/nginx/seguridad.conf:ro \
  -v ./infra/nginx/proxy_django.conf:/etc/nginx/proxy_django.conf:ro \
  -v ./certs:/etc/letsencrypt/live/gastos.example.com:ro \
  nginx:alpine nginx -t
# nginx: configuration file /etc/nginx/nginx.conf test is successful
```

Los certificados de prueba: `openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=gastos.example.com" -keyout certs/privkey.pem -out certs/fullchain.pem`. `nginx -t` exige que existan, aunque sean de mentira.

**2. Caddy:** `caddy validate --config infra/Caddyfile` → `Valid configuration`. El del proyecto lee `{$DOMINIO}` y `{$ACME_EMAIL}` del entorno: sin esas variables, `validate` falla con "*wrong argument count … after 'email'*".

**3 y 4. Contra el *stack* del módulo 64** (Caddy en `https://localhost` y nginx en `:8443`), con `curl -I`. Para tener nginx al lado, un `compose.nginx.yaml` solo para la prueba (la *network* es `gastos_default` porque el proyecto de Compose se llama `gastos`), con la SPA construida en `frontend/dist/gastos/browser`:

```yaml
# compose.nginx.yaml — nginx junto al stack del módulo 64, para comparar con Caddy
services:
  nginx:
    image: nginx:alpine
    ports: ["8443:443"]
    volumes:
      - ./infra/nginx/gastos.conf:/etc/nginx/conf.d/gastos.conf:ro
      - ./infra/nginx/seguridad.conf:/etc/nginx/seguridad.conf:ro
      - ./infra/nginx/proxy_django.conf:/etc/nginx/proxy_django.conf:ro
      - ./certs:/etc/letsencrypt/live/gastos.example.com:ro
      - ./frontend/dist/gastos/browser:/srv/frontend:ro
    depends_on: [web]
```

`docker compose -f compose.prod.yaml -f compose.nginx.yaml up -d nginx`, y las comprobaciones:

> 🔎 **nginx** (con `seguridad.conf` incluido en cada `location` que tiene su propio `add_header`, §2; capturado con HSTS de un año, `max-age=31536000`, el valor final, no con las 3600 s del primer despliegue):
>
> ```
> == HTTP → HTTPS
> 301 → https://gastos.example.com/hogares
> == / y una ruta profunda de la SPA
> / → 200 text/html
> /hogares/1/tickets → 200 text/html
> == cabeceras de index.html (servido por la ruta profunda)
> cache-control: no-cache
> strict-transport-security: max-age=31536000; includeSubDomains
> x-content-type-options: nosniff
> referrer-policy: same-origin
> x-frame-options: DENY
> permissions-policy: camera=(self), geolocation=(), microphone=()
> content-security-policy: default-src 'self'; img-src 'self' data: blob: https:; connect-sr
> == cabeceras de main-NLPK26ND.js
> cache-control: public, max-age=31536000, immutable
> strict-transport-security: max-age=31536000; includeSubDomains
> x-content-type-options: nosniff
> x-frame-options: DENY
> content-encoding: gzip
> == un chunk que no existe
> 404 text/html
> == API y salud
> /api/v1/auth/me/ → 401
> /health/ready/ → 200
> ```
>
> 🔎 **Caddy** (el `Caddyfile` del proyecto):
>
> ```
> == Caddy: index.html por ruta profunda
> HTTP/2 200 
> cache-control: no-cache
> content-security-policy: default-src 'self'; script-src 'strict-dynamic' 'sha256
> strict-transport-security: max-age=31536000; includeSubDomains
> x-content-type-options: nosniff
> x-frame-options: DENY
> == Caddy: main-NLPK26ND.js
> HTTP/2 200 
> cache-control: public, max-age=31536000, immutable
> content-encoding: zstd
> x-frame-options: DENY
> == Caddy: chunk inexistente (chunk-NOEXISTE.js) → 404
> == Caddy: HTTP → 308 https://localhost/hogares
> ```

El `401` de `/api/v1/auth/me/` es correcto: llega a Django y Django responde. A través de los dos *proxies*, la prueba con Playwright del módulo 64 entra, sube un ticket y recibe el aviso por **WebSocket**. Con nginx, la conexión siguió abierta pasados los 60 s gracias a `proxy_read_timeout 1h`. El proyecto no tiene `/admin/` (el *backoffice* está en la app, módulo 79).

**5. `X-Accel-Redirect`.** La *view* del §2 hace el trabajo de Django. Para probar la parte de nginx, basta un "Django" de prueba que conteste solo con la *header*:

```python
# accel.py: autoriza y delega el envío en nginx
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("X-Accel-Redirect", "/media/privado/ticket-1.txt")
        self.send_header("Content-Type", "")
        self.send_header("Content-Disposition", 'inline; filename="ticket-1.txt"')
        self.end_headers()
HTTPServer(("0.0.0.0", 8000), H).serve_forever()
```

```text
$ curl -k https://localhost:8443/descarga-prueba/          (proxy_pass a accel.py)
HTTP/2 200
content-type: text/plain                     ← lo deduce nginx (Content-Type vacío en Django)
content-disposition: inline; filename="ticket-1.txt"
contenido privado
$ curl -k -o /dev/null -w "%{http_code}" https://localhost:8443/media/privado/ticket-1.txt
404                                          ← "internal": desde fuera no existe
```

Con un `.txt` esta prueba no ve el problema del `^~`: la regex de la SPA solo atrapa nombres con guion, ocho caracteres y `.js`, `.css` o `.woff2`. Repítela con `ticket-a1b2c3d4.css`: con `location ^~ /media/privado/` sale el 200; sin el `^~`, la redirección interna cae en la regex de la SPA y responde 404.

**6. Un archivo de 15 MB:**

```text
nginx (client_max_body_size 12m)      → 413 Request Entity Too Large   (Django ni se entera)
Caddy (request_body max_size 12MB)    → 413
Un archivo de 11 MB (pasa el proxy)   → 400 {"errors": {"archivo": ["El archivo no puede superar los 10 MB."]}}  ← Django
```

Por eso el proxy deja un margen sobre el límite de Django: el usuario recibe el mensaje claro de la API, en el formato que entiende Angular, y no un 413 en HTML.

Y el límite de *login* de nginx, con `limit_req_status 429`: `401 401 401 401 429 429 429`.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué ventajas tiene poner un *reverse proxy* delante de Django?
2. ¿Por qué `try_files $uri /index.html` en una SPA?
3. ¿Qué *cache* pondrías a `index.html` y a los archivos con *hash*? ¿Por qué?
4. ¿Qué hace falta en nginx para que funcionen los WebSockets?
5. ¿Qué es `X-Accel-Redirect` y qué problema resuelve?
6. ¿Qué ventajas tiene Caddy frente a nginx + certbot?
