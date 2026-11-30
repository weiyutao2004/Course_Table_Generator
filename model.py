"""Courses and the week-specific arrangements that belong to them."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class Session:
    weeks: List[Tuple[int, int]]
    periods: List[Tuple[int, int, int]]
    classroom: str = ""
    teacher: str = ""

    def to_dict(self) -> dict:
        result = {
            "weeks": [list(week) for week in self.weeks],
            "periods": [list(period) for period in self.periods],
            "classroom": self.classroom,
        }
        if self.teacher:
            result["teacher"] = self.teacher
        return result


@dataclass
class Course:
    course_name: str
    teacher: str
    credits: float
    weeks: List[Tuple[int, int]] = field(default_factory=list)
    periods: List[Tuple[int, int, int]] = field(default_factory=list)
    nature: str = ""
    classroom: str = ""
    id: int = 0
    sessions: Optional[List[Session]] = None

    def arrangements(self, week=None):
        sources = self.sessions
        if sources is None:
            sources = [Session(self.weeks, self.periods, self.classroom)]
        if week is None:
            return sources
        return [session for session in sources
                if any(start <= week <= end for start, end in session.weeks)]

    def slots(self, week=None):
        """Yield each distinct weekday, period range, classroom and teacher."""
        return iter(dict.fromkeys(
            (day, start, end, session.classroom, session.teacher or self.teacher)
            for session in self.arrangements(week)
            for day, start, end in session.periods
        ))

    def is_week_active(self, week: int) -> bool:
        return bool(self.arrangements(week))

    def get_periods_for_day(self, weekday: int, week=None) -> List[Tuple[int, int]]:
        return list(dict.fromkeys((s, e) for wd, s, e, _, _ in self.slots(week) if wd == weekday))

    def has_period(self, weekday: int, period: int, week=None) -> bool:
        return any(start <= period <= end for start, end in self.get_periods_for_day(weekday, week))

    def to_dict(self) -> dict:
        return {
            "course_name": self.course_name,
            "teacher": self.teacher,
            "credits": self.credits,
            "nature": self.nature,
            "id": self.id,
            "sessions": [session.to_dict() for session in self.arrangements()],
        }

    @classmethod
    def from_dict(cls, data: dict) -> Course:
        def read_session(row):
            if not isinstance(row, dict):
                raise ValueError("上课安排必须是对象")
            return Session(
                [tuple(week) for week in row.get("weeks", [])],
                [tuple(period) for period in row.get("periods", [])],
                row.get("classroom", ""),
                row.get("teacher", ""),
            )

        if not isinstance(data, dict):
            raise ValueError("课程必须是对象")
        sessions = None
        if "sessions" in data:
            if not isinstance(data["sessions"], list):
                raise ValueError("sessions 必须是数组")
            sessions = [read_session(row) for row in data["sessions"]]
        legacy = read_session(data) if sessions is None else Session([], [])
        return cls(
            data.get("course_name", ""), data.get("teacher", ""), data.get("credits", 0.0),
            legacy.weeks, legacy.periods, data.get("nature", ""), legacy.classroom,
            data.get("id", 0), sessions,
        )
