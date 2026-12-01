# Curso profesional: Django + DRF + Angular

Curso práctico para **dominar Django, Django REST Framework y Angular moderno** y trabajar con ellos en un entorno profesional. Termina con un proyecto final grande (app de control de gastos) que usa todo lo visto.

- **Versiones:** Django 6.1 (con notas cuando algo cambia en la LTS 5.2), Django REST Framework, Angular 22, Python 3.13, Node LTS, PostgreSQL 17.
- **Fuentes:** documentación oficial de [Django](https://docs.djangoproject.com/), [DRF](https://www.django-rest-framework.org/), [Angular](https://angular.dev/), [RxJS](https://rxjs.dev/), [Celery](https://docs.celeryq.dev/) y [Channels](https://channels.readthedocs.io/). Cada módulo enlaza las páginas en las que se basa.

## Cómo usar este curso

Hazlo **en orden y escribiendo tú el código**. Cada módulo sigue la misma estructura:

1. **Concepto:** qué es y para qué sirve, con enlace a la documentación oficial.
2. **Cómo funciona por dentro:** lo justo para que no sea magia.
3. **Ejemplos de código** comentados.
4. **Forma correcta y errores típicos.**
5. **Ejercicio práctico**, con la solución en un desplegable al final.
6. **Preguntas de entrevista.**

### Cómo está organizado

El curso tiene dos proyectos, con papeles distintos:

**1. Biblioteca: el proyecto de práctica (módulos 00-68).** Cada módulo explica un tema (*models*, *views*, signals, RxJS, Docker…) y lo aplica a una app de biblioteca: libros, socios y préstamos. No es un proyecto final: es el campo de prácticas donde usas cada tema según lo aprendes. Los ejercicios de cada módulo se hacen sobre ella (los de la Parte 4 son de Gastos: se leen ahora y se hacen en el 83), y su solución está en el desplegable "Solución" del propio módulo.

**2. Gastos: el proyecto final (módulos 70-83).** Empieza de cero y usa todo lo anterior. Aquí hay que distinguir dos cosas:

- **El cuerpo de cada módulo** (la explicación con su código) construye Gastos paso a paso. Si sigues los módulos del 70 al 83, al terminar tienes la app completa, probada y desplegada.
- **Los ejercicios de cada módulo** son funcionalidades **extra** para que las implementes tú: salir de un hogar, exportar a Excel, modo oscuro, *zero-downtime deployment*… Su solución está en el desplegable "Solución" del módulo y, además, aplicada al código en `code_base/3.proyecto-final-gastos-soluciones-ejercicios/`.

### Los laboratorios (Pruébalo)

La sección "0. Entiéndelo primero" de cada módulo trae un **Pruébalo**: un ejemplo mínimo que ejecutas para ver la idea funcionando. Es un laboratorio aparte, en su propia carpeta (`~/cursos/labs/<NN>-<nombre>/`), nunca dentro de la biblioteca ni de Gastos, y casi siempre sin proyecto ni *virtual environment*: un archivo y un comando. Cada Pruébalo empieza con una línea 📁 **Dónde:** con la carpeta y los archivos que creas. Las reglas (qué hace `uv run --with`, la app `angular-lab` para los de Angular, los que necesitan Docker) están en [00 · Entorno de trabajo, "Los laboratorios"](00-preparacion/00-entorno.md#los-laboratorios-pruébalo).

### El código: para comparar, no para copiar

Construye tú el código siguiendo los módulos. Las carpetas de `code_base/` sirven para comparar cuando algo no funcione o cuando termines un ejercicio:

| Carpeta | Qué contiene | Cuándo usarla |
|---|---|---|
| `code_base/1.biblioteca-practica/` | La biblioteca con los ejercicios de los módulos 00-68 resueltos, un commit por módulo en `backend/` y `frontend/` (las variantes que se hacen en una rama aparte, SSR (58), i18n (59) y NgRx Store clásico (54 §5), solo están en la solución de su módulo) | Comparar tu solución de un ejercicio de las Partes 1-4 |
| `code_base/2.proyecto-final-gastos/` | Gastos tal como lo construye el cuerpo de los módulos 70-83, sin los ejercicios. Completo, con todos sus tests en verde | Comparar tu proyecto cuando algo no te funcione |
| `code_base/3.proyecto-final-gastos-soluciones-ejercicios/` | Gastos **más** todos los ejercicios de los módulos 71-83 resueltos, un commit por módulo | Comparar tu solución de un ejercicio del proyecto final |
| `code_base/4.proyecto-final-ampliado/` | Gastos **más** las ampliaciones (Parte 6): por cada módulo, un commit con el cuerpo y otro con los ejercicios resueltos. Su README empieza con un resumen de cada ampliación | Comparar tu código de los módulos 84-124 |

La carpeta 3 no corrige nada de la 2: es el mismo proyecto con más funcionalidades.

**Cómo trabajar cada ejercicio:** lee el enunciado, inténtalo sin abrir la solución, y cuando funcione (o si te atascas) abre el desplegable para leer la explicación. Si quieres verlo dentro del proyecto completo, busca el commit de ese módulo en la carpeta que corresponda (`git log --oneline`, luego `git show <commit>`).

**Los *diffs* de los módulos** se sacan de estos repos, que incluyen las soluciones de los ejercicios. Si no hiciste alguno, puede que un *diff* muestre líneas de contexto que tú no tienes: aplica a mano solo las líneas `+` y `-` en su sitio; el resto del módulo no depende de esos ejercicios.

---

## Parte 0: Preparación

| # | Módulo | Contenido |
|---|---|---|
| 00 | [Entorno de trabajo](00-preparacion/00-entorno.md) | Python con `uv`, Node, Docker, PostgreSQL en Docker, editor, Git |
| 01 | [Python que usa Django por dentro](00-preparacion/01-python-para-django.md) | *Decorators*, `*args/**kwargs`, `classmethod`/`staticmethod`, *multiple inheritance*, *mixins* y MRO, *descriptors*, *context managers*, *generators*, *comprehensions*, *type hints* (`Optional`, `Union`, `Any`) con mypy y django-stubs |
| 02 | [JavaScript y TypeScript para Angular](00-preparacion/02-typescript-para-angular.md) | Métodos de arrays, *destructuring*, *spread*/*rest* e *immutability*, *dynamic* `import()`, *Promises* frente a *Observables*; *types*, *interfaces*, *generics*, `enum` frente a *union types*, *utility types*, *classes*, *decorators*, *strict mode* |

## Parte 1: Django

| # | Módulo | Contenido |
|---|---|---|
| 01 | [Arquitectura de Django y ciclo de una *request*](01-django/01-arquitectura.md) | WSGI/ASGI, *middleware*, URL, *view*, *response*. Proyecto y apps, `manage.py`, *settings* por entorno, *environment variables* |
| 02 | [URLs](01-django/02-urls.md) | `path`/`re_path`, *path converters* propios, `include`, *namespaces*, `reverse`, *redirects*, *HTTP status codes* |
| 03 | [*Function-based views* (FBV)](01-django/03-fbv.md) | `HttpRequest`/`HttpResponse`, `JsonResponse`, *decorators* (`require_http_methods`, `login_required`, `cache_page`), cuándo elegir FBV |
| 04 | [*Class-based views* (CBV)](01-django/04-cbv.md) | `View` por dentro (`as_view`, `dispatch`, `setup`), *generic views*, *mixins* y MRO, *mixins* propios, **cuándo elegir FBV o CBV** |
| 05 | [*Forms* y validación](01-django/05-formularios.md) | `Form`/`ModelForm`, `clean_<campo>`/`clean`, *validators* propios, *formsets* (usados en admin y validación de datos importados) |
| 06 | [Modelado con el ORM (*data modeling*)](01-django/06-orm-modelado.md) | *Fields* y *relationships* (FK, M2M con `through`, 1:1), `Meta`, `constraints`, *indexes*, `GeneratedField`, `db_default`, *composite primary keys*, **model inheritance** (*abstract*, *multi-table*, *proxy*), *custom fields* |
| 07 | [Queries con el ORM](01-django/07-orm-consultas.md) | `QuerySet` *lazy*, `filter`/`exclude`/*lookups*, `F`, `Q`, `annotate`/`aggregate`, `Subquery`/`OuterRef`/`Exists`, *database functions*, *window functions*, `Paginator`, ver el SQL generado |
| 08 | [Managers, QuerySets y lookups propios](01-django/08-managers.md) | `Manager` y `QuerySet` propios, `as_manager`, *lookups* y *transforms* propios, *raw SQL* (`raw`, `connection.cursor`) |
| 09 | [Performance e integridad del ORM](01-django/09-orm-rendimiento.md) | N+1, `select_related`, `prefetch_related`/`Prefetch`, `only`/`defer`, `iterator`, `bulk_create`/`bulk_update`, `atomic`, `on_commit`, `select_for_update`, *race conditions*, `EXPLAIN`, ORM *async* |
| 10 | [Migrations](01-django/10-migraciones.md) | Cómo funcionan, *data migrations* (`RunPython`), `squash`, *zero-downtime migrations*, *fixtures* (`dumpdata`/`loaddata`) |
| 11 | [PostgreSQL desde Django](01-django/11-postgresql.md) | `JSONField`, `ArrayField`, *full-text search* (`SearchVector`, `SearchRank`), *trigram*, *GIN indexes* |
| 12 | [Usuarios y *authentication*](01-django/12-autenticacion.md) | *Custom user model*, *hashers*, `LoginView`/`LogoutView`, *password change* y *password reset*, registro, *authentication backends* propios |
| 13 | [Sessions y cookies](01-django/13-sesiones.md) | Cómo funcionan las *sessions*, *session backends*, caducidad (*expiry*), *signed cookies* |
| 14 | [*Authorization*: *permissions*, *groups* y *object-level permissions*](01-django/14-autorizacion.md) | *Permissions* y *groups*, *permissions* propios, `PermissionRequiredMixin`/`UserPassesTestMixin`, **object-level permissions** |
| 15 | [Signals](01-django/15-signals.md) | *Model signals*, de M2M y de *request*, signals propios, `dispatch_uid`, signals y *transactions*, **cuándo no usarlos** y alternativas |
| 16 | [Middleware y context processors](01-django/16-middleware.md) | Middleware propio (tiempos, IP, *headers*), orden de ejecución, middleware *async*, *context processors* |
| 17 | [contenttypes y generic relations](01-django/17-contenttypes.md) | `ContentType`, `GenericForeignKey`, `GenericRelation`, *polymorphic models* |
| 18 | [Django Admin a fondo](01-django/18-admin.md) | `ModelAdmin`, *inlines*, *actions*, *list filters* propios, `autocomplete_fields`, `list_select_related`, *permissions*, *custom views* en el admin, *branding* |
| 19 | [Management commands](01-django/19-comandos.md) | `BaseCommand`, *arguments*, *seeds* de datos, *commands* para tareas de mantenimiento |
| 20 | [Archivos y storages](01-django/20-archivos.md) | `FileField`/`ImageField`, validación, `STORAGES`, S3 (RustFS en local), descargas en *streaming*, *signed URLs*, `staticfiles`, `collectstatic`, WhiteNoise |
| 21 | [Templates para emails y PDFs](01-django/21-plantillas-email-pdf.md) | *Template language* (lo esencial), *template inheritance*, *custom filters*, emails HTML, generar PDFs |
| 22 | [Email](01-django/22-email.md) | *Email backends*, `EmailMultiAlternatives`, adjuntos (*attachments*), envío en *background* |
| 23 | [Cache](01-django/23-cache.md) | *Cache framework*, Redis, *per-view cache* y *low-level cache API*, *cache key versioning*, *cache invalidation* con signals |
| 24 | [Asíncrono y ASGI](01-django/24-async.md) | *Async views*, ORM *async*, `sync_to_async`, cuándo merece la pena, *ASGI servers* |
| 25 | [Channels y WebSockets](01-django/25-channels.md) | *Consumers*, *routing*, *groups*, *channel layers* con Redis, *authentication* de WebSockets, enviar mensajes desde *tasks* y signals |
| 26 | [*Background tasks*: `django.tasks` y Celery + RabbitMQ](01-django/26-tareas.md) | `django.tasks` y cuándo basta. **Celery + RabbitMQ**: *tasks*, *retries*, *idempotency*, *chains*/*groups*/*chords*, *queues* y *priorities*, Celery Beat, Flower. **RabbitMQ sin Celery**: *exchanges* (`direct`/`topic`/`fanout`), *delivery guarantees*, *idempotent consumers*, *retries* con *dead-letter* |
| 27 | [Consumir APIs externas](01-django/27-apis-externas.md) | `httpx`, *timeouts*, *retries* con *backoff*, *circuit breaker*, errores, *mocks* |
| 28 | [Internacionalización (*i18n*), localización (*l10n*) y *time zones*](01-django/28-i18n.md) | *Translations*, *time zones*, formatos de número y fecha, monedas |
| 29 | [Seguridad](01-django/29-seguridad.md) | CSRF, XSS, *clickjacking*, CORS, *security headers*, `SECURE_*`, `check --deploy`, *secrets management* |
| 30 | [*Logging*, *observability* y *debugging*](01-django/30-logging.md) | `LOGGING`, *structured logging*, *profiling* (django-debug-toolbar, django-silk), errores en producción |
| 31 | [Testing en Django](01-django/31-testing.md) | `TestCase` y pytest-django, *factories*, tests de *models*, *views*, signals, *tasks*, *consumers* y APIs externas, *coverage* |

## Parte 2: Django REST Framework

| # | Módulo | Contenido |
|---|---|---|
| 32 | [Fundamentos de Django REST Framework](02-drf/32-fundamentos.md) | `Request`/`Response`, *parsers* y *renderers*, configuración |
| 33 | [Serializers](02-drf/33-serializers.md) | `Serializer` y `ModelSerializer`, validación, serializers *nested* y *writable*, `SerializerMethodField`, *context* |
| 34 | [*Views* de DRF: *generic views*, *mixins*, *ViewSets* y *routers*](02-drf/34-vistas.md) | `@api_view` (FBV), `APIView`, `GenericAPIView` + *mixins*, *generic views*, `ViewSet`/`ModelViewSet`, `@action`, *routers*. **Qué nivel usar en cada endpoint** |
| 35 | [*Authentication* en la API](02-drf/35-autenticacion.md) | JWT con simplejwt (*access*/*refresh*, *token rotation*, *blacklist*), *session* + CSRF para SPA, dónde guardar el token |
| 36 | [*Permissions* y *throttling*](02-drf/36-permisos.md) | *Permission classes*, *permissions* propios y *object-level permissions*, `get_queryset` por usuario |
| 37 | [*Filtering*, *search*, *ordering* y *pagination*](02-drf/37-filtros-paginacion.md) | django-filter, *search* y *ordering*, estilos de *pagination*, *throttling*, *versioning* |
| 38 | [Archivos, errores y documentación de la API](02-drf/38-archivos-errores-docs.md) | *File uploads* por API, *error handling* uniforme, OpenAPI con drf-spectacular |
| 39 | [*Performance* y *testing* de la API](02-drf/39-rendimiento-testing.md) | N+1 en serializers, *cache* en *endpoints*, `APIClient`/`APITestCase` |

## Parte 3: Angular

| # | Módulo | Contenido |
|---|---|---|
| 40 | [Proyecto y components](03-angular/40-componentes.md) | CLI, estructura, *standalone components*, *templates* y *binding*, `@if`/`@for`/`@switch`/`@let`, `track`, `ViewEncapsulation`, `host` y `HostListener`, *lifecycle hooks* |
| 41 | [Signals](03-angular/41-signals.md) | `signal`, `computed`, `effect`, `linkedSignal`, `untracked`; `input`, `output`, `model`; `viewChild`/`viewChildren`/`contentChild` |
| 42 | [Comunicación entre components y *content projection*](03-angular/42-comunicacion.md) | *Parent* y *child components*, `ng-content` con *selectors*, `ng-template`, `ngTemplateOutlet`, *component composition* |
| 43 | [Directives](03-angular/43-directivas.md) | *Attribute directives*, *structural directives*, *host directives* |
| 44 | [Pipes](03-angular/44-pipes.md) | *Built-in pipes* (fecha, moneda, i18n, `async`…), *custom pipes*, *pure* e *impure* |
| 45 | [*Dependency injection*](03-angular/45-di.md) | `inject()`, *providers* (`useClass`/`useValue`/`useFactory`), `InjectionToken`, *hierarchical injectors*, `providedIn`, *environments* |
| 46 | [RxJS a fondo](03-angular/46-rxjs.md) | `Observable`, *hot* y *cold*, **`Subject`/`BehaviorSubject`/`ReplaySubject`/`AsyncSubject`**, `switchMap`/`mergeMap`/`concatMap`/`exhaustMap`, `debounceTime`, `combineLatest`, `shareReplay`, *error handling* |
| 47 | [Signals y RxJS juntos: `toSignal`, `toObservable` y `resource`](03-angular/47-signals-rxjs.md) | `toSignal`/`toObservable`, `resource`/`rxResource`, cuándo usar cada modelo |
| 48 | [*Memory leaks*: cómo se producen y cómo evitarlas](03-angular/48-fugas-memoria.md) | *Subscriptions*, `takeUntilDestroyed`, `DestroyRef`, `async` pipe, *listeners* y *timers*, detectarlas con DevTools |
| 49 | [*Change detection*: zoneless y OnPush](03-angular/49-deteccion-cambios.md) | *Zoneless*, OnPush, qué provoca que se vuelva a pintar (*re-render*) un *component*, `ApplicationRef` |
| 50 | [Router](03-angular/50-router.md) | *Nested routes*, *lazy loading*, *functional guards* y *resolvers*, *preloading*, *route params* como `input`, `queryParams`, View Transitions |
| 51 | [HTTP: `HttpClient`, *interceptors* y `httpResource`](03-angular/51-http.md) | `HttpClient`, *functional interceptors* (token, *refresh*, errores, *retries*), `httpResource`, subida y descarga de archivos con *progress events* |
| 52 | [*Cache* en Angular](03-angular/52-cache.md) | `shareReplay`, *cache interceptor*, *cache* en *services*, TanStack Query para Angular |
| 53 | [Formularios (*forms*)](03-angular/53-formularios.md) | *Template-driven forms* y *typed reactive forms*, `FormArray`, *sync* y *async validators*, `ControlValueAccessor`, Signal Forms |
| 54 | [Gestión de estado (*state management*)](03-angular/54-estado.md) | *Services* con signals, `BehaviorSubject`, NgRx SignalStore, **NgRx Store clásico** (*actions*, *reducers*, *effects*, *selectors*, entity, tests), cuándo usar cada uno |
| 55 | [Angular CDK y Angular Material](03-angular/55-cdk-material.md) | *Virtual scroll*, *drag and drop*, *overlay*, Material, *theming* |
| 56 | [Estilos: Tailwind, *component styles* y diseño *responsive*](03-angular/56-estilos.md) | Tailwind en Angular, *component styles*, diseño *responsive* |
| 57 | [Rendimiento (*performance*)](03-angular/57-rendimiento.md) | `@defer` y sus *triggers*, *bundle budgets*, `NgOptimizedImage`, *infinite scroll*, *web workers*, *profiling* |
| 58 | [SSR, SSG e *hydration*](03-angular/58-ssr.md) | SSR, *prerender* (SSG), *incremental hydration*, `PLATFORM_ID`, SEO (`Title`/`Meta`), cookies en servidor |
| 59 | [Animaciones (*animations*), accesibilidad (*a11y*) e internacionalización (*i18n*)](03-angular/59-animaciones-a11y-i18n.md) | *Animations*, *accessibility* (*a11y*), i18n oficial |
| 60 | [Seguridad (*security*) en el *frontend*](03-angular/60-seguridad.md) | *Sanitization*, XSS, CSP, tokens en el cliente |
| 61 | [PWA y librerías de terceros (*third-party libraries*)](03-angular/61-pwa-librerias.md) | *Service worker*, integrar *third-party libraries* que no son de Angular (*charts*) |
| 62 | [Testing en Angular](03-angular/62-testing.md) | Vitest, `TestBed`, *harnesses*, tests de *HTTP services*, *mocks*, *snapshots*, *E2E tests* con Playwright. Nota sobre Karma/Jasmine |
| 63 | [*Monorepo* y librerías propias (*libraries*)](03-angular/63-librerias.md) | *Workspace* con varias apps, crear y publicar una *library* |

## Parte 4: Infraestructura

| # | Módulo | Contenido |
|---|---|---|
| 64 | [Docker para Django + Angular](04-infra/64-docker.md) | *Multi-stage images* con `uv` (Django) y Node (Angular), Compose de desarrollo y de producción: Django (gunicorn + uvicorn), PostgreSQL, Redis, RabbitMQ, *workers* de Celery por *queues*, Beat, `db_worker`, RustFS (S3 local); *healthchecks* y *memory limits* |
| 65 | [*Reverse proxy*: nginx y Caddy](04-infra/65-nginx.md) | Servir Angular, *proxy* a Django y WebSockets, *security headers*, *HTTP caching* de una SPA, HTTPS automático con Caddy |
| 66 | [*Continuous Integration* y *Continuous Deployment* (CI/CD) con GitHub Actions](04-infra/66-ci-cd.md) | GitHub Actions: *lint*, tests con PostgreSQL y Redis, `check --deploy`, *API types*, *images* en GHCR y *deployment* por SSH con *rollback* |
| 67 | [Puesta en producción: lista de comprobación (*deployment checklist*) completa](04-infra/67-despliegue.md) | `prod.py` completo, servidor Linux endurecido (*server hardening*), *backups* y *restore*, *monitoring*, *logs*, operación diaria |
| 68 | [Producción en AWS con el plan gratuito: una EC2 con Docker Compose](04-infra/68-produccion-gratis.md) | Todo el stack en una EC2 `c7i-flex.large` del plan gratuito de AWS con Docker Compose, dominio y HTTPS; S3 sin claves con el rol de la máquina (perfil de instancia, IMDSv2 y *hop limit*, laboratorio de SSRF); *security group*, Elastic IP, presupuesto sin créditos, encender y apagar para que duren los créditos, y alternativas fuera de AWS |

## Parte 5: Proyecto final, app de control de gastos

El código completo del proyecto terminado está en `code_base/2.proyecto-final-gastos/`, con un README para arrancarlo. Constrúyelo tú siguiendo los módulos y usa esa carpeta solo para comparar cuando algo no te funcione. En `code_base/3.proyecto-final-gastos-soluciones-ejercicios/` está el mismo proyecto con **todos los ejercicios de la Parte 5 resueltos** (módulos 71-83), cada módulo en su propio commit de git (`git log`) para ver qué cambia cada solución.

| # | Módulo | Contenido |
|---|---|---|
| 70 | [Visión y arquitectura](05-proyecto/70-vision.md) | *Requirements*, *data model*, diagrama de servicios, plan por fases |
| 71 | [*Backend* base](05-proyecto/71-backend-base.md) | Proyecto con `uv`, *custom user model*, *settings* por entorno, Docker Compose de desarrollo, Celery, Channels y `django.tasks` configurados |
| 72 | [Modelo de datos (*data model*)](05-proyecto/72-modelo.md) | Hogares y roles, cuentas, movimientos, categorías jerárquicas, comercios con *trigram search*, presupuestos, adjuntos genéricos (*generic relations*) y auditoría (*audit log*) |
| 73 | [La API](05-proyecto/73-api.md) | DRF con JWT (el *refresh* en *cookie* HttpOnly, módulo 71), *permissions* por hogar y rol, *filtering*, *cursor pagination*, errores uniformes, OpenAPI |
| 74 | [Tickets con OCR + IA](05-proyecto/74-tickets-ia.md) | Subida validada por contenido, Tesseract, IA compatible con OpenAI (Gemini u Ollama) con *structured output*, *state machine*, *retries* y *circuit breaker* |
| 75 | [Importar extractos bancarios](05-proyecto/75-extractos.md) | CSV y PDF de bancos españoles, *preview*, duplicados por *fingerprint*, *reconciliation*, *chord* de Celery por *batches*, *undo* |
| 76 | [*Real-time*, notificaciones y alertas de presupuesto](05-proyecto/76-tiempo-real.md) | Notificaciones en la app y por email, WebSocket autenticado con *one-time ticket*, *groups* por usuario y hogar, signals propios |
| 77 | [El *dashboard* (*aggregations* y *cache*)](05-proyecto/77-dashboard.md) | *Conditional aggregation*, *window functions*, *cache versioning*, ETag/304, presupuestos con alertas |
| 78 | [Informes mensuales en PDF, emails y *periodic tasks*](05-proyecto/78-informes.md) | PDF mensual con WeasyPrint, email con `django.tasks`, Celery Beat con `DatabaseScheduler` |
| 79 | [El *backoffice* de soporte, dentro de la app](05-proyecto/79-backoffice.md) | API de soporte sin Django admin: *permissions* por *action* y *group*, tickets atascados, importaciones, usuarios, auditoría, *periodic tasks* |
| 80 | [El *frontend* (I) — base, *session*, hogares y movimientos](05-proyecto/80-frontend-base.md) | Angular 22 *zoneless*, arquitectura por *features* (*pages* *smart*, *components* *presentational*, *services* de *data-access*) con las fronteras comprobadas por ESLint (`angular-eslint` + `eslint-plugin-boundaries`), *types* generados del OpenAPI, *interceptors* (JWT, *refresh* único, errores), *guards*, `signalStore`, TanStack Query, movimientos con *virtual scroll* y Signal Forms, categorías con *drag and drop* |
| 81 | [El *frontend* (II) — *real-time*, tickets, importaciones, *dashboard*, soporte y PWA](05-proyecto/81-frontend-completo.md) | WebSocket con *reconnection* y *cache invalidation*, tickets desde la cámara con progreso, importaciones, *dashboard* con `@defer` y Chart.js, informes, Soporte y PWA |
| 82 | [*Testing* — pytest, Vitest y Playwright *end-to-end*](05-proyecto/82-testing.md) | pytest con *coverage* mínima en el CI, Vitest en las piezas críticas, Playwright *end-to-end* contra el *backend* real (OCR, WebSocket), *job* de E2E y el paso "fronteras" (ESLint) en la CI |
| 83 | [A producción en AWS](05-proyecto/83-produccion.md) | *Settings*, *images*, Caddy con CSP y *cache* de la SPA, Compose de producción, alta del personal sin admin, *release* con *rollback* y la configuración de producción probada antes de subirla |

### Qué concepto se practica en el proyecto

| Concepto | Dónde |
|---|---|
| FBV / CBV / ViewSets | *Health checks* con FBV, registro y ticket de WebSocket con `APIView`/*generic views*, el CRUD con ViewSets |
| Signals | Propios (`ticket_terminado`, `movimientos_cambiados`, `presupuesto_superado`…) que alimentan notificaciones, WebSocket y *cache invalidation* |
| Channels | Notificaciones y "algo ha cambiado" en *real-time*, con *authentication* por ticket |
| Celery + RabbitMQ | OCR + IA (*queue* propia), importación de extractos con *chord*, presupuestos, informes |
| `django.tasks` | Todos los correos |
| Celery Beat | Informe mensual y limpieza nocturna, pausables desde Soporte |
| *Cache* (Redis) | Versión del *dashboard*, *circuit breaker* de la IA, agrupación de eventos, tickets de WebSocket |
| *Object-level permissions* | Hogares compartidos con roles; *permissions* por *action* en el *backoffice* |
| contenttypes | Adjuntos genéricos y auditoría |
| Backoffice sin admin | Soporte dentro de la app (módulo 79) y `manage.py personal` (módulo 83) |
| *Data migrations* | Categorías por defecto para los hogares existentes |
| *Search* | Comercios por *trigram similarity* (`pg_trgm`), movimientos con `SearchFilter` |
| `Subject` / signals / `signalStore` | Búsquedas con *debounce*, *state* del hogar y de las notificaciones |
| *Custom form controls* | Selector de categorías como `FormValueControl` de Signal Forms |
| *Virtual scroll* | Lista de movimientos con *infinite scroll* |
| `@defer` | Gráficos del *dashboard* |
| *Interceptors* | Token JWT, *refresh* único con *requests* en paralelo, errores |
| WebSockets en Angular | Notificaciones y *cache invalidation* de TanStack Query |

## Parte 6: Ampliaciones

Ampliaciones que piden muchas ofertas, añadidas **sobre** Gastos terminado sin tocar el proyecto base (las carpetas 2 y 3 siguen igual). El resultado está en `code_base/4.proyecto-final-ampliado/` (`git log --oneline`: un commit por módulo y otro con sus ejercicios).

La tabla va en orden de lectura: el bloque de despliegue en AWS (86, 86b y 86c) se lee después del 88c, porque sus archivos de Django usan la arquitectura hexagonal del 87 y el 88. Los números de módulo no cambian.

| # | Módulo | Qué se construye |
|---|---|---|
| 84 | [OpenTelemetry y Grafana](06-ampliaciones/84-opentelemetry.md) | *Traces*, *metrics* y *logs* de Django, Celery, PostgreSQL, Redis, S3 y la IA; *logs* enlazados con su *trace*; *dashboard* y *alerts* de Grafana; en local con Tempo, Loki y Prometheus, en producción con un collector y Grafana Cloud (*tail sampling*); errores de Sentry con enlace a su *trace*; sin datos personales y con el *overhead* medido |
| 85 | [Kafka y un *microservice* de estadísticas con FastAPI](06-ampliaciones/85-kafka-fastapi.md) | *Domain events* con *transactional outbox* y un *relay* a Kafka (KRaft, *compacted topics*, orden por *key*); un *microservice* de estadísticas con FastAPI, SQLAlchemy y Alembic y su propia base de datos, que consume en un *consumer group* con *offsets* manuales, proyecta de forma idempotente (*idempotent projection*) y se reconstruye desde el histórico; JWT de Django validado sin preguntarle; una tarjeta nueva en Angular que sobrevive a la caída del servicio; *traces* de Django a FastAPI a través de Kafka; desplegado en la VM con *memory limits* |
| 87 | [Arquitectura hexagonal (I): convenciones y finanzas](06-ampliaciones/87-arquitectura-hexagonal.md) | *Hexagonal architecture* con CQRS y estructura explícita, un archivo por clase: `domain/` (`bo/`, `vo/`, `enums/`, `exceptions/`, `events/`, `read_models/`, `repositories/` con interfaces ABC `I*CommandRepository` e `I*QueryService`), `application/` (un paquete por *use case* con su interfaz y sus `*InputDTO`/`*OutputDTO`; `ports/`) e `infrastructure/` (`api/v1/`, `database/models` y `database/repositories`, `container.py` como *composition root*); una API por app y un router principal que solo monta; tests en espejo de las capas con *fakes*; import-linter en el CI |
| 88a | [Arquitectura hexagonal (II·a): decisiones, `core` y finanzas](06-ampliaciones/88a-hexagonal-decisiones-core-finanzas.md) | Cómo se hablan las apps (*ports* y *anti-corruption layer*), lo común en `core` y lo que finanzas ofrece a las demás |
| 88b | [Arquitectura hexagonal (II·b): hogares, usuarios, tickets e importaciones](06-ampliaciones/88b-hexagonal-hogares-usuarios-tickets-importaciones.md) | Las mismas convenciones en cuatro apps: el OCR y la IA como *ports*, los lectores como *adapters* |
| 88c | [Arquitectura hexagonal (II·c): eventos, informes, notificaciones y *backoffice*](06-ampliaciones/88c-hexagonal-eventos-informes-notificaciones-backoffice.md) | El *outbox* como *port*, Channels como *adapter*, la alarma, import-linter para nueve apps y los tests |
| 86 | [Despliegue profesional: Vercel, *staging* y producción, Terraform y secretos](06-ampliaciones/86-despliegue-profesional.md) | El *frontend* en Vercel con tu dominio (Hostinger) y una preview por *pull request*, con *rewrite* de `/api` a la API de cada entorno, CSP y *cache* en `vercel.json`; *staging* y producción en la misma EC2 de AWS, bajo demanda (dos proyectos de Compose detrás de un único Caddy) y sus bases de datos en Aurora PostgreSQL con autenticación IAM, sin contraseñas; PR → preview, *merge* → *staging*, etiqueta → producción con aprobación y las mismas *images* (*build once, deploy many*); Django detrás de dos *proxies* (IP real, *cookies*, WebSocket directo con validación de *Origin*); *Infrastructure as Code* con Terraform (aws, vercel, hostinger) y `terraform test`; secretos cifrados con SOPS + age y servidos desde SSM Parameter Store; despliegue sin SSH ni claves (GitHub OIDC y SSM Run Command); el correo con tu dominio (SPF, DKIM, DMARC); todo ensayado en local con un Vercel emulado; Duck DNS como alternativa sin dominio |
| 86b | [Los tickets, leídos en una Lambda detrás de SQS](06-ampliaciones/86b-tickets-lambda.md) | Un puerto con dos *adapters* (Celery o SQS) y la Lambda como *adapter* de entrada; imagen propia con Tesseract en ECR; la Lambda sin permisos sobre los datos, con peticiones firmadas (HMAC) a la API; idempotencia, *partial batch response*, *visibility timeout*, DLQ con alarma por SNS; laboratorio con moto |
| 86c | [El monitor de costes](06-ampliaciones/86c-monitor-costes.md) | AWS Budgets con el gasto bruto (sin créditos), avisos por previsión y un freno que para la máquina; Cost Anomaly Detection; un resumen diario por email con Cost Explorer (Lambda y EventBridge Scheduler); la alarma de facturación; el *confused deputy* en las políticas de SNS |
| 89 | [Arquitectura hexagonal (III): el microservicio de estadísticas (FastAPI)](06-ampliaciones/89-hexagonal-microservicio-fastapi.md) | El servicio de estadísticas con **la misma estructura** que el monolito: DTOs de Pydantic, repositorios de SQLAlchemy, *routers* y *schemas* por versión (v1/v2), `Depends` sobre `container.py`, Alembic comprobado en los tests; tabla de equivalencias Django ↔ FastAPI |
| 90 | [OAuth 2.0/2.1 y OpenID Connect a fondo](06-ampliaciones/90-oauth2-oidc.md) | *Authentication* frente a *authorization*; todos los *grants*, PKCE, `state`/`nonce`, ID token, *discovery*, JWKS, revocación, ataques y defensas (RFC 9700), dónde guardar los *tokens* en el navegador (RFC 10017), RBAC/ABAC/ReBAC, *build vs buy*, SAML; Gastos como *authorization server* (django-oauth-toolkit): *authorization code* + PKCE, *refresh* con rotación, *client credentials*, *device flow*, *scope* ∩ rol; `gastos-cli`, un cliente nativo escrito a mano |
| 91 | [*Social login*: Google, GitHub y Apple](06-ampliaciones/91-social-login.md) | Gastos como cliente OIDC con Authlib y el patrón BFF (los *tokens* del proveedor no llegan al navegador); Google (OIDC), GitHub (OAuth 2.0 + su API), Apple (`form_post`, *client secret* JWT) y Microsoft; vinculación de cuentas por (proveedor, `sub`), nunca por email; *pre-account takeover*, *mix-up* y *open redirect*; pruebas con un proveedor OIDC simulado |
| 92a | [MFA y *login* moderno (a): factores, decisiones, dominio y aplicación](06-ampliaciones/92a-mfa-conceptos-dominio-aplicacion.md) | TOTP, códigos de recuperación, *passkeys*, *step-up* y sesiones: qué y por qué, y el núcleo |
| 92b | [MFA y *login* moderno (b): *adapters*, API y *authorization server*](06-ampliaciones/92b-mfa-adapters-api-authorization-server.md) | pyotp, py_webauthn y el cifrado; la API del segundo factor y el ID token con `amr`/`acr` |
| 92c | [MFA y *login* moderno (c): Angular, tests y despliegue](06-ampliaciones/92c-mfa-angular-tests-despliegue.md) | La SPA (autorrelleno, *step-up* que repite la petición), la contraprueba, Playwright y el cierre de la serie |

## Parte 7: Agentes de IA

Un asistente que responde preguntas sobre los gastos del hogar, construido sin *frameworks* de orquestación sobre el Gastos hexagonal (app `asistente` en `code_base/4.proyecto-final-ampliado/`). Proveedor principal: Groq (capa gratuita, API compatible con OpenAI); el núcleo es agnóstico (*port* `ILLM`).

| # | Módulo | Qué se construye |
|---|---|---|
| 93 | [LLMs para developers](07-agentes/93-llms-para-developers.md) | Qué es un LLM para quien programa: tokens, context window, temperature, razonamiento, structured output, coste y límites; el port ILLM y su adapter OpenAICompatibleLLM con el SDK openai sobre Groq (gpt-oss-120b), reintentos solo de lo transitorio, LLMFake y cassettes de llamadas reales; manage.py probar_llm |
| 94 | [El *agent loop*](07-agentes/94-agent-loop.md) | Tool calling escrito a mano: declarar tools con pydantic, ejecutar, devolver los errores al modelo; guardas (MAX_ITERATIONS con última vuelta sin tools, tiempo, cuota por tool, repetidas, resultados recortados); reserva de modelos con circuit breaker; ContextoPregunta de la sesión con Actor LECTOR; manage.py preguntar; agente o workflow (los cinco patrones) |
| 95 | [Diseño de *tools*](07-agentes/95-diseno-de-tools.md) | Una tool por intención, descripciones con el cuándo, argumentos por nombre y con valores por defecto, totales calculados en SQL, texto de terceros marcado; 13 tools sobre finanzas, tickets y servicios externos (con dias_festivos y comparar_meses); servicios externos detrás de ports (Frankfurter, Eurostat, Nager.Date) con un ServicioHttp común: timeout, reintentos, caché, un circuit breaker por servicio y "no lo des de memoria" |
| 96 | [*Prompt* y *context engineering*](07-agentes/96-prompt-y-context-engineering.md) | El system prompt como código (versión, huella, golden file), fechas calculadas en la zona del hogar, qué va en el prompt y qué en las tools, presupuesto de contexto, structured output con tools en una llamada más, idioma y estilo; medido con Groq |
| 97 | [El servicio y el chat](07-agentes/97-el-servicio-y-el-chat.md) | Conversaciones con carpetas y título; la respuesta en streaming por SSE desde DRF (generador async, latidos, cancelación); adjuntos; artefactos (gráficos fijables al dashboard); acciones propuestas por el modelo y confirmadas por la persona; la feature asistente en Angular |
| 98 | [Medir el asistente](07-agentes/98-medir-el-asistente.md) | Trazas y métricas con las convenciones GenAI de OpenTelemetry y la cardinalidad bajo control; un libro de cuentas de tokens y coste por hogar y modelo; cuotas por plan en la zona del hogar (429 con Retry-After antes del stream); panel y alertas de Grafana |
| 99 | [Contexto largo y memoria](07-agentes/99-contexto-largo-y-memoria.md) | Resultados de tools retirados con placeholders, la conversación resumida en Celery, recuerdos de cada persona, el prefijo estable que Groq cachea y cómo medirlo |
| 100 | [RAG: la ayuda de la app](07-agentes/100-rag-la-ayuda-de-la-app.md) | La ayuda en Markdown versionado, troceada por secciones e indexada en PostgreSQL (pgvector HNSW y búsqueda de texto), búsqueda híbrida con RRF, reescritura y reordenación con el modelo pequeño, fallback por texto y una evaluación con preguntas fijas |
| 100b | [RAG sobre los documentos del hogar](07-agentes/100b-rag-documentos-del-hogar.md) | Contratos, facturas y garantías de cada hogar: PDF (también escaneados, con OCR), Word y HTML con sus tablas; el permiso de su documento en cada trozo y el filtro en la misma consulta (tests de ataque), citas `[D12·p3]` con su fragmento y las inventadas marcadas, e indexado incremental en Celery |
| 101 | [*Tools* o *text-to-SQL*](07-agentes/101-tools-o-text-to-sql.md) | El modelo escribe la consulta: un rol de solo lectura con permisos por columna, vistas con Row Level Security por hogar, READ ONLY, statement_timeout y tope de filas; «Ver los datos» en el chat; las mismas preguntas por los dos caminos, comparadas |
| 102 | [Seguridad del asistente](07-agentes/102-seguridad-del-asistente.md) | El OWASP Top 10 for LLM 2026 aplicado al chat: lo que viene de terceros pasa por Llama Prompt Guard 2 (medido), la procedencia impide guardar tras leerlo, la respuesta sale sin enlaces ni imágenes, y un red team con un modelo que obedece todo |
| 103 | [Evals](07-agentes/103-evals.md) | Golden set, graders deterministas y de trayectoria, un juez LLM de otra familia calibrado con juicios humanos (kappa), la puerta del CI con cassettes y línea base, las evals semanales en vivo y la comparación de modelos con datos reales; los fallos de un agente con nombre; 👍/👎 en el chat con la versión del prompt, su panel y la cola de 👎 que acaba en el golden set |
| 104 | [MCP](07-agentes/104-mcp.md) | Model Context Protocol (2026-07-28) por los dos lados: servidor en /api/mcp como resource server del OAuth 2.1 (PRM, RFC 8707 exacto, rol ∩ scope ∩ LECTOR, DNS rebinding) y el agente como cliente con pool, tools aprobadas por huella y resultados como terceros; el contrato público versionado (contrato_mcp.json), un presupuesto de tokens para las tools remotas y MCP frente a A2A |
| 105 | [Subagentes, Celery y memoria a largo plazo](07-agentes/105-subagentes-celery-y-memoria.md) | El análisis del mes con un orquestador y especialistas (agents as tools), en Celery, con el progreso por WebSocket y cancelación; la memoria de las conversaciones como tool |
| 106 | [(Opcional) Claude](07-agentes/106-claude.md) | Otro proveedor detrás del mismo port: la Messages API con el SDK oficial, tool use nativo, razonamiento firmado, prompt caching con su uso y precio, la reserva mezclando proveedores y las evals preparadas |
| 107 | [Producción y cierre](07-agentes/107-produccion-y-cierre.md) | Interruptor y degradación (503), retención RGPD con archivos, cola propia, despliegue en la VM, costes reales, observabilidad, privacidad, lista de comprobación y la batería final de entrevista |

## Parte 8: Diseño

Gastos con un sistema de diseño propio, oscuro y claro, sobre el *frontend* del proyecto ampliado (`code_base/4.proyecto-final-ampliado/`). Los módulos anteriores siguen con la interfaz de Material por defecto; aquí se cambia de una vez. El *backend* no cambia.

| # | Módulo | Qué se construye |
|---|---|---|
| 108 | [Diseño, *responsive* y gráficos](08-diseno/108-diseno-responsive-y-graficos.md) | Tokens con `light-dark()` que leen Material (`theme-overrides`), Tailwind (`@theme`) y los gráficos; tema oscuro, claro o del sistema; navegación lateral en escritorio y barra inferior en el móvil; el resumen "te quedan X € para acabar el mes" con una función pura en céntimos; TradingView Lightweight Charts para series en el tiempo y Chart.js para categorías; estado siempre con texto, contraste AA comprobado en los dos temas, `meter`, foco visible y saltar al contenido; el *bundle* inicial dentro de su presupuesto |

## Parte 9: Microservicios

Cómo se comunican los servicios de Gastos y cómo se identifican entre sí, sobre el proyecto ampliado (`code_base/4.proyecto-final-ampliado/`: un commit por módulo y otro con sus ejercicios). Se lee después del 108, porque se apoya en el código de las Partes 7 y 8 (por ejemplo, el `token_view.py` del 104, que amplían el 119 y el 123). El §0 del 118 es el mapa de toda la Parte.

| # | Módulo | Qué se construye |
|---|---|---|
| 118 | [Extraer un servicio: el maquetador, por gRPC](09-microservicios/118-extraer-un-servicio-maquetador-grpc.md) | El mapa de la Parte: comunicación síncrona y asíncrona, colas y *pub/sub*, los patrones con nombre, cómo se autentican los servicios entre sí, *brokers* con identidad, por qué no Celery entre servicios y cuándo separar un servicio. El PDF del informe en un servicio propio con el *strangler fig*: contrato Protobuf con datos tipados y `buf lint`/`buf breaking` en el CI, servidor `grpc.aio` hexagonal con *streaming*, *health checking* y *reflection* solo en desarrollo; en Django, otro *adapter* del mismo *port* con *deadline*, *retry policy* solo para `UNAVAILABLE`, *circuit breaker* por destino y canales creados después del *fork*; la vista previa síncrona con 503 y `Retry-After`; *load shedding* medido; un secreto compartido en la *metadata* y una red de Docker interna |
| 119 | [Identidad de servicio con OAuth 2.0: *client credentials*, JWT y `private_key_jwt`](09-microservicios/119-identidad-de-servicio-oauth-client-credentials.md) | Cómo se autentican los servicios entre sí: *client credentials* con `private_key_jwt` (RFC 7523 y 7523bis: aserción de un solo uso con el *issuer* como `aud`; el *authorization server* solo guarda la clave pública), JWT de *access token* (RFC 9068: `typ: at+jwt`, un `aud` por servicio con `resource`, `scope`, 5 minutos) validado en local con el JWKS frente a la introspección, y por qué un ID token no vale como *access token*; el cliente en Django con caché, renovación al 80 % con *jitter* y *single flight*; el JWT sustituye al secreto del maquetador; REST síncrono Django → estadísticas como *trusted subsystem* auditado, con *timeout*, reintentos solo de lo transitorio, *circuit breaker* y degradación del PDF; campos nuevos del contrato con `buf breaking` en verde, *consumer-driven contract testing* con Pact, Caddy sin los *endpoints* internos y los tests de ataque |
| 120 | [mTLS con una CA interna, y un secreto por servicio](09-microservicios/120-mtls-ca-interna-y-secretos-por-servicio.md) | TLS frente a mTLS y qué autentica cada uno; una CA interna con `cryptography` (EC P-256, `path_length=0`, certificados de 90 días con SAN y EKU `clientAuth`/`serverAuth`, `keyUsage` y AKI para el modo estricto de Python 3.13) cuya clave vive cifrada con SOPS y solo se descifra en el Mac; mTLS en gRPC con un *interceptor* que comprueba el SAN del cliente y la salud en un puerto de *loopback*; el JWT como *call credentials*; los *endpoints* internos de estadísticas en su propio *listener* con uvicorn y la extensión TLS de ASGI; defensa en profundidad (red, mTLS, JWT, *scope*) con su límite honesto en una sola EC2; secretos por servicio (SOPS → SSM por servicio → un `.env` por servicio) y el límite del rol compartido (*hop limit* 2); rotación con la huella del certificado, métrica de caducidad y alerta a 14 días; AWS Private CA, SPIFFE/SPIRE y *service mesh* como lo que haría una empresa; tests de ataque desde los dos lados |
| 121 | [Kafka con identidad: SASL/SCRAM, TLS y ACLs](09-microservicios/121-kafka-con-sasl-scram-tls-y-acls.md) | Por qué un *broker* protegido solo por la red no basta (defensa en profundidad); *authentication* frente a *authorization* en Kafka; SASL_SSL con SCRAM-SHA-512 (*challenge-response*: el *broker* solo guarda un *salted hash*, y siempre sobre TLS) con el certificado `kafka` de la CA interna; *listeners* y `security.protocol`, y en KRaft los *listeners* internos con mTLS solo en *loopback*; `StandardAuthorizer` con `allow.everyone.if.no.acl.found=false`, `super.users` (también el propio *broker*) y ACLs de mínimo privilegio por *topic* y *consumer group*, sin `IdempotentWrite` (KIP-679); un usuario por servicio y solo el *relay* con credenciales en Django; usuarios y ACLs como código, declarativos e idempotentes; `kafka-admin` y un `.env` por servicio; la caducidad del certificado del *broker*; el mismo *broker* en desarrollo y en el CI (`KAFKA_EXIGIR=1`) con tests de ataque; SCRAM, mTLS, OAUTHBEARER e IAM de MSK comparados; OAUTHBEARER con el AS del 119, rotación sin cortes y cuotas en los ejercicios |
| 122 | [Comandos por RabbitMQ entre servicios](09-microservicios/122-comandos-por-rabbitmq-entre-servicios.md) | *Command* frente a *event*; por qué una cola punto a punto (y no gRPC ni un *topic* de Kafka) para encargar trabajo; el *asynchronous request-reply* por HTTP (202 + `Location`, el del 78) comparado con un comando por cola; por qué no Celery entre servicios; RabbitMQ con identidad: solo TLS 1.3 con la CA del 120, SASL PLAIN con un usuario por proceso, permisos `configure`/`write`/`read` mínimos, Celery en su propio *vhost*, `user_id` validado y la topología como código (*definitions*), sin `guest` ni el *plugin* de Prometheus abierto; comando y respuesta con `correlation_id` y un `reply_to` duradero; el *outbox* con dos destinos (Kafka y RabbitMQ) en el mismo *relay*, con *publisher confirms* y `mandatory`, y por qué el maquetador no necesita *outbox*; *at-least-once* con *inbox* (el estado del informe); el informe como *process manager* con *saga timeout* y compensación; *claim check* con URL prefirmada (*valet key*) y la lista contra SSRF; *quorum queues*, *prefetch*, *retries* con TTL + DLX, `delivery-limit`, DLQ con alerta; AsyncAPI 3.0 y Pact de mensajes; tests de ataque contra el *broker* (`RABBITMQ_EXIGIR=1`); encargos firmados con JWS, la saga completa con esperas crecientes y plazo, y un consumidor de las versiones N y N-1 en los ejercicios |
| 123 | [En nombre de una persona: *token exchange* (RFC 8693)](09-microservicios/123-token-exchange-en-nombre-de-una-persona.md) | El servicio en su nombre frente a en nombre de alguien; las tres opciones (reenviar el JWT de la persona, *trusted subsystem* y *token exchange*, el *on-behalf-of* u OBO de las entrevistas) con sus riesgos y su cuándo; el *confused deputy* con un ejemplo de Gastos; RFC 8693 (`subject_token` y sus tipos, `resource`/`audience`, `scope` igual o menor, `requested_token_type`, `issued_token_type`, por qué sin `actor_token`); `act` y `may_act`, delegación frente a suplantación y el `act` anidado (solo cuenta el actor de fuera); el *grant* propio sobre oauthlib en el *authorization server* del 90, con sus reglas en orden y un error de RFC por regla; el `subject_token` validado con la misma `JWTConSesion` de la API (o el `gst_at_` por su *hash*); el JWT emitido (RFC 9068, `sub`, `act`, `sid`, 5 minutos como mucho y nunca más que el de partida); la política en el dominio de `oauth`, denegada por defecto y auditada sin *tokens*; la sesión cerrada (92b) que corta lo intercambiado y el límite honesto de un JWT ya entregado; por qué el *token* delegado no se cachea; estadísticas con dos identidades en el mismo *endpoint* (pertenencia al hogar con 404, `delegacion_actores`); el *composition root* de Django eligiendo la identidad; nunca un *token* de persona en una cola; dónde viven los *tokens* en el navegador (y el BFF, en el 124); un ataque por regla; suplantación, *down-scoping* y `gastos-cli vista-previa` en los ejercicios |
| 124 | [Observabilidad, E2E y producción entre servicios](09-microservicios/124-observabilidad-e2e-y-produccion-entre-servicios.md) | Por qué con varios servicios la observabilidad es obligatoria; trazas distribuidas (*trace*, *span*, contexto, `traceparent` de W3C) y cómo viaja el contexto por gRPC, HTTP, Celery, AMQP y Kafka (guardado con el mensaje en el *outbox*), con un *span* PRODUCER por publicación y las respuestas del maquetador en la misma traza; la identidad en el *span*, nunca el *token*; *logs* JSON correlacionados con los mismos campos en los tres servicios y `trace_id` frente a *correlation id* (`trabajo_id`); métricas RED frente a USE, con histogramas propios por camino desde los dos lados y el estado de los *circuit breakers*; alertas de síntomas y no de causas (el grupo `gastos-caminos`, comprobado en Grafana) y el panel «Gastos · servicios»; *head* frente a *tail sampling* y su coste; la pirámide de tests entre servicios (*contract tests* frente a E2E) y qué es un *service graph*; un E2E de los caminos con la seguridad de producción que comprueba también la traza entera, y en qué se diferencia de uno con contenedores; el *runbook* del primer despliegue de la Parte 9, las rotaciones y qué hacer con cada alerta; la memoria medida y el coste; el mapa final de comunicación e identidad de Gastos para estudiar; el BFF (RFC 10017): qué es, qué ataques para y cuáles no, su coste y cuándo lo elige una empresa, con un ejemplo ejecutable que demuestra con `curl` que el navegador no tiene ningún *token*; el BFF delante de la vista previa, Pact de mensajes para los eventos de Kafka y el *service graph* en los ejercicios; y la batería final de entrevista de la Parte 9 |

## Glosario de siglas

Las siglas del curso, en orden alfabético, con su forma larga (en inglés, como se dicen en una entrevista, salvo las españolas) y qué son. Cada módulo despliega la sigla en su título u objetivo cuando trata de ella; las demás, búscalas aquí.

| Sigla | Forma larga | Qué es |
|---|---|---|
| A2A | *Agent2Agent* | Protocolo abierto para que agentes de IA de distintos proveedores se hablen entre sí. |
| AAL | *Authenticator Assurance Level* | Nivel de garantía de una autenticación según NIST (AAL1, AAL2, AAL3). |
| ABAC | *Attribute-Based Access Control* | Autorización por atributos del usuario, del recurso y del contexto. |
| ABC | *Abstract Base Class* | Clase abstracta de Python (`abc.ABC`): define una interfaz que otras implementan. |
| ACL | *Access Control List* | Lista de quién puede hacer qué sobre un recurso (en Kafka, por *topic* y grupo); en la arquitectura hexagonal, ACL también es *anti-corruption layer*, la capa que traduce el modelo de otra app al propio. |
| ACU | *Aurora Capacity Unit* | Unidad de capacidad de Aurora Serverless: memoria y CPU que se pagan por segundo. |
| ADR | *Architecture Decision Record* | Documento corto que deja escrita una decisión de arquitectura y su porqué. |
| AKI | *Authority Key Identifier* | Extensión de un certificado X.509 que identifica la clave de la CA que lo firmó. |
| ALB | *Application Load Balancer* | Balanceador de carga HTTP de AWS. |
| AMI | *Amazon Machine Image* | Imagen de disco con la que arranca una EC2. |
| AMQP | *Advanced Message Queuing Protocol* | El protocolo de mensajería de RabbitMQ. |
| API | *Application Programming Interface* | La interfaz con la que un programa usa otro; en el curso, casi siempre la API HTTP de Django. |
| ARIA | *Accessible Rich Internet Applications* | Atributos `aria-*` que describen la interfaz a los lectores de pantalla. |
| ARM | *Advanced RISC Machines* | Arquitectura de procesador (la de los Mac con Apple Silicon y las EC2 Graviton). |
| ARN | *Amazon Resource Name* | El identificador único de un recurso de AWS. |
| AS | *Authorization Server* | El servidor de OAuth que autentica y emite los *tokens*. |
| ASGI | *Asynchronous Server Gateway Interface* | La interfaz entre servidores y aplicaciones Python asíncronas (WebSocket incluido). |
| AST | *Abstract Syntax Tree* | El árbol que representa el código (o una consulta SQL) ya analizado. |
| BCE | Banco Central Europeo | Publica los tipos de cambio de referencia del euro (los que sirve Frankfurter). |
| BCP | *Best Current Practice* | Documento del IETF con la práctica recomendada (por ejemplo, la seguridad de OAuth). |
| BD | base de datos | Abreviatura española de *database*. |
| BFF | *Backend for Frontend* | Un servidor propio delante de la SPA que guarda los *tokens* y le da una *cookie* de sesión. |
| BM25 | *Best Matching 25* | La fórmula clásica para ordenar resultados de búsqueda de texto. |
| BO | *Business Object* | Objeto de dominio con identidad y reglas (en la arquitectura hexagonal del curso, `domain/bo/`). |
| BOM | *Byte Order Mark* | Bytes invisibles al principio de un archivo de texto que indican su codificación. |
| CA | *Certificate Authority* | La autoridad que firma certificados; en la Parte 9, la CA interna de Gastos. |
| CAEP | *Continuous Access Evaluation Profile* | Estándar para avisar en el momento de que una sesión se ha revocado. |
| CBOR | *Concise Binary Object Representation* | Formato binario parecido a JSON; lo usa WebAuthn. |
| CBV | *Class-Based View* | *view* de Django escrita como clase. |
| CD | *Continuous Delivery / Continuous Deployment* | Entregar (o desplegar) cada cambio que pasa el CI. |
| CDC | *Change Data Capture* | Leer los cambios de una base de datos de su registro para publicarlos. |
| CDK | *Component Dev Kit* | Las piezas de comportamiento de Angular Material sin estilos (`@angular/cdk`). |
| CDN | *Content Delivery Network* | Red de servidores que sirve los archivos estáticos cerca del usuario. |
| CI | *Continuous Integration* | Cada cambio se construye y se prueba automáticamente (GitHub Actions). |
| CLI | *Command-Line Interface* | Programa que se usa desde la terminal. |
| CLS | *Cumulative Layout Shift* | Core Web Vital: cuánto se mueve el contenido mientras carga. |
| CN | *Common Name* | El nombre del sujeto de un certificado X.509. |
| CORS | *Cross-Origin Resource Sharing* | Las cabeceras con las que un servidor permite peticiones desde otro origen. |
| COSE | *CBOR Object Signing and Encryption* | El formato de las claves y firmas de WebAuthn. |
| CPU | *Central Processing Unit* | El procesador. |
| CQRS | *Command Query Responsibility Segregation* | Separar las operaciones que cambian datos de las que los leen. |
| CRUD | *Create, Read, Update, Delete* | Las cuatro operaciones básicas sobre un recurso. |
| CSP | *Content Security Policy* | Cabecera que dice al navegador qué *scripts* y recursos puede cargar. |
| CSR | *Client-Side Rendering* | La página se pinta en el navegador con JavaScript (lo contrario de SSR). |
| CSRF | *Cross-Site Request Forgery* | Ataque en el que otra web hace que tu navegador envíe una petición con tus *cookies*. |
| CSS | *Cascading Style Sheets* | El lenguaje de los estilos de una página. |
| CSV | *Comma-Separated Values* | Texto con una fila por línea y los campos separados por comas. |
| CTE | *Common Table Expression* | Una consulta con nombre dentro de otra (`WITH … AS`). |
| CVE | *Common Vulnerabilities and Exposures* | El identificador público de una vulnerabilidad conocida. |
| DCR | *Dynamic Client Registration* | Registro automático de clientes OAuth (RFC 7591). |
| DER | *Distinguished Encoding Rules* | Codificación binaria de certificados y claves. |
| DI | *Dependency Injection* | Quien usa una pieza no la crea: se la dan. |
| DKIM | *DomainKeys Identified Mail* | Firma del dominio en cada correo enviado. |
| DLQ | *Dead-Letter Queue* | Cola a la que van los mensajes que no se han podido procesar. |
| DLX | *Dead-Letter Exchange* | En RabbitMQ, el *exchange* que lleva los mensajes rechazados a su DLQ. |
| DMARC | *Domain-based Message Authentication, Reporting and Conformance* | Política del dominio sobre los correos que no pasan SPF ni DKIM. |
| DN | *Distinguished Name* | El nombre completo del sujeto o del emisor de un certificado. |
| DNS | *Domain Name System* | El sistema que traduce nombres de dominio a direcciones IP. |
| DOM | *Document Object Model* | El árbol de nodos de la página que manipula el navegador. |
| DOT | *django-oauth-toolkit* | La librería con la que Gastos es *authorization server*. |
| DPoP | *Demonstrating Proof of Possession* | *token* ligado a una clave del cliente: robado, no sirve (RFC 9449). |
| DRF | *Django REST Framework* | La librería de APIs REST sobre Django. |
| DSN | *Data Source Name* | La URL de conexión a un servicio (por ejemplo, la de Sentry). |
| DTO | *Data Transfer Object* | Objeto sin lógica que lleva datos entre capas (`*InputDTO`, `*OutputDTO`). |
| E2E | *End-to-End* | Prueba de punta a punta: el navegador contra la aplicación entera. |
| EBS | *Elastic Block Store* | El disco de una EC2. |
| EC2 | *Elastic Compute Cloud* | Las máquinas virtuales de AWS. |
| ECDSA | *Elliptic Curve Digital Signature Algorithm* | Firma con curva elíptica (ES256, P-256). |
| ECR | *Elastic Container Registry* | El registro de *images* de Docker de AWS. |
| ECS | *Elastic Container Service* | El servicio de contenedores gestionados de AWS. |
| EKS | *Elastic Kubernetes Service* | Kubernetes gestionado por AWS. |
| EKU | *Extended Key Usage* | Extensión de un certificado que dice para qué vale (`serverAuth`, `clientAuth`). |
| FBV | *Function-Based View* | *view* de Django escrita como función. |
| FCP | *First Contentful Paint* | Cuándo pinta el navegador el primer contenido. |
| FIDO | *Fast IDentity Online* | La alianza y los estándares de autenticación sin contraseña (FIDO2: WebAuthn y CTAP). |
| FK | *Foreign Key* | Clave foránea: una columna que apunta a la clave primaria de otra tabla. |
| FTS | *Full-Text Search* | Búsqueda de texto con índice (en PostgreSQL, `tsvector`). |
| GHCR | *GitHub Container Registry* | El registro de *images* de GitHub (`ghcr.io`). |
| GIL | *Global Interpreter Lock* | El cerrojo de CPython que deja ejecutar Python a un solo hilo a la vez. |
| GIN | *Generalized Inverted Index* | Índice de PostgreSQL para JSON, *arrays* y búsqueda de texto. |
| gRPC | *gRPC Remote Procedure Calls* | RPC sobre HTTP/2 con contratos Protobuf. |
| HICP | *Harmonised Index of Consumer Prices* | El IPC armonizado de Eurostat (IPCA en español). |
| HMAC | *Hash-based Message Authentication Code* | Firma con una clave compartida (HS256 es HMAC con SHA-256). |
| HNSW | *Hierarchical Navigable Small World* | Índice de vecinos aproximados para búsqueda por *embeddings* (pgvector). |
| HOTP | *HMAC-based One-Time Password* | Código de un solo uso por contador (el antecesor de TOTP). |
| HSM | *Hardware Security Module* | Hardware que guarda claves y firma sin dejarlas salir. |
| HSTS | *HTTP Strict Transport Security* | Cabecera que obliga al navegador a usar siempre HTTPS con ese dominio. |
| HTML | *HyperText Markup Language* | El lenguaje de las páginas web. |
| HTTP | *HyperText Transfer Protocol* | El protocolo de la web; HTTPS es HTTP sobre TLS. |
| IA | inteligencia artificial | *artificial intelligence* (AI). |
| IAM | *Identity and Access Management* | Usuarios, roles y permisos de AWS. |
| IANA | *Internet Assigned Numbers Authority* | El organismo que mantiene los registros de parámetros de los protocolos. |
| ICU | *International Components for Unicode* | La sintaxis de mensajes con plurales y selecciones (`{n, plural, …}`). |
| ID | *identifier* | Identificador; el *ID token* de OIDC dice quién se ha autenticado. |
| IDE | *Integrated Development Environment* | Entorno de desarrollo (VS Code). |
| IDOR | *Insecure Direct Object Reference* | Acceder a un recurso ajeno cambiando su identificador en la URL. |
| IdP | *Identity Provider* | Quien autentica a la persona y da fe de su identidad (Google, Entra ID…). |
| IETF | *Internet Engineering Task Force* | El organismo que publica los RFC. |
| IMDS | *Instance Metadata Service* | El servicio de metadatos de una EC2, que da las credenciales de su rol. |
| INE | Instituto Nacional de Estadística | El organismo estadístico de España. |
| INP | *Interaction to Next Paint* | Core Web Vital: lo que tarda la página en responder a una interacción. |
| IP | *Internet Protocol* | El protocolo de red; una dirección IP identifica una máquina. |
| IPC | Índice de Precios de Consumo | La inflación que publica cada país (en Eurostat, el HICP). |
| JSON | *JavaScript Object Notation* | El formato de texto de datos de las APIs. |
| JVM | *Java Virtual Machine* | La máquina virtual de Java (la de Kafka). |
| JWK | *JSON Web Key* | Una clave pública en JSON. |
| JWKS | *JSON Web Key Set* | El conjunto de claves públicas con las que se comprueban los JWT. |
| JWS | *JSON Web Signature* | JSON firmado (RFC 7515); un JWT es un JWS. |
| JWT | *JSON Web Token* | *token* firmado con *claims* que se comprueba sin preguntar a nadie. |
| KMS | *Key Management Service* | El servicio de claves de cifrado de AWS. |
| KRaft | *Kafka Raft* | El modo de Kafka sin ZooKeeper: el propio *broker* lleva el consenso. |
| LCP | *Largest Contentful Paint* | Core Web Vital: cuándo se pinta el elemento más grande. |
| LLM | *Large Language Model* | Modelo de lenguaje grande (gpt-oss, Claude…). |
| LRU | *Least Recently Used* | Política de *cache* que expulsa lo que hace más tiempo que no se usa. |
| LTS | *Long-Term Support* | Versión con soporte largo. |
| M2M | *Machine-to-Machine / many-to-many* | En la Parte 9, comunicación entre servicios sin una persona delante; en el ORM de Django, una relación muchos a muchos (`ManyToManyField`). |
| MCP | *Model Context Protocol* | Protocolo abierto para dar *tools* y datos a un agente de IA. |
| MFA | *Multi-Factor Authentication* | Autenticación con más de un factor (contraseña y TOTP, *passkey*…). |
| MIME | *Multipurpose Internet Mail Extensions* | El tipo de un contenido (`application/pdf`). |
| MRO | *Method Resolution Order* | El orden en que Python busca un método en la herencia. |
| MRR | *Mean Reciprocal Rank* | Métrica de búsqueda: la media de 1/posición del primer resultado bueno. |
| MSK | *Amazon Managed Streaming for Apache Kafka* | Kafka gestionado por AWS. |
| mTLS | *mutual TLS* | TLS en el que también el cliente presenta un certificado. |
| NAT | *Network Address Translation* | Traducción de direcciones: muchas máquinas privadas salen con una IP pública. |
| NIST | *National Institute of Standards and Technology* | El instituto de estándares de EE. UU. (guía de identidad digital SP 800-63). |
| OBO | *On-Behalf-Of* | Un servicio actúa en nombre de una persona (el *token exchange* del 123). |
| OCR | *Optical Character Recognition* | Reconocimiento de texto en una imagen (Tesseract). |
| OCSP | *Online Certificate Status Protocol* | Consulta en línea de si un certificado está revocado. |
| OIDC | *OpenID Connect* | La capa de identidad sobre OAuth 2.0: el ID token dice quién es la persona. |
| ONNX | *Open Neural Network Exchange* | Formato de modelos de aprendizaje automático que se ejecutan sin el *framework* original. |
| OOM | *Out Of Memory* | Un proceso se queda sin memoria (y el sistema lo mata). |
| OP | *OpenID Provider* | El *authorization server* de OIDC. |
| ORM | *Object-Relational Mapping* | Las tablas como clases de Python (el ORM de Django, SQLAlchemy). |
| OTLP | *OpenTelemetry Protocol* | El protocolo con el que se envían trazas, métricas y *logs*. |
| OTP | *One-Time Password* | Código de un solo uso. |
| OWASP | *Open Worldwide Application Security Project* | Fundación de seguridad web (sus *Top 10*). |
| PAR | *Pushed Authorization Requests* | El cliente envía antes la petición de autorización al servidor (RFC 9126). |
| PBKDF2 | *Password-Based Key Derivation Function 2* | Derivación de claves lenta para guardar contraseñas. |
| PDF | *Portable Document Format* | El formato de documento del informe mensual. |
| PEM | *Privacy-Enhanced Mail* | El formato de texto (`-----BEGIN …-----`) de claves y certificados. |
| PEP | *Python Enhancement Proposal* | Propuesta de mejora de Python (PEP 8, PEP 723…). |
| PITR | *Point-In-Time Recovery* | Restaurar una base de datos tal como estaba en un instante. |
| PKCE | *Proof Key for Code Exchange* | El cliente demuestra que el *code* de OAuth es suyo (RFC 7636). |
| PKI | *Public Key Infrastructure* | Las CA, los certificados y las reglas para emitirlos y revocarlos. |
| PR | *Pull Request* | Petición para fusionar una rama en GitHub. |
| PWA | *Progressive Web App* | Web instalable que funciona sin conexión gracias a un *service worker*. |
| QR | *Quick Response* | Código de barras bidimensional. |
| RAG | *Retrieval-Augmented Generation* | El modelo responde con lo que se ha buscado antes en tus documentos. |
| RBAC | *Role-Based Access Control* | Autorización por roles. |
| RDS | *Relational Database Service* | Las bases de datos gestionadas de AWS (Aurora incluida). |
| ReBAC | *Relationship-Based Access Control* | Autorización por relaciones (*Google Zanzibar*). |
| RED | *Rate, Errors, Duration* | Las tres métricas de un servicio que atiende peticiones. |
| REST | *Representational State Transfer* | Estilo de API sobre recursos y verbos HTTP. |
| RFC | *Request for Comments* | Los documentos que definen los estándares de Internet. |
| RGPD | Reglamento General de Protección de Datos | El reglamento europeo de datos personales (en inglés, GDPR). |
| RLS | *Row-Level Security* | PostgreSQL filtra las filas que puede ver cada consulta. |
| RP | *Relying Party* | La aplicación que confía en la identidad que le da un OpenID Provider. |
| RPC | *Remote Procedure Call* | Llamar a una función de otro proceso como si fuera local. |
| RRF | *Reciprocal Rank Fusion* | Combinar varias listas de resultados por su posición. |
| RSA | *Rivest–Shamir–Adleman* | Algoritmo de clave pública (RS256 es RSA con SHA-256). |
| RSS | *Resident Set Size* | La memoria que ocupa un proceso en la RAM. |
| SAML | *Security Assertion Markup Language* | Estándar XML de SSO empresarial, anterior a OIDC. |
| SAN | *Subject Alternative Name* | Extensión de un certificado con los nombres DNS para los que vale. |
| SASL | *Simple Authentication and Security Layer* | El marco de autenticación de Kafka y RabbitMQ (SCRAM, PLAIN, OAUTHBEARER). |
| SCIM | *System for Cross-domain Identity Management* | Estándar para dar de alta y de baja usuarios entre sistemas. |
| SCRAM | *Salted Challenge Response Authentication Mechanism* | Autenticación por reto en la que el servidor solo guarda un *hash* con sal. |
| SDK | *Software Development Kit* | La librería oficial para usar un servicio. |
| SEO | *Search Engine Optimization* | Que los buscadores encuentren y entiendan las páginas. |
| SES | *Simple Email Service* | El servicio de correo de AWS. |
| SHA | *Secure Hash Algorithm* | Familia de funciones *hash* (SHA-256). |
| SKI | *Subject Key Identifier* | Extensión de un certificado que identifica su clave pública. |
| SLO | *Service Level Objective* | El objetivo de fiabilidad de un servicio (por ejemplo, 99,5 % de peticiones bien). |
| SMS | *Short Message Service* | Mensaje de texto al móvil. |
| SMTP | *Simple Mail Transfer Protocol* | El protocolo de envío de correo. |
| SNS | *Simple Notification Service* | El servicio de avisos de AWS (email, colas, Lambda). |
| SOPS | *Secrets OPerationS* | Herramienta que cifra los valores de un archivo de secretos (con age). |
| SPA | *Single-Page Application* | Aplicación web que se carga una vez y cambia de pantalla sin recargar (el *frontend* de Angular). |
| SPF | *Sender Policy Framework* | Registro DNS con los servidores que pueden enviar correo de un dominio. |
| SPIFFE | *Secure Production Identity Framework For Everyone* | Estándar de identidad de servicios con certificados de vida corta (SPIRE lo implementa). |
| SQL | *Structured Query Language* | El lenguaje de consultas de las bases de datos relacionales. |
| SQS | *Simple Queue Service* | El servicio de colas de AWS. |
| SRE | *Site Reliability Engineering* | La disciplina de operar servicios fiables con ingeniería. |
| SRI | *Subresource Integrity* | El navegador comprueba el *hash* de un *script* externo antes de ejecutarlo. |
| SSE | *Server-Sent Events* | El servidor envía eventos al navegador por una respuesta HTTP que no se cierra. |
| SSG | *Static Site Generation* | Las páginas se generan como HTML estático al construir. |
| SSH | *Secure Shell* | Acceso remoto cifrado a una máquina. |
| SSL | *Secure Sockets Layer* | El antecesor de TLS (el nombre sigue en muchas opciones). |
| SSM | *AWS Systems Manager* | Servicio de AWS para gestionar máquinas: Parameter Store y Run Command. |
| SSO | *Single Sign-On* | Una sola autenticación para varias aplicaciones. |
| SSR | *Server-Side Rendering* | La página se genera en el servidor y llega ya pintada. |
| SSRF | *Server-Side Request Forgery* | Ataque que hace que el servidor pida una URL interna o ajena. |
| STS | *Security Token Service* | El servicio de AWS que da credenciales temporales. |
| SVG | *Scalable Vector Graphics* | Formato de imagen vectorial. |
| SVID | *SPIFFE Verifiable Identity Document* | El certificado (o JWT) con la identidad SPIFFE de un servicio. |
| TBT | *Total Blocking Time* | Cuánto tiempo bloquea el hilo principal la carga de la página. |
| TCP | *Transmission Control Protocol* | El protocolo de transporte fiable de Internet. |
| TLS | *Transport Layer Security* | El cifrado de las conexiones (HTTPS, mTLS). |
| TOTP | *Time-based One-Time Password* | Código de seis cifras que cambia cada 30 segundos (las apps de autenticación). |
| TTL | *Time To Live* | Cuánto vive un dato antes de caducar. |
| UI | *User Interface* | La interfaz de usuario. |
| URI | *Uniform Resource Identifier* | Identificador de un recurso; una URL es un URI con dirección. |
| URL | *Uniform Resource Locator* | La dirección de un recurso en la web. |
| USE | *Utilization, Saturation, Errors* | Las tres métricas de un recurso (CPU, memoria, disco). |
| UTC | *Coordinated Universal Time* | La hora de referencia, sin zona horaria. |
| UUID | *Universally Unique Identifier* | Identificador de 128 bits que no se repite. |
| UX | *User Experience* | La experiencia de uso. |
| VM | *Virtual Machine* | Máquina virtual. |
| VO | *Value Object* | Objeto de dominio inmutable definido por su valor (`domain/vo/`). |
| VPC | *Virtual Private Cloud* | La red privada de tus recursos en AWS. |
| VPS | *Virtual Private Server* | Servidor virtual alquilado. |
| W3C | *World Wide Web Consortium* | El organismo de los estándares web (WebAuthn, *Trace Context*). |
| WAF | *Web Application Firewall* | Cortafuegos que filtra peticiones HTTP maliciosas. |
| WAL | *Write-Ahead Log* | Registro donde se escribe cada cambio antes de aplicarlo. |
| WCAG | *Web Content Accessibility Guidelines* | Las pautas de accesibilidad web (niveles A, AA, AAA). |
| WSGI | *Web Server Gateway Interface* | La interfaz síncrona entre servidores y aplicaciones Python. |
| XML | *Extensible Markup Language* | Lenguaje de marcas (SAML, SVG). |
| XSS | *Cross-Site Scripting* | Ataque que mete un *script* ajeno en tu página. |
| YAML | *YAML Ain't Markup Language* | Formato de configuración legible (Compose, GitHub Actions). |
