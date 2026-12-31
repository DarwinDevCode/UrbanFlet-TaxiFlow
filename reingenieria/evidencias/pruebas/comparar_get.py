"""Compara, sobre la misma base, las respuestas GET del backend original (8001) y del intervenido (8002)."""
import json, urllib.request, urllib.error
VIEJO, NUEVO = "http://127.0.0.1:8001", "http://127.0.0.1:8002"
def pedir(base, ruta, token=None, cuerpo=None):
    r = urllib.request.Request(base + ruta, data=json.dumps(cuerpo).encode() if cuerpo else None,
        headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(r, timeout=30) as f: return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
import os
def entrar(t, p): return pedir(NUEVO, "/auth/login", cuerpo={"identificador": t, "password": p})[1]["access_token"]
staff = entrar("+593900000001", os.environ["P_STAFF"]); ger = entrar("+593900000010", os.environ["P_GER"])
S = """/captacion/panel-tactico/conversion /captacion/panel-tactico/altas-retencion /captacion/panel-estrategico/crecimiento
/cumplimiento/panel-tactico/documentacion-vigente /cumplimiento/panel-tactico/documentacion-tendencia /cumplimiento/panel-estrategico/cumplimiento-normativo
/mantenimiento/panel-tactico/cumplimiento-preventivo /mantenimiento/panel-tactico/costo-top-vehiculos /mantenimiento/panel-estrategico/estado-costo-flota
/flota/panel-tactico/franja-activa /viajes/panel-tactico/tiempo-asignacion /viajes/panel-tactico/tasa-cancelacion /viajes/panel-estrategico/confiabilidad
/pagos/panel-tactico/tasa-discrepancias /liquidaciones/panel-tactico/margen-comision /liquidaciones/panel-estrategico/integridad-financiera
/liquidaciones/panel-estrategico/integridad-financiera?meses=3 /auditoria/panel-tactico/uso-integraciones /plataforma/indicadores
/plataforma/panel-tactico/corridas /plataforma/panel-tactico/cuarentena-dominio /plataforma/panel-estrategico/capacidades
/liquidaciones /liquidaciones?estado=OBSERVADA /liquidaciones?periodo_inicio=2026-12-11T05:00:00Z&limit=100 /liquidaciones/alertas-saldo-negativo /pagos/discrepancias""".split()
G = "/estrategico/rentabilidad-demanda /estrategico/tablero-ejecutivo /auditoria/panel-estrategico/gobernanza".split()
iguales = 0
def sin_hora(x):
    """'desde' es la hora de la petición menos 180 días: cambia en cada llamada, también en el código original."""
    if isinstance(x, dict): return {k: sin_hora(v) for k, v in x.items() if k != "desde"}
    return x
print(f"{'ruta':<66}{'antes':>6}{'después':>8}{'bytes':>8}  resultado")
for ruta, tok in [(r, staff) for r in S] + [(r, ger) for r in G] + [("/liquidaciones/panel-estrategico/integridad-financiera", None), ("/estrategico/tablero-ejecutivo", staff)]:
    a, b = pedir(VIEJO, ruta, tok), pedir(NUEVO, ruta, tok)
    ta, tb = (json.dumps(x[1], sort_keys=True) for x in (a, b))
    ok = sin_hora(a[1]) == sin_hora(b[1]) and a[0] == b[0]; iguales += ok
    print(f"{ruta:<66}{a[0]:>6}{b[0]:>8}{len(tb):>8}  {'igual' if ok else 'DISTINTO'}")
print(f"\n{iguales} de {len(S)+len(G)+2} respuestas iguales")
