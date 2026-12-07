"""Valida el backup (data/backup/<artefacto>/<coleccion>.jsonl) contra schemas/colecciones.json.

  python -m jarvis.validate [--json]

Sale con código 1 si alguna colección no llega al 100 % de filas válidas. Los campos que falten cuentan como error
(deben existir, aunque sea con null); los que sobren son solo avisos.
"""
import argparse, glob, json, os, re, sys
from jarvis.backup import RAIZ, leer

SCHEMAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schemas", "colecciones.json")
PAT = {"date": r"^\d{4}-\d{2}-\d{2}$", "hhmm": r"^([01]\d|2[0-3]):[0-5]\d$", "week": r"^\d{4}-W\d{2}$",
       "ts": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$"}


def ok_tipo(v, t):
    if isinstance(t, list):
        return v in t
    nulo = t.endswith("?")
    t = t.rstrip("?")
    if v is None:
        return nulo or t == "any"
    if t == "any":
        return True
    if t == "str":
        return isinstance(v, str)
    if t == "bool":
        return isinstance(v, bool)
    if t == "int":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "num":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "list":
        return isinstance(v, list)
    if t in PAT:
        return isinstance(v, str) and re.match(PAT[t], v) is not None
    raise ValueError(f"tipo desconocido {t}")


def errores_doc(doc_id, data, schema):
    err = []
    if not re.match(schema["id"], doc_id):
        err.append(f"id '{doc_id}' no cumple {schema['id']}")
    if data.get("id", doc_id) != doc_id:
        err.append(f"campo id '{data.get('id')}' ≠ id del documento")
    opcionales = set(schema.get("opcional", []))
    for campo, t in schema["campos"].items():
        if campo not in data:
            if campo not in opcionales:
                err.append(f"falta '{campo}'")
        elif not ok_tipo(data[campo], t):
            err.append(f"'{campo}'={json.dumps(data[campo], ensure_ascii=False)[:40]} no es {t}")
    return err


def validar(raiz=RAIZ, schemas_path=SCHEMAS):
    schemas = {k: v for k, v in json.load(open(schemas_path, encoding="utf-8")).items() if not k.startswith("_")}
    informe = {}
    for path in sorted(glob.glob(os.path.join(raiz, "*", "*.jsonl"))):
        col = os.path.relpath(path, raiz)[:-6].replace(os.sep, "/")
        docs = leer(path)
        if col not in schemas:
            informe[col] = {"total": len(docs), "validos": None, "pct": None, "nota": "sin esquema"}
            continue
        malos, extras = {}, set()
        for i, d in docs.items():
            e = errores_doc(i, d, schemas[col])
            if e:
                malos[i] = e
            extras |= set(d) - set(schemas[col]["campos"])
        n = len(docs)
        informe[col] = {"total": n, "validos": n - len(malos), "pct": round(100 * (n - len(malos)) / n, 1) if n else 100.0,
                        "ejemplos": dict(list(malos.items())[:5]), "extras": sorted(extras)}
    return informe


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    inf = validar()
    if a.json:
        print(json.dumps(inf, ensure_ascii=False, indent=1))
    else:
        for col, r in inf.items():
            marca = "·" if r["pct"] is None else "✅" if r["pct"] == 100 else "❌"
            print(f"{marca} {col}: {r['validos']}/{r['total']}" + (f" ({r['pct']} %)" if r["pct"] is not None else " (sin esquema)"))
            for i, e in (r.get("ejemplos") or {}).items():
                print(f"     {i}: {'; '.join(e[:3])}")
            if r.get("extras"):
                print(f"     extras: {', '.join(r['extras'])}")
    sys.exit(0 if all(r["pct"] in (None, 100.0) for r in inf.values()) else 1)


if __name__ == "__main__":
    main()
