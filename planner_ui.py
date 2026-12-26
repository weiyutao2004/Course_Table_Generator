"""Reusable date/time and course controls plus calendar and task views."""
import calendar
import datetime as dt
import tkinter as tk
from dataclasses import replace
from tkinter import ttk, messagebox
from uuid import uuid4

from calendar_data import Task, Event, REPEATS, parse_clock
from logic import WEEKDAY_NAMES_CN, parse_week_range, format_periods, format_week_range
from model import Session
from ui_style import ACCENT, ACCENT_LIGHT, BG, INK, MUTED, SUBTLE, SURFACE

TODAY = dt.date.today


def popup(parent, title, build):
    """Keep nested pickers modal without losing the editor's original grab."""
    owner = parent.winfo_toplevel()
    window = tk.Toplevel(owner, background=BG)
    window.withdraw()
    window.transient(owner)
    window.title(title)
    window.bind("<Escape>", lambda _: window.destroy())
    frame = ttk.Frame(window, padding=13)
    frame.pack(fill="both", expand=True)
    build(frame, window.destroy)
    window.update_idletasks()
    x = min(owner.winfo_rootx() + 24, window.winfo_screenwidth() - window.winfo_reqwidth() - 10)
    y = min(owner.winfo_rooty() + 44, window.winfo_screenheight() - window.winfo_reqheight() - 55)
    window.geometry(f"+{max(0, x)}+{max(0, y)}")
    window.deiconify()
    window.wait_visibility()
    previous = owner.grab_current()
    window.grab_set()
    window.wait_window()
    if previous and previous.winfo_exists():
        previous.grab_set()


def put(field, value):
    field.delete(0, "end")
    field.insert(0, value)
    field.event_generate("<<Picked>>")


def picker(entry, clock=False):
    def build(frame, close):
        def select(value):
            put(entry, str(value))
            close()

        if clock:
            try:
                current = parse_clock(entry.get())
            except ValueError:
                current = dt.time(9)
            hour = tk.StringVar(frame, f"{current.hour:02}")
            minute = tk.StringVar(frame, f"{current.minute:02}")
            line = ttk.Frame(frame)
            line.pack()
            for var, stop, label in ((hour, 24, "时"), (minute, 60, "分")):
                ttk.Combobox(line, textvariable=var, values=[f"{n:02}" for n in range(stop)],
                             state="readonly", width=5).pack(side="left", pady=8)
                ttk.Label(line, text=label).pack(side="left", padx=5)
            line = ttk.Frame(frame)
            line.pack(pady=6)
            for n in ("00", "15", "30", "45"):
                ttk.Radiobutton(line, text=f":{n}", variable=minute, value=n,
                                style="Nav.TRadiobutton").pack(side="left")
            ttk.Button(frame, text="确定", style="Primary.TButton",
                       command=lambda: select(hour.get() + ":" + minute.get())).pack(fill="x", pady=6)
        else:
            try:
                current = dt.date.fromisoformat(entry.get())
            except ValueError:
                current = TODAY()
            month = MonthGrid(frame, current, select)
            month.pack()
    popup(entry, "选择时间" if clock else "选择日期", build)


def pickable(frame, value, clock=False, width=14):
    row = ttk.Frame(frame)
    entry = ttk.Entry(row, width=width)
    entry.insert(0, value)
    entry.pack(side="left", fill="x", expand=True)
    ttk.Button(row, text="选时间" if clock else "选日期", command=lambda: picker(entry, clock)).pack(side="left", padx=(4, 0))
    if not clock:
        ttk.Button(row, text="今天", command=lambda: put(entry, TODAY().isoformat())).pack(side="left")
    return entry


class MonthGrid(ttk.Frame):
    def __init__(self, parent, selected, on_select, app=None):
        super().__init__(parent)
        self.selected = selected
        self.app = app
        self.on_select = on_select
        self.anchor = selected.replace(day=1)
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 10))
        for text, amount in (("‹", -1), ("›", 1)):
            ttk.Button(bar, text=text, width=2, command=lambda step=amount: self.shift(step)).pack(side="left")
        self.heading = ttk.Label(bar, font=app.appearance.brand if app else "TkDefaultFont")
        self.heading.pack(side="left", padx=8)
        ttk.Button(bar, text="今天", command=lambda: self.choose(TODAY())).pack(side="right")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        self.refresh()

    def choose(self, date):
        self.anchor = date.replace(day=1)
        self.selected = date
        self.on_select(date)
        if self.winfo_exists():
            self.refresh()

    def shift(self, step):
        year, m = divmod(self.anchor.year * 12 + self.anchor.month - 1 + step, 12)
        if 1 <= year <= 9999:
            if self.app:
                self.choose(dt.date(year, m + 1, 1))
            else:
                self.browse(year, m + 1)

    def browse(self, year, month):
        self.anchor = dt.date(year, month, 1)
        self.refresh()

    def refresh(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.heading.configure(text=f"{self.anchor.year} 年 {self.anchor.month} 月")
        for col, name in enumerate(WEEKDAY_NAMES_CN):
            self.body.columnconfigure(col, weight=1, uniform="day")
            ttk.Label(self.body, text=name, anchor="center", style="Muted.TLabel").grid(row=0, column=col, pady=4)
        weeks = calendar.Calendar().monthdayscalendar(self.anchor.year, self.anchor.month)
        for row in range(1, 7):
            self.body.rowconfigure(row, weight=int(row <= len(weeks)), uniform="week" if row <= len(weeks) else "")
        for row, week in enumerate(weeks, 1):
            for col, n in enumerate(week):
                if not n:
                    continue
                d = self.anchor.replace(day=n)
                text = str(n)
                if self.app:
                    plan = self.app.resolve_calendar_day(d)
                    due = sum(t.due == d and not t.done for t in self.app.calendar.tasks)
                    count = len(plan.events) + len(plan.lessons)
                    tags = ([f"{count} 项"] if count else []) + ([f"{due} 待办"] if due else [])
                    titles = [t.title for t in self.app.calendar.tasks if t.due == d and not t.done]
                    titles += [e.label for e in plan.events] + list(plan.holidays)
                    text += "\n" + " · ".join(tags) + "\n" + (titles[0][:7] if titles else "")
                chosen = d == self.selected
                b = tk.Button(self.body, text=text, width=3, height=3 if self.app else 1,
                              relief="flat", bd=0, padx=6, pady=6,
                              bg=ACCENT if chosen else ACCENT_LIGHT if d == TODAY() else SURFACE,
                              fg=SURFACE if chosen else INK, activebackground=ACCENT_LIGHT,
                              cursor="hand2", command=lambda day=d: self.choose(day))
                b.grid(row=row, column=col, sticky="nsew", padx=2, pady=2)



def session_picker(parent, insert, rooms, day=0, first=1, last=2, week=None, existing=None):
    if existing:
        day, first, last = existing.periods[0]
    def build(frame, close):
        weekday = tk.StringVar(frame, WEEKDAY_NAMES_CN[day])
        start, end = tk.IntVar(frame, first), tk.IntVar(frame, last)
        weeks = tk.StringVar(frame, format_week_range(existing.weeks) if existing else "1-16")
        ttk.Label(frame, text="上课日").pack(anchor="w")
        days = ttk.Frame(frame)
        days.pack(pady=6)
        for name in WEEKDAY_NAMES_CN:
            ttk.Radiobutton(days, text=name, variable=weekday, value=name,
                            style="Nav.TRadiobutton").pack(side="left")
        label = ttk.Label(frame)
        label.pack(anchor="w", pady=(6, 0))
        grid = ttk.Frame(frame)
        grid.pack(fill="x")
        pending = None
        buttons = []

        def mark(n=None):
            nonlocal pending
            if n is not None:
                if pending is None:
                    start.set(n)
                    end.set(n)
                    pending = n
                else:
                    start.set(min(pending, n))
                    end.set(max(pending, n))
                    pending = None
            label.configure(text=f"第 {start.get()} – {end.get()} 节    ·    点选起止节，单节只点一次")
            for i, button in enumerate(buttons, 1):
                button.configure(style="Primary.TButton" if start.get() <= i <= end.get() else "TButton")

        for i in range(12):
            b = ttk.Button(grid, text=str(i + 1), width=4, command=lambda n=i+1: mark(n))
            b.grid(row=i // 6, column=i % 6, sticky="ew", padx=2, pady=2)
            buttons.append(b)
            grid.columnconfigure(i % 6, weight=1)
        mark()
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(12, 4))
        ttk.Label(row, text="学期周数").pack(side="left")
        length = tk.StringVar(frame, "16")
        ttk.Spinbox(row, from_=1, to=60, textvariable=length, width=4, state="readonly").pack(side="left", padx=5)

        def preset(step, base):
            count = int(length.get())
            weeks.set(f"1-{count}" if step == 1 else ",".join(map(str, range(base, count + 1, step))))

        for name, step, base in (("每周", 1, 1), ("单周", 2, 1), ("双周", 2, 2)):
            ttk.Button(row, text=name, command=lambda s=step, b=base: preset(s, b)).pack(side="left")
        length.trace_add("write", lambda *_: preset(1, 1))
        if week:
            ttk.Button(row, text="本周", command=lambda: weeks.set(str(week))).pack(side="left")
        ttk.Entry(frame, textvariable=weeks).pack(fill="x")
        ttk.Label(frame, text="点选按钮可增减单周，也可直接编辑上方范围", style="Muted.TLabel").pack(anchor="w")

        def toggle(n):
            try:
                active = {m for a, b in parse_week_range(weeks.get()) for m in range(a, min(b, 60)+1)}
            except ValueError:
                return
            weeks.set(",".join(map(str, sorted(active ^ {n}))))

        choices = ttk.Frame(frame)
        choices.pack(fill="x")
        week_buttons = []
        def paint(*_):
            try:
                ranges = parse_week_range(weeks.get())
            except ValueError:
                return
            for number, button in enumerate(week_buttons, 1):
                active = any(start <= number <= last for start, last in ranges)
                button.configure(style="Primary.TButton" if active else "TButton")
        for i in range(20):
            b = ttk.Button(choices, width=2, text=i+1, command=lambda n=i+1: toggle(n))
            b.grid(row=i//10, column=i%10, sticky="ew", padx=1, pady=1)
            week_buttons.append(b)
            choices.columnconfigure(i%10, weight=1)
        weeks.trace_add("write", paint)
        paint()
        ttk.Label(frame, text="教室（可选）").pack(anchor="w", pady=(9, 3))
        room = ttk.Combobox(frame, values=rooms)
        room.pack(fill="x")
        ttk.Label(frame, text="本安排教师（可选）").pack(anchor="w")
        teacher = ttk.Entry(frame)
        teacher.pack(fill="x")
        if existing:
            room.insert(0, existing.classroom)
            teacher.insert(0, existing.teacher)
            if len(existing.periods) > 1:
                ttk.Label(frame, text="仅编辑第一段，另保留 " + format_periods(existing.periods[1:]),
                          wraplength=360).pack(anchor="w")

        def save():
            try:
                ranges = parse_week_range(weeks.get())
                if not ranges:
                    raise ValueError("请至少选一周")
            except ValueError as error:
                messagebox.showerror("周次错误", str(error), parent=frame)
                return
            slots = [(WEEKDAY_NAMES_CN.index(weekday.get()), start.get(), end.get())]
            if existing:
                slots.extend(existing.periods[1:])
            insert(Session(ranges, slots, room.get().strip(), teacher.get().strip()))
            close()
        ttk.Button(frame, text="保存安排" if existing else "加入上课安排", style="Primary.TButton", command=save).pack(fill="x", pady=(10, 0))
    popup(parent, "点选排课", build)


def editor(app, kind="event", record=None, day=None, start=None, end=None, course=""):
    """Single personal item editor. The date and times may come from a selected slot."""
    task = kind in ("task", "homework")
    if not record and not day and app.view.get() == "month":
        day = app.month_grid.selected
    group = "tasks" if task else "events"
    names = {"task": "待办", "homework": "作业"} if task else {"event": "日程", "exam": "考试"}
    dialog = app._open_dialog(("编辑" if record else "添加") + names[kind])
    panel = ttk.Frame(dialog, padding=16)
    panel.pack(fill="both", expand=True)
    tabs = ttk.Frame(panel)
    tabs.pack(fill="x", pady=(0, 9))
    category = tk.StringVar(dialog, kind)
    for code, text in names.items():
        ttk.Radiobutton(tabs, style="Nav.TRadiobutton", text=text, variable=category, value=code).pack(side="left")

    def row(label, value="", *, choices=None, pick=None):
        box = ttk.Frame(panel)
        box.pack(fill="x", pady=3)
        ttk.Label(box, text=label, width=11).pack(side="left")
        if pick:
            entry = pickable(box, value, pick == "time")
            entry.master.pack(side="left", expand=True, fill="x")
            return entry
        entry = ttk.Combobox(box, values=choices) if choices is not None else ttk.Entry(box)
        entry.insert(0, value)
        entry.pack(side="left", expand=True, fill="x")
        return entry

    title = row("标题", record.title if record else "")
    if task:
        date = row("截止日期", str(record.due or "") if record else str(day or ""), pick="date")
        begin = row("截止时间", record.due_time.strftime("%H:%M") if record and record.due_time else "", pick="time")
        ttk.Label(panel, text="可不填日期。仅选日期时默认 23:59 截止。", style="Muted.TLabel").pack(anchor="w")
        done = tk.BooleanVar(dialog, record.done if record else False)
        ttk.Checkbutton(tabs, text="已完成", variable=done).pack(side="right")
    else:
        initial = record.date if record else day or app.calendar_entry_date()
        date = row("日期", str(initial), pick="date")
        start = record.start if record else start or dt.time(min(23, dt.datetime.now().hour + 1))
        def hour_later(t):
            return f"{t.hour+1:02}:{t.minute:02}" if t.hour < 23 else "23:59" if t.minute < 59 else ""
        begin = row("开始时间", start.strftime("%H:%M"), pick="time")
        stop = row("结束时间", (record.end.strftime("%H:%M") if record.end else "") if record
                   else (end.strftime("%H:%M") if end else hour_later(start)), pick="time")
        if not record:
            begin.bind("<<Picked>>", lambda _: put(stop, hour_later(parse_clock(begin.get()))))
        locations = {s.classroom for c in app.manager.get_all() for s in c.arrangements()}
        locations.update(e.location for e in app.calendar.events)
        place = row("地点", record.location if record else "", choices=sorted(locations - {""}))
        repeat = row("重复", REPEATS[record.repeat if record else "none"], choices=list(REPEATS.values()))
        repeat.state(["readonly"])
        until = row("重复至", str(record.until) if record and record.until else "", pick="date")
        def recurrence(_=None):
            if repeat.get() == REPEATS["none"]:
                until.master.master.pack_forget()
            else:
                until.master.master.pack(fill="x", pady=3, after=repeat.master)
        repeat.bind("<<ComboboxSelected>>", recurrence)
        recurrence()
        if record and record.repeat != "none":
            ttk.Label(panel, text="编辑和删除会作用于整组日程", style="Muted.TLabel").pack(anchor="w")

    linked = row("关联课程", record.course if record else course,
                 choices=sorted({c.course_name for c in app.manager.get_all()}))
    lead = row("提前(分钟)", str(record.reminder) if record and record.reminder is not None else "",
               choices=("", 0, 5, 10, 15, 30, 60, 120, 1440))
    ttk.Label(panel, text="留空不提醒，0 为准时。需保持程序打开。", style="Muted.TLabel").pack(anchor="w")
    ttk.Label(panel, text="备注").pack(anchor="w", pady=(8, 2))
    note = tk.Text(panel, height=3, width=40, font=app.appearance.body, wrap="word", relief="flat")
    if record:
        note.insert("1.0", record.note)
    actions = ttk.Frame(panel)
    actions.pack(side="bottom", fill="x", pady=(12, 0))
    note.pack(fill="both", expand=True)
    def save():
        try:
            common = dict(id=record.id if record else uuid4().hex, title=title.get().strip(),
                          kind=category.get(), course=linked.get().strip(), note=note.get("1.0", "end-1c").strip(),
                          reminder=int(lead.get()) if lead.get().strip() else None)
            if task:
                item = Task(**common, due=app.calendar_ui._date(date) if date.get().strip() else None,
                            due_time=parse_clock(begin.get().strip()) if begin.get().strip() else None, done=done.get())
            else:
                rule = next(k for k, v in REPEATS.items() if repeat.get() == v)
                item = Event(**common, date=app.calendar_ui._date(date), start=parse_clock(begin.get().strip()),
                             end=parse_clock(stop.get().strip()) if stop.get().strip() else None,
                             location=place.get().strip(), repeat=rule,
                             until=app.calendar_ui._date(until) if rule != "none" and until.get().strip() else None)
                candidate = app.calendar.with_record(group, item)
                conflict = next(event_conflicts(app, candidate, item), None)
                if conflict and not messagebox.askyesno("时间冲突", conflict + "\n仍要保存吗？", parent=dialog):
                    return
        except ValueError as error:
            messagebox.showerror("无法保存", str(error), parent=dialog)
            return
        app.calendar_ui._persist(dialog, group, item)

    def delete():
        if messagebox.askyesno("确认删除", "删除当前记录？重复日程将整组删除。", parent=dialog):
            if app.commit_calendar(app.calendar.without_record(group, record.id), dialog):
                dialog.destroy()
    if record:
        ttk.Button(actions, text="删除", command=delete).pack(side="left")
    ttk.Button(actions, text="保存", style="Primary.TButton", command=save).pack(side="right")
    ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="right", padx=6)
    title.bind("<Return>", lambda _: save())
    app._place_dialog(dialog, title, fit_screen=True)


def event_conflicts(app, calendar_data, event):
    first = calendar_data.event_date(event)
    dates = {first} if first else set()
    if event.repeat != "none":
        dates.update(event.date + dt.timedelta(days=i) for i in range(min(28, (dt.date.max-event.date).days+1)))
    for date in sorted(dates):
        plan = app.resolve_calendar_day(date, calendar_data)
        for a, b in plan.conflicts(event.id):
            yield f"{date}  {a} 与 {b} 时间重叠"


class Agenda(ttk.Frame):
    """Day agenda shared by week sidebar and month page."""
    def __init__(self, parent, app, month=False):
        super().__init__(parent, style="Surface.TFrame", padding=12)
        self.app = app
        self.date = TODAY()
        self.month = month
        a = app.appearance
        top = ttk.Frame(self, style="Surface.TFrame")
        top.pack(fill="x")
        self.heading = ttk.Label(top, style="Brand.TLabel")
        self.heading.pack(side="left")
        ttk.Button(top, text="＋ 日程", command=lambda: editor(app, day=self.date)).pack(side="right")
        self.hero = tk.Label(self, font=a.bold, bg=ACCENT, fg=SURFACE, anchor="w", justify="left",
                             wraplength=a.text_px(223), padx=12, pady=12)
        self.hero.pack(fill="x", pady=(10, 4))
        self.rows = ttk.Treeview(self, columns=("at", "item"), show="", height=4, selectmode="browse")
        self.rows.column("at", width=a.text_px(59), stretch=False, anchor="center", minwidth=45)
        self.rows.column("item", width=a.text_px(188), minwidth=80)
        self.rows.tag_configure("past", foreground=MUTED)
        self.rows.tag_configure("event", foreground="#93285d", background="#fdf3fa")
        self.rows.tag_configure("lesson", foreground=ACCENT, background="#f7f5ff")
        self.rows.pack(expand=True, fill="both", pady=6)
        self.rows.bind("<ButtonRelease-1>", self.open)
        self.rows.bind("<Return>", self.open)
        ttk.Separator(self).pack(fill="x")
        line = ttk.Frame(self, style="Surface.TFrame")
        line.pack(fill="x", pady=7)
        self.task_title = ttk.Label(line, style="Surface.TLabel", font=a.bold)
        self.task_title.pack(side="left")
        ttk.Button(line, text="全部 ›", command=lambda: app._open_view("tasks")).pack(side="right")
        self.tasks = ttk.Frame(self, style="Surface.TFrame")
        self.tasks.pack(fill="x")
        ttk.Button(self, text="＋ 记待办", command=lambda: editor(app, "task", day=self.date if self.month else None)).pack(fill="x", pady=(6, 0))

    def open(self, _event):
        selected = self.rows.selection()
        if selected and (_event.keysym == "Return" or self.rows.identify_row(_event.y)):
            item = self.records[int(selected[0])]
            if isinstance(item, Event):
                self.app.calendar_ui.show_event(item, self.date)
            else:
                self.app._show_course(item.course)

    def refresh(self, date=None):
        if date:
            self.date = date
        day = self.date
        app = self.app
        now = dt.datetime.now()
        plan = app.resolve_calendar_day(day)
        self.heading.configure(text=("今天" if day == TODAY() else f"{day.month}/{day.day}") +
                               " · " + WEEKDAY_NAMES_CN[day.weekday()])
        entries = [(x.start, x.end, x.course.course_name, x.classroom, x) for x in plan.lessons]
        entries += [(dt.datetime.combine(day, x.start), dt.datetime.combine(day, x.end or x.start),
                     x.label, x.location, x) for x in plan.events]
        entries.sort(key=lambda e: e[0])
        self.rows.delete(*self.rows.get_children())
        self.records = []
        focus = ""
        for start, end, name, place, item in entries:
            self.records.append(item)
            tag = "past" if end < now else "event" if isinstance(item, Event) else "lesson"
            self.rows.insert("", "end", iid=str(len(self.records)-1),
                             values=(f"{start:%H:%M}", " · ".join(filter(None, (name, place)))), tags=(tag,))
            if not focus and end >= now:
                desc = "下一项" if day == TODAY() else "当天安排"
                if start <= now:
                    desc = "正在进行"
                elif day == TODAY():
                    desc += f" · {max(1, int((start-now).total_seconds() / 60))} 分钟后"
                times = f"{start:%H:%M}" + (f"–{end:%H:%M}" if end > start else "")
                focus = f"{desc}\n{name[:24]}\n{times}  {place[:14]}"
        self.hero.configure(text=focus or ("当天安排已结束" if entries else "暂无安排\n可以添加个人日程"))
        for child in self.tasks.winfo_children():
            child.destroy()
        tasks = [t for t in app.calendar.sorted_tasks() if not t.done and (not self.month or t.due == day)]
        self.task_title.configure(text=("当天截止" if self.month else "近期待办") + f" · {len(tasks)}")
        for task in tasks[:3]:
            line = ttk.Frame(self.tasks, style="Surface.TFrame")
            line.pack(fill="x", pady=3)
            tk.Checkbutton(line, bg=SURFACE, activebackground=SURFACE, bd=0,
                           command=lambda t=task: toggle_task(app, t)).pack(side="left")
            label = tk.Label(line, bg=SURFACE, fg=INK, font=app.appearance.body, anchor="w",
                             text=task.title, cursor="hand2", width=1)
            label.pack(side="left", fill="x", expand=True)
            label.bind("<Button-1>", lambda _, t=task: editor(app, t.kind, t))
            if task.due:
                tk.Label(line, text=task.due.strftime("%m/%d"), bg=SURFACE, font=app.appearance.small,
                         fg="#a74c83" if task.due <= TODAY() else MUTED).pack(side="right")


def toggle_task(app, task):
    app.commit_calendar(app.calendar.with_record("tasks", replace(task, done=not task.done)), app.root)


class TaskPage(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 12))
        for text, action in (("＋ 待办", lambda: editor(app, "task")), ("＋ 作业", lambda: editor(app, "homework")),
                             ("完成 / 恢复", self.toggle), ("编辑", self.edit)):
            ttk.Button(bar, text=text, command=action).pack(side="left", padx=2)
        self.tree = ttk.Treeview(self, columns=("name", "type", "time", "course", "remind"), show="headings",
                                 selectmode="browse")
        for key, title, width in zip(self.tree["columns"], ("事项", "类型", "截止", "关联课程", "提醒"),
                                     (210, 60, 145, 110, 90)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=45)
        scrollbar = ttk.Scrollbar(self, command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("done", foreground=MUTED, background=SUBTLE)
        self.tree.tag_configure("late", foreground="#a74c83")
        self.tree.bind("<Double-1>", self.edit)
        self.tree.bind("<Return>", self.edit)
        self.tree.bind("<space>", self.toggle)

    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for task in self.app.calendar.sorted_tasks():
            key = "task:" + task.id
            self.rows[key] = task
            self.tree.insert("", "end", iid=key, values=(
                ("✓  " if task.done else "○  ") + task.title,
                "作业" if task.kind == "homework" else "待办",
                (str(task.due or "不限日期") + (task.due_time.strftime(" %H:%M") if task.due_time else "")),
                task.course, f"提前 {task.reminder} 分钟" if task.reminder is not None else ""),
                tags=("done" if task.done else "late" if task.deadline and task.deadline < dt.datetime.now() else "",))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

    def edit(self, _=None):
        if self.tree.selection():
            t = self.rows[self.tree.selection()[0]]
            editor(self.app, t.kind, t)

    def toggle(self, _=None):
        if self.tree.selection():
            toggle_task(self.app, self.rows[self.tree.selection()[0]])
