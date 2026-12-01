# 53 · Formularios (*forms*)

> **Objetivo:** dominar los tres sistemas de *forms* de Angular y saber cuál usar: **Signal Forms** (estables en Angular 22, la opción recomendada para código nuevo), ***typed reactive forms*** (lo que encontrarás en casi todos los proyectos existentes) y *template-driven forms* (formularios muy simples). Validación síncrona, asíncrona (*async validation*) y entre campos (*cross-field validation*), listas dinámicas, *custom controls* (`ControlValueAccessor` y la alternativa con signals), *submit* con errores del servidor y accesibilidad (*a11y*).
>
> **Documentación oficial:** [Forms overview](https://angular.dev/guide/forms) · [Signal Forms](https://angular.dev/guide/forms/signals/overview) · [Signal Forms: validación](https://angular.dev/guide/forms/signals/validation) · [Signal Forms: envío](https://angular.dev/guide/forms/signals/form-submission) · [Reactive forms](https://angular.dev/guide/forms/reactive-forms) · [Typed forms](https://angular.dev/guide/forms/typed-forms) · [Validación](https://angular.dev/guide/forms/form-validation) · [Template-driven](https://angular.dev/guide/forms/template-driven-forms)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *forms* en Angular: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El alta de un libro: título, ISBN, páginas y autores. Con `<input>` sueltos y un botón parece poca cosa, hasta que lo haces bien:

1. **Leer y escribir los valores.** Copiar cada `input.value` a tu objeto al enviar, y al revés al editar un libro existente. Y `type="number"` te da un *string*.
2. **Validar, y cuándo enseñarlo.** Título obligatorio, ISBN de 13 dígitos… pero sin pintar todo en rojo nada más abrir la página: solo cuando el usuario ha pasado por el campo o ha intentado enviar.
3. **Validar contra la API.** "Ya existe un libro con ese ISBN" exige una *request*, sin lanzar una por tecla y sabiendo que, mientras tanto, el campo está "comprobando".
4. **Enviar.** Desactivar el botón para evitar el doble clic, no enviar si hay errores y, si DRF responde 400, poner cada mensaje **en su campo**.
5. **Listas.** Un gasto con N líneas que el usuario añade y quita, cada una con sus reglas.

Hacerlo a mano en cada pantalla son cientos de líneas repetidas. Un sistema de *forms* lo resuelve con tres piezas: un **modelo** con tus datos, un ***field tree*** (árbol de campos) que guarda el *state* de cada campo (`valid`, `touched`, `dirty`, `pending`…) y un ***schema*** de reglas de validación. Angular 22 tiene tres sistemas: **Signal Forms** (el nuevo y recomendado), ***reactive forms*** (los que encontrarás en casi cualquier proyecto existente) y ***template-driven forms*** (para lo muy simple).

### La idea en una imagen: tus datos, un árbol de campos y el *template*

![Modelo, árbol de campos y template de un Signal Form](img/53-signal-form.svg)

- **El modelo es un `signal` con tus datos**, y es la única fuente de verdad: para enviar, `this.modelo()`; para cargar un libro, `modelo.set(libro)`.
- **`form(modelo, schema)`** crea un campo por propiedad, con la misma forma que tus datos (`f.titulo`, `f.lineas[0].precio`). Cada campo es una función que devuelve su *state*, todo *signals*: `f.isbn().errors()`, `f.isbn().touched()`…
- **`[formField]`** une un `<input>` con un campo **en los dos sentidos** (*two-way binding*): lo que escribe el usuario llega al modelo, y lo que cambia tu código llega al `input`.
- **El *schema*** son funciones (`required`, `pattern`, `validate`, `validateHttp`) que se reevalúan solas cuando cambia el valor, o cuando cambia otro campo del que dependen.

Cuatro estados que se confunden:

| *State* | Significa | Para qué lo usas |
|---|---|---|
| `invalid()` / `errors()` | Alguna regla falla **ahora** (también al cargar, con el campo vacío) | Qué mensaje mostrar |
| `touched()` | El usuario **ha pasado** por el campo (*blur*) o ha intentado enviar | **Cuándo** mostrar los errores |
| `dirty()` | El usuario **ha cambiado** el valor | "Tienes cambios sin guardar" (`canDeactivate`) |
| `pending()` | Hay una validación asíncrona en curso | "Comprobando…", y no dar el valor por bueno todavía |

Y el *submit*, que es donde más código te ahorra:

![Qué pasa al pulsar Guardar en un form con formRoot](img/53-submit.svg)

Tres sistemas, una misma idea. Lo que cambia es **dónde vive el valor**:

| | Signal Forms | *Reactive forms* | *Template-driven* |
|---|---|---|---|
| El valor está en… | **Tu `signal`** (`modelo()`) | El `FormGroup` (`form.getRawValue()`) | Una propiedad con `[(ngModel)]` |
| Reaccionar a cambios | *Signals* (`computed`, `effect`) | Observables (`valueChanges`) | Poco control |
| Las reglas, en… | El *schema* de `form()` | *Validators* al crear cada `FormControl` | Atributos HTML (`required`, `minlength`) |
| Úsalo para | **Código nuevo** | Proyectos existentes | Un buscador de un campo |

### Pruébalo: un Signal Form de principio a fin, en 40 líneas

Crea este test y ejecútalo con `ng test --watch=false --include src/app/formulario.spec.ts --reporters=verbose`.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/formulario.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// src/app/formulario.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { form, FormField, pattern, required, submit } from '@angular/forms/signals';

@Component({
  imports: [FormField],
  template: `<input [formField]="f.titulo" /> <input [formField]="f.isbn" />`,
})
class AltaLibro {
  readonly modelo = signal({ titulo: '', isbn: '' }); // los datos: la única fuente de verdad
  readonly f = form(this.modelo, (r) => {              // el schema: las reglas
    required(r.titulo, { message: 'El título es obligatorio' });
    required(r.isbn, { message: 'El ISBN es obligatorio' });
    pattern(r.isbn, /^97[89]\d{10}$/, { message: 'ISBN-13 no válido' });
  });
}

it('modelo, campos, reglas y submit', async () => {
  const fixture = TestBed.createComponent(AltaLibro);
  await fixture.whenStable();
  const { modelo, f } = fixture.componentInstance;
  const [titulo, isbn] = fixture.nativeElement.querySelectorAll('input') as NodeListOf<HTMLInputElement>;
  const errores = () => [...f.titulo().errors(), ...f.isbn().errors()].map((e) => e.message);

  console.log('1. al cargar    →', 'valid:', f().valid(), '| touched:', f.isbn().touched(), '|', errores());

  isbn.value = '123';
  isbn.dispatchEvent(new Event('input')); // el usuario escribe…
  isbn.dispatchEvent(new Event('blur'));  // …y sale del campo
  console.log('2. escribe 123  →', 'modelo:', modelo(), '| touched:', f.isbn().touched(), '| dirty:', f.isbn().dirty());

  let llamadas = 0;
  await submit(f, async () => (llamadas++, null));
  console.log('3. submit       →', 'action llamada', llamadas, 'veces |', errores());

  modelo.set({ titulo: 'Dune', isbn: '9780441172719' }); // el código cambia el modelo…
  await fixture.whenStable();
  console.log('4. modelo.set   →', 'inputs:', titulo.value, isbn.value, '| valid:', f().valid());

  await submit(f, async () => [{ kind: 'servidor', message: 'Ya existe un libro con ese ISBN', fieldTree: f.isbn }]);
  console.log('5. 400 de DRF   →', errores());
});
```

Salida (sin las líneas `stdout | …` de Vitest):

```text
1. al cargar    → valid: false | touched: false | [ 'El título es obligatorio', 'El ISBN es obligatorio' ]
2. escribe 123  → modelo: { titulo: '', isbn: '123' } | touched: true | dirty: true
3. submit       → action llamada 0 veces | [ 'El título es obligatorio', 'ISBN-13 no válido' ]
4. modelo.set   → inputs: Dune 9780441172719 | valid: true
5. 400 de DRF   → [ 'Ya existe un libro con ese ISBN' ]
```

Lo que tienes que ver:

- **Al cargar ya hay errores**, pero `touched` es `false`. Por eso el *template* del módulo muestra los mensajes con `@if (f.titulo().touched() && f.titulo().invalid())`: no regañes al usuario antes de que haga nada.
- **Los dos sentidos del *binding***: escribir en el `input` cambió `modelo()` (2); `modelo.set(...)` cambió los `input`s (4). Nunca "lees el formulario": lees tu `signal`.
- **El *submit* no llama a `action` si hay errores** (3). Y lo que devuelve `action` con un `fieldTree` aparece en `errors()` de ese campo (5): así llegan los 400 de DRF a su sitio.
- Juega con ello: quita el `required(r.isbn, …)` y la línea 1 ya no mostrará error de ISBN: `pattern` no se queja de un campo vacío; de eso se encarga `required`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `signal` del modelo | Los datos, tipados, en un sitio | Copiar valores entre el `input` y tu objeto a mano |
| `form(modelo, schema)` | Un campo con *state* por propiedad | Sin `touched`, `dirty` ni `errors` |
| `[formField]` | *Two-way binding* `input` ↔ modelo | El `input` y el modelo se desincronizan |
| `required` antes que `pattern`/`min` | El vacío da un único error claro | Un campo vacío pasa la validación |
| `touched()` en el `@if` | Errores solo cuando tocan | Todo en rojo nada más cargar |
| `validateHttp` + `debounce` | Comprobar en la API sin una *request* por tecla | Duplicados que solo descubres al enviar, o 13 *requests* por ISBN |
| `applyEach` | Reglas para cada elemento de una lista | Las líneas añadidas después no se validan |
| `[formRoot]` + `submission.action` | Marca todo, no envía con errores, `submitting()` | Doble envío y errores invisibles |
| `erroresDelServidor` | Los 400 de DRF en su campo | Un mensaje genérico "algo ha ido mal" |
| `FormValueControl` (o `ControlValueAccessor`) | Tus propios controles funcionan con `[formField]` | Un selector propio que no se valida ni se marca como tocado |

### Dónde lo verás en Gastos

- **El formulario de movimiento** (`features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.ts`, módulo 80): Signal Forms con `required`, `min(r.importe, 0.01)`, una fecha que no puede ser futura (`validate`) y `submission.action`.
- **Los 400 de la API en su campo** (`core/http/errores-formulario.ts`, módulo 80): el mismo `erroresDelServidor` de este módulo.
- **Un control propio** (`shared/components/selector-categoria/selector-categoria.ts`, módulo 80): `SelectorCategoria implements FormValueControl<number | null>`.
- **Revisar un ticket** (`features/tickets/pages/revisar-ticket/revisar-ticket.ts`, módulo 81) y **el login** (`features/auth/pages/login/login.ts`, módulo 80): más Signal Forms con *submit* y errores del servidor.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Abres el alta de libro y todos los campos salen en rojo antes de escribir nada. ¿Qué falta en el <i>template</i>?</summary>

Comprobar `touched()`: `@if (f.titulo().touched() && f.titulo().invalid())`. Los errores existen desde el principio (el campo vacío no cumple `required`); lo que decides es **cuándo** enseñarlos. El *submit* marca todos los campos como *touched*, así que al intentar enviar sí aparecen.
</details>

<details>
<summary>2. Tras guardar con éxito, el <code>canDeactivate</code> pregunta "¿Salir sin guardar?". ¿Por qué?</summary>

Porque `dirty()` significa "el usuario ha cambiado algo", no "hay cambios sin guardar": tras el *submit* el formulario **sigue** `dirty`. Hay que llevar la cuenta aparte (la *signal* `guardado` de la solución del ejercicio) o volver a cargar el modelo.
</details>

<details>
<summary>3. En Signal Forms, ¿dónde lees los datos para enviarlos a la API? ¿Y en <i>reactive forms</i>?</summary>

En Signal Forms, en tu modelo: `this.modelo()`. En *reactive forms*, en el `FormGroup`: `form.getRawValue()` (no `form.value`, que se salta los controles deshabilitados).
</details>

<details>
<summary>4. La API responde 400 con <code>{"isbn": ["Ya existe."]}</code>. ¿Cómo llega ese mensaje debajo del campo ISBN?</summary>

`action` devuelve `[{ kind: 'servidor', message: 'Ya existe.', fieldTree: f.isbn }]`; el *form* lo añade a `f.isbn().errors()` y el *template* lo pinta como cualquier otro error. `erroresDelServidor` hace esa traducción para todos los campos, también los anidados (`lineas.1.precio`).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: cuál de los tres sistemas elegir (§1); en Signal Forms, el modelo y el *field tree* (§2), las reglas (§3-5), las listas (§6), el *submit* (§7) y los controles propios (§8); los *reactive forms*, con *validators*, `FormArray` y `ControlValueAccessor` (§9-14); y los *template-driven* (Parte C). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Tres sistemas, una decisión

| | Signal Forms (v22) | *Typed reactive forms* | *Template-driven* |
|---|---|---|---|
| Modelo | **Una signal** con tus datos | Árbol de `FormControl`/`FormGroup` | `ngModel` en el *template* |
| Validación | Funciones del *schema* (`required`, `validate`…) | *Validator functions* | Atributos HTML + *directives* |
| Reactividad (*reactivity*) | Signals | Observables (`valueChanges`) | Implícita |
| Tipado (*typing*) | Completo, a partir del modelo | Completo (desde v14) | Débil |
| Uso recomendado | **Código nuevo** | Proyectos existentes, librerías que lo requieren | *Forms* de 1-3 campos |

En el curso: **Signal Forms** para los *forms* de la app; *reactive forms* explicados a fondo porque los vas a encontrar en el trabajo, y cómo conviven.

---

## Parte A · Signal Forms

### 2. El modelo es una signal

```ts
import { Component, signal } from '@angular/core';
import { FieldTree, form, FormField, FormRoot, required, minLength, min, max, pattern } from '@angular/forms/signals';

interface DatosLibro {
  titulo: string;
  isbn: string;
  paginas: number | null;
  publicado: string;          // 'yyyy-mm-dd' (input type="date")
  sinopsis: string;
}

@Component({
  selector: 'app-formulario-libro',
  imports: [FormField, FormRoot],
  templateUrl: './formulario-libro.html',
})
export class FormularioLibro {
  protected readonly modelo = signal<DatosLibro>({ titulo: '', isbn: '', paginas: null, publicado: '', sinopsis: '' });

  protected readonly f = form(this.modelo, (ruta) => {
    required(ruta.titulo, { message: 'El título es obligatorio' });
    minLength(ruta.titulo, 2, { message: 'Mínimo 2 caracteres' });
    required(ruta.isbn, { message: 'El ISBN es obligatorio' });
    pattern(ruta.isbn, /^97[89]\d{10}$/, { message: 'ISBN-13 no válido (sin guiones)' });   // la API exige 13 dígitos (módulo 33)
    min(ruta.paginas, 1, { message: 'Al menos 1 página' });
    max(ruta.paginas, 5000, { message: 'Como mucho 5000 páginas' });
  });

  /** Los errores se ven (y se anuncian) cuando el campo está touched: al salir de él o al enviar. */
  protected mostrarError(campo: FieldTree<unknown>): boolean {
    return campo().touched() && campo().invalid();
  }
}
```

```html
<!-- formulario-libro.html -->
<form [formRoot]="f">
  <label>
    Título
    <input [formField]="f.titulo"
           [attr.aria-invalid]="mostrarError(f.titulo)"
           [attr.aria-describedby]="mostrarError(f.titulo) ? 'error-titulo' : null" />
  </label>
  @if (mostrarError(f.titulo)) {
    <p id="error-titulo" class="errores">
      @for (e of f.titulo().errors(); track e) { <small class="error">{{ e.message }}</small> }
    </p>
  }

  <label>ISBN <input [formField]="f.isbn" /></label>
  <label>Páginas <input type="number" [formField]="f.paginas" /></label>
  <label>Publicado <input type="date" [formField]="f.publicado" /></label>
  <label>Sinopsis <textarea [formField]="f.sinopsis"></textarea></label>

  <button type="submit" [disabled]="f().submitting()">Guardar</button>
</form>
```

- `form(modelo, esquema)` crea un **árbol de campos** (*field tree*) con la misma forma que tus datos: `f.titulo`, `f.paginas`… (con anidados: `f.direccion.ciudad`; con arrays: `f.lineas[0].importe`).
- `[formField]` enlaza un `<input>`, `<select>`, `<textarea>` (o un *custom control*) con un campo, en **ambos sentidos** (*two-way binding*): escribir en el input cambia `modelo()`, y cambiar `modelo` actualiza el input.
- Cada campo es una función que devuelve su ***state***: `f.titulo()` → `value()`, `valid()`, `invalid()`, `errors()`, `touched()`, `dirty()`, `pending()`, `disabled()`, `hidden()`, `required()`… todo **signals**. `f()` es el *state* del *form* entero.
- `type="number"` convierte a número; un campo vacío es `null` (por eso `paginas: number | null`).
- 🔎 **Comprobado:** **no** pongas `name="…"` en un elemento con `[formField]`: el compilador lo rechaza (`NG8022: Setting the 'name' attribute is not allowed on nodes using the '[formField]' directive`). El `name` lo genera el *form*. Con `form(modelo, esquema, { name: 'libro' })` los campos salen como `name="libro.titulo"`, `name="libro.isbn"`…, útiles para el *autocomplete* del navegador y para localizarlos en los tests.
- 🔎 `minLength`, `pattern`, `min`… **no** dan error con el campo vacío: de eso se encarga `required`. Un título vacío muestra solo "obligatorio", no también "mínimo 2 caracteres".
- El modelo es la **única fuente de verdad** (*single source of truth*): no hay que "leer el *form*" para obtener los datos: `this.modelo()`.
- 🔎 **Comprobado:** `[formField]` **no** pone `aria-invalid` ni `aria-describedby` por ti. Un error que solo se ve en rojo no existe para un lector de pantalla: `aria-invalid` dice que el campo está mal y `aria-describedby` apunta al mensaje que dice por qué. Por eso cada campo los enlaza con `mostrarError()` (el mismo criterio que decide si el error se pinta).
- `track e` (por referencia): `errors()` devuelve objetos nuevos solo cuando cambian. Con `track e.kind`, dos errores del mismo tipo (dos `servidor`, por ejemplo) tendrían la misma clave.

### 3. Reglas del *schema*

```ts
import { applyEach, applyWhen, debounce, disabled, email, hidden, readonly, required, validate } from '@angular/forms/signals';

form(this.modelo, (r) => {
  required(r.email); email(r.email);

  // Condicionales: la regla se aplica solo si se cumple la condición (reactivo)
  required(r.empresa, { when: ({ valueOf }) => valueOf(r.tipo) === 'empresa' });
  hidden(r.empresa, ({ valueOf }) => valueOf(r.tipo) !== 'empresa');
  disabled(r.cuenta, ({ valueOf }) => !valueOf(r.domiciliar));
  readonly(r.id);

  // Validación propia
  validate(r.publicado, ({ value }) =>
    value() && value() > new Date().toISOString().slice(0, 10)
      ? { kind: 'futura', message: 'La fecha no puede ser futura' }
      : null,
  );

  debounce(r.isbn, 300);                     // el modelo se actualiza 300 ms después de dejar de escribir
});
```

- El parámetro del *schema* (`r`) es un árbol de **rutas**: dice *a qué campo* se aplica cada regla, pero no tiene valores (`r.titulo()` no existe). Los valores llegan a cada regla en su argumento: `value()` (el del propio campo), `valueOf(r.otro)` (el de otro campo) y `fieldTree` (el campo con su *state*, como `f.titulo`).
- Las reglas son **funciones reactivas**: dependen de otros signals o de otros campos (`valueOf`) y se reevalúan solas.
- `hidden`/`disabled` no quitan el campo del modelo: un campo oculto o deshabilitado **no se valida** ni bloquea el envío. Y `hidden` no esconde nada en pantalla: marca el campo (`f.empresa().hidden()`) y lo excluye de la validación. Ocultarlo es cosa del *template*: `@if (!f.empresa().hidden()) { <label>Empresa <input [formField]="f.empresa" /></label> }`.
- Mensajes: en la opción `message` de cada regla, o mapeando `kind` → texto en un *component* de errores reutilizable (mejor para i18n). Una regla sin `message` da un error solo con `kind` (`'minLength'`, `'required'`…): si el *template* pinta `e.message`, sale vacío.

### 4. Validación entre campos (*cross-field validation*)

```ts
interface Rango { desde: string; hasta: string; }

form(this.rango, (r) => {
  validate(r.hasta, ({ value, valueOf }) =>
    valueOf(r.desde) && value() && value() < valueOf(r.desde)
      ? { kind: 'rango', message: '"Hasta" debe ser posterior a "desde"' }
      : null,
  );
});
```

El error se coloca **en el campo** que el usuario debe corregir. Para errores que afectan a varios campos a la vez, `validateTree` puede devolver errores dirigidos a distintos campos (`{ kind, message, fieldTree: r.hasta }`).

### 5. Validación asíncrona (*async validation*) contra la API

```ts
import { validateHttp } from '@angular/forms/signals';

form(this.modelo, (r) => {
  validateHttp(r.isbn, {
    request: ({ value }) => (value().length >= 10 ? { url: '/api/v1/libros/', params: { isbn: value() } } : undefined),
    onSuccess: (resp: Paginado<LibroLista>) => (resp.count > 0 ? { kind: 'duplicado', message: 'Ya existe un libro con ese ISBN' } : null),
    onError: () => null,                                        // si la comprobación falla, no bloqueamos
  });
});
```

Mientras la *request* está en curso, `f.isbn().pending()` es `true`. En edición, recuerda excluir el propio libro (`resp.results.some(l => l.id !== id)`): si no, su ISBN "ya existe". Usa `debounce` para no lanzar una *request* por tecla (usa `httpResource` por dentro, así que cancela las anteriores y pasa por los *interceptors*). `validateAsync` es la versión genérica con un `resource` propio.

> 📝 En el proyecto, la *request* no se escribe en la página: la construye el *service* de la *feature* (`request: … this.api.comprobacionIsbn(isbn)`, ejercicio 1). La página no sabe de URLs ni de `HttpContext` (módulo 40, §9).

> 💡 La validación del servidor es la **definitiva** (el serializer de DRF, módulo 33). La del cliente es para dar *feedback* inmediato al usuario. Ambas deben coincidir en lo básico.

### 6. Listas dinámicas: un gasto con líneas

```ts
interface Linea { descripcion: string; cantidad: number; precio: number; }
interface Gasto { fecha: string; comercio: string; lineas: Linea[]; }

export class FormularioGasto {
  protected readonly modelo = signal<Gasto>({ fecha: hoy(), comercio: '', lineas: [lineaVacia()] });

  protected readonly f = form(this.modelo, (r) => {
    required(r.fecha);
    required(r.comercio);
    applyEach(r.lineas, (linea) => {
      required(linea.descripcion);
      min(linea.cantidad, 1);
      min(linea.precio, 0);
    });
    validate(r.lineas, ({ value }) => (value().length === 0 ? { kind: 'vacio', message: 'Añade al menos una línea' } : null));
  });

  protected readonly total = computed(() => this.modelo().lineas.reduce((s, l) => s + l.cantidad * l.precio, 0));

  anadirLinea() {
    this.modelo.update((g) => ({ ...g, lineas: [...g.lineas, lineaVacia()] }));
  }
  quitarLinea(i: number) {
    this.modelo.update((g) => ({ ...g, lineas: g.lineas.filter((_, j) => j !== i) }));
  }
}
```

```html
@for (linea of f.lineas; track linea; let i = $index) {
  <fieldset>
    <legend>Línea {{ i + 1 }}</legend>
    <label>Descripción <input [formField]="linea.descripcion" /></label>
    <label>Cantidad <input type="number" [formField]="linea.cantidad" /></label>
    <label>Precio <input type="number" step="0.01" [formField]="linea.precio" /></label>
    <button type="button" (click)="quitarLinea(i)" [attr.aria-label]="'Quitar línea ' + (i + 1)">✕</button>
  </fieldset>
}
<button type="button" (click)="anadirLinea()">Añadir línea</button>
<p>Total: {{ total() | currency }}</p>
```

Cada línea es un `<fieldset>` con su `<legend>`, y cada campo tiene su `<label>`: un `placeholder` no es una etiqueta (desaparece al escribir y no todos los lectores de pantalla lo leen), y sin el `<legend>` tres campos "Cantidad" seguidos no dicen de qué línea son.

`applyEach` aplica las reglas a **cada** elemento del array, también a los que se añadan después. Para listas, iteras el **árbol de campos** (`f.lineas`) y haces `track` por el propio campo (que es estable aunque cambien los valores).

### 7. *Submit* y errores del servidor

```ts
import { submit } from '@angular/forms/signals';

export class FormularioLibro {
  private readonly api = inject(CatalogoApi);
  private readonly router = inject(Router);
  protected readonly fallo = signal<string | null>(null);              // lo que no es de los datos (abajo)
  ...
  protected readonly f = form(this.modelo, esquemaLibro, {   // esquemaLibro: las reglas de §2, en una constante
    submission: {
      // con errores, el foco va al PRIMER campo inválido (en orden del DOM)
      onInvalid: (f) => f().errorSummary()[0]?.fieldTree().focusBoundControl(),
      action: async (f) => {
        this.fallo.set(null);
        try {
          const libro = await firstValueFrom(this.api.crearLibro(this.modelo()));
          this.router.navigate(['/catalogo/libros', libro.id]);
          return null;                                                // éxito
        } catch (e) {
          if (e instanceof ErrorApi && e.tipo === 'validacion') {
            return erroresDelServidor(e, f);                          // errores de DRF → en cada campo
          }
          this.fallo.set(e instanceof ErrorApi ? e.titulo : 'No se pudo guardar');   // red, 503…: aparte
          return null;
        }
      },
    },
  });
}
```

Con `[formRoot]="f"` en el `<form>`, al pulsar *Enviar*:

1. Se marcan todos los campos como *touched* (para que se vean los errores).
2. Si hay errores de validación, **no** se llama a `action`; se llama a `onInvalid`, que lleva el foco al primer campo con error. Sin eso, quien usa un lector de pantalla pulsa "Guardar"… y no oye nada. `errorSummary()` viene ordenado por posición en el DOM, y `focusBoundControl()` funciona con `<input>` y con controles propios que tengan un método `focus()` (como `SelectorAutores`, ejercicio 1).
3. Mientras `action` se ejecuta, `f().submitting()` es `true` (desactiva el botón).
4. Los errores que devuelva `action` se asignan a sus campos y se muestran como cualquier otro error. Se quitan solos cuando cambia el valor (el de su campo; los del formulario raíz, con cualquier cambio): hasta entonces el formulario es inválido y "Guardar" no vuelve a enviar.

#### Lo que no es un error de los datos: reintentos y ediciones a la vez

El punto 4 explica el `if` del `catch`: si `action` devolviera como error del formulario un fallo de red o un 503, el usuario no podría volver a pulsar "Guardar" sin tocar algo. Ese fallo no es de los datos (el mismo envío puede salir bien en un rato), así que va aparte, en la *signal* `fallo`. La versión completa añade lo que hace falta para reintentar sin duplicar y para las ediciones a la vez (`Idempotency-Key` e `If-Match`):

```ts
// features/catalogo/pages/formulario-libro/formulario-libro.ts
  /**
   * Un fallo que no es de los datos se muestra aparte: como error del formulario, "Guardar" no
   * volvería a enviar hasta cambiar algo (Signal Forms los quita cuando cambia el valor).
   */
  protected readonly fallo = signal<string | null>(null);
```

Y al repetir el envío entra la Parte C del módulo 39:

- **El alta lleva `Idempotency-Key`.** Si el primer `POST` llegó y lo que se perdió fue la respuesta, el segundo con la **misma** clave devuelve el libro ya creado (sin ella: "ya existe un libro con ese ISBN"). La clave es la misma mientras no cambien los datos, y otra en cuanto cambian (con la misma clave y otro cuerpo, el servidor responde 422):

  ```ts
  private readonly claveAlta = computed(() => {
    this.modelo(); // depende de los datos: si cambian, clave nueva
    return idDePeticion();
  });
  ```

  Un `computed` solo se recalcula cuando cambia algo de lo que lee: mientras el modelo sea el mismo, devuelve la misma clave.
- **La edición lleva `If-Match`** con la ETag del libro que se cargó, que `httpResource` expone en `headers()`:

  ```ts
  private readonly original = this.api.libroResource(this.idNumerico);
  // sin ETag, el servidor responde 428: mejor un error que pisar a ciegas el cambio de otro
  private readonly etag = computed(() => this.original.headers()?.get('ETag') ?? '');
  ```

  Si otra persona lo ha guardado entretanto, la API responde **412**: ese sí es un error del formulario (con estos datos no se puede guardar), con un botón para cargar la versión actual. `reload()` vuelve a pedir el libro: el `effect` lo vuelca en el modelo y la ETag nueva sustituye a la vieja.

```ts
// en submission.action
          } catch (e) {
            if (e instanceof ErrorApi && e.tipo === 'version_cambiada') {
              // otra persona lo ha cambiado mientras lo editabas (412): no se pisa su cambio
              return [{ kind: 'version_cambiada', message: e.titulo }];
            }
            if (e instanceof ErrorApi && e.tipo === 'validacion') {
              return erroresDelServidor(e, f); // errores 400 de DRF → en cada campo
            }
            // sin conexión, un 5xx…: no es un error de los datos, el mismo envío puede salir bien
            this.fallo.set(e instanceof ErrorApi ? e.titulo : 'No se pudo guardar');
            return null;
          }
```

Las piezas que lo unen:

```ts
  /** ¿Hubo un 412? Es un error del form raíz, sin fieldTree. */
  protected readonly versionCambiada = computed(() => this.f().errors().some((e) => e.kind === 'version_cambiada'));

  /** Tras un 412: la versión actual sustituye a la tuya (y su ETag, a la que tenías). */
  protected cargarVersionActual(): void {
    this.original.reload();
  }

  constructor() {
    effect(() => {                              // cuando llega el libro (o la versión nueva), al modelo
      if (!this.original.hasValue()) return;
      const l = this.original.value();
      this.modelo.set({ ...this.modelo(), titulo: l.titulo, isbn: l.isbn /* … y el resto de campos */ });
    });
  }
```

```html
  <!-- los errores del form raíz: el 412 y los non_field_errors -->
  @for (e of f().errors(); track e) {
    <p role="alert" class="error">{{ e.message }}</p>
  }
  @if (fallo(); as mensaje) {
    <p role="alert" class="error">{{ mensaje }}</p>
  }
  @if (versionCambiada()) {
    <button type="button" (click)="cargarVersionActual()">Cargar la versión actual</button>
  }
```

El formulario completo y sus tests (los dos casos: el 412 con la versión nueva cargada y la misma clave al repetir el alta) están en la solución.

```ts
// core/forms/errores-servidor.ts
import { FieldTree, ValidationError } from '@angular/forms/signals';

/** Convierte {"titulo": [...], "lineas.1.precio": [...]} (módulo 38) en errores de Signal Forms. */
export function erroresDelServidor(e: unknown, raiz: FieldTree<unknown>): ValidationError.WithOptionalFieldTree[] {
  if (!(e instanceof ErrorApi) || e.tipo !== 'validacion') {
    return [{ kind: 'servidor', message: e instanceof ErrorApi ? e.titulo : 'No se pudo guardar' }];   // error general
  }
  return Object.entries(e.errores).flatMap(([ruta, mensajes]) => {
    const campo = ruta === 'non_field_errors' ? undefined : buscarCampo(raiz, ruta.split('.'));
    return mensajes.map((message) => ({ kind: 'servidor', message, fieldTree: campo ?? raiz }));
  });
}

function buscarCampo(raiz: FieldTree<unknown>, partes: string[]): FieldTree<unknown> | undefined {
  let actual: any = raiz;
  for (const p of partes) {
    actual = actual?.[p];
    if (actual === undefined) return undefined;
  }
  return actual;
}
```

> 🔎 **Comprobado en Angular 22 (test con Vitest):** el `submit` no llama a `action` si hay errores de validación; marca los campos como *touched*; y los errores devueltos por `action` con `fieldTree` aparecen en `campo().errors()` (también los anidados como `lineas.1.precio`). Un error sin `fieldTree` queda en el *form* raíz (`f().errors()`).

Sin `formRoot` (por ejemplo, un botón fuera del `<form>`), llama a `submit(this.f)` tú mismo.

### 8. *Custom controls* con signals

Un *custom control* (selector de categoría con colores, *input* de importe con símbolo €) se integra con `[formField]` implementando `FormValueControl`: basta con un `model()` llamado `value`; el resto de miembros (*state* que recibe y *events* que emite) son opcionales:

```ts
import { FormValueControl } from '@angular/forms/signals';

@Component({
  selector: 'app-selector-categoria',
  templateUrl: './selector-categoria.html',
})
export class SelectorCategoria implements FormValueControl<number | null> {
  private static siguiente = 0;
  protected readonly nombre = `categoria-${SelectorCategoria.siguiente++}`;   // un name por grupo
  readonly value = model<number | null>(null);          // obligatorio: valor en ambos sentidos
  readonly disabled = input(false);                     // opcionales: el formulario los rellena…
  readonly invalid = input(false);
  readonly touch = output<void>();                      // …y este avisa de que el usuario lo ha "tocado"
  readonly categorias = input.required<Categoria[]>();
}
```

```html
<!-- selector-categoria.html -->
<fieldset>
  <legend>Categoría</legend>
  @for (c of categorias(); track c.id) {
    <label [style.--color]="c.color">
      <input type="radio" [name]="nombre" [value]="c.id" [checked]="c.id === value()"
             [disabled]="disabled()" (change)="value.set(c.id)" (blur)="touch.emit()" />
      {{ c.nombre }}
    </label>
  }
</fieldset>
```

```html
<app-selector-categoria [formField]="f.categoria" [categorias]="categorias()" />
```

Mucho más simple que el `ControlValueAccessor` de los *forms* clásicos (sección 13). Por dentro, **radios nativos**: con `<input type="radio">` en un `<fieldset>`, el navegador ya da las flechas, un solo Tab para el grupo y su nombre accesible (`<legend>`). Unos `<button>` con `role="radio"` *parecerían* lo mismo, pero todo eso habría que programarlo a mano.

---

## Parte B · *Typed reactive forms*

### 9. Lo básico

```ts
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

@Component({
  selector: 'app-login',
  imports: [ReactiveFormsModule],
  templateUrl: './login.html',
})
export class Login {
  private readonly fb = inject(FormBuilder).nonNullable;      // nonNullable: reset() vuelve al valor inicial, no a null
  protected readonly enviando = signal(false);

  protected readonly form = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    password: ['', [Validators.required, Validators.minLength(8)]],
  });

  private readonly email = viewChild.required<ElementRef<HTMLInputElement>>('email');
  private readonly password = viewChild.required<ElementRef<HTMLInputElement>>('password');

  protected mostrarError(campo: 'email' | 'password'): boolean {
    const control = this.form.controls[campo];
    return control.touched && control.invalid;
  }

  entrar() {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      (this.form.controls.email.invalid ? this.email : this.password)().nativeElement.focus();
      return;
    }
    const { email, password } = this.form.getRawValue();       // tipado: { email: string; password: string }
    ...
  }
}
```

```html
<!-- login.html -->
<form [formGroup]="form" (ngSubmit)="entrar()">
  <label>Email
    <input #email type="email" formControlName="email" autocomplete="username"
           [attr.aria-invalid]="mostrarError('email')"
           [attr.aria-describedby]="mostrarError('email') ? 'error-email' : null" />
  </label>
  @if (mostrarError('email')) { <small id="error-email" class="error">Obligatorio</small> }
  <label>Contraseña <input #password type="password" formControlName="password" autocomplete="current-password" /></label>
  <button type="submit" [disabled]="enviando()">Entrar</button>
</form>
```

Lo mismo que con Signal Forms: `aria-invalid` y `aria-describedby` a mano, y al enviar con errores, `markAllAsTouched()` y el foco al primer campo que falla (aquí, con `viewChild` sobre `#email`/`#password`). El botón no se desactiva cuando el *form* es inválido: un botón desactivado no explica nada; uno activo que, al pulsarlo, marca los errores y lleva el foco, sí.

- `FormControl<T>`, `FormGroup<{...}>`, `FormArray<FormControl<T>>`: **tipados** desde Angular 14. `form.value` es `Partial<...>` (los controles deshabilitados no aparecen); `getRawValue()` incluye todos.
- `valueChanges`/`statusChanges` son Observables (y desde v18, `events` unifica cambios de valor, *status*, *touched* y *pristine*). Haz `unsubscribe` (módulo 48).
- En *zoneless*, el *template* se actualiza porque los *events* del DOM marcan el *component* (módulo 49). Pero `form.invalid` o `control.touched` no son *signals*: si el formulario cambia fuera de un *event* del *template* (un `patchValue()` cuando llega una *response*, un *async validator* que termina), el *template* no se repinta. Lee el *state* como *signal*, `protected readonly estado = toSignal(this.form.statusChanges, { initialValue: this.form.status })`, o carga los datos antes de crear el formulario.

### 10. *Custom validators* y entre campos

```ts
export function validarIsbn(control: AbstractControl<string>): ValidationErrors | null {
  const v = control.value?.replace(/-/g, '') ?? '';
  return v === '' || /^(97[89])?\d{9}[\dX]$/.test(v) ? null : { isbn: true };
}

export const rangoFechas: ValidatorFn = (grupo) => {
  const { desde, hasta } = (grupo as FormGroup).getRawValue();
  return desde && hasta && hasta < desde ? { rango: true } : null;
};

this.fb.group({ desde: [''], hasta: [''] }, { validators: rangoFechas });
```

Un *validator* de grupo deja su error en el grupo, no en un control: se muestra con `@if (form.hasError('rango')) { … }`, y los controles `desde` y `hasta` siguen siendo válidos.

### 11. *Async validators*

```ts
export function isbnUnico(api: CatalogoApi): AsyncValidatorFn {
  return (control) =>
    timer(300).pipe(                                            // debounce: si cambia antes, se cancela
      switchMap(() => api.existeIsbn(control.value)),
      map((existe) => (existe ? { duplicado: true } : null)),
      catchError(() => of(null)),
    );
}

isbn: ['', { validators: [Validators.required, validarIsbn], asyncValidators: [isbnUnico(this.api)] }],
```

- `api.existeIsbn(isbn)` es un método que añadirías a `CatalogoApi` (un `GET /libros/?isbn=…` que devuelve si hay resultados).
- Angular se da de baja del *validator* anterior cuando el valor vuelve a cambiar: por eso un `timer(300)` delante hace de *debounce*. Mientras espera, `control.pending` es `true` (el `pending()` de Signal Forms).
- Elige una de dos: `timer` (valida mientras se escribe) o `updateOn: 'blur'` en las opciones del control (valida al salir del campo; entonces el `timer` sobra).

### 12. `FormArray`

```ts
protected readonly form = this.fb.group({
  comercio: ['', Validators.required],
  lineas: this.fb.array([this.nuevaLinea()]),
});

nuevaLinea() {
  return this.fb.group({ descripcion: ['', Validators.required], cantidad: [1, Validators.min(1)], precio: [0] });
}
get lineas() { return this.form.controls.lineas; }
anadir() { this.lineas.push(this.nuevaLinea()); }
quitar(i: number) { this.lineas.removeAt(i); }
```

`lineas.controls` es el equivalente de iterar `f.lineas` en Signal Forms; `track l` va por el control, no por `$index` (al quitar una línea, los índices se desplazan).

```html
<div formArrayName="lineas">
  @for (l of lineas.controls; track l; let i = $index) {
    <fieldset [formGroupName]="i">
      <input formControlName="descripcion" />
      <input type="number" formControlName="cantidad" />
    </fieldset>
  }
</div>
```

### 13. `ControlValueAccessor` (*custom controls* en *forms* clásicos)

Para que un *component* funcione con `formControlName`/`ngModel`:

```ts
@Component({
  selector: 'app-input-importe',
  templateUrl: './input-importe.html',
  providers: [{ provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => InputImporte), multi: true }],
})
export class InputImporte implements ControlValueAccessor {
  protected readonly texto = signal('');
  protected readonly deshabilitado = signal(false);
  private onChange: (v: number | null) => void = () => {};
  private onTouched: () => void = () => {};

  writeValue(v: number | null) { this.texto.set(v == null ? '' : String(v).replace('.', ',')); }  // modelo → vista
  registerOnChange(fn: (v: number | null) => void) { this.onChange = fn; }
  registerOnTouched(fn: () => void) { this.onTouched = fn; }
  setDisabledState(d: boolean) { this.deshabilitado.set(d); }

  protected cambiar(t: string) {                                                                    // vista → modelo
    this.texto.set(t);
    // "1.234,56": con coma, el punto es de miles. "1234.56" (teclado numérico del móvil): el punto es el decimal
    const n = Number(t.includes(',') ? t.replace(/\./g, '').replace(',', '.') : t);
    this.onChange(t.trim() === '' || Number.isNaN(n) ? null : n);
  }
  protected alTocar() { this.onTouched(); }
}
```

```html
<!-- input-importe.html -->
<input
  #campo
  inputmode="decimal"
  [value]="texto()"
  [disabled]="deshabilitado()"
  (input)="cambiar(campo.value)"
  (blur)="alTocar()"
/>
€
```

Quién llama a cada método:

| Método | Quién lo llama, y cuándo | En `FormValueControl` (§8) |
|---|---|---|
| `writeValue(v)` | Angular, cuando el valor cambia desde el código (modelo → vista) | `value` (el `model()`) |
| `registerOnChange(fn)` | Angular, una vez; tú llamas a `fn(valor)` cuando el usuario escribe (vista → modelo) | `value.set()` |
| `registerOnTouched(fn)` | Angular, una vez; tú llamas a `fn()` en el `blur` | `touch.emit()` |
| `setDisabledState(d)` | Angular, al hacer `control.disable()` o `enable()` | `disabled = input()` |

`NG_VALUE_ACCESSOR` registra el *component* como control; `multi: true` porque es una lista de *accessors*; `forwardRef` porque la clase se nombra dentro de su propio decorador, antes de existir.

Con `inputmode="decimal"`, el teclado numérico de muchos móviles solo ofrece el punto. Por eso `cambiar()` acepta las dos notaciones: si hay coma, el punto es de miles ("1.234,56"); si no, el punto es el decimal ("1234.56").

### 14. Convivencia

Los *forms* clásicos y Signal Forms pueden convivir en la misma app (cada *form* usa uno). Hay utilidades de compatibilidad (`@angular/forms/signals/compat`) para usar un `FormControl` existente dentro de un Signal Form durante una migración gradual.

---

## Parte C · *Template-driven* (solo para lo muy simple)

```html
<form #f="ngForm" (ngSubmit)="buscar(f.value)">
  <input name="q" [(ngModel)]="termino" required minlength="2" />
  <button [disabled]="f.invalid">Buscar</button>
</form>
```

Con `FormsModule`. Cómodo para un buscador o un *form* de dos campos; para todo lo demás, Signal Forms.

---

## 15. Buenas prácticas comunes

- **Muestra errores cuando el campo está *touched*** (o tras intentar enviar), no mientras el usuario escribe por primera vez.
- **Accesibilidad**: `<label>` asociado a cada campo, `aria-invalid` y `aria-describedby` apuntando al mensaje de error, foco en el primer campo con error al enviar (§2 y §7; el módulo 59 lo comprueba con axe y el teclado).
- `autocomplete` correcto (`email`, `current-password`, `new-password`, `postal-code`) y `inputmode` en móviles.
- Desactiva el botón mientras se envía (evita el doble *submit*) y muestra el progreso.
- Guarda borradores de *forms* largos (por ejemplo, en `localStorage` con un `effect`) y avisa al salir con cambios sin guardar (`canDeactivate`, módulo 50).

---

## ❌ Errores típicos

- Validar solo en el cliente.
- Mostrar todos los errores en rojo nada más cargar el *form*.
- Duplicar el *state*: copiar valores del *form* a otros signals a mano (en Signal Forms el modelo ya es un signal).
- `form.value` en *reactive forms* esperando los campos deshabilitados (usa `getRawValue()`).
- *Subscriptions* a `valueChanges` sin `unsubscribe`.
- Ignorar los errores 400 del servidor en vez de mostrarlos en cada campo.
- `track $index` en listas de campos que se reordenan o se borran.
- Devolver desde `action` un fallo de red o un 5xx como error del formulario: "Guardar" no vuelve a enviar hasta que el usuario cambie algo.
- Repetir el alta tras un fallo con una `Idempotency-Key` nueva (crea otro) o con la misma y otros datos (422); editar sin `If-Match` (pisa el cambio de otro).

---

## 🏋️ Ejercicio

1. Haz el *form* de alta/edición de libro con Signal Forms: reglas de título, ISBN (patrón + `validateHttp` de duplicados con `debounce`), páginas y fecha no futura.
2. Envía con `submission.action` y muestra los errores 400 de DRF en sus campos con `erroresDelServidor`.
3. Haz el *form* de gasto con líneas dinámicas (`applyEach`) y total calculado.
4. Crea `SelectorCategoria` como `FormValueControl` y úsalo en el gasto.
5. Haz el login con *typed reactive forms* (`nonNullable`), y el `InputImporte` con `ControlValueAccessor`.
6. Añade `canDeactivate` al *form* de libro cuando `f().dirty()`. Ojo: tras guardar con éxito, el *form* **sigue** `dirty`; si navegas al detalle desde `action`, el *guard* preguntaría.
<details>
<summary>Solución</summary>

**1 y 2. Alta y edición de libro.** Un solo *component* para las dos *routes* (`/catalogo/nuevo` y `/catalogo/libros/:id/editar`). En edición, `id` llega como input y el libro se vuelca en el modelo. Los autores se eligen con un *custom control* (el ejercicio 4 aplicado aquí también), `SelectorAutores`, que es *presentational*: avisa de lo que se escribe (`buscar`) y pinta las sugerencias que le pasan. Busca la página, con `AutoresApi` (`core/autores/`, la misma del buscador de la barra lateral, que aquí gana un tamaño de página y los tipos generados):

```ts
// core/forms/errores-servidor.ts
import { FieldTree, ValidationError } from '@angular/forms/signals';
import { ErrorApi } from '../http/errores';

/** Convierte {"titulo": [...], "lineas.1.precio": [...]} (módulo 38) en errores de Signal Forms. */
export function erroresDelServidor(
  e: unknown,
  raiz: FieldTree<unknown>,
): ValidationError.WithOptionalFieldTree[] {
  if (!(e instanceof ErrorApi) || e.tipo !== 'validacion') {
    // error general (403, 500, sin conexión…): sin fieldTree → queda en el formulario raíz
    return [{ kind: 'servidor', message: e instanceof ErrorApi ? e.titulo : 'No se pudo guardar' }];
  }
  return Object.entries(e.errores).flatMap(([ruta, mensajes]) => {
    const campo = ruta === 'non_field_errors' ? undefined : buscarCampo(raiz, ruta.split('.'));
    return mensajes.map((message) => ({ kind: 'servidor', message, fieldTree: campo ?? raiz }));
  });
}

function buscarCampo(raiz: FieldTree<unknown>, partes: string[]): FieldTree<unknown> | undefined {
  let actual: unknown = raiz;
  for (const p of partes) {
    actual = (actual as Record<string, unknown> | undefined)?.[p];
    if (actual === undefined) return undefined;
  }
  return actual as FieldTree<unknown>;
}
```

```ts
// core/autores/autores-api.ts
import { httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';
import { Autor, Paginado } from '../api/tipos';
import { APP_CONFIG } from '../config';

/** GET /api/v1/autores/?search= con httpResource. Se llama en un contexto de inyección. */
@Service()
export class AutoresApi {
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  /** Busca con 2 letras o más; con menos, el recurso se queda en reposo (sin petición). */
  buscar(termino: Signal<string>, tamano?: number) {
    return httpResource<Paginado<Autor>>(() => {
      const t = termino();
      if (t.length < 2) return undefined;
      const params: Record<string, string | number> = { search: t };
      if (tamano) params['page_size'] = tamano;
      return { url: `${this.base}/autores/`, params };
    });
  }
}
```

`Autor` llega ya del esquema (y el `autores.models.ts` del módulo 47 desaparece); el catálogo lo reexporta con sus tipos, junto al modelo del formulario, `DatosLibro`:

```ts
// features/catalogo/interfaces/catalogo.models.ts — desde el módulo 51, los tipos salen del esquema OpenAPI
import type { Autor, LibroDetalle, LibroLista } from '../../../core/api/tipos';

/** Un libro tal como llega en los listados (GET /api/v1/libros/). */
export type Libro = LibroLista;
export type { Autor, LibroDetalle };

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

export interface DatosLibro {
  titulo: string;
  isbn: string;
  paginas: number | null;
  publicado: string; // 'yyyy-mm-dd' (input type="date"); '' = sin fecha
  sinopsis: string;
  autores_ids: number[];
}
```

```ts
// features/catalogo/components/selector-autores/selector-autores.ts
import {
  Component,
  computed,
  ElementRef,
  input,
  model,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { FormValueControl } from '@angular/forms/signals';
import { Autor } from '../../interfaces/catalogo.models';

/**
 * Control propio para Signal Forms: guarda los ids de los autores elegidos. Presentational: avisa
 * de lo que se escribe (buscar) y pinta las sugerencias que le da la página.
 */
@Component({
  selector: 'app-selector-autores',
  templateUrl: './selector-autores.html',
})
export class SelectorAutores implements FormValueControl<number[]> {
  readonly value = model<number[]>([]); // obligatorio: el valor, en ambos sentidos
  readonly disabled = input(false); // opcionales: los rellena el formulario…
  readonly invalid = input(false);
  readonly touch = output<void>(); // …y este avisa de que el usuario lo ha tocado
  /** Los autores ya conocidos (en edición, los del libro), para pintar sus nombres. */
  readonly iniciales = input<Autor[]>([]);

  /** Los autores que encajan con lo escrito (los busca la página). */
  readonly sugerencias = input<Autor[]>([]);
  readonly buscar = output<string>();

  protected readonly termino = signal('');
  private readonly campo = viewChild.required<ElementRef<HTMLInputElement>>('campo');

  private readonly conocidos = signal(new Map<number, Autor>());
  protected readonly elegidos = computed(() => {
    const mapa = new Map([...this.iniciales().map((a) => [a.id, a] as const), ...this.conocidos()]);
    return this.value()
      .map((id) => mapa.get(id))
      .filter((a): a is Autor => !!a);
  });

  /** focusBoundControl() (al enviar el formulario con errores) llama a este método. */
  focus(): void {
    this.campo().nativeElement.focus();
  }

  protected elegir(a: Autor): void {
    this.conocidos.update((m) => new Map(m).set(a.id, a));
    if (!this.value().includes(a.id)) this.value.update((ids) => [...ids, a.id]);
    this.escribir('');
    this.touch.emit();
  }

  protected escribir(texto: string): void {
    this.termino.set(texto);
    this.buscar.emit(texto);
  }

  protected quitar(id: number): void {
    this.value.update((ids) => ids.filter((x) => x !== id));
    this.touch.emit();
  }
}
```

```html
<!-- features/catalogo/components/selector-autores/selector-autores.html -->
<ul class="elegidos">
  @for (a of elegidos(); track a.id) {
    <li>
      {{ a.nombre }} {{ a.apellidos }}
      <button
        type="button"
        [attr.aria-label]="'Quitar ' + a.nombre"
        [disabled]="disabled()"
        (click)="quitar(a.id)"
      >
        ✕
      </button>
    </li>
  }
</ul>
<input
  #campo
  type="search"
  class="buscar-autor"
  placeholder="Buscar autor…"
  [value]="termino()"
  [disabled]="disabled()"
  [attr.aria-invalid]="invalid()"
  (input)="escribir(campo.value)"
  (blur)="touch.emit()"
/>
@if (sugerencias().length) {
  <ul class="sugerencias">
    @for (a of sugerencias(); track a.id) {
      <li>
        <button type="button" (click)="elegir(a)">{{ a.nombre }} {{ a.apellidos }}</button>
      </li>
    }
  </ul>
}
```

```ts
// features/catalogo/pages/formulario-libro/formulario-libro.ts
import { Component, computed, debounced, effect, inject, input, signal } from '@angular/core';
import {
  debounce,
  FieldTree,
  form,
  FormField,
  FormRoot,
  max,
  maxLength,
  min,
  minLength,
  pattern,
  required,
  validate,
  validateHttp,
} from '@angular/forms/signals';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { Autor, LibroLista, Paginado } from '../../../../core/api/tipos';
import { AutoresApi } from '../../../../core/autores/autores-api';
import { erroresDelServidor } from '../../../../core/forms/errores-servidor';
import { idDePeticion } from '../../../../core/http/cabeceras';
import { ErrorApi } from '../../../../core/http/errores';
import { CatalogoApi } from '../../services/catalogo-api';
import { SelectorAutores } from '../../components/selector-autores/selector-autores';
import { ConCambios } from '../../../../core/auth/interfaces/auth.models';
import { DatosLibro } from '../../interfaces/catalogo.models';
import { hoy } from '../../../../shared/utils/fechas';

const VACIO: DatosLibro = {
  titulo: '',
  isbn: '',
  paginas: null,
  publicado: '',
  sinopsis: '',
  autores_ids: [],
};

/** Alta (/catalogo/nuevo) y edición (/catalogo/libros/:id/editar) con Signal Forms. */
@Component({
  selector: 'app-formulario-libro',
  imports: [FormField, FormRoot, SelectorAutores, RouterLink],
  templateUrl: './formulario-libro.html',
})
export default class FormularioLibro implements ConCambios {
  private readonly api = inject(CatalogoApi);
  private readonly router = inject(Router);
  /** En edición llega de la ruta (:id); en alta, undefined. */
  readonly id = input<string>();
  private readonly idNumerico = computed(() => (this.id() ? Number(this.id()) : undefined));

  protected readonly modelo = signal<DatosLibro>({ ...VACIO });
  private readonly guardado = signal(false);

  // En edición: cargar el libro y volcarlo en el modelo
  private readonly original = this.api.libroResource(this.idNumerico);
  /** La versión que se está editando (módulo 39): va en If-Match al guardar. */
  // sin ETag, el servidor responde 428: mejor un error que pisar a ciegas el cambio de otro
  private readonly etag = computed(() => this.original.headers()?.get('ETag') ?? '');
  /**
   * Idempotency-Key del alta: la misma mientras no cambie lo que se envía (pulsar "Guardar" otra
   * vez tras un fallo de red no crea dos libros) y otra en cuanto cambia (si no, 422).
   */
  /**
   * Un fallo que no es de los datos se muestra aparte: como error del formulario, "Guardar" no
   * volvería a enviar hasta cambiar algo (Signal Forms los quita cuando cambia el valor).
   */
  protected readonly fallo = signal<string | null>(null);
  private readonly claveAlta = computed(() => {
    this.modelo(); // depende de los datos: si cambian, clave nueva
    return idDePeticion();
  });
  protected readonly autoresIniciales = signal<Autor[]>([]);

  // Sugerencias para el selector de autores: el término llega del selector; la búsqueda, aquí
  protected readonly terminoAutor = signal('');
  private readonly terminoAutorEstable = debounced(() => this.terminoAutor().trim(), 300);
  private readonly autores = inject(AutoresApi).buscar(this.terminoAutorEstable.value, 8);
  protected readonly sugerencias = computed(() =>
    this.autores.hasValue() ? this.autores.value().results : [],
  );

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.titulo, { message: 'El título es obligatorio' });
      minLength(r.titulo, 2, { message: 'Mínimo 2 caracteres' });
      maxLength(r.titulo, 200, { message: 'Máximo 200 caracteres' });

      required(r.isbn, { message: 'El ISBN es obligatorio' });
      // el servidor exige 13 dígitos (módulo 33); se admiten guiones al escribir
      pattern(r.isbn, /^97[89]-?(\d-?){9}\d$/, { message: 'ISBN-13 no válido (978… o 979…)' });
      debounce(r.isbn, 300);
      validateHttp(r.isbn, {
        request: ({ value }) => {
          const isbn = value().replace(/-/g, '');
          return /^97[89]\d{10}$/.test(isbn) ? this.api.comprobacionIsbn(isbn) : undefined;
        },
        onSuccess: (resp: Paginado<LibroLista>, { value }) =>
          resp.results.some(
            (l) => l.isbn === value().replace(/-/g, '') && l.id !== this.idNumerico(),
          )
            ? { kind: 'duplicado', message: 'Ya existe un libro con ese ISBN' }
            : null,
        onError: () => null, // si la comprobación falla, no bloqueamos (el servidor tiene la última palabra)
      });

      min(r.paginas, 1, { message: 'Al menos 1 página' });
      max(r.paginas, 5000, { message: 'Como mucho 5000 páginas' });

      validate(r.publicado, ({ value }) =>
        value() && value() > hoy()
          ? { kind: 'futura', message: 'La fecha no puede ser futura' }
          : null,
      );
      validate(r.autores_ids, ({ value }) =>
        value().length === 0 ? { kind: 'sin_autores', message: 'Indica al menos un autor' } : null,
      );
    },
    {
      name: 'libro', // los <input> reciben name="libro.titulo", "libro.isbn"… (útil para autocompletar y tests)
      submission: {
        // al enviar con errores, el foco va al PRIMER campo inválido (en orden del DOM): quien usa
        // lector de pantalla oye qué falla en vez de pulsar "Guardar"… y no oír nada
        onInvalid: (f) => f().errorSummary()[0]?.fieldTree().focusBoundControl(),
        action: async (f) => {
          this.fallo.set(null);
          const datos = this.modelo();
          const cuerpo = {
            ...datos,
            isbn: datos.isbn.replace(/-/g, ''),
            publicado: datos.publicado || null,
          };
          try {
            const id = this.idNumerico();
            const libro = await firstValueFrom(
              id
                ? this.api.actualizarLibro(id, cuerpo, this.etag())
                : this.api.crearLibro(cuerpo, this.claveAlta()),
            );
            this.guardado.set(true); // para que el canDeactivate no pregunte al salir
            await this.router.navigate(['/catalogo/libros', libro.id]);
            return null; // éxito
          } catch (e) {
            if (e instanceof ErrorApi && e.tipo === 'version_cambiada') {
              // otra persona lo ha cambiado mientras lo editabas (412): no se pisa su cambio
              return [{ kind: 'version_cambiada', message: e.titulo }];
            }
            if (e instanceof ErrorApi && e.tipo === 'validacion') {
              return erroresDelServidor(e, f); // errores 400 de DRF → en cada campo
            }
            // sin conexión, un 5xx…: no es un error de los datos, el mismo envío puede salir bien
            this.fallo.set(e instanceof ErrorApi ? e.titulo : 'No se pudo guardar');
            return null;
          }
        },
      },
    },
  );

  constructor() {
    effect(() => {
      if (!this.original.hasValue()) return;
      const l = this.original.value();
      this.modelo.set({
        titulo: l.titulo,
        isbn: l.isbn,
        paginas: l.paginas ?? null,
        publicado: l.publicado ?? '',
        sinopsis: l.sinopsis ?? '',
        autores_ids: l.autores.map((a) => a.id),
      });
      this.autoresIniciales.set(l.autores);
    });
  }

  /** Tras un 412: la versión actual sustituye a la tuya (y su ETag, a la que tenías). */
  protected cargarVersionActual(): void {
    this.original.reload();
  }

  protected readonly versionCambiada = computed(() =>
    this.f()
      .errors()
      .some((e) => e.kind === 'version_cambiada'),
  );

  /** Los errores se ven (y se anuncian) cuando el campo está touched: al salir de él o al enviar. */
  protected mostrarError(campo: FieldTree<unknown>): boolean {
    return campo().touched() && campo().invalid();
  }

  tieneCambios(): boolean {
    return this.f().dirty() && !this.guardado();
  }
}
```

```html
<!-- features/catalogo/pages/formulario-libro/formulario-libro.html -->
<h1>{{ id() ? 'Editar libro' : 'Nuevo libro' }}</h1>
<!-- cada campo: aria-invalid (está mal) y aria-describedby (por qué), que [formField] no pone -->
<form [formRoot]="f" novalidate>
  <label>
    Título
    <input
      [formField]="f.titulo"
      [attr.aria-invalid]="mostrarError(f.titulo)"
      [attr.aria-describedby]="mostrarError(f.titulo) ? 'error-titulo' : null"
    />
  </label>
  @if (mostrarError(f.titulo)) {
    <p id="error-titulo" class="errores">
      @for (e of f.titulo().errors(); track e) {
        <small class="error">{{ e.message }}</small>
      }
    </p>
  }

  <label>
    ISBN
    <input
      inputmode="numeric"
      [formField]="f.isbn"
      [attr.aria-invalid]="mostrarError(f.isbn)"
      [attr.aria-describedby]="mostrarError(f.isbn) ? 'error-isbn' : null"
    />
    @if (f.isbn().pending()) {
      <small aria-live="polite">Comprobando…</small>
    }
  </label>
  @if (mostrarError(f.isbn)) {
    <p id="error-isbn" class="errores">
      @for (e of f.isbn().errors(); track e) {
        <small class="error">{{ e.message }}</small>
      }
    </p>
  }

  <label>
    Páginas
    <input
      type="number"
      [formField]="f.paginas"
      [attr.aria-invalid]="mostrarError(f.paginas)"
      [attr.aria-describedby]="mostrarError(f.paginas) ? 'error-paginas' : null"
    />
  </label>
  @if (mostrarError(f.paginas)) {
    <p id="error-paginas" class="errores">
      @for (e of f.paginas().errors(); track e) {
        <small class="error">{{ e.message }}</small>
      }
    </p>
  }

  <label>
    Publicado
    <input
      type="date"
      [formField]="f.publicado"
      [attr.aria-invalid]="mostrarError(f.publicado)"
      [attr.aria-describedby]="mostrarError(f.publicado) ? 'error-publicado' : null"
    />
  </label>
  @if (mostrarError(f.publicado)) {
    <p id="error-publicado" class="errores">
      @for (e of f.publicado().errors(); track e) {
        <small class="error">{{ e.message }}</small>
      }
    </p>
  }

  <!-- el aria-invalid lo pone el propio selector en su <input> -->
  <fieldset [attr.aria-describedby]="mostrarError(f.autores_ids) ? 'error-autores' : null">
    <legend>Autores</legend>
    <app-selector-autores
      [formField]="f.autores_ids"
      [iniciales]="autoresIniciales()"
      [sugerencias]="sugerencias()"
      (buscar)="terminoAutor.set($event)"
    />
  </fieldset>
  @if (mostrarError(f.autores_ids)) {
    <p id="error-autores" class="errores">
      @for (e of f.autores_ids().errors(); track e) {
        <small class="error">{{ e.message }}</small>
      }
    </p>
  }

  <label>Sinopsis <textarea [formField]="f.sinopsis"></textarea></label>

  @for (e of f().errors(); track e) {
    <p role="alert" class="error">{{ e.message }}</p>
  }
  @if (fallo(); as mensaje) {
    <p role="alert" class="error">{{ mensaje }}</p>
  }
  @if (versionCambiada()) {
    <button type="button" (click)="cargarVersionActual()">Cargar la versión actual</button>
  }
  <button type="submit" [disabled]="f().submitting()">
    {{ f().submitting() ? 'Guardando…' : 'Guardar' }}
  </button>
  <a [routerLink]="id() ? ['/catalogo/libros', id()] : '/catalogo'">Cancelar</a>
</form>
```

```ts
// catalogo.routes.ts: el alta y la edición usan el mismo FormularioLibro
{ path: 'nuevo', title: 'Nuevo libro', canDeactivate: [cambiosSinGuardarGuard],
  loadComponent: () => import('./pages/formulario-libro/formulario-libro') },
{ path: 'libros/:id/editar', title: 'Editar libro', canDeactivate: [cambiosSinGuardarGuard],
  loadComponent: () => import('./pages/formulario-libro/formulario-libro') },
```

Y en el detalle, para quien tenga `catalogo.change_libro`: `<a [routerLink]="['/catalogo/libros', idNumerico(), 'editar']">Editar</a>`.

Decisiones que no son obvias:

- **ISBN-13:** el servidor exige 13 dígitos y valida el dígito de control (módulo 33). El cliente comprueba el formato (con guiones opcionales al escribir) y el servidor tiene la última palabra. Lo verás funcionar en la comprobación del final: un ISBN con el formato bien y el dígito de control mal pasa el cliente, y el 400 de DRF aparece **en el campo ISBN**.
- **`publicado: ''` → `null`** al enviar: DRF no acepta `""` en un `DateField`.
- **`SIN_AVISO_ERROR`** en la comprobación de duplicados: si falla, no debe salir un aviso global por algo que el usuario no ha pedido. La *request* (con su `HttpContext`) la construye `CatalogoApi.comprobacionIsbn(isbn)`; `validateHttp` solo la recibe:

  ```ts
  // features/catalogo/services/catalogo-api.ts (el método que añade este módulo)
  comprobacionIsbn(isbn: string): HttpResourceRequest {
    return {
      url: `${this.base}/libros/`,
      params: { search: isbn },
      context: new HttpContext().set(SIN_AVISO_ERROR, true),
    };
  }
  ```
- **`guardado`:** después de guardar, el *form* sigue `dirty()`. Sin esa *signal*, el `canDeactivate` preguntaría "¿salir sin guardar?" justo al navegar al libro recién guardado.

**3 y 4. Gasto con líneas y `SelectorCategoria`.** Aún no hay API de gastos (llega con el proyecto final), así que "guardar" muestra un aviso. Se monta en `/gastos/nuevo`. Es accesible como el de libro (§2): cada error, enlazado a su campo con `aria-invalid` y `aria-describedby`, y al enviar con errores el foco va al primero (`onInvalid` → `focusBoundControl()`). Para que eso funcione también con el control propio, `SelectorCategoria` recibe el `id` del mensaje (`descripcion`) y tiene un método `focus()`, que es lo que llama `focusBoundControl()`:

Los tipos del formulario, con los demás de la *feature* (y `Categoria` gana su `color`):

```ts
// features/gastos/interfaces/gastos.models.ts
export interface Categoria {
  id: number;
  nombre: string;
  color: string;
}

export interface LineaGasto {
  concepto: string;
  importe: number;
}

export interface GastoSimple {
  id: number;
  concepto: string;
}

export interface DatosLineaGasto {
  descripcion: string;
  cantidad: number;
  precio: number;
}

export interface DatosGasto {
  fecha: string;
  comercio: string;
  categoria: number | null;
  lineas: DatosLineaGasto[];
}
```

```ts
// features/gastos/components/selector-categoria/selector-categoria.ts
import { Component, ElementRef, input, model, output, viewChildren } from '@angular/core';
import { FormValueControl } from '@angular/forms/signals';
import { Categoria } from '../../interfaces/gastos.models';

/**
 * Control propio para Signal Forms: basta con un model() llamado value.
 *
 * Por dentro, <input type="radio"> nativos en un <fieldset> con <legend>: el navegador da las
 * flechas, un solo Tab para todo el grupo y su nombre accesible. Con <button role="radio"> habría
 * que programar todo eso a mano (roving tabindex).
 */
@Component({
  selector: 'app-selector-categoria',
  templateUrl: './selector-categoria.html',
  styleUrl: './selector-categoria.scss',
})
export class SelectorCategoria implements FormValueControl<number | null> {
  private static siguiente = 0;
  protected readonly nombre = `categoria-${SelectorCategoria.siguiente++}`; // un name por grupo
  private readonly radios = viewChildren<ElementRef<HTMLInputElement>>('radio');

  readonly value = model<number | null>(null); // obligatorio: valor en ambos sentidos
  readonly disabled = input(false); // opcionales: el formulario los rellena…
  readonly invalid = input(false);
  readonly touch = output<void>(); // …y este avisa de que el usuario lo ha "tocado"
  readonly categorias = input.required<Categoria[]>();
  readonly descripcion = input<string>(); // id del mensaje de error (aria-describedby)

  /** focusBoundControl() del formulario llama a este método (p. ej., al enviar con errores). */
  focus(): void {
    const radios = this.radios().map((r) => r.nativeElement);
    (radios.find((r) => r.checked) ?? radios[0])?.focus();
  }
}
```

```html
<!-- features/gastos/components/selector-categoria/selector-categoria.html -->
<fieldset [attr.aria-invalid]="invalid()" [attr.aria-describedby]="descripcion() || null">
  <legend>Categoría</legend>
  @for (c of categorias(); track c.id) {
    <label class="opcion" [style.--color]="c.color">
      <input
        #radio
        type="radio"
        [name]="nombre"
        [value]="c.id"
        [checked]="c.id === value()"
        [disabled]="disabled()"
        (change)="value.set(c.id)"
        (blur)="touch.emit()"
      />
      {{ c.nombre }}
    </label>
  }
</fieldset>
```

```scss
// features/gastos/components/selector-categoria/selector-categoria.scss
fieldset {
  display: flex;
  gap: 0.5rem;
  border: none;
  padding: 0;
}
.opcion {
  padding: 0.25rem 0.75rem;
  border: 2px solid var(--color);
  border-radius: 999px;
  cursor: pointer;
}
.opcion:has(input:checked) {
  background: var(--color);
  color: white;
}
.opcion:has(input:focus-visible) {
  outline: 2px solid var(--mat-sys-primary, currentColor);
  outline-offset: 2px;
}
/* el radio queda oculto a la vista pero sigue en el árbol de accesibilidad y recibe el foco */
input {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
}
```

```ts
// features/gastos/pages/nuevo-gasto/nuevo-gasto.ts
import { CurrencyPipe, formatCurrency } from '@angular/common';
import { Component, computed, inject, LOCALE_ID, signal } from '@angular/core';
import {
  applyEach,
  form,
  FormField,
  FormRoot,
  FieldTree,
  min,
  required,
  validate,
} from '@angular/forms/signals';
import { Avisos } from '../../../../core/avisos/avisos';
import { SelectorCategoria } from '../../components/selector-categoria/selector-categoria';
import { Categoria, DatosLineaGasto, DatosGasto } from '../../interfaces/gastos.models';
import { hoy } from '../../../../shared/utils/fechas';

const lineaVacia = (): DatosLineaGasto => ({ descripcion: '', cantidad: 1, precio: 0 });

/** Ejercicios 3 y 4: líneas dinámicas con applyEach, total calculado y un control propio. */
@Component({
  selector: 'app-nuevo-gasto',
  imports: [FormField, FormRoot, CurrencyPipe, SelectorCategoria],
  templateUrl: './nuevo-gasto.html',
})
export default class NuevoGasto {
  private readonly avisos = inject(Avisos);
  private readonly locale = inject(LOCALE_ID);
  protected readonly categorias: Categoria[] = [
    { id: 1, nombre: 'Súper', color: '#2e7d32' },
    { id: 2, nombre: 'Ocio', color: '#6a1b9a' },
    { id: 3, nombre: 'Casa', color: '#1565c0' },
  ];

  readonly modelo = signal<DatosGasto>({
    fecha: hoy(),
    comercio: '',
    categoria: null,
    lineas: [lineaVacia()],
  });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.fecha);
      required(r.comercio);
      required(r.categoria);
      applyEach(r.lineas, (linea) => {
        required(linea.descripcion);
        min(linea.cantidad, 1);
        min(linea.precio, 0);
      });
      validate(r.lineas, ({ value }) =>
        value().length === 0 ? { kind: 'vacio', message: 'Añade al menos una línea' } : null,
      );
    },
    {
      submission: {
        // al enviar con errores, el foco va al PRIMER campo inválido (en orden del DOM).
        // Sin esto, quien usa lector de pantalla pulsa "Guardar"… y no pasa nada audible.
        onInvalid: (campo) => campo().errorSummary()[0]?.fieldTree().focusBoundControl(),
        action: async () => {
          // aquí iría el POST a la API de gastos (proyecto final); de momento, un aviso
          const importe = formatCurrency(this.total(), this.locale, '€', 'EUR');
          this.avisos.exito(`Gasto de ${importe} guardado`);
          return null;
        },
      },
    },
  );

  readonly total = computed(() =>
    this.modelo().lineas.reduce((s, l) => s + (l.cantidad ?? 0) * (l.precio ?? 0), 0),
  );

  protected mostrarError(campo: FieldTree<unknown>): boolean {
    return campo().touched() && campo().invalid();
  }

  anadirLinea(): void {
    this.modelo.update((g) => ({ ...g, lineas: [...g.lineas, lineaVacia()] }));
  }

  quitarLinea(i: number): void {
    this.modelo.update((g) => ({ ...g, lineas: g.lineas.filter((_, j) => j !== i) }));
  }
}
```

```html
<!-- features/gastos/pages/nuevo-gasto/nuevo-gasto.html -->
<h1>Nuevo gasto</h1>
<form [formRoot]="f" novalidate>
  <!-- cada error, enlazado a su campo (aria-describedby) y marcado (aria-invalid) -->
  <label>
    Fecha
    <input type="date" [formField]="f.fecha" [attr.aria-invalid]="mostrarError(f.fecha)" />
  </label>
  <label>
    Comercio
    <input
      [formField]="f.comercio"
      [attr.aria-invalid]="mostrarError(f.comercio)"
      [attr.aria-describedby]="mostrarError(f.comercio) ? 'error-comercio' : null"
    />
  </label>
  @if (mostrarError(f.comercio)) {
    <small id="error-comercio" class="error">El comercio es obligatorio</small>
  }
  <app-selector-categoria
    [formField]="f.categoria"
    [categorias]="categorias"
    [descripcion]="mostrarError(f.categoria) ? 'error-categoria' : undefined"
  />
  @if (mostrarError(f.categoria)) {
    <small id="error-categoria" class="error">Elige una categoría</small>
  }

  @for (linea of f.lineas; track linea; let i = $index) {
    <fieldset class="linea">
      <legend>Línea {{ i + 1 }}</legend>
      <label>
        Descripción
        <input
          [formField]="linea.descripcion"
          [attr.aria-invalid]="mostrarError(linea.descripcion)"
          [attr.aria-describedby]="mostrarError(linea.descripcion) ? 'error-linea-' + i : null"
        />
      </label>
      <label>Cantidad <input type="number" [formField]="linea.cantidad" /></label>
      <label>Precio <input type="number" step="0.01" [formField]="linea.precio" /></label>
      <button type="button" (click)="quitarLinea(i)" [attr.aria-label]="'Quitar línea ' + (i + 1)">
        ✕
      </button>
      @if (mostrarError(linea.descripcion)) {
        <small [id]="'error-linea-' + i" class="error">Descripción obligatoria</small>
      }
    </fieldset>
  }
  @for (e of f.lineas().errors(); track e) {
    <small class="error" role="alert">{{ e.message }}</small>
  }
  <button type="button" (click)="anadirLinea()">Añadir línea</button>
  <p class="total">Total: {{ total() | currency }}</p>
  <button type="submit" [disabled]="f().submitting()">Guardar</button>
</form>
```

**5. Login con *typed reactive forms* y `InputImporte`:**

```ts
// core/auth/login/login.ts
import { Component, ElementRef, inject, input, signal, viewChild } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ErrorApi } from '../../http/errores';
import { AuthStore } from '../auth-store';
import { destinoSeguro } from '../destino';

/** Login con formularios reactivos tipados (módulo 53, parte B). */
@Component({
  selector: 'app-login',
  imports: [ReactiveFormsModule],
  templateUrl: './login.html',
})
export default class Login {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder).nonNullable; // reset() vuelve a '', no a null
  /** ?next=/prestamos (llega como input gracias a withComponentInputBinding) */
  readonly next = input<string>();
  protected readonly error = signal('');
  protected readonly enviando = signal(false);

  protected readonly form = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    password: ['', Validators.required], // la longitud mínima se exige al registrarse, no al entrar
  });

  private readonly email = viewChild.required<ElementRef<HTMLInputElement>>('email');
  private readonly password = viewChild.required<ElementRef<HTMLInputElement>>('password');

  protected mostrarError(campo: 'email' | 'password'): boolean {
    const control = this.form.controls[campo];
    return control.touched && control.invalid;
  }

  protected async entrar(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      // el foco, al primer campo que falla: quien usa lector de pantalla oye qué pasa
      const primero = this.form.controls.email.invalid ? this.email : this.password;
      primero().nativeElement.focus();
      return;
    }
    const { email, password } = this.form.getRawValue(); // tipado: { email: string; password: string }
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
  <!-- cada campo: aria-invalid (está mal) y aria-describedby (por qué) -->
  <form [formGroup]="form" (ngSubmit)="entrar()" novalidate>
    <label>
      Email
      <input
        #email
        type="email"
        formControlName="email"
        autocomplete="username"
        [attr.aria-invalid]="mostrarError('email')"
        [attr.aria-describedby]="mostrarError('email') ? 'error-email' : null"
      />
    </label>
    @if (mostrarError('email')) {
      <small id="error-email" class="error">
        {{ form.controls.email.hasError('required') ? 'Obligatorio' : 'Email no válido' }}
      </small>
    }
    <label>
      Contraseña
      <input
        #password
        type="password"
        formControlName="password"
        autocomplete="current-password"
        [attr.aria-invalid]="mostrarError('password')"
        [attr.aria-describedby]="mostrarError('password') ? 'error-password' : null"
      />
    </label>
    @if (mostrarError('password')) {
      <small id="error-password" class="error">Obligatoria</small>
    }
    @if (error()) {
      <p role="alert">{{ error() }}</p>
    }
    <button type="submit" [disabled]="enviando()">Entrar</button>
  </form>
</main>
```

```ts
// shared/components/input-importe/input-importe.ts
import { Component, forwardRef, signal } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';

/** Importe en formato español ("1.234,5") para formularios clásicos (formControlName/ngModel). */
@Component({
  selector: 'app-input-importe',
  templateUrl: './input-importe.html',
  providers: [
    { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => InputImporte), multi: true },
  ],
})
export class InputImporte implements ControlValueAccessor {
  protected readonly texto = signal('');
  protected readonly deshabilitado = signal(false);
  private onChange: (v: number | null) => void = () => {};
  private onTouched: () => void = () => {};

  writeValue(v: number | null): void {
    this.texto.set(v == null ? '' : String(v).replace('.', ',')); // modelo → vista
  }
  registerOnChange(fn: (v: number | null) => void): void {
    this.onChange = fn;
  }
  registerOnTouched(fn: () => void): void {
    this.onTouched = fn;
  }
  setDisabledState(d: boolean): void {
    this.deshabilitado.set(d);
  }

  protected cambiar(t: string): void {
    // vista → modelo. "1.234,56": con coma, el punto es de miles. "1234.56": sin coma, el punto es
    // el decimal (lo que escribe el teclado numérico de muchos móviles)
    this.texto.set(t);
    const n = Number(t.includes(',') ? t.replace(/\./g, '').replace(',', '.') : t);
    this.onChange(t.trim() === '' || Number.isNaN(n) ? null : n);
  }
  protected alTocar(): void {
    this.onTouched();
  }
}
```

```html
<!-- shared/components/input-importe/input-importe.html -->
<input
  #campo
  inputmode="decimal"
  [value]="texto()"
  [disabled]="deshabilitado()"
  (input)="cambiar(campo.value)"
  (blur)="alTocar()"
/>
€
```

**6.** El `cambiosSinGuardarGuard` del módulo 50 ya funciona: `FormularioLibro` implementa `ConCambios` con `f().dirty() && !guardado()`.

**Tests.** Recuerda que un `validateHttp` pendiente (*pending*) mantiene la app "inestable". En edición, al volcar el ISBN en el modelo se lanza la comprobación, y hay que responderla antes de esperar a la navegación:

```ts
// features/catalogo/pages/formulario-libro/formulario-libro.spec.ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { cambiosSinGuardarGuard } from '../../../../core/auth/guards';
import { erroresInterceptor } from '../../../../core/http/errores';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { hastaQue, responder } from '../../../../testing/responder';
import FormularioLibro from './formulario-libro';

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));
const DUNE = {
  id: 7,
  titulo: 'Dune',
  isbn: '9780441172719',
  publicado: '1965-08-01',
  paginas: 412,
  sinopsis: '',
  autores: [{ id: 1, nombre: 'Frank', apellidos: 'Herbert', slug: 'frank-herbert' }],
};

describe('FormularioLibro (Signal Forms)', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;
  /** El guard pregunta a Confirmaciones (un diálogo): en el test, una respuesta preparada. */
  const preguntar = vi.fn<Confirmaciones['preguntar']>();
  afterEach(() => preguntar.mockReset());
  const el = () => harness.routeNativeElement!;
  const campo = (n: string) => el().querySelector<HTMLInputElement>(`[name="libro.${n}"]`)!;
  const escribir = (n: string, v: string) => {
    campo(n).value = v;
    campo(n).dispatchEvent(new Event('input'));
    campo(n).dispatchEvent(new Event('blur'));
  };
  const errores = () => [...el().querySelectorAll('.error')].map((e) => e.textContent?.trim());

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(
          [
            { path: 'nuevo', component: FormularioLibro, canDeactivate: [cambiosSinGuardarGuard] },
            {
              path: 'libros/:id/editar',
              component: FormularioLibro,
              canDeactivate: [cambiosSinGuardarGuard],
            },
            { path: 'catalogo/libros/:id', children: [] },
            { path: 'otra', children: [] },
          ],
          withComponentInputBinding(),
        ),
        provideHttpClient(withInterceptors([erroresInterceptor])),
        provideHttpClientTesting(),
        { provide: Confirmaciones, useValue: { preguntar } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    harness = await RouterTestingHarness.create();
  });

  it('los <input> reciben name="libro.<campo>" del propio formulario', async () => {
    await harness.navigateByUrl('/nuevo');
    expect(campo('titulo')).not.toBeNull();
    expect(campo('isbn').getAttribute('name')).toBe('libro.isbn');
  });

  it('enviar vacío: no llama a la API y muestra los errores de todos los campos', async () => {
    await harness.navigateByUrl('/nuevo');
    el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    await harness.fixture.whenStable();
    // minLength y pattern NO se quejan de un valor vacío: eso es cosa de required
    expect(errores()).toEqual([
      'El título es obligatorio',
      'El ISBN es obligatorio',
      'Indica al menos un autor',
    ]);
    http.expectNone(() => true);
    // accesible: el campo dice que está mal y por qué, y el foco va al primero que falla
    expect(campo('titulo').getAttribute('aria-invalid')).toBe('true');
    const descrito = campo('titulo').getAttribute('aria-describedby')!;
    expect(document.getElementById(descrito)?.textContent?.trim()).toBe('El título es obligatorio');
    expect(document.activeElement).toBe(campo('titulo'));
    expect(campo('paginas').getAttribute('aria-invalid')).toBe('false');
  });

  it('reglas: fecha futura, páginas fuera de rango', async () => {
    await harness.navigateByUrl('/nuevo');
    escribir('publicado', '2999-01-01');
    escribir('paginas', '0');
    await harness.fixture.whenStable();
    expect(errores()).toEqual(['Al menos 1 página', 'La fecha no puede ser futura']);
    escribir('paginas', '6000');
    await harness.fixture.whenStable();
    expect(errores()).toContain('Como mucho 5000 páginas');
  });

  it('ISBN duplicado: validateHttp con debounce (una sola petición)', async () => {
    await harness.navigateByUrl('/nuevo');
    escribir('isbn', '978-0441');
    escribir('isbn', '978-0-441-17271-9');
    await esperar(350); // debounce de 300 ms
    const req = await responder(http, '/api/v1/libros/', {
      count: 1,
      results: [{ id: 3, isbn: '9780441172719', titulo: 'Dune' }],
    });
    expect(req.params.get('search')).toBe('9780441172719');
    await hastaQue(harness.fixture, () => errores().includes('Ya existe un libro con ese ISBN'));
    http.verify(); // y ninguna otra
  });

  it('errores 400 de DRF en su campo; los generales en el formulario', async () => {
    await harness.navigateByUrl('/nuevo');
    const cmp = harness.routeDebugElement!.componentInstance as FormularioLibro;
    // rellenamos el modelo directamente (los autores vienen de un control propio)
    cmp['modelo'].set({
      titulo: 'Dune',
      isbn: '9780441172719',
      paginas: 412,
      publicado: '',
      sinopsis: '',
      autores_ids: [1],
    });
    await esperar(350);
    await responder(http, '/api/v1/libros/', { count: 0, results: [] }); // sin duplicados
    await harness.fixture.whenStable();
    el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const post = await responder(
      http,
      '/api/v1/libros/',
      {
        type: 'validacion',
        title: 'Los datos enviados no son válidos.',
        errors: {
          isbn: ['Ya existe un libro con este ISBN.'],
          non_field_errors: ['Revisa los datos.'],
        },
      },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(post.method).toBe('POST');
    expect(post.body).toEqual({
      titulo: 'Dune',
      isbn: '9780441172719',
      paginas: 412,
      publicado: null, // '' → null para DRF
      sinopsis: '',
      autores_ids: [1],
    });
    await hastaQue(harness.fixture, () => errores().length > 0);
    expect(errores()).toContain('Ya existe un libro con este ISBN.');
    expect(el().querySelector('[role=alert]')?.textContent).toBe('Revisa los datos.');
  });

  it('edición: carga el libro, envía PATCH y no pregunta al salir tras guardar', async () => {
    const navegacion = harness.navigateByUrl('/libros/7/editar');
    await responder(http, '/api/v1/libros/7/', DUNE, { headers: { ETag: '"4"' } });
    // al cargar el ISBN en el modelo se lanza la comprobación de duplicados: es el propio libro
    await responder(http, '/api/v1/libros/', {
      count: 1,
      results: [{ id: 7, isbn: '9780441172719' }],
    });
    await navegacion;
    await hastaQue(harness.fixture, () => campo('titulo').value === 'Dune');
    expect(el().querySelector('app-selector-autores .elegidos')?.textContent).toContain(
      'Frank Herbert',
    );
    expect(errores()).toEqual([]); // su propio ISBN no cuenta como duplicado

    escribir('titulo', 'Dune (ed. revisada)');
    el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const patch = await responder(http, '/api/v1/libros/7/', {
      ...DUNE,
      titulo: 'Dune (ed. revisada)',
    });
    expect(patch.method).toBe('PATCH');
    expect(patch.headers.get('If-Match')).toBe('"4"'); // la versión que se cargó (módulo 39)
    await hastaQue(harness.fixture, () => TestBed.inject(Router).url === '/catalogo/libros/7');
    expect(preguntar).not.toHaveBeenCalled(); // dirty, pero guardado: el guard no pregunta
  });

  it('412: otra persona lo cambió; se avisa y se puede cargar la versión actual', async () => {
    const navegacion = harness.navigateByUrl('/libros/7/editar');
    await responder(http, '/api/v1/libros/7/', DUNE, { headers: { ETag: '"4"' } });
    await responder(http, '/api/v1/libros/', { count: 1, results: [{ id: 7, isbn: DUNE.isbn }] });
    await navegacion;
    await hastaQue(harness.fixture, () => campo('titulo').value === 'Dune');
    escribir('titulo', 'Dune (mío)');
    el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    await responder(
      http,
      '/api/v1/libros/7/',
      { type: 'version_cambiada', title: 'Otra persona lo ha modificado mientras lo editabas.' },
      { status: 412, statusText: 'Precondition Failed' },
    );
    await hastaQue(harness.fixture, () => !!el().querySelector('[role=alert]'));
    expect(el().querySelector('[role=alert]')?.textContent).toContain('Otra persona');

    const cargar = [...el().querySelectorAll('button')].find((b) =>
      b.textContent?.includes('Cargar la versión actual'),
    )!;
    cargar.click();
    await responder(
      http,
      '/api/v1/libros/7/',
      { ...DUNE, titulo: 'Dune (de Ana)' },
      { headers: { ETag: '"5"' } },
    );
    await hastaQue(harness.fixture, () => campo('titulo').value === 'Dune (de Ana)');
    escribir('titulo', 'Dune (de Ana y mío)');
    el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const patch = await responder(http, '/api/v1/libros/7/', DUNE);
    expect(patch.headers.get('If-Match')).toBe('"5"'); // ahora edita la versión nueva
  });

  it('alta: la misma Idempotency-Key al repetir el envío; otra si cambian los datos', async () => {
    await harness.navigateByUrl('/nuevo');
    const cmp = harness.routeDebugElement!.componentInstance as FormularioLibro;
    const datos = { titulo: 'Dune', isbn: DUNE.isbn, paginas: 412, publicado: '', sinopsis: '' };
    cmp['modelo'].set({ ...datos, autores_ids: [1] });
    await esperar(350);
    await responder(http, '/api/v1/libros/', { count: 0, results: [] }); // sin duplicados
    await harness.fixture.whenStable();
    const enviar = async (estado: number) => {
      el().querySelector<HTMLButtonElement>('button[type=submit]')!.click();
      const req = await responder(http, '/api/v1/libros/', null, {
        status: estado,
        statusText: 'Service Unavailable',
      });
      await harness.fixture.whenStable();
      return req.headers.get('Idempotency-Key');
    };
    const primera = await enviar(503); // la red falla: el usuario vuelve a pulsar "Guardar"
    expect(await enviar(503)).toBe(primera);
    cmp['modelo'].update((m) => ({ ...m, titulo: 'Dune (2)' }));
    await esperar(350);
    await harness.fixture.whenStable();
    expect(await enviar(503)).not.toBe(primera);
  });

  it('canDeactivate: con cambios sin guardar pregunta', async () => {
    await harness.navigateByUrl('/nuevo');
    escribir('titulo', 'Algo');
    await harness.fixture.whenStable();
    preguntar.mockResolvedValue(false);
    await harness.navigateByUrl('/otra');
    expect(preguntar).toHaveBeenCalledOnce();
    expect(TestBed.inject(Router).url).toBe('/nuevo');
  });
});
```

```ts
// features/gastos/pages/nuevo-gasto/nuevo-gasto.spec.ts
import { TestBed } from '@angular/core/testing';
import { provideLocaleEs } from '../../../../core/locale';
import { Avisos } from '../../../../core/avisos/avisos';
import NuevoGasto from './nuevo-gasto';

describe('NuevoGasto (líneas dinámicas + control propio)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: provideLocaleEs() }));

  async function crear() {
    const fixture = TestBed.createComponent(NuevoGasto);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const escribir = (input: Element, v: string) => {
      (input as HTMLInputElement).value = v;
      input.dispatchEvent(new Event('input'));
    };
    return { fixture, el, cmp: fixture.componentInstance, escribir };
  }

  it('añadir/quitar líneas, total calculado y reglas por línea (applyEach)', async () => {
    const { fixture, el, cmp, escribir } = await crear();
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.includes('Añadir línea'))!
      .click();
    await fixture.whenStable();
    const lineas = () => [...el.querySelectorAll('fieldset.linea')];
    expect(lineas()).toHaveLength(2);

    const [desc0, cant0, precio0] = lineas()[0].querySelectorAll('input');
    escribir(desc0, 'Pan');
    escribir(cant0, '2');
    escribir(precio0, '1.25');
    const [desc1, , precio1] = lineas()[1].querySelectorAll('input');
    escribir(desc1, 'Leche');
    escribir(precio1, '0.99');
    await fixture.whenStable();
    expect(cmp.total()).toBeCloseTo(3.49);
    expect(el.querySelector('.total')?.textContent).toBe('Total: 3,49 €');

    lineas()[0].querySelector<HTMLButtonElement>('button')!.click(); // quitar la primera
    await fixture.whenStable();
    expect(cmp.modelo().lineas.map((l) => l.descripcion)).toEqual(['Leche']);
    expect(lineas()[0].querySelector('input')!.value).toBe('Leche'); // el campo sigue a SU línea
  });

  it('no se guarda sin comercio, categoría ni líneas; con todo, sí', async () => {
    const { fixture, el, cmp, escribir } = await crear();
    const avisos = TestBed.inject(Avisos);
    lineasQuitar(el);
    await fixture.whenStable();
    el.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    await fixture.whenStable();
    const errores = [...el.querySelectorAll('.error')].map((e) => e.textContent?.trim());
    expect(errores).toEqual([
      'El comercio es obligatorio',
      'Elige una categoría',
      'Añade al menos una línea',
    ]);
    const comercio = el.querySelectorAll('input')[1];
    expect(comercio.getAttribute('aria-invalid')).toBe('true');
    expect(comercio.getAttribute('aria-describedby')).toBe('error-comercio');
    expect(document.activeElement).toBe(comercio); // onInvalid: el foco, al primer campo con error
    expect(avisos.lista()).toEqual([]);

    escribir(el.querySelectorAll('input')[1], 'Mercadona');
    el.querySelector<HTMLInputElement>('input[type=radio]')!.click(); // control propio: categoría 1
    cmp.anadirLinea();
    await fixture.whenStable();
    escribir(el.querySelector('fieldset.linea input')!, 'Pan');
    await fixture.whenStable();
    expect(cmp.modelo().categoria).toBe(1);
    el.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    await new Promise((r) => setTimeout(r));
    // formatCurrency en español: coma decimal y un espacio de no separación (\u00a0) antes del €
    expect(avisos.lista().map((a) => a.texto)).toEqual(['Gasto de 0,00\u00a0€ guardado']);
  });
});

function lineasQuitar(el: HTMLElement) {
  el.querySelectorAll<HTMLButtonElement>('fieldset.linea button').forEach((b) => b.click());
}
```

```ts
// shared/components/input-importe/input-importe.spec.ts
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { InputImporte } from './input-importe';

@Component({
  imports: [ReactiveFormsModule, InputImporte],
  template: `<app-input-importe [formControl]="importe" />`,
})
class Anfitrion {
  readonly importe = new FormControl<number | null>(12.5);
}

describe('InputImporte (ControlValueAccessor)', () => {
  it('modelo → vista, vista → modelo, touched y disabled', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const input = (fixture.nativeElement as HTMLElement).querySelector('input')!;
    const control = fixture.componentInstance.importe;
    expect(input.value).toBe('12,5'); // writeValue

    input.value = '1.234,56';
    input.dispatchEvent(new Event('input'));
    expect(control.value).toBe(1234.56); // onChange
    input.value = '1234.56'; // sin coma, el punto es el decimal (teclado numérico del móvil)
    input.dispatchEvent(new Event('input'));
    expect(control.value).toBe(1234.56);
    input.value = 'abc';
    input.dispatchEvent(new Event('input'));
    expect(control.value).toBeNull();

    expect(control.touched).toBe(false);
    input.dispatchEvent(new Event('blur'));
    expect(control.touched).toBe(true); // onTouched

    control.disable();
    await fixture.whenStable();
    expect(input.disabled).toBe(true); // setDisabledState
  });
});
```

En `app.spec.ts`, el login ya no tiene `name`: los campos se localizan por tipo (`input[type=email]`) y hay que disparar el *event* `input` para que el *reactive form* se entere. El título del alta es `[name="libro.titulo"]`.

```bash
ng test --watch=false     # 36 archivos, 137 tests
```

**En el navegador, contra Django:**

```python
# scripts/comprobar-formularios.py
"""Comprobación del módulo 53 en el navegador contra Django: alta y edición de un libro."""
import random


def digito(doce: str) -> str:
    suma = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(doce))
    return str((10 - suma % 10) % 10)
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    dialogos = []
    pg.on("dialog", lambda d: (dialogos.append(d.message), d.dismiss()))
    red = []
    pg.on("request", lambda r: "/api/v1/libros/" in r.url and red.append(f"{r.method} {r.url.split('/api/v1')[1]}"))
    errores = lambda: [e.inner_text().strip() for e in pg.locator(".error").all()]

    pg.goto("http://localhost:4200/login")
    pg.fill("input[type=email]", "no-es-un-email"); pg.locator("input[type=email]").blur()
    print("1. Login, email mal escrito →", errores())
    pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")
    isbn_existente = None
    pg.locator("app-libro-card h3 a").first.click(); pg.wait_for_selector("app-detalle-libro")
    isbn_existente = pg.inner_text("app-detalle-libro").split("ISBN ")[1].split()[0]

    pg.goto("http://localhost:4200/catalogo/nuevo")
    pg.wait_for_selector("[name='libro.titulo']", timeout=15000)
    pg.click("button[type=submit]"); pg.wait_for_selector(".error")
    print("2. Enviar vacío →", errores())
    pg.fill("[name='libro.titulo']", "Prueba del módulo 53")
    n = len(red)
    pg.fill("[name='libro.isbn']", isbn_existente); pg.locator("[name='libro.isbn']").blur()
    pg.wait_for_timeout(1200)
    print("3. ISBN existente →", [e for e in errores() if "ISBN" in e], "| peticiones:", red[n:])
    nuevo = "978" + "".join(random.choice("0123456789") for _ in range(10))
    pg.fill("[name='libro.isbn']", nuevo); pg.wait_for_timeout(1200)
    pg.fill(".buscar-autor", "herbert"); pg.wait_for_selector(".sugerencias button")
    pg.locator(".sugerencias button").first.click(); pg.wait_for_selector(".elegidos li")
    print("4. Autor elegido →", pg.inner_text(".elegidos").replace("✕", "").strip(), "| errores:", errores())
    pg.fill("[name='libro.publicado']", "2020-05-01")
    # un ISBN con el formato bien pero el dígito de control mal: solo lo detecta el servidor
    malo = nuevo[:-1] + str((int(nuevo[-1]) + 1) % 10) if nuevo[-1] == digito(nuevo[:-1]) else nuevo
    pg.fill("[name='libro.isbn']", malo); pg.wait_for_timeout(1000)
    pg.click("button[type=submit]"); pg.wait_for_selector("text=dígito de control")
    print("5. Error 400 del servidor, en su campo →", [e for e in errores() if "ISBN" in e])
    pg.fill("[name='libro.isbn']", nuevo[:-1] + digito(nuevo[:-1])); pg.wait_for_timeout(1000)
    pg.click("button[type=submit]"); pg.wait_for_selector("app-detalle-libro h1", timeout=15000)
    print("   Con un ISBN válido →", pg.url.replace("http://localhost:4200", ""), "|", pg.inner_text("app-detalle-libro h1"))

    pg.click("a:has-text('Editar')"); pg.wait_for_function("document.querySelector(\"[name='libro.titulo']\")?.value?.length > 0")
    pg.fill("[name='libro.titulo']", "Prueba del módulo 53 (editada)"); pg.wait_for_timeout(500)
    pg.click("button[type=submit]"); pg.wait_for_selector("app-detalle-libro h1")
    pg.wait_for_function("document.querySelector('app-detalle-libro h1').textContent.includes('editada')")
    print("6. Editado →", pg.inner_text("app-detalle-libro h1"), "| diálogos:", dialogos, "| PATCH:", [x for x in red if x.startswith("PATCH")])

    pg.click("a:has-text('Editar')"); pg.wait_for_function("document.querySelector(\"[name='libro.titulo']\")?.value?.length > 0")
    pg.fill("[name='libro.titulo']", "cambio sin guardar")
    pg.click("a:has-text('Catálogo')"); pg.wait_for_timeout(500)
    # el guard pregunta con Confirmaciones: confirm() nativo (módulo 50) o diálogo del CDK (módulo 55)
    if pg.locator("[role=alertdialog]").count():
        dialogos.append(pg.inner_text("[role=alertdialog] p")); pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    print("7. Salir con cambios →", dialogos[-1:], "| sigue en", pg.url.replace("http://localhost:4200", ""))

    pg.goto("http://localhost:4200/gastos/nuevo"); pg.wait_for_selector("app-nuevo-gasto fieldset.linea")
    pg.fill("app-nuevo-gasto fieldset.linea input >> nth=0", "Pan")
    pg.fill("app-nuevo-gasto fieldset.linea input >> nth=2", "1.5")
    pg.click("text=Añadir línea"); pg.fill("app-nuevo-gasto fieldset.linea >> nth=1 >> input >> nth=0", "Leche")
    pg.fill("app-nuevo-gasto fieldset.linea >> nth=1 >> input >> nth=2", "0.99")
    pg.fill("app-nuevo-gasto input >> nth=1", "Mercadona"); pg.click("app-selector-categoria label >> nth=0")
    pg.wait_for_timeout(200)
    print("8. Gasto →", pg.inner_text(".total"), "| categoría activa:", pg.inner_text("app-selector-categoria label:has(input:checked)"))
    pg.click("app-nuevo-gasto button[type=submit]"); pg.wait_for_selector(".aviso--exito")
    print("   Guardar →", pg.inner_text(".aviso--exito").replace("×", "").strip())
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Login, email mal escrito → ['Email no válido']
> 2. Enviar vacío → ['El título es obligatorio', 'El ISBN es obligatorio', 'Indica al menos un autor']
> 3. ISBN existente → ['Ya existe un libro con ese ISBN'] | peticiones: ['GET /libros/?search=9781332438396']
> 4. Autor elegido → Herberto Amaro Botella Pavón | errores: []
> 5. Error 400 del servidor, en su campo → ['El dígito de control del ISBN no es válido.']
>    Con un ISBN válido → /catalogo/libros/25001 | Prueba del módulo 53
> 6. Editado → Prueba del módulo 53 (editada) | diálogos: [] | PATCH: ['PATCH /libros/25001/']
> 7. Salir con cambios → ['Tienes cambios sin guardar. ¿Salir igualmente?'] | sigue en /catalogo/libros/25001/editar
> 8. Gasto → Total: 2,49 € | categoría activa: Súper
>    Guardar → Gasto de 2,49 € guardado
> ```
>
> El 3 hace **una** *request* aunque se escriba el ISBN entero (`debounce`). El 6 guarda sin preguntar y el 7 sí pregunta.

> 💡 Con `ng serve`, la primera vez que abres una *route* que usa una dependencia nueva (`@angular/forms/signals`), Vite reoptimiza y **recarga la página**. Si estabas rellenando el *form*, se pierde. Solo pasa en desarrollo y solo esa vez.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué diferencias hay entre Signal Forms, *reactive forms* y *template-driven forms*? ¿Cuál elegirías hoy?
2. En Signal Forms, ¿dónde está la "verdad" (*source of truth*) de los datos del *form*?
3. ¿Cómo harías una validación que depende de otro campo (*cross-field*)? ¿Y una que consulta la API (*async*)?
4. ¿Cómo mostrarías en cada campo los errores 400 que devuelve DRF?
5. ¿Qué es un `ControlValueAccessor` y cuál es su equivalente en Signal Forms?
6. ¿Por qué `getRawValue()` y no `value` en un `FormGroup`?
