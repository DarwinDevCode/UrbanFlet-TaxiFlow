"""NM-03: las horas salen de la API con zona, para que el navegador las convierta a hora local."""

from datetime import UTC, datetime

from src.core.config import get_settings
from src.core.db_mongo import get_mongo_client
from src.core.tiempo import inicio_del_dia_local
from tests.utils import auth_headers, crear_usuario_activo


async def test_el_viaje_devuelve_la_hora_con_zona(client, db):
    await crear_usuario_activo(db, usuario_id="p-hora", telefono="+593960000088", roles=["pasajero"])
    headers = auth_headers("p-hora", ["pasajero"])
    antes = datetime.now(UTC)
    creado = await client.post(
        "/viajes",
        headers=headers,
        json={"origen_lat": -1.0262, "origen_lon": -79.4672, "origen_direccion": "Malecón de Quevedo"},
    )
    assert creado.status_code == 201

    # Segunda lectura: el valor ya pasó por la base de datos.
    leido = await client.get(f"/viajes/{creado.json()['id']}", headers=headers)
    ts_solicitud = datetime.fromisoformat(leido.json()["ts_solicitud"])
    assert ts_solicitud.tzinfo is not None
    assert abs((ts_solicitud - antes).total_seconds()) < 60


def test_el_cliente_real_de_mongo_entrega_horas_con_zona(monkeypatch):
    from src.core import db_mongo

    monkeypatch.setattr(db_mongo, "_client", None)
    monkeypatch.setattr(get_settings(), "mongo_uri", "mongodb://localhost:1/?connect=false")
    assert get_mongo_client().codec_options.tz_aware is True


def test_inicio_del_dia_en_hora_de_ecuador():
    # 02:00 UTC del 31 todavía es 21:00 del 30 en Ecuador (UTC-5).
    assert inicio_del_dia_local(datetime(2026, 12, 31, 2, tzinfo=UTC)) == datetime(2026, 12, 30, 5, tzinfo=UTC)
