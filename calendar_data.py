"""Personal schedules, tasks and date-based changes to the recurring timetable."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, fields, replace
from itertools import combinations
from typing import Optional, Tuple

from logic import scheduled_classes


def parse_clock(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("时间请使用 HH:MM 格式，例如 08:30")
    return dt.time.fromisoformat(value)


REPEATS = {"none": "不重复", "daily": "每天", "weekdays": "工作日", "weekly": "每周", "biweekly": "每两周"}


def check_details(title, course, reminder):
    if not isinstance(title, str) or not title.strip() or not isinstance(course, str):
        raise ValueError("请填写名称，关联课程须为文字")
    if reminder is not None and (type(reminder) is not int or not 0 <= reminder <= 1440):
        raise ValueError("提醒需提前 0–1440 分钟")


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    kind: str = "task"
    course: str = ""
    due: Optional[dt.date] = None
    due_time: Optional[dt.time] = None
    done: bool = False
    reminder: Optional[int] = None
    note: str = ""

    def __post_init__(self):
        check_details(self.title, self.course, self.reminder)
        if self.kind not in ("task", "homework") or type(self.done) is not bool or not isinstance(self.note, str):
            raise ValueError("待办类型、状态或备注无效")
        if not self.due and (self.due_time or self.reminder is not None):
            raise ValueError("设置时间或提醒前请先选择截止日期")

    @property
    def deadline(self):
        return dt.datetime.combine(self.due, self.due_time or dt.time(23, 59)) if self.due else None


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    date: dt.date
    start: dt.time
    end: Optional[dt.time] = None
    location: str = ""
    note: str = ""
    kind: str = "event"
    course: str = ""
    repeat: str = "none"
    until: Optional[dt.date] = None
    reminder: Optional[int] = None

    def occurs(self, day):
        if day < self.date or self.until and day > self.until:
            return False
        if self.repeat == "none":
            return day == self.date
        if self.repeat == "weekdays":
            return day.weekday() < 5
        interval = {"daily": 1, "weekly": 7, "biweekly": 14}[self.repeat]
        return (day - self.date).days % interval == 0

    @property
    def label(self):
        return ("考试 · " if self.kind == "exam" else "") + self.title

    def __post_init__(self):
        check_details(self.title, self.course, self.reminder)
        if self.kind not in ("event", "exam") or self.repeat not in REPEATS:
            raise ValueError("日程类型或重复规则无效")
        if self.until and (self.until < self.date or self.repeat == "none"):
            raise ValueError("重复截止日期无效")
        if self.repeat == "weekdays" and self.date.weekday() >= 5:
            raise ValueError("工作日重复请从周一至周五开始")
        if not isinstance(self.location, str) or not isinstance(self.note, str):
            raise ValueError("地点和备注必须是文字")
        if self.end is not None and self.end <= self.start:
            raise ValueError("结束时间必须晚于开始时间")

    @property
    def time_label(self):
        return f"{self.start:%H:%M}–{self.end:%H:%M}" if self.end else f"{self.start:%H:%M}"


@dataclass(frozen=True)
class Holiday:
    id: str
    title: str
    start: dt.date
    end: dt.date

    def __post_init__(self):
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("请输入假期名称")
        if self.end < self.start:
            raise ValueError("假期结束日期不能早于开始日期")


@dataclass(frozen=True)
class Adjustment:
    id: str
    mode: str
    source: dt.date
    target: dt.date
    include_events: bool = True
    keep_target: bool = True
    include_courses: bool = True

    def __post_init__(self):
        if self.mode not in ("swap", "move"):
            raise ValueError("请选择互换或单向移动")
        if self.source == self.target:
            raise ValueError("请选择两个不同的日期")
        if any(type(value) is not bool for value in (self.include_events, self.keep_target, self.include_courses)):
            raise ValueError("调课选项无效")
        if not (self.include_courses or self.include_events):
            raise ValueError("请至少选择调整课程或事件")


@dataclass(frozen=True)
class DaySchedule:
    date: dt.date
    lessons: tuple
    events: Tuple[Event, ...]
    holidays: Tuple[str, ...]
    adjusted: bool

    def conflicts(self, event_id=None):
        """Return pairs of titles that overlap after applying the rules."""
        def minutes(clock):
            return clock.hour * 60 + clock.minute

        entries = [(minutes(item.start), minutes(item.end), item.course.course_name, None)
                   for item in self.lessons]
        for event in self.events:
            start = minutes(event.start)
            end = minutes(event.end) if event.end else start + 1
            entries.append((start, end, event.title, event.id))
        return [(a[2], b[2]) for a, b in combinations(entries, 2)
                if (event_id is None or event_id in (a[3], b[3])) and max(a[0], b[0]) < min(a[1], b[1])]


@dataclass(frozen=True)
class Calendar:
    events: Tuple[Event, ...] = ()
    holidays: Tuple[Holiday, ...] = ()
    adjustments: Tuple[Adjustment, ...] = ()
    tasks: Tuple[Task, ...] = ()

    def sorted_tasks(self):
        return sorted(self.tasks, key=lambda t: (t.done, t.deadline or dt.datetime.max, t.title))

    def alerts(self, now):
        """Non-course reminders use local dates, independent of term settings."""
        minute = now.replace(second=0, microsecond=0)
        for offset in (0, 1):
            day = now.date() + dt.timedelta(days=offset)
            for event in self.day(day, (), None, {}).events:
                when = dt.datetime.combine(day, event.start)
                if event.reminder is not None and minute <= when <= now + dt.timedelta(minutes=event.reminder):
                    yield when, f"event:{event.id}", event.label, event.location
        for task in self.tasks:
            if not task.done and task.reminder is not None and minute <= task.deadline <= now + dt.timedelta(minutes=task.reminder):
                yield task.deadline, f"task:{task.id}", task.title + " 截止", task.course

    def with_record(self, collection, record):
        records = getattr(self, collection)
        if any(item.id == record.id for item in records):
            records = tuple(record if item.id == record.id else item for item in records)
        else:
            records += (record,)
        return replace(self, **{collection: records})

    def without_record(self, collection, record_id):
        records = tuple(
            item for item in getattr(self, collection) if item.id != record_id
        )
        return replace(self, **{collection: records})

    def _routes(self, for_events=False):
        """Map destination dates to their original dates, applying rules in list order."""
        routes = {}
        for rule in self.adjustments:
            enabled = rule.include_events if for_events else rule.include_courses
            if not enabled:
                continue
            source = routes.get(rule.source, (rule.source,))
            target = routes.get(rule.target, (rule.target,))
            if rule.mode == "swap":
                routes[rule.source], routes[rule.target] = target, source
            else:
                routes[rule.source] = ()
                routes[rule.target] = tuple(dict.fromkeys((target if rule.keep_target else ()) + source))
        return routes

    def event_date(self, event):
        routes = self._routes(for_events=True)
        if event.date not in routes:
            return event.date
        return next((date for date, origins in routes.items() if event.date in origins), None)

    def day(self, date, courses, term_start, period_times):
        courses_from = self._routes()
        events_from = self._routes(for_events=True)
        holidays = tuple(item.title for item in self.holidays if item.start <= date <= item.end)
        lessons = (
            lesson for origin in courses_from.get(date, (date,))
            for lesson in scheduled_classes(courses, term_start, date, period_times, source_date=origin)
        )
        unique = {} if holidays else {lesson.key: lesson for lesson in lessons}
        events = tuple(sorted(
            (event for event in self.events if any(event.occurs(origin) for origin in events_from.get(date, (date,)))),
            key=lambda event: (event.start, event.title),
        ))
        return DaySchedule(
            date, tuple(sorted(unique.values(), key=lambda item: (item.start, item.end))),
            events, holidays, date in courses_from or date in events_from,
        )

    def to_dict(self):
        def encode(record):
            result = {}
            for field in fields(record):
                value = getattr(record, field.name)
                if isinstance(value, dt.time):
                    value = value.strftime("%H:%M")
                elif isinstance(value, dt.date):
                    value = value.isoformat()
                result[field.name] = value
            return result
        return {name: [encode(record) for record in getattr(self, name)]
                for name in ("events", "holidays", "adjustments", "tasks")}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("日历文件必须是 JSON 对象")

        def records(name, kind, dates, clocks=()):
            items = data.get(name, [])
            if not isinstance(items, list):
                raise ValueError(f"{name} 必须是列表")
            result = []
            seen = set()
            for index, item in enumerate(items, 1):
                try:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
                        raise ValueError("条目缺少 ID")
                    if item["id"] in seen:
                        raise ValueError("条目 ID 重复")
                    row = dict(item)
                    for key in dates:
                        if key in ("due", "until") and row.get(key) is None:
                            continue
                        value = dt.date.fromisoformat(row[key])
                        if value.isoformat() != row[key]:
                            raise ValueError("日期格式须为 YYYY-MM-DD")
                        row[key] = value
                    for key in clocks:
                        if key == "start" or row.get(key) is not None:
                            row[key] = parse_clock(row.get(key))
                    result.append(kind(**row))
                    seen.add(row["id"])
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError(f"{name} 第 {index} 条：{error}") from error
            return tuple(result)

        return cls(
            records("events", Event, ("date", "until"), ("start", "end")),
            records("holidays", Holiday, ("start", "end")),
            records("adjustments", Adjustment, ("source", "target")),
            records("tasks", Task, ("due",), ("due_time",)),
        )
