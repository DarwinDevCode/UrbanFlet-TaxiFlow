"""Pruebas de caracterización de `responder_oferta` (CU-O06).

Completan a `test_despacho.py`: fijan la bitácora y los datos copiados al viaje
en ambas respuestas, y cubren el caso que faltaba, en el que la oferta deja de
estar disponible entre la lectura y la escritura (CU-O05 A4).
"""

import pytest

from src.viajes import service_dispatch
from src.viajes.service_dispatch import OfertaNoDisponibleError, SinOfertaActivaError
from tests.viajes.test_despacho import _pasajero_headers, _sembrar_conductor

ORIGEN = {"origen_lat": -0.18, "origen_lon": -78.5, "origen_direccion": "Origen"}


async def _viaje_ofertado(client, db, redis) -> str:
    headers = await _pasajero_headers(db)
    await _sembrar_conductor(db, redis, conductor_id="c1", telefono="+593970100091", vehiculo_id="v1", placa="PCR0001")
    creado = await client.post("/viajes", headers=headers, json=ORIGEN)
    assert creado.json()["estado"] == "OFERTADO"
    return creado.json()["id"]


async def _ultimo_evento_del_conductor(db, viaje_id: str) -> dict:
    return await db.bitacora.find_one({"entidad_id": viaje_id, "actor_id": "c1"})


async def test_aceptar_copia_los_datos_del_conductor_y_audita(client, db, redis):
    viaje_id = await _viaje_ofertado(client, db, redis)
    await db.usuarios.update_one(
        {"_id": "c1"}, {"$set": {"conductor.calificacion_promedio": 4.8, "conductor.foto_url": "http://foto"}}
    )

    viaje = await service_dispatch.responder_oferta(db, conductor_id="c1", aceptar=True)

    esperado = {
        "estado": "ASIGNADO", "conductor_id": "c1", "vehiculo_id": "v1", "conductor_nombre": "Conductor de prueba",
        "conductor_calificacion": 4.8, "conductor_foto_url": "http://foto", "vehiculo_placa": "PCR0001",
        "vehiculo_marca": "Marca", "vehiculo_color": "Negro",
    }
    assert {campo: viaje[campo] for campo in esperado} == esperado
    oferta = await db.ofertas.find_one({"viaje_id": viaje_id})
    assert oferta["resultado"] == "ACEPTADA"
    assert oferta["ts_respuesta"] == viaje["ts_asignacion"]
    evento = await _ultimo_evento_del_conductor(db, viaje_id)
    assert (evento["accion"], evento["rol"]) == ("VIAJE_TRANSICION_ESTADO", "conductor")
    assert evento["datos_posteriores"] == {"estado": "ASIGNADO"}


async def test_rechazar_sin_mas_candidatos_audita_y_deja_libre_al_conductor(client, db, redis):
    viaje_id = await _viaje_ofertado(client, db, redis)

    viaje = await service_dispatch.responder_oferta(db, conductor_id="c1", aceptar=False)

    assert viaje["estado"] == "SIN_CONDUCTOR"
    oferta = await db.ofertas.find_one({"viaje_id": viaje_id})
    assert oferta["resultado"] == "RECHAZADA"
    assert oferta["ts_respuesta"] is not None
    assert (await db.usuarios.find_one({"_id": "c1"}))["conductor"]["estado_servicio"] == "DISPONIBLE"
    evento = await _ultimo_evento_del_conductor(db, viaje_id)
    assert evento["datos_posteriores"] == {"estado": "SOLICITADO"}


@pytest.mark.parametrize("aceptar", [True, False], ids=["aceptar", "rechazar"])
async def test_oferta_que_expira_durante_la_respuesta_no_deja_efectos(client, db, redis, monkeypatch, aceptar):
    viaje_id = await _viaje_ofertado(client, db, redis)
    lectura_original = service_dispatch.obtener_oferta_actual

    async def _leer_y_perder_la_oferta(db_, *, conductor_id):
        resultado = await lectura_original(db_, conductor_id=conductor_id)
        await db_.viajes.update_one({"_id": viaje_id}, {"$set": {"conductor_ofertado_id": "otro"}})
        return resultado

    monkeypatch.setattr(service_dispatch, "obtener_oferta_actual", _leer_y_perder_la_oferta)

    with pytest.raises(OfertaNoDisponibleError):
        await service_dispatch.responder_oferta(db, conductor_id="c1", aceptar=aceptar)

    viaje = await db.viajes.find_one({"_id": viaje_id})
    assert (viaje["estado"], viaje["conductor_ofertado_id"]) == ("OFERTADO", "otro")
    assert (await db.ofertas.find_one({"viaje_id": viaje_id}))["resultado"] is None
    assert (await db.usuarios.find_one({"_id": "c1"}))["conductor"]["estado_servicio"] == "DISPONIBLE"


@pytest.mark.parametrize("aceptar", [True, False], ids=["aceptar", "rechazar"])
async def test_responder_sin_oferta_activa(db, aceptar):
    with pytest.raises(SinOfertaActivaError):
        await service_dispatch.responder_oferta(db, conductor_id="c1", aceptar=aceptar)
