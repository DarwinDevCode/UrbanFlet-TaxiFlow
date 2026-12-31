#!/usr/bin/env bash
# Prueba los procesos de Airflow y las consultas de indicadores con las mismas
# imágenes de docker-compose.yml y un ClickHouse vacío que se borra al terminar.
# No usa ni modifica los datos del sistema.
#
# Uso (desde la raíz del proyecto): bash analytics/tests/ejecutar.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash en Windows: no convertir rutas del contenedor

imagen() { grep -m1 -oE "$1:[^ ]+" docker-compose.yml; }
RED="pruebas-analitica-$$"
limpiar() { docker rm -f "$RED" >/dev/null 2>&1 || true; docker network rm "$RED" >/dev/null 2>&1 || true; }
trap limpiar EXIT

docker network create "$RED" >/dev/null
docker run -d --name "$RED" --network "$RED" --network-alias clickhouse \
  -e CLICKHOUSE_SKIP_USER_SETUP=1 "$(imagen clickhouse/clickhouse-server)" >/dev/null
for _ in $(seq 1 30); do
  docker exec "$RED" clickhouse-client --query "SELECT 1" >/dev/null 2>&1 && break
  sleep 1
done

RAIZ="$(pwd -W 2>/dev/null || pwd)"
docker run --rm --network "$RED" -v "$RAIZ/analytics:/analytics:ro" -e PYTHONDONTWRITEBYTECODE=1 \
  -e AIRFLOW__CORE__LOAD_EXAMPLES=false -e AIRFLOW__CORE__PLUGINS_FOLDER=/analytics/plugins \
  --entrypoint bash "$(imagen apache/airflow)" -c \
  "pip install --quiet --disable-pip-version-check pytest $(grep -m1 -oP '_PIP_ADDITIONAL_REQUIREMENTS: "\K[^"]+' docker-compose.yml) \
   && python -m pytest -q -p no:cacheprovider /analytics/tests"
