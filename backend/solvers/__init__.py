"""Solver implementations for the nurse rostering CSP."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from ..constraints import (
    FastEvaluator,
    assignment_from_genes,
    validate,
)
from ..models import Problem


@dataclass
class SolverResult:
    algorithm: str
    label: str
    family: str
    status: str
    genes: List[int]
    assignment: Dict[int, str]
    valid: bool
    hard_violations: int
    fairness: float
    soft_cost: float
    runtime_ms: float
    stats: Dict[str, Any] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    seed: int = 0

    def summary(self) -> Dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "label": self.label,
            "family": self.family,
            "status": self.status,
            "valid": self.valid,
            "hardViolations": self.hard_violations,
            "fairnessScore": round(self.fairness, 1),
            "softCost": round(self.soft_cost, 2),
            "runtimeMs": round(self.runtime_ms, 1),
            "seed": self.seed,
            "stats": self.stats,
            "notes": self.notes,
        }


def finalize_result(
    problem: Problem,
    algorithm: str,
    label: str,
    family: str,
    status: str,
    genes: Sequence[int],
    runtime_ms: float,
    stats: Dict[str, Any],
    notes: Optional[List[str]] = None,
    seed: int = 0,
) -> SolverResult:
    """Validate the produced genes once and wrap them in a SolverResult."""

    genes_list = list(genes)
    assignment = assignment_from_genes(problem, genes_list)
    report = validate(problem, assignment)
    filled = len(assignment)
    if not report.valid and status == "feasible":
        status = "partial"
    return SolverResult(
        algorithm=algorithm,
        label=label,
        family=family,
        status=status,
        genes=genes_list,
        assignment=assignment,
        valid=report.valid,
        hard_violations=report.hard_violations,
        fairness=report.fairness["score"],
        soft_cost=report.soft_cost,
        runtime_ms=runtime_ms,
        stats={**stats, "filledPosts": filled, "requiredPosts": len(problem.posts)},
        notes=notes or [],
        seed=seed,
    )


def iter_moves(
    evaluator: FastEvaluator,
    genes: Sequence[int],
    post: int,
):
    """Yield feasible-preserving moves for `post`.

    A move is a list of `(post, nurse)` changes. If the target nurse already
    works that day, the move becomes a *swap* with the displaced nurse (only when
    the displaced nurse is eligible for the original post), so H4 (one shift per
    day) and coverage stay intact.
    """

    day = evaluator.post_day[post]
    current = genes[post]
    for nurse in evaluator.eligible[post]:
        if nurse == current:
            continue
        conflict = -1
        for other in evaluator.posts_by_day[day]:
            if other != post and genes[other] == nurse:
                conflict = other
                break
        if conflict < 0:
            yield [(post, nurse)]
        elif current >= 0 and evaluator.allowed[conflict][current]:
            yield [(post, nurse), (conflict, current)]


def apply_changes(genes: List[int], changes: Sequence[tuple]) -> List[tuple]:
    previous = [(post, genes[post]) for post, _ in changes]
    for post, nurse in changes:
        genes[post] = nurse
    return previous


def revert_changes(genes: List[int], previous: Sequence[tuple]) -> None:
    for post, nurse in previous:
        genes[post] = nurse


def score_changes(
    evaluator: FastEvaluator, genes: List[int], changes: Sequence[tuple]
) -> tuple:
    previous = apply_changes(genes, changes)
    objective = evaluator.objective(genes)
    revert_changes(genes, previous)
    return objective


def random_genes(
    evaluator: FastEvaluator,
    rng: Any,
    balanced: bool = True,
) -> List[int]:
    """Randomised greedy construction used to seed the metaheuristics.

    Posts are visited in random order and staffed by an eligible nurse, preferring
    nurses with spare capacity. This keeps the initial population diverse while
    staying close to the workload / night caps.
    """

    genes: List[int] = [-1] * len(evaluator.posts)
    load: List[int] = [0] * evaluator.nurse_count
    nights: List[int] = [0] * evaluator.nurse_count
    order = list(range(len(evaluator.posts)))
    rng.shuffle(order)
    max_shifts = evaluator.max_shifts
    max_nights = evaluator.max_nights
    for post_index in order:
        options = [
            nurse
            for nurse in evaluator.eligible[post_index]
            if load[nurse] < max_shifts[nurse]
            and not (evaluator.post_shift[post_index] == 2 and nights[nurse] >= max_nights[nurse])
        ]
        if not options:
            options = evaluator.eligible[post_index]
        if not options:
            continue
        if balanced:
            options.sort(key=lambda nurse: (load[nurse], nights[nurse]))
            window = options[: max(1, min(3, len(options)))]
            choice = window[rng.randrange(len(window))]
        else:
            choice = options[rng.randrange(len(options))]
        genes[post_index] = choice
        load[choice] += 1
        if evaluator.post_shift[post_index] == 2:
            nights[choice] += 1
    return genes


__all__ = [
    "SolverResult",
    "finalize_result",
    "random_genes",
    "assignment_from_genes",
    "iter_moves",
    "apply_changes",
    "revert_changes",
    "score_changes",
]
