"""Prueba diferencial: ejecuta las mismas operaciones de liquidación y de respuesta a ofertas
sobre una copia de la base de demostración e imprime el estado final normalizado
(sin identificadores aleatorios). Uso: python diferencial.py <base> <salida.json>"""
import asyncio, json, sys
from collections import Counter
from datetime import UTC, datetime, timedelta

import src.core.audit as audit
import src.recaudacion.service as rec
import src.viajes.service_dispatch as desp
from src.core.db_mongo import get_mongo_client

BASE, SALIDA = sys.argv[1:3]
RELOJ = {"t": None}


class Reloj(datetime):
    @classmethod
    def now(cls, tz=None):
        return RELOJ["t"]


async def main():
    for m in (rec, audit, desp):
        m.datetime = Reloj
    db = get_mongo_client()[BASE]
    out = {}
    corte = await db.bitacora.count_documents({})

    # 1. Se deshacen las liquidaciones de la copia y se vuelven a generar los 13 periodos.
    await db.liquidaciones.delete_many({})
    await db.movimientos.update_many({}, {"$set": {"liquidacion_id": None}})
    principales = await db.movimientos.find({"tipo": "NETO_SOCIO"}).sort([("ts", 1), ("_id", 1)]).to_list(None)
    for i, m in enumerate(principales[::60]):  # ajustes con signo, repartidos en el tiempo
        await db.movimientos.insert_one({**m, "_id": f"ajuste-{i:03d}", "tipo": "AJUSTE", "motivo": "diferencial",
                                         "monto_firmado": round((-1) ** i * (0.35 + i * 0.05), 2),
                                         "ts": m["ts"] + timedelta(days=9)})
    out["ajustes_insertados"] = len(principales[::60])
    inicio = principales[0]["ts"].replace(tzinfo=UTC)
    fin = principales[-1]["ts"].replace(tzinfo=UTC)
    RELOJ["t"] = inicio + timedelta(days=7)
    corridas = []
    while RELOJ["t"] < fin + timedelta(days=8):
        r = await rec.generar_liquidaciones(db, autorizador_id="dif-admin")
        s = await rec.generar_liquidaciones(db, autorizador_id="dif-admin")  # reintento: no debe duplicar
        corridas.append([str(r["periodo_inicio"]), len(r["generadas"]), len(s["generadas"]), len(s["ya_existian"])])
        RELOJ["t"] += timedelta(days=7)
    out["corridas"] = corridas

    # 2. Transiciones, incluidas las inválidas.
    liqs = await db.liquidaciones.find({}).sort([("periodo_inicio", 1), ("conductor_id", 1)]).to_list(None)
    errores = Counter()

    async def intento(nombre, coro):
        try:
            await coro
            errores[f"{nombre}: ok"] += 1
        except Exception as e:  # noqa: BLE001 - se compara el tipo y el código de error
            errores[f"{nombre}: {type(e).__name__} {getattr(e, 'status_code', '')} {getattr(e, 'code', '')} {e}"] += 1

    for i, l in enumerate(liqs):
        kw = {"liquidacion_id": l["_id"]}
        obs = {**kw, "conductor_id": l["conductor_id"], "motivo": "No coincide"}
        resp = {**kw, "autorizador_id": "dif-admin", "motivo": "Revisado"}
        c = i % 6
        if c == 0:
            await intento("pagar sin aprobar", rec.pagar_liquidacion(db, **kw, autorizador_id="dif-admin"))
            await intento("aprobar", rec.aprobar_liquidacion(db, **kw, aprobador_id="dif-admin"))
            await intento("aprobar dos veces", rec.aprobar_liquidacion(db, **kw, aprobador_id="dif-admin"))
        elif c == 1:
            await intento("aprobar", rec.aprobar_liquidacion(db, **kw, aprobador_id="dif-admin"))
            await intento("pagar", rec.pagar_liquidacion(db, **kw, autorizador_id="dif-admin"))
            await intento("observar pagada", rec.observar_liquidacion(db, **obs))
        elif c == 2:
            await intento("observar ajena", rec.observar_liquidacion(db, **{**obs, "conductor_id": "otro"}))
            await intento("observar", rec.observar_liquidacion(db, **obs))
        elif c == 3:
            await intento("observar", rec.observar_liquidacion(db, **obs))
            await intento("responder sin monto", rec.responder_observacion(db, **resp, ratificar=False, ajuste_monto=None))
            await intento("responder con ajuste", rec.responder_observacion(db, **resp, ratificar=False, ajuste_monto=0.75))
        elif c == 4:
            await intento("observar", rec.observar_liquidacion(db, **obs))
            await intento("ratificar", rec.responder_observacion(db, **resp, ratificar=True, ajuste_monto=None))
        else:
            await intento("responder no observada", rec.responder_observacion(db, **resp, ratificar=True, ajuste_monto=None))
    await intento("inexistente", rec.aprobar_liquidacion(db, liquidacion_id="no-existe", aprobador_id="dif-admin"))
    out["transiciones"] = dict(sorted(errores.items()))

    # 3. Respuesta a ofertas: 40 viajes devueltos a OFERTADO, mitad se acepta y mitad se rechaza.
    vistos, elegidos = set(), []
    async for v in db.viajes.find({"estado": "PAGADO"}).sort([("ts_solicitud", 1), ("_id", 1)]):
        if v["conductor_id"] not in vistos:
            vistos.add(v["conductor_id"]); elegidos.append(v)
    ofertas = []
    for i, v in enumerate(elegidos):
        await db.viajes.update_one({"_id": v["_id"]}, {"$set": {
            "estado": "OFERTADO", "conductor_ofertado_id": v["conductor_id"], "ts_oferta_emitida": RELOJ["t"],
            "conductor_id": None, "vehiculo_id": None, "ts_asignacion": None}})
        await db.ofertas.insert_one({"_id": f"dif-{i}", "viaje_id": v["_id"], "conductor_id": v["conductor_id"],
                                     "resultado": None, "ts_emision": RELOJ["t"]})
        RELOJ["t"] += timedelta(seconds=3)
        await intento("oferta aceptada" if i % 2 == 0 else "oferta rechazada",
                      desp.responder_oferta(db, conductor_id=v["conductor_id"], aceptar=i % 2 == 0))
        await intento("responder de nuevo", desp.responder_oferta(db, conductor_id=v["conductor_id"], aceptar=True))
        ofertas.append([await db.viajes.find_one({"_id": v["_id"]}), await db.ofertas.find_one({"_id": f"dif-{i}"}),
                        (await db.usuarios.find_one({"_id": v["conductor_id"]}))["conductor"]["estado_servicio"]])
    out["ofertas_resultado"] = {k: n for k, n in sorted(errores.items()) if "ofert" in k or "de nuevo" in k}
    out["ofertas"] = ofertas

    # 4. Estado final comparable: los id nuevos se reemplazan por (socio, periodo).
    liqs = await db.liquidaciones.find({}).to_list(None)
    alias = {l["_id"]: f"{l['conductor_id']}|{l['periodo_inicio']}" for l in liqs}
    for l in liqs:
        l["_id"] = alias[l["_id"]]
        l["orden_del_detalle"] = [d["ts"] for d in l["detalle"]]  # el orden también debe coincidir
        l["detalle"].sort(key=lambda d: d["viaje_id"])
    out["liquidaciones"] = sorted(liqs, key=lambda l: l["_id"])
    out["enlaces"] = sorted([m["_id"], alias.get(m["liquidacion_id"])] for m in await db.movimientos.find({}).to_list(None))
    eventos = await db.bitacora.find({}).sort("$natural", 1).skip(corte).to_list(None)
    out["bitacora"] = sorted(json.dumps({**e, "_id": 0, "entidad_id": alias.get(e.get("entidad_id"), e.get("entidad_id"))},
                                        default=str, sort_keys=True) for e in eventos)
    open(SALIDA, "w", encoding="utf8").write(json.dumps(out, default=str, sort_keys=True, indent=1, ensure_ascii=False))
    estados = Counter(l["estado"] for l in liqs)
    print("periodos:", len(corridas), "| liquidaciones:", len(liqs), dict(sorted(estados.items())))
    print("con ajuste:", sum(1 for l in liqs if l["ajustes"]), "| movimientos enlazados:", sum(1 for e in out["enlaces"] if e[1]))
    print("eventos de bitácora:", len(eventos), "| ofertas respondidas:", len(ofertas))
    for k, n in sorted(errores.items()):
        print(f"  {n:>4}  {k}")

asyncio.run(main())
