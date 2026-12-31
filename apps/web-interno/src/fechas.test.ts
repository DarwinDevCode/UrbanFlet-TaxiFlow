import { diaLocal, finDelDia, inicioDelDia } from "@urbanflet/shared-ui";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

describe("fechas en hora de Ecuador", () => {
  beforeAll(() => {
    vi.stubEnv("TZ", "America/Guayaquil");
  });
  afterAll(() => {
    vi.unstubAllEnvs();
  });

  it("un viaje de las 20:08 UTC se muestra a las 15:08", () => {
    expect(new Date("2026-12-30T20:08:16.092000Z").getHours()).toBe(15);
  });

  it("un viaje de la noche pertenece al día local, no al siguiente", () => {
    expect(diaLocal("2026-12-31T01:30:00Z")).toBe("2026-12-30");
  });

  it("el filtro de un día abarca ese día completo en hora local", () => {
    expect(inicioDelDia("2026-12-30")).toBe("2026-12-30T05:00:00.000Z");
    expect(finDelDia("2026-12-30")).toBe("2026-12-31T04:59:59.999Z");
  });
});
