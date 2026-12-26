"""Scrollable weekly timetable with pinned date and period headings."""

import datetime
import tkinter as tk
from tkinter import ttk
from zlib import crc32

from calendar_data import Event
from logic import NUM_PERIODS, PERIOD_TIMES, WEEKDAY_NAMES_CN
from ui_style import (
    ACCENT, ACCENT_LIGHT, COURSE_COLORS, INK, LINE, MUTED, SUBTLE, SURFACE,
    TODAY, rounded_rect,
)


class ScheduleTableFrame(ttk.Frame):
    def __init__(self, parent, appearance, on_course, on_event=None, on_empty=None, on_day=None):
        super().__init__(parent, style="Surface.TFrame")
        self.appearance = appearance
        self.on_course = on_course
        self.on_event = on_event
        self.on_empty = on_empty
        self.on_day = on_day
        self.hourly = False
        self.columns = []
        self.drag = None
        self.reset_scroll = False
        self.day_labels = []
        self.early_row = self.late_row = 0
        self.days = [[] for _ in WEEKDAY_NAMES_CN]
        self.week_start = None
        self.period_times = PERIOD_TIMES
        self.today = None
        self._pending_draw = None
        self._cards = {}
        self.corner = tk.Canvas(self, background=SUBTLE, highlightthickness=0)
        self.header = tk.Canvas(self, width=1,
                                background=SUBTLE, highlightthickness=0)
        self.periods = tk.Canvas(self, height=1,
                                 background=SUBTLE, highlightthickness=0)
        self.body = tk.Canvas(self, width=1, height=1, background=SURFACE,
                              highlightthickness=0, takefocus=True)
        self.corner.grid(row=0, column=0, sticky="nsew")
        self.header.grid(row=0, column=1, sticky="nsew")
        self.periods.grid(row=1, column=0, sticky="nsew")
        self.body.grid(row=1, column=1, sticky="nsew")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

        xbar = ttk.Scrollbar(self, orient="horizontal", command=self.body.xview)
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.body.yview)
        xbar.grid(row=2, column=1, sticky="ew")
        ybar.grid(row=1, column=2, sticky="ns")
        self.body.configure(
            xscrollcommand=lambda first, last: self._sync_scroll(self.header.xview_moveto, xbar, first, last),
            yscrollcommand=lambda first, last: self._sync_scroll(self.periods.yview_moveto, ybar, first, last),
        )
        self.body.bind("<Configure>", self._queue_draw)
        self.bind("<Destroy>", self._cancel_draw)
        self.body.bind("<ButtonPress-1>", self._press)
        self.body.bind("<B1-Motion>", self._drag)
        self.body.bind("<ButtonRelease-1>", self._open_card)
        self.header.bind("<ButtonRelease-1>", self._select_day)
        self.body.bind("<Motion>", self._hover)
        for canvas in (self.body, self.header, self.periods):
            for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                canvas.bind(event, self._scroll_wheel)
        self.body.bind("<Up>", lambda _: self.body.yview_scroll(-1, "units"))
        self.body.bind("<Down>", lambda _: self.body.yview_scroll(1, "units"))
        self.body.bind("<Left>", lambda _: self.body.xview_scroll(-1, "units"))
        self.body.bind("<Right>", lambda _: self.body.xview_scroll(1, "units"))
        self.resize_fonts()

    def set_axis(self, hourly):
        if self.hourly != hourly:
            self.hourly = hourly
            self.reset_scroll = True
            self.resize_fonts()

    def resize_fonts(self):
        a = self.appearance
        self.header_height = a.bold.metrics("linespace") + a.small.metrics("linespace") + a.px(18)
        if any(self.day_labels):
            self.header_height += a.small.metrics("linespace")
        self.period_width = max(a.text_px(78), a.small.measure("20:45–21:30") + a.px(14))
        self.corner.configure(width=self.period_width, height=self.header_height)
        self.header.configure(height=self.header_height)
        self.periods.configure(width=self.period_width)
        self.corner.delete("all")
        self.corner.create_text(self.period_width / 2, self.header_height / 2, text="时间" if self.hourly else "节次",
                                fill=MUTED, font=a.bold)
        self.corner.create_line(0, self.header_height - 1, self.period_width,
                                self.header_height - 1, fill=LINE)
        self.corner.create_line(self.period_width - 1, 0, self.period_width - 1,
                                self.header_height, fill=LINE)
        self._queue_draw()

    def update_table(self, schedule, week_start, today=None, *, week=None, period_times=None):
        self.week_start = week_start
        self.today = today
        self._set_day_labels([])
        self.early_row = self.late_row = 0
        self.period_times = PERIOD_TIMES if period_times is None else period_times
        for day in range(7):
            courses = {id(course): course for cell in schedule[day].values() for course in cell}
            slots = {
                (id(course), start, end, room): (start - 1, end, course, room)
                for course in courses.values()
                for weekday, start, end, room, _ in course.slots(week)
                if weekday == day
            }
            values = slots.values()
            if self.hourly:
                values = [(self._minutes(self.period_times[a+1][0])/60, self._minutes(self.period_times[b][1])/60, c, r)
                          for a, b, c, r in values]
            self.days[day] = self._layout_day(values)
        self._queue_draw()

    def update_days(self, days, today, period_times):
        self.week_start = days[0].date
        self.today = today
        self.period_times = period_times
        self._set_day_labels(["、".join(day.holidays) or ("已调课" if day.adjusted else "") for day in days])
        minutes = [tuple(map(self._minutes, period_times[period])) for period in range(1, NUM_PERIODS + 1)]
        events = [event for day in days for event in day.events]
        self.early_row = int(any(self._minutes(event.start.strftime("%H:%M")) < minutes[0][0] for event in events))
        self.late_row = int(any(self._minutes(event.start.strftime("%H:%M")) >= minutes[-1][1] for event in events))
        if self.hourly:
            self.early_row = self.late_row = 0
        for index, day in enumerate(days):
            slots = {(lesson.first_period - 1, lesson.last_period, lesson.course.id, lesson.classroom):
                     (lesson.first_period - 1, lesson.last_period, lesson.course, lesson.classroom)
                     for lesson in day.lessons}
            cards = list(slots.values())
            if self.hourly:
                cards = [(minutes[a][0]/60, minutes[b-1][1]/60, c, r) for a, b, c, r in cards]
            for event in day.events:
                start, end = self._event_rows(event, minutes)
                if self.hourly:
                    start = min(23.4, event.start.hour + event.start.minute/60)
                    end = max(start + 0.6, event.end.hour + event.end.minute/60 if event.end else start)
                cards.append((start, end, event, event.location))
            self.days[index] = self._layout_day(cards)
        self._queue_draw()

    def _set_day_labels(self, labels):
        resize = any(self.day_labels) != any(labels)
        self.day_labels = labels
        if resize:
            self.resize_fonts()

    @staticmethod
    def _minutes(clock):
        hour, minute = map(int, clock.split(":"))
        return hour * 60 + minute

    def _event_rows(self, event, periods):
        start = event.start.hour * 60 + event.start.minute
        if start < periods[0][0]:
            return -1, 0
        if start >= periods[-1][1]:
            return NUM_PERIODS, NUM_PERIODS + 1

        def position(minute):
            for index, (first, last) in enumerate(periods):
                if minute < first:
                    return index
                if minute < last:
                    return index + (minute - first) / (last - first)
            return NUM_PERIODS

        top = min(NUM_PERIODS - 1, max(0, position(start) - .35))
        bottom = top + 1
        if event.end:
            bottom = max(bottom, position(event.end.hour * 60 + event.end.minute))
        return top, bottom

    @staticmethod
    def _layout_day(slots):
        """Give simultaneous courses separate columns within each group."""
        groups = []
        lanes = []
        cards = []
        for start, end, course, room in sorted(
            slots, key=lambda slot: (slot[0], slot[1])
        ):
            if lanes and start >= max(lanes):
                groups.append((len(lanes), cards))
                lanes, cards = [], []
            lane = next((index for index, occupied_until in enumerate(lanes)
                         if occupied_until <= start), len(lanes))
            if lane == len(lanes):
                lanes.append(end)
            else:
                lanes[lane] = end
            cards.append((lane, start, end, course, room))
        if cards:
            groups.append((len(lanes), cards))
        return groups

    def _queue_draw(self, _event=None):
        if self._pending_draw is None:
            self._pending_draw = self.after_idle(self._draw)

    def _cancel_draw(self, _event):
        if self._pending_draw is not None:
            self.after_cancel(self._pending_draw)
            self._pending_draw = None

    def _draw(self):
        self._pending_draw = None
        a = self.appearance
        p = a.px
        widths = [max(a.text_px(104), max((lanes for lanes, _ in groups), default=1) * a.text_px(72))
                  for groups in self.days]
        width = max(self.body.winfo_width(), sum(widths))
        extra = width - sum(widths)
        row_height = max(
            p(47), self.appearance.card.metrics("linespace") +
            self.appearance.small.metrics("linespace") + p(12),
            min(p(76), self.body.winfo_height() // (NUM_PERIODS + self.early_row + self.late_row)),
        )
        row_count = 24 if self.hourly else NUM_PERIODS + self.early_row + self.late_row
        if self.hourly:
            row_height = max(row_height, a.text_px(64))
        self.row_height = row_height
        height = row_height * row_count
        for canvas in (self.header, self.periods, self.body):
            canvas.delete("all")
        self._cards.clear()
        self.body.configure(scrollregion=(0, 0, width, height),
                            xscrollincrement=p(16), yscrollincrement=p(16))
        self.header.configure(scrollregion=(0, 0, width, self.header_height),
                              xscrollincrement=p(16))
        self.periods.configure(scrollregion=(0, 0, self.period_width, height),
                               yscrollincrement=p(16))
        if self.reset_scroll:
            self.body.yview_moveto(7 / 24 if self.hourly else 0)
            self.reset_scroll = False
        self.header.xview_moveto(self.body.xview()[0])
        self.periods.yview_moveto(self.body.yview()[0])

        columns = []
        left = 0
        for day, minimum in enumerate(widths):
            day_width = minimum + extra * (day + 1) // 7 - extra * day // 7
            right = left + day_width
            columns.append((left, day_width))
            self._draw_day_heading(day, left, right)
            fill = TODAY if day == self.today else SUBTLE if day >= 5 else SURFACE
            self.body.create_rectangle(left, 0, right, height, fill=fill, outline="")
            self.body.create_line(right - 1, 0, right - 1, height, fill=LINE)
            left = right

        self.columns = columns
        for index in range(-self.early_row, row_count - self.early_row):
            bottom = (index + self.early_row + 1) * row_height
            self.body.create_line(0, bottom - 1, width, bottom - 1, fill=LINE)
            if self.hourly:
                self.periods.create_text(self.period_width / 2, bottom - row_height + p(14),
                                         text=f"{index:02}:00", font=a.bold, fill=MUTED)
            else:
                self._draw_period(index + 1, bottom - row_height, bottom)

        for (left, day_width), groups in zip(columns, self.days):
            for lanes, cards in groups:
                for lane, start, end, course, room in cards:
                    self._draw_card(course, room, left + day_width * lane / lanes,
                                    left + day_width * (lane + 1) / lanes,
                                    (start + self.early_row) * row_height, (end + self.early_row) * row_height)

        if self.hourly and self.today is not None:
            left, w = columns[self.today]
            now = datetime.datetime.now()
            y = (now.hour + now.minute/60) * row_height
            self.body.create_line(left, y, left+w, y, fill=ACCENT, width=2)
            self.body.create_oval(left, y-3, left+6, y+3, fill=ACCENT, outline="")

    def _draw_day_heading(self, day, left, right):
        a = self.appearance
        middle = (left + right) / 2
        selected = day == self.today
        if selected:
            self.header.create_rectangle(left, 0, right, self.header_height,
                                         fill=ACCENT_LIGHT, outline="")
        date = self.week_start + datetime.timedelta(days=day) if self.week_start else None
        labeled = any(self.day_labels)
        baseline = self.header_height - (a.small.metrics("linespace") if labeled else 0)
        self.header.create_text(middle, baseline * (.34 if date else .5), text=WEEKDAY_NAMES_CN[day],
                                fill=ACCENT if selected else INK, font=a.bold)
        if date:
            self.header.create_text(middle, baseline * .73, text=f"{date.month:02d}.{date.day:02d}",
                                    fill=ACCENT if selected else MUTED, font=a.small)
        if labeled and self.day_labels[day]:
            label = self._fit_text(self.day_labels[day], a.small, right - left - a.px(10))
            self.header.create_text(middle, (baseline + self.header_height) / 2 - a.px(3),
                                    text=label, fill=ACCENT, font=a.small)
        self.header.create_line(right - 1, 0, right - 1, self.header_height, fill=LINE)
        self.header.create_line(left, self.header_height - 1, right, self.header_height - 1, fill=LINE)
        if selected:
            self.header.create_line(left, self.header_height - 1, right, self.header_height - 1,
                                    fill=ACCENT, width=a.px(2))

    def _draw_period(self, period, top, bottom):
        a = self.appearance
        middle = self.period_width / 2
        if period in self.period_times:
            start, end = self.period_times[period]
            self.periods.create_text(middle, top + (bottom - top) * .34,
                                     text=f"{period:02d}", fill=INK, font=a.bold)
            self.periods.create_text(middle, top + (bottom - top) * .72,
                                     text=f"{start}–{end}", fill=MUTED, font=a.small)
        else:
            self.periods.create_text(middle, (top + bottom) / 2,
                                     text="课前" if period < 1 else "课后", fill=MUTED, font=a.small)
        self.periods.create_line(0, bottom - 1, self.period_width, bottom - 1, fill=LINE)
        self.periods.create_line(self.period_width - 1, top, self.period_width - 1, bottom, fill=LINE)

    def _draw_card(self, course, classroom, left, right, top, bottom):
        a = self.appearance
        p = a.px
        left, right = left + p(4), right - p(5)
        top, bottom = top + p(3), bottom - p(4)
        tag = f"card{len(self._cards)}"
        self._cards[tag] = course
        if isinstance(course, Event):
            bg, stripe, fg = "#fbe4f3", "#b13073", "#762052"
            title, detail = course.label, course.time_label
        else:
            color = crc32(course.course_name.encode("utf-8")) % len(COURSE_COLORS)
            bg, stripe, fg = COURSE_COLORS[color]
            title, detail = course.course_name, classroom
        rounded_rect(self.body, left, top, right, bottom, p(8), fill=bg, tags=tag)
        rounded_rect(self.body, left + p(4), top + p(7), left + p(7), bottom - p(7),
                     p(2), fill=stripe, tags=tag)

        title_width = right - left - p(20)
        room = self._fit_text(" ".join(detail.split()), a.small, title_width)
        title_y = top + p(4)
        title = " ".join(title.split())
        lines = [self._fit_text(title, a.card, title_width)]
        two_lines_height = a.card.metrics("linespace") * 2
        if bottom-top < a.card.metrics("linespace")+a.small.metrics("linespace")+p(6):
            room = ""
        if room:
            two_lines_height += a.small.metrics("linespace")
        if lines[0] != title and bottom - top >= two_lines_height + p(8):
            first = lines[0][:-1]
            if first:
                lines = [first, self._fit_text(title[len(first):].lstrip(), a.card, title_width)]
        for line in lines:
            self.body.create_text(left + p(13), title_y, text=line, fill=fg,
                                  font=a.card, anchor="nw", tags=tag)
            title_y += a.card.metrics("linespace")
        if room:
            self.body.create_text(left + p(13), title_y, text=room, fill=fg,
                                  font=a.small, anchor="nw", tags=tag)

    @staticmethod
    def _fit_text(text, font, width):
        if font.measure(text) <= width:
            return text
        shortened = ""
        for character in text:
            if font.measure(shortened + character + "…") > width:
                break
            shortened += character
        return shortened + "…"

    @staticmethod
    def _sync_scroll(move, bar, first, last):
        bar.set(first, last)
        move(first)
        full_view = float(first) == 0 and float(last) == 1
        if full_view and bar.winfo_manager():
            bar.grid_remove()
        elif not full_view and not bar.winfo_manager():
            bar.grid()

    def _scroll_wheel(self, event):
        if event.num in (4, 5):
            steps = -3 if event.num == 4 else 3
        elif event.delta:
            steps = -int(event.delta / 120) * 3 if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
        else:
            return
        scroll = self.body.xview_scroll if event.state & 1 else self.body.yview_scroll
        scroll(steps, "units")
        return "break"

    def _current_course(self):
        for tag in self.body.gettags("current"):
            if tag in self._cards:
                return self._cards[tag]
        return None

    def _hover(self, _event):
        self.body.configure(cursor="hand2" if self._current_course() else "")

    def _column(self, x):
        x = self.body.canvasx(x)
        return next((i for i, (left, w) in enumerate(self.columns) if left <= x < left+w), None)

    def _select_day(self, event):
        col = self._column(event.x)
        if self.on_day and col is not None and self.week_start:
            self.on_day(self.week_start + datetime.timedelta(days=col))

    def _press(self, event):
        col = self._column(event.x)
        if col is not None and not self._current_course():
            self.drag = (col, self.body.canvasy(event.y))

    def _drag(self, event):
        if self.drag:
            col, y = self.drag
            left, w = self.columns[col]
            self.body.delete("selection")
            self.body.create_rectangle(left+2, y, left+w-2, self.body.canvasy(event.y),
                                       outline=ACCENT, width=2, dash=(5, 2), tags="selection")

    def _new(self, col, y, target):
        begin, finish = sorted((y / self.row_height, target / self.row_height))
        dragged = abs(target - y) > 6
        if self.hourly:
            first = max(0, min(1439, int(begin*4)*15))
            last = min(1439, max(first+15, int(finish*4+0.999)*15) if dragged else first+60)
            period = min(self.period_times, key=lambda n: abs(self._minutes(self.period_times[n][0])-first))
        else:
            period = min(NUM_PERIODS, max(1, int(begin)+1-self.early_row))
            final = min(NUM_PERIODS, max(period, int(finish)+1-self.early_row))
            first = self._minutes(self.period_times[period][0])
            last = self._minutes(self.period_times[final][1])
            if begin < self.early_row:
                first = max(0, first-60)
                if not dragged:
                    last = self._minutes(self.period_times[1][0])
            if begin >= NUM_PERIODS+self.early_row:
                first = self._minutes(self.period_times[NUM_PERIODS][1])
                last = min(1439, first+60)
        self.on_empty(col, datetime.time(*divmod(first, 60)),
                      datetime.time(*divmod(last, 60)) if last > first else None, period)

    def _open_card(self, _event):
        self.body.focus_set()
        if self.drag:
            col, start = self.drag
            self.drag = None
            self.body.delete("selection")
            if self.on_empty:
                self._new(col, start, self.body.canvasy(_event.y))
            return
        course = self._current_course()
        if isinstance(course, Event):
            if self.on_event:
                day = self._column(_event.x)
                if day is not None and self.week_start:
                    self.on_event(course, self.week_start + datetime.timedelta(days=day))
                else:
                    self.on_event(course)
        elif course is not None:
            self.on_course(course)
