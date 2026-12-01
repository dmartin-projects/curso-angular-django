import { HttpClient, HttpContext } from '@angular/common/http';
import { ErrorHandler, inject, Injector, Service } from '@angular/core';

import { APP_CONFIG } from '../config';
import { Avisos } from '../http/avisos';
import { SIN_AVISO_ERROR } from '../http/contexto';
import { ErrorApi } from '../http/errores';
import { esFalloDeCarga, recargarUnaVez } from './recarga';

/** Como mucho, estos informes por pestaña: un error en un bucle no inunda los logs. */
const MAXIMO_INFORMES = 10;

/**
 * Lo que nadie ha capturado: una excepción en un component, una Promise rechazada sin catch
 * (provideBrowserGlobalErrorListeners los trae aquí). Sin esto, el usuario no ve nada y nadie se entera. Con
 * esto: un aviso con una referencia, el error en los logs de Django (y en Sentry) con esa misma referencia como
 * X-Request-ID, y la recarga si es un chunk perdido tras un despliegue (módulo 51).
 */
@Service()
export class ErroresGlobales implements ErrorHandler {
  // ErrorHandler se crea muy pronto: HttpClient y Avisos, cuando hacen falta (sin ciclos de DI)
  private readonly injector = inject(Injector);
  private informes = 0;

  handleError(error: unknown): void {
    if (esFalloDeCarga(error) && recargarUnaVez()) return; // un despliegue nuevo: a por él
    if (error instanceof ErrorApi) {
      // De la API: Django ya lo tiene, no se informa. Un 400, 404, 409 o 412 no lo avisa el interceptor (casi
      // siempre lo trata la pantalla); si ha llegado aquí, nadie lo hizo, y el usuario tiene que verlo
      if (!error.avisado) this.injector.get(Avisos).error(error.titulo);
      return;
    }
    console.error(error);
    const referencia = crypto.randomUUID();
    this.injector
      .get(Avisos)
      .error(`Algo ha fallado en la aplicación. Si se repite, da esta referencia: ${referencia}`);
    if (this.informes++ < MAXIMO_INFORMES) this.informar(error, referencia);
  }

  private informar(error: unknown, referencia: string): void {
    const e = error instanceof Error ? error : new Error(String(error));
    this.injector
      .get(HttpClient)
      .post(
        `${this.injector.get(APP_CONFIG).apiUrl}/errores-cliente/`,
        {
          mensaje: e.message.slice(0, 500),
          pila: (e.stack ?? '').slice(0, 5000),
          url: location.pathname,
        },
        {
          headers: { 'X-Request-ID': referencia }, // la del aviso: así se encuentra en los logs
          context: new HttpContext().set(SIN_AVISO_ERROR, true),
        },
      )
      .subscribe({ error: () => undefined }); // si no se puede informar, no hay nada más que hacer
  }
}
