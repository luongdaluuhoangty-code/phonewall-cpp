#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import traceback

def _show_error(msg):
    """Hiện lỗi và giữ cửa sổ."""
    print("=" * 50)
    print("LOI:")
    print(msg)
    print("=" * 50)
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Loi ToolClick", msg[:1500])
        root.destroy()
    except:
        pass
    input("Nhan Enter de dong...")
    sys.exit(1)

try:
    import os, time, random, math, csv, subprocess, shlex, threading, re, json, socket, select, base64, queue, collections, secrets
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
    from pathlib import Path
except Exception as e:
    _show_error(f"Loi import: {e}\n\n{traceback.format_exc()}")

"""
ADB Multi-Device GUI - OPTIMIZED VERSION (v2)
==========================================
New in v2:
- OCR text finding & tapping (EasyOCR preferred, pytesseract fallback)
- Human-like curved swipes (Bezier + motionevent, multi-point fallback)
- SWIPE_CURVE, SWIPE_DIR_CURVE, FIND_TEXT, FIND_TAP_TEXT, FIND_TEXT_WAIT

Previous improvements:
- Fast template matching (OpenCV preferred)
- FIND_WAIT, LONG_PRESS, SCROLL_DIR
- Retry logic, scheduler, config persistence, status indicators

Use only on apps you own/manage. Do not violate third-party ToS.

v2.4: Hẹn giờ được lưu (tắt/mở lại vẫn còn, lỡ dưới 6 giờ thì gửi bù); API /api/reminders cho app.

v2.3: Tối ưu 100 máy: chụp màn hình giới hạn đồng thời, dò ảnh 1/2 độ phân giải + cache,
      lệnh REGION, shell giữ sẵn cho lệnh input, log gom theo lô, start nhóm 10 máy.

v2.2: Remote API cho app Android (nút 📱 Remote): danh sách máy, start/stop, script, ghi chú,
      xem màn hình + chạm, thông báo. Có token + khóa IP khi thử sai.

v2.1 (sửa lỗi):
- Mọi lệnh ADB tới 1 máy đi qua adb_prefix(serial): đúng port, đúng adb.exe (ADB path > platform-tools > PATH)
- Sửa crash: get_global_script, _AUTO_SCALE, scale_coord, adb_tap(scale=), socket/select,
  _numpy_match, rotate_template, connect_wifi_auto/device, set_dns/clear_dns, test_proxy,
  set_proxy, scan_wifi, start_ws_server, _push_name_to_device, NEXT_SCRIPT (self), _run_queue
- Nút ▶ chạy qua DeviceWorker (đủ lệnh, theo Loop từng máy) thay vì chỉ TAP/SLEEP/SWIPE
- Xóa hàm trùng / code chết; hủy hẹn giờ thật sự dừng gửi; không mất Server/Cấp/Gmail khi lưu
- Token/mật khẩu trong config được mã hóa bằng Windows DPAPI

Requires: pip install pillow numpy
Recommended: pip install opencv-python
OCR (optional): pip install easyocr   OR   pip install pytesseract + install Tesseract
"""

_NOWIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# Optional deps
try:
    from PIL import Image
    import numpy as np
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

try:
    import cv2
    OPENCV_AVAILABLE = True
except Exception:
    OPENCV_AVAILABLE = False

def offer_pip_install(app, pkgs, why, on_done):
    """Thiếu thư viện → hỏi rồi tự cài bằng pip của chính Python đang chạy tool (không cần mở CMD)."""
    if getattr(sys, "frozen", False):
        messagebox.showwarning("Thiếu thư viện", why + "\n\nCần cài: " + " ".join(pkgs))
        return
    if not messagebox.askyesno("Thiếu thư viện",
                               why + "\n\nCài ngay bây giờ? (cần mạng, khoảng 1-2 phút)\n\n"
                               + sys.executable + " -m pip install " + " ".join(pkgs)):
        return
    win = tk.Toplevel(app)
    win.title("Đang cài thư viện")
    win.geometry("+200+200")
    lab = ttk.Label(win, text="Đang cài " + ", ".join(pkgs) + " ...\nĐừng tắt tool.", padding=16)
    lab.pack()

    def work():
        cmd = [sys.executable, "-m", "pip", "install", "--upgrade"] + list(pkgs)
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=900,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ok, out = p.returncode == 0, (p.stdout or "") + (p.stderr or "")
        except Exception as e:
            ok, out = False, str(e)

        def done():
            try:
                win.destroy()
            except Exception:
                pass
            good = False
            if ok:
                try:
                    good = bool(on_done())
                except Exception as e:
                    out2 = str(e)
                    messagebox.showerror("Cài xong nhưng chưa dùng được", out2[:600] + "\n\nHãy tắt tool và mở lại.")
                    return
            if good:
                messagebox.showinfo("Xong", "Đã cài " + ", ".join(pkgs) + ". Dùng được luôn, không cần mở lại.")
            elif ok:
                messagebox.showinfo("Xong", "Đã cài xong. Hãy tắt tool và mở lại.")
            else:
                messagebox.showerror("Cài lỗi", out[-900:] + "\n\nThử mở CMD và chạy:\n" + " ".join(cmd))
        app.after(0, done)
    threading.Thread(target=work, daemon=True).start()


def _reload_image_libs():
    global PIL_AVAILABLE, OPENCV_AVAILABLE, Image, np, cv2
    import importlib
    importlib.invalidate_caches()
    from PIL import Image
    import numpy as np
    PIL_AVAILABLE = True
    import cv2
    OPENCV_AVAILABLE = True
    return True


# Optional OCR (EasyOCR preferred, pytesseract fallback)
try:
    import easyocr
    EASYOCR_AVAILABLE = True
    _OCR_READER = None  # lazy init
except Exception:
    EASYOCR_AVAILABLE = False

try:
    import pytesseract
    PYTESSERACT_AVAILABLE = True
except Exception:
    PYTESSERACT_AVAILABLE = False

OCR_AVAILABLE = EASYOCR_AVAILABLE or PYTESSERACT_AVAILABLE

# Kết nối nhanh qua scrcpy (scrcpy_link.py cạnh file này): chạm ~10ms, màn hình trực tiếp
try:
    import scrcpy_link as _SL
except Exception:
    _SL = None

ADB = "adb"
ADB_PORT = 5037  # cổng adb server chuẩn (trước là 5039: tự bật thêm server → tranh máy, máy rớt hàng loạt)

def get_adb_cmd():
    """Lệnh ADB dạng chuỗi (chỉ dùng để hiển thị/log). Lệnh thật dùng adb_prefix()."""
    exe = get_adb_exe()
    exe_q = f'"{exe}"' if " " in exe else exe
    return f"{exe_q} -P {ADB_PORT}"

def adb_server_prefix(port=None):
    """[adb, -P, port] cho lệnh cấp server (connect, devices, ...)."""
    return [get_adb_exe(), "-P", str(port or ADB_PORT)]

def adb_prefix(serial):
    """[adb, -P, port_của_máy, -s, serial] - dùng cho MỌI lệnh gửi tới 1 máy."""
    return [get_adb_exe(), "-P", str(get_device_port(serial)), "-s", serial]

def start_adb_server():
    """Không start server để tránh xung đột PhoneWall/Coord."""
    return True

# -------------------- Wireless ADB --------------------
WIFI_DEVICES = []

def check_network_latency(host="8.8.8.8", count=3):
    """Kiểm tra độ trễ mạng (ping)."""
    try:
        if os.name == "nt":
            cmd = f"ping -n {count} {host}"
        else:
            cmd = f"ping -c {count} {host}"
        r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        output = r.stdout or ""
        latencies = []
        for line in output.splitlines():
            if "time=" in line.lower() or "time<" in line.lower():
                m = re.search(r"time[=<](\d+)", line, re.IGNORECASE)
                if m:
                    latencies.append(int(m.group(1)))
        if latencies:
            avg = sum(latencies) / len(latencies)
            return {"host": host, "avg_ms": round(avg, 1), "min_ms": min(latencies), "max_ms": max(latencies)}
        return {"host": host, "error": "Không parse được"}
    except Exception as e:
        return {"host": host, "error": str(e)}

def scan_wifi_networks():
    """Quét danh sách WiFi từ PC."""
    networks = []
    try:
        r = subprocess.run(
            ["netsh", "wlan", "show", "networks", "mode=bssid"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        current = {}
        for line in (r.stdout or "").splitlines():
            line = line.strip()
            if line.startswith("SSID") and ":" in line:
                if current.get("ssid"):
                    networks.append(current)
                ssid = line.split(":", 1)[1].strip()
                current = {"ssid": ssid, "signal": "", "auth": ""}
            elif "Signal" in line and ":" in line:
                current["signal"] = line.split(":", 1)[1].strip()
            elif "Authentication" in line and ":" in line:
                current["auth"] = line.split(":", 1)[1].strip()
        if current.get("ssid"):
            networks.append(current)
    except Exception:
        pass
    # Loại bỏ trùng
    seen = set()
    unique = []
    for n in networks:
        if n["ssid"] and n["ssid"] not in seen:
            seen.add(n["ssid"])
            unique.append(n)
    return unique

def connect_wifi_auto(serial, ssid, password, log_fn=None):
    """Tự động kết nối WiFi trên thiết bị (Android 10+: cmd wifi)."""
    try:
        subprocess.run(adb_prefix(serial) + ["shell", "svc", "wifi", "enable"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
        time.sleep(2)
        sec = ["wpa2", password] if password else ["open"]
        r = subprocess.run(adb_prefix(serial) + ["shell", "cmd", "wifi", "connect-network", ssid] + sec,
                           timeout=15, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=_NOWIN)
        out = ((r.stdout or "") + (r.stderr or "")).lower()
        ok = r.returncode == 0 and "fail" not in out and "error" not in out
        if log_fn:
            log_fn(serial, f"WiFi: {'Đã kết nối' if ok else 'Lỗi kết nối'} {ssid}")
        return ok
    except Exception as e:
        if log_fn:
            log_fn(serial, f"WiFi lỗi: {e}")
        return False

def connect_wifi_all(ssid, password, log_fn=None):
    """Kết nối WiFi cho tất cả thiết bị."""
    devs = list_devices_cached()
    ok = 0
    for s in devs:
        if connect_wifi_auto(s, ssid, password, log_fn):
            ok += 1
        time.sleep(0.5)
    return ok, len(devs)

def connect_wifi_device(ip_port, log_fn=None):
    """Kết nối thiết bị qua Wireless ADB."""
    if ":" not in ip_port:
        ip_port = f"{ip_port}:5555"
    try:
        r = subprocess.run(adb_server_prefix() + ["connect", ip_port], timeout=10,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=_NOWIN)
        out = (r.stdout or "") + (r.stderr or "")
        if "connected" in out.lower() and "cannot" not in out.lower():
            if ip_port not in WIFI_DEVICES:
                WIFI_DEVICES.append(ip_port)
            if log_fn:
                log_fn("WIFI", f"Đã kết nối: {ip_port}")
            return True
        if log_fn:
            log_fn("WIFI", f"Lỗi: {out.strip()}")
        return False
    except Exception as e:
        if log_fn:
            log_fn("WIFI", f"Lỗi: {e}")
        return False

def list_wifi_devices():
    return WIFI_DEVICES.copy()

# -------------------- Telegram notify --------------------
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_CHAT_ID = ""

def set_telegram(token, chat_id):
    global TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
    TELEGRAM_BOT_TOKEN = (token or "").strip()
    TELEGRAM_CHAT_ID = (chat_id or "").strip()

def send_telegram(text):
    """Gửi tin nhắn Telegram. Trả về True nếu thành công."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    try:
        import urllib.request
        import urllib.parse
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text[:4000],
        }).encode()
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[TG ERROR] {e}")
        return False

def local_notify(title, message):
    """Thông báo ngay trên PC: tiếng beep + Windows toast. Không cần Telegram."""
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    except Exception:
        pass
    try:
        safe_title = title.replace('"', "'")
        safe_msg = message[:100].replace('"', "'")
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Toolclick'); "
            "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            f"$xml.GetElementsByTagName('text')[0].AppendChild($xml.CreateTextNode('{safe_title}')) | Out-Null; "
            f"$xml.GetElementsByTagName('text')[1].AppendChild($xml.CreateTextNode('{safe_msg}')) | Out-Null; "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
            "$t.Show($toast)"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    except Exception:
        pass

# -------------------- Gmail --------------------
GMAIL_USER = ""
GMAIL_APP_PASSWORD = ""
GMAIL_TO = ""

def set_gmail(user, app_password, to_addr):
    global GMAIL_USER, GMAIL_APP_PASSWORD, GMAIL_TO
    GMAIL_USER = (user or "").strip()
    GMAIL_APP_PASSWORD = (app_password or "").strip()
    GMAIL_TO = (to_addr or "").strip()

def send_gmail(subject, body):
    """Gửi email qua Gmail SMTP. Cần App Password (không phải mật khẩu thường)."""
    if not GMAIL_USER or not GMAIL_APP_PASSWORD or not GMAIL_TO:
        return False
    try:
        import smtplib
        from email.mime.text import MIMEText
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = GMAIL_USER
        msg["To"] = GMAIL_TO
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [GMAIL_TO], msg.as_string())
        return True
    except Exception as e:
        print(f"[GMAIL ERROR] {e}")
        return False

# -------------------- ntfy (push về điện thoại) --------------------
NTFY_TOPIC = ""
NTFY_TOKEN = ""

def set_ntfy(topic, token=""):
    global NTFY_TOPIC, NTFY_TOKEN
    NTFY_TOPIC = (topic or "").strip()
    NTFY_TOKEN = (token or "").strip()

def send_ntfy(title, message):
    """Gửi push notification về điện thoại qua ntfy.sh. Hỗ trợ token xác thực."""
    if not NTFY_TOPIC:
        return False
    try:
        import urllib.request
        url = f"https://ntfy.sh/{NTFY_TOPIC}"
        data = message.encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Title", title[:100])
        req.add_header("Priority", "high")
        req.add_header("Tags", "alarm_clock")
        if NTFY_TOKEN:
            req.add_header("Authorization", f"Bearer {NTFY_TOKEN}")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[NTFY ERROR] {e}")
        return False

# Giữ tham chiếu các timer để không bị kill
_NOTIFY_TIMERS = []
_MASTER_NOTIFY_CB = None
_APP_REF = None         # cửa sổ toolclick: hẹn giờ từ script (NOTIFY_AFTER) cũng hiện thông báo trên toolclick

def set_master_notify_cb(cb):
    global _MASTER_NOTIFY_CB
    _MASTER_NOTIFY_CB = cb

# ==================== Hẹn giờ (lưu vào config, còn nguyên khi tắt/mở toolclick) ====================
_REMINDERS = {}             # id -> {"id","serial","msg","fire_at","created","popup"}
_REM_LOCK = threading.RLock()
_REM_HOOKS = {"save": None, "fire": None, "log": None, "name": None}
_REM_THREAD = None
REMINDER_LATE_LIMIT = 6 * 3600   # tắt toolclick quá 6 giờ thì bỏ hẹn đã lỡ, không gửi bù

def set_reminder_hooks(**hooks):
    _REM_HOOKS.update(hooks)

def _rem_name(serial):
    if not serial:
        return "Chung"
    try:
        return _REM_HOOKS["name"](serial) if _REM_HOOKS["name"] else serial[:8]
    except Exception:
        return serial[:8]

def list_reminders():
    with _REM_LOCK:
        return sorted((dict(r) for r in _REMINDERS.values()), key=lambda r: r["fire_at"])

def _rem_persist():
    cb = _REM_HOOKS.get("save")
    if cb:
        try:
            cb(list_reminders())
        except Exception as e:
            print(f"[REMINDER] lưu lỗi: {e}")

def _clean_id(rid):
    rid = "".join(ch for ch in str(rid or "") if ch.isalnum() or ch in "-_")[:40]
    return rid or secrets.token_hex(6)

def add_reminder(serial, msg, fire_at, rid=None, popup=True):
    """Thêm/sửa 1 hẹn. Mỗi máy chỉ giữ 1 hẹn (hẹn mới thay hẹn cũ), giống trước đây."""
    rid = _clean_id(rid)
    serial = serial or ""
    rec = {"id": rid, "serial": serial, "msg": str(msg or "Nhắc nhở")[:300],
           "fire_at": float(fire_at), "created": time.time(), "popup": bool(popup)}
    with _REM_LOCK:
        if serial:
            for k in [k for k, r in _REMINDERS.items() if r["serial"] == serial and k != rid]:
                del _REMINDERS[k]
        _REMINDERS[rid] = rec
    _rem_persist()
    start_reminder_loop()
    return dict(rec)

def cancel_reminder(rid):
    with _REM_LOCK:
        existed = _REMINDERS.pop(str(rid), None) is not None
    if existed:
        _rem_persist()
    return existed

def cancel_schedule(serial):
    """Hủy hẹn giờ của một máy."""
    with _REM_LOCK:
        keys = [k for k, r in _REMINDERS.items() if r["serial"] == serial]
        for k in keys:
            del _REMINDERS[k]
    if keys:
        _rem_persist()
    return bool(keys)

def get_reminder_for(serial):
    with _REM_LOCK:
        for r in _REMINDERS.values():
            if r["serial"] == serial:
                return dict(r)
    return None

def load_reminders(items):
    """Nạp hẹn đã lưu khi mở toolclick (hẹn đã lỡ sẽ được vòng lặp xử lý: gửi bù hoặc bỏ)."""
    with _REM_LOCK:
        for r in items or []:
            try:
                rid = _clean_id(r.get("id"))
                _REMINDERS[rid] = {"id": rid, "serial": r.get("serial", ""), "msg": str(r.get("msg", "")),
                                   "fire_at": float(r["fire_at"]), "created": float(r.get("created", 0)),
                                   "popup": bool(r.get("popup", True))}
            except Exception:
                continue

def _fire_reminder(r, late):
    name = _rem_name(r["serial"])
    msg = r["msg"]
    text = msg if msg.startswith("⏰") else f"⏰ [{name}] {msg}"
    if late > 90:
        text += f" (trễ {int(late // 60)} phút vì toolclick đã tắt)"
    log = _REM_HOOKS.get("log")
    try:
        ok = send_telegram(text)
        gmail_ok = send_gmail(f"Toolclick: {name}", text)
        ntfy_ok = send_ntfy(f"Toolclick: {name}", text)
        if log:
            log(r["serial"] or "TG", f"[NOTIFY] TG={'OK' if ok else '-'} Gmail={'OK' if gmail_ok else '-'} "
                                     f"ntfy={'OK' if ntfy_ok else '-'} : {text[:40]}")
    except Exception as e:
        if log:
            log(r["serial"] or "TG", f"[NOTIFY] Lỗi: {e}")
    push_event("reminder", r["serial"], name, text, rid=r["id"])
    if _MASTER_NOTIFY_CB and r["serial"] and not _REM_HOOKS.get("fire"):
        try:
            _MASTER_NOTIFY_CB(r["serial"], text)
        except Exception:
            pass
    cb = _REM_HOOKS.get("fire")
    if cb:
        try:
            cb(r, text)
        except Exception:
            pass

def _reminder_loop():
    while True:
        try:
            now = time.time()
            with _REM_LOCK:
                due = [r for r in _REMINDERS.values() if r["fire_at"] <= now]
                for r in due:
                    del _REMINDERS[r["id"]]
            if due:
                _rem_persist()
            for r in due:
                late = now - r["fire_at"]
                if late > REMINDER_LATE_LIMIT:
                    if _REM_HOOKS.get("log"):
                        _REM_HOOKS["log"](r["serial"] or "TG", f"[NOTIFY] Bỏ hẹn đã lỡ quá lâu: {r['msg'][:40]}")
                    continue
                threading.Thread(target=_fire_reminder, args=(r, late), daemon=True).start()
        except Exception as e:
            print(f"[REMINDER] {e}")
        time.sleep(1)

def start_reminder_loop():
    global _REM_THREAD
    if _REM_THREAD is None or not _REM_THREAD.is_alive():
        _REM_THREAD = threading.Thread(target=_reminder_loop, daemon=True)
        _REM_THREAD.start()

def schedule_telegram(delay_sec, text, log_fn=None, serial="", on_fire=None, app_ref=None):
    """Hẹn gửi thông báo sau delay_sec giây (giữ tên cũ). Được lưu lại, tắt/mở toolclick vẫn còn."""
    return add_reminder(serial, text, time.time() + float(delay_sec), popup=app_ref is not None)

def restart_adb_server(log_fn=None):
    """Không kill server để tránh xung đột với PhoneWall/Coord."""
    if log_fn:
        log_fn("ADB", "Bỏ qua restart để không xung đột PhoneWall/Coord")
    return True

# -------------------- ADB Lock (tránh xung đột) --------------------
import threading
_ADB_LOCK = threading.Lock()
_ADB_LAST_CALL = 0
_ADB_MIN_INTERVAL = 0.3  # Tối thiểu 300ms giữa các lệnh ADB

def adb_call_safe(cmd, timeout=10):
    """Gọi ADB với lock, tránh xung đột."""
    global _ADB_LAST_CALL
    with _ADB_LOCK:
        # Đợi nếu gọi quá nhanh
        now = time.time()
        wait = _ADB_MIN_INTERVAL - (now - _ADB_LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        _ADB_LAST_CALL = time.time()
        try:
            r = subprocess.run(
                cmd, shell=True, timeout=timeout,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            return r
        except Exception as e:
            return None

def list_devices_safe(stable=True):
    """Liệt kê thiết bị. Không dùng cache."""
    return list_devices_sync()

# -------------------- Device Cache (tránh xung đột PhoneWall/Coord) --------------------
_DEVICE_CACHE = []
_DEVICE_CACHE_TIME = 0
_CACHE_TTL = 60  # Cache 60 giây

def list_devices_cached(force=False):
    """Luôn quét mới, không dùng cache."""
    return list_devices_safe()

def clear_device_cache():
    """Xóa cache để quét lại."""
    global _DEVICE_CACHE, _DEVICE_CACHE_TIME
    _DEVICE_CACHE = []
    _DEVICE_CACHE_TIME = 0

def start_auto_scan(callback, interval=10):
    """Tự động quét thiết bị mỗi N giây."""
    def _scan():
        while True:
            time.sleep(interval)
            try:
                devs = list_devices_safe()
                if callback:
                    callback(devs)
            except Exception:
                pass
    t = threading.Thread(target=_scan, daemon=True)
    t.start()
    return t

# Alias
list_devices = list_devices_cached

def get_device_info_batch(serials, max_workers=16):
    """Lấy info nhiều máy song song. Tăng workers cho nhiều máy."""
    import concurrent.futures
    results = {}
    if not serials:
        return results
    workers = min(max_workers, len(serials))
    def _get(s):
        try:
            return s, get_device_info(s)
        except Exception:
            return s, {"label": s[:8], "model": "", "serial": s}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(_get, s): s for s in serials}
        for f in concurrent.futures.as_completed(futures):
            try:
                serial, info = f.result(timeout=3)
                results[serial] = info
            except Exception:
                pass
    return results

def identify_device(serial):
    """Làm máy rung + hiện toast để nhận biết."""
    try:
        # Rung
        subprocess.run(
            [*adb_prefix(serial), "shell", "input", "keyevent", "KEYCODE_CAMERA"],
            timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        # Hiện toast
        subprocess.run(
            [*adb_prefix(serial), "shell", "am", "broadcast", "-a", "android.intent.action.SHOW_TOAST",
             "--es", "message", "TOOLCLICK"],
            timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        # Fallback: rung bằng service
        subprocess.run(
            [*adb_prefix(serial), "shell", "cmd", "vibrator", "vibrate", "500"],
            timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

# ADB riêng (platform-tools) - dùng chung path với PhoneWall / Coord, port riêng
PLATFORM_TOOLS_ADB = r"C:\platform-tools\adb.exe"
ADB_PORT = 5037  # dùng chung 1 adb server với PhoneWall / Coord

# CHỈ 1 adb server ở 5037 cho cả 3 tool (PhoneWall / toolclick / Coord).
# Nhiều server ở nhiều cổng = tranh nhau giữ máy → máy bị chia / bị bỏ rơi, tool không thấy đủ máy.
ADB_PORTS = []
DEVICE_PORT_MAP = {}  # serial -> port (luôn 5037)

def _port_listening(port, timeout=0.2):
    """Cổng đã có adb server chạy chưa (KHÔNG gọi 'adb -P cổng' khi chưa có: lệnh đó tự bật server mới
    trên cổng đó, nhiều server cùng tranh 1 điện thoại → máy rớt / mất hàng loạt).
    Hỏi 'host:version' → 'OKAY' để chắc là adb (vd 5040 có thể là dịch vụ Windows → adb -P 5040 treo)."""
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout) as s:
            s.settimeout(0.6)
            s.sendall(b"000chost:version")
            return s.recv(4) == b"OKAY"
    except OSError:
        return False

def _live_ports(extra=None):
    """Chỉ 5037 (1 server chung). Tham số extra giữ lại cho code cũ, không dùng nữa."""
    return [5037]

def list_devices_all_ports():
    """Quét thiết bị từ port 5037 và các port khác."""
    adb = get_shared_adb()
    all_devs = []
    
    # Quét port 5037 trước
    ports_to_scan = _live_ports()
    
    for port in ports_to_scan:
        try:
            r = subprocess.run(
                [adb, "-P", str(port), "devices"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            for line in (r.stdout or "").strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2 and parts[1].lower() == "device":
                    serial = parts[0]
                    if len(serial) > 4 and serial not in all_devs:
                        all_devs.append(serial)
                        DEVICE_PORT_MAP[serial] = port
        except:
            pass
    
    return all_devs

# ==================== Shared ADB (tránh xung đột PhoneWall/Coord) ====================
import threading
_SHARED_ADB_LOCK = threading.Lock()
_SHARED_ADB_LAST_TS = 0.0
_SHARED_ADB_MIN_GAP = 0.5  # giây giữa 2 lệnh - tăng để ổn định hơn

# ==================== Multi-thread ADB Pool ====================
from concurrent.futures import ThreadPoolExecutor, as_completed

class ADBPool:
    """Pool quản lý lệnh ADB đa luồng. Tối ưu cho nhiều máy."""
    def __init__(self, max_workers=3, min_gap=0.15):
        self.max_workers = max_workers
        self.min_gap = min_gap
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.lock = threading.Lock()
        self.last_cmd = {}
        self.stats = {"ok": 0, "fail": 0}
    
    def run(self, serial, args, timeout=4):
        """Chạy lệnh ADB (server chung 5037)."""
        if len(args) >= 3 and args[0] == "shell" and args[1] == "input" and _scrcpy_input(serial, " ".join(args[1:])):
            with self.lock:
                self.stats["ok"] += 1
            return True
        adb = get_shared_adb()
        
        # Rate limit per device
        with self.lock:
            last = self.last_cmd.get(serial, 0)
            wait = self.min_gap - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            self.last_cmd[serial] = time.time()
        
        try:
            r = subprocess.run(
                adb_prefix(serial) + args,
                timeout=timeout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            ok = r.returncode == 0
            with self.lock:
                self.stats["ok" if ok else "fail"] += 1
            return ok
        except:
            with self.lock:
                self.stats["fail"] += 1
            return False
    
    def run_batch(self, serials, args, timeout=4):
        """Chạy batch, trả về (ok_count, fail_count)."""
        futures = {self.executor.submit(self.run, s, args, timeout): s for s in serials}
        ok = fail = 0
        for f in as_completed(futures):
            if f.result():
                ok += 1
            else:
                fail += 1
        return ok, fail
    
    def tap(self, serials, x, y):
        return self.run_batch(serials, ["shell", "input", "tap", str(int(x)), str(int(y))])
    
    def wifi(self, serials):
        return self.run_batch(serials, ["shell", "am", "start", "-a", "android.settings.WIFI_SETTINGS"], timeout=3)
    
    def set_workers(self, n):
        """Đổi số luồng."""
        self.max_workers = max(1, min(8, n))
        self.executor.shutdown(wait=False)
        self.executor = ThreadPoolExecutor(max_workers=self.max_workers)

_ADB_POOL = None

def get_adb_pool(workers=3):
    global _ADB_POOL
    if _ADB_POOL is None:
        _ADB_POOL = ADBPool(max_workers=workers, min_gap=0.15)
    return _ADB_POOL

def set_pool_workers(n):
    """Đặt số luồng pool."""
    pool = get_adb_pool()
    pool.set_workers(n)

# ==================== End Multi-thread ADB ====================

def get_shared_adb():
    """Giữ tên cũ cho tương thích."""
    return get_adb_exe()

def adb_shell_shared(serial, cmd, timeout=5):
    """Chạy shell trên 1 máy, luôn trả về CompletedProcess."""
    try:
        return subprocess.run(adb_prefix(serial) + ["shell", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=timeout, creationflags=_NOWIN)
    except Exception as e:
        return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr=str(e))

def list_devices_shared():
    """Liệt kê thiết bị từ tất cả port toolclick."""
    return list_devices_all_ports()

# ==================== End Shared ADB ====================

def get_adb_exe():
    """ADB path người dùng đặt trong GUI > platform-tools > adb.exe cạnh tool > 'adb' trong PATH."""
    p = (ADB or "").strip().strip('"')
    if p and p.lower() not in ("adb", "adb.exe"):
        if os.path.isdir(p):
            p = os.path.join(p, "adb.exe")
        if os.path.isfile(p):
            return p
    if os.path.isfile(PLATFORM_TOOLS_ADB):
        return PLATFORM_TOOLS_ADB
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "adb.exe")
    return local if os.path.isfile(local) else "adb"

def scan_all_ports():
    """Quét tất cả port song song. Nhanh hơn."""
    global DEVICE_PORT_MAP
    DEVICE_PORT_MAP = {}
    adb = get_adb_exe()
    results = {}
    lock = threading.Lock()
    
    def scan_port(port):
        try:
            r = subprocess.run(
                [adb, "-P", str(port), "devices"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            devs = []
            for line in (r.stdout or "").strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2 and parts[1].lower() == "device":
                    if len(parts[0]) > 4:
                        devs.append(parts[0])
            with lock:
                for d in devs:
                    if d not in DEVICE_PORT_MAP:
                        DEVICE_PORT_MAP[d] = port
        except Exception:
            pass
    
    # Quét song song tất cả port
    threads = []
    for port in _live_ports():
        t = threading.Thread(target=scan_port, args=(port,))
        t.start()
        threads.append(t)
    
    # Đợi tất cả xong (tối đa 4s)
    for t in threads:
        t.join(timeout=4)
    
    return DEVICE_PORT_MAP

def get_device_port(serial):
    """Lấy port của thiết bị."""
    return DEVICE_PORT_MAP.get(serial, 5037)

# Độ phân giải các máy
DEVICE_RES = {
    "SM-G977": (1440, 3040),  # S10 5G
    "SM-G975": (1440, 3040),  # S10+
    "SM-G973": (1440, 3040),  # S10
    "SM-G965": (1440, 2960),  # S9+
    "SM-G960": (1440, 2960),  # S9
    "SM-N960": (1440, 2960),  # Note 9
    "SM-N950": (1440, 2960),  # Note 8
    "SM-G970": (1440, 3040),  # S10e
}

def get_device_model(serial):
    """Lấy model thiết bị."""
    try:
        adb = get_adb_exe()
        port = get_device_port(serial)
        r = subprocess.run(
            [adb, "-P", str(port), "-s", serial, "shell", "getprop", "ro.product.model"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        return (r.stdout or "").strip()
    except Exception:
        return ""

def get_device_res(serial):
    """Lấy độ phân giải thiết bị: theo 'wm size' thật (đã đồng bộ độ phân giải thì bảng model bị sai)."""
    try:
        w, h = get_screen_size(serial)
        if w and h:
            return (w, h)
    except Exception:
        pass
    model = get_device_model(serial)
    for key, res in DEVICE_RES.items():
        if key in model:
            return res
    return (1440, 2960)  # Default

def scale_coord(x, y, from_res, to_res):
    """Scale tọa độ giữa 2 độ phân giải."""
    fw, fh = from_res
    tw, th = to_res
    if fw <= 0 or fh <= 0:
        return x, y
    return int(x * tw / fw), int(y * th / fh)

# Source resolution (máy ghi script)
SOURCE_RES = (1440, 3040)  # S10 5G

def set_source_res(w, h):
    global SOURCE_RES
    SOURCE_RES = (w, h)

def _motion(serial, adb, port, act, x, y, timeout=3):
    """1 bước chạm (DOWN/MOVE/UP): qua scrcpy nếu có (~10ms), không thì adb input motionevent."""
    if _scrcpy_input(serial, f"input motionevent {act} {x} {y}"):
        return
    subprocess.run([adb, "-P", str(port), "-s", serial, "shell", "input", "motionevent", act, str(x), str(y)],
                   timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NOWIN)

def adb_tap_human(serial, x, y):
    """Tap giống người: micro-movement + random hold + hesitation."""
    adb = get_adb_exe()
    port = get_device_port(serial)
    
    # Hesitation (10% xác suất)
    if random.random() < 0.10:
        time.sleep(random.uniform(0.3, 0.8))
    
    # Scale nếu cần
    if SOURCE_RES[0] > 0:
        dev_res = get_device_res(serial)
        if dev_res != SOURCE_RES:
            x, y = scale_coord(x, y, SOURCE_RES, dev_res)
    
    # Micro-movement: lệch 2-5px
    offset = random.randint(2, 5)
    angle = random.uniform(0, 6.28)
    ox = int(math.cos(angle) * offset)
    oy = int(math.sin(angle) * offset)
    tx, ty = x + ox, y + oy
    
    # Random hold: 50-150ms
    hold_ms = random.randint(50, 150)
    
    try:
        # DOWN
        _motion(serial, adb, port, "DOWN", str(tx), str(ty), 3)
        # Hold
        time.sleep(hold_ms / 1000.0)
        # Micro move (1-2 điểm)
        for _ in range(random.randint(1, 2)):
            mx = tx + random.randint(-2, 2)
            my = ty + random.randint(-2, 2)
            _motion(serial, adb, port, "MOVE", str(mx), str(my), 2)
            time.sleep(random.uniform(0.01, 0.03))
        # UP
        _motion(serial, adb, port, "UP", str(tx), str(ty), 3)
        return True
    except Exception:
        # Fallback: input tap
        return adb_tap(serial, x, y, scale=False)

def adb_swipe_human(serial, x1, y1, x2, y2, dur=400):
    """Swipe với ease in-out curve."""
    adb = get_adb_exe()
    port = get_device_port(serial)
    
    # Scale
    if SOURCE_RES[0] > 0:
        dev_res = get_device_res(serial)
        if dev_res != SOURCE_RES:
            x1, y1 = scale_coord(x1, y1, SOURCE_RES, dev_res)
            x2, y2 = scale_coord(x2, y2, SOURCE_RES, dev_res)
    
    # Tạo điểm ease in-out
    steps = random.randint(8, 12)
    points = []
    for i in range(steps + 1):
        t = i / steps
        # Ease in-out: t^2 * (3 - 2t)
        ease = t * t * (3 - 2 * t)
        px = int(x1 + (x2 - x1) * ease)
        py = int(y1 + (y2 - y1) * ease)
        # Thêm noise nhẹ
        px += random.randint(-3, 3)
        py += random.randint(-3, 3)
        points.append((px, py))
    
    try:
        # DOWN
        _motion(serial, adb, port, "DOWN", str(points[0][0]), str(points[0][1]), 3)
        # MOVE qua các điểm
        step_delay = (dur / 1000.0) / steps
        for px, py in points[1:-1]:
            _motion(serial, adb, port, "MOVE", str(px), str(py), 2)
            time.sleep(step_delay)
        # UP
        _motion(serial, adb, port, "UP", str(points[-1][0]), str(points[-1][1]), 3)
        return True
    except Exception:
        return adb_swipe(serial, x1, y1, x2, y2, dur)

def adb_tap(serial, x, y, scale=True):
    """Tap với port đúng. Có scale nếu cần."""
    adb = get_adb_exe()
    port = get_device_port(serial)
    
    # Scale nếu cần
    if scale and SOURCE_RES[0] > 0:
        dev_res = get_device_res(serial)
        if dev_res != SOURCE_RES:
            x, y = scale_coord(x, y, SOURCE_RES, dev_res)
    if _scrcpy_input(serial, f"input tap {x} {y}"):
        return True
    try:
        subprocess.run(
            [adb, "-P", str(port), "-s", serial, "shell", "input", "tap", str(x), str(y)],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        return True
    except Exception:
        return False

def adb_swipe(serial, x1, y1, x2, y2, dur=400):
    """Swipe với port đúng."""
    if _scrcpy_input(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}"):
        return True
    adb = get_adb_exe()
    port = get_device_port(serial)
    try:
        subprocess.run(
            [adb, "-P", str(port), "-s", serial, "shell", "input", "swipe", 
             str(x1), str(y1), str(x2), str(y2), str(dur)],
            timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        return True
    except Exception:
        return False

def list_devices_sync():
    """Liệt kê thiết bị qua shared ADB."""
    return list_devices_shared()

def diagnose_devices():
    """Chẩn đoán thiết bị. So sánh các port."""
    adb = get_adb_exe()
    results = {}
    for port in _live_ports():
        try:
            r = subprocess.run(
                [adb, "-P", str(port), "devices"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            devs = []
            for line in (r.stdout or "").strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2:
                    devs.append(f"{parts[0][:12]}:{parts[1]}")
            results[port] = devs
        except Exception as e:
            results[port] = [f"Error: {e}"]
    return results

def get_all_device_status():
    """Trạng thái (device/unauthorized/offline) của mọi máy trên mọi port."""
    status_map = {}
    for port in _live_ports():
        try:
            r = subprocess.run(adb_server_prefix(port) + ["devices"], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, timeout=3, creationflags=_NOWIN)
            for line in (r.stdout or "").strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2 and parts[0] not in status_map:
                    status_map[parts[0]] = parts[1]
                    if parts[1] == "unauthorized":
                        DEVICE_PORT_MAP.setdefault(parts[0], port)
        except Exception:
            pass
    return status_map

def parse_proxy(proxy_str):
    """Parse nhiều định dạng proxy.
    Hỗ trợ:
    - host:port
    - host:port:user:pass
    - http://host:port
    - http://user:pass@host:port
    - socks5://host:port
    - socks5://user:pass@host:port
    - socks4://host:port
    """
    import re
    proxy_str = proxy_str.strip()
    result = {"type": "http", "host": "", "port": "8080", "user": "", "pass": ""}

    # Kiểm tra protocol
    if proxy_str.lower().startswith("socks5://"):
        result["type"] = "socks5"
        proxy_str = proxy_str[9:]
    elif proxy_str.lower().startswith("socks4://"):
        result["type"] = "socks4"
        proxy_str = proxy_str[9:]
    elif proxy_str.lower().startswith("http://"):
        result["type"] = "http"
        proxy_str = proxy_str[7:]
    elif proxy_str.lower().startswith("https://"):
        result["type"] = "https"
        proxy_str = proxy_str[8:]

    # Kiểm tra user:pass@host:port
    if "@" in proxy_str:
        auth, hostport = proxy_str.rsplit("@", 1)
        if ":" in auth:
            result["user"], result["pass"] = auth.split(":", 1)
        proxy_str = hostport

    # Parse host:port hoặc host:port:user:pass
    parts = proxy_str.split(":")
    if len(parts) >= 1:
        result["host"] = parts[0]
    if len(parts) >= 2:
        result["port"] = parts[1]
    if len(parts) >= 3 and not result["user"]:
        result["user"] = parts[2]
    if len(parts) >= 4 and not result["pass"]:
        result["pass"] = parts[3]

    return result

def set_proxy_advanced(serial, proxy, proxy_type=None):
    """Cài proxy nâng cao. Tự nhận diện định dạng."""
    try:
        p = parse_proxy(proxy)
        ptype = proxy_type or p["type"]
        host, port = p["host"], p["port"]

        if not host:
            return False

        # Cài proxy
        if ptype in ("socks5", "socks4"):
            # SOCKS - dùng settings (cần app hỗ trợ) hoặc iptables
            subprocess.run(
                [*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", f"{host}:{port}"],
                timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            # Lưu type để app biết
            subprocess.run(
                [*adb_prefix(serial), "shell", "settings", "put", "global", "proxy_type", ptype],
                timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        else:
            # HTTP/HTTPS
            subprocess.run(
                [*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", f"{host}:{port}"],
                timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )

        # Lưu auth
        if p["user"]:
            subprocess.run(
                [*adb_prefix(serial), "shell", "settings", "put", "global", "proxy_user", p["user"]],
                timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        if p["pass"]:
            subprocess.run(
                [*adb_prefix(serial), "shell", "settings", "put", "global", "proxy_pass", p["pass"]],
                timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        return True
    except Exception:
        return False

def test_proxy_speed(serial, timeout=10):
    """Kiểm tra tốc độ proxy. Trả về latency (ms) hoặc lỗi."""
    try:
        start = time.time()
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "curl", "-s", "-o", "/dev/null", "-w", "%{time_total}",
             "--connect-timeout", str(timeout), "http://www.google.com"],
            timeout=timeout + 2, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        elapsed = (r.stdout or "").strip()
        try:
            ms = int(float(elapsed) * 1000)
            if ms < 500:
                return f"{ms}ms ✓"
            elif ms < 1500:
                return f"{ms}ms"
            else:
                return f"{ms}ms ⚠"
        except Exception:
            return "FAIL"
    except Exception:
        return "TIMEOUT"

def test_proxy_speed_batch(serials, timeout=10):
    """Test tốc độ nhiều máy song song."""
    import concurrent.futures
    results = {}
    def _test(s):
        return s, test_proxy_speed(s, timeout)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for serial, speed in ex.map(_test, serials):
            results[serial] = speed
    return results

def test_proxy(serial, timeout=10):
    """Test proxy bằng cách gọi HTTP qua máy."""
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
             "--connect-timeout", str(timeout), "http://ip-api.com/json"],
            timeout=timeout + 2, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        code = (r.stdout or "").strip()
        return "OK" if code == "200" else f"FAIL({code})"
    except Exception:
        return "TIMEOUT"

def get_device_public_ip(serial):
    """Lấy IP public hiện tại của máy (qua ip-api.com)."""
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "curl", "-s", "--connect-timeout", "3", "http://ip-api.com/json"],
            timeout=5, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        import json
        data = json.loads(r.stdout or "{}")
        return data.get("query", "?")
    except Exception:
        return "?"

def set_proxy(serial, proxy):
    """Cài proxy cho máy. Format: host:port hoặc host:port:user:pass"""
    try:
        parts = proxy.split(":")
        host = parts[0]
        port = parts[1] if len(parts) > 1 else "8080"
        subprocess.run(
            [*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", f"{host}:{port}"],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def clear_proxy(serial):
    """Xóa proxy."""
    try:
        subprocess.run(
            [*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", ":0"],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def get_proxy(serial):
    """Lấy proxy hiện tại."""
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "settings", "get", "global", "http_proxy"],
            timeout=3, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        return (r.stdout or "").strip() or ""
    except Exception:
        return ""

def toggle_wifi(serial, enable=True):
    """Bật/tắt WiFi."""
    try:
        cmd = "enable" if enable else "disable"
        subprocess.run(
            [*adb_prefix(serial), "shell", "svc", "wifi", cmd],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def toggle_data(serial, enable=True):
    """Bật/tắt dữ liệu di động."""
    try:
        cmd = "enable" if enable else "disable"
        subprocess.run(
            [*adb_prefix(serial), "shell", "svc", "data", cmd],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def ping_device(serial):
    """Ping kiểm tra kết nối."""
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "ping", "-c", "1", "-W", "2", "8.8.8.8"],
            timeout=5, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        if "1 received" in (r.stdout or "") or "1 packets received" in (r.stdout or ""):
            return "OK"
        return "FAIL"
    except Exception:
        return "N/A"

def get_network_info(serial):
    """Lấy thông tin mạng."""
    info = {"wifi": "?", "data": "?", "proxy": ""}
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "dumpsys", "wifi"],
            timeout=3, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        if "Wi-Fi is enabled" in (r.stdout or ""):
            info["wifi"] = "ON"
        else:
            info["wifi"] = "OFF"
    except Exception:
        pass
    info["proxy"] = get_proxy(serial)
    return info

def connect_wifi(serial, ssid, password=""):
    """Kết nối WiFi."""
    try:
        subprocess.run([*adb_prefix(serial), "shell", "svc", "wifi", "enable"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        if password:
            cmd = f'cmd wifi connect-network "{ssid}" wpa2 "{password}"'
        else:
            cmd = f'cmd wifi connect-network "{ssid}" open'
        r = subprocess.run([*adb_prefix(serial), "shell", cmd],
                           timeout=10, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return "successfully" in (r.stdout or "").lower() or r.returncode == 0
    except Exception:
        return False

def enable_usb_tethering(serial):
    """Bật USB tethering để phone dùng mạng PC."""
    try:
        # Bật USB tethering
        subprocess.run(
            [*adb_prefix(serial), "shell", "svc", "usb", "setFunctions", "rndis"],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def setup_reverse_tether(serial):
    """Cấu hình reverse tethering - phone dùng mạng PC qua USB."""
    try:
        # Bật WiFi (cần để có interface)
        subprocess.run(
            [*adb_prefix(serial), "shell", "svc", "wifi", "enable"],
            timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        # Cấu hình route để dùng USB như gateway
        subprocess.run(
            [*adb_prefix(serial), "shell", "ip", "route", "add", "default", "via", "192.168.42.129", "dev", "rndis0"],
            timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        # Set DNS
        subprocess.run(
            [*adb_prefix(serial), "shell", "setprop", "net.dns1", "8.8.8.8"],
            timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def download_gnirehtet():
    """Tải gnirehtet từ GitHub."""
    import urllib.request
    import zipfile
    url = "https://github.com/Genymobile/gnirehtet/releases/download/v2.5.1/gnirehtet-rust-win64-v2.5.1.zip"
    dest = os.path.join(os.path.dirname(__file__) if "__file__" in dir() else ".", "gnirehtet.zip")
    extract_dir = os.path.dirname(dest)
    try:
        urllib.request.urlretrieve(url, dest)
        with zipfile.ZipFile(dest, "r") as z:
            z.extractall(extract_dir)
        os.remove(dest)
        return True
    except Exception as e:
        return False

def start_gnirehtet_for_device(serial):
    """Khởi động gnirehtet cho 1 máy."""
    gni = check_gnirehtet()
    if not gni:
        return False, "Không tìm thấy gnirehtet"
    try:
        adb = get_adb_cmd()
        install_gnirehtet_apk(serial)
        time.sleep(1)
        start_gnirehtet_relay(gni)
        time.sleep(2)
        # Gửi lệnh start
        subprocess.run([*adb_prefix(serial), "shell", "am", "broadcast", "-a", "com.genymobile.gnirehtet.START"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([*adb_prefix(serial), "shell", "am", "start", "-n", "com.genymobile.gnirehtet/.GnirehtetActivity"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "OK"
    except Exception as e:
        return False, str(e)

def check_vpn_status(serial):
    """Kiểm tra VPN đã kết nối chưa."""
    try:
        r = subprocess.run([*adb_prefix(serial), "shell", "ip", "link", "show", "tun0"],
                           timeout=3, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        return "tun0" in (r.stdout or "") and "UP" in (r.stdout or "")
    except Exception:
        return False

def install_gnirehtet_apk(serial):
    """Cài gnirehtet APK lên phone. Tự giải nén từ file nhúng nếu cần."""
    try:
        from gnirehtet_apk import get_apk_path
        apk = get_apk_path()
    except ImportError:
        apk = "gnirehtet.apk"
    if not apk or not os.path.isfile(apk):
        return False
    try:
        r = subprocess.run([*adb_prefix(serial), "install", "-r", "-g", apk],
                           timeout=60, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return "Success" in (r.stdout or "") or r.returncode == 0
    except Exception:
        return False

def download_gnirehtet_exe():
    """Tải gnirehtet.exe từ GitHub."""
    import urllib.request
    import zipfile
    url = "https://github.com/Genymobile/gnirehtet/releases/download/v2.5.1/gnirehtet-rust-win64-v2.5.1.zip"
    script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
    zip_path = os.path.join(script_dir, "gnirehtet.zip")
    try:
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path, "r") as z:
            for name in z.namelist():
                if name.endswith("gnirehtet.exe"):
                    z.extract(name, script_dir)
                    extracted = os.path.join(script_dir, name)
                    final = os.path.join(script_dir, "gnirehtet.exe")
                    if extracted != final:
                        os.rename(extracted, final)
                    break
        os.remove(zip_path)
        return os.path.join(script_dir, "gnirehtet.exe")
    except Exception as e:
        return None

class SimpleRelay:
    """Relay đơn giản chia sẻ mạng PC qua USB."""
    def __init__(self, port=8888):
        self.port = port
        self.running = False
        self.server = None

    def start(self):
        if self.running:
            return True
        try:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server.bind(("127.0.0.1", self.port))
            self.server.listen(50)
            self.server.settimeout(1)
            self.running = True
            threading.Thread(target=self._loop, daemon=True).start()
            return True
        except Exception:
            return False

    def _loop(self):
        while self.running:
            try:
                client, _ = self.server.accept()
                threading.Thread(target=self._handle, args=(client,), daemon=True).start()
            except socket.timeout:
                continue
            except Exception:
                break

    def _handle(self, client):
        try:
            data = client.recv(8192)
            if not data:
                return
            first = data.split(b"\r\n")[0].decode(errors="ignore")
            if first.startswith("CONNECT"):
                parts = first.split()[1].split(":")
                host, port = parts[0], int(parts[1]) if len(parts) > 1 else 443
                remote = socket.create_connection((host, port), timeout=10)
                client.send(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                self._relay(client, remote)
            else:
                url = first.split()[1]
                if url.startswith("http://"):
                    url = url[7:]
                host = url.split("/")[0].split(":")[0]
                remote = socket.create_connection((host, 80), timeout=10)
                remote.send(data)
                self._relay(client, remote)
        except Exception:
            pass
        finally:
            try:
                client.close()
            except Exception:
                pass

    def _relay(self, c, r):
        try:
            while True:
                rd, _, _ = select.select([c, r], [], [], 30)
                if not rd:
                    break
                for s in rd:
                    d = s.recv(8192)
                    if not d:
                        return
                    (r if s is c else c).send(d)
        except Exception:
            pass

_relay = SimpleRelay(8888)

def setup_usb_network(serial):
    """Cấu hình phone dùng mạng PC."""
    try:
        if not _relay.running:
            if not _relay.start():
                return False, "Không khởi động relay"
            time.sleep(0.3)
        adb = get_adb_cmd()
        # Reverse port
        r1 = subprocess.run([*adb_prefix(serial), "reverse", "tcp:8888", "tcp:8888"], 
                           timeout=5, capture_output=True, text=True)
        if r1.returncode != 0:
            return False, f"Reverse lỗi: {r1.stderr}"
        # Set proxy
        r2 = subprocess.run([*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", "127.0.0.1:8888"], 
                           timeout=5, capture_output=True, text=True)
        if r2.returncode != 0:
            return False, f"Set proxy lỗi: {r2.stderr}"
        # Set DNS
        subprocess.run([*adb_prefix(serial), "shell", "setprop", "net.dns1", "8.8.8.8"], 
                      timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "OK"
    except Exception as e:
        return False, str(e)

def enable_ics_cmd():
    """Bật ICS bằng lệnh."""
    try:
        r = subprocess.run(["netsh", "interface", "show", "interface"],
                          capture_output=True, text=True, timeout=10)
        main_adapter = None
        for line in r.stdout.splitlines():
            if "Connected" in line and ("Ethernet" in line or "Wi-Fi" in line):
                parts = line.split()
                main_adapter = " ".join(parts[3:]) if len(parts) > 3 else None
                break
        if main_adapter:
            # Dùng PowerShell để bật ICS
            ps_cmd = f'''
$netShare = New-Object -ComObject HNetCfg.HNetShare
$connections = $netShare.EnumEveryConnection
foreach ($conn in $connections) {{
    $props = $netShare.NetConnectionProps($conn)
    if ($props.Name -eq "{main_adapter}") {{
        $config = $netShare.INetSharingConfigurationForINetConnection($conn)
        $config.EnableSharing(0)
    }}
}}
'''
            subprocess.run(["powershell", "-Command", ps_cmd], capture_output=True, timeout=10)
            return True
        return False
    except Exception:
        return False

def share_internet_usb(serial):
    """Chia sẻ mạng PC qua USB tethering."""
    try:
        adb = get_adb_cmd()
        subprocess.run([*adb_prefix(serial), "shell", "svc", "usb", "setFunctions", "rndis,adb"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        return True
    except Exception:
        return False

def setup_phone_route(serial):
    """Cấu hình route trên phone."""
    try:
        adb = get_adb_cmd()
        subprocess.run([*adb_prefix(serial), "shell", "ifconfig", "rndis0", "192.168.42.129", "netmask", "255.255.255.0", "up"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([*adb_prefix(serial), "shell", "ip", "route", "add", "default", "via", "192.168.42.1", "dev", "rndis0"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([*adb_prefix(serial), "shell", "setprop", "net.dns1", "8.8.8.8"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

def check_gnirehtet():
    """Tìm gnirehtet.exe."""
    import shutil
    # Tìm trong thư mục script
    script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
    for d in [script_dir, os.getcwd(), os.path.expanduser("~\\Downloads"), os.path.expanduser("~\\Desktop")]:
        exe = os.path.join(d, "gnirehtet.exe")
        if os.path.isfile(exe):
            return ("exe", exe)
    # Tìm trong PATH
    exe = shutil.which("gnirehtet.exe")
    if exe:
        return ("exe", exe)
    return None

def start_gnirehtet_simple():
    """Khởi động gnirehtet. Nếu đã chạy thì bỏ qua."""
    gni = check_gnirehtet()
    if not gni:
        return False, "Không tìm thấy gnirehtet.exe"
    gtype, path = gni
    try:
        # Kiểm tra port đã được dùng chưa
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = sock.connect_ex(("127.0.0.1", 31416))
        sock.close()
        if result == 0:
            return True, "Gnirehtet đã chạy sẵn (port 31416)"
        # Chưa chạy, khởi động mới
        if os.name == "nt":
            subprocess.Popen(f'start cmd /k "{path}" run', shell=True)
        else:
            subprocess.Popen([path, "run"])
        time.sleep(2)
        return True, path
    except Exception as e:
        return False, str(e)

# DNS servers phổ biến
DNS_SERVERS = {
    "Cloudflare": ["1.1.1.1", "1.0.0.1"],
    "Google": ["8.8.8.8", "8.8.4.4"],
    "OpenDNS": ["208.67.222.222", "208.67.220.220"],
    "Quad9": ["9.9.9.9", "149.112.112.112"],
    "AdGuard": ["94.140.14.14", "94.140.15.15"],
}

def start_gnirehtet_relay(gni_info, dns_name="Cloudflare"):
    """Khởi động gnirehtet relay."""
    global _gnirehtet_proc
    if not gni_info:
        return False
    gtype, path = gni_info
    dns_list = DNS_SERVERS.get(dns_name, DNS_SERVERS["Cloudflare"])
    try:
        cmd = [path, "run"] if gtype == "exe" else ["java", "-jar", path, "run"]
        for dns in dns_list:
            cmd.extend(["-d", dns])
        # Chạy đơn giản, không check process
        if os.name == "nt":
            subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        return True
    except Exception as e:
        return False

_gnirehtet_proc = None

def set_phone_dns(serial, dns1, dns2=""):
    """Cài DNS trực tiếp trên phone."""
    try:
        adb = get_adb_cmd()
        # Tắt Private DNS (Android 9+)
        subprocess.run([*adb_prefix(serial), "shell", "settings", "put", "global", "private_dns_mode", "off"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Set DNS
        subprocess.run([*adb_prefix(serial), "shell", "setprop", "net.dns1", dns1],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if dns2:
            subprocess.run([*adb_prefix(serial), "shell", "setprop", "net.dns2", dns2],
                           timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Flush DNS cache
        subprocess.run([*adb_prefix(serial), "shell", "ndc", "resolver", "flushdefaultif"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

def set_dns(serial, dns1, dns2=""):
    return set_phone_dns(serial, dns1, dns2)

def clear_dns(serial):
    """Trả DNS về mặc định."""
    try:
        subprocess.run(adb_prefix(serial) + ["shell", "settings", "put", "global", "private_dns_mode", "opportunistic"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
        for p in ("net.dns1", "net.dns2"):
            subprocess.run(adb_prefix(serial) + ["shell", "setprop", p, "''"],
                           timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
        return True
    except Exception:
        return False

def optimize_phone_network(serial):
    """Tối ưu mạng trên phone."""
    try:
        adb = get_adb_cmd()
        # Tăng buffer TCP
        subprocess.run([*adb_prefix(serial), "shell", "sysctl", "-w", "net.core.rmem_max=262144"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([*adb_prefix(serial), "shell", "sysctl", "-w", "net.core.wmem_max=262144"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Tắt power saving cho WiFi/network
        subprocess.run([*adb_prefix(serial), "shell", "settings", "put", "global", "wifi_sleep_policy", "2"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

def start_gnirehtet():
    """Khởi động gnirehtet."""
    gni = check_gnirehtet()
    if not gni:
        return False, "Chưa cài gnirehtet"
    if start_gnirehtet_relay(gni):
        return True, "OK"
    return False, "Không khởi động được"

def start_local_proxy(port=8888):
    """Khởi động proxy local trên PC để phone dùng."""
    import socket
    import threading
    import select

    def handle_client(client_sock):
        try:
            request = client_sock.recv(4096)
            if not request:
                return
            # Parse CONNECT hoặc GET
            first_line = request.split(b"\r\n")[0].decode()
            if first_line.startswith("CONNECT"):
                # HTTPS
                parts = first_line.split()
                host_port = parts[1].split(":")
                host = host_port[0]
                port = int(host_port[1]) if len(host_port) > 1 else 443
                remote = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                remote.connect((host, port))
                client_sock.send(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                # Relay
                while True:
                    r, _, _ = select.select([client_sock, remote], [], [], 30)
                    if not r:
                        break
                    for s in r:
                        data = s.recv(4096)
                        if not data:
                            return
                        if s is client_sock:
                            remote.send(data)
                        else:
                            client_sock.send(data)
            else:
                # HTTP
                parts = first_line.split()
                if len(parts) >= 2:
                    url = parts[1]
                    if url.startswith("http://"):
                        url = url[7:]
                    host = url.split("/")[0].split(":")[0]
                    remote = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    remote.connect((host, 80))
                    remote.send(request)
                    while True:
                        data = remote.recv(4096)
                        if not data:
                            break
                        client_sock.send(data)
        except Exception:
            pass
        finally:
            try:
                client_sock.close()
            except Exception:
                pass

    def server_loop():
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", port))
        server.listen(50)
        while True:
            try:
                client, _ = server.accept()
                threading.Thread(target=handle_client, args=(client,), daemon=True).start()
            except Exception:
                break

    t = threading.Thread(target=server_loop, daemon=True)
    t.start()
    return port

_proxy_started = False

def setup_phone_proxy(serial, pc_ip, port=8888):
    """Cấu hình phone dùng proxy của PC."""
    try:
        adb = get_adb_cmd()
        # Reverse port
        subprocess.run([*adb_prefix(serial), "reverse", f"tcp:{port}", f"tcp:{port}"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Set proxy trên phone trỏ về localhost (qua reverse)
        subprocess.run([*adb_prefix(serial), "shell", "settings", "put", "global", "http_proxy", f"127.0.0.1:{port}"],
                       timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

def setup_pc_sharing():
    """Hướng dẫn cấu hình PC để chia sẻ mạng."""
    return """
CẤU HÌNH PC (Windows):

1. Mở CMD (Admin) và chạy:
   netsh interface show interface

2. Tìm tên adapter mạng (WiFi hoặc Ethernet)

3. Bật Internet Connection Sharing:
   - Mở: ncpa.cpl
   - Chuột phải vào mạng đang dùng → Properties
   - Tab Sharing → tick "Allow other network users"
   - Chọn "Remote NDIS" hoặc adapter USB

4. Hoặc dùng lệnh (Admin):
   netsh routing ip nat install
   netsh routing ip nat add interface "Wi-Fi" full
   netsh routing ip nat add interface "Remote NDIS" private
"""

def scan_wifi(serial):
    """Quét WiFi xung quanh."""
    try:
        subprocess.run([*adb_prefix(serial), "shell", "cmd", "wifi", "start-scan"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        r = subprocess.run([*adb_prefix(serial), "shell", "cmd", "wifi", "list-scan-results"],
                           timeout=5, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        ssids = set()
        for line in (r.stdout or "").strip().splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 1:
                ssid = parts[-1]
                if ssid and ssid != "SSID" and not ssid.startswith("<"):
                    ssids.add(ssid)
        return list(ssids)
    except Exception:
        return []

def get_device_status(serial):
    try:
        r = subprocess.run(
            [*adb_prefix(serial), "get-state"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=2
        )
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "offline"

def get_device_ip(serial):
    """Lấy IP WiFi của thiết bị."""
    try:
        import re
        adb = get_adb_cmd()
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "ip", "addr", "show", "wlan0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", r.stdout or "")
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""

def get_device_imei(serial):
    """Lấy IMEI của thiết bị."""
    try:
        adb_exe = get_adb_exe()
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "service", "call", "iphonesubinfo", "1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        import re
        nums = re.findall(r"'(\d+)'", r.stdout or "")
        if nums:
            imei = "".join(nums)
            if len(imei) >= 15:
                return imei[:15]
    except Exception:
        pass
    return ""

def get_device_info(serial):
    """Lấy thông tin thiết bị bao gồm IP và IMEI."""
    info = {"serial": serial, "model": "", "label": serial[:8], "ip": "", "imei": ""}
    try:
        adb = get_adb_cmd()
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "getprop", "ro.product.model"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=2,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        model = (r.stdout or "").strip()
        if model:
            info["model"] = model
            info["label"] = model
        info["ip"] = get_device_ip(serial)
        info["imei"] = get_device_imei(serial)
    except Exception:
        pass
    return info

LOG_DIR = "logs"
CONFIG_FILE = "adb_gui_config.json"
LAST_LINES_FILE = "last_lines.json"   # mỗi máy đang chạy tới lệnh số mấy (mở lại tool vẫn biết)
os.makedirs(LOG_DIR, exist_ok=True)

# -------------------- Config persistence --------------------
# Các khóa bí mật được mã hóa bằng Windows DPAPI (gắn với tài khoản Windows hiện tại).
SECRET_KEYS = ("tg_token", "gmail_pass", "ntfy_token", "wifi_pass", "api_token")
_DPAPI_PREFIX = "dpapi:"

def _dpapi(data, encrypt):
    """Mã hóa/giải mã bằng CryptProtectData. Trả về None nếu không phải Windows."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out)):
        return None
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)

def _encrypt_secret(val):
    if not val or not isinstance(val, str) or val.startswith(_DPAPI_PREFIX):
        return val
    enc = _dpapi(val.encode("utf-8"), True)
    return _DPAPI_PREFIX + base64.b64encode(enc).decode() if enc else val

def _decrypt_secret(val):
    if not isinstance(val, str) or not val.startswith(_DPAPI_PREFIX):
        return val
    try:
        dec = _dpapi(base64.b64decode(val[len(_DPAPI_PREFIX):]), False)
        return dec.decode("utf-8") if dec is not None else ""
    except Exception:
        return ""

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k in SECRET_KEYS:
                if k in data:
                    data[k] = _decrypt_secret(data[k])
            return data
        except Exception:
            pass
    return {}

_CONFIG_LOCK = threading.Lock()

def save_config(data):
    try:
        out = dict(data)
        for k in SECRET_KEYS:
            if k in out:
                out[k] = _encrypt_secret(out[k])
        tmp = CONFIG_FILE + ".tmp"
        with _CONFIG_LOCK:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=2, ensure_ascii=False)
            os.replace(tmp, CONFIG_FILE)  # ghi an toàn, không hỏng file nếu tắt giữa chừng
    except Exception as e:
        print(f"[CONFIG] Lỗi lưu: {e}")

# -------------------- Tên máy dùng chung (View Phone / toolclick / Coord Recorder) --------------------
# Cần file device_names.py cạnh toolclick.py. Thiếu file thì dùng tên riêng trong adb_gui_config.json như cũ.
_TC_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
if _TC_DIR not in sys.path:
    sys.path.insert(0, _TC_DIR)
try:
    import device_names as DN
except Exception as _e:
    DN = None
    print(f"[NAMES] Không có device_names.py ({_e}) - dùng tên riêng của toolclick")


class SharedNicknames(dict):
    """Thay cho config_data["nicknames"]: đọc/ghi tên từ file chung device_names.
    Phần dict bên trong vẫn giữ bản sao để lưu vào adb_gui_config.json như cũ."""

    def get(self, serial, default=None):
        name = DN.get_name(serial) if DN else dict.get(self, serial)
        return name if name else default

    def __getitem__(self, serial):
        name = self.get(serial)
        if not name:
            raise KeyError(serial)
        return name

    def __contains__(self, serial):
        return bool(self.get(serial))

    def __setitem__(self, serial, name):
        name = (name or "").strip()
        if DN:
            DN.set_name(serial, name)
        if name:
            dict.__setitem__(self, serial, name)
        else:
            dict.pop(self, serial, None)

    def pop(self, serial, default=None):
        old = self.get(serial)
        if DN:
            DN.set_name(serial, "")
        dict.pop(self, serial, None)
        return old if old else default

    def sync(self, serials):
        """Cập nhật bản sao (để lần save_config sau ghi đúng tên mới)."""
        if not DN:
            return
        for s in serials:
            n = DN.get_name(s)
            if n:
                dict.__setitem__(self, s, n)
            else:
                dict.pop(self, s, None)

# -------------------- Shell & ADB helpers (with retry) --------------------
def run(cmd, timeout=8, retries=1):
    """Chạy lệnh với lock để tránh xung đột."""
    global _ADB_LAST_CALL
    for attempt in range(retries + 1):
        try:
            with _ADB_LOCK:
                now = time.time()
                wait = _ADB_MIN_INTERVAL - (now - _ADB_LAST_CALL)
                if wait > 0:
                    time.sleep(wait)
                _ADB_LAST_CALL = time.time()
                return subprocess.run(
                    shlex.split(cmd) if isinstance(cmd, str) else cmd,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, timeout=timeout,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
        except Exception as e:
            if attempt == retries:
                return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr=str(e))
            time.sleep(0.2)
    return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="max retries")

def diagnose_adb(log_fn=None):
    """Run basic ADB diagnostics and return a summary."""
    lines = []
    # adb version
    r = run(adb_server_prefix() + ["version"], timeout=5, retries=0)
    ver = (r.stdout or r.stderr or "").strip().splitlines()
    lines.append("ADB version: " + (ver[0] if ver else "unknown"))

    # devices raw
    r = run(adb_server_prefix() + ["devices", "-l"], timeout=8, retries=0)
    raw = (r.stdout or "").strip()
    lines.append("adb devices -l:")
    lines.append(raw if raw else "(empty)")

    # server status
    r = run(adb_server_prefix() + ["get-state"], timeout=5, retries=0)
    lines.append("Default get-state: " + (r.stdout or r.stderr or "").strip())

    summary = "\n".join(lines)
    if log_fn:
        for line in lines:
            log_fn("DIAG", line)
    return summary

def connect_wireless(ip_port, log_fn=None):
    """Connect to wireless ADB. ip_port example: 192.168.1.100:5555"""
    if ":" not in ip_port:
        ip_port = ip_port + ":5555"
    r = run(adb_server_prefix() + ["connect", ip_port], timeout=12, retries=1)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    success = "connected" in out.lower() or "already connected" in out.lower()
    if log_fn:
        log_fn(ip_port, f"[WIFI] {out}" if out else ("[WIFI] connected" if success else "[WIFI] failed"))
    return success, out

def disconnect_wireless(ip_port, log_fn=None):
    if ":" not in ip_port:
        ip_port = ip_port + ":5555"
    r = run(adb_server_prefix() + ["disconnect", ip_port], timeout=8, retries=0)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if log_fn:
        log_fn(ip_port, f"[WIFI] disconnect: {out}")
    return out

def enable_tcpip(serial, port=5555, log_fn=None):
    """Switch a USB device to TCP mode (need USB connected once)."""
    r = run(adb_prefix(serial) + ["tcpip", str(port)], timeout=10, retries=0)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if log_fn:
        log_fn(serial, f"[WIFI] tcpip {port}: {out}")
    return "restarting" in out.lower() or r.returncode == 0

# ==================== ADB Optimization ====================
def optimize_adb():
    """Không restart ADB để tránh mất kết nối PhoneWall/Coord."""
    print("[ADB] Bỏ qua restart để không ảnh hưởng PhoneWall/Coord")
    return True

# Giới hạn số lệnh ADB đồng thời - giảm xuống 1 để ổn định
_ADB_LOCK = threading.Semaphore(1)  # Chỉ 1 lệnh tại 1 thời điểm
_ADB_DELAY = 0.2  # Delay sau mỗi lệnh

def adb_safe(serial, args, timeout=5, retries=2):
    """Chạy lệnh ADB an toàn với retry."""
    adb = get_adb_exe()
    for attempt in range(retries + 1):
        with _ADB_LOCK:
            try:
                r = subprocess.run(
                    adb_prefix(serial) + args,
                    timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                time.sleep(_ADB_DELAY)
                if r.returncode == 0:
                    return r
            except subprocess.TimeoutExpired:
                time.sleep(0.5)
            except Exception:
                time.sleep(0.3)
    return subprocess.CompletedProcess(args=args, returncode=1, stdout="", stderr="failed")

def is_device_connected(serial):
    """Kiểm tra thiết bị còn online."""
    try:
        adb = get_adb_exe()
        r = subprocess.run(
            [*adb_prefix(serial), "get-state"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        state = (r.stdout or "").strip()
        return state == "device"
    except Exception:
        return False

def ensure_device_connected(serial, log_fn=None, max_wait=8):
    """Try to restore connection if device dropped."""
    if is_device_connected(serial):
        return True
    if log_fn:
        log_fn(serial, "[CONN] Device disconnected, trying to recover...")
    # Try reconnect
    run(adb_prefix(serial) + ["reconnect"], timeout=8, retries=0)
    time.sleep(1.5)
    for _ in range(max_wait):
        if is_device_connected(serial):
            if log_fn:
                log_fn(serial, "[CONN] Reconnected successfully")
            return True
        time.sleep(1)
    if log_fn:
        log_fn(serial, "[CONN] Failed to reconnect. Check cable / USB debugging.")
    return False

def adb_shell(serial, cmd, retries=1):
    """Chạy lệnh shell."""
    if _scrcpy_input(serial, cmd):
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
    adb = get_adb_exe()
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(
                [*adb_prefix(serial), "shell", cmd],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=6,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            if r.returncode == 0:
                return r
        except Exception:
            pass
        time.sleep(0.1)
    return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="failed")

_LAST_SCREENCAP = {}  # serial -> (timestamp, bytes)

# ==================== Tối ưu chạy nhiều máy (100+) ====================
PERF = {"fast_match": True, "max_capture": 16, "persistent_shell": True, "scrcpy": True}
_CAPTURE_SEM = threading.BoundedSemaphore(PERF["max_capture"])   # số máy được chụp màn hình cùng lúc
_MATCH_SEM = threading.BoundedSemaphore(max(2, os.cpu_count() or 4))  # số phép dò ảnh cùng lúc (= số nhân CPU)
_SEARCH_REGION = {}     # serial -> (x1, y1, x2, y2): vùng tìm ảnh (lệnh REGION)
_GRAY_CACHE = {}        # serial -> (raw_bytes, factor, ảnh xám đã xử lý)  (trước trùng tên với cache kích thước màn hình → lỗi)
_TMPL_CACHE = {}        # (path, mtime, factor) -> template đã xử lý
_TMPL_CACHE_LOCK = threading.Lock()
if OPENCV_AVAILABLE:
    try:
        cv2.setNumThreads(2)   # 100 luồng x nhiều nhân OpenCV = tranh CPU; giới hạn lại
    except Exception:
        pass

def set_perf(fast_match=None, max_capture=None, persistent_shell=None, scrcpy=None):
    global _CAPTURE_SEM
    if scrcpy is not None:
        PERF["scrcpy"] = bool(scrcpy) and _SL is not None
        if _SL is not None:
            _SL.configure(enabled=PERF["scrcpy"])
    if fast_match is not None:
        PERF["fast_match"] = bool(fast_match)
    if persistent_shell is not None:
        PERF["persistent_shell"] = bool(persistent_shell)
    if max_capture is not None:
        n = max(2, min(64, int(max_capture)))
        if n != PERF["max_capture"]:
            PERF["max_capture"] = n
            _CAPTURE_SEM = threading.BoundedSemaphore(n)

def _get_screen_gray(serial, raw, factor):
    """Giải mã + tiền xử lý ảnh màn hình; dùng lại nếu là cùng 1 ảnh chụp."""
    c = _GRAY_CACHE.get(serial)
    if c and c[0] is raw and c[1] == factor:
        return c[2]
    if OPENCV_AVAILABLE:
        arr = np.frombuffer(raw, np.uint8)
        if factor == 0.5:
            img = cv2.imdecode(arr, cv2.IMREAD_REDUCED_GRAYSCALE_2)   # giải mã thẳng ở 1/2: nhanh ~3 lần
        else:
            img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
            if img is not None and factor != 1.0:
                img = cv2.resize(img, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    else:
        from io import BytesIO
        pil = Image.open(BytesIO(raw)).convert("L")
        if factor != 1.0:
            pil = pil.resize((max(1, int(pil.width * factor)), max(1, int(pil.height * factor))))
        img = np.array(pil, dtype=np.uint8)
    if img is None:
        return None
    img = preprocess_for_match(img, use_blur=True, use_clahe=True)
    _GRAY_CACHE[serial] = (raw, factor, img)
    return img

# -------------------- Kết nối nhanh scrcpy --------------------
if _SL is not None:
    _SL.adb_prefix = lambda serial: adb_prefix(serial)
    _SL.real_size = lambda serial: get_screen_size(serial)

_KEYNAMES = {"HOME": 3, "BACK": 4, "CALL": 5, "ENDCALL": 6, "DPAD_UP": 19, "DPAD_DOWN": 20, "DPAD_LEFT": 21,
             "DPAD_RIGHT": 22, "VOLUME_UP": 24, "VOLUME_DOWN": 25, "POWER": 26, "CAMERA": 27, "TAB": 61,
             "SPACE": 62, "ENTER": 66, "DEL": 67, "MENU": 82, "SEARCH": 84, "PAGE_UP": 92, "PAGE_DOWN": 93,
             "ESCAPE": 111, "FORWARD_DEL": 112, "MOVE_HOME": 122, "MOVE_END": 123, "APP_SWITCH": 187,
             "WAKEUP": 224, "SLEEP": 223}
_INPUT_RE = re.compile(r"^\s*input\s+(?:touchscreen\s+)?(tap|swipe|motionevent|keyevent)\s+(.+?)\s*$", re.I)

def _scrcpy_link(serial, wait=0.0):
    if _SL is None or not PERF.get("scrcpy"):
        return None
    try:
        return _SL.get(serial, wait)
    except Exception:
        return None

def _scrcpy_input(serial, cmd):
    """Gửi lệnh 'input tap/swipe/motionevent/keyevent' qua scrcpy. True = đã gửi; False = dùng adb như cũ."""
    if _SL is None or not PERF.get("scrcpy") or not isinstance(cmd, str):
        return False
    m = _INPUT_RE.match(cmd)
    if not m:
        return False
    link = _scrcpy_link(serial)
    if link is None:
        return False
    op, rest = m.group(1).lower(), m.group(2).split()
    try:
        if op == "tap" and len(rest) >= 2:
            return link.tap(float(rest[0]), float(rest[1]))
        if op == "swipe" and len(rest) >= 4:
            dur = int(float(rest[4])) if len(rest) >= 5 else 300
            if len(rest) >= 5 and rest[0] == rest[2] and rest[1] == rest[3]:   # giữ lâu tại chỗ
                return link.tap(float(rest[0]), float(rest[1]), hold=dur / 1000.0)
            return link.swipe(float(rest[0]), float(rest[1]), float(rest[2]), float(rest[3]), dur)
        if op == "motionevent" and len(rest) >= 3:
            act = {"DOWN": _SL.ACTION_DOWN, "UP": _SL.ACTION_UP, "MOVE": _SL.ACTION_MOVE}.get(rest[0].upper())
            if act is None:
                return False
            return link.touch(act, float(rest[1]), float(rest[2]))
        if op == "keyevent" and len(rest) == 1:
            k = rest[0].upper()
            if k.startswith("KEYCODE_"):
                k = k[8:]
            code = int(k) if k.isdigit() else _KEYNAMES.get(k)
            if code is None:
                return False
            return link.key(code)
    except (ValueError, OSError):
        return False
    return False

_POLL_CACHE = {}


def _poll_gap(serial):
    """Khoảng nghỉ giữa 2 lần kiểm tra trong vòng chờ ảnh/màu: có hình scrcpy (lấy khung gần như tức thì)
    → 0,12 giây (bấm sát lúc nút hiện); chỉ có screencap PNG (mỗi lần chụp đã mất 1-3 giây) → 0,4 giây."""
    now = time.time()
    c = _POLL_CACHE.get(serial)
    if c and now - c[0] < 5:
        return c[1]
    gap = 0.4
    link = _scrcpy_link(serial)
    if link is not None:
        try:
            if link.frame() is not None:
                gap = 0.12
        except Exception:
            pass
    _POLL_CACHE[serial] = (now, gap)
    return gap

def _scrcpy_frame(serial):
    """Ảnh màn hình BGR từ luồng scrcpy (đúng cỡ màn hình thật) hoặc None."""
    link = _scrcpy_link(serial, wait=4.0)
    if link is None:
        return None
    try:
        return link.frame()
    except Exception:
        return None

def _get_screen_gray_arr(serial, arr, factor):
    """Như _get_screen_gray nhưng nhận ảnh BGR có sẵn (không phải giải mã PNG)."""
    c = _GRAY_CACHE.get(serial)
    if c and c[0] is arr and c[1] == factor:
        return c[2]
    if OPENCV_AVAILABLE:
        img = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
        if factor != 1.0:
            img = cv2.resize(img, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    else:
        pil = Image.fromarray(arr[:, :, ::-1]).convert("L")
        if factor != 1.0:
            pil = pil.resize((max(1, int(pil.width * factor)), max(1, int(pil.height * factor))))
        img = np.array(pil, dtype=np.uint8)
    img = preprocess_for_match(img, use_blur=True, use_clahe=True)
    _GRAY_CACHE[serial] = (arr, factor, img)
    return img

def _encode_png(arr):
    if OPENCV_AVAILABLE:
        ok, buf = cv2.imencode(".png", arr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        return buf.tobytes() if ok else None
    from io import BytesIO
    b = BytesIO()
    Image.fromarray(arr[:, :, ::-1]).save(b, "PNG", compress_level=1)
    return b.getvalue()

def _get_template_gray(path, factor):
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    key = (path, mtime, factor)
    with _TMPL_CACHE_LOCK:
        t = _TMPL_CACHE.get(key)
    if t is not None:
        return t
    t = _load_gray(path)
    if t is None or t.size == 0:
        return None
    if factor != 1.0:
        w, h = max(1, int(t.shape[1] * factor)), max(1, int(t.shape[0] * factor))
        t = cv2.resize(t, (w, h), interpolation=cv2.INTER_AREA) if OPENCV_AVAILABLE else \
            np.array(Image.fromarray(t).resize((w, h)), dtype=np.uint8)
    t = preprocess_for_match(t, use_blur=True, use_clahe=True)
    with _TMPL_CACHE_LOCK:
        if len(_TMPL_CACHE) > 500:
            _TMPL_CACHE.clear()
        _TMPL_CACHE[key] = t
    return t

class _ShellSession:
    """Giữ 1 'adb shell' mở sẵn cho mỗi máy: gửi lệnh input không phải mở adb.exe mới mỗi lần."""
    def __init__(self, serial):
        self.serial = serial
        self.lock = threading.Lock()
        self.proc = None
        self.q = None
        self.n = 0

    def _ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        self.close()
        self.proc = subprocess.Popen(adb_prefix(self.serial) + ["shell"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     bufsize=0, creationflags=_NOWIN)
        self.q = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc, self.q), daemon=True).start()

    @staticmethod
    def _reader(proc, q):
        try:
            for line in iter(proc.stdout.readline, b""):
                q.put(line)
        except Exception:
            pass
        q.put(None)

    def run(self, cmd, timeout=6):
        with self.lock:
            self._ensure()
            self.n += 1
            mark = f"__TC{self.n}__"
            self.proc.stdin.write(f"{cmd}; echo {mark} $?\n".encode("utf-8"))
            self.proc.stdin.flush()
            deadline = time.time() + timeout
            out = []
            while True:
                remain = deadline - time.time()
                try:
                    if remain <= 0:
                        raise queue.Empty
                    line = self.q.get(timeout=remain)
                except queue.Empty:
                    self.close()
                    raise TimeoutError("shell timeout")
                if line is None:
                    self.close()
                    raise RuntimeError("shell closed")
                text = line.decode("utf-8", "replace").strip()
                if text.startswith(mark):
                    try:
                        rc = int(text.split()[-1])
                    except ValueError:
                        rc = 0
                    return rc, "\n".join(out)
                out.append(text)

    def close(self):
        p, self.proc = self.proc, None
        if p:
            try:
                p.kill()
            except Exception:
                pass

_SHELLS = {}
_SHELLS_LOCK = threading.Lock()

def adb_fast_shell(serial, cmd, retries=1, timeout=6):
    """Như adb_shell nhưng dùng shell mở sẵn (nhanh hơn nhiều khi chạy 100 máy). Lỗi thì quay về adb_shell."""
    if _scrcpy_input(serial, cmd):
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
    if not PERF["persistent_shell"]:
        return adb_shell(serial, cmd, retries=retries)
    with _SHELLS_LOCK:
        sess = _SHELLS.get(serial)
        if sess is None:
            sess = _SHELLS[serial] = _ShellSession(serial)
    try:
        rc, out = sess.run(cmd, timeout)
        return subprocess.CompletedProcess(args=cmd, returncode=rc, stdout=out, stderr="")
    except Exception:
        return adb_shell(serial, cmd, retries=retries)

def close_all_shells():
    if _SL is not None:
        try:
            _SL.close_all()
        except Exception:
            pass
    with _SHELLS_LOCK:
        for sess in _SHELLS.values():
            sess.close()
        _SHELLS.clear()

_SCREENCAP_MIN_INTERVAL = 0.8  # seconds between screencaps per device

def screencap_bytes(serial, timeout=18, retries=3, force_fresh=False):
    """More stable screencap with rate-limit + fallback method."""
    arr = _scrcpy_frame(serial)            # có luồng scrcpy: lấy khung hình mới nhất, không cần chụp
    if arr is not None:
        data = _encode_png(arr)
        if data:
            _LAST_SCREENCAP[serial] = (time.time(), data)
            return data
    now = time.time()
    # Rate limit: reuse recent capture if available
    if not force_fresh and serial in _LAST_SCREENCAP:
        ts, data = _LAST_SCREENCAP[serial]
        if now - ts < _SCREENCAP_MIN_INTERVAL and data and len(data) > 2000:
            return data

    for attempt in range(retries + 1):
        # Chỉ kiểm tra kết nối khi lần trước lỗi (đỡ 1 lệnh adb mỗi lần chụp)
        if attempt > 0 and not is_device_connected(serial):
            if not ensure_device_connected(serial):
                time.sleep(1)
                continue

        # Method 1: exec-out (fast) - giới hạn số máy chụp cùng lúc để không nghẽn USB
        try:
            with _CAPTURE_SEM:
                p = subprocess.run(
                    [*adb_prefix(serial), "exec-out", "screencap", "-p"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                    creationflags=_NOWIN
                )
            if p.returncode == 0 and p.stdout and len(p.stdout) > 2000:
                _LAST_SCREENCAP[serial] = (time.time(), p.stdout)
                return p.stdout
        except Exception:
            pass

        # Method 2: pull via /sdcard (slower but more stable on some devices)
        try:
            tmp = f"/sdcard/adb_cap_{int(time.time()*1000)}.png"
            adb_shell(serial, f"screencap -p {tmp}", retries=1)
            time.sleep(0.3)
            p = subprocess.run(
                [*adb_prefix(serial), "exec-out", "cat", tmp],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                creationflags=_NOWIN
            )
            adb_shell(serial, f"rm -f {tmp}", retries=0)
            if p.returncode == 0 and p.stdout and len(p.stdout) > 2000:
                _LAST_SCREENCAP[serial] = (time.time(), p.stdout)
                return p.stdout
        except Exception:
            pass

        time.sleep(0.6 + attempt * 0.4)

    return None

def hard_reconnect(serial=None, log_fn=None):
    """Không restart ADB để tránh xung đột PhoneWall/Coord."""
    if log_fn:
        log_fn(serial or "ADB", "[CONN] Bỏ qua restart để không xung đột")
    return False

# Global mode: reduce ADB traffic so phone viewer tools don't get disconnected
VIEWER_FRIENDLY = False
VIEWER_DELAY_EXTRA = 0.25  # extra seconds between commands when friendly

def set_viewer_friendly(enabled: bool):
    global VIEWER_FRIENDLY
    VIEWER_FRIENDLY = bool(enabled)
_LOG_LOCK = threading.Lock()

def _csv_path_for(serial):
    safe = "".join(c for c in serial if c.isalnum() or c in ("-", "_"))
    return os.path.join(LOG_DIR, f"{safe}.csv")

def log_csv(serial, row):
    path = _csv_path_for(serial)
    with _LOG_LOCK:
        need_header = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "time","cmd","x","y","x2","y2","w","h","dur","slept_ms","note","status"
            ])
            if need_header:
                writer.writeheader()
            writer.writerow(row)

def now_ts():
    return time.strftime("%Y-%m-%d %H:%M:%S")

# -------------------- Math helpers --------------------
def clamp_int(val, lo, hi):
    try:
        iv = int(str(val))
    except:
        iv = lo
    return max(lo, min(hi, iv))

def rand_uniform_in_rect(x, y, w, h):
    rx = random.randint(x, x + max(0, w))
    ry = random.randint(y, y + max(0, h))
    return rx, ry

def rand_gauss_in_rect(x, y, w, h, mean_bias_x=0.0, mean_bias_y=0.0, sigma=None):
    if w <= 0 or h <= 0:
        return x, y
    mean_x = x + (mean_bias_x + 1.0) * 0.5 * w
    mean_y = y + (mean_bias_y + 1.0) * 0.5 * h
    if sigma is None:
        sigma = min(w, h) / 6.0
    gx = random.gauss(mean_x, float(sigma))
    gy = random.gauss(mean_y, float(sigma))
    gx = int(max(x, min(x + w, round(gx))))
    gy = int(max(y, min(y + h, round(gy))))
    return gx, gy

# -------------------- Screen helpers --------------------
_SCREEN_CACHE = {}
_SCREEN_CACHE_TIME = {}

_DISP_SHARED = {"t": 0.0, "data": {}}


def _share_display(serial, w, h):
    """Ghi kích thước màn hình ToolClick đang dùng cho từng máy → Coord '📐 Kiểm tra độ phân giải' so sánh."""
    try:
        d = _DISP_SHARED["data"]
        old = d.get(serial)
        d[serial] = [int(w), int(h), time.time()]
        if old and old[:2] == [int(w), int(h)] and time.time() - _DISP_SHARED["t"] < 30.0:
            return                                 # không đổi: 30 giây mới ghi lại
        _DISP_SHARED["t"] = time.time()
        p = os.path.join(_shared_dir(), "toolclick_display.json")
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"devices": d, "updated": time.time()}, f)
        os.replace(tmp, p)
    except Exception:
        pass


def get_screen_size(serial, force_refresh=False):
    """Lấy kích thước màn hình. Cache 5 phút."""
    now = time.time()
    if not force_refresh and serial in _SCREEN_CACHE:
        if now - _SCREEN_CACHE_TIME.get(serial, 0) < 300:
            return _SCREEN_CACHE[serial]
    for timeout in (5, 10):                      # nhiều máy cùng hỏi → adb chậm: thử lại 1 lần, chờ lâu hơn
        try:
            r = subprocess.run(
                [*adb_prefix(serial), "shell", "wm", "size"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            out = (r.stdout or "") + (r.stderr or "")
            # Tìm Override size hoặc Physical size
            m = re.search(r"Override size:\s*(\d+)x(\d+)", out)
            if not m:
                m = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                _SCREEN_CACHE[serial] = (w, h)
                _SCREEN_CACHE_TIME[serial] = now
                _share_display(serial, w, h)
                return w, h
        except Exception:
            pass
    # Không đọc được: dùng kích thước đã biết (đúng hơn nhiều so với đoán 1440x2960 → toạ độ x2, bấm ra ngoài màn hình)
    if serial in _SCREEN_CACHE:
        return _SCREEN_CACHE[serial]
    return 1440, 2960  # Default


def forget_display(serial):
    """Máy vừa đổi độ phân giải / hướng (vd View Phone 'Đồng bộ độ phân giải') → quên kích thước cũ,
    mở lại phiên scrcpy theo kích thước mới."""
    _SCREEN_CACHE.pop(serial, None)
    for name in ("_GRAY_CACHE", "_LAST_SCREENCAP"):
        c = globals().get(name)
        if isinstance(c, dict):
            c.pop(serial, None)
    if _SL is not None:
        try:
            _SL.close(serial)
        except Exception:
            pass


def refresh_display(serial):
    """Đọc lại kích thước thật lúc bắt đầu chạy script. Trả về (w, h, đã_đổi?)."""
    old = _SCREEN_CACHE.get(serial)
    w, h = get_screen_size(serial, force_refresh=True)
    changed = bool(old) and tuple(old) != (w, h)
    if changed:
        forget_display(serial)
        _SCREEN_CACHE[serial] = (w, h)
        _SCREEN_CACHE_TIME[serial] = time.time()
    return w, h, changed

# -------------------- Số thứ tự máy (giống View Phone) + hiệu chỉnh theo dòng máy --------------------
def share_scripts_dir(d):
    """Báo thư mục script cho Coord Recorder: Coord xuất script thẳng vào đây (khỏi phải tìm trên Desktop)."""
    try:
        if d and os.path.isdir(d):
            with open(os.path.join(_shared_dir(), "scripts_dir.txt"), "w", encoding="utf-8") as f:
                f.write(os.path.abspath(d))
    except Exception:
        pass

def _shared_dir():
    d = os.environ.get("TOOLCLICK_SHARED_DIR") or os.path.join(os.path.expanduser("~"), "toolclick_shared")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


_ORDER = {"mtime": None, "map": {}}


def pw_order_map():
    """Số thứ tự View Phone (PhoneWall) đang hiện cho từng máy: {serial: số}."""
    p = os.path.join(_shared_dir(), "device_order.json")
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return {}
    if mt != _ORDER["mtime"]:
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            _ORDER["map"] = {str(k): int(v) for k, v in (data.get("order") or {}).items()}
        except Exception:
            pass
        _ORDER["mtime"] = mt
    return _ORDER["map"]


def device_numbers(devs):
    """Đánh số máy y như View Phone. Máy View Phone chưa có số → xếp sau, theo serial
    (không có View Phone thì đánh theo serial — cùng quy tắc View Phone dùng)."""
    m = pw_order_map()
    out = {s: m[s] for s in devs if s in m}
    nxt = max(list(m.values()) + [0]) + 1
    for s in sorted(x for x in devs if x not in out):
        out[s] = nxt
        nxt += 1
    return out


_CALIB = {"mtime": None, "data": {}}
_MODEL = {}


def _calib_path():
    return os.path.join(_shared_dir(), "model_calib.json")


def load_calib():
    p = _calib_path()
    try:
        mt = os.path.getmtime(p)
    except OSError:
        _CALIB.update(mtime=None, data={})
        return {}
    if mt != _CALIB["mtime"]:
        try:
            with open(p, "r", encoding="utf-8") as f:
                _CALIB["data"] = json.load(f) or {}
        except Exception:
            _CALIB["data"] = {}
        _CALIB["mtime"] = mt
    return _CALIB["data"]


def save_calib(data):
    p = _calib_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    _CALIB["mtime"] = None


def device_model(serial):
    if serial not in _MODEL:
        try:
            r = subprocess.run([*adb_prefix(serial), "shell", "getprop", "ro.product.model"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=8,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            _MODEL[serial] = (r.stdout or "").strip()
        except Exception:
            return ""
    return _MODEL[serial]


def calib_for(serial):
    """Hiệu chỉnh của máy: theo đúng máy (đo trực tiếp) → không có thì theo dòng máy (model)."""
    data = load_calib()
    c = (data.get("serial") or {}).get(serial)
    if c is None:
        c = (data.get("model") or {}).get(device_model(serial))
    return c if isinstance(c, dict) else None


def apply_calib(serial, x, y, w, h):
    """Toạ độ (đã quy đổi theo độ phân giải) → bù lệch riêng của dòng máy (tính theo tỉ lệ 0..1)."""
    c = calib_for(serial)
    if not c or w <= 0 or h <= 0:
        return x, y
    nx = c.get("ax", 1.0) * (x / float(w)) + c.get("bx", 0.0)
    ny = c.get("ay", 1.0) * (y / float(h)) + c.get("by", 0.0)
    return nx * w, ny * h


def _screen_gray(serial):
    data = screencap_bytes(serial, force_fresh=True)
    if not data or not OPENCV_AVAILABLE:
        return None
    arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    return arr


def _fit_axis(src, dst):
    """dst ≈ a*src + b, bỏ điểm lệch bất thường. Ít trải rộng → chỉ bù dịch (a = 1)."""
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    keep = np.ones(len(src), bool)
    a, b = 1.0, float(np.median(dst - src))
    for _ in range(3):
        if keep.sum() >= 4 and np.std(src[keep]) > 0.12:
            a, b = np.polyfit(src[keep], dst[keep], 1)
        else:
            a, b = 1.0, float(np.median((dst - src)[keep]))
        res = np.abs(a * src + b - dst)
        lim = max(0.004, 3.0 * float(np.median(res[keep])))
        new = res <= lim
        if new.sum() < 4 or (new == keep).all():
            break
        keep = new
    res = np.abs(a * src + b - dst)[keep]
    return float(a), float(b), float(np.median(res)) if len(res) else 1.0, int(keep.sum())


def measure_calib(ref_serial, tgt_serial):
    """So màn hình máy chuẩn với máy cần chỉnh (đang cùng 1 màn hình): tìm ~24 mảng ảnh của máy chuẩn
    trên máy kia → đo lệch từng vùng → hệ số bù. Trả về (dict | None, thông báo)."""
    if not OPENCV_AVAILABLE:
        return None, "cần OpenCV: pip install opencv-python"
    ra, ta = _screen_gray(ref_serial), _screen_gray(tgt_serial)
    if ra is None or ta is None:
        return None, "không chụp được màn hình"
    W = 540                                              # làm trên ảnh thu nhỏ cho nhanh, tính theo tỉ lệ
    ref = cv2.resize(ra, (W, int(ra.shape[0] * W / ra.shape[1])), interpolation=cv2.INTER_AREA)
    tgt = cv2.resize(ta, (W, int(ta.shape[0] * W / ta.shape[1])), interpolation=cv2.INTER_AREA)
    if (ra.shape[1] > ra.shape[0]) != (ta.shape[1] > ta.shape[0]):
        return None, "2 máy đang khác hướng (1 dọc, 1 ngang) → khoá dọc trước"
    H1, H2 = ref.shape[0], tgt.shape[0]
    pw, ph = W // 10, max(16, H1 // 22)
    pairs = []
    for gy in range(1, 9):
        for gx in range(1, 4):
            cx, cy = int(W * gx / 4), int(H1 * gy / 9)
            patch = ref[cy - ph:cy + ph, cx - pw:cx + pw]
            if patch.shape[0] < 2 * ph or patch.shape[1] < 2 * pw or float(patch.std()) < 14:
                continue                                 # vùng trơn (nền trống) không đo được
            sx0, sx1 = max(0, cx - pw - W // 8), min(W, cx + pw + W // 8)
            sy0, sy1 = max(0, cy - ph - H2 // 7), min(H2, cy + ph + H2 // 7)
            area = tgt[sy0:sy1, sx0:sx1]
            if area.shape[0] < patch.shape[0] or area.shape[1] < patch.shape[1]:
                continue
            res = cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score < 0.85:
                continue
            tx, ty = sx0 + loc[0] + pw, sy0 + loc[1] + ph
            pairs.append((cx / W, cy / H1, tx / W, ty / H2))
    if len(pairs) < 5:
        return None, f"chỉ khớp {len(pairs)} vùng → 2 máy không cùng màn hình / màn hình quá trống"
    ax, bx, ex, nx = _fit_axis([p[0] for p in pairs], [p[2] for p in pairs])
    ay, by, ey, ny = _fit_axis([p[1] for p in pairs], [p[3] for p in pairs])
    c = {"ax": round(ax, 5), "bx": round(bx, 5), "ay": round(ay, 5), "by": round(by, 5),
         "points": min(nx, ny), "ref": ref_serial, "at": time.strftime("%Y-%m-%d %H:%M")}
    h_px = ta.shape[0]
    w_px = ta.shape[1]
    dx = (ax * 0.5 + bx - 0.5) * w_px
    dy = (ay * 0.5 + by - 0.5) * h_px
    err = max(ex * w_px, ey * h_px)
    msg = f"lệch giữa màn hình dx={dx:+.0f}px dy={dy:+.0f}px, đo {c['points']} vùng, sai số ~{err:.0f}px"
    if abs(ax - 1) > 0.12 or abs(ay - 1) > 0.12 or abs(bx) > 0.15 or abs(by) > 0.15 or err > 0.02 * h_px:
        return None, msg + " → KHÔNG lưu (khác nhau quá nhiều: khác màn hình / khác bố cục app)"
    return c, msg


# -------------------- Coordinate scaling --------------------
_BASE_RESOLUTION = (1080, 1920)
_SCALE_MODE = "fit"  # fit | fill | stretch

def set_base_resolution(w, h):
    global _BASE_RESOLUTION
    _BASE_RESOLUTION = (w, h)

def set_scale_mode(mode):
    global _SCALE_MODE
    if mode in ("fit", "fill", "stretch"):
        _SCALE_MODE = mode

# Độ phân giải các máy Samsung
DEVICE_RESOLUTIONS = {
    "SM-G965F": (1440, 2960),  # S9+
    "SM-G965U": (1440, 2960),  # S9+
    "SM-G975F": (1440, 3040),  # S10+
    "SM-G977N": (1440, 3040),  # S10 5G
    "SM-N960F": (1440, 2960),  # Note 9
    "SM-N960N": (1440, 2960),  # Note 9
    "SM-N975F": (1440, 3040),  # Note 10+
    "SM-G960F": (1440, 2960),  # S9
    "SM-G973F": (1440, 3040),  # S10
}

def get_device_resolution(serial):
    """Lấy độ phân giải thiết bị."""
    try:
        adb = get_adb_exe()
        r = subprocess.run(
            [*adb_prefix(serial), "shell", "wm", "size"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        import re
        m = re.search(r"(\d+)x(\d+)", r.stdout or "")
        if m:
            return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return 1440, 2960  # Default S9+

def scale_between_devices(x, y, from_res, to_res):
    """Chuyển đổi tọa độ giữa 2 độ phân giải."""
    fw, fh = from_res
    tw, th = to_res
    if fw <= 0 or fh <= 0:
        return x, y
    sx = x * tw / fw
    sy = y * th / fh
    return int(sx), int(sy)

# Stop flag cho tất cả script
_STOP_ALL = threading.Event()

def should_stop():
    return _STOP_ALL.is_set()

_AUTO_SCALE = False
_SOURCE_RES = (1440, 3040)

def set_auto_scale(enabled, source_w=1440, source_h=3040):
    global _AUTO_SCALE, _SOURCE_RES
    _AUTO_SCALE = enabled
    _SOURCE_RES = (source_w, source_h)

# Độ phân giải lúc GHI script (đọc từ dòng '# Screen: WxH' do Coord xuất). Mỗi luồng máy 1 giá trị.
_TL = threading.local()
_SCREEN_HDR = re.compile(r"^#\s*(?:Screen|RES|Resolution)\s*[:=]?\s*(\d{3,5})\s*[xX×]\s*(\d{3,5})")

def script_res_from_lines(lines):
    for raw in lines[:15]:
        m = _SCREEN_HDR.match(raw.strip())
        if m:
            return int(m.group(1)), int(m.group(2))
    return None

def set_script_res(res):
    _TL.src = tuple(res) if res else None

def _script_src(serial):
    """(sw, sh) của script nếu KHÁC màn hình máy (đã xoay cùng chiều), ngược lại None."""
    src = getattr(_TL, "src", None)
    if not src:
        return None
    dw, dh = get_screen_size(serial)
    sw, sh = src
    if (sw > sh) != (dw > dh):
        sw, sh = sh, sw
    return None if (sw, sh) == (dw, dh) else (sw, sh)

def _adapt_xy(serial, x, y):
    """Toạ độ trong script → toạ độ thật của máy.
    Ưu tiên độ phân giải ghi trong script ('# Screen: WxH'); không có thì theo ô Scale + Res như cũ."""
    dw, dh = get_screen_size(serial)
    src = _script_src(serial)
    if src:
        x, y = x * dw / float(src[0]), y * dh / float(src[1])
    elif getattr(_TL, "src", None) is None and _AUTO_SCALE and (dw, dh) != _SOURCE_RES:
        x, y = scale_between_devices(x, y, _SOURCE_RES, (dw, dh))
    if not getattr(_TL, "no_calib", False):           # script của Coord: toạ độ đã đúng, không bù thêm
        try:
            x, y = apply_calib(serial, x, y, dw, dh)  # bù lệch riêng của dòng máy (S9 / S9+ / Note 8...)
        except Exception:
            pass
    return max(0, min(dw - 1, int(round(x)))), max(0, min(dh - 1, int(round(y))))

def _template_ratio(serial):
    """Ảnh mẫu chụp ở độ phân giải script → thu/phóng theo màn hình máy."""
    src = _script_src(serial)
    if not src:
        return 1.0
    dw, _ = get_screen_size(serial)
    return dw / float(src[0])

def scale_coord_device(serial, x, y):
    """Quy đổi toạ độ script → máy (dùng chung 1 quy tắc cho mọi lệnh)."""
    return _adapt_xy(serial, x, y)

def _scale_coord_device_old(serial, x, y):
    """
    Scale tọa độ theo chế độ:
    - fit: giữ tỷ lệ, căn giữa (có thể có viền)
    - fill: giữ tỷ lệ, phủ kín (có thể cắt mép)
    - stretch: kéo giãn theo từng cạnh (không giữ tỷ lệ)
    """
    dw, dh = get_screen_size(serial)
    bw, bh = _BASE_RESOLUTION
    if bw <= 0 or bh <= 0:
        return x, y

    scale_w = dw / bw
    scale_h = dh / bh

    if _SCALE_MODE == "stretch":
        # Kéo giãn theo từng cạnh
        return int(x * scale_w), int(y * scale_h)

    elif _SCALE_MODE == "fill":
        # Phủ kín: scale theo cạnh dài hơn, cắt mép
        scale = max(scale_w, scale_h)
        sx = x * scale
        sy = y * scale
        offset_x = (dw - bw * scale) / 2
        offset_y = (dh - bh * scale) / 2
        rx = int(sx + offset_x)
        ry = int(sy + offset_y)
        # Clamp vào màn hình
        return max(0, min(dw - 1, rx)), max(0, min(dh - 1, ry))

    else:  # fit
        # Giữ tỷ lệ: scale theo cạnh ngắn hơn, căn giữa
        scale = min(scale_w, scale_h)
        sx = x * scale
        sy = y * scale
        offset_x = (dw - bw * scale) / 2
        offset_y = (dh - bh * scale) / 2
        return int(sx + offset_x), int(sy + offset_y)

def scale_coords_list(serial, coords):
    """Scale danh sách tọa độ [(x,y), ...]."""
    return [scale_coord_device(serial, x, y) for x, y in coords]

def rand_point_screen(serial, margin=0):
    w, h = get_screen_size(serial)
    x = random.randint(max(0, margin), max(0, w - 1 - margin))
    y = random.randint(max(0, margin), max(0, h - 1 - margin))
    return x, y

# -------------------- Fast Template Matching --------------------
def _load_gray(path):
    if OPENCV_AVAILABLE:
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is not None:
            return img
    # fallback
    img = Image.open(path).convert("L")
    return np.array(img, dtype=np.uint8)

def resolve_template_path(path, base_dir=None):
    """Tìm file template: thử đường dẫn gốc, rồi relative theo base_dir, rồi theo thư mục script."""
    if not path:
        return None
    # Thử nguyên path
    if os.path.isfile(path):
        return os.path.abspath(path)
    # Thử relative theo base_dir (thư mục file .txt đang chạy)
    if base_dir:
        cand = os.path.join(base_dir, path)
        if os.path.isfile(cand):
            return os.path.abspath(cand)
        # Thử chỉ tên file trong base_dir/templates
        cand2 = os.path.join(base_dir, "templates", os.path.basename(path))
        if os.path.isfile(cand2):
            return os.path.abspath(cand2)
    # Thử relative theo thư mục hiện tại
    if os.path.isfile(os.path.abspath(path)):
        return os.path.abspath(path)
    # Thử templates/ cạnh file toolclick
    script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
    cand3 = os.path.join(script_dir, "templates", os.path.basename(path))
    if os.path.isfile(cand3):
        return os.path.abspath(cand3)
    return path  # trả về nguyên để báo lỗi rõ

def pick_random_point_in_template(cx, cy, tw, th, margin=0.15):
    """
    Chia template thành lưới và chọn 1 điểm random.
    margin: tỉ lệ lề bỏ qua (0.15 = bỏ 15% mỗi cạnh).
    Trả về (rx, ry) trong vùng template.
    """
    if not tw or not th:
        # Không có kích thước → offset nhỏ quanh tâm
        return cx + random.randint(-8, 8), cy + random.randint(-8, 8)
    # Vùng an toàn (bỏ lề)
    safe_w = int(tw * (1 - 2 * margin))
    safe_h = int(th * (1 - 2 * margin))
    if safe_w < 4:
        safe_w = tw
    if safe_h < 4:
        safe_h = th
    # Chia thành lưới 3x3 hoặc 4x4 tùy kích thước
    cols = 3 if safe_w < 80 else 4
    rows = 3 if safe_h < 60 else 4
    cell_w = safe_w // cols
    cell_h = safe_h // rows
    # Chọn ô random
    col = random.randint(0, cols - 1)
    row = random.randint(0, rows - 1)
    # Điểm random trong ô
    left = cx - safe_w // 2
    top = cy - safe_h // 2
    rx = left + col * cell_w + random.randint(2, max(2, cell_w - 2))
    ry = top + row * cell_h + random.randint(2, max(2, cell_h - 2))
    return int(rx), int(ry)

# -------------------- Lightweight Vision (optional ONNX / improved matching) --------------------
VISION_MODEL_PATH = None  # Đặt đường dẫn .onnx nếu có model nhẹ (YOLO-nano, MobileNet-SSD...)

def find_with_vision_model(serial, template_path, min_score=0.6, base_dir=None):
    """
    Thử dùng Vision model nhẹ nếu có.
    Hiện tại fallback về template matching cải tiến (multi-scale + features).
    Để dùng model thật: cài onnxruntime và đặt VISION_MODEL_PATH.
    """
    # TODO: Nếu có onnxruntime và model, load và inference ở đây
    # Hiện tại dùng template matching đã tối ưu làm baseline
    return find_template_on_screen(serial, template_path, min_score, base_dir=base_dir)

def _mask_path(path):
    """Mặt nạ của ảnh mẫu: cùng tên + '.mask.png' (trắng = so, đen = bỏ qua phần hình động)."""
    return os.path.splitext(path)[0] + ".mask.png"


_MASK_CACHE = {}


def _get_mask(path, shape):
    """Mặt nạ đã thu về đúng cỡ ảnh mẫu (h, w) hoặc None (không có / còn quá ít phần đứng yên)."""
    if not OPENCV_AVAILABLE or not path:
        return None
    mp = _mask_path(path)
    try:
        mt = os.path.getmtime(mp)
    except OSError:
        return None
    key = (mp, mt, tuple(shape[:2]))
    m = _MASK_CACHE.get(key)
    if m is None:
        try:
            m0 = cv2.imdecode(np.fromfile(mp, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        except Exception:
            m0 = None
        if m0 is None:
            return None
        m = cv2.resize(m0, (int(shape[1]), int(shape[0])), interpolation=cv2.INTER_NEAREST)
        m = np.where(m > 127, 255, 0).astype(np.uint8)
        if len(_MASK_CACHE) > 300:
            _MASK_CACHE.clear()
        _MASK_CACHE[key] = m
    return m if (m > 0).mean() >= 0.15 else None


def _edges(g):
    """Ảnh xám → ảnh đường viền (làm mềm cho dễ khớp): bỏ qua màu / độ sáng, chỉ so hình dạng."""
    e = cv2.Canny(cv2.GaussianBlur(g, (3, 3), 0), 50, 150)
    e = cv2.dilate(e, np.ones((3, 3), np.uint8), iterations=1)
    return cv2.GaussianBlur(e, (5, 5), 0)


def _match_one(screen, t, mask=None):
    """cv2.matchTemplate (có mặt nạ nếu có) → (điểm, vị trí)."""
    if mask is not None and mask.shape == t.shape:
        try:
            res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED, mask=mask)
            res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
            _, mv, _, ml = cv2.minMaxLoc(res)
            return min(1.0, float(mv)), ml
        except Exception:
            pass                                       # OpenCV cũ không hỗ trợ → so không mặt nạ
    res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED)
    res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
    _, mv, _, ml = cv2.minMaxLoc(res)
    return float(mv), ml


def find_template_on_screen(serial, template_path, min_score=0.6, scale_min=0.8, scale_max=1.25, num_scales=7, base_dir=None,
                            fresh=False):
    """Fast template matching. Returns (cx, cy, score, tw, th) or (None, None, best_score, None, None)"""
    template_path = resolve_template_path(template_path, base_dir)
    if not PIL_AVAILABLE and not OPENCV_AVAILABLE:
        return None, None, 0.0, None, None
    if not template_path or not os.path.isfile(template_path):
        raise FileNotFoundError(f"Không tìm thấy template: {template_path}")

    fast = PERF["fast_match"]
    factor = 0.5 if fast else 1.0
    arr = _scrcpy_frame(serial)
    if arr is not None:
        screen = _get_screen_gray_arr(serial, arr, factor)
    else:
        raw = screencap_bytes(serial, force_fresh=fresh)
        if not raw:
            return None, None, 0.0, None, None
        screen = _get_screen_gray(serial, raw, factor)
    tmpl = _get_template_gray(template_path, factor * _template_ratio(serial))
    if screen is None or tmpl is None:
        return None, None, 0.0, None, None
    tmask = _get_mask(template_path, tmpl.shape)

    # Chỉ tìm trong vùng REGION (nếu có)
    ox = oy = 0
    region = _SEARCH_REGION.get(serial)
    if region:
        x1, y1, x2, y2 = (int(v * factor) for v in region)
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(screen.shape[1], x2), min(screen.shape[0], y2)
        if x2 - x1 >= tmpl.shape[1] and y2 - y1 >= tmpl.shape[0]:
            screen = screen[y1:y2, x1:x2]
            ox, oy = x1, y1

    if getattr(_TL, "edge", False) and OPENCV_AVAILABLE:     # EDGE: so đường viền thay cho màu/độ sáng
        try:
            screen, tmpl = _edges(screen), _edges(tmpl)
        except Exception:
            pass

    best_score = -1.0
    best_loc = None
    best_size = None

    # Chế độ nhanh: các máy cùng mật độ điểm ảnh -> chỉ cần tỉ lệ 1.0
    forced = getattr(_TL, "scale", None)              # SCALE= của lệnh: luôn thử nhiều cỡ, kể cả chế độ nhanh
    scales = [1.0] if (fast and not forced) else np.linspace(scale_min, scale_max, max(1, num_scales))
    with _MATCH_SEM:
        for sc in scales:
            m = tmask
            if abs(sc - 1.0) < 1e-3:
                t = tmpl
            else:
                tw_, th_ = max(1, int(tmpl.shape[1] * sc)), max(1, int(tmpl.shape[0] * sc))
                if OPENCV_AVAILABLE:
                    t = cv2.resize(tmpl, (tw_, th_), interpolation=cv2.INTER_AREA)
                    if tmask is not None:
                        m = cv2.resize(tmask, (tw_, th_), interpolation=cv2.INTER_NEAREST)
                else:
                    t = np.array(Image.fromarray(tmpl).resize((tw_, th_)), dtype=np.uint8)
            th, tw = t.shape[0], t.shape[1]
            if th > screen.shape[0] or tw > screen.shape[1]:
                continue
            if OPENCV_AVAILABLE:
                score, loc = _match_one(screen, t, m)
            else:
                score, loc = _numpy_match(t, screen)
                if score is None:
                    continue
            if score > best_score:
                best_score, best_loc, best_size = score, loc, (tw, th)

    if best_score >= float(min_score) and best_loc is not None:
        # Đổi về tọa độ màn hình thật
        tw_real = int(round(best_size[0] / factor))
        th_real = int(round(best_size[1] / factor))
        cx = int(round((best_loc[0] + ox) / factor)) + tw_real // 2
        cy = int(round((best_loc[1] + oy) / factor)) + th_real // 2
        return cx, cy, best_score, tw_real, th_real
    return None, None, best_score if best_score > 0 else 0.0, None, None

def apply_gaussian_blur(img, kernel_size=3):
    """Áp dụng Gaussian blur để giảm nhiễu, tăng độ chính xác match."""
    if not OPENCV_AVAILABLE:
        return img
    if kernel_size % 2 == 0:
        kernel_size += 1
    return cv2.GaussianBlur(img, (kernel_size, kernel_size), 0)

def apply_clahe(img):
    """Tăng contrast bằng CLAHE (Contrast Limited Adaptive Histogram Equalization)."""
    if not OPENCV_AVAILABLE:
        return img
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(img)

def sift_match(screen, template, min_matches=10):
    """Match bằng SIFT features (chịu scale/rotation tốt hơn)."""
    if not OPENCV_AVAILABLE:
        return None, None, 0
    try:
        sift = cv2.SIFT_create()
        kp1, des1 = sift.detectAndCompute(template, None)
        kp2, des2 = sift.detectAndCompute(screen, None)
        if des1 is None or des2 is None or len(kp1) < 4:
            return None, None, 0
        # FLANN matcher
        index_params = dict(algorithm=1, trees=5)
        search_params = dict(checks=50)
        flann = cv2.FlannBasedMatcher(index_params, search_params)
        matches = flann.knnMatch(des1, des2, k=2)
        # Lowe's ratio test
        good = []
        for m, n in matches:
            if m.distance < 0.7 * n.distance:
                good.append(m)
        if len(good) < min_matches:
            return None, None, len(good)
        # Tìm vị trí trung tâm
        src_pts = np.float32([kp1[m.queryIdx].pt for m in good])
        dst_pts = np.float32([kp2[m.trainIdx].pt for m in good])
        cx = int(np.mean(dst_pts[:, 0]))
        cy = int(np.mean(dst_pts[:, 1]))
        score = len(good) / max(len(kp1), 1)
        return cx, cy, score
    except Exception:
        return None, None, 0

def match_template_smart(screen, template, min_score=0.7, use_sift=True):
    """Match thông minh: thử template matching trước, fallback SIFT."""
    # Tiền xử lý
    screen_p = preprocess_for_match(screen)
    tmpl_p = preprocess_for_match(template)
    # Template matching
    if OPENCV_AVAILABLE:
        res = cv2.matchTemplate(screen_p, tmpl_p, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val >= min_score:
            h, w = template.shape[:2]
            cx = max_loc[0] + w // 2
            cy = max_loc[1] + h // 2
            return cx, cy, max_val, "template"
    # Fallback SIFT
    if use_sift:
        cx, cy, score = sift_match(screen, template)
        if cx is not None and score > 0.1:
            return cx, cy, score, "sift"
    return None, None, 0, None

def rotate_template(img, angle):
    """Xoay template theo góc (độ)."""
    if not OPENCV_AVAILABLE or angle == 0:
        return img
    h, w = img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)

def match_with_rotation(screen, template, angles=None, min_score=0.7):
    """Match template với nhiều góc xoay."""
    if angles is None:
        angles = [0, -5, 5, -10, 10]  # Góc nhỏ thường gặp
    best_score = -1
    best_loc = None
    best_angle = 0
    best_size = None
    for angle in angles:
        rotated = rotate_template(template, angle)
        if OPENCV_AVAILABLE:
            res = cv2.matchTemplate(screen, rotated, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            if max_val > best_score:
                best_score = max_val
                best_loc = max_loc
                best_angle = angle
                best_size = (rotated.shape[1], rotated.shape[0])
    return best_loc, best_score, best_angle, best_size

def preprocess_for_match(img, use_blur=True, use_clahe=True):
    """Tiền xử lý ảnh: CLAHE + Gaussian blur."""
    result = img
    if use_clahe and OPENCV_AVAILABLE:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        result = clahe.apply(result)
    if use_blur and OPENCV_AVAILABLE:
        result = cv2.GaussianBlur(result, (3, 3), 0)
    return result

def _numpy_match(template, image):
    """Simple but reasonably fast NumPy correlation for fallback."""
    try:
        th, tw = template.shape
        ih, iw = image.shape
        if th > ih or tw > iw:
            return None, None
        # Use a coarser search for speed when no OpenCV
        step = max(2, min(th, tw) // 8)
        best_s = -1
        best_xy = (0, 0)
        t_norm = template.astype(np.float32)
        t_norm -= t_norm.mean()
        t_std = t_norm.std()
        if t_std < 1e-6:
            return None, None
        for y in range(0, ih - th + 1, step):
            for x in range(0, iw - tw + 1, step):
                patch = image[y:y+th, x:x+tw].astype(np.float32)
                p = patch - patch.mean()
                p_std = p.std()
                if p_std < 1e-6:
                    continue
                corr = (p * t_norm).sum() / (p_std * t_std * th * tw)
                if corr > best_s:
                    best_s = corr
                    best_xy = (x, y)
        return float(best_s), best_xy
    except:
        return None, None

# -------------------- Minitouch support --------------------
_MINITOUCH_PROCS = {}  # serial -> subprocess

def _minitouch_available(serial):
    """Kiểm tra minitouch đã có trên device chưa."""
    r = adb_shell(serial, "ls /data/local/tmp/minitouch", retries=0)
    return r.returncode == 0 and "No such" not in (r.stdout or "") + (r.stderr or "")

def start_minitouch(serial, log_fn=None):
    """Khởi động minitouch trên device (nếu có binary)."""
    if serial in _MINITOUCH_PROCS and _MINITOUCH_PROCS[serial].poll() is None:
        return True
    if not _minitouch_available(serial):
        if log_fn:
            log_fn(serial, "[MINITOUCH] Chưa có binary. Push minitouch vào /data/local/tmp/")
        return False
    try:
        # Forward port
        run(adb_prefix(serial) + ["forward", "tcp:1111", "localabstract:minitouch"], timeout=5, retries=0)
        # Start minitouch
        proc = subprocess.Popen(
            [*adb_prefix(serial), "shell", "/data/local/tmp/minitouch"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _MINITOUCH_PROCS[serial] = proc
        time.sleep(0.5)
        if log_fn:
            log_fn(serial, "[MINITOUCH] Đã khởi động")
        return True
    except Exception as e:
        if log_fn:
            log_fn(serial, f"[MINITOUCH] Lỗi start: {e}")
        return False

def minitouch_tap(serial, x, y, duration_ms=80):
    """Gửi tap qua minitouch (chính xác hơn input tap)."""
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect(("127.0.0.1", 1111))
        # Protocol: d contact x y pressure \n c \n
        # pressure 50-100 cho tap thường
        pressure = random.randint(40, 80)
        s.sendall(f"d 0 {x} {y} {pressure}\nc\n".encode())
        time.sleep(duration_ms / 1000.0)
        s.sendall(f"u 0\nc\n".encode())
        s.close()
        return True
    except Exception:
        return False

def minitouch_swipe(serial, points, duration_ms=400):
    """Swipe qua nhiều điểm bằng minitouch."""
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(3)
        s.connect(("127.0.0.1", 1111))
        if not points:
            s.close()
            return False
        pressure = random.randint(40, 70)
        x0, y0 = points[0]
        s.sendall(f"d 0 {x0} {y0} {pressure}\nc\n".encode())
        step = max(0.005, (duration_ms / 1000.0) / max(1, len(points)))
        for px, py in points[1:]:
            time.sleep(step * random.uniform(0.8, 1.2))
            s.sendall(f"m 0 {px} {py} {pressure}\nc\n".encode())
        s.sendall("u 0\nc\n".encode())
        s.close()
        return True
    except Exception:
        return False

# -------------------- Touch area config --------------------
_TOUCH_AREA = 8  # Bán kính diện tích tiếp xúc (px)

def set_touch_area(radius):
    global _TOUCH_AREA
    _TOUCH_AREA = max(1, min(30, int(radius)))

def get_touch_area():
    return _TOUCH_AREA

def log_touch_sequence(serial, points, durations, note=""):
    """Ghi log chi tiết thao tác để sau này fine-tune / behavior cloning."""
    path = os.path.join(LOG_DIR, f"touch_log_{serial[:8]}.jsonl")
    try:
        entry = {
            "time": now_ts(),
            "serial": serial,
            "points": points,
            "durations_ms": durations,
            "note": note
        }
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass

# -------------------- Minitouch Socket Manager --------------------
_minitouch_sockets = {}  # serial -> socket
_minitouch_ports = {}    # serial -> port
_device_profiles = {}    # serial -> profile (speed, hand, curve)

def get_device_profile(serial):
    """Lấy hoặc tạo profile cho máy."""
    if serial not in _device_profiles:
        _device_profiles[serial] = {
            "speed": random.uniform(0.85, 1.15),
            "hand": random.choice([-1, 1]),  # -1 trái, 1 phải
            "curve": random.uniform(0.2, 0.5),
            "base_delay": random.uniform(0.25, 0.45),
        }
    return _device_profiles[serial]

def get_minitouch_socket(serial):
    """Lấy socket minitouch cho máy. Tạo mới nếu chưa có."""
    if serial in _minitouch_sockets:
        return _minitouch_sockets[serial]
    # Tìm port
    idx = list(_minitouch_ports.keys()).index(serial) if serial in _minitouch_ports else len(_minitouch_ports)
    port = 1111 + idx
    _minitouch_ports[serial] = port
    try:
        # Forward port
        subprocess.run([*adb_prefix(serial), "forward", f"tcp:{port}", "localabstract:minitouch"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Kết nối
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        sock.connect(("127.0.0.1", port))
        # Đọc header
        sock.recv(256)
        _minitouch_sockets[serial] = sock
        return sock
    except Exception:
        return None

def minitouch_gesture(serial, points, pressures=None, durations=None):
    """Gửi gesture qua minitouch socket. points = [(x,y), ...]."""
    sock = get_minitouch_socket(serial)
    if not sock:
        return False
    try:
        n = len(points)
        pressures = pressures or [50] * n
        durations = durations or [10] * n
        cmds = []
        for i, ((x, y), p, d) in enumerate(zip(points, pressures, durations)):
            if i == 0:
                cmds.append(f"d 0 {x} {y} {p}\n")
            else:
                cmds.append(f"m 0 {x} {y} {p}\n")
            cmds.append(f"w {d}\n")
        cmds.append("u 0\n")
        cmds.append("c\n")
        sock.sendall("".join(cmds).encode())
        return True
    except Exception:
        # Socket lỗi, xóa để tạo lại
        _minitouch_sockets.pop(serial, None)
        return False

def human_tap_v2(serial, x, y, log_fn=None):
    """Tap qua minitouch hoặc fallback."""
    profile = get_device_profile(serial)
    # Scale tọa độ
    sx, sy = scale_coord_device(serial, x, y)
    # Offset nhẹ
    ox = random.randint(-8, 8) + int(profile["hand"] * 3)
    oy = random.randint(-6, 6)
    tx, ty = sx + ox, sy + oy
    # Thời gian giữ
    hold = int(random.uniform(50, 140) / profile["speed"])
    # Micro moves
    points = [(tx, ty)]
    for _ in range(random.randint(2, 4)):
        mx = tx + random.randint(-3, 3)
        my = ty + random.randint(-3, 3)
        points.append((mx, my))
    pressures = [30 + i * 10 for i in range(len(points))]
    durations = [hold // len(points)] * len(points)
    # Thử minitouch
    if minitouch_gesture(serial, points, pressures, durations):
        if log_fn:
            log_fn(serial, f"TAP minitouch ({x},{y})→({tx},{ty})")
        return True
    # Fallback input
    try:
        adb_fast_shell(serial, f"input tap {tx} {ty}")
        if log_fn:
            log_fn(serial, f"TAP input ({x},{y})→({tx},{ty})")
        return True
    except Exception:
        return False

def session_delay(serial, action_type="tap"):
    """Delay theo phiên, log-normal."""
    profile = get_device_profile(serial)
    base = profile["base_delay"]
    if action_type == "tap":
        delay = random.lognormvariate(math.log(base), 0.3)
        delay = max(0.15, min(1.5, delay))
    elif action_type == "screen_change":
        delay = random.lognormvariate(math.log(0.7), 0.4)
        delay = max(0.4, min(2.0, delay))
    elif action_type == "pause":
        delay = random.uniform(2.0, 6.0)
    else:
        delay = base
    time.sleep(delay / profile["speed"])

def human_tap(serial, x, y, log_fn=None, area=None):
    """
    Mô phỏng tap gần giống người thật:
    - Lệch nhẹ 3-15 px mỗi lần
    - Thời gian giữ 30-200 ms
    - Micro-movement
    - Diện tích tiếp xúc (area = bán kính)
    """
    w, h = get_screen_size(serial)
    touch_r = area if area else _TOUCH_AREA

    # Hesitation
    if random.random() < 0.15:
        time.sleep(random.uniform(0.15, 0.3))
    else:
        time.sleep(random.uniform(0.03, 0.1))

    # Offset trong diện tích tiếp xúc
    offset = random.randint(2, max(3, touch_r))
    angle = random.uniform(0, 2 * math.pi)
    ox = int(math.cos(angle) * offset)
    oy = int(math.sin(angle) * offset)
    tx = max(0, min(w - 1, x + ox))
    ty = max(0, min(h - 1, y + oy))

    # Thời gian giữ
    hold_ms = random.randint(40, 180)

    # Micro-movement trong diện tích
    micro_moves = []
    for _ in range(random.randint(1, 2)):
        mx = tx + random.randint(-touch_r//2, touch_r//2)
        my = ty + random.randint(-touch_r//2, touch_r//2)
        mx = max(0, min(w - 1, mx))
        my = max(0, min(h - 1, my))
        micro_moves.append((mx, my))

    try:
        adb_fast_shell(serial, f"input motionevent DOWN {tx} {ty}")
        time.sleep(hold_ms / 1000.0 * 0.3)
        for mx, my in micro_moves:
            adb_fast_shell(serial, f"input motionevent MOVE {mx} {my}")
            time.sleep(random.uniform(0.005, 0.015))
        time.sleep(hold_ms / 1000.0 * 0.4)
        ux, uy = micro_moves[-1] if micro_moves else (tx, ty)
        adb_fast_shell(serial, f"input motionevent UP {ux} {uy}")
        if log_fn:
            log_fn(serial, f"TAP ({x},{y})→({tx},{ty}) area={touch_r} hold={hold_ms}ms")
        # Log cho behavior cloning
        log_touch_sequence(serial, [(tx, ty)] + micro_moves, [hold_ms], "tap")
        return True
    except Exception:
        adb_fast_shell(serial, f"input tap {tx} {ty}")
        return False

# -------------------- Human-like curved swipe --------------------
def _bezier_points(p0, p1, p2, p3, n=12):
    """Cubic Bezier curve points for natural swipe path."""
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u**3*p0[0] + 3*u**2*t*p1[0] + 3*u*t**2*p2[0] + t**3*p3[0]
        y = u**3*p0[1] + 3*u**2*t*p1[1] + 3*u*t**2*p2[1] + t**3*p3[1]
        pts.append((int(x), int(y)))
    return pts

# -------------------- Trajectory Model (Gaussian-like smooth path) --------------------
def generate_smooth_trajectory(x1, y1, x2, y2, steps=12, smoothness=0.3):
    """
    Sinh đường đi mượt giống Gaussian Process / human swipe.
    Dùng nội suy + noise có tương quan (không hoàn toàn độc lập).
    """
    points = []
    dx, dy = x2 - x1, y2 - y1
    dist = max(1.0, math.hypot(dx, dy))
    # Control noise có tương quan
    noise_scale = dist * smoothness * 0.15
    prev_nx, prev_ny = 0.0, 0.0
    for i in range(steps + 1):
        t = i / steps
        # Ease in-out
        ease = t * t * (3 - 2 * t)
        bx = x1 + dx * ease
        by = y1 + dy * ease
        # Correlated noise (AR-like)
        nx = prev_nx * 0.7 + random.gauss(0, noise_scale * (1 - abs(t - 0.5) * 1.2))
        ny = prev_ny * 0.7 + random.gauss(0, noise_scale * (1 - abs(t - 0.5) * 1.2))
        prev_nx, prev_ny = nx, ny
        points.append((int(bx + nx), int(by + ny)))
    return points

def human_swipe_curve(serial, x1, y1, x2, y2, duration_ms=450, jitter=40, steps=10):
    """
    Perform a human-like curved swipe using input motionevent (API 26+).
    Falls back to straight swipe if motionevent fails.
    """
    w, h = get_screen_size(serial)
    # Control points with randomness for natural curve
    dx, dy = x2 - x1, y2 - y1
    dist = max(1, math.hypot(dx, dy))
    # Perpendicular offset for curve
    perp_x, perp_y = -dy / dist, dx / dist
    curve_strength = random.uniform(0.15, 0.45) * dist * 0.3
    offset1 = random.uniform(-curve_strength, curve_strength)
    offset2 = random.uniform(-curve_strength, curve_strength)

    c1 = (x1 + dx*0.3 + perp_x*offset1 + random.randint(-jitter//2, jitter//2),
          y1 + dy*0.3 + perp_y*offset1 + random.randint(-jitter//2, jitter//2))
    c2 = (x1 + dx*0.7 + perp_x*offset2 + random.randint(-jitter//2, jitter//2),
          y1 + dy*0.7 + perp_y*offset2 + random.randint(-jitter//2, jitter//2))

    # Dùng trajectory model mới
    points = generate_smooth_trajectory(x1, y1, x2, y2, steps=max(8, steps), smoothness=0.35)
    w, h = get_screen_size(serial)
    points = [(max(0, min(w-1, p[0])), max(0, min(h-1, p[1]))) for p in points]

    try:
        adb_fast_shell(serial, f"input motionevent DOWN {points[0][0]} {points[0][1]}")
        time.sleep(0.015)
        step_delay = max(0.006, (duration_ms / 1000.0) / max(1, len(points)-1))
        for px, py in points[1:-1]:
            adb_fast_shell(serial, f"input motionevent MOVE {px} {py}")
            time.sleep(step_delay * random.uniform(0.75, 1.25))
        adb_fast_shell(serial, f"input motionevent UP {points[-1][0]} {points[-1][1]}")
        # Log trajectory
        log_touch_sequence(serial, points, [duration_ms], "swipe_curve")
        return True
    except Exception:
        # Fallback
        adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {duration_ms}")
        return False

def human_swipe_dir_random(serial, direction, min_s=0.35, max_s=0.8, min_ratio=0.28, jitter=60):
    """Generate random endpoints then do human curve swipe."""
    x1, y1, x2, y2 = pick_swipe_points_by_dir(serial, direction, min_ratio, jitter)
    dur_ms = int(random.uniform(min_s, max_s) * 1000)
    return human_swipe_curve(serial, x1, y1, x2, y2, duration_ms=dur_ms, jitter=jitter//2, steps=random.randint(8, 14)), (x1, y1, x2, y2, dur_ms)

# -------------------- OCR helpers --------------------
def _get_ocr_reader():
    global _OCR_READER
    if not EASYOCR_AVAILABLE:
        return None
    if _OCR_READER is None:
        try:
            # Vietnamese + English by default; change languages as needed
            _OCR_READER = easyocr.Reader(['vi', 'en'], gpu=False, verbose=False)
        except Exception:
            return None
    return _OCR_READER

def ocr_find_text(serial, text, min_conf=0.45, case_insensitive=True):
    """
    Find text on screen via OCR.
    Returns (cx, cy, confidence, bbox) or (None, None, 0, None)
    """
    if not OCR_AVAILABLE:
        return None, None, 0.0, None
    arr = _scrcpy_frame(serial)
    raw = None if arr is not None else screencap_bytes(serial)
    if arr is None and not raw:
        return None, None, 0.0, None

    try:
        if EASYOCR_AVAILABLE:
            reader = _get_ocr_reader()
            if reader is None:
                return None, None, 0.0, None
            # EasyOCR accepts bytes or numpy
            img = arr
            if img is None and OPENCV_AVAILABLE:
                img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                from io import BytesIO
                img = np.array(Image.open(BytesIO(raw)).convert("RGB"))
            results = reader.readtext(img, detail=1, paragraph=False)
            target = text.lower() if case_insensitive else text
            best = None
            for bbox, detected, conf in results:
                det = detected.lower() if case_insensitive else detected
                if target in det or det in target:
                    if best is None or conf > best[2]:
                        # bbox is list of 4 points
                        xs = [p[0] for p in bbox]
                        ys = [p[1] for p in bbox]
                        cx = int(sum(xs) / 4)
                        cy = int(sum(ys) / 4)
                        best = (cx, cy, float(conf), (min(xs), min(ys), max(xs), max(ys)))
            if best and best[2] >= min_conf:
                return best
            return None, None, best[2] if best else 0.0, None

        elif PYTESSERACT_AVAILABLE and OPENCV_AVAILABLE:
            img = arr if arr is not None else cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, lang='vie+eng')
            target = text.lower() if case_insensitive else text
            for i, word in enumerate(data['text']):
                if not word.strip():
                    continue
                conf = float(data['conf'][i]) / 100.0
                if conf < min_conf:
                    continue
                det = word.lower() if case_insensitive else word
                if target in det or det in target:
                    x, y, w, h = data['left'][i], data['top'][i], data['width'][i], data['height'][i]
                    cx, cy = x + w//2, y + h//2
                    return cx, cy, conf, (x, y, x+w, y+h)
            return None, None, 0.0, None
    except Exception as e:
        return None, None, 0.0, None
    return None, None, 0.0, None

# -------------------- Directional swipe --------------------
def pick_swipe_points_by_dir(serial, direction, min_ratio=0.25, jitter_px=80):
    w, h = get_screen_size(serial)
    base = min(w, h)
    min_dist = max(1, int(base * float(min_ratio)))
    d = direction.upper()
    if d not in ("UP", "DOWN", "LEFT", "RIGHT"):
        for _ in range(32):
            x1, y1 = rand_point_screen(serial, margin=10)
            x2, y2 = rand_point_screen(serial, margin=10)
            if abs(x1 - x2) + abs(y1 - y2) >= min_dist:
                return x1, y1, x2, y2
        return 10, 10, w - 10, h - 10

    L = int(min_dist * random.uniform(1.0, 1.5))
    margin = 30 + int(jitter_px)
    for _ in range(40):
        x1, y1 = rand_point_screen(serial, margin=margin)
        jx = random.randint(-jitter_px, jitter_px)
        jy = random.randint(-jitter_px, jitter_px)
        if d == "UP":
            x2, y2 = x1 + jx, y1 - L + jy
        elif d == "DOWN":
            x2, y2 = x1 + jx, y1 + L + jy
        elif d == "LEFT":
            x2, y2 = x1 - L + jx, y1 + jy
        else:
            x2, y2 = x1 + L + jx, y1 + jy
        x2 = max(0, min(w - 1, x2))
        y2 = max(0, min(h - 1, y2))
        if abs(x1 - x2) + abs(y1 - y2) >= min_dist:
            return int(x1), int(y1), int(x2), int(y2)
    # fallback
    cx, cy = w // 2, h // 2
    if d == "UP":
        return cx, int(h * 0.75), cx, int(h * 0.25)
    if d == "DOWN":
        return cx, int(h * 0.25), cx, int(h * 0.75)
    if d == "LEFT":
        return int(w * 0.75), cy, int(w * 0.25), cy
    return int(w * 0.25), cy, int(w * 0.75), cy

# -------------------- Command executor --------------------
INCLUDE_DEPTH = 0
MAX_INCLUDE_DEPTH = 5

def parse_script_line(line):
    """Parse dòng script. Hỗ trợ nhiều format."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    
    # Format: delay 1000 hoặc DELAY 1000
    # Format: tap 100 200 hoặc TAP 100 200
    # Format: swipe 100 200 300 400 500
    # Format: click 100 200 (alias tap)
    # Format: wait 1000 (alias delay)
    
    parts = line.split()
    if not parts:
        return None
    
    cmd = parts[0].lower()
    
    # Alias
    if cmd in ("click", "touch"):
        cmd = "tap"
    elif cmd in ("wait", "sleep", "pause"):
        cmd = "delay"
    elif cmd in ("drag", "slide"):
        cmd = "swipe"
    
    return [cmd.upper()] + parts[1:]

def _resolve_script(path, base_dir=None):
    """Đường dẫn script tương đối được tính theo thư mục của script đang chạy."""
    if path and not os.path.isabs(path) and base_dir:
        cand = os.path.join(base_dir, path)
        if os.path.isfile(cand):
            return cand
    return path

class ScriptStop(Exception):
    """Lệnh bắt buộc thất bại (vd WAIT_TAP_IF hết giờ không thấy ảnh) → dừng script, không bấm bừa tiếp."""


def _parse_at_tokens(tokens):
    """TAP_IF tpl x y [r] [score] [XY] | WAIT_TAP_IF tpl x y [timeout] [r] [score] [XY] [fail.txt]
    | IF_IMG_AT tpl x y [r] [score] [XY] then.txt [else.txt]  (đúng định dạng Coord Recorder xuất)."""
    op = tokens[0].upper()
    a = {"tpl": tokens[1], "x": int(float(tokens[2])), "y": int(float(tokens[3])), "exact": False, "off": (0, 0)}
    nums, files = [], []
    for t in tokens[4:]:
        if t.upper() == "XY":
            a["exact"] = True
        elif t.upper() == "FB":                      # không thấy ảnh vẫn bấm toạ độ
            a["fb"] = True
        elif t.upper().startswith("OFF="):           # ảnh mẫu nằm lệch khỏi điểm chạm (Coord né hình động)
            ox, oy = t[4:].split(",")
            a["off"] = (int(float(ox)), int(float(oy)))
        elif t.upper() == "STILL":                   # chờ vùng quanh nút đứng yên rồi mới tìm
            a["still"] = True
        elif t.upper() == "EDGE":                    # ảnh thường không khớp → thử so theo đường viền
            a["edge"] = True
        elif t.upper().startswith("SCALE="):         # nút phóng to / thu nhỏ (pulse): thử ảnh mẫu nhiều cỡ
            lo_, _, hi_ = t[6:].partition("-")
            lo_, hi_ = float(lo_), float(hi_ or lo_)
            a["scale"] = (max(0.5, min(lo_, hi_)), min(2.0, max(lo_, hi_)))
        elif t.upper().startswith("GONE="):          # bấm xong ảnh phải biến mất trong GONE giây (xác nhận đã ăn)
            a["gone"] = max(0.0, float(t[5:]))
        elif t.upper().startswith("CONFIRM="):       # phải thấy ảnh N khung liên tiếp mới bấm (tránh flash)
            a["confirm"] = max(1, min(5, int(float(t[8:]))))
        elif t.upper().startswith("LEAD="):          # vật đang chạy: bấm đón đầu sau LEAD mili-giây
            a["lead"] = max(0, int(float(t[5:])))
        elif t.upper().startswith("COL="):           # HOẶC điểm chạm đúng màu này cũng bấm
            cv_ = t[4:].split(",")
            a["col"] = (cv_[0].lstrip("#").upper()[:6], int(float(cv_[1])) if len(cv_) > 1 else 30)
        elif t.lower().endswith(".txt"):
            files.append(t)
        else:
            nums.append(float(t))
    keys = ("timeout", "radius", "min_score") if op == "WAIT_TAP_IF" else ("radius", "min_score")
    dfl = {"timeout": 10.0, "radius": 60.0, "min_score": 0.75}
    for i, k in enumerate(keys):
        a[k] = nums[i] if i < len(nums) else dfl[k]
    a["files"] = files
    return a


def _template_size(path):
    try:
        if OPENCV_AVAILABLE:
            im = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
            if im is not None:
                return im.shape[1], im.shape[0]
        if PIL_AVAILABLE:
            with Image.open(path) as im:
                return im.size
    except Exception:
        pass
    return None


def precise_tap(serial, x, y, jitter=None):
    """Chạm GỌN 1 cái đúng chỗ (input tap) — không nhấn-giữ, không rê như human_tap
    (game có thể hiểu human_tap là kéo / giữ lâu → không nhận nút). Lệch ngẫu nhiên vài px cho giống người."""
    w, h = get_screen_size(serial)
    j = max(0, int(_TOUCH_AREA // 2 if jitter is None else jitter))
    j = min(j, 6)
    tx = max(0, min(w - 1, int(x) + (random.randint(-j, j) if j else 0)))
    ty = max(0, min(h - 1, int(y) + (random.randint(-j, j) if j else 0)))
    adb_fast_shell(serial, f"input tap {tx} {ty}")
    return tx, ty


def find_template_at(serial, tmpl, x, y, radius, min_score, base_dir=None, fresh=False):
    """Tìm ảnh CHỈ quanh toạ độ (x, y) của script (giống Coord Recorder).
    Trả về (dx, dy, fx, fy, score): dx,dy = điểm script đã quy đổi sang máy; fx,fy = tâm ảnh tìm thấy (None nếu không thấy)."""
    path = resolve_template_path(tmpl, base_dir)
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"Không tìm thấy template: {path}")
    dx, dy = _adapt_xy(serial, x, y)
    dw, _ = get_screen_size(serial)
    src = _script_src(serial)
    k = (dw / float(src[0])) if src else 1.0
    rr = max(5.0, float(radius) * k)
    sz = _template_size(path) or (0, 0)
    ratio = _template_ratio(serial)
    sc_ = getattr(_TL, "scale", None)                # SCALE=lo-hi: nút phóng to / thu nhỏ
    big = sc_[1] if sc_ else 1.0
    tw, th = sz[0] * ratio * big, sz[1] * ratio * big
    old = _SEARCH_REGION.get(serial)
    _SEARCH_REGION[serial] = (int(dx - tw / 2 - rr), int(dy - th / 2 - rr),
                              int(dx + tw / 2 + rr) + 1, int(dy + th / 2 + rr) + 1)
    try:
        lo_s, hi_s = sc_ if sc_ else (1.0, 1.0)
        n_s = 1 if not sc_ else max(3, min(9, int(round((hi_s - lo_s) / 0.05)) + 1))
        cx, cy, score, _, _ = find_template_on_screen(serial, path, min_score, lo_s, hi_s, n_s, base_dir=base_dir,
                                                      fresh=fresh)
    finally:
        if old is None:
            _SEARCH_REGION.pop(serial, None)
        else:
            _SEARCH_REGION[serial] = old
    if cx is not None and abs(cx - dx) <= rr + 2 and abs(cy - dy) <= rr + 2:
        return dx, dy, cx, cy, score
    return dx, dy, None, None, (score or 0.0)


def _screen_rgb_at(serial, x, y, r=2):
    """Màu trung bình ô 5x5 quanh (x, y) (toạ độ máy) trên ảnh chụp mới nhất → (R, G, B) hoặc None."""
    dw, dh = get_screen_size(serial)
    arr = _scrcpy_frame(serial)            # 🚀 có luồng scrcpy: đọc thẳng khung hình, không nén/giải nén PNG
    if arr is not None:
        try:
            h, w = arr.shape[:2]
            cx, cy = int(round(x * w / float(dw or w))), int(round(y * h / float(dh or h)))
            cx, cy = max(0, min(w - 1, cx)), max(0, min(h - 1, cy))
            box = arr[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1].reshape(-1, 3)
            b_, g_, r_ = [int(round(float(v))) for v in box.mean(axis=0)]
            return r_, g_, b_
        except Exception:
            pass
    data = screencap_bytes(serial, force_fresh=True)
    if not data:
        return None
    try:
        if OPENCV_AVAILABLE:
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            h, w = img.shape[:2]
            cx, cy = int(round(x * w / float(dw or w))), int(round(y * h / float(dh or h)))
            cx, cy = max(0, min(w - 1, cx)), max(0, min(h - 1, cy))
            box = img[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1].reshape(-1, 3)
            b_, g_, r_ = [int(round(v)) for v in box.mean(axis=0)]
            return r_, g_, b_
        if True:                                       # không có OpenCV → dùng Pillow
            import io as _io
            from PIL import Image as _Image
            img = _Image.open(_io.BytesIO(data)).convert("RGB")
            w, h = img.size
            cx, cy = int(round(x * w / float(dw or w))), int(round(y * h / float(dh or h)))
            cx, cy = max(0, min(w - 1, cx)), max(0, min(h - 1, cy))
            px = list(img.crop((max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1))).getdata())
            n = max(1, len(px))
            return tuple(int(round(sum(p[k] for p in px) / n)) for k in range(3))
    except Exception:
        return None
    return None


def _gray_now(serial, factor=0.5):
    """Ảnh xám mới nhất (thu nhỏ) + hệ số đổi toạ độ máy → ảnh: (ảnh, s, thời điểm) hoặc (None, 0, 0)."""
    if not OPENCV_AVAILABLE:
        return None, 0, 0
    arr = _scrcpy_frame(serial)
    if arr is None:
        raw = screencap_bytes(serial, force_fresh=True)
        if not raw:
            return None, 0, 0
        arr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if arr is None:
            return None, 0, 0
    t = time.time()
    g = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    dw, _ = get_screen_size(serial)
    return g, g.shape[1] / float(dw or g.shape[1]), t


def _crop_xy(g, s, x, y, r):
    """Cắt vùng tròn-vuông bán kính r (toạ độ máy) quanh (x, y); r <= 0 = cả màn hình → (ảnh, x1, y1)."""
    if r <= 0:
        return g, 0, 0
    h, w = g.shape[:2]
    x1, y1 = max(0, int((x - r) * s)), max(0, int((y - r) * s))
    x2, y2 = min(w, int((x + r) * s) + 1), min(h, int((y + r) * s) + 1)
    return g[y1:y2, x1:x2], x1, y1


def wait_still(serial, x, y, r, timeout=5.0, thr=0.1, still_s=0.5):
    """Chờ vùng quanh (x, y) (r = 0: cả màn hình) đứng yên ≥ still_s giây.
    thr = % điểm ảnh được phép đổi giữa 2 khung. → (đứng yên?, % đổi cuối, số giây đã chờ)."""
    if not OPENCV_AVAILABLE:
        return True, 0.0, 0.0
    t0 = time.time()
    prev, since, diff = None, None, 999.0
    stop_ev = _STOP_EVENTS.get(serial)
    while True:
        g, s, t = _gray_now(serial, 0.25)
        if g is not None:
            c, _, _ = _crop_xy(g, s, x, y, r)
            if prev is not None and prev.shape == c.shape and c.size:
                diff = float((cv2.absdiff(prev, c) > 20).mean() * 100.0)
                if diff < thr:
                    since = since or t
                    if t - since >= still_s:
                        return True, diff, time.time() - t0
                else:
                    since = None
            prev = c
        if time.time() - t0 >= timeout or (stop_ev is not None and stop_ev.is_set()):
            return False, diff, time.time() - t0
        _isleep(serial, 0.1)


def find_motion(serial, x, y, r, min_area=150):
    """Vật đang chuyển động trong vùng quanh (x, y): so 2 khung cách ~0.1 giây.
    → (cx, cy, diện tích, thời điểm) theo toạ độ máy, hoặc None."""
    if not OPENCV_AVAILABLE:
        return None
    g1, s, t1 = _gray_now(serial, 0.5)
    if g1 is None:
        return None
    time.sleep(0.1)
    g2, s2, t2 = _gray_now(serial, 0.5)
    if g2 is None or g2.shape != g1.shape:
        return None
    c1, x1, y1 = _crop_xy(g1, s, x, y, r)
    c2, _, _ = _crop_xy(g2, s, x, y, r)
    if not c1.size or c1.shape != c2.shape:
        return None
    d = cv2.absdiff(c1, c2)
    d = cv2.GaussianBlur(d, (5, 5), 0)
    _, bw = cv2.threshold(d, 25, 255, cv2.THRESH_BINARY)
    bw = cv2.dilate(bw, None, iterations=2)
    cnts = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
    best = None
    for c in cnts:
        a = cv2.contourArea(c)
        if a >= min_area * s * s and (best is None or a > best[0]):
            best = (a, c)
    if best is None:
        return None
    mo = cv2.moments(best[1])
    if not mo["m00"]:
        return None
    cx, cy = mo["m10"] / mo["m00"] + x1, mo["m01"] / mo["m00"] + y1
    return int(cx / s), int(cy / s), int(best[0] / (s * s)), t2


def _color_diff(rgb, hexc):
    try:
        c = hexc.lstrip("#")
        r2, g2, b2 = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except Exception:
        return 999
    return max(abs(rgb[0] - r2), abs(rgb[1] - g2), abs(rgb[2] - b2))


# =====================================================================
# Lệnh mới (dùng chung Coord + ToolClick): nhiều điểm màu · dấu hiệu màn hình · app · 2 ngón (PINCH)
# =====================================================================
PT_RE = re.compile(r"^(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),#?([0-9A-Fa-f]{6})$")
APP_OPS = ("APP_START", "APP_STOP", "APP_RESTART", "ENSURE_APP", "OPEN_URL")
PKG_RE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z_][\w]*)+$")


def split_pts(tokens):
    """['100,200,FF0000', 'FB', ...] → ([[100, 200, 'FF0000']], ['FB', ...])."""
    pts, rest = [], []
    for tk_ in tokens:
        m = PT_RE.match(str(tk_))
        if m:
            pts.append([int(float(m.group(1))), int(float(m.group(2))), m.group(3).upper()])
        else:
            rest.append(tk_)
    return pts, rest


def screen_name(s):
    """Tên màn hình: chỉ chữ, số, _ và - (không dấu cách, để script không bị tách sai)."""
    return re.sub(r"[^\w\-]+", "_", str(s or "").strip()).strip("_") or "man_hinh"


def sh_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def app_shell(op, arg):
    """Lệnh shell Android cho APP_* / OPEN_URL."""
    op = op.upper()
    if op == "APP_STOP":
        return f"am force-stop {arg}"
    if op == "OPEN_URL":
        return "am start -a android.intent.action.VIEW -d " + sh_quote(arg)
    return f"monkey -p {arg} -c android.intent.category.LAUNCHER 1"     # mở app không cần biết tên Activity


def foreground_pkg(run):
    """Gói (package) của app đang ở trên cùng màn hình. run(['shell', ...]) → chuỗi kết quả."""
    out = run(["shell", "dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'"]) or ""
    m = re.search(r"\s([A-Za-z][\w.]*)/", out)
    if not m:
        out = run(["shell", "dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'"]) or ""
        m = re.search(r"\s([A-Za-z][\w.]*)/", out)
    return m.group(1) if m else ""


_TOUCH_INFO = {}


def touch_info(serial, run):
    """Màn cảm ứng của máy (getevent -pl): đường dẫn /dev/input/eventX + giá trị toạ độ tối đa."""
    if serial in _TOUCH_INFO:
        return _TOUCH_INFO[serial]
    out = run(["shell", "getevent", "-pl"]) or ""
    info = None
    for blk in re.split(r"\n(?=add device)", out):
        if "ABS_MT_POSITION_X" not in blk:
            continue
        m = re.search(r"add device \d+:\s*(\S+)", blk)
        mx = re.search(r"ABS_MT_POSITION_X\s*:[^\n]*?max\s+(\d+)", blk)
        my = re.search(r"ABS_MT_POSITION_Y\s*:[^\n]*?max\s+(\d+)", blk)
        if m and mx and my:
            info = {"dev": m.group(1), "maxx": int(mx.group(1)), "maxy": int(my.group(1)),
                    "major": "ABS_MT_TOUCH_MAJOR" in blk, "pressure": "ABS_MT_PRESSURE" in blk,
                    "tool": "BTN_TOOL_FINGER" in blk, "btn": "BTN_TOUCH" in blk}
            break
    if info:
        _TOUCH_INFO[serial] = info
    return info


def pinch_frames(cx, cy, d1, d2, angle, n):
    """Vị trí 2 ngón qua n bước: khoảng cách 2 ngón đổi dần từ d1 → d2, đối xứng quanh (cx, cy)."""
    import math
    rad = math.radians(angle)
    ux, uy = math.cos(rad), math.sin(rad)
    out = []
    for k in range(n + 1):
        h = (d1 + (d2 - d1) * k / float(n)) / 2.0
        out.append(((cx - ux * h, cy - uy * h), (cx + ux * h, cy + uy * h)))
    return out


def _disp_to_raw(x, y, info, nat, rot):
    """Toạ độ màn hình (đang xoay rot) → toạ độ thô của màn cảm ứng (luôn theo chiều dọc gốc)."""
    nw, nh = nat
    if rot == 1:
        ux, uy = nw - 1 - y, x
    elif rot == 2:
        ux, uy = nw - 1 - x, nh - 1 - y
    elif rot == 3:
        ux, uy = y, nh - 1 - x
    else:
        ux, uy = x, y
    ux, uy = max(0.0, min(nw - 1.0, ux)), max(0.0, min(nh - 1.0, uy))
    rx = int(round(ux * (info["maxx"] + 1) / float(nw)))
    ry = int(round(uy * (info["maxy"] + 1) / float(nh)))
    return min(rx, info["maxx"]), min(ry, info["maxy"])


def pinch_sendevent(info, frames, nat, rot):
    """Chuỗi lệnh sendevent (multi-touch kiểu B) cho 2 ngón chạy theo frames — gửi 1 lần adb shell."""
    dev = info["dev"]
    cmds = []

    def ev(t, c, v):
        cmds.append(f"sendevent {dev} {t} {c} {v}")
    for i, p in enumerate(frames[0]):
        x, y = _disp_to_raw(p[0], p[1], info, nat, rot)
        ev(3, 47, i)                 # ABS_MT_SLOT
        ev(3, 57, 900 + i)           # ABS_MT_TRACKING_ID
        if info.get("major"):
            ev(3, 48, 6)             # ABS_MT_TOUCH_MAJOR
        if info.get("pressure"):
            ev(3, 58, 40)            # ABS_MT_PRESSURE
        ev(3, 53, x)                 # ABS_MT_POSITION_X
        ev(3, 54, y)                 # ABS_MT_POSITION_Y
    if info.get("btn"):
        ev(1, 330, 1)                # BTN_TOUCH
    if info.get("tool"):
        ev(1, 325, 1)                # BTN_TOOL_FINGER
    ev(0, 0, 0)
    for fr in frames[1:]:
        for i, p in enumerate(fr):
            x, y = _disp_to_raw(p[0], p[1], info, nat, rot)
            ev(3, 47, i)
            ev(3, 53, x)
            ev(3, 54, y)
        ev(0, 0, 0)
    for i in range(len(frames[0])):
        ev(3, 47, i)
        ev(3, 57, -1)                # nhấc ngón
    if info.get("btn"):
        ev(1, 330, 0)
    if info.get("tool"):
        ev(1, 325, 0)
    ev(0, 0, 0)
    return ";".join(cmds)


def do_pinch(serial, run, link, sl, cx, cy, d1, d2, ms=500, angle=0):
    """Chạm 2 ngón (phóng to / thu nhỏ). Ưu tiên scrcpy (nếu bản scrcpy_link nhận số ngón), không thì sendevent.
    → (True/False, 'scrcpy' | 'sendevent' | lý do lỗi)."""
    n = max(6, min(30, int(ms) // 30))
    frames = pinch_frames(float(cx), float(cy), float(d1), float(d2), float(angle), n)
    if link is not None and sl is not None:
        try:
            import inspect
            ps = list(inspect.signature(link.touch).parameters)
        except Exception:
            ps = []
        kw = next((p for p in ps if p in ("pointer_id", "pointerId", "pid", "pointer", "finger", "pointer_index")), None)
        if kw:
            try:
                for i, p in enumerate(frames[0]):
                    link.touch(sl.ACTION_DOWN, p[0], p[1], **{kw: i})
                for fr in frames[1:]:
                    time.sleep(ms / 1000.0 / n)
                    for i, p in enumerate(fr):
                        link.touch(sl.ACTION_MOVE, p[0], p[1], **{kw: i})
                for i, p in enumerate(frames[-1]):
                    link.touch(sl.ACTION_UP, p[0], p[1], **{kw: i})
                return True, "scrcpy"
            except Exception:
                pass
    info = touch_info(serial, run)
    if not info:
        return False, "không tìm thấy màn cảm ứng (getevent -pl không có ABS_MT_POSITION_X)"
    sz = run(["shell", "wm", "size"]) or ""
    m = re.search(r"Override size:\s*(\d+)x(\d+)", sz) or re.search(r"(\d+)x(\d+)", sz)
    if not m:
        return False, "không đọc được wm size"
    nat = (int(m.group(1)), int(m.group(2)))
    ro = run(["shell", "dumpsys input | grep -m1 SurfaceOrientation"]) or ""
    mr = re.search(r"SurfaceOrientation:\s*(\d)", ro)
    rot = int(mr.group(1)) if mr else 0
    out = run(["shell", pinch_sendevent(info, frames, nat, rot)]) or ""
    low = out.lower()
    if "denied" in low or "not found" in low or "could not" in low or "error" in low:
        return False, "sendevent bị chặn: " + out.strip()[:80]
    return True, "sendevent"


_SCREEN_DEFS = {}    # serial -> {tên màn hình: dấu hiệu} (do SCREEN_DEF khai báo)
_RGB_FRAME = {}      # serial -> (thời điểm, ảnh BGR) — dùng lại khi kiểm tra nhiều màn hình liền nhau


def _screen_rgbs(serial, pts, r=2, max_age=0.0):
    """Màu trung bình quanh nhiều điểm (toạ độ máy) trên CÙNG 1 khung hình → [(R, G, B), ...] hoặc None."""
    dw, dh = get_screen_size(serial)
    arr = None
    c = _RGB_FRAME.get(serial)
    if max_age > 0 and c and time.time() - c[0] <= max_age:
        arr = c[1]
    if arr is None:
        arr = _scrcpy_frame(serial)
    if arr is None:
        data = screencap_bytes(serial, force_fresh=True)
        if not data:
            return None
        try:
            if OPENCV_AVAILABLE:
                arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            else:
                import io as _io
                from PIL import Image as _Image
                im = _Image.open(_io.BytesIO(data)).convert("RGB")
                w, h = im.size
                out = []
                for x, y in pts:
                    cx, cy = int(round(x * w / float(dw or w))), int(round(y * h / float(dh or h)))
                    cx, cy = max(0, min(w - 1, cx)), max(0, min(h - 1, cy))
                    px = list(im.crop((max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1))).getdata())
                    n = max(1, len(px))
                    out.append(tuple(int(round(sum(p[k] for p in px) / n)) for k in range(3)))
                return out
        except Exception:
            return None
    if arr is None:
        return None
    _RGB_FRAME[serial] = (time.time(), arr)
    h, w = arr.shape[:2]
    out = []
    for x, y in pts:
        cx, cy = int(round(x * w / float(dw or w))), int(round(y * h / float(dh or h)))
        cx, cy = max(0, min(w - 1, cx)), max(0, min(h - 1, cy))
        box = arr[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1].reshape(-1, 3)
        b_, g_, r_ = [int(round(float(v))) for v in box.mean(axis=0)]
        out.append((r_, g_, b_))
    return out


def _colors_ok(serial, pts, tol, max_age=0.0):
    """Mọi điểm [x, y, màu] (toạ độ script) đều đúng màu? → (đúng?, lệch lớn nhất, mô tả điểm sai)."""
    dev = [_adapt_xy(serial, p[0], p[1]) for p in pts]
    rgbs = _screen_rgbs(serial, dev, max_age=max_age)
    if not rgbs:
        return False, 999, "không chụp được màn hình"
    worst, bad = 0, []
    for p, rgb in zip(pts, rgbs):
        d = _color_diff(rgb, p[2])
        worst = max(worst, d)
        if d > tol:
            bad.append(f"({p[0]},{p[1]}) đang #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X} cần #{p[2]}")
    return not bad, worst, "; ".join(bad[:3])


def _screen_match(serial, d, max_age=0.0):
    """Máy có đang ở màn hình d (dấu hiệu SCREEN_DEF) không? → (đúng?, ghi chú)."""
    if d.get("kind") == "img":
        _, _, fx, _, sc = find_template_at(serial, d["tpl"], d["x"], d["y"], d["r"], d["score"],
                                           base_dir=d.get("base"), fresh=max_age <= 0)
        return fx is not None, f"điểm ảnh {sc or 0:.3f}"
    ok, worst, bad = _colors_ok(serial, d["pts"], d["tol"], max_age)
    return ok, (bad or f"lệch {worst}")


_STATE = {}         # serial -> màn hình (state) đang ở
_STATE_T = {}       # serial -> lúc bắt đầu ở màn hình đó (cho STATE_MAX)
_WD_GEN = {}        # serial -> lượt chạy hiện tại (luồng canh cũ của lượt trước tự nghỉ)
_STUCK = {}         # serial -> lý do kẹt (luồng canh STATE_MAX đặt) → lệnh đang chờ ném ScriptStop


def _state_to(serial, new, log_fn=None, why=""):
    """Ghi rõ mỗi lần đổi màn hình: 'Sảnh → Trận', '? → ELSE recover.txt'."""
    old = _STATE.get(serial)
    if old != new:
        _STATE[serial] = new
        _STATE_T[serial] = time.time()
        if log_fn:
            log_fn(serial, f"🔀 STATE {old or 'bắt đầu'} → {new}" + (f" ({why})" if why else ""))


def _which_screen(serial, names):
    """Tên màn hình đầu tiên (theo thứ tự names) khớp với màn hình hiện tại, hoặc None. Cả lượt dùng chung 1 khung hình."""
    defs = _SCREEN_DEFS.get(serial, {})
    first = True
    for nm in names:
        d = defs.get(nm)
        if not d:
            continue
        ok, _ = _screen_match(serial, d, 0.0 if first else 1.5)
        first = False
        if ok:
            return nm
    return None


def _run_script_file(serial, path, delay_mul, global_rand, log_fn):
    global INCLUDE_DEPTH
    if not path or not os.path.isfile(path):
        if log_fn: log_fn(serial, f"[WARN] Không thấy script: {path}")
        return
    if INCLUDE_DEPTH >= MAX_INCLUDE_DEPTH:
        if log_fn: log_fn(serial, "[WARN] INCLUDE depth limit reached")
        return
    INCLUDE_DEPTH += 1
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                tokens = parse_script_line(line)
                if tokens:
                    exec_command_on_device(serial, tokens, delay_mul, global_rand, log_fn, base_dir=os.path.dirname(path))
    finally:
        INCLUDE_DEPTH -= 1

_STOP_EVENTS = {}   # serial -> threading.Event của worker (để SLEEP dài bấm Stop là dừng ngay)

def _isleep(serial, sec):
    """time.sleep nhưng thoát ngay khi worker của máy bị Stop; máy bị đánh dấu KẸT (STATE_MAX) → ScriptStop."""
    ev = _STOP_EVENTS.get(serial)
    end = time.time() + max(0.0, sec)
    while True:
        why = _STUCK.get(serial)
        if why:
            raise ScriptStop(why)
        left = end - time.time()
        if left <= 0:
            return
        if ev is None:
            time.sleep(min(0.25, left))
        elif ev.wait(min(0.25, left)):
            return

def exec_command_on_device(serial, tokens, delay_mul=1.0, global_rand=(0, 0), log_fn=None, base_dir=None):
    """Thực thi lệnh trên thiết bị."""
    global INCLUDE_DEPTH
    slept_ms = 0
    if not tokens:
        return slept_ms
    op = tokens[0].upper()
    ts = now_ts()

    def log_ok(note=""):
        if log_fn:
            log_fn(serial, f"{op} OK {note}".strip())
        log_csv(serial, {"time": ts, "cmd": op, "x": "", "y": "", "x2": "", "y2": "", "w": "", "h": "", "dur": "", "slept_ms": 0, "note": note, "status": "OK"})

    try:
        # ===== Basic actions =====
        if op in ("NEXT_SCRIPT", "RUN_NEXT", "THEN"):
            # NEXT_SCRIPT path/to/script.txt
            # Chạy script khác sau khi script hiện tại xong
            if len(tokens) < 2:
                if log_fn: log_fn(serial, "[WARN] NEXT_SCRIPT <path>")
            else:
                next_path = tokens[1]
                if not os.path.isabs(next_path) and base_dir:
                    next_path = os.path.join(base_dir, next_path)
                if os.path.isfile(next_path):
                    if log_fn: log_fn(serial, f"NEXT_SCRIPT → {os.path.basename(next_path)}")
                    # Chạy ngay script tiếp
                    try:
                        with open(next_path, "r", encoding="utf-8") as nf:
                            for nline in nf:
                                nline = nline.strip()
                                if nline and not nline.startswith("#"):
                                    exec_command_on_device(serial, nline.split(), delay_mul, global_rand, log_fn, base_dir=os.path.dirname(next_path))
                    except Exception as e:
                        if log_fn: log_fn(serial, f"[WARN] NEXT_SCRIPT lỗi: {e}")
                else:
                    if log_fn: log_fn(serial, f"[WARN] NEXT_SCRIPT không tìm thấy: {next_path}")

        elif op in ("WAIT_IMG_THEN", "IF_IMG_RUN"):
            # WAIT_IMG_THEN template timeout next_script.txt
            if len(tokens) >= 4:
                tmpl, timeout, next_script = tokens[1], float(tokens[2]), tokens[3]
                if not os.path.isabs(next_script) and base_dir:
                    next_script = os.path.join(base_dir, next_script)
                if log_fn: log_fn(serial, f"Đợi {os.path.basename(tmpl)} trong {timeout}s...")
                start_t = time.time()
                found = False
                while time.time() - start_t < timeout:
                    cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, 0.65, 0.9, 1.1, 5, base_dir=base_dir)
                    if cx is not None:
                        found = True
                        break
                    time.sleep(0.5)
                if found and os.path.isfile(next_script):
                    if log_fn: log_fn(serial, f"Thấy ảnh → chạy {os.path.basename(next_script)}")
                    with open(next_script, "r", encoding="utf-8") as nf:
                        for nline in nf:
                            nline = nline.strip()
                            if nline and not nline.startswith("#"):
                                exec_command_on_device(serial, nline.split(), delay_mul, global_rand, log_fn, base_dir=os.path.dirname(next_script))
                elif not found:
                    if log_fn: log_fn(serial, "Timeout, không thấy ảnh")

        elif op == "REGION":
            # REGION x1 y1 x2 y2 : các lệnh tìm ảnh sau đó chỉ tìm trong vùng này (nhanh hơn, ít nhầm hơn)
            # REGION OFF        : tìm toàn màn hình
            if len(tokens) >= 5:
                x1, y1, x2, y2 = (int(v) for v in tokens[1:5])
                _SEARCH_REGION[serial] = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                if log_fn:
                    log_fn(serial, f"REGION {_SEARCH_REGION[serial]}")
            else:
                _SEARCH_REGION.pop(serial, None)
                if log_fn:
                    log_fn(serial, "REGION OFF")

        elif op == "IF_IMG" and len(tokens) == 3:
            # IF_IMG template next_script.txt
            if len(tokens) >= 3:
                tmpl, next_script = tokens[1], tokens[2]
                if not os.path.isabs(next_script) and base_dir:
                    next_script = os.path.join(base_dir, next_script)
                cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, 0.65, 0.9, 1.1, 5, base_dir=base_dir)
                if cx is not None and os.path.isfile(next_script):
                    if log_fn: log_fn(serial, f"Thấy ảnh → chạy {os.path.basename(next_script)}")
                    with open(next_script, "r", encoding="utf-8") as nf:
                        for nline in nf:
                            nline = nline.strip()
                            if nline and not nline.startswith("#"):
                                exec_command_on_device(serial, nline.split(), delay_mul, global_rand, log_fn, base_dir=os.path.dirname(next_script))
                elif log_fn:
                    log_fn(serial, "Không thấy ảnh, bỏ qua")

        elif op == "TAP_THEN":
            # TAP_THEN x y next_script.txt
            if len(tokens) >= 4:
                x, y = scale_coord_device(serial, int(tokens[1]), int(tokens[2]))
                next_script = tokens[3]
                if not os.path.isabs(next_script) and base_dir:
                    next_script = os.path.join(base_dir, next_script)
                human_tap(serial, x, y, log_fn)
                if os.path.isfile(next_script):
                    if log_fn: log_fn(serial, f"Click ({x},{y}) → chạy {os.path.basename(next_script)}")
                    with open(next_script, "r", encoding="utf-8") as nf:
                        for nline in nf:
                            nline = nline.strip()
                            if nline and not nline.startswith("#"):
                                exec_command_on_device(serial, nline.split(), delay_mul, global_rand, log_fn, base_dir=os.path.dirname(next_script))

        elif op == "WAIT_STILL" and len(tokens) >= 4:
            # WAIT_STILL x y r [giây=5] [ngưỡng=0.1 (% điểm ảnh đổi)] — chờ vùng quanh (x, y) hết chuyển động (r = 0: cả màn hình)
            nums = [float(t_) for t_ in tokens[1:] if re.match(r"^-?[\d.]+$", t_)]
            x_, y_ = _adapt_xy(serial, int(nums[0]), int(nums[1]))
            src = _script_src(serial)
            k_ = (get_screen_size(serial)[0] / float(src[0])) if src else 1.0
            r_ = nums[2] * k_ if len(nums) > 2 else 0
            to_ = nums[3] if len(nums) > 3 else 5.0
            thr = nums[4] if len(nums) > 4 else 0.1
            ok_s, d_s, w_s = wait_still(serial, x_, y_, r_, timeout=to_ * delay_mul, thr=thr)
            slept_ms += int(w_s * 1000)
            if log_fn:
                log_fn(serial, f"WAIT_STILL {'đứng yên' if ok_s else f'hết {to_:g}s vẫn còn động ({d_s:.1f}% điểm ảnh đổi) → chạy tiếp'}"
                               f" sau {w_s:.1f}s")

        elif op == "TAP_MOTION" and len(tokens) >= 4:
            # TAP_MOTION x y r [giây=5] [diện_tích=150] [LEAD=ms] [FB] [lỗi.txt] — bấm vào vật ĐANG CHUYỂN ĐỘNG quanh (x, y)
            nums, lead, fb, fail = [], 0, False, ""
            for t_ in tokens[1:]:
                if t_.upper().startswith("LEAD="):
                    lead = max(0, int(float(t_[5:])))
                elif t_.upper() == "FB":
                    fb = True
                elif t_.lower().endswith(".txt"):
                    fail = t_
                else:
                    try:
                        nums.append(float(t_))
                    except ValueError:
                        pass
            x_, y_ = _adapt_xy(serial, int(nums[0]), int(nums[1]))
            src = _script_src(serial)
            k_ = (get_screen_size(serial)[0] / float(src[0])) if src else 1.0
            r_ = (nums[2] if len(nums) > 2 else 200) * k_
            to_ = nums[3] if len(nums) > 3 else 5.0
            area = (nums[4] if len(nums) > 4 else 150) * k_ * k_
            end = time.time() + to_
            stop_ev = _STOP_EVENTS.get(serial)
            m1 = None
            while True:
                m1 = find_motion(serial, x_, y_, r_, area)
                if m1 or time.time() >= end or (stop_ev is not None and stop_ev.is_set()):
                    break
                _isleep(serial, 0.1)
            if stop_ev is not None and stop_ev.is_set():
                return slept_ms
            if m1:
                cx_, cy_ = m1[0], m1[1]
                lead_txt = ""
                if lead:
                    m2 = find_motion(serial, x_, y_, r_, area)
                    if m2 and m2[3] > m1[3]:
                        vx, vy = (m2[0] - m1[0]) / (m2[3] - m1[3]), (m2[1] - m1[1]) / (m2[3] - m1[3])
                        cx_, cy_ = int(m2[0] + vx * lead / 1000.0), int(m2[1] + vy * lead / 1000.0)
                        lead_txt = f" (đón đầu {lead}ms, tốc độ {vx:+.0f},{vy:+.0f} px/s)"
                w_, h_ = get_screen_size(serial)
                tx, ty = precise_tap(serial, max(0, min(w_ - 1, cx_)), max(0, min(h_ - 1, cy_)), jitter=0)
                if log_fn:
                    log_fn(serial, f"TAP_MOTION: vật động ~{m1[2]}px² → chạm ({tx},{ty}){lead_txt}")
            elif fb:
                tx, ty = precise_tap(serial, x_, y_)
                if log_fn:
                    log_fn(serial, f"TAP_MOTION: {to_:g}s không thấy gì chuyển động → vẫn bấm toạ độ ({tx},{ty})")
            elif fail:
                if log_fn:
                    log_fn(serial, f"TAP_MOTION: {to_:g}s không thấy gì chuyển động → chạy {os.path.basename(fail)}")
                _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
            elif log_fn:
                log_fn(serial, f"TAP_MOTION: {to_:g}s không thấy gì chuyển động quanh ({x_},{y_}) → bỏ qua")

        elif op in ("ON_FAIL", "STATE_MAX", "STATE_WATCH"):
            # do worker xử lý (đặt ở script chính); trong script con thì bỏ qua
            if log_fn: log_fn(serial, f"{op} chỉ có tác dụng trong script chính (đang ở script con → bỏ qua)")

        elif op in ("TAP_COLORS", "WAIT_TAP_COLORS") and len(tokens) >= 5:
            # TAP_COLORS x y sai_số x1,y1,màu ... [FB] | WAIT_TAP_COLORS x y sai_số giây x1,y1,màu ... [FB] [lỗi.txt]
            tx0, ty0, tol = int(float(tokens[1])), int(float(tokens[2])), int(float(tokens[3]))
            rest = tokens[4:]
            timeout = 0.0
            if op == "WAIT_TAP_COLORS" and rest and not PT_RE.match(rest[0]):
                timeout = float(rest[0])
                rest = rest[1:]
            pts, rest = split_pts(rest)
            fb = any(t.upper() == "FB" for t in rest)
            fail = next((t for t in rest if t.lower().endswith(".txt")), "")
            gone = next((float(t[5:]) for t in rest if t.upper().startswith("GONE=")), 0.0)
            n_conf = next((max(1, min(5, int(float(t[8:])))) for t in rest if t.upper().startswith("CONFIRM=")), 1)
            if not pts:
                if log_fn: log_fn(serial, f"[WARN] {op}: thiếu điểm màu (dạng x,y,RRGGBB)")
            else:
                end = time.time() + timeout
                stop_ev = _STOP_EVENTS.get(serial)
                while True:
                    ok, worst, bad = _colors_ok(serial, pts, tol)
                    for _ in range(n_conf - 1 if ok else 0):     # CONFIRM: giữ đúng màu vài khung liên tiếp
                        _isleep(serial, 0.1)
                        if not _colors_ok(serial, pts, tol)[0]:
                            ok = False
                            break
                    if ok:
                        px, py = _adapt_xy(serial, tx0, ty0)
                        tx, ty = precise_tap(serial, px, py, jitter=3)
                        if log_fn: log_fn(serial, f"{op}: {len(pts)} điểm đúng màu (lệch ≤ {worst}) → TAP {tx},{ty}")
                        for attempt in ((1, 2) if gone > 0 else ()):   # GONE: màu phải đổi (nút biến mất) sau khi bấm
                            t_g = time.time()
                            while time.time() - t_g < gone and _colors_ok(serial, pts, tol)[0]:
                                _isleep(serial, max(0.15, _poll_gap(serial)))
                            if not _colors_ok(serial, pts, tol)[0]:
                                if log_fn: log_fn(serial, f"{op}: ✅ màu đã đổi sau {time.time() - t_g:.1f}s → bấm thành công")
                                break
                            if attempt == 1:
                                if log_fn: log_fn(serial, f"{op}: màu chưa đổi sau {gone:g}s → bấm lại 1 lần")
                                precise_tap(serial, px, py, jitter=0)
                            else:
                                msg = f"{op}: bấm 2 lần mà màu vẫn y nguyên sau {gone:g}s → thao tác chưa ăn"
                                if op == "WAIT_TAP_COLORS" and fail:
                                    if log_fn: log_fn(serial, msg + f" → chạy {os.path.basename(fail)}")
                                    _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
                                elif log_fn:
                                    log_fn(serial, "[WARN] " + msg)
                        break
                    if stop_ev is not None and stop_ev.is_set():
                        break
                    if time.time() >= end:
                        msg = f"{op}: {len(pts)} điểm chưa đúng màu ±{tol} — {bad}"
                        if fb:
                            px, py = _adapt_xy(serial, tx0, ty0)
                            tx, ty = precise_tap(serial, px, py, jitter=3)
                            if log_fn: log_fn(serial, msg + f" → vẫn bấm toạ độ {tx},{ty}")
                        elif op == "WAIT_TAP_COLORS" and fail:
                            if log_fn: log_fn(serial, msg + f" → chạy {os.path.basename(fail)}")
                            _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
                        elif op == "WAIT_TAP_COLORS":
                            raise ScriptStop(f"chờ {timeout:g}s — " + msg)
                        elif log_fn:
                            log_fn(serial, msg + " → bỏ qua")
                        break
                    _isleep(serial, _poll_gap(serial))

        elif op == "IF_COLORS" and len(tokens) >= 4:
            # IF_COLORS sai_số x1,y1,màu ... a.txt [b.txt]   (dấu - = không chạy gì)
            tol = int(float(tokens[1]))
            pts, rest = split_pts(tokens[2:])
            files = [t for t in rest if t == "-" or t.lower().endswith(".txt")]
            if not pts:
                if log_fn: log_fn(serial, "[WARN] IF_COLORS: thiếu điểm màu (dạng x,y,RRGGBB)")
            else:
                ok, worst, bad = _colors_ok(serial, pts, tol)
                target = files[0] if ok and files else (files[1] if not ok and len(files) > 1 else None)
                if target == "-":
                    target = None
                if log_fn: log_fn(serial, f"IF_COLORS {'ĐÚNG' if ok else 'KHÔNG đúng'} {len(pts)} điểm"
                                          + ("" if ok else f" ({bad})") + (f" → {os.path.basename(target)}" if target else ""))
                if target:
                    _run_script_file(serial, _resolve_script(target, base_dir), delay_mul, global_rand, log_fn)

        elif op == "SCREEN_DEF" and len(tokens) >= 4:
            # SCREEN_DEF tên sai_số x1,y1,màu ... | SCREEN_DEF tên IMG ảnh x y r điểm
            nm = tokens[1]
            if tokens[2].upper() == "IMG" and len(tokens) >= 8:
                d = {"kind": "img", "tpl": tokens[3], "x": int(float(tokens[4])), "y": int(float(tokens[5])),
                     "r": float(tokens[6]), "score": float(tokens[7]), "base": base_dir}
            else:
                pts, _ = split_pts(tokens[3:])
                d = {"kind": "colors", "tol": int(float(tokens[2])), "pts": pts}
                if not pts:
                    d = None
            if d is None:
                if log_fn: log_fn(serial, f"[WARN] SCREEN_DEF {nm}: thiếu dấu hiệu (điểm màu x,y,RRGGBB hoặc IMG ảnh x y r điểm)")
            else:
                _SCREEN_DEFS.setdefault(serial, {})[nm] = d
                if log_fn: log_fn(serial, f"SCREEN_DEF: đã nhớ màn hình «{nm}»")

        elif op == "WAIT_SCREEN" and len(tokens) >= 2:
            # WAIT_SCREEN tên giây [lỗi.txt]
            nm = tokens[1]
            timeout = float(tokens[2]) if len(tokens) >= 3 else 10.0
            fail = tokens[3] if len(tokens) >= 4 and tokens[3].lower().endswith(".txt") else ""
            d = _SCREEN_DEFS.get(serial, {}).get(nm)
            if d is None:
                if log_fn: log_fn(serial, f"[WARN] WAIT_SCREEN: chưa có SCREEN_DEF «{nm}» (đặt SCREEN_DEF ở đầu script) → bỏ qua")
            else:
                end = time.time() + timeout
                stop_ev = _STOP_EVENTS.get(serial)
                note = ""
                while True:
                    ok, note = _screen_match(serial, d)
                    if ok:
                        if log_fn: log_fn(serial, f"WAIT_SCREEN: đã ở màn hình «{nm}»")
                        _state_to(serial, nm, log_fn)
                        break
                    if stop_ev is not None and stop_ev.is_set():
                        break
                    if time.time() >= end:
                        msg = f"WAIT_SCREEN: chờ {timeout:g}s chưa thấy màn hình «{nm}» ({note})"
                        if fail:
                            if log_fn: log_fn(serial, msg + f" → chạy {os.path.basename(fail)}")
                            _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
                            break
                        raise ScriptStop(msg)
                    _isleep(serial, _poll_gap(serial))

        elif op == "SCREEN_SWITCH" and len(tokens) >= 2:
            # SCREEN_SWITCH giây tên1=a.txt tên2=b.txt ... [ELSE=c.txt]
            timeout = float(tokens[1])
            mapping, else_ = [], ""
            for t in tokens[2:]:
                k, _, v = t.partition("=")
                if not v:
                    continue
                if k.upper() == "ELSE":
                    else_ = v
                else:
                    mapping.append((k, v))
            names = [k for k, _ in mapping]
            missing = [k for k in names if k not in _SCREEN_DEFS.get(serial, {})]
            if missing and log_fn:
                log_fn(serial, f"[WARN] SCREEN_SWITCH: chưa có SCREEN_DEF cho {', '.join(missing)}")
            end = time.time() + timeout
            stop_ev = _STOP_EVENTS.get(serial)
            hit = None
            while True:
                hit = _which_screen(serial, names)
                if hit or (stop_ev is not None and stop_ev.is_set()) or time.time() >= end:
                    break
                _isleep(serial, _poll_gap(serial))
            if hit:
                path = dict(mapping)[hit]
                _state_to(serial, hit, log_fn)
                if log_fn: log_fn(serial, f"SCREEN_SWITCH: đang ở «{hit}» → chạy {os.path.basename(path)}")
                _run_script_file(serial, _resolve_script(path, base_dir), delay_mul, global_rand, log_fn)
            elif not (stop_ev is not None and stop_ev.is_set()):
                if else_:
                    _state_to(serial, "?", log_fn, f"lạ → {os.path.basename(else_)}")
                    if log_fn: log_fn(serial, f"SCREEN_SWITCH: {timeout:g}s không nhận ra màn hình nào → chạy {os.path.basename(else_)}")
                    _run_script_file(serial, _resolve_script(else_, base_dir), delay_mul, global_rand, log_fn)
                elif log_fn:
                    log_fn(serial, f"SCREEN_SWITCH: {timeout:g}s không nhận ra màn hình nào → chạy tiếp")

        elif op in APP_OPS and len(tokens) >= 2:
            # APP_START gói | APP_STOP gói | APP_RESTART gói [giây] | ENSURE_APP gói [giây] | OPEN_URL link
            arg = tokens[1]

            def run_(args):
                return _raw_adb(serial, args, timeout=25)
            wait_s = float(tokens[2]) if len(tokens) >= 3 and op in ("APP_RESTART", "ENSURE_APP") else 8.0
            if op != "OPEN_URL" and not PKG_RE.match(arg):
                if log_fn: log_fn(serial, f"[WARN] {op}: '{arg}' không phải tên gói app (vd com.abc.game)")
            elif op == "ENSURE_APP":
                fg = foreground_pkg(run_)
                if fg == arg:
                    if log_fn: log_fn(serial, f"ENSURE_APP: {arg} đang mở → bỏ qua")
                else:
                    run_(["shell", app_shell("APP_START", arg)])
                    if log_fn: log_fn(serial, f"ENSURE_APP: đang ở '{fg or '?'}' → mở lại {arg}, chờ {wait_s:g}s")
                    _isleep(serial, wait_s)
            elif op == "APP_RESTART":
                run_(["shell", app_shell("APP_STOP", arg)])
                _isleep(serial, 1.0)
                run_(["shell", app_shell("APP_START", arg)])
                if log_fn: log_fn(serial, f"APP_RESTART: mở lại {arg}, chờ {wait_s:g}s")
                _isleep(serial, wait_s)
            else:
                out = run_(["shell", app_shell(op, arg)])
                bad = any(w in (out or "").lower() for w in ("error", "no activities found", "exception"))
                if log_fn: log_fn(serial, f"{op} {arg}" + (f" → LỖI: {out.strip()[:100]}" if bad else " OK"))

        elif op == "PINCH" and len(tokens) >= 5:
            # PINCH x y d1 d2 [ms] [góc]
            cx, cy = _adapt_xy(serial, int(float(tokens[1])), int(float(tokens[2])))
            src = _script_src(serial)
            k = (get_screen_size(serial)[0] / float(src[0])) if src else 1.0
            d1, d2 = float(tokens[3]) * k, float(tokens[4]) * k
            ms = int(float(tokens[5])) if len(tokens) >= 6 else 500
            ang = float(tokens[6]) if len(tokens) >= 7 else 0.0
            ok, how = do_pinch(serial, lambda args: _raw_adb(serial, args, timeout=25), _scrcpy_link(serial), _SL,
                               cx, cy, d1, d2, ms, ang)
            if log_fn: log_fn(serial, f"PINCH ({cx},{cy}) {int(d1)}→{int(d2)}px "
                                      f"{'phóng to' if d2 > d1 else 'thu nhỏ'}: " + (f"OK qua {how}" if ok else f"LỖI {how}"))

        elif op in ("TAP_COLOR", "WAIT_TAP_COLOR") and len(tokens) >= 5:
            # TAP_COLOR x y RRGGBB sai_số [FB]  |  WAIT_TAP_COLOR x y RRGGBB sai_số giây [FB] [lỗi.txt]
            # Điểm (x, y) đúng màu (lệch mỗi kênh ≤ sai_số) → bấm. Do Coord Recorder xuất (chế độ MÀU → bấm).
            col = tokens[3].lstrip("#").upper()[:6]
            tol = int(float(tokens[4]))
            rest = tokens[5:]
            timeout = 0.0
            if op == "WAIT_TAP_COLOR" and rest:
                try:
                    timeout = float(rest[0])
                    rest = rest[1:]
                except ValueError:
                    pass
            fb = any(t.upper() == "FB" for t in rest)
            fail = next((t for t in rest if t.lower().endswith(".txt")), "")
            px, py = _adapt_xy(serial, int(float(tokens[1])), int(float(tokens[2])))
            end = time.time() + timeout
            best, rgb = 999, None
            stop_ev = _STOP_EVENTS.get(serial)
            while True:
                rgb = _screen_rgb_at(serial, px, py) or rgb
                if rgb:
                    dif = _color_diff(rgb, col)
                    best = min(best, dif)
                    if dif <= tol:
                        tx, ty = precise_tap(serial, px, py, jitter=3)
                        if log_fn:
                            log_fn(serial, f"{op} đúng màu #{col} (lệch {dif}) → TAP {tx},{ty}")
                        break
                if time.time() >= end or (stop_ev is not None and stop_ev.is_set()):
                    seen = f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}" if rgb else "không chụp được màn hình"
                    msg = f"{op} ({px},{py}): đang là {seen}, cần #{col} ±{tol} (lệch nhỏ nhất {best})"
                    if stop_ev is not None and stop_ev.is_set():
                        break
                    if fb:
                        tx, ty = precise_tap(serial, px, py, jitter=3)
                        if log_fn:
                            log_fn(serial, msg + f" → vẫn bấm toạ độ {tx},{ty}")
                    elif op == "WAIT_TAP_COLOR" and fail:
                        if log_fn:
                            log_fn(serial, msg + f" → chạy {os.path.basename(fail)}")
                        _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
                    elif op == "WAIT_TAP_COLOR":
                        raise ScriptStop(f"chờ {timeout:g}s — " + msg)
                    elif log_fn:
                        log_fn(serial, msg + " → bỏ qua")
                    break
                _isleep(serial, _poll_gap(serial))

        elif op in ("TAP_IF", "WAIT_TAP_IF", "IF_IMG_AT") and len(tokens) >= 4:
            # Ảnh phải hiện ĐÚNG chỗ (quanh x,y trong bán kính r) mới bấm — lệnh do Coord Recorder xuất
            a = _parse_at_tokens(tokens)
            tpls = [t_ for t_ in a["tpl"].split("|") if t_]    # nhiều ảnh cho 1 nút: a.png|b.png
            a["tpl"] = tpls[0]
            name = os.path.basename(a["tpl"]) + (f" (+{len(tpls) - 1} ảnh)" if len(tpls) > 1 else "")
            ox, oy = a["off"]
            px, py = _adapt_xy(serial, a["x"], a["y"])          # điểm chạm trên máy
            sx_, sy_ = a["x"] + ox, a["y"] + oy                 # tâm ảnh mẫu (toạ độ script)
            timeout = a.get("timeout", 0) if op == "WAIT_TAP_IF" else 0
            start = time.time()
            best = 0.0
            hit = None
            col_hit = None
            col = a.get("col")
            col_best, col_seen = 999, None
            stop_ev = _STOP_EVENTS.get(serial)

            used = [os.path.basename(tpls[0])]

            def find_any(fresh=False):
                """Thử lần lượt các ảnh của nút → (dx, dy, fx, fy, score) — fx None nếu không ảnh nào khớp."""
                r0 = None
                for edge_ in ((False, True) if a.get("edge") else (False,)):   # ảnh thường → (EDGE) đường viền
                    for k_, tp_ in enumerate(tpls):
                        _TL.edge = edge_
                        _TL.scale = a.get("scale")
                        try:
                            r_ = find_template_at(serial, tp_, sx_, sy_, a["radius"], a["min_score"],
                                                  base_dir=base_dir, fresh=fresh)
                        except FileNotFoundError:
                            if k_ == 0:
                                raise
                            continue
                        finally:
                            _TL.edge = False
                            _TL.scale = None
                        if r_[2] is not None:
                            used[0] = os.path.basename(tp_) + (" (viền)" if edge_ else "")
                            return r_
                        if r0 is None or (r_[4] or 0) > (r0[4] or 0):
                            r0 = r_
                    fresh = False                        # lượt viền dùng lại đúng khung hình vừa chụp
                return r0

            def color_now():
                """Màu tại điểm chạm có đúng COL không → (đúng?, độ lệch, rgb)."""
                rgb_ = _screen_rgb_at(serial, px, py)
                if not rgb_:
                    return False, 999, None
                dif_ = _color_diff(rgb_, col[0])
                return dif_ <= col[1], dif_, rgb_

            def present():
                """Nút còn trên màn hình không (ảnh hoặc màu)?"""
                if find_any(fresh=True)[2] is not None:
                    return True
                return bool(col) and color_now()[0]

            def wait_gone(tx_, ty_):
                """GONE: bấm xong nút phải biến mất trong a['gone'] giây; chưa mất → bấm lại 1 lần."""
                g = a.get("gone")
                if not g:
                    return True
                for attempt in (1, 2):
                    t_g = time.time()
                    while time.time() - t_g < g:
                        _isleep(serial, max(0.15, _poll_gap(serial)))
                        if stop_ev is not None and stop_ev.is_set():
                            return True
                        if not present():
                            if log_fn: log_fn(serial, f"{op}: ✅ {name} đã biến mất sau {time.time() - t_g:.1f}s → bấm thành công")
                            return True
                    if attempt == 1:
                        if log_fn: log_fn(serial, f"{op}: {name} chưa biến mất sau {g:g}s → bấm lại 1 lần")
                        precise_tap(serial, tx_, ty_, jitter=0)
                msg_ = f"{op}: bấm 2 lần mà {name} vẫn còn sau {g:g}s → thao tác chưa ăn"
                if op == "WAIT_TAP_IF" and a["files"]:
                    if log_fn: log_fn(serial, msg_ + f" → chạy {os.path.basename(a['files'][0])}")
                    _run_script_file(serial, _resolve_script(a["files"][0], base_dir), delay_mul, global_rand, log_fn)
                elif log_fn:
                    log_fn(serial, "[WARN] " + msg_)
                return False

            if a.get("still"):                         # chờ hiệu ứng / chuyển cảnh dừng rồi mới tìm
                k_ = (get_screen_size(serial)[0] / float(_script_src(serial)[0])) if _script_src(serial) else 1.0
                ok_s, d_s, w_s = wait_still(serial, px + ox * k_, py + oy * k_, a["radius"] * k_ + 60,
                                            timeout=max(3.0, min(8.0, timeout or 3.0)))
                if log_fn:
                    log_fn(serial, f"{op}: {'màn hình đứng yên' if ok_s else 'chờ đứng yên quá lâu (vẫn tìm tiếp)'} "
                                   f"sau {w_s:.1f}s ({d_s:.1f}% đổi)")
            tries = 0
            n_conf = int(a.get("confirm", 1) or 1)
            while True:
                if col:                                # 1) màu tại điểm chạm (nhanh nhất) → 2) ảnh → 3) viền
                    okc_, dif, rgb = color_now()
                    if rgb:
                        if dif < col_best:
                            col_best, col_seen = dif, rgb
                        if okc_:
                            for _ in range(n_conf - 1):        # CONFIRM: màu phải giữ nguyên vài khung
                                _isleep(serial, 0.1)
                                if not color_now()[0]:
                                    okc_ = False
                                    break
                            if okc_:
                                col_hit = dif
                                break
                dx, dy, fx, fy, score = find_any(fresh=tries > 0)
                tries += 1
                best = max(best, score or 0.0)
                if fx is not None and n_conf > 1:      # CONFIRM=n: thấy n khung liên tiếp, cùng chỗ, mới tính
                    tol_px = max(15, int(30 * _template_ratio(serial)))
                    for _ in range(n_conf - 1):
                        _isleep(serial, 0.1)
                        h2 = find_any(fresh=True)
                        if h2[2] is None or (not a.get("lead") and abs(h2[2] - fx) + abs(h2[3] - fy) > tol_px):
                            if log_fn: log_fn(serial, f"{op}: {used[0]} chỉ thoáng qua (không giữ {n_conf} khung) → chưa bấm")
                            fx = None
                            break
                if fx is not None:
                    hit = (dx, dy, fx, fy, score)
                    break
                if stop_ev is not None and stop_ev.is_set():
                    break
                if timeout <= 0:                       # TAP_IF: thử 3 khung hình liên tiếp (hiệu ứng nhấp nháy)
                    if tries >= 3:
                        break
                    _isleep(serial, 0.15)
                    continue
                if time.time() - start >= timeout:
                    break
                _isleep(serial, _poll_gap(serial))
            if stop_ev is not None and stop_ev.is_set() and not hit and col_hit is None:
                return slept_ms                        # bấm Stop lúc đang chờ → thoát êm
            if col and not hit and col_hit is None and col_seen:
                best_col_txt = f"; màu đang #{col_seen[0]:02X}{col_seen[1]:02X}{col_seen[2]:02X} cần #{col[0]} ±{col[1]}"
            else:
                best_col_txt = ""
            if op == "IF_IMG_AT":
                files = a["files"]
                ok_ = bool(hit or col_hit is not None)
                target = files[0] if ok_ and files else (files[1] if not ok_ and len(files) > 1 else None)
                if log_fn: log_fn(serial, f"IF_IMG_AT {'THẤY' if hit else ('ĐÚNG MÀU' if ok_ else 'KHÔNG thấy')} {name} (điểm {best:.3f})"
                                          + (f" → {os.path.basename(target)}" if target else ""))
                if target:
                    _run_script_file(serial, _resolve_script(target, base_dir), delay_mul, global_rand, log_fn)
            elif hit:
                dx, dy, fx, fy, score = hit
                lead_txt = ""
                if a.get("lead") and not a["exact"]:   # vật đang chạy → đo vận tốc qua khung sau, bấm đón đầu
                    t1 = time.time()
                    time.sleep(0.1)
                    h2 = find_any(fresh=True)
                    if h2 and h2[2] is not None:
                        t2 = time.time()
                        vx, vy = (h2[2] - fx) / (t2 - t1), (h2[3] - fy) / (t2 - t1)
                        fx, fy = h2[2], h2[3]
                        if abs(vx) + abs(vy) > 20:     # > 20 px/giây mới coi là đang chạy
                            lt = a["lead"] / 1000.0
                            fx, fy = int(fx + vx * lt), int(fy + vy * lt)
                            lead_txt = f" (đón đầu {a['lead']}ms, tốc độ {vx:+.0f},{vy:+.0f} px/s)"
                tx, ty = (px, py) if a["exact"] else (fx - (dx - px), fy - (dy - py))
                w_, h_ = get_screen_size(serial)
                tx, ty = max(0, min(w_ - 1, tx)), max(0, min(h_ - 1, ty))
                tx, ty = precise_tap(serial, tx, ty, jitter=0 if a.get("lead") else None)
                if log_fn: log_fn(serial, f"{op}: thấy {used[0]} điểm {score:.3f} → chạm ({tx},{ty}){lead_txt}")
                log_ok(f"({tx},{ty}) score={score:.3f}")
                wait_gone(tx, ty)
            elif col_hit is not None:
                tx, ty = precise_tap(serial, px, py, jitter=3)
                if log_fn: log_fn(serial, f"{op}: ĐÚNG MÀU #{col[0]} (lệch {col_hit}) tại điểm bấm → chạm ({tx},{ty})")
                log_ok(f"({tx},{ty}) theo màu")
                wait_gone(tx, ty)
            elif a.get("fb"):
                px, py = precise_tap(serial, px, py)
                if log_fn: log_fn(serial, f"{op}: không thấy {name} (điểm cao nhất {best:.3f}){best_col_txt} → vẫn bấm toạ độ ({px},{py})")
                log_ok(f"({px},{py}) theo toạ độ")
            elif op == "TAP_IF":
                if log_fn: log_fn(serial, f"TAP_IF: không thấy {name} quanh ({a['x']},{a['y']}) — điểm cao nhất {best:.3f}{best_col_txt} → bỏ qua")
            else:
                msg = (f"WAIT_TAP_IF: đợi {timeout:g}s không thấy {name} quanh ({a['x']},{a['y']}) — "
                       f"điểm cao nhất {best:.3f}{best_col_txt}")
                try:                                   # ảnh có nằm chỗ khác trên màn hình không? (bản đồ bị kéo lệch...)
                    old_r = _SEARCH_REGION.pop(serial, None)
                    try:
                        gx, gy, gs, _, _ = find_template_on_screen(serial, a["tpl"], a["min_score"], 1.0, 1.0, 1,
                                                                   base_dir=base_dir)
                    finally:
                        if old_r is not None:
                            _SEARCH_REGION[serial] = old_r
                    if gx is not None:
                        d = int(((gx - dx) ** 2 + (gy - dy) ** 2) ** 0.5)
                        msg += (f" — ảnh CÓ trên màn hình ở ({gx},{gy}), lệch {d}px khỏi điểm lệnh "
                                f"→ tăng bán kính r lên ~{d + 40} (Coord: Sửa dòng này)")
                    else:
                        msg += " — cả màn hình cũng không thấy (chưa tới màn này / ảnh mẫu dính hình động)"
                except Exception:
                    pass
                fail = a["files"][0] if a["files"] else None
                if fail:
                    if log_fn: log_fn(serial, msg + f" → chạy {os.path.basename(fail)}")
                    _run_script_file(serial, _resolve_script(fail, base_dir), delay_mul, global_rand, log_fn)
                else:
                    raise ScriptStop(msg + (" (điểm gần đạt → giảm min_score hoặc lấy lại ảnh mẫu nhỏ hơn)"
                                            if best >= a["min_score"] - 0.15 else ""))

        elif op == "TAP" and len(tokens) >= 3:
            x, y = _adapt_xy(serial, int(tokens[1]), int(tokens[2]))
            adb_fast_shell(serial, f"input tap {x} {y}")
            if log_fn:
                log_fn(serial, f"TAP {x},{y}")
            log_ok(f"({x},{y})")

        elif op == "TAP_RANDOM_POINTS" and len(tokens) >= 5:
            # TAP_RANDOM_POINTS x1 y1 x2 y2 x3 y3 ...
            # Randomly pick one coordinate pair and tap it
            pairs = []
            i = 1
            while i + 1 < len(tokens):
                try:
                    px, py = int(tokens[i]), int(tokens[i+1])
                    pairs.append((px, py))
                    i += 2
                except:
                    break
            if pairs:
                rx, ry = random.choice(pairs)
                rx, ry = scale_coord_device(serial, rx, ry)
                # các điểm đã lệch ngẫu nhiên sẵn → bấm gọn đúng điểm, KHÔNG lệch thêm / rê như human_tap
                # (human_tap lệch thêm tới 30px + DOWN/MOVE/UP → game hiểu là kéo, bấm trượt)
                rx, ry = precise_tap(serial, rx, ry, jitter=0)
                if log_fn:
                    log_fn(serial, f"TAP {rx},{ry}")
                log_ok(f"random from {len(pairs)} pts → ({rx},{ry})")
            else:
                if log_fn: log_fn(serial, "[WARN] TAP_RANDOM_POINTS no valid points")

        elif op in ("NOTIFY", "TELEGRAM", "ALERT"):
            # NOTIFY message text here
            msg = " ".join(tokens[1:]) if len(tokens) > 1 else "Alert"
            ok = send_telegram(f"[{serial}] {msg}")
            ntfy_ok = send_ntfy(f"Toolclick: {serial}", msg)
            if log_fn:
                log_fn(serial, f"NOTIFY TG={'OK' if ok else '-'} ntfy={'OK' if ntfy_ok else '-'}: {msg[:40]}")
            log_ok(f"tg={'ok' if ok else 'fail'} ntfy={'ok' if ntfy_ok else '-'}")

        elif op == "NTFY":
            # NTFY message text here
            msg = " ".join(tokens[1:]) if len(tokens) > 1 else "Alert"
            ntfy_ok = send_ntfy(f"Toolclick: {serial}", msg)
            if log_fn:
                log_fn(serial, f"NTFY {'OK' if ntfy_ok else 'FAIL'}: {msg[:40]}")
            log_ok(f"ntfy={'ok' if ntfy_ok else 'fail'}")

        elif op in ("NOTIFY_AFTER", "NOTIFY_DELAY", "HEN_GIO"):
            # NOTIFY_AFTER <giây hoặc mm:ss hoặc hh:mm:ss> <nội dung>
            # Ví dụ: NOTIFY_AFTER 1820 Máy chủ cần thao tác tiếp
            #        NOTIFY_AFTER 30:20 Cần thao tác tiếp theo
            if len(tokens) < 3:
                if log_fn: log_fn(serial, "[WARN] NOTIFY_AFTER <giây|mm:ss> <nội dung>")
            else:
                time_str = tokens[1]
                msg = " ".join(tokens[2:])
                # Parse thời gian
                delay_sec = 0
                try:
                    if ":" in time_str:
                        parts = time_str.split(":")
                        if len(parts) == 2:
                            delay_sec = int(parts[0]) * 60 + int(parts[1])
                        elif len(parts) == 3:
                            delay_sec = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
                    else:
                        delay_sec = int(float(time_str))
                except Exception:
                    delay_sec = 0
                if delay_sec <= 0:
                    if log_fn: log_fn(serial, "[WARN] NOTIFY_AFTER thời gian không hợp lệ")
                else:
                    _nick = ((_APP_REF.config_data.get("nicknames", {}) if _APP_REF else {}) or {}).get(serial, serial)
                    schedule_telegram(delay_sec, f"⏰ [{_nick}] {msg}", log_fn, serial)
                    if log_fn:
                        log_fn(serial, f"NOTIFY_AFTER đã hẹn: {delay_sec}s → {msg[:40]}")
                    log_ok(f"scheduled {delay_sec}s")

        elif op == "LONG_PRESS" and len(tokens) >= 4:
            x, y, dur = int(tokens[1]), int(tokens[2]), int(tokens[3])
            x, y = _adapt_xy(serial, x, y)
            dur = int(dur * delay_mul)
            # Long press human-like: DOWN + micro moves + UP
            try:
                ox = random.randint(-6, 6)
                oy = random.randint(-6, 6)
                adb_fast_shell(serial, f"input motionevent DOWN {x+ox} {y+oy}")
                time.sleep(dur / 1000.0 * 0.5)
                # Micro move giữa chừng
                adb_fast_shell(serial, f"input motionevent MOVE {x+ox+random.randint(-3,3)} {y+oy+random.randint(-3,3)}")
                time.sleep(dur / 1000.0 * 0.5)
                adb_fast_shell(serial, f"input motionevent UP {x+ox} {y+oy}")
            except Exception:
                adb_fast_shell(serial, f"input swipe {x} {y} {x} {y} {dur}")
            log_ok(f"({x},{y}) {dur}ms")

        elif op == "RANDOM_TAP" and len(tokens) >= 5:
            x, y, w, h = map(int, tokens[1:5])
            rx, ry = rand_uniform_in_rect(x, y, w, h)
            human_tap(serial, rx, ry, log_fn)
            log_ok(f"({rx},{ry})")

        elif op == "RANDOM_TAP_G" and len(tokens) >= 5:
            x, y, w, h = map(int, tokens[1:5])
            bx = float(tokens[5]) if len(tokens) >= 6 else 0.0
            by = float(tokens[6]) if len(tokens) >= 7 else 0.0
            sigma = float(tokens[7]) if len(tokens) >= 8 else None
            rx, ry = rand_gauss_in_rect(x, y, w, h, bx, by, sigma)
            human_tap(serial, rx, ry, log_fn)
            log_ok(f"gauss ({rx},{ry})")

        elif op in ("TAP_SCREEN_RANDOM", "RANDOM_TAP_SCREEN", "TAP_ANYWHERE"):
            margin = int(tokens[1]) if len(tokens) >= 2 else 0
            rx, ry = rand_point_screen(serial, margin)
            human_tap(serial, rx, ry, log_fn)
            log_ok(f"({rx},{ry})")

        elif op in ("TAP_ADAPT", "TAP_ADAPTIVE"):
            # TAP_ADAPT: chạm ngẫu nhiên vùng trung tâm-dưới (thường dùng cho feed)
            w, h = get_screen_size(serial)
            cx = w // 2 + random.randint(-int(w*0.15), int(w*0.15))
            cy = int(h * 0.55) + random.randint(-int(h*0.12), int(h*0.18))
            cx = max(20, min(w-21, cx))
            cy = max(20, min(h-21, cy))
            adb_fast_shell(serial, f"input tap {cx} {cy}")
            log_ok(f"ADAPT ({cx},{cy})")

        elif op in ("RANDOM_SWIPE_SCREEN", "SWIPE_RANDOM_SCREEN"):
            # RANDOM_SWIPE_SCREEN [min_times] [max_times]
            min_t = int(tokens[1]) if len(tokens) >= 2 else 3
            max_t = int(tokens[2]) if len(tokens) >= 3 else min_t + 3
            if min_t > max_t:
                min_t, max_t = max_t, min_t
            times = random.randint(max(1, min_t), max(1, max_t))
            for _ in range(times):
                x1, y1, x2, y2 = pick_swipe_points_by_dir(serial, random.choice(["UP", "DOWN"]), 0.25, 60)
                dur = random.randint(280, 520)
                adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
                time.sleep(random.uniform(0.15, 0.4))
            log_ok(f"RANDOM_SWIPE x{times}")

        elif op == "SWIPE" and len(tokens) >= 5:
            x1, y1, x2, y2 = map(int, tokens[1:5])
            dur = int(tokens[5]) if len(tokens) >= 6 else 400
            x1, y1 = _adapt_xy(serial, x1, y1)
            x2, y2 = _adapt_xy(serial, x2, y2)
            adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
            if log_fn:
                log_fn(serial, f"SWIPE {x1},{y1} → {x2},{y2}")
            log_ok(f"({x1},{y1})→({x2},{y2})")

        elif op == "SWIPE_R" and len(tokens) >= 7:
            x1, y1, x2, y2 = map(int, tokens[1:5])
            x1, y1 = _adapt_xy(serial, x1, y1)
            x2, y2 = _adapt_xy(serial, x2, y2)
            mn, mx = int(tokens[5]), int(tokens[6])
            if mn > mx: mn, mx = mx, mn
            dur = int(random.randint(mn, mx) * delay_mul)
            adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
            log_ok(f"rand dur {dur}ms")

        elif op == "SWIPE_DIR_R":
            if len(tokens) < 4:
                if log_fn: log_fn(serial, "[WARN] SWIPE_DIR_R <DIR> <minS> <maxS> [jitter] [minRatio]")
            else:
                direction = tokens[1].upper()
                minS, maxS = float(tokens[2]), float(tokens[3])
                jitter = int(tokens[4]) if len(tokens) >= 5 else 80
                minRatio = float(tokens[5]) if len(tokens) >= 6 else 0.25
                x1, y1, x2, y2 = pick_swipe_points_by_dir(serial, direction, minRatio, jitter)
                dur = int(random.uniform(minS, maxS) * 1000 * delay_mul)
                adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
                log_ok(f"{direction} ({x1},{y1})->({x2},{y2}) {dur}ms")

        elif op in ("SWIPE_CURVE", "HUMAN_SWIPE", "SWIPE_HUMAN"):
            # SWIPE_CURVE x1 y1 x2 y2 [duration_ms=450] [jitter=40]
            if len(tokens) < 5:
                if log_fn: log_fn(serial, "[WARN] SWIPE_CURVE x1 y1 x2 y2 [dur_ms] [jitter]")
            else:
                x1, y1, x2, y2 = map(int, tokens[1:5])
                x1, y1 = _adapt_xy(serial, x1, y1)
                x2, y2 = _adapt_xy(serial, x2, y2)
                dur = int(float(tokens[5]) * delay_mul) if len(tokens) >= 6 else int(450 * delay_mul)
                jitter = int(tokens[6]) if len(tokens) >= 7 else 40
                ok = human_swipe_curve(serial, x1, y1, x2, y2, duration_ms=dur, jitter=jitter)
                log_ok(f"curve ({x1},{y1})->({x2},{y2}) {dur}ms {'OK' if ok else 'fallback'}")

        elif op in ("SWIPE_DIR_CURVE", "HUMAN_SWIPE_DIR", "SWIPE_HUMAN_DIR"):
            # SWIPE_DIR_CURVE UP|DOWN|LEFT|RIGHT [minS=0.35] [maxS=0.8] [minRatio=0.28] [jitter=60]
            if len(tokens) < 2:
                if log_fn: log_fn(serial, "[WARN] SWIPE_DIR_CURVE <DIR> [minS] [maxS] [minRatio] [jitter]")
            else:
                direction = tokens[1].upper()
                minS = float(tokens[2]) if len(tokens) >= 3 else 0.35
                maxS = float(tokens[3]) if len(tokens) >= 4 else 0.8
                minRatio = float(tokens[4]) if len(tokens) >= 5 else 0.28
                jitter = int(tokens[5]) if len(tokens) >= 6 else 60
                ok, (x1, y1, x2, y2, dur) = human_swipe_dir_random(serial, direction, minS, maxS, minRatio, jitter)
                log_ok(f"curve {direction} ({x1},{y1})->({x2},{y2}) {dur}ms")

        elif op in ("SCROLL_DIR", "SWIPE_SCROLL"):
            # SCROLL_DIR UP|DOWN|LEFT|RIGHT [distance_ratio=0.4] [duration_ms=400]
            direction = tokens[1].upper() if len(tokens) > 1 else "DOWN"
            ratio = float(tokens[2]) if len(tokens) > 2 else 0.4
            dur = int(float(tokens[3]) * delay_mul) if len(tokens) > 3 else int(400 * delay_mul)
            x1, y1, x2, y2 = pick_swipe_points_by_dir(serial, direction, min_ratio=ratio, jitter_px=30)
            adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
            log_ok(f"scroll {direction}")

        elif op in ("SLEEP", "DELAY", "WAIT") and len(tokens) >= 2:
            ms = int(float(tokens[1]) * delay_mul)
            if ms >= 60000 and log_fn:
                log_fn(serial, f"SLEEP {ms // 60000} phút {ms % 60000 // 1000} giây...")
            _isleep(serial, ms / 1000.0)
            slept_ms += ms
            if log_fn: log_fn(serial, f"DELAY {ms}ms")

        elif op in ("WAIT_R_S", "SLEEP_R_S") and len(tokens) >= 3:
            mn, mx = float(tokens[1]), float(tokens[2])
            if mn > mx: mn, mx = mx, mn
            sec = random.uniform(mn, mx) * delay_mul
            _isleep(serial, sec)
            slept_ms += int(sec * 1000)
            if log_fn: log_fn(serial, f"WAIT_R_S {sec:.2f}s")

        elif op in ("WAIT_S", "SLEEP_S") and len(tokens) >= 2:
            sec = float(tokens[1]) * delay_mul
            _isleep(serial, sec)
            slept_ms += int(sec * 1000)
            if log_fn: log_fn(serial, f"WAIT_S {sec:.2f}s")

        elif op == "TEXT" and len(tokens) >= 2:
            raw = " ".join(tokens[1:])
            txt = raw.replace("_", " ").replace("\\", "\\\\").replace('"', '\\"')
            adb_shell(serial, f'input text "{txt}"')
            log_ok(txt[:40])

        elif op == "KEY" and len(tokens) >= 2:
            key = tokens[1].upper()
            keymap = {"ENTER": "66", "BACK": "4", "HOME": "3", "MENU": "82", "SEARCH": "84",
                      "DEL": "67", "SPACE": "62", "TAB": "61", "POWER": "26",
                      "ESC": "111", "ESCAPE": "111"}
            code = keymap.get(key, key)
            adb_fast_shell(serial, f"input keyevent {code}")
            log_ok(key)

        # ===== Screenshot =====
        elif op == "SNAP_SAVE" and len(tokens) >= 2:
            out_path = tokens[1]
            raw = screencap_bytes(serial)
            if raw:
                os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
                with open(out_path, "wb") as f:
                    f.write(raw)
                log_ok(out_path)
            else:
                if log_fn: log_fn(serial, "[ERROR] SNAP_SAVE failed")

        # ===== Template matching =====
        elif op in ("FIND", "FIND_TAP", "FIND_TAP_IF", "IF_FIND_TAP"):
            if len(tokens) < 2:
                if log_fn: log_fn(serial, "[WARN] FIND/FIND_TAP needs template")
            else:
                tmpl = tokens[1]
                min_score = float(tokens[2]) if len(tokens) >= 3 else 0.60
                smin = float(tokens[3]) if len(tokens) >= 4 else 0.80
                smax = float(tokens[4]) if len(tokens) >= 5 else 1.25
                nsc = int(tokens[5]) if len(tokens) >= 6 else 7
                post_ms = int(tokens[6]) if len(tokens) >= 7 else 0
                cx, cy, score, tw, th = find_template_on_screen(serial, tmpl, min_score, smin, smax, nsc, base_dir=base_dir)
                if cx is not None:
                    if op in ("FIND_TAP", "FIND_TAP_IF", "IF_FIND_TAP"):
                        # Chia template thành nhiều điểm, click random 1 điểm
                        rx, ry = pick_random_point_in_template(cx, cy, tw, th)
                        human_tap(serial, rx, ry, log_fn)
                        if log_fn: log_fn(serial, f"{op}: random tap ({rx},{ry}) in template")
                    msg = f"score={score:.3f} at ({cx},{cy})"
                    if log_fn: log_fn(serial, f"{op}: FOUND & TAP {msg}")
                    log_csv(serial, {"time": ts, "cmd": op, "x": cx, "y": cy, "x2": "", "y2": "",
                                     "w": tw or "", "h": th or "", "dur": "", "slept_ms": post_ms,
                                     "note": f"score={score:.3f}", "status": "OK"})
                    if post_ms > 0:
                        time.sleep(post_ms / 1000.0)
                        slept_ms += post_ms
                else:
                    # Không thấy → bỏ qua, chạy lệnh tiếp theo
                    if log_fn: log_fn(serial, f"{op}: not found (best={score:.3f}) → continue")
                    log_csv(serial, {"time": ts, "cmd": op, "x": "", "y": "", "x2": "", "y2": "",
                                     "w": "", "h": "", "dur": "", "slept_ms": 0,
                                     "note": f"score={score}", "status": "SKIP"})

        elif op in ("FIND_WAIT", "FIND_TAP_WAIT"):
            # FIND_WAIT tmpl minScore timeout_sec [success_action_file]
            if len(tokens) < 4:
                if log_fn: log_fn(serial, "[WARN] FIND_WAIT tmpl minScore timeout_sec")
            else:
                tmpl = tokens[1]
                min_score = float(tokens[2])
                timeout = float(tokens[3])
                success_file = _resolve_script(tokens[4], base_dir) if len(tokens) >= 5 else None
                start = time.time()
                found = False
                while time.time() - start < timeout and not found:
                    cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, min_score, 0.9, 1.1, 5, base_dir=base_dir)
                    if cx is not None:
                        found = True
                        if op == "FIND_TAP_WAIT":
                            adb_fast_shell(serial, f"input tap {cx} {cy}")
                        if log_fn: log_fn(serial, f"{op}: found score={score:.3f}")
                        if success_file and os.path.isfile(success_file) and INCLUDE_DEPTH < MAX_INCLUDE_DEPTH:
                            INCLUDE_DEPTH += 1
                            try:
                                with open(success_file, "r", encoding="utf-8") as f:
                                    for line in f:
                                        line = line.strip()
                                        if line and not line.startswith("#"):
                                            exec_command_on_device(serial, line.split(), delay_mul, global_rand, log_fn, base_dir=base_dir)
                            finally:
                                INCLUDE_DEPTH -= 1
                        break
                    time.sleep(0.4)
                if not found and log_fn:
                    log_fn(serial, f"{op}: timeout after {timeout}s")

        elif op in ("WAIT_TAP", "WAIT_FIND_TAP", "WAIT_CLICK"):
            # WAIT_TAP template [minScore=0.65] [timeout_sec=0]
            # timeout_sec=0 hoặc bỏ trống = đợi vô hạn cho đến khi thấy
            # Thấy thì click, rồi tiếp tục lệnh tiếp theo
            if len(tokens) < 2:
                if log_fn: log_fn(serial, "[WARN] WAIT_TAP template [minScore] [timeout_sec]")
            else:
                tmpl = tokens[1]
                min_score = float(tokens[2]) if len(tokens) >= 3 else 0.65
                timeout = float(tokens[3]) if len(tokens) >= 4 else 0
                start = time.time()
                found = False
                if log_fn: log_fn(serial, f"WAIT_TAP: đợi {os.path.basename(tmpl)} ...")
                while not found:
                    if timeout > 0 and (time.time() - start) >= timeout:
                        break
                    cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, min_score, 0.9, 1.1, 5, base_dir=base_dir)
                    if cx is not None:
                        found = True
                        rx, ry = pick_random_point_in_template(cx, cy, 0, 0)
                        human_tap(serial, rx, ry, log_fn)
                        if log_fn: log_fn(serial, f"WAIT_TAP: found & random tap score={score:.3f} at ({rx},{ry})")
                        break
                    time.sleep(0.5)
                if not found and log_fn:
                    log_fn(serial, f"WAIT_TAP: timeout after {timeout}s → continue")

        # ===== INCLUDE =====
        elif op == "INCLUDE" and len(tokens) >= 2:
            inc_path = _resolve_script(tokens[1], base_dir)
            if not os.path.isfile(inc_path):
                if log_fn: log_fn(serial, f"[ERROR] INCLUDE not found: {inc_path}")
            elif INCLUDE_DEPTH >= MAX_INCLUDE_DEPTH:
                if log_fn: log_fn(serial, f"[WARN] INCLUDE depth limit reached")
            else:
                INCLUDE_DEPTH += 1
                try:
                    if log_fn: log_fn(serial, f"INCLUDE -> {os.path.basename(inc_path)}")
                    with open(inc_path, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line and not line.startswith("#"):
                                exec_command_on_device(serial, line.split(), delay_mul, global_rand, log_fn, base_dir=base_dir)
                finally:
                    INCLUDE_DEPTH -= 1

        elif op == "FIND_INCLUDE":
            if len(tokens) < 4:
                if log_fn: log_fn(serial, "[WARN] FIND_INCLUDE tmpl minScore success.txt [fail.txt]")
            else:
                tmpl = tokens[1]
                minScore = float(tokens[2])
                success_txt = _resolve_script(tokens[3], base_dir)
                fail_txt = _resolve_script(tokens[4], base_dir) if len(tokens) >= 5 and tokens[4].lower().endswith(".txt") else None
                cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, minScore, base_dir=base_dir)
                target = success_txt if cx is not None else fail_txt
                if target and os.path.isfile(target) and INCLUDE_DEPTH < MAX_INCLUDE_DEPTH:
                    INCLUDE_DEPTH += 1
                    try:
                        if log_fn: log_fn(serial, f"FIND_INCLUDE -> {os.path.basename(target)} (score={score:.3f})")
                        with open(target, "r", encoding="utf-8") as f:
                            for line in f:
                                line = line.strip()
                                if line and not line.startswith("#"):
                                    exec_command_on_device(serial, line.split(), delay_mul, global_rand, log_fn, base_dir=base_dir)
                    finally:
                        INCLUDE_DEPTH -= 1
                else:
                    if log_fn: log_fn(serial, f"FIND_INCLUDE: no action (score={score:.3f})")

        elif op in ("IF_IMG", "IF"):
            # IF_IMG template minScore then.txt [else.txt]
            if len(tokens) < 4:
                if log_fn: log_fn(serial, "[WARN] IF_IMG template minScore then.txt [else.txt]")
            else:
                tmpl = tokens[1]
                minScore = float(tokens[2])
                then_txt = _resolve_script(tokens[3], base_dir)
                else_txt = _resolve_script(tokens[4], base_dir) if len(tokens) >= 5 else None
                cx, cy, score, _, _ = find_template_on_screen(serial, tmpl, minScore, base_dir=base_dir)
                target = then_txt if cx is not None else else_txt
                branch = "THEN" if cx is not None else "ELSE"
                if target and os.path.isfile(target) and INCLUDE_DEPTH < MAX_INCLUDE_DEPTH:
                    INCLUDE_DEPTH += 1
                    try:
                        if log_fn: log_fn(serial, f"IF_IMG {branch} -> {os.path.basename(target)} (score={score:.3f})")
                        with open(target, "r", encoding="utf-8") as f:
                            for line in f:
                                line = line.strip()
                                if line and not line.startswith("#"):
                                    exec_command_on_device(serial, line.split(), delay_mul, global_rand, log_fn, base_dir=base_dir)
                    finally:
                        INCLUDE_DEPTH -= 1
                else:
                    if log_fn: log_fn(serial, f"IF_IMG {branch}: skip (score={score:.3f})")

        # ===== OCR commands =====
        elif op in ("FIND_TEXT", "FIND_TAP_TEXT", "OCR_FIND", "OCR_TAP"):
            # FIND_TEXT "text to find" [min_conf=0.45] [post_ms]
            if len(tokens) < 2:
                if log_fn: log_fn(serial, "[WARN] FIND_TEXT \"text\" [min_conf] [post_ms]")
            elif not OCR_AVAILABLE:
                if log_fn: log_fn(serial, "[ERROR] OCR not available. Install: pip install easyocr  or  pytesseract + tesseract")
            else:
                text = " ".join(tokens[1:])
                # Parse optional trailing numbers
                min_conf = 0.45
                post_ms = 0
                parts = text.rsplit(None, 2)
                if len(parts) >= 2:
                    try:
                        float(parts[-1])
                        # last is number
                        if len(parts) >= 3:
                            try:
                                float(parts[-2])
                                min_conf = float(parts[-2])
                                post_ms = int(float(parts[-1]) * delay_mul)
                                text = " ".join(parts[:-2])
                            except:
                                post_ms = int(float(parts[-1]) * delay_mul)
                                text = " ".join(parts[:-1])
                        else:
                            post_ms = int(float(parts[-1]) * delay_mul)
                            text = parts[0]
                    except:
                        pass
                text = text.strip('"\'')
                cx, cy, conf, bbox = ocr_find_text(serial, text, min_conf=min_conf)
                if cx is not None:
                    if op in ("FIND_TAP_TEXT", "OCR_TAP"):
                        ox, oy = random.randint(-6, 6), random.randint(-6, 6)
                        adb_fast_shell(serial, f"input tap {cx+ox} {cy+oy}")
                    if log_fn: log_fn(serial, f"{op}: '{text}' conf={conf:.2f} at ({cx},{cy})")
                    log_csv(serial, {"time": ts, "cmd": op, "x": cx, "y": cy, "x2": "", "y2": "",
                                     "w": "", "h": "", "dur": "", "slept_ms": post_ms,
                                     "note": f"text={text} conf={conf:.2f}", "status": "OK"})
                    if post_ms > 0:
                        time.sleep(post_ms / 1000.0)
                        slept_ms += post_ms
                else:
                    if log_fn: log_fn(serial, f"{op}: '{text}' not found (best_conf={conf:.2f})")

        elif op in ("FIND_TEXT_WAIT", "OCR_WAIT", "WAIT_TEXT"):
            # FIND_TEXT_WAIT "text" timeout_sec [min_conf] [success.txt]
            if len(tokens) < 3:
                if log_fn: log_fn(serial, "[WARN] FIND_TEXT_WAIT \"text\" timeout_sec [min_conf] [success.txt]")
            elif not OCR_AVAILABLE:
                if log_fn: log_fn(serial, "[ERROR] OCR not available")
            else:
                # Simple parsing: last numeric is timeout, rest is text
                timeout = 5.0
                min_conf = 0.45
                success_file = None
                text_parts = tokens[1:]
                # Find trailing file and numbers
                if text_parts and text_parts[-1].lower().endswith(".txt"):
                    success_file = _resolve_script(text_parts[-1], base_dir)
                    text_parts = text_parts[:-1]
                if text_parts:
                    try:
                        timeout = float(text_parts[-1])
                        text_parts = text_parts[:-1]
                    except:
                        pass
                if text_parts:
                    try:
                        min_conf = float(text_parts[-1])
                        text_parts = text_parts[:-1]
                    except:
                        pass
                text = " ".join(text_parts).strip('"\'')
                if not text:
                    if log_fn: log_fn(serial, "[WARN] FIND_TEXT_WAIT empty text")
                else:
                    start = time.time()
                    found = False
                    while time.time() - start < timeout and not found:
                        cx, cy, conf, _ = ocr_find_text(serial, text, min_conf=min_conf)
                        if cx is not None:
                            found = True
                            if log_fn: log_fn(serial, f"{op}: found '{text}' conf={conf:.2f}")
                            if success_file and os.path.isfile(success_file) and INCLUDE_DEPTH < MAX_INCLUDE_DEPTH:
                                INCLUDE_DEPTH += 1
                                try:
                                    with open(success_file, "r", encoding="utf-8") as f:
                                        for line in f:
                                            line = line.strip()
                                            if line and not line.startswith("#"):
                                                exec_command_on_device(serial, line.split(), delay_mul, global_rand, log_fn, base_dir=base_dir)
                                finally:
                                    INCLUDE_DEPTH -= 1
                            break
                        time.sleep(0.5)
                    if not found and log_fn:
                        log_fn(serial, f"{op}: timeout '{text}' after {timeout}s")

        else:
            if log_fn: log_fn(serial, f"[WARN] Unknown cmd: {' '.join(tokens)}")

    except ScriptStop:
        raise
    except Exception as e:
        if log_fn: log_fn(serial, f"[ERROR] {op}: {e}")
        log_csv(serial, {"time": ts, "cmd": op, "x": "", "y": "", "x2": "", "y2": "", "w": "", "h": "",
                         "dur": "", "slept_ms": slept_ms, "note": str(e)[:100], "status": "ERROR"})

    # Global random delay
    gr_min, gr_max = global_rand
    if gr_max > 0 and gr_max >= gr_min:
        ms = random.randint(gr_min, gr_max)
        time.sleep(ms / 1000.0)
        slept_ms += ms

    return slept_ms

# -------------------- Worker --------------------
class DeviceWorker:
    def __init__(self, serial, file_var, loop_var, delay_var, global_rand_min_var, global_rand_max_var, log_fn, status_var, app_ref=None):
        self.serial = serial
        self.file_var = file_var
        self.loop_var = loop_var
        self.delay_var = delay_var
        self.global_rand_min_var = global_rand_min_var
        self.global_rand_max_var = global_rand_max_var
        self.log = log_fn
        self.status_var = status_var
        self.app_ref = app_ref
        self._stop = threading.Event()
        self._thread = None
        self.watch_list = []
        self._last_action_time = time.time()
        self._idle_notified = False
        self.start_line = 1        # chạy từ lệnh số mấy (chỉ lượt đầu; Loop quay lại từ lệnh 1)
        self.cur_line = 0          # lệnh đang chạy (đếm như danh sách lệnh của Coord: bỏ dòng trống / #)
        self.resume_line = None    # lần mở tool trước đang ở lệnh này (⏯ Chạy tiếp)
        self.resume_info = None
        self._jump = None          # đang chạy mà muốn nhảy sang lệnh khác
        self.end_reason = ""       # lý do lần chạy gần nhất kết thúc (hiện trong cửa sổ Chạy từ dòng)

    def start_from(self, n):
        """Chạy script từ lệnh số n. Đang chạy thì nhảy ngay sau khi lệnh hiện tại xong."""
        n = max(1, int(n))
        if self.is_running():
            self._jump = n
            self.log(self.serial, f"⏭ Sẽ nhảy tới lệnh {n} (sau khi lệnh {self.cur_line} xong)")
        else:
            self.start_line = n
            self.start()

    def touch_activity(self):
        """Gọi khi có thao tác click/swipe."""
        self._last_action_time = time.time()
        self._idle_notified = False

    def is_running(self):
        return bool(self._thread and self._thread.is_alive())

    def _check_watches(self):
        """Kiểm tra các ảnh watch, nếu thấy thì click."""
        if not self.watch_list:
            return
        for tmpl, min_score in self.watch_list:
            if not os.path.isfile(tmpl):
                continue
            try:
                cx, cy, score, _, _ = find_template_on_screen(self.serial, tmpl, min_score, 0.9, 1.1, 5)
                if cx is not None:
                    adb_fast_shell(self.serial, f"input tap {cx} {cy}")
                    self.log(self.serial, f"[WATCH] Found & tapped {os.path.basename(tmpl)} score={score:.2f} at ({cx},{cy})")
                    send_telegram(f"👀 [{self.serial}] Thấy & click: {os.path.basename(tmpl)}")
                    if self.app_ref:
                        self.app_ref.notify_master(self.serial, f"Thấy & click {os.path.basename(tmpl)}")
                    time.sleep(0.3)
            except Exception as e:
                self.log(self.serial, f"[WATCH] Error checking {os.path.basename(tmpl)}: {e}")

    def start(self):
        """Start worker. Luôn reset trước."""
        # Dừng nếu đang chạy và đợi luồng cũ thoát hẳn (tránh 2 luồng chạy song song)
        if self.is_running():
            self._stop.set()
            self._thread.join(timeout=5)
            if self._thread.is_alive():
                self.log(self.serial, "Luồng cũ chưa dừng xong, thử lại sau.")
                return
        
        path = self.file_var.get().strip()
        if not path or not os.path.isfile(path):
            self.end_reason = f"Không tìm thấy file: {path or '(chưa chọn)'}"
            self.log(self.serial, "Không có file: " + (path or "(chưa chọn file cho máy này)"))
            return
        self.end_reason = ""
        _STOP_EVENTS[self.serial] = self._stop
        
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_guarded, daemon=True)
        self._thread.start()
        self.status_var.set("Running")
        self.log(self.serial, f"OK: {os.path.basename(path)}")

    def stop(self):
        if self.is_running():
            self._stop.set()
            self.log(self.serial, "Stop requested.")
            self.status_var.set("Stopping...")
        else:
            self.log(self.serial, "Không có tác vụ chạy.")
            self.status_var.set("Idle")

    def _run_guarded(self):
        """Chạy script + luồng canh STATE_MAX / STATE_WATCH (kẹt quá lâu ở 1 màn hình → phục hồi)."""
        self._state_cfg = ({}, 0.0)
        self._recovering = False
        self._wd_on = True
        gen = _WD_GEN[self.serial] = _WD_GEN.get(self.serial, 0) + 1
        _STUCK.pop(self.serial, None)
        _STATE.pop(self.serial, None)
        _STATE_T.pop(self.serial, None)
        wd = threading.Thread(target=self._state_watchdog, args=(gen,), daemon=True)
        wd.start()
        try:
            self._run()
        finally:
            self._wd_on = False
            wd.join(2)
            _STUCK.pop(self.serial, None)

    def _state_watchdog(self, gen=None):
        serial, last_det = self.serial, 0.0
        while self._wd_on and not self._stop.is_set() and _WD_GEN.get(serial) == gen:
            self._stop.wait(0.5)
            lims, watch = getattr(self, "_state_cfg", ({}, 0.0))
            if not lims or self._recovering or _STUCK.get(serial):
                continue
            now = time.time()
            names = list(_SCREEN_DEFS.get(serial, {}))
            if watch and names and now - last_det >= watch:
                last_det = now
                try:
                    hit = _which_screen(serial, names)
                except Exception:
                    hit = _STATE.get(serial)
                if not self._recovering:
                    _state_to(serial, hit or "?", self.log, "" if hit else "không khớp màn hình nào")
            st = _STATE.get(serial)
            if st is None:
                continue
            lim = lims.get(st, lims.get("*"))
            spent = time.time() - _STATE_T.get(serial, now)
            if lim and spent > lim and self._wd_on and _WD_GEN.get(serial) == gen:
                why = f"⏰ Kẹt ở «{st}» {spent:.0f}s > giới hạn {lim:g}s"
                self.log(serial, why + " → phục hồi")
                _STUCK[serial] = why

    def _run(self):
        _SEARCH_REGION.pop(self.serial, None)   # mỗi lần chạy bắt đầu tìm toàn màn hình
        path = self.file_var.get().strip()
        self.log(self.serial, f"Chạy: {os.path.basename(path) if path else 'không có file'}")
        
        if not path or not os.path.isfile(path):
            self.log(self.serial, "Không có file!")
            self.status_var.set("Idle")
            return
        
        loop = self.loop_var.get()
        try:
            delay_mul = float(self.delay_var.get())
        except:
            delay_mul = 1.0
        gr_min = clamp_int(self.global_rand_min_var.get(), 0, 60000)
        gr_max = clamp_int(self.global_rand_max_var.get(), 0, 60000)
        if gr_min > gr_max:
            gr_min, gr_max = gr_max, gr_min

        consecutive_fail = 0
        check_interval = 8 if VIEWER_FRIENDLY else 1
        cmd_count = 0
        self.watch_list = []  # reset mỗi lần start
        while not self._stop.is_set():
            # Health check - chỉ kiểm tra sau vài lệnh
            cmd_count += 1
            if cmd_count > 5 and cmd_count % 10 == 0:
                if not is_device_connected(self.serial):
                    self.log(self.serial, "[CONN] Kiểm tra kết nối...")
                    if not ensure_device_connected(self.serial, self.log, max_wait=3):
                        self.end_reason = "Mất kết nối ADB"
                        self.log(self.serial, "[CONN] Mất kết nối. Dừng.")
                        break

            # Kiểm tra idle timeout
            idle_sec = 0
            if self.app_ref and hasattr(self.app_ref, "idle_timeout_var"):
                try:
                    idle_sec = int(self.app_ref.idle_timeout_var.get() or 0)
                except Exception:
                    idle_sec = 0
            if idle_sec > 0 and not self._idle_notified:
                idle_elapsed = time.time() - self._last_action_time
                if idle_elapsed > idle_sec:
                    self._idle_notified = True
                    self.log(self.serial, f"[IDLE] Không thao tác trong {idle_sec}s")
                    send_ntfy(f"Toolclick: {self.serial}", f"Khong thao tac {idle_sec}s")
                    if self.app_ref:
                        self.app_ref.notify_master(self.serial, f"Không thao tác {idle_sec}s")
                        try:
                            self.app_ref.after(0, lambda s=self.serial, t=idle_sec: self.app_ref._show_corner_notify(s, f"Không thao tác {t}s"))
                        except Exception:
                            pass
                    if self.app_ref and getattr(self.app_ref, "idle_stop_var", None) and self.app_ref.idle_stop_var.get():
                        self.log(self.serial, "[IDLE] Tự dừng")
                        break

            try:
                self.log(self.serial, f"[RUN] Mở file: {os.path.basename(path)}")
                with open(path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                self.log(self.serial, f"[RUN] {len(lines)} dòng")
                src_res = script_res_from_lines(lines)
                set_script_res(src_res)
                _TL.no_calib = any("Coordinate Recorder" in ln for ln in lines[:5])
                if _TL.no_calib and calib_for(self.serial):
                    self.log(self.serial, "[SCALE] Script của Coord → bỏ qua 'hiệu chỉnh dòng máy' (bấm đúng toạ độ Coord)")
                # độ phân giải có thể vừa bị tool khác đổi (View Phone) → không dùng số nhớ cũ
                dw, dh, changed = refresh_display(self.serial)
                if changed:
                    self.log(self.serial, f"[SCALE] Màn hình máy vừa đổi → {dw}x{dh}, đã cập nhật")
                if src_res:
                    if (min(src_res), max(src_res)) != (min(dw, dh), max(dw, dh)):
                        self.log(self.serial, f"[SCALE] Script ghi ở {src_res[0]}x{src_res[1]}, máy đang {dw}x{dh} "
                                              f"→ tự quy đổi toạ độ + ảnh mẫu")
                cmds = [(i, raw) for i, raw in enumerate(lines)
                        if raw.strip() and not raw.strip().startswith("#")]
                on_fail = None                 # (script phục hồi, số lần tối đa) — do dòng ON_FAIL đặt
                fail_streak = getattr(self, "_fail_streak", 0)
                lims_, watch_ = {}, 0.0         # STATE_MAX tên giây · STATE_WATCH giây (đọc trước cả file)
                for _, raw_ in cmds:
                    tk_ = parse_script_line(raw_.strip()) or []
                    try:
                        if len(tk_) >= 3 and tk_[0].upper() == "STATE_MAX":
                            nm_ = tk_[1] if tk_[1] in ("?", "*") else screen_name(tk_[1])
                            lims_[nm_] = max(1.0, float(tk_[2]))
                        elif len(tk_) >= 2 and tk_[0].upper() == "STATE_WATCH":
                            watch_ = max(1.0, float(tk_[1]))
                    except ValueError:
                        self.log(self.serial, f"[WARN] Sai dòng: {raw_.strip()}")
                if lims_ and lims_ != getattr(self, "_state_cfg", ({}, 0))[0]:
                    self.log(self.serial, "⏰ Giới hạn màn hình: " + ", ".join(f"{k} {v:g}s" for k, v in lims_.items())
                             + (f" · tự dò màn hình mỗi {watch_:g}s" if watch_ else " · (chưa có STATE_WATCH: chỉ biết màn hình qua WAIT_SCREEN / SCREEN_SWITCH)"))
                self._state_cfg = (lims_, watch_)
                k = 0
                if self.start_line > 1 and cmds:
                    k = min(self.start_line, len(cmds)) - 1
                    self.log(self.serial, f"⏭ Bắt đầu từ lệnh {k + 1}/{len(cmds)}: {cmds[k][1].strip()[:60]}")
                    self.start_line = 1
                while k < len(cmds):
                        if self._jump:
                            k = min(self._jump, len(cmds)) - 1
                            self._jump = None
                            self.log(self.serial, f"⏭ Nhảy tới lệnh {k + 1}/{len(cmds)}: {cmds[k][1].strip()[:60]}")
                        raw = cmds[k][1]
                        k += 1
                        self.cur_line = k
                        if self._stop.is_set():
                            break
                        # Quick check every few commands
                        if consecutive_fail > 3:
                            if not is_device_connected(self.serial):
                                self.end_reason = "Máy mất kết nối ADB"
                                break
                            consecutive_fail = 0
                        line = raw.strip()
                        if not line or line.startswith("#"):
                            continue
                        tokens = parse_script_line(line)
                        if not tokens:
                            continue
                        # Không log mỗi lệnh để tăng tốc
                        # self.log(self.serial, f"→ {tokens[0]} {tokens[1] if len(tokens)>1 else ''}")
                        # Đăng ký WATCH_TAP (không thực thi ngay)
                        if tokens[0].upper() in ("STATE_MAX", "STATE_WATCH"):     # đã đọc trước, luồng canh xử lý
                            continue
                        if tokens[0].upper() == "ON_FAIL" and len(tokens) >= 2:   # nhánh thoát khi script bị DỪNG
                            first_ = on_fail is None
                            on_fail = (_resolve_script(tokens[1], os.path.dirname(path)),
                                       int(float(tokens[2])) if len(tokens) >= 3 else 3)
                            if first_ and fail_streak == 0:
                                self.log(self.serial, f"🛟 Lỗi → chạy {os.path.basename(on_fail[0])} rồi chạy lại từ đầu "
                                         f"(tối đa {on_fail[1]} lần liền)")
                            continue
                        if tokens and tokens[0].upper() == "WATCH_TAP" and len(tokens) >= 2:
                            tmpl = resolve_template_path(tokens[1], os.path.dirname(path))
                            score = float(tokens[2]) if len(tokens) >= 3 else 0.65
                            if os.path.isfile(tmpl) and (tmpl, score) not in self.watch_list:
                                self.watch_list.append((tmpl, score))
                                self.log(self.serial, f"[WATCH] Registered: {os.path.basename(tmpl)} (score>={score})")
                            else:
                                self.log(self.serial, f"[WATCH] Template not found: {tmpl}")
                            continue
                        try:
                            # Kiểm tra watch trước mỗi lệnh
                            self._check_watches()
                            if _STUCK.get(self.serial):
                                raise ScriptStop(_STUCK[self.serial])
                            exec_command_on_device(
                                self.serial, tokens,
                                delay_mul=delay_mul,
                                global_rand=(gr_min, gr_max),
                                log_fn=self.log,
                                base_dir=os.path.dirname(path)
                            )
                            consecutive_fail = 0
                        except ScriptStop as e:
                            _STUCK.pop(self.serial, None)
                            if on_fail and fail_streak < on_fail[1] and not self._stop.is_set():
                                fail_streak += 1
                                self._recovering = True          # luồng canh tạm nghỉ khi đang phục hồi
                                _state_to(self.serial, "LỖI", self.log, f"lệnh {k}: {str(e)[:60]}")
                                self.log(self.serial, f"🛟 Lệnh {k} lỗi: {e} → chạy {os.path.basename(on_fail[0])}, "
                                                      f"rồi chạy lại từ đầu (lần {fail_streak}/{on_fail[1]})")
                                try:
                                    _run_script_file(self.serial, on_fail[0], delay_mul, (gr_min, gr_max), self.log)
                                except ScriptStop as e2:
                                    self.log(self.serial, f"🛟 Script phục hồi cũng lỗi: {e2}")
                                finally:
                                    _STUCK.pop(self.serial, None)
                                    _STATE_T[self.serial] = time.time()      # đếm lại thời gian ở màn hình
                                    self._recovering = False
                                k = 0
                                continue
                            self.end_reason = f"Lệnh {k}: {e}" + (f" (đã phục hồi {fail_streak} lần vẫn lỗi)" if on_fail else "")
                            self.log(self.serial, f"⛔ DỪNG script: {e}")
                            if self.app_ref:
                                self.app_ref.notify_master(self.serial, f"Dừng script: {e}")
                                try:
                                    self.app_ref.after(0, lambda s=self.serial, t=str(e): self.app_ref._show_corner_notify(s, "⛔ " + t))
                                except Exception:
                                    pass
                            self._stop.set()
                            break
                        except Exception as e:
                            consecutive_fail += 1
                            self.log(self.serial, f"[WARN] Lệnh {k} lỗi ({consecutive_fail}): {line[:50]} → {e}")
                            if consecutive_fail >= 5:
                                self.end_reason = f"5 lệnh lỗi liên tiếp, lệnh {k}: {e}"
                                self.log(self.serial, "[CONN] Too many failures, checking connection...")
                                break
                if k >= len(cmds) and not self._stop.is_set():
                    self._fail_streak = 0          # chạy trọn 1 vòng không lỗi → đếm lại số lần phục hồi
                else:
                    self._fail_streak = fail_streak
                if not loop:
                    break
            except Exception as e:
                self.end_reason = f"Lỗi đọc/chạy file: {e}"
                self.log(self.serial, f"[ERROR] While running: {e}")
                consecutive_fail += 1
                if consecutive_fail >= 3:
                    break
                time.sleep(2)
        self.status_var.set("Idle")
        if not self.end_reason:
            self.end_reason = ("Bấm Stop" if self._stop.is_set() else "Chạy hết script") + f" (lệnh {self.cur_line})"
        self.log(self.serial, f"Worker stopped — {self.end_reason}")
        if self.app_ref:
            self.app_ref.notify_master(self.serial, "Đã dừng script")


# -------------------- Chú thích lệnh khi rê chuột (dùng chung Coord + ToolClick) --------------------
CMD_HELP = {
    "TAP": "TAP x y — Chạm 1 cái tại toạ độ (x, y).",
    "TAP_RANDOM_POINTS": "TAP_RANDOM_POINTS x1 y1 x2 y2 ... — Chọn ngẫu nhiên 1 trong các điểm rồi chạm (cho giống người).",
    "TAP_RANDOM": "TAP_RANDOM — Chạm ngẫu nhiên 1 trong các điểm đã ghi.",
    "SWIPE": "SWIPE x1 y1 x2 y2 ms — Vuốt thẳng từ điểm 1 tới điểm 2 trong ms mili-giây.\nVuốt tại chỗ (x1=x2, y1=y2) = nhấn giữ.",
    "SWIPE_CURVE": "SWIPE_CURVE x1 y1 x2 y2 ms — Vuốt theo đường cong giống tay người (đường đi hơi khác mỗi lần).",
    "CURVE": "CURVE (vuốt cong) — Vuốt theo đường cong giống tay người; xuất ra ToolClick thành SWIPE_CURVE.",
    "LONG_PRESS": "LONG_PRESS x y ms — Nhấn giữ tại (x, y) trong ms mili-giây.",
    "SLEEP": "SLEEP ms — Thời gian đợi, tính bằng mili-giây (1000 ms = 1 giây, 60000 = 1 phút, 3600000 = 1 giờ).",
    "WAIT_R_S": "WAIT_R_S min max — Đợi ngẫu nhiên từ min tới max GIÂY (cho giống người).",
    "WAIT_S": "WAIT_S giây — Đợi số giây.",
    "TEXT": "TEXT nội_dung — Gõ chữ vào ô đang chọn (dấu _ = khoảng trắng).",
    "KEY": "KEY mã — Bấm phím Android: 4 = Back, 3 = Home, 187 = Đa nhiệm, 66 = Enter.",
    "TAP_IF": "TAP_IF ảnh x y r điểm [XY] [OFF=dx,dy] [COL=màu,sai_số] [FB] — Chụp màn hình, tìm ảnh quanh (x, y) trong bán kính r.\n"
              "Có COL: thấy ảnh HOẶC (x, y) đúng màu là bấm. Ảnh có thể là a.png|b.png (nhiều trạng thái).\n"
              "STILL: chờ đứng yên rồi mới tìm. LEAD=ms: vật đang chạy → bấm đón đầu. Ảnh có file .mask.png thì bỏ qua phần động.\n"
              "EDGE: ảnh thường không khớp thì thử tiếp theo ĐƯỜNG VIỀN (bỏ qua màu/độ sáng) → nút đổi màu, nhấp nháy, phát sáng vẫn nhận ra.\n"
              "SCALE=0.85-1.15: nút phóng to / thu nhỏ (nhịp đập) → thử ảnh mẫu nhiều cỡ (chậm hơn 2–3 lần, chỉ bật cho nút cần).\n"
              "Thứ tự thử: màu COL (nhanh) → ảnh → đường viền. CONFIRM=n: phải thấy n khung liên tiếp (~0.1s/khung) mới bấm → tránh bấm nhầm hình thoáng qua.\n"
              "GONE=giây: bấm xong nút phải BIẾN MẤT trong ngần ấy giây; chưa mất → bấm lại 1 lần, vẫn còn → (WAIT) chạy lỗi.txt / cảnh báo.\n"
              "Thấy → bấm. Không thấy → bỏ qua (có FB thì vẫn bấm theo toạ độ).\n"
              "XY = bấm đúng toạ độ ghi; OFF = ảnh lệch so với điểm bấm.",
    "WAIT_TAP_IF": "WAIT_TAP_IF ảnh x y giây r điểm [XY] [OFF] [FB] [lỗi.txt] — Chờ tối đa 'giây' cho tới khi thấy ảnh quanh (x, y) rồi bấm.\n"
                   "Hết giờ: có FB → bấm theo toạ độ; có lỗi.txt → chạy file đó; không có → DỪNG script.",
    "IF_IMG_AT": "IF_IMG_AT ảnh x y r điểm [XY] [OFF] a.txt [b.txt] — Thấy ảnh quanh (x, y) → chạy a.txt, không thấy → chạy b.txt.",
    "IF_IMG": "IF_IMG ảnh a.txt [b.txt] — Thấy ảnh (cả màn hình) → chạy a.txt, không thấy → b.txt.",
    "IF": "IF ảnh a.txt [b.txt] — Thấy ảnh → chạy a.txt, không thấy → b.txt.",
    "FIND_TAP": "FIND_TAP ảnh [điểm] — Tìm ảnh trên cả màn hình, thấy thì bấm vào giữa ảnh.",
    "FIND_TAP_IF": "FIND_TAP_IF ảnh [điểm] — Tìm ảnh, thấy thì bấm, không thấy bỏ qua.",
    "WAIT_TAP": "WAIT_TAP ảnh [giây] — Chờ tới khi thấy ảnh rồi bấm (0 = chờ mãi).",
    "WATCH_TAP": "WATCH_TAP ảnh [điểm] — Canh nền: trước MỖI lệnh sau đó, thấy ảnh này (vd nút X quảng cáo) là bấm.",
    "INCLUDE": "INCLUDE file.txt — Chạy hết file script khác rồi quay lại chạy tiếp.",
    "FIND_INCLUDE": "FIND_INCLUDE ảnh a.txt [b.txt] — Thấy ảnh → chạy a.txt, không thấy → b.txt.",
    "NOTIFY_AFTER": "NOTIFY_AFTER thời_gian nội_dung — Hẹn giờ: sau khoảng thời gian đó sẽ báo về điện thoại/Telegram.",
    "NOTIFY": "NOTIFY nội_dung — Gửi thông báo ngay (Telegram).",
    "TAP_COLOR": "TAP_COLOR x y màu sai_số [FB] — Chụp màn hình, màu quanh (x, y) đúng màu đã lưu (lệch ≤ sai_số) → bấm.\n"
                 "Sai màu → bỏ qua (có FB thì vẫn bấm theo toạ độ).",
    "WAIT_TAP_COLOR": "WAIT_TAP_COLOR x y màu sai_số giây [FB] [lỗi.txt] — Chờ tối đa 'giây' tới khi điểm (x, y) đúng màu rồi bấm.\n"
                      "Hết giờ: có FB → bấm theo toạ độ; có lỗi.txt → chạy file đó; không có → DỪNG script.",
    "WAIT_STILL": "WAIT_STILL x y r [giây] [ngưỡng %] — Chờ vùng quanh (x, y) hết chuyển động (r = 0: cả màn hình) rồi mới chạy tiếp.\n"
                  "Dùng sau chuyển cảnh / hiệu ứng nhận thưởng thay cho SLEEP đoán mò. Hết giờ vẫn chạy tiếp.",
    "TAP_MOTION": "TAP_MOTION x y r [giây] [diện_tích] [LEAD=ms] [FB] — Bấm vào vật ĐANG CHUYỂN ĐỘNG trong vùng quanh (x, y).\n"
                  "LEAD = bấm đón đầu (vật chạy tới đâu sau LEAD ms). Không thấy gì động → bỏ qua (FB: bấm toạ độ).",
    "TAP_COLORS": "TAP_COLORS x y sai_số x1,y1,màu x2,y2,màu ... [FB] [CONFIRM=n] [GONE=giây] — Kiểm tra NHIỀU điểm màu cùng lúc (1 lần chụp). Tất cả đúng → bấm (x, y).\n"
                  "Chắc chắn hơn 1 điểm màu, nhanh hơn dò ảnh nhiều. Sai → bỏ qua (FB: vẫn bấm toạ độ).",
    "WAIT_TAP_COLORS": "WAIT_TAP_COLORS x y sai_số giây x1,y1,màu ... [FB] [CONFIRM=n] [GONE=giây] [lỗi.txt] — Chờ tối đa 'giây' tới khi MỌI điểm đúng màu rồi bấm (x, y).\n"
                       "Hết giờ: FB → bấm toạ độ; lỗi.txt → chạy file đó; không có → DỪNG script.",
    "IF_COLORS": "IF_COLORS sai_số x1,y1,màu ... a.txt [b.txt] — Mọi điểm đúng màu → chạy a.txt, không → chạy b.txt (dấu - = không chạy gì).",
    "SCREEN_DEF": "SCREEN_DEF tên sai_số x1,y1,màu ...  hoặc  SCREEN_DEF tên IMG ảnh x y r điểm — Khai báo DẤU HIỆU nhận ra 1 màn hình\n"
                  "(sảnh, trong trận, nhận thưởng, popup...). Không bấm gì; dùng cho WAIT_SCREEN / SCREEN_SWITCH.\n"
                  "Đặt ở đầu script (hoặc 1 file chung rồi INCLUDE).",
    "WAIT_SCREEN": "WAIT_SCREEN tên giây [lỗi.txt] — Chờ tới khi máy ở đúng màn hình 'tên' (theo SCREEN_DEF).\n"
                   "Hết giờ: có lỗi.txt → chạy file đó; không có → DỪNG script.",
    "STATE_MAX": "STATE_MAX tên giây — Ở màn hình 'tên' (SCREEN_DEF) quá ngần ấy giây = KẸT → coi như lỗi: chạy ON_FAIL rồi chạy lại từ đầu\n"
                 "(không có ON_FAIL → dừng máy + báo). Tên '?' = màn hình lạ (popup...), '*' = mọi màn hình còn lại.\n"
                 "Vd: STATE_MAX sanh 120 · STATE_MAX tran 900 · STATE_MAX ? 30 · STATE_MAX * 300. Đặt ở script chính.",
    "STATE_WATCH": "STATE_WATCH giây — Cứ ngần ấy giây tự dò máy đang ở màn hình nào (theo các SCREEN_DEF) để STATE_MAX đếm giờ.\n"
                   "Không có dòng này thì chỉ biết màn hình khi chạy tới WAIT_SCREEN / SCREEN_SWITCH. Nên 2–5 giây.",
    "ON_FAIL": "ON_FAIL phuc_hoi.txt [n=3] — Nhánh thoát: khi 1 lệnh làm script DỪNG (chờ ảnh/màn hình quá giờ...),\n"
               "chạy phuc_hoi.txt (vd KEY 4, đóng popup, APP_RESTART) rồi chạy lại TỪ ĐẦU. Lỗi liền n lần mới dừng hẳn.\n"
               "Đặt ở đầu script chính. Chạy trọn 1 vòng không lỗi thì đếm lại từ 0.",
    "SCREEN_SWITCH": "SCREEN_SWITCH giây tên1=a.txt tên2=b.txt ... [ELSE=c.txt] — Nhận ra máy đang ở màn hình nào → chạy đúng script của màn đó.\n"
                     "Không nhận ra trong 'giây' → chạy ELSE (vd KEY BACK / đóng popup) để tự phục hồi.",
    "APP_START": "APP_START gói — Mở game / app (vd com.abc.game).",
    "APP_STOP": "APP_STOP gói — Tắt hẳn game / app (force-stop).",
    "APP_RESTART": "APP_RESTART gói [giây=8] — Tắt rồi mở lại game, chờ 'giây' cho game load. Dùng khi game bị treo.",
    "ENSURE_APP": "ENSURE_APP gói [giây=8] — Game KHÔNG ở trên cùng (bị văng / sang app khác) → mở lại rồi chờ; đang mở thì bỏ qua.",
    "OPEN_URL": "OPEN_URL link — Mở 1 đường link (web, hoặc link mở thẳng vào game nếu game hỗ trợ).",
    "PINCH": "PINCH x y d1 d2 [ms] [góc] — Chạm 2 ngón quanh (x, y): khoảng cách 2 ngón đổi từ d1 → d2 px.\n"
             "d2 > d1 = phóng to, d2 < d1 = thu nhỏ; góc 0 = 2 ngón nằm ngang, 90 = dọc.\n"
             "Gửi qua scrcpy nếu bản scrcpy_link hỗ trợ 2 ngón, không thì qua sendevent của Android.",
    "PIXEL_IF": "PIXEL_IF x y màu sai_số a.txt — Điểm (x, y) đúng màu → chạy a.txt.\n⚠ ToolClick CHƯA hỗ trợ (bỏ qua).",
    "LOOP": "LOOP n — Lặp các lệnh tới END_LOOP n lần.\n⚠ ToolClick chưa hiểu: bỏ tick 'Xuất LOOP dạng lệnh LOOP/END_LOOP' để Coord tự trải ra.",
    "END_LOOP": "END_LOOP — Kết thúc khối LOOP.",
    "LABEL": "LABEL tên — Đánh dấu chỗ để GOTO nhảy về.\n⚠ ToolClick chưa hỗ trợ.",
    "GOTO": "GOTO tên n — Nhảy về LABEL tên, n lần (0 = mãi mãi).\n⚠ ToolClick chưa hỗ trợ.",
    "#": "# ... — Ghi chú, không chạy.",
}


def cmd_help_for(text):
    """Dòng trong danh sách lệnh ('  12. SLEEP 300ms ...') → chú thích của lệnh đó."""
    import re as _re
    s = text.strip()
    s = _re.sub(r"^[^\w#]*\d+[.)]?\s*", "", s)          # bỏ số thứ tự / dấu đánh dấu ở đầu
    if s.startswith("#"):
        return CMD_HELP["#"]
    m = _re.search(r"\b([A-Z][A-Z_]{1,})\b", s)
    if not m:
        return ""
    return CMD_HELP.get(m.group(1), "")


class ListHoverTip:
    """Rê chuột vào 1 dòng của Listbox → hiện chú thích lệnh sau 0.4 giây."""

    def __init__(self, lb, get_text=None, delay=400):
        self.lb, self.delay = lb, delay
        self.get_text = get_text or cmd_help_for
        self.tip = None
        self.job = None
        self.idx = None
        lb.bind("<Motion>", self._move, add="+")
        lb.bind("<Leave>", self._hide, add="+")
        lb.bind("<ButtonPress>", self._hide, add="+")
        lb.bind("<MouseWheel>", self._hide, add="+")

    def _move(self, e):
        try:
            i = self.lb.nearest(e.y)
            bb = self.lb.bbox(i)
        except Exception:
            return
        if i < 0 or not bb or not (bb[1] <= e.y <= bb[1] + bb[3]):
            self._hide()
            return
        if i == self.idx and (self.tip or self.job):
            return
        self._hide()
        self.idx = i
        self.job = self.lb.after(self.delay, lambda: self._show(i, e.x_root, e.y_root))

    def _show(self, i, x, y):
        self.job = None
        try:
            txt = self.get_text(self.lb.get(i))
        except Exception:
            txt = ""
        if not txt:
            return
        import tkinter as _tk
        self.tip = tw = _tk.Toplevel(self.lb)
        tw.wm_overrideredirect(True)
        try:
            tw.attributes("-topmost", True)
        except Exception:
            pass
        _tk.Label(tw, text=txt, justify="left", bg="#ffffe0", relief="solid", bd=1,
                  font=("Segoe UI", 9), wraplength=460, padx=6, pady=3).pack()
        tw.wm_geometry(f"+{x + 16}+{y + 14}")

    def _hide(self, e=None):
        if self.job:
            try:
                self.lb.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None
        self.idx = None



# -------------------- Đo độ lệch bấm (chẩn đoán) --------------------
def _raw_adb(serial, args, timeout=10, binary=False):
    """adb THUẦN (không qua scrcpy, không qua shell mở sẵn)."""
    try:
        r = subprocess.run([*adb_prefix(serial), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return r.stdout if binary else (r.stdout or b"").decode("utf-8", "replace")
    except Exception:
        return b"" if binary else ""


_MOTION_RE = (re.compile(r"pointers=\[0:\s*\(([-\d.]+),\s*([-\d.]+)\)"),
              re.compile(r"\bx=([-\d.]+),\s*y=([-\d.]+)"))


def last_touch_xy(serial):
    """Toạ độ cú chạm gần nhất mà Android nhận được (dumpsys input → RecentQueue). None nếu không đọc được."""
    out = _raw_adb(serial, ["shell", "dumpsys", "input"], timeout=12)
    i = out.find("RecentQueue")
    if i < 0:
        return None
    seg = out[i:i + 20000]
    j = seg.find("PendingEvent")
    if j > 0:
        seg = seg[:j]
    for rx in _MOTION_RE:
        m = rx.findall(seg)
        if m:
            x, y = m[-1]
            return float(x), float(y)
    return None


def measure_speed(serial, log):
    """⏱ Đo xem 1 bước script tốn thời gian ở khâu nào (không bấm gì lên màn hình). → dict kết quả."""
    res = {"serial": serial}

    def ms(t0):
        return int((time.time() - t0) * 1000)
    size = get_screen_size(serial, force_refresh=True)
    res["size"] = size
    m = re.search(r"Override density:\s*(\d+)", _raw_adb(serial, ["shell", "wm", "density"])) or \
        re.search(r"(\d+)", _raw_adb(serial, ["shell", "wm", "density"]))
    res["dpi"] = int(m.group(1)) if m else 0
    log(f"Màn hình: {size[0]}x{size[1]} · {res['dpi']}dpi")
    t0 = time.time()
    _raw_adb(serial, ["shell", "echo", "1"])
    res["adb_ms"] = ms(t0)
    log(f"1 lệnh adb mở mới (khởi động adb.exe): {res['adb_ms']} ms")
    try:                                               # 'input' của Android: mỗi lần chạy phải khởi động Java
        with _SHELLS_LOCK:
            sess = _SHELLS.get(serial)
            if sess is None:
                sess = _SHELLS[serial] = _ShellSession(serial)
        sess.run("echo 1", 6)
        t0 = time.time()
        sess.run("input keyevent 0", 8)                # phím 0 = KEYCODE_UNKNOWN: không làm gì trên máy
        res["input_ms"] = ms(t0)
        log(f"Bấm qua adb 'input' (shell mở sẵn): {res['input_ms']} ms / lần")
    except Exception as e:
        res["input_ms"] = None
        log(f"Bấm qua adb 'input': lỗi {e}")
    link = _scrcpy_link(serial, 4.0)
    res["link"] = link is not None
    res["frame_ms"] = res["key_ms"] = None
    if link is None:
        log("🚀 scrcpy: KHÔNG có kết nối cho máy này"
            + (" (thiếu scrcpy_link.py / scrcpy-server cạnh toolclick.py)" if _SL is None else
               " (chưa bật 🚀 trong cài đặt hiệu năng)" if not PERF.get("scrcpy") else ""))
    else:
        try:
            t0 = time.time()
            link.key(0)
            res["key_ms"] = ms(t0)
            log(f"Bấm qua 🚀 scrcpy: {res['key_ms']} ms / lần")
        except Exception:
            pass
        try:
            t0 = time.time()
            arr = link.frame()
            res["frame_ms"] = ms(t0) if arr is not None else None
            if arr is not None:
                log(f"Lấy hình qua 🚀 scrcpy: {res['frame_ms']} ms (khung {arr.shape[1]}x{arr.shape[0]})")
            else:
                log("🚀 scrcpy có kết nối nhưng KHÔNG có hình (thiếu PyAV: pip install av)")
        except Exception:
            pass
    t0 = time.time()
    png = _raw_adb(serial, ["exec-out", "screencap", "-p"], timeout=20, binary=True)
    res["png_ms"] = ms(t0) if png and len(png) > 2000 else None
    log(f"Chụp màn hình PNG (adb screencap): {res['png_ms']} ms" if res["png_ms"] else "Chụp PNG: lỗi")
    res["match_ms"] = None
    if OPENCV_AVAILABLE:
        g = np.random.randint(0, 255, (int(size[1] * 0.5), int(size[0] * 0.5)), np.uint8)
        tp = g[100:160, 100:200].copy()
        cv2.matchTemplate(g[0:400, 0:400], tp, cv2.TM_CCOEFF_NORMED)      # lần đầu chậm (khởi động) → bỏ
        t0 = time.time()
        for _ in range(5):
            cv2.matchTemplate(g[0:400, 0:400], tp, cv2.TM_CCOEFF_NORMED)
        res["match_ms"] = max(1, ms(t0) // 5)
        log(f"Dò 1 ảnh mẫu quanh toạ độ (CPU máy tính): ~{res['match_ms']} ms")
    return res


def speed_verdict(res, n_running=0):
    """Kết quả đo → các dòng kết luận + việc nên làm (tiếng Việt)."""
    out = []
    tap = res.get("key_ms") if res.get("link") and res.get("key_ms") is not None else res.get("input_ms")
    cap = res.get("frame_ms") if res.get("frame_ms") is not None else res.get("png_ms")
    gap = 0.12 if res.get("frame_ms") is not None else 0.4
    if tap is not None and cap is not None:
        est = int(cap + (res.get("match_ms") or 0) + gap * 500 + tap)
        out.append(f"⏱ Từ lúc nút hiện ra tới lúc bấm: trung bình ~{est} ms "
                   f"(chụp {cap} + dò {res.get('match_ms') or 0} + chờ vòng ~{int(gap * 500)} + bấm {tap}).")
    if not res.get("link"):
        out.append("❗ Chưa có 🚀 scrcpy → mỗi cú bấm phải khởi động 'input' của Android"
                   + (f" ({res['input_ms']} ms)" if res.get("input_ms") else "")
                   + " và mỗi lần nhìn màn hình phải chụp PNG"
                   + (f" ({res['png_ms']} ms)" if res.get("png_ms") else "")
                   + ". Đây là nguyên nhân chậm lớn nhất: bật 🚀 (cần scrcpy_link.py + scrcpy-server cạnh toolclick.py).")
    elif res.get("frame_ms") is None:
        out.append("❗ 🚀 scrcpy chỉ đang bấm, chưa lấy được hình → vẫn chụp PNG mỗi lần"
                   + (f" ({res['png_ms']} ms)" if res.get("png_ms") else "") + ". Cài: pip install av, rồi mở lại toolclick.")
    else:
        out.append("✅ Đang dùng 🚀 scrcpy cho cả bấm lẫn hình — đường nhanh nhất. "
                   "Bấm '🎯 Đo độ lệch bấm' 1 lần để chắc toạ độ qua scrcpy không lệch.")
    if res.get("input_ms") and res["input_ms"] > 300 and not res.get("link"):
        out.append(f"   ('input' {res['input_ms']} ms/lần là bình thường trên S9 — chỉ scrcpy mới nhanh hơn hẳn.)")
    w = (res.get("size") or (0, 0))[0]
    if w > 1080:
        out.append(f"⚠ Máy đang {w}px ngang ({res.get('dpi')}dpi). Hạ về 1080x2220 · 480dpi (đổi CẢ độ phân giải "
                   "và dpi cùng tỉ lệ) → máy nhẹ hơn, chụp/dò nhanh hơn ~1,8 lần, toạ độ vẫn đúng.")
    if res.get("adb_ms") and res["adb_ms"] > 400:
        out.append(f"⚠ 1 lệnh adb mất {res['adb_ms']} ms → adb đang nghẽn (quá nhiều máy / tool khác cùng gọi adb, "
                   "cáp/hub USB yếu). Tắt bớt 'Tự làm mới' của Coord, hub USB có nguồn riêng.")
    if res.get("match_ms") and res["match_ms"] > 30:
        out.append(f"⚠ CPU máy tính dò ảnh chậm (~{res['match_ms']} ms) → bật 'dò ảnh nhanh', giảm chất lượng "
                   "PhoneWall khi đang chạy script.")
    if n_running >= 20:
        out.append(f"ℹ Đang chạy {n_running} máy: mỗi máy vừa phát hình cho PhoneWall vừa cho toolclick (2 luồng mã hoá). "
                   "Khi chạy script nên thu nhỏ PhoneWall / chọn chất lượng thấp để điện thoại đỡ nóng, đỡ giật.")
    return out


def measure_tap_offset(serial, log, shot_dir=None):
    """Bấm thử 3 điểm bằng 2 đường (đường ToolClick đang dùng / adb thuần), đọc lại toạ độ Android nhận được.
    Trả về dict kết quả để hiện cho người dùng."""
    res = {"rows": [], "shots": []}
    wm = " / ".join(x.strip() for x in _raw_adb(serial, ["shell", "wm", "size"]).splitlines() if x.strip())
    dens = _raw_adb(serial, ["shell", "wm", "density"]).strip().replace("\r", "")
    dw, dh = refresh_display(serial)[:2]
    res["wm"], res["dens"], res["size"] = wm, dens, (dw, dh)
    fr = _scrcpy_frame(serial) if PERF.get("scrcpy") else None
    res["frame"] = (fr.shape[1], fr.shape[0]) if fr is not None else None
    res["scrcpy"] = bool(PERF.get("scrcpy") and _SL is not None)
    try:
        res["calib"] = calib_for(serial)
    except Exception:
        res["calib"] = None
    log(f"wm size: {wm} | {dens} | ToolClick hiểu màn hình = {dw}x{dh}"
        + (f" | khung scrcpy = {res['frame'][0]}x{res['frame'][1]}" if res["frame"] else ""))
    old_pl = _raw_adb(serial, ["shell", "settings", "get", "system", "pointer_location"]).strip()
    _raw_adb(serial, ["shell", "settings", "put", "system", "pointer_location", "1"])
    pts = [(dw // 2, dh // 2), (dw // 4, dh // 4), (dw * 3 // 4, dh * 3 // 4)]
    ways = [("ToolClick (" + ("🚀scrcpy" if res["scrcpy"] else "adb") + ")",
             lambda x, y: adb_fast_shell(serial, f"input tap {x} {y}")),
            ("adb thuần", lambda x, y: _raw_adb(serial, ["shell", "input", "tap", str(x), str(y)]))]
    try:
        for wname, fn in ways:
            for k, (x, y) in enumerate(pts):
                fn(x, y)
                time.sleep(0.8)
                got = last_touch_xy(serial)
                res["rows"].append((wname, (x, y), got))
                log(f"{wname}: bấm ({x},{y}) → Android nhận "
                    + (f"({got[0]:.0f},{got[1]:.0f}), lệch {got[0] - x:+.0f},{got[1] - y:+.0f}" if got else "không đọc được"))
                if k == 0 and shot_dir:
                    png = _raw_adb(serial, ["exec-out", "screencap", "-p"], timeout=15, binary=True)
                    if png and png[:4] == b"\x89PNG":
                        os.makedirs(shot_dir, exist_ok=True)
                        fp = os.path.join(shot_dir, f"do_lech_{serial[-6:]}_{len(res['shots']) + 1}.png")
                        with open(fp, "wb") as f:
                            f.write(png)
                        res["shots"].append((wname, (x, y), fp))
    finally:
        _raw_adb(serial, ["shell", "settings", "put", "system", "pointer_location", old_pl if old_pl in ("0", "1") else "0"])
    return res


def offset_verdict(res, script_res=None):
    """Kết luận dễ hiểu từ kết quả đo."""
    lines = []

    def err(name):
        e = [max(abs(g[0] - p[0]), abs(g[1] - p[1])) for w, p, g in res["rows"] if w.startswith(name) and g]
        return (max(e) if e else None), len(e)
    fast, nf = err("ToolClick")
    raw, nr = err("adb thuần")
    dw, dh = res["size"]
    if nf == 0 and nr == 0:
        lines.append("⚠ Máy này không cho đọc toạ độ chạm (dumpsys). Xem ảnh chụp: dấu thập xanh (pointer location) "
                     "phải nằm đúng giữa vòng đỏ.")
    else:
        if fast is not None and raw is not None and fast > 15 and raw <= 15:
            if res.get("scrcpy"):
                lines.append(f"❌ Đường 🚀scrcpy bấm LỆCH tới {fast:.0f}px, adb thuần thì đúng → TẮT ô 🚀scrcpy (thanh hiệu năng) "
                             "hoặc bấm nút 'Tắt 🚀scrcpy' bên dưới, rồi chạy lại.")
            else:
                lines.append(f"❌ Đường bấm nhanh của ToolClick lệch tới {fast:.0f}px, adb thuần thì đúng → mở lại ToolClick rồi đo lại.")
        elif fast is not None and fast > 15 and (raw is None or raw > 15):
            lines.append(f"❌ Cả 2 đường đều lệch (tới {max(fast, raw or 0):.0f}px) → độ phân giải máy đổi sau khi mở kết nối. "
                         "Bấm 'Refresh' / mở lại ToolClick, và đừng đổi độ phân giải lúc đang chạy.")
        else:
            lines.append(f"✅ ToolClick bấm ĐÚNG toạ độ được giao (lệch ≤ {max(fast or 0, raw or 0):.0f}px).")
            lines.append("→ Nếu vẫn bấm trượt nút thì lệch nằm ở TOẠ ĐỘ TRONG SCRIPT (lúc ghi) hoặc màn hình game "
                         "lúc chạy khác lúc ghi (cảnh chưa hiện, bản đồ trôi, nút đổi chỗ).")
    if res.get("frame") and tuple(res["frame"]) != (dw, dh):
        lines.append(f"⚠ Khung scrcpy {res['frame'][0]}x{res['frame'][1]} khác màn hình {dw}x{dh} → ảnh mẫu / màu có thể lệch.")
    if script_res:
        sw, sh = script_res
        if (min(sw, sh), max(sw, sh)) != (min(dw, dh), max(dw, dh)):
            lines.append(f"⚠ Script ghi ở {sw}x{sh} nhưng máy đang {dw}x{dh} → toạ độ được quy đổi theo tỉ lệ (dễ lệch vài px). "
                         "Nên đặt mọi máy cùng độ phân giải với máy lúc ghi.")
        else:
            lines.append(f"✓ Script ghi ở {sw}x{sh} = độ phân giải máy → không phải quy đổi.")
    if res.get("calib"):
        c = res["calib"]
        lines.append(f"ℹ Máy có 'hiệu chỉnh dòng máy' (ax={c.get('ax', 1):.3f} bx={c.get('bx', 0):+.3f} "
                     f"ay={c.get('ay', 1):.3f} by={c.get('by', 0):+.3f}). Script của Coord bỏ qua nó; script khác thì vẫn cộng.")
    return lines


# -------------------- WebSocket --------------------
def start_ws_server(port=8765, log_fn=None):
    """Tính năng WebSocket chưa được viết trong bản này."""
    if log_fn:
        log_fn("WS", "WebSocket chưa được cài đặt trong toolclick này.")
    return False

# -------------------- Remote API (cho app Android) --------------------
import queue, secrets, hmac, collections
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

API_VERSION = "1"
API_DEFAULT_PORT = 8766
API_TOKEN = ""
_API_SERVER = None
_API_FAILS = {}            # ip -> [thời điểm thử sai]
_API_FAILS_LOCK = threading.Lock()
API_MAX_FAILS = 10         # sai 10 lần trong 5 phút -> khóa IP 5 phút
API_KEYS = {"BACK": "4", "HOME": "3", "RECENT": "187", "MENU": "82", "ENTER": "66"}

_EVENTS = collections.deque(maxlen=300)
_EVENTS_COND = threading.Condition()
_EVENT_SEQ = 0
_EVENT_LAST = {}

class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg

def push_event(kind, serial, title, message, rid=""):
    """Đưa 1 thông báo vào hàng đợi để app Android lấy về. rid = id hẹn giờ (để app không báo trùng)."""
    global _EVENT_SEQ
    now = time.time()
    key = (kind, serial, message)
    with _EVENTS_COND:
        if now - _EVENT_LAST.get(key, 0) < 5:   # chống trùng trong 5 giây
            return
        _EVENT_LAST[key] = now
        _EVENT_SEQ += 1
        _EVENTS.append({"id": _EVENT_SEQ, "time": int(now), "kind": kind,
                        "serial": serial or "", "title": title or "", "message": message or "",
                        "rid": rid or ""})
        _EVENTS_COND.notify_all()

def get_events(since, wait=0.0):
    """Trả về (danh sách event có id > since, id mới nhất). Chờ tối đa `wait` giây nếu chưa có."""
    deadline = time.time() + wait
    with _EVENTS_COND:
        if since > _EVENT_SEQ:      # toolclick đã khởi động lại
            since = _EVENT_SEQ
        while True:
            items = [e for e in _EVENTS if e["id"] > since]
            remain = deadline - time.time()
            if items or remain <= 0:
                return items, _EVENT_SEQ
            _EVENTS_COND.wait(remain)

def screen_image(serial, max_w=720, quality=70):
    """Ảnh màn hình đã thu nhỏ. Trả về (bytes, content_type, rộng_gốc, cao_gốc)."""
    raw = screencap_bytes(serial, force_fresh=True)
    if not raw:
        raise ApiError(502, "Không chụp được màn hình")
    if PIL_AVAILABLE:
        from io import BytesIO
        img = Image.open(BytesIO(raw))
        w, h = img.size
        img = img.convert("RGB")
        if w > max_w:
            img = img.resize((max_w, max(1, int(h * max_w / w))))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=quality)
        return buf.getvalue(), "image/jpeg", w, h
    # Không có Pillow: gửi PNG gốc, đọc kích thước từ header PNG
    w = int.from_bytes(raw[16:20], "big")
    h = int.from_bytes(raw[20:24], "big")
    return raw, "image/png", w, h

def _api_fail(ip):
    with _API_FAILS_LOCK:
        now = time.time()
        lst = [t for t in _API_FAILS.get(ip, []) if now - t < 300]
        lst.append(now)
        _API_FAILS[ip] = lst

def _api_locked(ip):
    with _API_FAILS_LOCK:
        now = time.time()
        lst = [t for t in _API_FAILS.get(ip, []) if now - t < 300]
        _API_FAILS[ip] = lst
        return len(lst) >= API_MAX_FAILS

def _int_in(body, key, lo=0, hi=20000):
    try:
        v = int(body.get(key))
    except Exception:
        raise ApiError(400, f"Thiếu hoặc sai '{key}'")
    if not lo <= v <= hi:
        raise ApiError(400, f"'{key}' ngoài phạm vi")
    return v

def api_dispatch(app, method, parts, q, body):
    """Định tuyến API. parts = các đoạn path, vd ['api','devices','SERIAL','start']."""
    if len(parts) < 2 or parts[0] != "api":
        raise ApiError(404, "Không có")
    p = parts[1:]

    if p == ["ping"] and method == "GET":
        return {"ok": True, "app": "toolclick", "api": API_VERSION}
    if p == ["devices"] and method == "GET":
        return app.ui_call(app.api_snapshot)
    if p == ["scripts"] and method == "GET":
        return {"scripts": app.ui_call(lambda: [os.path.basename(x) for x in app._list_script_files()])}
    if p == ["events"] and method == "GET":
        since = int((q.get("since") or ["0"])[0] or 0)
        wait = min(25.0, max(0.0, float((q.get("wait") or ["0"])[0] or 0)))
        items, last = get_events(since, wait)
        return {"events": items, "last_id": last}
    if p == ["reminders"] and method == "GET":
        items = list_reminders()
        for r in items:
            r["name"] = _rem_name(r["serial"])
        return {"reminders": items, "now": time.time()}
    if p == ["reminders"] and method == "POST":
        msg = str(body.get("msg") or "").strip()[:300] or "Nhắc nhở"
        serial = str(body.get("serial") or "")
        if serial and serial not in app.rows and serial not in app.config_data.get("devices", {}):
            raise ApiError(404, "Không có máy này")
        now = time.time()
        try:
            fire_at = float(body["fire_at"]) if "fire_at" in body else now + float(body.get("delay_sec", 0))
        except Exception:
            raise ApiError(400, "Thời gian không hợp lệ")
        if not now - 60 <= fire_at <= now + 31 * 86400:
            raise ApiError(400, "Thời gian phải trong vòng 31 ngày tới")
        rec = add_reminder(serial, msg, fire_at, rid=body.get("id"), popup=True)
        app.log(serial or "REMOTE", f"[REMOTE] Hẹn {time.strftime('%d/%m %H:%M', time.localtime(fire_at))}: {msg[:40]}")
        rec["name"] = _rem_name(serial)
        return {"ok": True, "reminder": rec}
    if len(p) == 3 and p[0] == "reminders" and p[2] == "delete" and method == "POST":
        return {"ok": True, "existed": cancel_reminder(p[1])}
    if p == ["start_all"] and method == "POST":
        return app.ui_call(app.api_start_all, str(body.get("script") or ""))
    if p == ["stop_all"] and method == "POST":
        app.ui_call(app.stop_all)
        return {"ok": True}

    if len(p) == 3 and p[0] == "devices":
        serial, action = p[1], p[2]
        if serial not in app.rows:
            raise ApiError(404, "Không tìm thấy máy (bấm Refresh trên toolclick)")
        if action == "start" and method == "POST":
            return app.ui_call(app.api_start, serial)
        if action == "stop" and method == "POST":
            return app.ui_call(app.api_stop, serial)
        if action == "config" and method == "POST":
            return app.ui_call(app.api_set_config, serial, body)
        if action == "schedule" and method == "POST":
            # {"minutes": 30, "msg": "..."} hoặc {"seconds": 1800, ...}
            try:
                delay = int(float(body["seconds"])) if "seconds" in body else int(float(body.get("minutes", 0)) * 60)
            except Exception:
                raise ApiError(400, "Sai 'minutes'/'seconds'")
            if not 0 < delay <= 7 * 86400:
                raise ApiError(400, "Thời gian ngoài phạm vi")
            msg = str(body.get("msg") or "Cần thao tác tiếp")[:200]
            app.ui_call(app.schedule_device, serial, delay, msg)
            return {"ok": True, "fire_at": int(time.time() + delay)}
        if action == "unschedule" and method == "POST":
            ok = cancel_schedule(serial)
            app.ui_call(lambda: app.rows[serial]["notify_var"].set("") if "notify_var" in app.rows.get(serial, {}) else None)
            return {"ok": ok}
        if action == "screen" and method == "GET":
            max_w = min(1440, max(240, int((q.get("max_w") or ["720"])[0] or 720)))
            data, ctype, w, h = screen_image(serial, max_w)
            return ("raw", data, ctype, {"X-Device-Width": str(w), "X-Device-Height": str(h)})
        if action == "tap" and method == "POST":
            x, y = _int_in(body, "x"), _int_in(body, "y")
            adb_fast_shell(serial, f"input tap {x} {y}")
            app.log(serial, f"[REMOTE] tap {x},{y}")
            return {"ok": True}
        if action == "swipe" and method == "POST":
            x1, y1, x2, y2 = (_int_in(body, k) for k in ("x1", "y1", "x2", "y2"))
            dur = _int_in(body, "dur", 50, 5000) if "dur" in body else 300
            adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
            app.log(serial, f"[REMOTE] swipe {x1},{y1}->{x2},{y2}")
            return {"ok": True}
        if action == "key" and method == "POST":
            key = str(body.get("key") or "").upper()
            if key not in API_KEYS:
                raise ApiError(400, "Phím không hỗ trợ")
            adb_fast_shell(serial, f"input keyevent {API_KEYS[key]}")
            return {"ok": True}
    raise ApiError(404, "Không có")

class _ApiHandler(BaseHTTPRequestHandler):
    server_version = "ToolclickAPI/" + API_VERSION
    app = None
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, body=None, ctype="application/json; charset=utf-8", headers=None):
        if body is None:
            body = json.dumps(obj if obj is not None else {}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        ip = self.client_address[0]
        if _api_locked(ip):
            self._send(429, {"error": "Sai token quá nhiều lần, thử lại sau 5 phút"})
            return False
        auth = self.headers.get("Authorization", "")
        tok = auth[7:].strip() if auth.startswith("Bearer ") else ""
        if API_TOKEN and tok and hmac.compare_digest(tok.encode(), API_TOKEN.encode()):
            return True
        _api_fail(ip)
        self._send(401, {"error": "Sai token"})
        return False

    def _read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        if n > 100_000:
            raise ApiError(413, "Dữ liệu quá lớn")
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:
            raise ApiError(400, "JSON không hợp lệ")

    def _route(self, method):
        try:
            if not self._auth():
                return
            u = urlparse(self.path)
            parts = [unquote(x) for x in u.path.strip("/").split("/") if x]
            body = self._read_body() if method == "POST" else {}
            res = api_dispatch(self.app, method, parts, parse_qs(u.query), body)
        except ApiError as e:
            self._send(e.code, {"error": e.msg})
            return
        except Exception as e:
            self._send(500, {"error": str(e)[:200]})
            return
        if isinstance(res, tuple) and res and res[0] == "raw":
            _, data, ctype, headers = res
            self._send(200, body=data, ctype=ctype, headers=headers)
        else:
            self._send(200, res)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

def start_api_server(app, port, token):
    global _API_SERVER, API_TOKEN
    stop_api_server()
    if not token or len(token) < 16:
        raise ValueError("Token quá ngắn")
    API_TOKEN = token
    _ApiHandler.app = app
    srv = ThreadingHTTPServer(("0.0.0.0", int(port)), _ApiHandler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _API_SERVER = srv
    return srv

def stop_api_server():
    global _API_SERVER
    srv, _API_SERVER = _API_SERVER, None
    if srv:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass

def local_ipv4_list():
    """Các IP của PC. IP 100.64-100.127 là của Tailscale."""
    ips = set()
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            ips.add(ip)
    except Exception:
        pass
    try:
        s_ = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s_.connect(("10.255.255.255", 1))
        ips.add(s_.getsockname()[0])
        s_.close()
    except Exception:
        pass
    ips.discard("127.0.0.1")
    def is_ts(ip):
        a = ip.split(".")
        return a[0] == "100" and 64 <= int(a[1]) <= 127
    return sorted(ips, key=lambda ip: (not is_ts(ip), ip)), is_ts

# -------------------- GUI --------------------
def create_tooltip(widget, text):
    """Tạo tooltip khi hover."""
    def show(event):
        tip = tk.Toplevel(widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{event.x_root+10}+{event.y_root+10}")
        lbl = tk.Label(tip, text=text, bg="#333", fg="white", font=("Segoe UI", 8), padx=4, pady=2)
        lbl.pack()
        widget._tip = tip
    def hide(event):
        if hasattr(widget, "_tip"):
            widget._tip.destroy()
            del widget._tip
    widget.bind("<Enter>", show)
    widget.bind("<Leave>", hide)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ADB Multi-Device GUI (Optimized)")
        self.geometry("1180x820")
        self.config_data = load_config()
        if DN:
            DN.register_legacy_config(CONFIG_FILE, mirror=False)  # nhập tên cũ vào file chung (1 lần)
            DN.set_adb_command(adb_prefix)                         # đúng adb.exe + port của từng máy
        self.config_data["nicknames"] = SharedNicknames(self.config_data.get("nicknames") or {})
        self._names_watching = False
        global ADB
        ADB = self.config_data.get("adb_path", "adb")

        # Style cho toolbar
        style = ttk.Style()
        style.configure("Toolbar.TButton", padding=(6, 2), font=("Segoe UI", 8))
        style.configure("Toolbar.TFrame", background="#f0f0f0")
        
        top = ttk.Frame(self, style="Toolbar.TFrame")
        top.pack(fill="x", padx=6, pady=2)

        # Dòng 1
        # Toolbar với style gọn
        r1 = ttk.Frame(top)
        r1.pack(fill="x", pady=2, padx=4)
        
        def make_btn(parent, text, cmd, tip="", width=0):
            btn = ttk.Button(parent, text=text, command=cmd, style="Toolbar.TButton")
            if width:
                btn.configure(width=width)
            btn.pack(side="left", padx=1)
            if tip:
                create_tooltip(btn, tip)
            return btn
        style = ttk.Style()
        style.configure("Green.TButton", foreground="white", background="#27ae60")
        style.configure("Red.TButton", foreground="white", background="#e74c3c")

        btn_refresh = ttk.Button(r1, text="↻ Refresh", command=self.refresh, width=10)
        btn_refresh.pack(side="left", padx=1)
        create_tooltip(btn_refresh, "Quét lại danh sách thiết bị")
        btn_wifi = ttk.Button(r1, text="WiFi", command=self.show_wifi_setup, width=5)
        btn_wifi.pack(side="left", padx=1)
        create_tooltip(btn_wifi, "Cài đặt WiFi cho tất cả máy")
        btn_ping = ttk.Button(r1, text="Ping", command=self.check_latency, width=5)
        btn_ping.pack(side="left", padx=1)
        create_tooltip(btn_ping, "Kiểm tra độ trễ mạng")
        btn_adb = ttk.Button(r1, text="ADB", command=self.optimize_adb_ui, width=5)
        btn_adb.pack(side="left", padx=1)
        ttk.Label(r1, text="Luồng:").pack(side="left", padx=(4,0))
        self.workers_var = tk.StringVar(value="2")
        workers_combo = ttk.Combobox(r1, textvariable=self.workers_var, values=["1","2","3","4","5"], width=3, state="readonly")
        workers_combo.pack(side="left")
        workers_combo.bind("<<ComboboxSelected>>", lambda e: set_pool_workers(int(self.workers_var.get())))
        self.device_count_var = tk.StringVar(value="0")
        lbl_count = ttk.Label(r1, textvariable=self.device_count_var, font=("Segoe UI", 10, "bold"), foreground="#2980b9", width=4)
        lbl_count.pack(side="left", padx=2)
        create_tooltip(lbl_count, "Số máy đang kết nối")
        ttk.Separator(r1, orient="vertical").pack(side="left", fill="y", padx=3)
        btn_start = tk.Button(r1, text="▶", bg="#27ae60", fg="white", relief="flat", width=3, command=self.start_all)
        btn_start.pack(side="left", padx=1)
        create_tooltip(btn_start, "Chạy tất cả máy")
        btn_stop = tk.Button(r1, text="■", bg="#e74c3c", fg="white", relief="flat", width=3, command=self.stop_all)
        btn_stop.pack(side="left", padx=1)
        create_tooltip(btn_stop, "Dừng tất cả máy")
        btn_master = ttk.Button(r1, text="Chủ", command=self.set_master_device, width=5)
        btn_master.pack(side="left", padx=1)
        create_tooltip(btn_master, "Đặt máy chủ điều khiển")
        ttk.Separator(r1, orient="vertical").pack(side="left", fill="y", padx=3)
        btn_name = ttk.Button(r1, text="Tên", command=self.set_all_nicknames, width=5)
        btn_name.pack(side="left", padx=1)
        create_tooltip(btn_name, "Đặt tên cho tất cả máy")
        btn_calib = ttk.Button(r1, text="📐 Chỉnh", command=self.open_calib_dialog, width=7)
        btn_calib.pack(side="left", padx=1)
        create_tooltip(btn_calib, "Hiệu chỉnh click theo dòng máy (S9 / S9+ / Note 8...): 1 toạ độ bấm trúng trên mọi dòng")
        btn_export = ttk.Button(r1, text="Export", command=self.export_device_list, width=6)
        btn_export.pack(side="left", padx=1)
        create_tooltip(btn_export, "Xuất danh sách máy")
        btn_import = ttk.Button(r1, text="Import", command=self.import_device_names, width=6)
        btn_import.pack(side="left", padx=1)
        create_tooltip(btn_import, "Import tên máy")
        btn_wifi_open = ttk.Button(r1, text="WiFi", command=self.open_wifi_settings, width=5)
        btn_wifi_open.pack(side="left", padx=1)
        create_tooltip(btn_wifi_open, "Mở WiFi settings")
        btn_wifi_conn = ttk.Button(r1, text="Kết nối", command=self.connect_wifi_all, width=7)
        btn_wifi_conn.pack(side="left", padx=1)
        create_tooltip(btn_wifi_conn, "Kết nối WiFi đã lưu")
        ttk.Separator(r1, orient="vertical").pack(side="left", fill="y", padx=3)
        btn_res = ttk.Button(r1, text="Res", command=self.set_base_res_ui, width=4)
        btn_res.pack(side="left", padx=1)
        create_tooltip(btn_res, "Đặt độ phân giải gốc để scale tọa độ")
        btn_diag = ttk.Button(r1, text="Diag", command=self.run_diagnose, width=5)
        btn_diag.pack(side="left", padx=1)
        create_tooltip(btn_diag, "Chẩn đoán ADB")
        btn_style = ttk.Button(r1, text="Style", command=self.open_style_settings, width=5)
        btn_style.pack(side="left", padx=1)
        create_tooltip(btn_style, "Tùy chỉnh giao diện ô máy")
        btn_remote = ttk.Button(r1, text="📱 Remote", command=self.open_remote_settings, width=9)
        btn_remote.pack(side="left", padx=1)
        create_tooltip(btn_remote, "Điều khiển toolclick từ app Android")

        # Dòng 2
        r2 = ttk.Frame(top)
        r2.pack(fill="x", pady=1)
        self.auto_scan_var = tk.BooleanVar(value=self.config_data.get("auto_scan", True))
        ttk.Checkbutton(r2, text="Quét", variable=self.auto_scan_var, command=self._save_auto_scan).pack(side="left")
        self.scan_interval_var = tk.StringVar(value=str(self.config_data.get("scan_interval", 10)))
        ttk.Entry(r2, textvariable=self.scan_interval_var, width=3).pack(side="left")
        self.fast_match_var = tk.BooleanVar(value=self.config_data.get("fast_match", True))
        chk_fast = ttk.Checkbutton(r2, text="⚡Nhanh", variable=self.fast_match_var, command=self._apply_perf)
        chk_fast.pack(side="left", padx=(6, 0))
        create_tooltip(chk_fast, "Dò ảnh ở 1/2 độ phân giải, 1 tỉ lệ (nhanh ~5-10 lần). Tắt nếu FIND hay trượt.")
        self.scrcpy_var = tk.BooleanVar(value=self.config_data.get("scrcpy_fast", True))
        chk_sc = ttk.Checkbutton(r2, text="🚀scrcpy", variable=self.scrcpy_var, command=self._apply_perf)
        chk_sc.pack(side="left", padx=(6, 0))
        if _SL is None:
            chk_sc.state(["disabled"])
        create_tooltip(chk_sc, "Chạm/vuốt/phím qua scrcpy (~10ms thay vì 300-800ms) và lấy màn hình từ luồng video\n"
                               "thay vì screencap. Cần file scrcpy-server + scrcpy_link.py cạnh toolclick.py\n"
                               "(ảnh màn hình cần thêm: pip install av). Lỗi thì tự quay về cách cũ.")
        ttk.Label(r2, text="Chụp/lúc").pack(side="left", padx=(6, 0))
        self.max_capture_var = tk.StringVar(value=str(self.config_data.get("max_capture", 16)))
        ent_cap = ttk.Entry(r2, textvariable=self.max_capture_var, width=3)
        ent_cap.pack(side="left")
        ent_cap.bind("<Return>", lambda e: self._apply_perf())
        ent_cap.bind("<FocusOut>", lambda e: self._apply_perf())
        create_tooltip(ent_cap, "Số máy được chụp màn hình cùng lúc (USB). 100 máy: 12-20.")
        self._apply_perf(save=False)
        ttk.Label(r2, text="s").pack(side="left", padx=(0, 6))
        ttk.Label(r2, text="Idle").pack(side="left")
        self.idle_timeout_var = tk.StringVar(value=str(self.config_data.get("idle_timeout", 0)))
        ie = ttk.Entry(r2, textvariable=self.idle_timeout_var, width=4)
        ie.pack(side="left")
        ie.bind("<FocusOut>", lambda e: self._save_idle_config())
        ie.bind("<Return>", lambda e: self._save_idle_config())
        self.idle_stop_var = tk.BooleanVar(value=self.config_data.get("idle_stop", False))
        ttk.Checkbutton(r2, text="Dừng", variable=self.idle_stop_var, command=self._save_idle_config).pack(side="left", padx=(0, 6))
        ttk.Label(r2, text="Touch").pack(side="left")
        self.touch_area_var = tk.StringVar(value=str(self.config_data.get("touch_area", 8)))
        te = ttk.Entry(r2, textvariable=self.touch_area_var, width=3)
        te.pack(side="left")
        te.bind("<FocusOut>", lambda e: self._save_touch_area())
        te.bind("<Return>", lambda e: self._save_touch_area())
        ttk.Label(r2, text="px").pack(side="left", padx=(0, 6))
        self.compact_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(r2, text="Gọn", variable=self.compact_var, command=self.refresh).pack(side="left")
        ttk.Label(r2, text="Size").pack(side="left", padx=(4, 0))
        self.size_var = tk.IntVar(value=100)
        ss = ttk.Scale(r2, from_=60, to=140, variable=self.size_var, orient="horizontal", length=50)
        ss.pack(side="left")
        ss.bind("<ButtonRelease-1>", lambda e: self.refresh())
        self.local_notify_var = tk.BooleanVar(value=self.config_data.get("local_notify", True))
        ttk.Checkbutton(r2, text="Notify", variable=self.local_notify_var, command=self._save_local_notify).pack(side="left", padx=4)
        ttk.Button(r2, text="JSON", command=self.load_recorded_json, width=5).pack(side="left", padx=1)
        ttk.Button(r2, text="WS", command=self.toggle_ws, width=4).pack(side="left", padx=1)
        ttk.Button(top, text="Load JSON", command=self.load_recorded_json).pack(side="left", padx=2)
        self.dash_btn = ttk.Button(top, text="📊 Theo dõi", command=self.open_dashboard)
        self.dash_btn.pack(side="left", padx=4)
        self.after(3000, self._dash_tick)
        self.resume_btn = ttk.Button(top, text="⏯ Chạy tiếp", command=self.resume_all)
        self._last_lines = self._load_last_lines()
        self._lines_key = None
        self.after(2500, self._lines_tick)
        ttk.Label(top, text="Delay mult:").pack(side="left", padx=(16, 4))
        self.global_delay_var = tk.StringVar(value=self.config_data.get("global_delay", "1.0"))
        ttk.Entry(top, textvariable=self.global_delay_var, width=6).pack(side="left")
        ttk.Label(top, text="Global rand ms:").pack(side="left", padx=(12, 4))
        self.global_rand_min_var = tk.StringVar(value=self.config_data.get("rand_min", "0"))
        self.global_rand_max_var = tk.StringVar(value=self.config_data.get("rand_max", "0"))
        ttk.Entry(top, textvariable=self.global_rand_min_var, width=5).pack(side="left")
        ttk.Label(top, text="-").pack(side="left")
        ttk.Entry(top, textvariable=self.global_rand_max_var, width=5).pack(side="left")

        self.viewer_friendly_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Viewer-Friendly", 
                        variable=self.viewer_friendly_var,
                        command=self._toggle_viewer_friendly).pack(side="left", padx=(12, 4))

        # ADB path setting
        adb_frame = ttk.Frame(self)
        adb_frame.pack(fill="x", padx=8, pady=2)
        ttk.Label(adb_frame, text="ADB path:").pack(side="left")
        self.adb_path_var = tk.StringVar(value=self.config_data.get("adb_path", "adb"))
        ttk.Entry(adb_frame, textvariable=self.adb_path_var, width=40).pack(side="left", padx=4)
        ttk.Button(adb_frame, text="Apply", command=self.apply_adb_path).pack(side="left", padx=2)
        ttk.Label(adb_frame, text="(để trống hoặc 'adb' = dùng adb hệ thống; hoặc chỉ đường dẫn adb.exe trong platform-tools)").pack(side="left", padx=4)
        wifi_frame = ttk.Frame(self)
        wifi_frame.pack(fill="x", padx=8, pady=2)
        ttk.Label(wifi_frame, text="Wireless ADB:").pack(side="left")
        self.wifi_ip_var = tk.StringVar()
        ttk.Entry(wifi_frame, textvariable=self.wifi_ip_var, width=22).pack(side="left", padx=4)
        ttk.Button(wifi_frame, text="Connect", command=self.connect_wifi).pack(side="left", padx=2)
        ttk.Button(wifi_frame, text="Disconnect", command=self.disconnect_wifi).pack(side="left", padx=2)
        ttk.Button(wifi_frame, text="Enable TCP (USB)", command=self.enable_tcp_selected).pack(side="left", padx=6)
        ttk.Label(wifi_frame, text="(IP:port hoặc IP)").pack(side="left", padx=4)

        # Scripts folder
        scripts_frame = ttk.Frame(self)
        scripts_frame.pack(fill="x", padx=8, pady=2)
        ttk.Label(scripts_frame, text="Thư mục script (.txt):").pack(side="left")
        self.scripts_dir_var = tk.StringVar(value=self.config_data.get("scripts_dir", ""))
        share_scripts_dir(self.config_data.get("scripts_dir", ""))
        ttk.Entry(scripts_frame, textvariable=self.scripts_dir_var, width=45).pack(side="left", padx=4)
        ttk.Button(scripts_frame, text="Chọn thư mục", command=self.pick_scripts_dir).pack(side="left", padx=2)
        ttk.Button(scripts_frame, text="Reload", command=self.refresh).pack(side="left", padx=2)
        ttk.Label(scripts_frame, text="  |  File:").pack(side="left", padx=4)
        self.run_file_var = tk.StringVar(value="")
        ttk.Entry(scripts_frame, textvariable=self.run_file_var, width=30).pack(side="left", padx=2)
        ttk.Button(scripts_frame, text="Chọn", command=self.pick_run_file).pack(side="left", padx=2)
        self.auto_scale_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(scripts_frame, text="Scale", variable=self.auto_scale_var, command=self.toggle_auto_scale).pack(side="left", padx=2)
        ttk.Button(scripts_frame, text="Res", command=self.set_source_res, width=4).pack(side="left", padx=2)
        b_disp = ttk.Button(scripts_frame, text="📐 Màn hình", command=self.open_display_sync)
        b_disp.pack(side="left", padx=2)
        create_tooltip(b_disp, "Đồng bộ độ phân giải + dpi + cỡ chữ cho nhiều máy cùng dòng\n"
                               "(S8, S8+, S9, S9+, Note 8, Note 9...) → click/FIND không lệch giữa các máy.")

        # Status bar
        self.status_label = ttk.Label(top, text=f"OpenCV: {'YES' if OPENCV_AVAILABLE else 'NO'} | OCR: {'YES' if OCR_AVAILABLE else 'NO'} | Pillow: {'YES' if PIL_AVAILABLE else 'NO'}")
        self.status_label.pack(side="right", padx=8)

        self.canvas = tk.Canvas(self, borderwidth=0, bg="#f4f6f8")
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.container = ttk.Frame(self.canvas)
        self.container.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.container, anchor="nw", tags="frame")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig("frame", width=e.width))
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scroll.pack(side="right", fill="y")

        log_frame = ttk.Frame(self)
        log_frame.pack(fill="both", padx=8, pady=6)
        ttk.Label(log_frame, text="Log hệ thống (DIAG / GUI):").pack(anchor="w")
        self.log_text = tk.Text(log_frame, height=9, wrap="word")
        self.log_text.pack(fill="both", expand=True)

        self.rows = {}
        # Load telegram config
        set_telegram(self.config_data.get("tg_token", ""), self.config_data.get("tg_chat", ""))
        set_gmail(self.config_data.get("gmail_user", ""), self.config_data.get("gmail_pass", ""), self.config_data.get("gmail_to", ""))
        set_ntfy(self.config_data.get("ntfy_topic", ""), self.config_data.get("ntfy_token", ""))
        set_base_resolution(self.config_data.get("base_w", 1080), self.config_data.get("base_h", 1920))
        set_scale_mode(self.config_data.get("scale_mode", "fit"))
        set_touch_area(self.config_data.get("touch_area", 8))
        set_master_notify_cb(self.notify_master)
        global _APP_REF
        _APP_REF = self
        self.after(2000, self._tick_schedules)
        # Không refresh ngay — đợi GUI hiện rồi mới quét
        self.after(100, self._initial_refresh)

        self._sched_stop = threading.Event()
        threading.Thread(target=self._scheduler_loop, daemon=True).start()
        self._scan_stop = threading.Event()
        threading.Thread(target=self._auto_scan_loop, daemon=True).start()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # Hàng đợi để luồng API gọi vào GUI an toàn (Tkinter chỉ chạy trên luồng chính)
        self._ui_queue = queue.Queue()
        # Hẹn giờ: nạp lại hẹn đã lưu, chạy vòng kiểm tra
        set_reminder_hooks(
            save=lambda items: self.ui_post(self._save_reminders, items),
            fire=lambda r, text: self.ui_post(self._on_reminder_fire, r, text),
            log=self.log,
            name=lambda sr: self.config_data.get("nicknames", {}).get(sr, sr[:8]),
        )
        load_reminders(self.config_data.get("reminders", []))
        start_reminder_loop()
        self.after(50, self._drain_ui_queue)
        self.after(150, self._flush_logs)
        if self.config_data.get("api_enabled") and self.config_data.get("api_token"):
            self.after(300, self._start_api_from_config)

    def check_latency(self):
        """Kiểm tra độ trễ mạng."""
        self.log("NET", "Đang kiểm tra độ trễ...")
        def _check():
            result = check_network_latency("8.8.8.8", 3)
            if "error" in result:
                self.log("NET", f"Lỗi: {result['error']}")
            else:
                self.log("NET", f"Ping {result['host']}: avg={result['avg_ms']}ms, min={result['min_ms']}ms, max={result['max_ms']}ms")
                if result['avg_ms'] < 50:
                    self.log("NET", "Mạng tốt")
                elif result['avg_ms'] < 100:
                    self.log("NET", "Mạng ổn")
                else:
                    self.log("NET", "Mạng chậm")
        threading.Thread(target=_check, daemon=True).start()

    def toggle_auto_scan(self):
        """Tắt auto-scan. Chỉ quét thủ công."""
        self.auto_scan_var.set(False)
        self.log("GUI", "Chỉ quét thủ công. Bấm Refresh để quét.")

    def show_wifi_setup(self):
        """Dialog cài đặt WiFi với quét mạng."""
        win = tk.Toplevel(self)
        win.title("Cài đặt WiFi")
        win.geometry("400x280")
        
        ttk.Label(win, text="SSID (tên WiFi):").pack(pady=2)
        ssid_var = tk.StringVar()
        ssid_combo = ttk.Combobox(win, textvariable=ssid_var, width=35)
        ssid_combo.pack(pady=2)
        
        def do_scan():
            self.log("WIFI", "Đang quét WiFi...")
            networks = scan_wifi_networks()
            if networks:
                names = [f"{n['ssid']} ({n['signal']})" for n in networks]
                ssid_combo["values"] = [n["ssid"] for n in networks]
                self.log("WIFI", f"Tìm thấy {len(networks)} mạng")
            else:
                self.log("WIFI", "Không tìm thấy mạng")
        
        ttk.Button(win, text="Quét WiFi", command=do_scan).pack(pady=2)
        
        ttk.Label(win, text="Password:").pack(pady=2)
        pass_var = tk.StringVar()
        ttk.Entry(win, textvariable=pass_var, width=35, show="*").pack(pady=2)
        
        def do_connect():
            ssid = ssid_var.get().strip()
            password = pass_var.get().strip()
            if not ssid:
                messagebox.showwarning("WiFi", "Nhập hoặc chọn SSID")
                return
            self.log("WIFI", f"Đang kết nối {ssid} cho tất cả máy...")
            ok, total = connect_wifi_all(ssid, password, self.log)
            messagebox.showinfo("WiFi", f"Đã gửi lệnh: {ok}/{total} máy")
            win.destroy()
        
        ttk.Button(win, text="Kết nối tất cả", command=do_connect).pack(pady=10)
        ttk.Label(win, text="Bấm 'Quét WiFi' để tìm mạng từ PC", font=("Segoe UI", 8)).pack()

    def show_wifi_connect(self):
        """Dialog kết nối WiFi."""
        win = tk.Toplevel(self)
        win.title("Kết nối WiFi")
        win.geometry("400x200")
        ttk.Label(win, text="Nhập IP thiết bị (đã bật ADB WiFi):").pack(pady=5)
        ip_var = tk.StringVar()
        ttk.Entry(win, textvariable=ip_var, width=30).pack(pady=5)
        ttk.Label(win, text="Ví dụ: 192.168.1.100 hoặc 192.168.1.100:5555").pack()
        
        def do_connect():
            ip = ip_var.get().strip()
            if not ip:
                return
            if connect_wifi_device(ip, self.log):
                messagebox.showinfo("OK", f"Đã kết nối {ip}")
                self.refresh()
            else:
                messagebox.showerror("Lỗi", "Không kết nối được.\nKiểm tra IP và ADB WiFi đã bật.")
        
        ttk.Button(win, text="Kết nối", command=do_connect).pack(pady=10)
        ttk.Label(win, text="Hướng dẫn:\n1. Cắm USB, chạy: adb tcpip 5555\n2. Rút USB\n3. Nhập IP và kết nối", justify="left").pack(pady=5)

    def optimize_adb_ui(self):
        """Tối ưu ADB từ UI."""
        self.log("GUI", "Đang tối ưu ADB...")
        def do_opt():
            if optimize_adb():
                self.log("GUI", "ADB đã tối ưu. Bấm Refresh.")
            else:
                self.log("GUI", "Tối ưu ADB lỗi")
        threading.Thread(target=do_opt, daemon=True).start()

    def restart_adb_manual(self):
        """Không restart ADB để tránh xung đột PhoneWall/Coord."""
        self.log("ADB", "Bỏ qua restart để không xung đột PhoneWall/Coord")
        self.log("ADB", "Nếu cần restart, đóng PhoneWall/Coord trước")
        self.refresh()

    def _initial_refresh(self):
        """Không tự quét khi mở để tránh xung đột PhoneWall/Coord."""
        self.log("GUI", "Sẵn sàng. Bấm Refresh để quét thiết bị.")
        
    def run_diagnose(self):
        self.log("DIAG", "=== Bắt đầu chẩn đoán ADB ===")
        summary = diagnose_adb(self.log)
        self.log("DIAG", "=== Kết thúc chẩn đoán ===")
        messagebox.showinfo("Chẩn đoán ADB", summary[:800] + ("..." if len(summary) > 800 else ""))

    def _toggle_viewer_friendly(self):
        enabled = self.viewer_friendly_var.get()
        set_viewer_friendly(enabled)
        self.log("GUI", f"Viewer-Friendly mode: {'ON' if enabled else 'OFF'}")

    def apply_adb_path(self):
        global ADB
        path = self.adb_path_var.get().strip() or "adb"
        ADB = path
        self.config_data["adb_path"] = path
        save_config(self.config_data)
        self.log("GUI", f"Đã đổi ADB path: {path}")
        self.refresh()

    def connect_wifi(self):
        ip = self.wifi_ip_var.get().strip()
        if not ip:
            messagebox.showwarning("Wireless", "Nhập IP hoặc IP:port")
            return
        success, out = connect_wireless(ip, self.log)
        if success:
            self.after(800, self.refresh)
        else:
            messagebox.showwarning("Wireless", f"Kết nối thất bại:\n{out}")

    def disconnect_wifi(self):
        ip = self.wifi_ip_var.get().strip()
        if not ip:
            messagebox.showwarning("Wireless", "Nhập IP hoặc IP:port")
            return
        disconnect_wireless(ip, self.log)
        self.after(500, self.refresh)

    def enable_tcp_selected(self):
        """Enable TCP mode on currently listed USB devices (first one or prompt)."""
        devs = [d for d in list_devices() if ":" not in d]  # USB devices only
        if not devs:
            messagebox.showinfo("Wireless", "Không có thiết bị USB nào để bật TCP.\nCắm USB trước, bật tcpip, rồi mới adb connect IP:5555")
            return
        if len(devs) == 1:
            serial = devs[0]
        else:
            # simple: use first, or could improve with dialog
            serial = devs[0]
            self.log("GUI", f"Bật TCP trên thiết bị USB đầu tiên: {serial}")
        ok = enable_tcpip(serial, 5555, self.log)
        if ok:
            messagebox.showinfo("Wireless", f"Đã bật TCP 5555 trên {serial}\nGiờ rút USB và dùng adb connect IP:5555\n(hoặc nhập IP vào ô trên rồi Connect)")
        else:
            messagebox.showwarning("Wireless", "Không bật được TCP mode. Kiểm tra USB debugging.")

    def toggle_ws(self):
        """Bật/tắt WebSocket server."""
        if not hasattr(self, "_ws_running") or not self._ws_running:
            if start_ws_server(8765, self.log):
                self._ws_running = True
                self.log("WS", "WebSocket đã bật: ws://localhost:8765")
            else:
                self.log("WS", "Không bật được. Cài: pip install websockets")
        else:
            self.log("WS", "WebSocket đang chạy")

    def log(self, serial, msg):
        """Gọi được từ mọi luồng. Dòng log được gom lại và ghi lên GUI mỗi 150ms."""
        ts = time.strftime("%H:%M:%S")
        bufs = self.__dict__.setdefault("_log_buf", {})
        bufs.setdefault(serial, collections.deque(maxlen=200)).append(f"[{ts}] {msg}")
        self.__dict__.setdefault("_pending_logs", collections.deque(maxlen=20000)).append((serial, ts, msg))
        try:
            self._stat_feed(serial, str(msg))
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 📊 Theo dõi nhiều máy: đọc log từng máy → số bấm / hụt / phục hồi / kẹt / màn hình / lỗi gần nhất
    # ------------------------------------------------------------------
    def _stat_feed(self, serial, msg):
        ds = self.__dict__.setdefault("_dstat", {})
        now = time.time()
        if msg.startswith("OK: ") or msg.startswith("Chạy: "):        # bắt đầu chạy → đếm lại
            ds[serial] = None
        st = ds.get(serial)
        if st is None:
            st = ds[serial] = {"start": now, "taps": 0, "miss": 0, "warn": 0, "recover": 0, "stuck": 0,
                               "last_ok": now, "last_err": "", "err_t": 0.0, "state": "", "state_t": now,
                               "recent": collections.deque(maxlen=40)}
        if "🔀 STATE" in msg and "→" in msg:
            st["state"] = msg.split("→", 1)[1].strip().split(" (")[0]
            st["state_t"] = now
        bad = ""
        if "⏰ Kẹt" in msg and "→ phục hồi" in msg:
            st["stuck"] += 1
            bad = msg
        elif msg.startswith("🛟 Lệnh"):
            st["recover"] += 1
            st["recent"].append(now)
            bad = msg
        elif "⛔ DỪNG" in msg or "[ERROR]" in msg or "[CONN]" in msg:
            bad = msg
        elif "[WARN]" in msg:
            st["warn"] += 1
            bad = msg
        if bad:
            st["last_err"], st["err_t"] = bad.replace("[WARN] ", "")[:160], now
        if "không thấy" in msg or "chưa biến mất" in msg or "bấm 2 lần mà" in msg:
            st["miss"] += 1
        if "→ chạm" in msg or "→ TAP" in msg or msg.startswith("TAP ") or msg.startswith("TAP_COLOR"):
            st["taps"] += 1
            st["last_ok"] = now
        elif " OK" in msg or "✅" in msg:
            st["last_ok"] = now

    def _dash_rows(self):
        """Mỗi máy 1 dòng: (mức 0 xanh / 1 cam / 2 đỏ / -1 nghỉ, số máy, serial, các cột, lý do)."""
        now = time.time()
        nums = device_numbers(list(self.rows))
        ds = self.__dict__.get("_dstat", {})
        out = []
        for serial, info in self.rows.items():
            w = info.get("worker")
            status = info["status_var"].get() if info.get("status_var") else "?"
            st = ds.get(serial) or {}
            end = (getattr(w, "end_reason", "") or "") if w else ""
            running = status in ("Running", "Stopping...")
            why = []
            lvl = 0 if running else -1
            if status == "Disconnected":
                lvl, why = 2, ["mất kết nối"]
            elif not running and end and not any(k in end for k in ("Chạy hết", "Đã dừng", "Stop", "dừng tay", "Hết giờ hẹn")):
                lvl, why = 2, [f"DỪNG: {end}"]
            elif running:
                idle = now - st.get("last_ok", now)
                if idle > 180:
                    lvl, why = 1, why + [f"{idle / 60:.0f} phút không bấm được gì"]
                rec = [t for t in st.get("recent", []) if now - t < 600]
                if len(rec) >= 2:
                    lvl, why = 1, why + [f"phục hồi {len(rec)} lần / 10 phút"]
                if st.get("state") in ("?", "LỖI") and now - st.get("state_t", now) > 20:
                    lvl, why = 1, why + [f"ở màn '{st['state']}' {now - st['state_t']:.0f}s"]
                if st.get("miss", 0) >= 10 and st.get("miss", 0) > st.get("taps", 0):
                    lvl, why = 1, why + ["hụt nhiều hơn bấm được"]
            dur = lambda t: (f"{t:.0f}s" if t < 120 else f"{t / 60:.0f}p")
            scr = st.get("state") or ""
            if scr:
                scr += f" · {dur(now - st.get('state_t', now))}"
            line = ""
            if w is not None and running:
                line = f"{getattr(w, 'cur_line', 0)}"
            elif w is not None and getattr(w, "resume_line", None):
                line = f"⏸{w.resume_line}"
            last_ok = st.get("last_ok")
            out.append((lvl, nums.get(serial, 0), serial, [
                str(nums.get(serial, "")), info.get("base_label", serial)[:22],
                {2: "● Lỗi", 1: "● Cần xem", 0: "● Chạy", -1: "○ Nghỉ"}[lvl],
                scr, line, str(st.get("taps", 0)), str(st.get("miss", 0)),
                f"{st.get('recover', 0)} / {st.get('stuck', 0)}",
                (dur(now - last_ok) + " trước") if (running and last_ok) else "",
                "; ".join(why) or st.get("last_err", "")], st))
        out.sort(key=lambda r: (-r[0] if r[0] >= 0 else 1, r[1]))
        return out

    def _dash_counts(self):
        c = {2: 0, 1: 0, 0: 0, -1: 0}
        for r in self._dash_rows():
            c[r[0]] += 1
        return c

    # ------------------------------------------------------------------
    # Nhớ dòng lệnh từng máy → mở lại tool / tắt PC vẫn chạy tiếp đúng chỗ
    # ------------------------------------------------------------------
    def _load_last_lines(self):
        try:
            with open(LAST_LINES_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            return {k: v for k, v in d.items() if isinstance(v, dict) and v.get("line")}
        except Exception:
            return {}

    @staticmethod
    def _same_file(a, b):
        try:
            return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
        except Exception:
            return False

    def _save_last_lines(self):
        data = dict(self._last_lines)
        for serial, info in list(getattr(self, "rows", {}).items()):
            w = info.get("worker")
            if w is None:
                continue
            path = w.file_var.get().strip()
            if w.is_running() and w.cur_line and path:
                data[serial] = {"file": os.path.abspath(path), "line": w.cur_line, "running": True,
                                "t": time.strftime("%d/%m %H:%M")}
            elif w.cur_line and path and w.end_reason and not w.resume_line:
                old = data.get(serial) or {}
                if old.get("running") or not self._same_file(old.get("file"), path) or old.get("line") != w.cur_line:
                    data[serial] = {"file": os.path.abspath(path), "line": w.cur_line, "running": False,
                                    "t": time.strftime("%d/%m %H:%M"), "reason": w.end_reason[:80]}
        self._last_lines = data
        key = json.dumps(data, sort_keys=True, ensure_ascii=False)
        if key == self._lines_key:
            return
        try:
            tmp = LAST_LINES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(key)
            os.replace(tmp, LAST_LINES_FILE)
            self._lines_key = key
        except Exception as e:
            print(f"[last_lines] {e}")

    def _script_cmds(self, path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        except Exception:
            return []

    def _lines_tick(self):
        """Mỗi 3 giây: lưu dòng đang chạy; máy vừa hiện ra → báo lần trước dừng ở đâu."""
        try:
            for serial, info in list(getattr(self, "rows", {}).items()):
                w = info.get("worker")
                if w is None:
                    continue
                if w.is_running():
                    w.resume_line = w.resume_info = None
                    continue
                if getattr(w, "_resume_checked", False):
                    continue
                w._resume_checked = True
                e = self._last_lines.get(serial)
                path = w.file_var.get().strip()
                if not e or not self._same_file(e.get("file"), path) or w.cur_line:
                    continue
                cmds = self._script_cmds(path)
                n = int(e.get("line") or 0)
                if not cmds or not 1 <= n <= len(cmds):
                    continue
                w.resume_line, w.resume_info = n, e
                how = "đang chạy" if e.get("running") else "đã dừng"
                why = f" ({e['reason']})" if not e.get("running") and e.get("reason") else ""
                self.log(serial, f"↩ Lần trước ({e.get('t', '?')}) {how} ở lệnh {n}/{len(cmds)}{why}: {cmds[n - 1][:60]} "
                                 f"— bấm ⏯ Chạy tiếp hoặc chuột phải ▶ để chạy từ lệnh này")
            self._save_last_lines()
            waiting = [s for s, i in getattr(self, "rows", {}).items()
                       if i.get("worker") is not None and i["worker"].resume_line and not i["worker"].is_running()]
            if waiting:
                self.resume_btn.config(text=f"⏯ Chạy tiếp ({len(waiting)} máy)")
                if not self.resume_btn.winfo_ismapped():
                    self.resume_btn.pack(side="left", padx=4, after=self.dash_btn)
            elif self.resume_btn.winfo_ismapped():
                self.resume_btn.pack_forget()
        except Exception as e:
            print(f"[last_lines] {e}")
        self.after(3000, self._lines_tick)

    def resume_all(self):
        """Chạy tiếp mọi máy từ đúng lệnh lần trước (máy lần trước đang chạy; máy đã dừng thì hỏi)."""
        items = [(s, i["worker"]) for s, i in getattr(self, "rows", {}).items()
                 if i.get("worker") is not None and i["worker"].resume_line and not i["worker"].is_running()]
        if not items:
            return
        was_running = [(s, w) for s, w in items if (w.resume_info or {}).get("running")]
        stopped = [(s, w) for s, w in items if not (w.resume_info or {}).get("running")]
        go = list(was_running)
        if stopped and messagebox.askyesno(
                "Chạy tiếp",
                f"{len(was_running)} máy lần trước đang chạy → chạy tiếp từ đúng lệnh.\n"
                f"{len(stopped)} máy lần trước đã dừng (hết script / lỗi / bấm Stop).\n\n"
                "Chạy tiếp cả các máy đã dừng không?"):
            go += stopped
        for s, w in go:
            n = w.resume_line
            w.resume_line = w.resume_info = None
            w.start_from(n)
        if go:
            self.log("SYSTEM", f"⏯ Chạy tiếp {len(go)} máy từ đúng lệnh lần trước")

    def _dash_tick(self):
        """Nút 📊 trên thanh công cụ luôn hiện số máy lỗi / cần xem (không phải mở bảng)."""
        try:
            c = self._dash_counts()
            b = getattr(self, "dash_btn", None)
            if b is not None:
                if not getattr(self, "_dash_styled", False):
                    stl = ttk.Style(self)
                    stl.configure("DashBad.TButton", foreground="#c0392b", font=("Segoe UI", 9, "bold"))
                    stl.configure("DashWarn.TButton", foreground="#d35400", font=("Segoe UI", 9, "bold"))
                    self._dash_styled = True
                parts = [f"{c[2]} lỗi" if c[2] else "", f"{c[1]} cần xem" if c[1] else "", f"{c[0]} chạy"]
                b.config(text="📊 Theo dõi: " + " · ".join(x for x in parts if x),
                         style="DashBad.TButton" if c[2] else "DashWarn.TButton" if c[1] else "TButton")
        except Exception:
            pass
        self.after(2000, self._dash_tick)

    def open_dashboard(self):
        w0 = getattr(self, "_dash_win", None)
        if w0 is not None and w0.winfo_exists():
            w0.lift()
            return
        win = self._dash_win = tk.Toplevel(self)
        win.title("📊 Theo dõi tất cả máy")
        win.geometry("1180x560")
        top = ttk.Frame(win)
        top.pack(fill="x", padx=6, pady=4)
        summary = tk.StringVar()
        cnt_lbl = {}
        for lv_, col_, txt_ in ((2, "#c0392b", "dừng lỗi"), (1, "#e67e22", "cần xem"),
                                (0, "#27ae60", "chạy tốt"), (-1, "#888888", "nghỉ")):
            cnt_lbl[lv_] = (tk.Label(top, text="", fg=col_, font=("Segoe UI", 10, "bold")), txt_)
            cnt_lbl[lv_][0].pack(side="left", padx=(0, 10))
        ttk.Label(top, textvariable=summary, foreground="#555").pack(side="left")
        only_bad = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Chỉ máy có vấn đề", variable=only_bad).pack(side="left", padx=12)
        cols = (("so", "#", 40), ("ten", "Máy", 150), ("tt", "Trạng thái", 90), ("man", "Màn hình", 120),
                ("dong", "Dòng", 50), ("bam", "Bấm", 55), ("hut", "Hụt", 50), ("ph", "Phục hồi/Kẹt", 90),
                ("cuoi", "Bấm cuối", 85), ("ly", "Lý do / lỗi gần nhất", 420))
        tree = ttk.Treeview(win, columns=[c[0] for c in cols], show="headings", selectmode="extended")
        for k, t, wd in cols:
            tree.heading(k, text=t)
            tree.column(k, width=wd, anchor="w", stretch=(k == "ly"))
        tree.tag_configure("2", background="#f8d0d0", foreground="#a01818")
        tree.tag_configure("1", background="#fde7c4", foreground="#a04000")
        tree.tag_configure("0", foreground="#1e7e34")
        tree.tag_configure("-1", foreground="#888888")
        sb = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=4)
        sb.pack(side="left", fill="y", pady=4)
        ttk.Label(win, text="Đỏ = máy đã DỪNG vì lỗi · Cam = đang chạy nhưng có dấu hiệu kẹt / hụt nhiều / phục hồi liên tục.\n"
                            "Nhấp đúp 1 dòng = xem log máy đó.", foreground="#555").pack(side="bottom")
        bf = ttk.Frame(win)
        bf.pack(side="right", fill="y", padx=6)

        def sel():
            return [i for i in tree.selection()]

        def restart_bad():
            ss = sel() or [r[2] for r in self._dash_rows() if r[0] == 2]
            n = 0
            for s_ in ss:
                info = self.rows.get(s_)
                if info and info.get("worker") and not info["worker"].is_running():
                    info["worker"].start()
                    n += 1
            summary.set(f"▶ Đã chạy lại {n} máy")

        def stop_sel():
            for s_ in sel():
                info = self.rows.get(s_)
                if info and info.get("worker"):
                    info["worker"].stop()

        def show_log(s_=None):
            s_ = s_ or (sel() or [None])[0]
            if not s_:
                return
            lw = tk.Toplevel(win)
            lw.title(f"Log máy {s_}")
            lw.geometry("820x480")
            tx = tk.Text(lw, font=("Consolas", 9), wrap="none")
            tx.pack(fill="both", expand=True)
            lines = list(self.__dict__.get("_log_buf", {}).get(s_, []))
            for ln in lines:
                tg = "e" if ("⛔" in ln or "[ERROR]" in ln or "⏰ Kẹt" in ln) else "w" if ("[WARN]" in ln or "🛟" in ln) \
                    else "s" if "🔀 STATE" in ln else ""
                tx.insert("end", ln + "\n", tg)
            tx.tag_configure("e", foreground="#c0392b")
            tx.tag_configure("w", foreground="#d35400")
            tx.tag_configure("s", foreground="#2471a3")
            tx.see("end")
            ttk.Button(lw, text="Chi tiết máy", command=lambda: self.show_device_detail(s_)).pack(pady=3)

        def export():
            d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
            os.makedirs(d, exist_ok=True)
            fp = os.path.join(d, time.strftime("bao_cao_%Y%m%d_%H%M%S.csv"))
            import csv
            with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.writer(f)
                wr.writerow([c[1] for c in cols] + ["Serial"])
                for r in self._dash_rows():
                    wr.writerow(r[3] + [r[2]])
            summary.set(f"📄 Đã lưu {fp}")

        for t_, cmd in (("📋 Xem log", show_log), ("▶ Chạy lại máy lỗi", restart_bad), ("■ Dừng máy chọn", stop_sel),
                        ("📄 Xuất báo cáo", export)):
            ttk.Button(bf, text=t_, command=cmd, width=18).pack(pady=3)
        tree.bind("<Double-1>", lambda e: show_log(tree.identify_row(e.y) or None))

        def refresh():
            if not win.winfo_exists():
                return
            rows = self._dash_rows()
            c = {2: 0, 1: 0, 0: 0, -1: 0}
            for r in rows:
                c[r[0]] += 1
            for lv_, (lb_, txt_) in cnt_lbl.items():
                lb_.config(text=f"{'●' if lv_ >= 0 else '○'} {c[lv_]} {txt_}")
            if summary.get() and int(time.time()) % 6 == 0:
                summary.set("")
            keep = set(tree.selection())
            want = [r for r in rows if not only_bad.get() or r[0] >= 1]
            have = list(tree.get_children())
            for iid in have:
                if iid not in {r[2] for r in want}:
                    tree.delete(iid)
            for k, r in enumerate(want):
                if tree.exists(r[2]):
                    tree.item(r[2], values=r[3], tags=(str(r[0]),))
                    tree.move(r[2], "", k)
                else:
                    tree.insert("", k, iid=r[2], values=r[3], tags=(str(r[0]),))
            tree.selection_set([i for i in keep if tree.exists(i)])
            win.after(1000, refresh)
        refresh()

    def _flush_logs(self):
        pend = self.__dict__.get("_pending_logs")
        try:
            if pend:
                per_dev, general = {}, []
                for _ in range(len(pend)):
                    serial, ts, msg = pend.popleft()
                    row = self.rows.get(serial)
                    if row and row.get("dev_log"):
                        per_dev.setdefault(serial, []).append(f"[{ts}] {msg}\n")
                    else:
                        general.append(f"[{ts}][{serial}] {msg}\n")
                for serial, lines in per_dev.items():
                    w = self.rows[serial]["dev_log"]
                    w.insert("end", "".join(lines[-200:]))
                    n = int(w.index("end-1c").split(".")[0])
                    if n > 200:
                        w.delete("1.0", f"{n - 200}.0")
                    w.see("end")
                if general and getattr(self, "log_text", None):
                    w = self.log_text
                    w.insert("end", "".join(general[-2000:]))
                    n = int(w.index("end-1c").split(".")[0])
                    if n > 3000:
                        w.delete("1.0", f"{n - 3000}.0")
                    w.see("end")
        except Exception as e:
            print(f"[LOG] {e}")
        self.after(150, self._flush_logs)

    def notify_master(self, from_serial, msg):
        """Gửi thông báo từ máy phụ về máy chủ (hiện trên card + Telegram)."""
        nicknames = self.config_data.get("nicknames", {})
        push_event("notify", from_serial, nicknames.get(from_serial, from_serial[:8]), msg)
        master = self.config_data.get("master_serial", "")
        if not master or from_serial == master:
            return
        from_name = nicknames.get(from_serial, from_serial[:8])
        master_name = nicknames.get(master, "Máy chủ")
        text = f"📩 [{from_name}] → [{master_name}]: {msg}"
        # Hiện trên card máy chủ
        if master in self.rows and "notify_var" in self.rows[master]:
            self.rows[master]["notify_var"].set(text[:80])
        # Thông báo local (không qua Telegram) nếu bật
        if getattr(self, "local_notify_var", None) and self.local_notify_var.get():
            local_notify(f"Từ {from_name}", msg)
            # Cửa sổ nổi nhỏ
            self._show_popup(from_name, msg)
        # Telegram (nếu đã cấu hình)
        if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            send_telegram(text)
        self.log(master, f"Nhận từ {from_name}: {msg}")

    def _show_popup(self, from_name, msg):
        """Cửa sổ nổi không chặn, tự tắt sau 8 giây."""
        try:
            pop = tk.Toplevel(self)
            pop.title("Thông báo")
            pop.geometry("340x120")
            pop.attributes("-topmost", True)
            pop.resizable(False, False)
            tk.Label(pop, text=f"Từ: {from_name}", font=("Segoe UI", 10, "bold"), fg="#c0392b").pack(anchor="w", padx=10, pady=(8, 2))
            tk.Label(pop, text=msg[:120], wraplength=310, justify="left").pack(anchor="w", padx=10)
            ttk.Button(pop, text="Đóng", command=pop.destroy).pack(pady=6)
            pop.after(8000, pop.destroy)
        except Exception:
            pass

    def _save_local_notify(self):
        self.config_data["local_notify"] = self.local_notify_var.get()
        save_config(self.config_data)

    def save_telegram(self):
        token = self.tg_token_var.get().strip()
        chat = self.tg_chat_var.get().strip()
        self.config_data["tg_token"] = token
        self.config_data["tg_chat"] = chat
        save_config(self.config_data)
        set_telegram(token, chat)
        if token and chat:
            ok = send_telegram("✅ Toolclick đã kết nối Telegram.")
            if ok:
                messagebox.showinfo("Telegram", "Đã lưu và gửi tin test thành công!")
            else:
                messagebox.showwarning("Telegram", "Đã lưu nhưng gửi test thất bại.\nKiểm tra Token và Chat ID.")
        else:
            messagebox.showinfo("Telegram", "Đã xóa cấu hình Telegram.")

    def test_click(self):
        """Test click trên thiết bị đầu tiên."""
        if not self.rows:
            messagebox.showwarning("Test", "Không có thiết bị")
            return
        serial = list(self.rows.keys())[0]
        self.log("TEST", f"Test click trên {serial[:12]}...")
        
        def _test():
            adb = get_adb_exe()
            # Test 1: get-state
            r = subprocess.run([*adb_prefix(serial), "get-state"], 
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            state = (r.stdout or "").strip()
            self.log("TEST", f"State: {state}")
            
            if state != "device":
                self.log("TEST", "Thiết bị không online!")
                return
            
            # Test 2: input tap
            self.log("TEST", "Gửi tap 500 500...")
            r = subprocess.run([*adb_prefix(serial), "shell", "input", "tap", "500", "500"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if r.returncode == 0:
                self.log("TEST", "Tap OK!")
            else:
                self.log("TEST", f"Tap lỗi: {r.stderr}")
        
        threading.Thread(target=_test, daemon=True).start()

    def pick_run_file(self):
        """Chọn file TXT và đồng bộ cho tất cả máy."""
        path = filedialog.askopenfilename(
            title="Chọn file TXT",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialdir=self.scripts_dir_var.get() or ""
        )
        if not path:
            return
        
        self.run_file_var.set(path)
        
        # Đồng bộ file cho TẤT CẢ máy
        count = 0
        for serial, info in self.rows.items():
            if "file_var" in info:
                info["file_var"].set(path)
                count += 1
        
        self.save_device_configs()
        self.log("GUI", f"Đã chọn: {os.path.basename(path)}")
        self.log("GUI", f"Đồng bộ cho {count}/{len(self.rows)} máy")

    def run_file_all(self):
        """Chạy file đã chọn trên tất cả máy."""
        path = self.run_file_var.get().strip() if hasattr(self, "run_file_var") else ""
        
        # Nếu chưa có file, mở dialog chọn
        if not path:
            path = filedialog.askopenfilename(
                title="Chọn file TXT",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
            if not path:
                return
            if hasattr(self, "run_file_var"):
                self.run_file_var.set(path)
        
        if not os.path.isfile(path):
            messagebox.showerror("RUN", f"File không tồn tại:\n{path}")
            return
        
        count = 0
        for serial, info in self.rows.items():
            if "file_var" in info:
                info["file_var"].set(path)
            if "worker" in info:
                info["worker"].start()
                count += 1
        
        self.log("GUI", f"RUN {os.path.basename(path)} trên {count} máy")

    def open_display_sync(self):
        """Đồng bộ độ phân giải / dpi / cỡ chữ cho nhiều máy (giống PhoneWall)."""
        win = tk.Toplevel(self)
        win.title("📐 Đồng bộ màn hình")
        win.geometry("760x520")
        ttk.Label(win, text="Chọn máy (Ctrl/Shift để chọn nhiều, không chọn = tất cả). Máy cùng tỉ lệ 18.5:9 "
                            "(S8, S8+, S9, S9+, Note 8, Note 9) đặt chung được.", wraplength=740).pack(anchor="w", padx=8, pady=4)
        cols = ("serial", "model", "size", "dpi", "font", "kq")
        tree = ttk.Treeview(win, columns=cols, show="headings", selectmode="extended", height=12)
        for c, t, w in zip(cols, ("Serial", "Model", "Độ phân giải", "dpi", "Cỡ chữ", "Kết quả"), (150, 90, 100, 50, 55, 280)):
            tree.heading(c, text=t)
            tree.column(c, width=w, anchor="w")
        tree.pack(fill="both", expand=True, padx=8)

        def read_disp(serial):
            r = adb_shell_shared(serial, "wm size; wm density; settings get system font_scale", timeout=10)
            out = (r.stdout or "") if r else ""
            m = re.search(r"Override size:\s*(\d+)x(\d+)", out) or re.search(r"Physical size:\s*(\d+)x(\d+)", out)
            d = re.search(r"Override density:\s*(\d+)", out) or re.search(r"Physical density:\s*(\d+)", out)
            f = re.search(r"(?m)^\s*(\d+(?:\.\d+)?)\s*$", out)
            return ((int(m.group(1)), int(m.group(2))) if m else (0, 0), int(d.group(1)) if d else 0,
                    f.group(1) if f else "?")

        items = {}

        def set_row(serial, **kw):
            def ui():
                iid = items.get(serial)
                if not iid or not tree.exists(iid):
                    return
                vals = list(tree.item(iid)["values"])
                for k, v in kw.items():
                    vals[cols.index(k)] = v
                tree.item(iid, values=vals)
            try:
                self.after(0, ui)
            except Exception:
                pass

        def load():
            tree.delete(*tree.get_children())
            items.clear()
            for s in list_devices():
                items[s] = tree.insert("", "end", values=(s, "", "", "", "", ""))

            def work():
                for s in list(items):
                    (w, h), dpi, font = read_disp(s)
                    set_row(s, model=get_device_model(s), size=f"{w}x{h}", dpi=dpi, font=font)
            threading.Thread(target=work, daemon=True).start()

        frm = ttk.Frame(win)
        frm.pack(fill="x", padx=8, pady=6)
        presets = {
            "FHD+ 1080x2220 · 420dpi (mặc định S9+/Note 8)": (1080, 2220, 420),
            "HD+ 720x1480 · 280dpi (nhẹ máy)": (720, 1480, 280),
            "WQHD+ 1440x2960 · 560dpi (nét nhất)": (1440, 2960, 560),
        }
        pvar = tk.StringVar(value=list(presets)[0])
        wv, hv, dv = tk.IntVar(value=1080), tk.IntVar(value=2220), tk.IntVar(value=420)

        def on_preset(*_):
            w, h, d = presets[pvar.get()]
            wv.set(w); hv.set(h); dv.set(d)
        cb = ttk.Combobox(frm, textvariable=pvar, values=list(presets), width=42, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", on_preset)
        for lbl, var in (("Rộng", wv), ("Cao", hv), ("dpi", dv)):
            ttk.Label(frm, text=f"  {lbl}").pack(side="left")
            ttk.Entry(frm, textvariable=var, width=6).pack(side="left")
        font_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(win, text="Đặt cỡ chữ hệ thống = 1.0 (cỡ chữ khác nhau cũng làm lệch nút)",
                        variable=font_var).pack(anchor="w", padx=8)
        ttk.Label(win, foreground="#c0392b", wraplength=740,
                  text="⚠ Đổi độ phân giải thì ẢNH MẪU (FIND) và toạ độ cũ được ghi ở độ phân giải khác sẽ lệch: "
                       "chụp lại ảnh mẫu / ghi lại kịch bản ở độ phân giải mới (hoặc bật Scale + Res = độ phân giải lúc ghi).").pack(anchor="w", padx=8, pady=2)

        def targets():
            sel = [tree.item(i)["values"][0] for i in tree.selection()]
            return [str(x) for x in (sel or list(items))]

        def after_change(serial):
            _SCREEN_CACHE.pop(serial, None)          # quên kích thước cũ
            _GRAY_CACHE.pop(serial, None)
            _LAST_SCREENCAP.pop(serial, None)
            if _SL is not None:
                try:
                    _SL.close(serial)                 # phiên scrcpy mở lại theo kích thước mới
                except Exception:
                    pass

        def run(apply):
            try:
                w, h, d = int(wv.get()), int(hv.get()), int(dv.get())
            except (tk.TclError, ValueError):
                messagebox.showerror("Sai số", "Rộng / Cao / dpi phải là số", parent=win)
                return
            ss = targets()
            if not messagebox.askyesno("Xác nhận", (f"Đặt {w}x{h} · {d}dpi" if apply else "Trả về mặc định")
                                       + f" cho {len(ss)} máy?", parent=win):
                return
            setf = font_var.get()

            def one(s):
                set_row(s, kq="… đang đặt")
                if apply:
                    cmd = f"wm size {w}x{h}; wm density {d}" + ("; settings put system font_scale 1.0" if setf else "")
                else:
                    cmd = "wm size reset; wm density reset"
                adb_shell_shared(s, cmd, timeout=20)
                time.sleep(0.8)
                after_change(s)
                (nw, nh), nd, nf = read_disp(s)
                ok = (not apply) or (nw, nh, nd) == (w, h, d)
                set_row(s, size=f"{nw}x{nh}", dpi=nd, font=nf, kq=("✔ xong" if ok else "✘ máy chặn đổi"))
                self.log(s, f"[MÀN HÌNH] {nw}x{nh} · {nd}dpi" + ("" if ok else " (chưa đổi được)"))

            def work():
                ts = [threading.Thread(target=one, args=(s,), daemon=True) for s in ss]
                for i, t in enumerate(ts):
                    t.start()
                    if i % 10 == 9:
                        time.sleep(0.5)
                for t in ts:
                    t.join()
                self.log("GUI", f"📐 Đồng bộ màn hình xong {len(ss)} máy")
            threading.Thread(target=work, daemon=True).start()

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=8, pady=6)
        ttk.Button(bf, text="Áp dụng", command=lambda: run(True)).pack(side="left")
        ttk.Button(bf, text="Trả về mặc định của máy", command=lambda: run(False)).pack(side="left", padx=6)
        ttk.Button(bf, text="Tải lại", command=load).pack(side="left")
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="right")
        load()

    def set_source_res(self):
        """Đặt độ phân giải nguồn (máy ghi script)."""
        win = tk.Toplevel(self)
        win.title("Độ phân giải nguồn")
        win.geometry("300x150")
        
        ttk.Label(win, text="Máy ghi script:").pack(pady=5)
        res_var = tk.StringVar(value="S10 5G (1440x3040)")
        resolutions = [
            "S9+ (1440x2960)",
            "S10 5G (1440x3040)",
            "Note 9 (1440x2960)",
            "Note 10+ (1440x3040)",
            "S9 (1440x2960)",
            "S10 (1440x3040)",
        ]
        combo = ttk.Combobox(win, textvariable=res_var, values=resolutions, width=25)
        combo.pack(pady=5)
        
        def do_set():
            sel = res_var.get()
            if "3040" in sel:
                set_auto_scale(True, 1440, 3040)
            else:
                set_auto_scale(True, 1440, 2960)
            self.auto_scale_var.set(True)
            self.log("GUI", f"Source: {sel}")
            win.destroy()
        
        ttk.Button(win, text="Đặt", command=do_set).pack(pady=10)

    def toggle_auto_scale(self):
        """Bật/tắt auto-scale."""
        enabled = self.auto_scale_var.get()
        set_auto_scale(enabled, 1440, 3040)  # S10 5G → S9+
        self.log("GUI", f"Auto-scale: {'BẬT' if enabled else 'TẮT'} (S10 5G → thiết bị)")

    def pick_scripts_dir(self):
        d = filedialog.askdirectory(title="Chọn thư mục chứa file .txt")
        if d:
            self.scripts_dir_var.set(d)
            self.config_data["scripts_dir"] = d
            save_config(self.config_data)
            share_scripts_dir(d)
            self.refresh()

    def _list_script_files(self):
        d = self.scripts_dir_var.get().strip()
        files = []
        # Nếu chưa set thư mục, thử lấy từ file đang chọn của device đầu tiên
        if not d:
            for info in getattr(self, "rows", {}).values():
                cur = info.get("file_var", tk.StringVar()).get().strip()
                if cur and os.path.isfile(cur):
                    d = os.path.dirname(cur)
                    break
        if d and os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                if name.lower().endswith(".txt"):
                    files.append(os.path.join(d, name))
        return files

    def load_gmails_from_device(self, serial):
        """Tự động lấy Gmail từ thiết bị. Thử nhiều cách."""
        self.log(serial[:8], "Đang lấy Gmail...")
        
        def do_load():
            import re
            gmails = []
            
            # Cách 1: dumpsys account
            r = adb_shell_shared(serial, "dumpsys account", timeout=15)
            output = (r.stdout or "") + (r.stderr or "")
            emails = re.findall(r'[\w\.\-\+]+@[\w\.\-]+\.\w+', output, re.IGNORECASE)
            for e in emails:
                if e.lower() not in [g.lower() for g in gmails]:
                    gmails.append(e)
            
            # Cách 2: settings
            if not gmails:
                r2 = adb_shell_shared(serial, "settings get secure android_id", timeout=5)
            
            # Cách 3: pm list accounts
            r3 = adb_shell_shared(serial, "dumpsys account | grep -i account", timeout=10)
            output3 = (r3.stdout or "") + (r3.stderr or "")
            emails3 = re.findall(r'[\w\.\-\+]+@[\w\.\-]+\.\w+', output3, re.IGNORECASE)
            for e in emails3:
                if e.lower() not in [g.lower() for g in gmails]:
                    gmails.append(e)
            
            # Cách 4: content provider
            r4 = adb_shell_shared(serial, "content query --uri content://com.google.android.gsf.gservices", timeout=5)
            
            # Log debug
            self.log(serial[:8], f"Output length: {len(output)}")
            
            if gmails:
                self.log(serial[:8], f"Tìm thấy {len(gmails)} email")
                self.after(0, lambda: self._show_gmail_picker(serial, gmails))
            else:
                self.log(serial[:8], "Không tìm thấy. Thử nhập thủ công.")
                # Hiện dialog nhập thủ công
                self.after(0, lambda: self.edit_account_info(serial))
        
        threading.Thread(target=do_load, daemon=True).start()

    def _show_gmail_picker(self, serial, gmails):
        """Hiện dialog chọn Gmail để thêm."""
        win = tk.Toplevel(self)
        win.title(f"Gmail từ máy - {serial[:12]}")
        win.geometry("350x300")
        
        ttk.Label(win, text="Chọn Gmail để thêm:").pack(pady=5)
        
        listbox = tk.Listbox(win, selectmode="multiple", height=10)
        listbox.pack(fill="both", expand=True, padx=10, pady=5)
        
        for g in gmails:
            listbox.insert("end", g)
        
        # Select all
        listbox.select_set(0, "end")
        
        def add_selected():
            sel = listbox.curselection()
            if not sel:
                return
            
            # Lấy accounts hiện tại
            accounts = self.config_data.get("accounts", {})
            info = accounts.get(serial, {"list": []})
            acc_list = info.get("list", [])
            existing = [a.get("gmail") for a in acc_list]
            
            for i in sel:
                g = listbox.get(i)
                if g not in existing:
                    acc_list.append({"gmail": g, "server": "", "level": ""})
            
            if "accounts" not in self.config_data:
                self.config_data["accounts"] = {}
            self.config_data["accounts"][serial] = {"list": acc_list}
            save_config(self.config_data)
            
            self.log(serial[:8], f"Đã thêm {len(sel)} Gmail")
            win.destroy()
            self.refresh()
        
        ttk.Button(win, text="Thêm đã chọn", command=add_selected).pack(pady=10)

    def edit_account_info(self, serial):
        """Mỗi Gmail có Server và Cấp riêng."""
        accounts = self.config_data.get("accounts", {})
        info = accounts.get(serial, {"list": []})
        
        # Chuyển format cũ nếu cần
        if "gmails" in info and "list" not in info:
            info["list"] = [{"gmail": g, "server": info.get("server",""), "level": info.get("level","")} for g in info.get("gmails", [])]
        
        win = tk.Toplevel(self)
        win.title(f"Tài khoản - {serial[:12]}")
        win.geometry("450x400")
        
        # Form nhập
        form = ttk.Frame(win)
        form.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(form, text="Gmail:").grid(row=0, column=0, sticky="w")
        gmail_var = tk.StringVar()
        ttk.Entry(form, textvariable=gmail_var, width=25).grid(row=0, column=1, padx=5)
        
        ttk.Label(form, text="Server:").grid(row=1, column=0, sticky="w")
        server_var = tk.StringVar()
        ttk.Entry(form, textvariable=server_var, width=25).grid(row=1, column=1, padx=5)
        
        ttk.Label(form, text="Cấp:").grid(row=2, column=0, sticky="w")
        level_var = tk.StringVar()
        ttk.Entry(form, textvariable=level_var, width=25).grid(row=2, column=1, padx=5)
        
        # Danh sách
        ttk.Label(win, text="Danh sách:").pack(anchor="w", padx=10)
        
        cols = ("gmail", "server", "level")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=8)
        tree.heading("gmail", text="Gmail")
        tree.heading("server", text="Server")
        tree.heading("level", text="Cấp")
        tree.column("gmail", width=180)
        tree.column("server", width=100)
        tree.column("level", width=60)
        tree.pack(fill="both", expand=True, padx=10, pady=5)
        
        # Load data
        for acc in info.get("list", []):
            tree.insert("", "end", values=(acc.get("gmail",""), acc.get("server",""), acc.get("level","")))
        
        def add_acc():
            g = gmail_var.get().strip()
            s = server_var.get().strip()
            l = level_var.get().strip()
            if g:
                tree.insert("", "end", values=(g, s, l))
                gmail_var.set("")
                server_var.set("")
                level_var.set("")
        
        def del_acc():
            sel = tree.selection()
            if sel:
                tree.delete(sel[0])
        
        def on_select(e):
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0])["values"]
                gmail_var.set(vals[0] if vals else "")
                server_var.set(vals[1] if len(vals)>1 else "")
                level_var.set(vals[2] if len(vals)>2 else "")
        
        tree.bind("<<TreeviewSelect>>", on_select)
        
        # Buttons
        btn = ttk.Frame(win)
        btn.pack(fill="x", padx=10, pady=5)
        ttk.Button(btn, text="Thêm", command=add_acc).pack(side="left", padx=2)
        ttk.Button(btn, text="Xóa", command=del_acc).pack(side="left", padx=2)
        
        def save():
            acc_list = []
            for item in tree.get_children():
                vals = tree.item(item)["values"]
                acc_list.append({"gmail": vals[0], "server": vals[1] if len(vals)>1 else "", "level": str(vals[2]) if len(vals)>2 else ""})
            
            if "accounts" not in self.config_data:
                self.config_data["accounts"] = {}
            self.config_data["accounts"][serial] = {"list": acc_list}
            save_config(self.config_data)
            self.log(serial[:8], f"Đã lưu {len(acc_list)} tài khoản")
            win.destroy()
            self.refresh()
        
        ttk.Button(win, text="Lưu tất cả", command=save).pack(pady=10)

    def set_nickname(self, serial):
        current = self.config_data.get("nicknames", {}).get(serial, "")
        name = simpledialog.askstring("Đặt tên máy", f"Tên hiển thị cho {serial}:", initialvalue=current)
        if name is not None and DN and name.strip():
            dup = DN.find_duplicate(name, serial)
            if dup and not messagebox.askyesno("Trùng tên", f"Tên «{name.strip()}» đang dùng cho máy {dup}.\nVẫn đặt trùng?"):
                return
        if name is not None:
            if "nicknames" not in self.config_data:
                self.config_data["nicknames"] = {}
            if name.strip():
                self.config_data["nicknames"][serial] = name.strip()
            else:
                self.config_data["nicknames"].pop(serial, None)
            save_config(self.config_data)
            self.refresh()

    def connect_wifi_all(self):
        """Kết nối WiFi đã lưu cho tất cả máy."""
        # Lấy SSID và password đã lưu
        ssid = self.config_data.get("wifi_ssid", "")
        password = self.config_data.get("wifi_pass", "")
        
        # Dialog nhập nếu chưa có
        win = tk.Toplevel(self)
        win.title("Kết nối WiFi")
        win.geometry("350x180")
        
        ttk.Label(win, text="Tên WiFi (SSID):").pack(pady=2)
        ssid_var = tk.StringVar(value=ssid)
        ttk.Entry(win, textvariable=ssid_var, width=30).pack(pady=2)
        
        ttk.Label(win, text="Mật khẩu:").pack(pady=2)
        pass_var = tk.StringVar(value=password)
        ttk.Entry(win, textvariable=pass_var, width=30, show="*").pack(pady=2)
        
        def do_connect():
            s = ssid_var.get().strip()
            p = pass_var.get().strip()
            if not s:
                messagebox.showwarning("WiFi", "Nhập tên WiFi")
                return
            
            # Lưu config
            self.config_data["wifi_ssid"] = s
            self.config_data["wifi_pass"] = p
            save_config(self.config_data)
            
            win.destroy()
            self._do_wifi_connect(s, p)
        
        ttk.Button(win, text="Kết nối tất cả", command=do_connect).pack(pady=10)

    def _do_wifi_connect(self, ssid, password):
        """Thực hiện kết nối WiFi."""
        if not self.rows:
            return
        
        serials = list(self.rows.keys())
        self.log("GUI", f"Kết nối WiFi '{ssid}' trên {len(serials)} máy...")
        
        def connect_all():
            ok = 0
            fail = 0
            for serial in serials:
                if should_stop():
                    break
                
                # Lệnh kết nối WiFi (Android 10+)
                cmd = f'cmd wifi connect-network "{ssid}" wpa2 "{password}"'
                r = adb_safe(serial, ["shell", cmd], timeout=10)
                
                if r.returncode == 0:
                    ok += 1
                    self.log(serial[:8], f"WiFi OK")
                else:
                    # Thử cách khác
                    cmd2 = f'am broadcast -a android.intent.action.WIFI_CONNECT -e ssid "{ssid}" -e password "{password}"'
                    r2 = adb_safe(serial, ["shell", cmd2], timeout=5)
                    if r2.returncode == 0:
                        ok += 1
                        self.log(serial[:8], f"WiFi OK")
                    else:
                        fail += 1
                        self.log(serial[:8], f"WiFi lỗi")
                
                time.sleep(0.5)
            
            self.log("GUI", f"WiFi: {ok} OK, {fail} lỗi")
        
        _STOP_ALL.clear()
        threading.Thread(target=connect_all, daemon=True).start()

    def open_wifi_settings(self):
        """Mở màn hình WiFi trên tất cả máy (song song, giới hạn luồng)."""
        if not self.rows:
            messagebox.showwarning("WiFi", "Không có thiết bị")
            return
        serials = list(self.rows.keys())
        self.log("GUI", f"Mở WiFi {len(serials)} máy...")

        def do_open():
            ok, fail = get_adb_pool().wifi(serials)
            self.log("GUI", f"WiFi: {ok} OK, {fail} lỗi / {len(serials)}")

        threading.Thread(target=do_open, daemon=True).start()

    def show_network_manager(self):
        """Cửa sổ quản lý mạng/proxy nâng cao."""
        win = tk.Toplevel(self)
        win.title("Quản lý mạng & Proxy")
        win.geometry("1000x550")
        win.transient(self)

        # Toolbar gọn
        toolbar = ttk.Frame(win)
        toolbar.pack(fill="x", padx=8, pady=4)

        ttk.Button(toolbar, text="🔄 Refresh", command=lambda: refresh_list()).pack(side="left", padx=2)
        ttk.Button(toolbar, text="▶ Cấp mạng PC", command=lambda: do_share_pc()).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Mở VPN", command=lambda: do_open_vpn()).pack(side="left", padx=2)
        ttk.Button(toolbar, text="■ Ngắt", command=lambda: do_disable_net()).pack(side="left", padx=2)
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Label(toolbar, text="DNS:").pack(side="left")
        dns_var = tk.StringVar(value="Cloudflare")
        dns_combo = ttk.Combobox(toolbar, textvariable=dns_var, values=list(DNS_SERVERS.keys()), width=10, state="readonly")
        dns_combo.pack(side="left", padx=2)
        ttk.Button(toolbar, text="Proxy", command=lambda: do_set_proxy()).pack(side="left", padx=2)
        ttk.Button(toolbar, text="DNS", command=lambda: do_set_dns()).pack(side="left", padx=2)
        ttk.Button(toolbar, text="✓ Kiểm tra", command=lambda: do_check_net()).pack(side="left", padx=2)

        # Proxy list frame
        proxy_frame = ttk.LabelFrame(win, text="Danh sách Proxy (mỗi dòng 1 proxy: host:port hoặc host:port:user:pass)")
        proxy_frame.pack(fill="x", padx=8, pady=4)
        proxy_text = tk.Text(proxy_frame, height=4, font=("Consolas", 9))
        proxy_text.pack(fill="x", padx=4, pady=4)
        # Load saved proxies
        saved_proxies = self.config_data.get("proxy_list", "")
        proxy_text.insert("1.0", saved_proxies)

        def save_proxy_list():
            self.config_data["proxy_list"] = proxy_text.get("1.0", "end").strip()
            save_config(self.config_data)

        ttk.Button(proxy_frame, text="Lưu danh sách", command=save_proxy_list).pack(anchor="e", padx=4, pady=2)

        # Treeview
        cols = ("serial", "model", "wifi", "proxy", "ip", "ping")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=12, selectmode="extended")
        tree.heading("serial", text="Serial")
        tree.heading("model", text="Model")
        tree.heading("wifi", text="WiFi")
        tree.heading("proxy", text="Proxy")
        tree.heading("ip", text="IP")
        tree.heading("ping", text="Status")
        tree.column("serial", width=160)
        tree.column("model", width=100)
        tree.column("wifi", width=50)
        tree.column("proxy", width=180)
        tree.column("ip", width=120)
        tree.column("ping", width=60)
        tree.pack(fill="both", expand=True, padx=8, pady=4)

        status_lbl = ttk.Label(win, text="Tổng: 0 máy | Đã chọn: 0")
        status_lbl.pack(anchor="w", padx=8, pady=4)

        def update_status():
            total = len(tree.get_children())
            selected = len(tree.selection())
            status_lbl.config(text=f"Tổng: {total} máy | Đã chọn: {selected}")

        tree.bind("<<TreeviewSelect>>", lambda e: update_status())

        def refresh_list():
            tree.delete(*tree.get_children())
            devs = list_devices()
            for s in devs:
                info = self._device_info_cache.get(s, {}) if hasattr(self, "_device_info_cache") else {}
                model = info.get("model", s[:8])
                net = get_network_info(s)
                tree.insert("", "end", values=(s, model, net["wifi"], net["proxy"][:25], "", ""))
            update_status()

        def get_selected():
            return [tree.item(i)["values"][0] for i in tree.selection()]

        def do_enable_net():
            sels = get_selected()
            for s in sels:
                toggle_wifi(s, True)
                toggle_data(s, True)
            self.log("NET", f"Đã bật mạng cho {len(sels)} máy")
            refresh_list()

        def do_disable_net():
            sels = get_selected()
            for s in sels:
                toggle_wifi(s, False)
                toggle_data(s, False)
            self.log("NET", f"Đã tắt mạng cho {len(sels)} máy")
            refresh_list()

        def do_set_proxy():
            proxy = simpledialog.askstring("Nhập proxy", "Format: host:port hoặc host:port:user:pass")
            if proxy:
                sels = get_selected()
                for s in sels:
                    set_proxy_advanced(s, proxy)
                self.log("NET", f"Đã cài proxy cho {len(sels)} máy")
                refresh_list()

        def do_clear_proxy():
            sels = get_selected()
            for s in sels:
                clear_proxy(s)
            self.log("NET", f"Đã xóa proxy cho {len(sels)} máy")
            refresh_list()

        def do_distribute_proxy():
            """Phân phối proxy từ danh sách cho các máy đã chọn."""
            save_proxy_list()
            proxies = [p.strip() for p in proxy_text.get("1.0", "end").strip().split("\n") if p.strip()]
            if not proxies:
                messagebox.showwarning("Proxy", "Chưa có proxy trong danh sách.")
                return
            sels = get_selected()
            if not sels:
                messagebox.showwarning("Proxy", "Chưa chọn máy.")
                return
            for i, s in enumerate(sels):
                proxy = proxies[i % len(proxies)]
                set_proxy_advanced(s, proxy)
            self.log("NET", f"Đã phân phối {len(proxies)} proxy cho {len(sels)} máy")
            refresh_list()

        def do_test_proxy():
            for item in tree.selection():
                s = tree.item(item)["values"][0]
                result = test_proxy(s)
                vals = list(tree.item(item)["values"])
                vals[5] = result
                tree.item(item, values=vals)

        def do_test_speed():
            sels = get_selected()
            if not sels:
                return
            status_lbl.config(text="Đang test tốc độ...")
            win.update()
            results = test_proxy_speed_batch(sels)
            for item in tree.selection():
                s = tree.item(item)["values"][0]
                speed = results.get(s, "?")
                vals = list(tree.item(item)["values"])
                vals[5] = speed
                tree.item(item, values=vals)
            update_status()

        def do_get_ip():
            for item in tree.selection():
                s = tree.item(item)["values"][0]
                ip = get_device_public_ip(s)
                vals = list(tree.item(item)["values"])
                vals[4] = ip
                tree.item(item, values=vals)

        def do_set_dns():
            dns = simpledialog.askstring("Cài DNS", "DNS1 (DNS2 tùy chọn, cách nhau bằng dấu phẩy)\nVí dụ: 8.8.8.8 hoặc 8.8.8.8,8.8.4.4")
            if dns:
                parts = dns.split(",")
                dns1 = parts[0].strip()
                dns2 = parts[1].strip() if len(parts) > 1 else ""
                sels = get_selected()
                for s in sels:
                    set_dns(s, dns1, dns2)
                self.log("NET", f"Đã cài DNS {dns1} cho {len(sels)} máy")
                messagebox.showinfo("DNS", f"Đã cài DNS cho {len(sels)} máy")

        def do_clear_dns():
            sels = get_selected()
            for s in sels:
                clear_dns(s)
            self.log("NET", f"Đã xóa DNS custom cho {len(sels)} máy")

        def do_connect_wifi():
            sels = get_selected()
            if not sels:
                messagebox.showwarning("WiFi", "Chưa chọn máy.")
                return
            dlg = tk.Toplevel(win)
            dlg.title("Kết nối WiFi")
            dlg.geometry("400x200")
            dlg.transient(win)

            ttk.Label(dlg, text="SSID:").pack(anchor="w", padx=10, pady=(10, 0))
            ssid_frame = ttk.Frame(dlg)
            ssid_frame.pack(fill="x", padx=10, pady=2)
            ssid_var = tk.StringVar()
            ssid_combo = ttk.Combobox(ssid_frame, textvariable=ssid_var, width=30)
            ssid_combo.pack(side="left", padx=(0, 4))

            def scan_and_fill():
                status_lbl.config(text="Đang quét WiFi...")
                dlg.update()
                ssids = scan_wifi(sels[0])
                if ssids:
                    ssid_combo["values"] = ssids
                    ssid_combo.set(ssids[0] if ssids else "")
                    status_lbl.config(text=f"Tìm thấy {len(ssids)} WiFi")
                else:
                    status_lbl.config(text="Không tìm thấy WiFi")

            ttk.Button(ssid_frame, text="Quét", command=scan_and_fill, width=6).pack(side="left")

            ttk.Label(dlg, text="Password (để trống nếu open):").pack(anchor="w", padx=10, pady=(8, 0))
            pass_var = tk.StringVar()
            ttk.Entry(dlg, textvariable=pass_var, width=40, show="*").pack(padx=10, pady=2)

            def do_connect():
                ssid = ssid_var.get().strip()
                password = pass_var.get()
                if not ssid:
                    return
                dlg.destroy()
                status_lbl.config(text=f"Đang kết nối {ssid}...")
                win.update()
                ok = 0
                for s in sels:
                    if connect_wifi(s, ssid, password):
                        ok += 1
                self.log("NET", f"Kết nối WiFi {ssid}: {ok}/{len(sels)} thành công")
                messagebox.showinfo("WiFi", f"Kết nối {ssid}: {ok}/{len(sels)} máy thành công")
                refresh_list()

            ttk.Button(dlg, text="Kết nối", command=do_connect).pack(pady=10)

        def do_check_net():
            """Kiểm tra mạng và đổi màu."""
            for item in tree.get_children():
                s = tree.item(item)["values"][0]
                result = ping_device(s)
                vals = list(tree.item(item)["values"])
                vals[5] = result
                if result == "OK":
                    tree.item(item, values=vals, tags=("online",))
                else:
                    tree.item(item, values=vals, tags=("offline",))
            tree.tag_configure("online", background="#d4edda")
            tree.tag_configure("offline", background="#f8d7da")

        def do_scan_wifi():
            sels = get_selected()
            if not sels:
                messagebox.showwarning("WiFi", "Chọn 1 máy để quét.")
                return
            status_lbl.config(text="Đang quét WiFi...")
            win.update()
            ssids = scan_wifi(sels[0])
            if ssids:
                msg = "WiFi tìm thấy:\n" + "\n".join(ssids[:15])
                messagebox.showinfo("WiFi", msg)
            else:
                messagebox.showinfo("WiFi", "Không tìm thấy WiFi.")
            update_status()

        def do_share_pc():
            """Chia sẻ mạng PC qua USB tethering."""
            sels = get_selected()
            if not sels:
                all_items = tree.get_children()
                if all_items:
                    tree.selection_set(all_items)
                    sels = get_selected()
            if not sels:
                messagebox.showwarning("Mạng", "Không có máy.")
                return
            status_lbl.config(text="Đang cấu hình...")
            win.update()
            ok = 0
            for s in sels:
                if share_internet_usb(s):
                    time.sleep(1)
                    if setup_phone_route(s):
                        ok += 1
            if ok > 0:
                enable_ics_cmd()
                messagebox.showinfo("Mạng PC", 
                    f"Đã cấu hình {ok} máy.\n\n"
                    "Chạy CMD (Admin) và gửi kết quả:\n"
                    "netsh interface show interface")
            else:
                messagebox.showerror("Lỗi", "Không cấu hình được USB tethering.")
            refresh_list()

        def do_open_vpn():
            """Chia sẻ mạng PC sang phone qua gnirehtet."""
            sels = get_selected()
            if not sels:
                # Tự chọn tất cả máy nếu chưa chọn
                all_items = tree.get_children()
                if all_items:
                    tree.selection_set(all_items)
                    sels = get_selected()
                if not sels:
                    messagebox.showwarning("Mạng", "Không có máy nào. Bấm Refresh.")
                    return
            # Debug: tìm gnirehtet
            gni = check_gnirehtet()
            debug_info = f"Thư mục hiện tại: {os.getcwd()}\n"
            debug_info += f"Gnirehtet tìm thấy: {gni}\n"
            # Liệt kê file trong thư mục
            try:
                files = [f for f in os.listdir(".") if "gnirehtet" in f.lower()]
                debug_info += f"File gnirehtet trong thư mục: {files}\n"
            except Exception:
                pass
            self.log("NET", debug_info)
            if not gni:
                # Thử tải
                if messagebox.askyesno("Gnirehtet", f"Không tìm thấy gnirehtet.exe\n\n{debug_info}\n\nTải về tự động?"):
                    status_lbl.config(text="Đang tải...")
                    win.update()
                    path = download_gnirehtet_exe()
                    if path:
                        gni = check_gnirehtet()
                    if not gni:
                        messagebox.showerror("Lỗi", f"Không tải được.\n\n{debug_info}")
                        return
                else:
                    return
            # Khởi động với DNS đã chọn
            dns_name = dns_var.get()
            status_lbl.config(text=f"Đang khởi động với DNS {dns_name}...")
            win.update()
            gtype, gpath = gni
            self.log("NET", f"Khởi động: {gtype} - DNS: {dns_name}")
            try:
                start_gnirehtet_relay(gni, dns_name)
                self.log("NET", "Gnirehtet relay đã khởi động")
                time.sleep(2)
            except Exception as e:
                messagebox.showerror("Lỗi", f"Không khởi động được:\n{e}")
                return
            # Cài APK và mở app
            ok_count = 0
            for s in sels:
                try:
                    install_gnirehtet_apk(s)
                    time.sleep(1)
                    # Dùng lệnh đơn giản hơn
                    subprocess.run(
                        [*adb_prefix(s), "shell", "am", "start", "--user", "0", "-n", "com.genymobile.gnirehtet/.GnirehtetActivity"],
                        timeout=10, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                    )
                    ok_count += 1
                    self.log("NET", f"{s[:8]}: Đã gửi lệnh")
                except Exception as e:
                    self.log("NET", f"{s[:8]}: {e}")
            messagebox.showinfo("Mạng PC", 
                f"Đã khởi động relay.\nĐã gửi lệnh cho {ok_count}/{len(sels)} máy.\n\n"
                "Trên phone:\n"
                "1. Popup VPN sẽ hiện\n"
                "2. Bấm OK/Allow\n"
                "3. Biểu tượng VPN hiện trên thanh trạng thái")
            refresh_list()

        refresh_list()

    def find_unauthorized(self):
        """Tìm và rung các máy unauthorized."""
        unauth = [sr for sr, st in get_all_device_status().items() if st == "unauthorized"]
        if not unauth:
            messagebox.showinfo("Unauthorized", "Không có máy unauthorized.")
            return
        self.log("GUI", f"Tìm thấy {len(unauth)} máy unauthorized")
        for s in unauth:
            identify_device(s)
            self.log(s, "Đã rung để nhận biết")
        messagebox.showinfo("Unauthorized", f"Đã rung {len(unauth)} máy unauthorized.\nKiểm tra điện thoại nào đang rung.")

    def get_device_label(self, serial):
        """Lấy label nhận dạng máy: tên > model > serial."""
        # Ưu tiên tên đã đặt
        nick = self.config_data.get("nicknames", {}).get(serial, "")
        if nick:
            return nick
        
        # Lấy model từ cache
        if hasattr(self, "_device_info_cache"):
            info = self._device_info_cache.get(serial, {})
            model = info.get("model", "")
            if model:
                return f"{model}"
        
        # Fallback: serial ngắn
        return serial[:8]

    def export_device_list(self):
        """Xuất danh sách máy với Hardware Serial và Model."""
        if not self.rows:
            messagebox.showinfo("Xuất", "Không có thiết bị")
            return
        
        path = filedialog.asksaveasfilename(
            title="Xuất danh sách máy",
            defaultextension=".txt",
            initialfile="device_list.txt",
            filetypes=[("Text", "*.txt")]
        )
        if not path:
            return
        
        self.log("GUI", "Đang lấy thông tin...")
        adb = get_shared_adb()
        
        lines = []
        lines.append(f"{'ADB Serial':<20} {'HW Serial':<15} {'Model':<12} {'Tên'}")
        lines.append("-" * 60)
        
        for serial in self.rows.keys():
            nick = self.config_data.get("nicknames", {}).get(serial, "")
            hw_serial = ""
            model = ""
            
            port = DEVICE_PORT_MAP.get(serial, 5037)
            
            try:
                # Hardware serial - thử nhiều lần và nhiều property
                props = ["ril.serialnumber", "ro.boot.serialno", "ro.serialno", "sys.serialnumber", "ro.boot.em.serial"]
                
                for attempt in range(2):  # Thử 2 lần
                    if hw_serial:
                        break
                    for prop in props:
                        try:
                            r = subprocess.run(
                                [adb, "-P", str(port), "-s", serial, "shell", "getprop", prop],
                                timeout=8, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                            )
                            val = (r.stdout or "").strip()
                            if val and len(val) >= 8 and not val.startswith("21") and not val.startswith("22") and not val.startswith("33") and not val.startswith("37"):
                                hw_serial = val
                                break
                        except:
                            pass
                        time.sleep(0.15)
                    
                # Nếu vẫn không có, thử dump tất cả properties
                if not hw_serial:
                    try:
                        r_all = subprocess.run(
                            [adb, "-P", str(port), "-s", serial, "shell", "getprop"],
                            timeout=10, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                        )
                        output = r_all.stdout or ""
                        # Tìm serial trong output
                        import re
                        for line in output.splitlines():
                            if "serial" in line.lower():
                                match = re.search(r'\[([A-Z0-9]{8,15})\]', line)
                                if match:
                                    val = match.group(1)
                                    if not val.startswith("21") and not val.startswith("22") and not val.startswith("33") and not val.startswith("37"):
                                        hw_serial = val
                                        break
                    except:
                        pass
                
                time.sleep(0.2)
                
                # Model
                r2 = subprocess.run(
                    [adb, "-P", str(port), "-s", serial, "shell", "getprop", "ro.product.model"],
                    timeout=5, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                model = (r2.stdout or "").strip()
                
            except Exception as e:
                self.log(serial[:8], f"Lỗi: {str(e)[:15]}")
            
            # Format cố định
            line = f"{serial:<20} {hw_serial:<15} {model:<12} {nick}"
            lines.append(line)
            self.log(serial[:8], f"OK: {hw_serial or '-'}")
            
            time.sleep(0.5)  # Delay để ổn định
            
            time.sleep(0.3)
        
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        
        self.log("GUI", f"Đã xuất {len(self.rows)} máy")
        messagebox.showinfo("Xuất", f"Đã xuất:\n{path}")

    def import_device_names(self):
        """Import tên máy từ file."""
        path = filedialog.askopenfilename(
            title="Import tên máy",
            filetypes=[("Text", "*.txt"), ("All", "*.*")]
        )
        if not path:
            return
        
        count = 0
        if "nicknames" not in self.config_data:
            self.config_data["nicknames"] = {}
        
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 2:
                    serial = parts[0].strip()
                    name = parts[1].strip()
                    if serial and name:
                        self.config_data["nicknames"][serial] = name
                        count += 1
        
        if count > 0:
            save_config(self.config_data)
            self.log("GUI", f"Đã import {count} tên")
            self.refresh()
        else:
            messagebox.showinfo("Import", "Không tìm thấy tên hợp lệ")

    def set_all_nicknames(self):
        """Mở cửa sổ đặt tên cho tất cả thiết bị đang online."""
        devs = list_devices()
        if not devs:
            messagebox.showinfo("Không có máy", "Không tìm thấy thiết bị nào.")
            return

        win = tk.Toplevel(self)
        win.title("Đặt tên cho tất cả thiết bị")
        win.geometry("620x400")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="Đặt tên hiển thị cho từng máy (để trống = dùng tên model):").pack(anchor="w", padx=10, pady=6)

        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True, padx=10, pady=4)

        entries = {}
        nicknames = self.config_data.get("nicknames", {})

        for i, serial in enumerate(devs):
            info = get_device_info(serial)
            model = info.get("label", serial[:12])
            ttk.Label(frame, text=f"{serial}").grid(row=i, column=0, sticky="w", padx=4, pady=3)
            ttk.Label(frame, text=f"({model})", foreground="gray").grid(row=i, column=1, sticky="w", padx=4)
            var = tk.StringVar(value=nicknames.get(serial, ""))
            ent = ttk.Entry(frame, textvariable=var, width=28)
            ent.grid(row=i, column=2, padx=6, pady=3)
            entries[serial] = var

        def save_all():
            if "nicknames" not in self.config_data:
                self.config_data["nicknames"] = {}
            for serial, var in entries.items():
                name = var.get().strip()
                if name:
                    self.config_data["nicknames"][serial] = name
                    self._push_name_to_device(serial, name)
                else:
                    self.config_data["nicknames"].pop(serial, None)
            save_config(self.config_data)
            win.destroy()
            self.refresh()
            messagebox.showinfo("Đã lưu", f"Đã cập nhật tên cho {len(entries)} thiết bị.")

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=10, pady=8)
        ttk.Button(bf, text="Lưu tất cả", command=save_all).pack(side="left", padx=4)
        ttk.Button(bf, text="Hủy", command=win.destroy).pack(side="left", padx=4)

    def _push_name_to_device(self, serial, name):
        """Ghi tên vào máy (Cài đặt > Thông tin điện thoại > Tên thiết bị)."""
        safe = name.replace('"', "").replace("'", "").replace("\\", "")
        threading.Thread(target=lambda: adb_shell_shared(serial, f'settings put global device_name "{safe}"'),
                         daemon=True).start()

    def set_master_device(self):
        """Chọn một thiết bị làm Máy chủ để quản lý các máy khác."""
        devs = list_devices()
        if not devs:
            messagebox.showinfo("Không có máy", "Không tìm thấy thiết bị.")
            return
        nicknames = self.config_data.get("nicknames", {})
        labels = []
        for s in devs:
            nick = nicknames.get(s, "")
            labels.append(f"{nick} ({s})" if nick else s)
        win = tk.Toplevel(self)
        win.title("Đặt Máy chủ")
        win.geometry("440x200")
        win.transient(self)
        win.grab_set()
        ttk.Label(win, text="Chọn máy làm Máy chủ (quản lý các máy còn lại):").pack(anchor="w", padx=10, pady=(12, 4))
        current = self.config_data.get("master_serial", "")
        cur_label = ""
        for lab, s in zip(labels, devs):
            if s == current:
                cur_label = lab
                break
        var = tk.StringVar(value=cur_label or (labels[0] if labels else ""))
        ttk.Combobox(win, textvariable=var, values=labels, width=48, state="readonly").pack(padx=10, fill="x")

        def save():
            lab = var.get()
            serial = lab.split("(")[-1].rstrip(")") if "(" in lab else lab
            self.config_data["master_serial"] = serial
            save_config(self.config_data)
            win.destroy()
            self.refresh()
            messagebox.showinfo("Đã đặt", f"Máy chủ: {lab}")

        def clear():
            self.config_data.pop("master_serial", None)
            save_config(self.config_data)
            win.destroy()
            self.refresh()

        bf2 = ttk.Frame(win)
        bf2.pack(pady=16)
        ttk.Button(bf2, text="Đặt làm Máy chủ", command=save).pack(side="left", padx=6)
        ttk.Button(bf2, text="Bỏ Máy chủ", command=clear).pack(side="left", padx=6)
        ttk.Button(bf2, text="Hủy", command=win.destroy).pack(side="left", padx=6)

    def master_assign_and_start(self):
        """Máy chủ gán script cho máy phụ rồi Start."""
        master = self.config_data.get("master_serial", "")
        slaves = [s for s in self.rows if s != master]
        if not slaves:
            messagebox.showinfo("Không có máy phụ", "Chưa có máy phụ nào.")
            return
        win = tk.Toplevel(self)
        win.title("Máy chủ điều khiển máy phụ")
        win.geometry("480x300")
        win.transient(self)

        ttk.Label(win, text=f"Máy phụ: {len(slaves)} máy").pack(anchor="w", padx=10, pady=(10, 4))

        # Chọn script
        ttk.Label(win, text="Script cho máy phụ:").pack(anchor="w", padx=10, pady=(6, 2))
        script_files = self._list_script_files()
        display_map = {os.path.basename(p): p for p in script_files}
        names = list(display_map.keys())
        script_var = tk.StringVar(value=names[0] if names else "")
        ttk.Combobox(win, textvariable=script_var, values=names, width=40, state="readonly").pack(padx=10, fill="x")

        loop_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(win, text="Loop", variable=loop_var).pack(anchor="w", padx=10, pady=4)

        def do_assign():
            name = script_var.get()
            path = display_map.get(name, "")
            if not path:
                messagebox.showwarning("Chọn script", "Hãy chọn script.", parent=win)
                return
            for s in slaves:
                info = self.rows[s]
                info["file_var"].set(path)
                info["loop_var"].set(loop_var.get())
                info["worker"].start()
            self.log("MASTER", f"Đã gán '{name}' và Start {len(slaves)} máy phụ")
            win.destroy()

        def do_stop():
            for s in slaves:
                self.rows[s]["worker"].stop()
            self.log("MASTER", f"Đã Stop {len(slaves)} máy phụ")
            win.destroy()

        bf = ttk.Frame(win)
        bf.pack(pady=12)
        ttk.Button(bf, text="Gán & Start", command=do_assign).pack(side="left", padx=6)
        ttk.Button(bf, text="Stop tất cả", command=do_stop).pack(side="left", padx=6)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=6)

    def master_start_others(self):
        """Máy chủ Start tất cả máy phụ và đồng bộ trạng thái."""
        master = self.config_data.get("master_serial", "")
        started = 0
        for serial, info in self.rows.items():
            if serial != master:
                info["worker"].start()
                started += 1
        self.log("MASTER", f"Đã Start {started} máy phụ")

    def master_stop_others(self):
        """Máy chủ Stop tất cả máy phụ và đồng bộ trạng thái."""
        master = self.config_data.get("master_serial", "")
        stopped = 0
        for serial, info in self.rows.items():
            if serial != master:
                info["worker"].stop()
                stopped += 1
        self.log("MASTER", f"Đã Stop {stopped} máy phụ")

    def start_minitouch_all(self):
        """Khởi động minitouch trên tất cả device."""
        devs = list_devices()
        ok_count = 0
        for s in devs:
            if start_minitouch(s, self.log):
                ok_count += 1
        messagebox.showinfo("Minitouch", f"Đã khởi động trên {ok_count}/{len(devs)} máy.\n\nCần push binary minitouch vào /data/local/tmp/ trước.")

    def sync_status_all(self):
        """Đồng bộ lại trạng thái hiển thị của tất cả máy."""
        for serial, info in self.rows.items():
            w = info["worker"]
            if w.is_running():
                if info["status_var"].get() not in ("Running", "Stopping..."):
                    info["status_var"].set("Running")
            else:
                if info["status_var"].get() == "Running":
                    info["status_var"].set("Idle")

    def setup_gmail_ui(self):
        """Cấu hình Gmail để nhận thông báo."""
        win = tk.Toplevel(self)
        win.title("Cài đặt Gmail")
        win.geometry("420x260")
        win.transient(self)

        cfg = self.config_data
        user_var = tk.StringVar(value=cfg.get("gmail_user", ""))
        pass_var = tk.StringVar(value=cfg.get("gmail_pass", ""))
        to_var = tk.StringVar(value=cfg.get("gmail_to", ""))

        ttk.Label(win, text="Gmail gửi (your@gmail.com):").pack(anchor="w", padx=10, pady=(10, 2))
        ttk.Entry(win, textvariable=user_var, width=36).pack(anchor="w", padx=10)

        ttk.Label(win, text="App Password (16 ký tự):").pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Entry(win, textvariable=pass_var, width=36, show="*").pack(anchor="w", padx=10)

        ttk.Label(win, text="Gửi đến (email nhận):").pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Entry(win, textvariable=to_var, width=36).pack(anchor="w", padx=10)

        tip = ttk.Label(win, text="Tạo App Password: Google Account → Security → 2-Step → App passwords",
                        foreground="gray", wraplength=380)
        tip.pack(anchor="w", padx=10, pady=6)

        def save():
            self.config_data["gmail_user"] = user_var.get().strip()
            self.config_data["gmail_pass"] = pass_var.get().strip()
            self.config_data["gmail_to"] = to_var.get().strip()
            save_config(self.config_data)
            set_gmail(user_var.get(), pass_var.get(), to_var.get())
            ok = send_gmail("Toolclick test", "Kết nối Gmail thành công!")
            if ok:
                messagebox.showinfo("Gmail", "Đã lưu và gửi mail test thành công!", parent=win)
            else:
                messagebox.showwarning("Gmail", "Đã lưu nhưng gửi test thất bại.\nKiểm tra App Password.", parent=win)
            win.destroy()

        ttk.Button(win, text="Lưu & Test", command=save).pack(pady=8)

    def setup_ntfy_ui(self):
        """Cài đặt ntfy để nhận push về điện thoại."""
        win = tk.Toplevel(self)
        win.title("Cài đặt ntfy")
        win.geometry("440x240")
        win.transient(self)

        topic_var = tk.StringVar(value=self.config_data.get("ntfy_topic", ""))
        token_var = tk.StringVar(value=self.config_data.get("ntfy_token", ""))
        ttk.Label(win, text="Topic (tên kênh riêng):").pack(anchor="w", padx=10, pady=(10, 2))
        ttk.Entry(win, textvariable=topic_var, width=40).pack(anchor="w", padx=10)
        ttk.Label(win, text="Token (nếu topic có bảo vệ):").pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Entry(win, textvariable=token_var, width=40, show="*").pack(anchor="w", padx=10)

        tip = ("Cách dùng:\n"
               "1. Cài app ntfy trên điện thoại\n"
               "2. Mở app → Subscribe → nhập đúng tên topic\n"
               "3. Bấm Lưu & Test")
        ttk.Label(win, text=tip, foreground="gray", wraplength=400, justify="left").pack(anchor="w", padx=10, pady=8)

        def save():
            topic = topic_var.get().strip()
            token = token_var.get().strip()
            self.config_data["ntfy_topic"] = topic
            self.config_data["ntfy_token"] = token
            save_config(self.config_data)
            set_ntfy(topic, token)
            if topic:
                ok = send_ntfy("Toolclick test", "Ket noi ntfy thanh cong!")
                if ok:
                    messagebox.showinfo("ntfy", "Da gui test! Kiem tra app tren dien thoai.", parent=win)
                else:
                    messagebox.showwarning("ntfy", "Gui that bai. Kiem tra topic/token.", parent=win)
            win.destroy()

        ttk.Button(win, text="Lưu & Test", command=save).pack(pady=6)

    def _show_corner_notify(self, serial, text, push=True):
        """Hiện thông báo nhắc ở góc phải dưới. Chỉ 1 lần. Bấm Đóng = xóa hẹn trên máy."""
        nicknames = self.config_data.get("nicknames", {})
        name = nicknames.get(serial, serial[:8])
        if push:
            push_event("alert", serial, name, text)
        pop = tk.Toplevel(self)
        pop.title("Nhắc nhở")
        pop.geometry("320x110")
        pop.attributes("-topmost", True)
        pop.resizable(False, False)
        self.update_idletasks()
        x = self.winfo_x() + self.winfo_width() - 340
        y = self.winfo_y() + self.winfo_height() - 150
        pop.geometry(f"+{x}+{y}")
        tk.Label(pop, text=f"⏰ {name}", font=("Segoe UI", 10, "bold"), fg="#c0392b").pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(pop, text=text[:80], wraplength=290, justify="left").pack(anchor="w", padx=10)

        def on_close():
            # Xóa hẹn giờ trên card máy
            if serial in self.rows and "notify_var" in self.rows[serial]:
                self.rows[serial]["notify_var"].set("")
            pop.destroy()   # hẹn đã báo thì tự xoá; không đụng tới hẹn mới đặt sau đó

        ttk.Button(pop, text="Đóng (xóa hẹn)", command=on_close).pack(pady=4)
        # Không tự tắt — chỉ tắt khi bấm Đóng

    # ---------- Hẹn giờ thông báo cho 1 máy (nút ⏰ trên ô máy) ----------
    @staticmethod
    def _parse_delay(time_str, plain_unit=60):
        """'30' = 30 phút (plain_unit=60) · '30:20' = 30 phút 20 giây · '1:00:00' = 1 giờ."""
        time_str = (time_str or "").strip().lower().replace("p", "").replace("m", "")
        parts = time_str.split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        return int(float(time_str) * plain_unit)

    def schedule_device(self, serial, delay_sec, msg):
        nick = self.config_data.get("nicknames", {}).get(serial, serial)
        schedule_telegram(delay_sec, f"⏰ [{nick}] {msg}", self.log, serial, app_ref=self)
        self.log(serial, f"⏰ Đã hẹn {delay_sec // 60} phút {delay_sec % 60} giây "
                         f"(lúc {time.strftime('%H:%M:%S', time.localtime(time.time() + delay_sec))}): {msg}")
        self._tick_schedules(once=True)

    def measure_speed_ui(self, serial):
        """⏱ Đo tốc độ: bấm/chụp/dò tốn bao lâu → chỉ ra khâu làm chậm. Không bấm gì lên màn hình."""
        nick = self.config_data.get("nicknames", {}).get(serial, serial)
        win = tk.Toplevel(self)
        win.title(f"⏱ Đo tốc độ — {nick}")
        win.geometry("760x460")
        out = tk.Text(win, wrap="word", font=("Consolas", 10))
        out.pack(fill="both", expand=True, padx=6, pady=6)

        def put(t):
            try:
                win.after(0, lambda: (out.insert("end", t + "\n"), out.see("end")))
            except Exception:
                pass

        def work():
            put("Đang đo (không bấm gì lên màn hình, mất ~5 giây)...\n")
            try:
                res = measure_speed(serial, put)
            except Exception as e:
                put(f"Lỗi khi đo: {e}")
                return
            n_run = 0
            for info in list(self.rows.values()):
                try:
                    if info["worker"].is_running():
                        n_run += 1
                except Exception:
                    pass
            put("\n===== KẾT LUẬN =====")
            for ln in speed_verdict(res, n_run):
                put(ln)
        threading.Thread(target=work, daemon=True).start()

    def measure_offset_ui(self, serial):
        """🎯 Đo độ lệch bấm: bấm thử vài điểm, đọc lại toạ độ Android nhận được → chỉ ra lệch ở đâu."""
        nick = self.config_data.get("nicknames", {}).get(serial, serial)
        if not messagebox.askyesno("🎯 Đo độ lệch bấm",
                                   f"Máy {nick} sẽ bị BẤM THỬ 6 lần (giữa màn hình và 2 góc chéo).\n\n"
                                   "Hãy để máy ở màn hình an toàn (màn hình chính / chỗ bấm không sao) "
                                   "và DỪNG script của máy này trước.\n\nĐo luôn?"):
            return
        win = tk.Toplevel(self)
        win.title(f"🎯 Đo độ lệch bấm — {nick}")
        win.geometry("760x520")
        out = tk.Text(win, wrap="word", font=("Consolas", 10))
        out.pack(fill="both", expand=True, padx=6, pady=6)
        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=6, pady=4)
        shot_dir = os.path.join(os.path.expanduser("~"), "toolclick_do_lech")

        def put(t):
            try:
                win.after(0, lambda: (out.insert("end", t + "\n"), out.see("end")))
            except Exception:
                pass

        def done(res):
            script_res = None
            info = self.rows.get(serial) or {}
            try:
                fp = info["worker"].file_var.get().strip()
                if fp and os.path.isfile(fp):
                    with open(fp, encoding="utf-8") as f:
                        script_res = script_res_from_lines(f.readlines()[:15])
                    put(f"\nScript đang chọn: {os.path.basename(fp)}")
            except Exception:
                pass
            put("\n===== KẾT LUẬN =====")
            for ln in offset_verdict(res, script_res):
                put(ln)
            if res["shots"]:
                put(f"\nẢnh chụp lúc bấm (vòng đỏ = chỗ định bấm, dấu thập = chỗ máy nhận): {shot_dir}")

                def show():
                    for wname, (x, y), fp in res["shots"]:
                        try:
                            from PIL import Image as _I, ImageDraw as _D, ImageTk as _T
                            im = _I.open(fp).convert("RGB")
                            sx = im.width / float(res["size"][0] or im.width)
                            d = _D.Draw(im)
                            r = max(12, im.width // 40)
                            cx, cy = x * sx, y * sx
                            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 0, 0), width=4)
                            im.thumbnail((420, 860))
                            tw = tk.Toplevel(win)
                            tw.title(f"{wname} — bấm ({x},{y})")
                            ph = _T.PhotoImage(im)
                            lb = tk.Label(tw, image=ph)
                            lb.image = ph
                            lb.pack()
                        except Exception:
                            try:
                                os.startfile(shot_dir)
                            except Exception:
                                pass
                            return
                win.after(0, lambda: ttk.Button(bot, text="🖼 Xem ảnh", command=show).pack(side="left", padx=4))
            if res.get("scrcpy"):
                def off():
                    self.scrcpy_var.set(False)
                    self._apply_perf()
                    put("→ Đã tắt 🚀scrcpy. Đo lại để kiểm tra.")
                win.after(0, lambda: ttk.Button(bot, text="Tắt 🚀scrcpy", command=off).pack(side="left", padx=4))

        def work():
            try:
                res = measure_tap_offset(serial, put, shot_dir)
                done(res)
            except Exception as e:
                put(f"Lỗi khi đo: {e}")
        put("Đang đo... (bật 'Vị trí con trỏ' trên máy tạm thời)")
        threading.Thread(target=work, daemon=True).start()

    def run_from_line_ui(self, serial):
        """Chọn lệnh số N trong script của máy → chạy từ đó (đang chạy thì nhảy tới)."""
        info = self.rows.get(serial) if hasattr(self, "rows") else None
        if not info or "worker" not in info:
            return
        worker = info["worker"]
        path = worker.file_var.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showwarning("Chạy từ dòng", "Máy này chưa chọn file script.")
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                cmds = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        except Exception as e:
            messagebox.showerror("Chạy từ dòng", str(e))
            return
        win = tk.Toplevel(self)
        win.title(f"Chạy từ dòng — {get_nickname(serial) if 'get_nickname' in globals() else serial}")
        win.geometry("620x520")
        ttk.Label(win, text=f"{os.path.basename(path)} — {len(cmds)} lệnh (số giống danh sách lệnh của Coord). "
                            "Chọn 1 dòng rồi bấm ▶, hoặc nhấp đúp.", wraplength=600).pack(anchor="w", padx=8, pady=4)
        fr = ttk.Frame(win)
        fr.pack(fill="both", expand=True, padx=8)
        lb = tk.Listbox(fr, font=("Consolas", 10), activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(fr, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for i, c in enumerate(cmds, 1):
            lb.insert("end", f"{i:3d}. {c}")
        ListHoverTip(lb)   # rê chuột vào lệnh → chú thích lệnh đó
        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=8, pady=6)
        ttk.Label(bot, text="Lệnh số:").pack(side="left")
        num = tk.StringVar(value=str(max(1, worker.cur_line or worker.resume_line or 1)))
        ent = ttk.Entry(bot, textvariable=num, width=6)
        ent.pack(side="left", padx=4)
        state = tk.StringVar()
        ttk.Label(win, textvariable=state, foreground="#c0392b", wraplength=600).pack(side="bottom", anchor="w", padx=8)

        def pick(e=None):
            sel = lb.curselection()
            if sel:
                num.set(str(sel[0] + 1))

        def go(e=None):
            pick() if e is not None else None
            try:
                n = int(num.get())
            except ValueError:
                messagebox.showwarning("Chạy từ dòng", "Nhập số lệnh (1, 2, 3...)", parent=win)
                return
            if not 1 <= n <= len(cmds):
                messagebox.showwarning("Chạy từ dòng", f"Chỉ có {len(cmds)} lệnh.", parent=win)
                return
            worker.start_from(n)

        lb.bind("<<ListboxSelect>>", pick)
        lb.bind("<Double-Button-1>", go)
        ent.bind("<Return>", go)
        ttk.Button(bot, text="▶ Chạy từ lệnh này", command=go).pack(side="left", padx=4)
        ttk.Button(bot, text="■ Stop", command=worker.stop).pack(side="left", padx=4)

        def tick():                                    # tô dòng đang chạy
            if not win.winfo_exists():
                return
            n = worker.cur_line if worker.is_running() else 0
            r = 0 if n else (worker.resume_line or 0)
            state.set(f"Đang chạy lệnh {n}" if n else
                      f"⏸ Lần trước ({(worker.resume_info or {}).get('t', '?')}) ở lệnh {r} (tô vàng) — bấm ▶ để chạy tiếp"
                      if r else
                      ("Không chạy — " + worker.end_reason)[:90] if worker.end_reason else "Không chạy")
            for i in range(lb.size()):
                want = "#c8f7c5" if i + 1 == n else ("#fff3b0" if i + 1 == r else "")
                if lb.itemcget(i, "background") != want:
                    lb.itemconfig(i, background=want)
            win.after(500, tick)
        tick()
        if worker.cur_line or worker.resume_line:
            k = max(0, (worker.cur_line or worker.resume_line) - 1)
            lb.see(k)
            lb.selection_set(k)

    def schedule_device_ui(self, serial):
        nick = self.config_data.get("nicknames", {}).get(serial, serial)
        win = tk.Toplevel(self)
        win.title(f"⏰ Hẹn giờ — {nick}")
        win.geometry("420x240")
        win.transient(self)
        win.attributes("-topmost", True)
        cur = get_reminder_for(serial)
        if cur:
            left = max(0, int(cur["fire_at"] - time.time()))
            ttk.Label(win, text=f"Đang hẹn: còn {left // 60} phút {left % 60} giây — {cur['msg'][:50]}",
                      foreground="#c0392b").pack(anchor="w", padx=10, pady=(8, 0))
        ttk.Label(win, text="Sau bao lâu? (30 = 30 phút · 30:20 = 30 phút 20 giây · 1:30:00 = 1 giờ 30 phút)").pack(anchor="w", padx=10, pady=(10, 2))
        time_var = tk.StringVar(value=self.config_data.get("last_alarm_time", "30"))
        ent = ttk.Entry(win, textvariable=time_var, width=12)
        ent.pack(anchor="w", padx=10)
        ttk.Label(win, text="Nội dung thông báo:").pack(anchor="w", padx=10, pady=(10, 2))
        msg_var = tk.StringVar(value=self.config_data.get("last_alarm_msg", "Cần thao tác tiếp"))
        ttk.Entry(win, textvariable=msg_var, width=50).pack(padx=10, fill="x")
        ttk.Label(win, text="Tới giờ: hiện cửa sổ nhắc + gửi về Remote (Telegram/ntfy/Gmail nếu đã cài). Hẹn được lưu, tắt toolclick vẫn còn.",
                  foreground="#555").pack(anchor="w", padx=10, pady=(6, 0))

        def ok(*_):
            try:
                delay = self._parse_delay(time_var.get())
            except Exception:
                delay = 0
            if delay <= 0:
                messagebox.showwarning("Lỗi", "Thời gian không hợp lệ.", parent=win)
                return
            msg = msg_var.get().strip() or "Cần thao tác tiếp"
            self.config_data["last_alarm_time"] = time_var.get().strip()
            self.config_data["last_alarm_msg"] = msg
            try:
                save_config(self.config_data)
            except Exception:
                pass
            self.schedule_device(serial, delay, msg)
            win.destroy()

        def cancel():
            if cancel_schedule(serial):
                self.log(serial, "⏰ Đã hủy hẹn giờ")
            if serial in self.rows and "notify_var" in self.rows[serial]:
                self.rows[serial]["notify_var"].set("")
            win.destroy()

        bf = ttk.Frame(win)
        bf.pack(pady=12)
        ttk.Button(bf, text="⏰ Hẹn giờ", command=ok).pack(side="left", padx=4)
        ttk.Button(bf, text="Hủy hẹn máy này", command=cancel).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=4)
        ent.focus_set()
        ent.select_range(0, "end")
        win.bind("<Return>", ok)

    def _on_schedule_fire(self, serial, text):
        """Tới giờ hẹn (chạy ở luồng chính): xoá dòng hẹn, cửa sổ nhắc + gửi Remote, beep/toast, log."""
        if serial in self.rows and "notify_var" in self.rows[serial]:
            self.rows[serial]["notify_var"].set("")
        self.log(serial, f"⏰ TỚI GIỜ: {text}")
        if getattr(self, "local_notify_var", None) is None or self.local_notify_var.get():
            local_notify("Toolclick ⏰", text)
        # Remote đã nhận sự kiện 'reminder' (kèm id hẹn) từ bộ hẹn giờ -> không gửi thêm để khỏi báo trùng
        self._show_corner_notify(serial, text, push=False)
        self._tick_schedules(once=True)

    def _tick_schedules(self, once=False):
        """Ghi giờ còn lại lên ô từng máy có hẹn."""
        try:
            now = time.time()
            pending = {}
            for sch in list_reminders():
                if sch["serial"] and sch["serial"] not in pending:
                    pending[sch["serial"]] = sch
            for s, info in self.rows.items():
                var = info.get("notify_var")
                if var is None:
                    continue
                sch = pending.get(s)
                if sch:
                    left = max(0, int(sch["fire_at"] - now))
                    lt = time.localtime(sch["fire_at"])
                    when = time.strftime("%H:%M" if left < 86400 else "%d/%m %H:%M", lt)
                    txt = f"⏰ còn {left // 3600}:{left % 3600 // 60:02d}:{left % 60:02d} (lúc {when})" if left >= 3600 \
                        else f"⏰ còn {left // 60}:{left % 60:02d} (lúc {when})"
                    if var.get() != txt:
                        var.set(txt)
                elif var.get().startswith("⏰"):
                    var.set("")   # hẹn đã báo / đã huỷ
        except Exception:
            pass
        if not once:
            self.after(5000, self._tick_schedules)

    def schedule_telegram_ui(self):
        """Hẹn giờ gửi thông báo Telegram cho một máy."""
        devs = list_devices()
        if not devs:
            messagebox.showinfo("Không có máy", "Không tìm thấy thiết bị.")
            return
        win = tk.Toplevel(self)
        win.title("Hẹn giờ gửi Telegram")
        win.geometry("480x260")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="Chọn máy:").pack(anchor="w", padx=10, pady=(10, 2))
        nicknames = self.config_data.get("nicknames", {})
        labels = []
        for s in devs:
            nick = nicknames.get(s, "")
            labels.append(f"{nick} ({s})" if nick else s)
        dev_var = tk.StringVar(value=labels[0] if labels else "")
        ttk.Combobox(win, textvariable=dev_var, values=labels, width=50, state="readonly").pack(padx=10, fill="x")

        ttk.Label(win, text="Sau bao lâu (ví dụ 30:20 hoặc 1820 giây):").pack(anchor="w", padx=10, pady=(10, 2))
        time_var = tk.StringVar(value="30:20")
        ttk.Entry(win, textvariable=time_var, width=20).pack(anchor="w", padx=10)

        ttk.Label(win, text="Nội dung thông báo:").pack(anchor="w", padx=10, pady=(10, 2))
        msg_var = tk.StringVar(value="Máy chủ cần thao tác tiếp theo")
        ttk.Entry(win, textvariable=msg_var, width=50).pack(padx=10, fill="x")

        def do_schedule():
            label = dev_var.get()
            # Lấy serial từ label
            serial = label.split("(")[-1].rstrip(")") if "(" in label else label
            time_str = time_var.get().strip()
            msg = msg_var.get().strip() or "Cần thao tác tiếp theo"
            delay_sec = 0
            try:
                if ":" in time_str:
                    parts = time_str.split(":")
                    if len(parts) == 2:
                        delay_sec = int(parts[0]) * 60 + int(parts[1])
                    elif len(parts) == 3:
                        delay_sec = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
                else:
                    delay_sec = int(float(time_str))
            except Exception:
                messagebox.showwarning("Lỗi", "Thời gian không hợp lệ.", parent=win)
                return
            if delay_sec <= 0:
                messagebox.showwarning("Lỗi", "Thời gian phải > 0.", parent=win)
                return
            nick = nicknames.get(serial, serial)
            # Hiện thông báo hẹn giờ trên dòng device
            if serial in self.rows and "notify_var" in self.rows[serial]:
                fire_at = time.strftime("%H:%M:%S", time.localtime(time.time() + delay_sec))
                self.rows[serial]["notify_var"].set(f"⏰ Hẹn {time_str} → gửi lúc {fire_at}: {msg[:40]}")
            schedule_telegram(delay_sec, f"⏰ [{nick}] {msg}", self.log, serial, app_ref=self)
            self.log(serial, f"Đã hẹn Telegram sau {delay_sec}s: {msg}")
            win.destroy()
            messagebox.showinfo("Đã hẹn", f"Sẽ gửi sau {delay_sec} giây ({time_str})\nĐến: {nick}\n\nĐã lưu: tắt toolclick rồi mở lại vẫn còn hẹn.\nApp Remote trên điện thoại cũng báo đúng giờ.")

        bf = ttk.Frame(win)
        bf.pack(pady=12)
        ttk.Button(bf, text="Hẹn giờ", command=do_schedule).pack(side="left", padx=4)
        ttk.Button(bf, text="Hủy hẹn máy này", command=lambda: self._cancel_selected_schedule(dev_var, win)).pack(side="left", padx=4)

    def _cancel_selected_schedule(self, dev_var, win):
        label = dev_var.get()
        serial = label.split("(")[-1].rstrip(")") if "(" in label else label
        if cancel_schedule(serial):
            if serial in self.rows and "notify_var" in self.rows[serial]:
                self.rows[serial]["notify_var"].set("")
            self.log(serial, "Đã hủy hẹn giờ")
            messagebox.showinfo("Đã hủy", f"Đã hủy hẹn giờ của máy này.", parent=win)
        else:
            messagebox.showinfo("Không có", "Máy này không có hẹn giờ.", parent=win)

    def pick_file_and_update(self, var, display_var):
        path = filedialog.askopenfilename(title="Chọn file .txt", filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if path:
            var.set(path)
            display_var.set(os.path.basename(path))
            # Tự cập nhật thư mục script nếu chưa có
            if not self.scripts_dir_var.get().strip():
                self.scripts_dir_var.set(os.path.dirname(path))
                self.config_data["scripts_dir"] = os.path.dirname(path)
                save_config(self.config_data)
                share_scripts_dir(os.path.dirname(path))
            self.save_device_configs()
            self.refresh()

    def pick_file(self, var):
        path = filedialog.askopenfilename(title="Chọn file .txt", filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if path:
            var.set(path)
            self.save_device_configs()

    def open_style_settings(self):
        """Tùy chỉnh màu và viền các ô."""
        win = tk.Toplevel(self)
        win.title("Tùy chỉnh ô")
        win.geometry("360x280")
        win.transient(self)

        style = self.config_data.get("card_style", {})
        border_var = tk.IntVar(value=style.get("border", 2))
        bg_var = tk.StringVar(value=style.get("bg", "#ffffff"))
        header_bold_var = tk.BooleanVar(value=style.get("header_bold", True))

        ttk.Label(win, text="Độ dày viền:").pack(anchor="w", padx=10, pady=(10, 2))
        ttk.Scale(win, from_=0, to=6, variable=border_var, orient="horizontal").pack(fill="x", padx=10)

        ttk.Label(win, text="Màu nền ô (hex):").pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Entry(win, textvariable=bg_var, width=12).pack(anchor="w", padx=10)

        ttk.Checkbutton(win, text="Header chữ đậm", variable=header_bold_var).pack(anchor="w", padx=10, pady=8)

        # Màu mẫu
        ttk.Label(win, text="Màu header (xoay vòng):").pack(anchor="w", padx=10, pady=(4, 2))
        color_fr = ttk.Frame(win)
        color_fr.pack(anchor="w", padx=10)
        colors = self.config_data.get("card_colors", ["#1abc9c", "#3498db", "#e74c3c", "#9b59b6", "#f39c12", "#2ecc71"])
        for c in colors[:6]:
            tk.Label(color_fr, text="  ", bg=c, width=3).pack(side="left", padx=2)

        def save():
            self.config_data["card_style"] = {
                "border": border_var.get(),
                "bg": bg_var.get().strip() or "#ffffff",
                "header_bold": header_bold_var.get(),
            }
            save_config(self.config_data)
            win.destroy()
            self.refresh()

        ttk.Button(win, text="Lưu & Áp dụng", command=save).pack(pady=12)

    def set_base_res_ui(self):
        """Đặt độ phân giải gốc (khi ghi script)."""
        win = tk.Toplevel(self)
        win.title("Độ phân giải gốc")
        win.geometry("360x180")
        win.transient(self)

        cfg = self.config_data
        w_var = tk.StringVar(value=str(cfg.get("base_w", 1080)))
        h_var = tk.StringVar(value=str(cfg.get("base_h", 1920)))

        ttk.Label(win, text="Độ phân giải máy khi ghi script:").pack(anchor="w", padx=10, pady=(10, 4))
        fr = ttk.Frame(win)
        fr.pack(anchor="w", padx=10)
        ttk.Label(fr, text="Rộng:").pack(side="left")
        ttk.Entry(fr, textvariable=w_var, width=6).pack(side="left", padx=4)
        ttk.Label(fr, text="Cao:").pack(side="left")
        ttk.Entry(fr, textvariable=h_var, width=6).pack(side="left", padx=4)

        ttk.Label(win, text="Chế độ scale:").pack(anchor="w", padx=10, pady=(8, 2))
        mode_var = tk.StringVar(value=cfg.get("scale_mode", "fit"))
        mode_fr = ttk.Frame(win)
        mode_fr.pack(anchor="w", padx=10)
        ttk.Radiobutton(mode_fr, text="Fit (căn giữa)", variable=mode_var, value="fit").pack(side="left")
        ttk.Radiobutton(mode_fr, text="Fill (phủ kín)", variable=mode_var, value="fill").pack(side="left")
        ttk.Radiobutton(mode_fr, text="Stretch", variable=mode_var, value="stretch").pack(side="left")

        tip = "Ví dụ: ghi script trên máy 1080x1920,\nchạy trên máy 720x1280 → tọa độ tự scale."
        ttk.Label(win, text=tip, foreground="gray").pack(anchor="w", padx=10, pady=8)

        def save():
            try:
                w, h = int(w_var.get()), int(h_var.get())
                self.config_data["base_w"] = w
                self.config_data["base_h"] = h
                self.config_data["scale_mode"] = mode_var.get()
                save_config(self.config_data)
                set_base_resolution(w, h)
                set_scale_mode(mode_var.get())
                messagebox.showinfo("Đã lưu", f"Độ phân giải: {w}x{h}\nChế độ: {mode_var.get()}", parent=win)
                win.destroy()
            except Exception:
                messagebox.showwarning("Lỗi", "Nhập số hợp lệ.", parent=win)

        ttk.Button(win, text="Lưu", command=save).pack(pady=6)

    def restart_adb_and_refresh(self):
        """Không restart ADB. Chỉ refresh."""
        self.log("ADB", "Bỏ qua restart. Chỉ refresh.")
        self.refresh()

    def _save_touch_area(self):
        """Lưu diện tích tiếp xúc."""
        try:
            area = int(self.touch_area_var.get() or 8)
            area = max(1, min(30, area))
            self.config_data["touch_area"] = area
            save_config(self.config_data)
            set_touch_area(area)
            self.log("GUI", f"Touch area: {area}px")
        except Exception:
            pass

    def _save_idle_config(self):
        """Lưu cài đặt idle."""
        try:
            self.config_data["idle_timeout"] = int(self.idle_timeout_var.get() or 0)
        except Exception:
            self.config_data["idle_timeout"] = 0
        self.config_data["idle_stop"] = self.idle_stop_var.get()
        save_config(self.config_data)

    def _save_auto_scan(self):
        self.config_data["auto_scan"] = self.auto_scan_var.get()
        try:
            self.config_data["scan_interval"] = int(self.scan_interval_var.get())
        except Exception:
            pass
        save_config(self.config_data)

    def _auto_scan_loop(self):
        """Tự động quét máy định kỳ."""
        last_devs = set()
        while not self._scan_stop.is_set():
            try:
                if self.auto_scan_var.get():
                    try:
                        interval = max(5, int(self.scan_interval_var.get()))
                    except Exception:
                        interval = 10
                    current = set(list_devices())
                    if current != last_devs:
                        last_devs = current
                        self.after(0, self.refresh)
                        self.after(0, lambda: self.log("SCAN", f"Phát hiện thay đổi: {len(current)} máy"))
                    self._scan_stop.wait(interval)
                else:
                    self._scan_stop.wait(2)
            except Exception:
                self._scan_stop.wait(5)

    def show_device_detail(self, serial):
        """Hiện popup thông tin chi tiết máy, có thể sửa ghi chú."""
        if serial not in self.rows:
            return
        info = self.rows[serial]
        cfg = self.config_data.get("devices", {}).get(serial, {})
        nick = self.config_data.get("nicknames", {}).get(serial, "")

        win = tk.Toplevel(self)
        win.title(f"Chi tiết: {nick or serial[:12]}")
        win.geometry("420x520")
        win.transient(self)

        # Thông tin cố định
        info_fr = ttk.LabelFrame(win, text="Thông tin")
        info_fr.pack(fill="x", padx=8, pady=4)
        ttk.Label(info_fr, text=f"Serial: {serial}").pack(anchor="w", padx=6, pady=1)
        ttk.Label(info_fr, text=f"Tên: {nick or '(chưa đặt)'}").pack(anchor="w", padx=6, pady=1)
        ttk.Label(info_fr, text=f"Trạng thái: {info['status_var'].get()}").pack(anchor="w", padx=6, pady=1)

        # Điều khiển
        ctrl_fr = ttk.LabelFrame(win, text="Điều khiển")
        ctrl_fr.pack(fill="x", padx=8, pady=4)

        # Script
        r1 = ttk.Frame(ctrl_fr)
        r1.pack(fill="x", padx=6, pady=2)
        ttk.Label(r1, text="Script:", width=8).pack(side="left")
        script_files = self._list_script_files()
        script_names = [os.path.basename(p) for p in script_files]
        script_map = {os.path.basename(p): p for p in script_files}
        cur_script = os.path.basename(info["file_var"].get()) if info["file_var"].get() else ""
        script_var = tk.StringVar(value=cur_script)
        script_combo = ttk.Combobox(r1, textvariable=script_var, values=script_names, width=28, state="readonly")
        script_combo.pack(side="left", padx=4)
        def on_script(e):
            name = script_var.get()
            if name in script_map:
                info["file_var"].set(script_map[name])
                self.save_device_configs()
        script_combo.bind("<<ComboboxSelected>>", on_script)

        # Loop + Delay
        r2 = ttk.Frame(ctrl_fr)
        r2.pack(fill="x", padx=6, pady=2)
        loop_var = info.get("loop_var")
        if loop_var:
            ttk.Checkbutton(r2, text="Loop", variable=loop_var).pack(side="left")
        ttk.Label(r2, text="Delay:").pack(side="left", padx=(10, 2))
        delay_var = info.get("delay_var")
        if delay_var:
            ttk.Entry(r2, textvariable=delay_var, width=6).pack(side="left")

        # Nút Start/Stop
        r3 = ttk.Frame(ctrl_fr)
        r3.pack(fill="x", padx=6, pady=4)
        tk.Button(r3, text="▶ Start", bg="#27ae60", fg="white", relief="flat", padx=8, command=lambda: info["worker"].start()).pack(side="left", padx=2)
        tk.Button(r3, text="■ Stop", bg="#e74c3c", fg="white", relief="flat", padx=8, command=lambda: info["worker"].stop()).pack(side="left", padx=2)
        ttk.Button(r3, text="Hàng đợi", command=lambda: self.show_script_queue(serial)).pack(side="left", padx=2)
        ttk.Button(r3, text="🔔 Rung", command=lambda: identify_device(serial)).pack(side="left", padx=2)
        ttk.Button(r3, text="⏰ Hẹn giờ", command=lambda: self.schedule_device_ui(serial)).pack(side="left", padx=2)
        ttk.Button(r3, text="⏭ Chạy từ dòng...", command=lambda: self.run_from_line_ui(serial)).pack(side="left", padx=2)
        ttk.Button(r3, text="🎯 Đo độ lệch bấm", command=lambda: self.measure_offset_ui(serial)).pack(side="left", padx=2)
        ttk.Button(r3, text="⏱ Đo tốc độ", command=lambda: self.measure_speed_ui(serial)).pack(side="left", padx=2)

        # Ghi chú
        edit_fr = ttk.LabelFrame(win, text="Ghi chú")
        edit_fr.pack(fill="x", padx=8, pady=4)

        server_var = tk.StringVar(value=cfg.get("server", ""))
        level_var = tk.StringVar(value=cfg.get("level", ""))
        gmail_var = tk.StringVar(value=cfg.get("gmail", ""))
        note_var = tk.StringVar(value=cfg.get("note", ""))

        rr1 = ttk.Frame(edit_fr)
        rr1.pack(fill="x", padx=6, pady=2)
        ttk.Label(rr1, text="Server:", width=8).pack(side="left")
        ttk.Entry(rr1, textvariable=server_var, width=14).pack(side="left", padx=2)
        ttk.Label(rr1, text="Cấp:").pack(side="left", padx=(6, 2))
        ttk.Entry(rr1, textvariable=level_var, width=6).pack(side="left")

        rr2 = ttk.Frame(edit_fr)
        rr2.pack(fill="x", padx=6, pady=2)
        ttk.Label(rr2, text="Gmail:", width=8).pack(side="left")
        ttk.Entry(rr2, textvariable=gmail_var, width=28).pack(side="left", padx=2)

        rr3 = ttk.Frame(edit_fr)
        rr3.pack(fill="x", padx=6, pady=2)
        ttk.Label(rr3, text="Note:", width=8).pack(side="left")
        ttk.Entry(rr3, textvariable=note_var, width=28).pack(side="left", padx=2)

        def do_save():
            if "devices" not in self.config_data:
                self.config_data["devices"] = {}
            if serial not in self.config_data["devices"]:
                self.config_data["devices"][serial] = {}
            self.config_data["devices"][serial]["server"] = server_var.get().strip()
            self.config_data["devices"][serial]["level"] = level_var.get().strip()
            self.config_data["devices"][serial]["gmail"] = gmail_var.get().strip()
            self.config_data["devices"][serial]["note"] = note_var.get().strip()
            if delay_var:
                self.config_data["devices"][serial]["delay"] = delay_var.get()
            if loop_var:
                self.config_data["devices"][serial]["loop"] = loop_var.get()
            save_config(self.config_data)
            self.log(serial, "Đã lưu")
            messagebox.showinfo("Đã lưu", "Đã lưu thông tin.", parent=win)

        bf = ttk.Frame(win)
        bf.pack(pady=8)
        ttk.Button(bf, text="💾 Lưu", command=do_save).pack(side="left", padx=4)
        ttk.Button(bf, text="Đặt tên", command=lambda: self.set_nickname(serial)).pack(side="left", padx=4)
        ttk.Button(bf, text="Info", command=lambda s=serial: self.edit_account_info(s)).pack(side="left", padx=4)
        ttk.Button(bf, text="Load", command=lambda s=serial: self.load_gmails_from_device(s)).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=4)

    def show_script_queue(self, serial):
        """Hiện cửa sổ hàng đợi script cho máy."""
        if serial not in self.rows:
            return
        info = self.rows[serial]
        nick = self.config_data.get("nicknames", {}).get(serial, serial[:8])

        win = tk.Toplevel(self)
        win.title(f"Hàng đợi script: {nick}")
        win.geometry("500x450")
        win.transient(self)

        ttk.Label(win, text="Chạy lần lượt các script (kéo để sắp xếp):").pack(anchor="w", padx=10, pady=(10, 4))

        # Listbox hàng đợi
        queue_frame = ttk.Frame(win)
        queue_frame.pack(fill="both", expand=True, padx=10, pady=4)
        queue_list = tk.Listbox(queue_frame, height=10, font=("Consolas", 9))
        queue_list.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(queue_frame, orient="vertical", command=queue_list.yview)
        sb.pack(side="right", fill="y")
        queue_list.config(yscrollcommand=sb.set)

        # Load hàng đợi đã lưu
        cfg = self.config_data.get("devices", {}).get(serial, {})
        saved_queue = cfg.get("script_queue", [])
        for p in saved_queue:
            queue_list.insert("end", os.path.basename(p) if os.path.exists(p) else p)

        # Danh sách script files
        script_files = self._list_script_files()
        display_map = {os.path.basename(p): p for p in script_files}
        
        # Thêm các lệnh đặc biệt
        special_cmds = [
            "DELAY 1000",
            "DELAY 2000",
            "DELAY 5000",
            "DELAY_R 500 2000",
            "DELAY_R 1000 5000",
            "FIND_IMG template.png",
            "TAP 540 960",
            "SWIPE 540 1500 540 500",
            "WAIT_IMG template.png 10000",
        ]

        def add_script():
            sel = script_combo.get()
            if sel:
                queue_list.insert("end", sel)

        def remove_script():
            sel = queue_list.curselection()
            if sel:
                queue_list.delete(sel[0])

        def move_up():
            sel = queue_list.curselection()
            if sel and sel[0] > 0:
                i = sel[0]
                txt = queue_list.get(i)
                queue_list.delete(i)
                queue_list.insert(i - 1, txt)
                queue_list.selection_set(i - 1)

        def move_down():
            sel = queue_list.curselection()
            if sel and sel[0] < queue_list.size() - 1:
                i = sel[0]
                txt = queue_list.get(i)
                queue_list.delete(i)
                queue_list.insert(i + 1, txt)
                queue_list.selection_set(i + 1)

        def add_special(cmd):
            queue_list.insert("end", cmd)

        def edit_selected():
            sel = queue_list.curselection()
            if not sel:
                return
            i = sel[0]
            current = queue_list.get(i)
            new_val = simpledialog.askstring("Sửa", "Nhập giá trị mới:", initialvalue=current)
            if new_val:
                queue_list.delete(i)
                queue_list.insert(i, new_val)
                queue_list.selection_set(i)

        def save_and_run():
            queue = []
            for i in range(queue_list.size()):
                name = queue_list.get(i)
                if name in display_map:
                    queue.append(display_map[name])
                else:
                    queue.append(name)
            # Lưu
            if "devices" not in self.config_data:
                self.config_data["devices"] = {}
            if serial not in self.config_data["devices"]:
                self.config_data["devices"][serial] = {}
            self.config_data["devices"][serial]["script_queue"] = queue
            save_config(self.config_data)
            # Chạy
            if queue:
                self.log(serial, f"Bắt đầu hàng đợi: {len(queue)} lệnh")
                threading.Thread(target=self._run_queue, args=(serial, queue), daemon=True).start()
            win.destroy()

        # Controls - Script files
        ctrl = ttk.Frame(win)
        ctrl.pack(fill="x", padx=10, pady=4)
        all_items = list(display_map.keys()) + special_cmds
        script_combo = ttk.Combobox(ctrl, values=all_items, width=30)
        script_combo.pack(side="left", padx=2)
        ttk.Button(ctrl, text="+", width=3, command=add_script).pack(side="left", padx=2)
        ttk.Button(ctrl, text="-", width=3, command=remove_script).pack(side="left", padx=2)
        ttk.Button(ctrl, text="↑", width=3, command=move_up).pack(side="left", padx=2)
        ttk.Button(ctrl, text="↓", width=3, command=move_down).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Sửa", width=5, command=edit_selected).pack(side="left", padx=2)

        # Quick add buttons
        quick = ttk.Frame(win)
        quick.pack(fill="x", padx=10, pady=2)
        ttk.Label(quick, text="Thêm nhanh:").pack(side="left")
        ttk.Button(quick, text="Delay", width=6, command=lambda: add_special("DELAY 1000")).pack(side="left", padx=2)
        ttk.Button(quick, text="Delay R", width=7, command=lambda: add_special("DELAY_R 500 2000")).pack(side="left", padx=2)
        ttk.Button(quick, text="Tìm ảnh", width=8, command=lambda: add_special("FIND_IMG ")).pack(side="left", padx=2)
        ttk.Button(quick, text="Tap", width=5, command=lambda: add_special("TAP ")).pack(side="left", padx=2)
        ttk.Button(quick, text="Vuốt", width=5, command=lambda: add_special("SWIPE ")).pack(side="left", padx=2)

        bf = ttk.Frame(win)
        bf.pack(pady=8)
        ttk.Button(bf, text="Lưu & Chạy", command=save_and_run).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=4)

        # Double-click to edit
        queue_list.bind("<Double-1>", lambda e: edit_selected())

    def _run_queue(self, serial, queue):
        """Chạy hàng đợi script."""
        _STOP_ALL.clear()
        for item in queue:
            if should_stop() or serial not in self.rows:
                self.log(serial, "Hàng đợi bị dừng")
                return
            self.log(serial, f"Chạy: {item}")
            if item.startswith("DELAY_R "):
                try:
                    parts = item.split()
                    min_ms = int(parts[1])
                    max_ms = int(parts[2]) if len(parts) > 2 else min_ms * 2
                    ms = random.randint(min_ms, max_ms)
                    self.log(serial, f"Delay random: {ms}ms")
                    time.sleep(ms / 1000.0)
                except:
                    pass
            elif item.startswith("DELAY "):
                try:
                    ms = int(item.split()[1])
                    time.sleep(ms / 1000.0)
                except:
                    pass
            elif item.startswith("TAP "):
                parts = item.split()
                if len(parts) >= 3:
                    x, y = int(parts[1]), int(parts[2])
                    adb_fast_shell(serial, f"input tap {x} {y}")
            elif item.startswith("SWIPE "):
                parts = item.split()
                if len(parts) >= 5:
                    x1, y1, x2, y2 = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])
                    adb_fast_shell(serial, f"input swipe {x1} {y1} {x2} {y2} 300")
            elif item.startswith("FIND_IMG "):
                parts = item.split()
                if len(parts) >= 2:
                    exec_command_on_device(serial, ["FIND_TAP", parts[1]], log_fn=self.log)
            elif item.startswith("WAIT_IMG "):
                parts = item.split()
                if len(parts) >= 2:
                    timeout_s = (int(parts[2]) / 1000.0) if len(parts) >= 3 else 10
                    exec_command_on_device(serial, ["FIND_TAP_WAIT", parts[1], "0.65", str(timeout_s)], log_fn=self.log)
            elif os.path.isfile(item):
                # Chạy file script 1 lượt
                base = os.path.dirname(item)
                with open(item, "r", encoding="utf-8") as f:
                    for line in f:
                        if should_stop():
                            break
                        tokens = parse_script_line(line)
                        if tokens:
                            exec_command_on_device(serial, tokens, log_fn=self.log, base_dir=base)
            time.sleep(0.3)
        self.log(serial, "Hàng đợi hoàn tất")

    def update_card_color(self, serial, status):
        """Đổi màu card theo trạng thái + tự động cảnh báo."""
        if serial not in self.rows:
            return
        info = self.rows[serial]
        card = info.get("frame")
        if not card:
            return
        colors = {
            "Disconnected": "#e74c3c",
            "Idle": "#95a5a6",
            "Stopping...": "#f39c12",
            "Running": None,
        }
        new_color = colors.get(status)
        if new_color:
            try:
                card.config(highlightbackground=new_color, highlightthickness=3)
                for w in card.winfo_children():
                    if isinstance(w, tk.Frame):
                        w.config(bg=new_color)
                        for c in w.winfo_children():
                            if isinstance(c, tk.Label):
                                c.config(bg=new_color)
                        break
            except Exception:
                pass
        # Tự động cảnh báo khi lỗi (chỉ 1 lần mỗi 5 phút)
        if status == "Disconnected":
            nick = self.config_data.get("nicknames", {}).get(serial, serial[:8])
            if not hasattr(self, "_last_alert"):
                self._last_alert = {}
            last = self._last_alert.get(serial, 0)
            now = time.time()
            if now - last > 300:
                self._last_alert[serial] = now
                self.log(serial, "[ALERT] Mất kết nối!")
                send_ntfy(f"Toolclick: {nick}", "Mat ket noi!")
                send_telegram(f"⚠️ [{nick}] Mất kết nối!")
                try:
                    self._show_corner_notify(serial, "⚠️ Mất kết nối!")
                except Exception:
                    pass
        # ws_broadcast removed - not needed

    def _start_shared_names(self, devs):
        """Lấy serial phần cứng (USB/WiFi cùng 1 máy = cùng tên) và theo dõi tool khác đổi tên."""
        if not DN:
            return
        if devs:
            def work(devs=list(devs)):
                try:
                    if DN.prefetch_ids(devs):
                        self.after(0, self._on_shared_names_changed)
                except Exception as e:
                    print(f"[NAMES] {e}")
            threading.Thread(target=work, daemon=True).start()
        if not self._names_watching:
            self._names_watching = True
            DN.watch_tk(self, self._on_shared_names_changed)
            self.after(3000, self._watch_order)

    def open_calib_dialog(self):
        """Đo lệch giữa máy chuẩn (máy ghi script) và các máy khác dòng → tự bù khi TAP / SWIPE."""
        devs = list(self.rows) or list_devices_sync()
        if len(devs) < 2:
            messagebox.showinfo("Hiệu chỉnh", "Cần ít nhất 2 máy.")
            return
        nums = device_numbers(devs)
        devs = sorted(devs, key=lambda d: nums.get(d, 10 ** 6))
        nick = self.config_data.get("nicknames", {})

        def label(s):
            m = _MODEL.get(s, "")
            return f"#{nums.get(s, '?')} {nick.get(s, '') or s[:12]}" + (f" · {m}" if m else "") + f" ({s})"

        win = tk.Toplevel(self)
        win.title("📐 Hiệu chỉnh click theo dòng máy")
        win.geometry("760x620")
        win.transient(self)
        ttk.Label(win, wraplength=730, justify="left", text=(
            "Dùng khi 1 toạ độ bấm trúng trên máy này nhưng lệch trên dòng máy khác (S9 / S9+ / Note 8...).\n"
            "1) Mở CÙNG 1 màn hình trên máy chuẩn và các máy cần chỉnh (View Phone: 📲 Mở app + 'Mở lại từ đầu'), "
            "chọn màn hình có nhiều nút/chữ, giữ yên.\n"
            "2) Chọn máy chuẩn (máy bạn ghi script) và các máy cần chỉnh → bấm ĐO.\n"
            "Kết quả lưu theo từng máy và theo dòng máy: máy cùng dòng chưa đo tự dùng chung.")).pack(anchor="w", padx=10, pady=6)
        top = ttk.Frame(win)
        top.pack(fill="x", padx=10)
        ttk.Label(top, text="Máy chuẩn:").pack(side="left")
        labels = [label(s) for s in devs]
        ref_var = tk.StringVar(value=labels[0])
        ref_cb = ttk.Combobox(top, textvariable=ref_var, values=labels, state="readonly", width=70)
        ref_cb.pack(side="left", padx=6)
        ttk.Label(win, text="Máy cần chỉnh (Ctrl/Shift chọn nhiều):").pack(anchor="w", padx=10, pady=(8, 2))
        lb = tk.Listbox(win, selectmode="extended", height=12, exportselection=False, font=("Consolas", 9))
        lb.pack(fill="x", padx=10)
        for l in labels:
            lb.insert("end", l)
        out = tk.Text(win, height=12, font=("Consolas", 9), wrap="word")
        out.pack(fill="both", expand=True, padx=10, pady=6)

        def say(t):
            self.after(0, lambda: (out.insert("end", t + "\n"), out.see("end")))

        def fill_models():
            for s in devs:
                device_model(s)
            def upd():
                new = [label(s) for s in devs]
                ref_cb["values"] = new
                ref_var.set(new[devs.index(serial_of(ref_var.get()))] if serial_of(ref_var.get()) in devs else new[0])
                sel = lb.curselection()
                lb.delete(0, "end")
                for l in new:
                    lb.insert("end", l)
                for i in sel:
                    lb.selection_set(i)
            self.after(0, upd)
        threading.Thread(target=fill_models, daemon=True).start()

        def serial_of(lbl):
            return lbl.rsplit("(", 1)[-1].rstrip(")") if "(" in lbl else lbl

        def do_measure():
            ref = serial_of(ref_var.get())
            tgts = [devs[i] for i in lb.curselection() if devs[i] != ref]
            if not tgts:
                messagebox.showinfo("Hiệu chỉnh", "Chọn ít nhất 1 máy cần chỉnh (khác máy chuẩn).", parent=win)
                return
            say(f"Đo {len(tgts)} máy so với {label(ref)}...")

            def work():
                data = load_calib()
                data = {"serial": dict(data.get("serial") or {}), "model": dict(data.get("model") or {})}
                by_model = {}
                for t in tgts:
                    c, msg = measure_calib(ref, t)
                    say(f"{'✔' if c else '✘'} {label(t)}: {msg}")
                    if c:
                        data["serial"][t] = c
                        m = device_model(t)
                        if m:
                            by_model.setdefault(m, []).append(c)
                for m, cs in by_model.items():                  # dòng máy = trung bình các máy cùng dòng đã đo
                    avg = {k: round(sum(c[k] for c in cs) / len(cs), 5) for k in ("ax", "bx", "ay", "by")}
                    avg.update(points=sum(c["points"] for c in cs), ref=ref, at=cs[0]["at"], devices=len(cs))
                    data["model"][m] = avg
                try:
                    save_calib(data)
                    say("Đã lưu. TAP / SWIPE / TAP_RANDOM_POINTS từ giờ tự bù lệch (không cần sửa script).")
                except Exception as e:
                    say(f"Lỗi lưu: {e}")
            threading.Thread(target=work, daemon=True).start()

        def do_show():
            data = load_calib()
            say("— Đang dùng —")
            for kind in ("model", "serial"):
                for k, c in (data.get(kind) or {}).items():
                    say(f"[{'dòng' if kind == 'model' else 'máy'}] {k}: x'={c['ax']:.3f}·x{c['bx']:+.4f}  "
                        f"y'={c['ay']:.3f}·y{c['by']:+.4f}  ({c.get('points', '?')} vùng, {c.get('at', '')})")
            if not data:
                say("(chưa có hiệu chỉnh nào)")

        def do_clear():
            if messagebox.askyesno("Xoá hiệu chỉnh", "Xoá toàn bộ hiệu chỉnh, bấm theo toạ độ gốc như cũ?", parent=win):
                try:
                    save_calib({})
                    say("Đã xoá toàn bộ hiệu chỉnh.")
                except Exception as e:
                    say(f"Lỗi: {e}")

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=10, pady=6)
        ttk.Button(bf, text="📐 ĐO & LƯU", command=do_measure).pack(side="left", padx=4)
        ttk.Button(bf, text="Xem hiệu chỉnh đang dùng", command=do_show).pack(side="left", padx=4)
        ttk.Button(bf, text="Xoá hết", command=do_clear).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="right", padx=4)

    def _num_name(self, serial, name):
        n = getattr(self, "_dev_nums", {}).get(serial)
        return f"#{n} {name}" if n else name

    def _watch_order(self):
        """View Phone đổi số thứ tự (thêm / bớt máy) → cập nhật số trên card (không cần quét lại)."""
        try:
            if self.rows:
                nums = device_numbers(list(self.rows))
                if nums != getattr(self, "_dev_nums", {}):
                    self._dev_nums = nums
                    self._on_shared_names_changed()
        except Exception:
            pass
        self.after(3000, self._watch_order)

    def _on_shared_names_changed(self):
        """View Phone / Coord Recorder vừa đổi tên → cập nhật tên trên card, không cần quét lại."""
        nick = self.config_data.get("nicknames")
        if isinstance(nick, SharedNicknames):
            nick.sync(list(self.rows))
        for s, row in list(self.rows.items()):
            lbl, fmt = row.get("name_label"), row.get("name_fmt")
            if not lbl or not fmt:
                continue
            name = self._num_name(s, self.config_data["nicknames"].get(s, "") or row.get("base_label") or s[:12])
            try:
                lbl.config(text=fmt(name))
            except tk.TclError:
                pass

    def refresh(self, force=True):
        """Refresh thủ công."""
        self.log("GUI", "Đang quét thiết bị...")
        for info in list(self.rows.values()):
            info["frame"].destroy()
        self.rows.clear()
        clear_device_cache()
        devs = list_devices_sync()
        self._dev_nums = device_numbers(devs)              # số thứ tự giống View Phone
        devs = sorted(devs, key=lambda d: self._dev_nums.get(d, 10 ** 6))
        self.log("GUI", f"Tìm thấy {len(devs)} máy")
        self._start_shared_names(devs)
        # Cập nhật số máy
        if hasattr(self, "device_count_var"):
            status_map = get_all_device_status()
            unauth = sum(1 for st in status_map.values() if st == "unauthorized")
            self._unauth_count = unauth
            self.device_count_var.set(f"{len(devs)} máy" + (f" ({unauth} X)" if unauth else ""))
        if not devs:
            self.log("GUI", "Không tìm thấy thiết bị.")
            self.log("GUI", "Kiểm tra: 1) Cáp USB  2) USB debugging  3) ADB path")
            # Không restart ADB để tránh xung đột với PhoneWall/Coord
            self.log("GUI", "Cắm lại máy rồi bấm Refresh.")
            return

        device_configs = self.config_data.get("devices", {})
        card_colors = ["#1abc9c", "#3498db", "#e74c3c", "#9b59b6", "#f39c12", "#2ecc71", "#34495e", "#e67e22"]

        # Tối ưu: lấy danh sách script 1 lần
        script_files = self._list_script_files()
        display_map = {os.path.basename(p): p for p in script_files}
        display_names = list(display_map.keys())

        # Tự chuyển ô gọn nếu nhiều máy
        use_compact = getattr(self, "compact_var", None) and self.compact_var.get()
        if len(devs) > 5:
            use_compact = True
            if hasattr(self, "compact_var"):
                self.compact_var.set(True)

        # Với nhiều máy: dùng layout siêu gọn
        ultra_compact = len(devs) > 20

        # Size scale
        sz = getattr(self, "size_var", None)
        scale = (sz.get() if sz else 100) / 100.0
        if ultra_compact:
            scale = min(scale, 0.8)  # Giới hạn size khi nhiều máy
        fs_title = max(6, int(11 * scale))
        fs_small = max(5, int(8 * scale))
        pad = max(1, int(4 * scale))
        log_h = 1 if ultra_compact else max(1, int(3 * scale))

        style = self.config_data.get("card_style", {})
        border_w = style.get("border", 2)
        card_bg = style.get("bg", "#ffffff")
        master_serial = self.config_data.get("master_serial", "")
        # Lấy trạng thái tất cả máy 1 lần
        device_status = get_all_device_status()

        for i, serial in enumerate(devs):
            is_wifi = ":" in serial
            # Cache device info
            if not hasattr(self, "_device_info_cache"):
                self._device_info_cache = {}
            # Lấy info batch cho máy chưa có cache
            uncached = [s for s in devs if s not in self._device_info_cache]
            if uncached and i == 0:
                batch = get_device_info_batch(uncached)
                self._device_info_cache.update(batch)
            info = self._device_info_cache.get(serial, {"label": serial[:8], "model": "", "ip": ""})
            nick = self.config_data.get("nicknames", {}).get(serial, "")
            display_name = self._num_name(serial, nick if nick else info.get("label", serial[:12]))
            # Thêm info tài khoản nếu có
            acc = self.config_data.get("accounts", {}).get(serial, {})
            acc_list = acc.get("list", [])
            acc_info = f" | {len(acc_list)} acc" if acc_list else ""
            model = info.get("model", "") or info.get("label", "")
            device_ip = info.get("ip", "")
            color = card_colors[i % len(card_colors)]
            is_master = (serial == master_serial)
            if is_master:
                color = "#c0392b"

            # Cập nhật UI mỗi 5 máy để không đơ
            if i > 0 and i % 5 == 0:
                self.update_idletasks()

            if use_compact:
                # Ô gọn - lưới nhiều cột
                COLS = 10 if ultra_compact else 6
                col = i % COLS
                row = i // COLS
                # Kiểm tra unauthorized từ cache
                dev_status = device_status.get(serial, "device")
                is_unauth = dev_status == "unauthorized"
                if is_unauth:
                    color = "#e74c3c"
                card = tk.Frame(self.container, bg=card_bg, highlightbackground=color, highlightthickness=2 if is_unauth else 1)
                card.grid(row=row, column=col, sticky="nsew", padx=1, pady=1)
                self.container.columnconfigure(col, weight=1)
                card._serial = serial
                header = tk.Frame(card, bg=color)
                header.pack(fill="x")
                badge = "★" if is_master else ""
                if ultra_compact:
                    name_fmt = lambda dn, b=badge: f"{b}{dn[:8]}"
                else:
                    name_fmt = lambda dn, b=badge: f" {b}{dn}"
                name_label = tk.Label(header, text=name_fmt(display_name), bg=color, fg="white",
                                      font=("Segoe UI", fs_small, "bold"))
                name_label.pack(side="left", padx=1, pady=1)
                if is_unauth:
                    tk.Label(header, text=" X ", bg="#ff0000", fg="white", font=("Segoe UI", 8, "bold")).pack(side="right", padx=1)
                    status_var = tk.StringVar(value="Unauth")
                else:
                    status_var = tk.StringVar(value="•")
                    tk.Label(header, textvariable=status_var, bg=color, fg="white", font=("Segoe UI", 6)).pack(side="right", padx=1)
                # Nút thu gọn
                col_btn = tk.Label(header, text="−", bg=color, fg="white", font=("Segoe UI", 9, "bold"), cursor="hand2")
                col_btn.pack(side="right", padx=2)
                def do_collapse(e, btn=col_btn, c=card):
                    children = c.winfo_children()
                    content = children[-1] if len(children) > 1 else None
                    if content and content != header:
                        if content.winfo_ismapped():
                            content.pack_forget()
                            btn.config(text="+")
                        else:
                            content.pack(fill="x", padx=2, pady=1)
                            btn.config(text="−")
                col_btn.bind("<Button-1>", do_collapse)
                col_btn._own_click = True
                if not is_unauth:
                    alarm_btn = tk.Label(header, text="⏰", bg=color, fg="white", font=("Segoe UI", 8), cursor="hand2")
                    alarm_btn.pack(side="right", padx=1)
                    alarm_btn.bind("<Button-1>", lambda e, s=serial: self.schedule_device_ui(s))
                    alarm_btn._own_click = True
            else:
                # Card lớn xếp dọc
                card = tk.Frame(self.container, bg=card_bg, highlightbackground=color, highlightthickness=border_w)
                card.grid(row=i, column=0, sticky="ew", padx=8, pady=6)
                card.columnconfigure(0, weight=1)
                header = tk.Frame(card, bg=color, height=36)
                header.grid(row=0, column=0, sticky="ew")
                header.columnconfigure(1, weight=1)
                conn = "WIFI" if is_wifi else "USB"
                badge = " ★ MÁY CHỦ" if is_master else ""
                ip_text = f"  ·  {device_ip}" if device_ip else ""
                name_fmt = lambda dn, b=badge, a=acc_info: f"  {dn}{b}{a}"
                name_label = tk.Label(header, text=name_fmt(display_name), bg=color, fg="white",
                                      font=("Segoe UI", fs_title, "bold"))
                name_label.grid(row=0, column=0, sticky="w", padx=pad, pady=pad)
                tk.Label(header, text=f"{model}  ·  {serial[:12]}{ip_text}  ·  {conn}", bg=color, fg="white",
                         font=("Segoe UI", 8)).grid(row=0, column=1, sticky="e", padx=8)
                _alarm = tk.Button(header, text="⏰ Hẹn giờ", font=("Segoe UI", 8), relief="flat", cursor="hand2",
                                   command=lambda s=serial: self.schedule_device_ui(s))
                _alarm.grid(row=0, column=2, sticky="e", padx=6)
                _alarm._own_click = True
                status_var = tk.StringVar(value="Idle")

            if use_compact:
                fr = tk.Frame(card, bg="white")
                fr.pack(fill="x", padx=2, pady=1)
            else:
                fr = tk.Frame(card, bg="white")
                fr.grid(row=1, column=0, sticky="ew", padx=6, pady=4)
                fr.columnconfigure(1, weight=1)

            cfg = device_configs.get(serial, {})
            file_var = tk.StringVar(value=cfg.get("file", ""))
            cur = file_var.get()
            local_names = display_names[:]
            local_map = display_map.copy()
            if cur and os.path.basename(cur) not in local_names:
                local_names.insert(0, os.path.basename(cur))
                local_map[os.path.basename(cur)] = cur
            display_var = tk.StringVar(value=os.path.basename(cur) if cur else "")

            if use_compact:
                # Nội dung ô gọn
                file_combo = ttk.Combobox(fr, textvariable=display_var, values=local_names, width=10 if ultra_compact else 14, state="readonly")
                file_combo.pack(fill="x", padx=1, pady=0)
                row_fr = tk.Frame(fr, bg="white")
                row_fr.pack(fill="x")
                loop_var = tk.BooleanVar(value=cfg.get("loop", False))
                ttk.Checkbutton(row_fr, text="L" if ultra_compact else "Loop", variable=loop_var).pack(side="left")
                delay_var = tk.StringVar(value=cfg.get("delay", self.global_delay_var.get()))
                if not ultra_compact:
                    ttk.Entry(row_fr, textvariable=delay_var, width=3).pack(side="left", padx=1)
                start_btn = tk.Button(row_fr, text="▶", bg="#2ecc71", fg="white", relief="flat", padx=2, pady=0, font=("Segoe UI", 7))
                stop_btn = tk.Button(row_fr, text="■", bg="#e74c3c", fg="white", relief="flat", padx=2, pady=0, font=("Segoe UI", 7))
                start_btn.pack(side="left", padx=0)
                stop_btn.pack(side="left", padx=0)
                start_time_var = tk.StringVar(value=cfg.get("start", "07:00"))
                stop_time_var = tk.StringVar(value=cfg.get("stop", "23:30"))
                schedule_enabled_var = tk.BooleanVar(value=cfg.get("sched", False))
                if not ultra_compact:
                    dev_log = tk.Text(fr, height=1, font=("Consolas", 5), bg="#f8f8f8")
                    dev_log.pack(fill="x", padx=1)
                else:
                    dev_log = None
                notify_var = tk.StringVar(value="")
                notify_lbl = tk.Label(fr, textvariable=notify_var, bg="white", fg="#e67e22", font=("Segoe UI", 7), anchor="w")
                def _show_notify(*a, lbl=notify_lbl, var=notify_var):
                    try:
                        if var.get():
                            if not lbl.winfo_ismapped():
                                lbl.pack(fill="x", padx=1)
                        elif lbl.winfo_ismapped():
                            lbl.pack_forget()
                    except Exception:
                        pass
                notify_var.trace_add("write", _show_notify)
                note_var = tk.StringVar(value=cfg.get("note", ""))
                server_var = level_var = gmail_var = None
            else:
                # Nội dung card lớn
                tk.Label(fr, text="Script:", bg="white").grid(row=0, column=0, padx=4, pady=3, sticky="w")
                file_combo = ttk.Combobox(fr, textvariable=display_var, values=local_names, width=40, state="readonly")
                file_combo.grid(row=0, column=1, padx=4, pady=3, sticky="ew")
                ttk.Button(fr, text="Browse", command=lambda v=file_var, dv=display_var: self.pick_file_and_update(v, dv)).grid(row=0, column=2, padx=4)
                ttk.Button(fr, text="Đặt tên", command=lambda s=serial: self.set_nickname(s)).grid(row=0, column=3, padx=4)
                ttk.Button(fr, text="Info", command=lambda s=serial: self.edit_account_info(s)).grid(row=0, column=4, padx=4)
                loop_var = tk.BooleanVar(value=cfg.get("loop", False))
                ttk.Checkbutton(fr, text="Loop", variable=loop_var).grid(row=1, column=0, padx=4, sticky="w")
                delay_var = tk.StringVar(value=cfg.get("delay", self.global_delay_var.get()))
                tk.Label(fr, text="Delay:", bg="white").grid(row=1, column=1, padx=4, sticky="w")
                ttk.Entry(fr, textvariable=delay_var, width=6).grid(row=1, column=1, padx=(50, 4), sticky="w")
                status_lbl = tk.Label(fr, textvariable=status_var, bg="white", fg="#3498db", font=("Segoe UI", 9, "bold"))
                status_lbl.grid(row=1, column=2, padx=4, sticky="e")
                def _on_status(*args, lbl=status_lbl, var=status_var):
                    s = var.get()
                    colors = {"Running": "#27ae60", "Stopping...": "#e67e22", "Disconnected": "#e74c3c", "Idle": "#95a5a6"}
                    lbl.config(fg=colors.get(s, "#3498db"))
                status_var.trace_add("write", _on_status)
                start_time_var = tk.StringVar(value=cfg.get("start", "07:00"))
                stop_time_var = tk.StringVar(value=cfg.get("stop", "23:30"))
                schedule_enabled_var = tk.BooleanVar(value=cfg.get("sched", False))
                tk.Label(fr, text="Start:", bg="white").grid(row=2, column=0, padx=4, sticky="w")
                ttk.Entry(fr, textvariable=start_time_var, width=7).grid(row=2, column=1, padx=4, sticky="w")
                tk.Label(fr, text="Stop:", bg="white").grid(row=2, column=1, padx=(90, 4), sticky="w")
                ttk.Entry(fr, textvariable=stop_time_var, width=7).grid(row=2, column=1, padx=(130, 4), sticky="w")
                ttk.Checkbutton(fr, text="Auto Schedule", variable=schedule_enabled_var).grid(row=2, column=2, padx=4)
                btn_fr = tk.Frame(fr, bg="white")
                btn_fr.grid(row=3, column=1, columnspan=2, padx=4, pady=4, sticky="e")
                start_btn = tk.Button(btn_fr, text="▶ Start", font=("Segoe UI", 9), bg="#2ecc71", fg="white", relief="flat", padx=10, pady=2)
                stop_btn = tk.Button(btn_fr, text="■ Stop", font=("Segoe UI", 9), bg="#e74c3c", fg="white", relief="flat", padx=10, pady=2)
                start_btn.pack(side="left", padx=4)
                stop_btn.pack(side="left", padx=4)
                if is_master:
                    ttk.Button(btn_fr, text="▶ Start máy phụ", command=self.master_start_others).pack(side="left", padx=4)
                    ttk.Button(btn_fr, text="■ Stop máy phụ", command=self.master_stop_others).pack(side="left", padx=4)
                    ttk.Button(btn_fr, text="Điều khiển", command=self.master_assign_and_start).pack(side="left", padx=4)
                notify_var = tk.StringVar(value="")
                tk.Label(fr, textvariable=notify_var, bg="white", fg="#e67e22", font=("Segoe UI", 8)).grid(row=4, column=0, columnspan=4, padx=4, sticky="w")
                # Ghi chú: server, cấp, gmail
                server_var = tk.StringVar(value=cfg.get("server", ""))
                level_var = tk.StringVar(value=cfg.get("level", ""))
                gmail_var = tk.StringVar(value=cfg.get("gmail", ""))
                note_var = tk.StringVar(value=cfg.get("note", ""))
                # Tự lưu khi thay đổi (sau 1 giây không gõ)
                def _auto_save(*args, s=serial, sv=server_var, lv=level_var, gv=gmail_var, nv=note_var):
                    if hasattr(self, "_save_timer"):
                        self.after_cancel(self._save_timer)
                    self._save_timer = self.after(1000, lambda: self.save_device_info(s, sv, lv, gv, nv))
                server_var.trace_add("write", _auto_save)
                level_var.trace_add("write", _auto_save)
                gmail_var.trace_add("write", _auto_save)
                note_var.trace_add("write", _auto_save)
                tk.Label(fr, text="Server:", bg="white").grid(row=6, column=0, padx=4, sticky="w")
                ttk.Entry(fr, textvariable=server_var, width=12).grid(row=6, column=1, padx=2, sticky="w")
                tk.Label(fr, text="Cấp:", bg="white").grid(row=6, column=1, padx=(110, 2), sticky="w")
                ttk.Entry(fr, textvariable=level_var, width=6).grid(row=6, column=1, padx=(145, 2), sticky="w")
                tk.Label(fr, text="Gmail:", bg="white").grid(row=7, column=0, padx=4, sticky="w")
                ttk.Entry(fr, textvariable=gmail_var, width=28).grid(row=7, column=1, columnspan=2, padx=2, sticky="w")
                tk.Label(fr, text="(tự lưu)", bg="white", fg="#888", font=("Segoe UI", 7)).grid(row=7, column=3, padx=4)
                tk.Label(fr, text="Note:", bg="white").grid(row=8, column=0, padx=4, sticky="w")
                ttk.Entry(fr, textvariable=note_var, width=40).grid(row=8, column=1, columnspan=2, padx=2, sticky="ew")
                tk.Label(fr, text="Log:", bg="white", fg="#555").grid(row=5, column=0, sticky="nw", padx=4)
                dev_log = tk.Text(fr, height=log_h, wrap="word", font=("Consolas", fs_small), bg="#fafafa")
                dev_log.grid(row=5, column=1, columnspan=3, sticky="ew", padx=4, pady=2)

            def on_select(event, fv=file_var, dv=display_var, dm=local_map):
                name = dv.get()
                if name in dm:
                    fv.set(dm[name])
                    self.save_device_configs()
            file_combo.bind("<<ComboboxSelected>>", on_select)
            if display_var.get() in local_map:
                file_var.set(local_map[display_var.get()])

            worker = DeviceWorker(
                serial, file_var, loop_var, delay_var,
                self.global_rand_min_var, self.global_rand_max_var,
                self.log, status_var, app_ref=self
            )
            start_btn.config(command=worker.start)
            stop_btn.config(command=worker.stop)
            # chuột phải nút ▶ = chạy từ dòng số mấy
            start_btn.bind("<Button-3>", lambda e, s=serial: self.run_from_line_ui(s))

            # Bind click vào header và label để hiện chi tiết
            def on_card_click(e, s=serial):
                self.show_device_detail(s)
            header.bind("<Button-1>", on_card_click)
            for w in header.winfo_children():
                if getattr(w, "_own_click", False):     # nút ⏰ / − có việc riêng → không mở Chi tiết
                    continue
                w.bind("<Button-1>", on_card_click)

            # Đổi màu khi status thay đổi
            def on_status_change(*args, s=serial, var=status_var):
                self.after(0, lambda: self.update_card_color(s, var.get()))
            status_var.trace_add("write", on_status_change)

            self.rows[serial] = {
                "frame": card,
                "name_label": name_label,
                "name_fmt": name_fmt,
                "base_label": info.get("label", serial[:12]),
                "worker": worker,
                "file_var": file_var,
                "loop_var": loop_var,
                "delay_var": delay_var,
                "start_time_var": start_time_var,
                "stop_time_var": stop_time_var,
                "schedule_enabled_var": schedule_enabled_var,
                "status_var": status_var,
                "notify_var": notify_var,
                "note_var": note_var,
                "display_var": display_var,
                "server_var": server_var,
                "level_var": level_var,
                "gmail_var": gmail_var,
                "dev_log": dev_log,
                "last_start_day": None,
                "last_stop_day": None,
            }

    def start_all(self):
        """Chạy file đã chọn trên tất cả máy, khởi động theo nhóm để tránh nghẽn ADB."""
        path = self.run_file_var.get().strip() if hasattr(self, "run_file_var") else ""
        if not path or not os.path.isfile(path):
            messagebox.showwarning("Start", "Chọn file TXT trước.")
            return
        _STOP_ALL.clear()
        devices = list(self.rows.keys())
        for serial in devices:
            self.rows[serial]["file_var"].set(path)
        self.save_device_configs()
        total = len(devices)
        batch_size = 10  # Mỗi nhóm 10 máy (100 máy ~ 20 giây)
        batch_delay = 2  # Cách 2 giây
        self.log("GUI", f"Chạy {total} máy, mỗi nhóm {batch_size}, cách {batch_delay}s")

        def run_all_batches():
            for i in range(0, total, batch_size):
                if _STOP_ALL.is_set():
                    self.log("GUI", "Đã dừng giữa chừng")
                    return
                batch = devices[i:i + batch_size]
                self.log("GUI", f"Nhóm {i // batch_size + 1}: {len(batch)} máy")
                for serial in batch:
                    info = self.rows.get(serial)
                    if info:
                        info["worker"].start()
                    time.sleep(0.1)
                if i + batch_size < total:
                    _STOP_ALL.wait(batch_delay)
            self.log("GUI", f"Đã start tất cả {total} máy")

        threading.Thread(target=run_all_batches, daemon=True).start()

    def stop_all(self):
        """Dừng tất cả script đang chạy."""
        _STOP_ALL.set()
        self.log("GUI", "STOP - Đang dừng tất cả...")
        # Dừng worker cũ nếu có
        for info in self.rows.values():
            try:
                if "worker" in info:
                    info["worker"].stop()
            except:
                pass
        # Không reset flag ngay - để các script có thời gian dừng
        # Flag sẽ được clear khi start lại

    def load_recorded_json(self):
        """Load JSON kịch bản đã ghi từ Coords GUI và chuyển thành file .txt để chạy."""
        path = filedialog.askopenfilename(
            title="Chọn file kịch bản đã ghi (JSON)",
            filetypes=[("Recorded JSON", "*.json"), ("All", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không đọc được JSON:\n{e}")
            return

        actions = data.get("actions", [])
        delays = data.get("delays_ms", [])
        if not actions:
            messagebox.showinfo("Trống", "File JSON không có actions.")
            return

        # Tạo file .txt tạm từ actions
        base_name = os.path.splitext(os.path.basename(path))[0]
        out_txt = os.path.join(os.path.dirname(path), f"{base_name}_converted.txt")

        lines = []
        lines.append("# Auto-converted from recorded JSON")
        lines.append(f"# Source: {os.path.basename(path)}")
        lines.append("")

        for i, act in enumerate(actions):
            # Delay trước action (nếu có)
            if i < len(delays) and delays[i] > 50:
                lines.append(f"SLEEP {delays[i]}")

            typ = act.get("type", "tap")
            if typ == "tap":
                x, y = act.get("x1", 0), act.get("y1", 0)
                lines.append(f"TAP {x} {y}")
            elif typ == "swipe":
                x1, y1 = act.get("x1", 0), act.get("y1", 0)
                x2, y2 = act.get("x2", 0), act.get("y2", 0)
                dur = act.get("duration_ms", 300)
                # Dùng SWIPE_CURVE nếu muốn human-like, hoặc SWIPE thường
                lines.append(f"SWIPE_CURVE {x1} {y1} {x2} {y2} {dur}")
            else:
                lines.append(f"# Unknown action: {act}")

        try:
            with open(out_txt, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không ghi được file:\n{e}")
            return

        self.log("GUI", f"Đã chuyển JSON → {os.path.basename(out_txt)} ({len(actions)} actions)")

        # Hỏi user muốn gán cho device nào
        if not self.rows:
            messagebox.showinfo("Thông báo", f"Đã tạo file:\n{out_txt}\n\nHãy Refresh devices rồi Browse chọn file này.")
            return

        # Gán cho tất cả device hiện tại (hoặc chỉ device đầu)
        assign_all = messagebox.askyesno(
            "Gán kịch bản",
            f"Đã tạo:\n{os.path.basename(out_txt)}\n\nGán file này cho TẤT CẢ device đang online?"
        )
        if assign_all:
            for info in self.rows.values():
                info["file_var"].set(out_txt)
            self.log("GUI", "Đã gán kịch bản cho tất cả device.")
            self.save_device_configs()
        else:
            messagebox.showinfo("Xong", f"File đã tạo tại:\n{out_txt}\n\nBạn có thể Browse chọn thủ công cho từng device.")

    def _parse_hhmm(self, s):
        try:
            hh, mm = s.strip().split(":")
            hh, mm = int(hh), int(mm)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                return hh, mm
        except:
            pass
        return None

    def _scheduler_loop(self):
        while not self._sched_stop.is_set():
            try:
                now = time.localtime()
                today_key = (now.tm_year, now.tm_mon, now.tm_mday)
                cur_hh, cur_mm = now.tm_hour, now.tm_min
                for serial, info in list(self.rows.items()):
                    try:
                        if not info["schedule_enabled_var"].get():
                            continue
                        st = self._parse_hhmm(info["start_time_var"].get())
                        sp = self._parse_hhmm(info["stop_time_var"].get())
                        if not st and not sp:
                            continue
                        worker = info["worker"]
                        if st and (cur_hh, cur_mm) == st and info["last_start_day"] != today_key:
                            self.log(serial, f"[SCHED] Start at {st[0]:02d}:{st[1]:02d}")
                            worker.start()
                            info["last_start_day"] = today_key
                        if sp and (cur_hh, cur_mm) == sp and info["last_stop_day"] != today_key:
                            self.log(serial, f"[SCHED] Stop at {sp[0]:02d}:{sp[1]:02d}")
                            worker.stop()
                            info["last_stop_day"] = today_key
                    except Exception as e:
                        self.log(serial, f"[SCHED ERROR] {e}")
            except Exception as e:
                self.log("SCHED", f"[ERROR] {e}")
            time.sleep(15)

    def save_device_info(self, serial, server_var, level_var, gmail_var, note_var):
        """Lưu thông tin máy: server, cấp, gmail, note."""
        if "devices" not in self.config_data:
            self.config_data["devices"] = {}
        if serial not in self.config_data["devices"]:
            self.config_data["devices"][serial] = {}
        self.config_data["devices"][serial]["server"] = server_var.get().strip()
        self.config_data["devices"][serial]["level"] = level_var.get().strip()
        self.config_data["devices"][serial]["gmail"] = gmail_var.get().strip()
        self.config_data["devices"][serial]["note"] = note_var.get().strip()
        save_config(self.config_data)
        self.log(serial, f"Đã lưu: Server={server_var.get()} Cấp={level_var.get()}")

    def save_note(self, serial, note_var):
        """Lưu note cho một máy."""
        note = note_var.get().strip()
        if "devices" not in self.config_data:
            self.config_data["devices"] = {}
        if serial not in self.config_data["devices"]:
            self.config_data["devices"][serial] = {}
        self.config_data["devices"][serial]["note"] = note
        save_config(self.config_data)
        self.log(serial, f"Đã lưu note: {note[:30]}")

    def save_device_configs(self):
        devices = self.config_data.get("devices", {})
        for serial, info in self.rows.items():
            devices.setdefault(serial, {}).update({
                "file": info["file_var"].get(),
                "loop": info["loop_var"].get(),
                "delay": info["delay_var"].get(),
                "start": info["start_time_var"].get(),
                "stop": info["stop_time_var"].get(),
                "sched": info["schedule_enabled_var"].get(),
            })
        self.config_data["devices"] = devices
        self.config_data["global_delay"] = self.global_delay_var.get()
        self.config_data["rand_min"] = self.global_rand_min_var.get()
        self.config_data["rand_max"] = self.global_rand_max_var.get()
        save_config(self.config_data)

    # ==================== Remote API (chạy trên luồng GUI) ====================
    def ui_call(self, fn, *args, timeout=15):
        """Gọi hàm trên luồng GUI từ luồng khác và đợi kết quả."""
        if threading.current_thread() is threading.main_thread():
            return fn(*args)
        done, box = threading.Event(), {}
        self._ui_queue.put((fn, args, done, box))
        if not done.wait(timeout):
            raise ApiError(504, "toolclick đang bận, thử lại")
        if "err" in box:
            raise box["err"]
        return box.get("res")

    def ui_post(self, fn, *args):
        """Gửi việc sang luồng GUI, không đợi kết quả."""
        self._ui_queue.put((fn, args, threading.Event(), {}))

    def _save_reminders(self, items):
        self.config_data["reminders"] = items
        save_config(self.config_data)
        self._refresh_reminder_labels(reschedule=False)

    def _on_reminder_fire(self, r, text):
        self._on_schedule_fire(r["serial"], text)

    def _refresh_reminder_labels(self, reschedule=False):
        self._tick_schedules(once=True)

    def _drain_ui_queue(self):
        try:
            while True:
                fn, args, done, box = self._ui_queue.get_nowait()
                try:
                    box["res"] = fn(*args)
                except Exception as e:
                    box["err"] = e
                finally:
                    done.set()
        except queue.Empty:
            pass
        self.after(50, self._drain_ui_queue)

    def _apply_perf(self, save=True):
        try:
            cap = int(self.max_capture_var.get())
        except ValueError:
            cap = 16
        if _SL is not None:
            _SL.log = self.log
            if self.scrcpy_var.get() and not _SL.server_file() and not getattr(self, "_sc_warned", False):
                self._sc_warned = True
                self.log("ADB", "[scrcpy] Không thấy file scrcpy-server cạnh toolclick.py / D:\\view → dùng adb như cũ")
            elif self.scrcpy_var.get() and not _SL.AV_OK and not getattr(self, "_sc_warned", False):
                self._sc_warned = True
                self.log("ADB", "[scrcpy] Chạm nhanh: BẬT. Ảnh màn hình vẫn dùng screencap (chưa có PyAV: pip install av)")
        set_perf(fast_match=self.fast_match_var.get(), max_capture=cap, scrcpy=self.scrcpy_var.get())
        self.max_capture_var.set(str(PERF["max_capture"]))
        if save:
            self.config_data["scrcpy_fast"] = bool(self.scrcpy_var.get())
            self.config_data["fast_match"] = PERF["fast_match"]
            self.config_data["max_capture"] = PERF["max_capture"]
            save_config(self.config_data)

    def _start_api_from_config(self):
        port = int(self.config_data.get("api_port", API_DEFAULT_PORT))
        try:
            start_api_server(self, port, self.config_data.get("api_token", ""))
            self.log("API", f"Điều khiển từ xa: đang mở cổng {port}")
        except Exception as e:
            self.log("API", f"Không mở được cổng {port}: {e}")

    def _script_map(self):
        return {os.path.basename(p): p for p in self._list_script_files()}

    def api_snapshot(self):
        nick = self.config_data.get("nicknames", {})
        dcfg = self.config_data.get("devices", {})
        master = self.config_data.get("master_serial", "")
        cache = getattr(self, "_device_info_cache", {}) if "_device_info_cache" in self.__dict__ else {}
        bufs = self.__dict__.get("_log_buf", {})
        known = ("Running", "Stopping...", "Idle", "Disconnected", "Unauth")
        out = []
        for serial, info in self.rows.items():
            c = dcfg.get(serial, {})
            ci = cache.get(serial, {})
            st = info["status_var"].get()
            if info["worker"].is_running():
                st = "Running" if st != "Stopping..." else st
            elif st not in known:
                st = "Idle"
            def v(var, key):
                return var.get() if var is not None else c.get(key, "")
            out.append({
                "serial": serial,
                "name": nick.get(serial) or ci.get("label") or serial[:8],
                "model": ci.get("model", ""),
                "ip": ci.get("ip", ""),
                "status": st,
                "script": os.path.basename(info["file_var"].get()),
                "loop": bool(info["loop_var"].get()),
                "master": serial == master,
                "server": v(info.get("server_var"), "server"),
                "level": v(info.get("level_var"), "level"),
                "gmail": v(info.get("gmail_var"), "gmail"),
                "note": v(info.get("note_var"), "note"),
                "notify": info["notify_var"].get(),
                "alarm_left": (lambda r_: max(0, int(r_["fire_at"] - time.time())) if r_ else None)(get_reminder_for(serial)),
                "log": list(bufs.get(serial, []))[-40:],
            })
        running = sum(1 for d in out if d["status"] == "Running")
        return {"devices": out,
                "summary": {"total": len(out), "running": running,
                            "unauthorized": self.__dict__.get("_unauth_count", 0)},
                "run_file": os.path.basename(self.run_file_var.get()) if self.run_file_var.get() else ""}

    def api_start(self, serial):
        info = self.rows[serial]
        if not os.path.isfile(info["file_var"].get().strip()):
            raise ApiError(400, "Máy này chưa chọn script")
        info["worker"].start()
        return {"ok": True}

    def api_stop(self, serial):
        self.rows[serial]["worker"].stop()
        return {"ok": True}

    def api_start_all(self, script_name):
        m = self._script_map()
        if script_name:
            if script_name not in m:
                raise ApiError(400, "Không có script này trong thư mục script")
            self.run_file_var.set(m[script_name])
        if not os.path.isfile(self.run_file_var.get().strip()):
            raise ApiError(400, "Chưa chọn script")
        self.start_all()
        return {"ok": True, "script": os.path.basename(self.run_file_var.get())}

    def api_set_config(self, serial, body):
        info = self.rows[serial]
        if "script" in body:
            name = str(body.get("script") or "")
            m = self._script_map()
            if name not in m:
                raise ApiError(400, "Không có script này trong thư mục script")
            info["file_var"].set(m[name])
            if info.get("display_var") is not None:
                info["display_var"].set(name)
        if "loop" in body:
            info["loop_var"].set(bool(body.get("loop")))
        devs = self.config_data.setdefault("devices", {})
        d = devs.setdefault(serial, {})
        for key in ("server", "level", "gmail", "note"):
            if key in body:
                val = str(body.get(key) or "")[:200]
                d[key] = val
                var = info.get(f"{key}_var")
                if var is not None:
                    var.set(val)
        self.save_device_configs()
        return {"ok": True}

    def open_remote_settings(self):
        """Cài đặt điều khiển từ xa cho app Android."""
        win = tk.Toplevel(self)
        win.title("Điều khiển từ xa (app Android)")
        win.geometry("520x420")
        win.transient(self)
        cfg = self.config_data
        enabled_var = tk.BooleanVar(value=bool(cfg.get("api_enabled")))
        port_var = tk.StringVar(value=str(cfg.get("api_port", API_DEFAULT_PORT)))
        token_var = tk.StringVar(value=cfg.get("api_token") or secrets.token_urlsafe(24))

        ttk.Checkbutton(win, text="Bật điều khiển từ xa", variable=enabled_var).pack(anchor="w", padx=12, pady=(12, 4))
        fr = ttk.Frame(win); fr.pack(fill="x", padx=12, pady=2)
        ttk.Label(fr, text="Cổng:").pack(side="left")
        ttk.Entry(fr, textvariable=port_var, width=7).pack(side="left", padx=4)
        fr2 = ttk.Frame(win); fr2.pack(fill="x", padx=12, pady=2)
        ttk.Label(fr2, text="Token:").pack(side="left")
        ttk.Entry(fr2, textvariable=token_var, width=40, state="readonly").pack(side="left", padx=4)
        ttk.Button(fr2, text="Tạo mới", command=lambda: token_var.set(secrets.token_urlsafe(24))).pack(side="left")

        ips, is_ts = local_ipv4_list()
        ttk.Label(win, text="Địa chỉ để nhập vào app:").pack(anchor="w", padx=12, pady=(10, 2))
        box = tk.Text(win, height=6, font=("Consolas", 9))
        box.pack(fill="x", padx=12)

        def fill_box():
            box.delete("1.0", "end")
            for ip in ips:
                tag = "  ← Tailscale (dùng từ xa)" if is_ts(ip) else "  (chỉ cùng mạng LAN)"
                box.insert("end", f"http://{ip}:{port_var.get().strip()}{tag}\n")
            if not any(is_ts(ip) for ip in ips):
                box.insert("end", "Chưa thấy Tailscale. Cài Tailscale trên PC + điện thoại để dùng từ xa.\n")
        fill_box()

        def copy_code():
            ip = next((i for i in ips if is_ts(i)), ips[0] if ips else "127.0.0.1")
            code = f"http://{ip}:{port_var.get().strip()}|{token_var.get()}"
            self.clipboard_clear(); self.clipboard_append(code)
            messagebox.showinfo("Đã copy", "Đã copy mã kết nối.\nDán vào ô 'Mã kết nối' trong app.", parent=win)

        ttk.Label(win, foreground="gray", wraplength=490, justify="left",
                  text="Ai có token là điều khiển được tất cả máy. Không chia sẻ token. "
                       "Không mở cổng này ra Internet trên router — dùng Tailscale.").pack(anchor="w", padx=12, pady=8)

        def save():
            try:
                port = int(port_var.get())
                assert 1024 <= port <= 65535
            except Exception:
                messagebox.showwarning("Lỗi", "Cổng phải từ 1024 đến 65535", parent=win)
                return
            cfg["api_enabled"] = enabled_var.get()
            cfg["api_port"] = port
            cfg["api_token"] = token_var.get()
            save_config(cfg)
            if enabled_var.get():
                try:
                    start_api_server(self, port, token_var.get())
                    self.log("API", f"Điều khiển từ xa: đang mở cổng {port}")
                except Exception as e:
                    messagebox.showerror("Lỗi", f"Không mở được cổng {port}:\n{e}", parent=win)
                    return
            else:
                stop_api_server()
                self.log("API", "Đã tắt điều khiển từ xa")
            fill_box()
            messagebox.showinfo("Đã lưu", "Đã lưu cài đặt.", parent=win)

        bf = ttk.Frame(win); bf.pack(pady=6)
        ttk.Button(bf, text="Lưu & Áp dụng", command=save).pack(side="left", padx=4)
        ttk.Button(bf, text="Copy mã kết nối", command=copy_code).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=4)

    def on_close(self):
        self.save_device_configs()
        try:
            self._save_last_lines()          # trước khi dừng máy → lần sau vẫn biết máy nào đang chạy
        except Exception:
            pass
        self._sched_stop.set()
        self._scan_stop.set()
        stop_api_server()
        close_all_shells()
        for info in self.rows.values():
            try:
                info["worker"].stop()
            except Exception:
                pass
        self.destroy()

if __name__ == "__main__":
    print(f"OpenCV available: {OPENCV_AVAILABLE}")
    print(f"OCR available: {OCR_AVAILABLE} (EasyOCR={EASYOCR_AVAILABLE}, pytesseract={PYTESSERACT_AVAILABLE})")
    print(f"Pillow available: {PIL_AVAILABLE}")
    print(f"ADB: {get_adb_exe()}")
    if not OPENCV_AVAILABLE:
        print("Tip: pip install opencv-python")
    if not OCR_AVAILABLE:
        print("Tip: pip install easyocr")
    print("Đang mở giao diện...")
    try:
        app = App()
        if not (OPENCV_AVAILABLE and PIL_AVAILABLE):
            app.after(1500, lambda: offer_pip_install(
                app, ["opencv-python", "numpy", "pillow"],
                "ToolClick chưa có OpenCV / Pillow → không tìm được ảnh: WAIT_TAP_IF / TAP_IF / FIND_TAP / WAIT_TAP "
                "luôn 'không thấy' và script dừng.",
                _reload_image_libs))
        print("Giao dien da mo.")
        app.mainloop()
    except Exception as e:
        import traceback
        err = traceback.format_exc()
        print("LOI:")
        print(err)
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Loi mo toolclick", err[:1000])
            root.destroy()
        except Exception:
            pass
        input("Nhan Enter de dong...")
