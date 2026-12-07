"""Agenda de pendientes por urgencia (decisión del usuario del 07/12: "pónmelos en el calendario sin avisar cuando veas huecos").

  python -m jarvis.agenda --hoy 2026-12-08 --pendientes /tmp/bk/pendientes.txt --eventos /tmp/bk/eventos.json [--max 5]

--eventos: la salida de list_events (Google Calendar) de mañana a +14 días, tal cual (o el JSON que guarda el harness).
Imprime {"propuestas": [{pendiente, titulo, inicio, fin, color_rama}], "sin_hueco": [...]} — la sesión crea los eventos
con jarvis-calendario y guarda evento_id. Reglas: orden = vencidos → fecha límite más cercana → prioridad; huecos de 30 min
entre 10:00 y 20:00 (llamadas y trámites: L–V 10:00–14:00 o 16:00–19:00), 15 min de margen con cualquier evento que ocupe,
nunca encima de otro pendiente ya propuesto.
"""
import argparse, datetime as dt, json, re
from jarvis import core

PRIO = {"alta": 0, "media": 1, "baja": 2}
TRAMITE = re.compile(r"llam|cita|pedir|reserv|tr[aá]mite|renovar|grúa|grua|seguro|banco", re.I)
LIBRES = re.compile(r"^Rutina: (Arranque|Aprender Claude|Cena|Cierre)", re.I)  # bloques orientativos: no impiden agendar


def leer_eventos(path):
    raw = json.loads(core._texto(open(path, encoding="utf-8").read())) if path else {"events": []}
    evs = raw.get("events", raw) if isinstance(raw, dict) else raw
    ocup = []
    for e in evs:
        s, f = e.get("start", {}), e.get("end", {})
        if "dateTime" not in s or e.get("status") == "cancelled" or LIBRES.match(e.get("summary", "")):
            continue
        ocup.append((dt.datetime.fromisoformat(s["dateTime"]).astimezone(core.MAD), dt.datetime.fromisoformat(f["dateTime"]).astimezone(core.MAD)))
    return ocup


def ventanas(dia, tramite):
    if tramite:
        if dia.weekday() >= 5:
            return []
        return [(10, 14), (16, 19)]
    return [(10, 20)]


def proponer(hoy, pendientes, ocupado, maximo=5, dur=30, margen=15):
    lista = [d for d, _ in pendientes.values() if d.get("estado") == "abierto" and not d.get("evento_id")]
    lista.sort(key=lambda d: (d.get("fecha_limite") or "9999", PRIO.get(d.get("prioridad"), 3)))
    ocupado = list(ocupado)
    propuestas, sin_hueco = [], []
    for p in lista[:maximo]:
        limite = dt.date.fromisoformat(p["fecha_limite"]) if p.get("fecha_limite") else hoy + dt.timedelta(days=7)
        fin_busqueda = max(limite, hoy + dt.timedelta(days=1))
        tramite = bool(TRAMITE.search(p.get("titulo", "") + " " + p.get("siguiente_paso", "")))
        hueco = None
        dia = hoy + dt.timedelta(days=1)
        while hueco is None and dia <= fin_busqueda + dt.timedelta(days=14):
            for h0, h1 in ventanas(dia, tramite):
                t = dt.datetime.combine(dia, dt.time(h0), core.MAD)
                while t + dt.timedelta(minutes=dur) <= dt.datetime.combine(dia, dt.time(h1), core.MAD):
                    f = t + dt.timedelta(minutes=dur)
                    if all(f + dt.timedelta(minutes=margen) <= a or t - dt.timedelta(minutes=margen) >= b for a, b in ocupado):
                        hueco = (t, f)
                        break
                    t += dt.timedelta(minutes=15)
                if hueco:
                    break
            dia += dt.timedelta(days=1)
        if hueco is None:
            sin_hueco.append(p["id"])
            continue
        ocupado.append(hueco)
        propuestas.append({"pendiente": p["id"], "titulo": f"Pendiente: {p['titulo']}", "inicio": hueco[0].isoformat(),
                           "fin": hueco[1].isoformat(), "rama": p.get("rama"), "tarde": hueco[0].date() > limite,
                           "descripcion": p.get("siguiente_paso", "")})
    return propuestas, sin_hueco


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy", required=True); ap.add_argument("--pendientes", required=True); ap.add_argument("--eventos")
    ap.add_argument("--max", type=int, default=5)
    a = ap.parse_args(argv)
    prop, sin = proponer(dt.date.fromisoformat(a.hoy), core.leer_dump(a.pendientes), leer_eventos(a.eventos), a.max)
    print(json.dumps({"propuestas": prop, "sin_hueco": sin}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
