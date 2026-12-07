"""Observabilidad de JARVIS: latidos de las tareas programadas (fase 3, hallazgo H4 de la auditoría).

`last_run: SUCCEEDED` solo dice que la sesión acabó. Cada tarea programada escribe su latido en
`ejecuciones/<tarea>-<YYYYMMDD>` de JARVIS · Config: al empezar (estado "en_curso") y al terminar (ok|parcial|fallo|no_hecho).

  python -m jarvis.salud revisar --latidos /tmp/dump/ejecuciones.txt [--ahora 2026-12-08T09:20:00+01:00]
      → {"fallos": [...], "esperadas": [...]}  ventana = (ayer 09:15, ahora]: lo que ha pasado desde la carga anterior.
  python -m jarvis.salud semana --desde 2026-12-01 --hasta 2026-12-07 --latidos <dump>   → resumen por tarea

Estados: en_curso (empezó), ok, parcial (hizo parte), fallo (no pudo hacer su trabajo), no_hecho (corrió pero
el usuario no contestó: no es fallo de proceso, es adherencia; cuenta en la revisión, no en Data Quality).
"""
import argparse, datetime as dt, json
from jarvis import core

# id → (nombre, días de la semana [0 = lunes], hora de inicio programada, minutos de gracia para cerrar el latido)
TAREAS = {
    "manana":   ("Check-in de las 8:13", range(7), "08:13", 240),
    "dq":       ("Carga + Data Quality de las 9:15", range(7), "09:15", 60),
    "radar":    ("Radar IA de las 13:43", range(7), "13:43", 60),
    "noche":    ("Check-in de las 22:00", range(7), "22:00", 180),
    "repaso":   ("Repaso semanal del domingo", (6,), "07:47", 60),
    "revision": ("Revisión semanal del domingo", (6,), "16:50", 180),
}
INICIO = dt.date(2026, 12, 8)   # primer día con latidos: antes no se juzga
ESTADOS = ("en_curso", "ok", "parcial", "fallo", "no_hecho")


def programadas(desde, hasta):
    """[(tarea, fecha, datetime de inicio)] con inicio en (desde, hasta]."""
    out, d = [], desde.date() - dt.timedelta(days=1)
    while d <= hasta.date():
        for t, (_, dias, hora, _) in TAREAS.items():
            if d.weekday() in dias:
                h, m = map(int, hora.split(":"))
                ini = dt.datetime.combine(d, dt.time(h, m), core.MAD)
                if desde < ini <= hasta:
                    out.append((t, d, ini))
        d += dt.timedelta(days=1)
    return sorted(out, key=lambda x: x[2])


def revisar(ahora, latidos):
    """Fallos de proceso de las ejecuciones programadas desde la carga anterior (ayer 09:15) hasta `ahora`.
    La carga en curso (dq de hoy) no se juzga a sí misma. latidos = {id: data}."""
    hoy = ahora.date()
    desde = dt.datetime.combine(hoy - dt.timedelta(days=1), dt.time(9, 15), core.MAD) - dt.timedelta(minutes=1)
    fallos, esperadas = [], []
    for t, fecha, ini in programadas(desde, ahora):
        if (t == "dq" and fecha == hoy) or fecha < INICIO:
            continue
        nombre, _, _, gracia = TAREAS[t]
        lid = f"{t}-{fecha:%Y%m%d}"
        esperadas.append(lid)
        l = latidos.get(lid)
        cuando = f"{nombre} del {fecha:%d/%m}"
        if not l:
            fallos.append(f"{cuando} no dejó latido: no llegó a correr (límite de uso, error de la tarea o desactivada)")
        elif l.get("estado") == "en_curso":
            if ahora >= ini + dt.timedelta(minutes=gracia):
                fallos.append(f"{cuando} empezó pero no terminó: se cortó a medias")
        elif l.get("estado") in ("fallo", "parcial"):
            err = (l.get("errores") or ["sin detalle"])[0]
            fallos.append(f"{cuando} {'falló' if l['estado'] == 'fallo' else 'solo hizo una parte'}: {err}")
    return fallos, esperadas


def duracion_min(l):
    try:
        return round((dt.datetime.fromisoformat(l["fin"]) - dt.datetime.fromisoformat(l["inicio"])).total_seconds() / 60, 1)
    except (KeyError, TypeError, ValueError):
        return None


def semana(desde, hasta, latidos):
    """Resumen por tarea de [desde, hasta]: esperadas, con latido, ok, no_hecho, fallos, duración media (min)
    y, para los check-ins y la revisión, % de veces que el usuario contestó."""
    ini = dt.datetime.combine(desde, dt.time(0, 0), core.MAD) - dt.timedelta(seconds=1)
    fin = dt.datetime.combine(hasta, dt.time(23, 59), core.MAD)
    res = {}
    for t, fecha, _ in programadas(ini, fin):
        if fecha < INICIO:
            continue
        r = res.setdefault(t, {"esperadas": 0, "con_latido": 0, "ok": 0, "no_hecho": 0, "fallos": 0, "_dur": [], "_resp": []})
        r["esperadas"] += 1
        l = latidos.get(f"{t}-{fecha:%Y%m%d}")
        if not l:
            r["fallos"] += 1
            continue
        r["con_latido"] += 1
        e = l.get("estado")
        if e == "ok":
            r["ok"] += 1
        elif e == "no_hecho":
            r["no_hecho"] += 1
        else:
            r["fallos"] += 1
        if duracion_min(l) is not None:
            r["_dur"].append(duracion_min(l))
        if l.get("contesto") is not None:
            r["_resp"].append(bool(l["contesto"]))
    for r in res.values():
        d, c = r.pop("_dur"), r.pop("_resp")
        r["duracion_media_min"] = round(sum(d) / len(d), 1) if d else None
        r["contesto_pct"] = round(100 * sum(c) / len(c)) if c else None
        r["fiabilidad_pct"] = round(100 * (r["ok"] + r["no_hecho"]) / r["esperadas"]) if r["esperadas"] else None
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("revisar"); r.add_argument("--latidos", required=True); r.add_argument("--ahora")
    s = sub.add_parser("semana"); s.add_argument("--desde", required=True); s.add_argument("--hasta", required=True)
    s.add_argument("--latidos", required=True)
    a = ap.parse_args(argv)
    lat = {k: d for k, (d, _) in core.leer_dump(a.latidos).items()}
    if a.cmd == "revisar":
        ahora = dt.datetime.fromisoformat(a.ahora) if a.ahora else dt.datetime.now(core.MAD)
        fallos, esperadas = revisar(ahora, lat)
        print(json.dumps({"fallos": fallos, "esperadas": esperadas}, ensure_ascii=False))
    else:
        print(json.dumps(semana(dt.date.fromisoformat(a.desde), dt.date.fromisoformat(a.hasta), lat), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
