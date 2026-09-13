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
import threading
import time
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
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]

    for part in parts:
        if "-" in part:
            nums = part.split("-")
            if len(nums) != 2:
                raise ValueError(f"无效的周数范围格式: {part}")
            start, end = int(nums[0].strip()), int(nums[1].strip())
            if start > end:
                raise ValueError(f"周数范围起始大于终止: {part}")
            result.append((start, end))
        else:
            week = int(part.strip())
            result.append((week, week))

    return result


def parse_periods(periods_str: str) -> List[Tuple[int, int, int]]:
    """
    解析节次字符串为 (weekday, start, end) 元组列表。

    支持格式：
        "周二3-4节"          → [(1, 3, 4)]
        "周二3-4节,周三5-6节" → [(1, 3, 4), (2, 5, 6)]
        "周五3节"            → [(4, 3, 3)]  （单节）

    Raises:
        ValueError: 当解析失败时
    """
    if not periods_str or not periods_str.strip():
        return []

    result: List[Tuple[int, int, int]] = []
    raw_parts = [p.strip() for p in periods_str.split(",") if p.strip()]

    for part in raw_parts:
        weekday = _parse_weekday(part)
        rest = _strip_weekday(part)
        rest = rest.rstrip("节").strip()

        if "-" in rest:
            nums = rest.split("-")
            if len(nums) != 2:
                raise ValueError(f"无效的节次格式: {part}")
            start, end = int(nums[0].strip()), int(nums[1].strip())
        else:
            start = end = int(rest.strip())

        if start > end:
            raise ValueError(f"节次起始大于终止: {part}")
        result.append((weekday, start, end))

    return result



def _parse_weekday(s: str) -> int:
    """从字符串中提取星期几。返回 0=周一 … 6=周日。"""
    cn_match = re.search(r"周([一二三四五六日])", s)
    if cn_match:
        return "一二三四五六日".index(cn_match.group(1))

    en_match = re.search(r"([a-zA-Z]+)", s)
    if en_match and en_match.group(1).lower() in WEEKDAY_MAP_EN:
        return WEEKDAY_MAP_EN[en_match.group(1).lower()]

    num_match = re.match(r"\s*(\d+)\s*", s)
    if num_match:
        day_num = int(num_match.group(1))
        if 1 <= day_num <= 7:
            return day_num - 1

    return 0  # 默认周一


def _strip_weekday(s: str) -> str:
    """从字符串中移除星期几部分，返回剩余部分。"""
    s = re.sub(r"周[一二三四五六日]", "", s)
    s = re.sub(r"[a-zA-Z]+\s*", "", s)
    # 仅移除数字前缀（如 "2 3-4" 中的 "2 "），避免误伤 "周二3-4" → "3-4"
    s = re.sub(r"^\d+\s+", "", s)
    return s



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
        if not course.is_week_active(week):
            continue
        for weekday, start, end in course.periods:
            if weekday >= num_days:
                continue
            for period in range(start, end + 1):
                if period <= num_periods:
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


def find_conflicts(
    course: Course,
    existing_courses: List[Course],
) -> List[Tuple[Course, List[Tuple[int, int, int]]]]:
    """
    查找与 *course* 上课时间冲突的已有课程。

    冲突定义：两门课程有共同上课周，且在相同星期几的节次区间重叠。

    Args:
        course:          待检查课程（尚未入库）
        existing_courses:已有课程列表

    Returns:
        List[Tuple[Course, List[Tuple[int, int, int]]]]
        — 每个元素为 (冲突课程, 重叠节次列表 [(weekday, start, end), ...])
    """
    conflicts: List[Tuple[Course, List[Tuple[int, int, int]]]] = []
    for other in existing_courses:
        # 同一门课程不与自己比较：
        #  - 相同对象（直接跳过）
        #  - 有新课程有真实 ID 且与已有课程 ID 相同时跳过
        if other is course:
            continue
        if course.id and other.id == course.id:
            continue
        # 无共同上课周则不算冲突
        if not weeks_overlap(course.weeks, other.weeks):
            continue
        # 检查节次是否在同一星期重叠
        overlaps: List[Tuple[int, int, int]] = []
        for wd_a, sa, ea in course.periods:
            for wd_b, sb, eb in other.periods:
                if wd_a == wd_b and sa <= eb and sb <= ea:
                    overlaps.append((wd_a, max(sa, sb), min(ea, eb)))
        if overlaps:
            conflicts.append((other, overlaps))
    return conflicts


def format_conflict_message(
    course: Course,
    conflicts: List[Tuple[Course, List[Tuple[int, int, int]]]],
) -> str:
    """将冲突结果格式化为适合弹窗显示的文本。"""
    if not conflicts:
        return ""
    lines = [
        f"课程「{course.course_name}」与以下课程上课时间冲突：",
        "",
    ]
    for other, overlaps in conflicts:
        period_parts = []
        for wd, s, e in overlaps:
            if s == e:
                period_parts.append(f"{WEEKDAY_NAMES_CN[wd]}{s}节")
            else:
                period_parts.append(f"{WEEKDAY_NAMES_CN[wd]}{s}-{e}节")
        other_info = f"「{other.course_name}」({other.teacher})"
        lines.append(f"  · {other_info}   冲突时段：{'、'.join(period_parts)}")
    lines.append("")
    lines.append("说明：周数范围有交集，且同一星期节次重叠即判定为冲突。")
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

def check_reminders(
    courses: List[Course],
    current_week: int,
    reminder_minutes: int = 30,
    callback=None,
) -> List[Course]:
    """
    检查是否有课程即将开始（在 *reminder_minutes* 分钟内），
    若有则调用 callback(course) 回调函数。

    Args:
        courses:          课程列表
        current_week:     当前周数
        reminder_minutes: 提前提醒的分钟数
        callback:         回调函数，接收一个 Course 参数

    Returns:
        List[Course] — 即将上课的课程列表
    """
    upcoming: List[Course] = []
    today = get_current_weekday()
    now_hour, now_minute = get_current_time()
    now_minutes = now_hour * 60 + now_minute

    for course in courses:
        if not course.is_week_active(current_week):
            continue
        for weekday, start, end in course.periods:
            if weekday != today:
                continue
            start_str = PERIOD_TIMES.get(start, ("00:00", "00:00"))[0]
            start_hour, start_minute = int(start_str[:2]), int(start_str[3:5])
            class_start_minutes = start_hour * 60 + start_minute
            diff = class_start_minutes - now_minutes
            if 0 <= diff <= reminder_minutes:
                upcoming.append(course)
                if callback:
                    callback(course)
                break  # 避免同一课程重复提醒

    return upcoming



class ReminderScheduler:
    """
    课前提醒调度器。

    在后台线程中每隔 *interval* 秒检查一次是否有课程即将开始。
    """

    def __init__(
        self,
        courses: List[Course],
        current_week_func,
        callback=None,
        interval: int = 60,
        reminder_minutes: int = 30,
    ):
        self.courses = courses
        self.current_week_func = current_week_func
        self.callback = callback
        self.interval = interval
        self.reminder_minutes = reminder_minutes
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._notified: set = set()

    def start(self):
        """启动提醒线程。"""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        """停止提醒线程。"""
        self._running = False

    def _run(self):
        """线程主循环。"""
        while self._running:
            week = self.current_week_func()
            check_reminders(
                self.courses,
                week,
                reminder_minutes=self.reminder_minutes,
                callback=self.callback,
            )
            time.sleep(self.interval)

    def set_courses(self, courses: List[Course]):
        """更新课程列表。"""
        self.courses = courses
        self._notified.clear()



# ---------------------------------------------------------------------------
# 课程管理器
# ---------------------------------------------------------------------------

class CourseManager:
    """课程管理器：维护课程列表，提供增删改查接口。"""

    def __init__(self):
        self.courses: List[Course] = []
        self._next_id: int = 1

    def add_course(self, course: Course) -> Course:
        """添加一门课程，自动分配 ID。"""
        if course.id == 0:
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
            if hasattr(course, key):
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
