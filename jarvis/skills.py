"""Skills de JARVIS bajo control de versiones (fase 4, hallazgo H6 de la auditoría).

`skills/<nombre>/SKILL.md` del repo es la FUENTE. Lo instalado en Claude es una copia que solo cambia cuando el usuario
guarda la tarjeta de propose_skills. Dos comprobaciones:

  python -m jarvis.skills lint                     → reglas duras (fallan siempre) + trinquete de deuda (no puede crecer)
  python -m jarvis.skills lint --fijar-base        → reescribe skills/lint_base.json (solo cuando la deuda BAJA)
  python -m jarvis.skills sync [--instaladas DIR]  → compara lo instalado con el repo (la usa la carga de las 9:15)

Reglas duras: frontmatter con name = carpeta y description; description ≤ 1024 caracteres, sin < >, y con "cuándo NO"
("No usar…"), salvo `jarvis` (el orquestador, que se usa por defecto); sección "Errores corregidos" ≤ 10 líneas.
Trinquete (deuda heredada, se congela y solo puede bajar): slugs/ids pegados (deben leerse de registro/ de Config) y
umbrales pegados "≥ n" / "≤ n" (deben leerse de objetivos/).
"""
import argparse, glob, hashlib, json, os, re, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(REPO, "skills")
BASE = os.path.join(DIR, "lint_base.json")
SIN_CUANDO_NO = {"jarvis"}
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
CAL_ID = re.compile(r"\b[a-z0-9]{26}\b")            # ids de eventos/series de Google Calendar
UMBRAL = re.compile(r"[≥≤]\s*\d")
CUANDO_NO = re.compile(r"\bno usar\b|\bno para\b|cuándo no", re.I)


def partir(texto):
    """(frontmatter dict, cuerpo). Frontmatter simple: claves `k: "v"` o `k: v`."""
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", texto, re.S)
    if not m:
        return {}, texto
    fm = {}
    for linea in m.group(1).splitlines():
        if ":" in linea:
            k, v = linea.split(":", 1)
            fm[k.strip()] = v.strip().strip('"')
    return fm, m.group(2)


def leer(ruta):
    return open(ruta, encoding="utf-8").read()


def metricas(cuerpo):
    return {"ids_pegados": len(set(UUID.findall(cuerpo)) | set(CAL_ID.findall(cuerpo))),
            "umbrales_pegados": len(UMBRAL.findall(cuerpo))}


def errores_duros(nombre, texto):
    fm, cuerpo = partir(texto)
    e = []
    if fm.get("name") != nombre:
        e.append(f"name del frontmatter ({fm.get('name')}) ≠ carpeta ({nombre})")
    d = fm.get("description", "")
    if not d:
        e.append("sin description")
    if len(d) > 1024:
        e.append(f"description de {len(d)} caracteres (máx. 1024)")
    if "<" in d or ">" in d:
        e.append("description con < o >")
    if nombre not in SIN_CUANDO_NO and not CUANDO_NO.search(d):
        e.append("description sin 'cuándo NO' (p. ej. 'No usar para …')")
    sec = re.search(r"^## Errores corregidos.*?$(.*?)(?=^## |\Z)", cuerpo, re.S | re.M)
    if sec:
        n = sum(1 for l in sec.group(1).splitlines() if l.strip().startswith("- "))
        if n > 10:
            e.append(f"'Errores corregidos' con {n} líneas (máx. 10): consolídalas en el cuerpo")
    return e


def skills_repo(dirp=DIR):
    return {os.path.basename(os.path.dirname(p)): p for p in sorted(glob.glob(os.path.join(dirp, "*", "SKILL.md")))}


def lint(dirp=DIR, base_path=BASE):
    base = json.load(open(base_path)) if os.path.exists(base_path) else {}
    fallos, deuda = [], {}
    for nombre, p in skills_repo(dirp).items():
        texto = leer(p)
        fallos += [f"{nombre}: {e}" for e in errores_duros(nombre, texto)]
        m = metricas(partir(texto)[1])
        deuda[nombre] = m
        b = base.get(nombre, {"ids_pegados": 0, "umbrales_pegados": 0})
        for k, v in m.items():
            if v > b.get(k, 0):
                fallos.append(f"{nombre}: {k} sube de {b.get(k, 0)} a {v} (léelos de Config, no los pegues)")
    return fallos, deuda


def huella(texto):
    """Huella del contenido, ignorando comillas del frontmatter y espacios finales (el instalador los reescribe)."""
    fm, cuerpo = partir(texto)
    norm = json.dumps({"name": fm.get("name"), "description": fm.get("description")}, ensure_ascii=False) + "\n" + \
        "\n".join(l.rstrip() for l in cuerpo.strip().splitlines())
    return hashlib.sha256(norm.encode()).hexdigest()[:12]


def instaladas_por_defecto():
    return sorted(glob.glob(os.path.expanduser("~/.claude/skills/synced/*/")))


def sync(instaladas_dirs, dirp=DIR):
    """Fallos: skill del repo no instalada, o instalada distinta del repo (tarjeta sin guardar o cambio hecho fuera
    del repo), o skill jarvis* instalada que no está en el repo."""
    repo = skills_repo(dirp)
    if not instaladas_dirs:
        return []   # esta sesión no ve las skills instaladas: no se puede comprobar
    inst = {}
    for d in instaladas_dirs:
        for p in glob.glob(os.path.join(d, "jarvis*", "SKILL.md")):
            inst[os.path.basename(os.path.dirname(p))] = p
    fallos = []
    for n, p in repo.items():
        if n not in inst:
            fallos.append(f"Skill {n}: está en el repo pero no instalada (¿tarjeta sin guardar?)")
        elif huella(leer(p)) != huella(leer(inst[n])):
            fallos.append(f"Skill {n}: la instalada no coincide con el repo (¿tarjeta sin guardar o cambio hecho fuera del repo?)")
    fallos += [f"Skill {n}: instalada pero no está en el repo skills/" for n in inst if n not in repo]
    return fallos


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("lint"); l.add_argument("--fijar-base", action="store_true")
    s = sub.add_parser("sync"); s.add_argument("--instaladas", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "lint":
        fallos, deuda = lint()
        if a.fijar_base:
            viejo = json.load(open(BASE)) if os.path.exists(BASE) else {}
            sube = [n for n, m in deuda.items() if any(v > viejo.get(n, {}).get(k, v) for k, v in m.items())]
            if sube and viejo:
                sys.exit(f"no se fija una base que sube la deuda: {sube}")
            json.dump(deuda, open(BASE, "w"), ensure_ascii=False, indent=1, sort_keys=True)
            fallos = [f for f in fallos if " sube de " not in f]
        tot = {k: sum(m[k] for m in deuda.values()) for k in ("ids_pegados", "umbrales_pegados")}
        print(json.dumps({"fallos": fallos, "deuda_total": tot}, ensure_ascii=False, indent=1))
        sys.exit(1 if fallos else 0)
    fallos = sync(a.instaladas or instaladas_por_defecto())
    print(json.dumps({"fallos": fallos}, ensure_ascii=False))


if __name__ == "__main__":
    main()
