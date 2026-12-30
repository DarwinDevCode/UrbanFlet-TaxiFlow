"""NM-02: el viaje guarda la zona de Quevedo que le corresponde al crearse."""

import pytest

from src.viajes.zonas import nombre_zona, publicar_catalogo, resolver_zona
from tests.utils import auth_headers, crear_usuario_activo


@pytest.mark.parametrize(
    ("lat", "lon", "zona"),
    [
        (-1.0262, -79.4672, "Z-CENTRO"),
        (-1.0345, -79.4610, "Z-SAN-CAMILO"),
        (-1.0110, -79.4480, "Z-SAN-CRISTOBAL"),
        (-1.0500, -79.4750, "Z-7-DE-OCTUBRE"),
        (-0.2800, -78.5400, None),  # Quito: fuera de cobertura, no se fuerza una zona
        (None, None, None),
    ],
)
def test_resolver_zona(lat, lon, zona):
    assert resolver_zona(lat, lon) == zona


async def test_solicitar_viaje_guarda_zona_de_origen_y_destino(client, db):
    await crear_usuario_activo(db, usuario_id="pasajero-zona", telefono="+593960000077", roles=["pasajero"])
    resp = await client.post(
        "/viajes",
        headers=auth_headers("pasajero-zona", ["pasajero"]),
        json={
            "origen_lat": -1.0262,
            "origen_lon": -79.4672,
            "origen_direccion": "Malecón de Quevedo",
            "destino_lat": -1.0500,
            "destino_lon": -79.4750,
        },
    )
    assert resp.status_code == 201
    viaje = await db.viajes.find_one({"_id": resp.json()["id"]})
    assert (viaje["zona_origen_id"], viaje["zona_destino_id"]) == ("Z-CENTRO", "Z-7-DE-OCTUBRE")


def test_nombre_zona():
    assert nombre_zona("Z-SAN-CRISTOBAL") == "San Cristóbal"
    assert nombre_zona("SIN_ZONA") == "Sin zona"


async def test_publicar_catalogo_es_repetible(db):
    await publicar_catalogo(db)
    await publicar_catalogo(db)
    assert await db.zonas.count_documents({}) == 7
    assert {z["ciudad"] async for z in db.zonas.find()} == {"Quevedo"}
