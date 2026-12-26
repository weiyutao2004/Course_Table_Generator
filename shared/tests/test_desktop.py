"""Run with a display, for example xvfb-run -a python -B -m unittest discover -s shared/tests."""
import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import backup
import gui
import planner_ui
import storage


def widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from widgets(child)


def button(parent, text):
    return next(w for w in widgets(parent) if isinstance(w, ttk.Button) and w["text"] == text)


class DesktopTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.errors = []
        self.root.report_callback_exception = lambda _, value, tb: self.errors.append(value)
        self.addCleanup(self.root.destroy)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        for obj, key, name in [(storage, "DATA_DIR", ""), (storage, "CONFIG_PATH", "config.json"),
                               (storage, "DEFAULT_JSON_PATH", "courses.json"), (gui, "DEFAULT_JSON_PATH", "courses.json")]:
            context = patch.object(obj, key, str(path / name))
            context.start()
            self.addCleanup(context.stop)
        self.app = gui.MainApp(self.root)
        self.root.update()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def dialog(self):
        self.root.update()
        return self.root.grab_current()

    def test_app_icon(self):
        expected = Path(storage.resource_base()) / "assets" / "course_table.png"
        self.assertEqual(Path(self.app._window_icon["file"]), expected)
        header = str(self.app._header_icon)
        self.assertTrue(any(header in w["image"] for w in widgets(self.root)
                            if isinstance(w, ttk.Label) and w["image"]))

    def test_empty_slot_and_repeat_no_term(self):
        table = self.app.table_frame
        self.app.hourly.set(True)
        self.app.refresh_schedule()
        self.root.update()
        self.assertTrue(table.hourly)
        table._new(3, table.row_height * 12, table.row_height * 13.5)
        dialog = self.dialog()
        fields = [w for w in widgets(dialog) if isinstance(w, ttk.Entry)]
        fields[0].insert(0, "社团例会")
        self.assertEqual(fields[2].get(), "12:00")
        self.assertEqual(fields[3].get(), "13:30")
        combo = next(w for w in fields if w.get() == "不重复")
        combo.set("每周")
        combo.event_generate("<<ComboboxSelected>>")
        self.root.update()
        button(dialog, "保存").invoke()
        event = storage.load_calendar().events[0]
        self.assertEqual(event.date.weekday(), 3)
        self.assertIn(event, self.app.resolve_calendar_day(event.date + dt.timedelta(7)).events)
        self.app._open_view("month")
        self.app.month_grid.choose(event.date)
        self.assertIn(event, self.app.month_agenda.records)
        self.app.calendar_ui.edit("events", event)
        button(self.dialog(), "保存").invoke()
        self.assertEqual(storage.load_calendar().events, (event,))

    def test_quick_task_and_toggle(self):
        planner_ui.editor(self.app, "task")
        dialog = self.dialog()
        title = next(w for w in widgets(dialog) if isinstance(w, ttk.Entry))
        title.insert(0, "买实验纸")
        button(dialog, "保存").invoke()
        self.app._open_view("tasks")
        self.app.tasks.tree.selection_set(self.app.tasks.tree.get_children()[0])
        self.app.tasks.toggle()
        task = storage.load_calendar().tasks[0]
        self.assertTrue(task.done)
        self.assertIsNone(task.due)
        self.app.tasks.toggle()
        self.assertFalse(storage.load_calendar().tasks[0].done)

    def test_course_text_and_graphical_round_trip(self):
        course = backup.read(Path(__file__).parents[1] / "fixtures/backup-v1.json").courses[0]
        self.app._open_add_course(course)
        dialog = self.dialog()
        form = next(w for w in widgets(dialog) if isinstance(w, gui.CourseInputFrame))
        form.manual.set(True)
        form._switch_input()
        form.manual.set(False)
        form._switch_input()
        self.assertEqual(form.arrangements, course.arrangements())
        form.table.selection_set("0")
        def confirm():
            current = self.root.grab_current()
            if current is dialog:
                self.root.after(30, confirm)
            else:
                try:
                    button(current, "保存安排").invoke()
                finally:
                    if current.winfo_exists():
                        current.destroy()
        self.root.after(50, confirm)
        form.edit_slot()
        self.assertEqual(form.arrangements, course.arrangements())
        dialog.destroy()
