package com.toolclick.remote

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch

sealed class Route {
    data object Setup : Route()
    data object Devices : Route()
    data class Detail(val serial: String) : Route()
    data class Screen(val serial: String, val name: String) : Route()
    data class Reminders(val serial: String?) : Route()
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        NotifyService.createChannels(this)
        AlarmScheduler.rescheduleAll(this)   // "Buộc dừng" app làm mất báo thức -> đặt lại mỗi lần mở
        Prefs.api(this)?.let { api -> lifecycleScope.launch { ReminderSync.sync(this@MainActivity, api) } }
        if (Prefs.notify(this) && Prefs.api(this) != null) NotifyService.start(this)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) {
                RemoteApp()
            }
        }
    }
}

@Composable
fun RemoteApp() {
    val ctx = LocalContext.current
    var api by remember { mutableStateOf(Prefs.api(ctx)) }
    var route by remember { mutableStateOf<Route>(if (api == null) Route.Setup else Route.Devices) }

    BackHandler(enabled = route !is Route.Devices && !(route is Route.Setup && api == null)) {
        route = when (val r = route) {
            is Route.Screen -> Route.Detail(r.serial)
            is Route.Reminders -> if (r.serial != null) Route.Detail(r.serial) else Route.Devices
            else -> Route.Devices
        }
    }

    val current = api
    val r = route
    if (current == null || r is Route.Setup) {
        SetupScreen(
            canGoBack = current != null,
            onBack = { route = Route.Devices },
            onSaved = { api = it; route = Route.Devices },
        )
        return
    }
    when (r) {
        is Route.Devices -> DevicesScreen(
            api = current,
            onOpen = { route = Route.Detail(it) },
            onSettings = { route = Route.Setup },
            onReminders = { route = Route.Reminders(null) },
        )
        is Route.Detail -> DetailScreen(
            api = current,
            serial = r.serial,
            onBack = { route = Route.Devices },
            onScreen = { name -> route = Route.Screen(r.serial, name) },
            onReminder = { route = Route.Reminders(r.serial) },
        )
        is Route.Screen -> ScreenViewer(
            api = current,
            serial = r.serial,
            name = r.name,
            onBack = { route = Route.Detail(r.serial) },
        )
        is Route.Reminders -> RemindersScreen(
            api = current,
            presetSerial = r.serial,
            onBack = { route = if (r.serial != null) Route.Detail(r.serial) else Route.Devices },
        )
        is Route.Setup -> Unit
    }
}
