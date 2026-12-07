"""Copia de seguridad de las bases de datos de los artefactos de JARVIS en el repo.

Uso (desde una sesión de Claude, tras db_list / db_query):
  python -m jarvis.backup ingest <artefacto> <coleccion> <archivo_con_la_salida_de_la_herramienta> [--completo]
  python -m jarvis.backup aplicar <artefacto> <lote_1.json> [<lote_2.json> …]   (tras escribir esos lotes con db_write)

- El archivo puede ser la salida tal cual de db_list/db_query (texto con una línea JSON por documento) o el
  JSON que guarda el harness cuando la salida es grande ([{"type": "text", "text": "..."}]).
- Sin --completo hace upsert por id (copia incremental). Con --completo, la colección queda EXACTAMENTE como
  la salida (los documentos borrados en el artefacto desaparecen del backup).
- Destino: data/backup/<artefacto>/<coleccion>.jsonl, una línea por documento, ordenado por id. Git es el historial.
"""
import argparse, json, os, sys

RAIZ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "backup")


def _texto(contenido):
    """Devuelve el texto plano, venga como texto o como el JSON que guarda el harness."""
    s = contenido.strip()
    if s.startswith("["):
        try:
            partes = json.loads(s)
            return "\n".join(p.get("text", "") for p in partes if isinstance(p, dict))
        except ValueError:
            pass
    return contenido


def parsear(contenido):
    """Extrae {id: data} de la salida de db_list/db_query/db_get."""
    docs = {}
    for linea in _texto(contenido).splitlines():
        linea = linea.strip()
        if not (linea.startswith("{") and '"data"' in linea and '"id"' in linea):
            continue
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        if isinstance(d, dict) and "id" in d and isinstance(d.get("data"), dict):
            docs[str(d["id"])] = d["data"]
    return docs


def ruta(artefacto, coleccion, raiz=RAIZ):
    return os.path.join(raiz, artefacto, coleccion.strip("/") + ".jsonl")


def leer(path):
    out = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for linea in f:
                if linea.strip():
                    d = json.loads(linea)
                    out[str(d["id"])] = d["data"]
    return out


def escribir(path, docs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for i in sorted(docs):
            f.write(json.dumps({"id": i, "data": docs[i]}, ensure_ascii=False, sort_keys=True) + "\n")


def ingest(artefacto, coleccion, contenido, completo=False, raiz=RAIZ):
    nuevos = parsear(contenido)
    path = ruta(artefacto, coleccion, raiz)
    antes = leer(path)
    docs = dict(nuevos) if completo else {**antes, **nuevos}
    cambiados = sum(1 for i, d in docs.items() if antes.get(i) != d)
    borrados = len(set(antes) - set(docs))
    escribir(path, docs)
    return {"coleccion": f"{artefacto}/{coleccion}", "leidos": len(nuevos), "total": len(docs),
            "cambiados": cambiados, "borrados": borrados}


def aplicar(artefacto, ops, raiz=RAIZ):
    """Aplica al backup las ops que se acaban de escribir con db_write (set reemplaza, update/merge fusionan, delete borra),
    para no tener que volver a leer el artefacto. Devuelve {coleccion: n_ops}."""
    por_col = {}
    for o in ops:
        col, _, doc_id = o["path"].rpartition("/")
        por_col.setdefault(col, []).append((o["op"], doc_id, o.get("data") or {}))
    for col, lista in por_col.items():
        path = ruta(artefacto, col, raiz)
        docs = leer(path)
        for op, doc_id, data in lista:
            if op == "set":
                docs[doc_id] = data
            elif op in ("update", "merge"):
                docs[doc_id] = {**docs.get(doc_id, {}), **{k: v for k, v in data.items() if not (isinstance(v, dict) and v.get("__delete__"))}}
            elif op == "delete":
                docs.pop(doc_id, None)
        escribir(path, docs)
    return {c: len(l) for c, l in por_col.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("ingest")
    i.add_argument("artefacto"); i.add_argument("coleccion"); i.add_argument("archivo")
    i.add_argument("--completo", action="store_true")
    ap_ = sub.add_parser("aplicar")
    ap_.add_argument("artefacto"); ap_.add_argument("lotes", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "aplicar":
        ops = [o for p in a.lotes for o in json.load(open(p, encoding="utf-8"))]
        print(json.dumps(aplicar(a.artefacto, ops), ensure_ascii=False)); return
    with open(a.archivo, encoding="utf-8") as f:
        r = ingest(a.artefacto, a.coleccion, f.read(), a.completo)
    if r["leidos"] == 0:
        print(json.dumps({**r, "error": "no se ha leído ningún documento"}, ensure_ascii=False)); sys.exit(1)
    print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
