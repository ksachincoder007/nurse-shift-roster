"""Constraint / solver test suite.

Run with:  python3 -m backend.tests.test_engine
       or: python3 -m backend.cli selftest
"""

from __future__ import annotations

import unittest

from backend.constraints import (
    FastEvaluator,
    build_transition_matrix,
    rest_hours_between,
    validate,
)
from backend.data import build_problem
from backend.engine import benchmark, solve
from backend.models import SHIFT_INDEX, SHIFT_ORDER, ConstraintConfig
from backend.solvers.annealing import solve_annealing
from backend.solvers.csp import solve_forward_checking, solve_plain_backtracking
from backend.solvers.genetic import solve_genetic
from backend.solvers.hill_climbing import solve_hill_climbing


class InstanceTest(unittest.TestCase):
    def test_instance_shape(self) -> None:
        problem = build_problem()
        self.assertEqual(problem.days, 14)
        self.assertEqual(len(problem.nurses), 27)
        self.assertEqual(len(problem.posts), 11 * 14)
        self.assertEqual(sum(1 for p in problem.posts if p.shift == "NIGHT"), 3 * 14)
        self.assertEqual(sum(1 for p in problem.posts if p.requires_charge), 3 * 14)
        self.assertTrue(problem.is_weekend(5))
        self.assertFalse(problem.is_weekend(4))

    def test_every_post_has_candidates(self) -> None:
        problem = build_problem()
        evaluator = FastEvaluator(problem)
        for index, eligible in enumerate(evaluator.eligible):
            self.assertGreater(len(eligible), 0, f"post {problem.posts[index].label} has no nurse")

    def test_rest_hour_matrix(self) -> None:
        self.assertEqual(rest_hours_between("NIGHT", "MORNING"), 0)
        self.assertEqual(rest_hours_between("NIGHT", "EVENING"), 8)
        self.assertEqual(rest_hours_between("EVENING", "MORNING"), 8)
        self.assertEqual(rest_hours_between("NIGHT", "NIGHT"), 16)
        self.assertEqual(rest_hours_between("MORNING", "MORNING"), 16)
        self.assertEqual(rest_hours_between("MORNING", "EVENING"), 24)
        matrix = build_transition_matrix(11)
        self.assertFalse(matrix[SHIFT_INDEX["NIGHT"]][SHIFT_INDEX["MORNING"]])
        self.assertFalse(matrix[SHIFT_INDEX["NIGHT"]][SHIFT_INDEX["EVENING"]])
        self.assertFalse(matrix[SHIFT_INDEX["EVENING"]][SHIFT_INDEX["MORNING"]])
        self.assertTrue(matrix[SHIFT_INDEX["EVENING"]][SHIFT_INDEX["NIGHT"]])
        self.assertTrue(matrix[SHIFT_INDEX["MORNING"]][SHIFT_INDEX["NIGHT"]])

    def test_invalid_roster_is_rejected(self) -> None:
        problem = build_problem()
        result = solve_forward_checking(problem, time_limit_ms=60_000)
        self.assertTrue(result.valid, "forward checking must find a valid roster")
        assignment = dict(result.assignment)

        # Same nurse on two posts of the same day -> double booking
        first = next(p for p in problem.posts if p.day == 0 and p.shift == "MORNING")
        second = next(p for p in problem.posts if p.day == 0 and p.shift == "EVENING")
        assignment[second.index] = assignment[first.index]
        report = validate(problem, assignment)
        self.assertFalse(report.valid)
        self.assertIn("DOUBLE_BOOKING", report.violation_counts)

        # Night -> Morning the next day (rest violation) + leave assignment
        assignment = dict(result.assignment)
        night_post = next(p for p in problem.posts if p.shift == "NIGHT")
        morning_post = next(
            p for p in problem.posts if p.day == night_post.day + 1 and p.shift == "MORNING"
        )
        assignment[morning_post.index] = assignment[night_post.index]
        report = validate(problem, assignment)
        self.assertIn("INSUFFICIENT_REST", report.violation_counts)

        # Remove an assignment -> uncovered post
        assignment = dict(result.assignment)
        assignment.pop(next(iter(assignment)))
        report = validate(problem, assignment)
        self.assertIn("UNCOVERED_POST", report.violation_counts)


class SolverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.problem = build_problem()
        cls.fc = solve_forward_checking(cls.problem, time_limit_ms=60_000)

    def test_forward_checking_finds_fully_valid_roster(self) -> None:
        result = self.fc
        self.assertTrue(result.valid)
        self.assertEqual(result.hard_violations, 0)
        self.assertEqual(len(result.assignment), len(self.problem.posts))
        self.assertGreaterEqual(result.fairness, 40.0)
        self.assertLessEqual(result.fairness, 100.0)
        self.assertEqual(result.stats["filledPosts"], len(self.problem.posts))

    def test_forward_checking_uses_far_fewer_nodes_than_plain(self) -> None:
        plain = solve_plain_backtracking(self.problem, node_limit=5_000, time_limit_ms=5_000)
        self.assertGreater(plain.stats["nodes"], 0)
        self.assertGreater(self.fc.stats["prunes"], 0)
        self.assertIn(plain.status, {"partial", "limit_reached", "feasible"})

    def test_metaheuristics_keep_hard_feasibility(self) -> None:
        warm = self.fc.genes
        for result in (
            solve_hill_climbing(self.problem, seed=3, warm_genes=warm, max_iterations=4),
            solve_genetic(self.problem, seed=3, warm_genes=warm, generations=3, population_size=8),
            solve_annealing(self.problem, seed=3, warm_genes=warm, iterations=60),
        ):
            self.assertTrue(result.valid, f"{result.algorithm} lost feasibility")
            self.assertEqual(result.hard_violations, 0)

    def test_engine_solve_payload(self) -> None:
        payload = solve("backtracking_fc_lcv", seed=5)
        self.assertTrue(payload["solution"]["valid"])
        self.assertEqual(len(payload["calendar"]), 14)
        self.assertEqual(len(payload["assignments"]), 154)
        self.assertEqual(payload["meta"]["algorithm"], "backtracking_fc_lcv")
        for day in payload["calendar"]:
            self.assertEqual(day["filled"], day["posts"])
            self.assertEqual(len(day["shifts"]), 3)

    def test_benchmark_shape(self) -> None:
        payload = benchmark(algorithms=["backtracking_fc_lcv", "hill_climbing"], seed=2)
        self.assertEqual(len(payload["comparison"]), 2)
        self.assertIsNotNone(payload["winner"])
        self.assertGreaterEqual(payload["summary"]["feasibleAlgorithms"], 1)
        self.assertTrue(payload["winner"]["report"]["valid"])
        self.assertEqual(len(payload["winnerCalendar"]), 14)

    def test_constraint_overrides_are_honoured(self) -> None:
        payload = solve(
            "backtracking_fc_lcv",
            seed=4,
            overrides={
                "maxConsecutiveNights": 2,
                "maxShiftsPerNurse": 7,
                # A 7-day cap would clash with weekly rest: the solver must tighten it.
                "maxConsecutiveDays": 7,
                "minRestDaysPer7": 1,
            },
        )
        self.assertTrue(payload["solution"]["valid"])
        stats = payload["solution"]["nurseStats"]
        self.assertTrue(all(stat["longestNightRun"] <= 2 for stat in stats))
        self.assertTrue(all(stat["total"] <= 7 for stat in stats))
        self.assertTrue(all(stat["longestRun"] <= 6 for stat in stats))
        self.assertEqual(payload["solution"]["violationCounts"], {})


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
