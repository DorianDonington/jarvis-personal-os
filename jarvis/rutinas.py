"""Reglas deterministas del Routine Log: autocompletado con Oura y cierre de días.

  python -m jarvis.rutinas --hoy 2026-12-08 --tareas /tmp/bk/tareas.txt [--oura data/oura/resumen_diario.csv] --salida /tmp/ops/rutinas

--tareas: salida de db_query de tareas/ con fecha >= HOY − 8 días (con versión).
Escribe los lotes de ops (≤ 50) e imprime un resumen JSON con los fallos de proceso que hay que avisar.
Reglas (decisiones 20261124-03 y 20261207-07):
- Noche VÁLIDA = sleep_score no nulo y total_sleep_h ≥ 3. Con noche incompleta HOY no se cierra; un día anterior sí (false, "sin dato").
- levantarse(D) con dias/D.wake_time ≤ objetivo hora_levantarse · cama-0000(D) con dias/D+1.bedtime ≤ hora_acostarse ·
  caminar-casa(D) con dias/D.z2_min ≥ caminar_casa_z2_min (solo días ya terminados). Oura manda sobre lo que diga el usuario.
- Una restricción médica vigente que bloquea la tarea la cierra como "Pausa médica (<zona>)", nunca como fallo.
- Oura re-evalúa HOY y AYER aunque ya estén cerradas; los días anteriores solo si siguen abiertos.
- Si la fila de Oura que hace falta aún no existe (sync caída), la tarea espera hasta 2 días antes de cerrarse "sin dato".
- Toda tarea anterior a HOY que siga en null se cierra (Oura → su dato; el resto → "sin respuesta").
"""
import argparse, csv, datetime as dt, json, os
from jarvis import core

OURA_TAREAS = ("levantarse", "cama-0000", "caminar-casa")
DEF = {"hora_levantarse": "08:15", "hora_acostarse": "00:15", "caminar_casa_z2_min": 45}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def noche_valida(fila):
    return bool(fila) and _num(fila.get("sleep_score")) is not None and (_num(fila.get("total_sleep_h")) or 0) >= 3


def decidir(tarea_id, fecha, hoy, oura, obj):
    """(hecha, motivo) según Oura, o None si aún no se puede decidir (HOY sin noche válida, caminar de hoy, o la fila de
    Oura que hace falta aún no ha llegado y es de hace ≤ 2 días: la sync puede haber fallado; se decide en otra carga)."""
    d = fecha.isoformat()
    falta = (fecha + dt.timedelta(days=1 if tarea_id == "cama-0000" else 0)).isoformat() not in oura
    if falta and (hoy - fecha).days <= 2:
        return None
    if tarea_id == "levantarse":
        fila = oura.get(d)
        if not noche_valida(fila):
            return None if fecha >= hoy else (False, "Oura: sin dato (noche incompleta)")
        w = core.hora_madrid(fila["wake_time"])
        return (core.minutos_desde_18(w) <= core.minutos_desde_18(obj["hora_levantarse"]) if w.hour < 18 else False,
                f"Oura: levantado {w:%H:%M}")
    if tarea_id == "cama-0000":
        if fecha >= hoy:
            return None
        fila = oura.get((fecha + dt.timedelta(days=1)).isoformat())
        if not noche_valida(fila):
            # la noche de HOY puede estar a medio sincronizar a las 9:15: se decide en la carga de mañana
            return None if fecha + dt.timedelta(days=1) >= hoy else (False, "Oura: sin dato (noche incompleta)")
        b = core.hora_madrid(fila["bedtime"])
        return (core.minutos_desde_18(b) <= core.minutos_desde_18(obj["hora_acostarse"]), f"Oura: a la cama {b:%H:%M}")
    if tarea_id == "caminar-casa":
        if fecha >= hoy:
            return None
        z2 = _num((oura.get(d) or {}).get("z2_min"))
        if z2 is None:
            return (False, "Oura: sin dato de Z2")
        return (z2 >= float(obj["caminar_casa_z2_min"]), f"Oura: {int(z2)} min en Z2")
    raise ValueError(tarea_id)


def planificar(hoy, tareas, oura, obj, bloqueo=lambda tarea_id, fecha: None, ts=None):
    """tareas = {id: (data, version)}. Devuelve (ops, fallos)."""
    ts = ts or core.ahora_iso()
    ops, fallos, sin_cerrar_ayer, viejas = [], [], [], 0
    ayer = hoy - dt.timedelta(days=1)
    if f"{hoy:%Y%m%d}-levantarse" not in tareas:
        fallos.append("Rutinas: el check-in de las 8:13 no creó las tareas de hoy")
    for tid, (d, ver) in sorted(tareas.items()):
        fecha = dt.date.fromisoformat(d["fecha"])
        if fecha > hoy or not d.get("prevista", True) and d.get("hecha") is not None:
            continue
        nuevo = None
        zona = bloqueo(d["tarea_id"], fecha)
        if zona and d.get("hecha") is not True:
            nuevo = (False, f"Pausa médica ({zona}): no cuenta como fallo", "sistema")
        elif d["tarea_id"] in OURA_TAREAS and (fecha >= ayer or d.get("hecha") is None):
            # Oura re-evalúa HOY y AYER (la descarga de hoy trae la noche completa); lo anterior solo si sigue abierto.
            r = decidir(d["tarea_id"], fecha, hoy, oura, obj)
            if r is not None:
                nuevo = (r[0], r[1], "oura")
        elif d.get("hecha") is None and fecha < hoy:
            nuevo = (False, "sin respuesta", "sistema")
            if fecha == ayer:
                sin_cerrar_ayer.append(d["tarea_id"])
            elif (hoy - fecha).days > 7:
                viejas += 1
        if nuevo and (d.get("hecha"), d.get("motivo"), d.get("fuente")) != nuevo:
            ops.append({"op": "update", "path": f"tareas/{tid}", "ifVersion": ver,
                        "data": {"hecha": nuevo[0], "motivo": nuevo[1], "fuente": nuevo[2], "ts": ts}})
    if sin_cerrar_ayer:
        fallos.append(f"Rutinas: el cierre de las 22:00 de {ayer:%d/%m} no se hizo; lo he cerrado yo ({len(sin_cerrar_ayer)} tareas)")
    if viejas:
        fallos.append(f"Rutinas: {viejas} tareas de hace más de 7 días seguían abiertas; cerradas")
    return ops, fallos


def leer_oura(path):
    return {r["day"]: {k: (v if v != "" else None) for k, v in r.items()} for r in csv.DictReader(open(path))} if os.path.exists(path) else {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy", required=True); ap.add_argument("--tareas", required=True)
    ap.add_argument("--oura", default=os.path.join(core.REPO, "data/oura/resumen_diario.csv")); ap.add_argument("--salida", required=True)
    a = ap.parse_args(argv)
    hoy = dt.date.fromisoformat(a.hoy)
    obj = {**DEF, **{k: v for k, v in core.objetivos_vigentes(hoy).items() if k in DEF}}
    ops, fallos = planificar(hoy, core.leer_dump(a.tareas), leer_oura(a.oura), obj, core.restriccion_que_bloquea)
    print(json.dumps({"ops": len(ops), "lotes": core.guardar_lotes(ops, a.salida), "fallos": fallos, "objetivos": obj}, ensure_ascii=False))


if __name__ == "__main__":
    main()
