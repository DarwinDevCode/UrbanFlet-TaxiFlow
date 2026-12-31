export interface FilaTasaCancelacion {
  periodo: string;
  zona_origen_id: string;
  cancelados: number;
  solicitados: number;
}

/**
 * Tasa global de cancelación (0 a 1) a partir del informe `rpt_tasa_cancelacion`.
 *
 * El informe trae una fila por motivo y en todas repite el total de viajes
 * solicitados de ese mes y zona. Los cancelados se suman directamente; los
 * solicitados se cuentan una sola vez por mes y zona.
 */
export function calcularTasaCancelacion(filas: FilaTasaCancelacion[]): number | null {
  const cancelados = filas.reduce((total, fila) => total + fila.cancelados, 0);
  const solicitadosPorMesYZona = new Map(filas.map((f) => [`${f.periodo}|${f.zona_origen_id}`, f.solicitados]));
  const solicitados = [...solicitadosPorMesYZona.values()].reduce((total, n) => total + n, 0);
  return solicitados > 0 ? cancelados / solicitados : null;
}
