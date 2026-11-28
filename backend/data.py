"""Deterministic seed instance for the rostering engine.

The instance models a small hospital with three wards (ICU, Emergency,
Pediatrics), 27 nurses, three shifts per day and a 14-day cycle. It is sized so
that a *feasible* roster exists (all hard constraints satisfiable with ~70%
labour utilisation), which lets the benchmark compare algorithms on feasibility
quality rather than on an impossible instance.
"""

from __future__ import annotations

import random
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .models import (
    ConstraintConfig,
    Nurse,
    Problem,
    Ward,
    build_posts,
)

DEFAULT_CYCLE_START = date(2026, 3, 2)  # a Monday

WARDS: Tuple[Ward, ...] = (
    Ward(
        code="ICU",
        name="Intensive Care",
        required_skill="ICU",
        staffing={"MORNING": 2, "EVENING": 1, "NIGHT": 1},
        charge_shift="MORNING",
        beds=12,
        color="#0ea5e9",
        description="Critical care; every shift needs a charge-qualified nurse on days.",
    ),
    Ward(
        code="ER",
        name="Emergency",
        required_skill="EMERGENCY",
        staffing={"MORNING": 2, "EVENING": 1, "NIGHT": 1},
        charge_shift="MORNING",
        beds=18,
        color="#f97316",
        description="24/7 emergency intake with a dedicated night nurse.",
    ),
    Ward(
        code="PEDS",
        name="Pediatrics",
        required_skill="PEDIATRIC",
        staffing={"MORNING": 1, "EVENING": 1, "NIGHT": 1},
        charge_shift="MORNING",
        beds=14,
        color="#8b5cf6",
        description="Paediatric inpatient unit; night cover required.",
    ),
)

# name, primary ward, extra wards, extra clinical skills, charge, max shifts,
# max nights, seniority, preferred shifts, contract
_SPECS: Tuple[Tuple[str, str, Sequence[str], Sequence[str], bool, int, int, int, Sequence[str], str], ...] = (
    ("Aisha Rahman", "ICU", (), (), True, 8, 3, 14, ("MORNING", "EVENING"), "Charge nurse - 36h"),
    ("Daniel Okafor", "ICU", (), (), True, 8, 3, 11, ("EVENING", "NIGHT"), "Charge nurse - 36h"),
    ("Mei-Lin Chen", "ICU", (), (), True, 8, 2, 9, ("MORNING", "EVENING"), "Senior nurse - 36h"),
    ("Sofia Alvarez", "ICU", (), (), True, 7, 3, 8, ("EVENING", "NIGHT"), "Part-time 28h"),
    ("Tomas Silva", "ICU", (), (), False, 8, 3, 5, ("MORNING", "EVENING"), "Staff nurse - 36h"),
    ("Grace Mwangi", "ICU", (), (), False, 8, 3, 6, ("MORNING", "NIGHT"), "Staff nurse - 36h"),
    ("Ravi Patel", "ICU", (), (), False, 8, 2, 4, ("EVENING", "NIGHT"), "Staff nurse - 36h"),
    ("Elena Petrova", "ICU", (), (), False, 7, 3, 7, ("MORNING", "EVENING"), "Part-time 28h"),
    ("Jonah Kim", "ICU", ("ER",), ("EMERGENCY",), False, 8, 3, 5, ("NIGHT", "MORNING"), "Dual-ward ICU/ER"),
    ("Nadia Haddad", "ER", (), (), True, 8, 3, 13, ("MORNING", "EVENING"), "Charge nurse - 36h"),
    ("Liam O'Connor", "ER", (), (), True, 8, 2, 10, ("EVENING", "NIGHT"), "Charge nurse - 36h"),
    ("Fatima Al-Sayed", "ER", (), (), True, 8, 3, 8, ("MORNING", "EVENING"), "Senior nurse - 36h"),
    ("Marco Rossi", "ER", (), (), True, 7, 3, 7, ("EVENING", "NIGHT"), "Senior nurse - 36h"),
    ("Chloe Dubois", "ER", (), (), False, 8, 3, 4, ("MORNING", "NIGHT"), "Staff nurse - 36h"),
    ("Samuel Adeyemi", "ER", (), (), False, 8, 2, 6, ("EVENING", "NIGHT"), "Staff nurse - 36h"),
    ("Hana Sato", "ER", (), (), False, 7, 3, 5, ("MORNING", "EVENING"), "Staff nurse - 36h"),
    ("Victor Ndlovu", "ER", (), (), False, 8, 3, 3, ("NIGHT", "MORNING"), "Staff nurse - 36h"),
    ("Priya Sharma", "ER", ("ICU",), ("ICU",), False, 8, 3, 9, ("MORNING", "EVENING"), "Dual-ward ER/ICU"),
    ("Isabella Moreau", "PEDS", (), (), True, 8, 3, 15, ("MORNING", "EVENING"), "Charge nurse - 36h"),
    ("Yuki Tanaka", "PEDS", (), (), True, 8, 2, 10, ("EVENING", "NIGHT"), "Charge nurse - 36h"),
    ("Amara Obi", "PEDS", (), (), True, 7, 3, 8, ("MORNING", "EVENING"), "Senior nurse - 28h"),
    ("Lucas Meyer", "PEDS", (), (), False, 8, 3, 4, ("EVENING", "NIGHT"), "Staff nurse - 36h"),
    ("Zara Hussain", "PEDS", (), (), False, 8, 3, 6, ("MORNING", "NIGHT"), "Staff nurse - 36h"),
    ("Noah Bergstrom", "PEDS", (), (), False, 8, 2, 5, ("MORNING", "EVENING"), "Staff nurse - 36h"),
    ("Lucia Ferreira", "PEDS", (), (), False, 7, 3, 7, ("EVENING", "NIGHT"), "Staff nurse - 28h"),
    ("Omar Farouk", "PEDS", ("ER",), ("EMERGENCY",), False, 8, 3, 5, ("NIGHT", "MORNING"), "Dual-ward PEDS/ER"),
    ("Hannah Weber", "PEDS", (), (), False, 8, 3, 4, ("MORNING", "NIGHT"), "Staff nurse - 36h"),
)

_SKILL_FOR_WARD: Dict[str, str] = {ward.code: ward.required_skill for ward in WARDS}


def _unavailable_days(index: int, days: int, rng: random.Random) -> Tuple[int, ...]:
    """Deterministic approved leave: 1-2 non-weekend-biased days per nurse."""

    first = (index * 5 + 2) % days
    leave = {first}
    if index % 4 == 0:
        leave.add((first + 5) % days)
    if index % 7 == 3:
        leave.add((first + 9) % days)
    # Never let randomness remove the last bit of slack.
    return tuple(sorted(day % days for day in leave))


def build_nurses(days: int = 14, seed: int = 7) -> List[Nurse]:
    rng = random.Random(seed)
    nurses: List[Nurse] = []
    for index, spec in enumerate(_SPECS):
        (
            name,
            primary,
            extra_wards,
            extra_skills,
            charge,
            max_shifts,
            max_nights,
            seniority,
            preferred,
            contract,
        ) = spec
        wards = (primary, *extra_wards)
        skills = tuple(dict.fromkeys((_SKILL_FOR_WARD[ward] for ward in wards)))
        skills = tuple(dict.fromkeys((*skills, *extra_skills)))
        if charge:
            skills = tuple(dict.fromkeys((*skills, "CHARGE")))
        nurse = Nurse(
            id=f"N{index + 1:02d}",
            name=name,
            primary_ward=primary,
            wards=wards,
            skills=skills,
            charge_qualified=charge,
            max_shifts=max_shifts,
            max_nights=max_nights,
            unavailable_days=_unavailable_days(index, days, rng),
            preferred_shifts=tuple(preferred),
            seniority=seniority,
            contract=contract,
        )
        nurses.append(nurse)
    return nurses


def build_problem(
    config: Optional[ConstraintConfig] = None,
    cycle_start: Optional[date] = None,
    seed: int = 7,
) -> Problem:
    config = config or ConstraintConfig()
    start = cycle_start or DEFAULT_CYCLE_START
    nurses = build_nurses(config.days, seed)
    posts = build_posts(WARDS, config.days)
    return Problem(
        nurses=nurses,
        wards=list(WARDS),
        config=config,
        cycle_start=start,
        posts=posts,
    )


def instance_summary(problem: Problem) -> Dict[str, Any]:
    """Aggregate instance statistics used by the API / UI."""

    nurses = problem.nurses
    ward_capacity: Dict[str, Dict[str, int]] = {}
    for ward in problem.wards:
        eligible = [
            n
            for n in nurses
            if n.works_ward(ward.code) and ward.required_skill in n.skills
        ]
        ward_capacity[ward.code] = {
            "eligibleNurses": len(eligible),
            "capacityShifts": sum(n.max_shifts for n in eligible),
            "demandShifts": ward.posts_per_day * problem.days,
        }
    return {
        "nurses": len(nurses),
        "chargeQualified": sum(1 for n in nurses if n.charge_qualified),
        "nursesWithLeave": sum(1 for n in nurses if n.unavailable_days),
        "totalPosts": len(problem.posts),
        "labourCapacity": sum(n.max_shifts for n in nurses),
        "wardCapacity": ward_capacity,
        "utilisation": round(len(problem.posts) / max(1, sum(n.max_shifts for n in nurses)), 3),
    }
