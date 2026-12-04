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
import java.util.UUID

internal data class Editor(val kind: String, val record: JSONObject? = null)

internal fun labelFor(kind: String) = when (kind) {
    "courses" -> "课程"
    "events" -> "事件"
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

private class SessionDraft(row: JSONObject?) {
    var weeks by mutableStateOf(row?.getJSONArray("weeks")?.arrays()?.joinToString("，") {
        val a = it.getInt(0)
        val b = it.getInt(1)
        if (a == b) "$a" else "$a-$b"
    }.orEmpty())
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
        }) ?: day.toString())
    }
    var target by remember(editor) {
        mutableStateOf(record?.optionalText(if (kind == "adjustments") "target" else "end")
            ?: if (kind == "holidays") day.toString() else "")
    }
    var eventStart by remember(editor) { mutableStateOf(record?.optionalText("start").orEmpty()) }
    var location by remember(editor) { mutableStateOf(record?.optionalText("location").orEmpty()) }
    var note by remember(editor) { mutableStateOf(record?.optionalText("note").orEmpty()) }
    var mode by remember(editor) { mutableStateOf(record?.optString("mode") ?: "swap") }
    var includeCourses by remember(editor) { mutableStateOf(record?.optBoolean("include_courses", true) ?: true) }
    var includeEvents by remember(editor) { mutableStateOf(record?.optBoolean("include_events", true) ?: true) }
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
                    "location" to location.trim(), "note" to note.trim())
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
        title = { Text(if (settingsEditor) "学期、作息与提醒" else (if (record == null) "添加" else "编辑") + labelFor(kind)) },
        text = {
            Column(Modifier.heightIn(max = 480.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(7.dp)) {
                if (settingsEditor) {
                    Field("开学日期，可留空", termStart) { termStart = it }
                    Text("作息使用 HH:MM", style = MaterialTheme.typography.titleMedium)
                    periods.forEachIndexed { index, pair ->
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Box(Modifier.weight(1f)) { Field("第 ${index + 1} 节开始", pair.first) {
                                periods[index] = it to pair.second
                            } }
                            Box(Modifier.weight(1f)) { Field("结束", pair.second) {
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
                        Field("默认教师", teacher) { teacher = it }
                        Field("学分", credits) { credits = it }
                        Field("课程性质", nature) { nature = it }
                        sessions.forEachIndexed { index, draft ->
                            key(draft) {
                                HorizontalDivider()
                                Text("上课安排 ${index + 1}", style = MaterialTheme.typography.titleSmall)
                                Field("周次，例如 2-4，6", draft.weeks) { draft.weeks = it }
                                Field("节次，例如 周二3-4节", draft.periods) { draft.periods = it }
                                Field("教室", draft.room) { draft.room = it }
                                Field("本安排教师（可选）", draft.teacher) { draft.teacher = it }
                                if (sessions.size > 1) TextButton(onClick = { sessions.remove(draft) }) { Text("移除此安排") }
                            }
                        }
                        TextButton(onClick = { sessions.add(SessionDraft(null)) }) { Text("加入分周安排") }
                    }
                    "events", "holidays" -> {
                        val event = kind == "events"
                        Field(if (event) "事件名称" else "假期名称", title) { title = it }
                        Field(if (event) "日期（YYYY-MM-DD）" else "开始日期", source) { source = it }
                        if (event) Field("开始时间（HH:MM）", eventStart) { eventStart = it }
                        Field(if (event) "结束时间（可选）" else "结束日期", target) { target = it }
                        if (event) {
                            Field("地点（可选）", location) { location = it }
                            OutlinedTextField(note, { note = it }, label = { Text("备注（可选）") },
                                modifier = Modifier.fillMaxWidth(), maxLines = 4)
                        } else Text("假期内的课程停课，事件仍显示。")
                    }
                    else -> {
                        Field("来源日期（YYYY-MM-DD）", source) { source = it }
                        Field("目标日期（YYYY-MM-DD）", target) { target = it }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(selected = mode == "swap", onClick = { mode = "swap" }, label = { Text("互换") })
                            FilterChip(selected = mode == "move", onClick = { mode = "move" }, label = { Text("单向移动") })
                        }
                        Toggle("调整课程", includeCourses) { includeCourses = it }
                        Toggle("调整一次性事件", includeEvents) { includeEvents = it }
                        if (mode == "move") Toggle("保留目标日期原安排", keepTarget) { keepTarget = it }
                        TextButton(onClick = {
                            runCatching { describe(candidate()).first }.onSuccess { preview = it; error = "" }
                                .onFailure { error = it.message.orEmpty() }
                        }) { Text("预览调整") }
                        if (preview.isNotBlank()) Text(preview)
                    }
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
                if (record != null) TextButton(onClick = delete, enabled = !busy) { Text("删除${labelFor(kind)}") }
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                runCatching {
                    val copy = candidate()
                    val review = if (kind == "adjustments") describe(copy) else null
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
        AlertDialog(onDismissRequest = { if (!busy) reviewSnapshot = null }, title = { Text("确认调课") },
            text = { Text("调整后有时间冲突或假期停课，请先确认预览。") },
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
