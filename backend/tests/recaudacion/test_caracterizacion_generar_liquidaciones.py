"""Pruebas de caracterización de `generar_liquidaciones` (CU-O11 pasos 1-2).

Fijan el comportamiento observable antes de la reingeniería. Completan a
`test_liquidaciones.py`, que no revisaba el documento completo, el evento de
bitácora ni los ajustes sobre viajes de periodos anteriores.
"""

from datetime import timedelta

from src.recaudacion import service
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
    # El detalle va del viaje más reciente al más antiguo.
    assert [fila["viaje_id"] for fila in liq["detalle"]] == ["v2", "v1"]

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
