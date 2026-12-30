"""Métricas de los componentes intervenidos. Uso: metricas.py <backend>"""
import ast, pathlib, subprocess, sys, json
base = pathlib.Path(sys.argv[1])
OBJ = {
 "src/recaudacion/service.py": ["generar_liquidaciones","aprobar_liquidacion","pagar_liquidacion","observar_liquidacion","responder_observacion","obtener_panel_integridad_financiera"],
 "src/viajes/service_dispatch.py": ["responder_oferta"],
}
cc = json.loads(subprocess.run([sys.executable,"-m","radon","cc","-j",*[str(base/f) for f in OBJ]],capture_output=True,text=True,encoding="utf-8").stdout)
cc = {k.replace("\\","/"):v for k,v in cc.items()}
def lineas_codigo(src, nodo):
    """Líneas de la función sin docstring, comentarios ni blancos."""
    lin = src.splitlines()[nodo.lineno-1:nodo.end_lineno]
    d = nodo.body[0]
    if isinstance(d, ast.Expr) and isinstance(d.value, ast.Constant) and isinstance(d.value.value,str):
        for i in range(d.lineno, d.end_lineno+1): lin[i-nodo.lineno] = ""
    return sum(1 for l in lin if l.strip() and not l.strip().startswith("#"))
print(f"{'función':<46}{'líneas de código':>17}{'complejidad':>13}")
for f, _ in OBJ.items():
    src = (base/f).read_text(encoding="utf-8"); arbol = ast.parse(src)
    comp = next(v for k,v in cc.items() if k.endswith(f)); compn = {b["name"]:b["complexity"] for b in comp}
    print(f"--- {f}")
    for n in arbol.body:
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and (len(sys.argv)<3 or n.name in sys.argv[2].split(",")):
            print(f"{n.name:<46}{lineas_codigo(src,n):>17}{compn[n.name]:>13}")
