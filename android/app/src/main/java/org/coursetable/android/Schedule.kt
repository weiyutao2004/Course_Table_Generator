package org.coursetable.android

import org.json.JSONArray
import org.json.JSONObject
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters

internal const val FORMAT = "course-table-backup"
internal val repeats = linkedMapOf("none" to "不重复", "daily" to "每天", "weekdays" to "工作日",
    "weekly" to "每周", "biweekly" to "每两周")
internal val defaultPeriods = listOf(
    "08:00" to "08:45", "08:55" to "09:40", "10:00" to "10:45", "10:55" to "11:40",
    "13:30" to "14:15", "14:25" to "15:10", "15:20" to "16:05", "16:15" to "17:00",
    "18:00" to "18:45", "18:55" to "19:40", "19:50" to "20:35", "20:45" to "21:30",
)
internal val weekdayNames = listOf("周一", "周二", "周三", "周四", "周五", "周六", "周日")

internal fun obj(vararg entries: Pair<String, Any?>) =
    JSONObject().apply { entries.forEach { (key, value) -> put(key, value ?: JSONObject.NULL) } }

internal fun JSONArray.objects() = List(length()) { getJSONObject(it) }
internal fun JSONArray.arrays() = List(length()) { getJSONArray(it) }
internal fun JSONObject.rows(key: String) = getJSONArray(key).objects()
internal fun JSONObject.optionalText(key: String) = if (isNull(key)) "" else getString(key)
internal fun date(text: String): LocalDate {
    require(Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}").matches(text)) { "日期请使用 YYYY-MM-DD" }
    return runCatching { LocalDate.parse(text) }.getOrElse { error("无效日期：$text") }
        .also { require(it.year in 1..9999) { "日期超出支持范围" } }
}
internal fun clock(text: String): LocalTime {
    require(Regex("(?:[01][0-9]|2[0-3]):[0-5][0-9]").matches(text)) { "时间请使用 HH:MM" }
    return LocalTime.parse(text)
}

private fun integer(value: Any) = when (value) {
    is Int -> value
    is Long -> Math.toIntExact(value)
    else -> error("期望整数")
}

internal fun validateBackup(root: JSONObject): JSONObject {
    require(root.opt("format") == FORMAT && root.opt("schema_version") in listOf(1, 2)) { "请选择支持的完整课表备份" }
    val settings = root.getJSONObject("settings")
    require(settings.has("term_start")) { "备份缺少开学日期字段" }
    if (!settings.isNull("term_start")) {
        val start = date(settings.requiredString("term_start"))
        require(start.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)).plusDays(6).year <= 9999) {
            "开学日期超出支持范围"
        }
    }
    require(settings.get("reminder_enabled") is Boolean) { "提醒设置无效" }
    require(integer(settings.get("reminder_minutes")) in 1..120) { "提醒提前量必须为 1–120 分钟" }
    val periods = settings.getJSONArray("period_times").arrays()
    require(periods.size == 12) { "需填写 12 节作息" }
    var previousEnd = LocalTime.MIN
    for (period in periods) {
        require(period.length() == 2) { "每节需要开始和结束时间" }
        val start = clock(period.getString(0))
        val end = clock(period.getString(1))
        require(start >= previousEnd && end > start) { "节次必须顺序排列且不得重叠" }
        previousEnd = end
    }

    val ids = mutableSetOf<Int>()
    for (course in root.rows("courses")) {
        val id = integer(course.get("id"))
        require(id > 0 && ids.add(id)) { "课程 ID 缺失或重复" }
        require(course.requiredString("course_name").isNotBlank()) { "请输入课程名称" }
        course.validateText("teacher", "nature")
        val credits = course.opt("credits") ?: 0
        require(credits is Number && credits.toDouble().isFinite() && credits.toDouble() >= 0) { "学分无效" }
        val sessions = course.rows("sessions")
        require(sessions.isNotEmpty()) { "请添加上课安排" }
        for (session in sessions) {
            session.validateText("teacher", "classroom")
            val weeks = session.getJSONArray("weeks").arrays()
            val slots = session.getJSONArray("periods").arrays()
            require(weeks.isNotEmpty() && slots.isNotEmpty()) { "周次和节次不能为空" }
            for (week in weeks) {
                require(week.length() == 2) { "周次格式无效" }
                val first = integer(week.get(0))
                require(first > 0 && integer(week.get(1)) >= first) { "周次范围无效" }
            }
            for (slot in slots) {
                require(slot.length() == 3) { "节次格式无效" }
                val first = integer(slot.get(1))
                require(integer(slot.get(0)) in 0..6 && first in 1..12 &&
                    integer(slot.get(2)) in first..12) { "星期或节次范围无效" }
            }
        }
    }

    val calendar = root.getJSONObject("calendar")
    if (root.getInt("schema_version") == 1) {
        if (!calendar.has("tasks")) calendar.put("tasks", JSONArray())
        root.put("schema_version", 2)
    }
    require(calendar.has("tasks")) { "新版备份缺少待办列表" }
    for (name in listOf("events", "holidays", "adjustments", "tasks")) {
        val recordIds = mutableSetOf<String>()
        for (record in calendar.rows(name)) {
            val id = record.requiredString("id")
            require(id.isNotBlank() && recordIds.add(id)) { "日历 ID 缺失或重复" }
            if (name == "events" || name == "tasks") {
                record.validateText("course", "note", "kind")
                require(record.requiredString("title").isNotBlank()) { "请输入名称" }
                if (!record.isNull("reminder")) require(integer(record.get("reminder")) in 0..1440) {
                    "提醒需提前 0–1440 分钟"
                }
            }
            when (name) {
                "tasks" -> {
                    require(record.optString("kind", "task") in listOf("task", "homework")) { "待办类型无效" }
                    require(!record.has("done") || record.get("done") is Boolean) { "完成状态无效" }
                    if (!record.isNull("due")) date(record.requiredString("due"))
                    else require(record.isNull("due_time") && record.isNull("reminder")) { "请先选择截止日期" }
                    if (!record.isNull("due_time")) clock(record.requiredString("due_time"))
                }
                "events" -> {
                    val first = date(record.requiredString("date"))
                    val repeat = record.optString("repeat", "none")
                    require(repeat in repeats && record.optString("kind", "event") in listOf("event", "exam")) {
                        "日程类型或重复规则无效"
                    }
                    require(repeat != "weekdays" || first.dayOfWeek.value <= 5) { "工作日重复请从周一至周五开始" }
                    if (!record.isNull("until")) require(repeat != "none" && date(record.requiredString("until")) >= first) {
                        "重复截止日期无效"
                    }
                    val start = clock(record.requiredString("start"))
                    if (!record.isNull("end")) require(clock(record.requiredString("end")) > start) {
                        "结束时间必须晚于开始时间"
                    }
                    record.validateText("location", "note")
                }
                "holidays" -> {
                    require(record.requiredString("title").isNotBlank()) { "请输入假期名称" }
                    require(date(record.requiredString("end")) >= date(record.requiredString("start"))) { "假期日期顺序无效" }
                }
                else -> {
                    require(record.requiredString("mode") in listOf("swap", "move")) { "调课方式无效" }
                    require(date(record.requiredString("source")) != date(record.requiredString("target"))) {
                        "请选择两个不同的日期"
                    }
                    for (key in listOf("include_courses", "include_events", "keep_target")) {
                        require(!record.has(key) || record.get(key) is Boolean) { "调课选项无效" }
                    }
                    require(record.optBoolean("include_courses", true) ||
                        record.optBoolean("include_events", true)) { "请选择要调整的内容" }
                }
            }
        }
    }
    return root
}

private fun JSONObject.requiredString(key: String): String =
    opt(key) as? String ?: error("$key 必须为文本")

private fun JSONObject.validateText(vararg keys: String) {
    for (key in keys) require(!has(key) || opt(key) is String) { "$key 必须为文本" }
}

internal fun emptyBackup() = obj(
    "format" to FORMAT, "schema_version" to 2, "courses" to JSONArray(),
    "calendar" to obj("tasks" to JSONArray(), "events" to JSONArray(), "holidays" to JSONArray(), "adjustments" to JSONArray()),
    "settings" to obj("term_start" to null, "period_times" to JSONArray(defaultPeriods.map { listOf(it.first, it.second) }),
        "reminder_enabled" to false, "reminder_minutes" to 30),
)

internal fun replaceRecord(parent: JSONObject, collection: String, record: JSONObject?, id: Any) {
    val previous = parent.rows(collection)
    val index = previous.indexOfFirst { it.get("id") == id }
    val updated = previous.toMutableList()
    if (record == null && index >= 0) updated.removeAt(index)
    if (record != null) {
        if (index >= 0) updated[index] = record else updated.add(record)
    }
    parent.put(collection, JSONArray(updated))
}

internal data class ScheduleItem(
    val id: String, val title: String, val start: LocalTime, val end: LocalTime?,
    val detail: String, val event: JSONObject? = null,
)
internal data class DaySchedule(
    val items: List<ScheduleItem>, val holidays: List<String>, val adjusted: Boolean,
) {
    fun overlaps(): List<String> = items.flatMapIndexed { index, a ->
        items.drop(index + 1).takeWhile { minutes(it.start) < endMinutes(a) }
            .filter { minutes(a.start) < endMinutes(it) }
            .map { "${a.title} 与 ${it.title}" }
    }

    private fun endMinutes(item: ScheduleItem) = item.end?.let(::minutes) ?: minutes(item.start) + 1
    private fun minutes(time: LocalTime) = time.hour * 60 + time.minute
}

internal class Schedule(private val data: JSONObject) {
    val settings: JSONObject = data.getJSONObject("settings")
    private val calendar = data.getJSONObject("calendar")
    private val termStart = settings.optionalText("term_start").takeIf { it.isNotEmpty() }?.let(::date)
    private val firstMonday = termStart?.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
    private val courses = data.rows("courses")
    val missingTerm = courses.isNotEmpty() && termStart == null
    private val events = calendar.rows("events")
    private val holidays = calendar.rows("holidays")
    val tasks = calendar.rows("tasks").sortedWith(compareBy(
        { it.optBoolean("done") }, { it.optionalText("due").ifBlank { "9999-12-31" } },
        { it.optionalText("due_time").ifBlank { "23:59" } }, { it.getString("title") }
    ))
    val periods = settings.getJSONArray("period_times").arrays().map {
        clock(it.getString(0)) to clock(it.getString(1))
    }
    private val courseRoutes = routes("include_courses")
    private val eventRoutes = routes("include_events")

    fun week(day: LocalDate): Int? = firstMonday?.takeUnless { day < it }?.let {
        (ChronoUnit.DAYS.between(it, day) / 7 + 1).toInt()
    }

    private fun routes(flag: String): Map<LocalDate, List<LocalDate>> {
        val result = mutableMapOf<LocalDate, List<LocalDate>>()
        for (rule in calendar.rows("adjustments")) {
            if (!rule.optBoolean(flag, true)) continue
            val source = date(rule.getString("source"))
            val target = date(rule.getString("target"))
            val from = result[source] ?: listOf(source)
            val into = result[target] ?: listOf(target)
            if (rule.getString("mode") == "swap") {
                result[source] = into
                result[target] = from
            } else {
                result[source] = emptyList()
                result[target] = ((if (rule.optBoolean("keep_target", true)) into else emptyList()) + from).distinct()
            }
        }
        return result
    }

    fun eventDate(event: JSONObject): LocalDate? {
        val origin = date(event.getString("date"))
        if (!eventRoutes.containsKey(origin)) return origin
        return eventRoutes.entries.firstOrNull { origin in it.value }?.key
    }

    fun day(day: LocalDate): DaySchedule {
        val labels = holidays.filter {
            day >= date(it.getString("start")) && day <= date(it.getString("end"))
        }.map { it.getString("title") }
        val lessons = if (labels.isEmpty()) (courseRoutes[day] ?: listOf(day)).flatMap(::lessons) else emptyList()
        val eventDays = eventRoutes[day] ?: listOf(day)
        val dated = events.filter { event -> eventDays.any { occurs(event, it) } }.map {
            val end = it.optionalText("end").takeIf(String::isNotEmpty)?.let(::clock)
            ScheduleItem(it.getString("id"), it.displayName(), clock(it.getString("start")),
                end, it.optionalText("location"), it)
        }
        return DaySchedule(
            lessons.distinct().plus(dated).sortedWith(compareBy({ it.start }, { it.end ?: it.start }, { it.title })),
            labels, day in courseRoutes || day in eventRoutes,
        )
    }

    fun reminders(day: LocalDate): List<Alert> {
        val result = mutableListOf<Alert>()
        for (item in day(day).items) {
            val event = item.event
            val lead = if (event == null) {
                if (!settings.getBoolean("reminder_enabled")) continue
                settings.getInt("reminder_minutes")
            } else {
                if (event.isNull("reminder")) continue
                event.getInt("reminder")
            }
            val key = if (event == null) "${item.id}:${item.title}" else "event:${item.id}"
            result.add(Alert(item.start, key, item.title, lead))
        }
        for (task in tasks) {
            if (task.optBoolean("done") || task.isNull("reminder") || task.optionalText("due") != day.toString()) continue
            result.add(Alert(clock(task.optionalText("due_time").ifBlank { "23:59" }),
                "task:" + task.getString("id"), task.displayName() + " 截止", task.getInt("reminder")))
        }
        return result.sortedBy { it.time }
    }

    private fun lessons(origin: LocalDate): List<ScheduleItem> {
        val academicWeek = week(origin) ?: return emptyList()
        if (termStart == null || origin < termStart) return emptyList()
        return courses.flatMap { course ->
            course.rows("sessions").filter { session ->
                session.getJSONArray("weeks").arrays().any { academicWeek in it.getInt(0)..it.getInt(1) }
            }.flatMap { session ->
                val teacher = session.optionalText("teacher").ifBlank { course.optionalText("teacher") }
                val detail = listOf(session.optionalText("classroom"), teacher).filter(String::isNotBlank).joinToString(" · ")
                session.getJSONArray("periods").arrays().filter { it.getInt(0) == origin.dayOfWeek.value - 1 }.map {
                    ScheduleItem(course.getInt("id").toString(), course.getString("course_name"),
                        periods[it.getInt(1) - 1].first, periods[it.getInt(2) - 1].second, detail)
                }
            }
        }
    }
}

internal data class Alert(val time: LocalTime, val key: String, val title: String, val lead: Int)

internal fun JSONObject.displayName(): String = when (optString("kind")) {
    "exam" -> "考试 · "
    "homework" -> "作业 · "
    else -> ""
} + getString("title")

private fun occurs(event: JSONObject, day: LocalDate): Boolean {
    val first = date(event.getString("date"))
    if (day < first || (!event.isNull("until") && day > date(event.getString("until")))) return false
    val days = ChronoUnit.DAYS.between(first, day)
    return when (event.optString("repeat")) {
        "daily" -> true
        "weekdays" -> day.dayOfWeek.value <= 5
        "weekly" -> days % 7 == 0L
        "biweekly" -> days % 14 == 0L
        else -> days == 0L
    }
}

internal fun ScheduleItem.intersects(other: ScheduleItem): Boolean {
    fun LocalTime.min() = hour * 60 + minute
    fun ScheduleItem.finish() = end?.min() ?: start.min() + 1
    return start.min() < other.finish() && other.start.min() < finish()
}

internal fun courseConflict(root: JSONObject, courseId: Int): String? {
    val target = root.rows("courses").first { it.getInt("id") == courseId }
    for (other in root.rows("courses")) {
        if (other.getInt("id") == courseId) continue
        for (a in target.rows("sessions")) for (b in other.rows("sessions")) {
            val sameWeek = a.getJSONArray("weeks").arrays().any { x ->
                b.getJSONArray("weeks").arrays().any { y -> x.getInt(0) <= y.getInt(1) && y.getInt(0) <= x.getInt(1) }
            }
            if (sameWeek && a.getJSONArray("periods").arrays().any { x ->
                b.getJSONArray("periods").arrays().any { y ->
                    x.getInt(0) == y.getInt(0) && x.getInt(1) <= y.getInt(2) && y.getInt(1) <= x.getInt(2)
                }
            }) return other.getString("course_name")
        }
    }
    return null
}
