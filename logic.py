"""
logic.py
========
逻辑层：解析输入字符串、生成课表、管理课程集合、检查课前提醒。

该模块不依赖 GUI，便于单元测试和复用。

作者：Cline
"""

from __future__ import annotations

import datetime
import re
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from model import Course

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 星期名称映射（中文 → 0-based 索引）
WEEKDAY_NAMES_CN: List[str] = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 英文缩写映射
WEEKDAY_MAP_EN: Dict[str, int] = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3,
    "fri": 4, "sat": 5, "sun": 6,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

# 节次数 → (开始时间, 结束时间) 映射（根据实际课程时间表）
PERIOD_TIMES: Dict[int, Tuple[str, str]] = {
    1:  ("08:00", "08:45"),
    2:  ("08:55", "09:40"),
    3:  ("10:00", "10:45"),
    4:  ("10:55", "11:40"),
    5:  ("13:30", "14:15"),
    6:  ("14:25", "15:10"),
    7:  ("15:20", "16:05"),
    8:  ("16:15", "17:00"),
    9:  ("18:00", "18:45"),
    10: ("18:55", "19:40"),
    11: ("19:50", "20:35"),
    12: ("20:45", "21:30"),
}

NUM_PERIODS = 12  # 最大节数


# ---------------------------------------------------------------------------
# 解析函数
# ---------------------------------------------------------------------------

def parse_week_range(weeks_str: str) -> List[Tuple[int, int]]:
    """
    解析周数范围字符串为区间列表。

    支持格式：
        "2-11"            → [(2, 11)]
        "1,3,5"           → [(1, 1), (3, 3), (5, 5)]
        "1-3,5-7,9"       → [(1, 3), (5, 7), (9, 9)]
        "2-11周"          → [(2, 11)]  （自动忽略后缀）

    Raises:
        ValueError: 当解析失败时
    """
    if not weeks_str or not weeks_str.strip():
        return []

    cleaned = weeks_str.strip().rstrip("周").strip()
    result: List[Tuple[int, int]] = []
    parts = [p.strip() for p in re.split(r"[,，]", cleaned) if p.strip()]

    for part in parts:
        match = re.fullmatch(r"([0-9]+)\s*(?:-\s*([0-9]+))?", part.rstrip("周").strip())
        if not match:
            raise ValueError(f"无效的周数范围：{part}")
        start = int(match[1])
        end = int(match[2] or match[1])
        if not 1 <= start <= end:
            raise ValueError(f"周数必须从 1 开始，起始周不能晚于结束周：{part}")
        result.append((start, end))

    return result


def parse_periods(periods_str: str) -> List[Tuple[int, int, int]]:
    """解析周二3-4节、Tue 3-4 或 2 3-4 等格式。"""
    result = []
    for part in re.split(r"[,，]", periods_str):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(
            r"(周[一二三四五六日天]|[a-zA-Z]+|[1-7](?=\s))\s*"
            r"([0-9]+)(?:\s*-\s*([0-9]+))?\s*节?", part
        )
        if not match:
            raise ValueError(f"无效的星期或节次：{part}")
        day, first, last = match.groups()
        day = day.replace("周天", "周日")
        if day in WEEKDAY_NAMES_CN:
            weekday = WEEKDAY_NAMES_CN.index(day)
        elif day.isdigit():
            weekday = int(day) - 1
        elif day.lower() in WEEKDAY_MAP_EN:
            weekday = WEEKDAY_MAP_EN[day.lower()]
        else:
            raise ValueError(f"无效的星期：{day}")
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= NUM_PERIODS:
            raise ValueError(f"节次必须在 1–{NUM_PERIODS} 之间，起始节不能晚于结束节：{part}")
        result.append((weekday, start, end))
    return result


def validate_course(course: Course) -> None:
    """Validate a complete course from any input format before it enters the app."""
    if not isinstance(course.course_name, str) or not course.course_name.strip():
        raise ValueError("请输入课程名")
    if any(not isinstance(value, str) for value in (course.teacher, course.nature)):
        raise ValueError("教师及课程性质必须是文本")
    if type(course.credits) not in (int, float) or not math.isfinite(course.credits) or course.credits < 0:
        raise ValueError("学分必须是非负数字")
    if type(course.id) is not int or course.id < 0:
        raise ValueError("课程 ID 必须是非负整数")
    if not course.arrangements():
        raise ValueError("请输入至少一条上课安排")
    for index, session in enumerate(course.arrangements(), 1):
        if (not session.weeks or any(
            len(pair) != 2 or any(type(value) is not int for value in pair)
            or not 1 <= pair[0] <= pair[1] for pair in session.weeks
        )):
            raise ValueError(f"上课安排 {index} 的周数范围无效")
        if (not session.periods or any(
            len(slot) != 3 or any(type(value) is not int for value in slot)
            or not (0 <= slot[0] <= 6 and 1 <= slot[1] <= slot[2] <= NUM_PERIODS)
            for slot in session.periods
        )):
            raise ValueError(f"上课安排 {index} 的星期或节次无效")
        if not isinstance(session.classroom, str) or not isinstance(session.teacher, str):
            raise ValueError(f"上课安排 {index} 的教室及教师必须是文本")


def validate_period_times(rows) -> Dict[int, Tuple[str, str]]:
    """Validate the full timetable in period order."""
    if not isinstance(rows, (list, tuple)) or len(rows) != NUM_PERIODS:
        raise ValueError(f"请设置全部 {NUM_PERIODS} 节的作息时间")
    times = {}
    previous_end = "00:00"
    for period, row in enumerate(rows, 1):
        if not isinstance(row, (list, tuple)) or len(row) != 2 or any(
            not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value)
            for value in row
        ):
            raise ValueError(f"第 {period} 节请使用 HH:MM 格式")
        start, end = row
        if start >= end or start < previous_end:
            raise ValueError(f"第 {period} 节开始时间必须早于结束时间，且各节不能重叠")
        times[period] = (start, end)
        previous_end = end
    return times


# ---------------------------------------------------------------------------
# 格式化函数
# ---------------------------------------------------------------------------

def format_week_range(weeks: List[Tuple[int, int]]) -> str:
    """将区间列表格式化为字符串，如 [(2, 11)] → "2-11"。"""
    if not weeks:
        return ""
    parts = []
    for start, end in weeks:
        if start == end:
            parts.append(str(start))
        else:
            parts.append(f"{start}-{end}")
    return ",".join(parts)


def format_periods(periods: List[Tuple[int, int, int]]) -> str:
    """将 (weekday, start, end) 列表格式化为字符串。"""
    if not periods:
        return ""
    parts = []
    for weekday, start, end in periods:
        day_name = WEEKDAY_NAMES_CN[weekday]
        if start == end:
            parts.append(f"{day_name}{start}节")
        else:
            parts.append(f"{day_name}{start}-{end}节")
    return ",".join(parts)


# ---------------------------------------------------------------------------
# 课表生成
# ---------------------------------------------------------------------------

def generate_schedule(
    courses: List[Course],
    week: int,
    num_days: int = 7,
    num_periods: int = NUM_PERIODS,
) -> Dict[int, Dict[int, List[Course]]]:
    """
    为指定周数生成课表。

    返回结构：dict[weekday][period] → List[Course]
        weekday: 0=周一 … 6=周日
        period:  1..num_periods
    """
    schedule: Dict[int, Dict[int, List[Course]]] = {
        d: {p: [] for p in range(1, num_periods + 1)}
        for d in range(num_days)
    }

    for course in courses:
        for weekday, start, end, _, _ in course.slots(week):
            if not 0 <= weekday < num_days:
                continue
            for period in range(max(1, start), min(num_periods, end) + 1):
                if course not in schedule[weekday][period]:
                    schedule[weekday][period].append(course)

    return schedule


# ---------------------------------------------------------------------------
# 课程时间冲突检测
# ---------------------------------------------------------------------------

def weeks_overlap(weeks_a: List[Tuple[int, int]],
                  weeks_b: List[Tuple[int, int]]) -> bool:
    """判断两组周数区间是否存在重叠（至少一个共同上课周）。"""
    for sa, ea in weeks_a:
        for sb, eb in weeks_b:
            if sa <= eb and sb <= ea:
                return True
    return False


def _conflict_slots(course, other):
    """Yield (weekday, start, end, first week, last week) for actual overlaps."""
    for first in course.arrangements():
        for second in other.arrangements():
            for a_start, a_end in first.weeks:
                for b_start, b_end in second.weeks:
                    first_week = max(a_start, b_start)
                    last_week = min(a_end, b_end)
                    if first_week > last_week:
                        continue
                    for day, start, end in first.periods:
                        for other_day, other_start, other_end in second.periods:
                            left, right = max(start, other_start), min(end, other_end)
                            if day == other_day and left <= right:
                                yield day, left, right, first_week, last_week


def find_conflicts(course, existing_courses):
    """Return existing courses and their overlapping weekday/period ranges."""
    conflicts = []
    for other in existing_courses:
        if other is course or (course.id and course.id == other.id):
            continue
        slots = sorted({overlap[:3] for overlap in _conflict_slots(course, other)})
        if slots:
            conflicts.append((other, slots))
    return conflicts


def format_conflict_message(course, conflicts):
    lines = []
    for other, _ in conflicts:
        details = []
        for day, start, end, first, last in sorted(set(_conflict_slots(course, other))):
            weeks = format_week_range([(first, last)])
            periods = format_periods([(day, start, end)])
            details.append(f"第 {weeks} 周 {periods}")
        lines.append(f"「{course.course_name}」与「{other.course_name}」：{'、'.join(details)}")
    return "\n".join(lines)


# 默认学期起始日期（第 1 周所在周的周一之前的起始日）
DEFAULT_TERM_START = datetime.date(2024, 2, 26)


def parse_date_str(s: str) -> Optional[datetime.date]:
    """解析日期字符串。

    支持格式：YYYY-MM-DD、YYYY/M/D、YYYY.M.D、YYYYMMDD。
    （年、月、日不要求补零，如 2024/2/6 也可。）

    Returns:
        解析成功返回 date，失败返回 None。
    """
    if not s or not s.strip():
        return None
    s = s.strip().replace("/", "-").replace(".", "-")
    # 兼容 YYYYMMDD
    if re.fullmatch(r"\d{8}", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    parts = s.split("-")
    if len(parts) != 3:
        return None
    try:
        year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
        return datetime.date(year, month, day)
    except (ValueError, TypeError):
        return None


def _align_monday(d: datetime.date) -> datetime.date:
    """返回包含 d 的那一周的周一。"""
    return d - datetime.timedelta(days=d.weekday())


def get_current_week(term_start: Optional[datetime.date] = None) -> int:
    """获取今天在当前校历中的周数（1-based）。

    Args:
        term_start: 学期开始日期；None 时使用 DEFAULT_TERM_START。

    Returns:
        int — 当前周数（最小为 1）
    """
    if term_start is None:
        term_start = DEFAULT_TERM_START
    week0_monday = _align_monday(term_start)
    today = datetime.date.today()
    days = (today - week0_monday).days
    if days < 0:
        return 1  # 开学前的日期统一视为第 1 周
    return days // 7 + 1


def get_week_start_date(
    week: int, term_start: Optional[datetime.date] = None
) -> datetime.date:
    """返回第 *week* 周的起始日期（该周周一）。

    Args:
        week:       周数（1-based）
        term_start: 学期开始日期；None 时使用 DEFAULT_TERM_START。
    """
    if term_start is None:
        term_start = DEFAULT_TERM_START
    week0_monday = _align_monday(term_start)
    return week0_monday + datetime.timedelta(weeks=week - 1)


def get_week_date_range(
    week: int, term_start: Optional[datetime.date] = None
) -> Tuple[datetime.date, datetime.date]:
    """返回第 *week* 周的日期范围（[周一, 周日]）。"""
    start = get_week_start_date(week, term_start)
    return start, start + datetime.timedelta(days=6)


def date_to_week(
    d: datetime.date, term_start: Optional[datetime.date] = None
) -> int:
    """将日期转换为校历周数（1-based）；开学前返回 0。"""
    if term_start is None:
        term_start = DEFAULT_TERM_START
    week0_monday = _align_monday(term_start)
    days = (d - week0_monday).days
    if days < 0:
        return 0
    return days // 7 + 1


def get_current_weekday() -> int:
    """获取今天是星期几（0=周一 … 6=周日）。"""
    return datetime.date.today().weekday()



def get_current_time() -> Tuple[int, int]:
    """获取当前小时和分钟。"""
    now = datetime.datetime.now()
    return now.hour, now.minute


# ---------------------------------------------------------------------------
# 课前提醒
# ---------------------------------------------------------------------------

def check_reminders(courses, current_week, reminder_minutes=30, callback=None):
    """Check the provided week against today's local clock."""
    today = get_current_weekday()
    now_hour, now_minute = get_current_time()
    now = now_hour * 60 + now_minute
    upcoming = []
    for course in courses:
        for day, start, _, _, _ in course.slots(current_week):
            if day != today or start not in PERIOD_TIMES:
                continue
            hour, minute = map(int, PERIOD_TIMES[start][0].split(":"))
            if 0 <= hour * 60 + minute - now <= reminder_minutes:
                upcoming.append(course)
                if callback:
                    callback(course)
                break
    return upcoming


@dataclass(frozen=True)
class UpcomingClass:
    course: Course
    start: datetime.datetime
    end: datetime.datetime
    classroom: str
    teacher: str
    first_period: int = 0
    last_period: int = 0

    @property
    def key(self):
        return self.course.id, self.start, self.end, self.classroom, self.teacher


def scheduled_classes(courses, term_start, date, period_times, *, source_date=None):
    """Resolve regular lessons using the source weekday and its academic week."""
    origin = source_date or date
    if term_start is None or origin < term_start:
        return
    week = date_to_week(origin, term_start)
    for course in courses:
        for day, start, end, room, teacher in course.slots(week):
            if day != origin.weekday() or start not in period_times or end not in period_times:
                continue
            begins = datetime.datetime.combine(date, datetime.time.fromisoformat(period_times[start][0]))
            ends = datetime.datetime.combine(date, datetime.time.fromisoformat(period_times[end][1]))
            yield UpcomingClass(course, begins, ends, room, teacher, start, end)


def upcoming_classes(courses, term_start, now, period_times, reminder_minutes, *, calendar=None):
    """Find actual occurrences within the reminder window, including midnight."""
    if term_start is None:
        return []
    until = now + datetime.timedelta(minutes=reminder_minutes)
    earliest = now.replace(second=0, microsecond=0)
    upcoming = {}
    for offset in range((until.date() - now.date()).days + 1):
        date = now.date() + datetime.timedelta(days=offset)
        lessons = (calendar.day(date, courses, term_start, period_times).lessons if calendar
                   else scheduled_classes(courses, term_start, date, period_times))
        for lesson in lessons:
            if earliest <= lesson.start <= until:
                upcoming[lesson.key] = lesson
    return sorted(upcoming.values(), key=lambda occurrence: occurrence.start)


class CourseManager:
    """课程管理器：维护课程列表，提供增删改查接口。"""

    def __init__(self):
        self.courses: List[Course] = []
        self._next_id: int = 1

    def copy(self):
        manager = CourseManager()
        manager.courses = self.get_all()
        manager._next_id = self._next_id
        return manager

    def add_course(self, course: Course) -> Course:
        """添加一门课程，自动分配 ID。"""
        if course.id == 0 or self.get_course(course.id) is not None:
            course.id = self._next_id
            self._next_id += 1
        elif course.id >= self._next_id:
            self._next_id = course.id + 1
        self.courses.append(course)
        return course

    def remove_course(self, course_id: int) -> bool:
        """根据 ID 删除课程。"""
        for i, c in enumerate(self.courses):
            if c.id == course_id:
                self.courses.pop(i)
                return True
        return False

    def get_course(self, course_id: int) -> Optional[Course]:
        """根据 ID 查找课程。"""
        for c in self.courses:
            if c.id == course_id:
                return c
        return None

    def update_course(self, course_id: int, **kwargs) -> Optional[Course]:
        """根据 ID 更新课程字段。"""
        course = self.get_course(course_id)
        if course is None:
            return None
        for key, value in kwargs.items():
            if key != "id" and hasattr(course, key):
                setattr(course, key, value)
        return course

    def get_all(self) -> List[Course]:
        """返回所有课程。"""
        return list(self.courses)

    def clear(self):
        """清空所有课程。"""
        self.courses.clear()
        self._next_id = 1

    def get_courses_for_week(self, week: int) -> List[Course]:
        """获取在指定周上课的所有课程。"""
        return [c for c in self.courses if c.is_week_active(week)]

    def import_courses(self, courses: List[Course]):
        """批量导入课程。"""
        for c in courses:
            self.add_course(c)
