import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { proveedoresDeTest } from '../../../testing/proveedores';
import { MovimientoNuevo } from '../interfaces/movimientos.models';
import { MovimientosApi } from './movimientos-api';

describe('MovimientosApi: escrituras seguras (módulo 39)', () => {
  const gasto = {
    fecha: '2026-10-01',
    importe: '-2.40',
    concepto: 'Pan',
    cuenta: 5,
  } as MovimientoNuevo;

  function configurar() {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    return { api: TestBed.inject(MovimientosApi), http: TestBed.inject(HttpTestingController) };
  }

  it('el alta lleva Idempotency-Key: la que se le da, o una nueva en cada llamada', () => {
    const { api, http } = configurar();
    api.crear(1, gasto, 'alta-1').subscribe();
    api.crear(1, gasto).subscribe();
    api.crear(1, gasto).subscribe();
    const claves = http
      .match('/api/v1/hogares/1/movimientos/')
      .map((r) => r.request.headers.get('Idempotency-Key'));
    expect(claves[0]).toBe('alta-1');
    expect(claves[1]).toMatch(/^[0-9a-f-]{36}$/);
    expect(claves[2]).not.toBe(claves[1]);
  });

  it('editar lleva If-Match con la versión leída, entre comillas (es una ETag)', () => {
    const { api, http } = configurar();
    api.actualizar(1, 7, gasto, 3).subscribe();
    const r = http.expectOne('/api/v1/hogares/1/movimientos/7/');
    expect(r.request.method).toBe('PUT');
    expect(r.request.headers.get('If-Match')).toBe('"3"');
  });
});
