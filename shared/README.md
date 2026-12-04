# 跨平台备份 v1

Android 和 Windows 读写同一份 UTF-8 JSON。`backup-v1.json` 是含分周排课、事件、假期和跨周调课的合成样例，两端测试都从这里读取。

- 根对象包含 `format: "course-table-backup"`、`schema_version: 1`、`courses`、`calendar` 和 `settings`。
- `courses` 沿用现有 Windows 课程结构。每门课有唯一正整数 `id`，每条 `session` 有周次区间 `[起始周, 结束周]` 和节次 `[星期, 起始节, 结束节]`。星期从 0（周一）开始，节次从 1 开始，区间包含首尾。
- `calendar` 有 `events`、`holidays`、`adjustments` 三个数组，各自使用唯一字符串 ID。调课按数组顺序执行。先按规则决定原日期与实际日期，再在实际日期应用假期停课；只停课程，手动事件仍显示。
- `settings` 包含 `term_start`（可为 null）、`period_times`（12 组开始与结束时间）、`reminder_enabled`、`reminder_minutes`。日期是 `YYYY-MM-DD`，钟点是 `HH:MM`，均按校历的本地日期和钟点解释。
- 恢复是整份替换。设备字号、通知权限和已提醒记录由各平台本地维护。现有课程专用 JSON／CSV 继续按原方式导入。
