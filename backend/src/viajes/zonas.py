"""Zonas de Quevedo para clasificar los viajes por sector.

Única definición de las zonas en el sistema: el backend la usa al crear el
viaje y la publica en la colección `zonas` de MongoDB al arrancar; Airflow lee
esa colección en lugar de mantener una lista propia.

Cada zona se representa con un punto de referencia (coordenadas de
OpenStreetMap) y el viaje se asigna a la más cercana. Es una aproximación por
sector, no un límite parroquial oficial.
"""

from pymongo.asynchronous.database import AsyncDatabase

from src.core.geo import distancia_km

ZONAS = (
    {"_id": "Z-CENTRO", "nombre": "Centro", "lat": -1.0270, "lon": -79.4680},
    {"_id": "Z-SAN-CAMILO", "nombre": "San Camilo", "lat": -1.0343, "lon": -79.4617},
    {"_id": "Z-SAN-CRISTOBAL", "nombre": "San Cristóbal", "lat": -1.0119, "lon": -79.4471},
    {"_id": "Z-VENUS-DEL-RIO", "nombre": "Venus del Río Quevedo", "lat": -1.0061, "lon": -79.4721},
    {"_id": "Z-INFANTE-DIAZ", "nombre": "Nicolás Infante Díaz", "lat": -1.0067, "lon": -79.4648},
    {"_id": "Z-7-DE-OCTUBRE", "nombre": "7 de Octubre", "lat": -1.0490, "lon": -79.4759},
    {"_id": "Z-VIVA-ALFARO", "nombre": "Viva Alfaro", "lat": -1.0357, "lon": -79.4715},
)
CIUDAD = "Quevedo"

# Más allá de esta distancia el viaje queda sin zona, en vez de asignarse a un
# sector de Quevedo que no le corresponde.
COBERTURA_KM = 10.0


def resolver_zona(lat: float | None, lon: float | None) -> str | None:
    if lat is None or lon is None:
        return None
    distancia, zona_id = min((distancia_km(lat, lon, z["lat"], z["lon"]), z["_id"]) for z in ZONAS)
    return zona_id if distancia <= COBERTURA_KM else None


def nombre_zona(zona_id: str) -> str:
    return next((z["nombre"] for z in ZONAS if z["_id"] == zona_id), "Sin zona")


async def publicar_catalogo(db: AsyncDatabase) -> None:
    for zona in ZONAS:
        await db.zonas.replace_one({"_id": zona["_id"]}, {**zona, "ciudad": CIUDAD}, upsert=True)
