import datetime as dt
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import backup
import storage
from calendar_data import Calendar, Event, Task, Adjustment

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
MON = dt.date(2026, 9, 7)


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.doc = backup.read(FIXTURES / "backup-v2.json")
        self.calendar = self.doc.calendar

    def test_new_backup_round_trip(self):
        raw = json.loads((FIXTURES / "backup-v2.json").read_text(encoding="utf8"))
        self.assertEqual(raw, self.doc.to_dict())
        self.assertEqual(self.calendar, backup.decode(raw).calendar)
        self.assertEqual([t.id for t in self.calendar.sorted_tasks()], ["read", "home", "paper", "archive"])

    def test_recurrence_and_adjusted_event(self):
        def ids(day):
            return [e.id for e in self.calendar.day(day, (), None, {}).events]
        for n in (0, 7, 14):
            self.assertIn("meeting", ids(MON + dt.timedelta(n)))
        for n in (-7, 1, 21):
            self.assertNotIn("meeting", ids(MON + dt.timedelta(n)))
        self.assertEqual(ids(dt.date(2026, 9, 12)), ["event-1"])
        self.assertEqual(ids(MON + dt.timedelta(1)), ["exam"])

    def test_reminders_cross_midnight_without_courses(self):
        alerts = self.calendar.alerts(dt.datetime(2026, 9, 7, 23, 59, 15))
        self.assertEqual({a[1] for a in alerts}, {"event:exam", "task:home", "task:read"})
        early = self.calendar.alerts(dt.datetime(2026, 9, 7, 23, 49))
        self.assertEqual([a[1] for a in early], ["task:home"])
        self.assertFalse(list(self.calendar.alerts(dt.datetime(2026, 9, 8, 0, 11))))

    def test_repeat_rules_and_holiday(self):
        first = self.calendar.events[1]
        self.assertTrue(replace(first, repeat="daily").occurs(MON + dt.timedelta(1)))
        self.assertFalse(replace(first, repeat="weekdays").occurs(MON + dt.timedelta(5)))
        self.assertFalse(replace(first, repeat="biweekly").occurs(MON + dt.timedelta(7)))
        self.assertTrue(replace(first, repeat="biweekly").occurs(MON + dt.timedelta(14)))
        schedule = replace(self.calendar, events=(replace(first, repeat="daily"),), adjustments=())
        holiday = schedule.day(dt.date(2026, 9, 11), self.doc.courses, MON, {})
        self.assertEqual(len(holiday.events), 1)
        self.assertFalse(holiday.lessons)

    def test_same_series_moves_once_and_does_not_change_tasks(self):
        cal = replace(self.calendar, events=(replace(self.calendar.events[1], repeat="daily"),),
                      adjustments=(Adjustment("shift", "move", MON, MON + dt.timedelta(1)),))
        self.assertFalse(cal.day(MON, (), None, {}).events)
        self.assertEqual(len(cal.day(MON + dt.timedelta(1), (), None, {}).events), 1)
        self.assertEqual(cal.tasks, self.calendar.tasks)

    def test_bad_data(self):
        for key, val in [("done", 1), ("due", None), ("due_time", "26:00"), ("reminder", -1)]:
            raw = self.doc.to_dict()
            raw["calendar"]["tasks"][0][key] = val
            with self.assertRaises(ValueError):
                backup.decode(raw)
        for key, val in [("repeat", "unknown"), ("until", "2026-01-01"), ("reminder", 1441)]:
            raw = self.doc.to_dict()
            raw["calendar"]["events"][1][key] = val
            with self.assertRaises(ValueError):
                backup.decode(raw)
        raw = self.doc.to_dict()
        raw["calendar"].pop("tasks")
        with self.assertRaises(ValueError):
            backup.decode(raw)

    def test_first_edit_preserves_legacy_calendar(self):
        old = json.loads((FIXTURES / "backup-v1.json").read_text(encoding="utf8"))["calendar"]
        with tempfile.TemporaryDirectory() as directory, patch.object(storage, "DATA_DIR", directory):
            path = Path(directory) / "calendar.json"
            path.write_text(json.dumps(old), encoding="utf8")
            cal = storage.load_calendar()
            self.assertFalse(cal.tasks)
            self.assertEqual(json.loads(path.read_text(encoding="utf8")), old)
            storage.save_calendar(cal.with_record("tasks", Task("first", "测试")))
            self.assertEqual(storage.load_calendar().tasks[0].title, "测试")
            storage.save_calendar(self.calendar)
            self.assertEqual(storage.load_calendar(), self.calendar)
            self.assertEqual(json.loads((Path(directory) / "calendar-before-v2.json").read_text(encoding="utf8")), old)
