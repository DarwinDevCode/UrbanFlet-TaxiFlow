"""Pruebas de caracterización de los cambios de estado de una liquidación (CU-O11).

Fijan el comportamiento observable de aprobar, pagar, observar y responder una
observación antes de la reingeniería: estado y campos guardados, evento de
bitácora y rechazo sin efectos cuando la operación no está permitida.
"""

import pytest

from src.recaudacion import service
from src.recaudacion.service import (
    AjusteMontoRequeridoError,
    LiquidacionEstadoInvalidoError,
    LiquidacionNoEncontradaError,
)


def _aprobar(db, liquidacion_id):
    return service.aprobar_liquidacion(db, liquidacion_id=liquidacion_id, aprobador_id="admin")


def _pagar(db, liquidacion_id):
    return service.pagar_liquidacion(db, liquidacion_id=liquidacion_id, autorizador_id="admin")


def _observar(db, liquidacion_id):
    return service.observar_liquidacion(db, liquidacion_id=liquidacion_id, conductor_id="socio-a", motivo="No cuadra")


def _ratificar(db, liquidacion_id):
    return service.responder_observacion(
        db, liquidacion_id=liquidacion_id, autorizador_id="admin", ratificar=True, motivo="Correcta", ajuste_monto=None
    )


def _ajustar(db, liquidacion_id):
    return service.responder_observacion(
        db, liquidacion_id=liquidacion_id, autorizador_id="admin", ratificar=False, motivo="Error", ajuste_monto=0.755
    )


async def _sembrar_liquidacion(db, estado: str) -> None:
    await db.liquidaciones.insert_one(
        {"_id": "liq-1", "conductor_id": "socio-a", "estado": estado, "ajustes": 0.0, "saldo": -2.0}
    )


TRANSICIONES = [
    # (operación, estado requerido, estado final, acción, actor, rol, datos posteriores, campos de fecha)
    (_aprobar, "EMITIDA", "APROBADA", "LIQUIDACION_APROBACION", "admin", "admin_financiero",
     {"estado": "APROBADA"}, ["ts_aprobacion"]),
    (_pagar, "APROBADA", "PAGADA", "LIQUIDACION_PAGO", "admin", "admin_financiero",
     {"estado": "PAGADA"}, ["ts_pago"]),
    (_observar, "EMITIDA", "OBSERVADA", "LIQUIDACION_OBSERVACION", "socio-a", "conductor",
     {"estado": "OBSERVADA", "motivo": "No cuadra"}, ["observacion_ts"]),
    (_ratificar, "OBSERVADA", "EMITIDA", "LIQUIDACION_OBSERVACION", "admin", "admin_financiero",
     {"ratificar": True, "motivo": "Correcta", "ajuste_monto": None, "estado": "EMITIDA"}, []),
    (_ajustar, "OBSERVADA", "EMITIDA", "LIQUIDACION_OBSERVACION", "admin", "admin_financiero",
     {"ratificar": False, "motivo": "Error", "ajuste_monto": 0.755, "estado": "EMITIDA", "ajustes": 0.76,
      "saldo": -1.25}, []),
]
IDS = ["aprobar", "pagar", "observar", "ratificar", "ajustar"]


@pytest.mark.parametrize("operacion,requerido,final,accion,actor,rol,posteriores,fechas", TRANSICIONES, ids=IDS)
async def test_transicion_valida_persiste_y_audita(
    db, operacion, requerido, final, accion, actor, rol, posteriores, fechas
):
    await _sembrar_liquidacion(db, requerido)

    devuelta = await operacion(db, "liq-1")

    guardada = await db.liquidaciones.find_one({"_id": "liq-1"})
    assert devuelta["estado"] == guardada["estado"] == final
    assert set(devuelta) == set(guardada)
    for campo in fechas:
        assert guardada[campo] is not None
    evento = await db.bitacora.find_one({"entidad_id": "liq-1"})
    assert (evento["accion"], evento["actor_id"], evento["rol"]) == (accion, actor, rol)
    assert evento["datos_previos"] == {"estado": requerido}
    assert evento["datos_posteriores"] == posteriores


@pytest.mark.parametrize("operacion,requerido", [(t[0], t[1]) for t in TRANSICIONES], ids=IDS)
async def test_transicion_desde_otro_estado_se_rechaza_sin_efectos(db, operacion, requerido):
    otros = {"EMITIDA", "APROBADA", "PAGADA", "OBSERVADA"} - {requerido}
    for estado in sorted(otros):
        await db.liquidaciones.delete_many({})
        await _sembrar_liquidacion(db, estado)
        with pytest.raises(LiquidacionEstadoInvalidoError) as error:
            await operacion(db, "liq-1")
        assert requerido in error.value.message
        assert (await db.liquidaciones.find_one({"_id": "liq-1"}))["estado"] == estado
    assert await db.bitacora.count_documents({}) == 0


@pytest.mark.parametrize("operacion", [t[0] for t in TRANSICIONES], ids=IDS)
async def test_transicion_sobre_liquidacion_inexistente(db, operacion):
    with pytest.raises(LiquidacionNoEncontradaError):
        await operacion(db, "no-existe")


async def test_ajustar_sin_monto_no_deja_rastro(db):
    await _sembrar_liquidacion(db, "OBSERVADA")
    with pytest.raises(AjusteMontoRequeridoError):
        await service.responder_observacion(
            db, liquidacion_id="liq-1", autorizador_id="admin", ratificar=False, motivo="x", ajuste_monto=None
        )
    assert await db.bitacora.count_documents({}) == 0
