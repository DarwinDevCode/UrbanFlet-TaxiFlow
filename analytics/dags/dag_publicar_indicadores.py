"""CU-O16 -- dag_publicar_indicadores

`schedule=None`: este DAG no corre por cron, corre por evento --
dos caminos posibles para dispararlo:

1. **Automático (CU-O16 P1, "con la carga Gold confirmada, el sistema
   refresca las vistas materializadas")**: cada uno de los 6 DAGs de
   dominio (`dag_viajes_core`, `dag_finanzas_gold`, `dag_captacion_gold`,
   `dag_cumplimiento_gold`, `dag_mantenimiento_gold`, `dag_flota_gold` --
   este último horario, así que dispara varias veces al día) termina su
   propia cadena extraer→silver→gold→métricas con un
   `TriggerDagRunOperator` que dispara una corrida de este DAG. `metricas`
   solo llega a ejecutarse sin excepción cuando la corrida quedó OK o WARN
   (FAILED corta la cadena antes, vía `on_failure_callback`), así que el
   trigger implica la precondición sin necesidad de pasarle el estado
   explícitamente.
2. **Manual (A2)**: "el Responsable puede regenerar [una vista
   materializada corrupta o inconsistente] desde Gold sin re-ejecutar el
   DAG [fuente]" -- disparo manual desde la UI o API de Airflow, exactamente
   igual que el camino automático (misma DAG, mismas tareas).

Cada tarea publica un informe y son independientes entre sí. Cuando la corrida
la dispara un proceso de dominio, este indica su nombre en `conf["dominio"]` y
solo se publican sus informes; el resto queda como omitido (skipped). Sin
`conf` (disparo manual) se publican todos. Cada informe conserva una sola
versión por día (ver `indicadores.publicar`).
"""
from __future__ import annotations

import sys
from datetime import datetime

from airflow.sdk import DAG
from airflow.providers.standard.operators.python import PythonOperator

sys.path.append("/opt/airflow/plugins")
import indicadores  # noqa: E402

DAG_ID = "dag_publicar_indicadores"

with DAG(
    dag_id=DAG_ID,
    description="CU-O16 P1/A2: regenera los informes tácticos (rpt_*) desde el estado actual de Gold -- disparado automáticamente por los DAGs de dominio al terminar OK/WARN, o manualmente (A2) sin re-ejecutar los DAGs fuente.",
    schedule=None,
    start_date=datetime(2024, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["cu-o16", "indicadores", "trigger-driven"],
) as dag:

    for informe in indicadores.REFRESCOS:
        PythonOperator(task_id=informe, python_callable=indicadores.publicar, op_args=[informe])
