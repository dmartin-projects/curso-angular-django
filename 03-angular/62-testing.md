# 62 · Testing en Angular

> **Objetivo:** probar una aplicación Angular moderna con **Vitest** (el *runner* por defecto desde Angular 21): tests de funciones, *services*, *components* con signals, *requests* HTTP e *interceptors*, *router*, *forms*, *harnesses* de Material, *timers*, RxJS con *marble testing*, *snapshots*, y tests *end-to-end* con **Playwright** (incluida *accessibility*). Con una nota sobre Karma/Jasmine para proyectos existentes.
>
> **Documentación oficial:** [Testing overview](https://angular.dev/guide/testing) · [Unit testing con Vitest](https://angular.dev/guide/testing/unit-tests) · [Components](https://angular.dev/guide/testing/components-basics) · [HTTP testing](https://angular.dev/guide/http/testing) · [Router testing](https://angular.dev/guide/routing/testing) · [Component harnesses](https://material.angular.dev/cdk/test-harnesses/overview) · [Vitest](https://vitest.dev/) · [Playwright](https://playwright.dev/docs/intro) · [Locators](https://playwright.dev/docs/locators) · [Aserciones](https://playwright.dev/docs/test-assertions) · [Codegen](https://playwright.dev/docs/codegen)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *testing* en Angular: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tocas el *interceptor* que refresca el token de Gastos para arreglar un detalle. Lo pruebas a mano: entras, ves los movimientos, todo bien. Lo despliegas. Al día siguiente, los usuarios que abren el *dashboard* (cinco *requests* a la vez) **se quedan sin sesión**: tu cambio solo fallaba cuando varias *requests* descubrían a la vez que el token había caducado. Eso no lo vas a provocar nunca a mano.

Probar a mano no escala: cada cambio exige repetir todos los clics, los casos raros (un 401 a la vez en cinco *requests*, un 500, la red caída) no salen solos, y nadie se acuerda de probar lo que no ha tocado. Los **tests automáticos** repiten todo eso en segundos, en cada cambio y en la CI.

El truco de todos los niveles es el mismo: **sustituir lo lento o lo difícil de controlar por algo falso que tú manejas**. `TestBed` monta una mini-app con los *providers* que elijas; `HttpTestingController` hace de *backend* (tú decides qué responde y cuándo); jsdom hace de navegador; y, arriba del todo, Playwright usa un navegador de verdad y, si quieres, una API simulada con `page.route`.

### La idea en una imagen: la *test pyramid*

![La test pyramid del frontend: unit, service, component y E2E](img/62-piramide.svg)

- **Abajo, muchos *unit tests*** de funciones puras y *pipes*: milisegundos, sin Angular. Si la lógica está en funciones puras, se prueba aquí.
- **En medio, *services* y *components*** con `TestBed`: se prueba lo que **el usuario ve y hace** (qué se pinta, qué pasa al pulsar), no los métodos privados.
- **Arriba, pocos E2E** con Playwright para los recorridos críticos (*login*, crear un movimiento): lentos, pero son los únicos que prueban que **todo encaja**.
- Todo corre con **Vitest**, el *runner* por defecto desde Angular 21. Karma/Jasmine (y Jest) quedan para proyectos antiguos.

Piénsalo como un coche: los *unit tests* prueban cada pieza en el banco del taller; los de *component*, el motor montado pero sin carretera; el E2E es la prueba en carretera. No sacas el coche a la carretera para comprobar un tornillo.

| | `TestBed` + Vitest (*component test*) | Playwright (E2E) |
|---|---|---|
| Navegador | jsdom (simulado) | Chromium, Firefox o WebKit de verdad |
| API | `HttpTestingController` | La real, o simulada con `page.route` |
| Esperas | Tú: `await fixture.whenStable()` | Automáticas: los *locators* y `expect` reintentan |
| Velocidad | Milisegundos | ~1 s por test (más el arranque) |
| Para… | Estados de un *component*, *interceptors*, *stores* | Recorridos completos, accesibilidad (axe) |

### Pruébalo: un *component* que pide datos, sin *backend*

![Anatomía de un component test: TestBed, fixture y HttpTestingController](img/62-anatomia.svg)

El *component* va dentro del propio test para que sea autocontenido.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/movimientos.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// movimientos.spec.ts: un component que pide datos, probado sin backend
import { httpResource, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';

@Component({
  selector: 'app-movimientos',
  template: `
    @if (movs.hasValue()) {
      <p>{{ movs.value().length }} movimientos</p>
    } @else {
      <p>Cargando…</p>
    }
  `,
})
class Movimientos {
  movs = httpResource<{ concepto: string }[]>(() => '/api/movimientos/');
}

it('pinta los movimientos que devuelve la API', async () => {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()], // sin red: la API la haces tú
  });
  const fixture = TestBed.createComponent(Movimientos);
  const http = TestBed.inject(HttpTestingController);
  const texto = () => fixture.nativeElement.textContent.trim();

  fixture.detectChanges();                                 // primer render: lanza la request
  expect(texto()).toBe('Cargando…');

  http.expectOne('/api/movimientos/').flush([{ concepto: 'Mercadona' }, { concepto: 'Luz' }]);
  await fixture.whenStable();                              // zoneless: espera a que se pinte
  expect(texto()).toBe('2 movimientos');

  http.verify();                                           // ninguna request sin responder
});
```

```bash
npx ng test --watch=false --include=src/app/movimientos.spec.ts
```

```text
 Test Files  1 passed (1)
      Tests  1 passed (1)
```

(Con `--reporters=verbose` verías también el nombre de cada test.) Ahora comenta la línea `await fixture.whenStable();` y vuelve a lanzarlo:

```text
 FAIL   angular-lab  src/app/movimientos.spec.ts > pinta los movimientos que devuelve la API
AssertionError: expected 'Cargando…' to be '2 movimientos' // Object.is equality
Expected: "2 movimientos"
Received: "Cargando…"
 ❯ src/app/movimientos.spec.ts:34:19
```

Lo que tienes que ver:

- **No hay servidor**: `provideHttpClientTesting()` intercepta la *request*, `expectOne` comprueba que se hizo (una y solo una) y `flush` responde lo que tú quieras. Cambia el `flush` por `flush(null, { status: 500, statusText: 'Error' })` y ya puedes probar el estado de error.
- **Zoneless = tú decides cuándo se pinta.** Tras la *response*, Angular programa una *change detection*; `await fixture.whenStable()` espera a que termine. Sin él, el test lee el DOM viejo. Es el error número uno al pasar a Angular 21+.
- **`http.verify()`** falla si queda alguna *request* sin responder: así te enteras de *requests* que no esperabas.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `TestBed.configureTestingModule({ providers })` | Una mini-app con las dependencias que elijas (reales o *mocks*) | `NullInjectorError: No provider for …` |
| `fixture` (`componentRef.setInput`, `nativeElement`) | Crear el *component*, darle *inputs* y leer su DOM | Asignar `componentInstance.x = …` no funciona con `input()` |
| `await fixture.whenStable()` | Esperar a que Angular pinte (zoneless) | Lees el DOM antes de tiempo |
| `provideHttpClientTesting` + `HttpTestingController` | Simular el *backend* y comprobar cada *request* | Tests que dependen de un servidor, lentos y frágiles |
| `vi.fn()`, `vi.spyOn()` | *Mocks* y espías: qué se llamó y con qué | No sabes si se emitió el `output` o se llamó al *service* |
| `vi.useFakeTimers()` | Probar `debounceTime` o *timeouts* sin esperar | Tests que tardan lo que el *timer*, o *flaky* |
| *Harnesses* (CDK/Material) | Hablar con un `mat-select` sin conocer su DOM interno | Tests que se rompen al actualizar Material |
| Playwright (`getByRole`, `expect` con reintentos) | Probar la app real en un navegador real | Recorridos completos sin probar; `sleep` para "dar tiempo" |

### Dónde lo verás en Gastos

- **El *interceptor* de autenticación** (`core/auth/auth.interceptor.spec.ts`, módulo 82): el caso del ejemplo de arriba, con `HttpTestingController`: varios 401 a la vez → **un solo** *refresh*.
- **Unos *providers* comunes para los tests** (`src/app/testing.ts`, módulo 82): `proveedoresDeTest()` monta el `HttpClient` de test con los *interceptors* de verdad, un *router* vacío, Material sin animaciones y una *cache* de TanStack Query nueva para cada test.
- **El formulario de movimiento** (`features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.spec.ts`, módulo 82): tres *component tests*: el gasto se envía en negativo, sin datos no llama a la API, y los errores de validación de la API aparecen en su campo.
- **Los E2E** (`frontend/e2e/*.spec.ts` y `playwright.config.ts`, módulo 82): `webServer` arranca a la vez el *backend* E2E y el *frontend*, y hay recorridos de movimientos, tickets, importaciones, soporte y móvil.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un test de un <i>component</i> pasa en local y falla de vez en cuando en la CI. Usa <code>setTimeout(…, 100)</code> para "esperar a que pinte". ¿Qué cambiarías?</summary>

Quitar la espera fija: `await fixture.whenStable()` (espera exactamente lo necesario). Si hay *timers* de por medio (`debounceTime`), `vi.useFakeTimers()` y `vi.advanceTimersByTimeAsync()`. Una espera fija es la receta de un test *flaky*.
</details>

<details>
<summary>2. ¿Cómo pruebas que tu <i>interceptor</i> añade la <i>header</i> <code>Authorization</code> sin arrancar Django?</summary>

`provideHttpClient(withInterceptors([...]))` + `provideHttpClientTesting()`. Haces la *request* con `HttpClient`, `const r = ctrl.expectOne(url)` y compruebas `r.request.headers.get('Authorization')`. Luego `r.flush(...)` y `ctrl.verify()`.
</details>

<details>
<summary>3. ¿Qué probarías con E2E y qué con <i>component tests</i>?</summary>

E2E, pocos y críticos: que se puede entrar, crear un movimiento y verlo, con el *backend* real (prueban que CORS, *cookies* y permisos encajan). *Component tests*, muchos: cada estado de cada pantalla (vacío, cargando, error, 403), que son rápidos y fáciles de provocar con `HttpTestingController`.
</details>

<details>
<summary>4. En Playwright, ¿por qué <code>getByRole('button', { name: 'Guardar' })</code> y no <code>locator('.btn-primary')</code>?</summary>

Porque busca como lo haría un usuario (y un lector de pantalla): sobrevive a cambios de diseño y, si no encuentra el botón, a menudo es que le falta *accessibility* (un botón sin nombre). Las clases CSS cambian con el estilo.
</details>

> **Ahora sí, el detalle.** Qué probar (§1), Vitest en Angular 22 y qué pasó con Karma y Jest (§2), tests puros (§3), *services* (§4), HTTP e *interceptors* (§5), *components* (§6), *harnesses* (§7), *router* (§8), *forms* (§9), tiempo y *marble testing* (§10), *snapshots* (§11), Playwright de principio a fin (§12) y la contraprueba de las fronteras de la arquitectura con ESLint (§13).

---

## 1. Qué probar en el *frontend*

| Tipo | Qué | Herramienta |
|---|---|---|
| ***Unit tests*** | Funciones puras (`aParams`, `destinoSeguro`, `erroresDelServidor`), *pipes*, *validators* | Vitest |
| ***Services*** | *Stores*, *services* de API, *interceptors* | Vitest + `TestBed` + `HttpTestingController` |
| ***Components*** | Lo que el usuario ve y hace: pinta datos, reacciona a clics, muestra errores | Vitest + `TestBed` (+ *harnesses*) |
| **E2E** | Flujos críticos completos contra la app real (login, crear un gasto, subir un ticket) | Playwright |

Prueba **comportamiento** (qué ve y qué puede hacer el usuario), no detalles internos (qué método privado se llama).

## 2. Vitest en Angular 22

```bash
ng test                  # modo watch
ng test --watch=false    # una pasada (CI)
ng test --coverage       # cobertura (instala @vitest/coverage-v8)
```

El *builder* `@angular/build:unit-test` compila con el mismo esbuild que la app y ejecuta Vitest (con `jsdom` como DOM simulado). Los tests son archivos `*.spec.ts` junto al código. La API es la de Vitest: `describe`, `it`, `expect`, `vi.fn()`, `vi.spyOn()`, `vi.useFakeTimers()`… disponibles como globales.

> **Modo navegador** (*browser mode*): para probar en un navegador real (Chromium vía Playwright), `ng add @vitest/browser-playwright` y `ng test --browsers=chromium`. Más lento, más fiel.

> 📝 **Karma y Jasmine**: era la pila por defecto hasta Angular 20 y está ***deprecated*** (Karma ya no se mantiene). En proyectos existentes seguirás viendo `jasmine.createSpy`, `spyOn(...).and.returnValue`, `fakeAsync`/`tick`. Para migrar: `ng g @schematics/angular:refactor-jasmine-vitest` (experimental) convierte la sintaxis más común de Jasmine a Vitest.

> 📝 **¿Y Jest?** Jest es otro *runner* de tests de JavaScript (de Meta), muy usado en React y en muchos proyectos Angular entre 2019 y 2024, cuando Karma era lento. Su API es casi la misma que la de Vitest (`describe`, `it`, `expect`, `jest.fn()` ↔ `vi.fn()`). En Angular, el *builder* experimental de Jest del CLI se marcó como obsoleto en la v21 y **se elimina en la v22** ([angular-cli#31617](https://github.com/angular/angular-cli/pull/31617)): en un proyecto nuevo no hay motivo para elegirlo. Si llegas a un proyecto que lo usa (normalmente con `jest-preset-angular`), lo que sabes de Vitest te vale casi tal cual, y la migración a Vitest es sobre todo cambiar `jest.` por `vi.` y la configuración.

## 3. Funciones y pipes: tests puros

```ts
import { aParams } from './catalogo-api';

describe('aParams', () => {
  it('omite vacíos y repite arrays como django-filter espera', () => {
    expect(aParams({ search: 'dune', genero: [1, 2], vacio: '', x: undefined, page: 2 }).toString())
      .toBe('search=dune&genero=1&genero=2&page=2');
  });
});

describe('TamanoArchivoPipe', () => {
  const pipe = new TamanoArchivoPipe();
  it.each([[512, '512 B'], [2048, '2 KB'], [5 * 1024 * 1024, '5 MB']])('%d → %s', (bytes, esperado) => {
    expect(pipe.transform(bytes)).toBe(esperado);
  });
});
```

## 4. *Services* y *stores*

```ts
describe('CarritoReservas', () => {
  let carrito: CarritoReservas;
  beforeEach(() => (carrito = TestBed.inject(CarritoReservas)));     // @Service() va al root injector: TestBed lo crea sin providers

  it('no duplica libros', () => {
    carrito.anadir(libro(1));
    carrito.anadir(libro(1));
    expect(carrito.total()).toBe(1);                                    // las signals se leen directamente
  });
});
```

Dependencias simuladas (*mocks*) con `providers`:

```ts
TestBed.configureTestingModule({
  providers: [
    { provide: HogaresApi, useValue: { listar: vi.fn(() => of([hogar(1), hogar(2)])), crear: vi.fn() } },
    { provide: Almacenamiento, useClass: AlmacenamientoMemoria },
  ],
});
```

Y el test que lo usa (el `HogarStore` de Gastos, módulo 54, llama a `HogaresApi.listar()` en `cargar()`):

```ts
it('cargar pide la lista una vez y la guarda', async () => {
  const api = TestBed.inject(HogaresApi);           // el objeto falso de useValue
  const store = TestBed.inject(HogarStore);
  await store.cargar();
  expect(api.listar).toHaveBeenCalledTimes(1);
  expect(store.hogares()).toHaveLength(2);
});
```

| Pieza | Qué hace |
|---|---|
| `vi.fn(impl?)` | Una función falsa que apunta sus llamadas (y, si le pasas una, ejecuta `impl`) |
| `vi.spyOn(obj, 'metodo')` | Espía un método **real**: sigue funcionando, salvo que le pongas `.mockImplementation()`, `.mockReturnValue()` o `.mockResolvedValue()` |
| `.mockReturnValue(v)` / `.mockResolvedValue(v)` | Cambia lo que devuelve (`v`, o una `Promise` de `v`) |
| `expect(f).toHaveBeenCalledWith(…)` / `toHaveBeenCalledTimes(n)` | Las comprobaciones: con qué se llamó y cuántas veces |

## 5. HTTP e *interceptors*

```ts
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { USUARIO_DE_PRUEBA } from '../../testing/sesion';

describe('authInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([erroresInterceptor, authInterceptor])),
        provideHttpClientTesting(),                                     // sustituye el backend real
      ],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthStore).establecerSesion('viejo', USUARIO_DE_PRUEBA); // testing/sesion.ts
  });

  afterEach(() => ctrl.verify());                                       // ninguna petición sin responder

  it('tres 401 simultáneos → un solo refresh y reintento con el token nuevo', () => {
    const urls = ['/api/v1/a/', '/api/v1/b/', '/api/v1/c/'];
    urls.forEach((u) => http.get(u).subscribe());

    urls.forEach((u) => {
      const r = ctrl.expectOne(u);
      expect(r.request.headers.get('Authorization')).toBe('Bearer viejo');
      r.flush({ type: 'no_autenticado' }, { status: 401, statusText: 'Unauthorized' });
    });

    const refrescos = ctrl.match('/api/v1/auth/refresh/');
    expect(refrescos).toHaveLength(1);                                  // 🔑 uno solo
    refrescos[0].flush({ access: 'nuevo' });

    urls.forEach((u) => {
      const r = ctrl.expectOne(u);
      expect(r.request.headers.get('Authorization')).toBe('Bearer nuevo');
      r.flush({});
    });
  });
});
```

| Método de `HttpTestingController` | Qué hace |
|---|---|
| `expectOne(url)` | Exactamente una; si hay 0 o 2, falla. La retira de la lista pendiente |
| `match(url)` | Devuelve las que haya (0, 1 o varias) sin fallar: para contarlas. También las retira |
| `expectNone(url)` | Falla si hay alguna |
| `verify()` | Falla si queda alguna sin responder |

Por eso el test usa `match` para el *refresh*: con `expectOne`, dos *refresh* también fallarían, pero con un mensaje menos claro que `toHaveLength(1)`.

> 🔎 Este test (y otros tres: *refresh* rechazado → sesión cerrada **sin** `POST /auth/logout/` (`ctrl.expectNone`); 400 → `ErrorApi` con errores por campo; y el orden de *interceptors* equivocado, que deja de refrescar) se ha ejecutado contra el código del módulo 51 con Angular 22 y Vitest 5: pasan. Los de varias pestañas (el cerrojo y el `BroadcastChannel`) están en `core/http/http.spec.ts` (módulo 51).

`httpResource` y los *resources* también pasan por `HttpTestingController`; después de responder, espera a que la app se estabilice: `await TestBed.inject(ApplicationRef).whenStable()`.

## 6. *Components*

```ts
describe('LibroCard', () => {
  it('muestra el título y emite reservar', async () => {
    const fixture = TestBed.createComponent(LibroCard);
    fixture.componentRef.setInput('libro', libro(7, { titulo: 'Dune', ejemplares_disponibles: 2 }));   // inputs signal
    await fixture.whenStable();                                        // zoneless: esperar al render

    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('h3')?.textContent).toContain('Dune');

    const reservado = vi.fn();
    fixture.componentInstance.reservar.subscribe(reservado);           // outputs
    el.querySelector('button')!.click();
    expect(reservado).toHaveBeenCalledWith(7);
  });

  it('desactiva el botón si no hay ejemplares', async () => {
    const fixture = TestBed.createComponent(LibroCard);
    fixture.componentRef.setInput('libro', libro(1, { ejemplares_disponibles: 0 }));
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('button').disabled).toBe(true);
    expect(fixture.nativeElement.classList).toContain('agotado');      // clase del host
  });
});
```

- **Zoneless**: no hay `fixture.detectChanges()` automático tras cambios asíncronos; usa `await fixture.whenStable()` (o `fixture.detectChanges()` tras cambios síncronos).
- `componentRef.setInput()` para *inputs* (funciona con `input()`), no asignar la propiedad.
- Busca elementos como lo haría el usuario: por texto, rol o `data-testid`, no por clases de estilo que cambian:
  ```ts
  const boton = [...el.querySelectorAll('button')].find((b) => b.textContent?.includes('Reservar'))!;
  const otro = el.querySelector('[data-testid="reservar"]');
  ```
  Para `getByRole` y `getByText` en *component tests* existe Angular Testing Library (`@testing-library/angular`); en el curso usamos `querySelector` con etiquetas semánticas, y `getByRole` en los E2E (§12.4).
- Para *components* con dependencias (*services*, HTTP), provee *mocks* o `HttpTestingController`.

Qué usar para que se pinte:

| | Qué hace | Cuándo |
|---|---|---|
| `await fixture.whenStable()` | Espera a la *change detection* y a lo asíncrono pendiente | El caso normal: tras `setInput`, un clic o un `flush` |
| `fixture.detectChanges()` | Pinta **ahora**, de forma síncrona; no espera a nada | Para leer un estado intermedio ("Cargando…") y, obligatorio, con *fake timers* (§10) |
| `await TestBed.inject(ApplicationRef).whenStable()` | Lo mismo que el primero, sin `fixture` | Tests de *services* con `httpResource` (§5) |

### Probar un *component* dentro de un *host*

Para probar la proyección de contenido (*content projection*) o la interacción con el padre, crea un *component* de prueba:

```ts
@Component({
  imports: [Tarjeta],
  template: `<app-tarjeta><h2 tarjeta-titulo>Título</h2><p>Cuerpo</p></app-tarjeta>`,
})
class Host {}

it('proyecta el título en la cabecera', async () => {
  const f = TestBed.createComponent(Host);
  await f.whenStable();
  expect(f.nativeElement.querySelector('header h2').textContent).toBe('Título');
});
```

## 7. *Component harnesses* (Material/CDK)

Interactuar con un `mat-select` o un `mat-paginator` buscando su DOM interno es frágil. Los *harnesses* ofrecen una API estable:

```ts
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { HttpTestingController } from '@angular/common/http/testing';
import { MatPaginatorHarness } from '@angular/material/paginator/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { responder } from '../../testing/responder';   // espera la request, hace flush y la devuelve (módulo 50)

it('cambia de página', async () => {
  const http = TestBed.inject(HttpTestingController);
  const fixture = TestBed.createComponent(TablaGastos);
  const loader = TestbedHarnessEnvironment.loader(fixture);
  const pagina2 = { count: 40, next: null, previous: '…', results: [] };

  const paginador = await loader.getHarness(MatPaginatorHarness);
  const siguiente = paginador.goToNextPage();              // sin await (la nota de abajo)
  const req = await responder(http, '/api/v1/gastos/', pagina2);
  await siguiente;
  expect(req.params.get('page')).toBe('2');

  const select = await loader.getHarness(MatSelectHarness.with({ selector: '[formField]' }));
  await select.open();
  await select.clickOptions({ text: 'Supermercado' });
});
```

Puedes escribir *harnesses* para tus propios *components* extendiendo `ComponentHarness`.

> ⚠️ **El orden de arriba no es un capricho** (comprobado con la tabla del catálogo, módulo 55): cada acción de un *harness* (`goToNextPage()`, `click()`…) termina esperando a que la app esté **estable**, y una *request* de `httpResource` sin responder la mantiene inestable (módulo 50). Con `await paginador.goToNextPage()` seguido de `expectOne(…).flush(…)`, el test **se queda colgado**: el `await` espera a la *response* y la *response* espera al `await`. Por eso se lanza la acción sin `await`, se responde y después se espera, como en la tabla del catálogo:
>
> ```ts
> const siguiente = paginador.goToNextPage();      // sin await
> const req = await responder(http, '/api/v1/libros/', pagina2);   // el helper del módulo 50
> await siguiente;
> expect(req.params.get('page')).toBe('2');
> ```

## 8. Router

`RouterTestingHarness` monta un `<router-outlet>` de prueba, navega y devuelve la instancia del *component* de la ruta:

```ts
import { RouterTestingHarness } from '@angular/router/testing';

it('los query params llegan como inputs (con valores por defecto si faltan)', async () => {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: 'catalogo', component: CatalogoPage }], withComponentInputBinding())],
  });
  const harness = await RouterTestingHarness.create();
  const pagina = await harness.navigateByUrl('/catalogo?search=dune&page=2', CatalogoPage);
  expect(pagina['page']()).toBe(2);               // ['page']: el input es protected; los corchetes lo saltan en el test
  await harness.navigateByUrl('/catalogo', CatalogoPage);
  expect(pagina['page']()).toBe(1);                // 🔎 sin el fallback en el transform sería NaN (módulo 50)
});
```

Los *guards* funcionales se prueban como funciones, dentro de un *injection context* (usan `inject`):

```ts
it('sin sesión, el guard manda al login con next', () => {
  TestBed.configureTestingModule({ providers: [provideRouter([])] });
  const estado = { url: '/prestamos' } as RouterStateSnapshot;      // solo usa state.url
  const r = TestBed.runInInjectionContext(() => autenticadoGuard({} as ActivatedRouteSnapshot, estado));
  expect(r).toBeInstanceOf(RedirectCommand);                         // módulo 50
  expect((r as RedirectCommand).redirectTo.toString()).toBe('/login?next=%2Fprestamos');
});
```

## 9. *Forms*

Con Signal Forms, el *form* es un objeto con signals: se prueba sin DOM o con él. El ejemplo es el `FormularioGasto` del módulo 53, con un `action` que llama a `GastosApi.crear`:

```ts
import { submit } from '@angular/forms/signals';

const apiFalsa = { crear: vi.fn() };
beforeEach(() => TestBed.configureTestingModule({ providers: [{ provide: GastosApi, useValue: apiFalsa }] }));

it('no envía si hay errores y asigna los errores del servidor a sus campos', async () => {
  const fx = TestBed.createComponent(FormularioGasto);
  await fx.whenStable();
  const c = fx.componentInstance;

  // con DOM: enviar vacío y leer el mensaje
  fx.nativeElement.querySelector('form').dispatchEvent(new Event('submit', { cancelable: true }));
  await fx.whenStable();
  expect(c.f.comercio().touched()).toBe(true);
  expect(fx.nativeElement.textContent).toContain('El comercio es obligatorio');

  // sin DOM: rellenar el modelo y llamar a submit, como lo haría el formulario
  c.modelo.update((g) => ({ ...g, comercio: 'Mercadona', lineas: [linea('Pan', 2, 1.5)] }));
  apiFalsa.crear.mockReturnValue(throwError(() => new ErrorApi(400, 'validacion', '', { 'lineas.0.precio': ['Raro'] })));
  await submit(c.f);
  expect(c.f.lineas[0].precio().errors()[0].message).toBe('Raro');
});
```

## 10. Tiempo y RxJS

***Timers*** con Vitest (en lugar de `fakeAsync`/`tick`, que requieren Zone.js):

```ts
afterEach(() => vi.useRealTimers());

it('busca 300 ms después de dejar de escribir', async () => {
  vi.useFakeTimers();                                   // ANTES de crear el componente
  const fx = TestBed.createComponent(BuscadorAutores);
  fx.detectChanges();
  fx.componentInstance.termino.set('her');
  fx.detectChanges();                                   // ejecuta el effect de toObservable
  await vi.advanceTimersByTimeAsync(299);
  ctrl.expectNone((r) => r.url.includes('/autores/'));
  await vi.advanceTimersByTimeAsync(1);
  ctrl.expectOne((r) => r.params.get('search') === 'her').flush([]);
});
```

> 🔎 **Comprobado:** con temporizadores falsos (*fake timers*), `await fixture.whenStable()` **se queda colgado** (el planificador *zoneless* de Angular espera a un temporizador que nadie avanza) y, si activas los *fake timers* **después** de crear el *component*, la *request* nunca llega. La receta que funciona: `vi.useFakeTimers()` antes de `createComponent`, `fixture.detectChanges()` tras cada cambio y `vi.advanceTimersByTimeAsync()`. Y `vi.useRealTimers()` en `afterEach`: si un test falla con los *fake timers* activos, contamina a los siguientes.

***Marble testing*** para lógica de RxJS (sin esperar tiempo real). La leyenda de los diagramas:

- `-`: un *frame* (1 ms virtual) sin nada. Una letra: un valor (también ocupa un *frame*). `|`: completa. `#`: error. `(ab)`: dos valores en el mismo *frame*.
- `^` y `!` (en `expectSubscriptions`): cuándo se suscribe y cuándo se cancela.
- Los espacios se ignoran: sirven para alinear.
- `hot`: emite aunque nadie escuche (las teclas del usuario). `cold`: empieza de cero en cada suscripción (una *request*).

```ts
import { TestScheduler } from 'rxjs/testing';

it('switchMap cancela la búsqueda anterior', () => {
  new TestScheduler((a, b) => expect(a).toEqual(b)).run(({ cold, hot, expectObservable }) => {
    const terminos = hot('  -a--b-------|');
    const respuesta = (t: string) => cold('---r|', { r: `res:${t}` });
    const resultado = terminos.pipe(switchMap((t) => respuesta(t)));
    expectObservable(resultado).toBe('-------x----|', { x: 'res:b' });   // la de "a" se canceló
  });
});
```

```
terminos:   -a--b-------|
resp(a):     ---r|          ← cancelada en el frame 4, al llegar b
resp(b):        ---r|
resultado:  -------x----|
```

`expectSubscriptions(obs.subscriptions)` comprueba **cuándo** se suscribió y se canceló cada *request* (`'-^--!'`). Es la forma más directa de demostrar que `switchMap` cancela y `mergeMap` no.

## 11. *Snapshots*

```ts
expect(fixture.nativeElement.querySelector('table').outerHTML).toMatchInlineSnapshot();   // la 1ª vez se escribe sola
```

Útiles para detectar cambios no deseados en salidas complejas (un PDF, un CSV, el HTML de una tabla). Con moderación: un *snapshot* que cambia en cada *commit* se acepta sin mirar y deja de proteger.

## 12. E2E con Playwright, paso a paso

Los tests anteriores prueban piezas sueltas en un DOM simulado (jsdom). Un test **end-to-end** abre un **navegador de verdad** (Chromium, Firefox o WebKit), carga la app como lo haría un usuario y hace clic, escribe y comprueba lo que se ve. Playwright es la herramienta recomendada hoy para eso: la mantiene Microsoft, trae su propio *runner* (`@playwright/test`) y resuelve los dos problemas clásicos de los E2E:

- **Espera automática** (*auto-waiting*): antes de hacer clic en un botón, Playwright espera a que exista, sea visible, esté habilitado y no se mueva. Y las *assertions* (`await expect(…).toBeVisible()`) **reintentan** hasta que se cumplen o se acaba el tiempo (5 s por defecto). No hace falta `sleep`.
- **Aislamiento** (*isolation*): cada test recibe un *contexto* de navegador nuevo (como una ventana de incógnito: sin *cookies*, sin `localStorage`). Un test no puede romper al siguiente.

### 12.1 Instalar

En un proyecto Angular ya creado, dos formas:

```bash
# A) El asistente: pregunta TypeScript/JavaScript, nombre de la carpeta (pon "e2e"),
#    si quieres un workflow de GitHub Actions y si descarga los navegadores
npm init playwright@latest

# B) A mano (lo que hace el asistente, sin ejemplos de relleno)
npm i -D @playwright/test
npx playwright install chromium          # solo Chromium (~150 MB); sin argumento, los tres navegadores
npx playwright install --with-deps chromium   # en Linux/CI: también las librerías del sistema
npx playwright --version                 # Version 1.64.x
```

En el **contenedor de desarrollo** (módulo 00) Chromium y sus librerías ya están: la *image* los instala con la versión de Playwright del proyecto (`PLAYWRIGHT_VERSION` en `.devcontainer/Dockerfile`), así que ahí te saltas el `playwright install`. Si actualizas `@playwright/test`, cambia esa versión y reconstruye el contenedor (**Dev Containers: Rebuild Container**).

Fuera del contenedor, los navegadores **no** van en `node_modules`: se descargan en una *cache* de tu usuario (`~/Library/Caches/ms-playwright` en macOS, `~/.cache/ms-playwright` en Linux). Cada versión de Playwright necesita **sus** versiones de navegador: después de actualizar el paquete, vuelve a ejecutar `npx playwright install`.

Añade al `.gitignore`:

```gitignore
/test-results/
/playwright-report/
/playwright/.cache/
```

### 12.2 Configurar

```ts
// playwright.config.ts (en la raíz del proyecto Angular)
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true, // también los tests de un mismo archivo (por defecto, solo los archivos van en paralelo)
  retries: process.env['CI'] ? 1 : 0, // en CI, un reintento para fallos esporádicos
  reporter: process.env['CI'] ? 'github' : 'list',
  use: {
    baseURL: 'http://localhost:4200', // page.goto('/login') → http://localhost:4200/login
    locale: 'es-ES', // fechas e importes como los verá tu usuario
    timezoneId: 'Europe/Madrid',
    trace: 'retain-on-failure', // si falla: DOM, red y consola paso a paso
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'movil', use: { ...devices['Pixel 7'] } }, // tamaño, táctil y user agent de un móvil
  ],   // cada project ejecuta TODOS los tests: con estos dos, cada test corre dos veces (--project=chromium, uno)
  webServer: {
    command: 'npx ng serve --port 4200', // Playwright lo arranca y espera a que responda
    url: 'http://localhost:4200',
    reuseExistingServer: !process.env['CI'], // en local, si ya tienes ng serve abierto, lo usa
    timeout: 120_000,
  },
});
```

Con `webServer`, `npx playwright test` arranca la app, ejecuta los tests y la para. Si necesitas también el *backend*, `webServer` acepta una lista (el proyecto final lo hace así, módulo 82).

### 12.3 Anatomía de un test

```ts
// e2e/login-simulado.spec.ts
import { expect, test } from '@playwright/test';

test.describe('login con la API simulada', () => {
  test.beforeEach(async ({ page }) => {
    // al arrancar, la app intenta renovar la sesión: sin sesión, la API responde 401
    await page.route('**/api/v1/auth/refresh/', (route) =>
      route.fulfill({ status: 401, json: { type: 'no_autenticado', title: 'Sin sesión' } }),
    );
  });

  test('demasiados intentos (429) muestra el aviso', async ({ page }) => {
    await page.route('**/api/v1/auth/login/', (route) =>
      route.fulfill({ status: 429, json: { type: 'throttled', title: 'Demasiadas peticiones' } }),
    );
    await page.goto('/login');
    await page.getByLabel('Email').fill('ana@example.com');
    await page.getByLabel('Contraseña').fill('una-clave-cualquiera');
    await page.getByRole('button', { name: 'Entrar' }).click();
    await expect(page.getByRole('alert')).toHaveText(/Demasiados intentos/);
  });

  test('la petición de login lleva el email y la contraseña', async ({ page }) => {
    await page.route('**/api/v1/auth/login/', (route) =>
      route.fulfill({ status: 401, json: { type: 'credenciales', title: 'No' } }),
    );
    await page.goto('/login');
    await page.getByLabel('Email').fill('ana@example.com');
    await page.getByLabel('Contraseña').fill('una-clave-cualquiera');
    const peticion = page.waitForRequest('**/api/v1/auth/login/');
    await page.getByRole('button', { name: 'Entrar' }).click();
    expect((await peticion).postDataJSON()).toEqual({
      email: 'ana@example.com',
      password: 'una-clave-cualquiera',
    });
    await expect(page.getByRole('alert')).toHaveText('Email o contraseña incorrectos.');
  });
});
```

Pieza a pieza:

- **`test(nombre, async ({ page }) => …)`**: `page` es un *fixture* (no el `fixture` de `TestBed`: en Playwright, algo que el *runner* prepara y entrega al test por su nombre): Playwright crea una pestaña nueva para cada test y la cierra al acabar. Hay otros (`context`, `browser`, `request` para llamar a la API directamente).
- **`test.describe`** agrupa; **`test.beforeEach`** se ejecuta antes de cada test del grupo.
- **Todo lleva `await`**: cada acción habla con el navegador. Olvidar un `await` en un `expect` hace que el test termine antes de comprobar nada (y pase en verde).
- **`page.route(patrón, manejador)`** intercepta las *requests* que hace la página. Con `route.fulfill` respondes tú: **la API ni siquiera tiene que estar arrancada**. Así se prueban casos difíciles de provocar con el *backend* real (un 429, un 500, una *response* lenta) en un segundo. Con `route.continue()` la dejas pasar, y con `route.abort()` simulas que no hay red.
- **`page.waitForRequest`** / **`waitForResponse`**: se crean **antes** de la acción que dispara la *request* (si no, la *request* puede ocurrir antes de que empieces a esperarla) y se esperan después.

Estos dos tests están **comprobados** contra la app del proyecto final con Playwright 1.64: pasan en ~1 s cada uno sin *backend*.

### 12.4 Localizar elementos

Un *locator* describe **cómo encontrar** un elemento; no lo busca hasta que haces algo con él (y entonces espera a que aparezca). Por orden de preferencia:

| Locator | Encuentra | Ejemplo |
|---|---|---|
| `getByRole(rol, { name })` | Por su rol accesible y su nombre (lo que leería un lector de pantalla) | `getByRole('button', { name: 'Guardar' })`, `getByRole('link', { name: 'Movimientos' })`, `getByRole('heading', { name: 'Movimientos' })`, `getByRole('combobox', { name: 'Cuenta' })` |
| `getByLabel(texto)` | Campos de *form* por su *label* | `getByLabel('Importe (€)')` |
| `getByPlaceholder`, `getByText`, `getByAltText`, `getByTitle` | Por lo que se ve | `getByText('Lista para revisar')` |
| `getByTestId(id)` | Atributo `data-testid` | Para lo que no tiene rol ni texto estable (último recurso) |
| `locator('css=…')` | Selector CSS | Casi nunca: las clases cambian con el diseño (y las de Material son internas) |

```ts
const dialogo = page.getByRole('dialog');                         // encadenar: buscar DENTRO del diálogo
await dialogo.getByLabel('Concepto').fill('Cena');
const fila = page.getByRole('listitem').filter({ hasText: 'Mercadona' });   // filtrar
await fila.getByRole('button', { name: 'Borrar' }).click();
page.getByRole('button', { name: /Importar \d+ movimientos/ });    // nombre con expresión regular
page.getByText('Completada', { exact: true });                     // texto exacto, no "contiene"
```

- **Son estrictos**: si un *locator* encuentra **dos** elementos y le pides `click()`, el test falla ("strict mode violation") en lugar de hacer clic en uno al azar. Afina con `filter`, encadenando, o con `.first()` si de verdad te vale cualquiera.
- ***Components* de Material**: un `mat-select` es un `combobox`; sus opciones aparecen en un panel fuera del *component*, así que se buscan en `page`: `await page.getByRole('combobox', { name: 'Cuenta' }).click(); await page.getByRole('option', { name: 'Cuenta común' }).click();`. Un `mat-button-toggle` es un `radio`, un `mat-slide-toggle` es un `switch`.
- **Si `getByRole` no encuentra algo que ves**, probablemente le falta *accessibility* (un icono-botón sin `aria-label`, un campo sin `<mat-label>`): arréglalo en la app, no en el test.

### 12.5 Acciones y *assertions*

```ts
await page.goto('/hogares/1/movimientos');
await locator.click();                       // también dblclick(), hover()
await locator.fill('18.40');                 // vacía y escribe (en inputs y textareas)
await locator.press('Enter');                // una tecla; page.keyboard.press('Escape') para la página
await locator.check();                       // checkbox o radio
await locator.selectOption('mensual');       // <select> nativo
await page.locator('input[type=file]').setInputFiles('e2e/fixtures/ticket.png');   // subir archivos
```

Las *assertions* **web** (sobre la página) reintentan solas hasta 5 s:

| Aserción | Comprueba |
|---|---|
| `toBeVisible()` / `toBeHidden()` | Que se ve / que no está o no se ve |
| `toHaveText(t)` / `toContainText(t)` | Texto exacto / que contiene (acepta *regex*) |
| `toHaveValue(v)` | Valor de un campo |
| `toBeEnabled()` / `toBeDisabled()` / `toBeChecked()` | Estado de controles |
| `toHaveCount(n)` | Cuántos elementos encuentra el *locator* (`0`: ninguno) |
| `toHaveURL(regex)` / `toHaveTitle(t)` | La URL o el título de la página |
| `.not.` | La negación de cualquiera: `expect(boton).not.toBeVisible()` |

```ts
await expect(page.getByRole('alert')).toHaveText(/Demasiados intentos/);
await expect(ticket).toContainText('Listo', { timeout: 30_000 });   // más tiempo para algo lento (OCR)
expect(peticiones).toBe(0);    // aserción "normal" (sin await): sobre un valor, NO reintenta
```

La diferencia importa: `expect(await locator.textContent()).toBe('Listo')` lee el texto **una vez** y falla si la app aún no lo había pintado; `await expect(locator).toHaveText('Listo')` espera a que lo pinte. Usa siempre la segunda forma para lo que hay en la página.

### 12.6 No escribas los tests a ciegas: *codegen*

```bash
npx ng serve --host 0.0.0.0                       # en una terminal
npx playwright codegen http://localhost:4200      # en otra
```

Se abre un navegador y una ventana con código: todo lo que haces (clics, escribir) se convierte en líneas de test con los *locators* recomendados, y con los botones de la barra puedes añadir aserciones ("assert visibility", "assert text"). Copia el resultado a un `.spec.ts` y **límpialo**: *codegen* es un punto de partida, no el test final (no sabe qué es importante comprobar).

### 12.7 Ejecutar y depurar

```bash
npx playwright test                         # todos, sin ventana (headless)
npx playwright test e2e/login-simulado.spec.ts   # un archivo
npx playwright test -g "429"                # los que contienen "429" en el nombre
npx playwright test --project=movil         # un solo proyecto
npx playwright test --headed                # viendo el navegador
npx playwright test --ui                    # modo UI: lista de tests, línea de tiempo, DOM de cada paso, "watch"
npx playwright test --debug                 # paso a paso con el inspector
npx playwright show-report                  # el informe HTML de la última ejecución
```

En el código: `test.only(...)` ejecuta solo ese test (no lo subas: en CI, `forbidOnly` lo prohíbe si lo configuras) y `await page.pause()` detiene el test y abre el inspector en ese punto.

**Cuando un test falla**, Playwright deja en `test-results/<test>/`:

- una **captura** de la página en el momento del fallo;
- `error-context.md`: el error y el **árbol de accesibilidad** de la página, con los roles y nombres de todo lo que había. Es lo primero que hay que leer: por ejemplo, si buscabas `getByRole('button', { name: /nómina/i })` y el árbol dice `button "NOMINA 2.150,00 €"`, el problema es la tilde, no la app;
- `trace.zip`: `npx playwright show-trace test-results/…/trace.zip` abre una línea de tiempo con cada acción, el DOM antes y después, la red y la consola.

### 12.8 Reutilizar: *helpers* y *fixtures* propios

Casi todos los tests empiezan entrando en la app. Para no repetirlo, una función (`entrar(page)`, módulo 82) o, mejor, un ***fixture* propio**:

```ts
// e2e/fixtures.ts
import { test as base, expect, Page } from '@playwright/test';

/** Un fixture propio: cualquier test que pida `conSesion` recibe una página ya dentro de la app. */
export const test = base.extend<{ conSesion: Page }>({
  conSesion: async ({ page }, use) => {
    await page.goto('/login');
    await page.getByLabel('Email').fill('demo@example.com');
    await page.getByLabel('Contraseña').fill('demo12345-demo');
    await page.getByRole('button', { name: 'Entrar' }).click();
    await expect(page).toHaveURL(/\/hogares\/\d+/);
    await use(page); // aquí se ejecuta el test
    // (después de use: limpieza, si hiciera falta)
  },
});
export { expect };
```

```ts
// e2e/con-fixture.spec.ts
import { expect, test } from './fixtures';

test('el resumen muestra las cuatro tarjetas del mes', async ({ conSesion: page }) => {
  for (const titulo of ['Gastos', 'Ingresos', 'Balance', 'Frente al mes anterior']) {
    await expect(page.getByText(titulo, { exact: true })).toBeVisible();
  }
});

test('filtrar movimientos por texto cambia la URL y la lista', async ({ conSesion: page }) => {
  await page.getByRole('link', { name: 'Movimientos' }).click();
  await page.getByRole('searchbox', { name: 'Buscar' }).fill('netflix');
  await expect(page).toHaveURL(/q=netflix/); // el filtro vive en la URL
  const filas = page.getByRole('button', { name: /NETFLIX/ });
  await expect(filas.first()).toBeVisible();
  await expect(page.getByRole('button', { name: /MERCADONA/ })).toHaveCount(0); // y el resto desaparece
});
```

El test solo **declara** lo que necesita (`conSesion`) y Playwright lo prepara. Estos dos necesitan el *backend* con datos de ejemplo (`manage.py seed`); comprobados contra el proyecto final.

> La receta de la documentación para no entrar en cada test es guardar la sesión una vez (`storageState`) y reutilizarla. Con *refresh tokens* que rotan **no funciona**: módulo 82 explica por qué.

### 12.9 ¿API simulada o *backend* real?

| | API simulada (`page.route`) | *Backend* real |
|---|---|---|
| Velocidad | ~1 s por test | Segundos (más el arranque) |
| Qué prueba | La interfaz: qué muestra con cada respuesta, qué envía | Que **todo encaja**: CORS, *cookies*, WebSocket, Celery, *permissions* |
| Casos raros (429, 500, red caída) | Triviales | Difíciles de provocar |
| Riesgo | Que tu simulación no se parezca a la API real | Datos compartidos entre tests, lentitud |

Lo razonable: **pocos** tests contra el *backend* real para los recorridos críticos (el módulo 82 monta un *backend* E2E con BD propia, Celery síncrono e IA falsa) y tests con la API simulada para los estados de error de la interfaz.

### 12.10 *Accessibility* automática

```bash
npm i -D @axe-core/playwright
```

```ts
import AxeBuilder from '@axe-core/playwright';

test('la página de login no tiene errores de accesibilidad graves', async ({ page }) => {
  await page.route('**/api/v1/auth/refresh/', (r) => r.fulfill({ status: 401, json: {} }));
  await page.goto('/login');
  await expect(page.getByRole('button', { name: 'Entrar' })).toBeVisible(); // analizar la página ya pintada
  const resultado = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  expect(resultado.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]); // si falla, dice qué regla
});
```

Comprobado: la página de *login* del proyecto final pasa sin violaciones WCAG 2 A/AA. axe detecta problemas automáticos (contraste, etiquetas, roles); no sustituye a probar con teclado y lector de pantalla (módulo 59).

### 12.11 En CI

> 🔎 **Comprobado** contra la biblioteca (`e2e/` en el *frontend*, Playwright 1.64): seis tests en ~36 s, cuatro de ellos con el *backend* real. Dos cosas que no salen en la documentación:
>
> - **El *throttling* del login** (5 por minuto, módulo 36) tumba una batería de E2E en paralelo que entra en cada test. Con `workers: 1` y pocos tests que entren de verdad (el resto, con `page.route`), cabe. Para muchos tests, el proyecto final usa un *backend* E2E con el límite relajado (módulo 82).
> - **Sin descarga de navegadores** (una CI cerrada, un contenedor sin salida a Internet), `launchOptions.executablePath` apunta a un Chromium ya instalado: `CHROME_PATH=/ruta/a/chrome npx playwright test`.
>
> Y la prueba de que sirven: al comentar el `onInvalid` del formulario de gasto (módulo 59), el E2E de gasto falla en `toBeFocused()` con una captura del momento.

En GitHub Actions: instalar dependencias, `npx playwright install --with-deps chromium`, `npx playwright test` y subir `playwright-report/` como artefacto si falla. El *job* completo, con PostgreSQL y el *backend*, está en el módulo 82.

---

## 13. Las fronteras de la arquitectura, también comprobadas

Los tests dicen si cada pieza hace lo que debe; no dicen si está **donde debe**. Una *page* que importa la *page* de otra *feature* o un *component* de `shared/` que inyecta un *store* de `core/` pasan todos los tests, y la arquitectura se va deshaciendo sin que nadie lo note. Por eso las fronteras del módulo 40 (§9) son otra comprobación más del proyecto, al lado de los tests:

```bash
npm run lint                  # las fronteras y las reglas de Angular (ESLint)
ng test --watch=false         # unitarios (Vitest)
npx playwright test           # E2E (§12)
```

En la CI se lanzan en ese orden: el *lint* es lo más rápido y lo que antes avisa. Y como cualquier comprobación, **se le hace contraprueba**: un cambio que la regla debe rechazar. Aquí, la administración enseñando la *page* de "Mis préstamos" (otra *feature*) y el selector de hogar de `shared/` usando el `HogarStore` de `core/`:

```diff
diff --git a/src/app/features/admin/pages/admin-page/admin-page.ts b/src/app/features/admin/pages/admin-page/admin-page.ts
index 901305a..2eca2f7 100644
--- a/src/app/features/admin/pages/admin-page/admin-page.ts
+++ b/src/app/features/admin/pages/admin-page/admin-page.ts
@@ -7,12 +7,13 @@ import { GraficoGeneros } from '../../components/grafico-generos/grafico-generos
 import { PanelPrestamos } from '../../components/panel-prestamos/panel-prestamos';
 import { AdminApi } from '../../services/admin-api';
 import { PrestamosStore } from '../../services/prestamos-store';
+import ListadoPrestamos from '../../../prestamos/pages/listado-prestamos/listado-prestamos';
 import { ConfigWidget } from '../../../../shared/interfaces/config-widget';
 import { APP_CONFIG } from '../../../../core/config';
 
 @Component({
   selector: 'app-admin-page',
-  imports: [Dashboard, PanelPrestamos, GraficoGeneros],
+  imports: [Dashboard, PanelPrestamos, GraficoGeneros, ListadoPrestamos],
   templateUrl: './admin-page.html',
 })
 export default class AdminPage {
diff --git a/src/app/shared/components/selector-hogar/selector-hogar.ts b/src/app/shared/components/selector-hogar/selector-hogar.ts
index 1eaea50..813c1bf 100644
--- a/src/app/shared/components/selector-hogar/selector-hogar.ts
+++ b/src/app/shared/components/selector-hogar/selector-hogar.ts
@@ -1,4 +1,5 @@
-import { Component, input, linkedSignal, output } from '@angular/core';
+import { Component, inject, input, linkedSignal, output } from '@angular/core';
+import { HogarStore } from '../../../core/hogar/hogar-store';
 import { Opcion } from '../../interfaces/opcion';
 
 @Component({
@@ -10,6 +11,7 @@ export class SelectorHogar {
   /** El que debe aparecer elegido de entrada (por ejemplo, el hogar activo de un store). */
   readonly inicialId = input<number | null | undefined>(null);
   readonly cambio = output<Opcion>();
+  private readonly store = inject(HogarStore);
 
   /** Escribible por el usuario, pero se recalcula cuando cambia la lista: conserva la selección
    * si el hogar sigue existiendo; si no, el primero. */
```

```console
$ npm run lint

Linting "frontend"...

…/frontend/src/app/features/admin/pages/admin-page/admin-page.ts
  10:30  error  page «admin» no puede importar page «prestamos» (reglas de dependencia del módulo 40)  boundaries/dependencies

…/frontend/src/app/shared/components/selector-hogar/selector-hogar.ts
  2:28  error  shared no puede importar core (reglas de dependencia del módulo 40)  boundaries/dependencies

✖ 2 problems (2 errors, 0 warnings)

Lint errors found in the listed files.
$ echo $?
1
```

Las dos reglas que lo frenan son las del módulo 40: una *feature* no importa otra (si dos necesitan lo mismo, sube a `shared/` o a `core/`), y `shared/` no conoce `core/` (el selector recibe los hogares por `input()` y avisa con `output()`; quien usa el *store* es su *page*, `GastosPage`). Deshaz los cambios (`git checkout -- src/app`) y `npm run lint` vuelve a estar en verde.

## ❌ Errores típicos

- `fixture.detectChanges()` y esperar que lo asíncrono se haya pintado (zoneless: `await whenStable()`).
- Asignar *inputs* como propiedades (`componentInstance.libro = …`) en vez de `setInput`.
- `fakeAsync`/`tick` en una app zoneless.
- Olvidar `ctrl.verify()` (*requests* inesperadas pasan desapercibidas).
- Buscar elementos por clases CSS.
- Mockearlo todo hasta que el test no prueba nada.
- E2E para todo (lentos y frágiles).
- En Playwright: `page.waitForTimeout(2000)` para "dar tiempo" (usa aserciones que esperan), `expect(await locator.textContent())` en vez de `await expect(locator).toHaveText()`, olvidar el `await` de un `expect`, o tests que dependen de lo que dejó el anterior.

---

## 🏋️ Ejercicio

1. Tests unitarios de `aParams`, `destinoSeguro`, `erroresDelServidor` y del pipe `tamanoArchivo`.
2. Tests de `AuthStore` + `authInterceptor`: los cuatro casos del módulo 51.
3. Tests de `LibroCard` (*inputs*, *outputs*, clase del *host*) y de `Tarjeta` con un *component* *host*.
4. Test de `TablaGastos` con `MatPaginatorHarness` y `HttpTestingController`.
5. Test del buscador con *fake timers* y un *marble test* de `switchMap`.
6. Tres tests E2E con Playwright (login, crear gasto, accesibilidad) contra el *stack* en Docker.

> En la biblioteca de prácticas, `TablaGastos` es la `TablaLibros` del módulo 55, y el *stack* es el de desarrollo (Django en :8000 + `ng serve`): el de Docker llega en el módulo 64.
<details>
<summary>Solución</summary>

Mucho de esto ya existía de módulos anteriores (`tamanoArchivo` en `pipes.spec.ts`, `destinoSeguro` en el 60, `LibroCard` con su clase de *host* en el 40, `Tarjeta` con proyección en el 42, el buscador con *fake timers* en el 46). Aquí se completa lo que faltaba.

**1. Funciones puras.** `aParams` con los casos límite (el `0` se conserva, `false` no viaja):

```ts
// core/http/http.spec.ts
describe('aParams', () => {
  it('módulo 62: conserva el 0 y los números; quita false, null, undefined y ""', () => {
    const p = aParams({ page: 0, min: 5, search: '', disponible: false, a: null, b: undefined, x: true });
    expect(p.toString()).toBe('page=0&min=5&x=true');
  });
  // … (y el test que ya había)
});
```

`erroresDelServidor`, que hasta ahora solo se probaba de rebote desde el formulario de libros:

```ts
// core/forms/errores-servidor.spec.ts
import { Injector, runInInjectionContext, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { form } from '@angular/forms/signals';
import { ErrorApi } from '../http/errores';
import { erroresDelServidor } from './errores-servidor';

/** Módulo 62: el traductor de errores de la API (módulo 38) a errores de Signal Forms. */
describe('erroresDelServidor', () => {
  const crearFormulario = () =>
    runInInjectionContext(TestBed.inject(Injector), () =>
      form(signal({ titulo: '', lineas: [{ precio: 0 }, { precio: 0 }] })),
    );

  it('cada error va a su campo, también los anidados ("lineas.1.precio")', () => {
    const f = crearFormulario();
    const e = new ErrorApi(400, 'validacion', 'Los datos enviados no son válidos.', {
      titulo: ['Obligatorio.'],
      'lineas.1.precio': ['Debe ser positivo.', 'Máximo 2 decimales.'],
    });
    const errores = erroresDelServidor(e, f);
    expect(errores.map((x) => [x.message, x.fieldTree])).toEqual([
      ['Obligatorio.', f.titulo],
      ['Debe ser positivo.', f.lineas[1].precio],
      ['Máximo 2 decimales.', f.lineas[1].precio],
    ]);
  });

  it('non_field_errors y campos que el formulario no tiene → al formulario raíz', () => {
    const f = crearFormulario();
    const e = new ErrorApi(400, 'validacion', '…', {
      non_field_errors: ['Ya existe un libro con ese ISBN.'],
      campo_que_no_existe: ['¿?'],
    });
    expect(erroresDelServidor(e, f).every((x) => x.fieldTree === f)).toBe(true);
  });

  it('un error que no es de validación (403, 500, sin conexión) da un único error general', () => {
    const f = crearFormulario();
    expect(erroresDelServidor(new ErrorApi(403, 'sin_permiso', 'No tienes permiso.'), f)).toEqual([
      { kind: 'servidor', message: 'No tienes permiso.' },
    ]);
    expect(erroresDelServidor(new TypeError('x'), f)).toEqual([
      { kind: 'servidor', message: 'No se pudo guardar' },
    ]);
  });
});
```

**2. `AuthStore` + `authInterceptor`.** Los cuatro casos: el token va solo a nuestra API, 401 → **un** *refresh* y reintento (ya estaba), *refresh* rechazado → sesión cerrada (ya estaba) y restaurar la sesión al recargar:

```ts
// core/http/http.spec.ts (los dos nuevos)
  it('módulo 62: el token NO sale hacia otros dominios ni en las peticiones SIN_AUTH', () => {
    const { http, ctrl, auth } = configurar();
    auth.establecerSesion('secreto', USUARIO_DE_PRUEBA);
    http.get('https://otra.example/api/v1/x').subscribe(); // empieza por https, no por /api/
    http.get('/api/v1/publico/', { context: new HttpContext().set(SIN_AUTH, true) }).subscribe();
    http.get('/api/v1/privado/').subscribe();
    expect(ctrl.expectOne('https://otra.example/api/v1/x').request.headers.has('Authorization')).toBe(false);
    expect(ctrl.expectOne('/api/v1/publico/').request.headers.has('Authorization')).toBe(false);
    expect(ctrl.expectOne('/api/v1/privado/').request.headers.get('Authorization')).toBe('Bearer secreto');
  });

  it('módulo 62: restaurarSesion con cookie válida recupera token y usuario; sin cookie, nada', async () => {
    const { ctrl, auth } = configurar();
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const conCookie = auth.restaurarSesion();
    ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'recuperado' });
    ctrl.expectOne('/api/v1/auth/me/').flush(USUARIO_DE_PRUEBA);
    await conCookie;
    expect(auth.access()).toBe('recuperado');
    expect(auth.usuario()?.email).toBe(USUARIO_DE_PRUEBA.email);

    auth.logout();
    ctrl.expectOne('/api/v1/auth/logout/').flush(null);
    navegar.mockClear();
    const sinCookie = auth.restaurarSesion();
    ctrl.expectOne('/api/v1/auth/refresh/').flush({}, { status: 401, statusText: 'Unauthorized' });
    await expect(sinCookie).resolves.toBeNull(); // no lanza: la app arranca como anónima
    expect(auth.autenticado()).toBe(false);
    expect(navegar).not.toHaveBeenCalled(); // y no redirige: eso lo deciden los guards
  });
```

**3. `LibroCard` y `Tarjeta`** ya estaban cubiertos: `libro-card.spec.ts` comprueba *inputs*, el `output` `reservar`, la clase `agotado` y el `role` en el *host*; `ui.spec.ts` monta `Tarjeta` dentro de un *component* *host* para probar los huecos de `ng-content`.

**4. La tabla con *harnesses*** (la `TablaLibros` del módulo 55):

```ts
// features/catalogo/pages/tabla-libros/tabla-libros.spec.ts
  it('módulo 62: lo mismo con harnesses (sin depender de las clases CSS de Material)', async () => {
    await abrir('/tabla');
    const loader = TestbedHarnessEnvironment.loader(harness.fixture);
    const tabla = await loader.getHarness(MatTableHarness);
    expect(await tabla.getRows()).toHaveLength(5);
    const paginador = await loader.getHarness(MatPaginatorHarness);
    expect(await paginador.getRangeLabel()).toBe('1 – 20 de 45');

    // ⚠️ la acción del harness espera a que la app esté estable, y no lo estará hasta que la
    // petición nueva tenga respuesta: se lanza SIN await, se responde y luego se espera
    const siguiente = paginador.goToNextPage();
    const req = await responder(http, '/api/v1/libros/', { ...pagina, page: 2 });
    await siguiente;
    expect(req.params.get('page')).toBe('2');

    const orden = await loader.getHarness(MatSortHarness);
    const [publicado] = await orden.getSortHeaders({ label: 'Publicado' });
    const clic = publicado.click();
    await responder(http, '/api/v1/libros/', pagina);
    await clic;
    expect(await publicado.getSortDirection()).toBe('asc');
    // ordenar vuelve a la página 1 (quita ?page) y conserva el tamaño
    expect(TestBed.inject(Router).url).toBe('/tabla?page_size=20&ordering=publicado');
  });
});
```

**5. *Marble tests*** (los *fake timers* del buscador ya estaban en `labs/rxjs.spec.ts`):

```ts
// labs/marbles.spec.ts
import { TestScheduler } from 'rxjs/testing';
import { concatMap, debounceTime, distinctUntilChanged, filter, mergeMap, switchMap } from 'rxjs';

/**
 * Módulo 62: marble tests. Cada carácter es 1 "frame" de tiempo virtual; "a", "b"… son valores,
 * "|" completa, "#" es un error, "(ab)" emite a y b en el mismo frame. Nada espera de verdad.
 */
describe('Marble tests', () => {
  let ts: TestScheduler;
  beforeEach(() => (ts = new TestScheduler((real, esperado) => expect(real).toEqual(esperado))));

  it('switchMap: al llegar un término nuevo, cancela la búsqueda anterior', () => {
    ts.run(({ hot, cold, expectObservable, expectSubscriptions }) => {
      const terminos = hot('-a-b------|', { a: 'du', b: 'dun' });
      const peticiones: ReturnType<typeof cold>[] = [];
      const resultado = terminos.pipe(
        switchMap((t) => {
          const p = cold('---r|', { r: t.toUpperCase() });
          peticiones.push(p);
          return p;
        }),
      );
      // "du" iba a responder en el frame 4, pero "dun" llegó en el 3: solo queda DUN (frame 6)
      expectObservable(resultado).toBe('------r---|', { r: 'DUN' });
      ts.flush();
      expectSubscriptions(peticiones[0].subscriptions).toBe('-^-!'); // la de "du": cancelada en el 3
      expectSubscriptions(peticiones[1].subscriptions).toBe('---^---!'); // la de "dun": hasta el final
    });
  });

  it('mergeMap no cancela (llegan las dos); concatMap espera a que termine la primera', () => {
    ts.run(({ hot, cold, expectObservable }) => {
      const terminos = hot('-a-b------|', { a: 'du', b: 'dun' });
      const buscarT = (t: string) => cold('---r|', { r: t.toUpperCase() });
      expectObservable(terminos.pipe(mergeMap(buscarT))).toBe('----a-b---|', { a: 'DU', b: 'DUN' });
      expectObservable(terminos.pipe(concatMap(buscarT))).toBe('----a---b-|', {
        a: 'DU',
        b: 'DUN',
      });
    });
  });

  it('el buscador completo: debounce de 3, mínimo 2 letras, sin repetidos y switchMap', () => {
    ts.run(({ hot, cold, expectObservable }) => {
      //                 d u n e (pausa)   x (pausa) dune otra vez
      const teclas = hot('-a-b-c-d------e------f-------|', {
        a: 'd',
        b: 'du',
        c: 'dun',
        d: 'dune',
        e: 'x',
        f: 'dune',
      });
      const resultado = teclas.pipe(
        debounceTime(3),
        filter((t) => t.length >= 2), // "x" no busca
        distinctUntilChanged(), // "dune" otra vez tras "x" filtrado: no se repite
        switchMap((t) => cold('--r|', { r: `resultados de ${t}` })),
      );
      // "dune" llega en el frame 7 → +3 de debounce = 10 → +2 de la API = 12
      expectObservable(resultado).toBe('------------r----------------|', {
        r: 'resultados de dune',
      });
    });
  });
});
```

**6. E2E con Playwright** (`npm i -D @playwright/test @axe-core/playwright`):

```ts
// playwright.config.ts
import { defineConfig, devices } from '@playwright/test';

/**
 * Módulo 62: E2E contra la app de verdad. Necesita el backend (Django en :8000, como en el módulo 51);
 * el frontend lo arranca Playwright (o reutiliza el ng serve que ya tengas abierto).
 */
export default defineConfig({
  testDir: 'e2e',
  // el login de la API admite 5 intentos por minuto (módulo 36): en serie, y pocos logins
  workers: 1,
  retries: process.env['CI'] ? 1 : 0,
  reporter: process.env['CI'] ? 'github' : 'list',
  use: {
    baseURL: 'http://localhost:4200',
    locale: 'es-ES',
    timezoneId: 'Europe/Madrid',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        // si los navegadores de Playwright no se pueden descargar (CI cerrada), uno ya instalado
        launchOptions: { executablePath: process.env['CHROME_PATH'] || undefined },
      },
    },
  ],
  webServer: {
    command: 'npx ng serve --port 4200',
    url: 'http://localhost:4200',
    reuseExistingServer: !process.env['CI'],
    timeout: 120_000,
  },
});
```

```ts
// e2e/fixtures.ts
import { test as base, expect, Page } from '@playwright/test';

export const BIBLIO = { email: 'biblio@example.com', password: 'clave-segura-123' };

/** Entra por la pantalla de login, como un usuario. */
export async function entrar(page: Page, usuario = BIBLIO): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('Email').fill(usuario.email);
  await page.getByLabel('Contraseña').fill(usuario.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page.getByRole('heading', { name: 'Catálogo', level: 1 })).toBeVisible();
}

/** Fixture: cualquier test que pida `conSesion` recibe una página ya dentro de la app. */
export const test = base.extend<{ conSesion: Page }>({
  conSesion: async ({ page }, use) => {
    await entrar(page);
    await use(page);
  },
});
export { expect };
```

```ts
// e2e/login.spec.ts
import { entrar, expect, test } from './fixtures';

test.describe('login contra el backend real', () => {
  test('contraseña incorrecta: mensaje genérico y seguimos en /login', async ({ page }) => {
    await page.goto('/login');
    await page.getByLabel('Email').fill('biblio@example.com');
    await page.getByLabel('Contraseña').fill('no-es-esta');
    await page.getByRole('button', { name: 'Entrar' }).click();
    await expect(page.getByRole('alert')).toHaveText('Email o contraseña incorrectos.');
    await expect(page).toHaveURL(/\/login/);
  });

  test('login correcto → catálogo, y ?next= solo lleva a rutas internas', async ({ page }) => {
    await page.goto('/login?next=' + encodeURIComponent('//malicioso.com'));
    await entrar(page); // entrar() comprueba que aterriza en el catálogo
    await expect(page).toHaveURL(/\/catalogo$/);
    await expect(page.getByRole('navigation', { name: 'Principal' })).toBeVisible();
  });
});

test.describe('login con la API simulada', () => {
  test('429: el aviso del servidor, sin llegar a Django', async ({ page }) => {
    await page.route('**/api/v1/auth/refresh/', (r) => r.fulfill({ status: 401, json: {} }));
    await page.route('**/api/v1/auth/login/', (r) =>
      r.fulfill({
        status: 429,
        json: { type: 'limite_peticiones', title: 'Demasiadas peticiones. Inténtalo más tarde.' },
      }),
    );
    await page.goto('/login');
    await page.getByLabel('Email').fill('ana@example.com');
    await page.getByLabel('Contraseña').fill('lo-que-sea');
    const peticion = page.waitForRequest('**/api/v1/auth/login/');
    await page.getByRole('button', { name: 'Entrar' }).click();
    expect((await peticion).postDataJSON()).toEqual({
      email: 'ana@example.com',
      password: 'lo-que-sea',
    });
    await expect(page.getByRole('alert')).toHaveText('Demasiadas peticiones. Inténtalo más tarde.');
  });
});
```

```ts
// e2e/gasto.spec.ts
import { expect, test } from './fixtures';

test('crear un gasto: errores accesibles, y el aviso al guardar', async ({ conSesion: page }) => {
  await page.goto('/gastos/nuevo'); // la sesión sigue: el access token está en memoria, pero el
  // refresh por cookie la recupera al cargar la página (módulo 51)
  await expect(page.getByRole('heading', { name: 'Nuevo gasto' })).toBeVisible();

  // enviar vacío: el foco va al primer campo con error, y el error está enlazado
  await page.getByRole('button', { name: 'Guardar' }).click();
  const comercio = page.getByLabel('Comercio');
  await expect(comercio).toBeFocused();
  await expect(comercio).toHaveAttribute('aria-invalid', 'true');
  await expect(comercio).toHaveAccessibleDescription('El comercio es obligatorio');

  await comercio.fill('Mercadona');
  await page.getByRole('radio', { name: 'Súper' }).check();
  const linea = page.getByRole('group', { name: 'Línea 1' });
  await linea.getByLabel('Descripción').fill('Pan');
  await linea.getByLabel('Cantidad').fill('2');
  await linea.getByLabel('Precio').fill('1.35');
  await expect(page.getByText(/^Total:/)).toHaveText('Total: 2,70 €');
  await page.getByRole('button', { name: 'Guardar' }).click();
  await expect(page.getByRole('status').getByText('Gasto de 2,70 € guardado')).toBeVisible();
});
```

```ts
// e2e/a11y.spec.ts
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from './fixtures';

const REGLAS = ['wcag2a', 'wcag2aa', 'wcag21aa'];
const violaciones = (r: Awaited<ReturnType<AxeBuilder['analyze']>>) =>
  r.violations.map((v) => `${v.id} (${v.nodes.length}): ${v.help}`);

test('login sin errores de accesibilidad (WCAG 2.1 AA)', async ({ page }) => {
  await page.goto('/login');
  await expect(page.getByRole('button', { name: 'Entrar' })).toBeVisible();
  expect(violaciones(await new AxeBuilder({ page }).withTags(REGLAS).analyze())).toEqual([]);
});

test('catálogo y formulario de gasto sin errores (claro y oscuro)', async ({ conSesion: page }) => {
  for (const tema of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: tema });
    for (const ruta of ['/catalogo', '/gastos/nuevo']) {
      await page.goto(ruta);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      const r = await new AxeBuilder({ page }).withTags(REGLAS).analyze();
      expect(violaciones(r), `${ruta} (${tema})`).toEqual([]);
    }
  }
});
```

El último E2E prueba lo que un test unitario no puede: dos pestañas de verdad (dos `page` del mismo `context`, que comparten las *cookies*), con la Web Locks API y el `BroadcastChannel` del navegador (módulo 51). Cada *refresh* se retrasa 500 ms con `context.route`: si fueran a la vez, se solaparían.

```ts
// e2e/sesion.spec.ts
import { Page } from '@playwright/test';
import { entrar, expect, test } from './fixtures';

/** Simula que el access de la pestaña ha caducado: un token que la API rechaza con 401. */
async function caducarAccess(page: Page): Promise<void> {
  await page.evaluate(() => {
    const ng = (window as unknown as { ng: { getComponent: (e: Element | null) => unknown } }).ng;
    const layout = ng.getComponent(document.querySelector('app-layout-privado')) as {
      auth: { establecerSesion: (a: string, u: unknown) => void; usuario: () => unknown };
    };
    layout.auth.establecerSesion('caducado', layout.auth.usuario());
  });
}

// Un solo login para todo (el de la API admite 5 por minuto, módulo 36)
test('dos pestañas (comparten la cookie): refrescan en fila, y "Salir" en una cierra las dos', async ({
  context,
  page,
}) => {
  await entrar(page);
  const otra = await context.newPage();
  await otra.goto('/catalogo'); // restaura la sesión con la cookie que dejó el login
  await expect(otra.getByRole('heading', { name: 'Catálogo', level: 1 })).toBeVisible();

  // cada refresh tarda 500 ms más de lo normal: si no fueran en fila, se solaparían
  const refrescos: { inicio: number; fin: number; status: number }[] = [];
  await context.route('**/api/v1/auth/refresh/', async (route) => {
    const inicio = Date.now();
    const respuesta = await route.fetch();
    await new Promise((r) => setTimeout(r, 500));
    await route.fulfill({ response: respuesta });
    refrescos.push({ inicio, fin: Date.now(), status: respuesta.status() });
  });

  // las dos con el access caducado piden a la vez la página 2: 401 → refresh en cada una
  await caducarAccess(page);
  await caducarAccess(otra);
  await Promise.all([page, otra].map((p) => p.getByRole('button', { name: 'Siguiente' }).click()));

  await expect.poll(() => refrescos.length).toBe(2);
  for (const p of [page, otra]) {
    await expect(p).toHaveURL(/\/catalogo\?page=2$/);
    await expect(p.getByRole('heading', { name: 'Catálogo', level: 1 })).toBeVisible();
  }
  expect(refrescos.map((r) => r.status)).toEqual([200, 200]);
  const [primero, segundo] = refrescos.sort((a, b) => a.inicio - b.inicio);
  expect(segundo.inicio).toBeGreaterThanOrEqual(primero.fin - 50); // en fila, no a la vez

  // "Salir" en una: la otra también va al login, sin recargar (BroadcastChannel)
  await page.getByRole('button', { name: 'Salir' }).click();
  await expect(page).toHaveURL(/\/login/);
  await expect(otra).toHaveURL(/\/login/);
});
```

> 🔎 **Salida real** (`npx playwright test`, con Django arrancado; aquí, en otro puerto detrás del *proxy*, con 60 libros de `seed`):
>
> ```
> Running 7 tests using 1 worker
>
>   ✓  1 [chromium] › e2e/a11y.spec.ts:8:5 › login sin errores de accesibilidad (WCAG 2.1 AA) (3.3s)
>   ✓  2 [chromium] › e2e/a11y.spec.ts:14:5 › catálogo y formulario de gasto sin errores (claro y oscuro) (11.2s)
>   ✓  3 [chromium] › e2e/gasto.spec.ts:3:5 › crear un gasto: errores accesibles, y el aviso al guardar (3.8s)
>   ✓  4 [chromium] › e2e/login.spec.ts:4:7 › login contra el backend real › contraseña incorrecta: mensaje genérico y seguimos en /login (2.1s)
>   ✓  5 [chromium] › e2e/login.spec.ts:13:7 › login contra el backend real › login correcto → catálogo, y ?next= solo lleva a rutas internas (2.8s)
>   ✓  6 [chromium] › e2e/login.spec.ts:22:7 › login con la API simulada › 429: el aviso del servidor, sin llegar a Django (1.8s)
>   ✓  7 [chromium] › e2e/sesion.spec.ts:16:5 › dos pestañas (comparten la cookie): refrescan en fila, y "Salir" en una cierra las dos (6.2s)
>
>   7 passed (51.0s)
> ```
>
> Contraprueba del E2E de pestañas: con `conCerrojo` desactivado (devolviendo la petición sin cerrojo), falla en `expect(segundo.inicio).toBeGreaterThanOrEqual(primero.fin - 50)`: los dos *refresh* se solapan.
>
> Unitarios: 181 en verde (+10). El E2E de accesibilidad pasa porque la app aplica lo visto en el módulo 59. Si se quita, por ejemplo, la etiqueta del `<select>` de préstamos, este test lo detecta en cada *pull request*.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué cambia al testear una app zoneless?
2. ¿Cómo pruebas un *service* que hace *requests* HTTP? ¿Y un *interceptor*?
3. ¿Qué son los *component harnesses* y qué problema resuelven?
4. ¿Cómo pruebas lógica con `debounceTime` sin esperar tiempo real?
5. ¿Qué probarías con E2E y qué con tests unitarios?
6. ¿Qué pasó con Karma/Jasmine (y con Jest) y cómo migrarías?
