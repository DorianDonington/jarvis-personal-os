import datetime as dt, json
from jarvis import rutinas, cargas, agenda, core

OBJ = {"hora_levantarse": "08:15", "hora_acostarse": "00:15", "caminar_casa_z2_min": 45}
HOY = dt.date(2026, 12, 9)


def T(i, hecha=None, prevista=True, fuente="chat", motivo=None):
    f = f"{i[:4]}-{i[4:6]}-{i[6:8]}"
    return (i, (dict(id=i, fecha=f, tarea_id=i[9:], prevista=prevista, hecha=hecha, motivo=motivo, fuente=fuente), 1))


def fila(day, score=80, sleep=7.5, wake="07:58", bed="23:40", z2=50):
    prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    return {"day": day, "sleep_score": str(score) if score is not None else None, "total_sleep_h": str(sleep),
            "wake_time": f"{day}T{wake}:00.000+01:00", "bedtime": f"{prev if bed >= '18' else day}T{bed}:00.000+01:00", "z2_min": str(z2)}


def test_autocompletado_y_cierre():
    tareas = dict([T("20261209-levantarse"), T("20261208-levantarse", True), T("20261208-cama-0000"),
                   T("20261208-caminar-casa"), T("20261208-claude"), T("20261209-claude"), T("20261208-comida-manana", prevista=False)])
    oura = {"2026-12-09": fila("2026-12-09", wake="08:40", bed="00:05"), "2026-12-08": fila("2026-12-08", wake="08:10", z2=30)}
    ops, fallos = rutinas.planificar(HOY, tareas, oura, OBJ, ts="X")
    r = {o["path"].split("/")[1]: o["data"] for o in ops}
    assert r["20261209-levantarse"]["hecha"] is False and "08:40" in r["20261209-levantarse"]["motivo"]
    assert r["20261208-cama-0000"]["hecha"] is True                        # 00:05 ≤ 00:15
    assert r["20261208-caminar-casa"]["hecha"] is False                    # 30 < 45
    assert r["20261208-claude"] == {"hecha": False, "motivo": "sin respuesta", "fuente": "sistema", "ts": "X"}
    assert "20261209-claude" not in r                                      # hoy no se cierra
    assert r["20261208-comida-manana"]["hecha"] is False                   # opcional también se cierra
    assert r["20261208-levantarse"]["fuente"] == "oura"                    # Oura manda sobre lo que dijo el usuario
    assert any("cierre de las 22:00" in f for f in fallos)


def test_noche_incompleta_espera_un_dia():
    tareas = dict([T("20261209-levantarse"), T("20261208-cama-0000")])
    oura = {"2026-12-09": fila("2026-12-09", score=None, sleep=1.2)}
    ops, _ = rutinas.planificar(HOY, tareas, oura, OBJ, ts="X")
    assert ops == []  # la noche de hoy puede estar a medio sincronizar: se espera a mañana
    ops, _ = rutinas.planificar(HOY + dt.timedelta(days=1), tareas, oura, OBJ, ts="X")
    assert {o["path"]: o["data"]["hecha"] for o in ops if "cama" in o["path"]} == {"tareas/20261208-cama-0000": False}


def test_pausa_medica_y_idempotencia():
    tareas = dict([T("20261208-caminar-casa"), T("20261209-levantarse")])
    oura = {"2026-12-09": fila("2026-12-09")}
    ops, _ = rutinas.planificar(HOY, tareas, oura, OBJ, bloqueo=lambda t, f: "tobillo" if t == "caminar-casa" else None, ts="X")
    assert {o["path"]: o["data"]["motivo"] for o in ops}["tareas/20261208-caminar-casa"].startswith("Pausa médica (tobillo)")
    hechas = {o["path"].split("/")[1]: ({**tareas[o["path"].split("/")[1]][0], **o["data"]}, 2) for o in ops}
    ops2, _ = rutinas.planificar(HOY, {**tareas, **hechas}, oura, OBJ, bloqueo=lambda t, f: "tobillo" if t == "caminar-casa" else None, ts="X")
    assert ops2 == []                                                     # segunda pasada: nada que cambiar


def test_falta_tareas_de_hoy():
    _, fallos = rutinas.planificar(HOY, {}, {}, OBJ)
    assert any("no creó las tareas" in f for f in fallos)


def test_oura_diff_y_siesta():
    filas = [{"day": "2026-12-08", "total_sleep_h": "7.5", "sleep_score": "80", "bedtime": "x"},
             {"day": "2026-12-09", "total_sleep_h": "1.0", "sleep_score": "40", "bedtime": "x"}]
    act = {"2026-12-08": ({"day": "2026-12-08", "total_sleep_h": 7.5, "sleep_score": 80, "bedtime": "x", "copiado": "z"}, 3),
           "2026-12-09": ({"day": "2026-12-09", "total_sleep_h": 7.0, "sleep_score": 75, "bedtime": "x"}, 2)}
    ops, _, fallos = cargas.plan_oura(filas, act, ahora="N")
    assert ops == [] and "siesta" in fallos[0]
    ops, dash, _ = cargas.plan_oura(filas[:1], {}, ahora="N", dash_actuales={})
    assert ops[0]["op"] == "set" and "ifVersion" not in ops[0] and dash[0]["path"] == "data/oura/dias/2026-12-08"


def test_bbva_y_reclasificar():
    reglas = {"1": {"patron": "bar ejemplo", "categoria": "restaurantes", "prioridad": 50},
              "2": {"patron": "^traspaso", "categoria": "traspaso", "prioridad": 100}}
    filas = [{"id": "a", "fecha": "2026-12-07", "fecha_valor": "2026-12-04", "cuenta": "X 0001", "importe": "-9.20", "moneda": "EUR",
              "concepto": "PAGO // BAR EJEMPLO MADRID", "contraparte": ""},
             {"id": "b", "fecha": "2026-12-07", "fecha_valor": "", "cuenta": "X 0001", "importe": "-5", "moneda": "EUR", "concepto": "C", "contraparte": "Nuevo"},
             {"id": "viejo", "fecha": "2026-10-01", "fecha_valor": "", "cuenta": "X", "importe": "1", "moneda": "EUR", "concepto": "C", "contraparte": ""}]
    act = {"b": ({"id": "b", "fecha": "2026-12-07", "fecha_valor": None, "mes": "2026-12", "cuenta": "X 0001", "importe": -5.0, "moneda": "EUR",
                  "concepto": "C", "contraparte": None, "fuente": "sync", "categoria": "ocio", "categoria_fuente": "manual"}, 4)}
    ops = cargas.plan_bbva(dt.date(2026, 12, 8), filas, act, reglas, ahora="N")
    assert ops[0]["data"]["categoria"] == "restaurantes" and ops[0]["op"] == "set"
    assert ops[1] == {"op": "update", "path": "movimientos/b", "ifVersion": 4, "data": {"contraparte": "Nuevo", "copiado": "N"}}
    assert len(ops) == 2                                                  # fuera de ventana no se toca
    todos = {"m": ({"concepto": "TRASPASO A", "contraparte": None, "categoria": "otros", "categoria_fuente": "regla", "es_traspaso": False}, 1),
             "k": ({"concepto": "x", "contraparte": None, "categoria": "ocio", "categoria_fuente": "manual"}, 1)}
    r = cargas.plan_reclasificar(todos, reglas)
    assert len(r) == 1 and r[0]["data"] == {"categoria": "traspaso", "categoria_fuente": "regla", "es_traspaso": True}


def test_agenda(tmp_path):
    ev = tmp_path / "ev.json"
    ev.write_text(json.dumps({"events": [
        {"summary": "Rehab", "start": {"dateTime": "2026-12-10T09:00:00+01:00"}, "end": {"dateTime": "2026-12-10T11:30:00+01:00"}},
        {"summary": "Rutina: Aprender Claude", "start": {"dateTime": "2026-12-10T10:00:00+01:00"}, "end": {"dateTime": "2026-12-10T17:30:00+01:00"}}]}))
    pend = {"a": ({"id": "a", "titulo": "Llamar a la grúa", "estado": "abierto", "evento_id": None, "fecha_limite": "2026-12-12", "prioridad": "alta", "siguiente_paso": ""}, 1),
            "b": ({"id": "b", "titulo": "Elegir carrera", "estado": "abierto", "evento_id": None, "fecha_limite": "2027-01-31", "prioridad": "media", "siguiente_paso": ""}, 1),
            "c": ({"id": "c", "titulo": "Ya puesto", "estado": "abierto", "evento_id": "e1", "fecha_limite": None, "prioridad": "alta", "siguiente_paso": ""}, 1)}
    prop, sin = agenda.proponer(dt.date(2026, 12, 9), pend, agenda.leer_eventos(str(ev)))
    assert [p["pendiente"] for p in prop] == ["a", "b"] and sin == []
    assert prop[0]["inicio"] == "2026-12-10T11:45:00+01:00"               # tras la rehab + 15 min de margen
    assert prop[1]["inicio"] == "2026-12-10T12:30:00+01:00"               # no pisa el pendiente anterior


def test_no_reevalua_dias_viejos_cerrados():
    tareas = dict([T("20261201-levantarse", True, fuente="oura", motivo="Oura: levantado 08:02"), T("20261209-levantarse")])
    oura = {"2026-12-01": fila("2026-12-01", score=None, sleep=0.5), "2026-12-09": fila("2026-12-09")}
    ops, _ = rutinas.planificar(HOY, tareas, oura, OBJ, ts="X")
    assert [o["path"] for o in ops] == ["tareas/20261209-levantarse"]


def test_sin_fila_oura_espera():
    hoy = dt.date(2026, 12, 8)
    tareas = dict([T("20261207-cama-0000"), T("20261208-levantarse")])
    ops, _ = rutinas.planificar(hoy, tareas, {}, rutinas.DEF)
    assert ops == []
    ops, _ = rutinas.planificar(dt.date(2026, 12, 11), tareas, {}, rutinas.DEF)
    assert {o["path"] for o in ops} == {"tareas/20261207-cama-0000", "tareas/20261208-levantarse"}
