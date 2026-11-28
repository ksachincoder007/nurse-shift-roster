"""Genetic algorithm for the roster assignment problem.

Genome  : fixed-length vector, one nurse index per post (post order).
Fitness : scalarised (hard penalty * 10_000 + soft fairness cost), minimised.
Operators:
    selection  tournament (k=3)
    crossover  day-block crossover - whole days are inherited from one parent, so
               coverage and one-shift-per-day stay valid in the child
    mutation   feasibility-aware move: re-assign a post, or swap with the nurse
               already working that day (keeps coverage + day-uniqueness)
    elitism    the best individuals survive unchanged

The population is seeded with the CSP warm start (when supplied) and randomised
greedy individuals.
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
    score_changes,
)


def _score(evaluator: FastEvaluator, genes: Sequence[int]) -> float:
    hard, soft = evaluator.objective(genes)
    return hard * 10_000.0 + soft


def solve_genetic(
    problem: Problem,
    seed: int = 0,
    warm_genes: Optional[Sequence[int]] = None,
    population_size: int = 30,
    generations: int = 80,
    mutation_rate: float = 0.05,
    elite: int = 2,
    tournament_size: int = 3,
    time_limit_ms: Optional[int] = None,
) -> SolverResult:
    started = time.perf_counter()
    deadline = started + (
        (time_limit_ms if time_limit_ms is not None else problem.config.time_limit_ms) / 1000.0
    )
    rng = random.Random(seed)
    evaluator = FastEvaluator(problem)
    post_count = len(problem.posts)
    evaluations = 0

    def mutate(genes: List[int], rate: float) -> None:
        for index in range(post_count):
            if rng.random() >= rate:
                continue
            moves = list(iter_moves(evaluator, genes, index))
            if moves:
                apply_changes(genes, moves[rng.randrange(len(moves))])

    def crossover(father: Sequence[int], mother: Sequence[int]) -> List[int]:
        split_a = rng.randrange(1, problem.days)
        split_b = rng.randrange(1, problem.days)
        low, high = sorted((split_a, split_b))
        child: List[int] = [0] * post_count
        for post in problem.posts:
            if low <= post.day < high:
                child[post.index] = mother[post.index]
            else:
                child[post.index] = father[post.index]
        return child

    def polish(genes: List[int], posts_to_scan: int) -> tuple:
        """Memetic step: bounded steepest ascent on a sample of posts."""

        nonlocal evaluations
        objective = evaluator.objective(genes)
        for post in rng.sample(range(post_count), min(posts_to_scan, post_count)):
            best_changes = None
            best_objective = objective
            for changes in iter_moves(evaluator, genes, post):
                candidate = score_changes(evaluator, genes, changes)
                evaluations += 1
                if candidate < best_objective:
                    best_objective = candidate
                    best_changes = list(changes)
            if best_changes is not None:
                apply_changes(genes, best_changes)
                objective = best_objective
        return objective

    warm = list(warm_genes) if warm_genes and len(warm_genes) == post_count else None
    population: List[List[int]] = []
    if warm:
        population.append(list(warm))
        warm_shuffled = list(warm)
        mutate(warm_shuffled, 0.04)
        population.append(warm_shuffled)
        evaluations += 2
    while len(population) < population_size:
        population.append(random_genes(evaluator, rng, balanced=rng.random() < 0.5))
        evaluations += 1

    scored = [(_score(evaluator, individual), individual) for individual in population]
    best_score, best = min(scored, key=lambda item: item[0])
    history: List[float] = [round(best_score, 2)]

    def tournament(scored_population: List[tuple]) -> List[int]:
        contenders = [
            scored_population[rng.randrange(len(scored_population))]
            for _ in range(tournament_size)
        ]
        return list(min(contenders, key=lambda item: item[0])[1])

    generation = 0
    while generation < generations:
        generation += 1
        if time.perf_counter() > deadline:
            break
        ranked = sorted(scored, key=lambda item: item[0])
        new_population: List[List[int]] = [list(genes) for _, genes in ranked[:elite]]
        while len(new_population) < population_size:
            child = crossover(tournament(ranked), tournament(ranked))
            mutate(child, mutation_rate)
            new_population.append(child)
        population = new_population
        scored = [(_score(evaluator, individual), individual) for individual in population]
        evaluations += len(population)
        candidate_score, candidate = min(scored, key=lambda item: item[0])
        # Memetic refinement of the current champion.
        candidate = list(candidate)
        polished_hard, polished_soft = polish(candidate, posts_to_scan=4)
        polished_score = polished_hard * 10_000.0 + polished_soft
        if polished_score < candidate_score:
            candidate_score = polished_score
            scored = sorted(scored, key=lambda item: item[0])
            scored[0] = (polished_score, candidate)
        if candidate_score < best_score:
            best_score = candidate_score
            best = list(candidate)
        history.append(round(best_score, 2))

    runtime_ms = (time.perf_counter() - started) * 1000.0
    hard = evaluator.hard_penalty(best)
    stats: Dict[str, object] = {
        "generations": generation,
        "evaluations": evaluations,
        "populationSize": population_size,
        "mutationRate": mutation_rate,
        "elite": elite,
        "bestScore": round(best_score, 2),
        "hardPenalty": hard,
        "fitnessHistory": history[-12:],
        "operators": ["day-block crossover", "swap mutation", "tournament selection", "elitism"],
        "initialisedFrom": "csp_warm_start + random population" if warm else "random population",
    }
    notes = [
        "Day-block crossover inherits whole days from one parent, so a child never "
        "double-books a nurse on a day.",
        "Mutation uses swap-aware moves to keep coverage valid while rebalancing nights.",
        "Elitism guarantees the best roster found is never lost.",
    ]
    if hard:
        notes.append("Final population still violated hard constraints; try more generations.")
    return finalize_result(
        problem,
        "genetic_algorithm",
        "Genetic Algorithm",
        "evolutionary",
        "feasible" if hard == 0 else "partial",
        best,
        runtime_ms,
        stats,
        notes,
        seed,
    )
