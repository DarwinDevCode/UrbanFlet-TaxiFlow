"""Pruebas de caracterización de las liquidaciones (CU-O11).

Fijan el comportamiento observable de `generar_liquidaciones` y de las cuatro
transiciones de estado antes de la reingeniería. Completan a
`test_liquidaciones.py`, que no revisaba el documento completo, los eventos de
bitácora ni los ajustes sobre viajes de periodos anteriores.
"""

from datetime import timedelta

import pytest

from src.recaudacion import service
from src.recaudacion.service import (
    AjusteMontoRequeridoError,
    LiquidacionEstadoInvalidoError,
    LiquidacionNoEncontradaError,
)
from tests.recaudacion.test_liquidaciones import _periodo_actual_cerrado, _sembrar_viaje_pagado


def _movimiento_ajuste(mov_id: str, viaje_id: str, monto: float, ts) -> dict:
    return {
        "_id": mov_id,
        "viaje_id": viaje_id,
        "tipo": "AJUSTE",
        "monto_firmado": monto,
        "comision_version_id": None,
        "motivo": "ajuste de prueba",
        "autorizador_id": "admin",
        "ts": ts,
        "liquidacion_id": None,
    }


async def test_generar_construye_el_documento_completo_y_enlaza_movimientos(db):
    inicio, fin = _periodo_actual_cerrado()
    ts_1, ts_2 = inicio + timedelta(hours=1), inicio + timedelta(hours=5)
    await _sembrar_viaje_pagado(db, viaje_id="v1", conductor_id="socio-a", monto=10.0, comision_pct=0.12, ts=ts_1)
    await _sembrar_viaje_pagado(db, viaje_id="v2", conductor_id="socio-a", monto=7.35, comision_pct=0.12, ts=ts_2)
    await _sembrar_viaje_pagado(db, viaje_id="v3", conductor_id="socio-b", monto=4.0, comision_pct=0.12, ts=ts_1)

    resultado = await service.generar_liquidaciones(db, autorizador_id="admin")

    assert (resultado["periodo_inicio"], resultado["periodo_fin"]) == (inicio, fin)
    assert resultado["ya_existian"] == []
    por_socio = {liq["conductor_id"]: liq for liq in resultado["generadas"]}
    assert set(por_socio) == {"socio-a", "socio-b"}

    liq = por_socio["socio-a"]
    assert (liq["bruto"], liq["comisiones"], liq["ajustes"], liq["neto"], liq["saldo"]) == (
        17.35, 2.08, 0, 15.27, -2.08,
    )
    assert liq["estado"] == "EMITIDA"
    assert (liq["periodo_inicio"], liq["periodo_fin"]) == (inicio, fin)
    for campo in (
        "ts_aprobacion", "ts_pago", "aprobador_id", "liquidacion_ref_id", "observacion_motivo", "observacion_ts"
    ):
        assert liq[campo] is None
    detalle = {fila["viaje_id"]: fila for fila in liq["detalle"]}
    assert detalle["v2"] == {
        "viaje_id": "v2", "metodo": "EFECTIVO", "monto": 7.35, "comision": 0.88, "neto_socio": 6.47,
        "ts": detalle["v2"]["ts"],
    }
    assert set(detalle) == {"v1", "v2"}

    # Cada movimiento queda enlazado a la liquidación de su propio socio.
    enlaces = {m["_id"]: m["liquidacion_id"] async for m in db.movimientos.find()}
    assert {enlaces[f"mov-{t}-{v}"] for t in ("com", "neto") for v in ("v1", "v2")} == {liq["_id"]}
    assert enlaces["mov-com-v3"] == por_socio["socio-b"]["_id"]

    evento = await db.bitacora.find_one({"accion": "LIQUIDACION_EMISION", "entidad_id": liq["_id"]})
    assert (evento["actor_id"], evento["rol"], evento["entidad"]) == ("admin", "admin_financiero", "liquidaciones")
    assert evento["datos_posteriores"]["saldo"] == -2.08


async def test_ajuste_de_un_viaje_ya_liquidado_solo_afecta_ajustes_y_saldo(db):
    inicio, fin = _periodo_actual_cerrado()
    anterior = inicio - timedelta(days=2)
    await _sembrar_viaje_pagado(
        db, viaje_id="viejo", conductor_id="socio-a", monto=50.0, comision_pct=0.1, ts=anterior
    )
    await _sembrar_viaje_pagado(
        db, viaje_id="nuevo", conductor_id="socio-a", monto=10.0, comision_pct=0.1, ts=inicio + timedelta(hours=1)
    )
    await db.movimientos.insert_one(_movimiento_ajuste("aj-1", "viejo", 3.5, fin + timedelta(hours=1)))

    resultado = await service.generar_liquidaciones(db, autorizador_id="admin")

    (liq,) = resultado["generadas"]
    assert [fila["viaje_id"] for fila in liq["detalle"]] == ["nuevo"]
    assert (liq["bruto"], liq["comisiones"], liq["ajustes"], liq["saldo"]) == (10.0, 1.0, 3.5, 2.5)
    assert (await db.movimientos.find_one({"_id": "aj-1"}))["liquidacion_id"] == liq["_id"]
    # Los movimientos principales del periodo anterior no se tocan.
    assert (await db.movimientos.find_one({"_id": "mov-com-viejo"}))["liquidacion_id"] is None


async def test_socio_que_solo_tiene_ajustes_recibe_liquidacion_sin_detalle(db):
    inicio, fin = _periodo_actual_cerrado()
    await _sembrar_viaje_pagado(
        db, viaje_id="viejo", conductor_id="socio-a", monto=50.0, comision_pct=0.1, ts=inicio - timedelta(days=2)
    )
    await db.movimientos.insert_one(_movimiento_ajuste("aj-1", "viejo", -1.25, fin + timedelta(hours=1)))

    (liq,) = (await service.generar_liquidaciones(db, autorizador_id="admin"))["generadas"]

    assert liq["detalle"] == []
    assert (liq["bruto"], liq["comisiones"], liq["neto"], liq["ajustes"], liq["saldo"]) == (0.0, 0.0, 0.0, -1.25, -1.25)


async def test_ignora_movimientos_sin_viaje_o_sin_pago(db):
    inicio, _fin = _periodo_actual_cerrado()
    ts = inicio + timedelta(hours=1)
    await _sembrar_viaje_pagado(db, viaje_id="sin-pago", conductor_id="socio-a", monto=5.0, comision_pct=0.1, ts=ts)
    await db.pagos.delete_many({"viaje_id": "sin-pago"})
    await db.movimientos.insert_one(_movimiento_ajuste("huerfano", "viaje-inexistente", 1.0, ts))

    resultado = await service.generar_liquidaciones(db, autorizador_id="admin")

    assert resultado["generadas"] == []
    assert await db.liquidaciones.count_documents({}) == 0


async def test_sin_movimientos_devuelve_listas_vacias(db):
    inicio, fin = _periodo_actual_cerrado()
    assert await service.generar_liquidaciones(db, autorizador_id="admin") == {
        "periodo_inicio": inicio, "periodo_fin": fin, "generadas": [], "ya_existian": [],
    }


# --- Transiciones de estado ------------------------------------------------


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
