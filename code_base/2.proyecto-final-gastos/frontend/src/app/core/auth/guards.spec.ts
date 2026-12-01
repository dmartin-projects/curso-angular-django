import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';

import { AuthStore } from './auth-store';
import { conSesion } from './guards';

@Component({ template: '' })
class Vacia {}

describe('conSesion', () => {
  it('sin sesión manda al login con la URL entera, query string incluida', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'login', component: Vacia },
          { path: 'hogares/:id/presupuestos', component: Vacia, canMatch: [conSesion] },
        ]),
        { provide: AuthStore, useValue: { autenticado: signal(false) } },
      ],
    });
    const router = TestBed.inject(Router);

    await router.navigateByUrl('/hogares/3/presupuestos?mes=2026-10');

    expect(router.url).toBe('/login?volver=%2Fhogares%2F3%2Fpresupuestos%3Fmes%3D2026-10');
  });
});
