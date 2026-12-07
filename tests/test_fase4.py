import json, os
from jarvis import evals, skills

ESC = evals.cargar()


def test_todas_las_skills_tienen_evals_o_motivo():
    con = {e["skill"] for e in ESC["escenarios"]}
    for n in skills.skills_repo():
        assert n in con or n in ESC["sin_evals"], f"{n} sin escenarios ni motivo en sin_evals"


def test_escenarios_bien_formados():
    ids = [e["id"] for e in ESC["escenarios"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 10
    for e in ESC["escenarios"]:
        assert e["skill"] in skills.skills_repo(), e["id"]
        for c in e["comprobaciones"]:
            evals.comprobar(c, {"tipo": None, "ops": [], "eventos": [], "mensaje": ""})   # no lanza ValueError


def _salida_kebab(kcal_items=(700, 300)):
    items = [{"op": "set", "path": f"comida_items/20261208-2130-cena-{i+1}",
              "data": {"comida_id": "20261208-2130-cena", "kcal": k, "prot": 20, "carb": 50, "grasa": 20}} for i, k in enumerate(kcal_items)]
    return {"escenario": "fl-kebab", "tipo": "registro",
            "ops": [{"op": "set", "path": "comidas/20261208-2130-cena", "data": {"tipo": "cena", "fecha": "2026-12-08", "kcal": 1000,
                                                                                 "prot": 40, "carb": 100, "grasa": 40}}] + items,
            "mensaje": "🍽️ Cena · 21:30\n• kebab — ~350 g\n• patatas — ~150 g\nTotal: 1000 kcal · P 40 g · C 100 g · G 40 g\n✔ Guardado. Corrígeme si algo no cuadra."}


def test_corrige_bien_y_mal():
    esc = [e for e in ESC["escenarios"] if e["id"] == "fl-kebab"]
    assert evals.corregir(esc, {"fl-kebab": _salida_kebab()})["aprobados"] == 1
    r = evals.corregir(esc, {"fl-kebab": _salida_kebab((700, 200))})
    assert r["aprobados"] == 0 and "suma de items" in r["fallos"]["fl-kebab"][0]
    assert evals.corregir(esc, {})["fallos"]["fl-kebab"] == ["sin salida"]


def test_lint_y_base():
    fallos, deuda = skills.lint()
    assert not [f for f in fallos if " sube de " in f]
    assert set(deuda) == set(skills.skills_repo())


def test_lint_detecta(tmp_path):
    d = tmp_path / "jarvis-x"; d.mkdir()
    (d / "SKILL.md").write_text('---\nname: "jarvis-x"\ndescription: "Hace cosas."\n---\nSlug 00000000-0000-4000-8000-000000000000, cama ≤ 00:15\n')
    fallos, deuda = skills.lint(str(tmp_path), str(tmp_path / "base.json"))
    assert any("cuándo NO" in f for f in fallos) and any("ids_pegados sube" in f for f in fallos)
    assert deuda["jarvis-x"] == {"ids_pegados": 1, "umbrales_pegados": 1}


def test_sync_detecta_tarjeta_sin_guardar(tmp_path):
    repo, inst = tmp_path / "repo", tmp_path / "inst"
    for base, txt in ((repo, "cuerpo nuevo"), (inst, "cuerpo viejo")):
        (base / "jarvis-x").mkdir(parents=True)
        (base / "jarvis-x" / "SKILL.md").write_text(f'---\nname: jarvis-x\ndescription: "No usar para nada."\n---\n{txt}\n')
    assert "no coincide" in skills.sync([str(inst)], str(repo))[0]
    (inst / "jarvis-x" / "SKILL.md").write_text('---\nname: "jarvis-x"\ndescription: "No usar para nada."\n---\ncuerpo nuevo   \n')
    assert skills.sync([str(inst)], str(repo)) == []
