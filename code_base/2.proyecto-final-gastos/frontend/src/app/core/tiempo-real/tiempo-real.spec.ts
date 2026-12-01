import { esperaTrasCierre } from './tiempo-real';

describe('esperaTrasCierre', () => {
  it('crece 1 s, 2 s, 4 s… y se queda en 30 s', () => {
    expect([0, 1, 2, 3, 4, 5, 6, 20].map(esperaTrasCierre)).toEqual([
      1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000, 30_000,
    ]);
  });
});
