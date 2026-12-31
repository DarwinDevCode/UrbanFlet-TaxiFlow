"""Las consultas de los informes se ejecutan contra un ClickHouse real.

`ejecutar.sh` levanta un ClickHouse vacío y desechable para estas pruebas.
"""

from datetime import date, datetime, timedelta

import indicadores
import medallion
import pytest

HOY = date.today()
PROCESOS = (
    "dag_viajes_core",
    "dag_finanzas_gold",
    "dag_captacion_gold",
    "dag_cumplimiento_gold",
    "dag_mantenimiento_gold",
    "dag_flota_gold",
)


@pytest.fixture(scope="module")
def clickhouse():
    medallion.ensure_schema()
    indicadores.ensure_schema_indicadores()
    for dag_id in PROCESOS:
        medallion.finalizar_corrida(dag_id, HOY, "lote-prueba", 10, 10, 0, 0.0, 0.0, 0.0, datetime.utcnow())
    cliente = medallion.get_client()
    yield cliente
    cliente.close()


@pytest.fixture(scope="module")
def diez_viajes_dos_cancelados(clickhouse):
    """10 viajes de un mismo mes y zona; 2 cancelados por motivos distintos."""
    inicio = datetime(2026, 12, 1, 8, 0)
    viajes = []
    for i in range(10):
        motivo = {0: "Dirección incorrecta", 1: "Tiempo de espera"}.get(i)
        viajes.append(
            {
                "viaje_id": f"viaje-{i}",
                "estado": "CANCELADO" if motivo else "PAGADO",
                "zona_origen_id": "Z-CENTRO",
                "franja": "DIURNA",
                "ts_solicitud": inicio + timedelta(minutes=i),
                "ts_asignacion": None if motivo else inicio + timedelta(minutes=i, seconds=10),
                "motivo_cancelacion": motivo,
                "actor_cancelacion": "pasajero" if motivo else None,
                "conductor_id": None if motivo else "conductor-1",
            }
        )
    medallion.cargar_gold_idempotente("fact_ciclo_viaje", viajes, inicio.date(), "lote-prueba")


@pytest.mark.parametrize("informe", sorted(indicadores.REFRESCOS))
def test_la_consulta_del_informe_es_valida(clickhouse, informe):
    indicadores.REFRESCOS[informe]()


def test_tasa_de_cancelacion(clickhouse, diez_viajes_dos_cancelados):
    assert indicadores.refrescar_tasa_cancelacion()
    filas = clickhouse.query(
        "SELECT motivo, cancelados, solicitados FROM urbanflet_gold.rpt_tasa_cancelacion "
        "WHERE actualizado_en = (SELECT max(actualizado_en) FROM urbanflet_gold.rpt_tasa_cancelacion) ORDER BY motivo"
    ).result_rows
    assert filas == [("Dirección incorrecta", 1, 10), ("Tiempo de espera", 1, 10)]


def test_tiempo_de_asignacion(clickhouse, diez_viajes_dos_cancelados):
    assert indicadores.refrescar_tiempo_asignacion()
    filas = clickhouse.query(
        "SELECT zona_origen_id, franja, segundos_promedio, total_registros FROM urbanflet_gold.rpt_tiempo_asignacion "
        "WHERE actualizado_en = (SELECT max(actualizado_en) FROM urbanflet_gold.rpt_tiempo_asignacion)"
    ).result_rows
    assert filas == [("Z-CENTRO", "DIURNA", 10.0, 8)]
