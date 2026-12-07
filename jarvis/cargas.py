"""Cargas deterministas del repo a los artefactos, con diff (solo se escribe lo que cambia).

  python -m jarvis.cargas oura --dias-actuales /tmp/bk/dias.txt [--dash-actuales /tmp/bk/dash.txt] --salida /tmp/ops/oura [--n 4]
  python -m jarvis.cargas banco --hoy 2026-12-08 --movs-actuales /tmp/bk/movs.txt [--saldos-actuales …] [--estado-actual …] --salida /tmp/ops/banco
  python -m jarvis.cargas reclasificar --movs-actuales /tmp/bk/movs_todos.txt --salida /tmp/ops/reclas

Los *-actuales son la salida de db_query/db_list de esas colecciones (con versión). Imprime un resumen JSON con lotes y fallos.
"""
import argparse, csv, datetime as dt, json, os, re
from jarvis import core

TXT_OURA = {"day", "bedtime", "wake_time", "workouts", "optimal_bedtime_start", "optimal_bedtime_end",
            "stress_day_summary", "resilience_level", "tags"}


def tipar_oura(fila):
    out = {}
    for k, v in fila.items():
        if v in ("", None):
            out[k] = None
        elif k in TXT_OURA:
            out[k] = v
        else:
            f = float(v)
            out[k] = int(f) if f.is_integer() and "." not in v else f
    return out


def plan_oura(filas_csv, actuales, n=4, ahora=None, dash_actuales=None):
    """Últimos n días del CSV → ops para Oura Log (dias/<d>) y dashboard (data/oura/dias/<d>)."""
    ahora = ahora or core.ahora_iso()
    ops, ops_dash, fallos = [], [], []
    for fila in sorted(filas_csv, key=lambda r: r["day"])[-n:]:
        d = tipar_oura(fila)
        dia = d["day"]
        act = actuales.get(dia)
        if act:
            viejo = {k: v for k, v in act[0].items() if k != "copiado"}
            if viejo == d:
                continue
            tv, tn = viejo.get("total_sleep_h"), d.get("total_sleep_h")
            if tv is not None and (tn is None or tn < tv - 2):
                fallos.append(f"Oura: la descarga de {dia} trae {tn} h de sueño frente a {tv} h ya cargadas (¿solo una siesta?); mantengo la noche")
                continue
        doc = {**d, "copiado": ahora}
        ops.append({"op": "set", "path": f"dias/{dia}", "data": doc, **({"ifVersion": act[1]} if act else {})})
        if dash_actuales is not None:
            a2 = dash_actuales.get(dia)
            ops_dash.append({"op": "set", "path": f"data/oura/dias/{dia}", "data": doc, **({"ifVersion": a2[1]} if a2 else {})})
    return ops, ops_dash, fallos


def categorizar(concepto, contraparte, reglas):
    texto = f"{concepto or ''} {contraparte or ''}".lower()
    for r in sorted(reglas.values(), key=lambda r: -r["prioridad"]):
        if re.search(r["patron"], texto):
            return r["categoria"]
    return None


def es_traspaso(concepto, categoria):
    return categoria == "traspaso" or (concepto or "").upper().startswith("TRASPASO")


def plan_bbva(hoy, filas_mov, actuales, reglas, ahora=None, dias=10):
    """Movimientos de los últimos `dias`: nuevos → set con categoría por reglas; existentes → update solo de los campos del banco."""
    ahora = ahora or core.ahora_iso()
    desde = (hoy - dt.timedelta(days=dias)).isoformat()
    ops = []
    for f in filas_mov:
        if f["fecha"] < desde:
            continue
        base = {"id": f["id"], "fecha": f["fecha"], "fecha_valor": f["fecha_valor"] or None, "mes": f["fecha"][:7],
                "cuenta": f["cuenta"], "importe": float(f["importe"]), "moneda": f["moneda"], "concepto": f["concepto"],
                "contraparte": f["contraparte"] or None, "fuente": "sync"}
        act = actuales.get(f["id"])
        if act is None:
            cat = categorizar(f["concepto"], f["contraparte"], reglas)
            ops.append({"op": "set", "path": f"movimientos/{f['id']}", "data": {**base, "categoria": cat,
                        "categoria_fuente": "regla" if cat else None, "es_traspaso": es_traspaso(f["concepto"], cat), "copiado": ahora}})
        else:
            cambios = {k: v for k, v in base.items() if act[0].get(k) != v and not (k == "contraparte" and v is None)}
            if cambios:
                ops.append({"op": "update", "path": f"movimientos/{f['id']}", "ifVersion": act[1], "data": {**cambios, "copiado": ahora}})
    return ops


def plan_saldos(filas_saldo, actuales, ahora=None):
    """Saldos del último día del CSV → saldos/<fecha>-<últimos 4 de la cuenta> (set; solo si cambian)."""
    ahora = ahora or core.ahora_iso()
    if not filas_saldo:
        return []
    ult = max(f["fecha"] for f in filas_saldo)
    ops = []
    for f in filas_saldo:
        if f["fecha"] != ult:
            continue
        sid = f"{f['fecha']}-{f['cuenta'][-4:]}"
        doc = {"id": sid, "fecha": f["fecha"], "cuenta": f["cuenta"], "saldo": float(f["saldo"]), "moneda": f["moneda"],
               "tipo": f.get("tipo") or None, "fuente": "sync"}
        act = actuales.get(sid)
        if act and {k: v for k, v in act[0].items() if k != "copiado"} == doc:
            continue
        ops.append({"op": "set", "path": f"saldos/{sid}", "data": {**doc, "copiado": ahora}, **({"ifVersion": act[1]} if act else {})})
    return ops


def plan_reclasificar(actuales, reglas):
    """Reaplica las reglas a todo el histórico salvo lo corregido a mano (manual) y lo que clasificó Claude sin regla."""
    ops = []
    for mid, (d, ver) in sorted(actuales.items()):
        if d.get("categoria_fuente") == "manual":
            continue
        cat = categorizar(d.get("concepto"), d.get("contraparte"), reglas)
        if cat is None and d.get("categoria_fuente") == "claude":
            continue
        nuevo = {"categoria": cat or "otros", "categoria_fuente": "regla", "es_traspaso": es_traspaso(d.get("concepto"), cat)}
        if any(d.get(k) != v for k, v in nuevo.items()):
            ops.append({"op": "update", "path": f"movimientos/{mid}", "ifVersion": ver, "data": nuevo})
    return ops


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("oura"); o.add_argument("--dias-actuales", required=True); o.add_argument("--dash-actuales")
    o.add_argument("--n", type=int, default=4); o.add_argument("--salida", required=True)
    b = sub.add_parser("banco"); b.add_argument("--hoy", required=True); b.add_argument("--movs-actuales", required=True)
    b.add_argument("--saldos-actuales"); b.add_argument("--estado-actual"); b.add_argument("--salida", required=True)
    r = sub.add_parser("reclasificar"); r.add_argument("--movs-actuales", required=True); r.add_argument("--salida", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "oura":
        filas = list(csv.DictReader(open(os.path.join(core.REPO, "data/oura/resumen_diario.csv"))))
        dash = core.leer_dump(a.dash_actuales) if a.dash_actuales else None
        ops, ops_dash, fallos = plan_oura(filas, core.leer_dump(a.dias_actuales), a.n, dash_actuales=dash)
        out = {"ops": len(ops), "lotes": core.guardar_lotes(ops, a.salida),
               "lotes_dashboard": core.guardar_lotes(ops_dash, a.salida + "_dash"), "fallos": fallos}
    elif a.cmd == "banco":
        filas = list(csv.DictReader(open(os.path.join(core.REPO, "data/finance/movimientos.csv"))))
        ops = plan_bbva(dt.date.fromisoformat(a.hoy), filas, core.leer_dump(a.movs_actuales), core.leer_backup("finance_log/reglas"))
        sal = list(csv.DictReader(open(os.path.join(core.REPO, "data/finance/saldos.csv"))))
        ops += plan_saldos(sal, core.leer_dump(a.saldos_actuales))
        est = json.load(open(os.path.join(core.REPO, "data/finance/estado.json")))
        act = core.leer_dump(a.estado_actual).get("actual")
        ops.append({"op": "set", "path": "estado/actual", "data": {**est, "id": "actual", "copiado": core.ahora_iso()},
                    **({"ifVersion": act[1]} if act else {})})
        out = {"ops": len(ops), "lotes": core.guardar_lotes(ops, a.salida), "fallos": []}
    else:
        ops = plan_reclasificar(core.leer_dump(a.movs_actuales), core.leer_backup("finance_log/reglas"))
        out = {"ops": len(ops), "lotes": core.guardar_lotes(ops, a.salida), "fallos": []}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
