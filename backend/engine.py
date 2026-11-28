"""High-level orchestration: run one algorithm or benchmark all of them.

Everything returned here is JSON-serialisable so it can be served by the HTTP
API, printed by the CLI, or proxied by a frontend.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import __version__
from .constraints import (
    HARD_LABELS,
    HARD_WEIGHTS,
    build_transition_matrix,
    rest_hours_between,
    transition_matrix_payload,
    validate,
)
from .data import build_problem, instance_summary
from .models import (
    SHIFT_COLOR,
    SHIFT_HOURS,
    SHIFT_ORDER,
    SHIFT_WINDOW,
    WEEKDAY_NAMES,
    ConstraintConfig,
    Problem,
)
from .solvers import SolverResult, assignment_from_genes
from .solvers.annealing import solve_annealing
from .solvers.csp import solve_forward_checking, solve_plain_backtracking
from .solvers.genetic import solve_genetic
from .solvers.hill_climbing import solve_hill_climbing

HARD_CONSTRAINTS: List[Dict[str, Any]] = [
    {
        "code": "H1",
        "key": "COVERAGE",
        "label": "Full coverage",
        "description": "Every (day, ward, shift) post is filled by exactly one nurse.",
        "weight": HARD_WEIGHTS["UNCOVERED_POST"],
    },
    {
        "code": "H2",
        "key": "SKILL_MIX",
        "label": "Skill mix / role eligibility",
        "description": "Nurse must be rostered to the ward, hold the ward's clinical skill and a charge-qualified nurse covers the day charge post.",
        "weight": HARD_WEIGHTS["INELIGIBLE_NURSE"],
    },
    {
        "code": "H3",
        "key": "APPROVED_LEAVE",
        "label": "Approved leave",
        "description": "No assignment on an approved unavailable day.",
        "weight": HARD_WEIGHTS["APPROVED_LEAVE"],
    },
    {
        "code": "H4",
        "key": "ONE_SHIFT_PER_DAY",
        "label": "One shift per day",
        "description": "A nurse works at most one shift on any calendar day.",
        "weight": HARD_WEIGHTS["DOUBLE_BOOKING"],
    },
    {
        "code": "H5",
        "key": "MIN_REST",
        "label": "Minimum rest between shifts",
        "description": "At least min_rest_hours between the end of a shift and the start of the next (forbids Evening->Morning and Night->Morning/Evening).",
        "weight": HARD_WEIGHTS["INSUFFICIENT_REST"],
    },
    {
        "code": "H6",
        "key": "CONSECUTIVE_DAYS",
        "label": "Max consecutive working days",
        "description": "No nurse exceeds the consecutive working day cap.",
        "weight": HARD_WEIGHTS["EXCESS_CONSECUTIVE_DAYS"],
    },
    {
        "code": "H7",
        "key": "CONSECUTIVE_NIGHTS",
        "label": "Max consecutive night shifts",
        "description": "No nurse exceeds the consecutive night-shift cap.",
        "weight": HARD_WEIGHTS["EXCESS_CONSECUTIVE_NIGHTS"],
    },
    {
        "code": "H8",
        "key": "WORKLOAD_CAP",
        "label": "Cycle workload cap",
        "description": "Shifts per nurse per cycle respect contract hours.",
        "weight": HARD_WEIGHTS["WORKLOAD_CAP"],
    },
    {
        "code": "H9",
        "key": "NIGHT_CAP",
        "label": "Night cap",
        "description": "Nights per nurse per cycle are capped.",
        "weight": HARD_WEIGHTS["NIGHT_CAP"],
    },
    {
        "code": "H10",
        "key": "WEEKEND_CAP",
        "label": "Weekend cap",
        "description": "Weekend shifts per nurse are capped.",
        "weight": HARD_WEIGHTS["WEEKEND_CAP"],
    },
    {
        "code": "H11",
        "key": "WEEKLY_REST",
        "label": "Weekly rest",
        "description": "Every rolling 7-day window contains the minimum number of rest days.",
        "weight": HARD_WEIGHTS["WEEKLY_REST"],
    },
]

ALGORITHMS: Dict[str, Dict[str, Any]] = {
    "plain_backtracking": {
        "key": "plain_backtracking",
        "label": "Plain Backtracking",
        "family": "exact CSP",
        "completeness": "complete (given unbounded time)",
        "description": "Chronological DFS over posts with a pure consistency check against the partial roster. No look-ahead.",
        "strengths": ["simple to explain", "finds a valid roster on loose instances"],
        "weaknesses": ["thrashes on tight labour constraints", "no propagation, node count explodes"],
        "seedStrategy": "deterministic (fixed variable/value order)",
        "metaheuristic": False,
    },
    "backtracking_fc_lcv": {
        "key": "backtracking_fc_lcv",
        "label": "Backtracking + Constraint Propagation (FC + LCV)",
        "family": "exact CSP",
        "completeness": "complete",
        "description": "MRV variable ordering, least-constraining-value ordering and forward checking that prunes rest-transition, run-length, cap and ward-capacity domains.",
        "strengths": ["guarantees 100% hard-constraint satisfaction", "orders of magnitude fewer nodes than plain BT"],
        "weaknesses": ["fairness is only a value-ordering tie-break, not optimised"],
        "seedStrategy": "deterministic with heuristic tie-breaks",
        "metaheuristic": False,
    },
    "hill_climbing": {
        "key": "hill_climbing",
        "label": "Steepest-Ascent Hill Climbing",
        "family": "local search",
        "completeness": "incomplete",
        "description": "Bounded steepest-ascent walk that re-assigns posts to the best alternative nurse, with random-restart perturbations.",
        "strengths": ["very fast improvement of night/weekend fairness", "easy to tune"],
        "weaknesses": ["can stall in an infeasible local optimum", "needs a feasible warm start to shine"],
        "seedStrategy": "CSP feasibility warm start + perturbation restarts",
        "metaheuristic": True,
    },
    "genetic_algorithm": {
        "key": "genetic_algorithm",
        "label": "Genetic Algorithm",
        "family": "evolutionary",
        "completeness": "incomplete",
        "description": "Population of rosters with tournament selection, uniform crossover, mutation and elitism over a scalarised hard+soft objective.",
        "strengths": ["escapes local optima through recombination", "explores many fairness trade-offs"],
        "weaknesses": ["more evaluations than hill climbing", "best-of-population quality depends on generations"],
        "seedStrategy": "CSP warm start + randomised greedy population",
        "metaheuristic": True,
    },
    "simulated_annealing": {
        "key": "simulated_annealing",
        "label": "Simulated Annealing",
        "family": "local search",
        "completeness": "incomplete",
        "description": "Temperature-controlled random re-assignment with geometric cooling and periodic reheats.",
        "strengths": ["accepts temporary worsening to rebalance load", "strong fairness with few evaluations"],
        "weaknesses": ["sensitive to the cooling schedule", "stochastic run-to-run variance"],
        "seedStrategy": "CSP warm start",
        "metaheuristic": True,
    },
}

ALGORITHM_ORDER: List[str] = [
    "plain_backtracking",
    "backtracking_fc_lcv",
    "hill_climbing",
    "genetic_algorithm",
    "simulated_annealing",
]


# --------------------------------------------------------------------------- #
# Public payloads
# --------------------------------------------------------------------------- #
def algorithm_catalogue() -> List[Dict[str, Any]]:
    return [ALGORITHMS[key] for key in ALGORITHM_ORDER]


def constraint_catalogue() -> Dict[str, Any]:
    return {
        "hard": HARD_CONSTRAINTS,
        "soft": [
            {
                "key": "NIGHT_FAIRNESS",
                "label": "Night-shift equity",
                "description": "Night shifts per nurse stay close to the ideal share (45% of the fairness weight).",
            },
            {
                "key": "WORKLOAD_FAIRNESS",
                "label": "Workload equity",
                "description": "Total shifts per nurse stay close to the ideal share (30%).",
            },
            {
                "key": "WEEKEND_FAIRNESS",
                "label": "Weekend equity",
                "description": "Weekend shifts are spread evenly (15%).",
            },
            {
                "key": "PREFERENCE",
                "label": "Shift preference satisfaction",
                "description": "Rosters respect requested shift preferences where possible (10%).",
            },
        ],
        "weights": HARD_WEIGHTS,
    }


def problem_payload(problem: Optional[Problem] = None) -> Dict[str, Any]:
    problem = problem or build_problem()
    payload = problem.to_public_dict()
    payload["instance"] = instance_summary(problem)
    payload["transitions"] = transition_matrix_payload(problem.config.min_rest_hours)
    payload["algorithms"] = algorithm_catalogue()
    payload["constraints"] = constraint_catalogue()
    return payload


def _brief_nurse(problem: Problem, nurse_id: Optional[str], post_charge: bool) -> Dict[str, Any]:
    if nurse_id is None:
        return {"id": None, "name": "UNCOVERED", "initials": "!", "charge": post_charge}
    nurse = next((candidate for candidate in problem.nurses if candidate.id == nurse_id), None)
    if nurse is None:
        return {"id": nurse_id, "name": nurse_id, "initials": "?", "charge": post_charge}
    return {
        "id": nurse.id,
        "name": nurse.name,
        "initials": "".join(part[0] for part in nurse.name.split()[:2]).upper(),
        "charge": post_charge,
        "primaryWard": nurse.primary_ward,
        "seniority": nurse.seniority,
    }


def build_roster(problem: Problem, assignment: Dict[int, str]) -> List[Dict[str, Any]]:
    by_day: List[List[Any]] = [[] for _ in range(problem.days)]
    for post in problem.posts:
        by_day[post.day].append(post)
    wards = problem.ward_map
    days: List[Dict[str, Any]] = []
    for day in range(problem.days):
        shifts: List[Dict[str, Any]] = []
        on_duty: set = set()
        for shift in SHIFT_ORDER:
            ward_blocks: List[Dict[str, Any]] = []
            for ward_code in wards:
                ward_posts = [
                    post
                    for post in by_day[day]
                    if post.shift == shift and post.ward == ward_code
                ]
                if not ward_posts:
                    continue
                nurses = []
                for post in ward_posts:
                    nurse_id = assignment.get(post.index)
                    if nurse_id:
                        on_duty.add(nurse_id)
                    nurses.append(
                        {
                            "post": post.index,
                            "slot": post.slot,
                            "nurse": _brief_nurse(problem, nurse_id, post.requires_charge),
                            "requiresCharge": post.requires_charge,
                            "skill": post.required_skill,
                        }
                    )
                ward_blocks.append(
                    {
                        "ward": ward_code,
                        "wardName": wards[ward_code].name,
                        "color": wards[ward_code].color,
                        "required": len(ward_posts),
                        "filled": sum(1 for nurse in nurses if nurse["nurse"]["id"]),
                        "nurses": nurses,
                    }
                )
            shifts.append(
                {
                    "code": shift,
                    "short": shift[:1],
                    "window": SHIFT_WINDOW[shift],
                    "color": SHIFT_COLOR[shift],
                    "hours": int(SHIFT_HOURS),
                    "wards": ward_blocks,
                }
            )
        days.append(
            {
                "day": day,
                "dayNumber": day + 1,
                "date": problem.day_date(day).isoformat(),
                "weekday": WEEKDAY_NAMES[problem.day_date(day).weekday()],
                "isWeekend": problem.is_weekend(day),
                "shifts": shifts,
                "onDuty": len(on_duty),
                "posts": len(by_day[day]),
                "filled": sum(1 for post in by_day[day] if assignment.get(post.index)),
            }
        )
    return days


def _enrich_nurse_stats(
    problem: Problem, report_stats: List[Dict[str, Any]], assignment: Dict[int, str]
) -> List[Dict[str, Any]]:
    post_by_index = {post.index: post for post in problem.posts}
    by_nurse: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for post_index, nurse_id in assignment.items():
        post = post_by_index.get(post_index)
        if post is None:
            continue
        by_nurse.setdefault(nurse_id, {})[post.day] = {
            "day": post.day,
            "shift": post.shift,
            "ward": post.ward,
            "post": post.index,
            "charge": post.requires_charge,
        }
    enriched: List[Dict[str, Any]] = []
    for stat in report_stats:
        details = by_nurse.get(stat["id"], {})
        schedule = [
            details.get(day)
            for day in range(problem.days)
        ]
        enriched.append(
            {
                **{key: value for key, value in stat.items() if key != "schedule"},
                "schedule": [entry["shift"] if entry else None for entry in schedule],
                "calendar": schedule,
            }
        )
    return enriched


def _result_payload(
    problem: Problem,
    result: SolverResult,
    report: Dict[str, Any],
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    config = problem.config
    return {
        "meta": {
            "engine": "python",
            "engineVersion": __version__,
            "algorithm": result.algorithm,
            "algorithmLabel": result.label,
            "family": result.family,
            "status": result.status,
            "seed": result.seed,
            "solvedAt": datetime.now(timezone.utc).isoformat(),
            "runtimeMs": round(result.runtime_ms, 1),
            "notes": result.notes,
            "stats": result.stats,
            **(extra_meta or {}),
        },
        "problem": {
            "cycleStart": problem.cycle_start.isoformat(),
            "cycleEnd": problem.day_date(problem.days - 1).isoformat(),
            "days": problem.days,
            "wards": [ward.to_dict() for ward in problem.wards],
            "shifts": [
                {
                    "code": shift,
                    "window": SHIFT_WINDOW[shift],
                    "color": SHIFT_COLOR[shift],
                    "hours": int(SHIFT_HOURS),
                }
                for shift in SHIFT_ORDER
            ],
            "config": config.to_dict(),
            "transitions": transition_matrix_payload(config.min_rest_hours),
            "stats": problem.to_public_dict()["stats"],
            "instance": instance_summary(problem),
            "nurses": [nurse.to_dict() for nurse in problem.nurses],
        },
        "solution": {
            **report,
            "nurseStats": _enrich_nurse_stats(problem, report["nurseStats"], result.assignment),
        },
        "calendar": build_roster(problem, result.assignment),
        "assignments": [
            {
                "post": post.index,
                "day": post.day,
                "shift": post.shift,
                "ward": post.ward,
                "slot": post.slot,
                "requiresCharge": post.requires_charge,
                "requiredSkill": post.required_skill,
                "nurse": result.assignment.get(post.index),
            }
            for post in problem.posts
        ],
    }


# --------------------------------------------------------------------------- #
# Solving
# --------------------------------------------------------------------------- #
def _warm_start(problem: Problem, seed: int) -> tuple[Optional[List[int]], Dict[str, Any]]:
    started = time.perf_counter()
    result = solve_forward_checking(
        problem,
        seed=seed,
        node_limit=200_000,
        time_limit_ms=min(problem.config.time_limit_ms, 8000),
    )
    elapsed = round((time.perf_counter() - started) * 1000.0, 1)
    meta = {
        "warmStart": {
            "algorithm": "backtracking_fc_lcv",
            "valid": result.valid,
            "runtimeMs": elapsed,
            "hardViolations": result.hard_violations,
        }
    }
    genes = result.genes if result.valid else None
    return genes, meta


def solve(
    algorithm: str = "backtracking_fc_lcv",
    seed: int = 7,
    overrides: Optional[Dict[str, Any]] = None,
    time_limit_ms: Optional[int] = None,
) -> Dict[str, Any]:
    if algorithm not in ALGORITHMS:
        raise ValueError(
            f"unknown algorithm '{algorithm}'. Choose one of: {', '.join(ALGORITHM_ORDER)}"
        )
    config = ConstraintConfig.from_dict(overrides)
    if time_limit_ms is not None:
        config.time_limit_ms = max(500, min(60000, int(time_limit_ms)))
    problem = build_problem(config, seed=seed)
    spec = ALGORITHMS[algorithm]
    warm_genes: Optional[List[int]] = None
    extra_meta: Dict[str, Any] = {}

    if spec["metaheuristic"]:
        warm_genes, extra_meta = _warm_start(problem, seed)

    if algorithm == "plain_backtracking":
        result = solve_plain_backtracking(
            problem,
            seed=seed,
            node_limit=120_000,
            time_limit_ms=config.time_limit_ms,
        )
    elif algorithm == "backtracking_fc_lcv":
        result = solve_forward_checking(
            problem, seed=seed, node_limit=400_000, time_limit_ms=config.time_limit_ms
        )
    elif algorithm == "hill_climbing":
        result = solve_hill_climbing(
            problem, seed=seed, warm_genes=warm_genes, time_limit_ms=config.time_limit_ms
        )
    elif algorithm == "genetic_algorithm":
        result = solve_genetic(
            problem, seed=seed, warm_genes=warm_genes, time_limit_ms=config.time_limit_ms
        )
    else:
        result = solve_annealing(
            problem, seed=seed, warm_genes=warm_genes, time_limit_ms=config.time_limit_ms
        )

    assignment = result.assignment
    report = validate(problem, assignment).to_dict()
    payload = _result_payload(problem, result, report, extra_meta)
    payload["meta"]["algorithmSpec"] = spec
    payload["fairnessVsValidity"] = {
        "hardSatisfactionPct": 100.0 if report["valid"] else report["hardSatisfaction"],
        "fairnessScore": report["fairness"]["score"],
        "feasible": report["valid"],
    }
    return payload


def benchmark(
    algorithms: Optional[Sequence[str]] = None,
    seed: int = 7,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    config = ConstraintConfig.from_dict(overrides)
    problem = build_problem(config, seed=seed)
    selected = [key for key in (algorithms or ALGORITHM_ORDER) if key in ALGORITHMS]
    if not selected:
        selected = list(ALGORITHM_ORDER)

    warm_genes, warm_meta = _warm_start(problem, seed)
    rows: List[Dict[str, Any]] = []
    best_payload: Optional[Dict[str, Any]] = None
    best_key: Optional[str] = None
    best_rank: Optional[tuple] = None

    for key in selected:
        spec = ALGORITHMS[key]
        if key == "plain_backtracking":
            result = solve_plain_backtracking(
                problem, seed=seed, node_limit=60_000, time_limit_ms=min(4000, config.time_limit_ms)
            )
        elif key == "backtracking_fc_lcv":
            result = solve_forward_checking(
                problem, seed=seed, node_limit=400_000, time_limit_ms=config.time_limit_ms
            )
        elif key == "hill_climbing":
            result = solve_hill_climbing(
                problem,
                seed=seed,
                warm_genes=warm_genes,
                time_limit_ms=min(6000, config.time_limit_ms),
            )
        elif key == "genetic_algorithm":
            result = solve_genetic(
                problem,
                seed=seed,
                warm_genes=warm_genes,
                time_limit_ms=min(6000, config.time_limit_ms),
            )
        else:
            result = solve_annealing(
                problem,
                seed=seed,
                warm_genes=warm_genes,
                time_limit_ms=min(6000, config.time_limit_ms),
            )

        report = validate(problem, result.assignment).to_dict()
        summary = {
            **result.summary(),
            "fairness": report["fairness"],
            "violationCounts": report["violationCounts"],
            "filledPosts": report["filledPosts"],
            "requiredPosts": report["requiredPosts"],
            "cspHeuristics": spec["completeness"],
            "hardSatisfactionPct": 100.0 if report["valid"] else report["hardSatisfaction"],
        }
        rows.append(summary)
        rank = (0 if report["valid"] else 1, -report["fairness"]["score"], result.runtime_ms)
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_key = key
            best_payload = {
                "algorithm": key,
                "label": result.label,
                "report": report,
                "genes": result.genes,
                "status": result.status,
                "runtimeMs": round(result.runtime_ms, 1),
            }

    feasible_count = sum(1 for row in rows if row["valid"])
    comparison = [
        {
            "algorithm": row["algorithm"],
            "label": row["label"],
            "family": row["family"],
            "status": row["status"],
            "hardSatisfactionPct": row["hardSatisfactionPct"],
            "hardViolations": row["hardViolations"],
            "fairnessScore": row["fairnessScore"],
            "runtimeMs": row["runtimeMs"],
            "evaluations": row["stats"].get("evaluations"),
            "nodes": row["stats"].get("nodes"),
        }
        for row in rows
    ]

    payload: Dict[str, Any] = {
        "meta": {
            "engine": "python",
            "engineVersion": __version__,
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "seed": seed,
            "cycleStart": problem.cycle_start.isoformat(),
            "days": problem.days,
            "algorithms": selected,
            **warm_meta,
        },
        "problem": {
            "cycleStart": problem.cycle_start.isoformat(),
            "cycleEnd": problem.day_date(problem.days - 1).isoformat(),
            "days": problem.days,
            "wards": [ward.to_dict() for ward in problem.wards],
            "stats": problem.to_public_dict()["stats"],
            "instance": instance_summary(problem),
            "config": config.to_dict(),
            "nurses": [nurse.to_dict() for nurse in problem.nurses],
        },
        "results": rows,
        "comparison": comparison,
        "summary": {
            "feasibleAlgorithms": feasible_count,
            "totalAlgorithms": len(rows),
            "bestAlgorithm": best_key,
            "bestFairness": max((row["fairnessScore"] for row in rows), default=0.0),
            "validAlgorithms": [row["algorithm"] for row in rows if row["valid"]],
        },
        "winner": best_payload,
    }
    if best_payload is not None:
        payload["winnerCalendar"] = build_roster(
            problem, assignment_from_genes(problem, best_payload["genes"])
        )
    return payload


def validate_roster(
    assignments: Iterable[Dict[str, Any]],
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate an externally supplied roster (e.g. produced elsewhere)."""

    config = ConstraintConfig.from_dict(overrides)
    problem = build_problem(config)
    post_by_index = {post.index: post for post in problem.posts}
    nurse_ids = {nurse.id for nurse in problem.nurses}
    assignment: Dict[int, str] = {}
    for entry in assignments:
        post_index = entry.get("post")
        nurse_id = entry.get("nurse")
        if post_index is None or nurse_id is None:
            continue
        if nurse_id not in nurse_ids:
            raise ValueError(f"unknown nurse '{nurse_id}'")
        if int(post_index) not in post_by_index:
            raise ValueError(f"unknown post index {post_index}")
        assignment[int(post_index)] = str(nurse_id)
    report = validate(problem, assignment).to_dict()
    return {
        "valid": report["valid"],
        "hardViolations": report["hardViolations"],
        "violationCounts": report["violationCounts"],
        "violations": report["violations"],
        "filledPosts": report["filledPosts"],
        "requiredPosts": report["requiredPosts"],
        "fairness": report["fairness"],
        "hardSatisfactionPct": 100.0 if report["valid"] else report["hardSatisfaction"],
    }


def explain_transitions(min_rest_hours: int = 11) -> Dict[str, Any]:
    matrix = build_transition_matrix(min_rest_hours)
    return {
        "minRestHours": min_rest_hours,
        "matrix": transition_matrix_payload(min_rest_hours),
        "notes": [
            "Night (22:00-06:00) -> Morning (06:00) leaves 0h rest and is forbidden.",
            "Night -> Evening leaves 8h and is forbidden.",
            "Evening (until 22:00) -> Morning leaves 8h and is forbidden.",
        ],
        "restHours": {
            f"{previous}->{upcoming}": rest_hours_between(previous, upcoming)
            for previous in SHIFT_ORDER
            for upcoming in SHIFT_ORDER
        },
        "allowed": {
            f"{previous}->{upcoming}": matrix[i][j]
            for i, previous in enumerate(SHIFT_ORDER)
            for j, upcoming in enumerate(SHIFT_ORDER)
        },
    }
