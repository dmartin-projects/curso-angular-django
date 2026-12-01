/** Los filtros rápidos del panel de soporte. */
export type FiltroPanel = 'atascado' | 'error' | 'revisar';

/** Los filtros de un listado del backoffice, tal cual van en la query string. */
export type ParamsListado = Record<string, string | number | boolean>;
