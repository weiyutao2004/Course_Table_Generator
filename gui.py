"""
gui.py
======
界面层：使用 Tkinter 构建课程课表桌面应用。

主要组件：
    - ScheduleTableFrame : 课表网格表格显示
    - CourseInputFrame   : 课程录入表单
    - MainApp            : 主窗口，整合所有组件

作者：Cline
"""

from __future__ import annotations

import csv
import datetime
import io
import math
import os
import re
import tkinter as tk
from tkinter import ttk, filedialog, font, messagebox
from dataclasses import replace
from pathlib import Path

import backup
import planner_ui as planner
from calendar_data import Calendar
from calendar_view import CalendarUI
from logic import (
    PERIOD_TIMES,
    CourseManager,
    date_to_week,
    find_conflicts,
    format_conflict_message,
    format_periods,
    format_week_range,
    generate_schedule,
    get_current_week,
    get_week_date_range,
    parse_date_str,
    parse_periods,
    parse_week_range,
    upcoming_classes,
    validate_course,
    validate_period_times,
)
from model import Course, Session
from storage import (
    DEFAULT_JSON_PATH,
    ensure_user_data,
    load_calendar,
    load_config,
    load_from_csv,
    load_from_json,
    resource_base,
    save_calendar,
    save_config,
    save_to_csv,
    save_to_json,
)

from schedule_view import ScheduleTableFrame
from ui_style import (
    ACCENT, BG, DEFAULT_FONT_SIZE, INK, LINE, MAX_FONT_SIZE, MIN_FONT_SIZE,
    SUBTLE, SURFACE, Appearance, rounded_rect,
)


class CourseInputFrame(ttk.Frame):
    """Edit course information and its weekly arrangements in one dialog."""

    def __init__(self, parent, appearance, on_save, course=None, rooms=(), slot=None):
        p = appearance.px
        super().__init__(parent, padding=p(18))
        self.on_save = on_save
        self.course = course
        self.columnconfigure((0, 1), weight=1, uniform="course_fields")
        self.rowconfigure(6, weight=1)
        title = "编辑课程" if course else "添加课程"
        ttk.Label(self, text=title, style="Title.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, p(9))
        )
        self.entries = {}
        fields = (
            ("course_name", "课程名"), ("teacher", "默认教师"),
            ("credits", "学分"), ("nature", "课程性质"),
        )
        for index, (key, label) in enumerate(fields):
            row, column = divmod(index, 2)
            ttk.Label(self, text=label).grid(row=row * 2 + 1, column=column, sticky="w", padx=p(4))
            entry = ttk.Entry(self, width=16)
            entry.grid(row=row * 2 + 2, column=column, sticky="ew", padx=p(4), pady=(p(3), p(6)))
            if course:
                entry.insert(0, str(getattr(course, key)))
            self.entries[key] = entry
        self.name_entry = self.entries["course_name"]
        self.arrangements = list(course.arrangements()) if course else []
        self.rooms = rooms
        self.slot = slot
        self.manual = tk.BooleanVar(value=False)
        ttk.Checkbutton(self, text="批量文本录入", variable=self.manual,
                        command=self._switch_input).grid(row=5, column=0, sticky="w")
        self.pick = ttk.Button(self, text="＋ 点选排课", command=self.choose_slot)
        self.pick.grid(row=5, column=1, sticky="e", pady=p(5))
        self.grid_editor = ttk.Frame(self)
        self.grid_editor.grid(row=6, column=0, columnspan=2, sticky="nsew")
        self.table = ttk.Treeview(self.grid_editor, columns=("week", "time", "room", "teacher"),
                                  height=4, selectmode="browse", show="headings")
        for key, label, width in zip(self.table["columns"], ("周次", "节次", "教室", "教师"), (108, 135, 90, 82)):
            self.table.heading(key, text=label)
            self.table.column(key, width=p(width))
        bar = ttk.Scrollbar(self.grid_editor, command=self.table.yview)
        bar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<Double-1>", lambda _: self.edit_slot())
        self.table.bind("<Return>", lambda _: self.edit_slot())
        self.slot_actions = ttk.Frame(self)
        self.slot_actions.grid(row=7, column=0, columnspan=2, sticky="ew", pady=4)
        ttk.Button(self.slot_actions, text="编辑安排", command=self.edit_slot).pack(side="left")
        ttk.Button(self.slot_actions, text="移除安排", command=self.remove_slot).pack(side="left")
        self.sessions = tk.Text(self, width=43, height=6, wrap="word", font=appearance.body,
                                background=SURFACE, foreground=INK, insertbackground=INK, relief="flat")
        self.hint = ttk.Label(self, text="每行一条：周数 | 节次 | 教室 | 教师（选填）", style="Muted.TLabel")
        self._rows()
        actions = ttk.Frame(self)
        actions.grid(row=8, column=0, columnspan=2, sticky="e", pady=(p(12), 0))
        ttk.Button(actions, text="取消", command=parent.destroy).pack(side="left", padx=(0, p(8)))
        self.add_btn = ttk.Button(actions, text="保存课程" if course else "添加课程",
                                  style="Primary.TButton", command=self._save)
        self.add_btn.pack(side="left")
        for entry in self.entries.values():
            entry.bind("<Return>", lambda _: self._save())

    def _rows(self):
        self.table.delete(*self.table.get_children())
        for i, session in enumerate(self.arrangements):
            self.table.insert("", "end", iid=str(i), values=(format_week_range(session.weeks),
                              format_periods(session.periods), session.classroom, session.teacher))

    def _parse(self):
        rows = csv.reader(io.StringIO(self.sessions.get("1.0", "end-1c")),
                          delimiter="|", skipinitialspace=True, strict=True)
        result = []
        for row in rows:
            if not any(cell.strip() for cell in row):
                continue
            if not 2 <= len(row) <= 4:
                raise ValueError(f"第 {rows.line_num} 行请填写周数和节次，教室与教师可留空")
            weeks, periods, room, teacher = ([cell.strip() for cell in row] + [""] * 4)[:4]
            try:
                result.append(Session(parse_week_range(weeks), parse_periods(periods), room, teacher))
                if not result[-1].weeks or not result[-1].periods:
                    raise ValueError("周次和节次不能为空")
            except ValueError as error:
                raise ValueError(f"第 {rows.line_num} 行：{error}") from error
        return result

    def _switch_input(self):
        if self.manual.get():
            data = io.StringIO()
            writer = csv.writer(data, delimiter="|", lineterminator="\n")
            for session in self.arrangements:
                writer.writerow([format_week_range(session.weeks), format_periods(session.periods),
                                 session.classroom, session.teacher])
            self.sessions.delete("1.0", "end")
            self.sessions.insert("1.0", data.getvalue())
            self.grid_editor.grid_remove()
            self.slot_actions.grid_remove()
            self.sessions.grid(row=6, column=0, columnspan=2, sticky="nsew")
            self.hint.grid(row=7, column=0, columnspan=2, sticky="w")
            self.pick.state(["disabled"])
        else:
            try:
                self.arrangements = self._parse()
            except (ValueError, csv.Error) as error:
                self.manual.set(True)
                messagebox.showerror("输入错误", str(error), parent=self)
                return
            self._rows()
            self.sessions.grid_remove()
            self.hint.grid_remove()
            self.grid_editor.grid()
            self.slot_actions.grid()
            self.pick.state(["!disabled"])

    def choose_slot(self, index=None):
        def insert(session):
            if index is None:
                self.arrangements.append(session)
            else:
                self.arrangements[index] = session
            self._rows()
            selected = str(len(self.arrangements)-1 if index is None else index)
            self.table.selection_set(selected)
            self.table.see(selected)
        existing = self.arrangements[index] if index is not None else None
        planner.session_picker(self, insert, self.rooms, *(self.slot or ()), existing=existing)

    def edit_slot(self):
        if self.table.selection():
            self.choose_slot(int(self.table.selection()[0]))

    def remove_slot(self):
        if self.table.selection():
            self.arrangements.pop(int(self.table.selection()[0]))
            self._rows()

    def _save(self):
        dialog = self.winfo_toplevel()
        try:
            sessions = self._parse() if self.manual.get() else list(self.arrangements)
            values = {key: entry.get().strip() for key, entry in self.entries.items()}
            try:
                values["credits"] = float(values["credits"] or "0")
            except ValueError as error:
                raise ValueError("学分必须是非负数字") from error
            course = Course(**values, sessions=sessions, id=self.course.id if self.course else 0)
            validate_course(course)
        except (ValueError, csv.Error) as error:
            messagebox.showerror("输入错误", str(error), parent=dialog)
            return
        if self.on_save(course):
            dialog.destroy()


class CourseListFrame(ttk.Frame):
    """课程列表组件，支持查看和删除。"""

    HEADINGS = (
        ("name", "课程名", 175),
        ("teacher", "教师", 82),
        ("credits", "学分", 56),
        ("weeks", "周数", 76),
        ("periods", "节次", 146),
        ("nature", "课程性质", 90),
        ("classroom", "教室", 95),
    )

    def __init__(self, parent, appearance, manager, on_delete, on_course):
        super().__init__(parent)
        self.appearance = appearance
        self.manager = manager
        self.on_delete = on_delete
        self.on_course = on_course
        self._sort_column = None
        self._sort_descending = False
        p = appearance.px

        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, p(14)))
        ttk.Label(header, text="全部课程", style="Title.TLabel").pack(side="left")
        self.delete_button = ttk.Button(header, text="删除选中", command=self._delete_selected)
        self.delete_button.pack(side="right")
        self.delete_button.state(["disabled"])

        panel = ttk.Frame(self, style="Surface.TFrame")
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(panel, columns=[key for key, _, _ in self.HEADINGS],
                                 show="headings")
        for key, title, _ in self.HEADINGS:
            self.tree.heading(key, text=title, command=lambda column=key: self._sort_by(column))
            self.tree.column(key, anchor="center" if key == "credits" else "w")
        self.resize_fonts()
        self.tree.tag_configure("alternate", background=SUBTLE)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ybar = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        xbar = ttk.Scrollbar(panel, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._change_selection)
        self.tree.bind("<Double-1>", self._open_selected)
        self.tree.bind("<Return>", self._open_selected)

    def resize_fonts(self):
        for key, _, width in self.HEADINGS:
            minimum = self.appearance.text_px(width)
            self.tree.column(key, width=minimum, minwidth=minimum)

    def _sort_by(self, column):
        self._sort_descending = self._sort_column == column and not self._sort_descending
        self._sort_column = column
        for key, title, _ in self.HEADINGS:
            arrow = (" ▼" if self._sort_descending else " ▲") if key == column else ""
            self.tree.heading(key, text=title + arrow)
        self.refresh()
        self.tree.yview_moveto(0)

    def _sort_key(self, course):
        column = self._sort_column
        if column == "credits":
            return course.credits
        if column == "weeks":
            return tuple(sorted({week for session in course.arrangements() for week in session.weeks}))
        if column == "periods":
            return tuple(sorted({slot for session in course.arrangements() for slot in session.periods}))
        if column == "classroom":
            value = "、".join(dict.fromkeys(room for _, _, _, room, _ in course.slots() if room))
        else:
            value = getattr(course, "course_name" if column == "name" else column)
        parts = re.split(r"([0-9]+)", value.casefold())
        numbers = (digits.lstrip("0") for digits in parts[1::2])
        parts[1::2] = [(len(digits), digits) for digits in numbers]
        return parts

    def _change_selection(self, _event=None):
        self.delete_button.state(["!disabled"] if self.tree.selection() else ["disabled"])

    def _open_selected(self, event):
        row = self.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.tree.focus()
        if row:
            course = self.manager.get_course(int(row))
            if course is not None:
                self.on_course(course)

    def refresh(self):
        """刷新课程列表显示。"""
        selection = self.tree.selection()
        focus = self.tree.focus()
        left, top = self.tree.xview()[0], self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        courses = self.manager.get_all()
        if self._sort_column is not None:
            courses.sort(key=self._sort_key, reverse=self._sort_descending)
        for index, course in enumerate(courses):
            sessions = course.arrangements()
            weeks = sorted({week for session in sessions for week in session.weeks})
            rooms = dict.fromkeys(room for _, _, _, room, _ in course.slots() if room)
            schedule = format_periods(sessions[0].periods) if len(sessions) == 1 else f"{len(sessions)} 条安排"
            self.tree.insert(
                "", "end", iid=str(course.id), tags=("alternate",) if index % 2 else (),
                values=(course.course_name, course.teacher, str(course.credits),
                        format_week_range(weeks), schedule, course.nature, "、".join(rooms)),
            )
        self.tree.selection_set([item for item in selection if self.tree.exists(item)])
        if focus and self.tree.exists(focus):
            self.tree.focus(focus)
        self.tree.xview_moveto(left)
        self.tree.yview_moveto(top)
        self._change_selection()

    def _delete_selected(self):
        """删除选中的课程。"""
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("提示", "请先选择要删除的课程")
            return
        self.on_delete({int(item_id) for item_id in selected})


class MainApp:
    """课程表和课程管理主窗口。"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("课程课表生成器")
        self.root.configure(background=BG)
        try:
            backup.recover_restore()
        except (OSError, ValueError) as error:
            messagebox.showerror("恢复本地数据失败", str(error), parent=root)
            root.destroy()
            return
        config = load_config()
        self.appearance = Appearance(root, config.get("font_size", DEFAULT_FONT_SIZE))
        self._set_initial_geometry()

        # 数据模型
        self.manager = CourseManager()
        self.current_week = tk.IntVar(value=1)
        self.reminder_enabled = config.get("reminder_enabled") is True
        minutes = config.get("reminder_minutes")
        self.reminder_minutes = minutes if type(minutes) is int and 1 <= minutes <= 120 else 30
        self.term_start = self._parse_term_start(config.get("term_start"))
        self.period_times = PERIOD_TIMES.copy()
        if "period_times" in config:
            try:
                self.period_times = validate_period_times(config["period_times"])
            except ValueError:
                pass
        history = config.get("reminder_history", [])
        self._notified = {key for key in history if isinstance(key, str)} if isinstance(history, list) else set()
        self._reminder_job = None
        self._load_error = None
        self._calendar_week = None
        self._calendar_error = None
        try:
            self.calendar = load_calendar()
        except (OSError, ValueError) as error:
            self.calendar = Calendar()
            self._calendar_error = error

        self.hourly = tk.BooleanVar(value=False)
        self._build_header()
        self._build_content()

        # 加载默认数据
        self._load_default_data()
        if self._calendar_error is not None:
            messagebox.showerror("读取日历失败", str(self._calendar_error), parent=root)

        # 周数改变时自动刷新课表
        self.current_week.trace_add("write", self._on_week_changed)

        # 启动时自动跳到“当前周”（按自定义起始日期计算）
        self._set_to_actual_week()
        self.refresh_schedule()

        # 启动提醒检查（如果启用）
        self._update_reminder_state()
        self._clock_day = datetime.date.today()
        self.root.after(30000, self._tick)

    def _tick(self):
        today = datetime.date.today()
        if self._clock_day != today:
            if self.agenda.date == self._clock_day and self._visible_week_start():
                if self.view.get() == "schedule":
                    self.show_calendar_date(today)
                else:
                    self._set_to_actual_week()
            if self.agenda.date == self._clock_day:
                self.agenda.date = today
            self._clock_day = today
            self.refresh_schedule()
        elif self.view.get() == "schedule":
            self.agenda.refresh()
            self.table_frame._queue_draw()
        self.root.after(30000, self._tick)

    def _set_initial_geometry(self):
        p = self.appearance.px
        screen_width, screen_height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        width = min(p(1380), int(screen_width * .91))
        height = min(p(838), int(screen_height * .86))
        left, top = (screen_width - width) // 2, (screen_height - height) // 2
        self.root.geometry(f"{width}x{height}+{left}+{top}")
        self.root.minsize(min(p(442), width), min(p(380), height))

    def _build_header(self):
        p = self.appearance.px
        bar = ttk.Frame(self.root, style="Surface.TFrame", padding=(p(17), p(9)))
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)

        brand = ttk.Frame(bar, style="Surface.TFrame")
        brand.grid(row=0, column=0, sticky="w")
        size = p(33)
        icon_path = Path(resource_base()) / "assets" / "course_table.png"
        if icon_path.is_file():
            self._window_icon = tk.PhotoImage(file=str(icon_path))
            self.root.iconphoto(True, self._window_icon)
            divisor = max(1, round(self._window_icon.width() / size))
            self._header_icon = self._window_icon.subsample(divisor)
            icon = ttk.Label(brand, image=self._header_icon, style="Surface.TLabel")
        else:
            icon = tk.Canvas(brand, width=size, height=size, background=SURFACE, highlightthickness=0)
            rounded_rect(icon, 0, 0, size, size, p(9), fill=ACCENT)
            rounded_rect(icon, p(8), p(10), p(25), p(25), p(3),
                         outline=SURFACE, width=p(1.5), fill="")
            icon.create_line(p(8), p(15), p(25), p(15), fill=SURFACE, width=p(1.5))
            for x in (13, 20):
                icon.create_line(p(x), p(8), p(x), p(12), fill=SURFACE, width=p(1.5))
        icon.pack(side="left", padx=(0, p(8)))
        ttk.Label(brand, text="课程课表", style="Brand.TLabel").pack(side="left")

        self.view = tk.StringVar(value="schedule")
        navigation = ttk.Frame(bar, style="Surface.TFrame")
        for value, label in (("schedule", "周课表"), ("month", "月历"), ("tasks", "待办"), ("courses", "课程管理"), ("events", "日程")):
            ttk.Radiobutton(navigation, text=label, value=value, variable=self.view,
                            style="Nav.TRadiobutton", command=self._show_view).pack(
                side="left", padx=(0, p(4))
            )

        actions = ttk.Frame(bar, style="Surface.TFrame")
        actions.grid(row=0, column=2, sticky="e")
        more = ttk.Menubutton(actions, text="更多")
        more.pack(side="left", padx=(0, p(7)))
        menu = tk.Menu(more, tearoff=False)
        more.configure(menu=menu)
        menu.add_command(label="导入 JSON…", command=self._import_json)
        menu.add_command(label="导入 CSV…", command=self._import_csv)
        menu.add_command(label="导出 JSON…", command=self._export_json)
        menu.add_command(label="导出 CSV…", command=self._export_csv)
        menu.add_separator()
        menu.add_command(label="导出完整备份…", command=self._export_full_backup)
        menu.add_command(label="恢复完整备份…", command=self._restore_full_backup)
        menu.add_separator()
        menu.add_command(label="保存课表", command=lambda: self._save_courses(show_message=True))
        menu.add_command(label="显示本周课程", command=self._show_week_courses)
        menu.add_command(label="查看今天所在周", command=lambda: self.show_calendar_date(datetime.date.today()))
        menu.add_command(label="学期与提醒设置…", command=self._open_settings)
        menu.add_command(label="作息时间表…", command=self._open_period_times)
        menu.add_command(label="假期与调课", command=lambda: self._open_view("rules"))
        menu.add_command(label="界面字号…", command=self._open_font_settings)
        menu.add_separator()
        menu.add_command(label="清空全部课程", command=self._clear_all)
        add = ttk.Button(actions, text="＋ 记一笔", style="Primary.TButton")
        choices = tk.Menu(add, tearoff=False)
        for key, name in (("task", "待办"), ("event", "日程"), ("homework", "作业"), ("exam", "考试")):
            choices.add_command(label=name, command=lambda kind=key: planner.editor(self, kind))
        choices.add_command(label="添加课程", command=self._open_add_course)
        add.configure(command=lambda: choices.tk_popup(add.winfo_rootx(), add.winfo_rooty()+add.winfo_height()))
        add.pack(side="right")
        self.root.bind("<Control-n>", lambda _: planner.editor(self, "task"))
        tk.Frame(self.root, background=LINE, height=p(1)).pack(fill="x")

        def resize_header(_event=None):
            width = bar.winfo_width()
            stacked = width < brand.winfo_reqwidth() + actions.winfo_reqwidth() + p(42)
            compact = width < (
                brand.winfo_reqwidth() + navigation.winfo_reqwidth() +
                actions.winfo_reqwidth() + p(70)
            )
            actions.grid(row=int(stacked), column=0 if stacked else 2,
                         columnspan=3 if stacked else 1,
                         pady=(p(5), 0) if stacked else 0)
            navigation.grid(row=int(compact) + int(stacked), column=0 if compact else 1,
                            columnspan=3 if compact else 1, sticky="w" if compact else "",
                            pady=(p(5), 0) if compact else 0)
        for widget in (bar, brand, actions):
            widget.bind("<Configure>", resize_header)

    def _build_content(self):
        p = self.appearance.px
        self.content = ttk.Frame(self.root, padding=(p(17), p(13), p(17), p(14)))
        self.content.pack(fill="both", expand=True)
        self.schedule_page = ttk.Frame(self.content)
        self.schedule_page.columnconfigure(0, weight=1)
        self.schedule_page.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(self.schedule_page)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, p(12)))
        toolbar.columnconfigure(0, weight=1)
        self.week_heading = ttk.Label(toolbar, style="Title.TLabel")
        self.week_heading.grid(row=0, column=0, sticky="w")
        self.week_date_label = ttk.Label(toolbar, style="Muted.TLabel")
        self.week_date_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(p(2), 0))

        controls = ttk.Frame(toolbar)
        ttk.Button(controls, text="‹", width=2, command=lambda: self._step_week(-1)).pack(side="left")
        self.week_spinbox = ttk.Spinbox(controls, from_=1, to=60, width=4,
                                       textvariable=self.current_week, justify="center",
                                       validate="key",
                                       validatecommand=(self.root.register(self._valid_week), "%P"))
        self.week_spinbox.pack(side="left", padx=p(5))
        ttk.Button(controls, text="›", width=2, command=lambda: self._step_week(1)).pack(side="left")
        self.current_week_button = ttk.Button(
            controls, command=self._go_current_week
        )
        self.current_week_button.pack(side="left", padx=(p(8), 0))

        ttk.Checkbutton(controls, text="按时间", variable=self.hourly,
                        command=self.refresh_schedule).pack(side="left", padx=6)

        def resize_toolbar(_event=None):
            width = toolbar.winfo_width()
            controls_width = controls.winfo_reqwidth()
            if width < controls_width + self.week_heading.winfo_reqwidth() + p(12):
                controls.grid(row=2, column=0, rowspan=1, sticky="w", pady=(p(6), 0))
            elif width < controls_width + self.week_date_label.winfo_reqwidth() + p(20):
                controls.grid(row=0, column=1, rowspan=1, sticky="e", pady=0)
            else:
                controls.grid(row=0, column=1, rowspan=2, sticky="se", pady=0)
        for widget in (toolbar, controls, self.week_heading, self.week_date_label):
            widget.bind("<Configure>", resize_toolbar)

        border = tk.Frame(self.schedule_page, background=LINE, padx=p(1), pady=p(1))
        border.grid(row=1, column=0, sticky="nsew")
        self.table_frame = ScheduleTableFrame(
            border, self.appearance, self._show_course, self._show_event,
            self._add_slot, self._select_day
        )
        self.table_frame.pack(fill="both", expand=True)
        self.agenda = planner.Agenda(self.schedule_page, self)
        self.agenda.grid(row=1, column=1, sticky="nsew", padx=(p(12), 0))
        def fit_side(event):
            if event.width >= self.appearance.text_px(1110):
                self.agenda.grid()
            else:
                self.agenda.grid_remove()
        self.schedule_page.bind("<Configure>", fit_side)
        self.month_page = ttk.Frame(self.content)
        self.month_agenda = planner.Agenda(self.month_page, self, month=True)
        self.month_grid = planner.MonthGrid(self.month_page, datetime.date.today(), self.month_agenda.refresh, self)
        self.month_page.columnconfigure(0, weight=1)
        self.month_page.rowconfigure(0, weight=1)
        self.month_grid.grid(row=0, column=0, sticky="nsew")
        self.month_agenda.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        open_day = ttk.Button(self.month_page, text="查看所选日安排",
                              command=lambda: self._show_day(self.month_grid.selected))
        def fit_month(event):
            if event.width < self.appearance.text_px(850):
                self.month_agenda.grid_remove()
                open_day.grid(row=1, column=0, sticky="ew")
            else:
                open_day.grid_remove()
                self.month_agenda.grid()
        self.month_page.bind("<Configure>", fit_month)
        self.day_page = ttk.Frame(self.content)
        back = ttk.Frame(self.day_page)
        back.pack(fill="x", pady=(0, 5))
        ttk.Button(back, text="‹ 返回月历", command=lambda: self._open_view("month")).pack(side="left")
        ttk.Button(back, text="查看所在周", command=lambda: self.show_calendar_date(self.day_agenda.date)).pack(side="right")
        self.day_agenda = planner.Agenda(self.day_page, self, month=True)
        self.day_agenda.pack(fill="both", expand=True)
        self.tasks = planner.TaskPage(self.content, self)
        self.course_list = CourseListFrame(
            self.content, self.appearance, self.manager,
            on_delete=self._delete_courses,
            on_course=self._show_course,
        )
        self.calendar_ui = CalendarUI(self, self.content)
        self.pages = {
            "month": self.month_page, "tasks": self.tasks, "day": self.day_page,
            "schedule": self.schedule_page, "courses": self.course_list,
            "events": self.calendar_ui.events, "rules": self.calendar_ui.rules,
        }
        self._show_view()

    def _show_view(self):
        name = self.view.get()
        for key, page in self.pages.items():
            if key != name:
                page.pack_forget()
        page = self.pages[name]
        if name == "month":
            self.month_grid.refresh()
            self.month_agenda.refresh()
        if name in ("events", "rules", "tasks"):
            page.refresh()
        page.pack(fill="both", expand=True)

    def _open_view(self, name):
        self.view.set(name)
        self._show_view()

    def _show_day(self, day):
        self.day_agenda.refresh(day)
        self._open_view("day")

    def _select_day(self, day):
        if self.agenda.winfo_ismapped():
            self.agenda.refresh(day)
        else:
            self._show_day(day)

    def _add_slot(self, weekday, start, end, period):
        monday = self._visible_week_start()
        if monday is None:
            self._open_add_course(slot=(weekday, period, period, self._get_selected_week()))
            return
        day = monday + datetime.timedelta(days=weekday)
        self.agenda.refresh(day)
        planner.editor(self, day=day, start=start, end=end)

    def _show_event(self, event, day=None):
        self.calendar_ui.show_event(event, day)

    def resolve_calendar_day(self, date, calendar=None):
        calendar = self.calendar if calendar is None else calendar
        return calendar.day(date, self.manager.get_all(), self.term_start, self.period_times)

    def commit_calendar(self, calendar, parent):
        if self._calendar_error is not None:
            messagebox.showerror(
                "无法保存日历", f"日历文件读取失败，原文件已保留。\n{self._calendar_error}", parent=parent
            )
            return False
        try:
            save_calendar(calendar)
        except (OSError, ValueError) as error:
            messagebox.showerror("保存日历失败", str(error), parent=parent)
            return False
        self.calendar = calendar
        self.calendar_ui.events.refresh()
        self.calendar_ui.rules.refresh()
        self.refresh_schedule()
        self._update_reminder_state()
        return True

    def calendar_entry_date(self):
        if self.view.get() == "month":
            return self.month_grid.selected.isoformat()
        if self.view.get() == "day":
            return self.day_agenda.date.isoformat()
        if self.view.get() == "schedule" and self.agenda.winfo_ismapped():
            return self.agenda.date.isoformat()
        today = datetime.date.today()
        start = self._visible_week_start()
        if start is not None and not 0 <= (today - start).days <= 6:
            return start.isoformat()
        return today.isoformat()

    def _visible_week_start(self):
        if self._calendar_week is not None:
            return self._calendar_week
        if self.term_start is not None:
            return get_week_date_range(self._get_selected_week(), self.term_start)[0]
        return None

    def show_calendar_date(self, date):
        monday = date - datetime.timedelta(days=date.weekday())
        if (datetime.date.max - monday).days < 6:
            messagebox.showwarning("无法定位", "该日期所在周超出日期范围。", parent=self.root)
            return
        week = date_to_week(date, self.term_start) if self.term_start else 0
        self._calendar_week = None if week else monday
        self.agenda.date = date
        self._open_view("schedule")
        if week:
            self.current_week.set(week)
        else:
            self.refresh_schedule()

    def _open_dialog(self, title):
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title(title)
        dialog.configure(background=BG)
        dialog.transient(self.root)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        return dialog

    def _place_dialog(self, dialog, focus, *, fit_screen=False):
        dialog.update_idletasks()
        width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2
        if fit_screen:
            left, top = self.root.winfo_vrootx(), self.root.winfo_vrooty()
            right = left + self.root.winfo_vrootwidth()
            bottom = top + self.root.winfo_vrootheight()
            margin = self.appearance.px(24)
            width = min(width, right - left - margin)
            height = min(height, bottom - top - margin * 2)
            x = max(left, min(x, right - width))
            y = max(top + margin, min(y, bottom - height - margin))
            dialog.geometry(f"{width}x{height}+{x}+{y}")
        else:
            dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()
        dialog.wait_visibility()
        dialog.grab_set()
        focus.focus_set()

    def _open_add_course(self, course=None, slot=None):
        dialog = self._open_dialog("编辑课程" if course else "添加课程")
        form = CourseInputFrame(dialog, self.appearance,
                                lambda updated: self._on_course_added(updated, dialog), course,
                                sorted({s.classroom for c in self.manager.get_all() for s in c.arrangements() if s.classroom}), slot)
        form.pack(fill="both", expand=True)
        self._place_dialog(dialog, form.name_entry, fit_screen=True)
        if slot:
            form.choose_slot()

    def _open_font_settings(self):
        p = self.appearance.px
        dialog = self._open_dialog("界面字号")
        panel = ttk.Frame(dialog, padding=p(18))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="界面字号", style="Title.TLabel").pack(anchor="w")

        field = ttk.Frame(panel)
        field.pack(fill="x", pady=(p(12), p(8)))
        ttk.Label(field, text=f"基础字号（{MIN_FONT_SIZE}–{MAX_FONT_SIZE} pt）").pack(side="left")
        value = tk.StringVar(dialog, value=str(self.appearance.font_size))
        entry = ttk.Spinbox(field, from_=MIN_FONT_SIZE, to=MAX_FONT_SIZE, width=4, textvariable=value)
        entry.pack(side="right", padx=(p(10), 0))
        sample = font.Font(root=dialog, font=self.appearance.body)
        ttk.Label(panel, text="周三 · 数据结构", style="Surface.TLabel", font=sample,
                  anchor="center", padding=p(8)).pack(fill="x")

        def selected_size():
            try:
                size = int(value.get())
            except ValueError:
                return None
            return size if MIN_FONT_SIZE <= size <= MAX_FONT_SIZE else None

        def preview(*_args):
            size = selected_size()
            if size is not None:
                sample.configure(size=size)

        def save():
            size = selected_size()
            if size is None:
                messagebox.showerror(
                    "字号无效", f"请输入 {MIN_FONT_SIZE} 到 {MAX_FONT_SIZE} 之间的整数。", parent=dialog
                )
                return
            if self._save_settings({"font_size": size}, dialog):
                dialog.destroy()
                self.appearance.set_font_size(size)
                self.table_frame.resize_fonts()
                self.course_list.resize_fonts()
                self.calendar_ui.events.resize_fonts()
                self.calendar_ui.rules.resize_fonts()

        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(p(12), 0))
        ttk.Button(actions, text="恢复默认", command=lambda: value.set(str(DEFAULT_FONT_SIZE))).pack(
            side="left", padx=(0, p(6))
        )
        ttk.Button(actions, text="保存字号", style="Primary.TButton", command=save).pack(side="right")
        trace = value.trace_add("write", preview)
        dialog.bind("<Destroy>", lambda event: value.trace_remove("write", trace) if event.widget is dialog else None)
        entry.bind("<Return>", lambda _: save())
        self._place_dialog(dialog, entry)

    def _open_settings(self):
        p = self.appearance.px
        dialog = self._open_dialog("学期与提醒设置")
        panel = ttk.Frame(dialog, padding=p(22))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="学期与提醒", style="Title.TLabel").pack(anchor="w")
        ttk.Label(panel, text="学期起始日期").pack(anchor="w", pady=(p(12), p(4)))
        start = tk.StringVar(value=(self.term_start or datetime.date.today()).isoformat())
        entry = planner.pickable(panel, start.get())
        entry.master.pack(fill="x")
        ttk.Label(panel, text="日期格式  YYYY-MM-DD", style="Muted.TLabel").pack(anchor="w", pady=(p(4), 0))

        enabled = tk.BooleanVar(value=self.reminder_enabled)
        minutes = tk.StringVar(value=str(self.reminder_minutes))
        ttk.Checkbutton(panel, text="启用课前提醒", variable=enabled).pack(anchor="w", pady=(p(12), p(5)))
        timing = ttk.Frame(panel)
        timing.pack(anchor="w")
        ttk.Label(timing, text="提前").pack(side="left")
        minutes_entry = ttk.Spinbox(timing, from_=1, to=120, width=5, textvariable=minutes)
        minutes_entry.pack(side="left", padx=p(6))
        ttk.Label(timing, text="分钟").pack(side="left")

        def save():
            value = minutes.get().strip()
            if not value.isascii() or not value.isdecimal() or len(value) > 3 or not 1 <= int(value) <= 120:
                messagebox.showerror("提醒时间无效", "请输入 1 到 120 之间的分钟数。", parent=dialog)
                return
            date = self._parse_term_start(entry.get())
            if date is None:
                messagebox.showerror("日期错误", "请输入有效的起始日期，例如 2026-09-01。", parent=dialog)
                return
            updates = {"term_start": date.isoformat(), "reminder_enabled": enabled.get(),
                       "reminder_minutes": int(value)}
            if not self._save_settings(updates, dialog):
                return
            date_changed = self.term_start != date
            self.term_start = date
            self.reminder_enabled = enabled.get()
            self.reminder_minutes = int(value)
            if date_changed:
                self._set_to_actual_week()
            self.refresh_schedule()
            self._update_reminder_state()
            dialog.destroy()

        actions = ttk.Frame(panel)
        actions.pack(anchor="e", pady=(p(16), 0))
        ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="left", padx=(0, p(8)))
        ttk.Button(actions, text="保存设置", style="Primary.TButton", command=save).pack(side="left")
        for field in (entry, minutes_entry):
            field.bind("<Return>", lambda _: save())
        self._place_dialog(dialog, entry)

    def _open_period_times(self):
        p = self.appearance.px
        dialog = self._open_dialog("作息时间表")
        panel = ttk.Frame(dialog, padding=p(17))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="作息时间表", style="Title.TLabel").pack(anchor="w")
        ttk.Label(panel, text="双击选择时间，也可手填 HH:MM",
                  style="Muted.TLabel").pack(anchor="w", pady=(p(3), p(9)))
        grid = ttk.Frame(panel)
        grid.pack(fill="x")
        fields = {}
        for column, periods in enumerate((range(1, 7), range(7, 13))):
            group = ttk.Frame(grid)
            group.grid(row=0, column=column, padx=(0, p(10) if column == 0 else 0))
            for index, period in enumerate(periods):
                ttk.Label(group, text=f"{period:02d}").grid(row=index, column=0, padx=(0, p(4)))
                entries = []
                for offset, value in enumerate(self.period_times[period], 1):
                    entry = ttk.Entry(group, width=6, justify="center")
                    entry.grid(row=index, column=offset, padx=p(2), pady=p(2))
                    entry.insert(0, value)
                    entry.bind("<Double-1>", lambda _, field=entry: planner.picker(field, True))
                    entries.append(entry)
                fields[period] = entries

        def reset():
            for period, entries in fields.items():
                for entry, value in zip(entries, PERIOD_TIMES[period]):
                    entry.delete(0, "end")
                    entry.insert(0, value)

        def save():
            rows = [[entry.get().strip() for entry in fields[period]] for period in PERIOD_TIMES]
            try:
                times = validate_period_times(rows)
            except ValueError as error:
                messagebox.showerror("作息时间无效", str(error), parent=dialog)
                return
            if self._save_settings({"period_times": rows}, dialog):
                self.period_times = times
                self.refresh_schedule()
                self._update_reminder_state()
                dialog.destroy()

        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(p(12), 0))
        ttk.Button(actions, text="恢复默认", command=reset).pack(side="left")
        ttk.Button(actions, text="保存作息", style="Primary.TButton", command=save).pack(side="right")
        self._place_dialog(dialog, fields[1][0])

    def _save_settings(self, updates, dialog):
        try:
            save_config(updates)
        except (OSError, ValueError) as error:
            messagebox.showerror("保存设置失败", str(error), parent=dialog)
            return False
        return True

    def _show_course(self, course):
        p = self.appearance.px
        dialog = self._open_dialog("课程详情")
        panel = ttk.Frame(dialog, padding=p(18))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=course.course_name, style="Title.TLabel",
                  wraplength=p(330)).pack(anchor="w")
        metadata = " · ".join(filter(None, (course.teacher, f"{course.credits:g} 学分", course.nature)))
        ttk.Label(panel, text=metadata, style="Muted.TLabel").pack(anchor="w", pady=(p(4), p(10)))
        details = ttk.Frame(panel)
        details.pack(fill="both", expand=True)
        rows = self._describe_arrangements(course, with_time=True)
        text = tk.Text(details, height=min(len(rows) * 2, 8), width=43, wrap="word",
                       font=self.appearance.body, background=SURFACE, foreground=INK,
                       relief="flat", padx=p(6), pady=p(4))
        text.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(details, orient="vertical", command=text.yview)
        bar.pack(side="right", fill="y")
        text.configure(yscrollcommand=bar.set)
        text.insert("1.0", "\n".join(rows))
        text.configure(state="disabled")

        def edit():
            dialog.destroy()
            self._open_add_course(course)

        actions = ttk.Frame(panel)
        actions.pack(anchor="e", pady=(p(12), 0))
        def related(kind):
            dialog.destroy()
            planner.editor(self, kind, course=course.course_name)
        ttk.Button(actions, text="记作业", command=lambda: related("homework")).pack(side="left")
        ttk.Button(actions, text="记考试", command=lambda: related("exam")).pack(side="left")
        ttk.Button(actions, text="编辑课程", command=edit).pack(side="left", padx=(0, p(7)))
        close = ttk.Button(actions, text="关闭", command=dialog.destroy)
        close.pack(side="left")
        self._place_dialog(dialog, close)

    def _describe_arrangements(self, course, week=None, *, with_time=False):
        rows = []
        for session in course.arrangements(week):
            times = []
            for day, start, end in session.periods:
                label = format_periods([(day, start, end)])
                if with_time:
                    label += f"（{self.period_times[start][0]}–{self.period_times[end][1]}）"
                times.append(label)
            rows.append(" · ".join(filter(None, (
                f"第 {format_week_range(session.weeks)} 周" if week is None else "",
                "、".join(times), session.classroom, session.teacher or course.teacher,
            ))))
        return rows

    def _delete_courses(self, course_ids):
        staged = self.manager.copy()
        for course_id in course_ids:
            staged.remove_course(course_id)
        self._commit_courses(staged)

    def _on_course_added(self, course, dialog=None):
        validate_course(course)
        conflicts = find_conflicts(course, self.manager.get_all())
        if not self._confirm_conflicts(format_conflict_message(course, conflicts), dialog):
            return False
        staged = self.manager.copy()
        if staged.get_course(course.id) is not None:
            staged.courses = [course if current.id == course.id else current
                              for current in staged.get_all()]
        else:
            staged.add_course(replace(course))
        return self._commit_courses(staged)

    def _confirm_conflicts(self, details, parent=None):
        if not details:
            return True
        lines = details.splitlines()
        summary = "\n".join(lines[:8])
        if len(lines) > 8:
            summary += f"\n另有 {len(lines) - 8} 项冲突。"
        return messagebox.askyesno(
            "上课时间冲突", summary + "\n\n仍要继续吗？", parent=parent or self.root
        )

    def _commit_courses(self, staged):
        if not self._save_courses(manager=staged):
            return False
        self.manager = staged
        if not self.term_start and self.manager.get_all():
            self._calendar_week = None
        self.course_list.manager = staged
        self.course_list.refresh()
        self.refresh_schedule()
        self._update_reminder_state()
        return True

    def _save_courses(self, show_message=False, *, manager=None):
        if self._load_error:
            messagebox.showerror(
                "无法保存课表",
                f"原课表文件读取失败，已保留原文件。请先备份并修复该文件，再重启程序。\n\n{self._load_error}",
                parent=self.root,
            )
            return False
        try:
            save_to_json((manager or self.manager).get_all(), DEFAULT_JSON_PATH)
        except (OSError, ValueError) as error:
            messagebox.showerror("保存课表失败", str(error), parent=self.root)
            return False
        if show_message:
            messagebox.showinfo("保存成功", f"已保存到 {DEFAULT_JSON_PATH}", parent=self.root)
        return True

    def refresh_schedule(self):
        """刷新课表显示。"""
        week = self._get_selected_week()
        self.tasks.refresh()
        if self.view.get() == "day":
            self.day_agenda.refresh()
        if self.view.get() == "month":
            self.month_grid.refresh()
            self.month_agenda.refresh()
        start = self._visible_week_start()
        self.table_frame.set_axis(self.hourly.get())
        day = self.agenda.date
        if start and not 0 <= (day-start).days < 7:
            day = start + datetime.timedelta(days=day.weekday())
        self.agenda.refresh(day)
        date_view = self._calendar_week is not None
        self.week_heading.configure(text=f"{start.month} 月 {start.day} 日起" if date_view else f"第 {week} 周")
        self.week_spinbox.state(["disabled"] if date_view else ["!disabled"])
        self.current_week_button.configure(text=(
            "返回周次" if date_view else "回到本周" if self.term_start else "设置开学日期"
        ))
        if start is None:
            courses = self.manager.get_courses_for_week(week)
            self.table_frame.update_table(generate_schedule(courses, week), None,
                                          week=week, period_times=self.period_times)
            self.week_date_label.configure(text="设置学期起始日期后可显示日期并启用提醒")
            return

        days = [self.resolve_calendar_day(start + datetime.timedelta(days=index)) for index in range(7)]
        end = days[-1].date
        date = datetime.date.today()
        today = date.weekday() if start <= date <= end else None
        self.table_frame.update_days(days, today, self.period_times)
        first_date = f"{start.year}年{start.month}月{start.day}日"
        last_date = f"{end.month}月{end.day}日"
        if start.year != end.year:
            last_date = f"{end.year}年{last_date}"
        count = len({lesson.course.id for day in days for lesson in day.lessons})
        events = sum(len(day.events) for day in days)
        summary = f"{count} 门课程" if count else "本周没有课程"
        if events:
            summary += f" · {events} 项日程"
        self.week_date_label.configure(text=f"{first_date} – {last_date}   ·   {summary}")

    def _on_week_changed(self, *_args):
        self.refresh_schedule()

    def _last_calendar_week(self):
        if self.term_start is None:
            return 999999
        first, _ = get_week_date_range(1, self.term_start)
        return ((datetime.date.max - first).days - 6) // 7 + 1

    def _valid_week(self, value):
        return not value or (
            len(value) <= 6 and value.isascii() and value.isdecimal()
            and 1 <= int(value) <= self._last_calendar_week()
        )

    def _get_selected_week(self) -> int:
        try:
            return min(max(1, self.current_week.get()), self._last_calendar_week())
        except (tk.TclError, ValueError):
            return 1

    def _step_week(self, offset):
        if self._calendar_week is not None:
            try:
                date = self._calendar_week + datetime.timedelta(weeks=offset)
            except OverflowError:
                return
            self.show_calendar_date(date)
            return
        week = min(max(1, self._get_selected_week() + offset), self._last_calendar_week())
        self.current_week.set(week)

    def _go_current_week(self):
        if self._calendar_week is not None:
            self._calendar_week = None
            self.refresh_schedule()
        elif self.term_start:
            self._set_to_actual_week()
        else:
            self._open_settings()

    def _set_to_actual_week(self):
        self._calendar_week = None
        self.agenda.date = datetime.date.today()
        actual = get_current_week(self.term_start) if self.term_start else 1
        if self.term_start is None and not self.manager.get_all():
            self._calendar_week = self.agenda.date - datetime.timedelta(days=self.agenda.date.weekday())
        self.week_spinbox.configure(to=min(max(60, actual), self._last_calendar_week()))
        self.current_week.set(actual)

    @staticmethod
    def _parse_term_start(value):
        date = parse_date_str(value) if isinstance(value, str) else None
        if date is not None:
            try:
                get_week_date_range(1, date)
            except OverflowError:
                return None
        return date

    def _import_json(self):
        self._import_file("JSON", load_from_json)

    def _import_csv(self):
        self._import_file("CSV", load_from_csv)

    def _import_file(self, extension, load):
        path = filedialog.askopenfilename(
            title=f"选择 {extension} 文件", filetypes=[(f"{extension} 文件", f"*.{extension.lower()}")],
            parent=self.root,
        )
        if not path:
            return
        try:
            courses = load(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("导入失败", str(error), parent=self.root)
            return
        staged = self.manager.copy()
        existing = self.manager.get_all()
        keys = {self._import_key(course) for course in existing}
        imported = 0
        details = []
        for course in courses:
            key = self._import_key(course)
            if key in keys:
                continue
            keys.add(key)
            new_course = replace(course, id=0)
            details.append(format_conflict_message(new_course, find_conflicts(new_course, staged.get_all())))
            staged.add_course(new_course)
            imported += 1
        if imported:
            message = "\n".join(detail for detail in details if detail)
            if not self._confirm_conflicts(message) or not self._commit_courses(staged):
                return
        messagebox.showinfo(
            "导入完成", f"已导入 {imported} 门课程，跳过 {len(courses) - imported} 门重复课程。",
            parent=self.root,
        )

    @staticmethod
    def _import_key(course):
        sessions = frozenset(
            (tuple(sorted(set(session.weeks))), tuple(sorted(set(session.periods))),
             session.classroom, session.teacher or course.teacher)
            for session in course.arrangements()
        )
        return course.course_name, course.teacher, course.credits, course.nature, sessions

    def _current_backup(self):
        return backup.current(self.manager.get_all(), self.calendar, self.term_start,
                              self.period_times, self.reminder_enabled, self.reminder_minutes)

    def _export_full_backup(self):
        if self._load_error or self._calendar_error:
            messagebox.showerror("无法导出", "请先修复读取失败的本地数据。", parent=self.root)
            return
        path = filedialog.asksaveasfilename(
            title="导出完整备份", initialfile="CourseTable-backup.json", defaultextension=".json",
            filetypes=[("JSON 备份", "*.json")], parent=self.root,
        )
        if path:
            try:
                backup.write(path, self._current_backup())
            except (OSError, ValueError) as error:
                messagebox.showerror("导出备份失败", str(error), parent=self.root)
            else:
                messagebox.showinfo("备份已导出", path, parent=self.root)

    def _restore_full_backup(self):
        if self._load_error or self._calendar_error:
            messagebox.showerror("无法恢复", "请先修复读取失败的本地数据。", parent=self.root)
            return
        path = filedialog.askopenfilename(
            title="恢复完整备份", filetypes=[("JSON 备份", "*.json")], parent=self.root,
        )
        if not path:
            return
        try:
            incoming = backup.read(path)
            calendar = incoming.calendar
            summary = (f"课程 {len(incoming.courses)} 门，日程 {len(calendar.events)} 个，待办 {len(calendar.tasks)} 项，"
                       f"假期 {len(calendar.holidays)} 条，调课 {len(calendar.adjustments)} 条。")
            if not messagebox.askyesno(
                "恢复完整备份", summary + "\n\n替换当前课表和校历？当前数据会先保存为恢复前备份。",
                parent=self.root,
            ):
                return
            backup.restore(incoming, self._current_backup())
        except (OSError, ValueError) as error:
            messagebox.showerror("恢复备份失败", str(error), parent=self.root)
            return
        manager = CourseManager()
        for course in incoming.courses:
            manager.add_course(course)
        self.manager = self.course_list.manager = manager
        self.calendar = calendar
        self.term_start = self._parse_term_start(incoming.settings["term_start"])
        self.period_times = validate_period_times(incoming.settings["period_times"])
        self.reminder_enabled = incoming.settings["reminder_enabled"]
        self.reminder_minutes = incoming.settings["reminder_minutes"]
        self._notified.clear()
        self.course_list.refresh()
        self.calendar_ui.events.refresh()
        self.calendar_ui.rules.refresh()
        self._set_to_actual_week()
        self.refresh_schedule()
        self._update_reminder_state()
        messagebox.showinfo("备份已恢复", summary, parent=self.root)

    def _export_json(self):
        """导出课程到 JSON 文件。"""
        path = filedialog.asksaveasfilename(
            title="保存 JSON 文件",
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json")],
        )
        if not path:
            return
        try:
            save_to_json(self.manager.get_all(), path)
            messagebox.showinfo("导出成功", f"已导出到 {path}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _export_csv(self):
        """导出课程到 CSV 文件。"""
        path = filedialog.asksaveasfilename(
            title="保存 CSV 文件",
            defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv")],
        )
        if not path:
            return
        try:
            save_to_csv(self.manager.get_all(), path)
            messagebox.showinfo("导出成功", f"已导出到 {path}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _clear_all(self):
        if messagebox.askyesno("确认", "确定要清空所有课程吗？", parent=self.root):
            self._delete_courses({course.id for course in self.manager.get_all()})

    def _show_week_courses(self):
        week = self._get_selected_week()
        start = self._visible_week_start()
        if start is None:
            courses = self.manager.get_courses_for_week(week)
            lines = [f"{course.course_name}：{'; '.join(self._describe_arrangements(course, week))}"
                     for course in courses]
        else:
            days = [self.resolve_calendar_day(start + datetime.timedelta(days=index)) for index in range(7)]
            lines = [f"{day.date:%m-%d} {lesson.start:%H:%M}  {lesson.course.course_name}  {lesson.classroom}"
                     for day in days for lesson in day.lessons]
        messagebox.showinfo("本周课程", "\n".join(lines) or "本周没有课程", parent=self.root)

    def _load_default_data(self):
        try:
            ensure_user_data()
            for course in load_from_json(DEFAULT_JSON_PATH):
                self.manager.add_course(course)
            self.course_list.refresh()
        except (OSError, ValueError) as error:
            self._load_error = error
            messagebox.showerror("读取课表失败", str(error), parent=self.root)

    def _update_reminder_state(self):
        if self._reminder_job is not None:
            self.root.after_cancel(self._reminder_job)
            self._reminder_job = None
        if self._has_reminders():
            self._reminder_job = self.root.after(100, self._poll_reminders)

    def _has_reminders(self):
        return (self.term_start and self.reminder_enabled or
                any(event.reminder is not None for event in self.calendar.events) or
                any(not task.done and task.reminder is not None for task in self.calendar.tasks))

    def _poll_reminders(self):
        self._reminder_job = None
        now = datetime.datetime.now()
        upcoming = upcoming_classes(
            self.manager.get_all(), self.term_start, now, self.period_times, self.reminder_minutes,
            calendar=self.calendar,
        ) if self.reminder_enabled else []
        recent = now.date().isoformat()
        self._notified = {key for key in self._notified if key[:10] >= recent}
        lines = []
        for occurrence in upcoming:
            key = f"{occurrence.start.isoformat()}:{occurrence.course.id}:{occurrence.course.course_name}"
            if key in self._notified:
                continue
            self._notified.add(key)
            minutes = max(0, math.ceil((occurrence.start - now).total_seconds() / 60))
            starts = f"{occurrence.start:%H:%M}"
            when = f"{minutes} 分钟后（{starts}）" if minutes else f"现在（{starts}）"
            location = " · ".join(filter(None, (occurrence.classroom, occurrence.teacher)))
            lines.append(f"{when}  {occurrence.course.course_name}" + (f"\n{location}" if location else ""))
        for when, identity, title, location in self.calendar.alerts(now):
            key = f"{when.isoformat()}:{identity}"
            if key not in self._notified:
                self._notified.add(key)
                lines.append(f"{when:%m/%d %H:%M}  {title}  {location}")
        if lines:
            try:
                save_config({"reminder_history": sorted(self._notified)})
            except (OSError, ValueError):
                pass
            messagebox.showinfo("课程与日程提醒", "\n\n".join(lines), parent=self.root)
        if self._reminder_job is None and self._has_reminders():
            self._reminder_job = self.root.after(30000, self._poll_reminders)


# ---------------------------------------------------------------------------
# 程序入口
# ---------------------------------------------------------------------------

def main():
    """程序入口函数。"""
    root = tk.Tk()
    MainApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
