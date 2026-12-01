import { inject, InjectionToken } from '@angular/core';

import { AppConfig } from './interfaces/config.models';

/**
 * La configuración de la app (módulo 45), en un solo sitio: quien necesita una URL de la API la construye con
 * `inject(APP_CONFIG).apiUrl`. La página y la API comparten origen (el proxy de `ng serve` en desarrollo, el del
 * servidor en producción), así que las URL son rutas relativas iguales en todos los entornos y no hace falta un
 * environment por entorno. Con factory: existe aunque nadie lo provea; un test la cambia con useValue.
 */
export const APP_CONFIG = new InjectionToken<AppConfig>('APP_CONFIG', {
  providedIn: 'root',
  factory: () => ({ apiUrl: '/api/v1' }),
});

/** ¿La petición va a NUESTRA API? A ninguna otra URL va el token. En un contexto de inyección (los interceptores lo son). */
export function esApiPropia(url: string): boolean {
  return url.startsWith(inject(APP_CONFIG).apiUrl);
}

/** Rutas de la app a las que se navega desde varios sitios (guards, login, cierre de sesión…). */
export const RUTA_LOGIN = '/login';
export const RUTA_HOGARES = '/hogares';
