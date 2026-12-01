# 58 · SSR, SSG e *hydration*

> **Objetivo:** entender cuándo renderizar en el servidor y cuándo no: **SSR** (en cada *request*), **SSG/*prerender*** (*Static Site Generation*, en el *build*) y CSR (*Client-Side Rendering*, en el navegador), configurados **por ruta**; la ***hydration*** (*incremental hydration* por defecto en Angular 22); escribir código que funcione en ambos entornos (`PLATFORM_ID`, `afterNextRender`); transferir datos sin repetir *requests*; SEO con `Title`/`Meta`; y *cookies*/*authentication* en el servidor.
>
> **Documentación oficial:** [SSR y prerendering](https://angular.dev/guide/ssr) · [Hybrid rendering (modos por ruta)](https://angular.dev/guide/hybrid-rendering) · [Hydration](https://angular.dev/guide/hydration) · [Incremental hydration](https://angular.dev/guide/incremental-hydration) · [Prerendering](https://angular.dev/guide/prerendering)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *server-side rendering*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Gastos tiene una página pública de precios. Mandas el enlace por WhatsApp y pasan tres cosas:

1. **La vista previa del enlace sale vacía.** WhatsApp (y Google) piden la página y reciben esto: `<app-root></app-root>`. El contenido lo pinta el JavaScript **después**, en el navegador, y ellos no lo ejecutan (o no esperan a que termine).
2. **En un móvil lento, pantalla en blanco** hasta que se descarga el JavaScript, arranca Angular y llega la *response* de la API.
3. Si arreglas lo anterior pintando la página en un servidor, aparecen problemas nuevos: **tu código se ejecuta en Node**, donde no hay `window` ni `localStorage`; y los datos que el servidor ya pidió **se vuelven a pedir** en el navegador.

Hasta ahora todo el curso ha sido ***client-side rendering* (CSR)**: el servidor manda un HTML vacío y el navegador lo pinta todo. Este módulo trae las otras dos opciones: ***server-side rendering* (SSR)**, el HTML se genera en un servidor Node **en cada *request***, y ***static site generation* (SSG)** o ***prerendering***, el HTML se genera **una vez, en el *build***. Y las piezas para que funcionen: ***hydration*** para que ese HTML cobre vida, el ***transfer cache*** para no repetir *requests* y `isPlatformBrowser`/`afterNextRender` para el código que solo puede correr en el navegador.

### La idea en una imagen: quién genera el HTML

![CSR, SSR y SSG: quién genera el HTML y cuándo ve algo el usuario](img/58-modos.svg)

- Con **CSR**, el usuario no ve nada hasta que el JS ha bajado, ha pedido los datos y ha pintado. Pero cuando ve algo, ya funciona.
- Con **SSR** y **SSG**, el usuario **ve el contenido antes** (y Google y WhatsApp también), pero **aún no responde**: falta descargar el JS y hacer la *hydration*.
- **SSG** es el más rápido (el HTML ya existe, es un archivo estático), pero solo sirve si la página es **igual para todos** y no cambia a cada momento.
- En Angular se elige **por ruta** (`RenderMode.Client`, `Server` o `Prerender` en `app.routes.server.ts`): la portada en SSG, el catálogo público en SSR y la zona privada en CSR, en la misma app.

| | CSR | SSR | SSG (*prerender*) |
|---|---|---|---|
| Es como… | Un mueble de IKEA: te llega la caja y lo montas en casa | Un restaurante: te cocinan el plato cuando lo pides | Un *tupper* preparado el domingo: igual para todos, listo al instante |
| HTML generado | En el navegador | En Node, en cada *request* | En `ng build`, una vez |
| SEO y vistas previas | Malos | Buenos | Buenos |
| Necesita servidor Node | No | **Sí** | No |
| Datos por usuario o en tiempo real | Sí | Sí (con cuidado con las *cookies*) | No |

**La *hydration*** es el paso que convierte el HTML del servidor en una app: Angular descarga su JS, **reutiliza el DOM que ya está pintado** (no lo borra ni lo repinta) y engancha los *events*. Con la ***incremental hydration*** (por defecto en Angular 22), los bloques `@defer (hydrate on …)` se quedan como HTML hasta que hacen falta.

![SSR paso a paso: request, HTML con datos, hydration y transfer cache](img/58-hidratacion.svg)

### Pruébalo: la misma página, en SSR y en CSR

> 📁 **Dónde:** en una copia de la app de laboratorio, para que `angular-lab` siga sin SSR: `cp -r ~/cursos/labs/angular-lab ~/cursos/labs/58-ssr && cd ~/cursos/labs/58-ssr`. Dentro, el proyecto se sigue llamando `angular-lab` (de ahí `dist/angular-lab/`). Los dos archivos de abajo van en `src/app/`: `app.ts` sustituye al que hay y `app.routes.server.ts` lo ha creado `ng add` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

En la copia, `ng add @angular/ssr` crea `app.routes.server.ts`, `server.ts` y añade `provideClientHydration()`. En `angular.json`, en `projects.angular-lab.architect.build.options`, `ng add` ha dejado `"security": { "allowedHosts": [] }`: cámbialo a `["localhost"]` (§2: sin eso, el servidor rechaza la *request* con `Header "host" ... is not allowed`), y deja estos dos archivos:

```ts
// app.ts: una página pública sencilla
import { Component, signal } from '@angular/core';

@Component({
  selector: 'app-root',
  template: `
    <h1>Gastos · Precios</h1>
    <ul>
      @for (p of planes(); track p.nombre) {
        <li>{{ p.nombre }}: {{ p.precio }} €/mes</li>
      }
    </ul>
  `,
})
export class App {
  planes = signal([
    { nombre: 'Personal', precio: 0 },
    { nombre: 'Hogar', precio: 3 },
  ]);
}
```

```ts
// app.routes.server.ts: cómo se renderiza cada ruta
import { RenderMode, ServerRoute } from '@angular/ssr';

export const serverRoutes: ServerRoute[] = [
  { path: '**', renderMode: RenderMode.Server }, // SSR: HTML generado en cada request
];
```

```bash
npx ng build
PORT=4000 node dist/angular-lab/server/server.mjs &
curl -s localhost:4000/ | grep -o '<app-root.*</app-root>'
```

```text
<app-root ng-version="22.2.3" ngh="0" ng-server-context="ssr"><h1>Gastos · Precios</h1><ul><li>Personal: 0 €/mes</li><li>Hogar: 3 €/mes</li><!----></ul></app-root>
```

Detén el servidor con `kill %1` (tiene cargado en memoria el *build* anterior y ocupa el puerto 4000), cambia `RenderMode.Server` por `RenderMode.Client`, vuelve a compilar y a arrancar:

```text
<app-root></app-root>
```

Y ahora rompe el SSR a propósito: vuelve a `Server`, añade a la clase `App` un campo que lea el tema guardado y repite `kill %1`, `npx ng build` y el arranque.

```ts
tema = localStorage.getItem('tema') ?? 'claro';
```

```text
$ curl -s -o /dev/null -w "%{http_code}\n" localhost:4000/
500
ERROR ReferenceError: localStorage is not defined
```

La solución: `tema = isPlatformBrowser(inject(PLATFORM_ID)) ? (localStorage.getItem('tema') ?? 'claro') : 'claro';`, con `import { isPlatformBrowser } from '@angular/common';` y `inject` y `PLATFORM_ID` añadidos al *import* de `@angular/core`. Compila, arranca de nuevo y vuelve a responder `200`.

Lo que tienes que ver:

- **Con SSR, el HTML ya trae el contenido**: es lo que ven Google, WhatsApp y el usuario antes de que llegue el JS. `ngh` son las marcas que usará la *hydration* para reutilizar ese DOM.
- **Una palabra decide el modo de cada ruta.** El *component* no cambia.
- **El *component* se ejecuta también en Node.** Todo lo que sea del navegador (`localStorage`, `window`, `document.querySelector`…) rompe la *request* con un 500. Y con `RenderMode.Prerender` rompería el `ng build`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `app.routes.server.ts` (`RenderMode`) | Elegir CSR, SSR o SSG **por ruta** | Todo en un modo: SSR también en la zona privada, sin ninguna ventaja |
| `provideClientHydration()` | Reutilizar el DOM del servidor | Angular borra el HTML y lo repinta: parpadeo y trabajo doble |
| *Transfer cache* (incluido en `provideClientHydration`) | Las *responses* GET del servidor viajan en el HTML (`ng-state`) | Cada dato se pide dos veces: en Node y en el navegador |
| `isPlatformBrowser` / `afterNextRender` | Código que solo puede correr en el navegador | `ReferenceError: localStorage is not defined`, 500 |
| `allowedHosts` | Que un `Host` falso no dirija las *requests* del servidor (SSRF) | El servidor rechaza tus propias *requests* (lista vacía) o queda expuesto |
| `@defer (hydrate on …)` | Hidratar solo cuando hace falta | Todo el JS se descarga y se hidrata al arrancar |
| `Title` / `Meta` | `<title>` y `og:` por página | Vistas previas genéricas en redes y buscadores |

### Dónde lo verás en Gastos

- **En ningún sitio, y es una decisión.** Gastos es privada: todo está tras el *login*, cada pantalla es distinta para cada usuario y no necesita SEO. Va en **CSR**, y Caddy la sirve como archivos estáticos, sin proceso Node (módulo 83).
- **Pero su código está preparado:** `grafico.ts` (módulo 81) crea el gráfico de Chart.js dentro de `afterNextRender`, que solo corre en el navegador. Es el hábito que pide el SSR.
- **La práctica de este módulo** se hace en la biblioteca: un catálogo público (`/explorar`) que **sí** debe indexarse, en SSR, con la zona privada en CSR.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Una tienda online: portada, ficha de producto (precio y stock cambian cada hora) y carrito. ¿Qué modo para cada una?</summary>

Portada: SSG (igual para todos). Ficha: SSR (debe indexarse y los datos cambian; o SSG con *fallback* a SSR para los productos no generados). Carrito: CSR (es de cada usuario y no se indexa).
</details>

<details>
<summary>2. Con SSR, el usuario ve la página pero los botones no hacen nada durante un segundo. ¿Qué está pasando?</summary>

El HTML ya está pintado, pero la *hydration* aún no ha terminado: falta descargar el JS y enganchar los *events*. Angular guarda esos clics (*event replay*) y los reproduce al terminar.
</details>

<details>
<summary>3. En el <i>Network</i> del navegador ves que <code>/api/libros/</code> se pide al cargar, aunque el HTML ya traía los libros. ¿Por dónde empiezas?</summary>

Por el *transfer cache*: ¿la *request* se hizo con `HttpClient` (no con `fetch`)? ¿Es un GET? ¿Lleva `Authorization` o *cookies* (esas no se guardan)? ¿Algún *interceptor* cambia la URL en el servidor? Entonces la clave no coincide (§5).
</details>

<details>
<summary>4. ¿Por qué la <i>hydration</i> falla con una tabla sin <code>&lt;tbody&gt;</code>?</summary>

Porque el navegador "corrige" el HTML al leerlo y añade el `<tbody>`. Angular esperaba encontrar el DOM que generó en el servidor (`<tr>` dentro de `<table>`), encuentra otro y no puede reutilizarlo: `NG0500`.
</details>

> **Ahora sí, el detalle.** Los tres modos (§1), añadir SSR y configurar las rutas (§2), la *hydration* y sus errores (§3), código que funciona en los dos entornos (§4), el *transfer cache* y la trampa del *interceptor* (§5), SEO (§6), autenticación y *cookies* con SSR (§7) y el *deployment* (§8).

---

## 1. Tres formas de renderizar

| Modo | Dónde se genera el HTML | A favor | En contra |
|---|---|---|---|
| **CSR** (*client-side*) | En el navegador (lo que hemos hecho hasta ahora) | Simple, cualquier *hosting* estático | Pantalla en blanco hasta que carga el JS; SEO peor |
| **SSG** / *prerender* | En el ***build***, una vez por ruta | HTML instantáneo, se sirve como estático, SEO perfecto | Solo para contenido que no cambia por usuario ni a cada momento |
| **SSR** | En el **servidor**, en cada *request* | HTML con datos frescos, SEO, mejor LCP | Necesita un servidor Node; más complejidad y coste |

¿Y nuestra app de gastos? Es una aplicación **privada** tras el login: no necesita SEO y cada pantalla es distinta por usuario. **CSR es lo correcto** para la parte privada. SSG tendría sentido para las páginas públicas (portada, precios, ayuda), y SSR para un catálogo público que deba indexarse (en la biblioteca, un catálogo público nuevo, `/explorar`: el de `/catalogo` es privado desde el módulo 50). En Angular puedes **mezclar modos por ruta**.

## 2. Añadir SSR a un proyecto

```bash
ng add @angular/ssr          # o ng new frontend --ssr
```

Archivos que crea (el de rutas, ya adaptado a lo que queremos; `ng add` lo deja con una sola ruta `**`):

```ts
// app.routes.server.ts: modo de renderizado POR RUTA
import { PrerenderFallback, RenderMode, ServerRoute } from '@angular/ssr';

const API_INTERNA = process.env['API_INTERNA'] ?? 'http://localhost:8000';   // Django, visto desde el build

export const serverRoutes: ServerRoute[] = [
  { path: '', renderMode: RenderMode.Prerender },                         // portada: SSG
  { path: 'ayuda', renderMode: RenderMode.Prerender },
  { path: 'explorar', renderMode: RenderMode.Server },                     // SSR: datos frescos e indexables
  {
    path: 'explorar/:id',
    renderMode: RenderMode.Prerender,
    async getPrerenderParams() {                                           // qué ids generar en el build
      const r = await fetch(`${API_INTERNA}/api/v1/libros/?page_size=5`).then((x) => x.json());
      return r.results.map((l: { id: number }) => ({ id: String(l.id) }));
    },
    fallback: PrerenderFallback.Server,                                    // los no generados: SSR
  },
  { path: '**', renderMode: RenderMode.Client },                           // resto (zona privada): CSR
];
```

- Cada `path` es una ruta de `app.routes.ts` (o un comodín); se usa la primera que encaja, y `**` al final recoge el resto.
- `getPrerenderParams` devuelve, para una ruta con parámetros, los valores que se generan en el *build*: `[{ id: '1' }, { id: '2' }]` → `/explorar/1` y `/explorar/2`.
- `fallback` decide qué pasa con un id que no se generó: `Server` (SSR al vuelo), `Client` (CSR) o `None` (404).

> ⚠️ `Prerender` se ejecuta **en `ng build`**: `getPrerenderParams` y las *requests* de esas páginas se hacen en ese momento. La API tiene que estar arrancada y ser accesible desde la máquina que compila (también en la CI); si no, el *build* falla con `fetch failed`, un error que no parece de Angular.

```ts
// app.config.server.ts
const serverConfig: ApplicationConfig = {
  providers: [provideServerRendering(withRoutes(serverRoutes))],
};
export const config = mergeApplicationConfig(appConfig, serverConfig);
```

```ts
// app.config.ts (navegador)
providers: [provideClientHydration(), ...]
```

```ts
// server.ts: un servidor Express con el motor de Angular
const angularApp = new AngularNodeAppEngine();
app.use(express.static(browserDistFolder, { maxAge: '1y', index: false }));
app.use((req, res, next) =>
  angularApp.handle(req).then((r) => (r ? writeResponseToNodeResponse(r, res) : next())).catch(next),
);
```

> 🔎 **Comprobado** al añadir SSR a la biblioteca (en una rama `ssr` del *frontend* que creas tú: no está en `code_base/1.biblioteca-practica/`). El código ya está preparado para ejecutarse también en Node: el `environment` no lee `location` (URLs relativas, módulo 45) y el *initializer* de la sesión solo actúa en el navegador (`isPlatformBrowser`, módulo 51). Queda **un** cambio que `ng add` no hace por ti, y una decisión:
>
> 1. **Lo público tiene que serlo también en Django.** Hasta ahora `GET /libros/` exige estar autenticado; el servidor de Node pide sin token y recibiría 401. En el *backend* (en otra rama que creas tú, por ejemplo `ssr-catalogo-publico`), `permission_classes = [SoloLectura | EsBibliotecario]` y la fila "anónimo" de la matriz de *permissions* pasa a `(200, 200, 401, 401, 401)` (listar, ver, crear, editar, borrar: la matriz del ejercicio 5 del módulo 36).
> 2. **`withXhr()` se queda** (no hay que tocar nada): en Node, Angular usa `xhr2`. La guía recomienda `withFetch()` con SSR, pero perderíamos el progreso de subida de portadas (módulo 51).

`ng build` genera `dist/frontend/browser` (*static files* y páginas prerenderizadas) y `dist/frontend/server` (el servidor). En producción se arranca `node dist/frontend/server/server.mjs` (detrás de nginx, módulo 65).

> 🔐 El `angular.json` generado incluye `"security": { "allowedHosts": [] }` (en `projects.<proyecto>.architect.build.options`): con SSR, el servidor resuelve URLs relativas usando la *header* `Host`, y un `Host` falsificado podría hacer que el servidor haga *requests* a donde no debe (*server-side request forgery*, SSRF). Añade ahí tus dominios reales (`["localhost", "biblioteca.example.com"]`). Comprobado: con `curl -H "Host: atacante.example" localhost:4000/explorar` la *response* es un **400**.

Para probar en local sin nginx, el `server.ts` de tu rama `ssr` añade un reenvío de `/api` y `/media` a Django activado con `PROXY_API=1` (en producción lo hace nginx, módulo 65):

```ts
// server.ts (solo pruebas locales)
const API_INTERNA = process.env['API_INTERNA'] ?? 'http://localhost:8000';
if (process.env['PROXY_API'] === '1') {
  app.use(['/api', '/media'], express.raw({ type: '*/*', limit: '10mb' }), async (req, res) => {
    const r = await fetch(API_INTERNA + req.originalUrl, {
      method: req.method,
      headers: req.headers as Record<string, string>,
      body: ['GET', 'HEAD'].includes(req.method) ? undefined : req.body,
      redirect: 'manual',
    });
    res.status(r.status);
    r.headers.forEach((v, k) => !['content-encoding', 'content-length'].includes(k) && res.setHeader(k, v));
    res.setHeader('set-cookie', r.headers.getSetCookie()); // la cookie de refresh
    res.send(Buffer.from(await r.arrayBuffer()));
  });
}
```

```bash
ng build && PORT=4000 PROXY_API=1 node dist/frontend/server/server.mjs
```

> ⚠️ Con este reenvío aparecen 404 en las fuentes si no hiciste el cambio del módulo 55: Angular las deja en `browser/media/` y `/media/` va a Django. `"outputPath": { "base": "dist/frontend", "media": "fuentes" }`.

## 3. *Hydration*

Con SSR/SSG, el navegador recibe HTML ya pintado. Después se descarga el JavaScript y Angular **hidrata** (*hydration*): reutiliza el DOM existente (en vez de borrarlo y repintarlo), engancha los *event listeners* y la app pasa a ser interactiva.

- `provideClientHydration()` la activa.
- ***Event replay***: los clics que el usuario hace antes de que termine la *hydration* se guardan y se reproducen después.
- ***Incremental hydration*** (por defecto en Angular 22; `withNoIncrementalHydration()` la desactiva): los bloques `@defer` con *triggers* `hydrate` se envían como HTML ya pintado pero su JavaScript **no se descarga ni se hidrata** hasta que hace falta:

```html
@defer (hydrate on viewport) {
  <app-comentarios [libroId]="id()" />          <!-- se ve desde el principio (HTML del servidor), interactivo al llegar a él -->
}
@defer (hydrate on interaction) {
  <app-filtros-avanzados />
}
@defer (hydrate never) {
  <app-pie-estatico />                           <!-- solo HTML, nunca se hidrata -->
}
```

| | En el HTML del servidor | En el navegador, primera carga | Al llegar navegando dentro de la app |
|---|---|---|---|
| `@defer (on viewport)` | El `@placeholder` (el servidor ignora los *triggers*) | Descarga y pinta el contenido al entrar en pantalla | Igual |
| `@defer (hydrate on viewport)` | **El contenido real** (se ve y se indexa) | Descarga el JS y lo hidrata al entrar en pantalla | No hay HTML que hidratar: los *triggers* `hydrate` no cuentan y se usan los normales |

Se combinan en el mismo bloque: `@defer (on viewport; hydrate on interaction)`. El *trigger* normal decide cuándo se pinta si se llega navegando; el `hydrate`, cuándo se hidrata el HTML del servidor.

Errores de *hydration* (`NG0500`…): el DOM del servidor no coincide con el que espera el cliente. Causas típicas: HTML que el navegador "corrige" al leerlo (una tabla sin `<tbody>`: el navegador lo añade y Angular esperaba el `<tr>`), código que pinta cosas distintas en servidor y navegador (fechas con `Date.now()`, `Math.random()`), o librerías que manipulan el DOM directamente. Si un *component* concreto no puede hidratarse, `host: { ngSkipHydration: 'true' }`.

```text
NG0500: During hydration Angular expected <tr> but found <tbody>.
Angular expected this DOM:            Actual DOM is:
<table>                               <table>
  <tr>…</tr>  <-- AT THIS LOCATION      <tbody>…</tbody>  <-- AT THIS LOCATION
```

> 🔎 **Comprobado:** el ejemplo clásico de "un `<div>` dentro de un `<p>`" ya **no llega** a la *hydration*: el compilador de Angular lo rechaza al compilar (`NG5002: Unexpected closing tag "p"`). Y un `@if (esNavegador)` que pinta algo solo en el cliente tampoco da error: los bloques de *control flow* se recrean al hidratar. El caso que sí lo provoca es la tabla sin `<tbody>` (o una librería que toca el DOM antes de hidratar).

## 4. Código que funciona en servidor y navegador

En el servidor **no hay** `window`, `document` real, `localStorage`, `navigator`, `IntersectionObserver`…

```ts
// ✅ lo que toca el DOM, después del render (solo se ejecuta en el navegador)
constructor() {
  afterNextRender(() => {
    this.chart = new Chart(this.lienzo().nativeElement, config);
  });
}

// ✅ si necesitas distinguir el entorno
private readonly esNavegador = isPlatformBrowser(inject(PLATFORM_ID));

leerPreferencia() {
  return this.esNavegador ? localStorage.getItem('tema') : null;
}

// ✅ DOCUMENT inyectado funciona en ambos (en el servidor es un DOM simulado)
private readonly document = inject(DOCUMENT);
```

- Mejor que `isPlatformBrowser` por todas partes: abstracciones con implementaciones distintas (el `Almacenamiento` del módulo 45 con `AlmacenamientoMemoria` en el servidor).
- `setInterval` o WebSockets en el servidor mantienen viva la renderización: ábrelos solo en el navegador (`afterNextRender`).
- El servidor espera a que la app esté "estable" (sin *requests* HTTP ni tareas pendientes, `PendingTasks`) antes de enviar el HTML.

## 5. No repetir las *requests*: *transfer cache*

Si el servidor ya pidió `/api/v1/libros/7/` para pintar el HTML, el navegador no debería pedirlo otra vez al hidratar. `provideClientHydration()` incluye el ***HTTP transfer cache***: las *responses* GET (y HEAD) hechas con `HttpClient` durante el SSR se incrustan en el HTML y se reutilizan en el navegador. También funciona con `httpResource`.

```ts
// no hace falta configurarlo; las opciones, por si acaso: includePostRequests para POST que solo leen,
// includeHeaders para conservar cabeceras de la response (por defecto, ninguna), filter para excluir URLs
provideClientHydration(withHttpTransferCacheOptions({ includePostRequests: false, includeHeaders: ['ETag'] }))
```

### Las URLs en el servidor (y la trampa del *interceptor*)

En el navegador, `/api/v1/libros/` es relativa a la página. En Node, Angular la resuelve contra la URL de la *request* (`http://localhost:4000/api/…`), pero queremos ir **directos a Django** (`http://backend:8000` dentro de Docker), sin pasar otra vez por nginx.

La solución "obvia" es un *interceptor* que, en el servidor, anteponga la URL interna. **Comprobado: funciona, pero rompe el *transfer cache*.** Los *interceptors* de `withInterceptors` se ejecutan **antes** que el del *transfer cache*, así que el servidor guarda la *response* con la clave `http://localhost:8000/api/v1/libros/?page=1…` y el navegador la busca con `/api/v1/libros/?page=1…`. No coinciden: el HTML llega con los datos en `ng-state`… y el navegador repite la *request* igualmente.

La URL hay que cambiarla **debajo** de la cadena de *interceptors*, en el `HttpBackend`, y solo en el servidor:

```ts
// core/http/url-servidor.ts
export const API_INTERNA = new InjectionToken<string>('API_INTERNA');

@Injectable()
export class BackendServidor implements HttpBackend {
  private readonly real = inject(HttpXhrBackend);
  private readonly base = inject(API_INTERNA);

  handle(req: HttpRequest<unknown>): Observable<HttpEvent<unknown>> {
    const url = new URL(req.url, 'http://relativa'); // Angular ya la hizo absoluta con el origen de la página
    if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) {
      return this.real.handle(req.clone({ url: this.base + url.pathname + url.search }));
    }
    return this.real.handle(req);
  }
}
```

```ts
// app.config.server.ts
providers: [
  provideServerRendering(withRoutes(serverRoutes)),
  { provide: API_INTERNA, useValue: process.env['API_INTERNA'] ?? 'http://localhost:8000' },
  { provide: HttpBackend, useClass: BackendServidor }, // sustituye al de provideHttpClient, solo en Node
],
```

Comprobado con Playwright: al hidratar `/explorar`, el navegador **no** vuelve a pedir `/libros/?page=1&page_size=20` (solo el `POST /auth/refresh/`, que no es GET y no se cachea).

> `HTTP_TRANSFER_CACHE_ORIGIN_MAP` es para otro caso: cuando el navegador usa una URL **absoluta** pública (`https://api.example.com`) y el servidor otra absoluta interna. No sirve para convertir en relativa una URL absoluta.

## 6. SEO

```ts
@Component({ ... })
export default class DetalleLibro {
  private readonly title = inject(Title);
  private readonly meta = inject(Meta);
  readonly libro = httpResource<Libro>(() => `/api/v1/libros/${this.id()}/`);

  constructor() {
    effect(() => {
      if (!this.libro.hasValue()) return;
      const l = this.libro.value();
      this.title.setTitle(`${l.titulo} · Biblioteca`);
      this.meta.updateTag({ name: 'description', content: l.sinopsis.slice(0, 155) });
      this.meta.updateTag({ property: 'og:title', content: l.titulo });
      this.meta.updateTag({ property: 'og:image', content: l.portada_url ?? '' });
    });
  }
}
```

Con SSR/SSG, estas etiquetas están **en el HTML** que reciben los buscadores y las redes sociales (previsualización de enlaces). Añade también `<link rel="canonical">`, un `sitemap.xml` (generado desde la API) y `robots.txt` (en `public/`).

## 7. *Authentication* y *cookies* en SSR

Con SSR, la *request* la hace **el servidor de Node**, no el navegador: las *cookies* del usuario no viajan solas a la API. Para páginas privadas con SSR habría que reenviar la *session cookie* desde la *request* original:

```ts
import { inject, REQUEST } from '@angular/core';

export const reenviarCookiesInterceptor: HttpInterceptorFn = (req, next) => {
  const peticionOriginal = inject(REQUEST, { optional: true });           // solo existe en el servidor
  const cookie = peticionOriginal?.headers.get('cookie');
  return next(cookie && req.url.startsWith('/api/') ? req.clone({ setHeaders: { cookie } }) : req);
};
```

Ojo: el *transfer cache* **no guarda** *requests* con *headers* `Authorization` o `Cookie` (ni las que tienen `withCredentials`), para no incrustar en el HTML datos de un usuario. Con nuestro esquema (*access token* en memoria del navegador), el servidor **no** tiene el token: otra razón para dejar la zona privada en **CSR** (`RenderMode.Client`) y usar SSR/SSG solo en lo público.

## 8. *Deployment*

| Modo | Cómo se sirve |
|---|---|
| Solo CSR o todo SSG (`outputMode: "static"`) | Archivos estáticos (nginx, un *bucket*, Cloudflare Pages): lo más barato |
| Con SSR (`outputMode: "server"`) | Proceso Node (`server.mjs`) detrás de nginx, o plataformas que lo soportan (Firebase App Hosting, Netlify, Vercel) |

En el despliegue (módulos 67-68) y en el proyecto final (83) servimos el *frontend* como **estático** con nginx/Caddy junto a la API: sin proceso Node adicional.

---

## ❌ Errores típicos

- Activar SSR "porque sí" en una app privada (más complejidad, ninguna ventaja).
- Usar `window`, `localStorage` o `document.querySelector` en el constructor o en *services* (rompe en el servidor).
- Pintar valores aleatorios o la hora actual en el servidor (errores de *hydration*).
- HTML inválido en *templates*.
- No configurar `allowedHosts`.
- *Requests* duplicadas al hidratar (sin *transfer cache*, o con `fetch` directo en vez de `HttpClient`).
- Reescribir la URL de la API con un *interceptor*: el *transfer cache* deja de encontrar las *responses*.
- Dejar `location`, `localStorage` o `window` en `environment.ts` o en el código de arranque.
- Pensar que los 401 de `/auth/refresh/` de un visitante anónimo o el error del WebSocket `wss://localhost:4000` (en local, sin TLS) son fallos del SSR: también salen en CSR.

---

## 🏋️ Ejercicio

1. Crea una rama del *frontend* (por ejemplo `ssr`) y ejecuta en ella `ng add @angular/ssr`.
2. Crea las rutas públicas `/` (portada), `/ayuda`, `/explorar` y `/explorar/:id`. Configura: portada y ayuda con `Prerender`, `/explorar` con `Server`, `/explorar/:id` con `Prerender` + `getPrerenderParams` para los destacados y `fallback` a servidor, y todo lo demás (la zona privada) `Client`.
3. Comprueba con "ver código fuente" que `/explorar` llega con HTML y datos, y en *Network* que no se repite la *request* al hidratar.
4. Añade `Title`/`Meta` al detalle del libro y comprueba la previsualización con un depurador de Open Graph.
5. Usa `@defer (hydrate on viewport)` en la sección de reseñas.
6. Provoca un error de *hydration* y lee el mensaje. Prueba primero con un `<div>` dentro de un `<p>` (¿qué pasa?) y después con una tabla sin `<tbody>`.
<details>
<summary>Solución</summary>

En una rama `ssr` del *frontend* y otra `ssr-catalogo-publico` del *backend* (el catálogo pasa a ser legible sin sesión, §2), que creas tú: estas ramas no están en `code_base/1.biblioteca-practica/`, y el código de referencia es el de esta solución. La zona privada (`/catalogo`, `/prestamos`, `/admin`…) **no cambia**: sigue en CSR. Lo público vive en rutas nuevas: `/` (portada), `/ayuda`, `/explorar` y `/explorar/:id`.

**1-2. `ng add @angular/ssr` y modos por ruta.** El cambio de *permission* en Django (§2) más las rutas:

```ts
// app.routes.server.ts
import { PrerenderFallback, RenderMode, ServerRoute } from '@angular/ssr';

const API_INTERNA = process.env['API_INTERNA'] ?? 'http://localhost:8000';

/** Módulo 58: cómo se renderiza CADA ruta. Lo privado (tras el login) sigue en el navegador. */
export const serverRoutes: ServerRoute[] = [
  { path: '', renderMode: RenderMode.Prerender }, // portada: SSG
  { path: 'ayuda', renderMode: RenderMode.Prerender },
  { path: 'explorar', renderMode: RenderMode.Server }, // SSR: datos frescos e indexables
  {
    path: 'explorar/:id',
    renderMode: RenderMode.Prerender,
    async getPrerenderParams() {
      // qué ids generar en el BUILD (aquí, los 5 primeros; en la vida real, los destacados)
      const r = await fetch(`${API_INTERNA}/api/v1/libros/?page_size=5`).then((x) => x.json());
      return r.results.map((l: { id: number }) => ({ id: String(l.id) }));
    },
    fallback: PrerenderFallback.Server, // los no generados: SSR en cada petición
  },
  { path: '**', renderMode: RenderMode.Client }, // zona privada: CSR, como hasta ahora
];
```

```ts
// app.config.server.ts
import { HttpBackend } from '@angular/common/http';
import { ApplicationConfig, mergeApplicationConfig } from '@angular/core';
import { provideServerRendering, withRoutes } from '@angular/ssr';
import { appConfig } from './app.config';
import { serverRoutes } from './app.routes.server';
import { API_INTERNA, BackendServidor } from './core/http/url-servidor';

const serverConfig: ApplicationConfig = {
  providers: [
    provideServerRendering(withRoutes(serverRoutes)),
    // desde Node, la API está en otra URL (en Docker, http://backend:8000)
    { provide: API_INTERNA, useValue: process.env['API_INTERNA'] ?? 'http://localhost:8000' },
    // va el último: sustituye al HttpBackend de provideHttpClient solo en el servidor
    { provide: HttpBackend, useClass: BackendServidor },
  ],
};

export const config = mergeApplicationConfig(appConfig, serverConfig);
```

En `app.routes.ts`, la ruta `''` ya no redirige a `/catalogo`: carga la portada.

**3. Catálogo con datos en el HTML y sin *request* repetida.** El *component* usa el mismo `librosResource` del módulo 51; no sabe nada del servidor:

```ts
// features/publico/pages/explorar/explorar.ts
import { Component, computed, inject, input, numberAttribute } from '@angular/core';
import { RouterLink } from '@angular/router';
import { CatalogoApi } from '../../../catalogo/services/catalogo-api';

/** Catálogo público: SSR (datos frescos e indexables por los buscadores). */
@Component({
  selector: 'app-explorar',
  imports: [RouterLink],
  templateUrl: './explorar.html',
})
export default class Explorar {
  readonly page = input(1, { transform: (v: unknown) => numberAttribute(v, 1) });
  protected readonly libros = inject(CatalogoApi).librosResource(
    computed(() => ({ page: this.page(), page_size: 20 })),
  );
}
```

```html
<!-- features/publico/pages/explorar/explorar.html -->
<main class="mx-auto max-w-4xl p-8">
  <h1 class="text-2xl font-bold">Catálogo</h1>
  @if (libros.hasValue()) {
    <p class="contador">{{ libros.value().count }} libros</p>
    <ul class="libros">
      @for (l of libros.value().results; track l.id) {
        <li>
          <a [routerLink]="['/explorar', l.id]">{{ l.titulo }}</a> — {{ l.autores.join(', ') }}
        </li>
      }
    </ul>
    <a [routerLink]="[]" [queryParams]="{ page: page() + 1 }">Siguiente página</a>
  } @else if (libros.error()) {
    <p role="alert">No se pudo cargar el catálogo.</p>
  }
</main>
```

La clave para que la *request* no se repita es el `BackendServidor` del §5 (y no un *interceptor*):

```ts
// core/http/url-servidor.ts
import { HttpBackend, HttpEvent, HttpRequest, HttpXhrBackend } from '@angular/common/http';
import { inject, Injectable, InjectionToken } from '@angular/core';
import { Observable } from 'rxjs';

/** Solo se provee en el servidor (app.config.server.ts): la URL de Django vista desde Node. */
export const API_INTERNA = new InjectionToken<string>('API_INTERNA');

/**
 * En el navegador, "/api/v1/…" es relativa a la página. En Node, Angular la resuelve contra la
 * URL de la petición (http://localhost:4000/api/…), pero queremos ir directos a Django
 * (http://localhost:8000, o http://backend:8000 dentro de Docker).
 *
 * ⚠️ Por qué NO es un interceptor: los interceptores de `withInterceptors` se ejecutan ANTES que
 * la caché de transferencia (TransferState). Si cambiamos la URL ahí, el servidor guarda la
 * respuesta con la clave "http://localhost:8000/api/…" y el navegador la busca con "/api/…":
 * no coinciden y el navegador repite la petición. Reescribiendo en el backend (lo último de la
 * cadena), la clave se calcula con la URL original en los dos lados.
 */
@Injectable()
export class BackendServidor implements HttpBackend {
  private readonly real = inject(HttpXhrBackend);
  private readonly base = inject(API_INTERNA);

  handle(req: HttpRequest<unknown>): Observable<HttpEvent<unknown>> {
    const url = new URL(req.url, 'http://relativa');
    if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) {
      return this.real.handle(req.clone({ url: this.base + url.pathname + url.search }));
    }
    return this.real.handle(req);
  }
}
```

**4. SEO.** `Title` y `Meta` dentro de un `effect` que espera a tener el libro:

```ts
// features/publico/pages/libro-publico/libro-publico.ts
import { Component, computed, effect, inject, input } from '@angular/core';
import { Meta, Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { CatalogoApi } from '../../../catalogo/services/catalogo-api';
import { Resenas } from '../../components/resenas/resenas';

/** Detalle público de un libro: los destacados se prerenderizan; el resto, SSR. */
@Component({
  selector: 'app-libro-publico',
  imports: [RouterLink, Resenas],
  templateUrl: './libro-publico.html',
})
export default class LibroPublico {
  private readonly title = inject(Title);
  private readonly meta = inject(Meta);
  readonly id = input.required<string>();
  protected readonly libro = inject(CatalogoApi).libroResource(computed(() => Number(this.id())));
  protected readonly autores = computed(() =>
    this.libro.hasValue()
      ? this.libro
          .value()
          .autores.map((a) => `${a.nombre} ${a.apellidos ?? ''}`.trim())
          .join(', ')
      : '',
  );

  constructor() {
    // SEO: con SSR/SSG, estas etiquetas van EN EL HTML que reciben buscadores y redes sociales
    effect(() => {
      if (!this.libro.hasValue()) return;
      const l = this.libro.value();
      const descripcion = (l.sinopsis || `${l.titulo}, de ${this.autores()}`).slice(0, 155);
      this.title.setTitle(`${l.titulo} · Biblioteca`);
      this.meta.updateTag({ name: 'description', content: descripcion });
      this.meta.updateTag({ property: 'og:title', content: l.titulo });
      this.meta.updateTag({ property: 'og:description', content: descripcion });
      this.meta.updateTag({ property: 'og:type', content: 'book' });
    });
  }
}
```

```html
<!-- features/publico/pages/libro-publico/libro-publico.html -->
<main class="mx-auto max-w-3xl p-8">
  <a routerLink="/explorar">← Catálogo</a>
  @if (libro.hasValue()) {
    <h1 class="mt-4 text-2xl font-bold">{{ libro.value().titulo }}</h1>
    <p class="autores">{{ autores() }}</p>
    <p class="sinopsis">{{ libro.value().sinopsis }}</p>
    @defer (hydrate on viewport) {
      <app-resenas [libroId]="libro.value().id" />
    }
  } @else if (libro.error()) {
    <p role="alert">Ese libro no existe.</p>
  }
</main>
```

Los depuradores de Open Graph (Facebook, LinkedIn, opengraph.xyz) necesitan una URL pública: en local, comprueba las etiquetas con "ver código fuente" o `curl -s localhost:4000/explorar/<id> | grep og:`.

**5. Reseñas con *incremental hydration*.** El HTML de las reseñas llega del servidor (se ve y se indexa), pero su JS no se descarga hasta que entran en pantalla:

```ts
// features/publico/components/resenas/resenas.ts
import { Component, input, signal } from '@angular/core';

/** Reseñas (simuladas): con @defer (hydrate on viewport) su JS no se descarga hasta llegar a ellas. */
@Component({
  selector: 'app-resenas',
  templateUrl: './resenas.html',
})
export class Resenas {
  readonly libroId = input.required<number>();
  protected readonly megusta = signal(12);
}
```

```html
<!-- features/publico/components/resenas/resenas.html -->
<section class="resenas mt-8">
  <h2 class="font-semibold">Reseñas</h2>
  <p>{{ megusta() }} personas recomiendan este libro.</p>
  <button type="button" class="recomendar" (click)="megusta.update((n) => n + 1)">
    Lo recomiendo
  </button>
</section>
```

**6. Error de *hydration*.** Un `<p>Hasta 5 a la vez, <div>durante 21 días.</div></p>` en `ayuda.ts` ni siquiera compila (`NG5002: Unexpected closing tag "p"`). Con `<table><tr><td>Préstamo</td><td>21 días</td></tr></table>` sí: el servidor envía la tabla, el navegador inserta el `<tbody>` al leer el HTML y Angular, al hidratar, encuentra `<tbody>` donde esperaba `<tr>` (el mensaje completo está en el §3). Arreglo: escribe el `<tbody>`. Para verlo hay que arrancar `ng serve` **después** de `ng add @angular/ssr`; si ya estaba arrancado, sirve solo CSR y avisa con `NG0505`.

**Verificación** (Django en :8000 **antes de `ng build`**, que lo necesita para el *prerender*; luego `ng build && PORT=4000 PROXY_API=1 node dist/frontend/server/server.mjs`):

```python
# scripts/comprobar-ssr.py
"""Módulo 58: SSR/SSG, caché de transferencia, hidratación incremental y SEO.
Requiere: ng build && PORT=4000 PROXY_API=1 node dist/frontend/server/server.mjs (y Django en :8000)."""
import re, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://localhost:4000"
html = lambda ruta: urllib.request.urlopen(BASE + ruta).read().decode()

h = html("/explorar")
print("1. /explorar (SSR) — el HTML ya trae:", re.search(r'<p class="contador">([^<]*)', h).group(1), "+",
      len(re.findall(r'<li><a href="/explorar/', h)), "enlaces | estado transferido (ng-state):", "ng-state" in h)
ids = re.findall(r'href="/explorar/(\d+)"', h)
h = html(f"/explorar/{ids[0]}")
print("2. /explorar/:id (SSG) — <title>:", re.search(r"<title>([^<]*)", h).group(1), "| og:title:", "og:title" in h,
      "| description:", 'name="description"' in h)
print("3. /catalogo (CSR) — HTML:", re.search(r"<app-root>(.{0,20})", h := html("/catalogo")).group(0))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 250})
    api, js, consola = [], [], []
    pg.on("request", lambda r: ("/api/" in r.url and api.append(r.url.split("/api/v1")[1])) or (r.url.endswith(".js") and js.append(r.url.rsplit("/", 1)[-1])))
    pg.on("console", lambda m: m.type in ("error", "warning") and consola.append(m.text[:140]))
    pg.goto(f"{BASE}/explorar"); pg.wait_for_timeout(1500)
    print("4. Hidratar /explorar: peticiones a la API desde el navegador →", api or "ninguna (caché de transferencia)")
    pg.click("ul.libros a >> nth=0"); pg.wait_for_selector("h1"); pg.wait_for_timeout(800)
    print("   navegar en el cliente a un libro →", api)

    ctx = b.new_context(viewport={"width": 1280, "height": 120}); pg = ctx.new_page()  # sin caché
    pg.on("request", lambda r: r.url.endswith(".js") and js.append(r.url.rsplit("/", 1)[-1]))
    pg.goto(f"{BASE}/explorar/{ids[0]}"); pg.wait_for_timeout(1500)
    antes = len(js)
    print("5. Reseñas (hydrate on viewport): HTML visible:", pg.locator("app-resenas").count(), "| tras cargar, JS:", len(js))
    pg.locator(".recomendar").scroll_into_view_if_needed(); pg.wait_for_timeout(800)
    print("   al llegar a ellas se descarga:", js[antes:])
    pg.click(".recomendar"); pg.wait_for_timeout(300)
    print("   y el botón funciona:", pg.inner_text("app-resenas p"))

    pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.on("console", lambda m: m.type in ("error", "warning") and consola.append(m.text[:140]))
    pg.on("response", lambda r: r.status >= 400 and consola.append(f"{r.status} {r.url[21:70]}"))
    pg.goto(f"{BASE}/login"); pg.wait_for_selector("input[type=email]")
    pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card", timeout=20000)
    print("6. Zona privada (CSR) con el servidor Node: login → catálogo con", pg.locator("app-libro-card").count(), "tarjetas")
    print("7. Errores/avisos en consola:", consola or "ninguno")
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. /explorar (SSR) — el HTML ya trae: 25001 libros + 20 enlaces | estado transferido (ng-state): True
> 2. /explorar/:id (SSG) — <title>: A así comisión obra · Biblioteca | og:title: True | description: True
> 3. /catalogo (CSR) — HTML: <app-root></app-root>
> 4. Hidratar /explorar: peticiones a la API desde el navegador → ['/auth/refresh/']
>    navegar en el cliente a un libro → ['/auth/refresh/', '/libros/9771/']
> 5. Reseñas (hydrate on viewport): HTML visible: 1 | tras cargar, JS: 46
>    al llegar a ellas se descarga: ['chunk-D5Qmtljq.js']
>    y el botón funciona: 13 personas recomiendan este libro.
> 6. Zona privada (CSR) con el servidor Node: login → catálogo con 12 tarjetas
> 7. Errores/avisos en consola: ['… 401 (Unauthorized)', '401 /api/v1/auth/refresh/', …, "WebSocket connection to 'wss://localhost:4000/ws/…"]
> ```
>
> Si la URL se reescribe con un *interceptor* en vez de con `BackendServidor`, la línea 4 pasa a ser `['/auth/refresh/', '/libros/?page=1&page_size=20']`: el HTML trae los datos y el navegador los vuelve a pedir. Al navegar **dentro** de la app a un libro sí hay *request* (`/libros/9771/`): el *transfer cache* solo vale para el primer renderizado. El 401 de `/auth/refresh/` es el visitante anónimo sin cookie, y el WebSocket falla porque en local no hay TLS; los dos salen igual en CSR. Sin el cambio de `outputPath` del módulo 55 saldrían además 20 errores 404: las fuentes en `/media/`.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué diferencias hay entre CSR, SSR y SSG? ¿Cuándo usarías cada uno?
2. ¿Qué es la *hydration* y qué aporta la *incremental hydration*?
3. ¿Cómo escribirías código que use `localStorage` sin romper el SSR?
4. ¿Cómo evitas que una *request* se haga dos veces (servidor y navegador)?
5. ¿Por qué una app privada tras login normalmente no necesita SSR?
6. ¿Qué protege la opción `allowedHosts`?
