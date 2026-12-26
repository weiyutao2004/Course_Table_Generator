package org.coursetable.android

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalTime
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

internal fun pickDate(context: Context, current: LocalDate, onDate: (LocalDate) -> Unit) {
    DatePickerDialog(context, { _, y, m, d -> onDate(LocalDate.of(y, m + 1, d)) },
        current.year, current.monthValue - 1, current.dayOfMonth).show()
}

@Composable
internal fun Picker(label: String, value: String, time: Boolean = false, optional: Boolean = false,
                    change: (String) -> Unit) {
    val context = LocalContext.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        OutlinedButton(onClick = {
            if (time) {
                val initial = value.takeIf { it.isNotEmpty() }?.let(::clock) ?: LocalTime.of(9, 0)
                TimePickerDialog(context, { _, h, m -> change(LocalTime.of(h, m).toString()) },
                    initial.hour, initial.minute, true).show()
            } else pickDate(context, value.takeIf { it.isNotEmpty() }?.let(::date) ?: LocalDate.now()) {
                change(it.toString())
            }
        }, modifier = Modifier.weight(1f), shape = MaterialTheme.shapes.medium,
            contentPadding = PaddingValues(8.dp)) {
            Text(label + "  " + value.ifBlank { if (optional) "未设置" else "请选择" })
        }
        if (optional && value.isNotBlank()) TextButton(onClick = { change("") }) { Text("清除") }
    }
}

@Composable
internal fun Options(labels: List<String>, current: String, choose: (String) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        labels.forEach { label ->
            FilterChip(selected = label == current, onClick = { choose(label) }, label = { Text(label) })
        }
    }
}

@Composable
private fun WeekStrip(day: LocalDate, select: (LocalDate) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        repeat(7) { i ->
            val target = day.with(java.time.DayOfWeek.MONDAY).plusDays(i.toLong())
            val fg = if (target == day) Color.White else if (target == LocalDate.now()) accent else ink
            Column(Modifier.weight(1f).background(if (target == day) accent else Color.White,
                RoundedCornerShape(13.dp)).clickable { select(target) }.padding(vertical = 7.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text(weekdayNames[i].last().toString(), fontSize = 12.sp, color = fg)
                Text(target.dayOfMonth.toString(), color = fg, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun Month(schedule: Schedule, day: LocalDate, select: (LocalDate) -> Unit) {
    val first = day.withDayOfMonth(1)
    val offset = first.dayOfWeek.value - 1
    val counts = remember(schedule, first) {
        (1..day.lengthOfMonth()).map { n ->
            val d = first.withDayOfMonth(n)
            val plan = schedule.day(d)
            val due = schedule.tasks.count { !it.optBoolean("done") && it.optionalText("due") == d.toString() }
            val count = plan.items.size
            when {
                due > 0 && count > 0 -> "$count·${due}待"
                due > 0 -> "待办 $due"
                count > 0 -> "$count 项"
                plan.holidays.isNotEmpty() -> "假期"
                else -> ""
            }
        }
    }
    Column(Modifier.background(Color.White, RoundedCornerShape(16.dp)).padding(5.dp)) {
        Row {
            weekdayNames.forEach { Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                Text(it, fontSize = 12.sp, color = accent)
            } }
        }
        repeat((offset + counts.size + 6) / 7) { row ->
            Row {
                repeat(7) { col ->
                    val i = row * 7 + col - offset
                    if (i !in counts.indices) Spacer(Modifier.weight(1f))
                    else {
                        val date = first.withDayOfMonth(i + 1)
                        Column(Modifier.weight(1f).background(if (date == day) accent else Color.White,
                            RoundedCornerShape(11.dp)).clickable { select(date) }.padding(vertical = 4.dp),
                            horizontalAlignment = Alignment.CenterHorizontally) {
                            Text((i + 1).toString(), color = if (date == day) Color.White else ink)
                            Text(counts[i], fontSize = 10.sp, lineHeight = 14.sp, maxLines = 1,
                                color = if (date == day) Color.White else accent)
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun TaskCard(task: JSONObject, busy: Boolean, edit: (Editor) -> Unit, toggle: (JSONObject) -> Unit) {
    val done = task.optBoolean("done")
    val due = task.optionalText("due")
    val info = listOf(task.optionalText("course"), due.ifBlank { "不限日期" }, task.optionalText("due_time"),
        if (task.isNull("reminder")) "" else "提前 ${task.getInt("reminder")} 分钟提醒")
        .filter(String::isNotBlank).joinToString(" · ")
    Row(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(15.dp))
        .clickable(enabled = !busy) { edit(Editor("tasks", task)) }.padding(vertical = 9.dp, horizontal = 5.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Checkbox(done, onCheckedChange = { toggle(task) }, enabled = !busy)
        Column(Modifier.weight(1f)) {
            Text(task.displayName(), fontWeight = FontWeight.SemiBold, color = if (done) Color.Gray else ink)
            Text(info, fontSize = 12.sp, color = if (!done && due.isNotEmpty() && due <= LocalDate.now().toString())
                MaterialTheme.colorScheme.error else accent)
        }
    }
}

private val courseColors = listOf(0xFFEAE6FF, 0xFFDFF4EE, 0xFFE4EFFF, 0xFFFFF0DB, 0xFFF9E8F2, 0xFFE7F1DF)
private fun color(item: ScheduleItem) = if (item.event != null) Color(0xFFFFE9F6)
    else Color(courseColors[Math.floorMod(item.title.hashCode(), courseColors.size)])

private fun LocalTime.minutes() = hour * 60 + minute

@Composable
private fun WeekGrid(schedule: Schedule, day: LocalDate, periods: Boolean, select: (LocalDate) -> Unit,
                     edit: (Editor) -> Unit, open: (ScheduleItem, LocalDate) -> Unit) {
    val monday = day.with(java.time.DayOfWeek.MONDAY)
    val plans = remember(schedule, monday) { List(7) { schedule.day(monday.plusDays(it.toLong())) } }
    // Collapsing breaks into the previous row keeps the timeline monotonic in both modes.
    val ticks = if (periods) (listOf(0) + schedule.periods.map { it.first.minutes() } +
        schedule.periods.last().second.minutes() + 1440).distinct() else (0..1440 step 60).toList()
    val rowHeight = 66
    fun y(m: Int): Float {
        if (m >= 1440) return (ticks.lastIndex * rowHeight).toFloat()
        val i = ticks.indexOfLast { it <= m }
        return (i + (m - ticks[i]).toFloat() / (ticks[i+1] - ticks[i])) * rowHeight
    }
    val scroll = rememberScrollState()
    val labels = ticks.dropLast(1)
    val vertical = rememberScrollState()
    val density = LocalDensity.current
    LaunchedEffect(periods) {
        vertical.scrollTo(with(density) { (if (periods) 0.dp else (rowHeight*7).dp).roundToPx() })
    }
    Column(Modifier.background(Color.White, RoundedCornerShape(12.dp))) {
        Row(Modifier.horizontalScroll(scroll)) {
            Spacer(Modifier.width(59.dp))
            repeat(7) { i ->
                val d = monday.plusDays(i.toLong())
                Text("${weekdayNames[i]}  ${d.dayOfMonth}", Modifier.width(110.dp).clickable { select(d) }
                    .padding(8.dp), color = if (d == day) accent else ink, fontWeight = FontWeight.Bold)
            }
        }
        Row(Modifier.heightIn(max = 430.dp).verticalScroll(vertical).horizontalScroll(scroll)) {
            Column(Modifier.width(59.dp)) {
                labels.forEach { m ->
                    val period = schedule.periods.indexOfFirst { it.first.minutes() == m }
                    val label = LocalTime.of(m / 60, m % 60).toString()
                    Text(if (periods && period >= 0) "${period+1} 节\n$label" else label,
                        Modifier.height(rowHeight.dp).padding(5.dp), fontSize = 11.sp, lineHeight = 17.sp, color = accent)
                }
            }
            plans.forEachIndexed { i, plan ->
                val d = monday.plusDays(i.toLong())
                Box(Modifier.width(110.dp)) {
                    Column {
                        labels.forEach { m ->
                            Box(Modifier.height(rowHeight.dp).fillMaxWidth().padding(0.6.dp)
                                .background(if (d == day) Color(0xFFF3F0FF) else paper)
                                .clickable {
                                    val slot = schedule.periods.firstOrNull { it.first.minutes() == m }
                                    val end = if (periods && slot != null) slot.second.minutes() else minOf(m + 60, 1439)
                                    edit(Editor("events", day = d, start = LocalTime.of(m / 60, m % 60),
                                        end = if (end > m) LocalTime.of(end / 60, end % 60) else null))
                                })
                        }
                    }
                    val lanes = mutableListOf<Float>()
                    val blocks = plan.items.map { item ->
                        val top = minOf(y(item.start.minutes()), y(1440) - 42)
                        val bottom = maxOf(top + 42, y(item.end?.minutes() ?: item.start.minutes()))
                        val lane = lanes.indexOfFirst { it <= top }.let { if (it < 0) lanes.size else it }
                        if (lane == lanes.size) lanes.add(bottom) else lanes[lane] = bottom
                        Triple(top, bottom, lane)
                    }
                    val width = 110 / maxOf(1, lanes.size)
                    plan.items.forEachIndexed { j, item ->
                        val (top, bottom, lane) = blocks[j]
                        Column(Modifier.offset((lane * width).dp, top.dp).width(width.dp).height((bottom-top).dp)
                            .padding(1.dp).background(color(item), RoundedCornerShape(9.dp))
                            .clickable { open(item, d) }.padding(horizontal = 5.dp, vertical = 2.dp)) {
                            Text(item.title, fontSize = 13.sp, lineHeight = 17.sp, fontWeight = FontWeight.Bold,
                                maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(timeLabel(item.start.toString(), item.end?.toString()), fontSize = 11.sp, lineHeight = 15.sp)
                            if (bottom - top > 58) Text(item.detail, fontSize = 11.sp, lineHeight = 15.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun Planner(schedule: Schedule, day: LocalDate, mode: String, busy: Boolean,
                     changeMode: (String) -> Unit, select: (LocalDate) -> Unit,
                     edit: (Editor) -> Unit, open: (ScheduleItem, LocalDate) -> Unit,
                     toggle: (JSONObject) -> Unit) {
    var now by remember { mutableStateOf(LocalDateTime.now()) }
    val selected by rememberUpdatedState(day)
    LaunchedEffect(Unit) {
        while (true) {
            val current = LocalDateTime.now()
            if (current.toLocalDate() != now.toLocalDate() && selected == now.toLocalDate()) {
                select(current.toLocalDate())
            }
            now = current
            delay(30000)
        }
    }
    val context = LocalContext.current
    var add by remember { mutableStateOf(false) }
    val plan = remember(schedule, day) { schedule.day(day) }
    val today = day == now.toLocalDate()
    val week = schedule.week(day)?.let { "第 $it 周" } ?: "按日期"
    val scroll = androidx.compose.foundation.lazy.rememberLazyListState()
    LaunchedEffect(day, mode) { scroll.scrollToItem(0) }
    fun shift(offset: Long) = select(when (mode) {
        "月历" -> day.plusMonths(offset)
        "当天" -> day.plusDays(offset)
        else -> day.plusWeeks(offset)
    })
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween) {
        Column(Modifier.weight(1f).clickable { pickDate(context, day, select) }) {
            Text(if (mode == "月历") "${day.year} 年 ${day.monthValue} 月" else
                (if (today) "今天" else "${day.monthValue} 月 ${day.dayOfMonth} 日") + " · " + weekdayNames[day.dayOfWeek.value - 1],
                fontSize = 21.sp, fontWeight = FontWeight.Bold)
            Text("$day  ·  $week  ▾", fontSize = 12.sp, color = accent)
        }
        Button(onClick = { add = true }, enabled = !busy) { Text("＋ 记一笔") }
    }
    Row(Modifier.horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
        TextButton(onClick = { shift(-1) }, contentPadding = PaddingValues(0.dp), modifier = Modifier.width(34.dp)) { Text("‹", fontSize = 24.sp) }
        TextButton(onClick = { select(LocalDate.now()); changeMode("当天") }, contentPadding = PaddingValues(2.dp)) { Text("今天") }
        TextButton(onClick = { shift(1) }, contentPadding = PaddingValues(0.dp), modifier = Modifier.width(34.dp)) { Text("›", fontSize = 24.sp) }
        listOf("当天","周表","月历","概览").forEach { label ->
            TextButton(onClick = { changeMode(label) }, contentPadding = PaddingValues(4.dp),
                modifier = Modifier.width(53.dp).background(if (label == mode) Color(0xFFEAE6FF) else Color.Transparent,
                    RoundedCornerShape(14.dp))) { Text(label) }
        }
    }
    LazyColumn(state = scroll, verticalArrangement = Arrangement.spacedBy(8.dp),
        contentPadding = PaddingValues(bottom = 24.dp)) {
        if (schedule.missingTerm) item {
            TextButton(onClick = { edit(Editor("settings")) }) { Text("设置开学日期，在日历中显示课程 ›") }
        }
        when (mode) {
            "周表" -> {
                item {
                    var axis by remember { mutableStateOf("节次") }
                    Options(listOf("节次", "时间"), axis) { axis = it }
                    Text("点空白格添加日程，点星期查看当天", fontSize = 12.sp, color = accent)
                    WeekGrid(schedule, day, axis == "节次", { select(it); changeMode("当天") }, edit, open)
                }
            }
            "概览" -> items(7) { i ->
                val d = day.with(java.time.DayOfWeek.MONDAY).plusDays(i.toLong())
                val actual = schedule.day(d)
                ItemCard("${weekdayNames[i]} · ${d.monthValue}/${d.dayOfMonth}", actual.holidays.joinToString("、"),
                    actual.items.joinToString("\n") { "${it.start}  ${it.title}" }.ifBlank { "当天没有安排" }) {
                    select(d); changeMode("当天")
                }
            }
            else -> {
                item { if (mode == "月历") Month(schedule, day, select) else WeekStrip(day, select) }
                if (plan.adjusted || plan.holidays.isNotEmpty()) item {
                    Text(plan.holidays.joinToString("、").ifBlank { "当天已调课" }, color = accent)
                }
                if (today) {
                    val next = plan.items.firstOrNull { (it.end ?: it.start) >= now.toLocalTime() }
                    if (next != null) item {
                        val remaining = ChronoUnit.MINUTES.between(now.toLocalTime(), next.start)
                        Column(Modifier.fillMaxWidth().background(accent, RoundedCornerShape(18.dp))
                            .clickable { open(next, day) }.padding(17.dp)) {
                            Text(if (next.start <= now.toLocalTime()) "进行中" else "下一项 · ${maxOf(1L,remaining)} 分钟后",
                                fontSize = 12.sp, color = Color.White)
                            Text(next.title, fontSize = 21.sp, fontWeight = FontWeight.Bold, color = Color.White)
                            Text(timeLabel(next.start.toString(), next.end?.toString()) + "  " + next.detail,
                                fontSize = 13.sp, color = Color.White)
                        }
                    }
                }
                item { Text("${day.monthValue} 月 ${day.dayOfMonth} 日  ·  ${plan.items.size} 项安排", fontWeight = FontWeight.Bold) }
                items(plan.items) { item ->
                    Row(Modifier.fillMaxWidth().background(color(item), RoundedCornerShape(15.dp))
                        .clickable { open(item, day) }.padding(13.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.width(68.dp)) {
                            Text(item.start.toString(), fontWeight = FontWeight.Bold)
                            item.end?.let { Text(it.toString(), fontSize = 12.sp) }
                        }
                        Column(Modifier.weight(1f)) {
                            Text(item.title, fontWeight = FontWeight.Bold)
                            if (item.detail.isNotEmpty()) Text(item.detail, fontSize = 13.sp)
                        }
                        Text(if (item.event == null) "课程" else "日程", color = accent, fontSize = 12.sp)
                    }
                }
                item { TextButton(onClick = { edit(Editor("events")) }) { Text("＋ 添加当天日程") } }
                val tasks = if (mode == "月历") schedule.tasks.filter { it.optionalText("due") == day.toString() }
                    else schedule.tasks.filterNot { it.optBoolean("done") }.take(5)
                item { Text(if (mode == "月历") "当天截止" else "近期待办", fontWeight = FontWeight.Bold) }
                if (tasks.isEmpty()) item { Text("暂无待办", color = Color.Gray) }
                items(tasks) { TaskCard(it, busy, edit, toggle) }
            }
        }
    }
    if (add) AlertDialog(onDismissRequest = { add = false }, title = { Text("记一笔") }, text = {
        Column {
            listOf("tasks" to "待办", "events" to "日程", "homework" to "作业", "exam" to "考试",
                "courses" to "课程").forEach { (type, label) ->
                TextButton(onClick = {
                    add = false
                    edit(when (type) {
                        "homework" -> Editor("tasks", special = true, day = day.takeIf { mode == "月历" })
                        "exam" -> Editor("events", special = true)
                        "tasks" -> Editor(type, day = day.takeIf { mode == "月历" })
                        else -> Editor(type)
                    })
                }, modifier = Modifier.fillMaxWidth()) { Text(label) }
            }
        }
    }, confirmButton = { TextButton(onClick = { add = false }) { Text("取消") } })
}
