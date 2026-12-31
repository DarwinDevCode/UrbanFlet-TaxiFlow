"""NM-06: cada proceso publica solo sus informes y queda una versión por día.

Se ejecuta con `bash analytics/tests/ejecutar.sh`.
"""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import indicadores
import medallion
import pytest
from airflow.exceptions import AirflowSkipException

TABLA = "rpt_margen_comision"


def _corrida(dominio):
    return SimpleNamespace(conf={"dominio": dominio} if dominio else {})


def test_cada_informe_tiene_un_proceso_que_lo_publica():
    asignados = set().union(*indicadores.INFORMES_POR_DOMINIO.values())
    assert asignados | {"cuarentena_dominio"} == set(indicadores.REFRESCOS)


def test_se_omite_el_informe_de_otro_proceso():
    with pytest.raises(AirflowSkipException):
        indicadores.publicar("margen_comision", dag_run=_corrida("dag_flota_gold"))


def test_sin_dominio_se_publica_todo():
    assert all(indicadores.corresponde_publicar(informe, None) for informe in indicadores.REFRESCOS)


def test_queda_una_version_por_dia_y_se_conservan_los_dias_anteriores():
    medallion.ensure_schema()
    indicadores.ensure_schema_indicadores()
    cliente = medallion.get_client()
    hoy, ayer, ahora = date.today(), date.today() - timedelta(days=1), datetime(2026, 12, 30, 12)
    columnas = [c[0] for c in cliente.query(f"DESCRIBE urbanflet_gold.{TABLA}").result_rows]
    cliente.command(f"TRUNCATE TABLE urbanflet_gold.{TABLA}")
    for fecha, hora in ((ayer, ahora - timedelta(days=1)), (hoy, ahora), (hoy, ahora + timedelta(minutes=5))):
        valores = {"periodo": "2026-12", "fecha_datos": fecha, "actualizado_en": hora}
        cliente.insert(f"urbanflet_gold.{TABLA}", [[valores.get(c, 1.0) for c in columnas]], column_names=columnas)

    indicadores.conservar_ultima_version(cliente, TABLA)

    versiones = cliente.query(
        f"SELECT fecha_datos, actualizado_en FROM urbanflet_gold.{TABLA} ORDER BY fecha_datos"
    ).result_rows
    assert versiones == [(ayer, ahora - timedelta(days=1)), (hoy, ahora + timedelta(minutes=5))]
