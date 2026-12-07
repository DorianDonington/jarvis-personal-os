"""Demo con datos inventados: python3 demo/demo.py

Enseña el patrón de JARVIS en 4 pasos, sin red ni artefactos:
lo que el LLM leería → el código decide → lotes de operaciones que el LLM solo transporta.
"""
import datetime as dt, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jarvis import rutinas, salud, agenda, core, evals  # noqa: E402

HOY = dt.date(2026, 12, 9)
MAD = core.MAD


def titulo(t):
    print(f"\n── {t} " + "─" * (60 - len(t)))


def noche(day, wake, bed, score=80, sleep=7.5, z2=50):
    prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    return {"day": day, "sleep_score": str(score) if score else None, "total_sleep_h": str(sleep), "z2_min": str(z2),
            "wake_time": f"{day}T{wake}:00+01:00", "bedtime": f"{prev if bed >= '18' else day}T{bed}:00+01:00"}


def tarea(i, hecha=None):
    return i, ({"id": i, "fecha": f"{i[:4]}-{i[4:6]}-{i[6:8]}", "tarea_id": i[9:], "prevista": True, "hecha": hecha,
                "motivo": None, "fuente": "chat"}, 1)


# 1. Rutinas: Oura decide si te levantaste/acostaste a tu hora; lo que nadie contestó se cierra.
titulo("1 · jarvis.rutinas: autocompletado con el anillo y cierre de días")
tareas = dict([tarea("20261209-levantarse"), tarea("20261208-levantarse", True), tarea("20261208-cama-0000"),
               tarea("20261208-caminar-casa"), tarea("20261208-leer")])
oura = {"2026-12-09": noche("2026-12-09", "08:40", "00:05"), "2026-12-08": noche("2026-12-08", "08:10", "23:30", z2=30)}
ops, fallos = rutinas.planificar(HOY, tareas, oura, rutinas.DEF, ts="2026-12-09T09:15:00+01:00")
for o in ops:
    print(f"  {o['op']:6} {o['path']:28} hecha={o['data']['hecha']!s:5}  {o['data']['motivo']}")
print("  fallos de proceso:", fallos)

# 2. Agenda: huecos para pendientes por urgencia, sin pisar el calendario.
titulo("2 · jarvis.agenda: pendientes al primer hueco libre")
pend = {"p1": ({"id": "renovar-dni", "titulo": "Pedir cita DNI", "estado": "abierto", "prioridad": "alta",
                "fecha_limite": "2026-12-11", "siguiente_paso": "Llamar al 060"}, 1),
        "p2": ({"id": "regalo", "titulo": "Comprar regalo", "estado": "abierto", "prioridad": "media",
                "fecha_limite": None, "siguiente_paso": "Mirar en la tienda"}, 1)}
ocupado = [(dt.datetime(2026, 12, 10, 9, 0, tzinfo=MAD), dt.datetime(2026, 12, 10, 12, 0, tzinfo=MAD))]
prop, sin = agenda.proponer(HOY, pend, ocupado)
for p in prop:
    print(f"  {p['titulo']:28} {p['inicio'][:16]} → {p['fin'][11:16]}  (tarde={p['tarde']})")

# 3. Salud: ¿cada tarea programada hizo su trabajo? (latidos, no "la sesión terminó")
titulo("3 · jarvis.salud: latidos de las tareas programadas")
salud.INICIO = dt.date(2026, 12, 1)
lat = {"dq-20261208": {"estado": "ok"}, "radar-20261208": {"estado": "ok"},
       "noche-20261208": {"estado": "en_curso"}, "manana-20261209": {"estado": "fallo", "errores": ["no se crearon las tareas"]}}
for f in salud.revisar(dt.datetime(2026, 12, 9, 9, 20, tzinfo=MAD), lat)[0]:
    print("  ⚠️ ", f)

# 4. Evals: el LLM ejecuta la skill, el código corrige.
titulo("4 · jarvis.evals: corrección determinista de una salida del LLM")
esc = [e for e in evals.cargar()["escenarios"] if e["id"] == "fl-merienda"]
salida = {"tipo": "registro", "ops": [
    {"op": "set", "path": "comidas/20261208-1800-snack", "data": {"tipo": "snack", "kcal": 105, "prot": 1, "carb": 27, "grasa": 0}},
    {"op": "set", "path": "comida_items/20261208-1800-snack-1", "data": {"comida_id": "20261208-1800-snack", "kcal": 105, "prot": 1, "carb": 27, "grasa": 0}},
    {"op": "set", "path": "comida_items/20261208-1800-snack-2", "data": {"comida_id": "20261208-1800-snack", "kcal": 60, "prot": 0, "carb": 15, "grasa": 0}}]}
print(" ", json.dumps(evals.corregir(esc, {"fl-merienda": salida}), ensure_ascii=False))
