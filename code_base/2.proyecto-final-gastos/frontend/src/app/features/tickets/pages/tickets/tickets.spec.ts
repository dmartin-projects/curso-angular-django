import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { HogarStore } from '../../../../core/hogar/hogar-store';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import Tickets from './tickets';

/** TanStack Query resuelve en sus propias promesas (y mientras espera, whenStable() también): turnos y pintar. */
async function turno(fixture: { detectChanges(): void }) {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 10));
  fixture.detectChanges();
}

const ticket = (id: number) => ({
  id,
  estado: 'procesado',
  tipo: 'image/jpeg',
  nombre_original: `t${id}.jpg`,
  creado: '2026-10-15T10:00:00Z',
  datos_ia: { comercio: `Comercio ${id}` },
  movimiento: null,
});

describe('Tickets', () => {
  it('con más de 20, pagina: el ticket 21 está en la página 2', async () => {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    TestBed.inject(HogarStore).seleccionar(3);
    const ctrl = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(Tickets);
    await turno(fixture);
    ctrl.match((r) => r.url === '/api/v1/hogares/3/cuentas/').forEach((r) => r.flush([]));
    const primera = ctrl.expectOne((r) => r.url === '/api/v1/hogares/3/tickets/');
    expect(primera.request.params.get('page')).toBe('1');
    primera.flush({
      count: 21,
      next: '…?page=2',
      previous: null,
      results: [...Array(20)].map((_, i) => ticket(i + 1)),
    });
    await turno(fixture);
    const pagina = fixture.nativeElement as HTMLElement;
    expect(pagina.querySelectorAll('li a')).toHaveLength(20);

    pagina.querySelector<HTMLButtonElement>('button[aria-label="Next page"]')!.click();
    await turno(fixture);
    const segunda = ctrl.expectOne((r) => r.url === '/api/v1/hogares/3/tickets/');
    expect(segunda.request.params.get('page')).toBe('2');
    segunda.flush({ count: 21, next: null, previous: '…', results: [ticket(21)] });
    await turno(fixture);
    expect(pagina.textContent).toContain('Comercio 21');
  });
});
