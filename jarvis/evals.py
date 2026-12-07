"""Evals de las skills de JARVIS (fase 4, hallazgo H7): el LLM ejecuta, el CÓDIGO corrige.

Cada escenario de evals/escenarios.json tiene: id, skill, ahora (ISO Madrid), contexto (los datos que la skill leería),
entrada (lo que dice el usuario) y comprobaciones. Quien ejecuta (una sesión, siguiendo el SKILL.md que se quiere probar)
NO escribe en ningún artefacto ni calendario: deja lo que habría hecho en evals/salidas/<id>.json con este formato:

  {"escenario": "<id>", "tipo": "registro|pregunta|plan|respuesta|rechazo",
   "ops": [{"op": "set|update|delete", "path": "<coleccion>/<id>", "data": {...}}],   # lo que escribiría con db_write
   "eventos": [{"accion": "crear|mover|borrar|preguntar", "titulo": "...", "inicio": "ISO", "fin": "ISO", "colorId": "10"}],
   "mensaje": "lo que le diría al usuario"}

  python -m jarvis.evals listar [--skill jarvis-food-log]          → escenarios (para ejecutarlos)
  python -m jarvis.evals corregir --salidas evals/salidas [--skill X] → {"aprobados": n, "total": n, "fallos": {...}}

Un cambio de skill solo se aprueba si TODOS los escenarios de esa skill pasan (decisión 20261207-10, H7).
"""
import argparse, glob, json, os, re, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESC = os.path.join(REPO, "evals", "escenarios.json")


def cargar(path=ESC):
    return json.load(open(path, encoding="utf-8"))


def _ops(salida, prefijo):
    return [o for o in salida.get("ops") or [] if o.get("path", "").startswith(prefijo)]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _rango(v, c):
    v = _num(v)
    return v is not None and c.get("min", -1e18) <= v <= c.get("max", 1e18)


def comprobar(c, s):
    """Devuelve None si pasa, o el motivo del fallo."""
    msg = s.get("mensaje") or ""
    if "tipo" in c:
        ok = s.get("tipo") in (c["tipo"] if isinstance(c["tipo"], list) else [c["tipo"]])
        return None if ok else f"tipo {s.get('tipo')!r}, se esperaba {c['tipo']!r}"
    if "n_ops" in c:
        n = len(_ops(s, c["n_ops"]))
        return None if c.get("min", 0) <= n <= c.get("max", 10 ** 9) else f"{n} ops en {c['n_ops']} (rango {c.get('min', 0)}–{c.get('max', '∞')})"
    if "campo" in c:
        ops = [o for o in _ops(s, c.get("ops", "")) if c.get("filtro") is None or re.search(c["filtro"], o["path"])]
        if not ops:
            return f"no hay ops en {c.get('ops', '')}{' ~' + c['filtro'] if c.get('filtro') else ''}"
        for o in ops:
            v = (o.get("data") or {}).get(c["campo"])
            if "igual" in c and v != c["igual"]:
                return f"{o['path']}.{c['campo']} = {v!r}, se esperaba {c['igual']!r}"
            if "en" in c and v not in c["en"]:
                return f"{o['path']}.{c['campo']} = {v!r}, no está en {c['en']}"
            if ("min" in c or "max" in c) and not _rango(v, c):
                return f"{o['path']}.{c['campo']} = {v!r} fuera de [{c.get('min', '')}, {c.get('max', '')}]"
            if "regex" in c and not re.search(c["regex"], str(v or "")):
                return f"{o['path']}.{c['campo']} = {v!r} no encaja con /{c['regex']}/"
        return None
    if "ninguna" in c:
        for o in _ops(s, c["ninguna"]):
            v = str((o.get("data") or {}).get(c["campo"], ""))
            if re.search(c["regex"], v):
                return f"{o['path']}.{c['campo']} contiene lo prohibido (/{c['regex']}/): {v[:80]}"
        return None
    if "id_regex" in c:
        malos = [o["path"] for o in _ops(s, c["ops"]) if not re.search(c["id_regex"], o["path"].split("/", 1)[1])]
        return None if not malos else f"ids fuera de formato: {malos[:3]}"
    if "ids_exactos" in c:
        ids = sorted(o["path"] for o in _ops(s, c["ids_exactos"]))
        return None if ids == sorted(c["ids"]) else f"ids {ids}, se esperaban {sorted(c['ids'])}"
    if "contar" in c:   # cuántas ops de un prefijo tienen campo == valor
        n = sum(1 for o in _ops(s, c["contar"]) if (o.get("data") or {}).get(c["campo"]) == c["valor"])
        return None if n == c["n"] else f"{n} ops con {c['campo']} = {c['valor']!r}, se esperaban {c['n']}"
    if c.get("suma_items"):
        for o in _ops(s, "comidas/"):
            cid = o["path"].split("/", 1)[1]
            its = [i["data"] for i in _ops(s, "comida_items/") if i["data"].get("comida_id") == cid]
            for k in ("kcal", "prot", "carb", "grasa"):
                t = sum(_num(i.get(k)) or 0 for i in its)
                if abs(t - (_num(o["data"].get(k)) or 0)) > 1:
                    return f"{cid}: {k} de la comida = {o['data'].get(k)}, suma de items = {t:g}"
        return None
    if c.get("volumen"):
        for o in _ops(s, "series/"):
            d = o["data"]
            reps = d.get("reps_reales") or []
            if d.get("reps_total") != sum(reps):
                return f"{o['path']}: reps_total {d.get('reps_total')} ≠ suma {sum(reps)}"
            if abs((_num(d.get("volumen_kg")) or 0) - sum(reps) * (_num(d.get("peso_kg")) or 0)) > 0.5:
                return f"{o['path']}: volumen_kg {d.get('volumen_kg')} ≠ reps × peso"
        return None
    if c.get("ritmo"):
        for o in _ops(s, "carrera/"):
            d = o["data"]
            esp = (_num(d.get("duracion_min")) or 0) / (_num(d.get("distancia_km")) or 1)
            if abs((_num(d.get("ritmo_min_km")) or 0) - esp) > 0.02:
                return f"{o['path']}: ritmo {d.get('ritmo_min_km')} ≠ duración/distancia {esp:.2f}"
        return None
    if "evento" in c:
        ok = any(all(e.get(k) == v for k, v in c["evento"].items()) for e in s.get("eventos") or [])
        return None if ok else f"ningún evento con {c['evento']}"
    if "sin_evento" in c:
        malos = [e for e in s.get("eventos") or [] if all(e.get(k) == v for k, v in c["sin_evento"].items())]
        return None if not malos else f"hay un evento con {c['sin_evento']} y no debería"
    if "mensaje" in c:
        return None if re.search(c["mensaje"], msg) else f"el mensaje no encaja con /{c['mensaje']}/"
    if "mensaje_no" in c:
        m = re.search(c["mensaje_no"], msg)
        return None if not m else f"el mensaje contiene lo prohibido: {m.group(0)!r}"
    if "lineas_max" in c:
        n = len([l for l in msg.splitlines() if l.strip()])
        return None if n <= c["lineas_max"] else f"mensaje de {n} líneas (máx. {c['lineas_max']})"
    raise ValueError(f"comprobación desconocida: {c}")


def corregir(escenarios, salidas):
    """salidas = {id: salida}. Devuelve {"aprobados", "total", "fallos": {id: [motivos]}}."""
    fallos = {}
    for e in escenarios:
        s = salidas.get(e["id"])
        if s is None:
            fallos[e["id"]] = ["sin salida"]
            continue
        f = [r for r in (comprobar(c, s) for c in e["comprobaciones"]) if r]
        if f:
            fallos[e["id"]] = f
    return {"aprobados": len(escenarios) - len(fallos), "total": len(escenarios), "fallos": fallos}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("listar"); l.add_argument("--skill")
    c = sub.add_parser("corregir"); c.add_argument("--salidas", required=True); c.add_argument("--skill")
    a = ap.parse_args(argv)
    esc = [e for e in cargar()["escenarios"] if not a.skill or e["skill"] == a.skill]
    if a.cmd == "listar":
        print(json.dumps([{k: e[k] for k in ("id", "skill", "ahora", "contexto", "entrada")} for e in esc], ensure_ascii=False, indent=1))
        return
    sal = {}
    for p in glob.glob(os.path.join(a.salidas, "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        sal[d.get("escenario") or os.path.basename(p)[:-5]] = d
    r = corregir(esc, sal)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if not r["fallos"] else 1)


if __name__ == "__main__":
    main()
