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

import datetime
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import List, Dict, Optional

from logic import (
    WEEKDAY_NAMES_CN,
    PERIOD_TIMES,
    NUM_PERIODS,
    DEFAULT_TERM_START,
    CourseManager,
    ReminderScheduler,
    check_reminders,
    date_to_week,
    format_periods,
    format_week_range,
    generate_schedule,
    get_current_week,
    get_current_weekday,
    get_week_date_range,
    get_week_start_date,
    parse_date_str,
    parse_periods,
    parse_week_range,
)
from model import Course
from storage import (
    DATA_DIR,
    DEFAULT_JSON_PATH,
    ensure_user_data,
    load_config,
    load_from_csv,
    load_from_json,
    resource_base,
    save_config,
    save_to_csv,
    save_to_json,
)

# 课程单元格背景颜色
COLORS = {
    "header": "#1a5276",
    "header_text": "#ffffff",
    "period_col": "#d5d8dc",
    "today": "#fff3cd",
    "cell_empty": "#ffffff",
    "course_bg_0": "#aed6f1",
    "course_bg_1": "#abebc9",
    "course_bg_2": "#f9a8d9",
    "course_bg_3": "#f5b041",
    "course_bg_4": "#d7bde2",
    "course_bg_5": "#a3e4d7",
    "course_bg_6": "#f8c471",
}



class ScheduleTableFrame(ttk.Frame):
    """课表表格显示组件。

    使用 Grid 布局，每行代表一个节次，每列代表一天。
    支持多节次课程的 rowspan 显示。
    """

    _cell_labels: List[List[Optional[tk.Label]]]

    def __init__(self, parent, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)
        self._cell_labels = []
        self._build_table()

    def _build_table(self):
        """初始化表头和固定行/列。"""
        for child in self.grid_slaves():
            child.destroy()

        self._cell_labels = [[None] * 8 for _ in range(NUM_PERIODS + 1)]

        # --- 表头行 ---
        corner = tk.Label(self, text="节次", bg=COLORS["header"],
                          fg=COLORS["header_text"], height=2,
                          font=("微软雅黑", 10, "bold"))
        corner.grid(row=0, column=0, sticky="nsew", padx=1, pady=1)

        for d in range(7):
            label = tk.Label(
                self,
                text=WEEKDAY_NAMES_CN[d],
                bg=COLORS["header"],
                fg=COLORS["header_text"],
                height=2,
                font=("微软雅黑", 10, "bold"),
            )
            label.grid(row=0, column=d + 1, sticky="nsew", padx=1, pady=1)
            self._cell_labels[0][d + 1] = label


        # --- 节次行标题 + 内容单元格 ---
        for p in range(1, NUM_PERIODS + 1):
            time_info = PERIOD_TIMES.get(p, ("", ""))
            period_text = f"{p}\n{time_info[0]}-{time_info[1]}"
            label = tk.Label(
                self, text=period_text,
                bg=COLORS["period_col"],
                height=2,
                font=("微软雅黑", 8),
            )
            label.grid(row=p, column=0, sticky="nsew", padx=1, pady=1)
            self._cell_labels[p][0] = label

            for d in range(7):
                cell = tk.Label(
                    self, text="",
                    bg=COLORS["cell_empty"],
                    height=2,
                    font=("微软雅黑", 8),
                    relief="solid",
                    borderwidth=0.5,
                    anchor="nw",
                    padx=3,
                    pady=2,
                )
                cell.grid(row=p, column=d + 1, sticky="nsew", padx=1, pady=1)
                self._cell_labels[p][d + 1] = cell

        # 行列权重 + 最小尺寸，确保缩放时单元格不塌陷
        for r in range(NUM_PERIODS + 1):
            self.grid_rowconfigure(r, weight=1, minsize=50)
        for col in range(8):
            self.grid_columnconfigure(col, weight=1, minsize=60)


    def update_table(
        self,
        schedule: Dict[int, Dict[int, List[Course]]],
        today: Optional[int] = None,
    ):
        """用课表数据更新表格显示。"""
        # 清空所有单元格
        for r in range(1, NUM_PERIODS + 1):
            for c in range(1, 8):
                if self._cell_labels[r][c]:
                    self._cell_labels[r][c].config(
                        text="", bg=COLORS["cell_empty"],
                        highlightthickness=0,
                    )
                    # 重置 grid（移除可能的 rowspan）
                    self._cell_labels[r][c].grid(
                        row=r, column=c, sticky="nsew", padx=1, pady=1
                    )

        color_keys = ["course_bg_0", "course_bg_1", "course_bg_2",
                      "course_bg_3", "course_bg_4", "course_bg_5", "course_bg_6"]
        color_idx = 0
        cell_assignments: List[tuple] = []

        for weekday in range(7):
            for period in range(1, NUM_PERIODS + 1):
                courses_here = schedule.get(weekday, {}).get(period, [])
                for course in courses_here:
                    for wd, s, e in course.periods:
                        if wd == weekday and s <= period <= e:
                            cell_assignments.append((weekday, s, e, course, s))
                            break

        # 去重
        seen: set = set()
        unique = []
        for wd, s, e, course, sort_key in cell_assignments:
            key = (wd, s, course.id)
            if key not in seen:
                seen.add(key)
                unique.append((wd, s, e, course, sort_key))

        unique.sort(key=lambda x: (x[4], x[0]))

        for weekday, start_p, end_p, course, _ in unique:
            span = end_p - start_p + 1
            if start_p + span - 1 > NUM_PERIODS:
                span = NUM_PERIODS - start_p + 1

            label = self._cell_labels[start_p][weekday + 1]
            if label is None:
                continue

            color = COLORS[color_keys[color_idx % len(color_keys)]]
            color_idx += 1

            text = course.course_name
            if course.classroom:
                text += f"\n{course.classroom}"

            label.config(
                text=text,
                bg=color,
                height=2,
                font=("微软雅黑", 8),
                anchor="center",
            )
            label.grid(row=start_p, column=weekday + 1, rowspan=span,
                       sticky="nsew", padx=1, pady=1)

            # 隐藏 rowspan 覆盖的单元格（仅 grid_remove，不要重新 grid，
            # 否则空白单元格会重新出现并遮挡 rowspan 标签）
            for r in range(start_p + 1, start_p + span):
                if r <= NUM_PERIODS and self._cell_labels[r][weekday + 1] is not None:
                    covered = self._cell_labels[r][weekday + 1]
                    covered.grid_remove()

            # 高亮今日（使用边框突出，不覆盖课程背景颜色）
            if today is not None and weekday == today:
                label.config(highlightbackground="#e74c3c",
                             highlightthickness=2)

            

# ---------------------------------------------------------------------------
# 课程输入表单
# ---------------------------------------------------------------------------

class CourseInputFrame(ttk.LabelFrame):
    """课程录入表单组件。"""

    def __init__(self, parent, on_add_callback=None, *args, **kwargs):
        super().__init__(parent, text="添加课程", *args, **kwargs)
        self.on_add_callback = on_add_callback
        self._build_widgets()

    def _build_widgets(self):
        """构建表单控件。"""
        # 第一行：课程名、教师、学分
        ttk.Label(self, text="课程名：").grid(row=0, column=0, sticky="e", padx=5, pady=3)
        self.name_entry = ttk.Entry(self, width=15)
        self.name_entry.grid(row=0, column=1, padx=5, pady=3)

        ttk.Label(self, text="教师：").grid(row=0, column=2, sticky="e", padx=5, pady=3)
        self.teacher_entry = ttk.Entry(self, width=10)
        self.teacher_entry.grid(row=0, column=3, padx=5, pady=3)

        ttk.Label(self, text="学分：").grid(row=0, column=4, sticky="e", padx=5, pady=3)
        self.credits_entry = ttk.Entry(self, width=6)
        self.credits_entry.grid(row=0, column=5, padx=5, pady=3)

        # 第二行：周数范围、节次、教室
        ttk.Label(self, text="周数范围：").grid(row=1, column=0, sticky="e", padx=5, pady=3)
        self.weeks_entry = ttk.Entry(self, width=15)
        self.weeks_entry.grid(row=1, column=1, padx=5, pady=3)
        self.weeks_entry.insert(0, "2-11")

        ttk.Label(self, text="节次：").grid(row=1, column=2, sticky="e", padx=5, pady=3)
        self.periods_entry = ttk.Entry(self, width=20)
        self.periods_entry.grid(row=1, column=3, padx=5, pady=3)
        self.periods_entry.insert(0, "周二3-4节")

        ttk.Label(self, text="教室：").grid(row=1, column=4, sticky="e", padx=5, pady=3)
        self.classroom_entry = ttk.Entry(self, width=10)
        self.classroom_entry.grid(row=1, column=5, padx=5, pady=3)

        # 按钮
        self.add_btn = ttk.Button(self, text="添加课程", command=self._on_add)
        self.add_btn.grid(row=2, column=0, padx=5, pady=5)

        self.clear_btn = ttk.Button(self, text="清空表单", command=self._clear_form)
        self.clear_btn.grid(row=2, column=1, padx=5, pady=5)

        ttk.Label(self, text="格式说明：周数如 2-11 或 1,3,5；"
                              "节次如 周二3-4节 或 周三5-6节,周五7-8节",
                  foreground="#888888", font=("微软雅黑", 8)).grid(
            row=2, column=2, columnspan=6, sticky="w", padx=5, pady=5)

    def _on_add(self):
        """处理添加课程按钮点击。"""
        try:
            course = Course(
                course_name=self.name_entry.get().strip(),
                teacher=self.teacher_entry.get().strip(),
                credits=float(self.credits_entry.get().strip() or "0"),
                weeks=parse_week_range(self.weeks_entry.get()),
                periods=parse_periods(self.periods_entry.get()),
                classroom=self.classroom_entry.get().strip(),
            )
            if not course.course_name:
                raise ValueError("请输入课程名称")
            if not course.weeks:
                raise ValueError("请输入周数范围")
            if not course.periods:
                raise ValueError("请输入节次")

            if self.on_add_callback:
                self.on_add_callback(course)
            self._clear_form()
        except ValueError as e:
            messagebox.showerror("输入错误", str(e))

    def _clear_form(self):
        """清空表单。"""
        self.name_entry.delete(0, tk.END)
        self.teacher_entry.delete(0, tk.END)
        self.credits_entry.delete(0, tk.END)
        self.weeks_entry.delete(0, tk.END)
        self.weeks_entry.insert(0, "2-11")
        self.periods_entry.delete(0, tk.END)
        self.periods_entry.insert(0, "周二3-4节")
        self.classroom_entry.delete(0, tk.END)



# ---------------------------------------------------------------------------
# 课程列表侧边栏
# ---------------------------------------------------------------------------

class CourseListFrame(ttk.LabelFrame):
    """课程列表组件，显示所有课程并支持删除。"""

    def __init__(self, parent, manager: CourseManager,
                 on_refresh=None, on_change=None, *args, **kwargs):
        super().__init__(parent, text="课程列表", *args, **kwargs)
        self.manager = manager
        self.on_refresh = on_refresh
        self.on_change = on_change
        self._build_widgets()

    def _build_widgets(self):
        self.tree = ttk.Treeview(
            self,
            columns=("name", "teacher", "credits", "weeks", "periods", "nature", "classroom"),
            show="headings",
            height=8,
        )
        headings = [
            ("name", "课程名", 90),
            ("teacher", "教师", 60),
            ("credits", "学分", 40),
            ("weeks", "周数", 70),
            ("periods", "节次", 100),
            ("nature", "课程性质", 70),
            ("classroom", "教室", 60),
        ]
        for col, text, width in headings:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, stretch=True)
        self.tree.pack(fill="both", expand=True, padx=5, pady=5)

        # 删除按钮
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill="x", padx=5, pady=5)
        ttk.Button(btn_frame, text="删除选中",
                   command=self._delete_selected).pack(
            side="left", fill="x", expand=True, padx=2)
        ttk.Button(btn_frame, text="刷新",
                   command=self._refresh).pack(
            side="right", fill="x", expand=True, padx=2)

    def refresh(self):
        """刷新课程列表显示。"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        for course in self.manager.get_all():
            self.tree.insert("", "end",
                             values=(
                                 course.course_name,
                                 course.teacher,
                                 str(course.credits),
                                 format_week_range(course.weeks),
                                 format_periods(course.periods),
                                 course.nature,
                                 course.classroom,
                             ),
                             iid=str(course.id))

    def _delete_selected(self):
        """删除选中的课程。"""
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("提示", "请先选择要删除的课程")
            return
        for item_id in selected:
            course_id = int(item_id)
            self.manager.remove_course(course_id)
        self.refresh()
        if self.on_refresh:
            self.on_refresh()
        if self.on_change:
            self.on_change()

    def _refresh(self):
        """内部刷新按钮。"""
        self.refresh()
        if self.on_refresh:
            self.on_refresh()



# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------

class MainApp:
    """
    主窗口类。

    布局：
        ┌─────────────────────────────────────────┐
        │  工具栏：导入 / 导出 / 刷新 / 周数选择   │
        ├─────────────────────────────────────────┤
        │  课表表格                               │
        ├────────────────────┬───────────────────┤
        │  课程录入表单       │  课程列表         │
        └────────────────────┴───────────────────┘
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("课程课表生成器")
        # 默认窗口大小；课表区域超出时自动出现滚动条
        self.root.geometry("1180x800")
        self.root.update_idletasks()
        # 窗口居中显示
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = 1180, 800
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        # 允许缩小窗口：缩小后课表区保留自然尺寸并出现滚动条，
        # 不会再出现“窗口小了只显示一半”的情况
        self.root.minsize(850, 580)

        # 数据模型
        self.manager = CourseManager()
        self.current_week = tk.IntVar(value=1)
        self.reminder_enabled = tk.BooleanVar(value=False)
        self.reminder_minutes = tk.IntVar(value=30)

        # 学期起始日期（从配置文件加载，可自定义）
        self.term_start: datetime.date = self._load_term_start()
        self.term_start_str = tk.StringVar(value=self.term_start.isoformat())

        # 提醒调度器
        self._reminder_scheduler: Optional[ReminderScheduler] = None

        self._build_menu()
        self._build_toolbar()
        self._build_content()

        # 加载默认数据
        self._load_default_data()

        # 周数改变时自动刷新课表
        self.current_week.trace_add("write", self._on_week_changed)

        # 启动时自动跳到“当前周”（按自定义起始日期计算）
        self._set_to_actual_week()
        self.refresh_schedule()

        # 启动提醒检查（如果启用）
        self._update_reminder_state()

    def _build_menu(self):
        """构建菜单栏。"""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="文件", menu=file_menu)
        file_menu.add_command(label="导入 JSON...", command=self._import_json)
        file_menu.add_command(label="导入 CSV...", command=self._import_csv)
        file_menu.add_separator()
        file_menu.add_command(label="导出 JSON...", command=self._export_json)
        file_menu.add_command(label="导出 CSV...", command=self._export_csv)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.root.quit)

        tools_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="工具", menu=tools_menu)
        tools_menu.add_command(label="清空全部课程", command=self._clear_all)
        tools_menu.add_command(label="显示本周课程", command=self._show_week_courses)

    def _build_toolbar(self):
        """构建工具栏。"""
        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill="x", padx=10, pady=5)

        ttk.Button(toolbar, text="刷新课表",
                   command=self.refresh_schedule).pack(side="left", padx=5)

        ttk.Button(toolbar, text="保存课表",
                   command=lambda: self._save_courses(show_message=True)).pack(
            side="left", padx=5)

        ttk.Label(toolbar, text="当前周数：").pack(side="left", padx=5)
        self.week_spinbox = tk.Spinbox(
            toolbar, from_=1, to=60, width=4,
            textvariable=self.current_week,
            font=("微软雅黑", 10),
        )
        self.week_spinbox.pack(side="left", padx=5)

        ttk.Button(toolbar, text="设为当前周",
                   command=self._set_current_week).pack(side="left", padx=5)

        # 选定的周对应的日期范围（周数变动后自动更新）
        self.week_date_label = ttk.Label(
            toolbar, text="", foreground="#0b5394",
            font=("微软雅黑", 9, "bold"),
        )
        self.week_date_label.pack(side="left", padx=8)

        ttk.Label(toolbar, text=f"今天是{WEEKDAY_NAMES_CN[get_current_weekday()]}",
                  font=("微软雅黑", 9, "bold")).pack(side="left", padx=8)

        # 学期起始日期设置
        ttk.Label(toolbar, text="起始日期：").pack(side="left", padx=5)
        self.term_start_entry = tk.Entry(
            toolbar, width=12, textvariable=self.term_start_str,
            font=("微软雅黑", 10),
        )
        self.term_start_entry.pack(side="left", padx=2)
        self.term_start_entry.bind(
            "<Return>", lambda _e: self._apply_term_start()
        )
        ttk.Button(toolbar, text="设置",
                   command=self._apply_term_start).pack(side="left", padx=2)
        ttk.Label(toolbar, text="(YYYY-MM-DD)", foreground="#888888",
                  font=("微软雅黑", 8)).pack(side="left", padx=2)

        # 提醒开关
        self.reminder_chk = ttk.Checkbutton(
            toolbar, text="课前提醒",
            variable=self.reminder_enabled,
            command=self._toggle_reminder,
        )
        self.reminder_chk.pack(side="right", padx=5)

        ttk.Label(toolbar, text="提前(分钟)：").pack(side="right", padx=2)
        self.reminder_spin = tk.Spinbox(
            toolbar, from_=1, to=120, width=4,
            textvariable=self.reminder_minutes,
        )
        self.reminder_spin.pack(side="right", padx=2)


    def _build_content(self):
        """构建主内容区域。

        布局：
            ┌───────────────────────────────────────────┐
            │  课程录入表单（占满整行宽度）                │
            ├──────────────────────────────┬────────────┤
            │  课表表格（可滚动，跟随窗口缩放）│  课程列表  │
            └──────────────────────────────┴────────────┘
        """
        # ---- 顶部：课程录入表单 ----
        self.input_frame = CourseInputFrame(
            self.root, on_add_callback=self._on_course_added
        )
        self.input_frame.pack(fill="x", padx=10, pady=(5, 0))

        # ---- 下方：课表 + 右侧课程列表 ----
        content = ttk.Frame(self.root)
        content.pack(fill="both", expand=True, padx=10, pady=5)
        self._content = content

        content.grid_columnconfigure(0, weight=3)  # 课表占大部分宽度
        content.grid_columnconfigure(1, weight=1)
        content.grid_rowconfigure(0, weight=1)

        # 课表表格（带滚动条，窗口缩小时不至于显示不全）
        table_container = ttk.LabelFrame(content, text="本周课表")
        table_container.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        # 滚动画布
        self._table_canvas = tk.Canvas(
            table_container, borderwidth=0, highlightthickness=0,
            height=480,  # 固定高度，超出则滚动
        )
        vsbar = ttk.Scrollbar(table_container, orient="vertical",
                              command=self._table_canvas.yview)
        hsbar = ttk.Scrollbar(table_container, orient="horizontal",
                              command=self._table_canvas.xview)
        self._table_canvas.configure(yscrollcommand=vsbar.set,
                                     xscrollcommand=hsbar.set)

        # 布局
        self._table_canvas.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        vsbar.grid(row=0, column=1, sticky="ns", padx=(0, 5))
        hsbar.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        table_container.grid_columnconfigure(0, weight=1)
        table_container.grid_rowconfigure(0, weight=1)

        # 将表格放入画布
        self.table_frame = ScheduleTableFrame(self._table_canvas)
        self._table_window_id = self._table_canvas.create_window(
            (0, 0), window=self.table_frame, anchor="nw"
        )

        # 画布尺寸变化时，拉伸表格以填满窗口；
        # 窗口小于表格自然大小时，保留自然尺寸并出现滚动条，
        # 从而避免“窗口小了就只显示一半”的问题。
        def _on_canvas_configure(event):
            cw, ch = event.width, event.height
            try:
                req_w = self.table_frame.winfo_reqwidth()
                req_h = self.table_frame.winfo_reqheight()
            except tk.TclError:
                return
            target_w = max(cw, req_w)
            target_h = max(ch, req_h)
            self._table_canvas.itemconfigure(
                self._table_window_id, width=target_w, height=target_h
            )
            self._table_canvas.configure(
                scrollregion=self._table_canvas.bbox("all")
            )

        self._table_canvas.bind("<Configure>", _on_canvas_configure)

        # 鼠标滚轮滚动（仅当鼠标指针位于课表上方时才滚动课表，
        # 不会干扰课程列表等其它控件的自身滚动）
        def _on_mousewheel(event):
            try:
                under = self.root.winfo_containing(
                    event.x_root, event.y_root
                )
            except Exception:
                under = None
            if under is None:
                return
            w = under
            while w is not None and w is not self.root:
                if w is self._table_canvas:
                    if event.delta:
                        # Windows: delta 是 120 的倍数，上滚为正
                        step = int(-event.delta / 120)
                        self._table_canvas.yview_scroll(step, "units")
                    return
                w = w.master

        self._table_canvas.bind_all("<MouseWheel>", _on_mousewheel)

        # 右侧：课程列表
        right_panel = ttk.Frame(content)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
        right_panel.grid_rowconfigure(0, weight=1)

        self.course_list = CourseListFrame(
            right_panel, self.manager,
            on_refresh=self.refresh_schedule,
            on_change=self._save_courses,
        )
        self.course_list.pack(fill="both", expand=True, pady=5)

    def _on_course_added(self, course: Course):
        """当表单添加课程时调用。"""
        self.manager.add_course(course)
        self.course_list.refresh()
        self.refresh_schedule()
        self._update_reminder_state()
        self._save_courses()
        messagebox.showinfo("提示", f"已添加课程：{course.course_name}")

    def _save_courses(self, show_message: bool = False) -> bool:
        """将当前课程列表持久化到用户数据目录。

        Args:
            show_message: 是否弹出保存结果提示。

        Returns:
            bool — 保存是否成功。
        """
        try:
            save_to_json(self.manager.get_all(), DEFAULT_JSON_PATH)
            if show_message:
                messagebox.showinfo(
                    "保存成功",
                    f"课表已成功保存！\n\n保存位置：\n{DEFAULT_JSON_PATH}",
                )
            return True
        except Exception as e:
            messagebox.showerror(
                "保存失败",
                f"课表保存失败！\n\n异常信息：{e}\n\n尝试保存位置：\n{DEFAULT_JSON_PATH}",
            )
            return False


    def refresh_schedule(self):
        """刷新课表显示。"""
        week = self._get_selected_week()
        courses = self.manager.get_courses_for_week(week)
        schedule = generate_schedule(courses, week)
        # 今日高亮：仅当所选周就是当前周时
        actual_week = get_current_week(self.term_start)
        today = get_current_weekday() if week == actual_week else None
        self.table_frame.update_table(schedule, today=today)
        self._update_week_date_label()
        status = f"第 {week} 周 | {len(courses)} 门课程"
        self.root.title(f"课程课表生成器 - {status}")

    def _on_week_changed(self, *_args):
        """周数变量改变时自动刷新课表。"""
        self.refresh_schedule()

    def _get_selected_week(self) -> int:
        """安全读取当前选中的周数（输入可能为空/非法）。"""
        try:
            return int(self.current_week.get())
        except (tk.TclError, ValueError):
            return 1

    def _set_to_actual_week(self):
        """将周数设为按起始日期计算的当前周。"""
        self.current_week.set(get_current_week(self.term_start))

    def _set_current_week(self):
        """将周数设为当前校历周（trace 会自动刷新课表）。"""
        self._set_to_actual_week()

    def _update_week_date_label(self):
        """刷新工具栏上“第X周: 起始日期~结束日期”标签。"""
        week = self._get_selected_week()
        start, end = get_week_date_range(week, self.term_start)
        self.week_date_label.config(
            text=(
                f"第{week}周: {start.month:02d}月{start.day:02d}日 ~ "
                f"{end.month:02d}月{end.day:02d}日"
            )
        )

    def _load_term_start(self) -> datetime.date:
        """从配置加载学期起始日期，失败时使用默认值。"""
        cfg = load_config()
        d = parse_date_str(cfg.get("term_start", ""))
        return d if d is not None else DEFAULT_TERM_START

    def _apply_term_start(self):
        """读取工具栏输入的起始日期，解析并保存，然后跳到当前周。"""
        raw = self.term_start_str.get()
        d = parse_date_str(raw)
        if d is None:
            messagebox.showerror(
                "日期错误",
                "起始日期格式不正确。\n请使用 YYYY-MM-DD，例如：2024-02-26",
            )
            self.term_start_str.set(self.term_start.isoformat())  # 还原
            return
        self.term_start = d
        self.term_start_str.set(d.isoformat())
        save_config({"term_start": d.isoformat()})
        new_week = get_current_week(d)
        self.current_week.set(new_week)  # trace 自动刷新课表与日期标签
        messagebox.showinfo(
            "已设置",
            f"学期起始日期已设置为：{d.isoformat()}\n"
            f"今天是第 {new_week} 周（{new_week} 周: "
            f"{get_week_date_range(new_week, d)[0].isoformat()} 起）。",
        )

    def _import_json(self):
        """从 JSON 文件导入课程。"""
        path = filedialog.askopenfilename(
            title="选择 JSON 文件",
            filetypes=[("JSON 文件", "*.json")],
        )
        if not path:
            return
        try:
            courses = load_from_json(path)
            for c in courses:
                self.manager.add_course(c)
            self.course_list.refresh()
            self.refresh_schedule()
            self._update_reminder_state()
            self._save_courses()
            messagebox.showinfo("导入成功", f"已导入 {len(courses)} 门课程")
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def _import_csv(self):
        """从 CSV 文件导入课程。"""
        path = filedialog.askopenfilename(
            title="选择 CSV 文件",
            filetypes=[("CSV 文件", "*.csv")],
        )
        if not path:
            return
        try:
            courses = load_from_csv(path)
            for c in courses:
                self.manager.add_course(c)
            self.course_list.refresh()
            self.refresh_schedule()
            self._update_reminder_state()
            self._save_courses()
            messagebox.showinfo("导入成功", f"已导入 {len(courses)} 门课程")
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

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
        """清空所有课程。"""
        if messagebox.askyesno("确认", "确定要清空所有课程吗？"):
            self.manager.clear()
            self.course_list.refresh()
            self.refresh_schedule()
            self._update_reminder_state()
            self._save_courses()

    def _show_week_courses(self):
        """显示当前选中周的所有课程。"""
        week = self._get_selected_week()
        courses = self.manager.get_courses_for_week(week)
        if not courses:
            messagebox.showinfo("提示", f"第 {week} 周没有课程")
            return
        lines = []
        for c in courses:
            lines.append(
                f"  {c.course_name} | {c.teacher} | "
                f"{format_week_range(c.weeks)} | {format_periods(c.periods)} | "
                f"{c.classroom}"
            )
        messagebox.showinfo(
            f"第 {week} 周课程",
            "\n".join(lines),
        )

    def _load_default_data(self):
        """加载课表数据。

        打包后首次运行会把默认课表复制到用户数据目录，
        之后都从用户数据目录读取（程序移动到任何位置都不影响）。
        """
        ensure_user_data()
        if os.path.exists(DEFAULT_JSON_PATH):
            try:
                courses = load_from_json(DEFAULT_JSON_PATH)
                for c in courses:
                    self.manager.add_course(c)
                self.course_list.refresh()
            except Exception as e:
                messagebox.showerror("加载失败", f"读取课表数据失败：\n{e}")

    def _toggle_reminder(self):
        """切换提醒开关。"""
        self._update_reminder_state()

    def _update_reminder_state(self):
        """更新提醒调度器状态。"""
        if self._reminder_scheduler:
            self._reminder_scheduler.stop()
            self._reminder_scheduler = None

        if self.reminder_enabled.get():
            self._reminder_scheduler = ReminderScheduler(
                courses=self.manager.get_all(),
                current_week_func=self._get_reminder_week,
                callback=self._show_reminder,
                interval=60,
                reminder_minutes=self.reminder_minutes.get(),
            )
            self._reminder_scheduler.start()

    def _get_reminder_week(self) -> int:
        """获取用于提醒的周数（使用用户选定的周数）。"""
        return self._get_selected_week()

    def _show_reminder(self, course: Course):
        """显示课前提醒弹窗。"""
        self.root.after(0, lambda: messagebox.showinfo(
            "课前提醒",
            f"距离上课还有 {self.reminder_minutes.get()} 分钟！\n\n"
            f"  课程：{course.course_name}\n"
            f"  教师：{course.teacher}\n"
            f"  教室：{course.classroom}\n"
            f"  节次：{format_periods(course.periods)}\n"
            f"  周数：{format_week_range(course.weeks)}",
        ))



# ---------------------------------------------------------------------------
# 程序入口
# ---------------------------------------------------------------------------

def main():
    """程序入口函数。"""
    root = tk.Tk()
    root.option_add("*Font", ("微软雅黑", 10))
    app = MainApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
