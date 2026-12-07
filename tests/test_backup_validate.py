import json
from jarvis import backup, validate

SALIDA = """{"notice":"x","count":2}<untrusted-document-ab>
{"data":{"id":"20261207-levantarse","fecha":"2026-12-07"},"id":"20261207-levantarse","updatedAt":"z","version":1}
{"data":{"id":"20261207-cama-0000","fecha":"2026-12-07"},"id":"20261207-cama-0000","updatedAt":"z","version":2}
</untrusted-document-ab>IMPORTANT: ..."""


def test_parsear_texto_y_json_del_harness():
    assert set(backup.parsear(SALIDA)) == {"20261207-levantarse", "20261207-cama-0000"}
    envuelto = json.dumps([{"type": "text", "text": SALIDA}])
    assert len(backup.parsear(envuelto)) == 2


def test_ingest_incremental_y_completo(tmp_path):
    r = backup.ingest("routine_log", "tareas", SALIDA, raiz=tmp_path)
    assert r["total"] == 2 and r["cambiados"] == 2
    uno = SALIDA.replace('{"data":{"id":"20261207-cama-0000","fecha":"2026-12-07"},"id":"20261207-cama-0000","updatedAt":"z","version":2}', "")
    assert backup.ingest("routine_log", "tareas", uno, raiz=tmp_path)["total"] == 2          # upsert no borra
    r = backup.ingest("routine_log", "tareas", uno, completo=True, raiz=tmp_path)
    assert r["total"] == 1 and r["borrados"] == 1


def test_tipos():
    assert validate.ok_tipo(None, "num?") and not validate.ok_tipo(None, "num")
    assert not validate.ok_tipo(True, "int") and validate.ok_tipo(3, "num")
    assert validate.ok_tipo("2026-12-07T20:15:00+01:00", "ts") and validate.ok_tipo("2026-11-25T09:46:03.781305Z", "ts")
    assert not validate.ok_tipo("2026-12-07 20:15", "ts")
    assert validate.ok_tipo(None, [True, False, None]) and not validate.ok_tipo("si", [True, False])


def test_validar(tmp_path):
    sch = {"x/y": {"id": "^\\d{8}$", "campos": {"id": "str", "fecha": "date", "n": "int"}}}
    sp = tmp_path / "s.json"; sp.write_text(json.dumps(sch))
    raiz = tmp_path / "b"
    backup.escribir(str(raiz / "x" / "y.jsonl"), {"20261207": {"id": "20261207", "fecha": "2026-12-07", "n": 1, "otro": 1},
                                                   "malo": {"id": "otro", "fecha": "7/12", "n": "1"}})
    inf = validate.validar(str(raiz), str(sp))["x/y"]
    assert inf["validos"] == 1 and inf["pct"] == 50.0 and inf["extras"] == ["otro"]
    assert any("falta" not in e for e in inf["ejemplos"]["malo"])


def test_opcionales(tmp_path):
    sch = {"x/y": {"id": "^a$", "opcional": ["peso"], "campos": {"id": "str", "peso": "num?"}}}
    sp = tmp_path / "s.json"; sp.write_text(json.dumps(sch))
    backup.escribir(str(tmp_path / "b" / "x" / "y.jsonl"), {"a": {"id": "a"}})
    assert validate.validar(str(tmp_path / "b"), str(sp))["x/y"]["pct"] == 100.0


def test_aplicar_ops(tmp_path):
    backup.escribir(str(tmp_path / "r" / "tareas.jsonl"), {"a": {"id": "a", "hecha": None, "x": 1}, "b": {"id": "b"}})
    backup.aplicar("r", [{"op": "update", "path": "tareas/a", "ifVersion": 1, "data": {"hecha": True}},
                         {"op": "set", "path": "tareas/c", "data": {"id": "c"}}, {"op": "delete", "path": "tareas/b", "ifVersion": 1}], raiz=tmp_path)
    assert backup.leer(str(tmp_path / "r" / "tareas.jsonl")) == {"a": {"id": "a", "hecha": True, "x": 1}, "c": {"id": "c"}}
