# 50 · Router

> **Objetivo:** montar la navegación de una aplicación real: *routes* y *nested routes* con *layouts*, ***lazy loading***, *route params* y *query params* como `input`s, *guards* y *resolvers* funcionales, *redirects*, título de página (*title*), *preloading*, View Transitions y gestión de los *navigation errors*.
>
> **Documentación oficial:** [Routing overview](https://angular.dev/guide/routing) · [Define routes](https://angular.dev/guide/routing/define-routes) · [Route guards](https://angular.dev/guide/routing/route-guards) · [Data resolvers](https://angular.dev/guide/routing/data-resolvers) · [Loading strategies](https://angular.dev/guide/routing/loading-strategies) · [Route transition animations](https://angular.dev/guide/routing/route-transition-animations) · [Router reference](https://angular.dev/guide/routing/router-reference)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada del *router*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La biblioteca tiene cuatro pantallas: login, catálogo, detalle de un libro y administración. Lo más sencillo sería un único *component* con un `@if (pantalla() === 'catalogo')` por pantalla. Funciona… hasta que alguien la usa de verdad:

1. **La URL no cambia.** Pulsas F5 y vuelves al principio. No puedes enviar a nadie el enlace al libro 42. El botón "atrás" del navegador te saca de la app.
2. **Todo se descarga al arrancar.** La pantalla de administración, que un lector no verá nunca, viaja en el mismo *bundle* que el login.
3. **Cada pantalla se protege a mano.** Un `if (!haySesion)` en cada una, y basta con olvidarlo en una.
4. **Lo que estabas mirando se pierde.** Qué libro, qué pestaña, qué filtros, qué página: viven en variables que desaparecen al recargar.

El *router* hace de **la URL la fuente de verdad de "dónde estás"**. Cada URL pinta un *component* (las *routes* y el `<router-outlet>`); el código de cada sección se descarga al entrar (*lazy loading*); unos *guards* deciden si puedes entrar o salir; y lo que va en la URL (`/libros/42`, `?page=2`) llega al *component* como `input`s.

Todo esto sin recargar la página: Angular es una *SPA* (*single-page application*). El navegador carga un único `index.html` y, al navegar, el *router* cambia la URL con la History API y sustituye *components*.

### La idea en una imagen: qué pasa en cada navegación

![Los cinco pasos de una navegación: match, guards, resolvers, loadComponent y activate](img/50-navegacion.svg)

- **Match.** El *router* recorre tus *routes* **en orden** y se queda con la primera que encaja. Por eso el *wildcard* `**` va siempre al final. Si un `canMatch` dice que no, para ti esa *route* no existe: prueba la siguiente y **ni siquiera descarga su código al navegar** (con `PreloadAllModules` sí se precarga después: §9).
- **Guards.** Primero el `canDeactivate` de la página que dejas ("tienes cambios sin guardar"), luego los `canActivate` de la que entras. Un *guard* devuelve `true`, `false` o una URL a la que redirigir (`UrlTree`/`RedirectCommand`).
- **Resolvers.** Si la *route* los tiene, **la navegación espera** a sus datos. Mientras tanto sigues viendo la página anterior (de ahí el indicador "navegando…" del §11).
- **loadComponent.** El *chunk* de la página se descarga aquí, después de los *guards*: si te echan, no se descarga.
- **Activate.** El *component* se pinta en el `<router-outlet>`, y los *route params* y *query params* llegan como `input`s.

Piénsalo como la recepción de un edificio de oficinas: buscan tu despacho en el directorio (*match*), te piden la tarjeta (*guards*), te preparan el expediente si hace falta (*resolvers*) y te abren la puerta (*activate*).

Las *routes* se anidan, y cada nivel pinta dentro del anterior:

![Una URL con tres niveles de routes y router-outlets anidados](img/50-anidadas.svg)

- Una *route* con `component` y `children` es un ***layout***: pinta lo común (cabecera, menú) y deja un `<router-outlet>` donde se pintan sus *child routes*.
- Una *route* **sin** `component` solo agrupa: comparte prefijo, *guards*, *providers* y *chunk* (`loadChildren`).
- **`:id` dice *qué* ves (el libro 42); los *query params*, *cómo* lo ves** (pestaña, filtros, página). Los dos están en la URL: sobreviven a F5 y se pueden compartir.

Tres piezas que se confunden porque las tres "deciden" antes de entrar:

| | Cuándo actúa | Si dice que no… | Úsalo para |
|---|---|---|---|
| `canMatch` | Al buscar la *route* (paso 1) | La *route* no existe para ti: se prueba la siguiente y su código no se descarga al navegar (el *preloading* sí lo baja, §9) | Zonas por rol (admin) |
| `canActivate` | Antes de entrar (paso 2) | Te quedas donde estabas, o te redirige (`/login?next=…`) | Exigir sesión |
| `canDeactivate` | Antes de salir de la página actual (paso 2) | No te deja salir | "Tienes cambios sin guardar" |
| *Resolver* | Tras los *guards* (paso 3) | `NavigationError`: no se entra | Datos imprescindibles antes de pintar |

### Pruébalo: un *guard* y el *bug* del `snapshot` en 40 líneas

Crea este test y ejecútalo.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/router.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
ng test --watch=false --include src/app/router.spec.ts --reporters=verbose
```

```ts
// src/app/router.spec.ts
import { Component, inject, input } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, CanActivateFn, provideRouter, Router, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';

let haySesion = false;
const conSesion: CanActivateFn = (_route, state) =>
  haySesion || inject(Router).parseUrl(`/login?next=${encodeURIComponent(state.url)}`);

@Component({ template: 'pantalla de login' })
class Login {}

@Component({ template: 'input: libro {{ id() }} · snapshot: libro {{ idSnapshot }}' })
class DetalleLibro {
  readonly id = input.required<string>();                                 // se actualiza al navegar
  readonly idSnapshot = inject(ActivatedRoute).snapshot.paramMap.get('id'); // una foto del primer momento
}

it('guard, parámetros como input y componente reutilizado', async () => {
  TestBed.configureTestingModule({
    providers: [provideRouter([
      { path: 'login', component: Login },
      { path: 'libros/:id', component: DetalleLibro, canActivate: [conSesion] },
    ], withComponentInputBinding())],
  });
  const harness = await RouterTestingHarness.create();
  const router = TestBed.inject(Router);
  const pantalla = () => harness.routeNativeElement?.textContent;

  await harness.navigateByUrl('/libros/1');
  console.log('sin sesión  →', router.url, '|', pantalla());

  haySesion = true;
  const antes = await harness.navigateByUrl('/libros/1', DetalleLibro);
  console.log('con sesión  →', router.url, '|', pantalla());

  const despues = await harness.navigateByUrl('/libros/2', DetalleLibro);
  console.log('a /libros/2 →', router.url, '|', pantalla());
  console.log('¿mismo componente?', antes === despues);
});
```

Salida (sin las líneas `stdout | …` que añade Vitest):

```text
sin sesión  → /login?next=%2Flibros%2F1 | pantalla de login
con sesión  → /libros/1 | input: libro 1 · snapshot: libro 1
a /libros/2 → /libros/2 | input: libro 2 · snapshot: libro 1     ← el snapshot se quedó en el 1: MAL
¿mismo componente? true
```

Lo que tienes que ver:

- El *guard* no responde un "no" a secas: devuelve un `UrlTree` hacia `/login?next=…` y el *router* **empieza otra navegación**. Tras iniciar sesión, el login usa `next` para devolverte donde ibas.
- De `/libros/1` a `/libros/2` **el *router* reutiliza el *component*** (misma *route*, otro parámetro): no se vuelve a crear. Lo que leíste del `snapshot` al crearlo es una foto vieja; el `input()` sí cambia. Es el *bug* clásico de "cambio de libro y la pantalla sigue en el anterior".
- Juega con ello: quita `withComponentInputBinding()` y el test revienta con `NG0950: Input "id" is required but no value is available yet`. Esa opción es la que copia los parámetros de la URL a los `input`s.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `<router-outlet>` | Marca dónde se pinta la página de la *route* | La URL cambia pero no se pinta nada |
| `routerLink` (en vez de `href`) | Navega dentro de la *SPA* | Cada clic recarga la app entera y pierdes el *state* |
| `loadComponent` / `loadChildren` | Cada sección en su *chunk* (*lazy loading*) | Un *bundle* inicial enorme: la primera carga tarda (módulo 57) |
| `pathMatch: 'full'` en el *redirect* de `''` | Que solo actúe en la raíz | Cualquier URL acaba en `/catalogo` |
| `**` al final | Una página para URLs que no existen | Error de navegación; y si lo pones antes, se come las *routes* que vienen detrás |
| `canActivate` | Exige sesión antes de entrar | Cualquiera ve la pantalla privada (vacía o con errores 401) |
| `canMatch` | Oculta zonas por rol (y no las descarga al navegar; `PreloadAllModules` sí, §9) | El lector descarga y puede leer el código de admin. Igualmente, **la seguridad está en la API** (módulo 36) |
| `canDeactivate` | Avisa de cambios sin guardar | Un clic en el menú y se pierde el formulario |
| `withComponentInputBinding()` | *Route params* y *query params* como `input`s | `ActivatedRoute` + `snapshot` y el *bug* del *component* reutilizado |
| *Query params* para filtros y página | El *state* de la pantalla vive en la URL | F5, "atrás" o un enlace compartido pierden los filtros |
| `withPreloading(...)` | Descarga el resto de *chunks* tras arrancar | La primera visita a cada sección espera a su descarga |

### Dónde lo verás en Gastos

- **Las *routes*** (`app.routes.ts`, módulo 80): `canMatch: [conSesion]` en el *layout* `shell` (Gastos usa `canMatch` también para la sesión: el *guard* devuelve la URL del login y, de paso, sin sesión ni se descarga la zona privada), `sinSesion` en el login y `esPersonal` en `soporte`, que carga su propio `soporte.routes.ts` con `loadChildren` (módulos 79 y 81).
- **"La URL manda"** (`core/hogar/hogar.guard.ts`, módulo 80): en `/hogares/7/movimientos`, un `canActivate` *async* carga tus hogares, comprueba que el 7 es tuyo y lo marca como activo. Si no lo es, te devuelve a `/hogares`.
- **Filtros como *query params*** (`features/movimientos/pages/movimientos/movimientos.ts`, módulo 80): `?q=luz&categoria=3` llegan como `input`s; cambiar un filtro es navegar.
- **Volver tras el login** (`features/auth/pages/login/login.ts`, módulo 80): el *guard* manda a `/login?volver=/hogares/3/tickets` y el login lee `volver` como `input`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un lector sin rol de bibliotecario escribe <code>/admin</code> en la barra. ¿Qué diferencia hay entre proteger la <i>route</i> con <code>canMatch</code> o con <code>canActivate</code>?</summary>

Con `canMatch`, la *route* no encaja: el *router* sigue buscando y acaba en `**` (404), y **el código de admin no se descarga al navegar** (con `PreloadAllModules` se precarga igual tras arrancar: §9). Con `canActivate`, la *route* sí encaja, pero la navegación se cancela o se redirige. En ninguno de los dos casos es seguridad: la API debe rechazar la *request* (módulo 36).
</details>

<details>
<summary>2. Vas de <code>/libros/1</code> a <code>/libros/2</code> con el enlace "Siguiente libro" y la pantalla sigue mostrando el libro 1. ¿Qué ha pasado?</summary>

El *router* **reutiliza el *component*** cuando solo cambia un parámetro. Si el id se leyó una vez (`snapshot` en el constructor), no se entera del cambio. Solución: `withComponentInputBinding()` + `input()` (y un `httpResource` que dependa de ese *signal*), o `paramMap` como Observable.
</details>

<details>
<summary>3. ¿Dónde guardarías los filtros y la página de un listado: en un <i>signal</i> del <i>component</i> o en la URL?</summary>

En la URL, como *query params*. Así sobreviven a F5, al botón "atrás" y a un enlace compartido. El *component* los recibe como `input`s, y cambiar un filtro es navegar (§4).
</details>

<details>
<summary>4. Un <i>resolver</i> tarda 3 segundos. ¿Qué ve el usuario mientras tanto? ¿Cómo lo arreglarías?</summary>

La página anterior, "congelada": la navegación espera al *resolver*. O pones un indicador global con los `Router.events` (§11), o, mejor, quitas el *resolver* y cargas en el *component* con un `httpResource` y un *skeleton* (§6).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: la configuración (§1), definir *routes* y *layouts* (§2), navegar (§3), parámetros como `input`s y *query params* como *state* (§4), *guards* (§5), *resolvers* (§6), el *title* de la página (§7), *redirects* (§8), *lazy loading* y *preloading* (§9), View Transitions (§10) y *router events*, con el *chunk* que ya no existe tras un despliegue (§11). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Configuración

```ts
// app.config.ts
import {
  provideRouter, withComponentInputBinding, withInMemoryScrolling, withNavigationErrorHandler,
  withPreloading, withViewTransitions, PreloadAllModules,
} from '@angular/router';
import { esFalloDeCarga, recargarUnaVez } from './core/errores/recarga';

export const appConfig: ApplicationConfig = {
  providers: [
    provideRouter(
      routes,
      withComponentInputBinding(),                         // parámetros de ruta → inputs del componente
      withViewTransitions(),                               // animación entre páginas con la View Transitions API
      withInMemoryScrolling({ scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled' }), // al volver atrás, recupera el scroll; y #ancla baja hasta el elemento
      withPreloading(PreloadAllModules),                   // ⚠️ precarga TODO, también lo que un canMatch te niega (§9)
      withNavigationErrorHandler((e) => {
        // tras un despliegue, el chunk de la ruta ya no existe: recargar (una vez) a esa URL (§11)
        if (esFalloDeCarga(e.error) && recargarUnaVez(e.url)) return;
        console.error('Error de navegación', e.error);
      }),
    ),
  ],
};
```

```html
<!-- app.html -->
<app-cabecera />
<main><router-outlet /></main>
```

## 2. Definir *routes*

```ts
// app.routes.ts
import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'catalogo' },

  { path: 'login', title: 'Iniciar sesión', loadComponent: () => import('./core/auth/login/login') },

  {
    path: '',
    loadComponent: () => import('./core/layout/layout-privado'),     // cabecera + menú + <router-outlet>
    canActivate: [autenticadoGuard],
    children: [
      { path: 'catalogo', loadChildren: () => import('./features/catalogo/catalogo.routes') },
      { path: 'prestamos', loadChildren: () => import('./features/prestamos/prestamos.routes') },
      {
        path: 'admin',
        canMatch: [rolGuard('bibliotecario')],
        loadChildren: () => import('./features/admin/admin.routes'),
      },
    ],
  },

  { path: '**', title: 'No encontrado', loadComponent: () => import('./core/no-encontrado') },
];
```

```ts
// features/catalogo/catalogo.routes.ts
import { Routes } from '@angular/router';

export default [
  { path: '', title: 'Catálogo', loadComponent: () => import('./catalogo-page/catalogo-page') },
  {
    path: 'libros/:id',
    title: tituloLibroResolver,                         // título dinámico (sección 7)
    loadComponent: () => import('./detalle-libro/detalle-libro'),
  },
  { path: 'autores/:slug', loadComponent: () => import('./detalle-autor/detalle-autor') },
] satisfies Routes;
```

- **El orden importa**: gana la primera *route* que coincide. El *wildcard* `**` siempre al final.
- **`pathMatch`.** Por defecto una *route* encaja por **prefijo** (`pathMatch: 'prefix'`), y `path: ''` es prefijo de cualquier URL. Por eso el *layout* con `path: ''` encaja con `/catalogo` y deja el resto (`catalogo`) para sus `children`. En el *redirect* quieres lo contrario, que solo encaje la URL vacía: `pathMatch: 'full'`. Sin él, **todas** las URLs redirigirían a `/catalogo`.
- **`loadComponent`/`loadChildren` con `import()`**: el código de cada sección va en su propio *chunk* y se descarga al entrar (o con el *preloading*). `export default` permite omitir el `.then(m => m.X)`.
- Un *component* con `path: ''` y `children` es un ***layout***: sus *children* se pintan en su `<router-outlet>`.

## 3. Navegar

```html
<a routerLink="/catalogo" routerLinkActive="activo" [routerLinkActiveOptions]="{ exact: true }">Catálogo</a>
<a [routerLink]="['/catalogo/libros', libro.id]">{{ libro.titulo }}</a>
<a routerLink="." [queryParams]="{ page: 2 }" queryParamsHandling="merge">Siguiente</a>
<a routerLink="../" >Volver</a>                                            <!-- relativo a la ruta actual -->
```

```ts
private readonly router = inject(Router);

this.router.navigate(['/catalogo/libros', id]);
this.router.navigate([], { queryParams: { page: 2 }, queryParamsHandling: 'merge', replaceUrl: true });
this.router.navigateByUrl('/login?next=/prestamos');
```

| Opción | Qué hace | Sin ella |
|---|---|---|
| `queryParamsHandling: 'merge'` | Conserva los *query params* que no tocas | Se **sustituyen** todos por los que pasas |
| `replaceUrl: true` | No añade una entrada al historial: "atrás" no pasa por cada letra escrita | Cada navegación es una entrada más |
| `navigate([])` o `routerLink="."` | La misma *route*: solo cambian los *query params* | — |
| `[routerLinkActiveOptions]="{ exact: true }"` | Marca el enlace activo solo si la URL es exactamente esa | También lo marca en sus rutas hijas |
| Un *query param* a `null` | Lo quita de la URL | — |

`navigate` recibe trozos (`['/catalogo/libros', id]`) y puede ser relativa; `navigateByUrl`, una URL completa en texto.

`RouterLink` y `RouterLinkActive` se importan en el *component* (`imports: [RouterLink, RouterLinkActive]`).

## 4. *Params* como `input` (`withComponentInputBinding`)

Con `withComponentInputBinding()`, los *route params*, *query params*, `data` (valores fijos que pones en la *route*: `data: { ancho: 'completo' }`) y lo resuelto por los *resolvers* llegan **como inputs** con el mismo nombre:

```ts
// ruta: libros/:id   URL: /catalogo/libros/42?tab=ejemplares
export default class DetalleLibro {
  readonly id = input.required<string>();                 // "42" (siempre string)
  readonly tab = input<'datos' | 'ejemplares'>('datos');  // query param
  protected readonly idNumerico = computed(() => Number(this.id()));

  protected readonly libro = inject(CatalogoApi).libroResource(this.idNumerico);   // el httpResource lo crea el service
}
```

Al navegar de `/libros/42` a `/libros/43`, **el *component* se reutiliza** (no se destruye) y el input cambia: el *resource* recarga solo. Con el `ActivatedRoute.snapshot` de antes, ese caso daba un *bug* clásico (se seguía mostrando el libro 42).

> 🔎 **Comprobado con `RouterTestingHarness`:** navegando a `/catalogo?search=dune&page=2` los inputs valen `"dune"` y `2`; al navegar después a `/catalogo` (sin *query params*) valen **`undefined`** y **`NaN`**, no `''` y `1`: el router asigna explícitamente `undefined` a los inputs cuyos parámetros no están en la URL, y `numberAttribute(undefined)` da `NaN`. Por eso, en inputs que vienen de la URL, pon el valor por defecto **en el `transform`** (`numberAttribute(v, 1)`, `v ?? ''`).

> 📝 Sin `withComponentInputBinding`, lo equivalente es `inject(ActivatedRoute).paramMap` (Observable) → `toSignal`. Lo verás en código existente.

### *Query params* como *state* de la pantalla

Los filtros y la página de un listado deben estar **en la URL**: el usuario puede recargar, compartir el enlace o volver atrás sin perderlos.

```ts
export default class CatalogoPage {
  private readonly router = inject(Router);
  // ⚠️ si el query param no está en la URL, el router pone el input a `undefined` (no usa el valor por defecto)
  readonly search = input('', { transform: (v: string | undefined) => v ?? '' });
  readonly genero = input<string>();
  readonly page = input(1, { transform: (v: unknown) => numberAttribute(v, 1) });   // fallback si falta o no es número

  protected readonly libros = inject(CatalogoApi).librosResource(   // un httpResource (módulo 51)
    computed(() => ({ search: this.search(), page: this.page(), genero: this.genero() })),
  );

  protected cambiarFiltros(cambios: Record<string, string | number | null>) {
    this.router.navigate([], { queryParams: { ...cambios, page: null }, queryParamsHandling: 'merge' });   // vuelve a la 1
  }
}
```

## 5. *Guards* funcionales

Un *guard* decide si se puede navegar. Son **funciones** (los *class-based guards* con `CanActivate` están *deprecated*):

```ts
// core/auth/guards.ts
import { inject } from '@angular/core';
import { CanActivateFn, CanMatchFn, RedirectCommand, Router } from '@angular/router';

export const autenticadoGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthStore);
  const router = inject(Router);
  if (auth.autenticado()) return true;
  return new RedirectCommand(router.parseUrl(`/login?next=${encodeURIComponent(state.url)}`), { replaceUrl: true });
};

export const rolGuard = (rol: string): CanMatchFn => () => inject(AuthStore).tieneRol(rol);
```

Un `UrlTree` (lo que devuelve `router.parseUrl(…)`) basta para redirigir. `RedirectCommand` lo envuelve para añadir opciones de navegación. Aquí, `replaceUrl: true`: la URL protegida no se queda en el historial, así que "atrás" desde el *login* no vuelve a ella (y al *guard*, y al *login* otra vez).

| *Guard* | Se ejecuta… | Para |
|---|---|---|
| `canMatch` | Al hacer ***match*** de la *route*. Si devuelve `false`, el router prueba la siguiente *route* (y **no descarga** el código de esta) | *Routes* por rol, versiones A/B de una pantalla |
| `canActivate` | Antes de activar la *route* | Requiere sesión |
| `canActivateChild` | Antes de activar cualquier *child route* | Proteger una sección entera |
| `canDeactivate` | Antes de **salir** | "Tienes cambios sin guardar" |

- Devuelven `boolean`, `UrlTree` o `RedirectCommand` (redirigir), o un `Observable`/`Promise` de ellos.
- `canMatch` recibe en Angular 22 un tercer parámetro con el *snapshot* parcial (`PartialMatchRouteSnapshot`): parámetros y datos conocidos hasta ese punto.

```ts
export const cambiosSinGuardarGuard: CanDeactivateFn<{ tieneCambios: () => boolean }> = (componente) =>
  !componente.tieneCambios() ||
  inject(Confirmaciones).preguntar('Cambios sin guardar', 'Tienes cambios sin guardar. ¿Salir igualmente?');
```

El *guard* no pregunta él mismo: le pide la respuesta a un *service*, `Confirmaciones`, que devuelve una `Promise<boolean>` (la navegación espera a que el usuario conteste). Así *cómo* se pregunta queda en un solo sitio: hoy, el `confirm()` del navegador; en el módulo 55, un diálogo del CDK con foco atrapado y `Escape`, sin tocar el *guard* ni sus tests.

> 🔐 Los *guards* son **experiencia de usuario** (*UX*): evitan que alguien vea una pantalla que no puede usar. La seguridad está en la API (módulo 36): el código de una *route* protegida se puede descargar y leer igualmente.

## 6. *Resolvers*

Un *resolver* obtiene datos **antes** de activar la *route*:

```ts
export const libroResolver: ResolveFn<Libro> = (route) =>
  inject(CatalogoApi).obtenerLibro(Number(route.paramMap.get('id')));

{ path: 'libros/:id', resolve: { libro: libroResolver }, loadComponent: ... }
// con withComponentInputBinding, llega como input: readonly libro = input.required<Libro>();
```

¿*Resolver* o cargar en el *component* con un *resource*?

| *Resolver* | *Resource* en el *component* |
|---|---|
| La navegación **espera** a los datos (la pantalla anterior se queda mientras) | Navega al instante y muestra un *skeleton*/*spinner* |
| Si falla, puedes redirigir antes de entrar | El *component* gestiona su *error state* |
| Bueno para datos **imprescindibles** y rápidos, o para SSR/SEO | Mejor sensación de rapidez; lo habitual hoy |

En el curso cargamos con *resources* en el *component*, y usamos *resolvers* para el título de la página y casos concretos.

> 📝 Angular 22.2 añade en *developer preview* `withRouterResources()`: una propiedad `resources` en las *routes* para declarar *resources* que el router crea al navegar. La API puede cambiar; la mencionamos para que la reconozcas.

## 7. Título de la página

```ts
{ path: 'catalogo', title: 'Catálogo', ... }

export const tituloLibroResolver: ResolveFn<string> = (route) =>
  inject(CatalogoApi).obtenerLibro(Number(route.paramMap.get('id'))).pipe(map((l) => l.titulo));
```

Un `title` con *resolver* es un *resolver* (§6): la navegación espera a esa *request*, y después la página pide los mismos datos con su *resource*. Son dos *requests* al mismo libro (el test de la solución lo enseña): se asume porque es una sola fila y el título correcto mejora el historial y los marcadores. Si no quieres esperar, pon un `title` fijo en la *route* y cámbialo desde la página cuando el *resource* tenga valor:

```ts
private readonly titulo = inject(Title);
constructor() {
  effect(() => { if (this.libro.hasValue()) this.titulo.setTitle(this.libro.value().titulo); });
}
```

Para añadir un sufijo global ("Catálogo · Biblioteca"), un `TitleStrategy` propio:

```ts
@Service()
export class TituloConSufijo extends TitleStrategy {
  private readonly title = inject(Title);
  override updateTitle(snapshot: RouterStateSnapshot) {
    const t = this.buildTitle(snapshot);
    this.title.setTitle(t ? `${t} · Biblioteca` : 'Biblioteca');
  }
}
// providers: [{ provide: TitleStrategy, useClass: TituloConSufijo }]
```

## 8. *Redirects* con lógica

```ts
{
  path: 'inicio',
  redirectTo: () => (inject(AuthStore).tieneRol('bibliotecario') ? '/admin' : '/catalogo'),
}
```

`redirectTo` acepta una función (con *injection context*) que devuelve una URL o `UrlTree`.

## 9. *Lazy loading* y *preloading*

- Con `loadComponent`/`loadChildren`, el *bundle* inicial solo lleva lo necesario para la primera pantalla (módulo 57).
- `withPreloading(PreloadAllModules)`: tras arrancar, descarga en segundo plano el resto de *routes*. Navegar después es instantáneo.
- ⚠️ **Comprobado:** `PreloadAllModules` **no** evalúa los `canMatch`. Un lector sin rol de bibliotecario se descarga igualmente el código de `admin` tras arrancar (otra razón por la que un *guard* no es seguridad), y también las *routes* pesadas que quizá nunca visite.
- *Preloading strategy* propia: precargar solo las *routes* marcadas (`data: { precargar: true }`), o cuando el enlace está visible (librería `ngx-quicklink`).

```ts
@Service()
export class PrecargaSeleccionada implements PreloadingStrategy {
  preload(route: Route, cargar: () => Observable<unknown>) {
    return route.data?.['precargar'] ? cargar() : of(null);
  }
}
// withPreloading(PrecargaSeleccionada)
```

## 10. View Transitions

`withViewTransitions()` usa la **View Transitions API** del navegador: al navegar, hace una transición animada (por defecto, un fundido) entre la página vieja y la nueva. Puedes animar elementos concretos que "viajan" entre páginas (la portada del libro desde la tarjeta al detalle):

```scss
// en la tarjeta del listado y en el detalle, el mismo nombre (debe ser único en la página)
.portada { view-transition-name: var(--vt-nombre); }
::view-transition-old(root), ::view-transition-new(root) { animation-duration: 200ms; }
```

```html
<img class="portada" [style.--vt-nombre]="'portada-' + libro.id" [ngSrc]="libro.portada" … />
```

Los navegadores sin soporte simplemente navegan sin animación. Respeta `prefers-reduced-motion` (módulo 59).

## 11. *Router events* y errores de navegación

```ts
// indicador de "navegando…" global
protected readonly navegando = toSignal(
  inject(Router).events.pipe(
    filter((e) => e instanceof NavigationStart || e instanceof NavigationEnd || e instanceof NavigationCancel || e instanceof NavigationError),
    map((e) => e instanceof NavigationStart),
  ),
  { initialValue: false },
);
```

- **El *chunk* que ya no existe.** Despliegas una versión nueva y los *chunks* de la anterior desaparecen del servidor: su nombre lleva el *hash* del contenido (`chunk-ABC123.js`), y la versión nueva tiene otros. Quien tenía la app abierta desde antes sigue con el `index.html` viejo, y al entrar en una sección que aún no había visitado, el navegador pide un *chunk* que ya no está: `TypeError: Failed to fetch dynamically imported module`. En una SPA con *lazy loading* es el error más repetido en producción tras cada despliegue. La solución es **recargar** (el `index.html` nuevo trae los *chunks* nuevos), una sola vez: si vuelve a fallar enseguida, el problema es otro (el servidor caído, sin red) y recargar en bucle no lo arregla.

```ts
// core/errores/recarga.ts
/**
 * Tras un despliegue, los chunks de la versión anterior ya no están en el servidor (su nombre lleva
 * el hash del contenido): una pestaña abierta desde antes falla al cargar una ruta lazy o un
 * import() ("Failed to fetch dynamically imported module"). La salida es recargar: el index.html
 * nuevo trae los chunks nuevos. Una sola vez: si vuelve a fallar enseguida, el problema es otro (el
 * servidor caído, sin red) y recargar en bucle no lo arregla.
 */
const CLAVE = 'recarga-por-fallo-de-carga';
const VENTANA_MS = 10_000;

/** Lo que dicen Chrome, Firefox y Safari (y webpack, por si una librería lo usa). */
const FALLO_DE_CARGA = new RegExp(
  [
    'Failed to fetch dynamically imported module', // Chrome
    'error loading dynamically imported module', // Firefox
    'Importing a module script failed', // Safari
    'Loading chunk [\\w-]+ failed', // webpack
  ].join('|'),
  'i',
);

export function esFalloDeCarga(error: unknown): boolean {
  const mensaje = error instanceof Error ? error.message : String(error ?? '');
  return FALLO_DE_CARGA.test(mensaje);
}

/** Recarga (a `destino`, o a la página actual) si no se ha recargado por esto hace un momento. */
export function recargarUnaVez(
  destino?: string,
  ir: (url: string) => void = (url) => location.assign(url),
): boolean {
  if (typeof location === 'undefined') return false; // en el servidor (SSR) no hay nada que recargar
  try {
    const ultima = Number(sessionStorage.getItem(CLAVE) ?? 0);
    if (Date.now() - ultima < VENTANA_MS) return false;
    sessionStorage.setItem(CLAVE, String(Date.now()));
  } catch {
    return false; // sin sessionStorage (modo privado estricto) no hay guarda: mejor no arriesgar un bucle
  }
  ir(destino ?? location.href);
  return true;
}
```

`withNavigationErrorHandler` lo usa con la URL a la que se iba (`e.url`): el usuario llega a donde quería, ya con la versión nueva. La marca en `sessionStorage` sobrevive a la recarga (es de la pestaña), y la ventana de 10 segundos distingue "otro despliegue más tarde" de "vuelve a fallar". Un `import()` fuera del *router* (un `@defer`, el exportador CSV del catálogo con `injectAsync`) no pasa por aquí: lo recoge el `ErrorHandler` global del módulo 51, con la misma función. Y con el *service worker* del módulo 61, los *chunks* de la versión vieja siguen en su caché, así que este error casi no aparece; para quien no lo tiene (la primera visita, un navegador sin *service worker*), esto es la red.

```ts
// core/errores/recarga.spec.ts
import { esFalloDeCarga, recargarUnaVez } from './recarga';

describe('Fallo de carga de un chunk tras un despliegue', () => {
  afterEach(() => {
    sessionStorage.clear();
    vi.useRealTimers();
  });

  it('reconoce el error de Chrome, Firefox y Safari, y nada más', () => {
    for (const m of [
      'Failed to fetch dynamically imported module: https://x/chunk-ABC.js',
      'error loading dynamically imported module: https://x/chunk-ABC.js',
      'Importing a module script failed.',
    ]) {
      expect(esFalloDeCarga(new TypeError(m)), m).toBe(true);
    }
    expect(
      esFalloDeCarga(new TypeError("Cannot read properties of undefined (reading 'id')")),
    ).toBe(false);
    expect(esFalloDeCarga(undefined)).toBe(false);
  });

  it('recarga una vez; si vuelve a fallar enseguida, no entra en bucle', () => {
    vi.useFakeTimers();
    const ir = vi.fn();
    expect(recargarUnaVez('/catalogo/libros/7', ir)).toBe(true);
    expect(ir).toHaveBeenCalledWith('/catalogo/libros/7');
    vi.advanceTimersByTime(3000); // la página recargada vuelve a fallar: otra cosa va mal
    expect(recargarUnaVez('/catalogo/libros/7', ir)).toBe(false);
    vi.advanceTimersByTime(15_000); // otro despliegue más tarde: vuelve a valer
    expect(recargarUnaVez('/catalogo', ir)).toBe(true);
    expect(ir).toHaveBeenCalledTimes(2);
  });
});
```
- `**` para las URL inexistentes; para "el libro 999 no existe" (404 de la API), el *component* muestra su *error state* o redirige.

---

## ❌ Errores típicos

- *Routes* sin *lazy loading* (todo en el *bundle* inicial).
- `ActivatedRoute.snapshot.params` en un *component* que se reutiliza al cambiar el parámetro.
- Filtros y *pagination* solo en signals locales (se pierden al recargar o volver atrás).
- Confiar en los *guards* como seguridad.
- `**` antes que otras *routes*.
- *Resolvers* lentos que dejan la app "congelada" sin indicador.
- *Guards* con clases (`CanActivate`) en código nuevo.

---

## 🏋️ Ejercicio

1. Define las *routes* de la biblioteca: `login`, layout privado con `catalogo`, `prestamos` y `admin` (solo bibliotecarios con `canMatch`), y `**`.
2. Activa `withComponentInputBinding` y haz que el detalle del libro reciba `id` como input y cargue con `httpResource`; navega de un libro a otro y comprueba que se actualiza.
3. Pasa filtros y página del catálogo a *query params*.
4. Crea `autenticadoGuard` con `RedirectCommand` a `/login?next=…` y, tras iniciar sesión, vuelve a `next`.
5. Añade `cambiosSinGuardarGuard` al formulario de alta de libro.
6. Activa View Transitions y anima la portada entre la tarjeta y el detalle.
7. Comprueba en *Network* que cada sección es un *chunk* separado y que se precarga tras arrancar.
<details>
<summary>Solución</summary>

La app se reorganiza: `App` solo tiene el indicador de navegación y el `<router-outlet>`. La cabecera, el menú y el `<aside>` pasan al layout privado, y el *dashboard* a `/admin`. Las páginas a las que apunta una *route* se exportan con `export default class` para poder escribir `loadComponent: () => import('./…')`.

Dos piezas cambian de sitio porque ahora tienen *route*:

- **El alta** deja de ser un panel dentro del catálogo: tiene su *route* (`/catalogo/nuevo`), así que es una *page* (`pages/alta-libro/`).
- **El listado de gastos**, que estaba en el `<aside>`, pasa a su *route* (`/gastos`, con su enlace en el menú). Es una *page* de la *feature* de gastos, y el *layout* está en `core/`, que no puede importar *features* (§2 del módulo 40). En el `<aside>` quedan el carrito y el buscador de autores, que son de `core/`.

**1. *Routes*, *guards* y *layout*:**

```ts
// app.routes.ts
import { Routes } from '@angular/router';
import { autenticadoGuard, rolGuard } from './core/auth/guards';
import { provideCatalogo } from './features/catalogo/catalogo.config';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'catalogo' },
  {
    path: 'login',
    title: 'Iniciar sesión',
    loadComponent: () => import('./core/auth/login/login'),
  },
  {
    path: '',
    loadComponent: () => import('./core/layout/layout-privado/layout-privado'),
    canActivate: [autenticadoGuard],
    children: [
      {
        path: 'catalogo',
        providers: [provideCatalogo({ tamanoPagina: 2 })], // compartido por las páginas del catálogo
        loadChildren: () => import('./features/catalogo/catalogo.routes'),
      },
      { path: 'prestamos', loadChildren: () => import('./features/prestamos/prestamos.routes') },
      {
        path: 'gastos',
        title: 'Gastos',
        loadComponent: () =>
          import('./features/gastos/pages/listado-gastos/listado-gastos').then(
            (m) => m.ListadoGastos,
          ),
      },
      {
        path: 'admin',
        canMatch: [rolGuard('bibliotecario')],
        loadChildren: () => import('./features/admin/admin.routes'),
      },
      {
        path: 'fugas', // laboratorio del módulo 48
        loadComponent: () => import('./labs/fugas/lab-fugas').then((m) => m.LabFugas),
      },
    ],
  },
  {
    path: '**',
    title: 'No encontrado',
    loadComponent: () => import('./core/no-encontrado/no-encontrado'),
  },
];
```

```ts
// features/catalogo/catalogo.routes.ts
import { Routes } from '@angular/router';
import { cambiosSinGuardarGuard } from '../../core/auth/guards';
import { tituloLibroResolver } from './services/titulo-libro.resolver';

export default [
  {
    path: '',
    title: 'Catálogo',
    loadComponent: () => import('./pages/catalogo-page/catalogo-page'),
  },
  {
    path: 'nuevo',
    title: 'Nuevo libro',
    canDeactivate: [cambiosSinGuardarGuard],
    loadComponent: () => import('./pages/alta-libro/alta-libro'),
  },
  {
    path: 'libros/:id',
    title: tituloLibroResolver,
    loadComponent: () => import('./pages/pagina-detalle-libro/pagina-detalle-libro'),
  },
] satisfies Routes;
```

```ts
// features/prestamos/prestamos.routes.ts y features/admin/admin.routes.ts: igual, una ruta '' cada una
```

La ruta del login la usan el *layout* (al cerrar sesión) y el *guard*: una constante con nombre en `core/config.ts`, no `'/login'` escrito en dos sitios:

```ts
// core/config.ts
import { InjectionToken } from '@angular/core';
import { environment } from '../../environments/environment';
import { AppConfig } from './interfaces/config.models';

/** Con factory: sale del environment aunque nadie lo provea (tests incluidos). */
export const APP_CONFIG = new InjectionToken<AppConfig>('APP_CONFIG', {
  providedIn: 'root',
  factory: () => ({ apiUrl: environment.apiUrl, wsUrl: environment.wsUrl, paginaPorDefecto: 20 }),
});

/** La ruta del login (la usan el guard y el cierre de sesión). */
export const RUTA_LOGIN = '/login';
```

```ts
// core/layout/layout-privado/layout-privado.ts
import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { BuscadorAutores } from '../../autores/buscador-autores/buscador-autores';
import { ResumenCarrito } from '../../carrito/resumen-carrito/resumen-carrito';
import { AuthStore } from '../../auth/auth-store';
import { RUTA_LOGIN } from '../../config';

/** Layout de la zona privada: cabecera con menú + <router-outlet> para las páginas hijas. */
@Component({
  selector: 'app-layout-privado',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, ResumenCarrito, BuscadorAutores],
  templateUrl: './layout-privado.html',
})
export default class LayoutPrivado {
  protected readonly auth = inject(AuthStore);
  private readonly router = inject(Router);

  protected salir(): void {
    this.auth.cerrarSesion();
    this.router.navigateByUrl(RUTA_LOGIN);
  }
}
```

```html
<!-- core/layout/layout-privado/layout-privado.html -->
<header>
  <strong>Biblioteca</strong>
  <nav>
    <a routerLink="/catalogo" routerLinkActive="activo">Catálogo</a>
    <a routerLink="/prestamos" routerLinkActive="activo">Mis préstamos</a>
    <a routerLink="/gastos" routerLinkActive="activo">Gastos</a>
    @if (auth.tieneRol('bibliotecario')) {
      <a routerLink="/admin" routerLinkActive="activo">Administración</a>
    }
  </nav>
  <span>{{ auth.usuario()?.nombre }}</span>
  <button type="button" (click)="salir()">Salir</button>
</header>
<main><router-outlet /></main>
<aside>
  <app-resumen-carrito />
  <app-buscador-autores />
</aside>
```

```ts
// app.ts
import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import {
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  NavigationStart,
  Router,
  RouterOutlet,
} from '@angular/router';
import { filter, map } from 'rxjs';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  templateUrl: './app.html',
})
export class App {
  /** Indicador global de "navegando…" (resolvers lentos, chunks que se descargan). */
  protected readonly navegando = toSignal(
    inject(Router).events.pipe(
      filter(
        (e) =>
          e instanceof NavigationStart ||
          e instanceof NavigationEnd ||
          e instanceof NavigationCancel ||
          e instanceof NavigationError,
      ),
      map((e) => e instanceof NavigationStart),
    ),
    { initialValue: false },
  );
}
```

```html
<!-- app.html -->
@if (navegando()) {
  <div class="navegando" role="progressbar" aria-label="Cargando página"></div>
}
<router-outlet />
```

```ts
// app.config.ts
import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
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
import { provideLocaleEs } from './core/locale';
import { TituloConSufijo } from './core/titulo';
import { esFalloDeCarga, recargarUnaVez } from './core/errores/recarga';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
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

```ts
// core/titulo.ts
import { inject, Service } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { RouterStateSnapshot, TitleStrategy } from '@angular/router';

/** "Catálogo · Biblioteca" en todas las páginas. */
@Service()
export class TituloConSufijo extends TitleStrategy {
  private readonly title = inject(Title);
  override updateTitle(snapshot: RouterStateSnapshot): void {
    const t = this.buildTitle(snapshot);
    this.title.setTitle(t ? `${t} · Biblioteca` : 'Biblioteca');
  }
}
```

El `AuthStore` simulado gana roles (`tieneRol`). El de verdad llega en el módulo 51:

Los tipos de `core/auth/`, en su `interfaces/` (el del usuario simulado y el contrato de los *components* con cambios sin guardar, que usa el *guard*):

```ts
// core/auth/interfaces/auth.models.ts
export interface UsuarioSimulado {
  nombre: string;
  roles: readonly string[];
  permisos: readonly string[];
}

export interface ConCambios {
  tieneCambios: () => boolean;
}
```

```ts
// core/auth/auth-store.ts
import { computed, Service, signal } from '@angular/core';
import { UsuarioSimulado } from './interfaces/auth.models';

/** Simulado hasta el módulo 51: el usuario (roles y permisos) vive en una signal. */
@Service()
export class AuthStore {
  private readonly _usuario = signal<UsuarioSimulado | null>(null);
  readonly usuario = this._usuario.asReadonly();
  readonly permisos = computed<ReadonlySet<string>>(() => new Set(this._usuario()?.permisos ?? []));
  readonly autenticado = computed(() => this._usuario() !== null);

  iniciarSesion(permisos: string[], roles: string[] = [], nombre = 'Ana'): void {
    this._usuario.set({ nombre, roles, permisos });
  }

  cerrarSesion(): void {
    this._usuario.set(null);
  }

  tienePermiso(permiso: string): boolean {
    return this.permisos().has(permiso); // lee una signal: quien lo llame en un computed reacciona
  }

  tieneRol(rol: string): boolean {
    return this._usuario()?.roles.includes(rol) ?? false;
  }
}
```

**2. Detalle con `id` como input y `httpResource`.** El `httpResource` lo crea `CatalogoApi`, el *data-access* del catálogo que nació en el módulo 47: `libroResource` pasa de `resource` + `fetch` a `httpResource`, que usa `HttpClient` por dentro y por eso pasará por los *interceptors* (el token, módulo 51). La página no cambia; el *service* acepta ahora `undefined` (sin id, sin *request*) y gana `titulo()`. En el módulo 51 crece con el resto de la API. El título de la pestaña lo pone `tituloLibroResolver`, también en `services/` porque pide datos (un `.routes.ts` no habla HTTP):

```ts
// features/catalogo/services/catalogo-api.ts
import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';
import { map, Observable } from 'rxjs';
import { Libro } from '../interfaces/catalogo.models';
import { APP_CONFIG } from '../../../core/config';

/** El acceso a la API del catálogo: el ÚNICO sitio de la feature que habla HTTP. */
@Service()
export class CatalogoApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  /** Recurso reactivo: se crea en un contexto de inyección y recarga cuando cambia el id. */
  libroResource(id: Signal<number | undefined>) {
    return httpResource<Libro>(() => (id() ? `${this.base}/libros/${id()}/` : undefined));
  }

  /** Solo el título de un libro (para el título de la pestaña). */
  titulo(id: number): Observable<string> {
    return this.http
      .get<{ titulo: string }>(`${this.base}/libros/${id}/`)
      .pipe(map((l) => l.titulo));
  }
}
```

```ts
// features/catalogo/services/titulo-libro.resolver.ts
import { inject } from '@angular/core';
import { ResolveFn } from '@angular/router';
import { catchError, of } from 'rxjs';
import { CatalogoApi } from './catalogo-api';

/** Título dinámico: "Dune · Biblioteca". Si la API falla, un título genérico (no bloquea). */
export const tituloLibroResolver: ResolveFn<string> = (route) =>
  inject(CatalogoApi)
    .titulo(Number(route.paramMap.get('id')))
    .pipe(catchError(() => of('Libro')));
```

Y la página lo usa:

```ts
// features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.ts
import { Component, computed, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
import { DetalleLibro } from '../../components/detalle-libro/detalle-libro';
import { CatalogoApi } from '../../services/catalogo-api';

/** /catalogo/libros/:id → el id llega como input (string) y el recurso recarga al cambiar. */
@Component({
  selector: 'app-pagina-detalle-libro',
  imports: [DetalleLibro, RouterLink],
  templateUrl: './pagina-detalle-libro.html',
})
export default class PaginaDetalleLibro {
  private readonly carrito = inject(CarritoReservas);
  readonly id = input.required<string>(); // los parámetros de ruta siempre son string
  protected readonly idNumerico = computed(() => Number(this.id()));

  protected readonly libro = inject(CatalogoApi).libroResource(this.idNumerico);

  protected reservar(): void {
    if (this.libro.hasValue()) this.carrito.anadir(this.libro.value());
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
      <app-detalle-libro [libro]="libro.value()" (reservar)="reservar()" />
      <a [routerLink]="['/catalogo/libros', idNumerico() + 1]">Siguiente libro →</a>
    }
  }
}
```

**3. Filtros y página en la URL.** `CatalogoPage` deja de guardar los filtros en `Preferencias`: ahora la fuente de verdad es la URL. Cambiar un filtro es **navegar**:

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.ts
import {
  Component,
  computed,
  inject,
  injectAsync,
  input,
  numberAttribute,
  signal,
} from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { RequierePermiso } from '../../../../core/auth/permisos/requiere-permiso';
import { SiPermiso } from '../../../../core/auth/permisos/si-permiso';
import { BotonMenu } from '../../../../shared/components/boton-menu/boton-menu';
import { Lista } from '../../../../shared/components/lista/lista';
import { Paginador } from '../../../../shared/components/paginador/paginador';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
import { CONFIG_CATALOGO } from '../../catalogo.config';
import { FiltrosLibro, Libro } from '../../interfaces/catalogo.models';
import { LIBROS_DE_PRUEBA } from '../../services/datos-prueba';
import { FiltrosLibros } from '../../components/filtros-libros/filtros-libros';
import { ListaLibros } from '../../components/lista-libros/lista-libros';

function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();
}

/**
 * Contenedor. Filtros y página viven en la URL (?search=dune&disponibles=true&page=2):
 * se puede recargar, compartir el enlace o volver atrás sin perderlos.
 */
@Component({
  selector: 'app-catalogo-page',
  imports: [
    FiltrosLibros,
    ListaLibros,
    Paginador,
    Lista,
    SiPermiso,
    RequierePermiso,
    BotonMenu,
    RouterLink,
  ],
  templateUrl: './catalogo-page.html',
  styleUrl: './catalogo-page.scss',
})
export default class CatalogoPage {
  private readonly router = inject(Router);
  private readonly carrito = inject(CarritoReservas);
  private readonly config = inject(CONFIG_CATALOGO);
  /** El chunk del exportador solo se descarga la primera vez que se pulsa "Exportar". */
  private readonly exportador = injectAsync(() =>
    import('../../services/exportador-csv').then((m) => m.ExportadorCsv),
  );
  protected readonly tamano = this.config.tamanoPagina;
  protected readonly porId = (libro: Libro) => libro.id;

  // ── query params como inputs (withComponentInputBinding). Si faltan en la URL, el router
  //    pone undefined: el valor por defecto va en el transform, no en el primer argumento.
  readonly search = input('', { transform: (v: string | undefined) => v ?? '' });
  // solo ?disponibles=true activa el filtro: booleanAttribute('') y booleanAttribute('0') son true
  readonly disponibles = input(false, { transform: (v: unknown) => v === 'true' || v === true });
  readonly page = input(1, { transform: (v: unknown) => numberAttribute(v, 1) });

  readonly libros = signal<Libro[]>(LIBROS_DE_PRUEBA); // en el módulo 51, un httpResource
  readonly compacta = signal(false);
  readonly filtros = computed<FiltrosLibro>(() => ({
    texto: this.search(),
    soloDisponibles: this.disponibles(),
  }));

  readonly visibles = computed(() => {
    const { texto, soloDisponibles } = this.filtros();
    const termino = normalizar(texto.trim());
    return this.libros().filter(
      (l) =>
        (!soloDisponibles || l.ejemplares_disponibles > 0) &&
        (!termino || normalizar(`${l.titulo} ${l.autores.join(' ')}`).includes(termino)),
    );
  });
  readonly total = computed(() => this.visibles().length);
  protected readonly pagina_ = computed(() => {
    const inicio = (this.page() - 1) * this.tamano;
    return this.visibles().slice(inicio, inicio + this.tamano);
  });

  /** Cambiar filtros = navegar. page: null la quita de la URL (vuelve a la 1). */
  cambiarFiltros(f: FiltrosLibro): void {
    this.router.navigate([], {
      queryParams: { search: f.texto || null, disponibles: f.soloDisponibles || null, page: null },
      queryParamsHandling: 'merge',
      replaceUrl: true, // escribir no debe llenar el historial de entradas
    });
  }

  irA(pagina: number): void {
    this.router.navigate([], {
      queryParams: { page: pagina > 1 ? pagina : null },
      queryParamsHandling: 'merge',
    });
  }

  async exportar(): Promise<void> {
    const exportador = await this.exportador();
    exportador.descargar(this.visibles());
  }

  protected reservar(id: number): void {
    const libro = this.libros().find((l) => l.id === id);
    if (libro) this.carrito.anadir(libro);
  }
}
```

```html
<!-- features/catalogo/pages/catalogo-page/catalogo-page.html -->
<h1>Catálogo</h1>
<a *appSiPermiso="'catalogo.add_libro'; else sinPermiso" routerLink="nuevo">Nuevo libro</a>
<ng-template #sinPermiso
  ><small>Inicia sesión como bibliotecario para dar de alta libros.</small></ng-template
>
<app-boton-menu ayuda="Más opciones">
  <button type="button" (click)="compacta.set(!compacta())">Cambiar vista</button>
  <button type="button" appRequierePermiso="catalogo.delete_libro">Vaciar catálogo</button>
</app-boton-menu>
<app-filtros-libros [filtros]="filtros()" (cambio)="cambiarFiltros($event)" />
<p class="contador">{{ total() }} libros</p>
<button type="button" class="exportar" (click)="exportar()">Exportar CSV</button>
<button type="button" (click)="compacta.set(!compacta())">
  {{ compacta() ? 'Ver tarjetas' : 'Vista compacta' }}
</button>

<!-- cada tarjeta es un <h3>: este <h2> mantiene la jerarquía de encabezados. sr-only: lo
     "ven" los lectores de pantalla, no los ojos -->
<h2 class="sr-only">Resultados</h2>
@if (compacta()) {
  <app-lista [items]="pagina_()" [trackBy]="porId">
    <ng-template #fila let-libro let-i="indice">
      <strong>{{ i + 1 }}. {{ libro.titulo }}</strong> — {{ libro.autores.join(', ') }}
    </ng-template>
    <p vacio>No hay libros con esos filtros.</p>
  </app-lista>
} @else {
  <app-lista-libros
    [libros]="pagina_()"
    [termino]="filtros().texto"
    (reservar)="reservar($event)"
  />
}
<app-paginador [total]="total()" [tamano]="tamano" [pagina]="page()" (paginaChange)="irA($event)" />
```

```scss
// features/catalogo/pages/catalogo-page/catalogo-page.scss
/* solo para lectores de pantalla (con Tailwind, módulo 56, es la utilidad sr-only) */
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
```

Ahora que el catálogo es una **página**, su título es el `<h1>` (en el *layout* no hay otro). Las tarjetas usan `<h3>`, así que un `<h2>` oculto a la vista (`sr-only`) mantiene la jerarquía de encabezados que recorren los lectores de pantalla. Lo mismo en el resto de páginas: el login, el alta, "Préstamos" y el detalle del libro (el título del libro es su `<h1>`).

**4. `autenticadoGuard`, `rolGuard` y el login (simulado) que vuelve a `next`:**

```ts
// core/auth/guards.ts
import { inject } from '@angular/core';
import {
  CanActivateFn,
  CanDeactivateFn,
  CanMatchFn,
  RedirectCommand,
  Router,
} from '@angular/router';
import { Confirmaciones } from '../../shared/components/confirmar/confirmaciones';
import { AuthStore } from './auth-store';
import { ConCambios } from './interfaces/auth.models';
import { RUTA_LOGIN } from '../config';

export const autenticadoGuard: CanActivateFn = (_route, state) => {
  if (inject(AuthStore).autenticado()) return true;
  const router = inject(Router);
  const login = router.parseUrl(`${RUTA_LOGIN}?next=${encodeURIComponent(state.url)}`);
  return new RedirectCommand(login, { replaceUrl: true });
};

/** canMatch: si no tiene el rol, la ruta "no existe" (y al navegar no se descarga; el preloading, sí). */
export const rolGuard =
  (rol: string): CanMatchFn =>
  () =>
    inject(AuthStore).tieneRol(rol);

export const cambiosSinGuardarGuard: CanDeactivateFn<ConCambios> = (componente) =>
  !componente.tieneCambios() ||
  inject(Confirmaciones).preguntar(
    'Cambios sin guardar',
    'Tienes cambios sin guardar. ¿Salir igualmente?',
  );
```

```ts
// shared/components/confirmar/confirmaciones.ts
import { Service } from '@angular/core';

/**
 * Preguntas de sí o no al usuario. Quien pregunta recibe una Promise y no sabe cómo se pregunta:
 * aquí, con el confirm() del navegador (que solo muestra el mensaje); en el módulo 55, con un
 * diálogo del CDK que usa también el título.
 */
@Service()
export class Confirmaciones {
  preguntar(titulo: string, mensaje: string): Promise<boolean> {
    return Promise.resolve(confirm(mensaje));
  }
}
```

`Confirmaciones` vive en `shared/` (no sabe nada de libros ni de sesiones), y `core/` puede importar de `shared/` (módulo 40).

```ts
// core/auth/login/login.ts
import { Component, inject, input } from '@angular/core';
import { Router } from '@angular/router';
import { AuthStore } from '../auth-store';
import { destinoSeguro } from '../destino';

const PERMISOS_BIBLIOTECARIO = [
  'catalogo.view_libro',
  'catalogo.add_libro',
  'catalogo.change_libro',
  'catalogo.delete_libro',
];

/** Login simulado (el de verdad, contra /api/v1/auth/login/, llega en el módulo 51). */
@Component({
  selector: 'app-login',
  templateUrl: './login.html',
})
export default class Login {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  /** ?next=/prestamos (llega como input gracias a withComponentInputBinding) */
  readonly next = input<string>();
  protected readonly permisosBiblio = PERMISOS_BIBLIOTECARIO;

  protected entrar(permisos: string[], roles: string[]): void {
    this.auth.iniciarSesion(['catalogo.view_libro', ...permisos], roles);
    // solo rutas internas: ?next=https://malo.example no debe sacarnos de la app
    this.router.navigateByUrl(destinoSeguro(this.next()), { replaceUrl: true });
  }
}
```

```html
<!-- core/auth/login/login.html -->
<main>
  <h1>Iniciar sesión</h1>
  <button id="lector" type="button" (click)="entrar([], [])">Entrar como lector</button>
  <button id="bibliotecario" type="button" (click)="entrar(permisosBiblio, ['bibliotecario'])">
    Entrar como bibliotecario
  </button>
</main>
```

> 🔐 Sin comprobar `next`, `/login?next=https://malo.example` sería un ***open redirect***: un enlace con tu dominio que, tras iniciar sesión, lleva a una web falsa. `destinoSeguro` solo deja ir a rutas de la propia app. Mirar el texto (`next.startsWith('/')`) no basta: `//malo.example` también empieza por `/`. Por eso se deja decidir al analizador de URL del navegador y se compara el origen (el módulo 60 lo estudia a fondo):

```ts
// core/auth/destino.ts
/**
 * ¿A dónde ir tras el login? Solo a una ruta de NUESTRA aplicación.
 *
 * No basta con mirar el texto ("empieza por / y no por //"): los navegadores quitan tabuladores y
 * saltos de línea de las URL, así que "/\t/malicioso.com" pasa ese filtro y location.href lo
 * convierte en "//malicioso.com". Mejor dejar que el analizador de URL del navegador decida y
 * comparar el origen.
 */
export function destinoSeguro(
  next: string | null | undefined,
  origen = globalThis.location?.origin ?? 'http://localhost',
  porDefecto = '/catalogo',
): string {
  if (!next) return porDefecto;
  let url: URL;
  try {
    url = new URL(next, origen);
  } catch {
    return porDefecto;
  }
  if (url.origin !== origen) return porDefecto; // otro dominio, javascript:, data:…
  return url.pathname + url.search + url.hash; // siempre relativa: "/prestamos?page=2"
}
```

**5. `cambiosSinGuardarGuard` en el alta:**

```ts
// features/catalogo/pages/alta-libro/alta-libro.ts
import { Component, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Autofocus } from '../../../../shared/directives/autofocus';
import { RequierePermiso } from '../../../../core/auth/permisos/requiere-permiso';
import { ConCambios } from '../../../../core/auth/interfaces/auth.models';

const RUTA_CATALOGO = '/catalogo';

/** Esqueleto del alta: el formulario de verdad (Signal Forms) llega en el módulo 53. */
@Component({
  selector: 'app-alta-libro',
  imports: [Autofocus, RequierePermiso],
  templateUrl: './alta-libro.html',
})
export default class AltaLibro implements ConCambios {
  private readonly router = inject(Router);
  readonly sucio = signal(false);

  tieneCambios(): boolean {
    return this.sucio();
  }

  protected guardar(evento: Event): void {
    evento.preventDefault();
    this.sucio.set(false); // guardado (simulado): ya no hay cambios que perder
    this.router.navigateByUrl(RUTA_CATALOGO);
  }

  protected cancelar(): void {
    this.router.navigateByUrl(RUTA_CATALOGO); // el guard pregunta si hay cambios
  }
}
```

```html
<!-- features/catalogo/pages/alta-libro/alta-libro.html -->
<h1>Nuevo libro</h1>
<form (submit)="guardar($event)" (input)="sucio.set(true)">
  <label>Título <input name="titulo" appAutofocus /></label>
  <label>ISBN <input name="isbn" /></label>
  <button type="submit" appRequierePermiso="catalogo.add_libro">Guardar</button>
  <button type="button" (click)="cancelar()">Cancelar</button>
</form>
```

**6. View Transitions.** Sin portada en los datos de prueba (la subida de portadas es del módulo 51), anima el **título**: mismo `view-transition-name` en la tarjeta y en el detalle:

```html
<!-- libro-card.html -->
<h3 [style.view-transition-name]="'titulo-' + libro().id">
  <a [routerLink]="['/catalogo/libros', libro().id]" [appResaltar]="libro().titulo" [termino]="termino()"></a>
</h3>

<!-- detalle-libro.html -->
<h1 tarjeta-titulo [style.view-transition-name]="'titulo-' + libro().id">{{ libro().titulo }}</h1>
```

Con una portada sería igual, poniendo el nombre en el `<img>`.

**Tests.** Para probar *routes*, `RouterTestingHarness` monta el router de verdad con tus `routes`. Un `httpResource` mantiene la app "inestable" hasta que su *request* se responde, así que `await harness.navigateByUrl(...)` no termina si antes no respondes. Este *helper* espera a que llegue la *request* y la responde:

```ts
// testing/responder.ts
import { HttpRequest } from '@angular/common/http';
import { HttpTestingController } from '@angular/common/http/testing';

/**
 * Espera a que llegue una petición a `url` (sin contar los query params) y la responde.
 * Necesario cuando un httpResource (que dispara su petición de forma asíncrona) impide
 * que whenStable() termine. Devuelve la petición para comprobar parámetros o cabeceras.
 */
export async function responder(
  http: HttpTestingController,
  url: string,
  cuerpo: unknown,
  opciones?: { status?: number; statusText?: string; headers?: Record<string, string> },
): Promise<HttpRequest<unknown>> {
  for (let i = 0; i < 100; i++) {
    const peticiones = http.match((r) => r.url === url);
    if (peticiones.length) {
      peticiones.forEach((p) => p.flush(cuerpo as never, opciones));
      return peticiones[0].request;
    }
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error(`No ha llegado ninguna petición a ${url}`);
}
```

```ts
// app.spec.ts
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Title } from '@angular/platform-browser';
import { provideRouter, Router, TitleStrategy, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { routes } from './app.routes';
import { LIBROS_DE_PRUEBA } from './features/catalogo/services/datos-prueba';

const LIBRO = LIBROS_DE_PRUEBA[0];
import { Almacenamiento, AlmacenamientoMemoria } from './core/almacenamiento';
import { AuthStore } from './core/auth/auth-store';
import { Confirmaciones } from './shared/components/confirmar/confirmaciones';
import { responder } from './testing/responder';
import { TituloConSufijo } from './core/titulo';

async function app() {
  TestBed.configureTestingModule({
    providers: [
      provideRouter(routes, withComponentInputBinding()),
      { provide: TitleStrategy, useClass: TituloConSufijo },
      { provide: Almacenamiento, useClass: AlmacenamientoMemoria },
      provideHttpClientTesting(),
    ],
  });
  const harness = await RouterTestingHarness.create();
  const router = TestBed.inject(Router);
  const el = () => harness.fixture.nativeElement as HTMLElement;
  const ir = async (url: string) => {
    await harness.navigateByUrl(url);
    await harness.fixture.whenStable();
  };
  return { harness, router, el, ir };
}

describe('Rutas de la biblioteca', () => {
  it('sin sesión → /login?next=…; al entrar vuelve a next', async () => {
    const { router, el, ir, harness } = await app();
    await ir('/prestamos');
    expect(router.url).toBe('/login?next=%2Fprestamos');
    expect(TestBed.inject(Title).getTitle()).toBe('Iniciar sesión · Biblioteca');

    el().querySelector<HTMLButtonElement>('#lector')!.click();
    await harness.fixture.whenStable();
    await new Promise((r) => setTimeout(r)); // la navegación de vuelta es asíncrona
    await harness.fixture.whenStable();
    expect(router.url).toBe('/prestamos');
    expect(TestBed.inject(Title).getTitle()).toBe('Mis préstamos · Biblioteca');
    expect(el().querySelector('header nav')?.textContent).toContain('Catálogo');
  });

  it('next con una URL externa se ignora', async () => {
    const { router, el, ir, harness } = await app();
    await ir('/login?next=https://malo.example');
    el().querySelector<HTMLButtonElement>('#lector')!.click();
    await new Promise((r) => setTimeout(r));
    await harness.fixture.whenStable();
    expect(router.url).toBe('/catalogo');
  });

  it('admin: canMatch deja pasar al bibliotecario; al lector le sale el 404', async () => {
    const { router, el, ir } = await app();
    TestBed.inject(AuthStore).iniciarSesion([], []);
    await ir('/admin');
    expect(router.url).toBe('/admin'); // la URL se queda, pero coincide con **
    expect(el().textContent).toContain('Página no encontrada');
    expect(el().querySelector('a[href="/admin"]')).toBeNull();

    TestBed.inject(AuthStore).iniciarSesion([], ['bibliotecario']);
    await ir('/admin'); // ⚠️ misma URL que la actual: el router la IGNORA (onSameUrlNavigation)
    expect(el().textContent).toContain('Página no encontrada');
    await ir('/prestamos');
    await ir('/admin');
    expect(el().querySelector('h1')?.textContent).toBe('Administración');
  });

  it('URL desconocida → página 404 con título', async () => {
    const { el, ir } = await app();
    await ir('/no-existe');
    expect(el().textContent).toContain('Página no encontrada');
    expect(TestBed.inject(Title).getTitle()).toBe('No encontrado · Biblioteca');
  });

  it('título dinámico con el resolver del libro', async () => {
    const { harness } = await app();
    const http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthStore).iniciarSesion([], []);
    const navegacion = harness.navigateByUrl('/catalogo/libros/1');
    await responder(http, '/api/v1/libros/1/', { id: 1, titulo: 'Dune' }); // el resolver
    await responder(http, '/api/v1/libros/1/', { ...LIBRO, id: 1 }); // el httpResource de la página
    await navegacion;
    expect(TestBed.inject(Title).getTitle()).toBe('Dune · Biblioteca');
  });

  it('canDeactivate: con cambios pregunta; si dices que no, te quedas', async () => {
    const { router, el, ir, harness } = await app();
    TestBed.inject(AuthStore).iniciarSesion(['catalogo.add_libro'], ['bibliotecario']);
    await ir('/catalogo/nuevo');
    const titulo = el().querySelector<HTMLInputElement>('input[name=titulo]')!;
    titulo.value = 'Dune';
    titulo.dispatchEvent(new Event('input', { bubbles: true }));
    await harness.fixture.whenStable();

    const preguntar = vi
      .spyOn(TestBed.inject(Confirmaciones), 'preguntar')
      .mockResolvedValue(false);
    await ir('/prestamos');
    expect(preguntar).toHaveBeenCalledOnce();
    expect(router.url).toBe('/catalogo/nuevo');

    preguntar.mockResolvedValue(true);
    await ir('/prestamos');
    expect(router.url).toBe('/prestamos');
  });
});
```

> 🔎 **Trampa comprobada en el test de `admin`:** tras iniciar sesión como bibliotecario, volver a navegar a `/admin` estando ya en `/admin` **no hace nada**. El router ignora la navegación a la misma URL (`onSameUrlNavigation: 'ignore'`) y sigue mostrando el 404. Hay que ir a otra *route* y volver. Ese mismo detalle explica muchos "el *guard* no se vuelve a ejecutar" en apps reales.

```ts
// features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.spec.ts
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { responder } from '../../../../testing/responder';
import { LIBROS_DE_PRUEBA } from '../../services/datos-prueba';
import PaginaDetalleLibro from './pagina-detalle-libro';

describe('PaginaDetalleLibro (id como input + httpResource)', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;
  const h1 = () => harness.routeNativeElement?.querySelector('h1')?.textContent?.trim();

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(
          [{ path: 'catalogo/libros/:id', component: PaginaDetalleLibro }],
          withComponentInputBinding(),
        ),
        provideHttpClientTesting(), // HttpClient ya está provisto por defecto en Angular 22
      ],
    });
    http = TestBed.inject(HttpTestingController);
    harness = await RouterTestingHarness.create();
  });

  it('navegar de un libro a otro reutiliza el componente y recarga', async () => {
    // no se puede hacer await de la navegación antes de responder: el recurso la mantiene "inestable"
    const navegacion = harness.navigateByUrl('/catalogo/libros/1', PaginaDetalleLibro);
    await responder(http, '/api/v1/libros/1/', LIBROS_DE_PRUEBA[0]);
    const primero = await navegacion;
    await harness.fixture.whenStable();
    expect(h1()).toBe('Dune');

    harness
      .routeNativeElement!.querySelector<HTMLAnchorElement>('a[href="/catalogo/libros/2"]')!
      .click();
    await responder(http, '/api/v1/libros/2/', LIBROS_DE_PRUEBA[1]);
    await harness.fixture.whenStable();
    expect(harness.routeDebugElement?.componentInstance).toBe(primero); // MISMA instancia
    expect(h1()).toBe('Cien años de soledad');
  });

  it('error → reintentar', async () => {
    const navegacion = harness.navigateByUrl('/catalogo/libros/99');
    await responder(http, '/api/v1/libros/99/', 'no', { status: 404, statusText: 'Not Found' });
    await navegacion;
    await harness.fixture.whenStable();
    const el = harness.routeNativeElement!;
    expect(el.querySelector('[role=alert]')).not.toBeNull();

    el.querySelector<HTMLButtonElement>('[role=alert] button')!.click();
    await responder(http, '/api/v1/libros/99/', LIBROS_DE_PRUEBA[2]);
    await harness.fixture.whenStable();
    expect(h1()).toBe('Hijos de Dune');
  });
});
```

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.spec.ts
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
import { provideCatalogo } from '../../catalogo.config';
import CatalogoPage from './catalogo-page';

async function abrir(url = '/catalogo') {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: 'catalogo', component: CatalogoPage }], withComponentInputBinding()),
      provideCatalogo({ tamanoPagina: 2 }),
    ],
  });
  const harness = await RouterTestingHarness.create();
  const cmp = await harness.navigateByUrl(url, CatalogoPage);
  const el = harness.routeNativeElement!;
  const router = TestBed.inject(Router);
  const estable = () => harness.fixture.whenStable();
  return { harness, cmp, el, router, estable };
}

function escribir(el: HTMLElement, texto: string) {
  const campo = el.querySelector<HTMLInputElement>('input[type=search]')!;
  campo.value = texto;
  campo.dispatchEvent(new Event('input'));
}

const titulos = (el: HTMLElement) =>
  Array.from(el.querySelectorAll('app-libro-card h3')).map((h) => h.textContent?.trim());

describe('CatalogoPage (filtros y página en la URL)', () => {
  it('pagina de 2 en 2 con ?page y vuelve a la 1 al filtrar', async () => {
    const { el, router, estable, cmp } = await abrir();
    expect(titulos(el)).toEqual(['Dune', 'Cien años de soledad']);

    el.querySelectorAll<HTMLButtonElement>('app-paginador button')[1].click(); // Siguiente
    await estable();
    expect(router.url).toBe('/catalogo?page=2');
    expect(titulos(el)).toEqual(['Hijos de Dune', 'La mano izquierda de la oscuridad']);

    escribir(el, 'dune');
    await estable();
    expect(router.url).toBe('/catalogo?search=dune'); // page desaparece: vuelve a la 1
    expect(cmp.page()).toBe(1);
    expect(cmp.total()).toBe(2);
  });

  it('la URL manda: abrir un enlace compartido restaura filtros y página', async () => {
    const { el, cmp } = await abrir('/catalogo?search=a&disponibles=true&page=2');
    expect(cmp.filtros()).toEqual({ texto: 'a', soloDisponibles: true });
    expect(cmp.page()).toBe(2);
    expect(el.querySelector<HTMLInputElement>('input[type=search]')!.value).toBe('a');
    expect(el.querySelector<HTMLInputElement>('input[type=checkbox]')!.checked).toBe(true);
  });

  it('sin query params, los valores por defecto (no undefined ni NaN)', async () => {
    const { harness, cmp } = await abrir('/catalogo?search=x&page=3');
    await harness.navigateByUrl('/catalogo');
    expect(cmp.search()).toBe('');
    expect(cmp.page()).toBe(1);
    expect(cmp.disponibles()).toBe(false);
    await harness.navigateByUrl('/catalogo?disponibles=0'); // solo "true" activa el filtro
    expect(cmp.disponibles()).toBe(false);
  });

  it('el check "solo disponibles" va a la URL y quita los agotados', async () => {
    const { el, router, estable, cmp } = await abrir();
    const check = el.querySelector<HTMLInputElement>('input[type=checkbox]')!;
    check.checked = true;
    check.dispatchEvent(new Event('change'));
    await estable();
    expect(router.url).toBe('/catalogo?disponibles=true');
    expect(cmp.total()).toBe(4);
  });

  it('vista compacta con Lista<T> y plantilla de fila', async () => {
    const { el, estable } = await abrir();
    Array.from(el.querySelectorAll('button'))
      .find((b) => b.textContent?.includes('Vista compacta'))!
      .click();
    await estable();
    const filas = Array.from(el.querySelectorAll('app-lista li')).map((li) =>
      li.textContent?.trim(),
    );
    expect(filas).toEqual([
      '1. Dune — Frank Herbert',
      '2. Cien años de soledad — Gabriel García Márquez',
    ]);
  });

  it('la reserva de la lista llega al carrito', async () => {
    const { el } = await abrir();
    el.querySelector<HTMLButtonElement>('app-libro-card button')!.click();
    expect(TestBed.inject(CarritoReservas).total()).toBe(1);
  });

  it('cada tarjeta enlaza a su detalle', async () => {
    const { el } = await abrir();
    expect(el.querySelector('app-libro-card h3 a')?.getAttribute('href')).toBe(
      '/catalogo/libros/1',
    );
  });

  it('exporta a CSV cargando el exportador bajo demanda (injectAsync)', async () => {
    const { cmp } = await abrir();
    let blob: Blob | undefined;
    URL.createObjectURL = (b: Blob) => ((blob = b), 'blob:x'); // jsdom no lo implementa
    URL.revokeObjectURL = () => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await cmp.exportar();
    const texto = await blob!.text();
    expect(texto).toContain('id;titulo;autores;disponibles');
    expect(texto).toContain('"Dune";"Frank Herbert"');
    expect(click).toHaveBeenCalledOnce();
    click.mockRestore();
  });
});
```

Los specs de `LibroCard` necesitan ahora `provideRouter([])`, porque la tarjeta usa `RouterLink`.

```bash
ng test --watch=false     # 27 archivos, 84 tests
```

**7. *Chunks* y *preloading*.** `ng build` ya muestra un *chunk* por página (`login`, `layout-privado`, `catalogo-page`, `pagina-detalle-libro`, `alta-libro`, `listado-prestamos`, `admin-page`, `no-encontrado`, `lab-fugas`…). En DevTools → *Network* (filtro JS), al abrir la app en `/login` se piden todos justo después de arrancar. Este script lo comprueba contra el *build* de producción, servido con un pequeño servidor con *fallback* a `index.html` (como hará nginx):

```python
# scripts/servidor_spa.py
"""Sirve un build de Angular con fallback a index.html (como hará nginx). Uso: servidor_spa.py RAIZ PUERTO"""
import http.server, os, sys
raiz, puerto = sys.argv[1], int(sys.argv[2])
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=raiz, **k)
    def log_message(s, *a): pass
    def send_head(s):
        if not os.path.exists(os.path.join(raiz, s.path.split('?')[0].lstrip('/'))): s.path = '/index.html'
        return super().send_head()
http.server.ThreadingHTTPServer(('', puerto), H).serve_forever()
```

```python
# scripts/comprobar-rutas.py
"""Ejercicio 7 del módulo 50. Uso:
  ng build --verbose | grep chunk- > /tmp/build50.txt
  python3 scripts/servidor_spa.py dist/frontend/browser 8766 &
  python3 scripts/comprobar-rutas.py
"""
import json, re
from playwright.sync_api import sync_playwright
nombres = {}
for linea in open('/tmp/build50.txt'):
    m = re.match(r'(chunk-\S+\.js)\s+\|\s+(\S+)', linea)
    if m and m.group(2) != '-': nombres[m.group(1)] = m.group(2)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    js = []
    pg.on("request", lambda r: r.url.endswith('.js') and js.append(r.url.rsplit('/', 1)[-1]))
    pg.route("**/api/v1/libros/1/", lambda r: r.fulfill(json={"id": 1, "titulo": "Dune", "isbn": "9780441172719", "autores": ["Frank Herbert"], "publicado": "1965-08-01", "ejemplares_disponibles": 2}))
    pg.add_init_script("""
      window.__vt = 0;
      const orig = document.startViewTransition?.bind(document);
      if (orig) document.startViewTransition = (cb) => { window.__vt++; return orig(cb); };
    """)
    pg.goto("http://localhost:8766/catalogo"); pg.wait_for_selector("#lector")
    print("URL:", pg.url, "| título:", pg.title())
    pg.wait_for_timeout(1500)
    print("Tras arrancar en /login:", [nombres.get(j, j) for j in js])
    n = len(js)
    pg.click("#lector"); pg.wait_for_selector("app-libro-card"); pg.wait_for_timeout(1000)
    print("Tras entrar:", [nombres.get(j, j) for j in js[n:]], "| URL:", pg.url, "| título:", pg.title())
    n = len(js)
    pg.click("app-libro-card h3 a"); pg.wait_for_selector("app-detalle-libro h1"); pg.wait_for_timeout(300)
    print("Al abrir el detalle:", [nombres.get(j, j) for j in js[n:]], "| título:", pg.title(), "| view transitions:", pg.evaluate("window.__vt"))
    print("view-transition-name del h1:", pg.eval_on_selector("app-detalle-libro h1", "e => getComputedStyle(e).viewTransitionName"))
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> URL: http://localhost:8766/login?next=%2Fcatalogo | título: Iniciar sesión · Biblioteca
> Tras arrancar en /login: [..., 'login', 'layout-privado', 'catalogo-page', 'alta-libro', 'pagina-detalle-libro',
>                           'prestamos-routes', 'admin-routes', 'lab-fugas', 'no-encontrado', ..., 'admin-page', 'listado-prestamos']
> Tras entrar: [] | URL: http://localhost:8766/catalogo | título: Catálogo · Biblioteca
> Al abrir el detalle: [] | título: Dune · Biblioteca | view transitions: 3
> view-transition-name del h1: titulo-1
> ```
>
> Gracias al *preloading*, al entrar y al abrir el detalle **no se descarga nada**: ya estaba todo. La contrapartida también se ve: se descargan `admin-page` (un lector nunca lo verá) y `lab-fugas`, que con Chart.js pesa ~60 KB comprimido. En una app grande, usa una `PreloadingStrategy` propia como la `PrecargaSeleccionada` del §9.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué diferencia hay entre `canMatch` y `canActivate`?
2. ¿Por qué los filtros de un listado deberían estar en la URL?
3. ¿Qué problema resuelve `withComponentInputBinding` al navegar entre `/libros/1` y `/libros/2`?
4. ¿*Resolver* o cargar en el *component*? ¿Qué ventajas tiene cada uno?
5. ¿Cómo funciona el *lazy loading* y qué hace el *preloading*?
6. ¿Por qué un *guard* no es una medida de seguridad?
7. Tras cada despliegue, Sentry se llena de `Failed to fetch dynamically imported module`. ¿Qué pasa y cómo lo resuelves sin crear un bucle de recargas?
