import { ErrorHandler } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { ErrorApi } from '../http/errores';
import { CLIENTE_CONSULTAS } from './cliente-consultas';

describe('CLIENTE_CONSULTAS', () => {
  function configurar() {
    const handleError = vi.fn();
    TestBed.configureTestingModule({
      providers: [{ provide: ErrorHandler, useValue: { handleError } }],
    });
    return { cliente: TestBed.inject(CLIENTE_CONSULTAS), handleError };
  }

  const fallar = (error: unknown) => () => Promise.reject(error);

  it('una mutation sin onError que falla: el error llega a ErrorHandler', async () => {
    const { cliente, handleError } = configurar();
    const error = new ErrorApi(409, 'conflicto', 'Alguien lo ha cambiado.');
    const mutation = cliente.getMutationCache().build(cliente, { mutationFn: fallar(error) });
    await expect(mutation.execute(undefined)).rejects.toBe(error);
    expect(handleError).toHaveBeenCalledExactlyOnceWith(error);
  });

  it('una con onError propio ya lo trata: no llega', async () => {
    const { cliente, handleError } = configurar();
    const onError = vi.fn();
    const mutation = cliente
      .getMutationCache()
      .build(cliente, { mutationFn: fallar(new Error('x')), onError });
    await expect(mutation.execute(undefined)).rejects.toThrow('x');
    expect(onError).toHaveBeenCalled();
    expect(handleError).not.toHaveBeenCalled();
  });
});
