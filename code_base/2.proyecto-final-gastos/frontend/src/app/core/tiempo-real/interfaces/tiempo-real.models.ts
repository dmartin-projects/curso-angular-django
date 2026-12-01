import { Notificacion } from '../../api/tipos';

/** Mensajes que envía el consumer de Channels (módulo 76). */
export type MensajeWs =
  | { tipo: 'conectado'; no_leidas: number }
  | { tipo: 'pong' }
  | {
      tipo: 'notificacion';
      datos: Pick<
        Notificacion,
        'id' | 'tipo' | 'titulo' | 'mensaje' | 'enlace' | 'hogar' | 'creado'
      >;
    }
  | { tipo: 'evento'; evento: string; hogar: number; datos: Record<string, unknown> };

/** El estado del WebSocket, para enseñarlo en la interfaz. */
export type EstadoConexion = 'desconectado' | 'conectando' | 'conectado';
