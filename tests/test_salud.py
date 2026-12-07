import datetime as dt
from jarvis import salud, core

salud.INICIO = dt.date(2026, 11, 1)

AHORA = dt.datetime(2026, 12, 7, 9, 20, tzinfo=core.MAD)   # lunes


def L(t, f, estado="ok", **kw):
    return {f"{t}-{f}": {"id": f"{t}-{f}", "tarea": t, "estado": estado, **kw}}


def test_ventana_desde_la_carga_anterior():
    _, esp = salud.revisar(AHORA, {})
    # domingo 06/12: dq (09:15), radar, revision (16:50), noche; lunes 07/12: manana. El dq de hoy no se juzga.
    assert esp == ["dq-20261206", "radar-20261206", "revision-20261206", "noche-20261206", "manana-20261207"]


def test_sin_latido_cortada_y_fallo():
    lat = {**L("dq", "20261206"), **L("radar", "20261206"), **L("revision", "20261206", "no_hecho"),
           **L("noche", "20261206", "en_curso"), **L("manana", "20261207", "fallo", errores=["no pude crear las tareas"])}
    fallos, _ = salud.revisar(AHORA, lat)
    assert len(fallos) == 2
    assert "22:00 del 06/12 empezó pero no terminó" in fallos[0]
    assert "no pude crear las tareas" in fallos[1]
    fallos, _ = salud.revisar(AHORA, {k: v for k, v in lat.items() if not k.startswith("noche")})
    assert any("no dejó latido" in f for f in fallos)


def test_en_curso_dentro_de_gracia_no_es_fallo():
    lat = {**L("dq", "20261206"), **L("radar", "20261206"), **L("revision", "20261206"), **L("noche", "20261206"),
           **L("manana", "20261207", "en_curso")}
    assert salud.revisar(AHORA, lat)[0] == []


def test_semana():
    lat = {**L("noche", "20261201", inicio="2026-12-01T22:00:00+01:00", fin="2026-12-01T22:30:00+01:00", contesto=True),
           **L("noche", "20261202", "no_hecho", contesto=False)}
    r = salud.semana(dt.date(2026, 12, 1), dt.date(2026, 12, 7), lat)["noche"]
    assert (r["esperadas"], r["ok"], r["no_hecho"], r["fallos"], r["duracion_media_min"], r["contesto_pct"]) == (7, 1, 1, 5, 30.0, 50)
    assert salud.semana(dt.date(2026, 12, 1), dt.date(2026, 12, 7), {})["revision"]["esperadas"] == 1


def test_antes_del_inicio_no_se_juzga(monkeypatch):
    monkeypatch.setattr(salud, "INICIO", dt.date(2026, 12, 8))
    fallos, esp = salud.revisar(dt.datetime(2026, 12, 8, 9, 20, tzinfo=core.MAD), {})
    assert esp == ["manana-20261208"] and len(fallos) == 1
