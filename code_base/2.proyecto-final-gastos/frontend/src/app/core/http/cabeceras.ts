import { HttpInterceptorFn } from '@angular/common/http';
import { inject, LOCALE_ID } from '@angular/core';

import { APP_CONFIG } from '../config';

/** Idioma y zona del navegador en cada petición a la API de Django, que es quien los lee (módulos 28 y 30). */
export const cabecerasInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith(inject(APP_CONFIG).apiUrl)) return next(req);
  return next(
    req.clone({
      setHeaders: {
        'Accept-Language': inject(LOCALE_ID),
        // si ya trae uno (el informe de ErroresGlobales lleva la referencia del aviso), se respeta
        'X-Request-ID': req.headers.get('X-Request-ID') ?? crypto.randomUUID(),
      },
    }),
  );
};
