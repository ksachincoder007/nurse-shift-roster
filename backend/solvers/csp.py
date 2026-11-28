"""Backtracking search: plain DFS vs. forward-checking + LCV + MRV.

Both variants share the same variable/value encoding:

    variable  = a post (day, ward, shift, slot)
    value     = a nurse index
    domain    = eligible nurses for that post

`plain`            : fixed variable order, fixed value order, consistency check
                     against the partial assignment only.
`forward_checking` : MRV variable ordering + least-constraining-value ordering +
                     domain pruning for day-uniqueness, minimum rest, consecutive
                     runs, night/weekend/workload caps and ward capacity bounds.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..constraints import FastEvaluator, SHIFT_INDEX
from ..models import ConstraintConfig, Problem
from . import SolverResult, finalize_result


class _LimitReached(Exception):
    """Raised when the node / time budget is exhausted."""


PLAIN_LABEL = "Plain Backtracking"
FC_LABEL = "Backtracking + Constraint Propagation (FC + LCV)"


class CSPSolver:
    def __init__(
        self,
        problem: Problem,
        mode: str = "forward_checking",
        seed: int = 0,
        node_limit: int = 200_000,
        time_limit_ms: Optional[int] = None,
    ) -> None:
        if mode not in ("plain", "forward_checking"):
            raise ValueError(f"unknown CSP mode: {mode}")
        self.problem = problem
        self.mode = mode
        self.seed = seed
        self.days = problem.days
        self.nurses = problem.nurses
        self.nurse_count = len(self.nurses)
        self.posts = problem.posts
        self.config: ConstraintConfig = problem.config
        self.node_limit = node_limit
        self.deadline = time.monotonic() + (
            (time_limit_ms if time_limit_ms is not None else self.config.time_limit_ms) / 1000.0
        )
        # H11 (weekly rest) makes long runs impossible: a run of L worked days
        # would leave 7-L rest days in that window. Tighten the day cap so the
        # search never returns a roster that violates weekly rest.
        effective_max_days = self.config.max_consecutive_days
        if self.days >= 7 and self.config.min_rest_days_per_7 > 0:
            effective_max_days = min(
                effective_max_days, 7 - self.config.min_rest_days_per_7
            )
        self.max_consecutive_days = max(1, effective_max_days)

        evaluator = FastEvaluator(problem)
        self.eligible: List[List[int]] = evaluator.eligible
        self.transitions = evaluator.transitions
        self.preferred = evaluator.preferred
        self.max_shifts = evaluator.max_shifts
        self.max_nights = evaluator.max_nights
        self.post_day = evaluator.post_day
        self.post_shift = evaluator.post_shift
        self.weekend = evaluator.weekend
        self.leave = evaluator.leave

        self.posts_by_day: List[List[int]] = [[] for _ in range(self.days)]
        self.night_posts_by_day: List[List[int]] = [[] for _ in range(self.days)]
        for post in self.posts:
            self.posts_by_day[post.day].append(post.index)
            if post.shift == "NIGHT":
                self.night_posts_by_day[post.day].append(post.index)

        self.assignment: List[int] = [-1] * len(self.posts)
        self.domains: List[Tuple[int, ...]] = [tuple(domain) for domain in self.eligible]
        self.counts: List[int] = [0] * self.nurse_count
        self.nights: List[int] = [0] * self.nurse_count
        self.weekends: List[int] = [0] * self.nurse_count
        self.slot: List[int] = [0] * (self.nurse_count * self.days)
        self.assigned_count = 0

        self.nodes = 0
        self.backtracks = 0
        self.prunes = 0
        self.checks = 0
        self.max_depth = 0
        self.best_assignment: List[int] = [-1] * len(self.posts)
        self.best_filled = 0

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def solve(self) -> SolverResult:
        start = time.perf_counter()
        label = PLAIN_LABEL if self.mode == "plain" else FC_LABEL
        algorithm = "plain_backtracking" if self.mode == "plain" else "backtracking_fc_lcv"
        status = "feasible"
        notes: List[str] = []

        empty_domains = [p.index for p in self.posts if not self.eligible[p.index]]
        if empty_domains:
            status = "infeasible"
            notes.append(
                f"{len(empty_domains)} posts have no eligible nurse "
                f"(e.g. {self.posts[empty_domains[0]].label})."
            )
            runtime = (time.perf_counter() - start) * 1000.0
            return finalize_result(
                self.problem,
                algorithm,
                label,
                "exact CSP",
                status,
                self.assignment,
                runtime,
                self._stats(),
                notes,
                self.seed,
            )

        try:
            if self.mode == "plain":
                solved = self._search_plain()
            else:
                solved = self._search_fc()
        except _LimitReached:
            solved = False
            status = "limit_reached"
            notes.append(
                "Node/time budget exhausted - returning the deepest partial roster found. "
                "Increase limits or rely on propagation for this instance size."
            )

        if not solved and status == "feasible":
            status = "partial"
        genes = self.assignment if solved else self.best_assignment
        runtime = (time.perf_counter() - start) * 1000.0
        if solved:
            notes.append(
                "Complete roster found; every hard constraint is satisfied by construction "
                "(domain pruning + final validation pass)."
            )
        notes.append(
            "Search statistics: "
            f"{self.nodes:,} nodes, {self.backtracks:,} backtracks, "
            f"{self.prunes:,} domain values pruned."
        )
        return finalize_result(
            self.problem,
            algorithm,
            label,
            "exact CSP",
            status,
            genes,
            runtime,
            self._stats(),
            notes,
            self.seed,
        )

    # ------------------------------------------------------------------ #
    # Shared helpers
    # ------------------------------------------------------------------ #
    def _stats(self) -> Dict[str, Any]:
        return {
            "nodes": self.nodes,
            "backtracks": self.backtracks,
            "prunes": self.prunes,
            "consistencyChecks": self.checks,
            "maxDepth": self.max_depth,
            "variables": len(self.posts),
            "heuristics": (
                ["fixed order", "no look-ahead"]
                if self.mode == "plain"
                else ["MRV", "LCV", "forward checking", "capacity bounds"]
            ),
            "nodeLimit": self.node_limit,
        }

    def _tick(self) -> None:
        self.nodes += 1
        if self.nodes > self.node_limit:
            raise _LimitReached
        if self.nodes % 128 == 0 and time.monotonic() > self.deadline:
            raise _LimitReached

    def _record_best(self) -> None:
        if self.assigned_count > self.best_filled:
            self.best_filled = self.assigned_count
            self.best_assignment = list(self.assignment)
            self.max_depth = max(self.max_depth, self.assigned_count)

    # ------------------------------------------------------------------ #
    # Plain backtracking
    # ------------------------------------------------------------------ #
    def _next_unassigned(self) -> int:
        for index in range(len(self.posts)):
            if self.assignment[index] < 0:
                return index
        return -1

    def _search_plain(self) -> bool:
        self._tick()
        var = self._next_unassigned()
        if var < 0:
            return True
        self._record_best()
        for nurse in self.eligible[var]:
            if not self._consistent_plain(var, nurse):
                continue
            self._commit(var, nurse)
            if self._search_plain():
                return True
            self._undo(var, nurse)
            self.backtracks += 1
        return False

    def _consistent_plain(self, var: int, nurse: int) -> bool:
        self.checks += 1
        day = self.post_day[var]
        shift = self.post_shift[var]
        base = nurse * self.days
        if self.leave[nurse][day]:
            return False
        if self.slot[base + day]:
            return False
        if self.counts[nurse] >= self.max_shifts[nurse]:
            return False
        if shift == 2 and self.nights[nurse] >= self.max_nights[nurse]:
            return False
        if self.weekend[day] and self.weekends[nurse] >= self.config.max_weekend_shifts:
            return False
        # Minimum rest against already assigned neighbours
        if day > 0 and self.slot[base + day - 1]:
            if not self.transitions[self.slot[base + day - 1] - 1][shift]:
                return False
        if day < self.days - 1 and self.slot[base + day + 1]:
            if not self.transitions[shift][self.slot[base + day + 1] - 1]:
                return False
        # Consecutive work / night runs
        run = 1
        cursor = day - 1
        while cursor >= 0 and self.slot[base + cursor]:
            run += 1
            cursor -= 1
        if run > self.max_consecutive_days:
            return False
        cursor = day + 1
        while cursor < self.days and self.slot[base + cursor]:
            run += 1
            cursor += 1
        if run > self.max_consecutive_days:
            return False
        if shift == 2:
            night_run = 1
            cursor = day - 1
            while cursor >= 0 and self.slot[base + cursor] == 3:
                night_run += 1
                cursor -= 1
            cursor = day + 1
            while cursor < self.days and self.slot[base + cursor] == 3:
                night_run += 1
                cursor += 1
            if night_run > self.config.max_consecutive_nights:
                return False
        return True

    # ------------------------------------------------------------------ #
    # Forward checking + MRV + LCV
    # ------------------------------------------------------------------ #
    def _select_variable(self) -> int:
        best = -1
        best_size = 1 << 30
        for index in range(len(self.posts)):
            if self.assignment[index] >= 0:
                continue
            size = len(self.domains[index])
            if size < best_size:
                best_size = size
                best = index
                if size <= 1:
                    break
        return best

    def _neighbourhood(self, var: int) -> List[int]:
        day = self.post_day[var]
        result: List[int] = []
        for offset in (-1, 0, 1):
            target = day + offset
            if 0 <= target < self.days:
                result.extend(self.posts_by_day[target])
        return result

    def _order_values(self, var: int) -> List[int]:
        candidates = list(self.domains[var])
        day = self.post_day[var]
        shift = self.post_shift[var]
        neighbourhood = [
            other
            for other in self._neighbourhood(var)
            if other != var and self.assignment[other] < 0
        ]
        scored: List[Tuple[int, int, int, int, int]] = []
        for nurse in candidates:
            impact = 0
            for other in neighbourhood:
                if nurse in self.domains[other]:
                    impact += 1
            preference_penalty = 0 if self.preferred[nurse][shift] else 1
            scored.append(
                (
                    impact,
                    self.counts[nurse],
                    self.nights[nurse],
                    preference_penalty,
                    nurse,
                )
            )
        scored.sort()
        return [item[-1] for item in scored]

    def _commit(self, var: int, nurse: int) -> None:
        day = self.post_day[var]
        shift = self.post_shift[var]
        self.assignment[var] = nurse
        self.assigned_count += 1
        self.counts[nurse] += 1
        self.slot[nurse * self.days + day] = shift + 1
        if shift == 2:
            self.nights[nurse] += 1
        if self.weekend[day]:
            self.weekends[nurse] += 1

    def _undo(self, var: int, nurse: int) -> None:
        day = self.post_day[var]
        shift = self.post_shift[var]
        self.assignment[var] = -1
        self.assigned_count -= 1
        self.counts[nurse] -= 1
        self.slot[nurse * self.days + day] = 0
        if shift == 2:
            self.nights[nurse] -= 1
        if self.weekend[day]:
            self.weekends[nurse] -= 1

    def _snapshot(self) -> Tuple[Any, ...]:
        return (
            list(self.domains),
            list(self.counts),
            list(self.nights),
            list(self.weekends),
            list(self.slot),
        )

    def _restore(self, snapshot: Tuple[Any, ...]) -> None:
        domains, counts, nights, weekends, slot = snapshot
        self.domains = list(domains)
        self.counts = list(counts)
        self.nights = list(nights)
        self.weekends = list(weekends)
        self.slot = list(slot)

    def _prune(self, posts: Sequence[int], nurse: int) -> bool:
        for other in posts:
            if self.assignment[other] >= 0:
                continue
            domain = self.domains[other]
            if nurse in domain:
                self.domains[other] = tuple(value for value in domain if value != nurse)
                self.prunes += 1
                if not self.domains[other]:
                    return False
        return True

    def _assign_and_propagate(self, var: int, nurse: int) -> bool:
        day = self.post_day[var]
        shift = self.post_shift[var]
        self._commit(var, nurse)
        base = nurse * self.days
        # H4: one shift per day
        if not self._prune(self.posts_by_day[day], nurse):
            return False
        # H5: minimum rest across adjacent days
        if day > 0:
            risky = [
                post
                for post in self.posts_by_day[day - 1]
                if not self.transitions[self.post_shift[post]][shift]
            ]
            if not self._prune(risky, nurse):
                return False
        if day < self.days - 1:
            risky = [
                post
                for post in self.posts_by_day[day + 1]
                if not self.transitions[shift][self.post_shift[post]]
            ]
            if not self._prune(risky, nurse):
                return False
        # H6: consecutive working days
        run = 1
        cursor = day - 1
        while cursor >= 0 and self.slot[base + cursor]:
            run += 1
            cursor -= 1
        run_start = cursor + 1
        if run >= self.max_consecutive_days:
            if day + 1 < self.days:
                if not self._prune(self.posts_by_day[day + 1], nurse):
                    return False
            if run_start - 1 >= 0:
                if not self._prune(self.posts_by_day[run_start - 1], nurse):
                    return False
        # H7: consecutive nights
        if shift == 2:
            night_run = 1
            cursor = day - 1
            while cursor >= 0 and self.slot[base + cursor] == 3:
                night_run += 1
                cursor -= 1
            night_start = cursor + 1
            if night_run >= self.config.max_consecutive_nights:
                if day + 1 < self.days:
                    if not self._prune(self.night_posts_by_day[day + 1], nurse):
                        return False
                if night_start - 1 >= 0:
                    if not self._prune(self.night_posts_by_day[night_start - 1], nurse):
                        return False
        # H8: workload cap
        if self.counts[nurse] >= self.max_shifts[nurse]:
            if not self._prune(range(len(self.posts)), nurse):
                return False
        # H9: night cap
        if self.nights[nurse] >= self.max_nights[nurse]:
            night_posts = [
                post.index for post in self.posts if post.shift == "NIGHT"
            ]
            if not self._prune(night_posts, nurse):
                return False
        # H10: weekend cap
        if self.weekends[nurse] >= self.config.max_weekend_shifts:
            weekend_posts = [
                post.index for post in self.posts if self.weekend[post.day]
            ]
            if not self._prune(weekend_posts, nurse):
                return False
        return self._capacity_bounds()

    def _capacity_bounds(self) -> bool:
        remaining_posts = len(self.posts) - self.assigned_count
        spare = 0
        for nurse in range(self.nurse_count):
            spare += max(0, self.max_shifts[nurse] - self.counts[nurse])
        if spare < remaining_posts:
            return False
        # Ward-level bound: every ward must have enough eligible capacity left.
        ward_spare: Dict[str, int] = {}
        ward_demand: Dict[str, int] = {}
        for post in self.posts:
            if self.assignment[post.index] >= 0:
                continue
            ward_demand[post.ward] = ward_demand.get(post.ward, 0) + 1
        for nurse in range(self.nurse_count):
            capacity = self.max_shifts[nurse] - self.counts[nurse]
            if capacity <= 0:
                continue
            for ward in self.nurses[nurse].wards:
                ward_spare[ward] = ward_spare.get(ward, 0) + capacity
        for ward, demand in ward_demand.items():
            if ward_spare.get(ward, 0) < demand:
                return False
        return True

    def _search_fc(self) -> bool:
        self._tick()
        var = self._select_variable()
        if var < 0:
            return True
        self._record_best()
        values = self._order_values(var)
        for nurse in values:
            snapshot = self._snapshot()
            keep = self._assign_and_propagate(var, nurse)
            if keep and self._search_fc():
                return True
            self._undo(var, nurse)
            self._restore(snapshot)
            self.backtracks += 1
        return False


def solve_plain_backtracking(
    problem: Problem,
    seed: int = 0,
    node_limit: int = 150_000,
    time_limit_ms: Optional[int] = None,
) -> SolverResult:
    return CSPSolver(
        problem,
        mode="plain",
        seed=seed,
        node_limit=node_limit,
        time_limit_ms=time_limit_ms,
    ).solve()


def solve_forward_checking(
    problem: Problem,
    seed: int = 0,
    node_limit: int = 400_000,
    time_limit_ms: Optional[int] = None,
) -> SolverResult:
    return CSPSolver(
        problem,
        mode="forward_checking",
        seed=seed,
        node_limit=node_limit,
        time_limit_ms=time_limit_ms,
    ).solve()
