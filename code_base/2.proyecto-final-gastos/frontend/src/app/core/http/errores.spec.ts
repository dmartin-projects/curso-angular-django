import { HttpClient } from '@angular/common/http';
import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';

import { proveedoresDeTest } from '../../testing/proveedores';

describe('erroresInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  const descargar = () =>
    firstValueFrom(http.get('/api/v1/informes/2026-10/pdf/', { responseType: 'blob' }));

  it('en una descarga, el error de la API se lee del Blob', async () => {
    const descarga = descargar();
    const problema = { type: 'no_encontrado', title: 'No existe.', request_id: 'r1' };
    ctrl
      .expectOne('/api/v1/informes/2026-10/pdf/')
      .flush(new Blob([JSON.stringify(problema)], { type: 'application/problem+json' }), {
        status: 404,
        statusText: 'Not Found',
      });
    await expect(descarga).rejects.toMatchObject({
      status: 404,
      tipo: 'no_encontrado', // no "application/problem+json", el `type` del Blob
      titulo: 'No existe.',
      requestId: 'r1',
    });
  });

  it('un Blob que no es JSON (la página de error de un proxy): el error genérico', async () => {
    const descarga = descargar();
    ctrl
      .expectOne('/api/v1/informes/2026-10/pdf/')
      .flush(new Blob(['<html>502</html>'], { type: 'text/html' }), {
        status: 502,
        statusText: 'Bad Gateway',
      });
    await expect(descarga).rejects.toMatchObject({
      status: 502,
      tipo: 'error',
      titulo: 'Error inesperado.',
    });
  });
});
