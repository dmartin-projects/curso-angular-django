# 49 · *Change detection*: zoneless y OnPush

> **Objetivo:** entender **cuándo y por qué Angular vuelve a pintar** un component en Angular 22 (zoneless + OnPush por defecto), qué ha cambiado respecto a Zone.js, qué notifica un cambio y qué no, cómo depurar "la *view* no se actualiza", y las herramientas de bajo nivel (`ChangeDetectorRef`, `ApplicationRef`, `afterRenderEffect`).
>
> **Documentación oficial:** [Zoneless](https://angular.dev/guide/zoneless) · [Skipping component subtrees (OnPush)](https://angular.dev/best-practices/skipping-subtrees) · [Runtime performance](https://angular.dev/best-practices/runtime-performance) · [afterRenderEffect](https://angular.dev/guide/components/lifecycle#afterrendereffect) · [Angular DevTools Profiler](https://angular.dev/tools/devtools/profiler)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y necesitas los módulos 40 y 41: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tienes la *class* de un component con sus datos y un template que los pinta. Cuando un dato cambia, alguien tiene que actualizar el DOM. Ese "alguien" es la ***change detection*** (detección de cambios): el mecanismo que **sincroniza el *state* con el DOM**. Tiene que responder a dos preguntas:

1. **¿Cuándo** mirar? Un dato puede cambiar tras un clic, una *response* HTTP, un `setTimeout`, un mensaje del WebSocket…
2. **¿Qué** mirar? ¿Toda la app, o solo los components afectados?

El Angular clásico respondía con fuerza bruta: **Zone.js** interceptaba todos los eventos asíncronos del navegador y, tras **cada** uno, revisaba **todos** los components. Funcionaba "por magia", pero un *timer* de una librería de analítica repintaba la app entera.

Angular 22 responde con precisión: ***zoneless*** (solo mira cuando alguien **avisa**: un signal, un *event* del template) y ***OnPush*** (solo revisa los components **marcados**). Es más rápido, pero tiene una consecuencia que pilla a todo el mundo: **si cambias un dato sin avisar, la pantalla no se entera.** En Gastos lo verías así: un `subscribe()` que hace `this.total = t` y el total que no se mueve.

### La idea en una imagen

![Qué components revisa Angular con Zone.js + Default y con zoneless + OnPush](img/49-arbol.svg)

- **Zoneless es el "cuándo"**: Angular programa un *render* solo cuando recibe una notificación. Notifican: cambiar un **signal** que lee un template, un ***event*** enlazado en el template (`(click)`), `markForCheck()` y cambiar un `input`. **No notifica** `this.x = 5` dentro de un `setTimeout`, una `Promise` o un `subscribe()`.
- **OnPush es el "qué"**: un component solo se revisa si está *dirty* (cambió la **referencia** de un input, hubo un *event* dentro, o cambió un signal que lee su template). Si no, Angular **se salta** el component y todo su subárbol.
- Con signals, la precisión es máxima: se revisa **solo** el component que lee el signal que cambió.
- `ChangeDetectionStrategy.Eager` (el antiguo `Default`) cambia el "qué" (revisarlo siempre), **no** el "cuándo": en zoneless tampoco arregla un `this.x = 5` sin aviso.

La analogía: un conserje que revisa las luces de un edificio. Con Zone.js recorre **todas las plantas** cada vez que suena un timbre, sea cual sea. Con zoneless + OnPush solo sube **cuando un vecino le avisa**, y solo a **ese** piso. Mucho más eficiente… siempre que el vecino avise.

| | Zone.js + `Default` (clásico) | Zoneless + `OnPush` (Angular 22) |
|---|---|---|
| ¿Cuándo hay *render*? | Tras **cualquier** evento asíncrono | Solo con una notificación (signal, *event* del template, `markForCheck`) |
| ¿Qué se revisa? | **Todos** los components | Solo los *dirty* (y se salta subárboles enteros) |
| `this.x = 5` en un `setTimeout` | Se ve | **No se ve** |
| Mutar un array (`push`) | Se ve | **No se ve** |
| Coste | ~30 KB de Zone.js y *renders* de más | Mínimo, si usas signals |

### Pruébalo: lo que se ve y lo que no

Un component con una propiedad normal (`mensaje`) y un signal (`contador`). Dos `setTimeout` los cambian a los 100 y 200 ms; miramos la pantalla a los 0, 150 y 250 ms.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/deteccion.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/deteccion.spec.ts con el código de abajo
ng test --watch=false --include=src/app/deteccion.spec.ts --reporters=verbose
```

```ts
// src/app/deteccion.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

@Component({ template: `{{ mensaje }} · {{ contador() }}` })
class Ejemplo {
  mensaje = 'inicial';                 // propiedad normal
  readonly contador = signal(0);       // signal

  constructor() {
    setTimeout(() => (this.mensaje = 'cambiado'), 100); // nadie avisa a Angular
    setTimeout(() => this.contador.set(1), 200);        // el signal sí avisa
  }
}

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

it('qué provoca un render', async () => {
  const fixture = TestBed.createComponent(Ejemplo);
  await fixture.whenStable();
  const pantalla = () => (fixture.nativeElement as HTMLElement).textContent;
  console.log('t=0     pantalla:', pantalla(), '| this.mensaje =', fixture.componentInstance.mensaje);
  await esperar(150);
  await fixture.whenStable();
  console.log('t=150   pantalla:', pantalla(), '| this.mensaje =', fixture.componentInstance.mensaje);
  await esperar(100);
  await fixture.whenStable();
  console.log('t=250   pantalla:', pantalla(), '| this.mensaje =', fixture.componentInstance.mensaje);
});
```

```text
t=0     pantalla: inicial · 0 | this.mensaje = inicial
t=150   pantalla: inicial · 0 | this.mensaje = cambiado
t=250   pantalla: cambiado · 1 | this.mensaje = cambiado
```

Lo que tienes que ver:

- **A los 150 ms el dato ha cambiado, pero la pantalla no.** `this.mensaje` ya vale `'cambiado'`; nadie avisó a Angular y no hubo *render*.
- **A los 250 ms aparece… por casualidad.** El signal `contador` provocó un *render* del component, y ese *render* pinta todo el template, `mensaje` incluido. Quita el `contador` y el mensaje no se verá nunca. Es la trampa del diagrama de abajo.
- Convierte `mensaje` en un signal (`readonly mensaje = signal('inicial')`, `this.mensaje.set('cambiado')` y `{{ mensaje() }}`) y a los 150 ms ya sale `cambiado · 0`. Lo hemos ejecutado: es exactamente lo que pasa.

![La trampa del render ajeno: un cambio sin aviso aparece cuando otro signal provoca un render](img/49-trampa.svg)

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Signals en lo que pinta el template | Avisar a Angular del cambio, sin Zone.js | `this.x = 5` en código asíncrono: la pantalla no se entera |
| `toSignal` / `async` *pipe* | Pintar un Observable avisando en cada valor | `subscribe()` + propiedad: mismo problema |
| OnPush (por defecto en v22) | Saltarse los components que no cambiaron | Con `Eager`, se revisa siempre aunque no haga falta |
| Datos *immutable* (`update(l => [...l, x])`) | Que OnPush y los signals vean una referencia nueva | Mutas un array o un input y el hijo no se repinta |
| `markForCheck()` | Parche para código heredado que cambia propiedades | Toca reescribir a signals para que se vea |
| `afterRenderEffect` / `afterNextRender` | Leer o escribir el DOM **después** del *render* | Medir el DOM antes de que exista, o *layout thrashing* (leer y escribir el DOM alternando obliga al navegador a recalcular cada vez) |
| Angular DevTools → *Profiler* | Ver qué components se revisan en cada ciclo | Optimizas a ciegas |

### Dónde lo verás en Gastos

- **Todo el frontend es zoneless + OnPush** (se crea con `ng new … --zoneless` en el módulo 80 y no tiene `zone.js`). Por eso todo lo que pinta un template es un signal: los `computed` de `HogarStore`, los `input()` de `Importe` o el `isFetching()` de las *queries* de TanStack en `features/movimientos/pages/movimientos/movimientos.ts`.
- **Los tests** (`app/testing/proveedores.ts`, módulo 82): `proveedoresDeTest()` incluye `provideZonelessChangeDetection()` (en Angular 22 ya es el valor por defecto; ahí queda explícito), y los specs usan `await fixture.whenStable()` en vez de `fixture.detectChanges()` o `fakeAsync`.
- **Los gráficos** (`shared/components/grafico/grafico.ts`, módulo 81): `afterNextRender` crea el gráfico **después** del primer *render*, cuando el `<canvas>` ya existe y mide algo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "en una app zoneless, ¿qué provoca un ciclo de change detection?"</summary>

Una notificación: cambiar un signal que lee un template, un *event* enlazado en el template o en `host`, `markForCheck()` (lo usa el `async` *pipe*), cambiar un `input` o adjuntar una *view*. Un `setTimeout`, una `Promise` o un `subscribe()` por sí solos **no** lo provocan.
</details>

<details>
<summary>2. Un hijo OnPush recibe <code>[filtros]="filtros"</code>. El padre hace <code>this.filtros.texto = 'dune'</code>. ¿Se actualiza el hijo?</summary>

No. Es el **mismo objeto** (misma referencia), así que para OnPush el input no ha cambiado y se salta el hijo. Arreglo: `this.filtros = { ...this.filtros, texto: 'dune' }`, o mejor, que `filtros` sea un signal y se actualice con `update()`.
</details>

<details>
<summary>3. Un component no se actualiza y alguien propone volver a <code>ChangeDetectionStrategy.Eager</code>. ¿Lo arregla?</summary>

En zoneless, no. `Eager` decide **qué** se revisa (este component siempre), pero si nadie programa un ciclo (el **cuándo**), no hay *render*. El arreglo es usar signals (o `toSignal`) para que el cambio avise.
</details>

<details>
<summary>4. ¿Qué diferencia hay entre <code>markForCheck()</code> y <code>detectChanges()</code>?</summary>

`markForCheck()` marca el component (y sus antepasados) como *dirty* y programa un ciclo: se revisará en la próxima pasada. `detectChanges()` revisa **ahora mismo**, de forma síncrona, ese component y sus hijos. El primero es el parche normal; el segundo, raro (integraciones muy concretas).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: el problema (§1), cómo era con Zone.js (§2), zoneless y OnPush (§3), "la *view* no se actualiza" y las mutaciones (§4), migrar una app antigua (§5), `ChangeDetectorRef` y `ApplicationRef` (§6), `afterRenderEffect` (§7) y cómo medirlo (§8).

---

## 1. El problema que resuelve

La *change detection* (detección de cambios) es el mecanismo que **sincroniza el *state* (tus datos) con el DOM**. Dos preguntas:

1. **¿Cuándo** hay que comprobar? (algo ha podido cambiar)
2. **¿Qué** components hay que comprobar? (todos, o solo los afectados)

## 2. Antes: Zone.js + `Default`

- **Zone.js** parcheaba todas las APIs asíncronas del navegador (`setTimeout`, `addEventListener`, `Promise`, XHR…). Tras **cualquier** *event* asíncrono, Angular lanzaba una *change detection*.
- Con la estrategia **`Default`**, en cada pasada se comprobaban **todos** los components del árbol, de arriba abajo, comparando cada *binding*.

Funcionaba "por magia", pero: ~30 KB de Zone.js, pasadas de *change detection* innecesarias (un `setTimeout` de una librería de analítica repintaba la app), *stack traces* ilegibles, y problemas de *performance* en apps grandes.

## 3. Ahora (Angular 22): zoneless + OnPush

### Zoneless: el "cuándo"

Sin Zone.js, Angular **no adivina**: programa una *change detection* solo cuando recibe una **notificación**:

| Notifica (programa un repintado) | No notifica |
|---|---|
| Cambiar un **signal** leído en un template | Cambiar una propiedad normal (`this.x = 5`) desde un `setTimeout`, una `Promise` o un `subscribe` |
| Un ***event*** enlazado en el template o en `host` (`(click)`) | Mutar un objeto (`this.lista.push(...)`) |
| `markForCheck()` (lo llaman `AsyncPipe`, y lo puedes llamar tú) | |
| `this.x = 5` dentro de un `(click)`: se ve, porque avisa el *event*, no la asignación | |
| Cambiar un `input` con `setInput` / *binding* del padre | |
| Crear o adjuntar una *view* | |

### OnPush: el "qué"

Con **OnPush** (por defecto en Angular 22), un component solo se comprueba si está **marcado como *dirty*** (sucio) por una de estas razones:

1. Cambia la **referencia** de alguno de sus inputs.
2. Ocurre un ***event*** dentro de él o de sus hijos (que se enlace en un template).
3. Cambia un **signal que lee su template**.
4. Alguien llama a `markForCheck()` (por ejemplo, `AsyncPipe` al recibir un valor).

Las razones 2 y 4 marcan también a los antepasados; la 3, no. Con un árbol `App` → `CatalogoPage` → `LibroCard`:

- Un *event* o un `markForCheck()` en `LibroCard` marca *dirty* a `LibroCard` **y a todos sus antepasados**: Angular vuelve a ejecutar los templates de `App`, `CatalogoPage` y `LibroCard`.
- Un signal que solo lee el template de `LibroCard` marca solo a `LibroCard`: Angular baja por `App` y `CatalogoPage` **sin ejecutar sus templates**.

Si no, **Angular se salta el component y todo su subárbol**. Combinado con signals, solo se repinta lo que depende del dato que ha cambiado.

```ts
// Angular 22: esto ya es OnPush; no hace falta escribirlo
@Component({ selector: 'app-libro-card', ... })

// Para volver al comportamiento de siempre en un componente concreto:
@Component({ changeDetection: ChangeDetectionStrategy.Eager, ... })     // antes "Default" (deprecado)
```

## 4. "La *view* no se actualiza": casos y soluciones

```ts
@Component({ template: `{{ mensaje }} — {{ contador() }} — {{ lista.length }}` })
export class Ejemplo {
  mensaje = 'inicial';
  contador = signal(0);
  lista: string[] = [];

  constructor() {
    setTimeout(() => (this.mensaje = 'cambiado'), 1000);      // ❌ no se ve (sin notificación)
    setTimeout(() => this.contador.set(1), 1000);             // ✅ se ve (signal)
    inject(Servicio).datos$.subscribe((d) => (this.lista = d)); // ❌ no se ve (subscribe + propiedad)
  }
}
```

Soluciones, de mejor a peor:

1. **Usa signals** para todo lo que pinta el template (`mensaje = signal('inicial')`).
2. Para Observables: `toSignal` o el `async` *pipe*.
3. `inject(ChangeDetectorRef).markForCheck()` tras cambiar la propiedad (parche para código heredado).

Por eso el mismo `this.mensaje = …` se ve en un *handler* de clic y no en un `setTimeout`: lo que cuenta es si algo avisó.

> 🔎 **Comprobado en Angular 22:** un component con `mensaje = 'inicial'` cambiado en un `setTimeout` **no** actualiza la *view*; el mismo cambio con un signal sí. Con `ChangeDetectionStrategy.Eager` tampoco se actualiza solo, porque en zoneless nadie programa la *change detection*: `Eager` decide **qué** se revisa, no **cuándo**. Ojo con una trampa que se ve en el mismo test: si **después** cambia un signal del component, el *render* que provoca muestra también el `mensaje` nuevo. El código "parece funcionar" por casualidad y deja de hacerlo en cuanto se quita el signal.

### Mutaciones (*mutations*)

```ts
this.libros().push(nuevo);                             // ❌ misma referencia: ni signal ni OnPush lo detectan
this.libros.update((l) => [...l, nuevo]);              // ✅

this.filtros.titulo = 'dune';                          // ❌ input mutado desde el padre: el hijo OnPush no se entera
this.filtros = { ...this.filtros, titulo: 'dune' };    // ✅ referencia nueva (mejor: filtros como signal)
```

***Immutability*** (inmutabilidad) = OnPush y signals funcionan sin sorpresas.

## 5. Migrar una app antigua a zoneless

`ng update` a v21/22 propone la migración. Puntos a revisar:

- Components que cambian propiedades en `setTimeout`, `Promise`s, `subscribe` → signals / `toSignal` / `markForCheck`.
- Librerías que dependían de `NgZone.onStable`/`onMicrotaskEmpty` (*events* de Zone.js que avisaban de que no quedaba nada pendiente; algunas antiguas): actualízalas o usa `afterNextRender`.
- Tests que usaban `fakeAsync`/`tick` (requieren Zone.js): pasan a `await fixture.whenStable()` o a los *fake timers* de Vitest (módulo 62).
- Si necesitas Zone.js temporalmente: `provideZoneChangeDetection()` en `app.config.ts` y `zone.js` en `polyfills`.

## 6. `ChangeDetectorRef` y `ApplicationRef`

```ts
const cdr = inject(ChangeDetectorRef);
cdr.markForCheck();      // marca este componente y sus antepasados como sucios (se revisarán en la próxima pasada)
cdr.detectChanges();     // revisa ESTE componente y sus hijos ahora mismo (síncrono). Raro; útil en integraciones
cdr.detach();            // saca el componente de la detección automática (ej.: un panel que se actualiza 1 vez/seg)
setInterval(() => cdr.detectChanges(), 1000);   // y lo pintas tú, una vez por segundo
cdr.reattach();

const appRef = inject(ApplicationRef);
appRef.tick();                       // fuerza una pasada completa (tests, casos muy especiales)
await appRef.whenStable();           // espera a que no haya trabajo pendiente (SSR, tests)
```

En una app moderna apenas los necesitarás.

## 7. Leer y escribir el DOM después del *render*: `afterRenderEffect`

Cuando necesitas medir o tocar el DOM **en respuesta a signals** (ajustar la altura de un `textarea`, posicionar un *tooltip*, sincronizar un gráfico). Separa **lecturas** y **escrituras** del DOM en fases para evitar el *layout thrashing* (leer, escribir, leer… obliga al navegador a recalcular el *layout* cada vez). Las fases, en el orden en que se ejecutan; lo que devuelve una fase lo recibe la siguiente:

| Fase | Qué haces | Ejemplo |
|---|---|---|
| `earlyRead` | Leer antes de escribir nada | Medir un ancho |
| `write` | Solo escribir | Poner un `style` |
| `mixedReadWrite` | Escribir y leer en el mismo paso, cuando no hay más remedio | El `textarea` de abajo |
| `read` | Leer al final | Medir el resultado |

```ts
export class TextareaAutoajustable {
  readonly valor = model('');
  private readonly ta = viewChild.required<ElementRef<HTMLTextAreaElement>>('ta');

  constructor() {
    afterRenderEffect({
      mixedReadWrite: () => {                       // escribir y leer en el mismo paso
        this.valor();                    // ⚠️ imprescindible: sin leer valor(), el efecto no depende del texto
        const el = this.ta().nativeElement;
        el.style.height = 'auto';                   // quitar la altura…
        el.style.height = `${el.scrollHeight}px`;   // …y medir de nuevo: crece y también encoge
      },
    });
  }
}
```

> 🔎 **Comprobado en Chromium:** la línea `this.valor()` es imprescindible: sin ella, el *effect* solo depende de `this.ta()` (el `viewChild`), se ejecuta una vez y el `textarea` **nunca** cambia de altura. Y la fase es `mixedReadWrite` porque hay que escribir (`height: auto`) y leer (`scrollHeight`) en el mismo paso: con una lectura en `earlyRead` y una escritura en `write`, el `textarea` crece al escribir pero **no encoge** al borrar, porque `scrollHeight` nunca es menor que la altura que ya tiene.

Se vuelve a ejecutar cuando cambian los signals que lee, **después** del *render*.

| | `effect` | `afterRenderEffect` | `afterNextRender` |
|---|---|---|---|
| Cuándo | Antes de pintar (durante la *change detection*) | Después de pintar, cada vez que cambian sus signals | Una vez, tras el siguiente *render* |
| Para | Sincronizar con APIs no-DOM (localStorage, analítica) | Leer/escribir el DOM | Inicializar algo que necesita el DOM: `focus()`, crear un gráfico |
| SSR | Se ejecuta | No se ejecuta (no hay DOM) | No se ejecuta |

¿Una vez al montar? `afterNextRender`. ¿Cada vez que cambie un signal? `afterRenderEffect`.

## 8. Medir

- **Angular DevTools → Profiler**: graba una interacción y muestra cada ciclo de *change detection*, qué components se revisaron y cuánto tardaron. Con OnPush + signals deberías ver pocos components por ciclo.
- **Chrome DevTools → Performance**: tiempo de *scripting*, *layout* y *paint*. Las pistas de Angular aparecen en el *flame chart* (*custom tracks*) con los nombres de los components.
- Señales de alarma: un component que se revisa en **cada** ciclo sin motivo (probablemente `Eager`, o un método caro llamado desde el template); un `effect` que escribe signals y provoca ciclos encadenados.

---

## ❌ Errores típicos

- Cambiar propiedades normales en código asíncrono y esperar que se pinten (zoneless).
- Mutar arrays/objetos de signals o inputs.
- Llamar a `detectChanges()` "por si acaso" en muchos sitios.
- Volver a `Eager` para "arreglar" un problema que se resuelve con signals.
- Leer y escribir el DOM en un `effect` normal en vez de `afterRenderEffect`/`afterNextRender`.
- Seguir usando `fakeAsync` en tests de una app zoneless.

---

## 🏋️ Ejercicio

1. Reproduce el component de la sección 4 y comprueba qué se actualiza y qué no. Arréglalo con signals.
2. Pasa un objeto de filtros a un hijo y demuestra que mutarlo no actualiza el hijo y crear uno nuevo sí.
3. Crea `TextareaAutoajustable` con `afterRenderEffect`.
4. Graba con el *Profiler* de Angular DevTools el filtrado del catálogo y comprueba cuántos components se revisan al escribir en el buscador.
<details>
<summary>Solución</summary>

**1. Qué se actualiza y qué no:**

```ts
// labs/deteccion/ejemplo.ts
import { ChangeDetectorRef, Component, inject, Service, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { BehaviorSubject } from 'rxjs';

@Service()
export class ServicioDatos {
  readonly datos$ = new BehaviorSubject<string[]>([]);
}

/** Ejercicio 1, tal cual la sección 4: dos de las tres cosas NO se ven. */
@Component({
  selector: 'app-ejemplo-roto',
  templateUrl: './ejemplo-roto.html',
})
export class EjemploRoto {
  mensaje = 'inicial';
  readonly contador = signal(0);
  lista: string[] = [];

  constructor() {
    setTimeout(() => (this.mensaje = 'cambiado'), 100); // ❌ sin notificación
    setTimeout(() => this.contador.set(1), 200); // ✅ signal (¡y de paso repinta lo anterior!)
    inject(ServicioDatos).datos$.subscribe((d) => (this.lista = d)); // ❌
  }
}

/** Arreglado con signals y toSignal. */
@Component({
  selector: 'app-ejemplo-arreglado',
  templateUrl: './ejemplo-arreglado.html',
})
export class EjemploArreglado {
  readonly mensaje = signal('inicial');
  readonly contador = signal(0);
  readonly lista = toSignal(inject(ServicioDatos).datos$, { requireSync: true });

  constructor() {
    setTimeout(() => this.mensaje.set('cambiado'), 100);
    setTimeout(() => this.contador.set(1), 200);
  }
}

/** El parche para código heredado: markForCheck() tras cambiar la propiedad. */
@Component({
  selector: 'app-ejemplo-parche',
  templateUrl: './ejemplo-parche.html',
})
export class EjemploParche {
  mensaje = 'inicial';
  constructor() {
    const cdr = inject(ChangeDetectorRef);
    setTimeout(() => {
      this.mensaje = 'cambiado';
      cdr.markForCheck();
    }, 100);
  }
}
```

```html
<!-- labs/deteccion/ejemplo-roto.html -->
<p>{{ mensaje }} — {{ contador() }} — {{ lista.length }}</p>
```

```html
<!-- labs/deteccion/ejemplo-arreglado.html -->
<p>{{ mensaje() }} — {{ contador() }} — {{ lista().length }}</p>
```

```html
<!-- labs/deteccion/ejemplo-parche.html -->
<p>{{ mensaje }}</p>
```

**2. Mutar un input frente a reemplazarlo:**

```ts
// labs/deteccion/filtros-mutados.ts
import { Component, input } from '@angular/core';
import { FiltrosLibro } from '../../features/catalogo/interfaces/catalogo.models';

@Component({
  selector: 'app-resumen-filtros',
  templateUrl: './resumen-filtros.html',
})
export class ResumenFiltros {
  readonly filtros = input.required<FiltrosLibro>(); // OnPush (por defecto en Angular 22)
}

/** Ejercicio 2: el padre muta el objeto (❌) o crea uno nuevo (✅). */
@Component({
  selector: 'app-padre-filtros',
  imports: [ResumenFiltros],
  templateUrl: './padre-filtros.html',
})
export class PadreFiltros {
  filtros: FiltrosLibro = { texto: '', soloDisponibles: false };

  mutar(texto: string): void {
    this.filtros.texto = texto; // ❌ misma referencia: el hijo OnPush se salta
  }

  reemplazar(texto: string): void {
    this.filtros = { ...this.filtros, texto }; // ✅ referencia nueva
  }
}
```

```html
<!-- labs/deteccion/resumen-filtros.html -->
<p class="resumen">Buscando «{{ filtros().texto }}»</p>
```

```html
<!-- labs/deteccion/padre-filtros.html -->
<p class="padre">Padre: «{{ filtros.texto }}»</p>
<app-resumen-filtros [filtros]="filtros" />
<button id="mutar" type="button" (click)="mutar('dune')">Mutar</button>
<button id="reemplazar" type="button" (click)="reemplazar('dune')">Reemplazar</button>
```

El clic marca como *dirty* al **padre** (que sí pinta «dune»), pero el hijo OnPush recibe la misma referencia y Angular se lo salta.

**3. `TextareaAutoajustable`**, con la fase `mixedReadWrite` para que crezca **y** encoja:

```ts
// shared/components/textarea-autoajustable/textarea-autoajustable.ts
import { afterRenderEffect, Component, ElementRef, model, viewChild } from '@angular/core';

/** Ejercicio 3: un textarea que crece y encoge con su contenido. */
@Component({
  selector: 'app-textarea-autoajustable',
  templateUrl: './textarea-autoajustable.html',
})
export class TextareaAutoajustable {
  readonly valor = model('');
  private readonly ta = viewChild.required<ElementRef<HTMLTextAreaElement>>('ta');

  constructor() {
    afterRenderEffect({
      // Para que también ENCOJA hay que quitar la altura y volver a medir: escribir y leer
      // en el mismo paso. Es justo para lo que existe la fase mixedReadWrite.
      mixedReadWrite: () => {
        this.valor(); // dependencia: se repite cada vez que cambia el texto
        const el = this.ta().nativeElement;
        el.style.height = 'auto';
        el.style.height = `${el.scrollHeight}px`;
      },
    });
  }
}
```

```html
<!-- shared/components/textarea-autoajustable/textarea-autoajustable.html -->
<textarea
  #ta
  rows="1"
  style="overflow: hidden; resize: none; box-sizing: border-box"
  [value]="valor()"
  (input)="valor.set(ta.value)"
></textarea>
```

> 🔎 **Comprobado en Chromium** (altura en px de tres variantes del `textarea`: sin leer `this.valor()`, con `earlyRead` + `write`, y esta con `mixedReadWrite`):
>
> ```
> inicio        [19, 19, 19]
> 5 líneas      [19, 79, 79]
> 1 línea       [19, 77, 19]
> ```

Los tests de los tres ejercicios. jsdom no calcula *layout*, así que en el del `textarea` se simula `scrollHeight`:

```ts
// labs/deteccion/deteccion.spec.ts
import { TestBed } from '@angular/core/testing';
import { TextareaAutoajustable } from '../../shared/components/textarea-autoajustable/textarea-autoajustable';
import { EjemploArreglado, EjemploParche, EjemploRoto, ServicioDatos } from './ejemplo';
import { PadreFiltros } from './filtros-mutados';

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));
const texto = (f: { nativeElement: unknown }) => (f.nativeElement as HTMLElement).textContent;

describe('1. Qué notifica un cambio (zoneless)', () => {
  it('propiedad en setTimeout y subscribe: NO se pinta… hasta que algo lo arrastra', async () => {
    const f = TestBed.createComponent(EjemploRoto);
    await f.whenStable();
    TestBed.inject(ServicioDatos).datos$.next(['a', 'b']);
    await esperar(150); // ya se ha ejecutado el setTimeout de "mensaje"
    await f.whenStable();
    expect(texto(f)).toBe('inicial — 0 — 0'); // ❌ ni mensaje ni lista
    await esperar(100); // ahora cambia la signal contador
    await f.whenStable();
    expect(texto(f)).toBe('cambiado — 1 — 2'); // la signal repinta y "arrastra" lo demás: trampa
  });

  it('con signals y toSignal todo se pinta en su momento', async () => {
    const f = TestBed.createComponent(EjemploArreglado);
    await f.whenStable();
    TestBed.inject(ServicioDatos).datos$.next(['a', 'b']);
    await esperar(150);
    await f.whenStable();
    expect(texto(f)).toBe('cambiado — 0 — 2');
  });

  it('markForCheck() parchea el código heredado', async () => {
    const f = TestBed.createComponent(EjemploParche);
    await esperar(150);
    await f.whenStable();
    expect(texto(f)).toBe('cambiado');
  });
});

describe('2. Mutar un input frente a reemplazarlo', () => {
  it('el hijo OnPush no ve la mutación; sí la referencia nueva', async () => {
    const f = TestBed.createComponent(PadreFiltros);
    await f.whenStable();
    const el = f.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('#mutar')!.click();
    await f.whenStable();
    expect(el.querySelector('.padre')?.textContent).toBe('Padre: «dune»'); // el padre sí (el clic lo marca)
    expect(el.querySelector('.resumen')?.textContent).toBe('Buscando «»'); // ❌ el hijo no

    el.querySelector<HTMLButtonElement>('#reemplazar')!.click();
    await f.whenStable();
    expect(el.querySelector('.resumen')?.textContent).toBe('Buscando «dune»'); // ✅
  });
});

describe('3. TextareaAutoajustable', () => {
  it('ajusta la altura a scrollHeight al escribir y al borrar', async () => {
    const f = TestBed.createComponent(TextareaAutoajustable);
    await f.whenStable();
    const ta = (f.nativeElement as HTMLElement).querySelector('textarea')!;
    // jsdom no calcula layout: simulamos 20 px por línea
    Object.defineProperty(ta, 'scrollHeight', { get: () => 20 * ta.value.split('\n').length });
    for (const [valor, alto] of [
      ['a\nb\nc', '60px'],
      ['a', '20px'],
    ] as const) {
      ta.value = valor;
      ta.dispatchEvent(new Event('input'));
      await f.whenStable();
      expect(ta.style.height).toBe(alto);
    }
  });
});
```

```bash
ng test --watch=false     # 27 archivos, 78 tests
```

**4. Qué se revisa al escribir en el buscador.** Con Angular DevTools: pestaña *Profiler* → *Start recording*, escribe una letra en el buscador, *Stop*, y mira el ciclo. Si quieres los números sin la extensión, en modo desarrollo existe el mismo gancho que usa DevTools (`ng.ɵsetProfiler`, API interna) y este script lo aprovecha con Playwright:

```python
# scripts/perfilar-catalogo.py
"""Requiere `ng serve` (puerto 4200) y `pip install playwright`. Ejercicio 4 sin extensión: usa el mismo gancho que Angular DevTools (ng.ɵsetProfiler, solo en desarrollo)."""
from playwright.sync_api import sync_playwright
from collections import Counter
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.goto("http://localhost:4200/catalogo"); pg.wait_for_selector("app-libro-card")
    pg.evaluate("""() => {
      window.__revisados = [];
      ng.ɵsetProfiler((evento, instancia) => {
        if (evento === 2 /* TemplateUpdateStart */ && instancia) window.__revisados.push(instancia.constructor.name);
      });
    }""")
    def medir(accion, etiqueta):
        pg.evaluate("window.__revisados = []")
        accion(); pg.wait_for_timeout(150)
        print(etiqueta, dict(Counter(n.lstrip("_") for n in pg.evaluate("window.__revisados") if n.startswith("_"))))  # solo componentes
    medir(lambda: pg.type("input[type=search]", "d"), "Escribir 'd' en el buscador:")
    medir(lambda: pg.type("input[type=search]", "u"), "Escribir 'u':                 ")
    medir(lambda: pg.click("app-libro-card button"), "Reservar un libro:           ")
    medir(lambda: pg.click("button:has-text('Entrar como bibliotecario')"), "Iniciar sesión:              ")
    b.close()
```

> 🔎 **Salida real** (`ng serve`, catálogo con 2 libros por página):
>
> ```
> Escribir 'd' en el buscador: {'App': 1, 'CatalogoPage': 1, 'ListaLibros': 1, 'LibroCard': 2, 'FiltrosLibros': 1}
> Escribir 'u':                 {'App': 1, 'CatalogoPage': 1, 'ListaLibros': 1, 'LibroCard': 2, 'FiltrosLibros': 1, 'Paginador': 1}
> Reservar un libro:            {'App': 1, 'CatalogoPage': 1, 'ListaLibros': 1, 'LibroCard': 1, 'BotonMenu': 1, 'ResumenCarrito': 1, 'SelectorCantidad': 1}
> Iniciar sesión:               {'App': 1, 'CatalogoPage': 1, 'BotonMenu': 1}
> ```
>
> Al escribir se revisan los antepasados del *event* (`App`, `CatalogoPage`): aparecen porque lo que dispara el ciclo es un *event* (`input`), no solo un signal (§3); el buscador, la lista y las **2** tarjetas visibles, porque les cambia el input `termino`. **No** se revisan `Dashboard`, `ResumenCarrito`, `BuscadorAutores` ni `ListadoGastos`. El `Paginador` solo entra en la segunda letra, cuando cambia el total de resultados. Al reservar se revisa **una** tarjeta, no las dos: OnPush + signals en acción.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué hacía Zone.js y por qué Angular lo ha dejado de usar por defecto?
2. En una app zoneless, ¿qué provoca una *change detection*?
3. ¿Cuándo se revisa un component OnPush?
4. ¿Por qué mutar un array no actualiza la *view* y cómo lo arreglas?
5. ¿Qué diferencia hay entre `markForCheck()` y `detectChanges()`?
6. ¿Para qué sirve `afterRenderEffect` y por qué separa lecturas y escrituras?
