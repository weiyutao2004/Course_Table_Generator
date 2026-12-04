package org.coursetable.android

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class ScheduleTest {
    private fun fixture() = JSONObject(checkNotNull(javaClass.getResourceAsStream("/backup-v1.json"))
        .bufferedReader().use { it.readText() })

    @Test
    fun sharedBackupResolvesHolidayAndCrossWeekRules() {
        val backup = validateBackup(fixture())
        val schedule = Schedule(validateBackup(JSONObject(backup.toString())))
        val friday = schedule.day(date("2026-09-11"))
        assertEquals(listOf("假期"), friday.holidays)
        assertTrue(friday.items.isEmpty())
        val saturday = schedule.day(date("2026-09-12"))
        assertEquals(listOf("数据结构", "选课说明会"), saturday.items.map { it.title })
        assertTrue(saturday.items.first().detail.contains("陈老师"))
        assertEquals("12:20", saturday.items.last().start.toString())
        val tuesday = schedule.day(date("2026-09-15"))
        assertEquals(listOf("数据结构", "交互设计"), tuesday.items.map { it.title })
        assertEquals("07:50", tuesday.items.first().start.toString())
    }

    @Test
    fun rejectsUnsupportedVersionAndIncompleteSnapshot() {
        assertThrows(IllegalArgumentException::class.java) { validateBackup(fixture().put("schema_version", 2)) }
        assertThrows(Exception::class.java) { validateBackup(fixture().put("calendar", JSONObject())) }
    }
}
