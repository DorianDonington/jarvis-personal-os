# Case study: from prompts to a system

## Context
JARVIS started as a set of Claude skills and scheduled prompts:
- a morning plan;
- an evening "what did you actually do?" check-in;
- a weekly review;
- loaders for ring, bank and scale data;
- a coach for training and food.

It worked, until it didn't. Changes kept breaking other changes, and nobody could say whether a night's job had done its work.

## The audit (day 0)
I reviewed the whole system as an outside auditor would. That one day of review surfaced about 40 inconsistencies, and they grouped into eight findings (see the README). Three questions drove the redesign:

1. **Why is a model deciding comparisons?** If a rule can be written as `a ≤ b`, it belongs in code with a test.
2. **How would I know if it broke?** "The session succeeded" said nothing about the job. Two weekly reviews were marked as succeeded and never took place.
3. **What is it optimizing?** Thirty KPIs and no North Star. The data showed that the real bottleneck was answering the check-ins, not measuring more things.

## Decisions
- **North Star:** weekly adherence ≥ 85 %. It is the mean of four parts: routines done, training plan done (weeks under a medical pause are left out), days with a complete food log, and check-ins answered.
- **Friction budget:** at most two mandatory interactions a day, each under 30 seconds. Everything that didn't move the North Star was frozen: daily news, a gamification layer, and the daily self-review, which became weekly.
- **Architecture v2:** delivered in phases, each with a measurable exit criterion.

## Phases

| Phase | Exit criterion | Result |
|---|---|---|
| 1 · Contract + backup | 100 % valid rows; daily backup in git | 22 schemas. The first run found 4 real defects (two malformed ids, a missing field, a bike ride stored as a run). 487 rows backed up. |
| 2 · Rules in code | Rules covered by tests; morning load under 5 min | `rutinas`, `cargas` and `agenda`, each returning operation batches with `ifVersion`. The morning prompt lost ≈ 35 % of its text. |
| 3 · Heartbeats | Real failures detected within a day | Six scheduled tasks write `running` → `ok / partial / failed / not_answered`. A health panel and a weekly reliability KPI. |
| 4 · Skills as code + evals | No skill change without green evals | Partly met. Skills live in the repo, a lint with a debt ratchet runs in CI, and a daily check compares installed skills with the repo. The eval gate was built but never became a habit, and was dropped on 19 December. |

## Things that only showed up with real data
- **Naps overwrite nights.** The ring API returns several sleep periods per day, and a naive download replaced three nights with naps. Fixed twice: in the downloader (merge by period id, keep the longest long-sleep) and in the loader (never overwrite a night with one that has more than 2 h less sleep).
- **Half-synced nights.** At 9:15 the ring had not always uploaded last night. The old rule would have marked "bedtime" as failed. Now the code waits up to two days before closing it as "no data".
- **Medical restrictions.** During an injury, the "walk home" habit was being counted as a daily failure. Restrictions now list the habits they block. Those days close as "medical pause" and are left out of the denominator.
- **A job that never ran.** The very first night after heartbeats were designed, the evening check-in didn't run because a usage limit was hit. Before, that was only visible to someone reading the run list. Now it is the first line of the next morning's report.

## Evals without an LLM judge
A scenario looks like this:

```json
{"id": "fl-kebab", "skill": "jarvis-food-log", "ahora": "2026-12-08T21:30:00+01:00",
 "entrada": "Comida cena: kebab con patatas",
 "comprobaciones": [
   {"tipo": "registro"}, {"campo": "tipo", "ops": "comidas/", "igual": "cena"},
   {"campo": "kcal", "ops": "comidas/", "min": 850, "max": 1700},
   {"suma_items": true}, {"id_regex": "^20261208-\\d{4}-cena$", "ops": "comidas/"},
   {"mensaje": "Total: \\d+ kcal · P \\d+ g · C \\d+ g · G \\d+ g"}]}
```

A session acts as the skill, with no writes. It saves the operations it *would* have written, then `jarvis.evals` grades them. The weekly self-improvement loop, as designed:
1. runs the full suite as a baseline;
2. turns each correction I made during the week into an exact edit plus a new scenario that reproduces it;
3. proposes the edit only if every scenario of that skill passes.

Grading by code checks data, shape and rules. Tone is guarded only by forbidden or required phrases. That limit is deliberate.

## What I'd do next
- Measure the morning load time and the weekly reliability for a month, and publish the series.
- Pay down the skill debt (hard-coded ids and thresholds) until the ratchet reaches zero.
- ~~Move the evening check-in to a structured answer, so that answering costs less than ignoring it.~~ Done: it is now answered in the app.
