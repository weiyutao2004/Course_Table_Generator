"""Desktop views for dated events, holidays and manual timetable adjustments."""

import datetime as dt
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk
from uuid import uuid4

from calendar_data import Adjustment, Event, Holiday, parse_clock
from logic import parse_date_str
from ui_style import INK, SURFACE


CALENDAR_LABELS = {"events": "事件", "holidays": "假期", "adjustments": "调课"}


class CalendarPage(ttk.Frame):
    def __init__(self, parent, ui, kind):
        super().__init__(parent)
        self.ui = ui
        self.kind = kind
        self.rows = {}
        p = ui.app.appearance.px
        label = CALENDAR_LABELS[kind]
        ttk.Label(self, text=label, style="Title.TLabel").pack(anchor="w")
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(p(10), p(8)))
        ttk.Button(controls, text=f"添加{label}", command=lambda: ui.edit(kind)).pack(
            side="left", padx=(0, p(5))
        )
        self.edit_button = ttk.Button(controls, text="编辑", command=self._edit)
        self.edit_button.pack(side="left", padx=(0, p(5)))
        self.delete_button = ttk.Button(controls, text="删除", command=self._delete)
        self.delete_button.pack(side="left")

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        headings = {
            "events": (("日期", 113), ("时间", 118), ("事件", 170), ("地点", 115), ("原日期", 113)),
            "holidays": (("假期名称", 180), ("开始日期", 120), ("结束日期", 120)),
            "adjustments": (("方式", 95), ("来源日期", 120), ("目标日期", 120), ("调整范围", 235)),
        }[kind]
        self.widths = [width for _, width in headings]
        columns = [str(index) for index in range(len(headings))]
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        self.tree.grid(row=0, column=0, sticky="nsew")
        for key, (label, _) in zip(columns, headings):
            self.tree.heading(key, text=label)
        self.resize_fonts()
        ybar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xbar = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.tree.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.tree.bind("<Double-1>", self._details)
        self.tree.bind("<Return>", self._details)
        self._selection_changed()

    def resize_fonts(self):
        for index, width in enumerate(self.widths):
            width = self.ui.app.appearance.text_px(width)
            self.tree.column(str(index), width=width, minwidth=width)

    def _selection_changed(self, _event=None):
        state = ["!disabled"] if self.tree.selection() else ["disabled"]
        self.edit_button.state(state)
        self.delete_button.state(state)

    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        calendar = self.ui.app.calendar
        if self.kind == "events":
            rows = [(calendar.event_date(event), event) for event in calendar.events]
            rows.sort(key=lambda pair: (pair[0] is None, pair[0] or pair[1].date, pair[1].start, pair[1].title))
            for date, event in rows:
                self._insert(event, (
                    date.isoformat() if date else "已被调课覆盖", event.time_label,
                    event.title, event.location, event.date.isoformat() if event.date != date else "",
                ))
        elif self.kind == "holidays":
            for holiday in sorted(calendar.holidays, key=lambda item: (item.start, item.end)):
                self._insert(holiday, (holiday.title, holiday.start, holiday.end))
        else:
            for rule in calendar.adjustments:
                kind = "互换" if rule.mode == "swap" else "单向移动"
                scope = "课程和事件" if rule.include_courses and rule.include_events else (
                    "仅课程" if rule.include_courses else "仅事件"
                )
                if rule.mode == "move":
                    scope += " · 保留目标原安排" if rule.keep_target else " · 覆盖目标原安排"
                self._insert(rule, (kind, rule.source, rule.target, scope))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        self._selection_changed()

    def _insert(self, record, values):
        key = f"{self.kind}:{record.id}"
        self.rows[key] = record
        self.tree.insert("", "end", iid=key, values=values)

    def _selected(self):
        selection = self.tree.selection()
        return self.rows.get(selection[0]) if selection else None

    def _edit(self):
        selected = self._selected()
        if selected:
            self.ui.edit(self.kind, selected)

    def _details(self, event):
        if event.type == tk.EventType.ButtonPress and not self.tree.identify_row(event.y):
            return
        selected = self._selected()
        if selected and self.kind == "events":
            self.ui.show_event(selected)
        else:
            self._edit()

    def _delete(self):
        selected = self._selected()
        if selected:
            self.ui.delete(self.kind, selected)


class CalendarUI:
    def __init__(self, app, parent):
        self.app = app
        self.pages = {kind: CalendarPage(parent, self, kind) for kind in CALENDAR_LABELS}

    def refresh(self):
        for page in self.pages.values():
            page.refresh()

    def resize_fonts(self):
        for page in self.pages.values():
            page.resize_fonts()

    def edit(self, kind, record=None):
        title = ("编辑" if record else "添加") + CALENDAR_LABELS[kind]
        dialog, panel = self._panel(title)
        if kind == "events":
            self._event_editor(dialog, panel, record)
        elif kind == "holidays":
            self._holiday_editor(dialog, panel, record)
        else:
            self._adjustment_editor(dialog, panel, record)

    def _panel(self, title):
        dialog = self.app._open_dialog(title)
        p = self.app.appearance.px
        panel = ttk.Frame(dialog, padding=p(16))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=title, style="Title.TLabel").pack(anchor="w", pady=(0, p(8)))
        return dialog, panel

    def _field(self, frame, label, value="", width=20):
        p = self.app.appearance.px
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=p(3))
        ttk.Label(row, text=label, width=17).pack(side="left")
        entry = ttk.Entry(row, width=width)
        entry.insert(0, value)
        entry.pack(side="left", fill="x", expand=True)
        return entry

    def _date(self, field):
        date = parse_date_str(field.get().strip())
        if date is None:
            raise ValueError("日期请使用 YYYY-MM-DD 格式，例如 2026-12-02")
        return date

    def _edit_actions(self, dialog, panel, first, save, preview=None, *, before=None):
        p = self.app.appearance.px
        actions = ttk.Frame(panel)
        actions.pack(side="bottom", before=before, fill="x", pady=(p(10), 0))
        if preview:
            ttk.Button(actions, text="预览调整", command=preview).pack(side="left")
        ttk.Button(actions, text="保存", style="Primary.TButton", command=save).pack(side="right")
        ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="right", padx=p(6))
        self.app._place_dialog(dialog, first, fit_screen=True)

    def _event_editor(self, dialog, panel, event):
        title = self._field(panel, "事件名称", event.title if event else "")
        date = self._field(panel, "日期", event.date.isoformat() if event else self.app.calendar_entry_date())
        start = self._field(panel, "开始时间", event.start.strftime("%H:%M") if event else "")
        end = self._field(panel, "结束时间（可选）", event.end.strftime("%H:%M") if event and event.end else "")
        location = self._field(panel, "地点（可选）", event.location if event else "")
        ttk.Label(panel, text="备注（可选）").pack(anchor="w")
        note = tk.Text(panel, width=32, height=3, wrap="word", font=self.app.appearance.body,
                       background=SURFACE, foreground=INK)
        note.pack(fill="both", expand=True)
        if event:
            note.insert("1.0", event.note)

        def save():
            try:
                record = Event(
                    event.id if event else uuid4().hex, title.get().strip(), self._date(date),
                    parse_clock(start.get().strip()), parse_clock(end.get().strip()) if end.get().strip() else None,
                    location.get().strip(), note.get("1.0", "end-1c").strip(),
                )
            except ValueError as error:
                messagebox.showerror("事件信息无效", str(error), parent=dialog)
                return
            self._persist(dialog, "events", record)
        self._edit_actions(dialog, panel, title, save, before=note)

    def _holiday_editor(self, dialog, panel, holiday):
        today = self.app.calendar_entry_date()
        title = self._field(panel, "假期名称", holiday.title if holiday else "")
        start = self._field(panel, "开始日期", holiday.start.isoformat() if holiday else today)
        end = self._field(panel, "结束日期", holiday.end.isoformat() if holiday else today)
        ttk.Label(panel, text="日期范围内的课程停课，事件照常显示。", style="Muted.TLabel").pack(anchor="w")

        def save():
            try:
                record = Holiday(holiday.id if holiday else uuid4().hex, title.get().strip(),
                                 self._date(start), self._date(end))
            except ValueError as error:
                messagebox.showerror("假期信息无效", str(error), parent=dialog)
                return
            self._persist(dialog, "holidays", record)
        self._edit_actions(dialog, panel, title, save)

    def _adjustment_editor(self, dialog, panel, rule):
        today = self.app.calendar_entry_date()
        source = self._field(panel, "来源日期", rule.source.isoformat() if rule else today)
        target = self._field(panel, "目标日期", rule.target.isoformat() if rule else "")
        mode = tk.StringVar(dialog, value=rule.mode if rule else "swap")
        choices = ttk.Frame(panel)
        choices.pack(anchor="w")
        ttk.Radiobutton(choices, text="互换", variable=mode, value="swap").pack(side="left")
        ttk.Radiobutton(choices, text="单向移动", variable=mode, value="move").pack(side="left")
        include = tk.BooleanVar(dialog, value=rule.include_events if rule else True)
        include_courses = tk.BooleanVar(dialog, value=rule.include_courses if rule else True)
        keep = tk.BooleanVar(dialog, value=rule.keep_target if rule else True)
        scope = ttk.Frame(panel)
        scope.pack(anchor="w")
        ttk.Checkbutton(scope, text="调整课程", variable=include_courses).pack(side="left")
        ttk.Checkbutton(scope, text="调整一次性事件", variable=include).pack(side="left")
        keep_button = ttk.Checkbutton(panel, text="保留目标日期原安排", variable=keep)
        keep_button.pack(anchor="w")
        keep_button.state(["disabled"] if mode.get() == "swap" else ["!disabled"])
        for button in choices.winfo_children():
            button.configure(command=lambda: keep_button.state(
                ["disabled"] if mode.get() == "swap" else ["!disabled"]
            ))

        report = self._scroll_text(panel, 39, 6)
        record_id = rule.id if rule else uuid4().hex

        def preview():
            try:
                record = Adjustment(
                    record_id, mode.get(), self._date(source), self._date(target),
                    include_events=include.get(), keep_target=keep.get(), include_courses=include_courses.get(),
                )
            except ValueError as error:
                messagebox.showerror("调课信息无效", str(error), parent=dialog)
                return None
            candidate = self.app.calendar.with_record("adjustments", record)
            dates = {record.source, record.target}
            if rule:
                dates.update((rule.source, rule.target))
            # Existing moves can carry either day's new arrangements to a third date.
            changed = True
            while changed:
                previous = len(dates)
                for other in candidate.adjustments:
                    if dates.intersection((other.source, other.target)):
                        dates.update((other.source, other.target))
                changed = len(dates) != previous
            text, warnings = self._adjustment_preview(candidate, dates)
            report.configure(state="normal")
            report.delete("1.0", "end")
            report.insert("1.0", text)
            report.configure(state="disabled")
            return candidate, warnings

        ttk.Label(panel, text="调课按列表顺序生效；假期中的课程仍停课。",
                  style="Muted.TLabel").pack(anchor="w", before=report.master)

        def save():
            result = preview()
            if result is None:
                return
            candidate, warnings = result
            if warnings and not messagebox.askyesno(
                "确认调整", "\n".join(warnings[:8]) + "\n\n仍要保存吗？", parent=dialog
            ):
                return
            if self.app.commit_calendar(candidate, dialog):
                dialog.destroy()
        self._edit_actions(dialog, panel, source, save, preview, before=report.master)

    def _adjustment_preview(self, candidate, dates):
        lines = []
        warnings = []
        for date in sorted(dates):
            before = self.app.resolve_calendar_day(date)
            after = self.app.resolve_calendar_day(date, candidate)
            lines.append(date.isoformat())
            if after.holidays:
                lines.append("停课：" + "、".join(after.holidays))
                even_on_holiday = self.app.resolve_calendar_day(date, replace(candidate, holidays=()))
                old_courses = self.app.resolve_calendar_day(date, replace(self.app.calendar, holidays=()))
                if even_on_holiday.lessons and even_on_holiday.lessons != old_courses.lessons:
                    warnings.append(f"{date} 是假期，调整到当天的课程仍会停课。")
            for label, day in (("原安排", before), ("调整后", after)):
                items = [(f"{lesson.start:%H:%M}–{lesson.end:%H:%M}", lesson.course.course_name)
                         for lesson in day.lessons]
                items += [(event.time_label, event.title) for event in day.events]
                lines.append(label + "：" + ("、".join(f"{time} {title}" for time, title in sorted(items)) or "无"))
            existing = {frozenset(pair) for pair in before.conflicts()}
            for first, second in dict.fromkeys(after.conflicts()):
                if frozenset((first, second)) not in existing:
                    warnings.append(f"{date}：{first} 与 {second} 时间重叠。")
            lines.append("")
        if warnings:
            lines.extend(warnings)
        return "\n".join(lines), warnings

    def _scroll_text(self, panel, width, height):
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, width=width, height=height, wrap="word", font=self.app.appearance.body,
                       background=SURFACE, foreground=INK, state="disabled")
        text.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        bar.pack(side="right", fill="y")
        text.configure(yscrollcommand=bar.set)
        return text

    def _persist(self, dialog, kind, record):
        if self.app.commit_calendar(self.app.calendar.with_record(kind, record), dialog):
            dialog.destroy()

    def delete(self, kind, record):
        if messagebox.askyesno("确认删除", "删除所选记录？", parent=self.app.root):
            self.app.commit_calendar(self.app.calendar.without_record(kind, record.id), self.app.root)

    def show_event(self, event):
        original = next((item for item in self.app.calendar.events if item.id == event.id), None)
        if original is None:
            return
        actual = self.app.calendar.event_date(original)
        dialog, panel = self._panel("事件详情")
        text = self._scroll_text(panel, 32, 6)
        lines = [original.title, f"{actual or original.date}  {original.time_label}"]
        if actual is None:
            lines.append("已被调课规则覆盖")
        elif actual != original.date:
            lines.append(f"原日期：{original.date}")
        if original.location:
            lines.append(f"地点：{original.location}")
        if original.note:
            lines.append(original.note)
        text.configure(state="normal")
        text.insert("1.0", "\n".join(lines))
        text.configure(state="disabled")
        p = self.app.appearance.px
        actions = ttk.Frame(panel)
        actions.pack(side="bottom", before=text.master, fill="x", pady=(p(8), 0))
        close = ttk.Button(actions, text="关闭", command=dialog.destroy)
        close.pack(side="right")

        def edit():
            dialog.destroy()
            self.edit("events", original)

        def locate():
            dialog.destroy()
            self.app.show_calendar_date(actual)

        ttk.Button(actions, text="编辑", command=edit).pack(side="left", padx=(0, p(5)))
        if actual:
            ttk.Button(actions, text="查看所在周", command=locate).pack(side="left")
        self.app._place_dialog(dialog, close, fit_screen=True)
