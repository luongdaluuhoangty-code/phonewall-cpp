package com.toolclick.remote

import android.Manifest
import android.content.Intent
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.IntentCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

private fun fmtTime(ms: Long): String {
    val now = Calendar.getInstance()
    val c = Calendar.getInstance().apply { timeInMillis = ms }
    val sameDay = now.get(Calendar.YEAR) == c.get(Calendar.YEAR) && now.get(Calendar.DAY_OF_YEAR) == c.get(Calendar.DAY_OF_YEAR)
    val f = if (sameDay) "HH:mm:ss" else "HH:mm dd/MM"
    return SimpleDateFormat(f, Locale.getDefault()).format(Date(ms))
}

private fun fmtLeft(ms: Long): String {
    if (ms <= 0) return "đến giờ"
    val s = ms / 1000
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return if (h > 0) "còn ${h}g ${m}p" else "còn ${m}p ${sec}s"
}

// ------------------------------------------------------------------ Danh sách hẹn giờ

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RemindersScreen(api: Api, presetSerial: String?, onBack: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var list by remember { mutableStateOf(ReminderStore.all(ctx)) }
    var devices by remember { mutableStateOf<List<Pair<String, String>>>(emptyList()) }
    var online by remember { mutableStateOf<Boolean?>(null) }
    var showAdd by remember { mutableStateOf(presetSerial != null) }
    var toast by remember { mutableStateOf<String?>(null) }

    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }

    fun reload() {
        list = ReminderStore.all(ctx).filter { !it.deleted && it.fireAt > System.currentTimeMillis() - 60_000 }
            .sortedBy { it.fireAt }
    }

    LaunchedEffect(Unit) {
        if (!Alerts.canNotify(ctx) && Build.VERSION.SDK_INT >= 33) permLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        try {
            devices = api.snapshot().devices.map { it.serial to it.name }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // offline: vẫn tạo hẹn trên điện thoại được
        }
        while (true) {
            online = ReminderSync.sync(ctx, api)
            repeat(15) {           // cập nhật đếm ngược mỗi giây, đồng bộ lại mỗi 15 giây
                now = System.currentTimeMillis(); reload(); delay(1000)
            }
        }
    }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Hẹn giờ") },
            navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Quay lại") } },
        )
    }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            if (!Alerts.canNotify(ctx)) {
                WarnCard("Chưa cho phép thông báo — tới giờ sẽ không kêu.", "Cho phép") {
                    if (Build.VERSION.SDK_INT >= 33) permLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                }
            }
            if (!AlarmScheduler.exactAllowed(ctx) && Build.VERSION.SDK_INT >= 31) {
                WarnCard("Chưa cho phép 'Báo thức & lời nhắc' — hẹn có thể trễ vài phút.", "Mở cài đặt") {
                    if (Build.VERSION.SDK_INT >= 31) ctx.startActivity(
                        Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:${ctx.packageName}"))
                    )
                }
            }
            Text(
                when (online) {
                    true -> "✓ Đã đồng bộ với toolclick"
                    false -> "⚠ Không kết nối được toolclick — hẹn vẫn báo trên điện thoại, sẽ đồng bộ khi kết nối lại"
                    null -> "Đang đồng bộ..."
                },
                fontSize = 12.sp,
                color = if (online == false) Color(0xFFEF6C00) else MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
            )
            Button(onClick = { showAdd = true }, modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp)) {
                Text("+ Thêm hẹn giờ")
            }
            if (toast != null) Text(toast!!, fontSize = 13.sp, modifier = Modifier.padding(12.dp, 4.dp))
            if (list.isEmpty()) {
                Text("Chưa có hẹn nào.", modifier = Modifier.padding(16.dp))
            }
            LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(list, key = { it.id }) { r ->
                    Card(Modifier.fillMaxWidth()) {
                        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text("⏰ ${fmtTime(r.fireAt)}  ·  ${fmtLeft(r.fireAt - now)}", fontWeight = FontWeight.Bold)
                                Text(r.name.ifBlank { "Chung" }, style = MaterialTheme.typography.bodySmall)
                                Text(r.msg, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                Text(
                                    if (r.synced) "✓ Đã lưu trên PC + điện thoại" else "⚠ Mới lưu trên điện thoại",
                                    fontSize = 11.sp,
                                    color = if (r.synced) Color(0xFF2E7D32) else Color(0xFFEF6C00)
                                )
                            }
                            TextButton(onClick = {
                                scope.launch { ReminderSync.delete(ctx, api, r.id); reload(); toast = "Đã xoá hẹn" }
                            }) { Text("Xoá") }
                        }
                    }
                }
            }
        }
    }

    if (showAdd) {
        AddReminderDialog(
            devices = devices,
            presetSerial = presetSerial,
            onDismiss = { showAdd = false },
            onConfirm = { serial, name, msg, fireAt ->
                showAdd = false
                scope.launch {
                    val ok = ReminderSync.create(ctx, api, serial, name, msg, fireAt)
                    reload()
                    toast = if (ok) "Đã hẹn ${fmtTime(fireAt)} — lưu trên PC + điện thoại"
                    else "Đã hẹn ${fmtTime(fireAt)} trên điện thoại (PC chưa kết nối, sẽ đồng bộ sau)"
                }
            },
        )
    }
}

@Composable
private fun WarnCard(text: String, action: String, onClick: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer),
        modifier = Modifier.fillMaxWidth().padding(12.dp, 6.dp)
    ) {
        Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(text, Modifier.weight(1f), fontSize = 13.sp)
            TextButton(onClick = onClick) { Text(action) }
        }
    }
}

// ------------------------------------------------------------------ Thêm hẹn

@Composable
fun AddReminderDialog(
    devices: List<Pair<String, String>>,
    presetSerial: String?,
    onDismiss: () -> Unit,
    onConfirm: (serial: String, name: String, msg: String, fireAt: Long) -> Unit,
) {
    var serial by remember { mutableStateOf(presetSerial ?: "") }
    var menu by remember { mutableStateOf(false) }
    var byTime by remember { mutableStateOf(false) }       // false = "sau X phút", true = "lúc HH:mm"
    var minutes by remember { mutableStateOf("30") }
    var clock by remember {
        mutableStateOf(SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(System.currentTimeMillis() + 3_600_000)))
    }
    var msg by remember { mutableStateOf("Cần thao tác tiếp theo") }

    val name = if (serial.isEmpty()) "Chung" else devices.firstOrNull { it.first == serial }?.second ?: serial.take(8)

    fun computeFireAt(): Long? {
        return if (!byTime) {
            val m = minutes.replace(",", ".").toDoubleOrNull() ?: return null
            if (m <= 0 || m > 31 * 24 * 60) null else System.currentTimeMillis() + (m * 60_000).toLong()
        } else {
            val parts = clock.trim().split(":", "h", ".").filter { it.isNotBlank() }
            val h = parts.getOrNull(0)?.toIntOrNull() ?: return null
            val mi = parts.getOrNull(1)?.toIntOrNull() ?: 0
            if (h !in 0..23 || mi !in 0..59) return null
            val c = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, h); set(Calendar.MINUTE, mi); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
            }
            if (c.timeInMillis <= System.currentTimeMillis()) c.add(Calendar.DAY_OF_YEAR, 1)   // giờ đã qua -> ngày mai
            c.timeInMillis
        }
    }
    val fireAt = computeFireAt()

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Thêm hẹn giờ") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Máy", fontWeight = FontWeight.SemiBold)
                OutlinedButton(onClick = { menu = true }, modifier = Modifier.fillMaxWidth()) {
                    Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Chung (không gắn máy)") }, onClick = { serial = ""; menu = false })
                    devices.forEach { (s, n) ->
                        DropdownMenuItem(text = { Text(n) }, onClick = { serial = s; menu = false })
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { byTime = false }) {
                    RadioButton(selected = !byTime, onClick = { byTime = false }); Text("Sau ... phút")
                }
                if (!byTime) {
                    OutlinedTextField(
                        minutes, { minutes = it }, label = { Text("Số phút") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.fillMaxWidth()
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        listOf("5", "15", "30", "60", "120").forEach { v ->
                            TextButton(onClick = { minutes = v }) { Text(v + "p", fontSize = 12.sp) }
                        }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { byTime = true }) {
                    RadioButton(selected = byTime, onClick = { byTime = true }); Text("Lúc (giờ:phút)")
                }
                if (byTime) {
                    OutlinedTextField(
                        clock, { clock = it }, label = { Text("Ví dụ 21:30") }, singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                }
                OutlinedTextField(msg, { msg = it }, label = { Text("Nội dung") }, modifier = Modifier.fillMaxWidth())
                Text(
                    if (fireAt != null) "Sẽ báo lúc ${fmtTime(fireAt)}" else "Thời gian chưa hợp lệ",
                    color = if (fireAt != null) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error
                )
            }
        },
        confirmButton = {
            TextButton(enabled = fireAt != null, onClick = {
                fireAt?.let { onConfirm(serial, name, msg.ifBlank { "Nhắc nhở" }, it) }
            }) { Text("Hẹn") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Hủy") } },
    )
}

// ------------------------------------------------------------------ Cài đặt âm thanh & rung

@Composable
fun SoundSettings() {
    val ctx = LocalContext.current
    var mode by remember { mutableStateOf(Alerts.mode(ctx)) }
    var customName by remember { mutableStateOf(Alerts.customName(ctx)) }
    var vibrate by remember { mutableStateOf(Alerts.vibrate(ctx)) }
    var insistent by remember { mutableStateOf(Alerts.insistent(ctx)) }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
        val data = res.data ?: return@rememberLauncherForActivityResult
        val uri = IntentCompat.getParcelableExtra(data, RingtoneManager.EXTRA_RINGTONE_PICKED_URI, Uri::class.java)
            ?: return@rememberLauncherForActivityResult
        val title = runCatching { RingtoneManager.getRingtone(ctx, uri)?.getTitle(ctx) }.getOrNull()
        Alerts.setCustom(ctx, uri, title)
        mode = Alerts.MODE_CUSTOM; customName = Alerts.customName(ctx)
        Alerts.ensureChannel(ctx)
    }

    fun pick(m: String) {
        if (m == Alerts.MODE_CUSTOM) {
            val i = Intent(RingtoneManager.ACTION_RINGTONE_PICKER)
                .putExtra(RingtoneManager.EXTRA_RINGTONE_TYPE, RingtoneManager.TYPE_ALL)
                .putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_SILENT, false)
                .putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, false)
                .putExtra(RingtoneManager.EXTRA_RINGTONE_TITLE, "Chọn nhạc cho hẹn giờ")
            Alerts.customUri(ctx).takeIf { it.isNotBlank() }?.let {
                i.putExtra(RingtoneManager.EXTRA_RINGTONE_EXISTING_URI, Uri.parse(it))
            }
            picker.launch(i)
        } else {
            Alerts.setMode(ctx, m); mode = m; Alerts.ensureChannel(ctx)
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text("Âm thanh & rung (hẹn giờ + cảnh báo)", fontWeight = FontWeight.SemiBold)
        listOf(
            Alerts.MODE_ALARM to "Chuông báo thức (kêu cả khi để rung/im lặng)",
            Alerts.MODE_DEFAULT to "Âm báo mặc định",
            Alerts.MODE_CUSTOM to ("Nhạc tự chọn" + if (customName.isNotBlank()) ": $customName" else "…"),
            Alerts.MODE_NONE to "Không kêu",
        ).forEach { (m, label) ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().clickable { pick(m) }) {
                RadioButton(selected = mode == m, onClick = { pick(m) })
                Text(label, fontSize = 14.sp)
            }
        }
        HorizontalDivider()
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Rung", modifier = Modifier.weight(1f))
            Switch(checked = vibrate, onCheckedChange = { vibrate = it; Alerts.setVibrate(ctx, it); Alerts.ensureChannel(ctx) })
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Kêu lặp lại tới khi mở thông báo")
                Text("Hợp khi để điện thoại xa", style = MaterialTheme.typography.bodySmall)
            }
            Switch(checked = insistent, onCheckedChange = { insistent = it; Alerts.setInsistent(ctx, it) })
        }
        OutlinedButton(onClick = { Alerts.test(ctx) }) { Text("🔔 Thử thông báo") }
    }
}
