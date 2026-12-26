"""
storage.py
==========
存储层：负责课程数据的本地持久化。

支持两种存储格式：
    1. JSON  — 可读性高，便于手动编辑，作为默认存储格式。
    2. CSV   — 便于与电子表格工具交换。

作者：Cline
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from typing import List

from logic import format_periods, format_week_range, parse_periods, parse_week_range, validate_course
from model import Course


def resource_base() -> str:
    """返回应用的程序资源目录（打包后为 _internal，源码为项目根目录）。

    注意：打包后不能再依赖 __file__ 定位资源，
    因为模块被压缩进 PYZ，__file__ 指向的是虚拟路径。
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.getcwd())
    return os.path.dirname(os.path.abspath(__file__))


# 程序自带（可能只读）的数据目录，仅用于首次运行时提供默认数据
RESOURCE_DATA_DIR = os.path.join(resource_base(), "data")


def user_data_dir() -> str:
    """返回用户可写的数据目录。

    - 打包（PyInstaller）后：%APPDATA%/CourseTable
      （程序放在任何位置、任何权限下都能正常保存）
    - 源码运行：项目根目录/data（与 IDE 测试行为一致）
    """
    if getattr(sys, "frozen", False):
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "CourseTable")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


# 可写数据目录及路径（保存课表、配置都写在这里）
DATA_DIR = user_data_dir()
DEFAULT_JSON_PATH = os.path.join(DATA_DIR, "courses.json")
DEFAULT_CSV_PATH = os.path.join(DATA_DIR, "courses.csv")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")


def ensure_data_dir() -> None:
    """确保用户可写数据目录存在。"""
    os.makedirs(DATA_DIR, exist_ok=True)


def ensure_user_data() -> None:
    """初始化用户数据目录。

    首次运行时（用户目录中没有 courses.json），
    把打包携带的默认 courses.json 拷贝过来作为初始课表。
    """
    ensure_data_dir()
    if getattr(sys, "frozen", False):
        bundled = os.path.join(RESOURCE_DATA_DIR, "courses.json")
        if os.path.exists(bundled) and not os.path.exists(DEFAULT_JSON_PATH):
            try:
                shutil.copy2(bundled, DEFAULT_JSON_PATH)
            except OSError as e:
                print(f"[storage] 初始化默认课表失败: {e}")


# ---------------------------------------------------------------------------
# 应用配置（如学期起始日期）
# ---------------------------------------------------------------------------

def load_config() -> dict:
    """加载应用配置。文件不存在或损坏时返回空字典。"""
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_config(updates: dict) -> None:
    """更新并保存应用配置（合并式更新）。"""
    ensure_data_dir()
    cfg = load_config()
    cfg.update(updates)
    _write_json(CONFIG_PATH, cfg)
    print(f"[storage] 已保存配置到 {CONFIG_PATH}")


def load_calendar():
    from calendar_data import Calendar

    try:
        with open(os.path.join(DATA_DIR, "calendar.json"), "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return Calendar()
    return Calendar.from_dict(data)


def save_calendar(calendar):
    ensure_data_dir()
    path = os.path.join(DATA_DIR, "calendar.json")
    legacy = os.path.join(DATA_DIR, "calendar-before-v2.json")
    if os.path.isfile(path) and not os.path.exists(legacy):
        with open(path, encoding="utf-8") as stream:
            original = json.load(stream)
        if "tasks" not in original:
            _write_json(legacy, original)
    _write_json(path, calendar.to_dict())


# ---------------------------------------------------------------------------
# JSON 读写
# ---------------------------------------------------------------------------

def save_to_json(courses: List[Course], path: str) -> None:
    """
    将课程列表保存为 JSON 文件。

    Args:
        courses: 课程列表
        path:    文件路径
    """
    ensure_data_dir()
    data = [c.to_dict() for c in courses]
    _write_json(path, data)
    print(f"[storage] 已保存 {len(courses)} 门课程到 {path}")


def load_from_json(path: str) -> List[Course]:
    """
    从 JSON 文件加载课程列表。

    Args:
        path: 文件路径

    Returns:
        List[Course] — 课程列表
    """
    if not os.path.exists(path):
        print(f"[storage] 文件不存在: {path}")
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("课程 JSON 必须是数组")
    courses = _read_courses(((number, row, "") for number, row in enumerate(data, 1)), "条")
    print(f"[storage] 已从 {path} 加载 {len(courses)} 门课程")
    return courses


def _write_json(path, data):
    with _atomic_write(path, encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)


@contextmanager
def _atomic_write(path, **options):
    """Replace the destination only after a complete, flushed write."""
    path = os.path.abspath(path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=os.path.dirname(path),
            prefix=".course-table-", suffix=".tmp", delete=False, **options,
        ) as stream:
            temp_path = stream.name
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and os.path.exists(temp_path):
            os.unlink(temp_path)


def _read_courses(rows, unit):
    courses = []
    legacy_groups = {}
    csv_groups = {}
    for number, row, csv_key in rows:
        try:
            course = Course.from_dict(row)
            validate_course(course)
            metadata = (course.course_name, course.teacher, course.credits, course.nature)
            if csv_key:
                previous = csv_groups.get(csv_key)
                if previous is not None and previous[0] != metadata:
                    raise ValueError("同一个 course_key 的课程信息必须一致")
                group = previous[1] if previous else None
                csv_groups[csv_key] = (metadata, group or course)
            elif course.sessions is None:
                # Legacy files represented each change of time or room as another record.
                group = legacy_groups.get(metadata)
                legacy_groups[metadata] = group or course
            else:
                group = None

            if group is not None:
                for session in course.arrangements():
                    if session not in group.sessions:
                        group.sessions.append(session)
            else:
                course.sessions = course.arrangements()
                courses.append(course)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"第 {number} {unit}：{error}") from error
    return courses


# ---------------------------------------------------------------------------
# CSV 读写
# ---------------------------------------------------------------------------

def save_to_csv(courses: List[Course], path: str) -> None:
    """Export one editable row per arrangement, grouped by course_key."""
    ensure_data_dir()
    with _atomic_write(path, encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["course_name", "teacher", "credits", "weeks", "periods",
                         "nature", "classroom", "course_key", "session_teacher"])
        for number, course in enumerate(courses, 1):
            for session in course.arrangements():
                writer.writerow([
                    course.course_name, course.teacher, str(course.credits),
                    format_week_range(session.weeks), format_periods(session.periods),
                    course.nature, session.classroom, number, session.teacher,
                ])
    print(f"[storage] 已保存 {len(courses)} 门课程到 {path}")


def load_from_csv(path: str) -> List[Course]:
    """Read existing CSV files and optionally group rows by course_key."""
    if not os.path.exists(path):
        print(f"[storage] 文件不存在: {path}")
        return []

    def course_rows(reader):
        for row in reader:
            if not any(row.values()):
                continue
            try:
                if None in row or None in row.values():
                    raise ValueError("列数与表头不一致")
                course = {
                    "course_name": row["course_name"].strip(),
                    "teacher": row.get("teacher", "").strip(),
                    "credits": float(row.get("credits", "") or 0),
                    "nature": row.get("nature", "").strip(),
                }
                session = {
                    "weeks": parse_week_range(row.get("weeks", "")),
                    "periods": parse_periods(row.get("periods", "")),
                    "classroom": row.get("classroom", "").strip(),
                }
                group = row.get("course_key", "").strip()
                teacher = row.get("session_teacher", "").strip()
                if group or teacher:
                    course["sessions"] = [dict(session, teacher=teacher)]
                else:
                    course.update(session)
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"第 {reader.line_num} 行：{error}") from error
            yield reader.line_num, course, group

    with open(path, "r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        try:
            if not reader.fieldnames or "course_name" not in reader.fieldnames:
                raise ValueError("CSV 缺少 course_name 表头")
            return _read_courses(course_rows(reader), "行")
        except csv.Error as error:
            raise ValueError(f"第 {reader.line_num} 行：{error}") from error
