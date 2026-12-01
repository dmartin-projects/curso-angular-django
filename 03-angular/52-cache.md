# 52 · *Cache* en Angular

> **Objetivo:** evitar *requests* repetidas y que la app se sienta instantánea sin mostrar datos incorrectos: niveles de *cache* (navegador, HTTP, *service*, *component*), compartir *requests* en curso (*deduplication*), *cache* en *services* con signals y caducidad (*TTL*), un *interceptor* de *cache* con TTL e invalidación (*cache invalidation*), *stale-while-revalidate*, y **TanStack Query** para cuando el *server state* cacheado se vuelve complejo.
>
> **Documentación oficial:** [HTTP: interceptors (caching)](https://angular.dev/guide/http/interceptors) · [HttpContext](https://angular.dev/api/common/http/HttpContext) · [TanStack Query para Angular](https://tanstack.com/query/latest/docs/framework/angular/overview) · [MDN: caché HTTP](https://developer.mozilla.org/es/docs/Web/HTTP/Caching)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *caching*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Los géneros de la biblioteca (Novela, Poesía, Ensayo…) casi nunca cambian, pero los usan el filtro del catálogo, el alta de libro y la administración. Abre DevTools → *Network* y navega un rato:

1. **La misma *request*, una y otra vez.** Catálogo → admin → catálogo: tres `GET /generos/` con la misma *response*.
2. **Dos *components* a la vez, dos *requests*.** El filtro y el formulario piden los géneros en el mismo instante.
3. **Pantallas en blanco.** Vuelves al libro que viste hace diez segundos y te sale otra vez el *spinner*.

La tentación es guardar la *response* "para siempre". Y entonces aparecen los problemas de verdad:

4. **Datos viejos.** Creas el género "Ensayo" y no aparece en el filtro: el usuario piensa que no se guardó.
5. **Datos de otro.** Cierras sesión, entra otra persona en el mismo navegador… y ve tus datos cacheados.
6. **Memoria sin fin.** Una *cache* sin límite crece con cada URL distinta: un *memory leak* (módulo 48).

Este módulo separa tres ideas que se suelen mezclar: **deduplicar** (no repetir una *request* que ya está en curso: `share`), **cachear** (guardar la *response* un tiempo: el *TTL*) e **invalidar** (tirar lo guardado cuando sabes que ha cambiado). Y añade dos técnicas para que la app *parezca* instantánea sin mentir: ***stale-while-revalidate*** y **TanStack Query**, que lo hace todo por ti.

### La idea en una imagen: deduplicar, cachear, invalidar

![Las mismas cuatro lecturas con cinco estrategias de caché](img/52-estrategias.svg)

- **`share()` deduplica**: A y B, que llegan a la vez, comparten una *request*. Pero C, que llega después, vuelve a ir a la red. No es una *cache*.
- **`shareReplay(1)` cachea para siempre**: una vez completada la *request*, todos reciben la *response* guardada… también D, después del POST. Es una *cache* sin caducidad ni invalidación (§2).
- **Un *TTL* no basta**: si el dato cambia antes de caducar, sirves datos viejos. **Lo difícil no es guardar, es saber cuándo invalidar** (§1).
- ***Stale-while-revalidate*** pinta lo que tiene al instante y, a la vez, pide la versión nueva: la pantalla nunca sale en blanco y se corrige sola en unos milisegundos (§5).

Piensa en la nevera: guardar comida es fácil; lo difícil es tirar lo caducado a tiempo y no comerte el yogur de tu compañero de piso.

La *cache* puede vivir en varias capas. Cada una la controla alguien distinto:

![Capas de caché entre el component y Django](img/52-capas.svg)

| Capa | La controlas con | Úsala para |
|---|---|---|
| *Store* con `httpResource` o TanStack Query | Tu código: `invalidar()`, `staleTime`, `invalidateQueries` | Lo normal: datos del servidor que usa la pantalla |
| `cacheInterceptor` | `HttpContext` (`CACHEAR`) por *request* | Muchas URLs GET de referencia, de forma transversal |
| *Service worker* | `ngsw-config.json` | Que la app arranque *offline* (módulo 61) |
| *Cache* HTTP del navegador | *Headers* del servidor (`Cache-Control`, `ETag`) | Ficheros estáticos y *responses* que Django marca como cacheables (módulo 39) |

### Pruébalo: deduplicar no es cachear, en 40 líneas

Sin Angular: solo RxJS y un "servidor" falso que cuenta las *requests*.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/52-cache/` (la crea el primer comando), fuera de la biblioteca y sin Angular. `npm init -y` le da su propio `package.json`, así que `rxjs` y `tsx` se quedan en su `node_modules/`. Crea ahí `cache.ts` con el código de abajo y ejecútalo con `npx tsx` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/52-cache && cd ~/cursos/labs/52-cache
npm init -y && npm i rxjs@7.8 tsx
# crea cache.ts con el código de abajo
npx tsx cache.ts
```

```ts
// cache.ts
import { defer, delay, firstValueFrom, Observable, of, share, shareReplay, tap } from 'rxjs';

let enServidor = ['Novela']; // la "base de datos"
let requests = 0;
const get = (): Observable<string[]> =>
  defer(() => (requests++, of([...enServidor]).pipe(delay(50)))); // cada subscribe = una request

// caché con TTL e invalidación: lo que hace el cacheInterceptor del §4
let entrada: { valor: string[]; caduca: number } | null = null;
const conTtl = defer(() =>
  entrada && entrada.caduca > Date.now()
    ? of(entrada.valor)
    : get().pipe(tap((valor) => (entrada = { valor, caduca: Date.now() + 60_000 }))),
);

async function probar(nombre: string, generos$: Observable<string[]>, invalidar = () => {}) {
  requests = 0;
  entrada = null;
  await Promise.all([firstValueFrom(generos$), firstValueFrom(generos$)]); // A y B, a la vez
  await firstValueFrom(generos$); // C, un poco después
  enServidor = ['Novela', 'Poesía']; // alguien crea un género (POST)…
  invalidar(); // …y quizá invalidamos
  const d = await firstValueFrom(generos$); // D
  console.log(nombre.padEnd(18), 'requests:', requests, '| D ve:', d.join(', '));
  enServidor = ['Novela'];
}

async function main() {
  await probar('sin caché', get());
  await probar('share()', get().pipe(share()));
  await probar('shareReplay(1)', get().pipe(shareReplay(1)));
  await probar('TTL sin invalidar', conTtl.pipe(share()));
  await probar('TTL + invalidar', conTtl.pipe(share()), () => (entrada = null));
}
main();
```

```text
sin caché          requests: 4 | D ve: Novela, Poesía
share()            requests: 3 | D ve: Novela, Poesía
shareReplay(1)     requests: 1 | D ve: Novela
TTL sin invalidar  requests: 1 | D ve: Novela
TTL + invalidar    requests: 2 | D ve: Novela, Poesía
```

Lo que tienes que ver:

- **Menos *requests* no es mejor si D ve datos viejos.** `shareReplay(1)` y el *TTL* sin invalidar hacen una sola *request*… y esconden el género nuevo. El ganador es "*TTL* + invalidar": dos *requests* y datos correctos.
- `share()` solo junta lo **simultáneo** (A y B). En el módulo 46 lo viste con el WebSocket: es para compartir, no para recordar.
- Juega con ello: cambia `60_000` por `0` (caduca al instante) y "TTL sin invalidar" pasa a hacer 3 *requests* y a ver "Poesía". Un *TTL* corto es otra forma de invalidar: menos ahorro, menos riesgo.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `share()` | Una sola *request* para *subscribers* simultáneos | Dos *components* a la vez, dos *requests* iguales |
| *Store* en un *service* raíz (`httpResource` + `version`) | Los datos sobreviven a la navegación entre pantallas | Cada pantalla vuelve a pedir lo mismo |
| *TTL* (`staleTime`, `caduca`) | Los datos se refrescan solos al cabo de un tiempo | O no cacheas nada, o cacheas para siempre |
| Invalidar tras una escritura | Lo que el usuario acaba de cambiar se ve al momento | "He guardado y no sale": datos viejos |
| Límite de tamaño (LRU) | La *cache* no crece sin fin | *Memory leak* en sesiones largas |
| Limpiar en el *logout* | Lo de un usuario no lo ve el siguiente | Fuga de datos entre usuarios del mismo navegador |
| *Stale-while-revalidate* / `keepPreviousData` | Pinta algo al instante mientras llega lo fresco | *Spinner* en blanco al volver a una pantalla ya vista |
| `queryKey` (TanStack) | Cada combinación de filtros y página es una entrada distinta | La página 2 pisa a la 1, o invalidas de menos |

### Dónde lo verás en Gastos

- **TanStack Query para todo el *server state*** (`app.config.ts`, módulo 80): `staleTime: 30_000`, `retry: 1` y `refetchOnWindowFocus` por defecto.
- **Un árbol de claves por hogar** (`core/hogar/consultas.ts`, módulo 80): `['hogar', id, 'movimientos']`, `['hogar', id, 'categorias']`… Las categorías se consideran frescas 5 minutos (`staleTime`). Invalidar `['hogar', 3]` tira todo lo de ese hogar.
- **Actualización optimista con *rollback*** (`features/categorias/pages/categorias/categorias.ts`, módulo 80): al reordenar categorías, `setQueryData` cambia la *cache* antes de que responda la API; si falla, vuelve al orden anterior.
- **Invalidar desde el servidor y en el *logout*** (`core/tiempo-real/sincronizacion.ts`, módulo 81, y `core/auth/auth-store.ts`): un evento del WebSocket invalida `['hogar', h, recurso]`, y al cerrar sesión se hace `queryClient.clear()`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pones <code>shareReplay({ bufferSize: 1, refCount: true })</code> a una <i>request</i> HTTP pensando que "solo deduplica". ¿Qué pasa con la siguiente suscripción, diez minutos después?</summary>

Recibe la *response* guardada, sin ir a la red: la *request* HTTP **completa**, y `shareReplay` reenvía el último valor para siempre, con o sin `refCount`. Para deduplicar sin cachear, `share()` (§2).
</details>

<details>
<summary>2. El usuario crea una categoría y no aparece en el desplegable hasta que recarga la página. ¿Qué falta?</summary>

Invalidar después de la escritura: `invalidar()` en el *store*, `invalidateQueries` en TanStack, o añadir la categoría a la *cache* a mano (`anadirLocal`, `setQueryData`). Y si hay un `cacheInterceptor` delante, vaciar también su entrada (§3).
</details>

<details>
<summary>3. ¿Qué no cachearías en el navegador?</summary>

Lo que cambia sin que tú lo sepas y debe estar al día (el estado de un ticket en proceso, notificaciones: mejor WebSocket), las *responses* de error, y datos sensibles en almacenamiento persistente (`localStorage`, `IndexedDB`), que sobreviven al *logout* (§7).
</details>

<details>
<summary>4. ¿Qué te da TanStack Query que no tengas con un <i>store</i> y <code>httpResource</code>?</summary>

*Cache* por clave con `staleTime` y recolección de lo no usado, deduplicación, *refetch* al volver a la pestaña o al reconectar, *retries*, paginación con `keepPreviousData`, *mutations* con invalidación y *optimistic updates* con *rollback*. A cambio: una dependencia (experimental en Angular) y más peso en el *bundle* (§6).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: las capas de *cache* (§1), deduplicar con `share`/`shareReplay` (§2), el *store* con *signals* y *TTL* (§3), el `cacheInterceptor` con LRU e invalidación (§4), *stale-while-revalidate* (§5), TanStack Query (§6) y qué no cachear (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Niveles de *cache* y qué resuelve cada uno

| Nivel | Dónde | Qué evita | Control |
|---|---|---|---|
| **Navegador (HTTP)** | *Cache* del navegador, `Cache-Control`/`ETag` (módulo 39) | Volver a descargar lo mismo; con 304, transferir el *body* | El **servidor** decide con *headers* |
| ***Request* en curso** | `share()` | Dos *components* piden lo mismo a la vez → una sola *request* | *Service* |
| ***Service*** | Signals/Map en un *service* raíz | Repetir *requests* al navegar entre pantallas | *Service* (TTL, invalidación) |
| ***Interceptor*** | Un `Map` de *responses* por URL | Igual, de forma transversal para muchas URLs | *Interceptor* + `HttpContext` |
| ***Server state* gestionado** | TanStack Query | Todo lo anterior + *retries*, revalidación al volver a la pestaña, *pagination*, *mutations* con invalidación | Librería |
| ***Service worker*** | *Cache* del SW (módulo 61) | Funcionar sin conexión, arranque instantáneo | Configuración del SW |

> ⚠️ **Lo difícil no es guardar, es saber cuándo invalidar.** Cachea datos que cambian poco o que puedes refrescar sin que el usuario note la diferencia (categorías, géneros, el perfil del usuario, estadísticas). No caches agresivamente lo que el usuario acaba de modificar sin invalidarlo, ni datos sensibles en almacenamiento persistente (*persistent storage*).

## 2. No duplicar *requests* en curso (*deduplication*)

```ts
@Service()
export class CategoriasApi {
  private readonly http = inject(HttpClient);

  // ✅ si tres componentes se suscriben a la vez, una sola petición; la siguiente vuelve a pedir
  readonly categorias$ = this.http.get<Categoria[]>('/api/v1/categorias/').pipe(share());
}
```

`share()` comparte la *request* **en curso** y se reinicia al completar: la siguiente *subscription* vuelve a ir a la red, así que nunca sirve datos viejos.

> ⚠️ **Comprobado con `HttpTestingController`:** `shareReplay` no es lo mismo. Con una *request* HTTP guarda la *response* **para siempre** (hasta recargar la página), **con o sin** `refCount`. `refCount` solo decide qué pasa si todos hacen `unsubscribe` *antes* de que la fuente termine. Una vez completada la *request*, `shareReplay` sigue reenviando la *response* guardada: es una *cache* sin caducidad ni invalidación. Úsalo solo para datos que de verdad no cambian mientras la app está abierta:
>
> ```ts
> readonly paises$ = this.http.get<Pais[]>('/api/v1/paises/').pipe(shareReplay({ bufferSize: 1, refCount: true }));
> ```

## 3. *Cache* en un *service* con signals (lo más común)

Datos de referencia que usa toda la app (categorías del hogar, cuentas bancarias, géneros). El ejemplo es de Gastos (módulo 80): las categorías dependen del hogar activo. En la biblioteca harás lo mismo con los géneros, sin hogar (ejercicio 2):

```ts
@Service()
export class CategoriasStore {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthStore);

  private readonly version = signal(0);                  // subirla fuerza una recarga

  /** Una sola petición compartida por toda la app; se recarga al cambiar de hogar o al invalidar. */
  readonly categorias = httpResource<Categoria[]>(
    () => {
      const hogar = this.auth.hogarActivo();
      this.version();                                    // dependencia: invalidar() recarga
      return hogar ? `/api/v1/hogares/${hogar.id}/categorias/` : undefined;
    },
    { defaultValue: [] },
  );

  // value() LANZA si el resource está en error, también con defaultValue (🔎 comprobado): por eso hasValue()
  readonly lista = computed(() => (this.categorias.hasValue() ? this.categorias.value() : []));
  readonly porId = computed(() => new Map(this.lista().map((c) => [c.id, c])));

  invalidar() {
    this.version.update((v) => v + 1);
  }

  /** Tras crear una categoría: añadirla localmente sin volver a pedir la lista. */
  anadirLocal(c: Categoria) {
    this.categorias.update((lista) => [...lista, c]);
  }
}
```

- Al ser un *service* raíz, el *resource* vive mientras vive la app: navegar entre pantallas no repite la *request*.
- **Invalidación explícita** tras una *mutation* (`invalidar()` o actualización local).
- ⚠️ Si además esa URL pasa por la *cache* HTTP de la sección 4, `invalidar()` debe vaciar también esa entrada (`cache.invalidar(url)`). Si no, la "recarga" la sirve la propia *cache* y no llega a la red. Y si el servidor la cachea (`cache_page` de `/generos/` en el módulo 39), ni siquiera eso basta: para una alta, `anadirLocal()`.
- Al cambiar de hogar (o al hacer *logout*), los datos cambian solos porque el *resource* depende de `hogarActivo()`.

### Con caducidad (*TTL*, *time to live*)

```ts
private cargadoEn = 0;
private readonly ttl = 5 * 60_000;

constructor() {
  // apunta cuándo llegaron los datos
  effect(() => {
    if (this.categorias.status() === 'resolved') this.cargadoEn = Date.now();
  });
}

asegurarFrescos() {                           // llámalo al entrar en la pantalla que los usa
  if (this.cargadoEn && Date.now() - this.cargadoEn > this.ttl) this.invalidar();
}
```

La resta va dentro del método y no en un `computed(() => Date.now() - …)`: un `computed` solo se recalcula cuando cambia un *signal* que lee, y el reloj no lo es. Se calcularía una vez (`false`) y no caducaría nunca.

## 4. *Interceptor* de *cache* con TTL e invalidación

Para cachear **muchas** URL GET de forma transversal, *opt-in* por *request*:

```ts
// core/http/cache.interceptor.ts
export const CACHEAR = new HttpContextToken<number>(() => 0);          // TTL en ms; 0 = no cachear

interface Entrada { respuesta: HttpResponse<unknown>; caduca: number; }

@Service()
export class CacheHttp {
  private readonly entradas = new Map<string, Entrada>();
  private readonly maximo = 100;

  obtener(clave: string): HttpResponse<unknown> | undefined {
    const e = this.entradas.get(clave);
    if (!e) return undefined;
    if (e.caduca < Date.now()) { this.entradas.delete(clave); return undefined; }
    this.entradas.delete(clave);                       // LRU: la vuelve a poner al final
    this.entradas.set(clave, e);
    return e.respuesta;
  }

  guardar(clave: string, respuesta: HttpResponse<unknown>, ttl: number) {
    if (this.entradas.size >= this.maximo) this.entradas.delete(this.entradas.keys().next().value!);   // expulsa la más antigua
    this.entradas.set(clave, { respuesta, caduca: Date.now() + ttl });
  }

  /** Invalida todo lo que empiece por un prefijo de URL. */
  invalidar(prefijo: string) {
    for (const clave of this.entradas.keys()) if (clave.startsWith(prefijo)) this.entradas.delete(clave);
  }

  limpiar() { this.entradas.clear(); }
}

export const cacheInterceptor: HttpInterceptorFn = (req, next) => {
  const cache = inject(CacheHttp);

  // Cualquier escritura que salga bien invalida la caché de ese recurso
  if (req.method !== 'GET') {
    const recurso = req.url.replace(/\/\d+\/.*$/, '/');        // /api/v1/libros/7/ → /api/v1/libros/
    return next(req).pipe(tap((ev) => { if (ev instanceof HttpResponse) cache.invalidar(recurso); }));
  }

  const ttl = req.context.get(CACHEAR);
  if (!ttl) return next(req);

  const clave = req.urlWithParams;
  const enCache = cache.obtener(clave);
  if (enCache) return of(enCache.clone());

  return next(req).pipe(
    tap((ev) => { if (ev instanceof HttpResponse) cache.guardar(clave, ev, ttl); }),
  );
};
```

```ts
this.http.get<Genero[]>('/api/v1/generos/', { context: new HttpContext().set(CACHEAR, 10 * 60_000) });
```

- ***Opt-in***: solo se cachea lo que lo pide.
- **Cachea, no deduplica**: dos GET a la vez de una URL aún no guardada hacen dos *requests*. Para lo simultáneo, `share()` en el *service* (§2) o un *store* raíz (§3). `clone()` da a cada *subscriber* su propia `HttpResponse`: nadie puede alterar la guardada.
- **Límite de tamaño** (*LRU*, *least recently used*): una *cache* sin límite es un *memory leak* (módulo 48).
- **Invalidación** automática tras POST/PUT/PATCH/DELETE del mismo *resource* REST, y `cache.limpiar()` al cerrar sesión (los datos de un usuario no deben verlos otro en el mismo navegador). `next(req)` emite varios `HttpEvent` (primero `Sent`, al salir la *request*; al final la `HttpResponse`): se invalida con la `HttpResponse`, no con el primero que pase. Si la escritura falla (400), no hay `HttpResponse` y no se invalida nada.

  | Escritura | Prefijo que se invalida |
  |---|---|
  | `PATCH /api/v1/libros/7/` | `/api/v1/libros/` |
  | `PUT /api/v1/libros/7/portada/` | `/api/v1/libros/` |
  | `POST /api/v1/libros/vaciar/` | `/api/v1/libros/vaciar/`: no invalida el listado; ahí, `cache.invalidar()` a mano |

- **La clave es la URL** (`urlWithParams`). Si una *response* depende de una *header* (el idioma, `Accept-Language`), o la clave la incluye o esa *response* no se cachea: es lo que en HTTP resuelve `Vary`.
- **Su sitio en la lista:** la *cache key* es la URL, no el usuario, así que ninguna posición separa los datos de dos usuarios: eso lo hace `cache.limpiar()` en el *logout*. En la solución va **antes** de `authInterceptor` (y de los reintentos): lo cacheado no llega a la red, y lo que se guarda es la *response* final, ya con el *token* refrescado si hubo un 401.

## 5. *Stale-while-revalidate*

Mostrar **al instante** lo que había en *cache* y, a la vez, pedir la versión nueva y actualizar cuando llegue. La sensación de velocidad es enorme y los datos se corrigen solos en unos cientos de milisegundos.

```ts
/** Emite primero lo cacheado (si hay) y después la respuesta fresca. */
swr<T>(url: string): Observable<T> {
  const cacheado = this.memoria.get(url) as T | undefined;
  const fresco$ = this.http.get<T>(url).pipe(tap((v) => this.memoria.set(url, v)));
  return cacheado ? concat(of(cacheado), fresco$) : fresco$;
}
```

Con *resources*, el *status* `reloading` hace algo parecido: `reload()` **conserva el valor anterior** mientras carga el nuevo, y el *component* puede mostrar los datos con un indicador discreto de "actualizando".

## 6. TanStack Query para Angular

Cuando la app tiene **mucho *server state*** (listas paginadas, detalle, *mutations* que deben invalidar varias listas, refrescar al volver a la pestaña, *retries*, *prefetch* al pasar el ratón…), reimplementar todo eso a mano es costoso. **TanStack Query** (antes React Query) es la referencia, con *adapter* para Angular basado en signals:

```bash
npm i @tanstack/angular-query-experimental
```

> 🔎 **Comprobado** (5.107 con Angular 22.2): el *bundle* inicial pasa de 471 kB a 641 kB y `ng build` falla (el *budget* de error está en 500 kB, módulo 57), **aunque solo una *lazy route* use TanStack**. Unos 40 kB son de `@tanstack/query-core`. El resto es código de `@angular/core` que el *adapter* usa y la app no usaba, y que el *bundler* coloca en un *chunk* compartido que se carga al arrancar. En una app real se elige una de las dos: *resources* de Angular **o** TanStack Query.

> ⚠️ El *adapter* de Angular sigue marcado como **experimental** (versión 5.x): puede tener *breaking changes* incluso en versiones menores. Si lo usas en producción, fija la versión exacta en `package.json`.

```ts
// app.config.ts
import { provideTanStackQuery, QueryClient } from '@tanstack/angular-query-experimental';

provideTanStackQuery(new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: true } },
})),
```

```ts
import { injectMutation, injectQuery, keepPreviousData, QueryClient } from '@tanstack/angular-query-experimental';

export class GastosPage {
  private readonly api = inject(GastosApi);
  private readonly queryClient = inject(QueryClient);   // injectQueryClient() está deprecado
  readonly pagina = signal(1);
  readonly filtros = signal<FiltrosGasto>({});

  // Clave = qué datos son. Si cambia (página, filtros), es otra entrada de caché
  readonly gastos = injectQuery(() => ({
    queryKey: ['gastos', this.filtros(), this.pagina()],
    queryFn: () => lastValueFrom(this.api.listar(this.filtros(), this.pagina())), // una request emite un valor y completa: first/lastValueFrom dan lo mismo
    placeholderData: keepPreviousData,                       // mantiene la página anterior mientras carga
  }));

  readonly borrar = injectMutation(() => ({
    mutationFn: (id: number) => lastValueFrom(this.api.borrar(id)),
    onSuccess: () => this.queryClient.invalidateQueries({ queryKey: ['gastos'] }),   // invalida TODAS las páginas
  }));
}
```

```html
@if (gastos.isPending()) { <app-spinner /> }
@else if (gastos.isError()) { <app-error [error]="gastos.error()" /> }
@else {
  @for (g of gastos.data()!.results; track g.id) {
    <app-fila-gasto [gasto]="g" (borrar)="borrar.mutate(g.id)" />
  }
  @if (gastos.isFetching()) { <small>Actualizando…</small> }
}
```

Cuatro nombres que se confunden, con `staleTime: 30_000`:

| Nombre | Significa |
|---|---|
| `staleTime` | Cuánto tiempo el dato se da por fresco: en esos 30 s no se vuelve a pedir. Pasado ese tiempo **se sigue mostrando**, y se pide de nuevo al montar otro *component* que lo use, al volver a la pestaña o al reconectar |
| `gcTime` | Cuánto se guarda una entrada que ya **nadie** usa (5 minutos por defecto) antes de borrarla |
| `isPending()` | Todavía no hay ningún dato para esa clave: el *spinner* grande |
| `isFetching()` | Hay una *request* en vuelo, con o sin datos anteriores: el "Actualizando…" discreto |

Lo que te da: *cache* por clave (*query key*) con `staleTime` y *garbage collection* de lo no usado (`gcTime`), *deduplication*, revalidación al enfocar la ventana o reconectar, *retries*, *pagination* e *infinite queries*, *mutations* con *optimistic update* y *rollback*, y DevTools.

### ¿`httpResource` + *services* o TanStack Query?

| Situación | Elección |
|---|---|
| Pocas entidades, invalidación sencilla, quieres cero dependencias | `httpResource` + *services* con signals (la biblioteca) |
| Mucho *server state*, muchas *mutations* que afectan a varias listas, *refetch* en foco, *prefetch* | TanStack Query |
| Datos compartidos entre muchas pantallas con lógica de negocio en el cliente | Un *store* (módulo 54) que use cualquiera de los dos |

## 7. Lo que no hay que cachear (o con mucho cuidado)

- Datos que el usuario acaba de cambiar (si no invalidas, verá lo viejo y pensará que no se guardó).
- Saldos, estados de un ticket en proceso, notificaciones: mejor *real-time* (WebSocket) o *requests* frescas.
- Datos sensibles en `localStorage`/`IndexedDB` (persisten tras cerrar sesión si no los borras; los lee cualquier script).
- *Responses* de error.

---

## ❌ Errores típicos

- *Caches* sin límite de tamaño (*memory leak*).
- No invalidar tras una *mutation*.
- No limpiar la *cache* al cerrar sesión.
- `shareReplay` "como *cache*": con una *request* HTTP guarda la *response* para siempre, **con o sin** `refCount`; sin caducidad ni invalidación (§2).
- Cachear sin medir si hacía falta.
- Usar una librería experimental sin fijar la versión.

---

## 🏋️ Ejercicio

1. Haz que `GenerosApi.generos$` no duplique *requests* simultáneas, sin convertirlo en una *cache* permanente.
2. Crea `GenerosStore` (los géneros hacen en la biblioteca el papel de las categorías) con `httpResource`, `invalidar()` y `anadirLocal()`, y úsalo en dos pantallas comprobando en *Network* que solo hay una *request*.
3. Implementa el *interceptor* de *cache* con TTL, LRU (máx. 100) e invalidación por prefijo tras escrituras; añade `limpiar()` en el *logout*.
4. Implementa *stale-while-revalidate* para el detalle de un libro.
5. Haz la lista de préstamos con TanStack Query: paginación con `placeholderData`, borrado con `injectMutation` que invalide la lista, y comprueba la revalidación al volver a la pestaña.
<details>
<summary>Solución</summary>

En la biblioteca, el papel de las "categorías" lo hacen los **géneros**: datos de referencia que usan varias pantallas y casi nunca cambian.

**1 y 2. `GenerosApi` y `GenerosStore`.** Los usan dos *features* (el catálogo y la administración), así que van en `core/generos/`: lo que comparten varias *features* y tiene *state* o API sube a `core/` (módulo 40, §2), nunca se importa de una *feature* a otra:

```ts
// core/generos/generos.ts
import { HttpClient, HttpContext, httpResource } from '@angular/common/http';
import { computed, effect, inject, Service, signal } from '@angular/core';
import { Observable, share, tap } from 'rxjs';
import { CACHEAR, CacheHttp } from '../http/cache';
import { Genero } from '../api/tipos';
import { APP_CONFIG } from '../config';

/**
 * Ejercicio 1: varias suscripciones simultáneas → una sola petición. share() comparte la petición
 * en curso y se reinicia al completar: la siguiente suscripción vuelve a pedir (no es una caché).
 */
@Service()
export class GenerosApi {
  private readonly http = inject(HttpClient);
  readonly url = `${inject(APP_CONFIG).apiUrl}/generos/`;

  readonly generos$: Observable<Genero[]> = this.http.get<Genero[]>(this.url).pipe(share());

  crear(nombre: string): Observable<Genero> {
    return this.http.post<Genero>(this.url, { nombre });
  }
}

/**
 * Ejercicio 2: datos de referencia de toda la app. Servicio raíz → el recurso vive mientras
 * vive la app: navegar entre pantallas no repite la petición.
 */
@Service()
export class GenerosStore {
  private readonly api = inject(GenerosApi);
  private readonly cache = inject(CacheHttp);
  private readonly version = signal(0); // subirla fuerza una recarga
  private cargadoEn = 0;
  private readonly ttl = 5 * 60_000;

  readonly generos = httpResource<Genero[]>(
    () => {
      this.version(); // dependencia: invalidar() recarga
      return {
        url: this.api.url,
        // además, en la caché HTTP 10 min (ejercicio 3): si otra parte de la app pide la
        // misma URL con CACHEAR, no va a la red
        context: new HttpContext().set(CACHEAR, 10 * 60_000),
      };
    },
    { defaultValue: [] },
  );

  /** La lista para pintar: value() LANZA si el recurso está en error, también con defaultValue. */
  readonly lista = computed(() => (this.generos.hasValue() ? this.generos.value() : []));
  readonly porId = computed(() => new Map(this.lista().map((g) => [g.id, g])));

  constructor() {
    // apunta cuándo llegaron los datos, para la caducidad
    effect(() => {
      if (this.generos.status() === 'resolved') this.cargadoEn = Date.now();
    });
  }

  /** Llámalo al entrar en una pantalla que los usa: recarga si tienen más de 5 min. */
  asegurarFrescos(): void {
    if (this.cargadoEn && Date.now() - this.cargadoEn > this.ttl) this.invalidar();
  }

  invalidar(): void {
    // ⚠️ si no se vacía también la caché HTTP, la "recarga" la serviría la propia caché
    this.cache.invalidar(this.api.url);
    this.version.update((v) => v + 1);
  }

  /** Tras crear un género: añadirlo localmente sin volver a pedir la lista. */
  anadirLocal(g: Genero): void {
    this.generos.update((lista) => [...lista, g].sort((a, b) => a.nombre.localeCompare(b.nombre)));
  }

  crear(nombre: string): Observable<Genero> {
    return this.api.crear(nombre).pipe(tap((g) => this.anadirLocal(g)));
  }
}
```

> 🔎 **Comprobado en el test del ejercicio 1:** con `share()`, tres *subscribers* simultáneos hacen **una** *request*, y una cuarta *subscription* posterior vuelve a ir a la red. Con `shareReplay({ bufferSize: 1, refCount: true })` esa cuarta **no** iría: la *request* completó y `shareReplay` reenvía la *response* guardada, una *cache* permanente (§2). La *cache* con caducidad de los géneros es cosa del `GenerosStore` (ejercicio 2).

El *store* se usa en dos pantallas: el filtro por género del catálogo (`?genero=3`, que la API recibe como `genero=3`) y la lista de géneros de administración:

```ts
// catalogo-page.ts
readonly genero = input(undefined, { transform: (v: unknown) => (v ? numberAttribute(v) : undefined) });
protected readonly generos = inject(GenerosStore);
// … en la consulta:  genero: this.genero() ? [this.genero()!] : undefined,

cambiarGenero(id: string): void {
  this.router.navigate([], { queryParams: { genero: id || null, page: null }, queryParamsHandling: 'merge' });
}
```

```html
<label>
  Género
  <select #selectorGenero class="genero" (change)="cambiarGenero(selectorGenero.value)">
    <option value="">Todos</option>
    @for (g of generos.lista(); track g.id) {
      <option [value]="g.id" [selected]="g.id === genero()">{{ g.nombre }}</option>
    }
  </select>
</label>
```

```ts
// admin-page.ts
protected readonly generos = inject(GenerosStore);
constructor() {
  this.generos.asegurarFrescos();
}
```

**3. *Interceptor* de *cache*.** Va entre `errores` y `reintentos`, y `AuthStore.limpiar()` llama a `cache.limpiar()`:

```ts
// core/http/cache.ts
import { HttpContextToken, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { of, tap } from 'rxjs';

/** TTL en ms; 0 = no cachear (opt-in por petición). */
export const CACHEAR = new HttpContextToken<number>(() => 0);

interface Entrada {
  respuesta: HttpResponse<unknown>;
  caduca: number;
}

@Service()
export class CacheHttp {
  private readonly entradas = new Map<string, Entrada>();
  readonly maximo = 100;

  get tamano(): number {
    return this.entradas.size;
  }

  obtener(clave: string): HttpResponse<unknown> | undefined {
    const e = this.entradas.get(clave);
    if (!e) return undefined;
    if (e.caduca < Date.now()) {
      this.entradas.delete(clave);
      return undefined;
    }
    this.entradas.delete(clave); // LRU: la vuelve a poner al final (la más reciente)
    this.entradas.set(clave, e);
    return e.respuesta;
  }

  guardar(clave: string, respuesta: HttpResponse<unknown>, ttl: number): void {
    if (this.entradas.size >= this.maximo) {
      this.entradas.delete(this.entradas.keys().next().value!); // expulsa la menos usada
    }
    this.entradas.set(clave, { respuesta, caduca: Date.now() + ttl });
  }

  /** Invalida todo lo que empiece por un prefijo de URL. */
  invalidar(prefijo: string): void {
    for (const clave of [...this.entradas.keys()]) {
      if (clave.startsWith(prefijo)) this.entradas.delete(clave);
    }
  }

  limpiar(): void {
    this.entradas.clear();
  }
}

export const cacheInterceptor: HttpInterceptorFn = (req, next) => {
  const cache = inject(CacheHttp);

  // Cualquier escritura (que salga bien) invalida la caché de ese recurso
  if (req.method !== 'GET') {
    const recurso = req.url.replace(/\/\d+\/.*$/, '/'); // /api/v1/libros/7/portada/ → /api/v1/libros/
    return next(req).pipe(
      tap((ev) => {
        if (ev instanceof HttpResponse) cache.invalidar(recurso); // la respuesta, no el evento Sent
      }),
    );
  }

  const ttl = req.context.get(CACHEAR);
  if (!ttl) return next(req);

  const clave = req.urlWithParams;
  const enCache = cache.obtener(clave);
  if (enCache) return of(enCache.clone());

  return next(req).pipe(
    tap((ev) => {
      if (ev instanceof HttpResponse) cache.guardar(clave, ev, ttl);
    }),
  );
};
```

```ts
// app.config.ts
withInterceptors([cabecerasInterceptor, erroresInterceptor, cacheInterceptor, reintentosInterceptor, authInterceptor])
```

**4. *Stale-while-revalidate* en el detalle.** La página pasa de `httpResource` a `rxResource`: un *resource* cuyo *stream* emite **dos** valores, primero el cacheado y luego el fresco.

```ts
// catalogo-api.ts
private readonly vistos = new Map<number, LibroDetalle>();
libroSwr(id: number): Observable<LibroDetalle> {
  const fresco$ = this.http.get<LibroDetalle>(`${this.base}/libros/${id}/`).pipe(
    tap((libro) => {
      this.vistos.delete(id);
      this.vistos.set(id, libro);
      if (this.vistos.size > 50) this.vistos.delete(this.vistos.keys().next().value!);  // LRU de 50
    }),
  );
  const cacheado = this.vistos.get(id);
  return cacheado ? concat(of(cacheado), fresco$) : fresco$;
}

// pagina-detalle-libro.ts
protected readonly libro = rxResource({
  params: () => this.idNumerico(),
  stream: ({ params: id }) => this.api.libroSwr(id),
});
```

**5. Préstamos con TanStack Query.** Los préstamos no se borran (la API no tiene `DELETE`): la *mutation* es **devolver**, que también cambia la lista. Además usan *cursor pagination* (módulo 37), así que la "página" de la clave es el cursor. `PrestamosApi` va en `core/prestamos/`: además de "Mis préstamos", lo usará la administración para su panel de préstamos (módulo 54), y una *feature* no importa los *services* de otra. Por lo mismo, su consulta va en `core/prestamos/interfaces/`; la página de resultados (`PaginaPrestamos`) ya la da el esquema (`core/api/tipos.ts`, módulo 51):

```ts
// core/prestamos/interfaces/prestamos.models.ts
import type { EstadoPrestamo } from '../../api/tipos';

export interface ConsultaPrestamos {
  estado?: EstadoPrestamo | '';
  cursor?: string | null;
}
```

```ts
// core/prestamos/prestamos-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';
import { Prestamo, PaginaPrestamos } from '../api/tipos';
import { ConsultaPrestamos } from './interfaces/prestamos.models';
import { APP_CONFIG } from '../config';

/** Los préstamos usan paginación por CURSOR (módulo 37): next/previous, sin números de página. */
@Service()
export class PrestamosApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  listar(c: ConsultaPrestamos): Observable<PaginaPrestamos> {
    const params: Record<string, string> = {};
    if (c.estado) params['estado'] = c.estado;
    if (c.cursor) params['cursor'] = c.cursor;
    return this.http.get<PaginaPrestamos>(`${this.base}/prestamos/`, { params });
  }

  devolver(id: number): Observable<Prestamo> {
    return this.http.post<Prestamo>(`${this.base}/prestamos/${id}/devolver/`, null);
  }
}

/** Saca el cursor de la URL "next"/"previous" que devuelve DRF. */
export function cursorDe(url: string | null | undefined): string | null {
  return url ? new URL(url, 'http://x').searchParams.get('cursor') : null;
}
```

```ts
// features/prestamos/pages/listado-prestamos/listado-prestamos.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import {
  injectMutation,
  injectQuery,
  keepPreviousData,
  QueryClient,
} from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';
import { AuthStore } from '../../../../core/auth/auth-store';
import { cursorDe, PrestamosApi } from '../../../../core/prestamos/prestamos-api';
import { EstadoPrestamo } from '../../../../core/api/tipos';

/** Ejercicio 5 del módulo 52: los préstamos con TanStack Query. */
@Component({
  selector: 'app-listado-prestamos',
  imports: [DatePipe],
  templateUrl: './listado-prestamos.html',
})
export default class ListadoPrestamos {
  private readonly api = inject(PrestamosApi);
  private readonly queryClient = inject(QueryClient); // injectQueryClient() está deprecado
  private readonly auth = inject(AuthStore);
  protected readonly puedeDevolver = computed(() =>
    this.auth.tienePermiso('prestamos.change_prestamo'),
  );

  readonly estado = signal<EstadoPrestamo | ''>('');
  /** Las opciones del filtro: el value de cada <option> y su texto. */
  protected readonly opcionesEstado = [
    { valor: '', texto: 'Todos' },
    { valor: 'activo', texto: 'Activos' },
    { valor: 'devuelto', texto: 'Devueltos' },
  ] as const satisfies readonly { valor: EstadoPrestamo | ''; texto: string }[];

  /** El <select> da un string cualquiera: solo se acepta si es una de las opciones (sin cast). */
  protected elegirEstado(valor: string): void {
    const opcion = this.opcionesEstado.find((o) => o.valor === valor);
    if (opcion) this.estado.set(opcion.valor);
  }
  /** Al cambiar el filtro, vuelve a la primera página (sin cursor). */
  readonly cursor = linkedSignal<string, string | null>({
    source: this.estado,
    computation: () => null,
  });

  // Clave = qué datos son. Si cambia (estado, cursor), es otra entrada de caché
  readonly prestamos = injectQuery(() => ({
    queryKey: ['prestamos', this.estado(), this.cursor()],
    queryFn: () => lastValueFrom(this.api.listar({ estado: this.estado(), cursor: this.cursor() })),
    placeholderData: keepPreviousData, // mantiene la página anterior mientras carga la nueva
  }));

  protected readonly siguiente = computed(() => cursorDe(this.prestamos.data()?.next));
  protected readonly anterior = computed(() => cursorDe(this.prestamos.data()?.previous));

  readonly devolver = injectMutation(() => ({
    mutationFn: (id: number) => lastValueFrom(this.api.devolver(id)),
    // invalida TODAS las entradas que empiezan por 'prestamos' (todas las páginas y filtros)
    onSuccess: () => this.queryClient.invalidateQueries({ queryKey: ['prestamos'] }),
  }));
}
```

```html
<!-- features/prestamos/pages/listado-prestamos/listado-prestamos.html -->
<h1>Préstamos</h1>
<label for="estado-prestamo">Estado</label>
<select #selectorEstado id="estado-prestamo" (change)="elegirEstado(selectorEstado.value)">
  @for (opcion of opcionesEstado; track opcion.valor) {
    <option [value]="opcion.valor">{{ opcion.texto }}</option>
  }
</select>
@if (prestamos.isPending()) {
  <p class="spinner" aria-busy="true">Cargando…</p>
} @else if (prestamos.isError()) {
  <p role="alert">No se pudieron cargar los préstamos.</p>
} @else if (prestamos.data(); as datos) {
  <ul>
    @for (p of datos.results; track p.id) {
      <li>
        {{ p.libro.titulo }} · {{ p.estado }} · {{ p.fecha_limite | date }}
        @if (puedeDevolver() && p.estado === 'activo') {
          <button type="button" [disabled]="devolver.isPending()" (click)="devolver.mutate(p.id)">
            Devolver
          </button>
        }
      </li>
    } @empty {
      <li>No hay préstamos.</li>
    }
  </ul>
  @if (prestamos.isFetching()) {
    <small class="actualizando">Actualizando…</small>
  }
  <button type="button" [disabled]="!anterior()" (click)="cursor.set(anterior())">Anterior</button>
  <button type="button" [disabled]="!siguiente()" (click)="cursor.set(siguiente())">
    Siguiente
  </button>
}
```

```ts
// app.config.ts
provideTanStackQuery(
  new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: true } } }),
),
```

```bash
npm i @tanstack/angular-query-experimental    # y fija la versión exacta en package.json: "5.104.5"
```

> 📝 Este ejercicio sirve para conocer TanStack junto a los *resources* de Angular. En una app real se elige **una** de las dos estrategias: como se ve en el 🔎 del §6, TanStack añade unos 200 kB al arranque aunque la *route* sea *lazy*. La biblioteca se queda con los *resources* (lo mides en el módulo 57); Gastos, con TanStack.

**Tests:**

```ts
// core/http/cache.spec.ts
import { HttpClient, HttpContext, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { firstValueFrom, forkJoin, shareReplay } from 'rxjs';
import { GenerosApi, GenerosStore } from '../generos/generos';
import { USUARIO_DE_PRUEBA } from '../../testing/sesion';
import { AuthStore } from '../auth/auth-store';
import { CACHEAR, cacheInterceptor, CacheHttp } from './cache';

const conCache = (ttl: number) => ({ context: new HttpContext().set(CACHEAR, ttl) });

function configurar() {
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(withInterceptors([cacheInterceptor])),
      provideHttpClientTesting(),
      provideRouter([]),
    ],
  });
  return {
    http: TestBed.inject(HttpClient),
    ctrl: TestBed.inject(HttpTestingController),
    cache: TestBed.inject(CacheHttp),
  };
}

describe('1. share(): sin peticiones duplicadas simultáneas', () => {
  it('tres suscriptores a la vez → una petición; la siguiente vuelve a pedir', async () => {
    const { ctrl } = configurar();
    const api = TestBed.inject(GenerosApi);
    const tres = firstValueFrom(forkJoin([api.generos$, api.generos$, api.generos$]));
    ctrl.expectOne('/api/v1/generos/').flush([{ id: 1, nombre: 'Novela' }]);
    expect((await tres).map((l) => l.length)).toEqual([1, 1, 1]);
    firstValueFrom(api.generos$);
    ctrl.expectOne('/api/v1/generos/'); // otra petición: share se reinicia al completar
  });

  it('shareReplay, en cambio, guarda la respuesta para siempre (con o sin refCount)', async () => {
    const { http, ctrl } = configurar();
    const generos$ = http
      .get('/api/v1/generos/')
      .pipe(shareReplay({ bufferSize: 1, refCount: true }));
    const dos = firstValueFrom(forkJoin([generos$, generos$]));
    ctrl.expectOne('/api/v1/generos/').flush([]);
    await dos;
    expect(await firstValueFrom(generos$)).toEqual([]);
    ctrl.expectNone('/api/v1/generos/'); // la petición HTTP completó: es una caché sin caducidad
  });
});

describe('2. GenerosStore', () => {
  @Component({ template: '{{ store.generos.value().length }}' })
  class Pantalla {
    readonly store = inject(GenerosStore);
  }

  it('dos pantallas, una petición; invalidar recarga (también saltándose la caché HTTP)', async () => {
    const { ctrl } = configurar();
    const a = TestBed.createComponent(Pantalla);
    const b = TestBed.createComponent(Pantalla);
    a.detectChanges();
    b.detectChanges();
    TestBed.tick();
    ctrl.expectOne('/api/v1/generos/').flush([{ id: 1, nombre: 'Novela' }]);
    await a.whenStable();
    expect([a.nativeElement.textContent, b.nativeElement.textContent]).toEqual(['1', '1']);

    TestBed.inject(GenerosStore).invalidar();
    TestBed.tick();
    ctrl.expectOne('/api/v1/generos/').flush([
      { id: 1, nombre: 'Novela' },
      { id: 2, nombre: 'Poesía' },
    ]);
    await b.whenStable();
    expect(b.nativeElement.textContent).toBe('2');
  });

  it('crear añade el género localmente, sin volver a pedir la lista', async () => {
    const { ctrl } = configurar();
    const store = TestBed.inject(GenerosStore);
    TestBed.tick();
    ctrl.expectOne('/api/v1/generos/').flush([{ id: 1, nombre: 'Novela' }]);
    await new Promise((r) => setTimeout(r));
    const creado = firstValueFrom(store.crear('Ensayo'));
    ctrl.expectOne((r) => r.method === 'POST').flush({ id: 9, nombre: 'Ensayo' });
    await creado;
    expect(store.generos.value().map((g) => g.nombre)).toEqual(['Ensayo', 'Novela']);
    ctrl.verify(); // ningún GET extra
  });
});

describe('3. cacheInterceptor', () => {
  it('opt-in: sin CACHEAR siempre va a la red', () => {
    const { http, ctrl } = configurar();
    http.get('/api/v1/x/').subscribe();
    http.get('/api/v1/x/').subscribe();
    expect(ctrl.match('/api/v1/x/')).toHaveLength(2);
  });

  it('con TTL: la segunda vez sale de la caché; caducado, a la red', async () => {
    vi.useFakeTimers();
    const { http, ctrl } = configurar();
    const primera = firstValueFrom(http.get('/api/v1/generos/', conCache(60_000)));
    ctrl.expectOne('/api/v1/generos/').flush(['a']);
    expect(await primera).toEqual(['a']);
    expect(await firstValueFrom(http.get('/api/v1/generos/', conCache(60_000)))).toEqual(['a']);
    ctrl.expectNone('/api/v1/generos/');

    vi.advanceTimersByTime(61_000);
    http.get('/api/v1/generos/', conCache(60_000)).subscribe();
    ctrl.expectOne('/api/v1/generos/');
    vi.useRealTimers();
  });

  it('la clave incluye los parámetros', () => {
    const { http, ctrl } = configurar();
    http.get('/api/v1/libros/', { ...conCache(60_000), params: { page: 1 } }).subscribe();
    ctrl.expectOne('/api/v1/libros/?page=1').flush({});
    http.get('/api/v1/libros/', { ...conCache(60_000), params: { page: 2 } }).subscribe();
    ctrl.expectOne('/api/v1/libros/?page=2');
  });

  it('una escritura que sale bien invalida el recurso entero (por prefijo)', () => {
    const { http, ctrl, cache } = configurar();
    for (const url of ['/api/v1/libros/', '/api/v1/libros/7/', '/api/v1/generos/']) {
      http.get(url, conCache(60_000)).subscribe();
      ctrl.expectOne(url).flush({});
    }
    expect(cache.tamano).toBe(3);
    http.patch('/api/v1/libros/7/portada/', {}).subscribe();
    ctrl.expectOne('/api/v1/libros/7/portada/').flush({});
    expect(cache.tamano).toBe(1); // solo queda /generos/
  });

  it('LRU: nunca más de 100 entradas; se va la menos usada', () => {
    const { http, ctrl, cache } = configurar();
    for (let i = 0; i < 105; i++) {
      http.get(`/api/v1/x/${i}/`, conCache(60_000)).subscribe();
      ctrl.expectOne(`/api/v1/x/${i}/`).flush({});
      if (i === 50) cache.obtener('/api/v1/x/0/'); // usar la 0 la "rejuvenece"
    }
    expect(cache.tamano).toBe(100);
    expect(cache.obtener('/api/v1/x/0/')).toBeDefined();
    expect(cache.obtener('/api/v1/x/1/')).toBeUndefined();
  });

  it('el logout vacía la caché', () => {
    const { http, ctrl, cache } = configurar();
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    http.get('/api/v1/generos/', conCache(60_000)).subscribe();
    ctrl.expectOne('/api/v1/generos/').flush([]);
    const auth = TestBed.inject(AuthStore);
    auth.establecerSesion('t', USUARIO_DE_PRUEBA);
    auth.logout();
    expect(cache.tamano).toBe(0);
  });
});
```

TanStack actualiza sus *signals* al resolver una `Promise`, a veces **después** de que `whenStable()` haya terminado. Para eso hay un segundo *helper* en `testing/responder.ts`:

```ts
export async function hastaQue(fixture: { whenStable(): Promise<unknown> }, condicion: () => boolean) {
  for (let i = 0; i < 200; i++) {
    await fixture.whenStable();
    if (condicion()) return;
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error('La condición no se cumplió a tiempo');
}
```

```ts
// features/prestamos/pages/listado-prestamos/listado-prestamos.spec.ts
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideTanStackQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { hastaQue, responder } from '../../../../testing/responder';
import { iniciarSesionDePrueba } from '../../../../testing/sesion';
import ListadoPrestamos from './listado-prestamos';

const prestamo = (id: number, estado = 'activo') => ({
  id,
  libro: { id, titulo: `Libro ${id}`, isbn: '9780441172719' },
  ejemplar: `E-${id}`,
  estado,
  fecha_inicio: '2026-10-01T10:00:00Z',
  fecha_limite: '2026-10-22T10:00:00Z',
  multa: null,
});
const NEXT = 'http://localhost:4200/api/v1/prestamos/?cursor=cD0yMDI2';

describe('ListadoPrestamos (TanStack Query)', () => {
  let http: HttpTestingController;
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        // un QueryClient nuevo por test: sin caché compartida entre tests y sin reintentos
        provideTanStackQuery(new QueryClient({ defaultOptions: { queries: { retry: false } } })),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  async function crear() {
    const fixture = TestBed.createComponent(ListadoPrestamos);
    const el = fixture.nativeElement as HTMLElement;
    const titulos = () =>
      [...el.querySelectorAll('li')].map((li) => li.textContent?.split('·')[0].trim());
    return {
      fixture,
      el,
      titulos,
      estable: () => fixture.whenStable(),
      hasta: (c: () => boolean) => hastaQue(fixture, c),
    };
  }

  it('pagina por cursor manteniendo la página anterior mientras carga', async () => {
    const { el, titulos, hasta } = await crear();
    await responder(http, '/api/v1/prestamos/', {
      next: NEXT,
      previous: null,
      results: [prestamo(1), prestamo(2)],
    });
    await hasta(() => titulos().length === 2);
    expect(titulos()).toEqual(['Libro 1', 'Libro 2']);

    [...el.querySelectorAll('button')].find((b) => b.textContent?.includes('Siguiente'))!.click();
    await new Promise((r) => setTimeout(r));
    expect(titulos()).toEqual(['Libro 1', 'Libro 2']); // placeholderData: sin "Cargando…" en blanco
    const req = await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: 'x',
      results: [prestamo(3)],
    });
    expect(req.params.get('cursor')).toBe('cD0yMDI2');
    await hasta(() => titulos().length === 1);
    expect(titulos()).toEqual(['Libro 3']);
  });

  it('devolver invalida la lista y la vuelve a pedir', async () => {
    iniciarSesionDePrueba(['prestamos.change_prestamo'], true);
    const { el, titulos, hasta } = await crear();
    await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [prestamo(1)],
    });
    await hasta(() => el.querySelector('li button') !== null);
    el.querySelector<HTMLButtonElement>('li button')!.click();
    // mutate() es asíncrono: la petición sale en el siguiente "tick"
    const post = await responder(http, '/api/v1/prestamos/1/devolver/', prestamo(1, 'devuelto'));
    expect(post.method).toBe('POST');
    await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [prestamo(1, 'devuelto')],
    });
    await hasta(() => !!el.querySelector('li')?.textContent?.includes('devuelto'));
    expect(el.querySelector('li button')).toBeNull();
    expect(titulos()).toEqual(['Libro 1']);
  });

  it('cambiar el filtro es otra clave: otra petición, desde la primera página', async () => {
    const { el, hasta } = await crear();
    await responder(http, '/api/v1/prestamos/', {
      next: NEXT,
      previous: null,
      results: [prestamo(1)],
    });
    await hasta(() => el.querySelector('li') !== null);
    const select = el.querySelector('select')!;
    select.value = 'devuelto';
    select.dispatchEvent(new Event('change'));
    const req = await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [],
    });
    expect(req.params.toString()).toBe('estado=devuelto');
    await hasta(() => el.querySelector('li')?.textContent?.trim() === 'No hay préstamos.');
  });
});
```

Y en el spec del detalle, el de SWR:

```ts
it('SWR: al volver a un libro ya visto aparece AL INSTANTE y luego se refresca', async () => {
  // … visitar el 1 y el 2 …
  harness.navigateByUrl('/catalogo/libros/1');
  await new Promise((r) => setTimeout(r));
  harness.fixture.detectChanges();
  expect(h2()).toBe('Dune'); // lo cacheado, sin esperar a la red
  await responder(http, '/api/v1/libros/1/', detalle(1, 'Dune (edición revisada)'));
  await harness.fixture.whenStable();
  expect(h2()).toBe('Dune (edición revisada)'); // y se corrige solo
});
```

Las páginas que ahora piden géneros (catálogo, admin) obligan a responder también `/api/v1/generos/` en sus tests. Si no, el *resource* pendiente impide que `whenStable()` termine.

```bash
ng test --watch=false     # 33 archivos, 125 tests
```

**En el navegador** (Network), contra Django:

```python
# scripts/comprobar-cache.py
"""Comprobación del módulo 52 en el navegador contra Django (ng serve + proxy)."""
import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    red = []
    pg.on("request", lambda r: "/api/" in r.url and red.append(f"{r.method} {r.url.split('/api/v1')[1]}"))
    cuenta = lambda pref: sum(1 for x in red if x.split(' ')[1].startswith(pref))

    pg.goto("http://localhost:4200/login")
    pg.fill("input[name=email]", "biblio@example.com"); pg.fill("input[name=password]", "clave-segura-123")
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")
    pg.wait_for_selector("select.genero option:nth-child(2)", state="attached")
    pg.click("a:has-text('Administración')"); pg.wait_for_selector("ul.generos li")
    pg.click("a:has-text('Catálogo')"); pg.wait_for_selector("app-libro-card")
    print("1. Géneros (catálogo → admin → catálogo):", cuenta("/generos/"), "petición |",
          pg.locator("select.genero option").count() - 1, "géneros")

    # SWR: detalle A → "Siguiente libro" (B) → atrás (A otra vez)
    pg.locator("app-libro-card h3 a").first.click(); pg.wait_for_selector("app-detalle-libro h1")
    titulo_a = pg.inner_text("app-detalle-libro h1"); id_a = pg.url.rstrip("/").split("/")[-1]
    pg.click("a:has-text('Siguiente libro')"); pg.wait_for_function(f"!document.querySelector('app-detalle-libro h1')?.textContent.includes({titulo_a!r})")
    pg.evaluate("""() => { performance.clearResourceTimings(); window.__h2 = null;
      new MutationObserver(() => { const h = document.querySelector('app-detalle-libro h1');
        if (h && !window.__h2) window.__h2 = {t: performance.now(), texto: h.textContent.trim()}; })
        .observe(document.body, {subtree: true, childList: true, characterData: true}); }""")
    # retrasamos 1 s la respuesta de la API para ver qué se pinta mientras tanto
    pg.route(f"**/api/v1/libros/{id_a}/", lambda ruta: (time.sleep(1), ruta.continue_()))
    pg.go_back(); pg.wait_for_timeout(2000); pg.unroute(f"**/api/v1/libros/{id_a}/")
    r = pg.evaluate(f"""() => {{ const e = performance.getEntriesByType('resource').find(x => x.name.endsWith('/libros/{id_a}/'));
                             return {{h2: window.__h2, respuesta: e && e.responseEnd}}; }}""")
    print(f"2. SWR al volver: h2 «{r['h2']['texto']}» pintado a los {r['h2']['t']:.0f} ms; respuesta de la API a los {r['respuesta']:.0f} ms")

    pg.click("a:has-text('Mis préstamos')"); pg.wait_for_selector("app-listado-prestamos li")
    print("3. Préstamos:", pg.locator("app-listado-prestamos li").count(), "filas |", red[-1])
    pg.click("app-listado-prestamos button:has-text('Siguiente')"); pg.wait_for_timeout(800)
    print("   Siguiente →", red[-1][:60])
    n = len(red)
    pg.locator("app-listado-prestamos li button:has-text('Devolver')").first.click(); pg.wait_for_timeout(1200)
    print("   Devolver →", red[n:])
    n = len(red)
    pg.evaluate("window.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(500)
    print("   Volver a la pestaña antes de 30 s →", red[n:] or "nada (los datos aún son frescos: staleTime)")
    time.sleep(31)
    pg.evaluate("window.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(800)
    print("   Volver a la pestaña tras 31 s →", red[n:])
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Géneros (catálogo → admin → catálogo): 1 petición | 5 géneros
> 2. SWR al volver: h2 «Atrás jefe relación cómo» pintado a los 3250 ms; respuesta de la API a los 4320 ms
> 3. Préstamos: 20 filas | GET /prestamos/
>    Siguiente → GET /prestamos/?cursor=bz0yMA==
>    Devolver → ['POST /prestamos/48951/devolver/', 'GET /prestamos/?cursor=bz0yMA==']
>    Volver a la pestaña antes de 30 s → nada (los datos aún son frescos: staleTime)
>    Volver a la pestaña tras 31 s → ['GET /prestamos/?cursor=bz0yMA==']
> ```
>
> En el 2 se retrasa la respuesta de la API 1 segundo: el título aparece un segundo **antes** de que llegue. TanStack detecta la vuelta a la pestaña con el evento `visibilitychange` de `window`. En el navegador real basta con cambiar de pestaña y volver; el script lo simula con `window.dispatchEvent(new Event('visibilitychange'))`.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué niveles de *cache* existen en una SPA y qué problema resuelve cada uno?
2. ¿Qué diferencia hay entre evitar *requests* duplicadas (*deduplication*) y cachear?
3. ¿Cómo invalidarías la *cache* tras una *mutation*?
4. ¿Qué es *stale-while-revalidate*?
5. ¿Qué aporta TanStack Query frente a un *service* con `httpResource`?
6. ¿Qué datos no cachearías nunca en el cliente?
