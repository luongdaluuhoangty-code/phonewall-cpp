package com.toolclick.remote

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

class ApiException(val code: Int, message: String) : Exception(message)

data class Device(
    val serial: String,
    val name: String,
    val model: String,
    val ip: String,
    val status: String,
    val script: String,
    val loop: Boolean,
    val master: Boolean,
    val server: String,
    val level: String,
    val gmail: String,
    val note: String,
    val notify: String,
    val log: List<String>,
)

data class Summary(val total: Int, val running: Int, val unauthorized: Int)

data class Snapshot(val devices: List<Device>, val summary: Summary, val runFile: String)

data class ScreenShot(val bitmap: Bitmap, val deviceWidth: Int, val deviceHeight: Int)

data class Event(
    val id: Long, val kind: String, val serial: String, val title: String, val message: String,
    val rid: String = "",   // id hẹn giờ (nếu là thông báo hẹn giờ)
)

data class RemoteReminder(val id: String, val serial: String, val name: String, val msg: String, val fireAt: Long)

/** Client gọi Remote API của toolclick. */
class Api(baseUrl: String, private val token: String) {
    private val base = baseUrl.trim().trimEnd('/')

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    private fun open(path: String, method: String, readTimeoutMs: Int): HttpURLConnection {
        val c = URL(base + path).openConnection() as HttpURLConnection
        c.requestMethod = method
        c.connectTimeout = 8000
        c.readTimeout = readTimeoutMs
        c.setRequestProperty("Authorization", "Bearer $token")
        c.setRequestProperty("Accept", "application/json")
        return c
    }

    private fun check(c: HttpURLConnection): Int {
        val code = c.responseCode
        if (code !in 200..299) {
            val text = c.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
            c.disconnect()
            val msg = runCatching { JSONObject(text).optString("error") }.getOrNull()
                .orEmpty().ifBlank { "Lỗi HTTP $code" }
            throw ApiException(code, msg)
        }
        return code
    }

    private fun readJson(c: HttpURLConnection): JSONObject {
        check(c)
        val text = c.inputStream.bufferedReader().use { it.readText() }
        c.disconnect()
        return if (text.isBlank()) JSONObject() else JSONObject(text)
    }

    suspend fun get(path: String, readTimeoutMs: Int = 15000): JSONObject = withContext(Dispatchers.IO) {
        readJson(open(path, "GET", readTimeoutMs))
    }

    suspend fun post(path: String, body: JSONObject = JSONObject()): JSONObject = withContext(Dispatchers.IO) {
        val c = open(path, "POST", 20000)
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        readJson(c)
    }

    // ---------- API ----------
    suspend fun ping() = get("/api/ping")

    suspend fun snapshot(): Snapshot {
        val j = get("/api/devices")
        val arr = j.optJSONArray("devices") ?: JSONArray()
        val list = (0 until arr.length()).map { i ->
            val d = arr.getJSONObject(i)
            val logArr = d.optJSONArray("log") ?: JSONArray()
            Device(
                serial = d.optString("serial"),
                name = d.optString("name"),
                model = d.optString("model"),
                ip = d.optString("ip"),
                status = d.optString("status"),
                script = d.optString("script"),
                loop = d.optBoolean("loop"),
                master = d.optBoolean("master"),
                server = d.optString("server"),
                level = d.optString("level"),
                gmail = d.optString("gmail"),
                note = d.optString("note"),
                notify = d.optString("notify"),
                log = (0 until logArr.length()).map { logArr.optString(it) },
            )
        }
        val s = j.optJSONObject("summary") ?: JSONObject()
        return Snapshot(
            list,
            Summary(s.optInt("total"), s.optInt("running"), s.optInt("unauthorized")),
            j.optString("run_file"),
        )
    }

    suspend fun scripts(): List<String> {
        val arr = get("/api/scripts").optJSONArray("scripts") ?: JSONArray()
        return (0 until arr.length()).map { arr.optString(it) }
    }

    suspend fun start(serial: String) = post("/api/devices/${enc(serial)}/start")
    suspend fun stop(serial: String) = post("/api/devices/${enc(serial)}/stop")
    suspend fun startAll(script: String) = post("/api/start_all", JSONObject().put("script", script))
    suspend fun stopAll() = post("/api/stop_all")
    suspend fun setConfig(serial: String, body: JSONObject) = post("/api/devices/${enc(serial)}/config", body)

    suspend fun tap(serial: String, x: Int, y: Int) =
        post("/api/devices/${enc(serial)}/tap", JSONObject().put("x", x).put("y", y))

    suspend fun swipe(serial: String, x1: Int, y1: Int, x2: Int, y2: Int, dur: Int) =
        post(
            "/api/devices/${enc(serial)}/swipe",
            JSONObject().put("x1", x1).put("y1", y1).put("x2", x2).put("y2", y2).put("dur", dur)
        )

    suspend fun key(serial: String, key: String) =
        post("/api/devices/${enc(serial)}/key", JSONObject().put("key", key))

    suspend fun screen(serial: String, maxWidth: Int): ScreenShot = withContext(Dispatchers.IO) {
        val c = open("/api/devices/${enc(serial)}/screen?max_w=$maxWidth", "GET", 25000)
        check(c)
        val bytes = c.inputStream.use { it.readBytes() }
        val w = c.getHeaderField("X-Device-Width")?.toIntOrNull() ?: 0
        val h = c.getHeaderField("X-Device-Height")?.toIntOrNull() ?: 0
        c.disconnect()
        val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            ?: throw ApiException(0, "Ảnh màn hình lỗi")
        ScreenShot(bmp, if (w > 0) w else bmp.width, if (h > 0) h else bmp.height)
    }

    // ---------- Hẹn giờ ----------
    suspend fun reminders(): List<RemoteReminder> {
        val arr = get("/api/reminders").optJSONArray("reminders") ?: JSONArray()
        return (0 until arr.length()).map {
            val r = arr.getJSONObject(it)
            RemoteReminder(
                r.optString("id"), r.optString("serial"), r.optString("name"), r.optString("msg"),
                (r.optDouble("fire_at") * 1000).toLong(),
            )
        }
    }

    suspend fun createReminder(id: String, serial: String, msg: String, fireAtMs: Long) = post(
        "/api/reminders",
        JSONObject().put("id", id).put("serial", serial).put("msg", msg).put("fire_at", fireAtMs / 1000.0)
    )

    suspend fun deleteReminder(id: String) = post("/api/reminders/${enc(id)}/delete")

    /** Long-poll: chờ tối đa waitSec giây để có thông báo mới. */
    suspend fun events(since: Long, waitSec: Int): Pair<List<Event>, Long> {
        val j = get("/api/events?since=$since&wait=$waitSec", readTimeoutMs = (waitSec + 15) * 1000)
        val arr = j.optJSONArray("events") ?: JSONArray()
        val list = (0 until arr.length()).map {
            val e = arr.getJSONObject(it)
            Event(
                e.optLong("id"), e.optString("kind"), e.optString("serial"), e.optString("title"),
                e.optString("message"), e.optString("rid"),
            )
        }
        return list to j.optLong("last_id", since)
    }
}

/** Lưu địa chỉ, token và cài đặt trên điện thoại. */
object Prefs {
    private fun sp(ctx: Context) = ctx.getSharedPreferences("toolclick", Context.MODE_PRIVATE)

    fun url(ctx: Context) = sp(ctx).getString("url", "").orEmpty()
    fun token(ctx: Context) = sp(ctx).getString("token", "").orEmpty()
    fun notify(ctx: Context) = sp(ctx).getBoolean("notify", false)
    fun lastEventId(ctx: Context) = sp(ctx).getLong("last_event", -1L)

    fun save(ctx: Context, url: String, token: String) =
        sp(ctx).edit().putString("url", url).putString("token", token).putLong("last_event", -1L).apply()

    fun setNotify(ctx: Context, on: Boolean) = sp(ctx).edit().putBoolean("notify", on).apply()
    fun setLastEventId(ctx: Context, id: Long) = sp(ctx).edit().putLong("last_event", id).apply()

    fun api(ctx: Context): Api? {
        val u = url(ctx)
        val t = token(ctx)
        return if (u.isNotBlank() && t.isNotBlank()) Api(u, t) else null
    }
}
