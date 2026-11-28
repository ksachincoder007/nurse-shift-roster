"""Domain model for the nurse rostering problem.

A roster cycle is `days` consecutive days (default 14). Each day is split into
three 8-hour shifts. Every (day, ward, shift) pair generates one or more *posts*
that must be filled by exactly one nurse. Posts are the CSP variables; nurses
are the values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

SHIFT_ORDER: Tuple[str, str, str] = ("MORNING", "EVENING", "NIGHT")
SHIFT_INDEX: Dict[str, int] = {name: i for i, name in enumerate(SHIFT_ORDER)}
SHIFT_CODE: Dict[str, str] = {"MORNING": "M", "EVENING": "E", "NIGHT": "N"}
SHIFT_START_HOUR: Dict[str, float] = {"MORNING": 6.0, "EVENING": 14.0, "NIGHT": 22.0}
SHIFT_HOURS = 8.0
SHIFT_WINDOW: Dict[str, str] = {
    "MORNING": "06:00-14:00",
    "EVENING": "14:00-22:00",
    "NIGHT": "22:00-06:00",
}
SHIFT_COLOR: Dict[str, str] = {
    "MORNING": "#f59e0b",
    "EVENING": "#6366f1",
    "NIGHT": "#0ea5e9",
}
WEEKDAY_NAMES: Tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
CLINICAL_SKILLS: Tuple[str, ...] = ("ICU", "EMERGENCY", "PEDIATRIC", "CHARGE")


# --------------------------------------------------------------------------- #
# Static definitions
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Ward:
    """A hospital ward with its per-shift minimum staffing requirement."""

    code: str
    name: str
    required_skill: str
    staffing: Dict[str, int]
    charge_shift: str
    beds: int
    color: str
    description: str = ""

    @property
    def posts_per_day(self) -> int:
        return sum(self.staffing.get(shift, 0) for shift in SHIFT_ORDER)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "requiredSkill": self.required_skill,
            "staffing": {shift: self.staffing.get(shift, 0) for shift in SHIFT_ORDER},
            "chargeShift": self.charge_shift,
            "beds": self.beds,
            "color": self.color,
            "description": self.description,
            "postsPerDay": self.posts_per_day,
        }


@dataclass(frozen=True)
class Nurse:
    """An employee that can be assigned to posts."""

    id: str
    name: str
    primary_ward: str
    wards: Tuple[str, ...]
    skills: Tuple[str, ...]
    charge_qualified: bool
    max_shifts: int
    max_nights: int
    unavailable_days: Tuple[int, ...] = ()
    preferred_shifts: Tuple[str, ...] = SHIFT_ORDER
    seniority: int = 5
    contract: str = "Full-time 36h"
    avatar: str = ""

    def works_ward(self, ward: str) -> bool:
        return ward in self.wards

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "primaryWard": self.primary_ward,
            "wards": list(self.wards),
            "skills": list(self.skills),
            "chargeQualified": self.charge_qualified,
            "maxShifts": self.max_shifts,
            "maxNights": self.max_nights,
            "unavailableDays": list(self.unavailable_days),
            "preferredShifts": list(self.preferred_shifts),
            "seniority": self.seniority,
            "contract": self.contract,
            "initials": self.avatar
            or "".join(part[0] for part in self.name.split()[:2]).upper(),
        }


@dataclass
class ConstraintConfig:
    """Labour-law / policy knobs. All are exposed through the API."""

    days: int = 14
    max_consecutive_nights: int = 3
    max_consecutive_days: int = 5
    min_rest_hours: int = 11
    max_shifts_per_nurse: int = 8
    max_nights_per_nurse: int = 3
    min_rest_days_per_7: int = 1
    max_weekend_shifts: int = 4
    time_limit_ms: int = 12000

    def to_dict(self) -> Dict[str, Any]:
        return {
            "days": self.days,
            "maxConsecutiveNights": self.max_consecutive_nights,
            "maxConsecutiveDays": self.max_consecutive_days,
            "minRestHours": self.min_rest_hours,
            "maxShiftsPerNurse": self.max_shifts_per_nurse,
            "maxNightsPerNurse": self.max_nights_per_nurse,
            "minRestDaysPer7": self.min_rest_days_per_7,
            "maxWeekendShifts": self.max_weekend_shifts,
            "timeLimitMs": self.time_limit_ms,
        }

    @classmethod
    def from_dict(cls, overrides: Optional[Dict[str, Any]]) -> "ConstraintConfig":
        config = cls()
        if not overrides:
            return config
        mapping = {
            "days": ("days", int),
            "maxConsecutiveNights": ("max_consecutive_nights", int),
            "max_consecutive_nights": ("max_consecutive_nights", int),
            "maxConsecutiveDays": ("max_consecutive_days", int),
            "max_consecutive_days": ("max_consecutive_days", int),
            "minRestHours": ("min_rest_hours", int),
            "min_rest_hours": ("min_rest_hours", int),
            "maxShiftsPerNurse": ("max_shifts_per_nurse", int),
            "max_shifts_per_nurse": ("max_shifts_per_nurse", int),
            "maxNightsPerNurse": ("max_nights_per_nurse", int),
            "max_nights_per_nurse": ("max_nights_per_nurse", int),
            "minRestDaysPer7": ("min_rest_days_per_7", int),
            "min_rest_days_per_7": ("min_rest_days_per_7", int),
            "maxWeekendShifts": ("max_weekend_shifts", int),
            "max_weekend_shifts": ("max_weekend_shifts", int),
            "timeLimitMs": ("time_limit_ms", int),
            "time_limit_ms": ("time_limit_ms", int),
        }
        for key, value in overrides.items():
            if value is None or key not in mapping:
                continue
            attr, caster = mapping[key]
            try:
                setattr(config, attr, caster(value))
            except (TypeError, ValueError):
                continue
        config.days = max(7, min(28, config.days))
        config.max_consecutive_nights = max(1, config.max_consecutive_nights)
        config.max_consecutive_days = max(2, config.max_consecutive_days)
        config.min_rest_hours = max(0, config.min_rest_hours)
        config.max_shifts_per_nurse = max(1, config.max_shifts_per_nurse)
        config.max_nights_per_nurse = max(1, config.max_nights_per_nurse)
        config.max_weekend_shifts = max(1, config.max_weekend_shifts)
        config.time_limit_ms = max(500, min(60000, config.time_limit_ms))
        return config


@dataclass(frozen=True)
class Post:
    """A single unit of work that must be covered by exactly one nurse."""

    index: int
    day: int
    shift: str
    ward: str
    slot: int
    required_skill: str
    requires_charge: bool = False

    @property
    def label(self) -> str:
        tag = "charge" if self.requires_charge else "staff"
        return f"D{self.day + 1:02d} {self.ward} {self.shift.title()} {tag}#{self.slot + 1}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "day": self.day,
            "shift": self.shift,
            "ward": self.ward,
            "slot": self.slot,
            "requiredSkill": self.required_skill,
            "requiresCharge": self.requires_charge,
            "label": self.label,
        }


@dataclass
class Problem:
    """A complete, immutable roster instance."""

    nurses: List[Nurse]
    wards: List[Ward]
    config: ConstraintConfig
    cycle_start: date
    posts: List[Post] = field(default_factory=list)

    # -- construction helpers ------------------------------------------------
    def __post_init__(self) -> None:
        if not self.posts:
            self.posts = build_posts(self.wards, self.config.days)

    @property
    def days(self) -> int:
        return self.config.days

    @property
    def nurse_index(self) -> Dict[str, int]:
        return {nurse.id: idx for idx, nurse in enumerate(self.nurses)}

    @property
    def ward_map(self) -> Dict[str, Ward]:
        return {ward.code: ward for ward in self.wards}

    def is_weekend(self, day: int) -> bool:
        return (self.cycle_start + timedelta(days=day)).weekday() >= 5

    def day_date(self, day: int) -> date:
        return self.cycle_start + timedelta(days=day)

    def day_name(self, day: int) -> str:
        return WEEKDAY_NAMES[self.day_date(day).weekday()]

    def posts_by_key(self) -> Dict[Tuple[int, str, str, int], Post]:
        return {(p.day, p.ward, p.shift, p.slot): p for p in self.posts}

    def is_eligible(self, nurse: Nurse, post: Post) -> bool:
        if post.ward not in nurse.wards:
            return False
        if post.required_skill not in nurse.skills:
            return False
        if post.requires_charge and not nurse.charge_qualified:
            return False
        if post.day in nurse.unavailable_days:
            return False
        return True

    # -- serialization -------------------------------------------------------
    def to_public_dict(self) -> Dict[str, Any]:
        total_posts = len(self.posts)
        return {
            "cycleStart": self.cycle_start.isoformat(),
            "cycleEnd": self.day_date(self.days - 1).isoformat(),
            "days": self.days,
            "shifts": [
                {
                    "code": shift,
                    "short": SHIFT_CODE[shift],
                    "window": SHIFT_WINDOW[shift],
                    "color": SHIFT_COLOR[shift],
                    "hours": SHIFT_HOURS,
                    "startHour": SHIFT_START_HOUR[shift],
                }
                for shift in SHIFT_ORDER
            ],
            "wards": [ward.to_dict() for ward in self.wards],
            "nurses": [nurse.to_dict() for nurse in self.nurses],
            "config": self.config.to_dict(),
            "stats": {
                "nurseCount": len(self.nurses),
                "wardCount": len(self.wards),
                "postCount": total_posts,
                "totalHours": int(total_posts * SHIFT_HOURS),
                "requiredNursesPerDay": total_posts // self.days,
                "weekendDays": [d for d in range(self.days) if self.is_weekend(d)],
            },
            "posts": [post.to_dict() for post in self.posts],
        }


def build_posts(wards: Sequence[Ward], days: int) -> List[Post]:
    """Expand ward staffing requirements into concrete CSP variables."""

    posts: List[Post] = []
    index = 0
    for day in range(days):
        for shift in SHIFT_ORDER:
            for ward in wards:
                required = ward.staffing.get(shift, 0)
                for slot in range(required):
                    posts.append(
                        Post(
                            index=index,
                            day=day,
                            shift=shift,
                            ward=ward.code,
                            slot=slot,
                            required_skill=ward.required_skill,
                            requires_charge=(shift == ward.charge_shift and slot == 0),
                        )
                    )
                    index += 1
    return posts
