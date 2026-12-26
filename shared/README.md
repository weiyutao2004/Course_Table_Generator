# 跨平台备份 v2

两个客户端均接受 v1 和 v2，完整导出写 v2。参见 [v2 共用样例](fixtures/backup-v2.json)。原有课程、作息、假期和调课字段保持不变。

- v2 必须有 `calendar.tasks` 数组。任务至少包含字符串 `id` 和非空 `title`。可选 `kind` 为 `task`（默认）或 `homework`，`done` 为布尔值，默认 false。无截止日则 `due`、`due_time` 和 `reminder` 为空。仅有日期时按 23:59 处理。任务不参与调课或占用课时。
- `calendar.events` 在原有字段上增加可选 `kind`（默认 `event` 或 `exam`）、`repeat`（默认 `none`，另有 `daily` / `weekdays` / `weekly` / `biweekly`）和 `until`（最后一天，含当天，可为空）。重复以原日期为起点，工作日仅周一至周五。先按调课规则确定来源日期，再匹配当天的重复项，同一系列同一天最多一次。编辑及删除作用于整组。
- 两类记录都可附加 `course`（课程名快照）、`note`（备注）、`reminder`（提前 0–1440 分钟的整数，0 为准时，空或缺省关闭）。ID 在各自数组内唯一。空日期、钟点与提醒用 JSON null 或省略。课程、任务和日程的提醒独立计算。
- v1 导入时缺失的待办列表默认为空，旧事件按单次处理。桌面首次修改旧日历会保留 `calendar-before-v2.json`，Android 首次读取旧数据时在应用目录保留 `schedule-before-v2.json`。这两份文件仅用于本地保护。两端完整恢复前仍会保存当前数据。
- 用 `python -B -m unittest discover -s shared/tests` 验证桌面端。无显示环境会跳过 Tk 窗口测试，可用 `xvfb-run -a` 启动。Android 在 `android/` 运行 `./gradlew :app:testDebugUnitTest`。

## v1 格式

Android 和 Windows 读写同一份 UTF-8 JSON。`backup-v1.json` 是含分周排课、事件、假期和跨周调课的合成样例，两端测试都从这里读取。

- 根对象包含 `format: "course-table-backup"`、`schema_version: 1`、`courses`、`calendar` 和 `settings`。
- `courses` 沿用现有 Windows 课程结构。每门课有唯一正整数 `id`，每条 `session` 有周次区间 `[起始周, 结束周]` 和节次 `[星期, 起始节, 结束节]`。星期从 0（周一）开始，节次从 1 开始，区间包含首尾。
- `calendar` 有 `events`、`holidays`、`adjustments` 三个数组，各自使用唯一字符串 ID。调课按数组顺序执行。先按规则决定原日期与实际日期，再在实际日期应用假期停课；只停课程，手动事件仍显示。
- `settings` 包含 `term_start`（可为 null）、`period_times`（12 组开始与结束时间）、`reminder_enabled`、`reminder_minutes`。日期是 `YYYY-MM-DD`，钟点是 `HH:MM`，均按校历的本地日期和钟点解释。
- 恢复是整份替换。设备字号、通知权限和已提醒记录由各平台本地维护。现有课程专用 JSON／CSV 继续按原方式导入。
