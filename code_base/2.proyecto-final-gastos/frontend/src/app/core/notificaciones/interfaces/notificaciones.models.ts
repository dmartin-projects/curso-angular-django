import { MensajeWs } from '../../tiempo-real/interfaces/tiempo-real.models';

/** Una notificación tal como llega por el WebSocket (módulo 76). */
export type NotificacionRecibida = Extract<MensajeWs, { tipo: 'notificacion' }>['datos'];
