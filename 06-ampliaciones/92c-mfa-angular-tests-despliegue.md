# 92c · Ampliación: MFA y *login* moderno (c): Angular, los tests, Playwright, el despliegue y el cierre de la serie

> **El módulo 92 se lee en tres partes:** 92a (los factores, las decisiones, el dominio y la aplicación) · 92b (los *adapters*, la API y el *authorization server*) · **92c** (Angular, los tests, Playwright, el despliegue y el cierre de la serie). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «92a §6» lleva a su parte.

> Viene de **92b**: lo que ya se ha hecho está allí. El código de referencia está en los *commits* `92` y `92 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.

---

## 19. Angular

Antes de tocar Angular, regenera el esquema OpenAPI y los tipos, como en el módulo 80: los *serializers* de la API (92b) son tipos nuevos (`Seguridad`, `SesionActiva`, `AltaTotp`…) y, hasta que `esquema.ts` los tenga, `ng build` no compila nada de lo que sigue.

```bash
cd backend && uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
cd ../frontend && npm run api:tipos
```

Sus nombres cortos se añaden a `tipos.ts` en §19.6.

### 19.1 WebAuthn con la API del navegador: `core/auth/passkeys.ts`

Un servicio pequeño que envuelve `navigator.credentials` (para poder sustituirlo en los tests, que corren en jsdom sin WebAuthn). `parse…OptionsFromJSON` convierte las opciones del *backend* (base64url) en lo que quiere la API (`ArrayBuffer`), y `toJSON()` hace el camino de vuelta (92a §3.7). `esCancelacion` distingue "la persona cerró la ventana" de un error de verdad: lo primero no se le enseña como error.

```typescript
// frontend/src/app/core/auth/passkeys.ts
import { Service } from '@angular/core';

/**
 * Módulo 92: WebAuthn con la API nativa del navegador. Gastos (py_webauthn) manda las opciones en el JSON de la
 * especificación; `PublicKeyCredential.parse…OptionsFromJSON()` las convierte (los `challenge` e `id` en base64url
 * pasan a ArrayBuffer) y `credential.toJSON()` hace el camino de vuelta. Las dos son de WebAuthn nivel 3 y Baseline
 * desde 2025: sin librerías. Este servicio envuelve `navigator` para poder sustituirlo en los tests.
 */
@Service()
export class Passkeys {
  /** ¿Sabe este navegador hacer passkeys con JSON? (en jsdom, o en uno muy antiguo, no: no se ofrecen). */
  disponible(): boolean {
    return (
      typeof PublicKeyCredential !== 'undefined' &&
      typeof PublicKeyCredential.parseRequestOptionsFromJSON === 'function'
    );
  }

  /** ¿Puede ofrecer las passkeys en el autorrelleno del campo email (conditional UI)? */
  async autorrelleno(): Promise<boolean> {
    return this.disponible() && (await PublicKeyCredential.isConditionalMediationAvailable?.());
  }

  /** navigator.credentials.create(): registra una passkey nueva en el autenticador. */
  async crear(opciones: PublicKeyCredentialCreationOptionsJSON): Promise<RegistrationResponseJSON> {
    const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(opciones);
    const credencial = (await navigator.credentials.create({ publicKey })) as PublicKeyCredential;
    return credencial.toJSON() as RegistrationResponseJSON;
  }

  /**
   * navigator.credentials.get(): firma el reto con una passkey. `condicional`: sin ventana; la promesa espera a que
   * la persona elija una passkey en el autorrelleno del email (hasta que se aborte con `signal`).
   */
  async firmar(
    opciones: PublicKeyCredentialRequestOptionsJSON,
    { condicional = false, signal }: { condicional?: boolean; signal?: AbortSignal } = {},
  ): Promise<AuthenticationResponseJSON> {
    const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(opciones);
    const credencial = (await navigator.credentials.get({
      publicKey,
      signal,
      ...(condicional ? { mediation: 'conditional' as CredentialMediationRequirement } : {}),
    })) as PublicKeyCredential;
    return credencial.toJSON() as AuthenticationResponseJSON;
  }
}

/** Lo que pasa cuando la persona cierra la ventana del navegador o no hay ninguna passkey: no es un error de Gastos. */
export function esCancelacion(error: unknown): boolean {
  return error instanceof DOMException && ['NotAllowedError', 'AbortError'].includes(error.name);
}
```

Los tipos `PublicKeyCredentialRequestOptionsJSON`, `AuthenticationResponseJSON` y compañía son del propio TypeScript (`lib.dom`): ni siquiera hace falta un paquete de tipos.

### 19.2 El *login* en dos pasos: `AuthStore`

El *login* ya no devuelve siempre una sesión. `Inicio` es una unión: `{ dentro: true }` o `{ dentro: false, factores }`. Las tres formas de entrar (contraseña, segundo paso, *passkey*) pasan por `iniciar()`, que hace lo mismo con la respuesta: si trae un *access*, lo guarda y carga el usuario; si no, dice qué falta. Y todo el protocolo del *login* vive aquí, en `core/`: también los dos retos que firma una *passkey* (el de entrar sin contraseña y el del segundo paso) y la pregunta "¿con qué se completa este *login* a medias?". Las *pages* del *login* no hacen HTTP: se lo piden a `AuthStore`.

```diff
diff --git a/frontend/src/app/core/auth/auth-store.ts b/frontend/src/app/core/auth/auth-store.ts
--- a/frontend/src/app/core/auth/auth-store.ts
+++ b/frontend/src/app/core/auth/auth-store.ts
@@ -17,8 +17,9 @@ import {
 } from 'rxjs';
 
-import { Usuario } from '../api/tipos';
+import { RespuestaInicio, Usuario } from '../api/tipos';
 import { APP_CONFIG, RUTA_LOGIN } from '../config';
 import { SIN_AUTH, SIN_AVISO_ERROR } from '../http/contexto';
 import { ErrorApi } from '../http/errores';
+import { DatosSegundoFactor, Inicio } from './interfaces/auth.models';
 import { conCerrojo } from './cerrojo';
 
@@ -79,15 +80,68 @@ export class AuthStore {
   }
 
-  login(email: string, password: string) {
-    return this.http
-      .post<{ access: string }>(
+  /** Con MFA, la contraseña no da la sesión: el backend deja el login a medias (cookie HttpOnly) y dice con qué seguir. */
+  login(email: string, password: string): Observable<Inicio> {
+    return this.iniciar(
+      this.http.post<RespuestaInicio>(
         `${this.api}/auth/login/`,
         { email, password },
         { context: SIN_TOKEN() },
-      )
-      .pipe(
-        tap((r) => this._access.set(r.access)),
-        switchMap(() => this.cargarUsuario()),
-      );
+      ),
+    );
+  }
+
+  /** Módulo 92: con qué se puede completar un login a medias (o un error, si ese primer paso ha caducado). */
+  factoresPendientes() {
+    return this.http.get<{ factores: string[] }>(`${this.api}/auth/mfa/`, { context: SIN_TOKEN() });
+  }
+
+  /** Módulo 92: el reto que firma la passkey del segundo paso. */
+  retoSegundoFactor() {
+    return this.http.post<PublicKeyCredentialRequestOptionsJSON>(
+      `${this.api}/auth/mfa/reto/`,
+      null,
+      {
+        context: SIN_TOKEN(),
+      },
+    );
+  }
+
+  /** Módulo 92: el segundo paso del login (la cookie del primero la manda el navegador). */
+  completarSegundoFactor(datos: DatosSegundoFactor): Observable<Inicio> {
+    return this.iniciar(
+      this.http.post<RespuestaInicio>(`${this.api}/auth/mfa/`, datos, { context: SIN_TOKEN() }),
+    );
+  }
+
+  /** Módulo 92: el reto que firma una passkey para entrar sin contraseña. */
+  retoPasskey() {
+    return this.http.post<PublicKeyCredentialRequestOptionsJSON>(
+      `${this.api}/auth/passkey/reto/`,
+      null,
+      {
+        context: SIN_TOKEN(),
+      },
+    );
+  }
+
+  /** Módulo 92: entrar con una passkey, sin contraseña. */
+  entrarConPasskey(respuesta: AuthenticationResponseJSON): Observable<Inicio> {
+    return this.iniciar(
+      this.http.post<RespuestaInicio>(
+        `${this.api}/auth/passkey/`,
+        { respuesta },
+        { context: SIN_TOKEN() },
+      ),
+    );
+  }
+
+  private iniciar(peticion: Observable<RespuestaInicio>): Observable<Inicio> {
+    return peticion.pipe(
+      switchMap((r): Observable<Inicio> => {
+        if (!r.access) return of({ dentro: false, factores: r.segundo_factor ?? [] });
+        this._access.set(r.access);
+        return this.cargarUsuario().pipe(map(() => ({ dentro: true }) as const));
+      }),
+    );
   }
 
```

Los dos tipos que comparten `AuthStore` y las *pages* del *login*, en un archivo nuevo:

```typescript
// frontend/src/app/core/auth/interfaces/auth.models.ts
/** Cómo acaba un inicio de sesión: dentro, o falta el segundo factor (y con cuáles se puede dar). */
export type Inicio = { dentro: true } | { dentro: false; factores: string[] };

/** El segundo paso: un código (TOTP o de recuperación) o la respuesta de una passkey. */
export interface DatosSegundoFactor {
  factor: 'totp' | 'recuperacion' | 'passkey';
  codigo?: string;
  respuesta?: AuthenticationResponseJSON;
}
```

### 19.3 El *login*: el botón de la *passkey* y el autorrelleno

`autocomplete="username webauthn"` en el campo email y, al pintar la página, una llamada a `navigator.credentials.get({ mediation: 'conditional' })` que espera, sin ventanas, a que la persona elija una *passkey* en el desplegable (92a §3.5). La espera se aborta al salir de la página o al pulsar «Entrar con una passkey» (no puede haber dos ceremonias a la vez). Las *passkeys* solo se ofrecen donde el *social login* (la misma comprobación: no en las *previews*).

```diff
diff --git a/frontend/src/app/features/auth/pages/login/login.html b/frontend/src/app/features/auth/pages/login/login.html
--- a/frontend/src/app/features/auth/pages/login/login.html
+++ b/frontend/src/app/features/auth/pages/login/login.html
@@ -6,5 +6,6 @@
         <mat-form-field>
           <mat-label>Email</mat-label>
-          <input matInput type="email" autocomplete="username" [formField]="f.email" />
+          <!-- "webauthn": el navegador ofrece aquí las passkeys de Gastos (conditional UI, módulo 92) -->
+          <input matInput type="email" autocomplete="username webauthn" [formField]="f.email" />
           @if (f.email().touched() && f.email().invalid()) {
             <mat-error>{{ f.email().errors()[0].message }}</mat-error>
@@ -25,4 +26,10 @@
         <button mat-flat-button type="submit" [disabled]="f().submitting()">Entrar</button>
       </form>
+      <!-- Módulo 92: sin contraseña. Solo en el dominio de la app: las passkeys están atadas a él (rp_id) -->
+      @if (conPasskeys()) {
+        <button mat-stroked-button class="mt-2 w-full" (click)="entrarConPasskey()">
+          Entrar con una passkey
+        </button>
+      }
       <p class="mt-4 flex flex-wrap justify-between gap-2 text-sm">
         <a routerLink="/recuperar" class="underline">¿Has olvidado tu contraseña?</a>
diff --git a/frontend/src/app/features/auth/pages/login/login.ts b/frontend/src/app/features/auth/pages/login/login.ts
--- a/frontend/src/app/features/auth/pages/login/login.ts
+++ b/frontend/src/app/features/auth/pages/login/login.ts
@@ -1,3 +1,11 @@
-import { Component, computed, inject, input, signal } from '@angular/core';
+import {
+  afterNextRender,
+  Component,
+  computed,
+  DestroyRef,
+  inject,
+  input,
+  signal,
+} from '@angular/core';
 import { email, form, FormField, FormRoot, required } from '@angular/forms/signals';
 import { MatButtonModule } from '@angular/material/button';
@@ -7,11 +15,16 @@ import { MatDividerModule } from '@angular/material/divider';
 import { MatInputModule } from '@angular/material/input';
 import { Router, RouterLink } from '@angular/router';
-import { firstValueFrom } from 'rxjs';
+import { firstValueFrom, lastValueFrom } from 'rxjs';
 
 import { AuthStore } from '../../../../core/auth/auth-store';
+import { Inicio } from '../../../../core/auth/interfaces/auth.models';
+import { esCancelacion, Passkeys } from '../../../../core/auth/passkeys';
 import { mensajeSocial, Social } from '../../../../core/auth/social';
 import { RUTA_HOGARES } from '../../../../core/config';
 import { ErrorApi } from '../../../../core/http/errores';
 
+/** Un poco menos que los 5 minutos que el servidor guarda el reto de la passkey. */
+const RENOVAR_RETO_MS = 4 * 60_000;
+
 @Component({
   selector: 'app-login',
@@ -48,4 +61,19 @@ export default class Login {
   protected readonly error = signal<string | null>(null);
   protected readonly modelo = signal({ email: '', password: '' });
+  private readonly passkeys = inject(Passkeys);
+  protected readonly conPasskeys = computed(
+    () => this.passkeys.disponible() && this.social.disponible(),
+  );
+  /** La espera del autorrelleno (conditional UI): se aborta al salir o al pulsar el botón (una ceremonia cada vez). */
+  private autorrelleno: AbortController | null = null;
+  private destruido = false;
+
+  constructor() {
+    afterNextRender(() => void this.ofrecerEnElAutorrelleno());
+    inject(DestroyRef).onDestroy(() => {
+      this.destruido = true;
+      this.autorrelleno?.abort();
+    });
+  }
 
   protected readonly f = form(
@@ -61,6 +89,7 @@ export default class Login {
           this.error.set(null);
           try {
-            await firstValueFrom(this.auth.login(this.modelo().email, this.modelo().password));
-            await this.router.navigateByUrl(this.volver() ?? RUTA_HOGARES);
+            await this.seguir(
+              await firstValueFrom(this.auth.login(this.modelo().email, this.modelo().password)),
+            );
           } catch (e) {
             const mensajes: Record<number, string> = {
@@ -75,3 +104,52 @@ export default class Login {
     },
   );
+
+  /** Dentro, a donde iba; con MFA, al segundo paso (el login a medias está en una cookie HttpOnly). */
+  private async seguir(inicio: Inicio) {
+    if (inicio.dentro) await this.router.navigateByUrl(this.volver() ?? RUTA_HOGARES);
+    else
+      await this.router.navigate(['/login/segundo-factor'], {
+        queryParams: { volver: this.volver() ?? null },
+      });
+  }
+
+  protected async entrarConPasskey() {
+    this.autorrelleno?.abort();
+    this.autorrelleno = null;
+    // Si se cancela la ventana (o falla), el autorrelleno vuelve a ofrecerse: el email sigue ahí
+    if ((await this.conPasskey({ condicional: false })) !== 'dentro')
+      void this.ofrecerEnElAutorrelleno();
+  }
+
+  /** Conditional UI: las passkeys de Gastos aparecen en el autorrelleno del email, sin ventanas ni botones. */
+  private async ofrecerEnElAutorrelleno() {
+    if (!this.conPasskeys() || !(await this.passkeys.autorrelleno())) return;
+    // El reto vive 5 minutos en el servidor: quien deja el login abierto más y elige su passkey recibiría un error.
+    // La espera se rearma cada 4 minutos con un reto nuevo, hasta que entra, se va o pulsa el botón
+    while (!this.destruido) {
+      const espera = new AbortController();
+      this.autorrelleno = espera;
+      const renovar = setTimeout(() => espera.abort(), RENOVAR_RETO_MS);
+      const resultado = await this.conPasskey({ condicional: true, signal: espera.signal });
+      clearTimeout(renovar);
+      if (resultado !== 'cancelado' || this.autorrelleno !== espera) return;
+    }
+  }
+
+  private async conPasskey(opciones: {
+    condicional: boolean;
+    signal?: AbortSignal;
+  }): Promise<'dentro' | 'cancelado' | 'error'> {
+    this.error.set(null);
+    try {
+      const reto = await lastValueFrom(this.auth.retoPasskey());
+      const respuesta = await this.passkeys.firmar(reto, opciones);
+      await this.seguir(await firstValueFrom(this.auth.entrarConPasskey(respuesta)));
+      return 'dentro';
+    } catch (e) {
+      if (esCancelacion(e)) return 'cancelado';
+      this.error.set('No se ha podido entrar con la passkey.');
+      return 'error';
+    }
+  }
 }
```

El reto de la *passkey* vive 5 minutos en el servidor, y la espera del autorrelleno no tiene fin: quien deja el *login* abierto más tiempo y elige su *passkey* recibiría un error. Por eso la espera se **rearma cada 4 minutos** con un reto nuevo (`RENOVAR_RETO_MS`, la constante del principio del archivo), hasta que la persona entra, se va o pulsa el botón; y si pulsa el botón y cancela la ventana, el autorrelleno vuelve a ofrecerse. Lo prueba `login.spec.ts` con temporizadores falsos: a los 4 minutos, un segundo `POST /auth/passkey/reto/`.

### 19.4 El segundo paso: `features/auth/pages/segundo-factor/`

Se llega desde el *login* o desde la vuelta de un proveedor. La página no ve el primer paso (está en una *cookie* `HttpOnly`): pregunta con qué se puede completar y lo completa. Si el pendiente ha caducado (o es de otro navegador), lo dice y ofrece volver a entrar.

```typescript
// frontend/src/app/features/auth/pages/segundo-factor/segundo-factor.ts
import { Component, computed, inject, input, signal } from '@angular/core';
import { form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { AuthStore } from '../../../../core/auth/auth-store';
import { DatosSegundoFactor } from '../../../../core/auth/interfaces/auth.models';
import { esCancelacion, Passkeys } from '../../../../core/auth/passkeys';
import { RUTA_HOGARES } from '../../../../core/config';
import { ErrorApi } from '../../../../core/http/errores';

/**
 * Módulo 92: el segundo paso del login. Se llega desde el login con contraseña o desde la vuelta de un proveedor; en
 * los dos casos, el primer paso está en una cookie HttpOnly que esta página no ve: solo pregunta con qué se puede
 * completar (GET /auth/mfa/) y lo completa (POST /auth/mfa/).
 */
@Component({
  selector: 'app-segundo-factor',
  imports: [
    FormField,
    FormRoot,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    RouterLink,
  ],
  templateUrl: './segundo-factor.html',
})
export default class SegundoFactor {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  protected readonly passkeys = inject(Passkeys);
  readonly volver = input<string>();

  protected readonly factores = signal<string[]>([]);
  protected readonly caducado = signal(false);
  protected readonly conRecuperacion = signal(false);
  protected readonly error = signal<string | null>(null);
  private readonly modelo = signal({ codigo: '' });
  protected readonly factor = computed(() => (this.conRecuperacion() ? 'recuperacion' : 'totp'));

  protected readonly f = form(
    this.modelo,
    (r) => required(r.codigo, { message: 'Escribe el código' }),
    {
      submission: {
        action: async () => {
          await this.completar({ factor: this.factor(), codigo: this.modelo().codigo });
          return null;
        },
      },
    },
  );

  constructor() {
    this.auth.factoresPendientes().subscribe({
      next: (r) => this.factores.set(r.factores),
      error: () => this.caducado.set(true),
    });
  }

  protected async conPasskey() {
    try {
      const reto = await lastValueFrom(this.auth.retoSegundoFactor());
      await this.completar({ factor: 'passkey', respuesta: await this.passkeys.firmar(reto) });
    } catch (e) {
      if (!esCancelacion(e)) this.error.set('No se ha podido usar la passkey.');
    }
  }

  private async completar(datos: DatosSegundoFactor) {
    this.error.set(null);
    try {
      await firstValueFrom(this.auth.completarSegundoFactor(datos));
      await this.router.navigateByUrl(this.volver() ?? RUTA_HOGARES);
    } catch (e) {
      if (e instanceof ErrorApi && e.tipo === 'login_pendiente_no_valido') this.caducado.set(true);
      const errores = e instanceof ErrorApi ? Object.values(e.errores).flat() : [];
      this.error.set(
        errores[0] ?? (e instanceof ErrorApi ? e.titulo : 'No se ha podido comprobar.'),
      );
    }
  }
}
```

```html
<!-- frontend/src/app/features/auth/pages/segundo-factor/segundo-factor.html -->
<div class="grid min-h-full place-items-center p-4">
  <mat-card class="w-full max-w-sm">
    <mat-card-header><mat-card-title>Verificación en dos pasos</mat-card-title></mat-card-header>
    <mat-card-content>
      @if (caducado()) {
        <p role="alert" class="mt-4">El inicio de sesión ha caducado.</p>
        <a mat-flat-button class="mt-2" routerLink="/login">Volver a entrar</a>
      } @else {
        <p class="mt-4 mb-2 text-sm">
          {{
            conRecuperacion()
              ? 'Escribe uno de tus códigos de recuperación.'
              : 'Escribe el código de 6 cifras de tu app de autenticación.'
          }}
        </p>
        <form [formRoot]="f" class="flex flex-col gap-2">
          <mat-form-field>
            <mat-label>{{ conRecuperacion() ? 'Código de recuperación' : 'Código' }}</mat-label>
            <input
              matInput
              [attr.inputmode]="conRecuperacion() ? null : 'numeric'"
              autocomplete="one-time-code"
              [formField]="f.codigo"
            />
          </mat-form-field>
          @if (error()) {
            <p role="alert" class="text-sm text-error">{{ error() }}</p>
          }
          <button mat-flat-button type="submit" [disabled]="f().submitting()">Verificar</button>
        </form>
        @if (factores().includes('passkey') && passkeys.disponible()) {
          <button mat-stroked-button class="mt-2 w-full" (click)="conPasskey()">
            Usar una passkey
          </button>
        }
        @if (factores().includes('recuperacion')) {
          <button mat-button class="mt-2 w-full" (click)="conRecuperacion.set(!conRecuperacion())">
            {{
              conRecuperacion()
                ? 'Usar el código de la app'
                : '¿No tienes el móvil? Usa un código de recuperación'
            }}
          </button>
        }
      }
    </mat-card-content>
  </mat-card>
</div>
```

### 19.5 El *step-up*: un *interceptor* y un diálogo

El *interceptor* reconoce el 401 del RFC 9470 **por su cabecera** (no por el código: un 401 normal es un *access* caducado, que se resuelve con un *refresh*), abre el diálogo y, si la persona confirma, **repite la petición original**. `Reautenticacion.confirmar()` guarda la promesa en curso: si varias peticiones piden confirmar a la vez, hay un solo diálogo.

El recorrido, con los *interceptors* en el orden de `app.config.ts` (`cabeceras`, `errores`, `auth`, `reautenticacion`; la petición los cruza en ese orden y la respuesta, al revés):

1. El *component* hace `POST /auth/seguridad/totp/`. `auth` le pone el `Bearer` y `reautenticacion` la deja pasar.
2. Django responde 401 con `WWW-Authenticate: Bearer error="insufficient_user_authentication", …`. El primero que lo ve es `reautenticacion`, el último de la lista.
3. **Si la persona confirma** (`POST /auth/reautenticar/`, 204), `reautenticacion` repite `next(req)` con la misma `req`, que ya lleva el `Bearer` que puso `auth`: el *access token* no ha cambiado, porque la sesión apunta la nueva autenticación en el servidor (92a §6.2). La respuesta (200) llega al *component* como si nada.
4. **Si cancela**, `reautenticacion` relanza el 401. `auth` lo ve, pero `esReautenticacion` lo excluye: no intenta un *refresh*, que no lo arreglaría. `errores` lo convierte en un `ErrorApi` con el `type` del cuerpo, `reautenticacion_requerida`.

![Diagrama de secuencia del step-up con las columnas component, errores, auth, reautenticacion, API y DialogoReautenticar. El component hace POST /auth/seguridad/totp/, auth le pone el Bearer y la API responde 401 con WWW-Authenticate insufficient_user_authentication, que ve primero reautenticacion y abre el diálogo. Si la persona confirma (POST /auth/reautenticar/, 204), reautenticacion repite next(req) con la misma req y el mismo Bearer, y el 200 llega al component. Si cancela, reautenticacion relanza el 401, auth no hace refresh porque esReautenticacion lo excluye y errores lo convierte en un ErrorApi con type reautenticacion_requerida](img/92c-step-up.svg)

```typescript
// frontend/src/app/core/auth/reautenticacion.ts
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject, Injector, Service } from '@angular/core';
import { catchError, firstValueFrom, from, switchMap, throwError } from 'rxjs';

/**
 * Módulo 92: el step-up. Una acción sensible (cambiar la contraseña, activar el MFA, borrar un hogar…) responde 401 con
 * el reto del RFC 9470 si la sesión no se autenticó hace poco:
 *   WWW-Authenticate: Bearer error="insufficient_user_authentication", max_age="300"
 * El interceptor lo reconoce, pide confirmar (contraseña, código o passkey) y REPITE la petición: el backend apunta la
 * nueva autenticación en la sesión, así que el mismo access token ya vale. Quien la hizo no se entera.
 */
export function esReautenticacion(error: unknown): boolean {
  return (
    error instanceof HttpErrorResponse &&
    error.status === 401 &&
    !!error.headers.get('WWW-Authenticate')?.includes('insufficient_user_authentication')
  );
}

export const reautenticacionInterceptor: HttpInterceptorFn = (req, next) => {
  const reautenticacion = inject(Reautenticacion);
  return next(req).pipe(
    catchError((error: unknown) =>
      esReautenticacion(error)
        ? from(reautenticacion.confirmar()).pipe(
            switchMap((hecho) => (hecho ? next(req) : throwError(() => error))),
          )
        : throwError(() => error),
    ),
  );
};

/**
 * Una sola ventana aunque varias peticiones pidan confirmar a la vez.
 *
 * El diálogo se descarga la primera vez que hace falta (lazy loading con import()): el interceptor está en la
 * configuración de la app, y con imports estáticos el diálogo, MatDialog y los signal forms irían en el bundle
 * inicial de todas las visitas: unos 180 kB más, que lo dejarían por encima del aviso de 800 kB de angular.json,
 * para algo que casi nunca se abre.
 */
@Service()
export class Reautenticacion {
  private readonly injector = inject(Injector);
  private enCurso: Promise<boolean> | null = null;

  confirmar(): Promise<boolean> {
    this.enCurso ??= this.abrir().finally(() => (this.enCurso = null));
    return this.enCurso;
  }

  private async abrir(): Promise<boolean> {
    const [{ MatDialog }, { DialogoReautenticar }] = await Promise.all([
      import('@angular/material/dialog'),
      import('./dialogo-reautenticar/dialogo-reautenticar'),
    ]);
    // MatDialog es providedIn: 'root': el injector lo crea la primera vez que se pide
    const dialogo = this.injector.get(MatDialog).open(DialogoReautenticar, { width: '400px' });
    return (await firstValueFrom(dialogo.afterClosed())) === true;
  }
}
```

El diálogo se descarga la primera vez que hace falta (*lazy loading* con `import()`, como las *pages*). El *interceptor* está en la configuración de la app, así que con *imports* estáticos el diálogo, `MatDialog` y los *signal forms* irían en el *bundle* inicial de **todas** las visitas: unos 180 kB más, que lo dejarían por encima del aviso de 800 kB de `angular.json` (`maximumWarning`, módulo 57; sin ellos, el inicial pesa unos 790 kB), para una ventana que casi nadie abre. `MatDialog` es `providedIn: 'root'`, así que basta con pedírselo al `Injector` cuando ya está descargado.

El diálogo, en su carpeta (un archivo por *component*). Como todo `core/`, puede hacer HTTP: pregunta con qué se puede confirmar y envía la confirmación.

```typescript
// frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.ts
import { HttpClient } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { lastValueFrom } from 'rxjs';

import { FactoresReautenticacion } from '../../api/tipos';
import { APP_CONFIG } from '../../config';
import { ErrorApi } from '../../http/errores';
import { esCancelacion, Passkeys } from '../passkeys';
import { Navegador, Social } from '../social';

/** La ventana del step-up: confirmar con la contraseña, un código o una passkey (la abre Reautenticacion). */
@Component({
  selector: 'app-reautenticar',
  imports: [
    FormField,
    FormRoot,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  templateUrl: './dialogo-reautenticar.html',
})
export class DialogoReautenticar {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly ref = inject<MatDialogRef<DialogoReautenticar, boolean>>(MatDialogRef);
  private readonly navegador = inject(Navegador);
  protected readonly passkeys = inject(Passkeys);
  protected readonly social = inject(Social);
  protected readonly factores = signal<FactoresReautenticacion | null>(null);
  protected readonly conTotp = signal(false);
  protected readonly error = signal<string | null>(null);
  private readonly modelo = signal({ codigo: '' });

  protected readonly formulario = form(this.modelo, (r) => required(r.codigo), {
    submission: {
      action: async () => {
        const factor = this.conTotp() ? 'totp' : 'contrasena';
        await this.enviar({ factor, codigo: this.modelo().codigo });
        return null;
      },
    },
  });

  constructor() {
    this.http.get<FactoresReautenticacion>(`${this.api}/auth/reautenticar/`).subscribe((f) => {
      this.factores.set(f);
      this.conTotp.set(f.factores.includes('totp'));
    });
  }

  protected async conPasskey() {
    try {
      const opciones = await lastValueFrom(
        this.http.post<PublicKeyCredentialRequestOptionsJSON>(
          `${this.api}/auth/reautenticar/reto/`,
          null,
        ),
      );
      await this.enviar({ factor: 'passkey', respuesta: await this.passkeys.firmar(opciones) });
    } catch (e) {
      if (!esCancelacion(e)) this.error.set('No se ha podido usar la passkey.');
    }
  }

  /** Sin contraseña ni passkeys: una entrada nueva con su proveedor (vuelve a esta misma página). */
  protected conProveedor(proveedor: string) {
    this.navegador.ir(this.social.urlEntrar(proveedor, location.pathname));
  }

  private async enviar(datos: object) {
    this.error.set(null);
    try {
      await lastValueFrom(this.http.post(`${this.api}/auth/reautenticar/`, datos));
      this.ref.close(true);
    } catch (e) {
      const errores = e instanceof ErrorApi ? Object.values(e.errores).flat() : [];
      this.error.set(
        errores[0] ?? (e instanceof ErrorApi ? e.titulo : 'No se ha podido comprobar.'),
      );
    }
  }
}
```

```html
<!-- frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.html -->
<h2 mat-dialog-title>Confirma que eres tú</h2>
<mat-dialog-content>
  <p class="mb-4 text-sm">Por seguridad, esta acción necesita que vuelvas a identificarte.</p>
  @if (factores(); as f) {
    @if (f.factores.includes('totp') || f.factores.includes('contrasena')) {
      <form [formRoot]="formulario" class="flex flex-col gap-2" id="reautenticar">
        <mat-form-field>
          <mat-label>{{ conTotp() ? 'Código de tu app' : 'Contraseña' }}</mat-label>
          <input
            matInput
            [type]="conTotp() ? 'text' : 'password'"
            [attr.inputmode]="conTotp() ? 'numeric' : null"
            [attr.autocomplete]="conTotp() ? 'one-time-code' : 'current-password'"
            [formField]="formulario.codigo"
          />
        </mat-form-field>
      </form>
    }
    @if (f.factores.includes('passkey') && passkeys.disponible()) {
      <button mat-stroked-button class="w-full" (click)="conPasskey()">Usar una passkey</button>
    }
    @if (!f.factores.length) {
      <p class="text-sm">
        Tu cuenta no tiene contraseña: vuelve a entrar con
        {{ social.nombre(f.proveedores[0]) }}.
      </p>
      <button mat-stroked-button class="w-full" (click)="conProveedor(f.proveedores[0])">
        Entrar con {{ social.nombre(f.proveedores[0]) }}
      </button>
    }
  }
  @if (error()) {
    <p role="alert" class="mt-2 text-sm text-error">{{ error() }}</p>
  }
</mat-dialog-content>
<mat-dialog-actions align="end">
  <button mat-button [mat-dialog-close]="false">Cancelar</button>
  @if (factores()?.factores?.length) {
    <button mat-flat-button type="submit" form="reautenticar">Confirmar</button>
  }
</mat-dialog-actions>
```

El orden de los *interceptors* importa. La respuesta recorre la lista al revés, así que `reautenticacionInterceptor`, el último, ve el 401 el primero; y el de autenticación aprende a no confundirlo con un *access* caducado (si llega hasta él, es que la persona canceló):

```diff
diff --git a/frontend/src/app/app.config.ts b/frontend/src/app/app.config.ts
--- a/frontend/src/app/app.config.ts
+++ b/frontend/src/app/app.config.ts
@@ -24,4 +24,5 @@ import { routes } from './app.routes';
 import { authInterceptor } from './core/auth/auth.interceptor';
 import { AuthStore } from './core/auth/auth-store';
+import { reautenticacionInterceptor } from './core/auth/reautenticacion';
 import { ErroresGlobales } from './core/errores/errores-globales';
 import { esFalloDeCarga, recargarUnaVez } from './core/errores/recarga';
@@ -47,8 +48,14 @@ export const appConfig: ApplicationConfig = {
     ),
     // withXhr: el progreso de SUBIDA de los tickets solo lo da XMLHttpRequest (fetch no lo informa, módulo 51)
-    // Orden: la respuesta recorre la lista al revés → auth ve el 401 antes de que errores lo convierta en ErrorApi
+    // Orden: la respuesta recorre la lista al revés → auth ve el 401 antes de que errores lo convierta en ErrorApi; y
+    // antes que auth, reautenticacion (módulo 92): el 401 del step-up se resuelve (y se repite) donde nace
     provideHttpClient(
       withXhr(),
-      withInterceptors([cabecerasInterceptor, erroresInterceptor, authInterceptor]),
+      withInterceptors([
+        cabecerasInterceptor,
+        erroresInterceptor,
+        authInterceptor,
+        reautenticacionInterceptor,
+      ]),
     ),
     provideTanStackQuery(
diff --git a/frontend/src/app/core/auth/auth.interceptor.ts b/frontend/src/app/core/auth/auth.interceptor.ts
--- a/frontend/src/app/core/auth/auth.interceptor.ts
+++ b/frontend/src/app/core/auth/auth.interceptor.ts
@@ -6,4 +6,5 @@ import { esApiPropia } from '../config';
 import { SIN_AUTH } from '../http/contexto';
 import { AuthStore, esSesionRechazada } from './auth-store';
+import { esReautenticacion } from './reautenticacion';
 
 export const authInterceptor: HttpInterceptorFn = (req, next) => {
@@ -16,5 +17,6 @@ export const authInterceptor: HttpInterceptorFn = (req, next) => {
   return next(conToken(req, auth.access())).pipe(
     catchError((error: unknown) => {
-      if (!(error instanceof HttpErrorResponse) || error.status !== 401)
+      // (módulo 92: el 401 del step-up no es un access caducado; si llega aquí es que la persona no ha confirmado)
+      if (!(error instanceof HttpErrorResponse) || error.status !== 401 || esReautenticacion(error))
         return throwError(() => error);
       // access caducado: refrescar (una sola vez para todas las peticiones) y reintentar
```

### 19.6 «Seguridad» y «Sesiones»

Dos *pages* más en la *feature* `cuenta/`, y su `CuentaApi` gana sus llamadas:

```diff
diff --git a/frontend/src/app/features/cuenta/services/cuenta-api.ts b/frontend/src/app/features/cuenta/services/cuenta-api.ts
--- a/frontend/src/app/features/cuenta/services/cuenta-api.ts
+++ b/frontend/src/app/features/cuenta/services/cuenta-api.ts
@@ -2,5 +2,11 @@ import { HttpClient } from '@angular/common/http';
 import { inject, Service } from '@angular/core';
 
-import { Acceso, AplicacionConectada } from '../../../core/api/tipos';
+import {
+  Acceso,
+  AltaTotp,
+  AplicacionConectada,
+  Seguridad,
+  SesionActiva,
+} from '../../../core/api/tipos';
 import { APP_CONFIG } from '../../../core/config';
 
@@ -41,3 +47,55 @@ export class CuentaApi {
     );
   }
+
+  // ── Seguridad: verificación en dos pasos y passkeys (módulo 92)
+  seguridad() {
+    return this.http.get<Seguridad>(`${this.api}/auth/seguridad/`);
+  }
+
+  empezarTotp() {
+    return this.http.post<AltaTotp>(`${this.api}/auth/seguridad/totp/`, null);
+  }
+
+  /** El primer código de la app confirma el alta; la respuesta trae los códigos de recuperación. */
+  confirmarTotp(datos: { codigo: string }) {
+    return this.http.post<{ codigos: string[] }>(
+      `${this.api}/auth/seguridad/totp/confirmar/`,
+      datos,
+    );
+  }
+
+  desactivarTotp() {
+    return this.http.delete(`${this.api}/auth/seguridad/totp/`);
+  }
+
+  retoPasskey() {
+    return this.http.post<PublicKeyCredentialCreationOptionsJSON>(
+      `${this.api}/auth/seguridad/passkeys/reto/`,
+      null,
+    );
+  }
+
+  registrarPasskey(respuesta: RegistrationResponseJSON) {
+    return this.http.post(`${this.api}/auth/seguridad/passkeys/`, { respuesta });
+  }
+
+  quitarPasskey(id: number) {
+    return this.http.delete(`${this.api}/auth/seguridad/passkeys/${id}/`);
+  }
+
+  // ── Sesiones abiertas (módulo 92)
+  sesiones() {
+    return this.http.get<SesionActiva[]>(`${this.api}/auth/sesiones/`);
+  }
+
+  cerrarSesion(sid: string) {
+    return this.http.delete<void>(`${this.api}/auth/sesiones/${sid}/`);
+  }
+
+  cerrarLasDemas() {
+    return this.http.post<{ cerradas: number }>(
+      `${this.api}/auth/sesiones/cerrar-las-demas/`,
+      null,
+    );
+  }
 }
```

«Seguridad»: activar el TOTP (QR, clave para escribir a mano, primer código, los diez códigos **una vez** con «Ya los he guardado»), desactivarlo, y las *passkeys* (añadir, con el nombre del dispositivo por defecto; borrar). Cada acción puede abrir el diálogo del *step-up*, y el componente no lo sabe: el *interceptor* lo resuelve.

```typescript
// frontend/src/app/features/cuenta/pages/seguridad/seguridad.ts
import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { AltaTotp, PasskeyRegistrada } from '../../../../core/api/tipos';
import { esCancelacion, Passkeys } from '../../../../core/auth/passkeys';
import { Social } from '../../../../core/auth/social';
import { Avisos } from '../../../../core/http/avisos';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { CuentaApi } from '../../services/cuenta-api';

/**
 * Módulo 92: la verificación en dos pasos (TOTP y códigos de recuperación) y las passkeys. Todo lo que cambia la forma
 * de entrar es una acción sensible: si la sesión no es reciente, el backend responde con el reto del step-up y el
 * interceptor pide confirmar antes de repetir la petición (core/auth/reautenticacion.ts). Aquí no hay que hacer nada.
 */
@Component({
  selector: 'app-seguridad',
  imports: [
    DatePipe,
    FormField,
    FormRoot,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
  ],
  templateUrl: './seguridad.html',
})
export default class Seguridad {
  private readonly api = inject(CuentaApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  private readonly confirmaciones = inject(Confirmaciones);
  private readonly passkeys = inject(Passkeys);
  protected readonly social = inject(Social);

  protected readonly seguridad = injectQuery(() => ({
    queryKey: ['seguridad'],
    queryFn: () => lastValueFrom(this.api.seguridad()),
  }));
  protected readonly alta = signal<AltaTotp | null>(null);
  protected readonly codigos = signal<string[] | null>(null);
  /** El rp_id es el dominio de la app: en una preview de Vercel, el navegador no dejaría crear una passkey de Gastos. */
  protected puedeAnadir() {
    return this.passkeys.disponible() && this.social.disponible();
  }

  private readonly modelo = signal({ codigo: '' });
  protected readonly f = form(
    this.modelo,
    (r) => required(r.codigo, { message: 'Escribe el código' }),
    {
      submission: {
        action: async (f) => {
          try {
            const { codigos } = await lastValueFrom(this.api.confirmarTotp(this.modelo()));
            this.alta.set(null);
            this.codigos.set(codigos);
            await this.refrescar();
          } catch (e) {
            return erroresDelServidor(e, f);
          }
          return null;
        },
      },
    },
  );

  protected async empezar() {
    this.alta.set(await lastValueFrom(this.api.empezarTotp()));
  }

  protected async desactivar() {
    const seguro = await this.confirmaciones.preguntar(
      '¿Desactivar la verificación en dos pasos?',
      'Con tu contraseña bastará para entrar. Tus códigos de recuperación dejarán de valer.',
      'Desactivar',
    );
    if (!seguro) return;
    await lastValueFrom(this.api.desactivarTotp());
    this.avisos.exito('Verificación en dos pasos desactivada');
    await this.refrescar();
  }

  protected async anadirPasskey() {
    try {
      const opciones = await lastValueFrom(this.api.retoPasskey());
      const respuesta = await this.passkeys.crear(opciones);
      await lastValueFrom(this.api.registrarPasskey(respuesta));
      this.avisos.exito('Passkey añadida');
      await this.refrescar();
    } catch (e) {
      if (!esCancelacion(e)) this.avisos.error('No se ha podido añadir la passkey.');
    }
  }

  protected async borrar(p: PasskeyRegistrada) {
    const seguro = await this.confirmaciones.preguntar(
      `¿Quitar «${p.nombre}»?`,
      'Ya no podrás entrar con ella. (En el dispositivo seguirá guardada: bórrala también allí.)',
      'Quitar',
    );
    if (!seguro) return;
    await lastValueFrom(this.api.quitarPasskey(p.id));
    this.avisos.exito(`«${p.nombre}» quitada`);
    await this.refrescar();
  }

  private refrescar() {
    return this.queryClient.invalidateQueries({ queryKey: ['seguridad'] });
  }
}
```

```html
<!-- frontend/src/app/features/cuenta/pages/seguridad/seguridad.html -->
<h1 class="mb-1 text-2xl font-medium">Seguridad</h1>
<p class="mb-6 text-sm text-texto-suave">La verificación en dos pasos y tus passkeys.</p>

<h2 class="mb-2 text-lg font-medium">Verificación en dos pasos</h2>
@if (codigos(); as lista) {
  <div role="status" class="mb-6 rounded-lg border p-4">
    <p class="mb-2 font-medium">
      Verificación en dos pasos activada. Guarda estos códigos de recuperación:
    </p>
    <p class="mb-2 text-sm">
      Cada uno vale una vez, si no tienes el móvil. No se volverán a enseñar.
    </p>
    <ul class="mb-4 grid grid-cols-2 gap-1 font-mono" aria-label="Códigos de recuperación">
      @for (c of lista; track c) {
        <li>{{ c }}</li>
      }
    </ul>
    <button mat-flat-button (click)="codigos.set(null)">Ya los he guardado</button>
  </div>
} @else if (alta(); as a) {
  <div class="mb-6 max-w-sm">
    <p class="mb-2 text-sm">
      Escanea el código con tu app de autenticación (Google Authenticator, 1Password, Authy…) y
      escribe el código que te da.
    </p>
    <img
      [src]="a.qr"
      alt="Código QR para tu app de autenticación"
      width="200"
      height="200"
      class="mb-2"
    />
    <p class="mb-4 text-sm">
      ¿No puedes escanearlo? Escribe esta clave:
      <code data-testid="secreto">{{ a.secreto }}</code>
    </p>
    <form [formRoot]="f" class="flex flex-col gap-2">
      <mat-form-field>
        <mat-label>Código de 6 cifras</mat-label>
        <input matInput inputmode="numeric" autocomplete="one-time-code" [formField]="f.codigo" />
        @if (f.codigo().invalid()) {
          <mat-error>{{ f.codigo().errors()[0].message }}</mat-error>
        }
      </mat-form-field>
      <button mat-flat-button type="submit" [disabled]="f().submitting()">Activar</button>
    </form>
  </div>
} @else if (seguridad.data(); as s) {
  @if (s.mfa) {
    <p class="mb-2 flex items-center gap-2"><mat-icon>verified_user</mat-icon> Activada.</p>
    <p class="mb-2 text-sm">Te quedan {{ s.codigos_restantes }} códigos de recuperación.</p>
    <button mat-stroked-button class="mb-6" (click)="desactivar()">Desactivar</button>
  } @else {
    <p class="mb-2 text-sm">
      Además de tu contraseña, un código de tu móvil al entrar. Si alguien averigua tu contraseña,
      no le basta.
    </p>
    <button mat-flat-button class="mb-6" (click)="empezar()">Activar</button>
  }
}

<h2 class="mb-2 text-lg font-medium">Passkeys</h2>
<p class="mb-2 text-sm text-texto-suave">
  Entra con la huella, la cara o el PIN de tu dispositivo, sin contraseña. No se pueden usar en una
  web falsa.
</p>
@if (seguridad.data(); as s) {
  <ul class="mb-2 divide-y rounded-lg border">
    @for (p of s.passkeys; track p.id) {
      <li class="flex items-center gap-3 p-3">
        <mat-icon>passkey</mat-icon>
        <div class="flex-1">
          <span class="block font-medium">{{ p.nombre }}</span>
          <span class="block text-xs text-texto-suave">
            Creada el {{ p.creada | date: 'mediumDate'
            }}{{ p.sincronizada ? ' · sincronizada' : '' }}
          </span>
        </div>
        <button mat-stroked-button (click)="borrar(p)">Quitar</button>
      </li>
    } @empty {
      <li class="p-3 text-sm">Todavía no tienes ninguna.</li>
    }
  </ul>
}
@if (puedeAnadir()) {
  <button mat-flat-button (click)="anadirPasskey()">Añadir una passkey</button>
} @else {
  <p class="text-sm text-texto-suave">
    Las passkeys solo se pueden crear en {{ social.origen() }}.
  </p>
}
```

«Sesiones»: la lista, la actual marcada, cerrar una y «Cerrar las demás».

```typescript
// frontend/src/app/features/cuenta/pages/sesiones/sesiones.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { SesionActiva } from '../../../../core/api/tipos';
import { Avisos } from '../../../../core/http/avisos';
import { CuentaApi } from '../../services/cuenta-api';

/** Cómo se entró, en palabras (los factores de la sesión). */
const FACTORES: Record<string, string> = {
  contrasena: 'contraseña',
  proveedor: 'proveedor',
  totp: 'código',
  recuperacion: 'código de recuperación',
  passkey: 'passkey',
};

/**
 * Módulo 92: las sesiones abiertas (cada navegador donde se ha entrado, y las páginas donde se da acceso a otras
 * aplicaciones), con el dispositivo, la red aproximada y el último uso. Cerrar una la corta ya: su refresh no renueva y
 * su access se rechaza desde este momento.
 */
@Component({
  selector: 'app-sesiones',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  templateUrl: './sesiones.html',
})
export default class Sesiones {
  private readonly api = inject(CuentaApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);

  protected readonly sesiones = injectQuery(() => ({
    queryKey: ['sesiones'],
    queryFn: () => lastValueFrom(this.api.sesiones()),
  }));
  protected readonly hayOtras = computed(() => (this.sesiones.data() ?? []).some((s) => !s.actual));

  protected readonly cerrar = injectMutation(() => ({
    mutationFn: (s: SesionActiva) => lastValueFrom(this.api.cerrarSesion(s.sid)),
    onSuccess: (_: void, s: SesionActiva) => {
      this.avisos.exito(`Sesión de ${s.dispositivo} cerrada`);
      return this.queryClient.invalidateQueries({ queryKey: ['sesiones'] });
    },
  }));

  protected readonly cerrarLasDemas = injectMutation(() => ({
    mutationFn: () => lastValueFrom(this.api.cerrarLasDemas()),
    onSuccess: ({ cerradas }: { cerradas: number }) => {
      this.avisos.exito(cerradas === 1 ? 'Una sesión cerrada' : `${cerradas} sesiones cerradas`);
      return this.queryClient.invalidateQueries({ queryKey: ['sesiones'] });
    },
  }));

  protected factores(s: SesionActiva) {
    return s.factores.map((f) => FACTORES[f] ?? f).join(' + ');
  }
}
```

```html
<!-- frontend/src/app/features/cuenta/pages/sesiones/sesiones.html -->
<h1 class="mb-1 text-2xl font-medium">Sesiones</h1>
<p class="mb-4 text-sm text-texto-suave">
  Dónde está abierta tu cuenta. Si no reconoces alguna, ciérrala.
</p>
@if (sesiones.data(); as lista) {
  <ul class="mb-4 divide-y rounded-lg border">
    @for (s of lista; track s.sid) {
      <li class="flex items-center gap-3 p-3">
        <mat-icon>{{ s.canal === 'spa' ? 'devices' : 'apps' }}</mat-icon>
        <div class="flex-1">
          <span class="block font-medium">
            {{ s.dispositivo }}{{ s.canal === 'spa' ? '' : ' · dar acceso a aplicaciones' }}
            @if (s.actual) {
              <span class="text-sm text-texto-suave">(esta)</span>
            }
          </span>
          <span class="block text-xs text-texto-suave">
            Red {{ s.ip || 'desconocida' }} · con {{ factores(s) }} · último uso
            {{ s.ultimo_uso | date: 'short' }}
          </span>
        </div>
        @if (!s.actual) {
          <button mat-stroked-button (click)="cerrar.mutate(s)" [disabled]="cerrar.isPending()">
            Cerrar
          </button>
        }
      </li>
    }
  </ul>
  @if (hayOtras()) {
    <button mat-flat-button (click)="cerrarLasDemas.mutate()">Cerrar las demás sesiones</button>
  }
}
```

Las rutas, el menú, los tipos, y «Métodos de acceso», que ahora cuenta las *passkeys* para no dejar quitar el último proveedor si hay una:

```diff
diff --git a/frontend/src/app/app.routes.ts b/frontend/src/app/app.routes.ts
--- a/frontend/src/app/app.routes.ts
+++ b/frontend/src/app/app.routes.ts
@@ -10,4 +10,10 @@ export const routes: Routes = [
     loadComponent: () => import('./features/auth/pages/login/login'),
   },
+  // Módulo 92: el segundo paso (tras la contraseña o la vuelta de un proveedor, si la cuenta tiene MFA)
+  {
+    path: 'login/segundo-factor',
+    canMatch: [sinSesion],
+    loadComponent: () => import('./features/auth/pages/segundo-factor/segundo-factor'),
+  },
   // Crear la cuenta y recuperar la contraseña: se pide un enlace por email y, desde él, se elige la contraseña
   {
@@ -91,4 +97,13 @@ export const routes: Routes = [
       // Módulo 91: la contraseña y las cuentas de Google, GitHub o Apple con las que se entra
       { path: 'acceso', loadComponent: () => import('./features/cuenta/pages/acceso/acceso') },
+      // Módulo 92: verificación en dos pasos y passkeys; y dónde está abierta la cuenta
+      {
+        path: 'seguridad',
+        loadComponent: () => import('./features/cuenta/pages/seguridad/seguridad'),
+      },
+      {
+        path: 'sesiones',
+        loadComponent: () => import('./features/cuenta/pages/sesiones/sesiones'),
+      },
       // Backoffice (módulos 79 y 81): solo el personal; el código ni se descarga para los demás
       {
diff --git a/frontend/src/app/core/api/tipos.ts b/frontend/src/app/core/api/tipos.ts
--- a/frontend/src/app/core/api/tipos.ts
+++ b/frontend/src/app/core/api/tipos.ts
@@ -32,4 +32,9 @@ export type ProveedoresSociales = S['ProveedoresSociales']; // módulo 91
 export type Acceso = S['Acceso'];
 export type IdentidadVinculada = S['IdentidadVinculada'];
+export type Seguridad = S['Seguridad']; // módulo 92
+export type PasskeyRegistrada = S['PasskeyRegistrada'];
+export type SesionActiva = S['SesionActiva'];
+export type AltaTotp = S['AltaTotp'];
+export type FactoresReautenticacion = S['FactoresReautenticacion'];
 
 export type Rol = 'admin' | 'miembro' | 'lector';
@@ -73,2 +78,8 @@ export interface Problema {
   request_id: string | null;
 }
+
+/** Módulo 92: lo que contesta un inicio de sesión: la sesión, o que falta el segundo factor (y con qué darlo). */
+export interface RespuestaInicio {
+  access?: string;
+  segundo_factor?: string[];
+}
diff --git a/frontend/src/app/core/layout/shell/shell.html b/frontend/src/app/core/layout/shell/shell.html
--- a/frontend/src/app/core/layout/shell/shell.html
+++ b/frontend/src/app/core/layout/shell/shell.html
@@ -54,4 +54,6 @@
         >
         <a mat-menu-item routerLink="/acceso"><mat-icon>key</mat-icon> Métodos de acceso</a>
+        <a mat-menu-item routerLink="/seguridad"><mat-icon>shield_lock</mat-icon> Seguridad</a>
+        <a mat-menu-item routerLink="/sesiones"><mat-icon>devices</mat-icon> Sesiones</a>
         <a mat-menu-item routerLink="/aplicaciones"
           ><mat-icon>apps</mat-icon> Aplicaciones conectadas</a
diff --git a/frontend/src/app/features/cuenta/pages/acceso/acceso.html b/frontend/src/app/features/cuenta/pages/acceso/acceso.html
--- a/frontend/src/app/features/cuenta/pages/acceso/acceso.html
+++ b/frontend/src/app/features/cuenta/pages/acceso/acceso.html
@@ -64,5 +64,6 @@
   @if (esElUltimo()) {
     <p id="ultimo" class="mt-2 text-sm text-texto-suave">
-      Es tu única forma de entrar: establece una contraseña o vincula otra cuenta antes de quitarla.
+      Es tu única forma de entrar: establece una contraseña, añade una passkey o vincula otra cuenta
+      antes de quitarla.
     </p>
   }
diff --git a/frontend/src/app/features/cuenta/pages/acceso/acceso.ts b/frontend/src/app/features/cuenta/pages/acceso/acceso.ts
--- a/frontend/src/app/features/cuenta/pages/acceso/acceso.ts
+++ b/frontend/src/app/features/cuenta/pages/acceso/acceso.ts
@@ -63,5 +63,5 @@ export default class Acceso implements OnInit {
   protected readonly esElUltimo = computed(() => {
     const a = this.acceso.data();
-    return !!a && !a.contrasena && a.identidades.length === 1;
+    return !!a && !a.contrasena && a.identidades.length === 1 && a.passkeys === 0; // (las passkeys: módulo 92)
   });
 
```

### 19.7 Los tests de Vitest

Doce nuevos (58 en total). El del *interceptor* comprueba lo esencial del *step-up*: la petición se repite **con el mismo *token***, y si la persona cancela, el 401 llega a quien llamó **sin** intentar un *refresh*.

Los tests usan los *interceptors* de verdad, así que el nuevo se añade también a `proveedoresDeTest()`, en el mismo orden que en `app.config.ts` (sin él, el 401 del *step-up* llegaría al test sin que nadie abriera el diálogo):

```diff
diff --git a/frontend/src/app/testing/proveedores.ts b/frontend/src/app/testing/proveedores.ts
--- a/frontend/src/app/testing/proveedores.ts
+++ b/frontend/src/app/testing/proveedores.ts
@@ -7,4 +7,5 @@ import { provideTanStackQuery, QueryClient } from '@tanstack/angular-query-exper
 
 import { authInterceptor } from '../core/auth/auth.interceptor';
+import { reautenticacionInterceptor } from '../core/auth/reautenticacion';
 import { erroresInterceptor } from '../core/http/errores';
 
@@ -18,5 +19,7 @@ export function proveedoresDeTest(
     { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
     provideRouter([]),
-    provideHttpClient(withInterceptors([erroresInterceptor, authInterceptor])),
+    provideHttpClient(
+      withInterceptors([erroresInterceptor, authInterceptor, reautenticacionInterceptor]),
+    ),
     provideHttpClientTesting(),
     provideTanStackQuery(queryClient),
```

```typescript
// frontend/src/app/core/auth/reautenticacion.spec.ts
import { HttpClient } from '@angular/common/http';
import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { proveedoresDeTest } from '../../testing/proveedores';
import { ErrorApi } from '../http/errores';
import { AuthStore } from './auth-store';
import { Reautenticacion } from './reautenticacion';

/** El reto del RFC 9470 como lo manda Django (módulo 92), sin la error_description. */
const STEP_UP = {
  status: 401,
  statusText: 'Unauthorized',
  headers: {
    'WWW-Authenticate':
      'Bearer realm="api", error="insufficient_user_authentication", max_age="300"',
  },
};

/** Módulo 92: el step-up. Confirmar y repetir la petición; nunca confundirlo con un access caducado. */
describe('reautenticacionInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let confirmar: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    confirmar = vi.fn();
    TestBed.configureTestingModule({
      providers: [...proveedoresDeTest(), { provide: Reautenticacion, useValue: { confirmar } }],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthStore).login('a@b.c', 'x').subscribe();
    ctrl.expectOne('/api/v1/auth/login/').flush({ access: 'token' });
    ctrl.expectOne('/api/v1/auth/me/').flush({ id: 1, email: 'a@b.c', es_personal: false });
  });

  afterEach(() => ctrl.verify());

  const vuelta = () => new Promise((r) => setTimeout(r));

  it('pide confirmar y repite la misma petición, con el mismo token', async () => {
    confirmar.mockResolvedValue(true);
    let respuesta: unknown;
    http.post('/api/v1/auth/seguridad/totp/', null).subscribe((r) => (respuesta = r));
    ctrl
      .expectOne('/api/v1/auth/seguridad/totp/')
      .flush({ type: 'reautenticacion_requerida' }, STEP_UP);
    await vuelta();
    expect(confirmar).toHaveBeenCalledOnce();
    const repetida = ctrl.expectOne('/api/v1/auth/seguridad/totp/');
    expect(repetida.request.headers.get('Authorization')).toBe('Bearer token'); // la sesión, ya "reciente"
    repetida.flush({ secreto: 'ABC' });
    expect(respuesta).toEqual({ secreto: 'ABC' });
  });

  it('si no confirma, el 401 llega a quien llamó y NO se intenta un refresh', async () => {
    confirmar.mockResolvedValue(false);
    let error: unknown;
    http.delete('/api/v1/hogares/3/').subscribe({ error: (e) => (error = e) });
    ctrl
      .expectOne('/api/v1/hogares/3/')
      .flush({ type: 'reautenticacion_requerida', title: 'Confirma' }, STEP_UP);
    await vuelta();
    ctrl.expectNone('/api/v1/auth/refresh/'); // no es un access caducado
    expect(error).toBeInstanceOf(ErrorApi);
    expect((error as ErrorApi).tipo).toBe('reautenticacion_requerida');
  });

  it('un 401 normal sigue siendo un access caducado: refresh, no confirmar', () => {
    http.get('/api/v1/a/').subscribe();
    ctrl.expectOne('/api/v1/a/').flush({}, { status: 401, statusText: 'Unauthorized' });
    ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'nuevo' });
    ctrl.expectOne('/api/v1/a/').flush({});
    expect(confirmar).not.toHaveBeenCalled();
  });
});
```

El segundo paso, con los tres factores (la *passkey*, con un `Passkeys` falso que devuelve una respuesta fija) y el pendiente caducado:

```typescript
// frontend/src/app/features/auth/pages/segundo-factor/segundo-factor.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { Passkeys } from '../../../../core/auth/passkeys';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import SegundoFactor from './segundo-factor';

/** Módulo 92: el segundo paso del login. */
describe('Segundo factor', () => {
  let ctrl: HttpTestingController;
  let navegar: ReturnType<typeof vi.spyOn>;
  let firmar: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    firmar = vi.fn().mockResolvedValue({ id: 'cred', type: 'public-key' });
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: Passkeys, useValue: { disponible: () => true, firmar } },
      ],
    });
    ctrl = TestBed.inject(HttpTestingController);
    navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
  });

  afterEach(() => ctrl.verify());

  const vuelta = () => new Promise((r) => setTimeout(r));

  async function peticion(url: string, metodo = 'GET') {
    for (let i = 0; i < 50; i++) {
      const [r] = ctrl.match((p) => p.url === url && p.method === metodo);
      if (r) return r;
      await vuelta();
    }
    throw new Error(`No ha pedido ${metodo} ${url}`);
  }

  async function pintar(factores: string[], volver?: string) {
    const fixture = TestBed.createComponent(SegundoFactor);
    if (volver) fixture.componentRef.setInput('volver', volver);
    (await peticion('/api/v1/auth/mfa/')).flush({ factores });
    await fixture.whenStable();
    return fixture;
  }

  const boton = (f: ComponentFixture<SegundoFactor>, texto: string) =>
    [...(f.nativeElement as HTMLElement).querySelectorAll('button')].find((b) =>
      b.textContent?.includes(texto),
    );

  async function escribirYEnviar(f: ComponentFixture<SegundoFactor>, codigo: string) {
    const input = (f.nativeElement as HTMLElement).querySelector('input')!;
    input.value = codigo;
    input.dispatchEvent(new Event('input'));
    boton(f, 'Verificar')!.click();
  }

  it('con el código de la app entra y vuelve adonde iba', async () => {
    const f = await pintar(['totp', 'recuperacion'], '/hogares/3');
    await escribirYEnviar(f, '123456');
    const enviado = await peticion('/api/v1/auth/mfa/', 'POST');
    expect(enviado.request.body).toEqual({ factor: 'totp', codigo: '123456' });
    enviado.flush({ access: 'token' });
    (await peticion('/api/v1/auth/me/')).flush({
      id: 1,
      email: 'ana@example.com',
      es_personal: false,
    });
    await vi.waitFor(() => expect(navegar).toHaveBeenCalledWith('/hogares/3'));
  });

  it('con un código de recuperación', async () => {
    const f = await pintar(['totp', 'recuperacion']);
    boton(f, 'código de recuperación')!.click();
    await f.whenStable();
    await escribirYEnviar(f, 'ABCD-EFGH-JKMN-PQRS');
    const enviado = await peticion('/api/v1/auth/mfa/', 'POST');
    expect(enviado.request.body).toEqual({ factor: 'recuperacion', codigo: 'ABCD-EFGH-JKMN-PQRS' });
    enviado.flush({ access: 'token' });
    (await peticion('/api/v1/auth/me/')).flush({
      id: 1,
      email: 'ana@example.com',
      es_personal: false,
    });
  });

  it('con una passkey: el reto de SU cuenta, firmado', async () => {
    const f = await pintar(['totp', 'passkey', 'recuperacion']);
    boton(f, 'Usar una passkey')!.click();
    (await peticion('/api/v1/auth/mfa/reto/', 'POST')).flush({
      challenge: 'reto',
      allowCredentials: [],
    });
    await vi.waitFor(() =>
      expect(firmar).toHaveBeenCalledWith({ challenge: 'reto', allowCredentials: [] }),
    );
    const enviado = await peticion('/api/v1/auth/mfa/', 'POST');
    expect(enviado.request.body).toEqual({
      factor: 'passkey',
      respuesta: { id: 'cred', type: 'public-key' },
    });
    enviado.flush({ access: 'token' });
    (await peticion('/api/v1/auth/me/')).flush({
      id: 1,
      email: 'ana@example.com',
      es_personal: false,
    });
    await vi.waitFor(() => expect(navegar).toHaveBeenCalledWith('/hogares'));
  });

  it('sin el primer paso (caducado o de otro navegador), vuelta a entrar', async () => {
    const fixture = TestBed.createComponent(SegundoFactor);
    (await peticion('/api/v1/auth/mfa/')).flush(
      { type: 'login_pendiente_no_valido', title: 'El inicio de sesión ha caducado.' },
      { status: 401, statusText: 'Unauthorized' },
    );
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toContain('El inicio de sesión ha caducado.');
  });
});
```

Y el *login* (ir al segundo paso conservando `volver`; entrar con una *passkey*; el rearme del autorrelleno, con temporizadores falsos) y «Seguridad» (activar; añadir una *passkey*). Elegir la *passkey* en el desplegable del autorrelleno necesita un navegador de verdad: eso lo prueba el E2E (§21).

```diff
diff --git a/frontend/src/app/features/auth/pages/login/login.spec.ts b/frontend/src/app/features/auth/pages/login/login.spec.ts
--- a/frontend/src/app/features/auth/pages/login/login.spec.ts
+++ b/frontend/src/app/features/auth/pages/login/login.spec.ts
@@ -1,6 +1,8 @@
 import { HttpTestingController } from '@angular/common/http/testing';
 import { TestBed } from '@angular/core/testing';
+import { Router } from '@angular/router';
 
 import { ProveedoresSociales } from '../../../../core/api/tipos';
+import { Passkeys } from '../../../../core/auth/passkeys';
 import { Navegador } from '../../../../core/auth/social';
 import { proveedoresDeTest } from '../../../../testing/proveedores';
@@ -71,2 +73,118 @@ describe('Login con proveedores', () => {
   });
 });
+
+/** Módulo 92: con MFA, la contraseña lleva al segundo paso (no a la app). */
+describe('Login con verificación en dos pasos', () => {
+  it('va al segundo paso, llevando adónde volver', async () => {
+    TestBed.configureTestingModule({
+      providers: [
+        ...proveedoresDeTest(),
+        { provide: Navegador, useValue: { origen: () => 'https://gastos.example', ir: vi.fn() } },
+      ],
+    });
+    const ctrl = TestBed.inject(HttpTestingController);
+    const navegar = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
+    const fixture = TestBed.createComponent(Login);
+    fixture.componentRef.setInput('volver', '/hogares/3');
+    ctrl.expectOne('/api/v1/auth/social/').flush(PROVEEDORES);
+    await fixture.whenStable();
+    const pagina = fixture.nativeElement as HTMLElement;
+    for (const [etiqueta, valor] of [
+      ['email', 'ana@example.com'],
+      ['password', 'una-clave-larga'],
+    ]) {
+      const input = pagina.querySelector<HTMLInputElement>(`input[type=${etiqueta}]`)!;
+      input.value = valor;
+      input.dispatchEvent(new Event('input'));
+    }
+    pagina.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
+    ctrl.expectOne('/api/v1/auth/login/').flush({ segundo_factor: ['totp', 'recuperacion'] });
+    await vi.waitFor(() =>
+      expect(navegar).toHaveBeenCalledWith(['/login/segundo-factor'], {
+        queryParams: { volver: '/hogares/3' },
+      }),
+    );
+    ctrl.verify(); // sin /auth/me/: todavía no hay sesión
+  });
+});
+
+/**
+ * Módulo 92: entrar con una passkey, con el botón y con el autorrelleno (y su rearme). Al E2E
+ * (mfa.spec.ts) solo le queda elegirla en el desplegable del navegador (el autenticador virtual).
+ */
+describe('Login con passkey', () => {
+  it('pide el reto, lo firma el autenticador y entra sin contraseña', async () => {
+    const firmar = vi.fn().mockResolvedValue({ id: 'cred', type: 'public-key' });
+    TestBed.configureTestingModule({
+      providers: [
+        ...proveedoresDeTest(),
+        { provide: Navegador, useValue: { origen: () => 'https://gastos.example', ir: vi.fn() } },
+        {
+          provide: Passkeys,
+          useValue: { disponible: () => true, autorrelleno: async () => false, firmar },
+        },
+      ],
+    });
+    const ctrl = TestBed.inject(HttpTestingController);
+    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
+    const fixture = TestBed.createComponent(Login);
+    ctrl.expectOne('/api/v1/auth/social/').flush(PROVEEDORES);
+    await fixture.whenStable();
+    const boton = [...(fixture.nativeElement as HTMLElement).querySelectorAll('button')].find(
+      (b) => b.textContent?.trim() === 'Entrar con una passkey',
+    )!;
+    boton.click();
+    ctrl.expectOne('/api/v1/auth/passkey/reto/').flush({ challenge: 'reto', allowCredentials: [] });
+    await vi.waitFor(() =>
+      expect(firmar).toHaveBeenCalledWith(
+        { challenge: 'reto', allowCredentials: [] },
+        { condicional: false },
+      ),
+    );
+    const entrada = await vi.waitFor(() => ctrl.expectOne('/api/v1/auth/passkey/'));
+    expect(entrada.request.body).toEqual({ respuesta: { id: 'cred', type: 'public-key' } });
+    entrada.flush({ access: 'token' });
+    await vi.waitFor(() =>
+      ctrl.expectOne('/api/v1/auth/me/').flush({ id: 1, email: 'a@b.c', es_personal: false }),
+    );
+    await vi.waitFor(() => expect(navegar).toHaveBeenCalledWith('/hogares'));
+    ctrl.verify();
+  });
+
+  it('el autorrelleno se rearma con un reto nuevo antes de que caduque el del servidor (5 min)', async () => {
+    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
+    // como el navegador: la espera condicional no termina hasta que se aborta (o la persona elige)
+    const firmar = vi.fn(
+      (_reto: unknown, { signal }: { signal?: AbortSignal }) =>
+        new Promise((_ok, falla) =>
+          signal?.addEventListener('abort', () => falla(new DOMException('', 'AbortError'))),
+        ),
+    );
+    TestBed.configureTestingModule({
+      providers: [
+        ...proveedoresDeTest(),
+        { provide: Navegador, useValue: { origen: () => 'https://gastos.example', ir: vi.fn() } },
+        {
+          provide: Passkeys,
+          useValue: { disponible: () => true, autorrelleno: async () => true, firmar },
+        },
+      ],
+    });
+    const ctrl = TestBed.inject(HttpTestingController);
+    const fixture = TestBed.createComponent(Login);
+    ctrl.expectOne('/api/v1/auth/social/').flush(PROVEEDORES);
+    await fixture.whenStable();
+    ctrl.expectOne('/api/v1/auth/passkey/reto/').flush({ challenge: 'reto-1' });
+    await vi.waitFor(() => expect(firmar).toHaveBeenCalledTimes(1));
+
+    await vi.advanceTimersByTimeAsync(4 * 60_000);
+    ctrl.expectOne('/api/v1/auth/passkey/reto/').flush({ challenge: 'reto-2' });
+    await vi.waitFor(() => expect(firmar).toHaveBeenCalledTimes(2));
+    expect(firmar.mock.calls[1][0]).toEqual({ challenge: 'reto-2' });
+
+    fixture.destroy(); // al salir, se aborta y ya no se rearma
+    await vi.advanceTimersByTimeAsync(4 * 60_000);
+    ctrl.verify();
+    vi.useRealTimers();
+  });
+});
```

```typescript
// frontend/src/app/features/cuenta/pages/seguridad/seguridad.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { Seguridad as DatosSeguridad } from '../../../../core/api/tipos';
import { Passkeys } from '../../../../core/auth/passkeys';
import { Navegador } from '../../../../core/auth/social';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import Seguridad from './seguridad';

const SIN_NADA: DatosSeguridad = { mfa: false, codigos_restantes: 0, passkeys: [] };

/** Módulo 92: activar la verificación en dos pasos y añadir una passkey. */
describe('Seguridad', () => {
  let ctrl: HttpTestingController;
  let crear: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    crear = vi.fn().mockResolvedValue({ id: 'cred', type: 'public-key' });
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: Navegador, useValue: { origen: () => 'https://gastos.example', ir: vi.fn() } },
        { provide: Passkeys, useValue: { disponible: () => true, crear } },
      ],
    });
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  const vuelta = () => new Promise((r) => setTimeout(r));

  async function peticion(url: string, metodo = 'GET') {
    for (let i = 0; i < 50; i++) {
      const [r] = ctrl.match((p) => p.url === url && p.method === metodo);
      if (r) return r;
      await vuelta();
    }
    throw new Error(`No ha pedido ${metodo} ${url}`);
  }

  async function hasta(fixture: ComponentFixture<Seguridad>, texto: string) {
    await vi.waitFor(async () => {
      await fixture.whenStable();
      expect(fixture.nativeElement.textContent).toContain(texto);
    });
  }

  async function pintar(datos: DatosSeguridad) {
    const fixture = TestBed.createComponent(Seguridad);
    (await peticion('/api/v1/auth/social/')).flush({
      origen: 'https://gastos.example',
      proveedores: [],
    });
    (await peticion('/api/v1/auth/seguridad/')).flush(datos);
    await hasta(fixture, datos.mfa ? 'Desactivar' : 'Además de tu contraseña'); // (con los datos ya pintados)
    return fixture;
  }

  const boton = (f: ComponentFixture<Seguridad>, texto: string) =>
    [...(f.nativeElement as HTMLElement).querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === texto,
    )!;

  it('activar: el QR y la clave, el primer código y los códigos de recuperación una vez', async () => {
    const f = await pintar(SIN_NADA);
    boton(f, 'Activar').click();
    (await peticion('/api/v1/auth/seguridad/totp/', 'POST')).flush({
      secreto: 'JBSWY3DPEHPK3PXP',
      uri: 'otpauth://totp/Gastos:ana?secret=JBSWY3DPEHPK3PXP',
      qr: 'data:image/svg+xml;base64,PHN2Zy8+',
    });
    await hasta(f, 'JBSWY3DPEHPK3PXP');
    const pagina = f.nativeElement as HTMLElement;
    expect(pagina.querySelector('img')?.getAttribute('src')).toBe(
      'data:image/svg+xml;base64,PHN2Zy8+',
    );
    const input = pagina.querySelector('input')!;
    input.value = '123456';
    input.dispatchEvent(new Event('input'));
    boton(f, 'Activar').click();
    const confirmar = await peticion('/api/v1/auth/seguridad/totp/confirmar/', 'POST');
    expect(confirmar.request.body).toEqual({ codigo: '123456' });
    confirmar.flush({ codigos: ['AAAA-BBBB-CCCC-DDDD', 'EEEE-FFFF-GGGG-HHHH'] });
    (await peticion('/api/v1/auth/seguridad/')).flush({
      ...SIN_NADA,
      mfa: true,
      codigos_restantes: 2,
    });
    await hasta(f, 'AAAA-BBBB-CCCC-DDDD');
    boton(f, 'Ya los he guardado').click();
    await hasta(f, 'Te quedan 2 códigos de recuperación.');
    expect(pagina.textContent).not.toContain('AAAA-BBBB-CCCC-DDDD'); // no se vuelven a enseñar
  });

  it('añadir una passkey: el reto del backend, el autenticador y la respuesta', async () => {
    const f = await pintar(SIN_NADA);
    boton(f, 'Añadir una passkey').click();
    (await peticion('/api/v1/auth/seguridad/passkeys/reto/', 'POST')).flush({ challenge: 'reto' });
    await vi.waitFor(() => expect(crear).toHaveBeenCalledWith({ challenge: 'reto' }));
    const alta = await peticion('/api/v1/auth/seguridad/passkeys/', 'POST');
    expect(alta.request.body).toEqual({ respuesta: { id: 'cred', type: 'public-key' } });
    alta.flush({ id: 1 }, { status: 201, statusText: 'Created' });
    (await peticion('/api/v1/auth/seguridad/')).flush(SIN_NADA);
  });
});
```

---

## 20. Los tests y la contraprueba

149 tests nuevos de *backend* (883 en total). Por capas, como siempre: el dominio sin nada, la aplicación con *fakes*, los *adapters* contra la base de datos real y con un **autenticador WebAuthn en *software***, la API de punta a punta, y los *contract tests* que comprueban que los *fakes* se portan como los *adapters*.

Son muchos archivos seguidos. Este es el mapa: qué demuestra cada capa y el test que mejor lo enseña.

| Capa | Archivo | Qué demuestra | El test que hay que leer |
|---|---|---|---|
| Dominio (§20.1) | `test_segundo_factor.py` | un código vale una vez, el bloqueo progresivo y el techo de fallos | `test_el_techo_bloquea_hasta_recuperar_la_cuenta_y_avisa` |
| Aplicación, con *fakes* (§20.2) | `test_completar_segundo_factor_use_case.py` | los intentos por *login* pendiente, el bloqueo por cuenta y el *fail closed* | `test_si_el_fallo_no_se_puede_guardar_cuenta_como_bloqueo` |
| *Adapters* (§20.3) | `test_webauthn_duo.py`, con `autenticador_falso.py` | origen, `rp_id`, reto, firma, UV y contador, cada uno con su test negativo | `test_un_contador_que_no_avanza_es_un_clon` |
| API (§20.4) | `test_mfa_api.py` | el *step-up*, las sesiones y la reutilización del *refresh* | `test_un_refresh_reutilizado_cierra_la_sesion` y `test_dos_pestanas_a_la_vez_no_son_una_reutilizacion` |
| Las puertas (§20.4) | `test_puertas.py` | ninguna puerta abre una sesión con un solo factor | `test_ninguna_puerta_abre_una_sesion_sin_el_segundo_factor` |
| *Contract tests* (§20.5) | `test_command_repositories.py` | el *fake* y el *adapter* se portan igual | `test_sesiones` |

Si vas justo de tiempo, lee esos siete y la contraprueba (§20.6), que quita cada defensa y comprueba que su test falla; el resto son variantes.

### 20.1 El dominio

```python
# backend/usuarios/tests/domain/vo/test_autenticacion.py
"""Cómo se autenticó una sesión: amr, acr y el momento (módulo 92), sin base de datos."""

from datetime import UTC, datetime, timedelta

import pytest

from usuarios.domain.enums.factor import Factor
from usuarios.domain.vo.autenticacion import Autenticacion

AHORA = datetime(2026, 10, 23, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("factores", "sincronizada", "amr", "acr"),
    [
        ({Factor.CONTRASENA}, False, ["pwd"], "urn:gastos:acr:1fa"),
        ({Factor.PROVEEDOR}, False, ["fed"], "urn:gastos:acr:1fa"),
        ({Factor.CONTRASENA, Factor.TOTP}, False, ["mfa", "otp", "pwd"], "urn:gastos:acr:mfa"),
        ({Factor.PROVEEDOR, Factor.RECUPERACION}, False, ["fed", "mfa", "otp"], "urn:gastos:acr:mfa"),
        ({Factor.PASSKEY}, False, ["hwk", "mfa", "user"], "urn:gastos:acr:mfa"),  # en un gesto, dos factores
        ({Factor.PASSKEY}, True, ["mfa", "swk", "user"], "urn:gastos:acr:mfa"),  # la clave viaja por la nube
        # Contraseña + proveedor: dos veces "una contraseña" (y el MFA del proveedor no cuenta). No son dos factores
        ({Factor.CONTRASENA, Factor.PROVEEDOR}, False, ["fed", "pwd"], "urn:gastos:acr:1fa"),
        ({Factor.PROVEEDOR, Factor.CONTRASENA, Factor.TOTP}, False, ["fed", "mfa", "otp", "pwd"], "urn:gastos:acr:mfa"),
    ],
)
def test_amr_y_acr_dicen_como_se_autentico(factores, sincronizada, amr, acr):
    autenticacion = Autenticacion(frozenset(factores), AHORA, sincronizada)
    assert (autenticacion.amr(), autenticacion.acr()) == (amr, acr)


def test_el_segundo_factor_y_el_step_up_renuevan_el_momento():
    primero = Autenticacion(frozenset({Factor.CONTRASENA}), AHORA - timedelta(hours=1))
    assert not primero.reciente(AHORA, 300)
    segundo = primero.con(Factor.TOTP, AHORA)
    assert segundo.reciente(AHORA, 300) and segundo.factores == {Factor.CONTRASENA, Factor.TOTP}
```

```python
# backend/usuarios/tests/domain/services/test_factores.py
"""Cuándo hace falta el segundo factor (módulo 92), sin base de datos."""

import pytest

from usuarios.domain.enums.factor import Factor
from usuarios.domain.services.factores import exige_segundo_factor


@pytest.mark.parametrize(
    ("primero", "mfa", "exige"),
    [
        (Factor.CONTRASENA, True, True),
        (Factor.PROVEEDOR, True, True),  # el MFA del proveedor no cuenta (política de Gastos)
        (Factor.PASSKEY, True, False),  # una passkey ya son dos
        (Factor.CONTRASENA, False, False),
    ],
)
def test_cuando_hace_falta_el_segundo_factor(primero, mfa, exige):
    assert exige_segundo_factor(primero, mfa_activo=mfa) is exige
```

```python
# backend/usuarios/tests/domain/bo/test_segundo_factor.py
"""Las reglas del segundo factor de una cuenta (módulo 92), sin base de datos."""

from datetime import UTC, datetime, timedelta

import pytest

from usuarios.domain.bo.segundo_factor import SegundoFactor
from usuarios.domain.enums.aviso_de_fallos import AvisoDeFallos
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.mfa_no_activo_exception import MfaNoActivoException
from usuarios.domain.exceptions.mfa_ya_activo_exception import MfaYaActivoException
from usuarios.domain.exceptions.segundo_factor_bloqueado_exception import SegundoFactorBloqueadoException
from usuarios.domain.exceptions.segundo_factor_bloqueado_hasta_recuperar_exception import (
    SegundoFactorBloqueadoHastaRecuperarException,
)
from usuarios.domain.services.bloqueo_progresivo import TECHO_DE_FALLOS, espera_tras

AHORA = datetime(2026, 10, 23, 10, 0, tzinfo=UTC)


def test_un_codigo_vale_una_vez_y_ninguno_anterior():
    segundo = SegundoFactor(1, "SECRETO", activo=True)
    segundo.aceptar(1000)
    for repetido_o_anterior in (1000, 999):
        with pytest.raises(CodigoNoValidoException):
            segundo.aceptar(repetido_o_anterior)
    segundo.aceptar(1001)  # el siguiente, sí


def test_activar_y_desactivar():
    segundo = SegundoFactor(1)
    segundo.empezar("SECRETO")
    segundo.confirmar(1000)
    assert segundo.activo
    with pytest.raises(MfaYaActivoException):
        segundo.empezar("OTRO")  # con el MFA activo, un secreto nuevo no: antes, desactivarlo (step-up)
    segundo.desactivar()
    assert (segundo.activo, segundo.secreto, segundo.ultimo_paso) == (False, None, None)
    with pytest.raises(MfaNoActivoException):
        segundo.desactivar()


def test_bloqueo_progresivo():
    assert [espera_tras(n) for n in (4, 5, 10, 15, 20, 50)] == [
        timedelta(0), timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=4), timedelta(minutes=8),
        timedelta(hours=1),  # el techo
    ]  # fmt: skip
    segundo = SegundoFactor(1)
    for _ in range(4):
        segundo.anotar_fallo(AHORA)
    segundo.exigir_desbloqueado(AHORA)  # 4 fallos: aún nada
    segundo.anotar_fallo(AHORA)
    with pytest.raises(SegundoFactorBloqueadoException) as error:
        segundo.exigir_desbloqueado(AHORA + timedelta(seconds=30))
    assert error.value.contexto == {"segundos": 31}
    segundo.exigir_desbloqueado(AHORA + timedelta(minutes=1))
    segundo.anotar_acierto()
    assert (segundo.fallos, segundo.bloqueado_hasta) == (0, None)


def test_el_techo_bloquea_hasta_recuperar_la_cuenta_y_avisa():
    """NIST SP 800-63B-4: como mucho 100 fallos seguidos. Antes del techo, avisos: a los 5 (alguien tiene la
    contraseña) y al llegar (bloqueado). Después, ni esperando: solo recuperando la cuenta."""
    segundo = SegundoFactor(1)
    avisos = [segundo.anotar_fallo(AHORA) for _ in range(TECHO_DE_FALLOS)]
    assert avisos[4] is AvisoDeFallos.INTENTOS and avisos[-1] is AvisoDeFallos.BLOQUEO
    assert [a for a in avisos if a is not None] == [AvisoDeFallos.INTENTOS, AvisoDeFallos.BLOQUEO]
    for despues in (timedelta(hours=1), timedelta(days=365)):
        with pytest.raises(SegundoFactorBloqueadoHastaRecuperarException) as error:
            segundo.exigir_desbloqueado(AHORA + despues)
        assert "segundos" not in error.value.contexto  # sin Retry-After: esperar no sirve
    segundo.desbloquear()
    segundo.exigir_desbloqueado(AHORA)
    assert (segundo.fallos, segundo.bloqueado_hasta) == (0, None)
```

En `test_bloqueo_progresivo` (el de `SegundoFactor`), 31 y no 30: el bloqueo es de un minuto y han pasado 30 segundos, pero `exigir_desbloqueado` redondea la espera hacia arriba (`int(…) + 1`), para que quien obedece el `Retry-After` no vuelva un segundo antes de tiempo.

```python
# backend/usuarios/tests/domain/services/test_bloqueo_progresivo.py
"""La espera tras los fallos del segundo factor (módulo 92), sin base de datos."""

from datetime import timedelta

from usuarios.domain.services.bloqueo_progresivo import ESPERA_MAXIMA, espera_tras


def test_espera_tras_no_desborda_con_ningun_numero_de_fallos():
    """Test de propiedad: para CUALQUIER número de fallos, espera_tras no lanza, nunca pasa del máximo y nunca baja
    al fallar más. Exhaustivo hasta 100 000 (mucho más de lo que deja el techo) y con números absurdos después."""
    anterior = timedelta(0)
    for n in [*range(100_000), *(10**k for k in range(5, 19)), 2**63 - 1]:
        espera = espera_tras(n)
        assert timedelta(0) <= espera <= ESPERA_MAXIMA and espera >= anterior, n
        anterior = espera
```

```python
# backend/usuarios/tests/domain/services/test_renovacion.py
"""Un refresh que no es el vigente (módulo 92), sin base de datos."""

from datetime import timedelta

from usuarios.domain.enums.estado_renovacion import EstadoRenovacion
from usuarios.domain.services.renovacion import clasificar_refresh


def test_un_refresh_que_no_es_el_vigente():
    reciente, tarde = timedelta(seconds=3), timedelta(minutes=5)
    assert clasificar_refresh(presentado="a", anterior="a", desde_la_rotacion=reciente) is EstadoRenovacion.CONCURRENTE
    assert clasificar_refresh(presentado="a", anterior="a", desde_la_rotacion=tarde) is EstadoRenovacion.REUTILIZADA
    assert clasificar_refresh(presentado="z", anterior="a", desde_la_rotacion=reciente) is EstadoRenovacion.REUTILIZADA
    assert clasificar_refresh(presentado="", anterior="", desde_la_rotacion=reciente) is EstadoRenovacion.REUTILIZADA
```

```python
# backend/usuarios/tests/domain/vo/test_metodos_de_acceso.py
"""Las formas de entrar de una cuenta (módulo 92), sin base de datos."""

import pytest

from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoMetodoDeAccesoException
from usuarios.domain.vo.metodos_de_acceso import MetodosDeAcceso


def test_una_passkey_tambien_es_una_forma_de_entrar():
    solo_google_y_passkey = MetodosDeAcceso(contrasena=False, proveedores=frozenset({Proveedor.GOOGLE}), passkeys=1)
    solo_google_y_passkey.sin(Proveedor.GOOGLE)  # queda la passkey
    with pytest.raises(UltimoMetodoDeAccesoException):
        solo_google_y_passkey.sin(Proveedor.GOOGLE).sin_una_passkey()
    MetodosDeAcceso(contrasena=True, proveedores=frozenset(), passkeys=1).sin_una_passkey()
```

```python
# backend/usuarios/tests/domain/services/test_dispositivos.py
"""Desde dónde entra alguien (módulo 92), sin base de datos."""

import pytest

from usuarios.domain.services.dispositivos import describir_dispositivo, es_dispositivo_nuevo, ip_aproximada


@pytest.mark.parametrize(
    ("ua", "descripcion"),
    [
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/141.0 Safari/537.36", "Chrome en macOS"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Version/18.6 Safari/604.1", "Safari en iOS"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 CriOS/141.0 Mobile/15E148 Safari/604.1", "Chrome en iOS"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 FxiOS/144.0 Mobile/15E148 Safari/605.1.15", "Firefox en iOS"),
        ("Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/141.0 Mobile Safari/537.36", "Chrome en Android"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/141.0 Safari/537.36 Edg/141.0", "Edge en Windows"),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:144.0) Gecko/20100101 Firefox/144.0", "Firefox en Linux"),
        ("curl/8.5.0", "Navegador"),
    ],
)  # fmt: skip
def test_describir_el_dispositivo(ua, descripcion):
    assert describir_dispositivo(ua) == descripcion


def test_la_ip_aproximada_es_la_red():
    assert ip_aproximada("83.45.120.17") == "83.45.120.0/24"
    assert ip_aproximada("2a02:9130:84a1:3c00::1") == "2a02:9130:84a1::/48"
    assert ip_aproximada("no es una ip") == ""


def test_dispositivo_nuevo():
    assert es_dispositivo_nuevo(conocido=False, sesiones_anteriores=3)
    assert not es_dispositivo_nuevo(conocido=True, sesiones_anteriores=3)
    assert not es_dispositivo_nuevo(conocido=False, sesiones_anteriores=0)  # la primera vez en su cuenta nueva
```

### 20.2 La aplicación, con *fakes*

Dos de los *fakes* nuevos: un TOTP cuyo código de cada paso son sus 6 últimas cifras (el test sabe cuál es el bueno sin calcular un HMAC) y un WebAuthn de mentira que comprueba lo mismo que el de verdad, en pequeño: el reto, la firma, la verificación del usuario y el contador.

```python
# usuarios/tests/fakes/totp_fake.py — ITotp en memoria (módulo 92)
from datetime import UTC, datetime

from usuarios.application.ports.i_totp import ITotp


def paso_de(momento: datetime) -> int:
    return int(momento.timestamp()) // 30


class TotpFake(ITotp):
    """El código de un paso son sus 6 últimas cifras: el test sabe cuál es el bueno sin calcular un HMAC."""

    def nuevo_secreto(self):
        return "SECRETOFALSO"

    @staticmethod
    def codigo(paso: int) -> str:
        return f"{paso % 1_000_000:06d}"

    def ahora(self) -> str:
        return self.codigo(paso_de(datetime.now(UTC)))

    def paso(self, secreto, codigo, ahora):
        actual = paso_de(ahora)
        return next((p for p in (actual - 1, actual, actual + 1) if self.codigo(p) == codigo), None)

    def uri(self, secreto, cuenta):
        return f"otpauth://totp/Gastos:{cuenta}?secret={secreto}&issuer=Gastos"
```

```python
# usuarios/tests/fakes/webauthn_fake.py — IWebAuthn en memoria (módulo 92)
from usuarios.application.ports.i_webauthn import IWebAuthn
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.vo.credencial_nueva import CredencialNueva
from usuarios.domain.vo.firma_comprobada import FirmaComprobada
from usuarios.domain.vo.reto import Reto


class WebAuthnFake(IWebAuthn):
    """Un autenticador de mentira: la "respuesta" es un dict legible. Lo que se comprueba es lo mismo que en el de
    verdad, en pequeño: el reto, la firma ("buena"), la verificación del usuario y que el contador no retroceda."""

    def __init__(self):
        self.retos = 0
        self.pedidos: list[dict] = []  # las opciones de cada ceremonia

    def _reto(self, **opciones) -> Reto:
        self.retos += 1
        self.pedidos.append(opciones)
        return Reto(opciones | {"challenge": f"reto-{self.retos}"}, f"reto-{self.retos}".encode())

    def opciones_de_registro(self, *, manija, cuenta, nombre, excluir):
        return self._reto(manija=manija, excluir=excluir)

    def comprobar_registro(self, respuesta, challenge):
        if respuesta.get("challenge", "").encode() != challenge:
            raise PasskeyNoValidaException()
        return CredencialNueva(respuesta["id"].encode(), b"clave-publica", 0, respuesta.get("sincronizada", False))

    def opciones_de_entrada(self, *, permitir, exigir_verificacion):
        return self._reto(permitir=[p.credencial_id for p in permitir], uv=exigir_verificacion)

    def credencial(self, respuesta):
        if "id" not in respuesta:
            raise PasskeyNoValidaException()
        return respuesta["id"].encode(), respuesta.get("manija")

    def comprobar_entrada(self, respuesta, challenge, passkey, *, exigir_verificacion):
        contador = respuesta.get("contador", 0)
        if (
            respuesta.get("challenge", "").encode() != challenge
            or respuesta.get("firma") != "buena"
            or (exigir_verificacion and not respuesta.get("uv"))
            or ((contador or passkey.contador) and contador <= passkey.contador)
        ):
            raise PasskeyNoValidaException()
        return FirmaComprobada(contador, passkey.sincronizada)
```

El resto, uno por archivo en `usuarios/tests/fakes/` (`SesionesFake`, `SegundoFactorCommandRepositoryFake`, `CodigosDeRecuperacionFake`, `PasskeyCommandRepositoryFake`, `RetosFake`, `PendientesFake`, `CodigoQrFake` y `RelojDelSistemaFake`), y el `Mundo` con las piezas nuevas; lo que prometen lo vigilan los *contract tests* (§20.5).

```diff
diff --git a/backend/usuarios/tests/fakes/mundo.py b/backend/usuarios/tests/fakes/mundo.py
--- a/backend/usuarios/tests/fakes/mundo.py
+++ b/backend/usuarios/tests/fakes/mundo.py
@@ -1,7 +1,8 @@
-"""Los fakes de las cuentas y los use cases montados con ellos (módulos 88 y 91). Contract tests:
+"""Los fakes de las cuentas y los use cases montados con ellos (módulos 88, 91 y 92). Contract tests:
 tests/infrastructure/database/repositories/test_command_repositories.py."""
 
 from core.tests.fakes.publicador_eventos_fake import PublicadorEventosFake
 from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
+from usuarios.application.borrar_passkey_use_case.borrar_passkey_use_case import BorrarPasskeyUseCase
 from usuarios.application.cambiar_contrasena_use_case.cambiar_contrasena_use_case import CambiarContrasenaUseCase
 from usuarios.application.completar_login_social_use_case.completar_login_social_use_case import (
@@ -9,13 +10,30 @@ from usuarios.application.completar_login_social_use_case.completar_login_social
 )
 from usuarios.application.completar_registro_use_case.completar_registro_use_case import CompletarRegistroUseCase
+from usuarios.application.completar_segundo_factor_use_case.completar_segundo_factor_use_case import (
+    CompletarSegundoFactorUseCase,
+)
 from usuarios.application.confirmar_recuperacion_use_case.confirmar_recuperacion_use_case import (
     ConfirmarRecuperacionUseCase,
 )
+from usuarios.application.confirmar_totp_use_case.confirmar_totp_use_case import ConfirmarTotpUseCase
+from usuarios.application.desactivar_mfa_use_case.desactivar_mfa_use_case import DesactivarMfaUseCase
 from usuarios.application.desvincular_use_case.desvincular_use_case import DesvincularUseCase
 from usuarios.application.empezar_login_social_use_case.empezar_login_social_use_case import EmpezarLoginSocialUseCase
+from usuarios.application.empezar_registro_passkey_use_case.empezar_registro_passkey_use_case import (
+    EmpezarRegistroPasskeyUseCase,
+)
+from usuarios.application.empezar_totp_use_case.empezar_totp_use_case import EmpezarTotpUseCase
+from usuarios.application.entrar_con_passkey_use_case.entrar_con_passkey_use_case import EntrarConPasskeyUseCase
 from usuarios.application.establecer_contrasena_use_case.establecer_contrasena_use_case import (
     EstablecerContrasenaUseCase,
 )
 from usuarios.application.iniciar_sesion_use_case.iniciar_sesion_use_case import IniciarSesionUseCase
+from usuarios.application.pedir_reto_use_case.pedir_reto_use_case import PedirRetoUseCase
+from usuarios.application.reautenticar_use_case.reautenticar_use_case import ReautenticarUseCase
+from usuarios.application.registrar_passkey_use_case.registrar_passkey_use_case import RegistrarPasskeyUseCase
+from usuarios.application.renovar_sesion_use_case.renovar_sesion_use_case import RenovarSesionUseCase
+from usuarios.application.shared.apertura_de_sesion import AperturaDeSesion
+from usuarios.application.shared.comprobar_factor import ComprobarFactor
+from usuarios.application.shared.factores_de_cuenta import FactoresDeCuenta
 from usuarios.application.solicitar_recuperacion_use_case.solicitar_recuperacion_use_case import (
     SolicitarRecuperacionUseCase,
@@ -23,13 +41,22 @@ from usuarios.application.solicitar_recuperacion_use_case.solicitar_recuperacion
 from usuarios.application.solicitar_registro_use_case.solicitar_registro_use_case import SolicitarRegistroUseCase
 from usuarios.domain.enums.proveedor import Proveedor
+from usuarios.tests.fakes.codigo_qr_fake import CodigoQrFake
+from usuarios.tests.fakes.codigos_de_recuperacion_fake import CodigosDeRecuperacionFake
 from usuarios.tests.fakes.cuenta_command_repository_fake import CuentaCommandRepositoryFake
 from usuarios.tests.fakes.enlaces_fake import EnlacesFake
 from usuarios.tests.fakes.identidad_command_repository_fake import IdentidadCommandRepositoryFake
+from usuarios.tests.fakes.passkey_command_repository_fake import PasskeyCommandRepositoryFake
+from usuarios.tests.fakes.pendientes_fake import PendientesFake
 from usuarios.tests.fakes.politica_de_contrasenas_fake import PoliticaDeContrasenasFake
 from usuarios.tests.fakes.proveedor_identidad_fake import ProveedorIdentidadFake
 from usuarios.tests.fakes.proveedores_fake import ProveedoresFake
+from usuarios.tests.fakes.reloj_del_sistema_fake import RelojDelSistemaFake
+from usuarios.tests.fakes.retos_fake import RetosFake
+from usuarios.tests.fakes.segundo_factor_command_repository_fake import SegundoFactorCommandRepositoryFake
 from usuarios.tests.fakes.sesiones_fake import SesionesFake
 from usuarios.tests.fakes.tokens_fake import TokensFake
+from usuarios.tests.fakes.totp_fake import TotpFake
 from usuarios.tests.fakes.transacciones_fake import TransaccionesFake
+from usuarios.tests.fakes.webauthn_fake import WebAuthnFake
 
 
@@ -47,8 +74,16 @@ class Mundo:
         self.registrar = SolicitarRegistroUseCase(**correo)
         self.completar_registro = CompletarRegistroUseCase(**enlace)
+        self.segundos = SegundoFactorCommandRepositoryFake()  # (módulo 92: también los usa la recuperación)
         self.solicitar = SolicitarRecuperacionUseCase(**correo)
-        self.confirmar = ConfirmarRecuperacionUseCase(**enlace, sesiones=self.sesiones, uow=self.uow)
+        self.confirmar = ConfirmarRecuperacionUseCase(
+            **enlace, sesiones=self.sesiones, segundos=self.segundos, eventos=self.eventos, uow=self.uow
+        )
         self.cambiar = CambiarContrasenaUseCase(
-            cuentas=self.cuentas, politica=politica, sesiones=self.sesiones, uow=self.uow
+            cuentas=self.cuentas,
+            politica=politica,
+            sesiones=self.sesiones,
+            tokens=TokensFake(),
+            eventos=self.eventos,
+            uow=self.uow,
         )
         # Módulo 91
@@ -63,5 +98,63 @@ class Mundo:
             cuentas=self.cuentas, eventos=self.eventos, uow=self.uow_social,
         )  # fmt: skip
-        self.desvincular = DesvincularUseCase(identidades=self.identidades, cuentas=self.cuentas, uow=self.uow_social)
-        self.establecer = EstablecerContrasenaUseCase(cuentas=self.cuentas, politica=politica)
-        self.iniciar_sesion = IniciarSesionUseCase(cuentas=self.cuentas, tokens=TokensFake())
+        # Módulo 92
+        self.totp, self.codigos, self.reloj = TotpFake(), CodigosDeRecuperacionFake(), RelojDelSistemaFake()
+        self.passkeys, self.webauthn, self.retos, self.pendientes = (
+            PasskeyCommandRepositoryFake(), WebAuthnFake(), RetosFake(), PendientesFake()
+        )  # fmt: skip
+        self.uow_mfa = UnidadDeTrabajoFake(self.segundos, self.passkeys, self.sesiones, self.eventos)
+        self.desvincular = DesvincularUseCase(
+            identidades=self.identidades,
+            cuentas=self.cuentas,
+            passkeys=self.passkeys,
+            eventos=self.eventos,
+            uow=self.uow_social,
+        )
+        self.establecer = EstablecerContrasenaUseCase(
+            cuentas=self.cuentas,
+            politica=politica,
+            sesiones=self.sesiones,
+            tokens=TokensFake(),
+            eventos=self.eventos,
+            uow=self.uow_mfa,
+        )
+        factores = FactoresDeCuenta(
+            cuentas=self.cuentas, segundos=self.segundos, codigos=self.codigos, passkeys=self.passkeys
+        )
+        apertura = AperturaDeSesion(
+            cuentas=self.cuentas, sesiones=self.sesiones, tokens=TokensFake(), eventos=self.eventos, uow=self.uow_mfa
+        )
+        self.iniciar_sesion = IniciarSesionUseCase(
+            cuentas=self.cuentas, segundos=self.segundos, pendientes=self.pendientes, factores=factores,
+            apertura=apertura, reloj=self.reloj,
+        )  # fmt: skip
+        self.comprobar = ComprobarFactor(
+            cuentas=self.cuentas, segundos=self.segundos, totp=self.totp, codigos=self.codigos,
+            passkeys=self.passkeys, webauthn=self.webauthn, retos=self.retos, eventos=self.eventos, reloj=self.reloj,
+        )  # fmt: skip
+        self.segundo_paso = CompletarSegundoFactorUseCase(
+            apertura=apertura, comprobar=self.comprobar, pendientes=self.pendientes, uow=self.uow_mfa, reloj=self.reloj
+        )
+        self.reautenticar = ReautenticarUseCase(
+            factores=factores, comprobar=self.comprobar, sesiones=self.sesiones, uow=self.uow_mfa, reloj=self.reloj
+        )
+        self.renovar = RenovarSesionUseCase(sesiones=self.sesiones, eventos=self.eventos, uow=self.uow_mfa)
+        self.empezar_totp = EmpezarTotpUseCase(
+            segundos=self.segundos, totp=self.totp, qr=CodigoQrFake(), uow=self.uow_mfa
+        )
+        self.confirmar_totp = ConfirmarTotpUseCase(
+            segundos=self.segundos, totp=self.totp, codigos=self.codigos, eventos=self.eventos, uow=self.uow_mfa,
+            reloj=self.reloj,
+        )  # fmt: skip
+        self.desactivar_mfa = DesactivarMfaUseCase(
+            segundos=self.segundos, codigos=self.codigos, eventos=self.eventos, uow=self.uow_mfa
+        )
+        web = {"passkeys": self.passkeys, "webauthn": self.webauthn, "retos": self.retos}
+        self.pedir_reto = PedirRetoUseCase(**web)
+        self.empezar_registro = EmpezarRegistroPasskeyUseCase(**web)
+        self.registrar_passkey = RegistrarPasskeyUseCase(eventos=self.eventos, uow=self.uow_mfa, **web)
+        self.borrar_passkey = BorrarPasskeyUseCase(
+            passkeys=self.passkeys, cuentas=self.cuentas, identidades=self.identidades, eventos=self.eventos,
+            uow=self.uow_mfa,
+        )  # fmt: skip
+        self.entrar_con_passkey = EntrarConPasskeyUseCase(inicio=self.iniciar_sesion, **web)
```

Los escenarios que comparten los tests (Ana con el MFA activo, entrar, el segundo paso, registrar una *passkey*) y los tests de cada *use case*:

```python
# backend/usuarios/tests/application/escenarios_mfa.py
"""Ana con el MFA activo, sus inicios de sesión y sus passkeys, con los fakes del Mundo (módulo 92)."""

from usuarios.application.completar_segundo_factor_use_case.dtos.completar_segundo_factor_input_dto import (
    CompletarSegundoFactorInputDTO,
)
from usuarios.application.confirmar_totp_use_case.dtos.confirmar_totp_input_dto import ConfirmarTotpInputDTO
from usuarios.application.empezar_registro_passkey_use_case.dtos.empezar_registro_passkey_input_dto import (
    EmpezarRegistroPasskeyInputDTO,
)
from usuarios.application.empezar_totp_use_case.dtos.empezar_totp_input_dto import EmpezarTotpInputDTO
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.application.registrar_passkey_use_case.dtos.registrar_passkey_input_dto import RegistrarPasskeyInputDTO
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.domain.vo.contexto import Contexto
from usuarios.tests.fakes.mundo import Mundo

CHROME = Contexto("Mozilla/5.0 (Macintosh; Intel Mac OS X) Chrome/141.0", "83.45.120.17", "cookie-del-portatil")


def con_mfa(mundo: Mundo) -> int:
    """Ana, con contraseña y el MFA activo (TOTP confirmado y sus códigos de recuperación)."""
    usuario_id = mundo.cuentas.crear_pendiente(email="ana@example.com", nombre="Ana", apellidos="")
    mundo.cuentas.completar_registro(usuario_id, "clave-larga-123")
    mundo.empezar_totp.ejecutar(EmpezarTotpInputDTO(usuario_id, "ana@example.com"))
    mundo.codigos_de_ana = mundo.confirmar_totp.ejecutar(ConfirmarTotpInputDTO(usuario_id, mundo.totp.ahora()))
    mundo.segundos.guardados[usuario_id].ultimo_paso -= 2  # (que el código de ahora se pueda usar en el test)
    return usuario_id


def entrar(mundo, usuario_id, factor=Factor.CONTRASENA, canal=Canal.SPA, contexto=CHROME):
    return mundo.iniciar_sesion.ejecutar(IniciarSesionInputDTO(usuario_id, factor, canal, contexto))


def segundo(mundo, clave, factor=Factor.TOTP, codigo=None, canal=Canal.SPA, **extra):
    codigo = mundo.totp.ahora() if codigo is None else codigo
    return mundo.segundo_paso.ejecutar(
        CompletarSegundoFactorInputDTO(clave, canal, factor, codigo, contexto=CHROME, **extra)
    )


def registrar_passkey(mundo, usuario_id, credencial="cred-1", sincronizada=False):
    opciones = mundo.empezar_registro.ejecutar(EmpezarRegistroPasskeyInputDTO(usuario_id, "ana@example.com", "Ana"))
    respuesta = {"id": credencial, "challenge": opciones["challenge"], "sincronizada": sincronizada}
    return mundo.registrar_passkey.ejecutar(RegistrarPasskeyInputDTO(usuario_id, "Portátil", respuesta))


def firma(mundo, opciones, credencial="cred-1", contador=1, uv=True, manija=None, usuario_id=1):
    return {"id": credencial, "challenge": opciones["challenge"], "firma": "buena", "contador": contador, "uv": uv,
            "manija": manija if manija is not None else mundo.passkeys.manija(usuario_id)}  # fmt: skip
```

`con_mfa` echa atrás `ultimo_paso`: confirmar el alta ya ha gastado el código de este paso de 30 segundos (un código vale una vez), y los tests quieren usar «el de ahora» otra vez con `mundo.totp.ahora()`. `test_reautenticar_con_mfa_exige_un_segundo_factor` hace lo mismo tras el segundo paso del *login*, que también gasta el código.

```python
# backend/usuarios/tests/application/test_iniciar_sesion_use_case.py
"""Abrir una sesión: sin MFA basta el primer factor, y el aviso de dispositivo nuevo (módulo 92)."""

from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.domain.events.inicio_desde_dispositivo_nuevo_event import InicioDesdeDispositivoNuevoEvent
from usuarios.domain.vo.contexto import Contexto
from usuarios.tests.application.escenarios_mfa import entrar
from usuarios.tests.fakes.mundo import Mundo


def test_sin_mfa_la_contrasena_basta():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    sesion = entrar(mundo, luis)
    assert isinstance(sesion, SesionAbiertaOutputDTO) and sesion.autenticacion.acr == "urn:gastos:acr:1fa"


def test_aviso_de_dispositivo_nuevo_solo_cuando_lo_es():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    primera = entrar(mundo, luis, contexto=Contexto("Chrome", "83.45.120.17", ""))  # sin cookie: le da una
    assert primera.dispositivo and not mundo.eventos.de_tipo(InicioDesdeDispositivoNuevoEvent)  # la primera, no
    entrar(mundo, luis, contexto=Contexto("Chrome", "83.45.120.17", primera.dispositivo))
    assert not mundo.eventos.de_tipo(InicioDesdeDispositivoNuevoEvent)  # el mismo navegador
    entrar(mundo, luis, contexto=Contexto("Mozilla/5.0 (iPhone) Safari/604.1", "91.2.3.4", ""))
    (aviso,) = mundo.eventos.de_tipo(InicioDesdeDispositivoNuevoEvent)
    assert (aviso.dispositivo, aviso.ip) == ("Safari en iOS", "91.2.3.0/24")
```

```python
# backend/usuarios/tests/application/test_completar_segundo_factor_use_case.py
"""El segundo paso del login: códigos, intentos, bloqueos y passkeys como segundo factor (módulo 92)."""

import pytest

from usuarios.application.confirmar_recuperacion_use_case.dtos.confirmar_recuperacion_input_dto import (
    ConfirmarRecuperacionInputDTO,
)
from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.application.shared.dtos.segundo_factor_pendiente_output_dto import SegundoFactorPendienteOutputDTO
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.cuenta_desactivada_exception import CuentaDesactivadaException
from usuarios.domain.exceptions.login_pendiente_no_valido_exception import LoginPendienteNoValidoException
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.exceptions.segundo_factor_bloqueado_exception import SegundoFactorBloqueadoException
from usuarios.domain.exceptions.segundo_factor_bloqueado_hasta_recuperar_exception import (
    SegundoFactorBloqueadoHastaRecuperarException,
)
from usuarios.tests.application.escenarios_mfa import con_mfa, entrar, firma, registrar_passkey, segundo
from usuarios.tests.fakes.mundo import Mundo


def test_con_mfa_la_contrasena_no_abre_la_sesion_sino_el_segundo_paso():
    mundo = Mundo()
    ana = con_mfa(mundo)
    pendiente = entrar(mundo, ana)
    assert isinstance(pendiente, SegundoFactorPendienteOutputDTO) and not mundo.sesiones.filas  # ni sesión ni tokens
    assert pendiente.factores == ["totp", "recuperacion"]  # lo que puede ofrecer la pantalla del segundo paso
    sesion, _ = segundo(mundo, pendiente.clave)
    assert sesion.tokens.access.startswith(f"access-{ana}-")
    assert sesion.autenticacion.amr == ["mfa", "otp", "pwd"]


def test_una_cuenta_desactivada_entre_la_contrasena_y_el_segundo_paso_no_entra():
    # Soporte la desactiva durante los 5 minutos del login pendiente: el segundo paso no abre la sesión
    mundo = Mundo()
    ana = con_mfa(mundo)
    pendiente = entrar(mundo, ana)
    mundo.cuentas.usuarios[ana]["activo"] = False
    with pytest.raises(CuentaDesactivadaException):
        segundo(mundo, pendiente.clave)
    assert not mundo.sesiones.filas


def test_con_un_proveedor_tambien_hace_falta_el_segundo_factor():
    mundo = Mundo()
    ana = con_mfa(mundo)
    pendiente = entrar(mundo, ana, Factor.PROVEEDOR)
    assert isinstance(pendiente, SegundoFactorPendienteOutputDTO)
    assert segundo(mundo, pendiente.clave)[0].autenticacion.amr == ["fed", "mfa", "otp"]


def test_el_mismo_codigo_no_vale_dos_veces():
    mundo = Mundo()
    ana = con_mfa(mundo)
    codigo = mundo.totp.ahora()
    segundo(mundo, entrar(mundo, ana).clave, codigo=codigo)
    with pytest.raises(CodigoNoValidoException):  # quien lo vio por encima del hombro, un segundo después
        segundo(mundo, entrar(mundo, ana).clave, codigo=codigo)


def test_un_codigo_de_recuperacion_vale_una_vez():
    mundo = Mundo()
    ana = con_mfa(mundo)
    codigo = mundo.codigos_de_ana[0]
    sesion, _ = segundo(mundo, entrar(mundo, ana).clave, Factor.RECUPERACION, codigo)
    assert sesion.autenticacion.factores == {Factor.CONTRASENA, Factor.RECUPERACION}
    with pytest.raises(CodigoNoValidoException):
        segundo(mundo, entrar(mundo, ana).clave, Factor.RECUPERACION, codigo)
    assert mundo.codigos.quedan(ana) == 9
    assert SeguridadCambiadaEvent(ana, "codigo_de_recuperacion_usado", "9") in mundo.eventos.publicados  # un aviso


def test_cinco_intentos_por_login_y_vuelta_a_la_contrasena():
    mundo = Mundo()
    ana = con_mfa(mundo)
    clave = entrar(mundo, ana).clave
    for _ in range(5):
        with pytest.raises(CodigoNoValidoException):
            segundo(mundo, clave, codigo="000000")
    with pytest.raises(LoginPendienteNoValidoException):  # ni con el bueno: ese login a medias ya no existe
        segundo(mundo, clave)


def test_los_fallos_bloquean_la_cuenta_aunque_se_empiece_de_nuevo():
    """El límite por login no basta (se vuelve a poner la contraseña y otros 5): el de verdad es el de la cuenta, y
    el fallo queda guardado aunque el use case lance la excepción."""
    mundo = Mundo()
    ana = con_mfa(mundo)
    for _ in range(5):
        with pytest.raises(CodigoNoValidoException):
            segundo(mundo, entrar(mundo, ana).clave, codigo="000000")
    assert mundo.segundos.guardados[ana].fallos == 5
    with pytest.raises(SegundoFactorBloqueadoException):
        segundo(mundo, entrar(mundo, ana).clave)  # ni con el bueno, durante un minuto
    assert ana in mundo.segundos.bloqueos  # la fila, bloqueada mientras se decide (dos intentos a la vez)
    # y a los 5 fallos seguidos, un aviso: quien prueba códigos ya tiene la contraseña
    assert mundo.eventos.de_tipo(SeguridadCambiadaEvent)[-1] == SeguridadCambiadaEvent(ana, "fallos_segundo_factor")


def test_el_techo_de_fallos_bloquea_hasta_recuperar_la_cuenta():
    mundo = Mundo()
    ana = con_mfa(mundo)
    mundo.segundos.guardados[ana].fallos = 99  # p. ej., tras días de intentos, esperando cada bloqueo
    with pytest.raises(CodigoNoValidoException):
        segundo(mundo, entrar(mundo, ana).clave, codigo="000000")  # el fallo 100
    assert SeguridadCambiadaEvent(ana, "segundo_factor_bloqueado") in mundo.eventos.publicados
    with pytest.raises(SegundoFactorBloqueadoHastaRecuperarException):
        segundo(mundo, entrar(mundo, ana).clave)  # ni con el bueno
    sesion = entrar(mundo, mundo.cuentas.crear_verificada(email="b@example.com", nombre="B", apellidos=""))
    mundo.confirmar.ejecutar(
        ConfirmarRecuperacionInputDTO(str(ana), "ok", "otra-clave-muy-larga")
    )  # el enlace del email: la cuenta es suya
    assert mundo.segundos.guardados[ana].fallos == 0
    assert segundo(mundo, entrar(mundo, ana).clave)[0].autenticacion.multifactor
    assert mundo.sesiones.autenticacion(sesion.sid) is not None  # (las sesiones de otra cuenta, intactas)


def test_si_el_fallo_no_se_puede_guardar_cuenta_como_bloqueo():
    """Fail closed: si algo inesperado impide anotar el fallo, el intento se trata como un bloqueo (y el del login
    pendiente ya estaba gastado), no como un error que se puede repetir sin que nada cuente."""
    mundo = Mundo()
    ana = con_mfa(mundo)
    clave = entrar(mundo, ana).clave

    def roto(segundo):
        raise RuntimeError("la base de datos no responde")

    mundo.segundos.guardar = roto
    for _ in range(5):
        with pytest.raises(SegundoFactorBloqueadoException):
            segundo(mundo, clave, codigo="000000")
    with pytest.raises(LoginPendienteNoValidoException):  # los 5 intentos del login pendiente, gastados igualmente
        segundo(mundo, clave)


def test_el_login_pendiente_vale_una_vez():
    mundo = Mundo()
    ana = con_mfa(mundo)
    clave = entrar(mundo, ana).clave
    segundo(mundo, clave, Factor.RECUPERACION, mundo.codigos_de_ana[0])
    with pytest.raises(LoginPendienteNoValidoException):  # la misma cookie, otra vez: no abre otra sesión
        segundo(mundo, clave, Factor.RECUPERACION, mundo.codigos_de_ana[1])


def test_el_login_pendiente_es_del_canal_donde_empezo():
    mundo = Mundo()
    ana = con_mfa(mundo)
    clave = entrar(mundo, ana).clave  # en la SPA
    with pytest.raises(LoginPendienteNoValidoException):
        segundo(mundo, clave, canal=Canal.AUTORIZACION)
    assert segundo(mundo, clave)[0].tokens is not None


def test_una_passkey_como_segundo_factor():
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    clave = entrar(mundo, ana).clave
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO(f"segundo:{clave}", ana))
    assert mundo.webauthn.pedidos[-1] == {"permitir": [b"cred-1"], "uv": False}  # solo las suyas
    sesion, _ = segundo(mundo, clave, Factor.PASSKEY, "", respuesta=firma(mundo, opciones, uv=False, usuario_id=ana))
    assert Factor.PASSKEY in sesion.autenticacion.factores


def test_la_passkey_de_otra_cuenta_no_sirve_de_segundo_factor():
    mundo = Mundo()
    ana = con_mfa(mundo)
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    registrar_passkey(mundo, luis, "cred-luis")
    clave = entrar(mundo, ana).clave
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO(f"segundo:{clave}", ana))
    with pytest.raises(PasskeyNoValidaException):
        segundo(mundo, clave, Factor.PASSKEY, "", respuesta=firma(mundo, opciones, "cred-luis", usuario_id=luis))
```

```python
# backend/usuarios/tests/application/test_registrar_passkey_use_case.py
"""Registrar una passkey (módulo 92)."""

import pytest

from usuarios.application.empezar_registro_passkey_use_case.dtos.empezar_registro_passkey_input_dto import (
    EmpezarRegistroPasskeyInputDTO,
)
from usuarios.application.registrar_passkey_use_case.dtos.registrar_passkey_input_dto import RegistrarPasskeyInputDTO
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.tests.application.escenarios_mfa import con_mfa, registrar_passkey
from usuarios.tests.fakes.mundo import Mundo


def test_registrar_una_passkey_avisa_y_no_registra_dos_veces_la_misma():
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    assert SeguridadCambiadaEvent(ana, "passkey_registrada", "Portátil") in mundo.eventos.publicados
    mundo.empezar_registro.ejecutar(EmpezarRegistroPasskeyInputDTO(ana, "ana@example.com", "Ana"))
    assert mundo.webauthn.pedidos[-1]["excluir"] == [b"cred-1"]  # el navegador no deja crear otra en ese autenticador
    with pytest.raises(PasskeyNoValidaException):  # un reto que no es el suyo
        mundo.registrar_passkey.ejecutar(
            RegistrarPasskeyInputDTO(ana, "Otra", {"id": "cred-2", "challenge": "inventado"})
        )
```

```python
# backend/usuarios/tests/application/test_entrar_con_passkey_use_case.py
"""Entrar con una passkey, sin contraseña (módulo 92)."""

import pytest

from usuarios.application.entrar_con_passkey_use_case.dtos.entrar_con_passkey_input_dto import EntrarConPasskeyInputDTO
from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.application.shared.dtos.sesion_abierta_output_dto import SesionAbiertaOutputDTO
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.tests.application.escenarios_mfa import con_mfa, firma, registrar_passkey
from usuarios.tests.fakes.mundo import Mundo


def test_entrar_con_una_passkey_sin_contrasena_ni_segundo_paso():
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana, sincronizada=True)
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO("entrar:navegador"))
    assert mundo.webauthn.pedidos[-1] == {"permitir": [], "uv": True}  # discoverable y con verificación del usuario
    sesion = mundo.entrar_con_passkey.ejecutar(
        EntrarConPasskeyInputDTO("navegador", firma(mundo, opciones, usuario_id=ana))
    )
    assert isinstance(sesion, SesionAbiertaOutputDTO) and sesion.autenticacion.amr == ["mfa", "swk", "user"]


@pytest.mark.parametrize(
    "trampa",
    [
        {"uv": False},  # sin huella ni PIN: solo "algo que tienes"
        {"manija": b"manija-de-otro"},  # el userHandle no es el de la dueña de la credencial
        {"contador": 0},  # el contador retrocede: ¿un clon del autenticador?
        {"firma": "mala"},
    ],
)
def test_una_passkey_que_no_cuadra_no_entra(trampa):
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    mundo.passkeys.filas[1].contador = 5
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO("entrar:navegador"))
    respuesta = firma(mundo, opciones, contador=6, usuario_id=ana) | trampa
    with pytest.raises(PasskeyNoValidaException):
        mundo.entrar_con_passkey.ejecutar(EntrarConPasskeyInputDTO("navegador", respuesta))


def test_el_reto_de_una_passkey_vale_una_vez():
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO("entrar:navegador"))
    mundo.entrar_con_passkey.ejecutar(EntrarConPasskeyInputDTO("navegador", firma(mundo, opciones, usuario_id=ana)))
    with pytest.raises(PasskeyNoValidaException):  # la misma respuesta, otra vez (replay)
        mundo.entrar_con_passkey.ejecutar(
            EntrarConPasskeyInputDTO("navegador", firma(mundo, opciones, contador=2, usuario_id=ana))
        )
```

```python
# backend/usuarios/tests/application/test_borrar_passkey_use_case.py
"""Quitar una passkey: nunca la última forma de entrar (módulo 92)."""

import pytest

from usuarios.application.borrar_passkey_use_case.dtos.borrar_passkey_input_dto import BorrarPasskeyInputDTO
from usuarios.application.establecer_contrasena_use_case.dtos.establecer_contrasena_input_dto import (
    EstablecerContrasenaInputDTO,
)
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.ultimo_metodo_de_acceso_exception import UltimoMetodoDeAccesoException
from usuarios.tests.application.escenarios_mfa import registrar_passkey
from usuarios.tests.fakes.mundo import Mundo


def test_no_se_borra_la_ultima_forma_de_entrar():
    mundo = Mundo()
    ana = mundo.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")  # sin contraseña
    registrar_passkey(mundo, ana)
    with pytest.raises(UltimoMetodoDeAccesoException):
        mundo.borrar_passkey.ejecutar(BorrarPasskeyInputDTO(ana, 1))
    mundo.establecer.ejecutar(EstablecerContrasenaInputDTO(ana, "una-clave-larga-77"))
    mundo.borrar_passkey.ejecutar(BorrarPasskeyInputDTO(ana, 1))
    assert SeguridadCambiadaEvent(ana, "passkey_borrada", "Portátil") in mundo.eventos.publicados
```

```python
# backend/usuarios/tests/application/test_desvincular_use_case.py
"""Quitar un proveedor: las passkeys también cuentan como forma de entrar (módulo 92)."""

from usuarios.tests.application.escenarios_mfa import registrar_passkey
from usuarios.tests.fakes.mundo import Mundo


def test_con_una_passkey_se_puede_quitar_el_ultimo_proveedor():
    from usuarios.application.desvincular_use_case.dtos.desvincular_input_dto import DesvincularInputDTO
    from usuarios.domain.enums.proveedor import Proveedor
    from usuarios.domain.vo.perfil_externo import PerfilExterno

    mundo = Mundo()
    ana = mundo.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")  # sin contraseña
    mundo.identidades.vincular(ana, PerfilExterno(Proveedor.GOOGLE, "sub-ana", "ana@gmail.com", True))
    registrar_passkey(mundo, ana)
    mundo.desvincular.ejecutar(DesvincularInputDTO(ana, Proveedor.GOOGLE))  # le queda la passkey
    assert mundo.identidades.de_usuario(ana) == {}
```

```python
# backend/usuarios/tests/application/test_reautenticar_use_case.py
"""El step-up (módulo 92)."""

import pytest

from usuarios.application.pedir_reto_use_case.dtos.pedir_reto_input_dto import PedirRetoInputDTO
from usuarios.application.reautenticar_use_case.dtos.reautenticar_input_dto import ReautenticarInputDTO
from usuarios.application.shared.dtos.autenticacion_output_dto import AutenticacionOutputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.domain.exceptions.contrasena_incorrecta_exception import ContrasenaIncorrectaException
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException
from usuarios.domain.services.ambitos_de_reto import ambito_reautenticar
from usuarios.tests.application.escenarios_mfa import con_mfa, entrar, firma, registrar_passkey, segundo
from usuarios.tests.fakes.mundo import Mundo


def test_reautenticar_con_mfa_exige_un_segundo_factor():
    mundo = Mundo()
    ana = con_mfa(mundo)
    sesion, _ = segundo(mundo, entrar(mundo, ana).clave)
    with pytest.raises(CodigoNoValidoException):  # la contraseña sola no sube el nivel de una sesión que entró con dos
        mundo.reautenticar.ejecutar(ReautenticarInputDTO(ana, sesion.sid, Factor.CONTRASENA, "clave-larga-123"))
    mundo.segundos.guardados[ana].ultimo_paso -= 2
    nueva = mundo.reautenticar.ejecutar(ReautenticarInputDTO(ana, sesion.sid, Factor.TOTP, mundo.totp.ahora()))
    assert (
        AutenticacionOutputDTO.desde_vo(mundo.sesiones.autenticacion(sesion.sid)) == nueva
        and nueva.momento > sesion.autenticacion.momento
    )


def test_reautenticar_sin_mfa_con_la_contrasena_y_los_fallos_cuentan():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    sesion = entrar(mundo, luis)
    with pytest.raises(ContrasenaIncorrectaException):
        mundo.reautenticar.ejecutar(ReautenticarInputDTO(luis, sesion.sid, Factor.CONTRASENA, "mala"))
    assert mundo.segundos.guardados[luis].fallos == 1  # el fallo se guarda aunque el use case lance
    mundo.reautenticar.ejecutar(ReautenticarInputDTO(luis, sesion.sid, Factor.CONTRASENA, "clave-larga-123"))
    mundo.sesiones.cerrar(luis, sesion.sid)
    with pytest.raises(SesionCerradaException):
        mundo.reautenticar.ejecutar(ReautenticarInputDTO(luis, sesion.sid, Factor.CONTRASENA, "clave-larga-123"))


def test_reautenticar_con_passkey_exige_la_verificacion_del_usuario():
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    sesion, _ = segundo(mundo, entrar(mundo, ana).clave)
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO(ambito_reautenticar(ana, sesion.sid), ana))
    assert mundo.webauthn.pedidos[-1] == {"permitir": [b"cred-1"], "uv": True}  # huella o PIN: no basta con tocarla
    with pytest.raises(PasskeyNoValidaException):  # el portátil con la sesión abierta y la llave puesta
        mundo.reautenticar.ejecutar(
            ReautenticarInputDTO(
                ana, sesion.sid, Factor.PASSKEY, respuesta=firma(mundo, opciones, uv=False, usuario_id=ana)
            )
        )
    assert mundo.segundos.guardados[ana].fallos == 1
    opciones = mundo.pedir_reto.ejecutar(PedirRetoInputDTO(ambito_reautenticar(ana, sesion.sid), ana))
    respuesta = firma(mundo, opciones, contador=2, usuario_id=ana)
    nueva = mundo.reautenticar.ejecutar(ReautenticarInputDTO(ana, sesion.sid, Factor.PASSKEY, respuesta=respuesta))
    assert nueva.momento > sesion.autenticacion.momento


def test_cada_sesion_tiene_su_reto_de_reautenticacion():
    # Dos pestañas (dos sesiones) de la misma persona piden reto: el de la segunda no invalida el de la primera
    mundo = Mundo()
    ana = con_mfa(mundo)
    registrar_passkey(mundo, ana)
    una, _ = segundo(mundo, entrar(mundo, ana).clave)
    otra, _ = segundo(mundo, entrar(mundo, ana).clave, Factor.RECUPERACION, mundo.codigos_de_ana[0])  # otra pestaña
    opciones_una = mundo.pedir_reto.ejecutar(PedirRetoInputDTO(ambito_reautenticar(ana, una.sid), ana))
    mundo.pedir_reto.ejecutar(PedirRetoInputDTO(ambito_reautenticar(ana, otra.sid), ana))
    respuesta = firma(mundo, opciones_una, contador=2, usuario_id=ana)
    assert mundo.reautenticar.ejecutar(ReautenticarInputDTO(ana, una.sid, Factor.PASSKEY, respuesta=respuesta))
```

```python
# backend/usuarios/tests/application/test_renovar_sesion_use_case.py
"""Renovar una sesión: cerradas, refresh reutilizados y la otra pestaña (módulo 92)."""

import pytest

from usuarios.application.renovar_sesion_use_case.dtos.renovar_sesion_input_dto import RenovarSesionInputDTO
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException
from usuarios.tests.application.escenarios_mfa import entrar
from usuarios.tests.fakes.mundo import Mundo


def test_una_sesion_cerrada_no_se_renueva():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    portatil, movil = entrar(mundo, luis), entrar(mundo, luis)
    assert mundo.renovar.ejecutar(RenovarSesionInputDTO(movil.sid, f"jti-{movil.sid}", "jti-2"))  # rota
    assert mundo.sesiones.cerrar_las_demas(luis, portatil.sid) == 1
    with pytest.raises(SesionCerradaException):
        mundo.renovar.ejecutar(RenovarSesionInputDTO(movil.sid, "jti-2", "jti-3"))
    mundo.renovar.ejecutar(RenovarSesionInputDTO(portatil.sid, f"jti-{portatil.sid}", "jti-4"))
    with pytest.raises(SesionCerradaException):  # un refresh sin sid (de antes del módulo 92): a entrar otra vez
        mundo.renovar.ejecutar(RenovarSesionInputDTO("", "jti-4", "jti-5"))


def test_un_refresh_reutilizado_cierra_la_sesion_y_avisa():
    """RFC 9700 §4.14.2: un refresh ya rotado que vuelve lo tiene alguien más. No se sabe quién es quién: la sesión se
    cierra para los dos (el legítimo vuelve a entrar; el ladrón, no puede)."""
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    sesion = entrar(mundo, luis)
    mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, f"jti-{sesion.sid}", "jti-2"))
    mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, "jti-2", "jti-3"))
    with pytest.raises(SesionCerradaException):
        mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, f"jti-{sesion.sid}", "jti-x"))  # el primero, robado
    assert mundo.sesiones.autenticacion(sesion.sid) is None
    with pytest.raises(SesionCerradaException):
        mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, "jti-3", "jti-4"))  # ni el vigente
    assert mundo.eventos.de_tipo(SeguridadCambiadaEvent) == [
        SeguridadCambiadaEvent(luis, "sesion_reutilizada", "Chrome en macOS")
    ]


def test_la_otra_pestana_con_el_anterior_recibe_un_access_sin_rotar():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    sesion = entrar(mundo, luis)
    assert mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, f"jti-{sesion.sid}", "jti-2")) is True
    assert mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, f"jti-{sesion.sid}", "jti-b")) is False  # a la vez
    assert mundo.renovar.ejecutar(RenovarSesionInputDTO(sesion.sid, "jti-2", "jti-3")) is True  # la cadena sigue
    assert not mundo.eventos.de_tipo(SeguridadCambiadaEvent)
```

```python
# backend/usuarios/tests/application/test_confirmar_recuperacion_use_case.py
"""Recuperar la contraseña cierra todas las sesiones (módulo 92)."""

from usuarios.application.confirmar_recuperacion_use_case.dtos.confirmar_recuperacion_input_dto import (
    ConfirmarRecuperacionInputDTO,
)
from usuarios.domain.enums.canal import Canal
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.tests.application.escenarios_mfa import entrar
from usuarios.tests.fakes.mundo import Mundo


def test_recuperar_la_contrasena_cierra_todas_las_sesiones_y_avisa():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    suya, del_atacante = entrar(mundo, luis), entrar(mundo, luis, canal=Canal.AUTORIZACION)
    mundo.confirmar.ejecutar(ConfirmarRecuperacionInputDTO(str(luis), "ok", "otra-clave-muy-larga"))
    assert mundo.sesiones.autenticacion(suya.sid) is None and mundo.sesiones.autenticacion(del_atacante.sid) is None
    assert SeguridadCambiadaEvent(luis, "contrasena_recuperada") in mundo.eventos.publicados
```

```python
# backend/usuarios/tests/application/test_confirmar_totp_use_case.py
"""Activar y desactivar la verificación en dos pasos (módulo 92)."""

import pytest

from usuarios.application.confirmar_totp_use_case.dtos.confirmar_totp_input_dto import ConfirmarTotpInputDTO
from usuarios.application.desactivar_mfa_use_case.dtos.desactivar_mfa_input_dto import DesactivarMfaInputDTO
from usuarios.application.empezar_totp_use_case.dtos.empezar_totp_input_dto import EmpezarTotpInputDTO
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.tests.fakes.mundo import Mundo


def test_activar_el_mfa_exige_un_primer_codigo_bueno_y_da_los_codigos_una_vez():
    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    alta = mundo.empezar_totp.ejecutar(EmpezarTotpInputDTO(luis, "luis@example.com"))
    assert alta.uri.startswith("otpauth://totp/Gastos:luis@example.com?secret=")
    assert not mundo.segundos.guardados[luis].activo  # aún no: un QR mal escaneado no deja a nadie fuera
    with pytest.raises(CodigoNoValidoException):
        mundo.confirmar_totp.ejecutar(ConfirmarTotpInputDTO(luis, "000000"))
    codigos = mundo.confirmar_totp.ejecutar(ConfirmarTotpInputDTO(luis, mundo.totp.ahora()))
    assert len(codigos) == 10 and mundo.segundos.guardados[luis].activo
    assert SeguridadCambiadaEvent(luis, "mfa_activado") in mundo.eventos.publicados
    mundo.desactivar_mfa.ejecutar(DesactivarMfaInputDTO(luis))
    assert (
        mundo.codigos.quedan(luis) == 0 and SeguridadCambiadaEvent(luis, "mfa_desactivado") in mundo.eventos.publicados
    )
```

### 20.3 Los *adapters*: TOTP, cifrado, códigos y WebAuthn

TOTP con pyotp de verdad (la ventana, la URI y el QR), el secreto cifrado y la rotación de la clave, y los códigos de recuperación con *hash*:

```python
# backend/usuarios/tests/infrastructure/mfa/test_totp_pyotp.py
"""El TOTP con pyotp, el secreto cifrado en la base de datos y los códigos de recuperación con hash (módulo 92)."""

import io
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command

from conftest import UsuarioFactory
from usuarios.domain.bo.segundo_factor import SegundoFactor
from usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm import (
    SegundoFactorCommandRepositoryORM,
)
from usuarios.infrastructure.database.services.codigos_de_recuperacion_orm import CodigosDeRecuperacionORM
from usuarios.infrastructure.mfa.codigo_qr_segno import CodigoQrSegno
from usuarios.infrastructure.mfa.totp_pyotp import TotpPyotp
from usuarios.models import CodigoRecuperacion
from usuarios.models import SegundoFactor as FilaSegundoFactor

totp = TotpPyotp()
AHORA = datetime(2026, 10, 23, 10, 0, 10, tzinfo=UTC)


def test_el_codigo_vale_en_su_paso_y_en_los_de_al_lado():
    secreto = totp.nuevo_secreto()
    assert len(secreto) == 32  # 160 bits
    app = pyotp.TOTP(secreto)  # lo que calcula la app del móvil
    paso = app.timecode(AHORA)
    for desfase, esperado in ((-30, paso - 1), (0, paso), (30, paso + 1)):
        assert totp.paso(secreto, app.at(AHORA + timedelta(seconds=desfase)), AHORA) == esperado
    for fuera in (-60, 60):  # ±1 paso, no más
        assert totp.paso(secreto, app.at(AHORA + timedelta(seconds=fuera)), AHORA) is None
    assert totp.paso(secreto, "12345", AHORA) is None and totp.paso(secreto, "abcdef", AHORA) is None


def test_la_uri_y_el_qr():
    uri = totp.uri("JBSWY3DPEHPK3PXP", "ana@example.com")
    assert uri == "otpauth://totp/Gastos:ana%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=Gastos"
    assert CodigoQrSegno().svg(uri).startswith("data:image/svg+xml")


@pytest.mark.django_db
def test_el_secreto_se_guarda_cifrado_y_se_puede_rotar_la_clave(settings):
    usuario = UsuarioFactory()
    repo = SegundoFactorCommandRepositoryORM()
    repo.guardar(SegundoFactor(usuario.pk, "JBSWY3DPEHPK3PXP", activo=True, ultimo_paso=7))
    guardado = FilaSegundoFactor.objects.get(usuario=usuario).secreto
    assert "JBSWY3DPEHPK3PXP" not in guardado and guardado.startswith("gAAAAA")  # un token de Fernet
    assert repo.de(usuario.pk).secreto == "JBSWY3DPEHPK3PXP"

    vieja = settings.MFA_CLAVES[0]
    settings.MFA_CLAVES = [Fernet.generate_key().decode(), vieja]  # la nueva delante
    assert repo.de(usuario.pk).secreto == "JBSWY3DPEHPK3PXP"  # lo viejo se sigue leyendo
    call_command("rotar_clave_mfa")
    settings.MFA_CLAVES = settings.MFA_CLAVES[:1]  # y la vieja, fuera
    assert repo.de(usuario.pk).secreto == "JBSWY3DPEHPK3PXP"


@pytest.mark.django_db
def test_rotar_no_pisa_un_secreto_que_ha_cambiado_entre_medias(settings, monkeypatch):
    # El comando lee la fila y la vuelve a cifrar; si entre las dos cosas la persona reactiva el TOTP, se queda el nuevo
    from usuarios.management.commands import rotar_clave_mfa

    usuario = UsuarioFactory()
    repo = SegundoFactorCommandRepositoryORM()
    repo.guardar(SegundoFactor(usuario.pk, "JBSWY3DPEHPK3PXP", activo=True))
    settings.MFA_CLAVES = [Fernet.generate_key().decode(), settings.MFA_CLAVES[0]]
    original = rotar_clave_mfa.recifrar

    def reactiva_entre_medias(secreto):
        repo.guardar(SegundoFactor(usuario.pk, "NUEVOSECRETOTOTP", activo=True))  # la otra petición
        return original(secreto)

    monkeypatch.setattr(rotar_clave_mfa, "recifrar", reactiva_entre_medias)
    call_command("rotar_clave_mfa", stdout=io.StringIO())
    assert repo.de(usuario.pk).secreto == "NUEVOSECRETOTOTP"


@pytest.mark.django_db
def test_los_codigos_de_recuperacion_se_guardan_con_hash_y_valen_una_vez():
    usuario = UsuarioFactory()
    codigos = CodigosDeRecuperacionORM().generar(usuario.pk)
    assert len(codigos) == 10 and all(len(c) == 19 and c.count("-") == 3 for c in codigos)  # XXXX-XXXX-XXXX-XXXX
    guardados = list(CodigoRecuperacion.objects.filter(usuario=usuario).values_list("selector", "verificador"))
    for codigo, (selector, verificador) in zip(sorted(codigos), sorted(guardados), strict=True):
        sin_guiones = codigo.replace("-", "")
        assert selector == sin_guiones[:4] and sin_guiones[4:] not in verificador  # el verificador, con PBKDF2
        assert verificador.startswith("pbkdf2_sha256$100000$")
    repo = CodigosDeRecuperacionORM()
    assert repo.usar(usuario.pk, codigos[0].lower().replace("-", " "))  # como lo escriba la persona
    assert not repo.usar(usuario.pk, codigos[0])  # una vez
    assert not repo.usar(
        usuario.pk, codigos[1][:-1] + ("A" if codigos[1][-1] != "A" else "B")
    )  # selector bueno, resto no
    assert repo.quedan(usuario.pk) == 9
    nuevos = repo.generar(usuario.pk)
    assert not repo.usar(usuario.pk, codigos[2]) and repo.usar(usuario.pk, nuevos[0])  # regenerar invalida los viejos
```

Para WebAuthn, un **autenticador en *software***: genera respuestas de verdad (CBOR, COSE, ECDSA P-256; ECDSA, *Elliptic Curve Digital Signature Algorithm*), las mismas que el navegador entrega con `toJSON()`, para que py_webauthn las compruebe como en producción. Cada test negativo cambia una sola pieza: el origen, el `rp_id`, el reto, la firma, los *flags* o el contador.

```python
# backend/usuarios/tests/infrastructure/autenticador_falso.py
"""Un autenticador WebAuthn en software, para los tests (módulo 92): lo que haría la huella del móvil o una llave USB.

Genera respuestas de verdad (CBOR, COSE, ECDSA P-256), las mismas que el navegador entrega con credential.toJSON(),
para que py_webauthn las compruebe como en producción. Los tests negativos cambian una pieza cada vez: el origen, el
rp_id, el reto, la firma, el contador, los flags.
"""

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

UP, UV, BE, BS, AT = 0x01, 0x04, 0x08, 0x10, 0x40  # los flags de authenticatorData


def b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


@dataclass
class Credencial:
    id: bytes
    clave: ec.EllipticCurvePrivateKey
    rp_id: str
    manija: bytes
    contador: int = 0


@dataclass
class AutenticadorFalso:
    origen: str = "http://localhost:4200"
    verifica_usuario: bool = True  # tiene huella o PIN
    sincroniza: bool = False  # sus passkeys se copian a la nube (BE y BS)
    cuenta_firmas: bool = True  # lleva signCount (las sincronizadas suelen dar siempre 0)
    credenciales: list[Credencial] = field(default_factory=list)

    def _flags(self, *, registro: bool) -> int:
        flags = UP | (UV if self.verifica_usuario else 0) | ((BE | BS) if self.sincroniza else 0)
        return flags | (AT if registro else 0)

    @staticmethod
    def _cliente(tipo: str, opciones: dict, origen: str) -> bytes:
        return json.dumps(
            {"type": tipo, "challenge": opciones["challenge"], "origin": origen, "crossOrigin": False}
        ).encode()

    def crear(self, opciones: dict, *, origen: str | None = None, rp_id: str | None = None) -> dict:
        """navigator.credentials.create() con las opciones de Gastos (el JSON de opciones_de_registro)."""
        rp_id = rp_id or opciones["rp"]["id"]
        clave = ec.generate_private_key(ec.SECP256R1())
        numeros = clave.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numeros.x.to_bytes(32, "big"), -3: numeros.y.to_bytes(32, "big")})
        credencial = Credencial(secrets.token_bytes(16), clave, rp_id, de_b64(opciones["user"]["id"]))
        self.credenciales.append(credencial)
        datos = (
            hashlib.sha256(rp_id.encode()).digest() + bytes([self._flags(registro=True)]) + (0).to_bytes(4, "big")
            + bytes(16) + len(credencial.id).to_bytes(2, "big") + credencial.id + cose
        )  # fmt: skip
        atestacion = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": datos})
        return {
            "id": b64(credencial.id), "rawId": b64(credencial.id), "type": "public-key",
            "authenticatorAttachment": "platform", "clientExtensionResults": {},
            "response": {
                "clientDataJSON": b64(self._cliente("webauthn.create", opciones, origen or self.origen)),
                "attestationObject": b64(atestacion), "transports": ["internal", "hybrid"],
            },
        }  # fmt: skip

    def firmar(
        self,
        opciones: dict,
        *,
        credencial: Credencial | None = None,
        origen: str | None = None,
        contador: int | None = None,
        manija: bytes | None = None,
    ) -> dict:
        """navigator.credentials.get(): la primera credencial permitida (o la que se diga), firmando el reto."""
        permitidas = {de_b64(c["id"]) for c in opciones.get("allowCredentials") or []}
        credencial = credencial or next(c for c in self.credenciales if not permitidas or c.id in permitidas)
        if self.cuenta_firmas:
            credencial.contador += 1
        firma_n = credencial.contador if contador is None else contador
        datos = (
            hashlib.sha256(credencial.rp_id.encode()).digest() + bytes([self._flags(registro=False)])
            + (firma_n if self.cuenta_firmas or contador is not None else 0).to_bytes(4, "big")
        )  # fmt: skip
        cliente = self._cliente("webauthn.get", opciones, origen or self.origen)
        firma = credencial.clave.sign(datos + hashlib.sha256(cliente).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64(credencial.id), "rawId": b64(credencial.id), "type": "public-key",
            "authenticatorAttachment": "platform", "clientExtensionResults": {},
            "response": {
                "clientDataJSON": b64(cliente), "authenticatorData": b64(datos), "signature": b64(firma),
                "userHandle": b64(credencial.manija if manija is None else manija),
            },
        }  # fmt: skip
```

```python
# backend/usuarios/tests/infrastructure/mfa/test_webauthn_duo.py
"""El adapter de WebAuthn (py_webauthn) contra un autenticador en software (módulo 92): cada comprobación, su test."""

import pytest

from usuarios.domain.bo.passkey import Passkey
from usuarios.domain.exceptions.passkey_no_valida_exception import PasskeyNoValidaException
from usuarios.infrastructure.mfa.webauthn_duo import WebAuthnDuo
from usuarios.tests.infrastructure.autenticador_falso import AutenticadorFalso, b64

webauthn = WebAuthnDuo()


def registrar(autenticador: AutenticadorFalso, **trampas) -> Passkey:
    reto = webauthn.opciones_de_registro(manija=b"m" * 32, cuenta="ana@example.com", nombre="Ana", excluir=[])
    nueva = webauthn.comprobar_registro(autenticador.crear(reto.opciones, **trampas), reto.challenge)
    return Passkey(1, nueva.credencial_id, nueva.clave_publica, nueva.contador, "Portátil", nueva.sincronizada)


def entrar(autenticador, passkey, *, exigir_verificacion=True, **trampas):
    reto = webauthn.opciones_de_entrada(permitir=[], exigir_verificacion=exigir_verificacion)
    respuesta = autenticador.firmar(reto.opciones, **trampas)
    return webauthn.comprobar_entrada(respuesta, reto.challenge, passkey, exigir_verificacion=exigir_verificacion)


def test_las_opciones_de_registro_piden_una_passkey_de_verdad(settings):
    settings.FRONTEND_URL = "https://gastos.example"
    reto = webauthn.opciones_de_registro(manija=b"m" * 32, cuenta="ana@example.com", nombre="Ana", excluir=[b"vieja"])
    o = reto.opciones
    assert o["rp"] == {"name": "Gastos", "id": "gastos.example"}  # el rp_id: el dominio de la app en este entorno
    assert o["user"] == {"id": b64(b"m" * 32), "name": "ana@example.com", "displayName": "Ana"}
    assert o["authenticatorSelection"]["residentKey"] == "required"  # discoverable: se entra sin escribir el email
    assert o["authenticatorSelection"]["userVerification"] == "required"
    assert o["attestation"] == "none" and o["excludeCredentials"] == [{"id": b64(b"vieja"), "type": "public-key"}]
    assert len(reto.challenge) >= 32  # 64 bytes aleatorios por defecto


def test_registrar_y_entrar():
    autenticador = AutenticadorFalso()
    passkey = registrar(autenticador)
    assert (passkey.contador, passkey.sincronizada) == (0, False)
    assert entrar(autenticador, passkey).contador == 1


def test_una_passkey_sincronizada_lleva_backup_state_y_contador_cero():
    autenticador = AutenticadorFalso(sincroniza=True, cuenta_firmas=False)
    passkey = registrar(autenticador)
    assert passkey.sincronizada
    assert entrar(autenticador, passkey).contador == 0
    assert entrar(autenticador, passkey).contador == 0  # 0 y 0: no hay contador que comparar (iCloud, Google)


@pytest.mark.parametrize(
    "trampa",
    [
        {"origen": "https://gastos-falso.example"},  # phishing: la web de al lado no puede usar la passkey
        {"rp_id": "otro.example"},  # una passkey de otro sitio
    ],
)
def test_el_registro_comprueba_origen_y_rp_id(trampa):
    with pytest.raises(PasskeyNoValidaException):
        registrar(AutenticadorFalso(), **trampa)


def test_el_registro_exige_verificacion_del_usuario():
    with pytest.raises(PasskeyNoValidaException):
        registrar(AutenticadorFalso(verifica_usuario=False))


def test_el_reto_tiene_que_ser_el_que_se_dio():
    autenticador = AutenticadorFalso()
    passkey = registrar(autenticador)
    reto, otro = (webauthn.opciones_de_entrada(permitir=[], exigir_verificacion=True) for _ in range(2))
    with pytest.raises(PasskeyNoValidaException):
        webauthn.comprobar_entrada(
            autenticador.firmar(otro.opciones), reto.challenge, passkey, exigir_verificacion=True
        )


def test_la_entrada_comprueba_el_origen():
    autenticador = AutenticadorFalso()
    passkey = registrar(autenticador)
    with pytest.raises(PasskeyNoValidaException):
        entrar(autenticador, passkey, origen="https://gastos-falso.example")


def test_la_firma_es_de_la_clave_guardada():
    autenticador, otro = AutenticadorFalso(), AutenticadorFalso()
    passkey = registrar(autenticador)
    registrar(otro)
    with pytest.raises(PasskeyNoValidaException):  # firmada por otra clave, presentada como esta credencial
        entrar(otro, passkey, credencial=otro.credenciales[0])


def test_sin_verificacion_del_usuario_no_entra_sin_contrasena():
    autenticador = AutenticadorFalso()
    passkey = registrar(autenticador)
    autenticador.verifica_usuario = False
    with pytest.raises(PasskeyNoValidaException):
        entrar(autenticador, passkey)
    assert entrar(autenticador, passkey, exigir_verificacion=False).contador == 2  # como segundo factor, sí


def test_un_contador_que_no_avanza_es_un_clon():
    autenticador = AutenticadorFalso()
    passkey = registrar(autenticador)
    passkey.contador = entrar(autenticador, passkey).contador
    with pytest.raises(PasskeyNoValidaException):
        entrar(autenticador, passkey, contador=passkey.contador)  # el mismo: otra copia de la clave lo ha usado


def test_una_respuesta_rota_no_es_un_500():
    with pytest.raises(PasskeyNoValidaException):
        webauthn.credencial({})
    for basura in ({"rawId": "AAAA", "response": "x"}, {"id": "AAAA", "rawId": "AAAA", "response": {}}):
        with pytest.raises(PasskeyNoValidaException):
            webauthn.comprobar_entrada(basura, b"reto", Passkey(1, b"x", b"y", 0, "z"), exigir_verificacion=True)
```

El contador es 2 en `test_sin_verificacion_del_usuario_no_entra_sin_contrasena` porque el intento rechazado también hizo firmar al autenticador, y cada firma lo sube.

### 20.4 De punta a punta en el *backend*

Una fixture nueva, `sesion`, da un cliente con el *access token* de **una sesión de verdad** (las acciones sensibles miran cuándo se autenticó; `force_authenticate`, la de `cliente`, no abre ninguna). Los tres tests que borran un hogar (dos en `hogares` y uno en `finanzas`) la usan desde ahora: borrar un hogar es la única acción sensible fuera de `usuarios` (92a §6.1).

```diff
diff --git a/backend/conftest.py b/backend/conftest.py
--- a/backend/conftest.py
+++ b/backend/conftest.py
@@ -80,4 +80,21 @@ def cliente():
 
 
+@pytest.fixture
+def sesion(db):
+    """sesion(usuario) → APIClient con el access token de una sesión de verdad (módulo 92). Para las acciones
+    sensibles (step-up): miran cuándo se autenticó esa sesión, y force_authenticate no abre ninguna."""
+    from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+    from usuarios.domain.enums.factor import Factor
+    from usuarios.infrastructure import container
+
+    def _sesion(usuario):
+        abierta = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.CONTRASENA))
+        c = APIClient()
+        c.credentials(HTTP_AUTHORIZATION=f"Bearer {abierta.tokens.access}")
+        return c
+
+    return _sesion
+
+
 @pytest.fixture
 def hogar_con_roles(db):
```

Y unos ayudantes para activar el MFA de una cuenta y calcular sus códigos:

```python
# backend/usuarios/tests/infrastructure/ayudas_mfa.py
"""Ayudas para los tests del segundo factor de punta a punta en el backend (módulo 92)."""

from datetime import UTC, datetime, timedelta

import pyotp
from rest_framework.test import APIClient

from usuarios.application.confirmar_totp_use_case.dtos.confirmar_totp_input_dto import ConfirmarTotpInputDTO
from usuarios.application.empezar_totp_use_case.dtos.empezar_totp_input_dto import EmpezarTotpInputDTO
from usuarios.infrastructure import container

A = "/api/v1/auth/"
PASSWORD = "clave-segura-123"  # la de UsuarioFactory
CHROME_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/141.0 Safari/537.36"
SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"


def activar_mfa(usuario) -> tuple[str, list[str]]:
    """Activa el TOTP como lo haría la persona con su app (el código de hace 30 s, para que el de ahora quede libre).
    Devuelve el secreto (lo que tiene la app) y los códigos de recuperación."""
    alta = container.empezar_totp().ejecutar(EmpezarTotpInputDTO(usuario.pk, usuario.email))
    codigos = container.confirmar_totp().ejecutar(ConfirmarTotpInputDTO(usuario.pk, codigo(alta.secreto, -30)))
    return alta.secreto, codigos


def codigo(secreto: str, desfase: int = 0) -> str:
    """El que enseña la app ahora (o `desfase` segundos antes o después)."""
    return pyotp.TOTP(secreto).at(datetime.now(UTC) + timedelta(seconds=desfase))


def navegador(user_agent=CHROME_MAC) -> APIClient:
    return APIClient(HTTP_USER_AGENT=user_agent)


def login(c: APIClient, usuario, password=PASSWORD):
    return c.post(A + "login/", {"email": usuario.email, "password": password})


def con_access(c: APIClient, respuesta) -> APIClient:
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {respuesta.json()['access']}")
    return c
```

La API del segundo paso, el *step-up* (con `time_machine` para "dentro de una hora"), las *passkeys* con el autenticador en *software*, las sesiones y los avisos. Entre ellos, los que hacen de atacante: el que llega al techo de fallos repartiendo las peticiones entre muchas IP (el límite por IP, anulado en el test) y solo sale recuperando la cuenta; el que reutiliza un *refresh* copiado cinco minutos después (y el de las dos pestañas, que no es un ataque); el que busca el *refresh token* en **todas** las columnas de texto de **todas** las tablas de la base de datos; y el que sigue dentro tras la recuperación de la contraseña:

```python
# backend/usuarios/tests/infrastructure/api/v1/test_mfa_api.py
"""El segundo factor, las passkeys, el step-up y las sesiones de punta a punta en el backend (módulo 92): el navegador
es el APIClient (guarda las cookies), y todo lo demás es de verdad: vistas, use cases, caché, PostgreSQL y simplejwt."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core import mail
from django.db import connection
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from conftest import UsuarioFactory
from eventos.models import EventoPendiente
from usuarios.application.empezar_registro_passkey_use_case.dtos.empezar_registro_passkey_input_dto import (
    EmpezarRegistroPasskeyInputDTO,
)
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.application.registrar_passkey_use_case.dtos.registrar_passkey_input_dto import RegistrarPasskeyInputDTO
from usuarios.domain.enums.canal import Canal
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container
from usuarios.infrastructure.auth.enlaces_django import crear_enlace
from usuarios.models import SegundoFactor, Sesion
from usuarios.tests.infrastructure.autenticador_falso import AutenticadorFalso
from usuarios.tests.infrastructure.ayudas_mfa import (
    CHROME_MAC,
    SAFARI_IPHONE,
    A,
    activar_mfa,
    codigo,
    con_access,
    login,
    navegador,
)

pytestmark = pytest.mark.django_db


def entrar(usuario, user_agent=CHROME_MAC):
    c = navegador(user_agent)
    return con_access(c, login(c, usuario))


# ── El login en dos pasos ──


def test_activar_el_mfa_y_entrar_en_dos_pasos(django_capture_on_commit_callbacks):
    ana = UsuarioFactory(email="ana@example.com")
    spa = entrar(ana)
    alta = spa.post(A + "seguridad/totp/").json()
    assert alta["uri"].startswith("otpauth://totp/Gastos:ana%40example.com?secret=") and alta["qr"].startswith("data:")
    r = spa.post(A + "seguridad/totp/confirmar/", {"codigo": "000000"})
    assert (r.status_code, r.json()["errors"]) == (400, {"codigo": ["El código no es correcto o ya se ha usado."]})
    with django_capture_on_commit_callbacks(execute=True):
        codigos = spa.post(A + "seguridad/totp/confirmar/", {"codigo": codigo(alta["secreto"], -30)}).json()["codigos"]
    assert len(codigos) == 10 and spa.get(A + "seguridad/").json()["mfa"] is True
    assert mail.outbox[-1].subject == "Cambio de seguridad en tu cuenta de Gastos"

    # Otro día, otro navegador: la contraseña ya no basta
    c = navegador()
    r = login(c, ana)
    assert r.status_code == 200 and r.json() == {"segundo_factor": ["totp", "recuperacion"]}
    assert "refresh" not in r.cookies  # ni sesión ni access: solo el login a medias
    pendiente = r.cookies["mfa"]
    assert (pendiente["httponly"], pendiente["path"], pendiente["samesite"]) == (True, "/api/v1/auth/", "Strict")
    assert c.get(A + "mfa/").json() == {"factores": ["totp", "recuperacion"]}
    r = c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(alta["secreto"])})
    assert r.status_code == 200 and r.cookies["refresh"]["httponly"] and r.cookies["mfa"].value == ""
    assert con_access(navegador(), r).get(A + "me/").json()["email"] == "ana@example.com"
    assert Sesion.objects.filter(usuario=ana).latest("creada").factores == ["contrasena", "totp"]


def test_un_codigo_de_recuperacion_vale_una_vez():
    ana = UsuarioFactory()
    _, codigos = activar_mfa(ana)
    c = navegador()
    login(c, ana)
    assert c.post(A + "mfa/", {"factor": "recuperacion", "codigo": codigos[0].lower()}).status_code == 200
    c = navegador()
    login(c, ana)
    r = c.post(A + "mfa/", {"factor": "recuperacion", "codigo": codigos[0]})
    assert r.status_code == 400 and "codigo" in r.json()["errors"]


def test_sin_la_cookie_del_primer_paso_no_hay_segundo():
    ana = UsuarioFactory()
    secreto, _ = activar_mfa(ana)
    r = navegador().post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)})
    assert (r.status_code, r.json()["type"]) == (401, "login_pendiente_no_valido")


def test_cinco_fallos_bloquean_el_segundo_factor_de_la_cuenta():
    ana = UsuarioFactory()
    secreto, _ = activar_mfa(ana)
    c = navegador()
    login(c, ana)
    for _ in range(4):
        assert c.post(A + "mfa/", {"factor": "totp", "codigo": "000000"}).status_code == 400
    c = navegador()
    login(c, ana)  # volver a empezar con la contraseña no reinicia la cuenta de fallos…
    assert c.post(A + "mfa/", {"factor": "totp", "codigo": "000000"}).status_code == 400  # el quinto
    r = c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)})  # …y ni el código bueno, durante un minuto
    assert (r.status_code, r.json()["type"]) == (429, "segundo_factor_bloqueado")
    assert 0 < int(r["Retry-After"]) <= 61


def test_tras_el_techo_de_fallos_solo_se_desbloquea_recuperando_la_cuenta(
    monkeypatch, django_capture_on_commit_callbacks
):
    """NIST SP 800-63B-4: como mucho 100 fallos seguidos. Ni el límite por login pendiente (se vuelve a poner la
    contraseña) ni el de cada IP (se reparten entre muchas) ponen un techo: el de la cuenta, sí."""
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "mfa": "10000/min"})
    ana = UsuarioFactory(email="ana@example.com")
    secreto, _ = activar_mfa(ana)
    SegundoFactor.objects.filter(usuario=ana).update(fallos=99)  # p. ej., tras días de intentos y esperas
    c = navegador()
    login(c, ana)
    with django_capture_on_commit_callbacks(execute=True):
        assert c.post(A + "mfa/", {"factor": "totp", "codigo": "000000"}).status_code == 400  # el fallo 100
    assert "bloqueada" in mail.outbox[-1].body  # el aviso: quien prueba códigos tiene la contraseña
    for _ in range(3):
        c = navegador()
        login(c, ana)
        r = c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)})  # ni con el bueno, ni esperando
        assert (r.status_code, r.json()["type"]) == (429, "segundo_factor_bloqueado_hasta_recuperar")
        assert "Retry-After" not in r
    assert SegundoFactor.objects.get(usuario=ana).fallos == 100
    # La salida: el enlace de recuperación (llega a su email) y una contraseña nueva
    q = parse_qs(urlsplit(crear_enlace(type(ana).objects.get(pk=ana.pk), "nueva-password")).query)
    datos = {"uid": q["uid"][0], "token": q["token"][0], "password": "otra-clave-larga-987"}
    assert navegador().post(A + "recuperar-password/confirmar/", datos).status_code == 204
    c = navegador()
    login(c, ana, "otra-clave-larga-987")
    assert c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)}).status_code == 200


def test_una_sesion_sin_mfa_no_lo_activa_con_un_codigo_de_otra_app():
    ana = UsuarioFactory()
    spa = entrar(ana)
    spa.post(A + "seguridad/totp/")
    r = spa.post(A + "seguridad/totp/confirmar/", {"codigo": codigo("JBSWY3DPEHPK3PXP")})
    assert r.status_code == 400 and spa.get(A + "seguridad/").json()["mfa"] is False


# ── Step-up ──


def test_una_accion_sensible_pide_reautenticar_y_luego_se_repite(time_machine):
    ana = UsuarioFactory()
    spa = entrar(ana)
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))  # el access sigue valiendo (10 min)…
    r = spa.post(A + "seguridad/totp/")
    assert (r.status_code, r.json()["type"]) == (401, "reautenticacion_requerida")  # …pero no es "reciente"
    assert r["WWW-Authenticate"] == (
        'Bearer realm="api", error="insufficient_user_authentication", '
        'error_description="A more recent authentication is required", max_age="300"'
    )  # RFC 9470
    assert spa.get(A + "reautenticar/").json() == {"factores": ["contrasena"], "proveedores": [], "max_age": 300}
    r = spa.post(A + "reautenticar/", {"factor": "contrasena", "codigo": "mala"})
    assert r.status_code == 400 and "password" in r.json()["errors"]
    assert spa.post(A + "reautenticar/", {"factor": "contrasena", "codigo": "clave-segura-123"}).status_code == 204
    assert spa.post(A + "seguridad/totp/").status_code == 200  # la misma petición, ahora sí


def test_con_mfa_el_step_up_es_con_el_segundo_factor(time_machine):
    ana = UsuarioFactory()
    secreto, _ = activar_mfa(ana)
    c = navegador()
    login(c, ana)
    spa = con_access(navegador(), c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)}))
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))
    assert spa.get(A + "reautenticar/").json()["factores"] == ["totp"]
    r = spa.post(A + "reautenticar/", {"factor": "contrasena", "codigo": "clave-segura-123"})
    assert r.status_code == 400  # la contraseña sola no sube el nivel
    assert spa.post(A + "reautenticar/", {"factor": "totp", "codigo": codigo(secreto)}).status_code == 204
    assert spa.delete(A + "seguridad/totp/").status_code == 204  # desactivar el MFA, con step-up


@pytest.mark.parametrize(
    ("metodo", "ruta", "datos"),
    [
        ("post", "cambiar-password/", {"actual": "clave-segura-123", "nueva": "otra-clave-larga-99"}),
        ("post", "establecer-password/", {"nueva": "otra-clave-larga-99"}),
        ("post", "social/google/vincular/", None),
        ("delete", "acceso/google/", None),
        ("post", "seguridad/totp/", None),
        ("delete", "seguridad/totp/", None),
        ("post", "seguridad/passkeys/reto/", None),
        ("post", "seguridad/passkeys/", {}),
        ("delete", "seguridad/passkeys/1/", None),
    ],
)
def test_las_acciones_sensibles_exigen_una_autenticacion_reciente(time_machine, metodo, ruta, datos):
    spa = entrar(UsuarioFactory())
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))
    r = getattr(spa, metodo)(A + ruta, datos)
    assert (r.status_code, r.json()["type"]) == (401, "reautenticacion_requerida")


def test_borrar_un_hogar_exige_una_autenticacion_reciente(time_machine, hogar_con_roles):
    hogar, roles = hogar_con_roles
    spa = entrar(roles["admin"])
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))
    assert spa.delete(f"/api/v1/hogares/{hogar.pk}/").status_code == 401
    assert entrar(roles["miembro"]).delete(f"/api/v1/hogares/{hogar.pk}/").status_code == 403  # el rol, antes


# ── Passkeys ──


def test_registrar_una_passkey_y_entrar_sin_contrasena(django_capture_on_commit_callbacks):
    ana = UsuarioFactory()
    autenticador = AutenticadorFalso()
    spa = entrar(ana)
    opciones = spa.post(A + "seguridad/passkeys/reto/").json()
    with django_capture_on_commit_callbacks(execute=True):
        r = spa.post(A + "seguridad/passkeys/", {"respuesta": autenticador.crear(opciones)}, format="json")
    assert r.status_code == 201 and "Has añadido la passkey «Passkey de Chrome en macOS»." in mail.outbox[-1].body
    assert [p["nombre"] for p in spa.get(A + "seguridad/").json()["passkeys"]] == ["Passkey de Chrome en macOS"]

    c = navegador()
    opciones = c.post(A + "passkey/reto/").json()
    assert opciones["allowCredentials"] == [] and opciones["userVerification"] == "required"
    reto = c.cookies["webauthn"]
    assert (reto["path"], reto["httponly"]) == ("/api/v1/auth/passkey/", True)
    r = c.post(A + "passkey/", {"respuesta": autenticador.firmar(opciones)}, format="json")
    assert r.status_code == 200 and r.cookies["refresh"]
    assert Sesion.objects.filter(usuario=ana).latest("creada").factores == ["passkey"]
    c.cookies["webauthn"] = reto.value  # quien la copió: el reto ya no está en el servidor
    r = c.post(A + "passkey/", {"respuesta": autenticador.firmar(opciones)}, format="json")
    assert (r.status_code, r.json()["type"]) == (400, "passkey_no_valida")


def test_una_passkey_como_segundo_factor():
    ana = UsuarioFactory()
    activar_mfa(ana)
    autenticador = AutenticadorFalso()
    opciones = container.empezar_registro_passkey().ejecutar(EmpezarRegistroPasskeyInputDTO(ana.pk, ana.email, "Ana"))
    container.registrar_passkey().ejecutar(RegistrarPasskeyInputDTO(ana.pk, "Llave", autenticador.crear(opciones)))
    c = navegador()
    login(c, ana)
    assert c.get(A + "mfa/").json() == {"factores": ["totp", "passkey", "recuperacion"]}
    opciones = c.post(A + "mfa/reto/").json()
    assert len(opciones["allowCredentials"]) == 1  # solo las suyas
    r = c.post(A + "mfa/", {"factor": "passkey", "respuesta": autenticador.firmar(opciones)}, format="json")
    assert r.status_code == 200
    assert Sesion.objects.filter(usuario=ana).latest("creada").factores == ["contrasena", "passkey"]


# ── Sesiones ──


def test_ver_las_sesiones_y_cerrar_las_demas():
    ana = UsuarioFactory()
    portatil, movil_nav = navegador(CHROME_MAC), navegador(SAFARI_IPHONE)
    portatil = con_access(portatil, login(portatil, ana))
    movil = con_access(movil_nav, login(movil_nav, ana))
    sesiones = portatil.get(A + "sesiones/").json()
    assert {(s["dispositivo"], s["actual"]) for s in sesiones} == {("Chrome en macOS", True), ("Safari en iOS", False)}
    assert all(s["ip"] == "127.0.0.0/24" and s["factores"] == ["contrasena"] for s in sesiones)
    sid_movil = next(s["sid"] for s in sesiones if not s["actual"])
    assert portatil.post(A + "sesiones/cerrar-las-demas/").json() == {"cerradas": 1}
    assert movil.get(A + "me/").status_code == 401  # su access, rechazado ya (no a los 10 minutos)
    # y el servicio de estadísticas, que valida el access sin preguntar aquí, se entera por Kafka (el outbox)
    (aviso,) = EventoPendiente.objects.filter(topic="gastos.sesiones")
    assert (aviso.clave, aviso.tipo, aviso.valor["sid"]) == (sid_movil, "sesion.cerrada", sid_movil)
    assert movil_nav.post(A + "refresh/").status_code == 401  # y su refresh no renueva
    assert portatil.get(A + "me/").status_code == 200
    (actual,) = portatil.get(A + "sesiones/").json()
    assert portatil.delete(A + f"sesiones/{actual['sid']}/").status_code == 204  # cerrar la propia: salir
    assert portatil.get(A + "me/").status_code == 401


def test_cerrar_la_sesion_de_otro_no_se_puede():
    ana, luis = UsuarioFactory(), UsuarioFactory()
    entrar(ana)
    sid_de_ana = Sesion.objects.get(usuario=ana).sid
    r = entrar(luis).delete(A + f"sesiones/{sid_de_ana}/")
    assert r.status_code == 404 and Sesion.objects.get(sid=sid_de_ana).cerrada is None


def test_el_refresh_rota_pero_la_sesion_es_la_misma():
    ana = UsuarioFactory()
    c = navegador()
    login(c, ana)
    for _ in range(3):
        assert c.post(A + "refresh/").status_code == 200
    (sesion,) = Sesion.objects.filter(usuario=ana)
    assert sesion.refresh_jti and sesion.ultimo_uso > sesion.creada


def test_un_refresh_reutilizado_cierra_la_sesion(time_machine, django_capture_on_commit_callbacks):
    """RFC 9700 §4.14.2: un refresh ya rotado que vuelve lo tiene alguien más (lo ha copiado). La sesión se cierra:
    ni el ladrón ni el legítimo la renuevan (este vuelve a entrar), y llega un aviso."""
    ana = UsuarioFactory(email="ana@example.com")
    legitimo = navegador()
    login(legitimo, ana)
    robado = legitimo.cookies["refresh"].value
    assert legitimo.post(A + "refresh/").status_code == 200  # rota
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=5))
    ladron = navegador()
    ladron.cookies["refresh"] = robado
    with django_capture_on_commit_callbacks(execute=True):
        assert ladron.post(A + "refresh/").status_code == 401
    assert Sesion.objects.get(usuario=ana).cerrada is not None
    assert legitimo.post(A + "refresh/").status_code == 401
    assert "Hemos cerrado la sesión «Chrome en macOS»" in mail.outbox[-1].body


def test_dos_pestanas_a_la_vez_no_son_una_reutilizacion():
    """Dos pestañas de la SPA arrancan a la vez con la misma cookie: la que llega segunda trae el refresh que la otra
    acaba de rotar. Recibe un access, sin rotar (su navegador ya tiene la cookie nueva), y la sesión sigue."""
    ana = UsuarioFactory()
    pestana = navegador()
    login(pestana, ana)
    anterior = pestana.cookies["refresh"].value
    assert pestana.post(A + "refresh/").status_code == 200
    otra = navegador()
    otra.cookies["refresh"] = anterior
    r = otra.post(A + "refresh/")
    assert r.status_code == 200 and "access" in r.json() and "refresh" not in r.cookies
    assert Sesion.objects.get(usuario=ana).cerrada is None and pestana.post(A + "refresh/").status_code == 200


def test_en_la_base_de_datos_no_hay_refresh_tokens():
    """La sesión recuerda el jti de su refresh vigente, no el token: quien lea la base de datos (o un volcado) no
    tiene con qué renovar ninguna sesión. (Los tokens OAuth del módulo 90 se guardan con hash por lo mismo.)"""
    ana = UsuarioFactory()
    c = navegador()
    login(c, ana)
    c.post(A + "refresh/")
    refresh = c.cookies["refresh"].value
    assert Sesion.objects.get(usuario=ana).refresh_jti == RefreshToken(refresh)["jti"]
    with connection.cursor() as cursor:
        tablas = connection.introspection.table_names(cursor)
        assert not [t for t in tablas if t.startswith("token_blacklist")]
        for tabla in tablas:  # ninguna columna de texto de ninguna tabla contiene el refresh token
            columnas = [
                c.name for c in connection.introspection.get_table_description(cursor, tabla)
                if c.type_code in (25, 1043)  # text, varchar
            ]  # fmt: skip
            for columna in columnas:
                cursor.execute(f'SELECT 1 FROM "{tabla}" WHERE "{columna}" LIKE %s LIMIT 1', [f"%{refresh}%"])
                assert cursor.fetchone() is None, (tabla, columna)


def test_recuperar_la_contrasena_cierra_todas_las_sesiones(django_capture_on_commit_callbacks):
    """Quien recupera la contraseña suele creer que alguien más la tiene: las sesiones abiertas (las suyas y las de
    ese alguien) se cierran, y un email lo cuenta (con el enlace a las aplicaciones conectadas, que se conservan)."""
    ana = UsuarioFactory(email="ana@example.com")
    atacante = navegador()
    login(atacante, ana)
    q = parse_qs(urlsplit(crear_enlace(type(ana).objects.get(pk=ana.pk), "nueva-password")).query)
    datos = {"uid": q["uid"][0], "token": q["token"][0], "password": "otra-clave-larga-987"}
    with django_capture_on_commit_callbacks(execute=True):
        assert navegador().post(A + "recuperar-password/confirmar/", datos).status_code == 204
    assert atacante.post(A + "refresh/").status_code == 401
    assert not Sesion.objects.filter(usuario=ana, cerrada__isnull=True).exists()
    assert "/aplicaciones" in mail.outbox[-1].body


def test_una_sesion_sin_usarse_caduca(time_machine):
    """Una sesión abandonada no se queda «abierta» para siempre en «Sesiones»: la de la SPA caduca con su refresh (7
    días sin usarse); la del authorization server, con su sesión de Django (SESSION_COOKIE_AGE: 2 semanas)."""
    ana = UsuarioFactory()
    spa = entrar(ana)
    container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(ana.pk, Factor.CONTRASENA, Canal.AUTORIZACION))
    assert len(spa.get(A + "sesiones/").json()) == 2
    time_machine.move_to(datetime.now(UTC) + timedelta(days=8))
    assert [s["canal"] for s in entrar(ana).get(A + "sesiones/").json()] == ["spa", "autorizacion"]  # la nueva
    time_machine.move_to(datetime.now(UTC) + timedelta(days=7))
    assert [s["actual"] for s in entrar(ana).get(A + "sesiones/").json()] == [True]  # 15 días: solo la de ahora


def test_logout_cierra_la_sesion():
    ana = UsuarioFactory()
    c = navegador()
    login(c, ana)
    c.post(A + "logout/")
    assert Sesion.objects.get(usuario=ana).cerrada is not None


# ── Avisos ──


def test_aviso_por_email_al_entrar_desde_un_dispositivo_nuevo(django_capture_on_commit_callbacks):
    ana = UsuarioFactory(email="ana@example.com")
    portatil = navegador(CHROME_MAC)
    with django_capture_on_commit_callbacks(execute=True):
        login(portatil, ana)  # la primera vez: nada que avisar
        dispositivo = portatil.cookies["dispositivo"]
        assert (dispositivo["path"], dispositivo["httponly"], dispositivo["samesite"]) == ("/api/", True, "None")
        login(portatil, ana)  # el mismo navegador (trae su cookie): nada
        assert mail.outbox == []
        login(navegador(SAFARI_IPHONE), ana)
    (aviso,) = mail.outbox
    assert aviso.to == ["ana@example.com"] and aviso.subject == "Nuevo inicio de sesión en tu cuenta de Gastos"
    assert "Safari en iOS (red 127.0.0.0/24)" in aviso.body and "/sesiones" in aviso.body
```

Cerrar una sesión también cierra sus WebSocket abiertos (92b §16.5). Los tests van con los del *consumer*, en `notificaciones`, y entran por la API de verdad, para que el ticket lleve el `sid` de una sesión real:

```diff
diff --git a/backend/notificaciones/tests/infrastructure/websocket/test_consumers.py b/backend/notificaciones/tests/infrastructure/websocket/test_consumers.py
--- a/backend/notificaciones/tests/infrastructure/websocket/test_consumers.py
+++ b/backend/notificaciones/tests/infrastructure/websocket/test_consumers.py
@@ -91,2 +91,44 @@ async def test_si_le_quitan_de_un_hogar_se_cierra_para_reconectar():
     salida = await ws.receive_output()
     assert salida == {"type": "websocket.close", "code": 4000}
+
+
+def _entrar(usuario):
+    """Una sesión de la SPA de verdad (login por la API) y un ticket pedido con su access."""
+    from rest_framework.test import APIClient
+
+    navegador = APIClient()
+    r = navegador.post("/api/v1/auth/login/", {"email": usuario.email, "password": "clave-segura-123"})
+    navegador.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
+    return navegador
+
+
+def _ticket(navegador) -> str:
+    return navegador.post("/api/v1/notificaciones/ws-ticket/").json()["ticket"]
+
+
+async def test_cerrar_la_sesion_cierra_su_socket_y_no_los_demas():
+    """Módulo 92: el ticket se comprueba al conectar; después, el socket sigue abierto. Cerrar su sesión (aquí, con
+    «Cerrar las demás» desde otro dispositivo) lo cierra: un portátil olvidado deja de recibir los avisos."""
+    usuario = await sync_to_async(UsuarioFactory)()
+    portatil, movil = await sync_to_async(_entrar)(usuario), await sync_to_async(_entrar)(usuario)
+    ws_movil, conectado, _ = await conectar(ticket=await sync_to_async(_ticket)(movil))
+    assert conectado
+    await ws_movil.receive_json_from()
+    ws_portatil, _, _ = await conectar(ticket=await sync_to_async(_ticket)(portatil))
+    await ws_portatil.receive_json_from()
+
+    await sync_to_async(portatil.post)("/api/v1/auth/sesiones/cerrar-las-demas/")
+
+    assert await ws_movil.receive_output() == {"type": "websocket.close", "code": 4401}
+    assert await ws_portatil.receive_nothing()  # el de la sesión que sigue abierta, igual
+    await ws_portatil.disconnect()
+
+
+async def test_un_ticket_de_una_sesion_ya_cerrada_no_abre_el_socket():
+    """Cerrada en los 30 s entre pedir el ticket y conectar: el aviso a su grupo llegó antes que el socket."""
+    usuario = await sync_to_async(UsuarioFactory)()
+    portatil, movil = await sync_to_async(_entrar)(usuario), await sync_to_async(_entrar)(usuario)
+    ticket = await sync_to_async(_ticket)(movil)
+    await sync_to_async(portatil.post)("/api/v1/auth/sesiones/cerrar-las-demas/")
+    ws, _, _ = await conectar(ticket=ticket)
+    assert await ws.receive_output() == {"type": "websocket.close", "code": 4401}
```

**Las cuatro puertas.** El test más importante del módulo: con el MFA activo, ninguna puerta abre una sesión con el primer factor solo, y con el segundo, todas. Incluye el flujo OAuth (un `/authorize` con la sesión del *authorization server*), el ID token con `amr`, `acr` y `auth_time`, la sesión de Django que sigue a la de Gastos (y que, al salir, la cierra) y `acr_values`.

```python
# backend/usuarios/tests/infrastructure/test_puertas.py
"""Ninguna puerta se salta el segundo factor (módulo 92).

Hay CUATRO sitios donde se abre una sesión: contraseña y proveedor, en la SPA y en el authorization server (módulos
90 y 91). Y un camino que depende de una de ellas: el flujo OAuth (/authorize da codes a quien tenga la sesión del
authorization server). Con el MFA activo, ninguno da nada sin el segundo factor; y completándolo, todos.
"""

from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
import pytest
from django.test import Client

from conftest import UsuarioFactory
from oauth.tests.infrastructure.flujo import (
    canjear,
    con_sesion,
    consentir,
    peticion,
    pkce,
    refrescar,
    registrar,
    vuelta,
)
from usuarios.models import IdentidadExterna, Sesion
from usuarios.tests.infrastructure.api.v1.test_social_api import SPA, login_google
from usuarios.tests.infrastructure.ayudas_mfa import A, activar_mfa, codigo

pytestmark = pytest.mark.django_db
AUTORIZAR = "/api/oauth/authorize/"


@pytest.fixture
def ana(proveedores):
    """Con contraseña, con su Google vinculado y con el MFA activo."""
    ana = UsuarioFactory(email="ana@example.com")
    IdentidadExterna.objects.create(usuario=ana, proveedor="google", sub="sub-ana", email="ana@gmail.com")
    ana.secreto, ana.codigos = activar_mfa(ana)
    registrar()  # gastos-cli
    return ana


def siguiente() -> str:
    """Una petición de autorización del CLI (lo que lleva el `next` del login del authorization server)."""
    return AUTORIZAR + "?" + urlencode(peticion(pkce()[1]))


def destino(r) -> tuple[str, dict]:
    assert r.status_code == 302, r.content[:300]
    partes = urlsplit(r["Location"])
    return partes.path, {k: v[0] for k, v in parse_qs(partes.query).items()}


# ── Las cuatro puertas, con el primer factor y nada más ──


def spa_contrasena(navegador, ana, proveedores):
    r = navegador.post(
        A + "login/", {"email": ana.email, "password": "clave-segura-123"}, content_type="application/json"
    )
    assert r.status_code == 200 and "access" not in r.json() and "refresh" not in r.cookies
    return "spa", "contrasena"


def spa_proveedor(navegador, ana, proveedores):
    r = login_google(navegador, proveedores.google, sub="sub-ana")
    assert destino(r) == ("/login/segundo-factor", {"volver": "/"}) and "refresh" not in r.cookies
    return "spa", "proveedor"


def as_contrasena(navegador, ana, proveedores):
    r = navegador.post(
        "/api/oauth/login/?" + urlencode({"next": siguiente()}), {"username": ana.email, "password": "clave-segura-123"}
    )
    assert destino(r)[0] == "/api/oauth/segundo-factor/"
    return "autorizacion", "contrasena"


def as_proveedor(navegador, ana, proveedores):
    ida = navegador.get(f"{A}social/google/entrar/", {"para": "autorizar", "volver": siguiente()})["Location"]
    r = vuelta_social(navegador, proveedores, ida)
    assert r["Location"].startswith(f"{SPA}/api/oauth/segundo-factor/?next=")
    return "autorizacion", "proveedor"


def vuelta_social(navegador, proveedores, ida):
    from usuarios.tests.infrastructure.api.v1.test_social_api import vuelta as vuelta_del_proveedor

    return vuelta_del_proveedor(navegador, "google", proveedores.google.autorizar(ida, sub="sub-ana"))


PUERTAS = [spa_contrasena, spa_proveedor, as_contrasena, as_proveedor]


@pytest.mark.parametrize("puerta", PUERTAS, ids=lambda p: p.__name__)
def test_ninguna_puerta_abre_una_sesion_sin_el_segundo_factor(ana, proveedores, puerta):
    navegador = Client()
    puerta(navegador, ana, proveedores)
    assert not Sesion.objects.filter(usuario=ana).exists()  # ninguna sesión de Gastos…
    assert navegador.post(A + "refresh/").status_code == 401  # …ni refresh de la SPA…
    _, challenge = pkce()
    r = navegador.get(AUTORIZAR, peticion(challenge))  # …ni la del authorization server: /authorize no da codes…
    assert destino(r)[0] == "/api/oauth/login/"


@pytest.mark.parametrize("puerta", PUERTAS, ids=lambda p: p.__name__)
def test_con_el_segundo_factor_todas_abren_su_sesion(ana, proveedores, puerta):
    navegador = Client()
    canal, primero = puerta(navegador, ana, proveedores)
    if canal == "spa":
        r = navegador.post(
            A + "mfa/", {"factor": "totp", "codigo": codigo(ana.secreto)}, content_type="application/json"
        )
        assert r.status_code == 200 and r.cookies["refresh"]
    else:
        r = navegador.post("/api/oauth/segundo-factor/", {"codigo": codigo(ana.secreto), "next": siguiente()})
        assert destino(r)[0] == AUTORIZAR
        assert navegador.get(AUTORIZAR, peticion(pkce()[1])).status_code == 200  # el consentimiento
    sesion = Sesion.objects.get(usuario=ana)
    assert (sesion.canal, sorted(sesion.factores)) == (canal, sorted([primero, "totp"]))


def test_el_segundo_factor_del_authorization_server_con_un_codigo_de_recuperacion(ana):
    navegador = Client()
    as_contrasena(navegador, ana, None)
    pagina = navegador.get("/api/oauth/segundo-factor/", {"next": siguiente()})
    assert pagina.status_code == 200 and "código de recuperación" in pagina.content.decode()
    r = navegador.post("/api/oauth/segundo-factor/", {"factor": "totp", "codigo": "000000", "next": siguiente()})
    assert r.status_code == 400 and "El código no es correcto" in r.content.decode()
    datos = {"factor": "recuperacion", "codigo": ana.codigos[0], "next": siguiente()}
    assert destino(navegador.post("/api/oauth/segundo-factor/", datos))[0] == AUTORIZAR


def test_el_segundo_factor_del_authorization_server_solo_vuelve_a_si_mismo(ana):
    for i, fuera in enumerate(("https://otra.example/", "//otra.example/", "/api/v1/auth/me/")):
        navegador = Client()
        as_contrasena(navegador, ana, None)
        datos = {"factor": "recuperacion", "codigo": ana.codigos[i], "next": fuera}
        assert destino(navegador.post("/api/oauth/segundo-factor/", datos))[0] == "/api/oauth/login/"


# ── El ID token cuenta cómo se autenticó ──


def test_el_id_token_lleva_amr_acr_y_auth_time_de_la_autenticacion_real(ana):
    navegador = Client()
    as_contrasena(navegador, ana, None)
    navegador.post("/api/oauth/segundo-factor/", {"codigo": codigo(ana.secreto), "next": siguiente()})
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge, scope="openid gastos:leer")))["code"]
    tokens = canjear(code, verifier).json()
    claims = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    momento = int(Sesion.objects.get(usuario=ana).autenticada.timestamp())
    assert (claims["amr"], claims["acr"], claims["auth_time"]) == (["mfa", "otp", "pwd"], "urn:gastos:acr:mfa", momento)
    # Un ID token renovado (con el refresh) cuenta la misma autenticación: la que dio el acceso
    renovado = jwt.decode(refrescar(tokens["refresh_token"]).json()["id_token"], options={"verify_signature": False})
    assert (renovado["amr"], renovado["auth_time"]) == (claims["amr"], claims["auth_time"])


def test_sin_mfa_el_id_token_dice_un_factor():
    luis = UsuarioFactory(email="luis@example.com")
    registrar()
    navegador = Client()
    navegador.post("/api/oauth/login/", {"username": luis.email, "password": "clave-segura-123"})
    verifier, challenge = pkce()
    code = vuelta(consentir(navegador, peticion(challenge, scope="openid")))["code"]
    claims = jwt.decode(canjear(code, verifier).json()["id_token"], options={"verify_signature": False})
    assert (claims["amr"], claims["acr"]) == (["pwd"], "urn:gastos:acr:1fa")


def test_el_discovery_anuncia_amr_y_acr():
    datos = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert datos["acr_values_supported"] == ["urn:gastos:acr:1fa", "urn:gastos:acr:mfa"]
    assert {"amr", "acr", "auth_time"} <= set(datos["claims_supported"])


# ── La sesión del authorization server sigue a la de Gastos ──


def test_cerrar_la_sesion_del_authorization_server_desde_la_spa():
    luis = UsuarioFactory(email="luis@example.com")
    registrar()
    navegador = Client()
    navegador.post("/api/oauth/login/", {"username": luis.email, "password": "clave-segura-123"})
    assert navegador.get(AUTORIZAR, peticion(pkce()[1])).status_code == 200
    spa = Client()
    access = spa.post(
        A + "login/", {"email": luis.email, "password": "clave-segura-123"}, content_type="application/json"
    )
    cabecera = {"HTTP_AUTHORIZATION": f"Bearer {access.json()['access']}"}
    sesiones = spa.get(A + "sesiones/", **cabecera).json()
    assert {s["canal"] for s in sesiones} == {"spa", "autorizacion"}
    assert spa.post(A + "sesiones/cerrar-las-demas/", **cabecera).json() == {"cerradas": 1}
    assert destino(navegador.get(AUTORIZAR, peticion(pkce()[1])))[0] == "/api/oauth/login/"  # ya no da acceso


def test_una_sesion_de_django_sin_sesion_de_gastos_no_vale():
    """La de antes del módulo 92 (o una abierta sin pasar por IniciarSesionUseCase): fuera, al login."""
    luis = UsuarioFactory()
    registrar()
    navegador = Client()
    navegador.force_login(luis)
    assert destino(navegador.get(AUTORIZAR, peticion(pkce()[1])))[0] == "/api/oauth/login/"


def test_salir_del_authorization_server_cierra_su_sesion_de_gastos():
    """«¿No eres tú?» (o volver a entrar con prompt=login): la sesión de Gastos de ese navegador, cerrada también.
    Si no, seguiría «abierta» en «Sesiones» sin que nadie pudiera usarla."""
    luis = UsuarioFactory(email="luis@example.com")
    registrar()
    navegador = Client()
    navegador.post("/api/oauth/login/", {"username": luis.email, "password": "clave-segura-123"})
    assert Sesion.objects.filter(usuario=luis, cerrada__isnull=True).count() == 1
    assert navegador.post("/api/oauth/salir/").status_code == 302
    assert not Sesion.objects.filter(usuario=luis, cerrada__isnull=True).exists()
    navegador.post("/api/oauth/login/", {"username": luis.email, "password": "clave-segura-123"})
    navegador.get(AUTORIZAR, peticion(pkce()[1], prompt="login"))  # volver a entrar: la de antes, cerrada
    assert not Sesion.objects.filter(usuario=luis, cerrada__isnull=True).exists()


# ── acr_values: el cliente pide el multifactor (OIDC Core §3.1.2.1) ──


def test_con_acr_values_mfa_una_sesion_de_un_factor_vuelve_a_entrar(ana):
    """Una sesión abierta antes de activar el MFA es de un factor: con acr_values=urn:gastos:acr:mfa, otra vez al
    login (que ahora pide el segundo factor). Con la sesión de dos factores, la pantalla de consentimiento."""
    luis = UsuarioFactory(email="luis@example.com")
    navegador = con_sesion(luis)  # un factor
    activar_mfa(luis)
    mfa = {"acr_values": "urn:gastos:acr:mfa"}
    path, datos = destino(navegador.get(AUTORIZAR, peticion(pkce()[1], **mfa)))
    assert path == "/api/oauth/login/" and "acr_values=urn" in datos["next"]  # la petición sigue pidiéndolo
    assert not Sesion.objects.filter(usuario=luis, cerrada__isnull=True).exists()  # la de un factor, cerrada
    # Con dos factores, sí
    as_contrasena(navegador, ana, None)
    navegador.post("/api/oauth/segundo-factor/", {"codigo": codigo(ana.secreto), "next": siguiente()})
    assert navegador.get(AUTORIZAR, peticion(pkce()[1], **mfa)).status_code == 200


def test_con_acr_values_mfa_y_sin_segundo_factor_login_required():
    """Una cuenta sin TOTP no puede dar una sesión de dos factores en estas páginas: login_required, sin pantallas."""
    luis = UsuarioFactory(email="luis@example.com")
    registrar()
    navegador = con_sesion(luis)
    r = navegador.get(AUTORIZAR, peticion(pkce()[1], acr_values="urn:gastos:acr:mfa"))
    assert vuelta(r)["error"] == "login_required"
    assert navegador.get(AUTORIZAR, peticion(pkce()[1])).status_code == 200  # sin pedirlo, como siempre
```

> 💡 Si hiciste el ejercicio 3 del módulo 90 (*device flow*), sus páginas también cuelgan de la sesión del *authorization server*: añade al final de `test_ninguna_puerta_abre_una_sesion_sin_el_segundo_factor` la misma comprobación para `/device/`:
>
> ```python
>     assert destino(navegador.get("/api/oauth/device/"))[0] == "/api/oauth/login/"  # …ni el device flow
> ```

### 20.5 *Contract tests*

Los *fakes* y los *adapters*, con los mismos tests (módulo 88). Si un *fake* acepta algo que el *adapter* rechaza (un código de recuperación dos veces, un reto que ya se consumió), los tests de aplicación mentirían.

```diff
diff --git a/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py b/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
--- a/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
+++ b/backend/usuarios/tests/infrastructure/database/repositories/test_command_repositories.py
@@ -1,12 +1,25 @@
-"""Contract tests de las cuentas (módulos 88 y 91): Django auth y los fakes, los mismos tests."""
+"""Contract tests de las cuentas (módulos 88, 91 y 92): Django auth y los fakes, los mismos tests."""
+
+from datetime import UTC, datetime
+from types import SimpleNamespace
 
 import pytest
 
+from usuarios.domain.bo.passkey import Passkey
+from usuarios.domain.bo.segundo_factor import SegundoFactor
+from usuarios.domain.enums.canal import Canal
 from usuarios.domain.enums.estado_cuenta import EstadoCuenta
+from usuarios.domain.enums.estado_renovacion import EstadoRenovacion
+from usuarios.domain.enums.factor import Factor
 from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.enums.proveedor import Proveedor
 from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
 from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
+from usuarios.domain.exceptions.passkey_no_encontrada_exception import PasskeyNoEncontradaException
 from usuarios.domain.exceptions.proveedor_ya_vinculado_exception import ProveedorYaVinculadoException
+from usuarios.domain.exceptions.sesion_no_encontrada_exception import SesionNoEncontradaException
+from usuarios.domain.vo.autenticacion import Autenticacion
+from usuarios.domain.vo.contexto import Contexto
+from usuarios.domain.vo.login_pendiente import LoginPendiente
 from usuarios.domain.vo.perfil_externo import PerfilExterno
 from usuarios.domain.vo.transaccion_social import TransaccionSocial
@@ -15,7 +28,5 @@ from usuarios.infrastructure.auth.politica_de_contrasenas_django import Politica
 from usuarios.infrastructure.cache.transacciones_en_cache import TransaccionesEnCache
 from usuarios.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM
-from usuarios.infrastructure.database.repositories.identidad_command_repository_orm import (
-    IdentidadCommandRepositoryORM,
-)
+from usuarios.infrastructure.database.repositories.identidad_command_repository_orm import IdentidadCommandRepositoryORM
 from usuarios.tests.fakes.cuenta_command_repository_fake import CuentaCommandRepositoryFake
 from usuarios.tests.fakes.enlaces_fake import EnlacesFake
@@ -102,2 +113,177 @@ def test_transacciones_de_un_solo_uso(social):
     assert transacciones.consumir(clave) == t
     assert transacciones.consumir(clave) is None
+
+
+# ── Módulo 92 ──
+
+
+@pytest.fixture(params=["memoria", "orm"])
+def mfa(request):
+    if request.param == "memoria":
+        from usuarios.tests.fakes.codigos_de_recuperacion_fake import CodigosDeRecuperacionFake
+        from usuarios.tests.fakes.passkey_command_repository_fake import PasskeyCommandRepositoryFake
+        from usuarios.tests.fakes.pendientes_fake import PendientesFake
+        from usuarios.tests.fakes.retos_fake import RetosFake
+        from usuarios.tests.fakes.segundo_factor_command_repository_fake import SegundoFactorCommandRepositoryFake
+        from usuarios.tests.fakes.sesiones_fake import SesionesFake
+
+        return SimpleNamespace(
+            cuentas=CuentaCommandRepositoryFake(), segundos=SegundoFactorCommandRepositoryFake(), codigos=CodigosDeRecuperacionFake(),
+            passkeys=PasskeyCommandRepositoryFake(), sesiones=SesionesFake(), pendientes=PendientesFake(), retos=RetosFake(),
+        )  # fmt: skip
+    request.getfixturevalue("db")
+    from usuarios.infrastructure.cache.pendientes_en_cache import PendientesEnCache
+    from usuarios.infrastructure.cache.retos_en_cache import RetosEnCache
+    from usuarios.infrastructure.database.repositories.passkey_command_repository_orm import PasskeyCommandRepositoryORM
+    from usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm import (
+        SegundoFactorCommandRepositoryORM,
+    )
+    from usuarios.infrastructure.database.services.codigos_de_recuperacion_orm import CodigosDeRecuperacionORM
+    from usuarios.infrastructure.database.services.sesiones_orm import SesionesORM
+
+    return SimpleNamespace(
+        cuentas=CuentaCommandRepositoryORM(), segundos=SegundoFactorCommandRepositoryORM(), codigos=CodigosDeRecuperacionORM(), passkeys=PasskeyCommandRepositoryORM(),
+        sesiones=SesionesORM(), pendientes=PendientesEnCache(), retos=RetosEnCache(),
+    )  # fmt: skip
+
+
+def test_segundos_factores(mfa):
+    ana = mfa.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")
+    vacio = mfa.segundos.de(ana)
+    assert (vacio.usuario_id, vacio.secreto, vacio.activo, vacio.fallos) == (ana, None, False, 0)
+    momento = datetime(2026, 10, 23, 10, 0, tzinfo=UTC)
+    mfa.segundos.guardar(SegundoFactor(ana, "JBSWY3DPEHPK3PXP", True, 7, 5, momento))
+    leido = mfa.segundos.de(ana, bloquear=True)
+    assert (leido.secreto, leido.activo, leido.ultimo_paso, leido.fallos, leido.bloqueado_hasta) == (
+        "JBSWY3DPEHPK3PXP", True, 7, 5, momento
+    )  # fmt: skip
+    leido.secreto = "OTRO"  # una copia: cambiarla no cambia lo guardado
+    assert mfa.segundos.de(ana).secreto == "JBSWY3DPEHPK3PXP"
+
+
+def test_codigos_de_recuperacion(mfa):
+    ana = mfa.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")
+    codigos = mfa.codigos.generar(ana)
+    assert len(set(codigos)) == 10 and mfa.codigos.quedan(ana) == 10
+    assert mfa.codigos.usar(ana, codigos[3]) and not mfa.codigos.usar(ana, codigos[3])
+    assert not mfa.codigos.usar(ana, "inventado") and mfa.codigos.quedan(ana) == 9
+    mfa.codigos.borrar(ana)
+    assert mfa.codigos.quedan(ana) == 0
+
+
+def test_passkeys(mfa):
+    ana = mfa.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")
+    luis = mfa.cuentas.crear_verificada(email="luis@gmail.com", nombre="Luis", apellidos="")
+    passkey = Passkey(ana, b"cred-1", b"clave", 0, "Portátil", transportes=("internal",))
+    mfa.passkeys.guardar(passkey)
+    assert passkey.id is not None
+    assert mfa.passkeys.por_credencial(b"cred-1").nombre == "Portátil" and mfa.passkeys.por_credencial(b"x") is None
+    passkey.contador, passkey.sincronizada = 4, True
+    mfa.passkeys.guardar(passkey)
+    (guardada,) = mfa.passkeys.de_usuario(ana)
+    assert (guardada.contador, guardada.sincronizada, guardada.transportes) == (4, True, ("internal",))
+    assert mfa.passkeys.manija(ana) == mfa.passkeys.manija(ana) != mfa.passkeys.manija(luis)  # fija por cuenta
+    assert mfa.passkeys.usuario_de_manija(mfa.passkeys.manija(ana)) == ana
+    with pytest.raises(PasskeyNoEncontradaException):
+        mfa.passkeys.borrar(luis, passkey.id)  # no es suya
+    assert mfa.passkeys.borrar(ana, passkey.id) == "Portátil" and mfa.passkeys.de_usuario(ana) == []
+
+
+def test_sesiones(mfa):
+    ana = mfa.cuentas.crear_verificada(email="ana@gmail.com", nombre="Ana", apellidos="")
+    luis = mfa.cuentas.crear_verificada(email="luis@gmail.com", nombre="Luis", apellidos="")
+    momento = datetime(2026, 10, 23, 10, 0, tzinfo=UTC)
+    autenticacion = Autenticacion(frozenset({Factor.CONTRASENA}), momento)
+    portatil = mfa.sesiones.abrir(usuario_id=ana, canal=Canal.SPA, autenticacion=autenticacion,
+                                  contexto=Contexto("Chrome", "83.45.120.17", "cookie-portatil"))  # fmt: skip
+    movil = mfa.sesiones.abrir(usuario_id=ana, canal=Canal.AUTORIZACION, autenticacion=autenticacion,
+                               contexto=Contexto("Safari", "91.2.3.4", "cookie-movil"))  # fmt: skip
+    assert mfa.sesiones.autenticacion(portatil) == autenticacion and mfa.sesiones.autenticacion("no-existe") is None
+    assert mfa.sesiones.dispositivo_conocido(ana, "cookie-movil") and not mfa.sesiones.dispositivo_conocido(
+        luis, "cookie-movil"
+    )
+    assert mfa.sesiones.cuantas(ana) == 2 and mfa.sesiones.cuantas(luis) == 0
+    nueva = autenticacion.con(Factor.TOTP, momento)
+    mfa.sesiones.reautenticada(portatil, nueva)
+    assert mfa.sesiones.autenticacion(portatil) == nueva
+    mfa.sesiones.refresh_emitido(portatil, "jti-1")
+    rotar = mfa.sesiones.rotar
+    assert rotar(portatil, presentado="jti-1", nuevo="jti-2", contexto=Contexto()).estado is EstadoRenovacion.ROTADA
+    # el mismo, un instante después (otra pestaña): no rota; uno que nunca fue el vigente, reutilizado
+    assert rotar(portatil, presentado="jti-1", nuevo="x", contexto=Contexto()).estado is EstadoRenovacion.CONCURRENTE
+    robado = rotar(portatil, presentado="jti-0", nuevo="y", contexto=Contexto())
+    assert (robado.estado, robado.usuario_id, robado.descripcion) == (EstadoRenovacion.REUTILIZADA, ana, "Navegador")
+    assert rotar(portatil, presentado="jti-2", nuevo="jti-3", contexto=Contexto()).estado is EstadoRenovacion.ROTADA
+    with pytest.raises(SesionNoEncontradaException):
+        mfa.sesiones.cerrar(luis, portatil)  # no es suya
+    assert mfa.sesiones.cerrar_las_demas(ana, portatil) == 1
+    assert mfa.sesiones.autenticacion(movil) is None
+    assert rotar(movil, presentado="", nuevo="j", contexto=Contexto()).estado is EstadoRenovacion.CERRADA
+    mfa.sesiones.cerrar(ana, portatil)
+    with pytest.raises(SesionNoEncontradaException):
+        mfa.sesiones.cerrar(ana, portatil)  # ya cerrada
+    assert mfa.sesiones.cuantas(ana) == 2  # cerradas, pero existieron: el dispositivo sigue siendo conocido
+
+
+def test_logins_pendientes_y_retos(mfa):
+    clave = mfa.pendientes.guardar(LoginPendiente(7, Factor.CONTRASENA, Canal.SPA, volver="/hogares"))
+    assert mfa.pendientes.leer(clave) == LoginPendiente(7, Factor.CONTRASENA, Canal.SPA, volver="/hogares")
+    for _ in range(5):
+        assert mfa.pendientes.intento(clave)
+    assert mfa.pendientes.leer(clave).intentos == 5
+    assert not mfa.pendientes.intento(clave)  # el sexto: ya no quedan, y se acabó
+    assert mfa.pendientes.leer(clave) is None and mfa.pendientes.consumir(clave) is None
+    otra = mfa.pendientes.guardar(LoginPendiente(7, Factor.PROVEEDOR, Canal.AUTORIZACION))
+    assert mfa.pendientes.consumir(otra).primero == Factor.PROVEEDOR and mfa.pendientes.consumir(otra) is None
+
+    mfa.retos.guardar("entrar:abc", b"reto")
+    assert mfa.retos.consumir("entrar:otro") is None
+    assert mfa.retos.consumir("entrar:abc") == b"reto" and mfa.retos.consumir("entrar:abc") is None
+
+
+def test_los_intentos_en_paralelo_no_pasan_de_cinco(monkeypatch):
+    # Peticiones a la vez con la misma clave: todas leen antes de que ninguna escriba (la lectura, lenta a propósito).
+    # Con "leer, sumar uno y escribir" pasaban todas; con INCR, 5 y ni una más
+    import threading
+    import time as tiempo
+    from concurrent.futures import ThreadPoolExecutor
+
+    from django.core.cache import cache as cache_de_verdad
+
+    from usuarios.infrastructure.cache import pendientes_en_cache
+    from usuarios.infrastructure.cache.pendientes_en_cache import PendientesEnCache
+
+    class CacheLenta:
+        def __getattr__(self, nombre):
+            return getattr(cache_de_verdad, nombre)
+
+        def get(self, *args, **kwargs):
+            valor = cache_de_verdad.get(*args, **kwargs)
+            tiempo.sleep(0.05)  # todas las peticiones han leído antes de que la primera escriba
+            return valor
+
+    pendientes = PendientesEnCache()
+    clave = pendientes.guardar(LoginPendiente(7, Factor.CONTRASENA, Canal.SPA))
+    monkeypatch.setattr(pendientes_en_cache, "cache", CacheLenta())
+    inicio = threading.Barrier(20)
+
+    def a_la_vez(_):
+        inicio.wait()
+        return pendientes.intento(clave)
+
+    with ThreadPoolExecutor(max_workers=20) as hilos:
+        assert list(hilos.map(a_la_vez, range(20))).count(True) == LoginPendiente.MAX_INTENTOS
+
+
+@pytest.mark.django_db
+def test_bloquear_el_segundo_factor_de_una_cuenta_sin_mfa_bloquea_una_fila():
+    # Sin fila, FOR UPDATE no espera a nadie: los fallos en paralelo del step-up con contraseña contarían como uno
+    from usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm import (
+        SegundoFactorCommandRepositoryORM,
+    )
+    from usuarios.models import SegundoFactor as FilaSegundoFactor
+
+    luis = CuentaCommandRepositoryORM().crear_verificada(email="luis@gmail.com", nombre="Luis", apellidos="")
+    vacio = SegundoFactorCommandRepositoryORM().de(luis, bloquear=True)
+    assert (vacio.activo, vacio.fallos, vacio.secreto) == (False, 0, None)  # sigue sin MFA…
+    assert FilaSegundoFactor.objects.filter(usuario_id=luis).count() == 1  # …pero hay una fila que bloquear
```

### 20.6 La contraprueba

Como en los módulos 90 y 91: un *script* que quita cada defensa **una a una** (cambia una línea del código), ejecuta los tests que deberían detectarlo y comprueba que **fallan**. Si alguno no falla, esa defensa no tiene test. Lo deja todo como estaba al terminar.

```python
# contraprueba.py
"""Contraprueba del módulo 92: quita cada defensa del MFA, las passkeys, el step-up y las sesiones (una a una) y
comprueba que su test FALLA. Luego lo deja todo como estaba.

Uso, desde la raíz del repositorio (con la base de datos de los tests disponible, como para pytest):
    python3 contraprueba.py [filtro]          p. ej. python3 contraprueba.py WebAuthn
Los casos "ej…" necesitan el commit de los ejercicios; sin él, se saltan.
"""

import os
import subprocess
import sys

B = os.path.abspath(os.environ.get("GASTOS_BACKEND", "backend"))
T = "usuarios/tests/"
API = T + "infrastructure/api/v1/test_mfa_api.py::"
PUERTAS = T + "infrastructure/test_puertas.py"
WA = T + "infrastructure/mfa/test_webauthn_duo.py::"
TOTP = T + "infrastructure/mfa/test_totp_pyotp.py::"
UA = "usuarios/application/"
INICIAR = UA + "iniciar_sesion_use_case/iniciar_sesion_use_case.py"
SEGUNDO = UA + "completar_segundo_factor_use_case/completar_segundo_factor_use_case.py"
COMPROBAR = UA + "shared/comprobar_factor.py"
APERTURA = UA + "shared/apertura_de_sesion.py"
ENTRAR_PASSKEY = UA + "entrar_con_passkey_use_case/entrar_con_passkey_use_case.py"
RECUPERAR = UA + "confirmar_recuperacion_use_case/confirmar_recuperacion_use_case.py"
UD = "usuarios/domain/"
SEGUNDO_FACTOR = UD + "bo/segundo_factor.py"
AUTENTICACION = UD + "vo/autenticacion.py"
SESIONES_DJANGO = "usuarios/infrastructure/api/sessions/sesion_de_django.py"
PERSISTENCIA = "usuarios/infrastructure/database/services/sesiones_orm.py"
CODIGOS = "usuarios/infrastructure/database/services/codigos_de_recuperacion_orm.py"
WEBAUTHN = "usuarios/infrastructure/mfa/webauthn_duo.py"
AUTORIZAR = "oauth/infrastructure/web/views/autorizar_view.py"


def _buscar(carpeta, test):
    """La ruta del archivo de tests que define `test` (los tests de los use cases y del dominio van uno por use case
    u objeto: no hace falta saber en cuál está cada uno)."""
    for raiz, _, archivos in sorted(os.walk(os.path.join(B, carpeta))):
        for archivo in sorted(archivos):
            ruta = os.path.join(raiz, archivo)
            if archivo.startswith("test_") and archivo.endswith(".py") and f"def {test}(" in open(ruta).read():
                return f"{os.path.relpath(ruta, B)}::{test}"
    return f"{carpeta}{test}"  # (no existe: pytest dirá "not found")


def APP(test):
    return _buscar(T + "application/", test)


def DOM(test):
    return _buscar(T + "domain/", test)


def INF(test):
    return _buscar(T + "infrastructure/", test)


def BO(test):
    return _buscar("backoffice/tests/", test)


# (qué se quita, [(archivo, texto original, texto sin la defensa)…], tests que deben fallar). El texto original puede
# ser una tupla: el que esté (el del cuerpo del módulo o el de después de los ejercicios)
CASOS = [
    (
        "IniciarSesion: el segundo factor (las cuatro puertas)",
        [(INICIAR, "        if exige_segundo_factor(entrada.factor, mfa_activo=", "        if False and exige_segundo_factor(entrada.factor, mfa_activo=")],
        [PUERTAS + "::test_ninguna_puerta_abre_una_sesion_sin_el_segundo_factor"],
    ),
    (
        "el MFA del proveedor no cuenta",
        [(UD + "services/factores.py", "primero in (Factor.CONTRASENA, Factor.PROVEEDOR)", "primero in (Factor.CONTRASENA,)")],
        [PUERTAS + "::test_ninguna_puerta_abre_una_sesion_sin_el_segundo_factor"],
    ),
    (
        "contraseña + proveedor no son dos factores",
        [(AUTENTICACION, "return bool(self.factores & PRIMEROS_FACTORES) and bool(self.factores & SEGUNDOS_FACTORES)",
          "return len(self.factores) > 1")],
        [DOM("test_amr_y_acr_dicen_como_se_autentico")],
    ),
    (
        "TOTP: un código, una vez",
        [(SEGUNDO_FACTOR, "if self.ultimo_paso is not None and paso <= self.ultimo_paso:", "if False:")],
        [APP("test_el_mismo_codigo_no_vale_dos_veces")],
    ),
    (
        "TOTP: ±1 paso, no más",
        [("usuarios/infrastructure/mfa/totp_pyotp.py", "for paso in (actual - 1, actual, actual + 1):", "for paso in range(actual - 3, actual + 4):")],
        [TOTP + "test_el_codigo_vale_en_su_paso_y_en_los_de_al_lado"],
    ),
    (
        "el fallo se guarda (fuera de la excepción)",
        [(COMPROBAR, "            aviso = segundo.anotar_fallo(self.reloj.ahora())\n            self.segundos.guardar(segundo)\n", "            raise\n")],
        [APP("test_los_fallos_bloquean_la_cuenta_aunque_se_empiece_de_nuevo"), API + "test_cinco_fallos_bloquean_el_segundo_factor_de_la_cuenta"],
    ),
    (
        "bloqueo progresivo de la cuenta",
        [(COMPROBAR, "        segundo.exigir_desbloqueado(self.reloj.ahora())  # SegundoFactorBloqueadoException: ni se mira el código\n", "")],
        [APP("test_los_fallos_bloquean_la_cuenta_aunque_se_empiece_de_nuevo"), API + "test_cinco_fallos_bloquean_el_segundo_factor_de_la_cuenta"],
    ),
    (
        "5 intentos por login pendiente (contados antes)",
        [(SEGUNDO, "        if not self.pendientes.intento(entrada.clave):\n            raise LoginPendienteNoValidoException()\n", "")],
        [APP("test_cinco_intentos_por_login_y_vuelta_a_la_contrasena"), APP("test_si_el_fallo_no_se_puede_guardar_cuenta_como_bloqueo")],
    ),
    (
        "la espera, sin desbordar",
        [(UD + "services/bloqueo_progresivo.py", "2 ** min(tramos - 1, 6)", "2 ** (tramos - 1)")],
        [DOM("test_espera_tras_no_desborda_con_ningun_numero_de_fallos")],
    ),
    (
        "el techo: bloqueado hasta recuperar la cuenta",
        [(SEGUNDO_FACTOR, "        if self.fallos >= TECHO_DE_FALLOS:\n            raise SegundoFactorBloqueadoHastaRecuperarException()\n", "")],
        [DOM("test_el_techo_bloquea_hasta_recuperar_la_cuenta_y_avisa"),
         API + "test_tras_el_techo_de_fallos_solo_se_desbloquea_recuperando_la_cuenta"],
    ),
    (
        "aviso por email de los fallos seguidos",
        [(COMPROBAR, "            if aviso is not None:  #", "            if False:  #")],
        [APP("test_los_fallos_bloquean_la_cuenta_aunque_se_empiece_de_nuevo"),
         API + "test_tras_el_techo_de_fallos_solo_se_desbloquea_recuperando_la_cuenta"],
    ),
    (
        "fail closed: un fallo sin guardar es un bloqueo",
        [(UA + "shared/fallo_cerrado.py", "        raise SegundoFactorBloqueadoException(segundos=60) from error\n", "        raise\n")],
        [APP("test_si_el_fallo_no_se_puede_guardar_cuenta_como_bloqueo")],
    ),
    (
        "el login pendiente, una vez",
        [(SEGUNDO, "        if self.pendientes.consumir(entrada.clave) is None:", "        if False:")],
        [APP("test_el_login_pendiente_vale_una_vez")],
    ),
    (
        "el login pendiente, del canal donde empezó",
        [(UA + "shared/login_pendiente.py", "if pendiente is None or pendiente.canal != canal:", "if pendiente is None:")],
        [APP("test_el_login_pendiente_es_del_canal_donde_empezo")],
    ),
    (
        "el secreto TOTP, cifrado en la base de datos",
        [("usuarios/infrastructure/database/repositories/segundo_factor_command_repository_orm.py", '"secreto": cifrar(segundo.secreto) if', '"secreto": (segundo.secreto) if'),
         ("usuarios/infrastructure/database/repositories/segundo_factor_command_repository_orm.py", "descifrar(fila.secreto) if fila.secreto", "(fila.secreto) if fila.secreto")],
        [TOTP + "test_el_secreto_se_guarda_cifrado_y_se_puede_rotar_la_clave"],
    ),
    (
        "códigos de recuperación de un solo uso",
        [(CODIGOS, "CodigoRecuperacionModel.objects.filter(pk=fila.pk, usado__isnull=True).update(usado=timezone.now()) == 1", "True")],
        [API + "test_un_codigo_de_recuperacion_vale_una_vez"],
    ),
    (
        "WebAuthn: el origen del entorno",
        [(WEBAUTHN, 'return f"{partes.scheme}://{partes.netloc}"',
          'return [f"{partes.scheme}://{partes.netloc}", "https://gastos-falso.example"]')],
        [WA + "test_el_registro_comprueba_origen_y_rp_id", WA + "test_la_entrada_comprueba_el_origen"],
    ),
    (
        "WebAuthn: sin contraseña, verificación del usuario",
        [(ENTRAR_PASSKEY, "passkey, exigir_verificacion=True)", "passkey, exigir_verificacion=False)")],
        [APP("test_una_passkey_que_no_cuadra_no_entra")],
    ),
    (
        "WebAuthn: el contador (clones)",
        [(WEBAUTHN, "credential_current_sign_count=passkey.contador,", "credential_current_sign_count=0,")],
        [WA + "test_un_contador_que_no_avanza_es_un_clon"],
    ),
    (
        "WebAuthn: el userHandle de la dueña",
        [(ENTRAR_PASSKEY, "        if manija is None or not secrets.compare_digest(manija, self.passkeys.manija(passkey.usuario_id)):\n            raise PasskeyNoValidaException()\n", "")],
        [APP("test_una_passkey_que_no_cuadra_no_entra")],
    ),
    (
        "WebAuthn: el reto, de un solo uso",
        [("usuarios/infrastructure/cache/retos_en_cache.py", "return challenge if challenge is not None and cache.delete(clave) else None", "return challenge")],
        [API + "test_registrar_una_passkey_y_entrar_sin_contrasena"],
    ),
    (
        "passkey de segundo factor: solo las de la cuenta",
        [(COMPROBAR, "if challenge is None or passkey is None or passkey.usuario_id != usuario_id:", "if challenge is None or passkey is None:")],
        [APP("test_la_passkey_de_otra_cuenta_no_sirve_de_segundo_factor")],
    ),
    (
        "step-up: una autenticación reciente",
        [(UA + "comprobar_autenticacion_reciente_use_case/comprobar_autenticacion_reciente_use_case.py",
          "return autenticacion is not None and autenticacion.reciente(self.reloj.ahora(), entrada.segundos)",
          "return autenticacion is not None")],
        [API + "test_las_acciones_sensibles_exigen_una_autenticacion_reciente", API + "test_borrar_un_hogar_exige_una_autenticacion_reciente"],
    ),
    (
        "step-up con MFA: un segundo factor",
        [(UA + "reautenticar_use_case/reautenticar_use_case.py", "admitidos = {Factor.TOTP, Factor.PASSKEY} if factores.totp else", "admitidos = {Factor.TOTP, Factor.PASSKEY, Factor.CONTRASENA} if factores.totp else")],
        [APP("test_reautenticar_con_mfa_exige_un_segundo_factor")],
    ),
    (
        "cerrar una sesión cierra su WebSocket",
        [("notificaciones/infrastructure/websocket/consumers.py", "            self.grupos.append(grupos.de_sesion(sid))", "            pass")],
        ["notificaciones/tests/infrastructure/websocket/test_consumers.py::test_cerrar_la_sesion_cierra_su_socket_y_no_los_demas"],
    ),
    (
        "cerrar una sesión llega al outbox (estadísticas)",
        [("eventos/infrastructure/signals/receivers.py", "        _outbox.sesion_cerrada(sid, hasta)", "        pass")],
        [API + "test_ver_las_sesiones_y_cerrar_las_demas"],
    ),
    (
        "step-up con passkey: con la verificación del usuario",
        [(UA + "shared/comprobar_factor.py", 'exigir_verificacion=ambito.startswith("reautenticar:")', "exigir_verificacion=False")],
        [APP("test_reautenticar_con_passkey_exige_la_verificacion_del_usuario")],
    ),
    (
        "sesión cerrada: el refresh no renueva",
        [("usuarios/infrastructure/api/v1/views/refresh_view.py", "        rotar = container.renovar_sesion().ejecutar(entrada)\n", "        rotar = True\n")],
        [API + "test_ver_las_sesiones_y_cerrar_las_demas"],
    ),
    (
        "solo el refresh vigente renueva la sesión",
        [(PERSISTENCIA, "if abiertas.filter(refresh_jti=presentado).update(**cambios) == 1:", "if abiertas.update(**cambios) == 1:")],
        [API + "test_un_refresh_reutilizado_cierra_la_sesion"],
    ),
    (
        "un refresh reutilizado cierra la sesión",
        [(UA + "renovar_sesion_use_case/renovar_sesion_use_case.py", "                self.sesiones.cerrar(renovacion.usuario_id, entrada.sid)\n", "")],
        [APP("test_un_refresh_reutilizado_cierra_la_sesion_y_avisa"), API + "test_un_refresh_reutilizado_cierra_la_sesion"],
    ),
    (
        "otra pestaña: solo unos segundos",
        [(UD + "services/renovacion.py", "desde_la_rotacion <= MARGEN_ENTRE_PESTANAS", "desde_la_rotacion <= timedelta(days=1)")],
        [DOM("test_un_refresh_que_no_es_el_vigente"), API + "test_un_refresh_reutilizado_cierra_la_sesion"],
    ),
    (
        "las sesiones caducan",
        [(PERSISTENCIA, "SesionModel.objects.filter(cerrada__isnull=True, caduca__gt=timezone.now())", "SesionModel.objects.filter(cerrada__isnull=True)")],
        [API + "test_una_sesion_sin_usarse_caduca"],
    ),
    (
        "recuperar la contraseña cierra las sesiones",
        [(RECUPERAR, "            self.sesiones.cerrar_todas(usuario_id)\n            segundo =", "            segundo =")],
        [APP("test_recuperar_la_contrasena_cierra_todas_las_sesiones_y_avisa"),
         API + "test_recuperar_la_contrasena_cierra_todas_las_sesiones"],
    ),
    (
        "recuperar la cuenta desbloquea el segundo factor",
        [(RECUPERAR, "                segundo.desbloquear()\n", "")],
        [APP("test_el_techo_de_fallos_bloquea_hasta_recuperar_la_cuenta")],
    ),
    (
        "salir del AS cierra su sesión de Gastos",
        [(SESIONES_DJANGO, '            container.cerrar_sesion().ejecutar(CerrarSesionInputDTO(request.user.pk, datos["sid"]))\n', "            pass\n")],
        [PUERTAS + "::test_salir_del_authorization_server_cierra_su_sesion_de_gastos"],
    ),
    (
        "acr_values: una sesión de un factor no vale",
        [(AUTORIZAR, 'if "login" in prompt or caducada or un_factor:', 'if "login" in prompt or caducada:')],
        [PUERTAS + "::test_con_acr_values_mfa_una_sesion_de_un_factor_vuelve_a_entrar"],
    ),
    (
        "acr_values sin segundo factor: login_required",
        [(AUTORIZAR, "if un_factor and not cuentas.obtener_factores().ejecutar(ObtenerFactoresInputDTO(request.user.pk)).totp:", "if False:")],
        [PUERTAS + "::test_con_acr_values_mfa_y_sin_segundo_factor_login_required"],
    ),
    (
        "sesión cerrada: el access se rechaza ya",
        [("usuarios/infrastructure/api/authentication/jwt_con_sesion.py", 'if (sid := token.get("sid")) and sesion_cerrada(sid):', 'if (sid := token.get("sid")) and False:')],
        [API + "test_ver_las_sesiones_y_cerrar_las_demas"],
    ),
    (
        "la sesión del AS sigue a la de Gastos",
        [(SESIONES_DJANGO, "    return (\n        bool(datos)\n        and container.obtener_autenticacion().ejecutar(ObtenerAutenticacionInputDTO(datos[\"sid\"])) is not None\n    )", "    return True")],
        [PUERTAS + "::test_cerrar_la_sesion_del_authorization_server_desde_la_spa", PUERTAS + "::test_una_sesion_de_django_sin_sesion_de_gastos_no_vale"],
    ),
    (
        "el segundo factor del AS solo vuelve a /api/oauth/",
        [("oauth/infrastructure/web/views/segundo_factor_view.py", 'siguiente if seguro and siguiente.startswith("/api/oauth/") else', "siguiente if seguro else")],
        [PUERTAS + "::test_el_segundo_factor_del_authorization_server_solo_vuelve_a_si_mismo"],
    ),
    (
        "amr, acr y auth_time en el ID token",
        [("oauth/infrastructure/server/validador_gastos.py", "        if autenticacion is not None:\n            claims |= {", "        if False:\n            claims |= {")],
        [PUERTAS + "::test_el_id_token_lleva_amr_acr_y_auth_time_de_la_autenticacion_real"],
    ),
    (
        "aviso de dispositivo nuevo",
        [(APERTURA, '            if nuevo:  # un aviso al email de la cuenta: "¿has sido tú?"', "            if False:")],
        [APP("test_aviso_de_dispositivo_nuevo_solo_cuando_lo_es"), API + "test_aviso_por_email_al_entrar_desde_un_dispositivo_nuevo"],
    ),
    (
        "una passkey no es la última forma de entrar",
        [(UA + "borrar_passkey_use_case/borrar_passkey_use_case.py", "            ).sin_una_passkey()  # UltimoMetodoDeAccesoException", "            )")],
        [APP("test_no_se_borra_la_ultima_forma_de_entrar")],
    ),
    (
        "desvincular cuenta las passkeys",
        [(UA + "desvincular_use_case/desvincular_use_case.py", "                passkeys=len(self.passkeys.de_usuario(entrada.usuario_id)),  # módulo 92: también abren la sesión\n", "")],
        [APP("test_con_una_passkey_se_puede_quitar_el_ultimo_proveedor")],
    ),
    # ── Los ejercicios ──
    (
        "ej1: el backoffice exige una sesión de dos factores",
        [("backoffice/infrastructure/api/permissions/personal.py",
          "PERSONAL = [IsAuthenticated, EsPersonal, SesionMultifactor, PermisosPorAccion]",
          "PERSONAL = [IsAuthenticated, EsPersonal, PermisosPorAccion]")],
        [BO("test_el_personal_sin_mfa_no_entra_en_el_backoffice")],
    ),
    (
        "ej1: contraseña + proveedor no abren el backoffice",
        [(AUTENTICACION, "return bool(self.factores & PRIMEROS_FACTORES) and bool(self.factores & SEGUNDOS_FACTORES)",
          "return len(self.factores) > 1")],
        [BO("test_proveedor_y_luego_la_contrasena_no_son_dos_factores"),
         BO("test_la_contrasena_y_luego_el_proveedor_no_son_dos_factores")],
    ),
    (
        "ej1: lo que cuenta es la sesión, no la cuenta",
        [("usuarios/infrastructure/api/permissions/sesion_multifactor.py",
          "if autenticacion is None or not autenticacion.multifactor:", "if autenticacion is None:")],
        [BO("test_una_sesion_de_un_factor_sube_de_nivel_con_un_step_up")],
    ),
    (
        "ej2: los códigos anteriores dejan de valer",
        [(CODIGOS, "            CodigoRecuperacionModel.objects.filter(usuario_id=usuario_id).delete()  # los anteriores, fuera\n", "")],
        [API + "test_regenerar_los_codigos_con_step_up"],
    ),
    (
        "ej2: regenerarlos es una acción sensible",
        [("usuarios/infrastructure/api/v1/views/codigos_recuperacion_view.py", "class CodigosRecuperacionView(ConStepUp):\n",
          "class CodigosRecuperacionView(ConStepUp):\n    permission_classes = ConStepUp.permission_classes[:1]  # sin el step-up\n")],
        [API + "test_regenerar_los_codigos_con_step_up"],
    ),
    (
        "ej3: auth_time posterior al step-up",
        [(UA + "completar_login_social_use_case/completar_login_social_use_case.py",
          "        exigir_reautenticacion(perfil, transaccion)  # ReautenticacionNoRecienteException\n", "")],
        [INF("test_si_el_proveedor_no_vuelve_a_autenticar_no_vale")],
    ),
    (
        "ej3: la identidad es de esa cuenta",
        [(UA + "completar_login_social_use_case/completar_login_social_use_case.py",
          "        if self.identidades.dueno(perfil.proveedor, perfil.sub) != usuario_id:\n            raise IdentidadDeOtraCuentaException(proveedor=perfil.proveedor.nombre)\n        exigir",
          "        exigir")],
        [INF("test_el_google_de_otra_persona_no_confirma_nada")],
    ),
    (
        "ej3: con MFA, el step-up es con el segundo factor",
        [(UA + "completar_login_social_use_case/completar_login_social_use_case.py", "        if self.segundos.de(usuario_id).activo:", "        if False:")],
        [APP("test_el_step_up_con_el_proveedor_es_con_su_identidad_y_sin_mfa")],
    ),
]


def main():
    filtro = sys.argv[1] if len(sys.argv) > 1 else ""
    malos = []
    for nombre, cambios, tests in CASOS:
        if filtro not in nombre:
            continue
        copias = {}
        try:
            for archivo, original, cambiado in cambios:
                ruta = os.path.join(B, archivo)
                if not os.path.exists(ruta):
                    raise LookupError(f"{archivo}: no existe (¿falta el commit de los ejercicios?)")
                texto = open(ruta).read()
                copias.setdefault(ruta, texto)  # el original (si hay dos cambios en un archivo, el segundo va encima)
                if isinstance(original, tuple):
                    original = next((o for o in original if o in texto), original[0])
                if texto.count(original) != 1:
                    raise LookupError(f"{archivo}: el texto original no está (o está más de una vez)")
                open(ruta, "w").write(texto.replace(original, cambiado))
            r = subprocess.run(["uv", "run", "pytest", "-q", "-p", "no:randomly", *tests], cwd=B, capture_output=True,
                               text=True)  # fmt: skip
        except LookupError as e:
            print(f"(se salta)    {nombre:52}  {e}")
            continue
        finally:
            for ruta, texto in copias.items():
                open(ruta, "w").write(texto)
        resumen = r.stdout.strip().splitlines()[-1]
        if r.returncode == 4:  # pytest: "not found" (un test de los ejercicios, sin su commit)
            print(f"(se salta)    {nombre:52}  sus tests no existen (¿falta el commit de los ejercicios?)")
            continue
        ok = r.returncode != 0 and "failed" in resumen
        print(f"{'FALLA (bien)' if ok else '¡NO FALLA!'}  {nombre:52}  {resumen}")
        if not ok:
            malos.append(nombre)
    print(
        f"\n{len(malos)} defensas sin test que las detecte: {malos}"
        if malos
        else "\nTodas las defensas tienen su test."
    )


main()
```

```bash
cd code_base/4.proyecto-final-ampliado   # la raíz del repositorio (contraprueba.py no está en el repo: guárdalo ahí)
python3 contraprueba.py
```

```text
FALLA (bien)  IniciarSesion: el segundo factor (las cuatro puertas)  4 failed, 1 warning in 16.12s
FALLA (bien)  el MFA del proveedor no cuenta                        2 failed, 2 passed, 1 warning in 5.52s
FALLA (bien)  contraseña + proveedor no son dos factores            1 failed, 7 passed, 1 warning in 0.13s
FALLA (bien)  TOTP: un código, una vez                              1 failed, 1 warning in 0.27s
FALLA (bien)  TOTP: ±1 paso, no más                                 1 failed, 1 warning in 0.23s
FALLA (bien)  el fallo se guarda (fuera de la excepción)            2 failed, 1 warning in 1.94s
FALLA (bien)  bloqueo progresivo de la cuenta                       2 failed, 1 warning in 2.36s
FALLA (bien)  5 intentos por login pendiente (contados antes)       2 failed, 1 warning in 0.64s
FALLA (bien)  la espera, sin desbordar                              1 failed, 1 warning in 0.15s
FALLA (bien)  el techo: bloqueado hasta recuperar la cuenta         2 failed, 1 warning in 2.60s
FALLA (bien)  aviso por email de los fallos seguidos                2 failed, 1 warning in 2.19s
FALLA (bien)  fail closed: un fallo sin guardar es un bloqueo       1 failed, 1 warning in 0.24s
FALLA (bien)  el login pendiente, una vez                           1 failed, 1 warning in 0.26s
FALLA (bien)  el login pendiente, del canal donde empezó            1 failed, 1 warning in 0.41s
FALLA (bien)  el secreto TOTP, cifrado en la base de datos          1 failed, 1 warning in 0.67s
FALLA (bien)  códigos de recuperación de un solo uso                1 failed, 1 warning in 1.31s
FALLA (bien)  WebAuthn: el origen del entorno                       2 failed, 1 passed, 1 warning in 0.24s
FALLA (bien)  WebAuthn: sin contraseña, verificación del usuario    1 failed, 3 passed, 1 warning in 0.28s
FALLA (bien)  WebAuthn: el contador (clones)                        1 failed, 1 warning in 0.32s
FALLA (bien)  WebAuthn: el userHandle de la dueña                   1 failed, 3 passed, 1 warning in 0.29s
FALLA (bien)  WebAuthn: el reto, de un solo uso                     1 failed, 1 warning in 1.49s
FALLA (bien)  passkey de segundo factor: solo las de la cuenta      1 failed, 1 warning in 0.20s
FALLA (bien)  step-up: una autenticación reciente                   10 failed, 1 warning in 2.27s
FALLA (bien)  step-up con MFA: un segundo factor                    1 failed, 1 warning in 0.26s
FALLA (bien)  cerrar una sesión cierra su WebSocket                 1 failed, 1 warning in 4.26s
FALLA (bien)  cerrar una sesión llega al outbox (estadísticas)      1 failed, 1 warning in 0.94s
FALLA (bien)  step-up con passkey: con la verificación del usuario  1 failed, 1 warning in 0.34s
FALLA (bien)  sesión cerrada: el refresh no renueva                 1 failed, 1 warning in 2.14s
FALLA (bien)  solo el refresh vigente renueva la sesión             1 failed, 1 warning in 2.37s
FALLA (bien)  un refresh reutilizado cierra la sesión               2 failed, 1 warning in 1.47s
FALLA (bien)  otra pestaña: solo unos segundos                      2 failed, 1 warning in 1.11s
FALLA (bien)  las sesiones caducan                                  1 failed, 1 warning in 1.82s
FALLA (bien)  recuperar la contraseña cierra las sesiones           2 failed, 1 warning in 0.91s
FALLA (bien)  recuperar la cuenta desbloquea el segundo factor      1 failed, 1 warning in 0.21s
FALLA (bien)  salir del AS cierra su sesión de Gastos               1 failed, 1 warning in 0.89s
FALLA (bien)  acr_values: una sesión de un factor no vale           1 failed, 1 warning in 1.69s
FALLA (bien)  acr_values sin segundo factor: login_required         1 failed, 1 warning in 1.33s
FALLA (bien)  sesión cerrada: el access se rechaza ya               1 failed, 1 warning in 1.78s
FALLA (bien)  la sesión del AS sigue a la de Gastos                 2 failed, 1 warning in 1.54s
FALLA (bien)  el segundo factor del AS solo vuelve a /api/oauth/    1 failed, 1 warning in 1.97s
FALLA (bien)  amr, acr y auth_time en el ID token                   1 failed, 1 warning in 1.56s
FALLA (bien)  aviso de dispositivo nuevo                            2 failed, 1 warning in 0.75s
FALLA (bien)  una passkey no es la última forma de entrar           1 failed, 1 warning in 0.17s
FALLA (bien)  desvincular cuenta las passkeys                       1 failed, 1 warning in 0.23s
(se salta)    ej1: el backoffice exige una sesión de dos factores   backoffice/infrastructure/api/permissions/personal.py: el texto original no está (o está más de una vez)
(se salta)    ej1: contraseña + proveedor no abren el backoffice    sus tests no existen (¿falta el commit de los ejercicios?)
(se salta)    ej1: lo que cuenta es la sesión, no la cuenta         usuarios/infrastructure/api/permissions/sesion_multifactor.py: no existe (¿falta el commit de los ejercicios?)
(se salta)    ej2: los códigos anteriores dejan de valer            sus tests no existen (¿falta el commit de los ejercicios?)
(se salta)    ej2: regenerarlos es una acción sensible              usuarios/infrastructure/api/v1/views/codigos_recuperacion_view.py: no existe (¿falta el commit de los ejercicios?)
(se salta)    ej3: auth_time posterior al step-up                   usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py: el texto original no está (o está más de una vez)
(se salta)    ej3: la identidad es de esa cuenta                    usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py: el texto original no está (o está más de una vez)
(se salta)    ej3: con MFA, el step-up es con el segundo factor     usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py: el texto original no está (o está más de una vez)

Todas las defensas tienen su test.
```

Los 44 casos del módulo fallan, como tienen que fallar. Los ocho «ej…» salen como «(se salta)» porque sus defensas y sus tests llegan con los ejercicios; con ellos hechos, también fallan (su salida está al final de la solución).

Un caso que enseña para qué sirve: "el reto, de un solo uso". El test de esa defensa **copia la *cookie* `webauthn`** antes de la primera petición y la reenvía con la segunda. ¿Por qué no basta con mandar dos veces la misma respuesta con el navegador de prueba? Porque la vista borra la *cookie* al responder: la segunda petición llegaría sin el ámbito del reto y fallaría por eso, **también sin la defensa**. Un test así vigila la *cookie*, no el reto, y la contraprueba lo delataría con un «¡NO FALLA!». Es el tipo de test que parece bueno y no protege nada.

---

## 21. De punta a punta en un navegador (Playwright)

Cuatro E2E nuevos (21 en total), con cuentas que crea `preparar_e2e` (`mfa`, `passkey`, `stepup` y `sesiones`, cada una con su contraseña `<nombre>-clave-e2e`):

1. **Activar el MFA y entrar en dos pasos**, con el código de la app y con uno de recuperación. El código lo calcula el test con el secreto que enseña la pantalla (el RFC 6238 en veinte líneas de `node:crypto`), como haría la app del móvil.
2. **Añadir una *passkey* y entrar con ella, sin contraseña.** Con el **autenticador virtual de Chromium** (el protocolo CDP: `WebAuthn.addVirtualAuthenticator`, el mismo que tienes en DevTools → *More tools* → *WebAuthn*), con *resident keys* y verificación del usuario "simulada". El test comprueba que la credencial queda atada a `localhost` y es descubrible, y que el contador sube.
3. **El *step-up***: la sesión se "envejece" con el *endpoint* de E2E, la acción abre el diálogo, una contraseña mala da su error, la buena cierra el diálogo y **la acción se completa sola**.
4. **Cerrar la sesión de otro navegador** desde «Sesiones»: el otro navegador, al recargar, vuelve al *login*.

```typescript
// frontend/e2e/mfa.spec.ts
import { createHmac } from 'node:crypto';

import { Browser, expect, Page, test } from '@playwright/test';

import { simularEstadisticas } from './ayuda';

/**
 * Módulo 92: la verificación en dos pasos, las passkeys, el step-up y las sesiones, en un navegador de verdad.
 * - TOTP: el código lo calcula el test con el secreto que enseña la pantalla (RFC 6238), como la app del móvil.
 * - Passkeys: el autenticador virtual de Chromium (CDP WebAuthn), con huella "simulada" (isUserVerified).
 */
const cuenta = (nombre: string) => ({
  email: `${nombre}@example.com`,
  password: `${nombre}-clave-e2e`,
});

/** RFC 6238: HMAC-SHA1(secreto, paso de 30 s), truncado a 6 cifras. `desfase` en segundos. */
function totp(secreto: string, desfase = 0): string {
  const alfabeto = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = [...secreto.replace(/=+$/, '')]
    .map((c) => alfabeto.indexOf(c).toString(2).padStart(5, '0'))
    .join('');
  const clave = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const paso = Buffer.alloc(8);
  paso.writeBigUInt64BE(BigInt(Math.floor((Date.now() / 1000 + desfase) / 30)));
  const hmac = createHmac('sha1', clave).update(paso).digest();
  const desde = hmac[hmac.length - 1] & 0x0f;
  return String((hmac.readUInt32BE(desde) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

async function conContrasena(page: Page, usuario: { email: string; password: string }) {
  await simularEstadisticas(page);
  await page.goto('/login');
  await page.getByLabel('Email').fill(usuario.email);
  await page.getByLabel('Contraseña').fill(usuario.password);
  await page.getByRole('button', { name: 'Entrar', exact: true }).click();
}

async function menu(page: Page, opcion: string) {
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await page.getByRole('menuitem', { name: opcion }).click();
}

async function salir(page: Page) {
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await page.getByRole('menuitem', { name: 'Cerrar sesión' }).click();
  await expect(page).toHaveURL(/\/login/);
}

test('activa la verificación en dos pasos y entra con el código de la app y con uno de recuperación', async ({
  page,
}) => {
  const ana = cuenta('mfa');
  await conContrasena(page, ana);
  await expect(page).toHaveURL(/\/hogares/);
  await menu(page, 'Seguridad');
  await page.getByRole('button', { name: 'Activar' }).click();
  await expect(
    page.getByRole('img', { name: 'Código QR para tu app de autenticación' }),
  ).toBeVisible();
  const secreto = (await page.getByTestId('secreto').textContent())!.trim();
  await page.getByLabel('Código de 6 cifras').fill(totp(secreto));
  await page.getByRole('button', { name: 'Activar' }).click();
  const codigos = page.getByRole('list', { name: 'Códigos de recuperación' }).getByRole('listitem');
  await expect(codigos).toHaveCount(10);
  const recuperacion = (await codigos.first().textContent())!.trim();
  await page.getByRole('button', { name: 'Ya los he guardado' }).click();
  await expect(page.getByText('Te quedan 10 códigos de recuperación.')).toBeVisible();
  await salir(page);

  // La contraseña ya no basta: el segundo paso, con el código de la app (el del paso siguiente: uno nuevo)
  await conContrasena(page, ana);
  await expect(page).toHaveURL(/\/login\/segundo-factor/);
  await page.getByLabel('Código').fill(totp(secreto, 30));
  await page.getByRole('button', { name: 'Verificar' }).click();
  await expect(page).toHaveURL(/\/hogares/);
  await salir(page);

  // Sin el móvil: un código de recuperación (una vez)
  await conContrasena(page, ana);
  await page.getByRole('button', { name: /código de recuperación/ }).click();
  await page.getByLabel('Código de recuperación').fill(recuperacion);
  await page.getByRole('button', { name: 'Verificar' }).click();
  await expect(page).toHaveURL(/\/hogares/);
  await menu(page, 'Seguridad');
  await expect(page.getByText('Te quedan 9 códigos de recuperación.')).toBeVisible();
});

test('añade una passkey y entra con ella, sin contraseña', async ({ page }) => {
  // El autenticador de la plataforma, virtual: guarda passkeys (resident keys) y "verifica" al usuario
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('WebAuthn.enable', { enableUI: false });
  const { authenticatorId } = await cdp.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2',
      transport: 'internal',
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });

  await conContrasena(page, cuenta('passkey'));
  await expect(page).toHaveURL(/\/hogares/);
  await menu(page, 'Seguridad');
  await page.getByRole('button', { name: 'Añadir una passkey' }).click();
  await expect(page.getByText('Passkey de Chrome en Windows')).toBeVisible(); // el user agent de «Desktop Chrome»
  const { credentials } = await cdp.send('WebAuthn.getCredentials', { authenticatorId });
  expect(credentials).toHaveLength(1);
  expect(credentials[0].rpId).toBe('localhost'); // atada al dominio de la app
  expect(credentials[0].isResidentCredential).toBe(true); // discoverable: sin escribir el email
  await salir(page);

  // De vuelta en el login, la SPA pide las passkeys para el autorrelleno del email (conditional UI). En un navegador
  // de verdad, la persona la elige en el desplegable; el autenticador virtual (presencia automática) responde solo
  await expect(page).toHaveURL(/\/hogares/); // ni email ni contraseña
  await menu(page, 'Sesiones');
  await expect(page.getByText(/con passkey/)).toHaveCount(1); // la sesión: un solo factor, y multifactor
  const despues = await cdp.send('WebAuthn.getCredentials', { authenticatorId });
  expect(despues.credentials[0].signCount).toBeGreaterThan(0); // el contador que comprueba el backend
});

test('una acción sensible pide confirmar quién eres y luego se hace', async ({ page, request }) => {
  await conContrasena(page, cuenta('stepup'));
  await expect(page).toHaveURL(/\/hogares/);
  await menu(page, 'Seguridad');
  await request.post('http://localhost:8000/e2e/sesiones/envejecer'); // la sesión se abrió "hace una hora"
  await page.getByRole('button', { name: 'Activar' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Confirma que eres tú' });
  await dialogo.getByLabel('Contraseña').fill('mala');
  await dialogo.getByRole('button', { name: 'Confirmar' }).click();
  await expect(dialogo.getByRole('alert')).toContainText('La contraseña no es correcta.');
  await dialogo.getByLabel('Contraseña').fill(cuenta('stepup').password);
  await dialogo.getByRole('button', { name: 'Confirmar' }).click();
  // La petición se repite sola: sin volver a pulsar "Activar"
  await expect(
    page.getByRole('img', { name: 'Código QR para tu app de autenticación' }),
  ).toBeVisible();
});

async function otroNavegador(browser: Browser) {
  const contexto = await browser.newContext({ baseURL: 'http://localhost:4200', locale: 'es-ES' });
  return contexto.newPage();
}

test('cierra la sesión de otro navegador desde «Sesiones»', async ({ page, browser }) => {
  const luis = cuenta('sesiones');
  const movil = await otroNavegador(browser);
  await conContrasena(movil, luis);
  await expect(movil).toHaveURL(/\/hogares/);

  await conContrasena(page, luis);
  await menu(page, 'Sesiones');
  await expect(page.getByRole('listitem')).toHaveCount(2);
  await page.getByRole('button', { name: 'Cerrar las demás sesiones' }).click();
  await expect(page.getByRole('listitem')).toHaveCount(1);

  await movil.reload(); // su refresh ya no renueva: a entrar otra vez
  await expect(movil).toHaveURL(/\/login/);
  await movil.context().close();
});
```

Un detalle del segundo: tras el *logout*, la SPA vuelve al *login*, que llama a `navigator.credentials.get({ mediation: 'conditional' })`; el autenticador virtual, con la presencia automática, **responde solo** con la única *passkey* que tiene, y se entra sin tocar nada. En un navegador de verdad, la persona la elige en el desplegable del email. El test aprovecha ese camino (el del autorrelleno) en vez de pulsar el botón.

El *endpoint* para envejecer las sesiones solo existe en las URLs de E2E, y el botón «Entrar» ahora tiene un vecino («Entrar con una passkey»), así que los E2E lo buscan con `exact: true`:

```diff
diff --git a/backend/config/urls_e2e.py b/backend/config/urls_e2e.py
--- a/backend/config/urls_e2e.py
+++ b/backend/config/urls_e2e.py
@@ -37,8 +37,23 @@ def correos(request):
 
 
+@csrf_exempt
+def envejecer_sesiones(request):
+    """Módulo 92: que las sesiones abiertas se autenticaran hace una hora (el step-up pide 5 minutos). En un E2E no se
+    puede esperar, y el momento está en el servidor, no en el navegador."""
+    from datetime import timedelta
+
+    from django.utils import timezone
+
+    from usuarios.models import Sesion
+
+    n = Sesion.objects.filter(cerrada__isnull=True).update(autenticada=timezone.now() - timedelta(hours=1))
+    return JsonResponse({"envejecidas": n})
+
+
 # en E2E los archivos están en disco (en producción, URLs firmadas de S3/R2): Django los sirve con DEBUG
 urlpatterns = [
     path("e2e/ia/chat/completions", ia_falsa),
     path("e2e/correos", correos),
+    path("e2e/sesiones/envejecer", envejecer_sesiones),
     *urls_normales,
     *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
diff --git a/frontend/e2e/ayuda.ts b/frontend/e2e/ayuda.ts
--- a/frontend/e2e/ayuda.ts
+++ b/frontend/e2e/ayuda.ts
@@ -6,6 +6,6 @@ export const SOPORTE = { email: 'soporte@example.com', password: 'soporte12345'
 /**
  * Login por la interfaz en cada test. No sirve guardar la sesión con `storageState`: el refresh token ROTA
- * en cada uso (ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION, módulo 35) y la cookie guardada quedaría
- * en la lista negra tras el primer test.
+ * en cada uso (ROTATE_REFRESH_TOKENS, módulo 35) y la cookie guardada ya no valdría tras el primer test (desde
+ * el módulo 92, además, un refresh ya rotado que vuelve cierra su sesión: detección de reutilización).
  */
 export async function entrar(page: Page, usuario = DEMO, estadisticas = simularEstadisticas) {
@@ -14,5 +14,5 @@ export async function entrar(page: Page, usuario = DEMO, estadisticas = simularE
   await page.getByLabel('Email').fill(usuario.email);
   await page.getByLabel('Contraseña').fill(usuario.password);
-  await page.getByRole('button', { name: 'Entrar' }).click();
+  await page.getByRole('button', { name: 'Entrar', exact: true }).click(); // (no «Entrar con una passkey»)
   await expect(page).not.toHaveURL(/login/);
 }
```

```text
npx playwright test e2e/mfa.spec.ts --reporter=list

Running 4 tests using 1 worker
  ✓  1 [chromium] › e2e/mfa.spec.ts:50:5 › activa la verificación en dos pasos y entra con el código de la app y con uno de recuperación (7.4s)
  ✓  2 [chromium] › e2e/mfa.spec.ts:89:5 › añade una passkey y entra con ella, sin contraseña (3.2s)
  ✓  3 [chromium] › e2e/mfa.spec.ts:124:5 › una acción sensible pide confirmar quién eres y luego se hace (3.6s)
  ✓  4 [chromium] › e2e/mfa.spec.ts:147:5 › cierra la sesión de otro navegador desde «Sesiones» (4.5s)
  4 passed (30.3s)
```

---

## 22. Despliegue y verificación

### 22.1 Lo que cambia en los entornos

- **`MFA_CLAVES`**, nuevo secreto en `infra/secretos/` (SOPS): `uv run python manage.py generar_clave_mfa` en tu máquina y `sops edit` del archivo de cada entorno. **Una clave distinta por entorno.** En producción no tiene valor por defecto: sin ella, Django no arranca; y el *system check* de `claves_mfa.py` hace que `check --deploy` rechace una lista vacía, una clave mal copiada o la de desarrollo (92b §14.2).
- **Las migraciones** (`usuarios/0003` y `oauth/0003`) crean las tablas; `usuarios/0004` borra las de la lista negra de simplejwt, con los *refresh tokens* que guardaban (92b §14.3). Ninguna toca más datos.
- **El *topic* `gastos.sesiones` y la tabla `sesiones_cerradas`** del servicio de estadísticas (92b §16.5) los crean los pasos de siempre de cada despliegue: `manage.py crear_topics` y `alembic upgrade head` (los dos servicios de un solo uso de `compose.prod.yaml`).
- **`FRONTEND_URL`** ya estaba en cada entorno: de ahí salen el `rp_id` y el origen de WebAuthn. `WEBAUTHN_RP_ID` solo si quieres otro.
- **El CI**: genera una clave de Fernet para el `check --deploy` y la tira al acabar; no basta con que `MFA_CLAVES` exista, porque el *check* la valida. La clave de los JWT no hace falta: los ajustes de test y E2E generan una RSA nueva en cada ejecución (módulo 85).

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -87,7 +87,11 @@ jobs:
           SENTRY_DSN: ""
           OAUTH_ISSUER: https://gastos.example.com/api/oauth # módulo 90
           OIDC_RSA_PRIVATE_KEY: ci # el check no la lee: solo tiene que existir
-        run: uv run python manage.py check --deploy --fail-level WARNING
+        # MFA_CLAVES: una clave de Fernet de verdad, generada aquí y tirada al acabar (el check la valida)
+        run: |
+          MFA_CLAVES="$(uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
+          export MFA_CLAVES
+          uv run python manage.py check --deploy --fail-level WARNING
 
       - name: Auditoría de dependencias
         run: uvx pip-audit --strict
```

**Qué notan las personas al desplegar.** Los *refresh tokens* emitidos antes del módulo 92 no llevan `sid`: el primer `/auth/refresh/` tras el despliegue responde 401 y la SPA lleva al *login*. **Todo el mundo vuelve a entrar una vez.** Las sesiones de Django del *authorization server* anteriores, igual (el *middleware* las cierra). Es aceptable para Gastos; si no lo fuera, una migración de datos podría crear una `Sesion` para cada *refresh* vivo, a cambio de no saber con qué factores se abrió.

**Probar las *passkeys* con dispositivos de verdad.** En local, con Chrome y su autenticador virtual, o con el lector de huellas del portátil (`http://localhost` vale). Para el móvil hace falta HTTPS y un dominio: en staging, con el móvil de verdad (el QR del transporte `hybrid` desde el portátil, o directamente en el navegador del móvil).

### 22.2 La verificación completa

```bash
cd backend
uv run ruff check . ../cli && uv run ruff format --check . ../cli
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
uv run lint-imports
uv run pytest -n 4
cd ../frontend && npx prettier --check . && npx ng test --watch=false && npx ng build && npx playwright test
```

```text
All checks passed!
2166 files already formatted
No changes detected
Contracts: 26 kept, 0 broken.
883 passed, 1 skipped, 5 warnings in 180.66s
All matched files use Prettier code style!
      Tests  58 passed (58)
Application bundle generation complete.
  21 passed (1.5m)
```

De los 883 tests de *backend*, 149 son de este módulo (antes, 734); de Vitest, 12 (antes, 46); E2E, 4 (antes, 17). El que se salta es el de Kafka de siempre (módulo 85). El servicio de estadísticas suma 4 tests: los de las sesiones cerradas que le llegan por Kafka (92b §16.5).

---

## ✅ Resultado del módulo

*Gastos* tiene **verificación en dos pasos** con una app TOTP (secreto de 160 bits cifrado con Fernet y una clave rotable que no está en la base de datos, ±1 paso de tolerancia, cada código **una vez**) y **diez códigos de recuperación** de un solo uso guardados con PBKDF2 (*selector* + verificador); ***passkeys*** con py_webauthn y la API nativa del navegador, como segundo factor y para entrar **sin contraseña** (también desde el autorrelleno del email), atadas al dominio de cada entorno, con verificación del usuario obligatoria cuando van solas y el contador comprobado. Un único `IniciarSesionUseCase` decide el segundo factor para **las cuatro puertas** (contraseña y proveedor, en la SPA y en el *authorization server*), con el *login* pendiente en una *cookie* `HttpOnly` o en la sesión de Django, y el ID token del *authorization server* dice cómo y cuándo se autenticó la persona (`amr`, `acr`, `auth_time`). Las acciones sensibles exigen una autenticación de hace menos de cinco minutos (**RFC 9470**), y la SPA confirma y repite la petición sin que el componente lo sepa. Cada sesión tiene nombre (`sid`), dispositivo, red aproximada, factores y caducidad; solo su *refresh* vigente la renueva, y uno ya rotado que vuelve la cierra (detección de reutilización, RFC 9700), sin que la base de datos guarde ningún *refresh token*. Se puede cerrar una o todas las demás (el *refresh* deja de renovar y el *access* se rechaza al momento); recuperar la contraseña las cierra todas; y un dispositivo nuevo avisa por email. El segundo factor se bloquea de forma progresiva por cuenta, con un techo de 100 fallos (NIST SP 800-63B-4) que solo se levanta recuperando la cuenta, avisos por email y *fail closed*. El *authorization server* atiende `acr_values` y mide `max_age` con la sesión real. Cada defensa tiene un test que falla si se quita, y el recorrido entero se prueba en Chromium con su autenticador virtual.

## ❌ Errores típicos

- **Pedir el segundo factor en una sola puerta** (la pantalla de *login* de la SPA) y olvidar la vuelta del proveedor o el *authorization server*.
- **Usar `pyotp.TOTP.verify()` y nada más**: el mismo código vale durante toda su ventana, tantas veces como se quiera. Hay que guardar el paso aceptado.
- **Ampliar la ventana** "porque a algunos usuarios no les funciona": cada paso más es un código más válido a la vez. Lo que falla suele ser el reloj del móvil.
- **No limitar los intentos del segundo factor**, o limitarlos solo por IP o por *login* pendiente (se empieza otro). El límite que importa es **por cuenta**, y tiene que sobrevivir al `rollback` de la petición que falla.
- **Esperas que crecen sin techo**, calculadas antes de acotarlas (`2 ** n` desborda) o sin un límite absoluto: un atacante paciente sigue probando, y un error al anotar el fallo (un 500) es un intento gratis. Techo, cálculo acotado y *fail closed*.
- **Contar contraseña + proveedor como dos factores**: los dos son "algo que sabes".
- **Rotar el *refresh* sin detectar la reutilización**: el que lo copió sigue dentro mientras no le toque la rotación. O detectarla sin margen, y cerrar la sesión cada vez que dos pestañas arrancan a la vez.
- **Recuperar la contraseña sin cerrar las sesiones abiertas**: las del atacante sobreviven a la contraseña nueva.
- **Guardar el secreto TOTP en claro**, o cifrarlo con la `SECRET_KEY` (su rotación deja a todo el mundo fuera).
- **Guardar los códigos de recuperación en claro**, o comprobarlos con un `==` que no los gasta (o los gasta sin bloquear: dos peticiones a la vez).
- **Activar el MFA al enseñar el QR**, sin un primer código: quien lo escaneó mal se queda fuera.
- **Mandar el "*token* de MFA pendiente" en el cuerpo o en la URL**, o hacerlo un JWT que no se puede invalidar.
- **WebAuthn: no pasar el contador guardado** a la verificación (la comprobación de clones no hace nada), **no exigir UV** al entrar sin contraseña, usar el email o el id como *user handle*, o reutilizar un reto.
- **Un `rp_id` que no es el dominio de la app**, o fijarlo a mano y olvidarlo al cambiar de dominio (las *passkeys* registradas dejan de valer). Y esperar que funcionen en las *previews*.
- **Fiarse del MFA del proveedor** sin poder comprobarlo.
- **Que el *step-up* se pueda hacer con la contraseña en una cuenta con MFA**: una contraseña filtrada desactivaría el MFA.
- **Un *step-up* que cambia el *token***: la SPA tiene que reemplazarlo antes de repetir, y se complica mucho. Con el `auth_time` en el servidor, se repite tal cual.
- **Confundir el 401 del *step-up* con un *access* caducado** en el *interceptor*: un *refresh* no lo arregla, y si se intenta, bucle.
- **"Cerrar sesión" que solo borra la *cookie* del navegador**: el *refresh* sigue valiendo en el servidor. Y el *access*, sus diez minutos, si nadie lo rechaza.
- **Avisar de un dispositivo nuevo por la IP o el *user agent***: avisos en cada cambio de wifi y ninguno cuando el atacante usa el mismo navegador.
- **Enviar el aviso a un email que no es el de la cuenta** (el del proveedor, el que viene en la petición).

## 🏋️ Ejercicio

Tres ejercicios: exigir **dos factores al personal** (no a la cuenta: a la sesión), **códigos de recuperación nuevos** cuando se acaban o se han visto, y el ***step-up* de una cuenta sin contraseña**, que en el cuerpo del módulo solo podía salir y volver a entrar.

1. **El *backoffice*, solo con una sesión de dos factores.** El personal de soporte ve datos de todos los hogares (módulo 79): su cuenta tiene que tener MFA y, sobre todo, **la sesión** con la que entra en el *backoffice* tiene que haberse abierto (o confirmado) con dos factores. ¿Qué pasa con una sesión que se abrió con la contraseña **antes** de activar el MFA? ¿Qué *status* y qué mensaje recibe la SPA, para poder decir qué hacer? Revisa los tests del *backoffice* y el E2E de soporte: el personal tendrá que entrar con su código.
2. **Códigos de recuperación nuevos.** Desde «Seguridad», un botón que genera diez códigos nuevos y deja sin valor los anteriores. ¿Es una acción sensible? ¿Avisa por email? ¿Qué pasa si la cuenta no tiene MFA?
3. **El *step-up* con el proveedor.** Una cuenta creada con Google no tiene contraseña ni, a lo mejor, *passkeys*: el diálogo de confirmar solo puede decirle que salga y vuelva a entrar. Haz que pueda confirmarlo **en su proveedor**, sin abrir una sesión nueva, y que a la vuelta la sesión de **este** JWT quede reautenticada. La parte difícil: ¿cómo sabe Gastos que Google **ha vuelto a pedir la contraseña**, y no ha reutilizado la sesión que Ana tenía abierta en Google desde ayer? Lee OIDC Core §3.1.2.1 (`max_age`, `prompt`) y §2 (el *claim* `auth_time` del ID token), la documentación de Google sobre los parámetros que admite y cómo pedir `auth_time`, y la de Apple. ¿Qué hacer con GitHub? ¿Y con una cuenta que tenga el MFA activo?

<details>
<summary>Solución</summary>

### 1. El *backoffice* con dos factores

Lo que cuenta es **la sesión**, no la cuenta: una cuenta con MFA puede tener abierta una sesión de un factor (la que abrió antes de activarlo). Por eso no basta con mirar si la cuenta tiene MFA. Un permiso nuevo en lo que `usuarios` ofrece a las demás apps (`api/permissions/`), `SesionMultifactor`, lee la `Autenticacion` de la sesión del `sid` y mira `multifactor`. Responde **403** con su propio código, `mfa_requerido`, y un mensaje que dice qué hacer:

```python
# usuarios/infrastructure/api/permissions/sesion_multifactor.py — una sesión de dos factores (módulo 92, ejercicio 1)
from rest_framework.permissions import BasePermission

from usuarios.application.obtener_autenticacion_use_case.dtos.obtener_autenticacion_input_dto import (
    ObtenerAutenticacionInputDTO,
)
from usuarios.infrastructure import container
from usuarios.infrastructure.api.permissions.mfa_requerido_exception import MfaRequeridoException
from usuarios.infrastructure.api.sessions.peticion import sid_de


class SesionMultifactor(BasePermission):
    """Ejercicio 1: la sesión de esta petición se autenticó con dos factores (contraseña o proveedor + TOTP, passkey o
    código de recuperación; o una passkey sola). Lo que cuenta es la sesión, no la cuenta: una sesión abierta antes de
    activar el MFA se sube de nivel con un step-up (ReautenticarUseCase añade el factor)."""

    def has_permission(self, request, view):
        sid = sid_de(request)
        autenticacion = container.obtener_autenticacion().ejecutar(ObtenerAutenticacionInputDTO(sid)) if sid else None
        if autenticacion is None or not autenticacion.multifactor:
            raise MfaRequeridoException()
        return True
```

```python
# usuarios/infrastructure/api/permissions/mfa_requerido_exception.py — sin una sesión de dos factores (módulo 92, ej. 1)
from core.domain.exceptions.dominio_exception import DominioException


class MfaRequeridoException(DominioException):
    """Ejercicio 1: 403 con su código, para que la SPA diga qué hacer (no "no tienes permiso" sin más)."""

    codigo = "mfa_requerido"
    status = 403
    mensaje = "El backoffice exige la verificación en dos pasos: actívala en «Seguridad» y confirma con tu app."
```

El *backoffice* lo añade a sus permisos:

```diff
diff --git a/backend/backoffice/infrastructure/api/permissions/personal.py b/backend/backoffice/infrastructure/api/permissions/personal.py
--- a/backend/backoffice/infrastructure/api/permissions/personal.py
+++ b/backend/backoffice/infrastructure/api/permissions/personal.py
@@ -1,7 +1,9 @@
-# backoffice/infrastructure/api/permissions/personal.py — los permisos de todas las vistas del backoffice (módulos 79 y 88)
+# backoffice/infrastructure/api/permissions/personal.py — los permisos de todas las vistas del backoffice (módulos 79, 88 y 92)
 from rest_framework.permissions import IsAuthenticated
 
 from backoffice.infrastructure.api.permissions.es_personal import EsPersonal
 from backoffice.infrastructure.api.permissions.permisos_por_accion import PermisosPorAccion
+from usuarios.infrastructure.api.permissions.sesion_multifactor import SesionMultifactor
 
-PERSONAL = [IsAuthenticated, EsPersonal, PermisosPorAccion]
+# Ejercicio 1 del módulo 92: el personal, siempre con una sesión de dos factores (ve los datos de todos los hogares)
+PERSONAL = [IsAuthenticated, EsPersonal, SesionMultifactor, PermisosPorAccion]
```

Una sesión de un factor **sube de nivel con un *step-up***: `ReautenticarUseCase` añade el factor a la autenticación de la sesión (`Autenticacion.con`), y con MFA activo exige el TOTP o una *passkey*. No hay que salir y volver a entrar. Lo que **no** la sube de nivel es confirmar con la contraseña una sesión abierta con Google, ni con Google (ejercicio 3) una abierta con la contraseña: `multifactor` pide uno de los segundos factores (92a §4.3). Los tests del *backoffice* usan una fixture nueva, `sesion_con_mfa` (una sesión de verdad con contraseña + TOTP), y cuatro tests nuevos cubren el 403, la subida de nivel y los dos caminos de contraseña + proveedor (el segundo, con el *step-up* con el proveedor del ejercicio 3):

```diff
diff --git a/backend/backoffice/tests/infrastructure/api/v1/conftest.py b/backend/backoffice/tests/infrastructure/api/v1/conftest.py
--- a/backend/backoffice/tests/infrastructure/api/v1/conftest.py
+++ b/backend/backoffice/tests/infrastructure/api/v1/conftest.py
@@ -10,10 +10,10 @@ URL = "/api/v1/backoffice/"
 
 @pytest.fixture
-def soporte(cliente):
+def soporte(sesion_con_mfa):
     usuario = UsuarioFactory(is_staff=True)
     usuario.groups.add(
         Group.objects.get(name="Soporte")
     )  # lo crea post_migrate (core/infrastructure/database/grupos.py)
-    c = cliente(usuario)
+    c = sesion_con_mfa(usuario)  # módulo 92, ejercicio 1: el personal, con dos factores
     c.usuario = usuario
     return c
@@ -21,6 +21,6 @@ def soporte(cliente):
 
 @pytest.fixture
-def superusuario(cliente):
-    return cliente(UsuarioFactory(is_staff=True, is_superuser=True))
+def superusuario(sesion_con_mfa):
+    return sesion_con_mfa(UsuarioFactory(is_staff=True, is_superuser=True))
 
 
diff --git a/backend/backoffice/tests/infrastructure/api/v1/test_permisos.py b/backend/backoffice/tests/infrastructure/api/v1/test_permisos.py
--- a/backend/backoffice/tests/infrastructure/api/v1/test_permisos.py
+++ b/backend/backoffice/tests/infrastructure/api/v1/test_permisos.py
@@ -1,8 +1,20 @@
-"""Solo el personal, y con el permiso de su grupo (módulos 79 y 88)."""
+"""Solo el personal, con el permiso de su grupo (módulos 79 y 88) y una sesión de dos factores (módulo 92, ej. 1)."""
+
+import time
 
 import pytest
+from django.contrib.auth.models import Group
+from rest_framework.test import APIClient
 
 from backoffice.tests.infrastructure.api.v1.conftest import URL
 from conftest import MembresiaFactory, UsuarioFactory
+from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+from usuarios.domain.enums.factor import Factor
+from usuarios.infrastructure import container
+from usuarios.models import IdentidadExterna
+from usuarios.tests.infrastructure.api.v1.test_reautenticar_con_proveedor import ida
+from usuarios.tests.infrastructure.api.v1.test_social_api import vuelta as vuelta_social
+from usuarios.tests.infrastructure.ayudas_mfa import PASSWORD
+from usuarios.tests.infrastructure.conftest import proveedores  # noqa: F401 (el fixture de los proveedores falsos)
 
 pytestmark = pytest.mark.django_db
@@ -15,5 +27,58 @@ def test_quien_no_es_personal_ni_sabe_que_existe(cliente, api):
 
 
-def test_personal_sin_el_permiso_concreto_recibe_403(cliente):
-    sin_grupo = cliente(UsuarioFactory(is_staff=True))
+def test_personal_sin_el_permiso_concreto_recibe_403(sesion_con_mfa):
+    sin_grupo = sesion_con_mfa(UsuarioFactory(is_staff=True))
     assert sin_grupo.get(URL + "tickets/").status_code == 403
+
+
+# ── Módulo 92, ejercicio 1: el backoffice exige una sesión de dos factores ──
+
+
+def test_el_personal_sin_mfa_no_entra_en_el_backoffice(sesion):
+    usuario = UsuarioFactory(is_staff=True)
+    usuario.groups.add(Group.objects.get(name="Soporte"))
+    r = sesion(usuario).get(URL + "resumen/")
+    assert (r.status_code, r.json()["type"]) == (403, "mfa_requerido")
+
+
+def test_una_sesion_de_un_factor_sube_de_nivel_con_un_step_up(sesion):
+    from usuarios.tests.infrastructure.ayudas_mfa import activar_mfa, codigo
+
+    usuario = UsuarioFactory(is_staff=True)
+    usuario.groups.add(Group.objects.get(name="Soporte"))
+    c = sesion(usuario)  # entró con la contraseña…
+    secreto, _ = activar_mfa(usuario)  # …y activó el MFA después: esta sesión sigue siendo de un factor
+    assert c.get(URL + "resumen/").status_code == 403
+    assert c.post("/api/v1/auth/reautenticar/", {"factor": "totp", "codigo": codigo(secreto)}).status_code == 204
+    assert c.get(URL + "resumen/").status_code == 200
+
+
+def personal_con_google():
+    usuario = UsuarioFactory(is_staff=True, email="soporte@example.com")
+    usuario.groups.add(Group.objects.get(name="Soporte"))
+    IdentidadExterna.objects.create(usuario=usuario, proveedor="google", sub="sub-soporte", email="soporte@gmail.com")
+    return usuario
+
+
+def test_proveedor_y_luego_la_contrasena_no_son_dos_factores():
+    """Entrar con Google y confirmar con la contraseña: dos veces "una contraseña" (la de Google y la de Gastos), y el
+    MFA del proveedor no cuenta. La sesión sigue siendo de un factor: sin MFA activo, el backoffice no se abre."""
+    usuario = personal_con_google()
+    abierta = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.PROVEEDOR))
+    c = APIClient()
+    c.credentials(HTTP_AUTHORIZATION=f"Bearer {abierta.tokens.access}")
+    assert c.post("/api/v1/auth/reautenticar/", {"factor": "contrasena", "codigo": PASSWORD}).status_code == 204
+    r = c.get(URL + "resumen/")
+    assert (r.status_code, r.json()["type"]) == (403, "mfa_requerido")
+
+
+def test_la_contrasena_y_luego_el_proveedor_no_son_dos_factores(sesion, request):
+    """Y al revés: entrar con la contraseña y confirmar con Google (ejercicio 3)."""
+    google = request.getfixturevalue("proveedores").google
+    usuario = personal_con_google()
+    c = sesion(usuario)
+    url, navegador = ida(c)
+    datos = google.autorizar(url, sub="sub-soporte", auth_time=int(time.time()))
+    assert vuelta_social(navegador, "google", datos).status_code == 302
+    r = c.get(URL + "resumen/")
+    assert (r.status_code, r.json()["type"]) == (403, "mfa_requerido")
diff --git a/backend/conftest.py b/backend/conftest.py
--- a/backend/conftest.py
+++ b/backend/conftest.py
@@ -97,4 +97,30 @@ def sesion(db):
 
 
+@pytest.fixture
+def sesion_con_mfa(db):
+    """sesion_con_mfa(usuario) → APIClient de una sesión de dos factores (contraseña + TOTP), con el MFA activado.
+    Ejercicio 1 del módulo 92: el backoffice la exige al personal."""
+    from usuarios.application.completar_segundo_factor_use_case.dtos.completar_segundo_factor_input_dto import (
+        CompletarSegundoFactorInputDTO,
+    )
+    from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
+    from usuarios.domain.enums.canal import Canal
+    from usuarios.domain.enums.factor import Factor
+    from usuarios.infrastructure import container
+    from usuarios.tests.infrastructure.ayudas_mfa import activar_mfa, codigo
+
+    def _sesion(usuario):
+        secreto, _ = activar_mfa(usuario)
+        pendiente = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.CONTRASENA))
+        entrada = CompletarSegundoFactorInputDTO(pendiente.clave, Canal.SPA, Factor.TOTP, codigo(secreto))
+        abierta, _ = container.completar_segundo_factor().ejecutar(entrada)
+        c = APIClient()
+        c.credentials(HTTP_AUTHORIZATION=f"Bearer {abierta.tokens.access}")
+        c.secreto = secreto
+        return c
+
+    return _sesion
+
+
 @pytest.fixture
 def hogar_con_roles(db):
```

El E2E de soporte entra con su código. La cuenta de soporte necesita el MFA activo **con un secreto conocido**, para que Playwright calcule el código; lo activa un comando **de `usuarios`** (`mfa_e2e`), que solo funciona con los ajustes de E2E. `preparar_e2e` (que es de `core`) lo llama con `call_command`: un *adapter* de persistencia de `usuarios` solo lo importa `usuarios` (el contrato `protected` del módulo 88). Y como `preparar_e2e` y `runserver` son dos procesos, la clave de cifrado de E2E pasa a ser fija (y sin valor fuera de los E2E):

```diff
diff --git a/backend/config/settings/e2e.py b/backend/config/settings/e2e.py
--- a/backend/config/settings/e2e.py
+++ b/backend/config/settings/e2e.py
@@ -4,5 +4,4 @@ DJANGO_SETTINGS_MODULE=config.settings.e2e uv run python manage.py runserver 800
 """
 
-from cryptography.fernet import Fernet
 from cryptography.hazmat.primitives import serialization
 from cryptography.hazmat.primitives.asymmetric import ec
@@ -59,7 +58,8 @@ SOCIAL_LOGIN["apple"] |= {
     "emisor": f"{OIDC_FALSO}/apple",
 }
-# Módulo 92: la clave del cifrado de los secretos TOTP, nueva en cada arranque. Las passkeys, para el origen de la SPA
-# (http://localhost:4200, rp_id localhost: WebAuthn admite http en localhost)
-MFA_CLAVES = [Fernet.generate_key().decode()]
+# Módulo 92: la clave del cifrado de los secretos TOTP. Fija y sin valor (solo E2E): preparar_e2e (que activa el MFA
+# del personal, ejercicio 1) y runserver son dos procesos y tienen que leer lo mismo. Las passkeys, para el origen de la
+# SPA (http://localhost:4200, rp_id localhost: WebAuthn admite http en localhost)
+MFA_CLAVES = ["ZTJlLXNpbi12YWxvci1uaS1zZWNyZXRvLTAxMjM0NTY="]
 
 # Módulo 85: una clave RSA nueva en cada arranque (cada worker de xdist, la suya); nada que configurar
diff --git a/backend/core/management/commands/preparar_e2e.py b/backend/core/management/commands/preparar_e2e.py
--- a/backend/core/management/commands/preparar_e2e.py
+++ b/backend/core/management/commands/preparar_e2e.py
@@ -16,4 +16,6 @@ class Command(BaseCommand):
         soporte = Usuario.objects.create_user("soporte@example.com", "soporte12345", nombre="Soporte", is_staff=True)
         soporte.groups.add(Group.objects.get(name="Soporte"))
+        # Módulo 92, ejercicio 1: el personal, con MFA (el secreto que usa e2e/soporte.spec.ts para calcular el código)
+        call_command("mfa_e2e", "soporte@example.com", verbosity=0)
         # Módulo 92: una cuenta para cada prueba de e2e/mfa.spec.ts (activan el MFA, añaden passkeys, cierran sesiones)
         for nombre in ("mfa", "passkey", "sesiones", "stepup"):
diff --git a/backend/usuarios/management/commands/mfa_e2e.py b/backend/usuarios/management/commands/mfa_e2e.py
--- /dev/null
+++ b/backend/usuarios/management/commands/mfa_e2e.py
@@ -0,0 +1,26 @@
+"""Solo E2E (módulo 92, ejercicio 1): activa el MFA de una cuenta con un secreto TOTP conocido, para que Playwright
+calcule sus códigos (e2e/ayuda.ts: SECRETO_SOPORTE). Lo llama preparar_e2e."""
+
+from django.conf import settings
+from django.core.management.base import BaseCommand, CommandError
+
+from usuarios.domain.bo.segundo_factor import SegundoFactor
+from usuarios.infrastructure.database.repositories.segundo_factor_command_repository_orm import (
+    SegundoFactorCommandRepositoryORM,
+)
+from usuarios.models import Usuario
+
+SECRETO_E2E = "JBSWY3DPEHPK3PXP"  # público a propósito: solo existe en la base de datos de los E2E
+
+
+class Command(BaseCommand):
+    help = "Activa el MFA de una cuenta con un secreto conocido (solo con config.settings.e2e)"
+
+    def add_arguments(self, parser):
+        parser.add_argument("email")
+
+    def handle(self, *args, email, **options):
+        if settings.ROOT_URLCONF != "config.urls_e2e":
+            raise CommandError("Solo con DJANGO_SETTINGS_MODULE=config.settings.e2e.")
+        usuario = Usuario.objects.get(email=email)
+        SegundoFactorCommandRepositoryORM().guardar(SegundoFactor(usuario.pk, SECRETO_E2E, activo=True))
```

```diff
diff --git a/frontend/e2e/ayuda.ts b/frontend/e2e/ayuda.ts
--- a/frontend/e2e/ayuda.ts
+++ b/frontend/e2e/ayuda.ts
@@ -1,6 +1,24 @@
+import { createHmac } from 'node:crypto';
+
 import { expect, Page } from '@playwright/test';
 
 export const DEMO = { email: 'demo@example.com', password: 'demo12345-demo' };
 export const SOPORTE = { email: 'soporte@example.com', password: 'soporte12345' };
+/** Módulo 92, ejercicio 1: el personal tiene MFA; este es su secreto TOTP (preparar_e2e, solo E2E). */
+export const SECRETO_SOPORTE = 'JBSWY3DPEHPK3PXP';
+
+/** RFC 6238: HMAC-SHA1(secreto, paso de 30 s), truncado a 6 cifras. `desfase` en segundos (módulo 92). */
+export function totp(secreto: string, desfase = 0): string {
+  const alfabeto = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
+  const bits = [...secreto.replace(/=+$/, '')]
+    .map((c) => alfabeto.indexOf(c).toString(2).padStart(5, '0'))
+    .join('');
+  const clave = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
+  const paso = Buffer.alloc(8);
+  paso.writeBigUInt64BE(BigInt(Math.floor((Date.now() / 1000 + desfase) / 30)));
+  const hmac = createHmac('sha1', clave).update(paso).digest();
+  const desde = hmac[hmac.length - 1] & 0x0f;
+  return String((hmac.readUInt32BE(desde) & 0x7fffffff) % 1_000_000).padStart(6, '0');
+}
 
 /**
@@ -9,5 +27,10 @@ export const SOPORTE = { email: 'soporte@example.com', password: 'soporte12345'
  * el módulo 92, además, un refresh ya rotado que vuelve cierra su sesión: detección de reutilización).
  */
-export async function entrar(page: Page, usuario = DEMO, estadisticas = simularEstadisticas) {
+export async function entrar(
+  page: Page,
+  usuario = DEMO,
+  estadisticas = simularEstadisticas,
+  secreto?: string,
+) {
   await estadisticas(page);
   await page.goto('/login');
@@ -15,4 +38,10 @@ export async function entrar(page: Page, usuario = DEMO, estadisticas = simularE
   await page.getByLabel('Contraseña').fill(usuario.password);
   await page.getByRole('button', { name: 'Entrar', exact: true }).click(); // (no «Entrar con una passkey»)
+  if (secreto) {
+    // Módulo 92: la cuenta tiene MFA. El segundo paso, con el código que daría su app
+    await expect(page).toHaveURL(/\/login\/segundo-factor/);
+    await page.getByLabel('Código').fill(totp(secreto));
+    await page.getByRole('button', { name: 'Verificar' }).click();
+  }
   await expect(page).not.toHaveURL(/login/);
 }
diff --git a/frontend/e2e/mfa.spec.ts b/frontend/e2e/mfa.spec.ts
--- a/frontend/e2e/mfa.spec.ts
+++ b/frontend/e2e/mfa.spec.ts
@@ -1,7 +1,5 @@
-import { createHmac } from 'node:crypto';
-
 import { Browser, expect, Page, test } from '@playwright/test';
 
-import { simularEstadisticas } from './ayuda';
+import { simularEstadisticas, totp } from './ayuda';
 
 /**
@@ -15,18 +13,4 @@ const cuenta = (nombre: string) => ({
 });
 
-/** RFC 6238: HMAC-SHA1(secreto, paso de 30 s), truncado a 6 cifras. `desfase` en segundos. */
-function totp(secreto: string, desfase = 0): string {
-  const alfabeto = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
-  const bits = [...secreto.replace(/=+$/, '')]
-    .map((c) => alfabeto.indexOf(c).toString(2).padStart(5, '0'))
-    .join('');
-  const clave = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
-  const paso = Buffer.alloc(8);
-  paso.writeBigUInt64BE(BigInt(Math.floor((Date.now() / 1000 + desfase) / 30)));
-  const hmac = createHmac('sha1', clave).update(paso).digest();
-  const desde = hmac[hmac.length - 1] & 0x0f;
-  return String((hmac.readUInt32BE(desde) & 0x7fffffff) % 1_000_000).padStart(6, '0');
-}
-
 async function conContrasena(page: Page, usuario: { email: string; password: string }) {
   await simularEstadisticas(page);
diff --git a/frontend/e2e/soporte.spec.ts b/frontend/e2e/soporte.spec.ts
--- a/frontend/e2e/soporte.spec.ts
+++ b/frontend/e2e/soporte.spec.ts
@@ -1,5 +1,5 @@
 import { expect, test } from '@playwright/test';
 
-import { entrar, SOPORTE } from './ayuda';
+import { entrar, SECRETO_SOPORTE, simularEstadisticas, SOPORTE } from './ayuda';
 
 test('un usuario normal no ve ni puede abrir el backoffice', async ({ page }) => {
@@ -13,5 +13,5 @@ test('un usuario normal no ve ni puede abrir el backoffice', async ({ page }) =>
 
 test('el personal de soporte ve el panel y la auditoría', async ({ page }) => {
-  await entrar(page, SOPORTE);
+  await entrar(page, SOPORTE, simularEstadisticas, SECRETO_SOPORTE); // con su segundo factor (módulo 92, ej. 1)
   await page.getByRole('button', { name: 'Mi cuenta' }).click();
   await page.getByRole('menuitem', { name: 'Soporte' }).click();
```

El comando `personal` no cambia: da acceso al *backoffice*, y la primera vez que esa persona entre verá el 403 con el mensaje de activar el MFA en «Seguridad».

### 2. Códigos de recuperación nuevos

Un *use case* pequeño (`RegenerarCodigosUseCase`): con el MFA activo, `generar` (que ya borraba los anteriores) y un aviso. Es una **acción sensible** (quien tenga los códigos se salta el móvil), así que la vista hereda de `ConStepUp`:

```python
# usuarios/application/regenerar_codigos_use_case/regenerar_codigos_use_case.py — códigos de recuperación nuevos (módulo 92, ejercicio 2)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.ports.i_codigos_de_recuperacion import ICodigosDeRecuperacion
from usuarios.application.regenerar_codigos_use_case.dtos.regenerar_codigos_input_dto import RegenerarCodigosInputDTO
from usuarios.application.regenerar_codigos_use_case.i_regenerar_codigos_use_case import IRegenerarCodigosUseCase
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.mfa_no_activo_exception import MfaNoActivoException
from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository


class RegenerarCodigosUseCase(IRegenerarCodigosUseCase):
    """Ejercicio 2: diez códigos nuevos; los anteriores (los que queden) dejan de valer. Solo con el MFA activo."""

    def __init__(
        self,
        *,
        segundos: ISegundoFactorCommandRepository,
        codigos: ICodigosDeRecuperacion,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.segundos, self.codigos, self.eventos, self.uow = segundos, codigos, eventos, uow

    def ejecutar(self, entrada: RegenerarCodigosInputDTO) -> list[str]:
        with self.uow:
            if not self.segundos.de(entrada.usuario_id, bloquear=True).activo:
                raise MfaNoActivoException()
            codigos = self.codigos.generar(entrada.usuario_id)
            self.eventos.publicar(SeguridadCambiadaEvent(entrada.usuario_id, "codigos_regenerados"))
        return codigos
```

```diff
diff --git a/backend/usuarios/infrastructure/container.py b/backend/usuarios/infrastructure/container.py
--- a/backend/usuarios/infrastructure/container.py
+++ b/backend/usuarios/infrastructure/container.py
@@ -90,4 +90,6 @@ from usuarios.application.pedir_reto_use_case.pedir_reto_use_case import PedirRe
 from usuarios.application.reautenticar_use_case.i_reautenticar_use_case import IReautenticarUseCase
 from usuarios.application.reautenticar_use_case.reautenticar_use_case import ReautenticarUseCase
+from usuarios.application.regenerar_codigos_use_case.i_regenerar_codigos_use_case import IRegenerarCodigosUseCase
+from usuarios.application.regenerar_codigos_use_case.regenerar_codigos_use_case import RegenerarCodigosUseCase
 from usuarios.application.registrar_passkey_use_case.i_registrar_passkey_use_case import IRegistrarPasskeyUseCase
 from usuarios.application.registrar_passkey_use_case.registrar_passkey_use_case import RegistrarPasskeyUseCase
@@ -188,5 +190,7 @@ def listar_proveedores() -> IListarProveedoresUseCase:
 
 def empezar_login_social() -> IEmpezarLoginSocialUseCase:
-    return EmpezarLoginSocialUseCase(proveedores=ProveedoresConfigurados(), transacciones=TransaccionesEnCache())
+    return EmpezarLoginSocialUseCase(
+        proveedores=ProveedoresConfigurados(), transacciones=TransaccionesEnCache(), reloj=RelojDjango()
+    )
 
 
@@ -199,4 +203,7 @@ def completar_login_social() -> ICompletarLoginSocialUseCase:
         eventos=PublicadorEventosDjango(),  # ejercicio 2: el aviso al vincular
         uow=UnidadDeTrabajoDjango(),
+        sesiones=SesionesORM(),  # módulo 92, ejercicio 3: el step-up con el proveedor
+        segundos=SegundoFactorCommandRepositoryORM(),
+        reloj=RelojDjango(),
     )
 
@@ -318,4 +325,11 @@ def desactivar_mfa() -> IDesactivarMfaUseCase:
 
 
+def regenerar_codigos() -> IRegenerarCodigosUseCase:  # ejercicio 2
+    return RegenerarCodigosUseCase(
+        segundos=SegundoFactorCommandRepositoryORM(), codigos=CodigosDeRecuperacionORM(),
+        eventos=PublicadorEventosDjango(), uow=UnidadDeTrabajoDjango(),
+    )  # fmt: skip
+
+
 def pedir_reto() -> IPedirRetoUseCase:
     return PedirRetoUseCase(passkeys=PasskeyCommandRepositoryORM(), webauthn=WebAuthnDuo(), retos=RetosEnCache())
```

```python
# usuarios/infrastructure/api/v1/views/codigos_recuperacion_view.py — códigos de recuperación nuevos (módulo 92, ej. 2)
from rest_framework.response import Response

from usuarios.application.regenerar_codigos_use_case.dtos.regenerar_codigos_input_dto import RegenerarCodigosInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.views.con_step_up import ConStepUp


class CodigosRecuperacionView(ConStepUp):
    """Ejercicio 2: códigos de recuperación nuevos (acción sensible: quien los tenga, se salta el móvil)."""

    def post(self, request, **kwargs):
        return Response({"codigos": container.regenerar_codigos().ejecutar(RegenerarCodigosInputDTO(request.user.pk))})
```

El aviso por email, con su texto:

```diff
diff --git a/backend/usuarios/infrastructure/tasks/enviar_aviso_seguridad_task.py b/backend/usuarios/infrastructure/tasks/enviar_aviso_seguridad_task.py
--- a/backend/usuarios/infrastructure/tasks/enviar_aviso_seguridad_task.py
+++ b/backend/usuarios/infrastructure/tasks/enviar_aviso_seguridad_task.py
@@ -33,3 +33,5 @@ AVISOS = {  # lazy: se traducen al usarse, en el idioma de cada usuario
         "%(aplicaciones)s."
     ),
+    # Ejercicio 2
+    "codigos_regenerados": gettext_lazy("Has generado códigos de recuperación nuevos: los anteriores ya no valen."),
 }
```

Y el botón en «Seguridad», con una confirmación antes (los códigos actuales dejan de valer):

```diff
diff --git a/frontend/src/app/features/cuenta/pages/seguridad/seguridad.html b/frontend/src/app/features/cuenta/pages/seguridad/seguridad.html
--- a/frontend/src/app/features/cuenta/pages/seguridad/seguridad.html
+++ b/frontend/src/app/features/cuenta/pages/seguridad/seguridad.html
@@ -5,7 +5,5 @@
 @if (codigos(); as lista) {
   <div role="status" class="mb-6 rounded-lg border p-4">
-    <p class="mb-2 font-medium">
-      Verificación en dos pasos activada. Guarda estos códigos de recuperación:
-    </p>
+    <p class="mb-2 font-medium">Guarda estos códigos de recuperación:</p>
     <p class="mb-2 text-sm">
       Cada uno vale una vez, si no tienes el móvil. No se volverán a enseñar.
@@ -50,5 +48,9 @@
     <p class="mb-2 flex items-center gap-2"><mat-icon>verified_user</mat-icon> Activada.</p>
     <p class="mb-2 text-sm">Te quedan {{ s.codigos_restantes }} códigos de recuperación.</p>
-    <button mat-stroked-button class="mb-6" (click)="desactivar()">Desactivar</button>
+    <div class="mb-6 flex flex-wrap gap-2">
+      <!-- Ejercicio 2: si se te acaban o crees que alguien los ha visto -->
+      <button mat-stroked-button (click)="regenerar()">Generar códigos nuevos</button>
+      <button mat-stroked-button (click)="desactivar()">Desactivar</button>
+    </div>
   } @else {
     <p class="mb-2 text-sm">
diff --git a/frontend/src/app/features/cuenta/pages/seguridad/seguridad.ts b/frontend/src/app/features/cuenta/pages/seguridad/seguridad.ts
--- a/frontend/src/app/features/cuenta/pages/seguridad/seguridad.ts
+++ b/frontend/src/app/features/cuenta/pages/seguridad/seguridad.ts
@@ -79,4 +79,17 @@ export default class Seguridad {
   }
 
+  /** Ejercicio 2: códigos nuevos (los anteriores dejan de valer). Acción sensible: el step-up, si hace falta. */
+  protected async regenerar() {
+    const seguro = await this.confirmaciones.preguntar(
+      '¿Generar códigos de recuperación nuevos?',
+      'Los que tienes ahora dejarán de valer.',
+      'Generar',
+    );
+    if (!seguro) return;
+    const { codigos } = await lastValueFrom(this.api.regenerarCodigos());
+    this.codigos.set(codigos);
+    await this.refrescar();
+  }
+
   protected async desactivar() {
     const seguro = await this.confirmaciones.preguntar(
diff --git a/frontend/src/app/features/cuenta/services/cuenta-api.ts b/frontend/src/app/features/cuenta/services/cuenta-api.ts
--- a/frontend/src/app/features/cuenta/services/cuenta-api.ts
+++ b/frontend/src/app/features/cuenta/services/cuenta-api.ts
@@ -65,4 +65,9 @@ export class CuentaApi {
   }
 
+  /** Ejercicio 2: códigos de recuperación nuevos (los anteriores dejan de valer). */
+  regenerarCodigos() {
+    return this.http.post<{ codigos: string[] }>(`${this.api}/auth/seguridad/recuperacion/`, null);
+  }
+
   desactivarTotp() {
     return this.http.delete(`${this.api}/auth/seguridad/totp/`);
```

Los tests: los anteriores dejan de valer, se avisa, sin MFA no hay nada que regenerar, y por la API pide el *step-up*:

```python
# backend/usuarios/tests/application/test_regenerar_codigos_use_case.py
"""Códigos de recuperación nuevos (módulo 92, ejercicio 2)."""

import pytest

from usuarios.application.regenerar_codigos_use_case.dtos.regenerar_codigos_input_dto import RegenerarCodigosInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.domain.events.seguridad_cambiada_event import SeguridadCambiadaEvent
from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
from usuarios.tests.application.escenarios_mfa import con_mfa, entrar, segundo
from usuarios.tests.fakes.mundo import Mundo


def test_regenerar_los_codigos_invalida_los_anteriores_y_avisa():
    mundo = Mundo()
    ana = con_mfa(mundo)
    viejos = mundo.codigos_de_ana
    nuevos = mundo.regenerar_codigos.ejecutar(RegenerarCodigosInputDTO(ana))
    assert len(nuevos) == 10 and SeguridadCambiadaEvent(ana, "codigos_regenerados") in mundo.eventos.publicados
    with pytest.raises(CodigoNoValidoException):
        segundo(mundo, entrar(mundo, ana).clave, Factor.RECUPERACION, viejos[0])


def test_sin_mfa_no_hay_codigos_que_regenerar():
    from usuarios.domain.exceptions.mfa_no_activo_exception import MfaNoActivoException

    mundo = Mundo()
    luis = mundo.cuentas.crear_pendiente(email="luis@example.com", nombre="Luis", apellidos="")
    mundo.cuentas.completar_registro(luis, "clave-larga-123")
    with pytest.raises(MfaNoActivoException):
        mundo.regenerar_codigos.ejecutar(RegenerarCodigosInputDTO(luis))
```

```diff
diff --git a/backend/usuarios/tests/infrastructure/api/v1/test_mfa_api.py b/backend/usuarios/tests/infrastructure/api/v1/test_mfa_api.py
--- a/backend/usuarios/tests/infrastructure/api/v1/test_mfa_api.py
+++ b/backend/usuarios/tests/infrastructure/api/v1/test_mfa_api.py
@@ -393,2 +393,23 @@ def test_aviso_por_email_al_entrar_desde_un_dispositivo_nuevo(django_capture_on_
     assert aviso.to == ["ana@example.com"] and aviso.subject == "Nuevo inicio de sesión en tu cuenta de Gastos"
     assert "Safari en iOS (red 127.0.0.0/24)" in aviso.body and "/sesiones" in aviso.body
+
+
+# ── Ejercicio 2: códigos de recuperación nuevos ──
+
+
+def test_regenerar_los_codigos_con_step_up(time_machine, django_capture_on_commit_callbacks):
+    ana = UsuarioFactory()
+    secreto, viejos = activar_mfa(ana)
+    c = navegador()
+    login(c, ana)
+    spa = con_access(navegador(), c.post(A + "mfa/", {"factor": "totp", "codigo": codigo(secreto)}))
+    with django_capture_on_commit_callbacks(execute=True):
+        nuevos = spa.post(A + "seguridad/recuperacion/").json()["codigos"]
+    assert len(nuevos) == 10 and not set(nuevos) & set(viejos)
+    assert "Has generado códigos de recuperación nuevos" in mail.outbox[-1].body
+    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))
+    assert spa.post(A + "seguridad/recuperacion/").json()["type"] == "reautenticacion_requerida"
+    c = navegador()
+    login(c, ana)
+    assert c.post(A + "mfa/", {"factor": "recuperacion", "codigo": viejos[0]}).status_code == 400
+    assert c.post(A + "mfa/", {"factor": "recuperacion", "codigo": nuevos[0]}).status_code == 200
```

### 3. El *step-up* con el proveedor

**Cómo pedir que el proveedor vuelva a autenticar.** OIDC tiene dos formas: `prompt=login` y `max_age=0` (OIDC Core §3.1.2.1). `max_age` tiene una ventaja: obliga al servidor a devolver **`auth_time`** en el ID token, y `auth_time` es la **prueba**. `prompt=login` solo es una petición. Y lo que decide nunca es lo que se pidió, sino lo que el ID token dice que pasó: **`auth_time` tiene que ser posterior al momento en que empezó el *step-up*** (con un margen de 30 segundos por los relojes). Si el proveedor reutilizó su sesión, `auth_time` es antiguo, y no vale.

**Cada proveedor**, según su documentación (octubre de 2026):

- **Google** no documenta `max_age` (sus valores de `prompt` son `none`, `consent` y `select_account`), y solo incluye `auth_time` en el ID token **si se pide** como *claim* con el parámetro `claims`. Gastos manda las dos cosas (`max_age=0` y `claims={"id_token":{"auth_time":{"essential":true}}}`) y decide con `auth_time`: si Google no vuelve a pedir la contraseña, el `auth_time` llegará antiguo y el *step-up* se rechaza con un mensaje que ofrece las otras vías. Compruébalo con tu cuenta en staging.
- **Apple** no recoge ni `max_age` ni `prompt` en su petición de autorización: no se ofrece.
- **GitHub** no es OIDC: no hay ID token ni `auth_time`. No se ofrece.

El puerto dice si cada *adapter* puede (`reautentica`), y `ProveedorOIDC` añade los parámetros cuando el propósito es reautenticar:

```diff
diff --git a/backend/usuarios/application/ports/i_proveedor_identidad.py b/backend/usuarios/application/ports/i_proveedor_identidad.py
--- a/backend/usuarios/application/ports/i_proveedor_identidad.py
+++ b/backend/usuarios/application/ports/i_proveedor_identidad.py
@@ -1,3 +1,3 @@
-# usuarios/application/ports/i_proveedor_identidad.py — un proveedor de identidad: Google, GitHub, Apple… (módulo 91)
+# usuarios/application/ports/i_proveedor_identidad.py — un proveedor de identidad: Google, GitHub, Apple… (módulos 91 y 92)
 from abc import ABC, abstractmethod
 
@@ -13,4 +13,7 @@ class IProveedorIdentidad(ABC):
     proveedor: Proveedor
     modo_respuesta: str | None = None  # cómo vuelve el navegador: en la query (None) o con un POST ("form_post")
+    reautentica: bool = (
+        False  # módulo 92, ej. 3: puede volver a pedir la contraseña y decir cuándo (max_age, auth_time)
+    )
 
     @abstractmethod
diff --git a/backend/usuarios/infrastructure/providers/apple.py b/backend/usuarios/infrastructure/providers/apple.py
--- a/backend/usuarios/infrastructure/providers/apple.py
+++ b/backend/usuarios/infrastructure/providers/apple.py
@@ -26,4 +26,7 @@ class Apple(ProveedorOIDC):
     modo_respuesta = "form_post"
     autenticacion = "client_secret_post"  # el único que anuncia su discovery
+    # Módulo 92, ejercicio 3: su petición de autorización no recoge max_age ni prompt: no se puede forzar que vuelva a
+    # pedir la contraseña, así que no se ofrece para el step-up
+    reautentica = False
 
     def __init__(self, *, equipo: str, clave_id: str, clave_privada: str, **kwargs):
diff --git a/backend/usuarios/infrastructure/providers/cliente_oauth.py b/backend/usuarios/infrastructure/providers/cliente_oauth.py
--- a/backend/usuarios/infrastructure/providers/cliente_oauth.py
+++ b/backend/usuarios/infrastructure/providers/cliente_oauth.py
@@ -29,4 +29,5 @@ class ClienteOAuth(IProveedorIdentidad):
     autenticacion = "client_secret_basic"  # cómo se autentica Gastos en el token endpoint (RFC 6749 §2.3.1)
     modo_respuesta: str | None = None  # cómo vuelve el navegador: en la query (None) o con un POST ("form_post")
+    reautentica = False  # módulo 92, ej. 3: OAuth 2.0 a secas no dice cuándo se autenticó la persona
 
     def __init__(self, *, client_id: str, client_secret: str = "", vuelta: str):
diff --git a/backend/usuarios/infrastructure/providers/proveedor_oidc.py b/backend/usuarios/infrastructure/providers/proveedor_oidc.py
--- a/backend/usuarios/infrastructure/providers/proveedor_oidc.py
+++ b/backend/usuarios/infrastructure/providers/proveedor_oidc.py
@@ -1,7 +1,9 @@
-# usuarios/infrastructure/providers/proveedor_oidc.py — un OpenID Provider cualquiera (Google, Apple…) (módulo 91)
+# usuarios/infrastructure/providers/proveedor_oidc.py — un OpenID Provider cualquiera (Google, Apple…) (módulos 91 y 92)
 #
 # Del emisor (issuer) sale todo: el discovery da los endpoints, si admite PKCE y dónde está su JWKS. El ID token se
 # valida entero (OIDC Core §3.1.3.7): algoritmo de una lista blanca, firma con la clave del JWKS por `kid`, iss, aud,
 # exp/iat y nonce. Lo que no valida la librería si no se lo pides (aud), se le pide.
+import json
+
 from authlib.oidc.core import CodeIDToken
 from django.core.cache import cache
@@ -10,4 +12,5 @@ from joserfc.errors import InvalidKeyIdError, JoseError
 from joserfc.jwk import KeySet
 
+from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.exceptions.login_social_no_valido_exception import LoginSocialNoValidoException
 from usuarios.domain.vo.perfil_externo import PerfilExterno
@@ -28,4 +31,11 @@ class ProveedorOIDC(ClienteOAuth):
     algoritmos = ("RS256",)  # lista blanca: nunca "none", nunca HS256 con la clave pública (confusión de algoritmos)
     parametros_extra: dict[str, str] = {}  # los propios de cada proveedor en la URL de autorización
+    # Módulo 92, ejercicio 3: para un step-up, que vuelva a autenticar (max_age=0, OIDC Core §3.1.2.1) y que el ID token
+    # diga cuándo (auth_time, pedido como claim esencial: Google solo lo da así). Lo que decide es auth_time.
+    reautentica = True
+    parametros_reautenticacion = {
+        "max_age": "0",
+        "claims": json.dumps({"id_token": {"auth_time": {"essential": True}}}),
+    }
 
     def __init__(self, *, emisor: str, **kwargs):
@@ -76,6 +86,8 @@ class ProveedorOIDC(ClienteOAuth):
     def url_de_autorizacion(self, transaccion: TransaccionSocial) -> str:
         extra = {"nonce": transaccion.nonce, "response_mode": self.modo_respuesta, **self.parametros_extra}
+        if transaccion.proposito is Proposito.REAUTENTICAR:  # módulo 92, ejercicio 3
+            extra |= self.parametros_reautenticacion
         return self._url(
             self._metadatos()["authorization_endpoint"], transaccion, pkce=self._pkce(transaccion), **extra
         )
 
@@ -125,3 +137,4 @@ class ProveedorOIDC(ClienteOAuth):
             nombre=claims.get("given_name", ""),
             apellidos=claims.get("family_name", ""),
+            autenticado_en=claims.get("auth_time"),  # módulo 92, ejercicio 3
         )
```

**En el dominio**, un propósito más (`REAUTENTICAR`), el perfil trae `autenticado_en`, la transacción recuerda **qué sesión** se reautentica (`sid`) y **desde cuándo** (`desde`), y una regla, en un *domain service* con su excepción:

```diff
diff --git a/backend/usuarios/domain/enums/proposito.py b/backend/usuarios/domain/enums/proposito.py
--- a/backend/usuarios/domain/enums/proposito.py
+++ b/backend/usuarios/domain/enums/proposito.py
@@ -1,3 +1,3 @@
-# usuarios/domain/enums/proposito.py — para qué se va al proveedor (módulo 91)
+# usuarios/domain/enums/proposito.py — para qué se va al proveedor (módulos 91 y 92)
 from enum import StrEnum
 
@@ -7,2 +7,3 @@ class Proposito(StrEnum):
     VINCULAR = "vincular"  # desde «Métodos de acceso», ya dentro: añadir esta forma de entrar a MI cuenta
     AUTORIZAR = "autorizar"  # ejercicio 3: entrar en el authorization server para dar acceso a una aplicación
+    REAUTENTICAR = "reautenticar"  # módulo 92, ejercicio 3: el step-up de una cuenta sin contraseña, con su proveedor
diff --git a/backend/usuarios/domain/vo/perfil_externo.py b/backend/usuarios/domain/vo/perfil_externo.py
--- a/backend/usuarios/domain/vo/perfil_externo.py
+++ b/backend/usuarios/domain/vo/perfil_externo.py
@@ -1,3 +1,3 @@
-# usuarios/domain/vo/perfil_externo.py — quién dice el proveedor que es la persona (módulo 91)
+# usuarios/domain/vo/perfil_externo.py — quién dice el proveedor que es la persona (módulos 91 y 92)
 from dataclasses import dataclass
 
@@ -22,4 +22,5 @@ class PerfilExterno:
     nombre: str = ""
     apellidos: str = ""
+    autenticado_en: int | None = None  # módulo 92, ej. 3: el auth_time del ID token (cuándo pidió la contraseña)
 
     def __post_init__(self):
diff --git a/backend/usuarios/domain/vo/transaccion_social.py b/backend/usuarios/domain/vo/transaccion_social.py
--- a/backend/usuarios/domain/vo/transaccion_social.py
+++ b/backend/usuarios/domain/vo/transaccion_social.py
@@ -1,3 +1,3 @@
-# usuarios/domain/vo/transaccion_social.py — lo que se recuerda entre la ida al proveedor y la vuelta (módulo 91)
+# usuarios/domain/vo/transaccion_social.py — lo que se recuerda entre la ida al proveedor y la vuelta (módulos 91 y 92)
 from dataclasses import dataclass
 
@@ -16,3 +16,5 @@ class TransaccionSocial:
     proposito: Proposito
     volver: str = "/"  # la ruta de la SPA tras entrar (ya comprobada con destino_seguro)
-    usuario_id: int | None = None  # quién vincula (Proposito.VINCULAR)
+    usuario_id: int | None = None  # quién vincula (Proposito.VINCULAR) o se reautentica (REAUTENTICAR)
+    sid: str | None = None  # módulo 92, ej. 3: la sesión que se reautentica
+    desde: int | None = None  # ídem: cuándo empezó (unix): el proveedor tiene que autenticar DESPUÉS
```

```python
# usuarios/domain/services/reautenticacion_con_proveedor.py — el step-up con el proveedor (módulo 92, ejercicio 3)
from usuarios.domain.exceptions.reautenticacion_no_reciente_exception import ReautenticacionNoRecienteException
from usuarios.domain.vo.perfil_externo import PerfilExterno
from usuarios.domain.vo.transaccion_social import TransaccionSocial

MARGEN_DE_RELOJ = 30  # segundos: el reloj del proveedor y el de Gastos no van a la par


def exigir_reautenticacion(perfil: PerfilExterno, transaccion: TransaccionSocial) -> None:
    """Que el proveedor haya pedido de verdad la contraseña (o su segundo factor) en ESTA ida, y no que haya
    reutilizado la sesión que la persona tenía abierta allí. Lo dice el `auth_time` del ID token: tiene que ser
    posterior al momento en que empezó el step-up. Sin auth_time (el proveedor no lo da), no hay prueba."""
    if perfil.autenticado_en is None or transaccion.desde is None:
        raise ReautenticacionNoRecienteException(proveedor=perfil.proveedor.nombre)
    if perfil.autenticado_en < transaccion.desde - MARGEN_DE_RELOJ:
        raise ReautenticacionNoRecienteException(proveedor=perfil.proveedor.nombre)
```

```python
# usuarios/domain/exceptions/reautenticacion_no_reciente_exception.py (módulo 92, ejercicio 3)
from core.domain.exceptions.dominio_exception import DominioException


class ReautenticacionNoRecienteException(DominioException):
    """Ejercicio 3: el proveedor no ha vuelto a pedir la contraseña (auth_time anterior al step-up, o sin auth_time)."""

    codigo = "reautenticacion_no_reciente"
    status = 403
    mensaje = "El proveedor no ha vuelto a pedirte la contraseña. Confírmalo con una passkey o con tu contraseña."
```

**En la aplicación**, `EmpezarLoginSocialUseCase` guarda el `sid` y el momento, y `CompletarLoginSocialUseCase` comprueba tres cosas antes de tocar la sesión: que la identidad que vuelve **es de esa cuenta** (el Google de otra persona no confirma nada), que el proveedor **ha vuelto a autenticar** (`auth_time`), y que la cuenta **no tiene MFA** (un proveedor es un primer factor: con MFA, el *step-up* es con el segundo, 92a §6.3). Luego apunta el factor y el momento en la sesión, como `Reautenticar`:

```diff
diff --git a/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py b/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
--- a/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
+++ b/backend/usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py
@@ -1,6 +1,7 @@
-# usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py — la vuelta del proveedor (módulo 91)
+# usuarios/application/completar_login_social_use_case/completar_login_social_use_case.py — la vuelta del proveedor (módulos 91 y 92)
 import hmac
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
+from core.application.ports.i_reloj import IReloj
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
 from core.domain.exceptions.dominio_exception import DominioException
@@ -15,13 +16,20 @@ from usuarios.application.completar_login_social_use_case.i_completar_login_soci
 )
 from usuarios.application.ports.i_proveedores import IProveedores
+from usuarios.application.ports.i_sesiones import ISesiones
 from usuarios.application.ports.i_transacciones import ITransacciones
+from usuarios.domain.enums.factor import Factor
 from usuarios.domain.enums.proposito import Proposito
 from usuarios.domain.events.proveedor_vinculado_event import ProveedorVinculadoEvent
 from usuarios.domain.exceptions.acceso_cancelado_exception import AccesoCanceladoException
+from usuarios.domain.exceptions.codigo_no_valido_exception import CodigoNoValidoException
 from usuarios.domain.exceptions.cuenta_ya_existe_exception import CuentaYaExisteException
 from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
 from usuarios.domain.exceptions.estado_no_valido_exception import EstadoNoValidoException
+from usuarios.domain.exceptions.identidad_de_otra_cuenta_exception import IdentidadDeOtraCuentaException
+from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException
 from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
 from usuarios.domain.repositories.i_identidad_command_repository import IIdentidadCommandRepository
+from usuarios.domain.repositories.i_segundo_factor_command_repository import ISegundoFactorCommandRepository
+from usuarios.domain.services.reautenticacion_con_proveedor import exigir_reautenticacion
 from usuarios.domain.services.social_login import decidir_entrada, decidir_vinculo
 from usuarios.domain.vo.crear_cuenta import CrearCuenta
@@ -41,7 +49,11 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
         eventos: IPublicadorEventos,
         uow: IUnidadDeTrabajo,
+        sesiones: ISesiones,
+        segundos: ISegundoFactorCommandRepository,
+        reloj: IReloj,
     ):
         self.proveedores, self.transacciones, self.identidades = proveedores, transacciones, identidades
         self.cuentas, self.eventos, self.uow = cuentas, eventos, uow
+        self.sesiones, self.segundos, self.reloj = sesiones, segundos, reloj  # módulo 92, ejercicio 3
 
     def ejecutar(self, entrada: CompletarLoginSocialInputDTO) -> LoginSocialCompletadoOutputDTO:
@@ -54,4 +66,6 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
                 if transaccion.proposito is Proposito.VINCULAR:
                     return self._vincular(transaccion, perfil)
+                if transaccion.proposito is Proposito.REAUTENTICAR:
+                    return self._reautenticar(transaccion, perfil)
                 return self._entrar(transaccion, perfil)
         except DominioException as error:
@@ -101,2 +115,20 @@ class CompletarLoginSocialUseCase(ICompletarLoginSocialUseCase):
             self.eventos.publicar(ProveedorVinculadoEvent(usuario_id, perfil.proveedor.nombre, perfil.email or ""))
         return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.VINCULAR, transaccion.volver)
+
+    def _reautenticar(self, transaccion: TransaccionSocial, perfil: PerfilExterno) -> LoginSocialCompletadoOutputDTO:
+        """Módulo 92, ejercicio 3: el step-up de una cuenta sin contraseña. La identidad tiene que ser de ESA cuenta, el
+        proveedor tiene que haber autenticado en esta ida (auth_time) y, con el MFA activo, esto no vale: un
+        proveedor es un primer factor (el step-up es con el segundo)."""
+        usuario_id = transaccion.usuario_id
+        if self.identidades.dueno(perfil.proveedor, perfil.sub) != usuario_id:
+            raise IdentidadDeOtraCuentaException(proveedor=perfil.proveedor.nombre)
+        exigir_reautenticacion(perfil, transaccion)  # ReautenticacionNoRecienteException
+        if self.segundos.de(usuario_id).activo:
+            raise CodigoNoValidoException(
+                "Con la verificación en dos pasos activa, confirma con tu app o con una passkey."
+            )
+        actual = self.sesiones.autenticacion(transaccion.sid)
+        if actual is None:
+            raise SesionCerradaException()
+        self.sesiones.reautenticada(transaccion.sid, actual.con(Factor.PROVEEDOR, self.reloj.ahora()))
+        return LoginSocialCompletadoOutputDTO(usuario_id, Proposito.REAUTENTICAR, transaccion.volver)
diff --git a/backend/usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py b/backend/usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py
--- a/backend/usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py
+++ b/backend/usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py
@@ -1,3 +1,3 @@
-# usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py — la ida al proveedor (módulo 91)
+# usuarios/application/empezar_login_social_use_case/empezar_login_social_use_case.py — la ida al proveedor (módulos 91 y 92)
 #
 # Gastos es aquí el CLIENTE (Relying Party): manda el navegador al proveedor y, a la vuelta, canjea el code desde el
@@ -6,4 +6,5 @@
 import secrets
 
+from core.application.ports.i_reloj import IReloj
 from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
     EmpezarLoginSocialInputDTO,
@@ -18,4 +19,5 @@ from usuarios.application.ports.i_proveedores import IProveedores
 from usuarios.application.ports.i_transacciones import ITransacciones
 from usuarios.domain.enums.proposito import Proposito
+from usuarios.domain.exceptions.proveedor_no_disponible_exception import ProveedorNoDisponibleException
 from usuarios.domain.services.destino_seguro import destino_seguro
 from usuarios.domain.vo.transaccion_social import TransaccionSocial
@@ -23,11 +25,14 @@ from usuarios.domain.vo.transaccion_social import TransaccionSocial
 
 class EmpezarLoginSocialUseCase(IEmpezarLoginSocialUseCase):
-    def __init__(self, *, proveedores: IProveedores, transacciones: ITransacciones):
-        self.proveedores, self.transacciones = proveedores, transacciones
+    def __init__(self, *, proveedores: IProveedores, transacciones: ITransacciones, reloj: IReloj):
+        self.proveedores, self.transacciones, self.reloj = proveedores, transacciones, reloj
 
     def ejecutar(self, entrada: EmpezarLoginSocialInputDTO) -> IdaAlProveedorOutputDTO:
-        if (entrada.proposito is Proposito.VINCULAR) != (entrada.usuario_id is not None):
-            raise ValueError("Vincular es para un usuario concreto, y solo vincular")
+        if (entrada.proposito in (Proposito.VINCULAR, Proposito.REAUTENTICAR)) != (entrada.usuario_id is not None):
+            raise ValueError("Vincular y reautenticar son para un usuario concreto, y solo eso")
         proveedor = self.proveedores.de(entrada.proveedor)
+        reautenticar = entrada.proposito is Proposito.REAUTENTICAR
+        if reautenticar and not proveedor.reautentica:  # GitHub: OAuth 2.0 sin ID token, no dice cuándo
+            raise ProveedorNoDisponibleException("Con ese proveedor no se puede confirmar quién eres.")
         transaccion = TransaccionSocial(
             proveedor=entrada.proveedor,
@@ -38,5 +43,7 @@ class EmpezarLoginSocialUseCase(IEmpezarLoginSocialUseCase):
             volver=destino_seguro(entrada.volver, autorizar=entrada.proposito is Proposito.AUTORIZAR),
             usuario_id=entrada.usuario_id,
+            sid=entrada.sid,
+            desde=int(self.reloj.ahora().timestamp()) if reautenticar else None,
             pkce=proveedor.usa_pkce(),  # la vuelta canjea según lo que pidió la ida
         )
         return IdaAlProveedorOutputDTO(
```

**En la API**, `POST /auth/social/<proveedor>/reautenticar/` con el JWT de la sesión (la ida necesita saber qué sesión es: por eso no es un enlace como el de entrar), la vuelta redirige a la página de la que se salió con `?reautenticada=google`, y el GET de `reautenticar/` solo ofrece proveedores que puedan reautenticar, y ninguno con MFA:

```python
# usuarios/infrastructure/api/v1/views/reautenticar_social_view.py — el step-up con el proveedor (módulo 92, ej. 3)
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.application.empezar_login_social_use_case.dtos.empezar_login_social_input_dto import (
    EmpezarLoginSocialInputDTO,
)
from usuarios.domain.enums.proposito import Proposito
from usuarios.domain.enums.proveedor import Proveedor
from usuarios.domain.exceptions.sesion_cerrada_exception import SesionCerradaException
from usuarios.infrastructure import container
from usuarios.infrastructure.api.sessions.peticion import sid_de
from usuarios.infrastructure.api.v1.views.cookie_social import recordar


class ReautenticarSocialView(APIView):
    """Módulo 92, ejercicio 3: POST con el JWT de la SPA: la URL del proveedor para confirmar quién eres (step-up de una
    cuenta sin contraseña). A la vuelta, la sesión de este JWT queda reautenticada y se vuelve a `volver`."""

    throttle_scope = "social"

    def post(self, request, proveedor, **kwargs):
        entrada = EmpezarLoginSocialInputDTO(
            Proveedor.de(proveedor), Proposito.REAUTENTICAR, volver=str(request.data.get("volver") or "/"),
            usuario_id=request.user.pk, sid=sid_de(request),
        )  # fmt: skip
        if not entrada.sid:
            raise SesionCerradaException()
        ida = container.empezar_login_social().ejecutar(entrada)
        respuesta = Response({"url": ida.url})
        recordar(respuesta, entrada.proveedor, ida)
        return respuesta
```

```diff
diff --git a/backend/usuarios/infrastructure/api/v1/urls.py b/backend/usuarios/infrastructure/api/v1/urls.py
--- a/backend/usuarios/infrastructure/api/v1/urls.py
+++ b/backend/usuarios/infrastructure/api/v1/urls.py
@@ -6,4 +6,5 @@ from usuarios.infrastructure.api.v1.views.acceso_view import AccesoView
 from usuarios.infrastructure.api.v1.views.cambiar_password_view import CambiarPasswordView
 from usuarios.infrastructure.api.v1.views.cerrar_las_demas_view import CerrarLasDemasView
+from usuarios.infrastructure.api.v1.views.codigos_recuperacion_view import CodigosRecuperacionView
 from usuarios.infrastructure.api.v1.views.completar_registro_view import CompletarRegistroView
 from usuarios.infrastructure.api.v1.views.confirmar_recuperacion_view import ConfirmarRecuperacionView
@@ -19,4 +20,5 @@ from usuarios.infrastructure.api.v1.views.passkeys_view import PasskeysView
 from usuarios.infrastructure.api.v1.views.proveedores_sociales_view import ProveedoresSocialesView
 from usuarios.infrastructure.api.v1.views.quitar_proveedor_view import QuitarProveedorView
+from usuarios.infrastructure.api.v1.views.reautenticar_social_view import ReautenticarSocialView
 from usuarios.infrastructure.api.v1.views.reautenticar_view import ReautenticarView
 from usuarios.infrastructure.api.v1.views.refresh_view import RefreshView
@@ -51,4 +53,7 @@ urlpatterns = [
     path("social/<str:proveedor>/entrar/", EntrarSocialView.as_view(), name="social-entrar"),
     path("social/<str:proveedor>/vincular/", VincularSocialView.as_view(), name="social-vincular"),
+    path(
+        "social/<str:proveedor>/reautenticar/", ReautenticarSocialView.as_view(), name="social-reautenticar"
+    ),  # 92 ej. 3
     path("social/<str:proveedor>/vuelta/", VueltaSocialView.as_view(), name="social-vuelta"),
     path("acceso/", AccesoView.as_view(), name="auth-acceso"),
@@ -63,4 +68,5 @@ urlpatterns = [
     path("seguridad/totp/", TotpView.as_view(), name="auth-totp"),
     path("seguridad/totp/confirmar/", ConfirmarTotpView.as_view(), name="auth-totp-confirmar"),
+    path("seguridad/recuperacion/", CodigosRecuperacionView.as_view(), name="auth-recuperacion"),  # ej. 2
     path("seguridad/passkeys/reto/", RetoRegistroPasskeyView.as_view(), name="auth-passkeys-reto"),
     path("seguridad/passkeys/", PasskeysView.as_view(), name="auth-passkeys"),
diff --git a/backend/usuarios/infrastructure/api/v1/views/reautenticar_view.py b/backend/usuarios/infrastructure/api/v1/views/reautenticar_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/reautenticar_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/reautenticar_view.py
@@ -1,3 +1,3 @@
-# usuarios/infrastructure/api/v1/views/reautenticar_view.py — el step-up: volver a demostrar quién eres (módulo 92)
+# usuarios/infrastructure/api/v1/views/reautenticar_view.py — el step-up: volver a demostrar quién eres (módulo 92 y su ejercicio 3)
 from django.conf import settings
 from rest_framework.response import Response
@@ -22,6 +22,8 @@ class ReautenticarView(APIView):
         admitidos = ["totp", "passkey"] if factores.totp else ["contrasena", "passkey"]
         disponibles = [f for f in factores.lista if f in admitidos]
+        # Sin MFA ni contraseña ni passkeys, con un proveedor que pueda volver a pedir la contraseña (ejercicio 3)
+        reautentican = {p.id for p in container.listar_proveedores().ejecutar() if p.reautentica}
         acceso = container.obtener_acceso().ejecutar(ObtenerAccesoInputDTO(request.user.pk))
-        proveedores = [i.proveedor for i in acceso.identidades]
+        proveedores = [] if factores.totp else [i.proveedor for i in acceso.identidades if i.proveedor in reautentican]
         return Response(
             {"factores": disponibles, "proveedores": proveedores, "max_age": settings.REAUTENTICACION_SEGUNDOS}
diff --git a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
--- a/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
+++ b/backend/usuarios/infrastructure/api/v1/views/vuelta_social_view.py
@@ -51,4 +51,6 @@ class VueltaSocialView(VistaPublicaAuth):
             if hecho.proposito is Proposito.VINCULAR:
                 respuesta = a_la_spa("/acceso", vinculada=proveedor)
+            elif hecho.proposito is Proposito.REAUTENTICAR:  # módulo 92, ej. 3: de vuelta a la página, ya confirmado
+                respuesta = a_la_spa(hecho.volver, reautenticada=proveedor)
             elif hecho.proposito is Proposito.AUTORIZAR:
                 # Ejercicio 3: la sesión del authorization server (la de Django, cookie solo para /api/oauth/), por
@@ -82,4 +84,6 @@ class VueltaSocialView(VistaPublicaAuth):
                 case Proposito.VINCULAR:
                     respuesta = a_la_spa("/acceso", error_social=error.codigo, proveedor=proveedor)
+                case Proposito.REAUTENTICAR:  # módulo 92, ejercicio 3
+                    respuesta = a_la_spa(error.contexto["volver"], error_social=error.codigo, proveedor=proveedor)
                 case Proposito.AUTORIZAR:  # ejercicio 3: al login del authorization server, con la misma petición
                     datos = {"next": error.contexto["volver"], "error_social": error.codigo, "proveedor": proveedor}
```

**En la SPA**, el diálogo pide la URL con el JWT y navega a ella. Al volver, la sesión ya es reciente y la persona repite lo que iba a hacer (la petición original no se puede repetir sola: la página se ha recargado). Sin nada con qué confirmarlo (una cuenta solo con GitHub), «Salir»: una sesión nueva es reciente por definición.

```diff
diff --git a/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.html b/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.html
--- a/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.html
+++ b/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.html
@@ -20,12 +20,16 @@
       <button mat-stroked-button class="w-full" (click)="conPasskey()">Usar una passkey</button>
     }
-    @if (!f.factores.length) {
+    @if (!f.factores.length && f.proveedores.length) {
+      <!-- Ejercicio 3: una cuenta sin contraseña lo confirma con su proveedor (max_age=0 y auth_time) -->
       <p class="text-sm">
-        Tu cuenta no tiene contraseña: vuelve a entrar con
-        {{ social.nombre(f.proveedores[0]) }}.
+        Tu cuenta no tiene contraseña: confírmalo en {{ social.nombre(f.proveedores[0]) }}. Volverás
+        aquí; repite entonces lo que ibas a hacer.
       </p>
       <button mat-stroked-button class="w-full" (click)="conProveedor(f.proveedores[0])">
-        Entrar con {{ social.nombre(f.proveedores[0]) }}
+        Confirmar con {{ social.nombre(f.proveedores[0]) }}
       </button>
+    } @else if (!f.factores.length) {
+      <p class="text-sm">Sal y vuelve a entrar para confirmarlo.</p>
+      <button mat-stroked-button class="w-full" (click)="salir()">Salir</button>
     }
   }
diff --git a/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.ts b/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.ts
--- a/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.ts
+++ b/frontend/src/app/core/auth/dialogo-reautenticar/dialogo-reautenticar.ts
@@ -11,4 +11,5 @@ import { FactoresReautenticacion } from '../../api/tipos';
 import { APP_CONFIG } from '../../config';
 import { ErrorApi } from '../../http/errores';
+import { AuthStore } from '../auth-store';
 import { esCancelacion, Passkeys } from '../passkeys';
 import { Navegador, Social } from '../social';
@@ -32,4 +33,5 @@ export class DialogoReautenticar {
   private readonly ref = inject<MatDialogRef<DialogoReautenticar, boolean>>(MatDialogRef);
   private readonly navegador = inject(Navegador);
+  private readonly auth = inject(AuthStore);
   protected readonly passkeys = inject(Passkeys);
   protected readonly social = inject(Social);
@@ -70,7 +72,19 @@ export class DialogoReautenticar {
   }
 
-  /** Sin contraseña ni passkeys: una entrada nueva con su proveedor (vuelve a esta misma página). */
-  protected conProveedor(proveedor: string) {
-    this.navegador.ir(this.social.urlEntrar(proveedor, location.pathname));
+  /** Ejercicio 3: la ida al proveedor para ESTA sesión (con el JWT); a la vuelta, la sesión ya es reciente. */
+  protected async conProveedor(proveedor: string) {
+    const { url } = await lastValueFrom(
+      this.http.post<{ url: string }>(
+        `${this.api}/auth/social/${encodeURIComponent(proveedor)}/reautenticar/`,
+        { volver: location.pathname },
+      ),
+    );
+    this.navegador.ir(url);
+  }
+
+  /** Sin nada con qué confirmarlo (GitHub no dice cuándo se autenticó): una sesión nueva lo es por definición. */
+  protected salir() {
+    this.ref.close(false);
+    this.auth.logout();
   }
 
```

Los tests, con el proveedor simulado con respx del módulo 91 (`autorizar(url, sub=…, auth_time=…)` pone en su ID token los *claims* que se le den): con un `auth_time` de ahora vale; sin él, o de hace una hora, no; el Google de otra persona no confirma nada; y GitHub ni se ofrece.

```python
# backend/usuarios/tests/infrastructure/api/v1/test_reautenticar_con_proveedor.py
"""Módulo 92, ejercicio 3: el step-up de una cuenta sin contraseña, con su proveedor (max_age=0 y auth_time)."""

import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client
from rest_framework.test import APIClient

from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container
from usuarios.models import IdentidadExterna
from usuarios.tests.infrastructure.api.v1.test_social_api import SPA, S, destino, login_google, vuelta
from usuarios.tests.infrastructure.ayudas_mfa import A

pytestmark = pytest.mark.django_db


@pytest.fixture
def ana(proveedores, time_machine):
    """Creada con Google (sin contraseña), con su sesión de la SPA abierta hace 6 minutos: ya no es "reciente"."""
    login_google(Client(), proveedores.google, sub="sub-ana")
    usuario = IdentidadExterna.objects.get(sub="sub-ana").usuario
    sesion = container.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.PROVEEDOR))
    spa = APIClient()
    spa.credentials(HTTP_AUTHORIZATION=f"Bearer {sesion.tokens.access}")
    time_machine.move_to(datetime.now(UTC) + timedelta(minutes=6))
    return spa


def ida(spa, proveedor="google"):
    r = spa.post(S + f"{proveedor}/reautenticar/", {"volver": "/seguridad"})
    navegador = Client()
    navegador.cookies[f"social_{proveedor}"] = r.cookies[f"social_{proveedor}"].value  # el navegador de la SPA
    return r.json()["url"], navegador


def test_sin_contrasena_se_confirma_con_el_proveedor_y_la_accion_se_puede_hacer(ana, proveedores):
    assert ana.post(A + "seguridad/totp/").status_code == 401  # una acción sensible: hace falta el step-up
    assert ana.get(A + "reautenticar/").json() == {"factores": [], "proveedores": ["google"], "max_age": 300}
    url, navegador = ida(ana)
    peticion = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert peticion["max_age"] == "0"  # que vuelva a pedir la contraseña…
    assert json.loads(peticion["claims"]) == {"id_token": {"auth_time": {"essential": True}}}  # …y diga cuándo
    datos = proveedores.google.autorizar(url, sub="sub-ana", auth_time=int(time.time()))
    assert destino(vuelta(navegador, "google", datos)) == (f"{SPA}/seguridad", {"reautenticada": "google"})
    assert ana.post(A + "seguridad/totp/").status_code == 200  # ya es reciente


@pytest.mark.parametrize("auth_time", [None, "hace una hora"])
def test_si_el_proveedor_no_vuelve_a_autenticar_no_vale(ana, proveedores, auth_time):
    url, navegador = ida(ana)
    claims = {} if auth_time is None else {"auth_time": int(time.time()) - 3600}  # su sesión de Google, sin más
    r = vuelta(navegador, "google", proveedores.google.autorizar(url, sub="sub-ana", **claims))
    assert destino(r) == (
        f"{SPA}/seguridad", {"error_social": "reautenticacion_no_reciente", "proveedor": "google"}
    )  # fmt: skip
    assert ana.post(A + "seguridad/totp/").status_code == 401


def test_el_google_de_otra_persona_no_confirma_nada(ana, proveedores):
    url, navegador = ida(ana)
    datos = proveedores.google.autorizar(url, sub="sub-de-otro", auth_time=int(time.time()))
    assert destino(vuelta(navegador, "google", datos))[1]["error_social"] == "identidad_de_otra_cuenta"


def test_github_no_dice_cuando_se_autentico(ana):
    r = ana.post(S + "github/reautenticar/", {"volver": "/seguridad"})
    assert (r.status_code, r.json()["type"]) == (404, "proveedor_no_disponible")
```

### La contraprueba de los ejercicios

```text
FALLA (bien)  ej1: el backoffice exige una sesión de dos factores   1 failed, 1 warning in 0.69s
FALLA (bien)  ej1: contraseña + proveedor no abren el backoffice    2 failed, 1 warning in 0.88s
FALLA (bien)  ej1: lo que cuenta es la sesión, no la cuenta         1 failed, 1 warning in 0.88s
FALLA (bien)  ej2: los códigos anteriores dejan de valer            1 failed, 1 warning in 1.20s
FALLA (bien)  ej2: regenerarlos es una acción sensible              1 failed, 1 warning in 1.40s
FALLA (bien)  ej3: auth_time posterior al step-up                   2 failed, 1 warning in 1.10s
FALLA (bien)  ej3: la identidad es de esa cuenta                    1 failed, 1 warning in 0.85s
FALLA (bien)  ej3: con MFA, el step-up es con el segundo factor     1 failed, 1 warning in 0.20s

Todas las defensas tienen su test.
```

### La verificación

```text
All checks passed!
2180 files already formatted
No changes detected
Contracts: 26 kept, 0 broken.
899 passed, 1 skipped, 5 warnings in 94.85s
All matched files use Prettier code style!
      Tests  58 passed (58)
Application bundle generation complete.
  21 passed (1.5m)
```

Con los tres ejercicios: 899 tests de *backend* (16 más), 58 de Vitest y 21 E2E (el de soporte, ahora con su segundo factor), todo en verde; `lint-imports` con los mismos 26 contratos.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How would you add two-factor authentication to an existing app without leaving gaps?" (¿Cómo añadirías 2FA a una aplicación existente sin dejar huecos?)</summary>

**In English:** First I'd find every place where a session gets created. In my project there were four: password and social login, both in the SPA and on the pages of our own OAuth authorization server, plus passkey login. They all go through a single "start session" use case, so the 2FA rule lives there: if the account has MFA and the first factor isn't enough, it returns a "second factor pending" result instead of a session. The pending state is server-side, short-lived, single-use and limited to five attempts, and the browser only holds an opaque key in an HttpOnly cookie. Then I have a test that walks through every door with only the first factor and asserts none of them yields a session, including the OAuth authorize and device flows that depend on the authorization server session.

**En castellano:** la clave es "una regla, un sitio". Si el entrevistador pregunta por el MFA del proveedor (Google), di que no cuenta porque no se puede comprobar (92a §1).
</details>

<details>
<summary>"What do you need to get right when verifying TOTP codes?" (¿Qué hay que hacer bien al comprobar códigos TOTP?)</summary>

**In English:** Four things beyond calling the library. Accept a code only once: I store the last accepted time step per account and reject that step and any earlier one, which is what RFC 6238 asks for; the library's verify method only says yes or no, so I iterate the window myself to know which step matched. Keep the window small, one step either side, because each extra step is another valid code for someone guessing. Rate-limit per account with progressive delays, not just per IP or per login attempt, and make sure the failure counter is committed even though the request fails. And only activate MFA after the user proves their app works by entering a first valid code. Comparisons are constant-time.

**En castellano:** el número que convence: con ±1 paso valen 3 códigos de un millón; sin límite, un día de intentos acierta con más del 90 %; con el bloqueo progresivo, menos del 0,1 %.
</details>

<details>
<summary>"How do you store TOTP secrets and recovery codes?" (¿Cómo guardas los secretos TOTP y los códigos de recuperación?)</summary>

**In English:** Differently, because they're used differently. A TOTP secret is shared: the server needs it in plaintext to compute the expected code, so it can't be hashed. I encrypt it at rest with Fernet, using a dedicated key from the environment, not the database and not Django's secret key, and with MultiFernet so the key can be rotated: add the new key first, re-encrypt everything with a management command, then drop the old one. Recovery codes only need to be compared, so they're hashed: each has a short selector to find the row and a verifier hashed with PBKDF2 and a salt, they're shown once, and using one is a conditional update so two concurrent requests can't both spend it.

**En castellano:** añade el matiz del *runbook*: si se filtran a la vez la base de datos y la clave, rotar no sirve; hay que pedir a todo el mundo que vuelva a activar el MFA.
</details>

<details>
<summary>"Why are passkeys phishing-resistant and one-time codes aren't?" (¿Por qué las passkeys resisten el phishing y los códigos de un solo uso no?)</summary>

**In English:** A one-time code doesn't know where it's typed. A fake site can ask for the password and the code and relay both to the real site within the code's lifetime. With WebAuthn, the browser binds the ceremony to the origin: it only offers credentials registered for the site's relying party ID, the client data it hands to the authenticator includes the origin written by the browser, not by the page, and the authenticator signs a hash of the RP ID. So on a look-alike domain the passkey isn't even offered, and if a response were relayed, the server would see the wrong origin and RP ID and reject it. There's nothing for the user to type or for an attacker to forward.

**En castellano:** NIST 800-63B-4 lo dice así: los OTP no son resistentes al *phishing*; WebAuthn sí. Y un sistema AAL2 tiene que **ofrecer** una opción resistente.
</details>

<details>
<summary>"What's the difference between using a passkey as a second factor and as a passwordless login?" (¿Passkey como segundo factor o para entrar sin contraseña?)</summary>

**In English:** As a second factor, the user is already identified by the password, so I send allowCredentials with that account's credentials only, and user verification is preferred. For passwordless, I don't know who the user is yet, so the credential must be discoverable, a resident key, the options carry no allowCredentials, and user verification is required: the fingerprint or device PIN is what makes the passkey alone count as two factors. The authenticator returns the user handle, a random per-account identifier, never the email or database ID, and I check it matches the owner of the credential before verifying the signature. I also use conditional mediation so passkeys show up in the email field's autofill.

**En castellano:** el *user handle* aleatorio es un detalle de privacidad que se valora: el autenticador lo guarda, y no debe identificar a nadie fuera de Gastos.
</details>

<details>
<summary>"What is the signature counter in WebAuthn for, and what about synced passkeys?" (¿Para qué sirve el contador de firmas y qué pasa con las passkeys sincronizadas?)</summary>

**In English:** An authenticator may keep a counter that increases with every signature. If a response arrives with a counter that isn't higher than the one stored, there may be two copies of the key, a cloned authenticator, so the verification fails. The catch is that the library only checks it if you pass the stored count; passing zero every time silently disables it. Synced passkeys from Apple or Google always report zero, because several devices share the key, and the spec says not to check when both values are zero. So I store whatever comes back and always pass it: it protects hardware keys and doesn't break synced ones. I also record the backup state flag to tell hardware-bound from synced passkeys in the amr claim.

**En castellano:** la contraprueba lo comprueba: con el contador a 0 fijo, el test del clon pasa, y por eso falla la contraprueba si se quita.
</details>

<details>
<summary>"How did you implement step-up authentication in a single-page app?" (¿Cómo implementaste el step-up en una SPA?)</summary>

**In English:** Sensitive endpoints, like changing the password, disabling MFA, adding a passkey or deleting a household, require that the session authenticated within the last five minutes. If not, the API answers 401 with the RFC 9470 challenge: a WWW-Authenticate header with error "insufficient_user_authentication" and max_age. An HTTP interceptor in the SPA recognizes that specific challenge, as opposed to an expired token, opens a "confirm it's you" dialog and, once confirmed, retries the original request. The key design choice is that the authentication time lives server-side in the session record, not in the JWT: reauthenticating updates the session, so the same access token works on retry and the component never knows it happened. With MFA enabled, step-up requires the second factor; the password alone isn't enough.

**En castellano:** menciona que un *token* OAuth de una aplicación conectada nunca pasa el *step-up*: esas acciones no se delegan.
</details>

<details>
<summary>"With stateless JWTs, how do you let users see and revoke their sessions?" (Con JWT sin estado, ¿cómo ves y cierras sesiones?)</summary>

**In English:** I made the session a first-class record. Each login creates a session row with an ID, device description, approximate network, factors and authentication time, and the session ID goes into the refresh token as a claim; simplejwt copies claims to the access token and to each rotated refresh token, so the ID survives rotation. The row also keeps the ID of the current refresh token, so only that one renews the session: a rotated token that comes back means someone copied it, and the session is closed for both. Closing a session marks the row closed, so the refresh endpoint stops renewing it, and puts the session ID in Redis for the access token's lifetime, ten minutes, so the authentication class rejects live access tokens immediately. That's one Redis lookup per request, not a database query. With that, the token blacklist isn't needed, and the database doesn't store any refresh token, only token IDs. Third-party OAuth grants are separate: they're delegations, listed under connected apps, and revoked there.

**En castellano:** la frase clave: "a JWT can't be revoked by itself, so you keep a small amount of state where it matters".
</details>

<details>
<summary>"How would a client application know whether the user used MFA?" (¿Cómo sabe una aplicación cliente si la persona usó MFA?)</summary>

**In English:** Through the ID token. OpenID Connect defines auth_time, when the user last actively authenticated; amr, the methods used, with registered values from RFC 8176 like pwd, otp, hwk, swk, user and mfa; and acr, an authentication context class the server defines, in my case one for single-factor and one for multi-factor, published in the discovery document. In our authorization server the library set auth_time to the user's last login anywhere and didn't emit amr or acr, so I store the real authentication with the authorization code, carry it to the refresh token family when the code is redeemed, and add it to every ID token of that grant. A client that needs MFA checks acr or amr and, if it needs recent authentication, auth_time. It can also ask for it up front: acr_values with the multi-factor class sends a single-factor session back to the login, and if the account has no second factor the answer is login_required.

**En castellano:** no confundir `auth_time` (cuándo se autenticó) con `iat` (cuándo se emitió el *token*).
</details>

<details>
<summary>"How do you stop brute force on 2FA without letting attackers lock users out?" (¿Cómo frenas la fuerza bruta del 2FA sin que un atacante bloquee a los usuarios?)</summary>

**In English:** Layers. Per-IP throttling for scripts, a five-attempt limit per pending login, and a per-account progressive lock: every five consecutive failures add a delay that doubles, capped at an hour, with a Retry-After header. Delays alone aren't enough against a patient attacker, so there's an absolute ceiling, as NIST asks: at a hundred consecutive failures the second factor stays locked until the user recovers the account through the email link, which also changes the password the attacker has. The lockout risk is bounded because reaching the second-factor step already requires the first factor: someone who can lock Ana's MFA already has her password, which is the real incident, and she gets an email after five failures and at the ceiling. Passkeys don't have this problem at all, since there's nothing to guess.

**En castellano:** los detalles de implementación que demuestran experiencia: el contador de fallos tiene que guardarse **fuera** del *rollback* de la petición que falla; la espera se calcula acotada (un `2 ** n` sin límite acaba desbordando); y si el fallo no se puede guardar, el intento cuenta como bloqueado (*fail closed*), no como un 500 que se puede repetir gratis.
</details>

<details>
<summary>"Should you trust the identity provider's MFA when users sign in with Google?" (¿Te fías del MFA del proveedor cuando entran con Google?)</summary>

**In English:** Only if you can verify it. Google and Apple don't tell you in the ID token whether the user used a second factor; Microsoft Entra can, but it depends on each tenant's admin policy. If I can't check it, it doesn't count: a user who enabled MFA in my app is asked for it after signing in with Google too. If the business requires relying on the provider, the right way is to require a specific acr or amr value and verify it in the token, with a provider that actually emits it, rather than assuming. And for the same reason, signing in with Google and confirming with my own password isn't two factors: both are something you know, so a session counts as multi-factor only with a possession or inherence factor, like a TOTP code or a passkey.

**En castellano:** "si no lo puedo comprobar, no cuenta" vale para el MFA del proveedor y para el `auth_time` del *step-up* con proveedor (ejercicio 3).
</details>

<details>
<summary>"Passkeys don't work on our preview deployments. Why, and what would you do?" (Las passkeys no funcionan en las previews. ¿Por qué y qué harías?)</summary>

**In English:** A passkey is bound to its relying party ID, a domain, and the browser only allows an RP ID that's the page's domain or a registrable suffix of it. Preview URLs on vercel.app are each a different registrable domain, and vercel.app itself is a public suffix, so it can't be the RP ID. WebAuthn's Related Origin Requests let an RP list other origins in a well-known file, but browsers cap it at five distinct labels, which doesn't scale to one URL per pull request. So I hide passkeys on previews and test them locally, where localhost works over HTTP, and on staging, which has its own stable domain and its own passkeys.

**En castellano:** la otra mitad: el `rp_id` sale de `FRONTEND_URL`; cambiar de dominio en producción deja inservibles las *passkeys* registradas.
</details>

---

## 23. Cierre de la serie: la autenticación de Gastos, entera

Tres módulos, un sistema. Esto es lo que hay y lo que protege cada pieza.

### 23.1 El sistema

![Las cuatro puertas de Gastos llegan a IniciarSesionUseCase, que decide el segundo factor y abre la sesión con su sid, sus factores y su auth_time](img/92-puertas.svg)

| Pieza | Módulo | Qué hace |
|---|---|---|
| **Contraseña** con el *hasher* de Django y su política | 35 | El primer factor de siempre |
| **Sesión de la SPA**: *access* JWT de 10 min en memoria, *refresh* en *cookie* `HttpOnly`, `Strict`, solo para `/api/v1/auth/`, que rota (desde el 92, solo el vigente renueva la sesión) | 35, 92 | Un XSS no se lleva una sesión duradera; un CSRF no tiene a qué apuntar |
| **Gastos como *authorization server*** (django-oauth-toolkit): *authorization code* + PKCE, *refresh* con rotación y detección de reutilización, *client credentials*, *device flow*, ID tokens RS256 con JWKS y *discovery*, revocación | 90 | Otras aplicaciones (`gastos-cli`) actúan en nombre de Ana sin conocer su contraseña, con *scopes* |
| **La API como *resource server***: *scope* **y** rol en el hogar | 90 | Un *token* delegado nunca hace más que la persona ni más que lo concedido |
| **«Aplicaciones conectadas»** | 90 (ej. 1) | Retirar un acceso al momento |
| **Gastos como cliente OIDC** de Google, GitHub y Apple, con el patrón BFF | 91 | Entrar sin otra contraseña; los *tokens* del proveedor no llegan al navegador |
| **Identidad = (proveedor, `sub`)**, vincular solo desde dentro | 91 | Nada de *account takeover* por un email |
| **`IniciarSesionUseCase`**: el único sitio donde se abre una sesión | 91-92 | Cada regla nueva (cuenta activa, MFA) vale en todas las puertas |
| **TOTP** (cifrado, un uso, ±1 paso) y **códigos de recuperación** | 92 | Una contraseña robada no basta |
| ***Passkeys*** (WebAuthn) | 92 | Entrar sin contraseña y sin *phishing* posible |
| **Bloqueo progresivo** con techo (100 fallos) y *fail closed* | 92 | Adivinar un código cuesta más que la vida del código; en el techo, solo recuperando la cuenta |
| ***Step-up*** (RFC 9470) | 92 | Una sesión olvidada abierta no desactiva el MFA ni borra un hogar |
| **Sesiones con `sid`**, caducidad, detección de reutilización y «Cerrar las demás» | 92 | Una sesión robada se corta al momento, desde otro dispositivo o al reutilizar su *refresh*; la base de datos no guarda *refresh tokens* |
| **Avisos por email** (dispositivo nuevo, cambios de seguridad, fallos del segundo factor, *refresh* reutilizado, recuperación, proveedor vinculado) | 91-92 | Ana se entera |
| **`amr`, `acr`, `auth_time`** en el ID token; **`prompt`, `max_age` y `acr_values`** cumplidos en el *authorization server* | 90-92 | Los clientes saben cómo y cuándo se autenticó, y pueden exigirlo |

### 23.2 Qué protege cada pieza

| Amenaza | Defensas en Gastos |
|---|---|
| Contraseña filtrada en otra web (*credential stuffing*) | Límite de `login`; MFA; *passkeys*; aviso de dispositivo nuevo |
| *Phishing* de contraseña y código | *Passkeys* (origen y `rp_id` en la firma); el consentimiento y el *login* del *authorization server* solo en páginas de Gastos |
| Adivinar códigos | ±1 paso; 5 intentos por *login* pendiente (contados antes de comprobar); bloqueo progresivo por cuenta con techo de 100 fallos hasta recuperar la cuenta; *fail closed*; aviso por email; *throttling* por IP |
| Reutilizar un código visto | `ultimo_paso` (TOTP); códigos de recuperación de un solo uso |
| Copia de la base de datos | Contraseñas y códigos con *hash*; secretos TOTP cifrados con una clave de fuera; *passkeys*: solo claves públicas; *tokens* OAuth con *hash*; de la SPA, solo el `jti` de cada *refresh* |
| XSS en la SPA | *Access* de 10 min en memoria; *refresh*, *login* pendiente y reto de la *passkey* en *cookies* `HttpOnly`; los *tokens* del proveedor nunca en el navegador; acciones sensibles con *step-up* |
| CSRF | *Cookies* `SameSite=Strict` limitadas a `/api/v1/auth/`; `state` en OAuth; la API con *bearer tokens* |
| *Code injection* y *mix-up* en OAuth | PKCE, `nonce`, `state` de un solo uso, una vuelta por proveedor, `iss` en la respuesta (RFC 9207) |
| *Token* de otra aplicación | `aud` y `azp` validados; algoritmos de una lista blanca |
| *Account takeover* por email | Identidad por (proveedor, `sub`); vincular solo desde dentro; email verificado para crear |
| *Refresh token* robado | Rotación con detección de reutilización: en OAuth, la familia (módulo 90); en la SPA, la sesión con su `jti` vigente (módulo 92), que se cierra y avisa |
| Sesión olvidada abierta | *Step-up*; «Sesiones» y «Cerrar las demás»; las sesiones caducan; cambiar o recuperar la contraseña las cierra todas; salir del *authorization server* cierra la suya. el servicio de estadísticas (por Kafka) y los WebSocket abiertos se enteran del cierre (92b §16.5) |
| Contraseña robada, y la víctima la recupera | La recuperación cierra todas las sesiones (y desbloquea el segundo factor); el aviso enseña las aplicaciones conectadas para retirar la que no reconozca |
| Contraseña + proveedor como "dos factores" | `multifactor` exige un factor de cada tipo (o una *passkey* con verificación del usuario): el *backoffice* y `acr` no se abren con dos contraseñas |
| Un cliente que necesita una autenticación reciente o de dos factores | `prompt=login`, `max_age` y `acr_values` cumplidos en el *authorization server*; el consentimiento no lo decide la URL (`approval_prompt`) |
| Aplicación conectada comprometida | *Scopes* mínimos; *scope* y rol; «Aplicaciones conectadas»; nada sensible se delega |
| Autenticador clonado | El contador de firmas (con llaves de *hardware*) |
| Quedarse fuera de la cuenta | Códigos de recuperación; nunca sin la última forma de entrar; el MFA se activa con un primer código bueno |

### 23.3 Lo que queda fuera (y cómo lo harías)

- **WebAuthn en las páginas del *authorization server*.** Hoy, sin JavaScript, solo TOTP y recuperación; una cuenta que solo tiene *passkeys* no puede autorizar `gastos-cli`. Un poco de JavaScript en esa página (o mandar el *login* del *authorization server* a la SPA con una vuelta firmada) lo resolvería, con los mismos *use cases*.
- **Recuperar la cuenta sin el móvil ni los códigos.** Hoy solo la salva una *passkey* (que entra sin segundo paso): no hay un flujo para eso, ni una acción de soporte. Uno serio pide verificar la identidad, deja un periodo de espera con avisos al email de la cuenta y queda en la auditoría, porque es el camino que más buscan los atacantes.
- **Autenticación por riesgo**: pedir el segundo factor también a cuentas sin MFA cuando algo no cuadra (país nuevo, dispositivo nuevo y muchas peticiones). Necesita datos y cuidado con los falsos positivos; es lo que dan los servicios de identidad.
- ***Passkeys* primero**: ofrecer crear una *passkey* tras cada *login* con contraseña (las *conditional create* que ya admiten algunos navegadores) y, con el tiempo, cuentas sin contraseña.
- ***Tokens* ligados al cliente**: DPoP (RFC 9449) o mTLS, para que un *access token* robado no se pueda usar desde otra máquina. Más útil para clientes como `gastos-cli` que para la SPA.
- **Autenticación reciente para dar acceso a una aplicación.** Hoy el consentimiento no pide *step-up* y avisa por email (92a §6.1, 92b §16.4). Con aplicaciones de terceros que escriben, lo prudente es exigir un `auth_time` de menos de unos minutos en la pantalla de consentimiento: `AutorizarView` ya sabe mandar al *login* cuando la autenticación es más antigua de lo que pide `max_age`, así que es la misma regla con un `max_age` del servidor.
- **SSO empresarial** (SAML u OIDC con el IdP de cada empresa) si Gastos tuviera clientes corporativos (módulo 90 §8.2).

---

## 🎤 Batería final: autenticación y autorización

Preguntas de toda la serie (módulos 35, 90, 91 y 92), de las que salen en entrevistas de *backend* y *full stack*. La respuesta, en inglés, para decirla; la explicación, en castellano.

<details>
<summary>"What's the difference between authentication and authorization?" (¿Autenticación y autorización?)</summary>

**In English:** Authentication answers who you are: proving an identity with factors like a password, a one-time code or a passkey. Authorization answers what you're allowed to do: given that identity, or a delegated token, which resources and actions are permitted. OAuth 2.0 is an authorization framework, for delegation; OpenID Connect adds authentication on top of it, with the ID token. In my project, login, MFA and sessions are authentication; scopes plus the user's role in each household are authorization, and the API checks both on every request.

**En castellano:** el error clásico es decir "usamos OAuth para el *login*": OAuth delega acceso; quien dice quién es la persona es OIDC.
</details>

<details>
<summary>"Where should a single-page app keep its tokens?" (¿Dónde guarda los tokens una SPA?)</summary>

**In English:** Not in localStorage, where any XSS can read them and they persist. My setup is a short-lived access token, ten minutes, kept only in memory, and a refresh token in an HttpOnly, Secure, SameSite=Strict cookie scoped to the auth endpoints, so JavaScript can't read it and it isn't sent with ordinary API calls. On page load the SPA calls the refresh endpoint to get a new access token. XSS can still make requests while the page is open, which is why sensitive actions require step-up, but it can't steal a long-lived credential. For third-party providers, the backend-for-frontend pattern keeps their tokens on the server entirely.

**En castellano:** el módulo 90 §5 compara las opciones (memoria, *cookie*, BFF completo con *cookie* de sesión). Lo importante es poder justificar la elegida.
</details>

<details>
<summary>"Sessions or JWTs?" (¿Sesiones o JWT?)</summary>

**In English:** It's not either-or. JWT access tokens are cheap to verify and work well across services, like our statistics microservice, but they can't be revoked by themselves. Server-side sessions are easy to revoke and list, but need a lookup. I use short-lived JWT access tokens for the API and keep state where it matters: a session record identified by a claim in the refresh token, which allows listing and revoking sessions, a cached closed-session check for immediate revocation, and the authentication time for step-up. For server-rendered pages, like the authorization server's login and consent, a classic Django session is simpler and right.

**En castellano:** mostrar que conoces el coste: "stateless" tiene un precio (no se revoca), y se paga con un poco de estado bien puesto.
</details>

<details>
<summary>"How do refresh token rotation and reuse detection work?" (¿Rotación y detección de reutilización de refresh tokens?)</summary>

**In English:** Every time a refresh token is used, the server issues a new one and invalidates the old one. If an old token is presented again, either the legitimate client or an attacker has a stolen copy; the server can't tell which, so it revokes the whole token family and forces a new login. That turns a stolen refresh token into a short-lived problem. RFC 9700 recommends it for public clients. In my authorization server it's handled by django-oauth-toolkit's token families; in the SPA, the session row stores the current token ID and renews only with it, with a conditional update so two requests can't both rotate, and a reused token closes the session. The one exception is a few seconds of grace for the previous token, because two browser tabs starting at once race for the same cookie; that token only gets an access token, never a new refresh token.

**En castellano:** el detalle de la "familia" es lo que separa una respuesta de libro de una de quien lo ha hecho.
</details>

<details>
<summary>"Explain the authorization code flow with PKCE, and why the implicit flow is gone." (El flujo authorization code con PKCE y por qué ya no se usa implicit.)</summary>

**In English:** The client creates a random code verifier and sends its SHA-256 hash, the challenge, with the authorization request, along with a random state. The user authenticates and consents at the authorization server, which redirects back with a short-lived, single-use code. The client checks the state and exchanges the code plus the original verifier at the token endpoint; only whoever started the flow knows the verifier, so a stolen or injected code is useless. The implicit flow returned tokens directly in the redirect URL fragment, where they leak through history, referrers and logs, with no way to bind them to the client. RFC 9700 says the password grant must not be used and the implicit grant should not, and requires PKCE for public clients (recommended for confidential ones); the OAuth 2.1 draft goes further: it leaves both grants out and requires PKCE for every client that uses the authorization code flow.

**En castellano:** añade la *redirect URI* exacta (sin comodines) y, para OIDC, el `nonce`.
</details>

<details>
<summary>"What do you validate in a JWT or ID token?" (¿Qué validas en un JWT o un ID token?)</summary>

**In English:** The algorithm against an allow-list, never trusting the header, to avoid "none" and algorithm confusion attacks; the signature with the right key, found by key ID in the issuer's JWKS; the issuer exactly; the audience, which must be me; expiry and issued-at with small clock skew; and, for an ID token from a login I started, the nonce. For HMAC-signed tokens the key must be at least as long as the hash output, 256 bits for HS256. And I read what my library validates by default: some only check issuer and audience if you pass them explicitly.

**En castellano:** en el módulo 91 el Pruébalo lo enseña con Authlib: el ID token de otra aplicación pasa si no le das tu `client_id`.
</details>

<details>
<summary>"How do you handle 'Sign in with Google' securely?" (¿Cómo haces seguro «Entrar con Google»?)</summary>

**In English:** The backend is the OIDC client, a backend for frontend: it creates state, nonce and a PKCE verifier stored server-side, redirects to Google, exchanges the code with its client secret, validates the ID token fully, and issues our own session, the same as password login. Google's tokens never reach the browser. Accounts are keyed by provider and subject, never by email; an existing account with the same email isn't auto-linked, the user links it from their settings while signed in. Then the provider login goes through the same session-start use case as everything else, so MFA applies to it too.

**En castellano:** las tres ideas: BFF, (proveedor, `sub`) y "la misma puerta que la contraseña".
</details>

<details>
<summary>"How do you design authorization for a multi-tenant app?" (¿Cómo diseñas la autorización en una aplicación multi-tenant?)</summary>

**In English:** Every query is scoped to the tenant, a household in my case, through the user's membership, never by trusting an ID from the request: that prevents IDOR, reading another tenant's data by changing an ID. Roles are per membership, admin, member or reader, and checked in the domain and the API. For delegated access, a token carries scopes, and an action needs both the scope and the role: the intersection, so a token can never do more than its user or more than what was granted. Support staff use a separate backoffice with explicit permissions, a two-factor session and an audit log. Relationship-based models like Zanzibar are the next step if sharing gets complex.

**En castellano:** el módulo 90 §7 compara RBAC, ABAC y ReBAC; Gastos es RBAC por hogar con la intersección de *scopes*.
</details>

<details>
<summary>"A user reports their account was taken over. What do you have in place, and what do you do?" (A un usuario le han robado la cuenta: ¿qué tienes y qué haces?)</summary>

**In English:** Detection: new-device and security-change emails to the account's own address, and a sessions page showing device, approximate network and last use. Response: the user, or support, closes all sessions, which stops refresh tokens and rejects live access tokens immediately; changing the password does the same; they review and revoke connected apps and linked providers, and rotate MFA and recovery codes. Prevention for next time: MFA or a passkey, which makes stolen passwords useless. On our side, audit logs show what was done, and if it looks like credential stuffing across accounts, tighter rate limits and checking passwords against breach lists.

**En castellano:** ordenar la respuesta en detectar, contener y prevenir suena a alguien que ha estado de guardia.
</details>

<details>
<summary>"How should passwords be stored and what password rules make sense today?" (¿Cómo guardar contraseñas y qué reglas tienen sentido hoy?)</summary>

**In English:** With a slow, salted password hash: Argon2id, scrypt, bcrypt or PBKDF2 with a high iteration count, which is Django's default; never fast hashes or encryption. For rules, current NIST guidance favors length over complexity: a reasonable minimum length, allow long passphrases and all characters, check against lists of breached and common passwords, and don't force periodic changes or composition rules. Rate-limit login attempts, and offer MFA and passkeys, because even a perfect hash doesn't help when the password was reused elsewhere.

**En castellano:** "no rotes contraseñas cada 90 días" es una respuesta que el entrevistador quiere oír, con su porqué.
</details>

<details>
<summary>"How does a CLI or a TV app sign in without a browser on the device?" (¿Cómo entra una CLI o una tele sin navegador?)</summary>

**In English:** A CLI on a machine with a browser uses the authorization code flow with PKCE and a loopback redirect, like our gastos-cli. A device without a usable browser uses the device authorization grant, RFC 8628: it gets a device code and a short user code, shows the user a URL and the code, and polls the token endpoint while the user approves on their phone or laptop. In both cases the user authenticates on the authorization server's own pages, with MFA, and the device never sees the password.

**En castellano:** el *device flow* es el ejercicio 3 del módulo 90; con el 92, sus páginas piden el segundo factor como las demás.
</details>

<details>
<summary>"How does machine-to-machine authentication work?" (¿Autenticación entre máquinas?)</summary>

**In English:** With the client credentials grant: a confidential client authenticates with its own credentials at the token endpoint and gets an access token for itself, with limited scopes, no user involved. The API treats it as a service principal and only allows what those scopes cover. Secrets live in a secret manager and are rotated; where possible, asymmetric client authentication, a signed JWT or mutual TLS, is better than a shared secret. Between our own services, Django signs the SPA's JWT with a private RSA key and publishes the public one in a JWKS; the statistics service validates the signature, the audience and the issuer with it, so a service that can verify a token can't mint one.

**En castellano:** entre los servicios de Gastos, el JWT de la SPA va firmado con RS256 (módulo 85) y el servicio de estadísticas saca la clave pública del JWKS de Django (módulo 90 §6): quien puede comprobar un token no puede fabricarlo.
</details>

<details>
<summary>"How do you protect cookie-based authentication against CSRF?" (¿Cómo proteges contra CSRF la autenticación con cookies?)</summary>

**In English:** First, keep credential cookies off ordinary API calls: the API uses bearer tokens in a header, which a cross-site form can't add. The refresh cookie is SameSite=Strict and scoped to the auth path, so cross-site requests don't carry it. Server-rendered forms, like the authorization server's login and consent, use Django's CSRF tokens. OAuth redirects carry a single-use state bound to the browser's transaction. Where a cookie must be SameSite=None, like the transaction cookie for Apple's form_post callback, it isn't a credential by itself and is useless without the matching state.

**En castellano:** saber **por qué** una *cookie* es `None` y otra `Strict` es lo que se pregunta después.
</details>

<details>
<summary>"If you built authentication for a new product today, what would you choose?" (Si montaras hoy la autenticación de un producto nuevo, ¿qué elegirías?)</summary>

**In English:** Unless authentication is part of the product, I'd use a mature library or an identity provider: django-allauth with its headless API for a Django app, or a hosted identity service if there's enterprise SSO in the roadmap. I'd make passkeys the primary sign-in, with conditional UI and the option to add one after any password login, keep passwords and social login as fallbacks, and offer TOTP as a second factor with recovery codes. Sessions with short-lived tokens, a sessions page, step-up for sensitive actions, and security notifications from day one. Having built it once, I know which questions to ask the library: replay protection, rate limits, how it treats the provider's MFA, and where the session state lives.

**En castellano:** cierra la serie: no se trata de escribirlo siempre, sino de saber elegir y configurar.
</details>
