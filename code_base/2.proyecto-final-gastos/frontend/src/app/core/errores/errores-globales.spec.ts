import { HttpTestingController } from '@angular/common/http/testing';
import { ErrorHandler } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { proveedoresDeTest } from '../../testing/proveedores';
import { Avisos } from '../http/avisos';
import { ErrorApi } from '../http/errores';
import { ErroresGlobales } from './errores-globales';

describe('ErroresGlobales (el ErrorHandler de la app)', () => {
  function configurar() {
    TestBed.configureTestingModule({
      providers: [...proveedoresDeTest(), { provide: ErrorHandler, useClass: ErroresGlobales }],
    });
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const avisos = TestBed.inject(Avisos);
    return {
      manejador: TestBed.inject(ErrorHandler),
      http: TestBed.inject(HttpTestingController),
      aviso: vi.spyOn(avisos, 'error').mockImplementation(() => undefined),
    };
  }
  afterEach(() => vi.restoreAllMocks());

  it('un error de JavaScript: aviso con referencia y el informe con esa misma referencia', () => {
    const { manejador, http, aviso } = configurar();
    manejador.handleError(new TypeError("Cannot read properties of undefined (reading 'id')"));
    const referencia = (aviso.mock.calls[0][0] as string).split('referencia: ')[1];
    expect(referencia).toMatch(/^[0-9a-f-]{36}$/);
    const informe = http.expectOne('/api/v1/errores-cliente/');
    expect(informe.request.method).toBe('POST');
    expect(informe.request.body.mensaje).toContain("reading 'id'");
    expect(informe.request.body.pila).toContain('TypeError');
    expect(informe.request.headers.get('X-Request-ID')).toBe(referencia);
    informe.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('un error de la API no se vuelve a avisar ni a informar (ya lo hizo el interceptor)', () => {
    const { manejador, http, aviso } = configurar();
    const error = new ErrorApi(403, 'sin_permiso', 'No tienes permiso.', {}, 'req-1');
    error.avisado = true;
    manejador.handleError(error);
    expect(aviso).not.toHaveBeenCalled();
    http.expectNone('/api/v1/errores-cliente/');
  });

  it('uno que el interceptor no avisó (un 404) y nadie capturó: su título, sin informe', () => {
    const { manejador, http, aviso } = configurar();
    manejador.handleError(new ErrorApi(404, 'no_encontrado', 'El informe ya no existe.'));
    expect(aviso).toHaveBeenCalledExactlyOnceWith('El informe ya no existe.');
    http.expectNone('/api/v1/errores-cliente/'); // Django ya lo tiene
  });

  it('un error en bucle no inunda los logs: como mucho 10 informes', () => {
    const { manejador, http } = configurar();
    for (let i = 0; i < 25; i++) manejador.handleError(new Error(`fallo ${i}`));
    expect(http.match('/api/v1/errores-cliente/')).toHaveLength(10);
  });
});
