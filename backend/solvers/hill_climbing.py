"""Steepest-ascent hill climbing over the roster assignment space.

Neighbourhood: re-assign a single post to another eligible nurse. When the target
nurse already works that day, the move becomes a swap with the displaced nurse,
which preserves day-uniqueness and coverage. At each step we evaluate every
neighbour of a sampled block of posts (bounded steepest ascent) and take the best
strict improvement. When the search stalls we perturb the incumbent best with a
few random moves (random restart) to escape local optima. The objective is
lexicographic: (hard violations, soft fairness cost).
"""

from __future__ import annotations

import random
import time
from typing import Dict, List, Optional, Sequence

from ..constraints import FastEvaluator
from ..models import Problem
from . import (
    SolverResult,
    apply_changes,
    finalize_result,
    iter_moves,
    random_genes,
    revert_changes,
    score_changes,
)


def solve_hill_climbing(
    problem: Problem,
    seed: int = 0,
    warm_genes: Optional[Sequence[int]] = None,
    max_iterations: int = 90,
    posts_per_step: int = 14,
    patience: int = 8,
    time_limit_ms: Optional[int] = None,
) -> SolverResult:
    started = time.perf_counter()
    deadline = started + (
        (time_limit_ms if time_limit_ms is not None else problem.config.time_limit_ms) / 1000.0
    )
    rng = random.Random(seed)
    evaluator = FastEvaluator(problem)
    post_count = len(problem.posts)

    warm = list(warm_genes) if warm_genes and len(warm_genes) == post_count else None
    current = warm or random_genes(evaluator, rng)
    current_obj = evaluator.objective(current)
    best = list(current)
    best_obj = current_obj

    evaluations = 1
    accepted = 0
    improvements = 1
    restarts = 0
    stale = 0
    iterations = 0

    while iterations < max_iterations:
        iterations += 1
        if time.perf_counter() > deadline:
            break
        sample = rng.sample(range(post_count), min(posts_per_step, post_count))
        best_changes: Optional[List[tuple]] = None
        best_move_obj = current_obj
        for post in sample:
            for changes in iter_moves(evaluator, current, post):
                objective = score_changes(evaluator, current, changes)
                evaluations += 1
                if objective < best_move_obj:
                    best_move_obj = objective
                    best_changes = list(changes)
        if best_changes is not None:
            apply_changes(current, best_changes)
            current_obj = best_move_obj
            accepted += 1
            stale = 0
            if current_obj < best_obj:
                best_obj = current_obj
                best = list(current)
                improvements += 1
        else:
            stale += 1
            if stale >= patience:
                # Random restart from the incumbent best with a perturbation kick.
                current = list(best)
                for _ in range(max(2, post_count // 25)):
                    post = rng.randrange(post_count)
                    choices = list(iter_moves(evaluator, current, post))
                    if choices:
                        apply_changes(current, choices[rng.randrange(len(choices))])
                current_obj = evaluator.objective(current)
                evaluations += 1
                restarts += 1
                stale = 0

    runtime_ms = (time.perf_counter() - started) * 1000.0
    valid = best_obj[0] == 0
    stats: Dict[str, object] = {
        "iterations": iterations,
        "evaluations": evaluations,
        "acceptedMoves": accepted,
        "improvements": improvements,
        "restarts": restarts,
        "hardPenalty": best_obj[0],
        "objective": round(best_obj[1], 2),
        "postsPerStep": posts_per_step,
        "initialisedFrom": "csp_warm_start" if warm else "random_greedy",
        "neighbourhood": "single re-assignment + same-day swap",
    }
    notes = [
        "Steepest ascent scans every feasible neighbour of a sampled block of posts "
        "and only accepts strict improvements.",
        "Same-day swaps keep one-shift-per-day intact while allowing night load to "
        "move between nurses.",
        "Perturbation restarts are used when no improving move exists.",
    ]
    if not valid:
        notes.append(
            "Local search is not complete: it can end in an infeasible local optimum "
            "(hard penalty > 0)."
        )
    return finalize_result(
        problem,
        "hill_climbing",
        "Steepest-Ascent Hill Climbing",
        "local search",
        "feasible" if valid else "partial",
        best,
        runtime_ms,
        stats,
        notes,
        seed,
    )
