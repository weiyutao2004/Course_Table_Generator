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
from typing import List

from logic import format_periods, format_week_range, parse_periods, parse_week_range
from model import Course

# 默认数据目录
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DEFAULT_JSON_PATH = os.path.join(DATA_DIR, "courses.json")
DEFAULT_CSV_PATH = os.path.join(DATA_DIR, "courses.csv")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")


def ensure_data_dir():
    """确保数据目录存在。"""
    os.makedirs(DATA_DIR, exist_ok=True)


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