/**
 * Tras un despliegue, los chunks de la versión anterior ya no están en el servidor (su nombre lleva
 * el hash del contenido): una pestaña abierta desde antes falla al cargar una ruta lazy o un
 * import() ("Failed to fetch dynamically imported module"). La salida es recargar: el index.html
 * nuevo trae los chunks nuevos. Una sola vez: si vuelve a fallar enseguida, el problema es otro (el
 * servidor caído, sin red) y recargar en bucle no lo arregla.
 */
const CLAVE = 'recarga-por-fallo-de-carga';
const VENTANA_MS = 10_000;

/** Lo que dicen Chrome, Firefox y Safari (y webpack, por si una librería lo usa). */
const FALLO_DE_CARGA = new RegExp(
  [
    'Failed to fetch dynamically imported module', // Chrome
    'error loading dynamically imported module', // Firefox
    'Importing a module script failed', // Safari
    'Loading chunk [\\w-]+ failed', // webpack
  ].join('|'),
  'i',
);

export function esFalloDeCarga(error: unknown): boolean {
  const mensaje = error instanceof Error ? error.message : String(error ?? '');
  return FALLO_DE_CARGA.test(mensaje);
}

/** Recarga (a `destino`, o a la página actual) si no se ha recargado por esto hace un momento. */
export function recargarUnaVez(
  destino?: string,
  ir: (url: string) => void = (url) => location.assign(url),
): boolean {
  if (typeof location === 'undefined') return false; // en el servidor (SSR) no hay nada que recargar
  try {
    const ultima = Number(sessionStorage.getItem(CLAVE) ?? 0);
    if (Date.now() - ultima < VENTANA_MS) return false;
    sessionStorage.setItem(CLAVE, String(Date.now()));
  } catch {
    return false; // sin sessionStorage (modo privado estricto) no hay guarda: mejor no arriesgar un bucle
  }
  ir(destino ?? location.href);
  return true;
}
