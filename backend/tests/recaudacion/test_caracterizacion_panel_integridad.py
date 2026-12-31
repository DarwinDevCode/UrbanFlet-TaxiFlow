"""Pruebas de caracterización del Panel de Integridad Financiera (OE5).

El doble reemplaza al driver (`clickhouse_connect.get_client`), no a funciones
del proyecto: así la misma prueba vale antes y después de la reingeniería.
"""

import re
from datetime import date, datetime
from types import SimpleNamespace

from src.core import db_clickhouse
from src.recaudacion import service as recaudacion


class ClienteFalso:
    """Responde las consultas de `core/db_clickhouse.py` con filas en memoria."""

    def __init__(self, tablas: dict[str, list[dict]]) -> None:
        self.tablas = tablas
        self.cierres = 0

    def query(self, sql: str, parameters: dict | None = None) -> SimpleNamespace:
        filas = self.tablas.get(re.search(r"FROM (\S+)", sql).group(1), [])
        if "SELECT max(actualizado_en)" in sql:
            return SimpleNamespace(result_rows=[(datetime(2026, 12, 1) if filas else None,)])
        columnas = tuple(filas[0]) if filas else ()
        return SimpleNamespace(column_names=columnas, result_rows=[tuple(fila.values()) for fila in filas])

    def close(self) -> None:
        self.cierres += 1


def _instalar(monkeypatch, cliente: ClienteFalso) -> ClienteFalso:
    monkeypatch.setattr(db_clickhouse.clickhouse_connect, "get_client", lambda **_kw: cliente)
    return cliente


def test_panel_integridad_financiera_con_datos_de_dos_anios(monkeypatch):
    cliente = _instalar(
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
    assert cliente.cierres == 1

    diciembre = {"periodo": "2025-12", "pct_conciliado": 0.8, "pct_discrepancia": 0.2, "total_registros": 100}
    enero = {"periodo": "2026-01", "pct_conciliado": 0.9, "pct_discrepancia": 0.1, "total_registros": 400}
    assert panel == {
        "kpis": {
            "pct_conciliado": 0.9,
            "variacion_conciliado_pct": 12.5,
            "tasa_discrepancias": 0.1,
            "variacion_discrepancias_pct": -50.0,
            # Ponderado por recaudación: diciembre no recaudó y no pesa.
            "margen_comision_promedio": 0.2,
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
            "registros_previos": {"variacion_conciliado_pct": 100, "variacion_discrepancias_pct": 100},
            "fuentes": ["rpt_tasa_discrepancias", "rpt_margen_comision"],
        },
    }

    # Con ventana de un mes desaparecen la comparación interanual y las variaciones.
    reducido = recaudacion.obtener_panel_integridad_financiera(meses=1)
    assert reducido["tendencia_conciliacion"] == [enero]
    assert reducido["interanual"] == []
    assert reducido["kpis"]["variacion_conciliado_pct"] is None
    assert reducido["metadata"]["dataset_mixto"] is False
    assert reducido["metadata"]["registros_previos"]["variacion_conciliado_pct"] is None


def test_panel_integridad_financiera_sin_datos(monkeypatch):
    _instalar(monkeypatch, ClienteFalso({}))

    panel = recaudacion.obtener_panel_integridad_financiera()

    assert set(panel["kpis"].values()) == {None}
    for lista in ("tendencia_conciliacion", "tendencia_margen", "periodos_con_discrepancia", "interanual"):
        assert panel[lista] == []
