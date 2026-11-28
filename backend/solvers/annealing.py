"""Simulated annealing over roster assignments.

The search starts from a feasible roster and accepts worsening moves with
probability exp(-delta / T), where delta is the scalarised
(hard penalty * 10_000 + fairness cost) difference. Temperature decays
geometrically with periodic reheats, so early iterations diversify across the
fairness landscape and later iterations behave like a greedy descent.

Neighbours are swap-aware single/double post re-assignments, which preserves
coverage and one-shift-per-day and therefore keeps the walk in the feasible
region most of the time.
"""

from __future__ import annotations

import math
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
)


def solve_annealing(
    problem: Problem,
    seed: int = 0,
    warm_genes: Optional[Sequence[int]] = None,
    iterations: int = 5000,
    initial_temperature: float = 3.0,
    cooling_rate: float = 0.9990,
    time_limit_ms: Optional[int] = None,
) -> SolverResult:
    started = time.perf_counter()
    deadline = started + (
        (time_limit_ms if time_limit_ms is not None else problem.config.time_limit_ms) / 1000.0
    )
    rng = random.Random(seed)
    evaluator = FastEvaluator(problem)
    post_count = len(problem.posts)

    def score(genes: Sequence[int]) -> float:
        hard, soft = evaluator.objective(genes)
        return hard * 10_000.0 + soft

    warm = list(warm_genes) if warm_genes and len(warm_genes) == post_count else None
    current = warm or random_genes(evaluator, rng)
    current_score = score(current)
    best = list(current)
    best_score = current_score

    temperature = initial_temperature
    accepted = 0
    improving = 0
    evaluations = 1
    step = 0
    max_moves = max(2, post_count // 20)

    while step < iterations:
        step += 1
        if step % 128 == 0 and time.perf_counter() > deadline:
            break
        neighbour = list(current)
        for _ in range(1 if rng.random() > 0.3 else 2):
            post = rng.randrange(post_count)
            moves = list(iter_moves(evaluator, neighbour, post))
            if moves:
                apply_changes(neighbour, moves[rng.randrange(len(moves))])
        neighbour_score = score(neighbour)
        evaluations += 1
        delta = neighbour_score - current_score
        if delta <= 0 or rng.random() < math.exp(-delta / max(temperature, 1e-6)):
            current = neighbour
            current_score = neighbour_score
            accepted += 1
            if current_score < best_score:
                best_score = current_score
                best = list(current)
                improving += 1
        temperature = max(0.02, temperature * cooling_rate)
        if step % 500 == 0 and temperature < 0.15:
            # Reheat + kick from the incumbent best when frozen in a bad basin.
            current = list(best)
            for _ in range(max_moves):
                post = rng.randrange(post_count)
                moves = list(iter_moves(evaluator, current, post))
                if moves:
                    apply_changes(current, moves[rng.randrange(len(moves))])
            current_score = score(current)
            temperature = max(temperature, initial_temperature * 0.4)

    runtime_ms = (time.perf_counter() - started) * 1000.0
    hard = evaluator.hard_penalty(best)
    stats: Dict[str, object] = {
        "iterations": step,
        "evaluations": evaluations,
        "acceptedMoves": accepted,
        "improvingMoves": improving,
        "finalTemperature": round(temperature, 4),
        "hardPenalty": hard,
        "bestScore": round(best_score, 2),
        "initialisedFrom": "csp_warm_start" if warm else "random_greedy",
    }
    notes = [
        "Geometric cooling schedule with a reheat kick every 500 iterations.",
        "Swap-aware neighbours preserve coverage and one-shift-per-day, so the walk "
        "stays feasible while trading night/weekend load between nurses.",
    ]
    return finalize_result(
        problem,
        "simulated_annealing",
        "Simulated Annealing",
        "local search",
        "feasible" if hard == 0 else "partial",
        best,
        runtime_ms,
        stats,
        notes,
        seed,
    )
