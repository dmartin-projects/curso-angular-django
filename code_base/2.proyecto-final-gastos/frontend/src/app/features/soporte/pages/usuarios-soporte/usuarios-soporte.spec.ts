import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { Avisos } from '../../../../core/http/avisos';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import UsuariosSoporte from './usuarios-soporte';

/**
 * TanStack Query resuelve en sus propias promesas, y mientras una query o una mutation espera su respuesta,
 * whenStable() también espera (son pending tasks): unos turnos del bucle de eventos y pintar.
 */
async function turno(fixture: { detectChanges(): void }) {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 10));
  fixture.detectChanges();
}

describe('UsuariosSoporte', () => {
  it('si la API no deja (403), el interruptor vuelve a su sitio', async () => {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    const ctrl = TestBed.inject(HttpTestingController);
    vi.spyOn(TestBed.inject(Avisos), 'error').mockImplementation(() => undefined); // el 403 lo avisa el interceptor
    const fixture = TestBed.createComponent(UsuariosSoporte);
    await fixture.whenStable();
    const usuario = {
      id: 4,
      email: 'ana@example.com',
      nombre: 'Ana',
      apellidos: '',
      is_active: true,
      is_staff: false,
    };
    ctrl
      .expectOne((r) => r.url === '/api/v1/backoffice/usuarios/')
      .flush({ count: 1, next: null, previous: null, results: [usuario] });
    await turno(fixture);
    const interruptor = () =>
      (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>(
        'button[role="switch"]',
      )!;
    expect(interruptor().getAttribute('aria-checked')).toBe('true');

    interruptor().click(); // el grupo Soporte no tiene change_usuario
    await turno(fixture);
    ctrl
      .expectOne('/api/v1/backoffice/usuarios/4/')
      .flush(
        { type: 'sin_permiso', title: 'No tienes permiso.' },
        { status: 403, statusText: 'Forbidden' },
      );
    await turno(fixture);
    ctrl // onSettled vuelve a pedir la lista, que trae lo mismo
      .expectOne((r) => r.url === '/api/v1/backoffice/usuarios/')
      .flush({ count: 1, next: null, previous: null, results: [usuario] });
    await turno(fixture);

    expect(interruptor().getAttribute('aria-checked')).toBe('true');
    ctrl.verify();
  });
});
