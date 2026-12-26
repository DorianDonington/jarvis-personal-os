# JARVIS · a personal operating system built on Claude

> **The code decides; the LLM explains and pushes.**

JARVIS is my personal assistant for food, training, routines and money. It runs on a daily schedule on Claude: scheduled sessions, skills, artifact databases and MCP connectors. Data comes from a smart ring, a bank, a smart scale and voice notes. It plans the day, asks me at night what I actually did, closes the books on its own and runs a weekly review against versioned goals.

This repo is the **public, sanitized core** (a snapshot of v2, 8 December 2026): the deterministic engine, the data contract, the observability layer and the eval harness. Personal data, private skills and the raw data pipelines stay in a private repo.

---

![JARVIS home screen, with sample data](docs/home.jpg)

*The home screen of the private app, with sample data. Each point on the orbit is a task of the day.*

## Why this exists: the audit

After a few weeks of running purely on prompts, I audited the system the way I'd audit someone else's product. One day of review surfaced **~40 inconsistencies**. They were not typos. They were architectural:

| # | Finding | Symptom |
|---|---|---|
| H1 | Software 3.0 with no compiler and no tests | The same rule ("bed before 00:15") lived in 3–5 places: prompts, skills, docs, config. Every model read each copy a little differently. |
| H2 | No data contract | Rows with 20 of 65 columns, tasks open for 3 weeks, a bike session stored as `run`. |
| H3 | ETL done by an LLM | A model copied rows from CSV to databases one by one: about 20 minutes every morning, and the most fragile part of the system. |
| H4 | Observability = "the session ended" | Two weekly reviews show `SUCCEEDED` in the run log and never happened. |
| H5 | No backups | Everything typed in chat lived only in the artifact databases. |
| H6 | Skills not under version control | Skill changes went through review cards. Some were never saved; others were half applied. |
| H7 | No evals | The weekly self-improvement loop changed skills with nothing to say whether it broke something. |
| H8 | No loss function | About 30 KPIs and none in charge. The bottleneck was adherence, not measurement. |

The key question for H1: **why is an LLM deciding whether `wake_time ≤ 08:15`?** That is a comparison, not a judgement.

## Architecture (v2)

```mermaid
flowchart LR
  subgraph Sources
    R[Smart ring] --> GA
    B[Bank] --> GA
    S[Scale] --> GA
  end
  GA[GitHub Actions<br/>raw CSV] --> REPO
  CHAT[Chat & voice notes] -->|skills| DB[(Artifact databases)]
  DB -->|daily dump| BK[data/backup *.jsonl]
  BK --> REPO
  subgraph REPO[repo]
    J[jarvis/ rules · loads · agenda · health]
    SC[schemas/ data contract]
    SK[skills/ source of truth + lint]
    EV[evals/ scenarios graded by code]
  end
  REPO -->|op batches with ifVersion| DB
  CRON[Scheduled sessions] -->|python -m jarvis.job| REPO
  CRON -->|language, coaching, judgement| ME((me))
```

**The pattern for every scheduled task:**
1. The LLM dumps what a tool returns to a file.
2. `python -m jarvis.<job>` decides and returns **batches of database operations**: at most 50 each, with optimistic concurrency (`ifVersion`), plus a list of process failures.
3. The LLM passes each batch unchanged to the database tool and writes the message to me.

No rule is decided by reasoning.

## What's in here

| Module | What it decides | Tests |
|---|---|---|
| `jarvis/rutinas.py` | Auto-completes habits from ring data (wake-up, bedtime, zone-2 minutes); closes unanswered days; medical pauses never count as failures; waits for a half-synced night instead of failing it | ✔ |
| `jarvis/cargas.py` | Ring and bank loads computed as a **diff**: only changed rows are written. A nap can't overwrite a night. Manual categories are never touched. | ✔ |
| `jarvis/agenda.py` | Puts open to-dos into free calendar slots by urgency (paperwork only in office hours, 15-min margins) | ✔ |
| `jarvis/salud.py` | **Heartbeats.** Every scheduled task writes `running` when it starts and `ok / partial / failed / not_answered` when it ends. The morning job flags tasks that never ran, were cut off or failed. | ✔ |
| `jarvis/validate.py` + `schemas/` | Data contract for 22 collections: types, enums, id formats. The KPI is % of valid rows (target 100 %). | ✔ |
| `jarvis/backup.py` | Daily dump of every collection to `jsonl` in git: git is the history | ✔ |
| `jarvis/skills.py` | Skill lint in CI, with a **debt ratchet**: hard-coded ids and thresholds are frozen at their current count and can only go down. Also checks that installed skills match the repo. | ✔ |
| `jarvis/evals.py` + `evals/` | **The LLM runs the skill; the code grades it.** Scenarios have a fixed context, a user message and declarative checks: ranges, sums, ids, calendar colours, forbidden phrases… | ✔ |
| `review/kpis.py` | Weekly review: one **North Star** (weekly adherence ≥ 85 %) plus routines, training, food, finance, goals and system health | ✔ |

`skills/` holds 3 of the 12 production skills, sanitized: food log, gym log and calendar. `evals/` holds the 12 scenarios that cover them. The production system has since dropped its eval suite: see [Since v2](#since-v2).

## Run it

```bash
pip install pytest
python -m pytest -q tests review        # 35 tests
python demo/demo.py                     # the 4 ideas end to end, with made-up data
python -m jarvis.skills lint            # skill lint + debt ratchet
python -m jarvis.evals listar           # eval scenarios (what a session would run)
```

`demo/demo.py` output (abridged):
```
── 1 · jarvis.rutinas
  update tareas/20261208-cama-0000    hecha=True   Oura: a la cama 00:05
  update tareas/20261209-levantarse   hecha=False  Oura: levantado 08:40
  fallos de proceso: ['Rutinas: el cierre de las 22:00 de 08/12 no se hizo; lo he cerrado yo (1 tareas)']
── 3 · jarvis.salud
  ⚠️  Check-in de las 22:00 del 08/12 empezó pero no terminó: se cortó a medias
── 4 · jarvis.evals
  {"aprobados": 0, "total": 1, "fallos": {"fl-merienda": ["2 ops en comida_items/ (rango 1–1)"]}}
```
(The code and messages are in Spanish: JARVIS talks to me in my language.)

## Case study: before → after

See [`docs/case-study.md`](docs/case-study.md). In short:

| | Before (audit) | After (v2) |
|---|---|---|
| Where rules live | 3–5 copies in prose | 1 copy in code, with tests |
| Data contract | none | 22 collections, 100 % valid rows; **4 real defects** found on the first run |
| Backups | none | daily, in git (487 rows on day 1) |
| Morning load | an LLM copying rows (≈ 20 min) | a script computing a diff; the prompt has ≈ 35 % less text. Duration is now measured by heartbeat. |
| Observability | "session ended" | heartbeat per task; the first night it caught a check-in that never ran because of a usage limit |
| Skills | unversioned review cards | repo is the source; lint in CI; debt frozen (39 ids, 18 thresholds) |
| Self-improvement | changes with no safety net | every change goes through tests, CI and a separate reviewer agent (the eval gate designed for v2 was later dropped) |

Bugs the new code surfaced on real data in its first hour:
- naps overwriting three nights of sleep data;
- a half-synced night that would have marked "bedtime" as failed;
- tasks blocked by a medical restriction being counted as failures.

## Since v2

The private system kept moving after this snapshot. By 26 December 2026:

- **Own interface.** A single web app replaced the chat as the main place to use JARVIS: today's plan, food, training, to-dos, and the morning and evening check-ins.
- **Separate roles for agents.** One agent builds. Another challenges each architectural proposal before any code is written, and a third reviews the pull request with a clean context. Merging now needs its approval and a green CI. 75 pull requests merged so far, with 412 tests.
- **31 % cheaper to run.** The daily routine went from $7.01 (11 Dec) to $4.83 (19 Dec) at list price, not counting the weekly load. Two changes did most of it: tool results go to files instead of through the model, and slow-moving data loads once a week.
- **The evals were retired.** The private suite had 27 scenarios, but they were never run as a routine, so they protected nothing. Unit tests, CI and the reviewer do that job now. The harness stays in this repo because the idea is still useful: grading an LLM's output with code.
- **It still fails.** The scheduled jobs did not run on 15–17 December, and were cut off again on 21–24 December, because the account hit its usage limit.

## What I learned

- **LLMs are great at language and terrible at being the database.** Copying data with a model costs about as much as writing it twice, and it fails silently.
- **"It ran" is not "it worked."** Observability for agents means checking what was supposed to happen, not whether the process exited.
- **An eval nobody runs is decoration.** I built the suite before I had a habit of running it, and ended up deleting it from production.
- **Evals don't need an LLM judge to be useful.** Most of what matters (did it log the right thing, in the right shape, without touching what it shouldn't?) can be checked by code. The judge is only needed for tone.
- **Ratchets beat big-bang refactors.** Freeze the debt, forbid it from growing, and pay it down in passing.
- **Pick one number.** About 30 KPIs let me feel productive. One North Star (weekly adherence) tells me whether the system is actually helping.

## Stack
Claude (scheduled sessions, skills, artifact databases, MCP connectors: Calendar, Gmail, Docs) · Python 3.12 standard library · GitHub Actions (data sync, CI) · Oura API · Renpho.

---
MIT License.
