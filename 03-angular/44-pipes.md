# 44 · Pipes

> **Objetivo:** formatear datos en los *templates* con los *built-in pipes* (fechas, monedas, números, plurales, `async`, `json`…) configurados para español y euros, y crear *custom pipes* entendiendo la diferencia entre ***pure*** e ***impure*** y su impacto en el *performance*.
>
> **Documentación oficial:** [Pipes](https://angular.dev/guide/templates/pipes) · [Built-in pipes (API)](https://angular.dev/api#common) · [DatePipe](https://angular.dev/api/common/DatePipe) · [CurrencyPipe](https://angular.dev/api/common/CurrencyPipe) · [Localización](https://angular.dev/guide/i18n/locale-id)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas los módulos 40 y 41: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La API de Gastos devuelve los datos pensando en máquinas, no en personas: el importe como texto `"-45.30"`, la fecha como `"2026-10-19T07:30:00Z"`. En pantalla quieres ver `-45,30 €` y `19 de octubre de 2026`, o "hace 3 días". Si lo resuelves a mano:

1. **Repites el formato en cada component.** Una función `formatearImporte()` en la lista, otra en el dashboard, otra en el detalle del ticket… y una de ellas se olvida del signo.
2. **El idioma te pilla.** `toFixed(2)` da `-45.30`, no `-45,30`. Los meses en español, el símbolo del euro detrás, el punto de los miles: cada detalle es código tuyo.
3. **Se ejecuta de más.** Una llamada a un método en el template (`{{ formatear(m.importe) }}`) se ejecuta **en cada *render*** del component (cada pasada de *change detection*, módulo 49), haya cambiado el importe o no.

Un ***pipe*** es **una función de transformación que se usa dentro del template**: `{{ m.importe | currency }}`. Se escribe una vez y se reutiliza en toda la app (1). Los *built-in pipes* de Angular ya saben formatear según el *locale* (2). Y por defecto son ***pure***: solo se recalculan si cambia su entrada (3).

### La idea en una imagen

![Un pipe transforma un valor solo para pintarlo](img/44-pipe.svg)

- El valor entra por la izquierda del `|` y sale transformado. **El dato original no cambia**: el pipe solo decide cómo se pinta.
- Se encadenan y aceptan argumentos con `:`: `{{ titulo | uppercase | slice: 0 : 40 }}`.
- Los ***built-in pipes*** (`date`, `currency`, `number`, `percent`, `async`, `keyvalue`…) leen el idioma de la app: `LOCALE_ID` y `DEFAULT_CURRENCY_CODE`, que se configuran **una vez** en `app.config.ts`.
- Un ***custom pipe*** es una class con `@Pipe` y un método `transform()`. Como un component, hay que añadirlo a los `imports` de quien lo usa.

La analogía: un pipe es **un filtro de cámara**. La foto original (el dato) no cambia; el filtro decide cómo la ves. Y si nadie toca la foto, no hace falta volver a aplicar el filtro: eso es ser *pure*.

¿Cuánto importa eso último? Es la diferencia entre un *pure pipe*, un *impure pipe* y un método:

![Cuántas veces se ejecuta un pure pipe, un impure pipe y un método](img/44-ejecuciones.svg)

| | *Pure pipe* (por defecto) | *Impure pipe* (`pure: false`) | Método en el template | `computed` |
|---|---|---|---|---|
| Se ejecuta… | Solo si cambia la **referencia** de la entrada o de un argumento | En **cada** *render* | En **cada** *render* | Solo si cambia un signal que lee |
| Ve cambios dentro de un array mutado | No | Sí | Sí | No |
| Úsalo para… | **Formatear** (fechas, importes, tamaños) | Casi nunca (`async` lo es por necesidad) | Evítalo si calcula algo | **Derivar datos** (filtrar, ordenar, sumar) |

### Pruébalo: contar las ejecuciones

El mismo formato, de tres maneras, en un component que se pinta cinco veces.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/pipes.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/pipes.spec.ts con el código de abajo
ng test --watch=false --include=src/app/pipes.spec.ts --reporters=verbose
```

```ts
// src/app/pipes.spec.ts
import { Component, Pipe, PipeTransform, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

const llamadas = { metodo: 0, pipePuro: 0, pipeImpuro: 0 };

@Pipe({ name: 'euros' }) // pure: true por defecto
class EurosPipe implements PipeTransform {
  transform(v: number) { llamadas.pipePuro++; return `${v.toFixed(2)} €`; }
}

@Pipe({ name: 'eurosImpuro', pure: false })
class EurosImpuroPipe implements PipeTransform {
  transform(v: number) { llamadas.pipeImpuro++; return `${v.toFixed(2)} €`; }
}

@Component({
  imports: [EurosPipe, EurosImpuroPipe],
  template: `
    <p>{{ importe() | euros }} · {{ importe() | eurosImpuro }} · {{ formatear(importe()) }}</p>
    <p>Clics en otra cosa: {{ clics() }}</p>
  `,
})
class Demo {
  readonly importe = signal(45);
  readonly clics = signal(0);
  formatear(v: number) { llamadas.metodo++; return `${v.toFixed(2)} €`; }
}

it('cuántas veces se ejecuta cada uno', async () => {
  const fixture = TestBed.createComponent(Demo);
  await fixture.whenStable();                       // 1.er render
  for (let i = 0; i < 3; i++) {                     // 3 renders por algo que NO es el importe
    fixture.componentInstance.clics.update((n) => n + 1);
    await fixture.whenStable();
  }
  fixture.componentInstance.importe.set(60);        // 1 render porque SÍ cambia el importe
  await fixture.whenStable();
  console.log((fixture.nativeElement as HTMLElement).querySelector('p')!.textContent);
  console.log(llamadas);
});
```

```text
60.00 € · 60.00 € · 60.00 €
{ metodo: 5, pipePuro: 2, pipeImpuro: 5 }
```

Lo que tienes que ver:

- **Los tres pintan lo mismo**, pero el *pure pipe* solo trabajó 2 veces: al principio y cuando cambió el importe. En los otros tres *renders* reutilizó el resultado (*memoized*).
- **El método y el *impure pipe* trabajan siempre**, aunque el importe no haya cambiado. Con un `toFixed` no se nota; con un formateo caro en una lista de 500 filas, sí.
- Fíjate en que sale `60.00 €` y no `60,00 €`: `toFixed` no sabe de idiomas. Con `{{ importe() | currency }}` y `LOCALE_ID` en `'es'` saldría `60,00 €` (§2).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `LOCALE_ID` + `registerLocaleData` | Fechas y números en español | `-$45.30`, `October 19, 2026` |
| `DEFAULT_CURRENCY_CODE` | Que `currency` use euros sin repetirlo | Dólares por defecto, o `currency: 'EUR'` en cada template |
| `imports: [DatePipe, …]` | Que el template conozca el pipe | Error de compilación: *"No pipe found with name 'date'"* |
| `@Pipe` + `transform()` | Un formato propio reutilizable (`tiempoRelativo`, `iban`) | La misma función copiada en varios components |
| *Pure* (por defecto) | Recalcular solo si cambia la entrada | Con `pure: false`, se ejecuta en cada *render* |
| Datos *immutable* (`update(l => [...l, x])`) | Que un *pure pipe* (o un `computed`) vea el cambio | Mutas el array y el pipe sigue enseñando lo de antes |
| `async` | Hacer `subscribe()` a un Observable desde el template y `unsubscribe()` al destruir | *Memory leak* si te suscribes a mano y no cancelas (módulo 48) |

### Dónde lo verás en Gastos

- **El idioma, una vez** (`app.config.ts`, módulo 80): `registerLocaleData(localeEs)`, `LOCALE_ID` en `'es'` y `DEFAULT_CURRENCY_CODE` en `'EUR'`. Con eso, todos los pipes de la app formatean en español.
- **El importe** (`shared/components/importe/importe.ts`, módulo 80): `{{ numero() | currency }}`. Un solo sitio para formatear dinero en toda la app.
- **Las fechas**: `{{ n.creado | date: 'short' }}` en las notificaciones y `{{ i.mes + '-01' | date: 'MMMM y' }}` en los informes (`features/informes/pages/informes/informes.ts`, módulo 81), que convierte `"2026-10"` en "octubre 2026".
- **`keyvalue`** en la auditoría (`features/soporte/pages/auditoria/auditoria.ts`, módulo 81): recorre con `@for` los campos que cambiaron en cada registro.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "¿qué diferencia hay entre un pure pipe y un impure pipe?"</summary>

El *pure* (por defecto) solo ejecuta `transform()` cuando cambia la referencia de su entrada o de sus argumentos; si no, reutiliza el resultado. El *impure* (`pure: false`) se ejecuta en **cada** *change detection* del component. El impuro ve cambios dentro de objetos mutados, pero a cambio de mucho más trabajo.
</details>

<details>
<summary>2. Tienes <code>gastos() | filtrarPor: 'categoria' : 'ocio'</code> y haces <code>gastos().push(nuevo)</code>. ¿Aparece el nuevo gasto?</summary>

No. El array es el mismo (misma referencia), así que el *pure pipe* no se vuelve a ejecutar; además, el signal tampoco avisa. Arreglo: `gastos.update((l) => [...l, nuevo])`. Y mejor aún: filtrar con un `computed` en vez de con un pipe (§5).
</details>

<details>
<summary>3. <code>AsyncPipe</code> es impuro. ¿Por qué tiene que serlo?</summary>

Porque su entrada (el Observable) **no cambia**: lo que cambia es el último valor que ha emitido. Un *pure pipe* vería siempre la misma referencia y no se volvería a ejecutar nunca.
</details>

<details>
<summary>4. ¿Pipe o <code>computed</code> para "total de gastos del mes"?</summary>

`computed`: es **derivar datos** del *state* del component, no formatear. Luego el resultado se pinta con un pipe: `{{ totalMes() | currency }}`. Regla: el `computed` calcula; el pipe presenta.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué es un pipe (§1), configurar el *locale* (§2), los *built-in pipes* (§3), los *custom pipes* (§4), *pure* frente a *impure* (§5) y por qué no llamar a métodos en el template (§6).

---

## 1. Qué es un pipe

Una función de **transformación para el template**: recibe un valor y devuelve otro para mostrar. No cambia el dato original.

```html
{{ gasto.fecha | date: 'dd/MM/yyyy' }}
{{ gasto.importe | currency: 'EUR' }}
{{ libro.titulo | uppercase | slice: 0 : 40 }}                <!-- encadenados, con argumentos -->
```

Hay que **importarlos** en el component (`imports: [DatePipe, CurrencyPipe]`).

## 2. Configurar el *locale*: español y euros

Por defecto Angular formatea en inglés de EE. UU. (`$1,234.56`, `Oct 19, 2026`). Para español:

```ts
// app.config.ts
import { DATE_PIPE_DEFAULT_OPTIONS, registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { DEFAULT_CURRENCY_CODE, LOCALE_ID } from '@angular/core';

registerLocaleData(localeEs);

export const appConfig: ApplicationConfig = {
  providers: [
    { provide: LOCALE_ID, useValue: 'es' },
    { provide: DEFAULT_CURRENCY_CODE, useValue: 'EUR' },
    { provide: DATE_PIPE_DEFAULT_OPTIONS, useValue: { dateFormat: 'dd/MM/yyyy' } },   // formato por defecto de `| date`
    ...
  ],
};
```

Son dos cosas distintas. `registerLocaleData(localeEs)` **carga** los datos del español (nombres de meses, separadores); Angular solo trae los de `en-US`. `LOCALE_ID` **elige** qué idioma usan los pipes. Con `LOCALE_ID` en `'es'` y sin registrar los datos, el primer `| date` lanza `NG0701: Missing locale data for the locale "es"`; registrando sin `LOCALE_ID`, todo sigue en inglés (🔎 comprobado).

> 📝 Este bloque enseña las piezas; en el proyecto escribe la versión de la solución, `providers: [...provideLocaleEs()]`. La diferencia: con la *internationalization* (i18n) oficial de Angular (módulo 59), el *build* de cada idioma ya fija `LOCALE_ID` (y deja el idioma en `$localize.locale`), y fijarlo tú a `'es'` lo pisaría: la versión inglesa saldría con fechas "23 de octubre de 1990". `provideLocaleEs()` solo lo fija cuando no hay *build* localizado, y así sirve hoy y después del 59 sin tocarla.
>
> Dos cosas que **no** dependen de `LOCALE_ID`: los `Intl.*` y `toLocaleString()` que llames tú (§4: dáselo con `inject(LOCALE_ID)`), y la zona horaria. Los pipes formatean en la zona del navegador; el *interceptor* del módulo 51 manda `Accept-Language` (del `LOCALE_ID`, para que Django responda en el mismo idioma) y `X-Timezone` (de `Intl.DateTimeFormat().resolvedOptions().timeZone`), así que un usuario con el navegador en inglés que abre la versión española recibe la app y los errores en español, con sus horas locales.

## 3. *Built-in pipes*

### Fechas

```html
{{ prestamo.fecha_limite | date }}                         <!-- 19/10/2026 (formato por defecto configurado) -->
{{ prestamo.fecha_limite | date: 'longDate' }}             <!-- 19 de octubre de 2026 -->
{{ prestamo.fecha_limite | date: 'EEEE d MMMM, HH:mm' }}   <!-- lunes 19 octubre, 09:30 -->
{{ prestamo.fecha_limite | date: 'short' : '+0100' }}          <!-- con desplazamiento explícito -->
```

La API devuelve fechas ISO 8601 (`"2026-10-19T07:30:00Z"`, módulo 28); `DatePipe` acepta *strings* ISO, números (ms) y `Date`, y las muestra en la *time zone* (zona horaria) **del navegador** salvo que indiques otra.

> 🔎 **Comprobado:** el tercer argumento de `DatePipe` solo entiende ***offsets*** (desplazamientos: `'+0200'`, `'UTC'`). Un nombre IANA (*Internet Assigned Numbers Authority*) como `'Europe/Madrid'` se **ignora sin avisar** y la fecha sale en la zona del navegador. Como los *offsets* no saben de horario de verano, si necesitas mostrar una fecha en una zona concreta (la del hogar, no la del navegador), usa `Intl.DateTimeFormat` en un *custom pipe*:
>
> ```ts
> @Pipe({ name: 'fechaEnZona' })
> export class FechaEnZonaPipe implements PipeTransform {
>   transform(valor: string | Date | null | undefined, zona: string, estilo: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short' }) {
>     return valor ? new Intl.DateTimeFormat('es', { ...estilo, timeZone: zona }).format(new Date(valor)) : '';
>   }
> }
> ```

### Números, monedas y porcentajes

El formato de los decimales es `{mínimo de enteros}.{mínimo de decimales}-{máximo de decimales}`: `'1.2-2'` es al menos 1 entero y exactamente 2 decimales; `'1.0-0'`, sin decimales.

```html
{{ 1234.5 | number }}                     <!-- 1.234,5 -->
{{ 12345.678 | number: '1.2-2' }}         <!-- 12.345,68 -->
{{ gasto.importe | currency }}            <!-- 23,45 €  (con DEFAULT_CURRENCY_CODE = EUR) -->
{{ gasto.importe | currency: 'USD' : 'symbol' : '1.0-0' }}   <!-- 23 US$ -->
{{ 0.256 | percent: '1.0-1' }}            <!-- 25,6 % -->
<!-- 🔎 salidas comprobadas con formatNumber/formatCurrency/formatPercent y el locale 'es' de Angular 22 -->
```

> ⚠️ La API envía los decimales como **texto** (`"23.45"`, módulo 32). `CurrencyPipe` y `DecimalPipe` aceptan *strings* numéricos, pero si vas a **operar** con ellos (sumar un carrito), conviértelos con cuidado: los `number` de JavaScript son *floating point* (coma flotante). Para totales, que los calcule el backend.

### Texto, colecciones y objetos

```html
{{ nombre | titlecase }}  {{ codigo | uppercase }}  {{ texto | lowercase }}
{{ lista | slice: 0 : 5 }}                              <!-- los 5 primeros -->
@for (par of objeto | keyvalue; track par.key) { {{ par.key }} = {{ par.value }} }
<pre>{{ datos | json }}</pre>                            <!-- depurar -->
```

### Plurales y selección

```html
{{ n | i18nPlural: { '=0': 'Sin préstamos', '=1': '1 préstamo', 'other': '# préstamos' } }}
{{ estado | i18nSelect: { activo: 'En curso', devuelto: 'Devuelto', other: 'Desconocido' } }}
```

### `async`

Hace `subscribe()` a un `Observable` (o `Promise`), devuelve el último valor y **hace `unsubscribe()` solo** al destruir el component:

```html
<!-- un Observable es un valor que va llegando con el tiempo (módulo 46); por convención su nombre acaba en $.
     "; as usuario" guarda en una variable lo que devuelve el pipe -->
@if (usuario$ | async; as usuario) {
  Hola, {{ usuario.nombre }}
}
```

Con signals y `toSignal` (módulo 47) lo usarás menos, pero sigue siendo correcto y lo verás mucho en código existente. Es una de las formas de **evitar *memory leaks*** (módulo 48).

## 4. *Custom pipes*

```bash
ng g p shared/pipes/tiempo-relativo
```

```ts
import { inject, LOCALE_ID, Pipe, PipeTransform } from '@angular/core';

const UNIDADES: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 60 * 60 * 24 * 365], ['month', 60 * 60 * 24 * 30], ['week', 60 * 60 * 24 * 7],
  ['day', 60 * 60 * 24], ['hour', 60 * 60], ['minute', 60], ['second', 1],
];

@Pipe({ name: 'tiempoRelativo' })
export class TiempoRelativoPipe implements PipeTransform {
  // El idioma de la app, no 'es' fijo: Intl no lee LOCALE_ID, hay que dárselo
  private readonly rtf = new Intl.RelativeTimeFormat(inject(LOCALE_ID), { numeric: 'auto' });

  transform(valor: string | Date | null | undefined, ahora: number = Date.now()): string {
    if (!valor) return '';
    const segundos = Math.round((new Date(valor).getTime() - ahora) / 1000);
    for (const [unidad, s] of UNIDADES) {
      if (Math.abs(segundos) >= s || unidad === 'second') {
        return this.rtf.format(Math.round(segundos / s), unidad);  // "hace 3 días", "dentro de 2 horas", "mañana"
      }
    }
    return '';
  }
}
```

```html
Vence {{ prestamo.fecha_limite | tiempoRelativo }}
```

Como es *pure* (§5), el texto se calcula cuando cambia la fecha, no cuando pasa el tiempo: "hace 3 minutos" se queda así mientras la pantalla siga abierta. Para una pantalla que se queda abierta, pásale el segundo argumento desde un *signal* que avance (`| tiempoRelativo: ahora()`, con `ahora` actualizado cada minuto): al cambiar el argumento, el pipe se recalcula. No lo hagas `pure: false`, que lo recalcularía en cada detección de cambios.

Otros pipes útiles en el proyecto:

```ts
@Pipe({ name: 'tamanoArchivo' })
export class TamanoArchivoPipe implements PipeTransform {
  private readonly idioma = inject(LOCALE_ID); // 1,5 MB en español, 1.5 MB en inglés

  transform(bytes: number | null | undefined, decimales = 1): string {
    if (bytes == null) return '';
    const unidades = ['B', 'KB', 'MB', 'GB'];
    let i = 0;
    let v = bytes;
    while (v >= 1024 && i < unidades.length - 1) { v /= 1024; i++; }
    return `${v.toLocaleString(this.idioma, { maximumFractionDigits: decimales })} ${unidades[i]}`;
  }
}

@Pipe({ name: 'iban' })
export class IbanPipe implements PipeTransform {
  transform(iban: string | null | undefined, ocultar = true): string {
    if (!iban) return '';
    const limpio = iban.replace(/\s+/g, '').toUpperCase();
    const visible = ocultar && limpio.length > 8          // con menos de 8 caracteres, repeat() lanzaría RangeError
      ? limpio.slice(0, 4) + '•'.repeat(limpio.length - 8) + limpio.slice(-4)
      : limpio;
    return visible.replace(/(.{4})/g, '$1 ').trim();               // ES12 •••• •••• •••• •••• 5678
  }
}
```

Un pipe puede **inyectar *services*** (`inject(LOCALE_ID)`, un *service* de traducciones), pero mantenlo ligero: se ejecuta mucho. Los dos de arriba lo hacen por una razón concreta: `Intl.RelativeTimeFormat` y `toLocaleString` **no leen `LOCALE_ID`**. Con `'es'` escrito a mano, la versión inglesa de la app (módulo 59) seguiría diciendo "hace 3 días". Para probarlos fuera de un template, créalos dentro de un *injector*: `TestBed.runInInjectionContext(() => new TiempoRelativoPipe())`.

## 5. *Pure* e *impure*

| | *Pure* (por defecto) | *Impure* (`pure: false`) |
|---|---|---|
| ¿Cuándo se ejecuta `transform`? | Solo si cambia la **referencia** del valor o de algún argumento | En **cada** ciclo de *change detection* del component |
| Coste | Muy bajo (*memoized*) | Puede ser alto |
| Detecta cambios **dentro** de un array/objeto mutado | ❌ | ✅ |

```ts
@Pipe({ name: 'filtrarPor' })                 // puro
export class FiltrarPorPipe implements PipeTransform {
  transform<T>(items: readonly T[], campo: keyof T, valor: unknown): T[] {
    return items.filter((i) => i[campo] === valor);
  }
}
```

```html
@for (g of gastos() | filtrarPor: 'categoria' : categoriaActiva(); track g.id) { … }
```

Si haces `gastos().push(nuevo)` (mutar), el *pure pipe* **no se re-ejecuta** (misma referencia). Con signals *immutable* (`update(l => [...l, nuevo])`) sí. Por eso:

- **Datos *immutable* + *pure pipes*** = correcto y rápido.
- Un *impure pipe* "arregla" la mutación ejecutándose siempre: es un parche caro. `AsyncPipe` es *impure* por necesidad (vigila el Observable).

> 💡 **Pipe o `computed`?** Para formatear valores en el template (fechas, importes, tamaños), un **pipe**: reutilizable en toda la app. Para **derivar datos** del *state* del component (filtrar, ordenar, agrupar), un **`computed`**: también *memoized*, más fácil de testear y reutilizable dentro del component. Filtrar listas en pipes era el *pattern* de antes de los signals.

## 6. Pipes y *performance*: no llames a métodos en el template

```html
<!-- ❌ se ejecuta en cada detección de cambios del componente -->
<td>{{ formatearImporte(gasto.importe) }}</td>

<!-- ✅ pipe puro: solo si cambia gasto.importe -->
<td>{{ gasto.importe | currency }}</td>
```

Con OnPush y signals el coste de llamar a métodos es menor que con Zone.js (el component se revisa menos veces, módulo 49), pero sigue siendo buena práctica.

---

## ❌ Errores típicos

- No registrar el locale español (`$`, `Oct`) o no configurar la moneda.
- Mutar arrays y esperar que un *pure pipe* se actualice.
- *Impure pipes* para filtrar listas grandes.
- Lógica de negocio pesada en un pipe (llamadas HTTP dentro de `transform`).
- Olvidar importar el pipe en `imports` del component.
- Usar `| json` en producción para pintar datos.

---

## 🏋️ Ejercicio

1. Configura `LOCALE_ID` `es`, euros y formato de fecha por defecto, y comprueba fechas e importes en el catálogo.
2. Crea `tiempoRelativo` y úsalo en "vence …" de los préstamos.
3. Crea `tamanoArchivo` (lo usarás al subir tickets) e `iban` (extractos bancarios).
4. Implementa `filtrarPor` como *pure pipe*, demuestra que no se actualiza al mutar el array y que sí con `update(l => [...l, x])`; luego sustitúyelo por un `computed`.
5. Muestra "Sin préstamos / 1 préstamo / N préstamos" con `i18nPlural`.
<details>
<summary>Solución</summary>

**1. Locale.** Mete la configuración en una función: así `app.config.ts` y los tests usan exactamente lo mismo (los tests **no** cargan `app.config.ts`, y sin esto `LibroCard` seguiría pintando "August 1, 1965"):

```ts
// core/locale.ts
import { DATE_PIPE_DEFAULT_OPTIONS, registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { DEFAULT_CURRENCY_CODE, LOCALE_ID, Provider } from '@angular/core';

/** El idioma del build localizado (módulo 59), si lo hay: el CLI lo deja en $localize.locale. */
function idiomaDelBuild(): string | undefined {
  return (globalThis as { $localize?: { locale?: string } }).$localize?.locale;
}

/**
 * Español + euros + dd/MM/yyyy. Función para reutilizarla en app.config y en los tests.
 *
 * Preparada para el módulo 59 (i18n): en un build localizado, el CLI ya fija LOCALE_ID ("en" en
 * dist/…/en) e incluye sus datos de locale. Si aquí forzáramos LOCALE_ID = 'es', la versión
 * inglesa mostraría las fechas y los importes en español. Por eso solo se fija sin build
 * localizado (este proyecto hoy, los tests, ng serve sin idioma).
 */
export function provideLocaleEs(): Provider[] {
  registerLocaleData(localeEs);
  const localizado = idiomaDelBuild();
  return [
    ...(localizado ? [] : [{ provide: LOCALE_ID, useValue: 'es' }]),
    { provide: DEFAULT_CURRENCY_CODE, useValue: 'EUR' }, // los importes son euros en cualquier idioma
    ...((localizado ?? 'es') === 'es'
      ? [{ provide: DATE_PIPE_DEFAULT_OPTIONS, useValue: { dateFormat: 'dd/MM/yyyy' } }]
      : []),
  ];
}
```

`(globalThis as …).$localize` y no `$localize` a secas: sin `@angular/localize` instalado (hasta el módulo 59), TypeScript no conoce `$localize` y no compilaría. Lo prueban los dos casos de `core/locale.spec.ts`.

```ts
// app.config.ts
import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter } from '@angular/router';
import { routes } from './app.routes';
import { provideLocaleEs } from './core/locale';

export const appConfig: ApplicationConfig = {
  providers: [provideBrowserGlobalErrorListeners(), provideRouter(routes), ...provideLocaleEs()],
};
```

En los specs que formatean fechas o importes:

```ts
beforeEach(() => TestBed.configureTestingModule({ providers: provideLocaleEs() }));
// LibroCard: 'longDate' ahora da "1 de agosto de 1965"
```

**2 y 5. `tiempoRelativo` e `i18nPlural` en "Mis préstamos".** El pipe es el del §4, en `shared/pipes/tiempo-relativo.ts`. Para que el test no dependa del reloj, el component recibe `ahora` como input (por defecto `Date.now()`):

```ts
// features/prestamos/components/mis-prestamos/mis-prestamos.ts
import { DatePipe, I18nPluralPipe } from '@angular/common';
import { Component, input } from '@angular/core';
import { Lista } from '../../../../shared/components/lista/lista';
import { TiempoRelativoPipe } from '../../../../shared/pipes/tiempo-relativo';
import { PrestamoResumen } from '../../interfaces/prestamos.models';

/** La misma Lista<T> que el catálogo, con otra plantilla de fila. */
@Component({
  selector: 'app-mis-prestamos',
  imports: [Lista, DatePipe, I18nPluralPipe, TiempoRelativoPipe],
  templateUrl: './mis-prestamos.html',
})
export class MisPrestamos {
  readonly prestamos = input.required<readonly PrestamoResumen[]>();
  /** "Ahora" inyectable: en producción Date.now(), en los tests una fecha fija. */
  readonly ahora = input(Date.now());
  protected readonly porId = (p: PrestamoResumen) => p.id;
  protected readonly plural = {
    '=0': 'Sin préstamos',
    '=1': '1 préstamo',
    other: '# préstamos',
  };
}
```

```html
<!-- features/prestamos/components/mis-prestamos/mis-prestamos.html -->
<h3>{{ prestamos().length | i18nPlural: plural }}</h3>
<app-lista [items]="prestamos()" [trackBy]="porId">
  <ng-template #fila let-p>
    {{ p.libro.titulo }} — devolver antes del {{ p.fecha_limite | date }}
    <small>(vence {{ p.fecha_limite | tiempoRelativo: ahora() }})</small>
  </ng-template>
  <p vacio>No tienes préstamos.</p>
</app-lista>
```

**3.** `tamanoArchivo` e `iban` son los del §4 (en `shared/pipes/`). El `iban` pasa a mayúsculas y no oculta nada si la cadena tiene 8 caracteres o menos.

**4. `filtrarPor` *pure* frente a `computed`.** Es una demostración, no una pantalla del producto: va en `labs/` (los laboratorios de los módulos, que solo usan `core/` y `shared/`):

```ts
// labs/demo-filtrar/demo-filtrar.ts
import { Component, computed, signal } from '@angular/core';
import { FiltrarPorPipe } from '../../shared/pipes/filtrar-por';

export interface GastoDemo {
  id: number;
  categoria: string;
}

/** Ejercicio 4: pipe puro + mutación (no se actualiza) frente a datos inmutables y computed. */
@Component({
  selector: 'app-demo-filtrar',
  imports: [FiltrarPorPipe],
  templateUrl: './demo-filtrar.html',
})
export class DemoFiltrar {
  readonly gastos = signal<GastoDemo[]>([
    { id: 1, categoria: 'super' },
    { id: 2, categoria: 'ocio' },
  ]);
  readonly categoria = signal('super');
  /** La alternativa recomendada: derivar datos con computed. */
  readonly filtrados = computed(() =>
    this.gastos().filter((g) => g.categoria === this.categoria()),
  );

  anadirMutando(g: GastoDemo) {
    this.gastos().push(g); // ❌ misma referencia: ni el pipe puro ni el computed se enteran
  }

  anadirInmutable(g: GastoDemo) {
    this.gastos.update((l) => [...l, g]); // ✅ referencia nueva
  }
}
```

```html
<!-- labs/demo-filtrar/demo-filtrar.html -->
<ul class="pipe">
  @for (g of gastos() | filtrarPor: 'categoria' : categoria(); track g.id) {
    <li>{{ g.id }}</li>
  }
</ul>
<ul class="computed">
  @for (g of filtrados(); track g.id) {
    <li>{{ g.id }}</li>
  }
</ul>
```

Los tests (`pipes.spec.ts`) crean los pipes dentro de un *injector* (inyectan `LOCALE_ID`), con `TestBed.runInInjectionContext` (módulo 45: `inject()` solo funciona mientras Angular crea el objeto, y `runInInjectionContext` simula ese momento), y prueban el ejercicio 4 con el component. Fíjate en que tras `anadirMutando` forzamos una revisión con `markForCheck()` y aun así el 3 no aparece: el *pure pipe* ve la misma referencia y el `computed` no recibe notificación. El `update` inmutable arregla los dos y el 3 aparece por fin:

```ts
// shared/pipes/pipes.spec.ts
import { LOCALE_ID } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { DemoFiltrar } from '../../labs/demo-filtrar/demo-filtrar';
import { IbanPipe } from './iban';
import { TamanoArchivoPipe } from './tamano-archivo';
import { TiempoRelativoPipe } from './tiempo-relativo';

describe('pipes propios', () => {
  const ahora = Date.parse('2026-10-19T12:00:00Z');

  /** Los pipes inyectan LOCALE_ID: se crean dentro de un injector con el idioma que toque. */
  function crear<T>(Pipe: new () => T, idioma = 'es'): T {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [{ provide: LOCALE_ID, useValue: idioma }] });
    return TestBed.runInInjectionContext(() => new Pipe());
  }

  it('tiempoRelativo', () => {
    const p = crear(TiempoRelativoPipe);
    expect(p.transform('2026-10-16T12:00:00Z', ahora)).toBe('hace 3 días');
    expect(p.transform('2026-10-19T14:00:00Z', ahora)).toBe('dentro de 2 horas');
    expect(p.transform('2026-10-20T12:00:00Z', ahora)).toBe('mañana');
    expect(p.transform(null, ahora)).toBe('');
  });

  it('tamanoArchivo', () => {
    const p = crear(TamanoArchivoPipe);
    expect(p.transform(512)).toBe('512 B');
    expect(p.transform(1536)).toBe('1,5 KB');
    expect(p.transform(5 * 1024 * 1024)).toBe('5 MB');
    expect(p.transform(undefined)).toBe('');
  });

  it('siguen el LOCALE_ID de la app, no un idioma fijo (módulos 44 y 59)', () => {
    expect(crear(TiempoRelativoPipe, 'en').transform('2026-10-16T12:00:00Z', ahora)).toBe(
      '3 days ago',
    );
    expect(crear(TamanoArchivoPipe, 'en').transform(1536)).toBe('1.5 KB');
  });

  it('iban', () => {
    const p = new IbanPipe();
    expect(p.transform('ES91 2100 0418 4502 0005 1332')).toBe('ES91 •••• •••• •••• •••• 1332');
    expect(p.transform('es9121000418450200051332', false)).toBe('ES91 2100 0418 4502 0005 1332');
    expect(p.transform('')).toBe('');
  });

  it('filtrarPor puro: mutar no actualiza, update sí', async () => {
    const fixture = TestBed.createComponent(DemoFiltrar);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const ids = (sel: string) => [...el.querySelectorAll(`${sel} li`)].map((li) => li.textContent);
    expect(ids('.pipe')).toEqual(['1']);

    fixture.componentInstance.anadirMutando({ id: 3, categoria: 'super' });
    fixture.componentRef.changeDetectorRef.markForCheck(); // forzamos una revisión
    await fixture.whenStable();
    expect(ids('.pipe')).toEqual(['1']); // ❌ el 3 no aparece
    expect(ids('.computed')).toEqual(['1']);

    fixture.componentInstance.anadirInmutable({ id: 4, categoria: 'super' });
    await fixture.whenStable();
    expect(ids('.pipe')).toEqual(['1', '3', '4']); // ✅ referencia nueva
    expect(ids('.computed')).toEqual(['1', '3', '4']);
  });
});
```

```ts
// features/prestamos/components/mis-prestamos/mis-prestamos.spec.ts
import { TestBed } from '@angular/core/testing';
import { provideLocaleEs } from '../../../../core/locale';
import { PrestamoResumen } from '../../interfaces/prestamos.models';
import { MisPrestamos } from './mis-prestamos';

const p = (id: number, titulo: string, fecha_limite: string): PrestamoResumen => ({
  id,
  libro: { id, titulo },
  fecha_limite,
  estado: 'activo',
});

describe('MisPrestamos', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: provideLocaleEs() }));

  it('reutiliza Lista<T>, formatea en español y pluraliza', async () => {
    const fixture = TestBed.createComponent(MisPrestamos);
    fixture.componentRef.setInput('ahora', Date.parse('2026-11-12T10:00:00Z'));
    fixture.componentRef.setInput('prestamos', [p(9, 'Dune', '2026-11-15T10:00:00Z')]);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('h3')?.textContent).toBe('1 préstamo');
    expect(el.querySelector('li')?.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      'Dune — devolver antes del 15/11/2026 (vence dentro de 3 días)',
    );

    fixture.componentRef.setInput('prestamos', [
      p(1, 'A', '2026-11-11T10:00:00Z'),
      p(2, 'B', '2026-11-13T10:00:00Z'),
    ]);
    await fixture.whenStable();
    expect(el.querySelector('h3')?.textContent).toBe('2 préstamos');
    expect(el.textContent).toContain('vence ayer');
    expect(el.textContent).toContain('vence mañana');

    fixture.componentRef.setInput('prestamos', []);
    await fixture.whenStable();
    expect(el.querySelector('h3')?.textContent).toBe('Sin préstamos');
    expect(el.querySelector('li')?.textContent).toBe('No tienes préstamos.');
  });
});
```

```bash
ng test --watch=false     # 15 archivos, 37 tests
```
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué diferencia hay entre un *pure pipe* y uno *impure*?
2. ¿Por qué `AsyncPipe` es *impure*?
3. ¿Por qué no es buena idea llamar a métodos en el template?
4. ¿Cuándo usarías un pipe y cuándo un `computed`?
5. ¿Cómo configurarías Angular para mostrar fechas y monedas en español?
