import { describe, expect, it } from "vitest";
import { calcularTasaCancelacion } from "./tasaCancelacion";

const fila = (periodo: string, zona_origen_id: string, cancelados: number, solicitados: number) => ({
  periodo,
  zona_origen_id,
  cancelados,
  solicitados,
});

describe("calcularTasaCancelacion", () => {
  it("con 10 viajes y 2 cancelaciones por motivos distintos muestra 20 %", () => {
    const filas = [fila("2026-12", "Z-CENTRO", 1, 10), fila("2026-12", "Z-CENTRO", 1, 10)];
    expect(calcularTasaCancelacion(filas)).toBeCloseTo(0.2);
  });

  it("suma los viajes de cada mes y de cada zona por separado", () => {
    const filas = [
      fila("2026-11", "Z-CENTRO", 2, 10),
      fila("2026-12", "Z-CENTRO", 1, 10),
      fila("2026-12", "Z-CENTRO", 1, 10),
      fila("2026-12", "Z-SAN-CAMILO", 1, 20),
    ];
    expect(calcularTasaCancelacion(filas)).toBeCloseTo(5 / 40);
  });

  it("sin datos no inventa un porcentaje", () => {
    expect(calcularTasaCancelacion([])).toBeNull();
  });
});
