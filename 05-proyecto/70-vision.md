# 70 · Proyecto final: visión y arquitectura

> **Objetivo:** definir el proyecto final antes de escribir una línea: qué problema resuelve, sus requisitos, el modelo de datos (*data model*), la arquitectura de *services*, las decisiones técnicas (y por qué), el contrato de la API (*API contract*) y el plan por fases. El proyecto, **"Gastos"**, es una aplicación de control de gastos domésticos compartidos que usa **todo** lo visto en el curso.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta código: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Imagina que empiezas Gastos como empiezan muchos proyectos personales: `startproject`, un *model* `Gasto`, una *view* que recibe la foto del ticket y llama a la IA… y a las tres semanas:

1. **La subida de un ticket tarda 12 segundos** porque el OCR y la IA corren dentro de la *request*. Si la IA se cae, se cae tu web.
2. **Necesitas ingresos** y creas `Ingreso`, otro *model*, otra API, otros *filters*. El saldo ya no es una suma.
3. **Importas el mismo extracto dos veces** y tienes todos los movimientos duplicados.
4. **Tu pareja ve los gastos de tus compañeros de piso**, porque olvidaste filtrar por hogar en una *view* de las veinte que tienes.

Ninguno es un *bug* que se arregle con una línea: son **decisiones de arquitectura** que hay que tomar **antes** de escribir código, porque cambiarlas después obliga a rehacer *models*, *migrations* y la API. Este módulo es el plano: requisitos (§2), *data model* (§3), arquitectura (§4), contrato de la API (§5) y plan por fases (§7).

### La idea en dos imágenes

![El viaje de un ticket: la request devuelve 202 y el resto pasa en un worker](img/70-ticket.svg)

- **Lo lento, fuera de la *request*** (RNF2). La *view* guarda el ticket como `pendiente`, encola una *chain* de Celery y responde **`202 Accepted`** en milisegundos. El OCR y la IA corren en `worker-ocr`; el resultado llega a Angular por **WebSocket** (Channels).
- **Cada pieza, un trabajo**: Django + DRF para la API, RabbitMQ como *broker* de las *tasks*, Redis para *cache* y *channel layer*, PostgreSQL para los datos, Caddy delante. Es la arquitectura del §4, y cada pieza tiene su módulo del curso.

![Todos los datos cuelgan de un hogar](img/70-hogar.svg)

- **El hogar es el *tenant***: una app *multi-tenant* separa los datos de cada cliente; aquí, de cada casa. Todo (cuentas, movimientos, categorías, tickets…) pertenece a un hogar, y **el hogar va en la URL** (`/hogares/{h}/…`). Así la comprobación "¿eres miembro?" vive en un solo sitio y no en veinte *views* (el *mixin* `HogarDesdeUrlMixin`, módulo 71; lo usan todas las *views* del 73).
- **Un id de otro hogar da 404**, no 403: ni siquiera confirmas que existe. Es la defensa contra ***IDOR*** (*Insecure Direct Object Reference*: cambiar el `id` de la URL y ver datos ajenos).

| Decisión | Alternativa tentadora | Por qué no |
|---|---|---|
| Un `Movimiento` con importe **con signo** | `Gasto` e `Ingreso` separados | Dos de todo; el saldo deja de ser `SUM(importe)` |
| Registro solo con el email | Pedir email y contraseña en el formulario | *Account pre-hijacking*: alguien registra tu email con su contraseña antes que tú. Aquí la contraseña se elige desde el enlace que llega al correo, y la respuesta es la misma exista o no la cuenta (no revela quién está registrado; módulos 35 y 71) |
| `huella` + `UniqueConstraint` | Comprobar duplicados en Python | Dos importaciones a la vez se cuelan entre la comprobación y el `INSERT` (*race condition*) |
| *Nested resources* bajo `/hogares/{h}/` | `/movimientos/?hogar=3` | Un *filter* olvidado en una *view* = fuga de datos |
| OCR e IA en *background tasks* | Llamar a la IA en la *view* | *Requests* de 12 s y una web que cae con la IA |
| `fecha` como `DateField` | `DateTimeField` | Con UTC, un gasto de las 23:30 en Madrid cae en otro día |

### Pruébalo: la base de datos garantiza la idempotencia

La decisión más fina del modelo es la `huella` (ADR-002; un ADR, *Architecture Decision Record*, es la ficha donde se apunta una decisión y su porqué; las cuatro del proyecto están en la solución del ejercicio 2): un *hash* de cuenta + fecha + importe + concepto + nº de ocurrencia ese día, **único por cuenta**. Reimportar un extracto es *idempotent*: el resultado es el mismo lo hagas una vez o diez.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/70-huella/`, fuera de Gastos. Crea ahí `huella.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# huella.py: importar dos veces el mismo extracto sin duplicar (ADR-002)
import hashlib
import django
from django.conf import settings

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["__main__"])
django.setup()
from django.db import IntegrityError, connection, models, transaction

class Movimiento(models.Model):
    cuenta = models.IntegerField()
    fecha = models.DateField()
    importe = models.DecimalField(max_digits=12, decimal_places=2)    # < 0 gasto, > 0 ingreso
    concepto = models.CharField(max_length=200)
    huella = models.CharField(max_length=64, blank=True)
    class Meta:
        app_label = "__main__"
        constraints = [models.UniqueConstraint(fields=["cuenta", "huella"], condition=~models.Q(huella=""),
                                               name="huella_unica_por_cuenta")]

def huella(cuenta, fecha, importe, concepto, n):        # n: ocurrencia ese día (dos cafés iguales)
    return hashlib.sha256(f"{cuenta}|{fecha}|{importe}|{concepto.lower()}|{n}".encode()).hexdigest()

with connection.schema_editor() as editor:
    editor.create_model(Movimiento)

extracto = [("2026-10-03", "-3.20", "CAFE BAR"), ("2026-10-03", "-3.20", "CAFE BAR"), ("2026-10-04", "-54.10", "MERCADONA")]
def importar():
    vistos = {}
    for fecha, importe, concepto in extracto:
        n = vistos[(fecha, importe, concepto)] = vistos.get((fecha, importe, concepto), 0) + 1
        try:
            with transaction.atomic():
                Movimiento.objects.create(cuenta=1, fecha=fecha, importe=importe, concepto=concepto,
                                          huella=huella(1, fecha, importe, concepto, n))
        except IntegrityError:
            print(f"  duplicado, descartado: {fecha} {concepto} {importe}")

print("1.ª importación"); importar()
print("2.ª importación (el mismo extracto)"); importar()
print("movimientos:", Movimiento.objects.count(), "· saldo:", sum(m.importe for m in Movimiento.objects.all()))
```

```bash
uv run --with 'django==6.1.*' python huella.py
```

```text
1.ª importación
2.ª importación (el mismo extracto)
  duplicado, descartado: 2026-10-03 CAFE BAR -3.20
  duplicado, descartado: 2026-10-03 CAFE BAR -3.20
  duplicado, descartado: 2026-10-04 MERCADONA -54.10
movimientos: 3 · saldo: -60.50
```

Lo que tienes que ver:

- **Quien dice "esto ya existe" es la base de datos** (`IntegrityError`), no un `if` en Python. Aunque dos importaciones corran a la vez en dos *workers*, PostgreSQL solo deja pasar una.
- **El saldo es una suma** (`-60.50`) gracias al importe con signo: ni `tipo`, ni dos tablas.
- Quita `|{n}` de la huella y vuelve a ejecutar: en la **primera** importación ya sale `duplicado, descartado: 2026-10-03 CAFE BAR -3.20`. Dos cafés iguales el mismo día son legítimos; el número de ocurrencia los distingue.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Requisitos funcionales (RF) | Saber qué hay que construir y cuándo has terminado | El proyecto crece sin rumbo |
| Requisitos no funcionales (RNF) | Seguridad, *performance*, idempotencia: lo que no se ve en una demo | Se descubren en producción |
| *Data model* antes que el código | Las relaciones y restricciones son lo más caro de cambiar | *Migrations* de datos dolorosas a mitad de proyecto |
| Arquitectura de *services* | Cada proceso hace una cosa (web, *workers*, *beat*…) | Un OCR lento bloquea la API |
| Contrato de la API (§5) | *Backend* y *frontend* acuerdan las URLs antes de empezar | Cambios cruzados constantes entre Angular y Django |
| Plan por fases | Cada fase deja la app funcionando | Tres meses sin nada que enseñar |
| ADR (*Architecture Decision Record*) | El **porqué** de cada decisión queda escrito | Dentro de un año nadie sabe por qué se hizo así (tú tampoco) |

### Dónde encaja en Gastos

- **Es el punto de partida.** Antes, los módulos 01-68 te dieron las piezas por separado; aquí se decide cómo encajan. La tabla del §8 dice qué concepto del curso se practica en cada parte.
- **Después**: el módulo 71 crea el esqueleto (`config/settings/`, `usuarios`, `hogares` y sus *permissions*), el 72 los *models* del §3 y el 73 la API del §5. Del 74 al 79, las funcionalidades (tickets, extractos, tiempo real, *dashboard*, informes, *backoffice*); 80-81, Angular; 82, tests; 83, producción.
- **En el código**: las decisiones del §3 están en `finanzas/models.py` (`Movimiento`, con la `UniqueConstraint` `movimiento_huella_unica`) e `importaciones/deduplicacion.py`; y la carpeta del §6 es la raíz de `code_base/2.proyecto-final-gastos/`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué el <i>endpoint</i> de subir tickets devuelve <code>202</code> y no <code>201</code> con el gasto creado?</summary>

Porque el gasto **aún no existe**: el OCR y la IA tardan segundos y corren en un *worker*. `202 Accepted` significa "lo he recibido y lo procesaré". El resultado llega después por WebSocket (y se puede consultar con `GET …/tickets/{id}/`).
</details>

<details>
<summary>2. Para evitar duplicados, un compañero propone: "antes de crear, compruebo con <code>.exists()</code> si ya hay uno igual". ¿Qué falla?</summary>

Una *race condition*: dos importaciones simultáneas hacen el `exists()` a la vez, las dos ven "no existe" y las dos insertan. Solo una restricción en la base de datos (`UniqueConstraint`) lo garantiza; el `exists()` puede quedarse como optimización.
</details>

<details>
<summary>3. ¿Qué ventaja tiene <code>/hogares/{h}/movimientos/</code> frente a <code>/movimientos/?hogar=3</code> si las dos filtran por hogar?</summary>

Que el hogar es **parte de la ruta**, así que se puede resolver y comprobar la membresía en un *mixin* común a todas las *views* del hogar (`HogarDesdeUrlMixin`, módulo 71). Con un *query param*, cada *view* tiene que acordarse de leerlo y comprobarlo: basta un olvido para un IDOR.
</details>

<details>
<summary>4. "Mercadona" es el mismo para todos: ¿por qué cada hogar tiene sus propios comercios?</summary>

Porque los comercios salen de lo que lee la IA en los tickets de cada hogar. Con un catálogo global, el nombre de la clínica de un hogar (o el de un autónomo con su NIF) aparecería reconocido en los movimientos de otro, y cualquiera podría sembrar nombres subiendo fotos. El hogar es el *tenant* y **ninguna tabla del dominio cruza esa frontera** (§9). El precio: cada hogar aprende sus comercios desde cero.
</details>

> **Ahora sí, el detalle.** El problema (§1), los requisitos con su número (§2), el modelo de datos completo y sus decisiones (§3), la arquitectura con el porqué de cada pieza (§4), el contrato de la API (§5), las carpetas (§6), las fases (§7), qué concepto del curso se practica dónde (§8) y cómo se separan los hogares (§9). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. El problema

Llevar las cuentas de casa es tedioso: tickets en papel que se pierden, extractos del banco en PDF o CSV, gastos compartidos con la pareja o los compañeros de piso, y nunca se sabe en qué se va el dinero hasta fin de mes.

**Gastos** permite:

1. **Fotografiar un ticket** desde el móvil → la app extrae con **OCR + IA** el comercio, la fecha, el total y las líneas, propone una categoría y crea el gasto (con revisión humana si la IA no está segura).
2. **Importar extractos bancarios** (CSV o PDF) → crea los movimientos sin duplicar los que ya existían y los categoriza.
3. **Compartir** las cuentas en **hogares** con distintos roles.
4. Ver un **dashboard** con gasto por categoría, evolución mensual y presupuestos, que se actualiza **en tiempo real** (*real-time*).
5. Recibir **alertas** (presupuesto superado) y un **informe mensual en PDF** por email.

## 2. Requisitos

### Funcionales

| # | Requisito |
|---|---|
| RF1 | Registro solo con el email (la contraseña se elige desde el enlace del correo), login, recuperación de contraseña (módulo 35) |
| RF2 | Crear hogares, invitar miembros por email con rol (`admin`, `miembro`, `lector`) |
| RF3 | Cuentas (banco, efectivo, tarjeta) por hogar |
| RF4 | Movimientos: crear, editar, borrar (según rol), buscar, filtrar, ordenar, exportar a CSV |
| RF5 | Categorías jerárquicas por hogar con color y orden (reordenables con *drag and drop*) |
| RF6 | Subir tickets (foto o PDF) → OCR → IA → gasto propuesto; cola de revisión (*review queue*) si hay dudas |
| RF7 | Importar extractos CSV/PDF con vista previa (*preview*), detección de duplicados y progreso |
| RF8 | Presupuestos mensuales por categoría con alertas al superarlos |
| RF9 | Dashboard: total del mes, por categoría, evolución, acumulado, comparación con el mes anterior |
| RF10 | Informe mensual PDF por email y descargable |
| RF11 | Notificaciones en tiempo real (*real-time*) (ticket procesado, importación terminada, presupuesto superado) |
| RF12 | Backoffice **dentro de la app** (sin el admin de Django) para soporte: salud del sistema, tickets fallidos o atascados y reprocesar, deshacer importaciones, recategorizar en bloque, usuarios, auditoría (*audit log*) |

### No funcionales

| # | Requisito |
|---|---|
| RNF1 | Seguridad: un usuario **nunca** ve datos de un hogar al que no pertenece (IDOR, módulos 29 y 36) |
| RNF2 | Las operaciones lentas (OCR, IA, importación, PDF, emails) **nunca** dentro de la *request* |
| RNF3 | Listados rápidos con miles de movimientos (*indexes*, *cursor pagination*, *virtual scroll*) |
| RNF4 | *Idempotency*: reprocesar un ticket o reimportar un extracto no duplica movimientos |
| RNF5 | Usable en el móvil (PWA instalable, foto desde la cámara) y accesible (*accessibility*: teclado, *screen reader*) |
| RNF6 | Desplegable con el plan gratuito de AWS (módulo 68) y CI/CD |
| RNF7 | Español e inglés; fechas e importes según el idioma y la zona del hogar |
| RNF8 | Tests: *coverage* ≥ 85 % en el *backend*, tests de los flujos críticos en el *frontend* y E2E |

## 3. Modelo de datos (*data model*)

```
Usuario ──< Membresia >── Hogar ──< Cuenta ──< Movimiento >── Categoria (jerárquica, por hogar)
  (rol: admin/miembro/lector)  │                    │  │  └──── Comercio (del hogar, normalizado)
                               │                    │  └─ etiquetas (ArrayField)
                               ├──< Categoria       └── 0..1 Ticket ──< LineaTicket
                               ├──< Presupuesto (categoria, mes, importe)
                               ├──< Ticket (imagen, estado, texto_ocr, datos_ia, confianza)
                               ├──< Importacion (archivo, formato, estado, progreso, resumen)
                               ├──< InformeMensual (mes, pdf)
                               └──< Invitacion (email, rol, token, caduca)

Adjunto (GenericForeignKey → Movimiento, Ticket…)          Notificacion (usuario, tipo, datos, leida)
RegistroAuditoria (GenericForeignKey, usuario, acción, cambios)
```

Cómo se lee: `A ──< B`, un A tiene muchos B (B lleva la FK a A); `B >── A`, lo mismo leído al revés; `0..1`, opcional. `Categoria` y `Ticket` aparecen dos veces porque cuelgan del hogar **y** un movimiento apunta a ellos.

Decisiones de modelado:

- **Importe con signo** (`Decimal`, negativo = gasto, positivo = ingreso) en un único *model* `Movimiento`: sumar es trivial y un extracto bancario ya viene así.
- **`fecha` como `DateField`** (no `DateTimeField`): un gasto es "del día 3", no "del día 3 a las 23:30 UTC" (módulo 28).
- **Huella para duplicados** (`huella`, *hash* de cuenta + fecha + importe + concepto normalizado + nº de ocurrencia) con una *unique constraint* por cuenta: la base de datos garantiza la *idempotency* de las importaciones (RNF4).
- **`Comercio` de cada hogar y normalizado** ("MERCADONA S.A. 1234" → "mercadona"), y la categoría que ese hogar suele ponerle (`sugerir_categoria`: la que eligió antes para ese comercio; el ejercicio 1 del módulo 74 añade lo aprendido al confirmar). Todo lo del dominio cuelga del hogar (§9).
- **Categorías por hogar**, con jerarquía (`padre`) y unas **por defecto** que se crean con el hogar.
- **Estados como *state machines*** explícitas (`Ticket.Estado`, `Importacion.Estado`) con transiciones en *services* (*service layer*; nunca `ticket.estado = ...` desde una *view*):

  ```text
  Ticket:      pendiente → procesando → procesado
                               ├→ revisar  (la IA duda)  → confirmar  → procesado
                               └→ error                  → reprocesar → pendiente   (también desde revisar)
  Importacion: pendiente → analizando → vista_previa → importando → completada
               cualquiera de los pasos → error;  completada o error → deshacer (backoffice) → deshecha
  ```

## 4. Arquitectura

```
                    ┌──────────────────────────── VM (Docker Compose) ────────────────────────────┐
  móvil / PC ──▶ Caddy ──┬─▶ SPA Angular (estáticos)                                             │
   (PWA)       (HTTPS)   ├─▶ /api ────────▶ web (gunicorn + uvicorn, Django + DRF)             │
                         └─▶ /ws ──────────▶ web (Channels) ◀──── Redis (channel layer) ◀─┐       │
                                               │      │                                    │       │
                                    PostgreSQL ◀┘      └─▶ RabbitMQ ─▶ worker (importaciones)      │
                                                                    ─▶ worker-ocr (Tesseract + IA)
                                                                    ◀─ beat (informes, recordatorios)
                                    PostgreSQL ◀─▶ tasks-worker (django.tasks: emails)
                    └──────────────────────────────────────────────────────────────────────────────┘
                              │                     │                         │
                     S3 de AWS (archivos,       API de IA (Gemini/…)    SMTP (Brevo/…), Sentry
                     copias de seguridad)
```

| Pieza | Elección | Por qué (módulo) |
|---|---|---|
| API | Django 6.1 + DRF 3.18 | Módulos 01-39 |
| *Authentication* | JWT: *access* en memoria + *refresh* en cookie `HttpOnly` | 35, 51 |
| *Background tasks* | Celery + RabbitMQ (OCR, IA, importación, informes); `django.tasks` (emails sencillos) | 26 |
| *Real-time* | Channels + Redis | 25 |
| *Cache* | Redis (dashboard, catálogos) con *cache invalidation* por *signals* | 23 |
| Archivos | S3 (RustFS en desarrollo, AWS en producción, sin claves: el rol de la máquina), *presigned URLs* | 20, 68 |
| OCR | Tesseract (local, gratis) | 74 |
| IA | Un LLM (*Large Language Model*) con salida estructurada (*structured output*, JSON) a través de un cliente propio con *circuit breaker* | 27, 74 |
| Frontend | Angular 22: signals, Signal Forms, TanStack Query, zoneless, Material + Tailwind | 40-63 |
| Infra | Docker Compose, Caddy, GitHub Actions, una EC2 con el plan gratuito de AWS | 64-68 |

## 5. El contrato de la API (*API contract*, resumen)

```
POST   /api/v1/auth/login/ · refresh/ · logout/ · registro/ · me/ …          (módulo 35)

GET    /api/v1/hogares/                         POST /api/v1/hogares/
GET    /api/v1/hogares/{id}/                    POST /api/v1/hogares/{h}/miembros/invitar/
GET    /api/v1/hogares/{h}/miembros/            (cambiar rol y expulsar: PATCH · DELETE …/miembros/{id}/)
POST   /api/v1/invitaciones/{token}/aceptar/

GET    /api/v1/hogares/{h}/cuentas/             (CRUD)
GET    /api/v1/hogares/{h}/categorias/          (CRUD) · POST …/categorias/reordenar/
GET    /api/v1/hogares/{h}/movimientos/?fecha_after=&fecha_before=&categoria=&cuenta=&search=&ordering=&cursor=
POST   /api/v1/hogares/{h}/movimientos/         GET …/movimientos/exportar/  (CSV)
GET    /api/v1/hogares/{h}/presupuestos/?mes=2026-10   (CRUD)

POST   /api/v1/hogares/{h}/tickets/             (multipart) → 202 {id, estado: "pendiente"}
GET    /api/v1/hogares/{h}/tickets/?estado=revisar
POST   /api/v1/hogares/{h}/tickets/{id}/confirmar/ · reprocesar/
GET    /api/v1/hogares/{h}/tickets/{id}/archivo/        (URL firmada)

POST   /api/v1/hogares/{h}/importaciones/       (multipart) → 202 · GET …/{id}/ (progreso)
POST   /api/v1/hogares/{h}/importaciones/{id}/confirmar/

GET    /api/v1/hogares/{h}/dashboard/?mes=2026-10
GET    /api/v1/hogares/{h}/informes/ · …/{mes}/pdf/

GET    /api/v1/notificaciones/ · POST …/{id}/leer/
WS     /ws/notificaciones/?ticket=…   (un ticket de un solo uso, no el JWT: módulo 76)
```

***Nested resources*** bajo el hogar (`/hogares/{h}/…`): el hogar está en la URL, así que cada *view* filtra por él y comprueba la membresía (*membership*) en un solo sitio (el *mixin* `HogarDesdeUrlMixin`, módulo 71; lo usan todas las *views* del 73).

## 6. Estructura de carpetas

```
proyecto/
├── backend/
│   ├── config/                 settings (base, dev, test, e2e, prod, build), urls, asgi, celery
│   ├── core/                   modelos abstractos, Adjunto y RegistroAuditoria (contenttypes), grupos de personal,
│   │                           paginación, errores, health, logging, circuit breaker
│   ├── usuarios/               Usuario, auth (JWT con cookie), registro, me
│   ├── hogares/                Hogar, Membresia, Invitacion, permisos por rol
│   ├── finanzas/               Cuenta, Categoria, Comercio, Movimiento, Presupuesto, dashboard
│   ├── tickets/                Ticket, LineaTicket, OCR, cliente de IA, pipeline Celery
│   ├── importaciones/          Importacion, parsers CSV/PDF, deduplicación
│   ├── notificaciones/         Notificacion, consumer, servicios de envío
│   ├── informes/               InformeMensual, PDF, emails, tareas periódicas
│   └── backoffice/             API de soporte para el personal (sin Django admin)
├── frontend/                   Angular 22
├── infra/                      Caddyfile, proxy.Dockerfile, desplegar.sh, backup.sh
├── docs/                       decisiones.md (ADR), runbook.md
├── .devcontainer/              el contenedor de desarrollo (módulo 71)
├── compose.yaml · compose.prod.yaml · .env.example
└── .github/workflows/          ci.yml, release.yml
```

## 7. Plan por fases

| Fase | Módulos | Resultado |
|---|---|---|
| 1. Base | 71 | Proyecto, usuario, hogares y roles, infraestructura de desarrollo |
| 2. Dominio | 72 | *Models*, *migrations*, datos por defecto, *seed* |
| 3. API | 73 | CRUD con *permissions* por hogar, *filters*, *pagination*, exportación |
| 4. Tickets | 74 | Subida → OCR → IA → gasto, con revisión |
| 5. Extractos | 75 | Importación idempotente |
| 6. *Real-time* | 76 | Notificaciones y alertas de presupuesto |
| 7. Dashboard | 77 | *Aggregations* y *cache* |
| 8. Informes | 78 | PDF mensual, email, *scheduled tasks* |
| 9. Backoffice | 79 | API de soporte dentro de la app (sin Django admin) |
| 10. Frontend | 80, 81 | App Angular completa |
| 11. Calidad | 82 | Tests de todo el *stack* |
| 12. Producción | 83 | *Deployment* gratuito con CI/CD |

Cada fase deja la aplicación **funcionando** (aunque incompleta). Haz *commit* al terminar cada una.

## 8. Qué concepto del curso se practica dónde

| Concepto | Dónde |
|---|---|
| FBV / CBV / ViewSets | FBV: *health*, *webhooks*; CBV/`APIView`: dashboard, exportaciones; ViewSets: CRUD; `@action`: confirmar, reprocesar, invitar |
| ORM avanzado | `Subquery`/`Exists` en *permissions*, *window functions* y `TruncMonth` en el dashboard, `GeneratedField` en líneas, `ArrayField` en etiquetas, búsqueda *trigram* (*trigram search*) de comercios, `select_for_update` en la confirmación de tickets |
| *Data migrations* | Categorías por defecto, normalización de comercios, recategorización masiva |
| *Managers* y *QuerySets* | `Movimiento.objects.del_hogar(h).gastos().del_mes(m)` |
| Signals | Invalidar la *cache* del dashboard, alertas de presupuesto, auditoría |
| contenttypes | `Adjunto` y `RegistroAuditoria` genéricos |
| *Object-level permissions* | Roles de `Membresia` en *permissions* de DRF |
| Celery + RabbitMQ | *Pipeline* `chain(ocr, ia, categorizar, notificar)`, importación en lotes (*batches*), *queues* `ocr`/`default` |
| `django.tasks` | Emails de bienvenida, invitación e informes, en su *queue* `emails` (`tasks-worker`) |
| Celery Beat | Informe mensual, recordatorio de tickets por revisar, limpieza |
| Channels | Notificaciones en tiempo real (*real-time*) |
| *Cache* | Dashboard (*cache versioning* por hogar) y catálogos |
| APIs externas | Cliente de IA con *retries* y *circuit breaker* |
| Archivos | Tickets, extractos y PDFs en S3 con *presigned URLs* |
| Email + *templates* + PDF | Invitaciones, informe mensual |
| i18n y *time zones* | Mensajes de la API, informe en el idioma del usuario, meses en la zona del hogar |
| Seguridad | JWT con cookie, CSP, *throttling* de subidas, validación de archivos |
| *Backoffice* propio (sin Django admin) | Cola de revisión de tickets, reproceso, recategorización en bloque, auditoría (módulo 79) |
| Angular: signals, Signal Forms, TanStack Query, *interceptors*, *guards*, `@defer`, *virtual scroll*, CDK *drag and drop*, Material, Tailwind, PWA, WebSockets con RxJS, Chart.js, SignalStore | Módulos 80-81 |
| Testing | pytest + factories + `HttpTestingController` + Playwright (módulo 82) |
| Docker, Caddy, CI/CD, AWS | Módulo 83 |

## 9. *Multi-tenancy*: cómo se separan los hogares

Gastos es *multi-tenant*: muchos hogares en una sola instalación. El *tenant* es el **hogar**, no el usuario (una persona puede estar en varios). Hay tres formas habituales de separarlos:

| Modelo | Cómo | A favor | En contra |
|---|---|---|---|
| Una base de datos por *tenant* | Cada hogar, su base de datos | El aislamiento más fuerte; copiar o borrar un cliente es trivial | Miles de bases de datos: migraciones, conexiones y copias de cada una. Para pocos clientes grandes, no para hogares |
| Un *schema* por *tenant* (`django-tenants`) | Las mismas tablas repetidas en un *schema* de PostgreSQL por hogar; un *middleware* elige el `search_path` según el dominio | Un filtro olvidado no cruza datos | `migrate` recorre todos los *schemas* (lento con miles); el *tenant* sale del dominio (`casa-ana.gastos.app`), y aquí una persona está en varios hogares a la vez; lo que cruza hogares (usuarios, membresías, backoffice, métricas) vive aparte, en el *schema* público |
| *Schema* compartido con `hogar_id` | Todas las filas en las mismas tablas, cada una con su `hogar_id`; cada consulta filtra por él | Una base de datos y un `migrate`; consultar entre hogares (backoffice) es una consulta normal; escala a millones de hogares | El aislamiento depende de que **cada** consulta filtre: hay que hacer que no se pueda olvidar |

Gastos usa el tercero (ADR-004), y lo que lo hace seguro es que el filtro no depende de acordarse:

- **El hogar va en la URL** (`/hogares/{h}/movimientos/`) y un *mixin* común (`HogarDesdeUrlMixin`, módulo 71) comprueba la membresía y el rol antes que nada: un hogar ajeno es un 404.
- **Las consultas parten del hogar** (`Movimiento.objects.del_hogar(...)`), y los *serializers* solo aceptan cuentas y categorías de ese hogar (`campos_del_hogar`, módulo 73).
- **La base de datos lo comprueba donde puede**: la FK compuesta categoría-hogar (ejercicio del módulo 72) y las *unique constraints* por hogar.
- **Ninguna tabla del dominio es global.** Cuentas, categorías, presupuestos, movimientos, tickets, importaciones y comercios cuelgan del hogar. Tampoco los comercios, aunque "Mercadona" sea el mismo para todos: lo que la IA lee en los tickets de un hogar no debe aparecer en otro. (El módulo 72, §9, usa justo este cambio, de tabla global a tabla por hogar, para practicar una *migration* con datos dentro.)
- **Tests de aislamiento**: piden lo de otro hogar y esperan un 404.

Si algún día hiciera falta más (un cliente que exige aislamiento por contrato, una auditoría), el siguiente paso no es cambiar de modelo sino **Row Level Security** de PostgreSQL en todas las tablas: una política `hogar_id = <el hogar de esta conexión>` que la base de datos aplica aunque el código olvide el filtro. La Parte 7 lo hace para el rol con el que el asistente ejecuta SQL (módulo 101). Para toda la app hay que fijar el hogar en cada conexión, y cuidarlo con el *pool* de conexiones y con las tareas de Celery; hoy no compensa, porque el filtro de la URL y los tests ya lo cubren.

---

## 🏋️ Ejercicio

1. Antes de seguir, dibuja tú el modelo de datos (*data model*) y compáralo con el de la sección 3: ¿qué cambiarías?
2. Escribe en un `docs/decisiones.md` tres decisiones técnicas del proyecto con su justificación (formato ADR: contexto, decisión, consecuencias).
3. Crea el repositorio con la estructura de carpetas vacía y un `README.md` con el plan por fases.
<details>
<summary>Solución</summary>

**1. El modelo.** No hay una única respuesta correcta. Las alternativas habituales al dibujarlo, y por qué el proyecto no las sigue:

| Alternativa | Por qué no (en este proyecto) |
|---|---|
| `Gasto` e `Ingreso` como *models* separados | Duplica *endpoints*, *filters* e *indexes*, y un extracto mezcla ambos. Con el signo, el saldo es una suma (ADR-001) |
| `Categoria` global en lugar de por hogar | Cada casa clasifica distinto ("Niños", "Mascota"). Por hogar, más unas por defecto creadas con el hogar |
| `Comercio` global | Aprendería antes (lo que elige un hogar serviría a todos), pero enseñaría a todos lo que lee la IA en los tickets de uno y dejaría sembrar nombres. Por hogar, como todo (ADR-004) |
| `fecha` como `DateTimeField` | Un gasto es "del día 3". Con zona horaria, a las 23:30 en Madrid ya es otro día en UTC (módulo 28) |
| Saldo guardado en `Cuenta` | Se desincroniza con cada edición o borrado. Se calcula al vuelo con un *index* |

Un cambio que sí tendría sentido: un *model* `Transferencia` (o un `par` en `Movimiento`) para los traspasos entre cuentas del mismo hogar, que hoy cuentan como gasto en una e ingreso en otra.

**2. `docs/decisiones.md`:**

````markdown
# Decisiones de arquitectura (ADR)

Formato: contexto → decisión → consecuencias. Una decisión no se borra: si cambia, se escribe otra que la sustituye.

## ADR-001 · Un solo modelo `Movimiento` con importe con signo

- **Estado:** aceptada (fase 2).
- **Contexto:** hay gastos e ingresos; los extractos bancarios traen ambos en una columna con signo; el dashboard suma por mes y categoría.
- **Decisión:** un único modelo `Movimiento` con `importe` `Decimal(12, 2)` negativo para gastos y positivo para ingresos. Nada de `Gasto` e `Ingreso` separados ni de un campo `tipo`.
- **Consecuencias:**
  - ✅ El saldo es `SUM(importe)`; importar un extracto no necesita convertir nada; un solo índice y un solo endpoint.
  - ✅ El *manager* da la semántica: `.gastos()` (`importe < 0`), `.ingresos()`.
  - ⚠️ En la interfaz hay que mostrar valores absolutos y elegir el signo al crear ("Gasto"/"Ingreso"), y un `CheckConstraint` impide el importe 0.

## ADR-002 · Idempotencia de las importaciones en la base de datos (`huella` única)

- **Estado:** aceptada (fase 5).
- **Contexto:** el mismo extracto se importa dos veces, o dos extractos se solapan; las tareas de Celery se pueden ejecutar dos veces (`acks_late`); dos importaciones pueden correr a la vez.
- **Decisión:** cada movimiento importado lleva `huella` = hash de cuenta + fecha + importe + concepto normalizado + número de ocurrencia ese día, con una `UniqueConstraint(cuenta, huella)` (parcial: solo si hay huella). Al importar se descartan las huellas que ya existen y el resto va en un `bulk_create`; si otra importación simultánea inserta la misma huella entre medias, la restricción da `IntegrityError`, el lote entero se deshace y la tarea se reintenta (`autoretry_for`), viéndola ya como duplicada.
- **Consecuencias:**
  - ✅ La garantía no depende del código de la aplicación ni de que no haya carreras: la da PostgreSQL.
  - ✅ Reimportar es seguro y barato; la vista previa distingue "nuevos", "duplicados" y "conciliados" (un gasto manual que el banco confirma).
  - ⚠️ Dos movimientos legítimamente idénticos el mismo día se distinguen solo por el número de ocurrencia: si el banco cambia el orden entre extractos, puede haber un falso duplicado (aceptable; se crea a mano).

## ADR-003 · Backoffice propio en lugar del admin de Django

- **Estado:** aceptada (fase 9).
- **Contexto:** soporte necesita ver tickets atascados, reprocesar, deshacer importaciones y recategorizar. El admin de Django lo permitiría, pero expone *todos* los datos de *todos* los hogares con permisos de modelo, en otra interfaz y con otro sistema de sesión (cookies + CSRF) que el resto de la app (JWT).
- **Decisión:** una API `/backoffice/` solo para personal (`is_staff` + grupo, `manage.py personal`), que responde 404 a quien no lo es, con acciones concretas y auditadas (`RegistroAuditoria`), y sus pantallas dentro de la SPA.
- **Consecuencias:**
  - ✅ Superficie de ataque mínima (sin `/admin/` en producción), mismas reglas de autenticación, cada acción queda en la auditoría.
  - ✅ Pantallas pensadas para las tareas de soporte, no CRUD genérico.
  - ⚠️ Más código que mantener; las tareas imprevistas necesitan un *endpoint* nuevo (o `manage.py shell` en el servidor, documentado en el *runbook*).

## ADR-004 · *Multi-tenancy* con *schema* compartido y `hogar_id`

- **Estado:** aceptada (fase 1).
- **Contexto:** muchos hogares en una sola instalación; una persona puede estar en varios hogares a la vez; soporte y las métricas miran entre hogares.
- **Decisión:** tablas compartidas, con `hogar_id` en todo lo del dominio (también los comercios); el hogar va en la URL y un *mixin* común comprueba la membresía. Ni una base de datos ni un *schema* por hogar (`django-tenants`).
- **Consecuencias:**
  - ✅ Un `migrate`, un *pool* de conexiones, y las consultas entre hogares del backoffice son consultas normales.
  - ✅ Escala con filas, no con *schemas*.
  - ⚠️ El aislamiento depende de filtrar siempre: el *mixin* común, *querysets* que parten del hogar y tests que piden lo de otro hogar y esperan 404.
  - ⚠️ Si algún día hace falta más aislamiento, el siguiente paso es Row Level Security de PostgreSQL en todas las tablas, no cambiar de modelo.
````

La cuarta, ADR-004, es la del §9: si escribiste tres, compárala con la tuya.

**3. El repositorio:** la estructura es la del §6 y el `README.md` del proyecto de referencia (`code_base/2.proyecto-final-gastos/`) tiene el plan por fases y cómo arrancarlo.
</details>


---

## 🎤 Preguntas de entrevista (sobre tu proyecto)

1. ¿Por qué un único *model* `Movimiento` con importe con signo?
2. ¿Cómo garantizas que importar dos veces el mismo extracto no duplica movimientos?
3. ¿Por qué el OCR y la IA no se ejecutan en la *request*?
4. ¿Cómo evitas que un usuario vea los gastos de otro hogar? ¿Por qué no un *schema* por hogar con `django-tenants`?
5. ¿Qué harías si la API de IA está caída?
6. ¿Qué es el *account pre-hijacking*? ¿Por qué el registro de Gastos no pide la contraseña y responde siempre lo mismo?
