"""Pruebas de caracterización de los informes que leen ClickHouse.

El doble reemplaza al driver (`clickhouse_connect.get_client`), no a funciones
del proyecto: así la misma prueba vale antes y después de reorganizar quién abre
y cierra la conexión. Antes no había pruebas con datos sobre estos informes.
"""

import re
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from src.auditoria import router as auditoria_router
from src.captacion import service as captacion
from src.core import db_clickhouse
from src.cumplimiento import service as cumplimiento
from src.estrategico import service as estrategico
from src.flota import service as flota
from src.mantenimiento import service as mantenimiento
from src.plataforma import service as plataforma
from src.recaudacion import service as recaudacion
from src.viajes import service as viajes


class ClienteFalso:
    """Responde las consultas de `core/db_clickhouse.py` con filas en memoria."""

    def __init__(self, tablas: dict[str, list[dict]], error: Exception | None = None) -> None:
        self.tablas = tablas
        self.error = error
        self.cierres = 0

    def query(self, sql: str, parameters: dict | None = None) -> SimpleNamespace:
        if self.error is not None:
            raise self.error
        filas = self.tablas.get(re.search(r"FROM (\S+)", sql).group(1), [])
        if "SELECT max(actualizado_en)" in sql:
            return SimpleNamespace(result_rows=[(datetime(2026, 12, 1) if filas else None,)])
        if "SELECT DISTINCT fecha_datos" in sql:
            return SimpleNamespace(result_rows=[(f,) for f in sorted({fila["fecha_datos"] for fila in filas})])
        columnas = tuple(filas[0]) if filas else ()
        return SimpleNamespace(column_names=columnas, result_rows=[tuple(fila.values()) for fila in filas])

    def close(self) -> None:
        self.cierres += 1


def _instalar(monkeypatch, cliente: ClienteFalso) -> ClienteFalso:
    monkeypatch.setattr(db_clickhouse.clickhouse_connect, "get_client", lambda **_kw: cliente)
    return cliente


# (función, tabla, filas desordenadas, columnas clave en el orden esperado)
INFORMES_SIMPLES = [
    (captacion.obtener_conversion_captacion, "rpt_conversion_captacion",
     [{"periodo": "2026-02", "canal": "app"}, {"periodo": "2026-01", "canal": "web"},
      {"periodo": "2026-01", "canal": "app"}],
     [("2026-01", "app"), ("2026-01", "web"), ("2026-02", "app")]),
    (captacion.obtener_altas_retencion_canal, "rpt_altas_retencion_canal",
     [{"periodo": "2026-02", "canal": "app"}, {"periodo": "2026-01", "canal": "web"}],
     [("2026-01", "web"), ("2026-02", "app")]),
    (cumplimiento.obtener_documentacion_vigente, "rpt_documentacion_vigente",
     [{"tipo": "MATRICULA"}, {"tipo": "LICENCIA"}], [("LICENCIA",), ("MATRICULA",)]),
    (cumplimiento.obtener_documentacion_tendencia, "rpt_documentacion_vigente",
     [{"fecha_datos": date(2026, 12, 2), "tipo": "A"}, {"fecha_datos": date(2026, 12, 1), "tipo": "B"}],
     [("2026-12-01", "B"), ("2026-12-02", "A")]),
    (flota.obtener_flota_activa_franja, "rpt_flota_activa_franja",
     [{"franja": "12-18"}, {"franja": "00-06"}], [("00-06",), ("12-18",)]),
    (mantenimiento.obtener_cumplimiento_plan_preventivo, "rpt_cumplimiento_plan_preventivo",
     [{"periodo": "2026-02"}, {"periodo": "2026-01"}], [("2026-01",), ("2026-02",)]),
    (plataforma.obtener_cuarentena_dominio, "rpt_cuarentena_dominio",
     [{"dag_id": "dag_viajes"}, {"dag_id": "dag_flota"}], [("dag_flota",), ("dag_viajes",)]),
    (recaudacion.obtener_tasa_discrepancias, "rpt_tasa_discrepancias",
     [{"fecha_periodo": "2026-02", "metodo": "EFECTIVO"}, {"fecha_periodo": "2026-01", "metodo": "EFECTIVO"}],
     [("2026-01", "EFECTIVO"), ("2026-02", "EFECTIVO")]),
    (recaudacion.obtener_margen_comision, "rpt_margen_comision",
     [{"periodo": "2026-02"}, {"periodo": "2026-01"}], [("2026-01",), ("2026-02",)]),
    (viajes.obtener_tiempo_asignacion, "rpt_tiempo_asignacion",
     [{"zona_origen_id": "Z2", "franja": "DIURNA"}, {"zona_origen_id": "Z1", "franja": "NOCTURNA"}],
     [("Z1", "NOCTURNA"), ("Z2", "DIURNA")]),
    (viajes.obtener_tasa_cancelacion, "rpt_tasa_cancelacion",
     [{"periodo": "2026-02", "zona_origen_id": "Z1"}, {"periodo": "2026-01", "zona_origen_id": "Z2"}],
     [("2026-01", "Z2"), ("2026-02", "Z1")]),
]


@pytest.mark.parametrize(
    "informe,tabla,filas,esperado", INFORMES_SIMPLES, ids=[caso[0].__name__ for caso in INFORMES_SIMPLES]
)
def test_informe_simple_ordena_y_cierra_la_conexion(monkeypatch, informe, tabla, filas, esperado):
    cliente = _instalar(monkeypatch, ClienteFalso({tabla: filas}))

    resultado = informe()

    assert [tuple(fila[clave] for clave in filas[0]) for fila in resultado] == esperado
    assert cliente.cierres == 1


async def test_informes_asincronos_ordenan_y_cierran_la_conexion(db, monkeypatch):
    cliente = _instalar(
        monkeypatch,
        ClienteFalso(
            {
                "rpt_uso_integraciones": [
                    {"endpoint": "/a", "conteo": 1, "total_global": 10, "pct_uso": 0.1},
                    {"endpoint": "/b", "conteo": 9, "total_global": 10, "pct_uso": 0.9},
                ],
                "rpt_costo_mantenimiento_vehiculo": [
                    {"vehiculo_id": "v1", "costo_total": 10.0, "total_ordenes": 1},
                    {"vehiculo_id": "v2", "costo_total": 15.0, "total_ordenes": 1},
                    {"vehiculo_id": "v1", "costo_total": 20.0, "total_ordenes": 2},
                ],
            }
        ),
    )

    uso = await auditoria_router.obtener_uso_integraciones(_actor=None)
    costo = await mantenimiento.obtener_costo_mantenimiento_top(db)

    assert [fila.endpoint for fila in uso] == ["/b", "/a"]
    ranking = [(f["vehiculo_id"], f["costo_total"], f["total_ordenes"]) for f in costo]
    assert ranking == [("v1", 30.0, 3), ("v2", 15.0, 1)]
    assert cliente.cierres == 2


PANELES = [
    captacion.obtener_panel_crecimiento,
    cumplimiento.obtener_panel_cumplimiento_normativo,
    estrategico.obtener_panel_rentabilidad,
    plataforma.obtener_panel_capacidades,
    plataforma.obtener_catalogo_indicadores,
    plataforma.listar_corridas,
    recaudacion.obtener_panel_integridad_financiera,
    viajes.obtener_panel_confiabilidad,
]


@pytest.mark.parametrize("panel", PANELES, ids=[p.__name__ for p in PANELES])
def test_panel_abre_y_cierra_una_sola_conexion(monkeypatch, panel):
    cliente = _instalar(monkeypatch, ClienteFalso({}))
    panel()
    assert cliente.cierres == 1


async def test_panel_de_costo_de_flota_abre_y_cierra_una_sola_conexion(db, monkeypatch):
    cliente = _instalar(monkeypatch, ClienteFalso({}))
    await mantenimiento.obtener_panel_estado_costo_flota(db)
    assert cliente.cierres == 1


def test_la_conexion_se_cierra_aunque_la_consulta_falle(monkeypatch):
    cliente = _instalar(monkeypatch, ClienteFalso({}, error=RuntimeError("ClickHouse caído")))

    assert recaudacion.obtener_margen_comision() == []  # la tabla ausente degrada a vacío
    with pytest.raises(RuntimeError):
        plataforma.listar_corridas()  # esta consulta no degrada: propaga el error

    assert cliente.cierres == 2


# --- Panel de Integridad Financiera (OE5) -----------------------------------


def test_panel_integridad_financiera_con_datos_de_dos_anios(monkeypatch):
    _instalar(
        monkeypatch,
        ClienteFalso(
            {
                "rpt_tasa_discrepancias": [
                    {"fecha_periodo": date(2025, 12, 1), "metodo": "EFECTIVO", "pct_conciliado": 0.8,
                     "pct_discrepancia": 0.2, "total_registros": 100},
                    {"fecha_periodo": date(2026, 1, 1), "metodo": "EFECTIVO", "pct_conciliado": 1.0,
                     "pct_discrepancia": 0.0, "total_registros": 300},
                    {"fecha_periodo": date(2026, 1, 1), "metodo": "ELECTRONICO", "pct_conciliado": 0.6,
                     "pct_discrepancia": 0.4, "total_registros": 100},
                ],
                "rpt_margen_comision": [
                    {"periodo": "2025-12", "margen": 0.1, "bruto_total": 0.0, "comisiones_total": 0.0},
                    {"periodo": "2026-01", "margen": 0.2, "bruto_total": 1000.0, "comisiones_total": 200.0},
                ],
            }
        ),
    )

    panel = recaudacion.obtener_panel_integridad_financiera(meses=12)

    diciembre = {"periodo": "2025-12", "pct_conciliado": 0.8, "pct_discrepancia": 0.2, "total_registros": 100}
    enero = {"periodo": "2026-01", "pct_conciliado": 0.9, "pct_discrepancia": 0.1, "total_registros": 400}
    assert panel == {
        "kpis": {
            "pct_conciliado": 0.9,
            "variacion_conciliado_pct": 12.5,
            "tasa_discrepancias": 0.1,
            "variacion_discrepancias_pct": -50.0,
            "margen_comision_promedio": 0.15,
        },
        "tendencia_conciliacion": [diciembre, enero],
        "tendencia_margen": [
            {"periodo": "2025-12", "margen": 0.1, "bruto_total": 0.0, "comisiones_total": 0.0},
            {"periodo": "2026-01", "margen": 0.2, "bruto_total": 1000.0, "comisiones_total": 200.0},
        ],
        "periodos_con_discrepancia": [diciembre, enero],
        "interanual": [
            {"anio": "2025", "pct_conciliado": 0.8, "total_registros": 100},
            {"anio": "2026", "pct_conciliado": 0.9, "total_registros": 400},
        ],
        "metadata": {
            "meses": 12,
            "interanual_disponible": True,
            "dataset_mixto": True,
            "fuentes": ["rpt_tasa_discrepancias", "rpt_margen_comision"],
        },
    }

    # Con ventana de un mes desaparecen la comparación interanual y las variaciones.
    reducido = recaudacion.obtener_panel_integridad_financiera(meses=1)
    assert reducido["tendencia_conciliacion"] == [enero]
    assert reducido["interanual"] == []
    assert reducido["kpis"]["variacion_conciliado_pct"] is None
    assert reducido["metadata"]["dataset_mixto"] is False


def test_panel_integridad_financiera_sin_datos(monkeypatch):
    _instalar(monkeypatch, ClienteFalso({}))

    panel = recaudacion.obtener_panel_integridad_financiera()

    assert set(panel["kpis"].values()) == {None}
    for lista in ("tendencia_conciliacion", "tendencia_margen", "periodos_con_discrepancia", "interanual"):
        assert panel[lista] == []
