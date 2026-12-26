package org.coursetable.android

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PlannerTest {
    private fun fixture(version: Int = 2) = JSONObject(checkNotNull(
        javaClass.getResourceAsStream("/backup-v$version.json")).bufferedReader().use { it.readText() })

    @Test fun upgradesVersionOneAndRejectsUnknown() {
        val upgraded = validateBackup(fixture(1))
        assertEquals(2, upgraded.getInt("schema_version"))
        assertTrue(Schedule(upgraded).tasks.isEmpty())
        assertThrows(IllegalArgumentException::class.java) { validateBackup(fixture().put("schema_version", 3)) }
    }

    @Test fun sharedVersionTwoRoundTripAndRecurringEvents() {
        val root = fixture()
        val copy = validateBackup(JSONObject(root.toString()))
        assertEquals(root.toString(), copy.toString())
        val schedule = Schedule(copy)
        assertEquals(listOf("read", "home", "paper", "archive"), schedule.tasks.map { it.getString("id") })
        fun ids(d: String) = schedule.day(date(d)).items.map { it.id }
        assertTrue("meeting" in ids("2026-09-07"))
        assertTrue("meeting" in ids("2026-09-14"))
        assertTrue("meeting" in ids("2026-09-21"))
        assertFalse("meeting" in ids("2026-09-28"))
        assertTrue("event-1" in ids("2026-09-12"))
        assertEquals("考试 · 期中", schedule.day(date("2026-09-08")).items.first().title)
    }

    @Test fun reminderLeadsAndCompletionAreIndependentOfCourses() {
        val root = fixture()
        root.getJSONObject("settings").put("term_start", JSONObject.NULL).put("reminder_enabled", false)
        val schedule = Schedule(validateBackup(root))
        val monday = schedule.reminders(date("2026-09-07"))
        assertEquals(listOf("event:meeting", "task:read"), monday.map { it.key })
        assertEquals("23:59", monday.last().time.toString())
        val tuesday = schedule.reminders(date("2026-09-08"))
        assertEquals(listOf("event:exam", "task:home"), tuesday.map { it.key })
        assertEquals(listOf("23:50", "23:40"), tuesday.map { it.time.minusMinutes(it.lead.toLong()).toString() })
    }

    @Test fun weekdaysAndBiweekly() {
        val data = fixture()
        val event = data.getJSONObject("calendar").rows("events")[1]
        fun has(d: String) = Schedule(validateBackup(data)).day(date(d)).items.any { it.id == "meeting" }
        event.put("repeat", "weekdays")
        assertTrue(has("2026-09-09"))
        assertFalse(has("2026-09-13"))
        event.put("repeat", "biweekly")
        assertFalse(has("2026-09-14"))
        assertTrue(has("2026-09-21"))
    }

    @Test fun courseSessionEditorsAndConflictDetection() {
        val data = validateBackup(fixture(1))
        val original = data.rows("courses").first().rows("sessions").last()
        val draft = SessionDraft(original)
        val saved = draft.encode()
        assertEquals(original.getJSONArray("weeks").toString(), saved.getJSONArray("weeks").toString())
        assertEquals(original.getJSONArray("periods").toString(), saved.getJSONArray("periods").toString())
        assertEquals("陈老师", saved.getString("teacher"))
        draft.weeks = "1，3，5，7"
        draft.periods = "周六3-4节，周三5节"
        assertEquals(2, draft.encode().getJSONArray("periods").length())
        assertNull(courseConflict(data, 1))
        data.rows("courses").first().getJSONArray("sessions").put(draft.encode())
        assertEquals("交互设计", courseConflict(validateBackup(data), 1))
    }

    @Test fun rejectsInvalidTasksAndSeries() {
        for ((key, value) in mapOf("done" to 1, "due" to JSONObject.NULL, "due_time" to "26:00", "reminder" to -1)) {
            val data = fixture()
            data.getJSONObject("calendar").rows("tasks").first().put(key, value)
            assertThrows(IllegalArgumentException::class.java) { validateBackup(data) }
        }
        for ((key, value) in mapOf("repeat" to "never", "until" to "2026-01-01", "reminder" to 1441)) {
            val data = fixture()
            data.getJSONObject("calendar").rows("events")[1].put(key, value)
            assertThrows(IllegalArgumentException::class.java) { validateBackup(data) }
        }
    }
}
