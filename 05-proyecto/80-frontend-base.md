# 80 · Proyecto: el *frontend* (I) — base, *session*, hogares y movimientos

> **Objetivo:** construir la app Angular 22 del proyecto sobre la API de los módulos 71-79: proyecto con Tailwind, Material y fuentes propias; **arquitectura por *features*** (*pages*, *components*, *services* e *interfaces*) con las fronteras comprobadas por ESLint; **tipos generados del *OpenAPI schema***; *interceptors* (*headers*, errores con el formato de la API, JWT con *refresh* único); ***server state* con TanStack Query** y ***client state* con signals y SignalStore**; la URL como *source of truth* (hogar activo y filtros); lista de movimientos con ***virtual scroll* y *cursor pagination***; *form* con **Signal Forms** y un *custom control*; y categorías con **CDK *drag and drop*** y *optimistic update*. En el módulo 81 llegan el *real-time*, los tickets, las importaciones, el *dashboard*, los informes, el *backoffice* y la PWA.
>
> **Módulos que se aplican:** 40-63 (todo Angular), 37 (cursor), 38 (*schema* y errores), 51 (HTTP), 52 (*cache* y TanStack Query), 53 (Signal Forms), 54 (*state*), 55 (CDK y Material), 56 (Tailwind).

![La lista de movimientos con virtual scroll](img/80-movimientos.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el mapa: el resto del módulo es mucho código, y aquí verás por qué cada pieza está donde está.

### El problema, con un ejemplo que ya conoces

La forma ingenua de hacer la pantalla de movimientos: el *component* hace `http.get()` en `ngOnInit`, guarda el resultado en una propiedad y lo pinta. En la demo funciona. Con el uso real aparecen cinco problemas:

1. **Datos repetidos y datos viejos.** Vas a categorías y vuelves: otra *request*, y la lista parpadea en blanco. Creas un movimiento en el diálogo: la lista no se entera, porque nadie le avisa.
2. **El filtro se pierde.** Filtras por "bar" y pulsas F5, o mandas el enlace: aparece la lista sin filtrar. "Atrás" no deshace el filtro.
3. **El token caduca a la vez para todos.** El *access token* de Gastos dura 10 minutos. Al caducar, las tres *requests* de la pantalla reciben un 401 a la vez. Si cada una pide su *refresh*, salen tres; el primero rota el *refresh token* y los otros dos llevan uno que ya está en la *blacklist*: **logout** en mitad de la pantalla.
4. **Cada pantalla trata los errores a su manera.** Una mira `error.status`, otra `error.error.detail`, otra nada.
5. **10 000 movimientos son 10 000 filas en el DOM.** El navegador se arrastra.

Este módulo resuelve cada uno con una pieza: **TanStack Query** guarda el *server state* en una *cache* (1); **la URL** guarda los filtros y el hogar (2); el **`AuthStore`** pide **un solo** *refresh* (3); los ***interceptors*** traducen los errores en un sitio (4); y el ***virtual scroll*** con ***cursor pagination*** pinta solo lo que se ve (5).

### La idea en una imagen: cada dato en su sitio

![Tres tipos de state: URL, server state y client state](img/80-estado.svg)

- **Server state** (movimientos, categorías, tickets): datos que **son del servidor**. Lo que tienes en el navegador es una **copia que envejece**. Lo gestiona TanStack Query: *cache*, *retries*, *invalidation*.
- **Client state** (el *access token*, el rol): datos **de la app**, síncronos, que no existen en ningún servidor. Van en *signals*: `AuthStore` es un *service* con *signals*, y `HogarStore`, un SignalStore.
- **Navigation state** (hogar y filtros): va **en la URL**. El *router* lo convierte en `input()`s del *component* (`withComponentInputBinding`), así que F5, "atrás" y los enlaces funcionan solos. `HogarStore` guarda una copia (`activoId`) que el *guard* fija a partir de la URL: manda la URL y el *store* la refleja (§6).
- **La URL manda**: la *queryKey* se construye con lo que dice la URL. Cambiar un filtro es **navegar**; la *query* cambia de clave y se pide sola.

Piensa en TanStack Query como **la nevera de casa**: guardas una copia de lo que compraste, con fecha (`staleTime`). Mientras está fresca, la usas sin ir a la tienda. Cuando sabes que algo ha cambiado (has creado un movimiento), le pones la etiqueta "caducado" (`invalidateQueries`) y la próxima vez se compra de nuevo.

| ¿Dónde guardo…? | Tipo | Herramienta |
|---|---|---|
| La lista de movimientos | *Server state* | `injectInfiniteQuery` (TanStack Query) |
| Las categorías del hogar | *Server state* (cambia poco) | `injectQuery` con `staleTime` de 5 minutos |
| El *access token* | *Client state* | Un *signal* en memoria (**nunca** en `localStorage`) |
| El hogar activo y el filtro `?q=bar` | *Navigation state* | La URL (`/hogares/3/movimientos?q=bar`) |
| Si el diálogo está abierto | *State* local del *component* | Un *signal* del propio *component* |

### Las *queryKey* son un árbol

Cada combinación de filtros es **una entrada distinta** de la *cache*. Para que "he creado un movimiento" refresque todas a la vez, las claves son jerárquicas: todo lo de un hogar cuelga de `['hogar', id]`.

![Invalidar una rama del árbol de queryKey](img/80-claves.svg)

### Pruébalo: la *cache* y la *invalidation* en 25 líneas

Sin Angular: `@tanstack/query-core` es el motor que usa `@tanstack/angular-query-experimental` por debajo.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/80-cache/` (la crea el primer comando), fuera de Gastos y sin Angular. `npm init -y` le da su propio `package.json`, así que `@tanstack/query-core` y `tsx` se quedan en su `node_modules/`. Crea ahí `cache.ts` con el código de abajo y ejecútalo con `npx tsx` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/80-cache && cd ~/cursos/labs/80-cache
npm init -y && npm pkg set type=module
npm i @tanstack/query-core@5 tsx
# crea cache.ts con el código de abajo
npx tsx cache.ts
```

```ts
// cache.ts — server state con claves jerárquicas (lo mismo que hace TanStack Query en Gastos)
import { QueryClient } from '@tanstack/query-core';

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } });

// La "API": solo cuenta y enseña las requests que llegan al servidor
async function getMovimientos(hogar: number, categoria: number) {
  console.log(`   → GET /hogares/${hogar}/movimientos?categoria=${categoria}`);
  return [`movimientos de ${hogar} de la categoría ${categoria}`];
}

// La pantalla: la clave sale de la URL (hogar y filtros)
function abrirLista(hogar: number, categoria: number) {
  return qc.fetchQuery({
    queryKey: ['hogar', hogar, 'movimientos', { categoria }],
    queryFn: () => getMovimientos(hogar, categoria),
  });
}

console.log('1. Abro /hogares/3/movimientos?categoria=7');  await abrirLista(3, 7);
console.log('2. Cambio el filtro a ?categoria=2');          await abrirLista(3, 2);
console.log('3. Pulso "atrás" (?categoria=7)');             await abrirLista(3, 7);
console.log('4. Miro el hogar 4');                          await abrirLista(4, 7);

console.log('5. Creo un movimiento en el hogar 3 → invalido ["hogar", 3, "movimientos"]');
await qc.invalidateQueries({ queryKey: ['hogar', 3, 'movimientos'] });

console.log('6. Vuelvo a ?categoria=7 y ?categoria=2 del hogar 3'); await abrirLista(3, 7); await abrirLista(3, 2);
console.log('7. Y al hogar 4');                             await abrirLista(4, 7);
```

```text
1. Abro /hogares/3/movimientos?categoria=7
   → GET /hogares/3/movimientos?categoria=7
2. Cambio el filtro a ?categoria=2
   → GET /hogares/3/movimientos?categoria=2
3. Pulso "atrás" (?categoria=7)
4. Miro el hogar 4
   → GET /hogares/4/movimientos?categoria=7
5. Creo un movimiento en el hogar 3 → invalido ["hogar", 3, "movimientos"]
6. Vuelvo a ?categoria=7 y ?categoria=2 del hogar 3
   → GET /hogares/3/movimientos?categoria=7
   → GET /hogares/3/movimientos?categoria=2
7. Y al hogar 4
```

Lo que tienes que ver:

- **El paso 3 no hace *request*.** La entrada `?categoria=7` sigue fresca (`staleTime` de 30 s): "atrás" es instantáneo.
- **Una invalidación, dos listas refrescadas** (paso 6), y el hogar 4 intacto (paso 7). Es la clave **parcial** `['hogar', 3, 'movimientos']`.
- Rompe algo: invalida con la clave completa `['hogar', 3, 'movimientos', { categoria: 7 }]` y en el paso 6 solo se pide `?categoria=7`. La lista de `?categoria=2` seguiría **enseñando datos viejos** sin que nada te avise. Y con `staleTime: 0`, el paso 3 vuelve a pedir.

### Los *interceptors*: lo que toda *request* necesita, en un solo sitio

Un *interceptor* es un *middleware* del `HttpClient`: cada *request* pasa por él a la ida y su *response* a la vuelta. Gastos tiene tres, y **el orden importa**:

![La cadena de interceptors y el refresh único](img/80-interceptores.svg)

- **`cabecerasInterceptor`** añade `Accept-Language` y un `X-Request-ID`, el mismo identificador que verás en el *log* de Django.
- **`erroresInterceptor`** convierte cualquier `HttpErrorResponse` en un `ErrorApi` con el formato de error de la API. Las pantallas preguntan `e.tipo === 'validacion'`, no por códigos HTTP.
- **`authInterceptor`** pone el `Authorization: Bearer`. Si la *response* es un 401, pide un *refresh* y reintenta. Va **el último** para ver el 401 original, antes de que se convierta en `ErrorApi`.
- **Un solo *refresh*** aunque fallen tres *requests* a la vez: `refrescar()` guarda el Observable en curso con `shareReplay` y las tres esperan al mismo.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| TanStack Query (`injectQuery`) | *Cache*, *retries* y *loading/error state* del *server state* | Cada pantalla reinventa "cargando…", recarga al volver y enseña datos viejos |
| *QueryKey* jerárquica `['hogar', h, …]` | Invalidar por ramas | Tras crear un movimiento, unas listas se actualizan y otras no |
| `invalidateQueries` tras una *mutation* | La *cache* se entera de lo que cambió | El movimiento nuevo no aparece hasta que pulsas F5 |
| Filtros y hogar en la URL (`withComponentInputBinding`) | F5, "atrás" y enlaces compartibles | Un F5 borra los filtros; una notificación no puede enlazar a `/hogares/3/tickets/7` |
| `AuthStore` con el *access* en un *signal* | El token no se puede robar desde `localStorage` con un XSS | Un *script* inyectado lee el token y se lo lleva |
| `refrescar()` con `shareReplay` | Un solo *refresh* para muchas *requests* con 401 | Varios *refresh* a la vez, el *refresh token* rota y el resto acaba en *logout* |
| *Interceptors* en el orden correcto | *Headers*, errores y JWT en un solo sitio | El 401 llega como `ErrorApi` a `authInterceptor` y nunca se refresca |
| Tipos generados del *OpenAPI schema* | El *backend* y el *frontend* no se desalinean | Renombras un campo en Django y el error salta en producción, no en `ng build` |
| `cdk-virtual-scroll-viewport` + `injectInfiniteQuery` | Miles de filas fluidas, por páginas | 10 000 nodos en el DOM; o una sola *request* gigante |
| `queryClient.clear()` en el *logout* | La *cache* no sobrevive al usuario | Otra persona entra en el mismo navegador y ve, un instante, los datos del anterior |
| Carpetas por *feature* + `eslint-plugin-boundaries` (`npm run lint`) | Cada capa y cada *feature* importa solo lo que le toca | Una *page* acaba usando el *service* de otra *feature*, un *component* hace HTTP… y nadie se entera hasta que cambiar una pantalla rompe otra |

### Dónde encaja en Gastos

- **Antes**: la API de los módulos 71-79. De ella usa el JWT con *refresh* en *cookie* `HttpOnly` y el formato de error único (71), los recursos anidados bajo `/hogares/{h}/` y la *cursor pagination* (73), y el *OpenAPI schema* que genera `drf-spectacular`.
- **Este módulo** construye `frontend/src/app/core/` (`auth/auth-store.ts`, `auth/auth.interceptor.ts`, `http/errores.ts`, `hogar/hogar-store.ts`, `api/tipos.ts`) y las primeras *features*: login, crear la cuenta y recuperar la contraseña, hogares, `movimientos/` y `categorias/`.
- **Después**, el módulo 81 se apoya en este árbol de claves: `core/tiempo-real/sincronizacion.ts` recibe un *event* por WebSocket e invalida `['hogar', h, recurso]`. El 82 prueba los *interceptors* con `HttpTestingController` y las pantallas con Playwright. El 83 sirve la app detrás de Caddy en el mismo origen que la API, lo que `proxy.conf.json` imita en desarrollo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Guardas la lista de movimientos en un <code>signal</code> de un <i>service</i> tras cada <code>http.get</code>. ¿Qué problemas tendrás que resolver a mano?</summary>

Todos los de TanStack Query: cuándo está vieja (*staleness*), recargar tras crear o borrar, *loading* y *error state*, *retries*, deduplicar dos *requests* iguales, guardar las páginas del *scroll* infinito… y borrar todo en el *logout*. Es *server state* metido en una herramienta de *client state*.
</details>

<details>
<summary>2. Creas un movimiento. La lista con <code>?q=bar</code> se actualiza, pero al quitar el filtro ves la lista de antes. ¿Qué has hecho mal?</summary>

Has invalidado con la clave **completa** (con los filtros), no con la parcial `['hogar', h, 'movimientos']`. Cada combinación de filtros es una entrada de la *cache*; solo la clave parcial las alcanza todas.
</details>

<details>
<summary>3. ¿Por qué <code>authInterceptor</code> es el último de la lista y no el primero?</summary>

Porque la *response* recorre los *interceptors* al revés. Siendo el último, es el primero en ver el error y recibe el `HttpErrorResponse` con `status === 401` original. Si fuera antes que `erroresInterceptor`, recibiría un `ErrorApi` y su comprobación del 401 no saltaría nunca.
</details>

<details>
<summary>4. Pregunta de entrevista: "¿Por qué guardas el <i>access token</i> en memoria y no en <code>localStorage</code>? ¿No se pierde con F5?"</summary>

En memoria no lo puede leer un *script* inyectado (XSS). Con F5 sí se pierde, pero el *refresh token* vive en una *cookie* `HttpOnly` que el navegador envía solo: `restaurarSesion()` (en `provideAppInitializer`) pide un *access* nuevo antes de pintar nada.
</details>

> **Ahora sí, el detalle.** La estructura de carpetas y las decisiones están en el apartado siguiente. Luego vienen la creación del proyecto (§1), los tipos generados (§2), los *interceptors* (§3), la *session* con el *refresh* único (§4), las *routes* con `canMatch` (§5), el login, el registro y el `HogarStore` (§6), el *shell* (§7), los movimientos con *virtual scroll* y *cursor pagination* (§8) y las categorías con *optimistic update* (§9). Si te pierdes, vuelve a las tres imágenes de arriba.

---

## Arquitectura del *frontend*

Antes de la primera línea de código, **dónde va cada archivo**. Gastos se organiza **por *features***: una carpeta por funcionalidad (movimientos, tickets, importaciones…) y, dentro de cada una, las mismas cuatro capas. Lo que existe una sola vez en la app va a `core/`; lo reutilizable sin dominio, a `shared/`.

![El árbol de src/app: core, shared y una carpeta por feature](img/80-arbol.svg)

```text
frontend/src/app/
├── app.ts · app.html · app.config.ts · app.routes.ts    composición: providers y rutas de primer nivel
├── core/                       una vez en toda la app (singletons)
│   ├── config.ts               APP_CONFIG (la URL de la API), esApiPropia(), RUTA_LOGIN, RUTA_HOGARES
│   ├── interfaces/             config.models.ts (AppConfig)
│   ├── api/                    esquema.ts (generado), tipos.ts (los tipos de la API), url.ts
│   ├── auth/                   AuthStore, interceptor JWT, guards
│   ├── http/                   cabeceras, errores (ErrorApi), avisos, errores de formulario, archivos
│   ├── hogar/                  HogarStore, HogaresApi, el guard y los catálogos del hogar (cuentas, categorías)
│   ├── layout/shell/           el shell: barra, menú lateral, selector de hogar
│   ├── notificaciones/         campana/, store, API e interfaces/ (módulo 81)
│   └── tiempo-real/            WebSocket, sincronización con la caché e interfaces/ (módulo 81)
├── shared/                     sin dominio: no conoce features ni la API
│   ├── components/             importe/, confirmar/, selector-categoria/, grafico/, estado-ticket/
│   ├── interfaces/             archivo.ts, datos-confirmar.ts, opcion-categoria.ts
│   └── utils/                  descargar.ts, flujos.ts (RETARDO_BUSQUEDA_MS)
├── features/
│   ├── movimientos/
│   │   ├── pages/movimientos/              la pantalla (/hogares/:id/movimientos)
│   │   ├── components/filtros-movimientos/
│   │   ├── components/dialogs/formulario-movimiento/
│   │   ├── services/movimientos-api.ts
│   │   └── interfaces/movimientos.models.ts
│   ├── auth/ · hogares/ · categorias/
│   └── dashboard/ · tickets/ · importaciones/ · presupuestos/ · informes/ · notificaciones/ · soporte/   (81)
└── testing/                    proveedores.ts: lo común de los tests (solo lo importan los *.spec.ts)
```

| Capa | Qué contiene | Ejemplo en Gastos |
|---|---|---|
| `pages/<pagina>/` | ***Smart components***: uno por *route*. Inyecta *services* y *stores*, coordina y pasa datos a sus *components* | `Movimientos`: lee los filtros de la URL, pide las páginas, abre el formulario y guarda |
| `components/<componente>/` | ***Presentational components***: solo `input()`, `output()` y `model()`. No inyectan *services* de datos ni `HttpClient` | `FiltrosMovimientos`: recibe los filtros y emite los cambios |
| `services/` | ***Data-access***: el único sitio con HTTP de la *feature* (`<feature>-api.ts`), sus *queries* y sus *resources* | `MovimientosApi`: listar, crear, actualizar, borrar, exportar |
| `interfaces/` | Los tipos de la *feature*: sus modelos, lo que comparten sus *pages* y *components*, y sus constantes | `ConsultaMovimientos`, `ModeloFormularioMovimiento` |
| `<feature>.routes.ts` | Las *routes* de la *feature*, si tiene varias bajo un prefijo | `tickets.routes.ts`: la lista y el detalle (81) |

Una carpeta por *component*: `nombre.ts`, `nombre.html`, `nombre.css` solo si tiene estilos, y `nombre.spec.ts` al lado.

### Por *features*, no por tipo

La alternativa clásica es agrupar por tipo: `components/`, `services/`, `models/`. Funciona con diez archivos; con cien, **cambiar una pantalla toca cinco carpetas** y nada impide que el *service* de tickets acabe usando el de movimientos "porque estaba a mano". Por *features*:

- **Todo lo de una funcionalidad está junto.** Para entender o borrar "presupuestos" basta con una carpeta.
- **Las dependencias se ven en las rutas de los `import`.** `'../../../movimientos/services/…'` desde presupuestos salta a la vista (y ESLint lo rechaza, abajo).
- **Cada *feature* se carga con *lazy loading***: `app.routes.ts` solo conoce sus *pages* y sus `*.routes.ts`.

### *Smart* y *presentational*

La *page* es la única que sabe de dónde salen los datos. Sus *components* reciben lo que pintan por `input()` y avisan por `output()`: se prueban sin HTTP, se reutilizan y no tienen sorpresas.

- `FiltrosMovimientos` no sabe nada del *router*: emite `cambio` y la *page* navega.
- `FormularioMovimiento` es un diálogo: recibe en `MAT_DIALOG_DATA` (su `input()`) las cuentas, las categorías y **cómo guardar**. Valida y arma el cuerpo; guardar en la API, y repartir los errores del servidor en sus campos, lo hace la *page* con su *service* (§8).
- `SubirTicket` (81) comprueba el archivo y pide a su *page* que lo suba; la *page* le pasa el progreso y el error.

Si un *component* necesita datos, se los da su *page*. Si dos *features* necesitan lo mismo: si es genérico, va a `shared/`; si es un *singleton* con *state* o con API, a `core/`. Así nacen `core/hogar/consultas.ts` (las cuentas y las categorías del hogar, que usan movimientos, tickets, importaciones, presupuestos y categorías) y `shared/components/selector-categoria/` (un *control* que no depende del tipo de la API).

### *Data-access*: el HTTP, solo en los *services*

`HttpClient` y los `HttpContext` viven en `features/<feature>/services/` y en `core/`. Las *pages* piden al *service* de su *feature* (`this.api.pagina(…)`) y las *queries* de TanStack Query solo envuelven esas llamadas. Cambiar un *endpoint* toca un archivo; probar una *page* es dar un *service* falso o responder con `HttpTestingController`.

Y el *state*, cada uno en su sitio (§0): ***server state*** en TanStack Query, ***client state*** en *signals* (`AuthStore`, un *service*) y SignalStore (`HogarStore`), ***navigation state*** en la URL. NgRx Store clásico (módulo 54) tendría sentido con mucho *client state* compartido entre *features* y la necesidad de DevTools o *time travel*; en Gastos casi todo es *server state*.

### Dónde vive cada tipo y cada constante

Las capas dicen dónde va el código; los tipos y las constantes también tienen su sitio, para que nadie tenga que buscar "¿dónde estaba `Categoria`?" ni encontrarse el mismo `300` en cuatro archivos:

| Qué | Dónde | Ejemplo en Gastos |
|---|---|---|
| Un tipo de una *feature* | `features/<f>/interfaces/<f>.models.ts`, nunca en su *service*, *page* o *component* | `ConsultaMovimientos`, `DatosIa` (tickets, 81) |
| Un tipo genérico, sin dominio | `shared/interfaces/`, un archivo por tipo | `DatosConfirmar`, `OpcionCategoria`, `Archivo` |
| Un tipo de la API | `core/api/tipos.ts` (alias del esquema generado) | `Movimiento`, `Problema` |
| Un tipo de `core` | `core/<área>/interfaces/` | `MensajeWs` (`core/tiempo-real/interfaces/`) |
| El *state* privado de un *store* | Junto a su *store* (no lo usa nadie más) | `EstadoHogar` en `hogar-store.ts` |
| La URL de la API | `inject(APP_CONFIG).apiUrl`, nunca `'/api/v1'` escrito a mano | `private readonly api = inject(APP_CONFIG).apiUrl` |
| Una constante de toda la app | `core/config.ts`, con nombre | `RUTA_LOGIN`, `RUTA_HOGARES` |
| Una constante genérica | Junto a su utilidad en `shared/utils/` | `RETARDO_BUSQUEDA_MS` |

El `APP_CONFIG` es el *injection token* del módulo 45, con `providedIn: 'root'` y una *factory*: existe aunque nadie lo provea, y un test lo cambia con `useValue`:

```typescript
// src/app/core/config.ts
import { inject, InjectionToken } from '@angular/core';

import { AppConfig } from './interfaces/config.models';

/**
 * La configuración de la app (módulo 45), en un solo sitio: quien necesita una URL de la API la construye con
 * `inject(APP_CONFIG).apiUrl`. La página y la API comparten origen (el proxy de `ng serve` en desarrollo, el del
 * servidor en producción), así que las URL son rutas relativas iguales en todos los entornos y no hace falta un
 * environment por entorno. Con factory: existe aunque nadie lo provea; un test la cambia con useValue.
 */
export const APP_CONFIG = new InjectionToken<AppConfig>('APP_CONFIG', {
  providedIn: 'root',
  factory: () => ({ apiUrl: '/api/v1' }),
});

/** ¿La petición va a NUESTRA API? A ninguna otra URL va el token. En un contexto de inyección (los interceptores lo son). */
export function esApiPropia(url: string): boolean {
  return url.startsWith(inject(APP_CONFIG).apiUrl);
}

/** Rutas de la app a las que se navega desde varios sitios (guards, login, cierre de sesión…). */
export const RUTA_LOGIN = '/login';
export const RUTA_HOGARES = '/hogares';
```

```typescript
// src/app/core/interfaces/config.models.ts
/** La configuración de la app: el valor de APP_CONFIG (core/config.ts). */
export interface AppConfig {
  apiUrl: string; // la API de Django
}
```

```typescript
// src/app/shared/utils/flujos.ts
/** Cuánto se espera a que la persona deje de escribir antes de buscar (debounceTime de los buscadores). */
export const RETARDO_BUSQUEDA_MS = 300;
```

- **Sin *environments*.** La página y la API comparten origen en todos los entornos, así que `/api/v1` vale igual en desarrollo y en producción. Si un día la API viviera en otro dominio, se cambia una línea: la *factory*.
- **`esApiPropia()` usa `inject`**: se llama desde los *interceptors*, que son un contexto de inyección. Es lo que decide a qué peticiones va el token (§4).
- **`RETARDO_BUSQUEDA_MS` está en `shared/utils/`**, no en `core/config.ts`: no es configuración de la app sino un valor de una utilidad sin dominio, que comparten los buscadores de varias *features* (los filtros de movimientos y el buscador de soporte, módulo 81). Y desde `shared/` lo podría usar cualquier *component* de `shared/`, que no puede importar `core/`.

### Las reglas, comprobadas por ESLint

![Quién puede importar a quién: las dependencias permitidas y las prohibidas](img/80-fronteras.svg)

| Desde | Puede importar | No puede |
|---|---|---|
| `features/<f>/pages` | sus *components*, *services* e *interfaces*; `shared`; `core` | otras *features* |
| `features/<f>/components` | sus *interfaces* y otros *components* de su *feature*; `shared` | *services*, `HttpClient`, `core`, *pages*, otras *features* |
| `features/<f>/services` | sus *interfaces*; `core`; `shared/utils` y `shared/interfaces` | *pages*, *components*, otras *features* |
| `features/<f>/interfaces` | `core/api` (tipos), `shared/interfaces` | todo lo demás |
| `features/<f>/<f>.routes.ts` | sus *pages* y *services*; `core` (*guards*) | otras *features* |
| `shared/**` | `shared/**` | `features/**`, `core/**` |
| `core/**` | `core/**`, `shared/**` | `features/**` |
| `app.*` | `core`, `shared`, las *pages* y `*.routes.ts` de las *features* | — |
| `testing/**` | `core`, `shared` | — (y solo lo importan los `*.spec.ts`) |

Un documento de reglas que nadie comprueba dura dos *sprints*. Por eso las reglas son **configuración de ESLint**: `angular-eslint` (las reglas de Angular para TypeScript y para los *templates*, también las de accesibilidad) más **`eslint-plugin-boundaries`**, que clasifica cada archivo en un *element* (`page`, `component`, `service`…) según su carpeta y comprueba cada `import` contra una lista de dependencias permitidas. `HttpClient` fuera de su sitio lo frena `no-restricted-imports`. Se instala en el §1 y se ejecuta con `npm run lint` (y en la CI, en el paso "fronteras", módulo 82):

```js
// eslint.config.js
// @ts-check
const eslint = require('@eslint/js');
const { defineConfig } = require('eslint/config');
const tseslint = require('typescript-eslint');
const angular = require('angular-eslint');
const boundaries = require('eslint-plugin-boundaries');

/**
 * Las capas del frontend (módulo 80). Cada carpeta es un "element" de eslint-plugin-boundaries; `feature` y `page`
 * se capturan de la ruta para poder decir "de SU feature".
 */
const ELEMENTOS = [
  { type: 'testing', pattern: 'src/app/testing' },
  { type: 'page', pattern: 'src/app/features/*/pages/*', capture: ['feature', 'page'] },
  { type: 'component', pattern: 'src/app/features/*/components', capture: ['feature'] },
  { type: 'service', pattern: 'src/app/features/*/services', capture: ['feature'] },
  { type: 'interfaces', pattern: 'src/app/features/*/interfaces', capture: ['feature'] },
  { type: 'feature', pattern: 'src/app/features/*', capture: ['feature'] }, // <feature>.routes.ts
  { type: 'core-api', pattern: 'src/app/core/api' },
  { type: 'core', pattern: 'src/app/core' },
  { type: 'shared-utils', pattern: 'src/app/shared/utils' },
  { type: 'shared-interfaces', pattern: 'src/app/shared/interfaces' },
  { type: 'shared', pattern: 'src/app/shared' },
  { type: 'app', pattern: 'src/app' }, // app.ts, app.config.ts, app.routes.ts
];

const MISMA = { feature: '{{from.element.captured.feature}}' };
const SHARED = ['shared', 'shared-utils', 'shared-interfaces'];

/** Quién puede importar a quién. Lo que no está aquí, está prohibido (default: 'disallow'). */
const REGLAS = [
  { from: 'app', to: [{ type: ['app', 'core', 'core-api', ...SHARED, 'feature', 'page'] }] },
  {
    from: 'feature',
    to: [{ type: ['page', 'service'], captured: MISMA }, { type: ['core', 'core-api'] }],
  },
  {
    from: 'page',
    to: [
      { type: 'page', captured: { ...MISMA, page: '{{from.element.captured.page}}' } }, // su carpeta
      { type: ['component', 'service', 'interfaces'], captured: MISMA },
      { type: ['core', 'core-api', ...SHARED] },
    ],
  },
  {
    from: 'component',
    to: [{ type: ['component', 'interfaces'], captured: MISMA }, { type: SHARED }],
  },
  {
    from: 'service',
    to: [
      { type: ['service', 'interfaces'], captured: MISMA },
      { type: ['core', 'core-api', 'shared-utils', 'shared-interfaces'] },
    ],
  },
  {
    from: 'interfaces',
    to: [{ type: 'interfaces', captured: MISMA }, { type: ['core-api', 'shared-interfaces'] }],
  },
  { from: 'core', to: [{ type: ['core', 'core-api', ...SHARED] }] },
  { from: 'core-api', to: [{ type: 'core-api' }] },
  { from: 'shared', to: [{ type: SHARED }] },
  { from: 'shared-utils', to: [{ type: ['shared-utils', 'shared-interfaces'] }] },
  { from: 'shared-interfaces', to: [{ type: 'shared-interfaces' }] },
  { from: 'testing', to: [{ type: ['testing', 'core', 'core-api', ...SHARED] }] },
];

module.exports = defineConfig([
  { ignores: ['src/app/core/api/esquema.ts'] }, // lo genera openapi-typescript
  {
    files: ['**/*.ts'],
    extends: [
      eslint.configs.recommended,
      tseslint.configs.recommended,
      tseslint.configs.stylistic,
      angular.configs.tsRecommended,
    ],
    processor: angular.processInlineTemplates,
    rules: {
      '@angular-eslint/directive-selector': [
        'error',
        { type: 'attribute', prefix: 'app', style: 'camelCase' },
      ],
      '@angular-eslint/component-selector': [
        'error',
        { type: 'element', prefix: 'app', style: 'kebab-case' },
      ],
      // los query params llegan como inputs (withComponentInputBinding): su nombre lo pone la URL
      '@angular-eslint/no-input-rename': ['error', { allowedNames: ['error_social', 'q'] }],
    },
  },
  {
    files: ['**/*.html'],
    extends: [angular.configs.templateRecommended, angular.configs.templateAccessibility],
    rules: {
      // $any() apaga la comprobación de tipos: se lee el elemento con una template reference variable
      '@angular-eslint/template/no-any': 'error',
    },
  },
  // ── Fronteras entre features, core y shared ──
  {
    files: ['src/app/**/*.ts'],
    plugins: { boundaries },
    settings: {
      'import/resolver': { node: { extensions: ['.ts'] } },
      'boundaries/elements': ELEMENTOS,
      'boundaries/files': [{ category: 'spec', pattern: '**/*.spec.ts' }],
    },
    rules: {
      'boundaries/no-unknown-files': 'error', // cada archivo, en una capa conocida
      'boundaries/no-unknown-dependencies': 'error', // y solo importa archivos de capas conocidas
      'boundaries/dependencies': [
        'error',
        {
          default: 'disallow',
          message:
            '{{from.element.types}}{{#if from.element.captured.feature}} «{{from.element.captured.feature}}»{{/if}} ' +
            'no puede importar {{to.element.types}}{{#if to.element.captured.feature}} «{{to.element.captured.feature}}»{{/if}} ' +
            '(reglas de dependencia del módulo 80)',
          policies: [
            { allow: { to: { module: { origin: ['external', 'core'] } } } }, // npm y Node
            ...REGLAS.map(({ from, to }) => ({
              from: { element: { type: from } },
              allow: { to: to.map((elemento) => ({ element: elemento })) },
            })),
            // un test mira su pieza por dentro: su feature entera, core, shared y testing/
            {
              from: { file: { categories: 'spec' } },
              allow: {
                to: [
                  { element: { captured: MISMA } },
                  { element: { type: ['core', 'core-api', 'testing', ...SHARED] } },
                ],
              },
            },
          ],
        },
      ],
    },
  },
  // ── HTTP solo en los services de cada feature y en core ──
  {
    files: ['src/app/**/*.ts'],
    ignores: [
      'src/app/features/*/services/**',
      'src/app/core/**',
      'src/app/testing/**',
      'src/app/app.config.ts', // provideHttpClient y los interceptores: la composición de la app
      '**/*.spec.ts',
    ],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@angular/common/http',
              message:
                'HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature.',
            },
          ],
        },
      ],
    },
  },
]);
```

- **`default: 'disallow'`**: lo que no está en `REGLAS`, está prohibido. Una dependencia nueva entre capas es una decisión que se escribe aquí, no un accidente.
- **`captured`** hace el "de SU *feature*": el *element* `page` captura `feature` y `page` de la ruta, y la regla exige `{{from.element.captured.feature}}` en el destino.
- **Los `*.spec.ts` tienen su regla**: un test mira su pieza por dentro (su *feature* entera, `core`, `shared` y `testing/`). `testing/` solo se puede importar desde un *spec*.
- **`boundaries/no-unknown-files`**: un archivo fuera de las carpetas previstas (`features/movimientos/utilidades.ts`) es un error, no una excepción silenciosa.

> 🔎 **Comprobado:** sin `'import/resolver': { node: { extensions: ['.ts'] } }`, `eslint-plugin-boundaries` no sabe a qué archivo apunta `'../../services/movimientos-api'` (sin extensión) y **no marca nada**: la configuración parece correcta y deja pasar todas las violaciones. Por eso la contraprueba del §10 es parte del montaje, no un extra.

### Alternativas: Nx y *micro-frontends*

| Opción | Qué es | Cuándo |
|---|---|---|
| **Carpetas por *feature* + ESLint** (Gastos) | Una app, fronteras dentro de ella comprobadas por el *linter* | Un equipo o pocos, una app desplegable. Lo más común en empresas con Angular |
| **Nx** | Un *monorepo* con librerías por dominio y por tipo (`feature`, `ui`, `data-access`, `util`), etiquetadas, y `@nx/enforce-module-boundaries` | Varias apps que comparten código (Gastos y el *backoffice* como apps separadas, módulo 63), equipos grandes, *builds* y tests solo de lo afectado |
| ***Micro-frontends*** (Module Federation, Native Federation) | Cada parte de la interfaz es una app que se despliega por separado y se compone en el navegador | Muchos equipos autónomos con ritmos de despliegue distintos. Cuesta: versiones compartidas, coherencia visual, rendimiento |

Las tres aplican la misma idea a escalas distintas: **la dirección de las dependencias es una decisión explícita y alguien la comprueba**. Las capas de Nx (`feature`, `ui`, `data-access`, `util`) son las de esta carpeta (`pages`, `components`, `services`, `interfaces`) convertidas en librerías.

Las formas de federar (Module Federation, Native Federation, Web Components) y lo que pregunta un entrevistador sobre *micro-frontends*, en el módulo 40 §9 ("Si alguien propone *micro-frontends*").

| Decisión | Por qué (módulo) |
|---|---|
| **Por *features*, con *pages*, *components*, *services* e *interfaces*** | Todo lo de una funcionalidad junto; dependencias visibles y comprobadas por ESLint (este apartado) |
| ***Server state* en TanStack Query** (movimientos, tickets, *dashboard*…) | *Cache* por clave, *retries*, *infinite scroll*, *mutations* e ***invalidation*** desde los *events* del WebSocket (52) |
| ***Client state* en signals / SignalStore** (*session*, hogar activo, campana) | Poco, síncrono y propio de la app; no hay nada que "cachear" (54) |
| **La URL manda**: `/hogares/3/movimientos?categoria=7&q=bar` | Enlaces que se pueden compartir, F5 y "atrás" funcionan, y las notificaciones pueden enlazar a cualquier pantalla (50) |
| **Tipos generados del *OpenAPI schema*** | Si el *backend* cambia un campo, `ng build` falla donde se usa (38) |
| **Todo con *lazy loading*** (también el *shell*) | El *login* descarga lo mínimo (57) |
| **Material para *components*, Tailwind para maquetar** | Cada uno en lo suyo, con los colores del *theme* de Material (55, 56) |
| ***Zoneless* y `OnPush` por defecto** | Lo que trae Angular 22 en un proyecto nuevo: la *change detection* la dirigen los *signals* (49) |

## 1. Crear el proyecto

> ⚠️ **Antes de empezar: lo que es del 81.** El código de este módulo es el del repositorio terminado, y cuatro piezas aún no existen si lo construyes paso a paso. Déjalas comentadas (o crea un *component* vacío) hasta el módulo 81 y `ng serve` compila:
> - En `app.routes.ts`, las *routes* `dashboard`, `tickets`, `importaciones`, `presupuestos`, `informes`, `notificaciones` y `soporte`. Coméntalas **y cambia `redirectTo: 'dashboard'` por `redirectTo: 'movimientos'`** hasta el 81. Si no, entrar en un hogar redirige a una *route* que no existe, `**` devuelve a `/hogares`, la lista vuelve a saltar al último hogar y así en bucle.
> - En `shell.ts` (§7), los *imports* de `Campana` y `Sincronizacion`, `Campana` en `imports` y la línea `inject(Sincronizacion).iniciar(...)`, con `<app-campana />` en su plantilla.
> - En `app.config.ts` (§4), `provideServiceWorker(...)` y su *import*: `@angular/service-worker` lo instala `ng add @angular/pwa` en el módulo 81 §7.
> - El ejercicio 2 (exportar CSV) usa `guardarArchivo` y `archivoDe` (`shared/utils/descargar.ts` y `core/http/archivos.ts`), que se escriben en el 81: hazlo después de ese módulo.
>
> `core/errores/recarga.ts`, en cambio, sí hace falta ya: cópialo de la biblioteca (`frontend/src/app/core/errores/recarga.ts`, módulo 50 §11), igual.

```bash
cd proyecto
npx @angular/cli@22 new gastos --directory frontend --style=tailwind --routing --ssr=false --zoneless \
    --ai-config=none --package-manager=npm
cd frontend
npm install @angular/material @angular/cdk @ngrx/signals @ngrx/operators \
    @tanstack/angular-query-experimental chart.js @fontsource/roboto material-symbols
```

Y el *linter* que comprueba las fronteras (apartado anterior):

```bash
npx ng add angular-eslint@22             # ESLint 10, typescript-eslint y angular-eslint: el target "lint" y "npm run lint"
npm install -D eslint-plugin-boundaries  # las reglas de dependencia entre capas
# eslint.config.js: el que crea ng add, ampliado con las fronteras (apartado "Arquitectura del frontend")
```

- **`--ssr=false`**: es una app privada tras un *login*; el SSR (*server-side rendering*, módulo 58) no aporta SEO ni velocidad de primera carga que importen aquí, y complica el WebSocket y la subida con XHR.
- **`--style=tailwind`** deja Tailwind 4 configurado con PostCSS: `.postcssrc.json` y un único archivo de estilos globales, `src/styles.css`, con el `@import 'tailwindcss'`.

Gastos usa dos archivos de estilos: `src/tailwind.css` (Tailwind y sus colores) y `src/styles.scss` (el *theme* de Material, que necesita Sass). Renombra el `src/styles.css` generado a `src/tailwind.css`, crea `src/styles.scss` y deja los dos en `styles`, en este orden (módulo 56).

Ajustes de `angular.json` (opciones de `build`):

```json
"styles": [
  "@fontsource/roboto/400.css",
  "@fontsource/roboto/500.css",
  "material-symbols/outlined.css",
  "src/tailwind.css",
  "src/styles.scss"
],
"outputPath": { "base": "dist/gastos", "media": "fuentes" }
```

y en la configuración `production`:

```json
"budgets": [
  { "type": "initial", "maximumWarning": "800kB", "maximumError": "1MB" },
  { "type": "anyComponentStyle", "maximumWarning": "4kB", "maximumError": "8kB" }
]
```

El *budget* inicial sube a 800 kB (módulo 57): Material, CDK y TanStack Query pesan más que el límite de un proyecto vacío, y el aviso sigue saltando si la app crece sin control.

y en `serve`: `"options": { "proxyConfig": "proxy.conf.json" }`.

**Fuentes propias, no de Google Fonts.** Las tipografías (Roboto y los iconos Material Symbols) se instalan con npm y se empaquetan con la app:

- no hay *requests* a terceros (privacidad, y una *Content Security Policy* (CSP) más simple, módulo 60);
- la PWA (módulo 81) funciona sin conexión con sus iconos;
- y el *build* no depende de la red.

> 🔎 **Comprobado:** con `<link href="https://fonts.googleapis.com/…">` en `index.html`, `ng build` intenta **incrustar** el CSS de la fuente (optimización por defecto en producción) y falla si no hay acceso a Google: `Inlining of fonts failed … returned status code: 403`. Con las fuentes en npm, el *build* es reproducible en cualquier sitio, también en la CI.

> 🔎 **Comprobado:** Angular copia los archivos que referencia el CSS (las fuentes) a una carpeta **`media/`** del resultado. ¡Es la misma ruta que `MEDIA_URL` de Django! El *proxy* (y el módulo 83) enviaría `/media/…` al *backend* y los iconos darían 404. `outputPath.media: "fuentes"` cambia esa carpeta.

```json
{
  "/api": { "target": "http://localhost:8000", "secure": false },
  "/media": { "target": "http://localhost:8000", "secure": false },
  "/ws": { "target": "http://localhost:8000", "secure": false, "ws": true }
}
```

`ng serve` reenvía la API y el WebSocket (`"ws": true`) al Django de desarrollo: para el navegador, todo es el mismo origen (*same-origin*), igual que en producción detrás de Caddy (módulo 83). Sin CORS y con la cookie de *refresh* funcionando.

```css
/* src/tailwind.css */
@import 'tailwindcss';

/* Los colores de Tailwind salen del tema de Material: bg-primario, text-error… (módulo 56) */
@theme {
  --color-primario: var(--mat-sys-primary);
  --color-superficie: var(--mat-sys-surface);
  --color-superficie-alta: var(--mat-sys-surface-container);
  --color-texto: var(--mat-sys-on-surface);
  --color-texto-suave: var(--mat-sys-on-surface-variant);
  --color-error: var(--mat-sys-error);
  /* light-dark(): legible (contraste ≥ 4,5:1, WCAG AA) sobre el fondo claro Y sobre el oscuro (módulo 82) */
  --color-gasto: light-dark(oklch(0.5 0.19 27), oklch(0.78 0.13 27));
  --color-ingreso: light-dark(oklch(0.46 0.12 150), oklch(0.8 0.14 150));
}

/* Tailwind 4 pinta los bordes con currentColor (negro): mejor el color de contorno suave del tema */
@layer base {
  *,
  ::before,
  ::after {
    border-color: var(--mat-sys-outline-variant);
  }
}
```

```scss
// src/styles.scss
@use '@angular/material' as mat;

html {
  color-scheme: light dark; /* sigue la preferencia del sistema */
  @include mat.theme(
    (
      color: (
        primary: mat.$azure-palette,
        tertiary: mat.$orange-palette,
      ),
      typography: Roboto,
      density: 0,
    )
  );
}

html,
body {
  height: 100%;
}

body {
  margin: 0;
  font-family: var(--mat-sys-body-large-font);
  background: var(--mat-sys-surface);
  color: var(--mat-sys-on-surface);
}

.tabular-nums {
  font-variant-numeric: tabular-nums;
}
```

> 🔎 **Comprobado:** en Tailwind 4 el color de borde por defecto es `currentColor`: con `border-b` en las filas de una lista, las líneas salen **negras**. La regla de `@layer base` las pone del color de contorno suave del *theme* de Material para toda la app.

## 2. Los tipos, generados del *schema*

Primero el montaje. `api:tipos` es un *script* de `package.json`, con `openapi-typescript` en `devDependencies` y **versión exacta**: con `npx openapi-typescript@7`, cada ejecución descargaría la última 7.x, y una nueva puede cambiar el formato de `esquema.ts` sin que nadie haya tocado nada (y el CI, que comprueba que no cambia, se pondría en rojo):

```json
"scripts": {
  "api:tipos": "openapi-typescript ../backend/schema.yml -o src/app/core/api/esquema.ts"
},
"devDependencies": {
  "openapi-typescript": "7.13.0"
},
"overrides": {
  "openapi-typescript": { "typescript": "$typescript" }
}
```

> 🔎 **Comprobado:** `npm install -D openapi-typescript` a secas falla con `ERESOLVE`: la versión 7 declara `typescript@^5` como *peer dependency* y Angular 22 usa TypeScript 6. El `overrides` le dice a npm que use el TypeScript del proyecto (`$typescript`, el de `devDependencies`). Genera el mismo `esquema.ts`: comprobado byte a byte.

Los pasos, en este orden:

1. Añade a `package.json` esas tres claves; el `overrides`, **antes** de instalar.
2. `npm install`.
3. Genera el *schema* y los tipos:

```bash
# en backend/: el esquema (módulo 38)
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
# en frontend/:
npm run api:tipos
```

`esquema.ts` (3 000 líneas generadas, no se edita a mano) describe cada *serializer*: `components["schemas"]["Movimiento"]`, `["MovimientoRequest"]` (con `COMPONENT_SPLIT_REQUEST`, lo que se envía y lo que se recibe son tipos distintos: `id` o `creado` no se envían)… Un archivo propio les pone nombres cortos:

```ts
// src/app/core/api/tipos.ts
/**
 * Tipos de la API, generados a partir del esquema OpenAPI del backend (módulo 38):
 *   npm run api:tipos   (openapi-typescript ../backend/schema.yml -o src/app/core/api/esquema.ts)
 * Aquí solo se les da un nombre corto. Si el backend cambia un campo, `ng build` falla donde se use.
 */
import type { components } from './esquema';

type S = components['schemas'];

export type Usuario = S['Usuario'];
export type RegistroNuevo = S['RegistroRequest']; // crear la cuenta y elegir la contraseña
export type NuevaPassword = S['NuevaPasswordRequest'];
export type Detalle = S['Detalle'];
export type Hogar = S['Hogar'];
export type HogarNuevo = S['HogarRequest'];
export type Cuenta = S['Cuenta'];
export type Categoria = S['Categoria'];
export type CategoriaNueva = S['CategoriaRequest'];
export type Movimiento = S['Movimiento'];
export type MovimientoNuevo = S['MovimientoRequest'];
export type Presupuesto = S['Presupuesto'];
export type Ticket = S['Ticket'];
export type ConfirmarTicket = S['ConfirmarTicketRequest'];
export type Importacion = S['Importacion'];
export type FilaImportacion = S['FilaImportacion'];
export type Dashboard = S['Dashboard'];
export type Informe = S['Informe'];
export type Notificacion = S['Notificacion'];

export type Rol = 'admin' | 'miembro' | 'lector';

/** Respuesta de la paginación por cursor de DRF (módulo 37). */
export interface PaginaCursor<T> {
  next: string | null;
  previous: string | null;
  results: T[];
}

/** Respuesta de la paginación numérica del proyecto (PaginacionEstandar). */
export interface Pagina<T> {
  count: number;
  total_pages: number;
  page: number;
  page_size: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

// Backoffice (módulo 79)
export type ResumenSoporte = S['Resumen'];
export type TicketSoporte = S['TicketSoporte'];
export type ImportacionSoporte = S['ImportacionSoporte'];
export type HogarSoporte = S['HogarSoporte'];
export type HogarDetalleSoporte = S['HogarDetalleSoporte'];
export type UsuarioSoporte = S['UsuarioSoporte'];
export type MovimientoSoporte = S['MovimientoSoporte'];
export type RegistroAuditoria = S['Auditoria'];
export type TareaProgramada = S['TareaProgramada'];
export type ResultadoLote = S['ResultadoLote'];

/** Formato de error de la API (módulo 38): {type, title, status, detail, errors, request_id}. */
export interface Problema {
  type: string;
  title: string;
  detail: unknown;
  errors: Record<string, string[]> | null;
  request_id: string | null;
}
```

```ts
// src/app/core/api/url.ts
/** DRF devuelve `next` como URL absoluta; nos quedamos con la ruta para que pase por el proxy y los interceptores. */
export function rutaRelativa(url: string): string {
  const u = new URL(url, location.origin);
  return u.pathname + u.search;
}
```

**Regenera los tipos cada vez que cambie la API** (y en la CI, módulo 82, se comprueba que no haya diferencias). `esquema.ts` se guarda tal cual lo genera la herramienta: el `.prettierignore` del *frontend* lo excluye de Prettier, porque reformateado (comillas simples) la comprobación de la CI vería miles de líneas de diferencia sin ningún cambio real (módulo 66).

## 3. HTTP: *headers*, errores y avisos

```ts
// src/app/core/http/contexto.ts
import { HttpContextToken } from '@angular/common/http';

/** La petición no lleva el JWT (login, refresh, logout). */
export const SIN_AUTH = new HttpContextToken<boolean>(() => false);

/** La pantalla trata el error ella misma: sin aviso global. */
export const SIN_AVISO_ERROR = new HttpContextToken<boolean>(() => false);
```

```ts
// src/app/core/http/cabeceras.ts
import { HttpInterceptorFn } from '@angular/common/http';
import { inject, LOCALE_ID } from '@angular/core';

import { APP_CONFIG } from '../config';

/** Idioma y zona del navegador en cada petición a la API de Django, que es quien los lee (módulos 28 y 30). */
export const cabecerasInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith(inject(APP_CONFIG).apiUrl)) return next(req);
  return next(
    req.clone({
      setHeaders: {
        'Accept-Language': inject(LOCALE_ID),
        // si ya trae uno (el informe de ErroresGlobales lleva la referencia del aviso), se respeta
        'X-Request-ID': req.headers.get('X-Request-ID') ?? crypto.randomUUID(),
      },
    }),
  );
};
```

```ts
// src/app/core/http/avisos.ts
import { inject, Service } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';

/** Cuánto se ve un aviso: uno que confirma algo, y uno que hay que leer (un error, una notificación). */
const DURACION_CORTA_MS = 3000;
const DURACION_LARGA_MS = 6000;

@Service()
export class Avisos {
  private readonly snack = inject(MatSnackBar);

  exito(mensaje: string) {
    this.snack.open(mensaje, 'Cerrar', { duration: DURACION_CORTA_MS });
  }

  error(mensaje: string) {
    this.snack.open(mensaje, 'Cerrar', { duration: DURACION_LARGA_MS, politeness: 'assertive' });
  }

  /** Un aviso con un botón ("Ver"); sin `accion`, solo el texto. Emite si se pulsa el botón. */
  conAccion(mensaje: string, accion?: string) {
    return this.snack.open(mensaje, accion, { duration: DURACION_LARGA_MS }).onAction();
  }
}
```

```ts
// src/app/core/http/errores.ts
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, from, map, Observable, of, switchMap, throwError } from 'rxjs';

import { Problema } from '../api/tipos';
import { Avisos } from './avisos';
import { SIN_AVISO_ERROR } from './contexto';

export class ErrorApi extends Error {
  constructor(
    readonly status: number,
    readonly tipo: string, // "validacion", "sin_permiso", "ticket_estado_no_permitido"…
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
 * `type` (su MIME): tomado tal cual, `tipo` sería "application/problem+json" y el mensaje de la API se perdería.
 */
function cuerpo(error: unknown): Observable<Partial<Problema> | null> {
  if (!(error instanceof Blob)) return of(error as Partial<Problema> | null);
  return from(error.text()).pipe(
    map((texto) => {
      try {
        return JSON.parse(texto) as Partial<Problema>;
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
        switchMap((p) => {
          const error =
            e.status === 0
              ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
              : new ErrorApi(
                  e.status,
                  p?.type ?? 'error',
                  p?.title ?? 'Error inesperado.',
                  p?.errors ?? {},
                  p?.request_id ?? undefined,
                );
          if (
            !req.context.get(SIN_AVISO_ERROR) &&
            [0, 403, 429, 500, 502, 503].includes(e.status)
          ) {
            avisos.error(error.titulo);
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
// src/app/core/http/errores-formulario.ts
import { FieldTree, ValidationError } from '@angular/forms/signals';

import { ErrorApi } from './errores';

/** {"importe": [...], "lineas.1.precio": [...]} de la API → errores de Signal Forms en cada campo (módulo 53). */
export function erroresDelServidor(
  e: unknown,
  raiz: FieldTree<unknown>,
): ValidationError.WithOptionalFieldTree[] {
  if (!(e instanceof ErrorApi) || e.tipo !== 'validacion') {
    return [
      { kind: 'servidor', message: e instanceof ErrorApi ? e.titulo : 'No se pudo guardar.' },
    ];
  }
  return Object.entries(e.errores).flatMap(([ruta, mensajes]) => {
    const campo = ruta === 'non_field_errors' ? undefined : buscarCampo(raiz, ruta.split('.'));
    return mensajes.map((message) => ({ kind: 'servidor', message, fieldTree: campo ?? raiz }));
  });
}

function buscarCampo(raiz: FieldTree<unknown>, partes: string[]): FieldTree<unknown> | undefined {
  let actual: unknown = raiz;
  for (const parte of partes) {
    actual = (actual as Record<string, unknown> | undefined)?.[parte];
    if (actual === undefined) return undefined;
  }
  return actual as FieldTree<unknown>;
}
```

- **`X-Request-ID`**: el *middleware* de *logging* del módulo 71 lo usa si viene. Así, el error que ve el usuario y la línea del *log* del servidor comparten identificador.
- **`ErrorApi`** traduce el formato de error de la API (módulo 38) a una clase: las pantallas preguntan `e.tipo === 'validacion'` en vez de mirar códigos HTTP.
- **Las descargas también traen su error.** Con `responseType: 'blob'` (el CSV, el PDF), el cuerpo de un 404 o un 429 llega como `Blob`, no como objeto. Y un `Blob` tiene `type`, su MIME: leído como `Partial<Problema>`, el `ErrorApi` saldría con `tipo: 'application/problem+json'` y "Error inesperado.". `cuerpo()` lee su texto (`Blob.text()` es asíncrono, de ahí el `from` y el `switchMap`) y lo parsea; el resto de errores pasan por `of()` y siguen siendo síncronos. Lo prueba `core/http/errores.spec.ts` con un 404 JSON y un 502 en HTML de un *proxy*.
- **Avisos globales solo para lo que la pantalla no suele tratar** (sin conexión, 403, 429 y 500, 502 o 503; cualquier otro código, si nadie lo captura, lo enseña `ErroresGlobales`); un 400 de validación lo pinta el formulario en cada campo.

## 4. La *session*

Los archivos de este apartado, en el orden en que compilan: `cerrojo.ts`, `fin-de-sesion.ts`, `auth-store.ts`, `auth.interceptor.ts`, `guards.ts`, `errores/recarga.ts` (copiado de la biblioteca), `errores-globales.ts`, `cliente-consultas.ts` y, al final, `app.config.ts`. Aquí se explican en otro orden, empezando por `AuthStore`, que es el centro.

```ts
// src/app/core/auth/auth-store.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { computed, DestroyRef, inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { QueryClient } from '@tanstack/angular-query-experimental';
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

import { Usuario } from '../api/tipos';
import { APP_CONFIG, RUTA_LOGIN } from '../config';
import { SIN_AUTH, SIN_AVISO_ERROR } from '../http/contexto';
import { ErrorApi } from '../http/errores';
import { conCerrojo } from './cerrojo';
import { FinDeSesion } from './fin-de-sesion';

const SIN_TOKEN = () => new HttpContext().set(SIN_AUTH, true).set(SIN_AVISO_ERROR, true);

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
 * Sesión: el access token vive SOLO en memoria (una signal); el refresh, en una cookie HttpOnly
 * que el navegador envía sola a /api/v1/auth/ (módulos 35 y 51). Nada en localStorage.
 *
 * La cookie es UNA por navegador, compartida por todas las pestañas, y cada refresh la rota (y
 * pone la anterior en la lista negra). Por eso el refresh se serializa entre pestañas (cerrojo) y
 * el cierre de sesión se avisa a las demás (BroadcastChannel).
 */
@Service()
export class AuthStore {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly router = inject(Router);
  private readonly queryClient = inject(QueryClient);
  private readonly finDeSesion = inject(FinDeSesion);

  private readonly _access = signal<string | null>(null);
  readonly access = this._access.asReadonly();
  readonly usuario = signal<Usuario | null>(null);
  readonly autenticado = computed(() => this._access() !== null);

  private refrescoEnCurso: Observable<string> | null = null;

  /** El mismo canal en todas las pestañas del origen: "he cerrado sesión, cerradla vosotras". */
  private readonly canal =
    typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('auth');

  constructor() {
    if (!this.canal) return;
    this.canal.onmessage = (e: MessageEvent<MensajeSesion>) => {
      if (e.data?.tipo !== 'sesion-cerrada' || !this.autenticado()) return;
      this.limpiar(); // sin llamar al servidor: la otra pestaña ya lo hizo (o el servidor la rechazó)
      void this.router.navigateByUrl(RUTA_LOGIN);
    };
    inject(DestroyRef).onDestroy(() => this.canal?.close());
  }

  login(email: string, password: string) {
    return this.http
      .post<{ access: string }>(
        `${this.api}/auth/login/`,
        { email, password },
        { context: SIN_TOKEN() },
      )
      .pipe(
        tap((r) => this._access.set(r.access)),
        switchMap(() => this.cargarUsuario()),
      );
  }

  /**
   * Un solo refresh aunque lo pidan varias peticiones a la vez (shareReplay), y uno detrás de otro
   * entre pestañas (cerrojo): la segunda pestaña espera y refresca con la cookie que acaba de dejar
   * la primera, en vez de enviar la que el servidor ya ha puesto en la lista negra.
   */
  refrescar(): Observable<string> {
    this.refrescoEnCurso ??= conCerrojo(
      'auth-refresh',
      this.http.post<{ access: string }>(`${this.api}/auth/refresh/`, null, {
        context: SIN_TOKEN(),
      }),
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

  /** Al arrancar: si la cookie de refresh sigue siendo válida, se recupera la sesión sin pedir contraseña. */
  restaurarSesion(): Promise<unknown> {
    return firstValueFrom(
      this.refrescar().pipe(
        switchMap(() => this.cargarUsuario()),
        catchError(() => of(null)),
      ),
    );
  }

  /** El botón "Salir": invalida el refresh en el servidor y cierra la sesión en todas las pestañas. */
  logout() {
    this.http
      .post(`${this.api}/auth/logout/`, null, { context: SIN_TOKEN() })
      .subscribe({ error: () => undefined }); // si falla (sin red), la sesión local se cierra igual
    this.limpiar();
    this.avisarOtrasPestanas();
    this.router.navigateByUrl(RUTA_LOGIN);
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

  private cargarUsuario() {
    return this.http.get<Usuario>(`${this.api}/auth/me/`).pipe(tap((u) => this.usuario.set(u)));
  }

  private limpiar() {
    this._access.set(null);
    this.usuario.set(null);
    this.queryClient.clear(); // los datos cacheados eran de otro usuario
    this.finDeSesion.avisar(); // los stores de estado de cliente se vacían (FinDeSesion)
  }

  private avisarOtrasPestanas(): void {
    this.canal?.postMessage({ tipo: 'sesion-cerrada' } satisfies MensajeSesion);
  }
}
```

```ts
// src/app/core/auth/fin-de-sesion.ts
import { Service } from '@angular/core';
import { Subject } from 'rxjs';

/**
 * Avisa de que la sesión ha terminado (Salir, refresh rechazado u otra pestaña). AuthStore lo
 * emite; los stores de estado de cliente (hogares, notificaciones) lo escuchan y se vacían, para
 * que quien entre después en esta pestaña no vea nada del usuario anterior.
 *
 * En su propio service, sin dependencias: AuthStore no tiene que conocer esos stores, y ellos
 * no arrastran todo lo que necesita AuthStore (HttpClient, Router, QueryClient…).
 */
@Service()
export class FinDeSesion {
  private readonly aviso = new Subject<void>();
  readonly cerrada$ = this.aviso.asObservable();

  avisar(): void {
    this.aviso.next();
  }
}
```

Cerrar la sesión no es solo olvidar el *token*. Lo que guardan los *stores* de estado de cliente (los hogares de `HogarStore`, las notificaciones de la campana) también es del usuario que se va: si otra persona entra después en la misma pestaña, vería los nombres de sus hogares y los títulos de sus avisos, y `hogarGuard` daría por buenos unos hogares que no son suyos. `limpiar()` vacía la caché de TanStack Query y avisa con `FinDeSesion`; cada *store* lo escucha en su `withHooks` y se vacía solo. `AuthStore` no importa esos *stores* (no tiene por qué saber cuántos hay), y ellos no dependen de `AuthStore`, que arrastra `HttpClient`, `Router` y `QueryClient`. Lo comprueba `core/auth/cerrar-sesion.spec.ts`.

```ts
// src/app/core/auth/auth.interceptor.ts
import { HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';

import { esApiPropia } from '../config';
import { SIN_AUTH } from '../http/contexto';
import { AuthStore, esSesionRechazada } from './auth-store';

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  if (!esApiPropia(req.url) || req.context.get(SIN_AUTH)) return next(req);

  const auth = inject(AuthStore);
  const conToken = (r: HttpRequest<unknown>, token: string | null) =>
    token ? r.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : r;

  return next(conToken(req, auth.access())).pipe(
    catchError((error: unknown) => {
      if (!(error instanceof HttpErrorResponse) || error.status !== 401)
        return throwError(() => error);
      // access caducado: refrescar (una sola vez para todas las peticiones) y reintentar
      return auth.refrescar().pipe(
        switchMap((nuevo) => next(conToken(req, nuevo))),
        catchError((e) => {
          // el refresh también falló. Si el servidor rechazó la sesión, se cierra (sesionCaducada);
          // si fue un fallo transitorio (red, 5xx, 429, timeout), solo falla esta petición
          if (esSesionRechazada(e)) auth.sesionCaducada();
          // …y si con el token recién refrescado vuelve a dar 401 (un HttpErrorResponse: viene de más
          // adentro que el interceptor de errores), la sesión ha terminado: contraseña cambiada, cuenta
          // desactivada. Sin esto, cada petición haría 401 → refresh → 401 sin llegar nunca a /login
          else if (e instanceof HttpErrorResponse && e.status === 401) auth.sesionCaducada();
          return throwError(() => e);
        }),
      );
    }),
  );
};
```

```ts
// src/app/core/auth/guards.ts
import { inject } from '@angular/core';
import { CanMatchFn, Router } from '@angular/router';

import { RUTA_HOGARES, RUTA_LOGIN } from '../config';
import { AuthStore } from './auth-store';

/** canMatch (no canActivate): sin sesión, ni siquiera se descarga el código de la zona privada (módulo 50). */
export const conSesion: CanMatchFn = (_ruta, segmentos) => {
  if (inject(AuthStore).autenticado()) return true;
  const router = inject(Router);
  // La URL entera, con su ?mes=… (un enlace de notificación lo trae): los segmentos solo tienen la ruta
  const destino =
    router.currentNavigation()?.extractedUrl.toString() ??
    '/' + segmentos.map((s) => s.path).join('/');
  return router.createUrlTree([RUTA_LOGIN], {
    queryParams: destino !== '/' ? { volver: destino } : {},
  });
};

export const sinSesion: CanMatchFn = () =>
  inject(AuthStore).autenticado() ? inject(Router).createUrlTree([RUTA_HOGARES]) : true;

/** Solo para el personal (backoffice). Es comodidad: no descargar ni enseñar lo que no puede usar; protege la API. */
export const esPersonal: CanMatchFn = () =>
  inject(AuthStore).usuario()?.es_personal ? true : inject(Router).createUrlTree([RUTA_HOGARES]);
```

`volver` es la **URL entera** de la navegación (`currentNavigation()?.extractedUrl`, la *signal* que sustituye a `getCurrentNavigation()` desde Angular 20.2), no los segmentos que recibe `canMatch`: esos solo traen la ruta, y un enlace de una notificación como `/hogares/3/presupuestos?mes=2026-10`, abierto sin sesión, volvería tras el login sin el mes. Lo comprueba `core/auth/guards.spec.ts`.

Es el diseño del módulo 51, también para **varias pestañas**: la *cookie* de *refresh* es una por navegador y cada *refresh* la rota, así que dos pestañas que refrescan a la vez enviarían la misma y la segunda llegaría con una que el servidor ya ha puesto en la lista negra (el servidor, además, no deja que roten las dos: módulo 71). Por eso:

- **El *refresh* va con cerrojo entre pestañas** (`conCerrojo`, con la Web Locks API): la segunda pestaña espera y refresca con la *cookie* que acaba de dejar la primera. Con un límite de 15 s, para que una petición colgada no retenga el cerrojo.
- **Solo un 401 o un 403 del *refresh* cierran la sesión** (`esSesionRechazada`). Sin red, un 502/503 durante un despliegue, un 429 o un *timeout* son transitorios: falla esa petición y la sesión sigue, porque la *cookie* puede seguir valiendo.
- **`sesionCaducada()` sin `POST /auth/logout/`**: si el servidor ya ha rechazado la sesión, no queda nada que invalidar, y esa petición mandaría la *cookie* actual, que puede ser la nueva que otra pestaña acaba de recibir (y la mataría).
- **El cierre se avisa a las demás pestañas** por un `BroadcastChannel('auth')`: "Salir" en una pestaña cierra todas, sin que cada una llame al servidor.

```ts
// src/app/core/auth/cerrojo.ts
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

Y dos añadidos propios de Gastos:

- **`queryClient.clear()` en el *logout***: la *cache* de TanStack Query guarda datos del usuario anterior; si otra persona entra en el mismo navegador no debe verlos ni un instante.
- **`esPersonal`** para la sección de soporte (módulo 81), que usa el `es_personal` de `/auth/me/` (módulo 79).

```ts
// src/app/app.config.ts
import { provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import {
  ApplicationConfig,
  DEFAULT_CURRENCY_CODE,
  inject,
  LOCALE_ID,
  provideAppInitializer,
  provideBrowserGlobalErrorListeners,
  isDevMode,
  ErrorHandler,
} from '@angular/core';
import { MatIconRegistry } from '@angular/material/icon';
import {
  provideRouter,
  withComponentInputBinding,
  withInMemoryScrolling,
  withNavigationErrorHandler,
} from '@angular/router';
import { provideTanStackQuery } from '@tanstack/angular-query-experimental';

import { routes } from './app.routes';
import { authInterceptor } from './core/auth/auth.interceptor';
import { AuthStore } from './core/auth/auth-store';
import { CLIENTE_CONSULTAS } from './core/errores/cliente-consultas';
import { ErroresGlobales } from './core/errores/errores-globales';
import { esFalloDeCarga, recargarUnaVez } from './core/errores/recarga';
import { cabecerasInterceptor } from './core/http/cabeceras';
import { erroresInterceptor } from './core/http/errores';
import { provideServiceWorker } from '@angular/service-worker';

registerLocaleData(localeEs);

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    { provide: ErrorHandler, useClass: ErroresGlobales }, // lo que nadie captura (módulo 51)
    provideRouter(
      routes,
      withComponentInputBinding(),
      withInMemoryScrolling({ scrollPositionRestoration: 'enabled' }),
      withNavigationErrorHandler((e) => {
        // tras un despliegue, el chunk de la ruta ya no existe: recargar (una vez) a esa URL (módulo 50)
        if (esFalloDeCarga(e.error) && recargarUnaVez(e.url)) return;
        console.error('Error de navegación', e.error);
      }),
    ),
    // withXhr: el progreso de SUBIDA de los tickets solo lo da XMLHttpRequest (fetch no lo informa, módulo 51)
    // Orden: la respuesta recorre la lista al revés → auth ve el 401 antes de que errores lo convierta en ErrorApi
    provideHttpClient(
      withXhr(),
      withInterceptors([cabecerasInterceptor, erroresInterceptor, authInterceptor]),
    ),
    provideTanStackQuery(CLIENTE_CONSULTAS), // con los errores de las mutations para ErroresGlobales
    { provide: LOCALE_ID, useValue: 'es' },
    { provide: DEFAULT_CURRENCY_CODE, useValue: 'EUR' },
    provideAppInitializer(() => {
      inject(MatIconRegistry).setDefaultFontSetClass('material-symbols-outlined');
      return inject(AuthStore).restaurarSesion(); // F5 no cierra la sesión: la cookie de refresh la recupera
    }),
    provideServiceWorker('ngsw-worker.js', {
      enabled: !isDevMode(),
      registrationStrategy: 'registerWhenStable:30000',
    }),
  ],
};
```

- **El orden de los *interceptors*** importa: la *response* recorre la lista al revés, así que `authInterceptor` (el último) ve el 401 original y refresca antes de que `erroresInterceptor` lo convierta en `ErrorApi` (módulo 51).
- **`withXhr()`**: en Angular 22 `HttpClient` usa `fetch` por defecto, que no informa del progreso de **subida** (*upload progress*); la barra de progreso de los tickets (módulo 81) lo necesita.
- **`restaurarSesion` en `provideAppInitializer`**: al recargar la página, la cookie `HttpOnly` de *refresh* recupera la *session* antes de pintar nada.
- **`LOCALE_ID` y `DEFAULT_CURRENCY_CODE`**: `currency`, `date` y `number` en español y en euros en toda la app.
- **`provideServiceWorker`** lo añade `ng add @angular/pwa` (módulo 81).
- **`withNavigationErrorHandler` + `recargarUnaVez`**: tras un despliegue, una pestaña abierta desde antes pide el *chunk* de una ruta que ya no existe; se recarga una vez a esa URL y llega el `index.html` nuevo (módulo 50 §11). `core/errores/recarga.ts` es el de la biblioteca, tal cual: cópialo de `frontend/src/app/core/errores/recarga.ts` del proyecto del módulo 50 (y su `recarga.spec.ts`).
- **`ErroresGlobales`**, el `ErrorHandler` de la app (módulo 51 §13): lo que nadie captura sale en un aviso con una referencia y llega a Django (`POST /api/v1/errores-cliente/`, módulo 71) con esa misma referencia como `X-Request-ID`, que `cabecerasInterceptor` respeta. En los logs (y en Sentry) se encuentra por la referencia que el usuario dicta. La diferencia con la biblioteca está en `Avisos`, que aquí recibe un solo texto:

```ts
// src/app/core/errores/errores-globales.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { ErrorHandler, inject, Injector, Service } from '@angular/core';

import { APP_CONFIG } from '../config';
import { Avisos } from '../http/avisos';
import { SIN_AVISO_ERROR } from '../http/contexto';
import { ErrorApi } from '../http/errores';
import { esFalloDeCarga, recargarUnaVez } from './recarga';

/** Como mucho, estos informes por pestaña: un error en un bucle no inunda los logs. */
const MAXIMO_INFORMES = 10;

/**
 * Lo que nadie ha capturado: una excepción en un component, una Promise rechazada sin catch
 * (provideBrowserGlobalErrorListeners los trae aquí). Sin esto, el usuario no ve nada y nadie se entera. Con
 * esto: un aviso con una referencia, el error en los logs de Django (y en Sentry) con esa misma referencia como
 * X-Request-ID, y la recarga si es un chunk perdido tras un despliegue (módulo 51).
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
      if (!error.avisado) this.injector.get(Avisos).error(error.titulo);
      return;
    }
    console.error(error);
    const referencia = crypto.randomUUID();
    this.injector
      .get(Avisos)
      .error(`Algo ha fallado en la aplicación. Si se repite, da esta referencia: ${referencia}`);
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
      .subscribe({ error: () => undefined }); // si no se puede informar, no hay nada más que hacer
  }
}
```

Lo que TanStack Query captura no llega al `ErrorHandler`: el error de una *mutation* se queda en su estado (`mutation.error()`), y si la pantalla no lo pinta ni tiene `onError`, nadie lo ve. El sitio que TanStack Query da para una regla común es la `MutationCache` del `QueryClient`, y para que esta llegue a `ErroresGlobales` el `QueryClient` se crea con un `InjectionToken` (su *factory* puede usar `inject()`):

```ts
// src/app/core/errores/cliente-consultas.ts
import { ErrorHandler, inject, InjectionToken } from '@angular/core';
import { MutationCache, QueryClient } from '@tanstack/angular-query-experimental';

/**
 * El QueryClient de la app. TanStack Query captura los errores de las mutations (no llegan a ErrorHandler): una
 * mutation sin onError propio fallaría en silencio. Su MutationCache se los pasa a ErroresGlobales, que los trata
 * como cualquier error sin capturar (un ErrorApi que el interceptor no avisó, con su título).
 */
export const CLIENTE_CONSULTAS = new InjectionToken<QueryClient>('QueryClient', {
  factory: () => {
    const errores = inject(ErrorHandler);
    return new QueryClient({
      defaultOptions: {
        queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: true },
      },
      mutationCache: new MutationCache({
        onError: (error, _variables, _contexto, mutation) => {
          if (!mutation.options.onError) errores.handleError(error);
        },
      }),
    });
  },
});
```

Con eso la regla queda así: **lo que la pantalla no trata, lo enseña alguien**. El interceptor avisa de lo que nunca depende de la pantalla (sin conexión, 403, 429 y 500, 502 o 503) y marca el `ErrorApi` como `avisado`; un 400, 404, 409 o 412 que nadie captura (un `await firstValueFrom(...)` sin `try`, una *mutation* sin `onError`) llega a `ErroresGlobales`, que enseña su título una sola vez. Lo prueban `errores-globales.spec.ts` (el 404 sin capturar) y `cliente-consultas.spec.ts` (la *mutation* con y sin `onError`).

## 5. *Routes*

```ts
// src/app/app.routes.ts
import { Routes } from '@angular/router';

import { conSesion, esPersonal, sinSesion } from './core/auth/guards';
import { hogarGuard } from './core/hogar/hogar.guard';

export const routes: Routes = [
  {
    path: 'login',
    canMatch: [sinSesion],
    loadComponent: () => import('./features/auth/pages/login/login'),
  },
  // Crear la cuenta y recuperar la contraseña: se pide un enlace por email y, desde él, se elige la contraseña
  {
    path: 'registro',
    canMatch: [sinSesion],
    loadComponent: () => import('./features/auth/pages/pedir-enlace/pedir-enlace'),
    data: { para: 'registro' },
  },
  {
    path: 'completar-registro', // el enlace del email: ?uid=…&token=…
    canMatch: [sinSesion],
    loadComponent: () => import('./features/auth/pages/elegir-password/elegir-password'),
    data: { para: 'registro' },
  },
  {
    path: 'recuperar',
    canMatch: [sinSesion],
    loadComponent: () => import('./features/auth/pages/pedir-enlace/pedir-enlace'),
    data: { para: 'recuperar' },
  },
  {
    path: 'nueva-password',
    canMatch: [sinSesion],
    loadComponent: () => import('./features/auth/pages/elegir-password/elegir-password'),
    data: { para: 'recuperar' },
  },
  {
    path: '',
    canMatch: [conSesion],
    loadComponent: () => import('./core/layout/shell/shell'), // también el armazón: el login no lo necesita
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'hogares' },
      {
        path: 'hogares',
        loadComponent: () => import('./features/hogares/pages/lista-hogares/lista-hogares'),
      },
      {
        path: 'hogares/:hogarId',
        canActivate: [hogarGuard],
        children: [
          { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
          {
            path: 'movimientos',
            loadComponent: () => import('./features/movimientos/pages/movimientos/movimientos'),
          },
          {
            path: 'categorias',
            loadComponent: () => import('./features/categorias/pages/categorias/categorias'),
          },
          // Módulo 81
          {
            path: 'dashboard',
            loadComponent: () => import('./features/dashboard/pages/dashboard/dashboard'),
          },
          // una feature con varias rutas trae las suyas (<feature>.routes.ts)
          { path: 'tickets', loadChildren: () => import('./features/tickets/tickets.routes') },
          {
            path: 'importaciones',
            loadChildren: () => import('./features/importaciones/importaciones.routes'),
          },
          {
            path: 'presupuestos',
            loadComponent: () => import('./features/presupuestos/pages/presupuestos/presupuestos'),
          },
          {
            path: 'informes',
            loadComponent: () => import('./features/informes/pages/informes/informes'),
          },
        ],
      },
      {
        path: 'notificaciones',
        loadComponent: () =>
          import('./features/notificaciones/pages/notificaciones/notificaciones'),
      },
      // Backoffice (módulos 79 y 81): solo el personal; el código ni se descarga para los demás
      {
        path: 'soporte',
        canMatch: [esPersonal],
        loadChildren: () => import('./features/soporte/soporte.routes'),
      },
    ],
  },
  { path: '**', redirectTo: '' },
];
```

```ts
// src/app/app.ts
import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  templateUrl: './app.html',
})
export class App {}
```

```html
<!-- src/app/app.html -->
<router-outlet />
```

- **`canMatch` en lugar de `canActivate`** para la zona privada y el *backoffice*: si no se cumple, la *route* ni siquiera "existe", así que su código no se descarga (módulo 50).
- **El *shell* (`Shell`) también usa *lazy loading***: la pantalla de *login* no necesita la barra, el menú ni sus dependencias de Material.
- **`registro`, `completar-registro`, `recuperar` y `nueva-password`** llevan `sinSesion`, como el login: con la *session* abierta, llevan a `/hogares`. Dos *components* sirven las cuatro, y `data: { para }` les dice para qué es cada una (§6).
- **`hogares/:hogarId/…`**: el hogar va en la URL. Un enlace de una notificación (`/hogares/3/tickets/7`) abre directamente lo que debe, en el hogar que debe.
- **Una *feature* con varias *routes* bajo un prefijo trae las suyas** (`tickets.routes.ts`, `importaciones.routes.ts`, `soporte.routes.ts`, módulo 81) y aquí se monta con `loadChildren`. Las de `auth` (`/login`, `/registro`…) son URLs de primer nivel sin prefijo común: van una a una, cada una a su *page* con `loadComponent`.
- Las *routes* que siguen al comentario "Módulo 81", más `notificaciones` y `soporte`, apuntan a pantallas que se construyen en el módulo siguiente. El aviso del principio del §1 dice qué hacer con ellas si vas paso a paso.

## 6. Login, registro y hogares

```ts
// src/app/features/auth/pages/login/login.ts
import { Component, inject, input, signal } from '@angular/core';
import { email, form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { AuthStore } from '../../../../core/auth/auth-store';
import { RUTA_HOGARES } from '../../../../core/config';
import { ErrorApi } from '../../../../core/http/errores';

@Component({
  selector: 'app-login',
  imports: [
    FormField,
    FormRoot,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    RouterLink,
  ],
  templateUrl: './login.html',
})
export default class Login {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  readonly volver = input<string>(); // ?volver=/hogares/3/tickets (withComponentInputBinding)
  protected readonly error = signal<string | null>(null);
  protected readonly modelo = signal({ email: '', password: '' });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.email, { message: 'Escribe tu email' });
      email(r.email, { message: 'No parece un email' });
      required(r.password);
    },
    {
      submission: {
        action: async () => {
          this.error.set(null);
          try {
            await firstValueFrom(this.auth.login(this.modelo().email, this.modelo().password));
            await this.router.navigateByUrl(this.volver() ?? RUTA_HOGARES);
          } catch (e) {
            const mensajes: Record<number, string> = {
              401: 'Email o contraseña incorrectos.',
              429: 'Demasiados intentos. Espera un minuto y vuelve a probar.',
            };
            this.error.set((e instanceof ErrorApi && mensajes[e.status]) || 'No se pudo entrar.');
          }
          return null;
        },
      },
    },
  );
}
```

```html
<!-- src/app/features/auth/pages/login/login.html -->
<div class="grid min-h-full place-items-center p-4">
  <mat-card class="w-full max-w-sm">
    <mat-card-header><mat-card-title>Entrar en Gastos</mat-card-title></mat-card-header>
    <mat-card-content>
      <form [formRoot]="f" class="mt-4 flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Email</mat-label>
          <input matInput type="email" autocomplete="username" [formField]="f.email" />
          @if (f.email().touched() && f.email().invalid()) {
            <mat-error>{{ f.email().errors()[0].message }}</mat-error>
          }
        </mat-form-field>
        <mat-form-field>
          <mat-label>Contraseña</mat-label>
          <input
            matInput
            type="password"
            autocomplete="current-password"
            [formField]="f.password"
          />
        </mat-form-field>
        @if (error()) {
          <p role="alert" class="text-sm text-error">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" [disabled]="f().submitting()">Entrar</button>
      </form>
      <p class="mt-4 flex flex-wrap justify-between gap-2 text-sm">
        <a routerLink="/recuperar" class="underline">¿Has olvidado tu contraseña?</a>
        <a routerLink="/registro" class="underline">Crear cuenta</a>
      </p>
    </mat-card-content>
  </mat-card>
</div>
```

- **`volver`**: el *guard* `conSesion` manda a `/login?volver=/hogares/3/tickets`; con `withComponentInputBinding` el *query param* llega como un `input()` y, tras entrar, se vuelve allí.
- **Material 22 entiende Signal Forms**: `matInput` toma el *state* del *field* enlazado con `[formField]` para su `errorState`, así que `<mat-error>` aparece cuando el *field* es inválido y está *touched*, sin `ErrorStateMatcher` propio.
- **«¿Has olvidado tu contraseña?» y «Crear cuenta»** son enlaces a `/recuperar` y `/registro`, las pantallas que vienen a continuación.

### Crear la cuenta y recuperar la contraseña

La API del módulo 71 hace las dos cosas en dos pasos, y el *frontend* los sigue tal cual:

1. **Pedir el enlace** (`/registro`, `/recuperar`): solo el email. La API responde **siempre lo mismo**, exista o no la cuenta (`202` en el registro, `200` al recuperar), y la pantalla enseña ese mensaje sin interpretarlo.
2. **Elegir la contraseña desde el enlace del email** (`/completar-registro?uid=…&token=…`, `/nueva-password?uid=…&token=…`): la contraseña dos veces y, al terminar, al login.

Son las rutas a las que apuntan los enlaces de los emails (`usuarios/services.py`, módulo 71). Dos *components* sirven las cuatro: solo cambian el *endpoint* y los textos, y eso lo dice la *route* con `data: { para: 'registro' | 'recuperar' }`.

```ts
// src/app/features/auth/services/cuentas-api.ts
import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Detalle, NuevaPassword, RegistroNuevo } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { SIN_AUTH, SIN_AVISO_ERROR } from '../../../core/http/contexto';

/** Aún no hay sesión: sin JWT. Y sin aviso global: cada pantalla enseña sus errores (también el 429). */
const PUBLICA = () => ({
  context: new HttpContext().set(SIN_AUTH, true).set(SIN_AVISO_ERROR, true),
});

/**
 * Crear la cuenta y recuperar la contraseña (API del módulo 71). Los dos van en dos pasos: se pide un enlace
 * por email (la respuesta es la misma exista o no la cuenta) y, desde el enlace (uid + token), se elige la contraseña.
 */
@Service()
export class CuentasApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  registrar(datos: RegistroNuevo) {
    return this.http.post<Detalle>(`${this.api}/auth/registro/`, datos, PUBLICA());
  }

  completarRegistro(datos: NuevaPassword) {
    return this.http.post<void>(`${this.api}/auth/completar-registro/`, datos, PUBLICA());
  }

  recuperar(email: string) {
    return this.http.post<Detalle>(`${this.api}/auth/recuperar-password/`, { email }, PUBLICA());
  }

  confirmarRecuperacion(datos: NuevaPassword) {
    return this.http.post<void>(`${this.api}/auth/recuperar-password/confirmar/`, datos, PUBLICA());
  }
}
```

```ts
// src/app/features/auth/interfaces/auth.models.ts
/** Para qué es el enlace del email: crear la cuenta o recuperar la contraseña (lo dice la ruta, en `data`). */
export type Para = 'registro' | 'recuperar';
```

```ts
// src/app/features/auth/pages/pedir-enlace/pedir-enlace.ts
import { Component, computed, inject, input, signal } from '@angular/core';
import { email, form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { ErrorApi } from '../../../../core/http/errores';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { Para } from '../../interfaces/auth.models';
import { CuentasApi } from '../../services/cuentas-api';

const TEXTOS = {
  registro: {
    titulo: 'Crear una cuenta',
    explicacion: 'Escribe tu email. Te enviaremos un enlace para elegir tu contraseña.',
    boton: 'Crear cuenta',
  },
  recuperar: {
    titulo: 'Recuperar la contraseña',
    explicacion:
      'Escribe el email de tu cuenta. Te enviaremos un enlace para elegir otra contraseña.',
    boton: 'Enviar el enlace',
  },
};

/**
 * /registro y /recuperar: solo el email. La contraseña se elige desde el enlace del correo (ElegirPassword):
 * así la elige quien controla el buzón. La API contesta lo mismo exista o no la cuenta, y eso es lo que se enseña.
 */
@Component({
  selector: 'app-pedir-enlace',
  imports: [
    FormField,
    FormRoot,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    RouterLink,
  ],
  templateUrl: './pedir-enlace.html',
})
export default class PedirEnlace {
  private readonly api = inject(CuentasApi);
  readonly para = input.required<Para>(); // data de la ruta (withComponentInputBinding)
  protected readonly textos = computed(() => TEXTOS[this.para()]);
  protected readonly enviado = signal<string | null>(null); // el "detail" de la respuesta
  protected readonly modelo = signal({ email: '' });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.email, { message: 'Escribe tu email' });
      email(r.email, { message: 'No parece un email' });
    },
    {
      submission: {
        action: async (f) => {
          const correo = this.modelo().email;
          try {
            const respuesta = await firstValueFrom(
              this.para() === 'registro'
                ? this.api.registrar({ email: correo })
                : this.api.recuperar(correo),
            );
            this.enviado.set(respuesta.detail);
            return null;
          } catch (e) {
            if (e instanceof ErrorApi && e.status === 429)
              return [
                {
                  kind: 'servidor',
                  message: 'Demasiadas solicitudes. Espera un rato y vuelve a probar.',
                },
              ];
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );
}
```

```html
<!-- src/app/features/auth/pages/pedir-enlace/pedir-enlace.html -->
<div class="grid min-h-full place-items-center p-4">
  <mat-card class="w-full max-w-sm">
    <mat-card-header>
      <mat-card-title>{{ enviado() ? 'Revisa tu email' : textos().titulo }}</mat-card-title>
    </mat-card-header>
    <mat-card-content>
      @if (enviado(); as mensaje) {
        <p role="status" class="mt-4">{{ mensaje }}</p>
        <p class="mt-2 text-sm text-texto-suave">
          Si no llega en unos minutos, mira en la carpeta de spam. El enlace sirve una sola vez.
        </p>
      } @else {
        <p class="mt-4 mb-2 text-sm">{{ textos().explicacion }}</p>
        <form [formRoot]="f" class="flex flex-col gap-2">
          <mat-form-field>
            <mat-label>Email</mat-label>
            <input matInput type="email" autocomplete="email" [formField]="f.email" />
            @for (e of f.email().errors(); track e.kind) {
              <mat-error>{{ e.message }}</mat-error>
            }
          </mat-form-field>
          @for (e of f().errors(); track $index) {
            <p role="alert" class="text-sm text-error">{{ e.message }}</p>
          }
          <button mat-flat-button type="submit" [disabled]="f().submitting()">
            {{ textos().boton }}
          </button>
        </form>
      }
      <p class="mt-4 text-sm"><a routerLink="/login" class="underline">Volver a entrar</a></p>
    </mat-card-content>
  </mat-card>
</div>
```

```ts
// src/app/features/auth/pages/elegir-password/elegir-password.ts
import { Component, computed, inject, input, linkedSignal, signal } from '@angular/core';
import { form, FormField, FormRoot, minLength, required, validate } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { RUTA_LOGIN } from '../../../../core/config';
import { Avisos } from '../../../../core/http/avisos';
import { ErrorApi } from '../../../../core/http/errores';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { Para } from '../../interfaces/auth.models';
import { CuentasApi } from '../../services/cuentas-api';

const TEXTOS = {
  registro: {
    titulo: 'Completa tu registro',
    explicacion: 'Elige la contraseña con la que entrarás en Gastos.',
    boton: 'Activar la cuenta',
    hecho: 'Cuenta activada. Ya puedes entrar.',
    pedirOtro: '/registro',
  },
  recuperar: {
    titulo: 'Elige otra contraseña',
    explicacion: 'Será la contraseña con la que entres a partir de ahora.',
    boton: 'Cambiar la contraseña',
    hecho: 'Contraseña cambiada. Entra con la nueva.',
    pedirOtro: '/recuperar',
  },
};

/**
 * /completar-registro y /nueva-password: la página del enlace del email (?uid=…&token=…). Pide la contraseña dos
 * veces y la envía con el enlace. Completar no inicia sesión: al terminar, al login (los tokens solo los da /auth/login/).
 */
@Component({
  selector: 'app-elegir-password',
  imports: [
    FormField,
    FormRoot,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    RouterLink,
  ],
  templateUrl: './elegir-password.html',
})
export default class ElegirPassword {
  private readonly api = inject(CuentasApi);
  private readonly avisos = inject(Avisos);
  private readonly router = inject(Router);
  readonly para = input.required<Para>(); // data de la ruta (withComponentInputBinding)
  readonly uid = input<string>(); // ?uid=…&token=… del enlace del email
  readonly token = input<string>();
  protected readonly textos = computed(() => TEXTOS[this.para()]);
  /** Sin uid o token no hay nada que enviar; y la API puede decir que ya no vale (400 enlace_no_valido). */
  protected readonly enlaceNoValido = linkedSignal(() => !this.uid() || !this.token());
  protected readonly modelo = signal({ password: '', confirmacion: '' });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.password, { message: 'Escribe una contraseña' });
      minLength(r.password, 10, { message: 'Al menos 10 caracteres' });
      validate(r.confirmacion, ({ value, valueOf }) =>
        value() !== valueOf(r.password)
          ? { kind: 'distinta', message: 'Las dos contraseñas no coinciden' }
          : null,
      );
    },
    {
      submission: {
        action: async (f) => {
          const datos = {
            uid: this.uid()!,
            token: this.token()!,
            password: this.modelo().password,
          };
          try {
            await firstValueFrom(
              this.para() === 'registro'
                ? this.api.completarRegistro(datos)
                : this.api.confirmarRecuperacion(datos),
            );
          } catch (e) {
            if (e instanceof ErrorApi && e.tipo === 'enlace_no_valido') {
              this.enlaceNoValido.set(true);
              return null;
            }
            // una contraseña que no pasa los validators de Django vuelve en errors.password: a su campo
            return erroresDelServidor(e, f);
          }
          this.avisos.exito(this.textos().hecho);
          await this.router.navigateByUrl(RUTA_LOGIN, { replaceUrl: true }); // "atrás" no vuelve al enlace gastado
          return null;
        },
      },
    },
  );
}
```

```html
<!-- src/app/features/auth/pages/elegir-password/elegir-password.html -->
<div class="grid min-h-full place-items-center p-4">
  <mat-card class="w-full max-w-sm">
    <mat-card-header>
      <mat-card-title>{{ textos().titulo }}</mat-card-title>
    </mat-card-header>
    <mat-card-content>
      @if (enlaceNoValido()) {
        <p role="alert" class="mt-4">Este enlace no es válido: ha caducado o ya se ha usado.</p>
        <a mat-flat-button class="mt-4" [routerLink]="textos().pedirOtro">Pedir un enlace nuevo</a>
      } @else {
        <p class="mt-4 mb-2 text-sm">{{ textos().explicacion }}</p>
        <form [formRoot]="f" class="flex flex-col gap-2">
          <mat-form-field>
            <mat-label>Contraseña nueva</mat-label>
            <input matInput type="password" autocomplete="new-password" [formField]="f.password" />
            <mat-hint>Al menos 10 caracteres, y que no sea fácil de adivinar</mat-hint>
            @for (e of f.password().errors(); track $index) {
              <mat-error>{{ e.message }}</mat-error>
            }
          </mat-form-field>
          <mat-form-field>
            <mat-label>Repite la contraseña</mat-label>
            <input
              matInput
              type="password"
              autocomplete="new-password"
              [formField]="f.confirmacion"
            />
            @for (e of f.confirmacion().errors(); track e.kind) {
              <mat-error>{{ e.message }}</mat-error>
            }
          </mat-form-field>
          @for (e of f().errors(); track $index) {
            <p role="alert" class="text-sm text-error">{{ e.message }}</p>
          }
          <button mat-flat-button type="submit" [disabled]="f().submitting()">
            {{ textos().boton }}
          </button>
        </form>
      }
    </mat-card-content>
  </mat-card>
</div>
```

- **Solo el email, y la misma respuesta siempre.** Quien elige la contraseña es quien controla el buzón: si el registro la pidiera, alguien podría registrar **tu** email con **su** contraseña y entrar en cuanto confirmaras el correo (*account pre-hijacking*, módulo 35). Y como la pantalla enseña tal cual el `detail` de la API, tampoco puede revelar qué emails tienen cuenta (*user enumeration*): "Revisa tu email" sale igual para un email nuevo que para uno registrado.
- **`para` llega de la *route* (`data`), y `uid` y `token`, de la *query string* del enlace.** `withComponentInputBinding` convierte las dos cosas en `input()`s, como el `volver` del login. `enlaceNoValido` es un `linkedSignal`: empieza en `true` si al enlace le falta algo, y la *response* de la API puede ponerlo en `true` después.
- **Cada error, en su sitio.** Los motivos de una contraseña débil vuelven en `errors.password` (los *validators* de Django) y `erroresDelServidor` los pone en su *field*; el enlace sigue valiendo, porque la API no guarda nada hasta que la contraseña pasa. Un enlace caducado o ya usado es un `400` con `type: "enlace_no_valido"`: la pantalla lo dice y ofrece pedir otro. Y un `429` (el *throttle*: 5 registros o 3 recuperaciones por hora) tiene su propio mensaje, como en el login.
- **En el cliente, lo obvio** (vacío, menos de 10 caracteres, las dos contraseñas distintas); **la decisión, en el servidor**: "demasiado común" o "demasiado parecida a tu email" solo los sabe Django.
- **Completar no inicia sesión**: lleva al login con un aviso (`Avisos.exito`), y con `replaceUrl` para que "atrás" no vuelva a un enlace ya gastado. Así los *tokens* solo se emiten en un sitio, `/auth/login/`, con su *throttle*.
- **`SIN_AUTH` y `SIN_AVISO_ERROR` en `CuentasApi`**: aún no hay *session* que enviar, y cada pantalla enseña sus errores, sin el aviso global de `erroresInterceptor`.
- **`Para` vive en `interfaces/`**: lo usan las dos *pages*, y una *page* no importa de otra (cada una es la entrada de una *route*; lo que comparten es un tipo de la *feature*).

```ts
// src/app/core/hogar/hogares-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { map } from 'rxjs';

import { Categoria, Cuenta, Hogar, HogarNuevo, Pagina } from '../api/tipos';
import { APP_CONFIG } from '../config';

/** Los hogares de la persona y los catálogos de cada uno (cuentas y categorías), que usan varias features. */
@Service()
export class HogaresApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  listar() {
    return this.http
      .get<Pagina<Hogar>>(`${this.api}/hogares/`, { params: { page_size: 100 } })
      .pipe(map((p) => p.results));
  }

  crear(datos: HogarNuevo) {
    return this.http.post<Hogar>(`${this.api}/hogares/`, datos);
  }

  cuentas(hogarId: number) {
    return this.http.get<Cuenta[]>(`${this.api}/hogares/${hogarId}/cuentas/`);
  }

  categorias(hogarId: number) {
    return this.http.get<Categoria[]>(`${this.api}/hogares/${hogarId}/categorias/`);
  }
}
```

```ts
// src/app/core/hogar/hogar-store.ts
import { computed, inject } from '@angular/core';
import {
  patchState,
  signalStore,
  withComputed,
  withHooks,
  withMethods,
  withState,
} from '@ngrx/signals';
import { firstValueFrom } from 'rxjs';

import { FinDeSesion } from '../auth/fin-de-sesion';
import { Hogar, HogarNuevo, Rol } from '../api/tipos';
import { HogaresApi } from './hogares-api';

interface EstadoHogar {
  hogares: Hogar[];
  activoId: number | null; // lo fija el guard a partir de la URL: /hogares/:hogarId/…
  cargado: boolean;
}

/**
 * Estado de CLIENTE: qué hogares tengo y en cuál estoy. Los datos de cada hogar (movimientos, tickets…)
 * son estado de SERVIDOR y viven en la caché de TanStack Query, no aquí (módulos 52 y 54).
 */
export const HogarStore = signalStore(
  { providedIn: 'root' },
  withState<EstadoHogar>({ hogares: [], activoId: null, cargado: false }),
  withComputed(({ hogares, activoId }) => {
    const activo = computed(() => hogares().find((h) => h.id === activoId()) ?? null);
    const rol = computed(() => (activo()?.mi_rol as Rol | undefined) ?? null);
    return {
      activo,
      rol,
      puedeEditar: computed(() => rol() === 'admin' || rol() === 'miembro'),
      esAdmin: computed(() => rol() === 'admin'),
    };
  }),
  withMethods((store, api = inject(HogaresApi)) => ({
    async cargar() {
      const hogares = await firstValueFrom(api.listar());
      patchState(store, { hogares, cargado: true });
    },
    seleccionar(activoId: number) {
      patchState(store, { activoId });
    },
    async crear(datos: HogarNuevo) {
      const hogar = await firstValueFrom(api.crear(datos));
      patchState(store, (s) => ({ hogares: [...s.hogares, hogar], activoId: hogar.id }));
      return hogar;
    },
    reiniciar() {
      patchState(store, { hogares: [], activoId: null, cargado: false });
    },
  })),
  withHooks({
    // Al cerrar la sesión: el siguiente usuario de esta pestaña no ve los hogares del anterior,
    // y hogarGuard vuelve a pedirlos (cargado = false) en vez de dar por buenos los viejos
    onInit(store, finDeSesion = inject(FinDeSesion)) {
      finDeSesion.cerrada$.subscribe(() => store.reiniciar());
    },
  }),
);
```

```ts
// src/app/core/hogar/hogar.guard.ts
import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';

import { RUTA_HOGARES } from '../config';
import { HogarStore } from './hogar-store';

/** La URL manda: /hogares/7/… fija el hogar activo (y un hogar ajeno o inexistente devuelve a la lista). */
export const hogarGuard: CanActivateFn = async (ruta) => {
  const store = inject(HogarStore);
  const router = inject(Router);
  const id = Number(ruta.paramMap.get('hogarId'));
  if (!store.cargado()) await store.cargar();
  if (!store.hogares().some((h) => h.id === id)) return router.createUrlTree([RUTA_HOGARES]);
  store.seleccionar(id);
  return true;
};
```

- **`HogarStore` es un SignalStore** (módulo 54): *state* (`hogares`, `activoId`), *computed* (`activo`, `rol`, `puedeEditar`, `esAdmin`) y métodos. Las pantallas preguntan `store.puedeEditar()` para enseñar o no los botones; quien protege de verdad es la API (módulo 73).
- **¿Por qué `AuthStore` no es un SignalStore?** Su trabajo es coordinar (un único *refresh* con RxJS, el cerrojo entre pestañas, `BroadcastChannel`) y su *state* son dos valores (el *access* y el usuario): una clase con dos *signals* basta. `HogarStore` es *state* con derivados y métodos que lo cambian, que es para lo que sirve SignalStore.
- **El *guard* fija el hogar activo a partir de la URL** y devuelve a la lista si el hogar no es del usuario: la URL es la *source of truth* y el *store* la refleja.
- **`HogaresApi` también da los catálogos del hogar** (cuentas y categorías): los usan movimientos, categorías y, en el módulo 81, tickets, importaciones y presupuestos. Lo que comparten varias *features* sube a `core/`; si viviera en `movimientos/`, las demás *features* tendrían que importar de ella.

```ts
// src/app/features/hogares/pages/lista-hogares/lista-hogares.ts
import { booleanAttribute, Component, inject, input, OnInit, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';

import { RUTA_HOGARES } from '../../../../core/config';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';

@Component({
  selector: 'app-lista-hogares',
  imports: [
    RouterLink,
    FormField,
    FormRoot,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  templateUrl: './lista-hogares.html',
})
export default class ListaHogares implements OnInit {
  protected readonly store = inject(HogarStore);
  private readonly router = inject(Router);
  protected readonly modelo = signal({ nombre: '' });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.nombre, { message: 'Ponle un nombre' });
      maxLength(r.nombre, 100);
    },
    {
      submission: {
        action: async (f) => {
          try {
            const hogar = await this.store.crear({ nombre: this.modelo().nombre });
            await this.router.navigate([RUTA_HOGARES, hogar.id]);
            return null;
          } catch (e) {
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );

  /** ?elegir=1 (enlace "Mis hogares" del menú): mostrar la lista, aunque solo haya un hogar. */
  readonly elegir = input(false, { transform: booleanAttribute });

  async ngOnInit() {
    await this.store.cargar();
    // atajo: con un solo hogar, directo a él… salvo que se haya pedido la lista (para crear otro)
    if (!this.elegir() && this.store.hogares().length === 1)
      this.router.navigate([RUTA_HOGARES, this.store.hogares()[0].id], { replaceUrl: true });
  }
}
```

```html
<!-- src/app/features/hogares/pages/lista-hogares/lista-hogares.html -->
<h1 class="mb-4 text-2xl font-medium">Mis hogares</h1>
<div class="grid gap-4 sm:grid-cols-2">
  @for (h of store.hogares(); track h.id) {
    <a
      mat-stroked-button
      class="!h-auto !justify-start !p-4 text-left"
      [routerLink]="['/hogares', h.id]"
    >
      <span class="block text-lg">{{ h.nombre }}</span>
      <span class="block text-sm text-texto-suave"
        >{{ h.num_miembros }} miembros · {{ h.mi_rol }}</span
      >
    </a>
  } @empty {
    <p class="text-texto-suave">Aún no perteneces a ningún hogar. Crea el primero:</p>
  }
</div>

<mat-card class="mt-6 max-w-md">
  <mat-card-content>
    <form [formRoot]="f" class="flex items-start gap-2">
      <mat-form-field class="flex-1" subscriptSizing="dynamic">
        <mat-label>Nuevo hogar</mat-label>
        <input matInput [formField]="f.nombre" placeholder="Piso Ruzafa" />
        @for (e of f.nombre().errors(); track e.kind) {
          <mat-error>{{ e.message }}</mat-error>
        }
      </mat-form-field>
      <button mat-flat-button type="submit" class="mt-2" [disabled]="f().submitting()">
        <mat-icon>add_home</mat-icon> Crear
      </button>
    </form>
  </mat-card-content>
</mat-card>
```

## 7. El *shell*

```ts
// src/app/core/layout/shell/shell.ts
import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, computed, DestroyRef, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatMenuModule } from '@angular/material/menu';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';

import { AuthStore } from '../../auth/auth-store';
import { RUTA_HOGARES } from '../../config';
import { Campana } from '../../notificaciones/campana/campana';
import { Sincronizacion } from '../../tiempo-real/sincronizacion';
import { HogarStore } from '../../hogar/hogar-store';

const SECCIONES = [
  { ruta: 'dashboard', icono: 'monitoring', texto: 'Resumen' },
  { ruta: 'movimientos', icono: 'receipt_long', texto: 'Movimientos' },
  { ruta: 'tickets', icono: 'photo_camera', texto: 'Tickets' },
  { ruta: 'importaciones', icono: 'upload_file', texto: 'Importar extracto' },
  { ruta: 'presupuestos', icono: 'savings', texto: 'Presupuestos' },
  { ruta: 'categorias', icono: 'category', texto: 'Categorías' },
  { ruta: 'informes', icono: 'picture_as_pdf', texto: 'Informes' },
];

@Component({
  selector: 'app-shell',
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    MatToolbarModule,
    MatSidenavModule,
    MatListModule,
    MatIconModule,
    MatButtonModule,
    MatMenuModule,
    Campana,
  ],
  templateUrl: './shell.html',
})
export default class Shell {
  protected readonly store = inject(HogarStore);
  protected readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  protected readonly secciones = SECCIONES;
  protected readonly hogar = this.store.activo;
  protected readonly movil = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 768px)')
      .pipe(map((r) => r.matches)),
    { initialValue: false },
  );
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );
  /** La sección actual (/hogares/3/movimientos → "movimientos") para mantenerla al cambiar de hogar. */
  private readonly seccion = computed(() => this.url().split('?')[0].split('/')[3] ?? 'dashboard');

  constructor() {
    inject(Sincronizacion).iniciar(inject(DestroyRef)); // el WebSocket vive mientras el armazón (la sesión) existe
  }

  protected cambiarHogar(id: number) {
    this.router.navigate([RUTA_HOGARES, id, this.seccion()]);
  }
}
```

```html
<!-- src/app/core/layout/shell/shell.html -->
<mat-sidenav-container class="h-full">
  <mat-sidenav
    #menu
    [mode]="movil() ? 'over' : 'side'"
    [opened]="!movil() && !!hogar()"
    class="w-64"
  >
    @if (hogar(); as h) {
      <mat-nav-list>
        @for (s of secciones; track s.ruta) {
          <a
            mat-list-item
            [routerLink]="['/hogares', h.id, s.ruta]"
            routerLinkActive
            #activo="routerLinkActive"
            [activated]="activo.isActive"
            (click)="movil() && menu.close()"
          >
            <mat-icon matListItemIcon>{{ s.icono }}</mat-icon>
            <span matListItemTitle>{{ s.texto }}</span>
          </a>
        }
      </mat-nav-list>
    }
  </mat-sidenav>

  <mat-sidenav-content class="flex flex-col">
    <mat-toolbar class="sticky top-0 z-10 gap-2">
      @if (hogar()) {
        <button mat-icon-button (click)="menu.toggle()" aria-label="Menú">
          <mat-icon>menu</mat-icon>
        </button>
      }
      <button mat-button [matMenuTriggerFor]="hogares" class="!text-lg">
        {{ hogar()?.nombre ?? 'Gastos' }} <mat-icon iconPositionEnd>expand_more</mat-icon>
      </button>
      <mat-menu #hogares="matMenu">
        @for (h of store.hogares(); track h.id) {
          <button mat-menu-item (click)="cambiarHogar(h.id)">{{ h.nombre }}</button>
        }
        <a mat-menu-item routerLink="/hogares" [queryParams]="{ elegir: 1 }"
          ><mat-icon>add_home</mat-icon> Mis hogares</a
        >
      </mat-menu>
      <span class="flex-1"></span>
      <app-campana />
      <button mat-icon-button [matMenuTriggerFor]="cuenta" aria-label="Mi cuenta">
        <mat-icon>account_circle</mat-icon>
      </button>
      <mat-menu #cuenta="matMenu">
        <span class="block px-4 py-2 text-sm text-texto-suave">{{ auth.usuario()?.email }}</span>
        <a mat-menu-item routerLink="/notificaciones"
          ><mat-icon>notifications</mat-icon> Notificaciones</a
        >
        @if (auth.usuario()?.es_personal) {
          <a mat-menu-item routerLink="/soporte"><mat-icon>support_agent</mat-icon> Soporte</a>
        }
        <button mat-menu-item (click)="auth.logout()">
          <mat-icon>logout</mat-icon> Cerrar sesión
        </button>
      </mat-menu>
    </mat-toolbar>
    <main class="mx-auto w-full max-w-5xl flex-1 p-4">
      <router-outlet />
    </main>
  </mat-sidenav-content>
</mat-sidenav-container>
```

- **Menú lateral fijo en escritorio y desplegable en el móvil**, con `BreakpointObserver` del CDK convertido en *signal* (`toSignal`).
- **Cambiar de hogar conserva la sección**: si estás en los movimientos de un hogar y eliges otro, vas a los movimientos del otro.
- **La campana y `Sincronizacion`** (el WebSocket) se explican en el módulo 81: el *socket* vive lo que vive el *shell*, es decir, mientras hay *session*.

## 8. Movimientos

### API y *cache keys*

```ts
// src/app/features/movimientos/services/movimientos-api.ts
import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { rutaRelativa } from '../../../core/api/url';
import { Movimiento, MovimientoNuevo, PaginaCursor } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { ConsultaMovimientos } from '../interfaces/movimientos.models';

/** If-Match: la versión que se ha leído (la ETag es ese número entre comillas). Si ya no es la actual, 412. */
const siVersion = (version: number) => ({ 'If-Match': `"${version}"` });

@Service()
export class MovimientosApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  private base(hogarId: number) {
    return `${this.api}/hogares/${hogarId}`;
  }

  /** Primera página (con filtros) o la siguiente (la URL `next` ya lleva el cursor y los filtros). */
  pagina(hogarId: number, filtros: ConsultaMovimientos, siguiente: string | null) {
    if (siguiente) return this.http.get<PaginaCursor<Movimiento>>(rutaRelativa(siguiente));
    let params = new HttpParams();
    if (filtros.q) params = params.set('search', filtros.q);
    if (filtros.desde) params = params.set('fecha_after', filtros.desde);
    if (filtros.hasta) params = params.set('fecha_before', filtros.hasta);
    if (filtros.categoria) params = params.set('categoria', filtros.categoria);
    if (filtros.tipo) params = params.set('tipo', filtros.tipo);
    if (filtros.pendientes) params = params.set('revisado', false);
    return this.http.get<PaginaCursor<Movimiento>>(`${this.base(hogarId)}/movimientos/`, {
      params,
    });
  }

  /** Con Idempotency-Key: repetir el alta con la misma clave (un reintento tras un corte) no crea otro. */
  crear(hogarId: number, datos: MovimientoNuevo, clave: string = crypto.randomUUID()) {
    return this.http.post<Movimiento>(`${this.base(hogarId)}/movimientos/`, datos, {
      headers: { 'Idempotency-Key': clave },
    });
  }

  actualizar(hogarId: number, id: number, datos: MovimientoNuevo, version: number) {
    return this.http.put<Movimiento>(`${this.base(hogarId)}/movimientos/${id}/`, datos, {
      headers: siVersion(version),
    });
  }

  borrar(hogarId: number, id: number) {
    return this.http.delete<void>(`${this.base(hogarId)}/movimientos/${id}/`);
  }
}
```

Las dos escrituras son las del módulo 51 (§4; el *retry*, §7) contra la API del 73: `crear` lleva `Idempotency-Key` (si la respuesta se pierde y el usuario vuelve a pulsar "Guardar", la API devuelve el movimiento de la primera vez en lugar de apuntar el gasto dos veces) y `actualizar` lleva `If-Match` con la versión que se leyó. Aquí no hace falta pedir el detalle para tener la ETag: cada movimiento de la lista trae su `version`, y la ETag es ese número entre comillas (`siVersion`). Quien elige la clave es la página (§8, la página): la misma mientras no cambie lo que se envía.

```ts
// src/app/features/movimientos/interfaces/movimientos.models.ts
import { Signal } from '@angular/core';
import { FieldTree, ValidationError } from '@angular/forms/signals';

import { Categoria, Cuenta, Movimiento, MovimientoNuevo } from '../../../core/api/tipos';

/** Los tipos de la API que usan los components de movimientos (que no ven core/: los reciben de aquí). */
export type { Categoria, Cuenta, Movimiento, MovimientoNuevo } from '../../../core/api/tipos';

/** Los filtros de la lista: viven en la URL (?q=…&categoria=…) y se traducen a parámetros de la API. */
export interface ConsultaMovimientos {
  q?: string;
  desde?: string; // AAAA-MM-DD
  hasta?: string;
  categoria?: number;
  tipo?: 'gasto' | 'ingreso';
  pendientes?: boolean;
}

/**
 * Lo que el diálogo recibe de su page (MAT_DIALOG_DATA hace de input()): el movimiento a editar, los catálogos y
 * CÓMO guardar. El diálogo es presentacional: valida y arma el cuerpo; guardar en la API es cosa de la page.
 */
export interface DatosFormularioMovimiento {
  movimiento?: Movimiento; // editar; sin él, crear
  cuentas: Signal<Cuenta[]>;
  categorias: Signal<Categoria[]>;
  /** null si se ha guardado; si no, los errores del servidor, cada uno en su campo (o en el formulario). */
  guardar: (
    cuerpo: MovimientoNuevo,
    formulario: FieldTree<unknown>,
  ) => Promise<ValidationError.WithOptionalFieldTree[] | null>;
}

/** El modelo del formulario de un movimiento (Signal Forms). */
export interface ModeloFormularioMovimiento {
  tipo: 'gasto' | 'ingreso';
  importe: number | null; // siempre positivo en el formulario; el signo lo pone `tipo`
  fecha: string;
  concepto: string;
  cuenta: number | null;
  categoria: number | null;
  notas: string;
}
```

`movimientos.models.ts` reexporta los tipos de la API que usan los *components* (`export type { … }`): un *component* no puede importar `core/` (reglas de fronteras, apartado "Arquitectura del *frontend*"), así que los recibe de las *interfaces* de su *feature*.

```ts
// src/app/core/hogar/consultas.ts
import { queryOptions } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { HogaresApi } from './hogares-api';

/**
 * Claves de caché de TanStack Query: todo lo de un hogar cuelga de ['hogar', id, …].
 * Así se invalida con precisión: ['hogar', 3, 'movimientos'] (una lista) o ['hogar', 3] (todo el hogar).
 */
export const claves = {
  hogar: (hogarId: number) => ['hogar', hogarId] as const,
  movimientos: (hogarId: number) => ['hogar', hogarId, 'movimientos'] as const,
  categorias: (hogarId: number) => ['hogar', hogarId, 'categorias'] as const,
  cuentas: (hogarId: number) => ['hogar', hogarId, 'cuentas'] as const,
};

/**
 * Catálogos del hogar (movimientos, tickets, importaciones, presupuestos y categorías los usan): cambian poco,
 * así que se consideran frescos 5 minutos.
 */
export function opcionesCategorias(api: HogaresApi, hogarId: number) {
  return queryOptions({
    queryKey: claves.categorias(hogarId),
    queryFn: () => lastValueFrom(api.categorias(hogarId)),
    staleTime: 5 * 60_000,
  });
}

export function opcionesCuentas(api: HogaresApi, hogarId: number) {
  return queryOptions({
    queryKey: claves.cuentas(hogarId),
    queryFn: () => lastValueFrom(api.cuentas(hogarId)),
    staleTime: 5 * 60_000,
  });
}
```

`MovimientosApi` es el único sitio con HTTP de la *feature*; los filtros son un modelo de la *feature* (`interfaces/`), porque los usan también la *page* y el *component* de filtros, que no pueden importar un *service*. Las cuentas y las categorías no están aquí: son catálogos del hogar que usan varias *features*, y viven en `core/hogar/` (`HogaresApi` y las *query options* de `consultas.ts`).

Las ***cache keys* jerárquicas** son la base de todo lo que viene: invalidar `['hogar', 3, 'movimientos']` refresca cualquier lista de movimientos de ese hogar, tenga los filtros que tenga; invalidar `['hogar', 3]`, todo lo del hogar.

### *Components* compartidos

```ts
// src/app/shared/components/importe/importe.ts
import { CurrencyPipe } from '@angular/common';
import { Component, computed, input } from '@angular/core';

/** Importe con signo y color: rojo los gastos, verde los ingresos. Acepta el texto decimal de la API ("-45.30"). */
@Component({
  selector: 'app-importe',
  imports: [CurrencyPipe],
  templateUrl: './importe.html',
  host: {
    class: 'tabular-nums whitespace-nowrap',
    '[class.text-gasto]': 'numero() < 0',
    '[class.text-ingreso]': 'numero() > 0',
  },
})
export class Importe {
  readonly valor = input.required<string | number>();
  protected readonly numero = computed(() => Number(this.valor()));
}
```

```html
<!-- src/app/shared/components/importe/importe.html -->
{{ numero() | currency }}
```

Lo que recibe el diálogo es un tipo genérico, sin dominio: va a `shared/interfaces/`.

```typescript
// src/app/shared/interfaces/datos-confirmar.ts
/** Lo que enseña el diálogo de "¿seguro?" (DialogoConfirmar, lo abre Confirmaciones). */
export interface DatosConfirmar {
  titulo: string;
  mensaje: string;
  accion: string;
}
```

```ts
// src/app/shared/components/confirmar/confirmar.ts
import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';

import { DatosConfirmar } from '../../interfaces/datos-confirmar';

/** El diálogo de "¿seguro?". No se usa en plantillas: lo abre Confirmaciones. */
@Component({
  selector: 'app-confirmar',
  imports: [MatDialogModule, MatButtonModule],
  templateUrl: './confirmar.html',
})
export class DialogoConfirmar {
  protected readonly datos = inject<DatosConfirmar>(MAT_DIALOG_DATA);
}
```

```html
<!-- src/app/shared/components/confirmar/confirmar.html -->
<h2 mat-dialog-title>{{ datos.titulo }}</h2>
<mat-dialog-content>{{ datos.mensaje }}</mat-dialog-content>
<mat-dialog-actions align="end">
  <button mat-button [mat-dialog-close]="false">Cancelar</button>
  <button mat-flat-button [mat-dialog-close]="true" cdkFocusInitial>{{ datos.accion }}</button>
</mat-dialog-actions>
```

```ts
// src/app/shared/components/confirmar/confirmaciones.ts
import { inject, Service } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';

import { DatosConfirmar } from '../../interfaces/datos-confirmar';
import { DialogoConfirmar } from './confirmar';

/** `await confirmaciones.preguntar(…)`: true si la persona confirma (el diálogo, en confirmar.ts). */
@Service()
export class Confirmaciones {
  private readonly dialog = inject(MatDialog);

  async preguntar(titulo: string, mensaje: string, accion = 'Aceptar'): Promise<boolean> {
    const ref = this.dialog.open<DialogoConfirmar, DatosConfirmar, boolean>(DialogoConfirmar, {
      data: { titulo, mensaje, accion },
      role: 'alertdialog',
    });
    return (await firstValueFrom(ref.afterClosed())) === true;
  }
}
```

Y lo que pinta el selector, también en `shared/interfaces/` (no depende del tipo de la API):

```typescript
// src/app/shared/interfaces/opcion-categoria.ts
/** Lo que el selector necesita de cada categoría. La `Categoria` de la API lo cumple, y shared/ no depende de ella. */
export interface OpcionCategoria {
  id: number;
  nombre: string;
  color?: string;
  padre?: number | null;
}
```

```ts
// src/app/shared/components/selector-categoria/selector-categoria.ts
import { Component, computed, input, model, output } from '@angular/core';
import { FormValueControl } from '@angular/forms/signals';

import { OpcionCategoria } from '../../interfaces/opcion-categoria';

/** Control propio para Signal Forms (módulo 53): basta con un model() llamado `value`. */
@Component({
  selector: 'app-selector-categoria',
  templateUrl: './selector-categoria.html',
})
export class SelectorCategoria implements FormValueControl<number | null> {
  readonly value = model<number | null>(null);
  readonly disabled = input(false);
  readonly touch = output<void>();
  readonly categorias = input.required<OpcionCategoria[]>();
  readonly etiqueta = input('Categoría');

  /** Cada padre seguido de sus hijas. */
  protected readonly ordenadas = computed(() => {
    const todas = this.categorias();
    return todas
      .filter((c) => !c.padre)
      .flatMap((p) => [p, ...todas.filter((c) => c.padre === p.id)]);
  });

  protected elegir(id: number) {
    this.value.set(this.value() === id ? null : id); // pulsar la elegida la desmarca
    this.touch.emit();
  }
}
```

```html
<!-- src/app/shared/components/selector-categoria/selector-categoria.html -->
<!-- Botones conmutables (aria-pressed), no un radiogroup: se elige y se deselecciona, y no hay flechas
     ni roving tabindex que un radio prometería al lector de pantalla -->
<div role="group" [attr.aria-label]="etiqueta()" class="flex flex-wrap gap-2">
  @for (c of ordenadas(); track c.id) {
    <button
      type="button"
      [attr.aria-pressed]="c.id === value()"
      [disabled]="disabled()"
      (click)="elegir(c.id)"
      class="flex items-center gap-1 rounded-full border px-3 py-1 text-sm"
      [class.border-primario]="c.id === value()"
      [class.bg-superficie-alta]="c.id === value()"
    >
      <span class="inline-block size-2.5 rounded-full" [style.background]="c.color"></span>
      {{ c.padre ? '· ' : '' }}{{ c.nombre }}
    </button>
  }
</div>
```

`SelectorCategoria` es un ***custom control* de Signal Forms** (módulo 53): con un `model()` llamado `value` ya funciona con `[formField]`; `disabled` y `touch` son opcionales.

- **Un *component* de `shared/` no conoce la API**: `SelectorCategoria` declara lo que necesita de cada categoría (`OpcionCategoria`) y la `Categoria` del *schema* lo cumple por estructura (*structural typing*). Si mañana el *backoffice* lo usa con otro tipo, también vale.
- **Un archivo por clase**: el diálogo (`DialogoConfirmar`, en `confirmar.ts`) y el *service* que lo abre (`Confirmaciones`, en `confirmaciones.ts`) comparten carpeta. Las *pages* hacen `await this.confirmaciones.preguntar(…)`.

### Filtros (*presentational component*)

```ts
// src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts
import { Component, DestroyRef, inject, input, output } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { debounceTime, distinctUntilChanged, Subject } from 'rxjs';

import { RETARDO_BUSQUEDA_MS } from '../../../../shared/utils/flujos';
import { Categoria, ConsultaMovimientos } from '../../interfaces/movimientos.models';

/** Presentacional: recibe los filtros (de la URL) y emite los cambios. No sabe nada del router. */
@Component({
  selector: 'app-filtros-movimientos',
  imports: [
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatButtonToggleModule,
    MatChipsModule,
    MatIconModule,
  ],
  templateUrl: './filtros-movimientos.html',
})
export class FiltrosMovimientos {
  readonly valor = input.required<ConsultaMovimientos>();
  readonly categorias = input<Categoria[]>([]);
  readonly cambio = output<Partial<ConsultaMovimientos>>();

  /** Teclear no lanza una petición por letra: se espera a que el usuario pare 300 ms (RxJS, módulo 46). */
  protected readonly busqueda = new Subject<string>();

  constructor() {
    this.busqueda
      .pipe(
        debounceTime(RETARDO_BUSQUEDA_MS),
        distinctUntilChanged(),
        takeUntilDestroyed(inject(DestroyRef)),
      )
      .subscribe((q) => this.cambiar({ q: q || undefined }));
  }

  protected cambiar(cambio: Partial<ConsultaMovimientos>) {
    this.cambio.emit(cambio);
  }
}
```

```html
<!-- src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.html -->
<div class="flex flex-wrap items-center gap-2">
  <mat-form-field class="grow basis-64" subscriptSizing="dynamic">
    <mat-icon matPrefix>search</mat-icon>
    <input
      #campoBusqueda
      matInput
      type="search"
      placeholder="Buscar concepto o comercio"
      aria-label="Buscar"
      [value]="valor().q ?? ''"
      (input)="busqueda.next(campoBusqueda.value)"
    />
  </mat-form-field>
  <mat-form-field class="w-44" subscriptSizing="dynamic">
    <mat-label>Categoría</mat-label>
    <mat-select
      [value]="valor().categoria ?? null"
      (selectionChange)="cambiar({ categoria: $event.value ?? undefined })"
    >
      <mat-option [value]="null">Todas</mat-option>
      @for (c of categorias(); track c.id) {
        <mat-option [value]="c.id">{{ c.padre ? '· ' : '' }}{{ c.nombre }}</mat-option>
      }
    </mat-select>
  </mat-form-field>
  <mat-form-field class="w-40" subscriptSizing="dynamic">
    <mat-label>Desde</mat-label>
    <input
      #campoDesde
      matInput
      type="date"
      [value]="valor().desde ?? ''"
      (change)="cambiar({ desde: campoDesde.value || undefined })"
    />
  </mat-form-field>
  <mat-form-field class="w-40" subscriptSizing="dynamic">
    <mat-label>Hasta</mat-label>
    <input
      #campoHasta
      matInput
      type="date"
      [value]="valor().hasta ?? ''"
      (change)="cambiar({ hasta: campoHasta.value || undefined })"
    />
  </mat-form-field>
  <mat-button-toggle-group
    [value]="valor().tipo ?? ''"
    (change)="cambiar({ tipo: $event.value || undefined })"
    aria-label="Tipo"
  >
    <mat-button-toggle value="">Todo</mat-button-toggle>
    <mat-button-toggle value="gasto">Gastos</mat-button-toggle>
    <mat-button-toggle value="ingreso">Ingresos</mat-button-toggle>
  </mat-button-toggle-group>
  <!-- una opción (role="option") necesita su listbox alrededor: si no, axe lo marca como crítico -->
  <mat-chip-listbox aria-label="Revisión">
    <mat-chip-option
      [selected]="!!valor().pendientes"
      (selectionChange)="cambiar({ pendientes: $event.selected || undefined })"
    >
      Por revisar
    </mat-chip-option>
  </mat-chip-listbox>
</div>
```

### *Form* (Signal Forms en un diálogo)

```ts
// src/app/features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.ts
import { Component, computed, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, min, required, validate } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';

import { SelectorCategoria } from '../../../../../shared/components/selector-categoria/selector-categoria';
import {
  DatosFormularioMovimiento,
  ModeloFormularioMovimiento,
} from '../../../interfaces/movimientos.models';

const hoy = () => new Date().toLocaleDateString('sv-SE'); // AAAA-MM-DD en la zona del navegador

@Component({
  selector: 'app-formulario-movimiento',
  imports: [
    FormField,
    FormRoot,
    MatDialogModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    SelectorCategoria,
  ],
  templateUrl: './formulario-movimiento.html',
})
export class FormularioMovimiento {
  protected readonly datos = inject<DatosFormularioMovimiento>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<FormularioMovimiento, boolean>>(MatDialogRef);

  protected readonly modelo = signal<ModeloFormularioMovimiento>(this.inicial());
  protected readonly categoriasDelTipo = computed(() =>
    this.datos.categorias().filter((c) => !!c.es_ingreso === (this.modelo().tipo === 'ingreso')),
  );

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.importe, { message: 'Indica el importe' });
      min(r.importe, 0.01, { message: 'Debe ser mayor que cero' });
      required(r.fecha);
      validate(r.fecha, ({ value }) =>
        value() > hoy() ? { kind: 'futura', message: 'No puede ser una fecha futura' } : null,
      );
      required(r.concepto, { message: 'Escribe un concepto' });
      required(r.cuenta, { message: 'Elige la cuenta' });
    },
    {
      submission: {
        action: async (f) => {
          const m = this.modelo();
          const cuerpo = {
            fecha: m.fecha,
            importe: (m.tipo === 'gasto' ? -m.importe! : m.importe!).toFixed(2),
            concepto: m.concepto,
            cuenta: m.cuenta!,
            categoria: m.categoria,
            notas: m.notas,
          };
          const errores = await this.datos.guardar(cuerpo, f);
          if (!errores) this.ref.close(true);
          return errores;
        },
      },
    },
  );

  protected cambiarTipo(tipo: 'gasto' | 'ingreso') {
    this.modelo.update((m) => ({ ...m, tipo, categoria: null })); // las categorías de gasto e ingreso son distintas
  }

  private inicial(): ModeloFormularioMovimiento {
    const m = this.datos.movimiento;
    if (!m)
      return {
        tipo: 'gasto',
        importe: null,
        fecha: hoy(),
        concepto: '',
        cuenta: null,
        categoria: null,
        notas: '',
      };
    const importe = Number(m.importe);
    return {
      tipo: importe < 0 ? 'gasto' : 'ingreso',
      importe: Math.abs(importe),
      fecha: m.fecha,
      concepto: m.concepto,
      cuenta: m.cuenta,
      categoria: m.categoria ?? null,
      notas: m.notas ?? '',
    };
  }
}
```

```html
<!-- src/app/features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.html -->
<h2 mat-dialog-title>{{ datos.movimiento ? 'Editar movimiento' : 'Nuevo movimiento' }}</h2>
<form [formRoot]="f">
  <mat-dialog-content class="flex flex-col gap-1">
    <mat-button-toggle-group
      [value]="modelo().tipo"
      (change)="cambiarTipo($event.value)"
      aria-label="Tipo"
      class="mb-3 self-start"
    >
      <mat-button-toggle value="gasto">Gasto</mat-button-toggle>
      <mat-button-toggle value="ingreso">Ingreso</mat-button-toggle>
    </mat-button-toggle-group>
    <div class="grid grid-cols-2 gap-2">
      <mat-form-field>
        <mat-label>Importe (€)</mat-label>
        <input matInput type="number" step="0.01" inputmode="decimal" [formField]="f.importe" />
        @for (e of f.importe().errors(); track e.kind) {
          <mat-error>{{ e.message }}</mat-error>
        }
      </mat-form-field>
      <mat-form-field>
        <mat-label>Fecha</mat-label>
        <input matInput type="date" [formField]="f.fecha" />
        @for (e of f.fecha().errors(); track e.kind) {
          <mat-error>{{ e.message }}</mat-error>
        }
      </mat-form-field>
    </div>
    <mat-form-field class="w-full">
      <mat-label>Concepto</mat-label>
      <input matInput [formField]="f.concepto" />
      @for (e of f.concepto().errors(); track e.kind) {
        <mat-error>{{ e.message }}</mat-error>
      }
    </mat-form-field>
    <mat-form-field class="w-full">
      <mat-label>Cuenta</mat-label>
      <mat-select [formField]="f.cuenta">
        @for (c of datos.cuentas(); track c.id) {
          <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
        }
      </mat-select>
      @for (e of f.cuenta().errors(); track e.kind) {
        <mat-error>{{ e.message }}</mat-error>
      }
    </mat-form-field>
    <p class="mb-1 text-sm text-texto-suave">Categoría</p>
    <app-selector-categoria [formField]="f.categoria" [categorias]="categoriasDelTipo()" />
    <mat-form-field class="mt-3 w-full">
      <mat-label>Notas</mat-label>
      <textarea matInput rows="2" [formField]="f.notas"></textarea>
    </mat-form-field>
    @for (e of f().errors(); track $index) {
      <p role="alert" class="text-sm text-error">{{ e.message }}</p>
    }
  </mat-dialog-content>
  <mat-dialog-actions align="end">
    <button mat-button type="button" mat-dialog-close>Cancelar</button>
    <button mat-flat-button type="submit" [disabled]="f().submitting()">Guardar</button>
  </mat-dialog-actions>
</form>
```

![El formulario de movimiento con el selector de categorías](img/80-nuevo-movimiento.png)

- **El *form model* no es el de la API**: el usuario escribe un importe positivo y elige "Gasto" o "Ingreso"; el signo se pone al enviar. Cada *layer* tiene la forma que le conviene.
- **La *validation* del cliente para la experiencia, la del servidor para la verdad**: los errores que devuelva la API (por ejemplo, una cuenta de otro hogar) se reparten en los *fields* con `erroresDelServidor`.
- **Un diálogo *presentational***: no inyecta `MovimientosApi`. `MAT_DIALOG_DATA` hace de `input()` (el movimiento, las cuentas y las categorías como *signals*, para que lleguen aunque se abra antes de cargarlas) y `guardar` es la acción de la *page*: recibe el cuerpo y el formulario, y devuelve `null` o los errores del servidor ya repartidos. El diálogo valida, arma el cuerpo, devuelve esos errores a Signal Forms y se cierra con `true` si todo ha ido bien.
- **`toLocaleDateString('sv-SE')`** da `AAAA-MM-DD` en la zona del navegador; `toISOString()` daría la fecha en UTC (a las 00:30 en Madrid, ¡la del día anterior!).

### La página: *virtual scroll* + cursor

```ts
// src/app/features/movimientos/pages/movimientos/movimientos.ts
import { CdkVirtualScrollViewport, ScrollingModule } from '@angular/cdk/scrolling';
import { DatePipe } from '@angular/common';
import { booleanAttribute, Component, computed, inject, input, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Router } from '@angular/router';
import {
  injectInfiniteQuery,
  injectMutation,
  injectQuery,
  QueryClient,
} from '@tanstack/angular-query-experimental';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { Movimiento } from '../../../../core/api/tipos';
import { claves, opcionesCategorias, opcionesCuentas } from '../../../../core/hogar/consultas';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { Avisos } from '../../../../core/http/avisos';
import { ErrorApi } from '../../../../core/http/errores';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { Importe } from '../../../../shared/components/importe/importe';
import { FormularioMovimiento } from '../../components/dialogs/formulario-movimiento/formulario-movimiento';
import { FiltrosMovimientos } from '../../components/filtros-movimientos/filtros-movimientos';
import {
  DatosFormularioMovimiento,
  ConsultaMovimientos,
} from '../../interfaces/movimientos.models';
import { MovimientosApi } from '../../services/movimientos-api';

/** "3" → 3; ausente o basura → undefined (con numberAttribute, un parámetro ausente daría NaN, módulo 50). */
const numeroOpcional = (v: unknown) =>
  v == null || v === '' || isNaN(Number(v)) ? undefined : Number(v);

@Component({
  selector: 'app-movimientos',
  imports: [
    ScrollingModule,
    DatePipe,
    MatButtonModule,
    MatIconModule,
    MatMenuModule,
    MatProgressBarModule,
    Importe,
    FiltrosMovimientos,
  ],
  templateUrl: './movimientos.html',
})
export default class Movimientos {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(MovimientosApi);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly router = inject(Router);
  private readonly dialog = inject(MatDialog);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  private readonly confirmaciones = inject(Confirmaciones);
  private readonly viewport = viewChild(CdkVirtualScrollViewport);

  // ── Filtros: la URL es la fuente de verdad (?q=…&categoria=…), enlazada como inputs (withComponentInputBinding)
  readonly q = input<string>();
  readonly desde = input<string>();
  readonly hasta = input<string>();
  readonly categoria = input(undefined, { transform: numeroOpcional });
  readonly tipo = input<'gasto' | 'ingreso'>();
  readonly pendientes = input(false, { transform: booleanAttribute });

  protected readonly filtros = computed<ConsultaMovimientos>(() => ({
    q: this.q(),
    desde: this.desde(),
    hasta: this.hasta(),
    categoria: this.categoria(),
    tipo: this.tipo(),
    pendientes: this.pendientes() || undefined,
  }));

  private readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly categorias = injectQuery(() =>
    opcionesCategorias(this.hogaresApi, this.hogarId()),
  );
  private readonly cuentas = injectQuery(() => opcionesCuentas(this.hogaresApi, this.hogarId()));

  /** Scroll infinito con la paginación por cursor de la API: cada página trae `next`. */
  protected readonly movimientos = injectInfiniteQuery(() => ({
    queryKey: [...claves.movimientos(this.hogarId()), this.filtros()],
    queryFn: ({ pageParam }) =>
      lastValueFrom(this.api.pagina(this.hogarId(), this.filtros(), pageParam)),
    initialPageParam: null as string | null,
    getNextPageParam: (ultima) => ultima.next,
  }));

  protected readonly filas = computed(
    () => this.movimientos.data()?.pages.flatMap((p) => p.results) ?? [],
  );
  protected readonly porId = (_: number, m: Movimiento) => m.id;

  private readonly borrado = injectMutation(() => ({
    mutationFn: (m: Movimiento) => lastValueFrom(this.api.borrar(this.hogarId(), m.id)),
    onSuccess: () => {
      this.avisos.exito('Movimiento borrado');
      return this.queryClient.invalidateQueries({ queryKey: claves.movimientos(this.hogarId()) });
    },
  }));

  protected alDesplazar() {
    const vp = this.viewport();
    if (!vp || !this.movimientos.hasNextPage() || this.movimientos.isFetchingNextPage()) return;
    if (vp.getRenderedRange().end > this.filas().length - 15) this.movimientos.fetchNextPage(); // a 15 filas del final
  }

  protected filtrar(cambio: Partial<ConsultaMovimientos>) {
    // Cada filtro es una entrada del historial ("atrás" lo deshace), menos la búsqueda: cada pausa al teclear
    // crearía una, y "atrás" iría letra a letra
    this.router.navigate([], {
      queryParams: cambio,
      queryParamsHandling: 'merge',
      replaceUrl: 'q' in cambio,
    });
  }

  /** El formulario es presentacional: recibe los catálogos y CÓMO guardar; guardar (con el service) es de la page. */
  protected abrirFormulario(movimiento?: Movimiento) {
    if (movimiento && !this.store.puedeEditar()) return;
    const hogarId = this.hogarId();
    // Idempotency-Key: la misma mientras no cambie lo que se envía (un reintento no duplica el gasto)
    let alta: { cuerpo: string; clave: string } | undefined;
    const claveDelAlta = (cuerpo: unknown) => {
      const json = JSON.stringify(cuerpo);
      if (alta?.cuerpo !== json) alta = { cuerpo: json, clave: crypto.randomUUID() };
      return alta.clave;
    };
    this.dialog
      .open<FormularioMovimiento, DatosFormularioMovimiento, boolean>(FormularioMovimiento, {
        data: {
          movimiento,
          cuentas: computed(() => this.cuentas.data() ?? []),
          categorias: computed(() => this.categorias.data() ?? []),
          guardar: async (cuerpo, formulario) => {
            try {
              await firstValueFrom(
                movimiento
                  ? this.api.actualizar(hogarId, movimiento.id, cuerpo, movimiento.version)
                  : this.api.crear(hogarId, cuerpo, claveDelAlta(cuerpo)),
              );
              return null;
            } catch (e) {
              if (e instanceof ErrorApi && e.status === 412) {
                // otra persona lo ha cambiado: el formulario lo dice y la lista se recarga con la versión actual
                this.queryClient.invalidateQueries({ queryKey: claves.movimientos(hogarId) });
              }
              return erroresDelServidor(e, formulario);
            }
          },
        },
        width: '32rem',
        autoFocus: 'first-tabbable',
      })
      .afterClosed()
      .subscribe((guardado) => {
        if (!guardado) return;
        this.avisos.exito(movimiento ? 'Movimiento actualizado' : 'Movimiento creado');
        this.queryClient.invalidateQueries({ queryKey: claves.movimientos(hogarId) });
      });
  }

  protected async borrar(m: Movimiento) {
    if (
      await this.confirmaciones.preguntar('Borrar movimiento', `¿Borrar «${m.concepto}»?`, 'Borrar')
    ) {
      this.borrado.mutate(m);
    }
  }
}
```

En `abrirFormulario`, la `Idempotency-Key` del alta vive mientras el diálogo está abierto y **cambia si cambia el cuerpo**: un reintento del mismo gasto lleva la misma clave (la API responde lo de la primera vez), pero si el usuario corrige el importe tras un error, es otra operación y lleva otra (con la misma, la API respondería 422 `clave_idempotencia_reutilizada`). Al editar, si otra persona del hogar ha guardado antes, la API responde 412: `erroresDelServidor` pone su título ("Otra persona lo ha modificado…") en el formulario y la lista se recarga, así que al reabrir el diálogo ya se edita la versión actual.

```html
<!-- src/app/features/movimientos/pages/movimientos/movimientos.html -->
<div class="mb-3 flex items-center justify-between gap-2">
  <h1 class="text-2xl font-medium">Movimientos</h1>
  @if (store.puedeEditar()) {
    <button mat-flat-button (click)="abrirFormulario()"><mat-icon>add</mat-icon> Nuevo</button>
  }
</div>

<app-filtros-movimientos
  [valor]="filtros()"
  [categorias]="categorias.data() ?? []"
  (cambio)="filtrar($event)"
/>

@if (movimientos.isFetching() && !movimientos.isFetchingNextPage()) {
  <mat-progress-bar mode="indeterminate" class="mt-2" aria-label="Cargando movimientos" />
}

@if (movimientos.isError()) {
  <p role="alert" class="mt-4 text-error">No se han podido cargar los movimientos.</p>
} @else if (movimientos.isSuccess() && filas().length === 0) {
  <p class="mt-8 text-center text-texto-suave">No hay movimientos con estos filtros.</p>
} @else {
  <!-- Solo se pintan las filas visibles (más unas pocas): 10 000 movimientos = ~20 nodos en el DOM (módulo 55) -->
  <cdk-virtual-scroll-viewport
    itemSize="64"
    class="mt-3 h-[calc(100dvh-15rem)]"
    (scrolledIndexChange)="alDesplazar()"
  >
    <!--
      Sin botones dentro de botones (axe: nested-interactive, módulo 82). La fila NO es interactiva:
      el concepto es un <button> cuyo ::before se estira sobre toda la fila (patrón "stretched link"),
      y el menú de acciones, por encima (relative z-10), es un botón hermano.
    -->
    <div
      *cdkVirtualFor="let m of filas(); trackBy: porId"
      data-fila
      class="relative grid h-16 grid-cols-[4.5rem_1fr_auto] items-center gap-3 border-b px-2 hover:bg-superficie-alta"
    >
      <span class="text-sm text-texto-suave">{{ m.fecha | date: 'd MMM' }}</span>
      <span class="min-w-0">
        @if (store.puedeEditar()) {
          <button
            type="button"
            class="block w-full truncate text-left before:absolute before:inset-0 before:content-['']"
            (click)="abrirFormulario(m)"
          >
            {{ m.concepto }}
            @if (!m.revisado) {
              <mat-icon class="!size-4 !text-base align-middle text-error" aria-label="Por revisar"
                >error</mat-icon
              >
            }
          </button>
        } @else {
          <span class="block truncate">{{ m.concepto }}</span>
        }
        <span class="flex items-center gap-1 truncate text-xs text-texto-suave">
          @if (m.categoria_nombre) {
            <span
              class="inline-block size-2 rounded-full"
              [style.background]="m.categoria_color"
            ></span>
            {{ m.categoria_nombre }} ·
          }
          {{ m.cuenta_nombre }}
        </span>
      </span>
      <span class="flex items-center">
        <app-importe [valor]="m.importe" />
        @if (store.esAdmin()) {
          <button
            mat-icon-button
            class="relative z-10"
            [matMenuTriggerFor]="acciones"
            [matMenuTriggerData]="{ m }"
            aria-label="Acciones"
          >
            <mat-icon>more_vert</mat-icon>
          </button>
        }
      </span>
    </div>
    @if (movimientos.isFetchingNextPage()) {
      <p class="py-4 text-center text-sm text-texto-suave">Cargando más…</p>
    }
  </cdk-virtual-scroll-viewport>
}

<mat-menu #acciones="matMenu">
  <ng-template matMenuContent let-m="m">
    <button mat-menu-item (click)="borrar(m)"><mat-icon>delete</mat-icon> Borrar</button>
  </ng-template>
</mat-menu>
```

- **La *page* guarda y el diálogo pregunta**: `abrirFormulario` le pasa los catálogos (las mismas *queries* de `core/hogar/consultas.ts`) y un `guardar` que llama a `MovimientosApi` y, si falla, devuelve `erroresDelServidor(e, formulario)`. Al cerrarse con `true`, avisa e invalida `['hogar', h, 'movimientos']`.
- **Dos formas de escribir, cada una donde encaja.** Borrar es una *mutation* (`injectMutation`): no hay formulario que espere el resultado, y como no tiene `onError`, un fallo lo enseña `ErroresGlobales` a través de la `MutationCache` (§4). Guardar se hace con `await firstValueFrom(...)` porque Signal Forms necesita que la acción del formulario **devuelva** los errores del servidor para repartirlos en sus campos; la invalidación va al cerrarse el diálogo.
- **`injectInfiniteQuery` con el cursor de la API**: cada página trae `next` y TanStack Query la guarda como "parámetro de la página siguiente". Las páginas se acumulan en `data().pages`.
- **`cdk-virtual-scroll-viewport`** pinta solo las filas visibles: 10 000 movimientos son unos 20 nodos en el DOM. Al acercarse a 15 filas del final se pide la página siguiente. `itemSize="64"` es la altura de la fila en píxeles y tiene que coincidir con su `h-16` (64 px); y el *viewport* necesita altura propia (`h-[calc(100dvh-15rem)]`): sin ella mide 0 y no se ve nada (módulo 55).
- **Los filtros son `input()`s enlazados a la URL** (`?q=`, `?categoria=`…). Cambiar un filtro es **navegar**, y cada filtro crea su entrada en el historial: "atrás" lo deshace. La búsqueda es la excepción (`replaceUrl: 'q' in cambio`): con una entrada por pausa al teclear, "atrás" iría letra a letra. La *query* lee los `input()`s, así que cambia de clave y se pide sola. Y la página anterior de cada combinación de filtros queda en la *cache*: volver atrás es instantáneo.

> 🔎 **Comprobado:** con `input(undefined, { transform: numberAttribute })`, un parámetro de URL **ausente** llega como `NaN` (no como `undefined`) y la API recibiría `?categoria=NaN`. La función `numeroOpcional` lo evita (ya lo vimos en el módulo 50).

## 9. Categorías: *drag and drop* con *optimistic update*

```ts
// src/app/features/categorias/services/categorias-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Categoria, CategoriaNueva } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

/** Crear y ordenar categorías. La lista (un catálogo que usan varias features) la da HogaresApi. */
@Service()
export class CategoriasApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  crear(hogarId: number, datos: CategoriaNueva) {
    return this.http.post<Categoria>(`${this.api}/hogares/${hogarId}/categorias/`, datos);
  }

  reordenar(hogarId: number, ids: number[]) {
    return this.http.post<void>(`${this.api}/hogares/${hogarId}/categorias/reordenar/`, { ids });
  }
}
```

```ts
// src/app/features/categorias/pages/categorias/categorias.ts
import {
  CdkDrag,
  CdkDragDrop,
  CdkDragHandle,
  CdkDragPlaceholder,
  CdkDropList,
  moveItemInArray,
} from '@angular/cdk/drag-drop';
import { Component, computed, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, pattern, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { Categoria } from '../../../../core/api/tipos';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { Avisos } from '../../../../core/http/avisos';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { claves, opcionesCategorias } from '../../../../core/hogar/consultas';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { CategoriasApi } from '../../services/categorias-api';

@Component({
  selector: 'app-categorias',
  imports: [
    CdkDropList,
    CdkDrag,
    CdkDragHandle,
    CdkDragPlaceholder,
    FormField,
    FormRoot,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatCheckboxModule,
  ],
  templateUrl: './categorias.html',
})
export default class Categorias {
  protected readonly store = inject(HogarStore);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly api = inject(CategoriasApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  private readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly categorias = injectQuery(() =>
    opcionesCategorias(this.hogaresApi, this.hogarId()),
  );
  protected readonly principales = computed(() =>
    (this.categorias.data() ?? [])
      .filter((c) => !c.padre)
      .sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0)),
  );
  protected hijasDe(id: number) {
    return (this.categorias.data() ?? [])
      .filter((c) => c.padre === id)
      .map((c) => c.nombre)
      .join(', ');
  }

  /**
   * Actualización optimista (módulo 52): la lista cambia al soltar, sin esperar a la API.
   * Si la API falla, se vuelve al orden anterior.
   */
  private readonly reordenar = injectMutation(() => ({
    mutationFn: (ids: number[]) => lastValueFrom(this.api.reordenar(this.hogarId(), ids)),
    onMutate: async (ids: number[]) => {
      const clave = claves.categorias(this.hogarId());
      await this.queryClient.cancelQueries({ queryKey: clave }); // que una recarga en curso no pise el cambio
      const anterior = this.queryClient.getQueryData<Categoria[]>(clave);
      this.queryClient.setQueryData<Categoria[]>(clave, (actuales) =>
        actuales?.map((c) => (ids.includes(c.id) ? { ...c, orden: ids.indexOf(c.id) } : c)),
      );
      return { anterior };
    },
    onError: (_e, _ids, contexto) => {
      this.queryClient.setQueryData(claves.categorias(this.hogarId()), contexto?.anterior);
      this.avisos.error('No se pudo guardar el nuevo orden');
    },
    onSettled: () =>
      this.queryClient.invalidateQueries({ queryKey: claves.categorias(this.hogarId()) }),
  }));

  protected soltar(e: CdkDragDrop<Categoria[]>) {
    if (e.previousIndex === e.currentIndex) return;
    const ordenadas = [...this.principales()];
    moveItemInArray(ordenadas, e.previousIndex, e.currentIndex);
    this.reordenar.mutate(ordenadas.map((c) => c.id));
  }

  // ── Alta ──
  protected readonly modelo = signal({
    nombre: '',
    color: '#607d8b',
    padre: null as number | null,
    es_ingreso: false,
  });
  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.nombre, { message: 'Ponle un nombre' });
      maxLength(r.nombre, 60);
      pattern(r.color, /^#[0-9a-fA-F]{6}$/);
    },
    {
      submission: {
        action: async (f) => {
          try {
            await firstValueFrom(this.api.crear(this.hogarId(), this.modelo()));
            this.modelo.set({ nombre: '', color: '#607d8b', padre: null, es_ingreso: false });
            await this.queryClient.invalidateQueries({
              queryKey: claves.categorias(this.hogarId()),
            });
            return null;
          } catch (e) {
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );
}
```

```html
<!-- src/app/features/categorias/pages/categorias/categorias.html -->
<h1 class="mb-4 text-2xl font-medium">Categorías</h1>
<p class="mb-2 text-sm text-texto-suave">
  Arrastra para cambiar el orden en que aparecen en los formularios y el resumen.
</p>

<ul
  cdkDropList
  [cdkDropListDisabled]="!store.esAdmin()"
  (cdkDropListDropped)="soltar($event)"
  class="divide-y rounded-lg border"
>
  @for (c of principales(); track c.id) {
    <li cdkDrag [cdkDragData]="c" class="flex items-center gap-3 bg-superficie px-3 py-2">
      @if (store.esAdmin()) {
        <mat-icon
          cdkDragHandle
          class="cursor-grab text-texto-suave"
          aria-label="Arrastrar para reordenar"
          >drag_indicator</mat-icon
        >
      }
      <span class="inline-block size-3 rounded-full" [style.background]="c.color"></span>
      <span class="flex-1"
        >{{ c.nombre }}
        @if (c.es_ingreso) {
          <span class="text-xs text-texto-suave">(ingresos)</span>
        }
      </span>
      <span class="text-sm text-texto-suave">{{ hijasDe(c.id) }}</span>
      <div *cdkDragPlaceholder class="h-10 border-2 border-dashed border-primario"></div>
    </li>
  }
</ul>

@if (store.esAdmin()) {
  <mat-card class="mt-6 max-w-xl">
    <mat-card-header><mat-card-title>Nueva categoría</mat-card-title></mat-card-header>
    <mat-card-content>
      <form [formRoot]="f" class="mt-3 grid grid-cols-[1fr_auto] gap-2">
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput [formField]="f.nombre" />
          @for (e of f.nombre().errors(); track e.kind) {
            <mat-error>{{ e.message }}</mat-error>
          }
        </mat-form-field>
        <input type="color" [formField]="f.color" aria-label="Color" class="mt-2 h-10 w-14" />
        <mat-form-field class="col-span-2">
          <mat-label>Dentro de (opcional)</mat-label>
          <mat-select [formField]="f.padre">
            <mat-option [value]="null">— Ninguna (principal) —</mat-option>
            @for (c of principales(); track c.id) {
              <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-checkbox [formField]="f.es_ingreso">Es de ingresos</mat-checkbox>
        <button
          mat-flat-button
          type="submit"
          class="justify-self-end"
          [disabled]="f().submitting()"
        >
          Añadir
        </button>
      </form>
    </mat-card-content>
  </mat-card>
}
```

![Categorías reordenables](img/80-categorias.png)

- ***Optimistic***: `onMutate` escribe el nuevo orden en la *cache* **antes** de llamar a la API (la lista se mueve al soltar), guarda el *state* anterior y, si la API falla, `onError` lo restaura. `onSettled` vuelve a pedir la lista en cualquier caso, para quedar alineados con el servidor.
- **`cancelQueries` primero**: si había una recarga (*refetch*) de la lista en vuelo, su *response* (con el orden viejo) pisaría el cambio *optimistic*.
- **`[cdkDropListDisabled]`** para quien no es administrador del hogar: puede ver el orden, no cambiarlo.
- **Dos *services***: `CategoriasApi` (crear y reordenar, de esta *feature*) y `HogaresApi` para la lista, el catálogo que comparten varias *features* (§6). La clave `claves.categorias(h)` es la misma en todas: reordenar aquí refresca el selector del formulario de movimientos.

## 10. Arrancarlo

```bash
# terminal 1 (backend): la infraestructura (módulo 71), datos de ejemplo (módulo 72 §7), API + WebSocket
docker compose up -d
cd backend && uv run python manage.py seed && uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
# terminal 2
cd frontend && npx ng serve --host 0.0.0.0   # http://localhost:4200 (con el proxy hacia :8000)
```

Entra con el usuario que crea `seed` (módulo 72 §7): `demo@example.com` / `demo12345-demo`.

```bash
npx ng build
# Initial total ≈ 778 kB (≈ 204 kB transferidos), por debajo del budget de 800 kB · Chart.js (≈ 204 kB, ~60 kB transferidos) y cada pantalla, en su propio chunk lazy
```

> 🔎 **Comprobado con Playwright** contra el *backend* real (el entorno E2E del módulo 82): login, *dashboard*, lista de movimientos, alta de un movimiento desde el diálogo, categorías y el resto de pantallas sin un solo error en la consola. Las capturas de este módulo salen de esa ejecución.

Y las fronteras del apartado "Arquitectura del *frontend*":

```console
$ npm run lint

Linting "gastos"...

All files pass linting.
```

**Contraprueba**: una regla que nunca has visto fallar no sabes si funciona. Tres *imports* prohibidos a propósito (categorías usando el *service* de movimientos; el *component* de filtros con `HttpClient` y con el *service* de su *feature*):

```diff
diff --git a/src/app/features/categorias/pages/categorias/categorias.ts b/src/app/features/categorias/pages/categorias/categorias.ts
--- a/src/app/features/categorias/pages/categorias/categorias.ts
+++ b/src/app/features/categorias/pages/categorias/categorias.ts
@@ -24,6 +24,7 @@ import { Avisos } from '../../../../core/http/avisos';
 import { erroresDelServidor } from '../../../../core/http/errores-formulario';
 import { claves, opcionesCategorias } from '../../../../core/hogar/consultas';
 import { HogaresApi } from '../../../../core/hogar/hogares-api';
+import { MovimientosApi } from '../../../movimientos/services/movimientos-api';
 import { CategoriasApi } from '../../services/categorias-api';
 
 @Component({
@@ -49,6 +50,7 @@ export default class Categorias {
   protected readonly store = inject(HogarStore);
   private readonly hogaresApi = inject(HogaresApi);
   private readonly api = inject(CategoriasApi);
+  private readonly movimientos = inject(MovimientosApi);
   private readonly queryClient = inject(QueryClient);
   private readonly avisos = inject(Avisos);
   private readonly hogarId = computed(() => this.store.activoId()!);
diff --git a/src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts b/src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts
--- a/src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts
+++ b/src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts
@@ -1,3 +1,4 @@
+import { HttpClient } from '@angular/common/http';
 import { Component, DestroyRef, inject, input, output } from '@angular/core';
 import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
 import { MatButtonToggleModule } from '@angular/material/button-toggle';
@@ -10,6 +11,7 @@ import { debounceTime, distinctUntilChanged, Subject } from 'rxjs';
 
 import { RETARDO_BUSQUEDA_MS } from '../../../../shared/utils/flujos';
 import { Categoria, ConsultaMovimientos } from '../../interfaces/movimientos.models';
+import { MovimientosApi } from '../../services/movimientos-api';
 
 /** Presentacional: recibe los filtros (de la URL) y emite los cambios. No sabe nada del router. */
 @Component({
@@ -28,6 +30,8 @@ export class FiltrosMovimientos {
   readonly valor = input.required<ConsultaMovimientos>();
   readonly categorias = input<Categoria[]>([]);
   readonly cambio = output<Partial<ConsultaMovimientos>>();
+  private readonly http = inject(HttpClient);
+  private readonly api = inject(MovimientosApi);
 
   /** Teclear no lanza una petición por letra: se espera a que el usuario pare 300 ms (RxJS, módulo 46). */
   protected readonly busqueda = new Subject<string>();
```

```console
$ npm run lint
Linting "gastos"...

…/frontend/src/app/features/categorias/pages/categorias/categorias.ts
  27:32  error  page «categorias» no puede importar service «movimientos» (reglas de dependencia del módulo 80)  boundaries/dependencies

…/frontend/src/app/features/movimientos/components/filtros-movimientos/filtros-movimientos.ts
   1:1   error  '@angular/common/http' import is restricted from being used. HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature  no-restricted-imports
  14:32  error  component «movimientos» no puede importar service «movimientos» (reglas de dependencia del módulo 80)                                                       boundaries/dependencies

✖ 3 problems (3 errors, 0 warnings)

Lint errors found in the listed files.
$ echo $?
1
```

Cada error dice qué capa ha importado qué (`page «categorias»` → `service «movimientos»`) y la regla que lo prohíbe. Con un `1` de salida, el paso "fronteras" de la CI (módulo 82) para el *pull request*. Deshaz los cambios (`git checkout -- src/app/features`) y vuelve a estar en verde.

---

## ✅ Resultado de la fase

La base de la app: una arquitectura por *features* con las fronteras en el *linter* (`npm run lint`, también en la CI), *session* segura con *refresh* transparente, hogares, movimientos con miles de filas fluidas y filtros en la URL, *forms* con *validation* de cliente y servidor, categorías reordenables, y una arquitectura donde cada dato vive en su sitio (*server state* en la *query cache*, *client state* en *signals*, *navigation state* en la URL).

## 🏋️ Ejercicio

1. **Editar en línea (*inline edit*) la categoría** desde la lista de movimientos (un menú con las categorías en cada fila) con *optimistic update* sobre las páginas de `injectInfiniteQuery` (`setQueryData` con `pages.map`).
2. **Exportar CSV** con el *endpoint* del módulo 73 y la función `guardarArchivo` del módulo 81.
3. **Recordar el último hogar** en `localStorage` y, en `/hogares`, saltar a él si sigue existiendo.
4. ***Keyboard shortcuts***: `n` abre "Nuevo movimiento" y `/` lleva el *focus* a la búsqueda (sin interferir cuando el *focus* está en un campo de texto).

<details>
<summary>Solución</summary>

> 💡 Dos detalles de la fase en los que se apoyan estos ejercicios:
>
> 1. **Los campos que pueden ser `null` lo dicen en el *schema*.** `categoria_nombre` (y los demás `CharField(source=…, default=None)`) devuelven `null` sin categoría; por eso los *serializers* de los módulos 73, 75 y 79 los declaran con `allow_null=True`. Sin eso, el *schema* diría `string` y TypeScript no dejaría asignarles `null` en la *optimistic update*. El *template* lo trata con `@if (m.categoria_nombre)`.
> 2. **"Mis hogares" con un solo hogar.** Con un único hogar, la lista salta directamente a él; el enlace del menú lleva `?elegir=1` para que la lista no salte y se pueda llegar al formulario para crear el segundo.

**1. Categoría *inline*, *optimistic*.** Una *pure function* que devuelve las páginas con una fila cambiada. Es *immutable*, porque TanStack Query detecta los cambios por referencia, y así es fácil de probar:

```typescript
// features/movimientos/services/consultas.ts
import { Categoria, Movimiento } from '../../../core/api/tipos';
import { PaginasMovimientos } from '../interfaces/movimientos.models';

/**
 * Copia de las páginas con la categoría de UN movimiento cambiada (inmutable: TanStack compara referencias).
 * Para la actualización optimista de la lista (módulo 80): la fila cambia antes de que responda la API.
 */
export function conCategoria(
  datos: PaginasMovimientos | undefined,
  id: number,
  categoria: Categoria | null,
): PaginasMovimientos | undefined {
  if (!datos) return datos;
  return {
    ...datos,
    pages: datos.pages.map((pagina) => ({
      ...pagina,
      results: pagina.results.map((m) =>
        m.id === id
          ? {
              ...m,
              categoria: categoria?.id ?? null,
              categoria_nombre: categoria?.nombre ?? null,
              categoria_color: categoria?.color ?? null,
            }
          : m,
      ),
    })),
  };
}

/** Copia de las páginas con UN movimiento sustituido por el que devuelve la API (con su versión nueva). */
export function conMovimiento(
  datos: PaginasMovimientos | undefined,
  movimiento: Movimiento,
): PaginasMovimientos | undefined {
  if (!datos) return datos;
  return {
    ...datos,
    pages: datos.pages.map((pagina) => ({
      ...pagina,
      results: pagina.results.map((m) => (m.id === movimiento.id ? movimiento : m)),
    })),
  };
}
```

```typescript
// features/movimientos/services/movimientos-api.ts
  cambiarCategoria(hogarId: number, id: number, categoria: number | null, version: number) {
    return this.http.patch<Movimiento>(
      `${this.base(hogarId)}/movimientos/${id}/`,
      { categoria },
      { headers: siVersion(version) },
    );
  }
```

La *mutation* sigue el *pattern* de la documentación de TanStack Query. `onMutate` cancela, guarda una foto (*snapshot*) y aplica el cambio; `onError` restaura la foto; `onSettled` revalida:

```typescript
// features/movimientos/pages/movimientos/movimientos.ts
  /**
   * Cambio de categoría optimista: la fila cambia YA en todas las páginas cargadas y, si la API falla,
   * vuelve a como estaba. Al final se revalida igualmente (con un filtro por categoría, la fila puede sobrar).
   */
  protected readonly cambiarCategoria = injectMutation(() => ({
    mutationFn: ({ m, categoria }: { m: Movimiento; categoria: Categoria | null }) =>
      lastValueFrom(
        this.api.cambiarCategoria(this.hogarId(), m.id, categoria?.id ?? null, m.version),
      ),
    onMutate: async ({ m, categoria }) => {
      const clave = claves.movimientos(this.hogarId());
      await this.queryClient.cancelQueries({ queryKey: clave }); // que una carga en vuelo no lo pise
      const antes = this.queryClient.getQueriesData<PaginasMovimientos>({ queryKey: clave });
      this.queryClient.setQueriesData<PaginasMovimientos>({ queryKey: clave }, (datos) =>
        conCategoria(datos, m.id, categoria),
      );
      return { antes };
    },
    // la fila, con la versión nueva: un segundo cambio antes de recargar la lista no da 412
    onSuccess: (movimiento) =>
      this.queryClient.setQueriesData<PaginasMovimientos>(
        { queryKey: claves.movimientos(this.hogarId()) },
        (datos) => conMovimiento(datos, movimiento),
      ),
    onError: (e, _vars, contexto) => {
      contexto?.antes.forEach(([clave, datos]) => this.queryClient.setQueryData(clave, datos));
      this.avisos.error(
        e instanceof ErrorApi && e.status === 412
          ? 'Otra persona ha cambiado este movimiento: la lista se ha actualizado'
          : 'No se ha podido cambiar la categoría',
      );
    },
    onSettled: () =>
      this.queryClient.invalidateQueries({ queryKey: claves.movimientos(this.hogarId()) }),
  }));
```

`setQueriesData` (en plural) con la clave **parcial** `['hogar', h, 'movimientos']` actualiza todas las listas cargadas, porque cada combinación de filtros es una entrada de *cache* distinta. El `PATCH` lleva la `version` de la fila (`If-Match`): si otra persona ha cambiado ese movimiento desde que se cargó la lista, la API responde 412, la fila vuelve a como estaba, el aviso lo explica y `onSettled` trae la versión actual. `onSuccess` pone en la fila lo que devuelve la API (`conMovimiento`), con su versión nueva: sin eso, un segundo cambio de categoría antes de que termine la recarga llevaría la versión vieja y recibiría un 412 que nadie ha provocado. En la fila, un botón con el color y el nombre abre un `mat-menu`. Es un botón **hermano** (*sibling*) del que abre el *form* (con `relative z-10` para quedar por encima de su `::before` estirado), no un botón dentro de otro, que axe marca como `nested-interactive` (módulo 82):

```html
<!-- features/movimientos/pages/movimientos/movimientos.html -->
          @if (store.puedeEditar()) {
            <!-- editar en línea: un menú con las categorías, sin abrir el formulario (módulo 80) -->
            <button
              type="button"
              class="relative z-10 flex items-center gap-1 rounded px-1 hover:bg-superficie-alta"
              [matMenuTriggerFor]="menuCategorias"
              [matMenuTriggerData]="{ m }"
              [attr.aria-label]="
                'Categoría: ' + (m.categoria_nombre ?? 'sin categoría') + '. Cambiar'
              "
            >
              <span
                class="inline-block size-2 rounded-full"
                [style.background]="m.categoria_color ?? '#9e9e9e'"
              ></span>
              {{ m.categoria_nombre ?? 'Sin categoría' }}
            </button>
            ·
          } @else if (m.categoria_nombre) {
            <span
              class="inline-block size-2 rounded-full"
              [style.background]="m.categoria_color"
            ></span>
            {{ m.categoria_nombre }} ·
          }
          {{ m.cuenta_nombre }}
```

```html
<mat-menu #menuCategorias="matMenu">
  <ng-template matMenuContent let-m="m">
    @for (c of categorias.data() ?? []; track c.id) {
      <button mat-menu-item (click)="cambiarCategoria.mutate({ m, categoria: c })">
        <span class="mr-2 inline-block size-2 rounded-full" [style.background]="c.color"></span
        >{{ c.padre ? '· ' : '' }}{{ c.nombre }}
      </button>
    }
    <button mat-menu-item (click)="cambiarCategoria.mutate({ m, categoria: null })">
      Sin categoría
    </button>
  </ng-template>
</mat-menu>
```

El test E2E retrasa el `PATCH` 1,5 s con `page.route` y comprueba que la fila cambia **en menos de 500 ms**. Después hace que la API devuelva 500 y comprueba que la fila vuelve a su valor y aparece el aviso.

**2. Exportar CSV**, con los **mismos filtros** que la lista. Los parámetros salen a un método privado que comparten `pagina()` y la exportación; `archivoDe` (`core/http/archivos.ts`, módulo 81) saca el nombre de `Content-Disposition`, así que la *page* recibe un `Archivo` y no sabe nada de HTTP:

```typescript
  /** Los filtros de la pantalla → los parámetros de la API (los mismos para listar y para exportar). */
  private params(filtros: ConsultaMovimientos) {
    let params = new HttpParams();
    if (filtros.q) params = params.set('search', filtros.q);
    if (filtros.desde) params = params.set('fecha_after', filtros.desde);
    if (filtros.hasta) params = params.set('fecha_before', filtros.hasta);
    if (filtros.categoria) params = params.set('categoria', filtros.categoria);
    if (filtros.tipo) params = params.set('tipo', filtros.tipo);
    if (filtros.pendientes) params = params.set('revisado', false);
    return params;
  }

  /** Primera página (con filtros) o la siguiente (la URL `next` ya lleva el cursor y los filtros). */
  pagina(hogarId: number, filtros: ConsultaMovimientos, siguiente: string | null) {
    if (siguiente) return this.http.get<PaginaCursor<Movimiento>>(rutaRelativa(siguiente));
    return this.http.get<PaginaCursor<Movimiento>>(`${this.base(hogarId)}/movimientos/`, {
      params: this.params(filtros),
    });
  }

  /** Lo que se ve en pantalla (con sus filtros), en CSV, con el nombre que manda Content-Disposition. */
  exportarCsv(hogarId: number, filtros: ConsultaMovimientos) {
    return this.http
      .get(`${this.base(hogarId)}/movimientos/exportar/`, {
        params: this.params(filtros),
        responseType: 'blob',
        observe: 'response',
      })
      .pipe(map((r) => archivoDe(r, 'movimientos.csv')));
  }
```

En la *page*, una *signal* para no lanzar dos descargas a la vez (y `import { map } from 'rxjs'` en el servicio):

```html
<button mat-stroked-button (click)="exportar()" [disabled]="exportando()">
  <mat-icon>download</mat-icon> CSV
</button>
```

```typescript
  protected readonly exportando = signal(false);

  protected async exportar() {
    this.exportando.set(true);
    try {
      guardarArchivo(await firstValueFrom(this.api.exportarCsv(this.hogarId(), this.filtros())));
    } finally {
      this.exportando.set(false);
    }
  }
```

El E2E captura la descarga (`page.waitForEvent('download')`), comprueba el nombre que manda el servidor (`movimientos-1.csv`) y que, con `?q=mercadona`, todas las filas son de Mercadona. Un detalle del test: el módulo `csv` de Python termina las líneas en `\r\n`.

**3. Recordar el último hogar.** En el *store*, con `localStorage` siempre dentro de `try` (en modo privado o con el *storage* bloqueado lanza *exceptions*):

```typescript
// core/hogar/hogar-store.ts
const CLAVE_ULTIMO = 'gastos.ultimoHogar';

/** localStorage puede no existir o lanzar (modo privado, cookies bloqueadas): nunca debe romper la app. */
const recuerdo = {
  leer: () => {
    try {
      return Number(localStorage.getItem(CLAVE_ULTIMO)) || null;
    } catch {
      return null;
    }
  },
  guardar: (id: number | null) => {
    try {
      if (id === null) localStorage.removeItem(CLAVE_ULTIMO);
      else localStorage.setItem(CLAVE_ULTIMO, String(id));
    } catch {
      /* sin almacenamiento: simplemente no se recuerda */
    }
  },
};

// en withMethods:
    seleccionar(activoId: number) {
      patchState(store, { activoId });
      recuerdo.guardar(activoId); // módulo 80: al volver a /hogares se salta a él
    },
    /** El último hogar visitado, si sigue siendo mío (pudieron echarme o borrarlo desde otro dispositivo). */
    ultimo(): number | null {
      const id = recuerdo.leer();
      return id && store.hogares().some((h) => h.id === id) ? id : null;
    },
    reiniciar() {
      patchState(store, { hogares: [], activoId: null, cargado: false });
      recuerdo.guardar(null); // al cerrar sesión: el siguiente usuario de este navegador no hereda nada
    },
```

```typescript
// features/hogares/pages/lista-hogares/lista-hogares.ts
  async ngOnInit() {
    await this.store.cargar();
    if (this.elegir()) return;
    const hogares = this.store.hogares();
    const destino = this.store.ultimo() ?? (hogares.length === 1 ? hogares[0].id : null);
    if (destino) this.router.navigate([RUTA_HOGARES, destino], { replaceUrl: true }); // atajo
  }
```

Lo que se guarda es solo el **id**, no el hogar. Los datos siguen viniendo de la API, y se comprueba que el usuario aún pertenece a ese hogar.

**4. *Keyboard shortcuts*.**

```ts
// shared/utils/atajos.ts
/**
 * ¿El foco está en algo donde se escribe? Entonces "n" o "/" son letras, no atajos.
 * Incluye los campos de Material (son <input>/<textarea> por dentro) y los contenteditable.
 */
export function esCampoDeTexto(destino: EventTarget | null): boolean {
  if (!(destino instanceof HTMLElement)) return false;
  // isContentEditable no existe en jsdom (los tests unitarios): el atributo, por si acaso
  if (
    destino.isContentEditable ||
    destino.closest('[contenteditable=""], [contenteditable="true"]')
  )
    return true;
  if (destino instanceof HTMLTextAreaElement || destino instanceof HTMLSelectElement) return true;
  if (destino instanceof HTMLInputElement) {
    // casillas, radios y botones no reciben texto: ahí los atajos sí valen
    return !['checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'color', 'file'].includes(
      destino.type,
    );
  }
  return destino.getAttribute('role') === 'combobox' || destino.getAttribute('role') === 'textbox';
}
```

```typescript
@Component({
  selector: 'app-movimientos',
  host: { '(document:keydown)': 'atajo($event)' },  // se quita solo al salir de la pantalla
  ...
})
export default class Movimientos {
  private readonly filtrosRef = viewChild.required<FiltrosMovimientos>('filtrosRef');

  /** "n": nuevo movimiento · "/": a la búsqueda. Nunca mientras se escribe ni con un diálogo abierto. */
  protected atajo(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (esCampoDeTexto(e.target) || this.dialog.openDialogs.length) return;
    if (e.key === 'n' && this.store.puedeEditar()) {
      e.preventDefault();
      this.abrirFormulario();
    } else if (e.key === '/') {
      e.preventDefault(); // en Firefox, "/" abre la búsqueda rápida de la página
      this.filtrosRef().enfocarBusqueda();
    }
  }
}
```

`FiltrosMovimientos` expone `enfocarBusqueda()` (un `viewChild` sobre su `<input #busquedaInput>`): el *parent* pide el *focus* sin tocar el DOM del *child*. El botón "Nuevo" anuncia su *shortcut* con `aria-keyshortcuts="n"` para los *screen readers*.

> ♿ Los *shortcuts* de una sola letra pueden molestar a quien usa control por voz (WCAG 2.1.4). Si se publican, conviene poder desactivarlos en las preferencias.

*Unit tests* (`features/movimientos/ejercicios-80.spec.ts`). `isContentEditable` no existe en jsdom, por eso `esCampoDeTexto` mira también el atributo:

```ts
// features/movimientos/ejercicios-80.spec.ts
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { Categoria, Hogar, Movimiento } from '../../core/api/tipos';
import { HogarStore } from '../../core/hogar/hogar-store';
import { esCampoDeTexto } from '../../shared/utils/atajos';
import { PaginasMovimientos } from './interfaces/movimientos.models';
import { conCategoria } from './services/consultas';

const mov = (id: number, categoria: number | null = null) =>
  ({
    id,
    concepto: `M${id}`,
    categoria,
    categoria_nombre: null,
    categoria_color: null,
  }) as Movimiento;

describe('Ejercicio 1: actualización optimista sobre las páginas', () => {
  const datos: PaginasMovimientos = {
    pages: [
      { results: [mov(1), mov(2)], next: 'x', previous: null },
      { results: [mov(3)], next: null, previous: 'x' },
    ],
    pageParams: [null, 'x'],
  };
  const ocio = { id: 9, nombre: 'Ocio', color: '#8e24aa' } as Categoria;

  it('cambia solo esa fila, en la página que sea, sin mutar el original', () => {
    const nuevo = conCategoria(datos, 3, ocio)!;
    expect(nuevo.pages[1].results[0]).toMatchObject({
      categoria: 9,
      categoria_nombre: 'Ocio',
      categoria_color: '#8e24aa',
    });
    expect(nuevo.pages[0]).toEqual(datos.pages[0]); // mismas filas…
    expect(nuevo).not.toBe(datos); // …pero objetos nuevos: TanStack detecta el cambio por referencia
    expect(datos.pages[1].results[0].categoria).toBeNull(); // el original, intacto (para deshacer)
    expect(nuevo.pageParams).toBe(datos.pageParams);
  });

  it('quitar la categoría y una caché vacía', () => {
    const con = conCategoria(datos, 1, ocio);
    expect(conCategoria(con, 1, null)!.pages[0].results[0]).toMatchObject({
      categoria: null,
      categoria_nombre: null,
    });
    expect(conCategoria(undefined, 1, ocio)).toBeUndefined();
  });
});

describe('Ejercicio 3: recordar el último hogar', () => {
  const hogares = [{ id: 3 }, { id: 7 }] as Hogar[];
  let store: InstanceType<typeof HogarStore>;

  beforeEach(async () => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    store = TestBed.inject(HogarStore);
    const cargando = store.cargar();
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.url === '/api/v1/hogares/')
      .flush({ count: 2, next: null, previous: null, results: hogares });
    await cargando;
  });

  it('recuerda el que se selecciona y lo olvida al cerrar sesión', () => {
    expect(store.ultimo()).toBeNull();
    store.seleccionar(7);
    expect(store.ultimo()).toBe(7);
    store.reiniciar();
    expect(localStorage.getItem('gastos.ultimoHogar')).toBeNull();
  });

  it('ignora un hogar que ya no es mío', () => {
    localStorage.setItem('gastos.ultimoHogar', '99');
    expect(store.ultimo()).toBeNull();
  });

  it('sin localStorage (modo privado) no rompe', () => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = () => {
      throw new DOMException('QuotaExceededError');
    };
    try {
      expect(() => store.seleccionar(3)).not.toThrow();
    } finally {
      Storage.prototype.setItem = original;
    }
  });
});

describe('Ejercicio 4: cuándo NO es un atajo', () => {
  const el = (html: string) => {
    const div = document.createElement('div');
    div.innerHTML = html;
    return div.firstElementChild;
  };

  it.each([
    ['<input type="text">', true],
    ['<input type="search">', true],
    ['<input>', true],
    ['<textarea></textarea>', true],
    ['<select></select>', true],
    ['<div contenteditable="true"></div>', true],
    ['<div role="combobox"></div>', true],
    ['<input type="checkbox">', false],
    ['<button>Nuevo</button>', false],
    ['<div tabindex="0" role="button"></div>', false],
  ])('%s → %s', (html, esperado) => {
    const nodo = el(html)!;
    document.body.append(nodo); // isContentEditable solo funciona en el documento
    expect(esCampoDeTexto(nodo)).toBe(esperado);
    nodo.remove();
  });

  it('el documento (sin foco en nada) sí admite atajos', () => {
    expect(esCampoDeTexto(document.body)).toBe(false);
    expect(esCampoDeTexto(null)).toBe(false);
  });
});
```

Y *end-to-end* (`e2e/ejercicios-80.spec.ts`), contra el *backend* real:

```ts
// e2e/ejercicios-80.spec.ts
import { readFile } from 'node:fs/promises';

import { expect, test } from '@playwright/test';

import { DEMO, entrar, vigilarConsola } from './ayuda';

test.describe('Módulo 80: ejercicios', () => {
  test('cambiar la categoría en línea, optimista y con vuelta atrás si falla', async ({ page }) => {
    await entrar(page); // (sin vigilarConsola: el 500 provocado al final escribe un error en la consola)
    await page.goto('/hogares/1/movimientos');
    const fila = page.locator('[data-fila]').first(); // la primera fila de la lista
    const chip = fila.getByRole('button', { name: /^Categoría:/ });
    await expect(chip).toBeVisible();

    // La API tarda 1,5 s: la fila tiene que cambiar ANTES de que responda
    let soltar!: () => void;
    const respondida = new Promise<void>((r) => (soltar = r));
    await page.route('**/api/v1/hogares/1/movimientos/*/', async (ruta) => {
      if (ruta.request().method() !== 'PATCH') return ruta.fallback();
      await new Promise((r) => setTimeout(r, 1500));
      await ruta.fallback();
      soltar();
    });
    await chip.click();
    await page.getByRole('menuitem', { name: 'Educación' }).click();
    await expect(chip).toHaveAccessibleName(/Educación/, { timeout: 500 }); // optimista: sin esperar
    await respondida;
    await expect(chip).toHaveAccessibleName(/Educación/); // y se queda tras revalidar
    await page.unroute('**/api/v1/hogares/1/movimientos/*/');

    // Si la API falla, la fila vuelve a como estaba y se avisa
    await page.route('**/api/v1/hogares/1/movimientos/*/', (ruta) =>
      ruta.request().method() === 'PATCH'
        ? ruta.fulfill({ status: 500, body: '{}' })
        : ruta.fallback(),
    );
    await chip.click();
    await page.getByRole('menuitem', { name: 'Ropa' }).click();
    await expect(page.getByText('No se ha podido cambiar la categoría')).toBeVisible();
    await expect(chip).toHaveAccessibleName(/Educación/);
  });

  test('exportar a CSV lo que se ve, con sus filtros', async ({ page }) => {
    const sinErrores = vigilarConsola(page);
    await entrar(page);
    await page.goto('/hogares/1/movimientos?q=mercadona');
    const descarga = page.waitForEvent('download');
    await page.getByRole('button', { name: 'CSV' }).click();
    const archivo = await descarga;
    expect(archivo.suggestedFilename()).toBe('movimientos-1.csv'); // el de Content-Disposition
    const lineas = (await readFile(await archivo.path(), 'utf-8')).trim().split(/\r?\n/); // csv de Python: \r\n
    expect(lineas[0]).toBe('fecha;concepto;importe;cuenta;categoría;etiquetas');
    expect(lineas.length).toBeGreaterThan(1);
    expect(lineas.slice(1).every((l) => /mercadona/i.test(l))).toBe(true); // solo lo filtrado
    sinErrores();
  });

  test('atajos: "n" y "/" fuera de los campos; dentro son letras', async ({ page }) => {
    await entrar(page);
    await page.goto('/hogares/1/movimientos');
    await page.getByRole('heading', { name: 'Movimientos' }).click(); // foco fuera de los campos
    await page.keyboard.press('n');
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toBeHidden();

    await page.keyboard.press('/');
    const buscar = page.getByRole('searchbox', { name: 'Buscar' });
    await expect(buscar).toBeFocused();
    await page.keyboard.type('nómina');
    await expect(buscar).toHaveValue('nómina'); // la "n" y la "/" se escriben: no abren nada
    await expect(page.getByRole('dialog')).toBeHidden();
  });

  test('recordar el último hogar', async ({ page, request }) => {
    await entrar(page);
    // un segundo hogar: con dos, /hogares ya no salta solo
    await page.goto('/hogares?elegir=1');
    await page.getByLabel('Nuevo hogar').fill('Casa de la playa');
    await page.getByRole('button', { name: 'Crear' }).click();
    await expect(page).toHaveURL(/\/hogares\/(\d+)/);
    await expect(page.getByRole('heading', { name: /./ }).first()).toBeVisible();
    const nuevo = Number(page.url().match(/\/hogares\/(\d+)/)![1]);

    // Cada page.goto recarga la app y renueva la sesión con la cookie de refresh, que ROTA (módulo 35).
    // Esperar a que la página termine antes de la siguiente: si no, la recarga aborta la respuesta con
    // la cookie nueva, la vieja ya está en la lista negra… y se acaba en el login.
    await page.goto('/hogares/1/movimientos'); // el último visitado es el 1
    await expect(page.getByRole('heading', { name: 'Movimientos' })).toBeVisible();
    await page.goto('/hogares');
    await expect(page).toHaveURL(/\/hogares\/1\b/); // salta al recordado
    await expect(page.getByRole('heading').first()).toBeVisible();
    await page.goto('/hogares?elegir=1');
    await expect(page.getByRole('link', { name: /Casa de la playa/ })).toBeVisible(); // la lista, a demanda

    // limpieza: los demás tests esperan un solo hogar
    const { access } = await (await request.post('/api/v1/auth/login/', { data: DEMO })).json();
    const r = await request.delete(`/api/v1/hogares/${nuevo}/`, {
      headers: { Authorization: `Bearer ${access}` },
    });
    expect(r.status()).toBe(204);
  });
});
```

Con el código del *commit* `80 ejercicios` (los módulos 81 y 82 añaden más tests, y el recuento crece):

```console
$ npx ng test --watch=false
Tests  44 passed (44)
$ npx playwright test
12 passed
```

> 💡 Una lección del E2E de "recordar": cada `page.goto` **recarga** la app y renueva la *session* con la cookie de *refresh*, que rota (módulo 35). Si se encadenan dos `goto` sin esperar a que la página termine, la recarga corta la *response* que traía la cookie nueva, la vieja ya está en la *blacklist*… y el test acaba en el login. Por eso cada `goto` espera a ver un encabezado.

</details>

## 🎤 Preguntas de entrevista

1. ¿Qué diferencia hay entre *server state* y *client state*? ¿Dónde guardas cada uno?
2. ¿Por qué generar los tipos de TypeScript a partir del *OpenAPI schema*?
3. ¿Cómo se combinan `injectInfiniteQuery`, la *cursor pagination* y el *virtual scroll*?
4. ¿Qué es una *optimistic update* y qué tres pasos necesita para ser segura?
5. ¿Por qué `canMatch` y no `canActivate` para la zona privada?

Y tres sobre la arquitectura del *frontend*, con una respuesta para decirla en inglés:

<details>
<summary>6. "How do you organize a large Angular application?"</summary>

> *By feature, not by type. Each feature folder has the same layers: pages (one smart component per route), presentational components, services for data access, and interfaces for its models. Things that exist once in the app, like authentication, interceptors or the layout, live in core; reusable pieces with no domain knowledge live in shared. Features are lazy loaded, and the allowed dependencies between those folders are enforced by ESLint in CI.*

Lo que buscan: que sepas justificar la estructura (cambios locales, *lazy loading*, dependencias visibles) y que no se quede en un dibujo: alguien la comprueba. Si el proyecto crece a varias apps, el siguiente paso es Nx con librerías `feature`/`ui`/`data-access`/`util`.
</details>

<details>
<summary>7. "What is the difference between smart and presentational components?"</summary>

> *A smart component, usually the page, knows where data comes from: it injects services and stores, coordinates and handles navigation. A presentational component only receives data through inputs and emits events through outputs; it doesn't inject data services or HttpClient. That makes it easy to test, reuse and reason about. Dialogs follow the same idea: they receive their data and the action to run, and the page does the saving.*

En Gastos: `Movimientos` (*smart*) y `FiltrosMovimientos` o el diálogo `FormularioMovimiento` (*presentational*: el diálogo recibe `guardar` de la *page*).
</details>

<details>
<summary>8. "How do you prevent one feature from importing another feature's internals?"</summary>

> *I make the rule executable. With eslint-plugin-boundaries every folder is an element type (page, component, service…) and the config lists the only allowed dependencies, with "disallow" as the default; a cross-feature import or HttpClient in a component fails `npm run lint`, which runs in CI on every pull request. If two features need the same thing, it moves to shared if it's generic, or to core if it's a singleton with state or an API. In an Nx monorepo I'd use tags and enforce-module-boundaries for the same purpose.*

La clave es la última frase de la regla: lo que se comparte **sube** (a `shared/` o `core/`), nunca se importa de lado. Y la contraprueba: has visto fallar la regla (§10).
</details>
