package org.coursetable.android

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalTime
import java.util.UUID

internal data class Editor(
    val kind: String, val record: JSONObject? = null, val special: Boolean = false, val course: String = "",
    val day: LocalDate? = null, val start: LocalTime? = null, val end: LocalTime? = null,
)

internal fun labelFor(kind: String) = when (kind) {
    "courses" -> "课程"
    "events" -> "日程"
    "tasks" -> "待办"
    "holidays" -> "假期"
    "adjustments" -> "调课"
    else -> "学期与作息"
}

internal fun recordParent(data: JSONObject, kind: String): JSONObject =
    if (kind == "courses") data else data.getJSONObject("calendar")

@Composable
internal fun Field(title: String, text: String, onChange: (String) -> Unit) {
    OutlinedTextField(value = text, onValueChange = onChange, label = { Text(title) },
        modifier = Modifier.fillMaxWidth(), singleLine = true, shape = MaterialTheme.shapes.medium)
}

internal class SessionDraft(row: JSONObject?) {
    var weeks by mutableStateOf(row?.getJSONArray("weeks")?.arrays()?.joinToString("，") {
        val a = it.getInt(0)
        val b = it.getInt(1)
        if (a == b) "$a" else "$a-$b"
    } ?: "1-16")
    var periods by mutableStateOf(row?.getJSONArray("periods")?.arrays()?.joinToString("，") {
        val a = it.getInt(1)
        val b = it.getInt(2)
        weekdayNames[it.getInt(0)] + if (a == b) "${a}节" else "$a-${b}节"
    }.orEmpty())
    var room by mutableStateOf(row?.optionalText("classroom").orEmpty())
    var teacher by mutableStateOf(row?.optionalText("teacher").orEmpty())

    fun encode(): JSONObject {
        require(weeks.isNotBlank() && periods.isNotBlank()) { "每条安排都需填写周次和节次" }
        val ranges = weeks.split(',', '，').map {
            val match = Regex("([0-9]+)(?:\\s*-\\s*([0-9]+))?周?").matchEntire(it.trim())
                ?: error("周次示例：2-4，6，8-10")
            listOf(match.groupValues[1].toInt(), match.groupValues[2].ifBlank { match.groupValues[1] }.toInt())
        }
        val slots = periods.split(',', '，').map {
            val match = Regex("(周[一二三四五六日])\\s*([0-9]+)(?:\\s*-\\s*([0-9]+))?节?")
                .matchEntire(it.trim()) ?: error("节次示例：周二3-4节，周五5节")
            val first = match.groupValues[2]
            listOf(weekdayNames.indexOf(match.groupValues[1]), first.toInt(),
                match.groupValues[3].ifBlank { first }.toInt())
        }
        return obj("weeks" to JSONArray(ranges), "periods" to JSONArray(slots), "classroom" to room.trim(),
            "teacher" to teacher.trim())
    }
}

@Composable
internal fun EditDialog(editor: Editor, data: JSONObject, day: LocalDate, busy: Boolean,
                        dismiss: () -> Unit, save: (JSONObject) -> Unit, delete: () -> Unit) {
    val record = editor.record
    val kind = editor.kind
    val settings = data.getJSONObject("settings")
    val settingsEditor = kind == "settings"
    val task = kind == "tasks"
    val event = kind == "events"
    var special by remember(editor) { mutableStateOf(editor.special || record?.optString("kind") in listOf("homework", "exam")) }
    var linked by remember(editor) { mutableStateOf(record?.optionalText("course") ?: editor.course) }
    var done by remember(editor) { mutableStateOf(record?.optBoolean("done") ?: false) }
    var due by remember(editor) { mutableStateOf(record?.optionalText("due") ?: editor.day?.toString().orEmpty()) }
    var dueTime by remember(editor) { mutableStateOf(record?.optionalText("due_time").orEmpty()) }
    var repeat by remember(editor) { mutableStateOf(record?.optString("repeat", "none") ?: "none") }
    var until by remember(editor) { mutableStateOf(record?.optionalText("until").orEmpty()) }
    var lead by remember(editor) { mutableStateOf(record?.takeUnless { it.isNull("reminder") }?.getInt("reminder")?.toString().orEmpty()) }
    var details by remember(editor) { mutableStateOf(false) }
    val firstTime = remember(editor) { editor.start ?: LocalTime.now().withSecond(0).withNano(0).withMinute(0)
        .let { if (it.hour == 23) LocalTime.of(23, 0) else it.plusHours(1) } }
    fun hourAfter(start: LocalTime) = if (start.hour == 23) {
        if (start.minute == 59) "" else "23:59"
    } else start.plusHours(1).toString()
    val itemId = remember(editor) { record?.get("id") ?: UUID.randomUUID().toString() }
    var title by remember(editor) { mutableStateOf(record?.optionalText(if (kind == "courses") "course_name" else "title").orEmpty()) }
    var teacher by remember(editor) { mutableStateOf(record?.optionalText("teacher").orEmpty()) }
    var nature by remember(editor) { mutableStateOf(record?.optionalText("nature").orEmpty()) }
    var credits by remember(editor) { mutableStateOf(record?.optDouble("credits", 0.0)?.toString().orEmpty()) }
    val sessions = remember(editor) {
        (record?.takeIf { kind == "courses" }?.rows("sessions")?.map(::SessionDraft) ?: listOf(SessionDraft(null)))
            .toMutableStateList()
    }
    var source by remember(editor) {
        mutableStateOf(record?.optionalText(when (kind) {
            "events" -> "date"; "adjustments" -> "source"; else -> "start"
        }) ?: (editor.day ?: day).toString())
    }
    var target by remember(editor) {
        mutableStateOf(record?.optionalText(if (kind == "adjustments") "target" else "end")
            ?: if (event) editor.end?.toString() ?: hourAfter(firstTime) else if (kind == "holidays") day.toString() else "")
    }
    var eventStart by remember(editor) { mutableStateOf(record?.optionalText("start") ?: firstTime.toString()) }
    var location by remember(editor) { mutableStateOf(record?.optionalText("location").orEmpty()) }
    var note by remember(editor) { mutableStateOf(record?.optionalText("note").orEmpty()) }
    var mode by remember(editor) { mutableStateOf(record?.optString("mode") ?: "swap") }
    var includeCourses by remember(editor) { mutableStateOf(record?.optBoolean("include_courses", true) ?: true) }
    var includeEvents by remember(editor) { mutableStateOf(record?.optBoolean("include_events", true) ?: false) }
    var keepTarget by remember(editor) { mutableStateOf(record?.optBoolean("keep_target", true) ?: true) }
    var termStart by remember(editor) { mutableStateOf(settings.optionalText("term_start")) }
    var remind by remember(editor) { mutableStateOf(settings.getBoolean("reminder_enabled")) }
    var minutes by remember(editor) { mutableStateOf(settings.getInt("reminder_minutes").toString()) }
    val periods = remember(editor) {
        settings.getJSONArray("period_times").arrays().map { it.getString(0) to it.getString(1) }.toMutableStateList()
    }
    var error by remember(editor) { mutableStateOf("") }
    var preview by remember(editor) { mutableStateOf("") }
    var reviewSnapshot by remember(editor) { mutableStateOf<String?>(null) }

    fun candidate(): JSONObject {
        val copy = JSONObject(data.toString())
        if (settingsEditor) {
            copy.put("settings", obj(
                "term_start" to termStart.trim().takeIf(String::isNotEmpty),
                "period_times" to JSONArray(periods.map { listOf(it.first.trim(), it.second.trim()) }),
                "reminder_enabled" to remind,
                "reminder_minutes" to minutes.trim().toInt(),
            ))
        } else {
            val row = when (kind) {
                "courses" -> obj(
                    "id" to (record?.getInt("id") ?: Math.addExact(data.rows("courses").maxOfOrNull { it.getInt("id") } ?: 0, 1)),
                    "course_name" to title.trim(), "teacher" to teacher.trim(), "nature" to nature.trim(),
                    "credits" to credits.trim().ifBlank { "0" }.toDouble(),
                    "sessions" to JSONArray(sessions.map(SessionDraft::encode)),
                )
                "events" -> obj("id" to itemId, "title" to title.trim(), "date" to source.trim(),
                    "start" to eventStart.trim(), "end" to target.trim().takeIf(String::isNotEmpty),
                    "location" to location.trim(), "note" to note.trim(), "course" to linked,
                    "kind" to if (special) "exam" else "event", "repeat" to repeat,
                    "until" to until.takeIf { repeat != "none" && it.isNotEmpty() },
                    "reminder" to lead.takeIf(String::isNotBlank)?.toInt())
                "tasks" -> obj("id" to itemId, "title" to title.trim(), "note" to note.trim(),
                    "kind" to if (special) "homework" else "task", "course" to linked,
                    "due" to due.takeIf(String::isNotBlank), "due_time" to dueTime.takeIf(String::isNotBlank),
                    "done" to done, "reminder" to lead.takeIf(String::isNotBlank)?.toInt())
                "holidays" -> obj("id" to itemId, "title" to title.trim(), "start" to source.trim(), "end" to target.trim())
                else -> obj("id" to itemId, "mode" to mode, "source" to source.trim(), "target" to target.trim(),
                    "include_courses" to includeCourses, "include_events" to includeEvents, "keep_target" to keepTarget)
            }
            replaceRecord(recordParent(copy, kind), kind, row, row.get("id"))
        }
        return validateBackup(copy)
    }

    fun describe(copy: JSONObject): Pair<String, Boolean> {
        val orig = Schedule(data)
        val updated = Schedule(copy)
        val dates = mutableSetOf(date(source.trim()), date(target.trim()))
        record?.let { dates.add(date(it.getString("source"))); dates.add(date(it.getString("target"))) }
        val rules = copy.getJSONObject("calendar").rows("adjustments")
        var previous: Int
        do {
            previous = dates.size
            for (rule in rules) {
                val a = date(rule.getString("source"))
                val b = date(rule.getString("target"))
                if (a in dates || b in dates) dates.addAll(listOf(a, b))
            }
        } while (dates.size != previous)
        var needsConfirmation = false
        val text = dates.sorted().joinToString("\n\n") { day ->
            val before = orig.day(day)
            val after = updated.day(day)
            val lines = mutableListOf(day.toString())
            if (after.holidays.isNotEmpty()) {
                lines.add("停课：" + after.holidays.joinToString("、"))
                needsConfirmation = needsConfirmation || includeCourses
            }
            lines.add("原安排：" + before.items.joinToString("、") { "${it.start} ${it.title}" }.ifBlank { "无" })
            lines.add("调整后：" + after.items.joinToString("、") { "${it.start} ${it.title}" }.ifBlank { "无" })
            val conflicts = after.overlaps().toSet() - before.overlaps().toSet()
            if (conflicts.isNotEmpty()) {
                lines.add("时间冲突：" + conflicts.joinToString("、"))
                needsConfirmation = true
            }
            lines.joinToString("\n")
        }
        return text to needsConfirmation
    }

    AlertDialog(
        onDismissRequest = { if (!busy) dismiss() },
        title = {
            Column {
                Text(if (settingsEditor) "学期、作息与提醒" else (if (record == null) "添加" else "编辑") + labelFor(kind))
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall)
            }
        },
        text = {
            Column(Modifier.heightIn(max = 480.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(7.dp)) {
                if (settingsEditor) {
                    Picker("开学日期", termStart, optional = true) { termStart = it }
                    Text("作息使用 HH:MM", style = MaterialTheme.typography.titleMedium)
                    periods.forEachIndexed { index, pair ->
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Box(Modifier.weight(1f)) { Picker("${index + 1} 节", pair.first, time = true) {
                                periods[index] = it to pair.second
                            } }
                            Box(Modifier.weight(1f)) { Picker("结束", pair.second, time = true) {
                                periods[index] = pair.first to it
                            } }
                        }
                    }
                    TextButton(onClick = { periods.clear(); periods.addAll(defaultPeriods) }) { Text("恢复默认作息") }
                    Toggle("启用课前提醒", remind) { remind = it }
                    Field("提前时间（分钟）", minutes) { minutes = it }
                } else when (kind) {
                    "courses" -> {
                        Field("课程名称", title) { title = it }
                        TextButton(onClick = { details = !details }) { Text(if (details) "收起课程信息" else "教师、学分与性质 ▾") }
                        if (details) {
                            Field("默认教师", teacher) { teacher = it }
                            Field("学分", credits) { credits = it }
                            Field("课程性质", nature) { nature = it }
                        }
                        sessions.forEachIndexed { index, draft ->
                            key(draft) {
                                HorizontalDivider()
                                Text("上课安排 ${index + 1}", style = MaterialTheme.typography.titleSmall)
                                SessionPicker(draft)
                                Field("教室", draft.room) { draft.room = it }
                                Field("本安排教师（可选）", draft.teacher) { draft.teacher = it }
                                if (sessions.size > 1) TextButton(onClick = { sessions.remove(draft) }) { Text("移除此安排") }
                            }
                        }
                        TextButton(onClick = { sessions.add(SessionDraft(null)) }) { Text("加入分周安排") }
                    }
                    "events", "tasks" -> {
                        val kinds = if (task) listOf("待办", "作业") else listOf("日程", "考试")
                        Options(kinds, kinds[if (special) 1 else 0]) { special = it == kinds[1] }
                        Field("标题", title) { title = it }
                        if (task) {
                            Picker("截止日期", due, optional = true) {
                                due = it
                                if (it.isEmpty()) { dueTime = ""; lead = "" }
                            }
                            Options(listOf("今天", "明天", "所选日"), "") {
                                due = when (it) {
                                    "今天" -> LocalDate.now()
                                    "明天" -> LocalDate.now().plusDays(1)
                                    else -> day
                                }.toString()
                            }
                            if (due.isNotBlank()) Picker("截止时间", dueTime, true, true) { dueTime = it }
                            Toggle("已完成", done) { done = it }
                        } else {
                            Picker("日期", source) { source = it }
                            Picker("开始", eventStart, time = true) {
                                eventStart = it
                                if (record == null || (target.isNotEmpty() && target <= it)) target = hourAfter(clock(it))
                            }
                            Picker("结束", target, time = true, optional = true) { target = it }
                            Field("地点（可选）", location) { location = it }
                            val places = data.rows("courses").flatMap { it.rows("sessions") }.map { it.optionalText("classroom") } +
                                data.getJSONObject("calendar").rows("events").map { it.optionalText("location") }
                            Options(places.filter(String::isNotBlank).distinct().take(12), location) { location = it }
                            Choice("重复", repeats.getValue(repeat), repeats.values.toList()) { value ->
                                repeat = repeats.entries.first { it.value == value }.key
                            }
                            if (repeat != "none") {
                                Picker("重复至", until, optional = true) { until = it }
                                Text("修改或删除将作用于整组日程")
                            }
                        }
                        if (event || due.isNotBlank()) {
                            val leads = listOf("", "0", "5", "10", "15", "30", "60", "120", "1440", lead).distinct()
                            fun label(value: String) = when (value) {
                                "" -> "不提醒"; "0" -> "准时"; "1440" -> "提前 1 天"; else -> "提前 $value 分钟"
                            }
                            Choice("提醒", label(lead), leads.map(::label)) { str -> lead = leads.first { label(it) == str } }
                            if (lead.isNotBlank()) Text(if (task && dueTime.isBlank()) "默认 23:59 截止，请确认通知权限"
                                else "请在设置中允许提醒通知", style = MaterialTheme.typography.bodySmall)
                        }
                        val names = data.rows("courses").map { it.getString("course_name") }.distinct()
                        Choice("关联课程", linked.ifBlank { "无" }, listOf("无") + names) { linked = if (it == "无") "" else it }
                        OutlinedTextField(note, { note = it }, label = { Text("备注（可选）") },
                            modifier = Modifier.fillMaxWidth(), maxLines = 4)
                    }
                    "holidays" -> {
                        Field("假期名称", title) { title = it }
                        Picker("开始日期", source) { source = it; if (target < it) target = it }
                        Picker("结束日期", target) { target = it }
                        Text("假期内的课程停课，事件仍显示。")
                    }
                    else -> {
                        Picker("来源日期", source) { source = it }
                        Picker("目标日期", target) { target = it }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(selected = mode == "swap", onClick = { mode = "swap" }, label = { Text("互换") })
                            FilterChip(selected = mode == "move", onClick = { mode = "move" }, label = { Text("单向移动") })
                        }
                        Toggle("调整课程", includeCourses) { includeCourses = it }
                        Toggle("也调整日程与考试", includeEvents) { includeEvents = it }
                        if (mode == "move") Toggle("保留目标日期原安排", keepTarget) { keepTarget = it }
                        TextButton(onClick = {
                            runCatching { describe(candidate()).first }.onSuccess { preview = it; error = "" }
                                .onFailure { error = it.message.orEmpty() }
                        }) { Text("预览调整") }
                        if (preview.isNotBlank()) Text(preview)
                    }
                }
                if (record != null) TextButton(onClick = delete, enabled = !busy) { Text("删除${labelFor(kind)}") }
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                runCatching {
                    val copy = candidate()
                    val review = when {
                        kind == "adjustments" -> describe(copy)
                        event -> {
                            val updated = Schedule(copy)
                            val first = date(source)
                            val dates = (0L..27L).map { first.plusDays(it) }.toMutableSet()
                            updated.eventDate(copy.getJSONObject("calendar").rows("events").first { it.getString("id") == itemId })?.let { dates.add(it) }
                            val collision = dates.firstOrNull { actual ->
                                val entries = updated.day(actual).items
                                val own = entries.firstOrNull { it.event != null && it.id == itemId }
                                own != null && entries.any { other -> other !== own && own.intersects(other) }
                            }
                            if (collision != null) "$collision 与当天已有安排重叠" to true else null
                        }
                        kind == "courses" -> {
                            val courseId = record?.getInt("id") ?: copy.rows("courses").last().getInt("id")
                            val conflict = courseConflict(copy, courseId)
                            conflict?.let { "与课程「$it」的周次、节次重叠" to true }
                        }
                        else -> null
                    }
                    if (review?.second == true) {
                        preview = review.first
                        reviewSnapshot = copy.toString()
                    } else save(copy)
                    error = ""
                }.onFailure { error = it.message ?: "输入有误" }
            }) { Text("保存") }
        },
        dismissButton = { TextButton(onClick = dismiss, enabled = !busy) { Text("取消") } },
    )
    reviewSnapshot?.let { snapshot ->
        AlertDialog(onDismissRequest = { if (!busy) reviewSnapshot = null }, title = { Text("确认保存") },
            text = { Text(if (kind == "adjustments") "调整后有时间冲突或假期停课，请先确认预览。" else preview) },
            confirmButton = { Button(enabled = !busy, onClick = { reviewSnapshot = null; save(JSONObject(snapshot)) }) {
                Text("仍然保存")
            } },
            dismissButton = { TextButton(onClick = { reviewSnapshot = null }) { Text("返回预览") } })
    }
}

@Composable
private fun Toggle(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(checked, onChange)
        Text(label)
    }
}

@Composable
private fun Choice(label: String, value: String, choices: List<String>, set: (String) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { expanded = true }, modifier = Modifier.fillMaxWidth(),
            shape = MaterialTheme.shapes.medium) { Text("$label   $value  ▾") }
        DropdownMenu(expanded, onDismissRequest = { expanded = false }) {
            choices.forEach { option -> DropdownMenuItem(text = { Text(option) }, onClick = {
                set(option)
                expanded = false
            }) }
        }
    }
}

@Composable
private fun SessionPicker(draft: SessionDraft) {
    var custom by remember { mutableStateOf(false) }
    var length by remember { mutableIntStateOf(maxOf(16, draft.encodeWeeks().maxOrNull() ?: 0)) }
    var first by remember { mutableIntStateOf(0) }
    var weekday by remember { mutableStateOf(weekdayNames.first()) }
    Text("上课周 · ${draft.weeks}", style = MaterialTheme.typography.bodySmall)
    Options(listOf("每周", "单周", "双周", "自选"), if (custom) "自选" else "") { option ->
        custom = option == "自选"
        if (!custom) draft.weeks = when (option) {
            "每周" -> "1-$length"
            "单周" -> (1..length step 2).joinToString("，")
            else -> (2..length step 2).joinToString("，")
        }
    }
    Choice("快捷范围", "前 $length 周", (1..60).map { "前 $it 周" }) {
        length = it.split(" ")[1].toInt()
        draft.weeks = "1-$length"
    }
    if (custom) {
        TextButton(onClick = { draft.weeks = "" }) { Text("清空周次重选") }
        val active = runCatching { draft.encodeWeeks() }.getOrDefault(emptySet())
        (1..length).chunked(4).forEach { row ->
            Row { row.forEach { week ->
                FilterChip(selected = week in active, modifier = Modifier.weight(1f),
                    onClick = {
                        val next = if (week in active) active - week else active + week
                        draft.weeks = next.sorted().joinToString("，")
                    }, label = { Text(week.toString()) })
            } }
        }
    }
    Options(weekdayNames, weekday) { weekday = it; first = 0 }
    Text(if (first == 0) "点起止两节，同一节可连点两次" else "已选第 $first 节，请选结束节",
        style = MaterialTheme.typography.bodySmall)
    (1..12).chunked(4).forEach { row ->
        Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            row.forEach { n ->
                FilterChip(selected = first == n, modifier = Modifier.weight(1f),
                    onClick = {
                        if (first == 0) first = n else {
                            val slot = weekday + minOf(first, n) + "-" + maxOf(first, n) + "节"
                            draft.periods = listOf(draft.periods, slot).filter(String::isNotBlank).joinToString("，")
                            first = 0
                        }
                    }, label = { Text(n.toString()) })
            }
        }
    }
    if (draft.periods.isNotEmpty()) {
        Text(draft.periods, color = accent)
        TextButton(onClick = { draft.periods = ""; first = 0 }) { Text("清空节次重选") }
    }
    var manual by remember { mutableStateOf(false) }
    TextButton(onClick = { manual = !manual }) { Text("手动编辑周次与节次 ▾") }
    if (manual) {
        Field("周次，例如 2-4，6", draft.weeks) { draft.weeks = it }
        Field("节次，例如 周二3-4节", draft.periods) { draft.periods = it }
    }
}

private fun SessionDraft.encodeWeeks(): Set<Int> = weeks.split(',', '，').flatMap {
    val bounds = it.trim().removeSuffix("周").split("-")
    bounds.first().trim().toInt().coerceAtLeast(1)..minOf(bounds.last().trim().toInt(), 60)
}.toSet()
