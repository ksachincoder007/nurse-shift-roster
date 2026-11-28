"""Constraint checking, hard/soft scoring and fairness metrics.

Hard constraints (must all hold for a roster to be "100% valid"):
    H1  Coverage            every post is filled by exactly one eligible nurse
    H2  Eligibility         ward assignment, required clinical skill, charge skill
    H3  Leave               no assignment on an approved unavailable day
    H4  One shift / day     a nurse cannot work two shifts on the same day
    H5  Minimum rest        >= min_rest_hours between consecutive shifts
                            (this forbids Evening->Morning and Night->Morning/Evening)
    H6  Consecutive days    <= max_consecutive_days
    H7  Consecutive nights  <= max_consecutive_nights
    H8  Workload cap        <= max_shifts_per_nurse in the cycle
    H9  Night cap           <= max_nights_per_nurse in the cycle
    H10 Weekend cap         <= max_weekend_shifts
    H11 Weekly rest         >= min_rest_days_per_7 rest days in every 7-day window

Soft objectives (fairness, 0-100 score):
    S1 Night-shift distribution spread
    S2 Weekend-shift distribution spread
    S3 Total workload spread
    S4 Shift-preference satisfaction
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (
    SHIFT_HOURS,
    SHIFT_INDEX,
    SHIFT_ORDER,
    SHIFT_START_HOUR,
    ConstraintConfig,
    Nurse,
    Post,
    Problem,
)

HARD_WEIGHTS: Dict[str, int] = {
    "UNCOVERED_POST": 1000,
    "INELIGIBLE_NURSE": 900,
    "APPROVED_LEAVE": 900,
    "DOUBLE_BOOKING": 700,
    "INSUFFICIENT_REST": 500,
    "EXCESS_CONSECUTIVE_NIGHTS": 400,
    "EXCESS_CONSECUTIVE_DAYS": 350,
    "WORKLOAD_CAP": 300,
    "NIGHT_CAP": 300,
    "WEEKEND_CAP": 200,
    "WEEKLY_REST": 250,
}

HARD_LABELS: Dict[str, str] = {
    "UNCOVERED_POST": "Uncovered post",
    "INELIGIBLE_NURSE": "Nurse not eligible for the post",
    "APPROVED_LEAVE": "Assigned during approved leave",
    "DOUBLE_BOOKING": "Two shifts on the same day",
    "INSUFFICIENT_REST": "Minimum rest hours violated",
    "EXCESS_CONSECUTIVE_NIGHTS": "Too many consecutive night shifts",
    "EXCESS_CONSECUTIVE_DAYS": "Too many consecutive working days",
    "WORKLOAD_CAP": "Cycle workload cap exceeded",
    "NIGHT_CAP": "Night-shift cap exceeded",
    "WEEKEND_CAP": "Weekend-shift cap exceeded",
    "WEEKLY_REST": "Missing weekly rest day",
}

SHIFT_END_HOUR: Dict[str, float] = {
    shift: SHIFT_START_HOUR[shift] + SHIFT_HOURS for shift in SHIFT_ORDER
}


# --------------------------------------------------------------------------- #
# Shift-transition arithmetic
# --------------------------------------------------------------------------- #
def rest_hours_between(previous: str, upcoming: str) -> float:
    """Rest hours available between `previous` (day d) and `upcoming` (day d+1)."""

    return 24.0 + SHIFT_START_HOUR[upcoming] - SHIFT_END_HOUR[previous]


def build_transition_matrix(min_rest_hours: int) -> List[List[bool]]:
    return [
        [rest_hours_between(prev, nxt) >= min_rest_hours for nxt in SHIFT_ORDER]
        for prev in SHIFT_ORDER
    ]


def transition_allowed(prev: str, nxt: str, min_rest_hours: int = 11) -> bool:
    return rest_hours_between(prev, nxt) >= min_rest_hours


def transition_matrix_payload(min_rest_hours: int = 11) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for prev in SHIFT_ORDER:
        row: Dict[str, Any] = {"from": prev}
        for nxt in SHIFT_ORDER:
            hours = rest_hours_between(prev, nxt)
            row[nxt] = {
                "restHours": hours,
                "allowed": hours >= min_rest_hours,
            }
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# Data containers
# --------------------------------------------------------------------------- #
@dataclass
class Violation:
    code: str
    message: str
    weight: int
    nurse: Optional[str] = None
    day: Optional[int] = None
    post: Optional[int] = None
    detail: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "label": HARD_LABELS.get(self.code, self.code),
            "message": self.message,
            "weight": self.weight,
            "nurse": self.nurse,
            "day": self.day,
            "post": self.post,
            **({"detail": self.detail} if self.detail else {}),
        }


@dataclass
class ValidationReport:
    valid: bool
    violations: List[Violation]
    violation_counts: Dict[str, int]
    coverage: Dict[str, Any]
    nurse_stats: List[Dict[str, Any]]
    fairness: Dict[str, Any]
    soft_cost: float
    filled_posts: int
    required_posts: int

    @property
    def hard_violations(self) -> int:
        return len(self.violations)

    def to_dict(self, max_violations: int = 40) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "hardViolations": self.hard_violations,
            "hardSatisfaction": round(100.0 * self.filled_posts / max(1, self.required_posts), 2)
            if self.valid
            else round(
                100.0
                * max(0, self.filled_posts - self.hard_violations)
                / max(1, self.required_posts),
                2,
            ),
            "filledPosts": self.filled_posts,
            "requiredPosts": self.required_posts,
            "violationCounts": self.violation_counts,
            "violations": [v.to_dict() for v in self.violations[:max_violations]],
            "violationsTruncated": max(0, len(self.violations) - max_violations),
            "coverage": self.coverage,
            "nurseStats": self.nurse_stats,
            "fairness": self.fairness,
            "softCost": round(self.soft_cost, 4),
        }


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def _empty_schedule(days: int) -> List[Optional[str]]:
    return [None] * days


def validate(problem: Problem, assignment: Dict[int, Optional[str]]) -> ValidationReport:
    """Check a roster assignment (post index -> nurse id) against every constraint."""

    config = problem.config
    days = problem.days
    nurses_by_id = {nurse.id: nurse for nurse in problem.nurses}
    violations: List[Violation] = []
    schedules: Dict[str, List[Optional[str]]] = {
        nurse.id: _empty_schedule(days) for nurse in problem.nurses
    }
    day_ward_shift: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        nurse.id: {} for nurse in problem.nurses
    }

    filled = 0
    coverage_cells: Dict[Tuple[int, str, str], Dict[str, int]] = {}
    for post in problem.posts:
        key = (post.day, post.ward, post.shift)
        cell = coverage_cells.setdefault(key, {"required": 0, "filled": 0, "missing": 0})
        cell["required"] += 1

        nurse_id = assignment.get(post.index)
        if nurse_id is None:
            cell["missing"] += 1
            violations.append(
                Violation(
                    code="UNCOVERED_POST",
                    message=f"{post.label} has no nurse assigned",
                    weight=HARD_WEIGHTS["UNCOVERED_POST"],
                    post=post.index,
                    day=post.day,
                )
            )
            continue

        nurse = nurses_by_id.get(nurse_id)
        if nurse is None:
            violations.append(
                Violation(
                    code="INELIGIBLE_NURSE",
                    message=f"Unknown nurse '{nurse_id}' on {post.label}",
                    weight=HARD_WEIGHTS["INELIGIBLE_NURSE"],
                    post=post.index,
                    day=post.day,
                )
            )
            continue

        cell["filled"] += 1
        filled += 1

        if post.day in nurse.unavailable_days:
            violations.append(
                Violation(
                    code="APPROVED_LEAVE",
                    message=f"{nurse.name} is on approved leave on day {post.day + 1}",
                    weight=HARD_WEIGHTS["APPROVED_LEAVE"],
                    nurse=nurse.id,
                    day=post.day,
                    post=post.index,
                )
            )
        elif not problem.is_eligible(nurse, post):
            reasons: List[str] = []
            if not nurse.works_ward(post.ward):
                reasons.append(f"not rostered to {post.ward}")
            if post.required_skill not in nurse.skills:
                reasons.append(f"missing {post.required_skill} skill")
            if post.requires_charge and not nurse.charge_qualified:
                reasons.append("not charge-qualified")
            violations.append(
                Violation(
                    code="INELIGIBLE_NURSE",
                    message=f"{nurse.name} cannot take {post.label} ({', '.join(reasons)})",
                    weight=HARD_WEIGHTS["INELIGIBLE_NURSE"],
                    nurse=nurse.id,
                    day=post.day,
                    post=post.index,
                )
            )
        else:
            schedule = schedules[nurse.id]
            if schedule[post.day] is not None:
                violations.append(
                    Violation(
                        code="DOUBLE_BOOKING",
                        message=(
                            f"{nurse.name} already works {schedule[post.day]} on day "
                            f"{post.day + 1} and cannot also cover {post.shift}"
                        ),
                        weight=HARD_WEIGHTS["DOUBLE_BOOKING"],
                        nurse=nurse.id,
                        day=post.day,
                        post=post.index,
                    )
                )
            else:
                schedule[post.day] = post.shift
            day_ward_shift[nurse.id].setdefault(str(post.day), []).append(
                {"shift": post.shift, "ward": post.ward, "post": post.index, "slot": post.slot}
            )

    # Per-nurse sequence constraints
    transitions = build_transition_matrix(config.min_rest_hours)
    for nurse in problem.nurses:
        schedule = schedules[nurse.id]
        worked = [shift for shift in schedule if shift is not None]
        total = len(worked)

        if total > min(config.max_shifts_per_nurse, nurse.max_shifts):
            violations.append(
                Violation(
                    code="WORKLOAD_CAP",
                    message=(
                        f"{nurse.name} works {total} shifts, cap is "
                        f"{min(config.max_shifts_per_nurse, nurse.max_shifts)}"
                    ),
                    weight=HARD_WEIGHTS["WORKLOAD_CAP"] * (total - min(config.max_shifts_per_nurse, nurse.max_shifts)),
                    nurse=nurse.id,
                )
            )

        nights = worked.count("NIGHT")
        night_cap = min(config.max_nights_per_nurse, nurse.max_nights)
        if nights > night_cap:
            violations.append(
                Violation(
                    code="NIGHT_CAP",
                    message=f"{nurse.name} works {nights} nights, cap is {night_cap}",
                    weight=HARD_WEIGHTS["NIGHT_CAP"] * (nights - night_cap),
                    nurse=nurse.id,
                )
            )

        weekends = sum(
            1 for day, shift in enumerate(schedule) if shift is not None and problem.is_weekend(day)
        )
        if weekends > config.max_weekend_shifts:
            violations.append(
                Violation(
                    code="WEEKEND_CAP",
                    message=(
                        f"{nurse.name} works {weekends} weekend shifts, cap is "
                        f"{config.max_weekend_shifts}"
                    ),
                    weight=HARD_WEIGHTS["WEEKEND_CAP"] * (weekends - config.max_weekend_shifts),
                    nurse=nurse.id,
                )
            )

        # Rest + consecutive runs
        run = 0
        night_run = 0
        previous: Optional[str] = None
        for day, shift in enumerate(schedule):
            if shift is None:
                run = 0
                night_run = 0
                previous = None
                continue
            run += 1
            if run > config.max_consecutive_days:
                violations.append(
                    Violation(
                        code="EXCESS_CONSECUTIVE_DAYS",
                        message=(
                            f"{nurse.name} works {run} consecutive days (cap "
                            f"{config.max_consecutive_days}) ending day {day + 1}"
                        ),
                        weight=HARD_WEIGHTS["EXCESS_CONSECUTIVE_DAYS"],
                        nurse=nurse.id,
                        day=day,
                    )
                )
                run = 0  # report once per run
            if shift == "NIGHT":
                night_run += 1
                if night_run > config.max_consecutive_nights:
                    violations.append(
                        Violation(
                            code="EXCESS_CONSECUTIVE_NIGHTS",
                            message=(
                                f"{nurse.name} works {night_run} consecutive nights (cap "
                                f"{config.max_consecutive_nights}) ending day {day + 1}"
                            ),
                            weight=HARD_WEIGHTS["EXCESS_CONSECUTIVE_NIGHTS"],
                            nurse=nurse.id,
                            day=day,
                        )
                    )
                    night_run = 0
            else:
                night_run = 0
            if previous is not None:
                hours = rest_hours_between(previous, shift)
                if hours < config.min_rest_hours:
                    violations.append(
                        Violation(
                            code="INSUFFICIENT_REST",
                            message=(
                                f"{nurse.name}: {previous.title()} -> {shift.title()} "
                                f"gives {hours:.0f}h rest (min {config.min_rest_hours}h)"
                            ),
                            weight=HARD_WEIGHTS["INSUFFICIENT_REST"],
                            nurse=nurse.id,
                            day=day,
                            detail={"restHours": hours, "previous": previous, "next": shift},
                        )
                    )
            previous = shift

        # Weekly rest windows
        if days >= 7 and config.min_rest_days_per_7 > 0:
            for start in range(0, days - 6):
                window = schedule[start : start + 7]
                rest_days = sum(1 for shift in window if shift is None)
                if rest_days < config.min_rest_days_per_7:
                    violations.append(
                        Violation(
                            code="WEEKLY_REST",
                            message=(
                                f"{nurse.name} has {rest_days} rest day(s) in days "
                                f"{start + 1}-{start + 7} (min {config.min_rest_days_per_7})"
                            ),
                            weight=HARD_WEIGHTS["WEEKLY_REST"],
                            nurse=nurse.id,
                            day=start,
                        )
                    )

    # Nurse stats + fairness
    stats = build_nurse_stats(problem, schedules)
    fairness = compute_fairness(problem, stats)
    violation_counts: Dict[str, int] = {}
    for violation in violations:
        violation_counts[violation.code] = violation_counts.get(violation.code, 0) + 1

    coverage_matrix = [
        {
            "day": day,
            "ward": ward,
            "shift": shift,
            "required": cell["required"],
            "filled": cell["filled"],
            "missing": cell["missing"],
            "complete": cell["missing"] == 0,
        }
        for (day, ward, shift), cell in sorted(coverage_cells.items())
    ]

    return ValidationReport(
        valid=not violations,
        violations=violations,
        violation_counts=violation_counts,
        coverage={
            "requiredPosts": len(problem.posts),
            "filledPosts": filled,
            "coveragePct": round(100.0 * filled / max(1, len(problem.posts)), 2),
            "cells": coverage_matrix,
        },
        nurse_stats=stats,
        fairness=fairness,
        soft_cost=fairness["softCost"],
        filled_posts=filled,
        required_posts=len(problem.posts),
    )


def build_nurse_stats(
    problem: Problem, schedules: Dict[str, List[Optional[str]]]
) -> List[Dict[str, Any]]:
    stats: List[Dict[str, Any]] = []
    for nurse in problem.nurses:
        schedule = schedules[nurse.id]
        worked_days = [day for day, shift in enumerate(schedule) if shift is not None]
        counts = {
            shift: sum(1 for value in schedule if value == shift) for shift in SHIFT_ORDER
        }
        weekends = sum(1 for day in worked_days if problem.is_weekend(day))
        preferred = sum(
            1
            for day in worked_days
            if schedule[day] in nurse.preferred_shifts
        )
        longest_run = 0
        current = 0
        longest_nights = 0
        current_nights = 0
        for shift in schedule:
            if shift is None:
                current = 0
                current_nights = 0
                continue
            current += 1
            longest_run = max(longest_run, current)
            if shift == "NIGHT":
                current_nights += 1
                longest_nights = max(longest_nights, current_nights)
            else:
                current_nights = 0
        stats.append(
            {
                "id": nurse.id,
                "name": nurse.name,
                "primaryWard": nurse.primary_ward,
                "wards": list(nurse.wards),
                "chargeQualified": nurse.charge_qualified,
                "contract": nurse.contract,
                "total": len(worked_days),
                "morning": counts["MORNING"],
                "evening": counts["EVENING"],
                "night": counts["NIGHT"],
                "weekends": weekends,
                "restDays": problem.days - len(worked_days),
                "longestRun": longest_run,
                "longestNightRun": longest_nights,
                "preferenceMatch": preferred,
                "preferenceRate": round(preferred / max(1, len(worked_days)), 3),
                "maxShifts": min(problem.config.max_shifts_per_nurse, nurse.max_shifts),
                "maxNights": min(problem.config.max_nights_per_nurse, nurse.max_nights),
                "unavailableDays": list(nurse.unavailable_days),
                "schedule": schedule,
            }
        )
    return stats


def _mad(values: Sequence[float], ideal: float) -> float:
    if not values:
        return 0.0
    return sum(abs(value - ideal) for value in values) / len(values)


def compute_fairness(problem: Problem, stats: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Fairness score = 100 - weighted normalised deviation from the ideal share."""

    nurse_count = max(1, len(stats))
    assigned = sum(stat["total"] for stat in stats)
    ideal_total = assigned / nurse_count
    ideal_nights = sum(stat["night"] for stat in stats) / nurse_count
    ideal_weekends = sum(stat["weekends"] for stat in stats) / nurse_count
    preference_total = sum(stat["preferenceMatch"] for stat in stats)

    workload_mad = _mad([stat["total"] for stat in stats], ideal_total)
    night_mad = _mad([stat["night"] for stat in stats], ideal_nights)
    weekend_mad = _mad([stat["weekends"] for stat in stats], ideal_weekends)
    preference_ratio = 1.0 - preference_total / max(1, assigned)

    workload_component = min(1.0, workload_mad / max(ideal_total, 1.0))
    night_component = min(1.0, night_mad / max(ideal_nights, 0.75))
    weekend_component = min(1.0, weekend_mad / max(ideal_weekends, 0.75))
    preference_component = min(1.0, preference_ratio)

    penalty = (
        30.0 * workload_component
        + 45.0 * night_component
        + 15.0 * weekend_component
        + 10.0 * preference_component
    )
    score = max(0.0, min(100.0, 100.0 - penalty))
    night_counts = [stat["night"] for stat in stats]
    weekend_counts = [stat["weekends"] for stat in stats]
    workload_counts = [stat["total"] for stat in stats]

    def spread(values: Sequence[int]) -> int:
        return (max(values) - min(values)) if values else 0

    if score >= 75:
        band = "excellent"
    elif score >= 65:
        band = "good"
    elif score >= 50:
        band = "moderate"
    else:
        band = "poor"

    return {
        "score": round(score, 1),
        "band": band,
        "softCost": round(100.0 - score, 4),
        "preferenceRate": round(1.0 - preference_ratio, 3),
        "components": {
            "workload": round(workload_component, 3),
            "night": round(night_component, 3),
            "weekend": round(weekend_component, 3),
            "preference": round(preference_component, 3),
        },
        "ideal": {
            "shifts": round(ideal_total, 2),
            "nights": round(ideal_nights, 2),
            "weekends": round(ideal_weekends, 2),
        },
        "spread": {
            "workload": spread(workload_counts),
            "nights": spread(night_counts),
            "weekends": spread(weekend_counts),
        },
        "meanAbsoluteDeviation": {
            "workload": round(workload_mad, 3),
            "nights": round(night_mad, 3),
            "weekends": round(weekend_mad, 3),
        },
        "nightDistribution": _histogram(night_counts),
        "weekendDistribution": _histogram(weekend_counts),
        "workloadDistribution": _histogram(workload_counts),
    }


def _histogram(values: Sequence[int]) -> Dict[str, int]:
    histogram: Dict[str, int] = {}
    for value in sorted(values):
        key = str(value)
        histogram[key] = histogram.get(key, 0) + 1
    return histogram


# --------------------------------------------------------------------------- #
# Fast evaluator (used inside hill climbing / GA / simulated annealing)
# --------------------------------------------------------------------------- #
class FastEvaluator:
    """Array-based scorer. ~O(posts + nurses * days) per call, no allocations."""

    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        self.days = problem.days
        self.nurses = problem.nurses
        self.nurse_count = len(self.nurses)
        self.posts = problem.posts
        self.config = problem.config
        self.post_day = [post.day for post in self.posts]
        self.post_shift = [SHIFT_INDEX[post.shift] for post in self.posts]
        self.weekend = [problem.is_weekend(day) for day in range(self.days)]
        self.transitions = build_transition_matrix(self.config.min_rest_hours)
        self.allowed: List[bytearray] = []
        self.eligible: List[List[int]] = []
        for post in self.posts:
            flags = bytearray(self.nurse_count)
            eligible: List[int] = []
            for index, nurse in enumerate(self.nurses):
                if problem.is_eligible(nurse, post):
                    flags[index] = 1
                    eligible.append(index)
            self.allowed.append(flags)
            self.eligible.append(eligible)
        self.posts_by_day: List[List[int]] = [[] for _ in range(self.days)]
        for post in self.posts:
            self.posts_by_day[post.day].append(post.index)
        self.leave = [
            bytearray(1 if day in nurse.unavailable_days else 0 for day in range(self.days))
            for nurse in self.nurses
        ]
        self.preferred = [
            bytearray(
                1 if shift in nurse.preferred_shifts else 0 for shift in SHIFT_ORDER
            )
            for nurse in self.nurses
        ]
        self.max_shifts = [
            min(self.config.max_shifts_per_nurse, nurse.max_shifts) for nurse in self.nurses
        ]
        self.max_nights = [
            min(self.config.max_nights_per_nurse, nurse.max_nights) for nurse in self.nurses
        ]
        self._slot = bytearray(self.nurse_count * self.days)

    # -- scoring ------------------------------------------------------------
    def hard_penalty(self, genes: Sequence[int]) -> int:
        n = self.nurse_count
        d = self.days
        slot = bytearray(n * d)
        work = [0] * n
        night = [0] * n
        weekend = [0] * n
        penalty = 0
        post_day = self.post_day
        post_shift = self.post_shift
        allowed = self.allowed

        for post_index, gene in enumerate(genes):
            if gene < 0:
                penalty += HARD_WEIGHTS["UNCOVERED_POST"]
                continue
            if not allowed[post_index][gene]:
                penalty += HARD_WEIGHTS["INELIGIBLE_NURSE"]
                continue
            offset = gene * d + post_day[post_index]
            shift_index = post_shift[post_index]
            if slot[offset]:
                penalty += HARD_WEIGHTS["DOUBLE_BOOKING"]
                continue
            slot[offset] = shift_index + 1
            work[gene] += 1
            if shift_index == 2:
                night[gene] += 1
            if self.weekend[post_day[post_index]]:
                weekend[gene] += 1

        for index in range(n):
            if work[index] > self.max_shifts[index]:
                penalty += HARD_WEIGHTS["WORKLOAD_CAP"] * (work[index] - self.max_shifts[index])
            if night[index] > self.max_nights[index]:
                penalty += HARD_WEIGHTS["NIGHT_CAP"] * (night[index] - self.max_nights[index])
            if weekend[index] > self.config.max_weekend_shifts:
                penalty += HARD_WEIGHTS["WEEKEND_CAP"] * (
                    weekend[index] - self.config.max_weekend_shifts
                )

        transitions = self.transitions
        max_days = self.config.max_consecutive_days
        max_nights = self.config.max_consecutive_nights
        min_rest = self.config.min_rest_days_per_7
        leave = self.leave
        for index in range(n):
            base = index * d
            leave_flags = leave[index]
            run = 0
            night_run = 0
            previous = 0
            for day in range(d):
                value = slot[base + day]
                if leave_flags[day] and value:
                    penalty += HARD_WEIGHTS["APPROVED_LEAVE"]
                if not value:
                    run = 0
                    night_run = 0
                    previous = 0
                    continue
                run += 1
                if run > max_days:
                    penalty += HARD_WEIGHTS["EXCESS_CONSECUTIVE_DAYS"]
                if value == 3:
                    night_run += 1
                    if night_run > max_nights:
                        penalty += HARD_WEIGHTS["EXCESS_CONSECUTIVE_NIGHTS"]
                else:
                    night_run = 0
                if previous and not transitions[previous - 1][value - 1]:
                    penalty += HARD_WEIGHTS["INSUFFICIENT_REST"]
                previous = value
            if d >= 7 and min_rest > 0:
                worked_window = sum(1 for day in range(7) if slot[base + day])
                for start in range(0, d - 6):
                    if start > 0:
                        if slot[base + start - 1]:
                            worked_window -= 1
                        if slot[base + start + 6]:
                            worked_window += 1
                    if 7 - worked_window < min_rest:
                        penalty += HARD_WEIGHTS["WEEKLY_REST"]
        return penalty

    def quick_fairness(self, genes: Sequence[int]) -> float:
        n = self.nurse_count
        d = self.days
        work = [0] * n
        night = [0] * n
        weekend = [0] * n
        preferred_hits = 0
        assigned = 0
        for post_index, gene in enumerate(genes):
            if gene < 0:
                continue
            assigned += 1
            work[gene] += 1
            shift_index = self.post_shift[post_index]
            if shift_index == 2:
                night[gene] += 1
            if self.weekend[self.post_day[post_index]]:
                weekend[gene] += 1
            if self.preferred[gene][shift_index]:
                preferred_hits += 1
        ideal_total = assigned / max(1, n)
        ideal_night = sum(night) / max(1, n)
        ideal_weekend = sum(weekend) / max(1, n)
        workload_mad = sum(abs(value - ideal_total) for value in work) / max(1, n)
        night_mad = sum(abs(value - ideal_night) for value in night) / max(1, n)
        weekend_mad = sum(abs(value - ideal_weekend) for value in weekend) / max(1, n)
        preference_ratio = 1.0 - preferred_hits / max(1, assigned)
        penalty = (
            30.0 * min(1.0, workload_mad / max(ideal_total, 1.0))
            + 45.0 * min(1.0, night_mad / max(ideal_night, 0.75))
            + 15.0 * min(1.0, weekend_mad / max(ideal_weekend, 0.75))
            + 10.0 * min(1.0, preference_ratio)
        )
        return max(0.0, min(100.0, 100.0 - penalty))

    def objective(self, genes: Sequence[int]) -> Tuple[int, float]:
        hard = self.hard_penalty(genes)
        fairness = self.quick_fairness(genes)
        return hard, round(100.0 - fairness, 4)

    def is_valid(self, genes: Sequence[int]) -> bool:
        return self.hard_penalty(genes) == 0


# --------------------------------------------------------------------------- #
# Conversion helpers
# --------------------------------------------------------------------------- #
def genes_from_assignment(problem: Problem, assignment: Dict[int, Optional[str]]) -> List[int]:
    index = {nurse.id: i for i, nurse in enumerate(problem.nurses)}
    return [index.get(assignment.get(post.index) or "", -1) for post in problem.posts]


def assignment_from_genes(problem: Problem, genes: Sequence[int]) -> Dict[int, str]:
    assignment: Dict[int, str] = {}
    for post, gene in zip(problem.posts, genes):
        if gene is not None and 0 <= gene < len(problem.nurses):
            assignment[post.index] = problem.nurses[gene].id
    return assignment
