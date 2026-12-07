"""Utilidades comunes: leer volcados de artefactos (con versión), Config del backup, horas de Madrid y lotes de ops."""
import datetime as dt, json, os, re
from zoneinfo import ZoneInfo

MAD = ZoneInfo("Europe/Madrid")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _texto(contenido):
    s = contenido.strip()
    if s.startswith("["):
        try:
            return "\n".join(p.get("text", "") for p in json.loads(s) if isinstance(p, dict))
        except ValueError:
            pass
    return contenido


def leer_dump(path):
    """Salida de db_list/db_query guardada en un archivo → {id: (data, version)}. Archivo ausente → {}."""
    if not path or not os.path.exists(path):
        return {}
    out = {}
    for linea in _texto(open(path, encoding="utf-8").read()).splitlines():
        linea = linea.strip()
        if linea.startswith("{") and '"data"' in linea:
            try:
                d = json.loads(linea)
            except ValueError:
                continue
            if isinstance(d.get("data"), dict) and "id" in d:
                out[str(d["id"])] = (d["data"], d.get("version"))
    return out


def leer_backup(coleccion, repo=REPO):
    p = os.path.join(repo, "data", "backup", coleccion + ".jsonl")
    if not os.path.exists(p):
        return {}
    return {json.loads(l)["id"]: json.loads(l)["data"] for l in open(p, encoding="utf-8") if l.strip()}


def objetivos_vigentes(fecha, repo=REPO):
    """{kpi: valor} de los objetivos vigentes en `fecha` (desde ≤ fecha ≤ hasta|∞)."""
    f = fecha.isoformat()
    out = {}
    for o in leer_backup("config/objetivos", repo).values():
        if (o.get("desde") or "") <= f and (o.get("hasta") is None or f <= o["hasta"]):
            out[o["kpi"]] = o["valor"]
    return out


def restriccion_que_bloquea(tarea_id, fecha, repo=REPO):
    """Zona de la restricción médica vigente ese día que bloquea la tarea (campo tareas_bloqueadas), o None."""
    f = fecha.isoformat()
    for r in leer_backup("config/restricciones", repo).values():
        if r.get("desde", "") <= f and (r.get("hasta") is None or f <= r["hasta"]) and tarea_id in (r.get("tareas_bloqueadas") or []):
            return r.get("zona")
    return None


def hora_madrid(iso):
    """'2026-11-20T02:01:55.000+01:00' → datetime en Madrid (o None)."""
    if not iso:
        return None
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(MAD)


def minutos_desde_18(hhmm_o_dt):
    """Minutos desde las 18:00 del día anterior: permite comparar horas de acostarse que cruzan medianoche."""
    if isinstance(hhmm_o_dt, str):
        h, m = map(int, hhmm_o_dt.split(":"))
    else:
        h, m = hhmm_o_dt.hour, hhmm_o_dt.minute
    return (h - 18) % 24 * 60 + m


def ahora_iso():
    return dt.datetime.now(MAD).replace(microsecond=0).isoformat()


def op_escribir(path, data, actual):
    """Op de db_write: 'set' para documentos nuevos; 'update' con ifVersion para los existentes (actual = (data, version))."""
    if actual is None:
        return {"op": "set", "path": path, "data": data}
    return {"op": "update", "path": path, "ifVersion": actual[1], "data": data}


def guardar_lotes(ops, prefijo, n=50):
    """Escribe <prefijo>_1.json, _2.json… (≤ n ops cada uno) listos para pasar tal cual a db_write. Devuelve las rutas."""
    rutas = []
    for i in range(0, len(ops), n):
        p = f"{prefijo}_{i // n + 1}.json"
        json.dump(ops[i:i + n], open(p, "w", encoding="utf-8"), ensure_ascii=False)
        rutas.append(p)
    return rutas
