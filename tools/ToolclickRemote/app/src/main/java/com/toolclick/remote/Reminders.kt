package com.toolclick.remote

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

/** 1 hẹn giờ lưu trên điện thoại. fireAt tính bằng mili-giây. */
data class LocalReminder(
    val id: String,
    val serial: String,
    val name: String,
    val msg: String,
    val fireAt: Long,
    val synced: Boolean,          // đã lưu lên toolclick chưa
    val deleted: Boolean = false, // đã xoá trên điện thoại, chờ báo cho toolclick
)

/** Lưu hẹn giờ trên điện thoại (còn nguyên khi tắt app / tắt máy / PC tắt). */
object ReminderStore {
    private fun sp(ctx: Context) = ctx.getSharedPreferences("reminders", Context.MODE_PRIVATE)

    @Synchronized
    fun all(ctx: Context): List<LocalReminder> {
        val arr = runCatching { JSONArray(sp(ctx).getString("list", "[]")) }.getOrElse { JSONArray() }
        return (0 until arr.length()).mapNotNull { i ->
            val o = arr.optJSONObject(i) ?: return@mapNotNull null
            LocalReminder(
                o.optString("id"), o.optString("serial"), o.optString("name"), o.optString("msg"),
                o.optLong("fireAt"), o.optBoolean("synced"), o.optBoolean("deleted"),
            )
        }
    }

    @Synchronized
    private fun saveAll(ctx: Context, list: List<LocalReminder>) {
        val arr = JSONArray()
        list.forEach {
            arr.put(
                JSONObject().put("id", it.id).put("serial", it.serial).put("name", it.name).put("msg", it.msg)
                    .put("fireAt", it.fireAt).put("synced", it.synced).put("deleted", it.deleted)
            )
        }
        sp(ctx).edit().putString("list", arr.toString()).apply()
    }

    @Synchronized
    fun find(ctx: Context, id: String) = all(ctx).firstOrNull { it.id == id }

    @Synchronized
    fun upsert(ctx: Context, r: LocalReminder) = saveAll(ctx, all(ctx).filter { it.id != r.id } + r)

    @Synchronized
    fun remove(ctx: Context, id: String) = saveAll(ctx, all(ctx).filter { it.id != id })

    /** Đánh dấu đã báo. Trả về true nếu đây là lần đầu (dùng để không báo trùng PC + điện thoại). */
    @Synchronized
    fun markFired(ctx: Context, id: String): Boolean {
        if (id.isBlank()) return true
        val arr = runCatching { JSONArray(sp(ctx).getString("fired", "[]")) }.getOrElse { JSONArray() }
        val ids = (0 until arr.length()).map { arr.optString(it) }
        if (id in ids) return false
        val keep = (ids + id).takeLast(300)
        sp(ctx).edit().putString("fired", JSONArray(keep).toString()).apply()
        return true
    }

    @Synchronized
    fun wasFired(ctx: Context, id: String): Boolean {
        val arr = runCatching { JSONArray(sp(ctx).getString("fired", "[]")) }.getOrElse { JSONArray() }
        return (0 until arr.length()).any { arr.optString(it) == id }
    }

    fun newId(): String = "p" + UUID.randomUUID().toString().replace("-", "").take(11)
}

/** Đặt báo thức Android cho từng hẹn: tới giờ điện thoại tự báo, không cần PC. */
object AlarmScheduler {
    private const val ACTION = "com.toolclick.remote.REMINDER"

    private fun intent(ctx: Context, id: String) =
        Intent(ctx, ReminderReceiver::class.java).setAction(ACTION).putExtra("id", id)

    fun exactAllowed(ctx: Context): Boolean {
        if (Build.VERSION.SDK_INT < 31) return true
        return ctx.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()
    }

    fun schedule(ctx: Context, r: LocalReminder) {
        if (r.deleted || r.fireAt <= System.currentTimeMillis()) return
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(
            ctx, r.id.hashCode(), intent(ctx, r.id),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        try {
            if (exactAllowed(ctx)) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, r.fireAt, pi)
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, r.fireAt, pi)   // có thể trễ vài phút
        } catch (e: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, r.fireAt, pi)
        }
    }

    fun cancel(ctx: Context, id: String) {
        val pi = PendingIntent.getBroadcast(
            ctx, id.hashCode(), intent(ctx, id),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_NO_CREATE
        ) ?: return
        ctx.getSystemService(AlarmManager::class.java).cancel(pi)
        pi.cancel()
    }

    fun rescheduleAll(ctx: Context) {
        val now = System.currentTimeMillis()
        ReminderStore.all(ctx).forEach { r ->
            if (!r.deleted && r.fireAt > now) schedule(ctx, r)
            else if (!r.deleted && r.fireAt <= now && r.synced) ReminderStore.remove(ctx, r.id)
        }
    }
}

fun reminderNotifId(id: String) = (id.hashCode() and 0x7fffffff) % 100_000 + 200_000

/** Báo thức tới giờ -> hiện thông báo (chuông/rung). */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val id = intent.getStringExtra("id") ?: return
        val r = ReminderStore.find(ctx, id) ?: return
        ReminderStore.remove(ctx, id)
        if (r.deleted) return
        if (ReminderStore.markFired(ctx, id)) {
            Alerts.show(ctx, reminderNotifId(id), "⏰ ${r.name.ifBlank { "Toolclick" }}", r.msg)
        }
    }
}

/** Khởi động lại máy / cập nhật app thì Android xoá hết báo thức -> đặt lại. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        AlarmScheduler.rescheduleAll(ctx)
        if (Prefs.notify(ctx) && Prefs.api(ctx) != null) {
            runCatching { NotifyService.start(ctx) }
        }
    }
}

/** Tạo / xoá / đồng bộ hẹn giữa điện thoại và toolclick. */
object ReminderSync {
    private val mutex = Mutex()

    /**
     * Tạo hẹn: lưu + đặt báo thức trên điện thoại trước, rồi gửi lên toolclick.
     * Trả về true nếu đã lưu được lên toolclick, false nếu tạm chỉ có trên điện thoại.
     */
    suspend fun create(ctx: Context, api: Api?, serial: String, name: String, msg: String, fireAt: Long): Boolean {
        val r = LocalReminder(ReminderStore.newId(), serial, name, msg, fireAt, synced = false)
        if (serial.isNotEmpty()) {
            // Mỗi máy 1 hẹn (giống toolclick): hẹn mới thay hẹn cũ
            ReminderStore.all(ctx).filter { it.serial == serial && !it.deleted }.forEach {
                AlarmScheduler.cancel(ctx, it.id); ReminderStore.remove(ctx, it.id)
            }
        }
        ReminderStore.upsert(ctx, r)
        AlarmScheduler.schedule(ctx, r)
        if (api == null) return false
        return try {
            api.createReminder(r.id, serial, msg, fireAt)
            ReminderStore.upsert(ctx, r.copy(synced = true))
            true
        } catch (e: Exception) {
            false
        }
    }

    suspend fun delete(ctx: Context, api: Api?, id: String) {
        AlarmScheduler.cancel(ctx, id)
        val r = ReminderStore.find(ctx, id) ?: return
        if (api != null) {
            try {
                api.deleteReminder(id)
                ReminderStore.remove(ctx, id)
                return
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
            }
        }
        // Chưa báo được cho toolclick: giữ dấu xoá, lần đồng bộ sau sẽ gửi
        if (r.synced) ReminderStore.upsert(ctx, r.copy(deleted = true, synced = false))
        else ReminderStore.remove(ctx, id)
    }

    /** Đẩy thay đổi trên điện thoại lên toolclick, rồi lấy danh sách hẹn từ toolclick về. */
    suspend fun sync(ctx: Context, api: Api): Boolean = mutex.withLock {
        try {
            val now = System.currentTimeMillis()
            for (r in ReminderStore.all(ctx).filter { !it.synced }) {
                when {
                    r.deleted -> { api.deleteReminder(r.id); ReminderStore.remove(ctx, r.id) }
                    r.fireAt > now -> {
                        api.createReminder(r.id, r.serial, r.msg, r.fireAt)
                        ReminderStore.upsert(ctx, r.copy(synced = true))
                    }
                    else -> Unit   // đã qua giờ: báo thức trên điện thoại lo
                }
            }
            val remote = api.reminders()
            val ids = remote.map { it.id }.toSet()
            for (r in ReminderStore.all(ctx)) {
                // Hẹn đã xoá/đã báo trên PC thì xoá luôn trên điện thoại
                if (r.synced && r.id !in ids) {
                    AlarmScheduler.cancel(ctx, r.id); ReminderStore.remove(ctx, r.id)
                }
            }
            for (rr in remote) {
                if (rr.fireAt > now && !ReminderStore.wasFired(ctx, rr.id)) {
                    val lr = LocalReminder(rr.id, rr.serial, rr.name, rr.msg, rr.fireAt, synced = true)
                    ReminderStore.upsert(ctx, lr)
                    AlarmScheduler.schedule(ctx, lr)
                }
            }
            true
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            false
        }
    }
}
