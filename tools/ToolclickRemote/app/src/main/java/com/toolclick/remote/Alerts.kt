package com.toolclick.remote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

/**
 * Thông báo có chuông + rung theo cài đặt của người dùng.
 * Android không cho đổi âm thanh của 1 kênh thông báo sau khi tạo, nên mỗi kiểu cài đặt
 * dùng 1 kênh riêng (id tính từ cài đặt) và xoá kênh cũ khi đổi.
 */
object Alerts {
    const val MODE_DEFAULT = "default"   // âm báo mặc định
    const val MODE_ALARM = "alarm"       // chuông báo thức
    const val MODE_CUSTOM = "custom"     // nhạc tự chọn
    const val MODE_NONE = "none"         // không kêu

    private val PATTERN = longArrayOf(0, 700, 300, 700, 300, 1200)

    private fun sp(ctx: Context) = ctx.getSharedPreferences("alerts", Context.MODE_PRIVATE)

    fun mode(ctx: Context) = sp(ctx).getString("mode", MODE_ALARM) ?: MODE_ALARM
    fun customUri(ctx: Context) = sp(ctx).getString("custom_uri", "").orEmpty()
    fun customName(ctx: Context) = sp(ctx).getString("custom_name", "").orEmpty()
    fun vibrate(ctx: Context) = sp(ctx).getBoolean("vibrate", true)
    fun insistent(ctx: Context) = sp(ctx).getBoolean("insistent", false)

    fun setMode(ctx: Context, m: String) = sp(ctx).edit().putString("mode", m).apply()
    fun setVibrate(ctx: Context, on: Boolean) = sp(ctx).edit().putBoolean("vibrate", on).apply()
    fun setInsistent(ctx: Context, on: Boolean) = sp(ctx).edit().putBoolean("insistent", on).apply()
    fun setCustom(ctx: Context, uri: Uri, name: String?) = sp(ctx).edit()
        .putString("mode", MODE_CUSTOM).putString("custom_uri", uri.toString())
        .putString("custom_name", name ?: "Nhạc đã chọn").apply()

    private fun soundUri(ctx: Context): Uri? = when (mode(ctx)) {
        MODE_NONE -> null
        MODE_ALARM -> RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        MODE_CUSTOM -> customUri(ctx).takeIf { it.isNotBlank() }?.let { Uri.parse(it) }
            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
        else -> RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
    }

    private fun channelId(ctx: Context): String {
        val key = "${mode(ctx)}|${customUri(ctx)}|${vibrate(ctx)}"
        return "alert_" + Integer.toHexString(key.hashCode())
    }

    fun ensureChannel(ctx: Context): String {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        val id = channelId(ctx)
        if (nm.getNotificationChannel(id) == null) {
            val ch = NotificationChannel(id, "Cảnh báo & hẹn giờ", NotificationManager.IMPORTANCE_HIGH)
            ch.description = "Hẹn giờ và cảnh báo từ toolclick"
            val uri = soundUri(ctx)
            if (uri != null) {
                val usage = if (mode(ctx) == MODE_DEFAULT) AudioAttributes.USAGE_NOTIFICATION
                else AudioAttributes.USAGE_ALARM   // dùng âm lượng báo thức: vẫn kêu khi để chế độ rung/im lặng
                ch.setSound(
                    uri,
                    AudioAttributes.Builder()
                        .setUsage(usage)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build()
                )
            } else {
                ch.setSound(null, null)
            }
            ch.enableVibration(vibrate(ctx))
            if (vibrate(ctx)) ch.vibrationPattern = PATTERN
            ch.lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            nm.createNotificationChannel(ch)
            // Xoá các kênh của cài đặt cũ (và kênh "alerts" của bản trước)
            nm.notificationChannels
                .filter { (it.id.startsWith("alert_") && it.id != id) || it.id == "alerts" }
                .forEach { nm.deleteNotificationChannel(it.id) }
        }
        return id
    }

    fun canNotify(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(
            ctx, android.Manifest.permission.POST_NOTIFICATIONS
        ) == PackageManager.PERMISSION_GRANTED

    fun openAppIntent(ctx: Context): PendingIntent = PendingIntent.getActivity(
        ctx, 0,
        Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    fun show(ctx: Context, notifId: Int, title: String, text: String) {
        if (!canNotify(ctx)) return
        val ch = ensureChannel(ctx)
        val b = NotificationCompat.Builder(ctx, ch)
            .setSmallIcon(R.drawable.ic_stat_notify)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(if (mode(ctx) == MODE_DEFAULT) NotificationCompat.CATEGORY_REMINDER else NotificationCompat.CATEGORY_ALARM)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setAutoCancel(true)
            .setContentIntent(openAppIntent(ctx))
        if (vibrate(ctx)) b.setVibrate(PATTERN)   // cho Android < 8 (kênh lo phần còn lại)
        val n = b.build()
        if (insistent(ctx)) n.flags = n.flags or Notification.FLAG_INSISTENT   // kêu lặp tới khi mở/vuốt
        try {
            NotificationManagerCompat.from(ctx).notify(notifId, n)
        } catch (e: SecurityException) {
            // chưa có quyền thông báo
        }
    }

    fun test(ctx: Context) = show(ctx, 99, "⏰ Thử thông báo", "Âm thanh và rung đang dùng cho hẹn giờ.")
}
