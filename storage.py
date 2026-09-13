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
from typing import List

from logic import format_periods, format_week_range, parse_periods, parse_week_range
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
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print(f"[storage] 已保存配置到 {CONFIG_PATH}")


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
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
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
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    courses = [Course.from_dict(d) for d in data]
    print(f"[storage] 已从 {path} 加载 {len(courses)} 门课程")
    return courses


# ---------------------------------------------------------------------------
# CSV 读写
# ---------------------------------------------------------------------------

def save_to_csv(courses: List[Course], path: str) -> None:
    """
    将课程列表保存为 CSV 文件。

    CSV 列：course_name, teacher, credits, weeks, periods, classroom

    Args:
        courses: 课程列表
        path:    文件路径
    """
    ensure_data_dir()
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["course_name", "teacher", "credits", "weeks", "periods", "nature", "classroom"])
        for c in courses:
            writer.writerow([
                c.course_name,
                c.teacher,
                str(c.credits),
                format_week_range(c.weeks),
                format_periods(c.periods),
                c.nature,
                c.classroom,
            ])
    print(f"[storage] 已保存 {len(courses)} 门课程到 {path}")


def load_from_csv(path: str) -> List[Course]:
    """
    从 CSV 文件加载课程列表。

    Args:
        path: 文件路径

    Returns:
        List[Course] — 课程列表
    """
    if not os.path.exists(path):
        print(f"[storage] 文件不存在: {path}")
        return []

    courses: List[Course] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                course = Course(
                    course_name=row.get("course_name", "").strip(),
                    teacher=row.get("teacher", "").strip(),
                    credits=float(row.get("credits", 0)),
                    weeks=parse_week_range(row.get("weeks", "")),
                    periods=parse_periods(row.get("periods", "")),
                    nature=row.get("nature", "").strip(),
                    classroom=row.get("classroom", "").strip(),
                )
                courses.append(course)
            except (ValueError, KeyError) as e:
                print(f"[storage] 跳过无效行: {row} — 错误: {e}")
    print(f"[storage] 已从 {path} 加载 {len(courses)} 门课程")
    return courses