"""Los procesos de Airflow se cargan completos y sin errores."""

import pytest
from airflow.models import DagBag
from conftest import ANALYTICS

DAGS_ESPERADOS = {
    "dag_captacion_gold",
    "dag_cumplimiento_gold",
    "dag_disparar_viajes_programados",
    "dag_finanzas_gold",
    "dag_flota_gold",
    "dag_historico_nyc",
    "dag_mantenimiento_gold",
    "dag_procesar_bajas_cuenta",
    "dag_publicar_indicadores",
    "dag_viajes_core",
}


@pytest.fixture(scope="module")
def dagbag():
    return DagBag(dag_folder=str(ANALYTICS / "dags"))


def test_ningun_dag_falla_al_cargar(dagbag):
    assert dagbag.import_errors == {}


def test_estan_todos_los_dags(dagbag):
    assert set(dagbag.dags) == DAGS_ESPERADOS


def test_publicar_indicadores_tiene_una_tarea_por_informe(dagbag):
    import indicadores

    assert set(dagbag.dags["dag_publicar_indicadores"].task_ids) == set(indicadores.REFRESCOS)


@pytest.mark.parametrize("dag_id", sorted(d for d in DAGS_ESPERADOS if d.endswith(("_gold", "_core"))))
def test_cada_proceso_de_dominio_termina_publicando(dagbag, dag_id):
    tarea = dagbag.dags[dag_id].get_task("disparar_publicacion_indicadores")
    assert tarea.trigger_dag_id == "dag_publicar_indicadores"
