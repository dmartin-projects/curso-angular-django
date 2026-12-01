# 63 · *Monorepo* y librerías propias (*libraries*)

> **Objetivo:** organizar varios proyectos Angular en un *workspace* (varias aplicaciones que comparten código), crear una **librería** (*library*) con `ng-packagr` (con *secondary entry points*), consumirla en local y **publicarla** en npm o en un registro privado, con versionado semántico (*semantic versioning*). Y saber cuándo dar el salto a Nx.
>
> **Documentación oficial:** [Workspace and project files](https://angular.dev/reference/configs/file-structure) · [Creating libraries](https://angular.dev/tools/libraries/creating-libraries) · [Using libraries](https://angular.dev/tools/libraries/using-libraries) · [ng-packagr](https://github.com/ng-packagr/ng-packagr) · [Semantic versioning](https://semver.org/lang/es/) · [Nx](https://nx.dev/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *monorepos*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Gastos tiene dos públicos: los usuarios y el personal de soporte. Imagina que el panel de soporte pasa a ser **otra app**, con su propio *deployment*. Las dos necesitan el mismo *component* `Importe` (el que pinta "−42,50 €" en rojo), el mismo `AuthStore` y el mismo cliente de la API.

- **Copias y pegas:** a los tres meses arreglas el redondeo de `Importe` en una app y no en la otra. Ya hay dos versiones de "lo mismo".
- **Lo pones en una carpeta compartida** e importas con rutas como `../../../gastos/src/app/shared/importe`: la app de soporte depende de las tripas de la otra, y cualquier archivo interno que alguien mueva rompe a las dos.
- Y si mañana otro equipo, en otro repositorio, quiere usar tus *components*, ¿cómo se los das? ¿Cómo sabe si tu cambio le va a romper algo?

La solución tiene tres piezas: un ***workspace*** (un repositorio, un `package.json`, varias apps y librerías en `projects/`: un ***monorepo***), una **librería** con una ***public API*** explícita (`public-api.ts`: lo que no exportas no existe para los demás) y, si sale del repositorio, **publicarla** con ***semantic versioning* (SemVer)** para que los consumidores sepan qué esperar de cada versión.

### La idea en una imagen: dos apps, una librería

![Un workspace con dos apps, una librería con su public API y un entry point secundario](img/63-workspace.svg)

- **Las dependencias van en un solo sentido: app → librería.** La librería no sabe nada de las apps.
- **`public-api.ts` es la frontera.** `Importe` está fuera; `formatear()`, el detalle interno que usa, no. Puedes cambiar lo interno sin romper a nadie.
- **Un *secondary entry point*** (`@gastos/ui/graficos`) separa lo pesado: la app de soporte, que no importa gráficos, no lleva Chart.js en su *bundle*.
- **Las apps importan la librería compilada** (`ng build @gastos/ui` → `dist/`), por las `paths` del `tsconfig.json`: igual que si viniera de npm. Por eso la librería se construye antes que las apps.
- **`peerDependencies`**: la librería dice "necesito Angular 22", pero usa **la copia de la app**. Si lo pusiera en `dependencies`, podría haber dos Angular en el mismo *bundle*.

Es como un enchufe: la app solo conoce la forma del enchufe (la *public API*). Lo que hay detrás de la pared (el cableado interno de la librería) se puede rehacer entero sin que la lámpara se entere, mientras el enchufe siga igual.

| | Carpeta `shared/` | Librería en el *workspace* | Librería publicada (npm) | Nx |
|---|---|---|---|---|
| Para… | Una sola app | Varias apps del mismo repositorio | Otros repositorios u organizaciones | Muchas apps y equipos |
| Frontera | Ninguna: se importa cualquier archivo | `public-api.ts` | `public-api.ts` + versión | Además, reglas de límites entre librerías |
| Versionado | No | No (todo cambia a la vez) | **SemVer** | Opcional |

### Pruébalo: una librería y su *public API*

> 📁 **Dónde:** en una copia de la app de laboratorio, para que `angular-lab` no cargue con la librería: `cp -r ~/cursos/labs/angular-lab ~/cursos/labs/63-libreria && cd ~/cursos/labs/63-libreria`. Todos los comandos van ahí; el `app.ts` de la app sustituye a `src/app/app.ts` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

En la copia, la app se sigue llamando `angular-lab` (lo verás en `ng build angular-lab`).

```bash
npx ng generate library @gastos/ui     # crea projects/gastos/ui y añade "@gastos/ui" a las paths del tsconfig
```

Borra el `lib/ui.ts` de ejemplo (y su *spec*) y deja estos tres archivos: dos en `projects/gastos/ui/src/lib/` y el `public-api.ts` en `projects/gastos/ui/src/`:

```ts
// lib/importe.ts: un component de la librería (público)
import { Component, computed, input } from '@angular/core';
import { formatear } from './formato';

@Component({
  selector: 'gui-importe',
  template: `<span [class.negativo]="valor() < 0">{{ texto() }}</span>`,
})
export class Importe {
  readonly valor = input.required<number>();
  protected readonly texto = computed(() => formatear(this.valor()));
}
```

```ts
// lib/formato.ts: un detalle interno (NO se exporta en public-api.ts)
export function formatear(n: number): string {
  return n.toFixed(2).replace('.', ',') + ' €';
}
```

```ts
// public-api.ts: lo ÚNICO que ven las apps
export * from './lib/importe';
```

Y en la app:

```ts
// app.ts (la app): usa la librería como si viniera de npm
import { Component } from '@angular/core';
import { Importe } from '@gastos/ui';

@Component({
  selector: 'app-root',
  imports: [Importe],
  template: `<p>Mercadona: <gui-importe [valor]="-42.5" /></p>`,
})
export class App {}
```

```bash
npx ng build @gastos/ui      # primero la librería
npx ng build angular-lab     # después la app
```

```text
√ Built @gastos/ui
Built Angular Package
- to:   …/dist/gastos/ui
…
Initial chunk files | Names         |  Raw size | Estimated transfer size
main-D5EDLO3C.js    | main          | 197.24 kB |                54.15 kB
```

Ahora intenta usar el detalle interno desde la app: `import { Importe, formatear } from '@gastos/ui';`

```text
✘ [ERROR] TS2305: Module '"@gastos/ui"' has no exported member 'formatear'. [plugin angular-compiler]
```

Una versión es `MAJOR.MINOR.PATCH` (1.4.2): PATCH para arreglos, MINOR para novedades compatibles, MAJOR para cambios que rompen. `^1.2.0` en un `package.json` significa "cualquier versión que no cambie el primer número distinto de cero": `>=1.2.0 <2.0.0`. Comprobado con el paquete `semver` (el mismo que usa npm):

```bash
npx semver -r '^1.2.0' 1.2.1 1.3.0 2.0.0
npx semver -r '^0.1.0' 0.1.1 0.2.0 1.0.0
```

```text
1.2.1
1.3.0
0.1.1
```

Lo que tienes que ver:

- **La app no puede tocar lo que la librería no exporta.** `formatear` existe y `Importe` lo usa, pero para la app no está. Esa es toda la gracia de `public-api.ts`.
- **El `package.json` generado en `dist/gastos/ui`** trae `peerDependencies` (`@angular/core ^22.2.0`), `"sideEffects": false` (para el *tree-shaking*) y `exports`: es exactamente lo que se publicaría en npm.
- **`^1.2.0` acepta 1.2.1 y 1.3.0 pero no 2.0.0; `^0.1.0` ni siquiera acepta 0.2.0.** Antes de la 1.0, cada MINOR se trata como incompatible.

![SemVer: qué versiones acepta el caret en 1.x y en 0.x](img/63-semver.svg)

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Workspace* (`projects/`, un `package.json`) | Varias apps con una sola versión de Angular | Repositorios que divergen; cada app con su Angular |
| `public-api.ts` | Separar lo público de lo interno | Las apps usan detalles internos y cada cambio rompe a alguien |
| Prefijo propio en los selectores (`gui-`) | No chocar con los *components* de las apps | Dos `app-tarjeta` distintos |
| `peerDependencies` | Usar el Angular de la app | Dos copias de Angular: errores de *dependency injection* muy raros |
| *Secondary entry points* | Que cada app solo se lleve lo que usa | Chart.js en el *bundle* de una app sin gráficos |
| `paths` del `tsconfig.json` (también `@gastos/ui/*`) | Importar la librería por su nombre | `Could not resolve "@gastos/ui"` |
| SemVer + `CHANGELOG.md` | Decir a los consumidores si una versión les rompe algo | Un `npm update` que rompe producción |
| `--provenance` y el token como secreto de la CI | Publicar de forma segura y verificable | Un token en el repositorio publica en tu nombre |

### Dónde lo verás en Gastos

- **Gastos no es un *monorepo*, y es una decisión**: una sola app (`angular.json` con un único proyecto, `gastos`). El soporte es una *feature* con *lazy loading* (`features/soporte/soporte.routes.ts`, módulos 79 y 81), no una segunda app.
- **Lo compartido vive en `src/app/shared/`** (`importe.ts`, `grafico.ts`, `selector-categoria.ts`, `confirmar.ts`): la carpeta de la primera fila de la tabla. Con una sola app no hace falta más.
- **El ejercicio de este módulo** lo convierte en *workspace*: `gastos-ws/` (en `code_base/1.biblioteca-practica/`) tiene las apps `gastos` y `soporte` y la librería `@gastos/ui` con su *entry point* `graficos`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Cuándo pasarías de una carpeta <code>shared/</code> a una librería?</summary>

Cuando hay **más de una app** que la usa (o un equipo distinto), cuando quieres una frontera clara entre lo público y lo interno, o cuando hay que versionarla y publicarla. Con una sola app, `shared/` basta.
</details>

<details>
<summary>2. Tu librería pone <code>@angular/core</code> en <code>dependencies</code> en vez de en <code>peerDependencies</code>. ¿Qué puede pasar?</summary>

Que npm instale una segunda copia de Angular para la librería. Dos Angular en la misma página tienen dos sistemas de *dependency injection* distintos: `inject()` no encuentra *providers*, `InjectionToken` "iguales" no coinciden… errores muy difíciles de entender.
</details>

<details>
<summary>3. Renombras un <i>input</i> de <code>gui-importe</code>. La versión actual es 1.4.2. ¿Cuál publicas? ¿Y si fuera 0.4.2?</summary>

2.0.0: renombrar un *input* rompe a quien lo usa (cambio incompatible: MAJOR). En `0.x`, 0.5.0: antes de la 1.0, SemVer sube la MINOR para los cambios incompatibles, y `^0.4.2` no la instalará sola.
</details>

<details>
<summary>4. La app de soporte solo usa <code>Importe</code>, pero su <i>bundle</i> lleva Chart.js. ¿Qué arreglarías?</summary>

Sacar los gráficos a un *secondary entry point* (`@gastos/ui/graficos`) y que solo lo importe la app que los usa. Y mapear `@gastos/ui/*` en las `paths` del `tsconfig.json`, que `ng generate library` no lo hace.
</details>

> **Ahora sí, el detalle.** Por qué un *monorepo* (§1), el *workspace* con varias apps y su trampa de nombres (§2), la anatomía de una librería (§3), los *secondary entry points* (§4), construir y consumir en local (§5), publicar y versionar (§6) y cuándo pasar a Nx (§7).

---

## 1. ¿Por qué un monorepo?

Casos reales:

- **Varias aplicaciones** con piezas comunes: la app de gastos para usuarios y un panel interno de soporte; ambas usan los mismos *components* de interfaz, el mismo cliente de la API y el mismo `AuthStore`.
- Un **sistema de diseño** (*design system*) de la empresa usado por varios equipos.
- Código compartido que quieres **probar y versionar** por separado.

Opciones:

| Opción | Cuándo |
|---|---|
| **Carpetas dentro de una app** (`shared/`, `core/`) | Una sola aplicación: lo que hemos hecho hasta ahora |
| ***Workspace* de Angular CLI** con `projects/` | Pocas apps y librerías del mismo equipo, sin publicar o publicando de vez en cuando |
| **Nx** | Muchas apps/librerías, varios equipos, *builds* afectados por cambios, *cache* de tareas, límites entre módulos (*module boundaries*) |
| **Librerías publicadas en npm** | Código usado desde **otros repositorios** u organizaciones |

## 2. *Workspace* con varias aplicaciones

```bash
ng new gastos-ws --no-create-application          # workspace vacío
cd gastos-ws
ng generate application gastos --style=scss
ng generate application soporte --style=scss
ng generate library @gastos/ui                    # componentes de interfaz
ng generate library @gastos/api                   # cliente de la API, tipos, interceptores
```

```
gastos-ws/
├── angular.json            # un "project" por app y por librería
├── package.json            # UNA sola versión de Angular y dependencias para todo
├── tsconfig.json           # "paths" que mapean @gastos/ui → la librería
├── projects/
│   ├── gastos/             # app
│   │   ├── src/            # el código de la app
│   │   ├── ui/             # librería @gastos/ui (queda DENTRO de la app: mismo nombre que el scope)
│   │   │   ├── ng-package.json
│   │   │   ├── package.json   # nombre, versión y peerDependencies de la librería
│   │   │   └── src/
│   │   │       ├── public-api.ts
│   │   │       └── lib/
│   │   └── api/            # librería @gastos/api
│   └── soporte/            # app
└── dist/
    ├── gastos/             # el build de la app
    └── libs/gastos-ui/     # el build de la librería (tras cambiar su "dest", abajo)
```

Como la app y el *scope* se llaman igual, las dos escribirían en `dist/gastos/`. Cambia el destino de la librería: `"dest": "../../../dist/libs/gastos-ui"` en su `ng-package.json`, y las `paths` del `tsconfig.json` (`"@gastos/ui": ["./dist/libs/gastos-ui"]`). La nota de abajo cuenta qué pasa si no.

```bash
ng serve gastos --host 0.0.0.0
ng build soporte
ng test @gastos/ui
```

> ⚠️ **Comprobado** (Angular 22.2), con exactamente estos nombres:
>
> - La librería `@gastos/ui` acaba **dentro** de la carpeta de la app `gastos` (`projects/gastos/ui`). Peor aún, se construye en `dist/gastos/ui`, y **`ng build gastos` borra `dist/gastos/` entera** antes de escribir la app: la librería desaparece y la siguiente app falla con `Could not resolve "@gastos/ui"`. Si la app y el *scope* de la librería se llaman igual, cambia el destino de la librería en su `ng-package.json` (`"dest": "../../../dist/libs/gastos-ui"`) y las `paths` del `tsconfig.json` (`"@gastos/ui": ["./dist/libs/gastos-ui"]`).
> - `ng new` con el `ng` instalado en **otro** proyecto falla ("*This command is not available when running the Angular CLI inside a workspace*"). Para crear un *workspace* nuevo, `npx @angular/cli@22 new …`.

## 3. Anatomía de una librería

```ts
// projects/gastos/ui/src/public-api.ts: lo ÚNICO que ven los consumidores
export * from './lib/components/tarjeta/tarjeta';
export * from './lib/components/importe/importe';
export * from './lib/components/selector-categoria/selector-categoria';
export * from './lib/pipes/tamano-archivo';
export type { OpcionesGrafico } from './lib/interfaces/grafico';
```

- ***Public API* explícita**: lo que no exportes en `public-api.ts` es interno y puedes cambiarlo sin romper a nadie.
- Prefijo propio en los selectores (`gui-tarjeta`) para no chocar con las apps.
- La librería **no** importa nada de las apps (las dependencias van en un solo sentido: app → librería). Es el `shared/` de varias apps (módulo 40, §2), así que se organiza igual: `components/<componente>/`, `pipes/`, `interfaces/`, sin dominio de ninguna *feature*.
- Sin *services* con *state* global inesperado: si la librería necesita configuración, una función `provideGastosUi(config)` (módulo 45).

```json
// projects/gastos/ui/package.json
{
  "name": "@gastos/ui",
  "version": "1.2.0",
  "peerDependencies": {
    "@angular/common": "^22.2.0",
    "@angular/core": "^22.2.0",
    "@angular/cdk": "^22.2.0"
  },
  "dependencies": { "tslib": "^2.3.0" },
  "sideEffects": false
}
```

`tslib` la añade el CLI: son las funciones auxiliares que usa el código compilado por TypeScript.

- **`peerDependencies`** para Angular y librerías que la app ya tiene: la librería usa **la versión de la app**, no trae otra copia. `dependencies` solo para lo que es realmente interno.
- La regla para cada dependencia: si la app también puede usarla o debe haber **una sola copia** (Angular, CDK, RxJS, Chart.js) → `peerDependencies`. Si es un detalle que la app nunca verá (una utilidad pequeña, como `tslib`) → `dependencies`. Si solo la necesita un *entry point* (Chart.js para `@gastos/ui/graficos`, §4) → `peerDependencies` marcada `"optional": true` en `peerDependenciesMeta`: la app de soporte no tiene que instalarla y npm no avisa.
- `sideEffects: false` permite al *bundler* eliminar lo que no se usa (*tree-shaking*).
- Una librería genera **declaraciones de tipos** (*type declarations*, `.d.ts`), y eso es más estricto que compilar una app. Al mover el `Grafico` del módulo 61, `readonly opciones = input<ChartOptions>({})` falla con `TS2883: The inferred type of 'opciones' cannot be named without a reference to '_DeepPartialObject'…` (un tipo interno de Chart.js). En la app compilaba; en la librería hay que anotar el tipo: `readonly opciones: InputSignal<ChartOptions> = input<ChartOptions>({})`.

## 4. *Secondary entry points*

Para que una app que solo usa los *components* básicos no arrastre el código de los gráficos (y su dependencia de Chart.js), divide la librería:

```
projects/gastos/ui/
├── src/public-api.ts              → import { Tarjeta } from '@gastos/ui'
└── graficos/
    ├── ng-package.json            → { "lib": { "entryFile": "src/public-api.ts" } }
    └── src/public-api.ts          → import { Grafico } from '@gastos/ui/graficos'
```

```json
// tsconfig.json del workspace: mapear también los subpaths
"paths": {
  "@gastos/ui": ["./dist/libs/gastos-ui"],
  "@gastos/ui/*": ["./dist/libs/gastos-ui/*"]
}
```

> 🔎 **Comprobado con Angular 22.2 / ng-packagr 22:** `ng build` de la librería construye cada *entry point* por separado ("Built biblioteca-ui", "Built biblioteca-ui/graficos") y añade el *subpath* a los `exports` del `package.json` generado. Pero el `tsconfig.json` que crea `ng generate library` solo mapea el nombre principal (`"biblioteca-ui": ["./dist/biblioteca-ui"]`): importar `biblioteca-ui/graficos` desde la app falla ("Unknown reference") hasta que añades la entrada `"biblioteca-ui/*"`.

## 5. Construir y consumir en local

```bash
ng build @gastos/ui                       # → dist/libs/gastos-ui (formato APF, *Angular Package Format*: la estructura que deben tener las librerías de Angular en npm; ESM, tipos, package.json con "exports")
ng build @gastos/ui --watch               # mientras desarrollas la librería y la app a la vez
```

> 🔎 Arranca primero `ng build @gastos/ui --watch` y espera a "*Compilation complete*" antes de `ng serve gastos`: el *watch* vacía `dist/` al empezar y, si la app compila en ese momento, falla con "*Unknown reference*" (se arregla sola al guardar cualquier archivo de la app). Con los dos en marcha, un cambio en la librería llega al navegador en 2-3 s ("*Page reload sent to client(s)*").

Las `paths` del `tsconfig.json` apuntan a **`dist/`**: la app consume la librería **compilada**, igual que la consumiría desde npm. Por eso hay que construir la librería antes que la app (en la CI: primero las librerías).

> 💡 Algunos equipos apuntan las `paths` al código fuente (`projects/gastos/ui/src/public-api.ts`) para no tener que reconstruir: es más cómodo, pero no compruebas que la librería empaquetada funciona. Haz al menos un *build* real en la CI.

## 6. Publicar

### En npm (pública) o GitHub Packages / un registro privado

```bash
ng build @gastos/ui                       # siempre desde dist, nunca desde projects/
cd dist/libs/gastos-ui
npm publish --access public               # npm (el scope @gastos, el prefijo de la organización, debe ser tuyo en npmjs)
```

Registro privado (GitHub Packages, GitLab, Verdaccio, Azure Artifacts): un `.npmrc` en el proyecto:

```ini
@gastos:registry=https://npm.pkg.github.com
//npm.pkg.github.com/:_authToken=${NPM_TOKEN}
```

> 🔐 `${NPM_TOKEN}` no es el token: npm lo sustituye por la variable de entorno del mismo nombre al ejecutarse, así que este archivo sí puede ir al repositorio. Lo que nunca se sube es el **valor** (`_authToken=ghp_…`): vive en tu terminal (`export NPM_TOKEN=…`) o en los secretos de la CI.

Para practicar sin cuenta ni Docker, un registro local con **Verdaccio** (`npm i verdaccio && npx verdaccio`, en `http://localhost:4873`). Hace de *proxy* de npmjs para todo lo que no sea tuyo. Para que el `CHANGELOG.md` viaje en el paquete, añádelo a `"assets"` en el `ng-package.json` (solo copia el `README` por defecto).

### Versionado semántico (*semantic versioning*)

`MAJOR.MINOR.PATCH`:

| Cambio | Ejemplo | Versión |
|---|---|---|
| Arreglo compatible (*patch*) | Corregir un estilo | 1.2.0 → 1.2.**1** |
| Funcionalidad nueva compatible (*minor*) | Nuevo *input* opcional, nuevo *component* | 1.2.1 → 1.**3**.0 |
| Cambio incompatible (*major*) | Renombrar un *input*, quitar un *export*, subir el mínimo de Angular | 1.3.0 → **2**.0.0 |

- **Antes de la 1.0.0, las reglas cambian**: SemVer considera `0.x` inestable, así que un cambio incompatible sube la *minor* (0.1.0 → 0.2.0). Y npm lo respeta: `^0.1.0` significa `>=0.1.0 <0.2.0`. `~1.2.0` es más estricto aún: solo *patch* (`>=1.2.0 <1.3.0`). 🔎 Comprobado con Verdaccio: tras publicar 0.2.0, `npm update` en el consumidor se queda en 0.1.0 y `npm outdated` lo muestra (*Wanted* 0.1.0, *Latest* 0.2.0).
- `CHANGELOG.md` con lo que cambia en cada versión (o **Changesets**, que lo automatiza en monorepos).
- Marca lo que vas a quitar como `@deprecated` en una *minor* antes de eliminarlo en la *major*.
- Si tu librería expone *schematics* de migración (`ng update @gastos/ui`), los consumidores actualizan automáticamente, como con Angular.

### Publicar desde la CI

Para publicar: sube la versión en `projects/gastos/ui/package.json`, actualiza el `CHANGELOG.md`, haz *commit* y `git tag ui-v0.2.0 && git push --tags`. El *tag* dispara el *workflow*:

```yaml
# .github/workflows/publicar-ui.yml (resumen; CI completa en el módulo 66)
on:
  push:
    tags: ['ui-v*']
jobs:
  publicar:
    runs-on: ubuntu-latest
    permissions: { contents: read, packages: write, id-token: write }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: 24, registry-url: 'https://registry.npmjs.org' }
      - run: npm ci
      - run: npx ng test @gastos/ui --watch=false
      - run: npx ng build @gastos/ui
      - run: npm publish --provenance --access public
        working-directory: dist/libs/gastos-ui
        env: { NODE_AUTH_TOKEN: '${{ secrets.NPM_TOKEN }}' }
```

- `--provenance` firma el paquete con el origen (este repositorio y este *workflow*): los consumidores pueden verificar de dónde viene.
- `id-token: write` permite a GitHub emitir la identidad con la que `--provenance` firma; `packages: write` solo hace falta si publicas en GitHub Packages.
- `setup-node` con `registry-url` escribe un `.npmrc` que lee el token de la variable `NODE_AUTH_TOKEN` (de ahí el nombre distinto al `NPM_TOKEN` de tu `.npmrc`): el valor sale de los secretos del repositorio.

## 7. Nx en dos párrafos

Cuando el *workspace* crece (decenas de librerías, varios equipos), **Nx** añade sobre el CLI de Angular: un **grafo de dependencias** (*dependency graph*) entre proyectos, comandos que solo construyen/testean **lo afectado** por un cambio (`nx affected -t test`), ***cache*** de resultados de tareas (local y remota), generadores (*generators*) y **reglas de límites** (*module boundaries*) (`@nx/enforce-module-boundaries`: la librería de UI no puede importar la de datos, una *feature* no puede importar otra).

Para el proyecto del curso (una app y, como mucho, una librería) el *workspace* del CLI es suficiente. Si en tu trabajo encuentras un monorepo con Nx, todo lo aprendido sirve igual: Nx usa los mismos *builders* de Angular por debajo.

---

## ❌ Errores típicos

- Exportarlo todo (sin *public API* pensada) y romper a los consumidores en cada cambio interno.
- Angular en `dependencies` de la librería (dos copias de Angular: errores de *dependency injection* muy raros).
- La librería importando código de una app.
- Publicar desde `projects/` en vez de `dist/`.
- Olvidar mapear los *secondary entry points* en `paths`.
- Romper la API en una versión menor.
- Tokens de npm en el repositorio.

---

## 🏋️ Ejercicio

1. Crea un *workspace* con la app `gastos` y la librería `@gastos/ui`; mueve a la librería `Tarjeta`, `SelectorCategoria` y el *pipe* `tamanoArchivo`.
2. Crea un *secondary entry point* `@gastos/ui/graficos` con el *component* `Grafico` (módulo 61) y comprueba que la app que no lo importa no incluye Chart.js en su *bundle*.
3. Usa la librería desde la app con `ng build @gastos/ui --watch` + `ng serve gastos`.
4. Publica una versión `0.1.0` en GitHub Packages (o en un Verdaccio local) e instálala en un proyecto nuevo.
5. Haz un cambio incompatible y decide qué versión le corresponde; escribe la entrada del `CHANGELOG`.
<details>
<summary>Solución</summary>

El *workspace* está en `biblioteca/gastos-ws` (repositorio propio), separado de la biblioteca.

**1. *Workspace* y librería.**

```bash
npx @angular/cli@22 new gastos-ws --no-create-application --defaults
cd gastos-ws
ng generate application gastos --style=scss --defaults
ng generate application soporte --style=scss --defaults
ng generate library @gastos/ui --defaults
npm i chart.js@4
```

Al llamarse igual la app y el *scope*, el destino de la librería cambia (ver el aviso del §2):

```json
{
  "$schema": "../../../node_modules/ng-packagr/ng-package.schema.json",
  "dest": "../../../dist/libs/gastos-ui",
  "lib": {
    "entryFile": "src/public-api.ts"
  },
  "assets": [
    "CHANGELOG.md"
  ]
}
```

```json
{
  "name": "@gastos/ui",
  "version": "0.2.0",
  "peerDependencies": {
    "@angular/common": "^22.2.0",
    "@angular/core": "^22.2.0",
    "chart.js": "^4.4.0"
  },
  "dependencies": {
    "tslib": "^2.3.0"
  },
  "sideEffects": false,
  "peerDependenciesMeta": {
    "chart.js": {
      "optional": true
    }
  }
}
```

Se copian `Tarjeta`, `SelectorCategoria` (con radios nativos) y el *pipe* `tamanoArchivo`, con el prefijo `gui-` en los selectores. Dentro de `src/lib/`, las mismas carpetas que el `shared/` de la biblioteca: `components/tarjeta/`, `components/selector-categoria/` y `pipes/`:

```ts
// projects/gastos/ui/src/public-api.ts
/*
 * API pública de @gastos/ui: lo ÚNICO que ven las aplicaciones. Lo que no se exporta aquí es interno.
 */
export * from './lib/components/tarjeta/tarjeta';
export * from './lib/components/selector-categoria/selector-categoria';
export * from './lib/pipes/tamano-archivo';
```

```ts
// projects/gastos/ui/src/lib/ui.spec.ts
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Categoria, SelectorCategoria, TamanoArchivoPipe, Tarjeta } from '../public-api';

@Component({
  imports: [Tarjeta, SelectorCategoria],
  template: `
    <gui-tarjeta><h2 tarjeta-titulo>Hola</h2>cuerpo</gui-tarjeta>
    <gui-selector-categoria [opciones]="categorias" [(value)]="elegida" />
  `,
})
class Host {
  categorias: Categoria[] = [
    { id: 1, nombre: 'Súper', color: '#2e7d32' },
    { id: 2, nombre: 'Ocio', color: '#6a1b9a' },
  ];
  elegida: number | null = null;
}

describe('@gastos/ui', () => {
  it('Tarjeta proyecta el título y el cuerpo', async () => {
    const f = TestBed.createComponent(Host);
    await f.whenStable();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('gui-tarjeta header')?.textContent).toBe('Hola');
    expect(el.querySelector('gui-tarjeta section')?.textContent).toBe('cuerpo');
  });

  it('SelectorCategoria: radios nativos con [(value)]', async () => {
    const f = TestBed.createComponent(Host);
    await f.whenStable();
    const radios = (f.nativeElement as HTMLElement).querySelectorAll<HTMLInputElement>('input[type=radio]');
    expect(radios).toHaveLength(2);
    radios[1].click();
    await f.whenStable();
    expect(f.componentInstance.elegida).toBe(2);
  });

  it('tamanoArchivo', () => {
    const p = new TamanoArchivoPipe();
    expect(p.transform(1536)).toBe('1,5 KB');
    expect(p.transform(null)).toBe('');
  });
});
```

**2. *Entry point* `@gastos/ui/graficos`**: `projects/gastos/ui/graficos/ng-package.json` con `{ "lib": { "entryFile": "src/public-api.ts" } }`, el `Grafico` del módulo 61 §7 (con el tipo de `opciones` anotado, como pide el §3) y, en el `tsconfig.json` del *workspace*:

```json
"paths": {
  "@gastos/ui": ["./dist/libs/gastos-ui"],
  "@gastos/ui/*": ["./dist/libs/gastos-ui/*"]
}
```

`gastos` usa todo y `soporte` solo la tarjeta:

```ts
// projects/gastos/src/app/app.ts
import { Component, signal } from '@angular/core';
import { Categoria, SelectorCategoria, TamanoArchivoPipe, Tarjeta } from '@gastos/ui';
import { Grafico } from '@gastos/ui/graficos';
import type { ChartData } from 'chart.js';

/** App "gastos": usa la librería entera, gráficos incluidos. */
@Component({
  selector: 'app-root',
  imports: [Tarjeta, SelectorCategoria, TamanoArchivoPipe, Grafico],
  templateUrl: './app.html',
})
export class App {
  protected readonly categorias: Categoria[] = [
    { id: 1, nombre: 'Súper', color: '#2e7d32' },
    { id: 2, nombre: 'Ocio', color: '#6a1b9a' },
  ];
  protected readonly categoria = signal<number | null>(1);
  protected readonly datos: ChartData = {
    labels: ['Súper', 'Ocio'],
    datasets: [{ data: [320, 85] }],
  };
}
```

```html
<!-- projects/gastos/src/app/app.html -->
<h1>Gastos</h1>
<gui-tarjeta>
  <h2 tarjeta-titulo>Nuevo gasto</h2>
  <gui-selector-categoria [opciones]="categorias" [(value)]="categoria" />
  <p class="adjunto">Ticket adjunto: {{ 254000 | tamanoArchivo }}</p>
</gui-tarjeta>
<gui-grafico
  tipo="doughnut"
  [datos]="datos"
  etiqueta="Gastos por categoría"
  style="height: 200px"
/>
```

```ts
// projects/soporte/src/app/app.ts
import { Component } from '@angular/core';
import { Tarjeta } from '@gastos/ui';

/** App "soporte": solo la tarjeta. No importa @gastos/ui/graficos → no debe llevar Chart.js. */
@Component({
  selector: 'app-root',
  imports: [Tarjeta],
  templateUrl: './app.html',
})
export class App {}
```

```html
<!-- projects/soporte/src/app/app.html -->
<h1>Soporte</h1>
<gui-tarjeta>
  <h2 tarjeta-titulo>Incidencia #42</h2>
  El usuario no puede subir el ticket.
</gui-tarjeta>
```

```text
$ ng build @gastos/ui
✔ Built @gastos/ui
✔ Built @gastos/ui/graficos

$ ng build gastos
Initial total | 225.53 kB
chunk-…js     | chart | 204.93 kB      ← Chart.js, aparte (import() dentro de Grafico)

$ ng build soporte
Initial total | 193.18 kB              ← ningún archivo contiene código de Chart.js
```

El `package.json` generado en `dist/libs/gastos-ui` declara los dos `exports`: `"."` y `"./graficos"`.

**3. Librería y app a la vez:**

```bash
ng build @gastos/ui --watch      # y esperar a "Compilation complete"
ng serve gastos --port 4300 --host 0.0.0.0
```

Al añadir una línea al *template* de `Tarjeta`, el *watch* recompila, `ng serve` dice "*Page reload sent to client(s)*" y la página ya la muestra (comprobado con Playwright, antes y después del cambio).

**4. Publicar en Verdaccio e instalar en otro proyecto:**

```yaml
# config.yaml: el mínimo para Verdaccio
storage: ./storage
auth:
  htpasswd: { file: ./htpasswd }
uplinks:
  npmjs: { url: https://registry.npmjs.org/ }
packages:
  '@gastos/*': { access: $all, publish: $authenticated }   # publicar, solo con usuario
  '**': { access: $all, proxy: npmjs }                      # lo demás, de npmjs
```

```bash
npm i verdaccio@6 && npx verdaccio --config ./config.yaml
npm adduser --registry http://localhost:4873                    # crea el usuario y guarda su token
# publicar DESDE dist:
cd dist/libs/gastos-ui
npm publish --registry http://localhost:4873                    # + @gastos/ui@0.1.0

# en un proyecto nuevo (otro repositorio):
npx @angular/cli@22 new consumidor --defaults
cd consumidor
echo "@gastos:registry=http://localhost:4873" > .npmrc
npm i @gastos/ui@0.1.0
```

El consumidor importa `Tarjeta` y `TamanoArchivoPipe` desde `@gastos/ui` y compila (195 kB iniciales).

**5. Cambio incompatible:** el *input* `categorias` de `gui-selector-categoria` pasa a llamarse `opciones`. Estamos en `0.x`, así que es la **0.2.0**:

```markdown
# Changelog de @gastos/ui

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versionado: [SemVer](https://semver.org/lang/es/).

## [0.2.0] - 2026-10-20

### ⚠️ Cambios incompatibles

- `gui-selector-categoria`: el input `categorias` se llama ahora `opciones` (el componente
  se usa también para cuentas y etiquetas). Para actualizar:
  `<gui-selector-categoria [categorias]="lista">` → `<gui-selector-categoria [opciones]="lista">`.

> Mientras la versión empiece por `0.`, SemVer permite cambios incompatibles en una versión
> **menor**: por eso es 0.2.0 y no 1.0.0. A partir de 1.0.0, este cambio exigiría 2.0.0.

## [0.1.0] - 2026-10-20

### Añadido

- `gui-tarjeta`, `gui-selector-categoria` y el pipe `tamanoArchivo`.
- Entry point secundario `@gastos/ui/graficos` con `gui-grafico` (Chart.js como `peerDependency` opcional).
```

```text
$ npm publish …                       + @gastos/ui@0.2.0
$ cd consumidor && npm update @gastos/ui && npm outdated @gastos/ui
Package     Current  Wanted  Latest
@gastos/ui    0.1.0   0.1.0   0.2.0    ← "^0.1.0" no salta a la 0.2.0: el cambio no rompe a nadie sin avisar
```
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cuándo crearías una librería en vez de una carpeta `shared/`?
2. ¿Por qué Angular debe ir en `peerDependencies` de una librería?
3. ¿Qué es un *secondary entry point* y qué problema resuelve?
4. ¿Qué número de versión le pondrías a renombrar un *input*? ¿Y a añadir uno opcional?
5. ¿Qué aporta Nx sobre un *workspace* del CLI de Angular?
