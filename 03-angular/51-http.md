# 51 · HTTP: `HttpClient`, *interceptors* y `httpResource`

> **Objetivo:** conectar Angular con la API de DRF como en un proyecto profesional: configuración de `HttpClient` en Angular 22, *proxy* de desarrollo, *services* de API tipados con el esquema OpenAPI, `httpResource` para leer, ***functional interceptors*** (token, *refresh* automático con una sola *request* aunque fallen varias, errores con el formato de la API, *retries*, *headers* comunes), subida de archivos con progreso (*upload progress*), descargas, y la conexión WebSocket para las notificaciones.
>
> **Documentación oficial:** [HTTP client](https://angular.dev/guide/http) · [Setup](https://angular.dev/guide/http/setup) · [Making requests](https://angular.dev/guide/http/making-requests) · [httpResource](https://angular.dev/guide/http/http-resource) · [Interceptors](https://angular.dev/guide/http/interceptors) · [Testing](https://angular.dev/guide/http/testing) · [Proxy de desarrollo](https://angular.dev/tools/cli/serve#proxying-to-a-backend-server)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de `HttpClient`: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La biblioteca ya tiene pantallas; ahora tienen que hablar con la API de Django. Con `fetch` en cada *component* parece fácil, pero cada *request* necesita lo mismo:

1. **El token.** Cada *request* lleva `Authorization: Bearer …`. Si un *component* se olvida, 401.
2. **El token caduca a los 10 minutos.** Vuelves del café, la pantalla lanza **cinco *requests* a la vez** y las cinco reciben 401. Hay que pedir un *access token* nuevo con el *refresh token* y repetirlas. Y si lo pide cada una por su cuenta, son cinco *refresh*: con la rotación del módulo 35, el primero invalida a los otros cuatro y te echa de la sesión. Lo mismo pasa con **dos pestañas**: la *cookie* del *refresh* es una para todo el navegador.
3. **Los errores.** Un 400 trae errores por campo; un 403 o un 503 deberían avisar al usuario; un error de red no trae ni *status*. Cada pantalla lo interpreta a su manera.
4. **El *state* de cada lectura.** "Cargando", "error", "datos"… y cancelar la *request* anterior si el usuario cambia de página antes de que llegue.

Copiar todo eso en cada *component* es inviable. Las piezas de este módulo lo resuelven así: `HttpClient` hace las *requests* (tipadas, como Observables); los ***interceptors*** añaden el token, el *refresh* y la traducción de errores **en un único sitio para todas**; y `httpResource` convierte una lectura en un *signal* con su `status`, que se repite sola cuando cambian sus parámetros.

### La idea en una imagen: una cadena de *interceptors*

![La request atraviesa los interceptors en orden y la response vuelve en orden inverso](img/51-interceptors.svg)

- Un ***interceptor*** es una función que recibe la *request* y `next` (el siguiente paso). Puede modificar la *request* antes de pasarla, y la *response* (o el error) cuando vuelve.
- La *request* recorre la lista **en orden**; la *response*, **al revés**. Es como un *middleware* de Django (módulo 16) en el navegador.
- **El orden importa.** `auth` tiene que ver el 401 *original* para hacer *refresh*. Si `errores` estuviera más cerca del servidor, convertiría antes el 401 en `ErrorApi` y `auth` no se enteraría. Por eso `auth` va el último de la lista.
- Las *requests* son **inmutables**: para añadir una *header* se crea una copia con `req.clone({ setHeaders })`.
- `HttpContext` permite marcar una *request* concreta ("esta no lleva token", "esta no muestra aviso") para que los *interceptors* la traten distinto.

Y la pieza más fina, el *refresh* único: si tres *requests* descubren a la vez que el token ha caducado, **comparten un solo** `POST /auth/refresh/`:

![Tres 401 simultáneos provocan un único refresh y tres retries](img/51-refresh.svg)

¿Cuándo `HttpClient` y cuándo `httpResource`?

| | `httpResource` | `HttpClient` (`get`, `post`…) |
|---|---|---|
| Para | **Leer** lo que pinta la pantalla | **Escribir**: acciones del usuario (crear, guardar, borrar) |
| Devuelve | Un *resource*: `value()`, `status()`, `error()`, `isLoading()` como *signals* | Un Observable *cold*: no hace nada sin `subscribe()` (o `firstValueFrom`) |
| Cuándo se lanza | Solo, al crearse y cada vez que cambian los *signals* de su URL | Cuando tú lo llamas |
| Si los parámetros cambian a mitad | Cancela la *request* anterior | No aplica: cada llamada es independiente |
| Pasa por los *interceptors* | Sí (usa `HttpClient` por dentro) | Sí |

### Pruébalo: tres 401 y un solo *refresh*, en 45 líneas

Crea este test y ejecútalo con `ng test --watch=false --include src/app/refresh.spec.ts --reporters=verbose`. No hace falta servidor: `HttpTestingController` hace de Django.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/refresh.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// src/app/refresh.spec.ts
import { HttpClient, HttpErrorResponse, HttpInterceptorFn, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { catchError, finalize, firstValueFrom, map, Observable, shareReplay, switchMap, tap, throwError } from 'rxjs';

let token = 'viejo';
let refrescoEnCurso: Observable<string> | null = null;

// el más cercano al servidor: ve cada request tal como sale (con su token)
const log: HttpInterceptorFn = (req, next) => {
  console.log('→', req.method, req.url, req.headers.get('Authorization') ?? '');
  return next(req);
};

const auth: HttpInterceptorFn = (req, next) => {
  if (req.url === '/api/refresh/') return next(req);
  const http = inject(HttpClient);
  const conToken = (t: string) => req.clone({ setHeaders: { Authorization: `Bearer ${t}` } });
  const refrescar = () => (refrescoEnCurso ??= http.post<{ access: string }>('/api/refresh/', null).pipe(
    map((r) => r.access),
    tap((nuevo) => (token = nuevo)),
    finalize(() => (refrescoEnCurso = null)),
    shareReplay(1), // ← quita esta línea y cuenta los refresh
  ));
  return next(conToken(token)).pipe(
    catchError((e: HttpErrorResponse) =>
      e.status === 401 ? refrescar().pipe(switchMap((nuevo) => next(conToken(nuevo)))) : throwError(() => e)),
  );
};

it('tres 401 a la vez → un solo refresh', async () => {
  TestBed.configureTestingModule({ providers: [provideHttpClient(withInterceptors([auth, log])), provideHttpClientTesting()] });
  const http = TestBed.inject(HttpClient);
  const ctrl = TestBed.inject(HttpTestingController);

  const respuestas = ['a', 'b', 'c'].map((n) => firstValueFrom(http.get(`/api/${n}/`)));
  for (const n of ['a', 'b', 'c']) ctrl.expectOne(`/api/${n}/`).flush(null, { status: 401, statusText: 'Unauthorized' });
  const refresh = ctrl.match('/api/refresh/');
  console.log('refresh enviados:', refresh.length);
  refresh.forEach((r) => r.flush({ access: 'nuevo' }));
  for (const n of ['a', 'b', 'c']) ctrl.expectOne(`/api/${n}/`).flush(`datos de ${n}`);
  console.log(await Promise.all(respuestas));
});
```

Salida (sin las líneas `stdout | …` de Vitest):

```text
→ GET /api/a/ Bearer viejo
→ GET /api/b/ Bearer viejo
→ GET /api/c/ Bearer viejo
→ POST /api/refresh/
refresh enviados: 1
→ GET /api/a/ Bearer nuevo
→ GET /api/b/ Bearer nuevo
→ GET /api/c/ Bearer nuevo
[ 'datos de a', 'datos de b', 'datos de c' ]
```

Lo que tienes que ver:

- Quien hace `http.get('/api/a/')` **no sabe nada** de tokens ni de 401: recibe `'datos de a'`. Todo ocurre en el *interceptor*.
- El *retry* (`next(conToken(nuevo))`) **vuelve a pasar por `log`**, el *interceptor* que tiene detrás: por eso ves cada GET dos veces. Y el `POST /api/refresh/`, hecho con `HttpClient` dentro de `auth`, recorre la cadena entera; la primera línea de `auth` evita que se intente refrescar a sí mismo (un bucle infinito).
- Juega con ello: quita `shareReplay(1)` y la salida dice `refresh enviados: 3`, con tres `POST /api/refresh/`. Aquí funciona porque el falso Django responde a los tres; el de verdad, con rotación, solo aceptaría el primero.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Proxy* de desarrollo | Angular y Django en el mismo origen (`/api` → `:8000`) | CORS, y la *cookie* del *refresh* no viaja como en producción |
| Tipos del esquema OpenAPI | El *frontend* sabe la forma exacta de cada *response* | Cambias un campo en DRF y el *frontend* falla en ejecución, no al compilar |
| Un *service* de API por *feature* | Los *components* no construyen URLs | URLs y parámetros repetidos (y distintos) en cada pantalla |
| `httpResource` | Lecturas con `status`, que se repiten al cambiar los *signals* | *Spinners*, errores y cancelaciones a mano en cada *component* |
| `subscribe()` / `firstValueFrom` en un `post` | Lanza la acción | **No se envía nada**, y ningún error te avisa |
| `authInterceptor` | Token en cada *request* y *refresh* transparente | El usuario ve errores 401 cada 10 minutos |
| `shareReplay` en `refrescar()` | Un solo *refresh* para N 401 simultáneos | N *refresh*; con rotación, se invalidan entre sí y se cierra la sesión |
| `conCerrojo` (Web Locks API) | Un *refresh* detrás de otro **entre pestañas**, con un *timeout* de 15 s | Dos pestañas envían la misma *cookie*; la segunda recibe 401 y su sesión muere. Sin el *timeout*, un *refresh* colgado deja esperando a todas |
| `esSesionRechazada` (401/403) | Solo un rechazo del servidor cierra la sesión | Un 502/503 de unos segundos durante un *deployment* manda al *login* a todas las pestañas, con la *cookie* todavía válida |
| `sesionCaducada()` sin `POST /auth/logout/` | Tras un *refresh* rechazado, la sesión se cierra en local, sin tocar el servidor | El `/logout/` envía la *cookie* nueva que acaba de dejar otra pestaña y la pone en la *blacklist*: cierras la sesión que iba bien |
| `BroadcastChannel('auth')` | "Salir" en una pestaña cierra todas | Las demás siguen con un *access* válido hasta 10 minutos y luego fallan sin explicación |
| `SIN_AUTH` (`HttpContext`) | El *refresh* y el *login* no pasan por la lógica de *refresh* | Bucle infinito: el 401 del *refresh* intenta refrescar |
| `erroresInterceptor` + `ErrorApi` | Un único formato de error para toda la app | Cada pantalla interpreta `HttpErrorResponse` a su manera |
| Ticket de un solo uso para el WebSocket | El JWT no viaja en la URL | El *access token* acaba en los *logs* de nginx, de uvicorn y de cualquier *proxy* |
| *Retry* solo en GET (y en escrituras con `Idempotency-Key`) | Reintenta errores transitorios (502, 503) | Reintentar un POST puede **duplicar** el préstamo |
| `withXhr()` | Eventos de progreso de subida | Con `fetch` (por defecto en Angular 22) la barra no avanza |

### Dónde lo verás en Gastos

- **Los *interceptors*** (`core/http/cabeceras.ts`, `core/http/errores.ts` y `core/auth/auth.interceptor.ts`, módulo 80), registrados en `app.config.ts` en el orden `[cabecerasInterceptor, erroresInterceptor, authInterceptor]`, con un comentario que explica por qué.
- **El *refresh* único y la sesión tras F5** (`core/auth/auth-store.ts`, módulo 80): `refrescar()` con `shareReplay` y `restaurarSesion()` en `provideAppInitializer`.
- **Opciones por *request*** (`core/http/contexto.ts`, módulo 80): `SIN_AUTH` y `SIN_AVISO_ERROR`.
- **Subida de tickets con progreso** (`features/tickets/services/tickets-api.ts` y `subir-ticket.ts`, módulo 81): `reportProgress` + `withXhr()`. Las lecturas, en cambio, no usan `httpResource`: Gastos usa TanStack Query (módulo 52).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Escribes <code>this.http.delete(`/api/v1/libros/7/`)</code> en un botón y el libro no se borra. No hay ningún error. ¿Qué falta?</summary>

El `subscribe()` (o `firstValueFrom`). Los Observables de `HttpClient` son *cold*: sin nadie suscrito, la *request* no sale.
</details>

<details>
<summary>2. Tienes <code>withInterceptors([cabeceras, auth, errores])</code> y el <i>refresh</i> automático no funciona nunca. ¿Por qué?</summary>

Porque la *response* recorre la lista al revés: `errores` (el último, el más cercano al servidor) ve el 401 primero y lo convierte en `ErrorApi`. Cuando llega a `auth`, ya no es un `HttpErrorResponse` con *status* 401. `auth` debe ir detrás de `errores`.
</details>

<details>
<summary>3. Un listado de libros que depende de un filtro y de la página. ¿<code>httpResource</code> o <code>HttpClient</code>? ¿Y el botón "Guardar"?</summary>

El listado, `httpResource`: es una lectura que se repite sola cuando cambian los *signals* del filtro y cancela la anterior. "Guardar", `HttpClient` (`post`/`patch`): es una acción que lanzas tú, una vez, cuando el usuario pulsa.
</details>

<details>
<summary>4. ¿Por qué el <i>interceptor</i> de <i>retries</i> solo reintenta GET?</summary>

Porque GET es *idempotent*: repetirlo no cambia nada. Un POST que falló con 503 quizá sí llegó a ejecutarse en el servidor; repetirlo podría crear dos préstamos.
</details>

<details>
<summary>5. El usuario tiene la biblioteca abierta en dos pestañas y las dos vuelven del reposo con el <i>access</i> caducado. ¿Qué pasa si cada una refresca por su cuenta?</summary>

Las dos envían la misma *cookie* (es del navegador, no de la pestaña). La primera la rota y el servidor pone la vieja en la *blacklist*; la segunda llega con la vieja y recibe 401. Por eso el *refresh* se hace con un cerrojo entre pestañas (Web Locks API): la segunda espera y refresca con la *cookie* nueva. Y por eso, tras un *refresh* rechazado, no se llama a `/auth/logout/`: esa *request* llevaría la *cookie* nueva de la otra pestaña y la mataría.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: la configuración en Angular 22 (§1), el *proxy* (§2), los tipos de OpenAPI (§3), el *service* de API y los verbos (§4), `httpResource` (§5), las acciones (§6), los *interceptors* con el *refresh* (también entre pestañas), los errores y los *retries* (§7), los errores de validación (§8), subidas y descargas (§9-10), el WebSocket (§11), los tests (§12) y lo que nadie captura: el `ErrorHandler` global (§13). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Configuración (Angular 22)

```ts
// app.config.ts
import { provideHttpClient, withInterceptors, withXsrfConfiguration } from '@angular/common/http';

export const appConfig: ApplicationConfig = {
  providers: [
    provideHttpClient(
      withInterceptors([cabecerasInterceptor, erroresInterceptor, authInterceptor]), // orden: §7 (+ reintentosInterceptor, §7)
    ),
    ...
  ],
};
```

> 🔎 **Novedades de Angular 22 comprobadas en sus tipos:** `HttpClient` **ya está provisto en la raíz por defecto** (sin `provideHttpClient()` puedes inyectarlo, con la configuración por defecto); `provideHttpClient` sigue siendo necesario para añadir *interceptors* u otras opciones. El *backend* por defecto ahora es **`fetch`**, y `withFetch()` está *deprecated* porque ya no hace falta. Para tener **progreso de subida** necesitas `withXhr()`: la API `fetch` no informa del progreso de las subidas.

## 2. *Proxy* de desarrollo: sin CORS y con cookies

En desarrollo, Angular (`localhost:4200`) y Django (`localhost:8000`) son orígenes distintos. En vez de configurar CORS, el servidor de desarrollo de Angular **reenvía** `/api` y `/ws` a Django: para el navegador todo es el mismo origen (y la cookie del *refresh*, módulo 35, funciona igual que en producción con nginx).

```json
// proxy.conf.json
{
  "/api": { "target": "http://localhost:8000", "secure": false, "changeOrigin": false },
  "/media": { "target": "http://localhost:8000", "secure": false },
  "/ws": { "target": "ws://localhost:8000", "ws": true, "secure": false }
}
```

```json
// angular.json → projects.frontend.architect.serve.options
"proxyConfig": "proxy.conf.json"
```

Ahora el código usa URLs relativas (`/api/v1/libros/`) en desarrollo y en producción.

## 3. Tipos desde el esquema OpenAPI

```bash
npx openapi-typescript http://localhost:8000/api/schema/ -o src/app/core/api/schema.d.ts
```

```ts
// core/api/tipos.ts
import type { components } from './schema';

type S = components['schemas'];
export type LibroLista = S['LibroLista'];         // un libro en los listados
export type LibroDetalle = S['Libro'];           // el detalle (autores como objetos)
export type LibroEscritura = S['LibroRequest'];  // lo que se envía al crear o editar
export type Prestamo = S['Prestamo'];
export type Problema = S['Problema'];            // el formato de error del módulo 38
export interface Paginado<T> {
  count: number; total_pages: number; page: number; page_size: number;
  next: string | null; previous: string | null; results: T[];
}
```

Añade el comando a `package.json` (`"api:tipos": "openapi-typescript …"`) y ejecútalo cuando cambie la API (en la CI, módulo 66).

> 🔎 **Comprobado:** `npm i -D openapi-typescript` (7.x) **falla** en un proyecto Angular 22 (`ERESOLVE`), porque declara compatibilidad con TypeScript 5 y Angular 22 usa TypeScript 6. El generador funciona igual con TypeScript 6; ejecútalo con `npx` sin instalarlo: `"api:tipos": "npx --yes openapi-typescript@7 http://localhost:8000/api/schema/ -o src/app/core/api/schema.d.ts"`.

## 3b. Lo que llega, comprobado: Zod Mini

Los tipos de `schema.d.ts` **solo existen al compilar**. `http.get<Usuario>(url)` no comprueba nada: es una promesa que le haces a TypeScript. Si el backend cambia un campo y nadie regenera los tipos, o un *proxy* devuelve otra cosa con un 200, la app sigue adelante con un objeto que no es lo que dice su tipo, y el error sale lejos: un botón que no aparece porque `permisos` es `undefined`, un `Cannot read properties of undefined` en una plantilla. Para las respuestas de las que depende **la app entera**, se comprueban al recibirlas con un *schema* de **Zod**:

```ts
// core/api/esquemas.ts
import * as z from 'zod/mini';
import type { Problema, Usuario } from './tipos';

export const UsuarioSchema = z.object({
  id: z.int(),
  email: z.email(),
  nombre: z.optional(z.string()),
  apellidos: z.optional(z.string()),
  idioma: z.optional(z.enum(['es', 'en'])),
  zona_horaria: z.optional(z.string()),
  fecha_alta: z.iso.datetime({ offset: true }),
  es_personal: z.boolean(),
  permisos: z.array(z.string()), // de aquí sale qué botones ve cada uno: no puede venir mal
}) satisfies z.ZodMiniType<Usuario>;

/** El formato de error del módulo 38. Con safeParse: un 502 de nginx trae HTML, no esto. */
export const ProblemaSchema = z.object({
  type: z.string(),
  title: z.string(),
  status: z.int(),
  detail: z.unknown(),
  errors: z.nullable(z.record(z.string(), z.array(z.string()))),
  request_id: z.string(),
}) satisfies z.ZodMiniType<Problema>;
```

```ts
// core/api/validar.ts
export class RespuestaInesperada extends Error {
  override readonly name = 'RespuestaInesperada';

  constructor(
    readonly url: string,
    readonly problemas: readonly string[],
  ) {
    super(`Respuesta inesperada de ${url}: ${problemas.join('; ')}`);
  }
}

/** http.get(url).pipe(validarCon(UsuarioSchema, url)): el valor que sigue ya está comprobado. */
export function validarCon<T>(schema: z.ZodMiniType<T>, url: string): OperatorFunction<unknown, T> {
  return map((cuerpo) => {
    const r = schema.safeParse(cuerpo);
    if (r.success) return r.data;
    throw new RespuestaInesperada(
      url,
      r.error.issues.map((i) => `${i.path.join('.') || '(raíz)'}: ${i.code}`),
    );
  });
}
```

- **`satisfies z.ZodMiniType<Usuario>`** ata el *schema* al tipo generado. Si el backend añade un campo obligatorio o cambia el tipo de uno (`permisos` pasa a ser un objeto) y regeneras `schema.d.ts`, esto deja de compilar hasta que actualizas el *schema*. Si quita un campo, compila (sobra en el *schema*), pero la validación lo detecta en cuanto llega una respuesta sin él. Y sin `<Usuario>` en el `get`: el tipo sale del *schema*, que es lo que de verdad se ha comprobado.
- **`RespuestaInesperada` lleva la URL y los campos, no los valores** (`email: invalid_format`, no el email): el mensaje acaba en los logs de Django por el `ErrorHandler` global (§13), y ahí no deben ir datos personales.
- **Dónde se usa**: `/me/` en `AuthStore` (los permisos de toda la app) y el cuerpo de los errores en `erroresInterceptor`, con `z.partial(ProblemaSchema).safeParse(...)`: si un 502 de nginx trae HTML, se usa el mensaje genérico en vez de leer `title` de una cadena. `safeParse` no lanza: devuelve `{ success, data | error }`. Al restaurar la sesión, un `/me/` que no cumple el *schema* no se trata como "sin sesión": va al `ErrorHandler`.
- **No en todas las respuestas.** Cada validación cuesta CPU y código. Las que importan son las de las que depende todo (la sesión) y las que vienen de fuera de tu control. El resto ya lo cubren los tipos generados, los tests y el contrato del módulo 39 (schemathesis), que comprueba en el servidor que la API cumple su *schema*.

> 💡 **`zod/mini` y no `zod`.** Mismo motor, distinta forma: `z.optional(z.string())` en vez de `z.string().optional()`. Con funciones sueltas, el *bundle* solo lleva las que usas. Comprobado en la biblioteca: con `zod` entero, el *initial bundle* pasaba de 444 kB a **871 kB** (de 126 a 204 kB con gzip); con `zod/mini`, a 471 kB (+7 kB con gzip). Queda por debajo del aviso del *budget* (480 kB, módulo 57), que está puesto justo por encima de lo que pesa hoy la app: cualquier dependencia nueva se nota.

Lo comprueban `core/api/esquemas.spec.ts` y, en `core/http/http.spec.ts`, el test de un `/me/` que no cumple su *schema*.

## 4. Un *service* de API por *feature*

```ts
// features/catalogo/services/catalogo-api.ts
import { HttpClient, HttpParams, httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';
import { idDePeticion } from '../../../core/http/cabeceras';

// en features/catalogo/interfaces/catalogo.models.ts: los parámetros que entiende la API
export interface ConsultaLibros {
  search?: string; disponible?: boolean; genero?: number[]; ordering?: string; page?: number; page_size?: number;
}

@Service()
export class CatalogoApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl;          // '/api/v1' (módulo 45)

  // ── Lectura reactiva: recursos ──
  librosResource(consulta: Signal<ConsultaLibros>) {
    return httpResource<Paginado<LibroLista>>(() => ({
      url: `${this.base}/libros/`,
      params: aParams({ ...consulta() }),
    }));
  }

  libroResource(id: Signal<number | undefined>) {
    return httpResource<LibroDetalle>(() => (id() ? `${this.base}/libros/${id()}/` : undefined));
  }

  // ── Acciones: Observables ──
  /** Con Idempotency-Key (módulo 39): repetirla con la MISMA clave no crea otro libro. */
  crearLibro(datos: LibroEscritura, clave = idDePeticion()) {
    return this.http.post<LibroDetalle>(`${this.base}/libros/`, datos, {
      headers: { 'Idempotency-Key': clave },
    });
  }
  /** If-Match con la ETag que se leyó (módulo 39): si otro lo ha cambiado, 412 en vez de pisarlo. */
  actualizarLibro(id: number, cambios: Partial<LibroEscritura>, etag: string) {
    return this.http.patch<LibroDetalle>(`${this.base}/libros/${id}/`, cambios, {
      headers: { 'If-Match': etag },
    });
  }
  borrarLibro(id: number) {
    return this.http.delete<void>(`${this.base}/libros/${id}/`);
  }
}

/** Quita vacíos y convierte arrays en parámetros repetidos (?genero=1&genero=2), como espera django-filter. */
export function aParams(obj: Record<string, unknown>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(obj)) {
    if (v === undefined || v === null || v === '' || v === false) continue;
    for (const item of Array.isArray(v) ? v : [v]) p = p.append(k, String(item));
  }
  return p;
}
```

- **Leer** con `httpResource` (reactivo, cancelable, con *state*). **Escribir** con `HttpClient` (Observable que se ejecuta cuando el usuario actúa).
- Los Observables de `HttpClient` son *cold*: **no hacen nada sin `subscribe`** (o `firstValueFrom`).
- El *component* no construye URLs: solo habla con el *service*. Y no puede saltárselo: ESLint rechaza `@angular/common/http` fuera de `services/` y `core/` (módulo 40, §9).
- **Las escrituras llevan las cabeceras de la Parte C del módulo 39.** El alta, una `Idempotency-Key` (`idDePeticion()`, la misma función que el `X-Request-ID` de §7): si la respuesta se pierde y se repite con la misma clave, el servidor devuelve el libro ya creado. La edición, `If-Match` con la ETag del libro que se cargó: si otra persona lo ha cambiado entretanto, 412 en vez de pisar su cambio. El formulario del módulo 53 decide qué clave y qué ETag pasar.

### Verbos HTTP, *headers* y parámetros

```ts
const http = inject(HttpClient);

// HttpHeaders y HttpParams son INMUTABLES: set/append devuelven una copia
const base = new HttpHeaders({ Accept: 'application/json' });
const cabeceras = base.set('Accept-Language', 'es').append('X-Request-ID', 'abc123');   // base no cambia
const params = new HttpParams().set('page', 2).append('genero', 1).append('genero', 3);
// params.toString() → 'page=2&genero=1&genero=3'

http.get<Paginado<LibroLista>>('/api/v1/libros/', { headers: cabeceras, params });
// lo más habitual: objetos literales (Angular los convierte)
http.get('/api/v1/libros/', { params: { search: 'dune', page: 1 }, headers: { 'Accept-Language': 'es' } });

// PUT: el recurso COMPLETO (lo que no envíes, DRF lo trata como ausente: validación o valor por defecto)
http.put<LibroDetalle>('/api/v1/libros/7/', { titulo: 'Dune', autor: 1, paginas: 412 });
// PATCH: solo lo que cambia (lo normal desde un formulario de edición)
http.patch<LibroDetalle>('/api/v1/libros/7/', { paginas: 420 });
http.delete<void>('/api/v1/libros/7/', { headers: { 'If-Match': '"3"' } });

// la respuesta completa (estado y cabeceras), no solo el cuerpo
http.get<LibroDetalle>('/api/v1/libros/7/', { observe: 'response' }).subscribe((r) => {
  r.status;               // 200
  r.headers.get('ETag');  // '"3"'
  r.body;                 // LibroDetalle
});
```

| Verbo | Para | DRF (`ModelViewSet`) | *Response* típica |
|---|---|---|---|
| `get` | Leer | `list` / `retrieve` | 200 |
| `post` | Crear (o una acción: `/reprocesar/`) | `create` / `@action` | 201 / 202 |
| `put` | Reemplazar entero | `update` | 200 |
| `patch` | Modificar en parte | `partial_update` | 200 |
| `delete` | Borrar | `destroy` | 204 |

- **Las *headers* de una sola *request*** en las opciones; **las de todas** (el token, el idioma), en un *interceptor* (sección 7). Nunca construyas a mano `Authorization` en cada *service*.
- `HttpParams` no quita los vacíos por ti: `set('search', '')` envía `?search=` (ruido en la URL, en los *logs* y en las *cache keys*). De ahí la función `aParams` de arriba, que también descarta `false`: una casilla sin marcar (`disponible: false`) significa "sin filtro", no `?disponible=false`.
- Todo esto está **comprobado** con `HttpTestingController` (sección 12): método, URL con parámetros, *headers* y *body* de cada *request*.

## 5. `httpResource` en detalle

```ts
// URL simple (GET)
readonly generos = httpResource<Genero[]>(() => '/api/v1/generos/', { defaultValue: [] });

// Petición completa
readonly libros = httpResource<Paginado<LibroLista>>(() => ({
  url: '/api/v1/libros/',
  params: { search: this.termino(), page: this.pagina() },
  headers: { 'Accept-Language': this.idioma() },
}));

// Sin petición mientras no haya datos suficientes: devolver undefined → estado 'idle'
readonly libro = httpResource<LibroDetalle>(() => (this.id() ? `/api/v1/libros/${this.id()}/` : undefined));

// Otros tipos de respuesta
readonly portada = httpResource.blob(() => `/api/v1/libros/${this.id()}/portada/`);
readonly csv = httpResource.text(() => '/api/v1/prestamos/exportar/');

// Validar la respuesta al recibirla (Zod Mini, §3b): value() ya es un Usuario comprobado
readonly yo = httpResource(() => '/api/v1/auth/me/', { parse: (raw) => UsuarioSchema.parse(raw) });
```

Además de lo que ofrece cualquier *resource* (módulo 47: `value`, `hasValue`, `status`, `error`, `isLoading`, `reload`, `set`), `httpResource` expone `headers()`, `statusCode()` y `progress()`, y **pasa por los *interceptors*** (token, errores…), porque usa `HttpClient` por dentro.

En el *template*, cada *status* con lo suyo:

```html
@switch (libro.status()) {
  @case ('loading') { <p aria-busy="true">Cargando…</p> }
  @case ('error') {
    <p role="alert">No se pudo cargar el libro. <button type="button" (click)="libro.reload()">Reintentar</button></p>
  }
  @default {
    @if (libro.hasValue()) { <app-detalle-libro [libro]="libro.value()" /> }
  }
}
```

> 🔎 **Comprobado:** `value()` **lanza** si el *resource* está en error. Un `this.resultado.value()?.results ?? []` **no** protege: con la API respondiendo 503, `value()` lanza `ResourceValueError` y el *template* entero revienta. En código, siempre detrás de `hasValue()`: `computed(() => (this.resultado.hasValue() ? this.resultado.value().results : []))`.

## 6. Acciones (POST/PUT/PATCH/DELETE) desde un *component*

```ts
export class FormularioLibro {
  private readonly api = inject(CatalogoApi);
  private readonly router = inject(Router);
  private readonly avisos = inject(Avisos);
  protected readonly guardando = signal(false);
  protected readonly errores = signal<Record<string, string[]>>({});

  async guardar(datos: LibroEscritura) {
    this.guardando.set(true);
    this.errores.set({});
    try {
      const libro = await firstValueFrom(this.api.crearLibro(datos));
      this.avisos.exito('Libro creado');
      this.router.navigate(['/catalogo/libros', libro.id]);
    } catch (e) {
      if (e instanceof ErrorApi && e.tipo === 'validacion') this.errores.set(e.errores);   // errores por campo (sección 8)
      else throw e;   // lo que esta pantalla no trata sigue su camino: lo enseña ErroresGlobales (§13)
    } finally {
      this.guardando.set(false);
    }
  }
}
```

El `else throw e` importa: sin él, un 404, un 409 o un 412 quedarían capturados y sin enseñar, y el botón "no haría nada".

`firstValueFrom` convierte la *request* en una `Promise`: con `async/await` el flujo de una acción se lee mejor. Si necesitas *operators* (evitar doble envío con `exhaustMap`, módulo 46), quédate en RxJS. Con Signal Forms, el `submit` del *form* hace casi todo esto por ti (módulo 53).

## 7. *Functional interceptors*

Un *interceptor* es una **función** que recibe cada *request* y el siguiente paso de la cadena (`next`), y puede modificar la *request*, la *response* o los errores:

```ts
import { HttpInterceptorFn } from '@angular/common/http';

/** crypto.randomUUID solo existe en contextos seguros (https y localhost). */
export const idDePeticion = (): string =>
  crypto.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

export const cabecerasInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith('/api/')) return next(req);                    // solo nuestra API
  return next(
    req.clone({
      setHeaders: {
        'Accept-Language': inject(LOCALE_ID),                             // módulo 28
        'X-Timezone': Intl.DateTimeFormat().resolvedOptions().timeZone,
        'X-Request-ID': req.headers.get('X-Request-ID') ?? idDePeticion(), // módulo 30; si ya trae uno (§13), se respeta
      },
    }),
  );
};
```

- Las *requests* son **inmutables** (*immutable*): `req.clone({...})`.
- `crypto.randomUUID()` solo existe en un *secure context* (HTTPS o `localhost`). Si abres la app desde el móvil como `http://192.168.1.20:4200` (para probar el *responsive*, módulo 56), no está, y sin la alternativa el *interceptor* lanzaría un `TypeError` en **todas** las *requests*. La alternativa solo usa letras, números y guiones: lo que acepta el `RequestIdMiddleware` del módulo 16.
- El orden de `withInterceptors([...])` es el orden en que se aplican a la *request* (y el inverso para la *response*).
- Puedes usar `inject()` en el cuerpo del *interceptor*, **antes** del `return`. Dentro de un `catchError` o un `switchMap` ya no hay *injection context* (NG0203): por eso `authInterceptor` guarda `inject(AuthStore)` en una constante al empezar.
- `HttpContext` para pasar opciones por *request* a los *interceptors*:

```ts
export const SIN_AUTH = new HttpContextToken<boolean>(() => false);
export const SIN_AVISO_ERROR = new HttpContextToken<boolean>(() => false);

this.http.post('/api/v1/auth/login/', datos, { context: new HttpContext().set(SIN_AUTH, true) });
```

### Autenticación con *refresh* automático

El *access token* vive **en memoria** (una signal) y caduca a los 10 minutos; el *refresh* está en una cookie `HttpOnly` que el navegador envía sola a `/api/v1/auth/` (módulo 35).

```ts
// core/auth/auth-store.ts
/** 401/403: el servidor ha rechazado el refresh. Cualquier otro fallo (red, 5xx, 429, timeout) es transitorio. */
export const esSesionRechazada = (e: unknown) => e instanceof ErrorApi && (e.status === 401 || e.status === 403);

/** El cerrojo de "Varias pestañas" corta con un TimeoutError: se traduce al mismo error que "sin red". */
const sinRespuesta = (e: unknown) =>
  e instanceof TimeoutError
    ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
    : e;

@Service()
export class AuthStore {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly base = `${inject(APP_CONFIG).apiUrl}/auth`; // '/api/v1/auth', nunca escrito a mano
  private readonly errores = inject(ErrorHandler); // §3b: un /me/ roto se informa

  private readonly _access = signal<string | null>(null);
  readonly access = this._access.asReadonly();
  private readonly _usuario = signal<Usuario | null>(null);
  readonly usuario = this._usuario.asReadonly();
  readonly autenticado = computed(() => this._access() !== null);

  private refrescoEnCurso: Observable<string> | null = null;
  /** El mismo canal en todas las pestañas del origen (§7, "Varias pestañas"). */
  private readonly canal = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('auth');

  login(email: string, password: string) {
    return this.http
      .post<{ access: string }>(`${this.base}/login/`, { email, password }, { context: new HttpContext().set(SIN_AUTH, true) })
      .pipe(tap((r) => this._access.set(r.access)), switchMap(() => this.cargarUsuario()));
  }

  /** Un solo refresh aunque lo pidan varias requests a la vez, y uno detrás de otro entre pestañas. */
  refrescar(): Observable<string> {
    this.refrescoEnCurso ??= conCerrojo(
      'auth-refresh',
      this.http.post<{ access: string }>(`${this.base}/refresh/`, null, { context: new HttpContext().set(SIN_AUTH, true) }),
    ).pipe(
      catchError((e: unknown) => throwError(() => sinRespuesta(e))),
      map((r) => r.access),
      tap({ next: (a) => this._access.set(a), error: (e) => { if (esSesionRechazada(e)) this.limpiar(); } }),
      finalize(() => (this.refrescoEnCurso = null)),
      shareReplay({ bufferSize: 1, refCount: false }),
    );
    return this.refrescoEnCurso;
  }

  /** Al cargar la página: si hay cookie de refresh válida, recupera la sesión. */
  restaurarSesion(): Promise<unknown> {
    return firstValueFrom(
      this.refrescar().pipe(
        switchMap(() => this.cargarUsuario()),
        catchError((e: unknown) => {
          if (e instanceof RespuestaInesperada) this.errores.handleError(e); // la API, no "sin sesión" (§3b)
          return of(null);
        }),
      ),
    );
  }

  /** El botón "Salir": invalida el refresh en el servidor y cierra la sesión en todas las pestañas. */
  logout() {
    this.http.post(`${this.base}/logout/`, null, { context: new HttpContext().set(SIN_AUTH, true) }).subscribe();
    this.limpiar();
    this.canal?.postMessage({ tipo: 'sesion-cerrada' });
    this.router.navigateByUrl(RUTA_LOGIN);
  }

  /** El servidor ha rechazado el refresh: se cierra aquí y en las demás pestañas, SIN POST /auth/logout/. */
  sesionCaducada() {
    this.limpiar();
    this.canal?.postMessage({ tipo: 'sesion-cerrada' });
    this.router.navigateByUrl(RUTA_LOGIN);
  }

  private cargarUsuario() {
    const url = `${this.base}/me/`;
    return this.http.get(url).pipe(validarCon(UsuarioSchema, url), tap((u) => this.usuario.set(u))); // §3b
  }

  private limpiar() {
    this._access.set(null);
    this.usuario.set(null);
  }
}
```

```ts
// core/auth/auth.interceptor.ts
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  if (!esApiPropia(req.url) || req.context.get(SIN_AUTH)) return next(req); // solo a nuestra API (core/config.ts)

  const auth = inject(AuthStore);
  const conToken = (r: HttpRequest<unknown>, token: string | null) =>
    token ? r.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : r;

  return next(conToken(req, auth.access())).pipe(
    catchError((error: unknown) => {
      if (!(error instanceof HttpErrorResponse) || error.status !== 401) return throwError(() => error);
      // access caducado: refrescar (una sola vez para todas) y reintentar la petición original
      return auth.refrescar().pipe(
        switchMap((nuevo) => next(conToken(req, nuevo))),
        catchError((e) => {
          // el refresh falló y el servidor lo rechazó (ErrorApi 401/403), o el token recién refrescado
          // tampoco vale (un 401 HttpErrorResponse de la petición repetida): en los dos casos, fin de la sesión
          const rechazada = esSesionRechazada(e) || (e instanceof HttpErrorResponse && e.status === 401);
          if (rechazada) auth.sesionCaducada();
          return throwError(() => e);
        }),
      );
    }),
  );
};
```

Dentro de `authInterceptor` llegan dos tipos de error distintos, según de dónde vengan:

| Qué falla | Tipo que ve `authInterceptor` | Por qué | Qué hace |
|---|---|---|---|
| La petición original, con 401 | `HttpErrorResponse` | Aún no ha pasado por `erroresInterceptor` (va antes en la lista y ve la respuesta después) | Refrescar |
| El `POST /refresh/`, con 401 o 403 | `ErrorApi` | Es una petición nueva de `HttpClient`: recorre la cadena entera y vuelve ya convertida | `sesionCaducada()` |
| La petición repetida, con 401 | `HttpErrorResponse` | Sale del mismo `next` que la original, de más adentro que `errores` | `sesionCaducada()` |

```ts
// app.config.ts: solo en el navegador (la sesión es suya: cookie y access en memoria)
provideAppInitializer(() =>
  isPlatformBrowser(inject(PLATFORM_ID)) ? inject(AuthStore).restaurarSesion() : undefined,
),
```

`provideAppInitializer` retrasa el primer pintado lo que tarde el *refresh* (un *round trip*): hasta saber si hay sesión, los *guards* no pueden decidir. Con el *service worker* del módulo 61 la app se descarga al instante, pero la pantalla sigue esperando a `/auth/refresh/`. La alternativa es no bloquear y que los *guards* esperen a una `Promise` de sesión; aquí compensa la sencillez. El `isPlatformBrowser` no cuesta nada en una app sin SSR y deja el *initializer* listo para el módulo 58: en un servidor no hay *cookie* que enviar ni sesión que restaurar.

> ⚠️ **El frontend necesita saber qué puede hacer el usuario** (para `*appSiPermiso`, el menú de administración, el `rolGuard`), y el `/api/v1/auth/me/` del módulo 35 no lo dice. Añade al `UsuarioSerializer` dos campos de solo lectura: `es_personal` (la función `es_personal` del módulo 36) y `permisos` (`sorted(usuario.get_all_permissions())`). Es solo experiencia de usuario (*UX*): la API sigue comprobando cada *permission*. Lo tienes en la solución del ejercicio.

Claves del diseño:

- `SIN_AUTH` evita bucles (el *refresh* no pasa por la lógica de *refresh*).
- **Una sola *request* de *refresh***: si al volver de una pausa larga se disparan 5 *requests* a la vez y todas reciben 401, comparten el mismo Observable de *refresh* en vez de lanzar 5 *refresh* que se invalidarían entre sí por la rotación. Línea a línea:
  - `??=`: la primera petición con 401 crea el Observable y lo guarda en el campo; las siguientes reciben **el mismo**.
  - `shareReplay(1)`: un solo `POST` para todos los suscritos, y quien se suscribe cuando ya ha llegado la respuesta recibe el token guardado. `refCount: false`: el `POST` no se cancela aunque quien lo pidió se dé de baja (porque ha cambiado de pantalla).
  - `finalize`: al terminar (bien o mal) el campo vuelve a `null`, para que el siguiente 401, diez minutos después, haga un *refresh* nuevo en vez de recibir el token viejo.
- Si el servidor **rechaza** el *refresh* (401/403), la sesión ha terminado: `sesionCaducada()` limpia y lleva al *login*, **sin** `POST /auth/logout/` (ver abajo por qué). Cualquier otro fallo es transitorio (sin red, un 502/503 mientras se despliega, un 429, el *timeout* del cerrojo): solo falla esa *request*, la *cookie* sigue valiendo y el siguiente 401 vuelve a intentarlo. Mandar al *login* por un 503 de dos segundos sería echar al usuario sin motivo.
- La cookie va sola porque, con el *proxy* o nginx, es el mismo origen. Si la API estuviera en otro dominio, harían falta `withCredentials: true` y CORS con *credentials* (módulo 29).

#### Varias pestañas: la *cookie* es de todas

`shareReplay` resuelve "varias *requests* en **una** pestaña". Pero una pestaña no es un navegador: la *cookie* del *refresh* es **una para todas**, y el servidor la rota en cada *refresh* y pone la anterior en la *blacklist* (`ROTATE_REFRESH_TOKENS` + `BLACKLIST_AFTER_ROTATION`, módulo 35). Si dos pestañas refrescan a la vez (las dos vuelven del reposo con el *access* caducado, o el navegador restaura una sesión con varias pestañas y todas ejecutan `restaurarSesion()`), la segunda envía la *cookie* que la primera acaba de invalidar y recibe 401. Aunque lleguen en el mismo instante: el servidor rota de forma atómica y solo una de las dos gana (módulo 35 §4). Tres piezas lo evitan:

1. **Un cerrojo entre pestañas** para el *refresh*, con la Web Locks API (`navigator.locks`, en todos los navegadores actuales): si otra pestaña está refrescando, esta espera y luego refresca con la *cookie* nueva.

   ```ts
   // core/auth/cerrojo.ts
   import { defer, firstValueFrom, Observable, timeout } from 'rxjs';

   /** `peticion` en exclusiva entre todas las pestañas del origen, como mucho `limiteMs`. Sin la API (jsdom), tal cual. */
   export function conCerrojo<T>(nombre: string, peticion: Observable<T>, limiteMs = 15_000): Observable<T> {
     const conLimite = peticion.pipe(timeout(limiteMs));
     const locks = globalThis.navigator?.locks;
     return locks ? defer(() => locks.request(nombre, () => firstValueFrom(conLimite))) : conLimite;
   }
   ```

   El `timeout` es parte del cerrojo: `HttpClient` no tiene *timeout* por defecto, y una pestaña cuyo *refresh* se queda colgado (una red que no contesta) retendría el cerrojo, y con él a todas las demás, hasta cerrarse. A los 15 s la petición falla con `TimeoutError`, que es un fallo transitorio: no cierra la sesión. `refrescar()` lo traduce a un `ErrorApi(0, 'sin_conexion', …)`, el mismo que "sin red", para que quien llamó reciba un error con `status` y `titulo` como cualquier otro.

2. **Un 401 justo después de un *refresh* correcto también es el final.** Si la contraseña se ha cambiado en otro dispositivo, el servidor rechaza los *access* emitidos antes (`CHECK_REVOKE_TOKEN`, módulo 35), y el *refresh* puede seguir dando uno nuevo que tampoco vale. Sin tratarlo, cada petición haría 401 → *refresh* → 401 sin llegar nunca al *login*. Ese segundo 401 llega como `HttpErrorResponse` (viene de más adentro que el *interceptor* de errores), y el *interceptor* de auth también lo trata como sesión terminada.

3. **Tras un *refresh* rechazado, nada de `POST /auth/logout/`.** El servidor ya ha dicho que esa *cookie* no vale: no queda nada que invalidar. Y esa *request* enviaría la *cookie* **actual**, que puede ser la nueva que otra pestaña acaba de recibir: el servidor la pondría en la *blacklist* y mataría la sesión que iba bien. Por eso el *interceptor* llama a `sesionCaducada()` (solo en local) y `logout()` queda para el botón "Salir".
4. **Avisar a las demás pestañas** con un `BroadcastChannel('auth')`: al salir (o cuando el servidor rechaza la sesión), las otras pestañas limpian su *state* y van al *login* en vez de seguir con un *access* que vale 10 minutos más y luego fallar sin explicación. **Solo se avisa si el servidor rechazó la sesión** (401/403). Con un fallo transitorio la *cookie* puede seguir valiendo: no se toca ninguna pestaña, tampoco esta.

```ts
// core/auth/auth-store.ts
interface MensajeSesion {
  tipo: 'sesion-cerrada';
}

// en el constructor: lo que llega de otra pestaña
if (!this.canal) return;      // sin BroadcastChannel (jsdom): nada que escuchar
this.canal.onmessage = (e: MessageEvent<MensajeSesion>) => {
  // _usuario() === null: esta pestaña ya está en el login; no vuelve a navegar
  if (e.data?.tipo !== 'sesion-cerrada' || this._usuario() === null) return;
  this.limpiar(); // sin llamar al servidor: la otra pestaña ya lo hizo (o el servidor la rechazó)
  void this.router.navigateByUrl(RUTA_LOGIN);
};
inject(DestroyRef).onDestroy(() => this.canal?.close());
```

> 🔎 **Comprobado con `HttpTestingController`** (los tests están en la solución y en el módulo 62): tres *requests* simultáneas que reciben 401 provocan **un único** `POST /auth/refresh/` y las tres se reintentan con el token nuevo; si el *refresh* devuelve 401, la sesión se cierra y se va a `/login` **sin** `POST /auth/logout/`. Con dos `AuthStore` (dos "pestañas") y una Web Locks falsa que pone las peticiones en fila, solo hay **una** *request* de *refresh* en vuelo; la segunda sale al terminar la primera. Sin el cerrojo, el mismo test encuentra dos *requests* a la vez (`Expected one matching request … found 2 requests`). Si el *refresh* responde 503, la *request* falla con ese 503 y las dos "pestañas" siguen dentro; tratando cualquier fallo del *refresh* como sesión terminada, el test falla en `expect(pestanaA.autenticado()).toBe(true)` (y, quitando esa línea, en la misma comprobación de la otra pestaña). Y un *refresh* que no contesta suelta el cerrojo al llegar al límite; sin el `timeout`, el test se queda esperando (`Test timed out in 5000ms`).

### Errores con el formato de la API

```ts
// core/http/errores.ts
export class ErrorApi extends Error {
  constructor(
    readonly status: number,
    readonly tipo: string, // "validacion", "sin_permiso", "prestamo_ya_devuelto"…
    readonly titulo: string,
    readonly errores: Record<string, string[]> = {},
    readonly requestId?: string,
  ) {
    super(titulo);
  }

  /** El interceptor ya lo enseñó (0, 403, 429, 5xx). Si no, y nadie lo captura, lo enseña ErroresGlobales. */
  avisado = false;
}

/**
 * El cuerpo del error: un objeto, o en una descarga (`responseType: 'blob'`) un Blob que hay que leer. Un Blob tiene
 * `type` (su MIME), y el esquema lo daría por bueno: `tipo` sería "application/problem+json" y el mensaje se perdería.
 */
function cuerpo(error: unknown): Observable<unknown> {
  if (!(error instanceof Blob)) return of(error);
  return from(error.text()).pipe(
    map((texto) => {
      try {
        return JSON.parse(texto) as unknown;
      } catch {
        return null;
      }
    }),
  );
}

export const erroresInterceptor: HttpInterceptorFn = (req, next) => {
  const avisos = inject(Avisos);
  return next(req).pipe(
    catchError((e: unknown) => {
      if (!(e instanceof HttpErrorResponse)) return throwError(() => e);
      return cuerpo(e.error).pipe(
        switchMap((datos) => {
          // Un 502 de nginx o un proxy traen HTML: solo se usa el cuerpo si es el de la API (módulo 51)
          const leido = z.partial(ProblemaSchema).safeParse(datos); // partial: tipos, no presencia
          const p: Partial<Problema> | null = leido.success ? leido.data : null;
          const error =
            e.status === 0
              ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
              : new ErrorApi(
                  e.status,
                  p?.type ?? 'error',
                  p?.title ?? 'Error inesperado.',
                  p?.errors ?? {},
                  p?.request_id,
                );

          // Avisos globales para lo que la pantalla no suele tratar
          if (
            !req.context.get(SIN_AVISO_ERROR) &&
            [0, 403, 429, 500, 502, 503].includes(e.status)
          ) {
            avisos.error(error.titulo, error.requestId); // con la referencia para soporte (módulo 30)
            error.avisado = true;
          }
          return throwError(() => error);
        }),
      );
    }),
  );
};
```

El aviso lleva el `request_id` (módulo 38): el usuario puede dar esa referencia a soporte y, con ella, se encuentra la *request* en los *logs* de Django (módulo 30).

Dos detalles que se ven poco y fallan en producción:

- **Una descarga trae su error como `Blob`.** Con `responseType: 'blob'` (el CSV de préstamos), el cuerpo de un 404 llega como `Blob`, y un `Blob` tiene `type`: su MIME. El esquema parcial lo daría por bueno y `tipo` valdría `"application/problem+json"`. `cuerpo()` lee su texto antes (`Blob.text()` es asíncrono: `from` + `switchMap`); el resto de errores pasan por `of()` y siguen siendo síncronos.
- **`avisado`.** El interceptor solo avisa de lo que la pantalla no suele tratar. Un 400, 404 o 409 lo trata ella... cuando lo trata. Si nadie lo captura, llega a `ErroresGlobales` (§13), que enseña su título solo si el interceptor no lo hizo ya.

El orden importa: `authInterceptor` debe ver el `HttpErrorResponse` 401 original (para refrescar). Las *responses* recorren la cadena **en orden inverso**: el último *interceptor* de la lista es el primero que ve la *response*. Si `auth` fuera antes que `errores` en la lista, la *response* llegaría a `auth` ya convertida en `ErrorApi`, y `auth` no vería el 401. Por eso `erroresInterceptor` va **antes** que `authInterceptor`:

```ts
withInterceptors([cabecerasInterceptor, erroresInterceptor, authInterceptor])
// petición:  cabeceras → errores → auth → servidor
// respuesta: servidor → auth (refresca si 401) → errores (convierte a ErrorApi) → cabeceras
```

### *Retries*

```ts
export const reintentosInterceptor: HttpInterceptorFn = (req, next) => {
  // solo lo que se puede repetir sin efectos: un GET, o una escritura con Idempotency-Key
  if (req.method !== 'GET' && !req.headers.has('Idempotency-Key')) return next(req);
  return next(req).pipe(
    retry({
      count: 2,
      delay: (e, intento) => (transitorio(e) ? timer(500 * 2 ** intento) : throwError(() => e)),
    }),
  );
};

function transitorio(e: unknown): boolean {
  if (!(e instanceof HttpErrorResponse)) return false;
  return (
    [0, 502, 503, 504].includes(e.status) ||
    (e.status === 409 && e.error?.type === 'peticion_en_curso')    // la primera aún se procesa
  );
}
```

Va **entre** `errores` y `auth`: así ve el `HttpErrorResponse` original (antes de convertirse en `ErrorApi`, que es lo que necesita `transitorio()`), y cada *retry* vuelve a pasar por `auth`, con el token vigente:

```ts
withInterceptors([cabecerasInterceptor, erroresInterceptor, reintentosInterceptor, authInterceptor])
// petición:  cabeceras → errores → reintentos → auth → servidor
```

Un `POST` sin clave no se reintenta nunca: si el 503 llegó **después** de que el servidor creara el libro, repetirlo crearía otro (o daría "ese ISBN ya existe"). Con `Idempotency-Key`, el servidor reconoce la clave y responde lo de la primera vez, así que reintentar es seguro. El reintento repite la **misma** `HttpRequest`, con la misma cabecera: la clave no cambia entre intentos. Y el 409 `peticion_en_curso` (la primera petición aún se está ejecutando en el servidor) también es transitorio: se espera y se vuelve a preguntar. Un 409 de negocio (`en_uso`, `ejemplar_no_disponible`), no: repetirlo daría lo mismo.

## 8. Errores de validación en *forms*

Con `errors` aplanados del módulo 38 (`{"titulo": [...], "lineas.1.importe": [...]}`), el *form* puede marcar cada campo. Con Signal Forms, el `submit` acepta devolver esos errores directamente (módulo 53).

## 9. Subir archivos con progreso (*upload progress*)

```ts
// app.config.ts: XHR para poder medir el progreso de subida (con SSR también funciona, módulo 58)
provideHttpClient(withXhr(), withInterceptors([...]))
```

```ts
// en el service: la subida, y los HttpEvent traducidos a lo que necesita la pantalla
subirTicket(archivo: File, hogarId: number): Observable<EstadoSubida> {
  const datos = new FormData();
  datos.append('imagen', archivo);
  datos.append('hogar', String(hogarId));
  return this.http
    .post<Ticket>('/api/v1/tickets/', datos, { reportProgress: true, observe: 'events' })
    .pipe(
      map((ev): EstadoSubida | null =>
        ev.type === HttpEventType.UploadProgress && ev.total
          ? { tipo: 'progreso', porcentaje: Math.round((100 * ev.loaded) / ev.total) }
          : ev.type === HttpEventType.Response ? { tipo: 'hecha' } : null,
      ),
      filter((estado) => estado !== null),
    );
}
```

```ts
// en la página: ni HttpClient ni HttpEventType
protected readonly progreso = signal<number | null>(null);

subir(archivo: File) {
  this.api.subirTicket(archivo, this.hogar().id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
    next: (estado) => {
      if (estado.tipo === 'progreso') this.progreso.set(estado.porcentaje);
      else { this.progreso.set(null); this.tickets.reload(); }
    },
    error: () => this.progreso.set(null),
  });
}
```

- **No** pongas `Content-Type` a mano: con `FormData`, el navegador lo pone con el *boundary* correcto.
- Valida tamaño y tipo en el cliente (mejor *UX*), pero la validación de verdad es la del servidor (módulo 38).
- Con `fetch` (por defecto), la subida funciona igual pero sin eventos de progreso de subida: muestra una barra indeterminada.

## 10. Descargar archivos

Si la descarga requiere el token (*header* `Authorization`), un `<a href>` no sirve: hay que pedirla con `HttpClient` y ofrecerla al usuario.

```ts
descargar(url: string, nombrePorDefecto: string) {
  return this.http.get(url, { responseType: 'blob', observe: 'response' }).pipe(
    tap((r) => {
      const nombre = nombreDeContentDisposition(r.headers.get('Content-Disposition')) ?? nombrePorDefecto;
      const enlace = document.createElement('a');
      enlace.href = URL.createObjectURL(r.body!);
      enlace.download = nombre;
      enlace.click();
      setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);   // libera el blob, con margen
    }),
  );
}

function nombreDeContentDisposition(cabecera: string | null): string | null {
  const m = cabecera?.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  return m ? decodeURIComponent(m[1]) : null;
}
```

Revocar la URL del *blob* libera su memoria, pero no al instante: si se revoca antes de que el navegador haya empezado la descarga, Firefox la cancela. Un segundo de margen basta.

Para archivos grandes en S3, mejor que la API devuelva una ***presigned URL*** temporal (módulo 38) y abrirla directamente: el archivo no pasa por la memoria del navegador como *blob*.

## 11. WebSocket de notificaciones

Un WebSocket no lleva *headers* propios: el navegador no deja añadir `Authorization` al abrirlo. La salida fácil, el token en la URL (`?token=…`), lo deja en los *access logs* de nginx y de uvicorn y en cualquier *proxy* intermedio: justo lo que el módulo 60 dice que no debe pasar con el *access*. Lo profesional es un **ticket de un solo uso**: un `POST` normal (con el *access*, por los *interceptors*) devuelve un valor aleatorio que vale una vez y unos segundos, y con él se abre el WebSocket.

Los mensajes del *socket*, tipados en `core/notificaciones/interfaces/`:

```ts
// core/notificaciones/interfaces/notificaciones.models.ts
export type MensajeWs =
  | { tipo: 'conectado' | 'pong' }
  | { tipo: 'notificacion'; datos: { evento: string; mensaje: string; [k: string]: unknown } };
```

```ts
// core/notificaciones/notificaciones-ws.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { defer, Observable, repeat, retry, share, switchMap, timer } from 'rxjs';
import { webSocket, WebSocketSubject } from 'rxjs/webSocket';
import { APP_CONFIG } from '../config';
import { SIN_AVISO_ERROR } from '../http/contexto';
import { MensajeWs } from './interfaces/notificaciones.models';

/** '/ws/…' → 'ws://host/ws/…' (o 'wss://' si la página va por https). Se llama AL CONECTAR. */
export function urlWebSocket(ruta: string): string {
  const url = new URL(ruta, location.href);
  url.protocol = url.protocol.replace('http', 'ws');
  return url.href;
}

@Service()
export class NotificacionesWs {
  private readonly http = inject(HttpClient);
  private readonly config = inject(APP_CONFIG);
  private socket?: WebSocketSubject<MensajeWs>;

  /**
   * Flujo de mensajes con reconexión automática. Cada conexión empieza pidiendo un ticket de un
   * solo uso: el JWT nunca va en la URL (acabaría en los logs de nginx y de uvicorn). El POST pasa
   * por los interceptors, así que, si el access ha caducado, se refresca antes de conectar.
   */
  readonly mensajes$: Observable<MensajeWs> = defer(() =>
    this.http.post<{ ticket: string }>(`${this.config.apiUrl}/notificaciones/ws-ticket/`, null, {
      context: new HttpContext().set(SIN_AVISO_ERROR, true), // va en segundo plano: sin avisos
    }),
  ).pipe(
    switchMap(({ ticket }) => {
      this.socket = webSocket<MensajeWs>(
        urlWebSocket(`${this.config.wsUrl}/notificaciones/?ticket=${ticket}`),
      );
      return this.socket;
    }),
    // el servidor cerró limpiamente (4401: sin usuario, p. ej. ticket caducado): otro ticket
    repeat({ delay: () => timer(1_000) }),
    // se cayó la conexión o falló el ticket: reintento con espera creciente (2 s, 4 s… hasta 30 s)
    retry({
      delay: (_e, intento) => timer(Math.min(30_000, 1000 * 2 ** intento)),
      resetOnSuccess: true,
    }),
    share(), // una conexión para todos los suscriptores
  );

  enviar(m: unknown): void {
    this.socket?.next(m as MensajeWs);
  }
}
```

```ts
// en un componente (o en un store, módulo 54)
inject(NotificacionesWs).mensajes$
  .pipe(filter((m) => m.tipo === 'notificacion'), takeUntilDestroyed())
  .subscribe((m) => {
    this.avisos.info(m.datos.mensaje);
    if (m.datos.evento === 'ticket_procesado') this.tickets.reload();   // el aviso es pequeño; los datos, por la API
  });
```

- **El ticket pasa por los *interceptors***: si el *access* ha caducado, el `POST` recibe 401, se refresca y se reintenta solo. Cada reconexión pide un ticket nuevo, así que nunca se reconecta con un token caducado.
- `repeat` y `retry` cubren los dos finales de una conexión: el servidor la **cierra limpiamente** (el *consumer* responde 4401 si el ticket ya no vale) → `repeat` pide otro ticket; la conexión **se cae** (red, despliegue) → `retry` reintenta con espera creciente (2 s, 4 s… hasta 30 s).
- `share()` hace que varias partes de la app compartan **una** conexión; cuando no queda ningún *subscriber*, se cierra.
- `wsUrl` es relativa (`'/ws'`, módulo 45): `urlWebSocket` le pone el host y `ws:`/`wss:` de la página **al conectar**, dentro de `defer`.
- En el *backend*, el ticket es una clave aleatoria en la *cache* (Redis) con 30 s de vida que el *middleware* del WebSocket borra al usarla: si dos conexiones lo presentan, solo la primera entra.

## 12. Tests de *services* HTTP

```ts
TestBed.configureTestingModule({
  providers: [provideHttpClient(withInterceptors([authInterceptor])), provideHttpClientTesting()],
});
const http = TestBed.inject(HttpTestingController);

servicio.borrarLibro(3).subscribe();
const req = http.expectOne('/api/v1/libros/3/');
expect(req.request.method).toBe('DELETE');
req.flush(null, { status: 204, statusText: 'No Content' });
http.verify();                                       // no quedan peticiones sin responder
```

Lo desarrollamos en el módulo 62.

---

## 13. Lo que nadie captura: un `ErrorHandler` global

Los errores HTTP tienen su sitio (el *interceptor* de errores del §7). Pero hay otros: una excepción en un *component* (`libro.autores[0].nombre` con un libro sin autores), una `Promise` rechazada sin `catch`. `provideBrowserGlobalErrorListeners()` (en `app.config.ts` desde el módulo 40) los lleva todos al `ErrorHandler` de Angular, que por defecto hace `console.error`… y nada más: el usuario ve una pantalla que no responde y nadie se entera. Un `ErrorHandler` propio:

```ts
// core/errores/errores-globales.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { ErrorHandler, inject, Injector, Service } from '@angular/core';
import { Avisos } from '../avisos/avisos';
import { APP_CONFIG } from '../config';
import { idDePeticion } from '../http/cabeceras';
import { SIN_AVISO_ERROR } from '../http/contexto';
import { ErrorApi } from '../http/errores';
import { esFalloDeCarga, recargarUnaVez } from './recarga';

/** Como mucho, estos informes por pestaña: un error en un bucle no inunda los logs. */
const MAXIMO_INFORMES = 10;

/**
 * Lo que nadie ha capturado: una excepción en un component, una Promise rechazada sin catch
 * (provideBrowserGlobalErrorListeners los trae aquí). Sin esto, el usuario no ve nada y nadie se
 * entera. Con esto: un aviso con una referencia, el error en los logs de Django (y en Sentry, si
 * está configurado) con esa misma referencia como X-Request-ID, y la recarga si es un chunk perdido
 * tras un despliegue.
 */
@Service()
export class ErroresGlobales implements ErrorHandler {
  // ErrorHandler se crea muy pronto: HttpClient y Avisos, cuando hacen falta (sin ciclos de DI)
  private readonly injector = inject(Injector);
  private informes = 0;

  handleError(error: unknown): void {
    if (esFalloDeCarga(error) && recargarUnaVez()) return; // un despliegue nuevo: a por él
    if (error instanceof ErrorApi) {
      // De la API: Django ya lo tiene, no se informa. Un 400, 404, 409 o 412 no lo avisa el interceptor (casi
      // siempre lo trata la pantalla); si ha llegado aquí, nadie lo hizo, y el usuario tiene que verlo
      if (!error.avisado) this.injector.get(Avisos).error(error.titulo, error.requestId);
      return;
    }
    console.error(error);
    const referencia = idDePeticion();
    this.injector
      .get(Avisos)
      .error('Algo ha fallado en la aplicación. Si se repite, da esta referencia:', referencia);
    if (this.informes++ < MAXIMO_INFORMES) this.informar(error, referencia);
  }

  private informar(error: unknown, referencia: string): void {
    const e = error instanceof Error ? error : new Error(String(error));
    this.injector
      .get(HttpClient)
      .post(
        `${this.injector.get(APP_CONFIG).apiUrl}/errores-cliente/`,
        {
          mensaje: e.message.slice(0, 500),
          pila: (e.stack ?? '').slice(0, 5000),
          url: location.pathname,
        },
        {
          headers: { 'X-Request-ID': referencia }, // la del aviso: así se encuentra en los logs
          context: new HttpContext().set(SIN_AVISO_ERROR, true),
        },
      )
      .subscribe({ error: () => {} }); // si no se puede informar, no hay nada más que hacer
  }
}
```

```ts
// app.config.ts
    provideBrowserGlobalErrorListeners(),
    { provide: ErrorHandler, useClass: ErroresGlobales }, // lo que nadie captura
```

- **Un aviso con referencia.** El usuario sabe que algo ha ido mal y tiene un código que dar a soporte. Esa referencia es el `X-Request-ID` del informe: con ella, el error se encuentra en los *logs* de Django (módulo 30), igual que el de cualquier petición. Para que `cabecerasInterceptor` no la sustituya por otra, respeta la que ya trae la petición.
- **Los errores de la API no se repiten**: el *interceptor* ya avisó (si tocaba) y Django tiene su propio *log* de esa petición.
- **El *chunk* perdido tras un despliegue** (módulo 50 §11) también llega aquí cuando no es una navegación (un `@defer`, un `import()`): la misma `recargarUnaVez()`.
- **`inject(Injector)` y `get()` al usarlos**: `ErrorHandler` se crea muy pronto, antes que `HttpClient` y sus *interceptors*; pedirlos en el constructor puede crear un ciclo de dependencias. Y un error en bucle no inunda los *logs*: como mucho 10 informes por pestaña.

**¿Y Sentry?** El *backend* ya lo tiene (módulo 30). En vez de añadir su SDK al *frontend* (más *kilobytes*, otro dominio en la CSP del módulo 60 y lo que bloquean los bloqueadores de anuncios: muchos cortan `sentry.io`), el informe va a un *endpoint* propio, y Django lo deja en sus *logs* con nivel `ERROR`. El SDK de Sentry del *backend* convierte esos *logs* en eventos: el error del navegador aparece en Sentry junto a los del servidor, con su `request_id`. Es la idea del *tunnel* que la propia Sentry recomienda contra los bloqueadores, sin depender de su SDK:

```python
# core/api/errores_cliente.py (backend)
# core/api/errores_cliente.py — los errores de JavaScript, a los logs y a Sentry (módulo 51)
"""Angular informa aquí de lo que nadie ha capturado (su ErrorHandler). Un error en el navegador no
deja rastro en el servidor: así queda en los mismos logs que el resto, con el X-Request-ID que el
usuario ve en el aviso, y en Sentry si está configurado (su SDK convierte los logs de nivel ERROR
en eventos). Sin SDK en el frontend: nada más que descargar, y ni la CSP ni un bloqueador de
anuncios lo impiden (los bloqueadores cortan sentry.io; un endpoint propio, no)."""

import logging

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger("frontend")
# Lo escribe el cliente: sin saltos de línea ni caracteres de control, no puede inventarse líneas
# de log (log injection)
SIN_CONTROL = dict.fromkeys(range(32), " ")


class ErrorDelClienteSerializer(serializers.Serializer):
    mensaje = serializers.CharField(max_length=500)
    pila = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    url = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ErroresDelCliente(APIView):
    permission_classes = [AllowAny]  # también falla la pantalla de login, sin sesión
    throttle_scope = "errores_cliente"  # un bucle en el navegador no llena los logs

    @extend_schema(request=ErrorDelClienteSerializer, responses={204: None})
    def post(self, request, version):
        entrada = ErrorDelClienteSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        logger.error(
            "Error en el navegador: %s",
            datos["mensaje"].translate(SIN_CONTROL),
            extra={
                "url_cliente": datos.get("url", "").translate(SIN_CONTROL),
                "pila": datos.get("pila", ""),  # va como campo: el formato JSON la escapa
                "usuario_id": request.user.pk,  # None si no hay sesión
                "user_agent": request.headers.get("User-Agent", "")[:200],
            },
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
```

Es una ruta **pública** (también falla la pantalla de *login*): por eso lleva un límite propio (`"errores_cliente": "30/min"` en `DEFAULT_THROTTLE_RATES`, módulo 36), tamaños máximos y nada de saltos de línea en el mensaje, que si no permitiría inventar líneas de *log* (*log injection*). El SDK de Sentry en el *frontend* tiene sentido cuando quieres más (*breadcrumbs*, *session replay*, *source maps* propios por *release*); los *source maps*, entonces, se suben solo a Sentry y no se publican (módulo 60).

```ts
// core/errores/errores-globales.spec.ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ErrorHandler } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Avisos } from '../avisos/avisos';
import { APP_CONFIG } from '../config';
import { cabecerasInterceptor } from '../http/cabeceras';
import { ErrorApi } from '../http/errores';
import { ErroresGlobales } from './errores-globales';

describe('ErroresGlobales (el ErrorHandler de la app)', () => {
  function configurar() {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([cabecerasInterceptor])),
        provideHttpClientTesting(),
        { provide: APP_CONFIG, useValue: { apiUrl: '/api/v1', wsUrl: '', paginaPorDefecto: 20 } },
        { provide: ErrorHandler, useClass: ErroresGlobales },
      ],
    });
    vi.spyOn(console, 'error').mockImplementation(() => {});
    return {
      manejador: TestBed.inject(ErrorHandler),
      http: TestBed.inject(HttpTestingController),
      avisos: TestBed.inject(Avisos),
    };
  }
  afterEach(() => vi.restoreAllMocks());

  it('un error de JavaScript: aviso con referencia y el informe con esa referencia', () => {
    const { manejador, http, avisos } = configurar();
    manejador.handleError(new TypeError("Cannot read properties of undefined (reading 'id')"));
    const [aviso] = avisos.lista();
    expect(aviso.tipo).toBe('error');
    const informe = http.expectOne('/api/v1/errores-cliente/');
    expect(informe.request.method).toBe('POST');
    expect(informe.request.body.mensaje).toContain("reading 'id'");
    expect(informe.request.body.pila).toContain('TypeError');
    // la cabecera de la petición sale con la referencia del aviso (cabecerasInterceptor la respeta)
    expect(informe.request.headers.get('X-Request-ID')).toBe(aviso.ref);
    informe.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('un error de la API no se vuelve a avisar ni a informar (ya lo hizo el interceptor)', () => {
    const { manejador, http, avisos } = configurar();
    const error = new ErrorApi(403, 'sin_permiso', 'No tienes permiso.', {}, 'req-1');
    error.avisado = true;
    manejador.handleError(error);
    expect(avisos.lista()).toEqual([]);
    http.expectNone('/api/v1/errores-cliente/');
  });

  it('uno que el interceptor no avisó (un 404) y nadie capturó: su título, sin informe', () => {
    const { manejador, http, avisos } = configurar();
    manejador.handleError(
      new ErrorApi(404, 'no_encontrado', 'Ese libro ya no existe.', {}, 'req-2'),
    );
    expect(avisos.lista()).toMatchObject([
      { tipo: 'error', texto: 'Ese libro ya no existe.', ref: 'req-2' },
    ]);
    http.expectNone('/api/v1/errores-cliente/'); // Django ya lo tiene
  });

  it('un error en bucle no inunda los logs: como mucho 10 informes', () => {
    const { manejador, http } = configurar();
    for (let i = 0; i < 25; i++) manejador.handleError(new Error(`fallo ${i}`));
    expect(http.match('/api/v1/errores-cliente/')).toHaveLength(10);
  });
});
```

## ❌ Errores típicos

- Olvidar hacer `subscribe` a un `post` (no se envía nada).
- Construir URLs y parámetros a mano en los *components*.
- Poner `Content-Type` en una subida con `FormData`.
- Un *refresh* por cada 401 simultáneo (y la rotación invalida los demás). Y lo mismo entre pestañas, si el *refresh* no va con un cerrojo.
- `POST /auth/logout/` cuando el *refresh* ya ha fallado: envía la *cookie* nueva de otra pestaña y cierra su sesión.
- Bucle infinito: el *interceptor* intenta refrescar la propia *request* de *refresh*.
- Orden de *interceptors* equivocado (el de errores convierte el 401 antes de que el de auth lo vea).
- *Retry* automático de un POST (duplicados).
- No revocar las URL de *blobs* (*memory leak*).
- Token en `localStorage` (módulo 35), o en la URL del WebSocket (acaba en los *logs*).
- `crypto.randomUUID()` sin alternativa: fuera de HTTPS y `localhost` no existe y fallan todas las *requests*.

---

## 🏋️ Ejercicio

1. Configura el *proxy* y comprueba que `/api/v1/libros/` funciona desde `localhost:4200` sin CORS.
2. Genera los tipos con `openapi-typescript` y crea `CatalogoApi` con *resources* para listar/detalle y métodos para crear/editar/borrar.
3. Implementa `AuthStore`, `authInterceptor` con *refresh* único y `provideAppInitializer` para restaurar la sesión al recargar. Prueba a poner el *access* en 1 minuto en Django y esperar.
4. Implementa `erroresInterceptor` con `ErrorApi` y avisos globales (*toasts*), en el orden correcto.
5. Sube la portada de un libro con barra de progreso y descarga el CSV de préstamos.
6. Conecta el WebSocket de notificaciones y muestra un aviso cuando un bibliotecario registre una devolución.
<details>
<summary>Solución</summary>

**Preparación del *backend*.** Necesitas Django en `:8000` con datos (`uv run python manage.py seed`), Redis (para el WebSocket) y el S3 local (para las portadas; `docker compose up -d s3` del módulo 20). Crea un usuario bibliotecario:

```bash
uv run python manage.py shell -c "
from django.contrib.auth.models import Group
from usuarios.models import Usuario
u = Usuario.objects.create_user(email='biblio@example.com', password='clave-segura-123', nombre='Berta')
u.groups.add(Group.objects.get(name='bibliotecarios'))"
```

Y amplía `/auth/me/` para que el frontend sepa qué puede hacer el usuario:

```python
# usuarios/api/serializers.py
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from core.permissions import es_personal

Usuario = get_user_model()


def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django, convertidos en error de DRF (400, no 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError(list(error.messages)) from error


class UsuarioSerializer(serializers.ModelSerializer):
    # Módulo 51: el frontend necesita saber qué puede hacer el usuario para mostrar u ocultar
    # botones (*appSiPermiso) y menús. Solo es UX: la API sigue comprobando cada permiso.
    es_personal = serializers.SerializerMethodField()
    permisos = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id",
            "email",
            "nombre",
            "apellidos",
            "idioma",
            "zona_horaria",
            "fecha_alta",
            "es_personal",
            "permisos",
        ]
        read_only_fields = ["id", "email", "fecha_alta"]  # el email no se cambia con un PATCH

    def get_es_personal(self, usuario) -> bool:
        return es_personal(usuario)

    def get_permisos(self, usuario) -> list[str]:
        return sorted(usuario.get_all_permissions())  # "catalogo.add_libro", …
```

```python
# usuarios/tests/test_api_auth.py (añadir)
def test_me_incluye_permisos_y_si_es_personal(api, ana):
    from django.contrib.auth.models import Group, Permission

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {login(api).json()['access']}")
    datos = api.get("/api/v1/auth/me/").json()
    assert datos["es_personal"] is False and datos["permisos"] == []

    grupo, _ = Group.objects.get_or_create(name="bibliotecarios")
    grupo.permissions.add(Permission.objects.get(codename="add_libro"))
    ana.groups.add(grupo)
    datos = api.get("/api/v1/auth/me/").json()
    assert datos["es_personal"] is True
    assert "catalogo.add_libro" in datos["permisos"]


def test_me_no_deja_cambiar_permisos_con_patch(api, ana):
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {login(api).json()['access']}")
    r = api.patch("/api/v1/auth/me/", {"es_personal": True, "permisos": ["catalogo.add_libro"]}, format="json")
    assert r.status_code == 200
    assert r.json()["es_personal"] is False and r.json()["permisos"] == []
```

**1. *Proxy*.** `proxy.conf.json` y `angular.json` como en el §2. Comprobación con `ng serve` arrancado:

```bash
curl -i -X POST localhost:4200/api/v1/auth/login/ -H "Content-Type: application/json" \
     -d '{"email":"biblio@example.com","password":"clave-segura-123"}'
# HTTP/1.1 200 OK
# set-cookie: refresh=…; HttpOnly; Path=/api/v1/auth/; SameSite=Strict
```

Fíjate también en que el `next` de la paginación sale como `http://localhost:4200/api/v1/libros/?page=2`: con `changeOrigin: false`, Django ve la *header* `Host` del navegador.

El WebSocket también debe ir por el *proxy*: `wsUrl: '/ws'` en los dos *environments* (módulo 45), relativa a la página (no `ws://localhost:8000/ws`, que sería otro origen). `NotificacionesWs` la completa con el host al conectar (ejercicio 6).

**2. Tipos y `CatalogoApi`:**

```bash
npm run api:tipos     # → src/app/core/api/schema.d.ts
```

```ts
// Tipos generados desde el esquema OpenAPI de Django: `npm run api:tipos`
import type { components } from './schema';

type S = components['schemas'];
export type LibroLista = S['LibroLista'];
export type LibroDetalle = S['Libro'];
export type LibroEscritura = S['LibroRequest'];
export type Autor = S['Autor'];
export type Prestamo = S['Prestamo'];
export type Usuario = S['Usuario'];
export type Problema = S['Problema']; // el formato de error del módulo 38

export interface Paginado<T> {
  count: number;
  total_pages: number;
  page: number;
  page_size: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
```

El modelo del catálogo pasa a ser un alias de los tipos generados. `Libro` es el del **listado** (autores como texto, `ejemplares_disponibles`), y `LibroDetalle` el del detalle (autores como objetos, sin disponibles). Son formas distintas, y TypeScript te avisa si las confundes:

```ts
// features/catalogo/interfaces/catalogo.models.ts — desde el módulo 51, los tipos salen del esquema OpenAPI
import type { LibroDetalle, LibroLista } from '../../../core/api/tipos';

/** Un libro tal como llega en los listados (GET /api/v1/libros/). */
export type Libro = LibroLista;
export type { LibroDetalle };

export interface FiltrosLibro {
  texto: string;
  soloDisponibles: boolean;
}

/** Cómo va una subida de portada: el % enviado y, al terminar, la URL de la portada nueva. */
export type EstadoSubida =
  { tipo: 'progreso'; porcentaje: number } | { tipo: 'hecha'; portada: string };

export interface ConfigCatalogo {
  tamanoPagina: number;
  claveFiltros: string;
}

export interface ConsultaLibros {
  search?: string;
  disponible?: boolean;
  genero?: number[];
  ordering?: string;
  page?: number;
  page_size?: number;
}
```

`CatalogoApi`, que nació en el módulo 50 con el detalle, crece con el listado, las escrituras y la subida de portada (con progreso: traduce los `HttpEvent` a un `EstadoSubida`, ejercicio 5):

```ts
// features/catalogo/services/catalogo-api.ts
import { HttpClient, HttpEventType, HttpParams, httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';
import { filter, map, Observable } from 'rxjs';
import {
  LibroDetalle,
  LibroEscritura,
  LibroLista,
  Paginado,
  Vaciado,
} from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { idDePeticion } from '../../../core/http/cabeceras';
import { EstadoSubida, ConsultaLibros } from '../interfaces/catalogo.models';

@Service()
export class CatalogoApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  // ── Lectura reactiva: recursos ──
  librosResource(consulta: Signal<ConsultaLibros>) {
    return httpResource<Paginado<LibroLista>>(() => ({
      url: `${this.base}/libros/`,
      params: aParams({ ...consulta() }),
    }));
  }

  libroResource(id: Signal<number | undefined>) {
    return httpResource<LibroDetalle>(() => (id() ? `${this.base}/libros/${id()}/` : undefined));
  }

  /** Solo el título de un libro (para el título de la pestaña). */
  titulo(id: number): Observable<string> {
    return this.http
      .get<{ titulo: string }>(`${this.base}/libros/${id}/`)
      .pipe(map((l) => l.titulo));
  }

  // ── Acciones: Observables ──
  /**
   * Con Idempotency-Key (módulo 39): si la respuesta se pierde y se repite con la MISMA clave, el
   * servidor devuelve el libro ya creado en vez de crear otro. Quien reintenta a mano (el botón
   * "Guardar" otra vez) pasa la misma clave; por defecto, una nueva.
   */
  crearLibro(datos: LibroEscritura, clave = idDePeticion()): Observable<LibroDetalle> {
    return this.http.post<LibroDetalle>(`${this.base}/libros/`, datos, {
      headers: { 'Idempotency-Key': clave },
    });
  }

  /** If-Match con la ETag que se leyó (módulo 39): si otro lo ha cambiado, 412 en vez de pisarlo. */
  actualizarLibro(
    id: number,
    cambios: Partial<LibroEscritura>,
    etag: string,
  ): Observable<LibroDetalle> {
    return this.http.patch<LibroDetalle>(`${this.base}/libros/${id}/`, cambios, {
      headers: { 'If-Match': etag },
    });
  }

  borrarLibro(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/libros/${id}/`);
  }

  /** Borra los libros sin préstamos; los demás se conservan. Pide catalogo.delete_libro. */
  vaciar(): Observable<Vaciado> {
    return this.http.post<Vaciado>(`${this.base}/libros/vaciar/`, null);
  }

  /**
   * PUT multipart con eventos de progreso (necesita withXhr() en app.config). Traduce los
   * HttpEvent a un EstadoSubida: quien la usa no necesita saber nada de HTTP.
   */
  subirPortada(id: number, archivo: File): Observable<EstadoSubida> {
    const datos = new FormData();
    datos.append('portada', archivo); // sin Content-Type a mano: lo pone el navegador con el boundary
    return this.http
      .put<{ portada: string }>(`${this.base}/libros/${id}/portada/`, datos, {
        reportProgress: true,
        observe: 'events',
      })
      .pipe(
        map((ev): EstadoSubida | null => {
          if (ev.type === HttpEventType.UploadProgress && ev.total) {
            return { tipo: 'progreso', porcentaje: Math.round((100 * ev.loaded) / ev.total) };
          }
          if (ev.type === HttpEventType.Response)
            return { tipo: 'hecha', portada: ev.body!.portada };
          return null; // el resto de eventos (Sent, cabeceras…) no interesan
        }),
        filter((estado) => estado !== null),
      );
  }
}

/** Quita vacíos y convierte arrays en parámetros repetidos (?genero=1&genero=2), como espera django-filter. */
export function aParams(obj: Record<string, unknown>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(obj)) {
    if (v === undefined || v === null || v === '' || v === false) continue;
    for (const item of Array.isArray(v) ? v : [v]) p = p.append(k, String(item));
  }
  return p;
}
```

> 📝 `aParams` descarta también `false`. Así `disponible: false` no viaja como `?disponible=false` (que django-filter aplicaría como filtro): no marcar la casilla significa "sin filtro".

`core/config.ts` gana `esApiPropia`: la pregunta "¿esta petición va a nuestra API?" que se hacen los *interceptors* (el token y las cabeceras, solo para ella), en un solo sitio y construida con `APP_CONFIG`, no con un `'/api/'` escrito en cada uno:

```ts
// core/config.ts
import { inject, InjectionToken } from '@angular/core';
import { environment } from '../../environments/environment';
import { AppConfig } from './interfaces/config.models';

/** Con factory: sale del environment aunque nadie lo provea (tests incluidos). */
export const APP_CONFIG = new InjectionToken<AppConfig>('APP_CONFIG', {
  providedIn: 'root',
  factory: () => ({ apiUrl: environment.apiUrl, wsUrl: environment.wsUrl, paginaPorDefecto: 20 }),
});

/** La ruta del login (la usan el guard y el cierre de sesión). */
export const RUTA_LOGIN = '/login';

/** ¿La petición va a NUESTRA API? Los interceptores solo tocan esas. En un contexto de inyección. */
export function esApiPropia(url: string): boolean {
  return url.startsWith(inject(APP_CONFIG).apiUrl);
}
```

El catálogo ya no filtra en el navegador: la URL se convierte en la consulta y la consulta en el *resource*.

```ts
// catalogo-page.ts (lo que cambia respecto al módulo 50)
const esperar = (ms: number) => new Promise<void>((listo) => setTimeout(listo, ms));

/**
 * La URL cambia con cada tecla (replaceUrl), pero la consulta espera a que el usuario deje de
 * escribir 300 ms. Solo cuando cambia el texto: un clic en "Siguiente" o en un filtro va al instante.
 */
private readonly consulta = debounced(
  computed(() => ({
    search: this.search(),
    disponible: this.disponibles(),
    page: this.page(),
    page_size: this.tamano,
  })),
  (nueva, anterior) =>
    'value' in anterior && nueva.search !== anterior.value.search ? esperar(300) : undefined,
);

private readonly api = inject(CatalogoApi); // junto a router, antes de usarse

protected readonly resultado = this.api.librosResource(this.consulta.value);
// ⚠️ value() LANZA si el recurso está en error: siempre detrás de hasValue()
readonly visibles = computed(() => (this.resultado.hasValue() ? this.resultado.value().results : []));
readonly total = computed(() => (this.resultado.hasValue() ? this.resultado.value().count : 0));
```

```html
@if (resultado.error()) {
  <p role="alert">No se pudo cargar el catálogo. <button type="button" (click)="resultado.reload()">Reintentar</button></p>
}
<!-- UNA línea de estado de altura fija: un "Cargando…" que aparece y desaparece encima de la
     rejilla la empujaría entera (CLS) -->
<p class="contador" aria-live="polite" [attr.aria-busy]="resultado.isLoading()">
  {{ resultado.isLoading() && !resultado.hasValue() ? 'Cargando…' : total() + ' libros' }}
</p>
<!-- visibles() es la página que devuelve la API: el botón dice lo que exporta -->
<button type="button" class="exportar" (click)="exportar()">Exportar esta página</button>
```

Sin el `debounced`, cada tecla sería una *request*: el `httpResource` cancela la anterior en el navegador, pero Django ya la está ejecutando (con 25.000 libros, un `icontains` sobre título y autores). Con él, la URL cambia con cada tecla y la *request* sale una vez, cuando el usuario para. La espera (el segundo argumento) puede ser una función: aquí solo espera si ha cambiado el texto, para que paginar o marcar "Solo disponibles" no tarde 300 ms. La primera carga tampoco espera: `debounced` arranca con el valor inicial ya resuelto (módulo 47, §5).

El estado de carga va en la **misma** línea que el contador: mientras llega la primera página dice "Cargando…" y después "25 libros", sin que nada cambie de altura ni empuje la rejilla (es una métrica de Core Web Vitals, el CLS, *Cumulative Layout Shift*: módulo 57). `aria-live="polite"` hace que un lector de pantalla lea el cambio sin interrumpir.

> 🔎 **Comprobado:** por eso `visibles` y `total` miran antes `hasValue()`. Un `this.resultado.value()?.results ?? []` **no** protege: con la API respondiendo 503, `value()` lanza `ResourceValueError` y el *template* entero revienta. El test "si la API falla" lo comprueba.

**"Vaciar catálogo", de verdad.** El botón del menú del catálogo existe desde el módulo 43 para enseñar `appRequierePermiso="catalogo.delete_libro"`; ahora llama a la API. En el *backend*, `POST /api/v1/libros/vaciar/` (una `@action` del `LibroViewSet`, con el permiso `PuedeBorrarLibros` de `core/permissions.py` y sus tests en `catalogo/tests/test_vaciar.py`) borra los libros que **nunca** se han prestado y conserva el resto: `Prestamo` protege a su ejemplar (`PROTECT`) y el historial de los socios los necesita. Borrar miles de libros dispara las señales del módulo 23 por cada libro y cada ejemplar: el borrado va dentro de `with transaction.atomic(), una_invalidacion():`, un *context manager* de `catalogo/signals.py` que las deja sin efecto mientras dura y sube la versión de la caché **una** vez al confirmar. Ningún grupo tiene `delete_libro` (ni los bibliotecarios): se asigna a mano en el *admin* o lo tiene el superusuario. En el *frontend*, `npm run api:tipos` trae el tipo `Vaciado` (`{ borrados, conservados }`), `CatalogoApi` gana `vaciar()` (arriba) y la página pregunta antes con las `Confirmaciones` del módulo 50:

```ts
// catalogo-page.ts (lo que añade)
private readonly confirmaciones = inject(Confirmaciones);
private readonly avisos = inject(Avisos);

/** Solo lo ve quien tiene catalogo.delete_libro (appRequierePermiso, módulo 43). */
async vaciar(): Promise<void> {
  const seguro = await this.confirmaciones.preguntar(
    'Vaciar el catálogo',
    'Se borrarán los libros que nunca se han prestado; los que tienen préstamos se conservan. No se puede deshacer.',
  );
  if (!seguro) return;
  try {
    const { borrados, conservados } = await firstValueFrom(this.api.vaciar());
    this.avisos.exito(`${borrados} libros borrados; ${conservados} se conservan por sus préstamos`);
    // con menos libros puede que esta página ya no exista: a la primera (cambiar la URL vuelve a pedir)
    if (this.page() > 1) this.irA(1);
    else this.resultado.reload();
  } catch {
    // un 403 o un 5xx ya los avisa el interceptor de errores (core/http/errores.ts)
  }
}
```

```html
<button type="button" appRequierePermiso="catalogo.delete_libro" (click)="vaciar()">
  Vaciar catálogo
</button>
```

El test de la página lo comprueba con unas `Confirmaciones` falsas que dicen que sí: un `POST` a `/libros/vaciar/`, el aviso con los dos números y una segunda *request* del listado (el `reload()`); y otro, que desde `?page=3` vuelve a la primera página, que puede haber dejado de existir.

**El buscador del menú, contra la API.** Con el *proxy* y el token, el *layout* privado cambia el `BuscadorAutores` del módulo 46 (que busca en los cinco nombres de `AutoresApiFalsa`) por la versión B del 47, `BuscadorAutoresHttp`: `debounced` + el `httpResource` de `AutoresApi` contra `/api/v1/autores/?search=`. En el *template*, `<app-buscador-autores-http />` y, en `imports`, `BuscadorAutoresHttp`. Las dos versiones que usan la API falsa (la del 46 y la A del 47) ya no las usa la app: pasan con sus tests y `AutoresApiFalsa` a `labs/autores/`, donde siguen como ejemplos de RxJS (`labs/` solo lo puede importar `app`, y `labs` sí puede usar `core`, por eso el test de las dos versiones vive allí).

```ts
// features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.ts
import { Component, computed, DestroyRef, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { AuthStore } from '../../../../core/auth/auth-store';
import { CatalogoApi } from '../../services/catalogo-api';
import { DetalleLibro } from '../../components/detalle-libro/detalle-libro';
import { SubirPortada } from '../../components/subir-portada/subir-portada';

/** /catalogo/libros/:id → el id llega como input (string) y el recurso recarga al cambiar. */
@Component({
  selector: 'app-pagina-detalle-libro',
  imports: [DetalleLibro, RouterLink, SubirPortada],
  templateUrl: './pagina-detalle-libro.html',
})
export default class PaginaDetalleLibro {
  protected readonly auth = inject(AuthStore);
  readonly id = input.required<string>(); // los parámetros de ruta siempre son string
  protected readonly idNumerico = computed(() => Number(this.id()));
  private readonly api = inject(CatalogoApi);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly libro = this.api.libroResource(this.idNumerico);
  protected readonly portada = signal<string | null>(null);
  protected readonly progreso = signal<number | null>(null);
  protected readonly errorSubida = signal('');

  protected subirPortada(archivo: File): void {
    this.errorSubida.set('');
    this.progreso.set(0);
    this.api
      .subirPortada(this.idNumerico(), archivo)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (estado) => {
          if (estado.tipo === 'progreso') {
            this.progreso.set(estado.porcentaje);
          } else {
            this.progreso.set(null);
            this.portada.set(estado.portada);
          }
        },
        error: (e) => {
          this.progreso.set(null);
          this.errorSubida.set(e.titulo ?? 'No se pudo subir la portada.');
        },
      });
  }
}
```

```html
<!-- features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.html -->
<a routerLink="/catalogo">← Catálogo</a>
@switch (libro.status()) {
  @case ('loading') {
    <p class="spinner" aria-busy="true">Cargando…</p>
  }
  @case ('error') {
    <div role="alert">
      <p>No se pudo cargar el libro.</p>
      <button type="button" (click)="libro.reload()">Reintentar</button>
    </div>
  }
  @default {
    @if (libro.hasValue()) {
      @if (portada()) {
        <img class="portada" [src]="portada()" alt="" width="120" />
      }
      <app-detalle-libro [libro]="libro.value()" />
      @if (auth.tienePermiso('catalogo.change_libro')) {
        <app-subir-portada
          [progreso]="progreso()"
          [error]="errorSubida()"
          (archivo)="subirPortada($event)"
        />
      }
      <a [routerLink]="['/catalogo/libros', idNumerico() + 1]">Siguiente libro →</a>
    }
  }
}
```

**3. Sesión con *refresh*:**

```ts
// core/http/contexto.ts
import { HttpContextToken } from '@angular/common/http';

/** La petición no lleva token ni intenta refrescar (login, refresh, logout). */
export const SIN_AUTH = new HttpContextToken<boolean>(() => false);
/** La pantalla gestiona el error ella misma: sin aviso global. */
export const SIN_AVISO_ERROR = new HttpContextToken<boolean>(() => false);
```

```ts
// core/auth/cerrojo.ts
import { defer, firstValueFrom, Observable, timeout } from 'rxjs';

/**
 * Ejecuta `peticion` en exclusiva entre TODAS las pestañas del mismo origen (Web Locks API): si
 * otra pestaña tiene el cerrojo `nombre`, espera a que lo suelte. Sin la API (jsdom en los tests),
 * la deja tal cual: dentro de una pestaña ya hay un solo refresh (shareReplay).
 *
 * Con un límite: HttpClient no tiene timeout, y una petición colgada retendría el cerrojo (y a las
 * pestañas que esperan) hasta cerrar la pestaña. Pasado `limiteMs` falla con TimeoutError.
 */
export function conCerrojo<T>(
  nombre: string,
  peticion: Observable<T>,
  limiteMs = 15_000,
): Observable<T> {
  const conLimite = peticion.pipe(timeout(limiteMs));
  const locks = globalThis.navigator?.locks;
  return locks ? defer(() => locks.request(nombre, () => firstValueFrom(conLimite))) : conLimite;
}
```

```ts
// core/auth/auth-store.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { computed, DestroyRef, ErrorHandler, inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import {
  catchError,
  throwError,
  TimeoutError,
  finalize,
  firstValueFrom,
  map,
  Observable,
  of,
  shareReplay,
  switchMap,
  tap,
} from 'rxjs';
import { UsuarioSchema } from '../api/esquemas';
import { Usuario } from '../api/tipos';
import { RespuestaInesperada, validarCon } from '../api/validar';
import { ErrorApi } from '../http/errores';
import { SIN_AUTH, SIN_AVISO_ERROR } from '../http/contexto';
import { conCerrojo } from './cerrojo';
import { RUTA_LOGIN, APP_CONFIG } from '../config';

const sinAuth = () => ({ context: new HttpContext().set(SIN_AUTH, true) });

/**
 * El servidor ha rechazado el refresh (401/403): la sesión ha terminado. Cualquier otro fallo (sin
 * red, un 502/503 durante un deploy, un 429, un timeout) es transitorio: la cookie puede seguir
 * valiendo en el servidor, y no se echa a nadie.
 */
export const esSesionRechazada = (e: unknown) =>
  e instanceof ErrorApi && (e.status === 401 || e.status === 403);

/** El cerrojo corta a los 15 s con un TimeoutError de RxJS: para quien llamó, como no tener red. */
const sinRespuesta = (e: unknown) =>
  e instanceof TimeoutError
    ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
    : e;

interface MensajeSesion {
  tipo: 'sesion-cerrada';
}

/**
 * Sesión con JWT (módulo 35): el access vive EN MEMORIA (una signal) y caduca a los 10 min;
 * el refresh va en una cookie HttpOnly que el navegador envía solo a /api/v1/auth/.
 *
 * La cookie es UNA por navegador, compartida por todas las pestañas, y cada refresh la rota (y
 * pone la anterior en la blacklist). Por eso el refresh se serializa entre pestañas (cerrojo) y el
 * cierre de sesión se avisa a las demás (BroadcastChannel).
 */
@Service()
export class AuthStore {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly base = `${inject(APP_CONFIG).apiUrl}/auth`;
  private readonly errores = inject(ErrorHandler);

  private readonly _access = signal<string | null>(null);
  readonly access = this._access.asReadonly();
  private readonly _usuario = signal<Usuario | null>(null);
  readonly usuario = this._usuario.asReadonly();
  readonly autenticado = computed(() => this._access() !== null && this._usuario() !== null);
  readonly permisos = computed<ReadonlySet<string>>(() => new Set(this._usuario()?.permisos ?? []));

  private refrescoEnCurso: Observable<string> | null = null;

  /** El mismo canal en todas las pestañas del origen: "he cerrado sesión, cerradla vosotras". */
  private readonly canal =
    typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('auth');

  constructor() {
    if (!this.canal) return;
    this.canal.onmessage = (e: MessageEvent<MensajeSesion>) => {
      if (e.data?.tipo !== 'sesion-cerrada' || this._usuario() === null) return;
      this.limpiar(); // sin llamar al servidor: la otra pestaña ya lo hizo (o el servidor la rechazó)
      void this.router.navigateByUrl(RUTA_LOGIN);
    };
    inject(DestroyRef).onDestroy(() => this.canal?.close());
  }

  login(email: string, password: string): Observable<Usuario> {
    // el login pinta sus errores (401, 429…) en su pantalla: sin aviso global repetido
    const contexto = sinAuth().context.set(SIN_AVISO_ERROR, true);
    return this.http
      .post<{ access: string }>(`${this.base}/login/`, { email, password }, { context: contexto })
      .pipe(
        tap((r) => this._access.set(r.access)),
        switchMap(() => this.cargarUsuario()),
      );
  }

  /**
   * Un solo refresh aunque lo pidan varias peticiones a la vez (shareReplay), y uno detrás de
   * otro entre pestañas (cerrojo): la segunda pestaña espera y refresca con la cookie que acaba de
   * dejar la primera, en vez de enviar la que el servidor ya ha puesto en la blacklist.
   */
  refrescar(): Observable<string> {
    this.refrescoEnCurso ??= conCerrojo(
      'auth-refresh',
      this.http.post<{ access: string }>(`${this.base}/refresh/`, null, sinAuth()),
    ).pipe(
      catchError((e: unknown) => throwError(() => sinRespuesta(e))),
      map((r) => r.access),
      tap({
        next: (a) => this._access.set(a),
        error: (e) => {
          if (esSesionRechazada(e)) this.limpiar();
        },
      }),
      finalize(() => (this.refrescoEnCurso = null)),
      shareReplay({ bufferSize: 1, refCount: false }),
    );
    return this.refrescoEnCurso;
  }

  /** Al cargar la página: si hay cookie de refresh válida, recupera la sesión. */
  restaurarSesion(): Promise<unknown> {
    return firstValueFrom(
      this.refrescar().pipe(
        switchMap(() => this.cargarUsuario()),
        catchError((e: unknown) => {
          // Sin cookie, la app arranca como anónima, y ya está. Pero un /me/ que no cumple su
          // schema es un fallo de la API, no "sin sesión": que llegue al ErrorHandler (módulo 51)
          if (e instanceof RespuestaInesperada) this.errores.handleError(e);
          return of(null);
        }),
      ),
    );
  }

  /** El botón "Salir": invalida el refresh en el servidor y cierra la sesión en todas las pestañas. */
  logout(): void {
    this.http.post(`${this.base}/logout/`, null, sinAuth()).subscribe({ error: () => {} });
    this.limpiar();
    this.avisarOtrasPestanas();
    void this.router.navigateByUrl(RUTA_LOGIN);
  }

  /**
   * El servidor ha rechazado el refresh (esSesionRechazada): la sesión ha terminado, aquí y en las
   * demás pestañas. SIN POST /auth/logout/: no queda nada que invalidar, y esa petición enviaría la
   * cookie actual, que puede ser la nueva que otra pestaña acaba de recibir (y la mataría).
   */
  sesionCaducada(): void {
    this.limpiar();
    this.avisarOtrasPestanas();
    void this.router.navigateByUrl(RUTA_LOGIN);
  }

  tienePermiso(permiso: string): boolean {
    return this.permisos().has(permiso); // lee una signal: quien lo llame en un computed reacciona
  }

  /** De momento, un único "rol": personal de la biblioteca (es_personal de /me/). */
  tieneRol(rol: string): boolean {
    return rol === 'bibliotecario' && (this._usuario()?.es_personal ?? false);
  }

  /** Para los tests: una sesión sin pasar por la API. */
  establecerSesion(access: string, usuario: Usuario): void {
    this._access.set(access);
    this._usuario.set(usuario);
  }

  private cargarUsuario(): Observable<Usuario> {
    const url = `${this.base}/me/`;
    // De /me/ salen los permisos de toda la app: se comprueba lo que llega (§3b)
    return this.http.get(url).pipe(
      validarCon(UsuarioSchema, url),
      tap((u) => this._usuario.set(u)),
    );
  }

  private limpiar(): void {
    this._access.set(null);
    this._usuario.set(null);
  }

  private avisarOtrasPestanas(): void {
    this.canal?.postMessage({ tipo: 'sesion-cerrada' } satisfies MensajeSesion);
  }
}
```

```ts
// core/auth/auth.interceptor.ts
import { HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';
import { SIN_AUTH } from '../http/contexto';
import { AuthStore, esSesionRechazada } from './auth-store';
import { esApiPropia } from '../config';

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  if (!esApiPropia(req.url) || req.context.get(SIN_AUTH)) return next(req);

  const auth = inject(AuthStore);
  const conToken = (r: HttpRequest<unknown>, token: string | null) =>
    token ? r.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : r;

  return next(conToken(req, auth.access())).pipe(
    catchError((error: unknown) => {
      if (!(error instanceof HttpErrorResponse) || error.status !== 401) {
        return throwError(() => error);
      }
      // access caducado: refrescar (una sola vez para todas) y reintentar la petición original
      return auth.refrescar().pipe(
        switchMap((nuevo) => next(conToken(req, nuevo))),
        catchError((e) => {
          // el refresh también falló. Si el servidor rechazó la sesión, se cierra (sesionCaducada);
          // si fue un fallo transitorio (red, 5xx, 429, timeout), solo falla esta petición
          // …y si con el token recién refrescado vuelve a dar 401 (un HttpErrorResponse: viene de más
          // adentro que el interceptor de errores), la sesión ha terminado: contraseña cambiada, cuenta
          // desactivada. Sin esto, cada petición haría 401 → refresh → 401 sin llegar nunca a /login
          const rechazada =
            esSesionRechazada(e) || (e instanceof HttpErrorResponse && e.status === 401);
          if (rechazada) auth.sesionCaducada();
          return throwError(() => e);
        }),
      );
    }),
  );
};
```

```ts
// core/auth/login/login.ts
import { Component, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ErrorApi } from '../../http/errores';
import { AuthStore } from '../auth-store';
import { destinoSeguro } from '../destino';

/** Login contra /api/v1/auth/login/ (el formulario con Signal Forms llega en el módulo 53). */
@Component({
  selector: 'app-login',
  templateUrl: './login.html',
})
export default class Login {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  /** ?next=/prestamos (llega como input gracias a withComponentInputBinding) */
  readonly next = input<string>();
  protected readonly error = signal('');
  protected readonly enviando = signal(false);

  protected async entrar(evento: Event, email: string, password: string): Promise<void> {
    evento.preventDefault();
    this.enviando.set(true);
    this.error.set('');
    try {
      await firstValueFrom(this.auth.login(email, password));
      // solo rutas internas: ?next=https://malo.example no debe sacarnos de la app
      await this.router.navigateByUrl(destinoSeguro(this.next()), { replaceUrl: true });
    } catch (e) {
      // 401: mismo mensaje tanto si el email no existe como si la contraseña es mala (módulo 35)
      if (e instanceof ErrorApi && e.status === 401)
        this.error.set('Email o contraseña incorrectos.');
      else if (e instanceof ErrorApi)
        this.error.set(e.titulo); // 429 (throttle), sin conexión…
      else this.error.set('No se pudo iniciar sesión.');
    } finally {
      this.enviando.set(false);
    }
  }
}
```

```html
<!-- core/auth/login/login.html -->
<main>
  <h1>Iniciar sesión</h1>
  <form (submit)="entrar($event, email.value, password.value)">
    <label>Email <input #email name="email" type="email" autocomplete="username" required /></label>
    <label
      >Contraseña
      <input #password name="password" type="password" autocomplete="current-password" required
    /></label>
    @if (error()) {
      <p role="alert">{{ error() }}</p>
    }
    <button type="submit" [disabled]="enviando()">Entrar</button>
  </form>
</main>
```

> 🔐 Ante un 401 en el login, el mensaje es "Email o contraseña incorrectos.", el mismo exista o no el email (módulo 35). El `title` del 401 de la API ("Debes iniciar sesión.") no tiene sentido en esa pantalla.

Para no esperar 10 minutos a que caduque el *access*, la comprobación del final simula un token caducado: lo sustituye por uno inválido desde la consola, con `ng.getComponent(document.querySelector('app-layout-privado')).auth.establecerSesion('token-caducado', …)`. La API responde 401 exactamente igual que con uno caducado.

**4. Errores, *headers*, *retries* y avisos:**

```ts
// core/http/errores.ts
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, from, map, Observable, of, switchMap, throwError } from 'rxjs';
import * as z from 'zod/mini';
import { ProblemaSchema } from '../api/esquemas';
import { Problema } from '../api/tipos';
import { Avisos } from '../avisos/avisos';
import { SIN_AVISO_ERROR } from './contexto';

export class ErrorApi extends Error {
  constructor(
    readonly status: number,
    readonly tipo: string, // "validacion", "sin_permiso", "prestamo_ya_devuelto"…
    readonly titulo: string,
    readonly errores: Record<string, string[]> = {},
    readonly requestId?: string,
  ) {
    super(titulo);
  }

  /** El interceptor ya lo enseñó (0, 403, 429, 5xx). Si no, y nadie lo captura, lo enseña ErroresGlobales. */
  avisado = false;
}

/**
 * El cuerpo del error: un objeto, o en una descarga (`responseType: 'blob'`) un Blob que hay que leer. Un Blob tiene
 * `type` (su MIME), y el esquema lo daría por bueno: `tipo` sería "application/problem+json" y el mensaje se perdería.
 */
function cuerpo(error: unknown): Observable<unknown> {
  if (!(error instanceof Blob)) return of(error);
  return from(error.text()).pipe(
    map((texto) => {
      try {
        return JSON.parse(texto) as unknown;
      } catch {
        return null;
      }
    }),
  );
}

export const erroresInterceptor: HttpInterceptorFn = (req, next) => {
  const avisos = inject(Avisos);
  return next(req).pipe(
    catchError((e: unknown) => {
      if (!(e instanceof HttpErrorResponse)) return throwError(() => e);
      return cuerpo(e.error).pipe(
        switchMap((datos) => {
          // Un 502 de nginx o un proxy traen HTML: solo se usa el cuerpo si es el de la API (módulo 51)
          const leido = z.partial(ProblemaSchema).safeParse(datos); // partial: tipos, no presencia
          const p: Partial<Problema> | null = leido.success ? leido.data : null;
          const error =
            e.status === 0
              ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
              : new ErrorApi(
                  e.status,
                  p?.type ?? 'error',
                  p?.title ?? 'Error inesperado.',
                  p?.errors ?? {},
                  p?.request_id,
                );

          // Avisos globales para lo que la pantalla no suele tratar
          if (
            !req.context.get(SIN_AVISO_ERROR) &&
            [0, 403, 429, 500, 502, 503].includes(e.status)
          ) {
            avisos.error(error.titulo, error.requestId); // con la referencia para soporte (módulo 30)
            error.avisado = true;
          }
          return throwError(() => error);
        }),
      );
    }),
  );
};
```

```ts
// core/http/cabeceras.ts
import { HttpInterceptorFn } from '@angular/common/http';
import { inject, LOCALE_ID } from '@angular/core';
import { esApiPropia } from '../config';

/**
 * Un id por petición para correlacionar con los logs de Django (módulo 30). crypto.randomUUID solo
 * existe en contextos seguros (https y localhost): abriendo la app como http://192.168.1.20:4200
 * desde el móvil no está, y sin la alternativa fallarían TODAS las peticiones.
 */
export const idDePeticion = (): string =>
  crypto.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

export const cabecerasInterceptor: HttpInterceptorFn = (req, next) => {
  if (!esApiPropia(req.url)) return next(req); // solo nuestra API
  return next(
    req.clone({
      setHeaders: {
        'Accept-Language': inject(LOCALE_ID), // módulo 28
        'X-Timezone': Intl.DateTimeFormat().resolvedOptions().timeZone,
        // módulo 30; si ya trae uno (el informe de ErroresGlobales), se respeta
        'X-Request-ID': req.headers.get('X-Request-ID') ?? idDePeticion(),
      },
    }),
  );
};
```

```ts
// core/http/reintentos.ts
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { retry, throwError, timer } from 'rxjs';

/**
 * Reintenta solo lo que se puede repetir sin efectos: un GET y una escritura con Idempotency-Key
 * (módulo 39: el servidor reconoce la clave y no la ejecuta dos veces). Y solo errores
 * transitorios: sin conexión, 502/503/504 y el 409 de "la primera aún se está procesando".
 */
export const reintentosInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.method !== 'GET' && !req.headers.has('Idempotency-Key')) return next(req);
  return next(req).pipe(
    retry({
      count: 2,
      delay: (e, intento) => (transitorio(e) ? timer(500 * 2 ** intento) : throwError(() => e)),
    }),
  );
};

function transitorio(e: unknown): boolean {
  if (!(e instanceof HttpErrorResponse)) return false;
  return (
    [0, 502, 503, 504].includes(e.status) ||
    (e.status === 409 && e.error?.type === 'peticion_en_curso')
  );
}
```

```ts
// core/avisos/interfaces/avisos.models.ts
export interface Aviso {
  id: number;
  tipo: 'exito' | 'error' | 'info';
  texto: string;
  /** El request_id de la API (módulo 38): lo que el usuario le da a soporte para buscar en los logs. */
  ref?: string;
}
```

```ts
// core/avisos/avisos.ts
import { Service, signal } from '@angular/core';
import { Aviso } from './interfaces/avisos.models';

/**
 * Avisos globales ("toasts"). Los de éxito e información desaparecen solos a los 5 s; los de error
 * se quedan hasta que el usuario los cierra: tiene que dar tiempo a leerlos (WCAG 2.2.1).
 */
@Service()
export class Avisos {
  private siguiente = 1;
  private readonly _lista = signal<Aviso[]>([]);
  readonly lista = this._lista.asReadonly();

  exito(texto: string): void {
    this.mostrar({ tipo: 'exito', texto });
  }
  error(texto: string, ref?: string): void {
    this.mostrar({ tipo: 'error', texto, ref });
  }
  info(texto: string): void {
    this.mostrar({ tipo: 'info', texto });
  }

  cerrar(id: number): void {
    this._lista.update((l) => l.filter((a) => a.id !== id));
  }

  private mostrar(aviso: Omit<Aviso, 'id'>): void {
    const id = this.siguiente++;
    this._lista.update((l) => [...l, { id, ...aviso }]);
    if (aviso.tipo !== 'error') setTimeout(() => this.cerrar(id), 5000);
  }
}
```

Y el *component* que los pinta, en su carpeta:

```ts
// core/avisos/avisos-globales/avisos-globales.ts
import { Component, computed, inject } from '@angular/core';
import { Avisos } from '../avisos';

@Component({
  selector: 'app-avisos',
  templateUrl: './avisos-globales.html',
})
export class AvisosGlobales {
  protected readonly avisos = inject(Avisos);
  /** Errores en un role="alert" (se anuncian al momento); el resto, en un role="status" (polite). */
  protected readonly errores = computed(() =>
    this.avisos.lista().filter((a) => a.tipo === 'error'),
  );
  protected readonly otros = computed(() => this.avisos.lista().filter((a) => a.tipo !== 'error'));
}
```

```html
<!-- core/avisos/avisos-globales/avisos-globales.html -->
<!-- los roles van en contenedores: en la <ul> no están permitidos (axe: aria-allowed-role) -->
<div class="avisos">
  <!-- role="alert" se anuncia al aparecer: el contenedor solo existe mientras hay errores -->
  @if (errores().length) {
    <div role="alert">
      <ul>
        @for (a of errores(); track a.id) {
          <li class="aviso aviso--error">
            <span>
              {{ a.texto }}
              @if (a.ref) {
                <small class="ref">Ref. {{ a.ref }}</small>
              }
            </span>
            <button type="button" aria-label="Cerrar aviso" (click)="avisos.cerrar(a.id)">×</button>
          </li>
        }
      </ul>
    </div>
  }
  <div role="status">
    <ul>
      @for (a of otros(); track a.id) {
        <li [class]="'aviso aviso--' + a.tipo">
          {{ a.texto }}
          <button type="button" aria-label="Cerrar aviso" (click)="avisos.cerrar(a.id)">×</button>
        </li>
      }
    </ul>
  </div>
</div>
```

```ts
// app.config.ts
import { isPlatformBrowser } from '@angular/common';
import { provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import {
  ApplicationConfig,
  inject,
  provideAppInitializer,
  provideBrowserGlobalErrorListeners,
  PLATFORM_ID,
  ErrorHandler,
} from '@angular/core';
import {
  PreloadAllModules,
  provideRouter,
  TitleStrategy,
  withComponentInputBinding,
  withInMemoryScrolling,
  withNavigationErrorHandler,
  withPreloading,
  withViewTransitions,
} from '@angular/router';
import { routes } from './app.routes';
import { Almacenamiento, AlmacenamientoLocal } from './core/almacenamiento';
import { authInterceptor } from './core/auth/auth.interceptor';
import { AuthStore } from './core/auth/auth-store';
import { cabecerasInterceptor } from './core/http/cabeceras';
import { erroresInterceptor } from './core/http/errores';
import { reintentosInterceptor } from './core/http/reintentos';
import { provideLocaleEs } from './core/locale';
import { TituloConSufijo } from './core/titulo';
import { ErroresGlobales } from './core/errores/errores-globales';
import { esFalloDeCarga, recargarUnaVez } from './core/errores/recarga';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    { provide: ErrorHandler, useClass: ErroresGlobales }, // lo que nadie captura
    provideHttpClient(
      withXhr(), // progreso de subida (fetch no lo da); con SSR también funciona (xhr2, módulo 58)
      // petición:  cabeceras → errores → reintentos → auth → servidor
      // respuesta: servidor → auth (refresca si 401) → reintentos → errores (ErrorApi) → cabeceras
      withInterceptors([
        cabecerasInterceptor,
        erroresInterceptor,
        reintentosInterceptor,
        authInterceptor,
      ]),
    ),
    // antes de la primera navegación: si hay cookie de refresh, recupera la sesión. Solo en el
    // navegador: la sesión (cookie y access en memoria) es suya; en un servidor no hay qué restaurar
    provideAppInitializer(() =>
      isPlatformBrowser(inject(PLATFORM_ID)) ? inject(AuthStore).restaurarSesion() : undefined,
    ),
    provideRouter(
      routes,
      withComponentInputBinding(),
      withViewTransitions(),
      withInMemoryScrolling({ scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled' }),
      withPreloading(PreloadAllModules),
      withNavigationErrorHandler((e) => {
        // tras un despliegue, el chunk de la ruta ya no existe: recargar (una vez) a esa URL
        if (esFalloDeCarga(e.error) && recargarUnaVez(e.url)) return;
        console.error('Error de navegación', e.error);
      }),
    ),
    { provide: TitleStrategy, useClass: TituloConSufijo },
    ...provideLocaleEs(),
    { provide: Almacenamiento, useClass: AlmacenamientoLocal },
  ],
};
```

`reintentosInterceptor` va **entre** `errores` y `auth`. Así reintenta con el `HttpErrorResponse` original (antes de convertirlo en `ErrorApi`) y cada *retry* vuelve a pasar por `auth`, con el token vigente. Los errores no desaparecen solos: van en un `role="alert"` (el lector de pantalla los anuncia al momento) y se quedan hasta que el usuario los cierra, porque un 403 que se esfuma a los 5 s puede no dar tiempo a leerlo (WCAG 2.2.1; WCAG, *Web Content Accessibility Guidelines*). Los de éxito e información, en un `role="status"` (*polite*), sí se van solos. `<app-avisos />` se añade al final de `app.html`. El *service* (`Avisos`, en `core/avisos/avisos.ts`) y el *component* que los pinta (`AvisosGlobales`, en su carpeta `core/avisos/avisos-globales/`) van por separado: el primero lo usa cualquiera; el segundo, solo `App`.

**5. Portada con progreso y CSV de préstamos.** `SubirPortada` es *presentational*: elige el archivo, comprueba el tamaño (por *UX*) y enseña el progreso y el error que le pasan; la subida la hace la página del detalle (arriba, `subirPortada()`) con `CatalogoApi`, que traduce los `HttpEvent` a un `EstadoSubida` (en `interfaces/catalogo.models.ts`). Así ni el *component* ni la página saben nada de HTTP:

```ts
// features/catalogo/components/subir-portada/subir-portada.ts
import { Component, input, output, signal } from '@angular/core';

const TAMANO_MAXIMO = 2 * 1024 * 1024; // el mismo límite que el servidor (módulo 38)

/** Presentational: elige el archivo y enseña el progreso. La subida la hace la página. */
@Component({
  selector: 'app-subir-portada',
  templateUrl: './subir-portada.html',
})
export class SubirPortada {
  readonly progreso = input<number | null>(null); // % enviado; null = no hay subida en curso
  readonly error = input(''); // el error de la subida, si lo hubo
  readonly archivo = output<File>();
  protected readonly errorLocal = signal('');

  protected elegir(evento: Event): void {
    const archivo = (evento.target as HTMLInputElement).files?.[0];
    if (!archivo) return;
    // en el cliente, por experiencia de usuario; la validación de verdad es la del servidor
    if (archivo.size > TAMANO_MAXIMO) {
      this.errorLocal.set('La portada no puede pasar de 2 MB.');
      return;
    }
    this.errorLocal.set('');
    this.archivo.emit(archivo);
  }
}
```

```html
<!-- features/catalogo/components/subir-portada/subir-portada.html -->
<label>
  Portada
  <input type="file" accept="image/jpeg,image/png,image/webp" (change)="elegir($event)" />
</label>
@if (progreso() !== null) {
  <progress max="100" [value]="progreso()">{{ progreso() }} %</progress>
}
@if (errorLocal() || error(); as mensaje) {
  <p role="alert">{{ mensaje }}</p>
}
```

```ts
// core/http/descargas.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable, tap } from 'rxjs';

/** Descarga con HttpClient (lleva el token) y la ofrece al usuario como archivo. */
@Service()
export class Descargas {
  private readonly http = inject(HttpClient);

  descargar(url: string, nombrePorDefecto: string): Observable<unknown> {
    return this.http.get(url, { responseType: 'blob', observe: 'response' }).pipe(
      tap((r) => {
        const nombre =
          nombreDeContentDisposition(r.headers.get('Content-Disposition')) ?? nombrePorDefecto;
        const enlace = document.createElement('a');
        enlace.href = URL.createObjectURL(r.body!);
        enlace.download = nombre;
        enlace.click();
        // libera la memoria del blob, con margen: si se revoca antes de que el navegador empiece
        // la descarga (Firefox), la cancela
        setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);
      }),
    );
  }
}

export function nombreDeContentDisposition(cabecera: string | null): string | null {
  const m = cabecera?.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  return m ? decodeURIComponent(m[1]) : null;
}
```

```ts
// features/admin/pages/admin-page/admin-page.ts
protected exportar(): void {
  this.descargando.set(true);
  this.descargas.descargar('/api/v1/prestamos/exportar/', 'prestamos.csv').subscribe({
    complete: () => this.descargando.set(false),
    error: () => this.descargando.set(false), // el aviso lo da el interceptor de errores
  });
}
```

**6. WebSocket de notificaciones** (el servicio del §11), conectado en el *layout* privado. Necesita en el *backend* el *endpoint* `POST /api/v1/notificaciones/ws-ticket/` y el *middleware* que acepta el ticket (módulo 25 §5 y solución del 35):

```ts
// core/notificaciones/notificaciones-ws.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { defer, Observable, repeat, retry, share, switchMap, timer } from 'rxjs';
import { webSocket, WebSocketSubject } from 'rxjs/webSocket';
import { APP_CONFIG } from '../config';
import { SIN_AVISO_ERROR } from '../http/contexto';
import { MensajeWs } from './interfaces/notificaciones.models';

/** '/ws/…' → 'ws://host/ws/…' (o 'wss://' si la página va por https). Se llama AL CONECTAR. */
export function urlWebSocket(ruta: string): string {
  const url = new URL(ruta, location.href);
  url.protocol = url.protocol.replace('http', 'ws');
  return url.href;
}

@Service()
export class NotificacionesWs {
  private readonly http = inject(HttpClient);
  private readonly config = inject(APP_CONFIG);
  private socket?: WebSocketSubject<MensajeWs>;

  /**
   * Flujo de mensajes con reconexión automática. Cada conexión empieza pidiendo un ticket de un
   * solo uso: el JWT nunca va en la URL (acabaría en los logs de nginx y de uvicorn). El POST pasa
   * por los interceptors, así que, si el access ha caducado, se refresca antes de conectar.
   */
  readonly mensajes$: Observable<MensajeWs> = defer(() =>
    this.http.post<{ ticket: string }>(`${this.config.apiUrl}/notificaciones/ws-ticket/`, null, {
      context: new HttpContext().set(SIN_AVISO_ERROR, true), // va en segundo plano: sin avisos
    }),
  ).pipe(
    switchMap(({ ticket }) => {
      this.socket = webSocket<MensajeWs>(
        urlWebSocket(`${this.config.wsUrl}/notificaciones/?ticket=${ticket}`),
      );
      return this.socket;
    }),
    // el servidor cerró limpiamente (4401: sin usuario, p. ej. ticket caducado): otro ticket
    repeat({ delay: () => timer(1_000) }),
    // se cayó la conexión o falló el ticket: reintento con espera creciente (2 s, 4 s… hasta 30 s)
    retry({
      delay: (_e, intento) => timer(Math.min(30_000, 1000 * 2 ** intento)),
      resetOnSuccess: true,
    }),
    share(), // una conexión para todos los suscriptores
  );

  enviar(m: unknown): void {
    this.socket?.next(m as MensajeWs);
  }
}
```

```ts
// core/layout/layout-privado/layout-privado.ts
constructor() {
  const avisos = inject(Avisos);
  inject(NotificacionesWs)
    .mensajes$.pipe(filter((m) => m.tipo === 'notificacion'), takeUntilDestroyed())
    .subscribe((m) => m.tipo === 'notificacion' && avisos.info(m.datos.mensaje));
}
```

**Tests.** Los de la *layer* HTTP: verbos y *bodies*, `aParams`, *headers* (también sin `crypto.randomUUID`), **un solo *refresh*** para tres 401 simultáneos, la sesión cerrada **sin** `POST /logout/` si el servidor rechaza el *refresh*, un 503 del *refresh* que no echa a nadie, dos pestañas en fila con el cerrojo, el límite del cerrojo, "Salir" que llega a la otra pestaña, `ErrorApi` con avisos solo para los globales, y *retry* de GET pero no de POST:

```ts
// core/http/http.spec.ts
import { HttpClient, HttpContext, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { createEnvironmentInjector, EnvironmentInjector } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { firstValueFrom, NEVER, of, TimeoutError } from 'rxjs';
import { aParams, CatalogoApi } from '../../features/catalogo/services/catalogo-api';
import { USUARIO_DE_PRUEBA } from '../../testing/sesion';
import { AuthStore } from '../auth/auth-store';
import { authInterceptor } from '../auth/auth.interceptor';
import { conCerrojo } from '../auth/cerrojo';
import { Avisos } from '../avisos/avisos';
import { APP_CONFIG } from '../config';
import { provideLocaleEs } from '../locale';
import { cabecerasInterceptor } from './cabeceras';
import { SIN_AVISO_ERROR } from './contexto';
import { ErrorApi, erroresInterceptor } from './errores';
import { reintentosInterceptor } from './reintentos';

function configurar() {
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(
        withInterceptors([
          cabecerasInterceptor,
          erroresInterceptor,
          reintentosInterceptor,
          authInterceptor,
        ]),
      ),
      provideHttpClientTesting(),
      provideRouter([]),
      ...provideLocaleEs(),
      { provide: APP_CONFIG, useValue: { apiUrl: '/api/v1', wsUrl: '', paginaPorDefecto: 20 } },
    ],
  });
  return {
    http: TestBed.inject(HttpClient),
    ctrl: TestBed.inject(HttpTestingController),
    auth: TestBed.inject(AuthStore),
  };
}

/** Otra pestaña del mismo navegador: su propio AuthStore, el mismo "servidor" (HttpTestingController). */
function otraPestana() {
  const injector = createEnvironmentInjector([AuthStore], TestBed.inject(EnvironmentInjector));
  return { auth: injector.get(AuthStore), cerrar: () => injector.destroy() };
}

const unTurno = () => new Promise((r) => setTimeout(r, 10));

/** Web Locks falsa: cada request espera a que termine la anterior (como el navegador). */
function locksEnFila() {
  let cola: Promise<unknown> = Promise.resolve();
  const request = vi.fn((_nombre: string, fn: () => Promise<unknown>) => {
    const turno = cola.then(fn);
    cola = turno.catch(() => undefined);
    return turno;
  });
  Object.defineProperty(navigator, 'locks', { value: { request }, configurable: true });
  return request;
}

describe('aParams', () => {
  it('quita vacíos y repite los arrays', () => {
    const p = aParams({ search: '', page: 2, genero: [1, 3], disponible: false, orden: undefined });
    expect(p.toString()).toBe('page=2&genero=1&genero=3');
  });
});

describe('CatalogoApi', () => {
  it('verbos, URL y cuerpo de cada acción', () => {
    const { ctrl } = configurar();
    const api = TestBed.inject(CatalogoApi);
    api.crearLibro({ titulo: 'Dune', isbn: '9780441172719', autores_ids: [1] }).subscribe();
    api.actualizarLibro(7, { titulo: 'Dune (ed. 2)' }, '"3"').subscribe();
    api.borrarLibro(7).subscribe();
    const [crear] = ctrl.match('/api/v1/libros/');
    expect(crear.request.method).toBe('POST');
    expect(crear.request.body).toEqual({ titulo: 'Dune', isbn: '9780441172719', autores_ids: [1] });
    expect(crear.request.headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/); // módulo 39
    const [patch, del] = ctrl.match('/api/v1/libros/7/');
    expect(patch.request.method).toBe('PATCH');
    expect(patch.request.body).toEqual({ titulo: 'Dune (ed. 2)' });
    expect(patch.request.headers.get('If-Match')).toBe('"3"'); // la versión que se editó
    expect(del.request.method).toBe('DELETE');
  });

  it('subirPortada: PUT multipart con progreso, sin Content-Type a mano', () => {
    const { ctrl } = configurar();
    TestBed.inject(CatalogoApi)
      .subirPortada(3, new File(['x'], 'p.png', { type: 'image/png' }))
      .subscribe();
    const req = ctrl.expectOne('/api/v1/libros/3/portada/');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toBeInstanceOf(FormData);
    expect((req.request.body as FormData).get('portada')).toBeInstanceOf(File);
    expect(req.request.headers.has('Content-Type')).toBe(false);
    expect(req.request.reportProgress).toBe(true);
  });
});

describe('Interceptores', () => {
  it('cabeceras comunes solo hacia /api/', () => {
    const { http, ctrl } = configurar();
    http.get('/api/v1/generos/').subscribe();
    http.get('https://otra.example/x').subscribe();
    const api = ctrl.expectOne('/api/v1/generos/').request.headers;
    expect(api.get('Accept-Language')).toBe('es');
    expect(api.get('X-Request-ID')).toMatch(/^[0-9a-f-]{36}$/);
    expect(ctrl.expectOne('https://otra.example/x').request.headers.has('X-Request-ID')).toBe(
      false,
    );
  });

  it('X-Request-ID también sin crypto.randomUUID (http:// desde otro dispositivo de la red)', () => {
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true });
    try {
      const { http, ctrl } = configurar();
      http.get('/api/v1/generos/').subscribe();
      const id = ctrl.expectOne('/api/v1/generos/').request.headers.get('X-Request-ID');
      expect(id).toMatch(/^[a-z0-9-]{8,64}$/); // lo que acepta el RequestIdMiddleware (módulo 16)
    } finally {
      delete (crypto as { randomUUID?: unknown }).randomUUID;
    }
    expect(typeof crypto.randomUUID).toBe('function');
  });

  it('pone el token y, ante 401 simultáneos, UN solo refresh y reintenta todas', async () => {
    const { http, ctrl, auth } = configurar();
    auth.establecerSesion('viejo', USUARIO_DE_PRUEBA);
    const respuestas = ['a', 'b', 'c'].map((n) => firstValueFrom(http.get(`/api/v1/${n}/`)));
    for (const n of ['a', 'b', 'c']) {
      const r = ctrl.expectOne(`/api/v1/${n}/`);
      expect(r.request.headers.get('Authorization')).toBe('Bearer viejo');
      r.flush(null, { status: 401, statusText: 'Unauthorized' });
    }
    const refresh = ctrl.expectOne('/api/v1/auth/refresh/'); // expectOne: si hubiera 2, fallaría
    expect(refresh.request.headers.has('Authorization')).toBe(false); // SIN_AUTH
    refresh.flush({ access: 'nuevo' });
    for (const n of ['a', 'b', 'c']) {
      const r = ctrl.expectOne(`/api/v1/${n}/`);
      expect(r.request.headers.get('Authorization')).toBe('Bearer nuevo');
      r.flush({ ok: n });
    }
    expect(await Promise.all(respuestas)).toEqual([{ ok: 'a' }, { ok: 'b' }, { ok: 'c' }]);
    expect(auth.access()).toBe('nuevo');
  });

  it('si el refresh también falla: sesión cerrada en local (sin POST /logout/) y a /login', async () => {
    const { http, ctrl, auth } = configurar();
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    auth.establecerSesion('viejo', USUARIO_DE_PRUEBA);
    const respuesta = firstValueFrom(http.get('/api/v1/a/')).catch((e) => e);
    ctrl.expectOne('/api/v1/a/').flush(null, { status: 401, statusText: 'Unauthorized' });
    ctrl.expectOne('/api/v1/auth/refresh/').flush({}, { status: 401, statusText: 'Unauthorized' });
    // el servidor ya ha rechazado la cookie: un /logout/ solo podría matar la de otra pestaña
    ctrl.expectNone('/api/v1/auth/logout/');
    expect(await respuesta).toBeInstanceOf(ErrorApi);
    expect(auth.autenticado()).toBe(false);
    expect(navegar).toHaveBeenCalledWith('/login');
  });

  it('refresh con 503 (un deploy): falla la petición, pero nadie sale de la sesión', async () => {
    const { http, ctrl, auth: pestanaA } = configurar();
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const b = otraPestana();
    pestanaA.establecerSesion('viejo', USUARIO_DE_PRUEBA);
    b.auth.establecerSesion('b', USUARIO_DE_PRUEBA);
    const respuesta = firstValueFrom(http.get('/api/v1/a/')).catch((e) => e);
    ctrl.expectOne('/api/v1/a/').flush(null, { status: 401, statusText: 'Unauthorized' });
    ctrl
      .expectOne('/api/v1/auth/refresh/')
      .flush(null, { status: 503, statusText: 'Service Unavailable' });
    expect((await respuesta).status).toBe(503);
    for (let i = 0; i < 10; i++) await unTurno(); // margen de sobra para un aviso por BroadcastChannel
    expect(pestanaA.autenticado()).toBe(true); // la cookie sigue valiendo: el próximo 401 reintenta
    expect(b.auth.autenticado()).toBe(true);
    expect(navegar).not.toHaveBeenCalled();
    b.cerrar();
  });

  it('si con el token recién refrescado vuelve a dar 401, la sesión ha terminado', async () => {
    const { http, ctrl, auth } = configurar();
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    auth.establecerSesion('viejo', USUARIO_DE_PRUEBA);
    const respuesta = firstValueFrom(http.get('/api/v1/a/')).catch((e) => e);
    ctrl.expectOne('/api/v1/a/').flush(null, { status: 401, statusText: 'Unauthorized' });
    ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'nuevo' });
    await unTurno();
    // la contraseña cambió en otro dispositivo: el access nuevo tampoco vale
    ctrl.expectOne('/api/v1/a/').flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(await respuesta).toBeInstanceOf(ErrorApi);
    expect(auth.autenticado()).toBe(false);
    expect(navegar).toHaveBeenCalledWith('/login');
  });

  it('dos pestañas que refrescan a la vez: el cerrojo las pone en fila', async () => {
    const request = locksEnFila();
    try {
      const { ctrl, auth: pestanaA } = configurar();
      const b = otraPestana();
      const accesos = [pestanaA, b.auth].map((auth) => firstValueFrom(auth.refrescar()));
      await unTurno();
      // expectOne: solo UNA petición en vuelo; la otra pestaña espera su turno
      ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'de-a' });
      await unTurno();
      ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'de-b' }); // ya con la cookie rotada
      expect(await Promise.all(accesos)).toEqual(['de-a', 'de-b']);
      expect(request).toHaveBeenCalledTimes(2);
      expect(request.mock.calls.map(([nombre]) => nombre)).toEqual([
        'auth-refresh',
        'auth-refresh',
      ]);
      b.cerrar();
    } finally {
      delete (navigator as { locks?: unknown }).locks;
    }
  });

  it('un refresh colgado no retiene el cerrojo: falla al llegar al límite y pasa el siguiente', async () => {
    locksEnFila();
    try {
      const colgado = firstValueFrom(conCerrojo('auth-refresh', NEVER, 50)).catch((e) => e);
      const siguiente = firstValueFrom(conCerrojo('auth-refresh', of('ok'), 50));
      expect(await colgado).toBeInstanceOf(TimeoutError); // transitorio: no cierra la sesión
      expect(await siguiente).toBe('ok');
    } finally {
      delete (navigator as { locks?: unknown }).locks;
    }
  });

  it('"Salir" en una pestaña cierra la sesión en las demás, sin otro POST /logout/', async () => {
    const { ctrl, auth: pestanaA } = configurar();
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const b = otraPestana();
    pestanaA.establecerSesion('a', USUARIO_DE_PRUEBA);
    b.auth.establecerSesion('b', USUARIO_DE_PRUEBA);

    pestanaA.logout();
    ctrl.expectOne('/api/v1/auth/logout/').flush(null); // uno: el de la pestaña que sale
    for (let i = 0; i < 50 && b.auth.autenticado(); i++) await unTurno(); // BroadcastChannel
    expect(b.auth.autenticado()).toBe(false);
    ctrl.expectNone('/api/v1/auth/logout/');
    expect(navegar).toHaveBeenCalledTimes(2); // las dos, a /login
    b.cerrar();
  });

  it('convierte los errores al formato de la API y avisa solo de los globales', async () => {
    const { http, ctrl } = configurar();
    const avisos = TestBed.inject(Avisos);
    const error400 = firstValueFrom(http.post('/api/v1/libros/', {})).catch((e) => e);
    ctrl.expectOne('/api/v1/libros/').flush(
      {
        type: 'validacion',
        title: 'Datos no válidos.',
        errors: { isbn: ['Obligatorio.'] },
        request_id: 'r1',
      },
      { status: 400, statusText: 'Bad Request' },
    );
    const e = (await error400) as ErrorApi;
    expect(e).toBeInstanceOf(ErrorApi);
    expect([e.status, e.tipo, e.errores, e.requestId]).toEqual([
      400,
      'validacion',
      { isbn: ['Obligatorio.'] },
      'r1',
    ]);
    expect(avisos.lista()).toEqual([]); // un 400 lo trata la pantalla (el formulario)

    const error403 = firstValueFrom(http.delete('/api/v1/libros/1/')).catch((x) => x);
    ctrl
      .expectOne('/api/v1/libros/1/')
      .flush(
        { type: 'sin_permiso', title: 'No tienes permiso.', request_id: 'r2' },
        { status: 403, statusText: 'Forbidden' },
      );
    await error403;
    expect(avisos.lista().map((a) => a.texto)).toEqual(['No tienes permiso.']);
    expect(avisos.lista()[0].ref).toBe('r2'); // el request_id, para soporte

    const silencioso = firstValueFrom(
      http.delete('/api/v1/libros/2/', { context: new HttpContext().set(SIN_AVISO_ERROR, true) }),
    ).catch((x) => x);
    ctrl
      .expectOne('/api/v1/libros/2/')
      .flush({ title: 'No.' }, { status: 403, statusText: 'Forbidden' });
    await silencioso;
    expect(avisos.lista()).toHaveLength(1); // no ha añadido otro
  });

  it('en una descarga, el error de la API se lee del Blob (y uno que no es JSON, el genérico)', async () => {
    const { http, ctrl } = configurar();
    const pedir = () =>
      firstValueFrom(http.get('/api/v1/prestamos/exportar/', { responseType: 'blob' })).catch(
        (e) => e,
      );
    const problema = {
      type: 'no_encontrado',
      title: 'No hay nada que exportar.',
      request_id: 'r3',
    };
    const json = pedir();
    ctrl
      .expectOne('/api/v1/prestamos/exportar/')
      .flush(new Blob([JSON.stringify(problema)], { type: 'application/problem+json' }), {
        status: 404,
        statusText: 'Not Found',
      });
    // sin leerlo, el `type` del Blob ("application/problem+json") acabaría como tipo
    expect(await json).toMatchObject({
      tipo: 'no_encontrado',
      titulo: 'No hay nada que exportar.',
      requestId: 'r3',
    });

    const html = pedir();
    ctrl
      .expectOne('/api/v1/prestamos/exportar/')
      .flush(new Blob(['<html>404</html>'], { type: 'text/html' }), {
        status: 404,
        statusText: 'Not Found',
      });
    expect(await html).toMatchObject({ status: 404, tipo: 'error', titulo: 'Error inesperado.' }); // la página de un proxy
  });

  it('reintenta un GET ante 503 (no un POST sin Idempotency-Key)', async () => {
    vi.useFakeTimers();
    const { http, ctrl } = configurar();
    const get = firstValueFrom(http.get('/api/v1/libros/'));
    ctrl.expectOne('/api/v1/libros/').flush(null, { status: 503, statusText: 'Unavailable' });
    await vi.advanceTimersByTimeAsync(1000);
    ctrl.expectOne('/api/v1/libros/').flush({ ok: true });
    expect(await get).toEqual({ ok: true });

    const post = firstValueFrom(http.post('/api/v1/libros/', {})).catch((e) => e);
    ctrl.expectOne('/api/v1/libros/').flush(null, { status: 503, statusText: 'Unavailable' });
    await vi.advanceTimersByTimeAsync(5000);
    ctrl.expectNone('/api/v1/libros/');
    expect((await post).status).toBe(503);
    vi.useRealTimers();
  });

  it('reintenta un POST con Idempotency-Key, con la MISMA clave (el servidor no lo repite)', async () => {
    vi.useFakeTimers();
    const { http, ctrl } = configurar();
    const cabeceras = { 'Idempotency-Key': 'alta-1' };
    const post = firstValueFrom(http.post('/api/v1/libros/', {}, { headers: cabeceras }));
    ctrl.expectOne('/api/v1/libros/').flush(null, { status: 503, statusText: 'Unavailable' });
    await vi.advanceTimersByTimeAsync(1000);
    // la primera aún se procesa en el servidor (409 peticion_en_curso): también se espera y se reintenta
    ctrl
      .expectOne('/api/v1/libros/')
      .flush({ type: 'peticion_en_curso' }, { status: 409, statusText: 'Conflict' });
    await vi.advanceTimersByTimeAsync(2000);
    const tercera = ctrl.expectOne('/api/v1/libros/');
    expect(tercera.request.headers.get('Idempotency-Key')).toBe('alta-1');
    tercera.flush({ id: 7 });
    expect(await post).toEqual({ id: 7 });

    // un 409 de negocio no se reintenta: repetirlo daría lo mismo
    const otro = firstValueFrom(http.post('/api/v1/libros/', {}, { headers: cabeceras })).catch(
      (e) => e,
    );
    ctrl
      .expectOne('/api/v1/libros/')
      .flush({ type: 'en_uso' }, { status: 409, statusText: 'Conflict' });
    await vi.advanceTimersByTimeAsync(5000);
    ctrl.expectNone('/api/v1/libros/');
    expect((await otro).status).toBe(409);
    vi.useRealTimers();
  });
});
```

El WebSocket y los avisos tienen sus propios tests: el ticket se pide antes de conectar (con el *access*, por los *interceptors*) y la URL lleva el ticket, no el JWT; los errores no se cierran solos y llevan su referencia:

```ts
// core/notificaciones/notificaciones-ws.spec.ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { USUARIO_DE_PRUEBA } from '../../testing/sesion';
import { AuthStore } from '../auth/auth-store';
import { authInterceptor } from '../auth/auth.interceptor';
import { APP_CONFIG } from '../config';
import { NotificacionesWs, urlWebSocket } from './notificaciones-ws';

/** Un WebSocket falso: solo apunta a qué URL se conecta. */
class WebSocketFalso {
  static urls: string[] = [];
  readyState = 0;
  constructor(readonly url: string) {
    WebSocketFalso.urls.push(url);
  }
  send(): void {}
  close(): void {}
}

describe('NotificacionesWs', () => {
  beforeEach(() => {
    WebSocketFalso.urls = [];
    vi.stubGlobal('WebSocket', WebSocketFalso);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('urlWebSocket: la ruta relativa se completa con el host y el protocolo de la página', () => {
    expect(urlWebSocket('/ws/notificaciones/')).toBe(`ws://${location.host}/ws/notificaciones/`);
  });

  it('pide un ticket (con el access, por los interceptors) y conecta con él: el JWT no va en la URL', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        provideRouter([]),
        {
          provide: APP_CONFIG,
          useValue: { apiUrl: '/api/v1', wsUrl: '/ws', paginaPorDefecto: 20 },
        },
      ],
    });
    TestBed.inject(AuthStore).establecerSesion('secreto', USUARIO_DE_PRUEBA);
    const ctrl = TestBed.inject(HttpTestingController);

    const sub = TestBed.inject(NotificacionesWs).mensajes$.subscribe();
    expect(WebSocketFalso.urls).toEqual([]); // primero el ticket
    const ticket = ctrl.expectOne('/api/v1/notificaciones/ws-ticket/');
    expect(ticket.request.method).toBe('POST');
    expect(ticket.request.headers.get('Authorization')).toBe('Bearer secreto');
    ticket.flush({ ticket: 'un-solo-uso' });

    expect(WebSocketFalso.urls).toEqual([
      `ws://${location.host}/ws/notificaciones/?ticket=un-solo-uso`,
    ]);
    expect(WebSocketFalso.urls[0]).not.toContain('secreto');
    sub.unsubscribe();
  });
});
```

```ts
// core/avisos/avisos.spec.ts
import { TestBed } from '@angular/core/testing';
import { Avisos } from './avisos';
import { AvisosGlobales } from './avisos-globales/avisos-globales';

describe('Avisos', () => {
  afterEach(() => vi.useRealTimers());

  it('éxito e info se cierran solos a los 5 s; un error se queda hasta que lo cierras', () => {
    vi.useFakeTimers();
    const avisos = TestBed.inject(Avisos);
    avisos.exito('Guardado');
    avisos.error('Error del servidor.', 'req-123');
    vi.advanceTimersByTime(5000);
    expect(avisos.lista()).toEqual([
      { id: 2, tipo: 'error', texto: 'Error del servidor.', ref: 'req-123' },
    ]);
    avisos.cerrar(2);
    expect(avisos.lista()).toEqual([]);
  });

  it('pinta los errores en un role="alert", con la referencia para soporte', async () => {
    const fixture = TestBed.createComponent(AvisosGlobales);
    const avisos = TestBed.inject(Avisos);
    avisos.error('Error del servidor.', 'req-123');
    avisos.info('Libro devuelto');
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[role=alert]')?.textContent).toContain('Ref. req-123');
    expect(el.querySelector('[role=status]')?.textContent).toContain('Libro devuelto');
    expect(el.querySelector('[role=status]')?.textContent).not.toContain('Error');
  });
});
```

En los tests de *routes*, `NotificacionesWs` se sustituye por `{ mensajes$: NEVER }`, para no abrir un WebSocket de verdad en jsdom. La sesión se inicia con un *helper* que no pasa por la API:

```ts
// testing/sesion.ts
import { TestBed } from '@angular/core/testing';
import { Usuario } from '../core/api/tipos';
import { AuthStore } from '../core/auth/auth-store';

export const USUARIO_DE_PRUEBA: Usuario = {
  id: 1,
  email: 'ana@example.com',
  nombre: 'Ana',
  apellidos: '',
  fecha_alta: '2026-01-01T00:00:00Z',
  es_personal: false,
  permisos: [],
};

/** Sesión iniciada sin pasar por la API (para tests de componentes y rutas). */
export function iniciarSesionDePrueba(permisos: string[] = [], esPersonal = false): void {
  TestBed.inject(AuthStore).establecerSesion('token-de-prueba', {
    ...USUARIO_DE_PRUEBA,
    permisos,
    es_personal: esPersonal,
  });
}
```

Los specs del catálogo y del detalle responden con `responder(http, '/api/v1/libros/', …)` (módulo 50), que ahora compara la URL **sin** *query params* y devuelve la *request* para comprobarlos (`peticion.params.toString()` → `'search=dune&page=1&page_size=2'`). El del catálogo comprueba también el *debounce*: cuatro teclas cambian la URL cuatro veces, pero hasta que pasan los 300 ms no hay ninguna *request* (`http.match(...)` vacío), y después solo una, con `search=dune`. Y uno nuevo: con `?disponibles=0` no se envía `disponible`.

```bash
ng test --watch=false     # 32 archivos, 112 tests
```

**Comprobación *end-to-end*** con Playwright, contra Django de verdad (25.000 libros del `seed`):

```python
# scripts/comprobar-http.py
"""Comprobación de extremo a extremo del módulo 51. Requiere Django en :8000 (con datos de `seed` y el usuario biblio@example.com), el S3 local (RustFS, o uno simulado) y `ng serve`."""
import json, subprocess, urllib.request
from playwright.sync_api import sync_playwright

API = "http://localhost:8000/api/v1"
def api(metodo, ruta, token=None, datos=None):
    req = urllib.request.Request(API + ruta, method=metodo, data=json.dumps(datos).encode() if datos else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req) as r:
        cuerpo = r.read()
        return json.loads(cuerpo) if cuerpo else None

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(accept_downloads=True); pg = ctx.new_page()
    peticiones = []
    pg.on("request", lambda r: "/api/" in r.url and peticiones.append(f"{r.method} {r.url.split('/api/v1')[1].split('?')[0]}"))
    pg.on("pageerror", lambda e: print("  ⚠ error en la página:", e))

    pg.goto("http://localhost:4200/catalogo"); pg.wait_for_selector("input[name=email]")
    print("1. Sin sesión →", pg.url.replace("http://localhost:4200", ""))

    pg.fill("input[name=email]", "biblio@example.com"); pg.fill("input[name=password]", "mala")
    pg.click("button[type=submit]"); pg.wait_for_selector("[role=alert]")
    print("2. Contraseña mala →", pg.inner_text("[role=alert]"))

    pg.fill("input[name=password]", "clave-segura-123"); pg.click("button[type=submit]")
    pg.wait_for_selector("app-libro-card")
    print("3. Login →", pg.url.replace("http://localhost:4200", ""), "|", pg.inner_text(".contador"), "|", pg.locator("app-libro-card").count(), "tarjetas |", pg.inner_text(".usuario"))

    primera = max(pg.inner_text("app-libro-card h3").split(), key=len)
    pg.fill("input[type=search]", primera); pg.wait_for_timeout(800)
    print(f"4. Buscar '{primera}' →", pg.url.replace("http://localhost:4200", ""), "|", pg.inner_text(".contador"))

    peticiones.clear()
    pg.reload(); pg.wait_for_selector("app-libro-card")
    print("5. Recargar →", pg.url.replace("http://localhost:4200", ""), "| peticiones:", peticiones[:3])

    # access caducado (simulado): ponemos un token inválido y forzamos una petición
    pg.evaluate("""() => { const a = ng.getComponent(document.querySelector('app-layout-privado')).auth;
                           a.establecerSesion('token-caducado', a.usuario()); }""")
    peticiones.clear()
    pg.click("app-paginador button:has-text('Siguiente')"); pg.wait_for_timeout(1000)
    print("6. Access caducado →", peticiones, "| sigue en", pg.url.replace("http://localhost:4200", ""))

    pg.click("app-libro-card h3 a"); pg.wait_for_selector("app-detalle-libro h1")
    print("7. Detalle →", pg.inner_text("app-detalle-libro h1"), "|", pg.title())
    progresos = []
    pg.expose_function("anotar", lambda v: progresos.append(v))
    pg.evaluate("""() => new MutationObserver(() => { const p = document.querySelector('app-subir-portada progress');
                     if (p) anotar(p.value); }).observe(document.body, {subtree: true, childList: true, attributes: true})""")
    pg.set_input_files("app-subir-portada input[type=file]", "/tmp/portada.png")
    pg.wait_for_selector("img.portada, app-subir-portada [role=alert]")
    if pg.locator("app-subir-portada [role=alert]").count(): print("  ⚠", pg.inner_text("app-subir-portada [role=alert]"))
    print("8. Portada subida →", pg.get_attribute("img.portada", "src"), "| progreso visto:", sorted(set(progresos))[:6])

    pg.click("a:has-text('Administración')"); pg.wait_for_selector("#exportar-prestamos")
    with pg.expect_download() as d:
        pg.click("#exportar-prestamos")
    ruta = d.value.path()
    print("9. CSV →", d.value.suggested_filename, "|", open(ruta).readline().strip(), "|", sum(1 for _ in open(ruta)), "líneas")

    token = api("POST", "/auth/login/", datos={"email": "biblio@example.com", "password": "clave-segura-123"})["access"]
    activo = next(x for x in api("GET", "/prestamos/?estado=activo", token)["results"])
    api("POST", f"/prestamos/{activo['id']}/devolver/", token)
    pg.wait_for_selector(".aviso--info", timeout=5000)
    print("10. WebSocket →", pg.inner_text(".aviso--info").replace("×", "").strip())

    pg.click("button:has-text('Salir')"); pg.wait_for_selector("input[name=email]")
    pg.goto("http://localhost:4200/catalogo"); pg.wait_for_selector("input[name=email]")
    print("11. Salir y recargar →", pg.url.replace("http://localhost:4200", ""))
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Sin sesión → /login?next=%2Fcatalogo
> 2. Contraseña mala → Email o contraseña incorrectos.
> 3. Login → /catalogo | 25000 libros | 12 tarjetas | Berta
> 4. Buscar 'comisión' → /catalogo?search=comisi%C3%B3n | 97 libros
> 5. Recargar → /catalogo?search=comisi%C3%B3n | peticiones: ['POST /auth/refresh/', 'GET /auth/me/', 'POST /notificaciones/ws-ticket/']
> 6. Access caducado → ['GET /libros/', 'POST /auth/refresh/', 'GET /libros/'] | sigue en /catalogo?search=comisi%C3%B3n&page=2
> 7. Detalle → Comisión aspecto mujer pie | Comisión aspecto mujer pie · Biblioteca
> 8. Portada subida → http://localhost:9000/biblioteca/portadas/9781317972082/….png?X-Amz-Algorithm=…&X-Amz-Expires=300…
> 9. CSV → prestamos.csv | id;libro;socio;inicio;estado | 50001 líneas
> 10. WebSocket → Devuelto «Mantener situación otras siquiera» (E-15626-0)
> 11. Salir y recargar → /login?next=%2Fcatalogo
> ```
>
> El 5 demuestra que `provideAppInitializer` restaura la sesión con la cookie **antes** de que el *guard* decida. El 6 demuestra que un 401 se traduce en **un** *refresh* y en el *retry* de la *request*. La barra de progreso de la subida, en local, pasa de 0 a 100 de golpe; con una red lenta (DevTools → *Network* → *Slow 4G*) verás los pasos intermedios.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué cambia en `HttpClient` en Angular 22 respecto a versiones anteriores (`fetch`, provisión por defecto)?
2. ¿Cuándo usarías `httpResource` y cuándo `HttpClient` directamente?
3. ¿Cómo evitarías que varias *requests* con 401 simultáneas lancen varios *refresh*? ¿Y si están en dos pestañas distintas?
4. ¿En qué orden recorren los *interceptors* la *request* y la *response*?
5. ¿Para qué sirve `HttpContext`?
6. ¿Cómo subirías un archivo mostrando el progreso? ¿Qué limitación tiene `fetch`?
7. ¿Por qué usar un *proxy* en desarrollo en vez de CORS?
8. ¿Cómo autenticarías un WebSocket sin poner el JWT en la URL?
9. ¿Qué hace tu app con un error de JavaScript que nadie captura? ¿Cómo lo relacionas con los *logs* del *backend*?
10. ¿Qué cambia para poder reintentar un `POST` automáticamente?
