package com.toolclick.remote

import android.Manifest
import android.os.Build
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

// ------------------------------------------------------------------ helpers

private fun statusColor(status: String): Color = when (status) {
    "Running" -> Color(0xFF2E7D32)
    "Stopping..." -> Color(0xFFEF6C00)
    "Disconnected", "Unauth" -> Color(0xFFC62828)
    else -> Color(0xFF757575)
}

private fun statusText(status: String): String = when (status) {
    "Running" -> "Đang chạy"
    "Stopping..." -> "Đang dừng"
    "Disconnected" -> "Mất kết nối"
    "Unauth" -> "Chưa cho phép"
    else -> "Rảnh"
}

private fun errText(e: Throwable): String = when {
    e is ApiException && e.code == 401 -> "Sai token. Vào Cài đặt để nhập lại."
    e is ApiException -> e.message ?: "Lỗi"
    else -> "Không kết nối được tới toolclick (${e.javaClass.simpleName}). Kiểm tra PC, Tailscale và địa chỉ."
}

@Composable
private fun StatusBadge(status: String) {
    Surface(color = statusColor(status), shape = RoundedCornerShape(50)) {
        Text(
            statusText(status), color = Color.White, fontSize = 12.sp,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
        )
    }
}

@Composable
private fun ErrorBar(msg: String?) {
    if (msg != null) {
        Text(
            msg, color = MaterialTheme.colorScheme.onErrorContainer,
            modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.errorContainer).padding(10.dp)
        )
    }
}

@Composable
private fun ScriptPickerDialog(
    title: String,
    scripts: List<String>,
    onPick: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            if (scripts.isEmpty()) Text("Không có script. Chọn 'Thư mục script' trên toolclick.")
            else LazyColumn(Modifier.height(360.dp)) {
                items(scripts) { s ->
                    Text(
                        s, modifier = Modifier.fillMaxWidth().clickable { onPick(s) }.padding(vertical = 12.dp)
                    )
                    HorizontalDivider()
                }
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onDismiss) { Text("Hủy") } },
    )
}

// ------------------------------------------------------------------ Setup

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SetupScreen(canGoBack: Boolean, onBack: () -> Unit, onSaved: (Api) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf(Prefs.url(ctx)) }
    var token by remember { mutableStateOf(Prefs.token(ctx)) }
    var showToken by remember { mutableStateOf(false) }
    var notify by remember { mutableStateOf(Prefs.notify(ctx)) }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }

    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (!granted) msg = "Chưa cho phép thông báo — app vẫn chạy nhưng không báo được."
    }

    fun applyNotify(on: Boolean) {
        Prefs.setNotify(ctx, on)
        if (on) {
            if (Build.VERSION.SDK_INT >= 33) permLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            if (Prefs.api(ctx) != null) NotifyService.start(ctx)
        } else NotifyService.stop(ctx)
    }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Kết nối toolclick") },
            navigationIcon = {
                if (canGoBack) IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, "Quay lại")
                }
            },
        )
    }) { pad ->
        Column(
            Modifier.padding(pad).padding(16.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                "Trên toolclick bấm 📱 Remote → bật → 'Copy mã kết nối', rồi dán vào ô Địa chỉ " +
                    "(app tự tách địa chỉ và token).",
                style = MaterialTheme.typography.bodyMedium
            )
            OutlinedTextField(
                value = url,
                onValueChange = { v ->
                    if ("|" in v) {
                        url = v.substringBefore("|").trim(); token = v.substringAfter("|").trim()
                    } else url = v
                },
                label = { Text("Địa chỉ (vd http://100.101.102.103:8766)") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = token,
                onValueChange = { token = it.trim() },
                label = { Text("Token") },
                singleLine = true,
                visualTransformation = if (showToken) VisualTransformation.None else PasswordVisualTransformation(),
                trailingIcon = {
                    TextButton(onClick = { showToken = !showToken }) { Text(if (showToken) "Ẩn" else "Hiện") }
                },
                modifier = Modifier.fillMaxWidth(),
            )
            Button(
                enabled = !busy && url.isNotBlank() && token.isNotBlank(),
                onClick = {
                    busy = true; msg = null
                    var u = url.trim()
                    if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://$u"
                    val candidate = Api(u, token)
                    scope.launch {
                        try {
                            candidate.ping()
                            Prefs.save(ctx, u, token)
                            if (Prefs.notify(ctx)) NotifyService.start(ctx)
                            onSaved(candidate)
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            msg = errText(e)
                        } finally {
                            busy = false
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Color.White)
                else Text("Kiểm tra & Lưu")
            }
            ErrorBar(msg)
            HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Nhận thông báo", fontWeight = FontWeight.SemiBold)
                    Text(
                        "Mất kết nối, idle, hẹn giờ, tin từ máy phụ. Chạy nền (có biểu tượng thường trực).",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
                Switch(checked = notify, onCheckedChange = { notify = it; applyNotify(it) })
            }
            HorizontalDivider()
            SoundSettings()
            HorizontalDivider()
            Text("Dùng từ xa qua Internet", fontWeight = FontWeight.SemiBold)
            Text(
                "Cài Tailscale trên PC và điện thoại, đăng nhập cùng 1 tài khoản. Dùng địa chỉ 100.x.x.x " +
                    "mà toolclick hiển thị. Không mở cổng trên router.",
                style = MaterialTheme.typography.bodySmall
            )
        }
    }
}

// ------------------------------------------------------------------ Devices list

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DevicesScreen(api: Api, onOpen: (String) -> Unit, onSettings: () -> Unit, onReminders: () -> Unit) {
    val scope = rememberCoroutineScope()
    var snap by remember { mutableStateOf<Snapshot?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var filter by remember { mutableStateOf("") }
    var scripts by remember { mutableStateOf<List<String>?>(null) }
    var confirmStop by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    var toast by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(reload) {
        while (true) {
            try {
                snap = api.snapshot(); err = null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                err = errText(e)
            }
            delay(3000)
        }
    }

    fun act(label: String, block: suspend () -> Unit) {
        scope.launch {
            try {
                block(); toast = "$label: OK"; delay(500); reload++
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                toast = "$label: ${errText(e)}"
            }
        }
    }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Toolclick (${snap?.summary?.total ?: 0} máy)") },
            actions = {
                IconButton(onClick = onReminders) { Icon(Icons.Default.Notifications, "Hẹn giờ") }
                IconButton(onClick = { reload++ }) { Icon(Icons.Default.Refresh, "Làm mới") }
                IconButton(onClick = onSettings) { Icon(Icons.Default.Settings, "Cài đặt") }
            },
        )
    }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            ErrorBar(err)
            val s = snap?.summary
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text("Online: ${s?.total ?: "-"}")
                Text("Đang chạy: ${s?.running ?: "-"}", color = statusColor("Running"))
                if ((s?.unauthorized ?: 0) > 0) Text("Chưa cho phép: ${s?.unauthorized}", color = statusColor("Unauth"))
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { scope.launch { scripts = runCatching { api.scripts() }.getOrElse { emptyList() } } },
                    modifier = Modifier.weight(1f)
                ) { Text("▶ Chạy tất cả") }
                Button(
                    onClick = { confirmStop = true },
                    colors = ButtonDefaults.buttonColors(containerColor = statusColor("Disconnected")),
                    modifier = Modifier.weight(1f)
                ) { Text("■ Dừng tất cả") }
            }
            if (toast != null) Text(toast!!, Modifier.padding(horizontal = 12.dp, vertical = 4.dp), fontSize = 13.sp)
            OutlinedTextField(
                value = filter, onValueChange = { filter = it },
                label = { Text("Lọc theo tên / server / ghi chú") }, singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
            )
            val list = snap?.devices.orEmpty().filter { d ->
                filter.isBlank() || listOf(d.name, d.server, d.note, d.model, d.serial)
                    .any { it.contains(filter, ignoreCase = true) }
            }
            if (snap == null && err == null) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            }
            LazyColumn(
                contentPadding = PaddingValues(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(list, key = { it.serial }) { d -> DeviceCard(d) { onOpen(d.serial) } }
            }
        }
    }

    scripts?.let { list ->
        ScriptPickerDialog(
            title = "Chạy script nào trên tất cả máy?",
            scripts = list,
            onPick = { name -> scripts = null; act("Chạy tất cả") { api.startAll(name) } },
            onDismiss = { scripts = null },
        )
    }
    if (confirmStop) {
        AlertDialog(
            onDismissRequest = { confirmStop = false },
            title = { Text("Dừng tất cả máy?") },
            confirmButton = {
                TextButton(onClick = { confirmStop = false; act("Dừng tất cả") { api.stopAll() } }) { Text("Dừng") }
            },
            dismissButton = { TextButton(onClick = { confirmStop = false }) { Text("Hủy") } },
        )
    }
}

@Composable
private fun DeviceCard(d: Device, onClick: () -> Unit) {
    Card(Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    (if (d.master) "★ " else "") + d.name,
                    fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f),
                    maxLines = 1, overflow = TextOverflow.Ellipsis
                )
                StatusBadge(d.status)
            }
            Text(
                listOf(d.model, d.serial.take(12)).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall
            )
            val meta = listOfNotNull(
                d.script.ifBlank { null }?.let { "Script: $it" + if (d.loop) " (loop)" else "" },
                d.server.ifBlank { null }?.let { "Server: $it" },
                d.level.ifBlank { null }?.let { "Cấp: $it" },
            )
            if (meta.isNotEmpty()) Text(meta.joinToString("  ·  "), style = MaterialTheme.typography.bodySmall)
            if (d.notify.isNotBlank()) Text(d.notify, color = Color(0xFFEF6C00), fontSize = 12.sp)
            d.log.lastOrNull()?.let {
                Text(it, fontFamily = FontFamily.Monospace, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

// ------------------------------------------------------------------ Device detail

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DetailScreen(
    api: Api,
    serial: String,
    onBack: () -> Unit,
    onScreen: (String) -> Unit,
    onReminder: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var dev by remember { mutableStateOf<Device?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var toast by remember { mutableStateOf<String?>(null) }
    var scripts by remember { mutableStateOf<List<String>?>(null) }
    var reload by remember { mutableIntStateOf(0) }

    // Ô ghi chú: chỉ nạp từ PC 1 lần để không ghi đè khi đang gõ
    var loaded by remember { mutableStateOf(false) }
    var server by remember { mutableStateOf("") }
    var level by remember { mutableStateOf("") }
    var gmail by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }

    LaunchedEffect(serial, reload) {
        while (true) {
            try {
                val d = api.snapshot().devices.firstOrNull { it.serial == serial }
                if (d == null) err = "Máy không còn trong danh sách toolclick" else {
                    dev = d; err = null
                    if (!loaded) {
                        server = d.server; level = d.level; gmail = d.gmail; note = d.note; loaded = true
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                err = errText(e)
            }
            delay(2000)
        }
    }

    fun act(label: String, block: suspend () -> Unit) {
        scope.launch {
            try {
                block(); toast = "$label: OK"; delay(400); reload++
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                toast = "$label: ${errText(e)}"
            }
        }
    }

    val d = dev
    Scaffold(topBar = {
        TopAppBar(
            title = { Text(d?.name ?: serial.take(12), maxLines = 1, overflow = TextOverflow.Ellipsis) },
            navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Quay lại") } },
        )
    }) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            ErrorBar(err)
            if (d == null) {
                if (err == null) CircularProgressIndicator()
                return@Column
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(listOf(d.model, d.serial, d.ip).filter { it.isNotBlank() }.joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall)
                }
                StatusBadge(d.status)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { act("Start") { api.start(serial) } }, modifier = Modifier.weight(1f)) { Text("▶ Start") }
                Button(
                    onClick = { act("Stop") { api.stop(serial) } },
                    colors = ButtonDefaults.buttonColors(containerColor = statusColor("Disconnected")),
                    modifier = Modifier.weight(1f)
                ) { Text("■ Stop") }
            }
            OutlinedButton(onClick = { onScreen(d.name) }, modifier = Modifier.fillMaxWidth()) {
                Text("🖥 Xem màn hình & điều khiển")
            }
            OutlinedButton(onClick = onReminder, modifier = Modifier.fillMaxWidth()) {
                Text("⏰ Hẹn giờ cho máy này")
            }
            if (toast != null) Text(toast!!, fontSize = 13.sp)

            HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Script", fontWeight = FontWeight.SemiBold)
                    Text(d.script.ifBlank { "(chưa chọn)" })
                }
                OutlinedButton(onClick = {
                    scope.launch { scripts = runCatching { api.scripts() }.getOrElse { emptyList() } }
                }) { Text("Đổi") }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Lặp lại (Loop)", modifier = Modifier.weight(1f))
                Switch(checked = d.loop, onCheckedChange = { on ->
                    dev = d.copy(loop = on)
                    act("Loop") { api.setConfig(serial, JSONObject().put("loop", on)) }
                })
            }

            HorizontalDivider()
            Text("Ghi chú (đồng bộ với toolclick)", fontWeight = FontWeight.SemiBold)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(server, { server = it }, label = { Text("Server") }, singleLine = true, modifier = Modifier.weight(1f))
                OutlinedTextField(level, { level = it }, label = { Text("Cấp") }, singleLine = true, modifier = Modifier.width(110.dp))
            }
            OutlinedTextField(gmail, { gmail = it }, label = { Text("Gmail") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
            OutlinedTextField(note, { note = it }, label = { Text("Note") }, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = {
                    act("Lưu ghi chú") {
                        api.setConfig(
                            serial,
                            JSONObject().put("server", server).put("level", level).put("gmail", gmail).put("note", note)
                        )
                    }
                }) { Text("Lưu ghi chú") }
                TextButton(onClick = {
                    server = d.server; level = d.level; gmail = d.gmail; note = d.note
                }) { Text("Lấy lại từ PC") }
            }

            HorizontalDivider()
            Text("Log", fontWeight = FontWeight.SemiBold)
            Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(8.dp)) {
                Column(Modifier.fillMaxWidth().padding(8.dp)) {
                    if (d.log.isEmpty()) Text("(chưa có)", fontSize = 12.sp)
                    d.log.takeLast(40).reversed().forEach {
                        Text(it, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }

    scripts?.let { list ->
        ScriptPickerDialog(
            title = "Chọn script cho máy này",
            scripts = list,
            onPick = { name ->
                scripts = null
                dev = dev?.copy(script = name)
                act("Đổi script") { api.setConfig(serial, JSONObject().put("script", name)) }
            },
            onDismiss = { scripts = null },
        )
    }
}

// ------------------------------------------------------------------ Screen viewer

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScreenViewer(api: Api, serial: String, name: String, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var shot by remember { mutableStateOf<ScreenShot?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var auto by remember { mutableStateOf(true) }
    var kick by remember { mutableIntStateOf(0) }
    var boxSize by remember { mutableStateOf(IntSize.Zero) }
    var lastAction by remember { mutableStateOf("") }

    LaunchedEffect(serial, auto, kick) {
        while (true) {
            try {
                shot = api.screen(serial, 720); err = null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                err = errText(e)
            }
            if (!auto) break
            delay(1200)
        }
    }

    /** Đổi tọa độ trên ảnh (đang hiển thị kiểu Fit) sang tọa độ thật của máy. */
    fun toDevice(p: Offset): Pair<Int, Int>? {
        val s = shot ?: return null
        val bw = s.bitmap.width.toFloat()
        val bh = s.bitmap.height.toFloat()
        if (boxSize.width == 0 || boxSize.height == 0) return null
        val scale = minOf(boxSize.width / bw, boxSize.height / bh)
        val dw = bw * scale
        val dh = bh * scale
        val ox = (boxSize.width - dw) / 2f
        val oy = (boxSize.height - dh) / 2f
        val rx = (p.x - ox) / dw
        val ry = (p.y - oy) / dh
        if (rx !in 0f..1f || ry !in 0f..1f) return null
        return (rx * s.deviceWidth).toInt() to (ry * s.deviceHeight).toInt()
    }

    fun send(label: String, block: suspend () -> Unit) {
        scope.launch {
            try {
                block(); lastAction = label
                delay(350); kick++          // chụp lại ngay sau thao tác
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                lastAction = "$label: ${errText(e)}"
            }
        }
    }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
            navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Quay lại") } },
            actions = {
                Text("Tự cập nhật", fontSize = 12.sp)
                Switch(checked = auto, onCheckedChange = { auto = it }, modifier = Modifier.padding(horizontal = 6.dp))
                IconButton(onClick = { kick++ }) { Icon(Icons.Default.Refresh, "Chụp lại") }
            },
        )
    }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            ErrorBar(err)
            Box(
                Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .background(Color.Black)
                    .onSizeChanged { boxSize = it }
                    .pointerInput(serial) {
                        detectTapGestures(onTap = { p ->
                            toDevice(p)?.let { (x, y) -> send("Chạm $x,$y") { api.tap(serial, x, y) } }
                        })
                    }
                    .pointerInput(serial) {
                        var start = Offset.Zero
                        var cur = Offset.Zero
                        var t0 = 0L
                        detectDragGestures(
                            onDragStart = { start = it; cur = it; t0 = SystemClock.uptimeMillis() },
                            onDragEnd = {
                                val a = toDevice(start)
                                val b = toDevice(cur)
                                if (a != null && b != null) {
                                    val dur = (SystemClock.uptimeMillis() - t0).toInt().coerceIn(100, 2000)
                                    send("Vuốt") { api.swipe(serial, a.first, a.second, b.first, b.second, dur) }
                                }
                            },
                            onDrag = { change, amount -> change.consume(); cur += amount },
                        )
                    },
                contentAlignment = Alignment.Center,
            ) {
                val s = shot
                if (s != null) {
                    Image(
                        bitmap = s.bitmap.asImageBitmap(),
                        contentDescription = "Màn hình $name",
                        contentScale = ContentScale.Fit,
                        modifier = Modifier.fillMaxSize(),
                    )
                } else if (err == null) CircularProgressIndicator()
            }
            if (lastAction.isNotBlank()) Text(lastAction, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 12.dp))
            Row(
                Modifier.fillMaxWidth().padding(8.dp),
                horizontalArrangement = Arrangement.SpaceEvenly
            ) {
                OutlinedButton(onClick = { send("Back") { api.key(serial, "BACK") } }) { Text("◀ Back") }
                OutlinedButton(onClick = { send("Home") { api.key(serial, "HOME") } }) { Text("● Home") }
                OutlinedButton(onClick = { send("Đa nhiệm") { api.key(serial, "RECENT") } }) { Text("▢ Đa nhiệm") }
            }
        }
    }
}
