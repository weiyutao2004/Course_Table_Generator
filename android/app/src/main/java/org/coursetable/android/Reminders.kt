package org.coursetable.android

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import java.time.ZonedDateTime

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Reminders.refresh(context)
    }
}

internal object Reminders {
    private const val channel = "upcoming_courses"

    fun refresh(context: Context) {
        val alarm = context.getSystemService(AlarmManager::class.java)
        val pending = PendingIntent.getBroadcast(
            context, 1, Intent(context, ReminderReceiver::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        alarm.cancel(pending)
        val data = runCatching { OfflineStore(context).read() }.getOrNull() ?: return
        val schedule = Schedule(data)
        if (!schedule.settings.getBoolean("reminder_enabled")) return
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return

        val lead = schedule.settings.getInt("reminder_minutes").toLong()
        val now = ZonedDateTime.now()
        val history = context.getSharedPreferences("reminder_history", Context.MODE_PRIVATE)
        val notified = history.getStringSet("sent", emptySet()).orEmpty()
            .filterTo(mutableSetOf()) { it.take(10) >= now.toLocalDate().toString() }
        var next = now.plusDays(1)
        val ready = mutableListOf<String>()
        for (offset in 0L..2L) {
            val day = now.toLocalDate().plusDays(offset)
            for (lesson in schedule.day(day).items.filter { it.event == null }) {
                val starts = ZonedDateTime.of(day, lesson.start, now.zone)
                val key = "$day:${lesson.start}:${lesson.id}:${lesson.title}"
                if (starts.isBefore(now.minusMinutes(1)) || key in notified) continue
                val trigger = starts.minusMinutes(lead)
                if (trigger > now) {
                    if (trigger < next) next = trigger
                } else {
                    ready.add("${starts.toLocalTime()}  ${lesson.title}")
                    notified.add(key)
                }
            }
        }
        if (ready.isNotEmpty()) {
            val notifications = context.getSystemService(NotificationManager::class.java)
            notifications.createNotificationChannel(NotificationChannel(channel, "课前提醒", NotificationManager.IMPORTANCE_DEFAULT))
            val open = PendingIntent.getActivity(context, 2, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
            notifications.notify(1, NotificationCompat.Builder(context, channel)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("课前提醒")
                .setContentText(ready.first())
                .setStyle(NotificationCompat.BigTextStyle().bigText(ready.joinToString("\n")))
                .setContentIntent(open).setAutoCancel(true).build())
        }
        history.edit().putStringSet("sent", notified).apply()

        val millis = next.toInstant().toEpochMilli()
        try {
            if (Build.VERSION.SDK_INT < 31 || alarm.canScheduleExactAlarms()) {
                alarm.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
            } else alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
        } catch (_: SecurityException) {
            alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
        }
    }
}
