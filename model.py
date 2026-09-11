"""
model.py
========
数据模型层：定义课程（Course）数据结构。

课程对象包含以下字段：
    - course_name : 课程名称
    - teacher     : 教师姓名
    - credits     : 学分
    - weeks       : 周数范围， List[Tuple[int, int]]，例如 [(2, 11)] 表示第 2~11 周
    - periods     : 节次， List[Tuple[int, int, int]]，例如 [(1, 3, 4)] 表示周二 3~4 节
                    元组格式为 (weekday, start_period, end_period)
                    weekday: 0=周一 … 6=周日
    - classroom   : 教室
    - id          : 唯一标识（可选，默认 0）

作者：Cline
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Tuple


@dataclass
class Course:
    """课程数据模型。"""

    course_name: str
    teacher: str
    credits: float
    weeks: List[Tuple[int, int]] = field(default_factory=list)
    periods: List[Tuple[int, int, int]] = field(default_factory=list)
    nature: str = ""  # 课程性质，例如 学位课、一般选修课
    classroom: str = ""
    id: int = 0

    # ------------------------------------------------------------------
    # 业务方法
    # ------------------------------------------------------------------

    def is_week_active(self, week: int) -> bool:
        """
        检查该课程在第 *week* 周是否上课。

        Args:
            week: 目标周数（1-based）

        Returns:
            True 表示该周课程有课，False 表示不上课。
        """
        for start, end in self.weeks:
            if start <= week <= end:
                return True
        return False

    def get_periods_for_day(self, weekday: int) -> List[Tuple[int, int]]:
        """
        获取指定星期几的上课节次。

        Args:
            weekday: 0=周一 … 6=周日

        Returns:
            List[Tuple[int, int]] — 每个元素为 (start_period, end_period)
        """
        return [(s, e) for wd, s, e in self.periods if wd == weekday]

    def has_period(self, weekday: int, period: int) -> bool:
        """
        检查该课程是否在指定星期几的指定节次上课。

        Args:
            weekday: 0=周一 … 6=周日
            period:  节次数（1-based）

        Returns:
            True 表示该时段有课。
        """
        for wd, s, e in self.periods:
            if wd == weekday and s <= period <= e:
                return True
        return False

    # ------------------------------------------------------------------
    # 序列化 / 反序列化
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        """将 Course 对象序列化为字典（用于 JSON 存储）。"""
        return {
            "course_name": self.course_name,
            "teacher": self.teacher,
            "credits": self.credits,
            "weeks": [list(w) for w in self.weeks],
            "periods": [list(p) for p in self.periods],
            "nature": self.nature,
            "classroom": self.classroom,
            "id": self.id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Course:
        """从字典反序列化为 Course 对象。"""
        return cls(
            course_name=d.get("course_name", ""),
            teacher=d.get("teacher", ""),
            credits=d.get("credits", 0.0),
            weeks=[tuple(w) for w in d.get("weeks", [])],
            periods=[tuple(p) for p in d.get("periods", [])],
            nature=d.get("nature", ""),
            classroom=d.get("classroom", ""),
            id=d.get("id", 0),
        )

    def __str__(self) -> str:
        return (
            f"Course(name={self.course_name}, teacher={self.teacher}, "
            f"credits={self.credits}, weeks={self.weeks}, "
            f"periods={self.periods}, classroom={self.classroom})"
        )