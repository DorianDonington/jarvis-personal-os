"""KPIs de la revisión semanal de JARVIS (deterministas, sin razonar fila a fila).

Uso:
  python3 review/kpis.py --semana 2026-W49 --repo /tmp/jd --artefactos /tmp/art [--out kpis.json]

--artefactos: carpeta con exportaciones de los artefactos (db_list): cada archivo es una lista JSON
de documentos `{"id":..., "data": {...}}` o directamente de dicts de datos. Archivos que se usan
(si falta uno, sus KPIs salen como null con motivo):
  tareas.json (Routine Log) · comidas.json (Food Log) · plan_sesiones.json y sesiones.json (Gym Log)
  movimientos.json (Finance Log) · restricciones.json, objetivos.json y metas.json (Config) · pendientes.json (Decision Log)
--repo: clon de <usuario>/jarvis-data (data/oura/resumen_diario.csv, data/body/composicion.csv).
Salida: JSON con cada KPI {valor, objetivo, semaforo, detalle} + resumen markdown por stdout.
"""
import argparse, csv, datetime as dt, json, os, statistics as st
from zoneinfo import ZoneInfo
from collections import defaultdict
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # para importar jarvis/

MADRID = ZoneInfo("Europe/Madrid")
VERDE, AMBAR, ROJO, PAUSA, SIN = "🟢", "🟡", "🔴", "⏸", "—"

# Plan progresivo de composición (metas/ de Config)
HITOS = [("2026-11-25", 80.0, 22.0, 62.0), ("2026-12-20", 78.0, 20.0, 62.0),
         ("2027-01-31", 76.0, 18.0, 62.0), ("2027-03-31", 75.0, 16.0, 62.5), ("2027-06-30", 74.0, 15.0, 63.0)]
OBJ = {"kcal": 2100, "prot": 160, "carb": 220, "grasa": 65, "cama": "00:15", "levantarse": "08:15",
       "ffm_alarma": 60.0, "z2_semana": 150, "adherencia": 85.0}
# Los valores de arriba son solo el respaldo: mandan objetivos/ y metas/ de JARVIS · Config (aplicar_config).
KPI_OBJ = {"kcal_dia": "kcal", "prot_dia": "prot", "carb_dia": "carb", "grasa_dia": "grasa",
           "hora_acostarse": "cama", "hora_levantarse": "levantarse", "masa_libre_grasa_min": "ffm_alarma",
           "adherencia_semanal": "adherencia"}


def aplicar_config(objetivos, metas_filas, fecha):
    """Sobrescribe OBJ con los objetivos vigentes en `fecha` y HITOS con las metas de composición
    (filas de metas/ con peso_kg, grasa_pct y ffm_kg). Devuelve de dónde salió cada valor."""
    global HITOS
    f, origen = fecha.isoformat(), {}
    for o in objetivos or []:
        o = o.get("data", o)
        k = KPI_OBJ.get(o.get("kpi"))
        if k and (o.get("desde") or "") <= f and (o.get("hasta") is None or f <= o["hasta"]):
            OBJ[k] = o["valor"] if k in ("cama", "levantarse") else float(o["valor"])
            origen[k] = o.get("id")
    hitos = []
    for m in metas_filas or []:
        m = m.get("data", m)
        if all(num(m.get(c)) is not None for c in ("peso_kg", "grasa_pct", "ffm_kg")):
            hitos.append((m["fecha_limite"], num(m["peso_kg"]), num(m["grasa_pct"]), num(m["ffm_kg"])))
    if len(hitos) >= 2:
        HITOS = sorted(hitos)
        origen["hitos"] = "metas/"
    return origen


# ---------- utilidades ----------
def semana_rango(sem):
    y, w = sem.split("-W"); lunes = dt.date.fromisocalendar(int(y), int(w), 1)
    return lunes, lunes + dt.timedelta(days=6)


BACKUP = {"objetivos.json": "config/objetivos", "metas.json": "config/metas", "restricciones.json": "config/restricciones",
          "tareas.json": "routine_log/tareas", "plan_sesiones.json": "gym_log/plan_sesiones", "sesiones.json": "gym_log/sesiones",
          "comidas.json": "food_log/comidas", "pendientes.json": "decision_log/pendientes",
          "ejecuciones.json": "config/ejecuciones"}


def cargar(dirp, nombre, repo=None):
    """Lee un export de artefacto (<dir>/<nombre>). Si no está, cae al backup diario del repo
    (data/backup/<artefacto>/<coleccion>.jsonl), que es la copia que mantiene la carga de las 9:15."""
    p = os.path.join(dirp or "", nombre)
    if not dirp or not os.path.exists(p):
        b = os.path.join(repo or ".", "data", "backup", BACKUP.get(nombre, "_") + ".jsonl")
        if nombre in BACKUP and os.path.exists(b):
            return [json.loads(l)["data"] for l in open(b, encoding="utf-8") if l.strip()]
        return None
    raw = json.load(open(p))
    if isinstance(raw, dict):
        raw = raw.get("docs") or raw.get("documents") or list(raw.values())
    return [r["data"] if isinstance(r, dict) and "data" in r and isinstance(r["data"], dict) else r for r in raw]


def leer_csv(p):
    return list(csv.DictReader(open(p))) if os.path.exists(p) else None


def num(x):
    try:
        return None if x in (None, "") else float(x)
    except ValueError:
        return None


def min_desde_21(iso):
    """Minutos desde las 21:00 (para promediar horas que cruzan medianoche)."""
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    t = t.astimezone(MADRID) if t.tzinfo else t
    m = t.hour * 60 + t.minute - 21 * 60
    return m + 1440 if m < 0 else m


def hhmm_desde_21(m):
    m = round(m) + 21 * 60
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def hhmm_a_min21(s):
    h, m = map(int, s.split(":")); x = h * 60 + m - 21 * 60
    return x + 1440 if x < 0 else x


def semaforo(v, verde, ambar, mayor_mejor=True):
    if v is None:
        return SIN
    if mayor_mejor:
        return VERDE if v >= verde else AMBAR if v >= ambar else ROJO
    return VERDE if v <= verde else AMBAR if v <= ambar else ROJO


def kpi(valor, objetivo, sem, detalle=None):
    return {"valor": valor, "objetivo": objetivo, "semaforo": sem, "detalle": detalle}


def en(f, a, b):
    return f is not None and a.isoformat() <= f[:10] <= b.isoformat()


def interp_linea(fecha):
    f = fecha.isoformat()
    for (f0, p0, g0, m0), (f1, p1, g1, m1) in zip(HITOS, HITOS[1:]):
        if f0 <= f <= f1:
            d0, d1 = dt.date.fromisoformat(f0), dt.date.fromisoformat(f1)
            k = (fecha - d0).days / (d1 - d0).days
            return p0 + (p1 - p0) * k, g0 + (g1 - g0) * k, m0 + (m1 - m0) * k
    return None


# ---------- North Star ----------
def pausa_medica(t):
    """Tarea cerrada por una restricción médica: no cuenta ni a favor ni en contra."""
    return (t.get("motivo") or "").startswith("Pausa médica")


def north_star(res):
    """Adherencia semanal (decisión 20261207-09): media de lo que el usuario se ha comprometido a hacer.
    Componentes en %: rutinas, plan de entreno (fuera si hay pausa médica o no hay plan), Food Log (días con
    ≥ 3 comidas / 7) y check-ins contestados (/7). Manda sobre el resto de KPIs."""
    comp = {}
    r, c = res.get("rutinas", {}), res.get("coach", {})
    if (r.get("cumplimiento") or {}).get("valor") is not None:
        comp["rutinas"] = r["cumplimiento"]["valor"]
    cp = c.get("cumplimiento_plan") or {}
    if cp.get("valor") is not None and cp.get("semaforo") != PAUSA:
        comp["plan"] = cp["valor"]
    if (c.get("food_log") or {}).get("valor") is not None:
        comp["food_log"] = round(100 * c["food_log"]["valor"] / 7)
    if (r.get("checkins_contestados") or {}).get("valor") is not None:
        comp["checkins"] = round(100 * r["checkins_contestados"]["valor"] / 7)
    if not comp:
        return kpi(None, f"≥ {OBJ['adherencia']:.0f} %", SIN, "sin datos")
    v = round(st.mean(comp.values()))
    return kpi(v, f"≥ {OBJ['adherencia']:.0f} %", semaforo(v, OBJ["adherencia"], OBJ["adherencia"] - 15), comp)


# ---------- bloques ----------
def rutinas(tareas, oura, a, b):
    out = {}
    if tareas is None:
        out["cumplimiento"] = kpi(None, "≥ 85 %", SIN, "sin export de tareas")
    else:
        sem = [t for t in tareas if en(t.get("fecha"), a, b) and t.get("prevista") and not pausa_medica(t)]
        hechas = sum(1 for t in sem if t.get("hecha") is True)
        pct = round(100 * hechas / len(sem)) if sem else None
        out["cumplimiento"] = kpi(pct, "≥ 85 %", semaforo(pct, 85, 70), f"{hechas}/{len(sem)}")
        sin_cerrar = sorted({t["fecha"] for t in sem if t.get("hecha") is None and t["fecha"] < b.isoformat()})
        out["dias_sin_cerrar"] = kpi(len(sin_cerrar), 0, VERDE if not sin_cerrar else ROJO, sin_cerrar)
        # dos fallos seguidos (misma tarea, días consecutivos)
        por = defaultdict(dict)
        for t in tareas:
            if t.get("prevista") and t.get("fecha") and not pausa_medica(t):
                por[t["tarea_id"]][t["fecha"]] = t.get("hecha")
        dobles = []
        for tid, dias in por.items():
            for f, h in dias.items():
                if not en(f, a, b) or h is not False:
                    continue
                ayer = (dt.date.fromisoformat(f) - dt.timedelta(days=1)).isoformat()
                if dias.get(ayer) is False:
                    dobles.append(tid); break
        out["dos_fallos_seguidos"] = kpi(len(dobles), 0, VERDE if not dobles else AMBAR if len(dobles) == 1 else ROJO, sorted(dobles))
        # check-ins contestados: días con alguna respuesta del usuario (fuente chat y motivo distinto de "sin respuesta")
        resp = {t["fecha"] for t in sem if t.get("fuente") in ("chat", "portal") and t.get("hecha") is not None
                and (t.get("motivo") or "") not in ("sin respuesta",) and "dada por hecha" not in (t.get("motivo") or "").lower()}
        n = len(resp)
        out["checkins_contestados"] = kpi(n, "7/7", semaforo(n, 7, 5), sorted(resp))
    if oura is None:
        out["sueno"] = kpi(None, None, SIN, "sin resumen de Oura")
        return out
    dias = [r for r in oura if en(r["day"], a, b)]
    noches = [r for r in dias if r.get("bedtime") and r.get("wake_time") and (num(r.get("total_sleep_h")) or 0) >= 1
              and r.get("sleep_score") not in (None, "")]
    cama = [min_desde_21(r["bedtime"]) for r in noches]; lev = [min_desde_21(r["wake_time"]) for r in noches]
    obj_c, obj_l = hhmm_a_min21(OBJ["cama"]), hhmm_a_min21(OBJ["levantarse"])
    ok = sum(1 for c, l in zip(cama, lev) if c <= obj_c and l <= obj_l)
    out["noches_en_objetivo"] = kpi(ok, "≥ 5/7", semaforo(ok, 5, 4), f"{ok}/{len(noches)} noches con dato")
    if cama:
        mc, ml = st.mean(cama), st.mean(lev)
        out["hora_media_cama"] = kpi(hhmm_desde_21(mc), f"≤ {OBJ['cama']}", semaforo(mc, obj_c, obj_c + 30, False))
        out["hora_media_levantarse"] = kpi(hhmm_desde_21(ml), f"≤ {OBJ['levantarse']}", semaforo(ml, obj_l, obj_l + 30, False))
        h = st.mean(num(r["total_sleep_h"]) for r in noches)
        out["horas_sueno"] = kpi(round(h, 1), "≥ 7,5", semaforo(h, 7.5, 6.5))
        ss = st.mean(num(r["sleep_score"]) for r in noches)
        out["sleep_score"] = kpi(round(ss), "≥ 80", semaforo(ss, 80, 70))
    rd = [num(r.get("readiness_score")) for r in dias if num(r.get("readiness_score")) is not None]
    if rd:
        out["readiness"] = kpi(round(st.mean(rd)), "≥ 80", semaforo(st.mean(rd), 80, 70))
    pasos = [num(r.get("steps")) for r in dias if num(r.get("steps")) is not None]
    if pasos:
        out["pasos_dia"] = kpi(round(st.mean(pasos)), "≥ 8.000", semaforo(st.mean(pasos), 8000, 5000))
    sed = [num(r.get("sedentary_h")) for r in dias if num(r.get("sedentary_h")) is not None]
    if sed:
        out["horas_sentado"] = kpi(round(st.mean(sed), 1), "referencia", SIN)
    return out


def coach(plan, sesiones, oura, body, comidas, restricciones, a, b):
    out = {}
    # pausa = restricción que prohíbe entrenar (no el hombro, que solo limita ejercicios) solapada con la semana
    pausa = [r for r in (restricciones or []) if r.get("zona") != "hombro" and r.get("desde", "9999") <= b.isoformat()
             and (r.get("hasta") is None or r["hasta"] > a.isoformat())]
    if plan is None or sesiones is None:
        out["cumplimiento_plan"] = kpi(None, "100 %", SIN, "sin export del Gym Log")
    else:
        ps = [p for p in plan if en(p.get("fecha"), a, b)]
        hechas = {s.get("plan_id") or s.get("fecha") for s in sesiones if en(s.get("fecha"), a, b) and s.get("estado") == "hecha"}
        n = sum(1 for p in ps if p["id"] in hechas or p["fecha"] in hechas)
        if not ps:
            sem = PAUSA if pausa else ROJO
            out["cumplimiento_plan"] = kpi(None, "100 %", sem, "sin plan esta semana" + (" (restricción médica)" if pausa else ""))
        else:
            pct = round(100 * n / len(ps))
            out["cumplimiento_plan"] = kpi(pct, "100 %", PAUSA if pausa else semaforo(pct, 100, 80), f"{n}/{len(ps)}")
    if oura:
        z2 = sum(num(r.get("z2_min")) or 0 for r in oura if en(r["day"], a, b))
        out["minutos_z2"] = kpi(int(z2), f"≥ {OBJ['z2_semana']}", semaforo(z2, OBJ["z2_semana"], OBJ["z2_semana"] * 0.6))
    if body:
        filas = sorted((r for r in body if r.get("fecha")), key=lambda r: (r["fecha"], r.get("hora", "")))
        sem_f = [r for r in filas if en(r["fecha"], a, b)]
        prev = [r for r in filas if r["fecha"] < a.isoformat()]
        ult = sem_f[-1] if sem_f else None
        if ult:
            peso, grasa, ffm = num(ult["peso_kg"]), num(ult["grasa_pct"]), num(ult["masa_libre_grasa_kg"])
            linea = interp_linea(dt.date.fromisoformat(ult["fecha"]))
            d = None if not prev else round(peso - num(prev[-1]["peso_kg"]), 2)
            out["peso"] = kpi(peso, f"línea {linea[0]:.1f}" if linea else None,
                              (VERDE if peso <= linea[0] + 0.3 else AMBAR if peso <= linea[0] + 0.8 else ROJO) if linea else SIN,
                              {"fecha": ult["fecha"], "delta_vs_anterior": d})
            if linea:
                out["grasa_pct"] = kpi(grasa, f"línea {linea[1]:.1f}", VERDE if grasa <= linea[1] + 0.3 else AMBAR if grasa <= linea[1] + 1 else ROJO)
                out["masa_libre_grasa"] = kpi(ffm, f"≥ {linea[2]:.1f}", VERDE if ffm >= linea[2] else AMBAR if ffm >= linea[2] - 0.5 else ROJO)
            bajo = [num(r["masa_libre_grasa_kg"]) < OBJ["ffm_alarma"] for r in filas[-2:]]
            out["alarma_musculo"] = kpi(all(bajo) and len(bajo) == 2, f"FFM ≥ {OBJ['ffm_alarma']}", ROJO if all(bajo) and len(bajo) == 2 else VERDE)
        else:
            out["peso"] = kpi(None, None, SIN, "sin pesada esta semana (medición en vivo no hecha)")
    if comidas is None:
        out["food_log"] = kpi(None, "≥ 6/7", SIN, "sin export de comidas")
    else:
        dia = defaultdict(lambda: {"n": 0, "kcal": 0, "prot": 0, "carb": 0, "grasa": 0})
        for c in comidas:
            if en(c.get("fecha"), a, b):
                d = dia[c["fecha"]]; d["n"] += 1
                for k in ("kcal", "prot", "carb", "grasa"):
                    d[k] += c.get(k) or 0
        reg = {f: d for f, d in dia.items() if d["n"] >= 3}
        out["food_log"] = kpi(len(reg), "≥ 6/7 (≥ 3 comidas/día)", semaforo(len(reg), 6, 4), {f: d["n"] for f, d in sorted(dia.items())})
        enobj = sum(1 for d in reg.values() if abs(d["kcal"] - OBJ["kcal"]) <= 0.1 * OBJ["kcal"])
        out["dias_kcal_objetivo"] = kpi(enobj, "≥ 6/7", semaforo(enobj, 6, 4))
        if reg:
            p = st.mean(d["prot"] for d in reg.values())
            out["proteina_media"] = kpi(round(p), f"≥ {round(OBJ['prot'] * 0.9)}", semaforo(p, OBJ["prot"] * 0.9, OBJ["prot"] * 0.8))
            out["kcal_media"] = kpi(round(st.mean(d["kcal"] for d in reg.values())), OBJ["kcal"], SIN)
    return out


GASTO_EXCL = {"traspaso", "intereses", "nomina", "otros_ingresos", "moto"}


def finanzas(movs, a, b):
    if movs is None:
        return {"gasto_semana": kpi(None, None, SIN, "sin export de movimientos")}
    cat = defaultdict(float); ingresos = 0.0
    for m in movs:
        f = m.get("fecha_valor") or m.get("fecha")
        if not en(f, a, b) or m.get("es_traspaso"):
            continue
        c, imp = m.get("categoria") or "otros", float(m.get("importe") or 0)
        if c in GASTO_EXCL:
            ingresos += imp if imp > 0 else 0
            continue
        cat[c] += -imp  # devoluciones (positivas) restan gasto en su categoría
    total = round(sum(cat.values()), 2)
    return {"gasto_semana": kpi(total, None, SIN, {k: round(v, 2) for k, v in sorted(cat.items(), key=lambda x: -x[1])}),
            "ingresos_semana": kpi(round(ingresos, 2), None, SIN)}


def metas(filas, hoy):
    """% de metas a 6 meses cumplidas (condición de la recompensa: ≥ 80 %) y avance por área."""
    if filas is None:
        return {"metas_6m": kpi(None, "≥ 80 % el 30/06", SIN, "sin export de metas")}
    m6 = [m for m in filas if m.get("horizonte") == "6m"]
    ok = sum(1 for m in m6 if m.get("estado") == "cumplida")
    pct = round(100 * ok / len(m6)) if m6 else None
    area = defaultdict(lambda: [0, 0])
    for m in m6:
        area[m["area"]][1] += 1; area[m["area"]][0] += m.get("estado") == "cumplida"
    out = {"metas_6m": kpi(pct, "≥ 80 % el 30/06", semaforo(pct, 80, 50), {a: f"{c}/{t}" for a, (c, t) in sorted(area.items())})}
    cerca = [f"{m['id']} ({m['fecha_limite']})" for m in filas if m.get("estado") not in ("cumplida", "fallida")
             and m.get("fecha_limite") and m["fecha_limite"] <= (hoy + dt.timedelta(days=14)).isoformat()]
    out["metas_proximas_14d"] = kpi(len(cerca), None, AMBAR if cerca else VERDE, cerca)
    return out


def pendientes(filas, hoy):
    if filas is None:
        return {"pendientes_abiertos": kpi(None, None, SIN, "sin export de pendientes")}
    ab = [p for p in filas if p.get("estado") == "abierto"]
    venc = [p["id"] for p in ab if p.get("fecha_limite") and p["fecha_limite"] < hoy.isoformat()]
    prox = [f"{p['id']} ({p['fecha_limite']})" for p in sorted(ab, key=lambda p: p.get("fecha_limite") or "9999")
            if p.get("fecha_limite") and hoy.isoformat() <= p["fecha_limite"] <= (hoy + dt.timedelta(days=7)).isoformat()]
    sin_fecha = [p["id"] for p in ab if not p.get("fecha_limite")]
    return {"pendientes_abiertos": kpi(len(ab), None, SIN),
            "pendientes_vencidos": kpi(len(venc), 0, VERDE if not venc else ROJO, venc),
            "pendientes_7d": kpi(len(prox), None, AMBAR if prox else VERDE, prox),
            "pendientes_sin_fecha": kpi(len(sin_fecha), 0, VERDE if not sin_fecha else AMBAR, sin_fecha)}


def salud(filas, a, b):
    """Fase 3: fiabilidad de las tareas programadas según sus latidos (jarvis/salud.py)."""
    if filas is None:
        return {"fiabilidad": kpi(None, "100 %", SIN, "sin latidos (ejecuciones/ de Config)")}
    from jarvis import salud as sl
    por = sl.semana(a, b, {f["id"]: f for f in filas if f.get("id")})
    esp = sum(r["esperadas"] for r in por.values())
    ok = sum(r["ok"] + r["no_hecho"] for r in por.values())
    pct = round(100 * ok / esp) if esp else None
    out = {"fiabilidad": kpi(pct, "100 %", semaforo(pct, 100, 90), {t: f"{r['ok'] + r['no_hecho']}/{r['esperadas']}" for t, r in por.items()})}
    dq = por.get("dq", {}).get("duracion_media_min")
    out["duracion_carga_min"] = kpi(dq, "≤ 5", SIN if dq is None else semaforo(dq, 5, 10, mayor_mejor=False))
    resp = {t: por[t]["contesto_pct"] for t in ("manana", "noche", "revision") if t in por}
    return {**out, "contesto_pct": kpi(resp.get("noche"), "≥ 85 %", SIN if resp.get("noche") is None
                                          else semaforo(resp["noche"], 85, 70), resp)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--semana", required=True); ap.add_argument("--repo"); ap.add_argument("--artefactos")
    ap.add_argument("--out")
    ar = ap.parse_args(argv)
    a, b = semana_rango(ar.semana)
    oura = leer_csv(os.path.join(ar.repo, "data/oura/resumen_diario.csv")) if ar.repo else None
    body = leer_csv(os.path.join(ar.repo, "data/body/composicion.csv")) if ar.repo else None
    L = lambda n: cargar(ar.artefactos, n, ar.repo)
    origen = aplicar_config(L("objetivos.json"), L("metas.json"), b)
    res = {"semana": ar.semana, "desde": a.isoformat(), "hasta": b.isoformat(),
           "dias_al_hito": (dt.date(2027, 5, 17) - b).days,
           "objetivos_desde_config": origen,
           "rutinas": rutinas(L("tareas.json"), oura, a, b),
           "coach": coach(L("plan_sesiones.json"), L("sesiones.json"), oura, body, L("comidas.json"), L("restricciones.json"), a, b),
           "finanzas": finanzas(L("movimientos.json"), a, b),
           "metas": metas(L("metas.json"), b),
           "pendientes": pendientes(L("pendientes.json"), b),
           "salud": salud(L("ejecuciones.json"), a, b)}
    res["north_star"] = {"adherencia_semanal": north_star(res)}
    if ar.out:
        json.dump(res, open(ar.out, "w"), ensure_ascii=False, indent=1)
    for bloque in ("north_star", "rutinas", "coach", "finanzas", "metas", "pendientes", "salud"):
        print(f"\n## {bloque}")
        for k, v in res[bloque].items():
            print(f"{v['semaforo']} {k}: {v['valor']} (obj {v['objetivo']}){'' if v['detalle'] in (None, [], {}) else ' · ' + json.dumps(v['detalle'], ensure_ascii=False)}")
    return res


if __name__ == "__main__":
    main()
