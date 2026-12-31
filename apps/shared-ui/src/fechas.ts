/** Día del calendario local (AAAA-MM-DD) al que pertenece un instante recibido del backend en UTC. */
export function diaLocal(instante: string | Date): string {
  const d = new Date(instante);
  const dos = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
}

/** Límites de un día elegido en un filtro (AAAA-MM-DD), en UTC para enviarlos al backend. */
export const inicioDelDia = (dia: string): string => new Date(`${dia}T00:00:00`).toISOString();
export const finDelDia = (dia: string): string => new Date(`${dia}T23:59:59.999`).toISOString();
