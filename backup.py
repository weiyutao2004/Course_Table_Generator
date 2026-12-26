"""Versioned offline backup shared by the desktop and Android apps."""

from dataclasses import dataclass
import json
from pathlib import Path

from calendar_data import Calendar
from logic import PERIOD_TIMES, get_week_date_range, parse_date_str, validate_course, validate_period_times
from model import Course
import storage


FORMAT = "course-table-backup"
VERSION = 2
SETTINGS = ("term_start", "period_times", "reminder_enabled", "reminder_minutes")
FILES = ("courses.json", "calendar.json", "config.json")


@dataclass(frozen=True)
class Backup:
    courses: tuple
    calendar: Calendar
    settings: dict

    def to_dict(self):
        return {
            "format": FORMAT, "schema_version": VERSION,
            "courses": [course.to_dict() for course in self.courses],
            "calendar": self.calendar.to_dict(), "settings": self.settings,
        }


def decode(data):
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("请选择课程课表的完整备份文件")
    if type(data.get("schema_version")) is not int or data["schema_version"] not in (1, VERSION):
        raise ValueError("此版本无法读取该备份格式")
    calendar = data.get("calendar")
    if not isinstance(calendar, dict) or not all(key in calendar for key in ("events", "holidays", "adjustments")):
        raise ValueError("备份缺少完整的日历数据")
    if data["schema_version"] == 2 and "tasks" not in calendar:
        raise ValueError("新版备份缺少待办列表")
    settings = data.get("settings")
    if not isinstance(settings, dict) or not all(key in settings for key in SETTINGS):
        raise ValueError("备份缺少完整的学期和作息设置")
    start = settings["term_start"]
    if start is not None:
        date = parse_date_str(start) if isinstance(start, str) else None
        if date is None or date.isoformat() != start:
            raise ValueError("备份中的开学日期无效")
        try:
            get_week_date_range(1, date)
        except OverflowError as error:
            raise ValueError("备份中的开学日期超出范围") from error
    times = validate_period_times(settings["period_times"])
    enabled, minutes = settings["reminder_enabled"], settings["reminder_minutes"]
    if type(enabled) is not bool or type(minutes) is not int or not 1 <= minutes <= 120:
        raise ValueError("备份中的提醒设置无效")
    rows = data.get("courses")
    if not isinstance(rows, list):
        raise ValueError("备份缺少课程列表")
    courses = []
    ids = set()
    for index, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or "sessions" not in row:
                raise ValueError("课程缺少分周安排")
            course = Course.from_dict(row)
            validate_course(course)
            if course.id <= 0 or course.id in ids:
                raise ValueError("课程 ID 缺失或重复")
            courses.append(course)
            ids.add(course.id)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"第 {index} 门课程：{error}") from error
    return Backup(tuple(courses), Calendar.from_dict(calendar), {
        "term_start": start, "period_times": [list(row) for row in times.values()],
        "reminder_enabled": enabled, "reminder_minutes": minutes,
    })


def current(courses, calendar, term_start, times, enabled, minutes):
    return Backup(tuple(courses), calendar, {
        "term_start": term_start.isoformat() if term_start else None,
        "period_times": [list(times.get(period, PERIOD_TIMES[period])) for period in PERIOD_TIMES],
        "reminder_enabled": enabled, "reminder_minutes": minutes,
    })


def read(path):
    with open(path, encoding="utf-8-sig") as stream:
        return decode(json.load(stream))


def write(path, backup):
    reserved = {Path(storage.DATA_DIR).resolve() / name for name in (*FILES, "calendar-before-v2.json", ".backup-restore.pending.json")}
    if Path(path).resolve() in reserved:
        raise ValueError("请选择独立的备份文件名，避免覆盖应用数据")
    storage._write_json(path, backup.to_dict())


def recover_restore():
    directory = Path(storage.DATA_DIR)
    pending = directory / ".backup-restore.pending.json"
    try:
        with pending.open(encoding="utf-8") as stream:
            original = json.load(stream)
    except FileNotFoundError:
        return
    if not isinstance(original, dict) or set(original) != set(FILES):
        raise ValueError("备份恢复记录无效")
    if any(value is not None and not isinstance(value, str) for value in original.values()):
        raise ValueError("备份恢复记录无效")
    for name, contents in original.items():
        path = directory / name
        if contents is None:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        else:
            with storage._atomic_write(path, encoding="utf-8", newline="") as stream:
                stream.write(contents)
    pending.unlink()


def restore(incoming, previous):
    """Write a recovery journal before replacing the three desktop data files."""
    storage.ensure_data_dir()
    recover_restore()
    directory = Path(storage.DATA_DIR)
    pending = directory / ".backup-restore.pending.json"
    original = {}
    for name in FILES:
        try:
            with (directory / name).open(encoding="utf-8", newline="") as stream:
                original[name] = stream.read()
        except FileNotFoundError:
            original[name] = None
    write(directory / "backup-before-restore.json", previous)
    config = storage.load_config()
    config.update(incoming.settings)
    config.pop("reminder_history", None)
    storage._write_json(pending, original)
    try:
        storage._write_json(directory / "courses.json", [course.to_dict() for course in incoming.courses])
        storage._write_json(directory / "calendar.json", incoming.calendar.to_dict())
        storage._write_json(directory / "config.json", config)
        pending.unlink()
    except (OSError, ValueError):
        recover_restore()
        raise
