package com.toolclick.remote

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Chạy nền, giữ 1 kết nối chờ (long-poll) tới toolclick và hiện thông báo
 * khi có: mất kết nối, idle, hẹn giờ, tin từ máy phụ...
 * Hẹn giờ KHÔNG phụ thuộc service này: báo thức trên điện thoại vẫn kêu khi PC tắt.
 */
class NotifyService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var loop: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createChannels(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val ongoing = NotificationCompat.Builder(this, CH_SERVICE)
            .setSmallIcon(R.drawable.ic_stat_notify)
            .setContentTitle("Đang theo dõi toolclick")
            .setContentText("Nhận thông báo từ PC")
            .setOngoing(true)
            .setContentIntent(Alerts.openAppIntent(this))
            .build()
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(this, ID_ONGOING, ongoing, type)

        if (loop?.isActive != true) loop = scope.launch { pollLoop() }
        return START_STICKY
    }

    private suspend fun pollLoop() {
        var failures = 0
        var lastSync = 0L
        while (scope.isActive) {
            val api = Prefs.api(this)
            if (api == null || !Prefs.notify(this)) {
                stopSelf()
                return
            }
            try {
                // Đồng bộ hẹn giờ mỗi phút (hẹn tạo trên PC cũng có báo thức trên điện thoại)
                if (System.currentTimeMillis() - lastSync > 60_000) {
                    if (ReminderSync.sync(this, api)) lastSync = System.currentTimeMillis()
                }
                var since = Prefs.lastEventId(this)
                if (since < 0) {
                    // Lần đầu: bỏ qua thông báo cũ, chỉ lấy từ bây giờ
                    since = api.events(Long.MAX_VALUE / 2, 0).second
                    Prefs.setLastEventId(this, since)
                }
                val (events, last) = api.events(since, 25)
                events.forEach { show(it) }
                if (last < since) Prefs.setLastEventId(this, last)   // toolclick vừa khởi động lại
                else if (events.isNotEmpty()) Prefs.setLastEventId(this, last)
                failures = 0
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failures++
                delay(minOf(60_000L, 5_000L * failures))   // mất mạng: thử lại chậm dần
            }
        }
    }

    private fun show(e: Event) {
        if (e.rid.isNotBlank()) {
            // Hẹn giờ: PC và điện thoại đều có thể báo -> chỉ hiện 1 lần
            AlarmScheduler.cancel(this, e.rid)
            ReminderStore.remove(this, e.rid)
            if (!ReminderStore.markFired(this, e.rid)) return
            Alerts.show(this, reminderNotifId(e.rid), "⏰ ${e.title.ifBlank { "Toolclick" }}", e.message)
            return
        }
        Alerts.show(this, (e.id % 100_000).toInt() + 1000, e.title.ifBlank { "Toolclick" }, e.message)
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val CH_SERVICE = "service"
        private const val ID_ONGOING = 1

        fun createChannels(ctx: Context) {
            val nm = ctx.getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(
                NotificationChannel(CH_SERVICE, "Chạy nền", NotificationManager.IMPORTANCE_MIN)
            )
            Alerts.ensureChannel(ctx)
        }

        fun start(ctx: Context) = ContextCompat.startForegroundService(ctx, Intent(ctx, NotifyService::class.java))
        fun stop(ctx: Context) = ctx.stopService(Intent(ctx, NotifyService::class.java))
    }
}
