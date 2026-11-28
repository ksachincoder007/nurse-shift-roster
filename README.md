# Smart Hospital Nurse & Shift Roster Optimizer — Python Backend

A dependency-free Python optimization backend that builds legally-compliant 14-day nurse
rosters for a three-ward hospital with Morning / Evening / Night shifts, then benchmarks four
algorithm families (five solvers) on the same instance.

The deliverable in this repository is the **backend**. A thin Next.js API bridge
(`src/app/api/roster/*`) and a read-only API explorer page exist only so the engine is reachable
from the preview; the engine itself runs standalone via CLI or its own stdlib HTTP server.

```
backend/
  models.py            wards, nurses, posts, ConstraintConfig, serialisation
  data.py              deterministic hospital instance (27 nurses, 3 wards, 14 days)
  constraints.py       11 hard constraints, violation engine, fairness index, FastEvaluator
  engine.py            algorithm registry, payload/calendar builders, benchmark + validate
  cli.py               solve | benchmark | validate | problem | transitions | health | selftest | serve
  server.py            zero-dependency HTTP JSON API (http.server)
  solvers/
    csp.py             plain backtracking + forward checking / MRV / LCV
    hill_climbing.py   steepest-ascent with same-day swaps and random restarts
    genetic.py         GA with day-block crossover, swap mutation, memetic polish
    annealing.py       simulated annealing with reheats
  tests/test_engine.py 9 unittest cases
```

## Quick start

```bash
python3 -m backend.tests.test_engine          # 9 tests, ~1.2 s
python3 -m backend.cli selftest --pretty      # same suite, JSON summary
python3 -m backend.cli health                 # version + algorithm list
python3 -m backend.cli problem --pretty       # instance definition
python3 -m backend.cli solve --algorithm backtracking_fc_lcv --pretty
python3 -m backend.cli benchmark --seed 7 --pretty
python3 -m backend.cli validate --input roster.json
python3 -m backend.cli serve --port 8000      # standalone JSON API
```

No third-party packages are required (Python 3.10+). `requirements.txt` is intentionally empty.

## Instance

| Item | Value |
| --- | --- |
| Cycle | 14 days starting Monday 2026-03-02 |
| Shifts | Morning 06:00–14:00, Evening 14:00–22:00, Night 22:00–06:00 (8 h) |
| Wards | ICU (2 M / 1 E / 1 N), Emergency (2/1/1), Pediatrics (1/1/1) |
| Posts | 11 per day × 14 = **154 CSP variables** |
| Nurses | 27 (charge-qualified, dual-ward/dual-skill float pool, part-time contracts, approved leave) |
| Labour capacity | 213 shifts vs 154 demanded (~72% utilisation, so a feasible roster provably exists) |
| Charge coverage | One charge-qualified nurse required on every ward's morning shift |

A post is `(day, ward, shift, slot)` with a required clinical skill and an optional charge flag.
Nurses are the CSP values; eligibility is ward membership + required skill + charge qualification +
no approved leave that day.

## Hard constraints (all validated on every solver output)

| ID | Constraint | Encoding / rule |
| --- | --- | --- |
| H1 | Full coverage | every post filled by exactly one nurse |
| H2 | Skill mix / role | ward + clinical skill + charge-qualified day charge nurse |
| H3 | Approved leave | no assignment on an unavailable day |
| H4 | One shift per day | per-nurse day occupancy ≤ 1 |
| H5 | Minimum rest | ≥ 11 h between shifts ⇒ N→M (0 h), N→E (8 h), E→M (8 h) forbidden |
| H6 | Consecutive days | ≤ 5 |
| H7 | Consecutive nights | ≤ 3 |
| H8 | Workload cap | ≤ 8 shifts per cycle (min of policy and contract) |
| H9 | Night cap | ≤ 3 nights per cycle |
| H10 | Weekend cap | ≤ 4 weekend shifts |
| H11 | Weekly rest | ≥ 1 rest day in every rolling 7-day window |

All thresholds are runtime-configurable (`ConstraintConfig` / `constraints` JSON in the API).

## Fairness (soft) objective

`fairness = 100 − penalty`, where penalty is the weighted normalised mean absolute deviation of
each nurse's share from the ideal share:

* night shifts — 45 %
* total workload — 30 %
* weekend shifts — 15 %
* shift-preference satisfaction — 10 %

`meanAbsoluteDeviation`, `spread`, per-nurse stats and histograms are returned with every roster.
Hard validity is reported separately and never averaged into the fairness score.

## Algorithms

1. **Plain backtracking** (`plain_backtracking`) — chronological DFS, fixed value order, pure
   consistency check. No look-ahead; exhausts its node budget on this instance (≈72 % coverage,
   22 violations) which is the intended baseline.
2. **Backtracking + constraint propagation** (`backtracking_fc_lcv`) — MRV variable ordering,
   least-constraining-value ordering, forward checking. Propagation prunes: day-uniqueness, rest
   transitions (H5), consecutive work/night run boundaries (H6/H7), workload/night/weekend caps
   (H8–H10) and global + per-ward capacity bounds. Finds a **100 % valid** roster in ~150 nodes.
3. **Steepest-ascent hill climbing** (`hill_climbing`) — bounded steepest ascent over
   re-assignment + same-day swap moves, lexicographic objective `(hard violations, fairness cost)`,
   random-restart perturbations when stalled.
4. **Genetic algorithm** (`genetic_algorithm`) — tournament selection, day-block crossover
   (children inherit whole days, so coverage/day-uniqueness stay valid), swap-aware mutation,
   elitism and a memetic polish of the champion.
5. **Simulated annealing** (`simulated_annealing`) — swap-aware neighbours, geometric cooling
   (`0.999`), reheats every 500 iterations.

Metaheuristics are feasibility-aware: `FastEvaluator` charges weighted penalties for every hard
violation, so search spends its budget on fairness once a valid roster is reached. When a CSP warm
start is available (the API always computes one first) they also start from a feasible roster.

### Reference benchmark (`seed = 7`, Python 3.11, single core)

| Algorithm | Status | Hard satisfaction | Fairness | Runtime | Work |
| --- | --- | --- | --- | --- | --- |
| Plain backtracking | budget exhausted | 71.43 % (22 violations) | 25.8 | ~0.4 s | 60 001 nodes |
| Backtracking + FC/LCV | feasible | **100 %** | 56.5 | ~0.01 s | 155 nodes, 333 prunes |
| Steepest-ascent hill climbing | feasible | **100 %** | **76.2** | ~1.0 s | 7 091 evaluations |
| Genetic algorithm | feasible | **100 %** | **76.2** | ~0.75 s | 4 205 evaluations |
| Simulated annealing | feasible | **100 %** | 73.6 | ~0.75 s | 5 001 evaluations |

Winner ranking = valid first, then fairness, then runtime. The exported night distribution at
fairness 76.2 is `1 night × 12 nurses, 2 nights × 15 nurses` (spread = 1) with a weekend spread of 1.

## Python HTTP API (`python3 -m backend.cli serve`)

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/health` | – | engine/version/algorithms |
| GET | `/api/algorithms` | – | algorithm + constraint metadata, rest-transition matrix |
| GET | `/api/problem` | – | wards, nurses, posts, config, instance capacity stats |
| POST | `/api/solve` | `{"algorithm", "seed", "constraints", "timeLimitMs"}` | full roster payload |
| POST | `/api/benchmark` | `{"algorithms", "seed", "constraints"}` | comparison table + winner roster |
| POST | `/api/validate` | `{"assignments": [{"post", "nurse"}]}` | violations + fairness |

CORS is open, responses are UTF-8 JSON, errors return `{"error": ...}` with 400/500.
The Next.js bridge exposes the same shapes under `/api/roster/*` for the preview.

### `/api/solve` response (shape)

```jsonc
{
  "meta": { "algorithm", "algorithmLabel", "status", "runtimeMs", "stats", "notes", "warmStart" },
  "problem": { "cycleStart", "days", "wards", "shifts", "config", "transitions", "instance", "nurses" },
  "solution": {
    "valid", "hardViolations", "violationCounts", "violations",
    "coverage": { "coveragePct", "cells" },
    "nurseStats": [ { "id", "total", "night", "weekends", "longestNightRun", "calendar" } ],
    "fairness": { "score", "band", "components", "spread", "ideal", "nightDistribution" }
  },
  "calendar": [ { "day", "weekday", "isWeekend", "shifts": [ { "code", "wards": [ { "nurses" } ] } ] } ],
  "assignments": [ { "post", "day", "shift", "ward", "slot", "nurse" } ],
  "fairnessVsValidity": { "hardSatisfactionPct", "fairnessScore", "feasible" }
}
```

## Design notes

* Variables are posts, not nurses: coverage and skill mix become structural, so the search never
  has to reason about "who is on duty" counts.
* Rest hours are computed arithmetically (`24 + next_start − prev_end`), so a policy change to the
  minimum rest only rebuilds a 3×3 transition matrix.
* `FastEvaluator` is array-based (~1 000 scalar ops per candidate) which is what makes thousands of
  hill-climbing/GA/SA evaluations affordable inside a web request.
* Search budgets are hard-bounded (nodes + wall clock) and every solver returns the best roster it
  found plus a status (`feasible`, `partial`, `limit_reached`, `infeasible`).
