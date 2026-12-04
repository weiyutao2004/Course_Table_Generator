import copy
import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import backup
from logic import validate_period_times
import storage


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "backup-v1.json"


class BackupTests(unittest.TestCase):
    def test_round_trip_and_adjusted_days(self):
        document = backup.read(FIXTURE)
        self.assertEqual(backup.decode(document.to_dict()).to_dict(), document.to_dict())
        settings = document.settings
        term = dt.date.fromisoformat(settings["term_start"])
        periods = validate_period_times(settings["period_times"])

        def day(value):
            return document.calendar.day(dt.date.fromisoformat(value), document.courses, term, periods)

        self.assertEqual(day("2026-09-11").holidays, ("假期",))
        self.assertFalse(day("2026-09-11").lessons)
        self.assertEqual([event.title for event in day("2026-09-12").events], ["选课说明会"])
        lessons = day("2026-09-15").lessons
        self.assertEqual([(lesson.course.course_name, lesson.start.hour, lesson.start.minute)
                          for lesson in lessons], [("数据结构", 7, 50), ("交互设计", 10, 0)])
        self.assertEqual(day("2026-09-12").lessons[0].teacher, "陈老师")

    def test_rejects_missing_calendar_and_future_version(self):
        value = backup.read(FIXTURE).to_dict()
        for changed in (dict(value, calendar={}), dict(value, schema_version=2)):
            with self.assertRaises(ValueError):
                backup.decode(changed)

    def test_atomic_restore_and_recovery(self):
        document = backup.read(FIXTURE)
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage, "DATA_DIR", tmp), patch.object(
            storage, "CONFIG_PATH", str(Path(tmp) / "config.json")
        ):
            config = Path(tmp) / "config.json"
            config.write_text('{"font_size": 14, "reminder_history": ["old"]}', encoding="utf-8")
            backup.restore(document, document)
            self.assertEqual(storage.load_config()["font_size"], 14)
            self.assertNotIn("reminder_history", storage.load_config())
            self.assertEqual(backup.read(Path(tmp) / "backup-before-restore.json").to_dict(), document.to_dict())
            original = {name: (Path(tmp) / name).read_bytes() for name in backup.FILES}
            incoming = copy.deepcopy(document.to_dict())
            incoming["courses"] = []
            real_write = storage._write_json

            def fail_calendar(path, data):
                if Path(path).name == "calendar.json":
                    raise OSError("simulated interrupted restore")
                real_write(path, data)

            with patch.object(storage, "_write_json", side_effect=fail_calendar), self.assertRaises(OSError):
                backup.restore(backup.decode(incoming), document)
            self.assertEqual({name: (Path(tmp) / name).read_bytes() for name in backup.FILES}, original)
            self.assertFalse((Path(tmp) / ".backup-restore.pending.json").exists())


if __name__ == "__main__":
    unittest.main()
