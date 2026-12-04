package org.coursetable.android

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.temporal.TemporalAdjusters

private val ink = Color(0xFF202339)
private val accent = Color(0xFF5141BD)
private val paper = Color(0xFFF5F6FD)
private val palette = lightColorScheme(primary = accent, background = paper, surface = Color.White,
    onSurface = ink, onBackground = ink, secondaryContainer = Color(0xFFEAE6FF))

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = OfflineStore(this)
        val initial = runCatching(store::read)
        setContent {
            MaterialTheme(colorScheme = palette) {
                initial.fold(
                    onSuccess = { CourseTable(store, it) },
                    onFailure = { error ->
                        Surface(modifier = Modifier.fillMaxSize()) {
                            Box(Modifier.safeDrawingPadding().padding(24.dp), contentAlignment = Alignment.Center) {
                                Text("无法读取本地课表，已保留数据。\n${error.message.orEmpty()}")
                            }
                        }
                    },
                )
            }
        }
        Reminders.refresh(this)
    }

    @Composable
    private fun CourseTable(store: OfflineStore, initial: JSONObject) {
        var data by remember { mutableStateOf(initial) }
        val schedule = remember(data) { Schedule(data) }
        var page by remember { mutableIntStateOf(0) }
        var calendarTab by remember { mutableStateOf("events") }
        var selectedDate by remember { mutableStateOf(LocalDate.now()) }
        var editor by remember { mutableStateOf<Editor?>(null) }
        var eventDetail by remember { mutableStateOf<JSONObject?>(null) }
        var dateDialog by remember { mutableStateOf(false) }
        var weekOverview by remember { mutableStateOf(false) }
        var incoming by remember { mutableStateOf<JSONObject?>(null) }
        var pendingDelete by remember { mutableStateOf<Editor?>(null) }
        var error by remember { mutableStateOf<String?>(null) }
        var busy by remember { mutableStateOf(false) }
        val scope = rememberCoroutineScope()
        val snackbar = remember { SnackbarHostState() }

        fun persist(candidate: JSONObject, restore: Boolean = false) {
            val old = data
            busy = true
            scope.launch {
                val saved = withContext(Dispatchers.IO) { runCatching {
                    if (restore) store.restore(candidate, old) else store.save(candidate)
                } }
                busy = false
                saved.onSuccess {
                    data = candidate
                    editor = null
                    incoming = null
                    pendingDelete = null
                    if (restore) getSharedPreferences("reminder_history", MODE_PRIVATE).edit().clear().apply()
                    Reminders.refresh(this@MainActivity)
                    snackbar.showSnackbar(if (restore) "已恢复完整备份" else "已保存")
                }.onFailure { error = it.message ?: "无法保存数据" }
            }
        }

        val export = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
            if (uri != null) {
                val snapshot = data.toString(2)
                scope.launch {
                    withContext(Dispatchers.IO) {
                        runCatching {
                            checkNotNull(contentResolver.openOutputStream(uri, "wt")) { "无法打开导出文件" }
                                .bufferedWriter(Charsets.UTF_8).use { it.write(snapshot) }
                        }
                    }.onSuccess { snackbar.showSnackbar("完整备份已导出") }
                        .onFailure { error = it.message ?: "导出失败" }
                }
            }
        }
        val import = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) scope.launch {
                withContext(Dispatchers.IO) { runCatching {
                    val source = checkNotNull(contentResolver.openInputStream(uri)) { "无法打开备份文件" }
                    validateBackup(JSONObject(source.bufferedReader(Charsets.UTF_8).use { it.readText() }.trimStart('\uFEFF')))
                } }.onSuccess { incoming = it }.onFailure { error = it.message ?: "备份格式无效" }
            }
        }
        val notificationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
            Reminders.refresh(this)
        }

        Scaffold(
            containerColor = paper,
            snackbarHost = { SnackbarHost(snackbar) },
            bottomBar = {
                NavigationBar(containerColor = Color.White) {
                    listOf("课表" to "表", "课程" to "课", "校历" to "历", "设置" to "设").forEachIndexed { index, tab ->
                        NavigationBarItem(selected = index == page, onClick = { page = index },
                            icon = { Text(tab.second, fontWeight = FontWeight.SemiBold) }, label = { Text(tab.first) })
                    }
                }
            },
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding).padding(horizontal = 18.dp)) {
                Spacer(Modifier.height(12.dp))
                when (page) {
                    0 -> {
                        val monday = selectedDate.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
                        val actual = schedule.day(selectedDate)
                        Title("周课表", if (schedule.week(selectedDate) != null) "第 ${schedule.week(selectedDate)} 周"
                            else "按日期查看")
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically) {
                            TextButton(onClick = { selectedDate = selectedDate.minusWeeks(1) }) { Text("‹ 上周") }
                            TextButton(onClick = { dateDialog = true }) { Text(selectedDate.toString()) }
                            TextButton(onClick = { selectedDate = selectedDate.plusWeeks(1) }) { Text("下周 ›") }
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                            repeat(7) { index ->
                                val day = monday.plusDays(index.toLong())
                                val active = selectedDate == day
                                Column(
                                    Modifier.weight(1f).background(if (active) accent else Color.White, RoundedCornerShape(14.dp))
                                        .clickable { selectedDate = day; weekOverview = false }.padding(vertical = 9.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                ) {
                                    Text(weekdayNames[index].last().toString(), color = if (active) Color.White else ink)
                                    Text(day.dayOfMonth.toString(), fontSize = 12.sp, color = if (active) Color.White else ink)
                                }
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                            TextButton(onClick = { selectedDate = LocalDate.now(); weekOverview = false }) { Text("回到今天") }
                            TextButton(onClick = { weekOverview = !weekOverview }) { Text(if (weekOverview) "查看当天" else "全周概览") }
                            TextButton(onClick = { editor = Editor("events") }, enabled = !busy) { Text("＋ 事件") }
                        }
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                            if (weekOverview) {
                                items(7) { index ->
                                    val day = monday.plusDays(index.toLong())
                                    val plan = schedule.day(day)
                                    ItemCard("${weekdayNames[index]} · ${day.monthValue}/${day.dayOfMonth}",
                                        plan.holidays.joinToString("、"),
                                        plan.items.joinToString("\n") { "${it.start}  ${it.title}" }.ifBlank { "当天没有安排" }) {
                                        selectedDate = day
                                        weekOverview = false
                                    }
                                }
                            } else {
                                if (actual.holidays.isNotEmpty() || actual.adjusted) item {
                                    ItemCard(actual.holidays.joinToString("、").ifBlank { "当天已调课" },
                                        if (actual.holidays.isNotEmpty()) "假期停课" else "")
                                }
                                if (actual.items.isEmpty()) item { Empty("当天没有课程或事件") }
                                items(actual.items) { item ->
                                    ItemCard(item.title, timeLabel(item.start.toString(), item.end?.toString()),
                                        item.detail, item.event != null) {
                                        if (item.event != null) eventDetail = item.event
                                        else data.rows("courses").find { it.getInt("id").toString() == item.id }
                                            ?.let { editor = Editor("courses", it) }
                                    }
                                }
                            }
                        }
                    }
                    1 -> {
                        Title("课程管理", "${data.rows("courses").size} 门课程")
                        Button(onClick = { editor = Editor("courses") }, enabled = !busy) { Text("添加课程") }
                        RecordList(data.rows("courses").sortedBy { it.getString("course_name") }, "暂无课程",
                            { it.getString("course_name") },
                            { "${it.optionalText("teacher")} · ${it.optDouble("credits", 0.0)} 学分 · ${it.rows("sessions").size} 条安排" },
                            { editor = Editor("courses", it) })
                    }
                    2 -> {
                        Title("校历", "一次性事件与日期调整")
                        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                            listOf("events" to "事件", "holidays" to "假期", "adjustments" to "调课").forEach { tab ->
                                FilterChip(selected = calendarTab == tab.first, onClick = { calendarTab = tab.first },
                                    label = { Text(tab.second) })
                            }
                        }
                        val label = labelFor(calendarTab)
                        Button(onClick = { editor = Editor(calendarTab) }, enabled = !busy) { Text("添加$label") }
                        var records = data.getJSONObject("calendar").rows(calendarTab)
                        if (calendarTab == "events") records = records.sortedWith(compareBy(
                            { schedule.eventDate(it) ?: LocalDate.MAX }, { it.getString("start") },
                        ))
                        RecordList(records, "暂无$label",
                            { it.optString("title").ifBlank { if (it.getString("mode") == "swap") "日期互换" else "单向移动" } },
                            {
                                when (calendarTab) {
                                    "events" -> "${schedule.eventDate(it) ?: "已被调课覆盖"}  " +
                                        timeLabel(it.getString("start"), it.optionalText("end"))
                                    "holidays" -> "${it.getString("start")} ～ ${it.getString("end")}"
                                    else -> "${it.getString("source")} → ${it.getString("target")}"
                                }
                            },
                            { if (calendarTab == "events") eventDetail = it else editor = Editor(calendarTab, it) })
                    }
                    else -> {
                        Title("设置与备份", "课表保存在这台设备")
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            item { ItemCard("学期、作息与提醒", schedule.settings.optionalText("term_start").ifBlank { "设置学期开学日期" }) {
                                editor = Editor("settings")
                            } }
                            item { ItemCard("导出完整备份", "生成可在 Windows 或 Android 恢复的 JSON 文件") {
                                if (!busy) export.launch("CourseTable-backup.json")
                            } }
                            item { ItemCard("恢复完整备份", "选择文件，预览后替换当前课表和校历") {
                                if (!busy) import.launch(arrayOf("*/*"))
                            } }
                            item { ItemCard("撤销上次整份恢复", "使用恢复前自动保存的备份") {
                                if (!busy) scope.launch {
                                    withContext(Dispatchers.IO) { runCatching(store::previousBackup) }
                                        .onSuccess { incoming = it }
                                        .onFailure { error = "没有可用的恢复前备份" }
                                }
                            } }
                            if (Build.VERSION.SDK_INT >= 33) item {
                                ItemCard("允许提醒通知", "由 Android 系统管理") {
                                    notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
                                }
                            }
                            if (Build.VERSION.SDK_INT >= 31) item {
                                ItemCard("允许准点提醒", "未授权时，通知可能由系统延后") {
                                    startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:$packageName")))
                                }
                            }
                        }
                    }
                }
            }
        }

        editor?.let { current ->
            EditDialog(current, data, selectedDate, busy, { editor = null }, { candidate -> persist(candidate) },
                { pendingDelete = current })
        }
        eventDetail?.let { event ->
            val effective = schedule.eventDate(event)
            AlertDialog(onDismissRequest = { eventDetail = null }, title = { Text(event.getString("title")) },
                text = { Text(listOf(
                    "${effective ?: "已被调课覆盖"}  ${timeLabel(event.getString("start"), event.optionalText("end"))}",
                    if (effective?.toString() != event.getString("date")) "原日期 ${event.getString("date")}" else "",
                    event.optionalText("location"), event.optionalText("note"),
                ).filter(String::isNotBlank).joinToString("\n\n")) },
                confirmButton = { TextButton(onClick = { eventDetail = null; editor = Editor("events", event) }) { Text("编辑") } },
                dismissButton = { if (effective != null) TextButton(onClick = {
                    selectedDate = effective
                    page = 0
                    eventDetail = null
                    weekOverview = false
                }) { Text("查看所在日") } })
        }
        incoming?.let { pending ->
            AlertDialog(onDismissRequest = { if (!busy) incoming = null }, title = { Text("恢复完整备份") },
                text = { val calendar = pending.getJSONObject("calendar"); Text(
                    "课程 ${pending.rows("courses").size} 门 · 事件 ${calendar.rows("events").size} 个\n" +
                        "假期 ${calendar.rows("holidays").size} 条 · 调课 ${calendar.rows("adjustments").size} 条\n\n" +
                        "恢复会替换现有课表和校历，并先保存恢复前的备份。") },
                confirmButton = { Button(enabled = !busy, onClick = { persist(pending, restore = true) }) { Text("确认恢复") } },
                dismissButton = { TextButton(enabled = !busy, onClick = { incoming = null }) { Text("取消") } })
        }
        pendingDelete?.let { selection ->
            AlertDialog(onDismissRequest = { pendingDelete = null }, title = { Text("删除${labelFor(selection.kind)}？") },
                confirmButton = {
                    Button(enabled = !busy, onClick = {
                        val copy = JSONObject(data.toString())
                        replaceRecord(recordParent(copy, selection.kind), selection.kind, null, selection.record!!.get("id"))
                        persist(copy)
                    }) { Text("删除") }
                },
                dismissButton = { TextButton(onClick = { pendingDelete = null }) { Text("取消") } })
        }
        if (dateDialog) {
            var text by remember { mutableStateOf(selectedDate.toString()) }
            var dateError by remember { mutableStateOf("") }
            AlertDialog(onDismissRequest = { dateDialog = false }, title = { Text("跳转到日期") },
                text = { Column { Field("日期（YYYY-MM-DD）", text) { text = it }; Text(dateError) } },
                confirmButton = { Button(onClick = {
                    runCatching { date(text.trim()) }.onSuccess { selectedDate = it; dateDialog = false }
                        .onFailure { dateError = it.message.orEmpty() }
                }) { Text("查看") } })
        }
        error?.let { message ->
            AlertDialog(onDismissRequest = { error = null }, title = { Text("操作未完成") }, text = { Text(message) },
                confirmButton = { TextButton(onClick = { error = null }) { Text("关闭") } })
        }
    }
}

@Composable
private fun Title(title: String, detail: String) {
    Text(title, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
    Text(detail, style = MaterialTheme.typography.bodyMedium, color = Color(0xFF666B80))
    Spacer(Modifier.height(10.dp))
}

@Composable
private fun Empty(text: String) {
    Box(Modifier.fillMaxWidth().padding(vertical = 26.dp), contentAlignment = Alignment.Center) { Text(text) }
}

@Composable
private fun ItemCard(title: String, label: String, detail: String = "", event: Boolean = false, action: (() -> Unit)? = null) {
    val modifier = if (action == null) Modifier.fillMaxWidth() else Modifier.fillMaxWidth().clickable(onClick = action)
    Card(modifier, shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = if (event) Color(0xFFFFE9F6) else Color.White)) {
        Column(Modifier.padding(14.dp)) {
            if (label.isNotBlank()) Text(label, color = accent, fontSize = 12.sp)
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
            if (detail.isNotBlank()) Text(detail, fontSize = 13.sp, color = Color(0xFF585E73))
        }
    }
}

@Composable
private fun RecordList(items: List<JSONObject>, empty: String, title: (JSONObject) -> String,
                       subtitle: (JSONObject) -> String, onClick: (JSONObject) -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(9.dp)) {
        if (items.isEmpty()) item { Empty(empty) }
        items(items) { ItemCard(title(it), subtitle(it)) { onClick(it) } }
    }
}

internal fun timeLabel(start: String, end: String?) = if (end.isNullOrBlank()) start else "$start–$end"
