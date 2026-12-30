r"""Completa la zona de los viajes creados antes de que el backend la asignara.

Se puede ejecutar varias veces: solo toca viajes que aún no tienen zona.

Uso (contenedor del backend): python -m scripts.asignar_zonas_viajes
Después, para que los informes usen las zonas nuevas, volver a procesar los
viajes: docker compose run --rm airflow-bootstrap python \
    /opt/airflow/scripts/bootstrap_demo.py dag_viajes_core
"""

import asyncio

from src.core.db_mongo import get_database
from src.viajes.zonas import publicar_catalogo, resolver_zona


async def main() -> None:
    db = get_database()
    await publicar_catalogo(db)
    actualizados = 0
    async for v in db.viajes.find(
        {"zona_origen_id": None}, {"origen_lat": 1, "origen_lon": 1, "destino_lat": 1, "destino_lon": 1}
    ):
        origen = resolver_zona(v.get("origen_lat"), v.get("origen_lon"))
        if origen is None:
            continue
        destino = resolver_zona(v.get("destino_lat"), v.get("destino_lon"))
        await db.viajes.update_one({"_id": v["_id"]}, {"$set": {"zona_origen_id": origen, "zona_destino_id": destino}})
        actualizados += 1
    sin_zona = await db.viajes.count_documents({"zona_origen_id": None})
    print(f"Viajes actualizados: {actualizados}. Sin zona: {sin_zona}.")


if __name__ == "__main__":
    asyncio.run(main())
