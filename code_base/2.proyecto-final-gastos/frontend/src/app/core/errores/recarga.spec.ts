import { esFalloDeCarga, recargarUnaVez } from './recarga';

describe('Fallo de carga de un chunk tras un despliegue', () => {
  afterEach(() => {
    sessionStorage.clear();
    vi.useRealTimers();
  });

  it('reconoce el error de Chrome, Firefox y Safari, y nada más', () => {
    for (const m of [
      'Failed to fetch dynamically imported module: https://x/chunk-ABC.js',
      'error loading dynamically imported module: https://x/chunk-ABC.js',
      'Importing a module script failed.',
    ]) {
      expect(esFalloDeCarga(new TypeError(m)), m).toBe(true);
    }
    expect(
      esFalloDeCarga(new TypeError("Cannot read properties of undefined (reading 'id')")),
    ).toBe(false);
    expect(esFalloDeCarga(undefined)).toBe(false);
  });

  it('recarga una vez; si vuelve a fallar enseguida, no entra en bucle', () => {
    vi.useFakeTimers();
    const ir = vi.fn();
    expect(recargarUnaVez('/movimientos?q=pan', ir)).toBe(true);
    expect(ir).toHaveBeenCalledWith('/movimientos?q=pan');
    vi.advanceTimersByTime(3000); // la página recargada vuelve a fallar: otra cosa va mal
    expect(recargarUnaVez('/movimientos?q=pan', ir)).toBe(false);
    vi.advanceTimersByTime(15_000); // otro despliegue más tarde: vuelve a valer
    expect(recargarUnaVez('/presupuestos', ir)).toBe(true);
    expect(ir).toHaveBeenCalledTimes(2);
  });
});
