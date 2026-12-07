import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import kpis


def _dump(d, nombre, filas):
    json.dump([{"id": f.get("id", str(i)), "data": f} for i, f in enumerate(filas)], open(os.path.join(d, nombre), "w"))


def test_semana_rango():
    a, b = kpis.semana_rango("2026-W49")
    assert (a.isoformat(), b.isoformat()) == ("2026-11-30", "2026-12-06")


def test_rutinas_y_comida_y_finanzas():
    d = tempfile.mkdtemp()
    tareas = [
        {"fecha": "2026-11-30", "tarea_id": "cafe", "prevista": True, "hecha": False, "motivo": "sin respuesta", "fuente": "chat"},
        {"fecha": "2026-12-01", "tarea_id": "cafe", "prevista": True, "hecha": False, "motivo": "dormí mal", "fuente": "chat"},
        {"fecha": "2026-12-01", "tarea_id": "claude", "prevista": True, "hecha": True, "motivo": None, "fuente": "chat"},
        {"fecha": "2026-12-02", "tarea_id": "claude", "prevista": True, "hecha": None, "motivo": None, "fuente": "chat"},
        {"fecha": "2026-12-02", "tarea_id": "comida-manana", "prevista": False, "hecha": True, "motivo": None, "fuente": "chat"},
    ]
    _dump(d, "tareas.json", tareas)
    _dump(d, "comidas.json", [{"fecha": "2026-12-05", "kcal": 700, "prot": 50} for _ in range(3)])
    _dump(d, "movimientos.json", [
        {"fecha_valor": "2026-12-01", "importe": -100, "categoria": "restaurantes"},
        {"fecha_valor": "2026-12-02", "importe": 30, "categoria": "restaurantes"},
        {"fecha_valor": "2026-12-01", "importe": -1178, "categoria": "traspaso", "es_traspaso": True},
        {"fecha_valor": "2026-12-01", "importe": 6.25, "categoria": "intereses"}])
    _dump(d, "restricciones.json", [{"zona": "tobillo", "desde": "2026-11-26", "hasta": "2026-12-07"}])
    _dump(d, "plan_sesiones.json", []); _dump(d, "sesiones.json", [])
    r = kpis.main(["--semana", "2026-W49", "--artefactos", d])
    ru = r["rutinas"]
    assert ru["cumplimiento"]["detalle"] == "1/4"              # opcional fuera, null = no hecha
    assert ru["dias_sin_cerrar"]["detalle"] == ["2026-12-02"]
    assert ru["dos_fallos_seguidos"]["detalle"] == ["cafe"]
    assert ru["checkins_contestados"]["valor"] == 1
    co = r["coach"]
    assert co["food_log"]["valor"] == 1 and co["dias_kcal_objetivo"]["valor"] == 1
    assert co["cumplimiento_plan"]["semaforo"] == kpis.PAUSA    # tobillo operado esa semana
    fi = r["finanzas"]
    assert fi["gasto_semana"]["valor"] == 70 and fi["ingresos_semana"]["valor"] == 6.25


def test_hora_media_cruza_medianoche():
    m = [kpis.min_desde_21("2026-12-01T23:30:00+01:00"), kpis.min_desde_21("2026-12-02T00:30:00+01:00")]
    assert kpis.hhmm_desde_21(sum(m) / 2) == "00:00"


def test_linea_metas():
    import datetime as dt
    p, g, f = kpis.interp_linea(dt.date(2026, 12, 20))
    assert (p, g, f) == (78.0, 20.0, 62.0)


def test_metas_y_pendientes():
    d = tempfile.mkdtemp()
    _dump(d, "metas.json", [{"id": "a", "area": "finanzas", "horizonte": "6m", "estado": "cumplida", "fecha_limite": "2027-06-30"},
                            {"id": "b", "area": "claude", "horizonte": "6m", "estado": "en_curso", "fecha_limite": "2027-06-30"},
                            {"id": "c", "area": "trabajo", "horizonte": "1m", "estado": "pendiente", "fecha_limite": "2026-12-20"}])
    _dump(d, "pendientes.json", [{"id": "x", "estado": "abierto", "fecha_limite": "2026-12-01"},
                                 {"id": "y", "estado": "abierto", "fecha_limite": "2026-12-10"},
                                 {"id": "z", "estado": "abierto", "fecha_limite": None},
                                 {"id": "w", "estado": "hecho", "fecha_limite": "2026-12-01"}])
    r = kpis.main(["--semana", "2026-W49", "--artefactos", d])
    assert r["metas"]["metas_6m"]["valor"] == 50
    assert r["metas"]["metas_proximas_14d"]["detalle"] == ["c (2026-12-20)"]
    p = r["pendientes"]
    assert p["pendientes_vencidos"]["detalle"] == ["x"] and p["pendientes_7d"]["detalle"] == ["y (2026-12-10)"]
    assert p["pendientes_sin_fecha"]["detalle"] == ["z"]


def test_aplicar_config_manda_sobre_constantes():
    import datetime as dt
    viejo_obj, viejo_hitos = dict(kpis.OBJ), list(kpis.HITOS)
    try:
        objetivos = [{"data": {"id": "k1", "kpi": "kcal_dia", "valor": 1900, "desde": "2026-11-01", "hasta": "2026-11-30"}},
                     {"data": {"id": "k2", "kpi": "kcal_dia", "valor": 2300, "desde": "2026-12-01", "hasta": None}},
                     {"data": {"id": "c1", "kpi": "hora_acostarse", "valor": "00:00", "desde": "2026-12-01", "hasta": None}}]
        metas = [{"data": {"fecha_limite": "2026-11-25", "peso_kg": 80, "grasa_pct": 22, "ffm_kg": 62}},
                 {"data": {"fecha_limite": "2027-06-30", "peso_kg": 74, "grasa_pct": 15, "ffm_kg": 63}},
                 {"data": {"fecha_limite": "2027-06-30", "hito": "sin números"}}]
        o = kpis.aplicar_config(objetivos, metas, dt.date(2026, 12, 13))
        assert kpis.OBJ["kcal"] == 2300 and kpis.OBJ["cama"] == "00:00"
        assert o["kcal"] == "k2" and o["hitos"] == "metas/" and len(kpis.HITOS) == 2
    finally:
        kpis.OBJ.clear(); kpis.OBJ.update(viejo_obj); kpis.HITOS = viejo_hitos


def test_north_star_media_y_pausa():
    res = {"rutinas": {"cumplimiento": kpis.kpi(80, "", kpis.AMBAR), "checkins_contestados": kpis.kpi(7, "", kpis.VERDE)},
           "coach": {"cumplimiento_plan": kpis.kpi(0, "", kpis.PAUSA), "food_log": kpis.kpi(7, "", kpis.VERDE)}}
    ns = kpis.north_star(res)
    assert ns["valor"] == round((80 + 100 + 100) / 3) and "plan" not in ns["detalle"]
    assert kpis.north_star({})["semaforo"] == kpis.SIN


def test_pausa_medica_fuera_del_denominador():
    from review import kpis
    assert kpis.pausa_medica({"motivo": "Pausa médica (tobillo): no cuenta como fallo"})
    assert not kpis.pausa_medica({"motivo": "sin respuesta"})


def test_salud_semana():
    import datetime as dt
    from review import kpis
    a, b = dt.date(2026, 12, 14), dt.date(2026, 12, 20)
    assert kpis.salud(None, a, b)["fiabilidad"]["valor"] is None
    filas = [{"id": f"dq-202612{d:02d}", "estado": "ok", "inicio": f"2026-12-{d:02d}T09:15:00+01:00",
              "fin": f"2026-12-{d:02d}T09:19:00+01:00"} for d in range(14, 21)]
    r = kpis.salud(filas, a, b)
    assert r["duracion_carga_min"]["valor"] == 4.0 and r["fiabilidad"]["detalle"]["dq"] == "7/7"
